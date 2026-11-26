# -*- coding: utf-8 -*-
"""T-569 accept 8: WHAT A LIVE RESTART COSTS THE CANDLE FILTER - the live restarts of the enabled bots and the state of the filter's minute at each of them.

WHY. The fresh feed of a restarted bot forgets the bar range of the minute in progress (`python_bridge/live/feed.py`), so for the rest of that minute (19-53 ticks) the candle filter (`vol_candle_max_size`,
15 pips on a 1-minute candle on every live card) sees only the ticks since the restart. That matters only when the minute BEFORE the restart already carried a range near the gate. Measured 07.10 on the real logs:
150 restarts of the 14 bots in 30 days, 67 of them with ticks in the minute before, the range of that minute 0.2-1.2 pips against the gate of 15, so the carry (a field of state v2) was NOT shipped; this tool is the
rule for re-opening that decision: a restart whose minute before it carried half the gate (7.5 pips) or more is a line of the report and the exit code is 1.

READ-ONLY: the startup lines of each bot's alerts.log (`live driver up`, the machine's clock, which equals the tape's server clock while both brokers are on GMT+3) and its tape through scripts/tape_files.py.

    python -X utf8 scripts/restart_candle_census.py [--days 30] [--manifest C:/MT5Live/autostart.json]
    python -X utf8 scripts/restart_candle_census.py --self-test
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import os
import re
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DEFAULT_MANIFEST = r"<MT5_LIVE_HOME>\autostart.json"
UP = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \[INFO\] live driver up")
HALF = 0.5


def restarts(log_path: str, since: dt.datetime) -> list:
    out = []
    try:
        fh = open(log_path, encoding="utf-8", errors="replace")
    except OSError:
        return out
    with fh:
        for ln in fh:
            m = UP.match(ln)
            if m:
                t = dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
                if t >= since:
                    out.append(t)
    return out


def minute_range(msc: np.ndarray, bid: np.ndarray, t: dt.datetime, tf_min: int, pip: float) -> float:
    """The range in pips of the candle in progress at `t` over the ticks BEFORE `t` (NaN: no tick in it - the bot was down or the market closed)."""
    t_ms = calendar.timegm(t.timetuple()) * 1000
    step = tf_min * 60_000
    a = (t_ms // step) * step
    i0, i1 = np.searchsorted(msc, a), np.searchsorted(msc, t_ms)
    seg = bid[i0:i1]
    seg = seg[seg > 0]
    return float((seg.max() - seg.min()) / pip) if len(seg) >= 2 else float("nan")


def gate_of(card: dict) -> tuple:
    base = card.get("settings") or {}
    sides = [{**base, **(card.get("settings_buy") or {})}, {**base, **(card.get("settings_sell") or {})}]
    gate = max(float(s.get("vol_candle_max_size") or 0) for s in sides)
    tf = int(sides[0].get("vol_candle_timeframe_minutes") or 1)
    return gate, tf


def census(manifest_path: str = DEFAULT_MANIFEST, days: float = 30.0, now: dt.datetime | None = None) -> dict:
    import tape_files as TF
    now = now or dt.datetime.now()
    since = now - dt.timedelta(days=days)
    man = json.load(open(manifest_path, encoding="utf-8-sig"))
    rows = []
    for b in man.get("bots", []):
        if b.get("enabled", True) is False:
            continue
        try:
            card = json.load(open(b["config"], encoding="utf-8-sig"))
            sd = card["state_dir"]
            sym = card["symbol"]
        except (OSError, ValueError, KeyError):
            continue
        pip = 0.01 if "JPY" in sym else 1e-4
        gate, tf = gate_of(card)
        ups = restarts(os.path.join(sd, "alerts.log"), since)
        ranges = []
        if ups:
            try:
                rec = TF.records(sd)
                msc, bid = rec["msc"], rec["bid"]
                ranges = [minute_range(msc, bid, t, tf, pip) for t in ups]
            except FileNotFoundError:
                ranges = [float("nan")] * len(ups)
        rows.append({"bot": b.get("name"), "symbol": sym, "gate": gate, "tf": tf, "restarts": ups, "ranges": ranges})
    flagged = [(r["bot"], t, x) for r in rows for t, x in zip(r["restarts"], r["ranges"]) if x == x and r["gate"] and x >= HALF * r["gate"]]
    return {"rows": rows, "flagged": flagged, "days": days, "now": now}


def render(c: dict) -> list:
    tot = sum(len(r["restarts"]) for r in c["rows"])
    known = sum(1 for r in c["rows"] for x in r["ranges"] if x == x)
    L = ["RESTARTS VS THE CANDLE FILTER (T-569 accept 8), last %.0f days: %d bots, %d restarts, the minute before had ticks in %d" % (c["days"], len(c["rows"]), tot, known)]
    for r in c["rows"]:
        k = [x for x in r["ranges"] if x == x]
        L.append("  %-18s %-9s gate %4.0f pips (%d min)  restarts %2d  minute known %2d  max range %s" % (r["bot"], r["symbol"], r["gate"], r["tf"], len(r["restarts"]), len(k), ("%.1f" % max(k)) if k else "-"))
    if c["flagged"]:
        L.append("A RESTART IN A VOLATILE MINUTE (range >= half the gate) - the carry decision is to be re-opened:")
        for bot, t, x in c["flagged"]:
            L.append("  %s  %s  range %.1f pips" % (bot, t.strftime("%Y-%m-%d %H:%M:%S"), x))
    else:
        L.append("no restart came near the gate (the decision of 07.10 stands: the bar-range carry is not shipped)")
    return L


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", default=DEFAULT_MANIFEST)
    ap.add_argument("--days", type=float, default=30.0)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    c = census(a.manifest, a.days)
    print("\n".join(render(c)))
    return 1 if c["flagged"] else 0


def self_test() -> int:
    import struct
    bad = []

    def check(cond, what):
        if not cond:
            bad.append(what)

    now = dt.datetime(2026, 10, 7, 12, 0, 0)
    with tempfile.TemporaryDirectory() as td:
        sd = os.path.join(td, "bot_state_x")
        os.makedirs(sd)
        t0 = dt.datetime(2026, 10, 6, 10, 0, 0)
        t_calm, t_wild, t_old, t_down = dt.datetime(2026, 10, 6, 10, 0, 30), dt.datetime(2026, 10, 6, 14, 0, 40), dt.datetime(2026, 8, 1, 9, 0, 0), dt.datetime(2026, 10, 6, 18, 0, 20)
        with open(os.path.join(sd, "alerts.log"), "w", encoding="utf-8") as f:
            for t in (t_calm, t_wild, t_old, t_down):
                f.write("%s [INFO] live driver up: EURUSD magic 1 account 2\n" % t.strftime("%Y-%m-%d %H:%M:%S"))
            f.write("2026-10-06 10:05:00 [INFO] heartbeat: ticks=5\n")
        rows = []
        for start, spread in ((t0, 0.00003), (dt.datetime(2026, 10, 6, 14, 0, 0), 0.0009)):          # a calm minute (0.3 pips) and a wild one (9 pips) before the restarts
            base = calendar.timegm(start.timetuple()) * 1000
            for k in range(20):
                rows.append((base + k * 1000, 1.1 + (spread if k % 2 else 0.0), 1.1002))
        with open(os.path.join(sd, "ticks.bin"), "wb") as f:
            for m, b_, a_ in rows:
                f.write(struct.pack("<qdd", m, b_, a_))
        card = {"symbol": "EURUSD", "state_dir": sd, "settings_buy": {"vol_candle_max_size": 15, "vol_candle_timeframe_minutes": 1}, "settings_sell": {"vol_candle_max_size": 15}}
        cpath = os.path.join(td, "card.json")
        json.dump(card, open(cpath, "w", encoding="utf-8"))
        man = os.path.join(td, "autostart.json")
        json.dump({"bots": [{"name": "X", "config": cpath, "enabled": True}, {"name": "OFF", "config": cpath, "enabled": False}]}, open(man, "w", encoding="utf-8"))
        c = census(man, 30.0, now=now)
        r = c["rows"][0]
        check(len(c["rows"]) == 1 and len(r["restarts"]) == 3, "the disabled bot and the restart older than the window are not counted: %r" % len(r["restarts"]))
        calm, wild, down = r["ranges"]
        check(abs(calm - 0.3) < 1e-6, "the calm minute reads 0.3 pips: %r" % calm)
        check(abs(wild - 9.0) < 1e-6, "the wild minute reads 9 pips: %r" % wild)
        check(down != down, "a restart with no tick in its minute is NaN, not zero")
        check(len(c["flagged"]) == 1 and c["flagged"][0][1] == t_wild, "only the wild minute (9 >= 7.5 pips) is flagged: %r" % c["flagged"])
        check(any("re-opened" in x for x in render(c)) and any("range 9.0 pips" in x for x in render(c)), "the report names the flagged restart")
        c2 = census(man, 0.1, now=dt.datetime(2026, 10, 6, 18, 30, 0))                 # a window of 2.4 hours that holds only the restart with no tick before it
        check(len(c2["rows"][0]["restarts"]) == 1 and c2["flagged"] == [] and any("no restart came near the gate" in x for x in render(c2)), "no flagged restart: the decision stands")
        check(gate_of({"settings": {"vol_candle_max_size": 10}, "settings_buy": {"vol_candle_max_size": 15}}) == (15.0, 1), "the gate is the larger of the two sides over the base settings")
    print("restart_candle_census self-test: %s" % ("OK" if not bad else "FAILED"))
    for x in bad:
        print("  - " + x)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
