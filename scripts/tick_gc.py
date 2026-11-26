# -*- coding: utf-8 -*-
"""Tick-cache garbage collector (2026-07-25, user request): frees disk by
pruning REDUNDANT cache windows, DRY-RUN by default.

!! BIT-EXACTNESS WARNING (learned the hard way 2026-07-25): a pruned window
is served back by slicing its wider covering window (tick_cache's covering-
fallback). That slice is NOT guaranteed BYTE-IDENTICAL to the original
separately-fetched window - two of our own cached windows over the same
range, fetched at different times, can differ by a few ulp-noisy ticks. That
is invisible to %-based verification but it DID flip the bit-exact
determinism gate (EURUSD reference 183 -> 181 trades) the first time --prune
ran, because it removed the exact window the gate reproduces from. So:
--prune is safe ONLY for caches that back %-tolerance comparisons; NEVER run
it against the cache a bit-exact determinism/reference anchor reproduces from
without re-fetching those exact windows and re-baselining afterwards.
Verified/patched windows are already protected (see _is_protected); the
determinism/reference windows are NOT auto-detected - protect them by hand or
keep an unpruned mirror (FARMNODE kept one, which is how the 2026-07-25 gate was
recovered).

A cached window is redundant only when a DIFFERENT cached window of the
same symbol (for ticks) or same symbol+timeframe (for rates) fully
CONTAINS it - i.e. some other file's [from2, to2] satisfies
from2 <= from and to2 >= to and is strictly wider (or, for an exact
duplicate range, is the tie-break loser we keep one representative of).
Deleting the narrower window is safe because tick_cache already knows how
to serve it back: _find_covering_window / _find_covering_rate_window +
load_or_fetch(require_cache=True) slice the exact requested range out of
any wider covering window on demand, materializing it again if ever asked
for. So the only thing a redundant window costs is disk.

We NEVER prune a window that is not strictly covered by a wider
same-key window that SURVIVES the prune. Exact duplicates (identical
[from, to], different hash) keep exactly one representative (the
lexicographically smallest filename) and drop the rest - the kept one
covers every dropped twin. Every pruned window's covering keeper is
guaranteed present after the prune (it is the maximal element of the
containment chain, which by construction is never dropped).

Deletion goes exclusively through tick_cache._remove_cache_entry (parquet
+ .quality.json + .npy mmap sidecars); the .sha256 checksum sidecar, which
that helper does not touch, is cleaned up alongside so no orphan is left.

Usage:
    C:\\Python310\\python.exe -X utf8 scripts/tick_gc.py            # scan (read-only)
    C:\\Python310\\python.exe -X utf8 scripts/tick_gc.py --prune    # actually delete
    C:\\Python310\\python.exe -X utf8 scripts/tick_gc.py --caches   # also report stale *.fetching locks
    C:\\Python310\\python.exe -X utf8 scripts/tick_gc.py --cache-dir PATH
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import tick_cache  # noqa: E402
from python_bridge.tick_cache import (  # noqa: E402
    _CACHE_FILENAME_RE,
    _RATE_CACHE_SUFFIX_RE,
    _remove_cache_entry,
)

_GB = 1024.0 ** 3
# A *.fetching lock older than this is abandoned by a dead fetch process
# (crash / kill / power loss) and safe to reclaim. Deliberately set to 1h -
# twice tick_cache's own _FETCH_LOCK_STALE_SEC (1800s), the age at which the
# module itself already reclaims a lock - so this GC only ever touches locks
# well past any point a legitimate in-flight fetch could still hold them.
_MODULE_STALE = float(getattr(tick_cache, "_FETCH_LOCK_STALE_SEC", 1800.0))
_STALE_LOCK_SECONDS = max(3600.0, 2 * _MODULE_STALE)


@dataclass
class Entry:
    """One cache window on disk (a parquet file + its sidecars)."""
    key: str          # grouping key: symbol (ticks) or "symbol_timeframe" (rates)
    kind: str         # "tick" or "rate"
    directory: str
    name: str         # parquet filename
    date_from: datetime
    date_to: datetime
    size: int         # parquet + all sidecar bytes

    @property
    def path(self) -> str:
        return os.path.join(self.directory, self.name)

    @property
    def span(self):
        return self.date_to - self.date_from

    def window_str(self) -> str:
        return f"{self.date_from.date()}..{self.date_to.date()}"


def _entry_size(directory: str, name: str) -> int:
    """Bytes of the parquet plus every sidecar (`<name>`, `<name>.*`) -
    .quality.json, .times/.bid/.ask.npy, .sha256, etc. Generic prefix match
    so any present or future sidecar counts, without hardcoding the list."""
    total = 0
    prefix = name + "."
    for f in os.listdir(directory):
        if f == name or f.startswith(prefix):
            try:
                total += os.path.getsize(os.path.join(directory, f))
            except OSError:
                pass
    return total


def _scan_directory(directory: str) -> list[Entry]:
    """All tick and rate cache entries directly in `directory`
    (non-recursive - broker subdirs are handled as their own scopes so
    windows of different brokers never get compared to each other)."""
    entries: list[Entry] = []
    for name in sorted(os.listdir(directory)):
        m = _CACHE_FILENAME_RE.match(name)
        if m:
            symbol = m.group(1)
            date_from = datetime.strptime(m.group(2), "%Y-%m-%d")
            date_to = datetime.strptime(m.group(3), "%Y-%m-%d")
            entries.append(Entry(symbol, "tick", directory, name, date_from, date_to,
                                 _entry_size(directory, name)))
            continue
        rm = _RATE_CACHE_SUFFIX_RE.search(name)
        if rm and name.endswith("_rates.parquet"):
            key = name[:rm.start()]  # "symbol_timeframe"
            date_from = datetime.strptime(rm.group(1), "%Y-%m-%d")
            date_to = datetime.strptime(rm.group(2), "%Y-%m-%d")
            entries.append(Entry(key, "rate", directory, name, date_from, date_to,
                                 _entry_size(directory, name)))
    return entries


def _dominates(container: Entry, inner: Entry) -> bool:
    """True if `container` makes `inner` redundant: it covers inner's range
    (from2 <= from and to2 >= to) and is strictly larger. For an exact
    duplicate range (equal span) the lexicographically greater filename is
    the loser, so a duplicate pair yields exactly one prunable member and
    always keeps a covering representative."""
    if container is inner:
        return False
    if container.date_from > inner.date_from or container.date_to < inner.date_to:
        return False
    if container.span > inner.span:
        return True
    # equal span + containment => identical range (a duplicate); keep the
    # lexicographically smallest name, prune the rest. `inner` is the loser
    # when some equal-range peer sorts before it.
    return container.span == inner.span and container.name < inner.name


def _is_protected(entry: Entry) -> bool:
    """A window whose .quality.json is `verified` (a human/campaign accepted
    its exact holes) or carries `synthetic_patches` (was repaired) must NEVER
    be pruned - even when a wider window covers its date range. Reason
    (2026-07-25): the GC decides redundancy by DATE CONTAINMENT alone, but a
    curated/healed narrow window can be MORE complete than a staler wider one
    that happens to contain it (e.g. the USDJPY 2-month hole was healed in a
    specific window, not necessarily in a wider 2022-2026 file). Pruning it
    would silently swap verified data for an unverified slice of a possibly-
    holed wider window - exactly the silent-staleness class this whole effort
    is closing. Keep them; a few GB is cheap insurance."""
    q = entry.path + ".quality.json"
    if not os.path.exists(q):
        return False
    try:
        import json
        d = json.load(open(q, encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(d.get("verified") or d.get("synthetic_patches"))


@dataclass
class Prunable:
    entry: Entry
    covering: Entry  # a surviving window this one slices back out of


def _find_prunable(entries: list[Entry]) -> list[Prunable]:
    """Within one grouping key, split into keepers (dominated by nobody) and
    prunable windows, pairing each prunable with the SMALLEST surviving
    keeper that covers it - the window a future request would actually slice
    from (mirrors _find_covering_window's "smallest covering" choice)."""
    # Keepers = dominated by nobody, PLUS any protected (verified/patched)
    # window regardless of coverage - the latter are never pruned but may
    # still cover others.
    keepers = [e for e in entries
               if _is_protected(e) or not any(_dominates(c, e) for c in entries)]
    out: list[Prunable] = []
    for e in entries:
        if e in keepers:
            continue
        covers = [k for k in keepers
                  if k.date_from <= e.date_from and k.date_to >= e.date_to]
        # Guaranteed non-empty: the top of e's containment chain is a keeper
        # and covers e. Pick the tightest one for an honest report.
        covering = min(covers, key=lambda k: (k.span, k.name))
        out.append(Prunable(e, covering))
    return out


def _group(entries: list[Entry]) -> dict[tuple[str, str], list[Entry]]:
    groups: dict[tuple[str, str], list[Entry]] = {}
    for e in entries:
        groups.setdefault((e.kind, e.key), []).append(e)
    return groups


def _cache_dirs(root: str) -> list[str]:
    """The flat cache dir plus each immediate broker subdir (tick_cache/
    <broker_server>/), each scanned in isolation."""
    dirs = [root]
    for name in sorted(os.listdir(root)):
        p = os.path.join(root, name)
        if os.path.isdir(p) and name != "__pycache__":
            dirs.append(p)
    return dirs


def _fmt_gb(nbytes: int) -> str:
    return f"{nbytes / _GB:.4f} GB"


def _collect(root: str) -> list[Prunable]:
    prunable: list[Prunable] = []
    for d in _cache_dirs(root):
        if not os.path.isdir(d):
            continue
        for _, group in _group(_scan_directory(d)).items():
            prunable.extend(_find_prunable(group))
    return prunable


def _stale_locks(root: str) -> list[str]:
    """*.fetching locks older than the stale threshold, across the flat dir
    and every broker subdir."""
    now = time.time()
    out = []
    for d in _cache_dirs(root):
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            if not name.endswith(".fetching"):
                continue
            p = os.path.join(d, name)
            try:
                if now - os.path.getmtime(p) > _STALE_LOCK_SECONDS:
                    out.append(p)
            except OSError:
                pass
    return out


def _print_table(prunable: list[Prunable]) -> None:
    if not prunable:
        print("no redundant (fully-covered) cache windows found - nothing to reclaim")
        return
    kind_w = 4
    key_w = max(len(p.entry.key) for p in prunable)
    key_w = max(key_w, len("symbol"))
    win_w = len("2025-01-01..2025-01-01")
    print(f"{'kind':<{kind_w}}  {'symbol/key':<{key_w}}  "
          f"{'redundant window':<{win_w}}  {'covered by':<{win_w}}  {'reclaim':>12}")
    print("-" * (kind_w + key_w + win_w * 2 + 12 + 8))
    for p in sorted(prunable, key=lambda x: (x.entry.kind, x.entry.key, x.entry.date_from)):
        print(f"{p.entry.kind:<{kind_w}}  {p.entry.key:<{key_w}}  "
              f"{p.entry.window_str():<{win_w}}  {p.covering.window_str():<{win_w}}  "
              f"{_fmt_gb(p.entry.size):>12}")


def _do_prune(prunable: list[Prunable]) -> int:
    """Delete each redundant entry via tick_cache._remove_cache_entry (+ the
    .sha256 sidecar it does not cover). Returns bytes actually freed."""
    freed = 0
    for p in prunable:
        before = _entry_size(p.entry.directory, p.entry.name)
        _remove_cache_entry(p.entry.path)
        sha = p.entry.path + ".sha256"  # not removed by _remove_cache_entry
        try:
            os.remove(sha)
        except OSError:
            pass
        after = _entry_size(p.entry.directory, p.entry.name)
        freed += before - after
        print(f"removed {p.entry.name}  ({_fmt_gb(before - after)})")
    return freed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prune", action="store_true",
                        help="actually delete redundant windows (default is dry-run/scan only)")
    parser.add_argument("--cache-dir", default=tick_cache._DEFAULT_CACHE_DIR,
                        help="cache directory to garbage-collect (default: tick_cache._DEFAULT_CACHE_DIR)")
    parser.add_argument("--caches", action="store_true",
                        help="also report (and with --prune clear) stale *.fetching locks (>%.0fmin old)"
                             % (_STALE_LOCK_SECONDS / 60.0))
    args = parser.parse_args(argv)

    root = os.path.abspath(args.cache_dir)
    if not os.path.isdir(root):
        print(f"cache dir does not exist: {root}")
        return 1

    print(f"cache dir: {root}")
    print(f"mode: {'PRUNE (deleting)' if args.prune else 'DRY-RUN (scan only, nothing deleted)'}\n")

    prunable = _collect(root)
    _print_table(prunable)
    total = sum(p.entry.size for p in prunable)
    if prunable:
        print(f"\n{len(prunable)} redundant window(s), total reclaimable: {_fmt_gb(total)}")

    if args.prune and prunable:
        print()
        freed = _do_prune(prunable)
        print(f"\nfreed {_fmt_gb(freed)}")
    elif prunable:
        print("(dry-run - re-run with --prune to actually delete the above)")

    if args.caches:
        print()
        locks = _stale_locks(root)
        if not locks:
            print("no stale *.fetching locks found")
        else:
            print(f"{len(locks)} stale *.fetching lock(s) (>{_STALE_LOCK_SECONDS/60:.0f}min old):")
            for lp in locks:
                print(f"  {lp}")
            if args.prune:
                cleared = 0
                for lp in locks:
                    try:
                        os.remove(lp)
                        cleared += 1
                    except OSError as e:
                        print(f"  could not remove {lp}: {e!r}")
                print(f"cleared {cleared} stale lock(s)")
            else:
                print("(dry-run - re-run with --prune to clear the above locks)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
