# -*- coding: utf-8 -*-
"""T-421 new-champion rank pre-check on the REAL selection pool.

For every completed leg-era card, cut the campaign window at one common midpoint.
Each half gets liquidation income (closed cycles plus the floating-mark delta) and
its own canonical capital floor. The objective is python_bridge.objective.gate_objective,
exactly as in the campaign. The default passport gate is champion_judge fold on the full
card and its leg-era IS window, so rank_signal measures the pool from which a champion
can actually be selected. The lab-4y profile remains available as a diagnostic.

Both split directions are required. The random-half control uses 200 seeded subsets
of the same size as the selected top half. No card is crowned unless both rank_signal
verdicts allow it. This script only measures and reports; it never changes a champion.

Usage:
  python -X utf8 scripts/t421_rankcheck.py --self-test
  python -X utf8 scripts/t421_rankcheck.py --only NZDUSD:mid --out logs/t421/rank_mini.txt
  python -X utf8 scripts/t421_rankcheck.py --out docs/reports/T421_newchamp_rankcheck.txt
"""
import argparse
import datetime as dt
import functools
import gzip
import hashlib
import io
import json
import math
import os
import random
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge.catalog import cardfile  # noqa: E402
from python_bridge.objective import ObjectiveUnavailable, floor_of, gate_objective  # noqa: E402
import rank_signal  # noqa: E402

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCHF", "NZDUSD", "USDCAD")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
RANDOM_DRAWS = 200


def epoch(text):
    return int(dt.datetime.fromisoformat(text).replace(tzinfo=dt.timezone.utc).timestamp())


def close_epoch(cycle):
    ts = cycle.get("close_time") if isinstance(cycle, dict) else cycle[1]
    if not ts:
        return None
    if isinstance(ts, (int, float)):
        return int(ts)
    return int(dt.datetime.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S").replace(
        tzinfo=dt.timezone.utc).timestamp())


def close_profit(cycle):
    return float(cycle.get("profit") or 0.0) if isinstance(cycle, dict) else float(cycle[2])


def mark_before(curve, limit):
    """Last non-None floating_close strictly before limit; zero before the first mark."""
    last = 0.0
    for h, v in sorted(zip(curve.get("hour_epoch") or [], curve.get("floating_close") or [])):
        if int(h) >= limit:
            break
        if v is not None:
            last = float(v)
    return last


def half_metrics(tr, start, end):
    """Slice one card into [start, end), preserving the canonical objective inputs."""
    hc0 = tr.get("hourly_curves") or {}
    hc = {}
    for side, cur in hc0.items():
        if not isinstance(cur, dict):
            continue
        hours = [int(h) for h in (cur.get("hour_epoch") or [])]
        keep = [i for i, h in enumerate(hours) if start <= h < end]
        out = {}
        for key, val in cur.items():
            if isinstance(val, list) and len(val) == len(hours):
                out[key] = [val[i] for i in keep]
            else:
                out[key] = val
        hc[side] = out
    cycles = []
    for c in tr.get("cycles") or []:
        if isinstance(c, dict) and not c.get("closed"):
            continue
        ts = close_epoch(c)
        if ts is not None and start <= ts < end:
            cycles.append(c)
    floating_delta = 0.0
    for cur in hc0.values():
        if isinstance(cur, dict):
            floating_delta += mark_before(cur, end) - mark_before(cur, start)
    income = sum(close_profit(c) for c in cycles) + floating_delta
    return {"hourly_curves": hc, "net_profit_liquidation": income, "trades": len(cycles)}


def score_half(metrics):
    """The campaign objective plus its named numerator, denominator and trades."""
    try:
        ipf = float(gate_objective(metrics))
        est, _mode, _hours = floor_of(metrics)
    except (ObjectiveUnavailable, TypeError, ValueError):
        return None
    return {"ipf": ipf, "income": float(metrics["net_profit_liquidation"]),
            "floor": float(est.floor), "trades": int(metrics["trades"])}


def read_pool(symbol, era, profile="fold"):
    import champion_judge as cj

    # Use the private, conflict-free Dukascopy H1 tape built for this task. The shared
    # tick_cache has no historical bars, and mixing another tape would change the gate.
    judge_root = os.path.join(ROOT, "logs", "t421", "judge_root")
    judge_cache = os.path.join(judge_root, "tick_cache")
    if not os.path.isdir(judge_cache) or not any(
            n.startswith(symbol + "_H1_") and n.endswith("_rates.parquet")
            for n in os.listdir(judge_cache)):
        raise RuntimeError("prepared Dukascopy H1 missing for " + symbol)
    cj.ROOT = judge_root
    # Excursion answers depend only on their arguments, not on the candidate. Cache
    # them in-process without changing the judge or its verdict.
    cj.max_excursion = functools.lru_cache(maxsize=256)(cj.max_excursion)
    cj.max_excursion_date = functools.lru_cache(maxsize=16)(cj.max_excursion_date)
    d0, d1 = ERAS[era]
    start, stop = epoch(d0), epoch(d1)
    mid = (start + stop) // 2
    cat = os.path.join(ROOT, "run_catalog", "T421_NEWCHAMP_%s_%s" % (symbol, era))
    rows, failures = [], Counter()
    cards = 0
    for path in cardfile.card_paths(cat):
        name = os.path.basename(path)
        if "_NA_NA_NA_BS_" not in name or ".cert." in name:
            continue
        try:
            card = cardfile.read_json(path)
        except (OSError, ValueError, EOFError):
            failures["unreadable_card"] += 1
            continue
        tr = (card.get("test_runs") or [{}])[0] or {}
        if tr.get("net_profit_liquidation") is None or not tr.get("hourly_curves"):
            continue
        cards += 1
        a = score_half(half_metrics(tr, start, mid))
        b = score_half(half_metrics(tr, mid, stop))
        # The campaign window is known input. Without it the judge infers the end
        # from the last CLOSED basket, which can be years before the actual slice
        # when a grid carries an open basket at the window edge.
        card["window"] = (d0, d1)
        cert = cj.judge_card(card, symbol, profile, card_ref=name,
                             is_window=(d0, d1) if profile == "fold" else None)
        passport = bool(cert.get("passed"))
        hard_fail = list(cert.get("hard_fail") or [])
        monster_note = str((cert.get("criteria") or {}).get("has_monster", {}).get("note") or "")
        if "не посчитана" in monster_note:
            raise RuntimeError("unmeasured monster gate %s %s %s: %s" % (
                symbol, era, name, monster_note))
        if not passport:
            failures[hard_fail[0] if hard_fail else "passport"] += 1
        rows.append({"name": name, "a": a, "b": b, "passport": passport,
                     "hard_fail": hard_fail, "monster_note": monster_note})
        del card
    return {"symbol": symbol, "era": era, "profile": profile,
            "catalog": os.path.relpath(cat, ROOT),
            "start": d0, "end": d1, "mid": dt.datetime.fromtimestamp(
                mid, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "cards": cards, "failures": dict(failures), "rows": rows}


def random_control(rows, source, target, draws=RANDOM_DRAWS):
    """Median of the selected top half against seeded random halves on the other half."""
    n = len(rows)
    k = (n + 1) // 2
    selected = sorted(rows, key=lambda r: r[source]["ipf"], reverse=True)[:k]
    selected_median = rank_signal._median([r[target]["ipf"] for r in selected])
    seed = int(hashlib.sha256((source + target + str(n)).encode("ascii")).hexdigest()[:16], 16)
    rng = random.Random(seed)
    random_medians = []
    for _ in range(draws):
        subset = rng.sample(rows, k)
        random_medians.append(rank_signal._median([r[target]["ipf"] for r in subset]))
    random_medians.sort()
    p = (1 + sum(v >= selected_median for v in random_medians)) / (draws + 1)
    return {"k": k, "selected_median": selected_median,
            "random_median": rank_signal._median(random_medians),
            "p_random_ge_selected": p, "draws": draws}


def judge_pool(pool):
    gated = [r for r in pool["rows"] if r["passport"] and r["a"] and r["b"]]
    out = {k: pool[k] for k in ("symbol", "era", "profile", "catalog", "start", "end", "mid", "cards", "failures")}
    out["scored"] = sum(bool(r["a"] and r["b"]) for r in pool["rows"])
    out["gated"] = len(gated)
    out["rows"] = pool["rows"]
    out["directions"] = {}
    for source, target, tag in (("a", "b", "A_to_B"), ("b", "a", "B_to_A")):
        sig = rank_signal.signal([r[source]["ipf"] for r in gated],
                                 [r[target]["ipf"] for r in gated], tag)
        direction = {"rank": sig}
        if len(gated) >= 4:
            direction["control"] = random_control(gated, source, target)
            best = max(gated, key=lambda r: r[source]["ipf"])
            direction["best"] = {"name": best["name"], "select": best[source], "judge": best[target]}
        out["directions"][tag] = direction
    out["permitted"] = bool(len(gated) >= 4 and all(
        out["directions"][tag]["rank"].get("allowed") for tag in ("A_to_B", "B_to_A")))
    out["verdict"] = "PERMITTED" if out["permitted"] else "REFUSED"
    return out


def render(results):
    """table:ok - rank diagnostics, not a lever's paired run-result table.

    Candidate rows carry trades and income/floor halves where a candidate is named.
    No pooled money verdict is made here; a refusal means that no candidate may be named.
    """
    from provenance import stamp
    lines = ["T-421 NEW CHAMPIONS: RANK PRE-CHECK ON THE PASSPORTED SELECTION POOL",
             stamp(profile="lab / fold passport / Dukascopy H1",
                   units={"pools": len(results), "cards": sum(r["cards"] for r in results),
                          "passported": sum(r["gated"] for r in results)},
                   window="2010-05-20..2022-05-01",
                   source="scripts/t421_rankcheck.py; logs/t421/rankcheck_rows.json.gz"),
             "Objective: canonical gate_objective on each half; income = closed + floating delta.",
             "Passport: champion_judge %s on the full card (structural gate sees both halves)." % (
                 results[0].get("profile", "fold") if results else "fold"),
             "Rule: rho > 0.4 AND drift/spread < 1.0 in BOTH directions; random control: 200 draws.",
             ""]
    for r in results:
        lines.append("%s %s | %s..%s | mid %s | cards %d scored %d passport %d -> %s" % (
            r["symbol"], r["era"], r["start"], r["end"], r["mid"], r["cards"],
            r["scored"], r["gated"], r["verdict"]))
        if r["failures"]:
            lines.append("  exclusions: " + json.dumps(r["failures"], ensure_ascii=False, sort_keys=True))
        for tag in ("A_to_B", "B_to_A"):
            d = r["directions"][tag]
            sig = d["rank"]
            lines.append("  %-6s n %d rho %+.3f spread %.4f drift %.4f d/s %s -> %s" % (
                tag, sig.get("n", 0), sig.get("rho", 0.0), sig.get("spread", 0.0),
                sig.get("drift", 0.0), str(sig.get("ratio")), sig["verdict"]))
            if "control" in d:
                c = d["control"]
                lines.append("    control: top-half %.4f vs random-half %.4f; p(random >= selected) %.3f; k %d" % (
                    c["selected_median"], c["random_median"], c["p_random_ge_selected"], c["k"]))
            if r["permitted"] and "best" in d:
                b = d["best"]
                for label, half in (("select", b["select"]), ("judge", b["judge"])):
                    lines.append("    %s %s: ipf %.4f income %.2f floor %.2f trades %d" % (
                        label, b["name"], half["ipf"], half["income"], half["floor"], half["trades"]))
        lines.append("")
    refused = sum(not r["permitted"] for r in results)
    lines.append("TOTAL: REFUSED %d of %d measured pools; PERMITTED %d." % (
        refused, len(results), len(results) - refused))
    lines.append("A REFUSED pool produces no champion; the incumbent stays and no OOS judge is launched.")
    return "\n".join(lines) + "\n"


def self_test():
    hours = [3600, 7200, 10800, 14400]
    tr = {"hourly_curves": {"long": {"hour_epoch": hours, "floating_close": [10.0, -20.0, -5.0, 30.0],
                                     "floating_min": [0.0, -40.0, -25.0, -10.0],
                                     "margin_close": [100.0] * 4}},
          "cycles": [{"closed": True, "close_time": "1970-01-01T02:00:00", "profit": 7.0},
                     {"closed": True, "close_time": "1970-01-01T04:00:00", "profit": 11.0}]}
    a = half_metrics(tr, 0, 10000)
    b = half_metrics(tr, 10000, 20000)
    assert a["net_profit_liquidation"] == 7.0 - 20.0, a
    assert b["net_profit_liquidation"] == 11.0 + 50.0, b
    assert a["trades"] == b["trades"] == 1
    assert score_half(a)["floor"] > 0 and score_half(b)["income"] == 61.0
    rows = []
    for i in range(20):
        rows.append({"passport": True, "a": {"ipf": float(i)}, "b": {"ipf": i + 0.01 * (i % 2)}})
    assert random_control(rows, "a", "b", draws=10)["selected_median"] > 10
    assert rank_signal.signal([r["a"]["ipf"] for r in rows], [r["b"]["ipf"] for r in rows])["allowed"]
    print("self-test t421_rankcheck: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", default="", help="SYMBOL:ERA")
    ap.add_argument("--profile", choices=("fold", "lab-4y"), default="fold")
    ap.add_argument("--out", default="docs/reports/T421_newchamp_rankcheck.txt")
    ap.add_argument("--json-out", default="logs/t421/rankcheck_rows.json.gz")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    pairs = [(s, e) for e in ERAS for s in LEGS]
    if args.only:
        symbol, era = args.only.split(":", 1)
        pairs = [(symbol.upper(), era)]
    results = []
    for symbol, era in pairs:
        cat = os.path.join(ROOT, "run_catalog", "T421_NEWCHAMP_%s_%s" % (symbol, era))
        if not os.path.isdir(cat):
            continue
        print("reading %s %s" % (symbol, era), flush=True)
        result = judge_pool(read_pool(symbol, era, profile=args.profile))
        results.append(result)
        print("%s %s: cards %d passport %d -> %s" % (
            symbol, era, result["cards"], result["gated"], result["verdict"]), flush=True)
    text = render(results)
    out = os.path.join(ROOT, args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(text)
    js = os.path.join(ROOT, args.json_out)
    os.makedirs(os.path.dirname(js), exist_ok=True)
    with gzip.open(js, "wt", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, separators=(",", ":"))
    print(text, end="")
    print("report:", args.out)
    print("rows:", args.json_out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
