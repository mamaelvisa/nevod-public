# -*- coding: utf-8 -*-
"""T-148: the band-epoch registry holds the "expansion only as an A/B" rule
in code. A band edit that skips the registry, or an epoch without a date /
grounding / evidence, must turn the suite red - the v2 epoch was formalized
by hand and correctly, the NEXT one may be attempted by someone in a hurry
(the exact failure the operator's 24.08 rule names)."""
import datetime
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.config import (  # noqa: E402
    BAND_EPOCHS,
    SEARCH_BANDS,
    current_band_epoch,
)

pytestmark = pytest.mark.guard


def test_current_bands_are_the_last_epoch():
    assert current_band_epoch()["bands"] == SEARCH_BANDS, (
        "SEARCH_BANDS изменён мимо реестра эпох: оформи новую эпоху в "
        "BAND_EPOCHS (дата, задача, основание A/B) - правило T-148")


def test_every_epoch_carries_date_task_and_basis():
    for ep in BAND_EPOCHS:
        for field in ("epoch", "date", "task", "basis", "bands"):
            assert ep.get(field), f"эпоха {ep.get('epoch')!r} без поля {field}"
        # a date must be a real ISO date, not a placeholder
        datetime.date.fromisoformat(ep["date"])
        assert len(ep["basis"]) >= 20, (
            f"эпоха {ep['epoch']}: основание короче 20 символов - это не "
            f"основание, а отписка")


def test_epochs_are_chronological_and_unique():
    dates = [ep["date"] for ep in BAND_EPOCHS]
    assert dates == sorted(dates)
    names = [ep["epoch"] for ep in BAND_EPOCHS]
    assert len(names) == len(set(names))


def test_epoch_v1_keeps_the_historical_bands():
    """The pre-v2 bands are part of the record: campaigns before 24.08 were
    searched in 8-40 / 8-25 and are not comparable to v2 catalogs."""
    v1 = BAND_EPOCHS[0]["bands"]["FX"]
    assert v1["grid_step_base_pips"] == (8, 40)
    assert v1["take_proffit_base_pips"] == (8, 25)
