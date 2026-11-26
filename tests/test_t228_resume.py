# -*- coding: utf-8 -*-
"""Подъём после блэкаута: маркеры отцепленных прогонов и id дежурной сессии.

ЧТО ЗДЕСЬ СТЕРЕЖЁТСЯ (T-228). Блэкаут 06.09.2026 (06:30-08:16) машина пережила
наполовину: boot_recovery поднял ботов, очередь и сторожей, а пересчёт T-169
(95 ног из 104) и пакет T-215 не поднялись НИКАК - они шли через detach_run, у
которого маркеров не было, и журнал написал «маркеров активных кампаний нет».
Сессию, которая всем этим руководит, оператор поднял руками через два часа.

Три утверждения, и каждое отвечает своему отказу:

  * маркер снимается ТОЛЬКО кодом 0. Ошибка тут молчаливая в худшем смысле:
    обёртка с `if errorlevel 1` выглядит правильной и снимает маркер на
    ОТРИЦАТЕЛЬНОМ коде - то есть ровно на аварийном выходе, который и есть
    повод для перезапуска. Поэтому проверка гоняет НАСТОЯЩУЮ обёртку тремя
    кодами: 0, 3 и -1;
  * перезапускается мёртвый и НЕ трогается живой. Проверка на синтетической
    таблице процессов: без неё «перезапустить всё» и «не перезапустить
    ничего» выглядят одинаково успешно;
  * id дежурной сессии оседает в файле. Он живёт только в нагрузке хука
    SessionStart и умирает вместе с ней - без файла команде `claude --resume`
    нечего предъявить.

Плюс сам загрузочный скрипт: он разбирается PowerShell (синтаксис) и его
побочные действия обязаны быть за воротами Invoke-Real - инвариант, на
котором держится -DryRun.
"""
import base64
import json
import os
import re
import subprocess
import sys
import time
import types

import pytest

from conftest import requires_exe, requires_windows  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import detach_run as DR        # noqa: E402
import session_start as SS     # noqa: E402

# T-087: стережёт прибор, поднимающий машину и сессию после блэкаута.
pytestmark = pytest.mark.guard

BOOT = os.path.join(ROOT, "scripts", "boot_recovery.ps1")


# --- маркеры: пишутся при пуске, снимаются ТОЛЬКО нулём ----------------------

@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    """detach_run, переселённый во временное дерево: настоящие файлы, но не
    logs/ репозитория."""
    root = tmp_path / "tree"
    wrap = root / "logs" / "detached"
    wrap.mkdir(parents=True)
    monkeypatch.setattr(DR, "ROOT", str(root))
    monkeypatch.setattr(DR, "LOG_DIR", str(root / "logs"))
    monkeypatch.setattr(DR, "WRAP_DIR", str(wrap))
    return root


def _run_wrapper(name, argv, sandbox):
    """Собрать НАСТОЯЩУЮ обёртку .cmd, положить маркер и выполнить её."""
    text = DR.wrapper_text(name, argv)
    if not text.isascii():
        pytest.skip("на этом томе нет коротких имён 8.3 - обёртка не ASCII, "
                    "и проверять в такой среде нечего (тот же случай ловит "
                    "самопроверка detach_run)")
    DR.write_marker(name, argv)
    cmd = os.path.join(DR.WRAP_DIR, name + ".cmd")
    with open(cmd, "wb") as fh:
        fh.write(text.encode("ascii"))
    subprocess.run(["cmd", "/c", cmd], capture_output=True)
    return DR.marker_path(name)


@requires_windows("ctypes.windll (detach_run.short_path)")
def test_marker_removed_only_on_zero_exit(sandbox):
    mk = _run_wrapper("ok", [sys.executable, "-c", "raise SystemExit(0)"], sandbox)
    assert not os.path.exists(mk), "штатный выход обязан снять маркер"


@requires_windows("ctypes.windll (detach_run.short_path)")
@pytest.mark.parametrize("code", [3, -1])
def test_marker_survives_failure(sandbox, code):
    """-1 здесь не для полноты: `if errorlevel 1` читается как '>= 1' и
    отправил бы отрицательный код в ветку удаления - авария выглядела бы
    штатным завершением."""
    mk = _run_wrapper("bad%d" % abs(code), [sys.executable, "-c",
                                            "raise SystemExit(%d)" % code], sandbox)
    assert os.path.exists(mk), "выход с кодом %d обязан ОСТАВИТЬ маркер" % code
    rec = json.load(open(mk, encoding="utf-8"))
    assert rec["argv"][0] == sys.executable and rec["started_at"]


def test_marker_carries_the_exact_command(sandbox):
    DR.write_marker("t169", ["python", "-X", "utf8", "scripts/t169.py", "--wf-rebase"])
    rec = DR.read_markers()[0]
    assert rec["argv"] == ["python", "-X", "utf8", "scripts/t169.py", "--wf-rebase"]
    assert rec["cwd"] == str(sandbox) and rec["task"] == DR.PREFIX + "t169"


def test_update_marker_never_resurrects_a_removed_one(sandbox):
    """Короткий прогон успевает снять маркер раньше, чем к нему доедет pid."""
    DR.write_marker("short", ["python", "x.py"])
    os.remove(DR.marker_path("short"))
    DR.update_marker("short", pid=4242)
    assert not os.path.exists(DR.marker_path("short"))


# --- перезапуск: мёртвых поднять, живых не трогать ---------------------------

def _two_markers(sandbox):
    DR.write_marker("alive", ["python", "-X", "utf8", "scripts/alive.py"])
    DR.write_marker("dead", ["python", "-X", "utf8", "scripts/dead.py"])
    # таблица процессов, в которой есть ТОЛЬКО первый
    return [DR._norm("C:/Python310/python.exe -X utf8 scripts/alive.py")]


def test_dry_lists_the_dead_and_skips_the_live(sandbox, capsys):
    table = _two_markers(sandbox)
    rc = DR.relaunch_markers(dry=True, cmdlines=table,
                             exists=lambda n: n in ("dead", "alive"))
    out = capsys.readouterr().out
    assert rc == 0
    assert "dead -> dead_r1" in out and "жив: alive" in out
    assert "dry_candidates=1" in out and "relaunched=0" in out
    # сухой прогон ничего не снимает
    assert os.path.exists(DR.marker_path("dead"))


def test_relaunch_takes_a_free_name_and_clears_the_stale_marker(sandbox, capsys):
    table = _two_markers(sandbox)
    seen = []

    def fake_launch(name, argv, origin=""):
        seen.append((name, list(argv), origin))
        DR.write_marker(name, argv, origin=origin)
        return 0

    rc = DR.relaunch_markers(cmdlines=table, exists=lambda n: n in ("dead", "alive"),
                             launcher=fake_launch)
    out = capsys.readouterr().out
    assert rc == 0 and "relaunched=1" in out
    assert seen == [("dead_r1", ["python", "-X", "utf8", "scripts/dead.py"], "dead")]
    assert not os.path.exists(DR.marker_path("dead")), \
        "старый маркер обязан уйти, иначе следующая загрузка поднимет dead_r2"
    assert os.path.exists(DR.marker_path("dead_r1"))
    assert json.load(open(DR.marker_path("dead_r1"), encoding="utf-8")
                     )["relaunched_from"] == "dead"
    assert os.path.exists(DR.marker_path("alive")), "живого не трогаем"


def test_no_process_table_means_no_relaunch(sandbox, monkeypatch, capsys):
    """Отказ прибора не повод запускать вслепую: без таблицы процессов живой и
    мёртвый неразличимы, а цена ошибки - второй писатель на каталог."""
    _two_markers(sandbox)
    monkeypatch.setattr(DR, "live_cmdlines",
                        lambda: (_ for _ in ()).throw(RuntimeError("psutil нет")))
    rc = DR.relaunch_markers(launcher=lambda *a, **k: 0)
    assert rc == 1 and "relaunched=0" in capsys.readouterr().out


@requires_windows("ctypes.windll (detach_run.short_path)")
def test_launch_writes_the_marker_before_starting_the_task(sandbox, monkeypatch,
                                                           capsys):
    """Проводка внутри launch(): маркер ложится ДО пуска и получает pid.

    Планировщик здесь подменён - настоящее задание в тесте создавать нельзя, а
    проверять надо не schtasks, а то, что маркер вообще появляется на этом
    пути: без него весь блок 2.7 boot_recovery остаётся без входных данных."""
    calls = []

    class _R:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_sch(args):
        # порядок проверяется ЗДЕСЬ: в момент создания задания маркер обязан
        # уже лежать на диске, иначе смерть машины между /create и /run
        # оставит прогон без следа.
        calls.append((list(args), os.path.exists(DR.marker_path("probe"))))
        return _R()

    monkeypatch.setattr(DR, "_sch", fake_sch)
    monkeypatch.setattr(DR, "_task_pid", lambda name, **kw: 4242)
    argv = [sys.executable, "-X", "utf8", "scripts/t228_probe.py"]
    rc = DR.launch("probe", argv)
    assert rc == 0
    rec = json.load(open(DR.marker_path("probe"), encoding="utf-8"))
    assert rec["argv"] == argv and rec["pid"] == 4242
    assert os.path.exists(os.path.join(DR.WRAP_DIR, "probe.cmd"))
    created = [was_there for args, was_there in calls if args[0] == "/create"]
    assert created == [True], "маркер обязан лечь ДО создания задания"
    assert "маркер:" in capsys.readouterr().out


def test_stop_by_hand_kills_the_marker_too(sandbox, capsys):
    """Иначе первая же загрузка отменяет осознанную остановку - тот же случай,
    что воскресил ногу GBPJPY из маркера кампании 07.08."""
    DR.write_marker("hand", ["python", "scripts/hand.py"])
    DR.drop_marker("hand", "остановка руками")
    assert not os.path.exists(DR.marker_path("hand"))
    assert "подниматься не будет" in capsys.readouterr().out


def test_free_name_grows_the_suffix():
    assert DR.free_name("t169", lambda n: False) == "t169"
    assert DR.free_name("t169", lambda n: n == "t169") == "t169_r1"
    assert DR.free_name("t169_r1", lambda n: n in ("t169", "t169_r1")) == "t169_r2"


# --- id дежурной сессии ------------------------------------------------------

def test_duty_session_written_from_hook_payload(tmp_path):
    payload = {"session_id": "3f2b-0001", "cwd": str(tmp_path),
               "source": "startup", "transcript_path": "C:/t.jsonl",
               "hook_event_name": "SessionStart"}
    res = SS.record_duty_session(payload, root=str(tmp_path))
    path = res["path"]
    rec = json.load(open(path, encoding="utf-8"))
    assert res["action"] == "first" and res["written"]
    assert path.endswith(os.path.join("logs", "duty_session.json"))
    assert rec["session_id"] == "3f2b-0001" and rec["cwd"] == str(tmp_path)
    assert rec["updated_at"][:2] == "20"


def test_duty_session_not_written_without_id(tmp_path):
    """Нагрузка без session_id - не ошибка (скрипт зовут и руками), но и файла
    быть не должно: пустой id молча сломал бы --resume на загрузке."""
    assert SS.record_duty_session({"source": "startup"}, root=str(tmp_path)) is None
    assert not os.path.exists(os.path.join(str(tmp_path), "logs", "duty_session.json"))


def test_hook_hands_the_payload_to_session_start():
    """Связка, без которой обе половины исправны, а id всё равно нигде нет."""
    src = open(os.path.join(ROOT, "scripts", "claude_hooks", "session_brief.py"),
               encoding="utf-8").read()
    assert "--record-session" in src and "input=payload" in src
    assert "session_id" in src


# --- T-472: the record is no longer "whoever started last" -------------------
#
# 06.09-26.09 the record changed owner 46 times, silently; for 38% of those
# 480 hours a blackout would have resumed a side chat instead of the duty
# session. All 16 displacements of the duty session were Claude Desktop chats,
# 14 of them while it had written its transcript less than 4 minutes before.

def _transcript(tmp_path, name, age_h=0.0):
    p = tmp_path / (name + ".jsonl")
    p.write_text(json.dumps({"cwd": str(tmp_path)}) + "\n", encoding="utf-8")
    if age_h:
        t = time.time() - age_h * 3600
        os.utime(str(p), (t, t))
    return p


def _start(tmp_path, sid, tp, entry="claude-desktop", source="startup", attended="1"):
    return SS.record_duty_session({"session_id": sid, "transcript_path": str(tp),
                                   "cwd": str(tmp_path), "source": source,
                                   "entrypoint": entry, "attended": attended},
                                  root=str(tmp_path))


def _owner(tmp_path):
    path = os.path.join(str(tmp_path), "logs", "duty_session.json")
    return json.load(open(path, encoding="utf-8"))["session_id"]


def test_side_chat_does_not_take_a_live_record(tmp_path):
    """26.09 14:20 exactly: the duty session had been silent 127 min when a
    side chat started in the main tree and became "the duty session"."""
    _start(tmp_path, "duty-0001", _transcript(tmp_path, "duty", age_h=127 / 60))
    res = _start(tmp_path, "side-0002", _transcript(tmp_path, "side"))
    assert res["action"] == "blocked" and not res["written"]
    assert _owner(tmp_path) == "duty-0001"
    assert res["line"].startswith("!!!") and "--claim-duty side-0002" in res["line"]


def test_silent_record_changes_owner_loudly(tmp_path):
    duty = _transcript(tmp_path, "duty")
    _start(tmp_path, "duty-0001", duty)
    t = time.time() - (SS.DUTY_SILENCE_H + 1) * 3600
    os.utime(str(duty), (t, t))
    res = _start(tmp_path, "side-0002", _transcript(tmp_path, "side"))
    assert res["action"] == "takeover" and _owner(tmp_path) == "side-0002"
    assert "duty-0001 -> side-0002" in res["line"]
    assert "--claim-duty duty-0001" in res["line"], "the way back must be printed"


def test_gone_transcript_frees_the_record(tmp_path):
    """No transcript, nothing for `claude --resume` to resume: nothing to hold."""
    duty = _transcript(tmp_path, "duty")
    _start(tmp_path, "duty-0001", duty)
    duty.unlink()
    res = _start(tmp_path, "side-0002", _transcript(tmp_path, "side"))
    assert res["action"] == "takeover" and "нет транскрипта" in res["line"]


def test_headless_run_never_takes_a_record_but_refreshes_its_own(tmp_path):
    bot = _transcript(tmp_path, "bot")
    res = _start(tmp_path, "bot-0003", bot, entry="sdk-cli")
    assert res["action"] == "headless-none"
    assert not os.path.exists(os.path.join(str(tmp_path), "logs", "duty_session.json"))
    duty = _transcript(tmp_path, "duty", age_h=48)
    _start(tmp_path, "duty-0001", duty)
    res = _start(tmp_path, "bot-0003", bot, entry="sdk-py")
    assert res["action"] == "headless-kept" and _owner(tmp_path) == "duty-0001", \
        "a headless run took even a record silent for two days"
    # the boot resume itself: claude -p ... --resume <duty id>
    res = _start(tmp_path, "duty-0001", duty, entry="sdk-cli", source="resume",
                 attended="0")
    assert res["action"] == "refresh" and "!!!" not in res["line"]


def test_claude_p_spawned_from_a_desktop_session_is_still_headless(tmp_path):
    """Measured 26.09 with a hook that dumped its environment: a `claude -p`
    started from inside a Desktop session inherits CLAUDE_CODE_ENTRYPOINT=
    claude-desktop, and only CLAUDE_CODE_SESSION_ATTENDED=0 gives it away."""
    _start(tmp_path, "duty-0001", _transcript(tmp_path, "duty", age_h=48))
    res = _start(tmp_path, "bot-0003", _transcript(tmp_path, "bot"),
                 entry="claude-desktop", attended="0")
    assert res["action"] == "headless-kept" and _owner(tmp_path) == "duty-0001"
    assert "ATTENDED=0" in res["line"]


def test_claim_hands_over_and_back_and_refuses_a_ghost(tmp_path):
    _start(tmp_path, "duty-0001", _transcript(tmp_path, "duty"))
    _start(tmp_path, "side-0002", _transcript(tmp_path, "side"))    # blocked, logged
    res = SS.claim_duty_session("side-0002", root=str(tmp_path))
    assert res["action"] == "claim" and _owner(tmp_path) == "side-0002"
    assert "duty-0001 -> side-0002" in res["line"]
    res = SS.claim_duty_session("duty-0001", root=str(tmp_path))
    assert res["action"] == "claim" and _owner(tmp_path) == "duty-0001"
    res = SS.claim_duty_session("ghost-0004", root=str(tmp_path))
    assert res["action"] == "refused" and _owner(tmp_path) == "duty-0001"
    res = SS.claim_duty_session("../../etc", root=str(tmp_path))
    assert res["action"] == "refused", "an id goes into a glob and a path"
    log = os.path.join(str(tmp_path), "logs", "duty_session.log")
    actions = [json.loads(ln)["action"] for ln in open(log, encoding="utf-8") if ln.strip()]
    assert actions == ["first", "blocked", "claim", "claim"]


def test_claim_lookup_only_walks_projects_directories(tmp_path, monkeypatch):
    """Found 04.10 by timing the self-test: a record whose transcript lived in a
    temp dir made the claim's glob walk the whole system temp dir (45 571
    entries, 3.8 s per claim). The lookup may only glob <...>/projects/*/<id>."""
    seen = []
    monkeypatch.setattr(SS.glob, "glob", lambda pat, *a, **k: seen.append(pat) or [])
    prev = {"session_id": "duty-0001", "transcript_path": str(tmp_path / "duty.jsonl")}
    assert SS._find_session("ghost-0004", str(tmp_path), prev) == ("", "")
    assert seen, "the lookup did not look anywhere"
    for pat in seen:
        base = os.path.dirname(os.path.dirname(pat))
        assert os.path.basename(base) == "projects", pat


def test_not_duty_env_keeps_the_id_from_the_recorder():
    sys.path.insert(0, os.path.join(ROOT, "scripts", "claude_hooks"))
    import session_brief as SB                                  # noqa: E402
    argv, _, note = SB.briefing_argv({"session_id": "x"}, {"NEVOD_NOT_DUTY": "1"})
    assert "--record-session" not in argv and "NEVOD_NOT_DUTY" in note
    argv, payload, note = SB.briefing_argv({"session_id": "x"},
                                           {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli",
                                            "CLAUDE_CODE_SESSION_ATTENDED": "0"})
    assert "--record-session" in argv and not note
    sent = json.loads(payload)
    assert sent["entrypoint"] == "sdk-cli" and sent["attended"] == "0"


def _brief():
    """session_brief.py as a module: the hook is a script, not a package."""
    sys.path.insert(0, os.path.join(ROOT, "scripts", "claude_hooks"))
    import session_brief as SB                                  # noqa: E402
    return SB


_ECHO_STUB = "import sys\nprint(' '.join(sys.argv[1:]))\nprint(sys.stdin.read())\n"


def test_hook_hands_session_start_the_flag_the_payload_and_the_run_kind(tmp_path):
    """The hook's real subprocess leg against a stub that echoes what it was
    given (T-492: the real session_start never runs in a test). The id travels
    on stdin together with the two marks of the run kind; NEVOD_NOT_DUTY keeps
    the flag away and says so; no id in the payload means no flag at all."""
    SB = _brief()
    stub = tmp_path / "echo_stub.py"
    stub.write_text(_ECHO_STUB, encoding="utf-8")

    ok, text = SB.briefing("startup", {"session_id": "x-0001-aaaa", "source": "startup"},
                           script=str(stub),
                           env={"CLAUDE_CODE_ENTRYPOINT": "sdk-cli",
                                "CLAUDE_CODE_SESSION_ATTENDED": "0"})
    args, _, payload = text.partition("\n")
    sent = json.loads(payload)
    assert ok and args.split() == ["--record-session", "-", "--skip-health"]
    assert sent["session_id"] == "x-0001-aaaa"
    assert sent["entrypoint"] == "sdk-cli" and sent["attended"] == "0"

    ok, text = SB.briefing("startup", {"session_id": "x-0001-aaaa"}, script=str(stub),
                           env={"NEVOD_NOT_DUTY": "1"})
    assert ok and text.split("\n", 1)[0].split() == ["--skip-health"]
    assert "NEVOD_NOT_DUTY=1" in text and text.rstrip().endswith("не тронут.")

    ok, text = SB.briefing("startup", {}, script=str(stub), env={})
    assert ok and text.split("\n", 1)[0].split() == ["--skip-health"]


@pytest.mark.parametrize("raw", ["{not json", '{"cwd": "x"}', "[]"])
def test_unreadable_record_counts_as_no_record(tmp_path, raw):
    """boot_recovery cannot use a record that is torn or has no session id, so
    the recorder does not defend it: an interactive session writes a new one
    (and says the old was unreadable), a headless run still starts nothing."""
    path = tmp_path / "logs" / "duty_session.json"
    path.parent.mkdir()
    path.write_text(raw, encoding="utf-8")
    res = _start(tmp_path, "bot-0003", _transcript(tmp_path, "bot"), entry="sdk-cli")
    assert res["action"] == "headless-none" and not res["written"]
    assert path.read_text(encoding="utf-8") == raw, "a headless run rewrote the record"
    res = _start(tmp_path, "duty-0001", _transcript(tmp_path, "duty"))
    assert res["action"] == "first" and "нечитаема" in res["line"]
    assert _owner(tmp_path) == "duty-0001"


@pytest.fixture()
def bare_main(tmp_path, monkeypatch):
    """session_start.main() with every briefing section and every subprocess
    taken out. The sections are replaced by name (section_*), subprocess by a
    fake that records what was asked, so nothing outside the temp tree can be
    reached. The default tree is redirected to a DECOY: a lost --duty-root must
    land there, never in the real tree's record, and the tests prove the decoy
    stayed empty."""
    class _Done:
        stdout = ""
        stderr = ""
        returncode = 0

    launched = []
    monkeypatch.setattr(SS, "subprocess", types.SimpleNamespace(
        run=lambda argv, **kw: launched.append(list(argv)) or _Done(),
        SubprocessError=subprocess.SubprocessError))
    ran = []
    for name in [n for n in dir(SS) if n.startswith("section_")]:
        monkeypatch.setattr(SS, name, lambda _n=name: ran.append(_n))
    decoy = tmp_path / "decoy_tree"
    monkeypatch.setattr(SS, "ROOT", str(decoy))
    return types.SimpleNamespace(launched=launched, ran=ran, decoy=decoy,
                                 root=str(tmp_path / "duty_root"))


def test_main_wires_the_flags_to_the_recorder_and_to_the_claim(tmp_path, capsys, bare_main):
    """--record-session, --claim-duty and --duty-root reach the functions, the
    duty line comes right after the header, and the claim's exit code carries
    the verdict. A process launched for any other purpose than the repo-config
    guard fails the test."""
    root, payload = bare_main.root, tmp_path / "payload.json"

    def hook(body):
        payload.write_text(json.dumps(body), encoding="utf-8")
        rc = SS.main(["--record-session", str(payload), "--duty-root", root, "--skip-health"])
        return rc, capsys.readouterr().out.splitlines()

    duty = _transcript(tmp_path, "duty")
    rc, out = hook({"session_id": "duty-0001", "cwd": root, "source": "startup",
                    "transcript_path": str(duty)})
    assert rc == 0 and len(out) == 2, out
    assert out[0].startswith("NEVOD - брифинг на") and "дежурная сессия записана" in out[1]
    assert _owner(root) == "duty-0001"
    assert bare_main.ran, "the briefing sections were not reached after the record"

    rc, out = hook({"session_id": "side-0002", "cwd": root, "source": "startup",
                    "transcript_path": str(_transcript(tmp_path, "side"))})
    assert rc == 0 and out[1].startswith("!!! ЭТА СЕССИЯ НЕ ДЕЖУРНАЯ"), out
    assert _owner(root) == "duty-0001"

    rc, out = hook({})
    assert "id сессии в нагрузке хука не пришёл" in out[1], out

    # the claim: no briefing at all (no header), the exit code is the verdict
    sections_before = len(bare_main.ran)

    def claim(sid):
        rc = SS.main(["--claim-duty", sid, "--duty-root", root])
        return rc, capsys.readouterr().out.splitlines()

    rc, out = claim("side-0002")
    assert rc == 0 and out == ["!!! ДЕЖУРНАЯ ПЕРЕДАНА КОМАНДОЙ: duty-0001 -> side-0002"], out
    assert _owner(root) == "side-0002"
    rc, out = claim("side-0002")
    assert rc == 0 and "уже дежурная" in out[0], out
    rc, out = claim("ghost-0004")
    assert rc == 1 and "транскрипт сессии ghost-0004 не найден" in out[0], out
    rc, out = claim("../../etc")
    assert rc == 1 and "не похоже на id сессии" in out[0], out
    assert _owner(root) == "side-0002"
    assert len(bare_main.ran) == sections_before, "a claim ran the briefing"
    assert not bare_main.decoy.exists(), \
        "--duty-root was ignored: the default tree's record was written"
    assert bare_main.launched and all("repo_config_guard" in " ".join(a)
                                      for a in bare_main.launched), bare_main.launched


def test_a_failing_recorder_costs_one_line_not_the_briefing(tmp_path, monkeypatch, capsys,
                                                            bare_main):
    """A locked or unwritable record must not take the briefing with it: it is
    what every new session starts with (and the hook's only view of the machine)."""
    def boom(payload, root=None, now=None):
        raise PermissionError("record is locked")

    monkeypatch.setattr(SS, "record_duty_session", boom)
    payload = tmp_path / "payload.json"
    payload.write_text(json.dumps({"session_id": "duty-0001"}), encoding="utf-8")
    rc = SS.main(["--record-session", str(payload), "--duty-root", bare_main.root,
                  "--skip-health"])
    out = capsys.readouterr().out
    assert rc == 0 and "!!! запись дежурной сессии не сделана: PermissionError" in out, out
    assert "section_git" in bare_main.ran and "section_next" in bare_main.ran, bare_main.ran


# --- загрузочный скрипт ------------------------------------------------------

def _boot_text():
    return open(BOOT, encoding="utf-8-sig").read()


@requires_exe("powershell")
def test_boot_recovery_parses():
    p = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "$null = [scriptblock]::Create((Get-Content '%s' -Raw)); "
                        "Write-Output OK" % BOOT.replace("'", "''")],
                       capture_output=True, text=True, encoding="cp866",
                       errors="replace", timeout=120)
    assert p.returncode == 0 and "OK" in (p.stdout or ""), (p.stdout or "") + (p.stderr or "")


def test_boot_recovery_calls_the_two_new_blocks():
    t = _boot_text()
    assert "scripts\\detach_run.py','--relaunch-markers" in t
    assert "relaunched=(\\d+)" in t
    assert "Прогонов перезапущено: $relaunched" in t
    assert "duty_session.json" in t and "claude_resume.log" in t
    assert "'--resume', $duty.session_id" in t
    assert "Get-Command claude" in t


def _records_the_writer_lays_down(tmp_path):
    """The duty record after each kind of decision that rewrites it: first,
    refresh (the boot resume itself), takeover and claim."""
    path = os.path.join(str(tmp_path), "logs", "duty_session.json")
    seen = []

    def snap(what):
        seen.append((what, json.load(open(path, encoding="utf-8"))))

    duty = _transcript(tmp_path, "duty")
    _start(tmp_path, "duty-0001", duty)
    snap("first")
    _start(tmp_path, "duty-0001", duty, entry="sdk-cli", source="resume", attended="0")
    snap("refresh")
    t = time.time() - (SS.DUTY_SILENCE_H + 1) * 3600
    os.utime(str(duty), (t, t))
    _start(tmp_path, "side-0002", _transcript(tmp_path, "side"))
    snap("takeover")
    assert SS.claim_duty_session("duty-0001", root=str(tmp_path))["action"] == "claim"
    snap("claim")
    return seen


def test_boot_recovery_reads_what_the_recorder_writes(tmp_path):
    """Writer and reader of logs/duty_session.json agree on the path and on the
    fields (T-472 port, 04.10). The 24 h window is the writer's rule about who
    may take the record; the reader has no freshness test of its own and
    resumes whatever the record names - pinned here too: a reader that starts
    judging the record's age or reading another field must change this test on
    purpose."""
    boot = _boot_text()
    # the path: the tree's logs directory and the file name the writer uses
    assert SS.DUTY_FILE == os.path.join("logs", "duty_session.json")
    assert '$LogDir = Join-Path $Root "logs"' in boot
    assert '$dutyFile = Join-Path $LogDir "duty_session.json"' in boot
    # the fields: exactly two, and every kind of record the writer lays down has both
    read = set(re.findall(r"\$duty\.(\w+)", boot))
    assert read == {"session_id", "cwd"}, \
        "boot_recovery reads other fields of the duty record now: %s" % sorted(read)
    seen = _records_the_writer_lays_down(tmp_path)
    for what, rec in seen:
        for field in sorted(read):
            assert isinstance(rec.get(field), str) and rec[field].strip(), (what, field, rec)
    # the boot resume really rewrites the record (not merely "is allowed to")
    refreshed = dict(seen)["refresh"]
    assert refreshed["source"] == "resume" and refreshed["attended"] == "0", refreshed


@requires_exe("powershell")
def test_powershell_reader_gets_the_id_and_a_cyrillic_cwd_back(tmp_path):
    """The reader's own statement from boot_recovery.ps1, run by PowerShell on a
    record the recorder wrote into a Cyrillic-named tree (the real one is
    ...\\Софт для тестирования\\Nevod): UTF-8 JSON in, the same id and the same
    existing directory out. The statement is taken from the script itself, so a
    change of how the reader reads the file is exercised here, not assumed."""
    stmt = re.search(r"^\s*try \{ \$duty = Get-Content \$dutyFile .*$", _boot_text(), re.M)
    assert stmt, "the reader's statement moved: update this test"
    root = tmp_path / "Софт для тестирования"
    root.mkdir()
    res = SS.record_duty_session({"session_id": "3f2b-0001", "cwd": str(root),
                                  "source": "startup", "transcript_path": ""},
                                 root=str(root))
    assert res["written"]
    script = ("$dutyFile = $env:NEVOD_T472_RECORD\n$duty = $null\n" + stmt.group(0).strip() + "\n"
              "$line = $duty.session_id + '|' + $duty.cwd + '|' + (Test-Path $duty.cwd)\n"
              "[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($line))\n")
    p = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                       capture_output=True, text=True, encoding="cp866", errors="replace",
                       env=dict(os.environ, NEVOD_T472_RECORD=res["path"]), timeout=120)
    assert p.returncode == 0, (p.stdout or "") + (p.stderr or "")
    got = base64.b64decode(p.stdout.strip().splitlines()[-1]).decode("utf-8").split("|")
    assert got == ["3f2b-0001", str(root), "True"], got


def test_every_side_effect_is_behind_the_dry_run_gate():
    """Инвариант -DryRun: запуск, перенос и удаление живут ТОЛЬКО внутри
    Invoke-Real. Проверяется скобочным разбором, а не глазами: один
    незакрытый Start-Process превращает сухой прогон в настоящий, и узнать
    об этом можно было бы только по поднятому демону."""
    lines = _boot_text().splitlines()
    spans = []
    for i, ln in enumerate(lines):
        if "Invoke-Real" not in ln or ln.strip().startswith("#"):
            continue
        if "function Invoke-Real" in ln:
            continue
        depth = 0
        for j in range(i, len(lines)):
            depth += lines[j].count("{") - lines[j].count("}")
            if depth <= 0 and j > i:
                spans.append((i, j))
                break
            if depth <= 0 and j == i and lines[j].count("{"):
                spans.append((i, i))
                break
    guarded = set()
    for a, b in spans:
        guarded.update(range(a, b + 1))
    risky = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith("#"):
            continue
        for cmd in ("Start-Process", "Move-Item"):
            if cmd in s and i not in guarded:
                risky.append("%d: %s" % (i + 1, s))
    assert not risky, "побочные действия мимо Invoke-Real:\n" + "\n".join(risky)
    assert "[switch]$DryRun" in _boot_text()


# --- свежесть кампании: гейт, который ошибался в ОБЕ стороны -----------------
#
# Найдено 18.09.2026 сухим прогоном на живом дереве, обе половины измерены:
#   * отсутствие каталога ОБХОДИЛО гейт целиком (условие `Test-Path $cat`), и
#     маркер _ACTIVE_CAMPAIGN_T258_FREEZE_MINI_fold2_IS.json от 08.09 при
#     отсутствующем run_catalog\T258_FREEZE_MINI\fold2_IS давал в журнале
#     "кампания перезапущена" и голосовое "Кампаний продолжено: 1";
#   * фильтр "*.json" ослеп 06.09, когда карточки стали *.json.gz: на живом
#     каталоге fold0_IS (5 карточек .json.gz, optuna_journal.log,
#     registry.sqlite3) он отдаёт НОЛЬ файлов, возраст выходит 9999 ч, и гейт
#     архивирует маркер ЖИВОЙ кампании.
# Обе стороны проверяются здесь, потому что починка одной ломает другую.

FRESH = os.path.join(ROOT, "scripts", "campaign_freshness.ps1")
_NOW = "2026-09-18T12:00:00"


def _age_hours(catalog, started, now=_NOW):
    """Ответ Get-CampaignAgeHours на синтетическом каталоге: float или inf."""
    script = (
        ". '%s'\n"
        "$a = Get-CampaignAgeHours -CatalogDir '%s' -StartedAt '%s' "
        "-Now ([datetime]'%s')\n"
        "if ([double]::IsInfinity($a)) { 'inf' } else { [math]::Round($a,3) }\n"
        % (FRESH.replace("'", "''"), str(catalog).replace("'", "''"),
           started.replace("'", "''"), now)
    )
    p = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                       capture_output=True, text=True, encoding="cp866",
                       errors="replace", timeout=120)
    assert p.returncode == 0, (p.stdout or "") + (p.stderr or "")
    out = (p.stdout or "").strip().splitlines()[-1].strip()
    return float("inf") if out == "inf" else float(out.replace(",", "."))


def _touch(path, iso):
    """Файл с заданным временем правки (кириллицы в пути теста нет)."""
    import datetime
    import time as _t
    path.write_bytes(b"x")
    stamp = _t.mktime(datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S").timetuple())
    os.utime(str(path), (stamp, stamp))


@pytest.mark.slow
@requires_exe("powershell")
def test_missing_catalog_is_judged_by_the_marker_age(tmp_path):
    """Каталога нет - решает возраст маркера, а НЕ «гейт пропущен, запускай».
    Ровно этот случай поднял бы 18.09 кампанию десятидневной давности."""
    gone = tmp_path / "fold2_IS"          # не создаём
    assert _age_hours(gone, "2026-09-08T18:56:08") == pytest.approx(233.07, abs=0.1)
    assert _age_hours(gone, "2026-09-18T11:55:00") == pytest.approx(0.083, abs=0.01)


@pytest.mark.slow
@requires_exe("powershell")
def test_gz_cards_count_as_life(tmp_path):
    """Карточки .json.gz - признак жизни. Прежний фильтр *.json видел ноль
    файлов и архивировал маркер живой кампании."""
    cat = tmp_path / "fold0_IS"
    cat.mkdir()
    _touch(cat / "AUDCAD_NA_NA_NA_BS_2acf5e2a.json.gz", "2026-09-18T11:00:00")
    _touch(cat / "registry.sqlite3", "2026-09-18T10:00:00")
    # старт маркера десятидневной давности НЕ делает кампанию мёртвой:
    # берётся МЛАДШИЙ из признаков.
    assert _age_hours(cat, "2026-09-08T18:56:08") == pytest.approx(1.0, abs=0.02)


@pytest.mark.slow
@requires_exe("powershell")
def test_no_evidence_at_all_is_infinite_age(tmp_path):
    """Ни каталога, ни разбираемого started_at - признаков жизни нет, архив."""
    assert _age_hours(tmp_path / "нет", "не дата") == float("inf")
    empty = tmp_path / "empty"
    empty.mkdir()
    assert _age_hours(empty, "") == float("inf")


def test_boot_recovery_uses_the_shared_freshness_answer():
    """Гейт зовёт общую функцию, а не свою копию: иначе тест выше стережёт
    файл, которым загрузка не пользуется (тот же отказ, что T-093)."""
    t = _boot_text()
    assert "campaign_freshness.ps1" in t
    assert "Get-CampaignAgeHours -CatalogDir $cat" in t
    # Тикеты очереди - настоящие .json, их фильтр законен; запрещён фильтр по
    # расширению именно на КАТАЛОГЕ КАМПАНИИ, где карточки с 06.09 это .json.gz.
    assert "Get-ChildItem $cat -Filter" not in t, \
        "фильтр по расширению вернулся на каталог кампании - карточки в *.json.gz"


@pytest.mark.slow
@requires_exe("powershell")
def test_boot_recovery_dry_run_walks_the_whole_path(tmp_path):
    """Сухой прогон целиком: журнал в файл теста, чтобы не подмешивать
    выдуманные строки в настоящий журнал загрузок."""
    log = tmp_path / "boot.log"
    p = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-File", BOOT, "-DryRun", "-LogFile", str(log)],
                       capture_output=True, text=True, encoding="cp866",
                       errors="replace", timeout=300)
    assert p.returncode == 0, (p.stdout or "") + (p.stderr or "")
    text = log.read_text(encoding="utf-8")
    assert "СУХОЙ ПРОГОН" in text
    assert "detach: relaunched=" in text, "блок перезапуска прогонов не отработал"
    assert "подъём Claude" in text, "блок подъёма сессии не отработал"
    assert "boot_recovery done" in text
    # и ни одного настоящего пуска
    for word in ("live_recovery.ps1", "голосовое уведомление"):
        assert "[сухой прогон] пропущено: " in text and word in text
