# -*- coding: utf-8 -*-
"""T-027: ONE gate for "no candidate launches without a fresh trendiness
screening", callable from every launch path.

WHY A SECOND MODULE NEXT TO launch_gates.py, AND WHAT LIVES WHERE.
python_bridge/manager/launch_gates.py owns the DECISION (the T41 threshold
BASELINE_RUN 5.10 x 1.3, the verdict record shape, the bypass semantics)
and sits on the manager's `add campaign` CLI. That CLI turned out not to
be the only door: the GUI's launch button, the scenario launcher, the
gap-to-ticket action and scripts/query_catalog.py --enqueue-gaps all call
QueueStore.add() directly, and a hand-typed
`python -m python_bridge.optimize_supervisor_config_fast SYM ...` or a
boot_recovery replay never touches the queue at all. On top of that the
CLI gate defaults to WARN-ONLY, so even its own door was open.

This module is the ENFORCEMENT layer: it imports the decision from
launch_gates (never re-implements it - two copies of a threshold is two
thresholds), adds the freshness rule and the auto-refresh, and refuses for
real. Every launcher calls guard() - one line, no local copies of the
rule. The remaining python_bridge chokepoints (QueueStore.add and the
optimizer's main) are meant to call this same function; until that patch
lands, scripts/ is covered and the report names the two holes.

FRESHNESS, AND WHY RECOMPUTING BEATS REFUSING.
The screen costs 0.2-1.2 s and reads H1 bars from the local cache (no
farm, no MT5), so a stale verdict is not a reason to stop the lab - it is
a reason to spend a second. A stored verdict is used only while it is
fresh; otherwise it is RECOMPUTED here and the fresh number decides.

A verdict is stale when any of these holds:
  * it is older than the age ceiling (launch_gates.screen_max_age_days(),
    30 days by default - see the number below);
  * the symbol's H1 cache has been written since the verdict was recorded
    (new bars = the exact event that can move the number, caught without
    a false positive);
  * the record cannot name its own threshold - verdicts written before
    2026-08-15 by leg_pipeline carry median_run but no threshold, and a
    verdict that cannot state what it was compared against is not
    evidence, it is a rumour.

THE NUMBER BEHIND 30 DAYS (`python -X utf8 scripts/screen_freshness.py`,
run 2026-08-15 over all 30 symbols with cached H1, 730 daily as-of points
each). A verdict carried forward H days disagrees with the same
computation run today in:
    H = 7 d  -> 0.76% of cases      H = 60 d  -> 5.17%
    H = 14 d -> 1.53%               H = 91 d  -> 6.12%
    H = 30 d -> 3.15%               H = 182 d -> 5.02% (saturated)
Every flip belongs to one of six symbols whose median sits within 0.39 of
the threshold 6.63 - NZDUSD 6.62, CADJPY 6.46, GBPJPY 6.33, AUDUSD 6.37,
CHFJPY 6.24, AUDCHF - while the p90 drift over 30 days is 0.35, i.e. the
drift is the size of their whole margin. 91 days is the quarterly window
step, so a ceiling there lets a verdict cross a window close and doubles
the exposure; 30 days halves it.

The ceiling is a BACKSTOP, not the working rule. The screen is a pure
function of the cached H1 bars, so while the cache is untouched a
recomputation returns the same number by construction - the mtime rule
above is what actually catches change, and the age ceiling only earns its
keep when mtime cannot be trusted (a file replaced in place, a clock
jump, a cache moved between boxes).

  python -X utf8 scripts/launch_guard.py EURUSD XAUUSD
  python -X utf8 scripts/launch_guard.py XAUUSD --skip-screen "T42: gold on purpose"
"""
from __future__ import annotations

import argparse
import glob
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.manager import launch_gates as G  # noqa: E402

CACHE = os.path.join(ROOT, "tick_cache")
DAY = G.DAY
#: exit code of a refused launch; 2 everywhere so wrappers can test it
GATE_EXIT_CODE = 2
#: where the verdict store lives. The store is a CACHE, not evidence - it
#: sits under gitignored run_catalog/ and anything in it can be rebuilt in
#: ~1 s from H1 - so pointing it elsewhere (tests, a second checkout) is a
#: plain env var rather than a migration.
ENV_STORE = "NEVOD_SCREEN_STORE"


def _store(store_path: str | None = None) -> str:
    return store_path or os.environ.get(ENV_STORE) or G.SCREEN_STORE


class LaunchRefused(RuntimeError):
    """Raised instead of starting a candidate. Carries the printable lines
    so a caller that catches it can log exactly what the operator saw."""

    def __init__(self, symbol: str, lines: list[str], verdict=None):
        super().__init__("; ".join(lines))
        self.symbol = symbol
        self.lines = lines
        self.verdict = verdict


def add_gate_flags(ap: argparse.ArgumentParser) -> None:
    """The one flag spelling for every launcher. A ban without a legal
    bypass gets bypassed illegally, so --skip-screen exists everywhere -
    but only WITH a written reason, which is printed and recorded."""
    ap.add_argument("--skip-screen", default=None, metavar="ПРИЧИНА",
                    help="Т41: запустить без свежего скрининга трендовости; "
                         "причина обязательна, печатается и уходит в тикет")
    ap.add_argument("--screen-max-age-days", type=float, default=None,
                    metavar="N", help="Т41: потолок свежести вердикта в днях "
                                      "(умолчание 30 или NEVOD_SCREEN_MAX_AGE_DAYS)")


# ---------------------------------------------------------------------------
# freshness
# ---------------------------------------------------------------------------

def h1_mtime(symbol: str, cache: str = CACHE) -> float | None:
    """Newest write time of the symbol's H1 cache, or None.

    This is the event that can actually move the verdict: the screen is a
    pure function of those bars, so nothing else needs re-running."""
    best = None
    for p in glob.glob(os.path.join(cache, f"{symbol.upper()}_H1_*_rates.parquet")):
        try:
            m = os.path.getmtime(p)
        except OSError:
            continue
        if best is None or m > best:
            best = m
    return best


def stale_reason(symbol: str, verdict: dict | None, *, now: float,
                 max_age_days: float, cache: str = CACHE) -> str | None:
    """Why the stored verdict must be recomputed, or None if it stands."""
    if not verdict:
        return "вердикта нет"
    ts = verdict.get("ts")
    if ts is None:
        return "у вердикта нет метки времени"
    age = float(now) - float(ts)
    if age > max_age_days * DAY:
        return (f"вердикту {age / DAY:.1f} дн., потолок свежести "
                f"{max_age_days:.0f} дн.")
    if verdict.get("threshold") is None:
        return "вердикт не помнит порога, с которым сравнивали"
    newest = h1_mtime(symbol, cache)
    if newest is not None and newest > float(ts):
        return (f"кэш H1 обновлялся после вердикта "
                f"({(newest - float(ts)) / 3600:.1f} ч. спустя)")
    return None


def fresh_verdict(symbol: str, *, now: float | None = None,
                  max_age_days: float | None = None,
                  store_path: str | None = None, cache: str = CACHE,
                  allow_refresh: bool = True) -> tuple[dict | None, str | None]:
    """(verdict, note). Recomputes when stale; the note says what happened
    and is printed, so a launch never silently leans on an old number.

    A failure to recompute is NOT swallowed into "fine": the stored (or
    absent) verdict is returned unchanged and the caller's gate refuses on
    it, which is the fail-closed half of launch_gates' own asymmetry.
    """
    now = time.time() if now is None else float(now)
    max_age = G.screen_max_age_days() if max_age_days is None else max_age_days
    store_path = _store(store_path)
    stored = G.load_verdict(symbol, store_path)
    why = stale_reason(symbol, stored, now=now, max_age_days=max_age,
                       cache=cache)
    if why is None:
        return stored, None
    if not allow_refresh:
        return stored, f"скрининг несвежий ({why}), пересчёт отключён"
    try:
        rec = G.screen_symbol(symbol, now=now, store_path=store_path)
    except Exception as exc:                                  # noqa: BLE001
        return stored, (f"скрининг несвежий ({why}) и пересчёт СЛОМАЛСЯ "
                        f"({type(exc).__name__}: {str(exc)[:120]})")
    return rec, f"скрининг пересчитан на месте: {why}"


# ---------------------------------------------------------------------------
# the gate
# ---------------------------------------------------------------------------

def check(symbol: str, *, skip_screen=None, now: float | None = None,
          max_age_days: float | None = None, store_path: str | None = None,
          cache: str = CACHE, allow_refresh: bool = True):
    """One symbol -> (GateVerdict, note). Pure delegation for the verdict
    itself: launch_gates.screen_gate owns the threshold and the wording."""
    now = time.time() if now is None else float(now)
    max_age = G.screen_max_age_days() if max_age_days is None else max_age_days
    verdict, note = fresh_verdict(symbol, now=now, max_age_days=max_age,
                                  store_path=store_path, cache=cache,
                                  allow_refresh=allow_refresh)
    gv = G.screen_gate(symbol, verdict, now=now, max_age_days=max_age,
                       skip_screen=skip_screen)
    return gv, note


def format_lines(symbol: str, gv, note: str | None) -> list[str]:
    mark = {G.OK: "OK", G.ACK: "ОБХОД", G.REFUSE: "ОТКАЗ",
            G.NO_DATA: "ОТКАЗ (нет данных)"}.get(gv.kind, gv.kind)
    lines = []
    if note:
        lines.append(f"[ВОРОТА {gv.gate}] {symbol}: {note}")
    lines.append(f"[ВОРОТА {gv.gate}] {mark}: {gv.message}")
    return lines


def guard(symbol: str, *, skip_screen=None, context: str = "", now=None,
          max_age_days: float | None = None, store_path: str | None = None,
          cache: str = CACHE, stream=None):
    """THE call site every launcher uses. Prints the verdict, raises
    LaunchRefused when the launch must not happen.

    Output goes to STDERR by default: scripts/walk_forward.py parses a
    ticket id out of the manager CLI's STDOUT, and the same discipline
    keeps this usable inside any pipeline.
    """
    stream = sys.stderr if stream is None else stream
    gv, note = check(symbol, skip_screen=skip_screen, now=now,
                     max_age_days=max_age_days, store_path=store_path,
                     cache=cache)
    lines = format_lines(symbol, gv, note)
    if context:
        lines[-1] += f" [{context}]"
    for line in lines:
        print(line, file=stream, flush=True)
    if gv.blocks:
        raise LaunchRefused(symbol, lines, gv)
    return gv


def guard_or_exit(symbol: str, **kw) -> None:
    """For script main()s: refuse loudly and exit 2, no traceback."""
    try:
        guard(symbol, **kw)
    except LaunchRefused:
        raise SystemExit(GATE_EXIT_CODE)


def ticket_skip_reason(args: dict | None) -> str | None:
    """The bypass reason carried by a campaign TICKET.

    Two spellings, one meaning: `args["skip_screen"]` (whoever builds the
    ticket by hand) and the gate record the manager CLI stamps on it,
    `args["launch_gates"]["skip_screen"]`. Reading both here keeps every
    caller from having to know that history.
    """
    a = args or {}
    rec = a.get("launch_gates") or {}
    return ack_or_none(a.get("skip_screen")) or ack_or_none(rec.get("skip_screen"))


def ack_or_none(flag) -> str | None:
    """A written reason, or None. Delegates to launch_gates so that "a flag
    without a reason is not a bypass" is defined in exactly one place."""
    return G.ack_reason(flag)


def guard_ticket(args: dict | None, *, context: str = "очередь тикетов", **kw):
    """Gate a campaign ticket in the queue's own shape.

    This is what the QueueStore.add patch calls: a campaign ticket reaches
    the queue by five routes (manager CLI, the GUI launch button, the
    scenario launcher, gap_to_ticket, query_catalog --enqueue-gaps) and
    add() is the one they share.

    A campaign without a symbol is NOT the gate's business - task_types
    ._campaign would KeyError on it long before anything runs.
    """
    symbol = str((args or {}).get("symbol") or "").upper()
    if not symbol:
        return None
    return guard(symbol, skip_screen=ticket_skip_reason(args), context=context,
                 **kw)


# ---------------------------------------------------------------------------
# CLI - the door for .ps1/.sh wrappers, which cannot import Python
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("symbols", nargs="+")
    add_gate_flags(ap)
    ap.add_argument("--no-refresh", action="store_true",
                    help="не пересчитывать несвежий вердикт (диагностика: "
                         "показать, что лежит в хранилище)")
    a = ap.parse_args(argv)
    bad = 0
    for sym in [s.upper() for s in a.symbols]:
        gv, note = check(sym, skip_screen=a.skip_screen,
                         max_age_days=a.screen_max_age_days,
                         allow_refresh=not a.no_refresh)
        for line in format_lines(sym, gv, note):
            print(line, file=sys.stderr, flush=True)
        bad += bool(gv.blocks)
    return GATE_EXIT_CODE if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
