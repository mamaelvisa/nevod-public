# -*- coding: utf-8 -*-
"""T-409: МЕХАНИЗМ СВЯЗИ ЛЕНТЫ С ВИСЯКОМ - прямая величина против отношения дисперсий, на одних точках.

ЧТО ПРОВЕРЯЕТСЯ. T-386 нашёл связь отношения дисперсий ленты (VR, T-396: дисперсия 5-дневной доходности
к пятикратной однодневной) с фатальностью корзины - rho -0.816 на 17 символах, - но механизма у связи нет:
первое объяснение ("на возвратной ленте колена не добавляются") опровергнуто профилем по глубине, фатальность
живёт глубоко. Подозрение, записанное до счёта: корзина на глубине N закрывается, когда цена отыграет
столько, сколько нужно её безубытку и цели; виснет, когда лента этого расстояния за 720 ч не покрывает. VR
меряет это лишь косвенно, прямая величина - НУЖНЫЙ ОТКАТ, делённый на ДОСЯГАЕМОСТЬ ЛЕНТЫ.

КАК СЧИТАЕТСЯ, ВСЁ ИЗ ИМЕЮЩЕГОСЯ, ФЕРМЫ НЕ НУЖНО.
  * Популяция - паспортные пулы T215_PASSPORT_<SYM> (около ста конфигов на символ, окно 2022-06..2026-07,
    книга платная): у каждой карточки есть и конфиг, и циклы, поэтому геометрия и фатальность берутся с ОДНИХ
    карточек, а не чемпион против чужого корпуса.
  * ФАТАЛЬНОСТЬ f(s, сторона, N) - доля корзин глубины ровно N, проживших больше 720 ч, среди корзин,
    родившихся раньше чем за 720 ч до конца ленты карточки (рисковое множество T-380).
  * НУЖНЫЙ ОТКАТ R(N) - по лестнице ДВИЖКА каждой карточки (cut_ladder.static_ladder: ярусы лота и шага):
    расстояние от колена N до безубытка лестницы плюс ярусный тейк на N ордерах, в пипсах; по символу и
    стороне - медиана по карточкам пула.
  * ДОСЯГАЕМОСТЬ ЛЕНТЫ - медиана 30-дневного благоприятного хода по часовым барам той же ленты: для покупки
    максимум high за следующие 720 ч минус close часа, для продажи close минус минимум low.
  * D = R / досягаемость; D > 1 значит, что цель стоит дальше, чем лента обычно доходит за месяц.
СУД - ранговая связь с фатальностью по точкам (символ, сторона) на КАЖДОЙ глубине отдельно (п.3 приёмки:
фатальность живёт глубоко, среднее по глубинам смешало бы режимы), D против VR на ОДНИХ точках (п.2).
ФАЛЬСИФИКАТОР, НАЗВАННЫЙ ДО СЧЁТА (predict задачи): если D объясняет фатальность ХУЖЕ, чем VR, механизм не
тот, и VR остаётся необъяснённым коррелятом; правило геометрии из него тогда не выводится.

    python -X utf8 scripts/t409_reach_mechanism.py --self-test
    python -X utf8 scripts/t409_reach_mechanism.py
"""
# table:ok - перепись связей по пулам, ни одного вердикта рычага; правило (п.4) - только если механизм подтвердится
import argparse
import datetime as dt
import glob
import io
import json
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

FATAL_H = 720.0
DEPTHS = (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12)
MIN_ELIG = 150                      # a point needs this many eligible baskets at depth N to be judged
T396 = os.path.join(ROOT, "docs", "reports", "T396_tape_predicts.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T409_reach_mechanism.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T409_reach_mechanism.json")
D_FROM, D_TO = "2022-06-01", "2026-07-15"


def _ep(s):
    try:
        return dt.datetime.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S").timestamp()
    except (TypeError, ValueError):
        return None


def retrace(dist: list, lots: list, n: int, tp: float) -> float:
    d, l = dist[:n], lots[:n]
    return d[-1] - sum(x * w for x, w in zip(d, l)) / sum(l) + tp


def card_R(cfg: dict, symbol: str, side: str, depths=DEPTHS) -> dict:
    """{N: required retrace in pips} for one card's config, by the engine's static ladder."""
    import cut_ladder as CL
    import t379_resolution_sweep as T379
    from python_bridge import tick_cache
    from python_bridge.config import SupervisorConfig
    n_max = max(depths)
    rows, _u = CL.static_ladder(SupervisorConfig(symbol=symbol, **{k: v for k, v in cfg.items() if k != "symbol"}),
                                side, symbol, n_max)
    pip = float(tick_cache.load_pip_size(symbol))
    dist = [r["dist_from_first"] / pip for r in rows]
    lots = [r["lot"] for r in rows]
    cap = int(cfg.get("max_open_orders_base_%s" % side) or n_max)
    return {n: retrace(dist, lots, n, float(T379.tp_target(cfg, side, n))) for n in depths if n <= min(cap, len(dist))}


def card_fatality(cycles: list, depths=DEPTHS) -> dict:
    """{(side, N): [eligible, fatal]} of one card, the risk set of T-380."""
    ends = [(_ep(c.get("open_time")) or 0) + 3600.0 * float(c.get("lifetime_hours") or 0) for c in cycles]
    end = max(ends) if ends else 0
    out = {}
    for c in cycles:
        o = _ep(c.get("open_time"))
        n = int(c.get("levels") or 0)
        if o is None or n not in depths or o > end - FATAL_H * 3600.0:
            continue
        side = "buy" if int(c.get("direction") or 0) == 1 else "sell"
        cell = out.setdefault((side, n), [0, 0])
        cell[0] += 1
        cell[1] += 1 if float(c.get("lifetime_hours") or 0) > FATAL_H else 0
    return out


def reach(symbol: str) -> dict:
    """{side: median 30-day favourable move in pips} of the tape's H1 bars."""
    import numpy as np
    import pandas as pd
    from python_bridge import tick_cache
    bars = tick_cache.load_or_fetch_rates(symbol, "H1", dt.datetime.strptime(D_FROM, "%Y-%m-%d"),
                                          dt.datetime.strptime(D_TO, "%Y-%m-%d"), require_cache=True)
    pip = float(tick_cache.load_pip_size(symbol))
    t = pd.to_datetime(bars["time"], unit="s")          # epoch SECONDS in the bar cache
    tmax = t.max()
    # forward window [t, t+720h) as a backward rolling window on reversed time
    rev_idx = (tmax - t).iloc[::-1]
    hi = pd.Series(bars["high"].values[::-1], index=pd.to_datetime(0) + rev_idx.values)
    lo = pd.Series(bars["low"].values[::-1], index=pd.to_datetime(0) + rev_idx.values)
    fmax = hi.rolling("720h").max().values[::-1]
    fmin = lo.rolling("720h").min().values[::-1]
    close = bars["close"].values
    keep = (t <= tmax - pd.Timedelta(hours=720)).values
    up = (fmax - close)[keep] / pip
    dn = (close - fmin)[keep] / pip
    return {"buy": float(np.median(up)), "sell": float(np.median(dn))}


def spearman(a: list, b: list) -> float:
    import t465_one_world as W
    return W.spearman(a, b)


def collect(symbols: list) -> dict:
    from python_bridge.catalog import cardfile
    out = {}
    for sym in symbols:
        fat, Rs = {}, {}
        n_cards = 0
        for p in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T215_PASSPORT_%s" % sym, "*.json*"))):
            if os.path.basename(p).startswith("_") or p.endswith("manifest.json"):
                continue
            c = cardfile.read_json(p)
            cfg = c.get("config") or {}
            tr = c.get("payload") or ((c.get("test_runs") or [{}])[0])
            cyc = tr.get("cycles") or []
            if not cfg or not cyc:
                continue
            n_cards += 1
            for k, (e, f) in card_fatality(cyc).items():
                cell = fat.setdefault(k, [0, 0])
                cell[0] += e
                cell[1] += f
            for side in ("buy", "sell"):
                try:
                    for n, r in card_R(cfg, sym, side).items():
                        Rs.setdefault((side, n), []).append(r)
                except Exception:                              # noqa: BLE001
                    pass
        try:
            rc = reach(sym)
        except Exception as e:                                 # noqa: BLE001
            print("[T-409] %s: досягаемость не посчитана (%r)" % (sym, e), flush=True)
            continue
        out[sym] = {"cards": n_cards, "reach": rc,
                    "cells": {"%s|%d" % k: {"elig": v[0], "fatal": v[1],
                                             "R": st.median(Rs[k]) if Rs.get(k) else None}
                              for k, v in fat.items()}}
        print("[T-409] %s: карточек %d, досягаемость buy %.0f / sell %.0f пипсов" % (sym, n_cards, rc["buy"], rc["sell"]),
              flush=True)
    return out


def judge(data: dict, vr: dict) -> list:
    rows = []
    for n in DEPTHS:
        pts = []
        for sym, d in data.items():
            if sym not in vr:
                continue
            for side in ("buy", "sell"):
                c = d["cells"].get("%s|%d" % (side, n))
                if not c or c["elig"] < MIN_ELIG or not c["R"]:
                    continue
                pts.append((sym, side, c["fatal"] / c["elig"], c["R"] / d["reach"][side], vr[sym]))
        if len(pts) < 6:
            continue
        f = [p[2] for p in pts]
        # DECOMPOSITION: D = R / reach, and the two halves are judged apart - an explanation is not published
        # without the number that tells it from its neighbour (predict of the task)
        rR = spearman(f, [data[p[0]]["cells"]["%s|%d" % (p[1], n)]["R"] for p in pts])
        rreach = spearman(f, [1.0 / data[p[0]]["reach"][p[1]] for p in pts])
        rows.append({"N": n, "points": len(pts), "rho_D": spearman(f, [p[3] for p in pts]),
                     "rho_VR": spearman(f, [p[4] for p in pts]), "rho_R": rR, "rho_reach": rreach,
                     "D_over_1": sum(1 for p in pts if p[3] > 1.0),
                     "fatal_share": sum(f) / len(f), "pts": pts})
    return rows


def render(data: dict, rows: list) -> str:
    import provenance
    L = ["T-409: МЕХАНИЗМ СВЯЗИ ЛЕНТЫ С ВИСЯКОМ - ПРЯМАЯ ВЕЛИЧИНА R/ДОСЯГАЕМОСТЬ ПРОТИВ ОТНОШЕНИЯ ДИСПЕРСИЙ",
         provenance.stamp(profile="паспортные пулы T215_PASSPORT (книга платная), часовые бары той же ленты",
                          units={"символов": len(data), "карточек": sum(d["cards"] for d in data.values()),
                                 "глубин": len(rows)},
                          window="%s..%s" % (D_FROM, D_TO),
                          source="run_catalog/T215_PASSPORT_<SYM> (конфиг и циклы карточек) + T396_tape_predicts.json (VR)"),
         "",
         "ФАЛЬСИФИКАТОР, ЗАПИСАННЫЙ ДО СЧЁТА: если прямая величина D объясняет фатальность ХУЖЕ, чем VR, механизм не тот.",
         "rho - ранговая связь с фатальностью по точкам (символ, сторона) одной глубины; знак D ожидается +, знак VR -",
         "",
         "   N  точек   rho(f, D)  rho(f, VR)   |D|>|VR|   точек с D>1   средняя фатальность   rho(f, R)  rho(f, 1/досяг.)"]
    wins = 0
    for r in rows:
        better = abs(r["rho_D"]) > abs(r["rho_VR"])
        wins += 1 if better else 0
        L.append("  %2d  %5d   %+8.3f   %+9.3f   %8s   %11d   %10.3f%%   %+9.3f   %+14.3f" % (
            r["N"], r["points"], r["rho_D"], r["rho_VR"], "да" if better else "нет", r["D_over_1"], 100 * r["fatal_share"],
            r["rho_R"], r["rho_reach"]))
    L.append("")
    L.append("ИТОГ ФАЛЬСИФИКАТОРА: D сильнее VR на %d глубинах из %d" % (wins, len(rows)))
    L.append("РАЗЛОЖЕНИЕ D = R / досягаемость: столбец rho(f, R) - одна геометрия, rho(f, 1/досяг.) - одна лента.")
    L.append("Если геометрия ничего не объясняет, а лента почти всё, значит лестница в пипсах НЕ подстроена под ленту:")
    L.append("та же геометрия на ленте с малым месячным ходом требует относительно большего отката и виснет.")
    L.append("")
    L.append("ДОСЯГАЕМОСТЬ ЛЕНТЫ (медиана 30-дневного благоприятного хода, пипсы) и число карточек пула:")
    for sym, d in sorted(data.items()):
        L.append("  %-7s buy %6.0f  sell %6.0f  карточек %3d" % (sym, d["reach"]["buy"], d["reach"]["sell"], d["cards"]))
    return "\n".join(L) + "\n"


def self_test() -> int:
    assert abs(retrace([0.0, 10.0, 20.0], [1.0, 1.0, 2.0], 3, 5.0) - 12.5) < 1e-9
    H = 3600
    base = dt.datetime(2024, 1, 1).timestamp()
    iso = lambda s: dt.datetime.fromtimestamp(base + s).strftime("%Y-%m-%dT%H:%M:%S")   # noqa: E731
    cyc = [{"direction": 1, "levels": 5, "open_time": iso(0), "lifetime_hours": 800},      # fatal
           {"direction": 1, "levels": 5, "open_time": iso(10 * H), "lifetime_hours": 5},   # eligible, not fatal
           {"direction": -1, "levels": 3, "open_time": iso(20 * H), "lifetime_hours": 2},
           {"direction": 1, "levels": 5, "open_time": iso(3000 * H), "lifetime_hours": 1}]  # too close to the end
    f = card_fatality(cyc, depths=(3, 5))
    assert f[("buy", 5)] == [2, 1] and f[("sell", 3)] == [1, 0], f
    assert abs(spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1.0) < 1e-9
    # TIES (29.09): fatality is exactly zero on most points of a shallow depth. Ordinal ranks read [0,0,0,1] against [1,2,3,4]
    # as +1.0 (the tie-breaker is the same order in both vectors); average ranks give 3 / sqrt(15) = 0.7746
    assert abs(spearman([0, 0, 0, 1], [1, 2, 3, 4]) - 0.7745966692414834) < 1e-9
    print("t409_reach_mechanism self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--symbols", default="")
    ap.add_argument("--rejudge", action="store_true", help="judge again the data block saved in the report's json: no cards, no tape")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    t396 = json.load(io.open(T396, encoding="utf-8"))
    vr = {r["symbol"]: float(r["var_ratio"]) for r in t396["rows"] if r.get("var_ratio") is not None}
    if a.rejudge:
        data = json.load(io.open(OUT_JSON, encoding="utf-8"))["data"]
    else:
        syms = [s for s in (a.symbols.split(",") if a.symbols else sorted(vr))
                if os.path.isdir(os.path.join(ROOT, "run_catalog", "T215_PASSPORT_%s" % s))]
        data = collect(syms)
    rows = judge(data, vr)
    text = render(data, rows)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps({"data": data, "rows": [
        {k: v for k, v in r.items() if k != "pts"} for r in rows]}, ensure_ascii=False, indent=1))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
