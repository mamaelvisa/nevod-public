#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-128: привести wf_state к досчёту OOS по УЖЕ ГОТОВЫМ IS-каталогам.

ЗАЧЕМ. Партия 13.08 (возвращённая 21.08 по T-018) досчитала IS для почти всех
недостающих фолдов девяти walk-forward, но их драйверы МЕРТВЫ - и wf_state.json
застыл на 13.08, помечая эти фолды campaign_failed/cancelled. Драйвер, запущенный
поверх такого состояния, увидит "failed" и ПЕРЕСЧИТАЕТ IS заново (дорого, и по
параметрам, которых в артефактах нет), вместо того чтобы досчитать дешёвый OOS.

ЧТО ДЕЛАЕТ. Для каждого фолда БЕЗ готового OOS:
  * каталог заполнен (>= MIN_CARDS карточек) -> phase='oos'. Драйвер подхватит
    его с ветки OOS: _top_runs читает каталог, ранжирует по rank_by (recf), и
    считает OOS локальным пулом. band/objective/geometry тут НЕ нужны - IS уже
    посчитан, чемпионы берутся из готовых карточек.
  * каталог пуст -> оставить, но retries=MAX_FOLD_RETRIES, чтобы драйвер
    ПРОПУСТИЛ его с пометкой, а не пересчитывал IS вслепую. Это и есть честное
    "названо числом, почему нет": IS не считался, тикет отменён.

БЕЗ ЗАПУСКА ДРАЙВЕРА. Скрипт только правит state; сам досчёт делает
walk_forward. Бэкап wf_state пишется рядом ПЕРВЫМ (.bak_t128), правка потом.

    python -X utf8 scripts/t128_resume_oos.py run_catalog/T58_EURGBP --dry-run
    python -X utf8 scripts/t128_resume_oos.py run_catalog/T58_EURGBP --apply
    python -X utf8 scripts/t128_resume_oos.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)

# ЗАВЕРШЁННЫХ карточек, а не файлов - урок мини-прогона EURGBP 22.08.
# Первый критерий считал .json-файлы, и fold2 с 35 файлами прошёл как "IS
# готов" -> walk_forward пометил campaign_empty: все 35 карточек были FAIL,
# кампанию отменили на середине, ни одного завершённого прогона. Прибор
# вернул невозможное (готов, а движок говорит пусто) - значит критерий врал.
# Порог = дефолтный top: чтобы OOS было из чего выбрать финалистов.
MIN_CARDS = 5             # столько ЗАВЕРШЁННЫХ карточек = IS реально годен
MAX_FOLD_RETRIES = 3      # держать синхронно с walk_forward.MAX_FOLD_RETRIES


def _cards(catalog: str) -> int:
    """Число ЗАВЕРШЁННЫХ карточек - у которых есть посчитанная метрика.

    FAIL-карточка (отменённая/упавшая кампания) физически есть файлом, но
    метрики в ней нет, и в OOS-финалисты она не годится."""
    n = 0
    if not catalog:
        return 0            # os.path.join(ROOT, "") is ROOT itself: never scan the repository root for cards
    # card_paths(dir_, pattern): the catalog is the DIRECTORY; passed second it became the glob pattern and
    # matched nothing, so plan() skipped every fold and --apply marked them campaign_failed (rv-drivers-2 D1)
    for p in cardfile.card_paths(os.path.join(ROOT, catalog)):
        if os.path.basename(p).startswith("_"):
            continue
        try:
            doc = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        tr = (doc.get("test_runs") or [{}])[0]
        m = tr.get("metrics") or tr
        if m.get("net_profit_liquidation") is not None or m.get("net_profit") is not None:
            n += 1
    return n


def _has_oos(fold: dict) -> bool:
    return bool(fold.get("oos_rows")) and not fold.get("oos_incomplete")


def plan(state: dict) -> list[tuple[str, str, str]]:
    """[(fold, действие, причина)] - что сделать с каждым незавершённым фолдом."""
    out = []
    for k in sorted(state.get("folds", {}), key=lambda x: int(x[4:])):
        v = state["folds"][k]
        if _has_oos(v):
            continue
        n = _cards(v.get("catalog", ""))
        if n >= MIN_CARDS:
            out.append((k, "oos", f"IS готов ({n} карточек) -> досчитать OOS"))
        else:
            out.append((k, "skip", f"IS пуст ({n} карточек) -> пометить недоступным"))
    return out


def apply(state: dict, actions: list) -> None:
    for k, act, _why in actions:
        if act == "oos":
            state["folds"][k]["phase"] = "oos"
        elif act == "skip":
            state["folds"][k]["phase"] = "campaign_failed"
            state["folds"][k]["retries"] = MAX_FOLD_RETRIES


def run(out_dir: str, do_apply: bool) -> int:
    sp = os.path.join(ROOT, out_dir, "wf_state.json")
    if not os.path.exists(sp):
        print(f"ОТКАЗ: нет {sp}")
        return 2
    state = json.load(open(sp, encoding="utf-8"))
    actions = plan(state)
    print(f"=== {out_dir}: {len(actions)} незавершённых фолдов")
    for k, act, why in actions:
        print(f"  {k}: {act.upper():5s} - {why}")
    n_oos = sum(1 for _, a, _ in actions if a == "oos")
    n_skip = sum(1 for _, a, _ in actions if a == "skip")
    print(f"  итого: досчитать OOS у {n_oos}, пометить недоступными {n_skip}")
    if not do_apply:
        print("  СУХОЙ ПРОГОН, state не тронут. Повторить с --apply.")
        return 0
    if not actions:
        print("  делать нечего")
        return 0
    bak = sp + ".bak_t128"
    if not os.path.exists(bak):        # первый бэкап не перетираем
        shutil.copy2(sp, bak)
        print(f"  бэкап: {bak}")
    apply(state, actions)
    tmp = sp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, sp)
    print(f"  записано: {sp}")
    return 0


def self_test() -> int:
    st = {"folds": {
        "fold0": {"catalog": "x", "oos_rows": [{"a": 1}]},              # готов
        "fold1": {"catalog": "y", "phase": "campaign_failed"},          # пуст
        "fold2": {"catalog": "z", "oos_rows": [{"a": 1}],
                  "oos_incomplete": True},                              # битый OOS
    }}
    # заглушим счётчик карточек: fold2 каталог "полон", fold1 пуст
    global _cards
    orig = _cards
    _cards = lambda c: {"x": 40, "y": 0, "z": 40}.get(c, 0)  # noqa: E731
    try:
        acts = plan(st)
    finally:
        _cards = orig
    d = {k: a for k, a, _ in acts}
    assert "fold0" not in d, "готовый фолд не трогаем"
    assert d.get("fold2") == "oos", "битый OOS с полным каталогом -> досчёт"
    assert d.get("fold1") == "skip", "пустой каталог -> пометить"
    apply(st, acts)
    assert st["folds"]["fold2"]["phase"] == "oos"
    assert st["folds"]["fold1"]["retries"] == MAX_FOLD_RETRIES
    print("самопроверка t128_resume_oos: OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out_dir", nargs="?", help="run_catalog/<NAME>")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.out_dir:
        ap.error("нужен out_dir или --self-test")
    return run(a.out_dir, a.apply and not a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
