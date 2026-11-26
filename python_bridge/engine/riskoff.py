"""T-514: the GATE side of the selective risk-off lever (NEVOD-ONLY).

The lever itself lives in tick_core (TickGridEngine._maybe_riskoff_flatten,
._maybe_riskoff_drain, ._riskoff_candidate); this module is only the part that
has no engine state: a list of [start, end) windows in the tape's own clock,
parsed ONCE, and an O(log n) "is the gate on at this instant" lookup over it.

WHY A SEPARATE MODULE. Three callers need the same parse and must not each own
a copy of it: EngineSettings.__post_init__ (normalises whatever the config
carried), SupervisorConfig.validate() (says what is wrong with it, in words an
operator reads out of a worker traceback) and the engine (looks the gate up
once per visited tick). The module imports numpy and nothing else of the
package, so config.py can use it without paying the ~0.9 s that importing
tick_core costs a validator that runs on every optuna trial.

WHY NOT gating.is_within_any_pause. The pause lists (trade_pauses,
new_position_pauses) are walked linearly on every gated tick - fine for the
handful of windows a .set carries, and the #1 self-time cost of the op_stop hot
path when it was not pre-parsed (py-spy 2026-07-21). The lab hands this lever
about 150 windows per year: parsed once into sorted arrays, looked up by
bisect, and merged so that touching windows are one window (a gate that is
"on" across the boundary of two adjacent windows must not look like a second
window opening - that would add an evaluation tick the continuous reading does
not have).

NAIVE ON PURPOSE. A window is [start, end) in the TAPE's own clock, the same
clock the pause lists and every cycle's open_time/close_time use. A timezone
designator is refused rather than parsed: numpy parses "...Z" or "...+03:00"
with a UserWarning and APPLIES the offset (it converts the instant to UTC, so
"2025-01-06T04+0300" comes back as 01:00), which would shift a window by hours
without a word (T-523, R5: this text used to say numpy drops the offset; it
shifts it).
"""
from __future__ import annotations

import bisect
import re

import numpy as np

#: The smallest book, in FIRST lots of the side, that the config layer accepts
#: (SupervisorConfig.validate(), independent review of T-514). A book of one
#: first lot is heavy the moment a basket is born, so the flatten closes the side
#: on the next tick and the grid reopens it the tick after - a flatten every
#: second tick for the whole window, each one paying the spread; a couple of
#: first lots is reached by the second knee of every basket, and the drain then
#: re-fires at every deeper knee that lifts the volume over the book. The ENGINE
#: accepts any book (its tests use small ones on purpose); the floor is applied
#: to the side that is armed, where the config can see the first lot.
MIN_BOOK_IN_FIRST_LOTS = 4

# a timezone designator AFTER a time of day ("...T04:10:00Z", "... 04:10+0300",
# and - T-523, R5 - an hour-only bound: "...T04+0300", "...T04-05", "... 04Z").
# A bare date ("2025-01-06") ends in what looks like an offset ("-06") and must
# not match, hence the time-of-day anchor in front: a "T" or a space, then the
# hour; the minutes and seconds are optional. (The first cut anchored on hh:mm,
# so an hour-only bound with an offset slipped through and numpy shifted it.)
_TZ_TAIL = re.compile(r"[T ]\d{2}(:\d{2}(:\d{2}(\.\d+)?)?)?\s*(Z|z|[+-]\d{2}(:?\d{2})?)$")


def parse_instant(value) -> np.datetime64:
    """One window bound as a naive datetime64[ns]. ValueError (never a warning,
    never a silent default) on anything that is not an unambiguous naive
    datetime: an empty string, NaT, a number (numpy would read an int as an
    epoch offset and hand back 1970), a timezone-aware value."""
    if isinstance(value, (bool, int, float)):
        raise ValueError("expected an ISO-8601 datetime, got the number %r" % (value,))
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("empty datetime string")
        if _TZ_TAIL.search(text):
            raise ValueError(
                "%r carries a timezone designator; the windows are NAIVE datetimes in "
                "the tape's own clock" % (value,))
        out = np.datetime64(text, "ns")
    else:
        if getattr(value, "tzinfo", None) is not None:
            raise ValueError("%r is timezone-aware; the windows are NAIVE datetimes in "
                             "the tape's own clock" % (value,))
        out = np.datetime64(value, "ns")
    if np.isnat(out):
        raise ValueError("%r is not a datetime (NaT)" % (value,))
    return out


class WindowList(list):
    """The NORMALISED form of EngineSettings.riskoff_windows: a list of
    (start, end) np.datetime64[ns] tuples, sorted, disjoint, touching windows
    merged.

    A list subclass for two reasons. It travels like every other pause list
    (json, dataclasses.asdict, equality all see a plain list of pairs), and it
    carries its own compiled lookup (`compiled`) so that dataclasses.replace()
    - which a schedule row does to the settings on every row change - hands the
    SAME object on and the parse is never paid twice."""
    compiled = None       # CompiledWindows, built lazily by compiled()


def normalize_windows(raw) -> WindowList:
    """Whatever the config carried (a list of [start, end] pairs of ISO strings,
    datetimes, np.datetime64) as a WindowList. Idempotent: a WindowList comes
    back as the same object. ValueError names the offending window.

    Lenient where the validator is strict: unsorted or overlapping input is
    sorted and merged here, so an engine built directly (a test, a script) works;
    SupervisorConfig.validate() is what refuses such a config in a run."""
    if isinstance(raw, WindowList):
        return raw
    if raw is None:
        return WindowList()
    if not isinstance(raw, (list, tuple)):
        raise ValueError("riskoff_windows must be a list of [start, end) pairs, got %r"
                         % (type(raw).__name__,))
    pairs = []
    for k, item in enumerate(raw):
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError("riskoff_windows[%d]: expected a [start, end] pair, got %r" % (k, item))
        try:
            start, end = parse_instant(item[0]), parse_instant(item[1])
        except (ValueError, TypeError) as exc:
            raise ValueError("riskoff_windows[%d]: %s" % (k, exc)) from None
        if not start < end:
            raise ValueError("riskoff_windows[%d]: start %r must be before end %r"
                             % (k, item[0], item[1]))
        pairs.append((start, end))
    pairs.sort()
    merged: list = []
    for start, end in pairs:
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return WindowList(merged)


def window_problems(raw) -> list:
    """What is wrong with a riskoff_windows value, one human-readable line per
    problem; [] when it is fine. The STRICT reading SupervisorConfig.validate()
    applies: parseable, naive, start < end, and the list SORTED and DISJOINT
    (window k+1 must not start before window k ends - a list that is merely
    out of order is almost always a hand-edit that lost a window)."""
    if raw is None or (isinstance(raw, (list, tuple)) and len(raw) == 0):
        return []
    if not isinstance(raw, (list, tuple)):
        return ["riskoff_windows must be a list of [start, end) pairs, got %s"
                % (type(raw).__name__,)]
    problems = []
    prev_end = None
    for k, item in enumerate(raw):
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            problems.append("riskoff_windows[%d] must be a [start, end] pair, got %r" % (k, item))
            continue
        try:
            start, end = parse_instant(item[0]), parse_instant(item[1])
        except (ValueError, TypeError) as exc:
            problems.append("riskoff_windows[%d]: %s" % (k, exc))
            continue
        if not start < end:
            problems.append("riskoff_windows[%d]: start %r must be before end %r (the window "
                            "is [start, end), so an empty or reversed one never opens)"
                            % (k, item[0], item[1]))
            continue
        if prev_end is not None and start < prev_end:
            problems.append("riskoff_windows[%d] starts at %r, before window %d ends: the "
                            "list must be sorted and non-overlapping" % (k, item[0], k - 1))
        prev_end = end if prev_end is None or end > prev_end else prev_end
    return problems


def time_ns(time) -> int:
    """A tick time as epoch nanoseconds, whatever unit the tape carries
    (datetime64[ns] is the norm; [us]/[ms] are converted, not misread) or a
    pandas Timestamp from a test or a script."""
    if isinstance(time, np.datetime64):
        return int(time.astype("datetime64[ns]").astype("int64"))
    return int(np.datetime64(time, "ns").astype("int64"))


class CompiledWindows:
    """Sorted bounds as plain Python ints (epoch ns) for bisect - an int
    comparison per lookup, no numpy scalar boxing on the per-tick path."""
    __slots__ = ("starts", "ends", "n")

    def __init__(self, windows):
        self.starts = [int(s.astype("int64")) for s, _ in windows]
        self.ends = [int(e.astype("int64")) for _, e in windows]
        self.n = len(self.starts)

    def on(self, t_ns: int) -> bool:
        """The gate: start <= t < end for some window."""
        i = bisect.bisect_right(self.starts, t_ns) - 1
        return i >= 0 and t_ns < self.ends[i]

    def next_start(self, t_ns: int):
        """The first window start STRICTLY after t_ns (epoch ns), or None.
        Strictly after, so a candidate search that has just visited a window's
        first tick always moves on to the next window."""
        i = bisect.bisect_right(self.starts, t_ns)
        return self.starts[i] if i < self.n else None


def compiled(windows) -> CompiledWindows:
    """The compiled lookup of a settings' riskoff_windows. Cached ON the
    WindowList, so it survives dataclasses.replace(); a plain list (someone
    assigned the attribute after construction, bypassing __post_init__) is
    normalised and compiled afresh on every call - correct, only slower."""
    if isinstance(windows, WindowList):
        c = windows.compiled
        if c is None:
            c = windows.compiled = CompiledWindows(windows)
        return c
    return CompiledWindows(normalize_windows(windows))


def config_fields_set(cfg) -> list:
    """Names of the risk-off fields a SupervisorConfig (or anything shaped like
    one) sets away from the neutral value - the CONFIG's view, as opposed to
    settings.riskoff_fields_set, which is the engine's. Empty means the config
    does not ask for the lever. Duck-typed on purpose: a catalog card's config
    dict wrapped in a namespace answers it too."""
    out = []
    if getattr(cfg, "riskoff_windows", None):
        out.append("riskoff_windows")
    for base in ("riskoff_book_lots_base", "riskoff_keep_lots_base"):
        for side in ("buy", "sell"):
            if getattr(cfg, "%s_%s" % (base, side), 0.0):
                out.append("%s_%s" % (base, side))
    return out


def stats_payload(engines) -> dict:
    """The run payload's `riskoff_stats` from the engines of one run (any
    iterable of engines, a side each).

    WHY IT EXISTS AS A PAYLOAD KEY. Unknown config keys are dropped silently by
    run_one_trial (it keeps only the fields its own SupervisorConfig knows), so
    a farm worker running a stale copy of the code returns the OFF baseline for
    a config that asked for the lever - and nothing in that card says so. This
    key is the answer the card gives by itself: it exists only on a worker that
    knows the lever, so "riskoff fields set in the config, riskoff_stats absent
    from the payload" reads as what it is - a run that did not execute the rule.

    `armed` says whether the ENGINE carried the lever (static mode neutralises
    it): a key present with armed false is a worker that knows the lever and was
    told to switch it off, not a stale one.

    `events` is the per-reaction record the lab needs to correct two accounting
    biases it cannot see from the cycle list (see CORE_LOG, T-514):
    [time, side, "flatten"|"drain", lots_before, lots_after, realized_pnl].
    time is str() of the tick time, the same form as a cycle's close_time, so a
    flatten joins its cycle on string equality. realized_pnl is in the ENGINE's
    own money units (static conversion; --conversion-mode fast re-values cycles
    afterwards, not these events)."""
    out = {"fired_flatten": {"buy": 0, "sell": 0}, "fired_drain": {"buy": 0, "sell": 0},
           "drained_lots": 0.0, "events": [], "armed": {"buy": False, "sell": False}}
    for eng in engines:
        side = "buy" if eng.is_buy else "sell"
        out["fired_flatten"][side] += int(getattr(eng, "riskoff_fired_flatten", 0))
        out["fired_drain"][side] += int(getattr(eng, "riskoff_fired_drain", 0))
        out["drained_lots"] += float(getattr(eng, "riskoff_drained_lots", 0.0))
        out["events"].extend([list(e) for e in getattr(eng, "riskoff_events", ())])
        s = eng.settings
        out["armed"][side] = bool(getattr(s, "riskoff_book_lots", 0.0) > 0.0
                                  and getattr(s, "riskoff_windows", None))
    out["drained_lots"] = round(out["drained_lots"], 6)
    out["events"].sort(key=lambda e: (e[0], e[1]))
    return out
