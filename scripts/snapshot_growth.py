# -*- coding: utf-8 -*-
"""T-557: THE GROWTH OF THE LIVE BOTS' SNAPSHOTS - sizes, capacity, the date of the next doubling.

FOUND 05.10.2026 (core-digger, then measured here): `snapshot.pkl` of every live bot is an EXACT power of two (33.6, 67.2, 134.3, 268.5 MB) - the doubling of a per-tick curve buffer
(python_bridge/engine/curves.py:46-52) that nobody trims (live_bot_demo.py leaves collect_float_curve=True); each file is rewritten and fsync'd every 30 s. Against the tick counts of 20 state
folders: 0.57-0.91M ticks -> 2^25 bytes, 1.06-1.68M -> 2^26, 2.28-2.97M -> 2^27, 4.3-5.68M -> 2^28, i.e. 32 bytes a tick, the capacity is the next power of two of the tick count, and
the next doubling of a bot comes when its ticks pass that capacity (alfa AUDCAD: 5.68M of 2^23 = 8.39M, about 155k ticks a day over the last week -> 23.10). This instrument turns the measurement into a line
the briefing prints, so the number is read at the start of every session and nobody has to remember to measure it.

    python -X utf8 scripts/snapshot_growth.py            # the table of every bot state folder
    python -X utf8 scripts/snapshot_growth.py --brief    # the lines the session briefing prints (only what needs attention)
    python -X utf8 scripts/snapshot_growth.py --self-test
"""
# table:ok - a monitoring table of file sizes, no arms and no verdict between configs
from __future__ import annotations

import argparse
import datetime as dt
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

LIVE_ROOT = "C:/MT5Live"
TICK = np.dtype([("msc", "<i8"), ("bid", "<f8"), ("ask", "<f8")])    # python_bridge/live/tape.py: 24 bytes a tick
BYTES_PER_TICK = 32          # measured 05.10: size / (power-of-two tick capacity) of 20 state folders
BIG_MB = 200.0               # a snapshot above this is a line of the briefing
SOON_DAYS = 21.0             # a doubling nearer than this is a line of the briefing
RATE_DAYS = 7.0              # the tick rate is the mean of the last week of the tape
STALE_DAYS = 3.0             # a tape whose last tick is older than this belongs to a bot that is not running: its snapshot is not rewritten and does not grow
NEXT_MIN_MB = 100.0          # the doubling the briefing announces is the nearest one among snapshots of at least this size (it becomes BIG_MB)


def capacity_ticks(ticks: int) -> int:
    """The tick capacity of a doubling buffer that holds `ticks` (the next power of two; a buffer that is exactly full is full)."""
    return 1 if ticks <= 1 else 1 << int(math.ceil(math.log2(ticks)))


def tick_rate_per_day(path: str, days: float = RATE_DAYS) -> float | None:
    """Ticks a day over the last `days` of the tape (a binary search on the memory-mapped time column: no copy of the file)."""
    n = os.path.getsize(path) // TICK.itemsize
    if n < 1000:
        return None
    m = np.memmap(path, dtype=TICK, mode="r")
    t_last = int(m[n - 1]["msc"])
    target = t_last - int(days * 86_400_000)
    lo, hi = 0, n - 1
    while lo < hi:                                    # the first index whose time is >= target
        mid = (lo + hi) // 2
        if int(m[mid]["msc"]) < target:
            lo = mid + 1
        else:
            hi = mid
    t0 = int(m[lo]["msc"])
    span_days = (t_last - t0) / 86_400_000.0
    return (n - lo) / span_days if span_days > 0.05 else None


def last_tick_time(path: str) -> dt.datetime:
    """The server-labelled time of the last tick of the tape."""
    n = os.path.getsize(path) // TICK.itemsize
    m = np.memmap(path, dtype=TICK, mode="r")
    return dt.datetime.utcfromtimestamp(int(m[n - 1]["msc"]) / 1000.0)


def row_of(state_dir: str, now: dt.datetime | None = None) -> dict | None:
    """One bot state folder: snapshot size, ticks, the capacity they imply, the fill share and the days to the next doubling; None without a live snapshot or tape."""
    from scripts import tape_files                    # T-570: the tape is a LIST of files (finished days under tape/ + the active ticks.bin); `ticks` is the whole tape
    snap, tape = os.path.join(state_dir, "snapshot.pkl"), os.path.join(state_dir, "ticks.bin")
    if not (os.path.exists(snap) and tape_files.files(state_dir)):
        return None
    ticks = tape_files.tick_count(state_dir)
    if ticks < 1000:
        return None
    size = os.path.getsize(snap)
    cap = capacity_ticks(ticks)
    now = now or dt.datetime.now()
    last = tape_files.last_msc(state_dir)
    if last is None:
        return None
    age = (now - dt.datetime.utcfromtimestamp(last / 1000.0)).total_seconds() / 86400.0
    stale = age > STALE_DAYS
    # the rate is read from the ACTIVE file only (a binary search on its memory map); right after a day rotation it has little to go on and the rate is None, which the briefing already handles
    rate = None if stale or not os.path.exists(tape) else tick_rate_per_day(tape)
    days = ((cap - ticks) / rate) if rate else None
    return {"name": os.path.basename(state_dir.rstrip("/\\")), "snapshot_mb": size / 1e6, "ticks": ticks, "capacity": cap, "fill": ticks / float(cap),
            "implied_bytes_per_tick": size / float(cap), "rate": rate, "days": days, "when": (now + dt.timedelta(days=days)) if days is not None else None,
            "stale": stale, "age_days": age}


def rows(root: str = LIVE_ROOT, now: dt.datetime | None = None) -> list:
    out = []
    for n in sorted(os.listdir(root)):
        d = os.path.join(root, n)
        if n.startswith("bot_state") and os.path.isdir(d):
            r = row_of(d, now)
            if r:
                out.append(r)
    return out


def attention(r: dict) -> bool:
    if r.get("stale"):
        return False
    return r["snapshot_mb"] >= BIG_MB or (r["days"] is not None and r["days"] <= SOON_DAYS and r["snapshot_mb"] >= NEXT_MIN_MB)


def render(rs: list, brief: bool = False) -> list:
    L = []
    show = [r for r in rs if attention(r)] if brief else rs
    if brief:
        live = [r for r in rs if not r.get("stale")]
        if not live:
            return ["снимки ботов: папок с живой лентой и снимком нет"]
        big = [r for r in live if r["snapshot_mb"] >= BIG_MB]
        nxt = min((r for r in live if r["days"] is not None and r["snapshot_mb"] >= NEXT_MIN_MB), key=lambda r: r["days"], default=None)
        L.append("СНИМКИ БОТОВ (T-557): %d работающих, самый большой %.0f МБ; выше %.0f МБ: %d; всего %.0f МБ перезаписываются каждые 30 с" % (
            len(live), max(r["snapshot_mb"] for r in live), BIG_MB, len(big), sum(r["snapshot_mb"] for r in live)))
        if nxt is not None:
            L.append("  ближайшее удвоение: %s через %.0f сут (%s), ленты %.1f млн из %.1f млн тиков, снимок станет вдвое больше" % (
                nxt["name"].replace("bot_state_", ""), nxt["days"], nxt["when"].strftime("%d.%m"), nxt["ticks"] / 1e6, nxt["capacity"] / 1e6))
        return L
    L.append("%-30s %9s %10s %10s %6s %9s %8s %s" % ("папка бота", "снимок МБ", "тиков", "ёмкость", "заполн.", "тиков/сут", "до удвоения", "когда"))
    for r in show:
        L.append("%-30s %9.1f %10d %10d %6.0f%% %9s %8s %s" % (
            r["name"], r["snapshot_mb"], r["ticks"], r["capacity"], 100 * r["fill"], ("%d" % r["rate"]) if r["rate"] else "-",
            ("%.0f сут" % r["days"]) if r["days"] is not None else "-", r["when"].strftime("%d.%m") if r["when"] else ("лента стоит %.0f сут" % r["age_days"] if r.get("stale") else "-")))
    return L


def self_test() -> int:
    import tempfile
    n = 0

    def check(c, m):
        nonlocal n
        n += 1
        assert c, m
    check(capacity_ticks(1) == 1 and capacity_ticks(1000) == 1024 and capacity_ticks(1024) == 1024 and capacity_ticks(1025) == 2048 and capacity_ticks(5_683_288) == 8_388_608, "capacity")
    check(capacity_ticks(0) == 1 and capacity_ticks(2) == 2 and capacity_ticks(3) == 4, "capacity of the smallest buffers")
    import calendar
    with tempfile.TemporaryDirectory() as td:
        now = dt.datetime(2026, 10, 5, 12, 0)
        end_ms = calendar.timegm(now.timetuple()) * 1000 - 3_600_000                 # the tape ends an hour before `now`
        d = os.path.join(td, "bot_state_x")
        os.makedirs(d)
        n_ticks = 7000                                                              # 7 days at 1000 a day
        rec = np.zeros(n_ticks, dtype=TICK)
        rec["msc"] = end_ms - (n_ticks - 1 - np.arange(n_ticks)) * (7 * 86_400_000 // n_ticks)
        rec["bid"], rec["ask"] = 1.0, 1.0001
        rec.tofile(os.path.join(d, "ticks.bin"))
        with open(os.path.join(d, "snapshot.pkl"), "wb") as f:
            f.write(b"\0" * (1 << 16))
        r = row_of(d, now)
        check(r is not None and r["ticks"] == 7000 and r["capacity"] == 8192 and abs(r["rate"] - 1000.0) < 20.0 and not r["stale"], r)
        check(abs(r["days"] - (8192 - 7000) / r["rate"]) < 1e-9 and r["when"] == now + dt.timedelta(days=r["days"]), "days to the doubling")
        check(abs(r["fill"] - 7000 / 8192.0) < 1e-12 and abs(r["implied_bytes_per_tick"] - (1 << 16) / 8192.0) < 1e-12, "fill share and the bytes per capacity tick")
        check(not attention(r), "a 65 KB snapshot is no news")
        big = dict(r, snapshot_mb=268.5)
        soon = dict(r, snapshot_mb=134.0, days=10.0)
        late = dict(r, snapshot_mb=134.0, days=60.0)
        check(attention(big) and attention(soon) and not attention(late) and not attention(dict(r, snapshot_mb=50.0, days=1.0)), "attention rules")
        check(attention(dict(r, snapshot_mb=200.0, days=None)) and not attention(dict(r, snapshot_mb=199.9, days=None)), "200 MB is the line, and a snapshot without a forecast is judged by its size only")
        check(attention(dict(r, snapshot_mb=100.0, days=21.0)) and not attention(dict(r, snapshot_mb=99.9, days=21.0)) and not attention(dict(r, snapshot_mb=134.0, days=21.1)), "doubling within 21 days of a snapshot of 100 MB or more")
        check(not attention(dict(big, stale=True)), "a bot that is not running is no news")
        check(rows(td, now)[0]["name"] == "bot_state_x" and rows(td, now)[0]["ticks"] == 7000, "rows over a folder")
        # the same tape seen ten days later: stale, no forecast
        old = row_of(d, now + dt.timedelta(days=10))
        check(old["stale"] and old["rate"] is None and old["days"] is None and old["when"] is None and old["age_days"] > 9.9, old)
        # a tape shorter than a thousand ticks and a folder without a snapshot are not rows
        d2 = os.path.join(td, "bot_state_y")
        os.makedirs(d2)
        rec[:500].tofile(os.path.join(d2, "ticks.bin"))
        open(os.path.join(d2, "snapshot.pkl"), "wb").close()
        d3 = os.path.join(td, "bot_state_z")
        os.makedirs(d3)
        rec.tofile(os.path.join(d3, "ticks.bin"))
        d5 = os.path.join(td, "not_a_bot")
        os.makedirs(d5)
        rec.tofile(os.path.join(d5, "ticks.bin"))
        with open(os.path.join(d5, "snapshot.pkl"), "wb") as f:
            f.write(b"\0" * 4096)
        check([x["name"] for x in rows(td, now)] == ["bot_state_x"], [x["name"] for x in rows(td, now)])
        check(tick_rate_per_day(os.path.join(d2, "ticks.bin")) is None, "a tape of 500 ticks has no rate")
        # the rate looks at the LAST week only: three weeks of tape, the first two slow, the last fast
        d4 = os.path.join(td, "bot_state_w")
        os.makedirs(d4)
        slow = end_ms - 21 * 86_400_000 + np.arange(2000) * (14 * 86_400_000 // 2000)
        fast = slow[-1] + (np.arange(7000) + 1) * (7 * 86_400_000 // 7000)
        rec2 = np.zeros(9000, dtype=TICK)
        rec2["msc"] = np.concatenate((slow, fast))
        rec2["bid"], rec2["ask"] = 1.0, 1.0001
        rec2.tofile(os.path.join(d4, "ticks.bin"))
        check(abs(tick_rate_per_day(os.path.join(d4, "ticks.bin")) - 1000.0) < 20.0, tick_rate_per_day(os.path.join(d4, "ticks.bin")))
        # the rate is the mean of the whole last week: 3 days at 500 a day, then 4 days at 1000 a day -> 785.7 (not the last hours' pace, not a longer mean)
        d6 = os.path.join(td, "bot_state_v")
        os.makedirs(d6)
        a_ms = end_ms - 14 * 86_400_000 + np.arange(1400) * (7 * 86_400_000 // 1400)                  # 14 .. 7 days ago: 200 a day
        b_ms = end_ms - 7 * 86_400_000 + np.arange(1500) * (3 * 86_400_000 // 1500)                  # 7 .. 4 days ago: 500 a day
        c_ms = end_ms - 4 * 86_400_000 + (np.arange(4000) + 1) * (4 * 86_400_000 // 4000)            # the last 4 days: 1000 a day
        rec3 = np.zeros(1400 + 1500 + 4000, dtype=TICK)
        rec3["msc"] = np.concatenate((a_ms, b_ms, c_ms))
        rec3["bid"], rec3["ask"] = 1.0, 1.0001
        rec3.tofile(os.path.join(d6, "ticks.bin"))
        check(abs(tick_rate_per_day(os.path.join(d6, "ticks.bin")) - 785.7) < 15.0, tick_rate_per_day(os.path.join(d6, "ticks.bin")))
        # a tape that spans one day still has a rate, one that spans a few minutes does not
        d7 = os.path.join(td, "bot_state_u")
        os.makedirs(d7)
        rec4 = np.zeros(3000, dtype=TICK)
        rec4["msc"] = end_ms - 86_400_000 + np.arange(3000) * (86_400_000 // 3000)
        rec4["bid"], rec4["ask"] = 1.0, 1.0001
        rec4.tofile(os.path.join(d7, "ticks.bin"))
        check(abs(tick_rate_per_day(os.path.join(d7, "ticks.bin")) - 3000.0) < 30.0, "a one-day tape: %r" % tick_rate_per_day(os.path.join(d7, "ticks.bin")))
        d8 = os.path.join(td, "bot_state_t")
        os.makedirs(d8)
        rec5 = np.zeros(2000, dtype=TICK)
        rec5["msc"] = end_ms - 600_000 + np.arange(2000) * (600_000 // 2000)
        rec5["bid"], rec5["ask"] = 1.0, 1.0001
        rec5.tofile(os.path.join(d8, "ticks.bin"))
        check(tick_rate_per_day(os.path.join(d8, "ticks.bin")) is None, "a ten-minute tape has no rate")
    b1 = dict(big, name="bot_state_big", days=14.2, when=dt.datetime(2026, 10, 19), ticks=5_683_288, capacity=8_388_608, fill=0.68, rate=190000.0)
    b2 = dict(b1, name="bot_state_small", snapshot_mb=33.6, days=1.0, when=dt.datetime(2026, 10, 6))                     # a small snapshot doubles sooner: not the one announced
    b3 = dict(b1, name="bot_state_retired", snapshot_mb=268.5, days=None, when=None, stale=True, age_days=21.0)
    lines = render([b1, b2, b3], brief=True)
    check(len(lines) == 2 and "СНИМКИ БОТОВ" in lines[0] and "через 14 сут (19.10)" in lines[1] and "big" in lines[1], lines)
    check("2 работающих" in lines[0] and "всего 302 МБ" in lines[0], lines[0])                                           # the retired bot is not counted
    check("самый большой 268 МБ" in lines[0] and "выше 200 МБ: 1" in lines[0], lines[0])
    b4 = dict(b1, name="bot_state_soonest", snapshot_mb=134.3, days=5.0, when=dt.datetime(2026, 10, 10), ticks=3_000_000, capacity=4_194_304)
    lines2 = render([b1, b2, b3, b4], brief=True)
    check("soonest через 5 сут (10.10)" in lines2[1] and "3.0 млн из 4.2 млн тиков" in lines2[1], lines2)
    check(render([b3], brief=True) == ["снимки ботов: папок с живой лентой и снимком нет"], "no live tape, no briefing numbers")
    tbl = render([b1, b3], brief=False)
    check(len(tbl) == 3 and "лента стоит 21 сут" in tbl[2], tbl)
    print("snapshot_growth self-test: OK (%d checks)" % n)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--brief", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    print("\n".join(render(rows(), brief=a.brief)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
