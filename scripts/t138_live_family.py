#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-138: the exit-rule family on the LIVE EURUSD geometry.

WHY. The operator's complaint (23.08) about the live bot: it posts take
profits the price will not reach in any foreseeable future. Tightening the
flat take is already refuted on this very geometry (T-130: tp21 vs live 30 -
turnover up, money down, paired median -315.7). The night's family levers
beat base on champions - but champions are a different basket population
(T-134: "small but ancient" baskets are ~1% there, more here). The family
has never been measured on live settings.

THE FIRST MINI (23.08 23:50) WAS REJECTED, AND THAT REJECTION IS PART OF THE
DESIGN NOW. Four of six lever arms returned base TO THE CENT, for three
DIFFERENT reasons, all named by the engine (core-digger, 24.08):
  * corr is not read at all while take_proffit_level1 == 0 (tiers.py:53) -
    the live bot has the tier DISABLED, so the cm2 arm now carries
    level1=2 + corr=-2 (the EA's OnInit refuses level1=1): targets
    30 - 2*(n-1) = 30, 28, ... 12 over knees 1..10;
  * close_basket_at_level is ABSOLUTE depth and the ladder cannot exceed
    max_open_orders=10 - k13 is unreachable arithmetic; the champion's
    "two knees before the stop" translates to k8 here;
  * close_basket_at_level and take_profit_decay_* are nevod-only fields
    ZEROED by the static-mode transport (settings.py:307-345) - the T-130
    path could never carry them.

TRANSPORT, decided by two probes on the loaded quarter 2025-03..06:
  * non-static path on the raw donor card is a DIFFERENT bot
    (net_liq -679.74 vs -4490.76, trades 107 vs 139) - the donor's adaptive
    layer is live there;
  * non-static path with vol_ratio_min=1.0, vol_ratio_max=1.0 matches the
    static reference TO THE CENT (-4490.76 / 139).
  So EVERY arm (base included) runs the non-static interleaved path with the
  neutralized card, and the judge CROSS-CHECKS the recomputed base against
  T130's static live30 rows per quarter - reuse turned into verification.

PREDICTION, WRITTEN BEFORE THE RUN (updated with the translated arms,
mirrors docs/tasks.yaml T-138):
  1. cm2 cuts hang quarters vs base_live (11/16 -> 8 or fewer) and improves
     income/floor, paying a paired median <= 0 - the insurance signature
     survives the population change;
  2. k8 cuts hangs the most among singles; its paired median is the worst
     (the highest premium);
  3. k8_cm2 holds both coordinates (hangs at or below cm2's, income/floor
     best or second) - as k13+corr-2 did on champions (T-135);
  4. tp08 loses money to base_live on the paired median WORSE than tp21 did
     (-315.7, T-130) - flat-take tightening is the wrong lever here, and
     the family should beat it;
  5. decay48 - T-134's open question, now on the population it was built
     for: it cuts hangs vs base by 3+ quarters and its paired price is
     better RELATIVE to cm2's than on champions, but it still does not
     dominate cm2. On single quarters decay48 may legally equal base
     (no basket lived 48 wall-hours); dead on ALL 16 quarters = the
     population verdict, and the judge shouts it apart.

    python -X utf8 scripts/t138_live_family.py --self-test
    python -X utf8 scripts/t138_live_family.py --mini     # 1 loaded quarter
    python -X utf8 scripts/t138_live_family.py            # farm sweep
    python -X utf8 scripts/t138_live_family.py --judge
"""
from __future__ import annotations

import argparse
import json
import os
import statistics as st
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import t130_live_tp as t130  # noqa: E402  live_card/self_check stay canonical

# THE EXPERIMENT IS CLOSED AND ITS BASE IS FROZEN (24.08). The operator
# deployed noloss8 to the live bot the morning after this sweep - reading
# the LIVE config would silently turn the noloss8 arm into a copy of base
# and rewrite the experiment's meaning (the self-test caught exactly that).
# The frozen snapshot is the 23.08 evidence copy, committed with the driver.
t130.LIVE_CONFIG = os.path.join(ROOT, "scripts", "t138_live_demo_frozen.json")

OUT_DIR = os.path.join(ROOT, "run_catalog", "T138_LIVE_FAMILY")
T130_STATE = os.path.join(ROOT, "run_catalog", "T130_LIVE_TP", "runs.json")
DEPOSIT = 10000.0

#: adaptive layer neutralization - the verify gate's own recipe; probe 2
#: matched the static reference to the cent with these two fields
NEUTRAL = {"vol_ratio_min": 1.0, "vol_ratio_max": 1.0}

#: level1=2, not 1: the real EA's OnInit demands 0 or >1 (reproduced by
#: run_one_trial's validation on 24.08) - targets 30, 28, ..., 12 on 1..10
CM2 = {"take_proffit_level1_base_buy": 2,
       "take_proffit_level1_base_sell": 2,
       "take_proffit_level1_corr_base_buy": -2,
       "take_proffit_level1_corr_base_sell": -2}
NOLOSS8 = {"take_proffit_level3_base_buy": 8,
           "take_proffit_level3_base_sell": 8,
           "take_proffit_level3_fix_pips_base_buy": 3,
           "take_proffit_level3_fix_pips_base_sell": 3}
K8 = {"close_basket_at_level_base_buy": 8,
      "close_basket_at_level_base_sell": 8}
DECAY48 = {"take_profit_decay_after_hours_base_buy": 48.0,
           "take_profit_decay_after_hours_base_sell": 48.0,
           "take_profit_decay_frac_base_buy": 0.5,
           "take_profit_decay_frac_base_sell": 0.5}

LEVER_ARMS = {
    "cm2": CM2,
    "noloss8": NOLOSS8,
    "k8": K8,
    "k8_cm2": {**K8, **CM2},
    "decay48": DECAY48,
}
#: identity with base on the mini quarter is a legal outcome ONLY here (a
#: quarter whose baskets all die young); the sweep-level dead check remains
MINI_IDENTITY_OK = {"decay48"}
ALL_ARMS = ["base_live"] + list(LEVER_ARMS) + ["tp08"]


def build_arms() -> dict:
    """arm name -> full config card, every card neutralized (NEUTRAL)."""
    from python_bridge.config import SupervisorConfig
    base = {**t130.live_card(30), **NEUTRAL}
    known = set(getattr(SupervisorConfig, "__dataclass_fields__", {}) or {})
    known |= set(base)
    arms = {"base_live": base, "tp08": {**t130.live_card(8), **NEUTRAL}}
    for name, over in LEVER_ARMS.items():
        bad = [k for k in over if k not in known]
        if bad:
            raise SystemExit(f"ОТКАЗ: схема не знает полей {bad} у плеча "
                             f"{name} - прогон вернул бы базу")
        arms[name] = {**base, **over}
    return arms


def load_rows() -> list:
    state = os.path.join(OUT_DIR, "runs.json")
    if not os.path.exists(state):
        return []
    return json.load(open(state, encoding="utf-8"))


def run(wins: list, workers: int, arm_names: list) -> None:
    from python_bridge.dispatch import RemoteSpec, run_jobs, LostJobsError
    from config_ab import payload_row
    import threading
    os.makedirs(OUT_DIR, exist_ok=True)
    state = os.path.join(OUT_DIR, "runs.json")
    rows = [r for r in load_rows() if not r.get("error")]
    done = {(r["arm"], tuple(r["window"])) for r in rows}
    arms = build_arms()
    jobs = {}
    for name in arm_names:
        for w0, w1 in wins:
            if (name, (w0, w1)) in done:
                continue
            jobs[f"{name}__{w0}"] = {**arms[name], "__date_from__": w0,
                                     "__date_to__": w1}
    if not jobs:
        print("всё уже посчитано")
        return
    print(f"к счёту {len(jobs)} прогонов ({len(arm_names)} плеч)")
    lock = threading.Lock()
    t0 = time.time()
    wins_by = {f"{n}__{w0}": (n, w0, w1) for n in arm_names for w0, w1 in wins}

    def on_result(key, payload):
        n, w0, w1 = wins_by[key]
        row = payload_row(n, w0, w1, payload, [], t0)
        with lock:
            rows.append(row)
            json.dump(rows, open(state, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)

    # NO --static-mode: the transport decision above; neutralization lives
    # in the cards themselves, so remote and local compute the same bot
    flags = ["--check-stop-out", "--truncate-at-stop-out",
             "--use-ledger-sweep", "--enable-swap", "--enable-commission",
             "--delay-min-ms", "0", "--delay-max-ms", "0",
             "--account-leverage", "500",
             "--reference-deposit", str(DEPOSIT),
             "--interleaved"]
    try:
        _res, failures = run_jobs(
            jobs, "EURUSD", min(w for w, _ in wins), max(w for _, w in wins),
            worker_flags=flags,
            scratch=os.path.join(ROOT, "scratch", "t138_live_family"),
            local_workers=workers, remote=RemoteSpec(), on_result=on_result)
    except LostJobsError as e:
        print(f"[remote] КАНАЛ УМЕР: {e} - готовое сохранено", flush=True)
        failures = e.failures
    for key, err in failures.items():
        print(f"  FAIL {key}: {str(err)[:160]}", flush=True)


def cross_check_base() -> tuple:
    """base_live (non-static, neutralized) vs T130 live30 (static): the
    transport equivalence claim, verified on every quarter, to the cent."""
    if not os.path.exists(T130_STATE):
        return None, ["T130_LIVE_TP/runs.json отсутствует - сверка пути "
                      "невозможна (УЛИКА не найдена)"]
    ref = {tuple(r["window"]): r for r in
           json.load(open(T130_STATE, encoding="utf-8"))
           if r.get("arm") == "live30" and r.get("error") is None}
    mine = {tuple(r["window"]): r for r in load_rows()
            if r.get("arm") == "base_live" and r.get("error") is None}
    bad, n = [], 0
    for w, r in sorted(mine.items()):
        if w not in ref:
            continue
        n += 1
        if (r["net_profit_liquidation"] != ref[w]["net_profit_liquidation"]
                or r.get("trades") != ref[w].get("trades")):
            bad.append(f"{w[0]}: liq {ref[w]['net_profit_liquidation']} -> "
                       f"{r['net_profit_liquidation']}, trades "
                       f"{ref[w].get('trades')} -> {r.get('trades')}")
    return n, bad


def pick_loaded_quarter() -> tuple:
    """The census quarter where T130's live30 hung the deepest."""
    cand = None
    for r in json.load(open(T130_STATE, encoding="utf-8")):
        if r.get("arm") != "live30" or r.get("error") is not None:
            continue
        h = r.get("hang") or 0
        if cand is None or h < cand[0]:
            cand = (h, tuple(r["window"]))
    if cand is None or cand[0] >= -1:
        raise SystemExit("ОТКАЗ: у live30 в T130 нет висячего квартала - "
                         "мини не на чем нагрузить")
    return cand[1]


def mini(workers: int) -> int:
    """All arms (base included) on ONE loaded quarter; identity with base =
    the lever did not fire = failure (T76), except decay48 (see docstring)."""
    win = pick_loaded_quarter()
    print(f"МИНИ: квартал {win[0]}..{win[1]} (худший висяк live30 в T130)")
    run([win], workers, list(ALL_ARMS))
    rows = [r for r in load_rows() if not r.get("error")
            and tuple(r["window"]) == win]
    by = {r["arm"]: r for r in rows}
    base = by.get("base_live")
    if base is None:
        print("МИНИ-СУД: нет base_live - ПРОВАЛ")
        return 1
    n, bad = cross_check_base()
    print(f"МИНИ-СУД: сверка пути base_live против T130 static: "
          f"{'СОВПАЛА (' + str(n) + ' кв)' if not bad else 'РАЗОШЛАСЬ: ' + '; '.join(bad)}")
    ok = not bad
    print(f"  base_live: net_liq {base['net_profit_liquidation']} "
          f"trades {base.get('trades')} висяк {base.get('hang')}")
    for name in list(LEVER_ARMS) + ["tp08"]:
        r = by.get(name)
        if r is None:
            print(f"МИНИ-СУД: {name}: строки нет - ПРОВАЛ")
            ok = False
            continue
        same = (r["net_profit_liquidation"] == base["net_profit_liquidation"]
                and r.get("trades") == base.get("trades"))
        verdict = ("ТОЖДЕСТВО, допустимо для decay (корзины моложе 48 ч?)"
                   if same and name in MINI_IDENTITY_OK else
                   "ТОЖДЕСТВО С БАЗОЙ, рычаг НЕ СРАБОТАЛ" if same
                   else "сработал")
        print(f"  {name:<8} net_liq {r['net_profit_liquidation']:>9} "
              f"trades {r.get('trades'):>4} висяк {r.get('hang')} - {verdict}")
        if same and name not in MINI_IDENTITY_OK:
            ok = False
    print("МИНИ:", "ПРИНЯТ" if ok else "ОТВЕРГНУТ")
    return 0 if ok else 1


def judge() -> int:
    rows = [r for r in load_rows() if not r.get("error")]
    by = {}
    for r in rows:
        by[(r["arm"], tuple(r["window"]))] = r
    wins = sorted({w for a, w in by if a == "base_live"})
    print(f"кварталов у базы: {len(wins)}")
    n, bad = cross_check_base()
    if bad:
        print("СВЕРКА ПУТИ ПРОТИВ T130: РАЗОШЛАСЬ - суд НЕДЕЙСТВИТЕЛЕН:")
        for b in bad:
            print("  " + b)
    elif n:
        print(f"сверка пути против T130 static: совпала до цента ({n} кв)")
    base_rows = [by[("base_live", w)] for w in wins]
    print("плечо      n    висяк   медиана   доход/пол   мед.сделок  парная-мед  кв+")
    for name in ALL_ARMS:
        rs = [by[(name, w)] for w in wins if (name, w) in by]
        if not rs:
            continue
        if len(rs) < len(wins):
            print(f"{name:<10} НЕПОЛНОЕ ({len(rs)}/{len(wins)}) - строки есть, "
                  f"суда нет")
            continue
        nl = [r["net_profit_liquidation"] for r in rs]
        hangs = sum(1 for r in rs if (r.get("hang") or 0) < -1)
        wf = [r["worst_floating"] for r in rs
              if r.get("worst_floating") is not None]
        floor = abs(min(wf)) if wf else None
        med = st.median(nl)
        ipf = med / floor if floor else None
        tr = st.median([r["trades"] for r in rs if r.get("trades") is not None])
        if name == "base_live":
            print(f"{name:<10} {len(rs):>2} {hangs:>4}/{len(rs):<3} {med:>8.1f} "
                  f"{(ipf if ipf is not None else float('nan')):>10.4f} {tr:>9.0f}")
            continue
        d = [r["net_profit_liquidation"] - b["net_profit_liquidation"]
             for r, b in zip(rs, base_rows)]
        same_all = all(r["net_profit_liquidation"] == b["net_profit_liquidation"]
                       and r.get("trades") == b.get("trades")
                       for r, b in zip(rs, base_rows))
        plus = sum(1 for x in d if x > 0)
        note = "  <- МЁРТВ НА ВСЕЙ ВЫБОРКЕ" if same_all else ""
        print(f"{name:<10} {len(rs):>2} {hangs:>4}/{len(rs):<3} {med:>8.1f} "
              f"{(ipf if ipf is not None else float('nan')):>10.4f} {tr:>9.0f} "
              f"{st.median(d):>+11.1f} {plus:>3}/{len(d)}{note}")
    print("\nЧетыре координаты судьи семьи; пол у каждого плеча СВОЙ "
          "(|худшая плавающая|). Сумму не судим: alpha ~1.35.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--workers", type=int, default=0,
                    help="местные слоты run_jobs; 0 = только ферма; "
                         "мини принудительно локальный (2)")
    a = ap.parse_args()
    if a.self_test:
        rc = t130.self_check()
        if rc:
            return rc
        arms = build_arms()
        assert set(arms) == set(ALL_ARMS), sorted(arms)
        for name, over in LEVER_ARMS.items():
            diff = {k for k in arms[name]
                    if arms[name][k] != arms["base_live"].get(k)}
            assert diff == set(over), (name, diff)
        for name, card in arms.items():
            assert card["vol_ratio_min"] == 1.0 and card["vol_ratio_max"] == 1.0, name
        assert arms["tp08"]["take_proffit_base_pips_buy"] == 8
        assert arms["cm2"]["take_proffit_level1_base_buy"] == 2
        assert arms["k8"]["close_basket_at_level_base_buy"] == 8
        print("самопроверка t138_live_family: OK (7 плеч, нейтрализация "
              "всюду, рычаги отличают карту ровно своими полями)")
        return 0
    if a.mini:
        return mini(a.workers or 2)
    if a.judge:
        return judge()
    run(t130.windows(), a.workers, list(ALL_ARMS))
    return judge()


if __name__ == "__main__":
    sys.exit(main())
