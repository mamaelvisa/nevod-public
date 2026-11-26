# -*- coding: utf-8 -*-
"""T-293: цена слота считается по тикам САМОГО окна, а не покрывающего файла.

ИНЦИДЕНТ, КОТОРЫЙ ЭТОТ ТЕСТ ДЕРЖИТ ЗАКРЫТЫМ. 14.09 кампания шла ВОСЕМЬЮ воркерами при
143 ГБ свободной памяти и темпе 96 карточек в час против прежних 480. Ядро показывало
4.2 ГБ приватной памяти на воркера, а драйвер объявлял 13 000 МБ строкой
`mem_mb = 6000 if MONTHS <= 12 else 13000`. Пул делит бюджет на ОБЪЯВЛЕННУЮ цену,
поэтому завышенная константа резала допуск втрое.

ЛОВУШКА, НАЙДЕННАЯ ДО ПРАВКИ 16.09. Готовая функция `window_ticks` отвечает на ДРУГОЙ
вопрос: сколько тиков в ПОКРЫВАЮЩЕМ файле. Марафон режет одну четырёхлетнюю ленту на
12-месячные окна с дневным шагом - покрывающий файл у всех окон ОДИН, и цена вышла бы
четырёхлетней у каждого, то есть правка сделала бы хуже. Поэтому считает
`window_ticks_exact` по статистике групп строк, без чтения данных.

ВТОРАЯ ЛОВУШКА, ПОЙМАННАЯ НА СЕБЕ. Первая версия брала min(константа, замер), то есть
резала ВНИЗ цену дорогого окна - ровно направление инцидента T-327, где четырёхлетнее
задание умерло четыре раза от предела, пришедшего снизу. Константа обязана быть
ЗАПАСНЫМ ОТВЕТОМ на случай "тиков не сосчитать", а не капом.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge import fleet_policy as fp                   # noqa: E402

pytestmark = pytest.mark.guard


class _Stat(object):
    def __init__(self, mn, mx):
        self.min, self.max, self.has_min_max = mn, mx, True


class _Col(object):
    def __init__(self, stat):
        self.statistics = stat
        self.path_in_schema = "time"


class _RG(object):
    def __init__(self, rows, mn, mx):
        self.num_rows, self._c = rows, _Col(_Stat(mn, mx))

    def column(self, _i):
        return self._c


class _Meta(object):
    def __init__(self, groups):
        self._g = groups
        self.num_row_groups = len(groups)
        self.num_rows = sum(g.num_rows for g in groups)

    def row_group(self, i):
        return self._g[i]


class _Schema(object):
    names = ["time", "bid", "ask"]


class _PF(object):
    def __init__(self, groups):
        self.metadata, self.schema_arrow = _Meta(groups), _Schema()


DAY = 86400.0
JAN1 = 1672531200.0          # 2023-01-01 UTC


def _install(monkeypatch, groups):
    monkeypatch.setattr(fp, "covering_parquet", lambda *a, **k: "фиктивный.parquet")
    mod = type(sys)("pyarrow.parquet")
    mod.ParquetFile = lambda _p: _PF(groups)
    monkeypatch.setitem(sys.modules, "pyarrow", type(sys)("pyarrow"))
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", mod)


def test_window_is_counted_not_the_covering_file(monkeypatch):
    """Четыре группы по 10 дней; окно берёт две - значит половину строк, а не все."""
    groups = [_RG(1_000_000, JAN1 + i * 10 * DAY, JAN1 + (i + 1) * 10 * DAY - 1)
              for i in range(4)]
    _install(monkeypatch, groups)
    whole = fp.window_ticks_exact("X", "2023-01-01", "2023-02-10")
    assert whole == 4_000_000, whole
    half = fp.window_ticks_exact("X", "2023-01-01", "2023-01-21")
    assert half == 2_000_000, half
    # ИМЕННО ЭТО и было бы сломано наивной правкой: старый прибор на обоих окнах
    # вернул бы одно и то же число - размер покрывающего файла.
    assert whole != half


def test_partial_group_is_taken_by_time_share(monkeypatch):
    """Пограничная группа входит долей по времени, а не целиком и не никак."""
    groups = [_RG(1_000_000, JAN1, JAN1 + 10 * DAY - 1)]
    _install(monkeypatch, groups)
    got = fp.window_ticks_exact("X", "2023-01-01", "2023-01-06")
    assert 450_000 <= got <= 550_000, got


def test_constant_is_a_fallback_not_a_cap(monkeypatch):
    """Дорогое окно поднимает цену ВЫШЕ ступеньки; дешёвое опускает ниже."""
    big = [_RG(1_000_000, JAN1 + i * DAY, JAN1 + (i + 1) * DAY - 1) for i in range(180)]
    _install(monkeypatch, big)
    pricey = fp.mem_per_worker_exact("X", "2023-01-01", "2023-06-30", 6000.0)
    assert pricey > 6000.0, ("замер дороже ступеньки обязан победить", pricey)
    small = [_RG(100_000, JAN1, JAN1 + 30 * DAY - 1)]
    _install(monkeypatch, small)
    cheap = fp.mem_per_worker_exact("X", "2023-01-01", "2023-01-31", 6000.0)
    assert cheap < 6000.0, cheap


def test_no_tape_means_the_constant(monkeypatch):
    """Нет покрывающей ленты - берётся запасной ответ, а НЕ ноль."""
    monkeypatch.setattr(fp, "covering_parquet", lambda *a, **k: None)
    assert fp.window_ticks_exact("X", "2023-01-01", "2023-02-01") is None
    assert fp.mem_per_worker_exact("X", "2023-01-01", "2023-02-01", 6000.0) == 6000.0


def test_missing_statistics_is_reported_not_guessed(monkeypatch):
    """Группа без статистики - это 'сказать нечем', а не молчаливый недосчёт."""
    g = _RG(1_000_000, JAN1, JAN1 + 10 * DAY - 1)
    g._c.statistics = None
    _install(monkeypatch, [g])
    assert fp.window_ticks_exact("X", "2023-01-01", "2023-02-01") is None
