#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-154 (halves 1-2): a per-symbol catalogue of crash windows, and a replay
of one config card through its own symbol's crashes.

WHY. The fold9 gold lesson (T-149): the leg with the highest IS recF died
against a historical $946 crash its own IS window never contained. A ceiling
gate built from IS baskets cannot catch that BY CONSTRUCTION (FINDINGS 24.08).
So the stress must come from the symbol's OWN worst tape, not from the
sample the optimizer already saw - minutes instead of a full walk-forward.

WHAT A CRASH IS HERE, exactly, so the number is reproducible: over every H1
window of 5, 10, 15, 20 or 30 days (a "day" is 24 H1 bars - trading days, the
same convention t145_prescreen uses when it calls 120 bars five days; the
PRINTED dates are real timestamps, so the calendar span is wider), the drop is
max(running_max(high) - low) inside that window, and the rise is
max(high - running_min(low)). Windows are slid one day at a time, then the top
five are taken GREEDILY by depth with no two selected windows overlapping in
bars. Depth is quoted in pips (pip from the symbol's own spec.json, the same
two lines t120_tiny_tp.spread_and_commission uses); speed is depth divided by
the calendar days actually elapsed between the peak bar and the trough bar.

NOT claimed: that these five windows are the worst the symbol can do. They are
the worst it DID do inside the cached H1 tape, whose span is printed beside
every symbol - a floor on the stress, never a bound on it.

    python -X utf8 scripts/t154_crash_catalog.py                 # all symbols
    python -X utf8 scripts/t154_crash_catalog.py --symbol EURCAD --force
    python -X utf8 scripts/t154_crash_catalog.py --replay CARD.json EURCAD
    python -X utf8 scripts/t154_crash_catalog.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_DIR = os.path.join(ROOT, "run_catalog", "CRASH_CATALOG")
CATALOG = os.path.join(OUT_DIR, "catalog.json")

BARS_PER_DAY = 24               # an H1 "day"; see the module docstring
LENGTHS_DAYS = (5, 10, 15, 20, 30)
TOP_N = 5
DEPOSIT = 10000.0


# --------------------------------------------------------------- loading

def h1_ohlc(symbol: str):
    """Widest cached H1 tape for the symbol, or None.

    Copied from scripts/t145_prescreen.py:h1_ohlc; the ONE change is the
    "time" column - the catalogue prints dates, the prescreen did not."""
    import glob as g
    import pandas as pd
    best, best_span = None, -1
    for p in g.glob(os.path.join(ROOT, "tick_cache", f"{symbol}_H1_*_rates.parquet")):
        m = re.search(r"_H1_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_", p)
        if not m:
            continue
        span = (int(m.group(2)[:4]) * 12 + int(m.group(2)[5:7])) - \
               (int(m.group(1)[:4]) * 12 + int(m.group(1)[5:7]))
        if span > best_span:
            best, best_span = p, span
    if best is None:
        return None, None
    try:
        return pd.read_parquet(best, columns=["time", "high", "low", "close"]), best
    except Exception as e:                                   # noqa: BLE001
        print(f"  {symbol}: H1 повреждён ({str(e)[:60]})")
        return None, None


def pip_of(symbol: str):
    """Pip size from the symbol's own spec.json, or None if there is no spec.

    Same two lines as t120_tiny_tp.spread_and_commission - digits/point, with
    the 3/5-digit broker convention. None is returned honestly instead of a
    guess: a pip inferred from price magnitude would be a derived number
    posing as a measured one."""
    spec_p = os.path.join(ROOT, "tick_cache", symbol, "spec.json")
    if not os.path.exists(spec_p):
        return None
    spec = json.load(open(spec_p, encoding="utf-8"))
    digits = int(spec["digits"])
    point = float(spec["point"])
    return point * (10 if digits in (3, 5) else 1)


def symbols_with_h1():
    out = set()
    for p in glob.glob(os.path.join(ROOT, "tick_cache", "*_H1_*_rates.parquet")):
        base = os.path.basename(p)
        out.add(base.split("_H1_")[0])
    return sorted(out)


# --------------------------------------------------------------- scanning

def episodes(high, low, kind: str):
    """All (depth, i0, i1, peak, trough) candidates over the sliding windows.

    kind "drop": depth = max(running_max(high) - low) inside the window.
    kind "rise": depth = max(high - running_min(low)).
    Indices are absolute bar positions; the window is [i0, i1)."""
    import numpy as np
    h = np.asarray(high, dtype=float)
    lo = np.asarray(low, dtype=float)
    n = len(h)
    out = []
    for days in LENGTHS_DAYS:
        L = days * BARS_PER_DAY
        if L >= n:
            continue
        for i in range(0, n - L + 1, BARS_PER_DAY):
            hw = h[i:i + L]
            lw = lo[i:i + L]
            if kind == "drop":
                excursion = np.maximum.accumulate(hw) - lw
                q = int(np.argmax(excursion))
                p = int(np.argmax(hw[:q + 1]))
            else:
                excursion = hw - np.minimum.accumulate(lw)
                q = int(np.argmax(excursion))
                p = int(np.argmin(lw[:q + 1]))
            out.append((float(excursion[q]), i, i + L, i + p, i + q))
    return out


def pick_top(cands, top_n: int = TOP_N):
    """Greedy by depth, rejecting any window that overlaps one already taken.

    Depth cannot shrink when a window grows, so a long window containing a
    short one always ties or wins it. The tie-break is therefore deliberate
    and not left to loop order: EQUAL depth goes to the SHORTER window, since
    the same crash costs less to replay and is dated more tightly."""
    taken = []
    for depth, i0, i1, p, q in sorted(cands, key=lambda x: (-x[0], x[2] - x[1])):
        if any(i0 < b and a < i1 for _d, a, b, _p, _q in taken):
            continue
        taken.append((depth, i0, i1, p, q))
        if len(taken) >= top_n:
            break
    return taken


def _iso(ts) -> str:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def build_events(times, high, low, pip, kind: str):
    """Top-N non-overlapping episodes as JSON-ready dicts."""
    rows = []
    for depth, i0, i1, p, q in pick_top(episodes(high, low, kind)):
        t_p, t_q = int(times[p]), int(times[q])
        elapsed_days = max((t_q - t_p) / 86400.0, 1.0 / 24.0)
        depth_pips = None if pip is None else depth / pip
        rows.append({
            "kind": kind,
            "start": _iso(times[i0]),
            "end": _iso(times[min(i1, len(times) - 1)]),
            "bars": int(i1 - i0),
            "window_days": int((i1 - i0) // BARS_PER_DAY),
            "peak": _iso(t_p) if kind == "drop" else None,
            "trough": _iso(t_q) if kind == "drop" else None,
            "low_bar": _iso(t_p) if kind == "rise" else None,
            "high_bar": _iso(t_q) if kind == "rise" else None,
            "elapsed_days": round(elapsed_days, 2),
            "depth_price": round(depth, 6),
            "depth_pips": None if depth_pips is None else round(depth_pips, 1),
            "speed_pips_per_day": (None if depth_pips is None
                                   else round(depth_pips / elapsed_days, 1)),
        })
    return rows


def catalog_symbol(symbol: str) -> dict:
    """One symbol's catalogue entry, or {"error": ...} - never a silent skip."""
    df, src = h1_ohlc(symbol)
    if df is None or len(df) == 0:
        return {"error": "нет H1-кэша"}
    if len(df) < min(LENGTHS_DAYS) * BARS_PER_DAY + 1:
        return {"error": f"H1 слишком короткий: баров {len(df)}"}
    pip = pip_of(symbol)
    times = df["time"].to_numpy()
    high = df["high"].to_numpy()
    low = df["low"].to_numpy()
    return {
        "source": os.path.basename(src),
        "pip": pip,
        "bars": int(len(df)),
        "from": _iso(times[0]),
        "to": _iso(times[-1]),
        "crashes": build_events(times, high, low, pip, "drop"),
        "rises": build_events(times, high, low, pip, "rise"),
    }


def load_catalog() -> dict:
    if os.path.exists(CATALOG):
        try:
            return json.load(open(CATALOG, encoding="utf-8"))
        except Exception:                                    # noqa: BLE001
            pass
    return {"symbols": {}}


def save_catalog(cat: dict) -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    json.dump(cat, open(CATALOG, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


# --------------------------------------------------------------- printing

def _fmt_event(n: int, ev: dict) -> str:
    d = (f"{ev['depth_pips']:>8,.1f} п" if ev["depth_pips"] is not None
         else f"{ev['depth_price']:>8.5f} цены")
    s = (f"{ev['speed_pips_per_day']:>7,.1f} п/д"
         if ev["speed_pips_per_day"] is not None else "     нет п/д")
    a = ev["peak"] or ev["low_bar"]
    b = ev["trough"] or ev["high_bar"]
    tag = "пик/дно" if ev["kind"] == "drop" else "дно/пик"
    return (f"    {n}) {ev['start'][:10]} .. {ev['end'][:10]} "
            f"({ev['window_days']:>2} д)  глубина {d}  скорость {s}  "
            f"{tag} {a[:13]} -> {b[:13]} ({ev['elapsed_days']:.2f} д)")


def print_symbol(symbol: str, entry: dict) -> None:
    if entry.get("error"):
        print(f"{symbol}: ОТКАЗ - {entry['error']}")
        return
    pip = entry.get("pip")
    pip_s = f"pip {pip:g}" if pip else "pip НЕИЗВЕСТЕН (нет spec.json)"
    print(f"{symbol}  {pip_s}  баров {entry['bars']:,}  "
          f"{entry['from'][:10]} .. {entry['to'][:10]}  [{entry['source']}]")
    print("  ЗАВАЛЫ:")
    for i, ev in enumerate(entry["crashes"], 1):
        print(_fmt_event(i, ev))
    print("  ВЗЛЁТЫ:")
    for i, ev in enumerate(entry["rises"], 1):
        print(_fmt_event(i, ev))


def build(symbols, force: bool) -> int:
    cat = load_catalog()
    cat.setdefault("symbols", {})
    print(f"КАТАЛОГ КРЭШ-ОКОН: символов {len(symbols)}, окна "
          f"{min(LENGTHS_DAYS)}-{max(LENGTHS_DAYS)} дней по "
          f"{BARS_PER_DAY} баров H1, топ-{TOP_N} непересекающихся на сторону")
    bad = 0
    for sym in symbols:
        if force or sym not in cat["symbols"]:
            t0 = time.time()
            cat["symbols"][sym] = catalog_symbol(sym)
            cat["symbols"][sym]["seconds"] = round(time.time() - t0, 1)
            save_catalog(cat)
        entry = cat["symbols"][sym]
        bad += 1 if entry.get("error") else 0
        print_symbol(sym, entry)
    cat["generated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    cat["bars_per_day"] = BARS_PER_DAY
    cat["lengths_days"] = list(LENGTHS_DAYS)
    save_catalog(cat)
    ok = len(symbols) - bad
    print(f"\nИТОГ: каталог по {ok} символам, отказов {bad}; кэш {CATALOG}")
    print("  Глубина - максимум от бегущего экстремума ВНУТРИ окна, не от "
          "начала окна. Список ограничен кэшированной лентой: это пол стресса, "
          "а не его потолок.")
    return 0


# --------------------------------------------------------------- replay

def _one(job):
    """One leg over one crash window. Copied from scripts/t149_gold_filter0.py
    :_one - the same run_one_trial flags, so a crash leg and a fold leg are
    the same measurement on different dates."""
    from datetime import datetime as dt
    idx, cfg, symbol, w0, w1, direction, _depth = job
    t0 = time.time()
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        res = run_one_trial(dict(cfg), symbol, dt.fromisoformat(w0),
                            dt.fromisoformat(w1),
                            direction=direction,
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            reference_deposit=DEPOSIT)
        from config_ab import payload_row
        row = payload_row(f"crash{idx}", w0, w1, res, [], t0)
        row["crash_index"] = idx
        return row
    except Exception as e:                                   # noqa: BLE001
        return {"arm": f"crash{idx}", "crash_index": idx, "window": [w0, w1],
                "error": f"{type(e).__name__}: {str(e)[:200]}",
                "seconds": round(time.time() - t0, 1)}


#: crash-gate refusal threshold: worst floating deeper than this share of
#: the deposit refuses the leg. Grounded 25.08: the fold9 ruin class floats
#: 8x the deposit, a healthy EURCAD champion floats 0.11x across its five
#: crashes - 0.5 sits between with margin both ways. Stop-out refuses
#: unconditionally; on FX SO rarely binds (measured 25.08), so the share
#: is the discriminating number, not the SO flag.
GATE_FLOATING_SHARE = 0.5


def crash_rows_verdict(rows: list, deposit: float) -> tuple:
    """(ok, why) over replay rows - pure, so the wiring is testable."""
    errs = [r for r in rows if r.get("error")]
    if errs or not rows:
        return False, f"крэш-реплей не судим: ошибок {len(errs)}, ног {len(rows)}"
    so = [r for r in rows if r.get("stopped_out")]
    if so:
        return False, (f"СТОП-АУТ в {len(so)} крэш-окнах из {len(rows)} - "
                       f"класс fold9")
    worst = min(float(r.get("worst_floating") or 0.0) for r in rows)
    if worst <= -GATE_FLOATING_SHARE * deposit:
        return False, (f"худшая плавающая {worst:,.0f} глубже "
                       f"{GATE_FLOATING_SHARE:.0%} депозита {deposit:,.0f}")
    return True, (f"пережил {len(rows)} своих крэш-окон, худшая плавающая "
                  f"{worst:,.0f} ({abs(worst) / deposit:.0%} депозита)")


def replay(card_path: str, symbol: str, direction: str, workers: int) -> int:
    import concurrent.futures as cf
    cat = load_catalog()
    entry = (cat.get("symbols") or {}).get(symbol)
    if entry is None or entry.get("error"):
        entry = catalog_symbol(symbol)
        if entry.get("error"):
            print(f"ОТКАЗ СУДИТЬ: {symbol} - {entry['error']}")
            return 2
        cat.setdefault("symbols", {})[symbol] = entry
        save_catalog(cat)
    crashes = entry.get("crashes") or []
    if not crashes:
        print(f"ОТКАЗ СУДИТЬ: у {symbol} в каталоге нет крэш-окон")
        return 2
    card = json.load(open(card_path, encoding="utf-8"))
    cfg = card.get("config") or card
    card_sym = card.get("symbol")
    if card_sym and card_sym != symbol:
        print(f"ОТКАЗ СУДИТЬ: карточка на {card_sym}, а окна на {symbol}")
        return 2
    rid = card.get("run_id") or os.path.basename(card_path)
    jobs = [(i, cfg, symbol, ev["start"], ev["end"], direction, ev["depth_pips"])
            for i, ev in enumerate(crashes, 1)]
    print(f"КРЭШ-РЕПЛЕЙ: {symbol}, карточка {rid}, ног {len(jobs)}, "
          f"направление {direction}, депозит {DEPOSIT:,.0f}, "
          f"локально {workers} воркера")
    for i, ev in enumerate(crashes, 1):
        d = f"{ev['depth_pips']:,.1f} п" if ev["depth_pips"] is not None else "н/д"
        print(f"  окно {i}: {ev['start'][:10]} .. {ev['end'][:10]} "
              f"({ev['window_days']} д, глубина {d})")
    rows = []
    os.makedirs(OUT_DIR, exist_ok=True)
    state = os.path.join(OUT_DIR, f"replay_{symbol}_{rid}.json")
    with cf.ProcessPoolExecutor(max_workers=workers) as ex:
        for row in ex.map(_one, jobs):
            rows.append(row)
            json.dump(rows, open(state, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            tag = (f"ОШИБКА {row['error'][:60]}" if row.get("error")
                   else f"net_liq {row['net_profit_liquidation']:>10,.0f}")
            print(f"  [окно {row['crash_index']}] {tag} "
                  f"({row.get('seconds', 0):.0f} с)", flush=True)
    print(f"\nПО ОКНАМ: {symbol}, карточка {rid}")
    stops = err = 0
    worst_all = None
    for row in sorted(rows, key=lambda r: r.get("crash_index", 0)):
        i = row.get("crash_index")
        ev = crashes[i - 1]
        if row.get("error"):
            err += 1
            print(f"  окно {i} ({ev['start'][:10]}): ОШИБКА {row['error'][:70]}")
            continue
        liq = row.get("net_profit_liquidation")
        wf = row.get("worst_floating")
        so = bool(row.get("stopped_out"))
        stops += 1 if so else 0
        if wf is not None:
            worst_all = wf if worst_all is None else min(worst_all, wf)
        d = f"{ev['depth_pips']:>7,.1f} п" if ev["depth_pips"] is not None else "    н/д"
        print(f"  окно {i} {ev['start'][:10]} .. {ev['end'][:10]} "
              f"глубина {d}:  net_liq {liq:>10,.0f}   "
              f"worst_floating {(wf if wf is not None else 0):>10,.0f}   "
              f"стоп-аут {'ДА' if so else 'нет'}")
    n = len(rows) - err
    print(f"\nИТОГ: сыграно {n} окон, стоп-аутов {stops}, ошибок {err}, "
          f"худший floating {(worst_all if worst_all is not None else 0):,.0f} "
          f"при депозите {DEPOSIT:,.0f}")
    print(f"  сохранено: {state}")
    return 0


# --------------------------------------------------------------- self-test

def _synthetic():
    """Hourly tape: 40 flat days, a 3-day crash of 400 pips, 20 flat days.

    Returns (times, high, low, crash_peak_iso, crash_trough_iso)."""
    import numpy as np
    t0 = int(datetime(2024, 1, 1, tzinfo=timezone.utc).timestamp())
    n_pre, n_crash, n_post = 40 * 24, 3 * 24, 20 * 24
    n = n_pre + n_crash + n_post
    times = np.array([t0 + 3600 * i for i in range(n)], dtype=np.int64)
    close = np.zeros(n, dtype=float)
    # flat with a deterministic sawtooth of 2 pips, so no accidental ties
    close[:n_pre] = 1.0 + 0.00002 * (np.arange(n_pre) % 3)
    peak_i = n_pre - 1
    close[peak_i] = 1.0010                 # the unmistakable pre-crash top
    drop = np.linspace(0.0, 0.0400, n_crash)
    close[n_pre:n_pre + n_crash] = 1.0010 - drop
    trough_i = n_pre + n_crash - 1
    close[trough_i + 1:] = close[trough_i] + 0.00002 * (
        np.arange(n - trough_i - 1) % 3)
    high = close + 0.00001
    low = close - 0.00001
    return times, high, low, peak_i, trough_i


def self_test() -> int:
    import numpy as np
    times, high, low, peak_i, trough_i = _synthetic()
    pip = 0.0001

    # 1. the planted crash is found, with the exact peak and trough bars
    drops = build_events(times, high, low, pip, "drop")
    assert drops, "каталог не нашёл ни одного завала на синтетике"
    top = drops[0]
    assert top["peak"] == _iso(times[peak_i]), \
        f"пик {top['peak']} вместо {_iso(times[peak_i])}"
    assert top["trough"] == _iso(times[trough_i]), \
        f"дно {top['trough']} вместо {_iso(times[trough_i])}"
    planted = (high[peak_i] - low[trough_i]) / pip
    assert abs(top["depth_pips"] - planted) < 0.5, \
        f"глубина {top['depth_pips']} вместо {planted:.1f}"
    assert top["start"] <= top["peak"] <= top["end"]

    # 2. the top windows do not overlap - in bars, which is what pick_top saw
    picked = pick_top(episodes(high, low, "drop"))
    for a in range(len(picked)):
        for b in range(a + 1, len(picked)):
            _d1, i0, i1, _p1, _q1 = picked[a]
            _d2, j0, j1, _p2, _q2 = picked[b]
            assert not (i0 < j1 and j0 < i1), \
                f"окна пересеклись: [{i0},{i1}) и [{j0},{j1})"

    # 3. the mirror side finds the SAME episode as a rise on a price-mirrored
    # tape (2 - price, time NOT reversed): a drop of X becomes a rise of X
    rises = build_events(times, 2.0 - low, 2.0 - high, pip, "rise")
    assert rises, "зеркальная лента не дала ни одного взлёта"
    assert abs(rises[0]["depth_pips"] - planted) < 0.5, \
        f"взлёт {rises[0]['depth_pips']} вместо {planted:.1f}"
    assert rises[0]["low_bar"] == _iso(times[peak_i])
    assert rises[0]["high_bar"] == _iso(times[trough_i])

    # 4. an absent H1 tape is an explicit refusal, never an empty answer
    entry = catalog_symbol("NOSUCHSYMBOL_ZZZ")
    assert entry.get("error"), "пустой H1 обязан давать отказ"

    # 5. speed is depth over the elapsed peak-to-trough days, not window days
    elapsed = (times[trough_i] - times[peak_i]) / 86400.0
    assert abs(top["speed_pips_per_day"] - planted / elapsed) < 1.0

    # 6. a real symbol still parses end to end, if one is cached
    syms = symbols_with_h1()
    real = ""
    if syms:
        e = catalog_symbol(syms[0])
        assert e.get("error") or (e["crashes"] and e["rises"])
        real = f", живой символ {syms[0]} разобран"
    print(f"самопроверка t154_crash_catalog: OK (завал найден точно: "
          f"{top['peak']} -> {top['trough']}, глубина {top['depth_pips']:.1f} п "
          f"против заложенных {planted:.1f} п; окон {len(picked)}, не "
          f"пересекаются; отказ на пустом H1 есть{real})")
    assert isinstance(np.float64(1.0), float)   # numpy import is load-bearing
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", action="append", default=None,
                    help="ограничить каталог этими символами")
    ap.add_argument("--force", action="store_true",
                    help="пересчитать, а не читать кэш")
    ap.add_argument("--replay", nargs=2, metavar=("CARD", "SYMBOL"),
                    help="прогнать конфиг карточки по крэш-окнам символа")
    ap.add_argument("--direction", default="both",
                    choices=("both", "buy", "sell"))
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.replay:
        return replay(a.replay[0], a.replay[1], a.direction, a.workers)
    return build(a.symbol or symbols_with_h1(), a.force)


if __name__ == "__main__":
    sys.exit(main())
