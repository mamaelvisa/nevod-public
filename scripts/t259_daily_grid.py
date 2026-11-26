# -*- coding: utf-8 -*-
"""T-259 п.2: сетка стартов с шагом В ОДИН ДЕНЬ - предельная проверка нарезки.

ОТКУДА. Оператор 08.09: «если вычисление дёшево, сделаем сдвиг в 1 день вместо двух
недель». Сдвиг на 15 дней уже показал, что ХУДШЕЕ окно - величина нарезки, а не ноги
(знак менялся у двух ног из тринадцати), а p10 держится. Шаг в день превращает это из
двух точек в распределение: около 1 100 окон на ногу вместо 38.

ПОЧЕМУ ЭТО НЕ СТОИТ ЧАСОВ. Прямой путь - проход по всем часам каждого окна - стоил бы
13 ног x 1 100 окон x 8 760 часов. Здесь считается иначе: один раз строится почасовая
стоимость счёта (закрытая прибыль по циклам плюс плавающая), а минимум на окне берётся
разреженной таблицей за константу. Итог - секунды, ферма не нужна.

ЧТО СЧИТАЕТСЯ по каждой ноге: доход каждого окна (разность стоимости счёта), худшее
окно, p10, медиана; и УСТОЙЧИВОСТЬ - те же величины на чётных и нечётных днях старта
по отдельности, чтобы видеть, держится ли мера при любом сдвиге, а не при одном.

    python -X utf8 scripts/t259_daily_grid.py
    python -X utf8 scripts/t259_daily_grid.py --months 12 --step-days 1
    python -X utf8 scripts/t259_daily_grid.py --self-test
"""
import argparse
import glob
import io
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
CARDS = os.path.join("run_catalog", "T215_ROBO_*__p*", "realmoney.json")
#: карточки бывают сжатыми (T-231): глоб по одной форме молча даёт ноль
CARDS_GZ = CARDS + ".gz"
HOUR = 3600


class SparseMin:
    """Минимум на отрезке за константу. Строится один раз на ногу."""

    def __init__(self, arr: list):
        self.n = len(arr)
        k = max(1, self.n.bit_length())
        self.t = [list(arr)]
        j = 1
        while (1 << j) <= self.n:
            prev, cur, span = self.t[-1], [], 1 << (j - 1)
            for i in range(self.n - (1 << j) + 1):
                cur.append(min(prev[i], prev[i + span]))
            self.t.append(cur)
            j += 1

    def query(self, lo: int, hi: int) -> float:
        """min по [lo, hi); пустой отрезок - бесконечность."""
        if hi <= lo:
            return math.inf
        j = (hi - lo).bit_length() - 1
        row = self.t[j]
        return min(row[lo], row[hi - (1 << j)])


def build(card: dict) -> dict:
    """Почасовые ряды: стоимость счёта (закрытое нарастающим + плавающая на конец часа),
    плавающая внутри часа, и разреженные таблицы минимумов по обоим."""
    hours = card.get("hours") or []
    closes = {e: v for e, v in (card.get("closes") or [])}
    cyc = card.get("cycles") or []
    ep = [e for e, _ in hours]
    fl_min = [v for _, v in hours]
    fl_close = [closes.get(e, 0.0) for e in ep]
    cum, k, closed_cum = 0.0, 0, []
    for e in ep:
        while k < len(cyc) and cyc[k][0] <= e:
            cum += cyc[k][1]
            k += 1
        closed_cum.append(cum)
    nav_close = [closed_cum[i] + fl_close[i] for i in range(len(ep))]
    nav_min = [closed_cum[i] + fl_min[i] for i in range(len(ep))]
    return {"ep": ep, "nav_close": nav_close, "nav_min_tab": SparseMin(nav_min),
            "fl_min_tab": SparseMin(fl_min), "fl_close": fl_close,
            "symbol": card.get("symbol")}


def _idx(ep: list, t: int) -> int:
    lo, hi = 0, len(ep) - 1
    if t <= ep[0]:
        return 0
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if ep[mid] <= t:
            lo = mid
        else:
            hi = mid - 1
    return lo


def windows(b: dict, months: int = 12, step_days: int = 1) -> list:
    """[{start_epoch, income, floor_float, floor_start}] по всем окнам сетки."""
    ep = b["ep"]
    if not ep:
        return []
    span = int(round(months * 30.44)) * 86400
    out, t = [], ep[0]
    while t + span <= ep[-1]:
        i0, i1 = _idx(ep, t), _idx(ep, t + span)
        nav0, nav1 = b["nav_close"][i0], b["nav_close"][i1]
        out.append({"t": t, "income": nav1 - nav0,
                    "floor_float": abs(min(0.0, b["fl_min_tab"].query(i0, i1 + 1) - b["fl_close"][i0])),
                    "floor_start": abs(min(0.0, b["nav_min_tab"].query(i0, i1 + 1) - nav0))})
        t += step_days * 86400
    return out


def pct(vals: list, q: float):
    v = sorted(vals)
    if not v:
        return None
    i = max(0, min(len(v) - 1, int(round(q * (len(v) - 1)))))
    return v[i]


def summarize(rows: list) -> dict:
    if not rows:
        return {}
    inc = [r["income"] for r in rows]
    even = [r["income"] for j, r in enumerate(rows) if j % 2 == 0]
    odd = [r["income"] for j, r in enumerate(rows) if j % 2]
    return {"n": len(rows), "worst": min(inc), "p10": pct(inc, 0.10), "median": pct(inc, 0.5),
            "best": max(inc), "neg_share": sum(1 for x in inc if x < 0) / len(inc),
            "p10_even": pct(even, 0.10), "p10_odd": pct(odd, 0.10),
            "worst_even": min(even) if even else None, "worst_odd": min(odd) if odd else None}


def render(rows: list, months: int, step: int, secs: float) -> str:
    L = ["СЕТКА СТАРТОВ С ШАГОМ %d ДЕНЬ (T-259 п.2): окна по %d мес, около 1 100 окон на ногу" % (step, months),
         "считается по циклам и разреженным таблицам, прогонов ноль; доля убыточных окон - главный столбец",
         "",
         "%-8s %6s %10s %10s %10s %8s | %10s %10s %9s" %
         ("нога", "окон", "худшее", "p10", "медиана", "убыт.%", "p10 чёт", "p10 нечёт", "расх.p10")]
    for r in rows:
        s = r["sum"]
        if not s:
            continue
        base = max(abs(s["p10_even"] or 0), abs(s["p10_odd"] or 0), 1.0)
        rel = abs((s["p10_even"] or 0) - (s["p10_odd"] or 0)) / base
        L.append("%-8s %6d %10.0f %10.0f %10.0f %7.0f%% | %10.0f %10.0f %8.0f%%" % (
            r["symbol"], s["n"], s["worst"], s["p10"], s["median"], 100 * s["neg_share"],
            s["p10_even"], s["p10_odd"], 100 * rel))
    L.append("")
    L.append("счёт занял %.1f с" % secs)
    L.append("ЧИТАТЬ ТАК: «доля убыточных окон» - честная замена вопросу «бывает ли плохой год»:")
    L.append("она не зависит от того, где мы поставили первую границу, в отличие от самого худшего окна.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    sm = SparseMin([5.0, 3.0, 8.0, 1.0, 9.0])
    assert sm.query(0, 5) == 1.0 and sm.query(0, 2) == 3.0 and sm.query(2, 3) == 8.0
    assert sm.query(3, 3) == math.inf
    # быстрый путь обязан совпадать с прямым счётом окна (иначе он не быстрее, а другой)
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    from t252_window_shift import window_span
    import glob as _g
    hits = _g.glob(os.path.join(ROOT, "run_catalog", "T215_ROBO_AUDCAD__p*", "realmoney.json"))
    if hits:
        from t252_window_shift import load_card
        card = load_card(hits[0])
        b = build(card)
        w = windows(b, 12, 90)[:3]
        for row in w:
            span = int(round(12 * 30.44)) * 86400
            direct = window_span(card, row["t"], row["t"] + span)
            assert abs(direct["income"] - row["income"]) < 1e-6, (direct["income"], row["income"])
            assert abs(direct["floor_float"] - row["floor_float"]) < 1e-6, (direct["floor_float"], row["floor_float"])
    s = summarize([{"income": x, "floor_float": 1.0, "floor_start": 1.0, "t": i} for i, x in enumerate([-1.0, 2.0, 3.0, 4.0])])
    assert s["worst"] == -1.0 and abs(s["neg_share"] - 0.25) < 1e-9
    print("самопроверка t259_daily_grid: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--step-days", type=int, default=1)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T259_daily_grid.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    from t252_window_shift import load_card
    t0, rows = time.time(), []
    for p in sorted(glob.glob(os.path.join(ROOT, CARDS)) + glob.glob(os.path.join(ROOT, CARDS_GZ))):
        card = load_card(p)
        rows.append({"symbol": card["symbol"], "sum": summarize(windows(build(card), a.months, a.step_days))})
    txt = render(rows, a.months, a.step_days, time.time() - t0)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
