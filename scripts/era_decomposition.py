#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-576: THE RATIO OF AN ERA SPLIT INTO ITS TWO HALVES - income per year and the floor (09.10.2026). ZERO engine runs and no tick cache: two finished reports are parsed.

QUESTION (the operator, 09.10 00:2x): is 2022-2026 an accident, the best period of the history? The project rule (CLAUDE.md, 'a verdict table is DECOMPOSED') says: split the ratio
into numerator and denominator and say which half moved. This script does it for the nine champions of T-508 (eras early / mid / ours, one account, clean start) and adds the cut of
the 168 rolling windows of T-531 that contain NO named event ('quiet' windows) against our tape, leg by leg.

SOURCES, parsed and never recomputed: docs/reports/T508_portfolio_duka9.txt and docs/reports/T531_rolling_floor.txt. If either report changes, run this again.

    python -X utf8 scripts/era_decomposition.py --report [--no-write]   # print; docs/reports/T576_era_decomposition.txt unless --no-write
    python -X utf8 scripts/era_decomposition.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import os
import re
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

SRC_PORTFOLIO = os.path.join(ROOT, "docs", "reports", "T508_portfolio_duka9.txt")
SRC_WINDOWS = os.path.join(ROOT, "docs", "reports", "T531_rolling_floor.txt")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T576_era_decomposition.txt")
OURS = "ours"            # the era name of our tape in the T-508 table
ERA_ORDER = ("early", "mid", "ours")
QUIET = "-"              # the events column of T-531 for a window without a named event
POUND = "GBP"            # legs with the pound: the quiet windows of 2015-2020 hold the Brexit of 2016, which is not in the event list of T-531

_RE_ERA = re.compile(r"^ЭПОХА (\w+), общее окно (\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2}) \(([\d.]+) лет\), ног (\d+)")
_RE_LEG = re.compile(r"^\s+([A-Z]{6})\s+(-?\d+)\s+(\d+)\s+(-?\d+\.\d+)\s+(\d+)\s+(\S+)")
_RE_PORT = re.compile(r"ПОРТФЕЛЬ ВСЕХ (\d+): доход (-?\d+), пол (\d+), год д/п (-?\d+\.\d+), сделок (\d+)")
_RE_LEGHEAD = re.compile(r"^([A-Z]{6}): окон")
_RE_WIN = re.compile(r"^\s+(\d{4}-\d{2}-\d{2}) (\d{4}-\d{2}-\d{2})\s+(-?\d+)\s+(\d+)\s+(-?\d+\.\d+)\s+(\d+)\s+(.*)$")


def years_between(a: str, b: str) -> float:
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days / 365.25


def parse_portfolio(text: str) -> dict:
    """{era: {start, end, years, legs: {leg: {income, floor, ratio, cycles}}, portfolio: {n, income, floor, ratio, cycles}}} from the T-508 portfolio report."""
    eras, cur = {}, None
    for ln in text.split("\n"):
        m = _RE_ERA.match(ln)
        if m:
            cur = {"name": m.group(1), "start": m.group(2), "end": m.group(3), "years": years_between(m.group(2), m.group(3)), "legs": {}, "portfolio": None}
            eras[cur["name"]] = cur
            continue
        if cur is None:
            continue
        m = _RE_PORT.search(ln)
        if m:
            cur["portfolio"] = {"n": int(m.group(1)), "income": int(m.group(2)), "floor": int(m.group(3)), "ratio": float(m.group(4)), "cycles": int(m.group(5))}
            continue
        m = _RE_LEG.match(ln)
        if m:
            cur["legs"][m.group(1)] = {"income": int(m.group(2)), "floor": int(m.group(3)), "ratio": float(m.group(4)), "cycles": int(m.group(5))}
    return eras


def parse_windows(text: str) -> list:
    """Rolling windows of T-531: one dict per row, with the events column kept verbatim."""
    rows, leg = [], None
    for ln in text.split("\n"):
        m = _RE_LEGHEAD.match(ln)
        if m:
            leg = m.group(1)
            continue
        m = _RE_WIN.match(ln)
        if m and leg:
            rows.append({"leg": leg, "start": m.group(1), "end": m.group(2), "years": years_between(m.group(1), m.group(2)), "income": int(m.group(3)),
                         "floor": int(m.group(4)), "ratio": float(m.group(5)), "trades": int(m.group(6)), "events": m.group(7).strip()})
    return rows


def split_factor(era_income_yr: float, era_floor: float, ours_income_yr: float, ours_floor: float):
    """(how many times OURS earns per year compared with the era, how many times the era's floor exceeds OURS); None when either income is not positive (no ratio of ratios)."""
    if era_income_yr <= 0 or ours_income_yr <= 0 or ours_floor <= 0:
        return None
    return ours_income_yr / era_income_yr, era_floor / ours_floor


def era_rows(eras: dict) -> list:
    """One row per era of the portfolio: income per year, floor, the reported ratio, cycles, and the split against OURS."""
    ours = eras[OURS]["portfolio"]
    ours_inc_yr = ours["income"] / eras[OURS]["years"]
    rows = []
    for name in ERA_ORDER:
        if name not in eras or eras[name]["portfolio"] is None:
            continue
        e, p = eras[name], eras[name]["portfolio"]
        inc_yr = p["income"] / e["years"]
        rows.append({"era": name, "start": e["start"], "end": e["end"], "years": e["years"], "income": p["income"], "income_yr": inc_yr, "floor": p["floor"],
                     "ratio": p["ratio"], "cycles": p["cycles"], "split": split_factor(inc_yr, p["floor"], ours_inc_yr, ours["floor"])})
    return rows


def quiet_cut(windows: list, ours_legs: dict, ours_years: float) -> list:
    """Per leg: median income per year and median floor of the QUIET windows (no named event) against our tape. A leg without quiet windows is skipped."""
    out = []
    for leg in sorted(ours_legs):
        q = [w for w in windows if w["leg"] == leg and w["events"] == QUIET]
        if not q:
            continue
        ours_inc = ours_legs[leg]["income"] / ours_years
        inc = statistics.median(w["income"] / w["years"] for w in q)
        flo = statistics.median(w["floor"] for w in q)
        ours_floor = ours_legs[leg]["floor"]
        out.append({"leg": leg, "n": len(q), "ours_income_yr": ours_inc, "quiet_income_yr": inc, "income_rel": (inc / ours_inc) if ours_inc else None,
                    "ours_floor": ours_floor, "quiet_floor": flo, "floor_rel": (flo / ours_floor) if ours_floor else None})
    return out


def group_summary(cut: list, pound: bool) -> dict:
    """Min / median / max of the two relations over the legs with (pound=True) or without the pound."""
    sel = [c for c in cut if (POUND in c["leg"]) == pound]
    inc = [c["income_rel"] for c in sel if c["income_rel"] is not None]
    flo = [c["floor_rel"] for c in sel if c["floor_rel"] is not None]
    out = {"legs": [c["leg"] for c in sel]}
    for key, vals in (("income", inc), ("floor", flo)):
        out[key] = (min(vals), statistics.median(vals), max(vals)) if vals else None  # rank:ok - extremes shown in the table, nothing is selected by them
    return out


def _n(v: float) -> str:
    return "{:,.0f}".format(v).replace(",", " ")


def render(eras: dict, windows: list, now: str) -> str:
    from provenance import stamp
    rows = era_rows(eras)
    ours = eras[OURS]
    cut = quiet_cut(windows, ours["legs"], ours["years"])
    quiet = [w for w in windows if w["events"] == QUIET]
    legs = sorted(ours["legs"])
    L = ["T-576: ОТНОШЕНИЕ ЭПОХИ, РАЗЛОЖЕННОЕ НА ДВЕ ПОЛОВИНЫ: ДОХОД В ГОД И ПОЛ (scripts/era_decomposition.py --report, %s)" % now,
         stamp(profile="нет (разбор готовых отчётов, прогонов движка не было)", units={"эпох": len(rows), "ног": len(legs), "окон": len(windows), "тихих окон": len(quiet)},
               window="%s..%s" % (eras["early"]["start"] if "early" in eras else ours["start"], ours["end"]),
               source="docs/reports/T508_portfolio_duka9.txt, docs/reports/T531_rolling_floor.txt"),
         "",
         "ВОПРОС ОПЕРАТОРА (09.10): неужели период 2022-2026, на котором натаскивали чемпионов, СЛУЧАЙНО оказался лучшим за приличную историю? Правило проекта: разложить отношение",
         "на числитель и знаменатель и сказать, какая половина двинулась. Девять чемпионов, один счёт, чистый старт в каждой эпохе (T-508); early и mid - ленты Dukascopy, ours - лента Робо.",
         "",
         "1. ПОРТФЕЛЬ ДЕВЯТИ НОГ ПО ЭПОХАМ",
         "   эпоха  окно                      лет   доход         доход в год   пол (депозит)  отношение  циклов",
         ]
    for r in rows:
        L.append("   %-5s  %s..%s  %4.2f  %12s  %12s  %13s  %9.2f  %6d" % (r["era"], r["start"], r["end"], r["years"], _n(r["income"]), _n(r["income_yr"]), _n(r["floor"]), r["ratio"], r["cycles"]))
    L += ["", "   РАЗЛОЖЕНИЕ ПРОТИВ OURS (во сколько раз ours зарабатывает в год больше эпохи; во сколько раз пол эпохи больше пола ours; их произведение = отношение ours к отношению эпохи):"]
    for r in rows:
        if r["era"] == OURS:
            continue
        if r["split"] is None:
            L.append("   %-5s  доход в год %s: нет положительного дохода, отношение двух отношений не определено; двинулись ОБЕ половины (пол эпохи в %.1f раза больше)" % (
                r["era"], _n(r["income_yr"]), r["floor"] / ours["portfolio"]["floor"]))
            continue
        fi, ff = r["split"]
        L.append("   %-5s  доход в год x%.2f, пол x%.2f, произведение x%.2f (отношения %.2f и %.2f)" % (r["era"], fi, ff, fi * ff, ours["portfolio"]["ratio"], r["ratio"]))
    L += ["",
          "   ПОПРАВКА НА СВОПЫ ТЕХ ЛЕТ (T-537.1, FINDINGS): доход early при свопе по ставкам тех лет на 22% ниже (131 847 против 169 868), убыток mid на 17% меньше (-67 040 против -81 213).",
          "",
          "2. ПО НОГАМ: доход в год и пол в каждой эпохе",
          "   нога     " + "   ".join("%-27s" % ("%s: доход/год, пол" % e) for e in ERA_ORDER if e in eras)]
    for leg in legs:
        cells = []
        for e in ERA_ORDER:
            if e not in eras:
                continue
            c = eras[e]["legs"].get(leg)
            cells.append("%-27s" % ("%9s  %9s" % (_n(c["income"] / eras[e]["years"]), _n(c["floor"])) if c else "-"))
        L.append("   %-7s  %s" % (leg, "   ".join(cells)))
    L += ["",
          "3. ТИХИЕ ОКНА СТАРОЙ ИСТОРИИ ПРОТИВ OURS (окна T-531 по 4.1 года без названных событий в колонке 'события в окне'; медианы по окнам ноги, доход в год в деньгах отчёта)"]
    if quiet:
        starts = sorted(w["start"] for w in quiet)
        L.append("   тихих окон %d из %d, старты %s..%s (по ногам: %s)" % (len(quiet), len(windows), starts[0], starts[-1], ", ".join("%s %d" % (c["leg"], c["n"]) for c in cut)))
    L.append("   нога     тихих  доход/год quiet   доход/год ours   quiet к ours   пол quiet   пол ours   пол quiet к ours")
    for c in cut:
        L.append("   %-7s  %5d  %15s  %15s  %12s  %10s  %9s  %16s" % (
            c["leg"], c["n"], _n(c["quiet_income_yr"]), _n(c["ours_income_yr"]), ("%.2f" % c["income_rel"]) if c["income_rel"] is not None else "-",
            _n(c["quiet_floor"]), _n(c["ours_floor"]), ("%.1fx" % c["floor_rel"]) if c["floor_rel"] is not None else "-"))
    for pound, label in ((False, "ноги без фунта"), (True, "ноги с фунтом")):
        g = group_summary(cut, pound)
        if not g["legs"]:
            continue
        fi, ff = g["income"], g["floor"]
        L.append("   %-15s (%s): доход в год quiet к ours %s; пол quiet к ours %s" % (
            label, ", ".join(g["legs"]),
            ("от %.2f до %.2f, медиана %.2f" % (fi[0], fi[2], fi[1])) if fi else "-",
            ("от %.1fx до %.1fx, медиана %.1fx" % (ff[0], ff[2], ff[1])) if ff else "-"))
    L += ["",
          "ЧИТАТЬ ТАК. Если доход в год эпохи близок к ours, а пол в разы выше, то 'лучшим периодом' ours делает ПОЛ (нужный депозит), а не заработок. Пол задаёт худший эпизод внутри окна",
          "(T-426.2), поэтому он зависит от трёх вещей сразу и таблица их не делит: подгонки (чемпионов выбирали по доходу на пол на этом же окне), отсутствия потрясения класса 2011/2015/2020",
          "и режима рынка. Тихие окна проверяют одну из трёх: даже без названных событий пол старой истории выше (кроме ног с фунтом, где убыток: Brexit 2016 в списке событий нет, ГИПОТЕЗА).",
          "ГРАНИЦА КОРПУСА: около четырёх независимых кусков истории, пары связаны общими валютами; тихие окна - это ОДНА полоса (старты 2015-2016), по три окна на ногу, а не три наблюдения;",
          "ленты Dukascopy (early, mid, окна) и Робо (ours) смешаны с эпохой. ДОЛГ T-576: контроль ленты, пол не отобранных настроек и профиль рынка по эпохам ждут слова оператора.",
          ]
    return "\n".join(L) + "\n"


def run(write: bool = True, portfolio_path: str | None = None, windows_path: str | None = None, out_path: str | None = None):
    """(text, written). Missing source report or an incomplete one: no table, no file."""
    pp, wp, op = portfolio_path or SRC_PORTFOLIO, windows_path or SRC_WINDOWS, out_path or OUT_TXT
    with io.open(pp, encoding="utf-8") as f:
        eras = parse_portfolio(f.read())
    with io.open(wp, encoding="utf-8") as f:
        windows = parse_windows(f.read())
    if OURS not in eras or any(e not in eras or eras[e]["portfolio"] is None for e in ERA_ORDER) or not windows:
        return "НЕПОЛНЫЕ ИСТОЧНИКИ: эпох %s, окон %d - таблица не строится\n" % (sorted(eras), len(windows)), False
    text = render(eras, windows, dt.datetime.now().strftime("%d.%m.%Y %H:%M"))
    if write:
        with io.open(op, "w", encoding="utf-8") as f:
            f.write(text)
    return text, write


_SAMPLE_PORT = """ЭПОХА early, общее окно 2010-01-01..2014-01-01 (4.0 лет), ног 2
  нога          доход        пол     год д/п   циклов  старт окна
  GBPCAD          300       2000     0.04      20  чистый
  AAABBB          100       1000     0.02      10  чистый
  ПОРТФЕЛЬ ВСЕХ 2: доход 400, пол 3000, год д/п 0.03, сделок 30; сумма собственных полов 3000

ЭПОХА mid, общее окно 2014-01-01..2018-01-01 (4.0 лет), ног 2
  нога          доход        пол     год д/п   циклов  старт окна
  GBPCAD         -300       2000    -0.04      20  чистый
  AAABBB         -100       1000    -0.02      10  чистый
  ПОРТФЕЛЬ ВСЕХ 2: доход -400, пол 3000, год д/п -0.03, сделок 30; сумма собственных полов 3000

ЭПОХА ours, общее окно 2020-01-01..2024-01-01 (4.0 лет), ног 2
  нога          доход        пол     год д/п   циклов  старт окна
  GBPCAD          400        200     0.50      25  чистый
  AAABBB          800        100     2.00      15  чистый
  ПОРТФЕЛЬ ВСЕХ 2: доход 1200, пол 300, год д/п 1.00, сделок 40; сумма собственных полов 300
"""

_SAMPLE_WIN = """GBPCAD: окон 2 из 2 спланированных
   старт      конец           доход        пол      год  сделок  события в окне
   2015-01-20 2019-02-25      -1000      30000    -0.05      90  -
   2016-01-20 2020-02-25       5000       9000     0.25      95  2020-03 ковид

AAABBB: окон 4 из 4 спланированных; пол: медиана 1
   старт      конец           доход        пол      год  сделок  события в окне
   2015-01-20 2019-02-25        400        500     0.20     100  -@@
   2015-07-20 2019-08-25        800        700     0.30     110  -
   2016-01-20 2020-02-25       6000       5000     0.40     130  -
   2016-07-20 2020-08-25        600       9999     0.10     120  2011-08 евро-кризис
""".replace("@@", " ")        # '@@' stands for the trailing blank of the first AAABBB row (an editor may strip a real one)


def self_test() -> int:
    import contextlib
    import tempfile
    n = [0]
    bad = []

    def check(cond, msg):
        n[0] += 1
        if not cond:
            bad.append(msg)

    # dates and numbers
    check(abs(years_between("2020-01-01", "2021-01-01") - 366 / 365.25) < 1e-12, "years_between: 366 days of 2020 over 365.25")
    check(years_between("2021-01-01", "2020-01-01") < 0, "years_between: a reversed pair of dates gives a negative number, not its absolute value")
    check(_n(-11160.4) == "-11 160" and _n(1234567.0) == "1 234 567" and _n(0.4) == "0", "_n: thousands with a plain space, the sign kept, no decimals")
    eras = parse_portfolio(_SAMPLE_PORT)
    check(list(eras) == ["early", "mid", "ours"], "three eras parsed in file order (got %s)" % list(eras))
    check(abs(eras["early"]["years"] - 1461 / 365.25) < 1e-9 and abs(eras["early"]["years"] - 4.0) < 0.01, "years = days / 365.25 of the window dates (4.0)")
    check(eras["ours"]["legs"]["GBPCAD"] == {"income": 400, "floor": 200, "ratio": 0.5, "cycles": 25}, "a leg row is parsed with income, floor, ratio and cycles")
    check(eras["ours"]["legs"]["AAABBB"] == {"income": 800, "floor": 100, "ratio": 2.0, "cycles": 15}, "the second leg row of an era is parsed too")
    check(eras["mid"]["legs"]["AAABBB"]["income"] == -100 and eras["mid"]["legs"]["AAABBB"]["ratio"] == -0.02, "a negative income and ratio keep their sign")
    check(eras["early"]["portfolio"] == {"n": 2, "income": 400, "floor": 3000, "ratio": 0.03, "cycles": 30}, "the portfolio line is parsed (income, floor, ratio, cycles)")
    check(len(eras["early"]["legs"]) == 2 and "нога" not in eras["early"]["legs"], "the header row and the portfolio row are not legs")
    check(parse_portfolio("  AUDCAD  1  2  0.5  3  чистый\n") == {}, "a leg row before any era header is ignored")
    # the split: ours 1200 per 4.0 years = 300 a year, floor 300; early 400 -> 100 a year, floor 3000
    all_rows = era_rows(eras)
    check([r["era"] for r in all_rows] == ["early", "mid", "ours"], "era_rows keep the order early, mid, ours")
    rows = {r["era"]: r for r in all_rows}
    check(abs(rows["early"]["income_yr"] - 400 / eras["early"]["years"]) < 1e-9, "income per year = income / years")
    fi, ff = rows["early"]["split"]
    check(abs(fi - 3.0) < 1e-9 and abs(ff - 10.0) < 1e-9, "split early: ours earns 3.0x more per year, the early floor is 10.0x ours (got %.3f, %.3f)" % (fi, ff))
    check(abs(fi * ff - 30.0) < 1e-9, "the product of the two factors is the ratio of the ratios of income per year and floor (3.0 x 10.0 = 30)")
    check(rows["mid"]["split"] is None, "an era with a loss has no ratio of ratios (None), not a negative factor")
    check(rows["ours"]["split"] == (1.0, 1.0), "ours against itself is (1.0, 1.0)")
    check(split_factor(100.0, 500.0, 0.0, 10.0) is None and split_factor(100.0, 500.0, 50.0, 0.0) is None, "zero ours income or zero ours floor: None")
    check(split_factor(0.0, 500.0, 50.0, 10.0) is None and split_factor(-1.0, 500.0, 50.0, 10.0) is None, "zero or negative era income: None")
    check(split_factor(100.0, 500.0, 50.0, 10.0) == (0.5, 50.0), "split_factor: ours / era income, era / ours floor (0.5, 50.0)")
    partial = {k: v for k, v in eras.items() if k != "mid"}
    check([r["era"] for r in era_rows(partial)] == ["early", "ours"], "an absent era is skipped")
    no_port = {k: dict(v) for k, v in eras.items()}
    no_port["mid"]["portfolio"] = None
    check([r["era"] for r in era_rows(no_port)] == ["early", "ours"], "an era without a portfolio line is skipped")
    # windows
    check(parse_windows("   2015-01-20 2019-02-25  1000  500  0.10  3  -\n") == [], "a window row before any leg header is ignored")
    w = parse_windows(_SAMPLE_WIN)
    check(len(w) == 6 and [x["leg"] for x in w] == ["GBPCAD"] * 2 + ["AAABBB"] * 4, "six windows parsed under their legs; header rows skipped")
    check(w[0]["income"] == -1000 and w[0]["floor"] == 30000 and w[0]["ratio"] == -0.05 and w[0]["trades"] == 90, "a window row: income, floor, ratio, trades in their columns")
    check(w[0]["events"] == "-" and w[1]["events"] == "2020-03 ковид" and w[5]["events"] == "2011-08 евро-кризис", "the events column is kept verbatim")
    check(w[2]["events"] == QUIET, "trailing blanks of the events column are stripped (the first row of AAABBB has one)")
    check(abs(w[0]["years"] - years_between("2015-01-20", "2019-02-25")) < 1e-12, "window years from its own dates")
    # the quiet cut: AAABBB has three quiet windows (the fourth has an event), GBPCAD one
    cut = {c["leg"]: c for c in quiet_cut(w, eras["ours"]["legs"], eras["ours"]["years"])}
    check(cut["AAABBB"]["n"] == 3 and cut["GBPCAD"]["n"] == 1, "only windows with the quiet marker count (3 and 1)")
    check([c["leg"] for c in quiet_cut(w, eras["ours"]["legs"], eras["ours"]["years"])] == ["AAABBB", "GBPCAD"], "the cut lists legs in name order, not in file order")
    q_inc = statistics.median([400 / w[2]["years"], 800 / w[3]["years"], 6000 / w[4]["years"]])
    check(abs(cut["AAABBB"]["quiet_income_yr"] - q_inc) < 1e-9 and q_inc != statistics.mean([400 / w[2]["years"], 800 / w[3]["years"], 6000 / w[4]["years"]]),
          "the MEDIAN of income per year over the quiet windows of the leg (not the mean)")
    check(abs(cut["AAABBB"]["quiet_floor"] - 700.0) < 1e-9, "the median floor of the three quiet windows (500, 700, 5000) is 700, the event window (9999) is out")
    check(abs(cut["AAABBB"]["floor_rel"] - 7.0) < 1e-9 and abs(cut["AAABBB"]["ours_floor"] - 100.0) < 1e-9, "floor quiet / ours = 700 / 100 = 7.0")
    check(abs(cut["AAABBB"]["income_rel"] - q_inc / (800 / eras["ours"]["years"])) < 1e-9, "income quiet / ours uses ours income per year")
    check(abs(cut["AAABBB"]["ours_income_yr"] - 200.0) < 1e-9, "ours income per year of the leg = income / years of the era (800 / 4.0)")
    check(cut["GBPCAD"]["income_rel"] < 0, "a loss in the quiet windows gives a negative relation, not zero")
    check(quiet_cut([x for x in w if x["events"] != QUIET], eras["ours"]["legs"], 4.0) == [], "legs without quiet windows are skipped")
    zero = {"AAABBB": {"income": 0, "floor": 0, "ratio": 0.0, "cycles": 0}}
    z = quiet_cut(w, zero, 4.0)
    check(z[0]["income_rel"] is None and z[0]["floor_rel"] is None, "zero ours income or floor: the relation is None, no division by zero")
    # groups
    g0, g1 = group_summary(list(cut.values()), False), group_summary(list(cut.values()), True)
    check(g0["legs"] == ["AAABBB"] and g1["legs"] == ["GBPCAD"], "the pound legs are split from the others by the GBP mark")
    check(g0["floor"] == (7.0, 7.0, 7.0), "min / median / max over one leg is the same number")
    many = [{"leg": "L%d" % i, "income_rel": v, "floor_rel": v * 10} for i, v in enumerate((0.5, 1.0, 2.0))]
    gm = group_summary(many, False)
    check(gm["income"] == (0.5, 1.0, 2.0) and gm["floor"] == (5.0, 10.0, 20.0), "min / median / max over three legs")
    check(group_summary(many, True)["legs"] == [] and group_summary(many, True)["income"] is None, "no legs in the group: None, not a crash")
    # the report: the provenance stamp inside the first 8 lines, the numbers, the tags
    text = render(eras, w, "01.01.2026 00:00")
    head = text.split("\n")[:8]
    check(any("ПРОИСХОЖДЕНИЕ:" in h for h in head), "the provenance stamp is in the first 8 lines (T-279)")
    check("окно 2010-01-01..2024-01-01" in text and "эпох 3" in text and "окон 6" in text and "тихих окон 4" in text, "the stamp names the window and the unit counts (eras 3, windows 6, quiet 4)")
    check("доход в год x3.00, пол x10.00, произведение x30.00" in text, "the split of early is printed: income x3.00, floor x10.00, product x30.00")
    check("доход в год x1.00" not in text, "ours is not split against itself in the printed lines")
    check("нет положительного дохода" in text and "пол эпохи в 10.0 раза" in text, "the loss era is printed without a ratio of ratios and with its floor against ours (10.0)")
    check("тихих окон 4 из 6" in text, "the count of quiet windows is printed (4 of 6)")
    check("1 200" in text and "3 000" in text, "numbers are printed with a plain space between thousands (ours income 1 200, early floor 3 000)")
    check("(AAABBB): доход в год quiet к ours" in text and "(GBPCAD): доход в год quiet к ours" in text, "both groups of legs are printed with their legs")
    check("ГРАНИЦА КОРПУСА" in text and "ДОЛГ T-576" in text, "the caveat is a border of the corpus or a debt with a task id (caveat rule)")
    check("доход/пол" not in text, "the words of the table lint are not printed outside the helper")
    # run(): temp sources, write and no-write, incomplete sources
    with tempfile.TemporaryDirectory() as d:
        pp, wp, op = os.path.join(d, "p.txt"), os.path.join(d, "w.txt"), os.path.join(d, "o.txt")

        def put(path, body):
            with io.open(path, "w", encoding="utf-8") as f:
                f.write(body)

        put(pp, _SAMPLE_PORT)
        put(wp, _SAMPLE_WIN)
        t1, wr1 = run(write=True, portfolio_path=pp, windows_path=wp, out_path=op)
        with io.open(op, encoding="utf-8") as f:
            written_text = f.read()
        check(wr1 is True and written_text == t1, "run(write=True) writes exactly the printed text")
        os.remove(op)
        t2, wr2 = run(write=False, portfolio_path=pp, windows_path=wp, out_path=op)
        check(wr2 is False and not os.path.exists(op) and "ПРОИСХОЖДЕНИЕ:" in t2, "run(write=False) prints and writes nothing")
        put(pp, _SAMPLE_PORT.split("ЭПОХА mid")[0])
        t3, wr3 = run(write=True, portfolio_path=pp, windows_path=wp, out_path=op)
        check(wr3 is False and not os.path.exists(op) and t3.startswith("НЕПОЛНЫЕ ИСТОЧНИКИ"), "a source without all three eras: no table and no file")
        put(pp, _SAMPLE_PORT.replace("ЭПОХА ours", "ЭПОХА other"))
        t3b, wr3b = run(write=True, portfolio_path=pp, windows_path=wp, out_path=op)
        check(wr3b is False and t3b.startswith("НЕПОЛНЫЕ ИСТОЧНИКИ"), "a source without the era of OUR tape: no table")
        put(pp, _SAMPLE_PORT.replace("  ПОРТФЕЛЬ ВСЕХ 2: доход 1200, пол 300, год д/п 1.00, сделок 40; сумма собственных полов 300\n", ""))
        t3c, wr3c = run(write=True, portfolio_path=pp, windows_path=wp, out_path=op)
        check(wr3c is False and not os.path.exists(op) and t3c.startswith("НЕПОЛНЫЕ ИСТОЧНИКИ"), "an era without its portfolio line: no table and no file")
        put(pp, _SAMPLE_PORT)
        put(wp, "пусто\n")
        t4, wr4 = run(write=True, portfolio_path=pp, windows_path=wp, out_path=op)
        check(wr4 is False and t4.startswith("НЕПОЛНЫЕ ИСТОЧНИКИ"), "a windows report without windows: no table")
    # main(): the arguments
    saved = globals()["run"]
    try:
        buf = io.StringIO()
        seen = []
        with contextlib.redirect_stdout(buf):
            globals()["run"] = lambda write=True, **kw: (seen.append(write) or "REPORT\n", write)
            rc_a = main(["--report", "--no-write"])
            rc_b = main(["--report"])
        out = buf.getvalue()
        check(rc_a == 0 and rc_b == 0 and seen == [False, True] and "REPORT" in out, "main(): --no-write passes write=False, plain --report passes write=True, the text is printed")
        check(out.count("(записано:") == 1, "main(): the 'written' line is printed only when a file was written")
    finally:
        globals()["run"] = saved
    print("era_decomposition self-test: %s (%d checks)" % ("OK" if not bad else "FAILED", n[0]))
    for b in bad:
        print("  - %s" % b)
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        text, written = run(write=not a.no_write)
        print(text)
        if written:
            print("(записано: %s)" % os.path.relpath(OUT_TXT, ROOT))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
