# -*- coding: utf-8 -*-
"""Общая часть preflight делается ОДИН РАЗ, а не на каждое задание.

ТРЕБОВАНИЕ ОПЕРАТОРА 13.09.2026: «делай preflight один раз на драйвер».

ЗАЧЕМ. Доступность фермы, чистка .git, пересинк кода и сверка ядра не зависят ни от
символа, ни от окна - но платились на КАЖДОЕ задание. При parallel 40 это сорок
ssh-сессий и сорок попыток пересинка: ферма отвечала обрывами
(kex_exchange_identification: connection abort, шесть раз за прогон), клиенты дрались за
общий stage, и из сорока заданий считалось ПЯТЬ.

ДВЕ МОИ ОШИБКИ ПО ДОРОГЕ, обе стоят того, чтобы быть закреплёнными:
1. Первый заход держал отметку в СЛОВАРЕ МОДУЛЯ - и не помог совсем: драйвер считает
   задания в отдельных процессах, каждый импортирует модуль заново и начинает с пустого
   словаря. В журнале это выглядело как 45 отказов preflight и ноль карточек. Отметка
   должна жить файлом; имя несёт дайджест кода, поэтому смена кода её обесценивает.
2. Первый заход проверял решение через настоящий _remote_preflight с подменённым
   subprocess - и тесты ВИСЛИ по сто секунд: подмена в одном модуле не мешает соседним
   лезть по сети на выдуманный хост с девяностосекундными таймаутами. Решение вынесено
   в чистую функцию, и проверяется она.
"""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge import optimize_supervisor_config_fast as m    # noqa: E402


def test_first_call_needs_the_shared_part():
    memo = {}
    assert m.shared_preflight_needed("h1", "/repo", "digestA", memo) is True


def test_memo_within_a_process_stops_the_second_call():
    memo = {("h1", "/repo"): True}
    assert m.shared_preflight_needed("h1", "/repo", "digestA", memo) is False


def test_stamp_stops_a_NEIGHBOUR_process():
    """ГЛАВНОЕ: отметка обязана переживать границу процесса, иначе она бесполезна."""
    stamp = m._preflight_stamp("h2", "/repo", "digestB")
    io.open(stamp, "w", encoding="utf-8").write("1")
    try:
        assert m.shared_preflight_needed("h2", "/repo", "digestB", {}) is False
    finally:
        os.remove(stamp)


def test_a_code_change_invalidates_the_stamp():
    """Забыть протухшую отметку невозможно: дайджест кода входит в её имя."""
    stamp = m._preflight_stamp("h3", "/repo", "digestC")
    io.open(stamp, "w", encoding="utf-8").write("1")
    try:
        assert m.shared_preflight_needed("h3", "/repo", "digestC", {}) is False
        assert m.shared_preflight_needed("h3", "/repo", "ДРУГОЙ", {}) is True
    finally:
        os.remove(stamp)


def test_different_hosts_do_not_share_a_stamp():
    a = m._preflight_stamp("hostA", "/repo", "d")
    b = m._preflight_stamp("hostB", "/repo", "d")
    assert a != b


def test_a_stale_stamp_is_not_trusted(monkeypatch):
    """Отметка живёт ограниченно: ферму могли переставить под нами."""
    stamp = m._preflight_stamp("h4", "/repo", "digestD")
    io.open(stamp, "w", encoding="utf-8").write("1")
    try:
        monkeypatch.setattr(m, "_PREFLIGHT_TTL_SEC", -1.0)
        assert m.shared_preflight_needed("h4", "/repo", "digestD", {}) is True
    finally:
        os.remove(stamp)


def test_failure_is_not_remembered():
    """Сетевая заминка не должна выключать ферму на весь прогон: отказ не запоминается."""
    memo = {}
    m.shared_preflight_needed("flaky", "/repo", "digestE", memo)
    assert ("flaky", "/repo") not in memo


# ---- 13.09 вечер: шторм ssh при parallel 60 и локальный OOM драйвера (T-287) ----------
# Оборванный `ls` читался как "на ферме нет ни одного окна", и шестьдесят потоков одного
# процесса резали по срезу из локальной ленты (около 1 ГБ RAM каждый) и слали их по
# сети. Машина оператора легла, scp перестал запускаться (0xC0000142), драйвер убит
# руками. Ниже приколочено: обрыв - не пустота; оконная часть ограничена по потокам;
# срез не режется без запаса локальной памяти; проверка покрытия запоминается.


def test_a_dropped_listing_is_not_an_empty_farm():
    """ОТСУТСТВИЕ ОТВЕТА - НЕ ДОКАЗАТЕЛЬСТВО ОТСУТСТВИЯ ФАЙЛОВ (форма из CLAUDE.md)."""
    assert m.listing_or_none(255, "") is None
    assert m.listing_or_none(1, "whatever") is None
    assert m.listing_or_none(0, "") == []
    assert m.listing_or_none(0, "a.parquet b.parquet\n") == ["a.parquet", "b.parquet"]


def test_farm_unreachable_is_an_exception_the_preflight_turns_into_retry():
    assert issubclass(m.FarmUnreachable, Exception)


def test_window_part_is_bounded_to_a_few_threads():
    """Шестьдесят потоков в оконной части - это и был шторм; трёх достаточно."""
    assert 1 <= m._PREFLIGHT_DATA_PARALLEL <= 4
    assert m._PREFLIGHT_DATA_SEM._initial_value == m._PREFLIGHT_DATA_PARALLEL


def test_cover_memo_expires_with_the_preflight_ttl():
    memo = {}
    assert m.memo_fresh(("h", "f"), memo, 100.0) is False
    m.memo_mark(("h", "f"), memo, 100.0)
    assert m.memo_fresh(("h", "f"), memo, 101.0) is True
    assert m.memo_fresh(("h", "f"), memo, 100.0 + m._PREFLIGHT_TTL_SEC + 1) is False
    assert m.memo_fresh(("h", "OTHER"), memo, 101.0) is False


def test_no_slice_is_cut_below_the_local_ram_floor():
    """Машина оператора держит его сессии: без запаса памяти срез не режется."""
    assert m.local_ram_allows_cut(m.LOCAL_RAM_FLOOR_MB - 1) is False
    assert m.local_ram_allows_cut(m.LOCAL_RAM_FLOOR_MB) is True
    assert m.LOCAL_RAM_FLOOR_MB >= 8000
