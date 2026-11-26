#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-198: K judgments at once, never two of the same symbol.

WHY THIS EXISTS. The judge (scripts/t159_v2_judge.py) keeps a per-symbol
working dir `scratch/t159_<SYMBOL>`, so two judgments of the SAME symbol
share it - a ready race, and the scheduler must exclude it rather than
hope. The runners (t187_run_judgments, t194_rank_judgments) used to call
`subprocess.run` in a plain loop; that sequence is a leftover of the
local-disk era, when two workers were this machine's measured ceiling
(FINDINGS: "of 6 workers one counted, five waited for parquet"). Since
02.09 the judge computes its legs on the farm (`--remote`), the local disk
is no longer the wall, and the fleet sat at 9-14 workers of 120 cores.

WHAT THIS GUARANTEES.
  * at most `parallel` judgments run at once;
  * never two judgments of one symbol - the later one WAITS for the
    symbol's slot; it is not dropped and never overtakes its own peers;
  * `parallel <= 1` is the OLD behaviour: one judgment at a time, in the
    given order, argv untouched (no --local-workers clamp) - so K=1 issues
    exactly the same sequence of subprocess calls as the loop it replaced;
  * with K > 1 every judge is capped at `--local-workers 1` (operator rule
    02.09: this machine is not to be loaded in a column, the count belongs
    to the farm);
  * each judgment's output goes to its OWN log file, because K interleaved
    stdout streams are unreadable; the console gets one Russian line per
    start and per finish, with elapsed seconds and the exit code;
  * a failed judgment does not stop its peers - it is named in the tally,
    and `summary()` returns a non-zero exit code.

The subprocess launcher is INJECTABLE (`launcher=`) so the scheduler can
be tested without a judge: tests/test_judge_pool.py drives it with fakes
that sleep and record their own start/finish timestamps.
"""
import io
import os
import re
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_ROOT = os.path.join(ROOT, "logs", "judgments")

_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]+")


class Job(object):
    """One judgment.

    symbol - the key that owns `scratch/t159_<SYMBOL>`; two jobs with the
             same symbol are never run at the same time.
    name   - the log-file suffix (a rank like "r2", or the catalog name).
    cmd    - full argv of the judge subprocess.
    title  - what the operator sees on the progress lines.
    """

    def __init__(self, symbol, name, cmd, title=""):
        self.symbol = str(symbol)
        self.name = str(name)
        self.cmd = list(cmd)
        self.title = title or ("%s %s" % (self.symbol, self.name))


def clamp_local_workers(cmd, parallel):
    """Cap `--local-workers` at 1 when several judges run at once.

    `parallel <= 1` returns the argv UNCHANGED - that is the whole promise
    of K=1. Both spellings are handled (`--local-workers N` and
    `--local-workers=N`); a command that never named the flag gets it
    appended, because the judge's own default is 2.
    """
    out = list(cmd)
    if int(parallel) <= 1:
        return out
    for i, a in enumerate(out):
        if a == "--local-workers" and i + 1 < len(out):
            try:
                v = int(out[i + 1])
            except ValueError:
                return out
            out[i + 1] = str(min(v, 1))
            return out
        if a.startswith("--local-workers="):
            try:
                v = int(a.split("=", 1)[1])
            except ValueError:
                return out
            out[i] = "--local-workers=%d" % min(v, 1)
            return out
    return out + ["--local-workers", "1"]


def symbol_of_catalog(catalog, fallback=""):
    """Symbol of a run catalog - ASKED OF THE CARD, not guessed from the name.

    The scratch dir the scheduler guards is keyed by the symbol the JUDGE
    computes (t159_v2_judge.catalog_symbol reads the card's own `symbol`
    field), so this resolution must agree with it or the mutual exclusion
    guards the wrong key. The name split is only a fallback for when the
    catalog is not on this disk - it is a convention, not the value the
    campaign wrote.
    """
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import t159_v2_judge as jmod
        return jmod.catalog_symbol(os.path.join(ROOT, "run_catalog", catalog))
    except (SystemExit, OSError, ValueError, ImportError, KeyError):
        return fallback


def log_path(runner, job, log_dir=None):
    """logs/judgments/<runner>_<symbol>_<name>.log"""
    d = log_dir or LOG_ROOT
    name = "%s_%s_%s.log" % (_UNSAFE.sub("-", str(runner)),
                             _UNSAFE.sub("-", job.symbol),
                             _UNSAFE.sub("-", job.name))
    return os.path.join(d, name)


def _spawn(cmd, cwd, log_fh):
    """Real launcher: the child writes straight into the open log file."""
    p = subprocess.run(cmd, cwd=cwd, stdout=log_fh, stderr=subprocess.STDOUT)
    return p.returncode


def _read_log(path):
    try:
        with io.open(path, encoding="utf-8", errors="replace") as fh:
            return [ln.rstrip("\r\n") for ln in fh]
    except OSError:
        return []


def _echo(line):
    print(line, flush=True)


def run_pool(jobs, parallel=1, runner="judge", cwd=None, log_dir=None,
             launcher=None, tail_match=(), tail_limit=3, fail_tail=3,
             echo=None):
    """Run `jobs`, at most `parallel` at once, never two of one symbol.

    Returns the result dicts in the ORIGINAL order of `jobs`; each carries
    rc, log path, elapsed seconds, start/finish stamps and the matched tail
    lines. Nothing is raised for a failed judgment - see `summary()`.
    """
    echo = echo or _echo
    launcher = launcher or _spawn
    cwd = cwd or ROOT
    parallel = max(1, int(parallel))
    d = log_dir or LOG_ROOT
    os.makedirs(d, exist_ok=True)
    total = len(jobs)
    results = [None] * total
    cv = threading.Condition()
    pending = list(range(total))
    busy = set()
    running = [0]

    def one(i):
        job = jobs[i]
        cmd = clamp_local_workers(job.cmd, parallel)
        path = log_path(runner, job, d)
        with cv:
            echo("[%d/%d] СТАРТ %s (символ %s), параллель %d"
                 % (i + 1, total, job.title, job.symbol, parallel))
        rc, t0 = 1, time.time()
        try:
            with io.open(path, "wb") as fh:
                fh.write(("# %s\n# %s\n"
                          % (job.title, " ".join(cmd))).encode("utf-8"))
                fh.flush()
                rc = launcher(cmd, cwd, fh)
        except Exception as e:            # noqa: BLE001
            # A worker thread that dies silently LOSES the judgment: the
            # tally would count it as done and nobody would look at the log.
            # Any spawn failure becomes a named failed job instead.
            rc = -1
            with io.open(path, "a", encoding="utf-8") as fh:
                fh.write("ОТКАЗ запуска: %s\n" % (e,))
        t1 = time.time()
        lines = _read_log(path)
        tail = [ln for ln in lines
                if any(m in ln for m in tail_match)][:tail_limit]
        last = [ln for ln in lines if ln.strip()][-fail_tail:] if rc else []
        rec = {"i": i, "symbol": job.symbol, "name": job.name,
               "title": job.title, "cmd": cmd, "log": path, "rc": rc,
               "started": t0, "finished": t1, "sec": t1 - t0,
               "tail": tail, "fail_tail": last}
        with cv:
            results[i] = rec
            busy.discard(job.symbol)
            running[0] -= 1
            for ln in tail:
                echo("   " + ln[:120])
            for ln in last:
                echo("   ! " + ln[:160])
            echo("[%d/%d] ГОТОВО %s: rc=%d за %.1f с, лог %s"
                 % (i + 1, total, job.title, rc, t1 - t0,
                    os.path.basename(path)))
            cv.notify_all()

    def ready():
        for i in pending:
            if jobs[i].symbol not in busy:
                return i
        return None

    threads = []
    with cv:
        while pending or running[0]:
            i = ready() if running[0] < parallel else None
            if i is None:
                # Either the pool is full, or every pending job's symbol is
                # occupied. Both are resolved by somebody finishing.
                cv.wait()
                continue
            pending.remove(i)
            busy.add(jobs[i].symbol)
            running[0] += 1
            t = threading.Thread(target=one, args=(i,), daemon=True)
            threads.append(t)
            t.start()
    for t in threads:
        t.join()
    return results


def summary(results, echo=None):
    """Print the Russian tally, name the failures, return the exit code."""
    echo = echo or _echo
    bad = [r for r in results if r is None or r.get("rc")]
    echo("")
    echo("ОТСУЖЕНО: %d, с ошибкой %d" % (len(results) - len(bad), len(bad)))
    for r in bad:
        if r is None:
            echo("  ОТКАЗ: суд не вернул записи (планировщик потерял job)")
            continue
        echo("  ОТКАЗ %s (символ %s): rc=%d, лог %s"
             % (r["title"], r["symbol"], r["rc"], r["log"]))
    return 1 if bad else 0


def add_parallel_flag(ap, default=1):
    """The same three flags, worded once, on every judgment runner.

    --only and --dry-run are not decoration: without them the smallest
    slice a runner can execute is "everything still pending", and the
    mandatory mini-run (CLAUDE.md) has nothing to run.
    """
    ap.add_argument("--parallel", type=int, default=default, metavar="K",
                    help="сколько судов гнать разом (T-198); суды ОДНОГО "
                         "символа никогда не идут парой - каталог "
                         "scratch/t159_<SYMBOL> у них общий. При K > 1 "
                         "--local-workers у каждого суда режется до 1: "
                         "счёт уходит на ферму, машина не грузится")
    ap.add_argument("--only", nargs="+", default=(), metavar="ИМЯ",
                    help="взять только эти суды: имя задания, семья или "
                         "символ (для мини-прогона на 2-3 судах)")
    ap.add_argument("--dry-run", action="store_true",
                    help="показать план судов и выйти, ничего не запуская")
    return ap


def select_jobs(jobs, only):
    """Keep the jobs named by `only` (job name, family prefix or symbol)."""
    want = {str(s).strip() for s in (only or ()) if str(s).strip()}
    if not want:
        return list(jobs)
    return [j for j in jobs
            if j.name in want or j.symbol in want
            or j.name.rsplit("_", 1)[0] in want]


def print_plan(jobs, echo=None):
    """Print the plan and return an exit code; an EMPTY plan is a refusal.

    A selection that matched nothing must not read as "done, nothing to do"
    - that is the silence of the instrument, not a verdict.
    """
    echo = echo or _echo
    for i, j in enumerate(jobs):
        echo("%2d. %-28s символ %-8s %s"
             % (i + 1, j.name, j.symbol, " ".join(j.cmd[3:])))
    if not jobs:
        echo("ОТКАЗ: план пуст - отбор (--only) не совпал ни с одним судом")
        return 2
    echo("всего судов %d, символов %d" % (len(jobs),
                                          len({j.symbol for j in jobs})))
    return 0


def self_test() -> int:
    import shutil
    import tempfile

    # 1. clamp: untouched at K=1, capped at K>1, both spellings, appended
    base = ["py", "judge.py", "--local-workers", "2", "--remote"]
    assert clamp_local_workers(base, 1) == base
    assert clamp_local_workers(base, 3)[2:4] == ["--local-workers", "1"]
    assert clamp_local_workers(["a", "--local-workers=4"], 2) == \
        ["a", "--local-workers=1"]
    assert clamp_local_workers(["a", "--local-workers", "0"], 2) == \
        ["a", "--local-workers", "0"]
    assert clamp_local_workers(["a"], 2) == ["a", "--local-workers", "1"]

    # 2. scheduler: order at K=1, no two of one symbol at K=3, failures
    tmp = tempfile.mkdtemp(prefix="judge_pool_")
    try:
        seen = []
        marks = []
        lock = threading.Lock()

        def fake(cmd, cwd, fh):
            # cmd[1] is the tag; the tail of the argv moves under the clamp
            with lock:
                seen.append(cmd[1])
                marks.append([cmd[1], time.time(), None])
                mine = marks[-1]
            fh.write(b"okay\n")
            time.sleep(0.03)
            with lock:
                mine[2] = time.time()
            return 1 if cmd[1].endswith("bad") else 0

        lw = ["--local-workers", "2"]
        jobs = [Job("EURUSD", "r2", ["j", "EURUSD-r2"] + lw),
                Job("EURUSD", "r3", ["j", "EURUSD-r3"] + lw),
                Job("GBPJPY", "r2", ["j", "GBPJPY-r2"] + lw),
                Job("NZDCAD", "r2", ["j", "NZDCAD-bad"] + lw)]
        res = run_pool(jobs, parallel=1, runner="st", log_dir=tmp,
                       launcher=fake, echo=lambda _s: None)
        assert seen == ["EURUSD-r2", "EURUSD-r3", "GBPJPY-r2", "NZDCAD-bad"], \
            seen
        assert [r["rc"] for r in res] == [0, 0, 0, 1]
        assert all(os.path.exists(r["log"]) for r in res)
        assert res[0]["cmd"] == jobs[0].cmd          # argv untouched at K=1

        del marks[:]
        del seen[:]
        res3 = run_pool(jobs, parallel=3, runner="st", log_dir=tmp,
                        launcher=fake, echo=lambda _s: None)
        assert res3[0]["cmd"][-2:] == ["--local-workers", "1"]
        by_sym = {}
        for name, a, b in marks:
            by_sym.setdefault(name.split("-")[0], []).append((a, b))
        for sym, spans in by_sym.items():
            spans.sort()
            for (a0, b0), (a1, _b1) in zip(spans, spans[1:]):
                assert b0 is not None and b0 <= a1, (sym, spans)
        assert summary(res, echo=lambda _s: None) == 1
        ok = [r for r in res if not r["rc"]]
        assert summary(ok, echo=lambda _s: None) == 0

        # 3. отбор мини-прогона: имя, семья, символ; пустой отбор - ОТКАЗ
        sel = [Job("EURUSD", "V9_EURUSD_CONS_r2", ["j"]),
               Job("GBPJPY", "V9_GBPJPY_CONS_r3", ["j"])]
        assert len(select_jobs(sel, ())) == 2
        assert [j.symbol for j in select_jobs(sel, ["GBPJPY"])] == ["GBPJPY"]
        assert [j.name for j in select_jobs(sel, ["V9_EURUSD_CONS"])] == \
            ["V9_EURUSD_CONS_r2"]
        assert print_plan(select_jobs(sel, ["НЕТ_ТАКОЙ"]),
                          echo=lambda _s: None) == 2
        assert print_plan(sel, echo=lambda _s: None) == 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("самопроверка judge_pool: OK (K=1 не трогает argv и порядок, "
          "K>1 режет --local-workers, два суда одного символа не "
          "пересекаются, упавший назван и код возврата не ноль, пустой "
          "отбор - отказ)")
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(self_test())
    print(__doc__)
    raise SystemExit(0)
