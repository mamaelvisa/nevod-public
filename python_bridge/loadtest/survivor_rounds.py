# -*- coding: utf-8 -*-
"""Survivor-round optimization driver (2026-07-20, user request).

The scenario: start a mass run on a SMALL window (say 3 months), drop every
config the account died on, EXPAND the window (6 months, then a year, ...),
and re-run only the survivors - each round cheaper per job than the last is
long, but on a shrinking field. The point the user made: resource
allocation must be DYNAMIC and automatic - a 3-month round should pack a
box to its cores, a multi-year round to a handful of workers, with nobody
hand-tuning `--max-workers`.

This driver is the orchestration; resource_model.py is the sizing brain
(estimate this window's per-worker footprint -> workers per machine), and
dispatch.run_jobs is the executor (one shared queue feeding both machines,
now with the controller-lease so a killed round can't orphan the box).

  survivors, history = run_survivor_rounds(
      jobs, symbol="EURUSD",
      windows=[("2024-04-01","2024-07-01"),   # 3mo
               ("2024-01-01","2024-07-01"),   # 6mo
               ("2023-07-01","2024-07-01")],  # 12mo
      machines=[LOCAL, FARMNODE], scratch=..., worker_flags=[...])

Each round re-stamps every surviving job's __date_from__/__date_to__ to the
round's window (the same job/config, a longer test), so a job dict carries
its config and the driver owns the window.
"""
from __future__ import annotations

import time
from datetime import datetime

from ..dispatch import RemoteSpec, run_jobs
from .resource_model import Machine, plan_round


def default_survives(result: dict) -> bool:
    """A config survives a window if the account was NOT liquidated on it
    (engine/stop_out.py's post-hoc breach detection, which requires the run
    to pass --check-stop-out). A run with no stop_out block (feature off)
    is treated as surviving - the caller opted out of the death test."""
    so = (result or {}).get("stop_out") or {}
    outcome = so.get("outcome") or {}
    return not outcome.get("stopped_out", False)


def _iso(d) -> str:
    return d if isinstance(d, str) else d.isoformat()


def _as_dt(d) -> datetime:
    return d if isinstance(d, datetime) else datetime.fromisoformat(d)


def viability_pregate(round_jobs: dict[str, dict], symbol: str, date_from, date_to,
                      deposit: float, leverage: int, stop_out_pct: float
                      ) -> tuple[dict[str, dict], dict[str, str]]:
    """Analytic viability screen (task #17) BEFORE a round's tick sim: drop
    every config the account is CERTIFIED to liquidate on this window's worst
    historical adverse excursion. One excursion profile + representative
    price per window (cheap vs the sims it saves), then an O(levels) screen
    per config. An op_stop/inc_lot death is only ADVISORY (the no-gap death
    distance may understate depth) so it is NOT dropped - kept for the sim.
    Returns (survivors, {dropped_key: reason})."""
    import dataclasses

    from .. import tick_cache
    from ..config import SupervisorConfig
    from .excursion import profile_for_symbol
    from .viability import screen_config

    prof = profile_for_symbol(symbol, date_from, date_to, require_cache=False)
    df = tick_cache.load_or_fetch_mmap(symbol, date_from, date_to, require_cache=False)
    price = float((df["bid"].to_numpy()[0] + df["ask"].to_numpy()[0]) * 0.5)
    fields = {f.name for f in dataclasses.fields(SupervisorConfig)}

    kept: dict[str, dict] = {}
    dropped: dict[str, str] = {}
    for k, cfg in round_jobs.items():
        sc = SupervisorConfig(symbol=symbol,
                              **{kk: vv for kk, vv in cfg.items() if kk in fields})
        v = screen_config(sc, symbol, prof, price=price, deposit=deposit,
                          leverage=leverage, stop_out_pct=stop_out_pct)
        if (not v.survives) and (not v.advisory):
            dropped[k] = v.reason
        else:
            kept[k] = cfg
    return kept, dropped


def run_survivor_rounds(jobs: dict[str, dict], symbol: str,
                        windows: list[tuple], machines: list[Machine],
                        scratch: str, worker_flags: list[str],
                        survives=default_survives,
                        remote_host: str = "worker@192.0.2.40",
                        remote_name: str = "farmnode", local_name: str = "local",
                        job_timeout: int = 7200, hard_cap_remote: int | None = None,
                        pregate: bool = False, deposit: float = 10000.0,
                        leverage: int = 500, stop_out_pct: float = 50.0,
                        on_round=None) -> tuple[dict[str, dict], list[dict]]:
    """Run `jobs` through the expanding `windows`, keeping only survivors
    between rounds. Returns (final_survivors, per_round_history). Resource
    sizing per round is automatic via resource_model.plan_round.

    machines: the first whose name == local_name drives run_jobs'
    local_workers; the first whose name == remote_name (if present) becomes
    the RemoteSpec. Extra machines inform planning/telemetry only (run_jobs
    currently executes on local + one remote).
    on_round(round_dict): optional callback after each round (live logging).
    """
    survivors = dict(jobs)
    history: list[dict] = []
    local_m = next((m for m in machines if m.name == local_name), None)
    remote_m = next((m for m in machines if m.name == remote_name), None)

    for idx, (w_from, w_to) in enumerate(windows):
        if not survivors:
            break
        df, dt = _as_dt(w_from), _as_dt(w_to)
        plan = plan_round(symbol, df, dt, machines, hard_cap_per_machine=hard_cap_remote)

        # re-stamp every surviving job to THIS round's window (same config,
        # longer test) - the driver owns the window, the job owns the config
        round_jobs = {}
        for k, cfg in survivors.items():
            j = dict(cfg)
            j["__symbol__"] = symbol
            j["__date_from__"] = _iso(df)
            j["__date_to__"] = _iso(dt)
            round_jobs[k] = j

        pregated: dict[str, str] = {}
        if pregate:
            round_jobs, pregated = viability_pregate(
                round_jobs, symbol, df, dt, deposit, leverage, stop_out_pct)
            # a config certified dead on this window is dropped from the
            # survivor pool too (it never reaches the sim, never revives)
            for k in pregated:
                survivors.pop(k, None)
            if not round_jobs:
                history.append({"round": idx, "window": (_iso(df), _iso(dt)),
                                "plan": plan, "entered": 0, "completed": 0,
                                "failed": 0, "survived": 0, "died": 0,
                                "pregated": len(pregated), "seconds": 0.0})
                break

        local_workers = plan["workers_per_machine"].get(local_name, 1) if local_m else 0
        remote = None
        if remote_m is not None:
            remote = RemoteSpec(
                host=remote_host,
                max_workers=plan["workers_per_machine"][remote_name],
                mem_per_worker_mb=plan["reservation_mb"],
                job_timeout_sec=job_timeout,
            )
        telemetry: dict = {}
        t0 = time.time()
        results, failures = run_jobs(
            round_jobs, symbol, _iso(df), _iso(dt), worker_flags, scratch,
            local_workers=max(local_workers, 1), remote=remote,
            job_timeout=job_timeout, telemetry=telemetry, progress=False,
        )
        next_survivors = {k: survivors[k] for k in results if survives(results[k])}
        rec = {
            "round": idx,
            "window": (_iso(df), _iso(dt)),
            "plan": plan,
            "entered": len(round_jobs),
            "completed": len(results),
            "failed": len(failures),
            "survived": len(next_survivors),
            "died": len(results) - len(next_survivors),
            "pregated": len(pregated),
            "seconds": round(time.time() - t0, 1),
        }
        history.append(rec)
        if on_round is not None:
            on_round(rec)
        survivors = next_survivors
    return survivors, history
