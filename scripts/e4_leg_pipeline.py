# -*- coding: utf-8 -*-
"""T-576 / E4: FROM THE DOWNLOADED MONTHS OF A LEG TO ITS PAIRED REPORT, STEP BY STEP, EACH STEP SKIPPED WHEN DONE.

The six legs (EURCAD, GBPCAD, GBPNZD, NZDCHF, NZDUSD, USDCAD) get the same treatment AUDCAD got on 28.09 (T-414):

  PREPARE (light: disk and a few hundred requests to the feed, no engine)
    1. MERGE   the 50 monthly units of 2022-06-01..2026-07-15 into one window (scripts/duka_merge_window.py);
    2. SWEEP   ask the feed about EVERY hour the merged tape lacks (scripts/duka_repair_gaps.py --sweep, 1 request a second), again until a pass
               finds nothing new and nothing refused - the repair by the gap report alone sees only about a third of the refused hours (T-414 lesson of 22.09,
               independent audit 09.10); FAIL-CLOSED: a leg whose last pass still has refused hours gets no marker and is not ready;
    2b. SIGN   stamp the swept window as REVIEWED (tick_cache.mark_verified, never with allow_large; a hole over 48 hours outside holidays refuses the stamp and the leg is
               not ready): the engine run keeps its slices in memory, so there is no exact-window report to sign and the data gate judges the report of the COVERING window of
               the mixed cache - an unstamped window with its holiday gaps would stop the foreign arm at the END of a quarter-hour run (audit of 09.10, N1);
    3. BARS    the H1 bars from the repaired ticks (scripts/duka_build_rates.py) for the window the engine asks for:
               run start minus 17 days .. run end plus 21 days;
    4. MIX     the cache of the FOREIGN arm: the Dukascopy window and bars of the leg (hard links), the Robo window of the
               profit-conversion pair (hard link; the conversion is OUR tape in BOTH arms, so that the arms differ in exactly one
               thing - the tape of the traded pair), the symbol specs (copies). README.txt names the composition.
  RUN (heavy: four arms of a four-year engine run, about 16-20 minutes; one leg at a time)
    5. CENSUS  of the two tapes on the run window (scripts/t414_tape_swap.py --census);
    6. ARMS    the control on the Robo tape, the Robo tape with the median and the mean spread pad, and the Dukascopy tape
               (scripts/t414_tape_swap.py); the report is docs/reports/T414_tape_swap_<LEG>.txt.

The run window is 2022-06-20..2026-06-24 as for AUDCAD: the start leaves the 17 days of bar warm-up on Dukascopy ticks (the feed
starts on 06-01), the end leaves the 21-day tail of the last cycle inside the tape (ticks end 07-15).

Every step has a "done" test that looks at the files, so a rerun after a crash, a blackout or an hour of waiting repeats nothing.
PREPARE waits for the download (scripts/e4_duka_fetch.py) of the leg to be complete and refuses to start with less than PREPARE_MIN_FREE_GB free; RUN refuses to start
(exit 7) when the mixed cache is not fit for the data gate (mix_problems: the window is not the file of the Dukascopy cache, or it is not stamped), with less than
MIN_FREE_GB free on the cache drive and while another heavy job is counting (scripts/heavy_gate.py knows `e4_leg_pipeline.py --run`); the engine runs with
NEVOD_NO_SLICE_CACHE=1, so the 5-10 GB of regenerable slices are not written to the cache drive; after a leg's report `--clean LEG` removes its mixed cache.

    python -X utf8 scripts/e4_leg_pipeline.py --status
    python -X utf8 scripts/e4_leg_pipeline.py --prepare NZDUSD
    python -X utf8 scripts/e4_leg_pipeline.py --run NZDUSD
    python -X utf8 scripts/e4_leg_pipeline.py --clean NZDUSD         # only after the report exists
    python -X utf8 scripts/e4_leg_pipeline.py --self-test
"""
# table:ok - a pipeline driver, it prints no run results (the report is printed by scripts/t414_tape_swap.py)
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import e4_duka_fetch as E4  # noqa: E402

CACHE = E4.CACHE
OURS = os.path.join(ROOT, "tick_cache")
MERGE_FROM = dt.date(2022, 6, 1)
MERGE_TO = dt.date(2026, 7, 15)
RUN_FROM = "2022-06-20"
RUN_TO = "2026-06-24"
WARMUP_DAYS = 17                  # the engine asks the bars from run start minus 17 days (t470_history.WARMUP_DAYS)
LOOKAHEAD_DAYS = 21               # ... up to run end plus 21 days (the grace tail)
MIN_FREE_GB = 20.0                # the mixed cache of a leg holds about 8 GB of new files and the control arm reads the Robo tape: 16 GB was estimated for the widest leg
SWEEP_MAX_PASSES = 6              # a sweep converges in two passes (T-414); more than six means the feed keeps refusing hours and the leg is NOT ready
REPAIR_RATE = "1.0"
SWEEP_CONN_TIMEOUT = "45"         # seconds per request: good answers of the slow feed take 15-33 s, the repair script's 20 s default refuses them as hung
SWEEP_RETRIES = "8"
SWEEP_BACKOFF = "3"
SWEEP_PASS_TIMEOUT = 6 * 3600     # a pass is about 1200 requests (20-60 minutes on the slow feed); one that outlives six hours is hung or the feed is dead: it is killed and the leg is 'failed'
TIMEOUT_RC = 124                  # the return code run_capture gives a step that outlived its timeout
PREPARE_MIN_FREE_GB = 10.0        # the merge writes a window of 3-4 GB and every sweep pass that fills hours rewrites it through a temporary copy of the same size
PASS_LOG_DIR = os.path.join(ROOT, "logs")      # the output of every sweep pass goes into logs/e4_<LEG>_sweep_pass<k>.log while the pass runs
#: leg -> (champion card, catalog) from run_catalog/T215_CHAMPIONS/champions.json (09.10.2026)
CARDS = {
    "NZDUSD": ("b9557d17", "T215_PASSPORT_NZDUSD"),
    "USDCAD": ("f30b7270", "T215_PASSPORT_USDCAD"),
    "GBPNZD": ("992cc13f", "T215_PASSPORT_GBPNZD"),
    "EURCAD": ("402c713f", "V9_EURCAD_CONS"),
    "GBPCAD": ("332e5752", "T215_PASSPORT_GBPCAD"),
    "NZDCHF": ("a5a887d7", "T215_PASSPORT_NZDCHF"),
}


def mix_dir(leg: str) -> str:
    return r"<DATA>\tick_cache_t576_%s_mix" % leg.upper()


def bars_window() -> tuple:
    """(from, to) of the H1 bars the engine will ask for the run window."""
    d0 = dt.date.fromisoformat(RUN_FROM) - dt.timedelta(days=WARMUP_DAYS)
    d1 = dt.date.fromisoformat(RUN_TO) + dt.timedelta(days=LOOKAHEAD_DAYS)
    return d0, d1


def conv_pair(leg: str):
    """The pair the worker reads to turn the profit of the leg into dollars (None when the leg is that pair or the profit is dollars)."""
    import t470_history as H
    return H.conv_pair(leg)


def _dt(d: dt.date) -> dt.datetime:
    return dt.datetime.combine(d, dt.time())


def window_path(sym: str, cache: str) -> str | None:
    from python_bridge import tick_cache
    return tick_cache._find_covering_window(sym, _dt(MERGE_FROM), _dt(MERGE_TO), cache)


def bars_path(leg: str, cache: str = CACHE) -> str:
    from python_bridge import tick_cache
    d0, d1 = bars_window()
    return tick_cache._rate_cache_path(leg, "H1", _dt(d0), _dt(d1), cache)


def sweep_marker(leg: str) -> str:
    return os.path.join(ROOT, "logs", "e4_%s_sweep.json" % leg.upper())


def report_base(leg: str) -> str:
    return os.path.join(ROOT, "docs", "reports", "T414_tape_swap_%s.json" % leg.upper())


# -------------------------------------------------------------------------------------------------- commands (pure)
def py(*args) -> list:
    return [sys.executable, "-X", "utf8", "-u"] + [str(a) for a in args]


def merge_cmd(leg: str) -> list:
    return py(os.path.join(ROOT, "scripts", "duka_merge_window.py"), leg, MERGE_FROM, MERGE_TO, "--cache-dir", CACHE)


def sweep_cmd(leg: str) -> list:
    return py(os.path.join(ROOT, "scripts", "duka_repair_gaps.py"), leg, MERGE_FROM, MERGE_TO, "--cache-dir", CACHE, "--rate", REPAIR_RATE, "--sweep",
              "--conn-timeout", SWEEP_CONN_TIMEOUT, "--retries", SWEEP_RETRIES, "--backoff", SWEEP_BACKOFF)


def bars_cmd(leg: str) -> list:
    d0, d1 = bars_window()
    return py(os.path.join(ROOT, "scripts", "duka_build_rates.py"), leg, d0, d1, "--cache-dir", CACHE,
              "--ticks-from", d0 - dt.timedelta(days=2), "--ticks-to", d1)


def swap_cmd(leg: str, census: bool) -> list:
    card, catalog = CARDS[leg]
    cmd = py(os.path.join(ROOT, "scripts", "t414_tape_swap.py"), "--symbol", leg, "--card", card, "--catalog", catalog,
             "--theirs", mix_dir(leg), "--from", RUN_FROM, "--to", RUN_TO)
    return cmd + (["--census"] if census else [])


def env_for(cache: str = CACHE) -> dict:
    return dict(os.environ, NEVOD_TICK_CACHE_DIR=cache)


def env_run() -> dict:
    """The environment of the engine run: WITHOUT NEVOD_TICK_CACHE_DIR. The run names both caches explicitly (OURS and the mixed one);
    a default cache pointing at Dukascopy would let a stray lookup read the foreign tape in the Robo arm. WITH NEVOD_NO_SLICE_CACHE=1: the slices of the
    run stay in memory instead of 5-7 GB of regenerable files written next to the Robo tape (D: has about 40 GB for six legs)."""
    env = {k: v for k, v in os.environ.items() if k != "NEVOD_TICK_CACHE_DIR"}
    env["NEVOD_NO_SLICE_CACHE"] = "1"
    return env


# -------------------------------------------------------------------------------------------------- the mix
def mix_plan(leg: str, dukascopy_window: str, bars: str, conv: str | None, conv_window: str | None) -> list:
    """[(kind, source, destination)] of the foreign-arm cache. kind: link (hard link, copy when the volumes differ), copy (once) or refresh (copied again on every preparation)."""
    mix = mix_dir(leg)
    plan = []
    # the big immutable files are hard links; the small sidecars are COPIES. The QUALITY report is a "refresh": copied again on every preparation, so that the stamp put on the window
    # (sign_window) reaches the mix - the data gate of the run reads THIS copy (audit of 09.10, N1)
    for kind, src in (("link", dukascopy_window), ("refresh", dukascopy_window + ".quality.json"), ("copy", dukascopy_window + ".sha256"), ("link", bars)):
        plan.append((kind, src, os.path.join(mix, os.path.basename(src))))
    if conv and conv_window:
        for kind, src in (("link", conv_window), ("refresh", conv_window + ".quality.json"), ("copy", conv_window + ".sha256")):
            plan.append((kind, src, os.path.join(mix, os.path.basename(src))))
    plan.append(("copy", os.path.join(OURS, "pip_sizes.json"), os.path.join(mix, "pip_sizes.json")))
    for sym in [leg] + ([conv] if conv else []):
        plan.append(("copy", os.path.join(OURS, sym, "spec.json"), os.path.join(mix, sym, "spec.json")))
    return plan


def readme_text(leg: str, conv: str | None) -> str:
    conv_line = ("%s - OUR (BrokerR) tape, hard-linked, used only to convert the profit into the USD account in BOTH arms, so the two arms differ in "
                 "exactly one thing: the tape of %s. Do not treat the %s file here as Dukascopy data." % (conv, leg, conv)
                 if conv else "No conversion pair is needed: the profit of %s is dollars or %s is its own conversion pair." % (leg, leg))
    return ("T-576 / E4, %s: cache for the FOREIGN-TAPE arm of the %s leg (scripts/t414_tape_swap.py --theirs this dir).\n"
            "%s ticks and %s H1 bars - Dukascopy (hard links into %s, merged and repaired by scripts/e4_leg_pipeline.py, bars built by "
            "scripts/duka_build_rates.py from these ticks). %s\nSymbol specs (pip_sizes.json and <SYMBOL>/spec.json) - copies of OUR cache, the same in both arms.\n"
            % (dt.date.today().isoformat(), leg, leg, leg, CACHE, conv_line))


def _read_json(path: str):
    """The parsed content of a JSON file, None when it is missing or does not parse."""
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _json_done(path: str) -> bool:
    """An output file counts as DONE only when it exists AND parses: a step killed in the middle of writing it leaves a stub that must not pass for a finished report."""
    return _read_json(path) is not None


def _same_file(a: str, b: str) -> bool:
    """Whether b is the file a (a hard link of it) or, for a copy made on another volume, the same size and modification time."""
    try:
        if os.path.samefile(a, b):
            return True
        sa, sb = os.stat(a), os.stat(b)
        return sa.st_size == sb.st_size and sa.st_mtime_ns == sb.st_mtime_ns
    except OSError:
        return False


def apply_plan(plan: list, link=os.link, copy=shutil.copy2, makedirs=os.makedirs, exists=os.path.exists, same_fn=None, remove=os.remove) -> list:
    """Do what is not done; return the list of destinations created. A missing source is an error, never a silent skip. A destination that exists is left alone, except: a "refresh" is copied
    again, and a "link" that is no longer the source file (the window was rewritten by a later sweep, so the mix would run on the old bytes) is removed and linked again."""
    same_fn = same_fn or _same_file
    made = []
    for kind, src, dst in plan:
        if exists(dst):
            if kind == "refresh":
                pass
            elif kind == "link" and exists(src) and not same_fn(src, dst):
                remove(dst)
            else:
                continue
        if not exists(src):
            if src.endswith((".quality.json", ".sha256")):
                continue                      # sidecars exist only if the window had them
            raise FileNotFoundError("source of the mix is missing: " + src)
        makedirs(os.path.dirname(dst), exist_ok=True)
        if kind == "link":
            try:
                link(src, dst)
            except OSError:
                copy(src, dst)                # another volume: a copy is the same bytes
        else:
            copy(src, dst)
        made.append(dst)
    return made


def current_plan(leg: str) -> tuple:
    """(plan, why_not): the mix plan of the leg exactly as PREPARE builds it - the Robo window of the conversion pair is looked up in OUR cache. why_not names a source that makes the plan
    impossible (no Robo window of the conversion pair), else None."""
    conv = conv_pair(leg)
    conv_win = None
    if conv:
        from python_bridge import tick_cache
        conv_win = tick_cache._find_covering_window(conv, _dt(MERGE_FROM), _dt(MERGE_TO), OURS)
        if conv_win is None:
            return [], "no Robo window of the conversion pair %s in %s" % (conv, OURS)
    return mix_plan(leg, window_path(leg, CACHE), bars_path(leg), conv, conv_win), None


def mix_problems(leg: str, cache: str = CACHE, plan_fn=None) -> list:
    """Why the mixed cache of the leg is not fit for the engine run; [] = fit. These are the things the data gate and the worker would fail on, found BEFORE a quarter of an hour of arms
    (audit of 09.10, N1 and NEW-4): the Dukascopy window must be there and be the very file of the Dukascopy cache (a window rewritten after the mix was built leaves the mix on the old
    bytes), the quality report of the window in the mix must say it was reviewed, and EVERY file of the mix plan (bars, the conversion pair, specs, pip sizes) must be in the mix - an optional
    sidecar counts only when its source exists."""
    win = window_path(leg, cache)
    if not win:
        return ["no merged window of %s in the Dukascopy cache" % leg]
    mixwin = os.path.join(mix_dir(leg), os.path.basename(win))
    if not os.path.exists(mixwin):
        return ["the window %s is not in the mixed cache" % os.path.basename(win)]
    out = []
    if not _same_file(win, mixwin):
        out.append("the window in the mixed cache is not the file of the Dukascopy cache (it was rewritten after the mix was built)")
    q = _read_json(mixwin + ".quality.json")
    if not isinstance(q, dict):
        out.append("the mixed cache has no readable quality report beside the window")
    elif not q.get("verified"):
        out.append("the quality report of the window in the mixed cache is not stamped as reviewed")
    plan, why_not = (plan_fn or current_plan)(leg)
    if why_not:
        out.append(why_not)
    for _kind, src, dst in plan:
        if not os.path.exists(dst) and (os.path.exists(src) or not src.endswith((".quality.json", ".sha256"))):
            out.append("missing in the mixed cache: " + os.path.relpath(dst, mix_dir(leg)))
    return out


# -------------------------------------------------------------------------------------------------- steps
def run_step(cmd: list, log, runner=subprocess.run, env=None) -> int:
    log("[e4] $ " + " ".join(cmd[3:] if len(cmd) > 3 and cmd[1] == "-X" else cmd))
    return runner(cmd, env=env if env is not None else env_for()).returncode


def window_stamp(path):
    """Size and modification time (ns) of the merged window, None when there is no such file. The sweep marker is valid for THIS file only: a window that was deleted to free the drive and
    merged again, or rewritten by anything but a sweep, is a different tape (audit of 09.10, NEW-1: the marker alone let the re-merged window skip the sweep and be stamped)."""
    try:
        st = os.stat(path)
    except (OSError, TypeError, ValueError):
        return None
    return {"size": st.st_size, "mtime_ns": st.st_mtime_ns}


def _swept(marker: str, win=None) -> bool:
    """Whether the sweep marker says CONVERGED for the window that exists now: its size and modification time are those of the file the marker was made for. No window (win None or missing),
    a window that changed, and a marker of any other shape (the repair marker of the first version) do not count."""
    doc = _read_json(marker)
    if not isinstance(doc, dict) or not doc.get("converged"):
        return False
    stamp = window_stamp(win) if win else None
    return stamp is not None and doc.get("window") == stamp


def run_capture(cmd: list, log, runner=subprocess.run, env=None, log_path=None, timeout=None) -> tuple:
    """(return code, text) of a step whose printed summary is parsed. stdout and stderr go together into ONE stream, so that a crash of the step leaves its traceback in the text (the first
    version dropped stderr: a failing pass logged only 'returned 1'); with log_path the stream goes into that file while the step runs, so a long pass can be followed with a tail.
    A step that outlives `timeout` seconds is killed and comes back as TIMEOUT_RC with what it had printed. The last lines of the text go to the log."""
    log("[e4] $ " + " ".join(cmd[3:] if len(cmd) > 3 and cmd[1] == "-X" else cmd))
    kw = dict(env=env if env is not None else env_for(), text=True, encoding="utf-8", errors="replace", stderr=subprocess.STDOUT)
    if timeout:
        kw["timeout"] = timeout
    rc, out = None, ""
    try:
        if log_path:
            with open(log_path, "w", encoding="utf-8", errors="replace") as fh:
                r = runner(cmd, stdout=fh, **kw)
            rc = r.returncode
        else:
            r = runner(cmd, stdout=subprocess.PIPE, **kw)
            rc, out = r.returncode, getattr(r, "stdout", "") or ""
    except subprocess.TimeoutExpired as exc:
        rc = TIMEOUT_RC
        part = exc.stdout if exc.stdout is not None else exc.output
        out = part.decode("utf-8", "replace") if isinstance(part, bytes) else (part or "")
    if log_path:
        try:
            with open(log_path, encoding="utf-8", errors="replace") as fh:
                out = fh.read()
        except OSError:
            out = ""
    for ln in out.strip().splitlines()[-12:]:
        log("      " + ln)
    return rc, out


def window_signed(leg: str, cache: str = CACHE, d0: dt.date = MERGE_FROM, d1: dt.date = MERGE_TO) -> bool:
    """Whether the quality report of the merged window of the leg says it was reviewed (the stamp that the data gate of an engine run needs on a window with holes)."""
    from python_bridge import tick_cache
    try:
        q = tick_cache.load_quality(leg, _dt(d0), _dt(d1), cache)
    except (OSError, ValueError):
        return False
    return bool(q and q.get("verified"))


def sign_window(leg: str, log=print, cache: str = CACHE, d0: dt.date = MERGE_FROM, d1: dt.date = MERGE_TO, load_fn=None, mark_fn=None) -> int:
    """Stamp the swept window of the leg as REVIEWED (tick_cache.mark_verified; NEVER allow_large). It is a step of PREPARE and not of the run because the engine run keeps its slices in memory
    (NEVOD_NO_SLICE_CACHE=1): there is no exact-window report to sign, and the data gate judges the report of the COVERING window of the mixed cache. An unstamped window with its holiday
    gaps stops the foreign arm at the END of a quarter-hour run (audit of 09.10, N1). The stamp says what was done: every hour the tape lacked was asked from the feed until a pass found
    nothing new and nothing refused, and the hours the feed still answers with nothing are accepted as the supplier's gaps; a hole over 48 hours outside holidays is never accepted
    (LargeHoleError). 0 = stamped or already stamped, 1 = not stamped (no report beside the window, or an oversized hole)."""
    from python_bridge import tick_cache
    load_fn = load_fn or tick_cache.load_quality
    mark_fn = mark_fn or tick_cache.mark_verified
    a, b = _dt(d0), _dt(d1)
    q = load_fn(leg, a, b, cache)
    if q is None:
        log("[e4] %s: no quality report beside the merged window - nothing to stamp" % leg)
        return 1
    if q.get("verified"):
        return 0
    by = ("T-576/E4 %s: every hour the merged tape lacked was asked from the feed until a pass found nothing new and nothing refused (scripts/duka_repair_gaps.py --sweep, marker "
          "logs/e4_%s_sweep.json); hours the feed still answers with nothing are accepted as the supplier's gaps; holes over 48 h outside holidays are never accepted (no allow_large)"
          % (dt.date.today().isoformat(), leg.upper()))
    try:
        mark_fn(leg, a, b, cache_dir=cache, verified_by=by)
    except Exception as exc:                          # noqa: BLE001 - LargeHoleError and kin: the leg is not ready, the operator decides
        log("[e4] %s: the merged window is NOT stamped: %s: %s" % (leg, type(exc).__name__, str(exc)[:240]))
        return 1
    log("[e4] %s: the merged window is stamped as reviewed (%d gaps in its report)" % (leg, len(q.get("gaps") or [])))
    return 0


def parse_sweep(text: str):
    """{'asked', 'filled', 'refused'} (hours) from the ИТОГ block that scripts/duka_repair_gaps.py prints at the end; a key the block does not print is 0.
    None when there is no ИТОГ block at all (the script died before it): that is a failed pass, never an empty one."""
    if "ИТОГ" not in (text or ""):
        return None
    block = text[text.rindex("ИТОГ"):]
    got = {}
    for key in ("hours_asked", "hours_filled", "refused"):
        m = re.search(r"^[ \t]+%s[ \t]+(\d+)[ \t]*$" % key, block, re.M)
        got[key] = int(m.group(1)) if m else 0
    return {"asked": got["hours_asked"], "filled": got["hours_filled"], "refused": got["refused"]}


def sweep_until_converged(leg: str, log, runner=subprocess.run, wait_fn=None, max_passes: int = SWEEP_MAX_PASSES, log_dir=None, timeout=SWEEP_PASS_TIMEOUT) -> tuple:
    """(status, passes): ask the feed about every missing hour, again and again, until a pass FILLS nothing and is REFUSED nothing.
    'converged' - the last pass found nothing new and no refusal (the hours still empty are the feed's own answer: closures, holidays);
    'partial'   - max_passes passes and the feed still refuses hours: the tape is NOT trustworthy, no marker;
    'unwell'    - the health gate gave up; 'failed' - a pass returned an error, printed no summary or outlived its timeout (killed).
    With log_dir every pass writes its output into log_dir/e4_<LEG>_sweep_pass<k>.log while it runs."""
    passes = []
    for k in range(1, max_passes + 1):
        if wait_fn is not None and not wait_fn(leg):
            return "unwell", passes
        lp = os.path.join(log_dir, "e4_%s_sweep_pass%d.log" % (leg.upper(), k)) if log_dir else None
        rc, out = run_capture(sweep_cmd(leg), log, runner, log_path=lp, timeout=timeout)
        st = parse_sweep(out)
        if rc != 0 or st is None:
            if rc == TIMEOUT_RC:
                log("[e4] %s: sweep pass %d was killed after %d s (a pass is about 1200 requests: the feed is hung or dead)" % (leg, k, timeout or 0))
            else:
                log("[e4] %s: sweep pass %d %s" % (leg, k, "returned %d" % rc if rc != 0 else "printed no summary"))
            return "failed", passes
        passes.append(dict(st, n=k))
        log("[e4] %s: sweep pass %d: asked %d hours, filled %d, refused %d" % (leg, k, st["asked"], st["filled"], st["refused"]))
        if st["refused"] == 0 and st["filled"] == 0:
            return "converged", passes
    return "partial", passes


def occupancy_report(leg: str, log=print, duka_fn=None, robo_fn=None, hours_fn=None):
    """Hours with at least one tick: the swept Dukascopy window against the Robo window of the same leg and span (information, an acceptance test the gap report cannot give: the AUDCAD
    tape of T-414 lacked 96 liquid hours that no gap listed). {'duka_hours', 'robo_hours', 'robo_only', 'duka_only', 'robo_only_first'}; None when a window is missing."""
    import duka_repair_gaps as R
    duka_fn = duka_fn or (lambda: window_path(leg, CACHE))
    if robo_fn is None:
        def robo_fn():
            from python_bridge import tick_cache
            return tick_cache._find_covering_window(leg, _dt(MERGE_FROM), _dt(MERGE_TO), OURS)
    hours_fn = hours_fn or R.occupied_hours
    dp, rp = duka_fn(), robo_fn()
    if not dp or not rp:
        log("[e4] %s: no window to compare (%s / %s) - no occupancy report" % (leg, dp, rp))
        return None
    lo, hi = _dt(MERGE_FROM), _dt(MERGE_TO)
    d_h = {h for h in hours_fn(dp) if lo <= h < hi}
    r_h = {h for h in hours_fn(rp) if lo <= h < hi}
    only_r = sorted(r_h - d_h)
    return {"duka_hours": len(d_h), "robo_hours": len(r_h), "robo_only": len(only_r), "duka_only": len(d_h - r_h), "robo_only_first": [h.isoformat() for h in only_r[:5]]}


def prepare(leg: str, log=print, runner=subprocess.run, wait_fn=None, sleep_fn=time.sleep, poll: float = 120.0, max_wait: float = 24 * 3600.0, free_fn=None) -> int:
    """Steps 1-4 of the leg. 0 = ready for RUN, 1 = a step failed, 2 = the download did not finish in time or the feed is unwell, 3 = too little room on the cache drive,
    5 = the sweep still has refused hours (FAIL-CLOSED), 6 = the merged window cannot be stamped (an oversized hole: the operator decides)."""
    if leg not in CARDS:
        raise SystemExit("not a leg of E4: " + leg)
    waited = 0.0
    while E4.missing_months(leg):
        if waited >= max_wait:
            log("[e4] %s: the download is still incomplete after %.0f s - stopping" % (leg, waited))
            return 2
        log("[e4] %s: %d months of the download are still missing - waiting" % (leg, len(E4.missing_months(leg))))
        sleep_fn(poll)
        waited += poll
    free = (free_fn or free_gb)(os.path.dirname(CACHE) or CACHE)
    if free < PREPARE_MIN_FREE_GB:
        log("[e4] %s: %.1f GB free on the cache drive, %.1f needed for the merge and the sweep - the operator decides what to free" % (leg, free, PREPARE_MIN_FREE_GB))
        return 3
    if window_path(leg, CACHE) is None:
        if run_step(merge_cmd(leg), log, runner) != 0 or window_path(leg, CACHE) is None:
            log("[e4] %s: the merge failed" % leg)
            return 1
    marker = sweep_marker(leg)
    win = window_path(leg, CACHE)
    if not _swept(marker, win):
        status, passes = sweep_until_converged(leg, log, runner, wait_fn, log_dir=PASS_LOG_DIR)
        if status == "unwell":
            log("[e4] %s: the feed is unwell, the sweep waits for the next launch" % leg)
            return 2
        if status == "failed":
            return 1
        if status == "partial":
            left = passes[-1]["refused"] if passes else 0
            log("[e4] %s: after %d sweep passes the feed still REFUSES %d hours - the leg is NOT ready (no marker); run --prepare again later" % (leg, len(passes), left))
            return 5
        occ = None
        try:
            occ = occupancy_report(leg, log)
        except Exception as exc:                          # noqa: BLE001 - an informational comparison must not undo a converged sweep
            log("[e4] %s: the occupancy comparison failed: %s: %s" % (leg, type(exc).__name__, str(exc)[:160]))
        if occ:
            log("[e4] %s: hours with ticks: Dukascopy %d, Robo %d; Robo has and Dukascopy lacks %d (first %s), Dukascopy has and Robo lacks %d"
                % (leg, occ["duka_hours"], occ["robo_hours"], occ["robo_only"], occ["robo_only_first"][:3], occ["duka_only"]))
        with open(marker, "w", encoding="utf-8") as fh:
            json.dump({"leg": leg, "converged": True, "passes": passes, "hours_still_empty": passes[-1]["asked"], "occupancy": occ,
                       "window": window_stamp(win), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}, fh)
    if sign_window(leg, log) != 0:
        log("[e4] %s: the merged window could not be stamped as reviewed - the leg is NOT ready" % leg)
        return 6
    if not os.path.exists(bars_path(leg)):
        if run_step(bars_cmd(leg), log, runner) != 0 or not os.path.exists(bars_path(leg)):
            log("[e4] %s: the bars were not built" % leg)
            return 1
    plan, why_not = current_plan(leg)
    if why_not:
        log("[e4] %s: %s" % (leg, why_not))
        return 1
    made = apply_plan(plan)
    readme = os.path.join(mix_dir(leg), "README.txt")
    if not os.path.exists(readme):
        with open(readme, "w", encoding="utf-8") as fh:
            fh.write(readme_text(leg, conv_pair(leg)))
    log("[e4] %s: ready for the run (%d files placed in %s)" % (leg, len(made), mix_dir(leg)))
    return 0


def free_gb(path: str) -> float:
    return shutil.disk_usage(path).free / 1e9


def run_arms(leg: str, log=print, runner=subprocess.run, free_fn=free_gb, heavy_fn=None, mix_fn=None) -> int:
    """Steps 5-6. Refuses (7) when the mixed cache is not fit for the data gate, (3) when the disk is short, (4) when another heavy job is counting."""
    if leg not in CARDS:
        raise SystemExit("not a leg of E4: " + leg)
    if not os.path.exists(os.path.join(mix_dir(leg), "README.txt")):
        log("[e4] %s: the mixed cache is not ready - run --prepare first" % leg)
        return 1
    problems = (mix_fn or mix_problems)(leg)
    if problems:
        for pr in problems:
            log("[e4] %s: the mixed cache is not fit for the run: %s" % (leg, pr))
        log("[e4] %s: run --prepare again (it stamps the window and refreshes the mixed cache) - nothing was started" % leg)
        return 7
    free = free_fn(os.path.dirname(CACHE) or CACHE)
    if free < MIN_FREE_GB:
        log("[e4] %s: %.1f GB free, %.1f needed for the slices of the run - the operator decides what to free" % (leg, free, MIN_FREE_GB))
        return 3
    if heavy_fn is not None and heavy_fn():
        log("[e4] %s: another heavy job is counting - this run waits (one at a time)" % leg)
        return 4
    base = report_base(leg)
    if not _json_done(base + ".census"):
        if run_step(swap_cmd(leg, True), log, runner, env=env_run()) != 0:
            log("[e4] %s: the census failed" % leg)
            return 1
    if not _json_done(base):
        if run_step(swap_cmd(leg, False), log, runner, env=env_run()) != 0:
            log("[e4] %s: the four arms failed" % leg)
            return 1
    log("[e4] %s: report %s" % (leg, base[:-5] + ".txt"))
    return 0


def clean_mix(leg: str, log=print, rmtree=shutil.rmtree, exists=os.path.exists) -> int:
    """Remove the mixed cache of a leg AFTER its report exists (the hard links go, the Robo originals stay; the new files of about 8 GB are regenerable by --prepare). The path is checked
    to be exactly the leg's mix directory. 0 = removed or nothing to remove, 1 = no report yet, 2 = the path is not the mix directory."""
    if leg not in CARDS:
        raise SystemExit("not a leg of E4: " + leg)
    mix = os.path.normpath(mix_dir(leg))
    if os.path.basename(mix) != "Nevod_tick_cache_t576_%s_mix" % leg.upper():
        log("[e4] %s: %s is not the mix directory of the leg - nothing removed" % (leg, mix))
        return 2
    if not exists(report_base(leg)):
        log("[e4] %s: no report yet (%s) - the mixed cache stays" % (leg, report_base(leg)))
        return 1
    if not exists(mix):
        log("[e4] %s: no mixed cache to remove" % leg)
        return 0
    rmtree(mix)
    log("[e4] %s: the mixed cache %s is removed (the report stays)" % (leg, mix))
    return 0


def status_lines() -> list:
    out = []
    for leg in E4.LEGS:
        miss = E4.missing_months(leg)
        parts = ["fetched %d/%d" % (len(E4.window_months()) - len(miss), len(E4.window_months()))]
        parts.append("merged" if window_path(leg, CACHE) else "-")
        parts.append("swept" if _swept(sweep_marker(leg), window_path(leg, CACHE)) else "-")
        parts.append("signed" if window_signed(leg) else "-")
        parts.append("bars" if os.path.exists(bars_path(leg)) else "-")
        parts.append("mix" if os.path.exists(os.path.join(mix_dir(leg), "README.txt")) else "-")
        parts.append("census" if _json_done(report_base(leg) + ".census") else "-")
        parts.append("report" if _json_done(report_base(leg)) else "-")
        out.append("%-7s %s" % (leg, "  ".join(parts)))
    return out


def heavy_running() -> bool:
    r = subprocess.run(py(os.path.join(ROOT, "scripts", "heavy_gate.py"), "--status"), capture_output=True, text=True, encoding="utf-8", errors="replace")
    return "считают: никто" not in (r.stdout or "")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--prepare", default="", metavar="LEG")
    ap.add_argument("--run", default="", metavar="LEG")
    ap.add_argument("--clean", default="", metavar="LEG", help="remove the mixed cache of a leg whose report exists")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.status:
        print("\n".join(status_lines()))
        return 0
    if a.prepare:
        os.environ["NEVOD_TICK_CACHE_DIR"] = CACHE       # the prepare steps write into the Dukascopy cache; the run steps get env_run()
        return prepare(a.prepare.upper(), wait_fn=lambda s: E4.wait_healthy(s, E4.probe_feed))
    if a.run:
        return run_arms(a.run.upper(), heavy_fn=heavy_running)
    if a.clean:
        return clean_mix(a.clean.upper())
    ap.error("one of --status, --prepare LEG, --run LEG, --clean LEG, --self-test")
    return 2


# ---------------------------------------------------------------------------------------------------------- self-test
def self_test() -> int:
    import tempfile
    fails = []

    def check(name, cond):
        print(("ok   " if cond else "FAIL ") + name)
        if not cond:
            fails.append(name)

    check("the six legs of the cards are the six legs of the download", sorted(CARDS) == sorted(E4.LEGS))
    check("the run window is the one of AUDCAD (T-414): 2022-06-20..2026-06-24", (RUN_FROM, RUN_TO) == ("2022-06-20", "2026-06-24"))
    d0, d1 = bars_window()
    check("the bars window is the run window minus 17 days and plus 21 days: 2022-06-03..2026-07-15", (d0, d1) == (dt.date(2022, 6, 3), dt.date(2026, 7, 15)))
    check("the run end plus the tail stays inside the tape (ticks end 2026-07-15)", d1 <= E4.D_TO and dt.date.fromisoformat(RUN_FROM) - dt.timedelta(days=WARMUP_DAYS) >= E4.D_FROM)
    check("the merged window is the whole download window", (MERGE_FROM, MERGE_TO) == (E4.D_FROM, E4.D_TO))
    check("the mixed cache of a leg sits next to the Dukascopy cache and carries the leg's name", mix_dir("nzdusd") == r"<DATA>\tick_cache_t576_NZDUSD_mix")

    # the conversion pairs by the worker's own rule
    got = {leg: conv_pair(leg) for leg in sorted(CARDS)}
    check("conversion pairs: CAD crosses through USDCAD, GBPNZD through NZDUSD, NZDCHF through USDCHF, none for NZDUSD and USDCAD",
          got == {"EURCAD": "USDCAD", "GBPCAD": "USDCAD", "GBPNZD": "NZDUSD", "NZDCHF": "USDCHF", "NZDUSD": None, "USDCAD": None})

    # the cards exist in the catalog
    import glob
    import python_bridge
    real_root = os.path.dirname(os.path.dirname(os.path.abspath(python_bridge.__file__)))      # the repository, also when this file runs as a copy in a temporary tree
    ok_cards = all(glob.glob(os.path.join(real_root, "run_catalog", cat, "%s_*_%s.json.gz" % (leg, card))) for leg, (card, cat) in CARDS.items())
    check("every champion card named here exists in run_catalog", ok_cards)

    # commands
    m = merge_cmd("NZDUSD")
    check("merge command: the leg, the whole window, the Dukascopy cache directory", m[5:8] == ["NZDUSD", "2022-06-01", "2026-07-15"] and m[-2:] == ["--cache-dir", CACHE])
    check("merge command runs duka_merge_window.py", m[4].endswith("duka_merge_window.py"))
    r = sweep_cmd("NZDUSD")
    check("sweep command: the whole window, the Dukascopy cache, one request a second, --sweep (not the gap-report repair)",
          r[4].endswith("duka_repair_gaps.py") and r[5:8] == ["NZDUSD", "2022-06-01", "2026-07-15"] and r[8:12] == ["--cache-dir", CACHE, "--rate", "1.0"] and r[12] == "--sweep")
    check("sweep command: the settings of the slow feed - 45 s a request, 8 attempts an hour, a 3 s backoff",
          r[r.index("--conn-timeout") + 1] == "45" and r[r.index("--retries") + 1] == "8" and r[r.index("--backoff") + 1] == "3")
    b = bars_cmd("EURCAD")
    check("bars command: the bars window, ticks from two days before it to its end, the Dukascopy cache",
          b[4].endswith("duka_build_rates.py") and b[5:8] == ["EURCAD", "2022-06-03", "2026-07-15"] and b[-4:] == ["--ticks-from", "2022-06-01", "--ticks-to", "2026-07-15"] and "--cache-dir" in b)
    s = swap_cmd("GBPNZD", True)
    check("census command: symbol, card, catalog, mixed cache, run window, --census",
          s[4].endswith("t414_tape_swap.py") and s[5:11] == ["--symbol", "GBPNZD", "--card", "992cc13f", "--catalog", "T215_PASSPORT_GBPNZD"]
          and "--theirs" in s and s[s.index("--theirs") + 1] == mix_dir("GBPNZD") and s[s.index("--from") + 1] == RUN_FROM and s[s.index("--to") + 1] == RUN_TO and s[-1] == "--census")
    check("the arms command is the census command without --census", swap_cmd("GBPNZD", False) == s[:-1])
    check("EURCAD uses the V9 catalog card", swap_cmd("EURCAD", False)[5:11] == ["--symbol", "EURCAD", "--card", "402c713f", "--catalog", "V9_EURCAD_CONS"])
    check("the environment of a prepare step points the tick cache at Dukascopy", env_for()["NEVOD_TICK_CACHE_DIR"] == CACHE)
    saved_env_var = os.environ.get("NEVOD_TICK_CACHE_DIR")
    os.environ["NEVOD_TICK_CACHE_DIR"] = CACHE
    check("the environment of the engine run does NOT carry the Dukascopy cache variable, and keeps the rest", "NEVOD_TICK_CACHE_DIR" not in env_run() and "PATH" in env_run())
    check("the environment of the engine run asks for NO slice files next to the Robo tape (NEVOD_NO_SLICE_CACHE=1)", env_run().get("NEVOD_NO_SLICE_CACHE") == "1")
    if saved_env_var is None:
        os.environ.pop("NEVOD_TICK_CACHE_DIR", None)
    else:
        os.environ["NEVOD_TICK_CACHE_DIR"] = saved_env_var

    # the mix plan
    plan = mix_plan("EURCAD", r"D:\duka\EURCAD_w.parquet", r"D:\duka\EURCAD_H1_x_rates.parquet", "USDCAD", r"D:\robo\USDCAD_w.parquet")
    kinds = [(k, os.path.basename(d)) for k, _s, d in plan]
    check("mix plan: the windows and the bars are hard links, their hash sidecars are copies, their QUALITY reports are refreshed on every preparation (a stamp put on the window later must reach the mix)",
          kinds[:4] == [("link", "EURCAD_w.parquet"), ("refresh", "EURCAD_w.parquet.quality.json"), ("copy", "EURCAD_w.parquet.sha256"), ("link", "EURCAD_H1_x_rates.parquet")]
          and kinds[4:7] == [("link", "USDCAD_w.parquet"), ("refresh", "USDCAD_w.parquet.quality.json"), ("copy", "USDCAD_w.parquet.sha256")])
    check("mix plan: pip_sizes.json and both spec files are copies from OUR cache",
          [(k, os.path.relpath(d, mix_dir("EURCAD"))) for k, _s, d in plan[7:]] == [("copy", "pip_sizes.json"), ("copy", "EURCAD\\spec.json"), ("copy", "USDCAD\\spec.json")]
          and all(k == "copy" and s.startswith(OURS) for k, s, _d in plan[7:]))
    plan0 = mix_plan("NZDUSD", r"D:\duka\NZDUSD_w.parquet", r"D:\duka\NZDUSD_H1_x_rates.parquet", None, None)
    check("mix plan without a conversion pair has the leg's four files, pip_sizes.json and ONE spec", len(plan0) == 6 and [os.path.basename(d) for _k, _s, d in plan0[-2:]] == ["pip_sizes.json", "spec.json"])

    # apply_plan with fakes
    done = []
    present = {r"D:\a\w.parquet", r"D:\a\b.parquet"}

    def fake_exists(p):
        return p in present

    fake_plan = [("link", r"D:\a\w.parquet", r"D:\m\w.parquet"), ("link", r"D:\a\w.parquet.quality.json", r"D:\m\w.parquet.quality.json"),
                 ("copy", r"D:\a\b.parquet", r"D:\m\x\b.parquet")]
    made = apply_plan(fake_plan, link=lambda s, d: (done.append(("link", s, d)), present.add(d)), copy=lambda s, d: (done.append(("copy", s, d)), present.add(d)),
                      makedirs=lambda p, exist_ok=False: None, exists=fake_exists)
    check("apply_plan places what is missing, skips a missing optional sidecar, and reports the destinations",
          made == [r"D:\m\w.parquet", r"D:\m\x\b.parquet"] and [d[0] for d in done] == ["link", "copy"])
    again = apply_plan(fake_plan, link=lambda s, d: done.append("X"), copy=lambda s, d: done.append("X"), makedirs=lambda p, exist_ok=False: None, exists=fake_exists, same_fn=lambda a_, b_: True)
    check("apply_plan on a finished plan does nothing", again == [] and "X" not in done)
    present.update({r"D:\a\q.json", r"D:\m\q.json", r"D:\a\win.parquet", r"D:\m\win.parquet"})
    plan2 = [("refresh", r"D:\a\q.json", r"D:\m\q.json"), ("link", r"D:\a\win.parquet", r"D:\m\win.parquet")]
    ops, removed_ = [], []
    made2 = apply_plan(plan2, link=lambda s, d: ops.append(("link", s, d)), copy=lambda s, d: ops.append(("copy", s, d)), makedirs=lambda p, exist_ok=False: None, exists=fake_exists,
                       same_fn=lambda a_, b_: False, remove=removed_.append)
    check("apply_plan: a REFRESH is copied again over an existing destination, and a link that is no longer the source file (the window was rewritten) is removed and linked again",
          ops == [("copy", r"D:\a\q.json", r"D:\m\q.json"), ("link", r"D:\a\win.parquet", r"D:\m\win.parquet")] and removed_ == [r"D:\m\win.parquet"] and made2 == [r"D:\m\q.json", r"D:\m\win.parquet"])
    ops.clear()
    removed_.clear()
    made3 = apply_plan(plan2[1:], link=lambda s, d: ops.append(("link", s, d)), copy=lambda s, d: ops.append(("copy", s, d)), makedirs=lambda p, exist_ok=False: None, exists=fake_exists,
                       same_fn=lambda a_, b_: True, remove=removed_.append)
    check("apply_plan: a link that IS the source file stays where it is", made3 == [] and ops == [] and removed_ == [])
    with tempfile.TemporaryDirectory() as tds:
        fa, fb, fc, fd_ = (os.path.join(tds, n) for n in ("a.bin", "b.bin", "c.bin", "d.bin"))
        open(fa, "wb").write(b"0123456789")
        os.link(fa, fb)
        shutil.copy2(fa, fc)
        open(fd_, "wb").write(b"0123456789")
        os.utime(fd_, ns=(1, 1))
        check("_same_file: a hard link and a copy with the same size and time are the same file; a file of the same size and another time, and a missing file, are not",
              _same_file(fa, fb) and _same_file(fa, fc) and not _same_file(fa, fd_) and not _same_file(fa, os.path.join(tds, "nope.bin")))
    with tempfile.TemporaryDirectory() as tdj:
        okf, badf, emptyf = (os.path.join(tdj, n) for n in ("ok.json", "bad.json", "empty.json"))
        open(okf, "w").write("{}")
        open(badf, "w").write('{"robo": {')
        open(emptyf, "w").close()
        check("_json_done: a file that parses is done (an empty object too); a truncated file, an empty file and a missing file are not",
              _json_done(okf) and not _json_done(badf) and not _json_done(emptyf) and not _json_done(os.path.join(tdj, "nope.json")))
    try:
        apply_plan([("link", r"D:\a\nothing.parquet", r"D:\m\nothing.parquet")], exists=lambda p: False, makedirs=lambda p, exist_ok=False: None)
        missing_source_raises = False
    except FileNotFoundError:
        missing_source_raises = True
    check("a missing REQUIRED source raises, it is not skipped", missing_source_raises)
    fell_back = []
    apply_plan([("link", "s", "d")], link=lambda s, d: (_ for _ in ()).throw(OSError("cross-device")), copy=lambda s, d: fell_back.append((s, d)),
               makedirs=lambda p, exist_ok=False: None, exists=lambda p: p == "s")
    check("a hard link that fails (another volume) falls back to a copy", fell_back == [("s", "d")])

    # the README
    check("the README of a leg with a conversion pair says that the conversion is OUR tape in both arms", "OUR (BrokerR) tape" in readme_text("EURCAD", "USDCAD") and "BOTH arms" in readme_text("EURCAD", "USDCAD"))
    check("the README of a leg without a conversion pair says no pair is needed", "No conversion pair is needed" in readme_text("NZDUSD", None))

    # run_arms refusals
    logs = []
    calls = []
    with tempfile.TemporaryDirectory() as td:
        saved_mix = globals()["mix_dir"]
        saved_mp = globals()["mix_problems"]
        globals()["mix_dir"] = lambda leg: os.path.join(td, "mix_" + leg)
        globals()["mix_problems"] = lambda leg, cache=CACHE: []
        try:
            check("RUN refuses while the mixed cache is not ready", run_arms("NZDUSD", log=logs.append, runner=lambda c, env=None: calls.append(c)) == 1 and calls == [])
            os.makedirs(mix_dir("NZDUSD"))
            open(os.path.join(mix_dir("NZDUSD"), "README.txt"), "w").write("x")
            check("RUN refuses with less than the free space it needs: exit 3, nothing started",
                  run_arms("NZDUSD", log=logs.append, runner=lambda c, env=None: calls.append(c), free_fn=lambda p: MIN_FREE_GB - 0.1) == 3 and calls == [])
            check("RUN refuses with 19.9 GB free and does not refuse with 20.0 GB free (the rule is 20 GB, a literal: 16 GB were estimated for the widest leg)",
                  run_arms("NZDUSD", log=logs.append, runner=lambda c, env=None: calls.append(c), free_fn=lambda p: 19.9, heavy_fn=lambda: True) == 3
                  and run_arms("NZDUSD", log=logs.append, runner=lambda c, env=None: calls.append(c), free_fn=lambda p: 20.0, heavy_fn=lambda: True) == 4 and MIN_FREE_GB == 20.0)
            check("RUN refuses while another heavy job is counting: exit 4, nothing started",
                  run_arms("NZDUSD", log=logs.append, runner=lambda c, env=None: calls.append(c), free_fn=lambda p: 50.0, heavy_fn=lambda: True) == 4 and calls == [])

            class _R:
                def __init__(self, rc):
                    self.returncode = rc

            seq = []
            saved_rb = globals()["report_base"]
            globals()["report_base"] = lambda leg: os.path.join(td, "T414_%s.json" % leg)
            try:
                rc = run_arms("NZDUSD", log=logs.append, runner=lambda c, env=None: (seq.append(c), _R(0))[1], free_fn=lambda p: 50.0, heavy_fn=lambda: False)
                check("RUN with the room it needs starts the census and then the arms, in this order", rc == 0 and len(seq) == 2 and seq[0][-1] == "--census" and seq[1][-1] != "--census")
                open(report_base("NZDUSD") + ".census", "w").write("{}")
                open(report_base("NZDUSD"), "w").write("{}")
                seq.clear()
                rc = run_arms("NZDUSD", log=logs.append, runner=lambda c, env=None: (seq.append(c), _R(0))[1], free_fn=lambda p: 50.0, heavy_fn=lambda: False)
                check("RUN on a finished leg starts nothing", rc == 0 and seq == [])
                os.remove(report_base("NZDUSD"))
                seq.clear()
                rc = run_arms("NZDUSD", log=logs.append, runner=lambda c, env=None: (seq.append(c), _R(5))[1], free_fn=lambda p: 50.0, heavy_fn=lambda: False)
                check("a failing arms step returns 1", rc == 1 and len(seq) == 1)
                open(report_base("NZDUSD") + ".census", "w").write("{")
                open(report_base("NZDUSD"), "w").write("{")
                seq.clear()
                rc = run_arms("NZDUSD", log=logs.append, runner=lambda c, env=None: (seq.append(c), _R(0))[1], free_fn=lambda p: 50.0, heavy_fn=lambda: False)
                check("RUN: a census or a report file that does not parse (a run killed while writing it) is not a finished step, both are made again", rc == 0 and len(seq) == 2 and seq[0][-1] == "--census")
                seq.clear()
                logs_n = len(logs)
                rc7 = run_arms("NZDUSD", log=logs.append, runner=lambda c, env=None: (seq.append(c), _R(0))[1], free_fn=lambda p: 50.0, heavy_fn=lambda: False, mix_fn=lambda leg: ["window not stamped"])
                check("RUN refuses with exit 7 when the mixed cache is not fit for the data gate, says why, tells to prepare again and starts nothing",
                      rc7 == 7 and seq == [] and any("not fit" in m and "window not stamped" in m for m in logs[logs_n:]) and any("--prepare" in m for m in logs[logs_n:]))
                rc7b = run_arms("NZDUSD", log=logs.append, runner=lambda c, env=None: (seq.append(c), _R(0))[1], free_fn=lambda p: 1.0, heavy_fn=lambda: True, mix_fn=lambda leg: ["x"])
                check("RUN: the cheap mix check comes BEFORE the room and the heavy-job checks (7, not 3 or 4)", rc7b == 7 and seq == [])
            finally:
                globals()["report_base"] = saved_rb
        finally:
            globals()["mix_dir"] = saved_mix
            globals()["mix_problems"] = saved_mp

    # parse_sweep: the summary block of the repair script, and what a missing block means
    block = "[выверка] x\n\n[починка] ИТОГ NZDUSD\n   hours_asked    123\n   hours_filled   5\n   recovered      40\n   refused        2\n   ticks_total    999\n"
    check("parse_sweep reads asked, filled and refused hours from the ИТОГ block", parse_sweep(block) == {"asked": 123, "filled": 5, "refused": 2})
    check("parse_sweep: a key the block does not print is zero (a clean pass prints no 'refused')", parse_sweep("[починка] ИТОГ X\n   hours_asked    0\n   hours_filled   0\n") == {"asked": 0, "filled": 0, "refused": 0})
    check("parse_sweep: no ИТОГ block at all is None, never an empty pass", parse_sweep("Traceback (most recent call last):\n  boom") is None and parse_sweep("") is None and parse_sweep(None) is None)
    check("parse_sweep reads the LAST ИТОГ block and not an earlier summary printed above it",
          parse_sweep("[починка] ИТОГ A\n   hours_asked    9\n   hours_filled   9\n   refused        9\n[починка] ИТОГ B\n   hours_asked    4\n   hours_filled   1\n   refused        0\n") == {"asked": 4, "filled": 1, "refused": 0})
    asked_kw = []

    class _Cap:
        returncode = 0
        stdout = "line one\nline two\n"

    logged = []
    rc_cap, out_cap = run_capture(["python", "-X", "utf8", "-u", "x.py"], logged.append, runner=lambda c, **kw: (asked_kw.append(kw), _Cap())[1])
    check("run_capture pipes the text output of the step with stderr MERGED into it (the summary is parsed from it and a crash leaves its traceback), returns the code and the text, and logs its tail",
          asked_kw[0].get("stdout") == subprocess.PIPE and asked_kw[0].get("stderr") == subprocess.STDOUT and asked_kw[0].get("text") is True and "capture_output" not in asked_kw[0]
          and "timeout" not in asked_kw[0] and rc_cap == 0 and out_cap == "line one\nline two\n" and any("line two" in m for m in logged))

    class _Out:
        def __init__(self, rc, text):
            self.returncode, self.stdout = rc, text

    def itog(asked, filled, refused):
        return "[починка] ИТОГ X\n   hours_asked    %d\n   hours_filled   %d\n   refused        %d\n" % (asked, filled, refused)

    with tempfile.TemporaryDirectory() as tdl:
        lp = os.path.join(tdl, "pass1.log")

        def writer(c, **kw):
            kw["stdout"].write("first line\n" + itog(3, 1, 0))
            kw["stdout"].flush()
            return _Out(0, None)
        rc_f, out_f = run_capture(["python", "-X", "utf8", "-u", "x.py"], logged.append, runner=writer, log_path=lp)
        check("run_capture with a log file: the step's output goes into that file while it runs (a tail can follow it) and the text returned is the file's",
              rc_f == 0 and "first line" in out_f and parse_sweep(out_f) == {"asked": 3, "filled": 1, "refused": 0} and open(lp, encoding="utf-8").read() == out_f)

        def hangs(c, **kw):
            kw["stdout"].write("started\n")
            kw["stdout"].flush()
            raise subprocess.TimeoutExpired(c, kw.get("timeout"))
        rc_t, out_t = run_capture(["python", "-X", "utf8", "-u", "x.py"], logged.append, runner=hangs, log_path=lp, timeout=5)
        check("run_capture: a step that outlives the timeout comes back as TIMEOUT_RC with what it had printed into the file", rc_t == TIMEOUT_RC and out_t.strip() == "started")
    rc_t2, out_t2 = run_capture(["python", "-X", "utf8", "-u", "x.py"], logged.append, runner=lambda c, **kw: (_ for _ in ()).throw(subprocess.TimeoutExpired(c, kw.get("timeout"), output=b"half a line")), timeout=7)
    check("run_capture without a file: a timeout comes back as TIMEOUT_RC with the bytes the step had printed, decoded", rc_t2 == TIMEOUT_RC and out_t2 == "half a line")
    got_to = []
    run_capture(["python", "x.py"], logged.append, runner=lambda c, **kw: (got_to.append(kw.get("timeout")), _Out(0, ""))[1], timeout=9)
    run_capture(["python", "x.py"], logged.append, runner=lambda c, **kw: (got_to.append(kw.get("timeout", "absent")), _Out(0, ""))[1])
    check("run_capture hands the timeout to the runner, and no timeout when none is asked", got_to == [9, "absent"])
    check("the sweep constants: a pass is killed after six hours, the return code of a killed step is 124, the merge wants 10 GB free",
          SWEEP_PASS_TIMEOUT == 6 * 3600 and TIMEOUT_RC == 124 and PREPARE_MIN_FREE_GB == 10.0)
    # REAL child processes (the fakes above see only the arguments): both streams in one text, the child's own exit code, the kill at the timeout - with a pipe and with a log file
    child_code = "import sys, time; print('out1'); sys.stderr.write('err1\\n'); sys.stderr.flush(); time.sleep(float(sys.argv[1])); print('out2'); sys.exit(3)"
    for use_file in (False, True):
        with tempfile.TemporaryDirectory() as tdr:
            lp_ = os.path.join(tdr, "child.log") if use_file else None
            rc_ok, out_ok = run_capture([sys.executable, "-X", "utf8", "-u", "-c", child_code, "0"], logged.append, env=dict(os.environ), log_path=lp_)
            rc_to, out_to = run_capture([sys.executable, "-X", "utf8", "-u", "-c", child_code, "30"], logged.append, env=dict(os.environ), log_path=lp_, timeout=2)
            check("run_capture on a REAL child (%s): stdout and stderr in the text, the child's own exit code; a child that outlives the timeout is killed and comes back as TIMEOUT_RC with what it had printed"
                  % ("log file" if use_file else "pipe"),
                  rc_ok == 3 and "out1" in out_ok and "err1" in out_ok and "out2" in out_ok and rc_to == TIMEOUT_RC and "out1" in out_to and "err1" in out_to and "out2" not in out_to)

    # sweep_until_converged: the fail-closed loop
    outs = iter([_Out(0, itog(100, 7, 0)), _Out(0, itog(93, 0, 0))])
    st, ps = sweep_until_converged("NZDUSD", logs.append, runner=lambda c, **kw: next(outs))
    check("sweep: a pass that fills hours is followed by a confirming pass; two passes, the second one finding nothing new and nothing refused, CONVERGE", st == "converged" and [x["n"] for x in ps] == [1, 2] and ps[-1]["asked"] == 93)
    outs = iter([_Out(0, itog(80, 0, 0))])
    st, ps = sweep_until_converged("NZDUSD", logs.append, runner=lambda c, **kw: next(outs))
    check("sweep: a tape that is already complete converges after ONE pass", st == "converged" and len(ps) == 1)
    outs = iter([_Out(0, itog(100, 5, 3)), _Out(0, itog(100, 2, 1)), _Out(0, itog(100, 0, 1))] + [_Out(0, itog(100, 0, 1))] * 10)
    n_called = []
    st, ps = sweep_until_converged("NZDUSD", logs.append, runner=lambda c, **kw: (n_called.append(1), next(outs))[1], max_passes=4)
    check("sweep: refused hours that never go away end as 'partial' after exactly max_passes passes (FAIL-CLOSED), not as converged", st == "partial" and len(ps) == 4 and len(n_called) == 4)
    outs = iter([_Out(0, itog(100, 5, 0)), _Out(0, itog(100, 5, 0)), _Out(0, itog(100, 5, 0))])
    st, ps = sweep_until_converged("NZDUSD", logs.append, runner=lambda c, **kw: next(outs), max_passes=3)
    check("sweep: a pass that keeps filling hours is not converged either (it must find nothing new)", st == "partial" and len(ps) == 3)
    st, ps = sweep_until_converged("NZDUSD", logs.append, runner=lambda c, **kw: _Out(1, itog(0, 0, 0)))
    check("sweep: a pass with a non-zero return code is 'failed' even if it printed a clean summary", st == "failed" and ps == [])
    st, ps = sweep_until_converged("NZDUSD", logs.append, runner=lambda c, **kw: _Out(0, "crashed before the summary"))
    check("sweep: a pass with no summary is 'failed'", st == "failed")
    gate_calls = []
    st, ps = sweep_until_converged("NZDUSD", logs.append, runner=lambda c, **kw: _Out(0, itog(1, 0, 0)), wait_fn=lambda leg: (gate_calls.append(leg), False)[1])
    check("sweep: an unwell feed stops the loop before any request ('unwell')", st == "unwell" and gate_calls == ["NZDUSD"] and ps == [])
    seen_cmds = []
    outs = iter([_Out(0, itog(9, 1, 0)), _Out(0, itog(8, 0, 0))])
    sweep_until_converged("NZDUSD", logs.append, runner=lambda c, **kw: (seen_cmds.append(c), next(outs))[1], wait_fn=lambda leg: True)
    check("sweep: every pass is the --sweep command of the leg", len(seen_cmds) == 2 and all(c == sweep_cmd("NZDUSD") for c in seen_cmds))
    seen_to = []

    def hung_pass(c, **kw):
        seen_to.append(kw.get("timeout"))
        raise subprocess.TimeoutExpired(c, kw.get("timeout"), output=b"half a summary")
    logs_k = len(logs)
    st, ps = sweep_until_converged("NZDUSD", logs.append, runner=hung_pass)
    check("sweep: a pass that outlives its timeout is killed and the sweep is 'failed' (not waited for), the log says so, and the pass was given SWEEP_PASS_TIMEOUT",
          st == "failed" and ps == [] and seen_to == [SWEEP_PASS_TIMEOUT] and any("killed after" in m for m in logs[logs_k:]))
    with tempfile.TemporaryDirectory() as tdp:
        names = []

        def writing_pass(c, **kw):
            names.append(kw["stdout"].name)
            kw["stdout"].write(itog(10, 3, 0) if len(names) == 1 else itog(7, 0, 0))
            return _Out(0, None)
        st, ps = sweep_until_converged("NZDUSD", logs.append, runner=writing_pass, log_dir=tdp)
        check("sweep with a log directory: every pass writes its own file e4_<LEG>_sweep_pass<k>.log into that directory and the summary is read back from the file",
              st == "converged" and [os.path.basename(n) for n in names] == ["e4_NZDUSD_sweep_pass1.log", "e4_NZDUSD_sweep_pass2.log"] and os.path.dirname(names[0]) == tdp
              and [x["asked"] for x in ps] == [10, 7])

    # occupancy_report with fake windows and fake hours
    hrs = {"D": {dt.datetime(2022, 6, 1, h) for h in range(10)} | {dt.datetime(2026, 7, 15, 0), dt.datetime(2026, 7, 15, 3)}, "R": {dt.datetime(2022, 6, 1, h) for h in range(12)} | {dt.datetime(2022, 5, 31, 23)}}
    rep_ = occupancy_report("NZDUSD", logs.append, duka_fn=lambda: "D", robo_fn=lambda: "R", hours_fn=lambda path: hrs[path])
    check("occupancy: hours in both tapes are not counted; Robo-only hours are listed (the first ones), Dukascopy-only hours counted",
          rep_["robo_only"] == 2 and rep_["robo_only_first"] == ["2022-06-01T10:00:00", "2022-06-01T11:00:00"] and rep_["duka_only"] == 0)
    check("occupancy: only hours inside the window 2022-06-01..2026-07-15 count (an hour of 2022-05-31 and the end day of the window are outside)",
          rep_["duka_hours"] == 10 and rep_["robo_hours"] == 12)
    check("occupancy: a missing window gives None and a line, not a crash", occupancy_report("NZDUSD", logs.append, duka_fn=lambda: "D", robo_fn=lambda: None, hours_fn=lambda path: set()) is None)

    # the sweep marker holds for the window FILE it was made for
    with tempfile.TemporaryDirectory() as tdw:
        wf = os.path.join(tdw, "win.parquet")
        mk = os.path.join(tdw, "marker.json")

        def dump_json(path_, obj_):
            with open(path_, "w", encoding="utf-8") as fh_:
                json.dump(obj_, fh_)
        open(wf, "wb").write(b"PAR1 0123456789 PAR1")
        dump_json(mk, {"converged": True, "window": window_stamp(wf)})
        c1 = _swept(mk, wf)
        with open(wf, "ab") as fh_:
            fh_.write(b"x")
        c2 = _swept(mk, wf)
        c3 = _swept(mk, None)
        c4 = _swept(mk, os.path.join(tdw, "nowhere.parquet"))
        dump_json(mk, {"converged": False, "window": window_stamp(wf)})
        c5 = _swept(mk, wf)
        dump_json(mk, {"converged": True})
        c6 = _swept(mk, wf)
        dump_json(mk, {"converged": True, "window": window_stamp(wf)})
        os.utime(wf, ns=(1, 1))                                   # the same size, another modification time
        c7 = _swept(mk, wf)
        check("_swept: the marker holds only for the window FILE it was made for (size and modification time): not for a window that changed, is missing or is not given, not for a marker without "
              "the window or one that does not say converged", c1 is True and c2 is False and c3 is False and c4 is False and c5 is False and c6 is False and c7 is False)
        check("window_stamp: size and modification time of the file, None for a file that is not there", window_stamp(wf)["size"] == 21 and window_stamp(os.path.join(tdw, "nowhere")) is None)

    # sign_window with fakes: the stamp of the swept window
    marked = []
    q_open = {"gaps": [{"start": "2023-01-02T00:00:00", "end": "2023-01-02T03:00:00", "duration_hours": 3.0}], "verified": False}

    def fake_mark(sym, a_, b_, cache_dir=None, **kw):
        marked.append((sym, a_, b_, cache_dir, kw))

    rc_sg = sign_window("NZDUSD", logs.append, load_fn=lambda sym, a_, b_, c_: q_open, mark_fn=fake_mark)
    check("sign_window stamps the merged window for the whole download window in the Dukascopy cache, WITHOUT allow_large, and the stamp names the sweep and the marker of the leg",
          rc_sg == 0 and len(marked) == 1 and marked[0][:4] == ("NZDUSD", dt.datetime(2022, 6, 1), dt.datetime(2026, 7, 15), CACHE)
          and not marked[0][4].get("allow_large") and "--sweep" in marked[0][4].get("verified_by", "") and "e4_NZDUSD_sweep.json" in marked[0][4].get("verified_by", ""))
    marked.clear()
    rc_sg2 = sign_window("NZDUSD", logs.append, load_fn=lambda sym, a_, b_, c_: dict(q_open, verified=True), mark_fn=fake_mark)
    check("sign_window on a window that is already stamped marks nothing (idempotent) and gives 0", rc_sg2 == 0 and marked == [])
    rc_sg3 = sign_window("NZDUSD", logs.append, load_fn=lambda sym, a_, b_, c_: None, mark_fn=fake_mark)
    check("sign_window without a quality report beside the window gives 1 and marks nothing", rc_sg3 == 1 and marked == [])

    def refusing_mark(sym, a_, b_, cache_dir=None, **kw):
        raise RuntimeError("62h non-holiday hole")
    logs_s = len(logs)
    rc_sg4 = sign_window("NZDUSD", logs.append, load_fn=lambda sym, a_, b_, c_: q_open, mark_fn=refusing_mark)
    check("sign_window: a refused stamp (an oversized hole) gives 1 and the log carries the reason", rc_sg4 == 1 and any("NOT stamped" in m and "62h" in m for m in logs[logs_s:]))
    marked.clear()
    sign_window("GBPCAD", logs.append, cache="X", d0=dt.date(2024, 1, 2), d1=dt.date(2024, 1, 20),
                load_fn=lambda sym, a_, b_, c_: (marked.append(("load", sym, a_, b_, c_)), q_open)[1], mark_fn=fake_mark)
    check("sign_window works on the window it is given (the cache and the dates are parameters)",
          marked[0] == ("load", "GBPCAD", dt.datetime(2024, 1, 2), dt.datetime(2024, 1, 20), "X") and marked[1][:4] == ("GBPCAD", dt.datetime(2024, 1, 2), dt.datetime(2024, 1, 20), "X"))

    # mix_problems on real files in a temporary directory
    with tempfile.TemporaryDirectory() as tdm:
        saved_mp2 = {k: globals()[k] for k in ("window_path", "mix_dir", "current_plan")}
        duka_dir, mixd = os.path.join(tdm, "duka"), os.path.join(tdm, "mix")
        os.makedirs(duka_dir)
        os.makedirs(mixd)
        wpath = os.path.join(duka_dir, "ZZ_2022-06-01_2026-07-15_0123456789abcdef.parquet")
        open(wpath, "wb").write(b"PAR1 old bytes PAR1")
        globals()["mix_dir"] = lambda leg: mixd
        globals()["current_plan"] = lambda leg: ([], None)
        try:
            globals()["window_path"] = lambda sym, cache: None
            check("mix_problems: no merged window in the Dukascopy cache is a problem", len(mix_problems("ZZ")) == 1 and "no merged window" in mix_problems("ZZ")[0])
            globals()["window_path"] = lambda sym, cache: wpath
            check("mix_problems: a window that is not in the mixed cache is a problem", len(mix_problems("ZZ")) == 1 and "not in the mixed cache" in mix_problems("ZZ")[0])
            os.link(wpath, os.path.join(mixd, os.path.basename(wpath)))
            check("mix_problems: the very file of the Dukascopy cache without a quality report beside it is a problem", any("no readable quality report" in x for x in mix_problems("ZZ")) and len(mix_problems("ZZ")) == 1)
            json.dump({"gaps": [], "verified": False}, open(os.path.join(mixd, os.path.basename(wpath) + ".quality.json"), "w"))
            check("mix_problems: a quality report that is not stamped is a problem", any("not stamped" in x for x in mix_problems("ZZ")) and len(mix_problems("ZZ")) == 1)
            json.dump({"gaps": [], "verified": True}, open(os.path.join(mixd, os.path.basename(wpath) + ".quality.json"), "w"))
            check("mix_problems: the linked window with a stamped report is fit for the run", mix_problems("ZZ") == [])
            fresh = wpath + ".new"
            open(fresh, "wb").write(b"PAR1 rewritten by a later sweep PAR1")
            os.replace(fresh, wpath)
            check("mix_problems: a window rewritten after the mix was built (the mix still holds the old bytes) is a problem",
                  any("not the file of the Dukascopy cache" in x for x in mix_problems("ZZ")) and len(mix_problems("ZZ")) == 1)
            os.remove(os.path.join(mixd, os.path.basename(wpath)))
            os.link(wpath, os.path.join(mixd, os.path.basename(wpath)))
            bars_src, pip_src, sha_src = (os.path.join(duka_dir, n) for n in ("bars_rates.parquet", "pip_sizes.json", "w.sha256"))
            open(bars_src, "wb").write(b"PAR1 bars PAR1")
            open(pip_src, "w").write("{}")
            plan_x = [("link", wpath, os.path.join(mixd, os.path.basename(wpath))), ("link", bars_src, os.path.join(mixd, "bars_rates.parquet")),
                      ("copy", sha_src, os.path.join(mixd, "w.sha256")), ("copy", pip_src, os.path.join(mixd, "pip_sizes.json"))]
            got_x = mix_problems("ZZ", plan_fn=lambda leg: (plan_x, None))
            check("mix_problems: every file of the mix plan must be in the mix (bars and pip sizes missing are named); an optional sidecar whose source does not exist is not a problem",
                  got_x == ["missing in the mixed cache: bars_rates.parquet", "missing in the mixed cache: pip_sizes.json"])
            os.link(bars_src, os.path.join(mixd, "bars_rates.parquet"))
            shutil.copy2(pip_src, os.path.join(mixd, "pip_sizes.json"))
            check("mix_problems: with the whole plan in the mix and the window stamped it is fit",
                  mix_problems("ZZ", plan_fn=lambda leg: (plan_x, None)) == [])
            check("mix_problems: a plan that cannot be made (no Robo window of the conversion pair) is a problem too",
                  mix_problems("ZZ", plan_fn=lambda leg: ([], "no Robo window of the conversion pair USDCAD in X"))[-1] == "no Robo window of the conversion pair USDCAD in X")
        finally:
            globals().update(saved_mp2)

    # THE DATA GATE, ASKED THE WAY THE ENGINE RUN ASKS IT (audit of 09.10, N1). The run keeps its slices in memory (NEVOD_NO_SLICE_CACHE=1), so no exact-window report exists and the
    # gate judges the report of the COVERING window in the mixed cache: an unstamped window with a hole stops the foreign arm at the END of a quarter-hour run. Real tick_cache
    # functions, a synthetic window in temporary directories; the meaning is what the gate says, not what the code is made of.
    import numpy as np
    import pandas as pd
    from python_bridge import tick_cache as tc
    gsym = "ZTSTAA"
    g0, g1 = dt.date(2024, 1, 2), dt.date(2024, 1, 20)
    ga, gb = _dt(g0), _dt(g1)
    run_a, run_b = _dt(dt.date(2024, 1, 5)), _dt(dt.date(2024, 1, 18))

    def synth_window(cache_dir, hole_hours):
        path = tc._cache_path(gsym, ga, gb, cache_dir)
        times = pd.date_range("2024-01-02 00:00:00.123", "2024-01-19 23:00:00.123", freq="10min")
        pd.DataFrame({"time": times, "bid": np.linspace(1.10, 1.20, len(times)), "ask": np.linspace(1.1002, 1.2002, len(times))}).to_parquet(path, index=False)
        start = dt.datetime(2024, 1, 10, 14, 0, 0)
        gap = {"start": start.isoformat(), "end": (start + dt.timedelta(hours=hole_hours)).isoformat(), "duration_hours": float(hole_hours), "holiday": None, "edge": False}
        tc._write_quality(path, tc._quality_from_gaps(gsym, [gap], ga, gb))
        return path

    def gate_says(mix_cache):
        """What the worker does with the mixed cache: loads the ticks the way the run does (slices in memory), then asks the data gate."""
        was = os.environ.get("NEVOD_NO_SLICE_CACHE")
        os.environ["NEVOD_NO_SLICE_CACHE"] = env_run()["NEVOD_NO_SLICE_CACHE"]
        try:
            ticks = tc.load_or_fetch_mmap(gsym, run_a, run_b, cache_dir=mix_cache, require_cache=True)
            if len(ticks) == 0:
                return "no ticks"
            tc.assert_data_verified(gsym, run_a, run_b, cache_dir=mix_cache)
            return "passes"
        except tc.UnverifiedDataError:
            return "refuses"
        finally:
            if was is None:
                os.environ.pop("NEVOD_NO_SLICE_CACHE", None)
            else:
                os.environ["NEVOD_NO_SLICE_CACHE"] = was

    with tempfile.TemporaryDirectory() as tdg:
        saved_gate = globals()["mix_dir"]
        src_a, mix_a = os.path.join(tdg, "duka_a"), os.path.join(tdg, "mix_a")
        src_b, mix_b = os.path.join(tdg, "duka_b"), os.path.join(tdg, "mix_b")
        for d_ in (src_a, mix_a, src_b, mix_b):
            os.makedirs(d_)
        try:
            globals()["mix_dir"] = lambda leg: mix_a
            wp = synth_window(src_a, 3)
            plan_g = mix_plan(gsym, wp, "unused-bars", None, None)[:3]
            apply_plan(plan_g)
            before = gate_says(mix_a)
            signed_before = window_signed(gsym, src_a, g0, g1)
            check("THE DATA GATE (N1): with the slices kept in memory an UNSTAMPED merged window with a 3-hour hole stops the foreign arm, and no exact-window file appears in the mix",
                  before == "refuses" and sorted(n for n in os.listdir(mix_a) if n.endswith(".parquet")) == [os.path.basename(wp)])
            rc_gate = sign_window(gsym, lambda m: None, cache=src_a, d0=g0, d1=g1)
            check("window_signed: False before the stamp, True after it, False for a window that is not there",
                  signed_before is False and window_signed(gsym, src_a, g0, g1) is True and window_signed(gsym, os.path.join(tdg, "nowhere"), g0, g1) is False)
            apply_plan(plan_g)                  # the refresh brings the stamp into the mix that was built BEFORE it
            check("THE DATA GATE (N1): after sign_window and the refresh of the mix, the same window passes the gate", rc_gate == 0 and gate_says(mix_a) == "passes")
            globals()["mix_dir"] = lambda leg: mix_b
            wp2 = synth_window(src_b, 60)
            plan_b = mix_plan(gsym, wp2, "unused-bars", None, None)[:3]
            apply_plan(plan_b)
            rc_big = sign_window(gsym, lambda m: None, cache=src_b, d0=g0, d1=g1)
            apply_plan(plan_b)
            check("THE DATA GATE: a 60-hour hole outside holidays is NOT stamped (sign_window gives 1) and the gate keeps refusing the mix, however often it is refreshed",
                  rc_big == 1 and gate_says(mix_b) == "refuses")
        finally:
            globals()["mix_dir"] = saved_gate

    # clean_mix guards
    with tempfile.TemporaryDirectory() as td0:
        saved_clean = {k: globals()[k] for k in ("mix_dir", "report_base")}
        globals()["mix_dir"] = lambda leg: os.path.join(td0, "Nevod_tick_cache_t576_%s_mix" % leg)
        globals()["report_base"] = lambda leg: os.path.join(td0, "T414_%s.json" % leg)
        removed = []
        try:
            os.makedirs(mix_dir("NZDUSD"))
            check("clean_mix: no report yet - the mixed cache stays (exit 1)", clean_mix("NZDUSD", logs.append, rmtree=removed.append) == 1 and removed == [])
            open(report_base("NZDUSD"), "w").write("{}")
            check("clean_mix: with the report in place the mix directory of the leg, and only it, is removed", clean_mix("NZDUSD", logs.append, rmtree=removed.append) == 0 and removed == [os.path.normpath(mix_dir("NZDUSD"))])
            removed.clear()
            check("clean_mix: nothing to remove is not an error", clean_mix("USDCAD", logs.append, rmtree=removed.append, exists=lambda p: p.endswith("T414_USDCAD.json")) == 0 and removed == [])
            globals()["mix_dir"] = lambda leg: os.path.join(td0, "some_other_directory")
            check("clean_mix: a path that is not the leg's mix directory is refused (exit 2) whatever exists", clean_mix("NZDUSD", logs.append, rmtree=removed.append) == 2 and removed == [])
        finally:
            globals().update(saved_clean)
    try:
        clean_mix("USDJPY")
        clean_refused = False
    except SystemExit:
        clean_refused = True
    check("clean_mix: a leg that is not one of the six is refused", clean_refused)

    # prepare: the order of the steps with fakes
    with tempfile.TemporaryDirectory() as td:
        steps = []
        state = {"merged": False, "bars": False, "sweeps": []}
        saved = {k: globals()[k] for k in ("window_path", "bars_path", "sweep_marker", "conv_pair", "apply_plan", "mix_dir", "occupancy_report", "sign_window", "free_gb", "PASS_LOG_DIR", "window_stamp")}
        saved_e4 = E4.missing_months
        try:
            E4.missing_months = lambda leg, *a_, **k_: []
            globals()["window_path"] = lambda sym, cache: ("W" if state["merged"] else None)
            globals()["bars_path"] = lambda leg, cache=CACHE: os.path.join(td, "bars.parquet")
            globals()["sweep_marker"] = lambda leg: os.path.join(td, "sweep.json")
            globals()["conv_pair"] = lambda leg: None
            globals()["apply_plan"] = lambda plan, **kw: []
            globals()["mix_dir"] = lambda leg: os.path.join(td, "mix")
            globals()["occupancy_report"] = lambda leg, log=print, **kw: {"duka_hours": 30000, "robo_hours": 30010, "robo_only": 12, "duka_only": 2, "robo_only_first": ["2023-01-02T00:00:00"]}
            os.makedirs(os.path.join(td, "mix"))
            sign_rc = {"v": 0}
            globals()["sign_window"] = lambda leg, log=print, **kw: (steps.append("sign"), sign_rc["v"])[1]
            globals()["free_gb"] = lambda p: 99.0
            globals()["PASS_LOG_DIR"] = None
            state["stamp"] = {"size": 1, "mtime_ns": 2}
            globals()["window_stamp"] = lambda path: dict(state["stamp"]) if path else None
            state["sweeps"] = [itog(100, 7, 0), itog(93, 0, 0)]

            def runner(cmd, env=None, **kw):
                name = os.path.basename(cmd[4])
                steps.append(name)
                if name == "duka_merge_window.py":
                    state["merged"] = True
                if name == "duka_build_rates.py":
                    open(os.path.join(td, "bars.parquet"), "w").write("x")
                if name == "duka_repair_gaps.py":
                    text_ = state["sweeps"].pop(0) if state["sweeps"] else itog(93, 0, 0)
                    if hasattr(kw.get("stdout"), "write"):                  # the pass was given a log file: write into it, as the real step does
                        kw["stdout"].write(text_)
                        return _Out(0, None)
                    return _Out(0, text_)
                return _Out(0, "")

            rc = prepare("NZDUSD", log=logs.append, runner=runner, wait_fn=lambda s: True)
            marker_doc = json.load(open(os.path.join(td, "sweep.json"), encoding="utf-8"))
            check("prepare: merge, the sweep until it converges (two passes here), the STAMP of the swept window, bars - in this order - and then ready",
                  rc == 0 and steps == ["duka_merge_window.py", "duka_repair_gaps.py", "duka_repair_gaps.py", "sign", "duka_build_rates.py"])
            check("prepare: the sweep marker says converged, keeps both passes, the hours the feed left empty and the occupancy comparison with Robo",
                  marker_doc["converged"] is True and [x["n"] for x in marker_doc["passes"]] == [1, 2] and marker_doc["hours_still_empty"] == 93 and marker_doc["occupancy"]["robo_only"] == 12
                  and marker_doc["window"] == {"size": 1, "mtime_ns": 2})
            steps.clear()
            rc = prepare("NZDUSD", log=logs.append, runner=runner, wait_fn=lambda s: True)
            check("prepare on a prepared leg repeats no step but the (idempotent) stamp check", rc == 0 and steps == ["sign"])
            state["stamp"] = {"size": 5, "mtime_ns": 9}
            state["sweeps"] = [itog(3, 0, 0)]
            steps.clear()
            rc = prepare("NZDUSD", log=logs.append, runner=runner, wait_fn=lambda s: True)
            marker_doc2 = json.load(open(os.path.join(td, "sweep.json"), encoding="utf-8"))
            check("prepare: the sweep marker belongs to THE FILE it was made for: a window that is not the same file any more (deleted and merged again) is swept again, and the marker takes the new stamp",
                  rc == 0 and steps == ["duka_repair_gaps.py", "sign"] and marker_doc2["window"] == {"size": 5, "mtime_ns": 9})
            state["stamp"] = {"size": 1, "mtime_ns": 2}
            open(os.path.join(td, "sweep.json"), "w").write("{}")
            state["sweeps"] = [itog(5, 0, 0)]
            steps.clear()
            rc = prepare("NZDUSD", log=logs.append, runner=runner, wait_fn=lambda s: True)
            check("prepare: a marker that does not say 'converged' (the repair marker of the first version) does NOT count, the sweep runs again", rc == 0 and steps == ["duka_repair_gaps.py", "sign"])
            os.remove(os.path.join(td, "sweep.json"))
            steps.clear()
            rc = prepare("NZDUSD", log=logs.append, runner=runner, wait_fn=lambda s: False)
            check("prepare: an unwell feed postpones the sweep (exit 2) and writes no marker", rc == 2 and not os.path.exists(os.path.join(td, "sweep.json")) and steps == [])
            state["sweeps"] = [itog(100, 5, 3)] * SWEEP_MAX_PASSES
            os.remove(os.path.join(td, "bars.parquet"))
            rc = prepare("NZDUSD", log=logs.append, runner=runner, wait_fn=lambda s: True)
            check("prepare FAIL-CLOSED: refused hours after the last sweep pass give exit 5, NO marker and no bars (the leg is not ready)",
                  rc == 5 and not os.path.exists(os.path.join(td, "sweep.json")) and not os.path.exists(os.path.join(td, "bars.parquet")) and steps.count("duka_repair_gaps.py") == SWEEP_MAX_PASSES and "duka_build_rates.py" not in steps)
            steps.clear()
            state["sweeps"] = ["no summary here"]
            rc = prepare("NZDUSD", log=logs.append, runner=runner, wait_fn=lambda s: True)
            check("prepare: a sweep that prints no summary fails the step (exit 1), no marker", rc == 1 and not os.path.exists(os.path.join(td, "sweep.json")))
            globals()["PASS_LOG_DIR"] = td
            state["sweeps"] = [itog(4, 0, 0)]
            steps.clear()
            rc = prepare("NZDUSD", log=logs.append, runner=runner, wait_fn=lambda s: True)
            check("prepare: the passes of the sweep write their output into PASS_LOG_DIR (e4_<LEG>_sweep_pass<k>.log), so that a long pass can be followed",
                  rc == 0 and os.path.exists(os.path.join(td, "e4_NZDUSD_sweep_pass1.log")))
            globals()["PASS_LOG_DIR"] = None
            # the stamp and the room: a window that cannot be stamped is not ready (exit 6); the merge wants PREPARE_MIN_FREE_GB
            json.dump({"leg": "NZDUSD", "converged": True, "window": {"size": 1, "mtime_ns": 2}}, open(os.path.join(td, "sweep.json"), "w"))
            if os.path.exists(os.path.join(td, "bars.parquet")):
                os.remove(os.path.join(td, "bars.parquet"))
            steps.clear()
            sign_rc["v"] = 1
            rc = prepare("NZDUSD", log=logs.append, runner=runner, wait_fn=lambda s: True)
            check("prepare: a merged window that cannot be stamped gives exit 6, builds no bars and leaves the sweep marker (the sweep is not the problem)",
                  rc == 6 and steps == ["sign"] and not os.path.exists(os.path.join(td, "bars.parquet")) and os.path.exists(os.path.join(td, "sweep.json")))
            sign_rc["v"] = 0
            steps.clear()
            globals()["free_gb"] = lambda p: PREPARE_MIN_FREE_GB - 0.1
            rc = prepare("NZDUSD", log=logs.append, runner=runner, wait_fn=lambda s: True)
            check("prepare: with less than PREPARE_MIN_FREE_GB free it stops before any step (exit 3)", rc == 3 and steps == [])
            globals()["free_gb"] = lambda p: PREPARE_MIN_FREE_GB
            rc = prepare("NZDUSD", log=logs.append, runner=runner, wait_fn=lambda s: True)
            check("prepare: with exactly PREPARE_MIN_FREE_GB free it goes on", rc == 0 and steps == ["sign", "duka_build_rates.py"])
            globals()["free_gb"] = lambda p: 99.0
            # a leg with a conversion pair: the Robo window of the pair comes from OUR cache and goes into the mix plan
            json.dump({"leg": "EURCAD", "converged": True, "window": {"size": 1, "mtime_ns": 2}}, open(os.path.join(td, "sweep.json"), "w"))
            open(os.path.join(td, "bars.parquet"), "w").write("x")
            from python_bridge import tick_cache as _tc
            looked = []
            plans = []
            saved_find = _tc._find_covering_window
            _tc._find_covering_window = lambda sym, lo, hi, cache, **kw: (looked.append((sym, cache)), "ROBO_" + sym)[1]
            readme_p = os.path.join(td, "mix", "README.txt")
            if os.path.exists(readme_p):
                os.remove(readme_p)
            globals()["conv_pair"] = lambda leg: "USDCAD"
            globals()["window_path"] = lambda sym, cache: "W"
            globals()["apply_plan"] = lambda plan, **kw: (plans.append(plan), [])[1]
            try:
                rc = prepare("EURCAD", log=logs.append, runner=runner, wait_fn=lambda s: True)
            finally:
                _tc._find_covering_window = saved_find
            check("prepare: the Robo window of the conversion pair is looked up in OUR cache and put into the mix plan",
                  rc == 0 and looked == [("USDCAD", OURS)] and len(plans) == 1 and any(s == "ROBO_USDCAD" for _k, s, _d in plans[0]))
            check("prepare: the README of a leg with a conversion pair names that pair (it is written with the pair the plan was made for)",
                  os.path.exists(readme_p) and "USDCAD" in open(readme_p, encoding="utf-8").read())
            _tc._find_covering_window = lambda sym, lo, hi, cache, **kw: None
            try:
                rc = prepare("EURCAD", log=logs.append, runner=runner, wait_fn=lambda s: True)
            finally:
                _tc._find_covering_window = saved_find
            check("prepare: no Robo window of the conversion pair in OUR cache gives exit 1 and a line that names the pair (the mix cannot be made)",
                  rc == 1 and any("no Robo window of the conversion pair USDCAD" in m for m in logs[-3:]))
            globals()["conv_pair"] = saved["conv_pair"]
            globals()["window_path"] = saved["window_path"]
            globals()["apply_plan"] = lambda plan, **kw: []
            E4.missing_months = lambda leg, *a_, **k_: [(dt.date(2022, 6, 1), dt.date(2022, 7, 1))]
            slept = []
            rc = prepare("NZDUSD", log=logs.append, runner=runner, wait_fn=lambda s: True, sleep_fn=slept.append, poll=10.0, max_wait=30.0)
            check("prepare waits for an incomplete download and gives up after max_wait with exit 2", rc == 2 and slept == [10.0, 10.0, 10.0])
        finally:
            E4.missing_months = saved_e4
            globals().update(saved)

    # the status line of a leg: the columns follow the files
    saved_st = {k: globals()[k] for k in ("window_path", "window_signed")}
    globals()["window_path"] = lambda sym, cache: "W" if sym == "NZDUSD" else None
    globals()["window_signed"] = lambda leg, *a_, **k_: leg == "NZDUSD"
    try:
        st_lines = status_lines()
    finally:
        globals().update(saved_st)
    check("status: one line per leg; 'merged' and 'signed' stand only where the leg has its window and its stamp",
          len(st_lines) == 6 and st_lines[0].startswith("NZDUSD") and "merged" in st_lines[0].split() and "signed" in st_lines[0].split()
          and all("merged" not in ln.split() and "signed" not in ln.split() for ln in st_lines[1:]))

    # main(): the wiring with fakes (the environment variable of the Dukascopy cache only for PREPARE, the gates, the upper-cased leg)
    import contextlib
    import io
    g = globals()
    keep = {k: g[k] for k in ("prepare", "run_arms")}
    keep_e4 = E4.wait_healthy
    seen = {}
    saved_env_var = os.environ.get("NEVOD_TICK_CACHE_DIR")
    quiet = io.StringIO()
    try:
        g["prepare"] = lambda leg, **kw: (seen.update(prepare=leg, wait_fn=kw.get("wait_fn"), env=os.environ.get("NEVOD_TICK_CACHE_DIR")), 0)[1]
        g["run_arms"] = lambda leg, **kw: (seen.update(run=leg, heavy_fn=kw.get("heavy_fn"), env_run=os.environ.get("NEVOD_TICK_CACHE_DIR")), 0)[1]
        E4.wait_healthy = lambda s, p, **kw: ("gate", s, p)
        os.environ.pop("NEVOD_TICK_CACHE_DIR", None)
        rc_prepare = main(["--prepare", "nzdusd"])
        gate_answer = seen["wait_fn"]("NZDUSD") if callable(seen.get("wait_fn")) else None
        os.environ.pop("NEVOD_TICK_CACHE_DIR", None)
        rc_run = main(["--run", "usdcad"])
        with contextlib.redirect_stdout(quiet):
            rc_status = main(["--status"])
    finally:
        g.update(keep)
        E4.wait_healthy = keep_e4
        if saved_env_var is None:
            os.environ.pop("NEVOD_TICK_CACHE_DIR", None)
        else:
            os.environ["NEVOD_TICK_CACHE_DIR"] = saved_env_var
    check("main --prepare: the leg is upper-cased, the Dukascopy cache variable is set for it, the repair is gated by the feed's health",
          rc_prepare == 0 and seen.get("prepare") == "NZDUSD" and seen.get("env") == CACHE and gate_answer == ("gate", "NZDUSD", E4.probe_feed))
    check("main --run: the leg is upper-cased, the heavy-job check is heavy_running, and the Dukascopy cache variable is NOT set for it",
          rc_run == 0 and seen.get("run") == "USDCAD" and seen.get("heavy_fn") is heavy_running and seen.get("env_run") is None)
    check("main --status prints one line per leg", rc_status == 0 and len(quiet.getvalue().strip().splitlines()) == 6)
    check("a leg that is not one of the six is refused", _refused("USDJPY"))
    print("%d failed" % len(fails))
    for name in fails:
        print("  - " + name)                       # the project's convention: scripts/mutation_check.py reads the failed checks from these lines
    return 1 if fails else 0


def _refused(leg: str) -> bool:
    try:
        prepare(leg)
        return False
    except SystemExit:
        return True


if __name__ == "__main__":
    sys.exit(main())
