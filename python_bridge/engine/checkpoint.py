"""Engine state checkpoint/resume - lets a grid's trading history CONTINUE
across a catalog card's window boundary instead of restarting flat.

Why this exists (2026-07-13, user idea): extending a card's tested window
(scripts/extend_card_window.py) used to always start a brand-new engine at
`old_period_end + 1 day` - any grid still mid-cycle at that boundary lost
its open orders, accrued costs, gate cooldowns and schedule position with
no trace, and the new period's own grace tail could even re-simulate
calendar days the OLD period's own grace had already resolved (with a
different, incompatible account state). This module is the "does a real
transplant of the engine's internal state work at all" question, answered
with tests (tests/test_engine_state_resume_probe.py) BEFORE this was
built: a full copy of a fast engine's __dict__ onto a fresh instance,
continued with new ticks, reproduces a single uninterrupted run bit-for-
bit - across schedule/ADX-regime changes, an active spread-gate cooldown,
and multi-night swap/commission accrual. This module just wraps that
proven mechanism as save/load helpers.

What's captured: everything on the engine instance EXCEPT the per-run
OUTPUT containers (cycles/curve materialization caches) - see
_RESET_ON_RESUME. Orders, pending stops, gate timers, schedule position,
realized profit, swap/commission totals, TP caches and their version
counters, drawdown-guard state - all of it, via plain pickle (every field
on TickGridEngine/VectorizedTickGridEngine is a dataclass instance,
numpy array, or other plain-picklable object - confirmed by the resume-
probe tests already exercising this exact attribute set through a
zero-copy in-process transplant; pickle adds serialization but not a new
category of object).

FIXED 2026-07-13 (found by a real supervisor_worker.py end-to-end test -
tests/test_supervisor_worker_checkpoint.py): a resumed run() call's FIRST
tick used to still get VectorizedTickGridEngine._sync_schedule()'s
"last_processed_time is None" treatment - applying the schedule's NATIVE
EA INPUT DEFAULTS for that one tick (a deliberate model of a genuine
EA-attach moment - see engine/schedule.py's ScheduleCursor docstring)
instead of honoring the correctly-transplanted mid-schedule position.
Harmless when the resume boundary happened to land exactly on a schedule
row's own timestamp (both engine-level resume-probe tests only exercised
that case) but spuriously affected grid-add/TP decisions at an arbitrary
resume boundary otherwise - confirmed live, a real seed/settings
combination produced one extra grid level a genuine continuous run never
would. Fixed by giving VectorizedTickGridEngine.run() a `resume: bool`
parameter (default False - zero behavior change for every pre-existing
caller): when True, run() still rebuilds a FRESH _sched_cursor from
self.schedule (self.schedule/settings are never checkpoint-restored -
see _RESET_ON_RESUME above - specifically so a resumed continuation
picks up ITS OWN period's final_stop_trading), but derives self.settings
from that fresh cursor at the row _sched_next_row - 1 (the checkpoint-
restored, already-reached row) instead of settings_for_index(-1)'s
native-attach defaults, and leaves _sched_next_row/_sched_row_dirty
exactly as load_checkpoint() restored them. _sync_schedule()'s first-tick
branch then only re-applies settings_for_index(-1) when _sched_row_dirty
is still True (the genuine-fresh-attach signal) - a resumed engine
inherits that flag already False from its checkpointed source, so the
row-correct settings run() just derived are left untouched. Without both
halves of this fix the row-application step falls through the cracks
entirely: an early version that only added the _sched_row_dirty guard
(without also re-deriving settings from the fresh cursor at the resumed
row) left self.settings stuck at its raw construction-time value - the
schedule's row override was simply never applied for the whole resumed
run - a much worse regression than the original one-tick blip, caught by
this same end-to-end test before this fix shipped. run_one_trial
(supervisor_worker.py) passes resume=True automatically whenever
resume_from_checkpoints applies to that side.

NOT YET AN ACTIVE BUG (2026-07-15: now GUARDED, not just documented).
This whole module - and the `resume` fix above - only covers
VectorizedTickGridEngine (the FAST engine). TickGridEngine (tick_core.py,
the slow/reference engine - the only one that supports deferred
start_time, i.e. satellite-leg "podsadka" via run_portfolio/
basket_builder.py) has the exact same unconditional-on-every-run()
schedule reset pattern (see its run(), around the
`self._sched_cursor = self.schedule.make_cursor(); self.settings =
self._sched_cursor.settings_for_index(current_schedule_idx)` lines) - no
`resume` parameter, no dirty-flag guard, nothing. Today that's harmless
because nothing wires resume_from_checkpoints/save_checkpoint_paths into
TickGridEngine or run_portfolio() at all - satellites never go through a
checkpoint. But if someone ever DOES point load_checkpoint() at a
TickGridEngine (e.g. while wiring checkpointing into run_portfolio()),
silently running its unfixed run() afterward would reproduce the exact
class of bug fixed above - just unfixed, and much harder to notice
(satellite/portfolio runs don't have the same MT5 cross-check discipline
the fast-engine card flow does). load_checkpoint() below now REFUSES this
loudly instead of leaving it latent: the engine's CLASS must declare
`supports_checkpoint_resume = True`, or load_checkpoint() raises
NotImplementedError naming it. Porting TickGridEngine's CHECKPOINT path the
SAME two-part treatment done here (rebuild the cursor fresh for the new
period's final_stop_trading, but derive settings from the resumed row
instead of native EA-attach defaults) is what earns that declaration for
that engine; do not assume the fast-engine fix already covers it.

UPDATED 07.09.2026 (T-221). This guard used to probe `run()`'s SIGNATURE
for a `resume` parameter - deliberately, so any engine that grew real
resume support was recognised without editing this file. T-221 then gave
TickGridEngine.run() a `resume` parameter for a different continuation
source, the portable JSON basket state (engine/basket_state.py), which
carries the mid-schedule cursor position inside the state file. A pickle
carries no such field, so the signature had started answering "yes" for an
engine that still cannot honour a CHECKPOINT resume - the probe stopped
meaning what the guard read into it, and the guard's own test is what said
so. Hence the explicit declaration. Carry-over does NOT go through this
module: it has its own, narrower state and its own resume plumbing.

What is NOT handled here (left to the caller):
- WHICH deposit/reference_deposit a continuation should use - the engine
  itself has no concept of "the pass's deposit", only realized_total
  (profit relative to whatever baseline the caller's metrics computation
  uses) - see run_one_trial's own deposit handling.
- Pairing a two-sided ("both") card's long/short checkpoints together -
  each side's engine gets its own checkpoint file; the caller is
  responsible for saving/loading both under a shared naming convention.
- Checkpoint format versioning / forward compatibility across engine
  code changes - a checkpoint saved by one version of the engine classes
  is only meant to be loaded by a matching version. No schema migration
  exists; a mismatch will pickle-load successfully but may silently
  carry stale/wrong fields if the class shape changed. Treat checkpoints
  as short-lived (until the next card update), not an archival format.
"""
from __future__ import annotations

import pickle

# Per-run OUTPUT containers - what run() itself appends to / materializes,
# not state a resumed cycle needs to know about. Matches
# tests/test_engine_state_resume_probe.py's _RESET_ON_RESUME exactly -
# keep these in sync if that set ever grows.
_RESET_ON_RESUME = {
    "cycles", "_curve_times", "_curve_prices", "_float_mat",
    # "settings"/"schedule" (2026-07-13, found by a real supervisor_
    # worker.py end-to-end test, not just the lower-level engine tests -
    # the discrepancy was subtle enough that excluding "settings" ALONE
    # looked like a no-op at first): a checkpoint saved from an OLD
    # judged period's own construction has base.final_stop_trading baked
    # into BOTH `settings` AND `schedule` (SettingsSchedule wraps the
    # SAME `base` object every row's settings are built FROM) at that
    # period's OWN date_to. A continuation naturally wants a NEW, later
    # final_stop_trading (its own judged window can legitimately open
    # brand-new grids the old one couldn't).
    #
    # Excluding "settings" alone did NOT fix this: VectorizedTickGridEngine.
    # run() unconditionally resets `self.settings` from `self.schedule`
    # at the START of every call (`self._sched_cursor =
    # self.schedule.make_cursor(); self.settings = self._sched_cursor.
    # settings_for_index(-1)` - see tick_core_fast.py) whenever a
    # schedule is attached, which supervisor_worker.py's run_one_trial
    # ALWAYS does - so a freshly-excluded-but-still-checkpointed
    # `schedule` silently overwrote the correctly-fresh `settings` right
    # back to the OLD boundary's values the moment run() started. The
    # actual fix needs both excluded: a fresh `schedule` (built from
    # THIS call's own correct base/final_stop_trading) left in place,
    # PLUS run()'s own automatic "_sched_next_row=0, catch up through
    # every row whose time <= the first tick processed" reset (which
    # happens regardless of what's transplanted) naturally re-derives
    # the correct mid-schedule settings even without _sched_next_row
    # itself being meaningfully preserved - confirmed by the schedule
    # test in test_engine_state_resume_probe.py, which passes whether or
    # not _sched_next_row survives, because catch-up is self-correcting
    # as long as the SCHEDULE ROWS themselves (not the wrapper object)
    # are the same. _sched_cursor/_sched_next_row/_sched_row_dirty are
    # still left IN the transplant (harmless - run() overwrites them
    # unconditionally too), not worth a separate exclusion.
    "settings", "schedule",
}


def checkpoint_state(engine) -> dict:
    """Everything on `engine` worth carrying into a resumed run - see
    module docstring for exactly what that means. A plain dict, not yet
    written anywhere - see save_checkpoint()."""
    return {k: v for k, v in vars(engine).items() if k not in _RESET_ON_RESUME}


_CKPT_FORMAT = 2


def save_checkpoint(engine, path: str, meta: dict | None = None) -> None:
    """Pickles checkpoint_state(engine) to `path`. Called right after the
    tick feed for a card's judged window [date_from, date_to) finishes
    (see run_one_trial's split-at-date_to point), before the grace tail
    continues on the SAME engine instance - the checkpoint is a snapshot
    at that boundary, not at the end of the whole run.

    meta (format v2, 2026-07-17, task #63): a small caller-owned dict
    carried alongside the engine state - notably `schedule_date_from`,
    the ORIGINAL run's date_from. The 2026-07-13 design already stated
    the resume contract out loud ("catch-up is self-correcting as long
    as the SCHEDULE ROWS themselves are the same") but nothing ENFORCED
    it: a continuation that rebuilds rows from its OWN window's bar
    lookback gets warmup-dependent row CONTENT (ADX/vol_ratio are
    recursively smoothed) different from the continuous run's rows at
    the same timestamps - the first real-tick end-to-end gate
    (scripts/verify_checkpoint_resume.py) failed exactly on this, 185
    split trades vs 150 continuous, and turning the ADX gate off did
    not fix it (the whole schedule pipeline is warmup-dependent, not
    just ADX). run_one_trial now reads this meta and rebuilds bars/rows
    from the original anchor so the row prefix is bit-identical."""
    payload = {"__ckpt_format__": _CKPT_FORMAT,
               "state": checkpoint_state(engine),
               "meta": dict(meta or {})}
    with open(path, "wb") as f:
        pickle.dump(payload, f)


def _read_payload(path: str) -> tuple[dict, dict]:
    with open(path, "rb") as f:
        obj = pickle.load(f)
    if isinstance(obj, dict) and obj.get("__ckpt_format__") == _CKPT_FORMAT:
        return obj["state"], obj.get("meta") or {}
    return obj, {}  # v1: the raw state dict, no meta


def read_checkpoint_meta(path: str) -> dict:
    """The meta dict alone (empty for a v1 checkpoint) - lets
    run_one_trial pick the schedule anchor BEFORE constructing engines,
    without loading state onto anything yet."""
    _, meta = _read_payload(path)
    return meta


def load_checkpoint(engine, path: str) -> dict:
    """Restores a previously-saved checkpoint onto `engine` (already
    constructed with the correct settings/pip_size/contract_size/is_buy/
    delay_model/etc for the CONTINUATION period - those get overwritten
    by the checkpoint's own values anyway, matching the proven resume-
    probe pattern of transplanting the ENTIRE prior state, not a curated
    subset). Call this instead of starting the engine flat, then run()
    the continuation period's ticks on it.

    Refuses (NotImplementedError) unless the engine's CLASS declares
    `supports_checkpoint_resume = True` - see the module docstring's "NOT YET
    AN ACTIVE BUG" section for the bug this guard exists to prevent.

    THE PROBE CHANGED 07.09.2026 (T-221), and the reason matters. It used to
    ask whether `run()` has a `resume` parameter - deliberately a signature
    check, so any engine that grew real resume support was recognised without
    touching this file. T-221 then gave TickGridEngine.run() a `resume`
    parameter for a DIFFERENT continuation source: the portable JSON basket
    state (engine/basket_state.py), which carries the mid-schedule cursor
    position IN THE STATE FILE. A pickled checkpoint carries no such field, so
    the slow engine's resume branch falls back to bridge_replay's
    native-attach defaults for it - i.e. the signature probe had started
    answering "yes" to an engine that still cannot honour a CHECKPOINT
    resume. An absence read as proof, in reverse: the parameter's presence
    stopped meaning what the guard read into it. The declaration is explicit
    now; the fix that earns it for the slow engine is deriving the cursor
    position from the checkpoint's own restored state, and it is not written."""
    if not getattr(type(engine), "supports_checkpoint_resume", False):
        raise NotImplementedError(
            f"{type(engine).__name__} does not declare supports_checkpoint_resume "
            "- load_checkpoint() only supports engines whose run() honours a "
            "PICKLED checkpoint's mid-schedule position (currently "
            f"VectorizedTickGridEngine). Loading this checkpoint onto a "
            f"{type(engine).__name__} and calling its run() would silently "
            "reproduce the schedule fresh-start bug fixed in "
            "VectorizedTickGridEngine on 2026-07-13 (see this module's "
            "docstring). NB a `resume` parameter is no longer the probe: "
            "TickGridEngine has one since T-221 for the JSON carry-over path "
            "(engine/basket_state.py), which supplies the cursor position a "
            "checkpoint does not carry - use that instead, or port the "
            "two-part resume fix to this engine's checkpoint path first."
        )
    state, meta = _read_payload(path)
    for key, value in state.items():
        setattr(engine, key, value)
    return meta
