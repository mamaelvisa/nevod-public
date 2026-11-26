# -*- coding: utf-8 -*-
"""T-073: карточку с урезанным payload'ом больше нельзя записать молча.

ЧТО БЫЛО. Ферма 27-28.07 писала карточки без hourly_curves - у девяти
каталогов из двадцати шести их нет ни у одной карточки. Устаревшая копия кода
не упала, а ОТДАЛА НЕПОЛНЫЙ payload, и путь записи принял его без единого
слова. Кривые в тот момент существовали: в тех же карточках лежит seismo,
который из них и считается.

ЦЕНА. Пол конфига считается из кривых, а по полу судит критерий приёмки.
Пока карточка без кривых, дедупликация кампании обязана отказываться её
переиспользовать и считать испытание ЗАНОВО - иначе хороший конфиг получит
штраф мёртвого за дефект записи месячной давности.

Утверждения ниже - об ВКЛЮЧЁННОЙ проверке, а не о том, что «ничего не
сломалось»: сторож, который умеет только пропустить, неотличим от его
отсутствия.
"""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.catalog.store import (  # noqa: E402
    MissingHourlyCurves,
    RunCatalog,
    _check_curves,
)

CURVES = {"long": {"hour_epoch": [0], "floating_close": [0.0]}}
SEISMO = {"seismo_score": 12.0}   # считается ИЗ кривых - вместе с их отсутствием это противоречие


def _cat(tmp_path) -> RunCatalog:
    return RunCatalog(str(tmp_path))


def _run(cat: RunCatalog) -> str:
    return cat.create_run(config={"grid_step_base_pips_buy": 20},
                          symbol="EURCAD", broker="x", direction="BS")


def test_truncated_payload_is_refused(tmp_path):
    """ГЛАВНОЕ: ровно тот случай, что молчал на ферме - есть сделки, нет кривых."""
    cat = _cat(tmp_path)
    try:
        rid = _run(cat)
        with pytest.raises(MissingHourlyCurves) as e:
            cat.add_test_result(rid, engine="python", period=("2026-01-01", "2026-01-20"),
                                metrics={"trades": 1304, "profit": 1.0,
                                      "seismo": SEISMO})
        assert "hourly_curves" in str(e.value)
        assert "1304" in str(e.value), "в отказе нет числа сделок - по нему и судят"
    finally:
        cat.close()


def test_a_complete_card_still_writes(tmp_path):
    """Опора: со кривыми запись обязана пройти. Без неё «отказ» выше мог бы
    означать, что сломан весь путь записи, а не что сторож различает."""
    cat = _cat(tmp_path)
    try:
        rid = _run(cat)
        cat.add_test_result(rid, engine="python", period=("2026-01-01", "2026-01-20"),
                            metrics={"trades": 1304, "profit": 1.0,
                                     "seismo": SEISMO, "hourly_curves": CURVES})
        doc = cat.load(rid) if hasattr(cat, "load") else None
    finally:
        cat.close()
    if doc is not None:
        assert doc["test_runs"][-1]["hourly_curves"] == CURVES


@pytest.mark.parametrize("engine,metrics", [
    ("mt5", {"trades": 5946, "profit": -58187.15}),          # тестер кривых не отдаёт
    ("python", {"trades": 0, "profit": 0.0}),                 # мёртвый конфиг: штраф законен
])
def test_the_two_legitimate_silences(tmp_path, engine, metrics):
    """Границы отказа названы явно, иначе сторож начнёт врать в другую сторону."""
    cat = _cat(tmp_path)
    try:
        rid = _run(cat)
        cat.add_test_result(rid, engine=engine, period=("2026-01-01", "2026-01-20"),
                            metrics=metrics)
    finally:
        cat.close()


def test_the_escape_hatch_is_a_decision_and_lands_in_the_card(tmp_path):
    """Исключение НЕ мёртвое и НЕ молчаливое: причина обязана оказаться в
    карточке, чтобы дедупликация отличила «урезано сбоем» (пересчитать стоит)
    от «этот писатель кривых не делает» (пересчёт даст ту же карточку)."""
    cat = _cat(tmp_path)
    try:
        rid = _run(cat)
        cat.add_test_result(rid, engine="python", period=("2026-01-01", "2026-01-20"),
                            metrics={"trades": 1304, "profit": 1.0,
                                     "seismo": SEISMO},
                            curves_omitted_reason="этот путь кривых не считает")
        doc = cat.load(rid) if hasattr(cat, "load") else None
    finally:
        cat.close()
    if doc is not None:
        assert doc["test_runs"][-1]["curves_omitted_reason"] == "этот путь кривых не считает"


def test_guard_helper_is_the_thing_being_tested():
    """Прямая проверка предиката - без каталога, чтобы отказ выше нельзя было
    объяснить чем-то посторонним в записи."""
    truncated = {"trades": 1, "seismo": SEISMO}
    with pytest.raises(MissingHourlyCurves):
        _check_curves("r1", "python", truncated, None)
    _check_curves("r1", "python", {**truncated, "hourly_curves": CURVES}, None)
    _check_curves("r1", "python", truncated, "причина")
    _check_curves("r1", "mt5", truncated, None)
    _check_curves("r1", "python", {**truncated, "trades": 0}, None)
    # честно неполные метрики - НЕ противоречие: фикстуры пишут именно так,
    # и заставлять их таскать фальшивый блок кривых было бы хуже болезни
    _check_curves("r1", "python", {"trades": 42, "profit": 1.0}, None)


def test_no_production_writer_needs_the_escape_hatch():
    """Список исключений виден одним grep, и сегодня он ПУСТ: все пять
    писателей, которые кривых не переносили, теперь их переносят. Тест падает,
    когда кто-то заводит новое исключение - и это правильно: исключение должно
    стоить обсуждения, иначе оно снова станет умолчанием."""
    import glob
    import io
    hits = []
    for path in glob.glob(os.path.join(ROOT, "scripts", "*.py")) + \
            glob.glob(os.path.join(ROOT, "python_bridge", "**", "*.py"), recursive=True):
        if os.path.basename(path) == "store.py":
            continue
        text = io.open(path, encoding="utf-8", errors="replace").read()
        if "curves_omitted_reason=" in text:
            hits.append(os.path.relpath(path, ROOT))
    assert hits == [], f"новое исключение из правила T-073: {hits}"


def test_campaign_asks_before_it_tells():
    """Предикат без исключения существует ради ОДНОГО места - кампании, где
    study.tell идёт раньше записи карточки. Отказ на записи там означал бы
    худшее: испытание засчитано с оценкой, карточки нет, а исключение летит
    мимо автомата обрыва (тот считает только returncode != 0).

    Проверяется СТРУКТУРА вызова, а не поведение живой кампании: что вопрос
    задан ДО study.tell и что отказ уходит в тот же замыкатель, которым
    пользуется воркерская ветка. Живой прогон кампании тут не поставить, и
    честнее сказать это прямо, чем изобразить проверку, которой нет.
    """
    import io as _io
    src = _io.open(os.path.join(ROOT, "python_bridge",
                                "optimize_supervisor_config_fast.py"),
                   encoding="utf-8").read()
    i_ask = src.index('curves_truncated("python", metrics)')
    i_tell = src.index("study.tell(trial, _objective_tuple(metrics, objectives)")
    assert i_ask < i_tell, "вопрос задан ПОСЛЕ tell - испытание уже засчитано"

    after = src[i_ask:i_tell]
    assert "_fail_trial(" in after, "урезание не уходит в общий путь отказа"
    # тот же замыкатель обслуживает и воркерский отказ - иначе автомат обрыва
    # считал бы только половину
    assert src.count("def _fail_trial(") == 1
    assert src.count("_fail_trial(stderr_text)") == 1
