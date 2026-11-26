#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Paired judge: a v2-space campaign champion vs the T-102 champions' bases.

WHY. The v2 search space (bands 2-50/2-40, tier axes, T-139) opened 24.08.
Its campaigns' champions are IS-picks of a NEW space - the honest first
question is not "is the IS number bigger" but "how does the v2 champion
behave OUT of its window, on the quarters where the v1 champions' baselines
are already paid for" (T101_GUARD base_il rows, interleaved). The champion's
own IS window (2025-01..06) overlaps 2 of the 18 quarters - the other 16 are
out-of-sample for it.

WHAT. Picks the campaign champion by the campaign's own objective
(income_per_floor: net_liq over |own floor|), runs it over the census
quarters of the reference config (LOCAL pool - the farm belongs to the
running campaigns), and judges PAIRED per quarter against every T-102
base_il row set of the symbol: hangs, median, income/floor, paired median -
the family judge's four coordinates.

    python -X utf8 scripts/v2_champion_judge.py run_catalog/V6_AUDUSD_V2
    python -X utf8 scripts/v2_champion_judge.py run_catalog/V6_AUDUSD_V2 --judge
    python -X utf8 scripts/v2_champion_judge.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import statistics as st
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

DEPOSIT = 10000.0

#: the T-102 ten's per-symbol members; base_il rows live in their guard dirs
BASELINES = {
    "AUDUSD": ["7c0a3368", "9dfdd010", "13e93eed", "2f43f7b2", "e7410651"],
    "GBPUSD": ["be76e259", "629814ed", "dbd3f158", "0359d09e", "0890be95"],
}
#: census reference per symbol (windows to run the v2 champion over)
CENSUS_RID = {"AUDUSD": "7c0a3368", "GBPUSD": "be76e259"}


def guard_dir(rid: str) -> str:
    return ("run_catalog/T101_GUARD_MINI" if rid == "7c0a3368"
            else f"run_catalog/T101_GUARD_{rid}")


def campaign_symbol(catalog: str) -> str:
    """From card FILENAMES (configs do not carry the symbol)."""
    for p in cardfile.card_paths(catalog):
        base = os.path.basename(p)
        if base.startswith("_"):
            continue
        return base.split("_")[0]
    raise SystemExit(f"ОТКАЗ: в {catalog} нет карточек")


def floor_of(tr: dict):
    """|sum of per-side floating minima| - payload_row's own convention."""
    hc = tr.get("hourly_curves") or {}
    worst = None
    for key in ("long", "short"):
        fm = [x for x in ((hc.get(key) or {}).get("floating_min") or [])
              if x is not None]
        if fm:
            worst = (worst or 0.0) + min(fm)
    return abs(worst) if worst is not None else None


def pick_champion(catalog: str) -> tuple:
    """(run_id, config, ipf) - max net_liq / |own floor| (campaign objective)."""
    best = None
    for p in cardfile.card_paths(catalog):
        if os.path.basename(p).startswith("_"):
            continue
        try:
            doc = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        tr = (doc.get("test_runs") or [{}])[0]
        m = tr.get("metrics") or tr
        liq = m.get("net_profit_liquidation")
        cfg = doc.get("config")
        if liq is None or not cfg:
            continue
        floor = floor_of(tr)
        if not floor:
            continue
        ipf = float(liq) / floor
        if best is None or ipf > best[2]:
            best = (doc.get("run_id") or os.path.basename(p), cfg, ipf)
    if best is None:
        raise SystemExit(f"ОТКАЗ: в {catalog} нет карточки с кривыми и деньгами")
    return best


def census_windows(rid: str) -> list:
    p = os.path.join(ROOT, "run_catalog", f"T4B_QUARTER_CENSUS_{rid}",
                     "quarters.json")
    rows = cardfile.read_json(p)["rows"]
    return [tuple(r["window"]) for r in rows if r.get("error") is None]


def out_paths(catalog: str) -> tuple:
    name = os.path.basename(catalog.rstrip("/\\"))
    d = os.path.join(ROOT, "run_catalog", f"V2JUDGE_{name}")
    os.makedirs(d, exist_ok=True)
    return d, os.path.join(d, "runs.json")


def _one(job):
    from datetime import datetime
    from config_ab import payload_row
    cfg, symbol, w0, w1 = job
    t0 = time.time()
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        res = run_one_trial(cfg, symbol, datetime.fromisoformat(w0),
                            datetime.fromisoformat(w1),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            use_interleaved=True, reference_deposit=DEPOSIT)
        return payload_row("v2champ", w0, w1, res, [], t0)
    except Exception as e:                                  # noqa: BLE001
        return {"arm": "v2champ", "window": [w0, w1],
                "error": f"{type(e).__name__}: {str(e)[:200]}",
                "seconds": round(time.time() - t0, 1)}


def row_fingerprint(cfg: dict, symbol: str, w0: str, w1: str) -> str:
    """T-504 / rv-drivers-5 H2: the resume key is the champion's INPUT, not the
    window. champion.json was rewritten with each new pick while rows of the
    old champion stayed "done", and the judge printed one verdict for
    champion B built from A's and B's quarters. The flags mirror _one's
    run_one_trial kwargs through config_ab's canonical list."""
    from python_bridge.catalog.fingerprint import config_fingerprint
    from config_ab import _worker_flags
    return config_fingerprint(dict(cfg, symbol=symbol), (w0, w1),
                              worker_flags=_worker_flags(DEPOSIT, True),
                              deposit=DEPOSIT, ledger_sweep=True)


def current_rows(d: str) -> list:
    """Rows of the champion named in champion.json, and only those: a row
    whose fingerprint differs (another champion) or is absent (written
    before T-504 - unknown) is not part of this champion's verdict."""
    from python_bridge.catalog.fingerprint import FP_KEY
    meta = json.load(open(os.path.join(d, "champion.json"), encoding="utf-8"))
    cfg = meta.get("config")
    if not cfg:
        raise SystemExit("ОТКАЗ (T-504): champion.json без конфига - чьи строки "
                         "в runs.json, неизвестно; перезапустите прогон")
    rows = json.load(open(os.path.join(d, "runs.json"), encoding="utf-8"))
    return [r for r in rows if not r.get("error") and r.get(FP_KEY)
            and r.get(FP_KEY) == row_fingerprint(cfg, meta["symbol"], *r["window"])]


def run(catalog: str, workers: int) -> None:
    import concurrent.futures as cf
    symbol = campaign_symbol(catalog)
    rid, cfg, ipf = pick_champion(catalog)
    print(f"чемпион {catalog}: {rid} (доход/пол IS = {ipf:.3f}), символ {symbol}")
    wins = census_windows(CENSUS_RID[symbol])
    d, state = out_paths(catalog)
    json.dump({"champion": rid, "symbol": symbol, "picked_by": "income_per_floor",
               "config": cfg},
              open(os.path.join(d, "champion.json"), "w", encoding="utf-8"))
    rows = []
    done = set()
    if os.path.exists(state):
        from python_bridge.catalog.fingerprint import FP_KEY, archive_superseded
        old = json.load(open(state, encoding="utf-8"))
        rows = [r for r in old if not r.get("error") and r.get(FP_KEY)
                and r.get(FP_KEY) == row_fingerprint(cfg, symbol, *r["window"])]
        stale = [r for r in old if not any(r is x for x in rows)]
        if stale:
            # another champion's (or an unknown) rows: moved aside, not lost
            archive_superseded(os.path.join(d, "runs_superseded.json"), stale)
            print(f"  [T-504] строк другого чемпиона или с ошибкой: {len(stale)} - "
                  f"отложены в runs_superseded.json, кварталы пересчитываются")
        done = {tuple(r["window"]) for r in rows}
    jobs = [(cfg, symbol, w0, w1) for w0, w1 in wins if (w0, w1) not in done]
    print(f"кварталов {len(wins)}, к счёту {len(jobs)}, локально {workers} воркера")
    with cf.ProcessPoolExecutor(max_workers=workers) as ex:
        for i, row in enumerate(ex.map(_one, jobs), 1):
            if not row.get("error"):
                row["input_fp"] = row_fingerprint(cfg, symbol, *row["window"])
            rows.append(row)
            json.dump(rows, open(state, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            tag = (f"ОШИБКА {row['error']}" if row.get("error") else
                   f"net_liq {row['net_profit_liquidation']:>9,.0f} висяк "
                   f"{(row.get('hang') or 0):>8,.0f}")
            print(f"  [{i}/{len(jobs)}] {row['window'][0]}: {tag} "
                  f"({row['seconds']:.0f} с)", flush=True)


def judge(catalog: str) -> int:
    symbol = campaign_symbol(catalog)
    d, state = out_paths(catalog)
    champ_meta = json.load(open(os.path.join(d, "champion.json"), encoding="utf-8"))
    rows = current_rows(d)
    mine = {tuple(r["window"]): r for r in rows}
    print(f"v2-чемпион {champ_meta['champion']} ({symbol}): кварталов {len(mine)}")
    nl = [r["net_profit_liquidation"] for r in mine.values()]
    wf = [r["worst_floating"] for r in mine.values()
          if r.get("worst_floating") is not None]
    hangs = sum(1 for r in mine.values() if (r.get("hang") or 0) < -1)
    floor = abs(min(wf)) if wf else None
    med = st.median(nl) if nl else None
    print(f"  сам по себе: висяков {hangs}/{len(mine)}, медиана {med:.1f}, "
          f"доход/пол {(med / floor if floor else float('nan')):.4f}, "
          f"сумма {sum(nl):,.0f}")
    print(f"\nПАРНО против баз T-102 ({symbol}):")
    print("база        n    его висяки  медиана    парная-мед  кв+  (v2 - база)")
    wins_h = wins_m = n_pairs = 0
    for rid in BASELINES[symbol]:
        p = os.path.join(ROOT, guard_dir(rid), "runs.json")
        try:
            base_rows = [r for r in cardfile.read_json(p)
                         if r.get("arm") == "base_il" and r.get("error") is None]
        except OSError:
            print(f"{rid}: нет runs.json - пропущен")
            continue
        base = {tuple(r["window"]): r for r in base_rows}
        common = sorted(set(base) & set(mine))
        if len(common) < 10:
            print(f"{rid}: общих окон {len(common)} - мало, пропущен")
            continue
        d_liq = [mine[w]["net_profit_liquidation"] - base[w]["net_profit_liquidation"]
                 for w in common]
        b_h = sum(1 for w in common if (base[w].get("hang") or 0) < -1)
        m_h = sum(1 for w in common if (mine[w].get("hang") or 0) < -1)
        b_med = st.median([base[w]["net_profit_liquidation"] for w in common])
        plus = sum(1 for x in d_liq if x > 0)
        n_pairs += 1
        wins_h += (m_h < b_h)
        wins_m += (st.median(d_liq) > 0)
        print(f"{rid}  {len(common):>3}  {m_h:>2} против {b_h:<2} "
              f"{b_med:>8.1f} {st.median(d_liq):>+11.1f} {plus:>3}/{len(common)}")
    print(f"\nЗНАК ПО БАЗАМ: висяков меньше {wins_h}/{n_pairs}, "
          f"парная медиана в плюс {wins_m}/{n_pairs}")
    print("Оговорка: v2-чемпион - IS-пик своего окна (2 квартала из выборки "
          "его IS); остальное для него OOS, для баз - их перепись.")
    return 0


def self_test() -> int:
    tr = {"hourly_curves": {"long": {"floating_min": [-100.0, -50.0]},
                            "short": {"floating_min": [-200.0]}}}
    assert floor_of(tr) == 300.0
    assert floor_of({"hourly_curves": {}}) is None
    # pairing math: one common window, diff = +5
    mine = {("a", "b"): {"net_profit_liquidation": 15.0, "hang": 0}}
    base = {("a", "b"): {"net_profit_liquidation": 10.0, "hang": -5}}
    common = sorted(set(base) & set(mine))
    d = [mine[w]["net_profit_liquidation"] - base[w]["net_profit_liquidation"]
         for w in common]
    assert d == [5.0]
    print("самопроверка v2_champion_judge: OK (пол суммой сторон, парная разность)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("catalog", nargs="?")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.catalog:
        ap.error("нужен каталог кампании или --self-test")
    if a.judge:
        return judge(a.catalog)
    run(a.catalog, a.workers)
    return judge(a.catalog)


if __name__ == "__main__":
    sys.exit(main())
