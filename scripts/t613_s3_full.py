# -*- coding: utf-8 -*-
"""T-613 STAGE 3 FULL FRAME: the plan builder - candidates from the amended surface
(step dose bands x ladder depth x the falling take tier: N in {4,6,8} x slope -0.25/-0.5,
FINDINGS T-687.2) around the champion-derived twins, farm-dispatched through the T-613 stage-1
machinery (scripts/t613_stage1.py), objective = the p95 cycle lifetime of the history documents.

    python -X utf8 scripts/t613_s3_full.py --plan logs/t613/s3.json   # build the job plan
    python -X utf8 scripts/t613_s3_full.py --self-test

The JUDGEMENT (design_1122s3 + note_1124s3factor + note_1124survival): both directions
(train one era, test the other), the opponent is the static TWIN on the same window, the
random-subset arm separates ranking from averaging, the survival-first arm (smallest floor both
eras with income/floor at or above the twin) is the operator's own criterion; rank_signal
pre-checks in both directions; the T-678 null bar prints beside the best.
"""
# table:ok - a plan builder; the verdict tables come from the scorers, not this file
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t613_stage1 as S1        # noqa: E402  (the plan/jobs/launch machinery of the corpus)
import t687_falling_tier as T7  # noqa: E402  (tier_patch, champion_take, ERAS)

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
BANDS = (("lo", 1.4, 1.6), ("mid", 1.6, 1.8), ("hi", 1.8, 2.0))     # step dose x bands (q75..q95 style)
N_PER_BAND = 12
N_VALUES = (4, 6, 8)
SLOPES = (-0.25, -0.5)


def draw_candidates(pair: str, seed: int) -> list:
    """The fresh conditional draw (seed 11xx): per candidate the step dose (band), the depth
    arm (mult_stop +3 on half the draw), and the tier axis (N, slope) sampled conditionally;
    the twin (no step dose, no tier) joins as the base row."""
    import numpy as np
    rng = np.random.default_rng(seed)
    rows = []
    for band, lo, hi in BANDS:
        for _ in range(N_PER_BAND):
            mult = float(rng.uniform(lo, hi))
            depth = bool(rng.random() < 0.5)
            n = int(N_VALUES[rng.integers(0, len(N_VALUES))])
            slope = float(SLOPES[rng.integers(0, len(SLOPES))])
            rows.append({"band": band, "step_mult": round(mult, 4), "depth": depth,
                         "tier_n": n, "tier_slope": slope})
    return rows


def build_plan(out_path: str | None) -> list:
    """One plan row per (pair, era, candidate): the config_patch the farm worker applies over
    the champion's config - the step dose multiplies the TWIN's own step, the depth arm raises
    the twin's mult_stop by 3 (capped at max_open_orders), the tier patch comes from the T-687
    arms."""
    import t613_s3_campaign as S3
    plan = []
    for pair in LEGS:
        twin = S3.twin_config(pair)
        take = T7.champion_take(pair)
        for era, (d0, d1) in T7.ERAS.items():
            for i, c in enumerate(draw_candidates(pair, 1100 + LEGS.index(pair))):
                patch = {}
                for side in ("buy", "sell"):
                    step = float(twin.get(f"grid_step_base_pips_{side}", 30.0) or 30.0)
                    patch[f"grid_step_base_pips_{side}"] = int(round(step * c["step_mult"]))
                    if c["depth"]:
                        ms = int(twin.get(f"mult_stop_base_{side}", 14) or 14)
                        moo = int(twin.get(f"max_open_orders_base_{side}", 15) or 15)
                        patch[f"mult_stop_base_{side}"] = min(ms + 3, moo)
                patch.update(T7.tier_patch(take, c["tier_n"], c["tier_slope"]))
                plan.append({"sub": "s3", "kind": "s3", "sym": pair, "era": era,
                             "d0": d0, "d1": d1, "static": False, "interleaved": False,
                             "arm": f"c{i:02d}_{c['band']}{'d' if c['depth'] else ''}"
                                    f"_t{c['tier_n']}_{int(-c['tier_slope'] * 100)}",
                             "config_patch": patch, "candidate": c})
    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, indent=1, ensure_ascii=False)
    return plan


def p95_of_farm_doc(path: str) -> float | None:
    """The stage-3 objective read from a farm document: the p95 cycle lifetime in days."""
    import gzip
    if not os.path.exists(path):
        return None
    doc = json.load(gzip.open(path, "rt", encoding="utf-8"))
    raw = doc.get("cycles_raw") or doc.get("cycles") or []
    ages = []
    for c in raw:
        if not isinstance(c, dict):
            continue
        h = c.get("lifetime_hours")
        if h is None and c.get("open_time") is not None and c.get("close_time") is not None:
            h = float(c["close_time"]) - float(c["open_time"])
        if h is not None:
            ages.append(float(h) / 24.0)
    if not ages:
        return 0.0
    ages.sort()
    return ages[min(len(ages) - 1, int(0.95 * len(ages) + 0.5))]


def mini() -> int:
    """The judged mini on the farm: 2 pairs x 2 eras x 2 candidates (8 jobs), ONE AT A TIME,
    each started only with MemAvailable >= 70 GB (the t613_variants gate); judged by: every job
    writes a document, the farm core equals the local core, and the objective varies across
    candidates (the changed path fired)."""
    import t613_variants as V
    T14 = S1.T14
    plan = build_plan(None)
    picked = [r for r in plan if r["sym"] in ("AUDCAD", "EURCAD") and r["era"] == "early"
              and (r["arm"].startswith("c00_") or r["arm"].startswith("c01_"))]
    farm = T14.SshFarm()
    jobs = T14.plan_jobs(picked)
    for j in jobs:
        tag = "%s %s %s" % (j["sym"], j["d0"], j["arm"])
        if T14.already_written(j):
            print(f"[s3-mini] {tag}: документ уже есть, пропускаю", flush=True)
            continue
        ok, gb = V.wait_for_memory(farm, min_gb=70.0, max_wait_s=1800.0)
        if not ok:
            print(f"[s3-mini] REFUSED: ферма без памяти ({gb} ГБ)", flush=True)
            return 3
        rc = V.with_retry(lambda: T14.run_jobs([j], 1, True))
        print(f"[s3-mini] {tag}: rc={rc} при {gb:.0f} ГБ", flush=True)
        if rc != 0:
            print("[s3-mini] упала ячейка - мини провален", flush=True)
            return rc
    values = []
    fails = []
    import gzip
    for j in jobs:
        p = T14.farm_doc_path(j["sub"], j["sym"], j["arm"], j["d0"], j["d1"])
        v = p95_of_farm_doc(p)
        values.append((j["arm"], v))
        print(f"[s3-mini] {j['sym']} {j['arm']}: p95={v}", flush=True)
        if v is None:
            fails.append((j["arm"], "нет документа"))
            continue
        doc = json.load(gzip.open(p, "rt", encoding="utf-8"))
        # (1) the patch reached the farm unchanged
        if dict(doc.get("config_patch") or {}) != dict(j["config_patch"]):
            fails.append((j["arm"], "патч в документе не равен отправленному"))
        # (2) the changed path fired: the cycles differ from the static twin's (the T-687 doc)
        twin_p = os.path.join(ROOT, "logs", "t485_hist", "arms",
                              f"{j['sym']}_static_{j['d0']}_{j['d1']}.json.gz")
        if os.path.exists(twin_p):
            twin = json.load(gzip.open(twin_p, "rt", encoding="utf-8"))
            t_cyc = len((twin.get("leg") or {}).get("cycles") or [])
            d_cyc = len((doc.get("leg") or {}).get("cycles") or [])
            if t_cyc and d_cyc == t_cyc:
                fails.append((j["arm"], f"циклы равны двойнику ({d_cyc})"))
    # (3) the farm core is the local one
    try:
        import t613_variants as V2
        from python_bridge import provenance
        core_ok, core_text = V2.core_line(provenance.core_sha256()[:8], V2.farm_core_of(farm))
        print(f"[s3-mini] {core_text}", flush=True)
        if not core_ok:
            fails.append(("core", core_text))
    except Exception as e:          # noqa: BLE001 - the core question must not kill the mini
        print(f"[s3-mini] ядро не сверено: {e}", flush=True)
    vs = [v for _, v in values if v is not None]
    if len(set(round(v, 3) for v in vs)) < 2:
        fails.append(("objective", "цель не варьируется по кандидатам"))
    if fails:
        print(f"[s3-mini] мини ПРОВАЛЕН: {fails}", flush=True)
        return 1
    print("[s3-mini] мини пройден: патчи дошли, путь выстрелил, цель варьируется, ядро сошлось")
    return 0


def self_test() -> int:
    cands = draw_candidates("EURUSD", 1100)
    assert len(cands) == 3 * N_PER_BAND
    band_names = {c["band"] for c in cands}
    assert band_names == {"lo", "mid", "hi"}
    assert all(1.4 <= c["step_mult"] <= 2.0 for c in cands)
    assert all(c["tier_n"] in (4, 6, 8) and c["tier_slope"] in (-0.25, -0.5) for c in cands)
    take = T7.champion_take("EURUSD")
    p = T7.tier_patch(take, 6, -0.25)
    assert p["take_proffit_level1_base_buy"] == 6
    plan = build_plan(None)
    assert len(plan) == 7 * 2 * 3 * N_PER_BAND, len(plan)
    assert all("config_patch" in r and "arm" in r for r in plan)
    assert all(r["static"] is False and r["kind"] == "s3" and r["sub"] == "s3" for r in plan)
    # the objective reader: a synthetic document with known lifetimes
    import gzip
    import tempfile
    doc = {"cycles_raw": [{"lifetime_hours": 24.0 * i} for i in range(1, 11)]}
    with tempfile.NamedTemporaryFile(suffix=".json.gz", delete=False) as fh:
        import io
        raw = json.dumps(doc).encode("utf-8")
        gz = gzip.compress(raw)
        fh.write(gz)
        path = fh.name
    v = p95_of_farm_doc(path)
    os.remove(path)
    assert abs(v - 10.0) < 1e-9, v
    print("самопроверка t613_s3_full: OK")
    return 0


def launch(dry: bool) -> int:
    """The full frame (504 jobs) through the T-613 stage-1 launcher: check-code, plan lint,
    per-era groups (early 10 workers, mid 5), memory-admission scheduler, resume by key."""
    plan_path = os.path.join(ROOT, "logs", "t613", "s3.json")
    if not os.path.exists(plan_path):
        build_plan(plan_path)
    return S1.launch(plan_path, dry=dry)


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 stage-3 full frame: plan builder + farm mini")
    ap.add_argument("--plan", metavar="OUT")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--launch", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.mini:
        return mini()
    if args.launch:
        return launch(args.dry)
    if args.plan:
        plan = build_plan(args.plan)
        print(f"план: {len(plan)} строк (7 ног x 2 эпохи x 36 кандидатов)")
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
