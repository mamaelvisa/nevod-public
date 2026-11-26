# -*- coding: utf-8 -*-
"""T-242 п.0: a NEGATIVE close_basket_at_floating_money is a money STOP.

WHY THIS FILE EXISTS. T-151 built the money TAKE and left the sign alone:
no validator refused a negative threshold, so the archived note "a negative
threshold is lawful" was true about the VALIDATOR and said nothing about
behaviour. The behaviour was a trap. `_money_close_trigger` inverts
net(p) = X for p whatever the sign of X, so for X < 0 the root lands on the
LOSING side of the basket - and the comparison was hard-wired to the
basket's own direction ("BUY: price >= trigger"), which is true from the
very first tick down there. The basket therefore closed IMMEDIATELY, at a
loss of ~0, and re-opened, and closed again: one week of EURUSD
(2025-01-06..01-11, the determinism gate's reference config) at X = -50
booked 58 618 trades and net -2 813.98 against the base's 7 trades and
+28.78.

The fix is one bit: dir_buy = is_buy XOR (X < 0), plus the OPPOSITE chunk
extreme wherever a fast engine prefilters that comparison. This file pins
the bit at every site.

THE NUMBER THAT ONLY APPEARS WITH A REAL STOP is close_time: with the old
comparison the basket died on the tick after it opened (a cycle length of
one or two ticks); with the stop it has to survive the whole descent to
-50, which on the tape below is 268 ticks. Asserting only "closed by
basket_money with profit <= -50" would NOT catch the bug - the instant
close also carries reason basket_money, it just books ~0 instead of -50.
"""
import pandas as pd
import pytest

from python_bridge.engine.costs import CommissionSettings, SwapSettings
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import (
    GateTimers, TickGridEngine, run_interleaved)
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

PIP = 0.0001
CONTRACT = 100_000.0
T0 = "2025-01-06 00:00:00"        # Monday, no induced weekend inside
STOP = -50.0
TICK_SEC = 30


def _settings(**overrides):
    base = dict(lots=0.01, grid_step=10, take_proffit=20, take_proffit_level1=0,
                multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
                mult_stop=0, max_lot=0.0, max_open_orders=15, vol_candle_max_size=0,
                max_spread=30, max_spread_stop_trading_timing=30)
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy, cls=TickGridEngine, gates=None, swap=None, comm=None,
            **overrides):
    return cls(_settings(**overrides), pip_size=PIP, contract_size=CONTRACT,
               is_buy=is_buy, shared_gates=gates,
               swap_settings=swap, commission_settings=comm,
               delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))


def _ramp(sign, n=1200, step=0.25, tail=200):
    """A monotone 0.25-pip-per-tick ramp (300 pips over n=1200 ticks at a
    30s cadence) plus a flat tail. sign=-1 drowns a BUY basket, sign=+1 a
    SELL one; the tier take (20 pips) can never fire on the losing side, so
    only the money stop can close these baskets."""
    rows, s, px = [], 0, 1.1000
    rows.append((s, px)); s += TICK_SEC
    for _ in range(n):
        px += sign * step * PIP
        rows.append((s, px)); s += TICK_SEC
    for _ in range(tail):
        rows.append((s, px)); s += TICK_SEC
    t0 = pd.Timestamp(T0)
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=sec), b, b + 2 * PIP) for sec, b in rows],
        columns=["time", "bid", "ask"])


def _key(cycles):
    return [(c.direction, c.levels, str(c.open_time), str(c.close_time),
             round(c.profit, 6), c.closed, c.close_reason) for c in cycles]


def _ticks_held(cycle):
    return int((pd.Timestamp(cycle.close_time) - pd.Timestamp(cycle.open_time))
               .total_seconds() // TICK_SEC)


COSTS = dict(swap=SwapSettings(), comm=CommissionSettings())


# --------------------------------------------------------------- (a) BUY ---

@pytest.mark.parametrize("cls", [TickGridEngine, VectorizedTickGridEngine])
def test_buy_basket_stops_at_the_threshold_not_at_the_first_tick(cls):
    cycles = _engine(True, cls=cls,
                     close_basket_at_floating_money=STOP).run(_ramp(-1))
    closed = [c for c in cycles if c.closed]
    assert closed, f"{cls.__name__}: на падающей ленте корзина BUY не закрылась вовсе"
    first = closed[0]
    assert first.close_reason == "basket_money", (
        f"{cls.__name__}: закрытие пришло не от рычага ({first.close_reason})")
    # the stop books AT MOST X: the close happens at the crossing tick's own
    # price, so a small overshoot past -50 is expected (here -50.5)
    assert first.profit <= STOP, (
        f"{cls.__name__}: закрылось на {first.profit}, а порог {STOP} - "
        f"сравнение сработало на ПРИБЫЛЬНОЙ стороне")
    assert first.profit >= STOP - 5.0, (
        f"{cls.__name__}: перелёт за порог {first.profit - STOP} - на такой "
        f"плотной ленте это уже не перелёт на тик, а промах кандидата")
    # THE number: with the pre-T-242 comparison this was 1
    held = _ticks_held(first)
    assert held > 100, (
        f"{cls.__name__}: корзина прожила {held} тиков - столько живёт "
        f"мгновенное закрытие с первого тика, а не стоп на -50")
    assert first.levels >= 2, (
        f"{cls.__name__}: {first.levels} колено(а) - корзина не успела "
        f"долиться, значит закрылась слишком рано")


# -------------------------------------------------------------- (b) SELL ---

@pytest.mark.parametrize("cls", [TickGridEngine, VectorizedTickGridEngine])
def test_sell_basket_stops_symmetrically_on_a_rising_tape(cls):
    cycles = _engine(False, cls=cls,
                     close_basket_at_floating_money=STOP).run(_ramp(+1))
    closed = [c for c in cycles if c.closed]
    assert closed, f"{cls.__name__}: на растущей ленте корзина SELL не закрылась"
    first = closed[0]
    assert first.close_reason == "basket_money"
    assert first.profit <= STOP, (
        f"{cls.__name__}: SELL закрылся на {first.profit} при пороге {STOP}")
    assert _ticks_held(first) > 100, (
        f"{cls.__name__}: SELL закрылся почти сразу - знак не перевёрнут "
        f"на продающей стороне")


# ----------------------------------------------------- (c) triple parity ---

def test_slow_fast_interleaved_parity_with_the_stop_on():
    """Swap + commission ON, so the day-keyed trigger cache and the
    cent-rounding refinement are exercised on the stop side too."""
    tape = _ramp(-1, n=1400)
    slow = _key(_engine(True, **COSTS,
                        close_basket_at_floating_money=STOP).run(tape))
    fast = _key(_engine(True, cls=VectorizedTickGridEngine, **COSTS,
                        close_basket_at_floating_money=STOP).run(tape))
    assert slow == fast, (
        "slow и fast разошлись при ВКЛЮЧЁННОМ денежном стопе - экстремум "
        "куска или направление сравнения в событийном обходе неверны")
    assert any(c[6] == "basket_money" for c in slow), (
        "рычаг не сработал ни разу - лента не нагружает ветку, парность пуста")

    g_slow = GateTimers()
    s_slow = _engine(False, gates=g_slow, **COSTS,
                     close_basket_at_floating_money=STOP)
    l_slow = _engine(True, gates=g_slow, **COSTS,
                     close_basket_at_floating_money=STOP)
    s_cyc, l_cyc = run_interleaved(s_slow, l_slow, tape, deposit=100_000.0,
                                   stop_out_level_percent=50.0)
    g_fast = GateTimers()
    s_fast = _engine(False, cls=VectorizedTickGridEngine, gates=g_fast, **COSTS,
                     close_basket_at_floating_money=STOP)
    l_fast = _engine(True, cls=VectorizedTickGridEngine, gates=g_fast, **COSTS,
                     close_basket_at_floating_money=STOP)
    s_fcyc, l_fcyc = run_interleaved_fast(s_fast, l_fast, tape,
                                          deposit=100_000.0,
                                          stop_out_level_percent=50.0)
    assert _key(s_cyc) == _key(s_fcyc), "interleaved SHORT разошёлся со slow"
    assert _key(l_cyc) == _key(l_fcyc), "interleaved LONG разошёлся со slow"
    assert any(c.close_reason == "basket_money" for c in l_cyc), (
        "в interleaved стоп не сработал - парность сторон ничего не проверила")


# ------------------------------------------- (d) X == 0 and X > 0 untouched ---

@pytest.mark.parametrize("is_buy", [True, False])
@pytest.mark.parametrize("x", [0.0, 0.5, 5.0])
def test_non_negative_threshold_keeps_the_basket_direction(is_buy, x):
    """The take path's comparison direction must be bit-identical to the
    pre-T-242 engine: dir_buy == is_buy for every X >= 0."""
    eng = _engine(is_buy, close_basket_at_floating_money=x)
    assert eng._money_close_dir_buy() is is_buy
    eng_stop = _engine(is_buy, close_basket_at_floating_money=-abs(x) - 1.0)
    assert eng_stop._money_close_dir_buy() is (not is_buy)


def test_lever_off_is_inert_on_the_same_tape():
    """X == 0: no money close anywhere, and slow == fast - the tape that
    fires the stop six times must be silent with the lever off."""
    tape = _ramp(-1)
    slow = _key(_engine(True).run(tape))
    fast = _key(_engine(True, cls=VectorizedTickGridEngine).run(tape))
    assert slow == fast
    assert not any(c[6] == "basket_money" for c in slow), (
        "рычаг сработал при X = 0 - выключенное состояние перестало быть "
        "выключенным"
    )


@pytest.mark.parametrize("cls", [TickGridEngine, VectorizedTickGridEngine])
def test_positive_threshold_is_still_a_take(cls):
    """The T-151 contract, re-asserted from the stop's own file: X > 0 fires
    on the WINNING side and books at least X."""
    cycles = _engine(True, cls=cls, take_proffit=200,
                     close_basket_at_floating_money=5.0).run(_ramp(+1))
    money = [c for c in cycles if c.close_reason == "basket_money"]
    assert money, f"{cls.__name__}: тейк X = 5.0 не сработал на растущей ленте"
    assert money[0].profit >= 5.0, (
        f"{cls.__name__}: денежный ТЕЙК забронировал {money[0].profit} < 5.0")


# -------------------------------------------- (e) the fast pending-skip path ---

def _gap_tape():
    """A shallow dive, a 120-pip GAP (arms the op_stop pending ladder), then
    a long slow descent. The money stop therefore has to fire while the
    pending machinery is live, i.e. through _pending_skip_candidate."""
    rows, s, px = [], 0, 1.1000
    rows.append((s, px)); s += TICK_SEC
    for _ in range(60):
        px -= 0.25 * PIP
        rows.append((s, px)); s += TICK_SEC
    px -= 120 * PIP
    rows.append((s, px)); s += TICK_SEC
    for _ in range(1500):
        px -= 0.25 * PIP
        rows.append((s, px)); s += TICK_SEC
    for _ in range(200):
        rows.append((s, px)); s += TICK_SEC
    t0 = pd.Timestamp(T0)
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=sec), b, b + 2 * PIP) for sec, b in rows],
        columns=["time", "bid", "ask"])


def test_pending_skip_path_with_the_stop(monkeypatch):
    """The skip candidate must be CONSULTED (otherwise this is a parity test
    of a path that never ran) and must not jump past the stop crossing.

    Honest limit of this check: in the pending branch a wrong extremum
    degrades to safety, not to a wrong answer - for a BUY stop the trigger
    sits below the live bid, so the pre-T-242 form (bid_max, >=) returns i
    and simply disables the skip. What the flip buys here is the SKIP; what
    it must not buy is a skip PAST the crossing, and that is what parity
    with the slow engine measures. The event walk (money_next closes the
    basket directly) is where a wrong direction is fatal - test (c) above.
    """
    tape = _gap_tape()
    pend = dict(gap_control="op_stop", gap_max_order_stop=3,
                close_basket_at_floating_money=STOP)
    slow = _key(_engine(True, **pend).run(tape))

    calls = []
    orig = VectorizedTickGridEngine._pending_skip_candidate

    def spy(self, *a, **kw):
        out = orig(self, *a, **kw)
        calls.append(out)
        return out

    monkeypatch.setattr(VectorizedTickGridEngine, "_pending_skip_candidate", spy)
    fast_eng = _engine(True, cls=VectorizedTickGridEngine, **pend)
    fast = _key(fast_eng.run(tape))

    assert calls, ("_pending_skip_candidate ни разу не вызван - гэп не поднял "
                   "лестницу, тест не про отложенный путь")
    assert slow == fast, ("fast разошёлся со slow на отложенном пути со стопом - "
                          "кандидат пропуска перепрыгнул пересечение")
    assert sum(1 for c in slow if c[6] == "basket_money") >= 2, (
        "стоп сработал меньше двух раз - лента не держит отложенный путь "
        "под рычагом")
