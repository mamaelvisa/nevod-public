# -*- coding: utf-8 -*-
"""T-066: в тик-кэше не остаётся производного без первичного файла.

ЗАЧЕМ. Уборка сносит .parquet, а прилипшее к нему оставляет: .sha256,
.quality.json, mmap-сайдкары, .prev_holey. Обычно это мелочь, но не всегда -
замер 21.08 нашёл 1.89 ГБ, из них 1.93 приходилось на два .prev_holey от
27-28.07. Это криминалистические копии, которые рефетч оставляет, когда дыры
НЕ закрылись (scripts/refetch_full_window.py:139), и они мертвы по
построению: сравнивать не с чем, свежий паркет удалён вместе со старым.
Гигабайты, которые уже никто не может прочитать.

ПОЧЕМУ ПРОВЕРКА ПО ФАКТУ, А НЕ ПО АВТОРУ. Оставителей несколько - уборка
под-окон, рефетч, ручные удаления, - и правка одного из них заведёт ту же
беду через следующего. Условие "паркета нет, а производное есть" ловит их
всех и не зависит от того, кто был автором.
"""
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "tick_cache")

# T-087: сторожит правило, которое иначе замечают только по кончившемуся диску.
pytestmark = pytest.mark.guard


#: Полный mmap-набор. Его наличие означает ЖИВОЙ срез, а не мусор.
MMAP = (".times.npy", ".bid.npy", ".ask.npy")


def orphans(cache_dir):
    """ОДИНОЧНОЕ производное, чьего .parquet больше нет.

    ПОЧЕМУ НЕ ПРОСТО "нет паркета". Первая редакция этого правила объявила
    сиротами восемь файлов EURCAD и USDCAD - и это был срез walk-forward,
    ИДУЩЕГО в ту минуту, вместе с его парой конверсии. Паркет срезу не
    нужен: движок читает mmap-сайдкары, а паркет пересекается из
    покрывающего окна, когда понадобится. Снести их значило бы убить
    работу живого прогона.

    Ошибка была бы невидимой: сухой прогон, сделанный десятью минутами
    раньше, этих файлов ещё не видел и показал бы ровно ту же чистую
    картину. Поэтому правило смотрит не на возраст и не на момент, а на
    ПОЛНОТУ набора.
    """
    out = []
    for root, _dirs, files in os.walk(cache_dir):
        have = set(files)
        for f in files:
            i = f.find(".parquet.")
            if i < 0:
                continue
            stem = f[:i + len(".parquet")]
            if os.path.exists(os.path.join(root, stem)):
                continue
            if all(stem + sfx in have for sfx in MMAP):
                continue
            out.append(os.path.join(root, f))
    return out


@pytest.mark.skipif(not os.path.isdir(CACHE), reason="тик-кэша нет в этом дереве")
def test_no_orphan_sidecars_in_the_cache():
    found = orphans(CACHE)
    assert not found, (
        "производное без своего .parquet (%d шт.): %s\n"
        "Подмести: python -X utf8 scripts/cache_gc.py --orphans --apply"
        % (len(found), ", ".join(os.path.basename(p) for p in found[:5])))


def test_the_rule_itself_can_fail(tmp_path):
    """Проверка, неспособная провалиться, равна её отсутствию.

    Здесь это особенно легко упустить: тест выше зелёный, пока кэш чист, и
    останется зелёным, если условие поиска сломается.
    """
    (tmp_path / "X_2022_2023_abc.parquet.sha256").write_text("x")
    assert orphans(str(tmp_path)), "одиночное производное не найдено"

    (tmp_path / "X_2022_2023_abc.parquet").write_text("y")
    assert not orphans(str(tmp_path)), "производное при живом паркете названо сиротой"


def test_a_live_slice_is_not_an_orphan(tmp_path):
    """ГЛАВНАЯ проверка этого файла, и она про НЕ-удаление.

    Полный mmap-набор без паркета - это срез, который читает живой прогон.
    Первая редакция правила назвала такой набор мусором и предложила снести
    восемь файлов идущего walk-forward.
    """
    stem = "EURCAD_2024-01-01_2024-07-22_abc.parquet"
    for sfx in MMAP + (".quality.json",):
        (tmp_path / (stem + sfx)).write_text("x")
    assert not orphans(str(tmp_path)), "живой срез назван сиротой"

    # а без одного из трёх это уже обломок
    (tmp_path / (stem + ".bid.npy")).unlink()
    assert orphans(str(tmp_path)), "неполный набор не опознан как обломок"


def test_the_janitor_offers_the_sweep():
    """Правило без вызывающего равно отсутствию правила.

    Тест выше только КРИЧИТ; убирать обязан дворник, и режим должен у него
    существовать - иначе сообщение отсылает к несуществующей команде.
    """
    src = open(os.path.join(ROOT, "scripts", "cache_gc.py"),
               encoding="utf-8").read()
    assert '"--orphans"' in src, "у дворника нет режима --orphans"
    assert 'sys.argv[3] == "orphans"' in src, (
        "флаг есть, а ветки исполнения нет - режим будет молча ничего не делать")
