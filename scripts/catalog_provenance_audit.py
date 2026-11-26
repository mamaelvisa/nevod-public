# -*- coding: utf-8 -*-
"""Аудит происхождения карточек: на каком ЯДРЕ они посчитаны и целы ли.

Зачем. Любой вывод лаборатории читает карточки как однородные числа, хотя
каждая посчитана каким-то КОНКРЕТНЫМ движком. Если два прогона, которые
сравниваются между собой, посчитаны на разных ядрах, разница между ними -
это разница ядер, а не то, что мы измеряем. Карточка носит `core_sha256`,
`git_commit` и `git_dirty` - вопрос проверяемый, а не вопрос доверия.

Что ищет:
  * карточки, посчитанные НЕ на текущем ядре (и на скольких ядрах вообще);
  * карточки с `git_dirty: true` - считались на незафиксированном дереве,
    воспроизвести такую нельзя;
  * карточки без происхождения вовсе;
  * битые/нечитаемые файлы (обрывы питания оставляют файл правильного
    размера, целиком из нулей);
  * НЕОДНОРОДНЫЕ каталоги - где внутри ОДНОГО прогона встречается больше
    одного ядра. Это худший случай: такой прогон нельзя сравнивать даже
    сам с собой.

  python -X utf8 scripts/catalog_provenance_audit.py
  python -X utf8 scripts/catalog_provenance_audit.py --dirs T3_USDCAD T26R_USDCAD
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, "run_catalog")


def current_core() -> str | None:
    try:
        sys.path.insert(0, ROOT)
        from python_bridge import provenance as _prov
        return _prov.core_sha256()
    except Exception as e:                      # noqa: BLE001
        print(f"ВНИМАНИЕ: текущее ядро не посчитать ({type(e).__name__}: {e}) - "
              f"сравнить будет не с чем", file=sys.stderr)
        return None


def scan_dir(path: str) -> dict:
    cores: collections.Counter = collections.Counter()
    commits: collections.Counter = collections.Counter()
    dirty = blank = broken = no_prov = total = 0
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for fn in files:
            if not fn.endswith(".json") or fn.startswith("_"):
                continue
            p = os.path.join(root, fn)
            total += 1
            try:
                raw = open(p, "rb").read()
            except OSError:
                broken += 1
                continue
            if not raw.strip(b"\x00 \t\r\n"):
                blank += 1
                continue
            try:
                d = json.loads(raw.decode("utf-8"))
            except Exception:                   # noqa: BLE001
                broken += 1
                continue
            if not isinstance(d, dict) or d.get("kind") is None and "run_id" not in d:
                continue                        # не карточка (индексы, состояния)
            prov = d.get("provenance") or {}
            core = prov.get("core_sha256")
            if not core:
                no_prov += 1
                continue
            cores[core] += 1
            if prov.get("git_commit"):
                commits[prov["git_commit"][:8]] += 1
            if prov.get("git_dirty"):
                dirty += 1
    return {"total": total, "cores": cores, "commits": commits,
            "dirty": dirty, "blank": blank, "broken": broken, "no_prov": no_prov}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dirs", nargs="*", default=None,
                    help="конкретные каталоги прогонов (по умолчанию все)")
    ap.add_argument("--quiet-ok", action="store_true",
                    help="печатать только проблемные каталоги")
    a = ap.parse_args()

    cur = current_core()
    if cur:
        print(f"текущее ядро: {cur[:16]}…\n")

    names = a.dirs or sorted(
        d for d in os.listdir(CATALOG)
        if os.path.isdir(os.path.join(CATALOG, d)) and not d.startswith("_"))

    all_cores: collections.Counter = collections.Counter()
    mixed, stale, damaged = [], [], []
    print(f"{'каталог':<26} {'карточек':>9} {'ядер':>5} {'битых':>6} {'dirty':>6} {'ядро':>10}")
    for name in names:
        r = scan_dir(os.path.join(CATALOG, name))
        if not r["cores"] and not r["broken"] and not r["blank"]:
            continue
        all_cores.update(r["cores"])
        n_cores = len(r["cores"])
        top = r["cores"].most_common(1)[0][0][:8] if r["cores"] else "-"
        bad = r["broken"] + r["blank"]
        flag = ""
        if n_cores > 1:
            mixed.append((name, r))
            flag = "  <-- НЕОДНОРОДНЫЙ"
        elif cur and r["cores"] and next(iter(r["cores"])) != cur:
            stale.append((name, r))
            flag = "  <-- другое ядро"
        if bad:
            damaged.append((name, r))
            flag += "  <-- ПОВРЕЖДЕНИЯ"
        if a.quiet_ok and not flag:
            continue
        print(f"{name:<26} {r['total']:>9} {n_cores:>5} {bad:>6} {r['dirty']:>6} "
              f"{top:>10}{flag}")

    print(f"\nвсего различных ядер в картотеке: {len(all_cores)}")
    for core, n in all_cores.most_common():
        mark = "  <- текущее" if core == cur else ""
        print(f"   {core[:16]}…  карточек {n}{mark}")

    problems = 0
    if mixed:
        problems += len(mixed)
        print(f"\nНЕОДНОРОДНЫЕ каталоги ({len(mixed)}): внутри одного прогона больше "
              f"одного ядра - такой прогон нельзя сравнивать даже сам с собой")
        for name, r in mixed:
            parts = ", ".join(f"{c[:8]}×{n}" for c, n in r["cores"].most_common())
            print(f"   {name}: {parts}")
    if stale:
        print(f"\nна ДРУГОМ ядре ({len(stale)}): это НЕ обязательно плохо - старый "
              f"прогон и должен нести старое ядро. Плохо - сравнивать его с новым "
              f"как однородный.")
        for name, _r in stale:
            print(f"   {name}")
    if damaged:
        problems += len(damaged)
        print(f"\nПОВРЕЖДЕНИЯ ({len(damaged)}):")
        for name, r in damaged:
            print(f"   {name}: пустышек {r['blank']}, нечитаемых {r['broken']}")

    # НА ЧЁМ СТОЯТ ВЫВОДЫ. Переписи (wf_noise_census, wf_compare) читают
    # ТОЛЬКО каталоги с wf_state.json. Кампанийный каталог, смешавший ядра,
    # неприятен, но ни в один вывод не входит; смешавший ядра walk-forward -
    # входит, и тогда его надо исключать. Разделяем явно, иначе список из
    # десяти "неоднородных" пугает сильнее, чем следует.
    import glob as _g
    wf_dirs = {os.path.basename(os.path.dirname(p))
               for p in _g.glob(os.path.join(CATALOG, "*", "wf_state.json"))}
    mixed_wf = sorted({n for n, _r in mixed} & wf_dirs)
    print(f"\nкаталогов walk-forward (их и читают переписи): {len(wf_dirs)}")
    if mixed_wf:
        print(f"   ИЗ НИХ НЕОДНОРОДНЫХ: {len(mixed_wf)} - {', '.join(mixed_wf)}")
        print("   выводы, читающие эти прогоны, надо пересчитать без них")
    else:
        print("   неоднородных среди них НЕТ - переписи стоят на однородных прогонах")
        print("   (сравнение 'чемпион против третьего места' идёт ВНУТРИ фолда, то")
        print("    есть внутри одного прогона и одного ядра, поэтому пул из прогонов")
        print("    на разных ядрах ему не вредит: различие ядра сокращается в паре)")

    # ЧТО ХЕШ УДОСТОВЕРЯЕТ, А ЧТО НЕТ. core_sha256 считается по
    # python_bridge/engine/*.py и только по ним. Он НЕ покрывает
    # search_space.py, config.py, воркеров и планировщик. Значит:
    #   * одинаковый хеш = числа карточек получены ОДНИМ оценщиком, и это
    #     ровно то, что нужно, чтобы сравнивать РЕЗУЛЬТАТЫ: карточка хранит
    #     полный конфиг, поэтому её результат воспроизводим;
    #   * одинаковый хеш НЕ значит "тот же эксперимент". Фикс пространства
    #     поиска 07.08 не сдвинул ни одного байта в engine/, поэтому T3
    #     (старое пространство) и T26R (новое) неразличимы по хешу, хотя
    #     генерировали РАЗНЫЕ популяции конфигов. Это не дефект - хеш
    #     удостоверяет оценщика, а не генератор, - но читать его как
    #     "прогоны идентичны по условиям" нельзя.
    print("\nЧТО УДОСТОВЕРЯЕТ ХЕШ: только python_bridge/engine/*.py, то есть")
    print("ОЦЕНЩИКА. Он не покрывает search_space.py/config.py, поэтому прогоны")
    print("на РАЗНЫХ пространствах поиска несут ОДИН хеш. Для сравнения")
    print("результатов этого достаточно (конфиг лежит в карточке целиком), для")
    print("вывода 'условия совпадают' - нет.")
    print("\ngit_dirty означает лишь, что дерево было незафиксировано: собрать")
    print("тот же коммит нельзя, но результат карточки воспроизводим, пока")
    print("совпадает ядро и конфиг записан целиком.")

    print("\nвердикт:", "ЧИСТО" if not problems else f"ТРЕБУЕТ ВНИМАНИЯ ({problems})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
