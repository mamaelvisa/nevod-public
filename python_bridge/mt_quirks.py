"""Known MT tester quirks worth flagging in a report, so a future A/B
session doesn't re-litigate ground already covered - see
docs/TLAP_BACKLOG.md's T07 and knowledge/tlap_thread_distillation.md
section C.1.

The original EA author has publicly acknowledged (tlap.club, April 2023)
that the MT4/MT5 Strategy Tester computes stop-out/margin-call timing
incorrectly on symbols whose quote currency is JPY, CAD, or CHF (the
thread's own examples: USDJPY, xxxJPY, xxxCAD, xxxCHF) - the tester's
stop fires roughly 30 points EARLIER than it should; live trading is
unaffected. The official recommendation is to not trust stop-out timing
comparisons on these symbols at all. A python-vs-MT5 gap on one of them
may be an MT5 tester bug, not a Nevod bug - check this BEFORE opening a
bug-hunt (see also the [[nevod_tlap_interpretation_rules]] memory)."""

from __future__ import annotations

_FLOATING_QUOTE_CURRENCIES = frozenset({"JPY", "CAD", "CHF"})


def has_floating_stop_timing_bug(symbol: str) -> bool:
    """True if `symbol`'s quote currency is JPY/CAD/CHF - the three
    currencies the original author named. Matches on the standard 6-letter
    FX code's last 3 characters (case-insensitive); anything else
    (XAUUSD, a non-FX/non-6-letter symbol) is never flagged."""
    s = symbol.upper()
    return len(s) == 6 and s[3:] in _FLOATING_QUOTE_CURRENCIES


def attach_caveat(warnings: dict | None, caveat: str | None) -> dict | None:
    """Attaches a caveat string to a run's `warnings` payload, which is
    the QUALITY DICT (or None) returned by tick_cache.assert_data_verified
    - NOT a list. Found the hard way (2026-07-17, pilot rerun): the first
    T07 wiring called `warnings.append(caveat)` and crashed with
    AttributeError on exactly the runs the caveat exists for (a stop-out
    on a JPY/CAD/CHF pair - CHFJPY/NZDJPY in the real incident), because
    no unit test exercised run_one_trial end-to-end on a flagged symbol.
    Caveats live under their own "caveats" key so the quality dict's own
    shape (gaps/bad_data_percent/verified) stays untouched for every
    existing consumer."""
    if not caveat:
        return warnings
    if warnings is None:
        warnings = {}
    warnings.setdefault("caveats", []).append(caveat)
    return warnings


def mt_stop_timing_caveat(symbol: str, stop_out: bool | None) -> str | None:
    """Returns a human-readable caveat string when a stop-out event on
    `symbol` might be an MT-tester artifact rather than a real Nevod/MT5
    discrepancy - None when the caveat doesn't apply (no stop-out, or a
    symbol outside the acknowledged-buggy set)."""
    if not stop_out or not has_floating_stop_timing_bug(symbol):
        return None
    return (
        f"{symbol}: the MT4/MT5 tester has an author-acknowledged bug computing "
        f"stop-out timing on JPY/CAD/CHF-quoted pairs (fires ~30pt early; live "
        f"trading is unaffected) - a python-vs-MT5 gap on this stop-out may be "
        f"the MT tester's bug, not Nevod's"
    )
