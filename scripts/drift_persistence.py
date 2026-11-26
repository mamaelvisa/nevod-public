# -*- coding: utf-8 -*-
"""Is the SIGN of an instrument's drift persistent? (T63, 2026-08-11)

WHY THIS DECIDES A WHOLE LINE. Gold's hang turned out to be entirely the
counter-trend side: one sell basket at the ladder ceiling while the buy
side closed 471 cycles and ended flat. That reopens every instrument the
lab BURIED - the rejections were all passed on two-sided configs, so an
instrument may have been buried for the hang of a side we would now
simply not trade.

But a one-sided grid is trend-following with grid entries: its edge is
that the drift KEEPS its direction, and its tail is a reversal. So the
line lives or dies on one question - can the direction be chosen AHEAD OF
TIME? Gold rose in 9 of its 10 out-of-sample quarters, which means
"buy-only gold" looks brilliant on that history for a reason that is pure
hindsight. T51 already measured that quarterly REGIME is not forecastable
from the previous quarter's features; this asks the narrower and more
brutal question: is the SIGN of the move persistent?

WHAT IS MEASURED, per instrument, over the cached H1 history:
  * quarterly returns (close-to-close on non-overlapping quarters);
  * sign persistence: P(next quarter has the same sign as this one) -
    the number that says whether yesterday's direction is a usable
    prediction of tomorrow's. 50% is a coin flip: unselectable ex ante.
  * the longest same-sign run, and the share of quarters spent in the
    majority direction (a drift can be persistent yet weak, or strong yet
    alternating - these are different animals for a one-sided grid);
  * a binomial two-sided p-value against the coin-flip null, so the
    reader can see when a 60% looks impressive on 15 quarters and is not.

WHAT IT DELIBERATELY DOES NOT DO: pick instruments. A persistent sign is
a NECESSARY condition for choosing a side in advance, never a sufficient
one - costs, the capital floor of the surviving side, and the depth of
the reversal when it comes are separate measurements (T38, T49).

    python -X utf8 scripts/drift_persistence.py
    python -X utf8 scripts/drift_persistence.py --symbols XAUUSD,EURCAD --months 3
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CACHE = os.path.join(ROOT, "tick_cache")
OUT_DIR = os.path.join(ROOT, "run_catalog", "T63_DRIFT_PERSISTENCE")


def cached_h1_symbols() -> list:
    """Symbols that have an H1 rates vintage in the local cache."""
    syms = set()
    for p in glob.glob(os.path.join(CACHE, "*_H1_*_rates.parquet")):
        m = re.match(r"^([A-Z0-9]{6})_H1_", os.path.basename(p))
        if m:
            syms.add(m.group(1))
    return sorted(syms)


def load_h1(symbol: str):
    """Widest cached H1 vintage, as a DataFrame with a UTC datetime column.

    Deliberately the same access pattern as scripts/stress_windows.py: the
    widest file first, the next one on a corrupt parquet (a real GBPUSD
    vintage on this box is unreadable).
    """
    import pandas as pd

    paths = []
    for p in glob.glob(os.path.join(CACHE, f"{symbol}_H1_*_rates.parquet")):
        m = re.search(r"_H1_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_", os.path.basename(p))
        if m:
            paths.append((m.group(1), m.group(2), p))
    paths.sort(key=lambda t: (t[0], "9999" if t[1] is None else ""), reverse=False)
    paths.sort(key=lambda t: (t[1], t[0]), reverse=True)      # widest end first
    for _a, _b, p in paths:
        try:
            df = pd.read_parquet(p, columns=["time", "open", "high", "low", "close"])
        except Exception:                                      # noqa: BLE001
            continue
        if len(df) < 500:
            continue
        df["dt"] = pd.to_datetime(df["time"], unit="s", utc=True)
        return df.sort_values("dt")
    return None


def period_returns(df, months: int = 3) -> list:
    """Non-overlapping period returns, oldest first: (label, pct)."""
    import pandas as pd

    out = []
    start = df["dt"].iloc[0].normalize()
    end = df["dt"].iloc[-1]
    cur = pd.Timestamp(year=start.year, month=start.month, day=1, tz="UTC")
    while True:
        nxt = cur + pd.DateOffset(months=months)
        if nxt > end:
            break
        seg = df[(df["dt"] >= cur) & (df["dt"] < nxt)]
        if len(seg) > 200:                # a quarter of H1 bars is ~1500
            p0 = float(seg["open"].iloc[0])
            p1 = float(seg["close"].iloc[-1])
            if p0 > 0:
                out.append((f"{cur:%Y-%m}", 100.0 * (p1 - p0) / p0))
        cur = nxt
    return out


def _binom_two_sided_p(k: int, n: int, p: float = 0.5) -> float:
    """P(|X - n/2| >= |k - n/2|) under Binomial(n, 0.5).

    Written out rather than pulled from scipy: this file must run on a box
    where scipy is not guaranteed, and the arithmetic is four lines.
    """
    if n == 0:
        return 1.0
    target = abs(k - n * p)
    total = 0.0
    for i in range(n + 1):
        if abs(i - n * p) >= target - 1e-9:
            total += math.comb(n, i) * (p ** i) * ((1 - p) ** (n - i))
    return min(1.0, total)


def persistence(rets: list) -> dict:
    """Sign persistence and its neighbours. `rets` = [(label, pct), ...]."""
    signs = [1 if r > 0 else -1 for _lbl, r in rets if r != 0]
    n = len(signs)
    if n < 4:
        return {"n": n, "error": "слишком мало периодов"}
    pairs = list(zip(signs, signs[1:]))
    same = sum(1 for a, b in pairs if a == b)
    ups = sum(1 for s in signs if s > 0)
    longest = best = 1
    for a, b in pairs:
        best = best + 1 if a == b else 1
        longest = max(longest, best)
    mags = sorted(abs(r) for _l, r in rets)
    med_abs = mags[len(mags) // 2]
    return {
        "n": n,
        "n_pairs": len(pairs),
        "same_sign_pairs": same,
        "persistence_pct": 100.0 * same / len(pairs),
        "p_value": _binom_two_sided_p(same, len(pairs)),
        "up_share_pct": 100.0 * ups / n,
        "longest_run": longest,
        "median_abs_move_pct": med_abs,
        "total_drift_pct": sum(r for _l, r in rets),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--symbols", default=None,
                    help="список через запятую; по умолчанию все символы с H1 в кэше")
    ap.add_argument("--months", type=int, default=3,
                    help="длина периода в месяцах (по умолчанию квартал - "
                         "тот же горизонт, что у окон OOS)")
    ap.add_argument("--out", default=OUT_DIR)
    a = ap.parse_args()

    symbols = ([s.strip().upper() for s in a.symbols.split(",") if s.strip()]
               if a.symbols else cached_h1_symbols())
    if not symbols:
        print("в кэше нет ни одного H1-набора")
        return 2

    rows = []
    for sym in symbols:
        df = load_h1(sym)
        if df is None:
            rows.append({"symbol": sym, "error": "нет читаемого H1"})
            continue
        rets = period_returns(df, a.months)
        st = persistence(rets)
        st["symbol"] = sym
        st["returns"] = [{"period": l, "pct": round(r, 2)} for l, r in rets]
        st["window"] = [str(df["dt"].iloc[0].date()), str(df["dt"].iloc[-1].date())]
        rows.append(st)

    ok = [r for r in rows if not r.get("error") and r.get("n_pairs")]
    ok.sort(key=lambda r: -r["persistence_pct"])

    lines = []
    lines.append("Т63: УСТОЙЧИВОСТЬ ЗНАКА ДРЕЙФА "
                 f"(период {a.months} мес, {len(ok)} инструментов)")
    lines.append("=" * 78)
    lines.append("")
    lines.append("Вопрос: можно ли выбрать сторону односторонней сетки ЗАРАНЕЕ.")
    lines.append("Устойчивость = доля пар соседних периодов с ОДИНАКОВЫМ знаком.")
    lines.append("50% - монетка: направление прошлого периода не говорит ничего.")
    lines.append("p - двусторонняя вероятность такого отклонения при монетке.")
    lines.append("")
    lines.append(f"{'символ':9} {'период':>7} {'устойч.':>8} {'p':>7} "
                 f"{'вверх':>7} {'серия':>6} {'медиана |ход|':>13} {'итог дрейф':>11}")
    for r in ok:
        lines.append(f"{r['symbol']:9} {r['n']:>7} {r['persistence_pct']:>7.1f}% "
                     f"{r['p_value']:>7.3f} {r['up_share_pct']:>6.1f}% "
                     f"{r['longest_run']:>6} {r['median_abs_move_pct']:>12.2f}% "
                     f"{r['total_drift_pct']:>10.1f}%")
    bad = [r for r in rows if r.get("error")]
    if bad:
        lines.append("")
        lines.append("без данных: " + ", ".join(f"{r['symbol']} ({r['error']})" for r in bad))

    if ok:
        med_pers = sorted(r["persistence_pct"] for r in ok)[len(ok) // 2]
        # ЗНАЧИМА ТОЛЬКО ПЕРСИСТЕНТНОСТЬ, И ТОЛЬКО ПОСЛЕ ПОПРАВКИ НА ЧИСЛО
        # ПРОВЕРОК. Первая редакция считала значимым ЛЮБОЕ отклонение от
        # монетки и записала в «часть инструментов работает» тот, где знак
        # не повторяется, а ЧЕРЕДУЕТСЯ - довод не за одностороннюю сетку, а
        # против неё. А при 28 проверках один результат с p < 0.05 - это
        # ожидаемое число ложных срабатываний (28 x 0.05 = 1.4), поэтому
        # порог делится на число инструментов (Бонферрони).
        bonf = 0.05 / max(1, len(ok))
        signif = [r for r in ok
                  if r["p_value"] < 0.05 and r["persistence_pct"] > 50.0]
        survive = [r for r in signif if r["p_value"] < bonf]
        alternating = [r for r in ok
                       if r["p_value"] < 0.05 and r["persistence_pct"] < 50.0]
        lines.append("")
        lines.append("ИТОГ")
        lines.append(f"  медианная устойчивость по инструментам: {med_pers:.1f}%")
        lines.append(f"  ПЕРСИСТЕНТНЫХ при p < 0.05: {len(signif)} из {len(ok)}"
                     + (": " + ", ".join(r["symbol"] for r in signif) if signif else ""))
        lines.append(f"  из них переживают поправку на {len(ok)} проверок "
                     f"(p < {bonf:.4f}): {len(survive)}"
                     + (": " + ", ".join(r["symbol"] for r in survive) if survive else ""))
        if alternating:
            lines.append(f"  ЧЕРЕДУЮЩИХСЯ (знак меняется чаще монетки): "
                         + ", ".join(f"{r['symbol']} {r['persistence_pct']:.1f}%"
                                     for r in alternating)
                         + " - это довод ЗА двустороннюю сетку, а не за одностороннюю")
        lines.append("")
        if not survive:
            lines.append("  ЧИТАЕТСЯ ТАК: знак дрейфа НЕ персистентен ни у одного")
            lines.append("  инструмента после поправки на число проверок. Сторону")
            lines.append("  односторонней сетки нельзя выбрать заранее по прошлому")
            lines.append("  направлению - выбор задним числом («золото росло, значит")
            lines.append("  покупать») к торговле отношения не имеет. Линия закрыта")
            lines.append("  не мнением, а этим расчётом.")
        else:
            lines.append("  ЧИТАЕТСЯ ТАК: у части инструментов знак повторяется чаще")
            lines.append("  монетки. Это НЕОБХОДИМОЕ, но не достаточное условие:")
            lines.append("  дальше нужны капитальный пол выжившей стороны (Т38) и")
            lines.append("  глубина разворота, когда он случится (Т49).")
        lines.append("")
        lines.append("ОГОВОРКА: периодов на инструмент мало (см. колонку 'период'),")
        lines.append("и одна длинная серия легко даёт 60-70% без всякого механизма.")
        lines.append("Смотреть на p, а не на проценты.")

    os.makedirs(a.out, exist_ok=True)
    report = os.path.join(a.out, "report.txt")
    with open(report, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(a.out, "persistence.json"), "w", encoding="utf-8") as f:
        json.dump({"months": a.months, "rows": rows}, f, ensure_ascii=False, indent=1)
    print("\n".join(lines))
    print(f"\nотчёт -> {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
