# -*- coding: utf-8 -*-
"""T61 - anatomy of a DROWNING basket, and the price of cutting part of it
out ("выкусывание", the rescue technique from the EA's own forum).

WHY (2026-08-11). Gold walk-forward T42 fold7 ends with net +811 and
net_profit_liquidation -67886. scripts/hang_side.py resolved WHERE that
sits: the buy side closed 471 cycles and finished FLAT, the sell side left
ONE basket open at 15 levels (its max_open_orders ceiling) carrying -68697
of floating loss. The forum's answer to that situation is to close PART of
the basket. Before anyone builds an engine feature for it, two things have
to be measured on the real object:

  (1) at what drawdown DEPTH a cut would fire, and
  (2) WHICH orders it should take.

This script is a CENSUS, not an A/B. It reconstructs the ladder of that one
basket over time from the saved config's per-side geometry plus the local
tick path, then PRICES what each candidate cut rule would BOOK and would
FREE at the moment it fires. It deliberately does NOT simulate what the
remaining basket does afterwards - that is a separate experiment and any
claim about it from here would be fiction.

RULES ARE SAME-SIDE ONLY (operator, 2026-08-11). Netting a cut against the
OTHER side's profits is exactly the pathology being measured (the
with-trend side subsidising the drowning counter-trend one), and it is
meaningless in a single-direction run where no other side exists. Every
rule below operates strictly inside the drowning basket.

WHAT IS TRUSTED AND WHAT IS RECONSTRUCTED
  trusted   - the ENGINE's own record of the basket: which side, when it
              opened, how many levels it reached, its floating loss. Taken
              from a real run_one_trial pass with the walk-forward's own
              OOS recipe (same call hang_side.py makes).
  computed  - the per-ORDER structure inside that basket (each level's open
              time, open price and lot), which no catalog field records.
              Built from the EA's own tier formulas (lot_tiers /
              engine.tiers, the same ones margin_check.py walks) against
              the real tick path.

The VALIDATION GATE runs first and is mandatory: the reconstruction must
reproduce the engine's own level count, floating loss and open time. If it
does not, the run STOPS - a reconstruction that cannot reproduce the no-cut
baseline has no standing to price a cut. The reconstruction is never tuned
to close a gap; a surviving gap is reported as a gap.

    python -X utf8 scripts/basket_anatomy.py run_catalog/T42_XAUUSD_1M/fold7_IS \
        73730c78 XAUUSD 2025-09-01 2025-12-01 --deposit 1000000

The other two known hangs (same CLI): db69bb67 in fold1_IS, b7ec0e21 in
fold6_IS - give each its own --out-dir.
"""
from __future__ import annotations

import argparse
import dataclasses
import glob
import json
import os
import sys
import time
from datetime import datetime, timedelta

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    # T-119: общий извлекатель списка корзин, см. его шапку
    import run_payload  # noqa: E402

# Cut rules. Each takes (orders_live, losses) and returns the indices to
# close. All same-side, all inside the drowning basket.
CUT_RULES = ("deepest-loss", "largest-lot", "mid-loss", "oldest", "newest")
DEFAULT_DEPTHS = (1.0, 2.0, 3.0, 5.0, 7.0)
CONC_K = (1, 2, 3, 5)


# ---------------------------------------------------------------------------
# catalog card / config
# ---------------------------------------------------------------------------

def load_card(catalog_dir: str, run_id: str) -> dict:
    """The whole catalog document (not just its config) - the run's own
    metrics are part of the baseline evidence."""
    cands = cardfile.card_paths(catalog_dir)
    for p in cands:
        if run_id in os.path.basename(p):
            return cardfile.read_json(p)
    for p in cands:
        try:
            d = cardfile.read_json(p)
        except Exception:                                   # noqa: BLE001
            continue
        if d.get("run_id") == run_id:
            return d
    raise SystemExit(f"конфиг {run_id} не найден в {catalog_dir}")


def build_cfg(card: dict, symbol: str):
    from python_bridge.config import SupervisorConfig
    raw = dict(card["config"])
    raw.setdefault("symbol", symbol)
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    return SupervisorConfig(**{k: v for k, v in raw.items() if k in names})


# ---------------------------------------------------------------------------
# stage 1 - the engine's own record of the basket (ground truth)
# ---------------------------------------------------------------------------

def engine_baseline(card: dict, symbol: str, date_from: datetime, date_to: datetime,
                    deposit: float, grace_days: int, leverage: int,
                    require_cache: bool) -> dict:
    """One real pass with the walk-forward OOS recipe (kopilka sweep, swap +
    commission, delay 0/0, 1:500, stop-out check + truncate) - byte-for-byte
    the call scripts/hang_side.py makes, so its numbers are the ones already
    on the operator's desk."""
    from python_bridge.loadtest.supervisor_worker import run_one_trial

    t0 = time.perf_counter()
    res = run_one_trial(card["config"], symbol, date_from, date_to,
                        check_stop_out=True, truncate_at_stop_out=True,
                        use_ledger_sweep=True, enable_swap=True,
                        enable_commission=True, delay_min_ms=0, delay_max_ms=0,
                        account_leverage=leverage, reference_deposit=deposit,
                        grace_period_days=grace_days, require_cache=require_cache)
    took = time.perf_counter() - t0

    m = res.get("metrics", res) if isinstance(res, dict) else {}
    # T-119: один способ, по типу - scripts/run_payload.py.
    cycles = run_payload.cycle_list(res)

    per: dict[str, dict] = {}
    open_cycles = []
    for c in cycles:
        side = side_of(c.get("direction"))
        s = per.setdefault(side, {"closed": 0, "open": 0, "realized": 0.0,
                                  "floating": 0.0, "levels_max": 0})
        if c.get("closed"):
            s["closed"] += 1
            s["realized"] += float(c.get("profit") or 0.0)
        else:
            s["open"] += 1
            s["floating"] += float(c.get("profit") or c.get("floating") or 0.0)
            open_cycles.append({"side": side, "levels": int(c.get("levels") or 0),
                                "open_time": c.get("open_time"),
                                "floating": float(c.get("profit") or 0.0)})
        s["levels_max"] = max(s["levels_max"], int(c.get("levels") or 0))

    return {
        "run_id": card.get("run_id"), "symbol": symbol,
        "window": [date_from.isoformat(), date_to.isoformat()],
        "grace_days": grace_days, "deposit": deposit, "leverage": leverage,
        "net_profit": m.get("net_profit"),
        "net_profit_liquidation": m.get("net_profit_liquidation"),
        "trades": m.get("trades"), "cycles_total": len(cycles),
        "per_side": per, "open_cycles": open_cycles,
        # РЯДОМ с metrics, не внутри - читалось из metrics и всегда давало {}
        "hourly_curves": ((res.get("hourly_curves") if isinstance(res, dict) else None)
                          or m.get("hourly_curves") or {}),
        "engine_seconds": round(took, 1),
    }


def side_of(direction) -> str:
    if direction in (1, "1", "buy", "B", "long"):
        return "buy"
    if direction in (-1, "-1", "sell", "S", "short"):
        return "sell"
    return str(direction)


def pick_hang(baseline: dict, want_side: str = "auto") -> dict:
    """The drowning basket = the open cycle with the worst floating (or the
    requested side's open cycle). No open cycle at all is a hard error: this
    tool has nothing to describe."""
    cands = baseline.get("open_cycles") or []
    if want_side != "auto":
        cands = [c for c in cands if c["side"] == want_side]
    if not cands:
        raise SystemExit("в прогоне НЕТ незакрытой корзины "
                         f"(сторона={want_side}) - описывать нечего")
    return min(cands, key=lambda c: c["floating"])


# ---------------------------------------------------------------------------
# stage 2 - price path
# ---------------------------------------------------------------------------

def load_price_path(symbol: str, date_from: datetime, date_to: datetime):
    """Memory-mapped TICKS, sliced to [date_from, date_to].

    Cheapest source that still resolves a level-add: the tick cache's own
    .times/.bid/.ask .npy sidecars, opened with mmap_mode="r" and cut with
    searchsorted - no parquet parse, no RAM copy of a 31M-tick window. Falls
    back to tick_cache.load_or_fetch_mmap (which builds the sidecars) when
    the covering window has none yet.

    Returns (times, bid, ask, source_label).
    """
    from python_bridge import tick_cache

    cache_dir = tick_cache.broker_cache_dir(tick_cache._DEFAULT_CACHE_DIR)
    path = tick_cache._find_covering_window(symbol, date_from, date_to, cache_dir)
    src = None
    if path is not None:
        sidecars = [path + suf for suf, _ in tick_cache._SIDECARS]
        if all(os.path.exists(p) for p in sidecars):
            t, b, a = (np.load(p, mmap_mode="r") for p in sidecars)
            src = f"тиковые сайдкары {os.path.basename(path)} (mmap)"
    if src is None:
        arrs = tick_cache.load_or_fetch_mmap(symbol, date_from, date_to, require_cache=True)
        t, b, a = arrs["time"], arrs["bid"], arrs["ask"]
        src = "tick_cache.load_or_fetch_mmap (сайдкары построены на месте)"

    lo = int(np.searchsorted(t, np.datetime64(date_from), side="left"))
    hi = int(np.searchsorted(t, np.datetime64(date_to), side="right"))
    return np.asarray(t[lo:hi]), np.asarray(b[lo:hi], dtype=float), \
        np.asarray(a[lo:hi], dtype=float), src


# ---------------------------------------------------------------------------
# stage 3 - ladder geometry (the EA's own tier formulas)
# ---------------------------------------------------------------------------

def _settings(cfg, side: str, grid_step_pips: int, multi_lots_factor: float):
    """EngineSettings for ONE side with ONE (grid_step, mult) pair, all the
    static ladder inputs of the card attached - the same construction
    margin_check._lots_and_offsets uses, so the step/lot tiers walked here
    are the ones the engine walks."""
    from python_bridge.config import per_side_margin_overrides
    from python_bridge.engine.settings import EngineSettings

    return EngineSettings.from_supervisor_config(
        grid_step_pips=int(grid_step_pips),
        take_proffit_pips=1,                       # unused by the step/lot tiers
        mult_stop=getattr(cfg, f"mult_stop_base_{side}"),
        multi_lots_factor=float(multi_lots_factor),
        max_lot=getattr(cfg, f"max_lot_base_{side}"),
        multi_lots_level1=getattr(cfg, f"mult_start_base_{side}"),
        **per_side_margin_overrides(cfg, side),
    )


def schedule_for_side(cfg, symbol: str, date_from: datetime, date_to: datetime,
                      side: str, pip_size: float):
    """The ADAPTIVE geometry the campaign actually ran: policy.build_overrides
    rescales grid_step by vol_ratio and damps multi_lots_factor by
    1/sqrt(vol_ratio) on every H1 bar. Rebuilt here with the very same
    builder (precompute_backtest_overrides.build_schedule_rows) the worker
    calls.

    Returns (row_times_ns, settings_list) or None when bars are unavailable.

    DECLARED ASSUMPTION: an ADX kill-switch row carries only the two
    open_* switches, no geometry. Such a row is treated as "geometry
    unchanged" (the previous full row keeps applying). This is an
    assumption about engine/schedule.py's cursor, not a verified fact - the
    validation gate below is what judges it.
    """
    from python_bridge import tick_cache
    from python_bridge.precompute_backtest_overrides import _TF_MINUTES, build_schedule_rows

    tf = getattr(cfg, "timeframe", "H1")
    lookback_start = date_from - timedelta(minutes=_TF_MINUTES[tf] * 400)
    try:
        bars = tick_cache.load_or_fetch_rates(symbol, tf, lookback_start, date_to,
                                              require_cache=True)
    except Exception as exc:                                # noqa: BLE001
        print(f"[T61] H1-бары недоступны ({exc}) - адаптивная геометрия пропущена", flush=True)
        return None

    rows = build_schedule_rows(cfg, bars, pip_size)
    key = "long" if side == "buy" else "short"
    times, setts = [], []
    last = None
    for r in rows:
        ov = r[key]
        if "grid_step" in ov:
            last = (ov["grid_step"], ov["multi_lots_factor"])
        if last is None:
            continue
        times.append(int(r["time"]))
        setts.append(_settings(cfg, side, last[0], last[1]))
    if not times:
        return None
    # bar times are epoch SECONDS in the schedule rows
    ns = np.array(times, dtype="int64") * 1_000_000_000
    lo, hi = np.datetime64(int(ns[0]), "ns"), np.datetime64(int(ns[-1]), "ns")
    print(f"[T61] расписание {side}: {len(ns)} строк, {lo} .. {hi}", flush=True)
    if hi < np.datetime64(date_from) or lo > np.datetime64(date_to):
        raise SystemExit("[T61] строки расписания не пересекаются с окном - "
                         "единица времени в build_schedule_rows не та, что здесь")
    return ns, setts


def level_step_pips(settings, level: int) -> float:
    from python_bridge.engine import tiers as engine_tiers
    return float(engine_tiers.grid_step_pips(settings, level))


def level_lot(settings, level: int, base_lot: float, max_lot_coef: float) -> float:
    from python_bridge.engine import tiers as engine_tiers
    lot = base_lot * float(engine_tiers.lot_multiplier(settings, level))
    if max_lot_coef > 0:
        lot = min(lot, max_lot_coef * base_lot)
    return lot


# ---------------------------------------------------------------------------
# stage 4 - reconstruct the ladder against the real tick path
# ---------------------------------------------------------------------------

def reconstruct_ladder(cfg, side: str, times, bid, ask, open_time: np.datetime64,
                       pip_size: float, sched, max_levels: int) -> list[dict]:
    """Level 1 at the basket's own open time, then each next level the first
    tick at which price has moved ADVERSELY by that level's own tiered step
    from the previous level's fill. A sell opens at Bid, a buy at Ask.

    TP / close logic is NOT modelled: the engine has already told us this
    basket never closed, and the question here is only the ladder's internal
    structure. That is a stated limitation, not an approximation of TP.
    """
    base_lot = getattr(cfg, f"lots_base_{side}")
    max_lot_coef = getattr(cfg, f"max_lot_base_{side}")
    price = bid if side == "sell" else ask
    sign = 1.0 if side == "sell" else -1.0            # adverse direction

    i0 = int(np.searchsorted(times, open_time, side="left"))
    if i0 >= len(times):
        raise SystemExit("время открытия корзины лежит за пределами тиковой ленты")

    if sched is None:
        row_times, setts = None, None
    else:
        row_times, setts = sched

    def settings_at(idx: int):
        if setts is None:
            return _settings(cfg, side, getattr(cfg, f"grid_step_base_pips_{side}"),
                             getattr(cfg, f"multi_lots_factor_base_{side}"))
        j = int(np.searchsorted(row_times, times[idx].astype("datetime64[ns]").astype("int64"),
                                side="right")) - 1
        return setts[max(j, 0)]

    orders = [{"level": 1, "idx": i0, "open_time": str(times[i0]),
               "open_price": float(price[i0]),
               "lot": level_lot(settings_at(i0), 1, base_lot, max_lot_coef)}]

    n = len(times)
    for lvl in range(2, max_levels + 1):
        prev = orders[-1]
        pos = prev["idx"] + 1
        hit = None
        while pos < n:
            s = settings_at(pos)
            thr = prev["open_price"] + sign * level_step_pips(s, lvl) * pip_size
            # search only up to the next schedule row (the step can change there)
            if row_times is None:
                stop = n
            else:
                t_now = times[pos].astype("datetime64[ns]").astype("int64")
                k = int(np.searchsorted(row_times, t_now, side="right"))
                stop = n if k >= len(row_times) else int(
                    np.searchsorted(times, np.datetime64(int(row_times[k]), "ns"), side="left"))
                stop = max(stop, pos + 1)
            seg = price[pos:stop]
            cond = seg >= thr if side == "sell" else seg <= thr
            if cond.any():
                hit = pos + int(np.argmax(cond))
                break
            pos = stop
        if hit is None:
            break
        s = settings_at(hit)
        orders.append({"level": lvl, "idx": hit, "open_time": str(times[hit]),
                       "open_price": float(price[hit]),
                       "lot": level_lot(s, lvl, base_lot, max_lot_coef)})
    return orders


def order_floating(orders, side: str, bid_now: float, ask_now: float,
                   usd_per_unit: float) -> list[float]:
    """Mark-to-market per ORDER, closing side of the quote (a sell closes at
    Ask, a buy at Bid). Swap and commission are NOT included - both are
    3-4 orders of magnitude below this basket's floating (see the report)."""
    if side == "sell":
        return [(o["open_price"] - ask_now) * o["lot"] * usd_per_unit for o in orders]
    return [(bid_now - o["open_price"]) * o["lot"] * usd_per_unit for o in orders]


# ---------------------------------------------------------------------------
# stage 5 - concentration
# ---------------------------------------------------------------------------

def concentration(losses: list[float], lots: list[float], ks=CONC_K) -> dict:
    """Two orderings, deliberately kept apart (operator, 2026-08-11):

      by_level - the k DEEPEST ladder levels (last opened). Answers "is the
                 loss in the last two orders".
      by_loss  - the k orders with the largest absolute loss. In a
                 martingale the lot grows with depth while the newest
                 levels sit CLOSEST to price, so loss = lot x distance can
                 peak in the MIDDLE of the ladder. Whether the two
                 orderings pick the same orders is itself the finding.
    """
    tot_loss = sum(l for l in losses if l < 0) or 0.0
    tot_lot = sum(lots) or 0.0
    out = {"total_loss": sum(losses), "total_negative_loss": tot_loss,
           "total_lots": tot_lot, "by_level": {}, "by_loss": {}, "by_lot": {}}
    n = len(losses)
    order_level = list(range(n))                       # already level order
    # TIE-BREAKS ARE PART OF THE ANSWER HERE, not cosmetics: once max_lot
    # caps the martingale, MANY levels carry the identical lot, so
    # "largest-lot" is only well defined together with its tie-break. Both
    # ties below resolve to the DEEPEST level, identically to select_cut()
    # (the two must never disagree - the census and the priced rule have to
    # be talking about the same order).
    order_loss = sorted(range(n), key=lambda i: (losses[i], -i))    # most negative first
    order_lot = sorted(range(n), key=lambda i: (-lots[i], -i))
    top_lot = max(lots) if lots else 0.0
    out["max_lot"] = top_lot
    out["orders_at_max_lot"] = sum(1 for x in lots if abs(x - top_lot) < 1e-12)
    for name, order in (("by_level", order_level[::-1]), ("by_loss", order_loss),
                        ("by_lot", order_lot)):
        for k in ks:
            if k > n:
                continue
            sel = order[:k]
            sl = sum(losses[i] for i in sel)
            sv = sum(lots[i] for i in sel)
            out[name][str(k)] = {
                "levels": [i + 1 for i in sel],
                "loss": sl, "lots": sv,
                "loss_share": (sl / tot_loss) if tot_loss else 0.0,
                "lots_share": (sv / tot_lot) if tot_lot else 0.0,
            }
    return out


# ---------------------------------------------------------------------------
# stage 6 - hourly anatomy
# ---------------------------------------------------------------------------

def hourly_anatomy(orders, times, bid, ask, side: str, usd_per_unit: float) -> list[dict]:
    """One record per HOUR from the basket's open to the end of the tape:
    live orders, total lots, per-order floating, and the concentration
    statistic. Marked at the last tick of each hour."""
    t0 = times[orders[0]["idx"]].astype("datetime64[h]")
    t_end = times[-1].astype("datetime64[h]")
    hours = np.arange(t0, t_end + np.timedelta64(1, "h"), np.timedelta64(1, "h"))
    idx = np.searchsorted(times, hours.astype("datetime64[ns]"), side="right") - 1

    open_idx = np.array([o["idx"] for o in orders])
    recs = []
    for h, i in zip(hours, idx):
        if i < orders[0]["idx"]:
            continue
        live = int(np.searchsorted(open_idx, i, side="right"))
        if live <= 0:
            continue
        sub = orders[:live]
        # rounded to cents BEFORE the sum, so the cut arithmetic below
        # (booked + remaining == basket floating) closes exactly instead of
        # carrying a per-order rounding residue
        losses = [round(x, 2) for x in
                  order_floating(sub, side, float(bid[i]), float(ask[i]), usd_per_unit)]
        lots = [o["lot"] for o in sub]
        recs.append({
            "hour": str(h), "levels": live, "lots": sum(lots),
            "bid": float(bid[i]), "ask": float(ask[i]),
            "floating": sum(losses),
            "per_order": losses,
            "profitable_orders": sum(1 for x in losses if x > 0),
            "conc": concentration(losses, lots),
        })
    return recs


# ---------------------------------------------------------------------------
# stage 7 - cut pricing (descriptive only)
# ---------------------------------------------------------------------------

def select_cut(rule: str, k: int, losses: list[float], lots: list[float]) -> list[int]:
    n = len(losses)
    k = min(k, n)
    if rule == "deepest-loss":
        return sorted(range(n), key=lambda i: (losses[i], -i))[:k]
    if rule == "largest-lot":
        return sorted(range(n), key=lambda i: (-lots[i], -i))[:k]
    if rule == "mid-loss":
        med = float(np.median(losses))
        return sorted(range(n), key=lambda i: (abs(losses[i] - med), i))[:k]
    if rule == "oldest":
        return list(range(k))
    if rule == "newest":
        return list(range(n - k, n))
    raise ValueError(f"неизвестное правило выкусывания: {rule}")


def breakeven(orders_sub, side: str) -> float:
    """Volume-weighted average open - the price at which what is LEFT of the
    basket marks to zero. (Cost-free definition: swap/commission excluded,
    same as the floating above.)"""
    tot = sum(o["lot"] for o in orders_sub)
    if tot <= 0:
        return float("nan")
    return sum(o["lot"] * o["open_price"] for o in orders_sub) / tot


def price_cuts(orders, hourly, deposit: float, leverage: int, side: str,
               usd_per_unit: float, depths, rules=CUT_RULES) -> list[dict]:
    out = []
    for depth in depths:
        thr = -abs(depth) / 100.0 * deposit
        fire = next((r for r in hourly if r["floating"] <= thr), None)
        if fire is None:
            out.append({"depth_pct": depth, "fired": False,
                        "worst_floating": min(r["floating"] for r in hourly)})
            continue
        live = fire["levels"]
        sub = orders[:live]
        losses = list(fire["per_order"])
        lots = [o["lot"] for o in sub]
        px_close = fire["ask"] if side == "sell" else fire["bid"]
        be_old = breakeven(sub, side)
        dist_old = (px_close - be_old) if side == "sell" else (be_old - px_close)
        for rule in rules:
            for k in ((1, 2) if rule in ("oldest", "newest") else (1, 2, 3)):
                if k > live:
                    continue
                sel = select_cut(rule, k, losses, lots)
                booked = sum(losses[i] for i in sel)
                freed_lots = sum(lots[i] for i in sel)
                freed_margin = freed_lots * usd_per_unit * px_close / leverage
                rest = [o for j, o in enumerate(sub) if j not in set(sel)]
                rest_float = sum(losses[j] for j in range(live) if j not in set(sel))
                be_new = breakeven(rest, side) if rest else float("nan")
                dist_new = ((px_close - be_new) if side == "sell" else (be_new - px_close)) \
                    if rest else float("nan")
                out.append({
                    "depth_pct": depth, "fired": True, "rule": rule, "k": k,
                    "hour": fire["hour"], "levels_live": live,
                    "basket_floating": fire["floating"],
                    "price": px_close,
                    "cut_levels": [sub[i]["level"] for i in sorted(sel)],
                    "booked": booked, "freed_lots": freed_lots,
                    "freed_margin": freed_margin,
                    "rest_floating": rest_float, "rest_levels": len(rest),
                    "breakeven_old": be_old, "breakeven_new": be_new,
                    "dist_old": dist_old, "dist_new": dist_new,
                    "profitable_orders_available": fire["profitable_orders"],
                })
    return out


# ---------------------------------------------------------------------------
# stage 8 - validation gate
# ---------------------------------------------------------------------------

def validate(recon_levels: int, recon_floating: float, recon_open: str,
             hang: dict, tol_pct: float) -> dict:
    ref_lv = int(hang["levels"])
    ref_fl = float(hang["floating"])
    gap = recon_floating - ref_fl
    gap_pct = 100.0 * gap / abs(ref_fl) if ref_fl else float("inf")
    ok_lv = recon_levels == ref_lv
    ok_fl = abs(gap_pct) <= tol_pct
    return {
        "levels_engine": ref_lv, "levels_recon": recon_levels, "levels_ok": ok_lv,
        "floating_engine": ref_fl, "floating_recon": recon_floating,
        "floating_gap": gap, "floating_gap_pct": gap_pct,
        "tolerance_pct": tol_pct, "floating_ok": ok_fl,
        "open_time_engine": hang["open_time"], "open_time_recon": recon_open,
        "passed": bool(ok_lv and ok_fl),
    }


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------

def _f(x, nd=2):
    if x is None or (isinstance(x, float) and (x != x)):
        return "н/д"
    return f"{x:,.{nd}f}".replace(",", " ")


def render_report(res: dict) -> str:
    g, hang, geo = res["gate"], res["hang"], res["geometry"]
    L = []
    A = L.append
    A("=" * 78)
    A("T61 - АНАТОМИЯ ТОНУЩЕЙ КОРЗИНЫ И ЦЕНА ВЫКУСЫВАНИЯ")
    A("=" * 78)
    A(f"прогон {res['run_id']} | {res['symbol']} | окно {res['window'][0]}..{res['window'][1]}"
      f" + грация {res['grace_days']} дн.")
    A(f"депозит {_f(res['deposit'], 0)} | плечо 1:{res['leverage']} | "
      f"пункт {res['pip_size']} | контракт {_f(res['usd_per_unit'], 0)} за 1.0 лота")
    A(f"лента: {res['tick_source']}, тиков в окне {res['n_ticks']:,}".replace(",", " "))
    A(f"геометрия лестницы: {geo['mode']}")
    A("")

    A("-" * 78)
    A("1. ВОРОТА ВАЛИДАЦИИ (первым делом; без них цена выкусывания недействительна)")
    A("-" * 78)
    A(f"сторона висяка (по движку): {hang['side']}")
    A(f"открытие корзины (движок):  {g['open_time_engine']}")
    A(f"открытие корзины (реконстр):{g['open_time_recon']}   <- вход, не подгонка")
    A(f"колен: движок {g['levels_engine']}  реконструкция {g['levels_recon']}   "
      f"{'СОВПАЛО' if g['levels_ok'] else 'РАСХОЖДЕНИЕ'}")
    A(f"плавающая: движок {_f(g['floating_engine'])}  реконструкция {_f(g['floating_recon'])}")
    A(f"разрыв {_f(g['floating_gap'])} = {g['floating_gap_pct']:+.2f}% при допуске "
      f"+-{g['tolerance_pct']:.1f}%   {'В ДОПУСКЕ' if g['floating_ok'] else 'ВНЕ ДОПУСКА'}")
    A("")
    A(f"ВЕРДИКТ ВОРОТ: {'ПРОЙДЕНЫ' if g['passed'] else 'НЕ ПРОЙДЕНЫ'}")
    if not g["passed"]:
        A("")
        A("Реконструкция НЕ воспроизводит базу без выкусывания, поэтому цена")
        A("выкусывания НЕ считалась. Реконструкция сознательно не подгонялась")
        A("под цифру движка. Диагноз - в разделе 6.")
        A("")
        A(res.get("diagnosis", ""))
        return "\n".join(L) + "\n"

    A("")
    A("-" * 78)
    A("2. ЛЕСТНИЦА: что именно тонет")
    A("-" * 78)
    A(f"{'колено':>7} {'открыто':>21} {'цена':>10} {'лот':>8} "
      f"{'ход от 1-го':>12} {'убыток на конце':>16}")
    for o, l in zip(res["orders"], res["final_losses"]):
        d = abs(o["open_price"] - res["orders"][0]["open_price"])
        A(f"{o['level']:>7} {o['open_time'][:19]:>21} {o['open_price']:>10.2f} "
          f"{o['lot']:>8.4f} {d:>12.2f} {_f(l):>16}")
    A(f"{'ИТОГО':>7} {'':>21} {'':>10} {sum(x['lot'] for x in res['orders']):>8.4f} "
      f"{'':>12} {_f(sum(res['final_losses'])):>16}")
    A("")
    A(f"ход цены против корзины от 1-го колена до конца ленты: {_f(res['adverse_move'])}"
      f" (в цене инструмента).")
    A(f"вся лестница укладывается в {_f(res['ladder_span'])}, все колена добраны за "
      f"{_f(res['fill_hours'], 1)} ч -")
    A("дальше корзина просто висела под уходящей ценой, новых ордеров в ней не появлялось.")
    A("")

    A("-" * 78)
    A("3. КОНЦЕНТРАЦИЯ УБЫТКА (главная цифра задания)")
    A("-" * 78)
    A("Три упорядочения одной и той же корзины - совпадают они или нет, и есть ответ:")
    A("  по колену  - k самых ГЛУБОКИХ (последних) колен;")
    A("  по убытку  - k ордеров с самым большим убытком;")
    A("  по лоту    - k ордеров с самым большим объёмом (ничьи решаются в пользу")
    A("               более глубокого колена, тем же правилом, что и при выкусывании).")
    A("")
    for name, title in (("by_level", "по колену (самые глубокие)"),
                        ("by_loss", "по убытку (самые убыточные)"),
                        ("by_lot", "по лоту (самые крупные)")):
        A(f"{title}:")
        A(f"{'k':>4} {'колена':>22} {'доля убытка':>13} {'доля лотов':>12}")
        for k in CONC_K:
            e = res["final_conc"][name].get(str(k))
            if not e:
                continue
            A(f"{k:>4} {str(e['levels']):>22} {100*e['loss_share']:>12.1f}% "
              f"{100*e['lots_share']:>11.1f}%")
        A("")
    A(res["conc_verdict"])
    A("")

    A("-" * 78)
    A("4. АНАТОМИЯ ПО ЧАСАМ (полный ряд - в anatomy.json; здесь срез по неделям)")
    A("-" * 78)
    A(f"{'час':>17} {'колен':>6} {'лоты':>8} {'цена':>9} {'плавающая':>13} "
      f"{'глуб.1':>8} {'глуб.2':>8} {'макс.уб.1':>10}")
    for r in res["hourly_digest"]:
        c1 = r["conc"]["by_level"].get("1", {}).get("loss_share", 0.0)
        c2 = r["conc"]["by_level"].get("2", {}).get("loss_share", 0.0)
        m1 = r["conc"]["by_loss"].get("1", {}).get("loss_share", 0.0)
        A(f"{r['hour'][:16]:>17} {r['levels']:>6} {r['lots']:>8.3f} {r['ask']:>9.2f} "
          f"{_f(r['floating']):>13} {100*c1:>7.1f}% {100*c2:>7.1f}% {100*m1:>9.1f}%")
    A("")

    A("-" * 78)
    A("5. ЦЕНА ВЫКУСЫВАНИЯ - что оно ЗАБУКИРУЕТ и что ОСВОБОДИТ")
    A("-" * 78)
    A("Все правила работают ВНУТРИ тонущей корзины: другая сторона не трогается")
    A("(решение оператора 11.08 - зачёт между сторонами и есть измеряемая")
    A("патология, и в однонаправленном прогоне другой стороны просто нет).")
    A("Продолжение остатка НЕ моделируется - это отдельный эксперимент.")
    A("")
    for depth in res["depths"]:
        rows = [c for c in res["cuts"] if c["depth_pct"] == depth]
        if rows and not rows[0].get("fired"):
            A(f"глубина {depth:g}% от депозита ({_f(depth/100*res['deposit'], 0)}): "
              f"НЕ СРАБОТАЛА, худшая плавающая за всё время {_f(rows[0]['worst_floating'])}")
            A("")
            continue
        if not rows:
            continue
        h = rows[0]
        A(f"глубина {depth:g}% от депозита ({_f(depth/100*res['deposit'], 0)}): срабатывает "
          f"{h['hour'][:16]}, живых колен {h['levels_live']}, цена {h['price']:.2f},")
        A(f"  плавающая корзины {_f(h['basket_floating'])}, прибыльных ордеров в корзине "
          f"{h['profitable_orders_available']}")
        A(f"  {'правило':>14} {'k':>2} {'колена':>16} {'забукирует':>13} "
          f"{'лотов':>7} {'маржа':>9} {'остаток плав.':>14} {'б/у было':>10} "
          f"{'б/у стало':>10} {'до б/у было':>12} {'стало':>9}")
        for c in rows:
            A(f"  {c['rule']:>14} {c['k']:>2} {str(c['cut_levels']):>16} "
              f"{_f(c['booked']):>13} {c['freed_lots']:>7.3f} {_f(c['freed_margin'], 0):>9} "
              f"{_f(c['rest_floating']):>14} {c['breakeven_old']:>10.2f} "
              f"{c['breakeven_new']:>10.2f} {c['dist_old']:>12.2f} {c['dist_new']:>9.2f}")
        A("")
    A("Чтение таблицы: 'забукирует' - убыток, который выкусывание ПЕРЕВОДИТ из")
    A("плавающего в реализованный (он не исчезает, он фиксируется). 'маржа' -")
    A("освобождённая маржа по формуле lot * контракт * цена / плечо. 'б/у' -")
    A("безубыток остатка (средневзвешенная цена открытия); 'до б/у' - на сколько")
    A("цена от него отстоит. Рост этого числа означает, что выкусывание отодвинуло")
    A("безубыток ДАЛЬШЕ от цены.")
    A("")

    A("-" * 78)
    A("6. ЧЕГО ЭТОТ ЗАМЕР НЕ ГОВОРИТ")
    A("-" * 78)
    for line in res["caveats"]:
        A("  - " + line)
    A("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("catalog_dir")
    ap.add_argument("run_id")
    ap.add_argument("symbol")
    ap.add_argument("date_from")
    ap.add_argument("date_to")
    ap.add_argument("--deposit", type=float, default=1_000_000.0)
    ap.add_argument("--leverage", type=int, default=500)
    ap.add_argument("--grace-days", type=int, default=21)
    ap.add_argument("--side", default="auto", choices=("auto", "buy", "sell"))
    ap.add_argument("--geometry", default="adaptive", choices=("adaptive", "static"))
    ap.add_argument("--depths", default=",".join(f"{d:g}" for d in DEFAULT_DEPTHS))
    ap.add_argument("--tolerance-pct", type=float, default=5.0)
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "run_catalog", "T61_CUT_ANATOMY"))
    ap.add_argument("--rebuild-baseline", action="store_true")
    ap.add_argument("--allow-mt5", action="store_true",
                    help="разрешить движку добирать данные из MT5 при промахе кэша "
                         "(по умолчанию промах = громкий отказ)")
    a = ap.parse_args(argv)

    date_from = datetime.fromisoformat(a.date_from)
    date_to = datetime.fromisoformat(a.date_to)
    depths = [float(x) for x in a.depths.split(",") if x.strip()]
    os.makedirs(a.out_dir, exist_ok=True)

    card = load_card(a.catalog_dir, a.run_id)
    cfg = build_cfg(card, a.symbol)

    # ---- stage 1: engine ground truth (cached - the only slow stage)
    bpath = os.path.join(a.out_dir, f"baseline_{a.run_id}.json")
    if os.path.exists(bpath) and not a.rebuild_baseline:
        baseline = json.load(open(bpath, encoding="utf-8"))
        print(f"[T61] база движка взята из {bpath}", flush=True)
    else:
        print("[T61] прогон движка для базы (тот же рецепт, что у hang_side.py)...", flush=True)
        baseline = engine_baseline(card, a.symbol, date_from, date_to, a.deposit,
                                   a.grace_days, a.leverage,
                                   require_cache=not a.allow_mt5)
        json.dump(baseline, open(bpath, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"[T61] движок отработал за {baseline['engine_seconds']} с -> {bpath}", flush=True)

    hang = pick_hang(baseline, a.side)
    side = hang["side"]

    # ---- stage 2: price path (grace-extended, clamped to what is cached)
    from python_bridge import symbol_spec, tick_cache
    spec = symbol_spec.load(a.symbol)
    pip_size = spec.pip_size
    usd_per_unit = spec.usd_per_unit_per_lot

    fetch_to = date_to + timedelta(days=a.grace_days)
    edge = tick_cache.cache_edge(a.symbol, date_from)
    if edge is not None and edge < fetch_to:
        fetch_to = edge
    times, bid, ask, tick_src = load_price_path(a.symbol, date_from, fetch_to)

    # ---- stage 3-4: geometry + reconstruction
    sched = None
    geo_mode = "статическая (базовые поля карточки, тиры лестницы как у движка)"
    if a.geometry == "adaptive":
        sched = schedule_for_side(cfg, a.symbol, date_from, fetch_to, side, pip_size)
        if sched is not None:
            geo_mode = ("адаптивная (grid_step * vol_ratio и mult / sqrt(vol_ratio) "
                        "по H1-расписанию, как в кампании)")
    max_levels = int(getattr(cfg, f"max_open_orders_base_{side}"))
    open_time = np.datetime64(str(hang["open_time"]).replace("Z", ""))
    orders = reconstruct_ladder(cfg, side, times, bid, ask, open_time, pip_size,
                                sched, max_levels)

    final_losses = order_floating(orders, side, float(bid[-1]), float(ask[-1]), usd_per_unit)
    recon_floating = sum(final_losses)

    gate = validate(len(orders), recon_floating, orders[0]["open_time"],
                    hang, a.tolerance_pct)

    res = {
        "run_id": a.run_id, "symbol": a.symbol,
        "window": [a.date_from, a.date_to], "grace_days": a.grace_days,
        "deposit": a.deposit, "leverage": a.leverage,
        "pip_size": pip_size, "usd_per_unit": usd_per_unit,
        "tick_source": tick_src, "n_ticks": int(len(times)),
        "geometry": {"mode": geo_mode, "requested": a.geometry},
        "baseline": {k: baseline[k] for k in ("net_profit", "net_profit_liquidation",
                                              "trades", "per_side", "engine_seconds")
                     if k in baseline},
        "hang": hang, "gate": gate,
        "orders": orders, "final_losses": final_losses,
        "depths": depths,
    }

    if not gate["passed"]:
        res["diagnosis"] = (
            "Диагноз: расхождение НЕ закрывалось подгонкой. Проверяемые причины по "
            "убыванию правдоподобия:\n"
            "  (1) расписание ADX-килсвитча - строка без геометрии трактуется тут как "
            "'геометрия прежняя', а движок может сбрасывать её на нативные умолчания;\n"
            "  (2) сторона котировки при доборе колена (bid против ask);\n"
            "  (3) кэп лота: тут компаундинг идёт от НЕобрезанного лота, как в "
            "margin_check;\n"
            "  (4) своп/комиссия в 'profit' цикла (оценочно 3-4 порядка ниже разрыва).")
        print(render_report(res))
        json.dump(res, open(os.path.join(a.out_dir, "anatomy.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1, default=str)
        with open(os.path.join(a.out_dir, "report.txt"), "w", encoding="utf-8") as f:
            f.write(render_report(res))
        return 2

    # ---- stage 5-7: anatomy + cuts
    hourly = hourly_anatomy(orders, times, bid, ask, side, usd_per_unit)
    cuts = price_cuts(orders, hourly, a.deposit, a.leverage, side, usd_per_unit, depths)

    lots = [o["lot"] for o in orders]
    final_conc = concentration(final_losses, lots)
    deep2 = final_conc["by_level"].get("2", {}).get("loss_share", 0.0)
    top_loss_level = final_conc["by_loss"]["1"]["levels"][0]
    top_lot_level = final_conc["by_lot"]["1"]["levels"][0]
    same = "СОВПАДАЮТ" if top_loss_level == top_lot_level else "НЕ СОВПАДАЮТ"
    n_at_max = final_conc.get("orders_at_max_lot", 0)
    res["conc_verdict"] = (
        f"Вердикт: 'самый убыточный' и 'самый крупный' ордера {same} "
        f"(колено {top_loss_level} против колена {top_lot_level}).\n"
        f"Максимальный лот {final_conc.get('max_lot', 0):.4f} делят между собой "
        f"{n_at_max} ордеров из {len(orders)} - потолок max_lot срезал мартингейл, "
        f"и\nниже этого колена лестница уже РОВНАЯ по объёму. Поэтому 'выкусить "
        f"самый крупный' - правило,\nкоторое здесь почти ни на что не указывает: "
        f"выбор внутри ничьей решает не объём, а порядок.\n"
        f"На два самых глубоких колена приходится {100*deep2:.1f}% убытка при "
        f"{100*final_conc['by_level']['2']['lots_share']:.1f}% лотов - "
        + ("убыток СКОНЦЕНТРИРОВАН в хвосте, выкусывание крупных снимает большую "
           "часть." if deep2 >= 0.4 else
           "убыток РАЗМАЗАН по лестнице, любое выкусывание - медленная капель."))

    res["hourly_digest"] = hourly[::168] + ([hourly[-1]] if hourly else [])
    res["adverse_move"] = abs((float(ask[-1]) if side == "sell" else float(bid[-1]))
                              - orders[0]["open_price"])
    res["ladder_span"] = abs(orders[-1]["open_price"] - orders[0]["open_price"])
    res["fill_hours"] = (times[orders[-1]["idx"]] - times[orders[0]["idx"]]) \
        / np.timedelta64(1, "h")
    res["final_conc"] = final_conc
    res["cuts"] = cuts
    res["caveats"] = [
        "Это ПЕРЕПИСЬ, а не A/B: что случилось бы с ОСТАТКОМ корзины после "
        "выкусывания, здесь не моделируется вообще.",
        "Логика тейк-профита и закрытия корзины не воспроизводится - движок уже "
        "сказал, что эта корзина не закрылась, реконструируется только её "
        "внутренняя структура.",
        "Своп и комиссия в поордерную плавающую не включены (для этой корзины они "
        "на 3-4 порядка ниже её убытка), поэтому мелкий остаточный разрыв с "
        "цифрой движка ожидаем и указан в воротах.",
        "Маржа считается по формуле lot * контракт * цена / плечо (та же, что в "
        "margin_check) - это оценка, а не хеджированный расчёт брокера.",
        "Одна корзина одного фолда. Два других висяка (db69bb67 в fold1_IS, "
        "b7ec0e21 в fold6_IS) тем же CLI - и до них картина не переносится.",
    ]

    rep = render_report(res)
    with open(os.path.join(a.out_dir, "report.txt"), "w", encoding="utf-8") as f:
        f.write(rep)
    json.dump({**res, "hourly": hourly}, open(os.path.join(a.out_dir, "anatomy.json"),
                                              "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=str)
    print(rep)
    print(f"[T61] отчёт -> {os.path.join(a.out_dir, 'report.txt')}")
    print(f"[T61] данные -> {os.path.join(a.out_dir, 'anatomy.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
