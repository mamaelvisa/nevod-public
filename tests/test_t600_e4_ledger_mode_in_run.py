"""T-600 E4 (18.10.2026): the in-run копилка of the interleaved account is switched by the MODE, not by the truthiness of its string.

THE HOLE. `run_fixed_pass` -> `run_one_trial` -> `run_interleaved_fast(ledger_sweep=...)` handed the money-handling mode over as it came. Every history run of the lab passes the string "none"
(scripts/t485_reserve.py), which is TRUTHY: the account swept inside the run - the running balance lost every win while the balance-scaled lots, the margin gate and the account guards read it - and the
string "withdraw" (judged afterwards by ledger.run_withdrawal on the finished curves, never in the run) did the same. The post-hoc stop-out code already normalised the mode (stop_out._ledger_mode); the
drivers did not. `tick_core._in_run_sweep` is now the one place both interleaved drivers get their flag from: True and "sweep" sweep, False, None, "none" and "withdraw" leave the balance plain, and an
unknown value is refused.

THE SCENE: a BUY basket sized by the balance (currency_for_min_lot 100: 1.00 lot at 10 000) wins 280 (closed at the 1.1030 bid, 28 pips above its 1.1002 fill) and the next basket opens two ticks later (a 45 s pause: the sweep is booked by the
prelude of the tick AFTER the close, so a same-tick reopen would still see the plain balance). Plain balance: 10 280 -> 1.02 lot. Swept: the active balance stays 10 000 -> 1.00 lot and the engine reports
ledger_withdrawn ~ 280.
"""
import numpy as np
import pytest

from python_bridge.engine.tick_core import GateTimers, TickGridEngine, _in_run_sweep, run_interleaved
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

from test_t523_core_review import FB_BASE, VEC, _build, _fb_tape

pytestmark = pytest.mark.guard

BASE = dict(FB_BASE, take_proffit=20, tp_type="tp_avg", multi_lots_level1=0, multi_lots_factor=1.0, take_profit_control_timing=0,
            currency_for_min_lot=100, use_balance_for_mm=True, pause_on_close_in_sec=45)     # the pause puts the next basket AFTER the tick whose prelude books the sweep
TAPE = _fb_tape([1.1000] * 3 + [1.1010, 1.1020, 1.1030] + [1.1030] * 6)
DRIVERS = {"slow": (TickGridEngine, run_interleaved), "fast": (VEC, run_interleaved_fast)}


def _run(driver, ledger):
    cls, runner = DRIVERS[driver]
    g = GateTimers()
    short = _build(cls, BASE, is_buy=False, gates=g, quiet=True)
    long_ = _build(cls, BASE, is_buy=True, gates=g)
    _sc, lc = runner(short, long_, TAPE.copy(), deposit=10_000.0, stop_out_level_percent=50.0, ledger_sweep=ledger)
    return long_, lc


PLAIN = [False, None, "none", "withdraw", np.False_]
SWEPT = [True, "sweep", np.True_]


def test_1_the_flag_is_the_mode_not_the_truthiness_of_a_string():
    assert [_in_run_sweep(v) for v in PLAIN] == [False] * len(PLAIN)
    assert [_in_run_sweep(v) for v in SWEPT] == [True] * len(SWEPT)
    assert (_in_run_sweep(0), _in_run_sweep(1), _in_run_sweep(np.int64(1))) == (False, True, True)       # the old 0/1 callers keep their truthiness
    for bad in ("weekly", "", 2.5, [1]):
        with pytest.raises(ValueError, match="unknown ledger mode"):
            _in_run_sweep(bad)


@pytest.mark.parametrize("driver", sorted(DRIVERS))
def test_2_the_scene_is_not_vacuous_the_sweep_changes_the_next_lot(driver):
    long_, lc = _run(driver, True)
    assert lc[0].close_reason == "tp" and round(float(lc[0].profit), 2) == 280.0, [(c.close_reason, c.profit) for c in lc]
    assert len(long_.orders) == 1 and long_.orders[0].lot == 1.00, [o.lot for o in long_.orders]
    assert 279.0 < long_.ledger_withdrawn < 281.0


@pytest.mark.parametrize("driver", sorted(DRIVERS))
@pytest.mark.parametrize("ledger", PLAIN, ids=lambda v: repr(v))
def test_3_a_plain_mode_leaves_the_balance_alone_in_the_run(driver, ledger):
    """Red before the fix for "none" and "withdraw": the lot of the second basket was 1.00 (swept) instead of 1.02, and the engine carried a ledger_withdrawn."""
    long_, lc = _run(driver, ledger)
    assert len(long_.orders) == 1 and long_.orders[0].lot == 1.02, "%s %r: the next basket opened with %s" % (driver, ledger, [o.lot for o in long_.orders])
    assert getattr(long_, "ledger_withdrawn", None) is None


@pytest.mark.parametrize("driver", sorted(DRIVERS))
@pytest.mark.parametrize("ledger", SWEPT[1:], ids=lambda v: repr(v))
def test_4_the_swept_spellings_sweep_alike(driver, ledger):
    long_, _lc = _run(driver, ledger)
    ref, _ = _run(driver, True)
    assert long_.orders[0].lot == ref.orders[0].lot == 1.00 and long_.ledger_withdrawn == ref.ledger_withdrawn
