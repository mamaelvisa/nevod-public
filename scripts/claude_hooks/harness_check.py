# -*- coding: utf-8 -*-
"""Is the Claude Code harness ACTUALLY armed on this machine?

This is the caller the project's own rule demands: "a new check must land WITH
its caller, never on its own". The failure it exists to catch is specific and
quiet - a hook whose command string does not survive the shell. This checkout
lives under a path with spaces AND Cyrillic, `$CLAUDE_PROJECT_DIR` expands in a
POSIX shell and NOT in cmd.exe, and a hook that fails to launch is not an error
anywhere: the harness logs it and the session proceeds unguarded. Exactly the
shape of "the rule, a written check for it, and no caller" that preflight.py was
built to end.

Levels, because a pre-commit hook that takes minutes gets bypassed:
    (default)  structure, paths, self-tests, and ONE end-to-end refusal.
               About two seconds. This is what preflight runs.
    --deep     also fires the SessionStart hook end to end (~12 s, it runs the
               whole briefing including a preflight sweep).

`--deep` is opt-in for a second reason besides time, and it is load-bearing:
preflight calls this checker, session_start calls preflight, and the
SessionStart hook calls session_start. Firing that hook from the default level
would close the loop and run the briefing inside itself.

The end-to-end leg is the point. A check that only confirms the files exist
would have passed on every broken-quoting variant tried while writing this.

    python -X utf8 scripts/claude_hooks/harness_check.py [--deep]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SETTINGS = os.path.join(ROOT, ".claude", "settings.json")
PY = [sys.executable, "-X", "utf8"]

EXPECTED_EVENTS = ("SessionStart", "Stop", "PreToolUse")
AGENTS = ("core-digger", "log-forensics")
SKILLS = ("lab-run", "lab-finding", "lab-task")

# a message that must be refused, in the exact shape that reached the operator
# on 2026-08-08. Written with an escape so this file can be read on any console.
DIRTY = "−" + "2653"


class Result:
    def __init__(self) -> None:
        self.bad: list[str] = []
        self.notes: list[str] = []

    def fail(self, msg: str) -> None:
        self.bad.append(msg)
        print(f"  ОТКАЗ  {msg}")

    def ok(self, msg: str) -> None:
        print(f"  [OK ]  {msg}")

    def note(self, msg: str) -> None:
        self.notes.append(msg)
        print(f"  ...    {msg}")


def _shell() -> list[str] | None:
    """The shell the harness runs hook commands through. Git Bash here; cmd.exe
    would not expand $CLAUDE_PROJECT_DIR at all, which is precisely why this is
    checked rather than assumed.

    НЕ БЕРЁТ ПЕРВЫЙ bash С PATH (исправлено 16.08). На этой машине первым стоит
    C:\\Windows\\System32\\bash.exe - заглушка WSL, а дистрибутива нет, поэтому
    любая команда через неё падает с «подсистема Windows для Linux не имеет
    установленных дистрибутивов». Проверка объявляла Stop и PreToolUse
    неработающими, тогда как хуки РАБОТАЛИ: измерено 16.08 прямым нарушением -
    ascii_guard отклонил ответ с типографским минусом у цифры. То есть ложная
    тревога, и цена её высока вдвойне: preflight блокировал коммиты, а сторож
    выглядел мёртвым при живом стороже. Ищем настоящий POSIX-shell по известным
    местам Git Bash, и только потом падаем обратно на PATH.
    """
    for cand in (r"C:\Program Files\Git\bin\bash.exe",
                 r"C:\Program Files\Git\usr\bin\bash.exe",
                 r"C:\Program Files (x86)\Git\bin\bash.exe"):
        if os.path.isfile(cand):
            return [cand, "-c"]
    bash = shutil.which("bash")
    if bash and "System32" in bash:
        # заглушка WSL: лучше честно сказать «оболочки нет», чем объявить
        # рабочие хуки сломанными
        return None
    return [bash, "-c"] if bash else None


def _expand(cmd: str) -> str:
    return (cmd.replace("${CLAUDE_PROJECT_DIR}", ROOT)
               .replace("$CLAUDE_PROJECT_DIR", ROOT))


def _script_of(cmd: str) -> str | None:
    m = re.search(r"claude_hooks[/\\]([A-Za-z0-9_]+\.py)", cmd)
    return os.path.join(HERE, m.group(1)) if m else None


def _foreign_machine(cmd: str) -> str | None:
    """The configured interpreter, if it does not exist HERE.

    settings.json is versioned and names an absolute Windows interpreter, so a
    Linux clone (the FARMNODE, a fresh checkout) would fail every end-to-end leg
    for a reason that has nothing to do with the commit being made. This
    project already knows how false gates end - they get routed around with
    --no-verify and then protect nothing for months. So a foreign machine is a
    NOTE, and the structural checks still run.
    """
    tok = cmd.strip().split(None, 1)[0].strip('"')
    if (":" in tok or tok.startswith("/")) and not os.path.exists(tok):
        return tok
    return None


def _fire(cmd: str, event: dict, timeout: int = 60) -> tuple[int, str, str]:
    """Run the command string EXACTLY as configured, through the shell, with the
    event on stdin. Returns (code, stdout, stderr)."""
    sh = _shell()
    env = dict(os.environ, CLAUDE_PROJECT_DIR=ROOT)
    argv = (sh + [cmd]) if sh else cmd
    p = subprocess.run(argv, shell=sh is None, cwd=ROOT, env=env,
                       input=json.dumps(event), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, p.stdout or "", p.stderr or ""


def _transcript(text: str) -> str:
    """A one-turn transcript in the shape Claude Code writes."""
    fd, path = tempfile.mkstemp(suffix=".jsonl", prefix="harness_")
    os.close(fd)
    rows = [
        {"type": "user", "message": {"content": [{"type": "text", "text": "?"}]}},
        {"type": "assistant", "message": {"content": [
            {"type": "text", "text": text}]}},
    ]
    with io.open(path, "w", encoding="utf-8", newline="") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return path


def check(deep: bool = False) -> int:
    res = Result()

    print("настройки")
    if not os.path.isfile(SETTINGS):
        res.fail(f"нет {os.path.relpath(SETTINGS, ROOT)} - хуки не подключены")
        return _verdict(res)
    try:
        cfg = json.loads(io.open(SETTINGS, encoding="utf-8").read())
    except Exception as exc:                                     # noqa: BLE001
        res.fail(f"settings.json не разбирается: {exc!r}")
        return _verdict(res)
    hooks = cfg.get("hooks") or {}
    commands: dict[str, str] = {}
    for event in EXPECTED_EVENTS:
        entries = hooks.get(event) or []
        cmds = [h.get("command", "") for e in entries for h in (e.get("hooks") or [])
                if h.get("type") == "command"]
        if not cmds:
            res.fail(f"событие {event} не подключено")
            continue
        commands[event] = cmds[0]
        script = _script_of(cmds[0])
        if not script or not os.path.isfile(script):
            res.fail(f"{event}: команда не указывает на существующий скрипт "
                     f"({_expand(cmds[0])})")
        else:
            res.ok(f"{event} -> {os.path.basename(script)}")

    sh = _shell()
    if sh is None:
        res.note("bash не найден: команды проверяются системной оболочкой, "
                 "а $CLAUDE_PROJECT_DIR в cmd.exe НЕ раскрывается")
    else:
        res.ok(f"оболочка для хуков: {sh[0]}")

    foreign = next((_foreign_machine(c) for c in commands.values()
                    if _foreign_machine(c)), None)
    if foreign:
        res.note(f"интерпретатор {foreign} на этой машине отсутствует - "
                 "обвязка настроена не для неё. Сквозные проверки пропущены, "
                 "структура проверена.")
        commands = {}

    print("\nсамопроверки")
    for name in ("ascii_guard.py", "live_code_guard.py"):
        p = subprocess.run(PY + [os.path.join(HERE, name), "--self-test"],
                           cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
        (res.ok if p.returncode == 0 else res.fail)(
            f"{name} --self-test" + ("" if p.returncode == 0
                                     else f"\n{(p.stdout or '').strip()}"))

    print("\nсквозная проверка (команда как записана, через оболочку)")
    if "Stop" in commands:
        dirty = _transcript(f"итог {DIRTY} долларов")
        clean = _transcript("итог -2653 долларов")
        try:
            code, _, err = _fire(commands["Stop"],
                                 {"hook_event_name": "Stop",
                                  "transcript_path": dirty,
                                  "stop_hook_active": False}, timeout=40)
            if code == 2 and "ОТКАЗ" in err:
                res.ok("Stop: нарушение ASCII отклонено (код 2) - проводка живая")
            else:
                res.fail(f"Stop: нарушение НЕ отклонено (код {code}). "
                         f"Хук не доезжает до скрипта: {err.strip()[:200]}")
            code, _, _ = _fire(commands["Stop"],
                               {"hook_event_name": "Stop",
                                "transcript_path": clean,
                                "stop_hook_active": False}, timeout=40)
            (res.ok if code == 0 else res.fail)(
                f"Stop: чистое сообщение пропущено (код {code})")
        finally:
            for p in (dirty, clean):
                try:
                    os.unlink(p)
                # Silence is right here and only here: these are two synthetic
                # transcripts in the system temp dir whose whole life was the
                # two subprocess calls above. A failed unlink says nothing about
                # the harness, and the OS sweeps the directory anyway. Every
                # other except in this file reports.
                except OSError:                                   # review:ok
                    pass

    if "PreToolUse" in commands:
        code, out, err = _fire(commands["PreToolUse"], {
            "hook_event_name": "PreToolUse", "tool_name": "Edit",
            "tool_input": {"file_path": "docs/FINDINGS.md"}}, timeout=40)
        if code == 0 and "[hook]" not in out:
            res.ok("PreToolUse: посторонний путь пропущен (код 0)")
        else:
            res.fail(f"PreToolUse: код {code}, stdout={out.strip()[:160]} "
                     f"stderr={err.strip()[:160]}")
        code, out, err = _fire(commands["PreToolUse"], {
            "hook_event_name": "PreToolUse", "tool_name": "Edit",
            "tool_input": {"file_path": "python_bridge/orders.py"}}, timeout=40)
        if code in (0, 2) and "[hook]" not in out:
            res.ok("PreToolUse: охраняемый путь обработан без падения "
                   f"(код {code}: {'счёт идёт, правка запрещена' if code == 2 else 'машина свободна'})")
        else:
            res.fail(f"PreToolUse на python_bridge: код {code}, "
                     f"stdout={out.strip()[:160]}")

    if deep and "SessionStart" in commands:
        code, out, err = _fire(commands["SessionStart"],
                               {"hook_event_name": "SessionStart",
                                "source": "startup"}, timeout=240)
        if code == 0 and "ОБВЯЗКА CLAUDE CODE" in out and "ГДЕ МЫ" in out:
            res.ok(f"SessionStart: баннер и брифинг доставлены ({len(out)} символов)")
        else:
            res.fail(f"SessionStart: код {code}, баннер "
                     f"{'есть' if 'ОБВЯЗКА' in out else 'ОТСУТСТВУЕТ'}, "
                     f"брифинг {'есть' if 'ГДЕ МЫ' in out else 'ОТСУТСТВУЕТ'}")
    elif "SessionStart" in commands:
        res.note("SessionStart сквозно не проверен - это --deep (около 12 с)")

    print("\nсубагенты и навыки")
    for name in AGENTS:
        p = os.path.join(ROOT, ".claude", "agents", f"{name}.md")
        (res.ok if os.path.isfile(p) else res.fail)(f"агент {name}")
    for name in SKILLS:
        p = os.path.join(ROOT, ".claude", "skills", name, "SKILL.md")
        (res.ok if os.path.isfile(p) else res.fail)(f"навык {name}")

    valve = os.path.join(ROOT, ".claude", "ALLOW_LIVE_EDIT")
    if os.path.exists(valve):
        res.note("КЛАПАН ОТКРЫТ: .claude/ALLOW_LIVE_EDIT существует, правка "
                 "python_bridge при живом счёте РАЗРЕШЕНА. Удалить, когда не нужен.")
    return _verdict(res)


def _verdict(res: Result) -> int:
    print()
    if res.bad:
        print(f"ОБВЯЗКА НЕ В ПОРЯДКЕ: провалов {len(res.bad)}")
        print("Пока это так, хуки МОЛЧА не работают - ни один из них не "
              "обязан сообщать о своём отсутствии.")
        return 1
    print("ОБВЯЗКА АРМИРОВАНА." + (f" Замечаний: {len(res.notes)}." if res.notes else ""))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--deep", action="store_true",
                    help="плюс сквозной запуск SessionStart (около 12 с)")
    raise SystemExit(check(ap.parse_args().deep))
