# -*- coding: utf-8 -*-
"""T65: N copies of ONE bot on ONE account, staggered - does it diversify?

THE OPERATOR'S QUESTION (2026-08-12): take one instrument and run 2-3 bots
with IDENTICAL settings but offset - either by a timer, or by letting price
run N dollars before the next copy joins - so the copies "collect different
price history on the same treadmill". What comes of it?

WHAT THE ARITHMETIC ALREADY SAYS, and why this measures rather than argues.
A basket drowns from a sustained move, not from its entry price. On the
fold7 hang gold travelled 713 $ from the basket's open while the ladder
spans 49 $ and the deepest retracement of the quarter was 495 $. An offset
of a few tens of dollars therefore leaves every copy inside the same killing
move: income scales with N, floating drawdown scales with N, the capital
floor scales with N, and ruin per unit of income (p* = r/L) does not move.
That is leverage, not diversification. The offset only starts to matter when
it is comparable to the MOVE - hundreds of dollars for gold - at which point
the later copy is no longer a copy but a deep entry, opening its basket with
a breakeven hundreds of dollars closer to the extremum. THAT one can bank
the retracement the first basket never gets.

So the whole question is empirical and one-dimensional: does the offset
change the ratio of the WORST quarter to the TYPICAL one? Income going up is
not evidence - it is the leverage. Hence every arm here is judged on that
ratio, and the solo arm is re-run through the SAME portfolio engine rather
than compared against the census numbers (which came from the fast per-side
path - comparing across engines would measure the engine).

ARMS
    solo                 one bot, the control
    timer:<hours>:<n>    copy k joins <hours>*k after the window opens
    div:<dollars>:<n>    copy k joins when price has run <dollars> from
                         where the previous copy joined (a cascade, so the
                         copies are spread along the move, not clustered)

    python -X utf8 scripts/offset_fleet.py run_catalog/T42_XAUUSD_1M/fold7_IS \\
        73730c78 XAUUSD --deposit 1000000 --workers 2

Windows default to the census's own three hang quarters plus the three
closest to its median - the interesting question is the tail, and the
typical quarters are only there to be the denominator.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics as st
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def parse_arm(spec: str) -> dict:
    """'timer:72:2' / 'div:300:3' / 'solo' -> a job description."""
    if spec == "solo":
        return {"name": "solo", "mode": "solo", "copies": 1, "value": 0.0}
    parts = spec.split(":")
    if len(parts) != 3 or parts[0] not in ("timer", "div"):
        raise SystemExit(f"плечо {spec!r}: ожидаю solo | timer:ЧАСЫ:КОПИЙ | div:ДОЛЛАРЫ:КОПИЙ")
    mode, value, copies = parts[0], float(parts[1]), int(parts[2])
    if copies < 2:
        raise SystemExit(f"плечо {spec!r}: копий должно быть >= 2 (иначе это solo)")
    return {"name": spec, "mode": mode, "copies": copies, "value": value}


def start_times(mode: str, value: float, copies: int, date_from: datetime,
                symbol: str, date_to: datetime) -> list:
    """When each copy joins. Copy 0 always starts with the window.

    timer: fixed spacing on the clock.
    div:   price-driven cascade - the next copy waits until price has moved
           `value` (in QUOTE currency, i.e. dollars for gold) away from the
           price at which the previous copy joined. A copy whose trigger
           never fires inside the window is dropped, and that IS the answer
           for that quarter: a divergence leg that never armed cannot have
           helped or hurt.
    """
    if mode == "solo":
        return [None]
    if mode == "timer":
        return [None] + [date_from + timedelta(hours=value * k)
                         for k in range(1, copies)]

    from python_bridge import tick_cache
    import numpy as np
    ticks = tick_cache.load_or_fetch_mmap(symbol, date_from, date_to,
                                          require_cache=True)
    # strided scan: a start trigger needs seconds of resolution, not ticks,
    # and gold quarters run to ~20M ticks
    stride = 500
    t = np.asarray(ticks["time"].values[::stride])
    p = np.asarray(ticks["bid"].values[::stride], dtype=float)
    out = [None]
    anchor = float(p[0])
    i = 0
    for _ in range(1, copies):
        moved = np.nonzero(np.abs(p[i:] - anchor) >= value)[0]
        if moved.size == 0:
            break                      # trigger never fired in this window
        i = i + int(moved[0])
        out.append(np.datetime64(t[i]).astype("datetime64[us]").astype(datetime))
        anchor = float(p[i])
    return out


def _one(job):
    """One (arm, window). Never raises into the pool.

    FAST PATH BY SUMMATION, and here is exactly what that costs. The exact
    version puts every copy on ONE account via engine.portfolio - and
    measured on a single WEEK of gold it burned 866 CPU-seconds, which puts
    the full census-sized experiment at two days. The copies only interact
    through the account: margin and the stop-out. On this deployment neither
    binds - the frozen config's margin peaks measured 33-204 $ against a
    1 000 000 $ deposit, and the worst floating of the whole 17-quarter
    census was -45 953 - so the joint P&L is the sum of the legs', exactly.
    That is the same "lower bound by summation" T39 exists to bound; here it
    is not an approximation of the answer but the answer itself, PROVIDED
    nothing stopped out. Every row therefore carries stopped_out and the
    margin peak, and a row that trips either is flagged rather than summed
    quietly. The decisive quarters get re-run through the exact portfolio
    path afterwards.
    """
    cfg_dict, symbol, a, b, deposit, arm = job
    t0 = time.time()
    try:
        from datetime import timedelta as _td

        from python_bridge.loadtest.supervisor_worker import run_one_trial

        date_from = datetime.fromisoformat(a)
        date_to = datetime.fromisoformat(b)
        starts = start_times(arm["mode"], arm["value"], arm["copies"],
                             date_from, symbol, date_to)

        per_leg, net, liq, stopped = [], 0.0, 0.0, False
        worst_float = margin_peak = None      # None = не измерено, не ноль
        for start in starts:
            # A copy that joins later is a bot STARTED later: same config,
            # same tape, its own window. The fast engines refuse a deferred
            # start by design (PLAN_CORE 2), and they do not need one - a leg
            # begins flat at its own date_from either way.
            leg_from = date_from if start is None else start
            if leg_from >= date_to - _td(days=1):
                per_leg.append({"start": str(leg_from), "armed": False})
                continue
            res = run_one_trial(cfg_dict, symbol, leg_from, date_to,
                                check_stop_out=True, truncate_at_stop_out=True,
                                use_ledger_sweep=True, enable_swap=True,
                                enable_commission=True, delay_min_ms=0,
                                delay_max_ms=0, account_leverage=500,
                                reference_deposit=deposit)
            m = res.get("metrics", res) if isinstance(res, dict) else {}
            n_, l_ = m.get("net_profit"), m.get("net_profit_liquidation")
            net += float(n_ or 0.0)
            liq += float(l_ or 0.0)
            # beside metrics, not inside - see quarter_census.py's note
            hc = (res.get("hourly_curves") if isinstance(res, dict) else None) or {}
            for key in ("long", "short"):
                cur = hc.get(key) or {}
                fm = [x for x in (cur.get("floating_min") or []) if x is not None]
                mg = [x for x in (cur.get("margin_close") or []) if x is not None]
                if fm:
                    worst_float = (worst_float or 0.0) + min(fm)
                if mg:
                    margin_peak = (margin_peak or 0.0) + max(mg)
            # stop_out - на уровне payload и ещё внутри "outcome" (14.08):
            # из metrics это всегда пусто, флаг не поднимался никогда
            stopped = stopped or bool(((res.get("stop_out") or {}).get("outcome")
                                       or {}).get("stopped_out"))
            per_leg.append({
                "start": str(leg_from), "armed": True,
                "net_profit": round(float(n_ or 0.0), 2),
                "net_profit_liquidation": round(float(l_ or 0.0), 2),
                "hang": round(float((l_ or 0.0) - (n_ or 0.0)), 2),
                "trades": m.get("trades"),
            })

        armed = sum(1 for p in per_leg if p.get("armed"))
        return {"arm": arm["name"], "window": [a, b],
                "legs_armed": armed, "legs_asked": arm["copies"],
                "net_profit": round(net, 2),
                "net_profit_liquidation": round(liq, 2),
                "hang": round(liq - net, 2),
                "worst_floating_sum": None if worst_float is None else round(worst_float, 2),
                "margin_peak_sum": None if margin_peak is None else round(margin_peak, 2),
                "per_leg": per_leg,
                "stopped_out": stopped,
                # сумма ног верна, пока счёт не связывал: без стоп-аута и с
                # маржой много ниже депозита. НЕИЗМЕРЕННАЯ маржа - это не
                # "маржа ноль", поэтому None делает признак неизвестным.
                "summation_valid": (None if margin_peak is None
                                    else (not stopped) and margin_peak < deposit * 0.1),
                "seconds": round(time.time() - t0, 1), "error": None}
    except Exception as e:                                  # noqa: BLE001
        return {"arm": arm["name"], "window": [a, b],
                "error": f"{type(e).__name__}: {str(e)[:200]}",
                "seconds": round(time.time() - t0, 1)}


def pick_windows(census_path: str, n_typical: int = 3) -> list:
    """The census's own hang quarters + the ones nearest its median."""
    rows = json.load(open(census_path, encoding="utf-8"))["rows"]
    ok = [r for r in rows if r.get("error") is None]
    hangs = [r for r in ok if (r.get("hang") or 0) < -1]
    rest = [r for r in ok if (r.get("hang") or 0) >= -1]
    med = st.median([r["net_profit_liquidation"] for r in rest]) if rest else 0.0
    rest.sort(key=lambda r: abs(r["net_profit_liquidation"] - med))
    chosen = hangs + rest[:n_typical]
    return [tuple(r["window"]) for r in sorted(chosen, key=lambda r: r["window"][0])]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("catalog_dir")
    ap.add_argument("run_id")
    ap.add_argument("symbol")
    ap.add_argument("--deposit", type=float, default=1000000.0)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--arms", default="solo,timer:72:2,div:300:2",
                    help="через запятую: solo | timer:ЧАСЫ:КОПИЙ | div:ДОЛЛАРЫ:КОПИЙ")
    ap.add_argument("--windows", default=None,
                    help="через запятую НАЧАЛА кварталов; по умолчанию берутся "
                         "из переписи Т4b (висяки + ближайшие к медиане)")
    ap.add_argument("--census", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    from hang_side import load_config
    cfg_dict = load_config(a.catalog_dir, a.run_id)

    census = a.census or os.path.join(
        ROOT, "run_catalog", f"T4B_QUARTER_CENSUS_{a.run_id}", "quarters.json")
    if a.windows:
        from dateutil.relativedelta import relativedelta
        wins = []
        for s in a.windows.split(","):
            d = datetime.fromisoformat(s.strip())
            wins.append((d.strftime("%Y-%m-%d"),
                         (d + relativedelta(months=3)).strftime("%Y-%m-%d")))
    else:
        if not os.path.exists(census):
            raise SystemExit(f"переписи нет: {census} - укажи --windows явно")
        wins = pick_windows(census)

    arms = [parse_arm(s.strip()) for s in a.arms.split(",")]
    out_dir = a.out or os.path.join(ROOT, "run_catalog", "T65_OFFSET_FLEET")
    os.makedirs(out_dir, exist_ok=True)
    state_path = os.path.join(out_dir, "runs.json")
    done = {}
    if os.path.exists(state_path):
        for r in json.load(open(state_path, encoding="utf-8")):
            done[(r["arm"], tuple(r["window"]))] = r

    jobs = [(cfg_dict, a.symbol, w[0], w[1], a.deposit, arm)
            for arm in arms for w in wins
            if (arm["name"], w) not in done]
    print(f"плеч {len(arms)}, кварталов {len(wins)}, к счёту {len(jobs)} "
          f"(готово {len(done)})", flush=True)
    for arm in arms:
        print(f"  {arm['name']:16s} копий {arm['copies']}", flush=True)
    for w in wins:
        print(f"  окно {w[0]}..{w[1]}", flush=True)

    import concurrent.futures as cf
    rows = list(done.values())
    with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
        for i, res in enumerate(ex.map(_one, jobs), 1):
            rows.append(res)
            json.dump(rows, open(state_path, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            if res.get("error"):
                print(f"  {res['arm']:16s} {res['window'][0]}: ОШИБКА {res['error']} "
                      f"[{i}/{len(jobs)}]", flush=True)
            else:
                warn = "" if res.get("summation_valid", True) else "  !! СУММА НЕ ВАЛИДНА"
                print(f"  {res['arm']:16s} {res['window'][0]}: "
                      f"net_liq {res['net_profit_liquidation']:>10,.0f} | "
                      f"висяк {res['hang']:>10,.0f} | "
                      f"ног {res['legs_armed']}/{res['legs_asked']} | "
                      f"{res['seconds']:.0f} с [{i}/{len(jobs)}]{warn}", flush=True)

    report(rows, out_dir)
    return 0


def report(rows: list, out_dir: str) -> None:
    """The only comparison that means anything: worst quarter vs typical.

    ON THE COMMON QUARTERS ONLY (2026-08-13). The first version averaged
    whatever each arm happened to have finished - solo over 6 quarters,
    timer over 5, div over 3 - and printed the three medians side by side as
    if they were comparable. They were not: the arms had not seen the same
    market. An arm that is merely BEHIND would look like an arm that is
    better, which is the crudest way there is to fake a result.
    """
    by_arm = {}
    for r in rows:
        if r.get("error") is None:
            by_arm.setdefault(r["arm"], []).append(r)
    common = None
    for rs in by_arm.values():
        wins = {tuple(r["window"]) for r in rs}
        common = wins if common is None else (common & wins)
    common = common or set()
    lines = ["", f"ПЛЕЧИ НА ОБЩИХ {len(common)} КВАРТАЛАХ "
             f"(у каждого посчитано: " +
             ", ".join(f"{a} {len(rs)}" for a, rs in sorted(by_arm.items())) + ")",
             "ПЛЕЧО            кварталов  медиана    худший   отношение  висяков"]
    for arm, rs in sorted(by_arm.items()):
        rs = [r for r in rs if tuple(r["window"]) in common]
        if not rs:
            continue
        nl = [r["net_profit_liquidation"] for r in rs]
        med, worst = st.median(nl), min(nl)
        hangs = sum(1 for r in rs if (r.get("hang") or 0) < -1)
        ratio = (worst / med) if med else float("nan")
        lines.append(f"{arm:16s} {len(rs):>9} {med:>9,.0f} {worst:>9,.0f} "
                     f"{ratio:>11.1f} {hangs:>8}")
    lines.append("")
    lines.append("Отношение худшего к медианному - единственная величина, из")
    lines.append("которой размер позиции СОКРАЩАЕТСЯ: N ботов множат обе строки")
    lines.append("одинаково. Если оно не сдвинулось, копии дали плечо, а не")
    lines.append("расхождение путей.")
    text = "\n".join(lines)
    print(text, flush=True)
    with open(os.path.join(out_dir, "report.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
