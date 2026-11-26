# -*- coding: utf-8 -*-
"""Кросс-синтез: настоящая арифметика на двух живых потоках, а не выдумка.

ПОВОД. У AUDNZD отсутствует понедельник 23.02.2026 - 72 часа без тиков.
Прямая перекачка с двух дата-центров не помогла: у брокера этого отрезка
нет. При этом минутные бары за тот день ЕСТЬ (1993 штуки), то есть рынок
работал, и у обеих ног кросса тики на месте: AUDUSD 78072, NZDUSD 153774.

ПОЧЕМУ НЕ СТАРЫЙ ПУТЬ. apply_gap_patch заполняет дыры четырьмя тиками на
минутный бар и отказывает всему длиннее 4 часов (порог поставлен
пользователем 13.07.2026). Обоснование порога записано в коде: такая
заплатка выдала бы тестеру придуманные торговые сессии. К кросс-синтезу это
обоснование не относится - движение в нём не выдумано, оба рынка торговали.
Поэтому порог НЕ тронут, а новый путь несёт свой предохранитель, привязанный
к свойству данных, а не к числу часов.

ПРОВЕРКА ФОРМУЛЫ НА ЖИВЫХ ДАННЫХ (пятница 20.02.2026, 118176 настоящих
тиков AUDNZD): медианная ошибка середины 0.15 пипса, 95-й процентиль 0.55,
корреляция 0.99974, синтетический спред шире реального в 1.28 раза.
Завышение спреда - смещение в пессимистичную сторону, и это правильно.
"""
import numpy as np
import pandas as pd
import pytest

from python_bridge import tick_cache as tc


def _leg(times_ms, bid, ask):
    return np.array(
        list(zip(times_ms, bid, ask)),
        dtype=[("time_msc", "i8"), ("bid", "f8"), ("ask", "f8")])


def _span(a="2026-02-23T00:00:00", b="2026-02-24T00:00:00"):
    return pd.Timestamp(a), pd.Timestamp(b)


BASE = int(pd.Timestamp("2026-02-23T12:00:00").value // 10**6)


def test_cross_is_a_over_b_with_sides_crossed():
    """Клиент платит ОБА спреда: bid=A.bid/B.ask, ask=A.ask/B.bid."""
    a = _leg([BASE], [0.6500], [0.6502])
    b = _leg([BASE], [0.6000], [0.6003])
    lo, hi = _span()
    out, st = tc.synthesize_cross_ticks(a, b, lo, hi)
    assert st["made"] == 1
    assert out["bid"].iloc[0] == pytest.approx(0.6500 / 0.6003)
    assert out["ask"].iloc[0] == pytest.approx(0.6502 / 0.6000)


def test_synthetic_spread_is_never_tighter_than_the_legs_imply():
    """Пессимистичное смещение - свойство, а не побочный эффект: сетка
    платит спред на каждом входе, и занижать его нельзя."""
    a = _leg([BASE], [0.6500], [0.6502])
    b = _leg([BASE], [0.6000], [0.6003])
    out, _ = tc.synthesize_cross_ticks(a, b, *_span())
    assert out["ask"].iloc[0] > out["bid"].iloc[0]
    mid = (0.6501 / 0.60015)
    assert out["ask"].iloc[0] > mid > out["bid"].iloc[0]


def test_a_silent_leg_produces_no_ticks_at_all():
    """ГЛАВНЫЙ ПРЕДОХРАНИТЕЛЬ. Если нога замолчала, протяжка последнего
    значения превращается в выдумку - ровно то, от чего защищает часовой
    порог у старого метода. Здесь дыра остаётся дырой."""
    a = _leg([BASE], [0.6500], [0.6502])
    stale = BASE - int(tc._CROSS_MAX_STALENESS_SEC * 1000) - 5000
    b = _leg([stale], [0.6000], [0.6003])
    out, st = tc.synthesize_cross_ticks(a, b, *_span())
    assert st["made"] == 0 and st["skipped_stale"] >= 1
    assert out.empty


def test_fresh_within_the_window_is_kept():
    a = _leg([BASE], [0.6500], [0.6502])
    b = _leg([BASE - 5000], [0.6000], [0.6003])       # 5 с назад - свежо
    _, st = tc.synthesize_cross_ticks(a, b, *_span())
    assert st["made"] == 1


def test_ticks_outside_the_gap_are_never_created():
    """Заплатка обязана лежать строго ВНУТРИ дыры: снаружи есть настоящие
    тики, и подмешивать к ним свои нельзя."""
    before = int(pd.Timestamp("2026-02-22T10:00:00").value // 10**6)
    after = int(pd.Timestamp("2026-02-25T10:00:00").value // 10**6)
    a = _leg([before, BASE, after], [0.65] * 3, [0.6502] * 3)
    b = _leg([before, BASE, after], [0.60] * 3, [0.6003] * 3)
    out, st = tc.synthesize_cross_ticks(a, b, *_span())
    assert st["made"] == 1
    assert out["time"].iloc[0] == pd.to_datetime(BASE, unit="ms")


def test_union_of_both_streams_is_used():
    """Тик любой ноги - момент котировки кросса. Брать только моменты одной
    значило бы терять половину микроструктуры.

    Здесь упал МОЙ тест, а не код: я ждал три тика, получил два. В момент
    BASE у ноги B ещё не было НИ ОДНОГО тика, делить не на что, и кросс в
    этот момент не существует. Пропуск верен, ожидание было неверным -
    оставляю как напоминание, что объединение моментов не создаёт котировку
    там, где второй стороны ещё нет."""
    a = _leg([BASE, BASE + 1000], [0.65, 0.651], [0.6502, 0.6512])
    b = _leg([BASE + 500], [0.60], [0.6003])
    _, st = tc.synthesize_cross_ticks(a, b, *_span())
    assert st["made"] == 2          # +500 и +1000; в BASE ноги B ещё нет


def test_first_instant_without_both_legs_is_skipped():
    """До первого тика ноги кросса не существует - нечего делить."""
    a = _leg([BASE], [0.65], [0.6502])
    b = _leg([BASE + 10_000], [0.60], [0.6003])
    _, st = tc.synthesize_cross_ticks(a, b, *_span())
    assert st["made"] == 1          # только момент BASE+10s, где есть обе
    assert st["skipped_stale"] >= 1


def test_schema_matches_the_cache_exactly():
    """Схема кэша - ровно time/bid/ask, время datetime64.

    Первая версия отдавала ещё volume/flags/time_msc и целое время в
    секундах. Слияние с кэшем упало на сортировке («'<' not supported
    between Timestamp and int») - к счастью, ДО записи, файл не пострадал.
    Заодно выяснилось, что опасение «скопировать флаг брокера на свой тик»
    беспредметно: колонки флагов в кэше нет вовсе."""
    a = _leg([BASE], [0.65], [0.6502])
    b = _leg([BASE], [0.60], [0.6003])
    out, _ = tc.synthesize_cross_ticks(a, b, *_span())
    assert list(out.columns) == ["time", "bid", "ask"]
    assert str(out["time"].dtype).startswith("datetime64")


def test_empty_result_still_has_the_cache_schema():
    """Пустой результат обязан быть склеиваемым, а не особым случаем."""
    a = _leg([BASE], [0.65], [0.6502])
    b = _leg([BASE], [0.60], [0.6003])
    out, _ = tc.synthesize_cross_ticks(a, b, pd.Timestamp("2030-01-01"),
                                       pd.Timestamp("2030-01-02"))
    assert list(out.columns) == ["time", "bid", "ask"] and out.empty


def test_ohlc_cap_is_left_alone():
    """Порог старого метода - решение пользователя от 13.07.2026, и новый
    путь не смеет его ослабить."""
    assert tc._MAX_SYNTHETIC_PATCH_HOURS == 4.0


# --- защита от удвоения (авария 09.08.2026 01:05) ---

def test_repeated_patch_is_refused(tmp_path, monkeypatch):
    """Повторное применение к той же дыре УДВАИВАЛО строки.

    Что произошло: первая заплатка легла (199087 тиков), затем я повторил
    команду, чтобы добрать хвост. Цель бралась из отчёта доктора, а он
    устарел и всё ещё описывал ИСХОДНУЮ дыру целиком - синтез построился на
    весь пролёт заново и лёг сверху. Получилось 408400 строк там, где
    место 209313: 199087 точных дубликатов. Не предупредило ничто, потому
    что дописывание в тиковый файл - совершенно обычное действие.

    Теперь повтор по той же дыре отвергается, а redo=True сносит прежнюю
    заплатку перед укладкой новой. Удаление строк ВНУТРИ дыры безопасно и
    только там: дыра по определению не содержит настоящих тиков. Это не
    запрещённый глобальный дедуп по времени, который прореживает подлинные
    односекундные строки в остальном файле.
    """
    import json
    import numpy as np
    import python_bridge.tick_cache as t

    calls = {"n": 0}

    def fake_quality_path(path):
        return str(tmp_path / "q.json")

    monkeypatch.setattr(t, "_quality_path", fake_quality_path)
    monkeypatch.setattr(t, "_cache_path",
                        lambda *a, **k: str(tmp_path / "c.parquet"))
    with open(tmp_path / "q.json", "w", encoding="utf-8") as f:
        json.dump({"synthetic_patches": [
            {"start": "2026-02-20T23:56:33.767000", "method": "cross:A/B",
             "ticks_made": 199087}]}, f)

    a = _leg([BASE], [0.65], [0.6502])
    b = _leg([BASE], [0.60], [0.6003])
    gap = {"start": "2026-02-20T23:56:33.767000",
           "end": "2026-02-24T00:08:41.010000", "duration_hours": 72.2}
    from datetime import datetime
    with pytest.raises(ValueError, match="уже залатан"):
        t.apply_cross_patch("AUDNZD", datetime(2022, 6, 1), datetime(2026, 7, 13),
                            gap, "A", "B", a, b, approved_by="test")
    assert calls["n"] == 0
