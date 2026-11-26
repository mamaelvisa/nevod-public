# -*- coding: utf-8 -*-
"""The ONE reading of a closed hour in an hourly curve (T-525, from T-513.1 and T-522).

An hourly curve of a run (floating_close, floating_min, margin_close per side) holds None for an hour the engine saw no ticks in: a weekend, a holiday, a hole in the tape
(about 30% of the hours). None is not 0.0. A basket that stands open across the hour is still floating at its last price and still holds its margin, so a closed hour repeats the
LAST LIVE hour. Reading it as 0.0 (the idiom `x[i] if x[i] is not None else 0.0`) is wrong in every statistic that is not a pure minimum or maximum over the hours:

  * the income of a window that ENDS on a closed hour loses the standing basket (both Dukascopy common windows end on one) and a slice that STARTS after one loses the floating it
    carries in (T-522: 20 verdicts of 181 tournament cells changed);
  * an underwater EPISODE is cut in two by a weekend, and the equity path shows a recovery that never happened (T-513.1, T-319);
  * a sum over several legs reads a leg's standing floating as 0 at the hours that leg has no tick while the others do.

A pure minimum or maximum over the hours of ONE leg is the exception: the closed hour repeats its live predecessor, which is already in the series, so the extreme cannot move
(measured 02.10 on the 21 legs of the T215 control cards: the worst floating and the piggy capital are equal to the unit under both readings, the equity-path drawdown moves
by at most 0.08%). Such a reader says so with a `closed:ok <reason>` comment and scripts/closed_hour_audit.py (preflight) leaves it alone; anything else uses this module.

    python -X utf8 scripts/closed_hours.py --self-test
"""
from __future__ import annotations

import sys


def carried(arr) -> list:
    """The column with every closed hour (None) replaced by the last LIVE value before it; 0.0 before the first live hour (nothing stood yet)."""
    out, last = [], 0.0
    for v in arr or []:
        if v is not None:
            last = float(v)
        out.append(last)
    return out


def carried_min(min_arr, close_arr) -> list:
    """The floating_min column with every closed hour replaced by the CARRIED CLOSE at that hour: the price stood still, so the hour's minimum is the standing floating, and the
    intra-hour dip of the last live hour is not repeated into hours that had no ticks."""
    cl = carried(close_arr)
    out, last = [], 0.0
    for i, v in enumerate(min_arr or []):
        if v is not None:
            out.append(float(v))
        else:
            out.append(cl[i] if i < len(cl) else last)
        last = out[-1]
    return out


def _pad(arr: list, n: int) -> list:
    """A dead side has an empty column: its missing tail is 0.0 (nothing stands there), which is a length matter and not a closed hour."""
    return arr + [0.0] * (n - len(arr))


def sum_sides(a, b, n: int | None = None) -> list:
    """Hour by hour sum of two sides' columns, each with its closed hours carried; the shorter column is padded with 0.0 up to n (default: the longer one)."""
    ca, cb = carried(a), carried(b)
    n = max(len(ca), len(cb)) if n is None else n
    return [x + y for x, y in zip(_pad(ca, n)[:n], _pad(cb, n)[:n])]


def sum_sides_min(amin, aclose, bmin, bclose, n: int | None = None) -> list:
    """The floating_min columns of two sides summed hour by hour, each closed hour carried from that side's close column."""
    ca, cb = carried_min(amin, aclose), carried_min(bmin, bclose)
    n = max(len(ca), len(cb)) if n is None else n
    return [x + y for x, y in zip(_pad(ca, n)[:n], _pad(cb, n)[:n])]


def hours_of(hc: dict, margin_join=None) -> list:
    """[(epoch, floating, margin)] of the summed leg from the hourly curves of a card: floating and margin at the hour CLOSE, both sides, closed hours carried.
    margin_join(margin_long, margin_short) joins the two sides' margins (default: their sum; t268.joint_margin for a book's hedge rule)."""
    lo, sh = (hc or {}).get("long") or {}, (hc or {}).get("short") or {}
    ep = lo.get("hour_epoch") or sh.get("hour_epoch") or []
    fl = sum_sides(lo.get("floating_close"), sh.get("floating_close"), len(ep))
    ml, ms = _pad(carried(lo.get("margin_close")), len(ep)), _pad(carried(sh.get("margin_close")), len(ep))
    join = margin_join or (lambda x, y: x + y)
    return [(int(e), fl[i], join(ml[i], ms[i])) for i, e in enumerate(ep)]


def margins_of(hc: dict, n: int | None = None) -> tuple:
    """(margin_long, margin_short): the two sides' margin_close columns, closed hours carried, each padded with 0.0 (a dead side) to n hours (default: the epoch grid of the leg).
    For a reader that joins the sides by the book's hedge rule itself and takes the floating from elsewhere."""
    lo, sh = (hc or {}).get("long") or {}, (hc or {}).get("short") or {}
    n = len(lo.get("hour_epoch") or sh.get("hour_epoch") or []) if n is None else n
    return _pad(carried(lo.get("margin_close")), n)[:n], _pad(carried(sh.get("margin_close")), n)[:n]


def floating_min_of(hc: dict) -> list:
    """[(epoch, floating_min of both sides summed)], closed hours carried from the close column."""
    lo, sh = (hc or {}).get("long") or {}, (hc or {}).get("short") or {}
    ep = lo.get("hour_epoch") or sh.get("hour_epoch") or []
    mn = sum_sides_min(lo.get("floating_min"), lo.get("floating_close"), sh.get("floating_min"), sh.get("floating_close"), len(ep))
    return [(int(e), mn[i]) for i, e in enumerate(ep)]


def self_test() -> int:
    N = None
    # carried: the last live value, 0.0 before the first live hour, zero is a live value
    assert carried([N, -5.0, N, N, 2.0, N, 0.0, N]) == [0.0, -5.0, -5.0, -5.0, 2.0, 2.0, 0.0, 0.0]
    assert carried(None) == [] and carried([]) == []
    # carried_min: a closed hour takes the carried CLOSE, not the previous hour's dip
    assert carried_min([-9.0, N, N, -1.0], [-4.0, N, N, -1.0]) == [-9.0, -4.0, -4.0, -1.0]
    assert carried_min([N, -3.0], [N, -2.0]) == [0.0, -3.0]
    # a dead side: the missing tail is a length matter (0.0), the other side's closed hours are carried
    assert sum_sides([-5.0, N, N], []) == [-5.0, -5.0, -5.0]
    assert sum_sides([-5.0, N, 1.0], [2.0, N, N]) == [-3.0, -3.0, 3.0]
    assert sum_sides([-5.0], [1.0, 1.0, N], n=2) == [-4.0, 1.0]
    assert sum_sides_min([-9.0, N, -2.0], [-4.0, N, -2.0], [], []) == [-9.0, -4.0, -2.0]
    # hours_of: floating and margin both carried across the closed hours, the margin joined by the given rule
    hc = {"long": {"hour_epoch": [0, 3600, 7200, 10800], "floating_close": [-100.0, N, N, -50.0], "margin_close": [10.0, N, N, 8.0]},
          "short": {"hour_epoch": [0, 3600, 7200, 10800], "floating_close": [0.0, N, N, 5.0], "margin_close": [4.0, N, N, 0.0]}}
    assert hours_of(hc) == [(0, -100.0, 14.0), (3600, -100.0, 14.0), (7200, -100.0, 14.0), (10800, -45.0, 8.0)], hours_of(hc)
    assert [h[2] for h in hours_of(hc, margin_join=max)] == [10.0, 10.0, 10.0, 8.0]
    assert hours_of({}) == [] and hours_of(None) == []
    # a leg whose short side is dead (empty columns) still reads
    hc1 = {"long": {"hour_epoch": [0, 3600, 7200], "floating_close": [-7.0, N, -1.0], "margin_close": [3.0, N, 3.0]}, "short": {}}
    assert hours_of(hc1) == [(0, -7.0, 3.0), (3600, -7.0, 3.0), (7200, -1.0, 3.0)], hours_of(hc1)
    # margins_of: carried, padded, truncated to n
    assert margins_of(hc) == ([10.0, 10.0, 10.0, 8.0], [4.0, 4.0, 4.0, 0.0]), margins_of(hc)
    assert margins_of(hc1) == ([3.0, 3.0, 3.0], [0.0, 0.0, 0.0]) and margins_of(hc1, n=2) == ([3.0, 3.0], [0.0, 0.0])
    # floating_min_of
    hc2 = {"long": {"hour_epoch": [0, 3600, 7200], "floating_min": [-9.0, N, -2.0], "floating_close": [-4.0, N, -2.0]}, "short": {}}
    assert floating_min_of(hc2) == [(0, -9.0), (3600, -4.0), (7200, -2.0)], floating_min_of(hc2)
    print("closed_hours self-test: OK")
    return 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv[1:] else (print(__doc__) or 0))
