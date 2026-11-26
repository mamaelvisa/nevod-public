# -*- coding: utf-8 -*-
"""WHO OPENS THE CONSOLE WINDOWS THAT FLASH ON THE DESKTOP (the operator's complaint, fourth time: 16.08, 17.08, 27.09, 25.10).

Guessing is what failed three times: a cure was applied to the tasks that were SUSPECTED. This tool MEASURES: it polls the visible
top-level windows (EnumWindows, every 40 ms) for the console classes, and for every NEW one records the owner process, its console
clients and its parent. At the end it groups the windows by creator, so the answer to "who" is a count, not an opinion.

Measured 25.10.2026 (9 minutes): 91 visible console windows, 86 of them (95 percent) from D:\\field-link\\our-wrapper\\field_watcher.py,
which starts python.exe from pythonw.exe every 6 seconds without CREATE_NO_WINDOW; 2 from scripts/bot_liveness.py (no winquiet import,
fixed the same day); 3 persistent cmd windows from the scheduler tasks of scripts/detach_run.py (fixed the same day: the wrapper now
runs through run_hidden_cmd.vbs). A conhost.exe child is NOT a window: CREATE_NO_WINDOW still creates one, invisible.

    python -X utf8 scripts/window_watch.py --seconds 300
    python -X utf8 scripts/window_watch.py --self-test
"""
from __future__ import annotations

import argparse
import collections
import os
import sys
import time

CONSOLE_CLASSES = ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow")


def group_by_creator(records: list) -> list:
    """records: dicts with keys owner, client, parent. Returns [(count, (owner, client, parent))] most frequent first."""
    c = collections.Counter((r.get("owner", ""), r.get("client", "") or "(no client)", r.get("parent", "")) for r in records)
    return [(n, k) for k, n in c.most_common()]


def watch(seconds: int, out_path: str) -> list:
    import ctypes
    from ctypes import wintypes
    try:
        import psutil
    except ImportError:
        psutil = None
    user32 = ctypes.windll.user32
    proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    seen = {}
    records = []

    def text(fn, h):
        b = ctypes.create_unicode_buffer(256)
        fn(h, b, 256)
        return b.value

    def describe(pid):
        if not psutil:
            return {"owner": "pid %d" % pid, "client": "", "parent": ""}
        try:
            p = psutil.Process(pid)
            kids = [c for c in p.children(recursive=True) if not c.name().lower().startswith("conhost")]
            client = ""
            if kids:
                try:
                    client = "%s %s" % (kids[0].name(), " ".join(kids[0].cmdline())[:70])
                except Exception:
                    client = kids[0].name()
            pp = p.parent()
            parent = ""
            if pp:
                try:
                    parent = "%s %s" % (pp.name(), " ".join(pp.cmdline())[:110])
                except Exception:
                    parent = pp.name()
            return {"owner": p.name(), "client": client, "parent": parent}
        except Exception as e:
            return {"owner": "pid %d (%s)" % (pid, e.__class__.__name__), "client": "", "parent": ""}

    def cb(h, lp):
        if user32.IsWindowVisible(h) and text(user32.GetClassNameW, h) in CONSOLE_CLASSES and h not in seen:
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            seen[h] = time.time()
            rec = describe(pid.value)
            rec["at"] = time.strftime("%H:%M:%S")
            records.append(rec)
        return True

    end = time.time() + seconds
    while time.time() < end:
        user32.EnumWindows(proc_t(cb), 0)
        time.sleep(0.04)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("windows seen: %d in %d s\n" % (len(records), seconds))
        for n, (owner, client, parent) in group_by_creator(records):
            f.write("%4d  %s | client: %s | parent: %s\n" % (n, owner, client, parent))
    return records


def self_test() -> int:
    ok = True

    def chk(c, m):
        nonlocal ok
        print(("ok   " if c else "FAIL ") + m)
        ok = ok and c
    recs = [{"owner": "python.exe", "client": "", "parent": "pythonw.exe field_watcher.py"}] * 5 + [{"owner": "cmd.exe", "client": "python.exe x", "parent": "svchost.exe"}]
    g = group_by_creator(recs)
    chk(g[0][0] == 5 and g[0][1][0] == "python.exe" and g[0][1][1] == "(no client)", "the most frequent creator comes first, an empty client is named")
    chk(len(g) == 2 and g[1][0] == 1, "two distinct creators, counts kept")
    chk(group_by_creator([]) == [], "no windows -> no groups")
    chk("ConsoleWindowClass" in CONSOLE_CLASSES, "the classic console class is watched")
    print("SELF-TEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seconds", type=int, default=300)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs", "window_watch.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if os.name != "nt":
        print("Windows only")
        return 2
    recs = watch(a.seconds, a.out)
    print(open(a.out, encoding="utf-8").read())
    return 0 if not recs else 1


if __name__ == "__main__":
    sys.exit(main())
