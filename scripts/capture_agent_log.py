# -*- coding: utf-8 -*-
"""Live agent-log capture (2026-07-26, the CHFJPY_s5 first-divergence hunt).

The Tester agent's journal ROTATES/TRUNCATES during a long pass - the stored
CHFJPY_s5 log kept EA [Инфо] prints only from 2025-01-28 onward, which is
exactly why the first grid divergence (somewhere in Jul-2024..Jan-2025) could
not be located. This watcher polls every Agent-*/logs/*.log during the pass
and appends NEW BYTES (per-file offsets, raw UTF-16 passthrough) to one
capture file - nothing the agent ever wrote is lost, regardless of its own
retention.

Handles rotation: a file that SHRINKS (rewritten from zero) is re-read from
offset 0. Stop with a file named STOP next to the capture, or Ctrl+C.

Usage (start BEFORE the pass):
    python scripts/capture_agent_log.py scratch/first_div/agent_full.raw
"""
import glob
import os
import sys
import time


def main() -> int:
    out_path = sys.argv[1] if len(sys.argv) > 1 else "agent_capture.raw"
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    stop_marker = out_path + ".STOP"
    offsets: dict[str, int] = {}
    total = 0
    print(f"[capture] watching C:\\MT5Tester\\Tester\\Agent-*\\logs -> {out_path}", flush=True)
    with open(out_path, "ab") as out:
        while not os.path.exists(stop_marker):
            for p in glob.glob(r"<MT5_TESTER_HOME>\Tester\Agent-*\logs\*.log"):
                try:
                    size = os.path.getsize(p)
                    off = offsets.get(p, 0)
                    if size < off:
                        off = 0   # rotated/truncated - re-read from scratch
                    if size > off:
                        with open(p, "rb") as f:
                            f.seek(off)
                            chunk = f.read()
                        out.write(chunk)
                        out.flush()
                        offsets[p] = off + len(chunk)
                        total += len(chunk)
                except OSError:
                    continue
            time.sleep(1.0)
    print(f"[capture] STOP seen; captured {total:,} bytes", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
