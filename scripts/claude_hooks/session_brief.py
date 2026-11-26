# -*- coding: utf-8 -*-
"""SessionStart hook: the briefing arrives whether or not anyone remembers it.

WHY THIS IS A HOOK AND NOT A LINE IN CLAUDE.md. The line already existed:
"before running anything, run scripts/session_start.py". It is obeyed when the
session begins with a calm question and skipped when it begins with "запусти
кампанию" - which is exactly the session where knowing what is already running
matters. The same failure has a measured precedent: the session-start protocol
was silently broken for about a week in August 2026 because STATE.md had grown
past readable size, and nothing announced it. A document cannot enforce its own
reading; a hook can.

What it prints, in order:
  1. the harness banner - which guards are armed in THIS repo and what they
     refuse. An agent that meets a refusal without having been told the guard
     exists spends its next three turns debugging the harness instead of the
     work;
  2. scripts/session_start.py verbatim - HEAD, open tasks, what is running
     with its CPU/wall and log freshness, the queue, health. Right after its
     header (and after a repo-config repair notice, when there is one) a line
     says what happened to the duty-session record (logs/duty_session.json,
     T-228), and since T-472 a change of owner or a refused takeover is a line
     starting with "!!!".

Cost: about 11 s and 10 KB of context per session start, most of it the open
task list and the preflight sweep. That is the same 10 KB the session would
have spent running the script by hand, minus the chance of not running it.

    python -X utf8 scripts/claude_hooks/session_brief.py --self-test
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _hookio import PROCEED, ROOT, guarded, read_event, say   # noqa: E402

# Ревью 31.08 (п.3.3): 150 с при преflight ~116 с - впритык, и на занятой
# машине канал вырождался в баннер с одной строкой. Дважды за сутки брифинг
# обрывался, а он - единственный человекочитаемый вход в состояние машины.
# Двойная починка: медленная половина (preflight) в хуке больше НЕ гоняется
# вовсе (см. briefing ниже), а запас всё равно поднят - на случай, когда
# и быстрая половина делит машину с четырьмя кампаниями.
TIMEOUT_S = 170

# T-472, operator 26.09: a run that knows it is not the duty session says so
# with this variable, and its id never reaches the recorder. Any helper that
# starts `claude -p` in the main tree is meant to set it (no launcher inside
# this repository does: the only `claude -p` it starts is boot_recovery's
# resume of the duty session itself, which must NOT set it). A Desktop chat
# cannot set it - it inherits the app's environment - and all 16 displacements
# of the duty record 06.09-26.09 came from Desktop chats; those are stopped by
# the recorder's own rule, session_start.duty_decision().
NOT_DUTY_ENV = "NEVOD_NOT_DUTY"

BANNER = """\
=== ОБВЯЗКА CLAUDE CODE В ЭТОМ РЕПОЗИТОРИИ (armed hooks) ===
Три проверки работают САМИ, без твоего участия. Они не сюрприз и не поломка:

  1. ASCII-математика в чате (Stop-хук). Твоё сообщение сканируется на
     не-ASCII матзнаки вплотную к цифре (минус U+2212, знак умножения,
     "примерно", неравенства). Найдено -> ответ ОТКЛОНЁН, ты переписываешь
     до того, как это увидит оператор. Правило: CLAUDE.md. Клапан: строка
     `ascii:ok` в самом сообщении.
  2. Правка живого кода (PreToolUse на Edit/Write). Запись в python_bridge/**
     запрещена, пока на машине есть живые воркеры или драйверы: дочерние
     процессы пула на Windows переимпортируют модуль на лету. Клапан:
     файл .claude/ALLOW_LIVE_EDIT (создавать осознанно и говорить об этом).
  3. Этот брифинг (SessionStart). Он же ведёт запись дежурной сессии
     (logs/duty_session.json, её поднимает boot_recovery после блэкаута):
     живую чужую запись не забирает, смену владельца печатает строкой "!!!".
     Помощник, запускающий здесь claude -p, ставит NEVOD_NOT_DUTY=1.

Субагенты (у них СВОЙ контекст, лабораторный не тратится):
  core-digger    - можно engine/, CORE_LOG, ENGINE_PARITY; отдаёт вывод
  log-forensics  - agent-log в UTF-16, нарезка окна, таймлайн событий
Навыки: /lab-run (мини-прогон перед длинным), /lab-finding, /lab-task
Полное описание: docs/CLAUDE_HARNESS.md
"""


def not_duty(env) -> bool:
    """NEVOD_NOT_DUTY is set to anything but empty / 0 / false / no / off."""
    return str(env.get(NOT_DUTY_ENV) or "").strip().lower() not in (
        "", "0", "false", "no", "off")


def briefing_argv(event: dict | None, env, extra: tuple | list = (),
                  script: str | None = None) -> tuple[list[str], str, str]:
    """(argv, stdin payload, note) - what the hook hands to session_start.py.

    Kept apart from the subprocess so that the self-test and the guard tests
    check the SAME decision the hook takes, not a copy of it. `script` replaces
    session_start.py (see briefing); `extra` goes in before --skip-health."""
    argv = [sys.executable, "-X", "utf8",
            script or os.path.join(ROOT, "scripts", "session_start.py")]
    ev = dict(event or {})
    note = ""
    # T-228: the hook payload is the ONLY place session_id exists, and it dies
    # with this process. It is piped to session_start.py, which writes
    # logs/duty_session.json - the file boot_recovery.ps1 reads to resume THIS
    # session after a blackout (`claude -p ... --resume <id>`). Without this
    # hand-off nothing on the machine knows the session it is meant to revive.
    if ev.get("session_id"):
        if not_duty(env):
            note = (f"[hook] {NOT_DUTY_ENV}=1: сессия не дежурная, "
                    f"logs/duty_session.json не тронут.")
        else:
            # The payload does not say whether anyone is at the session; the
            # environment does, and a headless run never takes the record
            # (T-472). Both variables are what the CLI hands its hooks -
            # measured 26.09, see session_start.is_headless for which one lies.
            ev.setdefault("entrypoint", str(env.get("CLAUDE_CODE_ENTRYPOINT") or ""))
            ev.setdefault("attended", str(env.get("CLAUDE_CODE_SESSION_ATTENDED") or ""))
            argv += ["--record-session", "-"]
    argv += list(extra)
    # МЕДЛЕННАЯ ПОЛОВИНА В ХУКЕ НЕ ГОНЯЕТСЯ НИКОГДА (ревью 31.08, п.3.3).
    # Раньше --skip-health стоял только на компакте, и полный брифинг со
    # встроенным preflight (~116 с из 150) дважды за сутки не влезал в
    # таймаут - сессия начиналась с "не уложился" вместо состояния машины.
    # Здоровье теперь проверяют те, кому положено: health_sweep каждые 20
    # минут сам (и с 31.08 он же читает красноту тестов), preflight - на
    # каждом коммите. Брифингу остаётся его настоящая работа: git, задачи,
    # процессы, очередь, выводы - это укладывается в десятки секунд.
    argv.append("--skip-health")
    return argv, json.dumps(ev, ensure_ascii=False), note


def briefing(source: str, event: dict | None = None, script: str | None = None,
             env=None, extra: tuple | list = ()) -> tuple[bool, str]:
    """(ok, text). Never raises: a briefing that fails must not eat the session. `script` replaces session_start.py - the
    self-test passes a stub, so the REAL briefing (git in the live tree, an attach to the running MT5 terminals) never runs in a
    test (cloud audit of the self-tests, 29.09, row 4). `env` is the environment the duty-record decision reads (default: the
    process's own); `extra` is more argv for the script."""
    note = ""
    try:
        argv, payload, note = briefing_argv(
            event, os.environ if env is None else env, extra, script)
        p = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                           input=payload,
                           encoding="utf-8", errors="replace", timeout=TIMEOUT_S)
        ok, text = p.returncode == 0, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        ok, text = False, (f"session_start.py не уложился в {TIMEOUT_S} с. "
                           f"Запусти вручную: python -X utf8 scripts/session_start.py")
    except Exception as exc:                                    # noqa: BLE001
        ok, text = False, f"session_start.py не запустился: {exc!r}"
    return ok, (text.rstrip() + "\n" + note) if note else text


def body() -> int:
    ev = read_event()
    source = str(ev.get("source") or "startup")
    say(BANNER)
    ok, text = briefing(source, ev)
    say(text.strip())
    if not ev.get("session_id"):
        # Молчать тут нельзя: без id дежурная сессия не поднимется после
        # блэкаута, а узнать об этом на следующем блэкауте - поздно (T-228).
        say("[hook] в нагрузке SessionStart нет session_id - "
            "logs/duty_session.json не обновлён, подъём сессии после "
            "перезагрузки работать не будет.")
    if not ok:
        say("[hook] брифинг вернул ошибку - смотри текст выше, "
            "состояние машины НЕ подтверждено.")
    return PROCEED


def _duty_rule_selftest() -> list[str]:
    """T-472 on a throwaway tree: the hook's hand-off and every row of the
    recorder's rule, on real files. Returns the failures; empty means clean."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import session_start as ss                                  # noqa: E402

    bad: list[str] = []

    def want(cond: bool, what: str) -> None:
        if not cond:
            bad.append(what)

    # the hook: the opt-out keeps the id away, the run's kind travels with it
    argv, _, note = briefing_argv({"session_id": "x"}, {NOT_DUTY_ENV: "1"})
    want("--record-session" not in argv and NOT_DUTY_ENV in note,
         "NEVOD_NOT_DUTY=1, а id всё равно ушёл регистратору")
    argv, payload, note = briefing_argv(
        {"session_id": "x"}, {NOT_DUTY_ENV: "0", "CLAUDE_CODE_ENTRYPOINT": "sdk-cli",
                              "CLAUDE_CODE_SESSION_ATTENDED": "0"})
    sent = json.loads(payload)
    want("--record-session" in argv and not note
         and sent.get("entrypoint") == "sdk-cli" and sent.get("attended") == "0",
         "NEVOD_NOT_DUTY=0 понят как отказ, или метки запуска не доехали")

    with tempfile.TemporaryDirectory(prefix="brief_rule_") as tmp:
        def transcript(name: str) -> str:
            p = os.path.join(tmp, name + ".jsonl")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"cwd": tmp}) + "\n")
            return p

        def start(sid: str, tp: str, entry: str = "claude-desktop",
                  source: str = "startup", attended: str = "1") -> dict:
            return ss.record_duty_session(
                {"session_id": sid, "transcript_path": tp, "cwd": tmp,
                 "source": source, "entrypoint": entry, "attended": attended},
                root=tmp)

        def owner():
            rec, _state = ss._read_duty(os.path.join(tmp, ss.DUTY_FILE))
            return (rec or {}).get("session_id")

        duty_t, side_t = transcript("duty"), transcript("side")
        duty, side, bot = "selftest-duty-0001", "selftest-side-0002", "selftest-bot-0003"

        r = start(bot, side_t, entry="sdk-cli")
        want(r["action"] == "headless-none" and owner() is None,
             "безголовый запуск завёл запись дежурной")
        r = start(duty, duty_t)
        want(r["action"] == "first" and owner() == duty, "первая запись не легла")
        r = start(duty, duty_t, entry="sdk-cli", source="resume", attended="0")
        want(r["action"] == "refresh" and "!!!" not in r["line"],
             "подъём своей сессии после бута не прошёл тихим обновлением")
        r = start(side, side_t)
        want(r["action"] == "blocked" and owner() == duty
             and r["line"].startswith("!!!") and f"--claim-duty {side}" in r["line"],
             "живая дежурная отдала запись, или отказ не громкий / без команды")
        # The 26.09 incident itself: the duty session had been silent 127 min
        # when a side chat started in the main tree. A window in minutes lets
        # exactly this through.
        quiet = time.time() - 127 * 60
        os.utime(duty_t, (quiet, quiet))
        r = start(side, side_t)
        want(r["action"] == "blocked" and owner() == duty,
             "случай 26.09 (дежурная молчала 127 мин) снова отдал запись")
        stale = time.time() - (ss.DUTY_SILENCE_H + 1) * 3600
        os.utime(duty_t, (stale, stale))
        r = start(bot, side_t, entry="sdk-cli")
        want(r["action"] == "headless-kept" and owner() == duty,
             "безголовый запуск забрал запись, пусть и молчащую")
        # measured 26.09: `claude -p` spawned from a Desktop session inherits
        # claude-desktop, and only ATTENDED=0 gives it away
        r = start(bot, side_t, entry="claude-desktop", attended="0")
        want(r["action"] == "headless-kept" and owner() == duty,
             "claude -p из Desktop-сессии (метка claude-desktop, ATTENDED=0) забрал запись")
        r = start(side, side_t)
        want(r["action"] == "takeover" and owner() == side
             and f"{duty} -> {side}" in r["line"] and f"--claim-duty {duty}" in r["line"],
             "после суток молчания запись не перешла, или без строки old -> new")
        r = ss.claim_duty_session(duty, root=tmp)
        want(r["action"] == "claim" and owner() == duty and f"{side} -> {duty}" in r["line"],
             "передача командой не вернула запись прежней дежурной")
        r = ss.claim_duty_session("selftest-ghost-0004", root=tmp)
        want(r["action"] == "refused" and owner() == duty,
             "передача сессии без транскрипта не отклонена")
        with open(os.path.join(tmp, ss.DUTY_LOG), encoding="utf-8") as fh:
            actions = [json.loads(ln)["action"] for ln in fh if ln.strip()]
        want(actions == ["headless-none", "first", "blocked", "blocked",
                         "headless-kept", "headless-kept", "takeover", "claim"],
             f"журнал дежурной не тот: {actions}")
    return bad


# The stand-in for session_start.py in the end-to-end leg: the REAL recorder behind the hook's REAL command line, minus the
# briefing sections (they read the live tree and attach to the running MT5 terminals - T-492 row 4, so the real
# session_start.py never runs in a test). It honours the same flags the hook passes, and refuses to write without
# --duty-root, so a hook that loses a flag fails the leg and nothing here can reach the real record.
_RECORDER_STUB = '''\
import sys
sys.path.insert(0, %(scripts)r)
import session_start as ss
a = sys.argv[1:]
print("ГДЕ МЫ")
print("ЧТО ОТКРЫТО")
print("ЧТО ЧИТАТЬ ДАЛЬШЕ")
if "--record-session" not in a:
    print("STUB: хук не передал --record-session")
elif "--duty-root" not in a:
    print("STUB: нет --duty-root, писать некуда")
else:
    res = ss.record_duty_session(ss._payload_from(a[a.index("--record-session") + 1]),
                                 root=a[a.index("--duty-root") + 1])
    print(res["line"] if res else "STUB: id сессии в нагрузке не пришёл")
'''


def _read_bytes(path: str) -> bytes | None:
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def _put_back(path: str, data: bytes | None) -> None:
    """Undo a self-test write that reached the REAL record - loudly, never quietly."""
    if data is None:
        os.remove(path)
    else:
        with open(path, "wb") as fh:
            fh.write(data)


def _hook_end_to_end_selftest() -> list[str]:
    """T-472 through the whole hook path: the hook's argv and stdin payload, a
    real child process, the REAL recorder on an ISOLATED duty root. It is the
    judged mini-run of the change: the one line that can only appear if the
    change fired - "old -> new" - must show up in the briefing text. Returns
    the failures; empty means clean."""
    bad: list[str] = []
    real = os.path.join(ROOT, "logs", "duty_session.json")
    before = _read_bytes(real)
    old, new = "selftest-old-0005", "selftest-new-0006"
    with tempfile.TemporaryDirectory(prefix="brief_duty_") as tmp:
        stale_t = os.path.join(tmp, "old.jsonl")
        with open(stale_t, "w", encoding="utf-8") as fh:
            fh.write("{}\n")
        stale = time.time() - 48 * 3600
        os.utime(stale_t, (stale, stale))
        rec_path = os.path.join(tmp, "logs", "duty_session.json")
        os.makedirs(os.path.dirname(rec_path))
        with open(rec_path, "w", encoding="utf-8") as fh:
            json.dump({"session_id": old, "transcript_path": stale_t, "cwd": tmp}, fh)
        stub = os.path.join(tmp, "recorder_stub.py")
        with open(stub, "w", encoding="utf-8") as fh:
            fh.write(_RECORDER_STUB % {"scripts": os.path.join(ROOT, "scripts")})
        ok, text = briefing("startup",
                            {"session_id": new, "source": "startup", "cwd": tmp},
                            script=stub, env={}, extra=["--duty-root", tmp])
        with open(rec_path, encoding="utf-8") as fh:
            took = json.load(fh).get("session_id")
    # The real record may legitimately change while this runs (a session starting
    # in the main tree), so only a change that carries OUR fabricated ids is a
    # breach - and only that is put back; anything else is somebody's real write.
    after = _read_bytes(real)
    if after != before and b"selftest-" in (after or b""):
        _put_back(real, before)
        bad.append("сквозной прогон задел НАСТОЯЩУЮ запись дежурной - возвращена как была")
    if not ok or f"{old} -> {new}" not in text or took != new:
        bad.append(f"сквозь хук смена владельца не видна (код {'0' if ok else 'не 0'}, "
                   f"запись у {took!r}, строки '{old} -> {new}' в брифинге нет)")
    return bad


def self_test() -> int:
    """Prove what could be silently wrong: the banner is emitted, the briefing
    subprocess produces a briefing (not an empty string from a wrong path - the
    failure an "it ran" check would miss), and the T-472 rule holds both on its
    own and through the whole hook path."""
    assert "ALLOW_LIVE_EDIT" in BANNER, "клапан не назван в баннере"
    assert "ascii:ok" in BANNER, "клапан ASCII не назван в баннере"
    assert NOT_DUTY_ENV in BANNER, "отказ от дежурства не назван в баннере"
    # the REAL session_start.py must exist and parse; it is NOT run here: it reads the live tree and attaches to the running
    # terminals (mt5_account_probe --check) - a test must not touch the bots' terminals
    import py_compile
    real = os.path.join(ROOT, "scripts", "session_start.py")
    assert os.path.isfile(real), "session_start.py не на месте"
    with tempfile.TemporaryDirectory(prefix="brief_stub_") as tmp:
        py_compile.compile(real, cfile=os.path.join(tmp, "ss.pyc"), doraise=True)
        stub = os.path.join(tmp, "session_start.py")
        with open(stub, "w", encoding="utf-8") as f:
            f.write("print('ГДЕ МЫ')" + chr(10) + "print('ЧТО ОТКРЫТО')" + chr(10) + "print('ЧТО ЧИТАТЬ ДАЛЬШЕ')" + chr(10))
        ok, text = briefing("startup", script=stub)
    marks = [m for m in ("ГДЕ МЫ", "ЧТО ОТКРЫТО", "ЧТО ЧИТАТЬ ДАЛЬШЕ")
             if m in text]
    print(f"брифинг: код {'0' if ok else 'не 0'}, {len(text)} символов, "
          f"разделов опознано {len(marks)}/3")
    if len(marks) < 3:
        print("ОТКАЗ: это не вывод session_start.py")
        return 1
    bad = _duty_rule_selftest()
    for b in bad:
        print(f"ОТКАЗ: {b}")
    print(f"правило записи дежурной (T-472): "
          f"{'все строки держатся' if not bad else f'отказов {len(bad)}'}")
    leg = _hook_end_to_end_selftest()
    for b in leg:
        print(f"ОТКАЗ: {b}")
    if not leg:
        print("сквозь хук: молчащая чужая запись сменилась громкой строкой old -> new")
    if bad or leg:
        return 1
    print("ЧИСТО: баннер на месте, брифинг настоящий, запись дежурной под правилом.")
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(self_test())
    raise SystemExit(guarded(body))
