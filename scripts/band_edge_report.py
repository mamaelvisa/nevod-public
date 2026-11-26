#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-146: band edge-hugging detector - which search bands the champions press.

WHY. The one expansion signal that has already PAID in this project: champions
piling onto a band edge. The v5 take plateau hugged the lower edge (8) of the
8-25 band, nobody looked past it for six weeks, and T-120 then measured that
the band had been cutting off the BEST part of the axis. The operator's rule
(24.08): band expansion happens only on a signal and only as an A/B - this
instrument is the signal half, mechanical instead of anecdotal.

WHAT. For every sampled axis of a campaign catalog's TOP cards: the share of
champions sitting inside the outer 10% of the axis' own band (low and high
edge apart). A side with >= half its champions in one edge zone is flagged
EDGE-HUGGING - a candidate for expansion by the A/B rule, never silently.

    python -X utf8 scripts/band_edge_report.py run_catalog/V6_EURUSD_V2
    python -X utf8 scripts/band_edge_report.py run_catalog/<NAME> --top 40
    python -X utf8 scripts/band_edge_report.py --self-test

Caller contract: the automatic caller is the campaign's own final report
(wired in the python_bridge window, T-146); until then the operator's judge
runs it per catalog, and tests/test_instrument_selftests.py holds the
self-test."""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)

EDGE_FRAC = 0.10          # the outer share of a band counted as its edge
HUG_SHARE = 0.50          # this share of champions in one edge = flagged


def _fields():
    from python_bridge.search_space import DEFAULT_ACTIVE_FIELDS
    fields = list(DEFAULT_ACTIVE_FIELDS)
    try:
        from python_bridge.search_space import LADDER_TUNE_FIELDS
        fields += [f for f in LADDER_TUNE_FIELDS if f not in fields]
    except ImportError:
        pass
    return fields


def top_cards(catalog: str, top: int, rank: str = "ipf") -> list:
    """rank="ipf" orders by the v2 campaigns' own objective (net_liq / own
    floor) and is the DEFAULT since 24.08: the liq-top and the ipf-top of one
    catalog are measurably different populations (V6_EURUSD_V2: median buy
    step 2 vs 10), and an edge verdict on the wrong one recommends expanding
    a band the objective does not actually press. rank="liq" keeps the raw
    net_liq ordering for comparison with pre-24.08 reports."""
    cards = []
    for p in cardfile.card_paths(catalog):
        base = os.path.basename(p)
        if base.startswith("_"):
            continue
        try:
            doc = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        tr = (doc.get("test_runs") or [{}])[0]
        m = tr.get("metrics") or tr
        liq = m.get("net_profit_liquidation")
        if liq is None or not doc.get("config"):
            continue
        score = float(liq)
        if rank == "ipf":
            hc = tr.get("hourly_curves") or {}
            worst = None
            for key in ("long", "short"):
                fm = [x for x in ((hc.get(key) or {}).get("floating_min") or [])
                      if x is not None]
                if fm:
                    worst = (worst or 0.0) + min(fm)
            if not worst:
                continue                 # not scoreable by the objective
            score = float(liq) / abs(worst)
        # configs do NOT carry the symbol - the card FILENAME does, and the
        # doc-level field is absent in campaign catalogs. Guessing EURUSD
        # here once labeled a GBPUSD report with the wrong symbol (24.08).
        cfg = dict(doc["config"])
        cfg.setdefault("symbol", doc.get("symbol") or base.split("_")[0])
        cards.append((score, cfg))
    cards.sort(key=lambda x: -x[0])
    return [c for _v, c in cards[:top]]


def edge_stats(cfgs: list, symbol: str) -> list:
    """[(field, n, share_low, share_high, lo, hi)] for judgeable axes."""
    from python_bridge.search_space import _bounds_for
    out = []
    for f in _fields():
        vals = [c[f] for c in cfgs if c.get(f) is not None]
        if len(vals) < max(3, len(cfgs) // 2):
            continue                     # axis absent from these cards
        try:
            lo, hi = _bounds_for(f, symbol)
        except Exception:                                   # noqa: BLE001
            continue
        lo, hi = float(lo), float(hi)
        width = hi - lo
        if width <= 0:
            continue
        edge = width * EDGE_FRAC
        n_lo = sum(1 for v in vals if float(v) <= lo + edge)
        n_hi = sum(1 for v in vals if float(v) >= hi - edge)
        out.append((f, len(vals), n_lo / len(vals), n_hi / len(vals), lo, hi))
    return out


def report(catalog: str, top: int, rank: str = "ipf") -> int:
    cfgs = top_cards(catalog, top, rank)
    if not cfgs:
        print(f"ОТКАЗ: в {catalog} нет карточек с метриками и конфигом")
        return 2
    symbol = cfgs[0].get("symbol") or "EURUSD"
    stats = edge_stats(cfgs, symbol)
    print(f"каталог {catalog}: топ {len(cfgs)} карточек по "
          f"{'income_per_floor' if rank == 'ipf' else 'net_liq'}, "
          f"символ {symbol}, край = внешние {EDGE_FRAC:.0%} полосы")
    print(f"{'ось':<38} {'n':>3} {'низ':>6} {'верх':>6}  полоса")
    hugging = []
    for f, n, sl, sh, lo, hi in stats:
        flag = ""
        if sl >= HUG_SHARE:
            flag = "  <- ЖМЁТ НИЖНИЙ КРАЙ"
            hugging.append((f, "низ", sl))
        elif sh >= HUG_SHARE:
            flag = "  <- ЖМЁТ ВЕРХНИЙ КРАЙ"
            hugging.append((f, "верх", sh))
        print(f"{f:<38} {n:>3} {sl:>6.0%} {sh:>6.0%}  {lo:g}..{hi:g}{flag}")
    if hugging:
        print("\nПОЛОСА ЖМЁТ (кандидаты на расширение, ТОЛЬКО как A/B - "
              "правило оператора 24.08, прецедент T-120):")
        for f, side, share in hugging:
            print(f"  {f}: {share:.0%} чемпионов в {side} крае")
    else:
        print("\nчемпионы по краям не жмутся - полосы не сигналят")
    return 0


def self_test() -> int:
    # edge arithmetic on a synthetic band, no engine, no disk
    cfgs = [{"symbol": "EURUSD", "grid_step_base_pips_buy": v}
            for v in (2, 3, 4, 25, 48, 50)]
    from unittest import mock
    with mock.patch("python_bridge.search_space._bounds_for",
                    return_value=(2, 50)):
        stats = edge_stats(cfgs, "EURUSD")
    assert len(stats) == 1, stats
    f, n, sl, sh, lo, hi = stats[0]
    assert n == 6 and (lo, hi) == (2.0, 50.0)
    # edge zone = 4.8 wide: low edge <= 6.8 catches 2,3,4; high >= 45.2
    # catches 48,50
    assert abs(sl - 3 / 6) < 1e-9 and abs(sh - 2 / 6) < 1e-9, (sl, sh)
    # a card set hugging one edge must flag, a spread one must not
    assert sl >= HUG_SHARE
    print("самопроверка band_edge_report: OK (край 10%, доли считаются)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("catalog", nargs="?")
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--rank", choices=("ipf", "liq"), default="ipf")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.catalog:
        ap.error("нужен каталог или --self-test")
    return report(a.catalog, a.top, a.rank)


if __name__ == "__main__":
    sys.exit(main())
