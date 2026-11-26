# -*- coding: utf-8 -*-
"""T-561 bundle test: a FREEZE raised by the RECONNECT preflight clears itself once the permission holds.

06.10.2026 17:06-17:08 the link of the Alfa terminal blinked. On the reconnect the driver reruns the startup preflight (`_poll_health` -> `_preflight(allow_wait=True)`),
two bots read `account_info().trade_allowed` as False for a moment and froze with `preflight_A4`. The health poll clears only `autotrading` and `symbol_mode`
(driver.py header: "Health-poll freezes auto-clear when their condition clears; everything else needs operator_unfreeze()"), and operator_unfreeze() has no interface
but a restart: both bots stayed FROZEN for hours with the account long since allowed again.

The patch (live_preflight_freeze_autoclear.patch) re-reads the two permissions in the health poll and clears `preflight_A4` / `preflight_A5` the moment they hold.
Pinned here:

* A4 raised at the reconnect clears when the account allows trading (and trade_expert) again - and the bot trades again;
* A5 (terminal AutoTrading) the same;
* a REAL disable stays frozen for as long as it lasts (account trade_allowed False, or expert advisors disabled);
* a freeze of ANOTHER tag (preflight_A10, a drift of the symbol spec) is never cleared by the permission poll;
* a second blip freezes again and clears again.

Named `bundle_*` so that a full-suite run does not collect it before the patch is applied. At the application: copy it to tests/test_t561_preflight_freeze_clear.py
and run it with tests/test_live_driver.py (the rig is the driver tests' own: real LiveDriver over StubMT5, no terminal).
"""
from test_live_driver import _rig


def _blip(stub, driver, **reading):
    """The link drops (WAIT), then returns with the given readings in force for the reconnect preflight and the poll that follows."""
    stub.connected = False
    driver.loop_once()
    for key, val in reading.items():
        setattr(stub, key, val)
    stub.connected = True
    driver.loop_once()


def _frozen(driver):
    return set(driver.broker.frozen_reasons)


def test_a4_from_the_reconnect_clears_when_the_account_allows_and_the_bot_trades_again(tmp_path):
    stub, driver = _rig(tmp_path)
    driver.startup()
    _blip(stub, driver, acc_trade_allowed=False)
    assert "preflight_A4" in _frozen(driver), "the reconnect preflight did not freeze on the blip: the scenario is not what happened on 06.10"
    n_sent = len(stub.sent)
    refused = driver.broker.market_open(True, 0.01, 1.1002, None)
    assert refused.__class__.__name__ == "Refusal" and len(stub.sent) == n_sent                 # F1: new exposure refused while frozen

    stub.acc_trade_allowed = True                                                               # the account says yes again
    driver.loop_once()
    assert "preflight_A4" not in _frozen(driver), "preflight_A4 stayed frozen after the account allowed trading again"
    assert not _frozen(driver)
    driver.broker.market_open(True, 0.01, 1.1002, None)
    assert len(stub.sent) == n_sent + 1                                                         # and the bot can open again


def test_a5_from_the_reconnect_clears_when_autotrading_returns(tmp_path):
    stub, driver = _rig(tmp_path)
    driver.startup()
    _blip(stub, driver, term_trade_allowed=False)
    assert "preflight_A5" in _frozen(driver) and "autotrading" in _frozen(driver)
    stub.term_trade_allowed = True
    driver.loop_once()
    assert not _frozen(driver), "frozen after AutoTrading returned: %r" % (sorted(_frozen(driver)),)


def test_a_real_disable_stays_frozen_for_as_long_as_it_lasts(tmp_path):
    stub, driver = _rig(tmp_path)
    driver.startup()
    _blip(stub, driver, acc_trade_allowed=False)
    for _ in range(3):
        driver.loop_once()
    assert "preflight_A4" in _frozen(driver)                                                    # account still disabled: no clearing
    stub.acc_trade_allowed = True
    stub.trade_expert = False                                                                   # expert advisors disabled is the second clause of A4
    driver.loop_once()
    assert "preflight_A4" in _frozen(driver)
    stub.trade_expert = True
    driver.loop_once()
    assert "preflight_A4" not in _frozen(driver)


def test_a_freeze_of_another_tag_is_never_cleared_by_the_permission_poll(tmp_path):
    stub, driver = _rig(tmp_path)
    driver.startup()
    driver._freeze("preflight_A10", "A10: symbol spec drifted since the backtest")
    for _ in range(3):
        driver.loop_once()                                                                      # every permission reads True
    assert "preflight_A10" in _frozen(driver)


def test_a_second_blip_freezes_again_and_clears_again(tmp_path):
    stub, driver = _rig(tmp_path)
    driver.startup()
    _blip(stub, driver, acc_trade_allowed=False)
    assert "preflight_A4" in _frozen(driver)
    stub.acc_trade_allowed = True
    driver.loop_once()
    assert not _frozen(driver)
    _blip(stub, driver, acc_trade_allowed=False)
    assert "preflight_A4" in _frozen(driver)
    stub.acc_trade_allowed = True
    driver.loop_once()
    assert not _frozen(driver)
