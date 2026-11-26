#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""THE WINDOW REHEARSAL: the real orchestrator and the real tools, run end to end on a SCRATCH WORLD of fake bots, with a failure injected into every branch (07.10.2026, before the window of Saturday 10.10).

window_run.py was tested with a scripted world (every step may fail) and RealOps with a scratch git repository, but never the whole chain together: window_run -> live_pause (pause with its dead-man, resume) ->
live_window_verify -> live_window_tests -> git, over processes that stop on a stop.flag, write alerts.log and have to be restarted by a recovery script. This builds that world and runs it:

  * a scratch tree = patch_bundle_check's minimal tree (python_bridge, the live tests, the support scripts) + COPIES of the window tools, a git repository, the REAL T-561 patch and bundle, so the apply, the 205 real
    tests and the rollbacks run for real; only the bots, the manifest and the recovery script are fake. The scratch copy of live_pause.py gets its constants replaced (its own manifest, the dead-man task named
    RehearsalPauseDeadman, short waits) - every replacement asserted, so a refactor breaks the rehearsal loudly. NOTHING of the real bots, the real manifest, the real NevodPauseDeadman task or the real assistant channel is touched;
  * fake bots: processes named live_bot_demo.py (so live_pause finds them by their config path), which write 'live driver up' and a heartbeat to alerts.log, honour stop.flag by removing it and exiting, and misbehave on cue
    (never start, die or end in FATAL once the driver is PATCHED - they read the patch's marker line in the scratch driver.py -, ignore the stop flag);
  * a recovery stub with the real rule: a bot whose last lifecycle ended in [FATAL] is not restarted.

    python -X utf8 scripts/window_rehearsal.py                     # every scenario (about 6-8 minutes: each runs the real live tests)
    python -X utf8 scripts/window_rehearsal.py --scenarios happy,tests_red
    python -X utf8 scripts/window_rehearsal.py --list
    python -X utf8 scripts/window_rehearsal.py --self-test         # the happy path and the refused window only

Exit 0 only when every scenario ended as expected. Run it after ANY change to the window tools and before every real window. The caller is docs/WINDOW_RUNBOOK_1010.md ('Before')."""
# table:ok - a rehearsal harness: it prints scenario verdicts, not run results
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
PY = sys.executable
PATCH = "docs/patches/T561/live_preflight_freeze_autoclear.patch"
WINDOW = "REHEARSAL-2026-10-10"
DEADMAN_TASK = "RehearsalPauseDeadman"
N_BOTS = 5

# ------------------------------------------------------------------ the generated sources (raw strings: a backslash-n here is written into the generated file as it stands)
FAKE_BOT = r'''# -*- coding: utf-8 -*-
import json, os, sys, time
cfgp = sys.argv[sys.argv.index("--config") + 1]
cfg = json.load(open(cfgp, encoding="utf-8-sig"))
sd = cfg["state_dir"]
name = os.path.basename(cfgp)[4:-5]
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.makedirs(sd, exist_ok=True)


def log(level, msg):
    with open(os.path.join(sd, "alerts.log"), "a", encoding="utf-8") as f:
        f.write("%s [%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), level, msg))


beh = {}
try:
    beh = json.load(open(os.path.join(root, "live", "behavior.json"), encoding="utf-8")).get(name, {})
except Exception:
    pass
driver = open(os.path.join(root, "python_bridge", "live", "driver.py"), encoding="utf-8", errors="replace").read()
patched = bool(beh.get("marker")) and beh["marker"] in driver
time.sleep(float(beh.get("start_delay", 0.3)))
if beh.get("never_starts") or (patched and beh.get("no_start_when_patched")):
    sys.exit(1)
log("INFO", "live driver up: %s magic 1 account 67204755" % name)
log("INFO", "heartbeat: ticks=0 cursor=0")
if patched and beh.get("fatal_when_patched"):
    log("FATAL", "FATAL: the rehearsal bot cannot run the patched driver")
    if not beh.get("keeps_running_after_fatal"):
        sys.exit(1)
t0, last = time.time(), time.time()
while True:
    flag = os.path.join(sd, "stop.flag")
    if os.path.exists(flag) and not beh.get("ignore_stop_flag"):
        try:
            os.remove(flag)
        except OSError:
            pass
        log("INFO", "stop flag honored - shutting down gracefully")
        sys.exit(0)
    if time.time() - last >= 1.0:
        log("INFO", "heartbeat: ticks=%d cursor=0" % int(time.time() - t0))
        last = time.time()
    time.sleep(0.2)
'''

FAKE_RECOVERY = r'''# -*- coding: utf-8 -*-
import json, os, subprocess, sys, time
import psutil
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
man = json.load(open(os.path.join(root, "live", "autostart.json"), encoding="utf-8-sig"))


def running(cfgpath):
    want = cfgpath.lower().replace("/", "\\")
    for p in psutil.process_iter(["cmdline"]):
        cl = " ".join(p.info.get("cmdline") or [])
        if "live_bot_demo.py" in cl and want in cl.lower().replace("/", "\\"):
            return True
    return False


for b in man["bots"]:
    if not b.get("enabled"):
        continue
    cfg = json.load(open(b["config"], encoding="utf-8-sig"))
    sd = cfg["state_dir"]
    if os.path.exists(os.path.join(sd, "stop.flag")):
        print(b["name"], "stop.flag: skipped")
        continue
    if running(b["config"]):
        continue
    log = os.path.join(sd, "alerts.log")
    tail = open(log, encoding="utf-8", errors="replace").read().splitlines()[-200:] if os.path.exists(log) else []
    last_up = last_fatal = -1
    for i, ln in enumerate(tail):
        if "live driver up" in ln:
            last_up = i
        if "[FATAL]" in ln and "another instance holds" not in ln:
            last_fatal = i
    if last_fatal > last_up:
        print(b["name"], "last lifecycle ended FATAL: not restarting (needs a human)")
        continue
    subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(root, "scripts", "live_bot_demo.py"), "--config", b["config"]],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=0x00000008 | 0x00000200, close_fds=True)
    time.sleep(0.3)
'''

STAN_STUB = r'''# the rehearsal's assistant: nothing leaves the scratch tree
import os
def notify(source, text, severity="info"):
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs", "stan_stub.txt"), "a", encoding="utf-8") as f:
        f.write("%s|%s|%s\n" % (severity, source, text))
'''

GATE_TEST = r'''import os


def test_rehearsal_gate():
    """Red on cue: the scenario 'tests_red' creates live/FAIL_TESTS."""
    assert not os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "live", "FAIL_TESTS"))
'''

COPIED_SCRIPTS = ("live_pause.py", "live_window_verify.py", "live_window_tests.py", "window_state.py", "patch_bundle_check.py", "gitenv.py", "live_freeze_healer.py", "live_watchdog.py", "provenance.py")


def _rm_readonly(func, path, _exc) -> None:
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


class World:
    def __init__(self, root: str, bots: list, marker: str):
        self.root, self.bots, self.marker = root, bots, marker       # bots: [{'name', 'config', 'state_dir'}]
        self.procs: list = []
        self.state_path = os.path.join(root, "logs", "window_state.json")

    # -- plumbing
    def git(self, *a, check=True) -> str:
        from gitenv import clean_env
        r = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "user.name=rehearsal", "-c", "user.email=r@r"] + list(a), cwd=self.root, env=clean_env(), capture_output=True, text=True, encoding="utf-8", errors="replace")
        if check and r.returncode != 0:
            raise RuntimeError("git %s: %s" % (" ".join(a), (r.stdout + r.stderr)[-300:]))
        return r.stdout

    def path(self, *p) -> str:
        return os.path.join(self.root, *p)

    def read(self, *p) -> str:
        with open(self.path(*p), encoding="utf-8", errors="replace") as f:
            return f.read()

    def write(self, text: str, *p) -> None:
        os.makedirs(os.path.dirname(self.path(*p)), exist_ok=True)
        with open(self.path(*p), "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def behavior(self, **per_bot) -> None:
        """{bot name: {key: value}} -> live/behavior.json; every bot carries the patch marker so it can tell a patched driver."""
        data = {b["name"]: dict({"marker": self.marker}, **per_bot.get(b["name"], {})) for b in self.bots}
        self.write(json.dumps(data), "live", "behavior.json")

    def alerts(self, bot: dict) -> list:
        p = os.path.join(bot["state_dir"], "alerts.log")
        if not os.path.exists(p):
            return []
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()

    # -- the fleet
    def start_fleet(self) -> None:
        for b in self.bots:
            self.procs.append(subprocess.Popen([PY, "-X", "utf8", self.path("scripts", "live_bot_demo.py"), "--config", b["config"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL))
            time.sleep(0.15)
        deadline = time.time() + 30
        while time.time() < deadline:
            if all(any("live driver up" in ln for ln in self.alerts(b)) for b in self.bots):
                return
            time.sleep(0.3)
        raise RuntimeError("the fleet did not come up")

    def kill_fleet(self) -> None:
        import psutil
        for p in psutil.process_iter(["pid", "cmdline"]):
            cl = " ".join(p.info.get("cmdline") or [])
            if "live_bot_demo.py" in cl and self.root.lower() in cl.lower():
                try:
                    p.kill()
                except Exception:
                    pass
        time.sleep(0.5)

    def pids(self) -> dict:
        import psutil
        out = {}
        for p in psutil.process_iter(["pid", "cmdline"]):
            cl = " ".join(p.info.get("cmdline") or [])
            if "live_bot_demo.py" in cl and self.root.lower() in cl.lower():
                for b in self.bots:
                    if b["config"].lower().replace("/", "\\") in cl.lower().replace("/", "\\"):
                        out[b["name"]] = p.info["pid"]
        return out

    def reset(self) -> None:
        """The tree and the bots' directories back to the baseline."""
        self.kill_fleet()
        self.git("reset", "-q", "--hard", "HEAD")
        self.git("clean", "-fdq")
        for b in self.bots:
            shutil.rmtree(b["state_dir"], ignore_errors=True)
            os.makedirs(b["state_dir"], exist_ok=True)
        for rel in (("logs", "window_state.json"), ("logs", "live_pause.json"), ("logs", "stan_stub.txt"), ("live", "FAIL_TESTS"), ("logs", "live_pause_deadman.log")):
            try:
                os.remove(self.path(*rel))
            except OSError:
                pass
        self.disarm_deadman()

    def disarm_deadman(self) -> None:
        subprocess.run(["powershell", "-NoProfile", "-Command", "Unregister-ScheduledTask -TaskName '%s' -Confirm:$false -ErrorAction SilentlyContinue" % DEADMAN_TASK], capture_output=True, timeout=60)

    def deadman_armed(self) -> bool:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "if (Get-ScheduledTask -TaskName '%s' -ErrorAction SilentlyContinue) { 'yes' } else { 'no' }" % DEADMAN_TASK], capture_output=True, text=True, timeout=60)
        return "yes" in (r.stdout or "")

    def destroy(self) -> None:
        self.kill_fleet()
        self.disarm_deadman()
        shutil.rmtree(self.root, onerror=_rm_readonly)


def patch_constant(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, "the scratch live_pause.py no longer has exactly one %r - update the rehearsal" % old
    return text.replace(old, new)


def build_world(n_bots: int = N_BOTS) -> World:
    import patch_bundle_check as PB
    patch_abs = os.path.join(ROOT, PATCH.replace("/", os.sep))
    root = PB.build_base(ROOT, [patch_abs], True)
    for name in COPIED_SCRIPTS:
        src, dst = os.path.join(ROOT, "scripts", name), os.path.join(root, "scripts", name)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
    pdir = os.path.join(root, "docs", "patches", "T561")
    os.makedirs(pdir, exist_ok=True)
    for f in os.listdir(os.path.dirname(patch_abs)):
        shutil.copyfile(os.path.join(os.path.dirname(patch_abs), f), os.path.join(pdir, f))
    with open(os.path.join(root, "scripts", "stan_alert.py"), "w", encoding="utf-8", newline="") as f:
        f.write(STAN_STUB)
    for name, text in (("live_bot_demo.py", FAKE_BOT), ("fake_recovery.py", FAKE_RECOVERY)):
        with open(os.path.join(root, "scripts", name), "w", encoding="utf-8", newline="") as f:
            f.write(text)
    with open(os.path.join(root, "scripts", "live_recovery.ps1"), "w", encoding="utf-8", newline="") as f:
        f.write("& '%s' -X utf8 (Join-Path $PSScriptRoot 'fake_recovery.py')\n" % PY)
    with open(os.path.join(root, "tests", "test_live_rehearsal_gate.py"), "w", encoding="utf-8", newline="") as f:
        f.write(GATE_TEST)
    # the scratch live_pause.py: its own manifest, its own dead-man task, short waits (each replacement must match exactly once)
    lp = os.path.join(root, "scripts", "live_pause.py")
    text = open(lp, encoding="utf-8").read()
    manifest = os.path.join(root, "live", "autostart.json")
    text = patch_constant(text, 'MANIFEST = r"C:\\MT5Live\\autostart.json"', 'MANIFEST = r"%s"' % manifest)
    text = patch_constant(text, 'DEADMAN_TASK = "NevodPauseDeadman"', 'DEADMAN_TASK = "%s"' % DEADMAN_TASK)
    text = patch_constant(text, "DEADMAN_MIN = 90 ", "DEADMAN_MIN = 10 ")
    text = patch_constant(text, "wait_s: float = 900.0, poll_s: float = 10.0,", "wait_s: float = 25.0, poll_s: float = 1.0,")
    text = patch_constant(text, "timeout_s: float = 600.0, poll_s: float = 2.0, sleep=time.sleep,", "timeout_s: float = 25.0, poll_s: float = 0.5, sleep=time.sleep,")
    text = patch_constant(text, 'ap.add_argument("--timeout", type=float, default=600.0)', 'ap.add_argument("--timeout", type=float, default=25.0)')
    with open(lp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    # the fake fleet and its manifest
    bots = []
    entries = []
    for i in range(n_bots):
        name = "FAKE_%d" % i
        cfg = os.path.join(root, "live", "cfg_%s.json" % name)
        sd = os.path.join(root, "live", "state_%s" % name)
        os.makedirs(sd, exist_ok=True)
        with open(cfg, "w", encoding="utf-8") as f:
            json.dump({"login": 67204755, "state_dir": sd, "symbol": "EURUSD"}, f)
        bots.append({"name": name, "config": cfg, "state_dir": sd})
        entries.append({"name": name, "config": cfg, "enabled": True})
    with open(manifest, "w", encoding="utf-8") as f:
        json.dump({"bots": entries}, f)
    with open(os.path.join(root, ".gitignore"), "w", encoding="utf-8", newline="") as f:
        f.write("/live/\n/logs/\n__pycache__/\n*.pyc\n")       # ROOT-anchored: a bare 'live/' also hid python_bridge/live (the driver) from git, so reset could not restore it and 'the tree is original' passed vacuously
    marker = [ln[1:].strip() for ln in open(patch_abs, encoding="utf-8").read().splitlines() if ln.startswith("+") and not ln.startswith("+++") and len(ln.strip()) > 12][0]
    drv = os.path.join(root, "python_bridge", "live", "driver.py")
    if marker in open(drv, encoding="utf-8", errors="replace").read():
        # The real window of 10-11.10 has applied this patch, so the tree this world is copied from is already PATCHED (found 11.10: the nightly full run was red on this very assertion from the first night after the window).
        # The rehearsal needs the world as it was before the window: the patch is reversed in the scratch copy; the real tree is not touched.
        rev = subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "-R", patch_abs], cwd=root, capture_output=True, text=True)       # autocrlf off, as in window_run: with the global autocrlf=true git would rewrite the whole driver with CRLF and the forward apply of the window would fail on every context line
        assert rev.returncode == 0, "the patch is already in the tree (the window was applied) and cannot be reversed in the scratch copy: %s" % (rev.stderr or rev.stdout).strip()[:200]
    assert marker not in open(drv, encoding="utf-8", errors="replace").read(), "the patch's marker line is already in the unpatched driver: the fake bots could not tell it is patched"
    w = World(root, bots, marker)
    w.git("init", "-q")
    w.git("add", "-A")
    w.git("commit", "-q", "-m", "rehearsal base")
    tracked = set(w.git("ls-files", "--", "python_bridge/live/driver.py", "scripts/live_pause.py", "scripts/live_bot_demo.py").split())
    assert tracked == {"python_bridge/live/driver.py", "scripts/live_pause.py", "scripts/live_bot_demo.py"}, "the scratch repository does not track the driver and the scripts the window touches (%s): reset could not restore them" % sorted(tracked)
    return w


# ------------------------------------------------------------------ the operations of the rehearsal: the real ones, except the conditions, the assistant channel and the pause's dead-man horizon
class RehearsalOps:
    """Built lazily from window_run.RealOps so that importing this module costs nothing."""

    def __new__(cls, world: World, conditions_ok: bool = True):
        import window_run as WR

        class Ops(WR.RealOps):
            def check_conditions(self):
                return (0, "rehearsal: conditions skipped") if conditions_ok else (1, "[СБОЙ] репетиция: условия не выполнены (подставлено)")

            def alert(self, text, severity):
                self.alerts.append((severity, text))
                return 0, severity
        ops = Ops(WINDOW, [PATCH], None, root=world.root, state_path=world.state_path)
        ops.alerts = []
        return ops


class Result:
    def __init__(self, name):
        self.name, self.checks, self.outcome, self.seconds, self.log = name, [], None, 0.0, []

    def check(self, label, ok, detail=""):
        self.checks.append((label, bool(ok), detail))

    @property
    def ok(self):
        return all(ok for _l, ok, _d in self.checks)


def ups_since(world: World, bot: dict, since: str) -> int:
    n = 0
    for ln in world.alerts(bot):
        m = re.match(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \[\w+\] live driver up", ln)
        if m and m.group(1) >= since:
            n += 1
    return n


def record(world: World) -> dict:
    try:
        with open(world.state_path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def all_up_once(world: World, res: Result, since: str, label: str) -> None:
    pids = world.pids()
    res.check(label + ": every bot has a process", sorted(pids) == sorted(b["name"] for b in world.bots), repr(sorted(pids)))
    bad = {b["name"]: ups_since(world, b, since) for b in world.bots if ups_since(world, b, since) != 1}
    res.check(label + ": every bot restarted exactly once since %s" % since, not bad, repr(bad))


def tree_is_original(world: World, res: Result, label: str = "the tree") -> None:
    now = world.git("hash-object", "--", "python_bridge/live/driver.py").strip()
    head = world.git("rev-parse", "HEAD:python_bridge/live/driver.py").strip()
    res.check(label + ": the driver is byte for byte the committed one (blob id of the file = blob id in HEAD)", bool(now) and now == head, "%s vs %s" % (now[:10], head[:10]))
    res.check(label + ": nothing is left in tests/ and nothing under python_bridge is modified", world.git("status", "--porcelain", "--", "python_bridge", "tests").strip() == "", world.git("status", "--porcelain").strip()[:200])


# ------------------------------------------------------------------ the scenarios: (name, what it proves, setup(world) -> kwargs for RehearsalOps, check(world, res, outcome, ops, t_start))
def sc_happy(w, res, outcome, ops, t0):
    import window_run as WR
    res.check("the window is READY TO COMMIT", outcome == WR.READY, outcome)
    rec = record(w)
    res.check("the record: step ready_to_commit, sha0 != sha1, the resume time", rec.get("step") == "ready_to_commit" and rec.get("sha0") and rec.get("sha1") and rec["sha0"] != rec["sha1"] and rec.get("t_resume"), repr(rec)[:200])
    res.check("the driver is patched (the patch's marker line is in it) and the bundle is in tests/", w.marker in w.read("python_bridge", "live", "driver.py") and os.path.exists(w.path("tests", "test_t561_preflight_freeze_clear.py")))
    if rec.get("t_resume"):
        all_up_once(w, res, rec["t_resume"], "after the resume")
    res.check("the dead-man is gone after the resume", not w.deadman_armed())
    res.check("no alert went out", not ops.alerts, repr(ops.alerts))


def sc_tests_red(w, res, outcome, ops, t0):
    import window_run as WR
    res.check("ROLLED_BACK (the tests were red)", outcome == WR.ROLLED_BACK, outcome)
    tree_is_original(w, res)
    rec = record(w)
    res.check("the record says rolled_back", rec.get("status") == "rolled_back", repr(rec)[:160])
    all_up_once(w, res, t0, "after the rollback")                   # the bots were stopped ONCE (before the patch) and resumed ONCE (on the old file)
    res.check("a warning went out", any(s == "warn" for s, _t in ops.alerts), repr(ops.alerts))
    res.check("the dead-man is gone", not w.deadman_armed())


def sc_fatal_when_patched(w, res, outcome, ops, t0):
    import window_run as WR
    res.check("BLOCKED: a bot that ended FATAL on the patch is not restarted by the recovery (needs a human) - the rollback cannot bring it back", outcome == WR.BLOCKED, outcome)
    tree_is_original(w, res, "after the rollback the tree")
    res.check("a CRIT went out", any(s == "crit" for s, _t in ops.alerts), repr(ops.alerts))
    pids = w.pids()
    res.check("exactly the FATAL bot is down, the others run", sorted(set(b["name"] for b in w.bots) - set(pids)) == ["FAKE_1"], repr(sorted(pids)))


def sc_fatal_but_alive(w, res, outcome, ops, t0):
    import window_run as WR
    res.check("BLOCKED: a bot that logged FATAL on the patch but kept running (the resume says all up, the VERIFIER catches the FATAL) - rollback after the resume, and the recovery will not restart it", outcome == WR.BLOCKED, outcome)
    tree_is_original(w, res, "after the rollback the tree")
    res.check("a CRIT went out", any(s == "crit" for s, _t in ops.alerts), repr(ops.alerts))
    ups = {b["name"]: ups_since(w, b, t0) for b in w.bots}
    res.check("the healthy bots were restarted TWICE since the start (once on the patched file, once on the old one in the rollback cycle), the FATAL bot once", all(n == 2 for name, n in ups.items() if name != "FAKE_2") and ups["FAKE_2"] == 1, repr(ups))
    pids = w.pids()
    res.check("exactly the FATAL bot is down, the others run", sorted(set(b["name"] for b in w.bots) - set(pids)) == ["FAKE_2"], repr(sorted(pids)))


def sc_never_starts_when_patched(w, res, outcome, ops, t0):
    import window_run as WR
    res.check("ROLLED_BACK: a bot that never comes up on the patch (the resume says so) - pause, restore, resume", outcome == WR.ROLLED_BACK, outcome)
    tree_is_original(w, res)
    pids = w.pids()
    res.check("every bot runs again on the old file", sorted(pids) == sorted(b["name"] for b in w.bots), repr(sorted(pids)))
    res.check("the dead-man is gone", not w.deadman_armed())


def sc_pause_fails(w, res, outcome, ops, t0):
    import window_run as WR
    note = record(w).get("note", "")
    res.check("BLOCKED with 'файлы не тронуты' (a bot ignores the stop flag: the pause times out, nothing was applied)", outcome == WR.BLOCKED and note.startswith("файлы не тронуты"), "%s | %s" % (outcome, note))
    tree_is_original(w, res)
    pids = w.pids()
    res.check("every bot has a process again and nothing of ours is paused", sorted(pids) == sorted(b["name"] for b in w.bots) and not any(os.path.exists(os.path.join(b["state_dir"], "stop.flag")) for b in w.bots), repr(sorted(pids)))
    res.check("a warning went out", any(s == "warn" for s, _t in ops.alerts), repr(ops.alerts))
    res.check("the dead-man is gone (the resume that followed the failed pause disarmed it)", not w.deadman_armed())


def sc_apply_fails(w, res, outcome, ops, t0):
    import window_run as WR
    note = record(w).get("note", "")
    res.check("BLOCKED with 'файлы не тронуты' (the patch does not apply on the driver as it is now)", outcome == WR.BLOCKED and note.startswith("файлы не тронуты"), "%s | %s" % (outcome, note))
    pids = w.pids()
    res.check("the bots were paused and are resumed: every one has a process", sorted(pids) == sorted(b["name"] for b in w.bots), repr(sorted(pids)))
    res.check("the dead-man is gone", not w.deadman_armed())


def sc_conditions_not_met(w, res, outcome, ops, t0):
    import window_run as WR
    res.check("NOT_STARTED (exit 4): nothing touched", outcome == WR.NOT_STARTED, outcome)
    res.check("no window record, no pause, the bots never restarted", not record(w) and all(ups_since(w, b, t0) == 0 for b in w.bots) and not w.deadman_armed())
    tree_is_original(w, res)


def sc_other_session_edits_driver(w, res, outcome, ops, t0):
    import window_run as WR
    res.check("BLOCKED with a CRIT: another session edited the driver under us - the restore cannot give back sha0", outcome == WR.BLOCKED, outcome)
    res.check("a CRIT went out", any(s == "crit" for s, _t in ops.alerts), repr(ops.alerts))
    res.check("the bots are still paused (the script does NOT resume on a file it could not restore) and the dead-man is armed to bring them back", w.deadman_armed() and not w.pids(), "%s %s" % (w.deadman_armed(), sorted(w.pids())))


def setup_default(w):
    w.behavior()
    return {}


def setup_tests_red(w):
    w.behavior()
    w.write("x", "live", "FAIL_TESTS")
    return {}


def setup_fatal(w):
    w.behavior(FAKE_1={"fatal_when_patched": True})
    return {}


def setup_fatal_alive(w):
    w.behavior(FAKE_2={"fatal_when_patched": True, "keeps_running_after_fatal": True})
    return {}


def setup_never_starts(w):
    w.behavior(FAKE_3={"no_start_when_patched": True})
    return {}


def setup_pause_fails(w):
    w.behavior(FAKE_0={"ignore_stop_flag": True})
    return {}


def setup_apply_fails(w):
    w.behavior()
    patch_lines = w.read(PATCH.replace("/", os.sep)).splitlines()
    ctx = [ln[1:] for ln in patch_lines if ln.startswith(" ") and len(ln.strip()) > 20][0]          # a context line of the first hunk
    drv = w.read("python_bridge", "live", "driver.py")
    assert drv.count(ctx) >= 1, "the context line is not in the scratch driver"
    w.write(drv.replace(ctx, ctx + "  # edited by another session", 1), "python_bridge", "live", "driver.py")     # the patch no longer fits (git reset restores the committed driver afterwards)
    return {}


def setup_conditions_not_met(w):
    w.behavior()
    return {"conditions_ok": False}


def setup_other_session(w):
    w.behavior()
    return {"after_tests": "edit_driver"}


SCENARIOS = [
    ("happy", "the whole window, READY TO COMMIT", setup_default, sc_happy),
    ("tests_red", "red tests: rollback before the resume", setup_tests_red, sc_tests_red),
    ("fatal_when_patched", "a bot ends FATAL on the patch: the recovery will not restart it - BLOCKED, crit", setup_fatal, sc_fatal_when_patched),
    ("fatal_but_alive", "a bot logs FATAL on the patch but keeps running: the verifier catches it, rollback after the resume, BLOCKED", setup_fatal_alive, sc_fatal_but_alive),
    ("never_starts_when_patched", "a bot never comes up on the patch: rollback after the resume", setup_never_starts, sc_never_starts_when_patched),
    ("pause_fails", "a bot ignores the stop flag: the pause fails, nothing applied", setup_pause_fails, sc_pause_fails),
    ("apply_fails", "the patch does not apply: bots resumed, nothing applied", setup_apply_fails, sc_apply_fails),
    ("conditions_not_met", "conditions not met: nothing touched", setup_conditions_not_met, sc_conditions_not_met),
    ("other_session_edits_driver", "another session edits the driver during the tests: the restore fails, BLOCKED, crit, dead-man armed", setup_other_session, sc_other_session_edits_driver),
]


def world_controls(w: World) -> list:
    """The positive controls of the world itself (07.10: its own tree check had passed vacuously on every scenario because git could not see the driver): a modified driver
    MUST make tree_is_original red, and the reset MUST make it green again. Returns the names of the controls that failed."""
    bad = []
    drv = w.read("python_bridge", "live", "driver.py")
    w.write(drv + chr(10) + "# control: edited" + chr(10), "python_bridge", "live", "driver.py")
    r = Result("control")
    tree_is_original(w, r, "control")
    if r.ok:
        bad.append("tree_is_original stayed green on a modified driver: it cannot fail")
    w.reset()
    r = Result("control")
    tree_is_original(w, r, "control")
    if not r.ok:
        bad.append("after reset the driver is still not the committed one: reset cannot restore it (%s)" % [c for c in r.checks if not c[1]][:1])
    return bad


def run_scenario(w: World, name: str, setup, check_fn) -> Result:
    import window_run as WR
    res = Result(name)
    t_start = time.time()
    try:
        w.reset()
        extra = setup(w)
        w.start_fleet()
        time.sleep(1.2)                                              # so that every first 'up' line of the fleet is stamped in an EARLIER second than t0
        t0 = time.strftime("%Y-%m-%d %H:%M:%S")
        time.sleep(0.2)
        ops = RehearsalOps(w, conditions_ok=extra.get("conditions_ok", True))
        if extra.get("after_tests") == "edit_driver":
            real_run_tests = ops.run_tests

            def run_tests_then_edit(installed):
                rc = real_run_tests(installed)
                drv = w.read("python_bridge", "live", "driver.py")
                w.write(drv + "\n# another session was here\n", "python_bridge", "live", "driver.py")
                return rc
            ops.run_tests = run_tests_then_edit
        lines = []
        res.outcome = WR.run_window(ops, WINDOW, say=lines.append, resume_poll_s=1.0, resume_wait_s=40.0)
        res.log = lines
        check_fn(w, res, res.outcome, ops, t0)
    except Exception as e:                                         # noqa: BLE001 - a crashed scenario is a failed one, named
        res.check("the scenario ran without crashing", False, "%s: %s" % (type(e).__name__, e))
    finally:
        res.seconds = time.time() - t_start
        if name not in ("other_session_edits_driver",):
            pass
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--scenarios", default="", help="comma-separated names (default: all)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--keep", action="store_true", help="keep the scratch world for inspection")
    ap.add_argument("--n-bots", type=int, default=N_BOTS)
    ap.add_argument("--self-test", action="store_true", help="the happy path and the refused window only")
    ap.add_argument("--verbose", action="store_true", help="print each scenario's window log")
    a = ap.parse_args(argv)
    if a.list:
        for name, what, _s, _c in SCENARIOS:
            print("  %-28s %s" % (name, what))
        return 0
    want = ["happy", "conditions_not_met"] if a.self_test else [x.strip() for x in a.scenarios.split(",") if x.strip()]
    chosen = [s for s in SCENARIOS if not want or s[0] in want]
    unknown = [x for x in want if x not in {s[0] for s in SCENARIOS}]
    if unknown:
        print("unknown scenarios: %s" % unknown)
        return 2
    t0 = time.time()
    print("building the scratch world (%d fake bots) ..." % a.n_bots, flush=True)
    w = build_world(a.n_bots)
    print("world: %s (built in %.0f s)" % (w.root, time.time() - t0), flush=True)
    results = []
    try:
        bad_controls = world_controls(w)
        for b in bad_controls:
            print("  [CONTROL FAILED] %s" % b, flush=True)
        if bad_controls:
            return 1
        print("world controls: a modified driver turns the tree check red, the reset turns it green", flush=True)
        for name, what, setup, check_fn in chosen:
            print("--- %s: %s" % (name, what), flush=True)
            r = run_scenario(w, name, setup, check_fn)
            results.append(r)
            print("    outcome %s in %.0f s: %s" % (r.outcome, r.seconds, "OK" if r.ok else "FAILED"), flush=True)
            for label, ok, detail in r.checks:
                if not ok or a.verbose:
                    print("      [%s] %s%s" % ("OK " if ok else "BAD", label, ("  <- " + str(detail)[:300]) if not ok and detail else ""), flush=True)
            if not r.ok or a.verbose:
                for ln in r.log[-40:]:
                    print("        | " + ln[:220], flush=True)
    finally:
        if a.keep:
            w.kill_fleet()
            w.disarm_deadman()
            print("kept: %s" % w.root)
        else:
            w.destroy()
    bad = [r for r in results if not r.ok]
    print("=== %d scenario(s), %d failed, %.0f s" % (len(results), len(bad), time.time() - t0))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
