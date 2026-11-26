# -*- coding: utf-8 -*-
"""T-556: the STATIC TWIN of a live set run on the live bot's own tape - the mini-run.

The card runs of a live set carry the supervisor's schedule (ADX gate and step/take/lot rescale by volatility, T-555 section 2);
the live bot is static.  Before any four-year twin (the heavy part of T-556) the twin is run on the ONE tape where the live
bot's decisions are on record: the live robo EURCAD tape against the fills of the same bot.  Question: does the plain engine,
given the live JSON the way the bot reads it, take the bot's decisions on that tape - and where does it fork?

    python -X utf8 scripts/t556_static_twin.py --mini            # runs the twin, writes docs/reports/T556_twin_mini.{txt,json}
    python -X utf8 scripts/t556_static_twin.py --mini --no-write # prints the report only
    python -X utf8 scripts/t556_static_twin.py --run --pair EURCAD   # the FOUR-YEAR twin on the CARD's own tape (a heavy tick driver: `heavy_gate.py --wait` first)
    python -X utf8 scripts/t556_static_twin.py --check-tape --pair EURCAD   # load the card's tape and compare it with the twin's; no engine run, nothing written
    python -X utf8 scripts/t556_static_twin.py --tape-report     # the nominal period and the real tape of the cards of the twin pairs: docs/reports/T556_tape_check.txt
    python -X utf8 scripts/t556_static_twin.py --behaviour       # T-555 section 2 again, the reference is the twin (needs the twin documents)
    python -X utf8 scripts/t556_static_twin.py --durations       # how long the SAME cycles live in the bot and in the twin, and the bot's link-down windows (docs/reports/T556_twin_durations.txt)
    python -X utf8 scripts/t556_static_twin.py --vs-card         # EVERY pair with a twin document against its card on the same tape: positions a day, deep share, the last cycle opened, the cycles that never closed (docs/reports/T556_twin_vs_card.txt)
    python -X utf8 scripts/t556_static_twin.py --run --pair NZDCHF --profile CARD   # the card's OWN pipeline (its flags: deposit, stop-out, swap, commission, grace tail) with the schedule OFF
    python -X utf8 scripts/t556_static_twin.py --run --pair NZDCHF --profile CARD --schedule on   # the CONTROL: the same route with the card's schedule - it must give the card's cycles one for one
    python -X utf8 scripts/t556_static_twin.py --self-test

TWO PROFILES.  A0 (default) is the engine's interleaved fast path on an ideal broker with an explicit account (the engine's own 10 000 unless --deposit says otherwise): the REFERENCE OF THE LIVE BOTS, whose
decisions it repeats.  CARD is the route for the comparison with the CARD: `supervisor_worker.run_one_trial` with the card's worker_flags and the ADX gate off, so that the schedule is the ONLY difference
(the first seven twins ran as A0 against cards that ran on the single path without a margin gate, with swap and commission and a deposit of 90 000: FINDINGS T-556.6).

The four-year run writes a study document run_catalog/T556_TWIN_<PAIR>/twin.json.gz in the layout of a study card (`payload.cycles`, `window`), so
scripts/t555_live_regime.card_cycles reads it as it reads any reference.  It runs on the tape the CARD ran on: the window is read from the card's long run and
the loaded tape must equal the card's (tick count and checksum) or the run is refused.  The card's `period` is only the nominal window - the EURCAD and EURUSD
cards say 2026-07-15 and ran on a tape that ends on 2026-07-28 (found 2026-10-06, before the four-year run).

Design: docs/T556_STATIC_TWIN_DESIGN.md (core-digger, with path:line); the prediction is predict_1005d in docs/tasks.yaml T-556.
Read-only on the live layer: the tape and the logs are read, nothing is written next to the bot.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t555_live_regime as T5            # the live fills -> baskets machinery and the server clock, one copy of each

LIVE_ROOT = "C:/MT5Live"
FAMILY = os.path.join(LIVE_ROOT, "live_family_robo_eurcad.json")
BROKER = "robo"
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T556_twin_mini.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T556_twin_mini.json")

#: the operator closed 11 positions by hand; the bot noticed it at the next poll (alerts.log, machine clock = Moscow = server in September)
MANUAL_CUT_LOCAL = dt.datetime(2026, 9, 14, 23, 47, 15)
OPENS_BAND = 0.20        # predict_1005d (c): twin opens within +-20% of the live ones
DEEP = 3                 # a deep cycle holds at least this many positions
PAIR_TWINS = ("EURCAD", "AUDCAD", "EURUSD")                         # the three live sets whose cards carry the supervisor's schedule (T-555 section 2)
DUR_TXT = os.path.join(ROOT, "docs", "reports", "T556_twin_durations.txt")
BEH_TXT = os.path.join(ROOT, "docs", "reports", "T556_behaviour_vs_twin.txt")
BEH_JSON = os.path.join(ROOT, "docs", "reports", "T556_behaviour_vs_twin.json")
TAPE_TXT = os.path.join(ROOT, "docs", "reports", "T556_tape_check.txt")
TVC_TXT = os.path.join(ROOT, "docs", "reports", "T556_twin_vs_card.txt")
TVC_TXT_CARD = os.path.join(ROOT, "docs", "reports", "T556_twin_vs_card_cardprofile.txt")
PROFILES = ("A0", "CARD")      # A0: an ideal broker on an explicit account (the reference of the LIVE bots); CARD: the card's own pipeline minus the schedule (the comparison with the CARD)
SCHEDULES = ("off", "on")      # CARD profile: 'off' = the twin (ADX gate off, static_mode), 'on' = the CONTROL (the card's config as it is; it must reproduce the card)
TWIN_DIR = {"A0": "T556_TWIN_", "CARD": "T556_TWINC_"}      # the folder prefix of the twin documents of each profile under run_catalog/
CARD_FLAG_VALUES = {"--reference-deposit": ("reference_deposit", float), "--grace-period-days": ("grace_period_days", int), "--direction": ("direction", str),
                    "--account-leverage": ("account_leverage", int), "--stop-out-level-percent": ("stop_out_level_percent", float),
                    "--delay-min-ms": ("delay_min_ms", int), "--delay-max-ms": ("delay_max_ms", int)}      # a worker flag with a value -> the keyword of run_one_trial and its type
CARD_FLAG_SWITCHES = {"--check-stop-out": "check_stop_out", "--truncate-at-stop-out": "truncate_at_stop_out", "--enable-swap": "enable_swap", "--enable-commission": "enable_commission",
                      "--interleaved": "use_interleaved", "--use-ledger-sweep": "use_ledger_sweep"}
DEFAULT_DEPOSIT = 10000.0      # run_interleaved_fast's own default deposit (python_bridge/engine/tick_core_fast_interleaved.py:661-663), the one the first seven twins ran on
STOPPED_DAYS = 30        # the twin counts as STOPPED when its last cycle opened this many days before the card's last one
TVC_INPUT_DEBT = ("ВХОД ДВОЙНИКОВ (ДОЛГ T-556, прочитано в движке 09.10.2026 23:52, в документы двойников не записано): двойник считан движком run_interleaved_fast с неявным "
                  "депозитом 10 000 без стоп-аута и с воротами свободной маржи (первый ордер стороны не открывается, пока свободная маржа обеих сторон вместе не больше нуля); "
                  "карточка - одиночным путём без этих ворот, эталонный депозит 90 000. Там, где у двойника стек в 14-15 колен висит годами (NZDCHF, EURUSD), ворота останавливают "
                  "открытие ордеров, поэтому строки 'последний открытый цикл' и 'НЕ ЗАКРЫЛОСЬ' этих пар нельзя читать как поведение набора без расписания, а отношение к карточке - "
                  "как эффект одного расписания. Перезапуск с депозитом карточки и записью счётчика отказов ворот - задача T-556.")
A_RATIO = (1.10, 1.40)   # predict_1005d (a): the twin opens this many times the card's positions a day ...
A_DEEP = (0.03, 0.10)    # ... and its share of cycles with DEEP+ positions is this much higher (absolute)


# ----------------------------------------------------------------------------------------------------------------
# time
# ----------------------------------------------------------------------------------------------------------------

def detect_manual_cut(alerts_path: str) -> dt.datetime | None:
    """The machine-clock moment of the FIRST manual closure the bot noticed ('reconcile: position #N closed (manual)' in its alerts.log): the operator closed positions by hand and the
    bot adopted the empty book.  None when the log has no such line or cannot be read."""
    pat = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \[\w+\] reconcile: position #\d+ closed \(manual\)")
    try:
        with io.open(alerts_path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                m = pat.match(ln)
                if m:
                    return dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
    except OSError:
        pass
    return None


def mini_paths(broker: str, pair: str) -> tuple:
    """Where the mini-run report of a bot goes: the first one (robo EURCAD) keeps its name, the others carry the broker and the pair."""
    if broker == BROKER and pair.upper() == "EURCAD":
        return OUT_TXT, OUT_JSON
    tag = "%s_%s" % (broker, pair.upper())
    return (os.path.join(ROOT, "docs", "reports", "T556_twin_mini_%s.txt" % tag), os.path.join(ROOT, "docs", "reports", "T556_twin_mini_%s.json" % tag))


def hours_of(t) -> float:
    """np.datetime64 / Timestamp / None -> hours since the epoch on the server-labelled clock of the tape; nan for None and NaT."""
    if t is None:
        return float("nan")
    a = np.datetime64(t, "us")
    if np.isnat(a):
        return float("nan")
    return float(a.astype("int64")) / 3.6e9


def server_hours_to_local(h: float) -> dt.datetime:
    """Hours on the server-labelled clock -> the clock of the operator's machine (Moscow, UTC+3 all year)."""
    off = T5.server_offset_hours(dt.datetime.utcfromtimestamp(h * 3600 - 3 * 3600))
    return dt.datetime.utcfromtimestamp(h * 3600 - off * 3600 + 3 * 3600)


def fmt_h(h: float) -> str:
    return "-" if h is None or not np.isfinite(h) else server_hours_to_local(h).strftime("%d.%m %H:%M:%S")


# ----------------------------------------------------------------------------------------------------------------
# the engines: the live JSON the way the bot reads it
# ----------------------------------------------------------------------------------------------------------------

def load_family(path: str = FAMILY) -> dict:
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def landing_of(cfg: dict) -> bool:
    """A bot on LANDING (T-474) has `open_first_order` false on BOTH sides: no new cycles, open ones keep adding.  A set that is on landing opens
    no cycle at all, so its twin cannot be built from it as it stands."""
    return (cfg.get("settings_buy") or {}).get("open_first_order") is False and (cfg.get("settings_sell") or {}).get("open_first_order") is False


def engine_inputs(cfg: dict, lift_landing: bool = False) -> dict:
    """Exactly what scripts/live_bot_demo.py:166-183 builds from the family JSON: per-side settings (`settings` is the symmetric
    base, `settings_buy`/`settings_sell` override it), pip/point/contract from expected_spec, leverage, margin_hedged.
    `lift_landing` (the twin of a set that is on landing): `open_first_order` is put back to true on both sides - the one field landing changes."""
    from python_bridge.engine.settings import EngineSettings
    spec = cfg.get("expected_spec") or {}
    point = float(spec.get("point", 1e-5))
    digits = int(spec.get("digits", 5))
    base = cfg.get("settings") or {}
    sb, ss = dict(cfg.get("settings_buy") or {}), dict(cfg.get("settings_sell") or {})
    lifted = bool(lift_landing and landing_of(cfg))
    if lifted:
        sb["open_first_order"], ss["open_first_order"] = True, True
    return {"s_buy": EngineSettings(**{**base, **sb}), "s_sell": EngineSettings(**{**base, **ss}),
            "pip": point * (10.0 if digits in (3, 5) else 1.0), "point": point,
            "contract": float(spec.get("trade_contract_size", 100000.0)),
            "leverage": int(cfg.get("leverage", 500)), "margin_hedged": cfg.get("margin_hedged"), "landing_lifted": lifted}


def card_check(cfg: dict, inp: dict, root: str = ROOT, loader=None) -> dict:
    """The set the twin runs against the CARD's own static settings (the project's one converter, scripts/live_family_from_card.py): {side: [names of the
    EngineSettings fields that differ]}; empty lists when the twin is exactly the card's set without its schedule."""
    import dataclasses
    if loader is None:
        import live_family_from_card as LF
        loader = LF.load_config
    card_cfg = loader(os.path.join(root, cfg["card"]["path"]))[0]
    out = {}
    for side, key in (("buy", "s_buy"), ("sell", "s_sell")):
        want, got = card_cfg.static_engine_settings(side, None), inp[key]
        out[side] = [f.name for f in dataclasses.fields(want) if getattr(want, f.name) != getattr(got, f.name)]
    return out


def card_trial_kwargs(card_doc: dict | None) -> dict | None:
    """The keyword arguments with which `supervisor_worker.run_one_trial` repeats the card's own long run, read from `test_runs[0].worker_flags` of a card or the top-level `worker_flags` of a study document
    (reference deposit, grace tail, direction, leverage, stop-out check and level, truncation, swap, commission, delay, and the two switches of the route: interleaved, ledger sweep).  A flag the twin cannot repeat, a flag without a value and a value of the wrong type are REFUSED by name: a run that cannot be repeated exactly
    is not repeated.  None when the card has no worker_flags or no deposit."""
    runs = (card_doc or {}).get("test_runs") or []
    flags = runs[0].get("worker_flags") if runs and isinstance(runs[0], dict) else (card_doc or {}).get("worker_flags")
    if not isinstance(flags, list):
        return None
    kw: dict = {}
    i = 0
    while i < len(flags):
        f = flags[i]
        if f in CARD_FLAG_VALUES:
            name, typ = CARD_FLAG_VALUES[f]
            try:
                kw[name] = typ(flags[i + 1])
            except (IndexError, TypeError, ValueError):
                raise SystemExit("ОТКАЗ: у флага карточки %s нет значения нужного вида (дальше в списке: %r)" % (f, flags[i + 1:i + 2]))
            i += 2
        elif f in CARD_FLAG_SWITCHES:
            kw[CARD_FLAG_SWITCHES[f]] = True
            i += 1
        else:
            raise SystemExit("ОТКАЗ: флаг карточки %r двойник повторить не умеет: прогон карточки нельзя повторить точно" % (f,))
    return kw if "reference_deposit" in kw else None


def card_account(card_doc: dict | None) -> dict | None:
    """The account and the cost flags the CARD's long run was computed with, for the document: {'deposit', 'stop_out_level_percent' (None when the run did not check the stop-out),
    'truncate_at_stop_out', 'swap', 'commission', 'source': 'card'}; None when `card_trial_kwargs` has nothing to give (no flags, no deposit, a flag that cannot be repeated)."""
    try:
        kw = card_trial_kwargs(card_doc)
    except SystemExit:
        return None
    if kw is None:
        return None
    return {"deposit": kw["reference_deposit"], "stop_out_level_percent": kw.get("stop_out_level_percent") if kw.get("check_stop_out") else None,
            "truncate_at_stop_out": bool(kw.get("truncate_at_stop_out")), "swap": bool(kw.get("enable_swap")), "commission": bool(kw.get("enable_commission")), "source": "card",
            "interleaved": bool(kw.get("use_interleaved")), "ledger_sweep": bool(kw.get("use_ledger_sweep"))}


def require_profile(profile: str) -> None:
    """A profile the script does not know is refused before anything is loaded."""
    if profile not in PROFILES:
        raise SystemExit("ОТКАЗ: профиль %r неизвестен, есть %s" % (profile, ", ".join(PROFILES)))


def flags_document(card_doc: dict | None, pair: str, loader=None) -> dict | None:
    """The document that holds the worker flags of the card's long run: the card itself, or - where the card keeps no flags (EURCAD: V9_EURCAD_CONS) - the full-window run of the same config that the
    reports already read the cycles from (`t555_live_regime.CYCLE_FALLBACK`).  None when neither has them."""
    if card_trial_kwargs(card_doc) is not None:
        return card_doc
    path = T5.CYCLE_FALLBACK.get(pair.upper())
    if path is None:
        return None
    doc = (loader or load_doc)(path)
    return doc if card_trial_kwargs(doc) is not None else None


def trial_config(card_config: dict, schedule: str) -> dict:
    """The config the card's own pipeline is repeated with: the card's config AS IT IS for the CONTROL (schedule 'on': the run must reproduce the card), with the ADX gate switched off for the TWIN
    ('off'); a copy either way, the card is never touched."""
    if schedule not in SCHEDULES:
        raise SystemExit("ОТКАЗ: расписание %r неизвестно, есть %s" % (schedule, ", ".join(SCHEDULES)))
    return dict(card_config) if schedule == "on" else dict(card_config, use_adx_gate=False)


def run_trial(card_doc: dict, pair: str, window: tuple, schedule: str = "off", runner=None, flags_doc: dict | None = None) -> dict:
    """The card's own pipeline over the card's nominal window with the card's own flags: `run_one_trial(config, PAIR, from, to, static_mode=<schedule off>, require_cache=True, **flags)`.
    The twin (schedule 'off') runs the static set with the ADX gate off; the control (schedule 'on') is the card's config and must give the card's cycles.  `runner` stands in for run_one_trial in tests."""
    kw = card_trial_kwargs(flags_doc if flags_doc is not None else card_doc)
    if kw is None:
        raise SystemExit("ОТКАЗ: у карточки нет worker_flags с --reference-deposit: прогон карточки нечем повторить")
    cfg = trial_config(card_doc["config"], schedule)
    if runner is None:
        from python_bridge.loadtest.supervisor_worker import run_one_trial as runner
    return runner(cfg, pair.upper(), window[0], window[1], static_mode=(schedule == "off"), require_cache=True, **kw)


def cycles_from_trial(res: dict) -> list:
    """The cycles of a `run_one_trial` result as study-card rows (direction -1 short / +1 long, levels, open/close time as the card layout writes them, closed, profit, close reason), in opening order."""
    import run_payload
    out = []
    for c in run_payload.cycle_list(res):
        closed = bool(c.get("closed"))
        out.append({"direction": int(c["direction"]), "levels": int(c["levels"]), "open_time": us_iso(c["open_time"]),
                    "close_time": us_iso(c["close_time"]) if closed and c.get("close_time") else None, "closed": closed,
                    "profit": round(float(c.get("profit") or 0.0), 6), "close_reason": None if c.get("close_reason") is None else str(c["close_reason"])})
    out.sort(key=lambda r: (r["open_time"], r["direction"]))
    return out


def cycles_compare(a: dict, b: dict) -> dict:
    """How two cycle lists in `card_cycles` form differ, counting CYCLES (an index-wise comparison of sorted lists would let one moved cycle shift all the rest).  A cycle is matched when the other list has
    one with the same opening MILLISECOND, the same number of levels and the same closed flag (the engine's times are milliseconds; a 1 ms difference is a real difference).  Returns {'n_a', 'n_b',
    'unmatched_a', 'unmatched_b' (cycles with no partner), 'first' (the earliest unmatched opening, a sentence, or None)}."""
    import collections

    def keys(c):
        ms = np.rint(c["open_h"] * 3.6e6).astype("int64")
        return collections.Counter(zip(ms.tolist(), np.rint(c["levels"]).astype("int64").tolist(), [bool(x) for x in c["closed"]]))
    ka, kb = keys(a), keys(b)
    ua, ub = ka - kb, kb - ka
    first = None
    left = sorted(ua.elements())
    if left:
        t = np.datetime64(int(left[0][0] * 1000), "us")
        first = "первый цикл без пары: открыт %s, колен %d" % (str(t)[:23], left[0][1])
    return {"n_a": int(a["n"]), "n_b": int(b["n"]), "unmatched_a": int(sum(ua.values())), "unmatched_b": int(sum(ub.values())), "first": first}


NEAR_SHARE = 0.005      # a control with no more unmatched cycles than this share of the card's is 'near': the same book, a few cycles shifted in time (AUDCAD: 2026-04-13)


def control_verdict(cmp: dict) -> tuple:
    """The verdict of a control run against the card: ('exact', ...) every cycle has its partner; ('near', ...) the same number of cycles and at most NEAR_SHARE of them without a partner;
    ('broken', ...) anything else.  Returns (verdict, a sentence)."""
    n = cmp["n_b"]
    if cmp["n_a"] != cmp["n_b"]:
        return "broken", "число циклов %d против %d" % (cmp["n_a"], cmp["n_b"])
    if cmp["unmatched_a"] == 0 and cmp["unmatched_b"] == 0:
        return "exact", "совпали все %d циклов: времена открытия до миллисекунды, колена, закрытость" % n
    txt = "у %d из %d циклов нет пары с тем же временем открытия, числом колен и закрытостью (%s)" % (cmp["unmatched_a"], n, cmp["first"])
    return ("near" if cmp["unmatched_a"] <= NEAR_SHARE * n else "broken"), txt


def cycles_agree(a: dict, b: dict) -> tuple:
    """Whether two cycle lists in `card_cycles` form are the SAME cycles (verdict 'exact' of `control_verdict`): (equal, a sentence that says what differs)."""
    v, txt = control_verdict(cycles_compare(a, b))
    return v == "exact", txt


CONTROL_WORDS = {"exact": "THE SAME CYCLES AS THE CARD", "near": "NEARLY THE CARD'S CYCLES", "broken": "NOT THE CARD'S CYCLES"}


def control_record(cmpr: dict, reference: str | None) -> dict:
    """The control verdict as the twin document keeps it: the counts of `cycles_compare`, the verdict word of `control_verdict`, `equal` (true for an 'exact' repeat only), the sentence and where the
    card's cycles were read from."""
    verdict, text = control_verdict(cmpr)
    return dict(cmpr, verdict=verdict, equal=(verdict == "exact"), text=text, reference=reference)


def with_deposit(account: dict | None, deposit: float | None) -> dict | None:
    """The account of a run with a deposit given by hand: the profile's account (or the engine's own, no stop-out) with the deposit replaced and the source named 'override'; unchanged when none is given."""
    if deposit is None:
        return account
    return dict(account or {"stop_out_level_percent": None}, deposit=float(deposit), source="override")


def gate_counts(res: dict) -> dict:
    """What the two engines refused to open, by gate (`gate_denials` of each side, the free-margin gate is 'fo_margin_gate'): {'short': {...}, 'long': {...}}; None for a side without the counter."""
    out = {}
    for side in ("short", "long"):
        gd = getattr(res.get(side), "gate_denials", None)
        out[side] = dict(gd) if isinstance(gd, dict) else None
    return out


def run_plain(df, inp: dict) -> dict:
    """The plain (reference) engines on a tick DataFrame (time, bid, ask): two TickGridEngine sharing ONE GateTimers, zero delay,
    no swap, no commission, no pad (the live engine is built the same way)."""
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved
    gates = GateTimers()

    def mk(is_buy):
        return TickGridEngine(inp["s_buy"] if is_buy else inp["s_sell"], pip_size=inp["pip"], contract_size=inp["contract"],
                              is_buy=is_buy, point_size=inp["point"], account_leverage=inp["leverage"], shared_gates=gates,
                              margin_hedged=inp["margin_hedged"], delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
    short, long_ = mk(False), mk(True)
    sc, lc = run_interleaved(short, long_, df)
    return {"short": short, "long": long_, "short_cycles": sc, "long_cycles": lc}


def run_fast(df, inp: dict, account: dict | None = None) -> dict:
    """The vectorised twin of the same run (bit-exact by contract): the identity check of the harness."""
    from python_bridge import tick_cache
    return run_fast_ticks(tick_cache.TickArrays(df["time"].values, df["bid"].values, df["ask"].values), inp, account)


def run_fast_ticks(ticks, inp: dict, account: dict | None = None) -> dict:
    """The vectorised engines on tick ARRAYS (tick_cache.TickArrays, memory-mapped for a four-year window): no float curve is collected, a twin
    needs the cycles only.  `account` (the CARD profile: `card_account`) gives the deposit and the stop-out of the run; without it the engine's own default deposit stands and
    there is no stop-out.  The account actually used comes back under `account`."""
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import GateTimers
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
    gates = GateTimers()

    def mk(is_buy):
        return VectorizedTickGridEngine(inp["s_buy"] if is_buy else inp["s_sell"], pip_size=inp["pip"], contract_size=inp["contract"],
                                        is_buy=is_buy, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
                                        account_leverage=inp["leverage"], shared_gates=gates, margin_hedged=inp["margin_hedged"],
                                        collect_float_curve=False, point_size=inp["point"])
    short, long_ = mk(False), mk(True)
    kw = {}
    used = {"deposit": DEFAULT_DEPOSIT, "stop_out_level_percent": None, "source": "engine default"}
    if account:
        kw = {"deposit": float(account["deposit"]), "stop_out_level_percent": account.get("stop_out_level_percent")}
        used = {"deposit": float(account["deposit"]), "stop_out_level_percent": account.get("stop_out_level_percent"), "source": account.get("source", "card")}
    sc, lc = run_interleaved_fast(short, long_, ticks, **kw)
    return {"short": short, "long": long_, "short_cycles": sc, "long_cycles": lc, "account": used}


def cycle_rows(res: dict) -> list:
    """The cycles of a run as plain dicts in time order: side L/S, first-position time and close time in server-clock hours, levels
    (positions opened), closed, profit, close reason."""
    rows = []
    for side, key in (("S", "short_cycles"), ("L", "long_cycles")):
        for c in res[key]:
            rows.append({"side": side, "t_open": hours_of(c.open_time), "t_close": hours_of(c.close_time) if c.closed else float("nan"),
                         "levels": int(c.levels), "closed": bool(c.closed), "profit": float(c.profit), "reason": str(c.close_reason)})
    rows.sort(key=lambda r: (r["t_open"], r["side"]))
    return rows


def open_book(res: dict) -> dict:
    """Positions open at the end of a run: {'L': [(lvl, open_price)], 'S': [...]}."""
    return {"L": [(int(o.lvl), float(o.open_price)) for o in res["long"].orders],
            "S": [(int(o.lvl), float(o.open_price)) for o in res["short"].orders]}


def rows_identical(a: list, b: list, tol: float = 1e-6) -> tuple:
    """(identical?, index of the first difference or None) of two cycle lists: same count, side, open/close time, levels, closed, profit."""
    if len(a) != len(b):
        return False, min(len(a), len(b))
    for i, (x, y) in enumerate(zip(a, b)):
        same = (x["side"] == y["side"] and x["levels"] == y["levels"] and x["closed"] == y["closed"]
                and abs(x["t_open"] - y["t_open"]) < 1e-9 and abs(x["profit"] - y["profit"]) < tol
                and ((np.isnan(x["t_close"]) and np.isnan(y["t_close"])) or abs(x["t_close"] - y["t_close"]) < 1e-9))
        if not same:
            return False, i
    return True, None


def split_at(df, cut):
    """A tick frame cut at `cut` (np.datetime64): ticks before it and ticks from it on, both re-indexed."""
    m = (df["time"].values < cut)
    return df[m].reset_index(drop=True), df[~m].reset_index(drop=True)


# ----------------------------------------------------------------------------------------------------------------
# the live side
# ----------------------------------------------------------------------------------------------------------------

def live_side(cfg: dict, broker: str = BROKER, root: str = ROOT) -> dict:
    """The live bot's fills (the exported fills.jsonl merged with its own WAL, which is current) and manual closures -> baskets in
    server-clock hours.  `baskets` rows: side, t_open, t_close (nan while open), n_opens, depth, manual."""
    rows = [r for r in T5.read_fills(broker, root) if r.get("magic") == cfg["magic"]]
    n_file = len(rows)
    rows = T5.merge_rows(rows, T5.wal_rows(cfg["state_dir"]))
    inj = T5.journal_injections(cfg["state_dir"])
    res = T5.baskets_from_fills(rows, inj)
    hrs = T5.utc_epoch_to_server_hours
    baskets = [{"side": x["side"], "t_open": hrs(x["t_open"]), "t_close": hrs(x["t_close"]) if x["t_close"] is not None else float("nan"),
                "n_opens": int(x["n_opens"]), "depth": int(x["depth"]), "manual": bool(x["manual"])} for x in res["baskets"]]
    baskets.sort(key=lambda b: (b["t_open"], b["side"]))
    return {"baskets": baskets, "open_h": [hrs(t) for t in res["open_ts"]], "opens": res["opens"], "closes": res["closes"],
            "injected": res["injected"], "open_now": res["open_now"], "n_rows": len(rows), "n_file": n_file, "injections": inj,
            "heartbeat": T5.heartbeat_open(cfg["state_dir"])}


# ----------------------------------------------------------------------------------------------------------------
# the comparison
# ----------------------------------------------------------------------------------------------------------------

def match_side(live: list, twin: list, tol_h: float) -> tuple:
    """Two time-ordered lists of cycles of ONE side (dicts with t_open) -> (pairs, live_only, twin_only): a two-pointer walk, a pair
    when the first positions open within tol_h hours, otherwise the earlier cycle is the unmatched one."""
    i = j = 0
    pairs, lo, to = [], [], []
    while i < len(live) and j < len(twin):
        d = live[i]["t_open"] - twin[j]["t_open"]
        if abs(d) <= tol_h:
            pairs.append((live[i], twin[j]))
            i += 1
            j += 1
        elif d < 0:
            lo.append(live[i])
            i += 1
        else:
            to.append(twin[j])
            j += 1
    lo.extend(live[i:])
    to.extend(twin[j:])
    return pairs, lo, to


def estimate_shift(live: list, twin: list, wide_s: float = 10.0) -> tuple:
    """The lag of the live fills behind the tape clock, seconds: the MEDIAN of (live - twin) first-position times over the pairs found with a
    wide window.  The tape carries the broker's server time, the fills the machine's clock (ahead of the server by a few seconds) plus the
    execution latency; both are constant for a week, so one number corrects the whole comparison.  -> (seconds, pairs)."""
    diffs = []
    for side in ("L", "S"):
        p, _, _ = match_side([b for b in live if b["side"] == side], [c for c in twin if c["side"] == side], wide_s / 3600.0)
        diffs.extend((a["t_open"] - b["t_open"]) * 3600.0 for a, b in p)
    return (float(np.median(diffs)), len(diffs)) if diffs else (0.0, 0)


def shift_live(lv: dict, shift_h: float) -> dict:
    """The live baskets and opening times moved back by the lag (onto the tape clock)."""
    return dict(lv, baskets=[dict(b, t_open=b["t_open"] - shift_h, t_close=b["t_close"] - shift_h) for b in lv["baskets"]],
                open_h=[h - shift_h for h in lv["open_h"]])


def depth_alignment(a: list, b: list) -> list:
    """Order-preserving alignment of two depth sequences: the common PREFIX pairs one to one (so an extra cycle later never shifts the early
    pairs), the remainders go through difflib's matching blocks (no junk heuristic).  -> [(i, j)] of the cycles that agree in depth, in order."""
    import difflib
    k = 0
    while k < min(len(a), len(b)) and a[k] == b[k]:
        k += 1
    pairs = [(i, i) for i in range(k)]
    for i, j, n in difflib.SequenceMatcher(None, a[k:], b[k:], autojunk=False).get_matching_blocks():
        pairs.extend((k + i + m, k + j + m) for m in range(n))
    return pairs


def _q(v: list, p: float) -> float:
    return float(np.percentile(v, p)) if v else float("nan")


def agree(live: list, twin: list) -> dict:
    """The live baskets against the twin cycles of ONE segment, cycle by cycle in ORDER and DEPTH (positions per cycle), each side apart: the same
    decisions give the same sequence of depths whatever the clock says.  Per side: the counts, the aligned (agreeing) cycles, the common prefix and
    the first differing cycle.  Over the aligned pairs, the lag of the live opening and closing behind the twin's (seconds, plus = live later):
    execution at real prices moves a take-profit, so timing drifts while the decisions stay the same."""
    sides, pairs = {}, []
    for side in ("L", "S"):
        lv = sorted([b for b in live if b["side"] == side], key=lambda b: b["t_open"])
        tw = sorted([c for c in twin if c["side"] == side], key=lambda c: c["t_open"])
        ld, td = [b["n_opens"] for b in lv], [c["levels"] for c in tw]
        al = depth_alignment(ld, td)
        prefix = 0
        while prefix < min(len(ld), len(td)) and ld[prefix] == td[prefix]:
            prefix += 1
        fork = None
        if prefix < max(len(ld), len(td)):
            fork = {"side": side, "index": prefix, "live": lv[prefix] if prefix < len(lv) else None, "twin": tw[prefix] if prefix < len(tw) else None}
        sides[side] = {"n_live": len(lv), "n_twin": len(tw), "aligned": len(al), "prefix": prefix, "fork": fork}
        pairs.extend((side, lv[i], tw[j]) for i, j in al)
    n_live = sum(v["n_live"] for v in sides.values())
    n_twin = sum(v["n_twin"] for v in sides.values())
    aligned = sum(v["aligned"] for v in sides.values())
    forks = sorted([v["fork"] for v in sides.values() if v["fork"]], key=lambda f: (f["live"] or f["twin"])["t_open"])
    pairs.sort(key=lambda p: p[2]["t_open"])
    open_off = [(a["t_open"] - b["t_open"]) * 3600.0 for _, a, b in pairs]
    close_off = [(a["t_close"] - b["t_close"]) * 3600.0 for _, a, b in pairs if np.isfinite(a["t_close"]) and np.isfinite(b["t_close"]) and not a["manual"]]
    return {"sides": sides, "n_live": n_live, "n_twin": n_twin, "aligned": aligned, "agree": aligned / float(max(n_live, n_twin, 1)),
            "fork": forks[0] if forks else None, "live_opens": int(sum(b["n_opens"] for b in live)), "twin_opens": int(sum(c["levels"] for c in twin)),
            "open_lag": {"first": open_off[0] if open_off else float("nan"), "median": _q(open_off, 50), "last": open_off[-1] if open_off else float("nan"),
                         "p90abs": _q([abs(x) for x in open_off], 90)},
            "close_lag": {"median": _q(close_off, 50), "p90abs": _q([abs(x) for x in close_off], 90), "n": len(close_off)}}


def preliminary_shift(df, inp: dict, live_baskets: list, n_ticks: int = 150000) -> tuple:
    """The lag of the live fills behind the tape clock from the FIRST ticks alone (the vectorised engine, a second): needed BEFORE the tape is cut,
    because the cut is a moment of the machine's clock (alerts.log) and the segments are cut on the tape's.  -> (seconds, pairs)."""
    part = df.iloc[:n_ticks].reset_index(drop=True)
    rows = cycle_rows(run_fast(part, inp))
    a, b = hours_of(part["time"].iloc[0]), hours_of(part["time"].iloc[-1])
    return estimate_shift([x for x in live_baskets if a - 30.0 / 3600.0 <= x["t_open"] < b], rows)


def depth_shares(depths: list) -> tuple:
    """(share of cycles with >= DEEP positions, histogram {1, 2, 3-4, 5+})."""
    n = len(depths)
    if n == 0:
        return float("nan"), {"1": 0, "2": 0, "3-4": 0, "5+": 0}
    h = {"1": sum(d == 1 for d in depths), "2": sum(d == 2 for d in depths), "3-4": sum(3 <= d <= 4 for d in depths), "5+": sum(d >= 5 for d in depths)}
    return sum(d >= DEEP for d in depths) / n, h


def life_stats(live: list, twin: list) -> dict:
    """How long the SAME cycles live: the live baskets and the twin cycles of one segment, aligned by order and depth per side, and only the COMMON PREFIX of each side
    (the cycles before the first depth difference - the same market event by construction; after a fork the alignment may pair unrelated cycles).  Closed cycles only, a cycle
    the operator closed by hand has no close time.  -> {side: {pairs, live_mean, twin_mean, ratio, live_median, twin_median, diff_h}} in hours."""
    out = {}
    for side in ("L", "S"):
        lv = sorted([b for b in live if b["side"] == side], key=lambda b: b["t_open"])
        tw = sorted([c for c in twin if c["side"] == side], key=lambda c: c["t_open"])
        k = 0
        while k < min(len(lv), len(tw)) and lv[k]["n_opens"] == tw[k]["levels"]:
            k += 1
        pairs = [(lv[i], tw[i]) for i in range(k) if not lv[i]["manual"] and np.isfinite(lv[i]["t_close"]) and np.isfinite(tw[i]["t_close"])]
        if not pairs:
            out[side] = {"pairs": 0}
            continue
        ll = np.array([a["t_close"] - a["t_open"] for a, b in pairs])
        tl = np.array([b["t_close"] - b["t_open"] for a, b in pairs])
        out[side] = {"pairs": len(pairs), "live_mean": float(ll.mean()), "twin_mean": float(tl.mean()), "ratio": float(ll.sum() / tl.sum()) if tl.sum() > 0 else float("nan"),
                     "live_median": float(np.median(ll)), "twin_median": float(np.median(tl)), "diff_h": float(ll.sum() - tl.sum())}
    return out


def count_link_waits(path: str, local_from: dt.datetime, local_to: dt.datetime) -> int:
    """How many times the bot logged 'trade server link down (WAIT)' in [local_from, local_to) of the machine clock: in such a window it steps no ticks and its decisions come late."""
    pat = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \[\w+\] (.*)$")
    n = 0
    try:
        with io.open(path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                m = pat.match(ln.rstrip("\n"))
                if m and "link down (WAIT)" in m.group(2) and local_from <= dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S") < local_to:
                    n += 1
    except OSError:
        pass
    return n


def alerts_near(path: str, local: dt.datetime, before_s: float = 120.0, after_s: float = 120.0, limit: int = 14) -> list:
    """Lines of the bot's alerts.log (machine clock) within the window around a moment: what the bot said when the twin forked."""
    out = []
    pat = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) (.*)$")
    try:
        with io.open(path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                m = pat.match(ln.rstrip("\n"))
                if not m:
                    continue
                t = dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
                if -after_s <= (local - t).total_seconds() <= before_s:
                    out.append(ln.rstrip("\n")[:200])
                    if len(out) >= limit:
                        break
    except OSError:
        pass
    return out


# ----------------------------------------------------------------------------------------------------------------
# the mini-run
# ----------------------------------------------------------------------------------------------------------------

def mini_run(max_ticks: int | None = None, log=print, broker: str = BROKER, pair: str = "EURCAD") -> dict:
    """The whole mini-run.  Order matters: the live fills carry the machine's clock and the tape the server's, so the lag between them is
    estimated FIRST (the first ticks, the vectorised engine), the live times are moved onto the tape clock, and only then the tape is cut at the
    manual closure (a moment of the machine's clock) and the twin is run on both parts (plain, and fast for the identity check).
    `max_ticks` shortens the tape for a smoke test (the live part is then cut to the same window)."""
    from scripts.tape_files import load_state as tape_load_state            # T-570: the tape is a LIST of files (finished days + ticks.bin)
    cfg = load_family(family_path(broker, pair))
    inp = engine_inputs(cfg)
    t0 = time.time()
    df, _ = tape_load_state(cfg["state_dir"], allow_seams=False)
    if max_ticks:
        df = df.iloc[:max_ticks].reset_index(drop=True)
    n_ticks = len(df)
    first_h, last_h = hours_of(df["time"].iloc[0]), hours_of(df["time"].iloc[-1])
    lv = live_side(cfg, broker)
    shift_s, n_sh = preliminary_shift(df, inp, lv["baskets"])
    shift_h = shift_s / 3600.0
    lv = shift_live(lv, shift_h)                       # from here on the live times are on the tape clock
    cut_local = detect_manual_cut(os.path.join(cfg["state_dir"], "alerts.log")) or MANUAL_CUT_LOCAL
    cut_h = T5.local_to_server_hours(cut_local) - shift_h
    cut = np.datetime64(int(round(cut_h * 3.6e9)), "us")
    A, B = split_at(df, cut)
    log("tape %d ticks %s .. %s; lag of the fills %.2f s (%d pairs); cut %s: A %d ticks, B %d ticks (%.0f s)" % (
        n_ticks, fmt_h(first_h), fmt_h(last_h), shift_s, n_sh, fmt_h(cut_h), len(A), len(B), time.time() - t0))
    out = {"stamp": dt.datetime.now().strftime("%d.%m.%Y %H:%M"), "cfg": {k: cfg[k] for k in ("symbol", "magic", "state_dir", "leverage")},
           "who": {"broker": broker, "pair": pair.upper(), "state_dir": cfg["state_dir"], "family": os.path.basename(family_path(broker, pair)), "cut_local": cut_local.strftime("%d.%m %H:%M:%S")},
           "inputs": {"buy_step": getattr(inp["s_buy"], "grid_step", None), "buy_take": getattr(inp["s_buy"], "take_proffit", None),
                      "sell_step": getattr(inp["s_sell"], "grid_step", None), "sell_take": getattr(inp["s_sell"], "take_proffit", None),
                      "lot": getattr(inp["s_buy"], "lots", None), "pip": inp["pip"]},
           "tape": {"ticks": n_ticks, "first_h": first_h, "last_h": last_h, "cut_h": cut_h, "ticks_a": len(A), "ticks_b": len(B)}, "seg": {}}
    twin_rows = {}
    for name, part in (("A", A), ("B", B)):
        if len(part) < 100:
            continue
        t1 = time.time()
        res = run_plain(part, inp)
        sec_plain = time.time() - t1
        rows = cycle_rows(res)
        t1 = time.time()
        fres = run_fast(part, inp)
        sec_fast = time.time() - t1
        same, where = rows_identical(rows, cycle_rows(fres))
        book, fbook = open_book(res), open_book(fres)
        log("segment %s: plain %.0f s, fast %.0f s, cycles %d, identical %s, book L%d/S%d" % (name, sec_plain, sec_fast, len(rows), same, len(book["L"]), len(book["S"])))
        twin_rows[name] = rows
        out["seg"][name] = {"sec_plain": sec_plain, "sec_fast": sec_fast, "cycles": len(rows), "identical": same, "first_diff": where,
                            "book": {k: v for k, v in book.items()}, "book_fast_same": book == fbook,
                            "t_first": hours_of(part["time"].iloc[0]), "t_last": hours_of(part["time"].iloc[-1])}
    out["shift"] = {"seconds": shift_s, "pairs": n_sh}
    out["live"] = {k: lv[k] for k in ("opens", "closes", "injected", "open_now", "n_rows", "n_file", "heartbeat")}
    out["live"]["injections"] = [{"is_buy": x.get("is_buy"), "reason": x.get("reason")} for x in lv["injections"]]
    out["live"]["n_baskets"] = len(lv["baskets"])
    margin = 30.0 / 3600.0
    alerts = os.path.join(cfg["state_dir"], "alerts.log")

    def near(fork):
        if not fork:
            return []
        anchor = fork["live"] or fork["twin"]
        return alerts_near(alerts, server_hours_to_local(anchor["t_open"] + shift_h))

    if "A" in twin_rows:
        a_end = min(cut_h, last_h + margin)                  # a shortened tape (--ticks) ends before the cut: the live part is cut to the same window
        lva = [b for b in lv["baskets"] if first_h - margin <= b["t_open"] < a_end]
        sa = agree(lva, twin_rows["A"])
        sa["live_opens_in"] = int(sum(1 for h in lv["open_h"] if first_h - margin <= h < a_end))
        sa["fork_alerts"] = near(sa["fork"])
        out["seg"]["A"]["cmp"] = sa
        inj = [x for x in lv["injections"] if x.get("reason") == "manual"]
        out["seg"]["A"]["manual_book"] = {"L": sum(1 for x in inj if x.get("is_buy")), "S": sum(1 for x in inj if not x.get("is_buy"))}
        out["seg"]["A"]["deep_live"] = depth_shares([b["n_opens"] for b in lva])
        out["seg"]["A"]["deep_twin"] = depth_shares([r["levels"] for r in twin_rows["A"]])
    if "B" in twin_rows:
        lvb = [b for b in lv["baskets"] if cut_h <= b["t_open"] <= last_h + margin]
        sb = agree(lvb, twin_rows["B"])
        sb["live_opens_in"] = int(sum(1 for h in lv["open_h"] if cut_h <= h <= last_h + margin))
        sb["fork_alerts"] = near(sb["fork"])
        out["seg"]["B"]["cmp"] = sb
        out["seg"]["B"]["days"] = (last_h - cut_h) / 24.0
        out["seg"]["B"]["deep_live"] = depth_shares([b["n_opens"] for b in lvb])
        out["seg"]["B"]["deep_twin"] = depth_shares([r["levels"] for r in twin_rows["B"]])
    out["tape"]["days_a"] = (cut_h - first_h) / 24.0
    out["wall_s"] = time.time() - t0
    return out


def judge(R: dict) -> list:
    """predict_1005d (c) and what the mini-run can say, by numbers."""
    L = []
    seg = R["seg"]
    la = seg.get("A", {}).get("cmp", {})
    lb = seg.get("B", {}).get("cmp", {})
    live_n = la.get("live_opens_in", 0) + lb.get("live_opens_in", 0)
    twin_n = la.get("twin_opens", 0) + lb.get("twin_opens", 0)
    if live_n:
        r = twin_n / float(live_n)
        ok = abs(r - 1.0) <= OPENS_BAND
        L.append("(в) открытий на ленте: двойник %d против живых %d, отношение %.2f -> %s (предсказание: в пределах +-%d%%)" % (
            twin_n, live_n, r, "ПОПАЛ" if ok else "МИМО", int(OPENS_BAND * 100)))
    for name, c in (("A", la), ("B", lb)):
        if c:
            L.append("    отрезок %s: по порядку и глубине совпало %d циклов из %d живых и %d двойника (%.0f%%)" % (name, c["aligned"], c["n_live"], c["n_twin"], 100.0 * c["agree"]))
    return L


def durations_run(log=print, broker: str = BROKER, pair: str = "EURCAD") -> dict:
    """The same preparation as the mini-run (tape, lag of the fills, cut at the manual closure) with the vectorised engine only (seconds): the life of the cycles that agree in
    order and depth, and the number of link-down windows of the bot in each segment."""
    from scripts.tape_files import load_state as tape_load_state            # T-570: the tape is a LIST of files (finished days + ticks.bin)
    cfg = load_family(family_path(broker, pair))
    inp = engine_inputs(cfg)
    df, _ = tape_load_state(cfg["state_dir"], allow_seams=False)
    first_h, last_h = hours_of(df["time"].iloc[0]), hours_of(df["time"].iloc[-1])
    lv = live_side(cfg, broker)
    shift_s, n_sh = preliminary_shift(df, inp, lv["baskets"])
    shift_h = shift_s / 3600.0
    lv = shift_live(lv, shift_h)
    cut_local = detect_manual_cut(os.path.join(cfg["state_dir"], "alerts.log")) or MANUAL_CUT_LOCAL
    cut_h = T5.local_to_server_hours(cut_local) - shift_h
    A, B = split_at(df, np.datetime64(int(round(cut_h * 3.6e9)), "us"))
    alerts = os.path.join(cfg["state_dir"], "alerts.log")
    out = {"stamp": dt.datetime.now().strftime("%d.%m.%Y %H:%M"), "tape": {"ticks": len(df), "first_h": first_h, "last_h": last_h, "cut_h": cut_h}, "shift": {"seconds": shift_s, "pairs": n_sh},
           "who": {"broker": broker, "pair": pair.upper(), "state_dir": cfg["state_dir"], "family": os.path.basename(family_path(broker, pair))},
           "seg": {}}
    margin = 30.0 / 3600.0
    for name, part, t0, t1 in (("A", A, first_h - margin, cut_h), ("B", B, cut_h, last_h + margin)):
        rows = cycle_rows(run_fast(part, inp))
        live = [b for b in lv["baskets"] if t0 <= b["t_open"] < t1]
        a, b = server_hours_to_local(max(t0, first_h) + shift_h), server_hours_to_local(min(t1, last_h) + shift_h)
        out["seg"][name] = {"life": life_stats(live, rows), "waits": count_link_waits(alerts, a, b), "days": (min(t1, last_h) - max(t0, first_h)) / 24.0, "cycles": (len(live), len(rows))}
        log("segment %s: %s, link-down windows %d" % (name, {k: v.get("pairs") for k, v in out["seg"][name]["life"].items()}, out["seg"][name]["waits"]))
    return out


def durations_render(R: dict) -> str:
    from provenance import stamp
    w = _who(R)
    L = ["T-556: СКОЛЬКО ЖИВУТ ОДНИ И ТЕ ЖЕ ЦИКЛЫ У ЖИВОГО БОТА И У ЕГО ДВОЙНИКА (И СКОЛЬКО ОКОН ПОТЕРИ СВЯЗИ У БОТА)",
         stamp(profile="A0: двойник без издержек и задержки; сделки живого бота - факт брокера", units={"тиков ленты": R["tape"]["ticks"]},
               window="живая лента %s %s %s .. %s (серверные часы - по часам машины оператора)" % (w["broker"], w["pair"], fmt_h(R["tape"]["first_h"]), fmt_h(R["tape"]["last_h"])),
               source="%s (ticks.bin, wal.jsonl, journal.jsonl, alerts.log), data/live_fills/%s, C:/MT5Live/%s" % (w["state_dir"], w["broker"], w["family"])),
         "сформирован %s скриптом scripts/t556_static_twin.py --durations (только чтение; дополнение к docs/reports/T556_twin_mini.txt)" % R["stamp"], "",
         "ВОПРОС. В мини-прогоне порядок и глубина циклов живого бота и двойника совпали, а время открытия совпавших циклов расходится на минуты. Это скольжение тейк-профита (тот же цикл живёт дольше) или сдвиг "
         "всей временной оси (те же циклы живут столько же, но начинаются позже)? Берутся только совпавшие по порядку и глубине закрытые циклы до первого расхождения по глубине (одно и то же событие рынка), "
         "вручную закрытый цикл не берётся.", ""]
    for name, title in (("A", "ОТРЕЗОК A (8 суток до ручного закрытия, без перезапусков)"), ("B", "ОТРЕЗОК B (21 сутки после десяти перезапусков; только общее начало каждой стороны)")):
        s = R["seg"][name]
        L.append("%s: циклов живых %d, двойника %d; окон потери связи бота ('trade server link down (WAIT)') %d (%.1f в сутки)" % (title, s["cycles"][0], s["cycles"][1], s["waits"], s["waits"] / s["days"] if s["days"] else float("nan")))
        for side, label in (("L", "long"), ("S", "short")):
            v = s["life"][side]
            if not v["pairs"]:
                L.append("   %s: совпавших закрытых циклов нет" % label)
                continue
            L.append("   %s: пар %d; жизнь цикла в среднем живой %.2f ч, двойник %.2f ч (отношение %.3f, разница в сумме %+.1f ч); медиана живой %.2f ч, двойник %.2f ч" % (
                label, v["pairs"], v["live_mean"], v["twin_mean"], v["ratio"], v["diff_h"], v["live_median"], v["twin_median"]))
        L.append("")
    L.append("ПРОЧТЕНИЕ. Если отношение близко к 1.000, тот же цикл у живого бота живёт столько же, сколько у двойника: тейк-профит достигается тем же образом, и сдвиг времени открытия копится из другого места - "
             "из окон потери связи бота, в которые он не обрабатывает тики и откладывает решения (каждое окно сдвигает всю дальнейшую ось на свою длину). Если отношение заметно выше 1, живые циклы тянутся дольше "
             "(скольжение на закрытии).")
    L.append("ГРАНИЦА. Одна пара, один брокер, одна неделя без перезапусков; число окон взято из журнала бота (строки 'link down (WAIT)'), их длительности не суммируются здесь.")
    return "\n".join(L).rstrip("\n") + "\n"


# ----------------------------------------------------------------------------------------------------------------
# the four-year twin on our tape
# ----------------------------------------------------------------------------------------------------------------

def family_path(broker: str, pair: str, live_root: str = LIVE_ROOT) -> str:
    return os.path.join(live_root, "live_family_%s_%s.json" % (broker, pair.lower()))


def load_doc(path: str, root: str = ROOT) -> dict | None:
    """A run document (a card or a study card, gzip or plain JSON); None when the file is missing or is not JSON."""
    p = path if os.path.isabs(path) else os.path.join(root, path)
    try:
        with (gzip.open if p.endswith(".gz") else io.open)(p, "rt", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def tape_of(doc: dict | None) -> dict | None:
    """The tape a run document was computed on: tick count, checksum and the window the tape covered, plus the NOMINAL period under `period` (None when it is not written down).  A study
    document (the twin's too) keeps the tape in `payload`; a CARD in its long test runs (`_tick_count`, `tick_cache_sha256`, `warnings.date_from/date_to` of the run with the most ticks).
    The card's `period` is only the NOMINAL window: the EURCAD and EURUSD cards say 2026-07-15 and ran on a tape that ends on 2026-07-28 (132 207 688 ticks, 131 097 312 inside the nominal window)."""
    if not isinstance(doc, dict):
        return None
    pay = doc.get("payload")
    if isinstance(pay, dict) and pay.get("tick_count"):
        return {"ticks": int(pay["tick_count"]), "sha": pay.get("tick_cache_sha256"), "date_from": pay.get("date_from"), "date_to": pay.get("date_to"), "period": doc.get("window")}
    best = None
    for r in doc.get("test_runs", []):
        if not isinstance(r, dict) or not r.get("_tick_count"):
            continue
        w = r.get("warnings") or {}
        if best is None or int(r["_tick_count"]) > best["ticks"]:
            best = {"ticks": int(r["_tick_count"]), "sha": r.get("tick_cache_sha256"), "date_from": w.get("date_from"), "date_to": w.get("date_to"), "period": r.get("period")}
    return best


def tapes_equal(a: dict | None, b: dict | None) -> bool | None:
    """Whether two run documents were computed on the same tape: the tick counts equal and, where both carry a checksum, the checksums equal too; None when either tape is unknown."""
    if not a or not b or not a.get("ticks") or not b.get("ticks"):
        return None
    if a["ticks"] != b["ticks"]:
        return False
    if a.get("sha") and b.get("sha"):
        return a["sha"] == b["sha"]
    return True


def tape_text(t: dict | None) -> str:
    """A tape in words: the tick count and the first 12 characters of the checksum."""
    if not t or not t.get("ticks"):
        return "не прочитана"
    return "%d тиков (%s)" % (t["ticks"], "контрольная сумма %s" % t["sha"][:12] if t.get("sha") else "контрольной суммы нет")


def tape_refusal(pair: str, tape: dict, ct: dict | None, other_tape: bool) -> str | None:
    """Why a twin may NOT run on `tape` against the card whose tape is `ct`: None when it is the card's own tape, or when the operator allowed another one (`--other-tape`; the
    difference is then written into the document)."""
    if other_tape or tapes_equal(tape, ct):
        return None
    if ct is None or not ct.get("ticks"):
        return "ОТКАЗ: у карточки %s нет ленты (_tick_count, контрольная сумма): двойник нечем сверить; окно, заданное вручную, разрешает только --other-tape" % pair
    return ("ОТКАЗ: лента двойника %s не равна ленте карточки: двойник %s, карточка %s, разница %+d тиков; двойник на другой ленте смешал бы ленту и расписание. "
            "Окно по умолчанию берётся из карточки (%s .. %s); --other-tape разрешает другую ленту, и расхождение тогда пишется в документ" % (
                pair, tape_text(tape), tape_text(ct), tape["ticks"] - ct["ticks"], str(ct.get("date_from"))[:10], str(ct.get("date_to"))[:10]))


def pick_tape(pair: str, card_path: str, window: tuple | None, other_tape: bool, loader, checksum, root: str = ROOT) -> tuple:
    """The tape a twin runs on: the window is the CARD's own (read from its long run) unless one is given, the tape is loaded through `loader(pair, from, to)` and its checksum asked
    of `checksum(pair, from, to)`, and the pair must equal the card's tape (tick count and checksum) or this raises SystemExit with the numbers (`other_tape` lets another one through).
    Returns (ticks, tape, card_tape, equal); `equal` is None when the card has no tape written down."""
    ct = tape_of(load_doc(card_path, root))
    if window is None:
        if ct is None or not (ct.get("date_from") and ct.get("date_to")):
            raise SystemExit("ОТКАЗ: у карточки %s нет ленты (окно, _tick_count, контрольная сумма): задайте --from и --to вместе с --other-tape" % card_path)
        window = (dt.datetime.fromisoformat(ct["date_from"]), dt.datetime.fromisoformat(ct["date_to"]))
    ticks = loader(pair.upper(), window[0], window[1])
    tape = {"ticks": len(ticks), "sha": checksum(pair.upper(), window[0], window[1]), "date_from": window[0].isoformat(), "date_to": window[1].isoformat()}
    why = tape_refusal(pair, tape, ct, other_tape)
    if why:
        raise SystemExit(why)
    return ticks, tape, ct, tapes_equal(tape, ct)


def twin_path(pair: str, root: str = ROOT, profile: str = "A0", schedule: str = "off") -> str:
    """The study document of a pair's twin.  One per pair and profile: the twin is the engine on OUR tape with the set's settings, the broker's feed does not enter; the profile A0 lives in
    run_catalog/T556_TWIN_<PAIR>, the CARD profile in run_catalog/T556_TWINC_<PAIR> (the old documents are never overwritten by a card-profile run); the CONTROL of the CARD profile (schedule 'on') is `control.json.gz` next to it."""
    return os.path.join(root, "run_catalog", "%s%s" % (TWIN_DIR[profile], pair.upper()), "twin.json.gz" if schedule == "off" else "control.json.gz")


def us_iso(t) -> str:
    """A time as the card layout writes it: 'YYYY-MM-DDTHH:MM:SS.ffffff' (26 characters, microseconds)."""
    return str(np.datetime64(t, "us"))


def peak_memory_mb() -> float | None:
    try:
        import psutil
        return psutil.Process().memory_info().peak_wset / 1048576.0
    except (ImportError, AttributeError, OSError):
        return None


def cycles_payload(res: dict) -> list:
    """The cycles of a run as study-card rows (direction -1 short / +1 long, levels, open/close time, closed, profit, close reason), in opening order."""
    out = []
    for direction, key in ((-1, "short_cycles"), (1, "long_cycles")):
        for c in res[key]:
            out.append({"direction": direction, "levels": int(c.levels), "open_time": us_iso(c.open_time),
                        "close_time": us_iso(c.close_time) if c.closed else None, "closed": bool(c.closed),
                        "profit": round(float(c.profit), 6), "close_reason": str(c.close_reason)})
    out.sort(key=lambda r: (r["open_time"], r["direction"]))
    return out


def twin_doc(pair: str, window: tuple, family: dict, family_sha: str, tick_count: int, tick_sha: str | None, cycles: list, engine_s: float,
             peak_mb: float | None, stamp: str, card_tape: dict | None = None, tape_equal: bool | None = None, account: dict | None = None,
             gate_denials: dict | None = None, profile: str = "A0", schedule: str | None = None) -> dict:
    """The study document of one twin run: a study card (`study`, `key`, `symbol`, `window`, `payload.cycles`) plus what makes it reproducible."""
    return {"study": "t556_static_twin", "key": "twin_%s" % pair.upper(), "symbol": pair.upper(), "window": [window[0].strftime("%Y-%m-%d"), window[1].strftime("%Y-%m-%d")],
            "payload": {"symbol": pair.upper(), "date_from": window[0].isoformat(), "date_to": window[1].isoformat(), "tick_count": int(tick_count),
                        "tick_cache_sha256": tick_sha, "engine_seconds": round(engine_s, 1), "peak_memory_mb": None if peak_mb is None else round(peak_mb, 1),
                        "cycles": cycles},
            "twin": {"family_file": family.get("_file"), "family_sha256": family_sha, "magic": family.get("magic"), "profile": profile, "account": account, "gate_denials": gate_denials,
                     "costs": "none (A0): no swap, no commission, no pad, delay 0" if profile == "A0" else "card flags: swap %s, commission %s, no pad, delay 0" % (
                         "on" if (account or {}).get("swap") else "off", "on" if (account or {}).get("commission") else "off"),
                     "landing_lifted": bool(family.get("_landing_lifted")), "card": (family.get("card") or {}).get("path"), "card_diff": family.get("_card_diff"),
                     "card_tape": None if card_tape is None else dict(card_tape, equal=tape_equal),
                     "engine": ("VectorizedTickGridEngine + run_interleaved_fast, one shared GateTimers, collect_float_curve False" if profile == "A0" else
                                "supervisor_worker.run_one_trial (the card's own %s path), schedule %s: use_adx_gate %s, static_mode %s" % (
                                    "interleaved" if (account or {}).get("interleaved") else "single", schedule, "False" if schedule == "off" else "as the card has it", "True" if schedule == "off" else "False")),
                     "schedule": schedule, "made": stamp,
                     "script": "scripts/t556_static_twin.py --run --pair %s%s%s" % (pair.upper(), "" if profile == "A0" else " --profile " + profile, " --schedule on" if schedule == "on" else "")}}


def write_doc(path: str, doc: dict) -> None:
    """A gzip JSON written whole: a temporary file next to it and os.replace (a reader never sees half a file)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def run_card_twin(pair: str, broker: str = BROKER, out: str | None = None, log=print, other_tape: bool = False, check_only: bool = False, schedule: str = "off", runner=None) -> dict:
    """The CARD profile: the twin is the card's OWN pipeline (`supervisor_worker.run_one_trial` with the card's worker_flags: its deposit, stop-out check, swap, commission and grace tail) repeated with the
    schedule SWITCHED OFF (`use_adx_gate` False, `static_mode` True), so the only difference to the card is the schedule - not the account, not the costs, not the engine path.  With `schedule` 'on' it is
    the CONTROL: the card's config as it is, and the run must give the card's cycles one for one, which is the proof that the route is faithful (the verdict goes into the document).  The window is the card's
    nominal period; the tape the run used must equal the card's (tick count and checksum) or the run is refused (`other_tape` lets another one through).  `check_only` reads the card and stops."""
    t0 = time.time()
    fam = family_path(broker, pair)
    cfg = load_family(fam)
    cfg["_file"] = fam
    with io.open(fam, "rb") as f:
        fam_sha = hashlib.sha256(f.read()).hexdigest()
    inp = engine_inputs(cfg, lift_landing=True)
    diff = card_check(cfg, inp)
    if diff["buy"] or diff["sell"]:
        raise SystemExit("ОТКАЗ: набор двойника не равен статичным настройкам карточки %s: buy %s, sell %s" % (cfg["card"]["path"], diff["buy"], diff["sell"]))
    cfg["_card_diff"] = diff
    cfg["_landing_lifted"] = inp["landing_lifted"]
    card_doc = load_doc(cfg["card"]["path"])
    ref_doc = flags_document(card_doc, pair)
    if card_doc is None or ref_doc is None:
        raise SystemExit("ОТКАЗ: у карточки %s нет worker_flags с --reference-deposit и нет запасного документа полного окна: прогон карточки нечем повторить" % cfg["card"]["path"])
    ct = tape_of(ref_doc)
    if ct is None or not ct.get("period") or not (ct.get("date_from") and ct.get("date_to")):
        raise SystemExit("ОТКАЗ: у документа полного окна карточки %s нет периода и ленты: профиль CARD нечем задать" % cfg["card"]["path"])
    window = (dt.datetime.fromisoformat(ct["period"][0]), dt.datetime.fromisoformat(ct["period"][1]))
    kw = card_trial_kwargs(ref_doc)
    log("%s [CARD, schedule %s]: the card's own pipeline over %s .. %s, tape of the card %s, flags %s" % (pair, schedule, window[0].date(), window[1].date(), tape_text(ct), kw))
    if check_only:
        return {"pair": pair, "profile": "CARD", "schedule": schedule, "window": [window[0].isoformat(), window[1].isoformat()], "kwargs": kw, "path": None}
    res = run_trial(card_doc, pair, window, schedule, runner, flags_doc=ref_doc)
    secs = time.time() - t0
    tape = {"ticks": int(res["tick_count"]), "sha": res.get("tick_cache_sha256"), "date_from": ct["date_from"], "date_to": ct["date_to"]}
    why = tape_refusal(pair, tape, ct, other_tape)
    if why:
        raise SystemExit(why)
    equal = tapes_equal(tape, ct)
    cycles = cycles_from_trial(res)
    doc = twin_doc(pair, (dt.datetime.fromisoformat(ct["date_from"]), dt.datetime.fromisoformat(ct["date_to"])), cfg, fam_sha, tape["ticks"], tape["sha"], cycles,
                   float(res.get("engine_seconds") or secs), res.get("peak_memory_mb"), dt.datetime.now().strftime("%d.%m.%Y %H:%M"), card_tape=ct, tape_equal=equal,
                   account=card_account(ref_doc), gate_denials=None, profile="CARD", schedule=schedule)
    path = out or twin_path(pair, profile="CARD", schedule=schedule)
    write_doc(path, doc)
    if schedule == "on":
        ref = T5.card_reference(cfg["card"]["path"], pair)
        rec = control_record(cycles_compare(T5.card_cycles(path), ref), ref.get("source"))
        doc["twin"]["control"] = rec
        write_doc(path, doc)
        log("%s CONTROL (the card's own schedule) against %s: %s - %s" % (pair, ref.get("source"), CONTROL_WORDS[rec["verdict"]], rec["text"]))
    opens = sum(c["levels"] for c in cycles)
    days = (dt.datetime.fromisoformat(ct["date_to"]) - dt.datetime.fromisoformat(ct["date_from"])).total_seconds() / 86400.0
    log("%s [CARD, schedule %s]: %d cycles, %d positions (%.2f a day, share of cycles with %d+ positions %.2f), tape equal to the card's: %s, engine %.0f s, peak %s MB -> %s" % (
        pair, schedule, len(cycles), opens, opens / days, DEEP, sum(c["levels"] >= DEEP for c in cycles) / float(max(len(cycles), 1)), {True: "YES", False: "NO (allowed by --other-tape)", None: "UNKNOWN"}[equal],
        float(res.get("engine_seconds") or secs), "?" if res.get("peak_memory_mb") is None else "%.0f" % res["peak_memory_mb"], os.path.relpath(path, ROOT)))
    return {"pair": pair, "profile": "CARD", "schedule": schedule, "cycles": len(cycles), "opens": opens, "ticks": tape["ticks"], "seconds": secs, "path": path, "tape_equal": equal,
            "control": doc["twin"].get("control")}


def card_batch_commands(pairs: list, controls: bool = True) -> list:
    """The commands of the card-profile batch in order: per pair the CONTROL (schedule on: the run must give the card's cycles) and then the TWIN (schedule off)."""
    cmds = []
    for pair in pairs:
        base = [sys.executable, "-u", "-X", "utf8", os.path.join(SCRIPTS, "t556_static_twin.py"), "--run", "--pair", pair.upper(), "--profile", "CARD"]
        if controls:
            cmds.append(base + ["--schedule", "on"])
        cmds.append(base)
    return cmds


def run_card_batch(pairs: list, controls: bool = True, log=print, runner=None) -> int:
    """The card-profile batch, ONE run at a time and each in its own process (the memory of a four-year run goes back to the system); a run that fails stops the batch with its exit code."""
    if runner is None:
        import subprocess
        runner = subprocess.run
    for cmd in card_batch_commands(pairs, controls):
        log("[batch] " + " ".join(cmd[4:]))
        rc = runner(cmd, cwd=ROOT).returncode
        if rc:
            log("[batch] STOPPED: exit %d" % rc)
            return rc
    log("[batch] done: %s" % " ".join(p.upper() for p in pairs))
    return 0


def run_twin(pair: str, broker: str = BROKER, window: tuple | None = None, out: str | None = None, log=print, other_tape: bool = False, check_only: bool = False,
             profile: str = "A0", deposit: float | None = None, schedule: str = "off") -> dict:
    """The four-year static twin of a live set on OUR tick tape (the cached window, no network): the family JSON of the live bot as the bot reads it,
    the vectorised engines, no costs.  The window is the CARD's own (read from its long run) and the loaded tape must equal the card's - tick count and checksum - or the run is
    refused (`other_tape` allows another one and the difference goes into the document).  `check_only` loads the tape, compares it and stops: the mini-run of this path.
    Writes the study document and returns a short summary.  `profile` CARD: the deposit, the stop-out and the cost flags are those of the card's own long run (refused when the card does not
    say them), the document goes to the CARD folder; A0 keeps the engine's own account and no costs."""
    from python_bridge import tick_cache
    require_profile(profile)
    if profile == "CARD":
        if window is not None or deposit is not None:
            raise SystemExit("ОТКАЗ: профиль CARD берёт окно и счёт у карточки: --from, --to и --deposit с ним не совместимы")
        return run_card_twin(pair, broker, out, log, other_tape, check_only, schedule)
    t0 = time.time()
    fam = family_path(broker, pair)
    cfg = load_family(fam)
    cfg["_file"] = fam
    with io.open(fam, "rb") as f:
        fam_sha = hashlib.sha256(f.read()).hexdigest()
    inp = engine_inputs(cfg, lift_landing=True)
    diff = card_check(cfg, inp)
    if diff["buy"] or diff["sell"]:
        raise SystemExit("ОТКАЗ: набор двойника не равен статичным настройкам карточки %s: buy %s, sell %s" % (cfg["card"]["path"], diff["buy"], diff["sell"]))
    cfg["_card_diff"] = diff
    cfg["_landing_lifted"] = inp["landing_lifted"]
    account = with_deposit(None, deposit)
    ticks, tape, ct, equal = pick_tape(pair, cfg["card"]["path"], window, other_tape, lambda p, a, b: tick_cache.load_or_fetch_mmap(p, a, b, require_cache=True), tick_cache.window_checksum)
    n, sha, window = tape["ticks"], tape["sha"], (dt.datetime.fromisoformat(tape["date_from"]), dt.datetime.fromisoformat(tape["date_to"]))
    log("%s: %d ticks %s .. %s, sha %s, set from %s%s, equal to the card's static set (%s); tape equal to the card's: %s (%.0f s to load)" % (
        pair, n, window[0].date(), window[1].date(), (sha or "-")[:12], os.path.basename(fam), " WITH THE LANDING LIFTED" if inp["landing_lifted"] else "",
        os.path.basename(cfg["card"]["path"]), {True: "YES", False: "NO (allowed by --other-tape)", None: "UNKNOWN (allowed by --other-tape)"}[equal], time.time() - t0))
    if check_only:
        return {"pair": pair, "ticks": n, "window": [window[0].isoformat(), window[1].isoformat()], "tape_equal": equal, "path": None}
    t1 = time.time()
    res = run_fast_ticks(ticks, inp, account)
    secs = time.time() - t1
    cycles = cycles_payload(res)
    used = dict(res["account"], **({k: account[k] for k in ("truncate_at_stop_out", "swap", "commission") if k in account} if account else {}))
    doc = twin_doc(pair, window, cfg, fam_sha, n, sha, cycles, secs, peak_memory_mb(), dt.datetime.now().strftime("%d.%m.%Y %H:%M"), card_tape=ct, tape_equal=equal,
                   account=used, gate_denials=gate_counts(res), profile=profile)
    path = out or twin_path(pair, profile=profile)
    write_doc(path, doc)
    opens = sum(c["levels"] for c in cycles)
    days = (window[1] - window[0]).total_seconds() / 86400.0
    log("%s [%s, deposit %.0f, stop-out %s]: %d cycles, %d positions (%.2f a day, share of cycles with %d+ positions %.2f), engine %.0f s, peak %s MB -> %s" % (
        pair, profile, used["deposit"], used["stop_out_level_percent"], len(cycles), opens, opens / days, DEEP, sum(c["levels"] >= DEEP for c in cycles) / float(max(len(cycles), 1)), secs,
        "?" if doc["payload"]["peak_memory_mb"] is None else "%.0f" % doc["payload"]["peak_memory_mb"], os.path.relpath(path, ROOT)))
    return {"pair": pair, "cycles": len(cycles), "opens": opens, "ticks": n, "seconds": secs, "path": path, "peak_mb": doc["payload"]["peak_memory_mb"]}


# ----------------------------------------------------------------------------------------------------------------
# T-555 section 2 again: the live bots against the windows of their STATIC TWIN
# ----------------------------------------------------------------------------------------------------------------

def cycle_stats(cy: dict) -> dict:
    """A cycle list (as card_cycles returns it) in four numbers: cycles, positions a day over the span of the openings, the share of cycles with
    DEEP+ positions, the longest stretch with no position on either side (days)."""
    o = cy["open_h"]
    span = float((np.nanmax(o) - np.nanmin(o)) / 24.0) if cy["n"] else 0.0
    gaps = T5.history_flats(cy)
    return {"cycles": int(cy["n"]), "span_days": span, "opens_per_day": float(np.sum(cy["levels"]) / span) if span > 0 else float("nan"),
            "deep": float(np.mean(cy["levels"] >= DEEP)) if cy["n"] else float("nan"),
            "longest_flat_days": float((gaps[:, 1] - gaps[:, 0]).max() / 24.0) if len(gaps) else 0.0}


def last_tick_time(ticks) -> str | None:
    """The time of the last tick of a loaded tape as 'YYYY-MM-DDTHH:MM:SS'; None when the object has no time column or no ticks."""
    try:
        return str(ticks["time"].values[-1])[:19]
    except (TypeError, IndexError, KeyError, AttributeError):
        return None


def tape_report_rows(pairs: tuple = PAIR_TWINS, broker: str = BROKER, loader=None, checksum=None, live_root: str = LIVE_ROOT, root: str = ROOT) -> list:
    """Per pair of the twin: the card, the NOMINAL period of its long run, the tape that run was computed on (window, ticks, checksum), the ticks inside the nominal window (the rest is the
    tail past the period) and whether the tape loaded on the card's window equals it.  Loads only: nothing is run, nothing is written."""
    if loader is None:
        from python_bridge import tick_cache
        loader, checksum = (lambda p, a, b: tick_cache.load_or_fetch_mmap(p, a, b, require_cache=True)), tick_cache.window_checksum
    rows = []
    for pair in pairs:
        card = load_family(family_path(broker, pair, live_root))["card"]["path"]
        ct = tape_of(load_doc(card, root))
        row = {"pair": pair, "card": card, "card_tape": ct, "equal": None, "refusal": None}
        rows.append(row)
        if ct is None or not ct.get("period") or not (ct.get("date_from") and ct.get("date_to")):
            continue
        try:
            ticks, tape, _, equal = pick_tape(pair, card, None, False, loader, checksum, root)
        except SystemExit as e:
            row["refusal"] = str(e)
            continue
        row.update(tape=tape, equal=equal, last_tick=last_tick_time(ticks))
        row["nominal_ticks"] = len(loader(pair.upper(), dt.datetime.fromisoformat(ct["date_from"]), dt.datetime.fromisoformat(ct["period"][1])))
        row["tail_ticks"] = tape["ticks"] - row["nominal_ticks"]
    return rows


def tape_report_render(rows: list, stamp_text: str | None = None) -> str:
    from provenance import stamp
    prov = stamp(profile="нет движка и нет денег: только чтение карточек живых наборов и ленты кэша тиков", units={"пар": len(rows)},
                 window="ленты карточки против номинального периода карточки", source="run_catalog (карточки живых наборов), кэш тиков python_bridge/tick_cache, C:/MT5Live/live_family_*.json")
    L: list = ["T-556: ЛЕНТА КАРТОЧЕК ЖИВЫХ НАБОРОВ - НОМИНАЛЬНЫЙ ПЕРИОД И ЛЕНТА, НА КОТОРОЙ ПРОГОН СЧИТАЛСЯ", prov,
               "сформирован %s скриптом scripts/t556_static_twin.py --tape-report (только чтение: карточки и кэш тиков)" % (stamp_text or dt.datetime.now().strftime("%d.%m.%Y %H:%M")), ""]
    add = L.append
    add("ВОПРОС. Двойник сравнивается с карточкой только на ОДНОЙ ленте. Поле period карточки - номинальный период; ленту, на которой прогон считался на самом деле, пишет сам прогон")
    add("(число тиков, контрольная сумма, окно ленты). Здесь они рядом, по парам двойника; причина расхождения по коду - FINDINGS T-556.3, владелец задачи T-558.")
    add("")
    for r in rows:
        ct = r["card_tape"]
        add("%s: карточка %s" % (r["pair"], r["card"]))
        if r.get("refusal"):
            add("   лента на окне карточки не загрузилась так же, как у карточки: %s" % r["refusal"])
            continue
        if "tape" not in r:
            add("   у карточки нет ленты в прогоне (число тиков, контрольная сумма, окно) или нет периода: сверить нельзя")
            continue
        nom_to = ct["period"][1]
        add("   период по карточке %s .. %s; лента, на которой она считалась: окно %s .. %s, %d тиков (контрольная сумма %s), последний тик %s" % (
            ct["period"][0], nom_to, str(ct["date_from"])[:10], str(ct["date_to"])[:10], ct["ticks"], (ct.get("sha") or "-")[:12], r.get("last_tick") or "не прочитан"))
        if r["tail_ticks"] > 0:
            days = ((dt.datetime.fromisoformat(r["last_tick"]) - dt.datetime.fromisoformat(nom_to)).total_seconds() / 86400.0) if r.get("last_tick") else float("nan")
            add("   в номинальном окне %d тиков; хвост за концом периода %d тиков (%.1f суток по последнему тику); по коду прогона карточки новые циклы в хвосте не открываются, открытые ведутся до конца ленты" % (
                r["nominal_ticks"], r["tail_ticks"], days))
        else:
            add("   в номинальном окне %d тиков; хвоста нет (лента кончается в пределах периода)" % r["nominal_ticks"])
        add("   лента двойника на окне карточки: %s" % ("РАВНА ленте карточки (число тиков и контрольная сумма)" if r["equal"] else "РАЗНАЯ с лентой карточки: %s" % tape_text(r["tape"])))
    add("")
    add("ГРАНИЦА КОРПУСА. Лента карточки читается из самой карточки: прогон, у которого нет числа тиков или суммы, сверить нельзя (строка об этом); правый край кэша тиков на день прогона в карточке не записан.")
    return "\n".join(L).rstrip("\n") + "\n"


def cut_before(cy: dict, end: str | None) -> tuple:
    """(the cycles of `cy` opened before the DATE `end`, how many were cut).  The card's engine stops opening NEW cycles on the day its period ends (`final_stop_trading`) and carries the open ones to
    the end of the tape, a tape that runs on for up to 21 days past the period (EURCAD and EURUSD: 13 days); a twin run on the same tape opens cycles there too, and is cut the same way before the two
    are compared.  `end` None: nothing is cut."""
    if not end or not cy["n"]:
        return cy, 0
    keep = cy["open_h"] < hours_of(np.datetime64(end[:10]))
    out = {k: (v[keep] if isinstance(v, np.ndarray) else v) for k, v in cy.items()}
    out["n"] = int(keep.sum())
    return out, int(cy["n"] - out["n"])


def twin_pairs(root: str = ROOT, profile: str = "A0") -> tuple:
    """The pairs that have a twin document run_catalog/T556_TWIN_<PAIR>/twin.json.gz (profile A0; T556_TWINC_ for CARD), sorted by name."""
    base = os.path.join(root, "run_catalog")
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return ()
    pre = TWIN_DIR[profile]
    return tuple(n[len(pre):] for n in names if n.startswith(pre) and os.path.exists(os.path.join(base, n, "twin.json.gz")))


def unclosed_cycles(doc: dict | None) -> list:
    """The cycles of a twin document that never closed, oldest first: [{'direction', 'levels', 'open_time', 'profit', 'age_days'}], the age counted to the end of the tape.  A cycle that never closes is a
    HUNG stack: the side opens nothing new while it lives (a young one at the end of the tape is the ordinary open book, an old one is the finding)."""
    pay = (doc or {}).get("payload") or {}
    end = pay.get("date_to")
    rows = []
    for c in pay.get("cycles") or []:
        if c.get("closed"):
            continue
        age = (dt.datetime.fromisoformat(end) - dt.datetime.fromisoformat(c["open_time"])).total_seconds() / 86400.0 if end and c.get("open_time") else None
        rows.append({"direction": c.get("direction"), "levels": c.get("levels"), "open_time": c.get("open_time"), "profit": c.get("profit"), "age_days": age})
    return sorted(rows, key=lambda r: str(r["open_time"]))


def last_open_date(cy: dict) -> str | None:
    """The DATE of the last cycle opened in a cycle list (as card_cycles returns it); None for an empty list."""
    if not cy["n"]:
        return None
    h = float(np.nanmax(cy["open_h"]))
    return str(np.datetime64(0, "us") + np.timedelta64(int(round(h * 3.6e9)), "us"))[:10]


def tape_days(doc: dict | None) -> float | None:
    """The length in days of the tape a run document was computed on (date_to minus date_from); None when the document does not say."""
    t = tape_of(doc)
    if not t or not t.get("date_from") or not t.get("date_to"):
        return None
    return (dt.datetime.fromisoformat(t["date_to"]) - dt.datetime.fromisoformat(t["date_from"])).total_seconds() / 86400.0


def twin_card_row(pair: str, tw: dict, cd: dict | None, doc: dict | None, card_doc: dict | None, control: dict | None = None) -> dict:
    """One pair: the twin (cut where the card's engine stops opening new cycles) against the card on the same tape.  Positions a day on the span of the OPENINGS (as T-556.4 reads it) and on the whole
    TAPE (a twin that stops opening for years looks active on the span of its openings), the totals of positions and their ratio, the last cycle opened, the cycles that never closed, the engine time
    and the memory peak.  The longest flat stretch counts only CLOSED cycles (card_cycles.history_flats): a twin with a hung stack has no flat stretch at all."""
    end = ((cd.get("period") or [None, None])[1] if cd else None)
    tw_cut, n_cut = cut_before(tw, end)
    a = cycle_stats(tw_cut)
    b = cycle_stats(cd) if cd else None
    days = tape_days(doc)
    tw_pos = float(np.sum(tw_cut["levels"]))
    cd_pos = float(np.sum(cd["levels"])) if cd else float("nan")
    pay = (doc or {}).get("payload") or {}
    return {"pair": pair, "twin": a, "card": b, "tape_days": days, "twin_positions": tw_pos, "card_positions": cd_pos,
            "ratio_span": (a["opens_per_day"] / b["opens_per_day"]) if b and b["opens_per_day"] else float("nan"),
            "ratio_positions": (tw_pos / cd_pos) if cd and cd_pos else float("nan"),
            "twin_per_day_tape": (tw_pos / days) if days else float("nan"), "card_per_day_tape": (cd_pos / days) if (cd and days) else float("nan"),
            "last_open_twin": last_open_date(tw_cut), "last_open_card": last_open_date(cd) if cd else None,
            "stopped_days": (dt.date.fromisoformat(last_open_date(cd)) - dt.date.fromisoformat(last_open_date(tw_cut))).days if (cd and cd["n"] and tw_cut["n"]) else None,
            "unclosed": unclosed_cycles(doc), "cut": n_cut, "tapes_equal": tapes_equal(tape_of(doc), tape_of(card_doc)) if card_doc is not None else None,
            "engine_seconds": pay.get("engine_seconds"), "peak_mb": pay.get("peak_memory_mb"), "account": ((doc or {}).get("twin") or {}).get("account"),
            "gate_denials": ((doc or {}).get("twin") or {}).get("gate_denials"), "profile": ((doc or {}).get("twin") or {}).get("profile"), "control": control}


def twin_vs_card(pairs: tuple | None = None, root: str = ROOT, profile: str = "A0") -> dict:
    """Every pair with a twin document against its card (the card of the live family JSON, or the full-window fallback of t555_live_regime).  Reads only."""
    pairs = pairs or twin_pairs(root, profile)
    cfgs = T5.load_configs()
    rows = []
    for pair in pairs:
        path = twin_path(pair, root, profile)
        card = next((c["card"] for c in cfgs if c["pair"] == pair and c["card"]), None)
        try:
            cd = T5.card_reference(card, pair) if card else None
        except (OSError, ValueError, KeyError):
            cd = None
        ctl_doc = load_doc(twin_path(pair, root, profile, "on"), root) if profile == "CARD" else None
        rows.append(twin_card_row(pair, T5.card_cycles(path), cd, load_doc(path, root), load_doc(cd["source"], root) if cd else None, ((ctl_doc or {}).get("twin") or {}).get("control")))
    return {"stamp": dt.datetime.now().strftime("%d.%m.%Y %H:%M"), "rows": rows, "profile": profile}


def account_line(r: dict) -> str:
    """The line of a report row about the account the twin ran on and what its free-margin gate refused: the deposit, the stop-out, the cost flags of the CARD profile and the gate counters of the two sides
    ('нет данных' for a side without the counter); a document that does not record the account says so (the first seven twins ran on the engine's own 10 000 and no stop-out)."""
    acc = r.get("account")
    if not acc:
        return "   счёт двойника в документе не записан (движок брал неявные 10 000 без стоп-аута)"
    gd = r.get("gate_denials") or {}

    def n(side):
        d = gd.get(side)
        return "нет данных" if not isinstance(d, dict) else str(int(d.get("fo_margin_gate", 0)))
    so = acc.get("stop_out_level_percent")
    costs = "" if "swap" not in acc else "; издержки: своп %s, комиссия %s%s" % ("да" if acc.get("swap") else "нет", "да" if acc.get("commission") else "нет", ", копилка" if acc.get("ledger_sweep") else "")
    tail = ("ворота маржи чередующегося пути карточки при её депозите" if acc.get("interleaved") else "ворот маржи на одиночном пути карточки нет") if r.get("profile") == "CARD" else "отказов ворот маржи: покупки %s, продажи %s" % (n("long"), n("short"))
    return "   счёт двойника (%s): депозит %.0f, стоп-аут %s%s; %s" % (acc.get("source", "?"), float(acc["deposit"]), "нет" if so is None else "%.0f%%" % so, costs, tail)


def twin_vs_card_render(R: dict) -> str:
    from provenance import stamp
    card_profile = R.get("profile", "A0") == "CARD"
    prov = stamp(profile="CARD (конвейер карточки с её worker_flags: депозит, стоп-аут, своп, комиссия, хвост; расписание выключено)" if card_profile else "A0 (двойник без издержек, как живой движок)", units={"пар с двойником": len(R["rows"])},
                 window="окно ленты карточки пары (лента двойника сверена с лентой карточки)",
                 source=("run_catalog/T556_TWINC_*/twin.json.gz" if card_profile else "run_catalog/T556_TWIN_*/twin.json.gz") + " и карточки живых наборов")
    L: list = ["T-556: ДВОЙНИК ПРОТИВ КАРТОЧКИ ПО ВСЕМ ПАРАМ С ДВОЙНИКОМ (набор без расписания надзирателя против набора с расписанием, одна и та же лента)" + (" [ПРОФИЛЬ CARD]" if card_profile else ""), prov,
               "сформирован %s скриптом scripts/t556_static_twin.py --vs-card%s (только чтение документов двойников, карточек и живых JSON)" % (R["stamp"], " --profile CARD" if card_profile else ""), ""]
    add = L.append
    f2 = lambda v: "-" if v is None or not np.isfinite(v) else "%.2f" % v                      # noqa: E731
    for r in R["rows"]:
        w, c = r["twin"], r["card"]
        add("%s:" % r["pair"])
        add("   лента: %s; прогон двойника %s, пик памяти %s" % ({True: "двойник и карточка считались на ОДНОЙ ленте", False: "ленты РАЗНЫЕ", None: "ленту карточки сверить нельзя"}[r["tapes_equal"]],
                                                                 "-" if not r["engine_seconds"] else "%.1f мин" % (r["engine_seconds"] / 60.0), "-" if not r["peak_mb"] else "%.1f ГБ" % (r["peak_mb"] / 1024.0)))
        add(account_line(r))
        if r.get("profile") == "CARD":
            ctl = r.get("control")
            vtxt = "не считан"
            if ctl:
                vtxt = {"exact": "ПОВТОРИЛ КАРТОЧКУ: %s", "near": "ПОЧТИ ПОВТОРИЛ КАРТОЧКУ: %s (двойник судится)", "broken": "НЕ ПОВТОРИЛ КАРТОЧКУ: %s (двойник этой пары не судится)"}[
                    ctl.get("verdict") or ("exact" if ctl.get("equal") else "broken")] % ctl.get("text")
            add("   контроль маршрута (расписание карточки включено): %s" % vtxt)
        if c is None:
            add("   карточки со списком циклов нет: сравнивать не с чем (двойник: циклов %d, позиций %d)" % (w["cycles"], r["twin_positions"]))
        else:
            add("   позиций в сутки по размаху открытий: двойник %s, карточка %s, отношение %s; всего позиций на ленте: двойник %d, карточка %d, отношение %s; на сутки ленты (%s сут): двойник %s, карточка %s" % (
                f2(w["opens_per_day"]), f2(c["opens_per_day"]), f2(r["ratio_span"]), r["twin_positions"], r["card_positions"], f2(r["ratio_positions"]),
                "-" if not r["tape_days"] else "%.0f" % r["tape_days"], f2(r["twin_per_day_tape"]), f2(r["card_per_day_tape"])))
            add("   циклов: двойник %d, карточка %d; доля циклов с %d+ позициями: двойник %.3f, карточка %.3f (разность %+.1f п.п.)" % (w["cycles"], c["cycles"], DEEP, w["deep"], c["deep"], 100.0 * (w["deep"] - c["deep"])))
            add("   последний открытый цикл: двойник %s, карточка %s; самый долгий простой между ЗАКРЫТЫМИ циклами: двойник %.1f сут, карточка %.1f сут" % (
                r["last_open_twin"] or "-", r["last_open_card"] or "-", w["longest_flat_days"], c["longest_flat_days"]))
        if r["unclosed"]:
            o = r["unclosed"][0]
            add("   НЕ ЗАКРЫЛОСЬ циклов у двойника: %d; самый старый: %s с %s (висит %s сут к концу ленты), колен %s, плавающий результат %s единиц счёта (зависшая сторона новых циклов не открывает, простой между закрытыми циклами при этом не считается простоем)" % (
                len(r["unclosed"]), "покупки" if o["direction"] == 1 else "продажи", str(o["open_time"])[:10], "-" if o["age_days"] is None else "%.0f" % o["age_days"], o["levels"], "-" if o["profit"] is None else "%.0f" % o["profit"]))
        else:
            add("   незакрытых циклов у двойника нет")
        if r["stopped_days"] is not None and r["stopped_days"] > STOPPED_DAYS:
            add("   ВНИМАНИЕ: двойник перестал открывать циклы за %d сут до последнего открытия карточки (последний цикл двойника %s, карточки %s): с этого дня набор без расписания на этой ленте не работает" % (
                r["stopped_days"], r["last_open_twin"], r["last_open_card"]))
        if r["cut"]:
            add("   двойник обрезан по концу периода карточки: убрано %d циклов" % r["cut"])
        add("")
    add("ГРАНИЦА КОРПУСА. " + ("Двойник - конвейер самой карточки (её счёт, издержки и хвост) без расписания надзирателя (профиль CARD)" if card_profile else "Двойник - идеальный брокер без издержек (A0)") + "; одна лента на пару, пары зависимы (общие события); отношение позиций по размаху открытий ВРЁТ там, где двойник перестаёт открывать на годы: смотреть строку 'на сутки ленты' и 'последний открытый цикл'.")
    if any(not r.get("account") for r in R["rows"]):
        add("")
        add(TVC_INPUT_DEBT)
    return "\n".join(L).rstrip("\n") + "\n"


def behaviour_vs_twin(pairs: tuple = PAIR_TWINS, log=print, twin_root: str = ROOT) -> dict:
    """The live bots of the pairs whose twin document exists, each read against the equal-length windows of the TWIN's cycles with the rules of
    T-555 section 2 (positions a day, share of deep cycles, longest flat stretch), and per pair the twin against the card on the whole window."""
    cfgs = [c for c in T5.load_configs() if c["pair"] in pairs and os.path.exists(twin_path(c["pair"], twin_root))]
    for c in cfgs:
        info = T5.load_tape_info(c["state_dir"]) if c["state_dir"] else None
        c["tape"] = info if info is not None and (info["end_h"] - info["first_h"]) >= 7 * 24 else None
    cfgs = [c for c in cfgs if c.get("tape")]
    used = sorted({c["pair"] for c in cfgs})
    log("pairs with a twin and a live tape: %s" % ", ".join(used))
    hist_of, meta = {}, {}
    for sym in used:
        hist, _ = T5.read_history(sym)
        qp, qr = T5.quiet_thresholds(hist)
        hist_of[sym], meta[sym] = hist, {"pip": T5.pip_of(sym), "qp": qp, "qr": qr}

    def ref_of(c):
        path = twin_path(c["pair"], twin_root)
        cy = T5.card_cycles(path)
        cy["source"] = os.path.relpath(path, twin_root).replace(chr(92), "/")
        cy["inside_only"] = True                      # windows only inside the twin's own span (see t555_live_regime.windows_inside)
        return cy
    bots = T5.bot_readings(cfgs, hist_of, meta, log, ref_of=ref_of)
    table = {}
    for sym in used:
        tw = ref_of({"pair": sym})
        card = next((c["card"] for c in cfgs if c["pair"] == sym and c["card"]), None)
        try:
            cd = T5.card_reference(card, sym) if card else None
        except (OSError, ValueError, KeyError):
            cd = None
        card_src = cd["source"] if cd else None
        tapes = {"twin": tape_of(load_doc(twin_path(sym, twin_root))), "card": tape_of(load_doc(card_src)) if card_src else None}
        tapes["equal"] = tapes_equal(tapes["twin"], tapes["card"])
        end = ((cd.get("period") or [None, None])[1] if cd else None)
        tw_cut, n_cut = cut_before(tw, end)
        table[sym] = {"twin": cycle_stats(tw_cut), "twin_source": tw["source"], "card": cycle_stats(cd) if cd else None, "card_source": card_src, "tapes": tapes,
                      "twin_cut": {"end": end, "cut": n_cut, "of": int(tw["n"])}}
    return {"stamp": dt.datetime.now().strftime("%d.%m.%Y %H:%M"), "pairs": used, "bots": bots, "table": table}


def behaviour_verdict(R: dict) -> list:
    """predict_1005d (a) and (b), by numbers."""
    L = []
    rows = [(sym, t) for sym, t in sorted(R["table"].items()) if t["card"] is not None]
    if rows:
        ratios = [(sym, t["twin"]["opens_per_day"] / t["card"]["opens_per_day"], t["twin"]["deep"] - t["card"]["deep"]) for sym, t in rows]
        direction = all(r > 1.0 and d > 0.0 for _, r, d in ratios)
        band = all(A_RATIO[0] <= r <= A_RATIO[1] and A_DEEP[0] <= d <= A_DEEP[1] for _, r, d in ratios)
        L.append("(а) двойник открывает позиций в сутки БОЛЬШЕ карточки на %d%%-%d%% и доля глубоких выше на %d-%d п.п. у всех пар: направление (больше у всех) -> %s, полоса -> %s" % (
            round((A_RATIO[0] - 1) * 100), round((A_RATIO[1] - 1) * 100), round(A_DEEP[0] * 100), round(A_DEEP[1] * 100), "ПОПАЛ" if direction else "МИМО", "ПОПАЛ" if band else "МИМО"))
        for sym, r, d in ratios:
            L.append("      %s: позиций в сутки двойник/карточка %.2f, доля глубоких двойник минус карточка %+.2f" % (sym, r, d))
    eur = [b for b in R["bots"] if b["pair"] == "EURCAD" and b.get("ref")]
    if eur:
        for b in eur:
            r = b["ref"]
            in_opens = T5.flag_of(r["p_opens"]) == 0
            in_deep = not (T5.flag_of(r["p_deep_lo"]) != 0 and T5.flag_of(r["p_deep_lo"]) == T5.flag_of(r["p_deep_hi"]))
            L.append("(б) живой EURCAD %s: позиций в сутки %.2f, процентиль %.0f -> %s полосы 5-95%% окон двойника; доля глубоких %.2f..%.2f, процентиль %.0f..%.0f -> %s" % (
                b["broker"], b["opens_per_day"], 100 * r["p_opens"], "ВНУТРИ" if in_opens else "ВНЕ", b["deep_lo"], b["deep_hi"], 100 * r["p_deep_lo"], 100 * r["p_deep_hi"],
                "ВНУТРИ" if in_deep else "ВНЕ"))
    elif R["bots"] or R["pairs"]:
        L.append("(б) у живого EURCAD нет чтения против двойника (нет документа двойника EURCAD или бот работал меньше %d суток)" % T5.MIN_BOT_DAYS)
    return L


def behaviour_header(R: dict) -> list:
    from provenance import stamp
    prov = stamp(profile="A0 (двойник без издержек, как живой движок); поведение ботов - факт брокера (сделки, журналы)",
                 units={"пар с двойником": len(R["pairs"]), "ботов с чтением": sum(1 for b in R["bots"] if b.get("ref"))},
                 window="живые периоды ботов против окон двойника на ленте карточки пары (окно и контрольная сумма ленты записаны в двойнике и сверены с карточкой)",
                 source="run_catalog/T556_TWIN_*/twin.json.gz, C:/MT5Live (ленты, wal.jsonl, journal.jsonl), data/live_fills, карточки run_catalog")
    return ["T-556: ПОВЕДЕНИЕ ЖИВЫХ БОТОВ ПРОТИВ ОКОН СТАТИЧНОГО ДВОЙНИКА (РАЗДЕЛ 2 T-555 С РАВНОЦЕННЫМ ЭТАЛОНОМ)", prov,
            "сформирован %s скриптом scripts/t556_static_twin.py --behaviour (только чтение; правила окон и процентиля - те же, что в scripts/t555_live_regime.py)" % R["stamp"], ""]


def behaviour_render(R: dict) -> str:
    L: list = []
    add = L.append
    L.extend(behaviour_header(R))
    add("ВОПРОС. В отчёте T-555 вывод о поведении живых ботов был отложен: эталон (карточка) идёт по расписанию надзирателя (ADX-ворота, пересчёт шага, тейка и лота), живой бот статичен.")
    add("Здесь эталон - статичный двойник того же набора на нашей ленте за четыре года (мини-прогон на ленте живого бота показал, что двойник повторяет его решения: FINDINGS T-556.1);")
    add("окна той же длины, тот же процентиль, те же правила цикла и глубины.")
    add("")
    add("1. ДВОЙНИК ПРОТИВ КАРТОЧКИ НА ВСЁМ ОКНЕ (сколько отрезают ворота и пересчёт)")
    for sym in R["pairs"]:
        t = R["table"][sym]
        w, c = t["twin"], t["card"]
        add("   %s: двойник (%s) циклов %d, позиций в сутки %.2f, доля циклов с %d+ позициями %.2f, самый длинный простой %.1f сут" % (
            sym, t["twin_source"], w["cycles"], w["opens_per_day"], DEEP, w["deep"], w["longest_flat_days"]))
        if c:
            add("      карточка (%s) циклов %d, позиций в сутки %.2f, доля глубоких %.2f, самый длинный простой %.1f сут; двойник/карточка по позициям %.2f" % (
                t["card_source"], c["cycles"], c["opens_per_day"], c["deep"], c["longest_flat_days"], w["opens_per_day"] / c["opens_per_day"]))
            tc = t.get("twin_cut") or {}
            if tc.get("end"):
                add("      двойник обрезан по концу периода карточки (%s): после этой даты движок карточки новые циклы не открывает, а ленту ведёт дальше; у двойника убрано %d циклов из %d" % (
                    str(tc["end"])[:10], tc["cut"], tc["of"]))
            tp = t.get("tapes") or {}
            if tp.get("equal") is True:
                add("      лента: двойник и карточка считались на ОДНОЙ ленте - %s" % tape_text(tp["twin"]))
            elif tp.get("equal") is False:
                add("      лента: РАЗНЫЕ - двойник %s, карточка %s (разница %+d тиков): сравнение смешивает ленту и расписание (ДОЛГ T-556: пересчёт двойника на ленте карточки)" % (
                    tape_text(tp["twin"]), tape_text(tp["card"]), tp["twin"]["ticks"] - tp["card"]["ticks"]))
            else:
                add("      лента: число тиков не прочитано у %s, ленты сравнить нельзя (ДОЛГ T-556: записать ленту прогона в документ)" % (
                    "карточки" if (tp.get("twin") or {}).get("ticks") else "двойника"))
        else:
            add("      карточки со списком циклов нет")
    add("")
    add("2. БОТЫ (поведение по сделкам и журналам; эталон - окна двойника)")
    add("правила: цикл стороны = от открытия первой позиции плоской стороны до закрытия последней; глубина = наибольшее число позиций стороны в цикле; открытия = рыночные;")
    add("период бота на посадке (T-474) обрезан моментом посадки; позиции в сутки = сумма уровней циклов, открытых в окне, на число суток.")
    for b in R["bots"]:
        L.extend(T5.bot_lines(b))
    add("")
    add("3. СУД ПРЕДСКАЗАНИЯ predict_1005d (по числам)")
    for ln in behaviour_verdict(R):
        add(ln)
    add("")
    add("4. ГРАНИЦА КОРПУСА")
    add("   * Живой период - ОДНО наблюдение на пару (1-4 недели); окна двойника зависимы (шаг сутки), пары зависимы (общие события).")
    add("   * Двойник - идеальный брокер: исполнение по реальным ценам, отказы и окна связи живого бота он не знает (T-243 владеет сверкой исполнения).")
    return "\n".join(L).rstrip("\n") + "\n"


def behaviour_summary(R: dict) -> dict:
    bots = [{k: v for k, v in b.items() if k != "ref"} | ({"ref": {k: v for k, v in b["ref"].items() if k not in ("opens", "deep", "flat", "n_cyc_win")}} if b.get("ref") else {}) for b in R["bots"]]
    return _jsonable({"stamp": R["stamp"], "pairs": R["pairs"], "table": R["table"], "bots": bots, "verdict": behaviour_verdict(R)})


# ----------------------------------------------------------------------------------------------------------------
# the report
# ----------------------------------------------------------------------------------------------------------------

def _who(R: dict) -> dict:
    """Whose bot a report is about: broker, pair, state folder (forward slashes), family file; the old results carry none and mean robo EURCAD."""
    w = dict(R.get("who") or {})
    w.setdefault("broker", BROKER)
    w.setdefault("pair", "EURCAD")
    w.setdefault("state_dir", "C:/MT5Live/bot_state_robo_eurcad_t239")
    w.setdefault("family", "live_family_robo_eurcad.json")
    w["state_dir"] = w["state_dir"].replace(chr(92), "/")
    return w


def header_lines(R: dict) -> list:
    from provenance import stamp
    w = _who(R)
    prov = stamp(profile="A0: без свопа, комиссии и надбавки к спреду, задержка 0 мс (так построен и живой движок); живой JSON как его читает бот",
                 units={"пар": 1, "тиков ленты": R["tape"]["ticks"], "живых позиций": R["live"]["opens"]},
                 window="живая лента %s %s %s .. %s (серверные часы - по часам машины оператора)" % (w["broker"], w["pair"], fmt_h(R["tape"]["first_h"]), fmt_h(R["tape"]["last_h"])),
                 source="%s (ticks.bin, wal.jsonl, journal.jsonl, alerts.log), data/live_fills/%s, C:/MT5Live/%s" % (w["state_dir"], w["broker"], w["family"]))
    label = w["pair"] if w["broker"] == BROKER else "%s, %s" % (w["pair"], w["broker"])
    return ["T-556: СТАТИЧНЫЙ ДВОЙНИК ЖИВОГО НАБОРА %s НА ЛЕНТЕ ЖИВОГО БОТА (МИНИ-ПРОГОН)" % label, prov,
            "сформирован %s скриптом scripts/t556_static_twin.py (только чтение; проект: docs/T556_STATIC_TWIN_DESIGN.md, предсказание: T-556 predict_1005d)" % R["stamp"], ""]


def _hist(h: dict) -> str:
    return " ".join("%s: %d" % (k, v) for k, v in h.items())


def render(R: dict) -> str:
    L: list = []
    add = L.append
    L.extend(header_lines(R))
    T, I = R["tape"], R["inputs"]
    add("ВОПРОС. Карточки живых наборов - прогоны с расписанием надзирателя (ADX-ворота и пересчёт шага, тейка и лота), живой бот статичен. Берёт ли обычный движок с ЖИВЫМ набором решения бота на ЕГО ленте, и где расходится?")
    add("")
    add("1. ВХОД")
    add("   лента: %d тиков, %s .. %s (дней %.1f); разрез - ручное закрытие 11 позиций %s (alerts.log): отрезок A до него, %d тиков (%.1f суток), отрезок B после него, %d тиков (%.1f суток)" % (
        T["ticks"], fmt_h(T["first_h"]), fmt_h(T["last_h"]), (T["last_h"] - T["first_h"]) / 24.0, fmt_h(T["cut_h"]), T["ticks_a"], T["days_a"],
        T["ticks_b"], R["seg"].get("B", {}).get("days", float("nan"))))
    add("   набор: buy шаг %s пипс тейк %s, sell шаг %s тейк %s, лот %s; пипс %.5f; настройки собраны так, как их читает бот (`settings` + `settings_buy`/`settings_sell`)" % (
        I["buy_step"], I["buy_take"], I["sell_step"], I["sell_take"], I["lot"], I["pip"]))
    add("   движки: два TickGridEngine с одним GateTimers, задержка 0, без свопа и комиссии; B запускается плоским стартом (после ручного закрытия книга живого бота была пуста)")
    sh = R["shift"]
    add("   СДВИГ ЧАСОВ: сделки живого бота позже тиков ленты на %.2f с (медиана по %d парам в первых 150 тыс. тиков, окно 10 с): лента несёт время сервера, сделки - часы машины плюс задержка исполнения; живые времена и разрез сдвинуты на ленту" % (
        sh["seconds"], sh["pairs"]))
    add("")
    add("2. ТОЖДЕСТВО ДВИЖКОВ (быстрый против обычного, циклы и книга на конец)")
    for name in ("A", "B"):
        s = R["seg"].get(name)
        if s:
            add("   отрезок %s: циклов %d, %s%s; обычный %.0f с, быстрый %.0f с; открытая книга на конце %s" % (
                name, s["cycles"], "ИДЕНТИЧНЫ" if s["identical"] else "РАЗНЫЕ (первое различие в цикле %s)" % s["first_diff"], "" if s["book_fast_same"] else ", книги РАЗНЫЕ",
                s["sec_plain"], s["sec_fast"], "L%d/S%d" % (len(s["book"]["L"]), len(s["book"]["S"]))))
    add("")
    for name, title in (("A", "3. ОТРЕЗОК A (до ручного закрытия): РЕШЕНИЕ ПРОТИВ РЕШЕНИЯ"), ("B", "4. ОТРЕЗОК B (после него, плоский старт двойника)")):
        s = R["seg"].get(name)
        if not s or "cmp" not in s:
            continue
        c = s["cmp"]
        add(title)
        add("   живое: циклов %d, позиций открыто %d; двойник: циклов %d, позиций %d (отношение %.2f)" % (
            c["n_live"], c["live_opens"], c["n_twin"], c["twin_opens"], c["twin_opens"] / float(c["live_opens"]) if c["live_opens"] else float("nan")))
        add("   ПОРЯДОК И ГЛУБИНА (цикл за циклом, каждая сторона отдельно): совпало %d циклов из %d живых и %d двойника (%.0f%%)" % (c["aligned"], c["n_live"], c["n_twin"], 100.0 * c["agree"]))
        for side, label in (("L", "long"), ("S", "short")):
            v = c["sides"][side]
            add("      %s: живых %d, двойника %d, совпало %d, общее начало %d циклов" % (label, v["n_live"], v["n_twin"], v["aligned"], v["prefix"]))
        f = c["fork"]
        if f:
            lv_, tw_ = f["live"], f["twin"]
            add("   ПЕРВОЕ РАСХОЖДЕНИЕ ПО ГЛУБИНЕ: %s, цикл №%d (%s): живой %s, двойник %s" % (
                fmt_h((lv_ or tw_)["t_open"] + R["shift"]["seconds"] / 3600.0), f["index"] + 1, "long" if f["side"] == "L" else "short",
                ("глубина %d, открыт %s" % (lv_["n_opens"], fmt_h(lv_["t_open"] + R["shift"]["seconds"] / 3600.0))) if lv_ else "цикла нет",
                ("глубина %d, открыт %s" % (tw_["levels"], fmt_h(tw_["t_open"] + R["shift"]["seconds"] / 3600.0))) if tw_ else "цикла нет"))
            for ln in c["fork_alerts"]:
                add("      alerts.log: %s" % ln)
        else:
            add("   расхождений по глубине нет")
        ol, cl = c["open_lag"], c["close_lag"]
        add("   ВРЕМЯ в совпавших парах (секунды, плюс - живое позже двойника): открытие - первая пара %+.1f, медиана %+.1f, последняя %+.1f, 90-й процентиль по модулю %.1f; закрытие - медиана %+.1f, 90-й процентиль по модулю %.1f (по %d парам)" % (
            ol["first"], ol["median"], ol["last"], ol["p90abs"], cl["median"], cl["p90abs"], cl["n"]))
        dl, hl = s["deep_live"]
        dt_, ht = s["deep_twin"]
        add("   глубина циклов: живое доля 3+ позиций %.2f (%s); двойник %.2f (%s)" % (dl, _hist(hl), dt_, _hist(ht)))
        if name == "A":
            mb = s["manual_book"]
            add("   КНИГА НА РАЗРЕЗЕ: двойник держал long %d / short %d позиций, живой бот перед ручным закрытием long %d / short %d" % (
                len(s["book"]["L"]), len(s["book"]["S"]), mb["L"], mb["S"]))
        else:
            hb = R["live"]["heartbeat"]
            add("   книга на конце ленты: двойник long %d / short %d, последнее сердцебиение бота %s" % (
                len(s["book"]["L"]), len(s["book"]["S"]), ("long %d / short %d" % hb) if hb else "не прочитано"))
            if s.get("days"):
                add("   в сутки: живое %.2f позиций, двойник %.2f" % (c["live_opens"] / s["days"], c["twin_opens"] / s["days"]))
        add("")
    add("5. СУД ПРЕДСКАЗАНИЯ predict_1005d (по числам)")
    for ln in judge(R):
        add(ln)
    add("")
    add("6. ЧЕГО ЭТО НЕ ДОКАЗЫВАЕТ")
    add("   * Двойник - идеальный брокер: исполняет по цене тика, не знает скольжения, отказов, requote, окон связи (WAIT) и перезапусков бота. Время открытия циклов у живого бота сдвигается и копится до минут, а длительности совпавших закрытых циклов у живого бота и у двойника равны (docs/reports/T556_twin_durations.txt), по всей видимости из окон потери связи бота; судить можно ПОРЯДОК, ГЛУБИНУ и СЧЁТ циклов, а не время.")
    add("   * Отрезок A - одна неделя без перезапусков бота; отрезок B идёт ПОСЛЕ десяти перезапусков (двойник их не знает), поэтому порядок циклов в нём расходится раньше и по иной причине.")
    add("   * Живые циклы собраны из сделок и журнала (карточек циклов у живого слоя нет), ручное закрытие стоит в журнале без часов.")
    add("   * Это одна пара и один брокер (%s %s): прогон двойника AUDCAD и EURUSD и четырёхлетние прогоны - следующие шаги T-556." % (_who(R)["broker"], _who(R)["pair"]))
    return "\n".join(L).rstrip("\n") + "\n"


def _jsonable(o):
    """A result as plain JSON: numpy scalars and arrays become python ones, NaN and infinity become null."""
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, np.ndarray):
        return _jsonable(o.tolist())
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def machine_summary(R: dict) -> dict:
    return _jsonable({"stamp": R["stamp"], "who": R.get("who"), "tape": R["tape"], "inputs": R["inputs"], "shift": R["shift"], "live": R["live"],
                      "seg": {k: {kk: vv for kk, vv in v.items() if kk != "book"} for k, v in R["seg"].items()}})


def write_outputs(R: dict, txt: str = OUT_TXT, js: str = OUT_JSON) -> None:
    with io.open(txt, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(R))
    with io.open(js, "w", encoding="utf-8", newline="\n") as f:
        json.dump(machine_summary(R), f, ensure_ascii=False, indent=1)
        f.write("\n")


# ----------------------------------------------------------------------------------------------------------------
# self-test
# ----------------------------------------------------------------------------------------------------------------

class _Cyc:
    def __init__(self, t0, t1, levels, closed=True, profit=1.0, reason="tp"):
        self.open_time, self.close_time, self.levels, self.closed, self.profit, self.close_reason = t0, t1, levels, closed, profit, reason


def _synthetic_tape(n: int = 20000, seed: int = 7):
    import pandas as pd
    rng = np.random.default_rng(seed)
    mid = 1.60 + np.cumsum(rng.normal(0, 0.00012, n))
    t = np.datetime64("2026-09-07T00:05:12.000", "ns") + (np.arange(n) * 1_000_000_000).astype("timedelta64[ns]")
    return pd.DataFrame({"time": t, "bid": np.round(mid, 5), "ask": np.round(mid + 0.00012, 5)})


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    # time
    h0 = hours_of(np.datetime64("2026-09-14T23:47:15"))
    check(abs(h0 - (dt.datetime(2026, 9, 14, 23, 47, 15) - dt.datetime(1970, 1, 1)).total_seconds() / 3600.0) < 1e-9, "hours_of: a datetime64 in server hours")
    check(np.isnan(hours_of(None)) and np.isnan(hours_of(np.datetime64("NaT"))), "hours_of: None and NaT are nan")
    check(server_hours_to_local(T5.local_to_server_hours(dt.datetime(2026, 9, 14, 23, 47, 15))) == dt.datetime(2026, 9, 14, 23, 47, 15), "server <-> local round trip in September")
    check(server_hours_to_local(T5.local_to_server_hours(dt.datetime(2026, 12, 5, 12, 0, 0))) == dt.datetime(2026, 12, 5, 12, 0, 0), "server <-> local round trip in winter (UTC+2 server)")
    check(fmt_h(float("nan")) == "-" and fmt_h(None) == "-", "fmt_h: nothing is a dash")
    # engine inputs: the way the bot builds them
    cfg = {"expected_spec": {"point": 1e-5, "digits": 5, "trade_contract_size": 100000.0}, "leverage": 500, "margin_hedged": 50000.0,
           "settings": {}, "settings_buy": {"lots": 0.03}, "settings_sell": {"lots": 0.05}}
    inp = engine_inputs(cfg)
    check(abs(inp["pip"] - 1e-4) < 1e-12 and inp["contract"] == 100000.0 and inp["leverage"] == 500 and inp["margin_hedged"] == 50000.0, "engine_inputs: pip/contract/leverage")
    check(inp["s_buy"].lots == 0.03 and inp["s_sell"].lots == 0.05, "engine_inputs: per-side settings override the base")
    cfg_def = dict(cfg, expected_spec={"point": 1e-5, "digits": 5})
    check(engine_inputs(cfg_def)["contract"] == 100000.0, "engine_inputs: a spec without a contract size gets the standard 100000")
    cfg_land = dict(cfg, settings_buy={"lots": 0.03, "open_first_order": False}, settings_sell={"lots": 0.05, "open_first_order": False})
    check(landing_of(cfg_land) and not landing_of(cfg) and not landing_of(dict(cfg, settings_buy={"open_first_order": False})) and not landing_of(dict(cfg, settings_buy={"open_first_order": False}, settings_sell={"open_first_order": True})),
          "landing_of: open_first_order false on BOTH sides, and only then")
    il = engine_inputs(cfg_land)
    check(il["s_buy"].open_first_order is False and il["s_sell"].open_first_order is False and il["landing_lifted"] is False, "engine_inputs: a landing set stays on landing unless asked")
    il2 = engine_inputs(cfg_land, lift_landing=True)
    check(il2["s_buy"].open_first_order is True and il2["s_sell"].open_first_order is True and il2["landing_lifted"] is True and il2["s_buy"].lots == 0.03 and il2["s_sell"].lots == 0.05,
          "engine_inputs: lifting the landing changes open_first_order and nothing else")
    check(engine_inputs(cfg, lift_landing=True)["landing_lifted"] is False and engine_inputs(cfg, lift_landing=True)["s_buy"].open_first_order == engine_inputs(cfg)["s_buy"].open_first_order,
          "engine_inputs: a set that is not on landing is not touched by the lift")

    class _Card:
        def __init__(self, buy, sell):
            self.b, self.s = buy, sell

        def static_engine_settings(self, side, _):
            return self.b if side == "buy" else self.s
    cc = card_check(dict(cfg, card={"path": "x/card.json"}), inp, loader=lambda p: (_Card(inp["s_buy"], inp["s_sell"]), "id", "EURCAD"))
    check(cc == {"buy": [], "sell": []}, "card_check: the card's own settings differ in nothing: %r" % cc)
    import dataclasses as _dc
    cc2 = card_check(dict(cfg, card={"path": "x/card.json"}), inp, loader=lambda p: (_Card(_dc.replace(inp["s_buy"], lots=0.07), inp["s_sell"]), "id", "EURCAD"))
    check(cc2 == {"buy": ["lots"], "sell": []}, "card_check: a field that differs is named, on its side: %r" % cc2)
    cc3 = card_check(dict(cfg_land, card={"path": "x/card.json"}), il, loader=lambda p: (_Card(il2["s_buy"], il2["s_sell"]), "id", "EURCAD"))
    check(cc3 == {"buy": ["open_first_order"], "sell": ["open_first_order"]}, "card_check: a set still on landing differs from the card in open_first_order only: %r" % cc3)
    cfg3 = dict(cfg, expected_spec={"point": 1e-3, "digits": 3, "trade_contract_size": 100000.0})
    check(abs(engine_inputs(cfg3)["pip"] - 1e-2) < 1e-12, "engine_inputs: a 3-digit symbol has pip = 10 points")
    cfg4 = dict(cfg, expected_spec={"point": 1e-4, "digits": 4, "trade_contract_size": 1000.0})
    check(abs(engine_inputs(cfg4)["pip"] - 1e-4) < 1e-12, "engine_inputs: a 4-digit symbol has pip = point")
    # cycle rows and identity
    a = [_Cyc(np.datetime64("2026-09-07T00:05:12"), np.datetime64("2026-09-07T10:00:00"), 3), _Cyc(np.datetime64("2026-09-07T11:00:00"), None, 2, closed=False, profit=-0.5)]
    res_a = {"short_cycles": [a[0]], "long_cycles": [a[1]]}
    rows = cycle_rows(res_a)
    check([r["side"] for r in rows] == ["S", "L"] and rows[0]["levels"] == 3 and rows[0]["closed"] and not rows[1]["closed"] and np.isnan(rows[1]["t_close"]), "cycle_rows: sides, levels, open cycle has no close time")
    check(rows_identical(rows, rows)[0], "rows_identical: a list equals itself")
    other = [dict(r) for r in rows]
    other[1]["levels"] = 3
    check(rows_identical(rows, other) == (False, 1), "rows_identical: the first difference is named")
    check(rows_identical(rows, rows[:1]) == (False, 1), "rows_identical: different lengths")
    other2 = [dict(r) for r in rows]
    other2[0]["t_close"] += 1e-3
    check(rows_identical(rows, other2) == (False, 0), "rows_identical: a close time that moved")
    for key, val, where in (("profit", rows[0]["profit"] + 1.0, 0), ("side", "L", 0), ("t_open", rows[0]["t_open"] + 1e-3, 0), ("closed", True, 1)):
        o3 = [dict(r) for r in rows]
        o3[where][key] = val
        check(rows_identical(rows, o3) == (False, where), "rows_identical: a different %s is a difference" % key)
    o4 = [dict(r) for r in rows]
    o4[0]["profit"] += 5e-7
    check(rows_identical(rows, o4)[0], "rows_identical: a profit within the tolerance is the same")
    # split
    df = _synthetic_tape(100)
    cut = df["time"].values[40]
    p, q = split_at(df, cut)
    check(len(p) == 40 and len(q) == 60 and q["time"].iloc[0] == df["time"].iloc[40] and list(q.index[:2]) == [0, 1], "split_at: the cut tick belongs to the second part, both re-indexed")
    # matching
    def L_(t, side="L", n=1, tc=float("nan"), man=False):
        return {"side": side, "t_open": t, "t_close": tc, "n_opens": n, "depth": n, "manual": man}

    def T_(t, side="L", n=1, tc=float("nan")):
        return {"side": side, "t_open": t, "t_close": tc, "levels": n, "closed": np.isfinite(tc), "profit": 0.0, "reason": "tp"}
    s = 1.0 / 3600.0
    # alignment by order and depth
    check(depth_alignment([1, 1, 3], [1, 1, 3]) == [(0, 0), (1, 1), (2, 2)], "depth_alignment: equal sequences align one to one")
    check(depth_alignment([1, 1, 3], [1, 1, 1, 3]) == [(0, 0), (1, 1), (2, 3)], "depth_alignment: the common start pairs one to one, the extra cycle is skipped on the twin side")
    check(depth_alignment([2, 1, 1], [1, 1, 2]) == [(1, 0), (2, 1)], "depth_alignment: without a common start the longest common run is kept")
    check(depth_alignment([], [1]) == [] and depth_alignment([], []) == [], "depth_alignment: nothing to align")
    check(depth_alignment([1, 2], [2, 2]) == [(1, 0)], "depth_alignment: a smaller depth at the start is not a common start: %r" % depth_alignment([1, 2], [2, 2]))
    live_a = [L_(10.0, "L", 8, tc=20.0), L_(10.0, "S", 1, tc=11.0), L_(11.0 + 5 * s, "S", 1, tc=12.0), L_(12.0 + 9 * s, "S", 3, tc=15.0)]
    twin_a = [T_(10.0 + s, "L", 8, tc=20.0 + 39 * s), T_(10.0, "S", 1, tc=11.0), T_(11.0, "S", 1, tc=12.0 + 2 * s), T_(12.0, "S", 3, tc=15.0)]
    ag = agree(live_a, twin_a)
    check(ag["aligned"] == 4 and ag["agree"] == 1.0 and ag["fork"] is None and ag["sides"]["L"]["prefix"] == 1 and ag["sides"]["S"]["prefix"] == 3, "agree: the same depths in the same order agree whatever the clock says: %r" % ag["sides"])
    check(abs(ag["open_lag"]["first"] - 0.0) < 1e-6 and abs(ag["open_lag"]["last"] - 9.0) < 1e-6 and abs(ag["open_lag"]["median"] - 2.5) < 1e-6 and abs(ag["open_lag"]["p90abs"] - 7.8) < 1e-6,
          "agree: the opening lag of the live cycles behind the twin (sorted by twin time: 0, -1, +5, +9 s): %r" % ag["open_lag"])
    check(ag["close_lag"]["n"] == 4 and abs(ag["close_lag"]["median"] - (-1.0)) < 1e-6 and abs(ag["close_lag"]["p90abs"] - 27.9) < 1e-6, "agree: the closing lag (-39, 0, -2, 0 s): %r" % ag["close_lag"])
    check(ag["live_opens"] == 13 and ag["twin_opens"] == 13, "agree: positions are the sum of depths")
    ag2 = agree([L_(10.0, "S", 1), L_(11.0, "S", 1), L_(12.0, "S", 3)], [T_(10.0, "S", 1), T_(11.0, "S", 1), T_(11.5, "S", 1), T_(12.0, "S", 3)])
    check(ag2["aligned"] == 3 and abs(ag2["agree"] - 0.75) < 1e-12 and ag2["sides"]["S"]["prefix"] == 2 and ag2["fork"]["index"] == 2
          and ag2["fork"]["live"]["n_opens"] == 3 and ag2["fork"]["twin"]["levels"] == 1, "agree: an extra twin cycle is a fork at the first cycle after the common start: %r" % ag2["fork"])
    ag3 = agree([L_(10.0, "L", 1), L_(11.0, "L", 3), L_(12.0, "L", 1)], [T_(10.0, "L", 1), T_(11.0, "L", 2), T_(12.0, "L", 1)])
    check(ag3["aligned"] == 2 and ag3["sides"]["L"]["prefix"] == 1 and ag3["fork"]["live"]["n_opens"] == 3 and ag3["fork"]["twin"]["levels"] == 2 and abs(ag3["agree"] - 2 / 3.0) < 1e-12, "agree: a depth that differs is a fork: %r" % ag3["fork"])
    ag4 = agree([L_(10.0, "L", 2), L_(10.0, "S", 1)], [T_(10.0, "L", 1), T_(10.0, "S", 1)])
    check(ag4["aligned"] == 1 and ag4["fork"]["side"] == "L" and ag4["sides"]["S"]["fork"] is None, "agree: the sides are aligned apart")
    ag5 = agree([L_(20.0, "L", 2), L_(10.0, "S", 4)], [T_(20.0, "L", 1), T_(10.0, "S", 1)])
    check(ag5["fork"]["side"] == "S" and ag5["aligned"] == 0, "agree: the first fork is the earliest in time over both sides: %r" % ag5["fork"])
    ag6 = agree([], [])
    check(ag6["agree"] == 0.0 and ag6["fork"] is None and np.isnan(ag6["open_lag"]["median"]) and ag6["close_lag"]["n"] == 0, "agree: nothing to compare")
    ag7 = agree([L_(10.0, "L", 2, tc=50.0, man=True)], [T_(10.0, "L", 2, tc=20.0)])
    check(ag7["close_lag"]["n"] == 0 and ag7["aligned"] == 1, "agree: a cycle the operator closed has no close time to compare")
    ag8 = agree([L_(10.0, "L", 2)], [T_(10.0, "L", 2, tc=20.0)])
    check(ag8["close_lag"]["n"] == 0, "agree: a cycle still open on one side has no close lag")
    ag10 = agree([L_(20.0, "L", 2), L_(10.0, "S", 2)], [T_(20.0, "L", 1), T_(30.0, "S", 1)])
    check(ag10["fork"]["side"] == "S" and ag10["aligned"] == 0, "agree: a fork is placed by the live cycle when there is one (10 before 20), not by the twin's later one: %r" % ag10["fork"]["side"])
    live_n = [L_(10.0 - 9 * s, "S", 1, tc=11.0 - 9 * s), L_(11.0, "S", 1, tc=12.0), L_(12.0 + 1 * s, "S", 1, tc=13.0 + 1 * s), L_(13.0 + 2 * s, "S", 1, tc=14.0 + 2 * s)]
    twin_n = [T_(10.0, "S", 1, tc=11.0), T_(11.0, "S", 1, tc=12.0), T_(12.0, "S", 1, tc=13.0), T_(13.0, "S", 1, tc=14.0)]
    ag11 = agree(live_n, twin_n)
    check(abs(ag11["open_lag"]["p90abs"] - 6.9) < 1e-6 and abs(ag11["close_lag"]["p90abs"] - 6.9) < 1e-6, "agree: the 90th percentile is of the lag's size, early or late: %r %r" % (ag11["open_lag"], ag11["close_lag"]))
    ag12 = agree([dict(L_(10.0, "L", 3), depth=1)], [T_(10.0, "L", 3)])
    check(ag12["live_opens"] == 3 and ag12["twin_opens"] == 3, "agree: the live positions are the opens of the cycle, not its largest simultaneous depth")
    ag9 = agree([L_(10.0, "L", 3)], [T_(10.0, "L", 3), T_(12.0, "L", 1)])
    check(ag9["fork"]["live"] is None and ag9["fork"]["twin"]["levels"] == 1 and ag9["sides"]["L"]["prefix"] == 1, "agree: the twin has a cycle the live bot never opened")
    p_, lo_, to_ = match_side([{"t_open": 1.0}, {"t_open": 5.0}], [{"t_open": 3.0}, {"t_open": 5.0}], s)
    check(len(p_) == 1 and len(lo_) == 1 and len(to_) == 1 and lo_[0]["t_open"] == 1.0 and to_[0]["t_open"] == 3.0, "match_side: the earlier one is unmatched, the walk resyncs")
    # the lag of the live fills behind the tape clock
    live_l = [L_(10.0 + 2.6 * s, tc=11.0 + 2.6 * s), L_(12.0 + 2.8 * s, n=2, tc=13.0), L_(15.0 + 3.4 * s, "S")]
    twin_l = [T_(10.0, tc=11.0), T_(12.0, n=2, tc=13.0), T_(15.0, "S")]
    sh_s, sh_n = estimate_shift(live_l, twin_l)
    check(sh_n == 3 and abs(sh_s - 2.8) < 1e-6, "estimate_shift: the median lag of 2.6, 2.8 and 3.4 s is 2.8: %r" % ((sh_s, sh_n),))
    check(estimate_shift([L_(10.0 + 30 * s)], [T_(10.0)]) == (0.0, 0), "estimate_shift: a 30 s gap is no pair in a 10 s window")
    check(estimate_shift([], []) == (0.0, 0), "estimate_shift: nothing to pair")
    def n_pairs(lv_, tw_):
        return sum(len(match_side([b for b in lv_ if b["side"] == sd], [c for c in tw_ if c["side"] == sd], 3 * s)[0]) for sd in ("L", "S"))
    lvs = shift_live({"baskets": live_l, "open_h": [10.0 + 2.8 * s], "x": 1}, sh_s * s)
    check(n_pairs(live_l, twin_l) == 2 and n_pairs(lvs["baskets"], twin_l) == 3, "shift_live: with the correction all three pair within 3 s, without it one is lost: %r %r" % (n_pairs(live_l, twin_l), n_pairs(lvs["baskets"], twin_l)))
    check(abs(lvs["open_h"][0] - 10.0) < 1e-9 and lvs["x"] == 1 and np.isnan(lvs["baskets"][2]["t_close"]), "shift_live: opening times move, other keys stay, an open cycle keeps nan")
    check(abs(lvs["baskets"][0]["t_close"] - (11.0 + 2.6 * s - sh_s * s)) < 1e-9, "shift_live: a closing time moves by the same lag")
    # how long the same cycles live
    import tempfile
    lv_l = [L_(10.0, "L", 2, tc=20.0), L_(30.0, "L", 1, tc=35.0), L_(40.0, "L", 1), L_(50.0, "L", 1, tc=60.0, man=True), L_(70.0, "L", 1)]
    tw_l = [T_(10.0, "L", 2, tc=20.0), T_(30.0, "L", 1, tc=36.0), T_(40.0, "L", 1, tc=45.0), T_(50.0, "L", 1, tc=62.0), T_(70.0, "L", 1, tc=82.0)]
    ls = life_stats(lv_l, tw_l)["L"]
    check(ls["pairs"] == 2 and abs(ls["live_mean"] - 7.5) < 1e-9 and abs(ls["twin_mean"] - 8.0) < 1e-9 and abs(ls["ratio"] - 15.0 / 16.0) < 1e-9 and abs(ls["diff_h"] + 1.0) < 1e-9,
          "life_stats: closed pairs only (an open cycle and a hand-closed one have no life), lives 10 and 5 against 10 and 6: %r" % ls)
    check(abs(ls["live_median"] - 7.5) < 1e-9 and abs(ls["twin_median"] - 8.0) < 1e-9, "life_stats: the median")
    l3 = life_stats([L_(10.0, "L", 1, tc=20.0), L_(30.0, "L", 1, tc=35.0), L_(40.0, "L", 1, tc=41.0)], [T_(10.0, "L", 1, tc=20.0), T_(30.0, "L", 1, tc=36.0), T_(40.0, "L", 1, tc=43.0)])["L"]
    check(abs(l3["live_median"] - 5.0) < 1e-9 and abs(l3["twin_median"] - 6.0) < 1e-9 and abs(l3["twin_mean"] - 19.0 / 3.0) < 1e-9 and abs(l3["live_mean"] - 16.0 / 3.0) < 1e-9, "life_stats: the median of three lives is the middle one, not the mean: %r" % l3)
    lf = life_stats([L_(10.0, "L", 1, tc=15.0), L_(20.0, "L", 3, tc=30.0), L_(40.0, "L", 1, tc=44.0)], [T_(10.0, "L", 1, tc=15.0), T_(20.0, "L", 2, tc=26.0), T_(40.0, "L", 1, tc=44.0)])["L"]
    check(lf["pairs"] == 1 and lf["live_mean"] == 5.0, "life_stats: only the common start of a side - after the first depth difference the cycles are not the same event: %r" % lf)
    lsd = life_stats([L_(10.0, "S", 1, tc=12.0)], [T_(10.0, "S", 1, tc=14.0)])
    check(lsd["S"]["pairs"] == 1 and abs(lsd["S"]["ratio"] - 0.5) < 1e-9 and lsd["L"] == {"pairs": 0}, "life_stats: the sides are kept apart, a side without pairs says so: %r" % lsd)
    check(life_stats([], []) == {"L": {"pairs": 0}, "S": {"pairs": 0}}, "life_stats: nothing to compare")
    both = life_stats([L_(10.0, "L", 2, tc=20.0), L_(5.0, "S", 1, tc=7.0)], [T_(10.0, "L", 2, tc=21.0), T_(5.0, "S", 1, tc=7.0)])
    check(both["L"]["pairs"] == 1 and abs(both["L"]["live_mean"] - 10.0) < 1e-9 and abs(both["L"]["twin_mean"] - 11.0) < 1e-9 and both["S"]["pairs"] == 1 and abs(both["S"]["ratio"] - 1.0) < 1e-9,
          "life_stats: both sides at once are paired side by side, not mixed: %r" % both)
    check(life_stats([L_(10.0, "L", 1, tc=15.0)], [T_(10.0, "L", 1)])["L"] == {"pairs": 0} and life_stats([L_(10.0, "L", 1)], [T_(10.0, "L", 1, tc=15.0)])["L"] == {"pairs": 0},
          "life_stats: a cycle that is open on either side has no life to compare")
    with tempfile.TemporaryDirectory() as td_:
        al = os.path.join(td_, "alerts.log")
        with io.open(al, "w", encoding="utf-8") as f_:
            f_.write("\n".join(["2026-09-07 04:20:06 [WARN] trade server link down (WAIT) - no restart storm, waiting",
                                "2026-09-07 04:20:07 [INFO] heartbeat: ticks=1",
                                "2026-09-08 10:00:00 [WARN] trade server link down (WAIT) - no restart storm, waiting",
                                "2026-09-09 10:00:00 [WARN] trade server link down (WAIT) - no restart storm, waiting",
                                "2026-09-10 10:00:00 [WARN] some other warning with link down in it",
                                "not a log line link down (WAIT)"]) + "\n")
        check(count_link_waits(al, dt.datetime(2026, 9, 7), dt.datetime(2026, 9, 9)) == 2, "count_link_waits: the windows inside the period only: %r" % count_link_waits(al, dt.datetime(2026, 9, 7), dt.datetime(2026, 9, 9)))
        check(count_link_waits(al, dt.datetime(2026, 9, 7, 4, 20, 6), dt.datetime(2026, 9, 7, 4, 20, 7)) == 1 and count_link_waits(al, dt.datetime(2026, 9, 7, 4, 20, 7), dt.datetime(2026, 9, 8)) == 0,
              "count_link_waits: the start of the period is in, the end is out")
        check(count_link_waits(al, dt.datetime(2026, 9, 1), dt.datetime(2026, 10, 1)) == 3, "count_link_waits: only the real WAIT lines count")
        check(count_link_waits(al, dt.datetime(2026, 9, 7, 4, 20, 0), dt.datetime(2026, 9, 7, 4, 20, 6)) == 0, "count_link_waits: a line exactly at the end of the period is out")
        check(count_link_waits(os.path.join(td_, "none.log"), dt.datetime(2026, 9, 1), dt.datetime(2026, 10, 1)) == 0, "count_link_waits: a missing log is zero")
    # whose bot, and where its manual closure is
    import tempfile as _tf
    with _tf.TemporaryDirectory() as td_m:
        al2 = os.path.join(td_m, "alerts.log")
        with io.open(al2, "w", encoding="utf-8") as f_:
            f_.write("\n".join(["2026-09-14 23:40:00 [INFO] heartbeat: ticks=1",
                                "2026-09-14 23:46:42 [INFO] reconcile: position #753197531 closed (manual) @ 1.6056",
                                "2026-09-14 23:46:43 [INFO] reconcile: position #753253819 closed (manual) @ 1.6056",
                                "2026-09-15 01:00:00 [INFO] reconcile: position #754 closed (manual) @ 1.6"]) + "\n")
        check(detect_manual_cut(al2) == dt.datetime(2026, 9, 14, 23, 46, 42), "detect_manual_cut: the FIRST manual closure line of the log: %r" % detect_manual_cut(al2))
        with io.open(al2, "w", encoding="utf-8") as f_:
            f_.write("2026-09-14 23:40:00 [WARN] reconcile: position #1 closed manually (manual) - adapting (M1)\n2026-09-14 23:41:00 [INFO] something closed (manual) elsewhere\n")
        check(detect_manual_cut(al2) is None, "detect_manual_cut: only the reconcile line of a closed position counts")
        check(detect_manual_cut(os.path.join(td_m, "none.log")) is None, "detect_manual_cut: a missing log has no moment")
    check(mini_paths("robo", "EURCAD") == (OUT_TXT, OUT_JSON) and mini_paths("robo", "eurcad") == (OUT_TXT, OUT_JSON), "mini_paths: the first bot keeps its report name")
    pa = mini_paths("alfa", "eurcad")
    check(pa[0].endswith("T556_twin_mini_alfa_EURCAD.txt") and pa[1].endswith("T556_twin_mini_alfa_EURCAD.json") and pa[0] != OUT_TXT, "mini_paths: another bot carries its broker and pair: %r" % (pa,))
    w0 = _who({})
    check(w0 == {"broker": "robo", "pair": "EURCAD", "state_dir": "C:/MT5Live/bot_state_robo_eurcad_t239", "family": "live_family_robo_eurcad.json"}, "_who: an old result means robo EURCAD: %r" % w0)
    w1 = _who({"who": {"broker": "alfa", "pair": "EURCAD", "state_dir": "C:" + chr(92) + "MT5Live" + chr(92) + "bot_state_alfa_eurcad_t239", "family": "live_family_alfa_eurcad.json"}})
    check(w1["state_dir"] == "C:/MT5Live/bot_state_alfa_eurcad_t239" and w1["broker"] == "alfa", "_who: the state folder is written with forward slashes: %r" % w1)
    # depth shares
    sh, hist = depth_shares([1, 1, 2, 3, 4, 5, 9])
    check(abs(sh - 4 / 7.0) < 1e-12 and hist == {"1": 2, "2": 1, "3-4": 2, "5+": 2}, "depth_shares")
    check(np.isnan(depth_shares([])[0]), "depth_shares: no cycles, no share")
    # alerts window
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        pth = os.path.join(td, "alerts.log")
        with io.open(pth, "w", encoding="utf-8") as f:
            f.write("2026-09-14 23:40:00 [INFO] far before\n2026-09-14 23:46:30 [INFO] near before\n2026-09-14 23:47:15 [INFO] at the moment\n"
                    "2026-09-14 23:48:00 [INFO] near after\n2026-09-14 23:55:00 [INFO] far after\nnot a log line\n")
        got = alerts_near(pth, dt.datetime(2026, 9, 14, 23, 47, 15), 60, 60)
        check(len(got) == 3 and "near before" in got[0] and "near after" in got[2], "alerts_near: the lines of the window: %r" % got)
        got2 = alerts_near(pth, dt.datetime(2026, 9, 14, 23, 47, 15), 100, 10)
        check(len(got2) == 2 and "near before" in got2[0] and "at the moment" in got2[1], "alerts_near: 100 s before and 10 s after the moment: %r" % got2)
        check(len(alerts_near(pth, dt.datetime(2026, 9, 14, 23, 47, 15), 1000, 1000, limit=2)) == 2, "alerts_near: the limit is a limit")
        check(alerts_near(os.path.join(td, "nothing.log"), dt.datetime(2026, 9, 14)) == [], "alerts_near: a missing file is an empty list")
    # the engines on a synthetic tape: plain == fast, and a cycle opens on the first tick (the harness is plumbed through)
    syn = _synthetic_tape(6000)
    inp2 = engine_inputs({"expected_spec": {"point": 1e-5, "digits": 5, "trade_contract_size": 100000.0}, "leverage": 500, "margin_hedged": 50000.0,
                          "settings": {}, "settings_buy": {"grid_step": 4, "take_proffit": 25}, "settings_sell": {"grid_step": 30, "take_proffit": 5}})
    rp, rf = run_plain(syn, inp2), run_fast(syn, inp2)
    rows_p, rows_f = cycle_rows(rp), cycle_rows(rf)
    check(len(rows_p) >= 2, "engines: the synthetic tape produces cycles")
    check(rows_identical(rows_p, rows_f)[0], "engines: the vectorised twin equals the plain engine on a synthetic tape")
    check(open_book(rp) == open_book(rf), "engines: the open book is identical")
    bk = open_book(rp)
    check(len(bk["L"]) == len(rp["long"].orders) and len(bk["S"]) == len(rp["short"].orders) and len(bk["L"]) != len(bk["S"]), "open_book: long positions are the long engine's, short the short engine's (the tape gives different counts): %r %r" % (len(bk["L"]), len(bk["S"])))
    first = min(rows_p, key=lambda r: r["t_open"])
    check(abs(first["t_open"] - hours_of(syn["time"].iloc[0])) < 1e-9, "engines: the first cycle opens on the first tick")
    # the lag from the first ticks only: live baskets made from the twin's own cycles, 2.5 s late
    live_syn = [{"side": r["side"], "t_open": r["t_open"] + 2.5 * s, "t_close": r["t_close"] + 2.5 * s, "n_opens": r["levels"], "depth": r["levels"], "manual": False} for r in rows_p]
    ps, pn = preliminary_shift(syn, inp2, live_syn, n_ticks=6000)
    check(pn >= 2 and abs(ps - 2.5) < 1e-6, "preliminary_shift: a live list 2.5 s behind the twin gives 2.5 s: %r" % ((ps, pn),))
    check(preliminary_shift(syn, inp2, [], n_ticks=6000) == (0.0, 0), "preliminary_shift: no live baskets, no shift")
    # the four-year part: paths, the card layout, the document as the T-555 reader sees it
    check(us_iso(np.datetime64("2026-09-07T00:05:12.732")) == "2026-09-07T00:05:12.732000" and us_iso(np.datetime64("2026-09-07T00:05:12")) == "2026-09-07T00:05:12.000000", "us_iso: always microseconds, 26 characters")
    check(us_iso(np.datetime64("2026-09-07T00:05:12.732", "ns")) == "2026-09-07T00:05:12.732000" and len(us_iso(np.datetime64("2026-09-07T00:05:12", "s"))) == 26, "us_iso: any unit")
    check(family_path("robo", "EURCAD", "/live").replace("\\", "/") == "/live/live_family_robo_eurcad.json", "family_path: the live family file of a broker and a pair")
    check(twin_path("eurcad", "/r").replace("\\", "/") == "/r/run_catalog/T556_TWIN_EURCAD/twin.json.gz", "twin_path: one document per pair, upper case")
    cy_short = [_Cyc(np.datetime64("2026-09-07T11:00:00.5"), np.datetime64("2026-09-07T12:00:00"), 2, True, 1.23456789, "tp"),
                _Cyc(np.datetime64("2026-09-07T00:05:12.7"), np.datetime64("2026-09-07T10:00:00"), 1, True, 0.5, "tp")]
    cy_long = [_Cyc(np.datetime64("2026-09-07T00:05:12.7"), None, 4, False, -2.0, None)]
    pay = cycles_payload({"short_cycles": cy_short, "long_cycles": cy_long})
    check([p["direction"] for p in pay] == [-1, 1, -1] and [p["levels"] for p in pay] == [1, 4, 2], "cycles_payload: opening order, ties short first, direction -1 short / +1 long: %r" % [(p["direction"], p["levels"]) for p in pay])
    check(pay[1]["closed"] is False and pay[1]["close_time"] is None and pay[0]["close_time"] == "2026-09-07T10:00:00.000000" and pay[2]["profit"] == 1.234568, "cycles_payload: an open cycle has no close time, profit is rounded to 6 digits: %r" % pay)
    check(all(isinstance(p["levels"], int) and isinstance(p["closed"], bool) for p in pay), "cycles_payload: plain python types (json-able)")
    import tempfile
    W4 = (dt.datetime(2022, 6, 1), dt.datetime(2026, 7, 15))
    with tempfile.TemporaryDirectory() as td:
        doc = twin_doc("eurcad", (dt.datetime(2022, 6, 1), dt.datetime(2026, 7, 15)), {"_file": "x.json", "magic": 771213}, "abc", 123456, "def", pay, 12.34, 456.78, "06.10.2026 00:00")
        check(doc["symbol"] == "EURCAD" and doc["window"] == ["2022-06-01", "2026-07-15"] and doc["payload"]["tick_count"] == 123456 and doc["payload"]["peak_memory_mb"] == 456.8
              and doc["payload"]["engine_seconds"] == 12.3 and doc["twin"]["family_sha256"] == "abc" and doc["payload"]["tick_cache_sha256"] == "def", "twin_doc: the study-card keys and what makes the run reproducible: %r" % list(doc["payload"]))
        check(twin_doc("eurcad", W4, {}, "a", 1, None, [], 1.0, None, "s")["payload"]["peak_memory_mb"] is None, "twin_doc: an unknown peak memory stays null")
        d2 = twin_doc("audcad", W4, {"_landing_lifted": True, "card": {"path": "run_catalog/c.json.gz"}, "_card_diff": {"buy": [], "sell": []}}, "a", 1, None, [], 1.0, None, "s")
        check(d2["twin"]["landing_lifted"] is True and d2["twin"]["card"] == "run_catalog/c.json.gz" and d2["twin"]["card_diff"] == {"buy": [], "sell": []}, "twin_doc: the landing and the card check are recorded: %r" % d2["twin"])
        check(doc["twin"]["landing_lifted"] is False, "twin_doc: a set that was not on landing says so")
        pth = os.path.join(td, "T556_TWIN_EURCAD", "twin.json.gz")
        write_doc(pth, doc)
        check(os.listdir(os.path.dirname(pth)) == ["twin.json.gz"], "write_doc: no temporary file is left behind: %r" % os.listdir(os.path.dirname(pth)))
        cy = T5.card_cycles(pth)
        check(cy["n"] == 3 and list(cy["levels"]) == [1.0, 4.0, 2.0] and list(cy["closed"]) == [True, False, True] and cy["period"] == ["2022-06-01", "2026-07-15"], "card_cycles reads the twin document as it reads a study card: %r" % cy["n"])
        check(abs(cy["open_h"][0] - hours_of(np.datetime64("2026-09-07T00:05:12.7"))) < 1e-9 and np.isnan(cy["close_h"][1]) and abs(cy["close_h"][0] - hours_of(np.datetime64("2026-09-07T10:00:00"))) < 1e-9,
              "card_cycles: hours on the tape clock, an open cycle has no close hour")
        write_doc(pth, dict(doc, key="again"))
        check(json.loads(gzip.open(pth, "rt", encoding="utf-8").read())["key"] == "again", "write_doc: an existing document is replaced")
    # the tape of a run document, and the gate that keeps the twin on the CARD's tape
    nominal = ["2022-06-01", "2026-07-15"]
    card_doc = {"test_runs": [{"period": ["2025-01-01", "2025-06-01"], "warnings": {"date_from": "2025-01-01T00:00:00", "date_to": "2025-06-22T00:00:00"}},
                              {"period": nominal, "_tick_count": 900, "tick_cache_sha256": "aa" * 32, "warnings": {"date_from": "2022-06-01T00:00:00", "date_to": "2026-07-28T00:00:00"}},
                              {"period": nominal, "_tick_count": 900, "tick_cache_sha256": "aa" * 32, "warnings": {"date_from": "2022-06-01T00:00:00", "date_to": "2026-07-28T00:00:00"}},
                              {"period": ["2025-01-01", "2025-02-01"], "_tick_count": 5, "tick_cache_sha256": "bb" * 32, "warnings": {"date_from": "2025-01-01T00:00:00", "date_to": "2025-02-01T00:00:00"}}]}
    ct_ = tape_of(card_doc)
    check(ct_ == {"ticks": 900, "sha": "aa" * 32, "date_from": "2022-06-01T00:00:00", "date_to": "2026-07-28T00:00:00", "period": nominal},
          "tape_of: a card's tape is its run with the most ticks and the window of the tape (warnings), the nominal period kept apart: %r" % ct_)
    study = {"window": nominal, "payload": {"tick_count": 77, "tick_cache_sha256": "cc" * 32, "date_from": "2022-06-01T00:00:00", "date_to": "2026-07-15T00:00:00", "cycles": []}}
    check(tape_of(study) == {"ticks": 77, "sha": "cc" * 32, "date_from": "2022-06-01T00:00:00", "date_to": "2026-07-15T00:00:00", "period": nominal}, "tape_of: a study document keeps its tape in the payload, its window is the period")
    check(tape_of({}) is None and tape_of(None) is None and tape_of({"test_runs": [{"x": 1}]}) is None and tape_of({"payload": {"tick_count": 0}}) is None and tape_of({"test_runs": ["x"]}) is None,
          "tape_of: what is not written down is None")
    check(tape_of({"test_runs": [{"_tick_count": 5, "tick_cache_sha256": "bb" * 32}]}) == {"ticks": 5, "sha": "bb" * 32, "date_from": None, "date_to": None, "period": None}, "tape_of: a run with no warnings still gives its count and checksum")
    ta = {"ticks": 900, "sha": "aa" * 32}
    check(tapes_equal(ta, dict(ta)) is True and tapes_equal(ta, dict(ta, sha="bb" * 32)) is False and tapes_equal(ta, dict(ta, ticks=901)) is False,
          "tapes_equal: the same count and checksum; another checksum or count is another tape")
    check(tapes_equal(ta, {"ticks": 900, "sha": None}) is True and tapes_equal({"ticks": 900}, ta) is True and tapes_equal(ta, {"ticks": 800}) is False,
          "tapes_equal: with a checksum on one side only the counts decide")
    check(tapes_equal(None, ta) is None and tapes_equal(ta, None) is None and tapes_equal({"ticks": 0}, ta) is None and tapes_equal({}, {}) is None, "tapes_equal: an unknown tape is None, not False")
    check(tape_text(ta) == "900 тиков (контрольная сумма aaaaaaaaaaaa)" and tape_text({"ticks": 5}) == "5 тиков (контрольной суммы нет)" and tape_text(None) == "не прочитана" and tape_text({"ticks": 0}) == "не прочитана",
          "tape_text: the count and a short checksum")
    tw_ = {"ticks": 900, "sha": "aa" * 32, "date_from": "2022-06-01T00:00:00", "date_to": "2026-07-28T00:00:00"}
    check(tape_refusal("EURCAD", tw_, ct_, False) is None, "tape_refusal: the card's own tape passes")
    rf = tape_refusal("EURCAD", dict(tw_, ticks=850, sha="covering:aaaa"), ct_, False)
    check(rf is not None and rf.startswith("ОТКАЗ: лента двойника EURCAD не равна ленте карточки") and "двойник 850 тиков (контрольная сумма covering:aaa)" in rf and "карточка 900 тиков (контрольная сумма aaaaaaaaaaaa)" in rf
          and "разница -50 тиков" in rf and "(2022-06-01 .. 2026-07-28)" in rf, "tape_refusal: another tape is refused with both tapes, the difference and the window: %r" % rf)
    check(tape_refusal("EURCAD", dict(tw_, sha="bb" * 32), ct_, False) is not None, "tape_refusal: the same count with another checksum is another tape")
    check(tape_refusal("EURCAD", dict(tw_, ticks=850), ct_, True) is None, "tape_refusal: --other-tape lets another tape through")
    rn = tape_refusal("EURCAD", tw_, None, False)
    check(rn is not None and "нет ленты" in rn and "--other-tape" in rn and tape_refusal("EURCAD", tw_, None, True) is None and tape_refusal("EURCAD", tw_, {"sha": "aa"}, False) is not None,
          "tape_refusal: a card with no tape cannot be matched, only --other-tape lets it through: %r" % rn)
    with tempfile.TemporaryDirectory() as td_l:
        pj = os.path.join(td_l, "c.json.gz")
        with gzip.open(pj, "wt", encoding="utf-8") as f_:
            json.dump(card_doc, f_)
        pp = os.path.join(td_l, "s.json")
        with io.open(pp, "w", encoding="utf-8") as f_:
            json.dump(study, f_)
        pb = os.path.join(td_l, "bad.json")
        with io.open(pb, "w", encoding="utf-8") as f_:
            f_.write("not json")
        check(tape_of(load_doc(pj)) == ct_ and tape_of(load_doc("c.json.gz", td_l)) == ct_ and tape_of(load_doc(pp)) == tape_of(study), "load_doc: gzip and plain JSON, absolute and relative to the root")
        check(load_doc(pb) is None and load_doc(os.path.join(td_l, "none.json")) is None, "load_doc: a missing or broken file is None")
    with tempfile.TemporaryDirectory() as td_p:
        cp = os.path.join(td_p, "card.json")
        with io.open(cp, "w", encoding="utf-8") as f_:
            json.dump(card_doc, f_)
        np_ = os.path.join(td_p, "notape.json")
        with io.open(np_, "w", encoding="utf-8") as f_:
            json.dump({"test_runs": [{"period": nominal}]}, f_)
        seen = []

        def fake_loader(sym, a, b, n=900):
            seen.append((sym, a, b))
            return [0] * n

        sums = []

        def fake_sum(sym, a, b, sha="aa" * 32):
            sums.append((sym, a, b))
            return sha
        tk, tp_, ctp, eq_ = pick_tape("eurcad", cp, None, False, fake_loader, fake_sum)
        card_win = [("EURCAD", dt.datetime(2022, 6, 1), dt.datetime(2026, 7, 28))]
        check(len(tk) == 900 and eq_ is True and ctp == ct_ and tp_["ticks"] == 900 and tp_["sha"] == "aa" * 32 and tp_["date_to"] == "2026-07-28T00:00:00" and tp_["date_from"] == "2022-06-01T00:00:00"
              and seen == card_win and sums == card_win, "pick_tape: no window - the card's own, the loader and the checksum get the upper-case pair and the card's window: %r %r" % (seen, sums))
        nw_ = os.path.join(td_p, "nowindow.json")
        with io.open(nw_, "w", encoding="utf-8") as f_:
            json.dump({"test_runs": [{"_tick_count": 5, "tick_cache_sha256": "bb" * 32}]}, f_)

        def refused(*a, **k):
            try:
                pick_tape(*a, **k)
            except SystemExit as e:
                return str(e)
            return None
        old_win = (dt.datetime(2022, 6, 1), dt.datetime(2026, 7, 15))
        rr = refused("EURCAD", cp, old_win, False, lambda s_, a, b: fake_loader(s_, a, b, 850), lambda s_, a, b: "covering:aa")
        check(rr is not None and "двойник 850 тиков" in rr and "карточка 900 тиков" in rr and "разница -50 тиков" in rr, "pick_tape: the nominal window (another tape) is refused with the numbers: %r" % rr)
        tk2, tp2, ct2, eq2 = pick_tape("EURCAD", cp, old_win, True, lambda s_, a, b: fake_loader(s_, a, b, 850), lambda s_, a, b: "covering:aa")
        check(len(tk2) == 850 and eq2 is False and tp2["date_to"] == "2026-07-15T00:00:00", "pick_tape: --other-tape lets it through and says the tape is not the card's")
        check(refused("EURCAD", cp, old_win, False, fake_loader, lambda s_, a, b: "bb" * 32) is not None, "pick_tape: the same count with another checksum is refused")
        rn2 = refused("EURCAD", np_, None, False, fake_loader, fake_sum)
        check(rn2 is not None and "нет ленты" in rn2 and "--other-tape" in rn2, "pick_tape: a card with no tape and no window given is refused: %r" % rn2)
        rn3 = refused("EURCAD", nw_, None, False, fake_loader, fake_sum)
        check(rn3 is not None and "нет ленты" in rn3, "pick_tape: a card that has the count and the checksum but no window cannot give the window: %r" % rn3)
        nh_ = os.path.join(td_p, "halfwindow.json")
        with io.open(nh_, "w", encoding="utf-8") as f_:
            json.dump({"test_runs": [{"_tick_count": 5, "tick_cache_sha256": "bb" * 32, "warnings": {"date_from": "2022-06-01T00:00:00"}}]}, f_)
        rn4 = refused("EURCAD", nh_, None, False, fake_loader, fake_sum)
        check(rn4 is not None and "нет ленты" in rn4, "pick_tape: half a window (only the start) is no window: %r" % rn4)
        tk3, tp3, ct3, eq3 = pick_tape("EURCAD", np_, old_win, True, fake_loader, fake_sum)
        check(ct3 is None and eq3 is None and len(tk3) == 900, "pick_tape: a card with no tape and --other-tape runs, the equality is unknown")
        check(refused("EURCAD", os.path.join(td_p, "missing.json"), None, False, fake_loader, fake_sum) is not None, "pick_tape: a missing card is refused")
        check(pick_tape("EURCAD", "card.json", None, False, fake_loader, fake_sum, root=td_p)[3] is True, "pick_tape: the card path is relative to the root")
    class FakeTicks:
        def __init__(self, n, last="2026-07-27T23:55:00"):
            self.n, self.last = n, last

        def __len__(self):
            return self.n

        def __getitem__(self, key):
            if key != "time":
                raise KeyError(key)
            return type("Col", (), {"values": np.array([np.datetime64("2026-01-01T00:00:00"), np.datetime64(self.last)])})()
    check(last_tick_time(FakeTicks(5)) == "2026-07-27T23:55:00" and last_tick_time([0, 0]) is None and last_tick_time(FakeTicks(0, "2026-07-15T08:04:29")) == "2026-07-15T08:04:29", "last_tick_time: the last time of the time column, None for a tape without one")
    with tempfile.TemporaryDirectory() as td_r:
        live_r = os.path.join(td_r, "live")
        os.makedirs(live_r)

        def put(name, obj):
            p_ = os.path.join(td_r, name)
            with io.open(p_, "w", encoding="utf-8") as f_:
                json.dump(obj, f_)
            return p_
        card_a = put("card_a.json", card_doc)
        card_n = put("card_n.json", {"test_runs": [{"period": nominal}]})
        for pr, cp_ in (("EURCAD", card_a), ("AUDCAD", card_n), ("EURUSD", card_a)):
            with io.open(os.path.join(live_r, "live_family_robo_%s.json" % pr.lower()), "w", encoding="utf-8") as f_:
                json.dump({"card": {"path": cp_}}, f_)

        syms = []

        def ldr(sym, a, b):
            syms.append(sym)
            if a != dt.datetime(2022, 6, 1):
                return FakeTicks(1)                         # every window must start where the card's tape starts
            if sym == "EURUSD":
                return FakeTicks(901)                       # another tape than the card's
            return FakeTicks(900 if b >= dt.datetime(2026, 7, 28) else 850)

        def csm(sym, a, b):
            return "aa" * 32 if b >= dt.datetime(2026, 7, 28) else "covering:aa"
        rows = tape_report_rows(("EURCAD", "AUDCAD", "EURUSD"), "robo", ldr, csm, live_r, td_r)
        r0, r1, r2 = rows
        check(r0["pair"] == "EURCAD" and r0["equal"] is True and r0["nominal_ticks"] == 850 and r0["tail_ticks"] == 50 and r0["last_tick"] == "2026-07-27T23:55:00" and r0["tape"]["ticks"] == 900 and r0["refusal"] is None
              and r0["card_tape"]["period"] == nominal, "tape_report_rows: the tape of the card, the ticks in the nominal window and the tail: %r" % {k: r0[k] for k in ("equal", "nominal_ticks", "tail_ticks")})
        check(r1["card_tape"] is None and "tape" not in r1 and r1["equal"] is None and r1["refusal"] is None, "tape_report_rows: a card with no tape is a row with no tape, not a crash")
        check(r2["refusal"] is not None and "лента двойника EURUSD не равна ленте карточки" in r2["refusal"] and "tape" not in r2, "tape_report_rows: a tape that differs from the card's is the row's refusal: %r" % r2["refusal"])
        rt = tape_report_render(rows, "06.10.2026 00:00")
        check("EURCAD: карточка" in rt and "период по карточке 2022-06-01 .. 2026-07-15; лента, на которой она считалась: окно 2022-06-01 .. 2026-07-28, 900 тиков (контрольная сумма aaaaaaaaaaaa), последний тик 2026-07-27T23:55:00" in rt
              and "в номинальном окне 850 тиков; хвост за концом периода 50 тиков (13.0 суток по последнему тику)" in rt and "лента двойника на окне карточки: РАВНА ленте карточки" in rt, "tape_report_render: the card line, the tail and the verdict: %r" % [x for x in rt.splitlines() if "хвост" in x])
        check("AUDCAD: карточка" in rt and "у карточки нет ленты в прогоне" in rt and "EURUSD: карточка" in rt and "лента на окне карточки не загрузилась так же, как у карточки: ОТКАЗ" in rt, "tape_report_render: a row with no tape and a refused row say so")
        check(syms == ["EURCAD", "EURCAD", "EURUSD"], "tape_report_rows: the loader gets the pair in upper case: twice for a pair that loads (card window, nominal window), once for a refused one, never for a card with no tape: %r" % syms)
        rows_lc = tape_report_rows(("eurcad",), "robo", ldr, csm, live_r, td_r)
        check(rows_lc[0]["equal"] is True and rows_lc[0]["pair"] == "eurcad" and all(x == x.upper() for x in syms), "tape_report_rows: a lower-case pair name works and the loader still gets it upper-case")
        card_p = put("card_p.json", {"test_runs": [{"_tick_count": 900, "tick_cache_sha256": "aa" * 32, "warnings": {"date_from": "2022-06-01T00:00:00", "date_to": "2026-07-28T00:00:00"}}]})
        with io.open(os.path.join(live_r, "live_family_robo_gbpusd.json"), "w", encoding="utf-8") as f_:
            json.dump({"card": {"path": card_p}}, f_)
        rows_np = tape_report_rows(("GBPUSD",), "robo", ldr, csm, live_r, td_r)
        check(rows_np[0]["card_tape"] is not None and "tape" not in rows_np[0] and rows_np[0]["refusal"] is None, "tape_report_rows: a card with the tape but no nominal period cannot be read against it: a row with no tape")
        rows_nt = tape_report_rows(("EURCAD",), "robo", lambda sym, a, b: FakeTicks(900, "2026-07-14T23:55:00"), csm, live_r, td_r)
        rn_ = tape_report_render(rows_nt, "06.10.2026 00:00")
        check(rows_nt[0]["tail_ticks"] == 0 and "хвоста нет (лента кончается в пределах периода)" in rn_ and "хвост за концом периода" not in rn_, "tape_report_render: no tail, no tail line")
        check("корзин" not in rt.lower() and not any(g in rt for g in [chr(c) for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)]) and rt.endswith("\n") and not rt.endswith("\n\n"), "tape_report_render: plain language, ASCII math, one closing newline")
    d3 = twin_doc("eurcad", W4, {"_file": "x.json"}, "a", 900, "aa" * 32, [], 1.0, None, "s", card_tape=ct_, tape_equal=True)
    check(d3["twin"]["card_tape"] == dict(ct_, equal=True) and d3["payload"]["tick_cache_sha256"] == "aa" * 32 and len(json.dumps(d3)) > 10, "twin_doc: the card's tape and the equality are written into the document")
    check(twin_doc("eurcad", W4, {}, "a", 1, None, [], 1.0, None, "s")["twin"]["card_tape"] is None and twin_doc("eurcad", W4, {}, "a", 1, None, [], 1.0, None, "s", card_tape=ct_)["twin"]["card_tape"]["equal"] is None,
          "twin_doc: no card tape is null, an unchecked equality is null")
    # T-555 section 2 with the twin as the reference
    def cyd(open_h, levels, close_after=10.0, closed=None):
        n = len(levels)
        o = np.array(open_h, dtype=float)
        cl = np.ones(n, dtype=bool) if closed is None else np.array(closed, dtype=bool)
        c = np.where(cl, o + close_after, np.nan)
        return {"open_h": o, "close_h": c, "levels": np.array(levels, dtype=float), "closed": cl, "period": None, "n": n}
    st = cycle_stats(cyd([0, 24, 48, 72, 96], [1, 1, 3, 2, 4]))
    check(st["cycles"] == 5 and abs(st["span_days"] - 4.0) < 1e-9 and abs(st["opens_per_day"] - 11 / 4.0) < 1e-9 and abs(st["deep"] - 0.4) < 1e-9 and abs(st["longest_flat_days"] - 14 / 24.0) < 1e-9,
          "cycle_stats: positions a day over the span of the openings, the share of deep cycles, the longest flat stretch: %r" % st)
    check(cycle_stats(cyd([0, 24], [3, 3]))["deep"] == 1.0 and cycle_stats(cyd([0, 24], [2, 2]))["deep"] == 0.0, "cycle_stats: deep means DEEP positions or more")
    check(abs(cycle_stats(cyd([0, 24, 60], [1, 1, 1]))["longest_flat_days"] - 26 / 24.0) < 1e-9, "cycle_stats: the LONGEST flat stretch (14 h and 26 h gaps): %r" % cycle_stats(cyd([0, 24, 60], [1, 1, 1]))["longest_flat_days"])
    jj = _jsonable({"a": np.array([1.0, float("nan")]), "b": np.int64(3), "c": (1, np.bool_(True)), "d": {1: np.float64("inf")}, "e": "x"})
    check(jj == {"a": [1.0, None], "b": 3, "c": [1, True], "d": {"1": None}, "e": "x"} and isinstance(jj["c"][1], bool), "_jsonable: arrays, numpy scalars, NaN and infinity, tuple keys as strings: %r" % jj)
    check(isinstance(jj["b"], int) and not isinstance(jj["b"], np.integer) and len(json.dumps(jj)) > 10, "_jsonable: a numpy integer becomes a python one (json.dumps would raise)")
    e0 = cycle_stats(cyd([], []))
    check(e0["cycles"] == 0 and e0["span_days"] == 0.0 and np.isnan(e0["opens_per_day"]) and np.isnan(e0["deep"]) and e0["longest_flat_days"] == 0.0, "cycle_stats: an empty list is nothing, not a crash: %r" % e0)
    check(cycle_stats(cyd([0, 24], [1, 1], closed=[True, False]))["longest_flat_days"] == 0.0, "cycle_stats: a cycle that never closed makes no flat stretch")

    def tab(pairs):
        return {sym: {"twin": {"opens_per_day": tw, "deep": dw, "cycles": 100, "span_days": 1500.0, "longest_flat_days": 3.0}, "twin_source": "run_catalog/T556_TWIN_%s/twin.json.gz" % sym,
                      "card": None if cd is None else {"opens_per_day": cd, "deep": dc, "cycles": 80, "span_days": 1500.0, "longest_flat_days": 5.0}, "card_source": "run_catalog/card_%s.json" % sym}
                for sym, (tw, cd, dw, dc) in pairs.items()}

    def fbot(pair, broker, p_opens, p_lo, p_hi, opd=7.5, lo=0.2, hi=0.25):
        return {"name": "live_family_%s_%s.json" % (broker, pair.lower()), "broker": broker, "pair": pair, "landing": False, "land_h": None, "a": h0, "b": h0 + 24 * 29, "days": 29.0,
                "opens_in": 217, "opens_per_day": opd, "baskets": 107, "closed": 105, "manual": 0, "open": 2, "deep_c": 20, "deep_o": 1, "unk_o": 0, "deep_lo": lo, "deep_hi": hi,
                "open_now": 16, "opens": 218, "closes": 191, "injected": 11, "orphans": 0, "hb_open": 16, "flat_days": 0.4, "flat_censored": False, "n_wal_extra": 0,
                "ref": {"source": "run_catalog/T556_TWIN_%s/twin.json.gz" % pair, "n_cycles": 5000, "n_win": 900, "n_cand": 1000, "opens": np.array([5.0, 6.0, 7.0]), "deep": np.array([0.1, 0.2, 0.3]),
                        "p_opens": p_opens, "band_opens": (2.0, 12.0), "p_deep_lo": p_lo, "p_deep_hi": p_hi, "band_deep": (0.05, 0.4), "p_flat": 0.5, "band_flat": (0.0, 3.0)}}
    ok_tab = tab({"EURCAD": (6.6, 5.5, 0.28, 0.23), "AUDCAD": (4.0, 3.2, 0.20, 0.15), "EURUSD": (2.4, 2.0, 0.12, 0.07)})     # ratios 1.20, 1.25, 1.20; deep +0.05 each
    R1 = {"stamp": "06.10.2026 00:00", "pairs": ["AUDCAD", "EURCAD", "EURUSD"], "table": ok_tab, "bots": [fbot("EURCAD", "robo", 0.7, 0.6, 0.7), fbot("EURCAD", "alfa", 0.5, 0.5, 0.55)]}
    v1 = behaviour_verdict(R1)
    check("направление (больше у всех) -> ПОПАЛ, полоса -> ПОПАЛ" in v1[0] and any("EURCAD: позиций в сутки двойник/карточка 1.20, доля глубоких двойник минус карточка +0.05" in x for x in v1), "behaviour_verdict (a): all pairs inside the band: %r" % v1[:2])
    v2 = behaviour_verdict(dict(R1, table=tab({"EURCAD": (8.8, 5.5, 0.28, 0.23), "AUDCAD": (4.0, 3.2, 0.20, 0.15)})))
    check("направление (больше у всех) -> ПОПАЛ, полоса -> МИМО" in v2[0], "behaviour_verdict (a): ratio 1.6 is more but outside the 10-40%% band: %r" % v2[0])
    v3 = behaviour_verdict(dict(R1, table=tab({"EURCAD": (5.0, 5.5, 0.28, 0.23), "AUDCAD": (4.0, 3.2, 0.20, 0.15)})))
    check("направление (больше у всех) -> МИМО, полоса -> МИМО" in v3[0], "behaviour_verdict (a): a pair where the twin opens less breaks the direction: %r" % v3[0])
    v4 = behaviour_verdict(dict(R1, table=tab({"EURCAD": (6.6, 5.5, 0.35, 0.23), "AUDCAD": (4.0, 3.2, 0.20, 0.15)})))
    check("направление (больше у всех) -> ПОПАЛ, полоса -> МИМО" in v4[0], "behaviour_verdict (a): a deep share 12 points higher is outside the 3-10 band: %r" % v4[0])
    v4b = behaviour_verdict(dict(R1, table=tab({"EURCAD": (6.6, 5.5, 0.21, 0.23), "AUDCAD": (4.0, 3.2, 0.20, 0.15)})))
    check("направление (больше у всех) -> МИМО" in v4b[0], "behaviour_verdict (a): more positions but a LOWER deep share breaks the direction: %r" % v4b[0])
    v5 = behaviour_verdict(dict(R1, table=tab({"EURCAD": (6.6, None, 0.28, 0.0)})))
    check(not any(x.startswith("(а)") for x in v5), "behaviour_verdict (a): pairs without a card list are not judged")
    check(any("(б) живой EURCAD robo" in x and "ВНУТРИ полосы 5-95% окон двойника; доля глубоких 0.20..0.25, процентиль 60..70 -> ВНУТРИ" in x for x in v1), "behaviour_verdict (b): the live bot inside both bands: %r" % v1[-2])
    v6 = behaviour_verdict(dict(R1, bots=[fbot("EURCAD", "robo", 0.02, 0.01, 0.03), fbot("EURCAD", "alfa", 0.5, 0.01, 0.5)]))
    check(any("robo" in x and "процентиль 2 -> ВНЕ полосы" in x and "процентиль 1..3 -> ВНЕ" in x for x in v6), "behaviour_verdict (b): below the band on both readings is outside: %r" % v6[-2])
    check(any("alfa" in x and "процентиль 1..50 -> ВНУТРИ" in x for x in v6), "behaviour_verdict (b): only one of the two deep readings outside is not outside (the same rule as T-555)")
    v7 = behaviour_verdict(dict(R1, bots=[fbot("AUDCAD", "robo", 0.5, 0.5, 0.5)]))
    check(any("(б) у живого EURCAD нет чтения против двойника" in x for x in v7), "behaviour_verdict (b): no EURCAD reading is said out loud")
    txt2 = behaviour_render(R1)
    check("ПРОИСХОЖДЕНИЕ:" in "\n".join(txt2.splitlines()[:8]), "behaviour_render: the provenance line stays inside the head (T-279)")
    check("EURCAD: двойник (run_catalog/T556_TWIN_EURCAD/twin.json.gz) циклов 100, позиций в сутки 6.60, доля циклов с 3+ позициями 0.28, самый длинный простой 3.0 сут" in txt2
          and "карточка (run_catalog/card_EURCAD.json) циклов 80, позиций в сутки 5.50, доля глубоких 0.23, самый длинный простой 5.0 сут; двойник/карточка по позициям 1.20" in txt2, "behaviour_render: the twin against the card per pair")
    check("эталон run_catalog/T556_TWIN_EURCAD/twin.json.gz (циклов 5000), окон 900 из 1000:" in txt2 and "позиций в сутки: живое 7.50, процентиль 70" in txt2, "behaviour_render: the bot blocks are T-555's, the reference is the twin")
    check("3. СУД ПРЕДСКАЗАНИЯ predict_1005d (по числам)" in txt2 and "ГРАНИЦА КОРПУСА" in txt2 and "корзин" not in txt2.lower(), "behaviour_render: the judgement, the limits, the plain-language rule")
    check("карточки со списком циклов нет" in behaviour_render(dict(R1, table=tab({"EURCAD": (6.6, None, 0.28, 0.0)}), pairs=["EURCAD"])), "behaviour_render: a pair without a card says so")
    cc = cyd([0, 24, 48, 72], [1, 2, 3, 4])
    cc["period"], cc["source"] = ["x", "y"], "src"
    c1, k1 = cut_before(cc, "1970-01-03")
    check(k1 == 2 and c1["n"] == 2 and list(c1["open_h"]) == [0.0, 24.0] and list(c1["levels"]) == [1.0, 2.0] and list(c1["closed"]) == [True, True] and list(c1["close_h"]) == [10.0, 34.0]
          and c1["period"] == ["x", "y"] and c1["source"] == "src" and cc["n"] == 4 and len(cc["open_h"]) == 4, "cut_before: the cycles opened before the date stay, the rest is counted, the input is not touched: %r" % ((c1["n"], k1),))
    c2, k2 = cut_before(cyd([0, 48], [1, 1]), "1970-01-03")
    check(k2 == 1 and c2["n"] == 1 and list(c2["open_h"]) == [0.0], "cut_before: a cycle opened exactly at midnight of the end date is cut")
    c3, k3 = cut_before(cc, None)
    check(c3 is cc and k3 == 0 and cut_before(cc, "")[1] == 0, "cut_before: no end date, nothing is cut")
    c4, k4 = cut_before(cc, "1970-01-03T23:59:59")
    check(k4 == 2 and c4["n"] == 2, "cut_before: only the date of the end counts")
    c5, k5 = cut_before(cyd([], []), "1970-01-03")
    check(k5 == 0 and c5["n"] == 0, "cut_before: an empty list stays empty")
    c6, k6 = cut_before(cyd([0, 24], [1, 1]), "1960-01-01")
    check(k6 == 2 and c6["n"] == 0 and len(c6["open_h"]) == 0, "cut_before: an end date before every cycle cuts them all")
    c7, k7 = cut_before(cyd([0, 24], [1, 1]), "2100-01-01")
    check(k7 == 0 and c7["n"] == 2, "cut_before: an end date after every cycle cuts none")
    t_cut = tab({"EURCAD": (6.6, 5.5, 0.28, 0.23)})
    t_cut["EURCAD"]["twin_cut"] = {"end": "2026-07-15", "cut": 41, "of": 5770}
    rcut = behaviour_render(dict(R1, table=t_cut, pairs=["EURCAD"]))
    check("двойник обрезан по концу периода карточки (2026-07-15): после этой даты движок карточки новые циклы не открывает, а ленту ведёт дальше; у двойника убрано 41 циклов из 5770" in rcut,
          "behaviour_render: the cut of the twin is named with the date and the counts")
    check("двойник обрезан по концу периода карточки" not in behaviour_render(dict(R1, table=tab({"EURCAD": (6.6, 5.5, 0.28, 0.23)}), pairs=["EURCAD"]))
          and "двойник обрезан по концу периода карточки" not in behaviour_render(dict(R1, table=dict(t_cut, EURCAD=dict(t_cut["EURCAD"], twin_cut={"end": None, "cut": 0, "of": 9})), pairs=["EURCAD"])),
          "behaviour_render: no cut, no line")
    t_eq = tab({"EURCAD": (6.6, 5.5, 0.28, 0.23)})
    t_eq["EURCAD"]["tapes"] = {"twin": {"ticks": 900, "sha": "aa" * 32}, "card": {"ticks": 900, "sha": None}, "equal": True}      # the card's text must not stand in for the twin's
    rq = behaviour_render(dict(R1, table=t_eq, pairs=["EURCAD"]))
    check("лента: двойник и карточка считались на ОДНОЙ ленте - 900 тиков (контрольная сумма aaaaaaaaaaaa)" in rq and "РАЗНЫЕ" not in rq and "ДОЛГ T-556" not in rq, "behaviour_render: an equal tape is said equal and no debt is named")
    t_ne = tab({"EURCAD": (6.6, 5.5, 0.28, 0.23)})
    t_ne["EURCAD"]["tapes"] = {"twin": {"ticks": 131097312, "sha": "covering:99b"}, "card": {"ticks": 132207688, "sha": "9" * 64}, "equal": False}
    rw = behaviour_render(dict(R1, table=t_ne, pairs=["EURCAD"]))
    check("лента: РАЗНЫЕ - двойник 131097312 тиков" in rw and "карточка 132207688 тиков" in rw and "разница -1110376 тиков" in rw and "ДОЛГ T-556" in rw,
          "behaviour_render: a different tape is shouted with both counts, the difference and the debt: %r" % [x for x in rw.splitlines() if "лента:" in x])
    t_u1 = tab({"EURCAD": (6.6, 5.5, 0.28, 0.23)})
    t_u1["EURCAD"]["tapes"] = {"twin": {"ticks": 900, "sha": None}, "card": None, "equal": None}
    t_u2 = tab({"EURCAD": (6.6, 5.5, 0.28, 0.23)})
    t_u2["EURCAD"]["tapes"] = {"twin": None, "card": {"ticks": 900}, "equal": None}
    ru1 = behaviour_render(dict(R1, table=t_u1, pairs=["EURCAD"]))
    ru2 = behaviour_render(dict(R1, table=t_u2, pairs=["EURCAD"]))
    ru3 = behaviour_render(dict(R1, table=tab({"EURCAD": (6.6, 5.5, 0.28, 0.23)}), pairs=["EURCAD"]))
    check("число тиков не прочитано у карточки" in ru1 and "число тиков не прочитано у двойника" in ru2 and "число тиков не прочитано у двойника" in ru3 and "ДОЛГ T-556" in ru1,
          "behaviour_render: an unreadable tape is named, with the side that lacks it")
    check(not any(g in txt2 for g in [chr(c) for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)]), "behaviour_render: ASCII math only")
    bs = behaviour_summary(R1)
    json.dumps(bs)
    check(bs["pairs"] == ["AUDCAD", "EURCAD", "EURUSD"] and "opens" not in bs["bots"][0]["ref"] and bs["bots"][0]["ref"]["p_opens"] == 0.7 and bs["verdict"] == v1, "behaviour_summary: json-able, the window arrays are left out")
    # the report renders from a synthetic result (no crash, the head carries the provenance line)
    cmp_a = agree([L_(10.0, "S", 1, tc=11.0), L_(12.0, "S", 3, tc=15.0)], [T_(10.0, "S", 1, tc=11.0), T_(11.0, "S", 1, tc=11.5), T_(12.0, "S", 3, tc=15.0)])
    cmp_b = agree([L_(1.0, "S", 1, tc=2.0)], [T_(1.0, "S", 1, tc=2.0)])
    R = {"stamp": "01.01.2026 00:00", "tape": {"ticks": 100, "first_h": h0, "last_h": h0 + 100.0, "cut_h": h0 + 40.0, "ticks_a": 40, "ticks_b": 60, "days_a": 40 / 24.0},
         "inputs": {"buy_step": 4, "buy_take": 25, "sell_step": 30, "sell_take": 5, "lot": 0.01, "pip": 1e-4},
         "shift": {"seconds": 2.6, "pairs": 40},
         "live": {"opens": 10, "closes": 8, "injected": 2, "open_now": 3, "n_rows": 10, "n_file": 9, "heartbeat": (2, 1), "injections": [], "n_baskets": 4},
         "seg": {"A": {"sec_plain": 1.0, "sec_fast": 0.1, "cycles": 3, "identical": True, "first_diff": None, "book": {"L": [(1, 1.6)], "S": []}, "book_fast_same": True,
                       "t_first": h0, "t_last": h0 + 40.0, "cmp": dict(cmp_a, fork_alerts=["2026-09-14 23:47:15 [INFO] at the fork"], live_opens_in=4), "manual_book": {"L": 9, "S": 2},
                       "deep_live": depth_shares([1, 3]), "deep_twin": depth_shares([1, 2])},
                 "B": {"sec_plain": 2.0, "sec_fast": 0.2, "cycles": 4, "identical": False, "first_diff": 2, "book": {"L": [], "S": [(1, 1.6)]}, "book_fast_same": False,
                       "t_first": h0 + 40.0, "t_last": h0 + 100.0, "cmp": dict(cmp_b, fork_alerts=[], live_opens_in=8), "days": 2.5,
                       "deep_live": depth_shares([1, 4]), "deep_twin": depth_shares([5])}}}
    txt = render(R)
    check("ПРОИСХОЖДЕНИЕ:" in "\n".join(txt.splitlines()[:8]), "render: the provenance line stays inside the head (T-279)")
    check("ПЕРВОЕ РАСХОЖДЕНИЕ ПО ГЛУБИНЕ" in txt and "цикл №2 (short): живой глубина 3" in txt and "двойник глубина 1" in txt and "alerts.log: 2026-09-14 23:47:15 [INFO] at the fork" in txt,
          "render: the first fork with both cycles and the alerts around it")
    check("совпало 2 циклов из 2 живых и 3 двойника (67%)" in txt and "short: живых 2, двойника 3, совпало 2, общее начало 1 циклов" in txt and "long: живых 0, двойника 0, совпало 0, общее начало 0 циклов" in txt, "render: the agreement lines")
    check("открытие - первая пара +0.0, медиана +0.0, последняя +0.0, 90-й процентиль по модулю 0.0; закрытие - медиана +0.0, 90-й процентиль по модулю 0.0 (по 2 парам)" in txt, "render: the timing line")
    check("КНИГА НА РАЗРЕЗЕ: двойник держал long 1 / short 0 позиций, живой бот перед ручным закрытием long 9 / short 2" in txt, "render: the book at the cut")
    check("расхождений по глубине нет" in txt and "РАЗНЫЕ (первое различие в цикле 2)" in txt and ", книги РАЗНЫЕ" in txt, "render: a segment without a fork, a non-identical fast run, different books")
    check("(в) открытий на ленте: двойник 6 против живых 12, отношение 0.50 -> МИМО" in txt, "render: the judged line: %r" % [ln for ln in txt.splitlines() if "(в)" in ln])
    def J(live_a, live_b, tw_a, tw_b):
        return judge({"seg": {"A": {"cmp": dict(cmp_a, live_opens_in=live_a, twin_opens=tw_a)}, "B": {"cmp": dict(cmp_b, live_opens_in=live_b, twin_opens=tw_b)}}})
    check("двойник 10 против живых 10, отношение 1.00 -> ПОПАЛ" in J(5, 5, 5, 5)[0], "judge: equal counts are inside the band")
    check("отношение 1.20 -> ПОПАЛ" in J(5, 5, 6, 6)[0] and "отношение 0.80 -> ПОПАЛ" in J(5, 5, 4, 4)[0], "judge: the band edges +-20% are inside")
    check("отношение 1.30 -> МИМО" in J(5, 5, 6, 7)[0] and "отношение 0.70 -> МИМО" in J(5, 5, 3, 4)[0], "judge: 30% off either way is outside")
    check("двойник 15 против живых 12, отношение 1.25 -> МИМО" in J(6, 6, 7, 8)[0], "judge: 25% off is outside the 20% band")
    check(not any("(в)" in ln for ln in J(0, 0, 3, 3)), "judge: no live opens, no ratio")
    check("СДВИГ ЧАСОВ: сделки живого бота позже тиков ленты на 2.60 с (медиана по 40 парам в первых 150 тыс. тиков, окно 10 с)" in txt, "render: the clock lag line")
    check("корзин" not in txt.lower(), "render: the plain-language rule (cycle, not basket)")
    hd0 = header_lines(R)
    check(hd0[0] == "T-556: СТАТИЧНЫЙ ДВОЙНИК ЖИВОГО НАБОРА EURCAD НА ЛЕНТЕ ЖИВОГО БОТА (МИНИ-ПРОГОН)" and "окно живая лента robo EURCAD " in hd0[1] and "источник C:/MT5Live/bot_state_robo_eurcad_t239 " in hd0[1]
          and "data/live_fills/robo, C:/MT5Live/live_family_robo_eurcad.json" in hd0[1], "header_lines: the text of the first bot is the old text: %r" % hd0[:2])
    Ra = dict(R, who={"broker": "alfa", "pair": "EURCAD", "state_dir": "C:/MT5Live/bot_state_alfa_eurcad_t239", "family": "live_family_alfa_eurcad.json"})
    hda = header_lines(Ra)
    check(hda[0] == "T-556: СТАТИЧНЫЙ ДВОЙНИК ЖИВОГО НАБОРА EURCAD, alfa НА ЛЕНТЕ ЖИВОГО БОТА (МИНИ-ПРОГОН)" and "окно живая лента alfa EURCAD " in hda[1] and "data/live_fills/alfa, C:/MT5Live/live_family_alfa_eurcad.json" in hda[1],
          "header_lines: another bot is named in the title and the provenance: %r" % hda[:2])
    check("(alfa EURCAD): прогон двойника" in render(Ra) and "(robo EURCAD): прогон двойника" in txt, "render: the closing limit names the bot")
    Rd = {"stamp": "06.10.2026 01:00", "tape": {"ticks": 100, "first_h": h0, "last_h": h0 + 100.0, "cut_h": h0 + 40.0}, "shift": {"seconds": 2.7, "pairs": 8},
          "seg": {"A": {"life": {"L": ls, "S": {"pairs": 0}}, "waits": 27, "days": 8.0, "cycles": (24, 25)}, "B": {"life": {"L": {"pairs": 0}, "S": lsd["S"]}, "waits": 22, "days": 21.0, "cycles": (83, 91)}}}
    td_txt = durations_render(Rd)
    td_alfa = durations_render(dict(Rd, who={"broker": "alfa", "pair": "EURCAD", "state_dir": "C:/MT5Live/bot_state_alfa_eurcad_t239", "family": "live_family_alfa_eurcad.json"}))
    check("окно живая лента alfa EURCAD " in td_alfa and "data/live_fills/alfa" in td_alfa and "окно живая лента robo EURCAD " in td_txt, "durations_render: the bot is named in the provenance")
    check("ПРОИСХОЖДЕНИЕ:" in "\n".join(td_txt.splitlines()[:8]), "durations_render: the provenance line stays inside the head (T-279)")
    check("окон потери связи бота ('trade server link down (WAIT)') 27 (3.4 в сутки)" in td_txt and "(1.0 в сутки)" in td_txt, "durations_render: the windows a day: %r" % [x for x in td_txt.splitlines() if "WAIT" in x][:2])
    check("long: пар 2; жизнь цикла в среднем живой 7.50 ч, двойник 8.00 ч (отношение 0.938, разница в сумме -1.0 ч); медиана живой 7.50 ч, двойник 8.00 ч" in td_txt, "durations_render: the life line")
    check("long: совпавших закрытых циклов нет" in td_txt and "short: пар 1; жизнь цикла в среднем живой 2.00 ч, двойник 4.00 ч (отношение 0.500" in td_txt, "durations_render: a side without pairs says so")
    check("корзин" not in td_txt.lower() and not any(g in td_txt for g in [chr(c) for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)]), "durations_render: plain language and ASCII math")
    ms = machine_summary(R)
    check("book" not in ms["seg"]["A"] and ms["seg"]["A"]["cmp"]["aligned"] == 2, "machine_summary: json-able, the raw book is left out")
    json.dumps(ms)
    ms_nan = machine_summary(dict(R, shift={"seconds": float("nan"), "pairs": 0}))
    check(ms_nan["shift"]["seconds"] is None and "NaN" not in json.dumps(ms_nan), "machine_summary: nan is written as null")
    mathglyphs = [chr(c) for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)]
    check(not any(g in txt for g in mathglyphs), "render: ASCII math only (no minus sign, multiplication sign, approx, le, ge, plus-minus)")
    # ---- twin_vs_card: the row, the hung cycle, the whole-tape rate, the folder scan
    b0 = hours_of(np.datetime64("2022-01-01"))

    def cyc(opens_d, closes_d, levels, closed):
        return {"open_h": np.array([b0 + 24.0 * x for x in opens_d]), "close_h": np.array([b0 + 24.0 * x if x is not None else np.nan for x in closes_d]), "levels": np.array(levels, dtype=float),
                "closed": np.array(closed), "period": None, "n": len(opens_d)}
    tw_c = cyc([0, 2, 4], [1, None, 5], [2, 3, 1], [True, False, True])
    cd_c = cyc(list(range(0, 100, 10)), [x + 1 for x in range(0, 100, 10)], [2] * 10, [True] * 10)
    cd_c["period"] = ("2022-01-01", "2022-04-11")
    doc_t = {"payload": {"tick_count": 100, "tick_cache_sha256": "x", "date_from": "2022-01-01T00:00:00", "date_to": "2022-04-11T00:00:00", "engine_seconds": 60.0, "peak_memory_mb": 3000.0,
                         "cycles": [{"direction": 1, "levels": 2, "open_time": "2022-01-01T00:00:00", "close_time": "2022-01-02T00:00:00", "closed": True, "profit": 5.0},
                                    {"direction": -1, "levels": 3, "open_time": "2022-01-03T00:00:00", "close_time": None, "closed": False, "profit": -40.0},
                                    {"direction": 1, "levels": 1, "open_time": "2022-01-05T00:00:00", "close_time": "2022-01-06T00:00:00", "closed": True, "profit": 1.0},
                                    {"direction": 1, "levels": 4, "open_time": "2022-01-01T00:00:00", "close_time": None, "closed": False, "profit": -10.0}]}, "window": ["2022-01-01", "2022-04-11"]}
    doc_c = {"test_runs": [{"_tick_count": 100, "tick_cache_sha256": "x", "warnings": {"date_from": "2022-01-01T00:00:00", "date_to": "2022-04-11T00:00:00"}, "period": ["2022-01-01", "2022-04-11"]}]}
    rw = twin_card_row("TST", tw_c, cd_c, doc_t, doc_c)
    check(abs(rw["twin"]["opens_per_day"] - 1.5) < 1e-9 and abs(rw["card"]["opens_per_day"] - 20.0 / 90.0) < 1e-9 and abs(rw["ratio_span"] - 1.5 / (20.0 / 90.0)) < 1e-9,
          "twin_card_row: positions a day on the span of the openings (6 positions over 4 days; 20 over 90) and their ratio")
    check(rw["twin_positions"] == 6.0 and rw["card_positions"] == 20.0 and abs(rw["ratio_positions"] - 0.3) < 1e-12 and abs(rw["tape_days"] - 100.0) < 1e-9
          and abs(rw["twin_per_day_tape"] - 0.06) < 1e-12 and abs(rw["card_per_day_tape"] - 0.2) < 1e-12, "twin_card_row: the totals of positions, their ratio and the rate per day of the WHOLE tape (6/100 against 20/100)")
    check(rw["last_open_twin"] == "2022-01-05" and rw["last_open_card"] == "2022-04-01" and rw["cut"] == 0 and rw["tapes_equal"] is True and rw["engine_seconds"] == 60.0 and rw["peak_mb"] == 3000.0,
          "twin_card_row: the date of the last cycle opened, nothing cut, the tapes equal, the engine time and the memory peak come from the document")
    check(len(rw["unclosed"]) == 2 and rw["unclosed"][0]["levels"] == 4 and rw["unclosed"][0]["direction"] == 1 and rw["unclosed"][0]["profit"] == -10.0 and abs(rw["unclosed"][0]["age_days"] - 100.0) < 1e-9
          and rw["unclosed"][1]["levels"] == 3 and rw["unclosed"][1]["direction"] == -1 and rw["unclosed"][1]["profit"] == -40.0 and abs(rw["unclosed"][1]["age_days"] - 98.0) < 1e-9 and unclosed_cycles(None) == [] and unclosed_cycles({"payload": {}}) == []
          and unclosed_cycles({"payload": {"cycles": [{"closed": False, "open_time": "2022-01-03T00:00:00"}]}})[0]["age_days"] is None,
          "unclosed_cycles: the cycles that never closed, OLDEST first, with side, levels, floating result and age to the end of the tape (100 and 98 days); a document with no cycles gives none; no end of the tape, no age")
    check(rw["stopped_days"] == 86 and twin_card_row("TST", cyc([0, 2, 90], [1, 3, 91], [1, 1, 1], [True, True, True]), cd_c, doc_t, doc_c)["stopped_days"] == 0 and twin_card_row("TST", tw_c, None, doc_t, None)["stopped_days"] is None,
          "twin_card_row: the twin stopped opening 86 days before the card's last opening (2022-01-05 against 2022-04-01), 0 days when both last opened on 2022-04-01; no card, no figure")
    cd_cut = dict(cd_c, period=("2022-01-01", "2022-01-04"))
    rcut = twin_card_row("TST", tw_c, cd_cut, doc_t, doc_c)
    check(rcut["cut"] == 1 and rcut["twin_positions"] == 5.0 and rcut["last_open_twin"] == "2022-01-03", "twin_card_row: the twin is cut at the day the card's period ends (one cycle opened on 2022-01-05 goes)")
    rno = twin_card_row("TST", tw_c, None, doc_t, None)
    check(rno["card"] is None and not np.isfinite(rno["ratio_span"]) and not np.isfinite(rno["ratio_positions"]) and rno["tapes_equal"] is None and rno["last_open_card"] is None and rno["twin_positions"] == 6.0,
          "twin_card_row: with no card the ratios are nan and the tape is unknown, the twin figures stay")
    check(twin_card_row("TST", tw_c, cd_c, doc_t, {"test_runs": [{"_tick_count": 99, "tick_cache_sha256": "x", "warnings": {"date_from": "2022-01-01T00:00:00", "date_to": "2022-04-11T00:00:00"}}]})["tapes_equal"] is False,
          "twin_card_row: a card tape with another tick count is not equal")
    check(last_open_date(cyc([], [], [], [])) is None and last_open_date(cyc([3, 7], [4, 8], [1, 1], [True, True])) == "2022-01-08", "last_open_date: the latest opening, None for an empty list")
    check(tape_days(doc_t) == 100.0 and tape_days({"payload": {"tick_count": 5}}) is None and tape_days(None) is None, "tape_days: date_to minus date_from, None when the document does not say")
    import tempfile
    with tempfile.TemporaryDirectory() as td_t:
        for nm_t, mk_t in (("T556_TWIN_ZZZ", True), ("T556_TWIN_AAA", True), ("T556_TWIN_EMPTY", False), ("T556_OTHER", True)):
            os.makedirs(os.path.join(td_t, "run_catalog", nm_t))
            if mk_t:
                with io.open(os.path.join(td_t, "run_catalog", nm_t, "twin.json.gz"), "wb") as fh:
                    fh.write(b"")
        check(twin_pairs(td_t) == ("AAA", "ZZZ") and twin_pairs(os.path.join(td_t, "nope")) == (), "twin_pairs: the folders T556_TWIN_<PAIR> that hold a twin document, sorted; none for a missing folder")
    txt_tvc = twin_vs_card_render({"stamp": "01.01.2000 00:00", "rows": [rw, rno, dict(rw, pair="HNG", unclosed=[])]})
    check("TST:" in txt_tvc and "позиций в сутки по размаху открытий: двойник 1.50, карточка 0.22, отношение 6.75; всего позиций на ленте: двойник 6, карточка 20, отношение 0.30; на сутки ленты (100 сут): двойник 0.06, карточка 0.20" in txt_tvc and "последний открытый цикл: двойник 2022-01-05, карточка 2022-04-01" in txt_tvc
          and "НЕ ЗАКРЫЛОСЬ циклов у двойника: 2; самый старый: покупки с 2022-01-01 (висит 100 сут к концу ленты), колен 4, плавающий результат -10 единиц счёта" in txt_tvc
          and "ВНИМАНИЕ: двойник перестал открывать циклы за 86 сут до последнего открытия карточки (последний цикл двойника 2022-01-05, карточки 2022-04-01)" in txt_tvc and "карточки со списком циклов нет" in txt_tvc
          and "двойник и карточка считались на ОДНОЙ ленте" in txt_tvc and "прогон двойника 1.0 мин, пик памяти 2.9 ГБ" in txt_tvc and "доля циклов с 3+ позициями: двойник 0.333, карточка 0.000 (разность +33.3 п.п.)" in txt_tvc,
          "twin_vs_card_render: the figures of a row stand in their words (ratio on the span, ratio of the totals, per day of the tape, the last opening, the hung cycle, the tape, the time and the memory, the deep share)")
    t_30 = twin_vs_card_render({"stamp": "x", "rows": [dict(rw, stopped_days=30, unclosed=[])]})
    t_31 = twin_vs_card_render({"stamp": "x", "rows": [dict(rw, stopped_days=31, unclosed=[])]})
    check("ВНИМАНИЕ" not in t_30 and "ВНИМАНИЕ: двойник перестал открывать циклы за 31 сут" in t_31 and STOPPED_DAYS == 30, "twin_vs_card_render: the warning that the twin stopped opening comes after 30 days, not at 30")
    check(not any(g in txt_tvc for g in mathglyphs) and txt_tvc.count("незакрытых циклов у двойника нет") == 1, "twin_vs_card_render: ASCII math only; a row with no hung cycle says so")
    check(txt_tvc.rstrip("\n").endswith(TVC_INPUT_DEBT) and "ВХОД ДВОЙНИКОВ (ДОЛГ T-556" in txt_tvc and "с неявным депозитом 10 000 без стоп-аута" in txt_tvc
          and "эталонный депозит 90 000" in txt_tvc and "ворот - задача T-556" in txt_tvc,
          "twin_vs_card_render: the report ends with the input debt (the implicit deposit 10 000 without a stop-out and the margin gate against the card's single path with 90 000), typed as a DEBT of T-556, not as a limit of the corpus")
    # the card-profile batch
    cmds_b = card_batch_commands(["nzdchf", "eurusd"])
    check(len(cmds_b) == 4 and [c[-2:] for c in cmds_b[:2]] == [["--schedule", "on"], ["--profile", "CARD"]] and cmds_b[0][cmds_b[0].index("--pair") + 1] == "NZDCHF" and cmds_b[2][cmds_b[2].index("--pair") + 1] == "EURUSD"
          and "--schedule" not in cmds_b[1] and all("--profile" in c and "CARD" in c and "--run" in c and c[0] == sys.executable for c in cmds_b) and len(card_batch_commands(["nzdchf", "eurusd"], controls=False)) == 2
          and all("--schedule" not in c for c in card_batch_commands(["nzdchf"], controls=False)),
          "card_batch_commands: per pair the control (schedule on) then the twin, pair in upper case; without controls the twins only")
    ran_b, logs_b = [], []

    class _Rc:
        def __init__(self, rc):
            self.returncode = rc

    cwds_b = []

    def runner_ok(cmd, cwd=None):
        ran_b.append(cmd)
        cwds_b.append(cwd)
        return _Rc(0)
    rc_ok = run_card_batch(["nzdchf", "eurusd"], True, logs_b.append, runner_ok)
    ran_ok = list(ran_b)
    ran_b.clear()

    def runner_bad(cmd, cwd=None):
        ran_b.append(cmd)
        return _Rc(3 if len(ran_b) == 2 else 0)
    logs_bad = []
    rc_bad = run_card_batch(["nzdchf", "eurusd"], True, logs_bad.append, runner_bad)
    check(rc_ok == 0 and len(ran_ok) == 4 and cwds_b == [ROOT] * 4 and logs_b[-1] == "[batch] done: NZDCHF EURUSD" and rc_bad == 3 and len(ran_b) == 2 and logs_bad[-1] == "[batch] STOPPED: exit 3",
          "run_card_batch: every command runs in order; a run that fails stops the batch with its exit code and nothing after it runs")
    # the account, the profiles and the card's own pipeline
    flags_nzdchf = ["--reference-deposit", "90000.0", "--grace-period-days", "21", "--direction", "both", "--check-stop-out", "--account-leverage", "500", "--stop-out-level-percent", "50.0",
                    "--truncate-at-stop-out", "--enable-swap", "--enable-commission", "--delay-min-ms", "0", "--delay-max-ms", "0"]
    kwc = card_trial_kwargs({"test_runs": [{"worker_flags": flags_nzdchf}]})
    check(kwc == {"reference_deposit": 90000.0, "grace_period_days": 21, "direction": "both", "check_stop_out": True, "account_leverage": 500, "stop_out_level_percent": 50.0,
                  "truncate_at_stop_out": True, "enable_swap": True, "enable_commission": True, "delay_min_ms": 0, "delay_max_ms": 0},
          "card_trial_kwargs: every flag of the card's long run becomes the keyword of run_one_trial with its type: %r" % (kwc,))
    check(type(kwc["account_leverage"]) is int and type(kwc["grace_period_days"]) is int and type(kwc["delay_min_ms"]) is int and type(kwc["delay_max_ms"]) is int and type(kwc["reference_deposit"]) is float
          and type(kwc["stop_out_level_percent"]) is float and type(kwc["direction"]) is str, "card_trial_kwargs: the whole numbers stay whole, the money and the percent are floats, the direction a word")
    refused_k = []
    for bad_flags in (["--reference-deposit", "1000", "--mystery-flag"], ["--reference-deposit"], ["--reference-deposit", "x"], ["--reference-deposit", "1000", "--grace-period-days", "2.5"]):
        try:
            card_trial_kwargs({"test_runs": [{"worker_flags": bad_flags}]})
            refused_k.append(None)
        except SystemExit as e_k:
            refused_k.append(str(e_k))
    check(all(refused_k) and "mystery" in refused_k[0] and "--reference-deposit" in refused_k[1] and "--reference-deposit" in refused_k[2] and "--grace-period-days" in refused_k[3],
          "card_trial_kwargs: a flag the twin cannot repeat, a flag without a value and a value of the wrong type are REFUSED by name")
    check(card_trial_kwargs(None) is None and card_trial_kwargs({}) is None and card_trial_kwargs({"test_runs": [{"deposit": 1.0}]}) is None and card_trial_kwargs({"test_runs": [{"worker_flags": ["--enable-swap"]}]}) is None
          and card_trial_kwargs({"test_runs": [{"worker_flags": "not a list"}]}) is None,
          "card_trial_kwargs: no card, no flags, flags that are not a list or no deposit: None")
    flags_eurcad = ["--interleaved", "--use-ledger-sweep", "--check-stop-out", "--truncate-at-stop-out", "--enable-swap", "--enable-commission", "--delay-min-ms", "0", "--delay-max-ms", "0",
                    "--account-leverage", "500", "--stop-out-level-percent", "50", "--reference-deposit", "90000", "--grace-period-days", "21"]
    kwe = card_trial_kwargs({"worker_flags": flags_eurcad})
    check(kwe is not None and kwe["use_interleaved"] is True and kwe["use_ledger_sweep"] is True and kwe["reference_deposit"] == 90000.0 and kwe["grace_period_days"] == 21 and "direction" not in kwe
          and card_trial_kwargs({"test_runs": [{"worker_flags": flags_nzdchf}], "worker_flags": flags_eurcad}) == kwc and "use_interleaved" not in kwc,
          "card_trial_kwargs: a study document keeps the flags at its top (the EURCAD control: interleaved route and ledger sweep), a card in test_runs[0]; the test run wins; the switches are named by the keyword of run_one_trial")
    fd_card = {"test_runs": [{"worker_flags": flags_nzdchf}]}
    fd_none = {"test_runs": [{"deposit": 1.0}]}
    fd_fallback = {"worker_flags": flags_eurcad}
    loaded_fd = []
    check(flags_document(fd_card, "NZDCHF", lambda pth: loaded_fd.append(pth)) is fd_card and loaded_fd == []
          and flags_document(fd_none, "NZDCHF", lambda pth: fd_fallback) is None and flags_document(None, "ZZZ", lambda pth: fd_fallback) is None
          and flags_document(fd_none, "EURCAD", lambda pth: fd_fallback) is fd_fallback and flags_document(fd_none, "eurcad", lambda pth: loaded_fd.append(pth) or fd_fallback) is fd_fallback
          and loaded_fd == [T5.CYCLE_FALLBACK["EURCAD"]] and flags_document(fd_none, "EURCAD", lambda pth: fd_none) is None,
          "flags_document: the card itself when it has flags, the full-window run of the same config (CYCLE_FALLBACK) when it has not, None when neither has them")
    ca = card_account({"test_runs": [{"worker_flags": flags_nzdchf}]})
    check(ca == {"deposit": 90000.0, "stop_out_level_percent": 50.0, "truncate_at_stop_out": True, "swap": True, "commission": True, "source": "card", "interleaved": False, "ledger_sweep": False},
          "card_account: the deposit, the stop-out, the truncation, the cost flags and the route of the card for the document: %r" % ca)
    cae = card_account({"worker_flags": flags_eurcad})
    check(cae["interleaved"] is True and cae["ledger_sweep"] is True and cae["deposit"] == 90000.0 and cae["stop_out_level_percent"] == 50.0, "card_account: the route of a study document (interleaved, ledger sweep) is recorded")
    ca2 = card_account({"test_runs": [{"worker_flags": ["--reference-deposit", "5000", "--stop-out-level-percent", "30.0"]}]})
    check(ca2["deposit"] == 5000.0 and ca2["stop_out_level_percent"] is None and ca2["swap"] is False and ca2["commission"] is False and ca2["truncate_at_stop_out"] is False,
          "card_account: the stop-out level counts only with --check-stop-out; no swap and no commission flag, no costs")
    cai = card_account({"test_runs": [{"worker_flags": ["--reference-deposit", "1000", "--interleaved"]}]})
    cas = card_account({"test_runs": [{"worker_flags": ["--reference-deposit", "1000", "--use-ledger-sweep"]}]})
    check(cai["interleaved"] is True and cai["ledger_sweep"] is False and cas["interleaved"] is False and cas["ledger_sweep"] is True and ca["interleaved"] is False and ca["ledger_sweep"] is False,
          "card_account: the interleaved route and the ledger sweep are read each on its own")
    ca3 = card_account({"test_runs": [{"worker_flags": ["--reference-deposit", "1000", "--enable-swap"]}]})
    ca4 = card_account({"test_runs": [{"worker_flags": ["--reference-deposit", "1000", "--enable-commission"]}]})
    check(ca3["swap"] is True and ca3["commission"] is False and ca4["swap"] is False and ca4["commission"] is True and ca3["source"] == "card",
          "card_account: the swap flag and the commission flag are read each on its own")
    check(card_account(None) is None and card_account({}) is None and card_account({"test_runs": [{"worker_flags": ["--enable-swap"]}]}) is None and card_account({"test_runs": [{"worker_flags": ["--reference-deposit", "x"]}]}) is None
          and card_account({"test_runs": [{"worker_flags": ["--reference-deposit", "1", "--mystery-flag"]}]}) is None,
          "card_account: no card, no deposit, a deposit that is not a number or a flag that cannot be repeated: None (the document then carries no account)")
    cfg_t = {"use_adx_gate": True, "x": 1}
    check(trial_config(cfg_t, "off") == {"use_adx_gate": False, "x": 1} and trial_config(cfg_t, "on") == {"use_adx_gate": True, "x": 1} and cfg_t == {"use_adx_gate": True, "x": 1}
          and trial_config(cfg_t, "on") is not cfg_t,
          "trial_config: the twin gets the ADX gate off, the control the card's config as it is, a copy either way")
    try:
        trial_config(cfg_t, "maybe")
        bad_sched = None
    except SystemExit as e_s:
        bad_sched = str(e_s)
    check(bad_sched is not None and "maybe" in bad_sched, "trial_config: an unknown schedule is refused by name")
    calls = []

    def fake_runner(config, symbol, d_from, d_to, **kw):
        calls.append((config, symbol, d_from, d_to, kw))
        return {"cycles": [], "tick_count": 5}
    card_fake = {"config": {"use_adx_gate": True, "x": 1}, "test_runs": [{"worker_flags": flags_nzdchf}]}
    win_t = (dt.datetime(2022, 6, 1), dt.datetime(2026, 7, 15))
    run_trial(card_fake, "nzdchf", win_t, "off", fake_runner)
    run_trial(card_fake, "nzdchf", win_t, "on", fake_runner)
    c_off, c_on = calls
    run_trial({"config": {"x": 1}, "test_runs": []}, "eurcad", win_t, "off", fake_runner, flags_doc=fd_fallback)
    check(calls[-1][4]["use_interleaved"] is True and calls[-1][4]["use_ledger_sweep"] is True and calls[-1][0] == {"x": 1, "use_adx_gate": False},
          "run_trial: the flags may come from another document than the config (EURCAD: the card's config, the control's flags)")
    del calls[2:]
    check(c_off[0] == {"use_adx_gate": False, "x": 1} and c_off[1] == "NZDCHF" and c_off[2] == win_t[0] and c_off[3] == win_t[1] and c_off[4]["static_mode"] is True and c_off[4]["require_cache"] is True
          and c_off[4]["reference_deposit"] == 90000.0 and c_off[4]["enable_swap"] is True and c_off[4]["enable_commission"] is True and c_off[4]["stop_out_level_percent"] == 50.0
          and c_off[4]["grace_period_days"] == 21 and c_off[4]["check_stop_out"] is True and c_off[4]["truncate_at_stop_out"] is True and c_off[4]["delay_max_ms"] == 0 and card_fake["config"]["use_adx_gate"] is True,
          "run_trial (twin): the card's config with the ADX gate off and static_mode, the pair in upper case, the card's window, require_cache and every flag of the card reach run_one_trial")
    check(c_on[0] == {"use_adx_gate": True, "x": 1} and c_on[4]["static_mode"] is False and c_on[4]["require_cache"] is True and c_on[4]["reference_deposit"] == 90000.0,
          "run_trial (control): the card's config as it is and no static_mode")
    try:
        run_trial({"config": {}, "test_runs": []}, "x", win_t, "off", fake_runner)
        no_flags = None
    except SystemExit as e_f:
        no_flags = str(e_f)
    check(no_flags is not None and "worker_flags" in no_flags and len(calls) == 2, "run_trial: a card without worker_flags is refused and nothing is run")
    cft = cycles_from_trial({"cycles": [
        {"direction": -1, "levels": 2, "open_time": "2022-06-16T10:31:11.042000000", "close_time": "2022-06-16T10:34:44.803000000", "profit": 7.642218825729954, "closed": True, "close_reason": "tp"},
        {"direction": 1, "levels": 15, "open_time": "2022-06-16T05:06:41.706000000", "close_time": None, "profit": -4488.50098754503, "closed": False, "close_reason": None},
        {"direction": 1, "levels": 3, "open_time": "2022-06-16T00:05:00.371000000", "close_time": "2022-06-16T02:54:24.014000000", "profit": 8.10942071269034, "closed": True, "close_reason": "tp"},
        {"direction": -1, "levels": 1, "open_time": "2022-06-16T00:05:00.371000000", "close_time": "2022-06-16T00:06:00.000000000", "profit": 1.0, "closed": True, "close_reason": "tp"},
        {"direction": 1, "levels": 1, "open_time": "2022-06-17T00:00:00.000000000", "close_time": "2022-06-17T01:00:00.000000000", "profit": 0.0, "closed": False, "close_reason": None}]})
    check([c["open_time"] for c in cft] == ["2022-06-16T00:05:00.371000", "2022-06-16T00:05:00.371000", "2022-06-16T05:06:41.706000", "2022-06-16T10:31:11.042000", "2022-06-17T00:00:00.000000"]
          and [c["levels"] for c in cft] == [1, 3, 15, 2, 1] and [c["direction"] for c in cft] == [-1, 1, 1, -1, 1] and [c["closed"] for c in cft] == [True, True, False, True, False]
          and cft[2]["close_time"] is None and cft[2]["close_reason"] is None and cft[4]["close_time"] is None
          and cft[0]["close_time"] == "2022-06-16T00:06:00.000000" and cft[1]["close_time"] == "2022-06-16T02:54:24.014000" and cft[3]["close_time"] == "2022-06-16T10:34:44.803000"
          and cft[1]["profit"] == 8.109421 and cft[2]["profit"] == -4488.500988 and cft[1]["close_reason"] == "tp"
          and cycles_from_trial({}) == [] and cycles_from_trial({"metrics": {"cycles": []}}) == [],
          "cycles_from_trial: the trial's cycles become study-card rows in opening order (a tie: the short first), times to the microsecond, a cycle that is not closed has no close time, the profit to six places")
    ag = cyc([0, 2, 4], [1, None, 5], [2, 3, 1], [True, False, True])
    ok_ag, txt_ag = cycles_agree(tw_c, ag)
    rev = {k: (v[::-1].copy() if hasattr(v, "copy") else v) for k, v in tw_c.items()}
    check(ok_ag and "все 3 циклов" in txt_ag and cycles_agree(tw_c, rev)[0], "cycles_agree: the same cycles agree, in whatever order they are listed")
    shifted = dict(tw_c, open_h=tw_c["open_h"] + np.array([0.0, 0.5, 0.0]))
    levels_d = dict(tw_c, levels=np.array([2.0, 3.0, 2.0]))
    closed_d = dict(tw_c, closed=np.array([True, True, True]))
    short_ag = cyc([0, 2], [1, None], [2, 3], [True, False])
    c_sh, c_lv, c_cl, c_n = cycles_compare(tw_c, shifted), cycles_compare(tw_c, levels_d), cycles_compare(tw_c, closed_d), cycles_compare(tw_c, short_ag)
    check(c_sh["unmatched_a"] == 1 and c_sh["unmatched_b"] == 1 and c_lv["unmatched_a"] == 1 and c_cl["unmatched_a"] == 1 and c_n["n_a"] == 3 and c_n["n_b"] == 2 and c_n["unmatched_a"] == 1
          and c_n["unmatched_b"] == 0 and c_sh["first"].startswith("первый цикл без пары: открыт 2022-01-03T00:00:00.000, колен 3") and cycles_compare(tw_c, ag)["unmatched_a"] == 0
          and cycles_compare(tw_c, ag)["first"] is None,
          "cycles_compare: a moved cycle, other levels, another closed flag and a missing cycle are each ONE cycle without a partner, not a shifted tail; an equal list has none: %r" % (c_sh,))
    check(not any(cycles_agree(tw_c, o)[0] for o in (shifted, levels_d, closed_d, short_ag)) and cycles_agree(tw_c, dict(tw_c, open_h=tw_c["open_h"] + 1e-7))[0]
          and cycles_agree(tw_c, dict(tw_c, open_h=tw_c["open_h"] - 1e-7))[0] and not cycles_agree(tw_c, dict(tw_c, open_h=tw_c["open_h"] + 1e-5))[0],
          "cycles_agree: another cycle, other levels, another closed flag or a shifted opening time (a millisecond is a difference, a tenth of one is not) are told apart")
    v_ex, t_ex = control_verdict(cycles_compare(tw_c, ag))
    v_nr, t_nr = control_verdict({"n_a": 1000, "n_b": 1000, "unmatched_a": 5, "unmatched_b": 4, "first": "первый цикл без пары: открыт X, колен 1"})
    v_br, t_br = control_verdict({"n_a": 1000, "n_b": 1000, "unmatched_a": 6, "unmatched_b": 6, "first": "первый цикл без пары: открыт X, колен 1"})
    v_nn, t_nn = control_verdict({"n_a": 999, "n_b": 1000, "unmatched_a": 0, "unmatched_b": 1, "first": None})
    v_xa = control_verdict({"n_a": 10, "n_b": 10, "unmatched_a": 1, "unmatched_b": 0, "first": "x"})[0]
    v_xb = control_verdict({"n_a": 10, "n_b": 10, "unmatched_a": 0, "unmatched_b": 1, "first": None})[0]
    check(v_ex == "exact" and t_ex == "совпали все 3 циклов: времена открытия до миллисекунды, колена, закрытость" and v_xa != "exact" and v_xb != "exact" and v_nr == "near" and "у 5 из 1000 циклов нет пары" in t_nr and "колен 1" in t_nr and v_br == "broken" and v_nn == "broken" and t_nn == "число циклов 999 против 1000"
          and NEAR_SHARE == 0.005,
          "control_verdict: exact when every cycle has its partner, near when the same number of cycles and at most half a percent of them have none, broken otherwise (another number of cycles at once)")
    rec_ex =control_record(cycles_compare(tw_c, ag), "card.json")
    rec_nr = control_record({"n_a": 1000, "n_b": 1000, "unmatched_a": 2, "unmatched_b": 2, "first": "первый цикл без пары: открыт X, колен 1"}, None)
    rec_br = control_record(cycles_compare(tw_c, shifted), "r")
    check(rec_ex["verdict"] == "exact" and rec_ex["equal"] is True and rec_ex["reference"] == "card.json" and rec_ex["n_a"] == 3 and rec_ex["unmatched_a"] == 0 and rec_ex["text"].startswith("совпали все 3 циклов")
          and rec_nr["verdict"] == "near" and rec_nr["equal"] is False and rec_nr["reference"] is None and rec_nr["unmatched_b"] == 2 and "у 2 из 1000" in rec_nr["text"]
          and rec_br["verdict"] == "broken" and rec_br["equal"] is False and rec_br["first"].startswith("первый цикл без пары") and rec_br["reference"] == "r"
          and set(CONTROL_WORDS) == {"exact", "near", "broken"} and CONTROL_WORDS["exact"] == "THE SAME CYCLES AS THE CARD" and CONTROL_WORDS["near"] == "NEARLY THE CARD'S CYCLES" and CONTROL_WORDS["broken"] == "NOT THE CARD'S CYCLES",
          "control_record: the counts, the verdict, 'equal' only for an exact repeat, the sentence and the reference ride into the document; each verdict has its words for the log")
    two = dict(tw_c, open_h=tw_c["open_h"] + np.array([0.5, 0.0, 0.5]))
    c_two = cycles_compare(tw_c, two)
    check(c_two["unmatched_a"] == 2 and c_two["unmatched_b"] == 2 and c_two["first"].startswith("первый цикл без пары: открыт 2022-01-01T00:00:00.000, колен 2"),
          "cycles_compare: of several cycles without a partner the EARLIEST is named, with its levels")
    many = 1000
    big_a = cyc(list(range(many)), [x + 0.5 for x in range(many)], [2] * many, [True] * many)
    big_1 = dict(big_a, open_h=big_a["open_h"] + np.where(np.arange(many) == 500, 0.25, 0.0))
    big_7 = dict(big_a, open_h=big_a["open_h"] + np.where(np.arange(many) % 143 == 0, 0.25, 0.0))
    ok_1, txt_1 = cycles_agree(big_a, big_1)
    ok_7, txt_7 = cycles_agree(big_a, big_7)
    v_1 = control_verdict(cycles_compare(big_a, big_1))[0]
    v_7 = control_verdict(cycles_compare(big_a, big_7))[0]
    check(ok_1 is False and v_1 == "near" and ok_7 is False and v_7 == "broken" and cycles_agree(big_a, dict(big_a))[0] and "у 1 из 1000" in txt_1,
          "cycles_agree: a thousand cycles with one moved are NOT the same cycles even though the verdict is 'near'; seven moved (0.7 percent) are 'broken'")
    check(twin_path("nzdchf", "/r", "CARD").replace("\\", "/") == "/r/run_catalog/T556_TWINC_NZDCHF/twin.json.gz" and twin_path("nzdchf", "/r").replace("\\", "/") == "/r/run_catalog/T556_TWIN_NZDCHF/twin.json.gz"
          and twin_path("nzdchf", "/r", "CARD", "on").replace("\\", "/") == "/r/run_catalog/T556_TWINC_NZDCHF/control.json.gz",
          "twin_path: the CARD profile has its own folder, its control its own file; the A0 documents are never overwritten by either")
    with tempfile.TemporaryDirectory() as td_p:
        for nm_p in ("T556_TWIN_AAA", "T556_TWINC_QQQ", "T556_TWINC_BBB"):
            os.makedirs(os.path.join(td_p, "run_catalog", nm_p))
            with io.open(os.path.join(td_p, "run_catalog", nm_p, "twin.json.gz"), "wb") as fh:
                fh.write(b"")
        check(twin_pairs(td_p) == ("AAA",) and twin_pairs(td_p, "CARD") == ("BBB", "QQQ"), "twin_pairs: each profile sees only its own folders")
    try:
        require_profile("ZZZ")
        bad_prof = None
    except SystemExit as e_p:
        bad_prof = str(e_p)
    check(bad_prof is not None and "ZZZ" in bad_prof and require_profile("A0") is None and require_profile("CARD") is None, "require_profile: an unknown profile is refused by name, the two known ones pass")
    wd = with_deposit({"deposit": 90000.0, "stop_out_level_percent": 50.0, "swap": True, "source": "card"}, 2000.0)
    check(with_deposit(None, None) is None and with_deposit(ca, None) is ca and wd == {"deposit": 2000.0, "stop_out_level_percent": 50.0, "swap": True, "source": "override"}
          and with_deposit(None, 5.0) == {"stop_out_level_percent": None, "deposit": 5.0, "source": "override"},
          "with_deposit: a deposit by hand replaces the profile's and is named 'override' (the engine's own account gets no stop-out); none given, nothing changes")
    rdef = run_fast(syn, inp2)
    check(rdef["account"] == {"deposit": DEFAULT_DEPOSIT, "stop_out_level_percent": None, "source": "engine default"} and DEFAULT_DEPOSIT == 10000.0,
          "run_fast_ticks: without an account the engine's own deposit and no stop-out are named in the result")
    acc90 = {"deposit": 90000.0, "stop_out_level_percent": 50.0, "source": "card"}
    r90 = run_fast(syn, inp2, acc90)
    check(r90["account"] == acc90 and rows_identical(cycle_rows(r90), cycle_rows(rdef))[0],
          "run_fast_ticks: an account given is named in the result and, where the margin gate does not bind, the cycles equal the default run")
    rtiny = run_fast(syn, inp2, {"deposit": 1.0, "stop_out_level_percent": None, "source": "test"})
    gct = gate_counts(rtiny)
    check(len(cycle_rows(rtiny)) < len(cycle_rows(rdef)) and sum((gct[sd] or {}).get("fo_margin_gate", 0) for sd in ("short", "long")) > 0,
          "run_fast_ticks: the deposit reaches the engine (a one-unit account opens fewer cycles) and the free-margin gate counts what it refused: %r" % (gct,))
    gcd = gate_counts(rdef)
    check(all(isinstance(gcd[sd], dict) for sd in ("short", "long")) and gate_counts({"short": object(), "long": None}) == {"short": None, "long": None},
          "gate_counts: a dict per side when the engine has the counter, None for a side without it")
    rso = run_fast(syn, inp2, {"deposit": 10000.0, "stop_out_level_percent": 1e9, "source": "test"})
    check(len(cycle_rows(rso)) < len(cycle_rows(rdef)), "run_fast_ticks: the stop-out level reaches the engine (an absurd level truncates the run at the first position: fewer cycles)")
    accd = {"deposit": 90000.0, "stop_out_level_percent": 50.0, "source": "card", "swap": True, "commission": True, "truncate_at_stop_out": True}
    w_d = (dt.datetime(2022, 6, 1), dt.datetime(2022, 6, 2))
    d_card = twin_doc("nzdchf", w_d, {"magic": 1}, "sha", 10, "t", [], 1.5, 2.0, "01.01.2000 00:00", account=accd, gate_denials=None, profile="CARD", schedule="off")
    d_ctl = twin_doc("nzdchf", w_d, {"magic": 1}, "sha", 10, "t", [], 1.5, 2.0, "01.01.2000 00:00", account=accd, gate_denials=None, profile="CARD", schedule="on")
    d_a0 = twin_doc("nzdchf", w_d, {"magic": 1}, "sha", 10, "t", [], 1.5, 2.0, "01.01.2000 00:00")
    check(d_card["twin"]["profile"] == "CARD" and d_card["twin"]["account"] == accd and d_card["twin"]["gate_denials"] is None and d_card["twin"]["schedule"] == "off"
          and d_card["twin"]["costs"] == "card flags: swap on, commission on, no pad, delay 0" and d_card["twin"]["script"].endswith("--run --pair NZDCHF --profile CARD")
          and d_card["twin"]["engine"] == "supervisor_worker.run_one_trial (the card's own single path), schedule off: use_adx_gate False, static_mode True"
          and d_ctl["twin"]["script"].endswith("--run --pair NZDCHF --profile CARD --schedule on") and d_ctl["twin"]["engine"].endswith("schedule on: use_adx_gate as the card has it, static_mode False")
          and d_a0["twin"]["profile"] == "A0" and d_a0["twin"]["account"] is None and d_a0["twin"]["costs"].startswith("none (A0)") and d_a0["twin"]["script"].endswith("--run --pair NZDCHF")
          and d_a0["twin"]["engine"].startswith("VectorizedTickGridEngine + run_interleaved_fast") and d_a0["twin"]["schedule"] is None,
          "twin_doc: the profile, the account, the schedule, the engine words and the cost text are written into the document; A0 keeps its old words")
    d_off = twin_doc("nzdchf", w_d, {"magic": 1}, "sha", 10, "t", [], 1.5, 2.0, "01.01.2000 00:00", account=dict(accd, swap=False, commission=False), profile="CARD", schedule="off")
    check(d_off["twin"]["costs"] == "card flags: swap off, commission off, no pad, delay 0", "twin_doc: a CARD-profile document says which cost flags the card did NOT have")
    d_gate = twin_doc("nzdchf", w_d, {"magic": 1}, "sha", 10, "t", [], 1.5, 2.0, "01.01.2000 00:00", account={"deposit": 10000.0, "stop_out_level_percent": None, "source": "engine default"},
                      gate_denials={"short": {"fo_margin_gate": 3}, "long": None})
    check(d_gate["twin"]["gate_denials"] == {"short": {"fo_margin_gate": 3}, "long": None} and d_gate["twin"]["account"]["source"] == "engine default" and d_gate["twin"]["profile"] == "A0",
          "twin_doc: an A0 document carries the gate counters of the interleaved engine and the account it ran on")
    row_a0 = dict(rw, account={"deposit": 10000.0, "stop_out_level_percent": None, "source": "override"}, gate_denials={"short": {"fo_margin_gate": 7}, "long": {"fo_margin_gate": 0}}, profile="A0", unclosed=[])
    row_card = dict(rw, account=accd, gate_denials=None, profile="CARD", unclosed=[])
    acc_il = dict(accd, interleaved=True, ledger_sweep=True)
    d_il = twin_doc("eurcad", w_d, {"magic": 1}, "sha", 10, "t", [], 1.5, 2.0, "01.01.2000 00:00", account=acc_il, gate_denials=None, profile="CARD", schedule="off")
    check(account_line(dict(row_card, account=acc_il)) == "   счёт двойника (card): депозит 90000, стоп-аут 50%; издержки: своп да, комиссия да, копилка; ворота маржи чередующегося пути карточки при её депозите"
          and d_il["twin"]["engine"] == "supervisor_worker.run_one_trial (the card's own interleaved path), schedule off: use_adx_gate False, static_mode True",
          "account_line and twin_doc: a card run on the interleaved route with the ledger sweep (the EURCAD control) says so")
    check(account_line(row_a0) == "   счёт двойника (override): депозит 10000, стоп-аут нет; отказов ворот маржи: покупки 0, продажи 7"
          and account_line(dict(row_a0, gate_denials=None)).endswith("покупки нет данных, продажи нет данных")
          and account_line(dict(row_a0, account=dict(row_a0["account"], source="engine default"), gate_denials={"short": {}, "long": {"x": 1}})) ==
          "   счёт двойника (engine default): депозит 10000, стоп-аут нет; отказов ворот маржи: покупки 0, продажи 0"
          and account_line(row_card) == "   счёт двойника (card): депозит 90000, стоп-аут 50%; издержки: своп да, комиссия да; ворот маржи на одиночном пути карточки нет"
          and account_line(rw) == "   счёт двойника в документе не записан (движок брал неявные 10 000 без стоп-аута)",
          "account_line: the deposit, the stop-out, the cost flags; the gate counters of both sides where the interleaved path has a gate, 'no gate' on the card's single path; a missing counter says so; a document without the account says so")
    doc_ta = dict(doc_t, twin={"account": accd, "gate_denials": None, "profile": "CARD"})
    rta = twin_card_row("TST", tw_c, cd_c, doc_ta, doc_c)
    check(rta["account"] == accd and rta["gate_denials"] is None and rta["profile"] == "CARD" and rw["account"] is None and rw["gate_denials"] is None and rw["profile"] is None
          and twin_card_row("TST", tw_c, cd_c, dict(doc_t, twin={"gate_denials": {"short": {"fo_margin_gate": 2}, "long": None}}), doc_c)["gate_denials"] == {"short": {"fo_margin_gate": 2}, "long": None},
          "twin_card_row: the account, the gate counters and the profile come from the twin document; an old document has none")
    ctl_ok = {"equal": True, "text": "совпали все 3 циклов", "reference": "x"}
    ctl_bad = {"equal": False, "text": "число циклов 3 против 2", "reference": "x"}
    ctl_near = {"equal": False, "verdict": "near", "text": "у 2 из 1000 циклов нет пары", "reference": "x"}
    rows_ctl = twin_vs_card_render({"stamp": "x", "rows": [dict(row_card, control=ctl_ok), dict(row_card, pair="BAD", control=ctl_bad), dict(row_card, pair="NON"), dict(row_a0, control=ctl_ok, unclosed=[]),
                                                           dict(row_card, pair="NEAR", control=ctl_near)], "profile": "CARD"})
    check("контроль маршрута (расписание карточки включено): ПОВТОРИЛ КАРТОЧКУ: совпали все 3 циклов" in rows_ctl and "контроль маршрута (расписание карточки включено): НЕ ПОВТОРИЛ КАРТОЧКУ: число циклов 3 против 2 (двойник этой пары не судится)" in rows_ctl
          and "контроль маршрута (расписание карточки включено): ПОЧТИ ПОВТОРИЛ КАРТОЧКУ: у 2 из 1000 циклов нет пары (двойник судится)" in rows_ctl
          and "контроль маршрута (расписание карточки включено): не считан" in rows_ctl and rows_ctl.count("контроль маршрута") == 4,
          "twin_vs_card_render: a CARD-profile row says whether the control repeated the card, did not, or was not run; a row of another profile says nothing of it")
    check(twin_card_row("TST", tw_c, cd_c, doc_t, doc_c, ctl_ok)["control"] == ctl_ok and twin_card_row("TST", tw_c, cd_c, doc_t, doc_c)["control"] is None, "twin_card_row: the control verdict of the pair rides in its row")
    t_acc = twin_vs_card_render({"stamp": "x", "rows": [row_card, dict(row_card, pair="HNG")], "profile": "CARD"})
    check(t_acc.count("счёт двойника (card): депозит 90000, стоп-аут 50%; издержки: своп да, комиссия да; ворот маржи на одиночном пути карточки нет") == 2,
          "twin_vs_card_render: every row carries its account line")
    t_mix = twin_vs_card_render({"stamp": "x", "rows": [row_card, dict(rw, unclosed=[])], "profile": "CARD"})
    check("ВХОД ДВОЙНИКОВ" not in t_acc and "ВХОД ДВОЙНИКОВ" in t_mix and t_mix.rstrip("\n").endswith(TVC_INPUT_DEBT) and "[ПРОФИЛЬ CARD]" in t_acc and "--vs-card --profile CARD" in t_acc
          and "Двойник - конвейер самой карточки" in t_acc and "идеальный брокер без издержек" not in t_acc and "идеальный брокер без издержек (A0)" in txt_tvc and "[ПРОФИЛЬ CARD]" not in txt_tvc,
          "twin_vs_card_render: the input debt is printed only while a row lacks the account; the CARD profile names itself, its limit paragraph speaks of the card's own pipeline, the A0 text is unchanged")
    if bad:
        print("t556_static_twin self-test: FAILED")
        for m in bad:
            print("  -", m)
        return 1
    print("t556_static_twin self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--mini", action="store_true", help="run the mini-run on the live tape of --broker --pair (default robo EURCAD)")
    ap.add_argument("--run", action="store_true", help="the four-year twin of --pair on the CARD's own tape (a heavy tick driver: heavy_gate.py --wait first)")
    ap.add_argument("--check-tape", action="store_true", help="load the card's tape of --pair, compare it with the twin's and stop (no engine run, nothing written)")
    ap.add_argument("--tape-report", action="store_true", help="the nominal period and the real tape of the cards of the twin pairs: writes docs/reports/T556_tape_check.txt (--no-write prints)")
    ap.add_argument("--other-tape", action="store_true", help="with --run: allow a tape that is not the card's (the difference is written into the document)")
    ap.add_argument("--durations", action="store_true", help="how long the same cycles live in the bot and in the twin: writes docs/reports/T556_twin_durations.txt")
    ap.add_argument("--behaviour", action="store_true", help="T-555 section 2 with the twin as the reference: writes docs/reports/T556_behaviour_vs_twin.{txt,json}")
    ap.add_argument("--vs-card", action="store_true", help="every pair with a twin document against its card on the same tape: writes docs/reports/T556_twin_vs_card.txt (--no-write prints)")
    ap.add_argument("--profile", choices=PROFILES, default="A0", help="with --run: A0 (default; the interleaved engine on an ideal broker: the reference of the LIVE bots) or CARD (the card's own pipeline with its worker_flags "
                    "and the schedule off; the document goes to run_catalog/T556_TWINC_<PAIR>); with --vs-card: which documents are read and which report is written")
    ap.add_argument("--schedule", choices=SCHEDULES, default="off", help="with --run --profile CARD: off (default) = the twin; on = the CONTROL, the card's config as it is, which must reproduce the card's cycles (the verdict goes into control.json.gz)")
    ap.add_argument("--batch", default=None, help="comma-separated pairs: the card-profile batch, per pair the control and then the twin, one run at a time (a driver for heavy_gate: every run counts as one heavy job)")
    ap.add_argument("--no-controls", action="store_true", help="with --batch: the twins only, without the controls")
    ap.add_argument("--deposit", type=float, default=None, help="with --run (profile A0 only): a deposit by hand instead of the engine's own (an experiment, e.g. the judged mini-run at a small deposit; the document says 'override')")
    ap.add_argument("--twin-root", default=ROOT, help="with --behaviour: the folder that holds run_catalog/T556_TWIN_<PAIR>/ (a smoke test with a partial twin; the default is the repository)")
    ap.add_argument("--pair", default="EURCAD", help="the pair (the live family JSON of --broker is the set)")
    ap.add_argument("--broker", default=BROKER, help="whose live bot: with --mini and --durations its tape, fills and JSON; with --run its JSON (the four-year cycles do not depend on the feed)")
    ap.add_argument("--from", dest="date_from", default=None, help="with --run: start of the tick window (default: the window of the card's own tape; goes with --to)")
    ap.add_argument("--to", dest="date_to", default=None, help="with --run: end of the tick window (default: the window of the card's own tape; goes with --from)")
    ap.add_argument("--out", default=None, help="with --run: where to write the study document (default run_catalog/T556_TWIN_<PAIR>/twin.json.gz)")
    ap.add_argument("--no-write", action="store_true", help="with --mini: print the report, write nothing")
    ap.add_argument("--ticks", type=int, default=None, help="with --mini: use only the first N ticks (a smoke test, the live part is cut to the same window)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.batch:
        return run_card_batch([x.strip() for x in a.batch.split(",") if x.strip()], controls=not a.no_controls)
    if a.durations:
        R = durations_run(broker=a.broker, pair=a.pair.upper())
        out_txt = DUR_TXT if (a.broker == BROKER and a.pair.upper() == "EURCAD") else os.path.join(ROOT, "docs", "reports", "T556_twin_durations_%s_%s.txt" % (a.broker, a.pair.upper()))
        if a.no_write:
            print(durations_render(R))
        else:
            with io.open(out_txt, "w", encoding="utf-8", newline="\n") as f:
                f.write(durations_render(R))
            print("written: %s" % os.path.relpath(out_txt, ROOT))
        return 0
    if a.tape_report:
        txt = tape_report_render(tape_report_rows())
        if a.no_write:
            print(txt)
        else:
            with io.open(TAPE_TXT, "w", encoding="utf-8", newline="\n") as f:
                f.write(txt)
            print("written: %s" % os.path.relpath(TAPE_TXT, ROOT))
        return 0
    if a.vs_card:
        txt = twin_vs_card_render(twin_vs_card(profile=a.profile))
        out_tvc = TVC_TXT if a.profile == "A0" else TVC_TXT_CARD
        if a.no_write:
            print(txt)
        else:
            with io.open(out_tvc, "w", encoding="utf-8", newline="\n") as f:
                f.write(txt)
            print("written: %s" % os.path.relpath(out_tvc, ROOT))
        return 0
    if a.behaviour:
        R = behaviour_vs_twin(twin_root=a.twin_root)
        if a.no_write or a.twin_root != ROOT:
            print(behaviour_render(R))
        else:
            with io.open(BEH_TXT, "w", encoding="utf-8", newline="\n") as f:
                f.write(behaviour_render(R))
            with io.open(BEH_JSON, "w", encoding="utf-8", newline="\n") as f:
                json.dump(behaviour_summary(R), f, ensure_ascii=False, indent=1)
                f.write("\n")
            print("written: %s, %s" % (os.path.relpath(BEH_TXT, ROOT), os.path.relpath(BEH_JSON, ROOT)))
        return 0
    if a.run or a.check_tape:
        if (a.date_from is None) != (a.date_to is None):
            ap.error("--from and --to go together")
        win = None if a.date_from is None else (dt.datetime.strptime(a.date_from, "%Y-%m-%d"), dt.datetime.strptime(a.date_to, "%Y-%m-%d"))
        run_twin(a.pair, a.broker, win, a.out, other_tape=a.other_tape, check_only=a.check_tape, profile=a.profile, deposit=a.deposit, schedule=a.schedule)
        return 0
    if not a.mini:
        ap.print_help()
        return 2
    R = mini_run(max_ticks=a.ticks, broker=a.broker, pair=a.pair.upper())
    if a.no_write or a.ticks:
        print(render(R))
    else:
        txt, js = mini_paths(a.broker, a.pair)
        write_outputs(R, txt, js)
        print("written: %s, %s" % (os.path.relpath(txt, ROOT), os.path.relpath(js, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
