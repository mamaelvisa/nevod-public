# -*- coding: utf-8 -*-
"""scripts/swap_mode_census.py: перепись режимов свопа в кэше спецификаций.

Проверка обязана уметь ОТКАЗАТЬ, а не только согласиться - в этом проекте уже
был прибор, который умел только подтверждать (docs/FINDINGS.md). Поэтому у
каждого случая здесь есть отрицательный двойник.
"""
import importlib.util
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "swap_mode_census", os.path.join(ROOT, "scripts", "swap_mode_census.py"))
census_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(census_mod)


def _cache(tmp_path, **symbols):
    for name, doc in symbols.items():
        d = tmp_path / name
        d.mkdir()
        (d / "spec.json").write_text(json.dumps(doc), encoding="utf-8")
    return str(tmp_path)


def test_points_mode_passes(tmp_path):
    cache = _cache(tmp_path, EURUSD={"symbol": "EURUSD", "swap_mode": 1})
    assert census_mod.main(["--cache-dir", cache]) == 0


def test_percent_mode_refuses(tmp_path):
    cache = _cache(tmp_path, BRENT={"symbol": "BRENT", "swap_mode": 5})
    assert census_mod.main(["--cache-dir", cache]) == 1


def test_disabled_mode_refuses_too(tmp_path):
    """Режим 0 - НЕ безобидный. Ставки в спеке при нём ненулевые, а движок
    всё равно их начислит: 'свопов нет' и 'свопы по пунктам' - разные миры."""
    cache = _cache(tmp_path, IDX={"symbol": "IDX", "swap_mode": 0,
                                  "swap_long": -3.0, "swap_short": 1.0})
    assert census_mod.main(["--cache-dir", cache]) == 1


def test_missing_field_refuses(tmp_path):
    """Отсутствующий ключ не должен читаться как режим 1. Это тот самый
    'безобидный дефолт', которым ревью 15.08 набрало восемь находок."""
    cache = _cache(tmp_path, OLD={"symbol": "OLD"})
    assert census_mod.main(["--cache-dir", cache]) == 1


def test_broken_spec_refuses(tmp_path):
    d = tmp_path / "JUNK"
    d.mkdir()
    (d / "spec.json").write_text("{ not json", encoding="utf-8")
    assert census_mod.main(["--cache-dir", str(d.parent)]) == 1


def test_no_cache_at_all_is_silent(tmp_path):
    """Свежий клон и ферма кэша не имеют - краснеть там не на что."""
    assert census_mod.main(["--cache-dir", str(tmp_path / "нет-такого")]) == 0


def test_census_reads_mode_zero_as_zero_not_as_missing(tmp_path):
    """swap_mode = 0 ложно в питоне; `or` вместо `is None` превратил бы его в
    'поля нет'. Разные причины отказа должны различаться в сообщении."""
    cache = _cache(tmp_path, A={"symbol": "A", "swap_mode": 0},
                   B={"symbol": "B"})
    rows = dict((s, m) for s, m, _ in census_mod.census(cache))
    assert rows["A"] == 0
    assert rows["B"] == -1
