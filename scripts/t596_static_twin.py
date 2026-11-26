"""T-596: THE STATIC TWIN OF THE POOL - the same random-geometry candidates run with the volatility schedule OFF and the ADX gate OFF, so that the written step and take are the geometry a basket really traded.

Why. The pool runs of T-594.2 are ADAPTIVE: every champion card has the ADX gate on and the engine rescales the base step and take every hour by the volatility ratio (0.5-3.0), the tier add-ons unscaled
(python_bridge/policy.py:62-77, core-digger 13.10), so the step and take of the geometry tables are NOMINAL. t485_reserve.run_history(static=True) (T-582) is the STATIC twin of a config: schedule off, use_adx_gate
False. This module runs the first N unselected f_ candidates of a pair (logs/t509/fresh_<SYM>.json, saved order) on both history windows under that twin, into their own document directory
logs/t485_hist/static/ (the file names are the pool's, so scripts/t594_geometry_hangs.py reads them with --dir), never overwriting an adaptive document.

    python -X utf8 scripts/t596_static_twin.py --self-test
    python -X utf8 scripts/t596_static_twin.py --status EURCAD,USDJPY --n 24
    python -X utf8 scripts/gated.py T596_static -- python -u -X utf8 scripts/t596_static_twin.py --run EURCAD,USDJPY --n 24 --eras early,mid --workers 2
    python -X utf8 scripts/t596_static_twin.py --one EURCAD early f_05822dff          # what the runner starts (one run)
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SUB = "static"
LEGS = ("EURCAD", "USDJPY")
ERAS = ("early", "mid")
N = 24
SOURCE = "fresh"                                             # the candidate file: fresh (the pool's unselected set) or ceilp (the paired ceiling set of T-594.9, logs/t509/ceilp_<SYM>.json: p15_ twins and p06..p12_, ALL run, n is ignored)
SKIP = ("champion", "noop")


def candidates(sym: str, n: int, loader=None) -> tuple:
    """(names, patches): the first `n` candidates of the pair's fresh set in the saved order, the champion and the noop left out."""
    if loader is None:
        import t509_rank_transfer as T
        if SOURCE == "ceilp":
            import t594_ceiling_paired as CP
            CP.install()                                                  # routes the tournament's candidate source 'ceilp' to logs/t509/ceilp_<SYM>.json (the tournament knows only pool and fresh)
        loader = lambda s: T.load_cands(s, SOURCE)                                  # noqa: E731
    c = loader(sym)
    names = [x for x in c["chosen"] if x not in SKIP]
    names = names if SOURCE == "ceilp" else names[:n]
    return names, {nm: c["patch"][nm] for nm in names}


def static_patch(patch: dict) -> dict:
    """The patch the static twin carries: run_history(static=True) adds use_adx_gate False to it, and the saved document stores that, so the identity of a saved document is asked with it."""
    return dict(patch, use_adx_gate=False)


def path_of(sym: str, era: str, name: str) -> str:
    import t485_reserve as R
    import t508_floor_levers as T8
    d0, d1 = T8.COMMON_ERA[era]
    return R.hist_path(sym, d0, d1, arm=name, sub=SUB)


def job_list(syms, n: int, eras, loader=None) -> list:
    """[(sym, era, name)] of every run asked, era by era, pair by pair, candidate by candidate."""
    out = []
    for sym in syms:
        names, _p = candidates(sym, n, loader)
        for e in eras:
            out.extend((sym, e, nm) for nm in names)
    return out


def todo(syms, n: int, eras, loader=None, done=None) -> list:
    """The jobs whose static document is not saved yet; `done(sym, era, name, patch)` answers True for a saved document of the current identity (default: t485_reserve.resume)."""
    import t485_reserve as R
    if done is None:
        done = lambda sym, era, nm, patch: R.resume(path_of(sym, era, nm), R.doc_identity(sym, static_patch(patch)), log=lambda *_: None)    # noqa: E731
    out = []
    for sym in syms:
        names, patches = candidates(sym, n, loader)
        out.extend((sym, e, nm) for e in eras for nm in names if not done(sym, e, nm, patches[nm]))
    return out


def run_one(sym: str, era: str, name: str, log=print) -> str:
    """One static run: resume a saved document of this identity, else R.run_history(static=True) into the static directory."""
    import t485_reserve as R
    import t508_floor_levers as T8
    _names, patches = candidates(sym, 10 ** 6)
    if name not in patches:
        raise SystemExit("[T-596] %s: candidate %s is not in the fresh set" % (sym, name))
    patch = patches[name]
    if R.resume(path_of(sym, era, name), R.doc_identity(sym, static_patch(patch)), log=log):
        return path_of(sym, era, name)
    d0, d1 = T8.COMMON_ERA[era]
    return R.run_history(sym, d0, d1, log=log, config_patch=patch, arm=name, sub=SUB, static=True)


def judge_mini(static_doc: dict, adaptive_doc: dict, patch: dict) -> list:
    """predict_1013g item (1) for one candidate-window: the static document carries static=true, use_adx_gate False and the candidate's own fields in its config_patch, and its cycles differ from the adaptive
    document of the same candidate; each line HIT or MISS with the numbers."""
    cp = static_doc.get("config_patch") or {}
    own = all(cp.get(k) == v for k, v in patch.items())
    ca, cs = adaptive_doc["cycles_raw"], static_doc["cycles_raw"]
    same = len(ca) == len(cs) and all(abs((x.get("profit") or 0) - (y.get("profit") or 0)) < 1e-9 for x, y in zip(ca, cs))
    L = ["%s: %s" % ("HIT " if static_doc.get("static") is True else "MISS", "the document carries static=%s" % static_doc.get("static")),
         "%s: %s" % ("HIT " if cp.get("use_adx_gate") is False else "MISS", "config_patch use_adx_gate=%s" % cp.get("use_adx_gate")),
         "%s: %s" % ("HIT " if own else "MISS", "the candidate's own %d fields are in the config_patch" % len(patch)),
         "%s: %s" % ("HIT " if not same else "MISS", "cycles %d static against %d adaptive%s" % (len(cs), len(ca), " (IDENTICAL profits: the twin did nothing)" if same else ""))]
    return L


def child_argv(sym: str, era: str, name: str) -> list:
    return [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__)] + (["--source", SOURCE] if SOURCE != "fresh" else []) + ["--one", sym, era, name]


def run_all(syms, n: int, eras, workers: int, log=print, starter=None, poll: float = 15.0, sleep=time.sleep, avail=None, expected=None) -> int:
    """All the missing static runs, `workers` at a time and a new one only when the machine has the memory (the pool runner's own rule, t509.mem_ok); a failed run is logged and left (resumable)."""
    import t509_rank_transfer as T
    expected = expected or T.expected_peak_mb
    jobs = todo(syms, n, eras)
    log("[T-596] %d static runs to do" % len(jobs))
    start = starter or (lambda j: subprocess.Popen(child_argv(*j), cwd=ROOT, stdout=open(os.path.join(ROOT, "logs", "t596_%s_%s_%s.log" % j), "a", encoding="utf-8"), stderr=subprocess.STDOUT))
    live, failed, t_idle = [], [], time.time()
    while jobs or live:
        for p, j in list(live):
            rc = p.poll()
            if rc is not None:
                live.remove((p, j))
                if rc != 0:
                    failed.append((j, rc))
                    log("[T-596] %s %s %s: exit %d" % (j + (rc,)))
        while jobs and len(live) < workers and T.mem_ok(expected(jobs[0][0], jobs[0][1]), avail() if avail else None):
            j = jobs.pop(0)
            live.append((start(j), j))
            t_idle = time.time()
        if jobs and not live and time.time() - t_idle > 3 * 3600.0:
            log("[T-596] no memory for a run for three hours, %d left - leaving (resumable)" % len(jobs))
            return 5
        if jobs or live:
            sleep(poll)
    log("[T-596] done, failed %d" % len(failed))
    return 3 if failed else 0


def status(syms, n: int, eras, log=print) -> dict:
    jobs = job_list(syms, n, eras)
    left = todo(syms, n, eras)
    log("[T-596] %d runs asked, %d saved, %d to do" % (len(jobs), len(jobs) - len(left), len(left)))
    return {"asked": len(jobs), "left": len(left)}


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--run", metavar="SYMS")
    ap.add_argument("--status", metavar="SYMS")
    ap.add_argument("--one", nargs=3, metavar=("SYM", "ERA", "NAME"))
    ap.add_argument("--judge", nargs=3, metavar=("SYM", "ERA", "NAME"), help="the judged mini-run: one saved static document against the adaptive one of the pool")
    ap.add_argument("--n", type=int, default=N)
    ap.add_argument("--eras", default=",".join(ERAS))
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--source", default="fresh", choices=("fresh", "ceilp"), help="the candidate file: the fresh set of the pool, or the paired ceiling set (T-598)")
    return ap


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    fake = {"EURCAD": {"chosen": ["champion", "f_00000001", "f_00000002", "noop", "f_00000003", "f_00000004"], "patch": {"f_00000001": {"a": 1}, "f_00000002": {"a": 2}, "f_00000003": {"a": 3}, "f_00000004": {"a": 4}}},
            "USDJPY": {"chosen": ["champion", "f_000000aa", "f_000000bb"], "patch": {"f_000000aa": {"b": 1}, "f_000000bb": {"b": 2}}}}
    loader = lambda s: fake[s]                                                                  # noqa: E731
    names, patches = candidates("EURCAD", 3, loader)
    check(names == ["f_00000001", "f_00000002", "f_00000003"] and patches == {"f_00000001": {"a": 1}, "f_00000002": {"a": 2}, "f_00000003": {"a": 3}}, (names, patches))            # the champion and the noop are left out, the order is the saved one, n cuts
    check(candidates("USDJPY", 10, loader)[0] == ["f_000000aa", "f_000000bb"], "n larger than the set")
    check(static_patch({"a": 1}) == {"a": 1, "use_adx_gate": False} and static_patch({"use_adx_gate": True}) == {"use_adx_gate": False}, "the twin switches the ADX gate off")
    jl = job_list(("EURCAD", "USDJPY"), 2, ("early", "mid"), loader)
    check(jl == [("EURCAD", "early", "f_00000001"), ("EURCAD", "early", "f_00000002"), ("EURCAD", "mid", "f_00000001"), ("EURCAD", "mid", "f_00000002"),
                 ("USDJPY", "early", "f_000000aa"), ("USDJPY", "early", "f_000000bb"), ("USDJPY", "mid", "f_000000aa"), ("USDJPY", "mid", "f_000000bb")], jl)
    seen = []

    def done(sym, era, nm, patch):
        seen.append((sym, era, nm, patch))
        return (era == "early" and nm == "f_00000001")
    td = todo(("EURCAD",), 2, ("early", "mid"), loader, done)
    check(td == [("EURCAD", "early", "f_00000002"), ("EURCAD", "mid", "f_00000001"), ("EURCAD", "mid", "f_00000002")] and seen[0] == ("EURCAD", "early", "f_00000001", {"a": 1}), (td, seen))
    p = path_of("EURCAD", "early", "f_00000001")
    check(p.replace("\\", "/").endswith("/logs/t485_hist/static/EURCAD_f_00000001_2010-05-20_2014-12-01.json.gz") and path_of("USDJPY", "mid", "f_000000aa").endswith("USDJPY_f_000000aa_2015-01-20_2022-05-01.json.gz"), p)
    adaptive = {"cycles_raw": [{"profit": 1.0}, {"profit": 2.0}]}
    jm = judge_mini({"static": True, "config_patch": {"a": 1, "use_adx_gate": False}, "cycles_raw": [{"profit": 1.0}, {"profit": 2.5}, {"profit": 0.0}]}, adaptive, {"a": 1})
    check(jm == ["HIT : the document carries static=True", "HIT : config_patch use_adx_gate=False", "HIT : the candidate's own 1 fields are in the config_patch", "HIT : cycles 3 static against 2 adaptive"], jm)
    jb = judge_mini({"static": False, "config_patch": {"a": 2}, "cycles_raw": [{"profit": 1.0}, {"profit": 2.0}]}, adaptive, {"a": 1})
    check(jb[0].startswith("MISS") and jb[1] == "MISS: config_patch use_adx_gate=None" and jb[2].startswith("MISS") and jb[3].startswith("MISS") and "IDENTICAL profits" in jb[3], jb)
    check(judge_mini({"config_patch": {"use_adx_gate": True}, "cycles_raw": []}, {"cycles_raw": []}, {})[0] == "MISS: the document carries static=None", "a missing static flag")
    same = {"static": True, "config_patch": {"use_adx_gate": False}, "cycles_raw": [{"profit": None}, {"profit": 0.0}]}
    check(judge_mini(same, {"cycles_raw": [{"profit": 0.0}, {"profit": None}]}, {})[3].startswith("MISS") and judge_mini(same, {"cycles_raw": [{"profit": 0.0}]}, {})[3].startswith("HIT ")
          and judge_mini(dict(same, cycles_raw=[{"profit": 0.0}]), {"cycles_raw": [{"profit": 1e-9}]}, {})[3].startswith("HIT ") and judge_mini(dict(same, cycles_raw=[{"profit": 0.0}]), {"cycles_raw": [{"profit": 0.9e-9}]}, {})[3].startswith("MISS")
          and judge_mini(dict(same, cycles_raw=[{"profit": 0.0}]), {"cycles_raw": [{"profit": 1.5e-9}]}, {})[3].startswith("HIT "), "identical cycles: None is 0, a profit apart by 1e-9 or more differs, a longer list differs")
    # run_one: resume answers -> the saved path, no run; else R.run_history(static=True) with the candidate's OWN patch (the twin adds the ADX switch itself)
    import t485_reserve as R
    saved = (R.resume, R.run_history, globals()["candidates"])
    calls = []
    try:
        globals()["candidates"] = lambda sym, n, loader=None: (["f_1"], {"f_1": {"grid_step_base_pips_buy": 7}})
        R.resume = lambda path, want, log=print: calls.append(("resume", os.path.basename(path), want["config_patch"])) or True
        R.run_history = lambda *a, **k: calls.append(("run", a, k)) or "RUN"
        check(run_one("EURCAD", "early", "f_1", log=lambda m: None).endswith("EURCAD_f_1_2010-05-20_2014-12-01.json.gz") and calls == [("resume", "EURCAD_f_1_2010-05-20_2014-12-01.json.gz", {"grid_step_base_pips_buy": 7, "use_adx_gate": False})], calls)
        del calls[:]
        R.resume = lambda path, want, log=print: False
        out = run_one("USDJPY", "mid", "f_1", log=lambda m: None)
        check(out == "RUN" and calls[0][1][:3] == ("USDJPY", "2015-01-20", "2022-05-01") and calls[0][2]["config_patch"] == {"grid_step_base_pips_buy": 7} and calls[0][2]["arm"] == "f_1" and calls[0][2]["sub"] == "static" and calls[0][2]["static"] is True, calls)
        try:
            run_one("EURCAD", "early", "f_unknown")
        except SystemExit as e:
            check("f_unknown" in str(e), e)
        else:
            raise AssertionError("an unknown candidate must stop")
    finally:
        R.resume, R.run_history, globals()["candidates"] = saved
    # the dispatch of main (the functions are replaced, the routing is judged)
    msgs = []
    saved_fn = (globals()["run_one"], globals()["run_all"], globals()["status"])
    routed = []
    try:
        globals()["run_one"] = lambda *a, **k: routed.append(("one", a)) or "x"
        globals()["run_all"] = lambda *a, **k: routed.append(("all", a)) or 7
        globals()["status"] = lambda *a, **k: routed.append(("status", a))
        check(main(["--one", "eurcad", "early", "f_x"]) == 0 and main(["--run", "eurcad,usdjpy", "--n", "5", "--eras", "mid", "--workers", "3"]) == 7 and main(["--status", "eurcad"]) == 0, routed)
        check(routed == [("one", ("EURCAD", "early", "f_x")), ("all", (["EURCAD", "USDJPY"], 5, ["mid"], 3)), ("status", (["EURCAD"], 24, ["early", "mid"]))], routed)
    finally:
        globals()["run_one"], globals()["run_all"], globals()["status"] = saved_fn
    # status counts what is asked and what is left
    saved_todo, saved_jobs = globals()["todo"], globals()["job_list"]
    try:
        globals()["job_list"] = lambda syms, n, eras, loader=None: [1, 2, 3, 4, 5]
        globals()["todo"] = lambda syms, n, eras, loader=None, done=None: [1, 2]
        stt = status(("EURCAD",), 2, ("early",), log=msgs.append)
        check(stt == {"asked": 5, "left": 2} and msgs == ["[T-596] 5 runs asked, 3 saved, 2 to do"], (stt, msgs))
    finally:
        globals()["todo"], globals()["job_list"] = saved_todo, saved_jobs
    # the judged mini-run through main: two temporary documents, the candidate's patch
    import gzip
    import tempfile
    import contextlib
    import t485_reserve as R2
    with tempfile.TemporaryDirectory() as td:
        sp, ap_ = os.path.join(td, "s.json.gz"), os.path.join(td, "a.json.gz")
        with gzip.open(sp, "wt", encoding="utf-8") as f:
            json.dump({"static": True, "config_patch": {"use_adx_gate": False, "k": 1}, "cycles_raw": [{"profit": 1.0}, {"profit": 2.0}]}, f)
        with gzip.open(ap_, "wt", encoding="utf-8") as f:
            json.dump({"cycles_raw": [{"profit": 1.0}]}, f)
        saved_j = (globals()["path_of"], globals()["candidates"], R2.hist_path)
        try:
            globals()["path_of"] = lambda sym, era, nm: sp
            globals()["candidates"] = lambda sym, n, loader=None: (["f_9"], {"f_9": {"k": 1}}) if sym == "EURCAD" else (["f_8"], {"f_8": {"k": 2}})
            seen_args = []
            R2.hist_path = lambda sym, d0, d1, arm="", sub="": seen_args.append((sym, d0, d1, arm, sub)) or ap_
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                check(main(["--judge", "eurcad", "early", "f_9"]) == 0, "judge")
            outl = buf.getvalue().splitlines()
            check(outl == ["HIT : the document carries static=True", "HIT : config_patch use_adx_gate=False", "HIT : the candidate's own 1 fields are in the config_patch", "HIT : cycles 2 static against 1 adaptive"] and seen_args == [("EURCAD", "2010-05-20", "2014-12-01", "f_9", "pool")], (outl, seen_args))
        finally:
            globals()["path_of"], globals()["candidates"], R2.hist_path = saved_j
    # the runner: the concurrency bound, the arguments of the memory rule, the default rule, the three-hour exit
    live_now, peak = [0], [0]

    class Alive:
        def __init__(self):
            self.n = 0
            live_now[0] += 1
            peak[0] = max(peak[0], live_now[0])

        def poll(self):
            self.n += 1
            if self.n >= 3:
                live_now[0] -= 1
                return 0
            return None
    saved_todo = globals()["todo"]
    try:
        globals()["todo"] = lambda syms, n, eras, loader=None, done=None: [("EURCAD", "early", "a"), ("EURCAD", "mid", "b"), ("USDJPY", "early", "c"), ("USDJPY", "mid", "d")]
        asked = []
        run_all(("EURCAD",), 4, ("early",), 2, log=lambda m: None, starter=lambda j: Alive(), poll=0.0, sleep=lambda s: None, avail=lambda: 10 ** 9, expected=lambda s, e: asked.append((s, e)) or 1.0)
        check(peak[0] == 2 and asked[0] == ("EURCAD", "early") and ("USDJPY", "mid") in asked, (peak, asked))                     # at most `workers` alive; the rule is asked with the next job's pair and era
        import t509_rank_transfer as T9
        saved_ep = T9.expected_peak_mb
        got = []
        T9.expected_peak_mb = lambda s, e: got.append((s, e)) or 1.0
        try:
            run_all(("EURCAD",), 4, ("early",), 4, log=lambda m: None, starter=lambda j: Alive(), poll=0.0, sleep=lambda s: None, avail=lambda: 10 ** 9)
        finally:
            T9.expected_peak_mb = saved_ep
        check(("EURCAD", "early") in got, "the pool runner's expected_peak_mb is the default")
        clock = [1000.0]
        saved_time = time.time
        time.time = lambda: clock[0]
        try:
            for step, want_sleeps in ((5400.0, 3), (7200.0, 2), (21600.0, 1)):
                clock[0] = 1000.0
                sl = []
                msgs2 = []
                rc5 = run_all(("EURCAD",), 4, ("early",), 2, log=msgs2.append, starter=lambda j: Alive(), poll=0.0, sleep=lambda s: (sl.append(s), clock.__setitem__(0, clock[0] + step)), avail=lambda: 0, expected=lambda s, e: 1.0)
                check(rc5 == 5 and len(sl) == want_sleeps and "no memory for a run for three hours, 4 left" in msgs2[-1], (step, rc5, len(sl), msgs2))
        finally:
            time.time = saved_time
    finally:
        globals()["todo"] = saved_todo
    av = child_argv("EURCAD", "mid", "f_00000002")
    check(av[:4] == [sys.executable, "-u", "-X", "utf8"] and os.path.basename(av[4]) == "t596_static_twin.py" and av[5:] == ["--one", "EURCAD", "mid", "f_00000002"], av)
    # the runner: two workers at most, a job starts only with memory, failures are counted, the order is kept
    import t509_rank_transfer as T
    started, polled = [], []

    class Proc:
        def __init__(self, rc):
            self.rc = rc

        def poll(self):
            polled.append(1)
            return self.rc

    saved_todo = globals()["todo"]
    try:
        globals()["todo"] = lambda syms, n, eras, loader=None, done=None: [("EURCAD", "early", "a"), ("EURCAD", "early", "b"), ("EURCAD", "mid", "c")]
        msgs = []
        rc = run_all(("EURCAD",), 3, ("early", "mid"), 2, log=msgs.append, starter=lambda j: started.append(j) or Proc(1 if j[2] == "b" else 0), poll=0.0, sleep=lambda s: None, avail=lambda: 10 ** 9, expected=lambda s, e: 1.0)
        check(rc == 3 and [j[2] for j in started] == ["a", "b", "c"] and any("exit 1" in m for m in msgs) and msgs[0] == "[T-596] 3 static runs to do" and msgs[-1] == "[T-596] done, failed 1", (rc, started, msgs))
        del started[:]
        rc0 = run_all(("EURCAD",), 3, ("early", "mid"), 1, log=lambda m: None, starter=lambda j: started.append(j) or Proc(0), poll=0.0, sleep=lambda s: None, avail=lambda: 10 ** 9, expected=lambda s, e: 1.0)
        check(rc0 == 0 and len(started) == 3, (rc0, started))
        sleeps = []
        start2 = []
        mem = iter([0, 0, 10 ** 9, 10 ** 9, 10 ** 9, 10 ** 9, 10 ** 9, 10 ** 9])
        run_all(("EURCAD",), 3, ("early", "mid"), 2, log=lambda m: None, starter=lambda j: start2.append(j) or Proc(0), poll=0.0, sleep=sleeps.append, avail=lambda: next(mem), expected=lambda s, e: 100.0)
        check(len(start2) == 3 and len(sleeps) >= 2, (start2, sleeps))                                  # no memory: the loop waits (sleeps) and starts later
        globals()["todo"] = lambda syms, n, eras, loader=None, done=None: []
        check(run_all(("EURCAD",), 3, ("early",), 2, log=lambda m: None) == 0, "nothing to do")
    finally:
        globals()["todo"] = saved_todo
    check(T.mem_ok(1.0, 10 ** 9) and not T.mem_ok(10 ** 9, 1.0), "the memory rule is the pool runner's")
    a = build_parser().parse_args(["--run", "EURCAD,USDJPY", "--n", "5"])
    check(a.run == "EURCAD,USDJPY" and a.n == 5 and a.workers == 2 and a.eras == "early,mid" and build_parser().parse_args([]).n == N, a)
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        check(main([]) == 0, "help")
    check("usage:" in buf.getvalue(), "help text")
    # the ceilp source (T-598): every candidate of the paired ceiling set runs (n is ignored), the twins first; the child carries the source
    cfake = {"GBPCHF": {"chosen": ["champion", "p15_aaaaaaaa", "p06_aaaaaaaa", "p08_aaaaaaaa", "noop"], "patch": {"p15_aaaaaaaa": {"x": 15}, "p06_aaaaaaaa": {"x": 6}, "p08_aaaaaaaa": {"x": 8}}}}
    saved_src = globals()["SOURCE"]
    try:
        import t509_rank_transfer as T9
        seen9, saved9 = [], T9.load_cands
        T9.load_cands = lambda s, source="pool": seen9.append((s, source)) or cfake["GBPCHF"]
        try:
            globals()["SOURCE"] = "fresh"
            candidates("GBPCHF", 3)
            check("ceilp" not in T9.SOURCES, "the fresh source installs nothing")
            globals()["SOURCE"] = "ceilp"
            candidates("GBPCHF", 3)
            check("ceilp" in T9.SOURCES, "the ceilp source is registered in the tournament (the mini-run of 16.10 died on 'unknown candidate source')")
        finally:
            T9.load_cands = saved9
        check(seen9 == [("GBPCHF", "fresh"), ("GBPCHF", "ceilp")], seen9)                                   # the default loader asks the tournament for the source set
        globals()["SOURCE"] = "ceilp"
        cn, cp = candidates("GBPCHF", 1, lambda s: cfake[s])
        check(cn == ["p15_aaaaaaaa", "p06_aaaaaaaa", "p08_aaaaaaaa"] and cp["p06_aaaaaaaa"] == {"x": 6}, (cn, cp))
        av2 = child_argv("GBPCHF", "early", "p06_aaaaaaaa")
        check(av2[5:] == ["--source", "ceilp", "--one", "GBPCHF", "early", "p06_aaaaaaaa"], av2)
        globals()["SOURCE"] = "fresh"
        check(candidates("GBPCHF", 1, lambda s: cfake[s])[0] == ["p15_aaaaaaaa"], "fresh keeps the first n")
        check(child_argv("GBPCHF", "early", "p06_aaaaaaaa")[5:] == ["--one", "GBPCHF", "early", "p06_aaaaaaaa"], "fresh: no --source in the child")
    finally:
        globals()["SOURCE"] = saved_src
    check(build_parser().parse_args([]).source == "fresh" and build_parser().parse_args(["--source", "ceilp"]).source == "ceilp", "the --source option")
    try:
        build_parser().parse_args(["--source", "pool"])
        check(False, "an unknown source is refused")
    except SystemExit:
        pass
    print("t596_static_twin self-test: OK")
    return 0


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    global SOURCE
    SOURCE = a.source
    if a.self_test:
        return self_test()
    eras = [e for e in a.eras.split(",") if e]
    if a.one:
        run_one(a.one[0].upper(), a.one[1], a.one[2])
        return 0
    if a.judge:
        import gzip
        import t485_reserve as R
        import t508_floor_levers as T8
        sym, era, nm = a.judge[0].upper(), a.judge[1], a.judge[2]
        d0, d1 = T8.COMMON_ERA[era]
        load = lambda path: json.load(gzip.open(path, "rt", encoding="utf-8"))                       # noqa: E731
        print(*(judge_mini(load(path_of(sym, era, nm)), load(R.hist_path(sym, d0, d1, arm=nm, sub="pool")), candidates(sym, 10 ** 6)[1][nm])), sep=chr(10))
        return 0
    if a.run:
        return run_all([s.upper() for s in a.run.split(",")], a.n, eras, a.workers)
    if a.status:
        status([s.upper() for s in a.status.split(",")], a.n, eras)
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
