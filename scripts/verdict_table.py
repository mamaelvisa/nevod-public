# -*- coding: utf-8 -*-
"""ONE honest table for every lever study (T-216, 05.09).

Three standing rules of CLAUDE.md say the same thing from three sides: the
verdict is PAIRED on the same window (aggregates are reference only), the
income/floor ratio is decomposed into its numerator and denominator before
anyone claims income, and every run table carries a trade count. T-213
added the window edge: both extremes (liquidation and closed income) and
the age of the basket still open at the cut. Four report scripts each
re-implemented a subset and each forgot a different piece. This module is
the whole set in one place - the rules' teeth live here, the prose can be
short.

    from verdict_table import render
    print(render(rows, date_to="2026-07-15", deposit=30000, title="..."))

`rows` is a list of (name, metrics_dict, cycles_list) with one row named
"control". The table prints, per arm: liquidation income, floor, income/
floor, cycles, trades, closed income, terminal floating, age of the open
basket, the decomposition against control (income delta and floor delta,
percent only on a positive base), the stop-out flag, and the paired verdict
that requires a win under BOTH extremes. The footer is the paired count.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from edge_columns import edge_metrics, wins_both, verdict_word   # noqa: E402

HEADER = "%-16s %9s %9s %9s %7s %7s %9s %9s %6s %16s %16s  %s" % (
    "рука", "ликвид.", "пол", "доход/пол", "циклов", "сделок", "закрытый", "терминал", "возр.д",
    "d доход", "d пол", "против контроля")


def _trades(m: dict) -> str:
    v = m.get("trades") or m.get("total_trades") or m.get("cycles")
    return str(v) if v is not None else "-"


def _pct(delta: float, base: float) -> str:
    return " (%+.1f%%)" % (100.0 * delta / base) if base > 0 else ""


def _stopped(m: dict) -> bool:
    """The run stopped out by its own record (stop_out.outcome.stopped_out, or a breach dict), not by the floor.

    WHY IT IS ASKED (28.09, T-481): after a truncated stop-out the engine floor counts the breach loss twice -
    25 737 against 16 270 without truncation and 9 866 of the real drawdown on one card. Such an arm's floor
    column is inflated, and the table says so instead of printing it as a measurement."""
    so = m.get("stop_out") if isinstance(m, dict) else None
    if not isinstance(so, dict):
        return False
    return bool((so.get("outcome") or {}).get("stopped_out") or so.get("combined_equity_usd") is not None)


def _floor(m: dict):
    """The floor (|equity_max_drawdown|), or None when it was not measured.

    NOT 1.0 (T-503, 30.09): `abs(x or 0) or 1.0` made income/floor equal to the raw
    income, so an arm earning 900 with no recorded floor beat a 5000/2000 control and
    counted as a paired win. A zero floor is no measurement either."""
    v = m.get("equity_max_drawdown") if isinstance(m, dict) else None
    try:
        v = abs(float(v)) if v is not None else 0.0
    except (TypeError, ValueError):
        v = 0.0
    return v or None


def render(rows: list, date_to: str, deposit: float, title: str = "",
           cards=None) -> str:
    """`cards` - сами карточки рук, ТОЛЬКО ради книги издержек в шапке.

    Добавлено 21.09 по заказу оператора: "часть карточек без спреда, часть без
    свопов и комиссий, это постоянно заезжает в эксперименты и заново
    переоткрывается как новость". Причина переоткрытий в том, что книга нигде
    не видна в момент чтения таблицы, а в 79% корпуса спред НЕ ПЛАТИЛСЯ.
    Теперь она печатается в шапке КАЖДОЙ вердиктной таблицы, и её отсутствие
    печатается ГРОМКО, а не опускается: вызывающий, не передавший карточки,
    увидит строку "КНИГА ИЗДЕРЖЕК НЕ НАЗВАНА".
    """
    ctrl = [r for r in rows if r[0] == "control"]
    if not ctrl:
        return "нет контроля - парный вердикт невозможен\n"
    c_name, c_m, c_cyc = ctrl[0]
    c_e = edge_metrics(c_m, c_cyc, date_to)
    c_inc = c_e["liquidation"]
    c_fl = _floor(c_m)
    L = []
    if title:
        L += [title, ""]
    try:
        from costbook import header_line
        L += [header_line(cards if cards is not None else []), ""]
    except Exception as e:          # книга не смеет ронять таблицу
        L += ["КНИГА ИЗДЕРЖЕК НЕ ОПРЕДЕЛЕНА: %r" % e, ""]
    L.append("контроль: ликвидация %.0f, закрытый %.0f, терминал %.0f (возраст %s дн), пол %s, доход/пол %s, "
             "циклов %s, сделок %s" % (c_inc, c_e["closed"], c_e["terminal"],
                                     "-" if c_e["age_days"] is None else c_e["age_days"],
                                     "%.0f" % c_fl if c_fl else "НЕ ИЗМЕРЕН",
                                     "%.3f" % (c_inc / c_fl) if c_fl else "-",
                                     c_m.get("cycles") or "-", _trades(c_m)))
    if not c_fl:
        L.append("ПОЛ КОНТРОЛЯ НЕ ИЗМЕРЕН: парного вердикта нет ни у одной руки, все вне счёта")
    if _stopped(c_m):
        L.append("КОНТРОЛЬ ВЫШИБЛО СТОП-АУТОМ: его пол движка завышен (убыток пробоя посчитан дважды, T-481)")
    L.append("")
    L.append(HEADER)
    won = split = lost = unmeasured = 0
    body = []
    for name, m, cyc in rows:
        if name == "control":
            continue
        e = edge_metrics(m, cyc, date_to)
        inc = e["liquidation"]
        fl = _floor(m)
        if not (fl and c_fl):
            # NOT MEASURED: printed with a marker and kept OUT of the paired count
            unmeasured += 1
            body.append((float("-inf"), "%-16s %9.0f %9s %9s %7s %7s %9.0f %9.0f %6s %16s %16s  %s" % (
                name, inc, "%.0f" % fl if fl else "-", "-", m.get("cycles") or "-", _trades(m),
                e["closed"], e["terminal"], "-" if e["age_days"] is None else e["age_days"],
                "%+.0f%s" % (inc - c_inc, _pct(inc - c_inc, c_inc)), "-",
                "ПОЛ НЕ ИЗМЕРЕН (%s) - вне парного счёта" % ("рука" if not fl else "контроль"))))
            continue
        w_liq, w_closed = wins_both(e, c_e, fl, c_fl)
        word = verdict_word(w_liq, w_closed)
        won += 1 if (w_liq and w_closed) else 0
        split += 1 if (w_liq != w_closed) else 0
        lost += 1 if not (w_liq or w_closed) else 0
        stop = " СТОП-АУТ" if (fl > deposit or _stopped(m)) else ""
        if _stopped(m):
            stop += " (пол движка завышен, T-481)"
        # РАЗЛОЖЕНИЕ: какая половина двинулась - доход или пол; проценты
        # только от положительной базы (CADJPY 04.09: "+191.9%" от минуса)
        d_inc = "%+.0f%s" % (inc - c_inc, _pct(inc - c_inc, c_inc))
        d_fl = "%+.0f%s" % (fl - c_fl, _pct(fl - c_fl, c_fl))
        body.append((inc / fl, "%-16s %9.0f %9.0f %9.3f %7s %7s %9.0f %9.0f %6s %16s %16s  %s%s" % (
            name, inc, fl, inc / fl, m.get("cycles") or "-", _trades(m), e["closed"], e["terminal"],
            "-" if e["age_days"] is None else e["age_days"], d_inc, d_fl, word, stop)))
    for _, line in sorted(body, key=lambda t: -t[0]):
        L.append(line)
    L.append("")
    L.append("ПАРНЫЙ СЧЁТ против контроля на том же окне: выиграло в обеих крайностях %d, "
             "зависит от среза %d, проиграло %d из %d рук" % (won, split, lost, won + split + lost)
             + ("; пол не измерен у %d - вне счёта" % unmeasured if unmeasured else ""))
    L.append("ЧИТАТЬ ТАК: вердикт парный и только в обеих крайностях среза; d доход и d пол -")
    L.append("две половины доход/пол отдельно; проценты - от положительной базы; сделки -")
    L.append("цена оборота; возраст корзины > 180 дн - мёртвая сторона, не край окна.")
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- T-670: the mid era is read with and without GBPCAD
#: The rule, one line (T-670, 08.11.2026). The GBPCAD 2016 hanging basket (control hangs 2016-02..2022-05) vanishes under ANY perturbation of
#: entry times, even a random block of the same share of time (T-668: floor -58619 for filter and placebo alike), so every lever that blocks or
#: changes new baskets "wins" the mid era through that one basket (T-660.1, T-667.1, T-668.1). Until the hang is closed a lever's MID result is
#: printed with and without GBPCAD.
MID_EXCLUDE_RULE = ("RULE (T-670): a lever's MID-era result is printed with AND without GBPCAD until the hang is closed - the GBPCAD 2016 basket "
                    "vanishes under any perturbation of entry times (T-660.1, T-667.1, T-668.1).")


def with_without(compute, legs: dict, era: str, exclude=("GBPCAD",), always: bool = False) -> list:
    """compute(list_of_leg_objects) -> dict of numbers for ONE account; legs = {symbol: leg object}. Returns [(label, result)]: the full account
    and, for the mid era (or always=True), the account without the excluded symbols. A missing symbol is not an error (nothing to exclude)."""
    rows = [("all %d legs" % len(legs), compute(list(legs.values())))]
    rest = {k: v for k, v in legs.items() if k not in exclude}
    if (era == "mid" or always) and len(rest) < len(legs) and rest:
        rows.append(("without %s (%d legs)" % ("+".join(s for s in exclude if s in legs), len(rest)), compute(list(rest.values()))))
    return rows


def render_with_without(rows: list, era: str) -> str:
    """One line per account: label then the numbers of its dict, sorted by key. The rule line closes the block for the mid era."""
    L = []
    for label, r in rows:
        L.append("%-28s %s" % (label, "  ".join("%s %s" % (k, ("%+.0f" % v) if isinstance(v, (int, float)) else v) for k, v in sorted(r.items()))))
    if era == "mid":
        L.append(MID_EXCLUDE_RULE)
    return "\n".join(L)


def _self_test() -> int:
    legs = {"GBPCAD": 100.0, "EURUSD": 3.0, "NZDCHF": -1.0}
    mid = with_without(lambda xs: {"dI": sum(xs), "n": len(xs)}, legs, "mid")
    early = with_without(lambda xs: {"dI": sum(xs), "n": len(xs)}, legs, "early")
    none = with_without(lambda xs: {"dI": sum(xs)}, {"EURUSD": 1.0}, "mid")
    txt = render_with_without(mid, "mid")
    ok = (len(mid) == 2 and mid[1][1]["dI"] == 2.0 and mid[0][1]["dI"] == 102.0 and len(early) == 1 and len(none) == 1
          and "without GBPCAD (2 legs)" in txt and "RULE (T-670)" in txt and "RULE" not in render_with_without(early, "early"))
    print("verdict_table with_without self-test: %s" % ("ok" if ok else "FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(_self_test())
