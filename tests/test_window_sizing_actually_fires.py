# -*- coding: utf-8 -*-
"""Сайзинг «по окну» обязан НАХОДИТЬ окно, а не молча падать на запас.

08.08.2026. После свопа фермы 07.08 сайзинг воркеров перевели с константы
на счёт по реальному окну - и он не сработал НИ РАЗУ. ticks_in_window
требовала точного совпадения обеих дат, а имя файла кэша несёт окно
ЗАКАЧКИ, не окно фолда: просили XAUUSD 2022-06-01..2023-12-01, в кэше
лежало XAUUSD_2022-06-01_2023-12-22. Конец не совпал - вернулся None -
worker_gb_for_window выдал слепые 12 ГБ.

Для КАЖДОГО символа и КАЖДОГО окна. Ферма держала 2 воркера там, где по
измеренному RSS (1.6 ГБ) помещается 8-11, и это тянулось на каждой
удалённой кампании, порождая непрерывный UNDERLOAD в мониторе.

Ошибка не падала и ничего не логировала: запасной путь молча выглядел как
осторожность. Поэтому тест проверяет не «функция не упала», а «функция
ВЕРНУЛА ЧИСЛО» - отсутствие результата и есть отказ.
"""
import importlib.util
import os

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "fleet_cli", os.path.join(REPO, "scripts", "fleet.py"))
fleet = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fleet)

from python_bridge.fleet_policy import worker_gb_for_window  # noqa: E402

# Окна настоящих фолдов из прогонов Т3/Т13R - те самые, на которых сайзинг
# и промахивался.
REAL_WINDOWS = [
    "USDCAD:2022-12-01:2024-06-01",
    "EURCAD:2022-06-01:2023-12-01",
    "GBPJPY:2023-03-01:2024-09-01",
]

UNKNOWN_GB = 12.0          # значение слепого запаса; совпало - значит промах


def _cached_symbols() -> set:
    import glob
    import re
    out = set()
    for p in glob.glob(os.path.join(fleet.LOCAL_CACHE, "*.parquet")):
        if p.endswith("_rates.parquet"):
            continue
        m = re.match(r"^([A-Z]{6})_\d{4}-\d{2}-\d{2}_", os.path.basename(p))
        if m:
            out.add(m.group(1))
    return out


@pytest.mark.parametrize("win", REAL_WINDOWS)
def test_window_is_found_and_sized(win):
    sym = win.split(":")[0]
    if sym not in _cached_symbols():
        pytest.skip(f"{sym} нет в локальном кэше этой машины")
    ticks = fleet.ticks_in_window(win)
    assert ticks, (f"{win}: окно НЕ найдено - сайзинг молча свалится на "
                   f"{UNKNOWN_GB:g} ГБ на воркер, как это и было до 08.08")
    gb = worker_gb_for_window(ticks)
    assert gb != UNKNOWN_GB, f"{win}: оценка совпала со слепым запасом"
    assert 0.5 < gb < 30.0, f"{win}: неправдоподобные {gb:.1f} ГБ на воркер"


def test_coverage_not_exact_match():
    """Окно фолда почти никогда не совпадает с именем файла: запрос на день
    уже кэшированного окна обязан находиться."""
    import glob
    import re
    for p in sorted(glob.glob(os.path.join(fleet.LOCAL_CACHE, "*.parquet"))):
        if p.endswith("_rates.parquet"):
            continue
        m = re.match(r"^([A-Z]{6})_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_",
                     os.path.basename(p))
        if not m:
            continue
        sym, a, b = m.groups()
        # сдвигаем конец на день ВНУТРЬ окна - оно всё ещё покрыто файлом
        inner = f"{b[:8]}{int(b[8:]) - 1:02d}" if int(b[8:]) > 1 else b
        if inner == b:
            continue
        got = fleet.ticks_in_window(f"{sym}:{a}:{inner}")
        assert got, (f"{sym}:{a}:{inner} лежит ВНУТРИ кэшированного "
                     f"{a}..{b}, но не найдено - сопоставление снова стало "
                     f"точным вместо покрывающего")
        return
    pytest.skip("в кэше нет подходящего окна для проверки")


def test_unknown_window_still_falls_back_conservatively():
    """Промах должен оставаться ДОРОГИМ: неизвестное окно не может оказаться
    дешевле известного, иначе оценка превращается в способ обойти лимит."""
    assert fleet.ticks_in_window("ZZZZZZ:2000-01-01:2000-02-01") is None
    assert worker_gb_for_window(None) >= UNKNOWN_GB
