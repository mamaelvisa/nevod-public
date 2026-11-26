# -*- coding: utf-8 -*-
"""Catalog vacuum (user directive 2026-07-28, «оптимизация размера
картотеки»): strip the heavy per-trial payloads (cycles[], hourly_curves)
from NON-FINALIST cards of FINISHED current-core catalogs. Before
stripping, PRECOMPUTE the robustness metrics that the payloads feed
(pit_score, worst combined hourly floating) INTO the card's metrics, so
selection experiments (wf_reselect and kin) keep working without cycles.
Finalists (top-N by recovery factor + top-N shallowest floating) keep the
full payload for reports/verification. A stripped card gets
"payload_vacuumed": timestamp - and can always be recomputed exactly by
one engine run (determinism) on current-core catalogs.

NEVER run on: a catalog of a RUNNING campaign, or old-core catalogs whose
payload cannot be reproduced (their recompute would give different
numbers - archive those instead, see the 2026-07-28 disk audit).

    python -X utf8 scripts/catalog_vacuum.py run_catalog/<NAME> [...] \
        [--keep-top 25] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.provenance import seal                    # noqa: E402


def _log(msg: str) -> None:
    print(f"[vacuum {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _worst_float(curves: dict) -> float:
    worst = 0.0
    sides = [c.get("floating_min") or [] for c in (curves or {}).values()]
    n = min((len(s) for s in sides if s), default=0)
    for i in range(n):
        tot = sum((s[i] or 0.0) for s in sides if s and s[i] is not None)
        if tot < worst:
            worst = tot
    return worst


def vacuum(catalog: str, keep_top: int, dry: bool) -> tuple[int, int]:
    from python_bridge.catalog.store import RunCatalog
    from python_bridge.pit_profile import profile_cycles
    cat = RunCatalog(catalog)
    df = cat.query("SELECT run_id, MAX(recovery_factor) rf FROM test_runs "
                   "WHERE recovery_factor IS NOT NULL GROUP BY run_id")
    ranked = sorted(((str(r["run_id"]), float(r["rf"])) for _, r in df.iterrows()),
                    key=lambda t: -t[1])
    keep = {rid for rid, _ in ranked[:keep_top]}

    import glob as _glob
    saved = kept_full = 0
    # first pass: find the shallowest-floating finalists too (cheap scan of
    # candidates above rf>=1 only, mirroring wf_reselect's rule)
    floats: list[tuple[float, str]] = []
    cards = _glob.glob(os.path.join(catalog, "*.json"))
    cards = [p for p in cards if not os.path.basename(p).startswith(("_", "optuna", "wf_", "registry"))]
    rf_by_id = dict(ranked)
    for p in cards:
        rid = os.path.basename(p).rsplit("_", 1)[-1][:-5]
        if rf_by_id.get(rid, 0) < 1.0:
            continue
        try:
            doc = json.load(open(p, encoding="utf-8"))
            m = (doc.get("test_runs") or [{}])[0]
            m = m.get("metrics", m) or {}
            if m.get("hourly_curves"):
                floats.append((_worst_float(m["hourly_curves"]), rid))
        except Exception:  # noqa: BLE001
            continue
    floats.sort(reverse=True)  # closest to zero first
    keep |= {rid for _, rid in floats[:keep_top]}

    for p in cards:
        rid = os.path.basename(p).rsplit("_", 1)[-1][:-5]
        try:
            doc = json.load(open(p, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        changed = False
        for tr in doc.get("test_runs") or []:
            m = tr.get("metrics", tr) or {}
            cycles = m.get("cycles")
            curves = m.get("hourly_curves")
            if not cycles and not curves:
                continue
            if rid in keep:
                kept_full += 1
                break
            deposit = float(tr.get("deposit") or 10000.0)
            try:
                if cycles:
                    m.setdefault("pit_score", profile_cycles(cycles, deposit).pit_score)
            except Exception:  # noqa: BLE001
                pass
            if curves:
                m.setdefault("worst_hourly_floating", round(_worst_float(curves), 2))
            m.pop("cycles", None)
            m.pop("hourly_curves", None)
            m["payload_vacuumed"] = time.strftime("%Y-%m-%d %H:%M:%S")
            changed = True
        if changed and not dry:
            before = os.path.getsize(p)
            tmp = f"{p}.{os.getpid()}.tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                # RE-SEAL, обязательно (Т32, найдено 08.08.2026). Вакуум
                # МЕНЯЕТ данные карточки: срезает cycles/hourly_curves и
                # дописывает pit_score/worst_hourly_floating/payload_vacuumed.
                # Запись без seal() оставляла checksum от досрезанного
                # содержимого - карточка выглядела подделанной для любого,
                # кто её проверит. Так разошлись 1922 карточки семейства
                # KOPILKA (совпадение «вакуумирована <=> печать не сходится»
                # оказалось 5526 из 5526, то есть ровно 100%).
                # seal(keep_history=True) уносит прежний worker/checksum/hmac
                # в seal_history, поэтому след досрезанного состояния не
                # теряется - именно этого от перепечати и ждут.
                json.dump(seal(doc), fh, ensure_ascii=False)
            os.replace(tmp, p)
            saved += before - os.path.getsize(p)
        elif changed:
            saved += os.path.getsize(p)  # dry: rough upper bound
    return saved, kept_full


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("catalogs", nargs="+")
    ap.add_argument("--keep-top", type=int, default=25)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    total = 0
    for c in args.catalogs:
        saved, kept = vacuum(c, args.keep_top, args.dry_run)
        total += saved
        _log(f"{c}: {'would free' if args.dry_run else 'freed'} {saved/1e9:.2f} GB "
             f"(full payload kept on {kept} finalists)")
    _log(f"TOTAL {'(dry)' if args.dry_run else ''}: {total/1e9:.2f} GB")


if __name__ == "__main__":
    main()
