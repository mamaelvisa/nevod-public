# -*- coding: utf-8 -*-
"""T-007: лог процесса, который пишет НЕ в logs/ репозитория, находится.

ЗАЧЕМ. Живой бот - самый важный процесс на машине, когда он есть, - пишет
пульс в state_dir из собственного конфига, а guess_log смотрел только в
logs/. Итог был не «не знаем», а ХУЖЕ: детектор застоя объявлял БЕДУ каждые
двадцать минут на здоровом боте, и сторож здоровья возвращал единицу
постоянно. Тревога, которая горит всегда, перестаёт что-либо значить - и
горела она ровно на том процессе, ради которого детектор писался.

ПУТЬ БЕРЁТСЯ ИЗ КОНФИГА, А НЕ ЗАШИТ. Зашитая константа устарела бы при
первом переезде каталога и соврала бы молча; конфиг назван в командной
строке, и в нём лежит state_dir.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import procwatch as P  # noqa: E402

# T-087: сторожит прибор против самого дорогого класса ошибок проекта.
pytestmark = pytest.mark.guard


def _bot(tmp_path, with_log=True, state_dir=True):
    st = tmp_path / "bot_state"
    st.mkdir()
    if with_log:
        (st / "alerts.log").write_text("heartbeat\n", encoding="utf-8")
    cfg = tmp_path / "live_demo.json"
    cfg.write_text(json.dumps(
        {"state_dir": str(st)} if state_dir else {"symbol": "EURUSD"}),
        encoding="utf-8")
    return f"python -X utf8 scripts/live_bot_demo.py --config {cfg}"


def _same(a, b):
    """Сравнение путей, а не строк: разделители и регистр здесь не суть."""
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(
        os.path.normpath(b))


def test_the_log_is_found_through_the_config(tmp_path):
    """ТОТ САМЫЙ случай: лог живого бота лежит вне репозитория."""
    got = P.guess_log(_bot(tmp_path), log_dir=str(tmp_path / "нет_такого"))
    assert got and _same(got, str(tmp_path / "bot_state" / "alerts.log"))


def test_a_config_without_state_dir_gives_absence_not_a_guess(tmp_path):
    """Величина, которой нет, обязана выглядеть как отсутствие.

    Здесь это важнее обычного: подсунуть чужой файл значит объявить здоровый
    процесс молчащим (или наоборот - молчащий здоровым).
    """
    got = P.guess_log(_bot(tmp_path, state_dir=False),
                      log_dir=str(tmp_path / "нет_такого"))
    assert got is None


def test_a_missing_log_file_is_not_invented(tmp_path):
    """state_dir есть, а файла в нём нет - это отсутствие, а не путь."""
    got = P.guess_log(_bot(tmp_path, with_log=False),
                      log_dir=str(tmp_path / "нет_такого"))
    assert got is None


def test_a_broken_config_does_not_break_the_watcher(tmp_path):
    """Прибор наблюдения не имеет права падать из-за чужого файла."""
    cfg = tmp_path / "bad.json"
    cfg.write_text("{не json", encoding="utf-8")
    cl = f"python scripts/live_bot_demo.py --config {cfg}"
    assert P.guess_log(cl, log_dir=str(tmp_path / "нет_такого")) is None


def test_a_command_without_a_config_is_unaffected(tmp_path):
    """Обычный прогон без --config ведёт себя как прежде."""
    assert P.guess_log("python scripts/walk_forward.py EURCAD",
                       log_dir=str(tmp_path / "нет_такого")) is None


def test_the_repo_log_still_wins_when_it_exists(tmp_path):
    """Порядок не перевёрнут: свой лог в logs/ остаётся первым.

    Иначе починка увела бы обычные драйверы к чужим файлам.
    """
    logs = tmp_path / "logs"
    logs.mkdir()
    own = logs / "live_bot_demo.log"
    own.write_text("x", encoding="utf-8")
    got = P.guess_log(_bot(tmp_path), log_dir=str(logs))
    assert got and _same(got, str(own))
