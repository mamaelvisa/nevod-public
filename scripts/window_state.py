#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""THE STATE OF A LIVE-EDIT WINDOW, ON DISK (07.10.2026, the fourth independent review of the window of Saturday 10.10).

The window of 10.10 is run by an AI session that can lose its context (a compaction, an app restart) in the middle of it. Until now everything it needed to know - the fingerprint of the file
before and after the patch (sha0, sha1), the time the resume started, which step it was at, whether the attempt had already been rolled back - lived only in the chat. And after a ROLLBACK the tree is clean,
the patch applies and 14 bots are up, so `live_window_check` is green again and the next two-hourly pass would open the window a second time. This file is that memory:

    python -X utf8 scripts/window_state.py --start T561-2026-10-10      # begins a window (refuses when it is in flight, or already ended: the operator decides about a second try)
    python -X utf8 scripts/window_state.py --set step=pause sha0=ab12cd34ef56ab78 t_resume=@now      # records values (@now = the machine clock) and the time of the record
    python -X utf8 scripts/window_state.py --finish done|rolled_back|blocked [--note "why"]         # ends it; a finished window is not reopened by a later pass
    python -X utf8 scripts/window_state.py --show                       # where a session that lost its context stands
    python -X utf8 scripts/window_state.py --reset                      # the OPERATOR's decision: forget a finished window
    python -X utf8 scripts/window_state.py --self-test

`live_window_check.py --window T561-2026-10-10` reads it: in flight (fresh) or already ended = FAIL; a stale in-flight record (older than STALE_H hours) = a warning to look first.
`live_window_verify.py --sha F --record sha0` and `--expect-from sha1` / `--since-from t_resume` use it so nobody copies a hash by hand. The file is logs/window_state.json (gitignored with logs/).
The caller is docs/WINDOW_RUNBOOK_1010.md and NIGHT_QUEUE row Q31."""
# table:ok - a state record, not a run result
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "logs", "window_state.json")
STALE_H = 3.0                                   # a window is 40-70 minutes; an 'in flight' record older than this is a dead attempt, not a live one
FINISHED = ("done", "rolled_back", "blocked")
OK, FAIL, WARN = "OK ", "СБОЙ", "ПРЕД"


def _stamp(epoch: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(epoch))


def _epoch(text: str) -> float | None:
    try:
        return time.mktime(time.strptime(str(text), "%Y-%m-%d %H:%M:%S"))
    except (ValueError, OverflowError):
        return None


def load(path: str = STATE) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save(state: dict, path: str = STATE) -> None:
    """tmp + replace: a half-written record would read as no window at all."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    for attempt in range(6):                                  # a reader (the briefing, an antivirus scan) can hold the file for a moment: os.replace raises PermissionError on Windows (fifth review, S3)
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.2 * (attempt + 1))


def age_h(state: dict, now: float) -> float:
    e = _epoch(state.get("updated"))
    return (now - e) / 3600.0 if e is not None else float("inf")


def start(state: dict | None, window: str, now: float, force: bool = False) -> dict:
    """A fresh record for `window`, or SystemExit with the reason: the same window in flight and fresh (another turn is running it), or already ended (a second try is the operator's decision)."""
    if state and state.get("window") == window:
        status = state.get("status")
        if status in FINISHED and not force:
            raise SystemExit("[окно] %s уже закончилось: %s в %s%s - второе окно по решению оператора (window_state.py --reset)" % (window, status, state.get("updated"), (" (" + state["note"] + ")") if state.get("note") else ""))
        if status == "in_progress" and age_h(state, now) < STALE_H and not force:
            raise SystemExit("[окно] %s уже идёт: шаг %s, обновлено %s - продолжать его (window_state.py --show), новое не начинать; брошенное окно старше %.0f ч берётся без --force" % (window, state.get("step"), state.get("updated"), STALE_H))
    hist = list((state or {}).get("history") or []) if state and state.get("window") == window else []
    took = bool(state and state.get("window") == window and state.get("status") == "in_progress")
    hist.append({"at": _stamp(now), "event": "takeover (stale or forced)" if took else "start"})
    return {"window": window, "status": "in_progress", "step": "start", "started": _stamp(now), "updated": _stamp(now), "history": hist}


def record(state: dict | None, now: float, pairs: dict) -> dict:
    """Merge key=value pairs into an in-flight record; '@now' is replaced by the machine clock. 'step' also lands in the history."""
    if not state or state.get("status") != "in_progress":
        raise SystemExit("[окно] нет окна в работе: сначала window_state.py --start <ид> (записывать некуда)")
    out = dict(state)
    for k, v in pairs.items():
        out[k] = _stamp(now) if v == "@now" else v
    out["updated"] = _stamp(now)
    out["history"] = list(state.get("history") or []) + [{"at": _stamp(now), "event": "set " + " ".join("%s=%s" % (k, out[k]) for k in pairs)}]
    return out


def finish(state: dict | None, status: str, now: float, note: str = "") -> dict:
    if status not in FINISHED:
        raise SystemExit("[окно] конец окна: %s, а не %r" % ("|".join(FINISHED), status))
    if not state:
        raise SystemExit("[окно] нет записи окна: сначала --start")
    out = dict(state, status=status, updated=_stamp(now), note=note)
    out["history"] = list(state.get("history") or []) + [{"at": _stamp(now), "event": "finish %s%s" % (status, (": " + note) if note else "")}]
    return out


def describe(state: dict | None, now: float) -> str:
    if not state:
        return "записи окна нет"
    keys = [k for k in state if k not in ("window", "status", "step", "started", "updated", "history", "note")]
    return "окно %s: %s, шаг %s, начато %s, обновлено %s (%.0f мин назад)%s%s" % (
        state.get("window"), state.get("status"), state.get("step"), state.get("started"), state.get("updated"),
        age_h(state, now) * 60.0 if age_h(state, now) != float("inf") else -1,
        ("; " + ", ".join("%s=%s" % (k, state[k]) for k in keys)) if keys else "", ("; примечание: " + state["note"]) if state.get("note") else "")


def check(state: dict | None, window: str, now: float) -> tuple:
    """(status, text) for live_window_check: may a window `window` be opened now?"""
    if not state or state.get("window") != window:
        return OK, "окна %s ещё не было" % window
    status = state.get("status")
    if status in FINISHED:
        return FAIL, "окно %s уже закончилось: %s в %s%s - второе открывает оператор (window_state.py --reset), не очередной проход" % (window, status, state.get("updated"), (" (" + state["note"] + ")") if state.get("note") else "")
    if status == "in_progress":
        if age_h(state, now) < STALE_H:
            return FAIL, "окно %s УЖЕ ИДЁТ (шаг %s, обновлено %s): продолжать его по window_state.py --show, новое не начинать" % (window, state.get("step"), state.get("updated"))
        return WARN, "окно %s висит 'в работе' с %s (шаг %s): брошено? посмотреть ботов и файл, взять --start --force" % (window, state.get("updated"), state.get("step"))
    return OK, "окно %s: %s" % (window, status)


def self_test() -> int:
    bad = []

    def check_(name, ok, detail=""):
        if not ok:
            bad.append("%s %s" % (name, detail))

    d = tempfile.mkdtemp(prefix="wstate_")
    p = os.path.join(d, "logs", "window_state.json")
    now = time.mktime(time.strptime("2026-10-10 01:30:00", "%Y-%m-%d %H:%M:%S"))
    check_("load: a missing file is None, garbage is None", load(p) is None and load(os.path.join(d, "x")) is None)
    s1 = start(None, "T561-2026-10-10", now)
    check_("start: a fresh record in progress", s1["status"] == "in_progress" and s1["window"] == "T561-2026-10-10" and s1["step"] == "start" and s1["history"][0]["event"] == "start", repr(s1))
    save(s1, p)
    check_("save/load: round trip, no temp file left", load(p) == s1 and [f for f in os.listdir(os.path.dirname(p)) if f.endswith(".tmp")] == [])
    # a reader that holds the file for a moment (the briefing, an antivirus scan): os.replace raises PermissionError on Windows - the write retries (the fifth review, S3)
    real_replace, tries, slept = os.replace, [], []
    real_sleep = time.sleep

    def flaky_replace(a, b):
        tries.append(1)
        if len(tries) <= 2:
            raise PermissionError("held by a reader")
        return real_replace(a, b)
    os.replace, time.sleep = flaky_replace, lambda sec: slept.append(sec)
    try:
        save(dict(s1, step="retry"), p)
        check_("save: a PermissionError twice is retried (with a growing pause) and the third try lands", len(tries) == 3 and slept == [0.2, 0.4] and load(p)["step"] == "retry", repr((tries, slept)))
        tries.clear()
        os.replace = lambda a, b: (_ for _ in ()).throw(PermissionError("held for good"))
        try:
            save(dict(s1, step="never"), p)
            check_("save: a file held for good raises after the retries (never a silent loss)", False)
        except PermissionError:
            pass
        check_("save: the failed write left the previous record intact", load(p)["step"] == "retry")
    finally:
        os.replace, time.sleep = real_replace, real_sleep
    save(s1, p)
    try:
        start(s1, "T561-2026-10-10", now + 600)
        check_("start: the same window in flight and fresh refuses", False)
    except SystemExit as e:
        check_("start: the refusal says it is in flight and how to continue", "уже идёт" in str(e) and "--show" in str(e), str(e))
    s2 = start(s1, "T561-2026-10-10", now + 4 * 3600)
    check_("start: a stale in-flight record (4 h) is taken over, the history keeps both", s2["status"] == "in_progress" and [h["event"] for h in s2["history"]] == ["start", "takeover (stale or forced)"], repr(s2))
    s3 = start(s1, "T561-2026-10-10", now + 60, force=True)
    check_("start: --force takes over a fresh one", s3["history"][-1]["event"].startswith("takeover"))
    s4 = start(s1, "OTHER-WINDOW", now + 60)
    check_("start: another window id starts clean", s4["window"] == "OTHER-WINDOW" and len(s4["history"]) == 1)
    r = record(s1, now + 120, {"step": "pause", "sha0": "ab12cd34ef56ab78", "t_resume": "@now"})
    check_("record: values merged, '@now' is the clock, the time and the history are updated",
          r["step"] == "pause" and r["sha0"] == "ab12cd34ef56ab78" and r["t_resume"] == "2026-10-10 01:32:00" and r["updated"] == "2026-10-10 01:32:00" and "sha0=ab12cd34ef56ab78" in r["history"][-1]["event"], repr(r))
    check_("record: the original is not mutated", "sha0" not in s1)
    for bad_state in (None, finish(s1, "done", now)):
        try:
            record(bad_state, now, {"step": "x"})
            check_("record: no window in flight refuses", False)
        except SystemExit as e:
            check_("record: the refusal names --start", "--start" in str(e), str(e))
    f = finish(r, "rolled_back", now + 1800, "тест красный")
    check_("finish: status, time, note and history", f["status"] == "rolled_back" and f["note"] == "тест красный" and f["history"][-1]["event"].startswith("finish rolled_back"), repr(f))
    for bad_status in ("ok", "", "in_progress"):
        try:
            finish(r, bad_status, now)
            check_("finish refuses status %r" % bad_status, False)
        except SystemExit:
            pass
    try:
        finish(None, "done", now)
        check_("finish: no record refuses", False)
    except SystemExit:
        pass
    try:
        start(f, "T561-2026-10-10", now + 7200)
        check_("start: a finished window is not reopened by a second --start", False)
    except SystemExit as e:
        check_("start: the refusal names the status and the operator's --reset", "rolled_back" in str(e) and "--reset" in str(e) and "тест красный" in str(e), str(e))
    check_("start: --force reopens a finished window", start(f, "T561-2026-10-10", now + 7200, force=True)["status"] == "in_progress")
    # the check for live_window_check
    W = "T561-2026-10-10"
    check_("check: no record or another window = OK", check(None, W, now)[0] == OK and check(s4, W, now)[0] == OK)
    c = check(s1, W, now + 600)
    check_("check: a fresh in-flight window = FAIL that says to continue it", c[0] == FAIL and "УЖЕ ИДЁТ" in c[1] and "--show" in c[1], repr(c))
    check_("check: a stale in-flight window = WARN, not a block", check(s1, W, now + 4 * 3600)[0] == WARN and "--force" in check(s1, W, now + 4 * 3600)[1])
    for st in FINISHED:
        c = check(finish(s1, st, now + 100, "n"), W, now + 7200)
        check_("check: a finished window (%s) = FAIL naming the operator" % st, c[0] == FAIL and st in c[1] and "оператор" in c[1], repr(c))
    check_("describe: no record, and a record with its extra keys and age", describe(None, now) == "записи окна нет" and "sha0=ab12cd34ef56ab78" in describe(r, now + 300) and "5 мин назад" in describe(r, r_epoch(r) + 300))
    import shutil
    shutil.rmtree(d, ignore_errors=True)
    print("self-test window_state: " + ("OK" if not bad else "FAILED"))
    for x in bad:
        print("  - " + x)
    return 0 if not bad else 1


def r_epoch(state: dict) -> float:
    return _epoch(state["updated"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--start", metavar="WINDOW_ID")
    ap.add_argument("--force", action="store_true", help="--start: take over an in-flight or finished window")
    ap.add_argument("--set", nargs="+", metavar="KEY=VALUE", help="record values ('@now' = the machine clock)")
    ap.add_argument("--finish", choices=FINISHED)
    ap.add_argument("--note", default="")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--reset", action="store_true", help="the operator's decision: forget the window record")
    ap.add_argument("--path", default=STATE)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    now = time.time()
    state = load(a.path)
    if a.start:
        save(start(state, a.start, now, a.force), a.path)
        print("[окно] %s начато в %s" % (a.start, _stamp(now)))
    elif a.set:
        pairs = {}
        for kv in a.set:
            if "=" not in kv:
                ap.error("--set wants KEY=VALUE, got %r" % kv)
            k, v = kv.split("=", 1)
            pairs[k.strip()] = v
        new = record(state, now, pairs)
        save(new, a.path)
        print("[окно] записано: " + ", ".join("%s=%s" % (k, new[k]) for k in pairs))
    elif a.finish:
        save(finish(state, a.finish, now, a.note), a.path)
        print("[окно] закончено: %s%s" % (a.finish, (" (" + a.note + ")") if a.note else ""))
    elif a.reset:
        if os.path.exists(a.path):
            os.replace(a.path, a.path + ".reset-" + time.strftime("%Y%m%d%H%M%S"))
        print("[окно] запись окна убрана (копия рядом, .reset-*)")
    else:
        print(describe(state, now))
        if state and state.get("history"):
            for h in state["history"][-8:]:
                print("  %s  %s" % (h.get("at"), h.get("event")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
