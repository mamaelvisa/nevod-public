# -*- coding: utf-8 -*-
"""T-508: THE THREE EXTRA LEGS (AUDCAD, GBPNZD, EURUSD) FROM THE DOWNLOAD TO READY DATA - ONE UNATTENDED LOOP, RESUMABLE.

WHY. Operator 01.10: "скачай AUDCAD, GBPNZD и EURUSD" - the three best legs of OUR tape (yearly income/floor 1.89, 1.08, 1.00) that the long Dukascopy history had
not covered. The download (scripts/duka_anchors_supervisor.py) takes about a day; after it each leg needs its windows glued and signed (the feed asked about the
holes), its runs (the stretch before the hole, the post-hole era, the 2014-2022 era) and the clean-started common run of the mid era (scripts/t508_floor_levers.py
--common-runs). Doing that by hand at the pace of a download is a vigil; this loop does it, one heavy step at a time (the machine has 80 GB, a run peaks at
10-30 GB; the feed punishes more than a couple of streams), and says what it is waiting for.

WHAT IT DECIDES (the disk is the truth, nothing is remembered between passes):
    months of a leg missing        -> wait (the download is on)
    a merge window to glue / sign  -> glue and sign it (scripts/t485_anchor_pipeline.py steps), if the disk has the room
    a run whose tape is signed     -> run it
    the common mid run is missing  -> run it
    nothing left for every leg     -> exit 0 ("ДАННЫЕ ГОТОВЫ": the reports are the next command, printed)
A refused signing (a hole over 48 hours, the feed not answering) is a DECISION or a RETRY, not a loop: the step is retried after an hour, at most three times,
then the leg is named BLOCKED with the reason and the loop goes on with the other legs; the operator's rule (never allow_large, throw the hole out) stays with a human.

    python -X utf8 scripts/t508_extra_legs.py --status
    python -X utf8 scripts/detach_run.py --name T508_extra_legs -- python -u -X utf8 scripts/t508_extra_legs.py --run
    python -X utf8 scripts/t508_extra_legs.py --self-test
"""
# table:ok - an orchestrator, no run results
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

RETRY_AFTER_S = 3600.0              # a refused step is asked again after an hour: the feed answers differently at another hour
MAX_TRIES = 3                       # ... three times, then the leg is BLOCKED with the reason and a human looks


def leg_state(leg: str, steps: list, missing: dict, common_done: bool) -> dict:
    """What a leg still needs, from the pipeline plan `steps`, the missing months and the common-run flag: pure, no disk access.
    {missing: n months, glue_sign: [steps], runs: [steps] (the plan's run steps of the leg, runnable or not), common: bool (still to run)}."""
    mine = [st for st in steps if st.get("sym") == leg]
    return {"missing": len(missing.get(leg, [])), "glue_sign": [st for st in mine if st["do"] in ("glue", "sign")],
            "runs": [st for st in mine if st["do"] == "run"], "common": not common_done}


def next_action(legs: list, states: dict, runnable: dict, blocked: dict, now: float, disk_ok: bool) -> tuple:
    """(kind, leg, steps) of the ONE heavy step to do now, or ("done", None, []) / ("wait", None, []).
    Order per leg: sign what is unsigned (needs the months and the disk), run what is signed, then the common mid run. A step that was refused waits
    its hour (blocked[(leg, kind)] = (tries, until)); at MAX_TRIES it is not asked any more."""
    waiting = False
    for leg in legs:
        s = states[leg]
        if s["missing"]:
            waiting = True
            continue
        if s["glue_sign"]:
            tries, until = blocked.get((leg, "sign"), (0, 0.0))
            if tries >= MAX_TRIES:
                continue
            if tries and now < until:
                waiting = True
                continue
            if not disk_ok:
                waiting = True
                continue
            return "sign", leg, s["glue_sign"]
        todo = runnable.get(leg, [])
        if todo:
            tries, until = blocked.get((leg, "run"), (0, 0.0))
            if tries >= MAX_TRIES:
                continue
            if tries and now < until:
                waiting = True
                continue
            return "run", leg, todo
        if s["runs"]:                                    # runs left but none runnable: their tape is not signed (refused) - nothing to do for now
            continue
        if s["common"]:
            tries, until = blocked.get((leg, "common"), (0, 0.0))
            if tries >= MAX_TRIES:
                continue
            if tries and now < until:
                waiting = True
                continue
            return "common", leg, []
    return ("wait" if waiting else "done"), None, []


def blocked_legs(legs: list, states: dict, blocked: dict) -> list:
    """The legs that cannot finish without a human: a step out of tries, or runs left whose tape stays unsigned."""
    out = []
    for leg in legs:
        s = states[leg]
        if s["missing"]:
            continue
        stuck = [k for (lg, k), (tries, _u) in blocked.items() if lg == leg and tries >= MAX_TRIES]
        if stuck:
            out.append((leg, "шаг без попыток: %s" % ", ".join(sorted(stuck))))
        elif s["runs"] and not s["glue_sign"]:
            out.append((leg, "прогонов осталось %d, ленту под них подписать нечем" % len(s["runs"])))
    return out


def common_done(leg: str) -> bool:
    import t508_floor_levers as T
    return os.path.exists(os.path.join(T.HIST_DIR, "common", "%s_%s_%s.json.gz" % ((leg,) + T.COMMON_ERA["mid"])))


def pass_state(legs: list):
    """One look at the disk: the pipeline plan, the missing months, the runnable run steps per leg, and whether the disk has the room for a glue."""
    import duka_anchors_supervisor as D
    import t485_anchor_pipeline as P
    pl = P.plan()
    missing = D.missing_by_symbol(symbols=legs)
    run_ok = P.runnable_steps(pl["steps"])
    states = {leg: leg_state(leg, pl["steps"], missing, common_done(leg)) for leg in legs}
    runnable = {leg: [st for st in run_ok if st["sym"] == leg] for leg in legs}
    disk_ok = pl["free_gb"] - pl["need_gb"] >= P.SPARE_GB
    return pl, states, runnable, disk_ok


def do_action(kind: str, leg: str, steps: list, log) -> str:
    """Run the step; returns "" on success or the refusal text. The pipeline's execute() keeps going past a refused step and returns [(step, why)]."""
    import t485_anchor_pipeline as P
    if kind == "sign":                                  # light (the feed, a merge subprocess): in this process
        failed = P.execute(steps, log=log)
        return "; ".join("%s %s %s..%s: %s" % (st["do"], st["sym"], st.get("from", ""), st.get("to", ""), why[:160]) for st, why in failed)
    if kind == "run":                                   # an engine run peaks at 10-30 GB: one FRESH process per run, so the memory goes back to the machine
        errs = []
        for st in steps:
            with engine_slot(log):
                errs.append(sub([sys.executable, "-u", "-X", "utf8", os.path.join(ROOT, "scripts", "t485_reserve.py"), "--history-run", st["sym"], st["from"], st["to"]],
                                "прогон %s %s..%s" % (st["sym"], st["from"], st["to"]), log))
        return "; ".join(e for e in errs if e)
    if kind == "common":
        with engine_slot(log):
            e = sub([sys.executable, "-u", "-X", "utf8", os.path.join(ROOT, "scripts", "t508_floor_levers.py"), "--common-runs", "mid", "--symbols", leg],
                    "общий прогон mid %s" % leg, log)
        return e or ("" if common_done(leg) else "общий прогон mid не сохранён")
    raise ValueError(kind)


ENGINE_NEED_MB = 30000.0            # the biggest run seen peaked at 28.7 GB
ENGINE_RESERVE_MB = 8000.0


class engine_slot:
    """The machine has 80 GB and a run of ours peaks at up to 30 GB; the rank pre-check of T-509 (scripts/t509_rank_transfer.py) keeps two runs of its own alive. While this
    block waits for memory and while its engine runs it raises logs/t509/YIELD, and that launcher starts nothing new; the flag goes when the run is done."""

    def __init__(self, log, flag=None, need_mb=ENGINE_NEED_MB, reserve_mb=ENGINE_RESERVE_MB, poll=30.0, sleep=time.sleep, avail=None):
        self.log, self.need, self.reserve, self.poll, self.sleep, self.avail = log, need_mb, reserve_mb, poll, sleep, avail
        self.flag = flag or os.path.join(ROOT, "logs", "t509", "YIELD")

    def _touch(self):
        os.makedirs(os.path.dirname(self.flag), exist_ok=True)
        with open(self.flag, "w", encoding="utf-8") as f:
            f.write("t508_extra_legs %s" % time.strftime("%d.%m %H:%M"))

    def __enter__(self):
        import psutil
        asked = False
        while True:
            self._touch()                                                           # raised from the first look: the other launcher stops taking memory
            a = self.avail() if self.avail else psutil.virtual_memory().available / 2 ** 20
            if a >= self.need + self.reserve:
                break
            if not asked:
                self.log("[ноги] жду памяти под прогон: свободно %.0f МБ, нужно %.0f" % (a, self.need + self.reserve))
                asked = True
            self.sleep(self.poll)
        return self

    def __exit__(self, *exc):
        try:
            os.remove(self.flag)
        except OSError:
            pass


def sub(cmd: list, what: str, log, timeout_s: float = 6 * 3600.0) -> str:
    """One subprocess, its output into this loop's log; "" on return code 0, else the reason."""
    import subprocess
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return "%s: не закончен за %.0f ч" % (what, timeout_s / 3600.0)
    tail = (r.stdout or "").strip().splitlines()[-3:]
    for ln in tail:
        log("    | " + ln[:200])
    return "" if r.returncode == 0 else "%s: код %d, %s" % (what, r.returncode, " | ".join((r.stderr or "").strip().splitlines()[-2:])[:200])


def loop(legs: list, poll: float, max_hours: float, log=print, state_fn=pass_state, act=do_action, sleep=time.sleep, clock=time.time) -> int:
    blocked: dict = {}
    t_end = clock() + max_hours * 3600.0
    last_wait = None
    while True:
        pl, states, runnable, disk_ok = state_fn(legs)
        kind, leg, steps = next_action(legs, states, runnable, blocked, clock(), disk_ok)
        if kind == "done":
            bl = blocked_legs(legs, states, blocked)
            if bl:
                log("[ноги] ГОТОВО НЕ ВСЁ: %s" % "; ".join("%s (%s)" % x for x in bl))
                return 3
            log("[ноги] ДАННЫЕ ГОТОВЫ: %s. Дальше: scripts/t508_floor_levers.py --all (или по отчёту отдельными процессами)" % ", ".join(legs))
            return 0
        if kind == "wait":
            why = "; ".join("%s: не хватает %d мес." % (lg, states[lg]["missing"]) for lg in legs if states[lg]["missing"]) or "повтор шага через час"
            if not disk_ok and any(states[lg]["glue_sign"] for lg in legs if not states[lg]["missing"]):
                why += "; МЕСТА НЕТ под склейку (нужна команда оператора scripts/duka_cache_prune.py --apply)"
            if why != last_wait:
                log("[ноги] жду: %s" % why)
                last_wait = why
            if clock() > t_end:
                log("[ноги] время вышло (%.0f ч): %s" % (max_hours, why))
                return 4
            sleep(poll)
            continue
        log("[ноги] %s %s: %d шаг(ов)" % (kind, leg, len(steps)))
        try:
            err = act(kind, leg, steps, log)
        except SystemExit as e:
            err = str(e)
        if err:
            tries = blocked.get((leg, kind), (0, 0.0))[0] + 1
            blocked[(leg, kind)] = (tries, clock() + RETRY_AFTER_S)
            log("[ноги] %s %s ОТКАЗ (попытка %d из %d): %s" % (kind, leg, tries, MAX_TRIES, err[:300]))
        else:
            blocked.pop((leg, kind), None)
        last_wait = None
        if clock() > t_end:
            log("[ноги] время вышло (%.0f ч)" % max_hours)
            return 4


def self_test() -> int:
    legs = ["AAA", "BBB"]
    sign = [{"do": "glue", "sym": "AAA", "from": "2010-05-01", "to": "2015-03-01"}, {"do": "sign", "sym": "AAA", "from": "2010-05-01", "to": "2015-03-01"}]
    run = {"do": "run", "sym": "AAA", "from": "2010-05-20", "to": "2015-02-01"}
    # months missing: wait; the other leg complete: done
    st = {"AAA": leg_state("AAA", sign + [run], {"AAA": [(2008, 1)]}, False), "BBB": leg_state("BBB", [], {}, True)}
    assert st["AAA"]["missing"] == 1 and len(st["AAA"]["glue_sign"]) == 2 and len(st["AAA"]["runs"]) == 1 and st["AAA"]["common"] and not st["BBB"]["common"]
    assert next_action(legs, st, {}, {}, 0.0, True)[0] == "wait"
    # months there: sign first (disk permitting), then run, then the common run, then done
    st["AAA"]["missing"] = 0
    assert next_action(legs, st, {}, {}, 0.0, True)[:2] == ("sign", "AAA")
    assert next_action(legs, st, {}, {}, 0.0, False)[0] == "wait"                       # no room: wait for the operator's prune
    st["AAA"]["glue_sign"] = []
    assert next_action(legs, st, {"AAA": [run]}, {}, 0.0, True)[:2] == ("run", "AAA")
    assert next_action(legs, st, {}, {}, 0.0, True)[0] == "done", "runs left whose tape is not signed are not a reason to loop"
    assert blocked_legs(legs, st, {}) == [("AAA", "прогонов осталось 1, ленту под них подписать нечем")], "...but the loop must not call that READY"
    st["AAA"]["runs"] = []
    assert next_action(legs, st, {}, {}, 0.0, True)[:2] == ("common", "AAA")
    st["AAA"]["common"] = False
    assert next_action(legs, st, {}, {}, 0.0, True)[0] == "done"
    # a refused step waits its hour, three refusals end it
    st["AAA"]["glue_sign"] = sign
    assert next_action(legs, st, {}, {("AAA", "sign"): (1, 100.0)}, 50.0, True)[0] == "wait"
    assert next_action(legs, st, {}, {("AAA", "sign"): (1, 100.0)}, 150.0, True)[:2] == ("sign", "AAA")
    assert next_action(legs, st, {}, {("AAA", "sign"): (MAX_TRIES, 0.0)}, 999.0, True)[0] == "done"
    assert blocked_legs(legs, st, {("AAA", "sign"): (MAX_TRIES, 0.0)}) == [("AAA", "шаг без попыток: sign")]
    # the loop end to end on fakes: sign fails once, then succeeds; the run follows; then the common run; then exit 0
    clk = [0.0]
    book = {"signed": False, "ran": False, "common": False, "tries": 0}
    logs = []

    def fake_state(_legs):
        s_ = {"AAA": {"missing": 0, "glue_sign": [] if book["signed"] else sign, "runs": [] if book["ran"] else [run], "common": not book["common"]}}
        runnable = {"AAA": [run] if (book["signed"] and not book["ran"]) else []}
        return None, s_, runnable, True

    def fake_act(kind, leg, steps, log):
        if kind == "sign":
            book["tries"] += 1
            if book["tries"] == 1:
                return "feed refused 3 hours"
            book["signed"] = True
        elif kind == "run":
            book["ran"] = True
        else:
            book["common"] = True
        return ""
    rc = loop(["AAA"], poll=10.0, max_hours=100.0, log=logs.append, state_fn=fake_state, act=fake_act, sleep=lambda x: clk.__setitem__(0, clk[0] + x), clock=lambda: clk[0])
    assert rc == 0 and book == {"signed": True, "ran": True, "common": True, "tries": 2}, (rc, book, logs)
    assert any("ОТКАЗ (попытка 1 из 3)" in x for x in logs) and any("ДАННЫЕ ГОТОВЫ" in x for x in logs), logs
    assert clk[0] >= RETRY_AFTER_S, clk[0]                                               # the refused step waited its hour
    # a leg that never signs is named, not looped on
    clk[0] = 0.0
    logs.clear()

    def fake_state2(_legs):
        return None, {"AAA": {"missing": 0, "glue_sign": sign, "runs": [run], "common": True}}, {"AAA": []}, True
    rc2 = loop(["AAA"], poll=10.0, max_hours=1000.0, log=logs.append, state_fn=fake_state2, act=lambda *a: "hole of 72 hours", sleep=lambda x: clk.__setitem__(0, clk[0] + x),
               clock=lambda: clk[0])
    assert rc2 == 3 and any("ГОТОВО НЕ ВСЁ" in x and "AAA" in x for x in logs), (rc2, logs)
    # the engine slot: raises the flag at once, waits for memory (it came back after two polls here), and removes the flag on exit
    import tempfile
    flag = os.path.join(tempfile.mkdtemp(prefix="slot_"), "YIELD")
    seen, avail = [], iter([1000.0, 1000.0, 90000.0])
    waited = []
    with engine_slot(lambda m: None, flag=flag, need_mb=30000.0, reserve_mb=8000.0, sleep=lambda x: waited.append(x), avail=lambda: next(avail)):
        seen.append(os.path.exists(flag))
    assert seen == [True] and not os.path.exists(flag) and len(waited) == 2, (seen, waited)
    print("t508_extra_legs self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--legs", default="AUDCAD,GBPNZD,EURUSD")
    ap.add_argument("--poll", type=float, default=300.0, help="seconds between looks at the disk while waiting")
    ap.add_argument("--max-hours", type=float, default=72.0)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    legs = [x.strip().upper() for x in a.legs.split(",") if x.strip()]
    if a.status:
        pl, states, runnable, disk_ok = pass_state(legs)
        for leg in legs:
            s = states[leg]
            print("  %-7s не хватает %3d мес.; склеить/подписать шагов %d; прогонов осталось %d (готовых к запуску %d); общий mid %s" % (
                leg, s["missing"], len(s["glue_sign"]), len(s["runs"]), len(runnable[leg]), "ещё нет" if s["common"] else "есть"))
        print("  диск: свободно %.1f ГБ, склейкам нужно %.1f, запас %.0f -> %s" % (pl["free_gb"], pl["need_gb"], 5.0, "хватает" if disk_ok else "НЕ ХВАТАЕТ"))
        return 0
    if not a.run:
        ap.print_help()
        return 0
    stamp = lambda m: print("%s %s" % (dt.datetime.now().strftime("%d.%m %H:%M"), m), flush=True)       # noqa: E731
    return loop(legs, a.poll, a.max_hours, log=stamp)


if __name__ == "__main__":
    sys.exit(main())
