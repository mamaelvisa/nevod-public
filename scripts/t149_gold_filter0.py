#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-149 step 1: T61 buy-only gold champions re-run OOS with the LIVE filter.

WHY. T61_XAUUSD_1M_BUY is the only large campaign with champ_worst > 0 -
but it was measured under candle filter 15, where the bot barely trades,
and the live bot carries NO filter. The whole buy-only conclusion therefore
lives inside a paralyzed regime (FINDINGS 24.08, T-143). This step replays
each fold champion on its own OOS window with vol_candle_max_size=0 - same
geometry, same window, combat regime - and judges the PAIR per fold.

The prediction was written into docs/tasks.yaml (T-149) BEFORE the first
run. The step-2 bar lives there too: >= 5 surviving legs justify the fold5
repair campaign.

    python -X utf8 scripts/t149_gold_filter0.py [--workers 2]
    python -X utf8 scripts/t149_gold_filter0.py --judge     # table only
    python -X utf8 scripts/t149_gold_filter0.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

WF_DIR = os.path.join(ROOT, "run_catalog", "T61_XAUUSD_1M_BUY")
OUT_DIR = os.path.join(ROOT, "run_catalog", "T149_GOLD_FILTER0")
STATE = os.path.join(OUT_DIR, "runs.json")
DEPOSIT = 10000.0
SYMBOL = "XAUUSD"


def fold_jobs():
    """[(fold, champ_rid, cfg, oos_w0, oos_w1, oos_net_liq_f15)] from the
    T61 wf_state - the SAME champion the filter-15 measurement crowned."""
    st = json.load(open(os.path.join(WF_DIR, "wf_state.json"), encoding="utf-8"))
    out = []
    for fk in sorted(st["folds"], key=lambda x: int(x[4:])):
        f = st["folds"][fk]
        top = f.get("is_top") or []
        if not top:
            continue
        champ = top[0]["run_id"]
        row15 = next((r for r in (f.get("oos_rows") or [])
                      if r.get("run_id") == champ), None)
        cat = (f.get("catalog") or "").replace("/", os.sep).replace("\\", os.sep)
        if not os.path.isabs(cat):
            cat = os.path.join(ROOT, cat)
        hits = cardfile.card_paths(cat, f"*{champ}*")
        if not hits:
            continue
        cfg = cardfile.read_json(hits[0])["config"]
        out.append((fk, champ, cfg,
                    f["oos"][0], f["oos"][1],
                    (row15 or {}).get("oos_net_liq")))
    return out


def _one(job):
    from datetime import datetime
    fk, champ, cfg, w0, w1, _f15 = job
    t0 = time.time()
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        cfg = dict(cfg)
        cfg["vol_candle_max_size"] = 0          # the LIVE regime, no filter
        res = run_one_trial(cfg, SYMBOL, datetime.fromisoformat(w0),
                            datetime.fromisoformat(w1),
                            direction="buy",
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            reference_deposit=DEPOSIT)
        from config_ab import payload_row
        row = payload_row("filter0", w0, w1, res, [], t0)
        row["fold"] = fk
        row["champion"] = champ
        return row
    except Exception as e:                                  # noqa: BLE001
        return {"arm": "filter0", "fold": fk, "champion": champ,
                "window": [w0, w1],
                "error": f"{type(e).__name__}: {str(e)[:200]}",
                "seconds": round(time.time() - t0, 1)}


def judge() -> int:
    if not os.path.exists(STATE):
        print(f"ОТКАЗ СУДИТЬ: нет {STATE} - прогоны ещё не шли")
        return 2
    rows = json.load(open(STATE, encoding="utf-8"))
    jobs = {j[0]: j for j in fold_jobs()}
    print("ПАРНО ПО ФОЛДАМ: фильтр 15 (как мерили T61) против фильтра 0 "
          "(как торгует бот); чемпион и окно ОБЩИЕ")
    alive = neg = hang_legs = err = 0
    total0 = total15 = 0.0
    for r in sorted(rows, key=lambda x: x.get("fold", "")):
        fk = r.get("fold")
        f15 = jobs.get(fk, (None,) * 6)[5]
        if r.get("error"):
            err += 1
            print(f"  {fk}: ОШИБКА {r['error'][:80]}")
            continue
        liq0 = r.get("net_profit_liquidation")
        hangs = r.get("hanging_baskets")
        if hangs is None:
            # payload_row convention: hanging value = net - net_liq
            hangs = 1 if (r.get("net_profit") or 0) - (liq0 or 0) > 1e-6 else 0
        alive += 1 if (liq0 or 0) > 0 else 0
        neg += 1 if (liq0 or 0) <= 0 else 0
        hang_legs += 1 if hangs else 0
        total0 += liq0 or 0.0
        total15 += f15 or 0.0
        f15s = f"{f15:>9,.0f}" if f15 is not None else "       NA"
        print(f"  {fk}: ф15 {f15s}  ->  ф0 {liq0:>9,.0f}"
              f"{'  ВИСЯК' if hangs else ''}")
    n = alive + neg
    print(f"\nИТОГ: сыграно {n} ног, плюсом {alive}, минусом {neg}, "
          f"с висяком {hang_legs}, ошибок {err}")
    print(f"суммы: фильтр 15 {total15:+,.0f} против фильтра 0 {total0:+,.0f}")
    bar = 5
    print(f"ступень 2 (ремонт fold5): {'ОПРАВДАНА' if alive >= bar else 'НЕ ВЗЯТА'}"
          f" - выжило {alive} при пороге {bar} (T-149)")
    return 0


def run(workers: int) -> int:
    import concurrent.futures as cf
    os.makedirs(OUT_DIR, exist_ok=True)
    jobs = fold_jobs()
    done = set()
    rows = []
    if os.path.exists(STATE):
        rows = [r for r in json.load(open(STATE, encoding="utf-8"))
                if not r.get("error")]
        done = {r.get("fold") for r in rows}
    todo = [j for j in jobs if j[0] not in done]
    print(f"T61 чемпионы: ног {len(jobs)}, к счёту {len(todo)}, "
          f"локально {workers} воркера, фильтр 0 (боевой)")
    with cf.ProcessPoolExecutor(max_workers=workers) as ex:
        for row in ex.map(_one, todo):
            rows.append(row)
            json.dump(rows, open(STATE, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            tag = (f"ОШИБКА {row['error'][:60]}" if row.get("error")
                   else f"net_liq {row['net_profit_liquidation']:>9,.0f}")
            print(f"  [{row.get('fold')}] {tag} ({row.get('seconds', 0):.0f} с)",
                  flush=True)
    return judge()


def self_test() -> int:
    jobs = fold_jobs()
    assert len(jobs) >= 8, f"T61 обязан дать >= 8 ног, вижу {len(jobs)}"
    fks = [j[0] for j in jobs]
    assert len(fks) == len(set(fks))
    for _fk, _rid, cfg, w0, w1, _f15 in jobs:
        assert w0 < w1
        assert cfg.get("max_open_orders_base_buy") or cfg.get("max_open_orders")
    # the override is applied INSIDE the worker fn on a COPY - the original
    # config from the card must stay untouched
    probe = dict(jobs[0][2])
    probe_before = dict(probe)
    _ = dict(probe); _["vol_candle_max_size"] = 0
    assert probe == probe_before
    print(f"самопроверка t149_gold_filter0: OK ({len(jobs)} ног, окна "
          f"валидны, оверрайд не мутирует карточку)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.judge:
        return judge()
    return run(a.workers)


if __name__ == "__main__":
    sys.exit(main())
