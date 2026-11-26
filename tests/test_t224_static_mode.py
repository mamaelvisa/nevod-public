# -*- coding: utf-8 -*-
"""T-224 (06.09): the dispatcher's cache-only flag filter must not drop
--static-mode. remote_worker supports it end to end; dropping it ran an
ADAPTIVE trial under a static card name, and the card records the REQUESTED
flags, so the swap was invisible after the fact. The filter now passes every
flag through and REFUSES loudly if a flag is ever declared unsupported."""
import os
import sys

import pytest

pytestmark = pytest.mark.guard
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import dispatch  # noqa: E402


def test_static_mode_passes_through_the_cache_only_filter():
    flags = ["--static-mode", "--interleaved", "--reference-deposit", "90000"]
    assert dispatch._cache_only_flags(flags) == flags


def test_the_old_drop_set_is_empty():
    assert not dispatch._UNSUPPORTED_ALONE and not dispatch._UNSUPPORTED_WITH_VALUE


def test_a_declared_unsupported_flag_is_refused_not_dropped(monkeypatch):
    monkeypatch.setattr(dispatch, "_UNSUPPORTED_ALONE", frozenset({"--bogus"}))
    with pytest.raises(ValueError) as e:
        dispatch._cache_only_flags(["--interleaved", "--bogus"])
    assert "T-224" in str(e.value) and "--bogus" in str(e.value)
