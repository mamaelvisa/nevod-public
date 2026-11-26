# -*- coding: utf-8 -*-
"""T-688: ZERO-ENGINE MUTUAL-AID LEDGER - the shallow-knee profit pool vs the deep-knee rescue
demand, read from the cycles that ALREADY exist (the T-687 twin documents + the 504 stage-3 farm
documents). No runs.

WHY (the operator 25.11): how much do the small knees earn over T trading days; can the bots
subsidize closing the painful knees; how much must be sacrificed to live calmly. Every stored
cycle carries levels and profit: the income pool = the positive profits of shallow knees
(levels < N); the rescue demand = the negative profits of deep knees (levels >= N) realized at
their close - exactly the amount a fund would have had to pay. The smallest share p of the pool
that keeps the fund non-negative over every rolling T-day window is the price of calm.

    python -X utf8 scripts/t688_mutual_aid.py --write docs/reports/T688_mutual_aid.txt
    python -X utf8 scripts/t688_mutual_aid.py --self-test
"""
# table:ok - a ledger over stored cycles (no arms, no selection, the pools are sums not verdicts)
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t687_interim_table as IT  # noqa: E402  (the rerun-aware twin reader)

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
N_VALUES = (4, 6, 8)
T_VALUES = (5, 10, 20, 30)
S3_POOL = os.path.join(ROOT, "logs", "t614_farm_pool", "s3")


def events_of(path: str, n: int) -> tuple[list, list]:
    """(shallow_profits, deep_demands): (epoch_seconds, money) pairs of the stored cycles."""
    doc = json.load(gzip.open(path, "rt", encoding="utf-8"))
    raw = doc.get("cycles_raw") or []
    shallow, deep = [], []
    for c in raw:
        if not isinstance(c, dict):
            continue
        lv = c.get("levels")
        prof = c.get("profit")
        ts = c.get("close_time")
        if lv is None or prof is None or ts is None:
            continue
        try:
            import datetime as _dt
            epoch = int(_dt.datetime.fromisoformat(str(ts)[:19]).timestamp())
            p = float(prof)
        except Exception:               # noqa: BLE001
            continue
        if int(lv) < n and p > 0:
            shallow.append((epoch, p))
        elif int(lv) >= n and p < 0:
            deep.append((epoch, -p))
    return shallow, deep


def windows(since: int, until: int, t: int) -> list[int]:
    """The window starts every T days from since to until (the rolling grid)."""
    return list(range(since, until + 1, t * 86400))


def ledger(shallow: list, deep: list, t: int, p: float) -> dict:
    """The fund over the rolling windows: balance = p x pool - demand per window. p_min is the
    no-carryover per-window need; p_carry is the share under CARRYOVER (the fund keeps its
    surplus): the smallest p with the cumulative path never negative."""
    import collections
    pool = collections.defaultdict(float)
    demand = collections.defaultdict(float)
    lo = min((e for e, _ in shallow + deep), default=0)
    for e, v in shallow:
        pool[(e - lo) // (t * 86400)] += v
    for e, v in deep:
        demand[(e - lo) // (t * 86400)] += v
    keys = sorted(set(pool) | set(demand))
    # the fund path is CHRONOLOGICAL (the reader 25.11: sorting by the balance value would make
    # the drawdown column unreadable as a curve)
    cum = 0.0
    worst = 0.0
    for k in keys:
        cum += p * pool[k] - demand[k]
        worst = min(worst, cum)
    need = [demand[k] / pool[k] for k in keys if pool[k] > 0 and demand[k] > 0]
    bare = [k for k in keys if pool[k] <= 0 and demand[k] > 0]
    p_min = float("inf") if bare else (max(need) if need else 0.0)
    p_min = round(p_min, 3) if p_min != float("inf") else "inf"
    # carryover: p >= cum_demand(t) / cum_pool(t) for every t (where cum_pool > 0)
    cump, cumd = 0.0, 0.0
    ratios = []
    for k in keys:
        cump += pool[k]
        cumd += demand[k]
        if cump > 0:
            ratios.append(cumd / cump)
    p_carry = round(max(ratios) if ratios else 0.0, 3)
    return {"p_min": p_min, "p_carry": p_carry,
            "worst_drawdown": round(worst, 1), "n_windows": len(keys),
            "pool_sum": round(sum(pool.values()), 1), "demand_sum": round(sum(demand.values()), 1)}


def twin_doc(sym: str, era: str) -> str | None:
    d0, d1 = ERAS[era]
    p, _ = IT.doc_path(sym, d0, d1, "static")
    return p


def farm_docs(sym: str, era: str) -> list:
    d0, d1 = ERAS[era]
    prefix = f"{sym}_"
    out = []
    for name in os.listdir(S3_POOL):
        if name.startswith(prefix) and name.endswith(f"_{d0}_{d1}.farm.json.gz"):
            out.append(os.path.join(S3_POOL, name))
    return sorted(out)


def render() -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t688_mutual_aid.py; циклы уже лежащих документов (двойники "
         "logs/t485_hist/arms с rerun-правилом + фермовые документы logs/t614_farm_pool/s3); "
         "пул дохода = положительные прибыли мелких колен (levels < N) в момент их закрытия; "
         "спрос = модуль убытка глубоких (levels >= N) в момент закрытия; окна скользят с шагом "
         "T торговых дней; p_min = минимальная доля пула, при которой фонд не уходит в минус ни "
         "в одном окне; просадка - худший накопленный баланс при p = p_min.",
         "ГРАНИЦА КОРПУСА: события считаны по ЗАКРЫТИЯМ цикла, а не по моменту достижения колена "
         "N; глубокие корзины, висящие открытыми, в спрос не входят до своего закрытия - это "
         "нижняя оценка спроса; одна лента на эпоху."]
    for sym in LEGS:
        for era in ERAS:
            tpath = twin_doc(sym, era)
            if not tpath:
                continue
            for n in N_VALUES:
                sh, dp = events_of(tpath, n)
                for t in T_VALUES:
                    if not sh or not dp:
                        continue
                    r = ledger(sh, dp, t, 1.0)
                    L.append(f"{sym} {era} N={n} T={t}: p_min={r['p_min']} p_carry={r['p_carry']} "
                             f"просадка={r['worst_drawdown']:.0f} пул={r['pool_sum']:.0f} "
                             f"спрос={r['demand_sum']:.0f} окон={r['n_windows']}")
                vals = sorted(v for _, v in dp)
                if vals:
                    q = lambda f: vals[min(len(vals) - 1, int(f * len(vals)))]
                    L.append(f"{sym} {era} N={n} СПРОС: q50={q(0.5):.0f} q90={q(0.9):.0f} "
                             f"макс={vals[-1]:.0f} событий={len(vals)}")
    # the joint picture: the twin docs of all legs pooled over the same calendar
    for n in N_VALUES:
        for t in T_VALUES:
            sh_all, dp_all = [], []
            for sym in LEGS:
                for era in ERAS:
                    tpath = twin_doc(sym, era)
                    if tpath:
                        sh, dp = events_of(tpath, n)
                        sh_all += sh
                        dp_all += dp
            if sh_all and dp_all:
                r = ledger(sh_all, dp_all, t, 1.0)
                L.append(f"СОВМЕСТНО N={n} T={t}: p_min={r['p_min']} p_carry={r['p_carry']} "
                         f"просадка={r['worst_drawdown']:.0f} пул={r['pool_sum']:.0f} "
                         f"спрос={r['demand_sum']:.0f}")
    return "\n".join(L) + "\n"


def self_test() -> int:
    doc = {"cycles_raw": [
        {"levels": 2, "profit": 10.0, "close_time": "2020-01-01T00:00:00"},
        {"levels": 2, "profit": 10.0, "close_time": "2020-01-02T00:00:00"},
        {"levels": 8, "profit": -30.0, "close_time": "2020-01-03T00:00:00"},
    ]}
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".json.gz", delete=False) as fh:
        fh.write(gzip.compress(json.dumps(doc).encode("utf-8")))
        path = fh.name
    sh, dp = events_of(path, 4)
    os.remove(path)
    assert sh == [] or all(v > 0 for _, v in sh)
    assert sum(v for _, v in dp) == 30.0, dp
    r = ledger([(1, 10.0), (1, 10.0)], [(2, 30.0)], 1, 1.0)
    assert r["p_min"] == 1.5, r
    assert r["p_carry"] == 1.5, r
    r2 = ledger([(1, 10.0), (86401, 10.0), (172801, 10.0)], [(259201, 25.0)], 1, 1.0)
    assert abs(r2["p_carry"] - round(25.0 / 30.0, 3)) < 1e-9, r2   # the surplus carries across windows
    assert r2["p_min"] == "inf", r2       # a window with demand and no pool cannot self-fund
    print("самопроверка t688_mutual_aid: OK")
    return 0


def metrics_table() -> str:
    """The classic trade-report view per (leg, era) from the TWIN documents: cycles, net,
    gross profit/loss, profit factor, win rate, the worst hour, the pool/demand at N=6 and the
    carryover price of calm at N=6 T=30, plus the JOINT row."""
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t688_mutual_aid.py --metrics; двойники T-687 (rerun-правило); "
         "сделки = закрытые циклы (leg.cycles: [epoch, profit]); gross = сумма положительных / "
         "модуль суммы отрицательных прибылей; win% = доля положительных; пул = уровни < 6, "
         "спрос = модуль убытков уровней >= 6; p_carry при T=30 (перенос излишка)."]
    HDR = ("%-8s %-6s %7s %10s %10s %10s %8s %7s %10s %9s %9s %8s" %
           ("нога", "эпоха", "циклов", "чистый", "gross+", "gross-", "PF", "win%",
            "худш.час", "пул N6", "спрос N6", "p_carry"))
    L.append(HDR)
    rows = []
    for sym in LEGS:
        for era in ERAS:
            tpath = twin_doc(sym, era)
            if not tpath:
                continue
            doc = json.load(gzip.open(tpath, "rt", encoding="utf-8"))
            leg = doc.get("leg") or {}
            cycles = leg.get("cycles") or []
            vals = [v for _t, v in cycles]
            gp = sum(v for v in vals if v > 0)
            gl = -sum(v for v in vals if v < 0)
            wins = sum(1 for v in vals if v > 0)
            hours = leg.get("hours") or []
            worst = min((r[1] for r in hours if r[1] is not None), default=0.0)
            sh, dp = events_of(tpath, 6)
            r = ledger(sh, dp, 30, 1.0) if sh and dp else {"p_carry": 0.0, "pool_sum": 0.0,
                                                           "demand_sum": 0.0}
            pf = (gp / gl) if gl > 0 else float("inf")
            rows.append((sym, era, len(cycles), sum(vals), gp, gl, pf,
                         100.0 * wins / len(vals) if vals else 0.0, worst,
                         r["pool_sum"], r["demand_sum"], r["p_carry"]))
            L.append("%-8s %-6s %7d %10.0f %10.0f %10.0f %8.2f %7.1f %10.0f %9.0f %9.0f %8.3f"
                     % rows[-1])
    tot_cyc = sum(r[2] for r in rows)
    tot_net = sum(r[3] for r in rows)
    tot_gp = sum(r[4] for r in rows)
    tot_gl = sum(r[5] for r in rows)
    tot_pool = sum(r[9] for r in rows)
    tot_dem = sum(r[10] for r in rows)
    sh_all, dp_all = [], []
    for sym in LEGS:
        for era in ERAS:
            tpath = twin_doc(sym, era)
            if tpath:
                sh, dp = events_of(tpath, 6)
                sh_all += sh
                dp_all += dp
    jr = ledger(sh_all, dp_all, 30, 1.0)
    L.append("%-8s %-6s %7d %10.0f %10.0f %10.0f %8.2f %7.1f %10s %9.0f %9.0f %8.3f"
             % ("КОРЗИНА", "все", tot_cyc, tot_net, tot_gp, tot_gl,
                (tot_gp / tot_gl) if tot_gl else float("inf"),
                100.0 * tot_net / tot_cyc if tot_cyc else 0.0, "-",
                jr["pool_sum"], jr["demand_sum"], jr["p_carry"]))
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="T-688 mutual-aid ledger")
    ap.add_argument("--write", metavar="REPORT")
    ap.add_argument("--metrics", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.metrics:
        print(metrics_table())
        return 0
    text = render()
    print(text)
    if args.write:
        with open(args.write, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
