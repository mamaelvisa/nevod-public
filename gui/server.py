# -*- coding: utf-8 -*-
"""Trial GUI backend (2026-07-12, "собери пробный GUI" directive) - a thin
Flask wrapper around python_bridge's existing library functions, exactly the
"library first, CLI/CP/GUI thin wrappers" convention scripts/*.py already
follows. No business logic lives here: every route opens a catalog/registry/
queue object, calls a real library function, and serializes the result.

Run: python gui/server.py [--port 8787]
Then open http://127.0.0.1:8787/ in a browser.

Catalog model (confirmed against the real run_catalog/ layout, 2026-07-12):
each subdirectory of run_catalog/ (BURNIN_EURUSD, EURUSD_v5_fullcosts, ...)
is its OWN independent RunCatalog root - there is no single global catalog
today. HypothesisRegistry/ScenarioRegistry share the SAME sqlite3 file as
RunCatalog when pointed at the same directory (the "kind" discriminator,
A2/U-bundle) - so a "catalog name" in this API always means one such
directory, holding all three doc kinds together. The task queue
(manager/queue_store.py) and notes.py are project-wide singletons, not
per-catalog - queue at run_catalog/_queue, notes at <repo_root>/notes.json,
both via their own DEFAULT_* constants, never duplicated here.
"""
from __future__ import annotations

import argparse
import dataclasses
import html as html_module
import threading
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
from flask import Flask, Response, jsonify, request, send_from_directory

from python_bridge.catalog import RunCatalog
from python_bridge.catalog.baskets import BasketRegistry
from python_bridge.catalog.freshness import find_stale_run_ids
from python_bridge.catalog.hypotheses import HypothesisRegistry
from python_bridge.catalog.query import query_catalog, not_tested_row_to_ticket
from python_bridge.catalog.scenarios import ScenarioRegistry, scenario_to_optimize_kwargs
from python_bridge.catalog.standard_format import is_standard_complete, standard_flags
from python_bridge.config import TUNABLE_FIELDS, SupervisorConfig
from python_bridge.manager.queue_store import QueueStore, DEFAULT_QUEUE_DIR
from python_bridge.provenance import load_worker_identity
from python_bridge.search_space import compat_flags_from_fields, param_catalog, setka_incompatibility_reasons
from python_bridge.set_converter import export_to_set
from python_bridge import notes as notes_lib
from python_bridge import pocket_terminal
from python_bridge import tick_cache
from python_bridge import underwater_profile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_BASE = os.path.join(REPO_ROOT, "run_catalog")

app = Flask(__name__, static_folder=os.path.join(os.path.dirname(__file__), "static"))


# ---------------------------------------------------------------- helpers --

def _catalog_path(name: str) -> str:
    """Resolves a catalog `name` to an absolute path under run_catalog/,
    rejecting path traversal - `name` comes straight from the URL, this is
    the one place a malicious/typo'd path could otherwise escape the
    project directory."""
    path = os.path.normpath(os.path.join(CATALOG_BASE, name))
    if not (path == CATALOG_BASE or path.startswith(CATALOG_BASE + os.sep)):
        raise ValueError(f"invalid catalog name {name!r}")
    return path


def _clean(value):
    """NaN/NaT -> None so json.dumps doesn't choke (pandas leaves NaN in
    DataFrame->dict conversions; JSON has no NaN literal)."""
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def _records(df) -> list[dict]:
    return [_clean(r) for r in df.to_dict("records")]


def _ticket_dict(t) -> dict:
    return _clean(dataclasses.asdict(t))


def _queue() -> QueueStore:
    return QueueStore(DEFAULT_QUEUE_DIR)


def _err(exc: Exception, code: int = 400):
    return jsonify({"error": str(exc)}), code


# ------------------------------------------------------------- static UI --

@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/<path:filename>")
def static_files(filename):
    return send_from_directory(app.static_folder, filename)


# ---------------------------------------------------------------- params --

@app.get("/api/params")
def params_catalog():
    """MT5-style optimization parameter picker source (2026-07-12): full
    TUNABLE_FIELDS list with real current/default value + bounds/choices
    for the requested symbol - search_space.py::param_catalog() does the
    actual work, this route just serializes it."""
    symbol = request.args.get("symbol", "EURUSD")
    try:
        rows = param_catalog(symbol)
    except Exception as exc:  # noqa: BLE001
        return _err(exc)
    return jsonify(_clean(rows))


# -------------------------------------------------------------------- mt5 --

@app.get("/api/mt5/detect")
def mt5_detect():
    """Real broker + tradeable symbol list from a locally running MT5
    terminal (2026-07-12, GUI request: "определить вашего брокера... с
    спецификациями для тестирования"). Uses the same MetaTrader5 package
    mt5_feed.py already depends on - a fresh, short-lived connection per
    call (initialize then shutdown), not a shared/pooled one, since this
    endpoint is a manually-triggered button, not a hot path. `broker` is
    formatted "{company} ({server})" - the exact convention real catalog
    cards already use for their own `broker` field (confirmed against
    catalog/store.py's own doc-shape comment), so a detected broker slots
    into the same picker the catalog-derived ones populate, not a
    parallel format. Local-machine-only by nature - 503 (not an empty
    list) when no terminal is reachable, so the GUI can tell "nothing
    detected" apart from "detection failed"."""
    try:
        import MetaTrader5 as mt5
    except ImportError as exc:
        return _err(exc, 503)
    try:
        # Same shared-IPC discipline as pocket_terminal.connection_status()
        # (2026-07-27): mt5.shutdown() is process-global - closing a session
        # the tickman queue is actively fetching through kills its download
        # mid-call. Only initialize/shutdown a session of our own when
        # nothing in this process is connected.
        # Same rule as pocket_terminal.connection_status() (04.08): the
        # pathless initialize() LAUNCHES the registry-default terminal
        # when nothing is attached - detection must attach to a terminal
        # that is already running, and never to one the live flight owns.
        own_session = mt5.account_info() is None
        if own_session:
            path = pocket_terminal._attachable_terminal()
            if path is None:
                return jsonify({"error": "нет запущенного терминала, доступного "
                                         "для подключения (живой торговый "
                                         "терминал не используется)"}), 503
            if not mt5.initialize(path):
                return jsonify({"error": f"MT5 initialize() failed: {mt5.last_error()}"}), 503
        try:
            acc = mt5.account_info()
            if acc is None:
                return jsonify({"error": f"account_info() failed: {mt5.last_error()}"}), 503
            broker = f"{acc.company} ({acc.server})"
            raw_symbols = mt5.symbols_get() or ()
            symbols = [{
                "symbol": s.name,
                "digits": s.digits,
                "spread": s.spread,
                "contract_size": s.trade_contract_size,
                "volume_min": s.volume_min,
                "volume_max": s.volume_max,
                "volume_step": s.volume_step,
                "swap_long": s.swap_long,
                "swap_short": s.swap_short,
                "currency_base": s.currency_base,
                "currency_profit": s.currency_profit,
                "description": s.description,
            } for s in raw_symbols]
        finally:
            if own_session:
                mt5.shutdown()
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 503)
    return jsonify({"broker": broker, "symbols": symbols})


@app.get("/api/mt5/status")
def mt5_status():
    """Lightweight "is anything logged in" probe (2026-07-14, W6/File-menu
    "Подключить встроенный MetaTrader 5" feature) - deliberately NOT
    mt5_detect() above (that one lists every tradeable symbol, a much
    heavier per-call cost meant for a manual "detect broker" button, not
    something polled for a status badge). Drives three things in the GUI:
    the "MT5 подключен"/badge, the File-menu item's enabled state (only
    actionable when connected=false - see pocket_terminal.py's module
    docstring), and the settings-check/demo-account warning shown after a
    successful pocket-terminal connect."""
    return jsonify(pocket_terminal.connection_status())


@app.post("/api/mt5/pocket/connect")
def mt5_pocket_connect():
    """Launches the bundled pocket portable terminal (mt5_pocket/
    terminal64.exe) - see pocket_terminal.py. Returns immediately; the
    frontend polls /api/mt5/status afterward to notice once the user has
    logged in by hand in the window that just opened. Distinct status
    codes for the two real precondition failures (checked here, not left
    to launch_pocket_terminal()'s single RuntimeError type, so the
    frontend can tell "already connected" apart from "not installed"):
    404 = mt5_pocket/terminal64.exe was never provisioned (a fresh
    checkout of this repo, or the folder got deleted), 409 = something is
    already connected - launching a second terminal would be redundant."""
    if not pocket_terminal.is_provisioned():
        return _err("карманный терминал не установлен (mt5_pocket/terminal64.exe отсутствует)", 404)
    if pocket_terminal.connection_status()["connected"]:
        return _err("MT5 уже подключен — карманный терминал не нужен", 409)
    try:
        result = pocket_terminal.launch_pocket_terminal()
    except Exception as exc:  # noqa: BLE001
        return _err(exc)
    return jsonify(result)


@app.get("/api/tick_cache/symbols")
def tick_cache_symbols():
    """Symbols that actually have cached ticks on disk (2026-07-14, user
    request: broker symbol dropdowns must not show a tradeable symbol
    nobody has fetched ticks for yet - see mt5_detect() above, whose
    `symbols` list is every symbol the BROKER trades, unrelated to what's
    actually in tick_cache/). Frontend intersects this with mt5_detect()'s
    list before populating any symbol <select> - see app.js's
    distinctSymbols()."""
    try:
        symbols = tick_cache.cached_symbols()
    except Exception as exc:  # noqa: BLE001
        return _err(exc)
    return jsonify({"symbols": symbols})


# ------------------------------------------------------------- tick manager --
# docs/TICK_MANAGER_SPEC.md (2026-07-19). Thin HTTP layer over
# python_bridge.tick_manager; long operations run in daemon threads, the
# GUI polls /api/tickman/status (each pair's verdict + progress line).

_tickman_watcher = None


@app.get("/api/tickman/status")
def tickman_status():
    from python_bridge import tick_manager
    try:
        return jsonify({"config": tick_manager.load_config(),
                        "broker": tick_cache.get_active_broker(),
                        "watcher": bool(_tickman_watcher and _tickman_watcher._thread
                                        and _tickman_watcher._thread.is_alive()),
                        "pairs": tick_manager.status_all()})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.post("/api/tickman/config")
def tickman_config():
    from python_bridge import tick_manager
    try:
        tick_manager.save_config(request.get_json(force=True))
        return jsonify({"ok": True})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.post("/api/tickman/update/<symbol>")
def tickman_update(symbol):
    # terminal-touching ops go through the tickman FIFO (2026-07-26): N
    # parallel copy_ticks_range streams into one terminal are the §5.9
    # thinning class - the queue guarantees exactly one at a time.
    from python_bridge import tick_manager
    queued = tick_manager.enqueue_terminal_task("обновление", symbol)
    return jsonify({"queued": queued})


@app.post("/api/tickman/backfill/<symbol>")
def tickman_backfill(symbol):
    """«⤓ история c …»: pull a pair's ticks BACKWARD to an earlier start (user,
    2026-07-25: some symbols begin at 2025 though the broker has 2022+, and
    there was no GUI control for it). Reads the target start from JSON {"from":
    "YYYY-MM-DD"}; heavy full fetch, so it runs on its own thread like update."""
    from datetime import datetime
    from python_bridge import tick_manager
    raw = (request.get_json(silent=True) or {}).get("from")
    if not raw:
        return jsonify({"error": "missing 'from' date (YYYY-MM-DD)"}), 400
    try:
        new_from = datetime.strptime(str(raw)[:10], "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": f"bad 'from' date: {raw!r} (want YYYY-MM-DD)"}), 400
    queued = tick_manager.enqueue_terminal_task(
        "докачка истории", symbol, {"from": new_from.strftime("%Y-%m-%d")})
    return jsonify({"queued": queued, "from": new_from.strftime("%Y-%m-%d")})


@app.post("/api/tickman/recheck/<symbol>")
def tickman_recheck(symbol):
    from python_bridge import tick_manager
    threading.Thread(target=tick_manager.recheck_pair, args=(symbol,),
                     daemon=True, name=f"tickman-recheck-{symbol}").start()
    return jsonify({"started": True})


@app.post("/api/tickman/stop/<symbol>")
def tickman_stop(symbol):
    """Cooperative stop for a running update/decoy op (user, 2026-07-25) -
    sets the cancel flag; the op's progress callback raises on its next poll
    (~15s) and unwinds cleanly, marking the pair 'остановлено'."""
    from python_bridge import tick_manager
    tick_manager.request_stop(symbol)
    return jsonify({"stopping": True})


@app.post("/api/tickman/decoy/<symbol>")
def tickman_decoy(symbol):
    """«Докачать псевдоботом»: run the decoy-EA over the pair's hole span to
    force the terminal to download the missing ticks, splice, then MANDATORY-
    verify the span is filled (a hole surviving = red cross)."""
    from python_bridge import tick_manager
    queued = tick_manager.enqueue_terminal_task("псевдобот", symbol)
    return jsonify({"queued": queued})


@app.post("/api/tickman/watcher")
def tickman_watcher():
    from python_bridge import tick_manager
    global _tickman_watcher
    enabled = bool((request.get_json(silent=True) or {}).get("enabled"))
    if enabled:
        if _tickman_watcher is None:
            _tickman_watcher = tick_manager.FreshnessWatcher()
        _tickman_watcher.start()
    elif _tickman_watcher is not None:
        _tickman_watcher.stop()
    return jsonify({"watcher": enabled})


# --------------------------------------------------------------- catalogs --

@app.get("/api/catalogs")
def list_catalogs():
    """Real bug found 2026-07-12 ("Картотека - список - нет данных в
    таблице"): several run_catalog/ subdirectories (ADDON_EXP,
    ADX_AB_XAU, BENCH_XAU_GRID, STRESS_STAR_*, community_sets) hold
    OUTPUT FROM OTHER SCRIPTS (addon-grid experiments, ADX A/B
    comparisons, bench_xau_grid.py, "star" stress tests, a .set-file
    manifest) that reuse the run_catalog/<name>/ directory convention for
    their own unrelated JSON - none of it is a RunCatalog "run" document
    (confirmed: every file in those directories has neither `kind`=="run"
    nor a `run_id` key at all). Counting every *.json file regardless
    (the old behavior) advertised a nonzero "cards" count for catalogs
    Картотека's /cards route (RunCatalog.all_runs(), correctly run-only)
    would always show empty for - not a registry-desync bug, just a
    misleading count.

    Fixed via the SQLite registry's own `runs` table COUNT, NOT by
    opening/parsing every JSON file (a first attempt did that and was
    unusably slow - EURUSD_v5_fullcosts alone has 2560 files; this route
    runs on every page load). `RunCatalog(path).all_runs()` is exactly
    what catalog_cards() itself reads, so the count shown here is
    guaranteed to match what Картотека actually lists - one sqlite
    connect + indexed COUNT per catalog directory, not per file."""
    if not os.path.isdir(CATALOG_BASE):
        return jsonify([])
    out = []
    for name in sorted(os.listdir(CATALOG_BASE)):
        path = os.path.join(CATALOG_BASE, name)
        if not os.path.isdir(path) or name.startswith("_"):
            continue
        if not any(f.lower().endswith(".json") for f in os.listdir(path)):
            continue
        try:
            catalog = RunCatalog(path)
            try:
                n_runs = len(catalog.all_runs())
            finally:
                catalog.close()
        except Exception:  # noqa: BLE001 - a malformed/foreign directory just contributes 0
            n_runs = 0
        if n_runs:
            out.append({"name": name, "cards": n_runs})
    return jsonify(out)


def _with_standard_flags(catalog: RunCatalog, df: "pd.DataFrame") -> "pd.DataFrame":
    """Left-joins standard_format.py's per-run_id M1 completeness booleans
    onto a runs-table dataframe - one cheap indexed SQL aggregate (see
    standard_format.py), not a per-doc JSON read, so this stays fast at
    catalog_cards()'s "listing", not "single card", scale. A run_id with
    no test_runs at all (brand new) gets all-zero flags, not NaN/missing -
    the card genuinely has none of the three standard passes yet."""
    flag_cols = ["has_infinite_balance", "has_no_piggy_bank", "has_piggy_bank", "has_mt5_verified"]
    if df.empty:
        for c in flag_cols:
            df[c] = pd.Series(dtype="int64")
        df["standard_complete"] = pd.Series(dtype="bool")
        return df
    flags = standard_flags(catalog)
    merged = df.merge(flags, on="run_id", how="left")
    for c in flag_cols:
        merged[c] = pd.to_numeric(merged[c], errors="coerce").fillna(0).astype(int)
    merged["standard_complete"] = merged.apply(
        lambda r: is_standard_complete({c: r[c] for c in flag_cols}), axis=1)
    return merged


def _with_compat_flags(df: "pd.DataFrame") -> "pd.DataFrame":
    """Real batch mt5_compatible/mt5_compat_reasons per row (task #62/#96
    follow-up, 2026-07-18) - the "per-card batch check that doesn't exist
    yet" _with_latest_metrics()'s own docstring above has been pointing at.
    use_adx_gate/use_probe/vol_ratio_min/vol_ratio_max are already plain
    `runs` columns (store.py) - catalog.all_runs() returns them, no extra
    join needed, just the same canonical check every other compat surface
    (the /compat endpoint, .set export, catalog/query.py's query-mode rows)
    uses. NULL/unindexed old rows (pre-dating either column's migration)
    read as incompatible, not silently compatible - matches the existing
    fail-safe convention app.js's own (now-removed) client-side check used."""
    if df.empty:
        df["mt5_compatible"] = pd.Series(dtype="bool")
        df["mt5_compat_reasons"] = pd.Series(dtype="object")
        return df
    # NULL/NaN (unindexed old rows, pre-dating a column's migration) resolve
    # to SupervisorConfig's own true historical defaults BEFORE reaching the
    # canonical check - same fail-safe convention store.py's create_run/
    # rebuild_index and catalog/query.py's _row_for_match already use, not
    # a silent "unknown reads as compatible" gap.
    use_adx_gate = pd.to_numeric(df.get("use_adx_gate"), errors="coerce").fillna(1).astype(bool)
    use_probe = pd.to_numeric(df.get("use_probe"), errors="coerce").fillna(0).astype(bool)
    vol_ratio_min = pd.to_numeric(df.get("vol_ratio_min"), errors="coerce").fillna(0.5)
    vol_ratio_max = pd.to_numeric(df.get("vol_ratio_max"), errors="coerce").fillna(3.0)
    flags = pd.DataFrame({
        "use_adx_gate": use_adx_gate, "use_probe": use_probe,
        "vol_ratio_min": vol_ratio_min, "vol_ratio_max": vol_ratio_max,
    }).apply(lambda r: compat_flags_from_fields(
        r["use_adx_gate"], r["use_probe"], r["vol_ratio_min"], r["vol_ratio_max"],
    ), axis=1, result_type="expand")
    df["mt5_compatible"] = flags["mt5_compatible"]
    df["mt5_compat_reasons"] = flags["mt5_compat_reasons"]
    return df


_LATEST_METRIC_COLS = ["recovery_factor", "profit", "equity_dd", "trades",
                        "sharpe_ratio", "ulcer_index", "martin_ratio",
                        "profit_factor", "expected_payoff", "z_score",
                        "seismo_score", "period_start", "period_end"]

_LATEST_METRICS_SQL = """
    SELECT t.run_id, t.recovery_factor, t.profit, t.equity_dd, t.trades,
           t.sharpe_ratio, t.ulcer_index, t.martin_ratio,
           t.profit_factor, t.expected_payoff, t.z_score, t.seismo_score,
           t.period_start, t.period_end
    FROM test_runs t
    INNER JOIN (SELECT run_id, MAX(id) AS max_id FROM test_runs GROUP BY run_id) latest
        ON t.run_id = latest.run_id AND t.id = latest.max_id
"""


def _with_latest_metrics(catalog: RunCatalog, df: "pd.DataFrame") -> "pd.DataFrame":
    """Left-joins each card's MOST RECENT test_run's headline metrics onto
    a runs-table dataframe - one indexed SQL join (same "cheap aggregate,
    not a per-doc JSON scan" principle as _with_standard_flags), fixing a
    real bug found 2026-07-12 ("Картотека - список - повключал все
    колонки... все колонки пустые!"): catalog_cards() used to return ONLY
    `runs` table columns (config fields), so recovery_factor/profit/
    equity_dd/trades/sharpe_ratio/ulcer_index/martin_ratio were "—" on
    EVERY row in the default browse listing. profit_factor/expected_payoff/
    z_score were ALSO genuinely computed by report.compute_metrics() but
    never made it into the test_runs SQL columns at all (a second,
    narrower instance of the same bug - user follow-up 2026-07-12: "данные
    неполные, начиная колонки profit factor пусто") - now real too, via
    the same 3 new test_runs columns store.py's migration adds. seismo_score
    (2026-07-14, user follow-up: "почему не вижу колонку seismo") is real
    in browse mode too now, the same way - store.py's _sql_summary_fields()
    pulls it out of metrics["seismo"]["seismo_score"] (the full seismo
    breakdown IS computed per-card, by supervisor_worker.py/remote_worker.py,
    contrary to app.js's stale "needs a basket-wide check" comment - it just
    never had a flat SQL column until now). stopped_out/mt5_compat/"user"
    remain genuinely unavailable (see CATALOG_NO_SOURCE in app.js and the
    "user" case in catalogAccessor) - stopped_out only lives nested inside a
    conditional stop_out dict, not a flat metric, and mt5_compat needs a
    per-card batch check that doesn't exist yet. A run_id with no test_runs
    at all keeps every metric as None - honestly "not yet tested", not a
    fabricated zero."""
    if df.empty:
        for c in _LATEST_METRIC_COLS:
            df[c] = pd.Series(dtype="object" if c in ("period_start", "period_end") else "float64")
        return df
    latest = catalog.query(_LATEST_METRICS_SQL)
    return df.merge(latest, on="run_id", how="left")


@app.get("/api/catalog/<name>/cards")
def catalog_cards(name):
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            df = catalog.all_runs()
            if not bool(request.args.get("include_personal")):
                # "личный прогон" (2026-07-12): the default катротека
                # listing only ever shows visibility="catalog" cards -
                # personal ("ковыряние") cards stay in the Информер's
                # accumulator (see /personal_pending below) until sent.
                df = df[df.get("visibility", "catalog").fillna("catalog") == "catalog"]
            df = _with_standard_flags(catalog, df)
            df = _with_latest_metrics(catalog, df)
            df = _with_compat_flags(df)
            # real bug found 2026-07-12 ("ник не отображается"): browse
            # mode's Ник column was hardcoded blank in app.js regardless of
            # data - worker_nick (store.py, real: stamped by provenance.seal()
            # on every write) is the same "user" key query mode's
            # query_catalog() already exposes, renamed here for one
            # consistent field name across both modes.
            df = df.rename(columns={"worker_nick": "user"})
            # #27: flag Pareto-optimal cards (from the campaign's _pareto_front
            # .json) so Картотека can badge them ★
            try:
                pfp = os.path.join(path, "_pareto_front.json")
                if os.path.exists(pfp) and "run_id" in df.columns:
                    with open(pfp, encoding="utf-8") as f:
                        pids = set(json.load(f).get("run_ids") or [])
                    df["is_pareto"] = df["run_id"].isin(pids)
            except Exception:  # noqa: BLE001
                pass
        finally:
            catalog.close()
        return jsonify(_records(df))
    except Exception as exc:  # noqa: BLE001 - surfaced to the UI as-is
        return _err(exc)


@app.get("/api/catalog/<name>/personal_pending")
def catalog_personal_pending(name):
    """Информер's accumulator (2026-07-12): every visibility="personal"
    card for the CURRENT worker nick, with its M1 completeness flags -
    the button "сделать проходы завершенными и отправить в картотеку"
    enqueues one "complete_card" ticket per row this returns."""
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            df = catalog.all_runs()
            personal_df = df[df.get("visibility", "catalog").fillna("catalog") == "personal"]
            nick = load_worker_identity().get("nick")
            rows = []
            for run_id in personal_df["run_id"]:
                doc = catalog.get_document(run_id)
                if nick and doc.get("worker", {}).get("nick") != nick:
                    continue
                rows.append({"run_id": run_id, "symbol": doc.get("symbol"),
                             "direction": doc.get("direction"), "created_at": doc.get("created_at")})
            flags = standard_flags(catalog)
            flags_by_id = {r["run_id"]: r for r in flags.to_dict("records")}
            for row in rows:
                flags_row = flags_by_id.get(row["run_id"], {})
                row["has_infinite_balance"] = bool(flags_row.get("has_infinite_balance"))
                row["has_no_piggy_bank"] = bool(flags_row.get("has_no_piggy_bank"))
                row["has_piggy_bank"] = bool(flags_row.get("has_piggy_bank"))
                row["complete"] = is_standard_complete(flags_row)
        finally:
            catalog.close()
        return jsonify(_clean(rows))
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.post("/api/catalog/<name>/card/<run_id>/promote")
def catalog_card_promote(name, run_id):
    """Manual escape hatch alongside scripts/complete_card.py's automatic
    path - promotes an ALREADY-complete personal card without re-running
    anything (e.g. one the user re-tested by hand). Does NOT run missing
    passes - use the "complete_card" queue ticket for that."""
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            catalog.set_visibility(run_id, "catalog")
        finally:
            catalog.close()
        return jsonify({"run_id": run_id, "visibility": "catalog"})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.get("/api/catalog/<name>/card/<run_id>")
def catalog_card(name, run_id):
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            doc = catalog.get_document(run_id)
        finally:
            catalog.close()
        return jsonify(_clean(doc))
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 404)


# reporting/builder.py's reference balance for a chart display start point
# when a card carries no other hint - matches LAB_MANUAL's project-standard
# default deposit, same constant every other campaign entry point uses.
CHART_REFERENCE_DEPOSIT = 10000.0


def _balance_series(cycles: list[dict], reference_deposit: float, start_ts) -> "pd.Series":
    """Reconstructs a balance step-curve from persisted per-cycle
    close_time/profit (engine/orders.py::cycle_to_dict's JSON shape) - same
    cumulative-sum math as reporting/builder.py::_balance_curve_png, just
    against the catalog's own persisted cycles instead of live LegReport
    objects, so this never needs to re-run a backtest. Unparseable/open
    (no close_time) cycles are skipped, matching the report builder's own
    tolerance for legacy/incomplete records."""
    closed = [c for c in cycles if c.get("closed") and c.get("close_time")]
    closed.sort(key=lambda c: c["close_time"])
    times, values = [], []
    if start_ts:
        try:
            times.append(pd.Timestamp(start_ts))
            values.append(reference_deposit)
        except (ValueError, TypeError):
            pass
    running = reference_deposit
    for c in closed:
        try:
            ts = pd.Timestamp(c["close_time"])
        except (ValueError, TypeError):
            continue
        running += c.get("profit") or 0.0
        times.append(ts)
        values.append(running)
    if not times:
        return pd.Series(dtype="float64")
    return pd.Series(values, index=pd.DatetimeIndex(times))


def _floating_series(side_curve: dict | None) -> "pd.Series":
    """One side's hourly floating-P&L curve (optimize_supervisor_config_
    fast.py's persisted `hourly_curves.long/short` shape) as a Series
    indexed by real timestamps - `floating_close` is the hour-end snapshot,
    the same value seismo_score/joint_hourly_curves already treat as each
    hour's representative reading."""
    if not side_curve or not side_curve.get("hour_epoch"):
        return pd.Series(dtype="float64")
    idx = pd.to_datetime(side_curve["hour_epoch"], unit="s")
    return pd.Series(side_curve.get("floating_close", []), index=idx)


def build_curve(doc: dict, kind: str) -> dict | None:
    """(balance|equity) time series for a card's most recent test_run that
    persisted `cycles` - reconstructed on the spot from data already on
    disk, NOT a live re-run (that would need tick-cache access and take
    seconds to tens of seconds - out of scope for a GET request). Returns
    None when this card's test_run never persisted `cycles` (older docs
    predating 2026-07-07, or a run that errored before completing, or an
    engine="mt5"/verify_mt5 entry, which never carries them) - callers turn
    that into an honest "unavailable" response, never a fabricated flat
    line. Equity additionally needs `hourly_curves` (only present for runs
    launched through optimize_supervisor_config_fast.py's campaign driver)
    - balance-only docs return None for kind="equity" even though
    kind="balance" would succeed on the exact same doc."""
    test_runs = doc.get("test_runs") or []
    entry = next((t for t in reversed(test_runs) if t.get("cycles") is not None), None)
    if entry is None:
        return None
    period = entry.get("period") or [None, None]
    start_ts = period[0] or entry.get("tested_at")
    balance = _balance_series(entry["cycles"], CHART_REFERENCE_DEPOSIT, start_ts)
    if balance.empty:
        return None

    if kind == "balance":
        series = balance
    else:
        hc = entry.get("hourly_curves")
        if not hc:
            return None
        long_f = _floating_series(hc.get("long"))
        short_f = _floating_series(hc.get("short"))
        idx = balance.index.union(long_f.index).union(short_f.index).sort_values()
        b = balance.reindex(idx).ffill().fillna(CHART_REFERENCE_DEPOSIT)
        lf = long_f.reindex(idx).ffill().fillna(0.0)
        sf = short_f.reindex(idx).ffill().fillna(0.0)
        series = b + lf + sf

    return {
        "kind": kind,
        "reference_deposit": CHART_REFERENCE_DEPOSIT,
        "period": period,
        "points": [{"t": ts.isoformat(), "v": round(float(v), 2)} for ts, v in series.items()],
    }


@app.get("/api/catalog/<name>/card/<run_id>/curve")
def catalog_card_curve(name, run_id):
    kind = request.args.get("kind", "balance")
    if kind not in ("balance", "equity"):
        return _err(ValueError("kind must be 'balance' or 'equity'"))
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            doc = catalog.get_document(run_id)
        finally:
            catalog.close()
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 404)
    curve = build_curve(doc, kind)
    if curve is None:
        return jsonify({
            "error": "нет сохранённых данных для построения кривой (" + kind + ") у этого прогона",
        }), 404
    return jsonify(curve)


@app.get("/api/catalog/<name>/card/<run_id>/underwater")
def catalog_card_underwater(name, run_id):
    """Underwater profile - the chronic shallow-float metric (python_bridge/
    underwater_profile.py) computed lazily from a card's hourly_curves. This
    is the LIVE-in-GUI face of find_hangs/net_liq/seismo's chronic-float
    counterpart: seismo only flags a side below -10% deposit, this reports
    the shallow-but-persistent state a grid sits in almost all the time.
    Returns null-profile (available=false) for cards with no usable curves
    (vacuumed non-finalists, older-era docs, mt5/verify entries)."""
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            doc = catalog.get_document(run_id)
        finally:
            catalog.close()
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 404)
    test_runs = doc.get("test_runs") or []
    entry = next((t for t in reversed(test_runs) if t.get("hourly_curves")), None)
    if entry is None:
        return jsonify({"available": False,
                        "reason": "у прогона нет hourly_curves "
                                  "(выпотрошенная карточка / старый формат / mt5-запись)"})
    deposit = float(entry.get("deposit") or doc.get("deposit") or CHART_REFERENCE_DEPOSIT)
    prof = underwater_profile.profile_curves(
        entry["hourly_curves"], deposit, run_id=run_id)
    if prof is None:
        return jsonify({"available": False,
                        "reason": "hourly_curves без пригодных floating-кривых"})
    return jsonify({"available": True, "profile": prof.as_dict()})


def _config_from_doc(doc: dict) -> SupervisorConfig:
    """Same tolerant per-field reconstruction as SupervisorConfig.
    load_best()/scripts/verify_catalog_run.py use - only fields actually
    present in doc["config"] are overwritten, everything else stays at
    the EA-matching dataclass default. NOT guaranteed lossless (doc
    ["config"] is only the TUNABLE_FIELDS projection - see P4's own
    documented limitation in scripts/export_nevod_config.py), but the
    same limitation every other caller of this pattern already accepts."""
    cfg = SupervisorConfig(symbol=doc.get("symbol", "EURUSD"), timeframe="H1")
    stored = doc.get("config", {})
    cfg.use_probe = stored.get("use_probe", False)
    # vol_ratio_min/max (task #62/#96 follow-up, 2026-07-18): same
    # explicit-not-TUNABLE_FIELDS treatment as use_probe above - these are
    # NOT in TUNABLE_FIELDS (confirmed: not a searchable optimizer
    # dimension), so the loop below silently drops them, permanently
    # forcing setka_incompatibility_reasons() to see the dataclass default
    # (0.5, 3.0 - always "incompatible") regardless of what a static-mode
    # card actually stored. Falls back to those same defaults when absent,
    # matching store.py's identical fallback for pre-this-field docs.
    cfg.vol_ratio_min = stored.get("vol_ratio_min", 0.5)
    cfg.vol_ratio_max = stored.get("vol_ratio_max", 3.0)
    for field in TUNABLE_FIELDS:
        if field in stored:
            setattr(cfg, field, stored[field])
    return cfg


@app.get("/api/catalog/<name>/card/<run_id>/compat")
def catalog_card_compat(name, run_id):
    """Real Setka-.set export compatibility check (2026-07-12, GUI request)
    - search_space.py::setka_incompatibility_reasons() does the actual
    work; empty `reasons` means the export/set route below will succeed."""
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            doc = catalog.get_document(run_id)
        finally:
            catalog.close()
        cfg = _config_from_doc(doc)
        reasons = setka_incompatibility_reasons(cfg)
        return jsonify({"compatible": not reasons, "reasons": reasons})
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 404)


@app.get("/api/catalog/<name>/card/<run_id>/export/set")
def catalog_card_export_set(name, run_id):
    """Native Setka .set file download (P3, set_converter.py::
    export_to_set()) - refuses (409, not a silent partial export) when
    setka_incompatibility_reasons() finds a real gap, same check the GUI's
    "Экспорт в Setka" button greys out on - enforced server-side too, a
    disabled button is a UX hint, not a security boundary."""
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            doc = catalog.get_document(run_id)
        finally:
            catalog.close()
        cfg = _config_from_doc(doc)
        reasons = setka_incompatibility_reasons(cfg)
        if reasons:
            return jsonify({"error": "несовместимо с Setka", "reasons": reasons}), 409
        text = export_to_set(cfg)
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 404)
    return Response(text, mimetype="text/plain", headers={
        "Content-Disposition": f'attachment; filename="{run_id}.set"',
    })


@app.get("/api/catalog/<name>/card/<run_id>/export/nevod")
def catalog_card_export_nevod(name, run_id):
    """Nevod-format config download (P4, scripts/export_nevod_config.py's
    own logic inlined - a plain dict, not worth importing a CLI script
    for). Documented limitation (same script's own docstring): doc
    ["config"] is the TUNABLE_FIELDS projection, not a full SupervisorConfig
    dump - symbol/timeframe/bars/adx_period/etc are not included."""
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            doc = catalog.get_document(run_id)
        finally:
            catalog.close()
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 404)
    payload = {"symbol": doc.get("symbol"), **doc.get("config", {})}
    return Response(
        json.dumps(payload, indent=2, ensure_ascii=False),
        mimetype="application/json",
        headers={"Content-Disposition": f'attachment; filename="{run_id}_nevod.json"'},
    )


@app.get("/api/catalog/<name>/card/<run_id>/report.html")
def catalog_card_report_html(name, run_id):
    """Standalone, self-contained HTML view of one card (2026-07-12, GUI
    request "открыть как html в новой вкладке") - metrics table + config
    dump + a REAL live balance/equity chart (reuses chart.js and the
    already-built /curve endpoint via an inline fetch, not a server-side
    re-render) so this page needs nothing but a browser to open. This is
    deliberately NOT E1's full reporting/builder.py::build_html() - that
    one expects rich data (mt5_verification, ledger fields, LegReport
    objects with real cycle OBJECTS, not the persisted JSON dicts a
    catalog card actually carries) that's simply absent for the vast
    majority of cards - forcing it here would mean a page full of "нет
    данных" placeholders instead of an honest, simpler real one."""
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            doc = catalog.get_document(run_id)
        finally:
            catalog.close()
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 404)

    test_runs = doc.get("test_runs") or []
    # ALL engines' latest entry, not just the overall-latest test_run - a
    # verify_mt5 pass appends a NEW engine="mt5" entry, which used to
    # silently hide the engine="python" one from this exact view (found
    # 2026-07-12 while wiring the MT5 verification window: this endpoint
    # would have shown the just-added MT5 result and made the Python one
    # that motivated running the verification in the first place disappear).
    latest_by_engine: dict = {}
    for tr in test_runs:
        latest_by_engine[tr.get("engine", "?")] = tr
    period = next(iter(latest_by_engine.values()), {}).get("period") or [None, None]

    def _metric_rows(tr: dict) -> str:
        return "".join(
            f"<tr><td>{_html_escape(k)}</td><td class='num'>{_html_escape(v)}</td></tr>"
            for k, v in tr.items()
            if k not in ("period", "cycles", "hourly_curves") and not isinstance(v, (dict, list))
        )

    sections = "".join(
        f"<h3>engine={_html_escape(engine)} · {_html_escape((tr.get('period') or ['', ''])[0])} → "
        f"{_html_escape((tr.get('period') or ['', ''])[1])}</h3>"
        f"<table><tbody>{_metric_rows(tr)}</tbody></table>"
        for engine, tr in latest_by_engine.items()
    )

    compare_html = ""
    if "python" in latest_by_engine and "mt5" in latest_by_engine:
        py, mt5 = latest_by_engine["python"], latest_by_engine["mt5"]
        common_numeric = sorted(
            k for k in (set(py) & set(mt5))
            if isinstance(py.get(k), (int, float)) and isinstance(mt5.get(k), (int, float))
        )
        rows = ""
        for k in common_numeric:
            pv, mv = py[k], mt5[k]
            gap = (mv - pv) / abs(pv) * 100 if pv else None
            gap_txt = f"{gap:+.2f}%" if gap is not None else "—"
            rows += (f"<tr><td>{_html_escape(k)}</td><td class='num'>{_html_escape(pv)}</td>"
                      f"<td class='num'>{_html_escape(mv)}</td><td class='num'>{gap_txt}</td></tr>")
        compare_html = ("<h2>Сверка Nevod (python) vs Setka (MT5)</h2>"
                         "<table><thead><tr><th>метрика</th><th>Nevod</th><th>Setka MT5</th>"
                         f"<th>расхождение</th></tr></thead><tbody>{rows}</tbody></table>")

    # Real Setka names/order (2026-07-12, GUI request: "в отчете приведи
    # названия параметров к setka-формату") - same param_catalog() rows
    # the GUI's own picker and card drawer use, so this stays in sync with
    # them by construction rather than a third independent ordering.
    cfg = doc.get("config") or {}
    try:
        param_rows = param_catalog(doc.get("symbol") or "EURUSD")
        config_rows = "".join(
            f"<tr><td>{_html_escape(r['setka_name'] or r['field'])}</td>"
            f"<td class='num'>{_html_escape(cfg[r['field']])}</td></tr>"
            for r in param_rows if r["field"] in cfg
        )
    except Exception:  # noqa: BLE001 - fall back rather than break the whole report
        config_rows = "".join(
            f"<tr><td>{_html_escape(k)}</td><td class='num'>{_html_escape(v)}</td></tr>"
            for k, v in cfg.items()
        )
    html_doc = f"""<!doctype html><html><head><meta charset="utf-8">
<title>Отчёт {run_id}</title>
<style>
  body{{font-family:"Segoe UI",sans-serif;background:#E4E4E4;color:#1A1A1A;margin:0;padding:18px;}}
  h1{{font-size:16px;}} h2{{font-size:13px;margin-top:22px;}} h3{{font-size:12px;color:#63666A;margin-bottom:4px;}}
  .muted{{color:#63666A;font-size:12px;}}
  table{{border-collapse:collapse;font-size:12px;margin-bottom:14px;width:100%;max-width:680px;}}
  th,td{{padding:5px 9px;border-bottom:1px solid #C6C6C6;text-align:left;}}
  thead th{{background:#EFEFEF;}}
  td.num{{font-family:Consolas,monospace;text-align:right;}}
  #chartBox{{width:100%;max-width:800px;height:260px;background:#fff;border:1px solid #9A9A9A;padding:8px;margin-bottom:18px;}}
  .chart-toolbar{{align-items:center;gap:12px;font-size:11px;}}
  .chart-canvas-wrap{{flex:1;min-height:120px;position:relative;}}
  .chart-canvas-wrap canvas{{width:100%;height:100%;display:block;}}
  .check{{display:flex;align-items:center;gap:6px;}}
</style></head>
<body>
<h1>Отчёт · {_html_escape(run_id)}</h1>
<div class="muted">{_html_escape(doc.get('symbol'))} · {_html_escape(period[0])} → {_html_escape(period[1])} · каталог {_html_escape(name)}</div>
{compare_html}
<h2>Метрики по движкам</h2>
{sections or '<div class="muted">нет test_runs</div>'}
<h2>Баланс</h2>
<div id="chartBox"></div>
<h2>Конфигурация (TUNABLE_FIELDS)</h2>
<table><tbody>{config_rows or '<tr><td colspan="2" class="muted">пусто</td></tr>'}</tbody></table>
<script src="/chart.js"></script>
<script>
  fetch('/api/catalog/{name}/card/{run_id}/curve?kind=balance')
    .then(r => r.json())
    .then(function(curve){{
      if (curve.points) NevodChart.mount(document.getElementById('chartBox'), curve.points, {{title:'Баланс', color:'#0A66C2'}});
      else document.getElementById('chartBox').innerHTML = '<div class="muted">' + (curve.error || 'нет данных') + '</div>';
    }});
</script>
</body></html>"""
    return Response(html_doc, mimetype="text/html")


def _html_escape(v) -> str:
    return html_module.escape(str(v))


@app.post("/api/catalog/<name>/query")
def catalog_query(name):
    """O1/O2/O3: multi-request overlap-matched query with picked columns/
    sort, gap rows rendered as status="not_tested" by query_catalog() itself."""
    body = request.get_json(silent=True) or {}
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            rows = query_catalog(
                catalog,
                body.get("requests", []),
                columns=body.get("columns"),
                sort_by=body.get("sort_by"),
                descending=bool(body.get("descending", False)),
            )
        finally:
            catalog.close()
        return jsonify(_clean(rows))
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.post("/api/catalog/<name>/gap_to_ticket")
def catalog_gap_to_ticket(name):
    """O3: turn one "not_tested" query row into real queued tickets
    (fetch_ticks + campaign) - not_tested_row_to_ticket() builds the ticket
    kwargs, this route is the only place that actually calls QueueStore.add()."""
    body = request.get_json(silent=True) or {}
    try:
        path = _catalog_path(name)
        ticket_kwargs_list = not_tested_row_to_ticket(
            body["row"], catalog_dir=path,
            n_trials=int(body.get("n_trials", 30)),
            priority=int(body.get("priority", 0)),
        )
        q = _queue()
        created = [q.add(**kw) for kw in ticket_kwargs_list]
        return jsonify([_ticket_dict(t) for t in created])
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.get("/api/catalog/<name>/stale")
def catalog_stale(name):
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            days = int(request.args.get("days", 90))
            stale = find_stale_run_ids(catalog, stale_after_days=days)
        finally:
            catalog.close()
        return jsonify(_clean(stale))
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.get("/api/catalog/<name>/stats")
def catalog_stats(name):
    """Informer-window summary (2026-07-12, GUI request): counts a
    dashboard can show without a per-card doc scan (a 2500-card catalog
    reading every JSON file would be seconds-slow for a lightweight,
    frequently-refreshed panel) - everything here is either a fast
    `all_runs()` DataFrame count or a single indexed SQL aggregate.

    "Red ocean" (ROADMAP.md M4: stopped-out/blown-deposit cards) has NO
    dedicated SQL column - `test_runs.stopped_out` only exists inside the
    per-card JSON doc, not the summary table. `red_ocean_approx` uses
    recovery_factor<=0 as a cheap SQL-indexable proxy instead - flagged as
    an approximation, not silently presented as the real M4 definition.

    Piggy-bank-mode/unlimited-balance completion counts (2026-07-12): now
    REAL, via standard_format.py's per-run_id SQL aggregate over
    test_runs.deposit/ledger_sweep - "incomplete" means "has a catalog
    card but is missing that specific standard pass" (M1's draft 3-run
    format, ROADMAP.md §M, still WIP - counts reflect the current draft,
    not a settled spec)."""
    try:
        path = _catalog_path(name)
        catalog = RunCatalog(path)
        try:
            all_df = catalog.all_runs()
            total_cards = len(all_df)
            stale_30d = len(find_stale_run_ids(catalog, stale_after_days=30))
            red_ocean_df = catalog.query(
                "SELECT COUNT(DISTINCT run_id) AS n FROM test_runs WHERE recovery_factor <= 0"
            )
            red_ocean = int(red_ocean_df["n"].iloc[0]) if len(red_ocean_df) else 0

            flags = standard_flags(catalog)
            catalog_ids = set(all_df.loc[all_df.get("visibility", "catalog").fillna("catalog") == "catalog", "run_id"])
            flags = flags[flags["run_id"].isin(catalog_ids)]
            piggy_incomplete = int((flags["has_piggy_bank"] == 0).sum()) + (len(catalog_ids) - len(flags))
            unlimited_incomplete = int((flags["has_infinite_balance"] == 0).sum()) + (len(catalog_ids) - len(flags))
        finally:
            catalog.close()
    except Exception as exc:  # noqa: BLE001
        return _err(exc)
    return jsonify({
        "total_cards": total_cards,
        "stale_over_30d": stale_30d,
        "red_ocean_approx": red_ocean,
        "piggy_bank_incomplete": piggy_incomplete,
        "unlimited_balance_incomplete": unlimited_incomplete,
        "note": "«копилка»/«безлимитный депозит»: карточек в картотеке без соответствующего "
                "прохода (ROADMAP.md §M1, черновой формат)",
    })


# ------------------------------------------------------------ hypotheses --

@app.get("/api/catalog/<name>/hypotheses")
def list_hypotheses(name):
    try:
        path = _catalog_path(name)
        reg = HypothesisRegistry(path)
        try:
            df = reg.all_hypotheses()
        finally:
            reg.close()
        return jsonify(_records(df))
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.post("/api/catalog/<name>/hypotheses")
def create_hypothesis(name):
    body = request.get_json(silent=True) or {}
    try:
        path = _catalog_path(name)
        reg = HypothesisRegistry(path)
        try:
            hid = reg.create_hypothesis(body["title"], body.get("description", ""))
        finally:
            reg.close()
        return jsonify({"hypothesis_id": hid})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.get("/api/catalog/<name>/hypotheses/<hid>")
def get_hypothesis(name, hid):
    try:
        path = _catalog_path(name)
        reg = HypothesisRegistry(path)
        try:
            doc = reg.get_document(hid)
        finally:
            reg.close()
        return jsonify(_clean(doc))
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 404)


@app.post("/api/catalog/<name>/hypotheses/<hid>/close")
def close_hypothesis(name, hid):
    body = request.get_json(silent=True) or {}
    try:
        path = _catalog_path(name)
        reg = HypothesisRegistry(path)
        try:
            reg.close_hypothesis(hid, body.get("verdict", ""))
        finally:
            reg.close()
        return jsonify({"ok": True})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


# -------------------------------------------------------------- scenarios --

@app.get("/api/catalog/<name>/scenarios")
def list_scenarios(name):
    try:
        path = _catalog_path(name)
        reg = ScenarioRegistry(path)
        try:
            df = reg.all_scenarios()
        finally:
            reg.close()
        return jsonify(_records(df))
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.post("/api/catalog/<name>/scenarios")
def create_scenario(name):
    body = request.get_json(silent=True) or {}
    try:
        path = _catalog_path(name)
        reg = ScenarioRegistry(path)
        try:
            sid = reg.create_scenario(**body)
        finally:
            reg.close()
        return jsonify({"scenario_id": sid})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.get("/api/catalog/<name>/scenarios/<sid>")
def get_scenario(name, sid):
    try:
        path = _catalog_path(name)
        reg = ScenarioRegistry(path)
        try:
            doc = reg.get_document(sid)
        finally:
            reg.close()
        return jsonify(_clean(doc))
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 404)


@app.post("/api/catalog/<name>/scenarios/<sid>/launch")
def launch_scenario(name, sid):
    """Queues a scenario as a real "campaign" ticket. NOTE (documented
    limitation, not silently dropped): the manager's campaign ticket type
    only exposes a coarse full_recipe on/off toggle (manager/task_types.py
    _campaign()), not scenario.py's full per-field `recipe` dict (V-section
    realism knobs) - a scenario with a non-default recipe launches with the
    project's standard full recipe via the queue, not its exact recorded
    settings. scenario_to_optimize_kwargs() (the exact-recipe path) is only
    reachable via a direct in-process optimize() call today, not the queue -
    left for a follow-up once the queue's ticket shape grows recipe fields."""
    body = request.get_json(silent=True) or {}
    try:
        path = _catalog_path(name)
        reg = ScenarioRegistry(path)
        try:
            doc = reg.get_document(sid)
        finally:
            reg.close()
        kwargs = scenario_to_optimize_kwargs(doc, catalog_dir=path)
        q = _queue()
        ticket = q.add(
            type="campaign",
            args={
                "symbol": kwargs.get("symbol", doc["symbol"]),
                "date_from": str(kwargs.get("date_from", doc["date_from"])),
                "date_to": str(kwargs.get("date_to", doc["date_to"])),
                "n_trials": kwargs.get("n_trials", doc.get("n_trials", 30)),
                "catalog_dir": path,
                "full_recipe": True,
            },
            priority=int(body.get("priority", 0)),
            note=f"scenario:{sid}",
        )
        return jsonify(_ticket_dict(ticket))
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


# ---------------------------------------------------------------- baskets --

def _basket_id_alias(doc: dict) -> dict:
    """GET routes below serialize BasketRegistry's raw document, whose id
    field is "basket_id" (see catalog/baskets.py's schema docstring) - but
    create_basket() below already responds with {"id": ...} for the newly
    created basket, and the GUI (app.js) reads `.id` uniformly everywhere
    it handles a basket. Mirrors "basket_id" as "id" too (keeps
    "basket_id" itself - test_catalog_baskets.py asserts on it directly at
    the registry level) so both GET routes and the POST response agree on
    one key the frontend can rely on without a special case."""
    if "basket_id" in doc and "id" not in doc:
        doc = dict(doc)
        doc["id"] = doc["basket_id"]
    return doc


@app.get("/api/catalog/<name>/baskets")
def list_baskets(name):
    try:
        path = _catalog_path(name)
        reg = BasketRegistry(path)
        try:
            baskets = reg.list_baskets()
        finally:
            reg.close()
        return jsonify({"baskets": [_basket_id_alias(b) for b in _clean(baskets)]})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.post("/api/catalog/<name>/baskets")
def create_basket(name):
    body = request.get_json(silent=True) or {}
    try:
        path = _catalog_path(name)
        reg = BasketRegistry(path)
        try:
            bid = reg.create_basket(body["basket_name"], body.get("run_ids", []))
        finally:
            reg.close()
        return jsonify({"id": bid})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.get("/api/catalog/<name>/baskets/<basket_id>")
def get_basket(name, basket_id):
    try:
        path = _catalog_path(name)
        reg = BasketRegistry(path)
        try:
            doc = reg.get_basket(basket_id)
        finally:
            reg.close()
        if doc is None:
            return jsonify({"error": f"unknown basket_id {basket_id!r}"}), 404
        return jsonify(_basket_id_alias(_clean(doc)))
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 404)


@app.delete("/api/catalog/<name>/baskets/<basket_id>")
def delete_basket(name, basket_id):
    try:
        path = _catalog_path(name)
        reg = BasketRegistry(path)
        try:
            reg.delete_basket(basket_id)
        finally:
            reg.close()
        return jsonify({"ok": True})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.post("/api/catalog/<name>/baskets/<basket_id>/analyze")
def analyze_basket(name, basket_id):
    """Enqueues a "basket_analyze" ticket via the SAME queue mechanism
    /api/queue POST uses internally (_queue().add() - see queue_add() and
    launch_scenario() above for the same reuse pattern), rather than
    duplicating ticket-creation logic here."""
    body = request.get_json(silent=True) or {}
    try:
        path = _catalog_path(name)
        reg = BasketRegistry(path)
        try:
            if reg.get_basket(basket_id) is None:
                raise KeyError(f"unknown basket_id {basket_id!r}")
        finally:
            reg.close()
        ticket = _queue().add(
            type="basket_analyze",
            args={"catalog_dir": path, "basket_id": basket_id},
            priority=int(body.get("priority", 0)),
            note=f"basket_analyze:{basket_id}",
        )
        return jsonify({"ticket_id": ticket.id})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.post("/api/catalog/<name>/baskets/<basket_id>/reopt")
def reopt_basket(name, basket_id):
    """Enqueues a "basket_reopt" ticket - same queue-reuse pattern as
    analyze_basket() above. leg_run_id: null lets manager/task_types.py's
    _basket_reopt()/scripts/basket_reopt.py auto-detect the black sheep via
    basket_leave_one_out()."""
    body = request.get_json(silent=True) or {}
    try:
        path = _catalog_path(name)
        reg = BasketRegistry(path)
        try:
            if reg.get_basket(basket_id) is None:
                raise KeyError(f"unknown basket_id {basket_id!r}")
        finally:
            reg.close()
        ticket = _queue().add(
            type="basket_reopt",
            args={
                "catalog_dir": path, "basket_id": basket_id,
                "leg_run_id": body.get("leg_run_id"),
                "n_trials": int(body.get("n_trials", 30)),
            },
            priority=int(body.get("priority", 0)),
            note=f"basket_reopt:{basket_id}",
        )
        return jsonify({"ticket_id": ticket.id})
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


# ------------------------------------------------------------------ queue --

@app.get("/api/queue")
def queue_status():
    return jsonify(_clean(_queue().status()))


@app.get("/api/queue/list")
def queue_list():
    states_param = request.args.get("states")
    states = tuple(states_param.split(",")) if states_param else None
    tickets = _queue().list(states=states)
    return jsonify([_ticket_dict(t) for t in tickets])


def _pick_campaign_ticket(ticket_id: str | None = None):
    """The campaign to monitor. With ticket_id: that exact campaign (or None if
    not found). Without: a RUNNING campaign if any, else the most recently
    started campaign ticket (so a just-finished run still shows its results)."""
    camp = [t for t in _queue().list() if getattr(t, "type", None) == "campaign"]
    if not camp:
        return None
    if ticket_id:
        return next((t for t in camp if getattr(t, "id", None) == ticket_id), None)
    running = [t for t in camp if getattr(t, "state", None) == "running"]
    pool = running or camp
    return max(pool, key=lambda t: getattr(t, "started_at", 0) or 0)


@app.get("/api/monitor/campaigns")
def monitor_campaigns():
    """Campaign tickets for the monitor's campaign selector (newest first)."""
    out = []
    for t in _queue().list():
        if getattr(t, "type", None) != "campaign":
            continue
        a = getattr(t, "args", {}) or {}
        out.append({"id": getattr(t, "id", None), "state": getattr(t, "state", None),
                    "symbol": a.get("symbol"), "n_trials": a.get("n_trials"),
                    "started_at": getattr(t, "started_at", None)})
    out.sort(key=lambda r: r.get("started_at") or 0, reverse=True)
    return jsonify(_clean(out))


@app.get("/api/monitor/slow")
def monitor_slow():
    """Live progress of the newest fast->slow (slow_verify) ticket (user,
    2026-07-27: «не понятно как отслеживать его работу» - the slow engine had
    no tracking beyond the launch line). State comes from the manager queue;
    per-candidate progress is parsed from the ticket's own _queue/<id>.log
    tail (slow_verify.py prints one ': OK [' / ': ОШИБКА' line per job and a
    '<N> кандидат(ов)' header) - no extra IPC, no catalog reads.
    ?catalog=<rel_dir> pins the lookup to the monitored campaign's catalog;
    without it the newest slow_verify ticket overall is shown."""
    want_cat = request.args.get("catalog") or None
    tickets = [t for t in _queue().list() if getattr(t, "type", None) == "slow_verify"]
    if want_cat:
        tickets = [t for t in tickets
                   if (getattr(t, "args", {}) or {}).get("catalog_dir") == want_cat]
    if not tickets:
        return jsonify({"ticket_id": None})
    def _recency(t):
        return getattr(t, "started_at", None) or getattr(t, "created_at", None) or 0
    t = max(tickets, key=_recency)
    args = getattr(t, "args", {}) or {}
    out = {"ticket_id": getattr(t, "id", None), "state": getattr(t, "state", None),
           "catalog_dir": args.get("catalog_dir"),
           "started_at": getattr(t, "started_at", None),
           "finished_at": getattr(t, "finished_at", None),
           "n_total": None, "n_ok": 0, "n_fail": 0, "last_line": None}
    log_path = os.path.join(DEFAULT_QUEUE_DIR, f"{getattr(t, 'id', '')}.log")
    try:
        with open(log_path, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            f.seek(max(0, size - 65536))
            text = f.read().decode("utf-8", "replace")
        m_total = None
        for m_total in re.finditer(r"(\d+)\s+кандидат", text):
            pass  # keep the LAST match - a requeued ticket logs a fresh header
        if m_total:
            out["n_total"] = int(m_total.group(1))
        out["n_ok"] = text.count(": OK [")
        out["n_fail"] = text.count(": ОШИБКА")
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if lines:
            out["last_line"] = lines[-1][-160:]
    except OSError:
        pass  # log not written yet (queued ticket) - state alone is still useful
    return jsonify(_clean(out))


_CAMPAIGN_PROGRESS_CACHE: dict = {}  # cat_dir -> (monotonic_ts, result)
_CAMPAIGN_PROGRESS_TTL = 15.0


def _campaign_progress(cat_dir: str) -> dict:
    """n_done / n_running / best-so-far from the campaign's optuna journal
    (cross-process readable while the run is live). All best-effort: a
    just-launched campaign may not have written the journal yet.

    TTL-cached (2026-07-28): the browser polls every 5s and every poll used
    to re-open + fully replay the journal - besides the CPU, the reads
    collided with the live campaign's appends on Windows (a transient
    PermissionError killed the optimizer's remote-feeder thread at 03:40).
    Reading every 15s instead of 5s cuts the collision window to a third
    and the monitor stays fresh enough."""
    import time as _time
    hit = _CAMPAIGN_PROGRESS_CACHE.get(cat_dir)
    if hit and _time.monotonic() - hit[0] < _CAMPAIGN_PROGRESS_TTL:
        return hit[1]
    out = {"n_done": None, "n_running": None, "best": None,
           "n_complete": None, "n_pruned": None, "n_failed": None}
    path = os.path.join(cat_dir, "optuna_journal.log")
    if not os.path.exists(path):
        return out
    try:
        import optuna
        from optuna.storages.journal import JournalFileBackend
        study = optuna.load_study(
            study_name="campaign",
            storage=optuna.storages.JournalStorage(JournalFileBackend(path)))
        trials = study.trials
        out["n_done"] = sum(1 for t in trials if t.state.is_finished())
        out["n_running"] = sum(1 for t in trials if t.state.name == "RUNNING")
        # state breakdown for the "отсеяно прунером / упало" display: PRUNED =
        # our pre-flight validate()+margin_check reject; FAIL = errored trial;
        # COMPLETE = ran to a real metric. (Model=4 is a sim mode, not a
        # combination filter - nothing to count there.)
        out["n_complete"] = sum(1 for t in trials if t.state.name == "COMPLETE")
        out["n_pruned"] = sum(1 for t in trials if t.state.name == "PRUNED")
        out["n_failed"] = sum(1 for t in trials if t.state.name == "FAIL")
        try:
            out["best"] = study.best_value
        except Exception:  # noqa: BLE001 - no completed trial yet
            out["best"] = None
    except Exception:  # noqa: BLE001 - journal locked/partial mid-write
        pass
    import time as _time
    _CAMPAIGN_PROGRESS_CACHE[cat_dir] = (_time.monotonic(), out)
    return out


# monitor trial columns actually present in the RunCatalog SQL (config
# geometry grid_step/take_profit/mult_stop is NULL under the buy/sell-split
# schema, so it is intentionally omitted from the live feed for now - the
# card JSON holds it if we ever enrich per-row).
# SQL 'recovery_factor' column is the EQUITY recovery factor (store.py
# _sql_summary_fields), 'equity_dd' is equity_max_drawdown, 'profit' is
# net_profit - map to the monitor's metric keys accordingly.
_MONITOR_SQL_COLS = {
    "profit": "net_profit", "recovery_factor": "equity_recovery_factor",
    "equity_dd": "equity_max_drawdown", "trades": "trades",
    "profit_factor": "profit_factor", "sharpe_ratio": "sharpe_ratio",
    "z_score": "z_score", "seismo_score": "seismo_score",
}

# run_id -> {grid_step, take_profit, mult_stop, stopped_out}. Config geometry is
# NULL in the SQL under the buy/sell-split schema, so it comes from the JSON
# card; a completed trial is immutable, so caching by run_id makes the 5s poll
# cheap (only brand-new run_ids hit disk). Bounded read budget per poll below.
_MONITOR_GEOM_CACHE: dict = {}


def _avg_cfg(cfg: dict, a: str, b: str):
    vals = [cfg[k] for k in (a, b) if isinstance(cfg.get(k), (int, float))]
    return round(sum(vals) / len(vals), 4) if vals else None


# balance-side / per-trade metrics that live ONLY in the JSON card, not the
# SQL registry (user 2026-07-27: whole columns of dashes in the monitor) -
# pulled in the same cached card read as the geometry, key names match the
# monitor's MONITOR_METRICS keys 1:1.
_MONITOR_CARD_METRICS = (
    "recovery_factor", "max_drawdown", "expected_payoff",
    "balance_ulcer_index", "equity_ulcer_index",
    "balance_martin_ratio", "equity_martin_ratio",
)


def _monitor_geometry(cat, run_id: str) -> dict:
    """Per-trial grid_step/take_profit/mult_stop (buy/sell averaged, like the
    optimizer's own summary) + stopped_out + the card-only metrics
    (_MONITOR_CARD_METRICS), from the run's JSON card. Cached."""
    if run_id in _MONITOR_GEOM_CACHE:
        return _MONITOR_GEOM_CACHE[run_id]
    geom: dict = {}
    try:
        doc = cat.get_document(run_id) or {}
        cfg = doc.get("config") or {}
        geom = {
            "grid_step": _avg_cfg(cfg, "grid_step_base_pips_buy", "grid_step_base_pips_sell"),
            "take_profit": _avg_cfg(cfg, "take_proffit_base_pips_buy", "take_proffit_base_pips_sell"),
            "mult_stop": _avg_cfg(cfg, "mult_stop_base_buy", "mult_stop_base_sell"),
        }
        tr = (doc.get("test_runs") or [{}])[-1]
        for k in _MONITOR_CARD_METRICS:
            v = tr.get(k)
            if isinstance(v, (int, float)):
                geom[k] = v
        # baskets vs ORDERS split (user 2026-07-28: «Сделок» counted cycles
        # and read as suspiciously few) - the order count is the sum of each
        # closed basket's level count; win/loss are basket-level (per-order
        # P&L does not exist in the cards). Same cached read, cheap sum.
        cycles = [c for c in (tr.get("cycles") or []) if c.get("closed")]
        if cycles:
            geom["orders_total"] = int(sum(int(c.get("levels") or 1) for c in cycles))
        w, l = tr.get("win_count"), tr.get("loss_count")
        if isinstance(w, (int, float)) and isinstance(l, (int, float)):
            geom["win_loss"] = f"{int(w)}/{int(l)}"
        so = (tr.get("stop_out") or {}).get("outcome") or {}
        if "stopped_out" in so:
            geom["stopped_out"] = so["stopped_out"]
    except Exception:  # noqa: BLE001 - card mid-write / schema drift
        geom = {}
    _MONITOR_GEOM_CACHE[run_id] = geom
    return geom


# run_id -> 'model' | 'validate' | 'fail' | 'other'. A pruned trial writes only
# a pruned_reason (no SQL metric columns) into its card; "worst-case margin ...
# exceeds ... safety fraction" == the deposit-sufficiency filter the user calls
# «Модель» (margin_check), anything else == cfg.validate() («прунер»). Immutable
# once written, so cache the classification.
_MONITOR_PRUNE_CLASS: dict = {}


def _classify_pruned(cat, run_id: str) -> str | None:
    if run_id in _MONITOR_PRUNE_CLASS:
        return _MONITOR_PRUNE_CLASS[run_id]
    kind = None
    try:
        tr = ((cat.get_document(run_id) or {}).get("test_runs") or [{}])[-1]
        reason = tr.get("pruned_reason")
        if reason:
            kind = "model" if "worst-case margin" in reason else "validate"
        elif tr.get("error"):
            kind = "fail"
    except Exception:  # noqa: BLE001
        kind = None
    _MONITOR_PRUNE_CLASS[run_id] = kind
    return kind


@app.get("/api/monitor/trial/<run_id>")
def monitor_trial(run_id):
    """Per-trial report payload (user 2026-07-27: double-click a monitor row
    -> equity curve + details). Rebuilds the hourly account curve from the
    card itself: balance = deposit + cumsum(closed cycles' profit by
    close_time), equity = balance + floating_close(long+short) on the card's
    own hourly grid; kopilka totals (withdrawn_profit / total_safe_wealth)
    ride along in metrics/stop_out. Curve is downsampled to <=1800 points
    server-side; scalar metrics only (the heavy arrays stay on disk)."""
    cat_rel = request.args.get("catalog") or ""
    cat_dir = os.path.join(REPO_ROOT, cat_rel)
    if not cat_rel or not os.path.isdir(cat_dir):
        return _err("нет каталога кампании (?catalog=...)", 404)
    try:
        cat = RunCatalog(cat_dir)
        doc = cat.get_document(run_id)
        if not doc:
            return _err(f"проба {run_id} не найдена в каталоге", 404)
        tr = (doc.get("test_runs") or [{}])[-1]
        cfg = doc.get("config") or {}
        metrics = {k: v for k, v in tr.items() if not isinstance(v, (list, dict))}
        curve = {"t": [], "balance": [], "equity": []}
        try:
            import numpy as _np
            hc = tr.get("hourly_curves") or {}
            long_c, short_c = hc.get("long") or {}, hc.get("short") or {}
            te = long_c.get("hour_epoch") or short_c.get("hour_epoch") or []
            if te:
                te = _np.asarray(te, dtype=_np.int64)
                def _fl(side):
                    v = _np.asarray(side.get("floating_close") or (), dtype=float)
                    return v if len(v) == len(te) else _np.zeros(len(te))
                deposit = float(tr.get("deposit") or 10000.0)
                bal = _np.full(len(te), deposit, dtype=float)
                cyc = [(c.get("close_time"), c.get("profit"))
                       for c in (tr.get("cycles") or [])
                       if c.get("closed") and c.get("close_time") and c.get("profit") is not None]
                if cyc:
                    ct = _np.array([_np.datetime64(t) for t, _ in cyc])
                    order = _np.argsort(ct)
                    ct_s = ct[order].astype("datetime64[s]").astype(_np.int64)
                    cp = _np.cumsum(_np.asarray([p for _, p in cyc], dtype=float)[order])
                    idx = _np.searchsorted(ct_s, te, side="right") - 1
                    bal = deposit + _np.where(idx >= 0, cp[_np.clip(idx, 0, len(cp) - 1)], 0.0)
                eq = bal + _fl(long_c) + _fl(short_c)
                # truncate-at-stop-out doctrine, visually too: past the breach
                # the hourly floats keep marking a basket that was liquidated -
                # a fantasy region the objective itself never sees
                so_t = ((tr.get("stop_out") or {}).get("time"))
                if so_t and (tr.get("stop_out") or {}).get("outcome", {}).get("stopped_out"):
                    cut = int(_np.searchsorted(te, _np.datetime64(so_t).astype("datetime64[s]").astype(_np.int64), side="right"))
                    if cut > 1:
                        te, bal, eq = te[:cut], bal[:cut], eq[:cut]
                step = max(1, len(te) // 1800)
                curve = {"t": te[::step].tolist(),
                         "balance": _np.round(bal[::step], 2).tolist(),
                         "equity": _np.round(eq[::step], 2).tolist()}
        except Exception:  # noqa: BLE001 - curve is best-effort, report survives without it
            pass
        so = tr.get("stop_out")
        return jsonify(_clean({
            "run_id": run_id, "symbol": doc.get("symbol"),
            "config": {k: v for k, v in cfg.items() if isinstance(v, (int, float, bool, str))},
            "metrics": metrics, "curve": curve,
            "stop_out": so if isinstance(so, dict) else None,
        }))
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.get("/api/monitor/current")
def monitor_current():
    """Live feed for the 'Тестер стратегий' monitor tab (2026-07-25, replaces
    the old MOCK_TRIALS). Reads the active/most-recent campaign's optuna
    journal (progress) + RunCatalog SQLite (per-trial metrics). Best-effort and
    non-fatal: an empty/just-started/absent campaign returns active:false with
    no trials rather than erroring."""
    try:
        limit = max(1, min(int(request.args.get("limit", 200)), 1000))
    except (TypeError, ValueError):
        limit = 200
    t = _pick_campaign_ticket(request.args.get("ticket"))
    if t is None:
        return jsonify({"active": False, "trials": []})
    args = getattr(t, "args", {}) or {}
    cat_rel = args.get("catalog_dir")
    cat_dir = os.path.join(REPO_ROOT, cat_rel) if cat_rel else None
    out = {
        "active": getattr(t, "state", None) == "running",
        "ticket_id": getattr(t, "id", None),
        "state": getattr(t, "state", None),
        "symbol": args.get("symbol"),
        "date_from": args.get("date_from"),
        "date_to": args.get("date_to"),
        "catalog_dir": cat_rel,   # for the fast->slow launch button
        "n_total": args.get("n_trials"),
        "started_at": getattr(t, "started_at", None),   # for client-side ETA
        "finished_at": getattr(t, "finished_at", None),
        "coverage": None,
        "trials": [],
    }
    if not cat_dir or not os.path.isdir(cat_dir):
        return jsonify(_clean(out))  # ticket exists but its catalog isn't on disk yet
    out.update(_campaign_progress(cat_dir))
    try:
        cat = RunCatalog(cat_dir)
        df = cat.all_test_runs()
        if df is not None and len(df):
            if "tested_at" in df.columns:
                df = df.sort_values("tested_at")
            if "run_id" in df.columns:
                df = df.drop_duplicates(subset=["run_id"], keep="last")
            if "tested_at" in df.columns:
                df = df.sort_values("tested_at", ascending=False)
            full = _records(df)  # full deduped set (sorted desc)
            # Модель/прунер split: rows with no metric (profit is None) are the
            # pruned/errored trials; classify each via its card's pruned_reason
            # (cached, bounded reads/poll so counts converge over a few polls).
            model = validate = 0
            budget = 200
            for rec in full:
                if rec.get("profit") is not None:
                    continue  # a real completed trial, not a prune
                rid = rec.get("run_id")
                if rid is None:
                    continue
                if rid in _MONITOR_PRUNE_CLASS:
                    k = _MONITOR_PRUNE_CLASS[rid]
                elif budget > 0:
                    budget -= 1
                    k = _classify_pruned(cat, rid)
                else:
                    k = None  # not classified this poll; picked up next poll
                if k == "model":
                    model += 1
                elif k == "validate":
                    validate += 1
            out["n_pruned_model"] = model
            out["n_pruned_validate"] = validate
            # table = real completed trials only (pruned/errored have no metric
            # and are represented by the split counts above, not empty rows).
            # NUMBERING (2026-07-27): "trial" is the run's chronological index
            # among ALL completed trials - computed BEFORE the display limit,
            # otherwise every number shifts each poll as new trials push old
            # ones past the cut and the # is useless for finding a row again
            # (it is now also printed on the heatmap tiles).
            completed = [r for r in full if r.get("profit") is not None]
            n = len(completed)
            recs = completed[:limit]
            rows = []
            new_reads = 0  # bound cold-poll card reads; cached run_ids are free
            for i, rec in enumerate(recs):
                rid = rec.get("run_id")
                row = {"trial": n - i, "run_id": rid, "status": "done"}  # newest = highest #
                for src, dst in _MONITOR_SQL_COLS.items():
                    if src in rec:
                        row[dst] = rec[src]
                if rid is not None and (rid in _MONITOR_GEOM_CACHE or new_reads < 120):
                    if rid not in _MONITOR_GEOM_CACHE:
                        new_reads += 1
                    row.update({k: v for k, v in _monitor_geometry(cat, rid).items() if v is not None})
                rows.append(row)
            out["trials"] = rows
            # Pareto front (#27): flag the non-dominated trials + count, from
            # the campaign's _pareto_front.json (written at MO campaign end).
            try:
                pf = os.path.join(cat_dir, "_pareto_front.json")
                if os.path.exists(pf):
                    with open(pf, encoding="utf-8") as f:
                        pids = set(json.load(f).get("run_ids") or [])
                    out["n_pareto"] = len(pids)
                    for r in rows:
                        if r.get("run_id") in pids:
                            r["is_pareto"] = True
            except Exception:  # noqa: BLE001
                pass
            # OOS/data coverage: one representative card's warnings (same
            # symbol/window across the campaign) - bad_data_percent = share of
            # the window with no real ticks. Cheap: one get_document.
            try:
                top_id = recs[0].get("run_id") if recs else None  # a completed trial carries warnings
                if top_id:
                    doc = cat.get_document(top_id) or {}
                    tr = (doc.get("test_runs") or [{}])[-1]
                    w = tr.get("warnings") or doc.get("warnings") or {}
                    if w:
                        out["coverage"] = {
                            "bad_data_percent": w.get("bad_data_percent"),
                            "gaps": len(w.get("gaps") or []),
                        }
            except Exception:  # noqa: BLE001
                pass
    except Exception as exc:  # noqa: BLE001 - registry mid-write / schema drift
        out["error"] = str(exc)
    return jsonify(_clean(out))


def _campaign_realism_extra(args: dict) -> list[str]:
    """Translate the GUI's "Реализм" tab piggy_bank/adx_gate booleans into
    raw CLI flags via task_types.py's documented "extra" escape hatch (see
    its module docstring) - avoids adding new declared fields to
    manager/task_types.py's _campaign() builder itself.

    piggy_bank -> optimize_supervisor_config_fast.py's --use-ledger-sweep
    (engine default OFF, so only emit when True). adx_gate ->
    optimize_supervisor_config_fast.py's --no-adx-gate (engine default is
    gate ON, i.e. use_adx_gate=True, so only emit the flag to turn it OFF).
    force_max_spread -> --force-max-spread ('всегда max spread' worst-case
    stress, engine default OFF, so only emit when True)."""
    extra = []
    if args.get("piggy_bank", True):
        extra.append("--use-ledger-sweep")
    if not args.get("adx_gate", True):
        extra.append("--no-adx-gate")
    if args.get("force_max_spread", False):
        extra.append("--force-max-spread")
    if args.get("skip_validate", False):
        extra.append("--skip-validate")  # disable the «прунер» (cfg.validate pre-filter)
    return extra


@app.post("/api/queue")
def queue_add():
    body = request.get_json(silent=True) or {}
    try:
        args = dict(body.get("args", {}))
        if body.get("type") == "campaign":
            piggy_bank = args.pop("piggy_bank", True)
            adx_gate = args.pop("adx_gate", True)
            force_max_spread = args.pop("force_max_spread", False)
            skip_validate = args.pop("skip_validate", False)
            # auto-distribute across both machines (#31, 2026-07-25): GUI
            # campaigns default to remote-on; optimize_fast's _remote_preflight
            # is the failsafe (falls back to local-only + loud warning if FARMNODE
            # is unreachable / stale / missing this symbol's cache).
            args.setdefault("remote", True)
            extra = _campaign_realism_extra({"piggy_bank": piggy_bank, "adx_gate": adx_gate,
                                             "force_max_spread": force_max_spread,
                                             "skip_validate": skip_validate})
            if extra:
                args["extra"] = list(args.get("extra") or []) + extra
        ticket = _queue().add(
            type=body["type"],
            args=args,
            priority=int(body.get("priority", 0)),
            machines=body.get("machines"),
            preemptible=bool(body.get("preemptible", True)),
            note=body.get("note", ""),
        )
        return jsonify(_ticket_dict(ticket))
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


@app.get("/api/queue/<ticket_id>")
def queue_get(ticket_id):
    try:
        return jsonify(_ticket_dict(_queue().get(ticket_id)))
    except Exception as exc:  # noqa: BLE001
        return _err(exc, 404)


@app.post("/api/queue/<ticket_id>/<action>")
def queue_action(ticket_id, action):
    fn = {
        "cancel": lambda q: q.cancel(ticket_id),
        "pause": lambda q: q.pause(ticket_id),
        "resume": lambda q: q.resume(ticket_id),
        "requeue": lambda q: q.requeue_failed(ticket_id),
    }.get(action)
    if fn is None:
        return _err(ValueError(f"unknown queue action {action!r}"))
    try:
        return jsonify(_ticket_dict(fn(_queue())))
    except Exception as exc:  # noqa: BLE001
        return _err(exc)


# ------------------------------------------------------------------ notes --

@app.get("/api/notes")
def notes_list():
    return jsonify(_clean(notes_lib.list_notes()))


@app.get("/api/notes/<run_id>")
def notes_get(run_id):
    note = notes_lib.get_note(run_id)
    if note is None:
        return jsonify(None), 404
    return jsonify(_clean(note))


@app.post("/api/notes/<run_id>")
def notes_add(run_id):
    body = request.get_json(silent=True) or {}
    return jsonify(_clean(notes_lib.add_note(run_id, body.get("text", ""))))


@app.delete("/api/notes/<run_id>")
def notes_delete(run_id):
    return jsonify({"deleted": notes_lib.delete_note(run_id)})


# ------------------------------------------------------------------- main --

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    # Clear tick-manager 'updating' flags orphaned by a previous process the
    # update/decoy threads were killed with - they'd otherwise show a fake
    # "качается" with no live download behind it, and Stop couldn't help
    # (2026-07-25 incident: 4 pairs stuck 'updating' across server restarts).
    try:
        from python_bridge import tick_manager
        _reset = tick_manager.reconcile_orphans()
        if _reset:
            print(f"[gui] reconciled {len(_reset)} orphaned tickman 'updating' flag(s): {_reset}", flush=True)
        # queued-but-never-finished terminal tasks survive a server restart
        # (2026-07-26: two restarts in one day silently dropped the whole
        # queue - "менеджер так ни одну задачу и не выполнил")
        _restored = tick_manager.restore_queue()
        if _restored:
            print(f"[gui] restored {_restored} journaled tickman task(s) into the queue", flush=True)
    except Exception as _e:  # noqa: BLE001
        print(f"[gui] tickman orphan reconcile skipped: {_e!r}", flush=True)
    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == "__main__":
    main()
