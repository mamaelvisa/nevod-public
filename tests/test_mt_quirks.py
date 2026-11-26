"""mt_quirks (TLAP T07, docs/TLAP_BACKLOG.md): the author-acknowledged
MT4/MT5 tester stop-timing bug on JPY/CAD/CHF-quoted pairs."""

from python_bridge.mt_quirks import has_floating_stop_timing_bug, mt_stop_timing_caveat


def test_jpy_quoted_pairs_are_flagged():
    assert has_floating_stop_timing_bug("USDJPY")
    assert has_floating_stop_timing_bug("EURJPY")
    assert has_floating_stop_timing_bug("gbpjpy")  # case-insensitive


def test_cad_and_chf_quoted_pairs_are_flagged():
    assert has_floating_stop_timing_bug("USDCAD")
    assert has_floating_stop_timing_bug("EURCHF")


def test_other_quote_currencies_are_not_flagged():
    assert not has_floating_stop_timing_bug("EURUSD")
    assert not has_floating_stop_timing_bug("GBPAUD")
    assert not has_floating_stop_timing_bug("AUDNZD")


def test_non_fx_symbols_are_never_flagged():
    assert not has_floating_stop_timing_bug("XAUUSD")
    assert not has_floating_stop_timing_bug("BTCUSD")


def test_caveat_present_only_on_stop_out_for_a_flagged_symbol():
    assert mt_stop_timing_caveat("USDJPY", True) is not None
    assert "MT4/MT5 tester" in mt_stop_timing_caveat("USDJPY", True)


def test_caveat_absent_without_a_stop_out():
    assert mt_stop_timing_caveat("USDJPY", False) is None
    assert mt_stop_timing_caveat("USDJPY", None) is None


def test_caveat_absent_for_an_unflagged_symbol_even_with_a_stop_out():
    assert mt_stop_timing_caveat("EURUSD", True) is None


def test_attach_caveat_on_a_quality_dict_not_a_list():
    """Regression: warnings from tick_cache.assert_data_verified is a
    QUALITY DICT (or None), never a list - the first T07 wiring called
    .append() on it and crashed exactly on the runs the caveat exists
    for (real incident 2026-07-17, CHFJPY/NZDJPY pilot reruns)."""
    from python_bridge.mt_quirks import attach_caveat

    quality = {"gaps": [], "bad_data_percent": 0.1}
    out = attach_caveat(quality, "some caveat")
    assert out is quality  # same dict, mutated in place
    assert out["caveats"] == ["some caveat"]
    assert out["gaps"] == [] and out["bad_data_percent"] == 0.1  # original shape untouched


def test_attach_caveat_creates_a_dict_when_warnings_is_none():
    from python_bridge.mt_quirks import attach_caveat

    out = attach_caveat(None, "some caveat")
    assert out == {"caveats": ["some caveat"]}


def test_attach_caveat_none_caveat_is_a_no_op():
    from python_bridge.mt_quirks import attach_caveat

    quality = {"gaps": []}
    assert attach_caveat(quality, None) is quality
    assert "caveats" not in quality
    assert attach_caveat(None, None) is None


def test_attach_caveat_accumulates_multiple_caveats():
    from python_bridge.mt_quirks import attach_caveat

    out = attach_caveat(None, "first")
    out = attach_caveat(out, "second")
    assert out["caveats"] == ["first", "second"]
