# -*- coding: utf-8 -*-
"""dw-05 (rv-drivers-2 F1): scripts/t155_slippage.py priced the T-120 cost correction with ONE median
pooled over every symbol of the book.

In the live piggy bank 1322 of 1368 judged pairs are gold (verdicts_0930, UNVERIFIED here: no live data in
this clone), so the "slippage" applied to AUDUSD and GBPUSD was gold's, in gold's pips. The correction
must be per symbol, gated by that symbol's own n, and print the mean beside the median (a median of 70%
exact fills is 0.0 while the mean cost is not). Hermetic: synthetic pairs, stubbed pip sizes.
"""
import contextlib
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t155_slippage as S  # noqa: E402
import pytest  # noqa: E402

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)

PIPS = {"XAUUSD": 0.01, "AUDUSD": 0.0001, "GBPUSD": 0.0001}
DIAG = {"intents": 0, "results": 0, "not_filled": 0, "unpaired_intents": 0, "unpaired_results": 0}
SRC = {"wal": "-", "out": "-", "wal_lines": 0, "wal_bad": 0, "ds_pairs": 0, "ds_bad": 0, "appended": 0}


def _pairs(sym, n, adverse_pips, start=0):
    out = []
    for i in range(n):
        px = 2000.0 if sym == "XAUUSD" else 0.66
        adv = adverse_pips(i)
        out.append({"cid": "%s-%d" % (sym, start + i), "op": "market_open", "is_buy": True, "symbol": sym,
                    "intent_price": px, "fill_price": px + adv * PIPS[sym],
                    "intent_ts": 1785704400.0 + 600 * i, "result_ts": 1785704400.0 + 600 * i + 1})
    return out


def _run(pairs, min_pairs, monkeypatch):
    monkeypatch.setattr(S, "pip_size", lambda s: (PIPS.get(S.broker_root(s)), "test"))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = S.report(pairs, min_pairs, DIAG, SRC)
    return rc, buf.getvalue()


def _corr_lines(txt, sym):
    tail = txt.split("ПОПРАВКА К ДОЛЕ ИЗДЕРЖЕК", 1)[1]
    return [ln for ln in tail.splitlines() if ln.strip().startswith(sym)]


def test_gold_does_not_price_audusd(monkeypatch):
    # 1322 gold fills at 20 of gold's pips; 46 AUDUSD fills: 70% exact, 30% at 0.5 pip
    pairs = _pairs("XAUUSD", 1322, lambda i: 20.0)
    pairs += _pairs("AUDUSD", 46, lambda i: 0.5 if i % 10 < 3 else 0.0)
    rc, txt = _run(pairs, 30, monkeypatch)
    assert rc == 0
    aud = _corr_lines(txt, "AUDUSD")
    assert aud, txt[-1500:]
    shares = [int(x) for ln in aud for x in re.findall(r"(\d+)%", ln)]
    assert shares and max(shares) <= 100, aud              # pooled gold median gave 2027%
    joined = " ".join(aud)
    assert "средн" in joined and "медиан" in joined, aud
    # median 0.0 -> (0.534 + 0) / 2 = 27%; mean 15 x 0.5 / 46 = 0.163 -> (0.534 + 2 x 0.163) / 2 = 43%
    assert "27%" in joined and "43%" in joined, aud


def test_per_symbol_gate(monkeypatch):
    # gold alone passes the gate; AUDUSD with 20 pairs < 30 must NOT be corrected with gold's number
    pairs = _pairs("XAUUSD", 1322, lambda i: 20.0) + _pairs("AUDUSD", 20, lambda i: 0.1)
    rc, txt = _run(pairs, 30, monkeypatch)
    aud = _corr_lines(txt, "AUDUSD")
    assert aud and "20 < 30" in " ".join(aud), aud
    shares = [int(x) for ln in aud for x in re.findall(r"(\d+)%", ln)]
    assert max(shares, default=0) <= 100, aud
    gbp = _corr_lines(txt, "GBPUSD")
    assert gbp and "0 < 30" in " ".join(gbp), gbp


def test_no_symbol_reaches_gate_refuses(monkeypatch):
    pairs = _pairs("XAUUSD", 20, lambda i: 20.0) + _pairs("AUDUSD", 20, lambda i: 0.1)
    rc, txt = _run(pairs, 30, monkeypatch)
    assert rc == 2 and "ОТКАЗ СУДИТЬ" in txt
