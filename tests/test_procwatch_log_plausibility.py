# -*- coding: utf-8 -*-
"""T-088, вторая половина: брифинг вешал на прогон ЧУЖОЙ лог.

`guess_log` подбирает лог по вхождению имени скрипта, и `walk_forward`
подходит к `walk_forward_xauusd.log`. Живому прогону по EURCAD брифинг выдавал
золотой лог 17-суточной давности и печатал «молчит, последняя запись 17 сут
назад» - то есть сам рисовал молчаливый затык на здоровом прогоне. Это тот же
класс, что и слепота run_health: прибор отвечает уверенно и неправильно.

Проверка одна и дешёвая: лог, в который писали ДО рождения процесса, не может
быть его логом.
"""
import os
import time

from python_bridge import procwatch


def _log(tmp_path, name, mtime):
    p = tmp_path / name
    p.write_text("x", encoding="utf-8")
    os.utime(p, (mtime, mtime))
    return str(p)


CMD = "python.exe -X utf8 scripts/walk_forward.py EURCAD 2022-01-01 2026-07-01"


def test_a_log_older_than_the_process_is_not_its_log(tmp_path):
    started = time.time()
    _log(tmp_path, "walk_forward_xauusd.log", started - 17 * 24 * 3600)
    assert procwatch.guess_log(CMD, str(tmp_path), started_at=started) is None


def test_a_log_written_since_the_start_is_accepted(tmp_path):
    started = time.time() - 3600
    fresh = _log(tmp_path, "walk_forward_eurcad.log", time.time())
    assert procwatch.guess_log(CMD, str(tmp_path), started_at=started) == fresh


def test_a_log_created_just_before_the_start_still_counts(tmp_path):
    """Перенаправление создаёт файл за мгновение ДО запуска - иначе честный
    лог отбрасывался бы у каждого прогона."""
    started = time.time()
    fresh = _log(tmp_path, "walk_forward_eurcad.log", started - 5)
    assert procwatch.guess_log(CMD, str(tmp_path), started_at=started) == fresh


def test_without_a_start_time_the_old_behaviour_is_kept(tmp_path):
    """Обратная совместимость: вызов без started_at не должен молча менять
    ответ у тех, кто зовёт функцию по-старому."""
    old = _log(tmp_path, "walk_forward_xauusd.log", time.time() - 17 * 24 * 3600)
    assert procwatch.guess_log(CMD, str(tmp_path)) == old


def test_the_freshest_plausible_candidate_wins(tmp_path):
    started = time.time() - 7200
    _log(tmp_path, "walk_forward_xauusd.log", started + 60)
    newest = _log(tmp_path, "walk_forward_eurcad.log", started + 3600)
    assert procwatch.guess_log(CMD, str(tmp_path), started_at=started) == newest
