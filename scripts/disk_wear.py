# -*- coding: utf-8 -*-
"""T-557: how much the disks have been WRITTEN (the disk's own SMART counters through WMI) and how fast - the number behind the snapshot growth.

The live bots rewrite their snapshots every 30 s (scripts/snapshot_growth.py); the system SSD that takes it has a rated endurance in terabytes
written.  Windows' own `Wear` field reads 0 on this machine and cannot be trusted; the raw SMART attributes can: 241 = total LBAs written
(512-byte sectors on this drive class), 231 = the drive's own life counter.

    python -X utf8 scripts/disk_wear.py            # the table
    python -X utf8 scripts/disk_wear.py --brief    # the briefing lines; appends logs/disk_wear.jsonl (at most once per 6 hours) for the rate
    python -X utf8 scripts/disk_wear.py --self-test

Read-only: one PowerShell/WMI query (about two seconds), nothing is written to the disks' firmware.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "logs", "disk_wear.jsonl")
LOG_EVERY_H = 6.0
RATE_DAYS = 7.0
DAYS_WARN = 60.0                       # the sweep (health_sweep.check_disk_wear) speaks when the passport is nearer than this at the working rate
DAY_GAP_H = 12.0                       # the rate of the last day needs two records at least this far apart
#: model substring -> rated terabytes written (the vendor datasheet; Apacer AS350, Endurance row: 128 GB 75, 256 GB 180, 512 GB 320, 1 TB 600)
PASSPORT_TBW = {"AS350_256GB": 180.0, "AS350_128GB": 75.0, "AS350_512GB": 320.0}
SECTOR = 512

PS = (r"$d = Get-WmiObject -Namespace root\wmi -Class MSStorageDriver_FailurePredictData; "
      r"$n = Get-WmiObject -Namespace root\wmi -Class MSStorageDriver_FailurePredictStatus; "
      r"$o = @(); for ($k = 0; $k -lt @($d).Count; $k++) { $o += [pscustomobject]@{name = @($d)[$k].InstanceName; fail = @($n)[$k].PredictFailure; v = @(@($d)[$k].VendorSpecific)} }; "
      r"$o | ConvertTo-Json -Compress -Depth 4")


def parse_attributes(blob: list) -> dict:
    """The 512-byte SMART VendorSpecific block -> {attribute id: {cur, worst, raw}}: 12 bytes per attribute from byte 2 (id, flags x2, current,
    worst, raw x6, reserved); id 0 is an empty slot."""
    out = {}
    for i in range(2, 362, 12):
        if i + 11 > len(blob):
            break
        aid = blob[i]
        if aid == 0:
            continue
        out[aid] = {"cur": blob[i + 3], "worst": blob[i + 4], "raw": int.from_bytes(bytes(blob[i + 5:i + 11]), "little")}
    return out


def written_tb(attrs: dict) -> float | None:
    """Terabytes (10^12 bytes) written, from attribute 241 in 512-byte sectors; None when the drive has no such attribute."""
    a = attrs.get(241)
    return None if a is None else a["raw"] * SECTOR / 1e12


def passport_of(name: str) -> float | None:
    for k, v in PASSPORT_TBW.items():
        if k in name:
            return v
    return None


def read_wmi(timeout: int = 40) -> list:
    """[{name, fail, attrs}] for every disk that answers; [] when WMI refuses or the query is slow."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS], capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return []
    txt = r.stdout.decode("utf-8", errors="replace").strip()
    if r.returncode != 0 or not txt:
        return []
    try:
        d = json.loads(txt)
    except ValueError:
        return []
    if isinstance(d, dict):
        d = [d]
    return [{"name": x.get("name", ""), "fail": x.get("fail"), "attrs": parse_attributes([int(b) for b in (x.get("v") or [])])} for x in d]


def short_name(inst: str) -> str:
    """'SCSI\\Disk&Ven_Apacer&Prod_AS350_256GB\\4&...' -> 'Apacer AS350_256GB'."""
    ven = prod = ""
    for part in inst.replace("\\", "&").split("&"):
        if part.startswith("Ven_"):
            ven = part[4:]
        elif part.startswith("Prod_"):
            prod = part[5:]
    return ("%s %s" % (ven, prod)).strip() or inst


def read_log(path: str = LOG) -> list:
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for ln in f:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def append_log(rows: list, now: dt.datetime, path: str = LOG, every_h: float = LOG_EVERY_H) -> bool:
    """One line per call at most once per `every_h` hours: {t, disks: {name: terabytes written}}; True when a line was added."""
    hist = read_log(path)
    if hist:
        last = dt.datetime.fromisoformat(hist[-1]["t"])
        if (now - last).total_seconds() < every_h * 3600.0:
            return False
    disks = {r["name"]: r["tb"] for r in rows if r.get("tb") is not None}
    if not disks:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"t": now.isoformat(timespec="seconds"), "disks": disks}, ensure_ascii=False) + "\n")
    return True


def rate_tb_per_day(hist: list, name: str, now: dt.datetime, days: float = RATE_DAYS, min_gap_h: float = LOG_EVERY_H) -> float | None:
    """Terabytes per day of one disk between the oldest record inside the last `days` and the newest; None with fewer than two records
    `min_gap_h` hours apart (the first day of the log)."""
    pts = [(dt.datetime.fromisoformat(h["t"]), h["disks"][name]) for h in hist if name in h.get("disks", {})]
    pts = [p for p in pts if (now - p[0]).total_seconds() <= days * 86400.0]
    if len(pts) < 2:
        return None
    (t0, v0), (t1, v1) = pts[0], pts[-1]
    gap = (t1 - t0).total_seconds()
    if gap < min_gap_h * 3600.0:
        return None
    return (v1 - v0) / (gap / 86400.0)


def wear_state(hist: list, name: str, now: dt.datetime) -> dict | None:
    """Where one disk stands against its vendor passport, from the log alone (T-597, 17.10.2026): the newest terabytes written, the rate of the last day and of the last RATE_DAYS days, the LARGER of the two as the working rate
    (a burst of the last day must not hide behind a quiet week, a quiet day must not hide a heavy week) and the days to the passport at that rate. None when the disk has no passport, no record, no usable rate or no positive rate."""
    recs = [h for h in hist if name in h.get("disks", {})]
    passport = passport_of(name)
    if not recs or passport is None:
        return None
    r1 = rate_tb_per_day(hist, name, now, days=1.0, min_gap_h=DAY_GAP_H)
    r7 = rate_tb_per_day(hist, name, now)
    rates = [r for r in (r1, r7) if r is not None]
    if not rates or max(rates) <= 0:
        return None
    tb, rate = recs[-1]["disks"][name], max(rates)
    return {"name": name, "tb": tb, "passport": passport, "rate": rate, "rate_day": r1, "rate_week": r7, "days_left": (passport - tb) / rate}


def rows_of(wmi: list) -> list:
    out = []
    for w in wmi:
        a = w["attrs"]
        name = short_name(w["name"])
        out.append({"name": name, "tb": written_tb(a), "passport": passport_of(w["name"]), "fail": w["fail"], "hours": a.get(9, {}).get("raw"),
                    "life_raw": a.get(231, {}).get("raw")})
    return out


def render(rows: list, hist: list, now: dt.datetime, brief: bool) -> list:
    L = []
    # the reading in hand is the newest point: until 17.10.2026 the rate was priced from the log alone, which stood at 12.10 for five days (the log is appended only once per LOG_EVERY_H hours by a session start) and the briefing said
    # '0.5 TB/day, 85 days' while the disk was written at 1.2 TB a day
    hist = list(hist) + [{"t": now.isoformat(timespec="seconds"), "disks": {r["name"]: r["tb"] for r in rows if r["tb"] is not None}}]
    for r in rows:
        if r["tb"] is None:
            if not brief:
                L.append("%-28s счётчика записанного (атрибут 241) нет, часов работы %s" % (r["name"], r["hours"]))
            continue
        pct = ("%.0f%% паспорта %.0f ТБ" % (100.0 * r["tb"] / r["passport"], r["passport"])) if r["passport"] else "паспорт модели не внесён"
        rate = rate_tb_per_day(hist, r["name"], now)
        tail = ""
        if rate is not None and rate > 0 and r["passport"]:
            left = (r["passport"] - r["tb"]) / rate
            tail = "; темп за последние сутки-неделю %.1f ТБ/сут -> паспорт %s через %.0f сут (%s)" % (
                rate, "пройден" if left <= 0 else "будет пройден", max(left, 0.0), (now + dt.timedelta(days=max(left, 0.0))).strftime("%d.%m"))
        elif rate is not None:
            tail = "; темп %.1f ТБ/сут" % rate
        else:
            tail = "; темп узнаем со второго замера (логи/disk_wear.jsonl)"
        life = (", счёт самого диска (атрибут 231) %s" % r["life_raw"]) if r["life_raw"] is not None else ""
        L.append("%s: записано %.1f ТБ (%s)%s, %s часов работы%s%s" % (
            r["name"], r["tb"], pct, tail, r["hours"], life, "; ПРИЗНАК ОТКАЗА ВЗВЕДЁН" if r["fail"] else ""))
    return L or ["диски: SMART не прочитался (WMI молчит)"]


# ----------------------------------------------------------------------------------------------------------------

def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    def blob(attrs: dict) -> list:
        b = [0] * 512
        i = 2
        for aid, (cur, worst, raw) in attrs.items():
            b[i] = aid
            b[i + 3], b[i + 4] = cur, worst
            for k, byte in enumerate(int(raw).to_bytes(6, "little")):
                b[i + 5 + k] = byte
            i += 12
        return b

    a = parse_attributes(blob({9: (100, 100, 14196), 231: (100, 100, 89), 241: (100, 100, 204223770109), 194: (67, 67, 141736083489)}))
    check(a[9]["raw"] == 14196 and a[231]["raw"] == 89 and a[241]["raw"] == 204223770109 and a[194]["raw"] == 141736083489, "parse_attributes: raw is six bytes little-endian: %r" % a)
    check(a[241]["cur"] == 100 and a[194]["cur"] == 67 and a[194]["worst"] == 67, "parse_attributes: current and worst")
    check(set(a) == {9, 231, 241, 194}, "parse_attributes: empty slots are skipped")
    check(parse_attributes([]) == {} and parse_attributes([0] * 512) == {}, "parse_attributes: nothing to parse")
    check(abs(written_tb(a) - 104.5626) < 1e-4, "written_tb: 204223770109 sectors of 512 bytes = 104.5626 TB: %r" % written_tb(a))
    check(written_tb({9: {"cur": 1, "worst": 1, "raw": 5}}) is None, "written_tb: no attribute 241, no number")
    check(passport_of("SCSI\\Disk&Ven_Apacer&Prod_AS350_256GB\\4&14db02d&0&030000_0") == 180.0 and passport_of("SCSI\\Disk&Ven_WDC&Prod_WD2500AAKX-083CA\\x") is None, "passport_of: the 256 GB model is 180 TB, an unknown model has none")
    check(short_name("SCSI\\Disk&Ven_Apacer&Prod_AS350_256GB\\4&14db02d&0&030000_0") == "Apacer AS350_256GB", "short_name: %r" % short_name("SCSI\\Disk&Ven_Apacer&Prod_AS350_256GB\\4&14db02d&0&030000_0"))
    now = dt.datetime(2026, 10, 6, 12, 0, 0)
    hist = [{"t": (now - dt.timedelta(days=2)).isoformat(timespec="seconds"), "disks": {"d": 100.0}},
            {"t": (now - dt.timedelta(days=1)).isoformat(timespec="seconds"), "disks": {"d": 105.0}},
            {"t": now.isoformat(timespec="seconds"), "disks": {"d": 111.0}}]
    check(abs(rate_tb_per_day(hist, "d", now) - 5.5) < 1e-9, "rate_tb_per_day: 11 TB in two days is 5.5 per day: %r" % rate_tb_per_day(hist, "d", now))
    check(rate_tb_per_day(hist[-1:], "d", now) is None and rate_tb_per_day([], "d", now) is None, "rate_tb_per_day: one record is no rate")
    check(rate_tb_per_day(hist, "other", now) is None, "rate_tb_per_day: an unknown disk has none")
    close = [{"t": (now - dt.timedelta(hours=2)).isoformat(timespec="seconds"), "disks": {"d": 100.0}}, {"t": now.isoformat(timespec="seconds"), "disks": {"d": 101.0}}]
    check(rate_tb_per_day(close, "d", now) is None, "rate_tb_per_day: two records two hours apart are not a day's rate")
    old = [{"t": (now - dt.timedelta(days=30)).isoformat(timespec="seconds"), "disks": {"d": 50.0}}, {"t": now.isoformat(timespec="seconds"), "disks": {"d": 111.0}}]
    check(rate_tb_per_day(old, "d", now) is None, "rate_tb_per_day: a record older than a week is not used")
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        pth = os.path.join(td, "sub", "w.jsonl")
        rows = [{"name": "d", "tb": 104.5}, {"name": "hdd", "tb": None}]
        check(append_log(rows, now, pth) is True and read_log(pth)[0]["disks"] == {"d": 104.5}, "append_log: the first call writes a line without the disk that has no counter")
        check(append_log(rows, now + dt.timedelta(hours=1), pth) is False and len(read_log(pth)) == 1, "append_log: not again within six hours")
        check(append_log(rows, now + dt.timedelta(hours=7), pth) is True and len(read_log(pth)) == 2, "append_log: after six hours")
        check(append_log([{"name": "hdd", "tb": None}], now + dt.timedelta(days=3), pth) is False, "append_log: nothing to record, nothing written")
        check(read_log(os.path.join(td, "missing.jsonl")) == [], "read_log: a missing file is empty")
    rows = [{"name": "Apacer AS350_256GB", "tb": 104.5626, "passport": 180.0, "fail": False, "hours": 14196, "life_raw": 89},
            {"name": "WDC WD2500AAKX-083CA", "tb": None, "passport": None, "fail": False, "hours": 38880, "life_raw": None}]
    line = render(rows, [], now, brief=True)
    check(len(line) == 1 and "Apacer AS350_256GB: записано 104.6 ТБ (58% паспорта 180 ТБ)" in line[0] and "темп узнаем со второго замера" in line[0] and "атрибут 231) 89" in line[0], "render: the brief line: %r" % line)
    fast = [{"t": (now - dt.timedelta(days=1)).isoformat(timespec="seconds"), "disks": {"Apacer AS350_256GB": 99.0}}, {"t": now.isoformat(timespec="seconds"), "disks": {"Apacer AS350_256GB": 104.5626}}]
    line = render(rows, fast, now, brief=True)
    check("5.6 ТБ/сут -> паспорт будет пройден через 14 сут (20.10)" in line[0], "render: the date the passport runs out: %r" % line)
    full = render(rows, [], now, brief=False)
    check(len(full) == 2 and "счётчика записанного (атрибут 241) нет, часов работы 38880" in full[1], "render: the table lists a disk without the counter, the brief line does not")
    over = [dict(rows[0], tb=181.0)]
    over_hist = [{"t": (now - dt.timedelta(days=1)).isoformat(timespec="seconds"), "disks": {"Apacer AS350_256GB": 170.0}},
                 {"t": now.isoformat(timespec="seconds"), "disks": {"Apacer AS350_256GB": 181.0}}]
    check("11.0 ТБ/сут -> паспорт пройден через 0 сут (06.10)" in render(over, over_hist, now, brief=True)[0], "render: a passport that is already behind us says so: %r" % render(over, over_hist, now, brief=True))
    check(render([dict(rows[0], fail=True)], [], now, brief=True)[0].endswith("ПРИЗНАК ОТКАЗА ВЗВЕДЁН"), "render: the failure-predicted flag is shouted")
    check(render([], [], now, brief=True) == ["диски: SMART не прочитался (WMI молчит)"], "render: no answer from WMI is said out loud")
    # the reading in hand counts as the newest point: a log that stands at an old date no longer prices the rate (17.10.2026: 0.5 TB/day on the briefing while the disk was written at 1.2)
    stale = [{"t": (now - dt.timedelta(days=6)).isoformat(timespec="seconds"), "disks": {"Apacer AS350_256GB": 100.0}}]
    live = [dict(rows[0], tb=130.0)]
    line = render(live, stale, now, brief=True)
    check("5.0 ТБ/сут -> паспорт будет пройден через 10 сут (16.10)" in line[0], "render: the live reading is the newest point of the rate: %r" % line)
    check(len(stale) == 1, "render: the caller's history is not touched")
    # wear_state: the larger of the rate of the last day and of the week, the days to the passport
    D = "Apacer AS350_256GB"

    def pt(delta, tb):
        return {"t": (now - delta).isoformat(timespec="seconds"), "disks": {D: tb}}
    burst = [pt(dt.timedelta(days=2), 130.0), pt(dt.timedelta(days=1), 131.0), pt(dt.timedelta(0), 135.2)]
    s = wear_state(burst, D, now)
    check(s is not None and abs(s["rate_day"] - 4.2) < 1e-9 and abs(s["rate_week"] - 2.6) < 1e-9 and abs(s["rate"] - 4.2) < 1e-9 and abs(s["days_left"] - 44.8 / 4.2) < 1e-9 and s["tb"] == 135.2 and s["passport"] == 180.0,
          "wear_state: a burst of the last day (4.2 TB/day) beats the week (2.6): %r" % (s,))
    quiet = [pt(dt.timedelta(days=6), 100.0), pt(dt.timedelta(hours=12), 129.9), pt(dt.timedelta(0), 130.0)]
    s = wear_state(quiet, D, now)
    check(s is not None and abs(s["rate_day"] - 0.2) < 1e-9 and abs(s["rate_week"] - 5.0) < 1e-9 and abs(s["rate"] - 5.0) < 1e-9 and abs(s["days_left"] - 10.0) < 1e-9, "wear_state: a quiet day does not hide a heavy week: %r" % (s,))
    only_week = [pt(dt.timedelta(days=5), 120.0), pt(dt.timedelta(0), 125.0)]
    s = wear_state(only_week, D, now)
    check(s is not None and s["rate_day"] is None and abs(s["rate"] - 1.0) < 1e-9 and abs(s["days_left"] - 55.0) < 1e-9, "wear_state: without two records inside the last day the week alone prices the rate: %r" % (s,))
    close = [pt(dt.timedelta(days=6), 100.0), pt(dt.timedelta(hours=2), 129.0), pt(dt.timedelta(0), 129.5)]
    s = wear_state(close, D, now)
    check(s is not None and s["rate_day"] is None and abs(s["rate"] - 29.5 / 6.0) < 1e-9, "wear_state: two records two hours apart are not a day's rate, the week prices it: %r" % (s,))
    gap = [pt(dt.timedelta(days=2), 130.0), pt(dt.timedelta(days=1), 131.0), {"t": now.isoformat(timespec="seconds"), "disks": {"other": 5.0}}]
    s = wear_state(gap, D, now)
    check(s is not None and s["tb"] == 131.0 and abs(s["rate"] - 1.0) < 1e-9, "wear_state: a record that lacks the disk is skipped, the newest record WITH it prices the state: %r" % (s,))
    check(wear_state([pt(dt.timedelta(0), 130.0)], D, now) is None and wear_state([], D, now) is None, "wear_state: one record or none is no state")
    check(wear_state([pt(dt.timedelta(days=2), 130.0), pt(dt.timedelta(0), 130.0)], D, now) is None, "wear_state: a rate of zero is no state")
    check(wear_state([pt(dt.timedelta(days=2), 130.0), pt(dt.timedelta(0), 129.0)], D, now) is None, "wear_state: a counter that went back is no state")
    nopass = [{"t": (now - dt.timedelta(days=2)).isoformat(timespec="seconds"), "disks": {"WDC WD2500AAKX-083CA": 10.0}}, {"t": now.isoformat(timespec="seconds"), "disks": {"WDC WD2500AAKX-083CA": 20.0}}]
    check(wear_state(burst, "other disk", now) is None and wear_state(nopass, "WDC WD2500AAKX-083CA", now) is None, "wear_state: an unknown disk and a disk without a passport are no state")
    mathglyphs = [chr(c) for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)]
    check(not any(g in " ".join(render(rows, fast, now, brief=False)) for g in mathglyphs), "render: ASCII math only")
    if bad:
        print("disk_wear self-test: FAILED")
        for m in bad:
            print("  -", m)
        return 1
    print("disk_wear self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--brief", action="store_true", help="briefing lines; appends the log")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    now = dt.datetime.now()
    rows = rows_of(read_wmi())
    if a.brief:
        append_log(rows, now)
    for ln in render(rows, read_log(), now, a.brief):
        print(ln)
    return 0


if __name__ == "__main__":
    sys.exit(main())
