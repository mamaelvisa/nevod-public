# -*- coding: utf-8 -*-
"""T-470 п.2: ЧУЖАЯ ДЛИННАЯ ЛЕНТА НА ОБЩЕМ ОТРЕЗКЕ - ТИКИ, СПРЕД И ДОХОД ЧЕМПИОНА.

ЗАЧЕМ. Длинная история Dukascopy (2008-2026, USDJPY и GBPCHF) нужна, чтобы судить
чемпионов на годах, которых они не видели. Но прежде чем верить её 2008 году, надо
знать, чем она отличается от НАШЕЙ ленты там, где обе есть: 2022-06..2026-07. Если на
общем отрезке чемпион на чужой ленте даёт другой знак дохода или другой порядок ног,
то и прошлое, прочитанное с неё, будет рассказом о поставщике, а не о рынке.

ЭТО ОБОБЩЕНИЕ T-414 (scripts/t414_tape_swap.py, EURUSD) НА ЛЮБОЙ СИМВОЛ: чемпион - из
реестра T215_CHAMPIONS, пипс - по символу (0.01 у иены), обе ленты - одним драйвером
run_fixed_pass с require_cache=True (промах кэша на чужой ленте иначе молча ушёл бы к
нашему брокеру). Рук четыре, как в T-414: наша лента; наша с надбавкой, равной разнице
спредов по медиане месячных средних; то же по среднему, взвешенному тиками; чужая лента.

ЧТО НА ЧУЖОЙ ЛЕНТЕ НЕ ЧУЖОЕ, И ЭТО НАЗВАНО В ОТЧЁТЕ. Часовые бары ADX-гейта построены из
тех же тиков Dukascopy (scripts/duka_build_rates.py), а не взяты у BrokerRа. Курс
пересчёта франка в доллар для GBPCHF взят с ленты BrokerRа: USDCHF у Dukascopy не
скачан, а качать без разрешения оператора нельзя. Он трогает только оценку денег, не путь
сделок, и печатается в шапке.

    python -X utf8 scripts/t470_tape_overlap.py --self-test
    python -X utf8 scripts/t470_tape_overlap.py --symbol USDJPY --census
    python -X utf8 scripts/t470_tape_overlap.py --symbol USDJPY
    python -X utf8 scripts/t470_tape_overlap.py --summary USDJPY,GBPCHF
"""
# leg:ok - сверка двух лент одной ноги, рычага нет: таблица парная по лентам, закон не спрашивается
# netprofit:ok - судит по net_profit_liquidation, net_profit не печатает
import argparse
import datetime as dt
import io
import json
import os
import statistics as st
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

D_FROM, D_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000.0
OURS = os.path.join(ROOT, "tick_cache")
THEIRS = {"USDJPY": r"<DATA>\tick_cache_duka_hist", "GBPCHF": r"<DATA>\tick_cache_t470_gbpchf"}
CONV_NOTE = {"GBPCHF": "курс USDCHF для пересчёта франка - с ленты BrokerRа (у Dukascopy не скачан)"}
MIRROR_TOL = 0.02
HEAVY = ("hourly_curves", "sub_periods")


def out_path(sym: str, ext: str) -> str:
    return os.path.join(ROOT, "docs", "reports", "T470_overlap_%s.%s" % (sym, ext))


def pip_of(sym: str) -> float:
    return 0.01 if sym.upper().endswith("JPY") else 0.0001


def champion(sym: str) -> tuple:
    """(catalog, run_id8) of the symbol's T215 champion."""
    import t463_worst_case as W
    _card, e = W.champion_card(sym)
    return e["catalog"], str(e["run_id"])[:8]


def census(sym: str, ours: str, theirs: str, verbose=True) -> dict:
    """Both tapes by month on the SAME window: ticks and mean spread in pips."""
    import numpy as np
    import pyarrow.parquet as pq
    from python_bridge import tick_cache
    lo = dt.datetime.strptime(D_FROM, "%Y-%m-%d")
    hi = dt.datetime.strptime(D_TO, "%Y-%m-%d")
    pip = pip_of(sym)
    out = {}
    for tag, cache in (("robo", ours), ("duka", theirs)):
        path = tick_cache._find_covering_window(sym, lo, hi, cache)
        if path is None:
            raise SystemExit("[перепись] нет окна %s..%s для %s в %s" % (D_FROM, D_TO, tag, cache))
        if verbose:
            print("[перепись] %s %s: %s" % (sym, tag, os.path.basename(path)), flush=True)
        months, spread_sum, n_tot = {}, {}, 0
        for batch in pq.ParquetFile(path).iter_batches(batch_size=2_000_000, columns=["time", "bid", "ask"]):
            t = batch.column("time").to_numpy(zero_copy_only=False)
            keep = (t >= np.datetime64(lo)) & (t < np.datetime64(hi))
            if not keep.any():
                continue
            t = t[keep]
            sp = (batch.column("ask").to_numpy(zero_copy_only=False)[keep]
                  - batch.column("bid").to_numpy(zero_copy_only=False)[keep]) / pip
            key = t.astype("datetime64[M]")
            for k in np.unique(key):
                sel = key == k
                ks = str(k)
                months[ks] = months.get(ks, 0) + int(sel.sum())
                spread_sum[ks] = spread_sum.get(ks, 0.0) + float(sp[sel].sum())
            n_tot += len(t)
        out[tag] = {"path": os.path.basename(path), "ticks": n_tot, "months": months,
                    "spread_mean": {k: spread_sum[k] / months[k] for k in months}}
    return out


def pads(cen: dict) -> dict:
    """How much wider the foreign spread is, in pips: tick-weighted mean (the cost accrues per
    order, so per tick) and the median of monthly means (T-414 showed the median understates)."""
    keys = sorted(set(cen["robo"]["spread_mean"]) & set(cen["duka"]["spread_mean"]))

    def wmean(x):
        n = sum(x["months"][k] for k in keys)
        return sum(x["spread_mean"][k] * x["months"][k] for k in keys) / n
    med = st.median([cen["duka"]["spread_mean"][k] for k in keys]) - st.median([cen["robo"]["spread_mean"][k] for k in keys])
    return {"mean": round(wmean(cen["duka"]) - wmean(cen["robo"]), 4), "median": round(med, 4)}


def one_arm(sym: str, name: str, cache_dir: str, patch=None) -> dict:
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    cat, rid = champion(sym)
    t0 = time.time()
    print("[T-470] %s рука %s: лента %s" % (sym, name, cache_dir), flush=True)
    sink = {}
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog", cat)), rid, sym, DEPOSIT, "none",
                       date_from=D_FROM, date_to=D_TO, save=False, require_cache=True,
                       cache_dir=cache_dir, sink=sink, config_patch=patch)
    el = time.time() - t0
    print("[T-470] %s рука %s: %.0f с, тиков %s, ликвидация %s, сделок %s"
          % (sym, name, el, sink.get("tick_count"), m.get("net_profit_liquidation"), m.get("trades")), flush=True)
    return {"name": name, "cache_dir": cache_dir, "metrics": m, "cycles": sink.get("cycles") or [],
            "tick_count": sink.get("tick_count"), "spread_pad_pips": sink.get("spread_pad_pips"),
            "tick_cache_sha256": sink.get("tick_cache_sha256"), "seconds": round(el, 1),
            # which file the money was converted with - its window and gaps name the tape
            "conversion": {k: (sink.get("conversion_warnings") or {}).get(k) for k in ("symbol", "date_from", "date_to")},
            "conversion_gaps": len((sink.get("conversion_warnings") or {}).get("gaps") or [])}


def _jsonable(o):
    """numpy scalars to Python numbers, datetimes to ISO text, anything else to text."""
    if hasattr(o, "item"):
        try:
            return o.item()
        except (TypeError, ValueError):
            pass
    if hasattr(o, "isoformat"):
        return o.isoformat()
    return str(o)


def row(arm: dict) -> dict:
    m = arm["metrics"]
    liq = m.get("net_profit_liquidation")
    return {"income": float(liq if liq is not None else 0.0),
            "floor": abs(m.get("equity_max_drawdown") or 0.0) or 1.0,
            "trades": int(m.get("trades") or 0)}


def judge(ours: dict, theirs: dict) -> list:
    """T-470 prediction (1) for ONE leg: the foreign tape keeps the SIGN of income but not the
    NUMBER. A mirror (income and floor within 2% on a tape whose spread is different) is the
    suspicion named before T-414, not a success."""
    same_sign = (ours["income"] > 0) == (theirs["income"] > 0)
    mirror = (abs(theirs["income"] - ours["income"]) <= MIRROR_TOL * abs(ours["income"])
              and abs(theirs["floor"] - ours["floor"]) <= MIRROR_TOL * ours["floor"])
    return [("знак дохода тот же", same_sign), ("число НЕ то же (не зеркало)", not mirror)]


def render(sym: str, arms: list, cen: dict, pd: dict) -> str:
    from verdict_table import render as vt
    import provenance
    cat, rid = champion(sym)
    L = ["T-470 п.2: %s - ОДНА КАРТОЧКА ЧЕМПИОНА НА ДВУХ ЛЕНТАХ, ОБЩИЙ ОТРЕЗОК" % sym,
         provenance.stamp(profile="рецепт run_fixed_pass: своп+комиссия, стоп-аут+обрезка, 0/0 задержка, плечо 1:500",
                          units={"тиков наша": arms[0].get("tick_count"), "тиков чужая": arms[-1].get("tick_count"),
                                 "рук": len(arms), "депозит": int(DEPOSIT)},
                          window="%s..%s" % (D_FROM, D_TO),
                          source="чемпион %s (%s); ленты BrokerR (tick_cache) и Dukascopy (%s)"
                                 % (rid, cat, THEIRS.get(sym))),
         "бары ADX-гейта чужой руки - из тех же тиков Dukascopy (duka_build_rates.py)"]
    if sym in CONV_NOTE:
        L.append("ЧТО НЕ ЧУЖОЕ: " + CONV_NOTE[sym] + " - трогает оценку денег, не путь сделок")
    L.append("надбавки из переписи: по медиане месячных средних %.4f пипса, по взвешенному среднему %.4f"
             % (pd["median"], pd["mean"]))
    L.append("")
    for a in arms:
        L.append("  %-22s тиков %11s, spread_pad %s, прогон %.0f с"
                 % (a["name"], a["tick_count"], a["spread_pad_pips"], a["seconds"]))
    L.append("")
    rows = [("control", arms[0]["metrics"], arms[0]["cycles"])]
    rows += [(x["name"], x["metrics"], x["cycles"]) for x in arms[1:]]
    import t463_worst_case as W
    champ_card, _e = W.champion_card(sym)       # the cost book in the header is read off the card
    L.append(vt(rows, date_to=D_TO, deposit=DEPOSIT,
                title="ПАРНО: одна карточка, одно окно, разные ленты", cards=[champ_card]))
    o, t = row(arms[0]), row(arms[-1])
    L.append("ПРЕДСКАЗАНИЕ T-470 (1), ЗАПИСАНО 25.09 ДО СКАЧИВАНИЯ - по этой ноге:")
    for text, ok in judge(o, t):
        L.append("  %-34s %s" % (text, "СБЫЛОСЬ" if ok else "МИМО"))
    L.append("  доход %.0f -> %.0f (%+.1f%%), пол %.0f -> %.0f (%+.1f%%), сделок %d -> %d"
             % (o["income"], t["income"], 100.0 * (t["income"] - o["income"]) / abs(o["income"] or 1.0),
                o["floor"], t["floor"], 100.0 * (t["floor"] - o["floor"]) / o["floor"], o["trades"], t["trades"]))
    L.append("")
    r, d = cen["robo"], cen["duka"]
    L.append("ПЕРЕПИСЬ ЛЕНТ НА ТОМ ЖЕ ОКНЕ")
    L.append("  тиков: наша %d, чужая %d (%.1f%% от нашей)" % (r["ticks"], d["ticks"], 100.0 * d["ticks"] / max(r["ticks"], 1)))
    keys = sorted(set(r["months"]) & set(d["months"]))
    ratios = [d["months"][k] / r["months"][k] for k in keys if r["months"][k]]
    L.append("  плотность по месяцам, чужая/наша: медиана %.3f, минимум %.3f, максимум %.3f"
             % (st.median(ratios), min(ratios), max(ratios)))
    sp_r = st.median([r["spread_mean"][k] for k in keys])
    sp_d = st.median([d["spread_mean"][k] for k in keys])
    L.append("  спред, пипсов (медиана месячных средних): наша %.3f, чужая %.3f (в %.2f раза)" % (sp_r, sp_d, sp_d / sp_r))
    worst = sorted(keys, key=lambda k: d["months"][k] / r["months"][k])[:3]
    L.append("  самые редкие месяцы чужой ленты: %s" % ", ".join("%s %.2f" % (k, d["months"][k] / r["months"][k]) for k in worst))
    return "\n".join(L) + "\n"


def summary(symbols: list) -> str:
    """The cross-leg half of prediction (1): does the ORDER of legs by income over floor survive
    the change of tape. Two legs give one pair - said as such, not dressed up as a rho."""
    got = []
    for s in symbols:
        p = out_path(s, "json")
        if not os.path.exists(p):
            return "СВОДКА: нет %s - нога ещё не посчитана" % os.path.basename(p)
        d = json.load(io.open(p, encoding="utf-8"))
        o, t = row(d["arms"][0]), row(d["arms"][-1])
        got.append((s, o["income"] / o["floor"], t["income"] / t["floor"]))
    L = ["СВОДКА T-470 п.2 ПО НОГАМ: доход/пол на нашей и на чужой ленте"]
    for s, a, b in got:
        L.append("  %-8s наша %.3f, чужая %.3f" % (s, a, b))
    if len(got) >= 2:
        pairs = [(i, j) for i in range(len(got)) for j in range(i + 1, len(got))]
        kept = sum(1 for i, j in pairs if (got[i][1] > got[j][1]) == (got[i][2] > got[j][2]))
        L.append("  порядок ног сохранился в %d парах из %d" % (kept, len(pairs)))
    return "\n".join(L)


def self_test() -> int:
    assert pip_of("USDJPY") == 0.01 and pip_of("GBPCHF") == 0.0001
    o = {"income": 1000.0, "floor": 100.0, "trades": 10}
    assert dict(judge(o, {"income": 800.0, "floor": 130.0, "trades": 9})) == {
        "знак дохода тот же": True, "число НЕ то же (не зеркало)": True}
    assert dict(judge(o, {"income": 1010.0, "floor": 101.0, "trades": 10}))["число НЕ то же (не зеркало)"] is False
    assert dict(judge(o, {"income": -50.0, "floor": 300.0, "trades": 9}))["знак дохода тот же"] is False
    assert dict(judge(o, {"income": 1010.0, "floor": 150.0, "trades": 10}))["число НЕ то же (не зеркало)"] is True
    cen = {"robo": {"months": {"2022-06": 100, "2022-07": 300}, "spread_mean": {"2022-06": 0.5, "2022-07": 0.7}},
           "duka": {"months": {"2022-06": 100, "2022-07": 100}, "spread_mean": {"2022-06": 0.6, "2022-07": 1.1}}}
    p = pads(cen)
    assert abs(p["median"] - (0.85 - 0.6)) < 1e-9, p              # medians of two months are means
    assert abs(p["mean"] - ((0.6 + 1.1) / 2 - (0.5 * 100 + 0.7 * 300) / 400)) < 1e-4, p
    assert row({"metrics": {"net_profit_liquidation": 5.0, "equity_max_drawdown": 0.0}})["floor"] == 1.0
    print("t470_tape_overlap self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--symbol")
    ap.add_argument("--census", action="store_true", help="только перепись лент")
    ap.add_argument("--summary", default="", help="символы через запятую: порядок ног по доход/пол")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.summary:
        print(summary([s.strip().upper() for s in a.summary.split(",") if s.strip()]))
        return 0
    if not a.symbol:
        ap.print_help()
        return 2
    sym = a.symbol.upper()
    theirs = THEIRS.get(sym)
    if not theirs or not os.path.isdir(theirs):
        print("[T-470] для %s нет каталога чужой ленты" % sym)
        return 2
    cpath = out_path(sym, "census.json")
    if a.census or not os.path.exists(cpath):
        cen = census(sym, OURS, theirs)
        io.open(cpath, "w", encoding="utf-8").write(json.dumps(cen, ensure_ascii=False, indent=1))
        print("перепись: %s" % cpath)
        if a.census:
            return 0
    cen = json.load(io.open(cpath, encoding="utf-8"))
    pd = pads(cen)
    print("[T-470] %s надбавки: медиана %.4f, среднее %.4f пипса" % (sym, pd["median"], pd["mean"]), flush=True)
    # each arm is saved the moment it is done and reused on a re-run: on 28.09 the foreign arm
    # failed on a missing pip_sizes.json AFTER three arms of ours had run, and all three were lost.
    # The foreign arm - the one that can fail on the cache - goes first.
    specs = [("чужая лента", theirs, None),
             ("наша лента", OURS, None),
             ("наша+спред(мед)", OURS, {"spread_pad_pips": pd["median"]}),
             ("наша+спред(сред)", OURS, {"spread_pad_pips": pd["mean"]})]
    part = os.path.join(ROOT, "logs", "t470_%s_arms.json" % sym)
    done = json.load(io.open(part, encoding="utf-8")) if os.path.exists(part) else {}
    for name, cache, patch in specs:
        if name in done and done[name].get("patch") == patch:
            print("[T-470] %s рука %s: взята готовой из %s" % (sym, name, part), flush=True)
            continue
        done[name] = json.loads(json.dumps(dict(one_arm(sym, name, cache, patch), patch=patch), default=_jsonable))
        io.open(part, "w", encoding="utf-8").write(json.dumps(done, ensure_ascii=False))
    arms = [done[n] for n in ("наша лента", "наша+спред(мед)", "наша+спред(сред)", "чужая лента")]
    text = render(sym, arms, cen, pd)
    io.open(out_path(sym, "txt"), "w", encoding="utf-8").write(text)
    # the report keeps the NUMBERS, not the curves: hourly_curves and sub_periods made the first
    # USDJPY report 24 MB (28.09); the full arms stay in logs/t470_<SYM>_arms.json
    light = [dict({k: v for k, v in x.items() if k != "cycles"},
                  metrics={k: v for k, v in (x.get("metrics") or {}).items() if k not in HEAVY})
             for x in arms]
    io.open(out_path(sym, "json"), "w", encoding="utf-8").write(json.dumps(
        {"symbol": sym, "pads": pd, "arms": light}, ensure_ascii=False, indent=1, default=str))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
