# -*- coding: utf-8 -*-
"""Stress-star (Д3а, TESTER_CONCEPT) around top catalog candidates.

For each CENTER config the star probes every linked parameter with a
±step neighbor - INCLUDING the parameters the campaign never optimized
(ladder geometry, MultStart) - plus a small random cube (all optimized
axes jittered at half-step simultaneously). robust-score goes into a
per-center card:

  recf_floor        worst neighbor recF (the "guaranteed" recF of the
                    neighborhood - selection by wide mountain, not peak)
  dd_worst_ratio    worst neighbor equity dd / center dd (the spec's
                    «просадка худшего соседа против центра»)

Cards: run_catalog/STRESS_STAR_<catalog>/<run_id>.json (sealed with
provenance+HMAC, atomic writes, resumable by card existence). The source
catalog is NOT mutated (sidecar rule - see recompute_top.py docstring).

Dispatch mirrors recompute_top.py: continuous local slots + ONE ssh
session driving batch_runner's own pool on the FARMNODE (never dozens of
ssh sessions). The local/remote split is static by slot ratio.

Usage:
    python scripts/stress_star.py run_catalog/EURUSD_v5_fullcosts
        [--centers 6] [--include 8aad3b92 ...] [--local-workers 14]
        [--remote-workers 28] [--no-remote] [--report]
"""
import argparse
import json
import os
import random
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import provenance  # noqa: E402
from python_bridge.catalog.store import RunCatalog  # noqa: E402
from python_bridge.dispatch import RemoteSpec, run_jobs  # noqa: E402

SYMBOL, DATE_FROM, DATE_TO = "EURUSD", "2025-01-01", "2025-06-01"
WORKER_FLAGS = [
    "--reference-deposit", "10000", "--grace-period-days", "21",
    "--direction", "both", "--check-stop-out", "--account-leverage", "500",
    "--stop-out-level-percent", "50.0", "--truncate-at-stop-out",
    "--enable-swap", "--enable-commission", "--delay-min-ms", "0", "--delay-max-ms", "0",
]

# Axis -> (step, low clip, high clip, is_int). Steps sized to the FX
# SEARCH_BANDS granularity; ladder axes probe the two most load-bearing
# NON-optimized geometry knobs (defaults grid_add_pips=1, mult_start=3).
AXES: dict[str, tuple[float, float, float, bool]] = {
    "grid_step_base_pips":    (2,    8,   40,  True),
    "take_proffit_base_pips": (2,    8,   25,  True),
    "multi_lots_factor_base": (0.15, 1.0, 3.5, False),
    "mult_stop_base":         (1,    2,   15,  True),
    "max_lot_base":           (0.3,  0.05, 30, False),
    "adx_trend_threshold":    (2,    5,   60,  False),
    "adx_release_threshold":  (1,    1,   40,  False),
    # non-optimized ladder geometry (campaign never moved these)
    "grid_add_pips_base":     (1,    0,   25,  True),
    "mult_start_base":        (1,    0,   8,   True),
}
# the random cube jitters ONLY the optimized 7 (ladder stays put there)
CUBE_AXES = [a for a in AXES if a not in ("grid_add_pips_base", "mult_start_base")]
CUBE_POINTS = 6
LADDER_DEFAULTS = {"grid_add_pips_base": 1, "mult_start_base": 3}


def build_neighbors(center_cfg: dict, run_id: str) -> list[tuple[str, dict]]:
    """(tag, full config) list: ± per axis + CUBE_POINTS random cube."""
    out: list[tuple[str, dict]] = []
    for axis, (step, lo, hi, is_int) in AXES.items():
        base = center_cfg.get(axis, LADDER_DEFAULTS.get(axis))
        if base is None:
            continue
        for sign in (+1, -1):
            val = base + sign * step
            val = max(lo, min(hi, round(val) if is_int else val))
            if (round(val) if is_int else val) == base:
                continue  # clipped back onto the center - no information
            cfg = dict(center_cfg)
            cfg[axis] = int(val) if is_int else round(float(val), 6)
            out.append((f"{axis}{'+' if sign > 0 else '-'}", cfg))
    for k in range(CUBE_POINTS):
        rng = random.Random(f"{run_id}-cube-{k}")
        cfg = dict(center_cfg)
        for axis in CUBE_AXES:
            step, lo, hi, is_int = AXES[axis]
            base = cfg.get(axis)
            if base is None:
                continue
            val = base + rng.uniform(-step / 2, step / 2)
            val = max(lo, min(hi, val))
            cfg[axis] = int(round(val)) if is_int else round(float(val), 6)
        out.append((f"cube{k}", cfg))
    return out


def parse_payload_metrics(payload: dict) -> dict:
    m = payload["metrics"]
    return {
        "recf": m.get("equity_recovery_factor"), "profit": m.get("net_profit"),
        "liq": m.get("net_profit_liquidation"), "eq_dd": m.get("equity_max_drawdown"),
        "trades": m.get("trades"),
        "stopped_out": (payload.get("stop_out") or {}).get("outcome", {}).get("stopped_out"),
    }


def robust_block(center: dict, neighbors: dict[str, dict]) -> dict:
    ok = {t: m for t, m in neighbors.items() if m.get("recf") is not None}
    if not ok or not center.get("recf"):
        return {"error": "no comparable metrics"}
    floor_tag = min(ok, key=lambda t: ok[t]["recf"])
    dd_tag = max(ok, key=lambda t: (ok[t]["eq_dd"] or 0))
    c_recf, c_dd = center["recf"], center["eq_dd"] or 1e-9
    return {
        "recf_floor": round(ok[floor_tag]["recf"], 3),
        "recf_floor_ratio": round(ok[floor_tag]["recf"] / c_recf, 3) if c_recf else None,
        "recf_floor_axis": floor_tag,
        "dd_worst": round(ok[dd_tag]["eq_dd"], 2),
        "dd_worst_ratio": round((ok[dd_tag]["eq_dd"] or 0) / c_dd, 3),
        "dd_worst_axis": dd_tag,
        "profit_floor": round(min(m["profit"] for m in ok.values()), 2),
        "so_neighbors": sum(1 for m in ok.values() if m.get("stopped_out")),
        "neighbors_ok": len(ok), "neighbors_failed": len(neighbors) - len(ok),
    }


def out_dir(catalog_dir: str) -> str:
    name = os.path.basename(catalog_dir.rstrip("/\\"))
    return os.path.join(ROOT, "run_catalog", f"STRESS_STAR_{name}")


def pick_centers(catalog_dir: str, n: int, include: list[str]) -> dict[str, dict]:
    """Top-n DISTINCT configs by current-core recF (recompute sidecar if
    present - the catalog's recF predates the 09.07 core fixes), plus
    forced includes."""
    cat_name = os.path.basename(catalog_dir.rstrip("/\\"))
    side = os.path.join(ROOT, "scripts", f"_recompute_{cat_name}_top50.json")
    catalog = RunCatalog(catalog_dir)
    if os.path.exists(side):
        d = json.load(open(side, encoding="utf-8"))
        ranked = sorted(((k, v) for k, v in d["new"].items() if v.get("recf")),
                        key=lambda kv: -kv[1]["recf"])
        order = [k for k, _ in ranked]
        print(f"[centers] ranking by current-core recompute sidecar ({len(order)} rows)")
    else:
        df = catalog.query(
            "SELECT r.run_id FROM runs r JOIN test_runs t ON t.run_id = r.run_id "
            "WHERE t.recovery_factor IS NOT NULL ORDER BY t.recovery_factor DESC LIMIT 60")
        order = [row.run_id for row in df.itertuples()]
        print("[centers] no recompute sidecar - ranking by catalog recF (pre-fix core!)")
    def signature(cfg: dict) -> str:
        # Optuna plateau clones differ only in sub-step tails - quantize
        # every axis to its full star step so one plateau point gets ONE
        # star (its ± probes cover the clones anyway)
        q = {}
        for k, v in sorted(cfg.items()):
            if k in AXES and v is not None:
                q[k] = round(v / AXES[k][0])
            else:
                q[k] = v
        return json.dumps(q, sort_keys=True)

    chosen: dict[str, dict] = {}
    seen_cfgs: set[str] = set()
    for rid in order:
        if len(chosen) >= n:
            break
        cfg = catalog.get_document(rid)["config"]
        key = signature(cfg)
        if key in seen_cfgs:
            continue  # near-duplicate configs share one star
        seen_cfgs.add(key)
        chosen[rid] = cfg
    for rid in include:
        if rid not in chosen:
            chosen[rid] = catalog.get_document(rid)["config"]
    catalog.close()
    return chosen


def report(catalog_dir: str) -> None:
    d = out_dir(catalog_dir)
    cards = []
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".json") and not fn.startswith("_"):
            cards.append(json.load(open(os.path.join(d, fn), encoding="utf-8")))
    cards.sort(key=lambda c: -(c["robust"].get("recf_floor") or -99))
    hdr = (f"{'run_id':<10}{'recF':>7}{'floor':>7}{'ratio':>7}{'worst axis':>24}"
           f"{'dd':>8}{'dd worst':>9}{'x':>6}{'SO':>4}")
    print(hdr)
    print("-" * len(hdr))
    for c in cards:
        r, ce = c["robust"], c["center"]
        print(f"{c['center_run_id']:<10}{(ce['recf'] or 0):>7.2f}{(r.get('recf_floor') or 0):>7.2f}"
              f"{(r.get('recf_floor_ratio') or 0):>7.2f}{r.get('recf_floor_axis', '?'):>24}"
              f"{(ce['eq_dd'] or 0):>8.0f}{(r.get('dd_worst') or 0):>9.0f}"
              f"{(r.get('dd_worst_ratio') or 0):>6.2f}{r.get('so_neighbors', 0):>4}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("catalog_dir")
    ap.add_argument("--centers", type=int, default=6)
    ap.add_argument("--include", nargs="*", default=[])
    # Worker counts come from the SHARED fleet policy by default (T17,
    # 2026-08-06). The old fixed 14/28 was wishful on both ends: 14 local
    # workers on an 8-core box oversubscribe it ~2x, and 28 remote assumes
    # RAM the farm may not have free right now (measured today: 120 cores
    # but only enough memory for 9). Pass an explicit number to override.
    ap.add_argument("--local-workers", type=int, default=None)
    ap.add_argument("--remote-workers", type=int, default=None)
    ap.add_argument("--per-worker-gb", type=float, default=4.0,
                    help="RAM budget per worker fed to the fleet policy")
    ap.add_argument("--remote-host", default="worker@192.0.2.40")
    ap.add_argument("--remote-repo-path", default="/home/worker/setka")
    ap.add_argument("--remote-python", default="./venv/bin/python")
    ap.add_argument("--no-remote", action="store_true")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    if args.local_workers is None or args.remote_workers is None:
        from scripts.fleet import sample_farm, sample_local
        from python_bridge.fleet_policy import target_workers
        # .available, not .target: target is the host's TOTAL ceiling, and
        # a campaign starting on top of running work must only claim the
        # FREE slots (2026-08-06 overload, load 14 on 8 cores)
        if args.local_workers is None:
            s = sample_local()
            c = target_workers(s, args.per_worker_gb, cap=8)
            args.local_workers = c.available
            print(f"[star] локальных воркеров {c.available} из {c.target} "
                  f"(упор: {c.limited_by} - {c.detail})", flush=True)
        if args.remote_workers is None and not args.no_remote:
            s = sample_farm()
            c = target_workers(s, args.per_worker_gb, cap=24)
            args.remote_workers = c.available
            print(f"[star] удалённых воркеров {c.available} из {c.target} "
                  f"(упор: {c.limited_by} - {c.detail})", flush=True)
        args.remote_workers = args.remote_workers or 0

    if args.report:
        report(args.catalog_dir)
        return

    odir = out_dir(args.catalog_dir)
    os.makedirs(odir, exist_ok=True)
    centers = pick_centers(args.catalog_dir, args.centers, args.include)
    # resume: a finished center has its sealed card already
    centers = {rid: cfg for rid, cfg in centers.items()
               if not os.path.exists(os.path.join(odir, f"{rid}.json"))}
    if not centers:
        print("nothing to do - all star cards present")
        return

    # job list: center rerun + its neighbors; job key "<rid>__<tag>"
    jobs: dict[str, dict] = {}
    star_of: dict[str, list[str]] = {}
    for rid, cfg in centers.items():
        keys = [f"{rid}__center"]
        jobs[keys[0]] = cfg
        for tag, ncfg in build_neighbors(cfg, rid):
            k = f"{rid}__{tag}"
            jobs[k] = ncfg
            keys.append(k)
        star_of[rid] = keys
    total = len(jobs)
    print(f"[star] {len(centers)} centers -> {total} runs "
          f"({total - len(centers)} neighbors)", flush=True)

    # continuous cross-machine dispatch (python_bridge.dispatch): one
    # shared queue, the faster machine eats more - no static split (the
    # FARMNODE under-load class, caught by the user three times, ends here)
    remote = None if args.no_remote else RemoteSpec(
        host=args.remote_host, repo_path=args.remote_repo_path,
        python=args.remote_python, max_workers=args.remote_workers)
    raw, failures = run_jobs(
        jobs, SYMBOL, DATE_FROM, DATE_TO, WORKER_FLAGS,
        scratch=os.path.join(ROOT, "scratch", "stress_star"),
        local_workers=args.local_workers, remote=remote)
    results = {k: parse_payload_metrics(p) for k, p in raw.items()}

    for rid in star_of:
        ckey = f"{rid}__center"
        center = results.get(ckey)
        if center is None:
            print(f"[star] {rid}: CENTER FAILED - no card ({failures.get(ckey)})")
            continue
        neigh_metrics: dict[str, dict] = {}
        neigh_cfg_delta: dict[str, dict] = {}
        for key in star_of[rid]:
            if key == ckey:
                continue
            tag = key.split("__", 1)[1]
            if key in results:
                neigh_metrics[tag] = results[key]
            delta = {a: v for a, v in jobs[key].items()
                     if jobs[ckey].get(a, LADDER_DEFAULTS.get(a)) != v}
            neigh_cfg_delta[tag] = delta
        card = {
            "star": "STRESS_STAR", "catalog": os.path.basename(args.catalog_dir.rstrip("/\\")),
            "center_run_id": rid, "symbol": SYMBOL, "window": [DATE_FROM, DATE_TO],
            "recipe": {"flags": WORKER_FLAGS},
            "axes": {a: {"step": s[0], "int": s[3]} for a, s in AXES.items()},
            "cube_points": CUBE_POINTS,
            "config": jobs[ckey],
            "center": center,
            "neighbors": {t: {"delta": neigh_cfg_delta[t], "metrics": m}
                          for t, m in neigh_metrics.items()},
            "failed_neighbors": {k.split('__', 1)[1]: failures[k]
                                 for k in star_of[rid] if k in failures and k != ckey},
            "robust": robust_block(center, neigh_metrics),
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "provenance": provenance.engine_fingerprint(engine="supervisor_worker"),
        }
        card = provenance.seal(card)
        path = os.path.join(odir, f"{rid}.json")
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(card, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        r = card["robust"]
        print(f"[star] {rid}: recF {center['recf']:.2f} -> floor "
              f"{r.get('recf_floor')} ({r.get('recf_floor_axis')}), "
              f"dd worst x{r.get('dd_worst_ratio')} ({r.get('dd_worst_axis')})", flush=True)

    print("\nfinal ranking (wide mountain = high recf_floor):")
    report(args.catalog_dir)


if __name__ == "__main__":
    main()
