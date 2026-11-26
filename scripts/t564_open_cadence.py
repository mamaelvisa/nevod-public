#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-564: HOW LONG after the first tick of the week does the NEXT tick arrive? Read-only, from the live bots' own tick tapes.

WHY. The T-564 follow-up of the driver (docs/patches/T564) holds a batch that looks an hour off while it waits for the terminal's quote to MOVE: a quote whose stamp
changes between two reads is live by definition. Its first version waited 10 s; the independent review of 07.10 replayed that on the tapes and found that a quiet cross at
the weekly open stays still for 15-55 s (a few for minutes), so the proof would have failed for about 3 of 7 BrokerR bots. The window of the second version (180 s) is
this instrument's answer, and it must be re-checkable: every new weekend adds openings to the tapes.

METHOD. `ticks.bin` of a bot (state_dir of its config; 24 bytes per CONSUMED tick: int64 time_msc, float64 bid, float64 ask - python_bridge/live/driver.py `_record_ticks`) is a
tape of what the bot consumed. A gap of more than 24 h between two ticks is a weekend (or a holiday); the tick after it is the OPEN. The bot polls every 0.5 s, so its first poll
lands 0-0.5 s after that first tick (10 phases are tried); the follow-up reads the quote at that poll and needs a DIFFERENT stamp - the next tick - to arrive within the window W.
For every opening and every phase: wait = (time of the next tick after the poll) - (time of the poll); P(W) = the share of phases whose wait exceeds W. Per broker the mean over its
openings is printed for W in 10 .. 240 s, with the worst opening and the verdict for the hold window the patch carries (read from the patch file).

LIMIT (ГРАНИЦА КОРПУСА): the tapes start with the live bots (early October 2026): a handful of weekends per broker, and a tape holds what a bot CONSUMED (a batch the bot dropped or
held is not on it). The number says where the window lies on the observed weekends, not that a quieter weekend cannot come; the real check is the first change (queue row Q32).

    python -X utf8 scripts/t564_open_cadence.py            # read every tape of the manifest, write the report
    python -X utf8 scripts/t564_open_cadence.py --self-test
"""
# table:ok - a cadence instrument: it prints waits and shares of openings, not run results
from __future__ import annotations

import argparse
import json
import os
import re
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from provenance import stamp  # noqa: E402  - the origin of the numbers goes into the head of every report (T-279)

DEFAULT_MANIFEST = r"<MT5_LIVE_HOME>\autostart.json"
REPORT_TXT = os.path.join(ROOT, "docs", "reports", "T564_open_cadence.txt")
REPORT_JSON = os.path.join(ROOT, "docs", "reports", "T564_open_cadence.json")
PATCH = os.path.join(ROOT, "docs", "patches", "T564", "live_server_offset_follow.patch")
DRIVER = os.path.join(ROOT, "python_bridge", "live", "driver.py")
WEEKEND_GAP_SEC = 24 * 3600.0
POLL_SEC = 0.5                    # the driver's poll interval (the phases of the first poll are spread over it)
PHASES = 10
WINDOWS = (10, 30, 60, 90, 120, 180, 240)
LOOKAHEAD = 400                   # ticks after the open that are looked at


# ------------------------------------------------------------------ pure
def openings(msc: np.ndarray, gap_sec: float = WEEKEND_GAP_SEC) -> list:
    """Indices of the first tick after every gap longer than `gap_sec` (the opens)."""
    if len(msc) < 2:
        return []
    return [int(i) + 1 for i in np.flatnonzero(np.diff(msc) > gap_sec * 1000.0)]


def waits(msc: np.ndarray, g: int, poll_sec: float = POLL_SEC, phases: int = PHASES) -> list:
    """For an open at index g: per phase of the first poll, the seconds from that poll to the next tick (inf when none within LOOKAHEAD ticks)."""
    seg = (msc[g:g + LOOKAHEAD] - msc[g]) / 1000.0                # seconds after the first tick of the week
    out = []
    for k in range(phases):
        p = k * poll_sec / phases + 0.001
        later = seg[seg > p]
        out.append(float(later.min() - p) if len(later) else float("inf"))
    return out


def share_over(ws: list, window: float) -> float:
    """The share of phases whose wait exceeds the window."""
    return sum(1 for w in ws if w > window) / float(len(ws)) if ws else 0.0


def first_intervals(msc: np.ndarray, g: int, n: int = 4) -> list:
    return [round(float(x), 1) for x in np.diff(msc[g:g + n + 1]) / 1000.0]


def hold_window(patch_path: str = PATCH, driver_path: str = DRIVER) -> float | None:
    """The hold the patch carries (`_OFFSET_HOLD_SEC = 180.0`), read from the patch file, or from the driver once the patch is applied."""
    for path in (driver_path, patch_path):
        try:
            with open(path, encoding="utf-8") as f:
                m = re.search(r"_OFFSET_HOLD_SEC\s*=\s*([0-9.]+)", f.read())
        except OSError:
            continue
        if m:
            return float(m.group(1))
    return None


def summarize(by_broker: dict, hold: float | None) -> dict:
    """by_broker: {broker: [{symbol, open, waits, intervals}]} -> per broker: openings, mean share over every window, the worst opening, the openings the hold would NOT cover."""
    out = {}
    for broker, rows in by_broker.items():
        shares = {w: float(np.mean([share_over(r["waits"], w) for r in rows])) if rows else 0.0 for w in WINDOWS}
        worst = max(rows, key=lambda r: max(r["waits"])) if rows else None
        uncovered = [r for r in rows if hold is not None and share_over(r["waits"], hold) > 0.0]
        out[broker] = {"openings": len(rows), "shares": shares, "worst": worst, "uncovered": uncovered}
    return out


# ------------------------------------------------------------------ the tapes
def read_tapes(manifest_path: str) -> dict:
    """{broker: [opening rows]} from every enabled bot's ticks.bin of the manifest (read-only, memory-mapped)."""
    with open(manifest_path, encoding="utf-8-sig") as f:
        manifest = json.load(f)
    by_broker: dict = {}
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
        import tape_files                                           # T-570: the tape is a LIST of files (finished days under tape/ + ticks.bin)
        if not tape_files.files(sd):
            continue
        rec = tape_files.records(sd)
        if len(rec) < 2:
            continue
        msc = np.asarray(rec["msc"])
        broker = "BrokerR" if "mt5live" in (cfg.get("terminal_path") or "").lower() else "Alfa-Forex"
        for g in openings(msc):
            by_broker.setdefault(broker, []).append({"symbol": cfg.get("symbol", "?"), "open": str(np.datetime64(int(msc[g]), "ms"))[:19], "waits": waits(msc, g),
                                                    "intervals": first_intervals(msc, g)})
    return by_broker


# ------------------------------------------------------------------ the report
def render(summary: dict, hold: float | None, tapes: int) -> str:
    n_open = sum(s["openings"] for s in summary.values())
    L = ["T-564: ЧЕРЕЗ СКОЛЬКО ПОСЛЕ ПЕРВОГО ТИКА НЕДЕЛИ ПРИХОДИТ СЛЕДУЮЩИЙ (прибор scripts/t564_open_cadence.py, чтение лент ticks.bin живых ботов)",
         stamp(profile="ленты живых ботов (съеденные тики), движок и карточки не участвуют", units={"лент": tapes, "открытий": n_open}, window="первые тики недели после разрыва более суток"),
         "Метод: первый опрос бота падает через 0-0.5 с после первого тика недели (10 фаз); следящая правка драйвера читает котировку на этом опросе и ждёт ДРУГОЙ штамп (следующий тик). "
         "Доля открытий-фаз, где следующий тик позже окна W (чем меньше, тем надёжнее доказательство 'котировка живая'). ГРАНИЦА КОРПУСА: ленты начались с живых ботов, выходных мало, а лента хранит то, что бот СЪЕЛ.",
         "окно, которое несёт заплатка (_OFFSET_HOLD_SEC): %s" % ("%.0f с" % hold if hold else "не найдено"), ""]
    for broker, s in sorted(summary.items()):
        L.append("%s: открытий %d (лента x выходной)" % (broker, s["openings"]))
        L.append("  доля 'нового тика нет за W с': " + ", ".join("W=%d: %.2f" % (w, s["shares"][w]) for w in WINDOWS))
        if s["worst"]:
            w = s["worst"]
            L.append("  самое тихое открытие: %s %s, интервалы первых тиков %s, ждать до %.0f с" % (w["symbol"], w["open"], w["intervals"], max(x for x in w["waits"])))
        if hold is not None:
            L.append("  ВЕРДИКТ окна %.0f с: %s" % (hold, "накрывает все %d открытий" % s["openings"] if not s["uncovered"] else
                                                 "НЕ накрывает %d из %d: %s" % (len(s["uncovered"]), s["openings"], ", ".join("%s %s" % (r["symbol"], r["open"]) for r in s["uncovered"][:6]))))
        L.append("")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------ self-test
def self_test() -> int:
    bad = []

    def check(name, ok, detail=""):
        if not ok:
            bad.append("%s %s" % (name, detail))

    def tape(ticks_sec):
        return (np.array(ticks_sec, dtype=np.float64) * 1000.0).astype(np.int64)

    week = [0.0, 1.0, 2.0, 3.0]
    quiet = [48 * 3600.0, 48 * 3600.0 + 20.0, 48 * 3600.0 + 80.0, 48 * 3600.0 + 81.0]       # an open whose next tick comes after 20 s, then 60 s
    busy = [100 * 3600.0, 100 * 3600.0 + 0.7, 100 * 3600.0 + 1.5, 100 * 3600.0 + 2.5]
    m = tape(week + quiet + busy)
    check("openings: every gap over a day is an open, nothing else", openings(m) == [4, 8], repr(openings(m)))
    check("openings: a tape without a gap has none", openings(tape([0.0, 100.0, 5000.0, 80000.0])) == [] and openings(tape([1.0])) == [])
    w = waits(m, 4)
    check("waits: a quiet open waits ~20 s from the first poll (0-0.5 s after the first tick)", all(19.4 < x <= 20.0 for x in w), repr(w))
    check("waits: a later first poll waits less - the phases spread the wait over the 0.5 s of the poll interval", abs((max(w) - min(w)) - 0.45) < 1e-9, repr((min(w), max(w))))
    check("waits: a busy open waits less than a second or two", all(x < 1.6 for x in waits(m, 8)), repr(waits(m, 8)))
    check("waits: no later tick means an infinite wait", all(x == float("inf") for x in waits(tape([0.0, 100000.0]), 1)))
    check("share_over: every phase of the quiet open exceeds 10 s and none exceeds 30 s", share_over(w, 10) == 1.0 and share_over(w, 30) == 0.0 and share_over([], 10) == 0.0)
    check("first_intervals: the first gaps in seconds", first_intervals(m, 4, 3) == [20.0, 60.0, 1.0], repr(first_intervals(m, 4, 3)))
    rows = [{"symbol": "S1", "open": "2026-10-05T21:00:00", "waits": w, "intervals": []}, {"symbol": "S2", "open": "2026-10-12T21:00:00", "waits": waits(m, 8), "intervals": []}]
    s = summarize({"Robo": rows}, 15.0)
    check("summarize: the mean share over openings and the worst opening", abs(s["Robo"]["shares"][10] - 0.5) < 1e-9 and s["Robo"]["worst"]["symbol"] == "S1" and s["Robo"]["openings"] == 2, repr(s))
    check("summarize: a hold of 15 s does not cover the quiet open, a hold of 30 s does", len(s["Robo"]["uncovered"]) == 1 and not summarize({"Robo": rows}, 30.0)["Robo"]["uncovered"])
    check("summarize: no hold known covers nothing and flags nothing", not summarize({"Robo": rows}, None)["Robo"]["uncovered"])
    text = render(s, 15.0, 2)
    check("the report carries the provenance stamp in its first lines (T-279)", "ПРОИСХОЖДЕНИЕ:" in "\n".join(text.splitlines()[:8]), text[:300])
    check("the report names the verdict and the corpus limit", "НЕ накрывает 1 из 2" in text and "ГРАНИЦА КОРПУСА" in text, text)
    import tempfile
    d = tempfile.mkdtemp()
    p1, p2 = os.path.join(d, "a.patch"), os.path.join(d, "driver.py")
    with open(p1, "w", encoding="utf-8") as f:
        f.write("+    _OFFSET_HOLD_SEC = 180.0          # a batch ...\n")
    check("hold_window: read from the patch file", hold_window(p1, p2) == 180.0)
    with open(p2, "w", encoding="utf-8") as f:
        f.write("    _OFFSET_HOLD_SEC = 90.0\n")
    check("hold_window: the applied driver wins over the patch file", hold_window(p1, p2) == 90.0)
    check("hold_window: nothing to read is None", hold_window(os.path.join(d, "no1"), os.path.join(d, "no2")) is None)
    print("self-test t564_open_cadence: " + ("OK" if not bad else "FAILED"))
    for x in bad:
        print("  - " + x)
    return 0 if not bad else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--manifest", default=DEFAULT_MANIFEST)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    by_broker = read_tapes(a.manifest)
    hold = hold_window()
    summary = summarize(by_broker, hold)
    tapes = len({(r["symbol"], b) for b, rows in by_broker.items() for r in rows})
    text = render(summary, hold, tapes)
    os.makedirs(os.path.dirname(REPORT_TXT), exist_ok=True)
    with open(REPORT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(REPORT_JSON, "w", encoding="utf-8") as f:
        json.dump({b: {"openings": s["openings"], "shares": {str(k): v for k, v in s["shares"].items()}, "uncovered": [(r["symbol"], r["open"]) for r in s["uncovered"]]} for b, s in summary.items()},
                  f, ensure_ascii=False, indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
