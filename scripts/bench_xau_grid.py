# -*- coding: utf-8 -*-
"""Бенчмарк XAUUSD (отложенный план STATE, запущен 2026-07-10): перебор
двух параметров на xau.set - GridStep L1 80..120 шаг 5 (9 значений) x
MaxLotCoef 0.8..19.8 шаг 0.5 + 20.0 (40 значений) = 360 комбинаций.

Рецепт прогона: fast-интерливинг (#8), КОПИЛКА (ledger_sweep=True - лоты/
гарды/SO видят активный баланс; с реальным MT5 напрямую не сверяется),
SO=50%, swap+commission из спеки XAUUSD, delay 0/0, депозит $10000,
плечо 1:500, судимое окно 2022-01-01..2025-01-01 (FinalGridDate), тики
до 2025-04-01 (90 дней грейса хвостам).

Резюмируемость: карточка-сайдкар на комбинацию в
run_catalog/BENCH_XAU_GRID/gs<...>_ml<...>.json (атомарная запись);
существование проверяется В ЦИКЛЕ выдачи (урок шардов #8). Шардинг между
машинами: --shards "0,1" --of 5 берёт комбинации i % of in shards по
СТАБИЛЬНОМУ списку.

Размер пула НАТИВНЫЙ (--workers 0, дефолт): первая комбинация гоняется
в родительском процессе как калибровка, из её пикового RSS минус
шаренная mmap-часть сайдкаров считается приватная стоимость воркера,
пул = свободная RAM x0.85 / стоимость (кампанийная формула
300+80МБ/Мтиков здесь не годится: 186М тиков живут mmap'ом и шарятся
между воркерами - она переоценила бы на порядок).

Запуск (детачнуто из PowerShell, не из harness-bg):
  локально:  python scripts/bench_xau_grid.py --shards 0,1 --of 5
  FARMNODE:     python3 scripts/bench_xau_grid.py --shards 2,3,4 --of 5
Отчёт: python scripts/bench_xau_grid.py --report
"""
import argparse
import dataclasses
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SYMBOL = "XAUUSD"
DATE_FROM = datetime(2022, 1, 1)
DATE_TO = datetime(2025, 1, 1)      # судимое окно (FinalGridDate)
FETCH_TO = datetime(2025, 4, 1)     # +90 дней грейса
DEPOSIT = 10000.0
SET_REL = os.path.join("sets", "Сеты с рабочего стола", "Xauusd", "xau.set")
OUT_DIR = os.path.join(ROOT, "run_catalog", "BENCH_XAU_GRID")


def _set_path() -> str:
    """Полный путь к xau.set: штатное место в библиотеке сетов, либо копия
    в корне (FARMNODE - rsync-копия без sets/, туда set просто scp-ится)."""
    for cand in (os.path.join(ROOT, SET_REL), os.path.join(ROOT, "xau.set")):
        if os.path.exists(cand):
            return cand
    raise FileNotFoundError(f"xau.set не найден ни в {SET_REL}, ни в корне {ROOT}")

GRID_STEPS = list(range(80, 125, 5))                       # 9 значений
MAX_LOTS = [round(0.8 + 0.5 * k, 1) for k in range(39)] + [20.0]  # 40 значений


def combos():
    return [(gs, ml) for gs in GRID_STEPS for ml in MAX_LOTS]


def _card_path(gs, ml):
    return os.path.join(OUT_DIR, f"gs{gs}_ml{ml:g}.json")


# --- worker side ---
_CTX = {}


def _derived_paths() -> dict:
    return {"spread_points": os.path.join(OUT_DIR, "_derived_spread_points.npy"),
            "bar_range_pips": os.path.join(OUT_DIR, "_derived_bar_range.npy"),
            "minutes_i64": os.path.join(OUT_DIR, "_derived_minutes.npy")}


def _ensure_derived() -> None:
    """Родитель ОДИН РАЗ считает производные массивы (spread, bar_range)
    по ленте и кладёт npy рядом с карточками; воркеры читают mmap'ом."""
    import numpy as np
    from python_bridge import symbol_spec, tick_cache
    from python_bridge.engine.fills import compute_running_bar_range_pips
    from python_bridge.set_converter import convert_file

    paths = _derived_paths()
    conv = convert_file(_set_path(), strict=True)
    spec = symbol_spec.load(SYMBOL)
    need_bar = conv.short_settings.vol_candle_max_size != 0
    todo = {k: p for k, p in paths.items()
            if not os.path.exists(p) and (k != "bar_range_pips" or need_bar)}
    if not todo:
        return
    ticks = tick_cache.load_or_fetch_mmap(SYMBOL, DATE_FROM, FETCH_TO, require_cache=True)
    for name, path in todo.items():
        if name == "spread_points":
            arr = np.rint((ticks["ask"].to_numpy() - ticks["bid"].to_numpy()) / spec.point)
        elif name == "minutes_i64":
            # минутные ключи SO-чека: int64-вью // 60e9 == astype-цепочка
            arr = ticks["time"].values.view("i8") // 60_000_000_000
        else:
            arr = compute_running_bar_range_pips(
                ticks, conv.short_settings.vol_candle_timeframe_minutes, spec.pip_size)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "wb") as f:
            np.save(f, np.ascontiguousarray(arr))
        os.replace(tmp, path)
        print(f"[derived] {os.path.basename(path)} готов", flush=True)


def _init_worker():
    import numpy as np
    from python_bridge import symbol_spec, tick_cache
    from python_bridge.engine.fills import compute_running_bar_range_pips
    from python_bridge.set_converter import convert_file

    conv = convert_file(_set_path(), strict=True)
    _CTX["conv"] = conv
    spec = symbol_spec.load(SYMBOL)
    _CTX["spec"] = spec
    _CTX["pip_size"] = tick_cache.load_pip_size(SYMBOL)
    ticks = tick_cache.load_or_fetch_mmap(SYMBOL, DATE_FROM, FETCH_TO, require_cache=True)
    _CTX["ticks"] = ticks
    _CTX["final"] = np.datetime64(DATE_TO.isoformat())
    # производные пер-тиковые массивы НЕ зависят от перебираемых gs/ml:
    # считаются ОДИН РАЗ НА МАШИНУ (npy готовит _ensure_derived в
    # родителе), воркеры мапят их mmap'ом как тики - одна физическая
    # копия на машину. Пересчёт на каждый прогон стоил гигабайты
    # транзиентов (peak 18ГБ при steady ~9 - душил нативный пул FARMNODE).
    _CTX["derived"] = {
        name: np.load(path, mmap_mode="r")
        for name, path in _derived_paths().items() if os.path.exists(path)
    }


def _run_combo(args):
    gs, ml = args
    import numpy as np
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import GateTimers
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
    from python_bridge import provenance

    conv, spec, pip_size = _CTX["conv"], _CTX["spec"], _CTX["pip_size"]
    ticks, final = _CTX["ticks"], _CTX["final"]

    gates = GateTimers()

    def make(is_buy):
        base = conv.long_settings if is_buy else conv.short_settings
        settings = dataclasses.replace(base, grid_step=gs, max_lot=ml, final_stop_trading=final)
        extra = {} if SYMBOL == "EURUSD" else {"point_size": spec.point}
        eng = VectorizedTickGridEngine(
            settings, pip_size=pip_size, contract_size=spec.usd_per_unit_per_lot,
            is_buy=is_buy, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=500, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            margin_hedged=spec.margin_hedged or None, collect_float_curve=False, **extra,
        )
        eng._precomputed_derived = _CTX["derived"]  # один расчёт на воркера
        return eng

    t0 = time.time()
    short_eng, long_eng = make(False), make(True)
    short_cycles, long_cycles = run_interleaved_fast(
        short_eng, long_eng, ticks, account_guards=conv.guards, deposit=DEPOSIT,
        stop_out_level_percent=50.0, ledger_sweep=True,
    )
    all_cycles = short_cycles + long_cycles
    closed = [c for c in all_cycles if c.closed]
    open_snap = [c for c in all_cycles if not c.closed]

    card = {
        "bench": "BENCH_XAU_GRID", "set": SET_REL, "symbol": SYMBOL,
        "window": [DATE_FROM.isoformat(), DATE_TO.isoformat()],
        "fetch_to": FETCH_TO.isoformat(),
        "recipe": {"mode": "fast_interleaved+piggy", "stop_out": 50.0,
                   "swap": True, "commission": True, "delay_ms": [0, 0],
                   "deposit": DEPOSIT, "leverage": 500},
        "grid_step": gs, "max_lot_coef": ml,
        "closed_cycles": len(closed),
        "closed_profit": round(sum(c.profit for c in closed), 2),
        "open_floating": round(sum(c.profit for c in open_snap), 2),
        "withdrawn": round(short_eng.ledger_withdrawn, 2),
        "active_balance": round(short_eng.ledger_active_balance, 2),
        # итог копилки: что на руках (выведено + активный счёт + плавающее)
        # минус вложенное
        "piggy_total": round(short_eng.ledger_withdrawn + short_eng.ledger_active_balance
                             + sum(c.profit for c in open_snap) - DEPOSIT, 2),
        "stopped_out_at": str(short_eng.stopped_out_at) if short_eng.stopped_out_at is not None else None,
        "elapsed_sec": round(time.time() - t0, 1),
        "provenance": provenance.engine_fingerprint(engine="fast_interleaved"),
    }
    card = provenance.seal(card)

    path = _card_path(gs, ml)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(card, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return gs, ml, card["piggy_total"], card["stopped_out_at"], card["elapsed_sec"]


def _peak_rss_bytes() -> int:
    """Пиковый RSS ЭТОГО процесса, кроссплатформенно."""
    if sys.platform == "win32":
        import psutil
        return psutil.Process().memory_info().peak_wset
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


def _sidecar_bytes() -> int:
    """Все mmap-шаренные байты (тики + производные): страницы считаются в
    RSS каждого процесса, но физически живут в page cache ОДИН раз на
    машину - формула пула обязана их вычитать целиком."""
    from python_bridge import tick_cache
    base = tick_cache._cache_path(SYMBOL, DATE_FROM, FETCH_TO, tick_cache._DEFAULT_CACHE_DIR)
    paths = [base + sfx for sfx, _ in tick_cache._SIDECARS]
    paths += list(_derived_paths().values())
    return sum(os.path.getsize(p) for p in paths if os.path.exists(p))


def run(shards, of, workers):
    os.makedirs(OUT_DIR, exist_ok=True)
    _ensure_derived()
    todo = [(i, c) for i, c in enumerate(combos()) if i % of in shards]
    print(f"[bench] {len(todo)} of {len(combos())} combos on shards {shards}/{of}", flush=True)

    import multiprocessing as mp
    done = skipped = 0
    pending = []
    for i, (gs, ml) in todo:
        # существование карточки: резюм своей машины; шарды машин дизъюнктны
        if os.path.exists(_card_path(gs, ml)):
            skipped += 1
            continue
        pending.append((gs, ml))
    if not pending:
        print(f"[bench] nothing to do ({skipped} cards already present)", flush=True)
        return
    # LPT-порядок (урок простоя FARMNODE 21:00 10.07): длинные задания -
    # ПЕРВЫМИ. Низкий MaxLotCoef = выживание всего окна = самые долгие
    # комбинации; стартовав первыми, они не оставляют часовой хвост на
    # пустой машине, быстрые смерти заполняют дыры.
    pending.sort(key=lambda c: (c[1], c[0]))
    if workers <= 0:
        # пул сразу от формулы пола: после выноса минутного массива в
        # mmap приватная стоимость воркера ~1.2ГБ (замер htop 10.07:
        # RES 6.0GB при SHR 4.5GB = 1.5GB приватных ЕЩЁ С минутным
        # массивом). Кап 48 - недогруз FARMNODE (12 из 120 ядер) пойман
        # пользователем дважды.
        import multiprocessing
        import psutil
        budget = psutil.virtual_memory().available * 0.85 - _sidecar_bytes()
        workers = int(max(1, min(multiprocessing.cpu_count() - 2, 48,
                                 budget // int(1.2 * 2**30))))
        print(f"[pool] нативный расчёт без калибровки: avail-budget "
              f"{budget / 2**30:.1f}GB -> {workers} workers", flush=True)
    print(f"[bench] {len(pending)} combos on {workers} workers", flush=True)
    with mp.get_context("spawn").Pool(workers, initializer=_init_worker) as pool:
        for gs, ml, piggy, so, sec in pool.imap_unordered(_run_combo, pending):
            done += 1
            so_mark = f" SO@{so}" if so else ""
            print(f"[bench] gs={gs} ml={ml:g}: piggy_total={piggy:+.2f}{so_mark} "
                  f"({sec:.0f}s) [{done}/{len(pending) + 1}]", flush=True)
    print(f"[bench] finished: {done} ran, {skipped} already had cards", flush=True)


def report():
    from python_bridge import provenance
    cards = []
    for gs, ml in combos():
        p = _card_path(gs, ml)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                card = json.load(f)
            if not provenance.verify_card(card):
                print(f"!! порченая карточка: {p}")
                continue
            cards.append(card)
    print(f"{len(cards)}/{len(combos())} карточек\n")
    if not cards:
        return
    survived = [c for c in cards if not c["stopped_out_at"]]
    print(f"выжило (без SO за 2022-2024): {len(survived)}/{len(cards)}")
    top = sorted(survived, key=lambda c: -c["piggy_total"])[:15]
    print("\nТОП-15 выживших по piggy_total:")
    for c in top:
        print(f"  gs={c['grid_step']:>3} ml={c['max_lot_coef']:>4} "
              f"piggy={c['piggy_total']:>+10.2f} withdrawn={c['withdrawn']:>+10.2f} "
              f"active={c['active_balance']:>8.2f} float={c['open_floating']:>+9.2f} "
              f"cycles={c['closed_cycles']}")
    dead = sorted((c for c in cards if c["stopped_out_at"]), key=lambda c: c["stopped_out_at"])
    if dead:
        print(f"\nубитые SO: {len(dead)}; самые ранние смерти:")
        for c in dead[:5]:
            print(f"  gs={c['grid_step']:>3} ml={c['max_lot_coef']:>4} SO@{c['stopped_out_at']} "
                  f"piggy={c['piggy_total']:>+10.2f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--shards", default="0", help='напр. "0,1" - индексы шардов этой машины')
    ap.add_argument("--of", type=int, default=1, help="всего шардов")
    ap.add_argument("--workers", type=int, default=0,
                    help="0 (дефолт) = нативный расчёт: калибровочная комбинация меряет "
                         "пиковый RSS, пул = свободная RAM x0.85 / приватная стоимость воркера")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if args.report:
        report()
        return
    shards = {int(s) for s in args.shards.split(",")}
    run(shards, args.of, args.workers)


if __name__ == "__main__":
    main()
