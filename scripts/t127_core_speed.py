#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Скорость ОДНОГО ядра здесь против фермы, на одинаковой работе (T-127).

ЗАЧЕМ. Решение «менять ли ферму» упиралось в число, которого не было: во
сколько раз испытание идёт медленнее там, чем здесь. Всё, что говорилось про
потолок FARMNODE, было либо про ПАРАЛЛЕЛЬНОЕ поведение (лестница 17.08: КПД
падает до 72% на 48 воркерах), либо догадкой про механизм (QPI, турбо). Ни то
ни другое не отвечает «сколько стоит одно ядро».

ЧТО ИМЕННО МЕРИТСЯ. Один и тот же модуль (python_bridge.remote.remote_worker),
один и тот же конфиг, одно и то же окно, В ОДИНОЧКУ на каждой машине.
remote_worker годится обеим сторонам по построению: это тонкий адаптер над
канонической run_one_trial с require_cache=True и без единого импорта MT5.

ТРИ ЛОВУШКИ, ЗАКРЫТЫЕ ЗДЕСЬ ПО ПОСТРОЕНИЮ, а не памятью оператора:

1. ЗАНЯТАЯ МАШИНА. Замер «в одиночку» на ферме, где идёт партия, - это замер
   не скорости ядра, а конкуренции. Прибор СПРАШИВАЕТ у машины, есть ли на ней
   воркеры, и ОТКАЗЫВАЕТСЯ мерить, если есть. Клапан --allow-busy существует,
   но он печатает в шапку результата «мерено на занятой машине», чтобы число
   нельзя было потом процитировать как чистое.
2. ХОЛОДНЫЙ СТРАНИЧНЫЙ КЭШ. Первый прогон окна читает тики с диска, дальше они
   в памяти. Разница - разы. Поэтому первый повтор ВСЕГДА разогревочный и
   выбрасывается, и это сказано в выводе.
3. РАЗНАЯ РАБОТА. Конфиг лежит ЗДЕСЬ, в этом файле, а не берётся из карточки:
   run_catalog под .gitignore и подметается по расписанию, и бенчмарк, чья
   работа исчезла, не воспроизводится. Геометрия - плато кампании v5 из
   LAB_MANUAL (шаг 16-23 / тейк 21-22 / мульт 1.27-1.47 / ms 7).

    python -X utf8 scripts/t127_core_speed.py --where both --reps 3
    python -X utf8 scripts/t127_core_speed.py --where local --reps 1
    python -X utf8 scripts/t127_core_speed.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.fleet_policy import FARM_HOST, FARM_REPO  # noqa: E402

IDENTITY = os.path.join(os.path.expanduser("~"), ".ssh", "remote_ed25519")
SSH = ["ssh", "-i", IDENTITY, "-o", "BatchMode=yes", "-o", "ConnectTimeout=15"]

# ЭТАЛОННАЯ РАБОТА. Окно - стандартный рецепт лаборатории (LAB_MANUAL:
# "Default window: EURUSD 2025-01-01 -> 2025-06-01"), оно есть в кэше обеих
# машин внутри покрывающего EURUSD_2022-06-01_2026-07-28.
SYMBOL = "EURUSD"
DATE_FROM = "2025-01-01"
DATE_TO = "2025-06-01"

# Геометрия плато кампании v5 (LAB_MANUAL, раздел про пространство поиска).
# Полный конфиг не нужен: SupervisorConfig берёт остальные поля из своих
# умолчаний, а нам важно ОДИНАКОВОЕ на обеих сторонах, а не чемпионское.
CONFIG = {
    "grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 20,
    "take_proffit_base_pips_buy": 21, "take_proffit_base_pips_sell": 21,
    "multi_lots_factor_base_buy": 1.35, "multi_lots_factor_base_sell": 1.35,
    "mult_stop_base_buy": 7, "mult_stop_base_sell": 7,
    "max_lot_base_buy": 1.5, "max_lot_base_sell": 1.5,
    "adx_trend_threshold": 30.0, "adx_release_threshold": 25.0,
}

# Полный рецепт лаборатории - те же ключи, что несёт кампания.
RECIPE = ["--reference-deposit", "10000", "--grace-period-days", "21",
          "--direction", "both", "--check-stop-out", "--truncate-at-stop-out",
          "--account-leverage", "500", "--stop-out-level-percent", "50",
          "--enable-swap", "--enable-commission",
          "--delay-min-ms", "0", "--delay-max-ms", "0"]


def _sh(argv: list[str], timeout: int = 3600) -> tuple[int, str]:
    p = subprocess.run(argv, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def local_cpu() -> str:
    if os.name != "nt":
        return _sh(["bash", "-lc", "lscpu | grep 'Model name'"], 60)[1].strip()
    code, out = _sh(["powershell", "-NoProfile", "-Command",
                     "(Get-CimInstance Win32_Processor).Name"], 60)
    return out.strip().splitlines()[0] if out.strip() else "?"


def farm_cpu() -> str:
    code, out = _sh([*SSH, FARM_HOST,
                     "LC_ALL=C lscpu | grep 'Model name' | head -n 1"], 90)
    return out.strip() or "?"


# ПРОБА ЗАНЯТОСТИ, СОБРАННАЯ НА МЕСТЕ, И ЭТО НЕ КРАСИВОСТЬ.
#
# Первая редакция слала `pgrep -c -f remote_worker` и на ПУСТОЙ ферме честно
# возвращала 1: `pgrep -f` сравнивает с полной командной строкой, а строка
# нашей же обёртки `bash -c ... remote_worker ...` этому шаблону
# удовлетворяет. То есть проба находила САМУ СЕБЯ - ровно тот класс, который
# в этом проекте уже стоил двух ложных «процесс умер» и починки boot_recovery
# (T-028, T-093), и ловится он только тогда, когда ответ невозможен: ворота
# отказали мерить на машине с load average 0.32.
#
# Скобочный трюк `[r]emote_worker` тут НЕ годится как правило: он спасает,
# только если во всей команде нет ни одного простого вхождения строки, а это
# условие невидимо и ломается от соседней строки в том же вызове (проверено
# тут же: с диагностическим echo рядом трюк снова дал 1). Поэтому имя
# собирается в удалённой оболочке из кусков - тогда литерала нет в командной
# строке по построению, а не по внимательности.
_BUSY_PROBE = 'W=worker; pgrep -c -f "remote_$W" || true'


def farm_busy() -> int:
    """Сколько наших воркеров сейчас на ферме. -1 = спросить не удалось.

    Не «здорова ли ферма», а «чиста ли она для замера»: занятая машина даёт
    время конкуренции, а не время ядра, и молча выдаёт его за второе.
    """
    code, out = _sh([*SSH, FARM_HOST, _BUSY_PROBE], 90)
    if code != 0:
        return -1
    txt = out.strip().splitlines()
    try:
        return int(txt[-1]) if txt else 0
    except ValueError:
        return -1


def _cfg_file() -> str:
    fd, path = tempfile.mkstemp(prefix="t127_cfg_", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(CONFIG, f)
    return path


def time_local(reps: int) -> list[float]:
    cfg = _cfg_file()
    try:
        argv = [sys.executable, "-X", "utf8", "-m",
                "python_bridge.remote.remote_worker", cfg, SYMBOL,
                DATE_FROM, DATE_TO, *RECIPE]
        return _timed(argv, reps, cwd=ROOT)
    finally:
        os.unlink(cfg)


def time_farm(reps: int) -> list[float]:
    cfg = _cfg_file()
    remote_cfg = "/tmp/t127_cfg.json"
    try:
        code, out = _sh(["scp", "-i", IDENTITY, "-o", "BatchMode=yes",
                         cfg, f"{FARM_HOST}:{remote_cfg}"], 120)
        if code != 0:
            raise RuntimeError(f"не удалось положить конфиг на ферму: {out[:200]}")
        cmd = (f"cd {FARM_REPO} && ./venv/bin/python -m "
               f"python_bridge.remote.remote_worker {remote_cfg} {SYMBOL} "
               f"{DATE_FROM} {DATE_TO} " + " ".join(RECIPE))
        return _timed([*SSH, FARM_HOST, cmd], reps)
    finally:
        os.unlink(cfg)


def _timed(argv: list[str], reps: int, cwd: str | None = None) -> list[float]:
    """reps ЗАСЧИТАННЫХ повторов плюс один разогревочный перед ними."""
    out: list[float] = []
    for i in range(reps + 1):
        t0 = time.time()
        code, txt = _sh(argv if cwd is None else argv, timeout=7200)
        dt = time.time() - t0
        if code != 0:
            raise RuntimeError(f"испытание упало (код {code}): {txt[-400:]}")
        if i == 0:
            print(f"    разогрев (выброшен): {dt:.1f} с", flush=True)
            continue
        out.append(dt)
        print(f"    повтор {i}: {dt:.1f} с", flush=True)
    return out


def summarize(name: str, times: list[float]) -> dict:
    return {"где": name, "повторов": len(times),
            "медиана_с": round(statistics.median(times), 1),
            "мин_с": round(min(times), 1), "макс_с": round(max(times), 1)}


def self_test() -> int:
    """Проверяется АРИФМЕТИКА и отказ, а не движок.

    Самопроверка, которая гоняет настоящее испытание, стоила бы минут и
    поэтому не звалась бы никогда.
    """
    s = summarize("проба", [10.0, 12.0, 11.0])
    assert s["медиана_с"] == 11.0 and s["мин_с"] == 10.0 and s["макс_с"] == 12.0, s
    # отношение считается от медиан и НЕ падает на нуле
    assert ratio(20.0, 10.0) == 2.0
    assert ratio(20.0, 0.0) is None
    assert CONFIG["grid_step_base_pips_buy"] == CONFIG["grid_step_base_pips_sell"], \
        "эталонная работа обязана быть симметричной, иначе стороны несравнимы"
    # ПРОБА НЕ ДОЛЖНА НАХОДИТЬ САМУ СЕБЯ. Проверяется статически - иначе
    # проверка требовала бы фермы и не звалась бы никогда. Условие простое:
    # в командной строке пробы нет литерала, который она ищет.
    assert "remote_worker" not in _BUSY_PROBE, (
        "проба занятости содержит искомый литерал и найдёт собственную "
        "обёртку: на пустой ферме вернёт 1 и ворота откажут навсегда")
    assert "pgrep" in _BUSY_PROBE and "remote_$W" in _BUSY_PROBE, \
        "проба перестала спрашивать про воркеров"
    print("самопроверка t127: OK")
    return 0


def ratio(slow: float, fast: float) -> float | None:
    return None if not fast else round(slow / fast, 2)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--where", choices=("local", "farm", "both"), default="both")
    ap.add_argument("--reps", type=int, default=3,
                    help="засчитанных повторов на сторону (плюс разогрев)")
    ap.add_argument("--allow-busy", action="store_true",
                    help="мерить ферму, даже если на ней идут воркеры "
                         "(число будет помечено как грязное)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()

    print("=" * 68)
    print("СКОРОСТЬ ЯДРА: одно и то же испытание в одиночку на каждой машине")
    print("=" * 68)
    print(f"работа: {SYMBOL} {DATE_FROM}..{DATE_TO}, геометрия плато v5, "
          f"полный рецепт")
    rows, dirty = [], False

    if args.where in ("farm", "both"):
        busy = farm_busy()
        if busy != 0:
            msg = (f"на ферме {busy} воркеров" if busy > 0 else
                   "не удалось спросить ферму о занятости")
            if not args.allow_busy:
                print(f"ОТКАЗ: {msg}. Замер в одиночку на занятой машине - это "
                      f"время конкуренции, а не время ядра. Дождитесь окна или "
                      f"передайте --allow-busy (число будет помечено грязным).")
                return 2
            dirty = True
            print(f"ВНИМАНИЕ: {msg}, число ГРЯЗНОЕ")

    if args.where in ("local", "both"):
        print(f"\nздесь: {local_cpu()}")
        rows.append(summarize("здесь", time_local(args.reps)))
    if args.where in ("farm", "both"):
        print(f"\nферма: {farm_cpu()}")
        r = summarize("ферма" + (" (ГРЯЗНОЕ)" if dirty else ""),
                      time_farm(args.reps))
        rows.append(r)

    print("\n" + "-" * 68)
    for r in rows:
        print(f"  {r['где']:20s} медиана {r['медиана_с']:7.1f} с   "
              f"(мин {r['мин_с']}, макс {r['макс_с']}, n={r['повторов']})")
    if len(rows) == 2:
        k = ratio(rows[1]["медиана_с"], rows[0]["медиана_с"])
        print(f"\n  ОТНОШЕНИЕ ферма/здесь: {k}"
              + ("   <- ГРЯЗНОЕ, ферма была занята" if dirty else ""))
        print("  Больше 1 значит: одно ядро фермы МЕДЛЕННЕЕ здешнего.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
