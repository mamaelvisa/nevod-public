# -*- coding: utf-8 -*-
"""T-570: pack the FINISHED days of a live bot's tape, offline.

WHAT. The live driver (docs/patches/T570/) rotates ticks.bin by day: a finished day is a plain file tape/ticks_YYYYMMDD[_N].bin that nothing writes any more. A tape compresses to 16-20% with zlib
(measured 07.10 on 15 live tapes), so this tool turns every such file older than --min-age-hours into tape/ticks_YYYYMMDD[_N].bin.gz, VERIFIED (the archive is read back and compared with the
original byte for byte by SHA-256 before the original goes), and gives the archive the original's modification time (the driver's retention counts from it). It never touches ticks.bin, the active day.
The readers (scripts/tape_files.py) read both forms; a `.bin` and a `.bin.gz` of the same day count once and the `.bin` wins, so a run that dies between the archive and the removal costs nothing.

WHY OFFLINE. The bot's loop is single-threaded and a day of a tape (3.5 MB, the legacy file of the first rotation up to 135 MB) takes 0.1-2 s to compress: not a pause the trading loop should take.
A scheduled run once a day (the VPS: deploy/vps, T-550 phase 3; this machine: the operator's choice) does it between trades. The tool logs every run to logs/tape_pack.jsonl, which scripts/health_sweep.py
reads: once the tool has run, a pile of old plain days means the schedule died.

    python -X utf8 scripts/tape_pack.py                       # a DRY run over C:/MT5Live/bot_state*: what it would pack
    python -X utf8 scripts/tape_pack.py --apply [--min-age-hours 6] [--root R] [--state-dir D ...]
    python -X utf8 scripts/tape_pack.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_ROOT = "C:/MT5Live"
LOG = os.path.join(ROOT, "logs", "tape_pack.jsonl")
PLAIN = re.compile(r"^ticks_\d{8}(?:_\d+)?\.bin$")
CHUNK = 8 << 20


def _sha(fh) -> str:
    h = hashlib.sha256()
    while True:
        b = fh.read(CHUNK)
        if not b:
            return h.hexdigest()
        h.update(b)


def same_content(plain: str, archive: str) -> bool:
    """The archive decompresses to exactly the bytes of the original."""
    try:
        with open(plain, "rb") as a, gzip.open(archive, "rb") as b:
            return _sha(a) == _sha(b)
    except (OSError, EOFError, gzip.BadGzipFile):
        return False


def pack_one(plain: str, apply: bool) -> dict:
    """{'file', 'action', 'bytes_before', 'bytes_after', 'error'} for one finished day. Actions: packed, removed_original (an archive of it already existed and matches), would_pack, kept_original (the
    original could not be removed: a reader holds it, the next run finishes), error (verification failed: the original stays and nothing of the attempt is left)."""
    gz, tmp = plain + ".gz", plain + ".gz.tmp"
    st = os.stat(plain)
    out = {"file": plain, "action": "", "bytes_before": st.st_size, "bytes_after": 0, "error": ""}
    if os.path.exists(gz) and same_content(plain, gz):
        out["bytes_after"] = os.path.getsize(gz)
        out["action"] = "removed_original" if apply else "would_remove_original"
        if apply:
            try:
                os.remove(plain)
            except OSError as e:
                out["action"], out["error"] = "kept_original", str(e)
        return out
    if not apply:
        out["action"] = "would_pack"
        return out
    try:
        with open(plain, "rb") as src, open(tmp, "wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=6, mtime=0) as dst:
                shutil.copyfileobj(src, dst, CHUNK)
            raw.flush()
            os.fsync(raw.fileno())
        if not same_content(plain, tmp):
            raise OSError("the archive does not decompress to the original (hash mismatch)")
        os.replace(tmp, gz)
        os.utime(gz, (st.st_atime, st.st_mtime))
    except (OSError, EOFError) as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        out["action"], out["error"] = "error", "%s: %s" % (type(e).__name__, e)
        return out
    out["bytes_after"] = os.path.getsize(gz)
    out["action"] = "packed"
    try:
        os.remove(plain)
    except OSError as e:
        out["action"], out["error"] = "kept_original", str(e)
    return out


def eligible(state_dir: str, min_age_hours: float, now: float | None = None) -> list:
    now = time.time() if now is None else now
    d = os.path.join(state_dir, "tape")
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return []
    out = []
    for n in names:
        if PLAIN.match(n):
            p = os.path.join(d, n)
            try:
                if now - os.path.getmtime(p) >= min_age_hours * 3600.0:
                    out.append(p)
            except OSError:
                pass
    return out


def state_dirs(root: str = LIVE_ROOT) -> list:
    return sorted(p for p in glob.glob(os.path.join(root, "bot_state*")) if os.path.isdir(os.path.join(p, "tape")))


def run(dirs: list, apply: bool, min_age_hours: float, now: float | None = None) -> dict:
    rows = []
    for sd in dirs:
        for p in eligible(sd, min_age_hours, now):
            rows.append(pack_one(p, apply))
    return {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "apply": apply, "dirs": len(dirs), "files": len(rows), "bytes_before": sum(r["bytes_before"] for r in rows),
            "bytes_after": sum(r["bytes_after"] for r in rows), "errors": [r for r in rows if r["action"] in ("error", "kept_original")], "rows": rows}


def write_log(summary: dict, path: str = LOG) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    slim = {k: v for k, v in summary.items() if k != "rows"}
    with io.open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(slim, ensure_ascii=False) + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=LIVE_ROOT)
    ap.add_argument("--state-dir", action="append", default=[], help="a state folder (repeatable); default: every bot_state* under --root that has tape/")
    ap.add_argument("--min-age-hours", type=float, default=6.0, help="a file younger than this is left alone (default 6)")
    ap.add_argument("--apply", action="store_true", help="pack (default: a dry run)")
    ap.add_argument("--no-log", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    dirs = a.state_dir or state_dirs(a.root)
    s = run(dirs, a.apply, a.min_age_hours)
    for r in s["rows"]:
        print("%-16s %s  %d -> %d bytes%s" % (r["action"], r["file"], r["bytes_before"], r["bytes_after"], ("  ERROR: " + r["error"]) if r["error"] else ""))
    ratio = (100.0 * s["bytes_after"] / s["bytes_before"]) if s["bytes_before"] and s["bytes_after"] else 0.0
    print("tape_pack: %d state folder(s), %d file(s), %.1f MB -> %.1f MB (%.0f%%), %d problem(s)%s" % (
        s["dirs"], s["files"], s["bytes_before"] / 1e6, s["bytes_after"] / 1e6, ratio, len(s["errors"]), "" if a.apply else "  [DRY RUN: nothing changed, --apply packs]"))
    if a.apply and not a.no_log:
        write_log(s)
    return 1 if s["errors"] else 0


def self_test() -> int:
    import struct
    import tempfile
    bad = 0

    def check(cond, what):
        nonlocal bad
        if not cond:
            bad += 1
            print("FAIL:", what)

    def day(path, n=300, seed=0, torn=0):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            for k in range(n):
                f.write(struct.pack("<qdd", 1_791_000_000_000 + seed * 86_400_000 + k * 1000, 1.1 + k * 1e-6, 1.1002 + k * 1e-6))
            f.write(b"\x01" * torn)

    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import tape_files as TF
    old = time.time() - 48 * 3600.0
    with tempfile.TemporaryDirectory() as td:
        sd = os.path.join(td, "bot_state_x")
        a, b = os.path.join(sd, "tape", "ticks_20261001.bin"), os.path.join(sd, "tape", "ticks_20261002.bin")
        day(a, seed=0)
        day(b, seed=1, torn=5)                                              # a torn tail packs byte for byte like anything else
        day(os.path.join(sd, "ticks.bin"), seed=2)
        for p in (a, b):
            os.utime(p, (old, old))
        before = TF.records(sd).copy()
        bytes_a, bytes_b = open(a, "rb").read(), open(b, "rb").read()
        s = run([sd], apply=False, min_age_hours=6, now=None)
        check(s["files"] == 2 and all(r["action"] == "would_pack" for r in s["rows"]) and os.path.exists(a) and not os.path.exists(a + ".gz"), "a dry run changes nothing and names both files")
        s = run([sd], apply=True, min_age_hours=6)
        check([r["action"] for r in s["rows"]] == ["packed", "packed"] and not s["errors"], "both finished days are packed: %r" % [r["action"] for r in s["rows"]])
        check(not os.path.exists(a) and not os.path.exists(b) and os.path.exists(a + ".gz") and os.path.exists(b + ".gz"), "the originals are gone and the archives are there")
        check(abs(os.path.getmtime(a + ".gz") - old) < 2.0, "the archive carries the original's modification time (the driver's retention counts from it)")
        with gzip.open(a + ".gz", "rb") as fh:
            check(fh.read() == bytes_a, "the archive decompresses to the original bytes")
        with gzip.open(b + ".gz", "rb") as fh:
            check(fh.read() == bytes_b, "a torn tail survives packing byte for byte")
        check(os.path.getsize(a + ".gz") < len(bytes_a), "it is smaller")
        after = TF.records(sd)
        check(len(after) == len(before) and bool((after == before).all()), "the reader sees the same records before and after")
        check(os.path.exists(os.path.join(sd, "ticks.bin")), "the active ticks.bin is never touched")
        s2 = run([sd], apply=True, min_age_hours=6)
        check(s2["files"] == 0, "a second run finds nothing to pack")
        # a young file is left alone
        young = os.path.join(sd, "tape", "ticks_20261003.bin")
        day(young, seed=3)
        s3 = run([sd], apply=True, min_age_hours=6)
        check(s3["files"] == 0 and os.path.exists(young), "a file younger than --min-age-hours is left alone")
        os.utime(young, (old, old))
        # a run that died after the archive and before the removal: the original and a MATCHING archive -> only the original goes
        with gzip.open(young + ".gz", "wb") as fh:
            fh.write(open(young, "rb").read())
        s4 = run([sd], apply=True, min_age_hours=6)
        check([r["action"] for r in s4["rows"]] == ["removed_original"] and not os.path.exists(young) and os.path.exists(young + ".gz"), "a matching archive next to its original: the original goes")
        # a BAD archive next to its original: re-packed from the original, the bad one never trusted
        two = os.path.join(sd, "tape", "ticks_20261004.bin")
        day(two, seed=4)
        os.utime(two, (old, old))
        with open(two + ".gz", "wb") as fh:
            fh.write(b"not a gzip file")
        s5 = run([sd], apply=True, min_age_hours=6)
        check([r["action"] for r in s5["rows"]] == ["packed"] and os.path.exists(two + ".gz") and not os.path.exists(two), "a corrupt archive is replaced by a fresh one made from the original")
        with gzip.open(two + ".gz", "rb") as fh:
            check(len(fh.read()) == 300 * 24, "the replacement is complete")
        # a leftover .tmp of a dead run is not a day file and does not stop the next one
        three = os.path.join(sd, "tape", "ticks_20261005.bin")
        day(three, seed=5)
        os.utime(three, (old, old))
        open(three + ".gz.tmp", "wb").write(b"half")
        s6 = run([sd], apply=True, min_age_hours=6)
        check([r["action"] for r in s6["rows"]] == ["packed"] and not os.path.exists(three + ".gz.tmp"), "a half-written .tmp is overwritten and gone")
        # an original that cannot be removed (a reader holds it on Windows): both stay, the reader counts the day once, the next run finishes
        four = os.path.join(sd, "tape", "ticks_20261006.bin")
        day(four, seed=6)
        os.utime(four, (old, old))
        real_remove = os.remove

        def locked(p):
            if p == four:
                raise PermissionError(13, "in use")
            return real_remove(p)
        os.remove = locked
        try:
            s7 = run([sd], apply=True, min_age_hours=6)
        finally:
            os.remove = real_remove
        check([r["action"] for r in s7["rows"]] == ["kept_original"] and s7["errors"] and os.path.exists(four) and os.path.exists(four + ".gz"), "a locked original stays next to its archive and is reported")
        check(sum(1 for p in TF.day_files(sd) if p.startswith(four[:-4])) == 1, "the reader counts a day with both forms once")
        s8 = run([sd], apply=True, min_age_hours=6)
        check([r["action"] for r in s8["rows"]] == ["removed_original"] and not os.path.exists(four), "the next run removes the original")
        # the log line
        lg = os.path.join(td, "logs", "tape_pack.jsonl")
        write_log(s, lg)
        rec = json.loads(open(lg, encoding="utf-8").read().splitlines()[-1])
        check(rec["files"] == 2 and "rows" not in rec and rec["apply"] is True, "the run is logged without the per-file rows")
        check(state_dirs(td) == [sd], "state_dirs finds the folder that has tape/")
    print("tape_pack self-test: %s" % ("OK" if not bad else "%d FAILED" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
