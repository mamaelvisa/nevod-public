# -*- coding: utf-8 -*-
"""WF selection-rule A/B (hypothesis 2026-07-28, «правило отбора финалистов»):
re-pick each finished WF fold's top-5 by PIT SCORE (smallest balance-curve
pits; profitability floor rf>=1) instead of raw recovery factor, run the
same OOS legs, and compare walk-forward efficiency against the stored
recF-picked legs in wf_state.json. IS campaigns are NOT recomputed - only
25 cheap OOS legs.

    python -X utf8 scripts/wf_reselect.py [--out-dir run_catalog/WF_EURUSD_KOPILKA]
        [--top 5] [--oos-workers 3]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)


def _log(msg: str) -> None:
    print(f"[reselect {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _card_for(catalog: str, run_id: str) -> str | None:
    return cardfile.find_card(catalog, f"*_{run_id}")


def _pit_candidates(catalog: str, floor_rf: float = 1.0) -> list[dict]:
    """rf from the SQL registry (cheap), then heavy payload only for the
    cards passing the profitability floor (cards are 5-7MB each - don't
    load 470 of them to rank 200).

    ROBUSTNESS METRIC (revised after the first run, 2026-07-28 23:24):
    pit_score turned out DEGENERATE on gated IS campaigns - the ADX gate
    prevents realized staircase dents, every candidate scored 0.0 and the
    "pit rule" collapsed into the recF ranking (a finding by itself). The
    live precursor of the OOS deaths is FLOATING depth: how deep this
    config's combined floating drawdown dived during IS (hourly_curves
    floating_min, both sides summed per hour - conservative). Configs
    that ride deep floating in-sample are the ones that hang baskets
    out-of-sample even when their IS pits are zero."""
    from python_bridge.catalog.store import RunCatalog
    from python_bridge.pit_profile import profile_cycles
    cat = RunCatalog(catalog)
    df = cat.query("SELECT run_id, MAX(recovery_factor) rf FROM test_runs "
                   "WHERE recovery_factor IS NOT NULL GROUP BY run_id")
    out = []
    for _, row in df.iterrows():
        rf = float(row["rf"])
        if rf < floor_rf:
            continue
        path = _card_for(catalog, str(row["run_id"]))
        if not path:
            continue
        try:
            doc = cardfile.read_json(path)
        except (OSError, json.JSONDecodeError):
            continue
        tr = (doc.get("test_runs") or [{}])[0]
        m = tr.get("metrics", tr) or {}
        cycles = m.get("cycles")
        curves = m.get("hourly_curves") or {}
        if not cycles or not curves:
            continue  # reused/stripped card - can't judge robustness
        deposit = float(tr.get("deposit") or 10000.0)
        try:
            pit = profile_cycles(cycles, deposit).pit_score
        except Exception:  # noqa: BLE001
            pit = None
        worst_float = 0.0
        try:
            sides = [c.get("floating_min") or [] for c in curves.values()]
            n = min((len(s) for s in sides if s), default=0)
            for i in range(n):
                tot = sum((s[i] or 0.0) for s in sides if s and s[i] is not None)
                if tot < worst_float:
                    worst_float = tot
        except Exception:  # noqa: BLE001
            continue
        out.append({"run_id": str(row["run_id"]), "is_recf": rf,
                    "pit": pit, "worst_float": round(worst_float, 2),
                    "config": doc.get("config") or {}})
    return out


def _oos_leg(job):
    """Same recipe as scripts/walk_forward.py::_oos_leg (kept in sync by
    hand - both are thin wrappers over run_one_trial's full lab recipe)."""
    run_id, cfg, symbol, oos_from, oos_to = job
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    from python_bridge.pit_profile import profile_cycles
    try:
        res = run_one_trial(cfg, symbol, datetime.fromisoformat(oos_from),
                            datetime.fromisoformat(oos_to),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0, delay_max_ms=0,
                            account_leverage=500)
        m = res.get("metrics", res) if isinstance(res, dict) else {}
        # РЯДОМ с metrics: читалось из metrics, поэтому oos_pit был None во
        # ВСЕХ 25 строках сохранённого reselect_pit.json (проверено).
        # ЧТО ЭТО НЕ ЗАТРОНУЛО, чтобы не переписывали вывод опыта: ОТБОР шёл
        # по _pit_candidates выше, а он читает КАРТОЧКУ, где корзины лежат
        # прямо в test_run и `tr.get("metrics", tr)` честно откатывается на
        # сам tr - там всё исправно. И сравнение правил считает эффективность
        # как oos_recf / is_recf, oos_pit в него не входит вовсе. То есть
        # пустой была КОЛОНКА ЗАМЕРА, а не критерий отбора: вопрос «у
        # отобранных по ямам ямы на OOS действительно мельче» по тому файлу
        # задать нельзя, но вердикт «правило ям не лучше recF» устоял.
        cycles = (res.get("cycles") if isinstance(res, dict) else None) or m.get("cycles")
        # ВТОРАЯ ПОЛОВИНА ПРАВКИ, восстановлена 15.08 из брошенного worktree.
        # Читать из верного места мало: нога, которая ТОРГОВАЛА, но не отдала
        # ни одной корзины, - сломанный прибор, а не нога без ям. Отличать это
        # от честного «ям не было» обязательно, иначе пустая колонка снова
        # начнёт читаться как измерение.
        trades = m.get("trades")
        silent_zero = bool(trades) and not cycles
        pit = profile_cycles(cycles, 10000.0).pit_score if cycles else None
        return {"run_id": run_id,
                "oos_recf": m.get("equity_recovery_factor"),
                "oos_net": m.get("net_profit"),
                "oos_net_liq": m.get("net_profit_liquidation"),
                "oos_trades": trades, "oos_pit": pit,
                "silent_zero": silent_zero, "error": None}
    except Exception as e:  # noqa: BLE001
        return {"run_id": run_id, "error": f"{type(e).__name__}: {e}"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", default="run_catalog/WF_EURUSD_KOPILKA")
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--oos-workers", type=int, default=3)
    args = ap.parse_args()

    state = json.load(open(os.path.join(args.out_dir, "wf_state.json"), encoding="utf-8"))
    results = {}
    for key in sorted(state["folds"]):
        f = state["folds"][key]
        if f.get("phase") != "done":
            _log(f"{key}: phase {f.get('phase')} - skipped")
            continue
        cands = _pit_candidates(f["catalog"])
        # shallowest IS floating first (closest to 0); rf as the tie-break
        cands.sort(key=lambda c: (-c["worst_float"], -c["is_recf"]))
        picked = cands[:args.top]
        old_ids = {t["run_id"] for t in f.get("is_top", [])}
        _log(f"{key}: {len(cands)} candidates rf>=1; float-top{args.top}: "
             + ", ".join(f"{c['run_id']}(float {c['worst_float']:.0f}, rf {c['is_recf']:.2f})"
                         + ("*" if c["run_id"] in old_ids else "") for c in picked))
        jobs = [(c["run_id"], c["config"], args.symbol, f["oos"][0], f["oos"][1])
                for c in picked]
        from concurrent.futures import ProcessPoolExecutor
        rows = []
        with ProcessPoolExecutor(max_workers=args.oos_workers) as pool:
            for r in pool.map(_oos_leg, jobs):
                rows.append(r)
                _log(f"{key} OOS {r}")
        results[key] = {"picked": picked, "oos_rows": rows}

    # ---- comparison: stored recF rule vs pit rule --------------------------
    def _effs(top, rows):
        is_by_id = {t["run_id"]: t.get("is_recf") for t in top}
        out = []
        for r in rows:
            isr = is_by_id.get(r["run_id"])
            if r.get("error") or not isr or r.get("oos_recf") is None:
                continue
            out.append((r["oos_recf"] / isr, r))
        return out

    import statistics
    report = {"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "folds": {}}
    all_old, all_new = [], []
    for key in sorted(results):
        f = state["folds"][key]
        old = _effs(f.get("is_top", []), f.get("oos_rows", []))
        new = _effs([{"run_id": c["run_id"], "is_recf": c["is_recf"]}
                     for c in results[key]["picked"]], results[key]["oos_rows"])
        all_old += [e for e, _ in old]
        all_new += [e for e, _ in new]
        o_liq = [r.get("oos_net_liq") for _, r in old if r.get("oos_net_liq") is not None]
        n_liq = [r.get("oos_net_liq") for _, r in new if r.get("oos_net_liq") is not None]
        report["folds"][key] = {
            "old_eff": [round(e, 3) for e, _ in old],
            "new_eff": [round(e, 3) for e, _ in new],
            "old_liq_min": min(o_liq) if o_liq else None,
            "new_liq_min": min(n_liq) if n_liq else None,
            "picked": results[key]["picked"],
            "oos_rows": results[key]["oos_rows"],
        }
        _log(f"{key}: eff old med {statistics.median(e for e, _ in old) if old else '?'} "
             f"-> new med {statistics.median(e for e, _ in new) if new else '?'}; "
             f"worst liq old {min(o_liq) if o_liq else '?'} -> new {min(n_liq) if n_liq else '?'}")
    report["aggregate"] = {
        "old_eff_median": statistics.median(all_old) if all_old else None,
        "new_eff_median": statistics.median(all_new) if all_new else None,
        "old_eff_all": [round(e, 3) for e in sorted(all_old)],
        "new_eff_all": [round(e, 3) for e in sorted(all_new)],
    }
    out_path = os.path.join(args.out_dir, "reselect_pit.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    _log(f"AGGREGATE: old median eff {report['aggregate']['old_eff_median']} "
         f"-> pit-rule median eff {report['aggregate']['new_eff_median']}")
    _log(f"report: {out_path}")


if __name__ == "__main__":
    main()
