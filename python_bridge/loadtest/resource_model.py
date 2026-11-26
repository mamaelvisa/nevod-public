# -*- coding: utf-8 -*-
"""Window-aware resource planning (2026-07-20, user request: a dynamic
survivor-round optimizer starts on a small window and expands it; each
round must AUTO-size how many workers fit per machine, no hand-tuning).

Two pieces:

1. estimate_worker_peak_mb(symbol, from, to): the per-worker RSS a single
   backtest of THIS window will peak at. After the task-A memory fix the
   engine's private footprint is dominated by O(tick_count) numpy arrays
   (task A profile: a flat ~650-716MB across a 13M-tick EURUSD year, the
   floating curve no longer accumulating), so the model is linear in the
   window's tick count:  BASE_MB + SLOPE_MB_PER_MTICK * ticks/1e6 . The
   tick count comes from the cached .npy sidecar size (one stat call, no
   run). Recalibrated 2026-07-20 - the OLD scheduler constant (220MB/Mtick)
   was the PRE-task-A slope and now over-reserves ~4x.

2. plan_workers(machine, per_worker_mb): the worker count that fits on a
   machine - reserve each worker's FULL estimate against TOTAL ram x a
   fraction (leaving the OS + tick-mmap page-cache working set resident,
   same shape as batch_runner.memory_worker_cap and the 2026-07-19 swap-
   thrash fix), then clamp to the usable core count. This is the ONE place
   that turns "a window" into "N workers here"; both the local scheduler
   and the RemoteSpec for a round read it, so a 3-month round packs many
   workers and a 4-year round few, automatically.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime

from .. import tick_cache

# Linear peak model (task-A engine). Fitted from measured points:
#   13.0M ticks (EURUSD 2024-07..2025-07) -> 716MB peak (profile 2026-07-20)
# BASE_MB is the interpreter+numpy+module floor a near-empty run holds
# (~90MB observed at t=0 in the same profile); SLOPE closes the fit and is
# re-checked against a second, short-window measurement in
# tests/test_resource_model.py so a future engine change that breaks the
# linearity is caught, not silently mis-budgeted.
BASE_MB = 90.0
SLOPE_MB_PER_MTICK = 48.0
# multiplicative safety margin on the estimate before it becomes a
# reservation - covers denser symbols/configs peaking above the EURUSD fit
# and normal run-to-run variance (same spirit as the campaign's 1.1x).
DEFAULT_MARGIN = 1.25


@dataclass(frozen=True)
class Machine:
    """A compute host's resource envelope. ram_mb/cores are what the
    planner divides up; reserve_cores stays free for the OS + the
    controller itself; mem_fraction is the share of TOTAL ram workers may
    reserve (the rest holds the OS and the tick-mmap page-cache working
    set - see plan_workers)."""
    name: str
    ram_mb: float
    cores: int
    reserve_cores: int = 2
    mem_fraction: float = 0.85


def window_tick_count(symbol: str, date_from: datetime, date_to: datetime,
                      cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> int | None:
    """Tick count of a cached window WITHOUT loading it: the .times.npy
    sidecar is int64, so byte-size // 8 is the count. Returns None if the
    window isn't cached (the caller then falls back to a scaled estimate)."""
    path = tick_cache._cache_path(symbol, date_from, tick_cache._clamp_future(date_to), cache_dir)
    for suffix, _col in tick_cache._SIDECARS:
        if suffix == ".times.npy":
            p = path + suffix
            try:
                return os.path.getsize(p) // 8
            except OSError:
                return None
    return None


def estimate_worker_peak_mb(symbol: str, date_from: datetime, date_to: datetime,
                            tick_count: int | None = None,
                            cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> float:
    """Per-worker peak RSS (MB) for one backtest of this window. Uses the
    cached tick count when available; otherwise scales from the window's
    calendar span against a nominal FX density (~13M ticks/year) so an
    uncached window still gets a sane, slightly conservative number."""
    if tick_count is None:
        tick_count = window_tick_count(symbol, date_from, date_to, cache_dir)
    if tick_count is None:
        years = max((date_to - date_from).days, 1) / 365.0
        tick_count = int(13_000_000 * years * 1.1)  # +10% conservative for the unknown
    return BASE_MB + SLOPE_MB_PER_MTICK * (tick_count / 1e6)


def plan_workers(machine: Machine, per_worker_mb: float, margin: float = DEFAULT_MARGIN,
                 hard_cap: int | None = None) -> int:
    """How many workers of this per-worker footprint fit on the machine.
    RAM-bound OR core-bound, whichever is smaller; never below 1."""
    reservation = max(per_worker_mb * margin, 1.0)
    mem_cap = int(machine.ram_mb * machine.mem_fraction / reservation)
    core_cap = max(machine.cores - machine.reserve_cores, 1)
    n = max(1, min(mem_cap, core_cap))
    if hard_cap is not None:
        n = min(n, hard_cap)
    return n


def plan_round(symbol: str, date_from: datetime, date_to: datetime,
               machines: list[Machine], margin: float = DEFAULT_MARGIN,
               hard_cap_per_machine: int | None = None,
               cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> dict:
    """The full per-round plan: estimate the window's per-worker footprint
    once, then size every machine from it. Returns a dict the survivor-round
    driver feeds straight into local_workers + each RemoteSpec, plus the
    numbers for telemetry/logging."""
    est = estimate_worker_peak_mb(symbol, date_from, date_to, cache_dir=cache_dir)
    ticks = window_tick_count(symbol, date_from, date_to, cache_dir)
    per_machine = {m.name: plan_workers(m, est, margin, hard_cap_per_machine) for m in machines}
    return {
        "symbol": symbol,
        "window": (date_from.isoformat(), date_to.isoformat()),
        "tick_count": ticks,
        "est_peak_mb": round(est, 1),
        "reservation_mb": round(est * margin, 1),
        "workers_per_machine": per_machine,
        "total_workers": sum(per_machine.values()),
    }
