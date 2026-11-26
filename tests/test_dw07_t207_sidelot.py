# -*- coding: utf-8 -*-
"""dw-07: rv-drivers-3 H7 (R20) t207_precursors drops a symbol that fails to load and the
verdict threshold (len(per_sym_rows) - 1) shrinks with it; rv-drivers-2 A5 side_lot_sweep
keys rows by symbol so the second deposit catalog of a symbol overwrites the first."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge.catalog import cardfile  # noqa: E402

pytestmark = pytest.mark.guard                  # synthetic series and cards: runs on every commit (landed from the cloud run dw-07, 02.10)


def _series(n_days=160, seed=1):
    rng = np.random.default_rng(seed)
    times = np.datetime64("2022-06-01T00:00") + np.arange(n_days * 24) * np.timedelta64(60, "m")
    close = 1.1 * np.exp(np.cumsum(rng.normal(0, 0.003, len(times))))
    return times, close * 1.0005, close * 0.9995


def _run(m, monkeypatch, tmp_path, loader, syms):
    monkeypatch.setattr(m.adverse_runs, "load_minute_series", loader)
    out = tmp_path / "t207.txt"
    monkeypatch.setattr(sys, "argv", ["t207", "--symbols", syms, "--out", str(out)])
    return m.main(), out


def test_t207_refuses_when_a_symbol_does_not_load(tmp_path, monkeypatch, capsys):
    import t207_precursors as m

    def loader(sym, d0, d1):
        if sym == "BAD":
            raise FileNotFoundError("no ticks for BAD")
        return _series()
    rc, out = _run(m, monkeypatch, tmp_path, loader, "OKA,OKB,BAD")
    assert rc == 2
    assert not out.exists()                      # no report on a shrunken symbol set
    assert "BAD" in capsys.readouterr().err      # and the dropped symbol is NAMED


def test_t207_all_symbols_load_exit_zero(tmp_path, monkeypatch):
    import t207_precursors as m
    rc, out = _run(m, monkeypatch, tmp_path, lambda s, a, b: _series(seed=len(s)), "OKA,OKB")
    assert rc == 0 and out.exists()


def _cards(cat, with_control=True):
    def card(inc, fl):
        return {"payload": {"metrics": {"net_profit_liquidation": inc,
                                        "equity_max_drawdown": fl}}}
    os.makedirs(cat, exist_ok=True)
    if with_control:
        cardfile.write_json(os.path.join(cat, "control.json.gz"), card(1000.0, 400.0))
    cardfile.write_json(os.path.join(cat, "sell_x2.json.gz"), card(1500.0, 440.0))
    cardfile.write_json(os.path.join(cat, "buy_x2.json.gz"), card(900.0, 700.0))


def test_side_lot_paired_keeps_both_deposit_catalogs(tmp_path, monkeypatch, capsys):
    import side_lot_sweep as m
    monkeypatch.setattr(m, "ROOT", str(tmp_path))
    rc = os.path.join(str(tmp_path), "run_catalog")
    _cards(os.path.join(rc, "T4_SIDELOT_EURUSD_x2_d30000"))
    # second catalog: the SAME arm cards, but the buy arm's floor (700) exceeds a 500
    # deposit only here -> stop-out must be judged against THIS catalog's own deposit
    _cards(os.path.join(rc, "T4_SIDELOT_EURUSD_x2_d500"))
    m.paired()
    out = capsys.readouterr().out
    rows = [l for l in out.splitlines() if l.startswith("EURUSD")]
    assert len(rows) == 2, out                    # old code: one row, the last catalog won
    assert any("d30000" in r for r in rows) and any("d500" in r for r in rows)
    r500 = [r for r in rows if "d500" in r][0]
    r30000 = [r for r in rows if "d30000" in r][0]
    assert "СТОП-АУТ" in r500 and "СТОП-АУТ" not in r30000
