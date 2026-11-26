# -*- coding: utf-8 -*-
"""T-116: путь перед двоеточием разрешается целиком, а не без расширения.

ЗАЧЕМ ТЕСТ, А НЕ ГЛАЗА. Пост-коммитная сверка утверждений ничего не
блокирует по построению - вся её ценность в том, что КРАСНАЯ строка значит
красное. Ложный красный не просто бесполезен, он изнашивает сигнал: отчёт, в
котором каждая вторая находка ложная, закрывают не читая (этим же кончилась
T-094). Регрессия здесь бесшумна - регулярка продолжит находить ПОЧТИ тот же
путь, - поэтому проверка нужна в обе стороны.

ЧТО БЫЛО. Хвост `(?![\\w:])` запрещал двоеточие после пути. Он берёг форму
file.py:42 от кражи, но у формы file.py: (двоеточие без номера - обычная
пунктуация в прозе) полное совпадение отвергалось, регулярка ОТСТУПАЛА и
брала путь без расширения. Живой пример 20.08: строка про
tests/test_live_depth_cutoff.py: давала красное "путь
tests/test_live_depth_cutoff НЕ СУЩЕСТВУЕТ" при существующем файле.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import verify_claims as V  # noqa: E402

# T-087: сторожит прибор, чьи ложные срабатывания гасят весь отчёт.
pytestmark = pytest.mark.guard


def paths(text):
    return [m.group(1) for m in V._RE_PATH.finditer(text)]


def filelines(text):
    return [(m.group(1), m.group(2)) for m in V._RE_FILELINE.finditer(text)]


def test_colon_without_a_line_number_keeps_the_extension():
    """ТОТ САМЫЙ случай, ради которого заведена задача."""
    text = "together with tests/test_live_depth_cutoff.py:"
    assert paths(text) == ["tests/test_live_depth_cutoff.py"]


def test_a_real_file_reference_still_resolves():
    """Проверка на отказ: путь обязан РАЗРЕШАТЬСЯ, а не просто совпадать."""
    text = "см. scripts/verify_claims.py: там регулярка"
    (p,) = paths(text)
    assert V.check_path(p).verdict == V.OK, "существующий файл назван несуществующим"


def test_file_line_form_still_carries_the_line_number():
    """Вторая сторона: починка не должна съесть полезное поведение.

    Форма file.py:42 обязана и дальше разбираться КАК ССЫЛКА НА СТРОКУ -
    иначе номер строки перестанет проверяться, и сверка станет мягче там,
    где она как раз строга.
    """
    assert filelines("см. scripts/verify_claims.py:51 - там регулярка") == [
        ("scripts/verify_claims.py", "51")]


def test_the_line_form_is_not_stolen_by_the_bare_path():
    """Усечённое совпадение не должно доживать до проверки.

    Регулярка пути может отступить на `scripts/verify_claims` (без
    расширения), но вызывающий гасит его спаном формы file:line. Проверяется
    именно КОНЕЧНЫЙ результат разбора, а не промежуточная регулярка.
    """
    claims, _n = V.collect("см. scripts/verify_claims.py:51 - там регулярка")
    bad = [c.text for c in claims if c.verdict == V.BAD]
    assert not bad, "усечённый путь дожил до отчёта: " + str(bad)


def test_an_unknown_extension_before_a_line_number_is_not_truncated():
    """Расширения вне списка формы file:line тоже не должны усекаться.

    `.txt` не входит в _RE_FILELINE, поэтому спан не гасится - и без
    запрета `(?!\\.\\w)` регулярка пути отступила бы на `docs/foo`,
    выдав красное про путь, которого никто не писал.
    """
    assert "docs/foo" not in paths("см. docs/foo.txt:5")


def test_the_pattern_itself_can_fail():
    """Проверка, неспособная провалиться, равна её отсутствию."""
    assert paths("файл docs/FINDINGS.md несёт вывод") == ["docs/FINDINGS.md"]
    assert paths("здесь путей нет вовсе") == []
