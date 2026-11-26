"""Loads the SAME replay schedule precompute_backtest_overrides.py writes
for the native EA (consumed there by logic/bridge/bridge_replay.mqh), so
the Python tick engine can be driven by the identical supervisor/ADX-regime
decision sequence - true apples-to-apples parity with the MT5-based
supervisor searches this project has been running, not a second,
potentially-diverging reimplementation of "what the supervisor decided and
when."

Schedule format (JSONL, one row per bar the supervisor re-evaluated):
{"time": <unix seconds int>, "long": {...overrides...}, "short": {...}}
where overrides is exactly what policy.py's build_overrides() returns:
either {"open_positions": true, "open_first_order": false} (trending
kill-switch) or the full {"open_positions": true, "open_first_order": true,
"grid_step": int, "take_proffit": int, "multi_lots_factor": float,
"mult_stop": int, "max_lot": float} (normal regime).

Semantics mirror bridge_replay.mqh exactly: before the first row's time,
nothing has been applied yet (base_settings, i.e. the untouched native
defaults, are in effect); at and after each row's time, that row's
overrides hold until the next row's time superjedes them; after the last
row, the last row's overrides persist for the remainder of the run.

APPLY TIMING (the engines' responsibility, not this class's): the EA calls
bridge_replay::process() from post_tick_handler - AFTER the tick's trading
logic - so a row is first TRADED one tick after the first tick at/after its
time, and the very first tick of a run always trades on base_settings. Both
tick engines implement that one-tick delay themselves; this class only
answers "which row was applied as of time t".
"""

from __future__ import annotations

import json
from dataclasses import replace

import numpy as np

from .settings import EngineSettings

_OVERRIDE_FIELDS = (
    "open_positions", "open_first_order",
    "grid_step", "take_proffit", "multi_lots_factor", "mult_stop", "max_lot",
)


class SettingsSchedule:
    def __init__(self, base_settings: EngineSettings, rows: list[dict], side: str):
        if not rows:
            raise ValueError("schedule has no rows - nothing to replay")

        self._base = base_settings
        self.times = np.array(
            [np.datetime64(int(row["time"]), "s") for row in rows], dtype="datetime64[ns]",
        )
        # raw per-row override dicts - ScheduleCursor (the engines' faithful
        # bridge_replay model) applies these one landed row at a time
        self._overrides = [row[side] for row in rows]
        # each row is a PARTIAL update (mirrors bridge_apply.mqh: a field
        # absent from the row's dict is left untouched, not reset to the
        # native default) - so this must chain from the previous row's
        # resulting settings, not re-apply fresh against base_settings
        # every time, or a trending kill-switch row (which omits grid_step/
        # take_proffit/etc. entirely) would wrongly snap those back to
        # whatever base_settings started with.
        self._settings_at = []
        current = base_settings
        for row in rows:
            current = self._apply(current, row[side])
            self._settings_at.append(current)

    @staticmethod
    def _apply(base: EngineSettings, overrides: dict) -> EngineSettings:
        fields = {k: v for k, v in overrides.items() if k in _OVERRIDE_FIELDS}
        if not fields:
            return base
        # bridge_apply.mqh semantics: an out-of-range tiered value is
        # REJECTED per field, keeping the current value - NOT clamped
        # (core #108 UPDATE 34: the old clamp squeezed a .set-native
        # MaxLotCoef=100 to 50 on its way through the schedule transport,
        # halving NZDCAD_s0's deep-level lots vs MT5). Bools and other
        # non-tiered fields pass through as before.
        return base.apply_supervisor_overrides(fields)

    @classmethod
    def load(cls, path: str, base_settings: EngineSettings, side: str) -> "SettingsSchedule":
        """side: "long" or "short" - matches the schedule file's own
        top-level keys (each row carries independent long/short overrides,
        even though today's policy.py always sends the identical dict to
        both sides)."""
        rows = []
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        return cls(base_settings, rows, side)

    @property
    def base_settings(self) -> EngineSettings:
        """The untouched native inputs every row is applied on top of. Read
        by engine/basket_state.py to re-seed a cursor at a carry-over
        boundary (T-221): the carried position is stored as OVERRIDE VALUES,
        which must land on the CONTINUATION's own base - its
        final_stop_trading is a later date than the previous run's."""
        return self._base

    def settings_at_index(self, idx: int) -> EngineSettings:
        """FULLY-CHAINED view (every row 0..idx applied cumulatively) - a
        valid reference for what the schedule WOULD produce if a tick landed
        on every row, but NOT what a real pass trades when the cursor jumps
        over rows (see ScheduleCursor). idx: a searchsorted-style index (see
        index_for_time) - -1 or any negative value means "before the first
        row", returning the untouched base_settings; an index past the end
        clamps to the last row."""
        if idx < 0:
            return self._base
        return self._settings_at[min(idx, len(self._settings_at) - 1)]

    def index_for_time(self, time) -> int:
        """Index of the LATEST schedule row whose time <= the given time -
        -1 if time is before every row."""
        return int(self.times.searchsorted(np.datetime64(time, "ns"), side="right")) - 1

    def settings_at_time(self, time) -> EngineSettings:
        return self.settings_at_index(self.index_for_time(time))

    def apply_overrides(self, settings: EngineSettings, idx: int) -> EngineSettings:
        """Apply exactly ONE row's overrides on top of `settings` - the
        building block ScheduleCursor uses."""
        return self._apply(settings, self._overrides[min(idx, len(self._overrides) - 1)])

    def make_cursor(self) -> "ScheduleCursor":
        return ScheduleCursor(self)


class ScheduleCursor:
    """bridge_replay.mqh's ACTUAL apply semantics, which differ from the
    fully-chained settings_at_index() view: process() advances its cursor
    (possibly over SEVERAL rows at once when ticks are sparse - most
    importantly one big jump over every pre-pass row on the run's first
    tick) and then applies ONLY the row it landed on. Rows the cursor
    jumped over are NEVER applied, so a partial (trending kill-switch)
    landing row rides on the EA's INPUT DEFAULTS rather than on the
    accumulated effect of the skipped rows.

    Found 2026-07-08 on 3c0fb03d's first cycle: the real pass landed on a
    {open_first_order: false} row at start and traded the native
    GridStep=16/TakeProffit=14 defaults underneath it (2 levels, +2.80),
    while python's chained view had accumulated grid_step=11/take_proffit=23
    out of pre-pass rows no tick ever landed on (10 levels, +69.48).

    One instance per engine run; times only move forward."""

    def __init__(self, schedule: SettingsSchedule):
        self._sched = schedule
        self._idx = -1
        self._settings = schedule.settings_at_index(-1)  # input defaults

    def seed(self, idx: int, settings: EngineSettings) -> None:
        """Place a FRESH cursor where a previous run's cursor stood (T-221
        carry-over). Only meaningful before the first settings_for_index()
        call of a resumed run.

        The alternative - letting the resumed run's fresh cursor jump
        straight to the already-reached row - is NOT the same thing: this
        class applies ONLY the row it lands on, so landing on a trending
        kill-switch row (which carries no geometry at all) would drop the
        grid_step/take_proffit the continuous run was still trading and fall
        back to the .set's native inputs. Seeding carries the accumulated
        effect of every row that actually landed."""
        self._idx = int(idx)
        self._settings = settings

    def settings_for_index(self, idx: int) -> EngineSettings:
        if idx > self._idx:
            # rows (self._idx, idx) exclusive-inclusive: only idx applies
            self._settings = self._sched.apply_overrides(self._settings, idx)
            self._idx = idx
        return self._settings
