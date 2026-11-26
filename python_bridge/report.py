"""The "behavioral picture" of a tested config: the standard MT5-Tester-
report-equivalent metrics (profit factor, expected payoff, win/loss streaks,
Z-score, recovery factor) computed at the GRID-CYCLE level (not individual
deals - a "trade" for a martingale grid is a full cycle open-to-close, not
one order among many in the same basket), plus this project's own custom
metrics (Ulcer/Martin ratio, virtual-withdrawal ledger, day/hour/week
calendar breakdowns), plus a monthly/quarterly sub_periods breakdown of the
same metrics so a later bulk catalog query can find "profitable a long
time, then blew up on one specific stretch" episodes instead of only
seeing one aggregate number per run.

Deliberately does NOT touch deal-level concepts the native MT5 report has
(MFE/MAE per order, short/long trade split at the ORDER level) - those
describe individual order fills, which for a grid basket isn't the
meaningful unit; the cycle-level equivalents here (level distribution,
lifetime by direction) are what actually describes how the STRATEGY behaved.
"""

from __future__ import annotations

import math
from datetime import datetime

import pandas as pd

from .engine import calendar_stats
from .engine.equity import (
    _initial_ref_drawdown_episodes, build_equity_curve, martin_ratio, ulcer_index,
)
from .engine.ledger import run_ledger
from .walkforward import sub_period_boundaries


def _basic_stats(cycles: list) -> dict:
    """ВНИМАНИЕ НА ИМЯ `trades` (T-092): оно считает закрытые ЦИКЛЫ СЕТКИ
    (корзины), а у MT5 одноимённая метрика - это `STAT_TRADES`, то есть
    ПОЗИЦИИ (logic/bridge/bridge_result.mqh:37). На штормовом окне это 3115
    против 5946, почти вдвое, и поле с одним именем лежит в карточках
    каталога рядом с числом тестера.

    Имя `trades` СОХРАНЕНО намеренно: на нём стоят каталог (SQL-колонка),
    целевые функции, отсев мёртвых испытаний и все исторические карточки -
    переименование сломало бы сравнимость со всем, что уже посчитано.
    Вместо этого рядом кладётся `cycles` С ТЕМ ЖЕ значением и однозначным
    именем, а всякое место, где обе стороны показаны рядом, обязано
    подписывать, что именно считает каждая (проверяется
    tests/test_trades_vs_cycles.py)."""
    closed = [c for c in cycles if c.closed]
    n = len(closed)
    if n == 0:
        return {"trades": 0, "cycles": 0}

    profits = [c.profit for c in closed]
    wins = [p for p in profits if p > 0]
    losses = [p for p in profits if p < 0]

    gross_profit = sum(wins)
    gross_loss = sum(losses)  # negative
    net_profit = gross_profit + gross_loss

    return {
        "trades": n,
        # T-092: то же число под однозначным именем - см. шапку функции
        "cycles": n,
        "net_profit": round(net_profit, 2),
        "gross_profit": round(gross_profit, 2),
        "gross_loss": round(gross_loss, 2),
        "profit_factor": round(gross_profit / abs(gross_loss), 4) if gross_loss != 0 else None,  # None, not inf - inf isn't valid JSON and would corrupt catalog documents
        "expected_payoff": round(net_profit / n, 4),
        "win_count": len(wins),
        "loss_count": len(losses),
        "win_rate": round(len(wins) / n, 4),
        "largest_win": round(max(profits), 2),
        "largest_loss": round(min(profits), 2),
        "average_win": round(sum(wins) / len(wins), 4) if wins else 0.0,
        "average_loss": round(sum(losses) / len(losses), 4) if losses else 0.0,
    }


def _streaks(cycles: list) -> dict:
    """Scans closed cycles in chronological (close_time) order. Reports
    both the LONGEST streak by count and the streak with the largest
    cumulative profit/loss - MT5's own report distinguishes these as two
    different statistics (a long streak of tiny wins isn't the same thing
    as one that added up to a lot)."""
    closed = sorted((c for c in cycles if c.closed), key=lambda c: c.close_time)
    if not closed:
        return {}

    streaks = []  # list of (sign, count, cumulative_profit)
    sign = None
    count = 0
    cum = 0.0
    for c in closed:
        this_sign = c.profit > 0
        if this_sign != sign:
            if sign is not None:
                streaks.append((sign, count, cum))
            sign, count, cum = this_sign, 0, 0.0
        count += 1
        cum += c.profit
    streaks.append((sign, count, cum))

    win_streaks = [(cnt, cum) for s, cnt, cum in streaks if s]
    loss_streaks = [(cnt, cum) for s, cnt, cum in streaks if not s]

    def _max_by_count(streak_list):
        return max(streak_list, key=lambda x: x[0]) if streak_list else (0, 0.0)

    def _max_by_sum(streak_list, biggest=True):
        if not streak_list:
            return (0, 0.0)
        return max(streak_list, key=lambda x: x[1]) if biggest else min(streak_list, key=lambda x: x[1])

    longest_win = _max_by_count(win_streaks)
    longest_loss = _max_by_count(loss_streaks)
    biggest_win_streak = _max_by_sum(win_streaks, biggest=True)
    biggest_loss_streak = _max_by_sum(loss_streaks, biggest=False)

    return {
        "max_consecutive_wins": longest_win[0],
        "max_consecutive_wins_profit": round(longest_win[1], 2),
        "max_consecutive_losses": longest_loss[0],
        "max_consecutive_losses_profit": round(longest_loss[1], 2),
        "max_win_streak_profit": round(biggest_win_streak[1], 2),
        "max_win_streak_count": biggest_win_streak[0],
        "max_loss_streak_profit": round(biggest_loss_streak[1], 2),
        "max_loss_streak_count": biggest_loss_streak[0],
        "average_win_streak": round(sum(c for c, _ in win_streaks) / len(win_streaks), 2) if win_streaks else 0.0,
        "average_loss_streak": round(sum(c for c, _ in loss_streaks) / len(loss_streaks), 2) if loss_streaks else 0.0,
    }


def _z_score(cycles: list) -> float | None:
    """Wald-Wolfowitz runs test, as MT5's own report computes it: are
    wins/losses randomly distributed, or serially correlated (streakier or
    choppier than chance alone would produce)? N=total trades, W/L=win/loss
    counts, R=number of streaks ("runs"). None if there are too few trades
    for the statistic to be meaningful (needs both wins and losses present)."""
    closed = [c for c in cycles if c.closed]
    n = len(closed)
    if n < 2:
        return None

    w = sum(1 for c in closed if c.profit > 0)
    l = n - w
    if w == 0 or l == 0:
        return None

    closed_sorted = sorted(closed, key=lambda c: c.close_time)
    runs = 1
    for prev, cur in zip(closed_sorted, closed_sorted[1:]):
        if (prev.profit > 0) != (cur.profit > 0):
            runs += 1

    mean_runs = (2.0 * w * l) / n + 1
    variance = (2.0 * w * l * (2.0 * w * l - n)) / (n * n * (n - 1))
    if variance <= 0:
        return None
    return round((runs - mean_runs) / math.sqrt(variance), 4)


def _mt5_extras(closed: list, reference_deposit: float) -> dict:
    """The metrics the native MT5 report shows that the blocks above
    don't: AHPR/GHPR, Sharpe, LR correlation/SE, absolute/relative
    drawdowns, holding times - all cycle-level (a "trade" = a grid
    cycle), computed off the closed-balance step curve. Plus the USER
    metrics (2026-07-10): average/maximum drawdown OF THE INITIAL
    BALANCE - dips measured FROM THE STARTING DEPOSIT (episode minima
    below the deposit line), not from local maxima like MT5's own
    drawdowns."""
    out: dict = {}
    if len(closed) < 2:
        return out
    balance = [reference_deposit]
    for c in closed:
        balance.append(balance[-1] + c.profit)

    # per-cycle holding-period returns off the running balance
    rets = []
    for i, c in enumerate(closed):
        base = balance[i]
        rets.append(1.0 + (c.profit / base if base > 0 else 0.0))
    n = len(rets)
    ahpr = sum(rets) / n
    log_sum = sum(math.log(r) for r in rets if r > 0)
    ghpr = math.exp(log_sum / n) if all(r > 0 for r in rets) else None
    out["ahpr"] = round(ahpr, 6)
    out["ghpr"] = round(ghpr, 6) if ghpr is not None else None
    excess = [r - 1.0 for r in rets]
    mean_e = sum(excess) / n
    var_e = sum((e - mean_e) ** 2 for e in excess) / n
    out["sharpe_ratio"] = round(mean_e / math.sqrt(var_e), 4) if var_e > 0 else None

    # linear regression of the balance curve against the trade index
    m = len(balance)
    xs = range(m)
    mean_x, mean_y = (m - 1) / 2.0, sum(balance) / m
    sxx = sum((x - mean_x) ** 2 for x in xs)
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, balance))
    syy = sum((y - mean_y) ** 2 for y in balance)
    if sxx > 0 and syy > 0:
        r = sxy / math.sqrt(sxx * syy)
        out["lr_correlation"] = round(r, 4)
        slope = sxy / sxx
        sse = sum((y - (mean_y + slope * (x - mean_x))) ** 2 for x, y in zip(xs, balance))
        out["lr_std_error"] = round(math.sqrt(sse / (m - 2)), 2) if m > 2 else None

    # MT5-style drawdowns off the balance steps: absolute (below the
    # deposit), maximal in $ (with its %), relative in % (with its $)
    peak = balance[0]
    max_dd_abs = max_dd_abs_pct = 0.0
    max_dd_rel_pct = max_dd_rel_abs = 0.0
    min_bal = balance[0]
    for b in balance:
        peak = max(peak, b)
        dd = peak - b
        ddp = dd / peak * 100.0 if peak > 0 else 0.0
        if dd > max_dd_abs:
            max_dd_abs, max_dd_abs_pct = dd, ddp
        if ddp > max_dd_rel_pct:
            max_dd_rel_pct, max_dd_rel_abs = ddp, dd
        min_bal = min(min_bal, b)
    out["balance_absolute_drawdown"] = round(max(0.0, reference_deposit - min_bal), 2)
    out["balance_max_drawdown_abs"] = round(max_dd_abs, 2)
    out["balance_max_drawdown_abs_pct"] = round(max_dd_abs_pct, 2)
    out["balance_max_drawdown_rel_pct"] = round(max_dd_rel_pct, 2)
    out["balance_max_drawdown_rel_abs"] = round(max_dd_rel_abs, 2)

    # USER metrics: dips below the INITIAL deposit as episodes; depth of
    # an episode = deposit - its minimum. average over episodes + maximum
    dips, cur_min, below = [], None, False
    for b in balance:
        if b < reference_deposit:
            cur_min = b if not below else min(cur_min, b)
            below = True
        elif below:
            dips.append(reference_deposit - cur_min)
            below = False
    if below:
        dips.append(reference_deposit - cur_min)
    out["initial_balance_drawdown_max"] = round(max(dips), 2) if dips else 0.0
    out["initial_balance_drawdown_avg"] = round(sum(dips) / len(dips), 2) if dips else 0.0
    out["initial_balance_drawdown_episodes"] = len(dips)

    # holding times (overall; the per-direction split lives in
    # lifetime_hours_by_direction)
    lts = [c.lifetime_hours for c in closed]
    out["holding_hours_min"] = round(min(lts), 4)
    out["holding_hours_max"] = round(max(lts), 4)
    out["holding_hours_mean"] = round(sum(lts) / len(lts), 4)
    return out


def compute_metrics(cycles: list, reference_deposit: float = 10000.0,
                     floating_pnl_curve: list[tuple[object, float]] | pd.Series | None = None,
                     equity_stream: dict | None = None,
                     economic_events_broker_time: list | None = None,
                     economic_events_window_minutes: float = 60.0) -> dict:
    """The full behavioral-picture dict for ONE set of cycles (a whole
    test_run, or one sub_period slice of it - same function either way).

    floating_pnl_curve (per-tick mark-to-market P&L, straight off the
    engine) is optional and only ever available at the whole-test_run
    level - a sub_period slice only has closed-cycle records, no raw tick
    data of its own. Two Ulcer/Martin figures are always reported, mirroring
    the native MT5 report's own "balance" vs "equity" drawdown split:
    balance_* comes from the ledger's closed-cycle balance steps alone
    (always computable, coarser - misses intra-cycle floating pain), and
    equity_* from the real mark-to-market curve (only when
    floating_pnl_curve is supplied).

    economic_events_broker_time (task #77/T20, 2026-07-18): optional list
    of pd.Timestamp force-majeure event times already converted to broker
    server time (economic_events.to_broker_time()'s output) - None (the
    default, every existing caller unaffected) skips this entirely. When
    supplied, adds a "force_majeure" block via
    economic_events.force_majeure_summary() - see that function's
    docstring for what it does and does NOT claim (exposure only, not
    "survived only because of a manual pause")."""
    metrics = _basic_stats(cycles)
    metrics.update(_streaks(cycles))
    metrics["z_score"] = _z_score(cycles)

    # Liquidation view: a real MT5 pass force-closes whatever is still open
    # at the end of the data and REALIZES that floating P&L into the
    # tester's reported profit, while net_profit above counts closed cycles
    # only. Open snapshots carry their end-of-data mark-to-market in
    # .profit (engines fill it since 2026-07-08 - before that it was a 0.0
    # placeholder and a stuck losing grid was invisible here, the dominant
    # term of the v4 basket's py-vs-MT5 profit gaps). Any comparison
    # against a tester pass must use net_profit_liquidation, not net_profit.
    open_floating = sum(c.profit for c in cycles if not c.closed)
    metrics["open_cycle_floating"] = round(open_floating, 2)
    metrics["net_profit_liquidation"] = round(metrics.get("net_profit", 0.0) + open_floating, 2)

    closed = sorted((c for c in cycles if c.closed), key=lambda c: c.close_time)
    if closed:
        metrics.update(_mt5_extras(closed, reference_deposit))
        ledger = run_ledger(closed, reference_deposit)

        balance_curve = pd.Series(
            [reference_deposit] + [s.active_balance + s.withdrawn_profit for s in ledger],
        )
        balance_ui = ulcer_index(balance_curve)
        balance_mr = martin_ratio(metrics["net_profit"], balance_curve)
        metrics["balance_ulcer_index"] = round(balance_ui, 4)
        metrics["balance_martin_ratio"] = round(balance_mr, 4) if math.isfinite(balance_mr) else None

        # recovery_factor: MT5's own "Фактор восстановления" definition -
        # net profit over max absolute drawdown in $ (NOT the Ulcer Index,
        # which weighs depth AND duration together - this is depth alone,
        # at the single worst point, the number the catalog's SQL columns
        # and the rest of this project have used all along).
        running_max = balance_curve.cummax()
        max_dd_abs = float((running_max - balance_curve).max())
        metrics["max_drawdown"] = round(max_dd_abs, 2)
        metrics["recovery_factor"] = round(metrics["net_profit"] / max_dd_abs, 4) if max_dd_abs > 0 else None

        if equity_stream is not None:
            # precomputed by equity.equity_metrics_streaming() (speed step
            # 2B) - same numbers as the curve path below (max_dd bit-exact,
            # ulcer within the gate's 1e-9 band), without the caller ever
            # materializing a full-tick-length combined curve
            equity_ui = equity_stream["ulcer_index"]
            metrics["equity_ulcer_index"] = round(equity_ui, 4)
            mr = metrics["net_profit"] / equity_ui if equity_ui > 0 else float("inf")
            metrics["equity_martin_ratio"] = round(mr, 4) if math.isfinite(mr) else None

            equity_max_dd_abs = equity_stream["max_dd_abs"]
            metrics["equity_max_drawdown"] = round(equity_max_dd_abs, 2)
            metrics["equity_recovery_factor"] = round(metrics["net_profit"] / equity_max_dd_abs, 4) \
                if equity_max_dd_abs > 0 else None

            metrics["initial_equity_drawdown_max"] = round(equity_stream["initial_equity_drawdown_max"], 2)
            metrics["initial_equity_drawdown_avg"] = round(equity_stream["initial_equity_drawdown_avg"], 2)
            metrics["initial_equity_drawdown_episodes"] = equity_stream["initial_equity_drawdown_episodes"]
        elif floating_pnl_curve is not None and len(floating_pnl_curve) > 0:
            equity = build_equity_curve(floating_pnl_curve, closed, reference_deposit)
            equity_ui = ulcer_index(equity)
            metrics["equity_ulcer_index"] = round(equity_ui, 4)
            mr = martin_ratio(metrics["net_profit"], equity)
            metrics["equity_martin_ratio"] = round(mr, 4) if math.isfinite(mr) else None

            equity_running_max = equity.cummax()
            equity_max_dd_abs = float((equity_running_max - equity).max())
            metrics["equity_max_drawdown"] = round(equity_max_dd_abs, 2)
            metrics["equity_recovery_factor"] = round(metrics["net_profit"] / equity_max_dd_abs, 4) \
                if equity_max_dd_abs > 0 else None

            # USER metric (2026-07-11): equity dips below the FIXED starting
            # deposit, not MT5's own running-peak drawdown - see
            # _initial_ref_drawdown_episodes's docstring.
            ref_stats = _initial_ref_drawdown_episodes(equity.to_numpy(), reference_deposit)
            metrics["initial_equity_drawdown_max"] = round(ref_stats["max"], 2)
            metrics["initial_equity_drawdown_avg"] = round(ref_stats["avg"], 2)
            metrics["initial_equity_drawdown_episodes"] = ref_stats["episodes"]

        metrics["withdrawn_profit"] = round(ledger[-1].withdrawn_profit, 2)
        metrics["active_balance"] = round(ledger[-1].active_balance, 2)

        metrics["levels_distribution"] = _level_histogram(closed)
        metrics["lifetime_hours_by_direction"] = _lifetime_by_direction(closed)
        metrics["by_day_of_week"] = calendar_stats.by_day_of_week(closed).to_dict(orient="index")
        metrics["by_hour_of_day"] = calendar_stats.by_hour_of_day(closed).to_dict(orient="index")
        metrics["win_rate_by_direction"] = _win_rate_by_direction(closed)

    if economic_events_broker_time is not None:
        from . import economic_events
        # the FULL cycles list, not `closed` - a still-open cycle
        # (close_time=None) straddling a force-majeure window IS exposure,
        # exactly what a closed-only view would silently drop.
        metrics["force_majeure"] = economic_events.force_majeure_summary(
            cycles, economic_events_broker_time, economic_events_window_minutes,
        )

    return metrics


def _level_histogram(closed: list) -> dict:
    hist: dict[str, int] = {}
    for c in closed:
        key = str(c.levels) if c.levels < 4 else "4+"
        hist[key] = hist.get(key, 0) + 1
    return hist


def _lifetime_by_direction(closed: list) -> dict:
    out = {}
    for direction, label in ((1, "buy"), (-1, "sell")):
        matching = [c.lifetime_hours for c in closed if c.direction == direction]
        out[label] = {
            "count": len(matching),
            "mean_hours": round(sum(matching) / len(matching), 2) if matching else None,
            "min_hours": round(min(matching), 2) if matching else None,
            "max_hours": round(max(matching), 2) if matching else None,
        }
    return out


def _win_rate_by_direction(closed: list) -> dict:
    out = {}
    for direction, label in ((1, "buy"), (-1, "sell")):
        matching = [c for c in closed if c.direction == direction]
        wins = sum(1 for c in matching if c.profit > 0)
        out[label] = {
            "count": len(matching),
            "win_rate": round(wins / len(matching), 4) if matching else None,
        }
    return out


def compute_sub_periods(cycles: list, period_start: datetime, period_end: datetime, months: int = 1,
                         reference_deposit: float = 10000.0) -> list[dict]:
    """The "behavioral picture" - one compute_metrics() call per
    consecutive `months`-long slice of the test period, keyed by cycles
    whose open_time falls in that slice. Lets a later bulk catalog query
    find runs where an early sub-period looked great but a later one
    didn't, instead of only ever seeing one aggregate number."""
    result = []
    for start, end in sub_period_boundaries(period_start, period_end, months=months):
        start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end)
        in_period = [c for c in cycles if start_ts <= pd.Timestamp(c.open_time) < end_ts]
        metrics = compute_metrics(in_period, reference_deposit)
        metrics["period"] = [start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")]
        result.append(metrics)
    return result
