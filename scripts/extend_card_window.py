# -*- coding: utf-8 -*-
"""N2 (ROADMAP.md §N) - extend ONE catalog card's tested window to a new
end date, using the project's standard "full recipe" (LAB_MANUAL.md: swap
ON, commission ON, delay 0/0, check-stop-out+truncate, leverage 1:500,
deposit $10000) - the same recipe every reference/campaign run in this
project uses for comparability. If a card was originally tested under a
DIFFERENT recipe, this is not a true continuation of it (the recipe isn't
stored per-card today - a known gap, not silently papered over: the
printed report says which recipe THIS run used, so a mismatch is visible,
just not auto-detected).

Only extends the MISSING tail (the day after the card's latest python
test_run's period_end, through --new-date-to or today) - not a full
re-run of the whole history. Appends the result as a new test_runs entry
(store.py's documented "new test periods get APPENDED" behavior) and
prints catalog/freshness.py's N4 drift_check verdict comparing the new
period's characteristics against the card's prior ones.

Usage:
    python scripts/extend_card_window.py <run_id> [--catalog run_catalog/EURUSD_v5_fullcosts]
                                                   [--symbol EURUSD] [--new-date-to 2025-09-01]
"""
# netprofit:ok - печатает итог продлённого окна карточки как диагностику, вердикта не выносит.
# Правило и цена ошибки: scripts/net_profit_lint.py (T-315, 15.09.2026).
import argparse
import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.catalog.freshness import drift_check, extension_fingerprint  # noqa: E402
from python_bridge.catalog.store import RunCatalog  # noqa: E402

# Same standard recipe scripts/recompute_top.py's WORKER_FLAGS uses -
# see that file's own comment for why: this project's comparability
# baseline across every campaign/reference run.
WORKER_FLAGS = [
    "--reference-deposit", "10000", "--grace-period-days", "21",
    "--direction", "both", "--check-stop-out", "--account-leverage", "500",
    "--stop-out-level-percent", "50.0", "--truncate-at-stop-out",
    "--enable-swap", "--enable-commission", "--delay-min-ms", "0", "--delay-max-ms", "0",
]


def _latest_python_test_run(doc: dict) -> dict | None:
    py_runs = [t for t in doc.get("test_runs", []) if t.get("engine") == "python" and t.get("period")]
    if not py_runs:
        return None
    return max(py_runs, key=lambda t: t["period"][1])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_id")
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog", "EURUSD_v5_fullcosts"))
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--new-date-to", help="YYYY-MM-DD, default: today")
    ap.add_argument("--timeout-sec", type=int, default=1800)
    args = ap.parse_args()

    catalog = RunCatalog(args.catalog)
    doc = catalog.get_document(args.run_id)
    prior = _latest_python_test_run(doc)
    if prior is None:
        raise SystemExit(
            f"run_id {args.run_id} has no prior python test_run - nothing to extend "
            f"(that's D2's 'never_tested' case, not N2's)")

    old_period_end = date.fromisoformat(prior["period"][1][:10])
    new_date_from = old_period_end + timedelta(days=1)
    new_date_to = (date.fromisoformat(args.new_date_to) if args.new_date_to
                   else datetime.now().date())
    if new_date_to <= new_date_from:
        raise SystemExit(
            f"nothing to extend: card's latest period already ends {old_period_end}, "
            f"requested end {new_date_to} is not after that")

    print(f"extending {args.run_id}: {new_date_from} -> {new_date_to} "
          f"(prior window ended {old_period_end})")

    scratch = os.path.join(ROOT, "run_catalog", "_extend_scratch")
    os.makedirs(scratch, exist_ok=True)
    cfg_path = os.path.join(scratch, f"{args.run_id}.json")
    with open(cfg_path, "w") as f:
        json.dump(doc["config"], f)

    cmd = [sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
           cfg_path, args.symbol, new_date_from.isoformat(), new_date_to.isoformat(), *WORKER_FLAGS]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=args.timeout_sec)
    if res.returncode != 0:
        raise SystemExit(f"extension trial failed:\n{(res.stderr or '')[-2000:]}")
    payload = json.loads(res.stdout.strip().splitlines()[-1])
    metrics = payload["metrics"]

    # T-073: кривые приезжают в payload и раньше не переносились в карточку.
    if payload.get("hourly_curves"):
        metrics["hourly_curves"] = payload["hourly_curves"]
    catalog.add_test_result(
        args.run_id, engine="python",
        period=(new_date_from.isoformat(), new_date_to.isoformat()),
        metrics=metrics, warnings=payload.get("warnings"),
        tick_cache_sha256=payload.get("tick_cache_sha256"),
    )
    print(f"appended new test_run: recovery_factor={metrics.get('equity_recovery_factor')} "
          f"profit={metrics.get('net_profit')} trades={metrics.get('trades')}")

    # N4 drift check: prior window's own characteristics vs. this extension's.
    prior_days = (date.fromisoformat(prior["period"][1][:10])
                  - date.fromisoformat(prior["period"][0][:10])).days
    extension_days = (new_date_to - new_date_from).days
    original_fp = extension_fingerprint(prior, prior_days)
    extension_fp = extension_fingerprint(metrics, extension_days)
    verdict = drift_check(original_fp, extension_fp)

    print("\nN4 drift check (does the extension still look like the same set?):")
    for field, detail in verdict["fields"].items():
        flag = "OK" if detail["within_tolerance"] else "DRIFTED"
        print(f"  {field}: original={detail['original']} extension={detail['extension']} "
              f"delta={detail['delta']} [{flag}]")
    print(f"  overall: {'WITHIN TOLERANCE' if verdict['within_tolerance'] else 'DRIFTED - review before trusting this card as still current'}")

    catalog.close()


if __name__ == "__main__":
    main()
