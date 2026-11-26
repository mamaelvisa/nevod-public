# -*- coding: utf-8 -*-
"""T-207, first pass: what SHARE of price outliers is explained by the
scheduled central-bank calendar at all?

WHY THIS QUESTION FIRST. The 03-04.09 news work established that an FOMC
decision moves even crosses that hold no dollar (day +1, up to 5.2x baseline)
and that a BoJ decision moves the yen crosses on the day itself. That is the
CALENDAR->PRICE direction. It says nothing about the reverse, which is the one
that matters for a pause recipe: of all the days that actually hurt, how many
were on the calendar? A lever that covers a tenth of the damage is a different
proposition from one that covers half, and no amount of profiling the calendar
answers it.

METHOD, and the two traps it is built around.
  * BASE RATE. "Most crashes happen near an event" is meaningless unless days
    near events are rare. So the share of OUTLIER days within +-W of an event
    is compared against the share of ALL days within +-W. Lift, not share.
  * DAYS, NOT EVENTS. Every count here is in distinct calendar days. The
    T-206 layer-1 pass died because thousands of "observations" were 62 days;
    outliers do not cluster that way (434 swings on 289 days), but the column
    stays visible so the next reader can check rather than trust.

Each symbol is matched against ITS OWN banks (news_windows.SYMBOL_BANKS), so
GBPJPY is judged against the Fed, the BoE and the BoJ, not against a generic
calendar.

Usage:
    python -X utf8 scripts/t207_outlier_origin.py
    python -X utf8 scripts/t207_outlier_origin.py --window 1 --threshold 2.0
"""
import argparse
import io
import os
import sys
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import adverse_runs, news_windows      # noqa: E402

D_FROM = datetime(2022, 6, 1)
DEFAULT = ["EURGBP", "EURUSD", "EURCHF", "GBPJPY", "GBPCHF", "CADJPY",
           "AUDCAD", "NZDUSD"]


def event_days(symbol: str, d_to: datetime) -> set:
    """Все дни расписания ЭТОГО символа - его банки плюс NFP."""
    out = set()
    for bank in news_windows.SYMBOL_BANKS.get(symbol, ("FOMC",)):
        for d in news_windows.BANK_DATES.get(bank, []):
            if D_FROM <= datetime.strptime(d, "%Y-%m-%d") <= d_to:
                out.add(d)
    for d in news_windows.nfp_dates(2022, 2026):
        if D_FROM <= datetime(d.year, d.month, d.day) <= d_to:
            out.add(str(d))
    return out


def near(day: np.datetime64, evs: np.ndarray, w: int) -> bool:
    if not len(evs):
        return False
    return bool((np.abs((day - evs).astype("timedelta64[D]").astype(int)) <= w).any())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(DEFAULT))
    ap.add_argument("--threshold", type=float, default=2.0, help="процентов - выброс")
    ap.add_argument("--window", type=int, default=1, help="+-дней вокруг события")
    ap.add_argument("--to", default="2026-07-15")
    ap.add_argument("--out", default=os.path.join("docs", "reports", "T207_outlier_origin.txt"))
    a = ap.parse_args()
    d_to = datetime.strptime(a.to, "%Y-%m-%d")

    L = ["T-207: КАКАЯ ДОЛЯ ЦЕНОВЫХ ВЫБРОСОВ ЛЕЖИТ НА РАСПИСАНИИ ЦБ",
         "",
         "Выброс - день, где НАЧИНАЕТСЯ свинг больше %.1f процента." % a.threshold,
         "«На расписании» - в пределах +-%d дня от заседания СВОИХ банков" % a.window,
         "символа (news_windows.SYMBOL_BANKS) или от выхода NFP.",
         "",
         "БАЗОВАЯ ЧАСТОТА ОБЯЗАТЕЛЬНА: доля выбросов у календаря сама по себе",
         "не значит ничего, потому что дни у календаря и так не редкость.",
         "Сравнивается с долей ВСЕХ торговых дней в том же окне; отношение",
         "этих долей и есть ответ.",
         "",
         "%-8s %7s %8s %9s %9s %7s" % ("символ", "выброс", "из них", "доля", "доля всех",
                                       "подъём"),
         "%-8s %7s %8s %9s %9s %7s" % ("", "дней", "у соб.", "выбросов", "дней", ""),
         ]
    tot_o = tot_on = tot_d = tot_dn = 0
    for sym in [s for s in a.symbols.split(",") if s]:
        try:
            times, high, low = adverse_runs.load_minute_series(sym, D_FROM, d_to)
        except Exception as e:                     # noqa: BLE001
            L.append("%-8s нет ленты (%s)" % (sym, type(e).__name__))
            continue
        sw = adverse_runs.zigzag(times, np.log(high), np.log(low), 0.005)
        ext = np.array([(np.exp(s.extent) - 1) * 100 for s in sw])
        sd = np.array([s.start_time for s in sw]).astype("datetime64[D]")
        out_days = sorted(set(sd[np.abs(ext) > a.threshold].astype(str)))
        all_days = sorted(set(times.astype("datetime64[D]").astype(str)))
        evs = np.array(sorted(event_days(sym, d_to)), dtype="datetime64[D]")

        on_out = sum(1 for d in out_days if near(np.datetime64(d, "D"), evs, a.window))
        on_all = sum(1 for d in all_days if near(np.datetime64(d, "D"), evs, a.window))
        if not out_days or not all_days:
            continue
        p_out = 100.0 * on_out / len(out_days)
        p_all = 100.0 * on_all / len(all_days)
        tot_o += len(out_days); tot_on += on_out
        tot_d += len(all_days); tot_dn += on_all
        L.append("%-8s %7d %8d %8.1f%% %8.1f%% %6.2fx"
                 % (sym, len(out_days), on_out, p_out, p_all,
                    p_out / p_all if p_all else float("nan")))

    L.append("")
    if tot_o and tot_d:
        p_out = 100.0 * tot_on / tot_o
        p_all = 100.0 * tot_dn / tot_d
        L.append("ВСЕ СИМВОЛЫ: выбросных дней %d, из них у расписания %d (%.1f процента); "
                 % (tot_o, tot_on, p_out))
        L.append("всех торговых дней %d, у расписания %d (%.1f процента); подъём %.2fx"
                 % (tot_d, tot_dn, p_all, p_out / p_all if p_all else float("nan")))
        L.append("")
        L.append("ГЛАВНОЕ ЧИСЛО - НЕ ПОДЪЁМ, А ОСТАТОК: вне расписания случается")
        L.append("%.1f процента выбросных дней. Столько НЕ закроет никакая" % (100.0 - p_out))
        L.append("новостная пауза, сколько её ни настраивай.")
    L.append("")
    L.append("ЧИТАТЬ ТАК: подъём заметно выше 1.0 значит, что календарь и правда")
    L.append("собирает выбросы гуще случайного. Но решение о рецепте принимается")
    L.append("по ОСТАТКУ: пауза лечит только свою долю, а всё прочее приходит")
    L.append("без предупреждения и требует другого механизма - капитала, а не")
    L.append("расписания.")

    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
