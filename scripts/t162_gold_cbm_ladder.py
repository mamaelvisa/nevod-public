#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-162: money-take ladder (cbm) on the combat gold champion, buy-only.

WHY. The lever is close_basket_at_floating_money_base_buy/_sell (T-151,
python_bridge/config.py): close a basket once its floating NET of the full
round-trip costs reaches X account-currency units; 0 = off. It is nevod-only
and is zeroed by static mode, so every run here goes through run_one_trial
with static_mode left False - exactly the path walk_forward.py uses.

T-150 measured the same lever with three thresholds on the FX population.
Gold has never been measured with it, and gold is where money and floor are
most out of proportion: the WF T149_XAUUSD_BUY_VC0 (buy-only, filter 0,
deposit 1M) gave 9 profitable legs out of 10 (+71 101 together) and one
fold9 at -202 512, champion sum -131 411.

WHAT IT RUNS. Per OOS leg of that WF, on that leg's own champion (is_top[0]),
six arms: base (no cbm) and cbm 2 / 1 / 0.5 / 0.3 / 0.1, the threshold set
symmetrically on both sides. Filter 0 (combat), deposit 1M, buy-only, LOCAL
pool only - the farm is not touched.

JUDGING. Per arm: trades, income, |floor| (worst floating), income per floor,
hangs. The verdict is SIGN BY LEGS and by worst leg, never the sum: the gold
excursion tail index is ~1.35, so a sum of ten legs is one tail draw, not an
estimator. A separate line asks whether the fold9 crash class moved.

The predictions were written into docs/tasks.yaml (T-162) BEFORE the first
run - operator: the income/floor hump sits at $1-2 and 0.1-0.3 lose to
round-trip costs; executor: the fold9 class does NOT move, because cbm only
fires on a basket that is in profit.

    python -X utf8 scripts/t162_gold_cbm_ladder.py --self-test
    python -X utf8 scripts/t162_gold_cbm_ladder.py --plan
    python -X utf8 scripts/t162_gold_cbm_ladder.py --mini      # judged first
    python -X utf8 scripts/t162_gold_cbm_ladder.py --workers 2
    python -X utf8 scripts/t162_gold_cbm_ladder.py --judge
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

WF_DIR = os.path.join(ROOT, "run_catalog", "T149_XAUUSD_BUY_VC0")
OUT_DIR = os.path.join(ROOT, "run_catalog", "T162_GOLD_CBM_LADDER")
STATE = os.path.join(OUT_DIR, "runs.json")

SYMBOL = "XAUUSD"
DIRECTION = "buy"
#: the WF this ladder rides was run on a 1M reference deposit - a smaller one
#: would truncate fold9 at a stop-out and quietly change the question
DEPOSIT = 1_000_000.0
#: account-currency thresholds, from "one full shallow take" down to the
#: sub-pip coin that only a heavy basket can pay
THRESHOLDS = [2.0, 1.0, 0.5, 0.3, 0.1]
BASE_ARM = "base"
#: mini windows: one clean leg and the crash leg - the second answers the
#: fold9 question on the cheapest possible evidence
MINI_FOLDS = ["fold0", "fold9"]


def arm_name(thr) -> str:
    return BASE_ARM if thr is None else f"cbm{thr:g}"


def arms(mini: bool = False) -> list:
    """[(arm_name, threshold_or_None)] - base first, then the ladder."""
    thrs = [1.0] if mini else THRESHOLDS
    return [(BASE_ARM, None)] + [(arm_name(t), t) for t in thrs]


def apply_arm(cfg: dict, thr) -> dict:
    """A COPY of the champion config with the arm's overrides applied.

    The card must never be mutated: the same dict is handed to every arm of
    the same leg, and a mutation would silently make the next arm a different
    experiment."""
    out = dict(cfg)
    out["vol_candle_max_size"] = 0          # the LIVE regime, no filter
    if thr is not None:
        out["close_basket_at_floating_money_base_buy"] = float(thr)
        out["close_basket_at_floating_money_base_sell"] = float(thr)
    return out


def fold_jobs(folds=None) -> list:
    """[(fold, champ, cfg, w0, w1, wf_row)] from the T149 VC0 wf_state -
    the SAME champion and window the campaign itself judged."""
    st_path = os.path.join(WF_DIR, "wf_state.json")
    state = json.load(open(st_path, encoding="utf-8"))
    out = []
    for fk in sorted(state["folds"], key=lambda x: int(x[4:])):
        if folds and fk not in folds:
            continue
        f = state["folds"][fk]
        top = f.get("is_top") or []
        if not top:
            continue
        champ = top[0]["run_id"]
        wf_row = next((r for r in (f.get("oos_rows") or [])
                       if r.get("run_id") == champ), None)
        cat = (f.get("catalog") or "").replace("/", os.sep).replace("\\", os.sep)
        if not os.path.isabs(cat):
            cat = os.path.join(ROOT, cat)
        hits = cardfile.card_paths(cat, f"*{champ}*")
        if not hits:
            continue
        cfg = cardfile.read_json(hits[0])["config"]
        out.append((fk, champ, cfg, f["oos"][0], f["oos"][1], wf_row or {}))
    return out


def _one(job):
    from datetime import datetime
    fk, champ, cfg, w0, w1, wf_row, name, thr = job
    t0 = time.time()
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        res = run_one_trial(apply_arm(cfg, thr), SYMBOL,
                            datetime.fromisoformat(w0),
                            datetime.fromisoformat(w1),
                            direction=DIRECTION,
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            reference_deposit=DEPOSIT)
        from config_ab import payload_row
        row = payload_row(name, w0, w1, res, [], t0)
    except Exception as e:                                  # noqa: BLE001
        row = {"arm": name, "window": [w0, w1],
               "error": f"{type(e).__name__}: {str(e)[:200]}",
               "seconds": round(time.time() - t0, 1)}
    row["fold"] = fk
    row["champion"] = champ
    row["threshold"] = thr
    row["wf_net_liq"] = wf_row.get("oos_net_liq")
    row["wf_trades"] = wf_row.get("oos_trades")
    return row


def load_rows() -> list:
    if not os.path.exists(STATE):
        return []
    return json.load(open(STATE, encoding="utf-8"))


def _key(row) -> tuple:
    return (row.get("fold"), row.get("arm"))


def run(workers: int, mini: bool, folds) -> int:
    import concurrent.futures as cf
    os.makedirs(OUT_DIR, exist_ok=True)
    if mini and not folds:
        folds = MINI_FOLDS
    jobs_base = fold_jobs(folds)
    plan = [tuple(j) + (name, thr)
            for j in jobs_base for name, thr in arms(mini)]
    rows = [r for r in load_rows() if not r.get("error")]
    done = {_key(r) for r in rows}
    todo = [j for j in plan if (j[0], j[6]) not in done]
    print(f"золото buy-only, фильтр 0, депозит {DEPOSIT:,.0f}: "
          f"ног {len(jobs_base)}, плеч {len(arms(mini))}, "
          f"прогонов к счёту {len(todo)} из {len(plan)}, "
          f"локально {workers} воркера" + (" [МИНИ]" if mini else ""))
    t0 = time.time()
    with cf.ProcessPoolExecutor(max_workers=workers) as ex:
        for row in ex.map(_one, todo):
            rows.append(row)
            json.dump(rows, open(STATE, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            tag = (f"ОШИБКА {row['error'][:70]}" if row.get("error")
                   else (f"нетликв {row['net_profit_liquidation']:>10,.0f}  "
                         f"сделок {row.get('trades')}  "
                         f"висяк {row.get('hang')}"))
            print(f"  [{row.get('fold')} {row.get('arm')}] {tag} "
                  f"({row.get('seconds', 0):.0f} с)", flush=True)
    print(f"прогоны заняли {(time.time() - t0) / 60:.1f} мин", flush=True)
    return judge_mini(folds) if mini else judge()


def _num(r, key):
    v = r.get(key)
    return None if v is None else float(v)


def judge_mini(folds) -> int:
    """The mini is only passed if the lever visibly MOVED the leg."""
    rows = load_rows()
    if not rows:
        print(f"ОТКАЗ СУДИТЬ: нет {STATE} - прогоны ещё не шли")
        return 2
    folds = folds or MINI_FOLDS
    print("\nМИНИ-СУД: рычаг обязан ДВИГАТЬ ногу - копия базы это провал")
    ok = True
    for fk in folds:
        b = next((r for r in rows if r.get("fold") == fk
                  and r.get("arm") == BASE_ARM and not r.get("error")), None)
        a = next((r for r in rows if r.get("fold") == fk
                  and r.get("arm") == "cbm1" and not r.get("error")), None)
        if not b or not a:
            print(f"  {fk}: пары нет (base {bool(b)}, cbm1 {bool(a)})")
            ok = False
            continue
        wf = _num(b, "wf_net_liq")
        repro = (wf is None or abs((_num(b, "net_profit_liquidation") or 0.0)
                                   - wf) <= max(1.0, abs(wf) * 0.001))
        moved = [k for k in ("trades", "hang", "worst_floating",
                             "net_profit_liquidation")
                 if _num(a, k) != _num(b, k)]
        print(f"  {fk}: база нетликв {b['net_profit_liquidation']:>10,.0f} "
              f"(кампания {wf if wf is None else f'{wf:,.0f}'}, "
              f"воспроизведение {'ДА' if repro else 'НЕТ'})")
        print(f"        сделок {b.get('trades')} -> {a.get('trades')}, "
              f"висяк {b.get('hang')} -> {a.get('hang')}, "
              f"пол {b.get('worst_floating')} -> {a.get('worst_floating')}, "
              f"нетликв -> {a['net_profit_liquidation']:,.0f}")
        print(f"        сдвинулось: {', '.join(moved) if moved else 'НИЧЕГО'}")
        if not moved:
            ok = False
        if not repro:
            ok = False
    print(f"МИНИ {'ЗАСЧИТАН' if ok else 'ПРОВАЛЕН'} - "
          + ("рычаг стреляет, база воспроизводит кампанию" if ok else
             "плечо не отличается от базы или база не воспроизводится, "
             "полную лесенку не пускать"))
    return 0 if ok else 3


def arm_stats(rows: list, name: str, folds=None) -> dict | None:
    """Per-arm coordinates over the legs, conventions of t13x_family_judge.

    ``folds`` restricts the legs to a given set (dw-06, rv-drivers-3 H1): the
    judge passes the folds EVERY arm holds, so an arm whose crash leg errored
    is not credited with a "better worst leg" it never ran.
    """
    rs = [r for r in rows if r.get("arm") == name and r.get("error") is None
          and (folds is None or r.get("fold") in folds)]
    if not rs:
        return None
    nl = [_num(r, "net_profit_liquidation") or 0.0 for r in rs]
    wf = [_num(r, "worst_floating") for r in rs
          if _num(r, "worst_floating") is not None]
    floor = abs(min(wf)) if wf else None
    med = st.median(nl)
    tr = [r["trades"] for r in rs if r.get("trades") is not None]
    return {"n": len(rs), "legs": {r["fold"]: r for r in rs},
            "sum": sum(nl), "median": med, "worst": min(nl),
            "plus": sum(1 for x in nl if x > 0),
            "hangs": sum(1 for r in rs if (_num(r, "hang") or 0.0) < -1.0),
            "floor": floor,
            "ipf": (med / floor) if floor else None,
            "trades": sum(tr) if tr else None}


def judge() -> int:
    rows = load_rows()
    if not rows:
        print(f"ОТКАЗ СУДИТЬ: нет {STATE} - прогоны ещё не шли")
        return 2
    names = [n for n, _ in arms()]
    full = {n: arm_stats(rows, n) for n in names}
    if full.get(BASE_ARM) is None:
        print("ОТКАЗ СУДИТЬ: базовой руки нет, сравнивать не с чем")
        return 2
    # dw-06 (rv-drivers-3 H1): every statistic below is over the legs present in
    # ALL counted arms. Judged over its own legs, an arm whose crash leg (fold9)
    # errored read "worst leg BETTER than base (+400 vs -200,000)".
    have = {n: set(s["legs"]) for n, s in full.items() if s is not None}
    common = set.intersection(*have.values())
    union = set.union(*have.values())
    mismatch = {n: sorted(union - legs, key=lambda x: int(x[4:]))
                for n, legs in have.items() if legs != union}
    stats = {n: (arm_stats(rows, n, common) if full[n] is not None and common
                 else None) for n in names}
    base = stats.get(BASE_ARM)
    if mismatch:
        print("ОТКАЗ В ВЕРДИКТЕ: наборы ног у плеч разные - "
              + "; ".join(f"{n} без {', '.join(m)}" for n, m in mismatch.items()))
        print(f"  всё ниже посчитано по {len(common)} ОБЩИМ ногам из {len(union)}; "
              "вердикта нет, пока недостающие ноги не досчитаны")
    if base is None:
        print("ОТКАЗ СУДИТЬ: общих ног у плеч нет")
        return 4

    print("ЛЕСЕНКА ДЕНЕЖНОГО ТЕЙКА, золото buy-only, фильтр 0, депозит "
          f"{DEPOSIT:,.0f}; ног в базе {base['n']} (общих для всех плеч)")
    print("плечо      ног   сделок    доход(сум)   медиана    худшая нога"
          "       |пол|   доход/пол  висяки")
    for n in names:
        s = stats[n]
        if s is None:
            print(f"{n:<9}  ПЛЕЧО НЕ СЧИТАНО")
            continue
        ipf = f"{s['ipf']:>10.4f}" if s["ipf"] is not None else "         -"
        fl = f"{s['floor']:>11,.0f}" if s["floor"] is not None else "          -"
        tr = f"{s['trades']:>8,}" if s["trades"] is not None else "       -"
        print(f"{n:<9}{s['n']:>5}{tr}{s['sum']:>13,.0f}{s['median']:>11,.0f}"
              f"{s['worst']:>15,.0f}{fl}{ipf}{s['hangs']:>8}")
    print("  (сумма показана для полноты и НЕ судит: хвост золота alpha ~1.35)")

    print("\nЗНАК ПО ОКНАМ против базы (нога лучше базы / хуже / всего пар):")
    for n in names:
        if n == BASE_ARM or stats[n] is None:
            continue
        better = worse = pairs = 0
        for fk, r in stats[n]["legs"].items():
            b = base["legs"].get(fk)
            if b is None:
                continue
            pairs += 1
            a_nl = _num(r, "net_profit_liquidation") or 0.0
            b_nl = _num(b, "net_profit_liquidation") or 0.0
            better += 1 if a_nl > b_nl else 0
            worse += 1 if a_nl < b_nl else 0
        wb = stats[n]["worst"] > base["worst"]
        # an arm (or the base) missing a leg the others hold has no verdict:
        # the missing leg may be exactly the crash that decides the worst leg
        verdict = ("ОТКАЗ (наборы ног разные)" if n in mismatch or BASE_ARM in mismatch
                   else ("ЛУЧШЕ" if wb else "НЕ ЛУЧШЕ") + " базовой")
        print(f"  {n:<8} лучше {better:>2} / хуже {worse:>2} из {pairs:>2}; "
              f"худшая нога {verdict} "
              f"({stats[n]['worst']:+,.0f} против {base['worst']:+,.0f})")

    print("\nПОФОЛДОВО, нетликв по плечам:")
    hdr = "  фолд    " + "".join(f"{n:>13}" for n in names)
    print(hdr)
    for fk in sorted(union, key=lambda x: int(x[4:])):
        cells = ""
        for n in names:
            s = full[n]
            r = None if s is None else s["legs"].get(fk)
            cells += ("            -" if r is None
                      else f"{_num(r, 'net_profit_liquidation') or 0.0:>13,.0f}")
        print(f"  {fk:<8}{cells}")

    print("\nFOLD9, класс завала (база: висяк в минусе, не стоп-аут):")
    for n in names:
        s = full[n]
        r = None if s is None else s["legs"].get("fold9")
        if r is None:
            print(f"  {n:<8} НЕ СЧИТАН")
            continue
        print(f"  {n:<8} нетликв {_num(r, 'net_profit_liquidation') or 0.0:>11,.0f}"
              f"  нетто {_num(r, 'net_profit') or 0.0:>11,.0f}"
              f"  висяк {_num(r, 'hang') or 0.0:>11,.0f}"
              f"  корзин открытыми {r.get('open_baskets')}"
              f"  стоп-аут {r.get('stopped_out')}")

    ranked = [n for n in names if stats[n] and stats[n]["ipf"] is not None]
    if ranked:
        # rank:ok - строка описывает ФОРМУ лестницы (где горб), а не выбирает конфиг;
        # золото снято с корпуса, и ни один рабочий состав отсюда не берётся
        best = max(ranked, key=lambda n: stats[n]["ipf"])
        base_ipf = "-" if base["ipf"] is None else f"{base['ipf']:.4f}"
        print(f"\nГОРБ дохода/пола: {best} ({stats[best]['ipf']:.4f} "
              f"против базы {base_ipf})")
    return 4 if mismatch else 0


def self_test() -> int:
    global STATE
    a = arms()
    assert [n for n, _ in a] == ["base", "cbm2", "cbm1", "cbm0.5",
                                 "cbm0.3", "cbm0.1"], a
    assert [t for _, t in a] == [None] + THRESHOLDS
    assert [n for n, _ in arms(mini=True)] == ["base", "cbm1"]
    # the arm override must land on BOTH sides and must not touch the card
    card = {"vol_candle_max_size": 15, "lots_base_buy": 0.02}
    before = dict(card)
    got = apply_arm(card, 0.3)
    assert card == before, "карточка чемпиона не должна мутировать"
    assert got["close_basket_at_floating_money_base_buy"] == 0.3
    assert got["close_basket_at_floating_money_base_sell"] == 0.3
    assert got["vol_candle_max_size"] == 0, "боевой фильтр обязан ехать всегда"
    base_cfg = apply_arm(card, None)
    assert "close_basket_at_floating_money_base_buy" not in base_cfg
    assert base_cfg["vol_candle_max_size"] == 0
    # the field must exist in the config schema, or the ladder is a no-op
    from python_bridge.config import SupervisorConfig
    for side in ("buy", "sell"):
        assert hasattr(SupervisorConfig,
                       f"close_basket_at_floating_money_base_{side}")
    # the legs must be real and the windows sane
    jobs = fold_jobs()
    assert len(jobs) == 10, f"WF обязан дать 10 ног, вижу {len(jobs)}"
    assert len({j[0] for j in jobs}) == 10
    for fk, champ, cfg, w0, w1, _wf in jobs:
        assert w0 < w1, (fk, w0, w1)
        assert cfg.get("max_open_orders_base_buy")
        assert len(champ) >= 6
    # a judge on an EMPTY catalog must refuse, not print zeros
    keep = STATE
    try:
        STATE = os.path.join(OUT_DIR, "__no_such_runs__.json")
        assert judge() == 2, "суд на пустом каталоге обязан ОТКАЗАТЬ"
        assert judge_mini(None) == 2
    finally:
        STATE = keep
    print(f"самопроверка t162_gold_cbm_ladder: OK ({len(jobs)} ног, "
          f"{len(a)} плеч, поле рычага на месте, пустой каталог отказан)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--folds", default=None,
                    help="fold0,fold9 - ограничить набор ног")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    folds = [x.strip() for x in a.folds.split(",")] if a.folds else None
    if a.self_test:
        return self_test()
    if a.plan:
        jobs = fold_jobs(folds)
        print(f"ног {len(jobs)} x плеч {len(arms(a.mini))} = "
              f"{len(jobs) * len(arms(a.mini))} прогонов, локально, "
              f"пороги {THRESHOLDS}")
        return 0
    if a.judge:
        return judge()
    return run(a.workers, a.mini, folds)


if __name__ == "__main__":
    sys.exit(main())
