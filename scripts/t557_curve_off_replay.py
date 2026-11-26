# -*- coding: utf-8 -*-
"""T-557 accept 3: the LIVE engine with and without the per-tick floating curve decides the same - checked on a REAL tape.

The snapshot of a live bot doubles with its tape because the engine keeps a per-tick floating-result curve nobody reads (core-digger, 06.10: no reader in the live layer,
no decision depends on it).  The fix is `collect_float_curve=False` in scripts/live_bot_demo.py (and a restore that does not bring the flag back from an old snapshot).  Before
it is applied to a bot that trades, this replay shows on the live bot's OWN recorded tape that the real classes (LiveTickGridEngine, LiveAccount, LiveFeed, SimBroker) give the
same cycles, orders, pendings, gate denials and broker events with the flag True and False.  SimBroker is a perfect broker: this says nothing about broker-side rejections.

    python -X utf8 scripts/t557_curve_off_replay.py --run [--ticks N]     # the live robo EURCAD tape, the live JSON as the bot reads it
    python -X utf8 scripts/t557_curve_off_replay.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T557_curve_off_replay.txt")


def build(inp: dict, collect: bool):
    """Both sides of the live engine on a perfect broker, one shared gate timer - the way scripts/live_bot_demo.py builds them, only the broker is a simulator."""
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import GateTimers
    from python_bridge.live.broker_port import SimBroker
    from python_bridge.live.engine_live import LiveTickGridEngine
    broker = SimBroker()
    gates = GateTimers()

    def mk(is_buy):
        return LiveTickGridEngine(broker, inp["s_buy"] if is_buy else inp["s_sell"], pip_size=inp["pip"], contract_size=inp["contract"], is_buy=is_buy,
                                  point_size=inp["point"], account_leverage=inp["leverage"], shared_gates=gates, margin_hedged=inp["margin_hedged"],
                                  delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), collect_float_curve=collect)
    short, long_ = mk(False), mk(True)
    return short, long_, broker


def run_one(inp: dict, times, bids, asks, collect: bool) -> dict:
    """The whole tape through the live classes tick by tick; returns what the run decided (see outcome) and how long the floating curve got."""
    from python_bridge.engine.tick_core import _PRELUDE_SKIP, _PRELUDE_STOP
    from python_bridge.live.account import LiveAccount
    from python_bridge.live.feed import LiveFeed
    from python_bridge.live.sim_harness import apply_sim_events_two
    short, long_, broker = build(inp, collect)
    feed = LiveFeed([short, long_])
    feed.append(times, bids, asks)
    acct = LiveAccount(short, long_, None, 10000.0, None, False)
    for i in range(len(times)):
        ev = broker.on_tick(bids[i], asks[i])
        if ev:
            apply_sim_events_two(short, long_, ev, times[i])
        out = acct.tick_prelude(i)
        if out == _PRELUDE_SKIP:
            continue
        if out == _PRELUDE_STOP:
            break
        short._step_tick(i)
        long_._step_tick(i)
    res = outcome(short, long_, broker, acct)
    res["curve_len"] = len(short.floating_pnl_curve) + len(long_.floating_pnl_curve)
    return res


def outcome(short, long_, broker, acct) -> dict:
    """Everything that is a DECISION: cycles, realized money, open orders, pending stops, gate denials, versions, the broker's open positions and events, the account state."""
    from python_bridge.engine.orders import cycle_to_dict

    def side(e):
        return {"cycles": [cycle_to_dict(c) for c in e.cycles], "realized": e.realized_total, "orders": [(o.lvl, o.open_price, o.lot, o.ticket) for o in e.orders],
                "pend": [(p.lvl, p.price, p.lot, p.ticket) for p in e.pending_stops], "denials": dict(e.gate_denials), "bver": e._basket_ver, "cver": e._costs_ver}
    return {"short": side(short), "long": side(long_), "broker_pos": sorted(broker.positions), "broker_pend": sorted(broker.pendings), "n_events": len(broker.events),
            "acct": acct.snapshot()}


def differences(a: dict, b: dict) -> list:
    """The top-level keys of two outcomes that differ (a key inside `short`/`long` is named side.key); empty = identical."""
    out = []
    for k in sorted(set(a) | set(b)):
        if k == "curve_len":
            continue
        if isinstance(a.get(k), dict) and isinstance(b.get(k), dict) and k in ("short", "long"):
            out.extend("%s.%s" % (k, kk) for kk in sorted(set(a[k]) | set(b[k])) if a[k].get(kk) != b[k].get(kk))
        elif a.get(k) != b.get(k):
            out.append(k)
    return out


def replay(inp: dict, times, bids, asks, log=print) -> dict:
    t0 = time.time()
    on = run_one(inp, times, bids, asks, True)
    t1 = time.time()
    off = run_one(inp, times, bids, asks, False)
    t2 = time.time()
    diff = differences(on, off)
    cyc = len(on["short"]["cycles"]) + len(on["long"]["cycles"])
    log("%d ticks: flag True %.0f s (curve %d points), flag False %.0f s (curve %d points); cycles %d, broker events %d; differences: %s" % (
        len(times), t1 - t0, on["curve_len"], t2 - t1, off["curve_len"], cyc, on["n_events"], diff or "none"))
    return {"ticks": len(times), "seconds_on": t1 - t0, "seconds_off": t2 - t1, "curve_on": on["curve_len"], "curve_off": off["curve_len"], "cycles": cyc,
            "events": on["n_events"], "pos_end": (len(on["broker_pos"]), len(on["broker_pend"])), "diff": diff}


def main_run(ticks: int | None, write: bool = True) -> int:
    import t556_static_twin as T6
    from scripts.tape_files import load_state as tape_load_state            # T-570: the tape is a LIST of files (finished days + ticks.bin)
    cfg = T6.load_family()
    inp = T6.engine_inputs(cfg)
    df, _ = tape_load_state(cfg["state_dir"], allow_seams=False)
    if ticks:
        df = df.iloc[:ticks].reset_index(drop=True)
    r = replay(inp, df["time"].values, df["bid"].values, df["ask"].values)
    first, last = T6.hours_of(df["time"].iloc[0]), T6.hours_of(df["time"].iloc[-1])
    from provenance import stamp
    L = ["T-557: ЖИВОЙ ДВИЖОК С КРИВОЙ ПЛАВАЮЩЕГО РЕЗУЛЬТАТА ПО ТИКАМ И БЕЗ НЕЁ НА НАСТОЯЩЕЙ ЛЕНТЕ ЖИВОГО БОТА",
         stamp(profile="без издержек (SimBroker - идеальный брокер, задержка 0)", units={"тиков": r["ticks"], "пар": 1},
               window="живая лента robo EURCAD %s .. %s (серверные часы)" % (T6.fmt_h(first), T6.fmt_h(last)),
               source="C:/MT5Live/bot_state_robo_eurcad_t239/ticks.bin, C:/MT5Live/live_family_robo_eurcad.json"),
         "сформирован %s скриптом scripts/t557_curve_off_replay.py (только чтение; настоящие классы живого слоя на симуляторе брокера)" % dt.datetime.now().strftime("%d.%m.%Y %H:%M"), "",
         "ВОПРОС. Меняет ли флаг collect_float_curve (False вместо True) хоть одно решение живого движка? Если нет, кривую можно не вести: снимок бота перестаёт расти (T-557).", "",
         "РЕЗУЛЬТАТ: %d тиков живой ленты; кривая с флагом True %d точек, с флагом False %d; циклов %d, событий брокера %d, к концу открытых позиций %d и отложенных %d." % (
             r["ticks"], r["curve_on"], r["curve_off"], r["cycles"], r["events"], r["pos_end"][0], r["pos_end"][1]),
         "РАЗЛИЧИЯ в циклах, деньгах, ордерах, отложенных, отказах, версиях, позициях и событиях брокера, состоянии счёта: %s." % ("НЕТ - решения те же до байта" if not r["diff"] else ", ".join(r["diff"])),
         "ВРЕМЯ: с кривой %.0f с, без неё %.0f с." % (r["seconds_on"], r["seconds_off"]), "",
         "ГРАНИЦА: SimBroker - идеальный брокер, он не знает отказов, requote и окон связи; это сверка решений движка, а не исполнения (T-243). Перезапуск с настоящим снимком проверяется отдельно (T-557 accept 5)."]
    txt = "\n".join(L) + "\n"
    print(txt)
    if write:
        with io.open(OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        print("written:", os.path.relpath(OUT_TXT, ROOT))
    return 0 if not r["diff"] else 1


def _synthetic(n: int, seed: int = 3):
    rng = np.random.default_rng(seed)
    t0 = np.datetime64("2025-01-01T12:00:00", "ns")
    times = t0 + (np.arange(n) * 2_000_000_000).astype("timedelta64[ns]")
    px, p = np.empty(n), 1.1000
    for k in range(n):
        p += rng.normal(0, 0.6) * 1e-4 - 0.002 * (p - 1.1000)
        if rng.random() < 0.0004:
            p += rng.choice([-1.0, 1.0]) * rng.uniform(35, 90) * 1e-4
        px[k] = p
    bids = np.round(px, 5)
    return times, bids, np.round(bids + 2e-4, 5)


def _inputs(**ov):
    from python_bridge.engine.settings import EngineSettings
    base = dict(lots=0.05, grid_step=10, take_proffit=15, take_proffit_level1=0, multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0, mult_stop=0, max_lot=0.0,
                max_open_orders=15, vol_candle_max_size=0, max_spread=30, max_spread_stop_trading_timing=30)
    base.update(ov)
    s = EngineSettings(**base)
    return {"s_buy": s, "s_sell": s, "pip": 1e-4, "point": 1e-5, "contract": 100000.0, "leverage": 500, "margin_hedged": None}


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)
    times, bids, asks = _synthetic(6000)
    inp = _inputs()
    on = run_one(inp, times, bids, asks, True)
    off = run_one(inp, times, bids, asks, False)
    check(len(on["short"]["cycles"]) + len(on["long"]["cycles"]) >= 3, "the synthetic tape trades: %d cycles" % (len(on["short"]["cycles"]) + len(on["long"]["cycles"])))
    check(on["n_events"] > 0, "the broker saw events")
    check(differences(on, off) == [], "the live engine decides the same with and without the curve: %r" % differences(on, off))
    check(0.95 * 12000 <= on["curve_len"] <= 12000 and off["curve_len"] == 0, "the flag is what stops the curve (True: about a point a tick per side, False: none): %r %r" % (on["curve_len"], off["curve_len"]))
    other = run_one(_inputs(grid_step=7), times, bids, asks, True)
    check(differences(on, other) != [], "the comparison sees a real difference (another grid step)")
    check("short.cycles" in differences(on, other) or "long.cycles" in differences(on, other), "a different grid step differs in the cycles: %r" % differences(on, other))
    a = {"short": {"cycles": [1], "realized": 2.0}, "long": {"cycles": [1], "realized": 2.0}, "n_events": 3, "curve_len": 5}
    b = {"short": {"cycles": [1], "realized": 2.5}, "long": {"cycles": [1], "realized": 2.0}, "n_events": 3, "curve_len": 9}
    check(differences(a, b) == ["short.realized"], "differences: names the side and the key, ignores the curve length: %r" % differences(a, b))
    check(differences(a, dict(a, n_events=4)) == ["n_events"] and differences(a, dict(a)) == [], "differences: a top-level key; equal means empty")
    rep = replay(inp, times, bids, asks, log=lambda *x: None)
    check(rep["diff"] == [] and rep["curve_on"] > 11000 and rep["curve_off"] == 0 and rep["ticks"] == 6000, "replay summarizes the comparison: %r" % rep)
    if bad:
        print("t557_curve_off_replay self-test: FAILED")
        for m in bad:
            print("  -", m)
        return 1
    print("t557_curve_off_replay self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--ticks", type=int, default=None, help="with --run: only the first N ticks (nothing is written)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.run:
        return main_run(a.ticks, write=not a.ticks)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
