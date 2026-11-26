"""Config-geometry-aware memory calibration for AdaptiveScheduler (2026-07-17).

WHY THIS EXISTS: scheduler.py's `estimate_memory_mb()` is a pure
tick-count linear model - it has NO idea what config a job is actually
running, only how many ticks it will read. Mined 2026-07-17 from this
project's own history (8684 real `[mem-calibration]` log lines across 198
campaign logs, joined against the run_catalog config each run_id
belongs to - see docs/RESOURCE_SCHEDULING_PLAN.md for the full analysis):
config geometry (grid_step_base_pips, take_proffit_base_pips,
mult_stop_base, multi_lots_factor_base) explains real, independent
variance in both trading activity (R²=0.63 from config alone predicting
trades/day, vs R²=0.73 from symbol alone, in a 9073-run sample) and
memory (a log-linear model adding config on top of tick_count improves
cross-validated R² from 0.451 to 0.514 in an 8684-run sample) - a real,
if moderate, effect, NOT the dominant one (tick count/symbol still
explains most of the variance) and NOT reliable enough as a hand-fit
formula (the small-sample coefficient SIGNS didn't match domain
intuition, likely residual confounding between grid_step's absolute
pip scale and which symbol/instrument it was measured on - XAUUSD's
60-240 pip steps vs an FX pair's 8-40 are not on the same footing).

DESIGN CHOICE: rather than trust a hand-fit formula with shaky
coefficient signs, this uses the ACTUAL historical (symbol, geometry) ->
peak_memory_mb pairs this project has ALREADY logged via
optimize_supervisor_config_fast.py's `[mem-calibration]` lines (previously
only ever read by benchmark_memory_scaling_heavy.py's docstring as
motivation, never actually read back into anything - a real "instrument
exists, nobody looks at the dial" gap closed here) - nearest-neighbor
lookup among a symbol's own history, not a global regression. Same
"whichever signal currently looks worse" safety philosophy the module's
`_committed_memory_mb()` already uses for live re-measurement: this
estimate is combined with the plain formula via `max()`, never `min()` -
calibration can only push an admission decision to be MORE conservative
than the formula, never less, so a store built from thin/unlucky history
can't cause an UNDER-estimate the formula wouldn't already have made.
"""

from __future__ import annotations

import glob
import json
import math
import os
import re
from dataclasses import dataclass, field

_LOG_LINE_RE = re.compile(
    r"\[mem-calibration\] run=(\S+) tick_count=(\d+) peak_memory_mb=([\d.]+)"
)

# The 4 config fields the mined data found carrying real, independent
# signal beyond tick_count - see this module's docstring. Distance is
# computed in LOG space for grid_step/take_proffit/multi_lots_factor
# (these are naturally multiplicative/ratio quantities - a move from 8
# to 16 pips is "the same size" of change as 40 to 80, not the same as
# an additive +8) and linear for mult_stop (a small integer count).
_GEOMETRY_FIELDS = ("grid_step_pips", "take_proffit_pips", "mult_stop", "multi_lots_factor")


@dataclass
class CalibrationRecord:
    symbol: str
    tick_count: int
    peak_memory_mb: float
    grid_step_pips: float | None = None
    take_proffit_pips: float | None = None
    mult_stop: float | None = None
    multi_lots_factor: float | None = None


@dataclass
class CalibrationStore:
    """In-memory history of real (symbol, config geometry, tick_count) ->
    peak_memory_mb observations. Grows during a scheduler run (feed it
    each JobResult as it completes - see AdaptiveScheduler's own
    docstring on why memory keeps growing during a job's life, the same
    reasoning applies to why THIS estimate improves as a batch runs) and
    can be pre-seeded from past campaigns' logs via load_from_logs()."""

    records: list[CalibrationRecord] = field(default_factory=list)
    min_symbol_history: int = 3  # below this, don't trust a per-symbol estimate at all
    min_geometry_neighbors: int = 3  # below this, fall back to the plain symbol median
    #: T-196 п.3 (03.09.2026). Ниже - пороги АФФИННОЙ ветки: она включается
    #: только там, где у символа есть и объём, и РАЗБРОС длин окна. На узком
    #: разбросе наклон неустойчив, и подогнанная база уезжает куда угодно -
    #: тогда работает прежний путь по отношению, слово в слово как раньше.
    min_regression_points: int = 8
    min_regression_spread: float = 1.5      # max(тики) / min(тики)

    def add(self, record: CalibrationRecord) -> None:
        self.records.append(record)

    def _fit_affine(self, pts: list) -> tuple | None:
        """peak = a + b * ticks, МНК. None, если данных или разброса мало.

        ЗАЧЕМ БАЗА. Прежняя оценка - это отношение peak/ticks соседей,
        умноженное на тики запроса, то есть модель БЕЗ свободного члена. У
        расхода же есть постоянная часть (импорт, пул, буферы), не зависящая
        от длины окна: подгонка на собственном корпусе проекта даёт её явно -
        508 МБ базы плюс 25.3 МБ на миллион тиков на удалённой стороне.
        Модель без базы обязана врать в обе стороны: занижать на окне короче
        эталона (база не успела амортизироваться) и завышать на длиннее.
        """
        pts = [(t, p) for t, p in pts if t > 0 and p > 0]
        if len(pts) < self.min_regression_points:
            return None
        ts = [t for t, _ in pts]
        if max(ts) < self.min_regression_spread * min(ts):
            return None
        n = float(len(pts))
        st, sp = sum(ts), sum(p for _, p in pts)
        stt = sum(t * t for t in ts)
        stp = sum(t * p for t, p in pts)
        den = n * stt - st * st
        if den <= 0:
            return None
        b = (n * stp - st * sp) / den
        a = (sp - b * st) / n
        return a, b

    def estimate_mb(
        self, symbol: str, tick_count: int,
        grid_step_pips: float | None = None, take_proffit_pips: float | None = None,
        mult_stop: float | None = None, multi_lots_factor: float | None = None,
        safety_percentile: float = 0.75, max_scale_ratio: float = 3.0,
    ) -> float | None:
        """None when there isn't enough same-symbol history to say
        anything - caller falls back to the plain tick-count formula
        entirely in that case (this never invents a number from a
        different symbol's memory profile - a EURUSD history point says
        nothing trustworthy about XAUUSD's very different tick density
        and pip-scale conventions, confirmed by the mined data's own
        per-symbol tick_count table having zero cross-symbol overlap).

        Returns the safety_percentile (default P75, not the median) of
        the matched neighbors' memory-per-tick ratio, scaled by the
        query's own tick_count - a real historical measurement with a
        built-in margin, not the raw median. Deliberately NOT combined
        with the plain formula via max() by the caller (see
        AdaptiveScheduler.estimate_memory_mb's own comment) - validated
        2026-07-17 against 8684 real historical runs
        (docs/RESOURCE_SCHEDULING_PLAN.md) that the plain tick-count
        formula can be OFF IN EITHER DIRECTION for a real workload
        (found overestimating this specific supervisor_worker.py
        calibration set by ~1.9x on average, using the REAL production
        constants - optimize_supervisor_config_fast.py's
        SUPERVISOR_WORKER_MEM_BASE_MB=300/PER_MILLION_TICKS_MB=80 - the
        opposite direction from the 2026-07-13 FARMNODE incident's
        underestimate) - a max() against an already-wrong formula only
        ever cancels out the correction when the formula happens to
        overestimate, defeating half the point of having real data at
        all."""
        same_symbol = [r for r in self.records if r.symbol == symbol]
        if len(same_symbol) < self.min_symbol_history:
            return None

        # SCALE GUARD (2026-07-17, same smoke-test finding as the distance
        # weighting below): tick-count-weighted neighbor SELECTION alone
        # isn't enough - if EVERY same-symbol record sits at a wildly
        # different scale than the query (this project's own campaign
        # history for a symbol is often all-one-window-length, e.g. every
        # EURUSD calibration point at ~15M ticks vs a real 4.6M-tick job),
        # the nearest neighbors are still the wrong scale, just the LEAST
        # wrong of a bad set - extrapolating their ratio is still
        # unreliable. Refuse to extrapolate beyond max_scale_ratio (3x
        # either direction) and fall back to the plain formula instead -
        # an honest "no relevant experience", not a well-dressed guess.
        # AFFINE BRANCH (T-196 п.3, 03.09.2026) - tried FIRST, and it is the
        # scale guard's cure rather than its exception: a line with an
        # intercept extrapolates across window sizes honestly, which is the
        # very thing the ratio model cannot do and the guard below exists to
        # forbid. MEASURED on this project's own corpus, out of sample
        # (139 595 calibration lines after T-050; halves split by run_id, not
        # by line, because lines of one run are dependent) -
        # docs/reports/T196_mem_regression.txt:
        #   remote, 58 512 held-out trials: UNDERestimates 26.4% -> 9.9%,
        #     mean est/peak 1.59 -> 1.26, median 1.21 -> 1.16;
        #   local, 11 191 held-out trials: 40.2% -> 9.8%, median 1.10 -> 1.07.
        # Both axes improve at once, and the safety axis is the one that
        # matters: an UNDERestimate swaps the box (T-003, 14.08), an
        # overestimate only costs farm width.
        # The margin is NOT invented: it is the P90 of peak/prediction on the
        # symbol's own history, i.e. the multiplier that leaves a tenth of
        # trials above the line, measured rather than guessed.
        fit = self._fit_affine([(r.tick_count, r.peak_memory_mb) for r in same_symbol])
        if fit is not None and len(same_symbol) >= self.min_regression_points:
            a, b = fit
            pred = a + b * tick_count
            if pred > 0:
                res = sorted(r.peak_memory_mb / (a + b * r.tick_count)
                             for r in same_symbol if (a + b * r.tick_count) > 0)
                if res:
                    k = res[min(int(len(res) * 0.90), len(res) - 1)]
                    return max(pred * k, 0.0)

        if not any(
            (1.0 / max_scale_ratio) <= (r.tick_count / tick_count) <= max_scale_ratio
            for r in same_symbol if r.tick_count > 0
        ):
            return None

        # TICK-COUNT SIMILARITY (added after a real 2026-07-17 smoke-test
        # finding - see docs/RESOURCE_SCHEDULING_PLAN.md §"honest residual
        # risk"): memory-per-tick is NOT scale-invariant - a ratio measured
        # on 11-36M-tick campaigns extrapolated ~6x too high onto a
        # 3.96M-tick job in the actual campaign driver (a fixed per-job
        # base overhead doesn't amortize the same way across wildly
        # different window lengths - literally the SAME class of mistake
        # that caused the 2026-07-13 FARMNODE incident, "don't trust a
        # borrowed memory-per-tick constant across a large change in
        # window size" per ARCHITECTURE.md §5.7's own lesson - just
        # rediscovered one layer down, inside calibration itself this
        # time). log(tick_count) similarity is now ALWAYS part of the
        # neighbor distance, geometry or not.
        have_geometry = (grid_step_pips is not None and take_proffit_pips is not None
                          and grid_step_pips > 0 and take_proffit_pips > 0)
        geometry_candidates = [
            r for r in same_symbol
            if r.grid_step_pips and r.take_proffit_pips and r.grid_step_pips > 0 and r.take_proffit_pips > 0
        ]

        if have_geometry and len(geometry_candidates) >= self.min_geometry_neighbors:
            ratios = self._nearest_neighbor_ratios(
                geometry_candidates, tick_count, grid_step_pips, take_proffit_pips, mult_stop, multi_lots_factor,
            )
        else:
            # no usable geometry on either side - still do a tick-count-
            # aware nearest-neighbor lookup (NOT a blind average across
            # this symbol's whole history regardless of window size, the
            # bug this whole section exists to fix) rather than fall all
            # the way back to a symbol-wide average.
            ratios = self._nearest_neighbor_ratios(same_symbol, tick_count, None, None, None, None)

        if not ratios:
            return None
        ratios.sort()
        idx = min(int(len(ratios) * safety_percentile), len(ratios) - 1)
        return ratios[idx] * tick_count

    @staticmethod
    def _nearest_neighbor_ratios(
        candidates: list[CalibrationRecord], tick_count: int,
        grid_step_pips: float | None, take_proffit_pips: float | None,
        mult_stop: float | None, multi_lots_factor: float | None, k: int = 3,
    ) -> list[float]:
        def dist(r: CalibrationRecord) -> float:
            # weighted higher than the geometry terms - a window-size
            # mismatch has proven to distort the ratio more than a
            # moderate geometry mismatch does (see this method's caller).
            d = 2.0 * (math.log(r.tick_count / tick_count)) ** 2 if r.tick_count > 0 else 4.0
            if grid_step_pips is not None and r.grid_step_pips and r.grid_step_pips > 0:
                d += (math.log(r.grid_step_pips / grid_step_pips)) ** 2
            if take_proffit_pips is not None and r.take_proffit_pips and r.take_proffit_pips > 0:
                d += (math.log(r.take_proffit_pips / take_proffit_pips)) ** 2
            if mult_stop is not None and r.mult_stop is not None:
                d += ((r.mult_stop - mult_stop) / 10.0) ** 2
            if multi_lots_factor is not None and r.multi_lots_factor and r.multi_lots_factor > 0 and multi_lots_factor > 0:
                d += (math.log(r.multi_lots_factor / multi_lots_factor)) ** 2
            return d

        nearest = sorted(candidates, key=dist)[:k]
        return [r.peak_memory_mb / r.tick_count for r in nearest if r.tick_count > 0]


_CARD_NAME_RE = re.compile(r"^[A-Z][A-Z0-9]*_.+_([0-9a-f]{6,})\.json(\.gz)?$")


def cache_key(path: str) -> str:
    """One spelling per file. Found 06.09 (T-227 п.2): a campaign launched by
    the farm watchdog through detach_run/schtasks runs with an 8.3 CWD
    (C:\\Users\\836D~1\\Desktop\\5371~1\\Nevod), so os.path.abspath() produced
    keys that matched NOTHING in a cache written from the long path - every
    bootstrap re-parsed all 1965 logs and read 132 000 cards (gzip since
    T-231), an hour of one core before the first trial. realpath expands
    short names on Windows; normcase folds case and separators."""
    try:
        return os.path.normcase(os.path.realpath(os.path.abspath(path)))
    except OSError:
        return os.path.normcase(os.path.abspath(path))


def card_index(catalog_glob: str) -> dict:
    """run_id -> card path, from CARD-shaped names only (T-227, 06.09.2026).

    The old index split every ``*.json`` basename on its last ``_`` and took
    the tail as a run id, so run_catalog/CRASH_CATALOG/replay_EURCAD_dc36b475.json
    - a replay LIST that happens to end in a real run id and sorts before the
    real catalog - shadowed the card and ``doc.get()`` raised on a list:
    «bootstrap failed, falling back to the plain formula» on every campaign
    start whose logs named that run. Cards are ``SYMBOL_..._<hex>.json`` (or
    .json.gz since T-231); everything else is a state file, not a card."""
    index: dict = {}
    for path in glob.glob(catalog_glob) + glob.glob(catalog_glob + ".gz"):
        m = _CARD_NAME_RE.match(os.path.basename(path))
        if not m:
            continue
        index.setdefault(m.group(1), path)
    return index


def load_from_logs(log_glob: str, catalog_glob: str) -> CalibrationStore:
    """Bootstraps a CalibrationStore from this project's own campaign
    history: parses every `[mem-calibration] run=<id> tick_count=<n>
    peak_memory_mb=<mb>` line under `log_glob`, then looks up each run_id's
    config geometry from the run_catalog JSON cards under `catalog_glob`
    (filename convention: `..._<run_id>.json` - matches
    catalog.store.py's own naming). A run_id with no matching catalog
    card still contributes a symbol-less... no - it's simply skipped
    (peak_memory_mb without a known symbol is useless for this store,
    which indexes strictly by symbol)."""
    run_index: dict[str, str] = card_index(catalog_glob)

    store = CalibrationStore()
    for log_path in glob.glob(log_glob, recursive=True):
        try:
            with open(log_path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        for m in _LOG_LINE_RE.finditer(text):
            run_id, tick_count, peak_mb = m.groups()
            cat_path = run_index.get(run_id)
            if cat_path is None:
                continue
            try:
                from ..catalog import cardfile
                doc = cardfile.read_json(cat_path)
            except (OSError, ValueError, EOFError):
                continue
            if not isinstance(doc, dict):
                continue
            symbol = doc.get("symbol")
            cfg = doc.get("config") or {}
            if not symbol:
                continue
            store.add(CalibrationRecord(
                symbol=symbol, tick_count=int(tick_count), peak_memory_mb=float(peak_mb),
                grid_step_pips=_side_avg(cfg, "grid_step_base_pips"),
                take_proffit_pips=_side_avg(cfg, "take_proffit_base_pips"),
                mult_stop=_side_avg(cfg, "mult_stop_base"),
                multi_lots_factor=_side_avg(cfg, "multi_lots_factor_base"),
            ))
    return store


def _side_avg(cfg: dict, base_field: str) -> float | None:
    buy, sell = cfg.get(f"{base_field}_buy"), cfg.get(f"{base_field}_sell")
    vals = [v for v in (buy, sell) if v is not None]
    return sum(vals) / len(vals) if vals else None


_CACHE_VERSION = 1
_REC_FIELDS = ("symbol", "tick_count", "peak_memory_mb", "grid_step_pips",
               "take_proffit_pips", "mult_stop", "multi_lots_factor")


def load_from_logs_cached(log_glob: str, catalog_glob: str,
                          cache_path: str | None = None) -> CalibrationStore:
    """Incremental-cache wrapper around load_from_logs (2026-07-28, user
    request: the bootstrap had grown to ~10 minutes of single-core glob +
    per-record card json.load at EVERY campaign start, and the FARMNODE farm
    sat idle for the whole stretch between WF folds).

    The cache (logs/mem_calibration_cache.json) stores, PER LOG FILE, the
    (size, mtime_ns) fingerprint and the records already extracted from
    it. On the next bootstrap only new/appended/changed log files are
    re-parsed (campaign logs are append-only, so an appended file is
    simply re-read whole and its records replaced); everything else is
    served from the cache without touching the file. The run_id -> card
    index (a full catalog glob) is built lazily, only when at least one
    file actually needs parsing. Cache write is atomic (tmp + replace);
    two concurrent bootstraps at worst both rewrite equivalent caches.
    A corrupt/missing/old-version cache is ignored wholesale - worst case
    is exactly the old full parse."""
    if cache_path is None:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        cache_path = os.path.join(root, "logs", "mem_calibration_cache.json")

    cached_files: dict = {}
    try:
        with open(cache_path, encoding="utf-8") as f:
            payload = json.load(f)
        if payload.get("version") == _CACHE_VERSION:
            # keys are normalised on the way IN as well: a cache written
            # by the old code (raw abspath, original case) or by a process
            # in an 8.3 working directory still matches (T-227 п.2)
            cached_files = {cache_key(k): v for k, v in (payload.get("files") or {}).items()}
    except (OSError, json.JSONDecodeError, AttributeError):
        cached_files = {}

    run_index: dict[str, str] = {}
    index_built = False
    doc_memo: dict = {}

    def _ensure_index() -> None:
        nonlocal index_built
        if index_built:
            return
        run_index.update(card_index(catalog_glob))
        index_built = True

    def _parse_one(log_path: str) -> list[dict]:
        try:
            with open(log_path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            return []
        recs: list[dict] = []
        for m in _LOG_LINE_RE.finditer(text):
            rid, tick_count, peak_mb = m.groups()
            _ensure_index()
            cat_path = run_index.get(rid)
            if cat_path is None:
                continue
            if rid in doc_memo:
                symbol, cfg = doc_memo[rid]
            else:
                try:
                    from ..catalog import cardfile
                    doc = cardfile.read_json(cat_path)
                except (OSError, ValueError, EOFError):
                    doc_memo[rid] = (None, {})
                    continue
                if not isinstance(doc, dict):
                    doc_memo[rid] = (None, {})
                    continue
                symbol, cfg = doc.get("symbol"), (doc.get("config") or {})
                doc_memo[rid] = (symbol, cfg)
            if not symbol:
                continue
            recs.append({
                "symbol": symbol, "tick_count": int(tick_count),
                "peak_memory_mb": float(peak_mb),
                "grid_step_pips": _side_avg(cfg, "grid_step_base_pips"),
                "take_proffit_pips": _side_avg(cfg, "take_proffit_base_pips"),
                "mult_stop": _side_avg(cfg, "mult_stop_base"),
                "multi_lots_factor": _side_avg(cfg, "multi_lots_factor_base"),
            })
        return recs

    new_files: dict = {}
    parsed = reused = 0
    cache_key_self = cache_key(cache_path)
    for log_path in glob.glob(log_glob, recursive=True):
        key = cache_key(log_path)
        if cache_key_self == key:
            continue
        try:
            st = os.stat(log_path)
            fp = [st.st_size, st.st_mtime_ns]
        except OSError:
            continue
        entry = cached_files.get(key)
        if entry and entry.get("fp") == fp:
            new_files[key] = entry
            reused += 1
        else:
            new_files[key] = {"fp": fp, "records": _parse_one(log_path)}
            parsed += 1

    store = CalibrationStore()
    for entry in new_files.values():
        for r in entry.get("records") or []:
            store.add(CalibrationRecord(**{k: r.get(k) for k in _REC_FIELDS}))

    try:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        tmp = f"{cache_path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": _CACHE_VERSION, "files": new_files}, f)
        os.replace(tmp, cache_path)
    except OSError:
        pass  # cache is an optimization; a failed save just means a slower next boot

    print(f"[mem-calibration] cache: {reused} log files reused, {parsed} parsed fresh",
          flush=True)
    return store
