# -*- coding: utf-8 -*-
"""Куда уходит счёт тикета, и занята ли ферма (T-098).

Проверка приёмки задачи дословно: тикет с "remote": true и machines: ['local']
обязан в выводе ОТЛИЧАТЬСЯ от честно локального. 16.08 он не отличался, сессия
прочла machines у двух живых тикетов, вывела «оба локальные» и едва не
обесточила FARMNODE, на котором в ту минуту шли три remote_worker.

Второй вопрос отдельно и намеренно: НАМЕРЕНИЕ (аргументы тикета) и ФАКТ (лог
тикета, строки [mem-calibration] ... where=remote) - разные вещи, и прибор,
отвечающий на них одним числом, снова сделал бы «занята ли ферма» вопросом
доверия к пометке.
"""
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.manager import where_compute as WC  # noqa: E402

# T-087: стережёт прибор, по которому решают про обесточивание фермы.
pytestmark = pytest.mark.guard


class _T:
    def __init__(self, args):
        self.args = args


def test_plain_local_ticket():
    assert WC.targets(_T({"symbol": "EURUSD"})) == ["локально"]
    assert WC.label(_T({"symbol": "EURUSD"})) == "локально"


def test_the_acceptance_case_machines_local_but_remote_true():
    """Тот самый тикет 16.08: machines говорит local, аргументы - ферма."""
    hybrid = _T({"symbol": "EURCAD", "remote": True, "remote_max_workers": 3})
    assert WC.label(hybrid) == "локально+ферма"
    assert WC.label(hybrid) != WC.label(_T({"symbol": "EURCAD"}))


def test_remote_false_is_not_remote():
    """`remote: false` - это ЧЕСТНО локальный тикет, а не «поле есть»."""
    assert WC.targets(_T({"remote": False})) == ["локально"]
    assert WC.targets(_T({"remote_max_workers": 0})) == ["локально"]


def test_cmd_ticket_is_judged_by_its_argv():
    """У универсального `cmd` ключей нет вовсе - судить можно только по argv."""
    remote = _T({"argv": ["python", "-m", "python_bridge.optimize_supervisor_config_fast",
                          "EURUSD", "--remote-host", "worker@192.0.2.40"]})
    local = _T({"argv": ["python", "-X", "utf8", "scripts/t102_cutoff_sweep.py",
                         "--workers", "2"]})
    assert WC.label(remote) == "локально+ферма"
    assert WC.label(local) == "локально"


def test_bare_remote_flag_reads_as_farm():
    """T-171: голый `--remote` (весь класс sweep-драйверов) - это ферма.

    Живой тикет 20260826_205520_daa9ca шёл как
    `t169_mts_ladder.py --remote --workers 2` и подписывался «локально»."""
    bare = _T({"argv": ["python", "-X", "utf8", "scripts/t169_mts_ladder.py",
                        "--remote", "--workers", "2"]})
    eq = _T({"argv": ["python", "scripts/t131_noloss_sweep.py", "--remote=1"]})
    assert WC.label(bare) == "локально+ферма"
    assert WC.label(eq) == "локально+ферма"


def test_negated_remote_flags_stay_local():
    """Матч по ТОКЕНУ, не подстроке: `--no-remote` и `--remote-off` локальны,
    хотя содержат подстроку `--remote`. Подстрочный матч подписал бы их
    фермерскими - ровно та ложь, от которой T-098 заводился, но наоборот."""
    for flag in ("--no-remote", "--remote-off", "--remote-disabled"):
        t = _T({"argv": ["python", "scripts/some_sweep.py", flag, "--workers", "2"]})
        assert WC.label(t) == "локально", flag


def _log(tmp_path, name, lines, age_s=0.0):
    p = tmp_path / f"{name}.log"
    p.write_text("\n".join(lines), encoding="utf-8")
    if age_s:
        t = time.time() - age_s
        os.utime(p, (t, t))
    return p


def test_farm_evidence_sees_a_remote_trial(tmp_path):
    _log(tmp_path, "20260817_000000_aaaaaa",
         ["[mem-calibration] run=1 estimated_memory_mb=100 where=remote",
          "[mem-calibration] run=2 estimated_memory_mb=100 where=local"])
    ev = WC.farm_evidence(str(tmp_path))
    assert len(ev) == 1 and ev[0]["remote"] == 1 and ev[0]["local"] == 1
    assert "ФЕРМА ЗАНЯТА" in WC.render_farm(ev)


def test_farm_evidence_ignores_a_stale_log(tmp_path):
    """Улика двухдневной давности не отвечает на вопрос «прямо сейчас»."""
    _log(tmp_path, "20260815_000000_bbbbbb",
         ["[mem-calibration] run=1 where=remote"], age_s=2 * 86400)
    assert WC.farm_evidence(str(tmp_path)) == []


def test_local_only_log_does_not_read_as_busy(tmp_path):
    _log(tmp_path, "20260817_000000_cccccc",
         ["[mem-calibration] run=1 where=local",
          "[mem-calibration] run=2 where=local"])
    ev = WC.farm_evidence(str(tmp_path))
    assert ev and ev[0]["remote"] == 0
    text = WC.render_farm(ev)
    assert "ФЕРМА ЗАНЯТА" not in text
    assert "не ушло ни одного испытания" in text


def test_silence_is_reported_as_silence_not_as_free(tmp_path):
    """«Улик нет» и «ферма свободна» - разные утверждения.

    Тут это важнее обычного: улику пишут только кампании, поэтому пустой ответ
    НЕ доказывает, что на FARMNODE ничего нет. Прибор, сказавший бы «свободна»,
    вернул бы ровно ту уверенность, которая 16.08 чуть не выключила ферму.
    """
    text = WC.render_farm(WC.farm_evidence(str(tmp_path)))
    assert "НЕЧЕГО" in text
    assert "НЕ значит" in text
    assert "свободна" not in text.replace("«ферма свободна»", "")
