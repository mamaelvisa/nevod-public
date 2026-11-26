# -*- coding: utf-8 -*-
"""T-087: у 2116 тестов появился ВЫЗЫВАЮЩИЙ, и он оставляет след.

ЗАЧЕМ. 16.08 полный прогон нашёл ТРИ красных теста, и ни один не был замечен
раньше: два в test_verify_fingerprint_coverage.py простояли красными СУТКИ - с
коммита 8213952, где в строку `result = run_backtest_pass(` вклинилось
`{} if args.python_only else`, а тест искал её текстом. Стерегли они ровно тот
прибор сверки с MT5, которым в ту смену и пользовались. Правило «новая проверка
приходит вместе со своим вызывающим» в CLAUDE.md стояло с 14.08; у тестов
вызывающего не было.

ДВЕ СКОРОСТИ, И ЭТО НЕ КОМПРОМИСС, А УСЛОВИЕ ЖИЗНИ ПРОВЕРКИ. Полный прогон
стоит около 350 с. Повесить его на pre-commit - значит гарантировать, что через
неделю его начнут обходить через --no-verify, и тогда он не защитит ничего.
Поэтому:

    --fast   маркер `guard` без `slow`: тесты, стерегущие ПРИБОРЫ. 48 штук,
             9 секунд. Стоит в preflight, то есть на каждом коммите.
    --full   всё. Ночью, по расписанию, с громким сообщением при красноте.

СЛЕД ОБЯЗАТЕЛЕН. Приёмка задачи прямо запрещает молчаливое «прогнали и всё
хорошо»: в logs/test_state.json ложится дата, режим, числа, длительность и
СПИСОК красных. Его читает session_start, поэтому «когда последний раз гоняли
всё» перестаёт быть вопросом к памяти.

    python -X utf8 scripts/test_sweep.py --fast
    python -X utf8 scripts/test_sweep.py --full
    python -X utf8 scripts/test_sweep.py --status
"""
from __future__ import annotations

import argparse
import json
import datetime as dt
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.join(ROOT, "scripts"))      # stan_alert (T-483), appended LAST
import stan_alert  # noqa: E402
STATE = os.path.join(ROOT, "logs", "test_state.json")
#: T-326 (16.09.2026): the guard set runs AFTER the commit, detached from the
#: post-commit hook; the trace carries the commit it tested, pre-commit reads it.
LOCK = os.path.join(ROOT, "logs", "test_sweep.lock")
#: коммит, пришедший во время чужого прогона, оставляет метку: прогон, закончив,
#: идёт ещё раз, если HEAD сдвинулся (16.09: 6ede6c19 лёг во время прогона
#: ba2ea2c5 и следа не получил)
RERUN = os.path.join(ROOT, "logs", "test_sweep.rerun")
#: a lock older than this is taken to belong to a dead or hung run. A per-commit fast pass takes 15-18 minutes on a loaded machine (925-1061 s, 06.10), a FULL pass 30-35 minutes - so
#: a holder writes its mode into the lock and a full run is believed for two hours (06.10: the 30 minutes of the fast rule let a commit's fast run start beside a full run)
LOCK_STALE_SEC = 1800
LOCK_STALE_FULL_SEC = 7200
#: the nightly full run waits this long for a lock held by a per-commit fast run (about 15 minutes) and polls this often; the scheduled task's own limit is one
#: hour and the full run takes 30-35 minutes, so the wait must stay well under half of it
FULL_WAIT_SEC = 20 * 60
FULL_POLL_SEC = 15
#: the scheduler stops the task NevodTestSweep after ONE hour, so the wait is cut to leave room for the run itself: the last full run's duration with a quarter added (a full run is slower
#: under load: 1450 s on an idle machine, 1757 s beside the campaign, 2577 s on 06.10 beside two more runs), and a spare
TASK_LIMIT_SEC = 3600
TASK_SPARE_SEC = 300
FULL_DEFAULT_SEC = 1800.0
TRACE_STALE_HOURS = 2.0


def _head() -> str:
    """HEAD, чтобы след говорил, КАКОЙ коммит он проверял."""
    try:
        p = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=30)
        return (p.stdout or "").strip()[:12]
    except Exception:                                           # noqa: BLE001
        return ""


def _lock_held(now: float = None) -> str:
    """Кто держит замок прогона: '' если свободно или замок протух (30 мин).
    Два коммита за пять минут запускали бы два прогона в один файл следа."""
    try:
        with open(LOCK, encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return ""
    age = (time.time() if now is None else now) - float(rec.get("ts") or 0)
    if age > (LOCK_STALE_FULL_SEC if rec.get("mode") == "full" else LOCK_STALE_SEC):
        return ""
    pid = int(rec.get("pid") or 0)
    try:
        import psutil
        if pid and not psutil.pid_exists(pid):
            return ""
    except ImportError:
        pass
    return "pid %d, %.0f с назад" % (pid, age)


def _lock_take(mode: str = "fast") -> None:
    """Write the lock (a new take, or the refresh a holder makes before each of its passes: the clock of the stale rule restarts with the pass).
    Written to a side file and swapped in, so that a reader never meets a half-written lock and calls it free; the swap is retried because Windows refuses it while a reader has the lock open."""
    os.makedirs(os.path.dirname(LOCK), exist_ok=True)
    side = "%s.%d.tmp" % (LOCK, os.getpid())
    with open(side, "w", encoding="utf-8") as fh:
        json.dump({"pid": os.getpid(), "ts": time.time(), "mode": mode}, fh)
    for attempt in range(10):
        try:
            os.replace(side, LOCK)
            return
        except OSError:
            time.sleep(0.05 * (attempt + 1))
    try:                                                        # a reader kept it open for half a second: write in place, as before
        with open(LOCK, "w", encoding="utf-8") as fh:
            json.dump({"pid": os.getpid(), "ts": time.time(), "mode": mode}, fh)
    finally:
        try:
            os.unlink(side)
        except OSError:
            pass


def _lock_drop() -> None:
    """Remove the lock - but only if it is still OURS. 06.10: a run that had held the lock for 38 minutes (three passes) was believed dead by the 30-minute rule, a second run took the lock over,
    and when the first one finished its `finally` deleted the SECOND run's lock: a third (the nightly full run) saw it free and started beside it."""
    try:
        with open(LOCK, encoding="utf-8") as fh:
            owner = int(json.load(fh).get("pid") or 0)
    except (OSError, ValueError):
        return                                                  # no lock, or one that no reader believes anyway
    if owner != os.getpid():
        return
    try:
        os.unlink(LOCK)
    except OSError:
        pass


def trace_verdict(state: dict, head: str, now: float = None,
                  stale_hours: float = TRACE_STALE_HOURS) -> tuple:
    """(код, строки) по следу guard-прогона против HEAD. Код 1 = есть о чём
    предупредить (красный след или след старше stale_hours на другом коммите);
    сам preflight держит эту проверку МЯГКОЙ - она предупреждает, не отказывает."""
    fast = (state or {}).get("fast") or {}
    if not fast:
        return 0, ["след guard-тестов пуст: первый прогон запустится после этого коммита"]
    at = str(fast.get("at") or "")
    try:
        stamp = datetime.fromisoformat(at)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        age_h = ((time.time() if now is None else now) - stamp.timestamp()) / 3600.0
    except ValueError:
        age_h = None
    commit = str(fast.get("commit") or "")[:12]
    same = bool(commit) and bool(head) and (head[:12].startswith(commit) or commit.startswith(head[:12]))
    red = (fast.get("failed") or 0) > 0 or (fast.get("rc") not in (0, None))
    ago = "возраст неизвестен" if age_h is None else "%.0f мин назад" % (age_h * 60)
    if red:
        ids = ", ".join(str(x) for x in (fast.get("failed_ids") or [])[:6]) or (
            "(имён нет - хвост вывода в %s)" % fast["unnamed_tail"] if fast.get("unnamed_tail") else "(имён нет)")
        return 1, ["guard-тесты КРАСНЫЕ на %s (%s): %s" % (commit[:8] or "?", ago, ids),
                   "коммит не блокируется (T-326): код чинится следующим коммитом, "
                   "а сторож и брифинг о красном кричат"]
    if not same:
        line = "guard-тесты: след на %s, HEAD %s (%s)" % (commit[:8] or "?", head[:8] or "?", ago)
        if age_h is not None and age_h > stale_hours:
            return 1, [line + " - след старше %.0f ч: прогон после коммита не состоялся?"
                       " Руками: python -X utf8 scripts/test_sweep.py --fast" % stale_hours]
        return 0, [line]
    return 0, ["guard-тесты зелёные на %s: %s прошли, %s с, %s"
               % (commit[:8], fast.get("passed"), fast.get("seconds"), ago)]


def trace_check() -> int:
    try:
        with open(STATE, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        state = {}
    rc, lines = trace_verdict(state, _head())
    for ln in lines:
        print(ln)
    return rc


def self_test() -> int:
    now = 1_700_000_000.0
    fresh = datetime.fromtimestamp(now - 600, tz=timezone.utc).isoformat(timespec="seconds")
    old = datetime.fromtimestamp(now - 4 * 3600, tz=timezone.utc).isoformat(timespec="seconds")
    green = {"fast": {"rc": 0, "failed": 0, "passed": 10, "seconds": 3.0, "at": fresh, "commit": "abcdef123456"}}
    assert trace_verdict({}, "abcdef123456", now)[0] == 0
    rc, ln = trace_verdict(green, "abcdef123456", now)
    assert rc == 0 and "зелёные" in ln[0], ln
    red = {"fast": dict(green["fast"], rc=1, failed=2, failed_ids=["tests/test_x.py::t"])}
    rc, ln = trace_verdict(red, "abcdef123456", now)
    assert rc == 1 and "КРАСНЫЕ" in ln[0] and "test_x" in ln[0], ln
    rc, ln = trace_verdict(green, "0000000000ab", now)
    assert rc == 0 and "след на abcdef12" in ln[0], ln          # другой коммит, но свежий
    stale = {"fast": dict(green["fast"], at=old)}
    rc, ln = trace_verdict(stale, "0000000000ab", now)
    assert rc == 1 and "старше" in ln[0], ln                      # другой коммит и протух
    rc, ln = trace_verdict(stale, "abcdef123456", now)
    assert rc == 0, ln                                             # тот же коммит - возраст не важен
    # замок проверяется на ВРЕМЕННОМ файле: настоящий лежит у прогона, который сейчас крутит эту самопроверку (полный прогон держит его 30-35 минут, 06.10)
    import shutil
    import tempfile
    global LOCK
    saved_lock, lock_dir = LOCK, tempfile.mkdtemp(prefix="sweep_lock_")
    LOCK = os.path.join(lock_dir, "test_sweep.lock")
    try:
        assert _lock_held() == ""                                  # замка нет - свободно
        _lock_take("fast")
        t0 = time.time()
        assert _lock_held() != "" and not [f for f in os.listdir(lock_dir) if f.endswith(".tmp")]    # свежий держит, боковой файл не остаётся
        assert _lock_held(now=t0 + LOCK_STALE_SEC + 5) == ""                                           # протухший быстрый не держит
        _lock_take("full")
        assert _lock_held(now=t0 + LOCK_STALE_SEC + 5) != ""                                           # полный идёт дольше получаса - ему верят
        assert _lock_held(now=t0 + LOCK_STALE_FULL_SEC + 5) == ""
        with open(LOCK, "w", encoding="utf-8") as fh:                                                  # замок, перехваченный чужим прогоном, снимать нельзя
            json.dump({"pid": os.getpid() + 1, "ts": time.time(), "mode": "fast"}, fh)
        _lock_drop()
        assert os.path.exists(LOCK)
        _lock_take("fast")
        _lock_drop()
        assert not os.path.exists(LOCK)                                                                # свой снимается
    finally:
        LOCK = saved_lock
        shutil.rmtree(lock_dir, ignore_errors=True)
    # первое падение нестабильного теста сохраняет свой текст: второй заход проходит и улику уносит
    sample = ("=================================== FAILURES ===================================\n"
              "________________________ test_every_selftest_has_a_caller ________________________\n\n"
              "    def test_every_selftest_has_a_caller():\n"
              ">       assert not orphans, (\n"
              "E       AssertionError: самопроверки без вызывающего: scripts/t999_new.py - добавь в FAST/SLOW\n"
              "E       assert not ['scripts/t999_new.py']\n\n"
              "tests\\test_instrument_selftests.py:554: AssertionError\n"
              "___________________________ test_other_one ___________________________\n"
              "E       AssertionError: чужое\n"
              "=========================== short test summary info ============================\n"
              "FAILED tests/test_instrument_selftests.py::test_every_selftest_has_a_caller\n")
    why = first_failure_why(sample, ["tests/test_instrument_selftests.py::test_every_selftest_has_a_caller",
                                     "tests/test_absent.py::test_not_in_output"])
    got = why.get("tests/test_instrument_selftests.py::test_every_selftest_has_a_caller", "")
    assert "t999_new.py" in got and "чужое" not in got and "tests/test_absent.py::test_not_in_output" not in why, why
    print("self-test: OK (пустой след, зелёный, красный, чужой свежий, чужой протухший, замок: свежий, протухший быстрый, полный дольше получаса, чужой не снимается; улика первого падения)")
    return 0

_SUMMARY = re.compile(
    r"(?:(\d+) failed)?,?\s*(?:(\d+) passed)?,?\s*(?:(\d+) skipped)?"
    r",?\s*(?:(\d+) xfailed)?,?\s*(?:(\d+) error)?")


def _parse(out: str) -> dict:
    """Числа из хвоста pytest. Разбор ТЕРПИМЫЙ: если формат сводки поменяется,
    счётчики станут None, но вердикт (по коду возврата) не пострадает - иначе
    прибор упал бы там, где должен всего лишь не знать подробностей."""
    got = {"passed": None, "failed": None, "skipped": None}
    for key in got:
        m = re.search(rf"(\d+) {key}", out)
        if m:
            got[key] = int(m.group(1))
    got["failed_ids"] = re.findall(r"^FAILED (\S+)", out, flags=re.M)[:40]
    return got


#: журнал нестабильных: одна строка на повтор, чтобы «прошло со второго раза»
#: было ВИДНО, а не растворялось в зелёном коммите
FLAKY_LOG = os.path.join(ROOT, "logs", "flaky_tests.jsonl")
#: сколько раз за окно тест может «пройти со второго раза», прежде чем считаться
#: сломанным: нестабильный страж не охраняет, он просто иногда молчит
FLAKY_MAX = 3
FLAKY_WINDOW_DAYS = 7


def _rerun(ids: list) -> tuple:
    """(прошедшие со второго раза, упавшие снова) - повтор ТОЛЬКО упавших."""
    if not ids:
        return [], []
    argv = [sys.executable, "-X", "utf8", "-m", "pytest", "-q", *ids]
    p = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    out = (p.stdout or "") + (p.stderr or "")
    still = re.findall(r"^FAILED (\S+)", out, flags=re.M)
    still = [i for i in ids if any(i.startswith(x) or x.startswith(i) for x in still)]
    if p.returncode != 0 and not still:
        still = list(ids)                     # упал не по тесту (сбор, импорт) - не прощаем
    return [i for i in ids if i not in still], still


def flaky_history(path: str = FLAKY_LOG, window_days: int = FLAKY_WINDOW_DAYS,
                  now: float = None) -> dict:
    """id теста -> сколько раз он проходил со второго раза за окно."""
    now = time.time() if now is None else now
    out = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                try:
                    rec = json.loads(ln)
                except ValueError:
                    continue
                if float(rec.get("ts") or 0) >= now - window_days * 86400:
                    for t in rec.get("flaky") or []:
                        out[t] = out.get(t, 0) + 1
    except OSError:
        pass
    return out


def first_failure_why(out: str, ids: list, keep: int = 600) -> dict:
    """{test id: the 'E ' lines of its FIRST failure} from a pytest -q output (29.09). The flaky log kept only
    the names, and test_every_selftest_has_a_caller flaked 19 times in a week with nobody able to say which
    orphan it had seen - the second attempt passes and the evidence is gone. The assertion text names it."""
    why = {}
    for tid in ids:
        name = tid.split("::")[-1]
        m = re.search(r"^_{3,} %s _{3,}$(.*?)(?=^_{3,} \S+ _{3,}$|^=+ short test summary|\Z)" % re.escape(name),
                      out, flags=re.M | re.S)
        if not m:
            continue
        lines = [ln.strip() for ln in m.group(1).splitlines() if ln.lstrip().startswith("E ")]
        if lines:
            why[tid] = " | ".join(lines)[:keep]
    return why


def note_flaky(ids: list, mode: str, path: str = FLAKY_LOG, now: float = None, why: dict = None) -> None:
    if not ids:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rec = {"ts": now if now is not None else time.time(), "mode": mode, "flaky": list(ids)}
    if why:
        rec["why"] = {t: why[t] for t in ids if t in why}
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def judge_rerun(flaky: list, still: list, history: dict, max_flakes: int = FLAKY_MAX) -> tuple:
    """(красный ли, строки для печати). Прощаем нестабильность, но не привычку:
    тест, прошедший со второго раза чаще max_flakes за окно, считается сломанным."""
    lines, red = [], bool(still)
    for t in still:
        lines.append("   КРАСНЫЙ %s (упал и на повторе)" % t)
    for t in flaky:
        n = history.get(t, 0) + 1
        if n > max_flakes:
            red = True
            lines.append("   КРАСНЫЙ %s: прошёл со второго раза %d раз за %d дней - это не нагрузка, это сломанный тест"
                         % (t, n, FLAKY_WINDOW_DAYS))
        else:
            lines.append("   нестабильный %s: упал, на повторе прошёл (%d-й раз за %d дней)"
                         % (t, n, FLAKY_WINDOW_DAYS))
    return red, lines


def habitual_flaky(flaky: list, history: dict, max_flakes: int = FLAKY_MAX) -> list:
    """The tests judge_rerun calls broken for their habit: they passed only on the second chance more than max_flakes times in the window."""
    return [t for t in flaky if history.get(t, 0) + 1 > max_flakes]


def apply_rerun(res: dict, flaky: list, still: list, history: dict) -> tuple:
    """Fold a rerun into the state record `res` and return (red, lines). The failed_ids of a RED record NAME the culprit: the tests that failed twice AND the habitual flakes.
    02.10: guard_red fired 11 times with '(имён нет)' - the run was red for a habitual flake, failed_ids held only the first kind, and every consumer (the briefing, the watchdog,
    the alert) prints failed_ids; the culprit sat in flaky_ids, which nobody printed."""
    red, lines = judge_rerun(flaky, still, history)
    named = list(still) + ([t for t in habitual_flaky(flaky, history) if t not in still] if red else [])
    res["flaky_ids"], res["failed_ids"] = flaky, named
    res["rc"] = 1 if red else 0
    # T-545 (04.10): `failed` is what every reader (health_sweep.check_tests_red, session_start, trace_verdict) calls RED, and it held the
    # count of the FIRST pass. Ten tests that all passed on the second chance left "failed: 10" beside rc 0 and failed_ids [] for a day:
    # tests_red fired 315 times at severity crit and the operator's hub repeated it every six hours about a green run. The first-pass count
    # moves to failed_first; `failed` is the FINAL count (None when nothing is red, the convention of a clean run).
    if res.get("failed") is not None:
        res["failed_first"] = res["failed"]
    res["failed"] = len(named) or None
    return red, lines


def normalize_state(state: dict) -> dict:
    """Heal records written before T-545: a run that judged itself green (rc 0, no failed_ids) but kept its first-pass `failed` count.
    The same move apply_rerun makes for a new record, so the stale nightly record stops crying tests_red without being edited by hand."""
    for rec in state.values():
        if isinstance(rec, dict) and rec.get("rc") == 0 and not rec.get("failed_ids") and rec.get("failed"):
            rec["failed_first"] = rec["failed"]
            rec["failed"] = None
    return state


def _rerun_modes() -> set:
    """The modes a mark asks for: the first word of the file is the HEAD that arrived, the rest are 'fast' / 'full'. A mark written before 06.10 holds the HEAD alone and meant 'fast'."""
    try:
        with open(RERUN, encoding="utf-8") as fh:
            words = fh.read().split()
    except OSError:
        return set()
    return {w for w in words[1:] if w in ("fast", "full")}


def _note_rerun(mode: str) -> None:
    """Leave the mark that the holder of the lock reads when it is done. A later 'fast' request never erases an earlier 'full' one."""
    modes = _rerun_modes()
    modes.add(mode)
    try:
        with open(RERUN, "w", encoding="utf-8") as fh:
            fh.write(" ".join([_head() or "-"] + sorted(modes)))
    except OSError:
        pass


def _take_rerun():
    """None when no mark lies there; otherwise the set of modes it asks for (empty = the old 'fast'). The mark is removed."""
    if not os.path.exists(RERUN):
        return None
    wants = _rerun_modes()
    try:
        os.unlink(RERUN)
    except OSError:
        pass
    return wants


def _wait_for_lock(limit_sec: float, poll_sec: float, sleep=time.sleep, now=time.time) -> str:
    """Wait until the lock is free; '' when it is, else the holder's description once `limit_sec` has run out."""
    deadline = now() + limit_sec
    held = _lock_held()
    while held and now() < deadline:
        sleep(poll_sec)
        held = _lock_held()
    return held


def full_wait_budget(state: dict = None) -> float:
    """How long the nightly full run may wait for the lock: what the scheduled task's hour leaves after the run itself (the duration of the last full run with a quarter added,
    the default when there is none), never more than FULL_WAIT_SEC, never below zero. On 06.10 a full run took 43 minutes: a wait of 20 minutes before it would have been cut by the scheduler."""
    if state is None:
        try:
            with open(STATE, encoding="utf-8") as fh:
                state = json.load(fh)
        except (OSError, ValueError):
            state = {}
    last = (state.get("full") or {}).get("seconds") if isinstance(state, dict) else None
    try:
        last = float(last) if last else FULL_DEFAULT_SEC
    except (TypeError, ValueError):
        last = FULL_DEFAULT_SEC
    return max(0.0, min(float(FULL_WAIT_SEC), TASK_LIMIT_SEC - TASK_SPARE_SEC - 1.25 * last))


def _full_dropped(held: str, waited_sec: float = None) -> int:
    """The nightly full run found the lock still taken after its whole wait. Never silent: the line goes to logs/test_sweep.log and to assistant, the exit code is 3,
    and the mark left behind (see run) makes the holder run the full set itself when it is done."""
    waited_sec = float(FULL_WAIT_SEC if waited_sec is None else waited_sec)
    msg = ("Ночной ПОЛНЫЙ прогон тестов не стартовал: замок прогона держит чужой процесс (%s), а ждать больше %.0f мин нельзя (у задачи лимит час). Метка оставлена: держатель замка пойдёт полным прогоном сам, когда закончит."
           % (held, waited_sec / 60.0))
    print("[тесты/full] " + msg, flush=True)
    try:
        with open(os.path.join(ROOT, "logs", "test_sweep.log"), "a", encoding="utf-8") as fh:
            fh.write("[%s] %s\n" % (dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except OSError:
        pass
    stan_alert.notify("test_sweep.py", msg, severity="warn")
    return 3


def run(mode: str, quiet: bool = False, sleep=time.sleep, now=time.time) -> int:
    held = _lock_held()
    budget = full_wait_budget() if mode == "full" else 0.0
    if held and mode == "full":
        # 06.10.2026: the nightly full run (04:10) used to take the branch below and be DROPPED - a commit at 04:08 had started a fast run, the full run printed
        # its line into the void of pythonw, exited 0, and the red record of the day before (seven tests, already fixed) stayed in test_state.json for another day.
        print(f"[тесты/full] замок держит чужой прогон ({held}) - жду его до {budget / 60.0:.0f} мин", flush=True)
        held = _wait_for_lock(budget, FULL_POLL_SEC, sleep=sleep, now=now)
    if held:
        _note_rerun(mode)
        if mode == "full":
            return _full_dropped(held, budget)
        print(f"[тесты/{mode}] прогон уже идёт ({held}) - этот пропускаю; он повторит"
              " прогон для нового HEAD, когда закончит")
        return 0
    _lock_take(mode)
    try:
        rc = _run_locked(mode, quiet)
        full_done = mode == "full"
        # ПОВТОР ДЛЯ СДВИНУВШЕГОСЯ HEAD: пока лежит метка и HEAD не тот, что проверен
        for _ in range(3):
            wants = _take_rerun()
            if wants is None:
                break
            if "full" in wants and not full_done:
                print(f"[тесты/{mode}] пока шёл прогон, просили ПОЛНЫЙ - иду им")
                _lock_take("full")                              # every pass restarts the clock of the stale rule (06.10: three passes of one holder outlived the 30 minutes)
                rc = _run_locked("full", quiet)
                full_done = True
                continue
            if _head() == _last_tested_head():
                break
            print(f"[тесты/{mode}] HEAD сдвинулся во время прогона - повторяю для него")
            # the repeat is the per-commit trace (pre-commit reads the 'fast' record), whatever mode held the lock: after a half-hour full run a second one for
            # every commit that arrived meanwhile would run for hours and hit the scheduled task's one-hour limit
            _lock_take("fast")
            rc = _run_locked("fast", quiet)
        return rc
    finally:
        _lock_drop()


UNNAMED_TAIL = os.path.join("logs", "test_sweep_unnamed.log")


def save_unnamed_tail(out: str, mode: str, head: str, rc: int, path: str | None = None,
                      keep: int = 6000) -> str:
    """Append the last `keep` characters of a red run that named no failed test (T-484 item 4) to
    logs/test_sweep_unnamed.log with a header, and return the path relative to ROOT for the alarm line."""
    rel = path or UNNAMED_TAIL
    full = rel if os.path.isabs(rel) else os.path.join(ROOT, rel)
    try:
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "a", encoding="utf-8") as fh:
            fh.write("===== %s mode=%s commit=%s rc=%s\n%s\n" % (
                dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), mode, (head or "?")[:12], rc, out[-keep:]))
    except OSError:
        pass
    return rel


def _last_tested_head() -> str:
    try:
        with open(STATE, encoding="utf-8") as fh:
            return str((json.load(fh).get("fast") or {}).get("commit") or "")[:12]
    except (OSError, ValueError):
        return ""


def _run_locked(mode: str, quiet: bool = False) -> int:
    head = _head()
    argv = [sys.executable, "-X", "utf8", "-m", "pytest", "tests/", "-q"]
    if mode == "fast":
        argv += ["-m", "guard and not slow"]
    t0 = time.time()
    p = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    took = round(time.time() - t0, 1)
    out = (p.stdout or "") + (p.stderr or "")
    res = _parse(out)
    res.update({"mode": mode, "rc": p.returncode, "seconds": took,
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "commit": head})

    # ПИШЕМ ОБА РЕЖИМА, НО В РАЗНЫЕ КЛЮЧИ. Быстрый прогон идёт на каждом
    # коммите и затирал бы отметку о полном - а вопрос "когда последний раз
    # гоняли ВСЁ" как раз и есть тот, ради которого след заведён.
    state = {}
    if os.path.exists(STATE):
        try:
            with open(STATE, encoding="utf-8") as fh:
                state = json.load(fh)
        except (OSError, ValueError):
            state = {}
    state = normalize_state(state)                # T-545: the other mode's record may predate the failed/failed_first split
    state[mode] = res
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1)

    red = p.returncode != 0
    if red and not res["failed_ids"]:
        # T-484 п.4 (триаж ассистента 28.09 16:58): код не ноль, а ни одной строки FAILED - сбой сбора, импорта или
        # самого процесса. Причина жила только в последних 1500 знаках вывода хука после коммита, которые никто
        # не читает; теперь хвост лежит в файле, и строка тревоги называет его.
        res["unnamed_tail"] = save_unnamed_tail(out, mode, head, p.returncode)
        state[mode] = res
        with open(STATE, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=1)
    rerun_lines = []
    if red and res["failed_ids"]:
        # ПОВТОР УПАВШИХ, а не всего набора: 08.09 за одно утро три РАЗНЫХ
        # стража покраснели под нагрузкой фермы и стоили трёх циклов коммита
        # по 4-10 минут каждый, а на повторе все трое проходили.
        flaky, still = _rerun(res["failed_ids"])
        note_flaky(flaky, mode, why=first_failure_why(out, flaky))
        red, rerun_lines = apply_rerun(res, flaky, still, flaky_history())
        state[mode] = res
        with open(STATE, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=1)
    if red or rerun_lines or not quiet:
        print(f"[тесты/{mode}] {res['passed'] or 0} прошли, "
              f"{res['failed'] or 0} упали, {res['seconds']} с")
    for ln in rerun_lines:
        print(ln)
    if red:
        for t in res["failed_ids"]:
            print(f"   КРАСНЫЙ {t}")
        if not res["failed_ids"]:
            print(out[-1500:])
        # Ночной прогон должен КРИЧАТЬ: его никто не смотрит по своей воле.
        # T-483 (28.09.2026): крик - это текст ассистенту через scripts/stan_alert.py,
        # голос alert_user.ps1 - его запасной путь; notify() не бросает, а
        # "lost" значит, что отказали оба пути.
        if mode == "full":
            got = stan_alert.notify("test_sweep.py", f"Ночные тесты: {res['failed']} красных",
                                    severity="crit")
            if got == "lost":
                exc = "stan_alert -> lost (logs/stan_alert.log)"
                # ПОДПИСЬ ОБЯЗАНА СОВПАСТЬ С ТОЙ, ЧТО ИЩЕТ СТОРОЖ КАНАЛА
                # (health_sweep.check_alert_channel). Раньше здесь стоял
                # голый pass, и цепочка рвалась дважды: крик не звучал И
                # его отказ никуда не писался. Ревью 31.08 намерило цену -
                # три красных теста простояли 35 часов и 15 коммитов, а
                # единственным читателем красноты остался брифинг при старте
                # сессии, то есть человек.
                # Тот же вызов уже падал по таймауту 23.08 (T-141), с тем же
                # timeout=30 - значит отказ здесь не гипотетический.
                print("alert_user.ps1 itself failed: %r" % (exc,),
                      flush=True)
                try:
                    with open(os.path.join(ROOT, "logs", "test_sweep.log"),
                              "a", encoding="utf-8") as fh:
                        fh.write("[%s] alert_user.ps1 itself failed: %r"
                                 % (dt.datetime.now().strftime(
                                     "%Y-%m-%d %H:%M:%S"), exc) + chr(10))
                except OSError:
                    pass
    return p.returncode


def status() -> int:
    if not os.path.exists(STATE):
        print("следа нет: полный прогон ещё ни разу не записывался")
        return 1
    with open(STATE, encoding="utf-8") as fh:
        state = json.load(fh)
    for mode in ("fast", "full"):
        r = state.get(mode)
        if not r:
            print(f"  {mode:5s}: не запускался")
            continue
        mark = "ВСЁ ЗЕЛЁНОЕ" if r.get("rc") == 0 else f"КРАСНЫХ {r.get('failed') or '?'}"
        print(f"  {mode:5s}: {r.get('at')}  {r.get('passed')} прошли, "
              f"{r.get('seconds')} с  - {mark}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--fast", action="store_true",
                   help="только guard-тесты без slow - на каждый коммит")
    g.add_argument("--full", action="store_true", help="весь набор - ночью")
    g.add_argument("--status", action="store_true", help="показать след")
    g.add_argument("--trace-check", action="store_true",
                   help="T-326: судить след guard-прогона против HEAD (для pre-commit)")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--quiet", action="store_true",
                    help="молчать, пока всё зелёное")
    a = ap.parse_args(argv)
    if a.status:
        return status()
    if a.trace_check:
        return trace_check()
    if a.self_test:
        return self_test()
    # the repository's own config is repaired before and after every run (29.09: a self-test under a hook's GIT_DIR left the
    # main repo with core.bare = true twice; scripts/repo_config_guard.py touches only the two known poisons). 04.10: also from a
    # linked worktree - the config is shared, and a sweep started by a commit made in a worktree used to leave it unhealed
    import repo_config_guard as G
    G.repair()
    try:
        return run("fast" if a.fast else "full", quiet=a.quiet)
    finally:
        G.repair()


if __name__ == "__main__":
    sys.exit(main())
