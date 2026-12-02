# -*- coding: utf-8 -*-
"""KAMIKAZE bankroll study (user 2026-08-02): the lost cent-account XAUUSD
mode — huge multiplier (4-18), short step, hyper-frequent trading, tens of
$/hour on a $100 working deposit, frequent blowups. Questions: (1) is
there a parameter corner where this is a STABLE plus; (2) what is the
dispersion depth — how many $100 deposits of reserve does the strategy
need (poker-bankroll framing: each deposit is a buy-in, a stop-out is the
cost of a hand; stable plus == E[banked per epoch] > $100).

Mechanism: chained KOPILKA epochs. Each epoch starts a FRESH pair of
engines with deposit=$100 (ledger_sweep banks profit out continuously),
runs until margin stop-out (SO=50) or window end, then RESTARTS from the
next tick. Banked survives ruins; the bankroll walk is
cum_j(banked_j - 100) and its running minimum (in $100 units) IS the
required reserve. Ticks are loaded once (mmap) and epochs run on GROWING
slices (galloping: 10M ticks ≈ 7 weeks, doubled while an epoch survives
its slice) so N restarts cost O(total ticks), not O(N * window).

Related-but-different: the joker hypothesis pairs aggressive LOT with a
money guard on standard geometry; kamikaze pairs extreme MULT with
restart-after-ruin — the guard here IS the stop-out itself.

Deposit axis (user 2026-08-02): the buy-in size itself is a parameter —
if the typical adverse excursion is just deeper than $100, a slightly
fatter buy-in (120, 150...) may cut ruin frequency non-linearly; $500
buys 5x survival depth but each ruin burns 5 buy-ins. Scale note: at a
fixed base lot 0.01 the only thing that matters is deposit-per-lot, so
dep=500 @ lot 0.01 is the same physics as dep=100 @ lot 0.002.

  python -X utf8 scripts/xau_kamikaze.py --probe          # 1 config sanity
  python -X utf8 scripts/xau_kamikaze.py --grid           # 48 configs (RAM-gated serial)
  python -X utf8 scripts/xau_kamikaze.py --top 5 --deposits 120,150,200,300,500
  python -X utf8 scripts/xau_kamikaze.py --report
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import re
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))   # правило имени - общее
import kmk_key   # noqa: E402  - T-202: ОДНО правило имени на три вызывающих

SYMBOL = "XAUUSD"
# T-199 (02.09): the study generalised to FX. With --symbol the base
# geometry is a CHAMPION CARD (its config -> SupervisorConfig ->
# base_engine_settings per side, the same assembly the legs use), not the
# gold .set; step/tp then default to the champion's OWN per-side values
# ('champ' marker) and only the multiplier is swept. Cards land in
# run_catalog/KMK_<SYMBOL>/ with a symbol-prefixed key, gold keys unchanged.
BASE_CARD = None
# T-199 stage 2 (operator 02.09): PAUSE AFTER RUIN. The restart used to be
# the very next tick after the stop-out - the new buy-in re-enters the same
# trend that just killed the old one, which is where the "absorbing cliff"
# (T15: zero recoveries below 60% drawdown) and ruin STREAKS come from.
# PAUSE_HOURS shifts the next epoch's start by that many hours past the
# stop-out mark (0 = old behaviour, the control arm). Key tag _ph<H>.
PAUSE_HOURS = 0
# T-697 P3: the money machine of the epochs. "sweep" = the in-run sweep (the
# historic kamikaze default); "withdraw" = the ordinary balance inside the run,
# the piggy counted post-hoc over the merged cycles (the t457 re-judgement).
LEDGER_MODE = "sweep"
# T-199 (02.09, вопрос оператора «только мульт крутим?»): три оси, которые
# были зафиксированы молча и каждая по своей причине.
#   STEP_SCALE - множитель к ШАГУ чемпиона (per-side, асимметрия сохраняется).
#     Шаг чемпиона подобран под его же множитель ~1.2; ставить поверх него
#     мульт 25 значит гонять рассогласованную геометрию - шаг решает, дойдёт
#     ли цена до второго колена раньше разворота.
#   LOTS - базовый лот. Был прибит к 0.01 и перебивал чемпионский 0.02.
#     Ось ЭКВИВАЛЕНТНА депозиту (значим только депозит-на-лот), поэтому
#     служит КОНТРОЛЕМ этой эквивалентности, а не самостоятельной осью:
#     dep 1000/lot 0.01 обязан дать тот же EV%, что dep 10000/lot 0.1.
#   ML2_CORR идёт через --ml2 (колено, корр, стоп): у чемпиона корр
#     ПОЛОЖИТЕЛЬНАЯ (+0.04 buy), то есть множитель растёт с коленом - при
#     мульте 25 это гарантированный обрыв, и затухание надо мерить.
STEP_SCALE = None
LOTS = 0.01
# ОКНО ВЗРЫВА - пара mult_start/mult_stop, и она была зафиксирована МОЛЧА в
# самой неудачной комбинации: start брался из чемпиона (4-5, то есть первые
# четыре колена идут ПЛОСКИМ лотом и множитель включается только на пятом),
# а stop прибивался к 0 = «не замораживать никогда». Значит «мульт 25» на
# деле означал 0.01, 0.01, 0.01, 0.25, 6.25, 156 - взрыв начинается поздно и
# не кончается. Обе границы теперь оси: start решает, КОГДА начинается
# мартингейл, stop - когда он замирает на достигнутом лоте (единственная
# форма, при которой большой множитель вообще выживаем).
MULT_START = None
MULT_STOP = None
TP_SCALE = None
# ПОТОЛОК ЛОТА - настоящая ось «до каких пор растёт лестница». mult_stop ею
# НЕ является: он клампит аргумент фактора, а умножение продолжается, и без
# ярусов level2/3 на лот не влияет вовсе (сверено с движком и calc_lot.mqh
# 02.09). Камикадзе держал max_lot=10000, то есть потолок был снят вовсе.
# max_lot - КОЭФФИЦИЕНТ к базовому лоту, применяется ДО округления; кап
# меньше единицы при лоте 0.01 нормализуется в ноль и сторона перестаёт
# торговать (T-180), поэтому ось идёт в коэффициентах >= 1.
MAX_LOT = 10_000.0
DATE_FROM = datetime(2022, 6, 1)
DATE_TO = datetime(2026, 7, 28)
# CENT-ACCOUNT MODEL: the real setup is a 10,000-CENT deposit trading
# 0.01 CENT-lots. Engine lots granularity can't do 0.0001 real lots, so
# by capital-scale invariance (Phase 0's H) the model is deposit $10,000
# with 0.01 real lots - the SAME deposit/margin-per-knee ratio. One
# "buy-in" = $10k model = $100 real; every $ figure divides by 100 to
# read in real cents-account dollars. A $100/0.01-lot model (first probe)
# was WRONG: the margin gate cuts the ladder at knee 2-3, stop-outs
# almost never fire and an epoch drags over the whole window.
DEPOSIT = 10_000.0
# Buy-in size axis (user 2026-08-02, restored after the session crash):
# does a slightly larger deposit (120/200/500 real $) blow up several
# times less often? Model units = real cents-account dollars x100.
# OBJECTIVE (user): NOT long-run stability - MAXIMUM profit rate to ruin:
# net $/day = (banked - buyin*ruins)/days. Blowing 3x200 in a day while
# banking 1000 is +400/day and ranks accordingly.
DEPOSITS = [10_000.0, 12_000.0, 20_000.0, 50_000.0]
# Kamikaze epochs die in ~a day; the per-epoch cost is the slice PREPARE
# (spread/extremes over the slice), so the slice must match the epoch
# scale: 400k ticks ~ 2 gold days, galloping doubles it for survivors.
# (3M was ~14s prepare per DAILY epoch -> ~6h per card. Measured on FARMNODE.)
SLICE0 = 400_000

# T15: record the per-tick floating curve so an epoch's MAX DRAWDOWN can be
# measured. Off by default - the study's normal mode runs with
# collect_float_curve=False for speed, and every card written before
# 2026-08-06 has no usable drawdown in it. Turned on by --dd-telemetry.
DD_TELEMETRY = False
CATALOG = os.path.join(ROOT, "run_catalog", "XAU_KAMIKAZE")

STEPS = [20, 35, 50, 80]
MULTS = [4.0, 8.0, 12.0, 18.0]
TPS = [30, 60, 95]


WD_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def parse_mask(spec: str) -> dict:
    """'@file.json' or inline JSON. Weekly allowed windows in SERVER-time
    hours + optional news exclusion:
      {"mon": [[0,15]], "wed": [[0,24]], "thu": [[0,10],[11,24]],
       "no_news": true}
    Absent weekday = fully OFF. no_news subtracts FOMC/NFP/CPI brackets
    (python_bridge.news_windows, UTC->server +3h, +-1h DST pad)."""
    if spec.startswith("@"):
        spec = open(spec[1:], encoding="utf-8").read()
    raw = json.loads(spec)
    days = {k.lower()[:3]: v for k, v in raw.items() if k.lower()[:3] in WD_NAMES}
    if not days:
        raise SystemExit("mask has no weekday windows")
    return {"days": days, "no_news": bool(raw.get("no_news"))}


def mask_spans(mask: dict, t_all) -> list:
    """Mask -> merged [lo, hi) tick-index spans (skips slivers <2000 ticks)."""
    import numpy as np
    from datetime import time as _time, timedelta as _td
    d0 = t_all[0].astype("datetime64[s]").item()
    d1 = t_all[-1].astype("datetime64[s]").item()
    wins = []
    day = d0.date()
    while day <= d1.date():
        for h0, h1 in mask["days"].get(WD_NAMES[day.weekday()], []):
            base = datetime.combine(day, _time())
            wins.append([base + _td(hours=float(h0)), base + _td(hours=float(h1))])
        day += _td(days=1)
    if mask["no_news"]:
        from python_bridge import news_windows
        nsp = [(w0.astype("datetime64[s]").item() + _td(hours=2),
                w1.astype("datetime64[s]").item() + _td(hours=4))
               for w0, w1, _l in news_windows.windows(d0 - _td(days=2), d1 + _td(days=2))]
        cut = []
        for s, e in wins:
            parts = [[s, e]]
            for ns, ne in nsp:
                nxt = []
                for a, b in parts:
                    if ne <= a or ns >= b:
                        nxt.append([a, b])
                    else:   # overlap - keep the uncovered edges
                        if a < ns:
                            nxt.append([a, ns])
                        if ne < b:
                            nxt.append([ne, b])
                parts = nxt
            cut.extend(parts)
        wins = cut
    wins.sort()
    out = []
    for s, e in wins:
        lo = int(np.searchsorted(t_all, np.datetime64(s)))
        hi = int(np.searchsorted(t_all, np.datetime64(e)))
        if hi - lo >= 2000:
            out.append((lo, hi))
    return out


def epochs_for_config(cfg_over: dict, deposit: float = DEPOSIT,
                      max_orders: int | None = None,
                      leverage: int = 500, mask: dict | None = None,
                      ml2: tuple | None = None,
                      guard_pct: float | None = None,
                      daily_close: int | None = None) -> dict:
    import numpy as np
    from python_bridge import symbol_spec, tick_cache
    from python_bridge.set_converter import convert_file
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import AccountGuards, GateTimers
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

    spec = symbol_spec.load(SYMBOL)
    pip = tick_cache.load_pip_size(SYMBOL)
    full = tick_cache.load_or_fetch_mmap(SYMBOL, DATE_FROM, DATE_TO, require_cache=True)
    t_all = full["time"].values
    b_all = full["bid"].values
    a_all = full["ask"].values
    n = len(t_all)
    if BASE_CARD:
        # T-199: base = the symbol's champion card, assembled exactly as the
        # judge's legs assemble it (config.py base_engine_settings), so the
        # only thing that differs from a family leg is the mult sweep.
        import dataclasses as _dc
        from python_bridge.config import SupervisorConfig
        with open(BASE_CARD, encoding="utf-8") as _f:
            _cfg = json.load(_f).get("config") or {}
        _names = {f.name for f in _dc.fields(SupervisorConfig)}
        _sc = SupervisorConfig(symbol=SYMBOL,
                               **{k: v for k, v in _cfg.items() if k in _names})
        base_long = _sc.base_engine_settings("buy", t_all[n - 1])
        base_short = _sc.base_engine_settings("sell", t_all[n - 1])
    else:
        conv = convert_file(os.path.join(ROOT, "sets", "xau_study", "xau6.set"), strict=False)
        base_long, base_short = conv.long_settings, conv.short_settings

    def make(is_buy, gates):
        base = base_long if is_buy else base_short
        # K2 decoupling axis: max_open_orders is a PER-SIDE ladder-depth cap
        # (engine enforces it at knee-add time) - it fixes exposure so extra
        # deposit buys ONLY survival buffer, not deeper knees
        extra = {"max_open_orders": max_orders} if max_orders else {}
        if daily_close is not None:
            # T22 CLEAN TEST (2026-08-06). Calendar masks improved per-cycle
            # economics a lot (-0.530 -> -0.288 daily, -0.247 four times a
            # day), but they cannot say WHY: every mask window drops an hour
            # at its boundary, and the daily one drops 23:00-24:00 - the
            # rollover hour, where the spread widens. So "forced closure
            # helps" and "not trading the expensive hour helps" are
            # inseparable there. This is the EA's own daily flat-out
            # (CloseAllOrders_EveryDay_Hour): it closes everything at the
            # given hour WITHOUT stopping trading, which isolates the
            # liquidation effect on its own.
            # the ENGINE dataclass takes ONE tuple field, not the two
            # scalars SupervisorConfig uses - a TypeError on the first
            # run said so within a minute (2026-08-06)
            extra.update(close_all_orders_daily_time=(int(daily_close), 0))
        if ml2:
            # K3 lot-profile axis, EA-native (vendor table: MultLevel2/
            # MultCorr/MultStop): from knee K the mult is corrected by
            # corr PER KNEE (negative = taper); stop freezes it after
            extra.update(multi_lots_level2=int(ml2[0]),
                         multi_lots_level2_corr=float(ml2[1]),
                         mult_stop=int(ml2[2]) if len(ml2) > 2 else 0)
        # MULT_STOP ИДЁТ ЧЕРЕЗ `extra`, А НЕ ОТДЕЛЬНЫМ КЛЮЧОМ, и это не
        # оформление. Блок ml2 выше кладёт `mult_stop` в extra (третий элемент
        # тройки), а ниже он же передавался явным аргументом - и любая клетка,
        # где корреляция сочетается со стопом мульта, падала с
        # `dataclasses.replace() got multiple values for keyword argument
        # 'mult_stop'`. Три строки плана скрининга умерли так МОЛЧА: лог на
        # ферме есть, значит пусковик их вечно пропускает, а сборщик ждёт
        # карточек, которые не придут (найдено 03.09, скрининг стоял на 5 из
        # 12 половину суток).
        # СТАРШИНСТВО ЯВНОЕ: ось --mult-stop перебивает третий элемент ml2;
        # без неё действует значение из тройки; без обеих - 0 для карточки
        # чемпиона (лестницу кончает стоп-аут, не заморозка колена) или
        # значение базы для золотого .set.
        if MULT_STOP is not None:
            extra["mult_stop"] = int(MULT_STOP)
        elif "mult_stop" not in extra:
            extra["mult_stop"] = 0 if BASE_CARD else base.mult_stop
        # T-199: step/tp None = keep the base's OWN per-side value (a champion
        # is asymmetric: EURGBP buy 15/40 vs sell 23/17).
        s = dataclasses.replace(
            base, final_stop_trading=t_all[n - 1], candles_for_open_first_order=0,
            grid_step=(round(base.grid_step * STEP_SCALE)
                       if (cfg_over["step"] is None and STEP_SCALE)
                       else (base.grid_step if cfg_over["step"] is None
                             else cfg_over["step"])),
            take_proffit=(round(base.take_proffit * TP_SCALE)
                          if (cfg_over["tp"] is None and TP_SCALE)
                          else (base.take_proffit if cfg_over["tp"] is None
                                else cfg_over["tp"])),
            multi_lots_factor=cfg_over["mult"], lots=LOTS,
            # mult_start_base конфига зовётся multi_lots_level1 в движке
            # (config.py:322, EA-имя MultStart); полоса поиска 2..8
            **({"multi_lots_level1": int(MULT_START)} if MULT_START else {}),
            # max_lot is a COEFFICIENT x base lot (settings.py:141). Default
            # is a huge cap so the margin stop-out ends the ladder; as an AXIS
            # it is the real "ladder plateau" lever (T-199).
            max_lot=MAX_LOT, **extra,
        )
        return VectorizedTickGridEngine(
            s, pip_size=pip, contract_size=spec.usd_per_unit_per_lot, is_buy=is_buy,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=leverage, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            margin_hedged=spec.margin_hedged or None,
            first_order_bars=None, collect_float_curve=DD_TELEMETRY,
            point_size=spec.point,
        )

    # calendar mask (K4): spans of allowed tick indices. Outside a span
    # nothing trades; a ladder alive at span end is cut exactly like at
    # window end (ticks stop -> banked + active_left, NOT a ruin) - the
    # "session trader" model, same accounting the study already uses.
    spans = mask_spans(mask, t_all) if mask else [(0, n)]
    epochs = []
    # depth histogram (user 2026-08-03 "танцевать где музыка громче"):
    # closes and banked profit by ladder depth, aggregated over the card
    hist_n: dict = {}
    hist_p: dict = {}
    cyc_dump: list = []
    for lo, hi_s in spans:
        i0 = lo
        while i0 < hi_s - 1000:
            sl = SLICE0
            while True:
                hi = min(hi_s, i0 + sl)
                ticks = tick_cache.TickArrays(t_all[i0:hi], b_all[i0:hi], a_all[i0:hi])
                gates = GateTimers()
                se, le = make(False, gates), make(True, gates)
                # K3 guard arm: voluntary close-all at -guard_pct% of the
                # buy-in (both baskets realize the loss, trading continues;
                # the epoch still ends only on a true margin stop-out)
                guards = (AccountGuards(close_all_by_drawdown_money=
                                        deposit * guard_pct / 100.0)
                          if guard_pct else None)
                sc, lc = run_interleaved_fast(se, le, ticks, account_guards=guards,
                                              deposit=deposit,
                                              stop_out_level_percent=50.0,
                                              ledger_sweep=(LEDGER_MODE == "sweep"))
                so = se.stopped_out_at
                if so is not None or hi >= hi_s:
                    break
                sl *= 2  # survived the slice - rerun the epoch on a longer one
            if LEDGER_MODE == "sweep":
                banked = float(se.ledger_withdrawn)
                active = float(se.ledger_active_balance)
            else:
                # T-697 P3: the piggy counted post-hoc over the merged cycles
                # (the t457 recipe - the same rule as t268's tp mode)
                from python_bridge.engine.ledger import run_withdrawal
                merged = sorted((list(sc) + list(lc)),
                                key=lambda c: c.close_time)
                steps = run_withdrawal(merged, deposit)
                banked = float(steps[-1].withdrawn_profit)
                active = float(deposit + se.realized_total + le.realized_total)
            # T15 (идея пользователя 05.08): траектория просадки эпохи -
            # нужна, чтобы построить P(слив | достигнутая просадка) и
            # выяснить, СУЩЕСТВУЕТ ли точка невозврата. Берём combined
            # floating обеих сторон на разрежённой сетке (полная плотность
            # тут не нужна: ищем глубину провала, а не его форму) и
            # минимум суммы. Тики среза: t_all[i0:hi].
            # T15 drawdown telemetry. Goes through stop_out.side_floating_chunk
            # - the SAME accessor the stop-out detector uses - instead of
            # poking engine.floating_segments directly.
            #
            # The direct version silently produced 0.0 for every one of 626
            # epochs (2026-08-06): this engine has no `floating_segments`
            # attribute at all, so `segs is None` short-circuited to
            # `continue`, both sides contributed nothing, and min(0.0, 0.0)
            # looked like a real "no drawdown" answer - in a run where 625
            # of 626 epochs ended in RUIN. A guard that reads as data is
            # worse than a crash; side_floating_chunk carries the tested
            # fallback for both engine shapes.
            max_dd = float("nan")
            end_fl = float("nan")
            if DD_TELEMETRY:
                try:
                    from python_bridge.engine.stop_out import side_floating_chunk
                    n_tk = hi - i0
                    if n_tk > 8:
                        step = max(1, n_tk // 400)
                        fl = None
                        for eng in (se, le):
                            vals = np.asarray(side_floating_chunk(eng, t_all, i0, hi))
                            sub = vals[::step]
                            fl = sub if fl is None else fl[:len(sub)] + sub[:len(fl)]
                        got = float(fl.min()) if fl is not None and len(fl) else 0.0
                        # FLOATING AT THE CUT (2026-08-06). The epoch's net is
                        # banked - deposit + active_left, and active_left is a
                        # ledger BALANCE: a ladder still hanging when the
                        # window ends contributes nothing to it. So a
                        # "survivor" can post a fat plus while sitting on an
                        # unrealized loss - the same hanging-grid trap net_liq
                        # exists to expose elsewhere. Record it so the honest
                        # number (net + end_fl) is computable.
                        end_fl = float(fl[-1]) if fl is not None and len(fl) else 0.0
                        # NO-DATA MUST NOT READ AS NO-DRAWDOWN. An epoch that
                        # ended in a margin stop-out cannot have a flat-zero
                        # floating curve; if it does, the curve was never
                        # recorded and the honest answer is "unknown" (NaN),
                        # not a comfortable 0.0. This exact confusion put
                        # 626 zeroes into a card where 625 epochs were ruins
                        # (2026-08-06) and nearly sent 19 runs down a dead end.
                        max_dd = (float("nan") if (got == 0.0 and so is not None)
                                  else min(0.0, got))
                except Exception:  # noqa: BLE001 - телеметрия не должна ронять прогон
                    max_dd = float("nan")
                    end_fl = float("nan")
            # closed-before-ruin telemetry (user 2026-08-03): profitable
            # cycle closes and their order count (levels = knees); the
            # forced stop_out closure is NOT a "successful close"
            good = [c for c in list(sc) + list(lc)
                    if c.closed and c.close_reason != "stop_out"]
            depth = max((c.levels for c in good), default=0)   # T15
            for c in good:
                k = (c.levels, c.close_reason or "?")
                hist_n[k] = hist_n.get(k, 0) + 1
                hist_p[k] = hist_p.get(k, 0.0) + float(c.profit)
            if os.environ.get("KMK_DUMP_CYCLES"):
                # cycle-level series for MC bootstrap (T4): capped
                # finalists have too few epochs to resample
                cyc_dump.extend((str(c.close_time)[:19], round(float(c.profit), 2))
                                for c in good)
            t_start, t_end = t_all[i0], (so if so is not None else t_all[hi - 1])
            hours = float((t_end - t_start) / np.timedelta64(1, "h"))
            epochs.append({"start": str(t_start), "end": str(t_end),
                           "so": so is not None, "banked": round(banked, 2),
                           "active_left": round(active, 2), "hours": round(hours, 2),
                           "cycles": len(good),
                           "orders": int(sum(c.levels for c in good)),
                           "max_dd": round(max_dd, 2),      # T15
                           "end_fl": round(end_fl, 2),      # T15: см. выше
                           "max_depth": int(depth)})
            if len(epochs) % 50 == 0:
                print(f"[kmk]   ...{len(epochs)} epochs, at {str(t_end)[:10]}", flush=True)
            if so is None:
                break
            restart_at = np.datetime64(so)
            if PAUSE_HOURS > 0:
                restart_at = restart_at + np.timedelta64(int(PAUSE_HOURS), "h")
            i0 = int(np.searchsorted(t_all, restart_at, side="right")) + 1
    out = {"epochs": epochs,
           "depth_hist": {f"{l}:{r}": {"n": hist_n[(l, r)],
                                       "profit": round(hist_p[(l, r)], 2)}
                          for l, r in sorted(hist_n)}}
    if cyc_dump:
        out["cycles_dump"] = cyc_dump
    return out


def summarize(card: dict) -> dict:
    import numpy as np
    eps = card["epochs"]
    if not eps:
        return {}
    dep = float(card.get("deposit", DEPOSIT))
    banked = np.array([e["banked"] for e in eps])
    # LIQUIDATION-HONEST net (2026-08-06). active_left is a ledger BALANCE,
    # so a survivor cut mid-ladder used to book its banked profit while its
    # unrealized loss vanished from the score. Measured, not theorised:
    # cap-2 on gold posted +3150 (+31.5%) while sitting on -6590 of open
    # floating AT THE CUT - the honest number is -3440. The same card
    # claimed "0 ruins", which is equally hollow: ruin means a MARGIN
    # stop-out, and at 0.01-0.04 lots the margin level never comes near it,
    # so the account can carry two thirds of the deposit in unrealized loss
    # indefinitely. That is not survival, it is a stop-out that cannot fire.
    #
    # end_fl is only present on cards run with --dd-telemetry; older cards
    # fall back to the old (overstated) formula rather than silently
    # pretending the correction was applied - see the report's flag.
    def _leftover(e):
        if e["so"]:
            return 0.0
        fl = e.get("end_fl")
        fl = fl if isinstance(fl, (int, float)) and fl == fl else 0.0
        return e["active_left"] + fl
    net = banked - dep + np.array([_leftover(e) for e in eps])
    walk = np.cumsum(net)
    hours = max(sum(e["hours"] for e in eps), 1e-9)
    years = {}
    for e, x in zip(eps, net):
        years.setdefault(e["start"][:4], []).append(x)
    days = hours / 24.0
    return {
        "epochs": len(eps), "ruins": int(sum(e["so"] for e in eps)),
        "ev_per_buyin": round(float(net.mean()), 2),
        "ev_pct_of_buyin": round(float(net.mean()) / dep * 100.0, 1),
        "median_banked": round(float(np.median(banked)), 2),
        "reserve_buyins": int(np.ceil(max(0.0, -float(walk.min())) / dep)),
        "total_net": round(float(walk[-1]), 2),
        # THE ranking metric (user): profit rate to ruin - net of burned
        # deposits, per calendar day of trading
        "net_per_day": round(float(walk[-1]) / max(days, 1e-9), 2),
        "ruins_per_month": round(float(sum(e["so"] for e in eps)) / max(days, 1e-9) * 30.44, 2),
        "usd_per_hour": round(float(banked.sum() / hours), 3),
        "median_epoch_hours": round(float(np.median([e["hours"] for e in eps])), 1),
        "ev_by_year": {y: round(float(np.mean(v)), 1) for y, v in sorted(years.items())},
        **({"orders_med": int(np.median([e["orders"] for e in eps])),
            "cycles_med": int(np.median([e["cycles"] for e in eps]))}
           if "orders" in eps[0] else {}),
        # T-199: ГЛУБИНА, до которой лестница реально доходила. depth_max <= 1
        # значит мульт ни разу не действовал (второе колено не открылось -
        # у 1:40 при депозите пол/30 маржа второго колена больше депозита),
        # и EV такой клетки - EV одиночного ордера, а не сетки; отчёт помечает.
        **({"depth_med": int(np.median([e.get("max_depth", 0) for e in eps])),
            "depth_max": int(max(e.get("max_depth", 0) for e in eps)),
            "traded": bool(np.median([e.get("orders", 0) for e in eps]) > 0)}
           if "max_depth" in eps[0] else {}),
    }


def run_grid(probe: bool, max_orders: int | None = None,
             leverage: int = 500, mask_spec: str | None = None,
             ml2_spec: str | None = None,
             guard_pct: float | None = None,
             daily_close: int | None = None) -> None:
    os.makedirs(CATALOG, exist_ok=True)
    geo = ([{"step": 35, "mult": 8.0, "tp": 60}] if probe else
           [{"step": s, "mult": m, "tp": t} for s in STEPS for m in MULTS for t in TPS])
    combos = [(c, d) for c in geo for d in DEPOSITS]
    for c, dep in combos:
        # key carries the REAL cents-account deposit (model/100); a
        # non-default window start gets its own tag (no card collisions),
        # as do a knee cap (_k) and a non-default leverage (_lev)
        # ТЕГ ОКНА КОДИРУЕТ ОБА КОНЦА. Кодировал только НАЧАЛО, и это стоило
        # опыта: шумовой пол (03.09) гонял четыре ГОДОВЫХ окна с одним и тем же
        # DATE_FROM 2022-06-01, отчего первое из них - 2022-06..2023-06 -
        # получило ПУСТОЙ тег, тот же, что у четырёхлетнего прогона стадии 1.
        # Ключи схлопнулись, вторая карточка молча не посчиталась ("card
        # exists"), а уцелевшая не несёт периода и потому неотличима: три окна
        # из четырёх дали карточки (_w2306, _w2406, _w2506), четвёртое
        # утрачено. Ровно тот же класс, что депозит d3 для 300 и 341 двумя
        # днями раньше - ключ обязан быть ПОЛНЫМ описанием прогона.
        # Пустой тег сохранён ТОЛЬКО для окна по умолчанию целиком, иначе
        # обесценились бы все существующие золотые и FX-карточки.
        # ПРАВИЛО ИМЕНИ ЖИВЁТ В scripts/kmk_key.py, ОДНО НА ВСЕХ (T-202). Здесь
        # оно стояло инлайном, и рядом были ещё ДВЕ копии - у пусковика (имя
        # лога) и у судьи скрининга (поиск карточки). За двое суток каждая
        # разошлась с остальными МОЛЧА: депозит d3 схлопнул 300 и 341, тег окна
        # кодировал только начало и утопил годовое окно шумового пола, судья
        # искал ключи, которых прогон не печатает, и докладывал "готово 0 из
        # 12" при четырёх посчитанных. Вынос проверен ДИФФЕРЕНЦИАЛЬНО: 422
        # сочетания параметров совпали с дословной копией прежнего кода, плюс
        # три настоящих имени из каталога - файл в файл. Имена не менялись.
        mask = parse_mask(mask_spec) if mask_spec else None
        ml2 = tuple(float(x) for x in ml2_spec.split(",")) if ml2_spec else None
        # EVERY KNOB THAT CHANGES THE RESULT MUST CHANGE THE KEY. --daily-close
        # was added without a tag and its first run collided with the plain
        # card of the same geometry: "card exists", nothing computed, no error
        # (2026-08-06). Resume-by-card-existence is only safe while the key is
        # a complete description of the run.
        _st = "C" if c["step"] is None else str(c["step"])
        _tp = "C" if c["tp"] is None else str(c["tp"])
        _sym = "" if SYMBOL == "XAUUSD" else f"{SYMBOL}_"
        # ДЕПОЗИТ В КЛЮЧЕ ТЕРЯЛ ТОЧНОСТЬ (02.09): d{dep/100} схлопывал 300 и
        # 341 в один "d3", и вторая карточка молча не считалась ("card
        # exists") - ключ обязан быть полным описанием прогона. Круглые
        # сотни держат прежний вид (совместимость с золотыми карточками),
        # некруглые пишутся полными долларами с суффиксом x.
        key = kmk_key.card_key(
            symbol=SYMBOL, step=c["step"], tp=c["tp"], mult=c["mult"], dep=dep,
            date_from=DATE_FROM, date_to=DATE_TO, max_orders=max_orders,
            leverage=leverage, mask=mask, ml2=ml2, guard_pct=guard_pct,
            daily_close=daily_close, pause_hours=PAUSE_HOURS,
            step_scale=STEP_SCALE, lots=LOTS, mult_start=MULT_START,
            mult_stop=MULT_STOP, tp_scale=TP_SCALE, max_lot=MAX_LOT)
        path = os.path.join(CATALOG, key + ".json")
        if os.path.exists(path):
            print(f"[kmk] {key}: card exists", flush=True)
            continue
        t0 = time.time()
        # КАРТОЧКА ОПИСЫВАЕТ СЕБЯ САМА (03.09). До сих пор в теле лежали только
        # mult/step/tp, депозит, плечо и колено - а ОКНА, СИМВОЛА, шкал шага и
        # тейка, старта и стопа мульта, капа лота и паузы не было НИГДЕ. Всё
        # это жило исключительно в ИМЕНИ файла, и потому схлопывание ключа
        # стоило так дорого: две карточки с одним именем потом неразличимы
        # ничем - ни телом, ни логом. В тот же день так было утрачено целое
        # годовое окно шумового пола.
        # Блок аддитивен: старые читатели его не видят, новые могут проверить,
        # что имя и содержимое СОГЛАСНЫ, а не верить имени на слово.
        run_desc = {
            "symbol": SYMBOL,
            "date_from": DATE_FROM.strftime("%Y-%m-%d"),
            "date_to": DATE_TO.strftime("%Y-%m-%d"),
            "lots": LOTS,
            "step_scale": STEP_SCALE,
            "tp_scale": TP_SCALE,
            "mult_start": MULT_START,
            "mult_stop": MULT_STOP,
            "max_lot": MAX_LOT,
            "pause_hours": PAUSE_HOURS,
            "daily_close": daily_close,
            "key": key,
        }
        card = {"config": c, "deposit": dep, "max_orders": max_orders,
                "leverage": leverage, "mask": mask, "ml2": ml2,
                "guard_pct": guard_pct, "run": run_desc,
                **epochs_for_config(c, deposit=dep, max_orders=max_orders,
                                             daily_close=daily_close,
                                    leverage=leverage, mask=mask, ml2=ml2,
                                    guard_pct=guard_pct)}
        card["summary"] = summarize(card)
        card["elapsed_sec"] = round(time.time() - t0, 1)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(card, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        s = card["summary"]
        print(f"[kmk] {key}: epochs={s.get('epochs')} ruins={s.get('ruins')} "
              f"net/day={s.get('net_per_day')} ruins/mo={s.get('ruins_per_month')} "
              f"EV%={s.get('ev_pct_of_buyin')} ({card['elapsed_sec']}s)", flush=True)


def report() -> None:
    import glob
    rows = []
    for p in glob.glob(os.path.join(CATALOG, "*.json")):
        card = json.load(open(p, encoding="utf-8"))
        # T-199: сводка пересчитывается из эпох на лету - карточки, записанные
        # фермой ДО появления полей глубины/торговли, получают флаг тоже
        s = summarize(card) if card.get("epochs") else (card.get("summary") or {})
        if s:
            rows.append((s.get("net_per_day", s["ev_per_buyin"]),
                         os.path.basename(p)[:-5], s))
    rows.sort(reverse=True)
    # КОЛОНКА ОБОРОТА ОБЯЗАТЕЛЬНА (правило проекта): доход без оборота прячет
    # churn - два конфига с равным net/day НЕ равны, если один покупает его
    # втрое большим числом ордеров (издержки и слиппедж масштабируются
    # оборотом, T-155). До 03.09 оборот жил только во флаге "!nt - сделок не
    # было", то есть различал ноль и не-ноль, и ничего больше.
    print(f"{'config':34} {'net/day':>8} {'ruins/mo':>8} {'EV%':>6} "
          f"{'epochs':>7} {'ордеров':>8} {'reserve':>7} {'$/h':>7} "
          f"{'medH':>6} {'total$':>9} {'depth':>5} флаг")
    print("  флаги: !1k - лестница ни разу не дошла до 2-го колена (мульт не "
          "действовал, это EV одиночного ордера); !nt - сделок не было;")
    print("  !mult - результат совпал с другим мультом при том же депозите: "
          "лестницу обрубает МАРЖА, клетка меряет предел, а не мульт")
    # T-199 (02.09): клетка, чей результат ПОБАЙТНО совпал с клеткой другого
    # мульта при том же символе/депозите/плече, мульт не измеряет вовсе -
    # лестницу обрубает маржа на одном и том же колене. Замерено: при 34
    # долларах ml12/18/25/30 дали одинаковые 45 эпох, 287 ч, EV -21.1.
    twins = {}
    for _nd, key, s in rows:
        sig = (s.get("epochs"), s.get("ruins"), s.get("ev_pct_of_buyin"),
               s.get("median_epoch_hours"), s.get("depth_max"))
        stem = re.sub(r"_ml[0-9.]+_", "_ml*_", key)
        twins.setdefault((stem, sig), []).append(key)
    twin_keys = {k for v in twins.values() if len(v) > 1 for k in v}
    for nd, key, s in rows:
        flags = []
        if s.get("traded") is False:
            flags.append("!nt")
        elif s.get("depth_max", 99) <= 1:
            flags.append("!1k")
        if key in twin_keys:
            flags.append("!mult")
        _ord = s.get("orders_med", s.get("orders"))
        _ord_s = ("%8d" % int(_ord)) if isinstance(_ord, (int, float)) else "%8s" % "н/д"
        print(f"{key:34} {nd:8.2f} {s.get('ruins_per_month', -1):8.2f} "
              f"{s['ev_pct_of_buyin']:6.1f} {s['epochs']:7d} {_ord_s} "
              f"{s['reserve_buyins']:7d} {s['usd_per_hour']:7.2f} "
              f"{s['median_epoch_hours']:6.1f} {s['total_net']:9.0f} "
              f"{s.get('depth_max', -1):5d} {' '.join(flags)}")


def hours_report() -> None:
    """Free timing analysis over the already-collected cards: EV%-of-buyin,
    ruin share and epoch count by the SERVER-TIME hour (and weekday) an
    epoch STARTED at. No compute - reads epoch timestamps from cards."""
    import glob
    import numpy as np
    hours = {h: [] for h in range(24)}   # epoch net (% of buy-in) per start hour
    ruins = {h: [0, 0] for h in range(24)}   # [ruins, total]
    wdays = {d: [] for d in range(7)}
    wruns = {d: [0, 0] for d in range(7)}
    cards = 0
    for p in glob.glob(os.path.join(CATALOG, "*.json")):
        card = json.load(open(p, encoding="utf-8"))
        eps = card.get("epochs") or []
        if not eps:
            continue
        cards += 1
        dep = float(card.get("deposit", DEPOSIT))
        for e in eps:
            ts = datetime.fromisoformat(e["start"][:19])
            # liquidation-honest, same rule as stats() - see its note
            _fl = e.get("end_fl")
            _fl = _fl if isinstance(_fl, (int, float)) and _fl == _fl else 0.0
            net = e["banked"] - dep + (0.0 if e["so"] else e["active_left"] + _fl)
            pct = net / dep * 100.0
            hours[ts.hour].append(pct)
            ruins[ts.hour][0] += int(e["so"]); ruins[ts.hour][1] += 1
            wdays[ts.weekday()].append(pct)
            wruns[ts.weekday()][0] += int(e["so"]); wruns[ts.weekday()][1] += 1
    print(f"epoch-start timing over {cards} cards (SERVER time, broker EET)")
    print(f"{'hour':>4} {'epochs':>7} {'ruin%':>6} {'EV% med':>8} {'EV% mean':>9}")
    for h in range(24):
        v = hours[h]
        if not v:
            continue
        r, t = ruins[h]
        print(f"{h:4d} {len(v):7d} {r / t * 100:6.1f} {float(np.median(v)):8.1f} "
              f"{float(np.mean(v)):9.1f}")
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    print(f"\n{'wday':>4} {'epochs':>7} {'ruin%':>6} {'EV% med':>8} {'EV% mean':>9}")
    for d in range(7):
        v = wdays[d]
        if not v:
            continue
        r, t = wruns[d]
        print(f"{names[d]:>4} {len(v):7d} {r / t * 100:6.1f} {float(np.median(v)):8.1f} "
              f"{float(np.mean(v)):9.1f}")


def main() -> None:
    global DATE_FROM, DATE_TO, DEPOSITS, STEPS, MULTS, TPS, DD_TELEMETRY
    global SYMBOL, CATALOG, BASE_CARD, PAUSE_HOURS, STEP_SCALE, LOTS
    global MULT_START, MULT_STOP, TP_SCALE, MAX_LOT, LEDGER_MODE
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol", default=None,
                    help="T-199: FX symbol instead of XAUUSD; cards go to "
                         "run_catalog/KMK_<SYMBOL>/ with a symbol-prefixed key")
    ap.add_argument("--base-card", default=None,
                    help="T-199: champion card JSON whose config is the base "
                         "geometry (per-side step/tp/lots); required with "
                         "--symbol. Use --steps champ --tps champ to keep the "
                         "champion's own step/tp and sweep only the mult")
    ap.add_argument("--to", dest="date_to", default=None,
                    help="window end (default 2026-07-28); FX covering "
                         "windows end 2026-03-22")
    ap.add_argument("--pause-hours", type=float, default=0.0,
                    help="T-199 stage 2: hours to wait after a stop-out "
                         "before the next buy-in enters (0 = next tick)")
    ap.add_argument("--ledger-mode", choices=("sweep", "withdraw"), default="sweep",
                    help="T-697 P3: the epochs' money machine (sweep = the historic "
                         "default; withdraw = the ordinary balance, the piggy post-hoc)")
    ap.add_argument("--step-scale", type=float, default=None,
                    help="T-199: множитель к ШАГУ чемпиона (0.5 = вдвое "
                         "плотнее, 2 = вдвое шире); асимметрия сторон "
                         "сохраняется. Работает только со --steps champ")
    ap.add_argument("--lots", type=float, default=0.01,
                    help="T-199: базовый лот (был прибит к 0.01). Ось "
                         "эквивалентна депозиту - служит контролем "
                         "эквивалентности депозит-на-лот")
    ap.add_argument("--mult-start", type=int, default=None,
                    help="T-199: колено, С КОТОРОГО действует множитель "
                         "(у чемпиона 4-5: первые колена идут плоским лотом)")
    ap.add_argument("--mult-stop", type=int, default=None,
                    help="T-199: НЕ ось лота - клампит аргумент фактора, а "
                         "не сам лот (без ярусов level2/3 no-op). Оставлен "
                         "для проверки вырожденности stop < start, которая "
                         "выключает мартингейл целиком")
    ap.add_argument("--max-lot", type=float, default=10_000.0,
                    help="T-199: ПОТОЛОК ЛОТА как коэффициент к базовому "
                         "(настоящая ось плато лестницы; 10000 = снят)")
    ap.add_argument("--tp-scale", type=float, default=None,
                    help="T-199: множитель к ТЕЙКУ чемпиона (короче тейк = "
                         "чаще закрытия = быстрее наполняется копилка)")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--grid", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--hours", action="store_true",
                    help="timing analysis of collected cards (EV by epoch "
                         "start hour/weekday), zero compute")
    ap.add_argument("--from", dest="date_from", default=None,
                    help="window start (default 2022-06-01; probe speed: "
                         "'2025-07-27' = last 12 months, ~30s/epoch full "
                         "window was ~12h/card)")
    ap.add_argument("--dep", type=float, default=None,
                    help="single deposit (model units) - lets N deposits "
                         "run as N parallel processes")
    ap.add_argument("--steps", default=None,
                    help="comma list overriding STEPS (grid axis split "
                         "for parallel processes, e.g. '50,80')")
    ap.add_argument("--mults", default=None,
                    help="comma list overriding MULTS, e.g. '4'")
    ap.add_argument("--tps", default=None,
                    help="comma list overriding TPS, e.g. '30,60,95'")
    ap.add_argument("--max-orders", type=int, default=None,
                    help="PER-SIDE ladder depth cap (K2 decoupling axis): "
                         "fixes exposure so deposit buys only survival")
    ap.add_argument("--leverage", type=int, default=500,
                    help="account leverage (K2: capacity = deposit x lev)")
    ap.add_argument("--mask", default=None,
                    help="K4 calendar mask, inline JSON or @file: weekly "
                         "server-time windows + optional no_news, e.g. "
                         "'{\"mon\":[[0,15]],\"wed\":[[0,24]],\"no_news\":true}'")
    ap.add_argument("--ml2", default=None,
                    help="K3 lot-profile: 'K,corr[,stop]' = from knee K "
                         "correct mult by corr per knee (neg = taper), "
                         "freeze after stop (0=never), e.g. '3,-1,5'")
    ap.add_argument("--dd-telemetry", action="store_true",
                    help="record the floating curve so each epoch's MAX "
                         "DRAWDOWN is measurable (T15 hazard curve). Costs "
                         "speed; without it max_dd is NaN, never 0")
    ap.add_argument("--daily-close", type=int, default=None,
                    help="EA-native CloseAllOrders_EveryDay_Hour: flat "
                         "everything at this server hour WITHOUT "
                         "stopping trading. Isolates forced liquidation "
                         "from the hour-selection a calendar mask "
                         "smuggles in - see T22")
    ap.add_argument("--guard-pct", type=float, default=None,
                    help="K3 guard arm: close_all_by_drawdown_money at "
                         "this %% of the buy-in (e.g. 40); trading "
                         "continues after the guarded close")
    args = ap.parse_args()
    DD_TELEMETRY = bool(args.dd_telemetry)
    if args.date_from:
        DATE_FROM = datetime.fromisoformat(args.date_from)
    if args.date_to:
        DATE_TO = datetime.fromisoformat(args.date_to)
    PAUSE_HOURS = float(args.pause_hours or 0.0)
    LEDGER_MODE = args.ledger_mode or "sweep"
    STEP_SCALE = args.step_scale
    LOTS = float(args.lots or 0.01)
    MULT_START = args.mult_start
    MULT_STOP = args.mult_stop
    TP_SCALE = args.tp_scale
    MAX_LOT = float(args.max_lot or 10_000.0)
    if args.symbol:
        if not args.base_card:
            ap.error("--symbol требует --base-card (карточка чемпиона)")
        SYMBOL = args.symbol.upper()
        CATALOG = os.path.join(ROOT, "run_catalog", f"KMK_{SYMBOL}")
        BASE_CARD = args.base_card
    if args.dep:
        DEPOSITS = [args.dep]
    if args.steps:
        STEPS = ([None] if args.steps.strip().lower() == "champ"
                 else [int(x) for x in args.steps.split(",")])
    if args.mults:
        MULTS = [float(x) for x in args.mults.split(",")]
    if args.tps:
        TPS = ([None] if args.tps.strip().lower() == "champ"
               else [int(x) for x in args.tps.split(",")])
    if args.report:
        report()
    elif args.hours:
        hours_report()
    else:
        run_grid(probe=not args.grid, max_orders=args.max_orders,
                 leverage=args.leverage, mask_spec=args.mask,
                 ml2_spec=args.ml2, guard_pct=args.guard_pct,
                 daily_close=args.daily_close)


if __name__ == "__main__":
    main()
