# -*- coding: utf-8 -*-
"""T39: the basket's joint tail, quarter by quarter, on ONE account.

WHY. The naive number everybody quotes (+12533 / worst window -1881) is a
SUM of per-leg curves - a lower bound on the joint requirement, because it
lets each leg meet its drawdown alone. The hypotheses doc's refuted 4.4
("legs are uncorrelated, no joint account needed") died on exactly this:
correlations break in the crisis, and the joint floating dip runs deeper
than any summed realized curve shows.

METHOD, deploy-honest: for every common OOS quarter take each leg's fold
CHAMPION (is_top[0] - the config that would actually have been deployed),
extract its full engine config from the sealed card, and hand all legs to
basket_portfolio_eval.py for that quarter. That script runs each leg
through the compiled engine and merges realized cycles onto one shared
balance curve (fast path; per-leg stop-outs are checked and flagged - if
any leg breaches, the summed curve is a floor, not exact).

    python -X utf8 scripts/t39_joint_quarters.py \
        --legs T3_EURCAD T3_USDCAD T3_GBPUSD T13R_GBPJPY \
               T36_AUDCAD T36_GBPCHF T36_AUDNZD \
        [--also-without T36_AUDNZD]     # compare baskets in one pass
        [--deposit 10000]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TMP = os.path.join(ROOT, "run_catalog", "_t39_cfgs")
OUT = os.path.join(ROOT, "run_catalog", "T39_JOINT")


def fold_champions(run: str) -> dict:
    """OOS window start (YYYY-MM) -> (symbol, config_path). Extracts the
    champion's full engine config out of its sealed card once, into TMP."""
    st = json.load(open(os.path.join(ROOT, "run_catalog", run, "wf_state.json"),
                        encoding="utf-8"))
    out = {}
    for k, v in st["folds"].items():
        rows = v.get("oos_rows") or []
        if not rows or any(r.get("error") for r in rows):
            continue
        top = (v.get("is_top") or [{}])[0].get("run_id")
        if not top:
            continue
        # the card lives in the fold's IS catalog, named ..._<run_id[:8]>.json
        hits = glob.glob(os.path.join(ROOT, "run_catalog", run,
                                      f"{k}_IS", f"*{top[:8]}*.json"))
        if not hits:
            continue
        card = json.load(open(hits[0], encoding="utf-8"))
        cfg = card.get("config")
        sym = card.get("symbol")
        if not cfg or not sym:
            continue
        os.makedirs(TMP, exist_ok=True)
        cp = os.path.join(TMP, f"{run}_{k}_{top[:8]}.json")
        with open(cp, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        win = v["oos"][0][:7]
        out[win] = (sym, cp, v["oos"][0][:10], v["oos"][1][:10])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--legs", nargs="+", required=True)
    ap.add_argument("--also-without", nargs="*", default=[],
                    help="legs to drop in a second comparison pass")
    ap.add_argument("--deposit", type=float, default=10000.0)
    a = ap.parse_args()

    legs = {run: fold_champions(run) for run in a.legs}
    common = sorted(set.intersection(*(set(v) for v in legs.values())))
    print(f"ног: {len(legs)}, общих кварталов: {len(common)}", flush=True)

    os.makedirs(OUT, exist_ok=True)
    variants = [("full", list(a.legs))]
    if a.also_without:
        variants.append(("without_" + "_".join(a.also_without),
                         [r for r in a.legs if r not in a.also_without]))

    summary = {}
    for tag, use in variants:
        rows = []
        for win in common:
            cfgs, df_, dt_ = [], None, None
            for run in use:
                sym, cp, f0, t0 = legs[run][win]
                cfgs.append(f"{cp}:{sym}")
                df_, dt_ = f0, t0
            out_json = os.path.join(OUT, f"{tag}_{win}.json")
            cmd = [sys.executable, "-X", "utf8",
                   os.path.join(ROOT, "scripts", "basket_portfolio_eval.py"),
                   "--configs", *cfgs, "--from", df_, "--to", dt_,
                   "--deposit", str(a.deposit), "--out", out_json]
            r = subprocess.run(cmd, capture_output=True, text=True,
                               cwd=ROOT, timeout=3600)
            if r.returncode != 0 or not os.path.exists(out_json):
                print(f"[{tag}] {win}: ОШИБКА\n{(r.stderr or r.stdout)[-400:]}",
                      flush=True)
                rows.append({"win": win, "error": True})
                continue
            d = json.load(open(out_json, encoding="utf-8"))
            d["win"] = win
            rows.append(d)
            print(f"[{tag}] {win}: net_liq {d.get('joint_net_liq', 0):+8.0f}  "
                  f"joint_DD {d.get('max_joint_balance_dd_abs', 0):+8.0f}  "
                  f"stop_out={d.get('any_leg_stopped_out', False)}",
                  flush=True)
        summary[tag] = rows
        ok = [r for r in rows if not r.get("error")]
        if ok:
            tot = sum(r.get("joint_net_liq", 0) for r in ok)
            dd = min(r.get("max_joint_balance_dd_abs", 0) for r in ok)
            print(f"\n[{tag}] ИТОГ: кварталов {len(ok)}, net_liq {tot:+.0f}, "
                  f"худший joint_DD {dd:+.0f}\n", flush=True)

    with open(os.path.join(OUT, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print(f"итоги -> {os.path.join(OUT, 'summary.json')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
