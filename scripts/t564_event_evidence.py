#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-564: the EVIDENCE at a real change of a broker's server clock - one command instead of a grep per bot (NIGHT_QUEUE row Q32).

The changes: BrokerR (EU rule) Sunday 25.10.2026, Alfa-Forex (US rule) Sunday 01.11.2026, +3 h -> +2 h at the first open after the change. With the T-564 patch in the driver
(docs/patches/T564) a bot that ran through the weekend writes `server time offset changed +3.00 h -> +2.00 h` (a bot restarted over the weekend measures the new clock itself:
`server time offset +2.00 h (measured ...)`); a refusal says `server time offset change NOT followed: <reason>`; without the patch the bot dies `FATAL on stale_feed` and the T-563
self-healing raises it (`heal <BOT>:` lines in logs/live_watchdog.log). Per broker this prints which of the four happened for every bot since the given moment, and a verdict.

    python -X utf8 scripts/t564_event_evidence.py --since "2026-10-25 20:00"            # both brokers, every enabled bot of the manifest
    python -X utf8 scripts/t564_event_evidence.py --since "2026-10-25 20:00" --broker robo --write
    python -X utf8 scripts/t564_event_evidence.py --self-test

Read-only: it reads each bot's alerts.log and the watchdog log, nothing else."""
# table:ok - an evidence instrument: it counts log lines, not run results
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from provenance import stamp  # noqa: E402  - the origin of the numbers goes into the head of every report (T-279)

DEFAULT_MANIFEST = r"<MT5_LIVE_HOME>\autostart.json"
WATCHDOG_LOG = os.path.join(ROOT, "logs", "live_watchdog.log")
_RE_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \[(\w+)\] (.*)$")
_RE_WD = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s+heal (\S+?): (.*)$")
KINDS = ("changed", "measured", "declined", "fatal_stale", "restart")


def classify(msg: str) -> str | None:
    """The kind of one alerts.log message (without the stamp), or None."""
    if "server time offset changed" in msg:
        return "changed"
    if "server time offset change NOT followed" in msg:
        return "declined"
    if re.search(r"server time offset [+-]?\d+(\.\d+)? h \(measured", msg):
        return "measured"
    if "FATAL on stale_feed" in msg:
        return "fatal_stale"
    if "live driver up" in msg:
        return "restart"
    return None


def scan_log(lines: list, since: str) -> dict:
    """{kind: [(stamp, message)]} of one bot's log from `since` ('YYYY-MM-DD HH:MM:SS') on."""
    out: dict = {k: [] for k in KINDS}
    for ln in lines:
        m = _RE_LINE.match(ln)
        if not m or m.group(1) < since:
            continue
        kind = classify(m.group(3))
        if kind:
            out[kind].append((m.group(1), m.group(3)))
    return out


def heal_lines(lines: list, since: str) -> dict:
    """{bot name: number of 'heal <BOT>:' lines of the watchdog log from `since` on}."""
    out: dict = {}
    for ln in lines:
        m = _RE_WD.match(ln)
        if m and m.group(1) >= since:
            out[m.group(2)] = out.get(m.group(2), 0) + 1
    return out


def verdict(bots: list) -> str:
    """bots: [{'name', 'found': scan_log result}] of ONE broker."""
    if not bots:
        return "нет ботов этого брокера в манифесте"
    died = [b["name"] for b in bots if b["found"]["fatal_stale"]]
    declined = [b["name"] for b in bots if b["found"]["declined"]]
    silent = [b["name"] for b in bots if not (b["found"]["changed"] or b["found"]["measured"] or b["found"]["fatal_stale"] or b["found"]["declined"])]
    followed = [b["name"] for b in bots if b["found"]["changed"] or b["found"]["measured"]]
    if not died and not declined and not silent and len(followed) == len(bots):
        return "ЗАПЛАТКА СРАБОТАЛА: все %d бота(ов) следом за часами (changed или measured), ни одного FATAL stale_feed" % len(bots)
    parts = []
    if died:
        parts.append("УПАЛИ stale_feed (%d): %s" % (len(died), ", ".join(died)))
    if declined:
        parts.append("ОТКАЗ следовать (%d, причина в журнале): %s" % (len(declined), ", ".join(declined)))
    if silent:
        parts.append("НЕТ СТРОК о смещении (%d; рынок ещё не открывался для них или заплатки нет): %s" % (len(silent), ", ".join(silent)))
    return "; ".join(parts)


def read_bots(manifest_path: str) -> list:
    with open(manifest_path, encoding="utf-8-sig") as f:
        manifest = json.load(f)
    bots = []
    for b in manifest.get("bots", []):
        if b.get("enabled", True) is False:
            continue
        try:
            with open(b["config"], encoding="utf-8-sig") as f:
                cfg = json.load(f)
        except (OSError, ValueError, KeyError):
            continue
        sd = cfg.get("state_dir") or ""
        if not os.path.isabs(sd):
            sd = os.path.join(os.path.dirname(b["config"]), sd)
        broker = "robo" if "mt5live" in (cfg.get("terminal_path") or "").lower() else "alfa"
        bots.append({"name": b.get("name", "?"), "broker": broker, "alerts": os.path.join(sd, "alerts.log")})
    return bots


def read_lines(path: str, tail_bytes: int = 4 * 1024 * 1024) -> list:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - tail_bytes))
            return f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []


def render(brokers: dict, heals: dict, since: str) -> str:
    L = ["T-564: СВИДЕТЕЛЬСТВО ПРИ СМЕНЕ ЧАСОВ СЕРВЕРА БРОКЕРА (прибор scripts/t564_event_evidence.py, чтение alerts.log ботов и журнала сторожа)",
         stamp(profile="живые боты и журнал сторожа (движок и карточки не участвуют)", units={"ботов": sum(len(v) for v in brokers.values())}, window="с %s" % since), ""]
    for broker, bots in sorted(brokers.items()):
        L.append("%s: %s" % ("BrokerR" if broker == "robo" else "Alfa-Forex", verdict(bots)))
        for b in bots:
            f = b["found"]
            L.append("  %-22s changed %d, measured %d, отказ %d, FATAL stale_feed %d, перезапусков драйвера %d; строк самолечения в журнале сторожа %d" % (
                b["name"], len(f["changed"]), len(f["measured"]), len(f["declined"]), len(f["fatal_stale"]), len(f["restart"]), heals.get(b["name"], 0)))
            for kind in ("changed", "declined", "fatal_stale"):
                for ts, msg in f[kind][:2]:
                    L.append("      %s %s" % (ts, msg[:150]))
        L.append("")
    return "\n".join(L) + "\n"


def self_test() -> int:
    bad = []

    def check(name, ok, detail=""):
        if not ok:
            bad.append("%s %s" % (name, detail))

    check("classify: the follow-up line", classify("server time offset changed +3.00 h -> +2.00 h: a batch of EURCAD looked an hour off") == "changed")
    check("classify: a refusal is not a follow-up (the words 'offset change' overlap)", classify("server time offset change NOT followed: no closed market precedes it") == "declined")
    check("classify: a fresh measurement of a restarted bot", classify("server time offset +2.00 h (measured from EURCAD tick)") == "measured" and classify("server time offset -1.50 h (measured from X tick)") == "measured")
    check("classify: the FATAL of the feed and a driver start", classify("FATAL: FATAL on stale_feed: retcode 0 newest fetched tick") == "fatal_stale" and classify("live driver up: X magic 1 account 2") == "restart")
    check("classify: noise is None", classify("heartbeat: ticks=5") is None and classify("server time offset refused: tick is 5 h off") is None)
    log = ["2026-10-25 20:59:00 [INFO] heartbeat: ticks=1", "2026-10-25 21:00:03 [WARN] server time offset changed +3.00 h -> +2.00 h: a batch looked an hour off",
           "2026-10-24 09:00:00 [WARN] server time offset changed +2.00 h -> +3.00 h: old", "2026-10-25 21:00:09 [FATAL] FATAL: FATAL on stale_feed: x"]
    f = scan_log(log, "2026-10-25 20:00:00")
    check("scan_log: only the lines from `since` on, by kind", len(f["changed"]) == 1 and len(f["fatal_stale"]) == 1 and not f["declined"], repr(f))
    check("heal_lines: counted per bot from `since` on", heal_lines(["2026-10-25 21:10:00  heal FAM_A: ПОДЪЁМ после FATAL, попытка 1 из 3", "2026-10-25 21:11:00  heal FAM_A: поднят заново",
                                                                  "2026-10-24 21:10:00  heal FAM_B: old", "garbage"], "2026-10-25 20:00:00") == {"FAM_A": 2})

    def bot(name, **kw):
        found = {k: [] for k in KINDS}
        for k, n in kw.items():
            found[k] = [("2026-10-25 21:00:00", "x")] * n
        return {"name": name, "found": found}

    check("verdict: all followed, none died", verdict([bot("A", changed=1), bot("B", measured=1)]).startswith("ЗАПЛАТКА СРАБОТАЛА: все 2"))
    check("verdict: one died - named", "УПАЛИ stale_feed (1): B" in verdict([bot("A", changed=1), bot("B", fatal_stale=1)]) and not verdict([bot("A", changed=1), bot("B", fatal_stale=1)]).startswith("ЗАПЛАТКА"))
    revived = verdict([bot("A", changed=1), bot("B", fatal_stale=1, measured=1)])
    check("verdict: a bot that DIED at the open and was raised by the healer (it then measured the new clock) is no success of the patch", not revived.startswith("ЗАПЛАТКА") and "УПАЛИ stale_feed (1): B" in revived, revived)
    check("verdict: a refusal is named with its kind", "ОТКАЗ следовать (1, причина в журнале): A" in verdict([bot("A", declined=1), bot("B", changed=1)]))
    check("verdict: no lines at all is NOT a success (the market may not have opened, or the patch is absent)", "НЕТ СТРОК" in verdict([bot("A"), bot("B", changed=1)]) and not verdict([bot("A")]).startswith("ЗАПЛАТКА"))
    check("verdict: an empty broker is said", "нет ботов" in verdict([]))
    text = render({"robo": [dict(bot("FAM_A", changed=1), name="FAM_A")]}, {"FAM_A": 2}, "2026-10-25 20:00:00")
    check("the report carries the provenance stamp in its first lines (T-279) and the per-bot line", "ПРОИСХОЖДЕНИЕ:" in "\n".join(text.splitlines()[:4]) and "строк самолечения в журнале сторожа 2" in text, text[:400])
    import tempfile
    d = tempfile.mkdtemp()
    cfg = os.path.join(d, "cfg_a.json")
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump({"state_dir": os.path.join(d, "st"), "terminal_path": r"<MT5_LIVE_HOME>\terminal64.exe"}, f)
    man = os.path.join(d, "m.json")
    with open(man, "w", encoding="utf-8") as f:
        json.dump({"bots": [{"name": "FAM_A", "config": cfg}, {"name": "OFF", "config": cfg, "enabled": False}]}, f)
    bots = read_bots(man)
    check("read_bots: the enabled bots with their broker and log path", len(bots) == 1 and bots[0]["broker"] == "robo" and bots[0]["alerts"].endswith(os.path.join("st", "alerts.log")), repr(bots))
    check("read_lines: a missing log is an empty list, never a crash", read_lines(os.path.join(d, "none.log")) == [])
    print("self-test t564_event_evidence: " + ("OK" if not bad else "FAILED"))
    for x in bad:
        print("  - " + x)
    return 0 if not bad else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--manifest", default=DEFAULT_MANIFEST)
    ap.add_argument("--since", help="'YYYY-MM-DD HH:MM[:SS]' (local time of the logs): the first open after the change, or earlier")
    ap.add_argument("--broker", choices=("robo", "alfa"))
    ap.add_argument("--write", action="store_true", help="also write docs/reports/T564_event_<date>.txt")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.since:
        ap.error("--since is required")
    since = a.since if len(a.since) > 16 else a.since + ":00"
    brokers: dict = {}
    for b in read_bots(a.manifest):
        if a.broker and b["broker"] != a.broker:
            continue
        brokers.setdefault(b["broker"], []).append({"name": b["name"], "found": scan_log(read_lines(b["alerts"]), since)})
    heals = heal_lines(read_lines(WATCHDOG_LOG, 16 * 1024 * 1024), since)
    text = render(brokers, heals, since)
    print(text)
    if a.write:
        path = os.path.join(ROOT, "docs", "reports", "T564_event_%s.txt" % time.strftime("%Y%m%d_%H%M"))
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        print("записано:", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
