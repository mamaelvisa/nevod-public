# -*- coding: utf-8 -*-
"""T-465: the champions' passports in ONE world - shared account and per-deal conversion.

WHY (core-digger 27.09, docs/reports/T465_mechanism.txt). The registry mixes two money worlds:
without --interleaved the worker converts a non-USD profit at the rate of the window's first
tick, with --interleaved at the rate of the day the symbol spec was fetched - EURCAD 22098.86
against 19279.72 on one tape, and the live broker converts every deal at its own rate, which
neither path does. Operator 27.09: mini-run first, then the 21 passports.

WHICH CONVERSION, AND WHY NOT THE PER-TICK ONE (27.09 evening). The first mini-run used
--conversion-mode portfolio, the per-tick ConversionFeed through run_portfolio: it held 18.9 GB and
was cut by the 3-hour job ceiling on ONE leg (farm result: "timeout after 10800s"). That path is the
portfolio engine T-278 priced at 3796 s for two legs on ONE month - about a day per leg here. The
passports run --conversion-mode fast instead (supervisor_worker.py:788, core #108 UPDATE 27): the
same interleaved trade path, every CLOSED cycle revalued at its own close-time rate, liquidation
marks scaled by the day's rate (:874). That is what the broker does per deal, and it is the
core-digger's off-line revaluation (20782.32 on EURCAD with the flag) done inside the worker.

    python -X utf8 scripts/t465_one_world.py --mini     # EURCAD only, on the farm
    python -X utf8 scripts/t465_one_world.py --run      # every leg of the registry
    python -X utf8 scripts/t465_one_world.py --report   # new world against the T-463 passport world
    python -X utf8 scripts/t465_one_world.py --self-test

JUDGED MINI-RUN. On EURCAD the new income must differ from BOTH fixed-rate numbers (22098.86
window-start rate, 19279.72 spec rate); the core-digger's off-line revaluation at close-time
rates put it near 20.8 thousand. A copy of either fixed-rate number means the conversion path
did not fire.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CATALOG = os.path.join(ROOT, "run_catalog", "T465_ONE_WORLD")
OLD = os.path.join(ROOT, "run_catalog", "T463_WORST_CASE")     # passport world, no flag, p000
IL = os.path.join(ROOT, "run_catalog", "T465_INTERLEAVED")      # shared account, static spec-date rate
WORLD_FLAGS = ["--interleaved", "--conversion-mode", "fast"]
#: memory per worker, MB. Measured 27.09 on the first EURCAD mini-run: the PORTFOLIO conversion
#: path held 18.9 GB RSS after an hour (the separate-sides passport worker holds about 8.6 GB). The
#: fast path is not measured yet, so the declaration stays at the measured ceiling until the fast
#: mini-run has shown its own; the pool learns the real one per study family (T-471).
MEM_FLOOR_MB = 20000
SLOTS = 9
EURCAD_FIXED = (22098.86, 19279.72)
#: (closed cycles, liquidation, floor) of the EURCAD champion on the fast path.
#: OLD - the fast path BEFORE the core fix (27.09 farm card): the whole cycle revalued at its close
#: rate, swap converted twice, the open tail at its opening rate, the floor's floating static.
#: FIXED - core commit 5c0d9203 (T-465): every deal at its own rate, costs rounded after the
#: conversion as the broker books them (T-108), floor and hourly curves at per-tick rates; the
#: agent's local run of the fixed code. The probe's broker model (docs/reports/T465_broker_probe.txt:
#: 20894.94 / 20098.08 / 5761.49) rounded commission BEFORE converting; rebuilt with the broker's
#: order it gives the FIXED numbers to 1e-13 per cycle. The farm mini-run must reproduce FIXED to
#: the cent - OLD means the farm still runs the code from before the fix.
EURCAD_OLD_FAST = (20782.32, 19990.38, 5756.36)
EURCAD_FIXED_FAST = (20899.95, 20103.09, 5760.91)
EURCAD_STATIC_IL_FLOOR = 5703.16
CENT = 0.011
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T465_one_world.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T465_one_world.json")


def flags() -> list:
    import t463_worst_case as W
    f = [x for x in W.passport_flags()]
    return f + [x for x in WORLD_FLAGS if x not in f]


def jobs_for(legs) -> dict:
    import t463_worst_case as W
    jobs = {}
    for sym in legs:
        card, _e = W.champion_card(sym)
        cfg = {k: v for k, v in (card.get("config") or {}).items() if k != "symbol"}
        cfg["spread_pad_pips"] = 0.0                  # the passport world of T-463 (p000)
        jobs["%s__champion__oneworld" % sym] = (sym, cfg)
    return jobs


def dispatch(legs, slots: int = SLOTS) -> int:
    import t463_worst_case as W
    from python_bridge.study import dispatch_multi_symbol, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    jobs = jobs_for(legs)
    syms = sorted({s for s, _c in jobs.values()})
    disk = W.farm_disk(syms, [])
    print("[t465] диск фермы: останется %s ГБ, ok %s" % (disk["left_gb"], disk["ok"]), flush=True)
    if not disk["ok"]:
        return 1
    # a family of its own per dispatch: the pool learns memory ceilings per study family (T-471)
    study = "t465_oneworld_%d" % (int(time.time()) % 1000000)
    res, fail = dispatch_multi_symbol(
        study, jobs, W.DATE_FROM, W.DATE_TO, flags(), CATALOG, remote_max_workers=slots,
        mem_per_worker_mb=max([MEM_FLOOR_MB] + [mem_per_worker_for(s, W.DATE_FROM, W.DATE_TO) for s in syms]),
        job_timeout=10800, allow_local_fallback=False)
    return study_exit(study, res, fail)


def card_row(path: str) -> dict:
    from python_bridge.catalog import cardfile
    pl = cardfile.read_json(path).get("payload") or {}
    m = pl.get("metrics") or {}
    so = ((pl.get("stop_out") or {}).get("outcome") or {}).get("stopped_out")
    return {"income": m.get("net_profit_liquidation"), "closed": m.get("net_profit"),
            "floor": abs(m.get("equity_max_drawdown") or 0.0),
            "trades": m.get("trades"), "stopped_out": bool(so), "ticks": pl.get("tick_count")}


def collect() -> list:
    import glob
    rows = []
    for p in sorted(glob.glob(os.path.join(CATALOG, "*__champion__oneworld*.json*"))):
        sym = os.path.basename(p).split("__")[0]
        old = glob.glob(os.path.join(OLD, "%s__champion__p000.json*" % sym))
        il = glob.glob(os.path.join(IL, "%s__champion__p000__il.json*" % sym))
        new = card_row(p)
        rows.append({"symbol": sym, "new": new, "old": card_row(old[0]) if old else None,
                     "il": card_row(il[0]) if il else None})
    return rows


def _ratio(x):
    return None if not x or x.get("income") is None or not x.get("floor") else x["income"] / x["floor"]


def _ranks(v):
    """Ordinal places (0 = smallest) for the PLACE columns of the tables; ties are broken by index, which is fine for a place and
    wrong for a correlation - spearman() below does not use it."""
    order = sorted(range(len(v)), key=lambda i: v[i])  # rank:ok - places in a table of the SAME legs, nothing is selected
    r = [0] * len(v)
    for k, i in enumerate(order):
        r[i] = k
    return r


def spearman(a, b) -> float:
    """rho between two worlds of the SAME legs (nothing is selected). One implementation for the repository: rank_signal's, with
    AVERAGE ranks. The copy that lived here broke ties by index order (the same order in both vectors) and manufactured a
    correlation out of ties: found 29.09 in T-409, where fatality is exactly zero on most points of the shallow depths."""
    import rank_signal as RS
    return RS.spearman(a, b)


def worlds_block(rows: list) -> list:
    """Income over floor in three worlds and whether the ORDER of legs survives the move.

    table:ok - two measurement worlds of the same 21 legs, not a lever verdict: nothing is
    won or lost here, the question is whether the registry's order changes with the money."""
    ok = [r for r in rows if _ratio(r["new"]) is not None and _ratio(r.get("old")) is not None]
    if len(ok) < 3:
        return []
    L = ["", "ДОХОД НА ПОЛ В ТРЁХ МИРАХ: раздельные стороны и курс начала окна (стар.) / общий счёт и",
         "курс спецификации (общ.) / общий счёт и курс каждой сделки (нов.); место - по убыванию в своём мире",
         "  %-8s %-6s %6s %6s %6s   %-12s %20s" % ("нога", "валюта", "стар.", "общ.", "нов.", "место",
                                                   "сделок стар./общ./нов.")]
    old_r = [_ratio(r["old"]) for r in ok]
    new_r = [_ratio(r["new"]) for r in ok]
    place_old = {r["symbol"]: len(ok) - k for r, k in zip(ok, _ranks(old_r))}
    place_new = {r["symbol"]: len(ok) - k for r, k in zip(ok, _ranks(new_r))}
    for r in sorted(ok, key=lambda x: place_new[x["symbol"]]):  # rank:ok - display order only
        il = _ratio(r.get("il"))
        L.append("  %-8s %-6s %6.2f %6s %6.2f   %2d -> %-2d %s %6s/%s/%-6s" % (
            r["symbol"], r["symbol"][3:], _ratio(r["old"]), "-" if il is None else "%.2f" % il, _ratio(r["new"]),
            place_old[r["symbol"]], place_new[r["symbol"]],
            "  " if abs(place_old[r["symbol"]] - place_new[r["symbol"]]) < 3 else " *",
            r["old"]["trades"], "-" if not r.get("il") else r["il"]["trades"], r["new"]["trades"]))
    rho = spearman(old_r, new_r)
    moved = sorted(r["symbol"] for r in ok if abs(place_old[r["symbol"]] - place_new[r["symbol"]]) >= 3)
    L.append("ПОРЯДОК НОГ МЕЖДУ МИРАМИ: rho %.3f по %d ногам; на 3 места и больше сдвинулись: %s"
             % (rho, len(ok), ", ".join(moved) or "никто"))
    cur = {}
    for r in ok:
        cur.setdefault(r["symbol"][3:], []).append(100.0 * (r["new"]["income"] - r["old"]["income"]) / abs(r["old"]["income"]))
    L.append("СДВИГ ДОХОДА ПО ВАЛЮТЕ ПРИБЫЛИ (медиана, %): " + "; ".join(
        "%s %+.1f (%d)" % (c, sorted(v)[len(v) // 2], len(v)) for c, v in sorted(cur.items())))
    return L


def judge_mini(rows: list) -> list:
    out = []
    r = next((x for x in rows if x["symbol"] == "EURCAD"), None)
    if not r or r["new"]["income"] is None:
        return ["МИНИ-ПРОГОН: карточки EURCAD нет"]
    inc = r["new"]["income"]
    same = [v for v in EURCAD_FIXED if abs(inc - v) < 0.01]
    out.append("МИНИ-ПРОГОН EURCAD: доход %.2f, пол %.2f, сделок %s, тиков %s" % (
        inc, r["new"]["floor"], r["new"]["trades"], r["new"]["ticks"]))
    out.append("  фиксированные курсы (ликвидация): 22098.86 (начало окна), 19279.72 (дата спецификации)")
    closed = r["new"].get("closed")
    got = (closed, inc, r["new"]["floor"])
    out.append("  закрытые / ликвидация / пол: %s против исправленного ядра %.2f / %.2f / %.2f"
               % ((" / ".join("-" if v is None else "%.2f" % v for v in got),) + EURCAD_FIXED_FAST))

    def near(a, b):
        return all(x is not None and abs(x - y) <= CENT for x, y in zip(a, b))
    if same:
        verdict = "НЕ СРАБОТАЛ - число совпало с фиксированным курсом"
    elif near(got, EURCAD_OLD_FAST):
        verdict = "НЕ СРАБОТАЛ - ферма считает кодом ДО починки ядра (5c0d9203 не доехал)"
    elif near(got, EURCAD_FIXED_FAST):
        verdict = "СРАБОТАЛ - ферма повторила исправленное ядро до цента"
    else:
        verdict = "ДАЛ НЕОЖИДАННОЕ ЧИСЛО - ни старое ядро, ни исправленное"
    out.append("  ПУТЬ ПЕРЕСЧЁТА %s" % verdict)
    return out


def render(rows: list) -> list:
    from provenance import stamp
    L = ["T-465: ПАСПОРТА ЧЕМПИОНОВ В ОДНОМ МИРЕ - ОБЩИЙ СЧЁТ И ПЕРЕСЧЁТ ПО КУРСУ КАЖДОЙ СДЕЛКИ",
         stamp(profile="robo, флаги паспортов T-215 + %s" % " ".join(WORLD_FLAGS), window="2022-06-01..2026-07-15",
               units={"деньги": "USD", "надбавка": "0.0 (мир паспорта T-463)"},
               source="run_catalog/T465_ONE_WORLD против run_catalog/T463_WORST_CASE/*__champion__p000"),
         "", "  %-8s %11s %11s %7s   %9s %9s %7s   %6s %6s" % (
             "нога", "доход нов.", "доход стар.", "d, %", "пол нов.", "пол стар.", "d, %", "сделок", "было")]
    for r in rows:
        n, o = r["new"], r["old"] or {}
        def pct(a, b):
            return "-" if a is None or not b else "%+.1f" % (100.0 * (a - b) / abs(b))
        L.append("  %-8s %11s %11s %7s   %9.0f %9s %7s   %6s %6s%s" % (
            r["symbol"], "-" if n["income"] is None else "%.0f" % n["income"],
            "-" if o.get("income") is None else "%.0f" % o["income"], pct(n["income"], o.get("income")),
            n["floor"], "-" if o.get("floor") is None else "%.0f" % o["floor"], pct(n["floor"], o.get("floor")),
            n["trades"], o.get("trades"), "  СТОП-АУТ" if n["stopped_out"] else ""))
    L += ["", "ЧИТАТЬ ТАК: старый мир - паспорт T-463 без флага (курс первого тика окна), новый - общий",
          "счёт (--interleaved) и переоценка каждого закрытого цикла по курсу его закрытия (режим fast).",
          "Доход и пол сдвигаются вместе, если сдвиг - только курс; разный сдвиг дохода и пола значит,",
          "что поменялся и путь сделок."]
    return L


def self_test() -> int:
    f = flags()
    assert "--interleaved" in f and f[f.index("--conversion-mode") + 1] == "fast", f
    rows = [{"symbol": "EURCAD", "new": {"income": 20103.09, "closed": 20899.95, "floor": 5760.91,
                                         "trades": 5728, "ticks": 1, "stopped_out": False},
             "old": {"income": 22098.86, "floor": 6183.28, "trades": 5721}}]
    assert "ПУТЬ ПЕРЕСЧЁТА СРАБОТАЛ" in judge_mini(rows)[-1], judge_mini(rows)
    rows[0]["new"].update(income=19990.38, closed=20782.32, floor=5756.36)     # the farm before the fix
    assert "ДО починки" in judge_mini(rows)[-1] and "ПЕРЕСЧЁТА СРАБОТАЛ" not in judge_mini(rows)[-1]
    rows[0]["new"]["income"] = 19279.72
    assert "фиксированным курсом" in judge_mini(rows)[-1]
    rows[0]["new"].update(income=20103.09, closed=20899.95, floor=5770.00)     # floor off by 9
    assert "НЕОЖИДАННОЕ" in judge_mini(rows)[-1]
    rows[0]["new"].update(income=20790.0, closed=20782.32, floor=5756.36)
    assert any("-5.9" in ln or "-5.8" in ln for ln in render([dict(rows[0], new=dict(rows[0]["new"], income=20790.0))]))
    assert abs(spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1.0) < 1e-12
    assert abs(spearman([1, 2, 3, 4], [4, 3, 2, 1]) + 1.0) < 1e-12
    legs = [{"symbol": s, "old": {"income": i, "floor": 100.0, "trades": 5}, "il": None,
             "new": {"income": j, "floor": 100.0, "trades": 5}}
            for s, i, j in (("EURCAD", 300.0, 270.0), ("NZDCHF", 200.0, 220.0), ("EURUSD", 100.0, 100.0))]
    wb = "\n".join(worlds_block(legs))
    assert "rho 1.000" in wb and "CAD -10.0 (1)" in wb and "CHF +10.0 (1)" in wb and "USD +0.0 (1)" in wb, wb
    print("t465_one_world self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--slots", type=int, default=SLOTS)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        rc = dispatch(["EURCAD"], slots=2)
        print("\n".join(judge_mini(collect())))
        return rc
    if a.run:
        import t463_worst_case as W
        return dispatch(list(W.all_legs()), slots=a.slots)
    if a.report:
        rows = collect()
        lines = render(rows) + worlds_block(rows) + [""] + judge_mini(rows)
        io.open(OUT_TXT, "w", encoding="utf-8").write("\n".join(lines) + "\n")
        io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))
        print("\n".join(lines))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
