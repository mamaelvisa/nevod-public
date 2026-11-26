# -*- coding: utf-8 -*-
"""Window-edge columns for every verdict table (T-213, 05.09).

THE MINE. A backtest window ends on a date, and whatever basket is still open
on that date is either (a) charged its full floating loss, as if liquidated
on the last day - `net_profit_liquidation` - or (b) forgiven entirely, as
if it will close at take-profit like every basket of 2022-2024 did -
closed-cycle income. Neither is the truth; they are the two EXTREMES, and
the difference between them is exactly the basket the tail is made of: on
05.09 five champions of fifteen carried a terminal basket of -11..-25
thousand against +8..+18 thousand of closed income. Subtracting it as the
verdict would flip their sign; charging it in full punishes a basket that
may resolve at TP a week later. So a verdict table prints BOTH, plus how
old the open basket is at the edge (a basket born three days before the cut
is censored; one born four months before is a hang), and a lever "wins"
only if it wins under both readings.

Usage in a report:
    from edge_columns import edge_metrics, EDGE_HEADER, edge_cells, wins_both
    e = edge_metrics(metrics, cycles, date_to)
    print(HEADER + EDGE_HEADER); print(row + edge_cells(e))
"""
from datetime import datetime

EDGE_HEADER = " %9s %9s %6s" % ("закрытый", "терминал", "возр.д")


def card_cycles(card: dict) -> list:
    """The cycle list of a study card, wherever this catalog put it: dispatch
    cards carry `payload.cycles`, older ones `test_runs[0].cycles` at the top
    or under payload. Two report tables printed zeros on 05.09 because each
    guessed one path - the lookup lives here once."""
    pl = card.get("payload") or {}
    runs = pl.get("test_runs") or card.get("test_runs") or []
    if runs and isinstance(runs, list) and isinstance(runs[0], dict) and runs[0].get("cycles"):
        return runs[0]["cycles"]
    return pl.get("cycles") or card.get("cycles") or []


def edge_metrics(m: dict, cycles: list, date_to: str) -> dict:
    """liquidation: the card's net_profit_liquidation (fallback net_profit);
    closed: income of cycles that CLOSED; terminal: floating profit of the
    cycles still open at the edge; age_days: age of the oldest open basket
    at date_to (None when nothing is open)."""
    liq = m.get("net_profit_liquidation")
    if liq is None:
        liq = m.get("net_profit") or 0.0
    closed = 0.0
    terminal = 0.0
    oldest = None
    for c in cycles or []:
        pr = c.get("profit")
        if not isinstance(pr, (int, float)):
            continue
        if c.get("closed") and c.get("close_time"):
            closed += pr
        else:
            terminal += pr
            ot = str(c.get("open_time") or "")[:10]
            if ot and (oldest is None or ot < oldest):
                oldest = ot
    age = None
    if oldest:
        try:
            age = (datetime.strptime(date_to, "%Y-%m-%d") - datetime.strptime(oldest, "%Y-%m-%d")).days
        except ValueError:
            age = None
    return {"liquidation": float(liq), "closed": closed, "terminal": terminal, "age_days": age}


def edge_cells(e: dict) -> str:
    return " %9.0f %9.0f %6s" % (e["closed"], e["terminal"],
                                 "-" if e["age_days"] is None else e["age_days"])


def wins_both(arm: dict, ctrl: dict, arm_floor: float, ctrl_floor: float) -> tuple:
    """(won_liquidation, won_closed): income/floor better than control under
    each extreme, with income > 0 under that extreme."""
    def better(inc_a, inc_c):
        return inc_a > 0 and (inc_a / arm_floor) > (inc_c / ctrl_floor)
    return (better(arm["liquidation"], ctrl["liquidation"]),
            better(arm["closed"], ctrl["closed"]))


def verdict_word(won_liq: bool, won_closed: bool) -> str:
    if won_liq and won_closed:
        return "ВЫИГРАЛА"
    if won_liq or won_closed:
        return "зависит от среза"
    return "проиграла"
