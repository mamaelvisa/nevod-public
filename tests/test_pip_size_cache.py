# -*- coding: utf-8 -*-
"""T-123: сорванное чтение pip_sizes.json не стирает чужие символы.

ЧТО СЛУЧИЛОСЬ 21.08. `save_pip_size` читает файл, добавляет свой символ и
пишет атомарно - и это верно. Но у чтения есть ветка
`except (json.JSONDecodeError, OSError): data = {}`, поставленная 08.07 против
ТОРНОГО файла. После неё воркер честно и атомарно записывает словарь из ОДНОГО
символа поверх накопленных: сорванное ЧТЕНИЕ превращается в УДАЛЕНИЕ чужих
данных.

Ровно это и произошло: файл, где жили девять символов, стал
{"AUDUSD": 0.0001}, и вместе с остальными пропал pip size ЭТАЛОННОГО EURUSD -
своего каталога спецификации у него нет, значение жило только здесь. Потеря
молчаливая: ни один прогон не упал, упала через час самопроверка чужого
прибора.

ПРАВИЛЬНОЕ ПОВЕДЕНИЕ - НЕ ПИСАТЬ. Кэш идемпотентен, следующий воркер запишет
своё значение заново; а вот стёртые чужие символы не вернёт никто. Пропущенная
запись стоит одного лишнего обращения к MT5, стёртый файл - неизмеримого
символа на машине, которая MT5 не видит.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import tick_cache  # noqa: E402

# T-087: стережёт кэш, без которого символ нечем отмерить на машине без MT5.
pytestmark = pytest.mark.guard


def read(d):
    with open(os.path.join(d, "pip_sizes.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_normal_save_accumulates(tmp_path):
    """Поведение, которое обязано сохраниться: символ добавляется к прочим."""
    d = str(tmp_path)
    tick_cache.save_pip_size("EURUSD", 0.0001, cache_dir=d)
    tick_cache.save_pip_size("GBPJPY", 0.01, cache_dir=d)
    assert read(d) == {"EURUSD": 0.0001, "GBPJPY": 0.01}


def test_a_torn_file_does_not_erase_the_others(tmp_path):
    """ТОТ САМЫЙ случай: файл нечитаем, а в нём девять символов.

    Проверяется НЕ то, что запись прошла, а то, что прежнее содержимое
    ОСТАЛОСЬ. Битый файл здесь имитирует торн: на диске он выглядит как
    мусор, но это мусор ВМЕСТО данных, а не вместо пустоты.
    """
    d = str(tmp_path)
    path = os.path.join(d, "pip_sizes.json")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write('{"EURUSD": 0.0001, "GBPJPY": 0.01, "усечено')  # торн
    before = open(path, encoding="utf-8").read()

    tick_cache.save_pip_size("AUDUSD", 0.0001, cache_dir=d)

    after = open(path, encoding="utf-8").read()
    assert after == before, (
        "сорванное чтение переписало файл - значит остальные символы стёрты")


def test_an_empty_file_is_not_a_licence_to_wipe(tmp_path):
    """Пустой файл - это тоже сорванное чтение, а не «символов не было».

    Открытый на запись, но ещё не заполненный файл соседа выглядит именно
    так, и это ровно тот момент гонки, из-за которого ветка except и
    появилась 08.07.
    """
    d = str(tmp_path)
    path = os.path.join(d, "pip_sizes.json")
    open(path, "w").close()

    tick_cache.save_pip_size("AUDUSD", 0.0001, cache_dir=d)

    assert os.path.getsize(path) == 0, (
        "пустой файл переписан одним символом - в гонке это стирание соседа")


def test_a_missing_file_is_created(tmp_path):
    """Отсутствие файла - НЕ сорванное чтение: тут писать можно и нужно.

    Иначе починка обернулась бы тем, что кэш никогда не заводится.
    """
    d = str(tmp_path)
    tick_cache.save_pip_size("EURUSD", 0.0001, cache_dir=d)
    assert read(d) == {"EURUSD": 0.0001}


def test_the_failure_is_not_silent(tmp_path, capsys):
    """Пропущенная запись обязана быть ВИДНА.

    Молчаливый пропуск лечит потерю данных, но заводит вторую беду того же
    класса: навсегда испорченный файл перестал бы обновляться, и никто бы
    не узнал.
    """
    d = str(tmp_path)
    with open(os.path.join(d, "pip_sizes.json"), "w", encoding="utf-8") as fh:
        fh.write("{битый")
    tick_cache.save_pip_size("AUDUSD", 0.0001, cache_dir=d)
    said = capsys.readouterr()
    assert "pip_sizes" in (said.out + said.err), (
        "запись пропущена молча - о непрочитанном кэше никто не узнает")
