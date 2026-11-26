# -*- coding: utf-8 -*-
"""WF-v3: stress-robustness selection rule (the flagship follow-up to the
2026-07-29 finding that IS pit/floating metrics DEGENERATE on calm IS
windows). For each finished WF fold:
  1. take the top-K candidates by IS recF,
  2. run a stress STAR around each on the fold's IS window (dispatch farm),
  3. rank by recf_floor (worst-neighbor recF - «wide mountain, not peak»),
  4. run the top-5 by recf_floor on the OOS window,
  5. compare WF-efficiency & worst OOS liq vs the stored recF-picked legs.

Reuses stress_star's proven star machinery (build_neighbors / robust_block
/ AXES) and dispatch.run_jobs (local + FARMNODE farm). Kopilka recipe to match
the WF campaigns exactly.

    python -X utf8 scripts/wf_stress_v3.py [--out-dir run_catalog/WF_EURUSD_KOPILKA]
        [--symbol EURUSD] [--topk 12] [--top 5] [--remote-workers 32]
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

from python_bridge.dispatch import RemoteSpec, run_jobs  # noqa: E402
from scripts.stress_star import AXES, parse_payload_metrics, robust_block  # noqa: E402

# PER-SIDE neighbor builder (2026-07-29): stress_star.build_neighbors uses
# the pre-expansion SYMMETRIC axis names (grid_step_base_pips); the WF
# campaigns' configs are per-side (--tune-ladder -> grid_step_base_pips_buy/
# _sell), so the stock builder silently probed ONLY the two ADX axes and
# left the grid geometry untouched (6 cube clones == center, 4 ladder
# no-ops). Here every geometry axis is perturbed on BOTH sides together
# (symmetric ±step): "if the whole grid were a bit tighter/wider/greedier,
# does the config still hold?" - the robustness the recf_floor is meant to
# measure. Ladder axes (grid_add_pips_base, mult_start_base) too, per side.
_PERSIDE_AXES = ("grid_step_base_pips", "take_proffit_base_pips",
                 "multi_lots_factor_base", "mult_stop_base", "max_lot_base",
                 "grid_add_pips_base", "mult_start_base")


def perside_neighbors(center_cfg: dict, run_id: str):
    out = []
    for axis in _PERSIDE_AXES:
        if axis not in AXES:
            continue
        step, lo, hi, is_int = AXES[axis]
        fb, fs = f"{axis}_buy", f"{axis}_sell"
        if fb not in center_cfg or fs not in center_cfg:
            continue
        for sign in (+1, -1):
            cfg = dict(center_cfg)
            moved = False
            for fld in (fb, fs):
                base = center_cfg[fld]
                val = base + sign * step
                val = max(lo, min(hi, round(val) if is_int else val))
                nv = int(val) if is_int else round(float(val), 6)
                if nv != base:
                    cfg[fld] = nv
                    moved = True
            if moved:
                out.append((f"{axis}{'+' if sign > 0 else '-'}", cfg))
    # two ADX axes stay symmetric (single field) - probe them too
    for axis in ("adx_trend_threshold", "adx_release_threshold"):
        if axis not in center_cfg:
            continue
        step, lo, hi, is_int = AXES[axis]
        for sign in (+1, -1):
            base = center_cfg[axis]
            val = max(lo, min(hi, base + sign * step))
            if val != base:
                cfg = dict(center_cfg)
                cfg[axis] = int(val) if is_int else round(float(val), 6)
                out.append((f"{axis}{'+' if sign > 0 else '-'}", cfg))
    return out

# WF campaign recipe (kopilka), matching walk_forward.py's _oos_leg
WORKER_FLAGS = [
    "--reference-deposit", "10000", "--grace-period-days", "21",
    "--direction", "both", "--check-stop-out", "--account-leverage", "500",
    "--stop-out-level-percent", "50.0", "--truncate-at-stop-out",
    "--use-ledger-sweep", "--enable-swap", "--enable-commission",
    "--delay-min-ms", "0", "--delay-max-ms", "0",
]


def _log(m):
    print(f"[wf-v3 {time.strftime('%H:%M:%S')}] {m}", flush=True)


def _top_candidates(catalog, k):
    from python_bridge.catalog.store import RunCatalog
    cat = RunCatalog(catalog)
    df = cat.query("SELECT run_id, MAX(recovery_factor) rf FROM test_runs "
                   "WHERE recovery_factor IS NOT NULL GROUP BY run_id "
                   f"ORDER BY rf DESC LIMIT {k}")
    out = []
    for _, r in df.iterrows():
        rid = str(r["run_id"])
        card = cardfile.find_card(catalog, f"*_{rid}")
        if card:
            out.append((rid, float(r["rf"]), cardfile.read_json(card)["config"]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", default="run_catalog/WF_EURUSD_KOPILKA")
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--topk", type=int, default=12)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--remote-workers", type=int, default=32)
    ap.add_argument("--local-workers", type=int, default=12)
    args = ap.parse_args()

    state = json.load(open(os.path.join(args.out_dir, "wf_state.json"), encoding="utf-8"))
    remote = RemoteSpec(host="worker@192.0.2.40", repo_path="/home/worker/setka",
                        python="./venv/bin/python", max_workers=args.remote_workers)
    report = {"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "folds": {}}

    for key in sorted(state["folds"]):
        f = state["folds"][key]
        if f.get("phase") != "done":
            continue
        is_from, is_to = f["is"]
        oos_from, oos_to = f["oos"]
        cands = _top_candidates(f["catalog"], args.topk)
        _log(f"{key}: {len(cands)} candidates; building stars on IS {is_from}..{is_to}")

        # ---- STAR on IS window: center + neighbors per candidate ----------
        jobs, star_of = {}, {}
        for rid, rf, cfg in cands:
            keys = [f"{rid}__center"]
            jobs[keys[0]] = cfg
            for tag, ncfg in perside_neighbors(cfg, rid):
                k = f"{rid}__{tag}"
                jobs[k] = ncfg
                keys.append(k)
            star_of[rid] = keys
        _log(f"{key}: {len(jobs)} IS star runs on the farm")
        raw, fails = run_jobs(jobs, args.symbol, is_from, is_to, WORKER_FLAGS,
                              scratch=os.path.join(ROOT, "scratch", f"wfv3_{key}"),
                              local_workers=args.local_workers, remote=remote,
                              progress=False)
        metrics = {k: parse_payload_metrics(p) for k, p in raw.items()}

        # ---- rank candidates by recf_floor --------------------------------
        floors = []
        for rid, rf, cfg in cands:
            ckey = f"{rid}__center"
            center = metrics.get(ckey)
            if center is None:
                continue
            neigh = {kk.split("__", 1)[1]: metrics[kk]
                     for kk in star_of[rid] if kk != ckey and kk in metrics}
            rb = robust_block(center, neigh)
            floors.append({"run_id": rid, "is_recf": rf,
                           "recf_floor": rb.get("recf_floor"),
                           "dd_worst_ratio": rb.get("dd_worst_ratio"),
                           "cfg": cfg})
        # wide mountain: highest worst-neighbor recF first
        floors.sort(key=lambda c: -(c["recf_floor"] if c["recf_floor"] is not None else -99))
        picked = floors[:args.top]
        old_ids = {t["run_id"] for t in f.get("is_top", [])}
        _log(f"{key}: floor-top{args.top}: " + ", ".join(
            f"{c['run_id']}(floor {c['recf_floor']}, rf {c['is_recf']:.2f})"
            + ("*" if c["run_id"] in old_ids else "") for c in picked))

        # ---- OOS legs for the floor-picked finalists (farm) ---------------
        oos_jobs = {c["run_id"]: c["cfg"] for c in picked}
        raw_oos, _ = run_jobs(oos_jobs, args.symbol, oos_from, oos_to, WORKER_FLAGS,
                              scratch=os.path.join(ROOT, "scratch", f"wfv3_{key}_oos"),
                              local_workers=args.local_workers, remote=remote,
                              progress=False)
        oos_rows = []
        for rid, p in raw_oos.items():
            m = parse_payload_metrics(p)
            oos_rows.append({"run_id": rid, "oos_recf": m.get("recf"),
                             "oos_net": m.get("profit"), "oos_net_liq": m.get("liq")})
        report["folds"][key] = {"picked": [{k: c[k] for k in
                                            ("run_id", "is_recf", "recf_floor", "dd_worst_ratio")}
                                           for c in picked],
                                "oos_rows": oos_rows}
        for r in oos_rows:
            _log(f"{key} OOS {r}")

    # ---- compare to the stored recF rule ----------------------------------
    import statistics
    all_new, all_old = [], []
    for key, fr in report["folds"].items():
        f = state["folds"][key]
        tops = {t["run_id"]: t.get("is_recf") for t in f.get("is_top", [])}
        floor_is = {c["run_id"]: c["is_recf"] for c in fr["picked"]}
        for r in fr["oos_rows"]:
            isr = floor_is.get(r["run_id"])
            if isr and r.get("oos_recf") is not None:
                all_new.append(r["oos_recf"] / isr)
        for r in f.get("oos_rows", []):
            isr = tops.get(r["run_id"])
            if not r.get("error") and isr and r.get("oos_recf") is not None:
                all_old.append(r["oos_recf"] / isr)
        new_liq = [r.get("oos_net_liq") for r in fr["oos_rows"] if r.get("oos_net_liq") is not None]
        old_liq = [r.get("oos_net_liq") for r in f.get("oos_rows", [])
                   if not r.get("error") and r.get("oos_net_liq") is not None]
        report["folds"][key]["worst_liq_new"] = min(new_liq) if new_liq else None
        report["folds"][key]["worst_liq_old"] = min(old_liq) if old_liq else None
    report["aggregate"] = {
        "recF_rule_eff_median": statistics.median(all_old) if all_old else None,
        "stress_rule_eff_median": statistics.median(all_new) if all_new else None,
    }
    out = os.path.join(args.out_dir, "stress_v3.json")
    json.dump(report, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    _log(f"AGGREGATE: recF-rule eff {report['aggregate']['recF_rule_eff_median']} "
         f"-> stress-rule eff {report['aggregate']['stress_rule_eff_median']}")
    _log(f"saved: {out}")


if __name__ == "__main__":
    main()
