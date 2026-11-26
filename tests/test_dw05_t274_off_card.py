# -*- coding: utf-8 -*-
"""dw-05 (rv-shared-2 F03): scripts/t274_side_doctor.py off_card fell back to hits[0] in a paid book.

With a paid book (pad > 0) and no card carrying the CURRENT champion and the pad, the function silently
returned hits[0] - the pad-less free-tape card, which sorts first exactly because it has no pad suffix -
and judge_off / off_half judged a free-tape switch-off against a champion that pays the spread (the
17.09 no-spread incident class). It must return None and name the cards it looked for.
Hermetic: temp dir, stubbed pad/champion lookups.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t274_side_doctor as D  # noqa: E402

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)


@pytest.fixture
def book(tmp_path, monkeypatch):
    def make(names, pad=0.30):
        for name in names:
            (tmp_path / (name + ".json")).write_text(json.dumps({"name": name}), encoding="utf-8")
        monkeypatch.setattr(D, "catalog_off", lambda s, side, p="robo": str(tmp_path))
        monkeypatch.setattr(D, "pad_of", lambda s, p="robo": pad)
        monkeypatch.setattr(D, "champion_id", lambda s, p="robo": "newchamp")
    return make


def test_paid_book_without_matching_card_returns_none(book, capsys):
    book(["cadchf_no_buy",                                  # free tape, pre-17.09
          "cadchf_no_buy_pad0p30_fix274_poldchamp"])        # paid, but another champion
    got = D.off_card("CADCHF", "buy")
    assert got is None, "judge would read %r" % (got or {}).get("name")
    err = capsys.readouterr().err
    assert "cadchf_no_buy_pad0p30_fix274_pnewchamp" in err   # names what it looked for


def test_paid_book_prefers_current_champion(book):
    book(["cadchf_no_buy", "cadchf_no_buy_pad0p30", "cadchf_no_buy_pad0p30_fix274_pnewchamp"])
    assert D.off_card("CADCHF", "buy")["name"] == "cadchf_no_buy_pad0p30_fix274_pnewchamp"


def test_free_book_still_reads_the_free_card(book):
    book(["cadchf_no_buy"], pad=0.0)
    assert D.off_card("CADCHF", "buy")["name"] == "cadchf_no_buy"


def test_want_pad_false_still_reads_first_card(book):
    book(["cadchf_no_buy", "cadchf_no_buy_pad0p30_fix274_poldchamp"])
    assert D.off_card("CADCHF", "buy", want_pad=False)["name"] == "cadchf_no_buy"
