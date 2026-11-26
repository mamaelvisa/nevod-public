# -*- coding: utf-8 -*-
"""T-052: what does ONE t39_exact_joint point actually cost, and is the
57-hour burn a defect or the engine's own price?

WHY. scripts/t39_exact_joint.py was started 2026-08-12 12:28 and killed
2026-08-15 00:17 - 3588.7 min of a full core at CPU/wall 1.00, five log
lines, zero bytes written. The log stops right after "4 ног собрано",
i.e. build_legs_from_configs finished and run_portfolio never returned.
Two candidate explanations, and they lead to opposite actions:

  (a) НЕЗАВЕРШЕНИЕ - something loops / re-does work, cost explodes with
      window length or leg count. Then it must be fixed.
  (b) ВРОЖДЁННАЯ ЦЕНА - run_portfolio is the SLOW per-tick reference
      driver (see engine/portfolio.py's own docstring: "this is the slow
      reference driver, the portfolio twin of run_interleaved"), and 4
      legs x 3 months of real tick tape simply costs that much. Then the
      number gets written down so nobody launches it blind again.

HOW THIS MEASURES IT, without ever re-running the thing that burned the
57 hours (the full 2024-06-01..2024-09-01 x 4 legs is NEVER launched
here):

  * legs are built ONCE for the real window (same configs, same
    schedules, same final_stop_trading), and then the TICK TAPE is
    truncated to the first N hours. Everything except the length of the
    loop is bit-identical to the real run, so seconds-per-million-ticks
    measured here is the real run's own rate, not a proxy's.
  * a watchdog thread samples leg._cur_idx from inside the process: it
    proves the merged event loop is ADVANCING (a hang would freeze the
    index while CPU stays at 100%) and it converts even a point that
    hits the time limit into a usable rate.
  * every point is hard-capped by --limit seconds (os._exit from the
    watchdog, own pid only). A capped point is reported as capped -
    never as a completed one.

    python -X utf8 scripts/t52_t39_cost.py                 # the sweep
    python -X utf8 scripts/t52_t39_cost.py --microbench    # the mechanism
    python -X utf8 scripts/t52_t39_cost.py --point \
        --legs GBPUSD --hours 6 --limit 600 --out x.json   # one point

MEASURED 2026-08-15 on this box (the numbers live HERE, in git, because
run_catalog/ is gitignored and gets swept - see CLAUDE.md's rule about
conclusions whose only evidence is a gitignored path):

  ANSWER: not a hang. ВРОЖДЁННАЯ ЦЕНА, but a NONLINEAR one.

  Length ladder, 4 legs, tape from 2024-06-01, window/deposit as the real
  run (2024-06-01..2024-09-01, $40000):
      1 day     269721 ticks     68.03 s    252 s/Mtick
      2 days    657737 ticks    227.08 s    345 s/Mtick
      4 days   1272629 ticks    646.14 s    508 s/Mtick
      8 days   1907229 ticks   1323.15 s    694 s/Mtick
  Average cost per tick is NOT constant: c(D) = 250 * D^0.49 s/Mtick.
  Marginal cost inside the 8-day point rises 302 -> 1066 s/Mtick.

  Leg count is LINEAR, not superlinear - the thing nobody had checked:
      1 leg  (GBPUSD, 4 days)    24.86 s     90 s/Mtick
      2 legs (+USDCAD)          226.88 s    398 s/Mtick
      4 legs                    646.14 s    499..508 s/Mtick
  Per-leg additive prediction for 4 legs is 709 s vs 635..646 s measured -
  legs are additive (slightly sub-additive), the shared account is cheap.
  What costs is the CONVERSION FEED: a USD-profit leg runs at 90 s/Mtick,
  a converted leg at 687 s/Mtick - 7.6x.

  MECHANISM (profile + microbench, both reproducible from this file):
  1. engine/costs.py::_rollover_weights walks EVERY night since an order
     opened, in a python while-loop over pd.Timestamp. One accrued-swap
     recompute for ONE order: 54 us at age 1 day, 421 us at 30 days,
     1184 us at 90 days - 21.7x, linear in age.
  2. tick_core._accrued_open_costs calls it once per OPEN order and caches
     on (_basket_ver, day) - which would make it a once-a-day cost.
     portfolio._apply_conversion bumps _basket_ver and NULLS that cache on
     every leg tick whose conversion index moved: EURCAD 79.3%,
     USDCAD 100.0%, GBPJPY 74.3% of ticks. GBPUSD (no feed) 0.0%.
  3. portfolio._guard_block calls _accrued_open_costs twice per leg tick.
     So per-tick cost ~ sum over open orders of their AGE - it grows all
     quarter, which is the whole nonlinearity.
  A/B on the identical 4-day tape, costs accrual off (--no-costs,
  diagnostic only): 202.86 s vs 646.14 s, and the rate stays FLAT
  (6325 -> 6274 ticks/s) instead of decaying 4044 -> 1214. 69% of the
  4-day point, and a rising share after that, is this one path.

  EXTRAPOLATION to the real thing (4 legs, 2024-06-01..2024-09-01 plus
  grace_period_days=21 -> the engine actually walks 113 days and
  30976597 ticks): the fitted power law gives 80000 s = 22 h, and that is
  a FLOOR - the fit's own range only contains order ages up to 8 days.
  Feeding measured c(age) forward gives 17 h at mean hanging age 10 days,
  44 h at 30 days, 84 h at 60 days. The killed run is the hard bound:
  59.8 h of full core, unfinished. Nothing here is under 20 h.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# keep BLAS out of the way - this loop is scalar python, and the operator's
# own runs own the rest of the box (2 cores max for this task)
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
           "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

LEG_RUNS = {  # symbol -> the WF catalog its champion comes from (t39's LEGS)
    "EURCAD": "T3_EURCAD", "USDCAD": "T3_USDCAD",
    "GBPUSD": "T3_GBPUSD", "GBPJPY": "T13R_GBPJPY",
}
ALL_LEGS = ["EURCAD", "USDCAD", "GBPUSD", "GBPJPY"]
OUT_DIR = os.path.join(ROOT, "run_catalog", "T52_T39_COST")


def champion_cfg(run: str, win_start: str) -> dict:
    """Same fold selection as t39_exact_joint.champion_cfg - the champion
    of the fold whose OOS window STARTS on win_start."""
    import glob
    st = json.load(open(os.path.join(ROOT, "run_catalog", run, "wf_state.json"),
                        encoding="utf-8"))
    for k, v in st["folds"].items():
        if (v.get("oos") or [""])[0][:10] != win_start:
            continue
        top = (v.get("is_top") or [{}])[0]["run_id"]
        hits = glob.glob(os.path.join(ROOT, "run_catalog", run, f"{k}_IS",
                                      f"*{top[:8]}*.json"))
        card = json.load(open(hits[0], encoding="utf-8"))
        return card["config"]
    raise SystemExit(f"{run}: нет фолда с OOS от {win_start}")


def _truncate(legs, hours: float) -> None:
    """Cut every leg's tick tape to the first `hours` of the window. The
    engines, schedules, guards and final_stop_trading stay exactly as the
    real run built them - only the length of the merged event loop
    changes, which is the whole variable under study."""
    import numpy as np
    from python_bridge.tick_cache import TickArrays
    t0 = None
    for leg in legs:
        t = leg.ticks["time"].values
        if t0 is None:
            t0 = t[0]
        cut = t0 + np.timedelta64(int(hours * 3600), "s")
        n = int(np.searchsorted(t, cut, side="left"))
        n = max(n, 2)
        leg.ticks = TickArrays(t[:n], leg.ticks["bid"].to_numpy()[:n],
                               leg.ticks["ask"].to_numpy()[:n])


def run_point(a) -> dict:
    from python_bridge.basket_builder import build_legs_from_configs
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine.portfolio import run_portfolio

    syms = [s for s in a.legs.split(",") if s]
    date_from = datetime.fromisoformat(a.win_start)
    date_to = datetime.fromisoformat(a.win_end)

    res = {
        "legs": syms, "n_legs": len(syms), "hours": a.hours,
        "window": [a.win_start, a.win_end], "deposit": a.deposit,
        "limit_sec": a.limit, "capped": False,
    }

    t_build = time.time()
    configs = {}
    for sym in syms:
        cfg = champion_cfg(LEG_RUNS[sym], a.win_start)
        configs[sym] = SupervisorConfig(symbol=sym, **cfg)
    # --no-costs is a DIAGNOSTIC arm only (its P&L is not a valid basket
    # result): with swap_settings/commission_settings unset,
    # _accrued_open_costs returns 0 without walking a single order, which
    # isolates exactly the term the profile blames - accrued swap being
    # re-derived from every night since each order opened, on every tick.
    legs = build_legs_from_configs(configs, date_from, date_to,
                                   collect_float_curve=True,
                                   enable_costs=not a.no_costs)
    res["build_sec"] = round(time.time() - t_build, 2)
    res["ticks_full_window"] = int(sum(len(l.ticks) for l in legs))

    if a.hours > 0:
        _truncate(legs, a.hours)
    n_ticks = int(sum(len(l.ticks) for l in legs))
    res["ticks"] = n_ticks
    res["per_leg_ticks"] = {l.symbol: int(len(l.ticks)) for l in legs}
    print(f"[t52] {len(legs)} ног, {a.hours} ч тейпа, {n_ticks} тиков; "
          f"сборка {res['build_sec']} с", flush=True)

    # --- watchdog: proves the loop advances, and caps the point ---
    state = {"t0": time.time(), "stop": False}

    def _done() -> int:
        return int(sum(l._cur_idx for l in legs))

    def _open_orders() -> int:
        return int(sum(len(l.short_engine.orders) + len(l.long_engine.orders)
                       for l in legs))

    trace: list = []
    res["trace"] = trace

    def _flush(tag: str) -> dict:
        el = time.time() - state["t0"]
        d = _done()
        res.update({
            "run_sec": round(el, 2), "ticks_done": d,
            "frac_done": round(d / max(n_ticks, 1), 4),
            "ticks_per_sec": round(d / el, 1) if el > 0 else None,
            "cpu_sec": round(time.process_time(), 2),
            "status": tag,
        })
        if a.out:
            os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
            json.dump(res, open(a.out, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
        return res

    def _watch() -> None:
        last_d, last_t = 0, state["t0"]
        while not state["stop"]:
            time.sleep(min(a.beat, 5.0))
            now = time.time()
            if state["stop"]:
                return
            if now - last_t >= a.beat:
                d, oo = _done(), _open_orders()
                rate = (d - last_d) / (now - last_t)
                trace.append({"t": round(now - state["t0"], 1), "ticks": d,
                              "rate": round(rate, 1), "orders": oo})
                print(f"[t52] прошло {now - state['t0']:.0f} с, "
                      f"{d}/{n_ticks} тиков ({100.0 * d / max(n_ticks, 1):.1f}%), "
                      f"{rate:.0f} тик/с, ордеров {oo} "
                      f"{'считает' if d > last_d else 'НЕ СЧИТАЕТ'}", flush=True)
                last_d, last_t = d, now
            if now - state["t0"] >= a.limit:
                _flush("LIMIT")
                print(f"[t52] УПЁРСЯ В ЛИМИТ {a.limit} с на "
                      f"{100.0 * _done() / max(n_ticks, 1):.1f}% тейпа", flush=True)
                sys.stdout.flush()
                os._exit(7)  # own pid only

    th = threading.Thread(target=_watch, daemon=True)
    th.start()
    results = run_portfolio(legs, deposit=a.deposit, stop_out_level_percent=50.0)
    state["stop"] = True
    _flush("OK")
    res["cycles"] = int(sum(len(sc) + len(lc) for sc, lc in results))
    res["orders_open_at_end"] = int(sum(len(l.short_engine.orders)
                                        + len(l.long_engine.orders) for l in legs))
    if a.out:
        json.dump(res, open(a.out, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False), flush=True)
    return res


SWEEP = (
    # (tag, legs, hours, limit_sec) - length ladder x2 each step, then the
    # leg-count ladder on ONE fixed tape length
    ("len_1d", ALL_LEGS, 24.0, 900),
    ("len_2d", ALL_LEGS, 48.0, 900),
    ("len_4d", ALL_LEGS, 96.0, 900),
    ("len_8d", ALL_LEGS, 192.0, 900),
    ("k1_GBPUSD", ["GBPUSD"], 96.0, 900),
    ("k2", ["GBPUSD", "USDCAD"], 96.0, 900),
    ("k4", ALL_LEGS, 96.0, 900),
)


def sweep(a) -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    rows = []
    for tag, syms, hours, limit in SWEEP:
        out = os.path.join(OUT_DIR, f"{tag}.json")
        cmd = [sys.executable, "-X", "utf8", "-u", os.path.abspath(__file__),
               "--point", "--legs", ",".join(syms), "--hours", str(hours),
               "--limit", str(limit), "--beat", str(a.beat), "--out", out,
               "--win-start", a.win_start, "--win-end", a.win_end,
               "--deposit", str(a.deposit)]
        print(f"\n===== {tag}: {len(syms)} ног, {hours} ч, лимит {limit} с =====",
              flush=True)
        t0 = time.time()
        p = subprocess.run(cmd, cwd=ROOT)
        el = time.time() - t0
        row = {"tag": tag, "rc": p.returncode, "wall_sec": round(el, 1)}
        if os.path.exists(out):
            row.update(json.load(open(out, encoding="utf-8")))
        rows.append(row)
        print(f"[{tag}] rc={p.returncode} за {el:.0f} с", flush=True)
        json.dump(rows, open(os.path.join(OUT_DIR, "sweep.json"), "w",
                             encoding="utf-8"), ensure_ascii=False, indent=1)

    print("\n тег          ног  тейп_ч   тиков    сек   тик/с  статус")
    for r in rows:
        print(f" {r['tag']:<12} {r.get('n_legs', '?'):>3}  {r.get('hours', '?'):>6}  "
              f"{r.get('ticks', 0):>8}  {r.get('run_sec', 0):>6}  "
              f"{r.get('ticks_per_sec', 0):>6}  {r.get('status', 'ERR')}")
    return 0


def microbench(a) -> int:
    """The two numbers that turn "it got slower" into a MECHANISM.

    (1) accrued swap is recomputed from scratch by walking every calendar
        night since the order opened - engine/costs.py::_rollover_weights
        is a python while-loop over pd.Timestamp, so its cost is linear in
        ORDER AGE. tick_core._accrued_open_costs calls it once per OPEN
        order, and portfolio._guard_block calls _accrued_open_costs twice
        per leg tick. Per-tick cost is therefore proportional to
        sum(age_days of open orders) - the thing that grows all quarter.

    (2) _accrued_open_costs has a cache keyed on (_basket_ver, day), which
        would make (1) harmless - but portfolio._apply_conversion bumps
        _basket_ver and NULLS that cache on every leg tick where the
        conversion feed's index moved. This measures how often that is."""
    import numpy as np
    from python_bridge import tick_cache
    from python_bridge.engine.costs import _rollover_weights

    print("== 1. цена одного пересчёта накопленного свопа против ВОЗРАСТА ордера ==")
    print(" возраст_дней   ночей   мкс/вызов")
    t0 = np.datetime64("2024-06-03T09:00:00", "ns")
    base = None
    for days in (1, 3, 7, 30, 60, 90):
        t1 = t0 + np.timedelta64(days * 86400, "s")
        reps = max(200, int(40000 / days))
        n = 0
        st = time.perf_counter()
        for _ in range(reps):
            n = sum(1 for _ in _rollover_weights(t0, t1))
        us = 1e6 * (time.perf_counter() - st) / reps
        base = base or us
        print(f" {days:>10}   {n:>5}   {us:>9.1f}   (x{us / base:.1f} от 1 дня)")

    print("\n== 2. как часто конверсия обнуляет кэш накопленных издержек ==")
    print(" нога        тиков      смен курса   доля")
    date_from = datetime.fromisoformat(a.win_start)
    fetch_to = datetime.fromisoformat(a.win_end) + timedelta(days=21)
    pairs = {"EURCAD": ("USDCAD", "EURUSD"), "USDCAD": ("USDCAD", None),
             "GBPJPY": ("USDJPY", "GBPUSD"), "GBPUSD": (None, None)}
    for sym, (prof, marg) in pairs.items():
        legt = tick_cache.load_or_fetch_mmap(sym, date_from, fetch_to,
                                             require_cache=True)["time"].values
        legt = legt.astype("datetime64[ns]").astype("int64")
        changed = np.zeros(len(legt), dtype=bool)
        for feed in (prof, marg):
            if feed is None:
                continue
            ft = tick_cache.load_or_fetch_mmap(feed, date_from, fetch_to,
                                               require_cache=True)["time"].values
            ft = ft.astype("datetime64[ns]").astype("int64")
            idx = np.searchsorted(ft, legt, side="right") - 1
            np.clip(idx, 0, None, out=idx)
            changed[1:] |= idx[1:] != idx[:-1]
        frac = changed.mean() if len(legt) else 0.0
        print(f" {sym:<8} {len(legt):>10}   {int(changed.sum()):>10}   {100 * frac:>5.1f}%")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--point", action="store_true")
    ap.add_argument("--microbench", action="store_true")
    ap.add_argument("--legs", default=",".join(ALL_LEGS))
    ap.add_argument("--hours", type=float, default=6.0)
    ap.add_argument("--win-start", default="2024-06-01")
    ap.add_argument("--win-end", default="2024-09-01")
    ap.add_argument("--deposit", type=float, default=40000.0)
    ap.add_argument("--limit", type=float, default=600.0)
    ap.add_argument("--beat", type=float, default=60.0)
    ap.add_argument("--out", default="")
    ap.add_argument("--no-costs", action="store_true",
                    help="DIAGNOSTIC arm: swap/commission off - isolates the "
                         "accrued-cost recomputation the profile blames")
    a = ap.parse_args()
    if a.microbench:
        return microbench(a)
    if a.point:
        run_point(a)
        return 0
    return sweep(a)


if __name__ == "__main__":
    raise SystemExit(main())
