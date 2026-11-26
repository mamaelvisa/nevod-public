#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""THE LIVE-EDIT WINDOW AS ONE DETACHED COMMAND (07.10.2026, after four independent reviews of the hand-run procedure of Saturday 10.10).

Every review found the prose steps of the runbook wrong somewhere, and every wrong place was a BRANCH: what to do when the pause did not stop a bot, when a test is red, when the file changed under us, when
a bot dies after the resume. A session that improvises those at 02:00 with nobody awake is the risk. This script is the happy path AND all the branches, written once and tested by injecting a failure into
every step (scripts/window_run.py --self-test): it calls the tools the reviews already hardened (live_window_check, live_pause with its dead-man, live_window_verify, live_window_tests, window_state) and nothing else.

    python -X utf8 scripts/window_run.py --window T561-2026-10-10 --patch docs/patches/T561/live_preflight_freeze_autoclear.patch --not-before "2026-10-10 01:20" --go
    (detached: python -X utf8 scripts/detach_run.py --name window_run -- python -X utf8 scripts/window_run.py ... --go ; the log is logs/window_run.log (UTF-8: PowerShell needs `Get-Content logs/window_run.log -Tail 20 -Encoding UTF8`), the full output of every failed step is in logs/window_run_dumps/, the state is `window_state.py --show`)

What it does, in order: the conditions (live_window_check; not met = nothing is touched, exit 4) -> window record start -> sha0 -> PAUSE (arms the dead-man) -> paused verified -> apply the patch(es) in sequence
(a failed one undoes the earlier ones) -> sha1 -> bundles copied into tests/ -> ONE test command -> sha unchanged -> RESUME (synchronous: the script is the detached part) -> resumed verified (polled; exactly one
'live driver up' per bot, a heartbeat after it). Any failure: the ROLLBACK that matches how far it got - before the resume the file and the copied tests are restored (apply -R, delete, git rm --cached) and the
bots resumed on the old file; after the resume the bots are PAUSED FIRST (they run the patched code in memory), then the file is restored, then resumed and verified again. A restore that does not give back sha0
(someone else touched the file) is BLOCKED loudly and the dead-man is left armed. The commit, the registry and the report stay with the session: exit 0 = READY TO COMMIT (the record says step=ready_to_commit).

Exit codes: 0 ready to commit; 2 rolled back; 3 blocked (the log says why; a note 'файлы не тронуты' means nothing was applied - see the retry rule of the runbook); 4 the conditions were not met, nothing was touched; 5 a usage error
(the arguments, never a window outcome). The script drops its own detach marker on EVERY end: detach_run's wrapper removes it only on exit 0, and a marker that outlives a failed run is relaunched, with --go, by
`detach_run.py --relaunch-markers` (boot_recovery) after a reboot. `--go` is required: without it the plan is printed and nothing runs.
The caller is docs/WINDOW_RUNBOOK_1010.md and NIGHT_QUEUE row Q31."""
# table:ok - an orchestrator: it prints steps and verdicts, not run results
from __future__ import annotations

import argparse
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
PY = sys.executable
DRIVER = "python_bridge/live/driver.py"
READY, ROLLED_BACK, BLOCKED, NOT_STARTED = "ready_to_commit", "rolled_back", "blocked", "not_started"
EXIT = {READY: 0, ROLLED_BACK: 2, BLOCKED: 3, NOT_STARTED: 4}
USAGE_EXIT = 5
DUMP_DIR = os.path.join(ROOT, "logs", "window_run_dumps")


# ------------------------------------------------------------------ the real operations (each returns (rc, text) - rc 0 = fine - or a plain value; `call` makes a raise a failed step)
class RealOps:
    def __init__(self, window: str, patches: list, not_before: str | None, root: str = ROOT, state_path: str | None = None):
        self.window, self.patches, self.not_before, self.root, self.state_path = window, patches, not_before, root, state_path   # `root` and `state_path` let the rehearsal (window_rehearsal.py) run on a scratch tree

    # -- plumbing
    def _run(self, argv: list, timeout: float, env: dict | None = None) -> tuple:
        """(rc, output) through a FILE, never a pipe (T-458)."""
        with tempfile.TemporaryFile() as f:
            try:
                r = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, timeout=timeout, cwd=self.root, env=env)
            except subprocess.TimeoutExpired:
                return 124, "не уложилось в %.0f с: %s" % (timeout, " ".join(argv[:4]))
            f.seek(0)
            return r.returncode, f.read().decode("utf-8", "replace")

    def _script(self, name: str, args: list, timeout: float) -> tuple:
        return self._run([PY, "-X", "utf8", os.path.join("scripts", name)] + args, timeout)

    def _git(self, args: list, timeout: float = 120.0) -> tuple:
        from gitenv import clean_env                                  # noqa: PLC0415 - a hook's GIT_DIR must not redirect these calls
        return self._run(["git", "-c", "core.autocrlf=false"] + args, timeout, env=clean_env())

    def _full(self, rel: str) -> str:
        return rel if os.path.isabs(rel) else os.path.join(self.root, rel)

    # -- the steps
    def check_conditions(self) -> tuple:
        args = ["--window", self.window]
        if self.not_before:
            args += ["--not-before", self.not_before]
        for p in self.patches:
            args += ["--patch", p]
        return self._script("live_window_check.py", args, 600.0)

    def _ws(self):
        """(the window_state module, the path of the record this run writes): the default record of the repository unless a scratch path was given."""
        import window_state as WS                                     # noqa: PLC0415
        return WS, (self.state_path or WS.STATE)

    def _mod(self, name: str):
        """A module of the scripts of THIS root (the real tree's, or a scratch tree's in the rehearsal), loaded by path under a private name so it never replaces the importable one."""
        import importlib.util                                         # noqa: PLC0415
        spec = importlib.util.spec_from_file_location("window_run_%s_%d" % (name, abs(hash(self.root)) % 10 ** 8), os.path.join(self.root, "scripts", name + ".py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def state_start(self) -> tuple:
        WS, path = self._ws()
        WS.save(WS.start(WS.load(path), self.window, time.time()), path)
        return 0, "начато"

    def state_set(self, **kv) -> tuple:
        WS, path = self._ws()
        WS.save(WS.record(WS.load(path), time.time(), kv), path)
        return 0, ", ".join("%s=%s" % (k, v) for k, v in kv.items())

    def state_finish(self, status: str, note: str) -> tuple:
        WS, path = self._ws()
        WS.save(WS.finish(WS.load(path), status, time.time(), note), path)
        return 0, status

    def sha(self) -> str | None:
        import live_window_verify as LV                               # noqa: PLC0415
        return LV.file_sha(os.path.join(self.root, DRIVER))

    def pause(self) -> tuple:
        return self._script("live_pause.py", ["--pause"], 900.0)

    def verify_paused(self) -> tuple:
        return self._script("live_window_verify.py", ["--paused"], 300.0)

    def apply_all(self) -> tuple:
        """(rc, text, applied): the patches IN ORDER, each checked first; the first that fails undoes the earlier ones (all hunks or nothing per patch, nothing at all across patches)."""
        applied = []
        try:
            for p in self.patches:
                full = self._full(p)
                for flags in (["--check"], []):
                    rc, out = self._git(["apply"] + flags + [full])
                    if rc != 0:
                        self.apply_reverse(applied)
                        return rc, "%s: %s" % (p, " ".join(out.split())[:200]), []
                applied.append(full)
        except Exception as e:                                         # noqa: BLE001 - what was applied must not outlive a crash of the sequence
            self.apply_reverse(applied)
            return 99, "%s: %s" % (type(e).__name__, e), []
        return 0, "%d заплат(ы) наложено" % len(applied), applied

    def apply_reverse(self, applied: list) -> tuple:
        rc_all, texts = 0, []
        for full in reversed(applied):
            rc, out = self._git(["apply", "-R", full])
            texts.append(" ".join(out.split())[:120])
            rc_all = rc_all or rc
        return rc_all, "; ".join(texts)

    def install_bundles(self) -> list:
        import patch_bundle_check as PB                               # noqa: PLC0415
        done = []
        for p in self.patches:
            full = self._full(p)
            for b in PB.find_bundles(full):
                rel = "tests/" + PB.bundle_install_name(full, b)
                shutil.copyfile(os.path.join(os.path.dirname(full), b), os.path.join(self.root, rel))
                done.append(rel)
        return done

    def run_tests(self, installed: list) -> tuple:
        args = []
        for b in installed:
            args += ["--bundle", b]
        return self._script("live_window_tests.py", args, 1500.0)

    def remove_tests(self, installed: list) -> tuple:
        for rel in installed:
            try:
                os.remove(os.path.join(self.root, rel))
            except OSError:
                pass
        return 0, "%d удалено" % len(installed)

    def unstage(self, installed: list) -> tuple:
        return self._git(["rm", "--cached", "--ignore-unmatch", "--"] + installed) if installed else (0, "")

    def resume(self) -> tuple:
        return self._script("live_pause.py", ["--resume"], 2700.0)

    def verify_resumed(self, since: str) -> tuple:
        return self._script("live_window_verify.py", ["--resumed", "--since", since], 300.0)

    def verify_all_up(self) -> tuple:
        """After an ABORTED pause (nothing was applied): every enabled bot has a process and no pause of ours is held. The strict --resumed check (exactly one fresh 'live driver up' per bot) is wrong
        here: a bot the failed pause never stopped has no fresh 'up' and would fail it for good."""
        LP = self._mod("live_pause")                                  # the live_pause of THIS root: its manifest, its record
        bots = LP.enabled_bots()
        pids = LP.bot_pids(bots)
        down = sorted(b["name"] for b in bots if b["name"] not in pids)
        held = LP.held_by_us(bots)
        if down or held:
            return 1, "без процесса: %s; ещё на паузе: %s" % (down or "-", held or "-")
        return 0, "все %d ботов с процессом, нашей паузы нет" % len(bots)

    def now(self) -> str:
        return time.strftime("%Y-%m-%d %H:%M:%S")

    def mono(self) -> float:
        return time.monotonic()

    def sleep(self, s: float) -> None:
        time.sleep(s)

    def alert(self, text: str, severity: str) -> tuple:
        try:
            from stan_alert import notify                              # noqa: PLC0415
            notify("window_run.py", text, severity)
        except Exception:                                              # noqa: BLE001 - an alert failure must never stop the window
            pass
        return 0, severity


# ------------------------------------------------------------------ the window (pure in `ops`)
def call(say, label: str, fn, *a, **kw):
    """Run one operation and log it. An operation returns (rc, text) (rc 0 = fine) or a plain value; one that RAISES is a failed step - (99, the exception) - never a crash that leaves the bots paused."""
    try:
        res = fn(*a, **kw)
    except SystemExit as e:
        res = (99, str(e))
    except Exception as e:                                             # noqa: BLE001
        res = (99, "%s: %s" % (type(e).__name__, e))
    if isinstance(res, tuple) and res and isinstance(res[0], int):
        full = str(res[1]) if len(res) > 1 and res[1] else ""
        where = ""
        dump = getattr(say, "dump", None)
        if res[0] != 0 and full and dump:
            where = " (полный вывод: %s)" % dump(label, full)
        say("%s: rc %s%s%s" % (label, res[0], (" - " + " ".join(full.split())[-240:]) if full else "", where))
    else:
        say("%s: %s" % (label, res))
    return res


def run_window(ops, window: str, say=print, resume_poll_s: float = 30.0, resume_wait_s: float = 1200.0) -> str:
    """The whole window. Returns READY / ROLLED_BACK / BLOCKED / NOT_STARTED (EXIT maps them to exit codes); every step is logged and recorded in the window record."""
    cond = call(say, "условия окна (live_window_check)", ops.check_conditions)
    if cond[0] != 0:
        for line in str(cond[1]).splitlines():
            if "[СБОЙ]" in line:
                say("  " + line.strip()[:260])
        say("УСЛОВИЯ НЕ ВЫПОЛНЕНЫ: ничего не тронуто (код выхода 4); повторить через 15 минут")
        return NOT_STARTED
    if call(say, "запись окна: начало", ops.state_start)[0] != 0:
        say("ЗАПИСЬ ОКНА ОТКАЗАЛА (окно уже идёт или закончилось): ничего не тронуто")
        return NOT_STARTED
    ctx = {"applied": [], "installed": [], "sha0": None, "sha1": None}

    def rec(**kv):
        call(say, "запись окна", ops.state_set, **kv)

    def finish(status: str, note: str, severity: str | None = None) -> str:
        call(say, "запись окна: конец %s" % status, ops.state_finish, status, note)
        if severity:
            call(say, "тревога оператору (%s)" % severity, ops.alert, "Окно %s: %s - %s" % (window, status, note), severity)
        say("=== ИТОГ: %s (%s)" % (status, note))
        return status

    def wait_resumed(since: str) -> bool:
        """Poll the resume verifier until it passes or resume_wait_s runs out (a late heartbeat is normal; a bot that never comes is not)."""
        t_end = ops.mono() + resume_wait_s
        while True:
            if call(say, "проверка подъёма", ops.verify_resumed, since)[0] == 0:
                return True
            if ops.mono() >= t_end:
                return False
            ops.sleep(resume_poll_s)

    def resume_and_verify() -> bool:
        since = ops.now()
        if call(say, "ВОЗОБНОВЛЕНИЕ (боты поднимаются)", ops.resume)[0] != 0:
            say("возобновление вернуло не 0: проверяю, кто поднялся")
        return wait_resumed(since)

    def restore_files() -> bool:
        """The file and the copied tests back as they were; True only when every patch reversed and the driver is byte for byte sha0 again."""
        rc = call(say, "откат заплат (git apply -R)", ops.apply_reverse, ctx["applied"])
        call(say, "удаление скопированных тестов", ops.remove_tests, ctx["installed"])
        call(say, "git rm --cached скопированных тестов", ops.unstage, ctx["installed"])
        back = call(say, "отпечаток драйвера после отката", ops.sha)
        return back == ctx["sha0"] and (not ctx["applied"] or rc[0] == 0)

    def blocked_restore_failed(reason: str) -> str:
        say("ОТКАТ ФАЙЛА НЕ ВЕРНУЛ sha0: файл трогал кто-то ещё. Страховка паузы остаётся поставленной и сама поднимет ботов на том файле, что лежит; нужен человек")
        return finish(BLOCKED, "%s; откат файла не вернул sha0 (нужен человек, страховка поднимет ботов сама)" % reason, "crit")

    def rollback_before_resume(reason: str) -> str:
        """The bots are paused and never ran the patch: restore the files, resume on the old file, verify."""
        say("=== ОТКАТ (до возобновления): %s" % reason)
        rec(step="rollback")
        if not restore_files():
            return blocked_restore_failed(reason)
        if not resume_and_verify():
            return finish(BLOCKED, "%s; откат сделан, но боты не поднялись на старом файле" % reason, "crit")
        return finish(ROLLED_BACK, reason, "warn")

    def rollback_after_resume(reason: str) -> str:
        """Bots may run the patched code in memory: pause them FIRST, restore the file, resume on it, verify."""
        say("=== ОТКАТ (после возобновления): %s" % reason)
        rec(step="rollback_cycle")
        if call(say, "пауза перед откатом", ops.pause)[0] != 0 or call(say, "пауза проверена", ops.verify_paused)[0] != 0:
            say("пауза перед откатом не удалась: файл возвращаю ВСЁ РАВНО (любой будущий перезапуск бота - сторожем, страховкой, человеком - должен идти на старом коде), остановленных паузой ботов возобновляю как есть")
            if not restore_files():
                return blocked_restore_failed(reason)
            call(say, "возобновление того, что остановила пауза", ops.resume)
            return finish(BLOCKED, "%s; пауза перед откатом не удалась: файл возвращён на старый, но часть ботов может работать на заплате в памяти - перезапустить их по одному (нужен человек)" % reason, "crit")
        if not restore_files():
            return blocked_restore_failed(reason)
        if not resume_and_verify():
            return finish(BLOCKED, "%s; откат сделан, но боты не поднялись на старом файле" % reason, "crit")
        return finish(ROLLED_BACK, reason, "warn")

    def wait_all_up() -> bool:
        t_end = ops.mono() + resume_wait_s
        while True:
            if call(say, "все боты с процессом", ops.verify_all_up)[0] == 0:
                return True
            if ops.mono() >= t_end:
                return False
            ops.sleep(resume_poll_s)

    def abort_before_apply(reason: str) -> str:
        """Nothing was applied and the pause failed or was not confirmed: give back whatever it stopped. The check afterwards is 'every bot has a process and nothing of ours is paused', NOT the strict
        resume verifier: a bot the failed pause never stopped has no fresh 'live driver up' (and a pause that died before flagging anything makes the resume say 'nothing to resume')."""
        say("=== ПРЕРЫВАНИЕ (файлы не тронуты): %s" % reason)
        if call(say, "ВОЗОБНОВЛЕНИЕ того, что остановила неудавшаяся пауза", ops.resume)[0] != 0:
            say("возобновление вернуло не 0 (возможно, останавливать было нечего): проверяю, все ли боты на месте")
        if not wait_all_up():
            return finish(BLOCKED, "файлы не тронуты; %s; НО не все боты с процессом после прерывания" % reason, "crit")
        return finish(BLOCKED, "файлы не тронуты; %s" % reason, "warn")

    sha0 = call(say, "отпечаток драйвера до заплаты (sha0)", ops.sha)
    if not isinstance(sha0, str):
        return finish(BLOCKED, "драйвер не найден или не читается", "warn")
    ctx["sha0"] = sha0
    rec(step="sha0", sha0=sha0)
    rec(step="pause")
    if call(say, "ПАУЗА (ставит страховку, потом останавливает ботов)", ops.pause)[0] != 0:
        return abort_before_apply("пауза не удалась")
    if call(say, "пауза проверена", ops.verify_paused)[0] != 0:
        return abort_before_apply("пауза не подтверждена проверкой")
    rec(step="paused")
    res = call(say, "наложение заплат", ops.apply_all)
    if not (isinstance(res, tuple) and res[0] == 0):
        return abort_before_apply("заплата не наложилась")
    ctx["applied"] = list(res[2]) if len(res) > 2 else []
    sha1 = call(say, "отпечаток драйвера после заплаты (sha1)", ops.sha)
    ctx["sha1"] = sha1
    rec(step="applied", sha1=sha1)
    inst = call(say, "пакеты тестов скопированы в tests/", ops.install_bundles)
    ctx["installed"] = list(inst) if isinstance(inst, list) else []
    if not ctx["installed"]:
        return rollback_before_resume("пакетов тестов нет (нечем проверить заплату)")
    rec(step="bundles")
    if call(say, "ТЕСТЫ (одна команда: каждый файл, не меньше 150 тестов)", ops.run_tests, ctx["installed"])[0] != 0:
        return rollback_before_resume("тесты красные")
    if call(say, "отпечаток драйвера перед возобновлением", ops.sha) != sha1:
        return rollback_before_resume("драйвер изменили после наложения (отпечаток другой)")
    rec(step="tested")
    t_resume = ops.now()
    rec(step="resume", t_resume=t_resume)
    resumed = call(say, "ВОЗОБНОВЛЕНИЕ (боты поднимаются на заплате)", ops.resume)[0] == 0
    if not resumed:
        say("возобновление вернуло не 0: проверяю, кто поднялся")
    if not (resumed and wait_resumed(t_resume)):
        return rollback_after_resume("боты не поднялись на заплате чисто")
    rec(step=READY)
    say("=== ГОТОВО К КОММИТУ: заплата в драйвере, тесты зелёные, все боты подняты; коммит, реестр и отчёт - за сессией (window_state.py --finish done после коммита)")
    return READY


def plan_text(window: str, patches: list, not_before: str | None) -> str:
    return "\n".join(["ПЛАН (без --go ничего не запускается):", "  окно: %s" % window, "  заплаты по порядку: %s" % ", ".join(patches), "  не раньше: %s" % (not_before or "не задано"),
                      "  шаги: условия -> запись окна -> sha0 -> ПАУЗА -> проверка паузы -> заплаты -> sha1 -> пакеты тестов -> ТЕСТЫ -> sha -> ВОЗОБНОВЛЕНИЕ -> проверка подъёма",
                      "  любой сбой: откат по месту (до возобновления - файлы и возобновление; после - пауза, файлы, возобновление); выход 0 готово, 2 откат, 3 нужен человек, 4 условия не выполнены"])


# ------------------------------------------------------------------ self-test: a failure injected into EVERY step
class FakeOps:
    """A scripted world. `fail` names the operation that goes wrong (every call of it, or only the `fail_nth` one, 1-based); `fails` = {operation: nth or None} several at once; calls are recorded in order."""

    def __init__(self, fail: str | None = None, fail_nth: int | None = None, restored_sha: str = "sha0x", tests_ok: bool = True, installed=("tests/test_t1.py",), sha_mismatch_at: int | None = None, fails: dict | None = None, reverse_partial: bool = False):
        self.fails = dict(fails or {})
        self.reverse_partial = reverse_partial
        if fail:
            self.fails[fail] = fail_nth
        self.calls, self.n = [], {}
        self.restored_sha, self.tests_ok, self.installed, self.sha_mismatch_at = restored_sha, tests_ok, list(installed), sha_mismatch_at
        self.state, self.alerts, self.patched, self.clock = {}, [], False, 0.0

    def _go(self, name: str) -> bool:
        """Record the call; True when this call of `name` must fail."""
        self.calls.append(name)
        self.n[name] = self.n.get(name, 0) + 1
        return name in self.fails and (self.fails[name] is None or self.n[name] == self.fails[name])

    def check_conditions(self):
        return (1, "not green") if self._go("check") else (0, "green")

    def state_start(self):
        if self._go("state_start"):
            raise SystemExit("окно уже закончилось")
        self.state = {"status": "in_progress"}
        return 0, ""

    def state_set(self, **kv):
        self._go("state_set")
        self.state.update(kv)
        return 0, ""

    def state_finish(self, status, note):
        self._go("state_finish")
        self.state.update(status=status, note=note)
        return 0, ""

    def sha(self):
        self._go("sha")
        if "sha" in self.fails and self.n["sha"] == 1:
            return None
        if self.sha_mismatch_at is not None and self.n["sha"] == self.sha_mismatch_at:
            return "OTHER"
        if self.patched:
            return "sha1x"
        return self.restored_sha if self.state.get("step") in ("rollback", "rollback_cycle") else "sha0x"

    def pause(self):
        return (1, "no") if self._go("pause") else (0, "ok")

    def verify_paused(self):
        return (1, "no") if self._go("verify_paused") else (0, "ok")

    def apply_all(self):
        if self._go("apply"):
            return 1, "apply failed", []
        self.patched = True
        return 0, "applied", ["/p/x.patch"]

    def apply_reverse(self, applied):
        bad = self._go("apply_reverse")
        if not bad or self.reverse_partial:
            self.patched = False
        return (1, "no") if bad or self.reverse_partial else (0, "ok")

    def install_bundles(self):
        self._go("install")
        return list(self.installed)

    def run_tests(self, installed):
        bad = self._go("tests")
        return (0, "ZELENO") if self.tests_ok and not bad else (1, "red")

    def remove_tests(self, installed):
        self._go("remove_tests")
        return 0, ""

    def unstage(self, installed):
        self._go("unstage")
        return 0, ""

    def resume(self):
        return (1, "late") if self._go("resume") else (0, "ok")

    def verify_resumed(self, since):
        return (1, "no") if self._go("verify_resumed") else (0, "ok")

    def verify_all_up(self):
        return (1, "down") if self._go("verify_all_up") else (0, "ok")

    def now(self):
        return "2026-10-10 01:40:00"

    def mono(self):
        self.clock += 400.0                                            # every look at the clock is 400 s later: a polling loop cannot hang
        return self.clock

    def sleep(self, s):
        self.calls.append("sleep")

    def alert(self, text, severity):
        self.alerts.append((severity, text))
        return 0, ""


def _real_ops_selftest(check) -> None:
    """RealOps against a SCRATCH repository (never the real tree): the git operations (apply in sequence, the undo of a failed sequence, the reverse, the copy and removal of the bundles, git rm --cached) and
    the exact argv of every script it calls - a typo in one of them would be found at 02:00 on Saturday, with the bots paused."""
    from gitenv import clean_env
    root = tempfile.mkdtemp(prefix="wrun_real_")
    env = clean_env()

    def git(*a, out=None):
        subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "user.name=t", "-c", "user.email=t@t"] + list(a), cwd=root, env=env, check=True, stdout=out or subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def write(rel, text):
        full = os.path.join(root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def read(rel):
        with open(os.path.join(root, rel), encoding="utf-8", newline="") as f:
            return f.read()
    base = "".join("line %d\n" % i for i in range(1, 21))
    write(DRIVER, base)
    write("tests/keep.py", "x\n")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "base")

    def make_patch(rel, edits):
        text = base
        for n, new in edits.items():
            text = text.replace("line %d\n" % n, new + "\n")
        write(DRIVER, text)
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        with open(os.path.join(root, rel), "wb") as f:
            git("diff", "--", DRIVER, out=f)
        git("checkout", "--", DRIVER)
    make_patch("docs/patches/TA1/a.patch", {3: "line three A"})
    make_patch("docs/patches/TB1/b.patch", {15: "line fifteen B"})
    make_patch("docs/patches/TC1/c.patch", {3: "line three C"})            # conflicts with A once A is in
    # D is made ON TOP of A (its context holds A's changed line): it undoes only AFTER A is still in, so the reverse order matters
    git("apply", os.path.join(root, "docs", "patches", "TA1", "a.patch"))
    git("commit", "-q", "-am", "A")
    write(DRIVER, read(DRIVER).replace("line 4\n", "line four D\n"))
    with open(os.path.join(root, "docs", "patches", "TA1", "d.patch"), "wb") as f:
        git("diff", "--", DRIVER, out=f)
    git("checkout", "--", DRIVER)
    git("reset", "-q", "--hard", "HEAD~1")
    for folder, name in (("TA1", "a"), ("TB1", "b"), ("TC1", "c")):
        write("docs/patches/%s/bundle_%s.py" % (folder, name), "def test_x():\n    assert True\n")
    write("docs/patches/TA1/commit_paths.txt", "x\n")                       # a file that is no bundle: never copied
    ops = RealOps("W", ["docs/patches/TA1/a.patch", "docs/patches/TB1/b.patch"], "2026-10-10 01:20", root=root)
    sha0 = ops.sha()
    check("RealOps.sha: the fingerprint of the scratch driver, None for a missing one", sha0 and len(sha0) == 16 and RealOps("W", [], None, root=os.path.join(root, "nowhere")).sha() is None)
    rc, text, applied = ops.apply_all()
    check("RealOps.apply_all: two independent patches apply in order, the file changes, both come back as applied", rc == 0 and len(applied) == 2 and "line three A" in read(DRIVER) and "line fifteen B" in read(DRIVER) and ops.sha() != sha0, repr((rc, text, applied)))
    check("RealOps.apply_all: the file keeps its LF endings (core.autocrlf=false)", "\r" not in read(DRIVER))
    rc, text = ops.apply_reverse(applied)
    check("RealOps.apply_reverse: both undone in reverse order, the driver is byte for byte sha0 again", rc == 0 and ops.sha() == sha0, repr((rc, text)))
    chain = RealOps("W", ["docs/patches/TA1/a.patch", "docs/patches/TA1/d.patch"], None, root=root)
    rc, text, applied = chain.apply_all()
    check("RealOps.apply_all: a patch made on top of the previous one applies in sequence", rc == 0 and len(applied) == 2 and "line four D" in read(DRIVER), repr((rc, text)))
    rc, text = chain.apply_reverse(applied)
    check("RealOps.apply_reverse: the REVERSE order undoes a chain (undoing the first before the second would fail), the driver is sha0 again", rc == 0 and chain.sha() == sha0, repr((rc, text)))
    seq_ops = RealOps("W", ["docs/patches/TA1/a.patch", "docs/patches/TC1/c.patch", "docs/patches/TB1/b.patch"], None, root=root)
    rc, text, applied = seq_ops.apply_all()
    check("RealOps.apply_all: the second patch conflicts after the first - the sequence fails, NOTHING stays applied (the first is undone), the failing patch is named",
          rc != 0 and applied == [] and ops.sha() == sha0 and "c.patch" in text, repr((rc, text, applied)))
    inst = ops.install_bundles()
    check("RealOps.install_bundles: every bundle_*.py of the patch folders lands in tests/ under the runbook's name, nothing else is copied",
          inst == ["tests/test_ta1_a.py", "tests/test_tb1_b.py"] and all(os.path.exists(os.path.join(root, r)) for r in inst) and not os.path.exists(os.path.join(root, "tests", "test_ta1_commit_paths.py")), repr(inst))
    git("add", "--", *inst)
    rc, text = ops.unstage(inst)
    staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=root, env=env, capture_output=True, text=True).stdout.split()
    check("RealOps.unstage: git rm --cached takes the copied tests out of the index and leaves the files", rc == 0 and staged == [] and all(os.path.exists(os.path.join(root, r)) for r in inst), repr((rc, staged)))
    check("RealOps.unstage: nothing to unstage is fine", ops.unstage([]) == (0, ""))
    rc, text = ops.remove_tests(inst)
    check("RealOps.remove_tests: the copied tests are deleted, a missing one is no error, tests/keep.py is untouched", rc == 0 and not any(os.path.exists(os.path.join(root, r)) for r in inst) and os.path.exists(os.path.join(root, "tests", "keep.py"))
          and ops.remove_tests(inst)[0] == 0, repr(rc))
    # the exact argv of every script call
    seen = []
    fake = RealOps("T561-2026-10-10", ["docs/patches/T561/p.patch", "docs/patches/T557/q.patch"], "2026-10-10 01:20", root=root)
    fake._run = lambda argv, timeout, env=None: seen.append((argv, timeout)) or (0, "ok")
    fake.check_conditions()
    fake.pause()
    fake.verify_paused()
    fake.run_tests(["tests/test_t561_a.py", "tests/test_t557_b.py"])
    fake.resume()
    fake.verify_resumed("2026-10-10 01:40:00")
    tail = lambda i: [os.path.basename(a) if "scripts" in a else a for a in seen[i][0][3:]]          # noqa: E731 - the script name and its arguments
    check("argv: live_window_check gets the window id, the time threshold and every patch in order", tail(0) == ["live_window_check.py", "--window", "T561-2026-10-10", "--not-before", "2026-10-10 01:20", "--patch", "docs/patches/T561/p.patch", "--patch", "docs/patches/T557/q.patch"], repr(tail(0)))
    check("argv: pause and the pause verifier", tail(1) == ["live_pause.py", "--pause"] and tail(2) == ["live_window_verify.py", "--paused"], repr((tail(1), tail(2))))
    check("argv: the one test command gets one --bundle per copied bundle", tail(3) == ["live_window_tests.py", "--bundle", "tests/test_t561_a.py", "--bundle", "tests/test_t557_b.py"], repr(tail(3)))
    check("argv: the resume and its verifier (the time of the resume as --since)", tail(4) == ["live_pause.py", "--resume"] and tail(5) == ["live_window_verify.py", "--resumed", "--since", "2026-10-10 01:40:00"], repr((tail(4), tail(5))))
    # verify_all_up reads the live_pause of ITS root: a scratch scripts/live_pause.py with 3 bots whose state is a JSON file beside it
    import json
    os.makedirs(os.path.join(root, "scripts"), exist_ok=True)
    with open(os.path.join(root, "scripts", "live_pause.py"), "w", encoding="utf-8") as f:
        f.write('import json, os\n'
                "_S = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fake_state.json')\n"
                'def _st():\n'
                '    return json.load(open(_S))\n'
                'def enabled_bots():\n'
                "    return [{'name': n} for n in _st()['bots']]\n"
                'def bot_pids(bots):\n'
                "    return _st()['pids']\n"
                'def held_by_us(bots):\n'
                "    return _st()['held']\n")

    def fake_state(**kw):
        with open(os.path.join(root, "scripts", "fake_state.json"), "w", encoding="utf-8") as f:
            json.dump(dict({"bots": ["A", "B", "C"], "pids": {"A": 1, "B": 2, "C": 3}, "held": []}, **kw), f)
    vo = RealOps("W", [], None, root=root)
    fake_state()
    check("RealOps.verify_all_up: every bot with a process and nothing held = 0 (read from the live_pause of ITS root)", vo.verify_all_up()[0] == 0)
    fake_state(pids={"A": 1, "C": 3})
    rc, text = vo.verify_all_up()
    check("RealOps.verify_all_up: a bot without a process = 1, named", rc == 1 and "B" in text, repr((rc, text)))
    fake_state(held=["C"])
    rc, text = vo.verify_all_up()
    check("RealOps.verify_all_up: a bot still held by a pause of ours = 1, named", rc == 1 and "C" in text, repr((rc, text)))
    # the window record of a scratch run is the scratch record, never the repository's
    sp = os.path.join(root, "scratch_window_state.json")
    so = RealOps("WIN-S", [], None, root=root, state_path=sp)
    so.state_start()
    so.state_set(step="x", sha0="abc")
    so.state_finish("blocked", "n")
    import window_state as _WS
    rec_s = _WS.load(sp)
    check("RealOps(state_path=...): start, set and finish write the scratch record (and only it)", rec_s and rec_s["window"] == "WIN-S" and rec_s["sha0"] == "abc" and rec_s["status"] == "blocked", repr(rec_s))
    check("argv: every script runs under -X utf8 with a long timeout where it waits for bots (pause 900 s, tests 1500 s, resume 2700 s)", all(a[0][1:3] == ["-X", "utf8"] for a in seen) and seen[1][1] == 900.0 and seen[3][1] == 1500.0 and seen[4][1] == 2700.0, repr([s[1] for s in seen]))
    shutil.rmtree(root, onerror=_rm_readonly)
    check("the scratch repository is really gone (git's read-only object files used to make rmtree fail silently: 97 leftovers in one night)", not os.path.exists(root), root)


def _rm_readonly(func, path, _exc) -> None:
    """shutil.rmtree onerror: git writes its objects read-only, and on Windows removing one raises PermissionError; make it writable and retry."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _apply_crash_selftest(check) -> None:
    """RealOps.apply_all when something CRASHES (not fails) after the first patch is in: the first is undone, the answer is a failure, nothing stays applied (a multi-patch window)."""
    from gitenv import clean_env
    root = tempfile.mkdtemp(prefix="wrun_crash_")
    env = clean_env()

    def git(*a, out=None):
        subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "user.name=t", "-c", "user.email=t@t"] + list(a), cwd=root, env=env, check=True, stdout=out or subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "".join("line %d\n" % i for i in range(1, 21))
    os.makedirs(os.path.join(root, "python_bridge", "live"))
    os.makedirs(os.path.join(root, "docs", "patches", "TA1"))
    with open(os.path.join(root, DRIVER), "w", encoding="utf-8", newline="") as f:
        f.write(base)
    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    with open(os.path.join(root, DRIVER), "w", encoding="utf-8", newline="") as f:
        f.write(base.replace("line 3\n", "line three A\n"))
    with open(os.path.join(root, "docs", "patches", "TA1", "a.patch"), "wb") as f:
        git("diff", "--", DRIVER, out=f)
    git("checkout", "--", DRIVER)
    ops = RealOps("W", ["docs/patches/TA1/a.patch", "docs/patches/TA1/b.patch"], None, root=root)
    real_git, seen = ops._git, []

    def flaky(args, timeout=120.0):
        seen.append(list(args))
        if "--check" in args and len([a for a in seen if a[:1] == ["apply"] and "--check" in a]) == 2:           # the check of the SECOND patch crashes (the undo that follows must not)
            raise OSError("git vanished")
        return real_git(args, timeout)
    ops._git = flaky
    sha0 = ops.sha()
    rc, text, applied = ops.apply_all()
    check("RealOps.apply_all: a CRASH after the first patch is in undoes it - rc 99, nothing applied, the driver is byte for byte sha0, the exception is named", rc == 99 and applied == [] and ops.sha() == sha0 and "OSError" in text, repr((rc, text, applied)))
    shutil.rmtree(root, onerror=_rm_readonly)


def self_test() -> int:
    bad = []

    def check(name, ok, detail=""):
        if not ok:
            bad.append("%s %s" % (name, detail))

    _real_ops_selftest(check)

    def go(**kw):
        ops = FakeOps(**kw)
        out = run_window(ops, "W1", say=lambda m: None, resume_poll_s=0.0, resume_wait_s=800.0)
        return out, ops

    def seq(ops, *names):
        """True when every named call happened and their FIRST occurrences are in the given order."""
        idx = [ops.calls.index(n) if n in ops.calls else -1 for n in names]
        return all(i >= 0 for i in idx) and idx == sorted(idx)

    out, ops = go()
    check("happy path: READY, exit 0, the record says ready_to_commit with sha0, sha1 and the resume time, no alert",
          out == READY and EXIT[out] == 0 and ops.state.get("step") == READY and ops.state.get("sha0") == "sha0x" and ops.state.get("sha1") == "sha1x" and ops.state.get("t_resume") == "2026-10-10 01:40:00" and not ops.alerts,
          repr((out, ops.state, ops.alerts)))
    check("happy path: the runbook's order (conditions, start, pause, verify, apply, bundles, tests, resume, verify); the bots are paused once and resumed once; the patch stays",
          seq(ops, "check", "state_start", "pause", "verify_paused", "apply", "install", "tests", "resume", "verify_resumed") and ops.calls.count("pause") == 1 and ops.calls.count("resume") == 1 and ops.patched, repr(ops.calls))
    out, ops = go(fail="verify_resumed", fail_nth=1)
    check("a late heartbeat: the first poll fails, the second passes - READY after one sleep, no rollback", out == READY and ops.calls.count("verify_resumed") == 2 and "sleep" in ops.calls and ops.calls.count("pause") == 1, repr((out, ops.calls)))
    out, ops = go(fail="check")
    check("conditions not met: NOT_STARTED, exit 4, NOTHING touched (no record, no pause, no apply)", out == NOT_STARTED and EXIT[out] == 4 and ops.calls == ["check"], repr(ops.calls))
    out, ops = go(fail="state_start")
    check("a window already in flight or ended (the record refuses): NOT_STARTED, nothing paused", out == NOT_STARTED and "pause" not in ops.calls, repr(ops.calls))
    out, ops = go(fail="sha")
    check("a driver that cannot be read: BLOCKED before anything is paused, recorded", out == BLOCKED and "pause" not in ops.calls and ops.state.get("status") == BLOCKED, repr((out, ops.calls)))
    out, ops = go(fail="pause")
    check("the pause fails: no apply, what it stopped is resumed and 'all bots have a process' is the check (NOT the strict resume verifier), BLOCKED with a warning",
          out == BLOCKED and "apply" not in ops.calls and seq(ops, "pause", "resume", "verify_all_up") and "verify_resumed" not in ops.calls and ops.alerts and ops.alerts[0][0] == "warn", repr((out, ops.calls, ops.alerts)))
    out, ops = go(fails={"pause": None, "resume": None})
    check("the pause fails and the resume says 'nothing to resume': the bots were never stopped - still checked as 'all up' and the outcome is the pause's warning, not a crit", out == BLOCKED and ops.alerts and ops.alerts[0][0] == "warn" and "verify_all_up" in ops.calls, repr((out, ops.calls, ops.alerts)))
    out, ops = go(fails={"pause": None, "verify_all_up": 1})
    check("the pause fails and the bots need a second look to be all up: polled once more after a sleep, the outcome is the pause's warning", out == BLOCKED and ops.calls.count("verify_all_up") == 2 and "sleep" in ops.calls and ops.alerts and ops.alerts[0][0] == "warn", repr((out, ops.calls, ops.alerts)))
    out, ops = go(fails={"pause": None, "verify_all_up": None})
    check("the pause fails and a bot is still down afterwards: BLOCKED with a CRIT", out == BLOCKED and ops.alerts and ops.alerts[-1][0] == "crit" and ops.calls.count("verify_all_up") >= 2, repr((out, ops.calls, ops.alerts)))
    out, ops = go(fail="verify_paused")
    check("the pause is not confirmed by the verifier: no apply, bots resumed and checked as all up, BLOCKED", out == BLOCKED and "apply" not in ops.calls and seq(ops, "verify_paused", "resume", "verify_all_up"), repr(ops.calls))
    out, ops = go(fail="apply")
    check("the patch does not apply: no bundle, no tests, bots resumed (all bots were paused: the all-up check after it), BLOCKED", out == BLOCKED and "install" not in ops.calls and "tests" not in ops.calls and seq(ops, "apply", "resume", "verify_all_up") and not ops.patched, repr(ops.calls))
    out, ops = go(fail="tests")
    check("tests red: files restored (apply -R, delete, git rm --cached) BEFORE the resume, bots resumed once and never paused twice, ROLLED_BACK, exit 2, a warning",
          out == ROLLED_BACK and EXIT[out] == 2 and seq(ops, "tests", "apply_reverse", "remove_tests", "unstage", "resume", "verify_resumed") and ops.calls.count("pause") == 1 and ops.calls.count("resume") == 1 and not ops.patched
          and ops.alerts and ops.alerts[0][0] == "warn", repr((out, ops.calls, ops.alerts)))
    out, ops = go(sha_mismatch_at=3)
    check("the driver changed after the apply (another session): rollback BEFORE the resume, ROLLED_BACK", out == ROLLED_BACK and seq(ops, "tests", "apply_reverse", "resume") and ops.calls.count("pause") == 1, repr((out, ops.calls)))
    out, ops = go(installed=())
    check("no test bundle at all: nothing to verify the patch with - rolled back before the resume", out == ROLLED_BACK and "tests" not in ops.calls and seq(ops, "install", "apply_reverse", "resume"), repr((out, ops.calls)))
    out, ops = go(fail="resume", fail_nth=1)
    check("the first resume returns non-zero: the bots are PAUSED FIRST, the file restored, resumed again and verified - ROLLED_BACK, two pauses and two resumes",
          out == ROLLED_BACK and ops.calls.count("pause") == 2 and ops.calls.count("resume") == 2 and not ops.patched
          and ops.calls.index("resume") < max(i for i, c in enumerate(ops.calls) if c == "pause") < ops.calls.index("apply_reverse") < ops.calls.index("unstage") < max(i for i, c in enumerate(ops.calls) if c == "resume"), repr((out, ops.calls)))
    out, ops = go(fail="verify_resumed")
    check("the resume verifier never passes, not even after the rollback: BLOCKED, exit 3, a CRIT (a human is needed), two pauses", out == BLOCKED and EXIT[out] == 3 and ops.alerts and ops.alerts[-1][0] == "crit" and ops.calls.count("pause") == 2, repr((out, ops.calls, ops.alerts)))
    out, ops = go(fail="verify_resumed", fail_nth=None, tests_ok=False)
    check("tests red AND the bots do not verify after the restore: BLOCKED with a CRIT", out == BLOCKED and ops.alerts and ops.alerts[-1][0] == "crit", repr((out, ops.alerts)))
    out, ops = go(fail="apply_reverse", tests_ok=False)
    check("the restore fails (apply -R non-zero): BLOCKED with a CRIT, and the script does NOT resume (the dead-man does, on the file that is there)", out == BLOCKED and ops.alerts and ops.alerts[-1][0] == "crit" and "resume" not in ops.calls, repr((out, ops.calls, ops.alerts)))
    out, ops = go(tests_ok=False, reverse_partial=True)
    check("apply -R returns non-zero although the driver is back (a multi-patch window: another file may not be): BLOCKED with a CRIT, no resume by the script", out == BLOCKED and ops.alerts and ops.alerts[-1][0] == "crit" and "resume" not in ops.calls, repr((out, ops.calls, ops.alerts)))
    out, ops = go(tests_ok=False, restored_sha="NOT-SHA0")
    check("the restore does not give back sha0: BLOCKED, CRIT, no resume by the script", out == BLOCKED and ops.alerts and ops.alerts[-1][0] == "crit" and "resume" not in ops.calls, repr((out, ops.calls, ops.alerts)))
    out, ops = go(fails={"resume": 1, "pause": 2})
    check("the first resume fails AND the pause before the rollback fails: the file is restored ANYWAY (any future restart must run the old code), what the pause stopped is resumed as it is, BLOCKED with a CRIT that says a human must restart bots",
          out == BLOCKED and ops.calls.count("pause") == 2 and "apply_reverse" in ops.calls and ops.calls.count("resume") == 2 and ops.calls.index("apply_reverse") < max(i for i, c in enumerate(ops.calls) if c == "resume")
          and not ops.patched and ops.alerts and ops.alerts[-1][0] == "crit" and "по одному" in ops.state.get("note", ""), repr((out, ops.calls, ops.alerts, ops.state)))
    out, ops = go(fails={"resume": 1, "verify_paused": 2})
    check("the pause before the rollback is not confirmed: the file is restored anyway, BLOCKED, CRIT", out == BLOCKED and "apply_reverse" in ops.calls and not ops.patched and ops.alerts and ops.alerts[-1][0] == "crit", repr((out, ops.calls)))
    out, ops = go(fails={"resume": 1, "pause": 2}, restored_sha="NOT-SHA0")
    check("the pause before the rollback fails AND the restore does not give back sha0: BLOCKED with the restore-failed CRIT, no resume after it", out == BLOCKED and ops.calls.count("resume") == 1 and ops.alerts and "sha0" in ops.alerts[-1][1], repr((out, ops.calls, ops.alerts)))

    class Exploding(FakeOps):
        def run_tests(self, installed):
            self._go("tests")
            raise OSError("pytest vanished")
    ex = Exploding()
    out = run_window(ex, "W1", say=lambda m: None, resume_poll_s=0.0, resume_wait_s=800.0)
    check("an operation that raises is a failed step, not a crash: rolled back", out == ROLLED_BACK and seq(ex, "tests", "apply_reverse", "resume"), repr((out, ex.calls)))
    out, ops = go()
    check("every step writes the window record, and the script itself never writes the final status of a READY window (the session finishes it after the commit)", ops.calls.count("state_set") >= 8 and ops.calls.count("state_finish") == 0, repr(ops.calls.count("state_set")))
    check("EXIT: the four outcomes have four distinct exit codes and a usage error is a fifth one, never 2 (ROLLED_BACK)", sorted(EXIT.values()) == [0, 2, 3, 4] and USAGE_EXIT == 5 and USAGE_EXIT not in EXIT.values())
    # S2: an abort says nothing was applied (the runbook lets the session retry under a new window id)
    out, ops = go(fail="pause")
    check("a pause that failed before anything was applied: the note starts with 'файлы не тронуты' (the retry rule reads it)", out == BLOCKED and ops.state.get("note", "").startswith("файлы не тронуты"), repr(ops.state))
    out, ops = go(fail="apply")
    check("a patch that did not apply: the same note", ops.state.get("note", "").startswith("файлы не тронуты"), repr(ops.state))
    out, ops = go(fail="tests")
    check("a ROLLED BACK window never says 'файлы не тронуты' (the patch was applied: the operator decides about a second try)", out == ROLLED_BACK and "файлы не тронуты" not in ops.state.get("note", ""), repr(ops.state))
    out, ops = go(fails={"pause": None, "verify_all_up": None})
    check("an abort that left a bot down: the CRIT still says nothing was applied AND that a bot is not up", "файлы не тронуты" in ops.state.get("note", "") and "НО не все боты" in ops.state.get("note", ""), repr(ops.state))
    # D2: the full output of a failed step goes to a file; the log keeps the summary
    dd = tempfile.mkdtemp(prefix="wrun_dump_")
    lines = []
    lg = Logger(dump_dir=dd, out=lines.append)
    call(lg, "проверка подъёма", lambda: (1, "FAM_A: FROZEN=preflight_A4\n" * 40))
    call(lg, "всё хорошо", lambda: (0, "ok"))
    files = os.listdir(dd)
    check("Logger.dump: a failed step's FULL output is in a file named after the step, the log line points to it and keeps the last 240 characters; a step that passed writes nothing",
          len(files) == 1 and "проверка_подъёма" in files[0] and open(os.path.join(dd, files[0]), encoding="utf-8").read().count("FROZEN") == 40 and "полный вывод" in lines[0] and "всё хорошо: rc 0 - ok" in lines[1] and "полный вывод" not in lines[1], repr((files, lines)))
    shutil.rmtree(dd, ignore_errors=True)
    # D3: a usage error is exit 5, and the marker is dropped on every end
    import contextlib
    import io
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            main(["--bogus"])
        check("a usage error exits", False)
    except SystemExit as e:
        check("main: a usage error exits with 5, not 2 (2 is ROLLED_BACK)", e.code == USAGE_EXIT, repr(e.code))
    dropped = []
    saved_d = sys.modules.get("detach_run")
    sys.modules["detach_run"] = types.SimpleNamespace(drop_marker=lambda name, why: dropped.append((name, why)))
    try:
        drop_own_marker("window_run", BLOCKED)
        check("drop_own_marker: the marker of this run is dropped with the outcome as the reason", dropped == [("window_run", "window_run ended: blocked")], repr(dropped))
        sys.modules["detach_run"] = types.SimpleNamespace(drop_marker=lambda name, why: (_ for _ in ()).throw(OSError("busy")))
        drop_own_marker("window_run", READY)
        check("drop_own_marker: a failure to drop it never changes the outcome", True)
    finally:
        if saved_d is None:
            sys.modules.pop("detach_run", None)
        else:
            sys.modules["detach_run"] = saved_d
    # S7: an exception between two patches undoes the one already applied (RealOps on a scratch repository)
    _apply_crash_selftest(check)
    check("plan_text names the window, the patches and the exit codes", "W1" in plan_text("W1", ["a.patch", "b.patch"], "x") and "a.patch, b.patch" in plan_text("W1", ["a.patch", "b.patch"], "x") and "выход 0 готово" in plan_text("W1", ["a"], None))
    print("self-test window_run: " + ("OK" if not bad else "FAILED"))
    for x in bad:
        print("  - " + x)
    return 0 if not bad else 1


class Logger:
    """say(): a timestamped line on stdout (the detach wrapper redirects it to logs/window_run.log); say.dump(label, text): the FULL output of a failed step in logs/window_run_dumps/ (the log keeps the last 240
    characters only: a failed resume verifier's per-bot reasons and a red test's report would otherwise be lost, and after the rollback the restart overwrites their meaning in the bots' own logs)."""

    def __init__(self, dump_dir: str = DUMP_DIR, out=print):
        self.dump_dir, self.out = dump_dir, out

    def __call__(self, msg: str) -> None:
        self.out("%s  %s" % (time.strftime("%H:%M:%S"), msg))

    def dump(self, label: str, text: str) -> str:
        try:
            os.makedirs(self.dump_dir, exist_ok=True)
            slug = re.sub(r"[^0-9A-Za-zА-Яа-яЁё]+", "_", label).strip("_")[:40] or "step"
            path = os.path.join(self.dump_dir, "%s_%s.txt" % (time.strftime("%H%M%S"), slug))
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            return os.path.relpath(path, ROOT)
        except OSError as e:
            return "не записан (%s)" % e


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        """A usage error is exit 5, NEVER 2 (2 is ROLLED_BACK: a wrapper or a session reading the code would take a typo for a rollback)."""
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        sys.exit(USAGE_EXIT)


def drop_own_marker(name: str, outcome: str) -> None:
    """detach_run's wrapper removes the marker only on exit 0; after exit 2, 3 or 4 it would stay for hours and `detach_run.py --relaunch-markers` (boot_recovery after a reboot) would launch the window again, with
    --go. The record would refuse a second window of the same id, but a marker that outlives a failed run is wrong in itself: the run is over."""
    try:
        import detach_run as D                                            # noqa: PLC0415
        D.drop_marker(name, "window_run ended: %s" % outcome)
    except Exception:                                                     # noqa: BLE001 - never a reason to change the exit code
        pass


def main(argv=None) -> int:
    ap = _Parser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--window", help="the window id, e.g. T561-2026-10-10")
    ap.add_argument("--marker", default="window_run", help="the detach_run name of this run (its marker is dropped on every end)")
    ap.add_argument("--patch", action="append", default=[], help="a patch to apply, in order (repeatable)")
    ap.add_argument("--not-before", default=None, help='local time "YYYY-MM-DD HH:MM" (passed to live_window_check)')
    ap.add_argument("--go", action="store_true", help="really run the window (pauses the live bots and edits live code); without it only the plan is printed")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.window or not a.patch:
        ap.error("--window and at least one --patch are required")
    if not a.go:
        print(plan_text(a.window, a.patch, a.not_before))
        return 0

    say = Logger(out=lambda m: print(m, flush=True))
    outcome = run_window(RealOps(a.window, a.patch, a.not_before), a.window, say)
    drop_own_marker(a.marker, outcome)
    return EXIT[outcome]


if __name__ == "__main__":
    sys.exit(main())
