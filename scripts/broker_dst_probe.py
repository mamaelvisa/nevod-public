#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-564: WHEN does a broker's server clock change, and by which rule (EU or US)? Read-only, from the terminal's own H1 history.

WHY. The live driver measures the server-minus-local offset once per session. A broker's server clock changes by an hour twice a year; a bot that does not know it dies
`FATAL on stale_feed` at the next open (T-564), or its stale-tick guard goes an hour blind. The rule differs by broker (measured 06.10.2026: BrokerR follows the EU dates,
Alfa-Forex the US ones), so the knowledge has to be READ from each terminal and kept where the sessions see it: the briefing prints the days to the next change per broker and
whether the driver carries the patch.

METHOD. The FX market closes on Friday at 17:00 New York: 22:00 UTC while the US is on standard time, 21:00 UTC on US summer time. The LAST H1 bar of a week starts an hour before
the server's close, so  offset = (last bar's hour + 1) - (UTC close hour)  - 2 or 3 hours for an EET server. A week whose last bar is not a whole Friday hour, or whose offset falls
outside 0..14 h (a holiday's early close), is dropped and counted. A change of the offset between two consecutive regular weeks is a change of the server's clock between those two
Fridays; each rule's switch dates (EU: the last Sunday of March and of October; US: the second Sunday of March and the first Sunday of November) are checked against that interval and
that direction. The rule is 'EU' or 'US' only when every observed change fits it and not the other; with no change in the span, or a mixed answer, it is 'unknown' - never a guess.

    python -X utf8 scripts/broker_dst_probe.py              # attach READ-ONLY to each gateway of the manifest (as the watchdog's link probe), write the report
    python -X utf8 scripts/broker_dst_probe.py --show       # the stored schedule: days to the next change per broker (what the briefing prints)
    python -X utf8 scripts/broker_dst_probe.py --self-test
"""
# table:ok - a calendar instrument: it prints dates and offsets, not run results
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from provenance import stamp  # noqa: E402  - the origin of the numbers goes into the head of every report (T-279)

DEFAULT_MANIFEST = r"<MT5_LIVE_HOME>\autostart.json"
REPORT_JSON = os.path.join(ROOT, "docs", "reports", "T564_broker_clock_schedule.json")
REPORT_TXT = os.path.join(ROOT, "docs", "reports", "T564_broker_clock_schedule.txt")
DRIVER = os.path.join(ROOT, "python_bridge", "live", "driver.py")
PATCH_MARK = "_follow_offset_shift"          # what the driver carries once the T-564 patch is applied (v2 of 07.10; v1 called it _remeasure_offset and was never applied)
GAP_SEC = 6 * 3600                          # a gap between two H1 bars longer than this is a weekend
HISTORY_DAYS = 400                          # a year plus: both changes of a year are inside
MIN_REGULAR_WEEKS = 8
WARN_DAYS = 30                              # the briefing shouts when the next change is this close and the driver has no patch


# ------------------------------------------------------------------ the calendars (pure)
def nth_sunday(year: int, month: int, n: int) -> dt.date:
    """The n-th Sunday of the month (n >= 1), or the LAST one (n = -1)."""
    if n >= 1:
        d = dt.date(year, month, 1)
        d += dt.timedelta(days=(6 - d.weekday()) % 7)
        return d + dt.timedelta(weeks=n - 1)
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    d = nxt - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() + 1) % 7)


def switches(rule: str, year: int) -> dict:
    """{'up': the Sunday the clock goes ahead (+1 h), 'down': the Sunday it goes back} of that year under `rule` ('EU' or 'US')."""
    if rule == "EU":
        return {"up": nth_sunday(year, 3, -1), "down": nth_sunday(year, 10, -1)}
    if rule == "US":
        return {"up": nth_sunday(year, 3, 2), "down": nth_sunday(year, 11, 1)}
    raise ValueError("rule must be EU or US")


def us_summer(day: dt.date) -> bool:
    s = switches("US", day.year)
    return s["up"] <= day < s["down"]


def utc_close_hour(friday: dt.date) -> int:
    """The market's weekly close in UTC: 17:00 New York."""
    return 21 if us_summer(friday) else 22


def next_change(rule: str, today: dt.date, offset_h: int) -> dict | None:
    """The next switch of `rule` on or after `today`, with the offset it leads to (offset_h is the offset now)."""
    if rule not in ("EU", "US"):
        return None
    cands = []
    for year in (today.year, today.year + 1):
        s = switches(rule, year)
        cands += [(s["up"], "up"), (s["down"], "down")]
    for day, direction in sorted(cands):
        if day >= today:
            return {"date": day.isoformat(), "direction": direction, "to_offset_h": offset_h + (1 if direction == "up" else -1), "days": (day - today).days}
    return None


# ------------------------------------------------------------------ the analysis (pure)
def weekly_closes(times: list) -> list:
    """(start of the last bar before a weekend gap, start of the first bar after it) for every gap above GAP_SEC; `times` are H1 bar starts in server time, ascending."""
    return [(times[i - 1], times[i]) for i in range(1, len(times)) if times[i] - times[i - 1] > GAP_SEC]


def week_offsets(times: list) -> tuple:
    """([{'friday': iso date, 'last_bar_hour': h, 'offset_h': n}, ...] regular weeks, the number of irregular weeks dropped)."""
    regular, irregular = [], 0
    for close, _open in weekly_closes(times):
        t = dt.datetime.fromtimestamp(close, dt.timezone.utc).replace(tzinfo=None)
        if t.weekday() != 4 or t.minute or t.second:
            irregular += 1
            continue
        off = t.hour + 1 - utc_close_hour(t.date())
        if not 0 <= off <= 14:
            irregular += 1
            continue
        regular.append({"friday": t.date().isoformat(), "last_bar_hour": t.hour, "offset_h": off})
    return regular, irregular


def find_changes(regular: list) -> list:
    """Changes of the offset between consecutive regular weeks: [{'between': [friday_a, friday_b], 'from': a, 'to': b}]."""
    out = []
    for a, b in zip(regular, regular[1:]):
        if a["offset_h"] != b["offset_h"]:
            out.append({"between": [a["friday"], b["friday"]], "from": a["offset_h"], "to": b["offset_h"]})
    return out


def _fits(rule: str, change: dict) -> bool:
    lo, hi = (dt.date.fromisoformat(x) for x in change["between"])
    if abs(change["to"] - change["from"]) != 1:
        return False
    direction = "up" if change["to"] > change["from"] else "down"
    return any(lo < switches(rule, y)[direction] <= hi for y in range(lo.year, hi.year + 1))


def infer_rule(changes: list) -> str:
    """'EU' / 'US' when every change fits that rule and not the other; 'unknown' with no change or a mixed answer."""
    if not changes:
        return "unknown"
    eu, us = all(_fits("EU", c) for c in changes), all(_fits("US", c) for c in changes)
    return "EU" if eu and not us else "US" if us and not eu else "unknown"


def analyse(times: list, today: dt.date | None = None) -> dict:
    """The whole verdict for one terminal's H1 history."""
    today = today or dt.date.today()
    regular, irregular = week_offsets(times)
    changes = find_changes(regular)
    if len(regular) < MIN_REGULAR_WEEKS:
        rule, why = "unknown", "only %d regular weeks (need %d)" % (len(regular), MIN_REGULAR_WEEKS)
    else:
        rule = infer_rule(changes)
        why = ("no change of the offset inside the span: the rule cannot be read" if not changes
               else "every change fits the %s dates and not the other rule" % rule if rule != "unknown" else "the changes fit neither rule, or both")
    now_h = regular[-1]["offset_h"] if regular else None
    nxt = next_change(rule, today, now_h) if now_h is not None else None
    return {"rule": rule, "why": why, "offset_now_h": now_h, "regular_weeks": len(regular), "irregular_weeks": irregular, "changes": changes, "next_change": nxt,
            "span": [regular[0]["friday"], regular[-1]["friday"]] if regular else None}


# ------------------------------------------------------------------ reading a terminal (the only impure part)
def _child(path: str, symbol: str, portable: bool, d_from: str, d_to: str, out_path: str) -> int:
    """The attach: initialize(path), copy_rates_range H1, shutdown. Writes {'times': [...]} or {'error': ...} to a FILE (never a pipe: T-458)."""
    res: dict
    try:
        import MetaTrader5 as mt5                       # noqa: PLC0415
        if not mt5.initialize(path=path, timeout=15000, portable=portable):
            res = {"error": "initialize failed: %r" % (mt5.last_error(),)}
        else:
            try:
                mt5.symbol_select(symbol, True)
                a = dt.datetime.fromisoformat(d_from).replace(tzinfo=dt.timezone.utc)
                b = dt.datetime.fromisoformat(d_to).replace(tzinfo=dt.timezone.utc)
                rates = None
                for _ in range(6):                      # the terminal fills a range it does not hold yet asynchronously
                    rates = mt5.copy_rates_range(symbol, mt5.TIMEFRAME_H1, a, b)
                    if rates is not None and len(rates) and int(rates[0]["time"]) <= a.timestamp() + 4 * 86400:
                        break
                    time.sleep(3)
                res = {"times": [int(r["time"]) for r in rates]} if rates is not None and len(rates) else {"error": "no bars: %r" % (mt5.last_error(),)}
            finally:
                mt5.shutdown()
    except Exception as e:                              # noqa: BLE001
        res = {"error": "%s: %s" % (type(e).__name__, e)}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(res, f)
    return 0


def read_times(path: str, symbol: str, portable: bool, days: int = HISTORY_DAYS, timeout: float = 150.0) -> dict:
    """The H1 bar starts of one terminal, read in a child with a hard timeout. {'times': [...]} or {'error': ...}."""
    end = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    fd, out_path = tempfile.mkstemp(prefix="dstprobe_", suffix=".json")
    os.close(fd)
    try:
        cmd = [sys.executable, "-X", "utf8", os.path.abspath(__file__), "--child", path, symbol, "1" if portable else "0",
               (end - dt.timedelta(days=days)).strftime("%Y-%m-%dT00:00:00"), end.strftime("%Y-%m-%dT00:00:00"), out_path]
        try:
            subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout, cwd=ROOT)
        except (OSError, subprocess.SubprocessError) as e:
            return {"error": "the child failed: %s" % e}
        try:
            with open(out_path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {"error": "the child left no answer"}
    finally:
        try:
            os.remove(out_path)
        except OSError:
            pass


def gateways(manifest_path: str) -> list:
    """[(label, terminal path, symbol, portable)] - the first enabled bot of each terminal, as the watchdog's link probe takes them."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import live_watchdog as wd                          # noqa: PLC0415
    with open(manifest_path, encoding="utf-8-sig") as f:
        manifest = json.load(f)
    out = []
    for path, info in wd.bot_symbols(manifest).items():
        label = "Alfa-Forex" if "alfa" in path.lower() else "BrokerR" if "mt5live" in path.lower() else os.path.basename(os.path.dirname(path)) or path
        out.append((label, path, info["symbol"], info["portable"]))
    return out


# ------------------------------------------------------------------ the report and the briefing
def render(entries: list) -> str:
    ok = [e for e in entries if e.get("analysis")]
    weeks = sum(e["analysis"]["regular_weeks"] for e in ok)
    spans = sorted({x for e in ok for x in (e["analysis"]["span"] or [])})
    L = ["T-564: ЧАСЫ СЕРВЕРА БРОКЕРА - ПРАВИЛО СМЕНЫ И БЛИЖАЙШАЯ СМЕНА (прибор scripts/broker_dst_probe.py, чтение истории H1 терминалов, без приказов и входа)",
         stamp(profile="боевые терминалы брокеров, история H1 (движок и карточки не участвуют)", units={"терминалов": len(ok), "обычных недель": weeks},
               window="%s..%s" % (spans[0], spans[-1]) if spans else "нет данных"),
         "Метод: рынок закрывается в пятницу в 17:00 по Нью-Йорку (22:00 UTC при зимнем времени США, 21:00 летом); последний часовой бар недели начинается за час до закрытия сервера,",
         "смещение сервера = (час последнего бара + 1) - (час закрытия по UTC); смена смещения между двумя пятницами сверяется с датами ЕС (последнее воскресенье марта и октября) и США",
         "(второе воскресенье марта, первое воскресенье ноября). Правило называется только когда все наблюдённые смены подходят ему и не подходят другому.", ""]
    for e in entries:
        L.append("%s  (%s, %s)" % (e["label"], e["path"], e["symbol"]))
        if e.get("error"):
            L.append("  ОШИБКА чтения: %s" % e["error"])
            L.append("")
            continue
        a = e["analysis"]
        L.append("  недель в разборе: обычных %d, неправильных (раннее закрытие, не пятница) %d; окно пятниц %s .. %s; смещение сейчас: +%s ч" % (
            a["regular_weeks"], a["irregular_weeks"], (a["span"] or ["?", "?"])[0], (a["span"] or ["?", "?"])[1], a["offset_now_h"]))
        for c in a["changes"]:
            L.append("  смена смещения: +%d -> +%d между пятницами %s и %s" % (c["from"], c["to"], c["between"][0], c["between"][1]))
        L.append("  ПРАВИЛО: %s (%s)" % (a["rule"], a["why"]))
        n = a["next_change"]
        L.append("  БЛИЖАЙШАЯ СМЕНА: %s" % ("воскресенье %s, %s (+%s -> +%s), через %d дн. от %s" % (n["date"], "вперёд на час" if n["direction"] == "up" else "назад на час",
                                                                                    a["offset_now_h"], n["to_offset_h"], n["days"], e["measured_on"]) if n else "не вычислена (правило неизвестно)"))
        L.append("")
    return "\n".join(L) + "\n"


def driver_has_patch(driver_path: str = DRIVER) -> bool:
    try:
        with open(driver_path, encoding="utf-8") as f:
            return PATCH_MARK in f.read()
    except OSError:
        return False


def briefing_lines(today: dt.date | None = None, report_json: str = REPORT_JSON, driver_path: str = DRIVER) -> list:
    """What scripts/session_start.py prints: days to the next change per broker from the STORED rule (recomputed for today, not read), and the driver's patch state."""
    today = today or dt.date.today()
    try:
        with open(report_json, encoding="utf-8") as f:
            entries = json.load(f)["gateways"]
    except (OSError, ValueError, KeyError):
        return ["  (расписания смены времени нет: python -X utf8 scripts/broker_dst_probe.py)"]
    patched = driver_has_patch(driver_path)
    out, soonest = [], None
    for e in entries:
        a = e.get("analysis") or {}
        rule, off = a.get("rule"), a.get("offset_now_h")
        if e.get("error") or rule not in ("EU", "US") or off is None:
            out.append("  %s: правило смены времени не установлено (%s)" % (e.get("label"), e.get("error") or a.get("why") or "?"))
            continue
        n = next_change(rule, today, off)
        if n:
            out.append("  %s: правило %s, ближайшая смена %s (через %d дн.), +%d -> +%d" % (e["label"], rule, n["date"], n["days"], off, n["to_offset_h"]))
            soonest = n["days"] if soonest is None else min(soonest, n["days"])
    out.append("  заплатка драйвера T-564 (следование за часовым сдвигом сервера): %s" % ("В ЖИВОМ СЛОЕ" if patched else "НЕТ (docs/patches/T564/, ставить в окне по слову оператора)"))
    if soonest is not None and soonest <= WARN_DAYS and not patched:
        out.append("  !!! до смены времени у брокера %d дн., а заплатки T-564 в драйвере нет: на открытии после смены все боты этого брокера упадут FATAL stale_feed" % soonest)
    return out


# ------------------------------------------------------------------ the self-test: synthetic servers of both rules
def _synthetic(rule: str | None, start: dt.date, end: dt.date, holiday_fridays=()) -> list:
    """H1 bar starts in SERVER time for a server that follows `rule` ('EU', 'US' or None = fixed +2): the week runs from Sunday 17:00 New York to Friday 17:00 New York."""
    times = []
    # week by week: Sunday open .. Friday close, in UTC, then shifted by the server offset of that instant
    sunday = start + dt.timedelta(days=(6 - start.weekday()) % 7)
    while sunday <= end:
        us_sum = us_summer(sunday)
        open_utc = dt.datetime.combine(sunday, dt.time(21 if us_sum else 22))
        friday = sunday + dt.timedelta(days=5)
        close_hour = utc_close_hour(friday)
        close_utc = dt.datetime.combine(friday, dt.time(close_hour))
        if friday.isoformat() in holiday_fridays:
            close_utc -= dt.timedelta(hours=3)          # an early close before a holiday
        t = open_utc
        while t < close_utc:
            if rule is None:
                off = 2
            else:
                s = switches(rule, t.year)
                summer = s["up"] <= t.date() < s["down"]
                off = 3 if summer else 2
            times.append(int((t + dt.timedelta(hours=off)).replace(tzinfo=dt.timezone.utc).timestamp()))
            t += dt.timedelta(hours=1)
        sunday += dt.timedelta(days=7)
    return times


def self_test() -> int:
    bad: list = []

    def check(name, ok, detail=""):
        if not ok:
            bad.append("%s %s" % (name, detail))

    D = dt.date
    # --- the calendars
    check("EU dates 2026", switches("EU", 2026) == {"up": D(2026, 3, 29), "down": D(2026, 10, 25)}, repr(switches("EU", 2026)))
    check("US dates 2026", switches("US", 2026) == {"up": D(2026, 3, 8), "down": D(2026, 11, 1)}, repr(switches("US", 2026)))
    check("EU dates 2027 and 2025", switches("EU", 2027) == {"up": D(2027, 3, 28), "down": D(2027, 10, 31)} and switches("EU", 2025) == {"up": D(2025, 3, 30), "down": D(2025, 10, 26)})
    check("US dates 2027 and 2025", switches("US", 2027) == {"up": D(2027, 3, 14), "down": D(2027, 11, 7)} and switches("US", 2025) == {"up": D(2025, 3, 9), "down": D(2025, 11, 2)})
    check("the last Sunday of a month that ends on a Sunday", nth_sunday(2026, 5, -1) == D(2026, 5, 31) and nth_sunday(2026, 12, -1) == D(2026, 12, 27))
    check("the market's close moves with US summer time only", utc_close_hour(D(2026, 3, 6)) == 22 and utc_close_hour(D(2026, 3, 13)) == 21 and utc_close_hour(D(2026, 10, 30)) == 21 and utc_close_hour(D(2026, 11, 6)) == 22)
    check("the next change is in the future or today", next_change("EU", D(2026, 10, 6), 3) == {"date": "2026-10-25", "direction": "down", "to_offset_h": 2, "days": 19}
          and next_change("US", D(2026, 10, 6), 3)["date"] == "2026-11-01" and next_change("EU", D(2026, 10, 25), 3)["days"] == 0
          and next_change("US", D(2026, 11, 2), 2) == {"date": "2027-03-14", "direction": "up", "to_offset_h": 3, "days": 132} and next_change("EU", D(2026, 11, 2), 2)["date"] == "2027-03-28"
          and next_change("XX", D(2026, 10, 6), 3) is None)
    # --- servers of both rules over two years, with early closes before two holidays
    hol = ("2025-12-26", "2026-01-02")
    for rule, want in (("EU", "EU"), ("US", "US"), (None, "unknown")):
        a = analyse(_synthetic(rule, D(2025, 1, 5), D(2026, 12, 31), hol), D(2026, 10, 6))
        check("%s server: the rule is read" % (rule or "fixed"), a["rule"] == want, repr((a["rule"], a["why"])))
        check("%s server: the early closes are dropped, not misread" % (rule or "fixed"), a["irregular_weeks"] >= 2, repr(a["irregular_weeks"]))
        check("%s server: the offset at the end of the span (winter time)" % (rule or "fixed"), a["offset_now_h"] == 2, repr(a["offset_now_h"]))
        if rule:
            check("%s server: four changes in two years" % rule, len(a["changes"]) == 4, repr(a["changes"]))
    a = analyse(_synthetic("EU", D(2025, 1, 5), D(2026, 10, 2)), D(2026, 10, 6))
    check("a server on the EU rule in summer: the next change is the EU one, back an hour", a["rule"] == "EU" and a["offset_now_h"] == 3
          and a["next_change"] == {"date": "2026-10-25", "direction": "down", "to_offset_h": 2, "days": 19}, repr((a["rule"], a["offset_now_h"], a["next_change"])))
    a = analyse(_synthetic("US", D(2025, 1, 5), D(2026, 10, 2)), D(2026, 10, 6))
    check("a server on the US rule in summer: the next change is the US one", a["rule"] == "US" and a["next_change"]["date"] == "2026-11-01" and a["next_change"]["days"] == 26, repr(a["next_change"]))
    a = analyse(_synthetic("US", D(2026, 4, 5), D(2026, 10, 2)), D(2026, 10, 6))
    check("half a year with no change cannot name the rule", a["rule"] == "unknown" and "no change" in a["why"] and a["next_change"] is None, repr(a))
    a = analyse(_synthetic("US", D(2026, 9, 20), D(2026, 10, 2)), D(2026, 10, 6))
    check("too few weeks are refused", a["rule"] == "unknown" and "regular weeks" in a["why"], repr(a["why"]))
    # the autumn changes of a year only: both rules give a different weekly picture (the EU Sunday and the US Sunday are one week apart)
    a = analyse(_synthetic("EU", D(2025, 8, 3), D(2025, 12, 14)), D(2026, 1, 1))
    check("one autumn is enough to tell the EU from the US", a["rule"] == "EU", repr((a["rule"], a["changes"])))
    a = analyse(_synthetic("US", D(2025, 8, 3), D(2025, 12, 14)), D(2026, 1, 1))
    check("... and the US from the EU", a["rule"] == "US", repr((a["rule"], a["changes"])))
    check("a change by two hours fits no rule", infer_rule([{"between": ["2026-03-27", "2026-04-03"], "from": 2, "to": 4}]) == "unknown")
    check("a change on a date of neither rule fits no rule", infer_rule([{"between": ["2026-05-01", "2026-05-08"], "from": 2, "to": 3}]) == "unknown")
    check("one change that fits the EU and another that fits nothing name no rule", infer_rule([{"between": ["2026-03-27", "2026-04-03"], "from": 2, "to": 3},
                                                                                              {"between": ["2026-05-01", "2026-05-08"], "from": 3, "to": 2}]) == "unknown")
    check("an interval that holds BOTH rules' dates names neither (a four-week hole in the data)", infer_rule([{"between": ["2026-03-06", "2026-04-03"], "from": 2, "to": 3}]) == "unknown")
    thu = int(dt.datetime(2026, 3, 5, 22, tzinfo=dt.timezone.utc).timestamp())
    mon = int(dt.datetime(2026, 3, 9, 0, tzinfo=dt.timezone.utc).timestamp())
    check("a week that ends on a Thursday is irregular, not read", week_offsets([thu, mon]) == ([], 1), repr(week_offsets([thu, mon])))
    fri_odd = int(dt.datetime(2026, 3, 6, 22, 30, tzinfo=dt.timezone.utc).timestamp())
    check("a last bar that is not on the hour is irregular", week_offsets([fri_odd, mon]) == ([], 1), repr(week_offsets([fri_odd, mon])))
    # --- the briefing
    tmp = tempfile.mkdtemp(prefix="dstprobe_st_")
    rep, drv = os.path.join(tmp, "r.json"), os.path.join(tmp, "driver.py")
    with open(rep, "w", encoding="utf-8") as f:
        json.dump({"gateways": [{"label": "BrokerR", "analysis": {"rule": "EU", "offset_now_h": 3}}, {"label": "Alfa-Forex", "analysis": {"rule": "US", "offset_now_h": 3}},
                                {"label": "X", "analysis": {"rule": "unknown", "why": "no change", "offset_now_h": 3}}]}, f)
    with open(drv, "w", encoding="utf-8") as f:
        f.write("class LiveDriver:\n    pass\n")
    L = briefing_lines(D(2026, 10, 6), rep, drv)
    text = "\n".join(L)
    check("the briefing names both brokers with their dates", "BrokerR: правило EU, ближайшая смена 2026-10-25 (через 19 дн.)" in text and "Alfa-Forex: правило US, ближайшая смена 2026-11-01 (через 26 дн.)" in text, text)
    check("the briefing says the patch is absent and shouts inside the window", "НЕТ" in text and "!!!" in text and "19 дн." in text.split("!!!")[-1], text)
    check("an unknown rule is said plainly", "X: правило смены времени не установлено" in text, text)
    L = briefing_lines(D(2026, 7, 1), rep, drv)
    check("far from the change the briefing does not shout", not any("!!!" in x for x in L), "\n".join(L))
    with open(drv, "w", encoding="utf-8") as f:
        f.write("    def _follow_offset_shift(self):\n        pass\n")
    L = briefing_lines(D(2026, 10, 6), rep, drv)
    check("with the patch in, no shout and the state is named", not any("!!!" in x for x in L) and any("В ЖИВОМ СЛОЕ" in x for x in L), "\n".join(L))
    check("a missing report is said, not crashed", "расписания смены времени нет" in briefing_lines(D(2026, 10, 6), os.path.join(tmp, "none.json"), drv)[0])
    rendered = render([{"label": "R", "path": "p", "symbol": "S", "measured_on": "2026-10-06", "analysis": analyse(_synthetic("EU", D(2025, 8, 3), D(2025, 12, 14)), D(2026, 10, 6))}])
    check("the report carries the provenance stamp in its first lines (T-279)", "ПРОИСХОЖДЕНИЕ:" in "\n".join(rendered.splitlines()[:8]), rendered[:300])
    check("the render names rule, change and next date", "ПРАВИЛО: EU" in rendered)
    print("self-test broker_dst_probe: " + ("OK" if not bad else "FAILED"))
    for x in bad:
        print("  - " + x)
    return 0 if not bad else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--manifest", default=DEFAULT_MANIFEST)
    ap.add_argument("--show", action="store_true", help="print the stored schedule (days to the next change per broker)")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--child", nargs=6, metavar=("PATH", "SYMBOL", "PORTABLE", "FROM", "TO", "OUT"), help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.child:
        p, sym, por, a, b, out = args.child
        return _child(p, sym, por == "1", a, b, out)
    if args.show:
        print("\n".join(briefing_lines()))
        return 0
    today = dt.date.today()
    entries = []
    for label, path, symbol, portable in gateways(args.manifest):
        got = read_times(path, symbol, portable)
        e = {"label": label, "path": path, "symbol": symbol, "measured_on": today.isoformat()}
        if got.get("error"):
            e["error"] = got["error"]
        else:
            e["analysis"] = analyse(got["times"], today)
        entries.append(e)
        print("%s: %s" % (label, e.get("error") or "%s, %s" % (e["analysis"]["rule"], e["analysis"]["why"])))
    os.makedirs(os.path.dirname(REPORT_JSON), exist_ok=True)
    with open(REPORT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"measured_on": today.isoformat(), "gateways": entries}, f, ensure_ascii=False, indent=1)
    with open(REPORT_TXT, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(entries))
    print("written: %s, %s" % (REPORT_JSON, REPORT_TXT))
    print("\n".join(briefing_lines(today)))
    return 0 if all(not e.get("error") for e in entries) else 1


if __name__ == "__main__":
    sys.exit(main())
