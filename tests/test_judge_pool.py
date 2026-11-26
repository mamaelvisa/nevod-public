# -*- coding: utf-8 -*-
"""T-198: планировщик судов - параллель без гонки за рабочий каталог.

ЧТО ЗДЕСЬ СТЕРЕЖЁТСЯ, и почему это guard. Судья держит рабочий каталог
scratch/t159_<SYMBOL>: два суда ОДНОГО символа его делят, и это готовая
гонка - не «маловероятная», а обязательная при K > 1. Планировщик обязан
её исключать сам; проверить это чтением кода нельзя, только запуском с
часами (в этом проекте уже шесть раз за сутки проверка находила ошибку в
себе самой ЗАПУСКОМ, ни разу - чтением).

Второе утверждение не менее важно: K=1 обязан звать судью БУКВА В БУКВУ
так же, как звал последовательный цикл до T-198 - тот же argv (без среза
--local-workers) и тот же порядок. Иначе «параллель по умолчанию
выключена» - обещание, а не факт.

Судья здесь не запускается ни разу: пусковая функция ВПРЫСКИВАЕТСЯ
(launcher=), подделки спят 0.05 с и сами отмечают свои старт и конец.
"""
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import judge_pool                                          # noqa: E402

# T-087: стережёт прибор - планировщик, которым гоняются суды.
pytestmark = pytest.mark.guard

SLEEP = 0.05


class FakeLauncher(object):
    """Пусковая заглушка: пишет в лог, спит, отмечает свои границы."""

    def __init__(self, fail_tags=()):
        self.fail_tags = set(fail_tags)
        self.calls = []        # argv в порядке запуска
        self.spans = []        # (tag, символ, старт, конец)
        self.lock = threading.Lock()

    def tag(self, cmd):
        return cmd[1]

    def __call__(self, cmd, cwd, log_fh):
        tag = self.tag(cmd)
        with self.lock:
            self.calls.append(list(cmd))
            span = [tag, cmd[2], time.time(), None]
            self.spans.append(span)
        log_fh.write(("суд %s: строка вывода\n" % tag).encode("utf-8"))
        time.sleep(SLEEP)
        with self.lock:
            span[3] = time.time()
        return 7 if tag in self.fail_tags else 0


def jobs_of(spec, local_workers="2"):
    """spec: список (символ, имя) -> задания с argv судьи-образца."""
    out = []
    for sym, name in spec:
        tag = "%s-%s" % (sym, name)
        out.append(judge_pool.Job(
            sym, name,
            ["judge.py", tag, sym, "--local-workers", local_workers]))
    return out


def test_k1_keeps_order_and_argv(tmp_path):
    """K=1: тот же порядок и тот же argv, что у цикла до T-198."""
    spec = [("EURUSD", "r2"), ("EURUSD", "r3"), ("GBPJPY", "r2"),
            ("NZDCAD", "r4")]
    jobs = jobs_of(spec)
    fake = FakeLauncher()
    res = judge_pool.run_pool(jobs, parallel=1, runner="t194",
                              log_dir=str(tmp_path), launcher=fake,
                              echo=lambda _s: None)
    assert [fake.tag(c) for c in fake.calls] == \
        ["EURUSD-r2", "EURUSD-r3", "GBPJPY-r2", "NZDCAD-r4"]
    # argv не тронут вообще: ни среза, ни добавленных флагов
    for job, call in zip(jobs, fake.calls):
        assert call == job.cmd
    assert [r["i"] for r in res] == [0, 1, 2, 3]
    assert all(r["rc"] == 0 for r in res)
    assert judge_pool.summary(res, echo=lambda _s: None) == 0


def test_k1_leaves_local_workers_alone():
    """K=1 не трогает --local-workers - это и есть «как было»."""
    cmd = ["judge.py", "--v2-judge", "cat", "--local-workers", "2"]
    assert judge_pool.clamp_local_workers(cmd, 1) == cmd


@pytest.mark.parametrize("given,want", [
    (["j", "--local-workers", "2"], ["j", "--local-workers", "1"]),
    (["j", "--local-workers", "8"], ["j", "--local-workers", "1"]),
    (["j", "--local-workers", "0"], ["j", "--local-workers", "0"]),
    (["j", "--local-workers=4"], ["j", "--local-workers=1"]),
    (["j", "--remote"], ["j", "--remote", "--local-workers", "1"]),
])
def test_local_workers_clamped_when_parallel(given, want):
    """K > 1: локальных воркеров не больше одного на суд (правило 02.09).

    Ноль остаётся нулём - это не «меньше единицы», это «весь счёт на ферме».
    Суд, не назвавший флаг, получает его явно: свой умолчальный 2 у судьи.
    """
    assert judge_pool.clamp_local_workers(given, 3) == want


def test_same_symbol_never_overlaps(tmp_path):
    """K=3: два суда одного символа не пересекаются во времени.

    Проверяется ЧАСАМИ подделок, а не намерением планировщика.
    """
    spec = [("EURUSD", "r2"), ("EURUSD", "r3"), ("EURUSD", "r4"),
            ("GBPJPY", "r2"), ("GBPJPY", "r3"), ("NZDCAD", "r2"),
            ("AUDCAD", "r2")]
    fake = FakeLauncher()
    res = judge_pool.run_pool(jobs_of(spec), parallel=3, runner="t194",
                              log_dir=str(tmp_path), launcher=fake,
                              echo=lambda _s: None)
    assert len(fake.spans) == len(spec)
    by_symbol = {}
    for _tag, sym, a, b in fake.spans:
        assert b is not None
        by_symbol.setdefault(sym, []).append((a, b))
    for sym, spans in by_symbol.items():
        spans.sort()
        for (_a0, b0), (a1, _b1) in zip(spans, spans[1:]):
            assert b0 <= a1, "суды символа %s пересеклись: %s" % (sym, spans)
    # ПАРАЛЛЕЛЬ ДОКАЗЫВАЕТСЯ НАЛОЖЕНИЕМ ОТРЕЗКОВ, А НЕ СЕКУНДОМЕРОМ (T-267, 11.09).
    # Прежняя редакция требовала `wall < 0.315 с`, то есть меряла УСПЕВАНИЕ машины:
    # на загруженной ферме планировщик потоков легко выходит за этот порог при
    # совершенно правильном поведении пула - страж просил второй шанс три раза за
    # неделю и обесценивал весь набор. Наложение отрезков детерминировано: оно
    # записано в самих подделках и не зависит от того, чем занята машина.
    points = sorted([(a, 1) for _t, _s, a, _b in fake.spans] +
                    [(b, -1) for _t, _s, _a, b in fake.spans])
    cur = peak = 0
    for _t, delta in points:
        cur += delta
        peak = max(peak, cur)
    assert peak >= 2, "пул не наложил ни одной пары судов - параллели не было"
    assert peak <= 3, "пул превысил свой потолок в 3: %d" % peak
    assert all(r["rc"] == 0 for r in res)
    # срез локальных воркеров виден в фактическом argv запуска
    for call in fake.calls:
        assert call[-2:] == ["--local-workers", "1"]


def test_parallel_of_one_symbol_is_effectively_sequential(tmp_path):
    """Все суды одного символа при K=4 всё равно идут по одному."""
    spec = [("EURUSD", "r%d" % k) for k in (2, 3, 4)]
    fake = FakeLauncher()
    judge_pool.run_pool(jobs_of(spec), parallel=4, runner="t194",
                        log_dir=str(tmp_path), launcher=fake,
                        echo=lambda _s: None)
    spans = sorted((a, b) for _t, _s, a, b in fake.spans)
    for (_a0, b0), (a1, _b1) in zip(spans, spans[1:]):
        assert b0 <= a1
    assert [fake.tag(c) for c in fake.calls] == \
        ["EURUSD-r2", "EURUSD-r3", "EURUSD-r4"]


def test_failure_named_and_exit_code_nonzero(tmp_path):
    """Упавший суд не валит остальных, назван поимённо, код возврата не ноль."""
    spec = [("EURUSD", "r2"), ("GBPJPY", "r2"), ("NZDCAD", "r2")]
    fake = FakeLauncher(fail_tags=["GBPJPY-r2"])
    lines = []
    res = judge_pool.run_pool(jobs_of(spec), parallel=2, runner="t194",
                              log_dir=str(tmp_path), launcher=fake,
                              echo=lines.append)
    assert len(fake.calls) == 3          # соседи отработали
    rc = judge_pool.summary(res, echo=lines.append)
    assert rc == 1
    text = "\n".join(lines)
    assert "с ошибкой 1" in text
    assert "GBPJPY" in text and "rc=7" in text
    bad = [r for r in res if r["rc"]]
    assert len(bad) == 1 and bad[0]["symbol"] == "GBPJPY"


def test_launcher_exception_becomes_a_failed_job(tmp_path):
    """Отказ ЗАПУСКА - тоже отказ суда, а не молча потерянное задание."""
    def boom(cmd, cwd, log_fh):
        raise OSError("нет такого файла")

    res = judge_pool.run_pool(jobs_of([("EURUSD", "r2")]), parallel=2,
                              runner="t194", log_dir=str(tmp_path),
                              launcher=boom, echo=lambda _s: None)
    assert res[0]["rc"] != 0
    assert judge_pool.summary(res, echo=lambda _s: None) == 1


def test_log_file_per_job(tmp_path):
    """У каждого суда свой лог, и в нём его вывод, а не соседский."""
    spec = [("EURUSD", "r2"), ("EURUSD", "r3"), ("GBPJPY", "r2")]
    fake = FakeLauncher()
    res = judge_pool.run_pool(jobs_of(spec), parallel=2, runner="t194",
                              log_dir=str(tmp_path), launcher=fake,
                              echo=lambda _s: None)
    paths = [r["log"] for r in res]
    assert len(set(paths)) == 3
    for r, (sym, name) in zip(res, spec):
        assert os.path.basename(r["log"]) == "t194_%s_%s.log" % (sym, name)
        with open(r["log"], encoding="utf-8") as fh:
            body = fh.read()
        assert "суд %s-%s: строка вывода" % (sym, name) in body
        assert body.startswith("# ")     # шапка: название и argv запуска


def test_progress_lines_are_russian_and_ascii_math(tmp_path):
    """По строке на старт и на конец, с секундами и кодом возврата."""
    lines = []
    judge_pool.run_pool(jobs_of([("EURUSD", "r2")]), parallel=1,
                        runner="t187", log_dir=str(tmp_path),
                        launcher=FakeLauncher(), echo=lines.append)
    text = "\n".join(lines)
    assert "СТАРТ" in text and "ГОТОВО" in text
    assert "rc=0" in text and " с," in text
    # правило CLAUDE.md: рядом с цифрами только ASCII-математика
    for bad in ("−", "×", "≈", "≤", "≥"):
        assert bad not in text


def test_tail_lines_are_picked_from_the_log(tmp_path):
    """Строки СЕМЬЯ/ОТКАЗ вытаскиваются из лога, как делал старый цикл."""
    def fake(cmd, cwd, log_fh):
        log_fh.write("шум\nСЕМЬЯ 7/9 (+120)\nещё шум\nОТКАЗ: нет карточек\n"
                     .encode("utf-8"))
        return 0

    res = judge_pool.run_pool(jobs_of([("EURUSD", "r2")]), parallel=1,
                              runner="t194", log_dir=str(tmp_path),
                              launcher=fake, tail_match=("СЕМЬЯ", "ОТКАЗ"),
                              tail_limit=2, echo=lambda _s: None)
    assert res[0]["tail"] == ["СЕМЬЯ 7/9 (+120)", "ОТКАЗ: нет карточек"]


def test_selection_for_the_mini_run():
    """--only берёт суды по имени, семье или символу; пустой отбор - ОТКАЗ."""
    jobs = [judge_pool.Job("EURUSD", "V9_EURUSD_CONS_r2", ["j"]),
            judge_pool.Job("EURUSD", "V9_EURUSD_CONS_r3", ["j"]),
            judge_pool.Job("GBPJPY", "V9_GBPJPY_CONS_r2", ["j"])]
    assert len(judge_pool.select_jobs(jobs, ())) == 3
    assert [j.name for j in judge_pool.select_jobs(jobs, ["GBPJPY"])] == \
        ["V9_GBPJPY_CONS_r2"]
    assert [j.name for j in
            judge_pool.select_jobs(jobs, ["V9_EURUSD_CONS"])] == \
        ["V9_EURUSD_CONS_r2", "V9_EURUSD_CONS_r3"]
    assert [j.name for j in
            judge_pool.select_jobs(jobs, ["V9_EURUSD_CONS_r3"])] == \
        ["V9_EURUSD_CONS_r3"]
    lines = []
    # молчание прибора не вердикт: отбор без совпадений это код 2
    assert judge_pool.print_plan(judge_pool.select_jobs(jobs, ["XAUUSD"]),
                                 echo=lines.append) == 2
    assert "ОТКАЗ" in "\n".join(lines)
    assert judge_pool.print_plan(jobs, echo=lines.append) == 0


def test_runners_build_the_same_argv_as_before():
    """Оба бегуна собирают тот же argv судьи, что и последовательный цикл."""
    import t187_run_judgments as t187
    import t194_rank_judgments as t194

    j187 = t187.build_jobs([{"catalog": "V9_EURUSD_CONS",
                             "run_id": "abcdef1234567890",
                             "objective": "consistent_income"}], False)[0]
    assert j187.cmd[:3] == [sys.executable, "-X", "utf8"]
    assert j187.cmd[3].endswith("t159_v2_judge.py")
    assert j187.cmd[4:] == ["--v2-judge", os.path.join("run_catalog",
                                                       "V9_EURUSD_CONS"),
                            "--champion", "abcdef12", "--local-workers", "2"]

    j194 = t194.build_jobs([{"family": "V9_EURUSD_CONS", "rank": 3,
                             "run_id": "abcdef1234567890",
                             "catalog": "V9_EURUSD_CONS"}], 2, True)[0]
    assert j194.cmd[4:] == ["--v2-judge", os.path.join("run_catalog",
                                                       "V9_EURUSD_CONS"),
                            "--champion", "abcdef12",
                            "--out-name", "V9_EURUSD_CONS__r3",
                            "--local-workers", "2", "--remote"]
    assert j194.name == "V9_EURUSD_CONS_r3"
