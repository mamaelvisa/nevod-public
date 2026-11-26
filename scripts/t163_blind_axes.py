#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-163: the blind axes of the T-153 census, one axis at a time.

WHY. The census (T-153, 46 713 cards over 447 catalogs) counted 182 axes
and found 118 that NEVER rotated - 37 of them alive rather than measured
dead ends. Everything this lab knows about exits was learned by turning
the same handful of knobs; five of the blind ones are named by MECHANISM,
not by novelty, and each is a different question:

  gap_control   HOW a knee is added when price gapped past the intended
                step. Two of its three modes have never run here, ever,
                in a project whose own lesson is "bars lie about fills".
  min_time_step A throttle on knees by TIME rather than by price. Reach
                is the only arithmetic lever against the hang asymmetry
                (one hang = the income of 26 good quarters), and every
                reach lever measured so far was bought with capital
                efficiency. This one is not priced in dollars at all.
  take_profit_control_noloss_fixpips
                A field literally called "noloss" that has never moved.
                T-131's noloss8/11/14 measured take_proffit_level3_base_*
                - the THIRD TIER - not this. Different field, same word.
                Reading the core turned this one inside out before any
                machine time was spent: alone it is UNREACHABLE, and its
                only door is the axis below. See the ARMS comment.
  tp_type       WHAT the basket take is measured from. The whole v2 band
                is calibrated inside ONE of the two definitions; the
                other was rotated in 9 catalogs out of 445. Its real
                content is not the take line (0.2 pips) but the ct
                no-loss override it unlocks.
  use_probe     The probe risk sensor. Not even in the axis list, and by
                config.py:1367 it could not fire at all before 10.07
                (its grid was 10x wider than the market, so it never
                accumulated levels and probe-based cuts never triggered).

SINGLE ARMS, NOT PAIRS, ON PURPOSE. Pairs are already measured on this
exact population and they saturate (T-135, T-160: cbm2+corr came back
inside noise of cbm2 alone). An axis nobody has ever turned needs its
own sign first; combining an unknown with an unknown buys nothing.

THE INERTNESS TRAP IS THE MAIN RISK AND IT IS CHECKED BEFORE THE FARM.
Three of these five could return the base to the cent for structural
reasons rather than because the axis is worthless, and this project has
paid for that mistake twice (T-022: twelve runs came back as the
baseline because the card lacked the field; T-076: sixteen arms silently
identical to base because guards do not exist in the per-side driver).
Verified against the ten cards by LOADING them, not by assuming:

  * take_proffit_level3_base_buy/sell = 0 in all ten - the third tier is
    OFF, so tiers.tp_type_for() does NOT force tp_level_without_loss and
    the tp_avg arm can actually bite;
  * take_proffit_level1_base_buy/sell = 6 in all ten - the tiering that
    the noloss-fixpips arm rides is live;
  * gap_control = "op_stop", min_time_step = 0,
    take_profit_control_noloss_fixpips = 3, use_probe = False in all ten
    - constants, exactly as the census said, so every arm below is a
    genuine first rotation;
  * grid_step_base_* is ABSENT from the cards: geometry comes from the
    per-bar schedule, so the probe arm (which rescales grid_step and the
    multiplier through policy.build_overrides) has something to act on.

An arm that still moves nothing is then a RESULT - "the axis is dead in
our regime" - and --mini says so by name before the farm is touched.

PATH AND REUSE - the family path, unchanged since T-131: interleaved
driver, the ten T-102 configs, the shared T101_GUARD_* runs.json, the
combat filter vol_candle_max_size:0 on every arm. base_il and k13 are
already there and are READ, not repaid; only the eleven arms are paid
for (11 x 170 = 1 870 runs).

    python -X utf8 scripts/t163_blind_axes.py --plan
    python -X utf8 scripts/t163_blind_axes.py --mini      # judged first
    python -X utf8 scripts/t163_blind_axes.py --remote
    python -X utf8 scripts/t163_blind_axes.py --self-test
    python -X utf8 scripts/t13x_family_judge.py --arms gapinc gapno mts60 \\
        mts300 mts900 mts3600 mts14400 tpavg tpavg_nlf1 tpavg_nlf8 \\
        tpavg_nlf20 probe
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
PY = [sys.executable, "-X", "utf8"]
DEPOSIT = "10000"
VC0 = "vol_candle_max_size:0"

TPAVG = ["tp_type_base_buy:tp_avg", "tp_type_base_sell:tp_avg"]

#: one arm per meaningful value of each blind axis. Names are what
#: t13x_family_judge is asked for, so they must not drift from the
#: docstring's --arms line (the self-test holds the two in step).
#:
#: AXES 3 AND 4 ARE ONE TWO-DIMENSIONAL AXIS, not two, and that is a
#: reading of the core rather than a preference (core-digger, 26.08).
#: take_profit_control_noloss_fixpips is read by exactly one path - the
#: ct-override at tick_core.py:869-874, which replaces the target with
#: basket breakeven plus those pips. The override is armed at exactly one
#: line, tick_core.py:1063, and the early return at tick_core.py:1042
#: makes it unreachable while tp_type is "tp_level_without_loss": at that
#: setting tiers.tp_type_for returns the same string at every depth and
#: the branch leaves before arming anything. The engine's own test says so
#: (tests/test_ct_timer.py:36-44 sets tp_avg for precisely this reason).
#: So a lone fixpips arm CANNOT move a number, and tp_avg's own effect on
#: the take line is only the commission term - 0.193 / 0.188 / 0.184 pips
#: at depth 8/12/15. The content of the axis is that tp_avg UNLOCKS the
#: override. Hence the ladder below, and hence the lone nlf8 arm lives in
#: MINI_WITNESS instead of here: it is evidence, not a candidate.
ARMS = {
    # --- gap_control: the two modes never executed here. op_stop (base)
    # builds a pending stop ladder into the gap; inc_lot adds at market
    # with the lot the skipped knees would have carried; no_gap adds one
    # knee at market and forgets the gap ever happened.
    "gapinc": ["gap_control:inc_lot"],
    "gapno": ["gap_control:no_gap"],
    # --- min_time_step: seconds that must pass since the LAST order's open
    # before another knee may be added. 0 = disabled. A ladder that cannot
    # add faster than this spreads over time, so the same 15 knees cover a
    # longer move - reach bought with patience instead of with capital.
    # 60 s is barely a throttle, 3600 s is one knee an hour.
    "mts60": ["min_time_step:60"],
    "mts300": ["min_time_step:300"],
    "mts900": ["min_time_step:900"],
    "mts3600": ["min_time_step:3600"],
    # 4 h, added AFTER the mini and because of it: at 3600 s the quarter
    # still traded exactly 77 times, same as the base, so the throttle was
    # only perturbing fills (net -430.01 against -407.99) and never
    # actually withholding a knee. If the trade count does not move here
    # either, the axis cannot be a reach lever in this regime - and that
    # is the finding, not a failed arm.
    "mts14400": ["min_time_step:14400"],
    # --- tp_type + the ct no-loss override it unlocks. tpavg alone runs
    # the override at the shipped 3 pips; the three below walk it. The
    # mechanism: when the tiered target would still be a loss and the ct
    # timer (90 s without an add) fires, the target becomes breakeven plus
    # fixpips. At 3 that is CLOSER than the family's tier take of 6 pips,
    # at 20 it is further - a frequency-versus-size ladder that reaches
    # BELOW the tier take, which this family has never had.
    "tpavg": list(TPAVG),
    "tpavg_nlf1": TPAVG + ["take_profit_control_noloss_fixpips:1"],
    "tpavg_nlf8": TPAVG + ["take_profit_control_noloss_fixpips:8"],
    "tpavg_nlf20": TPAVG + ["take_profit_control_noloss_fixpips:20"],
    # --- use_probe: the fixed yardstick grid; when it would already be
    # probe_level_threshold (3) knees deep, policy widens the step and
    # flattens the multiplier by probe_cut_multiplier (0.5). Two known
    # dampers, both checked against the ten cards rather than assumed: the
    # lot half is clamped dead (policy clamps mult x 0.5 up to
    # multi_lots_factor_min = 1.0, and all twenty multipliers of the ten
    # sit in 1.028-1.976, i.e. under 2.0), and the whole block is skipped
    # on trending bars while use_adx_gate is True - True in all ten. So
    # what survives is the grid_step widening.
    "probe": ["use_probe:true"],
}

#: Arms that run in the MINI ONLY - evidence, never candidates, never farm.
#: A lone fixpips arm must return the base TO THE CENT (see the ARMS
#: comment); the mini is where that prediction is either confirmed for one
#: run's price or exposed as a misreading of the core.
MINI_WITNESS = {
    "nlf8": ["take_profit_control_noloss_fixpips:8"],
}

#: axis -> arms, for the per-axis verdict (an axis is dead only if EVERY
#: one of its arms is inert, not merely the first one tried)
AXES = {
    "gap_control": ["gapinc", "gapno"],
    "min_time_step": ["mts60", "mts300", "mts900", "mts3600", "mts14400"],
    "tp_noloss": ["tpavg", "tpavg_nlf1", "tpavg_nlf8", "tpavg_nlf20"],
    "use_probe": ["probe"],
}

#: the witness axis, judged in the mini and expected DEAD by construction
WITNESS_AXES = {"noloss_fixpips_alone": ["nlf8"]}

CONFIGS = [
    ("AUDUSD", "7c0a3368", "run_catalog/T022_PICK_VC0"),
    ("GBPUSD", "be76e259", "run_catalog/T025_FX_VC0"),
    ("AUDUSD", "9dfdd010", "run_catalog/PARETO3_AUDUSD"),
    ("GBPUSD", "629814ed", "run_catalog/PARETO_SGB_GBPUSD"),
    ("AUDUSD", "13e93eed", "run_catalog/PARETO_AUDUSD_RECF_LIQ"),
    ("GBPUSD", "dbd3f158", "run_catalog/PARETO_SGB_GBPUSD"),
    ("AUDUSD", "2f43f7b2", "run_catalog/PARETO2_AUDUSD"),
    ("GBPUSD", "0359d09e", "run_catalog/PARETO_SGB_GBPUSD"),
    ("AUDUSD", "e7410651", "run_catalog/PARETO3_AUDUSD"),
    ("GBPUSD", "0890be95", "run_catalog/PARETO_SGB_GBPUSD"),
]

BASE_ARM = f"base_il={VC0}"


def arms(names=None, witness: bool = False) -> list:
    """['name=field:value,...', ...] - the combat filter rides every arm."""
    pool = {**ARMS, **MINI_WITNESS} if witness else dict(ARMS)
    return [f"{name}=" + ",".join(parts) + f",{VC0}"
            for name, parts in pool.items()
            if not names or name in names]


def out_dir(run_id: str) -> str:
    # shared with T-101/131/132/133/135/150/160 on purpose: base_il and k13
    # already live there, so the judge gets its references for free
    return ("run_catalog/T101_GUARD_MINI" if run_id == "7c0a3368"
            else f"run_catalog/T101_GUARD_{run_id}")


def done_arms(run_id: str) -> dict:
    p = os.path.join(ROOT, out_dir(run_id), "runs.json")
    try:
        rows = json.load(open(p, encoding="utf-8"))
    except Exception:                                    # noqa: BLE001
        return {}
    out = {}
    for r in rows:
        out.setdefault(r.get("arm"), set()).add(tuple(r.get("window") or ()))
    return out


def census_rows(run_id: str) -> list:
    p = os.path.join(ROOT, "run_catalog",
                     f"T4B_QUARTER_CENSUS_{run_id}", "quarters.json")
    return json.load(open(p, encoding="utf-8"))["rows"]


def plan() -> int:
    total = 0
    for sym, rid, _cat in CONFIGS:
        try:
            rows = census_rows(rid)
        except OSError:
            print(f"  {sym} {rid}: ПЕРЕПИСИ НЕТ")
            continue
        n_win = sum(1 for r in rows if r.get("error") is None)
        done = done_arms(rid)
        need = sum(n_win - len(done.get(k, ())) for k in ARMS)
        total += need
        print(f"  {sym} {rid}: окон {n_win}, осталось {need}")
    print(f"итого прогонов ~{total}; плеч {len(ARMS)}, "
          f"base_il/k13 переиспользуются из T101_GUARD_*")
    return 0


def _hang_window(rid: str):
    """A quarter where the BASE hangs - deep baskets are guaranteed there.

    Every one of the five axes only shows itself on a ladder that actually
    goes deep: a gap mode needs a gap, a time throttle needs knees packed
    close together, a take definition needs a spread-out average entry. A
    quarter the base sails through would let a live axis look dead."""
    base_rows = json.load(open(
        os.path.join(ROOT, out_dir(rid), "runs.json"), encoding="utf-8"))
    hang_w = {tuple(r["window"]) for r in base_rows
              if r["arm"] == "base_il" and (r.get("hang") or 0) < -1}
    pick = [r for r in census_rows(rid)
            if r.get("error") is None and tuple(r["window"]) in hang_w]
    return pick[:1]


def mini(remote: bool, workers: str) -> int:
    """ALL ELEVEN ARMS on one hang quarter of one config - and judged.

    Every arm, not one: the five axes fail independently, and the whole
    point of the mini is to learn WHICH of them cannot move a number in
    our regime before 1 870 farm runs are spent finding out. Twelve runs
    at roughly 110 s each is about 11 minutes on two workers."""
    sym, rid, cat = CONFIGS[0]
    pick = _hang_window(rid)
    if not pick:
        print("МИНИ: у базы нет квартала с висяком - судить нечем")
        return 3
    mini_dir = os.path.join(ROOT, "run_catalog", "T163_MINI")
    os.makedirs(mini_dir, exist_ok=True)
    mini_cens = os.path.join(mini_dir, "census.json")
    json.dump({"rows": pick}, open(mini_cens, "w", encoding="utf-8"))
    # AN ERRORED ARM MUST BE RETRIED, NOT COUNTED AS DONE. config_ab's
    # resume map keys on (arm, window) for EVERY row it finds, error rows
    # included, so a failed arm is silently skipped on the next run and the
    # mini reports it as "НЕ ПОСЧИТАНО" forever. Paid for once: the probe
    # arm died on `use_probe:1` (validate() wants a real bool) and would
    # have stayed dead through every rerun.
    state = os.path.join(mini_dir, "runs.json")
    if os.path.exists(state):
        rows = json.load(open(state, encoding="utf-8"))
        kept = [r for r in rows if r.get("error") is None]
        if len(kept) != len(rows):
            print(f"МИНИ: выбрасываю {len(rows) - len(kept)} строк с ошибкой, "
                  f"чтобы плечи пересчитались")
            json.dump(kept, open(state, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
    print(f"МИНИ: {sym} {rid}, окно {pick[0]['window']}, "
          f"плеч {len(ARMS)} + свидетелей {len(MINI_WITNESS)} + база")
    rc = subprocess.run(PY + ["scripts/config_ab.py", cat, rid, sym,
                              "--deposit", DEPOSIT,
                              "--workers", "0" if remote else workers,
                              "--interleaved", "--census", mini_cens,
                              "--arms", BASE_ARM, *arms(witness=True),
                              "--out", "run_catalog/T163_MINI"]
                        + (["--remote"] if remote else []),
                        cwd=ROOT).returncode
    if rc:
        return rc
    return judge_mini()


#: TO THE CENT, not to the dollar. The first mini run of T-163 is why:
#: mts300 came back -407.84 against the base's -407.99 on the same 77
#: trades - fifteen cents, which a 1-dollar threshold called a copy of the
#: base and which is in fact the gate firing and moving a fill. An arm that
#: is structurally unreachable returns the base EXACTLY (gapinc, gapno and
#: mts60 all did, to the cent), so any nonzero difference is a bite. The
#: project's own phrase for the dead case is "вернул базу до цента"; the
#: threshold now means that literally.
_CENT = 0.005


def _moved(t: dict, b: dict) -> bool:
    """A number that could only appear if the arm actually fired."""
    return (t.get("trades") != b.get("trades")
            or abs((t.get("net_profit_liquidation") or 0)
                   - (b.get("net_profit_liquidation") or 0)) > _CENT
            or abs((t.get("worst_floating") or 0)
                   - (b.get("worst_floating") or 0)) > _CENT
            or abs((t.get("hang") or 0) - (b.get("hang") or 0)) > _CENT)


def judge_mini() -> int:
    """Per-arm and per-axis verdict of the mini. Trades column mandatory."""
    p = os.path.join(ROOT, "run_catalog", "T163_MINI", "runs.json")
    rows = json.load(open(p, encoding="utf-8"))
    by = {}
    for r in rows:
        if r.get("error") is None:
            by[r["arm"]] = r
    b = by.get("base_il")
    if not b:
        print("МИНИ-ПРИГОВОР: БАЗЫ НЕТ - ДЕФЕКТ")
        return 3
    print("\nплечо      сделок     нетликв      висяк  худш.плавающая  кусает")
    print(f"{'base_il':<9} {b['trades']:>7} {b['net_profit_liquidation']:>11.0f} "
          f"{(b.get('hang') or 0):>10.0f} {(b.get('worst_floating') or 0):>15.0f}"
          f"       -")
    bites = {}
    for name in list(ARMS) + list(MINI_WITNESS):
        t = by.get(name)
        if not t:
            print(f"{name:<9}   ПЛЕЧО НЕ ПОСЧИТАНО")
            bites[name] = None
            continue
        bites[name] = _moved(t, b)
        mark = "да" if bites[name] else "НЕТ"
        if name in MINI_WITNESS:
            mark += "  <- свидетель, ждали НЕТ"
        print(f"{name:<9} {t['trades']:>7} {t['net_profit_liquidation']:>11.0f} "
              f"{(t.get('hang') or 0):>10.0f} {(t.get('worst_floating') or 0):>15.0f}"
              f"  {mark}")
    print("\nПО ОСЯМ:")
    dead = []
    for axis, names in AXES.items():
        live = [n for n in names if bites.get(n)]
        if live:
            print(f"  {axis:<16} ЖИВАЯ - кусают: {', '.join(live)}")
        else:
            dead.append(axis)
            print(f"  {axis:<16} НЕ КУСАЕТ НИ ОДНИМ ЗНАЧЕНИЕМ на квартале с "
                  f"висяком - мертва в нашем режиме, фермы не стоит")
    for axis, names in WITNESS_AXES.items():
        live = [n for n in names if bites.get(n)]
        if live:
            print(f"  {axis:<16} КУСАЕТ ({', '.join(live)}) - ПРЕДСКАЗАНИЕ "
                  f"ПРОМАХНУЛОСЬ: разбор ядра обещал копию базы до цента")
        else:
            print(f"  {axis:<16} копия базы, как и предсказано разбором ядра "
                  f"(путь ct-override закрыт при tp_level_without_loss)")
    unknown = [n for n, v in bites.items() if v is None]
    if unknown:
        print(f"\nМИНИ-ПРИГОВОР: НЕ ПОСЧИТАНЫ {', '.join(unknown)} - ДЕФЕКТ")
        return 3
    if len(dead) == len(AXES):
        print("\nМИНИ-ПРИГОВОР: НИ ОДНА ОСЬ НЕ КУСАЕТ - ДЛИННЫЙ НЕ ЗАПУСКАТЬ")
        return 3
    print(f"\nМИНИ-ПРИГОВОР: живых осей {len(AXES) - len(dead)} из {len(AXES)}; "
          f"на ферму идут только их плечи")
    return 0


def identity_census(arm_names=None, ref: str = "base_il") -> int:
    """How often does each arm return `ref` EXACTLY, over all ten configs?

    THE COORDINATE THE FAMILY JUDGE DOES NOT HAVE, and the one this task
    turns on. t13x_family_judge answers "how much better" - hangs, median,
    income per floor, trades. For a blind axis the prior question is "did
    it act AT ALL, and how often", and the two are not the same: an
    EVENT-conditional axis (gap_control fires only on a gap, the ct
    override only when the tiered target is underwater and the timer runs
    out) can be worthless on average and still be alive in a handful of
    quarters - or be structurally unreachable and identical in all 170.
    Averages hide both cases behind the same "no effect".

    A quarter counts as IDENTICAL when trades match and net_liq, hang and
    worst_floating all agree to the cent - the same rule the mini uses, so
    the two verdicts cannot drift apart.

    `ref` matters as much as the count. Against base_il the question is
    "does this arm act at all"; against tpavg it is the sharper one this
    task needs - "does the fixpips HANDLE do anything once tp_avg has
    opened the DOOR", which comparing to the base cannot distinguish,
    because tp_avg moves every quarter on its own.
    """
    names = [n for n in (arm_names or list(ARMS)) if n != ref]
    tot = {n: [0, 0] for n in names}          # arm -> [identical, compared]
    per_cfg = {}
    for _sym, rid, _cat in CONFIGS:
        p = os.path.join(ROOT, out_dir(rid), "runs.json")
        try:
            rows = json.load(open(p, encoding="utf-8"))
        except OSError:
            continue
        base = {tuple(r["window"]): r for r in rows
                if r.get("arm") == ref and r.get("error") is None}
        cfg_row = {}
        for n in names:
            same = comp = 0
            for r in rows:
                if r.get("arm") != n or r.get("error") is not None:
                    continue
                b = base.get(tuple(r["window"]))
                if not b:
                    continue
                comp += 1
                if not _moved(r, b):
                    same += 1
            cfg_row[n] = (same, comp)
            tot[n][0] += same
            tot[n][1] += comp
        per_cfg[rid] = cfg_row
    print(f"СКОЛЬКО КВАРТАЛОВ ПЛЕЧО ВЕРНУЛО {ref} ДО ЦЕНТА (копий / сравнено)")
    print("плечо         " + "".join(f"{rid[:6]:>9}" for rid in per_cfg)
          + "     ВСЕГО")
    for n in names:
        cells = "".join(f"{per_cfg[rid][n][0]:>4}/{per_cfg[rid][n][1]:<4}"
                        for rid in per_cfg)
        s, c = tot[n]
        share = f"{100.0 * s / c:.0f}%" if c else "-"
        print(f"{n:<13} {cells} {s:>5}/{c:<5} {share:>5}")
    print("\nЧитать так: 100% - ось в этом режиме НЕДОСТИЖИМА (плечо не может "
          "укусить); 0% - действует всегда; между - ось СОБЫТИЙНАЯ, и доля "
          "есть частота самого события.")
    return 0


def live_arm_names() -> list:
    """Arms of the axes the mini found alive - the farm gets only these."""
    p = os.path.join(ROOT, "run_catalog", "T163_MINI", "runs.json")
    try:
        rows = json.load(open(p, encoding="utf-8"))
    except OSError:
        return list(ARMS)
    by = {r["arm"]: r for r in rows if r.get("error") is None}
    b = by.get("base_il")
    if not b:
        return list(ARMS)
    out = []
    for axis, names in AXES.items():
        if any(n in by and _moved(by[n], b) for n in names):
            out.extend(names)
    return out or list(ARMS)


#: fields each axis is allowed to touch. tp_noloss owns two because the
#: core makes them one axis - see the ARMS comment.
AXIS_FIELDS = {
    "gap_control": {"gap_control"},
    "min_time_step": {"min_time_step"},
    "tp_noloss": {"tp_type", "take_profit_control_noloss_fixpips"},
    "use_probe": {"use_probe"},
    "noloss_fixpips_alone": {"take_profit_control_noloss_fixpips"},
}


def self_test() -> int:
    spec_all = arms()
    assert len(spec_all) == len(ARMS) == 12, spec_all
    names = [s.split("=", 1)[0] for s in spec_all]
    assert names == list(ARMS), names
    # the witness never rides to the farm, and never collides with an arm
    assert not (set(MINI_WITNESS) & set(ARMS)), MINI_WITNESS
    assert len(arms(witness=True)) == len(ARMS) + len(MINI_WITNESS)
    # every arm belongs to exactly one axis, and every axis arm exists
    flat = [n for ns in AXES.values() for n in ns]
    assert sorted(flat) == sorted(ARMS), (flat, list(ARMS))
    assert len(flat) == len(set(flat)), flat
    assert sorted(n for ns in WITNESS_AXES.values() for n in ns) \
        == sorted(MINI_WITNESS)
    spec = dict(s.split("=", 1) for s in arms(witness=True))
    for name, body in spec.items():
        assert VC0 in body, f"{name}: боевой фильтр обязан ехать на каждом плече"
    # ONE axis per arm: an arm may only touch the fields of its own axis
    for axis, arm_names in {**AXES, **WITNESS_AXES}.items():
        for name in arm_names:
            parts = {**ARMS, **MINI_WITNESS}[name]
            fields = {p.split(":", 1)[0].replace("_base_buy", "")
                      .replace("_base_sell", "") for p in parts}
            assert fields <= AXIS_FIELDS[axis], (name, axis, fields)
    # the fixpips ladder must actually carry tp_avg - without it the field
    # is unreachable and every one of those arms is a copy of the base
    for name in ("tpavg_nlf1", "tpavg_nlf8", "tpavg_nlf20"):
        assert "tp_type_base_buy:tp_avg" in spec[name], name
        assert "tp_type_base_sell:tp_avg" in spec[name], name
    assert "take_profit_control_noloss_fixpips" not in spec["tpavg"]
    assert "tp_type" not in spec["nlf8"], "свидетель обязан быть БЕЗ tp_avg"
    # the values are the ones the enums accept - a typo here would be
    # rejected only at run time, one farm hour later
    from python_bridge.config import _GAP_CONTROL_CODES, _TP_TYPE_CODES
    assert "inc_lot" in _GAP_CONTROL_CODES and "no_gap" in _GAP_CONTROL_CODES
    assert spec["gapinc"].startswith("gap_control:inc_lot")
    assert spec["gapno"].startswith("gap_control:no_gap")
    assert "tp_avg" in _TP_TYPE_CODES
    for side in ("buy", "sell"):
        assert f"tp_type_base_{side}:tp_avg" in spec["tpavg"]
    # the axes are genuinely blind: the ten cards must carry the BASE value,
    # otherwise this is not a first rotation and the census was wrong
    from python_bridge.config import SupervisorConfig
    known = set(getattr(SupervisorConfig, "__dataclass_fields__", {}) or {})
    for parts in {**ARMS, **MINI_WITNESS}.values():
        for part in parts:
            assert part.split(":", 1)[0] in known, part
    # use_probe is a BOOL and validate() type-checks it: `use_probe:1` dies
    # with "must be true/false, got 1" (paid for with one mini run). It must
    # arrive as a real bool through config_ab's true/false branch.
    assert spec["probe"].startswith("use_probe:true"), spec["probe"]
    # config_ab must be able to PARSE an enum arm at all - before T-163 it
    # could not, and that is half the reason these axes never rotated
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    from config_ab import parse_arm
    a = parse_arm(spec_all[names.index("gapinc")])
    assert a["overrides"]["gap_control"] == "inc_lot", a
    assert a["overrides"]["vol_candle_max_size"] == 0, a
    a = parse_arm(spec_all[names.index("tpavg_nlf20")])
    assert a["overrides"]["tp_type_base_buy"] == "tp_avg", a
    assert a["overrides"]["take_profit_control_noloss_fixpips"] == 20, a
    a = parse_arm(spec_all[names.index("mts900")])
    assert a["overrides"]["min_time_step"] == 900, a
    assert isinstance(a["overrides"]["min_time_step"], int), a
    # a bool field needs a real bool - validate() type-checks it, and
    # `use_probe:1` cost one mini run to learn that
    a = parse_arm(spec_all[names.index("probe")])
    assert a["overrides"]["use_probe"] is True, a
    assert parse_arm("x=use_probe:false")["overrides"]["use_probe"] is False
    # the mini judge must call an unmoved arm dead and a moved one alive
    base = {"arm": "base_il", "trades": 10, "net_profit_liquidation": 100.0,
            "hang": 0.0, "worst_floating": -500.0}
    assert not _moved(dict(base), base)
    assert _moved({**base, "trades": 11}, base)
    assert _moved({**base, "net_profit_liquidation": 130.0}, base)
    assert _moved({**base, "worst_floating": -560.0}, base)
    # fifteen cents on the same trade count IS a bite - see _CENT
    assert _moved({**base, "net_profit_liquidation": 100.15}, base)
    assert not _moved({**base, "net_profit_liquidation": 100.001}, base)
    assert out_dir("7c0a3368").endswith("T101_GUARD_MINI")
    assert out_dir("dbd3f158").endswith("T101_GUARD_dbd3f158")
    assert len(CONFIGS) == 10
    # the judge is asked for exactly these names - keep the two in step
    assert set(names) <= set(__doc__.split("--arms", 1)[1].split())
    print(f"самопроверка t163_blind_axes: OK ({len(ARMS)} плеч по {len(AXES)} "
          f"осям на ферму плюс свидетель nlf8 только в мини, каждое плечо "
          f"трогает поля только своей оси, лесенка fixpips везёт tp_avg, "
          f"проба приходит настоящим bool, фильтр 0 везде, config_ab парсит "
          f"enum и true/false, судья отличает укус от копии базы до цента)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true",
                    help="один конфиг, квартал с висяком, ВСЕ плечи - и СУДИТЬ")
    ap.add_argument("--judge-mini", action="store_true",
                    help="пересудить уже посчитанный мини без прогонов")
    ap.add_argument("--identity", action="store_true",
                    help="сколько кварталов плечо вернуло базу ДО ЦЕНТА - "
                         "частота события для событийных осей")
    ap.add_argument("--identity-vs", default=None, metavar="ПЛЕЧО",
                    help="то же, но против другого плеча: --identity-vs tpavg "
                         "спрашивает, работает ли РУЧКА за уже открытой дверью")
    ap.add_argument("--only-live", action="store_true",
                    help="на ферму только плечи осей, которые кусали в мини")
    ap.add_argument("--workers", default="2")
    ap.add_argument("--remote", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.plan:
        return plan()
    if a.judge_mini:
        return judge_mini()
    if a.identity_vs:
        return identity_census(ref=a.identity_vs)
    if a.identity:
        return identity_census()
    if a.mini:
        return mini(a.remote, a.workers)

    picked = live_arm_names() if a.only_live else list(ARMS)
    print(f"плечи свипа: {', '.join(picked)}", flush=True)
    remote_flag = ["--remote"] if a.remote else []
    t0 = time.time()
    for i, (sym, rid, cat) in enumerate(CONFIGS, 1):
        cens = os.path.join(ROOT, "run_catalog",
                            f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
        if not os.path.exists(cens):
            print(f"[{i}/{len(CONFIGS)}] {sym} {rid}: ПЕРЕПИСИ НЕТ, пропускаю",
                  flush=True)
            continue
        print(f"\n[{i}/{len(CONFIGS)}] {sym} {rid}: прошло "
              f"{(time.time() - t0) / 3600:.1f} ч", flush=True)
        subprocess.run(PY + ["scripts/config_ab.py", cat, rid, sym,
                             "--deposit", DEPOSIT, "--workers", a.workers,
                             "--interleaved",
                             "--arms", *arms(picked),
                             "--out", out_dir(rid), *remote_flag], cwd=ROOT)
    print(f"\nСВИП ЗАВЕРШЁН, всего {(time.time() - t0) / 3600:.1f} ч",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
