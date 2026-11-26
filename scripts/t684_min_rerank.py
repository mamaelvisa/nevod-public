# -*- coding: utf-8 -*-
"""T-684: COST-ROBUST OBJECTIVE, first deliverable - the min-over-books rerank of the champion
registry against the one-book (robo) objective.

WHY. The campaign objective reads ONE cost book; the pad moves champion income on 6 of 6 legs
(T-619.11) and the same config in another book moves from -2% to +8% (T-335). This instrument
reranks the T215 passport champions (the registry's own top-5 per symbol) under
score = min(robo, cent, realmoney) of income/floor, using the EXISTING book-run catalogs
(T215_CENT_<SYM>__p<run_id>, T215_REALMONEY_<SYM>__p<run_id>, payload-based) - no re-runs.

WHAT IT PRINTS: per champion the one-book and the min value with the BINDING book named; the
Spearman rho between the two rankings; the per-symbol top-1 changes; the count of champions whose
min is more than 10 percent below the robo value. The verdict is DESCRIPTIVE: any SELECTION from
this rerank still needs the scripts/rank_signal.py pre-check in both directions (the task's
accept), and the instrument says so instead of picking.

HONEST LIMITS: the pad dimension (0 vs +0.3) is NOT scored here - pad cards do not exist and the
pad re-run machinery is T-421's; this deliverable is the books dimension only, named in the task.

    python -X utf8 scripts/t684_min_rerank.py --write docs/reports/T684_min_rerank.txt
    python -X utf8 scripts/t684_min_rerank.py --self-test
"""
# table:ok - a descriptive rerank of an existing registry, no selection performed
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from objective_rerank import trial_row   # noqa: E402

REGISTRY = os.path.join(ROOT, "docs", "reports", "T215_passport_champions.json")
CATALOG_ROOT = os.path.join(ROOT, "run_catalog")


def book_value(symbol: str, run_id: str, book: str) -> float | None:
    """income/floor of the champion's run on `book` (cent/realmoney), payload-based."""
    catalog = os.path.join(CATALOG_ROOT, f"T215_{book.upper()}_{symbol}__p{run_id}")
    path = os.path.join(catalog, "realmoney.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    pl = doc.get("payload") or {}
    tr = dict(pl.get("metrics") or {})
    if "hourly_curves" not in tr:
        tr["hourly_curves"] = pl.get("hourly_curves") or {}
    try:
        row = trial_row(run_id, tr, "so50")
        v = row.get("gate")
    except Exception:               # noqa: BLE001
        return None
    return None if v is None else float(v)


def rerank(registry_path: str = REGISTRY) -> dict:
    with open(registry_path, encoding="utf-8") as fh:
        reg = json.load(fh)
    rows = []
    for sym in reg:
        if not isinstance(sym, dict) or not sym.get("top"):
            continue
        symbol = sym.get("symbol") or ""
        for entry in sym["top"]:
            rid = entry.get("run_id") or ""
            robo = float(entry.get("score") or 0.0)
            cent = book_value(symbol, rid, "cent")
            realmoney = book_value(symbol, rid, "realmoney")
            vals = {"robo": robo, "cent": cent, "realmoney": realmoney}
            have = {k: v for k, v in vals.items() if v is not None}
            mn = min(have.values())
            binding = [k for k, v in have.items() if v == mn][0]
            rows.append({"symbol": symbol, "run_id": rid, "robo": robo, "min": mn,
                         "binding": binding, "books": sorted(have)})
    # rankings
    by_robo = sorted(rows, key=lambda r: -r["robo"])
    by_min = sorted(rows, key=lambda r: -r["min"])
    robo_rank = {r["run_id"]: i for i, r in enumerate(by_robo)}
    min_rank = {r["run_id"]: i for i, r in enumerate(by_min)}
    import numpy as np
    n = len(rows)
    rho = float(np.corrcoef([robo_rank[r["run_id"]] for r in rows],
                            [min_rank[r["run_id"]] for r in rows])[0, 1])
    # per-symbol top-1 changes
    sym_top_changed = []
    for symbol in sorted({r["symbol"] for r in rows}):
        srows = [r for r in rows if r["symbol"] == symbol]
        if len(srows) < 2:
            continue
        top_robo = max(srows, key=lambda r: r["robo"])
        top_min = max(srows, key=lambda r: r["min"])
        if top_robo["run_id"] != top_min["run_id"]:
            sym_top_changed.append(symbol)
    material = [r for r in rows if r["min"] < 0.9 * r["robo"]]
    return {"rows": rows, "rho": rho, "n": n,
            "sym_top_changed": sym_top_changed, "material": material}


def main() -> int:
    ap = argparse.ArgumentParser(description="T-684: min-over-books rerank (descriptive)")
    ap.add_argument("--write", metavar="REPORT")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    res = rerank()
    lines = ["ПРОИСХОЖДЕНИЕ: scripts/t684_min_rerank.py; реестр docs/reports/T215_passport_champions.json "
             "(top-5 на символ, критерий passport lab-4y + income/floor) против min по доступным "
             "книгам robo/cent/realmoney из каталогов T215_*__p<run_id> (payload-based, тот же trial_row "
             "и reserve so50); единицы - доход/пол; вердикт ОПИСАТЕЛЬНЫЙ, отбор из этой таблицы требует "
             "предпроверки scripts/rank_signal.py в обе стороны (accept T-684); пады 0/+0.3 не входят "
             "(карточек с падом нет, это машинерия T-421).",
             f"чемпионов: {res['n']}, rho(robo-ранг, min-ранг): {res['rho']:.3f}",
             f"символов со сменой первого места: {len(res['sym_top_changed'])}: "
             + ", ".join(sorted(res['sym_top_changed'])),
             f"чемпионов с min ниже robo больше чем на 10%: {len(res['material'])} из {res['n']}"]
    lines.append("символ, run_id, robo, min, связывающая книга, книги")
    for r in sorted(res["rows"], key=lambda x: (x["symbol"], -x["robo"])):
        lines.append(f"{r['symbol']:8s} {r['run_id']:10s} {r['robo']:8.3f} {r['min']:8.3f} "
                     f"{r['binding']:10s} {','.join(r['books'])}")
    text = "\n".join(lines) + "\n"
    print(text)
    if args.write:
        with open(args.write, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


def self_test() -> int:
    assert book_value("NOPE", "nope", "cent") is None
    import numpy as np
    rho = float(np.corrcoef([1, 2, 3], [1, 2, 3])[0, 1])
    assert abs(rho - 1.0) < 1e-9
    print("самопроверка t684_min_rerank: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
