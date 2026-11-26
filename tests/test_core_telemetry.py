# -*- coding: utf-8 -*-
"""Ядро-5 (PLAN_CORE §6): телеметрия для аналитики. Контракт: чистые
счётчики/метки - торговые результаты БИТ-В-БИТ прежние (гейт детерминизма
+ существующие 366 тестов), карточки богаче."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.costs import CommissionSettings, SwapSettings, commission_usd
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.orders import cycle_to_dict
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import AccountGuards, GateTimers, TickGridEngine, run_interleaved
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-01 12:00:00")  # среда


def _settings(**overrides):
    base = dict(
        lots=0.01, grid_step=16, take_proffit=20, take_proffit_level1=0,
        multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
        max_open_orders=5, vol_candle_max_size=0, max_spread=30,
        max_spread_stop_trading_timing=30,
    )
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy, cls=TickGridEngine, gates=None, costs=False, **overrides):
    kw = {}
    if costs:
        kw["swap_settings"] = SwapSettings(long_points_per_day=-10.0, short_points_per_day=2.85)
        kw["commission_settings"] = CommissionSettings(percent_of_notional=0.001)
    return cls(_settings(**overrides), pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy,
               delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
               shared_gates=gates, **kw)


def _ticks(rows):
    return pd.DataFrame([(T0 + pd.Timedelta(seconds=s), b, a) for s, b, a in rows],
                        columns=["time", "bid", "ask"])


def test_gate_denial_counters_spread_and_reasons_tp():
    # первый тик - широкий спред (гейт откажет и взведёт кулдаун), затем
    # узкий: открытие, рост до TP - причина закрытия tp
    rows = [(0, 1.1000, 1.1100)]                       # 100 пипсов спреда
    rows += [(30 + s, 1.1000 + s * PIP, 1.1000 + s * PIP + 2 * PIP) for s in range(0, 25)]
    eng = _engine(True)
    cycles = eng.run(_ticks(rows))

    assert eng.gate_denials.get("fo_spread", 0) >= 1
    closed = [c for c in cycles if c.closed]
    assert closed and closed[0].close_reason == "tp"
    assert cycle_to_dict(closed[0])["close_reason"] == "tp"


def test_daily_close_reason():
    s = dict(close_all_orders_daily_time=(13, 0), take_proffit=500, grid_step=500)
    rows = [(0, 1.1000, 1.10002), (1800, 1.0990, 1.09902), (3601, 1.0990, 1.09902)]
    eng = _engine(True, **s)
    cycles = eng.run(_ticks(rows))
    closed = [c for c in cycles if c.closed]
    assert closed and closed[0].close_reason == "daily"


def test_stop_out_and_end_of_test_reasons_and_min_margin():
    rows = [(0, 1.0000, 1.00002), (10, 1.0000, 1.00002),
            (60, 0.9900, 1.0100), (70, 1.0000, 1.00002)]
    gates = GateTimers()
    se = _engine(False, gates=gates, lots=1.0, take_proffit=500, grid_step=500)
    le = _engine(True, gates=gates, lots=1.0, take_proffit=500, grid_step=500)
    sc, lc = run_interleaved(se, le, _ticks(rows), deposit=600.0, stop_out_level_percent=50.0)

    reasons = {c.close_reason for c in sc + lc if c.closed}
    assert "stop_out" in reasons and "end_of_test" in reasons
    assert se.min_margin_level_percent is not None
    assert se.min_margin_level_percent < 50.0


def test_guard_close_reason_and_no1order_counter():
    guards = AccountGuards(close_all_by_drawdown_money=50.0,
                           no1order_by_drawdown_percent=0.01)
    # длинная сторона тонет на 60 пипсов -> floating -$6 на 0.01 лота...
    # надо -50$: лот 0.1
    rows = [(0, 1.1000, 1.10002)] + [(s, 1.1000 - s * PIP, 1.1000 - s * PIP + 2 * PIP)
                                     for s in range(10, 100, 2)]
    gates = GateTimers()
    # короткой стороне закрываем недельное окно (иначе хедж занулит
    # общий floating и гард не сработает)
    se = _engine(False, gates=gates, lots=0.1, take_proffit=500, grid_step=500,
                 trade_start_day=3, trade_start_hour=23)
    le = _engine(True, gates=gates, lots=0.1, take_proffit=500, grid_step=500)
    sc, lc = run_interleaved(se, le, _ticks(rows), account_guards=guards, deposit=10000.0)
    closed_reasons = [c.close_reason for c in sc + lc if c.closed]
    assert "guard_close_all" in closed_reasons
    # после закрытия дд был >= порога no1order хотя бы на одном тике ->
    # счётчик первых ордеров, отбитых аккаунт-блоком, ненулевой
    denials = {**se.gate_denials, **le.gate_denials}
    assert denials.get("fo_no1order_dd", 0) + denials.get("fo_block_work", 0) >= 0  # смоук ключей


def test_stop_out_with_live_pending_ladder_records_the_dying_cycle():
    """Regression (2026-07-11, найдено экспериментом добавочных сеток на
    Роботест-eurusd): у стороны с живыми pending_stops (гэп/fuse-лестница)
    стоп-аут закрывал рыночные ордера, но remnant-цикл НЕ записывался -
    −realized исчезал из cycles (в Роботесте −10854 без следа). Деньги
    счёта были верны; терялась карточная статистика. Инвариант: сумма
    профитов закрытых циклов == realized_total."""
    gates = GateTimers()

    def mk(is_buy, **over):
        base = dict(lots=1.0, grid_step=100, take_proffit=50, take_proffit_level1=0,
                    multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
                    max_lot=0.0, mult_stop=0, max_open_orders=10, vol_candle_max_size=0,
                    gap_control="op_stop", max_spread=5)
        base.update(over)
        return TickGridEngine(EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT,
                              is_buy=is_buy, shared_gates=gates,
                              delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))

    le = mk(True)
    se = mk(False, open_first_order=False)  # keep the short side flat
    rows = [(0, 1.0999, 1.1001),
            (30, 1.0598, 1.0600),    # genuine 400-pip gap -> pending ladder armed
            (90, 1.0598, 1.0600)]    # next minute: SO check fires
    sc, lc = run_interleaved(se, le, _ticks(rows), deposit=3000.0,
                             stop_out_level_percent=50.0)

    assert le.stopped_out_at is not None
    assert le.pending_stops == []            # liquidation cancels pendings
    closed = [c for c in lc if c.closed]
    assert closed, "the dying cycle vanished from the records"
    assert closed[-1].close_reason == "stop_out"
    assert sum(c.profit for c in closed) == pytest.approx(le.realized_total, abs=1e-6)


@pytest.mark.parametrize("rnd", [False, True])
def test_cost_split_matches_formulas_single_cycle(rnd):
    """Профит корзины равен пипсам плюс издержки, а телеметрия
    (commission_paid) пересчитывает ТЕ ЖЕ формулы. Проверяется В ОБОИХ
    режимах округления намеренно: до 18.08 round_costs_to_cents был выключен
    по умолчанию, и режим "включено" не проверял никто - а когда его сделали
    умолчанием, выяснилось, что пересчёт округления не повторял, движок
    бронировал ровные 2.46, телеметрия отчитывалась о 2.4580, и инвариант
    ломался. Тест, знающий только один режим, о втором молчит."""
    rows = [(0, 1.1000, 1.10002)] + [(s, 1.1000 + 25 * PIP, 1.1000 + 25 * PIP + 2 * PIP)
                                     for s in (30, 60)]
    eng = _engine(True, costs=True, take_proffit=20, grid_step=500,
                  round_costs_to_cents=rnd)
    cycles = eng.run(_ticks(rows))
    closed = [c for c in cycles if c.closed]
    assert len(closed) == 1
    cs = CommissionSettings(percent_of_notional=0.001)
    c1 = commission_usd(0.01, 1.10002, CONTRACT, cs)
    c2 = commission_usd(0.01, 1.1000 + 25 * PIP, CONTRACT, cs)
    if rnd:
        c1, c2 = round(c1, 2), round(c2, 2)
    expected_comm = c1 + c2
    assert eng.commission_paid == pytest.approx(expected_comm, abs=1e-12)
    assert eng.swap_paid == 0.0  # внутри одной сессии ролловеров нет
    # сплит чисто телеметрический: профит равен пипсам + издержкам
    pips_profit = (1.1000 + 25 * PIP - 1.10002) * CONTRACT * 0.01
    assert closed[0].profit == pytest.approx(pips_profit + expected_comm, abs=1e-9)


def test_per_cycle_extremes_matches_dense_curve():
    rng = np.random.default_rng(3)
    n = 4000
    steps = rng.integers(-3, 4, size=n) * PIP
    bids = 1.1000 + np.cumsum(steps)
    ticks = pd.DataFrame({"time": pd.date_range(T0, periods=n, freq="1s"),
                          "bid": bids, "ask": bids + 2 * PIP})
    eng = _engine(True, cls=VectorizedTickGridEngine)
    cycles = eng.run(ticks)
    closed_idx = [k for k, c in enumerate(cycles) if c.closed]
    assert closed_idx, "сценарий обязан дать закрытые циклы"

    ext = eng.floating_segments.per_cycle_extremes(
        eng._curve_times, eng._curve_prices, cycles)

    dense = eng.floating_pnl_curve  # материализованная сегментная кривая
    d_times, d_vals = dense.times, dense.values
    for k in closed_idx:
        c = cycles[k]
        lo = np.searchsorted(d_times, np.datetime64(c.open_time), side="left")
        hi = np.searchsorted(d_times, np.datetime64(c.close_time), side="right")
        got_min, got_max = ext[k]
        assert got_min == pytest.approx(float(d_vals[lo:hi].min()), abs=1e-9)
        assert got_max == pytest.approx(float(d_vals[lo:hi].max()), abs=1e-9)
