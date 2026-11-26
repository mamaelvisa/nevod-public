# -*- coding: utf-8 -*-
"""T-207: what actually precedes a price outlier? Every candidate judged the
same way, with the base rate beside it and the multiplicity stated out loud.

WHY UNIFORM TREATMENT MATTERS MORE THAN THE CANDIDATES. "All crashes were
preceded by a Tuesday" is true. The only thing that makes a precursor real is
P(outlier | pattern) against P(outlier), on enough DISTINCT DAYS, with the
number of patterns tried written down - because trying eight and reporting the
best one is how noise gets published. Two things measured on 04.09 set the bar:
  * only 29.6 percent of outlier days sit on the central-bank calendar, versus
    25.3 percent of all days - a 1.17x lift, so the schedule explains little;
  * the T-206 layer-1 pass died on sample size (basket failures were 2-8 days
    per symbol), while outliers give 20-93 days per symbol and barely cluster.
So there IS a sample here, and the job is not to waste it on a fishing trip.

READING RULE, fixed before the numbers are seen: a candidate counts only if
its lift holds in the SAME direction on most symbols (paired, per the project's
standing rule), not merely in the pool. The pooled column is reference.

Usage:
    python -X utf8 scripts/t207_precursors.py
    python -X utf8 scripts/t207_precursors.py --threshold 2.0 --lookback 5
"""
import argparse
import io
import os
import sys
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge import adverse_runs, news_windows      # noqa: E402
from t206_vol_prior import prior_percentile               # noqa: E402

D_FROM = datetime(2022, 6, 1)
DEFAULT = ["EURGBP", "EURUSD", "EURCHF", "GBPJPY", "GBPCHF", "CADJPY",
           "AUDCAD", "NZDUSD"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(DEFAULT))
    ap.add_argument("--threshold", type=float, default=2.0)
    ap.add_argument("--lookback", type=int, default=5)
    ap.add_argument("--to", default="2026-07-15")
    ap.add_argument("--out", default=os.path.join("docs", "reports", "T207_precursors.txt"))
    a = ap.parse_args()
    d_to = datetime.strptime(a.to, "%Y-%m-%d")
    syms = [s for s in a.symbols.split(",") if s]

    # накопитель: кандидат -> [дней с признаком, из них выбросных,
    #                          символов "за", символов "против"]
    acc = {}
    per_sym_rows = []
    failed = []
    for sym in syms:
        try:
            times, high, low = adverse_runs.load_minute_series(sym, D_FROM, d_to)
        except Exception as e:                     # noqa: BLE001
            # NEVER `continue` SILENTLY (rv-drivers-3 H7): the verdict threshold below is
            # len(per_sym_rows) - 1, so every dropped symbol quietly lowered the bar.
            failed.append((sym, "%s: %s" % (type(e).__name__, e)))
            continue
        days = times.astype("datetime64[D]")
        keys = days.view("i8")
        starts = np.flatnonzero(np.r_[True, keys[1:] != keys[:-1]])
        day_list = days[starts]
        d_high = np.maximum.reduceat(high, starts)
        d_low = np.minimum.reduceat(low, starts)
        rng = (d_high - d_low) / ((d_high + d_low) / 2) * 100.0
        pct = prior_percentile(day_list, rng, a.lookback)

        sw = adverse_runs.zigzag(times, np.log(high), np.log(low), 0.005)
        ext = np.array([(np.exp(s.extent) - 1) * 100 for s in sw])
        sd = np.array([s.start_time for s in sw]).astype("datetime64[D]")
        out_set = set(sd[np.abs(ext) > a.threshold].astype(str))
        is_out = np.array([str(d) in out_set for d in day_list])

        evs = set()
        for bank in news_windows.SYMBOL_BANKS.get(sym, ("FOMC",)):
            evs |= {d for d in news_windows.BANK_DATES.get(bank, [])}
        evs |= {str(d) for d in news_windows.nfp_dates(2022, 2026)}
        ev_arr = np.array(sorted(evs), dtype="datetime64[D]")
        near_ev = np.array([bool((np.abs((d - ev_arr).astype("timedelta64[D]")
                                         .astype(int)) <= 1).any()) for d in day_list])

        wd = (day_list.view("i8") + 3) % 7          # 1970-01-01 = четверг
        prev_out = np.r_[False, is_out[:-1]]

        cand = {
            "волатильность верх (>80)": pct > 80,
            "волатильность низ (<20)": pct < 20,
            "рядом заседание (+-1д)": near_ev,
            "накануне был выброс": prev_out,
            "понедельник": wd == 0,
            "пятница": wd == 4,
        }
        base = float(is_out.mean())
        row = [sym, len(day_list), 100.0 * base]
        for name, mask in cand.items():
            mask = mask & ~np.isnan(pct) if mask.dtype == bool and len(mask) == len(pct) else mask
            n = int(mask.sum())
            if n < 20:
                row.append(None)
                continue
            p = float(is_out[mask].mean())
            lift = p / base if base else float("nan")
            e = acc.setdefault(name, [0, 0, 0, 0])
            e[0] += n
            e[1] += int(is_out[mask].sum())
            if lift > 1.0:
                e[2] += 1
            elif lift < 1.0:
                e[3] += 1
            row.append((lift, n))
        per_sym_rows.append(row)

    if failed:
        for sym, why in failed:
            print("T-207 REFUSED: symbol %s did not load (%s)" % (sym, why), file=sys.stderr)
        print("T-207 REFUSED: %d of %d requested symbols loaded; no verdict, no report written"
              % (len(per_sym_rows), len(syms)), file=sys.stderr)
        return 2

    names = list(acc.keys())
    L = ["T-207: ЧТО ПРЕДШЕСТВУЕТ ЦЕНОВОМУ ВЫБРОСУ - ВСЕ КАНДИДАТЫ ОДНОЙ МЕРКОЙ",
         "",
         "Выброс - день, где начинается свинг больше %.1f процента." % a.threshold,
         "Для каждого кандидата: доля выбросных дней СРЕДИ дней с признаком,",
         "делённая на долю выбросных дней ВООБЩЕ у того же символа. Это и есть",
         "подъём; сама доля без базовой ничего не значит.",
         "",
         "ПРОВЕРЕНО КАНДИДАТОВ: %d. Множественность названа НАРОЧНО: выбрать" % len(names),
         "лучший из восьми и объявить находкой - это и есть способ опубликовать",
         "шум. При %d кандидатах случайный подъём около 1.3-1.4x на одном" % len(names),
         "символе ожидаем сам собой, поэтому решает ПАРНЫЙ счёт по символам.",
         "",
         ]
    L.append("%-26s %8s %8s %9s %s" % ("кандидат", "дней", "подъём", "символов", "вердикт"))
    L.append("%-26s %8s %8s %9s" % ("", "с призн", "сводно", "за/против"))
    for name in names:
        n, no, up, dn = acc[name]
        pooled_p = no / n if n else 0.0
        # сводная база: доля выбросных дней по всем символам вместе
        tot_days = sum(r[1] for r in per_sym_rows)
        tot_out = sum(r[1] * r[2] / 100.0 for r in per_sym_rows)
        base_all = tot_out / tot_days if tot_days else 0.0
        lift = pooled_p / base_all if base_all else float("nan")
        strong = (up >= len(per_sym_rows) - 1 and dn == 0) or \
                 (dn >= len(per_sym_rows) - 1 and up == 0)
        verdict = "СОГЛАСЕН по символам" if strong else "не согласен - шум"
        L.append("%-26s %8d %7.2fx %5d/%-3d %s" % (name, n, lift, up, dn, verdict))
    L.append("")
    L.append("ПО СИМВОЛАМ (подъём; в скобках дней с признаком):")
    L.append("%-8s %7s  %s" % ("символ", "выброс%", "  ".join("%-14s" % k[:14] for k in names)))
    for r in per_sym_rows:
        cells = []
        for v in r[3:]:
            cells.append("%-14s" % ("-" if v is None else "%.2fx/%d" % (v[0], v[1])))
        L.append("%-8s %6.1f%%  %s" % (r[0], r[2], "  ".join(cells)))
    L.append("")
    L.append("ЧИТАТЬ ТАК: строка засчитывается, только если ВСЕ символы (кроме")
    L.append("одного) двигают её в одну сторону. Сводный подъём без такого")
    L.append("согласия - это агрегат, а он в этом проекте уже дважды показывал")
    L.append("плюс там, где парно был минус.")

    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
