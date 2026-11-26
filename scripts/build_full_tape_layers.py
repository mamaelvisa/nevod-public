# -*- coding: utf-8 -*-
"""Достроить слой спреда (sp_*) на ПОЛНОЙ ленте каждой ноги ЗАРАНЕЕ, по одному процессу.

ЗАЧЕМ (13.09.2026, T-287/T-263). Под полной нагрузкой (46 воркеров) кампания встала не в
пуле, а на диске: воркеры одной ноги одновременно просили слой спреда, один взял замок и
строил его, остальные 35 ждали, не дождались - и каждый ушёл в приватный пересчёт, то
есть писал СВОЮ пару memmap полной длины (spread_prep.py:119-121). /data терял 2.5 ГБ за
20 с (91 -> 43 ГБ, до нуля меньше шести минут - класс T-250); после kill место вернулось
разом. Слой был построен только у AUDCAD, у 11 ног его не было - перезапуск повторил бы
стадо на каждой ноге.

ЛЕЧЕНИЕ ТО ЖЕ, ЧТО У САЙДКАРОВ УТРОМ: построить один раз, последовательно, до кампании.
prepare_spread_arrays сама пишет слой под замком и сама же отдаёт готовый, если он есть,
поэтому воркерам после этого строить будет нечего. Тег слоя выводится теми же функциями,
что у воркера (spread_prep._tag от pad/force/max_spread/bit_mult), и обязан совпасть с
уже построенным бит в бит - у AUDCAD 13.09 совпал: sp_p0d3_f0_m50d0_b10d0.

ПАРАМЕТРЫ ПЕРЕДАЮТСЯ ЯВНО (--pad, --max-spread, --force): на ферме нет run_catalog с
чемпионскими конфигами, поэтому значения считаются ЛОКАЛЬНО (--plan печатает их и команду
для фермы), а на ферме применяются как есть. Дисковый предохранитель тот же: не начинать
ногу, если после неё останется меньше порога.

    python -X utf8 scripts/build_full_tape_layers.py --plan --profile robo       # локально
    python -X utf8 scripts/build_full_tape_layers.py --apply --pad 0.3 --max-spread 50 \\
        --symbols AUDCAD,...                                                    # на ферме
    python -X utf8 scripts/build_full_tape_layers.py --self-test
"""
import argparse
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

FREE_FLOOR_MB = 12000
SYMBOLS = ["AUDCAD", "AUDNZD", "CADCHF", "EURCAD", "EURCHF", "EURGBP",
           "EURUSD", "GBPCHF", "GBPUSD", "NZDCAD", "NZDUSD", "USDCAD"]


def layer_tag(pad: float, force: bool, max_spread: float, pip_size: float) -> str:
    """Тот же тег, что построит воркер: та же функция, те же входы."""
    from python_bridge.engine.spread_prep import _tag
    point = pip_size / 10.0
    bit_mult = max(1, int(round(pip_size / point)))
    return _tag(float(pad), bool(force) and float(max_spread or 0) > 0, float(max_spread), bit_mult)


def layer_paths(parquet_path: str, tag: str) -> tuple:
    return (parquet_path + ".%s.bid.npy" % tag, parquet_path + ".%s.ask.npy" % tag)


def free_mb(path: str) -> float:
    return shutil.disk_usage(path).free / (1024.0 * 1024.0)


def plan_rows(cache_dir: str, symbols: list, pad: float, force: bool, max_spread: float) -> list:
    """[(символ, parquet, тег, построен ли, оценка МБ)] - что предстоит."""
    from build_full_tape_sidecars import widest_windows
    from python_bridge import tick_cache
    out = []
    wide = widest_windows(cache_dir)
    for s in symbols:
        if s not in wide:
            out.append((s, None, None, False, 0.0))
            continue
        p = wide[s][0]
        pip = float(tick_cache.load_pip_size(s, cache_dir))
        tag = layer_tag(pad, force, max_spread, pip)
        b, a = layer_paths(p, tag)
        # ГОТОВ = ЕСТЬ И ТОГО ЖЕ РАЗМЕРА, что bid.npy: 13.09 слой AUDCAD был ужат до длины
        # среза (437 МБ вместо 1 061), и проверка по одному наличию назвала бы его готовым.
        want = os.path.getsize(p + ".bid.npy") if os.path.exists(p + ".bid.npy") else -1
        built = (os.path.exists(b) and os.path.exists(a)
                 and os.path.getsize(b) == want and os.path.getsize(a) == want)
        # слой = две float64-копии длины ленты = 2 x размер bid.npy
        est = 2.0 * os.path.getsize(p + ".bid.npy") / (1024.0 * 1024.0) if os.path.exists(p + ".bid.npy") else 0.0
        out.append((s, p, tag, built, est))
    return out


def build_one(symbol: str, parquet_path: str, cache_dir: str, pad: float, force: bool,
              max_spread: float) -> tuple:
    """Построить слой ноги той же дорогой, что воркер. (секунд, тег, готов ли)."""
    import re
    import datetime as dt
    from python_bridge import tick_cache
    from python_bridge.engine.spread_prep import prepare_spread_arrays
    m = re.match(r"^([A-Z0-9]+)_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_", os.path.basename(parquet_path))
    d0, d1 = dt.datetime.fromisoformat(m.group(2)), dt.datetime.fromisoformat(m.group(3))
    t0 = time.time()
    ticks = tick_cache.load_or_fetch_mmap(symbol, d0, d1, cache_dir=cache_dir, require_cache=True)
    bids, asks = ticks["bid"].values, ticks["ask"].values
    pip = float(tick_cache.load_pip_size(symbol, cache_dir))
    point = pip / 10.0
    bit_mult = max(1, int(round(pip / point)))
    prepare_spread_arrays(bids, asks, float(pad), pip, bool(force) and float(max_spread) > 0,
                          float(max_spread), bit_mult, point)
    tag = layer_tag(pad, force, max_spread, pip)
    b, a = layer_paths(parquet_path, tag)
    return time.time() - t0, tag, os.path.exists(b) and os.path.exists(a)


def self_test() -> int:
    # ТЕГ СОВПАДАЕТ С ТЕМ, ЧТО ПОСТРОИЛ ВОРКЕР 13.09 (эталон снят с фермы)
    assert layer_tag(0.3, False, 50, 0.0001) == "sp_p0d3_f0_m50d0_b10d0", layer_tag(0.3, False, 50, 0.0001)
    # force без max_spread - не force: та же логика, что у воркера
    assert layer_tag(0.3, True, 0, 0.0001) == "sp_p0d3_f0_m0d0_b10d0"
    # JPY-подобный pip даёт другой bit_mult только если point не pip/10 - здесь всегда 10
    assert layer_tag(0.3, False, 50, 0.01).endswith("_b10d0")
    # ПЛАН НЕ ВКЛЮЧАЕТ ГОТОВОЕ И НЕ ПРИДУМЫВАЕТ НОГИ, которых в кэше нет.
    # Байты фикстуры делаются bytes(n) - без строковых экранирований вовсе: две
    # редакции подряд ломались на них (NUL в исходнике, потом двойной backslash).
    import tempfile
    d = tempfile.mkdtemp()
    base = os.path.join(d, "EURUSD_2022-06-01_2026-07-15_abc123.parquet")
    open(base, "w").close()
    with open(base + ".bid.npy", "wb") as fh:
        fh.write(bytes(8000))
    # локально спеки лежат реестром tick_cache/pip_sizes.json, а не по каталогам
    shutil.copy(os.path.join(ROOT, "tick_cache", "pip_sizes.json"), os.path.join(d, "pip_sizes.json"))
    rows = plan_rows(d, ["EURUSD", "NOPE"], 0.3, False, 50)
    assert rows[0][0] == "EURUSD" and rows[0][3] is False and rows[0][4] > 0, rows[0]
    assert rows[1][1] is None, rows[1]
    for q in layer_paths(base, rows[0][2]):
        open(q, "w").close()
    # ПУСТОЙ ФАЙЛ - НЕ ГОТОВ: размер обязан совпасть с bid.npy (урок ужатого слоя AUDCAD)
    assert plan_rows(d, ["EURUSD"], 0.3, False, 50)[0][3] is False
    for q in layer_paths(base, rows[0][2]):
        with open(q, "wb") as fh:
            fh.write(bytes(8000))
    assert plan_rows(d, ["EURUSD"], 0.3, False, 50)[0][3] is True
    print("самопроверка build_full_tape_layers: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache-dir", default="/data/tick_cache")
    ap.add_argument("--symbols", default=",".join(SYMBOLS))
    ap.add_argument("--profile", default="robo", help="для --plan локально: откуда взять pad")
    ap.add_argument("--pad", type=float, default=None)
    ap.add_argument("--max-spread", type=float, default=50.0)
    ap.add_argument("--force", type=int, default=0)
    ap.add_argument("--floor-mb", type=float, default=FREE_FLOOR_MB)
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    syms = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]
    pad = a.pad
    if pad is None:
        # локально: тот же pad, что положит в конфиг драйвер (t260_daily_runner.pad_for)
        import t260_daily_runner as dr
        dr.PROFILE = a.profile
        pads = {s: float(dr.pad_for(s)) for s in syms}
        if len(set(pads.values())) != 1:
            print("У ног РАЗНЫЙ пад - строить надо по одной с --pad: %s" % pads)
            return 2
        pad = next(iter(pads.values()))
    cache_dir = a.cache_dir if os.path.isdir(a.cache_dir) else os.path.join(ROOT, "tick_cache")
    rows = plan_rows(cache_dir, syms, pad, bool(a.force), a.max_spread)
    todo = [r for r in rows if r[1] and not r[3]]
    print("КЭШ %s | pad %.1f force %d max_spread %.0f | свободно %.0f МБ | порог %.0f МБ"
          % (cache_dir, pad, int(bool(a.force)), a.max_spread, free_mb(cache_dir), a.floor_mb))
    for s, p, tag, built, est in rows:
        print("  %-7s %s" % (s, "ленты нет в кэше" if p is None else
                              ("готов %s" % tag if built else "строить %s, около %.0f МБ" % (tag, est))))
    print("к достройке: %d ног, около %.0f МБ" % (len(todo), sum(r[4] for r in todo)))
    if not a.apply:
        print("\nэто план. На ферме: python -X utf8 scripts/build_full_tape_layers.py --apply "
              "--pad %.1f --max-spread %.0f --force %d --symbols %s" % (pad, a.max_spread, int(bool(a.force)), ",".join(syms)))
        return 0
    done = 0
    for s, p, tag, built, est in todo:
        left = free_mb(cache_dir)
        if left - est < a.floor_mb:
            print("СТОП перед %s: свободно %.0f МБ, нога просит %.0f, порог %.0f (том до нуля не доводим)"
                  % (s, left, est, a.floor_mb))
            break
        try:
            sec, got_tag, ok = build_one(s, p, cache_dir, pad, bool(a.force), a.max_spread)
        except Exception as e:                                     # noqa: BLE001
            print("  %-7s НЕ вышло: %s: %s" % (s, type(e).__name__, str(e)[:100]))
            continue
        done += 1 if ok else 0
        print("  %-7s %s за %.0f с, тег %s, свободно %.0f МБ" % (s, "готов" if ok else "НЕ ПОЯВИЛСЯ", sec, got_tag, free_mb(cache_dir)))
    print("достроено ног: %d из %d" % (done, len(todo)))
    return 0 if done == len(todo) else 1


if __name__ == "__main__":
    sys.exit(main())
