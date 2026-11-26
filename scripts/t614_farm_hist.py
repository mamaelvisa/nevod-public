# -*- coding: utf-8 -*-
# table:ok - a parity table of document pairs (farm against local), no lever verdict
"""T-614: THE FARM PATH FOR THE HISTORY ERAS - the same documents scripts/t485_reserve.run_history writes, produced on the farm, proven bit-identical first.

WHY.  Every run on the 2010-2022 Dukascopy eras was LOCAL (t485_reserve.run_history has no farm path): about 4.5 minutes a run, one heavy driver at a time, while the farm (FARMNODE, 120 cores,
188 GB) stood idle.  This script ships the history tapes of the seven pairs to a SEPARATE farm cache, runs the SAME function (scripts/run_fixed_pass.run_fixed_pass, the arguments of
run_history word for word) on a code tree hashed against this machine's WORKING TREE (the bytes on disk, not the HEAD blobs), turns the farm result into a document with the SAME builders (t354_short_ladder.leg_of, t485_reserve.min_leg,
sides_of, cycles_raw) and compares it with the local document of the same (pair, era, candidate) bit for bit.  A farm number and a local number never share a table without that proof.

DEFINITIONS (fixed before any result was read).
  era      early = 2010-05-20..2014-12-01, mid = 2015-01-20..2022-05-01 (the windows of logs/t485_hist/pool); the run reads the tape to the end + 21 days of grace (t470_history.GRACE_DAYS).
  triple   (pair, era, candidate) that already has a local document: the candidate is the document's own arm, config_patch, static flag and driver (interleaved or per_side).
  tapes    per run the covering tick window of the pair and of its conversion pair (tick_cache._find_covering_window, the choice the engine makes), its .quality.json, the H1 rates
           file (_find_covering_rate_window) and pip_sizes.json; shipped one pair at a time in one tar stream of 4 MiB blocks, sha256 of every file compared with the local one.
  document the dict run_history writes (DOC_KEYS, checked against the source of run_history by the self-test); the file name carries a farm marker:
           logs/t614_farm_pool/<sub>/<SYM>[_<arm>]_<d0>_<d1>.farm.json.gz, gzip JSON like the local one (the farm marker is the name, a .meta.json sidecar holds host, versions and timings).
  BIT-IDENTICAL = the canonical JSON (sorted keys, repr floats) of every compared section is the same string: ticks, stop_out, cycles_n, riskoff_stats, cycles_raw, leg, leg_min, sides, plus the
           identity fields; seconds and peak_memory_mb are the machine's own and are only reported.  The first differing cycle is named by index with both cycles.
  fleet    the number of history workers that fit the farm: floor((MemAvailable - 20 GB for the system) / price of one worker), the price taken from the peak of a MEASURED job of the same window size.

COMMANDS.
    python -X utf8 scripts/t614_farm_hist.py --self-test
    python -X utf8 scripts/t614_farm_hist.py --tapes [AUDCAD,EURCAD,...]      # copy and verify the tapes of the pairs (default: all seven)
    python -X utf8 scripts/t614_farm_hist.py --parity                         # the judged mini-run: the parity triples; writes docs/reports/T614_parity.txt
    python -X utf8 scripts/t614_farm_hist.py --run PLAN.json [--max-workers 6] [--wait]   # a list of {sym, era, arm, config_patch, static, interleaved, sub}: queue, admission by memory, resume by key
    python -X utf8 scripts/t614_farm_hist.py --status [--collect]             # the farm queue; --collect pulls finished results and writes their documents

    python -X utf8 scripts/t614_farm_hist.py --check-code                     # local tree digest against the farm's and against the parity report; exit 1 on any difference

USAGE NOTE FOR A LAB DRIVER (added 19.10.2026, T-614).
  1. Submit.  Write a PLAN.json: a list of jobs {"sym": "AUDCAD", "era": "early"|"mid"|"YYYY-MM-DD..YYYY-MM-DD", "arm": "q70_ab12cd34", "config_patch": {...}, "static": false,
     "interleaved": false, "sub": "pool"} (sub = the sub-directory of logs/t485_hist the local twin of the document would live in: pool, static, t514, t601b, ...; swap defaults to "on").
     The champion card is the one t485_reserve.champion_ref(sym) names.  An arm and its config_patch come together (arm without a patch is refused); "static": true adds use_adx_gate=False
     and the arm name "static" exactly as run_history does.  A run changed IN PROCESS (the T-601 d1/d2 lot tables) cannot be submitted: a config_patch does not carry it.
     Run `--run PLAN.json --max-workers N --wait`: the driver resumes by key (a document already written under logs/t614_farm_pool is skipped), checks that the tapes of every job are
     verified in logs/t614_tapes_manifest.json (else it refuses: run --tapes first), ships the code tree if it differs, the card, the job files, and starts the memory-admission
     scheduler on the farm.  Without --wait it returns at once; poll with --status and pull with --status --collect.
  2. Where the documents land.  logs/t614_farm_pool/<sub>/<SYM>[_<arm>]_<d0>_<d1>.farm.json.gz with a .meta.json sidecar (host, versions, timings, the tape files the farm resolved);
     the raw farm results (pickles) are kept in logs/t614_farm_raw.  The keys and their order are those of run_history's document (DOC_KEYS); only the name carries the farm marker.
  3. Fleet.  Admission is by free memory on the farm, not by cores: a job starts when MemAvailable, less the growth the running jobs are still owed, less its own price, leaves 20 GB for
     the system; one start per 45 s.  Measured farm peaks (ru_maxrss): an early window (4.5 years) 10.2-13.0 GB by pair (USDJPY 10.9, AUDCAD 10.2-10.3, NZDCHF 13.0), a mid window (7.3 years)
     22.2-23.8 GB.  A plan job that names no est_mb is priced by default_est_mb at the LARGEST measured peak of its window size x 1.15: 14964 MB early, 27369 MB mid.  On 183 GB with the 20 GB
     reserve that is 10 early workers or 5 mid workers (the 13 of the first parity report holds only at a 12.5 GB price, which is under the NZDCHF peak).  A MIXED fleet is priced by the
     dearest job, so size it as 5 when any mid job is in the plan.  --max-workers caps it lower still.  Without a default the scheduler prices every job at 25000 MB and an early fleet is 6
     (the queue proof of 19.10 ran before the default existed and priced both of its jobs at 25000 MB).
  4. After a farm reboot.  The scheduler is a detached process and does not survive it; jobs/ and out/ do.  Run --check-code first, then `--run PLAN.json --wait` again: documents
     already collected are skipped locally, the farm skips every job that has a result or a failure record, and a restarted scheduler picks the rest up.  A job that FAILED leaves
     out/<key>.failed.json (rc 1, error, trace); --run moves such a record aside (.old) before it ships the job again, so a stale failure cannot answer for a new attempt.
  5. When a farm document and a local one may share a table.  Only if the parity proof in docs/reports/T614_parity.txt covers the code that ran: `--check-code` compares the tree digest
     of this working tree (python_bridge/**, scripts/run_fixed_pass.py, scripts/t614_farm_worker.py) with the farm copy's and with the digest the report records; any difference means the
     proof does not cover the code and the parity must be re-run (--parity) before the farm documents are put next to local ones.  The parity covers USDJPY and AUDCAD (six triples and a
     negative control); the queue proof of 19.10 (docs/reports/T614_queue_proof.txt) adds AUDCAD and NZDCHF early-era arms through --run.  A pair, a driver or an era outside those
     is not covered by the proof: put one local twin of it through --run first.

Nothing in python_bridge or in an existing script is edited.  The farm side is scripts/t614_farm_worker.py (shipped to /home/worker/t614 together with a hash-verified copy of python_bridge;
the production tree /home/worker/setka is read and never written).  Tapes go to /data2/tick_cache_hist (a NEW directory; /data/tick_cache, a link to /data2/tick_cache, is not touched).

Provenance: written 18.10.2026 night session, task T-614 (builder brief of the duty session).
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import pickle
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t614_farm_worker as W                                   # noqa: E402  (the pure functions are shared; the farm runs the same file)

FARM_HOST = "worker@192.0.2.40"
FARM_ROOT = "/home/worker/t614"
FARM_CACHE = "/data2/tick_cache_hist"
FARM_PY = "/home/worker/setka/venv/bin/python3"
MIN_FREE_GB = 30.0                                              # the farm keeps at least this much free on the volume of the tapes
BLOCK = 4 << 20                                                 # a tar stream goes to ssh in blocks of 4 MiB (nevod-ssh-per-call-cost)
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
PAIRS = ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY")
GRACE_DAYS = 21                                                 # = t470_history.GRACE_DAYS
BARS_LOOKBACK = 400                                             # run_one_trial: lookback_bars
HIST_DEPOSIT = 1.0e7                                            # = t485_reserve.HIST_DEPOSIT
HIST_DIR = os.path.join(ROOT, "logs", "t485_hist")
POOL_DIR = os.path.join(ROOT, "logs", "t614_farm_pool")
RAW_DIR = os.path.join(ROOT, "logs", "t614_farm_raw")
MANIFEST = os.path.join(ROOT, "logs", "t614_tapes_manifest.json")
REPORT = os.path.join(ROOT, "docs", "reports", "T614_parity.txt")
PROV = "ПРОИСХОЖДЕНИЕ"                                          # the word the T-612 report opens its second line with
#: the keys of the document run_history writes, in its order (the self-test reads them back from the source of run_history)
DOC_KEYS = ("symbol", "window", "catalog", "run_id", "deposit", "arm", "config_patch", "swap", "static", "driver", "stop_out", "ticks", "seconds",
            "peak_memory_mb", "cycles_n", "leg", "leg_min", "sides", "cycles_raw", "riskoff_stats")
#: compared sections: the data (hard) and the identity fields; the soft keys are absent from documents older than T-582 / T-594
HARD = ("ticks", "stop_out", "cycles_n", "riskoff_stats", "cycles_raw", "leg", "leg_min", "sides", "symbol", "window", "catalog", "run_id", "deposit", "arm", "config_patch")
SOFT = ("swap", "static", "driver")
MACHINE = ("seconds", "peak_memory_mb")
#: keys of a sidecar that record an in-process change of the run (scripts/t601_arms.py d1/d2: the knee tables swapped into the engine, what the injector served)
INJECTION_KEYS = ("tables", "engines", "fell", "lot_served")
#: the parity triples: documents that already exist locally (relative to logs/t485_hist) and why each is there
PARITY = (
    ("A", "pool/USDJPY_f_0bb69b8f_2010-05-20_2014-12-01.json.gz", "adaptive fresh candidate (pool), written 04.10 - before three core windows", True),
    ("B", "t514/USDJPY_noopI_2010-05-20_2014-12-01.json.gz", "interleaved driver (no-op patch), written 13.10", True),
    ("C", "static/USDJPY_f_0bb69b8f_2010-05-20_2014-12-01.json.gz", "static twin of the same candidate, written 14.10", True),
    ("E", "t601b/USDJPY_b1_f_7b0f1c6d_2015-01-20_2022-05-01.json.gz", "CONTROL FOR CODE DRIFT: static, a patch-only arm, a MID era window (7.3 years), written 18.10 21:12 - after the core window of 18.10 13:04", True),
    ("F", "pool/AUDCAD_w13_048f0068_2010-05-20_2014-12-01.json.gz", "CONTROL FOR CODE DRIFT: adaptive, patch arm (step x1.3), another pair and a conversion pair, written 18.10 21:28", True),
    ("G", "pool/AUDCAD_q70_048f0068_2015-01-20_2022-05-01.json.gz", "CONTROL FOR CODE DRIFT AND SIZING: adaptive, a MID era window of 208 million ticks (the heaviest corpus window), written 18.10 21:46", True),
    ("D", "t601/USDJPY_d1_f_468ccca8_2010-05-20_2014-12-01.json.gz", "NEGATIVE CONTROL, not a triple: this document was made with a lot table injected in process (the sidecar .t601.json), which no config_patch carries", False),
)


def say(msg):
    print("%s %s" % (time.strftime("%H:%M:%S"), msg))
    sys.stdout.flush()


# ============================================================================== pure helpers

canon = W.canon


def digest(x) -> str:
    return hashlib.sha256(canon(x).encode("utf-8")).hexdigest()


def doc_stem(sym, arm, d0, d1) -> str:
    """The name of a run document without the directory and the suffix, as t485_reserve.hist_path spells it."""
    return "%s_%s_%s_%s" % (sym, arm, d0, d1) if arm else "%s_%s_%s" % (sym, d0, d1)


def farm_doc_path(sub, sym, arm, d0, d1, base=POOL_DIR) -> str:
    return os.path.join(base, sub or "pool", doc_stem(sym, arm, d0, d1) + ".farm.json.gz")


def era_window(era):
    if era in ERAS:
        return ERAS[era]
    d0, _, d1 = str(era).partition("..")
    dt.date.fromisoformat(d0)
    dt.date.fromisoformat(d1)
    return d0, d1


def first_diff_index(a, b):
    """Index of the first element where two lists differ (canonical JSON of each element), or None when equal; a longer list differs at the length of the shorter."""
    n = min(len(a), len(b))
    for i in range(n):
        if canon(a[i]) != canon(b[i]):
            return i
    return None if len(a) == len(b) else n


def compare_docs(local: dict, farm: dict) -> dict:
    """Section by section: {name: {"equal": bool, "local": sha, "farm": sha}} over HARD (+ SOFT where both documents carry the key) and the verdict.
    Also the first differing cycle (cycles_raw index with both cycles), the first differing hour of the summed curve, and the machine's own numbers."""
    secs = {}
    for k in HARD:
        a, b = local.get(k), farm.get(k)
        secs[k] = {"equal": canon(a) == canon(b), "local": digest(a)[:12], "farm": digest(b)[:12]}
    for k in SOFT:
        if k in local:
            a, b = local.get(k), farm.get(k)
            secs[k] = {"equal": canon(a) == canon(b), "local": digest(a)[:12], "farm": digest(b)[:12]}
    skip = set(MACHINE) | {k for k in SOFT if k not in local}
    whole = lambda d: digest({k: v for k, v in d.items() if k not in skip})       # noqa: E731
    out = {"sections": secs, "whole": {"equal": whole(local) == whole(farm), "local": whole(local)[:12], "farm": whole(farm)[:12]},
           "soft_absent_locally": [k for k in SOFT if k not in local],
           "machine": {k: (local.get(k), farm.get(k)) for k in MACHINE}}
    ca, cb = local.get("cycles_raw") or [], farm.get("cycles_raw") or []
    i = first_diff_index(ca, cb)
    out["first_cycle"] = None if i is None else {"index": i, "local": ca[i] if i < len(ca) else None, "farm": cb[i] if i < len(cb) else None}
    ha, hb = (local.get("leg") or {}).get("hours") or [], (farm.get("leg") or {}).get("hours") or []
    j = first_diff_index(ha, hb)
    out["first_hour"] = None if j is None else {"index": j, "local": ha[j] if j < len(ha) else None, "farm": hb[j] if j < len(hb) else None}
    out["identical"] = all(v["equal"] for v in secs.values()) and out["whole"]["equal"]
    out["n_cycles"] = (len(ca), len(cb))
    return out


def tree_digest(hashes: dict) -> str:
    return hashlib.sha256("".join("%s  %s\n" % (h, p) for p, h in sorted(hashes.items())).encode("utf-8")).hexdigest()


def diff_trees(local: dict, farm: dict) -> dict:
    """{'missing': on the farm, 'extra': only on the farm, 'different': both with other bytes} between two {relative path: sha256} maps."""
    return {"missing": sorted(set(local) - set(farm)), "extra": sorted(set(farm) - set(local)),
            "different": sorted(p for p in local if p in farm and local[p] != farm[p])}


def parse_sha_lines(text: str) -> dict:
    """{path: sha256} from `sha256sum` output lines ('<hash>  <path>'); anything else is ignored."""
    out = {}
    for ln in text.splitlines():
        parts = ln.split("  ", 1)
        if len(parts) == 2 and len(parts[0]) == 64 and all(c in "0123456789abcdef" for c in parts[0]):
            out[parts[1].strip()] = parts[0]
    return out


def parse_verify(text: str, rels) -> dict:
    """{rel: ok} from `sha256sum -c` output: a rel is OK when the check ran (RC line present), it is named by no FAILED / No such file line, and RC is 0."""
    bad = set()
    rc = None
    for ln in text.splitlines():
        ln = ln.strip()
        if ln.startswith("RC="):
            rc = ln[3:]
            continue
        if ln.endswith(": FAILED") or ln.endswith("No such file or directory") or ln.endswith("FAILED open or read"):
            body = ln[len("sha256sum: "):] if ln.startswith("sha256sum: ") else ln
            bad.add(body.rsplit(": ", 1)[0].strip())
    ran = rc is not None
    return {r: (ran and r not in bad and (rc == "0" or bool(bad))) for r in rels}


def cr_free(script: str) -> str:
    return script.replace("\r\n", "\n").replace("\r", "\n")


# ============================================================================== the inputs a run reads (local resolution = the engine's own)

def local_cache():
    import t470_history as H
    return H.CACHE


def conv_of(sym):
    import t470_history as H
    return H.conv_pair(sym)


def card_timeframe(sym, card_config, patch=None):
    """(timeframe, minutes) of the run's config as run_one_trial builds it."""
    import dataclasses
    from python_bridge.config import SupervisorConfig
    from python_bridge.precompute_backtest_overrides import _TF_MINUTES
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    cfg = SupervisorConfig(symbol=sym, **{k: v for k, v in dict(card_config, **(patch or {})).items() if k in names and k != "symbol"})
    return cfg.timeframe, _TF_MINUTES[cfg.timeframe]


def needed_files(sym, d0, d1, cache, conv, timeframe="H1", tf_minutes=60, grace=GRACE_DAYS) -> list:
    """The cache files one run of (sym, d0..d1) reads, resolved with the cache's OWN functions in the order run_one_trial calls them:
    the cache-edge clamp of the grace tail (symbol, then conversion pair), the tick window of the symbol and of the conversion pair
    (the exact window when it exists, else the smallest covering one), their quality reports, the rates file of the config's timeframe
    (the exact name when it exists, else the smallest covering one) and, when the cache holds one, the M1 rates of the candle filter.
    [{'rel', 'path', 'kind', 'bytes'}], deduplicated, pip_sizes.json last."""
    from python_bridge import tick_cache as TC
    date_from = dt.datetime.strptime(d0, "%Y-%m-%d")
    date_to = dt.datetime.strptime(d1, "%Y-%m-%d")
    fetch_to = date_to + dt.timedelta(days=grace) if grace > 0 else date_to
    if grace > 0:
        for x in (sym, conv):
            if not x:
                continue
            edge = TC.cache_edge(x, date_from, cache_dir=cache)
            if edge is not None and date_to <= edge < fetch_to:
                fetch_to = edge
    out, seen = [], set()

    def add(path, kind):
        if path is None:
            raise FileNotFoundError("no %s for %s %s..%s in %s" % (kind, sym, d0, d1, cache))
        if path not in seen:
            seen.add(path)
            out.append({"rel": os.path.basename(path), "path": path, "kind": kind, "bytes": os.path.getsize(path)})

    for x in (sym, conv):
        if not x:
            continue
        exact = TC._cache_path(x, date_from, fetch_to, cache)
        path = exact if (os.path.exists(exact) and TC._parquet_ok(exact)) else TC._find_covering_window(x, date_from, fetch_to, cache)
        add(path, "ticks")
        add(path + ".quality.json" if os.path.exists(path + ".quality.json") else None, "quality")
    lookback = date_from - dt.timedelta(minutes=tf_minutes * BARS_LOOKBACK)
    exact = TC._rate_cache_path(sym, timeframe, lookback, fetch_to, cache)
    add(exact if (os.path.exists(exact) and TC._parquet_ok(exact)) else TC._find_covering_rate_window(sym, timeframe, lookback, fetch_to, cache), "rates")
    exact1 = TC._rate_cache_path(sym, "M1", date_from, fetch_to, cache)
    m1 = exact1 if (os.path.exists(exact1) and TC._parquet_ok(exact1)) else TC._find_covering_rate_window(sym, "M1", date_from, fetch_to, cache)
    if m1 is not None:
        add(m1, "rates_m1")
    pip = os.path.join(cache, "pip_sizes.json")
    add(pip if os.path.exists(pip) else None, "meta")
    return out


def card_of(catalog, run_id):
    """The champion card exactly as run_history reads it: RunCatalog.get_document; plus the file that holds it and the canonical digest of the document."""
    from python_bridge.catalog import cardfile
    from python_bridge.catalog.store import RunCatalog
    cat = RunCatalog(os.path.join(ROOT, "run_catalog", catalog))
    try:
        doc = cat.get_document(run_id)
        path = cardfile.resolve(cat._current_file_path(run_id))
        if not os.path.exists(path):
            path = cardfile.resolve(os.path.join(cat.root_dir, cardfile.plain_name(os.path.basename(path))))
    finally:
        cat.close()
    return {"doc": doc, "path": path, "name": os.path.basename(path), "sha": W.card_digest(doc)}


def spec_path(sym):
    return os.path.join(ROOT, "tick_cache", sym, "spec.json")


# ============================================================================== the farm behind one small interface

class _Hashing:
    def __init__(self, f):
        self.f, self.h, self.n = f, hashlib.sha256(), 0

    def read(self, size=-1):
        b = self.f.read(size)
        self.h.update(b)
        self.n += len(b)
        return b


class _BlockSink:
    """tarfile writes records of 10 KB; a Windows pipe write per record costs a context switch each (7 MB/s measured 17.10), so they go out in blocks."""

    def __init__(self, out, block=BLOCK):
        self.out, self.block, self.buf = out, block, bytearray()

    def write(self, b):
        self.buf += b
        if len(self.buf) >= self.block:
            self.flush()
        return len(b)

    def flush(self):
        if self.buf:
            self.out.write(bytes(self.buf))
            self.buf = bytearray()

    def close(self):
        self.flush()
        try:
            self.out.close()
        except OSError:
            pass


def ssh_base() -> list:
    d = os.path.join(os.path.expanduser("~"), ".ssh")
    return [shutil.which("ssh") or "ssh", "-i", os.path.join(d, "id_rsa"), "-o", "UserKnownHostsFile=" + os.path.join(d, "known_hosts"),
            "-o", "ConnectTimeout=30", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", FARM_HOST]


class SshFarm:
    """Every stage costs a FIXED number of ssh connections (a connection takes 15-22 s under load), never one per file."""

    def __init__(self, root=FARM_ROOT, cache=FARM_CACHE):
        self.root, self.cache = root, cache

    def run(self, script, timeout=600):
        r = subprocess.run(ssh_base() + ["bash -s"], input=cr_free(script).encode("utf-8"), capture_output=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")

    def free_bytes(self, path):
        rc, out = self.run("df -B1 --output=avail %s | tail -n 1" % shlex.quote(path))
        try:
            return int(out.strip().split()[-1])
        except (ValueError, IndexError):
            return 0

    def put_files(self, dest, entries):
        """entries [(local path, relative name)] -> {rel: sha256 of the bytes sent}; one ssh, one tar stream."""
        p = subprocess.Popen(ssh_base() + ["mkdir -p %s && tar -xf - -C %s" % (shlex.quote(dest), shlex.quote(dest))], stdin=subprocess.PIPE)
        sink = _BlockSink(p.stdin)
        tf = tarfile.open(fileobj=sink, mode="w|", format=tarfile.GNU_FORMAT)
        hashes = {}
        try:
            for path, rel in entries:
                with open(path, "rb") as fh:
                    st = os.fstat(fh.fileno())
                    ti = tarfile.TarInfo(rel)
                    ti.size, ti.mtime, ti.mode = st.st_size, st.st_mtime, 0o644
                    hr = _Hashing(fh)
                    tf.addfile(ti, hr)
                    hashes[rel] = hr.h.hexdigest()
        finally:
            tf.close()
            sink.close()
            rc = p.wait()
        if rc != 0:
            raise RuntimeError("the receiving tar ended with rc=%s" % rc)
        return hashes

    def sizes(self, dest, rels):
        rc, out = self.run("cd %s 2>/dev/null && stat -c '%%s %%n' -- %s 2>/dev/null\n" % (shlex.quote(dest), " ".join(shlex.quote(r) for r in rels)) if rels else "true\n")
        res = {}
        for ln in out.splitlines():
            n, _, name = ln.partition(" ")
            if n.isdigit() and name:
                res[name.strip()] = int(n)
        return res

    def verify(self, dest, hashes, timeout=3600):
        """{rel: ok}: sha256sum -c on the farm over the hashes of the bytes that were sent."""
        text = "".join("%s  %s\n" % (h, r) for r, h in sorted(hashes.items()))
        rc, out = self.run("cd %s || exit 9\nsha256sum -c --quiet - <<'T614_EOF' 2>&1\n%sT614_EOF\necho RC=$?\n" % (shlex.quote(dest), text), timeout)
        return parse_verify(out, hashes)

    def hashes(self, dest, rels=None, find=None, timeout=900):
        """{rel: sha256} of files on the farm: the listed ones, or whatever `find` (a find expression below dest) lists."""
        if rels is not None:
            body = "cd %s 2>/dev/null && sha256sum -- %s 2>/dev/null\n" % (shlex.quote(dest), " ".join(shlex.quote(r) for r in rels))
        else:
            body = "cd %s 2>/dev/null && find %s | sort | xargs -r sha256sum 2>/dev/null\n" % (shlex.quote(dest), find)
        rc, out = self.run(body, timeout)
        return parse_sha_lines(out)

    def get_files(self, src, names, dst_dir):
        """Pull files out of one farm directory in ONE tar stream into a local directory; returns the names that arrived."""
        os.makedirs(dst_dir, exist_ok=True)
        p = subprocess.Popen(ssh_base() + ["tar -cf - -C %s -- %s" % (shlex.quote(src), " ".join(shlex.quote(n) for n in names))], stdout=subprocess.PIPE)
        got = []
        try:
            with tarfile.open(fileobj=p.stdout, mode="r|") as tf:
                for m in tf:
                    if not m.isfile():
                        continue
                    f = tf.extractfile(m)
                    tmp = os.path.join(dst_dir, os.path.basename(m.name) + ".part")
                    with open(tmp, "wb") as out:
                        shutil.copyfileobj(f, out, 1 << 20)
                    os.replace(tmp, os.path.join(dst_dir, os.path.basename(m.name)))
                    got.append(os.path.basename(m.name))
        finally:
            p.stdout.close()
            p.wait()
        return got


class LocalFarm:
    """A fake farm for the self-test: farm paths live under `base`.  `corrupt` names files whose copy is damaged after the transfer."""

    def __init__(self, base, free=10 ** 13):
        self.base, self._free, self.corrupt, self.calls = base, free, set(), []
        self.root, self.cache = "/r", "/c"

    def p(self, path):
        return os.path.join(self.base, path.lstrip("/"))

    def run(self, script, timeout=0):
        self.calls.append(script)
        return 0, ""

    def free_bytes(self, path):
        return self._free

    def put_files(self, dest, entries):
        os.makedirs(self.p(dest), exist_ok=True)
        hashes = {}
        for path, rel in entries:
            h = hashlib.sha256()
            with open(path, "rb") as fh, open(os.path.join(self.p(dest), rel), "wb") as out:
                for chunk in iter(lambda: fh.read(1 << 16), b""):
                    h.update(chunk)
                    out.write(chunk)
            hashes[rel] = h.hexdigest()
            if rel in self.corrupt:
                with open(os.path.join(self.p(dest), rel), "ab") as out:
                    out.write(b"X")
        return hashes

    def sizes(self, dest, rels):
        return {r: os.path.getsize(os.path.join(self.p(dest), r)) for r in rels if os.path.exists(os.path.join(self.p(dest), r))}

    def verify(self, dest, hashes, timeout=0):
        res = {}
        for r, h in hashes.items():
            fp = os.path.join(self.p(dest), r)
            res[r] = os.path.exists(fp) and hashlib.sha256(open(fp, "rb").read()).hexdigest() == h
        return res


# ============================================================================== tapes

def load_manifest(path=MANIFEST):
    try:
        with io.open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"files": {}, "batches": []}


def save_manifest(man, path=MANIFEST):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=True, indent=1)
    os.replace(tmp, path)


def transfer_batch(farm, entries, dest, man, label, out=say, min_free_gb=MIN_FREE_GB, man_path=MANIFEST):
    """Send the files of one batch that the farm does not hold VERIFIED, in one stream, and verify each by sha256 on the farm.
    entries [{'path','rel','bytes'}].  A file is skipped only when the manifest says verified for the same local size and mtime AND the farm still has the same size.
    Returns {'sent', 'skipped', 'bad', 'bytes', 'seconds'}; the manifest is saved either way."""
    have = farm.sizes(dest, [e["rel"] for e in entries])
    todo, skipped = [], []
    for e in entries:
        st = os.stat(e["path"])
        m = man["files"].get(e["rel"])
        if m and m.get("verified") and m.get("bytes") == st.st_size and m.get("mtime") == st.st_mtime and have.get(e["rel"]) == st.st_size:
            skipped.append(e["rel"])
        else:
            todo.append(e)
    need = sum(e["bytes"] for e in todo)
    free = farm.free_bytes(os.path.dirname(dest.rstrip("/")) or "/")
    if todo and (free - need < min_free_gb * 1e9 or free < need * 1.1):
        raise SystemExit("the farm volume of %s has %.1f GB free for %.1f GB of tapes: the farm keeps at least %.0f GB free (refusing)" % (dest, free / 1e9, need / 1e9, min_free_gb))
    res = {"sent": [], "skipped": skipped, "bad": [], "bytes": need, "seconds": 0.0}
    if not todo:
        out("%s: all %d files already verified on the farm" % (label, len(entries)))
        return res
    t0 = time.time()
    hashes = farm.put_files(dest, [(e["path"], e["rel"]) for e in todo])
    t_send = time.time() - t0
    ok = farm.verify(dest, hashes)
    res["seconds"] = time.time() - t0
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    for e in todo:
        st = os.stat(e["path"])
        good = bool(ok.get(e["rel"]))
        man["files"][e["rel"]] = {"bytes": st.st_size, "mtime": st.st_mtime, "sha256": hashes.get(e["rel"]), "verified": good, "at": now, "batch": label}
        (res["sent"] if good else res["bad"]).append(e["rel"])
    man["batches"].append({"label": label, "files": len(todo), "bytes": need, "send_s": round(t_send, 1), "total_s": round(res["seconds"], 1), "at": now,
                           "s_per_gb": round(res["seconds"] / (need / 1e9), 1) if need else None, "bad": res["bad"]})
    save_manifest(man, man_path)
    out("%s: sent %d files %.2f GB in %.0f s (%.0f s/GB incl. the sha256 check), bad %d, skipped %d" % (
        label, len(todo), need / 1e9, res["seconds"], res["seconds"] / (need / 1e9) if need else 0.0, len(res["bad"]), len(skipped)))
    return res


def tape_entries(sym, eras=("early", "mid"), cache=None, tf=None):
    """The cache files the runs of one pair in the given eras read (both windows + conversion pair + rates + pip sizes), merged."""
    cache = cache or local_cache()
    import t485_reserve as R
    cat, rid = R.champion_ref(sym)
    card = card_of(cat, rid)
    timeframe, minutes = tf or card_timeframe(sym, card["doc"].get("config", {}))
    conv = conv_of(sym)
    seen, out = set(), []
    for era in eras:
        d0, d1 = era_window(era)
        for e in needed_files(sym, d0, d1, cache, conv, timeframe, minutes):
            if e["rel"] not in seen:
                seen.add(e["rel"])
                out.append(e)
    return out


def cmd_tapes(syms, eras=("early", "mid")):
    farm = SshFarm()
    man = load_manifest()
    say("tapes: pairs %s eras %s -> %s:%s" % (",".join(syms), ",".join(eras), FARM_HOST, FARM_CACHE))
    t0 = time.time()
    tot_bytes, tot_files = 0, 0
    bad_all = []
    for sym in syms:
        ents = tape_entries(sym, eras)
        say("%s: %d files, %.2f GB (%s)" % (sym, len(ents), sum(e["bytes"] for e in ents) / 1e9, ", ".join(e["rel"] for e in ents if e["kind"] in ("ticks", "rates"))))
        res = transfer_batch(farm, ents, FARM_CACHE, man, sym)
        tot_bytes += res["bytes"]
        tot_files += len(res["sent"])
        bad_all += res["bad"]
    say("tapes: %d files %.2f GB sent in %.0f s, %d failed the sha256 check%s" % (tot_files, tot_bytes / 1e9, time.time() - t0, len(bad_all), (": " + ", ".join(bad_all)) if bad_all else ""))
    return 1 if bad_all else 0


# ============================================================================== the farm tree (code, cards, specs)

def code_entries() -> list:
    """[(abs path, rel)]: python_bridge/** (no bytecode) + the two scripts the farm runs."""
    out = []
    base = os.path.join(ROOT, "python_bridge")
    for dp, dn, fn in os.walk(base):
        dn[:] = sorted(d for d in dn if d != "__pycache__")
        for f in sorted(fn):
            if f.endswith(".pyc"):
                continue
            ap = os.path.join(dp, f)
            out.append((ap, os.path.relpath(ap, ROOT).replace(os.sep, "/")))
    for s in ("run_fixed_pass.py", "t614_farm_worker.py"):
        out.append((os.path.join(ROOT, "scripts", s), "scripts/" + s))
    return out


def sha_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def local_code_hashes() -> dict:
    return {rel: sha_file(ap) for ap, rel in code_entries()}


def sync_script_swap(ts) -> str:
    """The atomic swap of the code tree on the farm: the whole python_bridge was streamed into python_bridge_new; the old one is kept as python_bridge_old.<ts>."""
    return cr_free("cd %s || exit 9\n[ -d python_bridge ] && mv python_bridge python_bridge_old.%s\nmv python_bridge_new python_bridge && echo SWAPPED\n" % (FARM_ROOT, ts))


def ensure_farm_tree(farm, cards=(), syms=(), out=say) -> dict:
    """Make /home/worker/t614 hold: a copy of python_bridge identical (sha256 of every file) to this machine's, scripts/run_fixed_pass.py and t614_farm_worker.py, the card files of the
    jobs and the spec.json of the symbols.  python_bridge is replaced only through the atomic recipe (stream into python_bridge_new, verify, one mv, the old copy kept)."""
    local = local_code_hashes()
    extra = {}
    for c in cards:
        extra["run_catalog/%s/%s" % (c["catalog"], c["name"])] = c["path"]
    for s in syms:
        if os.path.exists(spec_path(s)):
            extra["tick_cache/%s/spec.json" % s] = spec_path(s)
    farm_h = farm.hashes(farm.root, find="python_bridge scripts/run_fixed_pass.py scripts/t614_farm_worker.py -type f ! -name '*.pyc' ! -path '*/__pycache__/*'")
    farm_x = farm.hashes(farm.root, rels=list(extra)) if extra else {}
    d = diff_trees(local, farm_h)
    res = {"tree": tree_digest(local), "swapped": False, "scripts_sent": [], "extra_sent": []}
    pb_bad = [p for p in d["missing"] + d["extra"] + d["different"] if p.startswith("python_bridge/")]
    if pb_bad:
        out("farm tree: python_bridge differs (%d files: %s) - streaming a verified copy into python_bridge_new" % (len(pb_bad), ", ".join(pb_bad[:4])))
        ents = [(ap, rel.replace("python_bridge/", "python_bridge_new/", 1)) for ap, rel in code_entries() if rel.startswith("python_bridge/")]
        sent = farm.put_files(farm.root, ents)
        ok = farm.verify(farm.root, sent)
        if not all(ok.values()):
            raise SystemExit("python_bridge_new failed the sha256 check on the farm: %s" % [r for r, v in ok.items() if not v][:5])
        rc, o = farm.run(sync_script_swap(time.strftime("%Y%m%d_%H%M%S")))
        if "SWAPPED" not in o:
            raise SystemExit("the swap of python_bridge failed: %s" % o[-300:])
        res["swapped"] = True
    scripts = [(ap, rel) for ap, rel in code_entries() if rel.startswith("scripts/") and (rel in d["missing"] or rel in d["different"])]
    ex = [(p, rel) for rel, p in sorted(extra.items()) if farm_x.get(rel) != sha_file(p)]
    if scripts or ex:
        sent = farm.put_files(farm.root, scripts + ex)
        ok = farm.verify(farm.root, sent)
        if not all(ok.values()):
            raise SystemExit("files failed the sha256 check on the farm: %s" % [r for r, v in ok.items() if not v][:5])
        res["scripts_sent"] = [r for _p, r in scripts]
        res["extra_sent"] = [r for _p, r in ex]
    farm.run("mkdir -p %s/jobs %s/out %s/logs %s\n" % (FARM_ROOT, FARM_ROOT, FARM_ROOT, FARM_CACHE))
    out("farm tree: python_bridge %s (digest %s), scripts sent %s, cards/specs sent %d" % ("SWAPPED" if res["swapped"] else "identical", res["tree"][:12], res["scripts_sent"] or "none", len(res["extra_sent"])))
    return res


# ============================================================================== jobs and documents

def make_job(sym, d0, d1, *, arm="", config_patch=None, static=False, interleaved=False, swap="on", sub="pool", catalog=None, run_id=None, est_mb=None,
             deposit=HIST_DEPOSIT, card=None) -> dict:
    """One job as the farm worker takes it.  The champion is resolved by the resolver run_history uses (t485_reserve.champion_ref) unless the caller names the card."""
    if not catalog:
        import t485_reserve as R
        catalog, run_id = R.champion_ref(sym)
    patch, arm_eff = W.effective_patch(config_patch, arm, static)
    card = card or card_of(catalog, run_id)
    ident = hashlib.sha256(canon({"c": catalog, "r": str(run_id)[:8], "p": patch, "s": bool(static), "i": bool(interleaved), "w": swap, "a": arm_eff}).encode("utf-8")).hexdigest()[:8]
    key = "%s__%s_%s" % (sub, doc_stem(sym, arm_eff, d0, d1), ident)
    return {"key": key, "sub": sub, "sym": sym, "d0": d0, "d1": d1, "catalog": catalog, "run_id": str(run_id)[:8], "card_file": card["name"], "card_sha": card["sha"],
            "config_patch": dict(config_patch or {}), "arm": arm or "", "static": bool(static), "interleaved": bool(interleaved), "swap": swap, "deposit": deposit,
            "cache_dir": FARM_CACHE, "root": FARM_ROOT, "est_mb": est_mb or 0, "ident": ident}


def injection_sidecars(path) -> list:
    """Sidecar files next to a run document (`<document>.<tag>.json`, e.g. the T-601 `.t601.json`) that carry the footprint of an IN-PROCESS change of the run (a lot table swapped into
    the engine's tiers: INJECTION_KEYS) - something no config_patch of the document carries, so the farm cannot rebuild such a document from the document alone.  A sidecar without
    that footprint (the T-601 b1 arm's, which only records its config patch) is not one.  LIMIT: the footprint is the T-601 injector's; another injector with other keys would pass."""
    out = []
    folder, base = os.path.split(path)
    try:
        names = sorted(n for n in os.listdir(folder or ".") if n.startswith(base + ".") and n.endswith(".json") and len(n) > len(base) + len(".json"))
    except OSError:
        names = []
    for p in (os.path.join(folder, n) for n in names):
        try:
            with io.open(p, encoding="utf-8") as f:
                body = json.load(f)
        except (OSError, ValueError):
            out.append(p)                                        # a sidecar that cannot be read is treated as an injection record
            continue
        if isinstance(body, dict) and any(k in body for k in INJECTION_KEYS):
            out.append(p)
    return out


def job_from_document(doc: dict, sub: str, path=None, allow_injected=False) -> dict:
    """The job that reproduces a local document: its own catalog, run_id, arm, patch, static flag, driver and swap.  A document with an injection sidecar is refused
    (the job would run WITHOUT the injection and come back as another run wearing the same name) unless the caller says it is a negative control."""
    if path and not allow_injected and injection_sidecars(path):
        raise ValueError("%s has a sidecar (%s): the run was changed in process, which a config_patch does not carry - the farm path cannot reproduce it" % (
            os.path.basename(path), os.path.basename(injection_sidecars(path)[0])))
    arm = doc.get("arm") or ""
    return make_job(doc["symbol"], doc["window"][0], doc["window"][1], arm="" if arm == "control" else arm, config_patch=doc.get("config_patch") or {},
                    static=bool(doc.get("static")), interleaved=doc.get("driver") == "interleaved", swap=doc.get("swap") or "on", sub=sub,
                    catalog=doc["catalog"], run_id=doc["run_id"], est_mb=(doc.get("peak_memory_mb") or 0) * 1.3 or None, deposit=doc.get("deposit") or HIST_DEPOSIT)


def build_document(res: dict) -> dict:
    """The document run_history would have written from this result: the same builders, the same keys in the same order (DOC_KEYS)."""
    import t354_short_ladder as S
    import t485_reserve as R
    job, eff = res["job"], res["effective"]
    curves, cycles = res["curves"], res["cycles"]
    leg = S.leg_of({"payload": {"hourly_curves": curves, "cycles": cycles}})
    leg_min = R.min_leg(curves, cycles)
    if not leg["hours"]:
        raise SystemExit("[T-614] %s %s..%s: the run has no hourly curves" % (job["sym"], job["d0"], job["d1"]))
    return {"symbol": job["sym"], "window": [job["d0"], job["d1"]], "catalog": job["catalog"], "run_id": job["run_id"], "deposit": job["deposit"],
            "arm": eff["arm"] or "control", "config_patch": eff["config_patch"] or {}, "swap": job["swap"], "static": bool(job["static"]),
            "driver": "interleaved" if job["interleaved"] else "per_side",
            "stop_out": res["stop_out"], "ticks": res["tick_count"], "seconds": res["seconds"], "peak_memory_mb": res["peak_memory_mb"],
            "cycles_n": len(leg["cycles"]), "leg": leg, "leg_min": leg_min, "sides": R.sides_of(curves), "cycles_raw": R.cycles_raw(cycles),
            "riskoff_stats": res["riskoff_stats"]}


def write_document(doc, path, meta=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with gzip.open(path + ".tmp", "wt", encoding="utf-8") as f:
        json.dump(doc, f)
    os.replace(path + ".tmp", path)
    if meta is not None:
        with io.open(path + ".meta.json", "w", encoding="utf-8", newline="\n") as f:
            json.dump(meta, f, indent=1, sort_keys=True)


def read_document(path) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def load_result(path) -> dict:
    with gzip.open(path, "rb") as f:
        return pickle.loads(f.read())


def expected_choice(files) -> dict:
    """{'ticks': set of tape names, 'rates': set of rates names} the resolver predicts for a run."""
    return {"ticks": {e["rel"] for e in files if e["kind"] == "ticks"}, "rates": {e["rel"] for e in files if e["kind"] in ("rates", "rates_m1")}}


def choice_agrees(chosen, expected) -> tuple:
    """(ok, text): what the farm's resolver chose (the worker records every _find_covering_* answer) against what the local resolver predicted for the same run."""
    got = {"ticks": {c[1] for c in chosen if c[0] == "ticks" and c[1]}, "rates": {c[1] for c in chosen if c[0] == "rates" and c[1]}}
    ok = got["ticks"] <= expected["ticks"] and got["rates"] <= expected["rates"] and bool(got["ticks"]) and bool(got["rates"])
    return ok, "ticks %s rates %s" % (sorted(got["ticks"]), sorted(got["rates"]))


# ============================================================================== queue: ship jobs, start the scheduler, collect

def sched_start_script(max_workers, reserve_mb=W.RESERVE_MB) -> str:
    """The bash that starts the memory-admission scheduler detached.  One line for the background command, all three channels redirected (a bare `cd X && setsid ... &`
    holds the ssh channel open until the job ends)."""
    return cr_free("\n".join([
        "cd %s || exit 9" % FARM_ROOT,
        "mkdir -p jobs out logs",
        "setsid nohup bash -c 'exec nice -n 5 %s scripts/t614_farm_worker.py --sched --root %s --max-workers %d --reserve-mb %d' >> logs/sched.log 2>&1 < /dev/null &" % (FARM_PY, FARM_ROOT, max_workers, int(reserve_mb)),
        "sleep 3",
        "echo started",
        ""]))


def status_script() -> str:
    return cr_free("\n".join([
        "cd %s || exit 9" % FARM_ROOT,
        "echo '== state'; cat out/sched_state.json 2>/dev/null; echo",
        "echo '== counts'; echo jobs=$(ls jobs 2>/dev/null | grep -c '\\.json$') result=$(ls out 2>/dev/null | grep -c '\\.result\\.pkl\\.gz$') failed=$(ls out 2>/dev/null | grep -c '\\.failed\\.json$')",
        "echo '== failed'; for f in out/*.failed.json; do [ -f \"$f\" ] && head -c 600 \"$f\"; done 2>/dev/null",
        "echo '== sched log'; tail -n 12 logs/sched.log 2>/dev/null",
        "echo '== memory'; free -m | head -2; uptime",
        "echo '== meta'; for f in out/*.meta.json; do [ -f \"$f\" ] && echo \"$f $(head -c 400 \"$f\" | tr -d '\\n ')\"; done 2>/dev/null | cut -c1-300",
        ""]))


def retry_script(keys, ts) -> str:
    """The bash that sets aside the failure records of the keys about to be submitted again (a rename to `.old.<ts>`, nothing is deleted): without it the farm's queue skips a key that
    has a failure record and wait_for would read the stale record as the answer of the new attempt."""
    lines = ["cd %s/out 2>/dev/null || exit 0" % FARM_ROOT]
    for k in keys:
        f = shlex.quote(k + ".failed.json")
        lines.append("[ -f %s ] && mv %s %s && echo MOVED %s" % (f, f, shlex.quote(k + ".failed.json.old." + ts), shlex.quote(k)))
    return cr_free("\n".join(lines) + "\ntrue\n")


def code_check(local: dict, farm: dict, report_digest=None) -> dict:
    """Does the code that would run (farm copy) equal this working tree, and does the parity report cover it?  local / farm: {relative path: sha256}.
    ok only when the two tree digests are equal AND (when the report names one) the report's 12-character digest is the local digest's prefix."""
    d = diff_trees(local, farm)
    dl, df = tree_digest(local), tree_digest(farm)
    same = dl == df and not (d["missing"] or d["extra"] or d["different"])
    covered = report_digest is None or dl.startswith(report_digest)
    return {"ok": bool(same and covered), "farm_equal": same, "report_covers": covered, "local": dl, "farm": df, "report": report_digest, "diff": d}


def report_tree_digest(path=REPORT):
    """The 12-character tree digest the parity report was written for ('tree digest <hex>)'), or None when there is no report / no such phrase."""
    import re
    try:
        with io.open(path, encoding="utf-8") as fh:
            m = re.search(r"tree digest ([0-9a-f]{12})", fh.read())
    except OSError:
        return None
    return m.group(1) if m else None


def cmd_check_code(farm=None, out=print, local=None, rep=None) -> int:
    farm = farm or SshFarm()
    local = local if local is not None else local_code_hashes()
    fh = farm.hashes(farm.root, find="python_bridge scripts/run_fixed_pass.py scripts/t614_farm_worker.py -type f ! -name '*.pyc' ! -path '*/__pycache__/*'")
    rep = rep if rep is not None else report_tree_digest()
    r = code_check(local, fh, rep)
    out("tree digest: local %s, farm %s (%d files local, %d on the farm), parity report %s" % (r["local"][:12], r["farm"][:12], len(local), len(fh), rep or "none"))
    if not r["farm_equal"]:
        out("FARM COPY DIFFERS from this working tree: missing %d, extra %d, different %d: %s" % (
            len(r["diff"]["missing"]), len(r["diff"]["extra"]), len(r["diff"]["different"]), ", ".join((r["diff"]["missing"] + r["diff"]["extra"] + r["diff"]["different"])[:6])))
    if not r["report_covers"]:
        out("THE PARITY REPORT DOES NOT COVER THIS CODE: it was written for tree %s; re-run --parity before farm and local documents share a table" % rep)
    out("check-code: %s" % ("OK - the farm runs this code and the parity report covers it" if r["ok"] else "NOT OK"))
    return 0 if r["ok"] else 1


def ship_jobs(farm, jobs, cards, files_by_key=None, out=say):
    """Put the job files (and cards/specs/code, via ensure_farm_tree) on the farm; returns the tree report."""
    rep = ensure_farm_tree(farm, cards=cards, syms=sorted({j["sym"] for j in jobs}), out=out)
    with tempfile.TemporaryDirectory() as td:
        ents = []
        for j in jobs:
            p = os.path.join(td, j["key"] + ".json")
            with io.open(p, "w", encoding="utf-8", newline="\n") as f:
                json.dump(j, f, indent=1, sort_keys=True)
            ents.append((p, "jobs/" + j["key"] + ".json"))
        sent = farm.put_files(farm.root, ents)
        ok = farm.verify(farm.root, sent)
        if not all(ok.values()):
            raise SystemExit("job files failed the sha256 check: %s" % [r for r, v in ok.items() if not v][:5])
    out("shipped %d job files" % len(jobs))
    return rep


def check_tapes_on_farm(jobs_files, man) -> list:
    """Names of needed tape files that the manifest does not hold verified."""
    miss = []
    for rel in sorted({e["rel"] for fl in jobs_files for e in fl}):
        m = man["files"].get(rel)
        if not (m and m.get("verified")):
            miss.append(rel)
    return miss


def collect(farm, keys=None, out=say, base=POOL_DIR, raw=RAW_DIR, problems=None) -> list:
    """Pull every finished result (not yet written as a document) in ONE stream, check its sha256 against the meta, build the document, write it and its sidecar.
    Returns [{'key', 'path', 'meta', 'result'}] for the documents written (or already there).  A key whose result did not arrive or does not match its sha256 is NOT silently dropped:
    when `problems` (a dict) is given it gets {key: 'result missing' | 'sha mismatch'}; a damaged local copy is renamed to `.bad` so that the next collect fetches it again."""
    problems = problems if problems is not None else {}
    rc, o = farm.run("cd %s/out 2>/dev/null && for f in *.meta.json; do [ -f \"$f\" ] && echo \"META $f $(cat \"$f\" | tr -d '\\n')\"; done\n" % farm.root)
    metas = {}
    for ln in o.splitlines():
        if ln.startswith("META "):
            _, name, body = ln.split(" ", 2)
            try:
                metas[name[:-len(".meta.json")]] = json.loads(body)
            except ValueError:
                pass
    todo = [k for k in metas if (keys is None or k in keys) and not os.path.exists(os.path.join(raw, k + ".result.pkl.gz"))]
    if todo:
        got = farm.get_files(farm.root + "/out", [k + ".result.pkl.gz" for k in todo], raw)
        out("collected %d result files (%d asked)" % (len(got), len(todo)))
    res = []
    for k, meta in sorted(metas.items()):
        if keys is not None and k not in keys:
            continue
        rp = os.path.join(raw, k + ".result.pkl.gz")
        if not os.path.exists(rp):
            problems[k] = "result missing"
            continue
        if sha_file(rp) != meta.get("result_sha256"):
            out("%s: the result file does not match its sha256 (%s) - not used" % (k, str(meta.get("result_sha256", ""))[:12]))
            os.replace(rp, rp + ".bad")
            problems[k] = "sha mismatch"
            continue
        r = load_result(rp)
        job = r["job"]
        doc = build_document(r)
        path = farm_doc_path(job["sub"], job["sym"], r["effective"]["arm"], job["d0"], job["d1"], base)
        side = {"key": k, "host": meta.get("host"), "versions": meta.get("versions"), "seconds": r["seconds"], "wall_s": meta.get("wall_s"),
                "maxrss_mb": r["maxrss_mb"], "peak_memory_mb": r["peak_memory_mb"], "chosen": r["chosen"], "python_bridge": meta.get("python_bridge"),
                "card_sha": r["card_sha"], "result_sha256": meta.get("result_sha256"), "types": r.get("types"), "ident": job.get("ident")}
        write_document(doc, path, side)
        res.append({"key": k, "path": path, "meta": side, "result": r, "doc": doc})
    return res


def cmd_status(do_collect=False):
    farm = SshFarm()
    rc, o = farm.run(status_script(), 120)
    print(o)
    if do_collect:
        got = collect(farm)
        for g in got:
            say("document %s (%d cycles, %s s on the farm)" % (os.path.relpath(g["path"], ROOT), g["doc"]["cycles_n"], g["meta"]["seconds"]))
    return 0


def wait_for(farm, keys, poll=75, out=say, limit_s=4 * 3600):
    """Poll the farm until every key has a result or a failure record; returns (done, failed)."""
    t0 = time.time()
    while True:
        rc, o = farm.run("cd %s/out 2>/dev/null && ls | grep -E '\\.(meta|failed)\\.json$'\ncat sched_state.json 2>/dev/null\n" % farm.root, 180)
        names = set(o.split())
        done = {k for k in keys if k + ".meta.json" in names}
        failed = {k for k in keys if k + ".failed.json" in names}
        st = ""
        for ln in o.splitlines():
            if ln.startswith("{") and '"running"' in ln:
                try:
                    s = json.loads(ln)
                    st = "running %d (%s), pending %d, MemAvailable %d MB" % (len(s["running"]), ", ".join("%s %ds rss %d" % (k[:28], v["age_s"], v["rss"]) for k, v in s["running"].items()), s["pending"], s["avail_mb"])
                except ValueError:
                    pass
        out("wait: %d/%d done, %d failed; %s" % (len(done), len(keys), len(failed), st))
        if len(done) + len(failed) >= len(keys):
            return done, failed
        if time.time() - t0 > limit_s:
            out("wait: gave up after %.0f s" % (time.time() - t0))
            return done, failed
        time.sleep(poll)


def parse_failed(text: str, key: str) -> str:
    """One line from the text of out/<key>.failed.json: the key, the rc and the error; a record that cannot be read is reported as such, never as success."""
    try:
        d = json.loads(text)
        return "FAILED %s: rc=%s %s (farm wall %s s)" % (key, d.get("rc"), d.get("error"), d.get("wall_s"))
    except ValueError:
        return "FAILED %s: the failure record is unreadable: %s" % (key, text.strip()[:200])


def failure_line(farm, key) -> str:
    rc, o = farm.run("cat %s/out/%s 2>&1" % (farm.root, shlex.quote(key + ".failed.json")) + chr(10), 120)
    return parse_failed(o, key)


#: the largest farm peaks measured per window size (ru_maxrss, MB): early era (4.5 years) NZDCHF q70 in the queue proof of 19.10 (the parity pairs peaked at 10.2-10.9 GB), mid era (7.3 years) AUDCAD q70
EARLY_PEAK_MB = 13012.0
MID_PEAK_MB = 23799.5


def default_est_mb(d0, d1) -> float:
    """The memory price (MB) given to a plan job that names none: the LARGEST measured peak of its window size x the scheduler's margin 1.15 (early era, up to five years: 13012 x 1.15 = 14964;
    mid era 7.3 years: 23799.5 x 1.15 = 27369), scaled up in proportion for a longer window.  Early peaks range 10.2-13.0 GB by pair, so a price under 13012 would let the first jobs of
    a heavy pair start under their own price.  At 183 GB with the 20 GB reserve that is 10 early workers or 5 mid ones; without a default the scheduler prices every job at
    25000 MB and an early-era fleet is 6."""
    days = (dt.date.fromisoformat(d1) - dt.date.fromisoformat(d0)).days
    if days <= 5 * 365 + 2:
        return round(EARLY_PEAK_MB * W.PEAK_MARGIN)
    return round(MID_PEAK_MB * W.PEAK_MARGIN * max(1.0, days / (7.3 * 365.0)))


def plan_jobs(plan) -> list:
    jobs = []
    for p in plan:
        d0, d1 = era_window(p["era"])
        jobs.append(make_job(p["sym"], d0, d1, arm=p.get("arm", ""), config_patch=p.get("config_patch"), static=bool(p.get("static")), interleaved=bool(p.get("interleaved")),
                             swap=p.get("swap", "on"), sub=p.get("sub", "pool"), est_mb=p.get("est_mb") or default_est_mb(d0, d1)))
    return jobs


def job_files(job, man=None):
    """The tape files one job reads (local resolution)."""
    card = card_of(job["catalog"], job["run_id"])
    cfg = card["doc"].get("config", {})
    tf, minutes = card_timeframe(job["sym"], cfg, job["config_patch"])
    return needed_files(job["sym"], job["d0"], job["d1"], local_cache(), conv_of(job["sym"]), tf, minutes)


def cmd_run(plan_path, max_workers, wait):
    with io.open(plan_path, encoding="utf-8") as f:
        plan = json.load(f)
    jobs = plan_jobs(plan)
    return run_jobs(jobs, max_workers, wait)


def already_written(job, base=POOL_DIR):
    """Resume by key: the path of the farm document of this job when it is already written AND answers the job (catalog, run id, config patch - the check run_history makes - and, when
    the document carries them, the static flag, the driver and the swap switch, which the file name does not hold); else None."""
    import t485_reserve as R
    patch, arm = W.effective_patch(job["config_patch"], job["arm"], job["static"])
    path = farm_doc_path(job["sub"], job["sym"], arm, job["d0"], job["d1"], base)
    if not os.path.exists(path):
        return None
    try:
        doc = read_document(path)
        if R.stale_reason(doc, {"catalog": job["catalog"], "run_id": job["run_id"], "config_patch": patch}) is not None:
            return None
    except (OSError, ValueError, EOFError):
        return None
    want = {"static": bool(job["static"]), "driver": "interleaved" if job["interleaved"] else "per_side", "swap": job.get("swap", "on")}
    if any(k in doc and doc[k] != v for k, v in want.items()):
        return None
    return path


def settle(farm, keys, done, failed, out=say, base=POOL_DIR, raw=RAW_DIR) -> int:
    """The end of a waited run: collect the finished results, then say plainly what did not make it and return the exit code.
    A farm-side failure prints its record; a finished job whose result never arrived or fails its sha256 prints `FAILED <key> (result missing|sha mismatch)` and leaves
    `<raw>/<key>.collect_failed.json` on disk; a key with neither a result nor a failure prints NOT FINISHED.  Exit 0 only when every key has a written document."""
    problems = {}
    got = collect(farm, keys=set(done), out=out, base=base, raw=raw, problems=problems)
    written = {g["key"] for g in got}
    for k in sorted(set(done) - written):
        problems.setdefault(k, "result missing")                  # a finished job whose document was not written is never a success
    for k in sorted(failed):
        out(failure_line(farm, k))
    for k, why in sorted(problems.items()):
        out("FAILED %s (%s)" % (k, why))
        os.makedirs(raw, exist_ok=True)
        with io.open(os.path.join(raw, k + ".collect_failed.json"), "w", encoding="utf-8", newline=None) as fh:
            json.dump({"key": k, "reason": why, "at": time.strftime("%Y-%m-%d %H:%M:%S")}, fh, indent=1)
    rc, unfinished = run_verdict(keys, written, set(failed) | set(problems))
    if unfinished:
        out("NOT FINISHED: %d of %d jobs have neither a result nor a failure record: %s" % (len(unfinished), len(keys), ", ".join(unfinished[:4])))
    return rc


def run_verdict(keys, done, failed):
    """(exit code, unfinished keys): 0 only when every submitted key has a result and none has a failure record."""
    unfinished = sorted(set(keys) - set(done) - set(failed))
    return (1 if (failed or unfinished) else 0), unfinished


def run_jobs(jobs, max_workers, wait, out=say):
    man = load_manifest()
    todo = []
    for j in jobs:
        path = already_written(j)
        if path:
            out("resume: %s already written" % os.path.relpath(path, ROOT))
            continue
        todo.append(j)
    if not todo:
        out("nothing to run")
        return 0
    files = [job_files(j) for j in todo]
    miss = check_tapes_on_farm(files, man)
    if miss:
        raise SystemExit("tapes not verified on the farm (run --tapes first): %s" % ", ".join(miss[:6]))
    cards = {}
    for j in todo:
        c = card_of(j["catalog"], j["run_id"])
        c["catalog"] = j["catalog"]
        cards[(j["catalog"], c["name"])] = c
    farm = SshFarm()
    rc, mv = farm.run(retry_script([j["key"] for j in todo], time.strftime("%Y%m%d_%H%M%S")), 120)
    for ln in mv.splitlines():
        if ln.startswith("MOVED "):
            out("an earlier failure record of %s was set aside (.old)" % ln[6:])
    ship_jobs(farm, todo, list(cards.values()), out=out)
    rc, o = farm.run(sched_start_script(max_workers), 120)
    out("scheduler: %s" % o.strip().splitlines()[-1:] )
    if not wait:
        return 0
    keys = [j["key"] for j in todo]
    done, failed = wait_for(farm, keys, out=out)
    return settle(farm, keys, done, failed, out=out)


# ============================================================================== parity

def parity_jobs(triples=PARITY):
    jobs, locs = [], {}
    for tag, rel, why, valid in triples:
        p = os.path.join(HIST_DIR, *rel.split("/"))
        doc = read_document(p)
        sub = rel.split("/")[0]
        j = job_from_document(doc, sub, path=p, allow_injected=not valid)
        jobs.append((tag, j))
        locs[tag] = {"path": p, "doc": doc, "rel": rel, "why": why, "mtime": os.path.getmtime(p), "valid": valid}
    return jobs, locs


def fmt_cycle(c):
    return "None" if c is None else json.dumps(c, sort_keys=True)


def render_parity(rows, extra) -> str:
    """The report text.  rows: [{'tag','rel','why','job','cmp','local_mtime','farm_meta'}]."""
    L = ["T-614: THE FARM PATH FOR THE HISTORY ERAS - PARITY OF FARM DOCUMENTS WITH LOCAL ONES, BIT FOR BIT",
         "%s: %s" % (PROV, extra["prov"]),
         "",
         "DEFINITIONS: a triple is (pair, era, candidate) with a local document in logs/t485_hist; BIT-IDENTICAL = the canonical JSON (sorted keys, repr floats) of ticks, stop_out, cycles_n, riskoff_stats,",
         "  cycles_raw, leg, leg_min, sides and the identity fields is the same string; seconds and peak memory are the machine's own.  The farm ran scripts/run_fixed_pass.run_fixed_pass with the",
         "  arguments of t485_reserve.run_history, on a copy of python_bridge whose every file has the sha256 of this machine's working tree (tree digest %s)." % extra["tree"][:12],
         "  farm: Python %s, numpy %s, pandas %s, pyarrow %s;  lab machine: Python %s, numpy %s, pandas %s, pyarrow %s." % (
             extra["farm_versions"].get("python"), extra["farm_versions"].get("numpy"), extra["farm_versions"].get("pandas"), extra["farm_versions"].get("pyarrow"),
             extra["lab_versions"]["python"], extra["lab_versions"]["numpy"], extra["lab_versions"]["pandas"], extra["lab_versions"]["pyarrow"]),
         ""]
    for r in rows:
        c = r["cmp"]
        L.append("%s %s  %s %s..%s  arm %s  static %s  driver %s  -- %s" % ("TRIPLE" if r.get("valid", True) else "NEGATIVE CONTROL (not counted)", r["tag"], r["job"]["sym"], r["job"]["d0"], r["job"]["d1"],
                                                                         r["job"]["arm"] or "control", r["job"]["static"], "interleaved" if r["job"]["interleaved"] else "per_side", r["why"]))
        L.append("  local document %s (written %s)" % (r["rel"], time.strftime("%d.%m %H:%M", time.localtime(r["local_mtime"]))))
        if c is None:
            L.append("  NO FARM RESULT: %s" % r.get("error", "the job did not finish"))
            L.append("")
            continue
        L.append("  VERDICT: %s;  cycles local %d / farm %d;  whole-document digest local %s / farm %s" % ("BIT-IDENTICAL" if c["identical"] else "DIFFERENT", c["n_cycles"][0], c["n_cycles"][1], c["whole"]["local"], c["whole"]["farm"]))
        L.append("  %-14s %-5s %-14s %-14s" % ("section", "same", "local sha", "farm sha"))
        for k, v in c["sections"].items():
            L.append("  %-14s %-5s %-14s %-14s" % (k, "yes" if v["equal"] else "NO", v["local"], v["farm"]))
        if c["soft_absent_locally"]:
            L.append("  (keys absent from the older local document, not compared: %s)" % ", ".join(c["soft_absent_locally"]))
        if c["first_cycle"]:
            L.append("  FIRST DIFFERING CYCLE: index %d" % c["first_cycle"]["index"])
            L.append("    local: %s" % fmt_cycle(c["first_cycle"]["local"]))
            L.append("    farm : %s" % fmt_cycle(c["first_cycle"]["farm"]))
        if c["first_hour"]:
            L.append("  first differing hour of the summed curve: index %d  local %s  farm %s" % (c["first_hour"]["index"], c["first_hour"]["local"], c["first_hour"]["farm"]))
        m = c["machine"]
        fm = r["farm_meta"]
        L.append("  time: local %s s / farm %s s (ratio %s);  peak memory: local %s MB / farm psutil %s MB, farm ru_maxrss %s MB;  ticks %s / %s" % (
            m["seconds"][0], m["seconds"][1], ("%.2f" % (m["seconds"][1] / m["seconds"][0])) if m["seconds"][0] else "n/a", m["peak_memory_mb"][0], m["peak_memory_mb"][1], fm.get("maxrss_mb"),
            r["local_doc_ticks"], r["farm_doc_ticks"]))
        L.append("  tape resolution on the farm: %s (%s)" % ("agrees with the local resolver" if r["choice_ok"] else "DISAGREES with the local resolver", r["choice_text"]))
        L.append("")
    valid = [r for r in rows if r.get("valid", True)]
    n_id = sum(1 for r in valid if r["cmp"] and r["cmp"]["identical"])
    L.append("SUMMARY: %d of %d triples bit-identical." % (n_id, len(valid)))
    for r in rows:
        if not r.get("valid", True):
            L.append("NEGATIVE CONTROL %s: %s (%s) - %s" % (r["tag"], "DIFFERENT" if r["cmp"] and not r["cmp"]["identical"] else "BIT-IDENTICAL", r["rel"], r["why"]))
    for line in extra.get("tail", []):
        L.append(line)
    return "\n".join(L) + "\n"


def fleet_plan(peaks_mb: dict, avail_mb, reserve_mb=W.RESERVE_MB, margin=W.PEAK_MARGIN, cap=48) -> list:
    """[(family, peak, price, workers)]: the price of one worker is the measured peak x margin; the fleet is floor((available - reserve) / price) for a fleet of that family alone."""
    out = []
    for fam, peak in sorted(peaks_mb.items()):
        price = float(peak) * margin
        out.append((fam, float(peak), price, W.fleet_size(avail_mb, price, reserve_mb, cap)))
    return out


def tail_lines(rows, man, avail_mb) -> list:
    """The measured part of the report: time and memory per job, the fleet arithmetic, the transfer."""
    L = ["", "TIME AND MEMORY (local document against farm run; the farm's peak is its ru_maxrss, which equals psutil's reading here)",
         "  %-3s %-34s %9s %9s %6s %10s %10s %12s" % ("tag", "job", "local s", "farm s", "ratio", "local MB", "farm MB", "ticks")]
    peaks = {}
    for r in rows:
        if not r["cmp"]:
            continue
        m = r["cmp"]["machine"]
        fam = "%s %s" % ("mid (7.3 y)" if r["job"]["d0"] >= "2015" else "early (4.5 y)", "interleaved" if r["job"]["interleaved"] else "per_side")
        peaks[fam] = max(peaks.get(fam, 0.0), float(r["farm_meta"].get("maxrss_mb") or 0.0))
        L.append("  %-3s %-34s %9s %9s %6s %10s %10s %12s" % (r["tag"], "%s %s %s" % (r["job"]["sym"], r["job"]["d0"][:4], (r["job"]["arm"] or "control")[:16]), m["seconds"][0], m["seconds"][1],
                                                         ("%.2f" % (m["seconds"][1] / m["seconds"][0])) if m["seconds"][0] else "n/a", m["peak_memory_mb"][0], r["farm_meta"].get("maxrss_mb"), r["farm_doc_ticks"]))
    ratios = sorted(r["cmp"]["machine"]["seconds"][1] / r["cmp"]["machine"]["seconds"][0] for r in rows if r["cmp"] and r["cmp"]["machine"]["seconds"][0] and r.get("valid", True))
    if ratios:
        L.append("  farm / local wall time over the %d counted jobs: min %.2f, median %.2f, max %.2f" % (len(ratios), ratios[0], (ratios[(len(ratios) - 1) // 2] + ratios[len(ratios) // 2]) / 2.0, ratios[-1]))
    L.append("")
    L.append("FLEET ARITHMETIC (price of one worker = the largest measured farm peak of its family x %.2f; reserve %.0f MB for the system; MemAvailable of the farm when this report was written %.0f MB)" % (W.PEAK_MARGIN, W.RESERVE_MB, avail_mb))
    for fam, peak, price, n in fleet_plan(peaks, avail_mb):
        L.append("  %-26s peak %8.0f MB  price %8.0f MB  ->  floor((%.0f - %.0f) / %.0f) = %d workers alone" % (fam, peak, price, avail_mb, W.RESERVE_MB, price, n))
    if peaks:
        top = max(peaks.values()) * W.PEAK_MARGIN
        L.append("  a mixed fleet is bounded by the dearest family: floor((%.0f - %.0f) / %.0f) = %d workers if every one is priced as the dearest" % (avail_mb, W.RESERVE_MB, top, W.fleet_size(avail_mb, top)))
    b = man.get("batches") or []
    if b:
        gb = sum(x["bytes"] for x in b) / 1e9
        sec = sum(x["total_s"] for x in b)
        L.append("")
        L.append("TRANSFER OF THE TAPES: %d batches, %.2f GB, %.0f s of ssh stream plus sha256 check (%.0f s per GB overall); slowest batch %.0f s per GB, fastest %.0f s per GB" % (
            len(b), gb, sec, sec / gb if gb else 0.0, max((x["s_per_gb"] or 0) for x in b), min((x["s_per_gb"] or 0) for x in b if x["s_per_gb"])))
    return L


def lab_versions():
    import platform
    import numpy
    import pandas
    import pyarrow
    return {"python": platform.python_version(), "numpy": numpy.__version__, "pandas": pandas.__version__, "pyarrow": pyarrow.__version__}


def parity_exit(rows) -> int:
    """0 only when every counted triple (valid=True) has a farm result and it is bit-identical; the negative control never decides."""
    return 0 if all(r["cmp"] and r["cmp"]["identical"] for r in rows if r["valid"]) else 1


def cmd_parity(max_workers=5, triples=PARITY, wait=True):
    jobs, locs = parity_jobs(triples)
    say("parity: %s" % ", ".join("%s=%s" % (t, j["key"][:40]) for t, j in jobs))
    run_jobs([j for _t, j in jobs], max_workers, wait=True)
    farm = SshFarm()
    got = {g["key"]: g for g in collect(farm, keys={j["key"] for _t, j in jobs})}
    rows = []
    for tag, j in jobs:
        loc = locs[tag]
        g = got.get(j["key"])
        row = {"tag": tag, "rel": loc["rel"], "why": loc["why"], "job": j, "local_mtime": loc["mtime"], "cmp": None, "farm_meta": {}, "local_doc_ticks": loc["doc"].get("ticks"),
               "farm_doc_ticks": None, "choice_ok": False, "choice_text": "", "valid": loc["valid"]}
        if g is None:
            row["error"] = "no result for %s" % j["key"]
        else:
            fdoc = read_document(g["path"])                       # compared AFTER the write and read-back, like the local document: both are parsed JSON
            row["cmp"] = compare_docs(loc["doc"], fdoc)
            row["farm_meta"] = g["meta"]
            row["farm_doc_ticks"] = fdoc.get("ticks")
            row["choice_ok"], row["choice_text"] = choice_agrees(g["meta"]["chosen"], expected_choice(job_files(j)))
        rows.append(row)
    fv = next((g["meta"]["versions"] for g in got.values()), {})
    code = local_code_hashes()
    extra = {"prov": "written %s (by date) by `python -X utf8 scripts/t614_farm_hist.py --parity` from %d local documents of logs/t485_hist (%s) and the farm results of /home/worker/t614/out (host %s), "
                     "script md5 %s; prediction: docs/tasks.yaml T-614 predict_1018farm (written 22:15 18.10 before any farm history run)." % (
                         time.strftime("%d.%m.%Y %H:%M"), len(rows), ", ".join(r["rel"] for r in rows), next((g["meta"].get("host") for g in got.values()), "?"),
                         hashlib.md5(open(os.path.abspath(__file__), "rb").read()).hexdigest()[:12]),
             "tree": tree_digest(code), "farm_versions": fv, "lab_versions": lab_versions()}
    rc, o = SshFarm().run("grep MemAvailable /proc/meminfo\n", 120)
    avail = float(o.split()[1]) / 1024.0 if "MemAvailable" in o else 0.0
    extra["tail"] = tail_lines(rows, load_manifest(), avail)
    text = render_parity(rows, extra)
    with io.open(REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return parity_exit(rows)


# ============================================================================== self-test

def _src_doc_keys() -> list:
    """The keys of the dict literal `doc = {...}` inside run_history, read from its source with ast."""
    import ast
    import inspect
    import t485_reserve as R
    tree = ast.parse(inspect.getsource(R.run_history).replace("\r\n", "\n"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "doc" for t in node.targets) and isinstance(node.value, ast.Dict):
            return [k.value for k in node.value.keys if isinstance(k, ast.Constant)]
    return []


def _fake_cache(td):
    """A tiny Dukascopy-like cache: parquet stubs (magic bytes) with quality reports, named like the real files."""
    from python_bridge import tick_cache as TC

    def stub(name, size, quality=True):
        p = os.path.join(td, name)
        with open(p, "wb") as f:
            f.write(b"PAR1" + b"x" * size + b"PAR1")
        if quality:
            with open(p + ".quality.json", "w") as f:
                json.dump({"verified": True, "gaps": []}, f)
        return p
    stub("AAABBB_2010-05-01_2015-03-01_aaaaaaaaaaaaaaaa.parquet", 500)           # wide
    stub("AAABBB_2010-05-01_2015-02-01_bbbbbbbbbbbbbbbb.parquet", 300)           # smaller and still covers: must win
    stub("AAABBB_2012-01-01_2014-01-01_cccccccccccccccc.parquet", 100)           # does not cover
    stub("AAABBB_2010-05-01_2014-12-10_1234567890abcdef.parquet", 200)           # covers the window end but not the 21-day grace tail: must NOT be chosen
    stub("USDCCC_2008-01-01_2015-03-01_dddddddddddddddd.parquet", 400)           # conversion pair
    stub("AAABBB_H1_2010-05-03_2014-12-23_eeeeeeeeeeeeeeee_rates.parquet", 50, quality=False)
    stub("AAABBB_H1_2010-01-03_2015-12-23_ffffffffffffffff_rates.parquet", 90, quality=False)
    with open(os.path.join(td, "pip_sizes.json"), "w") as f:
        json.dump({"AAABBB": 0.0001}, f)
    return TC


def self_test() -> int:
    """The self-test never starts a process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run
    (the class of memory nevod-mutants-run-the-real-thing); the farm is exercised through LocalFarm and the pure functions only."""
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t614 self-test: a process start (ssh / engine) was attempted")
    subprocess.run = subprocess.Popen = _no_process
    try:
        return _self_test_body()
    finally:
        subprocess.run, subprocess.Popen = real


def _self_test_body() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)
    t0 = time.time()
    # ---- canonical digest and the comparison of two documents, including a one-cycle difference
    cyc = [{"direction": 1, "levels": 3, "open_time": "2010-05-20T01:00:00", "close_time": "2010-05-20T10:00:00", "lifetime_hours": 9.0, "profit": 1.25, "closed": True, "close_reason": "tp"},
           {"direction": -1, "levels": 2, "open_time": "2010-05-21T01:00:00", "close_time": "2010-05-21T05:00:00", "lifetime_hours": 4.0, "profit": 0.75, "closed": True, "close_reason": "tp"},
           {"direction": 1, "levels": 1, "open_time": "2010-05-22T01:00:00", "close_time": "2010-05-22T02:00:00", "lifetime_hours": 1.0, "profit": 0.5, "closed": True, "close_reason": "tp"}]
    hours = [[1274313600 + 3600 * i, -0.1 * i, 6.0] for i in range(5)]
    base = {"symbol": "XXXYYY", "window": ["2010-05-20", "2014-12-01"], "catalog": "T215_PASSPORT_XXXYYY", "run_id": "abcd1234", "deposit": 1.0e7, "arm": "f_1", "config_patch": {"a": 1},
            "swap": "on", "static": False, "driver": "per_side", "stop_out": {"outcome": {"stopped_out": False}}, "ticks": 1000, "seconds": 100.0, "peak_memory_mb": 9000.0,
            "cycles_n": 3, "leg": {"hours": hours, "cycles": [[1, 2.0]]}, "leg_min": {"hours": hours, "cycles": []}, "sides": {"long": {"hour_epoch": [1, 2]}, "short": {}}, "cycles_raw": cyc,
            "riskoff_stats": None}
    import copy
    farm = copy.deepcopy(base)
    farm["seconds"], farm["peak_memory_mb"] = 190.5, 12000.0                                      # the machine's own numbers differ: still identical
    c = compare_docs(base, farm)
    check(c["identical"] and c["whole"]["equal"] and c["first_cycle"] is None and c["first_hour"] is None and c["n_cycles"] == (3, 3), "equal documents (only seconds and peak memory differ) are IDENTICAL")
    check(c["machine"]["seconds"] == (100.0, 190.5) and c["machine"]["peak_memory_mb"] == (9000.0, 12000.0), "the machine numbers are reported side by side")
    farm2 = copy.deepcopy(base)
    farm2["cycles_raw"][1]["profit"] = 0.7500000000000001                                      # one bit of one cycle
    c2 = compare_docs(base, farm2)
    check(not c2["identical"] and not c2["sections"]["cycles_raw"]["equal"] and c2["sections"]["leg"]["equal"] and c2["first_cycle"]["index"] == 1, "a one-bit difference in cycle 1 is DIFFERENT and named by index 1")
    check(c2["first_cycle"]["local"]["profit"] == 0.75 and c2["first_cycle"]["farm"]["profit"] == 0.7500000000000001, "the two differing cycles are returned")
    sc = c2["sections"]["cycles_raw"]
    check(sc["local"] == digest(base["cycles_raw"])[:12] and sc["farm"] == digest(farm2["cycles_raw"])[:12] and sc["local"] != sc["farm"] and len(sc["local"]) == 12, "a section reports the digest of the LOCAL value under local and of the FARM value under farm")
    check(c2["whole"]["local"] == c["whole"]["local"] and c2["whole"]["farm"] != c2["whole"]["local"], "the whole-document digests: the local one is the same for the same local document, the farm one differs")
    farm3 = copy.deepcopy(base)
    farm3["cycles_raw"].append(dict(cyc[0]))
    farm3["cycles_n"] = 4
    c3 = compare_docs(base, farm3)
    check(c3["first_cycle"]["index"] == 3 and c3["first_cycle"]["local"] is None and not c3["identical"], "an extra cycle differs at the length of the shorter list")
    farm4 = copy.deepcopy(base)
    farm4["leg"]["hours"][3][1] = -0.3
    c4 = compare_docs(base, farm4)
    check(c4["first_hour"]["index"] == 3 and not c4["sections"]["leg"]["equal"] and c4["first_cycle"] is None, "a differing hour is named by index and does not invent a cycle difference")
    farm5 = copy.deepcopy(base)
    farm5["ticks"] = 1001
    check(not compare_docs(base, farm5)["identical"], "a different tick count is DIFFERENT")
    farm6 = copy.deepcopy(base)
    farm6["deposit"] = 10000000
    c6 = compare_docs(base, farm6)
    check(not c6["identical"] and not c6["sections"]["deposit"]["equal"], "1.0e7 and 10000000 are different JSON: the type is part of the identity, in the section itself")
    old = {k: v for k, v in base.items() if k not in SOFT}                                         # a document older than T-582 / T-594
    c7 = compare_docs(old, copy.deepcopy(base))
    check(c7["identical"] and c7["soft_absent_locally"] == ["swap", "static", "driver"], "keys the older local document lacks are reported, not counted as a difference")
    for key in HARD + SOFT:                                                                        # EVERY compared key is load-bearing: a change in any one of them is DIFFERENT
        fz = copy.deepcopy(base)
        fz[key] = dict(fz[key], changed=1) if isinstance(fz[key], dict) else [fz[key], "changed"]
        cz = compare_docs(base, fz)
        check(not cz["identical"] and not cz["sections"][key]["equal"] and not cz["whole"]["equal"], "a change in the key %r alone makes the documents DIFFERENT" % key)
    fy = copy.deepcopy(base)
    fy["extra_key"] = 1
    check(not compare_docs(base, fy)["whole"]["equal"], "a key the compared list does not name still breaks the whole-document digest (nothing is silently skipped)")
    fm = copy.deepcopy(base)
    fm["seconds"], fm["peak_memory_mb"] = 1.0, 1.0
    check(compare_docs(base, fm)["whole"]["equal"] and compare_docs(old, copy.deepcopy(base))["whole"]["equal"], "only seconds and peak memory (and soft keys the older local document lacks) are excluded from the whole-document digest")
    check(set(HARD) | set(SOFT) | set(MACHINE) == set(DOC_KEYS) and not (set(HARD) & set(SOFT)) and MACHINE == ("seconds", "peak_memory_mb"), "every key of the document is compared or is one of the two machine numbers")
    check(first_diff_index([1, 2], [1, 2]) is None and first_diff_index([], [5]) == 0 and first_diff_index([1, 2, 3], [1, 9, 3]) == 1, "first_diff_index on its boundaries")
    check(canon({"b": 1, "a": [1.0, 2]}) == '{"a":[1.0,2],"b":1}' and digest({"a": 1}) == hashlib.sha256(b'{"a":1}').hexdigest(), "canon / digest")
    # ---- the document builder against run_history's own keys, and the farm-side arithmetic
    src_keys = _src_doc_keys()
    check(src_keys == list(DOC_KEYS), "DOC_KEYS equals the keys of the dict run_history writes (read from its source): %s" % src_keys)
    import t354_short_ladder as S
    e0 = int(dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    curves = {"long": {"hour_epoch": [e0 + 3600 * i for i in range(6)], "floating_close": [0, -5.0, -2.0, 0, 0, 0], "floating_min": [0, -7.0, -3.0, 0, 0, 0], "margin_close": [10.0] * 6},
              "short": {"hour_epoch": [e0 + 3600 * i for i in range(6)], "floating_close": [0, 1.0, 1.0, 0, 0, 0], "floating_min": [0, 0.5, 0.5, 0, 0, 0], "margin_close": [10.0] * 6}}
    cycles = [{"direction": 1, "levels": 2, "open_time": "2020-01-01 00:00:00", "close_time": "2020-01-01 04:00:00", "lifetime_hours": 4.0, "profit": 3.0, "closed": True, "close_reason": None, "extra": 5},
              {"direction": -1, "levels": 1, "open_time": "2020-01-01 01:00:00", "close_time": "2020-01-01 05:00:00", "lifetime_hours": 4.0, "profit": 1.5, "closed": True}]
    res = {"job": {"sym": "AUDCAD", "d0": "2010-05-20", "d1": "2014-12-01", "catalog": "T215_PASSPORT_AUDCAD", "run_id": "deadbeef", "deposit": 1.0e7, "swap": "on", "static": True, "interleaved": False,
                   "sub": "static"}, "effective": {"config_patch": {"use_adx_gate": False, "x": 1}, "arm": "f_9"}, "curves": curves, "cycles": cycles, "stop_out": {"outcome": {}},
           "tick_count": 12345, "seconds": 55.5, "peak_memory_mb": 777.0, "riskoff_stats": None}
    doc = build_document(res)
    check(list(doc.keys()) == list(DOC_KEYS), "the built document has the keys of run_history in its order: %s" % list(doc.keys()))
    check(doc["arm"] == "f_9" and doc["static"] is True and doc["driver"] == "per_side" and doc["ticks"] == 12345 and doc["cycles_n"] == len(doc["leg"]["cycles"]) == 2 and doc["deposit"] == 1.0e7, "built document: arm, static, driver, ticks, cycles_n")
    check(doc["leg"] == S.leg_of({"payload": {"hourly_curves": curves, "cycles": cycles}}), "the leg is leg_of's answer on the result, not a re-implementation")
    check(doc["cycles_raw"][0]["close_reason"] is None and "extra" not in doc["cycles_raw"][0] and len(doc["cycles_raw"][0]) == 8, "cycles_raw keeps CYCLE_KEYS only (a missing key is None)")
    check(doc["sides"]["long"]["floating_min"] == [0.0, -7.0, -3.0, 0.0, 0.0, 0.0] and doc["leg_min"]["hours"] != doc["leg"]["hours"], "sides and leg_min come from the same curves; the minimum leg is not the close leg")
    res2 = dict(res, effective={"config_patch": {}, "arm": ""}, job=dict(res["job"], interleaved=True, static=False))
    d2 = build_document(res2)
    check(d2["arm"] == "control" and d2["config_patch"] == {} and d2["driver"] == "interleaved" and d2["static"] is False, "no arm is 'control', an interleaved job says so")
    try:
        build_document(dict(res, curves={"long": {}, "short": {}}, cycles=[]))
        check(False, "a result with no hourly curves must be refused")
    except SystemExit:
        pass
    W.selftest_checks(check)                                                                      # the farm side's pure functions (also run by t614_farm_worker.py --self-test)
    fp = fleet_plan({"early per_side": 10885.0, "mid per_side": 22187.0}, 183459.0)
    check([(f, n) for f, _pk, _pr, n in fp] == [("early per_side", 13), ("mid per_side", 6)], "fleet_plan: 183459 MB at 10885 x 1.15 -> 13 workers, at 22187 x 1.15 = 25515 -> 6: %s" % fp)
    check(abs(fp[1][2] - 22187.0 * 1.15) < 1e-6 and fp[1][1] == 22187.0, "fleet_plan: the price is the measured peak times the margin")
    # ---- the tape resolver: the exact/covering choice with the cache's own functions on a fake cache
    with tempfile.TemporaryDirectory() as td:
        _fake_cache(td)
        got = needed_files("AAABBB", "2010-05-20", "2014-12-01", td, "USDCCC", "H1", 60)
        names = [(g["kind"], g["rel"]) for g in got]
        check(("ticks", "AAABBB_2010-05-01_2015-02-01_bbbbbbbbbbbbbbbb.parquet") in names and ("ticks", "USDCCC_2008-01-01_2015-03-01_dddddddddddddddd.parquet") in names, "the smallest covering window wins: %s" % names)
        check(not any(r.startswith("AAABBB_2010-05-01_2015-03-01") or r.startswith("AAABBB_2012") for _k, r in names), "the wider and the non-covering windows are not shipped")
        check(not any(r.startswith("AAABBB_2010-05-01_2014-12-10") for _k, r in names), "a window that ends inside the 21-day grace tail is not a covering window")
        check(("rates", "AAABBB_H1_2010-05-03_2014-12-23_eeeeeeeeeeeeeeee_rates.parquet") in names and names[-1] == ("meta", "pip_sizes.json"), "the smallest covering rates file; pip_sizes.json last")
        check([k for k, _r in names].count("quality") == 2, "a quality report for each tape window")
        check(len({g["rel"] for g in got}) == len(got), "no file twice")
        ex = expected_choice(got)
        check(choice_agrees([("ticks", "AAABBB_2010-05-01_2015-02-01_bbbbbbbbbbbbbbbb.parquet", "AAABBB"), ("rates", "AAABBB_H1_2010-05-03_2014-12-23_eeeeeeeeeeeeeeee_rates.parquet", "AAABBB")], ex)[0]
              and not choice_agrees([("ticks", "AAABBB_2010-05-01_2015-03-01_aaaaaaaaaaaaaaaa.parquet", "AAABBB"), ("rates", "AAABBB_H1_2010-05-03_2014-12-23_eeeeeeeeeeeeeeee_rates.parquet", "AAABBB")], ex)[0]
              and not choice_agrees([], ex)[0], "choice_agrees: the farm's choice must be inside the predicted set and non-empty")
        try:
            needed_files("AAABBB", "2001-01-01", "2002-01-01", td, None, "H1", 60)
            check(False, "a window with no covering tape must raise")
        except FileNotFoundError:
            pass
        # ---- transfer with verification on a fake farm: a damaged copy is caught, a verified file is skipped
        fake = LocalFarm(os.path.join(td, "farm"))
        man = {"files": {}, "batches": []}
        ents = [{"path": g["path"], "rel": g["rel"], "bytes": g["bytes"]} for g in got]
        mp = os.path.join(td, "man.json")
        r1 = transfer_batch(fake, ents, "/c", man, "t1", out=lambda m: None, man_path=mp)
        check(len(r1["sent"]) == len(ents) and not r1["bad"] and all(man["files"][e["rel"]]["verified"] for e in ents), "transfer: every file arrives and is verified")
        r2 = transfer_batch(fake, ents, "/c", man, "t2", out=lambda m: None, man_path=mp)
        check(not r2["sent"] and len(r2["skipped"]) == len(ents), "transfer: a verified file with the same size and mtime is skipped")
        fake2 = LocalFarm(os.path.join(td, "farm2"))
        fake2.corrupt = {ents[0]["rel"]}
        man2 = {"files": {}, "batches": []}
        r3 = transfer_batch(fake2, ents, "/c", man2, "t3", out=lambda m: None, man_path=mp)
        check(r3["bad"] == [ents[0]["rel"]] and man2["files"][ents[0]["rel"]]["verified"] is False and len(r3["sent"]) == len(ents) - 1, "transfer: a damaged copy fails the sha256 check and is marked not verified")
        fake3 = LocalFarm(os.path.join(td, "farm3"), free=int(25e9))
        try:
            transfer_batch(fake3, ents, "/c", {"files": {}, "batches": []}, "t4", out=lambda m: None, man_path=mp, min_free_gb=30.0)
            check(False, "a farm volume with less than 30 GB left must be refused")
        except SystemExit:
            pass
        ents_big = [dict(e, bytes=int(40e9)) for e in ents[:1]]
        try:
            transfer_batch(LocalFarm(os.path.join(td, "farm4"), free=int(50e9)), ents_big, "/c", {"files": {}, "batches": []}, "t5", out=lambda m: None, man_path=mp, min_free_gb=30.0)
            check(False, "40 GB into 50 GB free leaves under 30 GB: refused")
        except SystemExit:
            pass
        os.utime(ents[0]["path"], (1, 1))
        r4 = transfer_batch(fake, ents, "/c", man, "t6", out=lambda m: None, man_path=mp)
        check(r4["sent"] == [ents[0]["rel"]], "transfer: a local file that changed (mtime) is sent again, the others stay skipped")
    # ---- tree comparison and the parsers of the farm's answers
    L = {"python_bridge/a.py": "1" * 64, "python_bridge/b.py": "2" * 64, "scripts/x.py": "3" * 64}
    Fm = {"python_bridge/a.py": "1" * 64, "python_bridge/b.py": "9" * 64, "python_bridge/z.py": "4" * 64}
    d = diff_trees(L, Fm)
    check(d == {"missing": ["scripts/x.py"], "extra": ["python_bridge/z.py"], "different": ["python_bridge/b.py"]}, "diff_trees: missing / extra / different")
    check(tree_digest(L) == tree_digest(dict(reversed(list(L.items())))) and tree_digest(L) != tree_digest(Fm), "tree digest ignores the order of keys, not the content")
    check(parse_sha_lines("%s  python_bridge/a.py\nnoise\n%s  scripts/x.py\n" % ("a" * 64, "b" * 64)) == {"python_bridge/a.py": "a" * 64, "scripts/x.py": "b" * 64}, "parse_sha_lines reads sha256sum output and nothing else")
    v = parse_verify("t1.parquet: FAILED\nsha256sum: WARNING: 1 computed checksum did NOT match\nRC=1\n", ["t1.parquet", "t2.parquet"])
    check(v == {"t1.parquet": False, "t2.parquet": True}, "parse_verify: the file named FAILED is bad, the others are OK: %s" % v)
    v2 = parse_verify("sha256sum: t3.parquet: No such file or directory\nRC=1\n", ["t3.parquet", "t4.parquet"])
    check(v2["t3.parquet"] is False, "parse_verify: a missing file is bad")
    check(parse_verify("", ["a"]) == {"a": False}, "parse_verify: no RC line means the checker did not run - nothing is OK")
    check(parse_verify("RC=0\n", ["a"]) == {"a": True} and parse_verify("RC=9\n", ["a"]) == {"a": False}, "parse_verify: RC=0 is OK, a non-zero RC with no file named is not")
    # ---- the scripts that go to the farm
    s = sched_start_script(6)
    check("\r" not in s and "setsid nohup bash -c 'exec nice -n 5 " in s and s.count("&\n") == 1 and "< /dev/null &" in s and "&& setsid" not in s and s.rstrip().endswith("echo started"), "scheduler start: no CR, one background line with all channels redirected, never `cd X && setsid`")
    check("--max-workers 6" in s and "--reserve-mb 20480" in s and FARM_ROOT in s, "scheduler start carries the fleet cap and the reserve")
    st = status_script()
    check("\r" not in st and "sched_state.json" in st and "free -m" in st and ".failed.json" in st, "status script reads the state, failures and memory")
    sw = sync_script_swap("T")
    check(sw.index("mv python_bridge python_bridge_old.T") < sw.index("mv python_bridge_new python_bridge") and "rm " not in sw and "\r" not in sw, "the swap keeps the old tree and never deletes")
    check(cr_free("a\r\nb\rc") == "a\nb\nc", "cr_free strips every carriage return")
    # ---- names
    check(doc_stem("USDJPY", "f_1", "2010-05-20", "2014-12-01") == "USDJPY_f_1_2010-05-20_2014-12-01" and doc_stem("USDJPY", "", "a", "b") == "USDJPY_a_b", "document stem as hist_path spells it")
    import t485_reserve as R
    check(doc_stem("USDJPY", "f_1", "2010-05-20", "2014-12-01") + ".json.gz" == os.path.basename(R.hist_path("USDJPY", "2010-05-20", "2014-12-01", "f_1", "pool")), "the stem equals the file name of t485_reserve.hist_path")
    check(farm_doc_path("static", "USDJPY", "f_1", "a", "b", base="/x").replace("\\", "/") == "/x/static/USDJPY_f_1_a_b.farm.json.gz", "the farm document carries the farm marker and the sub directory (the same stem exists in pool and static)")
    check(era_window("early") == ("2010-05-20", "2014-12-01") and era_window("mid") == ("2015-01-20", "2022-05-01") and era_window("2011-01-01..2012-01-01") == ("2011-01-01", "2012-01-01"), "era windows")
    check(set(PAIRS) == {"AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY"} and GRACE_DAYS == 21 and BARS_LOOKBACK == 400 and HIST_DEPOSIT == R.HIST_DEPOSIT, "constants agree with the run_history side")
    import t470_history as H
    check(H.GRACE_DAYS == GRACE_DAYS, "GRACE_DAYS equals t470_history.GRACE_DAYS")
    j = make_job("USDJPY", "2010-05-20", "2014-12-01", arm="f_1", config_patch={"max_spread": 50}, static=True, sub="static", catalog="T215_PASSPORT_USDJPY", run_id="93db825a",
                 card={"name": "USDJPY_x_93db825a.json.gz", "sha": "c" * 64})
    check(j["config_patch"] == {"max_spread": 50} and j["static"] and j["key"].startswith("static__USDJPY_f_1_2010-05-20_2014-12-01_") and j["cache_dir"] == FARM_CACHE and j["deposit"] == HIST_DEPOSIT, "make_job: the job carries the patch as given (the worker adds the static switch), the sub in its key")
    j2 = make_job("USDJPY", "2010-05-20", "2014-12-01", arm="f_1", config_patch={"max_spread": 50}, static=False, sub="static", catalog="T215_PASSPORT_USDJPY", run_id="93db825a", card={"name": "n", "sha": "c" * 64})
    check(j["key"] != j2["key"], "the same stem with another static flag is another job (the identity hash is part of the key)")
    # ---- a document with an injection sidecar is not a triple: the farm path cannot rebuild it from the document alone
    with tempfile.TemporaryDirectory() as td:
        dp = os.path.join(td, "USDJPY_d1_f_1_2010-05-20_2014-12-01.json.gz")
        open(dp, "wb").close()
        check(injection_sidecars(dp) == [], "no sidecar, no injection")
        with open(dp + ".t601.json", "w") as fh:
            json.dump({"info": {"arm": "b1"}, "patch": {"a": 1}, "skipped": False}, fh)
        check(injection_sidecars(dp) == [], "a sidecar that only records the config patch (the b1 arm) is not an injection")
        with open(dp + ".t601.json", "w") as fh:
            json.dump({"info": {"arm": "d1"}, "tables": {"buy": [1.0]}, "lot_served": {}}, fh)
        check([os.path.basename(x) for x in injection_sidecars(dp)] == ["USDJPY_d1_f_1_2010-05-20_2014-12-01.json.gz.t601.json"], "the sidecar of the knee-table injector (tables, lot_served) is found")
        with open(dp + ".t601.json", "w") as fh:
            fh.write("{not json")
        check(len(injection_sidecars(dp)) == 1, "a sidecar that cannot be read is treated as an injection record")
        with open(dp + ".t601.json", "w") as fh:
            json.dump({"engines": 2}, fh)
        try:
            job_from_document({"symbol": "USDJPY", "window": ["2010-05-20", "2014-12-01"], "catalog": "C", "run_id": "93db825a", "arm": "d1_f_1", "config_patch": {"a": 1}}, "t601", path=dp)
            check(False, "a document with an injection sidecar must be refused as a job")
        except ValueError as e:
            check("changed in process" in str(e), "the refusal says why: %s" % e)
    # ---- the measured part of the report
    mrow = lambda tag, d0, il, peak, ls, fs: {"tag": tag, "rel": "x", "why": "w", "valid": True, "job": {"sym": "USDJPY", "d0": d0, "d1": "z", "arm": "a", "static": False, "interleaved": il},   # noqa: E731
                                              "cmp": dict(c, machine={"seconds": (ls, fs), "peak_memory_mb": (peak - 500.0, peak)}), "farm_meta": {"maxrss_mb": peak}, "farm_doc_ticks": 5}
    tl = tail_lines([mrow("A", "2010-05-20", False, 10885.0, 150.0, 165.0), mrow("G", "2015-01-20", False, 22187.0, 280.0, 280.0)],
                    {"batches": [{"bytes": 2e9, "total_s": 100.0, "s_per_gb": 50.0}, {"bytes": 1e9, "total_s": 120.0, "s_per_gb": 120.0}]}, 183459.0)
    ttl = chr(10).join(tl)
    check("farm / local wall time over the 2 counted jobs: min 1.00, median 1.05, max 1.10" in ttl, "tail: wall-time ratios of the counted jobs: %s" % [x for x in tl if "wall time" in x])
    check("early (4.5 y) per_side" in ttl and "= 13 workers alone" in ttl and "mid (7.3 y) per_side" in ttl and "= 6 workers alone" in ttl and "= 6 workers if every one is priced as the dearest" in ttl, "tail: the fleet per family and the mixed fleet bounded by the dearest")
    check("TRANSFER OF THE TAPES: 2 batches, 3.00 GB, 220 s" in ttl and "slowest batch 120 s per GB, fastest 50 s per GB" in ttl, "tail: the transfer line from the manifest")
    # ---- the report writer: provenance line, verdict lines and the first differing cycle
    rows = [{"tag": "A", "rel": "pool/x.json.gz", "why": "test", "job": {"sym": "USDJPY", "d0": "2010-05-20", "d1": "2014-12-01", "arm": "f_1", "static": False, "interleaved": False},
             "cmp": c2, "local_mtime": 0, "farm_meta": {"maxrss_mb": 1.0}, "local_doc_ticks": 1000, "farm_doc_ticks": 1000, "choice_ok": True, "choice_text": "t"},
            {"tag": "B", "rel": "pool/y.json.gz", "why": "test", "job": {"sym": "USDJPY", "d0": "2010-05-20", "d1": "2014-12-01", "arm": "", "static": False, "interleaved": True},
             "cmp": c, "local_mtime": 0, "farm_meta": {"maxrss_mb": 1.0}, "local_doc_ticks": 1000, "farm_doc_ticks": 1000, "choice_ok": False, "choice_text": "t"},
            {"tag": "D", "rel": "t601/z.json.gz", "why": "hidden injection", "valid": False, "job": {"sym": "USDJPY", "d0": "2010-05-20", "d1": "2014-12-01", "arm": "d1", "static": True, "interleaved": False},
             "cmp": c2, "local_mtime": 0, "farm_meta": {"maxrss_mb": 1.0}, "local_doc_ticks": 1000, "farm_doc_ticks": 1000, "choice_ok": True, "choice_text": "t"}]
    txt = render_parity(rows, {"prov": "written now", "tree": "a" * 64, "farm_versions": {"python": "3.12", "numpy": "1.26", "pandas": "2", "pyarrow": "24"}, "lab_versions": lab_versions(), "tail": ["TAIL LINE"]})
    lines = txt.split("\n")
    check(lines[1].startswith(PROV + ": ") and PROV == "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415)), "report: line 2 opens with the Cyrillic provenance word")
    check("VERDICT: DIFFERENT" in txt and "VERDICT: BIT-IDENTICAL" in txt and "FIRST DIFFERING CYCLE: index 1" in txt and "SUMMARY: 1 of 2 triples bit-identical." in txt and "DISAGREES" in txt and "TAIL LINE" in txt, "report: verdicts, the first differing cycle, the summary, the tape-resolution line")
    check("NEGATIVE CONTROL (not counted) D" in txt and "NEGATIVE CONTROL D: DIFFERENT (t601/z.json.gz) - hidden injection" in txt and txt.count("TRIPLE ") == 2, "report: a negative control is shown, named, and kept out of the count")
    glyphs = "".join(chr(g) for g in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))                 # typographic minus, multiplication sign, approx, le, ge, plus-minus: built by code
    with io.open(os.path.abspath(__file__), encoding="utf-8") as fh:
        src = fh.read()
    with io.open(W.__file__, encoding="utf-8") as fh:                      # the worker's real file (a mutation copy of this script lives in a temporary tree without it)
        wsrc = fh.read()
    check(not [ch for ch in txt + src + wsrc if ch in glyphs], "ASCII-only math: no typographic minus, multiplication sign, approx, le/ge or plus-minus in the report or in the two scripts")
    phrase = "".join(chr(c) for c in (0x434, 0x43E, 0x445, 0x43E, 0x434)) + "/" + "".join(chr(c) for c in (0x43F, 0x43E, 0x43B))
    check(phrase not in src and phrase not in txt, "lint: the Russian income/floor phrase is nowhere")
    check("table:ok" in src.split("from __future__", 1)[0], "lint: the table:ok comment sits near the top")
    check(len({t for t, _r, _w, _v in PARITY}) == len(PARITY) and any("noopI" in r for _t, r, _w, _v in PARITY) and any(r.startswith("static/") and _v for _t, r, _w, _v in PARITY) and any(r.startswith("pool/USDJPY_f_") and _v for _t, r, _w, _v in PARITY),
          "the parity set holds an adaptive f_ candidate, an interleaved document and a static twin, each tag once")
    check([t for t, _r, _w, v in PARITY if not v] == ["D"] and sum(1 for _t, _r, _w, v in PARITY if v) == 6, "the parity set: six triples and one negative control (D, the T-601 lot table)")
    # ---- gaps found by the mutants of 19.10: types, boundaries and the parts of a rule the earlier checks did not separate
    check(first_diff_index([1.0], [1]) == 0 and first_diff_index([1, 2], [9, 2]) == 0 and first_diff_index([1, 2, 3], [1, 2, 4]) == 2, "first_diff_index: element 0 is compared, 1.0 and 1 differ, the last element is compared")
    for key, val in (("static", 0), ("driver", "per_side "), ("swap", 1)):
        fq = copy.deepcopy(base)
        fq[key] = val
        check(not compare_docs(base, fq)["identical"] and not compare_docs(base, fq)["sections"][key]["equal"], "soft key %s: 0 against False (or a changed string) is DIFFERENT, the comparison is by canonical JSON" % key)
    check(not compare_docs(base, dict(copy.deepcopy(base), extra_key=1))["identical"], "a key outside the compared lists makes the verdict DIFFERENT through the whole-document digest")
    res3 = dict(res, cycles=cycles + [{"direction": 1, "levels": 1, "open_time": "2020-01-01 02:00:00", "close_time": None, "lifetime_hours": 0.0, "profit": 0.0, "closed": False}])
    d3 = build_document(res3)
    check(d3["cycles_n"] == len(d3["leg"]["cycles"]) and d3["cycles_n"] != len(res3["cycles"]) and len(d3["cycles_raw"]) == 3, "cycles_n counts the leg's cycles (closed ones), cycles_raw keeps all three")
    mrow2 = lambda tag, d0, il, peak, ls, fs, valid=True: dict(mrow(tag, d0, il, peak, ls, fs), valid=valid)                  # noqa: E731
    tl2 = chr(10).join(tail_lines([mrow2("A", "2010-05-20", False, 10000.0, 100.0, 100.0), mrow2("B", "2010-05-20", False, 12000.0, 100.0, 100.0),
                                   mrow2("D", "2010-05-20", False, 11000.0, 100.0, 900.0, valid=False)], {}, 183459.0))
    check("early (4.5 y) per_side  peak    12000 MB" in tl2 or "peak    12000 MB" in tl2, "tail: the family peak is the LARGEST farm peak of its jobs: %s" % [x for x in tl2.split(chr(10)) if "peak" in x])
    check("over the 2 counted jobs: min 1.00, median 1.00, max 1.00" in tl2, "tail: the negative control (valid False) is not in the wall-time ratios: %s" % [x for x in tl2.split(chr(10)) if "wall time" in x])
    check(parity_exit([{"cmp": c, "valid": True}, {"cmp": c2, "valid": False}]) == 0 and parity_exit([{"cmp": c, "valid": True}, {"cmp": c2, "valid": True}]) == 1
          and parity_exit([{"cmp": None, "valid": True}]) == 1 and parity_exit([{"cmp": c, "valid": True}, {"cmp": None, "valid": False}]) == 0, "parity_exit: a counted triple that differs or has no result fails; the negative control never decides")
    v3 = parse_verify("t1.parquet: FAILED" + chr(10), ["t1.parquet", "t2.parquet"])
    check(v3 == {"t1.parquet": False, "t2.parquet": False}, "parse_verify: a FAILED line with no RC line means the check did not finish: nothing is OK")
    v4 = parse_verify("sha256sum: t3.parquet: No such file or directory" + chr(10) + "RC=1" + chr(10), ["t3.parquet", "t4.parquet"])
    check(v4 == {"t3.parquet": False, "t4.parquet": True}, "parse_verify: a missing file is bad and the other file is OK: %s" % v4)
    sa = {"python_bridge/a.py": "1" * 64}
    check(tree_digest(sa) != tree_digest({"python_bridge/a.py": "2" * 64}), "tree digest: the same paths with another content give another digest")
    cx = code_check(sa, {"python_bridge/a.py": "2" * 64}, tree_digest(sa)[:12])
    cy = code_check(sa, {"python_bridge/a.py": "2" * 64}, tree_digest({"python_bridge/a.py": "2" * 64})[:12])
    check(cx["report_covers"] and not cx["farm_equal"] and not cy["report_covers"], "code_check: the report must name the LOCAL tree, not the farm's")
    with tempfile.TemporaryDirectory() as td:
        rp = os.path.join(td, "r.txt")
        with open(rp, "w") as fh:
            fh.write("the digest 111111111111 of something else, then (tree digest b7af381928b9)." + chr(10))
        check(report_tree_digest(rp) == "b7af381928b9", "report_tree_digest reads the phrase 'tree digest', not any digest")
    ents_x = [{"path": __file__, "rel": "x.bin", "bytes": int(500e9)}]
    try:
        transfer_batch(LocalFarm("/nonexistent", free=int(535e9)), ents_x, "/c", {"files": {}, "batches": []}, "t7", out=lambda m: None, man_path=os.devnull, min_free_gb=30.0)
        check(False, "500 GB into 535 GB free leaves the floor but under 10 percent of headroom: refused")
    except SystemExit:
        pass
    wjobs = {"a.json": {"est_mb": 20000, "d0": "x", "d1": "y"}}
    check(W.next_start(["a.json"], {}, {"x|y|ps": [30000.0]}, 52000, 20480, 6, 100.0, 0.0, wjobs.get) is None and W.next_start(["a.json"], {}, {}, 52000, 20480, 6, 100.0, 0.0, wjobs.get) is not None,
          "farm side: a peak seen in the family (1.15 x 30000 = 34500) refuses a start that the bare estimate (20000) would allow at 52000 MB free")
    check(default_est_mb("2010-05-20", "2014-12-01") == 14964 and default_est_mb("2015-01-20", "2022-05-01") == 27369
          and default_est_mb("2010-01-01", "2022-12-31") > 40000 and default_est_mb("2010-01-01", "2015-01-01") == 14964 and default_est_mb("2010-01-01", "2015-01-02") == 14964 and default_est_mb("2010-01-01", "2015-01-03") == 27369,
          "default_est_mb: the largest measured early peak 13012 x 1.15 = 14964 up to five years, the mid peak 23799.5 x 1.15 = 27369, proportional beyond 7.3 years")
    check(default_est_mb("2010-05-20", "2014-12-01") >= EARLY_PEAK_MB and default_est_mb("2015-01-20", "2022-05-01") >= MID_PEAK_MB, "default_est_mb is never under a measured peak of its window size")
    check(W.fleet_size(183369, default_est_mb("2010-05-20", "2014-12-01")) == 10 and W.fleet_size(183369, default_est_mb("2015-01-20", "2022-05-01")) == 5,
          "the fleet at 183369 MB with the 20 GB reserve: 10 early workers, 5 mid workers")
    check(plan_jobs.__code__.co_names.count("default_est_mb") == 1, "plan_jobs prices a job that names no est_mb")
    # ---- the end of a waited run through a stubbed transfer: a finished job whose result does not arrive or does not match its sha256 is LOUD (reader U6, 19.10)
    import gzip as _gz
    import pickle as _pk
    blob = _gz.compress(_pk.dumps(dict(res, maxrss_mb=1.0, chosen=[], card_sha="x", types=None), protocol=4))
    sha_ok = hashlib.sha256(blob).hexdigest()

    class _ColFarm:
        root = "/r"

        def __init__(self, metas, files):
            self.metas, self.files = metas, files

        def run(self, script, timeout=0):
            if ".failed.json" in script:
                return 0, json.dumps({"rc": 1, "error": "CacheMiss: boom", "wall_s": 2.0})
            return 0, chr(10).join("META %s.meta.json %s" % (k, json.dumps(m)) for k, m in self.metas.items())

        def get_files(self, src, names, dst_dir):
            os.makedirs(dst_dir, exist_ok=True)
            got = []
            for n in names:
                if n in self.files:
                    with open(os.path.join(dst_dir, n), "wb") as fh:
                        fh.write(self.files[n])
                    got.append(n)
            return got
    with tempfile.TemporaryDirectory() as td:
        said = []

        def settle_case(tag, metas, files, keys=None, done=None, failed=()):
            base, rawd = os.path.join(td, tag, "pool"), os.path.join(td, tag, "raw")
            del said[:]
            rc_ = settle(_ColFarm(metas, files), keys or sorted(metas), done if done is not None else set(metas), set(failed), out=said.append, base=base, raw=rawd)
            return rc_, base, rawd
        rc1, b1, r1 = settle_case("good", {"kg": {"result_sha256": sha_ok}}, {"kg.result.pkl.gz": blob})
        check(rc1 == 0 and os.path.exists(farm_doc_path("static", "AUDCAD", "f_9", "2010-05-20", "2014-12-01", b1)) and not any("FAILED" in m for m in said), "settle: a result that arrives and matches its sha256 gives exit 0 and a document")
        rc2, b2, r2 = settle_case("sha", {"kb": {"result_sha256": "0" * 64}}, {"kb.result.pkl.gz": blob})
        check(rc2 == 1 and "FAILED kb (sha mismatch)" in said and not os.path.exists(farm_doc_path("static", "AUDCAD", "f_9", "2010-05-20", "2014-12-01", b2))
              and os.path.exists(os.path.join(r2, "kb.collect_failed.json")) and os.path.exists(os.path.join(r2, "kb.result.pkl.gz.bad")) and not os.path.exists(os.path.join(r2, "kb.result.pkl.gz")),
              "settle: a result that fails its sha256 is FAILED (sha mismatch), exit 1, a record on disk, no document, the damaged copy set aside: %s" % said)
        rc3, b3, r3 = settle_case("miss", {"km": {"result_sha256": sha_ok}}, {})
        check(rc3 == 1 and "FAILED km (result missing)" in said and os.path.exists(os.path.join(r3, "km.collect_failed.json")) and not os.path.exists(farm_doc_path("static", "AUDCAD", "f_9", "2010-05-20", "2014-12-01", b3)),
              "settle: a finished job whose result never arrives is FAILED (result missing), exit 1, a record on disk, no document: %s" % said)
        with open(os.path.join(r3, "km.collect_failed.json"), encoding="utf-8") as fh:
            rec = json.load(fh)
        check(rec["key"] == "km" and rec["reason"] == "result missing" and rec["at"], "settle: the record on disk names the key, the reason and the time")
        rc4, b4, r4 = settle_case("mixed", {"kg": {"result_sha256": sha_ok}, "kb": {"result_sha256": "0" * 64}}, {"kg.result.pkl.gz": blob, "kb.result.pkl.gz": blob})
        check(rc4 == 1 and "FAILED kb (sha mismatch)" in said and os.path.exists(farm_doc_path("static", "AUDCAD", "f_9", "2010-05-20", "2014-12-01", b4)), "settle: one bad result fails the run but the good document is still written")
        rc6, _b6, r6_ = settle_case("nometa", {}, {}, keys=["kx"], done={"kx"})
        check(rc6 == 1 and "FAILED kx (result missing)" in said and os.path.exists(os.path.join(r6_, "kx.collect_failed.json")), "settle: a key the wait called done but the farm lists no meta for is FAILED (result missing), not a success: %s" % said)
        rc7, _b7, _r7 = settle_case("farmfail", {}, {}, keys=["kf"], done=set(), failed={"kf"})
        check(rc7 == 1 and any(m.startswith("FAILED kf: rc=1 CacheMiss: boom") for m in said), "settle: a farm-side failure prints its record and exits 1: %s" % said)
        pr = {}
        collect(_ColFarm({"kz": {"result_sha256": sha_ok}}, {}), keys={"kz"}, out=lambda m: None, base=os.path.join(td, "cz", "pool"), raw=os.path.join(td, "cz", "raw"), problems=pr)
        pr2 = {}
        collect(_ColFarm({"kz": {"result_sha256": "1" * 64}}, {"kz.result.pkl.gz": blob}), keys={"kz"}, out=lambda m: None, base=os.path.join(td, "cy", "pool"), raw=os.path.join(td, "cy", "raw"), problems=pr2)
        check(pr == {"kz": "result missing"} and pr2 == {"kz": "sha mismatch"}, "collect: reports a missing result and a sha mismatch through `problems`: %s %s" % (pr, pr2))
        rc5, _b5, _r5 = settle_case("unfinished", {}, {}, keys=["ku"], done=set())
        check(rc5 == 1 and any(m.startswith("NOT FINISHED") for m in said), "settle: a key with neither a result nor a failure record is NOT FINISHED, exit 1")
    # ---- gaps the reader found (T614_reader_recount U4, U7): a manifest whose size is stale, the median of an even number of ratios
    with tempfile.TemporaryDirectory() as td:
        fk = LocalFarm(os.path.join(td, "farmz"))
        lp = os.path.join(td, "t2.bin")
        with open(lp, "wb") as fh:
            fh.write(b"a" * 500)
        e2 = [{"path": lp, "rel": "t2.bin", "bytes": 500}]
        mn = {"files": {}, "batches": []}
        mp3 = os.path.join(td, "m3.json")
        transfer_batch(fk, e2, "/c", mn, "y1", out=lambda m: None, man_path=mp3)
        with open(lp, "wb") as fh:
            fh.write(b"b" * 600)                                                                 # the local file is replaced by a longer one ...
        mn["files"]["t2.bin"]["mtime"] = os.stat(lp).st_mtime                                    # ... with the mtime the stale manifest holds
        with open(os.path.join(fk.p("/c"), "t2.bin"), "wb") as fh:
            fh.write(b"c" * 600)                                                                 # ... and the farm file was replaced out of band by another 600 bytes
        e2[0]["bytes"] = 600
        r9 = transfer_batch(fk, e2, "/c", mn, "y2", out=lambda m: None, man_path=mp3)
        check(r9["sent"] == ["t2.bin"] and not r9["skipped"], "transfer: a stale manifest size (500 against a 600-byte local file) is not trusted even when the farm holds 600 bytes: the file is sent again")
    tl3 = chr(10).join(tail_lines([mrow2("A", "2010-05-20", False, 10000.0, 100.0, 80.0), mrow2("B", "2010-05-20", False, 10000.0, 100.0, 90.0), mrow2("C", "2010-05-20", False, 10000.0, 100.0, 100.0),
                                   mrow2("D", "2010-05-20", False, 10000.0, 100.0, 110.0)], {}, 183459.0))
    check("min 0.80, median 0.95, max 1.10" in tl3, "tail: the median of four ratios is the mean of the two middle ones: %s" % [x for x in tl3.split(chr(10)) if "wall time" in x])
    # ---- resume by key, the exit code of a run, the code check through a fake farm, and the defaults the tests above pass explicitly
    with tempfile.TemporaryDirectory() as td:
        jb = {"sub": "pool", "sym": "AAABBB", "d0": "2010-05-20", "d1": "2014-12-01", "arm": "q1", "config_patch": {"a": 1}, "static": False, "interleaved": False, "swap": "on",
              "catalog": "CATX", "run_id": "abcdef1234"}
        check(already_written(jb, td) is None, "resume: no document, nothing to skip")
        dd = {"catalog": "CATX", "run_id": "abcdef12", "config_patch": {"a": 1}, "static": False, "driver": "per_side", "swap": "on"}
        write_document(dd, farm_doc_path("pool", "AAABBB", "q1", "2010-05-20", "2014-12-01", td))
        check(already_written(jb, td) is not None, "resume: a document that answers the job is skipped")
        for fld, val in (("run_id", "ffffffff"), ("config_patch", {"a": 2}), ("catalog", "CATY"), ("static", True), ("driver", "interleaved"), ("swap", "off")):
            write_document(dict(dd, **{fld: val}), farm_doc_path("pool", "AAABBB", "q1", "2010-05-20", "2014-12-01", td))
            check(already_written(jb, td) is None, "resume: a document with another %s is NOT skipped" % fld)
        write_document({k: v for k, v in dd.items() if k not in ("static", "driver", "swap")}, farm_doc_path("pool", "AAABBB", "q1", "2010-05-20", "2014-12-01", td))
        check(already_written(jb, td) is not None, "resume: a document without the soft keys is judged by the three keys run_history checks")
        with open(farm_doc_path("pool", "AAABBB", "q1", "2010-05-20", "2014-12-01", td), "wb") as fh:
            fh.write(b"not gzip")
        check(already_written(jb, td) is None, "resume: an unreadable document is not skipped (it is run again)")
        js = dict(jb, static=True, arm="", config_patch={})
        write_document(dict(dd, config_patch={"use_adx_gate": False}, static=True), farm_doc_path("pool", "AAABBB", "static", "2010-05-20", "2014-12-01", td))
        check(already_written(js, td) is not None, "resume: a static job is looked up under the arm 'static' with the ADX switch in its patch")
    check(run_verdict(["a", "b"], {"a", "b"}, set()) == (0, []) and run_verdict(["a", "b"], {"a"}, {"b"}) == (1, []) and run_verdict(["a", "b"], {"a"}, set()) == (1, ["b"])
          and run_verdict(["a"], set(), set()) == (1, ["a"]), "run_verdict: exit 0 only when every key has a result and none failed; a key with neither is unfinished, not success")

    class _Farm:
        root = "/r"

        def __init__(self, files):
            self.files = files

        def hashes(self, dest, rels=None, find=None, timeout=0):
            return dict(self.files)
    msgs = []
    loc = {"python_bridge/a.py": "1" * 64, "scripts/t614_farm_worker.py": "3" * 64}
    check(cmd_check_code(_Farm(dict(loc)), out=msgs.append, local=loc, rep=tree_digest(loc)[:12]) == 0 and "OK" in msgs[-1], "check-code: equal farm tree and a covering report exit 0")
    check(cmd_check_code(_Farm(dict(loc, **{"python_bridge/a.py": "2" * 64})), out=msgs.append, local=loc, rep=tree_digest(loc)[:12]) == 1 and msgs[-1].endswith("NOT OK"), "check-code: a different file on the farm exits 1")
    check(cmd_check_code(_Farm(dict(loc)), out=msgs.append, local=loc, rep="0" * 12) == 1 and any("DOES NOT COVER" in m for m in msgs), "check-code: a report written for another tree exits 1 and says so")
    check(MIN_FREE_GB == 30.0 and BLOCK == 4 << 20 and FARM_CACHE == "/data2/tick_cache_hist" and FARM_ROOT == "/home/worker/t614", "constants: 30 GB kept free, 4 MiB blocks, the new tape directory (never /data/tick_cache), the new code root")
    check("/data/tick_cache" not in FARM_CACHE.replace("/data2/tick_cache_hist", "") and FARM_CACHE != "/data2/tick_cache", "the tapes never go to the production cache")
    with tempfile.TemporaryDirectory() as td:
        fk = LocalFarm(os.path.join(td, "farmx"))
        with open(os.path.join(td, "t1.bin"), "wb") as fh:
            fh.write(b"hello" * 100)
        e1 = [{"path": os.path.join(td, "t1.bin"), "rel": "t1.bin", "bytes": 500}]
        fk.corrupt = {"t1.bin"}
        mn = {"files": {}, "batches": []}
        mp2 = os.path.join(td, "m2.json")
        transfer_batch(fk, e1, "/c", mn, "x1", out=lambda m: None, man_path=mp2)
        fk.corrupt = set()
        os.remove(os.path.join(fk.p("/c"), "t1.bin"))
        r5 = transfer_batch(fk, e1, "/c", mn, "x2", out=lambda m: None, man_path=mp2)
        check(r5["sent"] == ["t1.bin"] and mn["files"]["t1.bin"]["verified"] is True, "transfer: a file the manifest holds as NOT verified is sent again and then marked verified")
        fk.corrupt = set()
        mn["files"]["t1.bin"]["verified"] = False
        r6 = transfer_batch(fk, e1, "/c", mn, "x3", out=lambda m: None, man_path=mp2)
        check(r6["sent"] == ["t1.bin"] and not r6["skipped"], "transfer: same size and mtime on the farm but verified=False in the manifest is not skipped")
        os.remove(os.path.join(fk.p("/c"), "t1.bin"))
        r7 = transfer_batch(fk, e1, "/c", mn, "x4", out=lambda m: None, man_path=mp2)
        check(r7["sent"] == ["t1.bin"] and not r7["skipped"], "transfer: a file the manifest holds as verified but that is gone from the farm is sent again")

        class _SilentFarm(LocalFarm):
            def verify(self, dest, hashes, timeout=0):
                return {}
        r8 = transfer_batch(_SilentFarm(os.path.join(td, "farmy")), e1, "/c", {"files": {}, "batches": []}, "x5", out=lambda m: None, man_path=mp2)
        check(r8["bad"] == ["t1.bin"] and not r8["sent"], "transfer: a file the farm's check did not mention is NOT verified")
    # ---- the code check (--check-code) and the retry script
    cl = {"python_bridge/a.py": "1" * 64, "python_bridge/b.py": "2" * 64, "scripts/t614_farm_worker.py": "3" * 64}
    ck = code_check(cl, dict(cl), tree_digest(cl)[:12])
    check(ck["ok"] and ck["farm_equal"] and ck["report_covers"] and ck["local"] == ck["farm"], "code_check: equal trees and a report written for this digest are OK")
    ck2 = code_check(cl, dict(cl, **{"python_bridge/b.py": "9" * 64}), None)
    check(not ck2["ok"] and not ck2["farm_equal"] and ck2["diff"]["different"] == ["python_bridge/b.py"] and ck2["report_covers"], "code_check: one changed file on the farm is NOT OK and named")
    ck3 = code_check(cl, dict(cl), "0" * 12)
    check(not ck3["ok"] and ck3["farm_equal"] and not ck3["report_covers"], "code_check: the farm equals the tree but the report was written for another tree: NOT OK")
    ck4 = code_check(cl, {k: v for k, v in cl.items() if k != "python_bridge/a.py"}, None)
    check(not ck4["ok"] and ck4["diff"]["missing"] == ["python_bridge/a.py"], "code_check: a file missing on the farm is NOT OK")
    ck5 = code_check(dict(cl, **{"scripts/extra.py": "4" * 64}), dict(cl), None)
    check(not ck5["ok"], "code_check: a file only the local tree has is NOT OK")
    with tempfile.TemporaryDirectory() as td:
        rp = os.path.join(td, "r.txt")
        with open(rp, "w") as fh:
            fh.write("x on a copy of python_bridge whose every file has the sha256 of this machine's working tree (tree digest b7af381928b9)." + chr(10))
        check(report_tree_digest(rp) == "b7af381928b9" and report_tree_digest(os.path.join(td, "none.txt")) is None, "report_tree_digest reads the digest of the report, None when absent")
        with open(rp, "w") as fh:
            fh.write("no digest here" + chr(10))
        check(report_tree_digest(rp) is None, "report_tree_digest: a report with no digest phrase gives None")
    check(parse_failed('{"rc": 1, "error": "FileNotFoundError: no tape", "wall_s": 3.5}', "k1") == "FAILED k1: rc=1 FileNotFoundError: no tape (farm wall 3.5 s)", "parse_failed names the key, the rc and the error")
    check(parse_failed("not json", "k2").startswith("FAILED k2: the failure record is unreadable"), "an unreadable failure record is still reported as FAILED")
    rs = retry_script(["k1", "k 2"], "T1")
    check(chr(13) not in rs and "mv k1.failed.json k1.failed.json.old.T1" in rs and "'k 2.failed.json'" in rs and "rm " not in rs and rs.index("cd ") < rs.index("mv "), "retry_script moves a failure record aside (never deletes), quoting each key")
    check(not "k1.failed.json.old.T1".endswith(".failed.json"), "a set-aside record does not end with .failed.json, so wait_for and the scheduler ignore it")
    if bad:
        for m in bad:
            print("  - " + m)
        print("t614_farm_hist self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t614_farm_hist: OK (%.1f s: the document comparison with a one-bit and an extra-cycle difference named by index, the builder against run_history's keys, fleet sizing and admission at their edges, "
          "the tape resolver on a fake cache, the transfer with a damaged copy caught, tree and verify parsers, the scripts sent to the farm, the injection refusal, the report and its measured tail)" % (time.time() - t0))
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--tapes", nargs="?", const="ALL", metavar="SYMS")
    ap.add_argument("--eras", default="early,mid")
    ap.add_argument("--parity", action="store_true")
    ap.add_argument("--run", metavar="PLAN.json")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--check-code", action="store_true")
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--max-workers", type=int, default=6)
    ap.add_argument("--wait", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.tapes:
        syms = PAIRS if a.tapes == "ALL" else tuple(s.strip().upper() for s in a.tapes.split(",") if s.strip())
        return cmd_tapes(syms, tuple(e for e in a.eras.split(",") if e))
    if a.parity:
        return cmd_parity(a.max_workers)
    if a.run:
        return cmd_run(a.run, a.max_workers, a.wait)
    if a.check_code:
        return cmd_check_code()
    if a.status or a.collect:
        return cmd_status(a.collect)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
