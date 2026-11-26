# -*- coding: utf-8 -*-
"""Independent recount of the T-421 rank report from raw per-candidate rows.

This reader does NOT import the builder. It recomputes pool counts, both rank_signal
calls, the seeded random-half controls, the named best candidates and the final verdict.
Any unmeasured monster gate is an error, not a refusal. Exit 1 on any disagreement.
"""
import argparse
import gzip
import hashlib
import io
import json
import math
import os
import random
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import rank_signal  # noqa: E402


def close(a, b):
    if a is None or b is None:
        return a is b
    return math.isclose(float(a), float(b), rel_tol=0.0, abs_tol=1e-9)


def control(rows, source, target, draws):
    n = len(rows)
    k = (n + 1) // 2
    selected = sorted(rows, key=lambda r: r[source]["ipf"], reverse=True)[:k]
    selected_median = statistics.median(r[target]["ipf"] for r in selected)
    seed = int(hashlib.sha256((source + target + str(n)).encode("ascii")).hexdigest()[:16], 16)
    rng = random.Random(seed)
    medians = sorted(statistics.median(r[target]["ipf"] for r in rng.sample(rows, k))
                     for _ in range(draws))
    return {"k": k, "selected_median": selected_median,
            "random_median": statistics.median(medians),
            "p_random_ge_selected": (1 + sum(v >= selected_median for v in medians)) / (draws + 1),
            "draws": draws}


def recount(pool):
    errors = []
    rows = pool.get("rows") or []

    def want(condition, message):
        if not condition:
            errors.append(message)

    want(len(rows) == pool["cards"], "cards %d != rows %d" % (pool["cards"], len(rows)))
    scored = sum(r.get("a") is not None and r.get("b") is not None for r in rows)
    gated = [r for r in rows if r.get("passport") and r.get("a") and r.get("b")]
    want(scored == pool["scored"], "scored %d != %d" % (pool["scored"], scored))
    want(len(gated) == pool["gated"], "gated %d != %d" % (pool["gated"], len(gated)))
    for r in rows:
        note = r.get("monster_note") or ""
        want(bool(note), "%s: monster note missing" % r["name"])
        want("не посчитана" not in note, "%s: monster UNMEASURED" % r["name"])
    for source, target, tag in (("a", "b", "A_to_B"), ("b", "a", "B_to_A")):
        expected = pool["directions"][tag]
        actual = rank_signal.signal([r[source]["ipf"] for r in gated],
                                    [r[target]["ipf"] for r in gated], tag)
        saved = expected["rank"]
        for key in ("n", "rho", "spread", "drift", "ratio", "allowed", "verdict"):
            if key in ("rho", "spread", "drift", "ratio"):
                want(close(saved.get(key), actual.get(key)), "%s %s: %s != %s" % (
                    tag, key, saved.get(key), actual.get(key)))
            else:
                want(saved.get(key) == actual.get(key), "%s %s: %s != %s" % (
                    tag, key, saved.get(key), actual.get(key)))
        if len(gated) >= 4:
            c = control(gated, source, target, expected["control"]["draws"])
            for key, value in c.items():
                saved_value = expected["control"][key]
                ok = close(saved_value, value) if isinstance(value, float) else saved_value == value
                want(ok, "%s control %s: %s != %s" % (tag, key, saved_value, value))
            best = max(gated, key=lambda r: r[source]["ipf"])
            want(best["name"] == expected["best"]["name"], tag + ": best name differs")
            for half in ("select", "judge"):
                source_half = best[source] if half == "select" else best[target]
                for key in ("ipf", "income", "floor", "trades"):
                    value, saved_value = source_half[key], expected["best"][half][key]
                    ok = close(saved_value, value) if isinstance(value, float) else saved_value == value
                    want(ok, "%s best %s %s differs" % (tag, half, key))
        else:
            want("control" not in expected and "best" not in expected, tag + ": control with too few candidates")
    permitted = bool(len(gated) >= 4 and all(
        pool["directions"][tag]["rank"].get("allowed") for tag in ("A_to_B", "B_to_A")))
    want(permitted == pool["permitted"], "permitted differs")
    want(("PERMITTED" if permitted else "REFUSED") == pool["verdict"], "verdict differs")
    return errors


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rows", default="logs/t421/rankcheck_rows.json.gz")
    ap.add_argument("--report", default="docs/reports/T421_newchamp_rankcheck.txt")
    ap.add_argument("--out", default="docs/reports/T421_newchamp_rankcheck_reader.txt")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        rows = []
        for i in range(20):
            a = {"ipf": float(i), "income": 100.0 + i, "floor": 50.0, "trades": i + 1}
            b = {"ipf": i + 0.01 * (i % 2), "income": 110.0 + i, "floor": 55.0, "trades": i + 2}
            rows.append({"name": str(i), "a": a, "b": b, "passport": True, "monster_note": "numeric"})
        dirs = {}
        for source, target, tag in (("a", "b", "A_to_B"), ("b", "a", "B_to_A")):
            sig = rank_signal.signal([r[source]["ipf"] for r in rows], [r[target]["ipf"] for r in rows], tag)
            c = control(rows, source, target, 10)
            best = max(rows, key=lambda r: r[source]["ipf"])
            dirs[tag] = {"rank": sig, "control": c,
                         "best": {"name": best["name"], "select": best[source], "judge": best[target]}}
        pool = {"symbol": "X", "era": "test", "cards": 20, "scored": 20, "gated": 20,
                "rows": rows, "directions": dirs, "permitted": True, "verdict": "PERMITTED"}
        assert not recount(pool), recount(pool)
        pool["directions"]["A_to_B"]["rank"]["rho"] += 0.1
        assert recount(pool), "a planted rank difference was not caught"
        empty_dirs = {tag: {"rank": rank_signal.signal([], [], tag)} for tag in ("A_to_B", "B_to_A")}
        empty = {"symbol": "E", "era": "test", "cards": 0, "scored": 0, "gated": 0,
                 "rows": [], "directions": empty_dirs, "permitted": False, "verdict": "REFUSED"}
        assert not recount(empty), recount(empty)
        print("self-test t421_rankcheck_reader: OK")
        return 0
    with gzip.open(os.path.join(ROOT, args.rows), "rt", encoding="utf-8") as fh:
        pools = json.load(fh)
    from provenance import stamp
    lines = ["T-421 RANK REPORT: INDEPENDENT RECOUNT",
             stamp(profile="independent recount of the fold rank report",
                   units={"pools": len(pools), "candidate rows": sum(p["cards"] for p in pools)},
                   window="2010-05-20..2022-05-01", source=args.rows),
             "rows: " + args.rows, ""]
    all_errors = []
    checks = 0
    for pool in pools:
        errors = recount(pool)
        checks += 2 + 2 * 8
        if pool["gated"] >= 4:
            checks += 2 * (6 + 1 + 8)
        lines.append("%s %s: cards %d scored %d passport %d verdict %s; differences %d" % (
            pool["symbol"], pool["era"], pool["cards"], pool["scored"], pool["gated"],
            pool["verdict"], len(errors)))
        lines.extend("  " + e for e in errors)
        all_errors.extend("%s %s: %s" % (pool["symbol"], pool["era"], e) for e in errors)
    report_path = os.path.join(ROOT, args.report)
    if os.path.isfile(report_path):
        text = io.open(report_path, encoding="utf-8").read()
        refused = sum(not p["permitted"] for p in pools)
        total = "TOTAL: REFUSED %d of %d measured pools; PERMITTED %d." % (
            refused, len(pools), len(pools) - refused)
        if total not in text:
            all_errors.append("report total missing or different: " + total)
        for pool in pools:
            if ("%s %s |" % (pool["symbol"], pool["era"])) not in text:
                all_errors.append("report pool missing: %s %s" % (pool["symbol"], pool["era"]))
    else:
        all_errors.append("report not found: " + args.report)
    lines += ["", "POOLS: %d; candidate rows: %d; rank/control checks: %d" % (
        len(pools), sum(p["cards"] for p in pools), checks),
        "DISAGREEMENTS: %d" % len(all_errors)]
    lines.extend(all_errors)
    out = os.path.join(ROOT, args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
