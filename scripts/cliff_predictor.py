# -*- coding: utf-8 -*-
"""Predict WHERE the knee cliff sits for a symbol - from ladder geometry and
the window's largest adverse excursion, without running the ladder.

WHAT WAS MEASURED (05.09, kamikaze cells k=2..10 at deposit 10 000, lot
multiplier 4): the cliff is one knee wide on every symbol - below it every
epoch survives four years, on it about 80 percent ruin, one above 97, two
above 99+. Only its POSITION differs: GBPJPY 4, USDCHF 4, EURCHF 5, EURGBP 6,
GBPUSD 6, USDCAD 6, EURUSD 8, GBPCHF 8. Eight symbols cost about eight farm
hours. If the position follows from the champion's steps, the multiplier
schedule and the biggest move the window ever made, it is a number to
compute, not to measure - and the seven symbols still computing on the farm
are the test: their predictions are written BEFORE their results are read.

THE MODEL, deliberately crude. A one-sided ladder capped at k orders opens
order i at cumulative offset o_i (the champion's step, plus its level-2 add
from grid_level2_start) with lot l_i = 0.01 x 4^(i - mult_start + 1) once
the multiplier has started (kamikaze: factor 4, no lot cap). Against an
adverse move of D pips the floating loss is
    L_k(D) = sum_{i <= k, o_i <= D} l_i x (D - o_i) x pip_value.
D_max is the largest adverse move inside any 60-day span of the window,
taken from H1 bars (buy ladders drown in the largest fall from a prior
high, sell ladders in the largest rise from a prior low). The predicted
cliff is the smallest k with L_k(D_max) >= deposit on the side that ruins
first. No margin, no stop-out level, no swap, no TP resets - if the crude
model lands within one knee on the eight measured symbols it has earned
the right to predict; if not, the miss says which ingredient matters.

Usage:
    python -X utf8 scripts/cliff_predictor.py
    python -X utf8 scripts/cliff_predictor.py --deposit 10000 --mult 4 --span-days 60
"""
import argparse
import glob
import io
import json
import os
import sys
from datetime import datetime, timezone

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Корень в пути: без него импорт python_bridge.catalog.cardfile падает, а
# падение съедается посимвольным except и печатается как "недоступен".
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"

# measured cliffs (first knee with ruin > 50 percent); None = still computing
MEASURED = {"GBPJPY": 4, "USDCHF": 4, "EURCHF": 5, "EURGBP": 6, "GBPUSD": 6,
            "USDCAD": 6, "EURUSD": 8, "GBPCHF": 8,
            # measured AFTER the prediction was committed (b2d253d): AUDCAD
            # predicted 7 -> 6 (k=5 0/1, k=6 2/3); EURCAD predicted 7 -> 7
            # (k=6 0/1, k=7 12/13)
            # AUDNZD predicted 5 -> 5 (k=4 0/1, k=5 3/4, k=6 46/47)
            # NZDUSD predicted 5 -> 5 (k=4 0/1, k=5 3/4, k=6 24/25)
            # CADCHF predicted 5 -> 5 (k=4 0/1, k=5 10/11, k=6 153/154)
            # NZDCAD predicted 5 -> 5 (k=4 0/1, k=5 7/8, k=6 75/76)
            # CADJPY predicted 9 -> 10 (k=8 0/1, k=9 1/2 = exactly half, k=10 6/7):
            # the first miss on the -1 side, under the strict "> 50 percent" rule
            "AUDCAD": 6, "EURCAD": 7, "CADJPY": 10, "AUDNZD": 5,
            "NZDUSD": 5, "CADCHF": 5, "NZDCAD": 5}

# USD per pip per 1.0 lot, by QUOTE currency; rough 2022-2026 averages - the
# model is judged to one knee, and one knee is a factor of four in lot
PIP_VALUE_BY_QUOTE = {"USD": 10.0, "GBP": 12.5, "CHF": 11.5, "CAD": 7.3,
                      "JPY": 6.8, "NZD": 6.0, "AUD": 6.5}


def champion_config(symbol: str) -> dict:
    rows = json.load(io.open(os.path.join(ROOT, "run_catalog", "T187_CHAMPIONS",
                                          "champions.json"), encoding="utf-8"))
    r = [x for x in rows if x["catalog"] == "V9_%s_CONS" % symbol][0]
    # КАРТОЧКИ С 06.09 ЛЕЖАТ КАК *.json.gz, и glob("*.json") молча давал
    # НОЛЬ - прибор падал IndexError на каждом символе и был мёртв с тех
    # пор, хотя его правило ("кап = предсказание минус один") продолжало
    # цитироваться. Найдено 23.09 попыткой пересчитать предсказание на
    # рабочей лестнице. Класс записан в памяти проекта и ловится
    # scripts/cardfile_lint.py, но тот бежит только по файлам коммита.
    from python_bridge.catalog import cardfile
    paths = [q for q in cardfile.card_paths(
        os.path.join(ROOT, "run_catalog", r["catalog"]))
        if r["run_id"][:8] in os.path.basename(q)]
    if not paths:
        raise RuntimeError("карточки чемпиона %s (%s) нет в %s"
                           % (symbol, r["run_id"][:8], r["catalog"]))
    return cardfile.read_json(paths[0])["config"]


def h1_bars(symbol: str) -> pd.DataFrame:
    """The longest local H1 file covering the window; time is epoch seconds."""
    lo = int(datetime.strptime(DATE_FROM, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
    hi = int(datetime.strptime(DATE_TO, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
    best, best_len = None, -1
    for f in glob.glob(os.path.join(ROOT, "tick_cache", "%s_H1_*_rates.parquet" % symbol)):
        base = os.path.basename(f)
        parts = base.split("_")
        try:
            a, b = parts[2], parts[3]
        except IndexError:
            continue
        if a <= DATE_FROM and b >= "2026-07-01":
            n = (datetime.strptime(b, "%Y-%m-%d") - datetime.strptime(a, "%Y-%m-%d")).days
            if n > best_len:
                best, best_len = f, n
    if best is None:
        raise RuntimeError("нет локального H1 окна для %s" % symbol)
    df = pd.read_parquet(best, columns=["time", "high", "low"])
    df = df[(df["time"] >= lo) & (df["time"] <= hi)].reset_index(drop=True)
    return df


def max_excursions(df: pd.DataFrame, span_days: int) -> tuple:
    """Largest fall from a prior high and largest rise from a prior low
    inside any `span_days` window - in PRICE units."""
    bars = span_days * 24
    roll_high = df["high"].rolling(bars, min_periods=1).max()
    roll_low = df["low"].rolling(bars, min_periods=1).min()
    fall = float((roll_high - df["low"]).max())
    rise = float((df["high"] - roll_low).max())
    return fall, rise


def ladder_loss(cfg: dict, side: str, k: int, d_pips: float, pip_value: float, mult: float) -> float:
    step = cfg["grid_step_base_pips_%s" % side]
    l2s = cfg["grid_level2_start_base_%s" % side]
    l2a = cfg["grid_level2_add_pips_base_%s" % side]
    ms = cfg["mult_start_base_%s" % side]
    lots0 = 0.01
    loss = 0.0
    offset = 0.0
    for i in range(1, k + 1):
        if i > 1:
            offset += step + (l2a if (l2s and i >= l2s) else 0)
        if offset > d_pips:
            break
        lot = lots0 * (mult ** (i - ms + 1)) if (ms and ms > 1 and i >= ms) else lots0
        loss += lot * (d_pips - offset) * pip_value
    return loss


def predict(symbol: str, deposit: float, mult: float, span_days: int, kmax: int = 12) -> dict:
    cfg = champion_config(symbol)
    pip_sizes = json.load(io.open(os.path.join(ROOT, "tick_cache", "pip_sizes.json"), encoding="utf-8"))
    pip = pip_sizes.get(symbol, 0.0001)
    pv = PIP_VALUE_BY_QUOTE[symbol[3:]]
    fall, rise = max_excursions(h1_bars(symbol), span_days)
    d = {"buy": fall / pip, "sell": rise / pip}
    out = {"symbol": symbol, "d_buy": d["buy"], "d_sell": d["sell"], "pv": pv}
    for side in ("buy", "sell"):
        k_cliff = None
        for k in range(1, kmax + 1):
            if ladder_loss(cfg, side, k, d[side], pv, mult) >= deposit:
                k_cliff = k
                break
        out[side] = k_cliff
        out["step_" + side] = cfg["grid_step_base_pips_%s" % side]
        out["ms_" + side] = cfg["mult_start_base_%s" % side]
    ks = [v for v in (out["buy"], out["sell"]) if v]
    out["cliff"] = min(ks) if ks else None
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--mult", type=float, default=4.0)
    ap.add_argument("--span-days", type=int, default=60)
    ap.add_argument("--symbols", default=",".join(MEASURED))
    ap.add_argument("--out", default=os.path.join("docs", "reports", "cliff_predictor.txt"))
    a = ap.parse_args()
    L = ["ПРЕДИКТОР ОБРЫВА: геометрия лестницы x максимальная экскурсия окна "
         "(депозит %.0f, мульт %g, окно экскурсии %d дн.)" % (a.deposit, a.mult, a.span_days), ""]
    L.append("%-7s %6s %6s %5s %5s %6s %6s %6s %6s %5s %5s  %s" % (
        "символ", "D_buy", "D_sell", "st_b", "st_s", "ms_b", "ms_s", "k_buy", "k_sell", "пред", "факт", "промах"))
    hits = miss1 = miss = n = 0
    pending = []
    for sym in [s for s in a.symbols.split(",") if s]:
        try:
            p = predict(sym, a.deposit, a.mult, a.span_days)
        except Exception as e:  # noqa: BLE001
            L.append("%-7s  недоступен: %s" % (sym, str(e)[:60]))
            continue
        m = MEASURED.get(sym)
        if m is None:
            tag = "ПРЕДСКАЗАНИЕ (замер ещё идёт)"
            pending.append((sym, p["cliff"]))
        else:
            n += 1
            dd = (p["cliff"] or 0) - m
            if dd == 0:
                hits += 1
                tag = "попал"
            elif abs(dd) == 1:
                miss1 += 1
                tag = "мимо на 1"
            else:
                miss += 1
                tag = "мимо на %+d" % dd
        L.append("%-7s %6.0f %6.0f %5d %5d %6d %6d %6s %6s %5s %5s  %s" % (
            sym, p["d_buy"], p["d_sell"], p["step_buy"], p["step_sell"], p["ms_buy"], p["ms_sell"],
            p["buy"] or "-", p["sell"] or "-", p["cliff"] or "-", m if m is not None else "?", tag))
    L.append("")
    L.append("На измеренных: попал %d, мимо на 1 - %d, мимо дальше - %d из %d." % (hits, miss1, miss, n))
    if pending:
        L.append("ПРЕДСКАЗАНИЯ, ЗАПИСАННЫЕ ДО ЧТЕНИЯ ЗАМЕРА: " + ", ".join("%s %s" % (s, k) for s, k in pending))
    L.append("ЧИТАТЬ ТАК: модель груба (без маржи, стоп-аута, свопа и сброса по тейку);")
    L.append("право предсказывать она получает только попаданиями в одно колено на измеренных.")
    L.append("Промах дальше одного колена называет пропущенный ингредиент, а не хоронит идею.")
    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
