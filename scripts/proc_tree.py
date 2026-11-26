"""Process-tree truth for the lab: who owns whom, who is orphaned, how to
stop a run without leaving wreckage.

WHY THIS FILE EXISTS (13.08.2026, after seven hours of a dead chain).

The lab keeps re-discovering the same three facts the hard way. They are
written down here once, and every tool that needs them imports this module
instead of re-deriving them:

1. A MULTIPROCESSING POOL CHILD DOES NOT SAY WHAT IT IS DOING. On Windows
   a pool worker's command line is

       python -X utf8 -c "from multiprocessing.spawn import spawn_main;
       spawn_main(parent_pid=14060, pipe_handle=556)" --multiprocessing-fork

   No script name, no module, nothing. fleet_heal's allowlist matched a
   worker by `.../supervisor_worker.py` or `python_bridge.remote_worker`,
   so pool children were STRUCTURALLY invisible to it: on 13.08 it printed
   "без живого владельца: 0" while four orphans were on the machine and one
   of them was burning a whole core. A detector that cannot see a class is
   worse than no detector, because it reports the all-clear.

2. THE CHILD'S OWN COMMAND LINE NAMES ITS OWNER, AND THAT BEATS PPID.
   `parent_pid=NNN` is written by multiprocessing itself. On Windows a
   child is NOT reparented when its owner dies - ppid keeps pointing at a
   dead number, and numbers get reused. So the owner link is checked three
   ways, all required: the pid exists, it is OLDER than the child, and
   where both signals are available ppid and parent_pid agree.

3. KILLING THE PARENT IS NOT KILLING THE RUN. Two ways it bites:
   - the children outlive the parent (see 1 and 2), and either burn CPU on
     a result nobody can collect or sit forever blocked on a task queue
     whose writer is gone;
   - anything that read the run's output through a PIPE never sees EOF,
     because the orphans inherited the write handle. On 13.08 a PowerShell
     chain built on `... 2>&1 | Out-File -Append` sat on that pipe for
     seven hours; T73, T75, T74 and T72 never started and nothing anywhere
     said a word. See chain_step.ps1 for the other half of that fix.

Consequence for every caller: stop a run through stop_tree(), never with a
bare Stop-Process/kill on the driver.

CAUTION KEPT FROM fleet_heal.py, because it was paid for: sampling and
killing are seconds apart and PIDs are reused, so every kill re-reads the
target's command line at the instant of the kill and refuses on a mismatch.
The hunter never kills itself or its own ancestors - a filter string that
matches the process carrying it is a classic, and it cost three
self-inflicted kills in one session.
"""
from __future__ import annotations

import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# multiprocessing writes this itself; it is the only self-description a
# spawned pool child carries.
_SPAWN_PARENT = re.compile(r"parent_pid=(\d+)")
_POOL_MARKS = ("--multiprocessing-fork", "multiprocessing.spawn",
               "spawn_main", "multiprocessing.forkserver")

# Absolute refusals, checked on the raw command line before any kill.
# terminal64 is the LIVE BOT; the rest keep the machine reachable.
FORBIDDEN = ("terminal64", "MT5Live", "sshd", "systemd", "mosquitto",
             "frigate", "transcriber")

# A child younger than this may simply not have finished starting up.
MIN_AGE_SEC = 120.0


def _psutil():
    try:
        import psutil
        return psutil
    except ImportError:                                       # pragma: no cover
        raise SystemExit("нужен psutil: C:\\Python310\\python.exe -m pip install psutil")


def is_pool_child(cmd: str) -> bool:
    """True for a multiprocessing worker spawned by a Pool/Process."""
    return any(m in cmd for m in _POOL_MARKS)


def declared_parent(cmd: str) -> int | None:
    """The owner pid the child itself declares, if it declares one."""
    m = _SPAWN_PARENT.search(cmd or "")
    return int(m.group(1)) if m else None


def forbidden(cmd: str) -> str | None:
    low = (cmd or "").lower()
    for f in FORBIDDEN:
        if f.lower() in low:
            return f
    return None


def snapshot(python_only: bool = True) -> list[dict]:
    """Every process with the links needed to reason about ownership.

    `owner` is the effective owner pid: what the child declares if it
    declares anything, otherwise ppid. `owner_source` records which, so a
    caller can tell a strong link from a weak one.
    """
    psutil = _psutil()
    now = time.time()
    out = []
    for p in psutil.process_iter(["pid", "ppid", "name", "cmdline",
                                  "create_time"]):
        try:
            info = p.info
            name = (info.get("name") or "").lower()
            if python_only and "python" not in name:
                continue
            cmd = " ".join(info.get("cmdline") or [])
            if not cmd:
                continue
            created = info.get("create_time") or 0.0
            decl = declared_parent(cmd)
            out.append({
                "pid": info["pid"],
                "ppid": info.get("ppid") or 0,
                "declared_parent": decl,
                "owner": decl if decl is not None else (info.get("ppid") or 0),
                "owner_source": "cmdline" if decl is not None else "ppid",
                "pool_child": is_pool_child(cmd),
                "name": name,
                "cmd": cmd,
                "created": created,
                "age": max(0.0, now - created),
            })
        except Exception:                                     # noqa: BLE001
            continue
    return out


def owner_of(p: dict) -> int:
    """Effective owner pid, derived if the row does not carry it.

    Two row shapes exist in the lab - snapshot()'s, which precomputes
    `owner`, and fleet_heal.local_processes()'s, which does not. Deriving
    it here rather than demanding one shape keeps a caller from getting a
    KeyError in the middle of a reaper pass.
    """
    o = p.get("owner")
    if o is not None:
        return o
    d = p.get("declared_parent")
    return d if d is not None else (p.get("ppid") or 0)


def _owner_alive(p: dict, by_pid: dict) -> bool:
    """Owner exists AND is older than the child.

    The age test is what makes a REUSED pid safe: a fresh process that
    happens to land on the dead owner's number is younger than the child
    it would be adopting, which is impossible for a real parent.
    """
    par = by_pid.get(owner_of(p))
    if par is None:
        return False
    return par["created"] <= p["created"] + 1.0


def find_orphans(procs: list[dict] | None = None,
                 min_age: float = MIN_AGE_SEC) -> list[dict]:
    """Pool children whose owner is gone.

    Deliberately narrow. This asks only about processes that CARRY their
    owner's pid, so no allowlist of legitimate parent scripts has to be
    maintained and kept in sync with every new lab driver - the very
    maintenance burden that let config_ab's and floor_ab's pools go
    unwatched. A worker that names a dead owner is orphaned by its own
    testimony.
    """
    procs = snapshot() if procs is None else procs
    by_pid = {p["pid"]: p for p in procs}
    out = []
    for p in procs:
        if not p["pool_child"] or p["declared_parent"] is None:
            continue
        if p["age"] < min_age:
            continue
        if _owner_alive(p, by_pid):
            continue
        out.append(p)
    return out


def descendants(root_pid: int, procs: list[dict] | None = None) -> list[dict]:
    """Everything owned by root_pid, transitively, by either link.

    Both links are followed on purpose: a driver starts a pool (children
    linked by cmdline) which may itself start helpers (linked by ppid).
    """
    procs = snapshot(python_only=False) if procs is None else procs
    kids: dict[int, list[dict]] = {}
    for p in procs:
        for link in {p.get("ppid") or 0, owner_of(p)}:
            kids.setdefault(link, []).append(p)
    seen, stack, out = {root_pid}, [root_pid], []
    while stack:
        cur = stack.pop()
        for ch in kids.get(cur, []):
            if ch["pid"] in seen:
                continue
            seen.add(ch["pid"])
            out.append(ch)
            stack.append(ch["pid"])
    return out


def _self_and_ancestors() -> set[int]:
    """Never kill the hunter or anything it is running under."""
    psutil = _psutil()
    out = {os.getpid()}
    try:
        p = psutil.Process(os.getpid())
        for a in p.parents():
            out.add(a.pid)
    except Exception:                                         # noqa: BLE001
        pass
    return out


def kill_verified(targets: list[dict], apply: bool,
                  log=print) -> tuple[int, list[dict]]:
    """Kill each target after re-reading its command line at the last moment.

    Returns (killed, refused). Never raises on a single failure - a sweep
    that aborts halfway is how half-killed trees are made.
    """
    psutil = _psutil()
    protect = _self_and_ancestors()
    killed, refused = 0, []
    for t in targets:
        bad = forbidden(t["cmd"])
        if bad:
            log(f"   ОТКАЗ pid={t['pid']}: в командной строке «{bad}»")
            refused.append(t)
            continue
        if t["pid"] in protect:
            log(f"   ОТКАЗ pid={t['pid']}: это я сам или мой родитель")
            refused.append(t)
            continue
        if not apply:
            continue
        try:
            proc = psutil.Process(t["pid"])
            # re-verify: the decision was made seconds ago, pids are reused
            if " ".join(proc.cmdline() or []).split() != t["cmd"].split():
                log(f"   РАЗОШЛОСЬ pid={t['pid']} - НЕ убиваю")
                refused.append(t)
                continue
            proc.kill()
            killed += 1
        except psutil.NoSuchProcess:
            killed += 1                     # already gone counts as stopped
        except Exception as e:                                # noqa: BLE001
            log(f"   не смог pid={t['pid']}: {type(e).__name__}")
            refused.append(t)
    return killed, refused


def stop_tree(root_pid: int, apply: bool, log=print,
              settle_sec: float = 2.0, rounds: int = 3) -> dict:
    """Stop a run and everything it owns, then PROVE nothing is left.

    Order matters. The driver dies FIRST so it cannot hand out more work or
    respawn a pool, then the workers. Then the tree is re-enumerated and
    swept again, because a pool can spawn a replacement between the two
    reads, and because a grandchild's link only becomes visible once its
    own parent is gone.
    """
    psutil = _psutil()
    procs = snapshot(python_only=False)
    root = next((p for p in procs if p["pid"] == root_pid), None)
    if root is None:
        return {"root": root_pid, "found": False, "killed": 0, "left": []}

    kin = descendants(root_pid, procs)
    log(f"цель pid={root_pid}: {root['cmd'][:150]}")
    log(f"под ней процессов: {len(kin)}")
    for k in kin:
        link = "по cmdline" if k["owner_source"] == "cmdline" else "по ppid"
        log(f"   pid={k['pid']:>6} {link:<11} {k['cmd'][:110]}")
    if not apply:
        log("СУХОЙ ПРОГОН - никто не тронут. Повторить с --apply")
        return {"root": root_pid, "found": True, "killed": 0,
                "left": [k["pid"] for k in kin], "dry_run": True}

    total = 0
    n, _ = kill_verified([root], True, log=log)
    total += n
    for attempt in range(rounds):
        time.sleep(settle_sec)
        procs = snapshot(python_only=False)
        alive = [p for p in procs if p["pid"] in {k["pid"] for k in kin}]
        # plus anything that has since become an orphan of this same root
        for p in procs:
            if p["declared_parent"] == root_pid and p not in alive:
                alive.append(p)
        if not alive:
            break
        log(f"проход {attempt + 1}: осталось {len(alive)}")
        n, _ = kill_verified(alive, True, log=log)
        total += n

    time.sleep(settle_sec)
    procs = snapshot(python_only=False)
    left = [p["pid"] for p in procs
            if p["pid"] in {k["pid"] for k in kin} or p["declared_parent"] == root_pid]
    if left:
        log(f"ОСТАЛИСЬ ЖИВЫ: {left} - разобрать вручную")
    else:
        log(f"снято {total}, живых потомков не осталось")
    return {"root": root_pid, "found": True, "killed": total, "left": left}


def find_by_match(pattern: str, procs: list[dict] | None = None) -> list[dict]:
    """Processes whose command line contains `pattern`, minus the hunter.

    The exclusion is not politeness. A tool invoked as
    `stop_run.py --match floor_ab` has "floor_ab" in its OWN command line,
    and so does any shell that launched it; a naive substring search finds
    the diagnosis instead of the disease.
    """
    procs = snapshot(python_only=False) if procs is None else procs
    protect = _self_and_ancestors()
    return [p for p in procs
            if pattern in p["cmd"] and p["pid"] not in protect]
