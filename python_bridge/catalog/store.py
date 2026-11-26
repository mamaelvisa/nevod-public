"""Run catalog: one human-readable JSON document per tested config (the
"картотека" - filename encodes symbol/scores/direction/id for browsing),
plus a SQLite registry that mirrors the summary fields for fast bulk
analysis (pandas.read_sql over hundreds of runs, no need to open/parse
every file by hand). The JSON files are the source of truth; the SQLite
index is a rebuildable cache over them (see rebuild_index()).

Schema (JSON document, schema_version 1):
{
  "schema_version": 1,
  "kind": "run",                # ROADMAP.md NOW-list, 2026-07-12 - see note below
  "run_id": "a1b2c3d4",
  "symbol": "EURUSD",
  "broker": "BrokerR Ltd (BrokerR-ECN)",  # whose prices/costs these are; "" on pre-2026-07-09 docs
  "direction": "BS",           # "B" | "S" | "BS"
  "created_at": "2026-07-06T12:00:00+00:00",
  "visibility": "catalog",      # "catalog" | "personal" - see note below
  "config": {...TUNABLE_FIELDS + use_probe...},
  "param_hash": "...",          # see hashing.py - independent of period
  "scores": {"overall": null, "robustness": null, "safety": null},
  "test_runs": [
    {"tested_at": "...", "engine": "mt5"|"python",
     "period": ["2025-01-01", "2025-08-30"],
     "deposit": 10000.0, "ledger_sweep": false,   # see note below, both optional
     "recovery_factor": ..., "profit": ..., "equity_dd": ..., "trades": ...,
     "sharpe_ratio": ..., "ulcer_index": ..., "martin_ratio": ...,
     "walk_forward": null,
     "warnings": {"gaps": [{"start": ..., "end": ..., "duration_hours": ...}],
                  "bad_data_percent": ...},
     "cycles": [{"direction": 1, "levels": 3, "open_time": "...",
                 "close_time": "...", "lifetime_hours": ..., "profit": ...,
                 "closed": true}, ...]}
  ]
}

"warnings" (added 2026-07-11, engine="python" only): tick_cache.load_quality()
for the exact window this test_run fetched - tick-history holes (excluding
the routine weekly market closure) and bad_data_percent, the share of
TRADING time with zero tick coverage. Absent on documents written before
this date and on any test_run where the caller didn't pass warnings=...

New test periods get APPENDED to test_runs (a 2016 result added to a
config that already has a 2015 result, per the user's own example) rather
than overwriting - one document accumulates its whole test history.

param_hash comparability (2026-07-11, fixed 2026-07-12): TUNABLE_FIELDS
grew from 15 symmetric fields to ~90, then ~117 (buy/sell independence +
every EA-marked-optimizable field - see config.py's module docstring).
Until 2026-07-12, param_hash() hashed a raw dump of whatever
TUNABLE_FIELDS was AT CALL TIME, so every such growth broke dedup/
find_by_param_hash() lookups against documents written before it - "the
same config" hashed differently depending on which schema era wrote it.
Fixed: hashing.py's param_hash() now hashes only the fields that DIFFER
from the EA's own shipped default, so a field added later with a sane
(EA-matching) default no longer changes the hash of a config that never
touched it - this class of break should not recur on future field
growth. This fix is itself ONE MORE one-time break (a diff-based payload
is byte-different from every prior raw-dump hash, even for an identical
config) - the last one under this failure mode, not migrated
retroactively. The documents themselves stay fully readable (config/
test_runs/scores untouched) in all cases - only cross-schema hash-based
matching breaks. SCHEMA_VERSION was not bumped for either change (the
JSON shape itself didn't change, only how param_hash derives its digest).

"cycles" (added 2026-07-07, python engine only): the RAW, unconstrained
per-cycle simulation (see engine/orders.py's cycle_to_dict) - a cheap
(hundreds of small dicts, unlike the per-tick floating_pnl_curve/
margin_curve, which are NOT persisted anywhere) way to later answer
"compare raw vs stop-out-truncated" or "would this be great if not for one
long-hung grid" without rerunning the engine. Not present on documents
written before this date - callers reading "cycles" must tolerate a
missing key, not assume every test_run entry has one.

"kind" (added 2026-07-12, ROADMAP.md's NOW list): every document
create_run() writes is "run" - a plain backtest/optimization result, the
only kind that has ever existed in this catalog. Added preemptively,
before ROADMAP.md's U3 (scenario cards) or any other non-run document
kind exists, so the catalog and everything that reads it can already
distinguish "a run result" from "something else" the day a second kind
is introduced, instead of every reader needing a retroactive audit.
Documents written before this date have NO "kind" key at all - readers
must treat a missing key as "run" (`doc.get("kind", "run")`), never
assume its presence. The SQLite `runs` index table stays run-only by
convention (only create_run() inserts into it) - a future non-run kind
gets its own table or stays JSON-only, not shoehorned into this one.

"visibility" (added 2026-07-12, ROADMAP.md "personal run" feature):
"catalog" (default - every pre-existing document has no explicit value,
readers must treat a missing key as "catalog") means the card is part of
the shared картотека listing (gui/server.py::catalog_cards() only shows
these by default). "personal" is a NEW state for ad-hoc "ковыряние"
trials launched with optimize_supervisor_config_fast.py's --personal
flag - the trial is still fully recorded (same create_run/add_test_result
calls, same complete document), just held OUT of the default catalog view
until either it's found to be red-ocean (auto-promoted immediately - see
optimize_supervisor_config_fast.py's _is_red_ocean()) or the user
explicitly completes+sends it (scripts/complete_card.py, set_visibility()
below). Never a separate storage lane - one document, one field.

"deposit"/"ledger_sweep" on a test_run entry (added 2026-07-12): the
run/reference deposit and piggy-bank-sweep setting THAT SPECIFIC pass was
computed with - omitted entirely (both keys absent) on every test_run
predating this date and on any entry whose caller didn't pass them (e.g.
pruned/failed/reused campaign entries), never defaulted/fabricated.
Lets a card be checked against ROADMAP.md's M1 draft standard format
(python_bridge/catalog/standard_format.py) without re-parsing metrics.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3

from . import cardfile
import threading
import uuid
from datetime import datetime, timezone

import pandas as pd

from ..provenance import seal
from .hashing import param_hash as compute_param_hash

SCHEMA_VERSION = 1

_DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    symbol TEXT NOT NULL,
    broker TEXT NOT NULL DEFAULT '',
    direction TEXT NOT NULL,
    param_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    file_path TEXT NOT NULL,
    visibility TEXT NOT NULL DEFAULT 'catalog',
    worker_nick TEXT,
    overall_score REAL,
    robustness_score REAL,
    safety_score REAL,
    grid_step_base_pips INTEGER,
    take_proffit_base_pips INTEGER,
    multi_lots_factor_base REAL,
    mult_stop_base INTEGER,
    max_lot_base REAL,
    adx_trend_threshold REAL,
    adx_release_threshold REAL,
    use_probe INTEGER,
    use_adx_gate INTEGER,
    vol_ratio_min REAL,
    vol_ratio_max REAL
);

CREATE INDEX IF NOT EXISTS idx_runs_param_hash ON runs(param_hash);
CREATE INDEX IF NOT EXISTS idx_runs_symbol ON runs(symbol);

CREATE TABLE IF NOT EXISTS test_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    tested_at TEXT NOT NULL,
    engine TEXT NOT NULL,
    period_start TEXT,
    period_end TEXT,
    deposit REAL,
    ledger_sweep INTEGER,
    recovery_factor REAL,
    profit REAL,
    equity_dd REAL,
    trades INTEGER,
    sharpe_ratio REAL,
    ulcer_index REAL,
    martin_ratio REAL,
    profit_factor REAL,
    expected_payoff REAL,
    z_score REAL,
    seismo_score REAL
);

CREATE INDEX IF NOT EXISTS idx_test_runs_run_id ON test_runs(run_id);
"""

_FILENAME_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")


def _fmt_score(value: float | None) -> str:
    return "NA" if value is None else f"{value:.2f}"


def _sql_summary_fields(metrics: dict) -> tuple:
    """Maps a metrics dict onto the test_runs table's fixed SQL columns for
    fast bulk queries - accepts either report.py's canonical field names
    (net_profit/equity_max_drawdown/equity_ulcer_index/equity_martin_ratio)
    or the plain ad-hoc names (profit/equity_dd/ulcer_index/martin_ratio) a
    caller might pass directly, preferring report.py's names when present.

    Prefers the real mark-to-market (equity_*) figures over the balance_*
    ones, falling back to balance_*/the older max_drawdown key only when a
    caller didn't supply floating_pnl_curve to compute_metrics() (so
    equity_* was never computed at all) - see report.py/supervisor_worker.py.
    Found 2026-07-07: balance_* alone is structurally blind to intra-cycle
    floating drawdown under tp_level_without_loss (every closed cycle is a
    win by construction, so balance drawdown is always ~0 regardless of how
    close the account actually came to a margin call).

    seismo_score (2026-07-14, user request - "почему не вижу колонку
    seismo, проверь чтобы названия были типовыми"): supervisor_worker.py/
    remote_worker.py write the FULL seismo_components() breakdown as
    metrics["seismo"] (a nested dict - hang/tempo/concentration components
    plus the single scalar "seismo_score", see seismo.py) - this pulls out
    just that scalar, matching the SAME flat-column pattern every other
    summary field here already uses, under seismo.py's OWN name for it
    (not a bare "seismo", which is the dict, not a number - the naming gap
    the user actually flagged: the GUI column used to be keyed "seismo"
    with nothing behind it, not "seismo_score" matching the real field)."""
    seismo = metrics.get("seismo")
    return (
        metrics.get("equity_recovery_factor", metrics.get("recovery_factor")),
        metrics.get("net_profit", metrics.get("profit")),
        metrics.get("equity_max_drawdown", metrics.get("equity_dd", metrics.get("max_drawdown"))),
        metrics.get("trades"),
        metrics.get("sharpe_ratio"),
        metrics.get("equity_ulcer_index", metrics.get("balance_ulcer_index", metrics.get("ulcer_index"))),
        metrics.get("equity_martin_ratio", metrics.get("balance_martin_ratio", metrics.get("martin_ratio"))),
        metrics.get("profit_factor"),
        metrics.get("expected_payoff"),
        metrics.get("z_score"),
        seismo.get("seismo_score") if isinstance(seismo, dict) else None,
    )


def _safe(s: str) -> str:
    return _FILENAME_UNSAFE.sub("_", s)


class MissingHourlyCurves(ValueError):
    """Карточка python-испытания с ненулевыми сделками пишется без кривых."""


def curves_truncated(engine: str, metrics: dict) -> bool:
    """Тот же предикат, что у сторожа, но БЕЗ исключения - чтобы вызывающий мог
    спросить ЗАРАНЕЕ и обойтись со случаем по-своему.

    Нужен кампании. Там `study.tell` идёт РАНЬШЕ записи карточки, и отказ на
    записи означал бы худшее из возможного: испытание уже засчитано с оценкой,
    карточки нет, а исключение летит мимо автомата обрыва - тот считает только
    отказы воркера (returncode != 0) и о неудачной ЗАПИСИ не знает. Поэтому
    кампания спрашивает до tell и уводит урезанный результат в тот же путь
    отказа, который автомат видит. Замечание пришло от параллельной сессии,
    и оно оказалось точнее, чем выглядело: она предполагала «отказ на каждом
    испытании при регрессии фермы», а на деле отказ шёл мимо счётчика вовсе.
    """
    try:
        _check_curves("", engine, metrics, None)
    except MissingHourlyCurves:
        return True
    return False


def _check_curves(run_id: str, engine: str, metrics: dict,
                   curves_omitted_reason: str | None) -> None:
    """T-073 (2026-08-15): УРЕЗАННЫЙ payload больше не записывается молча.

    ЧТО БЫЛО. Ферма 27-28.07 писала карточки без hourly_curves - у девяти
    каталогов из двадцати шести их нет ни у одной карточки, у четырёхлетних
    KOPILKA есть у 27 из 591. Устаревшая копия кода на ферме не упала, а
    ОТДАЛА НЕПОЛНЫЙ payload, и путь записи принял его без единого слова:
    `if payload.get("hourly_curves")` - есть, кладём; нет, идём дальше. Что
    кривые в тот момент СУЩЕСТВОВАЛИ, видно по тем же карточкам: в них лежит
    seismo, который считается из кривых.

    ЦЕНА, ставшая денежной 15.08. Пол конфига считается из кривых, а по полу
    судит критерий приёмки. Пока карточки без кривых, дедупликация кампании
    обязана ОТКАЗЫВАТЬСЯ их переиспользовать и считать испытание заново
    (optimize_supervisor_config_fast._reuse_scorable), иначе хороший конфиг
    получит штраф мёртвого за дефект записи месячной давности. То есть каждая
    такая карточка стоит полного пересчёта.

    ПОЧЕМУ ЗДЕСЬ, а не в кампании. Кампания - один путь записи из девяти;
    через add_test_result идут также remote, slow_verify, complete_cards_batch,
    extend_card_window, pilot_community_sets, run_fixed_pass. Ферма писала
    отсюда же. Сторож у одного писателя оставил бы восемь.

    ЧТО ИМЕННО ОТВЕРГАЕТСЯ - НЕ «нет кривых», а САМОПРОТИВОРЕЧИЕ. Первая
    редакция этой проверки отвергала любую python-карточку с ненулевыми
    сделками и без кривых, и уронила 18 тестов и 34 ошибки в наборе. Это был
    честный сигнал, а не помеха: `add_test_result` - общий вход каталога, и
    фикстуры законно пишут НЕПОЛНЫЕ метрики (тест GUI сеет net_profit/dd/recf/
    trades, чтобы проверить эндпойнт отчёта). Заставлять их таскать фальшивый
    блок кривых значило бы учить людей подсовывать мусор ради проверки - это
    хуже болезни.

    Разница между фикстурой и фермовой карточкой измерена, а не угадана:

      фермовая  engine=python trades=1304 seismo=ЕСТЬ  hourly_curves=НЕТ
      фикстура  engine=python trades=42   seismo=нет   hourly_curves=нет

    seismo считается ИЗ кривых (run_one_trial: metrics["seismo"] =
    seismo_components(hourly_curves, ...)). Карточка, несущая seismo без
    кривых, утверждает и что кривые были, и что их нет - это ОТПЕЧАТОК
    УРЕЗАНИЯ, и подделать его фикстура не может. Честно неполные метрики не
    несут ни того, ни другого и проходят.

    ЧЕМ ЗА ЭТО ПЛАЧЕНО, названо вслух: урезание, потерявшее И кривые, И seismo,
    эта проверка не увидит. Такого случая в каталоге нет ни одного (ферма
    теряла только кривые), но это сужение, а не полнота.

    ПОЧЕМУ ИСКЛЮЧЕНИЕ ВСЁ РАВНО ЯВНОЕ. Пять писателей (complete_cards_batch,
    extend_card_window, pilot_community_sets, run_fixed_pass, slow_verify)
    кривые ПОЛУЧАЛИ в payload и просто не переносили в карточку - это
    исправлено там же, одной строкой на каждого, а не объявлено исключением.
    Параметр остаётся для будущего писателя, который кривых действительно не
    делает: пусть это будет решением со строкой-причиной в коде, а не тишиной.
    Сегодня им не пользуется никто, и тест это стережёт.

    Мёртвый конфиг (trades == 0) не проверяется: у него законное значение -
    штраф, кривые ему не нужны (objective.can_score рассуждает так же).
    Двигатель "mt5" не проверяется: тестер кривых не отдаёт по устройству.
    """
    if not str(engine or "").startswith("python"):
        return
    if not metrics.get("trades"):
        return
    if metrics.get("hourly_curves") or curves_omitted_reason:
        return
    if not metrics.get("seismo"):
        return
    raise MissingHourlyCurves(
        f"{run_id}: карточка python-испытания с {metrics['trades']} сделками "
        f"несёт seismo, но НЕ несёт hourly_curves, из которых seismo и "
        f"считается. Это урезанный payload: кривые были, а до карточки не "
        f"доехали - так ферма писала 27-28.07. Пол по такой карточке не "
        f"считается, значит и критерий приёмки, и кампания обязана "
        f"пересчитывать её заново. Проверьте, что код воркера не устарел. Если "
        f"этот путь кривых действительно не делает - передайте "
        f"curves_omitted_reason='<почему>', чтобы это было решением, а не тишиной.")


class RunCatalog:
    """Thread-safe (not just process-safe): a mixed local+remote optuna
    campaign (see optimize_supervisor_config_fast.py) dispatches local and
    SSH-remote trials from two different scheduler threads, both of which
    call create_run/add_test_result/set_scores as their own trials finish -
    sqlite3 connections are check_same_thread by default (raises if used
    from a different OS thread than the one that opened them), and even
    with that disabled, concurrent writers to one sqlite file need external
    serialization or "database is locked" errors are a real risk under
    write contention - self._lock covers both concerns with one mutex."""

    def __init__(self, root_dir: str):
        self.root_dir = root_dir
        os.makedirs(root_dir, exist_ok=True)
        self.db_path = os.path.join(root_dir, "registry.sqlite3")
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.executescript(_DB_SCHEMA)
        # migration for registries created before the broker column existed
        # (CREATE TABLE IF NOT EXISTS won't touch an existing table)
        cols = {row[1] for row in self._conn.execute("PRAGMA table_info(runs)")}
        if "broker" not in cols:
            self._conn.execute("ALTER TABLE runs ADD COLUMN broker TEXT NOT NULL DEFAULT ''")
        if "visibility" not in cols:
            self._conn.execute("ALTER TABLE runs ADD COLUMN visibility TEXT NOT NULL DEFAULT 'catalog'")
        if "worker_nick" not in cols:
            self._conn.execute("ALTER TABLE runs ADD COLUMN worker_nick TEXT")
        if "use_adx_gate" not in cols:
            # "режим базы" File-menu toggle (2026-07-15, user request):
            # "только MT5-совместимость" hides cards whose config uses
            # Nevod-only synthetic knobs (use_adx_gate/use_probe - no real
            # .set-file counterpart, see pilot_community_sets.py's module
            # docstring) that a stock MT5 Setka EA could never reproduce.
            # use_probe already had its own SQL column; use_adx_gate did
            # not - added here the same way. Existing rows backfilled to
            # NULL by this ALTER (SQLite has no expression-default backfill
            # from other columns) - rebuild_index() fixes them from the
            # real JSON docs on next call; until then NULL reads as
            # "unknown", not silently as either mode.
            self._conn.execute("ALTER TABLE runs ADD COLUMN use_adx_gate INTEGER")
        if "vol_ratio_min" not in cols:
            # task #62/#96 follow-up (2026-07-18): use_adx_gate/use_probe
            # alone was an INCOMPLETE MT5-compatibility check -
            # policy.py::build_overrides() rescales grid_step/take_proffit/
            # multi_lots_factor by an ATR-driven vol_ratio whenever the
            # trend kill-switch isn't gating (use_adx_gate=False does NOT
            # disable it - see search_space.setka_incompatibility_reasons'
            # updated docstring). Same NULL-until-rebuild_index() precedent
            # as use_adx_gate above - every existing row predates this
            # column and ran with the SupervisorConfig default (0.5, 3.0),
            # never an explicit pin, so NULL correctly reads as "unknown
            # until rebuilt", not silently "compatible".
            self._conn.execute("ALTER TABLE runs ADD COLUMN vol_ratio_min REAL")
            self._conn.execute("ALTER TABLE runs ADD COLUMN vol_ratio_max REAL")
        tr_cols = {row[1] for row in self._conn.execute("PRAGMA table_info(test_runs)")}
        if "deposit" not in tr_cols:
            self._conn.execute("ALTER TABLE test_runs ADD COLUMN deposit REAL")
        if "ledger_sweep" not in tr_cols:
            self._conn.execute("ALTER TABLE test_runs ADD COLUMN ledger_sweep INTEGER")
        if "profit_factor" not in tr_cols:
            self._conn.execute("ALTER TABLE test_runs ADD COLUMN profit_factor REAL")
        if "expected_payoff" not in tr_cols:
            self._conn.execute("ALTER TABLE test_runs ADD COLUMN expected_payoff REAL")
        if "z_score" not in tr_cols:
            self._conn.execute("ALTER TABLE test_runs ADD COLUMN z_score REAL")
        if "seismo_score" not in tr_cols:
            self._conn.execute("ALTER TABLE test_runs ADD COLUMN seismo_score REAL")
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # --- writing ---------------------------------------------------------

    def create_run(self, symbol: str, direction: str, config: dict, use_probe: bool = False,
                   broker: str = "", provenance: dict | None = None,
                   visibility: str = "catalog") -> str:
        """direction: "B", "S", or "BS". config: TUNABLE_FIELDS dict (extra
        keys ignored for the hash/registry columns, but stored verbatim in
        the JSON document). broker: whose prices/costs the run is priced
        against, e.g. "BrokerR Ltd (BrokerR-ECN)" - see
        symbol_spec.SymbolSpec.broker_label(). provenance: the code/env
        fingerprint (provenance.engine_fingerprint()) the run was computed
        with, for post-hoc forensics; the campaign driver's fingerprint by
        convention - remote workers get the same code rsync'd at campaign
        start, so it identifies THEIR code too unless a deploy was skipped.
        visibility: "catalog" (default, shows in the shared картотека
        listing) or "personal" (held out of it - see module docstring's
        "visibility" note; a caller passes "personal" for an ad-hoc
        --personal trial, promoted later via set_visibility()).
        Returns the new run_id."""
        with self._lock:
            run_id = uuid.uuid4().hex[:8]
            while self._get_row(run_id) is not None:  # astronomically unlikely, cheap to guard anyway
                run_id = uuid.uuid4().hex[:8]

            ph = compute_param_hash(config)
            created_at = datetime.now(timezone.utc).isoformat()

            doc = {
                "schema_version": SCHEMA_VERSION,
                "kind": "run",
                "run_id": run_id,
                "symbol": symbol,
                "broker": broker,
                "direction": direction,
                "created_at": created_at,
                "visibility": visibility,
                "config": {**config, "use_probe": use_probe},
                "param_hash": ph,
                "scores": {"overall": None, "robustness": None, "safety": None},
                "test_runs": [],
            }
            if provenance is not None:
                doc["provenance"] = provenance

            file_path = self._write_doc(run_id, doc)
            # _write_doc() -> seal(doc) mutates `doc` IN PLACE (provenance.py's
            # own docstring: "Проставляет на месте") and returns the same
            # object - by the time _write_doc() returns, doc["worker"]["nick"]
            # is already set, no second load_worker_identity() call needed.
            worker_nick = doc.get("worker", {}).get("nick")

            self._conn.execute(
                "INSERT INTO runs (run_id, symbol, broker, direction, param_hash, created_at, file_path, "
                "visibility, worker_nick, grid_step_base_pips, take_proffit_base_pips, multi_lots_factor_base, "
                "mult_stop_base, max_lot_base, adx_trend_threshold, adx_release_threshold, use_probe, "
                "use_adx_gate, vol_ratio_min, vol_ratio_max) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id, symbol, broker, direction, ph, created_at, file_path, visibility, worker_nick,
                    config.get("grid_step_base_pips"), config.get("take_proffit_base_pips"),
                    config.get("multi_lots_factor_base"), config.get("mult_stop_base"),
                    config.get("max_lot_base"), config.get("adx_trend_threshold"),
                    config.get("adx_release_threshold"), int(use_probe),
                    int(config.get("use_adx_gate", True)),
                    # SupervisorConfig's own defaults (config.py) - every
                    # caller that hasn't explicitly pinned these (i.e.
                    # every caller before task #62/#96's static_mode) ran
                    # with this exact range, never an explicit 1.0/1.0.
                    config.get("vol_ratio_min", 0.5), config.get("vol_ratio_max", 3.0),
                ),
            )
            self._conn.commit()
            return run_id

    def add_test_result(
        self,
        run_id: str,
        engine: str,
        period: tuple[str, str],
        metrics: dict,
        warnings: dict | None = None,
        deposit: float | None = None,
        ledger_sweep: bool | None = None,
        tick_cache_sha256: str | None = None,
        curves_omitted_reason: str | None = None,
    ) -> None:
        """engine: "mt5" | "python". metrics: any subset of
        recovery_factor/profit/equity_dd/trades/sharpe_ratio/ulcer_index/
        martin_ratio/profit_factor/expected_payoff/z_score/walk_forward/
        seismo (the nested dict seismo_components() returns - only its
        "seismo_score" scalar reaches the SQL summary, see
        _sql_summary_fields()) - appended to the document's test_runs
        list (never overwrites a previous period's result). warnings:
        tick_cache.load_quality()'s output ({"gaps": [...],
        "bad_data_percent": ...}) for the window this result was computed
        over - omitted entirely when None or empty, so old readers that
        don't know the key see nothing different. deposit/ledger_sweep:
        what this specific pass was actually computed with - omitted
        entirely when None (module docstring's "deposit"/"ledger_sweep"
        note); feeds standard_format.py's M1 completeness check.
        tick_cache_sha256: tick_cache.window_checksum()'s output for the
        exact window this test_run was computed over - checklist item 8
        (2026-07-13, user request), the "which exact tick bytes" half of
        provenance (the document-level worker/checksum/hmac block from
        provenance.seal() already covers "which worker/code", not "which
        data"). The master can later recompute tick_cache.window_checksum()
        on its OWN copy of the same window and compare against this value
        via tick_cache.verify_window_checksum() - a mismatch means this
        test_run was computed against different tick bytes than the
        master's canonical dataset. Omitted entirely when None, same
        backward-compat reasoning as warnings/deposit/ledger_sweep above."""
        with self._lock:
            _check_curves(run_id, engine, metrics, curves_omitted_reason)
            doc = self._read_doc(run_id)
            tested_at = datetime.now(timezone.utc).isoformat()
            entry = {
                "tested_at": tested_at,
                "engine": engine,
                "period": list(period),
                **metrics,
            }
            if curves_omitted_reason:
                # ПО РЕШЕНИЮ, а не по поломке - метка нужна дедупликации
                # кампании: карточку, урезанную сбоем, честно пересчитать
                # СТОИТ (пересчёт даст кривые), а карточку писателя, который
                # кривых не делает, пересчитывать бессмысленно - выйдет ровно
                # такая же. Без метки эти два случая неразличимы, и второй
                # оплачивается полным пересчётом испытания навсегда.
                entry["curves_omitted_reason"] = curves_omitted_reason
            if warnings:
                entry["warnings"] = warnings
            if deposit is not None:
                entry["deposit"] = deposit
            if ledger_sweep is not None:
                entry["ledger_sweep"] = ledger_sweep
            if tick_cache_sha256 is not None:
                entry["tick_cache_sha256"] = tick_cache_sha256
            doc["test_runs"].append(entry)
            self._write_doc(run_id, doc, rename=False)
            # re-seal on every write (module docstring) means the worker who
            # ADDED this test_run may differ from create_run()'s original
            # worker - keep the SQL registry's worker_nick current, same as
            # every other write path below.
            self._conn.execute("UPDATE runs SET worker_nick = ? WHERE run_id = ?",
                               (doc.get("worker", {}).get("nick"), run_id))

            self._conn.execute(
                "INSERT INTO test_runs (run_id, tested_at, engine, period_start, period_end, "
                "deposit, ledger_sweep, "
                "recovery_factor, profit, equity_dd, trades, sharpe_ratio, ulcer_index, martin_ratio, "
                "profit_factor, expected_payoff, z_score, seismo_score) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, tested_at, engine, period[0], period[1],
                 deposit, None if ledger_sweep is None else int(ledger_sweep),
                 *_sql_summary_fields(metrics)),
            )
            self._conn.commit()

    def delete_run(self, run_id: str) -> None:
        """Removes a card entirely: its JSON document, the row in `runs`,
        and every row in `test_runs` - for a card that never should have
        made it into the catalog at all (e.g. a batch pipeline's own
        cleanup of a run it created but then failed to complete, per the
        user's "битые прогоны удаляй" instruction, 2026-07-15). Silently
        a no-op if run_id doesn't exist (already gone, or never
        committed) - matches this module's general "cleanup is cheap and
        idempotent" style elsewhere (e.g. _remove_cache_entry in
        tick_cache.py)."""
        with self._lock:
            row = self._get_row(run_id)
            if row is None:
                return
            try:
                path = cardfile.resolve(self._current_file_path(run_id))
                if os.path.exists(path):
                    os.remove(path)
            except KeyError:
                pass
            self._conn.execute("DELETE FROM test_runs WHERE run_id = ?", (run_id,))
            self._conn.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
            self._conn.commit()

    def set_visibility(self, run_id: str, visibility: str) -> None:
        """Promotes/demotes a card between "personal" and "catalog" (module
        docstring's "visibility" note) - no filename change (unlike
        set_scores(), visibility isn't part of the "картотека" filename
        convention), so no rename."""
        with self._lock:
            doc = self._read_doc(run_id)
            doc["visibility"] = visibility
            self._write_doc(run_id, doc, rename=False)
            self._conn.execute("UPDATE runs SET visibility = ?, worker_nick = ? WHERE run_id = ?",
                               (visibility, doc.get("worker", {}).get("nick"), run_id))
            self._conn.commit()

    def set_scores(self, run_id: str, overall: float | None = None,
                    robustness: float | None = None, safety: float | None = None) -> None:
        """Updates whichever scores are passed (None = leave unchanged),
        in both the JSON document and the registry, and renames the file
        to reflect the new scores (the filename IS the "картотека" view -
        run_id inside it stays stable so nothing else needs updating)."""
        with self._lock:
            doc = self._read_doc(run_id)
            scores = doc["scores"]
            if overall is not None:
                scores["overall"] = overall
            if robustness is not None:
                scores["robustness"] = robustness
            if safety is not None:
                scores["safety"] = safety

            self._write_doc(run_id, doc, rename=True)

            self._conn.execute(
                "UPDATE runs SET overall_score = ?, robustness_score = ?, safety_score = ?, worker_nick = ? "
                "WHERE run_id = ?",
                (scores["overall"], scores["robustness"], scores["safety"],
                 doc.get("worker", {}).get("nick"), run_id),
            )
            self._conn.commit()

    # --- reading -----------------------------------------------------------

    def get_document(self, run_id: str) -> dict:
        with self._lock:
            return self._read_doc(run_id)

    def find_by_param_hash(self, config: dict) -> list[str]:
        """Dedup/skip-already-tested lookup - returns run_ids whose config
        (and, if given, test period via param_hash's own period folding)
        already matches. Pass the SAME period argument used when the
        original run's hash was computed for period-specific dedup, or
        omit it to match on parameters alone."""
        with self._lock:
            ph = compute_param_hash(config)
            cur = self._conn.execute("SELECT run_id FROM runs WHERE param_hash = ?", (ph,))
            return [row[0] for row in cur.fetchall()]

    def query(self, sql: str, params: tuple = ()) -> pd.DataFrame:
        """Raw bulk-analysis escape hatch - e.g.
        catalog.query("SELECT r.*, t.recovery_factor FROM runs r JOIN test_runs t ON t.run_id=r.run_id
        WHERE r.symbol=? AND t.recovery_factor > 2", ("EURUSD",))"""
        with self._lock:
            return pd.read_sql_query(sql, self._conn, params=params)

    def all_runs(self) -> pd.DataFrame:
        return self.query("SELECT * FROM runs")

    def all_test_runs(self) -> pd.DataFrame:
        return self.query("SELECT * FROM test_runs")

    def rebuild_index(self) -> int:
        """Rebuilds the SQLite registry entirely from the JSON documents on
        disk - the documents are the source of truth, this index is just a
        cache. Returns how many documents were (re-)indexed. Use after
        manually editing/copying .json files in, or if the .sqlite3 file
        is ever lost/corrupted."""
        with self._lock:
            self._conn.executescript("DELETE FROM test_runs; DELETE FROM runs;")

            count = 0
            for name in cardfile.card_names(self.root_dir):
                doc = cardfile.read_json(os.path.join(self.root_dir, name))

                # "kind" (2026-07-12): a shared catalog directory can now also
                # hold non-run documents (e.g. catalog/hypotheses.py's
                # "hypothesis" cards) that have no run_id/config at all - skip
                # them here the same way HypothesisRegistry.rebuild_index()
                # skips "run" documents. Legacy docs with no "kind" key are
                # "run" by convention (store.py's own schema docstring).
                # A stray document (no run_id/config - a control.json, a torn
                # file) must not abort the rebuild: the DELETE above already
                # ran, so a crash here leaves an EMPTY registry (06.09, T-231
                # mini on XAUUSD_KOPILKA_BS).
                if (not isinstance(doc, dict) or doc.get("kind", "run") != "run"
                        or "run_id" not in doc or "config" not in doc):
                    continue

                run_id = doc["run_id"]
                cfg = doc["config"]
                scores = doc.get("scores", {})
                self._conn.execute(
                    "INSERT INTO runs (run_id, symbol, broker, direction, param_hash, created_at, file_path, "
                    "visibility, worker_nick, overall_score, robustness_score, safety_score, "
                    "grid_step_base_pips, take_proffit_base_pips, multi_lots_factor_base, mult_stop_base, "
                    "max_lot_base, adx_trend_threshold, adx_release_threshold, use_probe, use_adx_gate, "
                    "vol_ratio_min, vol_ratio_max) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        run_id, doc["symbol"], doc.get("broker", ""), doc["direction"], doc["param_hash"], doc["created_at"],
                        os.path.join(self.root_dir, name), doc.get("visibility", "catalog"),
                        doc.get("worker", {}).get("nick"),
                        scores.get("overall"), scores.get("robustness"), scores.get("safety"),
                        cfg.get("grid_step_base_pips"), cfg.get("take_proffit_base_pips"),
                        cfg.get("multi_lots_factor_base"), cfg.get("mult_stop_base"),
                        cfg.get("max_lot_base"), cfg.get("adx_trend_threshold"),
                        cfg.get("adx_release_threshold"), int(cfg.get("use_probe", False)),
                        int(cfg.get("use_adx_gate", True)),
                        # task #62/#96 follow-up (2026-07-18): same
                        # SupervisorConfig-default fallback as create_run() -
                        # a doc predating this field ran with the unpinned
                        # (0.5, 3.0) range, never an implicit 1.0/1.0.
                        cfg.get("vol_ratio_min", 0.5), cfg.get("vol_ratio_max", 3.0),
                    ),
                )
                for tr in doc.get("test_runs", []):
                    period = tr.get("period", [None, None])
                    tr_ledger_sweep = tr.get("ledger_sweep")
                    self._conn.execute(
                        "INSERT INTO test_runs (run_id, tested_at, engine, period_start, period_end, "
                        "deposit, ledger_sweep, "
                        "recovery_factor, profit, equity_dd, trades, sharpe_ratio, ulcer_index, martin_ratio, "
                        "profit_factor, expected_payoff, z_score, seismo_score) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (run_id, tr.get("tested_at"), tr.get("engine"), period[0], period[1],
                         tr.get("deposit"), None if tr_ledger_sweep is None else int(tr_ledger_sweep),
                         *_sql_summary_fields(tr)),
                    )
                count += 1

            self._conn.commit()
            return count

    # --- internal ---------------------------------------------------------

    def _get_row(self, run_id: str):
        cur = self._conn.execute("SELECT run_id FROM runs WHERE run_id = ?", (run_id,))
        return cur.fetchone()

    def _current_file_path(self, run_id: str) -> str:
        cur = self._conn.execute("SELECT file_path FROM runs WHERE run_id = ?", (run_id,))
        row = cur.fetchone()
        if row is None:
            raise KeyError(f"unknown run_id {run_id!r}")
        return row[0]

    def _read_doc(self, run_id: str) -> dict:
        path = cardfile.resolve(self._current_file_path(run_id))
        if not os.path.exists(path):
            # registries written before the 2026-07-09 project move carry
            # absolute file_path columns rooted at the OLD tree; the
            # document itself lives next to the registry - retry there
            local = cardfile.resolve(os.path.join(self.root_dir, cardfile.plain_name(os.path.basename(path))))
            if os.path.exists(local):
                path = local
        return cardfile.read_json(path)

    def _filename_for(self, doc: dict) -> str:
        scores = doc["scores"]
        parts = [
            doc["symbol"],
            _fmt_score(scores.get("overall")),
            _fmt_score(scores.get("robustness")),
            _fmt_score(scores.get("safety")),
            doc["direction"],
            doc["run_id"],
        ]
        return _safe("_".join(parts)) + ".json"

    def _write_doc(self, run_id: str, doc: dict, rename: bool = True) -> str:
        new_name = self._filename_for(doc)
        new_path = os.path.join(self.root_dir, new_name)

        old_row = self._get_row(run_id)
        if old_row is not None and rename:
            old_path = cardfile.resolve(self._current_file_path(run_id))
            if old_path != new_path and os.path.exists(old_path):
                os.remove(old_path)

        # каждая запись перепечатывает checksum (документ мутирует:
        # test_runs дописываются, scores выставляются) - целостность
        # проверяется provenance.verify_card(doc)
        # КОМПАКТНАЯ ЗАПИСЬ (Т30, 07.08.2026). indent=2 стоил 62% объёма
        # картотеки: пять крупнейших карточек занимали 16.37 МБ на диске при
        # 6.18 МБ содержимого. На 44.6 ГБ это ~28 ГБ отступов - при том, что
        # карточки читают программы, а не люди (а человеку хватит
        # `python -m json.tool`).
        #
        # Безопасно по построению: card_checksum() считается по КАНОНИЧЕСКОЙ
        # форме (sort_keys + компактные разделители), и provenance.py прямо
        # это оговаривает - "переформатирование файла без смены ДАННЫХ сумму
        # не ломает". Поэтому старые карточки остаются валидными, а печати и
        # hmac продолжают сходиться без единой перезаписи.
        with open(new_path, "w", encoding="utf-8") as f:
            json.dump(seal(doc), f, ensure_ascii=False, separators=(",", ":"))

        if old_row is not None:
            self._conn.execute("UPDATE runs SET file_path = ? WHERE run_id = ?", (new_path, run_id))
            self._conn.commit()

        return new_path
