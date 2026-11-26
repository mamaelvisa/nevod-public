# -*- coding: utf-8 -*-
"""T-570: the reader of a live bot's tape when the tape is a LIST of files.

WHY. `ticks.bin` (python_bridge/live/driver.py `_record_ticks`) is the flight recorder of a live bot: every tick as received, 24 bytes each, and it has grown without a bound since the bot started (0.83 GB for
14 bots, 41 MB a day, 15 GB a year). T-570 bounds it where it lives: the live patch (docs/patches/T570/) rotates it by day - a finished day goes to `tape/ticks_YYYYMMDD[_N].bin`, the active file keeps the
name `ticks.bin` - and the offline packer (scripts/tape_pack.py) turns a finished day into `.bin.gz` (a tape compresses to 16-20% with zlib, measured 07.10 on 15 live tapes). Retention deletes the old days.

THE HAZARD this module exists for is SILENT: a reader that opens `ticks.bin` alone after the first rotation reads ONE DAY and says nothing - a replay, a twin or a regime study built on it is wrong
without a single error. So every reader of a bot's tape goes through here (`scripts/tape_reader_audit.py` is the executor: a script that names `ticks.bin` without this module is red in preflight), and this
module works on BOTH layouts - a state dir with only `ticks.bin` (today) reads exactly as before, so the readers can be moved BEFORE the live patch goes in.

SEMANTICS are those of python_bridge/live/tape.py (T-113): a zero record is a SEAM (host crash: the time behind it is not on the tape), the default is to REFUSE on one, a torn tail refuses always, the
records are sorted stably by time, zero records are dropped from the frame. A file boundary is NOT a seam (seams are zeroed records only); duplicates and overlaps across a boundary are kept as they are, the same
as inside one file (a restart after a crash can re-fetch ticks that were already taped; today's single file has them too).

    from tape_files import load_state, records, files, tape_bytes
    df, seams = load_state(state_dir, allow_seams=False)       # DataFrame time/bid/ask, like python_bridge.live.tape.load
    rec = records(state_dir)                                    # the raw records of every file, in file order
"""
from __future__ import annotations

import gzip
import os
import re
import struct
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.live.tape import RECORD_BYTES, TICK_DTYPE, Seam, TapeCorrupt     # noqa: E402

ACTIVE_NAME = "ticks.bin"
DAY_DIR = "tape"
_DAY_RE = re.compile(r"^ticks_(\d{8})(?:_(\d+))?\.bin(\.gz)?$")


def is_day_name(name: str) -> bool:
    """True for the name of a finished day of the tape (`ticks_YYYYMMDD[_N].bin[.gz]`); a half-written `.tmp` or `.part` is not one."""
    return bool(_DAY_RE.match(name))


def day_files(state_dir: str) -> list:
    """The finished days of the tape, oldest first: `tape/ticks_YYYYMMDD[_N].bin[.gz]` ordered by (day, N). A `.bin` and a `.bin.gz` of the same day and N (a packer that died between writing the
    archive and removing the original) count ONCE, the `.bin` wins: it is the original, the archive may be the half that was not verified."""
    d = os.path.join(state_dir, DAY_DIR)
    try:
        names = os.listdir(d)
    except OSError:
        return []
    best = {}
    for n in names:
        m = _DAY_RE.match(n)
        if not m:
            continue
        key = (m.group(1), int(m.group(2) or 1))
        packed = bool(m.group(3))
        if key not in best or (best[key][1] and not packed):
            best[key] = (n, packed)
    return [os.path.join(d, best[k][0]) for k in sorted(best)]


def files(state_dir: str) -> list:
    """Every file of the tape in time order: the finished days, then the active `ticks.bin` when it exists."""
    out = day_files(state_dir)
    active = os.path.join(state_dir, ACTIVE_NAME)
    if os.path.exists(active):
        out.append(active)
    return out


def tape_bytes(state_dir: str) -> int:
    """Bytes the tape takes on disk (packed days at their packed size)."""
    total = 0
    for p in files(state_dir):
        try:
            total += os.path.getsize(p)
        except OSError:
            pass
    return total


def uncompressed_size(path: str) -> int:
    """Bytes of the records in a file: the size of a `.bin`, the ISIZE trailer of a `.gz` (exact below 4 GiB, which one day of a tape never reaches)."""
    if path.endswith(".gz"):
        with open(path, "rb") as f:
            f.seek(-4, os.SEEK_END)
            return struct.unpack("<I", f.read(4))[0]
    return os.path.getsize(path)


def tick_count(state_dir: str) -> int:
    return sum(uncompressed_size(p) // RECORD_BYTES for p in files(state_dir))


def last_msc(state_dir: str) -> int | None:
    """The time of the last record of the tape (the newest non-empty file; a plain file is read at its end only), or None for an empty tape."""
    for p in reversed(files(state_dir)):
        if p.endswith(".gz"):
            rec, _ = read_file(p)
            if len(rec):
                return int(rec["msc"][-1])
            continue
        size = os.path.getsize(p)
        if size < RECORD_BYTES:
            continue
        with open(p, "rb") as f:
            f.seek((size // RECORD_BYTES - 1) * RECORD_BYTES)
            return int(struct.unpack("<q", f.read(8))[0])
    return None


def read_file(path: str) -> tuple:
    """(records, torn tail in bytes) of ONE file, `.gz` read through."""
    if path.endswith(".gz"):
        with gzip.open(path, "rb") as f:
            raw = f.read()
        n, tail = divmod(len(raw), RECORD_BYTES)
        return np.frombuffer(raw, dtype=TICK_DTYPE, count=n), tail
    size = os.path.getsize(path)
    n, tail = divmod(size, RECORD_BYTES)
    return np.fromfile(path, dtype=TICK_DTYPE, count=n), tail


def _gather(state_dir: str) -> tuple:
    paths = files(state_dir)
    if not paths:
        raise FileNotFoundError("no tape in %s (neither %s nor %s/)" % (state_dir, ACTIVE_NAME, DAY_DIR))
    parts, tails = [], {}
    for p in paths:
        rec, tail = read_file(p)
        parts.append(rec)
        if tail:
            tails[p] = tail
    rec = parts[0] if len(parts) == 1 else np.concatenate(parts)
    return rec, tails


def records(state_dir: str) -> np.ndarray:
    """The raw records of every file in file order (zero records and torn tails are NOT touched: a reader with its own cleaning rules uses this)."""
    return _gather(state_dir)[0]


def _seams(rec: np.ndarray) -> list:
    bad = (rec["msc"] <= 0) | (rec["bid"] <= 0) | (rec["ask"] <= 0)
    idx = np.flatnonzero(bad)
    seams: list = []
    if len(idx):
        splits = np.flatnonzero(np.diff(idx) != 1) + 1
        for grp in np.split(idx, splits):
            a, b = int(grp[0]), int(grp[-1])
            gap = None
            if a > 0 and b + 1 < len(rec):
                gap = (int(rec["msc"][b + 1]) - int(rec["msc"][a - 1])) / 1000.0
            seams.append(Seam(start=a, count=b - a + 1, gap_sec=gap))
    return seams


def scan_state(state_dir: str) -> tuple:
    """(records AS THEY ARE, seams, torn-tail bytes summed over the files): the meter, it refuses nothing (the same contract as python_bridge.live.tape.scan). Seam indices are over the whole list."""
    rec, tails = _gather(state_dir)
    return rec, _seams(rec), sum(tails.values())


def load_state(state_dir: str, *, allow_seams: bool = False):
    """The tape of a state dir -> (DataFrame time/bid/ask, seams): python_bridge.live.tape.load over a list of files. REFUSES on a seam (unless allow_seams) and on a torn tail in ANY file."""
    import pandas as pd

    rec, tails = _gather(state_dir)
    if tails:
        raise TapeCorrupt("%s: torn tail in %s - the tape was being written when the host died (the size of a file is not a multiple of %d)"
                          % (state_dir, ", ".join("%s (%d bytes)" % (os.path.basename(p), n) for p, n in sorted(tails.items())), RECORD_BYTES))
    seams = _seams(rec)
    if seams and not allow_seams:
        lines = "\n  ".join(str(s) for s in seams)
        raise TapeCorrupt("%s: the tape carries %d seam(s), %d zero records in all:\n  %s\n"
                          "A host break: behind the zeros stands time that is not on the tape. Read it only with allow_seams=True and SAY that the run crosses the gap."
                          % (state_dir, len(seams), sum(s.count for s in seams), lines))
    keep = ~((rec["msc"] <= 0) | (rec["bid"] <= 0) | (rec["ask"] <= 0))
    rec = rec[keep]
    order = np.argsort(rec["msc"], kind="stable")
    rec = rec[order]
    df = pd.DataFrame({"time": pd.to_datetime(rec["msc"], unit="ms"), "bid": rec["bid"], "ask": rec["ask"]})
    return df, seams


def state_dir_of(path: str) -> str | None:
    """The state dir a `.../ticks.bin` path belongs to, or None when the path is not the active tape of a bot (a test fixture under another name stays a plain file for its caller)."""
    if os.path.basename(path) == ACTIVE_NAME:
        return os.path.dirname(os.path.abspath(path))
    return None
