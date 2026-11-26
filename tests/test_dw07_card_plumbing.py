# -*- coding: utf-8 -*-
"""dw-07 (rv-drivers-3 H6, repro R1): lab scripts read cards with glob("*.json"),
name[:-5] and json.load, so a card compressed to .json.gz (T-231) vanished from the
census without a word. Every test below puts ONE card on disk as .json.gz only and
asserts the script sees it - RED on the old code, green through cardfile."""
import io
import os
import re
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge.catalog import cardfile  # noqa: E402

pytestmark = pytest.mark.guard                  # synthetic cards, 13 tests in ~4 s: runs on every commit (landed from the cloud run dw-07, 02.10)

ELEVEN = ["t167_axis_rotation_check", "t180_degenerate_census", "t180_zero_lot_census",
          "t182_integrity", "t173_symbol_holdout", "t204_bucket_rank",
          "t206_volpause_sweep", "t199_judge", "t189_cost_experiment",
          "t207_precursors", "side_lot_sweep"]

METRICS = {"net_profit_liquidation": 1000.0, "equity_max_drawdown": 500.0, "trades": 40,
           "net_profit": 1000.0}


def _card(lots=0.01, key=None):
    cycles = [
        {"open_time": "2024-01-02 10:00:00", "close_time": "2024-01-02 12:00:00",
         "levels": 3, "profit": 5.0, "closed": True},
        {"open_time": "2024-01-03 10:00:00", "close_time": "2024-01-03 12:00:00",
         "levels": 2, "profit": 4.0, "closed": True},
    ]
    return {
        "key": key,
        "config": {"lots_base_buy": lots, "lots_base_sell": lots,
                   "max_lot_base_buy": 5.0, "max_lot_base_sell": 5.0},
        "summary": {"ruin": 0.0},
        "payload": {"metrics": dict(METRICS)},
        "test_runs": [dict(METRICS, cycles=cycles)],
    }


def _put_gz(dir_, name, card):
    os.makedirs(dir_, exist_ok=True)
    p = os.path.join(str(dir_), name + ".json.gz")
    cardfile.write_json(p, card)
    return p


def test_t167_load_cards_reads_gz(tmp_path):
    import t167_axis_rotation_check as m
    _put_gz(tmp_path, "aaaa1111", _card())
    assert len(m.load_cards(str(tmp_path))) == 1


def test_t180_degenerate_card_rows_fast_deep_verify(tmp_path):
    import t180_degenerate_census as m
    _put_gz(tmp_path, "aaaa1111", _card())
    assert len(m.card_rows(str(tmp_path))) == 1
    assert len(m.card_rows(str(tmp_path), deep=True)) == 1
    m.CAT = str(tmp_path.parent)
    assert m.verify(tmp_path.name) == 0          # 2 = "nothing to verify"


def test_t180_zero_lot_catalog_rows_and_cert(tmp_path):
    import t180_zero_lot_census as m
    _put_gz(tmp_path, "aaaa1111", _card())
    _put_gz(tmp_path, "aaaa1111.cert", _card())      # a certificate is not a card
    rows = m.catalog_rows(str(tmp_path))
    assert [r["file"] for r in rows] == ["aaaa1111.json.gz"]


def test_t182_scan_counts_gz_card(tmp_path):
    import t182_integrity as m
    _put_gz(tmp_path, "aaaa1111", _card())
    now = time.time()
    got = m.scan(str(tmp_path), now - 3600, now + 3600)
    assert got["inside"][m.OK] == 1


def test_t173_own_cards_sees_gz(tmp_path, monkeypatch):
    import t173_symbol_holdout as m
    _put_gz(tmp_path, "leg_one", _card())
    cardfile.write_json(os.path.join(str(tmp_path), "arms.json"), {"fingerprints": {}})
    monkeypatch.setattr(m, "holdout_dir", lambda s: str(tmp_path))
    assert m.own_cards("EURUSD") == {"leg_one"}


def test_t204_load_card_gz_and_stem(tmp_path):
    import t204_bucket_rank as m
    p = _put_gz(tmp_path, "aaaa1111", _card())
    got = m.load_card(p)
    assert got is not None and got[1] == "aaaa1111"      # was "aaaa1111.js"-style slice


def test_t206_report_reads_gz(tmp_path, monkeypatch, capsys):
    import t206_volpause_sweep as m
    monkeypatch.setattr(m, "ROOT", str(tmp_path))
    _put_gz(os.path.join(str(tmp_path), "run_catalog", "T206_VOLPAUSE_EURUSD"),
            "control", _card())
    m.report("EURUSD")
    out = capsys.readouterr().out
    assert "карточек нет" not in out and "control" in out


def test_t199_load_gz(tmp_path, monkeypatch):
    import t199_judge as m
    monkeypatch.setattr(m, "ROOT", str(tmp_path))
    _put_gz(os.path.join(str(tmp_path), "run_catalog", "KMK_EURUSD"),
            "EURUSD_ml1.5_d300", _card())
    got = m.load("EURUSD")
    assert list(got) == [(30000, 1.5)]


def test_t189_champion_lot_reads_gz_card(tmp_path, monkeypatch):
    import t189_cost_experiment as m
    monkeypatch.setattr(m, "ROOT", str(tmp_path))
    jd = os.path.join(str(tmp_path), "run_catalog", "T159_V2_JUDGE", "CATX")
    os.makedirs(jd)
    cardfile.write_json(os.path.join(jd, "champion.json"), {"champion": "abcdef1234567890"})
    _put_gz(os.path.join(str(tmp_path), "run_catalog", "CATX"), "run_abcdef12", _card(lots=0.07))
    assert m.champion_lot("CATX") == pytest.approx(0.07)


def test_no_json_glob_or_slice_left_in_the_eleven():
    pat = re.compile(r'glob\([^\n]*\*\.json|\[:-5\]')
    bad = []
    for name in ELEVEN:
        with io.open(os.path.join(ROOT, "scripts", name + ".py"), encoding="utf-8") as fh:
            for i, line in enumerate(fh, 1):
                if pat.search(line):
                    bad.append("%s:%d" % (name, i))
    # t206 globs scratch/vol_windows interval files, which are not cards
    bad = [b for b in bad if not b.startswith("t206_volpause_sweep:")]
    assert not bad, bad
