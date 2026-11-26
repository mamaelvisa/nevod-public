# -*- coding: utf-8 -*-
"""T71: the capital floor of a ladder arm - income judged ON ITS OWN FLOOR.

WHY. T64 showed that raising max_open_orders from 15 to 40 turns the
18-quarter gold census from -37 344 into +14 919, worst quarter -43 350 ->
-16 656, hangs 3 -> 1. But levels_40 carries 3.14 of ladder volume against
base's 1.11, so it is a bigger machine and a bigger machine needs a bigger
deposit. Comparing the two at a shared $1M answers "which earns more with
capital to spare"; the T38 line insists on the other question - income per
dollar of the floor each one actually requires. That is what flipped the
leg ranking on 2026-08-11 (EURCAD 4.50%/mo on a 2 616 floor against
GBPJPY's 3.11%).

THE BUG THIS SCRIPT WAS BORN FROM. run_one_trial returns hourly_curves as
a TOP-LEVEL key of its result, beside `metrics` - not inside it. Four
scripts (quarter_census, ladder_ab, config_ab, offset_fleet) read
`metrics["hourly_curves"]`, got nothing, and wrote worst_floating = 0.0
into every row. A silent zero that reads as "no drawdown at all" - the
exact class this lab keeps re-learning. Everything those files say about
floating is void; everything they say about P&L is fine.

JOINT CURVE, CONSERVATIVELY. The floor is a property of the ACCOUNT, so
the two sides are summed hour by hour. Summing per-hour MINIMA is deeper
than the true per-hour minimum of the sum (the sides need not bottom in the
same hour), so the floor comes out on the safe side - stated, not hidden.

    python -X utf8 scripts/floor_ab.py run_catalog/T42_XAUUSD_1M/fold7_IS \\
        73730c78 XAUUSD --workers 2 \\
        --arms "base=max_open_orders_base_buy:15,max_open_orders_base_sell:15" \\
               "levels40=max_open_orders_base_buy:40,max_open_orders_base_sell:40"
"""
from __future__ import annotations

import argparse
import json
import os
import statistics as st
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def joint_curve(hourly: dict) -> tuple[list, list]:
    """(floating series, margin series) for the ACCOUNT, hour by hour."""
    sides = [v for v in (hourly or {}).values() if v]
    if not sides:
        return [], []
    n = max(len(s.get("floating_min") or []) for s in sides)
    fl, mg = [], []
    for h in range(n):
        f = 0.0
        m = 0.0
        seen = False
        for s in sides:
            fmin = (s.get("floating_min") or [])
            mcl = (s.get("margin_close") or [])
            if h < len(fmin) and fmin[h] is not None:
                f += float(fmin[h]); seen = True
            if h < len(mcl) and mcl[h] is not None:
                m += float(mcl[h])
        if seen:
            fl.append(f); mg.append(m)
    return fl, mg


def _one(job):
    cfg_dict, symbol, a, b, deposit, arm, require_cache = job
    t0 = time.time()
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        cfg = dict(cfg_dict)
        cfg.update(arm["overrides"])
        res = run_one_trial(cfg, symbol, datetime.fromisoformat(a),
                            datetime.fromisoformat(b),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            reference_deposit=deposit,
                            require_cache=require_cache)
        m = res.get("metrics", res)
        # HERE, not in metrics - see the module docstring
        fl, mg = joint_curve(res.get("hourly_curves"))
        return {"arm": arm["name"], "window": [a, b],
                "net_profit": round(float(m.get("net_profit") or 0.0), 2),
                "net_profit_liquidation": round(float(m.get("net_profit_liquidation") or 0.0), 2),
                "hang": round(float((m.get("net_profit_liquidation") or 0.0)
                                    - (m.get("net_profit") or 0.0)), 2),
                "worst_floating": round(min(fl), 2) if fl else None,
                "margin_peak": round(max(mg), 2) if mg else None,
                "curve_hours": len(fl),
                # stop_out lives at the PAYLOAD level and one more dict down,
                # under "outcome" - NOT in metrics. `m.get("stop_out")` was
                # always None here, so this column read False on every run,
                # including a blown account. Measured 2026-08-14 against a
                # real payload: metrics has no such key at all. Same class as
                # hourly_curves (fixed 13.08) and cycles (found 14.08).
                "stopped_out": bool(((res.get("stop_out") or {}).get("outcome")
                                     or {}).get("stopped_out")),
                "seconds": round(time.time() - t0, 1), "error": None}
    except Exception as e:                                  # noqa: BLE001
        return {"arm": arm["name"], "window": [a, b],
                "error": f"{type(e).__name__}: {str(e)[:200]}",
                "seconds": round(time.time() - t0, 1)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("catalog_dir", nargs="?")
    ap.add_argument("run_id", nargs="?")
    ap.add_argument("symbol", nargs="?")
    ap.add_argument("--report-only", metavar="DIR", default=None,
                    help="перерисовать отчёт и floor.json по уже посчитанному "
                         "runs.json, ничего не считая (секунды). Символ взять "
                         "из --symbol-arg или из позиционного symbol.")
    ap.add_argument("--symbol-arg", default=None,
                    help="символ для --report-only, если позиционный не задан")
    ap.add_argument("--primary-arm", default="base",
                    help="плечо, чей пол ворота считают полом символа "
                         "(по умолчанию 'base' - конфиг как есть)")
    ap.add_argument("--deposit", type=float, default=1000000.0)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--arms", nargs="+")
    ap.add_argument("--reserve-rule", default="so50")
    ap.add_argument("--census", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--require-cache", action="store_true",
                    help="кэш-онли: промах кэша - громкий отказ, а не поход в "
                         "MT5. ОБЯЗАТЕЛЕН на Linux/FARMNODE: ветку загрузки в "
                         "run_one_trial выбирает именно этот параметр, а не "
                         "наличие данных, поэтому без него прогон падает на "
                         "import MetaTrader5 даже при полном кэше.")
    a = ap.parse_args()

    if a.report_only:
        # Re-render only. No engine import, no pool, no cache - so it is
        # also the mini-run for any change to report(): the numbers can
        # only come out right if the changed path fired.
        out_dir = a.report_only
        state_path = os.path.join(out_dir, "runs.json")
        rows = json.load(open(state_path, encoding="utf-8"))
        sym = a.symbol or a.symbol_arg or ""
        rid = a.run_id or os.path.basename(out_dir.rstrip("/\\")).split("_")[-1]
        report(rows, out_dir, a.reserve_rule, a.deposit, symbol=sym,
               run_id=rid, primary_arm=a.primary_arm)
        return 0

    if not (a.catalog_dir and a.run_id and a.symbol and a.arms):
        ap.error("нужны catalog_dir, run_id, symbol и --arms "
                 "(или --report-only DIR)")

    from config_ab import parse_arm
    from hang_side import load_config
    cfg_dict = load_config(a.catalog_dir, a.run_id)

    census = a.census or os.path.join(
        ROOT, "run_catalog", f"T4B_QUARTER_CENSUS_{a.run_id}", "quarters.json")
    rows_c = json.load(open(census, encoding="utf-8"))["rows"]
    wins = [tuple(r["window"]) for r in rows_c if r.get("error") is None]

    arms = [parse_arm(s) for s in a.arms]
    out_dir = a.out or os.path.join(ROOT, "run_catalog", f"T71_FLOOR_AB_{a.run_id}")
    os.makedirs(out_dir, exist_ok=True)
    state_path = os.path.join(out_dir, "runs.json")
    done = {}
    if os.path.exists(state_path):
        for r in json.load(open(state_path, encoding="utf-8")):
            done[(r["arm"], tuple(r["window"]))] = r

    jobs = [(cfg_dict, a.symbol, w[0], w[1], a.deposit, arm, a.require_cache)
            for arm in arms for w in wins if (arm["name"], w) not in done]
    print(f"плеч {len(arms)}, кварталов {len(wins)}, к счёту {len(jobs)} "
          f"(готово {len(done)})", flush=True)

    import concurrent.futures as cf
    rows = list(done.values())
    with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
        for i, res in enumerate(ex.map(_one, jobs), 1):
            rows.append(res)
            json.dump(rows, open(state_path, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            if res.get("error"):
                print(f"  {res['arm']:10s} {res['window'][0]}: ОШИБКА {res['error']} "
                      f"[{i}/{len(jobs)}]", flush=True)
            else:
                print(f"  {res['arm']:10s} {res['window'][0]}: "
                      f"net_liq {res['net_profit_liquidation']:>10,.0f} | "
                      f"плавающая {res['worst_floating'] or 0:>10,.0f} | "
                      f"маржа {res['margin_peak'] or 0:>8,.0f} | "
                      f"{res['seconds']:.0f} с [{i}/{len(jobs)}]", flush=True)
    report(rows, out_dir, a.reserve_rule, a.deposit, symbol=a.symbol,
           run_id=a.run_id, primary_arm=a.primary_arm)
    return 0


def report(rows: list, out_dir: str, reserve_rule: str, deposit: float,
           symbol: str = "", run_id: str = "", primary_arm: str = "base"
           ) -> dict:
    """Two questions, two samples, both named out loud (T-024).

    THE FLOOR of an arm is estimated on THAT ARM'S OWN maximal sample -
    every quarter it actually ran. THE COMPARISON of arms (sum, income per
    dollar of floor) still needs the windows common to all arms, or the
    arms are being compared over different histories.

    Mixing the two is what this function used to do, and it is the T-024
    disease in miniature: on 2026-08-15 the file held a third arm (c25)
    that had only 15 of the 18 quarters, and the intersection quietly took
    the worst quarter (2026-01, floating -97 702) away from base and
    levels40 too - base 122 799 would have re-rendered as 94 926 and
    levels40 286 952 as 23 730, a factor of 12, with nothing in the output
    to hint that the sample had changed under it.

    Returns the floor.json payload it writes (the launch gate reads it).
    """
    from capital_floor import floor_from_windows, window_coverage
    by = {}
    for r in rows:
        if r.get("error") is None:
            by.setdefault(r["arm"], []).append(r)
    common = None
    for rs in by.values():
        w = {tuple(r["window"]) for r in rs}
        common = w if common is None else (common & w)
    common = common or set()
    cov_common, gaps_common = window_coverage(common)
    cov_txt = (f"{cov_common[0]}..{cov_common[1]}" if cov_common else "нет")

    lines = ["", f"Т71: ДОХОД НА СВОЁМ ПОЛУ (правило резерва {reserve_rule})",
             f"ВЫБОРКА СРАВНЕНИЯ: {len(common)} общих кварталов, охват "
             f"{cov_txt}"
             + (f", разрывов {gaps_common}" if gaps_common else ""),
             "ПОЛ каждого плеча считается по ЕГО СОБСТВЕННОЙ полной выборке "
             "(колонки n / охват),",
             "иначе неполное третье плечо укорачивает выборку остальных.",
             "",
             "Каждая строка целиком про СВОЮ выборку: сумма, худший квартал и "
             "пол считаны",
             "по одним и тем же n кварталам, поэтому доход/пол самосогласован.",
             "",
             "плечо        сумма      худший   худшая плав.  пик маржи      "
             "ПОЛ   доход/пол   n            охват"]
    floors = []
    for arm in sorted(by):
        rs_all = by[arm]
        rs = [r for r in rs_all if tuple(r["window"]) in common]
        nl_own = [r["net_profit_liquidation"] for r in rs_all]
        nl = [r["net_profit_liquidation"] for r in rs]
        try:
            est = floor_from_windows(rs_all, reserve_rule=reserve_rule)
        except ValueError:
            lines.append(f"{arm:12s} {sum(nl_own):>9,.0f} "
                         f"{min(nl_own) if nl_own else 0:>11,.0f}  КРИВЫХ НЕТ")
            continue
        floor = est.floor
        per = (sum(nl_own) / floor) if floor else float("nan")
        cov = est.coverage or ["?", "?"]
        lines.append(
            f"{arm:12s} {sum(nl_own):>9,.0f} "
            f"{min(nl_own) if nl_own else 0:>11,.0f} "
            f"{est.fmin:>13,.0f} {est.margin_peak:>10,.0f} {floor:>9,.0f} "
            f"{per:>10.2f} {est.n_obs:>3d}  {cov[0]}..{cov[1]}"
            + (f" (разрывов {est.gaps})" if est.gaps else ""))
        rec = est.as_dict()
        rec.update({"arm": arm, "symbol": symbol.upper(), "run_id": run_id,
                    "deposit": deposit,
                    "sample": est.sample_text(),
                    "sum_net_liq_own": sum(nl_own),
                    "sum_net_liq_common": sum(nl),
                    "n_common": len(rs)})
        floors.append(rec)
    lines += ["",
              f"СРАВНЕНИЕ ПЛЕЧ НА ОБЩИХ {len(common)} КВАРТАЛАХ (только "
              f"суммы; полы выше - на своих выборках):"]
    for rec in floors:
        lines.append(f"  {rec['arm']:12s} сумма {rec['sum_net_liq_common']:>11,.0f} $ "
                     f"по {rec['n_common']} общим кварталам")
    lines += ["",
              "ПОЛ = (|худшая плавающая| + доля пика маржи) x 1.25, правило so50",
              "(решение оператора 11.08). Кривая счёта собрана СУММОЙ почасовых",
              "минимумов двух сторон - это глубже истинного минимума суммы, то",
              "есть пол оценён в безопасную сторону.",
              "",
              "ВЫБОРКА ПОД КАЖДОЙ ОЦЕНКОЙ (Т-024):"]
    for rec in floors:
        lines.append(f"  {rec['arm']:12s} пол {rec['floor']:>11,.0f} $ "
                     f"{rec['sample']}")
    lines += ["",
              "ОГОВОРКА Т38, в силе и здесь: худшая точка ОДНОГО реализованного",
              "пути недооценивает хвост. Это оценка снизу, не гарантия.",
              "Число без выборки рядом - не оценка: пол по 18 кварталам и пол по",
              "8 фолдам это РАЗНЫЕ утверждения, и на глаз они неразличимы."]
    text = "\n".join(lines)
    print(text, flush=True)
    with open(os.path.join(out_dir, "report.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")

    payload = {"symbol": symbol.upper(), "run_id": run_id,
               "reserve_rule": reserve_rule, "deposit": deposit,
               "primary_arm": primary_arm, "obs_kind": "кварталам",
               "source": "scripts/floor_ab.py", "floors": floors}
    if symbol:
        # Only a payload that names its symbol is usable by the gate; an
        # anonymous floor.json would be silently ignored, which is worse
        # than absent (see FLOOR_SAMPLE_FILE in capital_floor.py).
        with open(os.path.join(out_dir, "floor.json"), "w",
                  encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        print(f"[written] {os.path.join(out_dir, 'floor.json')}", flush=True)
    else:
        print("[floor.json НЕ записан] символ не задан (--symbol) - ворота "
              "такую выборку не увидят", flush=True)
    return payload


if __name__ == "__main__":
    raise SystemExit(main())
