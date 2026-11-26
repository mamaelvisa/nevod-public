"""T-619 (26.10.2026): how often does a live MT5 terminal lose its broker connection?

WHY. On 26.10 the operator saw the Alfa equity "not moving". The bots were alive; the terminals of BOTH brokers
re-connected every 30-60 s from 07:52 (Alfa 40 drops by 08:13, Robo 25; 2-9 a DAY on the days before). Nothing
counted that: terminal_link.json says "connected" at the moment of the probe, and a probe every 30 minutes sees
a flapping link as fine. The count lives only in the terminal's own log (<terminal dir>\\logs\\YYYYMMDD.log,
UTF-16 - grep gives a silent false negative), line shape
    KP<TAB>1<TAB>02:21:32.675<TAB>Network<TAB>'2000125748': connection to AlfaForexRU-Real lost
Times in the log are the local clock of the PC.

WHAT. `drops_in_window` counts those lines in the trailing window (yesterday's file too when the window crosses
midnight); `hourly` gives the per-hour table of one day; `problems` is the caller of health_sweep (check
"обрывы связи терминалов"): a terminal with DROPS_WARN_PER_H or more drops in the last 60 minutes is a problem.
The limit is 10 an hour: a quiet day has 2-9 in the whole DAY (22-25.10), the storm of 26.10 had 12-14 an hour
on Alfa and 7-8 on Robo.

LIMITS. The match is the ENGLISH log text "connection to <server> lost"; a terminal switched to another
language would count zero (the count of Network lines is printed beside, so a log with Network lines and
no match is visible). The cause of a storm (VPN, provider, broker) is NOT decided here - only that it happens.

    python -X utf8 scripts/terminal_drops.py              # per terminal: drops in the last hour and per hour of today
    python -X utf8 scripts/terminal_drops.py --self-test
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import ntpath
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINK_JSON = os.path.join(ROOT, "logs", "terminal_link.json")
DROPS_WARN_PER_H = 10
WINDOW_MIN = 60

_LOST = re.compile(r"(\d\d):(\d\d):(\d\d)\.\d+\s+Network\s+.*connection to \S+ lost\s*$")
_NETWORK = re.compile(r"\d\d:\d\d:\d\d\.\d+\s+Network\s")


def read_log(path: str) -> list[str]:
    """Lines of an MT5 terminal log: UTF-16 with a BOM (the terminal's own), UTF-8 as a fallback; [] when absent."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return []
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace").splitlines()
    return raw.decode("utf-8", errors="replace").splitlines()


def log_path(terminal_exe: str, day: dt.date) -> str:
    """<dir of terminal64.exe>\\logs\\YYYYMMDD.log - the layout of a portable terminal (both live ones are)."""
    return ntpath.join(ntpath.dirname(terminal_exe), "logs", day.strftime("%Y%m%d") + ".log")


def drop_times(lines: list[str], day: dt.date) -> list[dt.datetime]:
    out = []
    for ln in lines:
        m = _LOST.search(ln)
        if m:
            out.append(dt.datetime.combine(day, dt.time(int(m.group(1)), int(m.group(2)), int(m.group(3)))))
    return out


def network_lines(lines: list[str]) -> int:
    return sum(1 for ln in lines if _NETWORK.search(ln))


def drops_in_window(terminal_exe: str, now: dt.datetime, minutes: int = WINDOW_MIN, reader=read_log) -> tuple[int, int]:
    """(drops, network lines seen) in the trailing `minutes`; today's file and, across midnight, yesterday's."""
    start = now - dt.timedelta(minutes=minutes)
    n_drops = n_net = 0
    day = start.date()
    while day <= now.date():
        lines = reader(log_path(terminal_exe, day))
        n_net += network_lines(lines)
        n_drops += sum(1 for t in drop_times(lines, day) if start < t <= now)
        day += dt.timedelta(days=1)
    return n_drops, n_net


def hourly(terminal_exe: str, day: dt.date, reader=read_log) -> dict[int, int]:
    return dict(sorted(collections.Counter(t.hour for t in drop_times(reader(log_path(terminal_exe, day)), day)).items()))


def terminals(link_json: str = LINK_JSON) -> list[str]:
    try:
        with open(link_json, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    return [k for k, v in data.items() if isinstance(v, dict)] if isinstance(data, dict) else []


def problems(now: dt.datetime | None = None, link_json: str = LINK_JSON, reader=read_log,
             limit: int = DROPS_WARN_PER_H) -> list[tuple[str, str, str]]:
    """[(key, text, voice)] - one per terminal with `limit` or more drops in the last hour. The key carries the
    terminal's folder name, so two terminals keep separate cooldowns (the rule of check_terminal_link)."""
    now = now or dt.datetime.now()
    out = []
    for exe in terminals(link_json):
        n, _net = drops_in_window(exe, now, WINDOW_MIN, reader)
        if n < limit:
            continue
        name = ntpath.basename(ntpath.dirname(exe)) or exe
        out.append(("terminal_drops:" + name,
                    "ОБРЫВЫ СВЯЗИ ТЕРМИНАЛА %s: %d за последний час (порог %d; в обычные сутки 2-9 за ВСЕ сутки). Эквити "
                    "и котировки идут кусками, боты живы. Причина здесь не решается: если обрывается и Робо, и BrokerA "
                    "одновременно, смотреть общий канал (VPN, провайдер); если один - его сервер брокера. Журнал: %s"
                    % (name, n, limit, log_path(exe, now.date())),
                    "Терминал %s обрывает связь %d раз за час." % (name, n)))
    return out


def report(now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now()
    lines = ["TERMINAL DROPS at %s (limit %d an hour)" % (now.strftime("%d.%m %H:%M"), DROPS_WARN_PER_H)]
    for exe in terminals():
        n, net = drops_in_window(exe, now)
        table = hourly(exe, now.date())
        lines.append("%-45s last hour %3d | network lines seen %5d | today per hour %s"
                     % (ntpath.basename(ntpath.dirname(exe)), n, net, " ".join("%02d:%d" % (h, c) for h, c in table.items()) or "none"))
    return "\n".join(lines)


def self_test() -> int:
    bad = []

    def check(name, cond):
        if not cond:
            bad.append(name)

    day = dt.date(2026, 10, 26)
    def L(t, text):
        return "KP\t1\t%s\tNetwork\t%s" % (t, text)
    lost = "'1': connection to Srv-Real lost"
    ok = "'1': authorized on Srv-Real through Access Server 3 (ping: 99.94 ms, build 5830)"
    lines = [L("07:52:59.389", lost), L("07:53:00.100", ok), L("07:53:20.281", lost), L("08:11:57.346", lost),
             "XX\t0\t08:11:58.000\tTerminal\tsomething else lost", L("08:12:00.000", "'1': connection to Srv-Real lost.")]
    ts = drop_times(lines, day)
    check("drop_times counts exactly the 'connection to X lost' Network lines", len(ts) == 3)
    check("drop_times reads the clock", ts[0] == dt.datetime(2026, 10, 26, 7, 52, 59))
    check("a line with a trailing dot or a foreign source is not a drop", len(drop_times(lines[4:], day)) == 0)
    check("network_lines counts the Network lines only", network_lines(lines) == 5)

    store = {}
    exe = r"C:\Term\terminal64.exe"
    store[log_path(exe, day)] = lines
    rd = lambda p: store.get(p, [])
    check("log_path: portable layout", log_path(exe, day) == r"C:\Term\logs\20261026.log")
    now = dt.datetime(2026, 10, 26, 8, 13, 0)
    check("window: 3 drops in the last 60 min", drops_in_window(exe, now, 60, rd) == (3, 5))
    check("window: a shorter window keeps only the late drop (08:11:57)", drops_in_window(exe, now, 5, rd)[0] == 1)
    check("window: a window after the last drop is empty", drops_in_window(exe, now, 1, rd)[0] == 0)
    check("window: the start is exclusive (a drop exactly at the start is out)",
          drops_in_window(exe, dt.datetime(2026, 10, 26, 8, 13, 20), 20, rd)[0] == 1)
    check("window: the end is inclusive (a drop exactly at now is in)",
          drops_in_window(exe, dt.datetime(2026, 10, 26, 8, 11, 57), 60, rd)[0] == 3)
    store[log_path(exe, dt.date(2026, 10, 25))] = [L("23:50:00.000", lost), L("23:59:59.999", lost)]
    store[log_path(exe, day)] = [L("00:05:00.000", lost)]
    check("window across midnight reads yesterday's file too (drops and Network lines of both days)", drops_in_window(exe, dt.datetime(2026, 10, 26, 0, 20, 0), 60, rd) == (3, 3))
    check("hourly: per hour of one day", hourly(exe, day, rd) == {0: 1})
    store[log_path(exe, day)] = [L("08:00:00.000", lost), L("07:00:00.000", lost), L("08:30:00.000", lost)]
    check("hourly: sorted by hour and counted per hour", list(hourly(exe, day, rd).items()) == [(7, 1), (8, 2)])
    check("a missing file is zero, not an error", drops_in_window(r"C:\Nowhere\t.exe", now, 60, rd) == (0, 0))

    with tempfile.TemporaryDirectory() as td:
        link = os.path.join(td, "terminal_link.json")
        with open(link, "w", encoding="utf-8") as fh:
            json.dump({exe: {"connected": True}, r"C:\Quiet\terminal64.exe": {"connected": True}, "note": 1}, fh)
        check("terminals: the dict entries only", terminals(link) == [exe, r"C:\Quiet\terminal64.exe"])
        store.clear()
        store[log_path(exe, day)] = [L("08:%02d:00.000" % m, lost) for m in range(0, 12)] + [L("08:%02d:30.000" % m, ok) for m in range(0, 12)]
        pr = problems(now, link, rd)
        check("problems: 12 drops in the hour is one problem", len(pr) == 1 and pr[0][0] == "terminal_drops:Term")
        check("problems: the text says count and limit", "12 за последний час" in pr[0][1] and "порог 10" in pr[0][1])
        store[log_path(exe, day)] = [L("07:%02d:00.000" % m, lost) for m in range(35, 45)]
        check("problems: the default window is 60 minutes (ten drops 30-40 min ago still count)", len(problems(now, link, rd)) == 1)
        store[log_path(exe, day)] = [L("08:%02d:00.000" % m, lost) for m in range(0, 10)]
        check("problems: exactly at the default limit (10) counts", len(problems(now, link, rd)) == 1)
        store[log_path(exe, day)] = [L("08:%02d:00.000" % m, lost) for m in range(0, 9)]
        check("problems: one below the default limit is quiet", problems(now, link, rd) == [])
    check("problems: no link file is no problem and no crash", problems(now, os.path.join(tempfile.gettempdir(), "no_such_link_file.json"), rd) == [])

    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "x.log")
        with open(p, "wb") as fh:
            fh.write(b"\xff\xfe" + (L("01:02:03.000", lost) + "\r\n").encode("utf-16-le"))
        check("read_log: UTF-16 with a BOM", drop_times(read_log(p), day) == [dt.datetime(2026, 10, 26, 1, 2, 3)])
        with open(p, "wb") as fh:
            fh.write((L("01:02:03.000", lost) + "\n").encode("utf-8"))
        check("read_log: UTF-8 fallback", len(drop_times(read_log(p), day)) == 1)
    check("read_log: absent file", read_log(os.path.join(tempfile.gettempdir(), "no_such_terminal_log.log")) == [])
    print("terminal_drops self-test: %s" % ("OK" if not bad else "FAILED: " + "; ".join(bad)))
    return 0 if not bad else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="count the broker-connection drops of the live MT5 terminals")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    print(report())
    return 0


if __name__ == "__main__":
    sys.exit(main())
