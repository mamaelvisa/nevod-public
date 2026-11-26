# -*- coding: utf-8 -*-
"""dw-05 (rv-shared-3 H3): scripts/t215_plank.py collect() kept the LAST catalog of a symbol in glob order.

Two catalogs of one symbol (T215_REALMONEY_<SYM>__p<rid>, a re-stamped champion) were resolved by
sorted() over the run ids - alphabetical, not "the newest", and not "the current champion's" either.
The pick must be the catalog of the symbol's EFFECTIVE champion (scripts/champions.py, the same registry
every driver uses); when that cannot decide, collect() refuses instead of guessing.
Hermetic: temp catalogs, a stubbed champion lookup.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t215_plank as P  # noqa: E402

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)

PAYLOAD = {"date_from": "2022-06-01", "date_to": "2024-06-01",
           "hourly_curves": {"long": {"floating_min": [-100.0], "margin_close": [40.0]},
                             "short": {"floating_min": [-50.0], "margin_close": [10.0]}},
           "metrics": {"net_profit_liquidation": 0.0, "trades": 10, "cycles": 5, "sub_periods": []}}


def _cat(root, sym, rid, income):
    d = root / ("T215_REALMONEY_%s__p%s" % (sym, rid))
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({"symbol": sym, "run_id": rid}), encoding="utf-8")
    pl = dict(PAYLOAD, metrics=dict(PAYLOAD["metrics"], net_profit_liquidation=income))
    (d / "realmoney.json").write_text(json.dumps({"payload": pl}), encoding="utf-8")


def test_two_catalogs_pick_the_current_champion(tmp_path, monkeypatch):
    _cat(tmp_path, "EURUSD", "00001111", 222.0)      # the champion's catalog, sorts FIRST
    _cat(tmp_path, "EURUSD", "ffff0000", 111.0)      # an old one, sorts last
    monkeypatch.setattr(P, "_champion_rid", lambda sym: "00001111", raising=False)
    rows = P.collect(str(tmp_path / "T215_REALMONEY_*__p*"))
    assert len(rows) == 1
    assert rows[0]["income"] == 222.0, rows[0]["catalog"]


def test_two_catalogs_without_a_champion_refuse(tmp_path, monkeypatch):
    _cat(tmp_path, "EURUSD", "00001111", 222.0)
    _cat(tmp_path, "EURUSD", "ffff0000", 111.0)
    monkeypatch.setattr(P, "_champion_rid", lambda sym: "", raising=False)
    with pytest.raises(SystemExit) as ex:
        P.collect(str(tmp_path / "T215_REALMONEY_*__p*"))
    assert "00001111" in str(ex.value) and "ffff0000" in str(ex.value)


def test_one_catalog_per_symbol_is_kept(tmp_path, monkeypatch):
    _cat(tmp_path, "EURUSD", "00001111", 222.0)
    _cat(tmp_path, "GBPUSD", "abcd0000", 5.0)
    monkeypatch.setattr(P, "_champion_rid", lambda sym: "", raising=False)
    rows = P.collect(str(tmp_path / "T215_REALMONEY_*__p*"))
    assert [r["symbol"] for r in rows] == ["EURUSD", "GBPUSD"]
