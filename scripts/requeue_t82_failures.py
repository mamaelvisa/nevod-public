# -*- coding: utf-8 -*-
"""Requeue the tickets that died on T82's mandatory-sessions refusal.

WHAT HAPPENED (2026-08-13, 23:16-23:25). The T82 gate landed while the
manager daemon was working. Every ticket touching a symbol whose spec.json
predated the change raised, the daemon marked it failed and immediately took
the next one - THIRTY tickets in nine minutes, and the queue drained itself
to empty. The refusal was right (those runs would have produced fills the
venue never allowed); the DRAIN is the operational lesson: a systemic
failure looks exactly like thirty independent ones to a queue with no
backoff, and it empties the board before a human can read the first error.

This restores them, but only once their symbol actually HAS sessions - a
blind requeue would just drain the queue a second time.

    python -X utf8 scripts/requeue_t82_failures.py            # показ
    python -X utf8 scripts/requeue_t82_failures.py --apply
"""
import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

QUEUE = os.path.join(ROOT, "run_catalog", "_queue")
MARK = "predates T82"
_SYM = re.compile(r"RuntimeError: ([A-Z0-9.]+): spec\.json predates T82")


def symbol_with_sessions(symbol: str) -> bool:
    path = os.path.join(ROOT, "tick_cache", symbol, "spec.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("sessions") is not None
    except OSError:
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="вернуть в очередь упавшее на Т82")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    victims = []
    for fn in sorted(os.listdir(QUEUE)):
        if not fn.endswith(".log"):
            continue
        path = os.path.join(QUEUE, fn)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        if MARK not in text:
            continue
        m = _SYM.search(text)
        victims.append((fn[:-4], m.group(1) if m else "?"))

    if not victims:
        print("тикетов, упавших на Т82, нет")
        return 0

    ready, blocked = [], []
    for tid, sym in victims:
        (ready if symbol_with_sessions(sym) else blocked).append((tid, sym))

    print(f"упало на Т82: {len(victims)}")
    for tid, sym in blocked:
        print(f"   ЖДЁТ  {tid}  {sym} - расписания всё ещё нет, не возвращаю")
    for tid, sym in ready:
        print(f"   {'ВЕРНУ' if a.apply else 'вернул бы'}  {tid}  {sym}")

    if not a.apply:
        print("\nпоказ; вернуть: --apply")
        return 0

    ok = 0
    for tid, _sym in ready:
        r = subprocess.run([sys.executable, "-X", "utf8", "-m",
                            "python_bridge.manager", "requeue", tid],
                           cwd=ROOT, capture_output=True, text=True)
        if r.returncode == 0:
            ok += 1
        else:
            print(f"   не смог {tid}: {(r.stderr or r.stdout).strip()[:160]}")
    print(f"\nвозвращено {ok} из {len(ready)}"
          + (f", ждут расписания {len(blocked)}" if blocked else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
