# -*- coding: utf-8 -*-
"""T-589 accept 4: the risk-free comparator. Every yearly ratio of the project (income per year over the floor capital, the money being a piggy bank)
is a return on the capital the account needs; the same capital left on deposit earns the policy rate of the currency. This module reads the rates of
docs/data/cb_policy_rates.csv (USD = the Fed target-range midpoint), treats them as a step function of the date, averages them over a window by days and
subtracts the average from a yearly ratio.

    python -X utf8 scripts/risk_free.py                              # the windows of the project and the average USD policy rate in each
    python -X utf8 scripts/risk_free.py --ratio 0.061 --from 2010-06-01 --to 2026-07-15
    python -X utf8 scripts/risk_free.py --write                      # docs/reports/T589_risk_free.txt
    python -X utf8 scripts/risk_free.py --self-test

Limits (named): the rate is a policy rate, not what a retail account on the broker's side is paid (usually less); the ratio over the floor is a return on the
MINIMUM capital, so a deposit above the floor earns the risk-free rate on the whole deposit and the grid only on what it needs; both are the operator's
comparison to make, this module only states the number.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RATES = os.path.join(ROOT, "docs", "data", "cb_policy_rates.csv")
REPORT = os.path.join(ROOT, "docs", "reports", "T589_risk_free.txt")

#: the windows of the project: the two Dukascopy eras of T-584/T-587, our tape, the whole span, the four rolling starts of T-582
WINDOWS = (("early", "2010-05-20", "2014-12-01"), ("mid", "2015-01-20", "2022-05-01"), ("ours", "2022-06-01", "2026-07-15"), ("all 16 years", "2010-06-01", "2026-07-15"),
           ("T-531 start 2011-01-20", "2011-01-20", "2015-02-25"), ("T-531 start 2013-01-20", "2013-01-20", "2017-02-25"), ("T-531 start 2015-01-20", "2015-01-20", "2019-02-25"),
           ("T-531 start 2018-01-20", "2018-01-20", "2022-02-25"))


def parse_day(s: str) -> dt.date:
    return dt.date.fromisoformat(str(s)[:10])


def load_rates(path: str = RATES, ccy: str = "USD") -> list:
    """[(effective date, percent per year)] of one currency, in date order."""
    out = []
    with io.open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["currency"] == ccy:
                out.append((parse_day(row["effective_date"]), float(row["rate_pct"])))
    if not out:
        raise ValueError("no rates for %s in %s" % (ccy, path))
    return sorted(out)


def rate_on(rates: list, day: dt.date) -> float:
    """The rate in force on `day`: the last row effective on or before it (before the first row, the first rate)."""
    cur = rates[0][1]
    for d, r in rates:
        if d <= day:
            cur = r
        else:
            break
    return cur


def average_rate(rates: list, d0: dt.date, d1: dt.date) -> float:
    """The time-weighted mean of the rate over the days [d0, d1) in percent per year."""
    if d1 <= d0:
        raise ValueError("empty window %s..%s" % (d0, d1))
    total = 0.0
    day = d0
    while day < d1:
        nxt = min([d for d, _r in rates if d > day] + [d1])
        nxt = min(nxt, d1)
        total += rate_on(rates, day) * (nxt - day).days
        day = nxt
    return total / (d1 - d0).days


def excess(ratio_per_year: float, rates: list, d0: dt.date, d1: dt.date) -> float:
    """The yearly ratio minus the average policy rate of the window (both per year as fractions)."""
    return ratio_per_year - average_rate(rates, d0, d1) / 100.0


def render(rates: list) -> str:
    L = ["T-589: БЕЗРИСКОВАЯ СТАВКА КАК МЕРКА (scripts/risk_free.py, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: профиль нет (ставки docs/data/cb_policy_rates.csv, USD = середина целевого диапазона ФРС, ступенчатая функция даты, среднее по дням окна; прогонов нет; строк USD %d)" % len(rates),
         "",
         "СРЕДНЯЯ СТАВКА ПО ОКНАМ ПРОЕКТА (процентов годовых; годовое отношение сетки - доход в год на пол, то есть доходность на минимально нужный капитал; та же сумма на депозите принесла бы эту ставку)",
         "   %-26s %-23s %6s %10s" % ("окно", "даты", "лет", "ставка USD")]
    for name, a, b in WINDOWS:
        d0, d1 = parse_day(a), parse_day(b)
        L.append("   %-26s %-23s %6.2f %9.2f%%" % (name, "%s..%s" % (a, b), (d1 - d0).days / 365.25, average_rate(rates, d0, d1)))
    L += ["",
          "ЧТО ЭТО ЗНАЧИТ: годовое отношение 0.061 на 16 лет (девять ног на одном счёте, пол по копилке) при средней ставке выше нуля даёт ИЗБЫТОК меньше 0.061; на нашей ленте 2022-26 ставка около 5%, и отношение сетки 0.2-0.3 даёт избыток около 0.2. Модуль называет число, сравнение делает оператор.",
          "ГРАНИЦА: ставка политики, а не то, что платит счёт у брокера (обычно меньше); отношение к полу - доходность на МИНИМУМ капитала, депозит выше пола приносит безрисковую ставку на всю сумму, сетка - только на нужную часть.",
          ""]
    return "\n".join(L) + "\n"


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    r = [(dt.date(2020, 1, 1), 1.0), (dt.date(2020, 1, 11), 3.0), (dt.date(2020, 1, 21), 0.5)]
    check(rate_on(r, dt.date(2019, 12, 31)) == 1.0 and rate_on(r, dt.date(2020, 1, 1)) == 1.0 and rate_on(r, dt.date(2020, 1, 10)) == 1.0 and rate_on(r, dt.date(2020, 1, 11)) == 3.0 and rate_on(r, dt.date(2020, 1, 20)) == 3.0 and rate_on(r, dt.date(2021, 5, 5)) == 0.5, "step function: the change day takes the new rate, before the first row the first rate")
    # 10 days at 1.0, 10 days at 3.0, 10 days at 0.5 over [2020-01-01, 2020-01-31) -> (10 + 30 + 5) / 30 = 1.5
    check(abs(average_rate(r, dt.date(2020, 1, 1), dt.date(2020, 1, 31)) - 1.5) < 1e-12, "time-weighted mean over three steps: %r" % (average_rate(r, dt.date(2020, 1, 1), dt.date(2020, 1, 31)),))
    check(abs(average_rate(r, dt.date(2020, 1, 5), dt.date(2020, 1, 15)) - (6 * 1.0 + 4 * 3.0) / 10.0) < 1e-12, "a window inside two steps: %r" % (average_rate(r, dt.date(2020, 1, 5), dt.date(2020, 1, 15)),))
    check(abs(average_rate(r, dt.date(2020, 1, 11), dt.date(2020, 1, 12)) - 3.0) < 1e-12 and abs(average_rate(r, dt.date(2020, 3, 1), dt.date(2020, 3, 8)) - 0.5) < 1e-12 and abs(average_rate(r, dt.date(2019, 6, 1), dt.date(2019, 6, 9)) - 1.0) < 1e-12, "one day, after the last row, before the first row")
    try:
        average_rate(r, dt.date(2020, 1, 5), dt.date(2020, 1, 5))
        check(False, "an empty window must be refused")
    except ValueError:
        pass
    check(abs(excess(0.061, r, dt.date(2020, 1, 1), dt.date(2020, 1, 31)) - (0.061 - 0.015)) < 1e-12 and excess(0.0, r, dt.date(2020, 1, 1), dt.date(2020, 1, 31)) < 0.0, "excess is the ratio less the mean rate as a fraction")
    # the report on the synthetic series, rows by hand: 'early' 2010-05-20..2014-12-01 is 1656 days = 4.53 years, all before the first step, so the first rate 1.00%; 'ours' lies after the last step, 0.50%
    txt_syn = render(r)
    check(("   %-26s %-23s %6.2f %9.2f%%" % ("early", "2010-05-20..2014-12-01", 4.53, 1.0)) in txt_syn and ("   %-26s %-23s %6.2f %9.2f%%" % ("ours", "2022-06-01..2026-07-15", 4.12, 0.5)) in txt_syn, "the rows of the report by hand")
    check(txt_syn.endswith("\n") and not txt_syn.endswith("\n\n\n") and len(txt_syn.split("\n")) > len(WINDOWS) + 5, "the report is a text of lines ending in one newline")
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "r.csv")
        with io.open(p, "w", encoding="utf-8", newline="") as f:
            f.write("currency,effective_date,rate_pct,source_id,note\nUSD,2021-03-01,0.25,FED,x\nEUR,2021-03-01,-0.5,ECB,x\nUSD,2020-01-01,1.5,FED,y\n")
        got = load_rates(p)
        check(got == [(dt.date(2020, 1, 1), 1.5), (dt.date(2021, 3, 1), 0.25)], "only the asked currency, in date order: %r" % (got,))
        check(load_rates(p, "EUR") == [(dt.date(2021, 3, 1), -0.5)], "another currency")
        try:
            load_rates(p, "JPY")
            check(False, "a currency with no rows must be refused")
        except ValueError:
            pass
    if os.path.exists(RATES):
        real = load_rates()
        check(len(real) >= 20 and real == sorted(real) and all(0.0 <= x[1] < 20.0 for x in real), "the real USD series is ordered and sane")
        check(average_rate(real, dt.date(2010, 6, 1), dt.date(2015, 12, 1)) < 0.2, "ZIRP years: the mean rate before the first hike is the 0.125 midpoint")
        a_ours = average_rate(real, dt.date(2022, 6, 1), dt.date(2026, 7, 15))
        check(2.5 < a_ours < 6.0, "our tape years sit in the hiking cycle: %r" % (a_ours,))
        txt = render(real)
        check("ПРОИСХОЖДЕНИЕ:" in txt.split("\n")[1] and all(w[0] in txt for w in WINDOWS) and "ставка USD" in txt, "the report names every window")
    if bad:
        for b in bad:
            print("СБОЙ САМОПРОВЕРКИ:", b)
        return 1
    print("самопроверка risk_free: ok")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T-589: the risk-free comparator")
    ap.add_argument("--ratio", type=float, help="a yearly ratio (income per year over the floor), e.g. 0.061")
    ap.add_argument("--from", dest="d0", default="2010-06-01")
    ap.add_argument("--to", dest="d1", default="2026-07-15")
    ap.add_argument("--ccy", default="USD")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:                                          # noqa: BLE001 - a stream without reconfigure keeps its encoding
            pass
    if a.self_test:
        return self_test()
    rates = load_rates(ccy=a.ccy)
    if a.ratio is not None:
        d0, d1 = parse_day(a.d0), parse_day(a.d1)
        avg = average_rate(rates, d0, d1)
        print("ставка %s в среднем %.3f%% годовых на %s..%s; годовое отношение %.4f; избыток над безрисковой ставкой %+.4f в год" % (a.ccy, avg, a.d0, a.d1, a.ratio, a.ratio - avg / 100.0))
        return 0
    text = render(rates)
    sys.stdout.write(text)
    if a.write:
        with io.open(REPORT, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        print("записано:", os.path.relpath(REPORT, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
