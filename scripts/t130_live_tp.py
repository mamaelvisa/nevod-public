#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-130: the live bot's take 30 vs the optimized plateau's 21, in numbers.

WHY. The live EURUSD bot barely trades (six opens, one close in 41 h) and
carries take_proffit 30 with grid_step 20 - 40% wider than the campaign
plateau's take 21-22 at the same step. The hypothesis is not "take 30 is
unreachable" (take is measured FROM the basket's breakeven) but "take 40%
past the optimum strangles TURNOVER, and in a range that is the difference
between a close and a hang".

FIDELITY, and how it is proven rather than assumed. The live bot is a
STATIC Setka: no ADX gate, no vol-adaptive scaling, no schedule. Arms are
therefore run with --static-mode ("the config's own base geometry with no
ATR/vol/ADX/schedule layer") + --interleaved on a shared account, deposit
10 000 (the live account's balance). The live settings from
C:\\MT5Live\\live_demo.json are mapped onto a schema-complete donor card
through config.PER_SIDE_STATIC_FIELDS, and the SELF-CHECK asserts that
SupervisorConfig(...).static_engine_settings(side) reproduces
EngineSettings(**live_settings) FIELD BY FIELD - an unmapped or leaked
field refuses the run instead of silently measuring a different bot.

WINDOWS: the 16 quarters of the be76e259 census (2022-06..2026-06) - the
farm's EURUSD covering window starts 2022-06-01.

JUDGING (the task's accept): (1) closed baskets and trades - the turnover
hypothesis directly; (2) median quarter and hang quarters - the price.
Both named; faster turnover bought with a worse median is not an
improvement. Paired by quarter (one geometry, two arms).

    python -X utf8 scripts/t130_live_tp.py --self-check
    python -X utf8 scripts/t130_live_tp.py --mini     # 1 quarter, judged
    python -X utf8 scripts/t130_live_tp.py            # all 16, farm
    python -X utf8 scripts/t130_live_tp.py --judge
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

LIVE_CONFIG = r"<MT5_LIVE_HOME>\live_demo.json"
DONOR_GLOB = "run_catalog/EURUSD_KOPILKA_2022_2026"   # cards: .json or .json.gz (T-231)
OUT_DIR = os.path.join(ROOT, "run_catalog", "T130_LIVE_TP")
DEPOSIT = 10000.0
PLATEAU_TP = 21

#: live EngineSettings name -> SupervisorConfig per-side base field.
#: THE INVERSE of config.PER_SIDE_STATIC_FIELDS plus the seven main knobs,
#: which live outside that table. A live settings key absent here REFUSES.
MAIN_KNOBS = {
    "grid_step": "grid_step_base_pips",
    "take_proffit": "take_proffit_base_pips",
    "multi_lots_factor": "multi_lots_factor_base",
    "mult_stop": "mult_stop_base",
    "max_lot": "max_lot_base",
}
GLOBALS = {
    "vol_candle_max_size": "vol_candle_max_size",
    "max_spread": "max_spread",
    "max_spread_stop_trading_timing": "max_spread_stop_trading_timing",
}


def live_settings() -> dict:
    return json.load(open(LIVE_CONFIG, encoding="utf-8"))["settings"]


def build_overrides() -> dict:
    from python_bridge.config import PER_SIDE_STATIC_FIELDS
    inv = {eng: cfg for cfg, eng in PER_SIDE_STATIC_FIELDS.items()}
    s = live_settings()
    over = {}
    unmapped = []
    for key, val in s.items():
        if key in GLOBALS:
            over[GLOBALS[key]] = val
        elif key in MAIN_KNOBS:
            over[f"{MAIN_KNOBS[key]}_buy"] = val
            over[f"{MAIN_KNOBS[key]}_sell"] = val
        elif key in inv:
            over[f"{inv[key]}_buy"] = val
            over[f"{inv[key]}_sell"] = val
        else:
            unmapped.append(key)
    if unmapped:
        raise SystemExit(f"ОТКАЗ: живые настройки без маппинга: {unmapped}")
    return over


def donor_config() -> dict:
    hits = cardfile.card_paths(os.path.join(ROOT, DONOR_GLOB))
    hits = [p for p in hits if not os.path.basename(p).startswith("_")]
    if not hits:
        raise SystemExit(f"ОТКАЗ: донора нет по {DONOR_GLOB}")
    return cardfile.read_json(hits[0])["config"]


def live_card(tp: int) -> dict:
    cfg = dict(donor_config())
    over = build_overrides()
    over["take_proffit_base_pips_buy"] = tp
    over["take_proffit_base_pips_sell"] = tp
    # fields the donor may carry that the live bot does NOT have: zero the
    # whole per-side static table to EngineSettings defaults first, then
    # apply the live values - a donor's ladder add or tier would otherwise
    # leak through and the self-check below would (rightly) refuse
    from python_bridge.config import PER_SIDE_STATIC_FIELDS
    from python_bridge.engine.settings import EngineSettings
    defaults = EngineSettings(**live_settings())
    for cfg_field, eng_field in PER_SIDE_STATIC_FIELDS.items():
        v = getattr(defaults, eng_field)
        cfg[f"{cfg_field}_buy"] = v
        cfg[f"{cfg_field}_sell"] = v
    cfg.update(over)
    # static_mode refuses (loudly, supervisor_worker.py) unless the
    # Nevod-only layers are explicitly OFF in the config itself - the live
    # bot has neither an ADX gate nor a probe
    cfg["use_adx_gate"] = False
    cfg["use_probe"] = False
    return cfg


def self_check(tp: int | None = None) -> int:
    """SupervisorConfig(...).static_engine_settings must reproduce
    EngineSettings(**live_settings) field by field, both sides."""
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine.settings import EngineSettings
    import dataclasses
    s = live_settings()
    if tp is not None:
        s = {**s, "take_proffit": tp}
    want = EngineSettings(**s)
    card = live_card(tp if tp is not None else s["take_proffit"])
    known = set(getattr(SupervisorConfig, "__dataclass_fields__", {}))
    kw = {k: v for k, v in card.items() if k in known}
    kw.setdefault("symbol", "EURUSD")
    sup = SupervisorConfig(**kw)
    bad = []
    for side in ("buy", "sell"):
        got = sup.static_engine_settings(side, None)
        for f in dataclasses.fields(EngineSettings):
            gv, wv = getattr(got, f.name), getattr(want, f.name)
            if gv != wv:
                bad.append((side, f.name, gv, wv))
    if bad:
        print("ОТКАЗ САМОПРОВЕРКИ - движок получил бы НЕ живого бота:")
        for side, name, gv, wv in bad[:20]:
            print(f"  {side} {name}: конфиг даёт {gv!r}, живой бот {wv!r}")
        return 3
    print(f"самопроверка t130: EngineSettings совпали поле в поле "
          f"(обе стороны, tp={s['take_proffit']})")
    return 0


def windows() -> list:
    cens = json.load(open(os.path.join(
        ROOT, "run_catalog", "T4B_QUARTER_CENSUS_be76e259",
        "quarters.json"), encoding="utf-8"))
    return [tuple(r["window"]) for r in cens["rows"] if r.get("error") is None]


def run(wins: list, workers: int) -> None:
    from python_bridge.dispatch import RemoteSpec, run_jobs, LostJobsError
    from config_ab import payload_row
    import threading
    os.makedirs(OUT_DIR, exist_ok=True)
    state = os.path.join(OUT_DIR, "runs.json")
    rows = []
    done = set()
    if os.path.exists(state):
        rows = [r for r in json.load(open(state, encoding="utf-8"))
                if not r.get("error")]
        done = {(r["arm"], tuple(r["window"])) for r in rows}
    arms = {"live30": live_card(30), "tp21": live_card(PLATEAU_TP)}
    jobs = {}
    for name, cfg in arms.items():
        for w0, w1 in wins:
            if (name, (w0, w1)) in done:
                continue
            jobs[f"{name}__{w0}"] = {**cfg, "__date_from__": w0,
                                     "__date_to__": w1}
    if not jobs:
        print("всё уже посчитано")
        return
    print(f"к счёту {len(jobs)} прогонов")
    lock = threading.Lock()
    t0 = time.time()
    wins_by = {f"{n}__{w0}": (n, w0, w1) for n in arms for w0, w1 in wins}

    def on_result(key, payload):
        n, w0, w1 = wins_by[key]
        row = payload_row(n, w0, w1, payload, [], t0)
        with lock:
            rows.append(row)
            json.dump(rows, open(state, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)

    flags = ["--check-stop-out", "--truncate-at-stop-out",
             "--use-ledger-sweep", "--enable-swap", "--enable-commission",
             "--delay-min-ms", "0", "--delay-max-ms", "0",
             "--account-leverage", "500",
             "--reference-deposit", str(DEPOSIT),
             "--interleaved", "--static-mode"]
    try:
        results, failures = run_jobs(
            jobs, "EURUSD", min(w for w, _ in wins), max(w for _, w in wins),
            worker_flags=flags,
            scratch=os.path.join(ROOT, "scratch", "t130_live_tp"),
            local_workers=workers, remote=RemoteSpec(), on_result=on_result)
    except LostJobsError as e:
        print(f"[remote] КАНАЛ УМЕР: {e} - готовое сохранено", flush=True)
        failures = e.failures
    for key, err in failures.items():
        print(f"  FAIL {key}: {str(err)[:160]}", flush=True)


def judge() -> int:
    state = os.path.join(OUT_DIR, "runs.json")
    rows = [r for r in json.load(open(state, encoding="utf-8"))
            if not r.get("error")]
    by = {}
    for r in rows:
        by[(r["arm"], tuple(r["window"]))] = r
    wins = sorted({w for a, w in by if a == "live30"})
    pairs = [(by[("live30", w)], by[("tp21", w)]) for w in wins
             if ("tp21", w) in by]
    print(f"кварталов в паре: {len(pairs)}")
    for name, idx in (("live30", 0), ("tp21", 1)):
        rs = [p[idx] for p in pairs]
        nl = [r["net_profit_liquidation"] for r in rs]
        hangs = sum(1 for r in rs if (r.get("hang") or 0) < -1)
        tr = st.median([r["trades"] for r in rs])
        wf = st.median([r["worst_floating"] for r in rs
                        if r.get("worst_floating") is not None])
        print(f"  {name:<7} висяков {hangs:>2}/{len(rs)}  медиана "
              f"{st.median(nl):>8.1f}  сумма {sum(nl):>9.0f}  "
              f"мед.сделок {tr:>4.0f}  мед.худ.плав {wf:>7.0f}")
    d = [p[1]["net_profit_liquidation"] - p[0]["net_profit_liquidation"]
         for p in pairs]
    plus = sum(1 for x in d if x > 0)
    dtr = [p[1]["trades"] - p[0]["trades"] for p in pairs]
    print(f"  tp21 - live30: парная медиана {st.median(d):+.1f}, "
          f"кварталов + {plus}/{len(d)}; сделок в квартал "
          f"{st.median(dtr):+.0f} (медиана разности)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-check", action="store_true")
    ap.add_argument("--self-test", action="store_true",
                    help="синоним --self-check для переписи приборов")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--workers", type=int, default=0,
                    help="местные слоты run_jobs; 0 = только ферма")
    a = ap.parse_args()
    if a.self_check or a.self_test:
        rc = self_check()
        return rc or self_check(PLATEAU_TP)
    if a.judge:
        return judge()
    rc = self_check()
    if rc:
        return rc
    wins = windows()
    if a.mini:
        wins = wins[:1]
    run(wins, a.workers)
    if a.mini:
        state = os.path.join(OUT_DIR, "runs.json")
        rows = json.load(open(state, encoding="utf-8"))
        by = {(r["arm"], tuple(r["window"])): r for r in rows
              if not r.get("error")}
        w = wins[0]
        b, t = by.get(("live30", w)), by.get(("tp21", w))
        if not b or not t:
            print("МИНИ-ПРИГОВОР: НЕТ ПАРЫ - ДЕФЕКТ")
            return 3
        moved = t["trades"] != b["trades"] or abs(
            (t["net_profit_liquidation"] or 0)
            - (b["net_profit_liquidation"] or 0)) > 1
        print(f"  live30: trades {b['trades']} net "
              f"{b['net_profit_liquidation']:.0f}")
        print(f"  tp21:   trades {t['trades']} net "
              f"{t['net_profit_liquidation']:.0f}")
        print("МИНИ-ПРИГОВОР:", "ПЛЕЧО СТРЕЛЯЕТ" if moved
              else "НЕ СТРЕЛЯЕТ - ДЕФЕКТ")
        return 0 if moved else 3
    return judge()


if __name__ == "__main__":
    sys.exit(main())
