# -*- coding: utf-8 -*-
"""Тестер работает ТОЛЬКО на проверенных данных - без исключений.

Требование пользователя 08.08.2026, после того как нога XAUUSD легла на
непроверенном окне (9.16% плохих данных), хотя подписанное покрывающее
окно лежало рядом: «нужен жёсткий механизм верификации, не допускающий
использования данных на веру».

Две дыры, которые здесь закрыты и обязаны оставаться закрытыми:

  1. ВЫБОР ОКНА. _find_covering_window брал НАИМЕНЬШЕЕ покрывающее окно,
     не глядя, проверено ли оно. Теперь пригодность идёт перед размером.
  2. ГЕЙТ. assert_data_verified пропускал окно, у которого отчёта о
     качестве нет ВОВСЕ - на допущении «загрузчик всегда пишет отчёт
     раньше». Допущение держится до первого удаления сайдкара уборкой
     кэша. Теперь отсутствие отчёта - отказ.

Оба теста написаны на ВРЕМЕННОМ каталоге, а не на настоящем кэше: тест,
зависящий от содержимого рабочего кэша, начнёт врать при первой уборке.
"""
import json
import os
from datetime import datetime

import pytest

from python_bridge import tick_cache as tc

D = datetime.fromisoformat


def _mk(tmp, sym, a, b, *, gaps=None, verified=None, quality=True):
    """Создать в каталоге окно кэша с нужным отчётом.

    Путь строится ТОЙ ЖЕ функцией _cache_path, которой пользуется
    load_quality: имя несёт хэш параметров, и выдуманное имя гейт просто не
    нашёл бы - тест бы «прошёл» по неверной причине.
    """
    p = tc._cache_path(sym, D(a), D(b), tmp)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:                     # валидный по магии parquet
        f.write(b"PAR1" + b"\x00" * 16 + b"PAR1")
    if quality:
        q = {"symbol": sym, "date_from": a, "date_to": b,
             "gaps": gaps or [], "bad_data_percent": 0.0}
        if verified is not None:
            q["verified"] = verified
        with open(tc._quality_path(p), "w", encoding="utf-8") as f:
            json.dump(q, f)
    return p


def _dir_of(p):
    """Каталог, в котором реально лежит окно (_cache_path может уводить в
    подкаталог брокера) - именно его и надо давать _find_covering_window."""
    return os.path.dirname(p)


HOLE = [{"start": "2024-01-05T00:00:00", "end": "2024-01-06T00:00:00",
         "duration_hours": 24.0}]


# --- выбор окна -------------------------------------------------------------

def test_verified_wide_window_beats_unverified_narrow(tmp_path):
    """Ровно случай золота: узкое окно с дырами против широкого
    подписанного. Должно выбираться подписанное, несмотря на размер."""
    t = str(tmp_path)
    _mk(t, "XAUUSD", "2023-12-01", "2024-03-22", gaps=HOLE)          # узкое, грязное
    wide = _mk(t, "XAUUSD", "2022-06-01", "2026-07-28",
               gaps=HOLE, verified=True)                              # широкое, чистое
    got = tc._find_covering_window("XAUUSD", D("2023-12-01"), D("2024-03-01"), _dir_of(wide))
    assert got == wide, "выбрано непроверенное окно, хотя рядом подписанное"


def test_holefree_window_counts_as_trustworthy(tmp_path):
    """Окну без дыр подпись не нужна - подписывать нечего. Иначе мы
    заблокировали бы заведомо чистые данные (20 из 50 фолдов FX-корзины
    считались именно на таких окнах)."""
    t = str(tmp_path)
    clean = _mk(t, "USDCAD", "2025-03-01", "2025-06-22", gaps=[])
    assert tc._window_is_trustworthy(clean)
    got = tc._find_covering_window("USDCAD", D("2025-03-01"), D("2025-06-01"), _dir_of(clean))
    assert got == clean


def test_missing_quality_is_not_trust(tmp_path):
    """Нет отчёта - НЕ доверие: «никто не смотрел» это не «всё хорошо»."""
    t = str(tmp_path)
    p = _mk(t, "EURUSD", "2024-01-01", "2024-06-01", quality=False)
    assert not tc._window_is_trustworthy(p)


def test_unverified_window_is_still_returned_as_fallback(tmp_path):
    """Если пригодного окна НЕТ, вернуть непригодное всё равно надо: иначе
    вызывающий полезет качать заново и получит те же дыры, а отказ станет
    молчаливым вместо громкого - решать обязан гейт."""
    t = str(tmp_path)
    dirty = _mk(t, "GBPJPY", "2024-01-01", "2024-06-01", gaps=HOLE)
    got = tc._find_covering_window("GBPJPY", D("2024-02-01"), D("2024-03-01"), _dir_of(dirty))
    assert got == dirty


# --- гейт -------------------------------------------------------------------

def test_gate_refuses_when_there_is_no_quality_report(tmp_path):
    """Главное требование: данные, которых никто не проверял, в тестер не
    попадают. Раньше здесь был `return quality` и окно проходило."""
    with pytest.raises(tc.UnverifiedDataError):
        tc.assert_data_verified("ZZZZZZ", D("2020-01-01"), D("2020-02-01"),
                                cache_dir=str(tmp_path))


def test_gate_refuses_unverified_holes(tmp_path):
    t = str(tmp_path)
    _mk(t, "EURUSD", "2024-01-01", "2024-02-01", gaps=HOLE)
    with pytest.raises(tc.UnverifiedDataError):
        tc.assert_data_verified("EURUSD", D("2024-01-01"), D("2024-02-01"),
                                cache_dir=t)


def test_gate_passes_hole_free_window(tmp_path):
    t = str(tmp_path)
    _mk(t, "EURUSD", "2024-01-01", "2024-02-01", gaps=[])
    q = tc.assert_data_verified("EURUSD", D("2024-01-01"), D("2024-02-01"),
                                cache_dir=t)
    assert q is not None and not q.get("gaps")


# --- гейт судит ТОТ файл, из которого возьмут данные -----------------------
#
# Самая крупная дыра из найденных 08.08. load_quality ищет отчёт по ТОЧНОМУ
# окну запроса, а фолд почти всегда нарезается из ПОКРЫВАЮЩЕГО файла - своего
# файла у окна нет, отчёта нет, и гейт пропускал молча. На всей основной массе
# работы: из 20048 августовских прогонов отчёт несли лишь 28%. То есть правило
# «только проверенные данные» было отключено ровно там, где нужнее всего.

def test_gate_reads_quality_of_the_covering_window(tmp_path):
    t = str(tmp_path)
    wide = _mk(t, "USDCAD", "2023-09-01", "2025-03-22", gaps=[], verified=True)
    q = tc.assert_data_verified("USDCAD", D("2024-06-01"), D("2024-09-01"),
                                cache_dir=_dir_of(wide))
    assert q is not None, "гейт не нашёл отчёт покрывающего окна"
    assert q.get("quality_from_covering_window"), \
        "отчёт взят не из покрывающего файла"


def test_hole_outside_the_requested_range_does_not_block(tmp_path):
    """Широкое окно несёт дыры за весь свой срок. Дыра декабря 2022 к фолду
    июня 2024 отношения не имеет - блокировать ею было бы такой же
    неправдой, только в другую сторону."""
    t = str(tmp_path)
    far = [{"start": "2022-12-05T00:00:00", "end": "2022-12-06T00:00:00",
            "duration_hours": 24.0}]
    wide = _mk(t, "USDCAD", "2022-09-01", "2025-03-22", gaps=far)
    q = tc.assert_data_verified("USDCAD", D("2024-06-01"), D("2024-09-01"),
                                cache_dir=_dir_of(wide))
    assert q is not None and q["gaps"] == []


def test_hole_inside_the_requested_range_still_blocks(tmp_path):
    """А вот дыра ВНУТРИ запрошенного отрезка обязана остановить прогон -
    ради этого гейт и существует."""
    t = str(tmp_path)
    near = [{"start": "2024-07-05T00:00:00", "end": "2024-07-06T00:00:00",
             "duration_hours": 24.0}]
    wide = _mk(t, "USDCAD", "2022-09-01", "2025-03-22", gaps=near)
    with pytest.raises(tc.UnverifiedDataError):
        tc.assert_data_verified("USDCAD", D("2024-06-01"), D("2024-09-01"),
                                cache_dir=_dir_of(wide))


def test_verified_covering_window_covers_its_inner_holes(tmp_path):
    """Подпись на широком окне означает, что человек просмотрел ВСЕ его
    дыры - значит и те, что попали в наш отрезок."""
    t = str(tmp_path)
    near = [{"start": "2024-07-05T00:00:00", "end": "2024-07-06T00:00:00",
             "duration_hours": 24.0}]
    wide = _mk(t, "USDCAD", "2022-09-01", "2025-03-22", gaps=near, verified=True)
    q = tc.assert_data_verified("USDCAD", D("2024-06-01"), D("2024-09-01"),
                                cache_dir=_dir_of(wide))
    assert q is not None and len(q["gaps"]) == 1


def test_gate_is_not_optional_by_flag():
    """У гейта не должно быть выключателя: параметр вида skip/force
    превращает жёсткий механизм в вежливую просьбу."""
    import inspect
    sig = inspect.signature(tc.assert_data_verified)
    bad = [p for p in sig.parameters
           if any(w in p.lower() for w in ("skip", "force", "ignore",
                                           "allow_unverified", "no_check"))]
    assert not bad, f"у гейта появился выключатель: {bad}"
