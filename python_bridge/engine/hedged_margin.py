# -*- coding: utf-8 -*-
"""MT5's used-margin rule for a symbol held on BOTH sides (core task #108).

THE single implementation. It existed twice before, in two mutually
contradictory forms, and the disagreement liquidated accounts MT5 never
touched (CHFJPY_s3: python -9,633 vs a real +29,104 pass whose agent log
contains no stop-out line at all):

  tick_core's free-margin gate   MT5's hedged rule, solved from 9047 real
                                 EA probe lines, accurate to $0.01
  stop_out's breach detector     long_margin + short_margin, with the
                                 hedged discount explicitly rejected

The second is wrong. RETAIL_HEDGING (margin_mode=2) is precisely the mode
in which SYMBOL_MARGIN_HEDGED applies, and the tester prints it for these
symbols itself:

  (MODE_MARGINHEDGED) ... в расчете на 1 лот - 50000.000   [contract 100000]

The rule (margin_hedged_use_leg=false): the UNCOVERED volume of the larger
leg is margined at that leg's own lot-weighted open price and the full
contract size, while the OVERLAPPED volume is margined at the weighted
price of ALL positions and SYMBOL_MARGIN_HEDGED per lot.

Summing the two sides instead overstates used margin by
2*contract/margin_hedged for a balanced hedge - exactly 4x on these
symbols, 2.8x at 8/6 lots, 1.6x at 3/1, 1.0x one-sided. Margin level is
understated by the same factor, so a 50% stop-out fires on accounts whose
real level is ~200%. One-sided runs are unaffected, which is why per-side
verification never caught it.

Works elementwise on numpy arrays (the post-hoc detector sweeps whole tick
chunks) and on plain floats (the live gate asks about one moment), so both
callers share these exact expressions rather than paraphrasing them.
"""
from __future__ import annotations

import numpy as np


def hedged_used_margin(buy_lots, buy_lot_price, sell_lots, sell_lot_price,
                       contract_size: float, margin_hedged: float, leverage: float):
    """Used margin in account currency.

    buy_lots/sell_lots: summed volume per side.
    buy_lot_price/sell_lot_price: summed lot*open_price per side (NOT an
    average - the lot-weighted price falls out of the ratio below, which is
    why the curves store this product directly).
    """
    bl, blp = buy_lots, buy_lot_price
    sl, slp = sell_lots, sell_lot_price

    total = bl + sl
    hedged = np.minimum(bl, sl)
    big_is_buy = bl >= sl
    big_l = np.where(big_is_buy, bl, sl)
    big_lp = np.where(big_is_buy, blp, slp)

    # guards: big_l and total are 0 only when NOTHING is open, and that case
    # is selected away below - the divisions are computed on a safe 1.0 so
    # numpy does not warn on the dead lane.
    safe_big = np.where(big_l > 0.0, big_l, 1.0)
    safe_total = np.where(total > 0.0, total, 1.0)

    uncovered = (big_l - hedged) * (big_lp / safe_big) * contract_size
    overlap = hedged * ((blp + slp) / safe_total) * margin_hedged
    used = (uncovered + overlap) / leverage
    return np.where(total > 0.0, used, 0.0)


def additive_used_margin(buy_margin, sell_margin):
    """The WRONG model, kept named and reachable only so the regression test
    can state the difference it makes. Never use it for a verdict."""
    return buy_margin + sell_margin
