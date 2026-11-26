# -*- coding: utf-8 -*-
"""T38 (capital floor) + T41 (trendiness screening): launch gates on the
manager's ticket-acceptance path.

WHY HERE AND NOWHERE ELSE. `python -m python_bridge.manager add campaign`
is the single door every launch path walks through - the GUI, the
walk-forward driver (scripts/walk_forward.py::_enqueue_campaign), the leg
pipeline and hand launches all end up at that one CLI. A gate placed in
walk_forward.py would miss the GUI; a gate in the daemon would fire after
the ticket already exists. The T38 report's own design sketch names this
insertion point ("приёмка тикета менеджером - один вход для всех путей
запуска").

WHAT THE TWO GATES REFUSE.
  T38 floor  - a campaign whose deposit sits below the estimated capital
               floor of its symbol. Motivating failure: gold ran a full
               day at a $10k deposit while its floor estimate was $312k -
               a knowingly kamikaze regime, a day of farm time for
               nothing.
  T41 screen - a campaign on a symbol with no fresh trendiness verdict.
               The screen itself (scripts/leg_pipeline.py::stage_screen,
               threshold BASELINE_RUN 5.10 x 1.3) predicted gold's
               failure from H1 prices alone, in seconds, BEFORE the farm
               time was spent. It is imported here, never re-implemented:
               two copies of a threshold is two thresholds.

DEFAULT IS WARN-ONLY. Five walk-forward drivers enqueue campaign tickets
through this path every few minutes; a gate that wrongly refuses stops
the lab dead. So both gates only LOG unless NEVOD_GATES=enforce is set in
the environment. The operator flips enforcement after watching the
warnings, not the code.

FAIL OPEN vs FAIL CLOSED (the distinction is logged, not blurred):
  * the gate's OWN error (unreadable curve, broken import, bad JSON) ->
    kind "error", ok=True: a broken gate must never block real work;
  * "no data to judge" (no curves, no card, no screening verdict) ->
    kind "no_data", ok=False: that is precisely the case the explicit
    acknowledgement flags exist for. An unknown symbol is not a safe
    symbol - the T15 lesson that "no data" must never look like "no
    drawdown".

The decision layer below (floor_gate / screen_gate / decide) is PURE -
plain data in, verdicts out - so it is unit-testable against hand-written
inputs without a catalog, a queue or a farm. The impure collectors
(estimate_floor, load_verdict, screen_symbol) are separate and are always
called through _safe(), which converts any exception into a fail-open
"error" verdict.
"""

from __future__ import annotations

import glob
import json
import os
import sys
import time
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CATALOG_ROOT = os.path.join(ROOT, "run_catalog")

#: T41 verdict store. No store existed before (stage_screen printed its
#: result and forgot it), so this is the one the gate reads and writes;
#: plain JSON, one object per symbol, readable and fixable by hand like
#: the ticket queue next to it.
SCREEN_STORE = os.path.join(CATALOG_ROOT, "_screening", "verdicts.json")

ENV_MODE = "NEVOD_GATES"                     # "enforce" = refuse for real
ENV_SCREEN_AGE = "NEVOD_SCREEN_MAX_AGE_DAYS"
DEFAULT_SCREEN_MAX_AGE_DAYS = 30.0

#: project default pinned by the operator 2026-08-11 (see
#: scripts/capital_floor.py's docstring: equity at the worst hour sits
#: exactly on the 50% stop-out line).
RESERVE_RULE = "so50"

#: optimize_supervisor_config_fast.py's own --deposit default: a campaign
#: ticket without a "deposit" key runs at this, so the gate judges it at
#: this and says so.
DEFAULT_DEPOSIT = 10_000.0
#: what task_types._campaign passes for "unlimited_deposit" tickets.
UNLIMITED_DEPOSIT = 1_000_000_000.0

DAY = 86400.0

# verdict kinds
OK = "ok"            # gate has no objection
ACK = "ack"          # objection waived by an explicit flag with a reason
REFUSE = "refuse"    # judged and rejected
NO_DATA = "no_data"  # nothing to judge with -> fail closed (ack required)
ERROR = "error"      # the gate itself broke -> fail open


@dataclass
class GateVerdict:
    """One gate's opinion about one ticket. `ok=False` blocks only when
    enforcement is on; the message is printed either way."""
    gate: str                       # "Т38 пол" | "Т41 скрининг"
    ok: bool
    kind: str
    message: str                    # user-facing, Russian
    detail: dict = field(default_factory=dict)

    @property
    def blocks(self) -> bool:
        return not self.ok

    def as_dict(self) -> dict:
        return {"gate": self.gate, "ok": self.ok, "kind": self.kind,
                "message": self.message, "detail": self.detail}


FLOOR_GATE = "Т38 пол"
SCREEN_GATE = "Т41 скрининг"


# ---------------------------------------------------------------------------
# mode / helpers
# ---------------------------------------------------------------------------

def enforcing(env=None) -> bool:
    """True only for NEVOD_GATES=enforce (case-insensitive). Everything
    else - unset, empty, "warn", garbage - means warn-only, because the
    safe reading of an unclear setting is "do not stop the lab"."""
    env = os.environ if env is None else env
    return str(env.get(ENV_MODE, "")).strip().lower() == "enforce"


def screen_max_age_days(env=None) -> float:
    """Freshness window for T41 verdicts: env override, else 30 days."""
    env = os.environ if env is None else env
    raw = str(env.get(ENV_SCREEN_AGE, "")).strip()
    if not raw:
        return DEFAULT_SCREEN_MAX_AGE_DAYS
    try:
        val = float(raw)
    except ValueError:
        return DEFAULT_SCREEN_MAX_AGE_DAYS
    return val if val > 0 else DEFAULT_SCREEN_MAX_AGE_DAYS


def ack_reason(flag) -> str | None:
    """The reason carried by an override flag, or None.

    An override without a reason is not an override (task text): the flag
    given as "" / "   " returns None, and the caller can still tell it
    apart from "flag absent" because the raw value is not None.
    """
    if flag is None:
        return None
    text = str(flag).strip()
    return text or None


def _money(x: float) -> str:
    """ASCII-only money rendering (CLAUDE.md standing rule)."""
    return f"{x:,.0f}".replace(",", " ")


def _age_text(age_sec: float) -> str:
    days = age_sec / DAY
    return f"{days:.1f} дн." if days >= 1 else f"{age_sec / 3600:.1f} ч."


def screen_command(symbol: str) -> str:
    """The exact command that produces AND records a fresh verdict."""
    return f"python -m python_bridge.manager screen {symbol}"


# ---------------------------------------------------------------------------
# PURE decision layer (hand-written inputs in tests; no I/O here)
# ---------------------------------------------------------------------------

def floor_gate(symbol: str, deposit: float, floor_info: dict | None,
               below_floor_ack=None) -> GateVerdict:
    """T38. floor_info: {"floor": float, "source": str, ...} or None when
    there is no data at all (fail closed - the ack flag exists for it).

    An ack waives the objection but never fabricates a floor: the reason
    is echoed back and stored on the ticket, so a kamikaze launch is a
    recorded decision instead of an accident.
    """
    reason = ack_reason(below_floor_ack)
    floor = None if not floor_info else floor_info.get("floor")
    source = (floor_info or {}).get("source", "?")

    if floor is None:
        objection = (f"{symbol}: нет данных для оценки пола (нет ни почасовых "
                     f"кривых, ни карточки). Ворота не гадают - нужен явный "
                     f"флаг.")
        kind = NO_DATA
    elif deposit < float(floor):
        objection = (f"{symbol}: депозит {_money(deposit)} $ ниже оценки пола "
                     f"{_money(float(floor))} $ ({RESERVE_RULE}); данные: {source}")
        kind = REFUSE
    else:
        return GateVerdict(
            FLOOR_GATE, True, OK,
            f"{symbol}: депозит {_money(deposit)} $ >= оценки пола "
            f"{_money(float(floor))} $ ({RESERVE_RULE}); данные: {source}",
            {"deposit": deposit, "floor": float(floor), "source": source,
             "reserve_rule": RESERVE_RULE})

    detail = {"deposit": deposit, "floor": floor, "source": source,
              "reserve_rule": RESERVE_RULE}
    if reason:
        return GateVerdict(FLOOR_GATE, True, ACK,
                           f"ОБХОД по --below-floor-ack: {reason} ({objection})",
                           dict(detail, below_floor_ack=reason))
    if below_floor_ack is not None:
        # flag present but empty: louder than a plain refusal on purpose -
        # the operator thinks the launch is already authorised.
        return GateVerdict(
            FLOOR_GATE, False, kind,
            f"{objection} Флаг --below-floor-ack ЗАДАН БЕЗ ПРИЧИНЫ - это не "
            f"обход; укажите причину строкой.", detail)
    return GateVerdict(
        FLOOR_GATE, False, kind,
        f"{objection}. Обход: --below-floor-ack \"причина\".", detail)


def screen_gate(symbol: str, verdict: dict | None, *, now: float | None = None,
                max_age_days: float = DEFAULT_SCREEN_MAX_AGE_DAYS,
                skip_screen=None) -> GateVerdict:
    """T41. verdict: a stored screening record, or None when the symbol
    was never screened.

    Record shape (what screen_symbol writes):
        {"symbol", "ts", "ok", "median_run", "worst_run", "threshold",
         "baseline", "ceiling", "why", "source"}
    A record without "median_run" means the screen could not be computed
    (no H1 bars, too few quarters) - that is "no data", not "failed".
    """
    now = time.time() if now is None else now
    reason = ack_reason(skip_screen)
    cmd = screen_command(symbol)
    hint = (f" Дёшево посчитать прямо сейчас: флаг --screen-now (читает H1 из "
            f"локального кэша, ферма и MT5 не нужны), либо отдельно: {cmd}.")
    detail = {"max_age_days": max_age_days, "verdict": verdict}

    if not verdict:
        objection = f"{symbol}: скрининга трендовости нет вообще."
        kind = NO_DATA
    else:
        ts = verdict.get("ts")
        age = None if ts is None else float(now) - float(ts)
        detail["age_days"] = None if age is None else age / DAY
        if age is None or age > max_age_days * DAY:
            old = "неизвестной давности" if age is None else f"старше {_age_text(age)}"
            objection = (f"{symbol}: скрининг {old} (потолок свежести "
                         f"{max_age_days:.0f} дн.).")
            kind = NO_DATA
        elif verdict.get("ok"):
            med = verdict.get("median_run")
            thr = verdict.get("threshold")
            return GateVerdict(
                SCREEN_GATE, True, OK,
                f"{symbol}: скрининг свежий ({_age_text(age)}), медианный ход "
                f"{med} < порога {thr}.", detail)
        elif verdict.get("median_run") is None:
            objection = (f"{symbol}: скрининг не посчитался "
                         f"({verdict.get('why') or 'причина не записана'}).")
            kind = NO_DATA
        else:
            objection = (f"{symbol}: скрининг ПРОВАЛЕН - медианный квартальный "
                         f"ход {verdict.get('median_run')} >= порога "
                         f"{verdict.get('threshold')} "
                         f"(BASELINE_RUN {verdict.get('baseline')} x "
                         f"{verdict.get('ceiling')}), худший "
                         f"{verdict.get('worst_run')}; символ признан "
                         f"непригодным для сетки.")
            kind = REFUSE

    if reason:
        return GateVerdict(SCREEN_GATE, True, ACK,
                           f"ОБХОД по --skip-screen: {reason} ({objection})",
                           dict(detail, skip_screen=reason))
    if skip_screen is not None:
        return GateVerdict(
            SCREEN_GATE, False, kind,
            f"{objection} Флаг --skip-screen ЗАДАН БЕЗ ПРИЧИНЫ - это не обход; "
            f"укажите причину строкой.", detail)
    tail = hint if kind == NO_DATA else " Обход: --skip-screen \"причина\"."
    return GateVerdict(SCREEN_GATE, False, kind, f"{objection}{tail}", detail)


# ---------------------------------------------------------------------------
# IMPURE collectors (always called through _safe -> fail open)
# ---------------------------------------------------------------------------

def _import_root():
    """scripts/ is importable as `scripts.<mod>` from ROOT (tests/conftest
    does the same); the manager may be launched from any cwd."""
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)


def symbol_runs(symbol: str, catalog_root: str = CATALOG_ROOT) -> list[str]:
    """WF run directories of one symbol, newest wf_state.json first.

    Matching is by "_"-separated token, not substring: T42_XAUUSD_1M and
    T13R_XAUUSD are XAUUSD runs, WF_EURUSD_WIDE is not an USD run.
    """
    sym = symbol.upper()
    found = []
    for path in glob.glob(os.path.join(catalog_root, "*", "wf_state.json")):
        run = os.path.basename(os.path.dirname(path))
        if sym in run.upper().split("_"):
            try:
                found.append((os.path.getmtime(path), run))
            except OSError:
                continue
    return [run for _, run in sorted(found, reverse=True)]


#: Folds a run must carry before its curves may set a floor. A floor is a
#: TAIL statistic - the worst hour ever seen - and one fold is one quarter:
#: the run that happened to miss the bad quarter quotes a floor that has
#: never been tested. Caught on the live queue 2026-08-11: a T40 arm one
#: fold old offered EURCAD a floor of $880 while its ten-fold sibling said
#: ~$2500. A thinner run is still USED when nothing better exists, but the
#: estimate says so out loud.
MIN_FOLDS_FOR_FLOOR = 3


def floor_from_curves(symbol: str, catalog_root: str = CATALOG_ROOT) -> dict | None:
    """Canonical floor from saved hourly curves of the symbol.

    Preference order: the NEWEST run carrying at least MIN_FOLDS_FOR_FLOOR
    folds; failing that, the run with the MOST folds, labelled thin.

    Newest rather than worst-of-all-runs: a floor scales with the
    champion's lot size, so maxing over runs of different deposits and
    eras would mix regimes and quote a number that belongs to no
    configuration. The run name travels with the estimate so the operator
    can see which curves spoke.
    """
    _import_root()
    import numpy as np
    from scripts.capital_floor import (concat_curves, floor_estimate,
                                       load_leg_curves)
    thin = None
    for run in symbol_runs(symbol, catalog_root):
        per_win = load_leg_curves(catalog_root, run)
        if not per_win:
            continue
        if len(per_win) < MIN_FOLDS_FOR_FLOOR and thin is None:
            thin = (run, per_win)          # remember, keep looking
            continue
        if len(per_win) < MIN_FOLDS_FOR_FLOOR:
            if len(per_win) > len(thin[1]):
                thin = (run, per_win)
            continue
        got = _floor_of(run, per_win, concat_curves, floor_estimate, np)
        if got is not None:
            return got
    if thin is not None:
        return _floor_of(thin[0], thin[1], concat_curves, floor_estimate, np,
                         thin=True)
    return None


def _floor_of(run, per_win, concat_curves, floor_estimate, np, thin=False):
    fmin = concat_curves(per_win, "fmin")
    if fmin.size == 0:
        return None
    parts = [per_win[w]["margin"] for w in sorted(per_win)
             if per_win[w]["margin"] is not None]
    margin = np.concatenate(parts) if parts else None
    est = floor_estimate(fmin, margin, reserve_rule=RESERVE_RULE)
    note = (f" - ТОНКАЯ выборка (< {MIN_FOLDS_FOR_FLOOR} фолдов), оценка "
            f"пола занижена" if thin else "")
    return {
        "floor": est.floor,
        "source": (f"кривые {run}, {len(per_win)} фолд(ов), худшая "
                   f"плавающая {_money(est.fmin)} $, пик маржи "
                   f"{_money(est.margin_peak)} ${note}"),
        "kind": "curves", "run": run, "folds": len(per_win), "thin": thin,
        "fmin": est.fmin, "margin_peak": est.margin_peak,
        "reserve_rule": est.reserve_rule, "reserve_mult": est.reserve_mult,
    }


def floor_from_card(symbol: str, catalog_root: str = CATALOG_ROOT) -> dict | None:
    """Fallback: floor_worst_dd of the NEWEST catalog card of the symbol.

    The scripts/xau_phase1.py variant (worst observed drawdown x 1.25, no
    margin term) - weaker than the canonical estimate and honest about
    it: the label says which one produced the number.
    """
    _import_root()
    from scripts.capital_floor import floor_worst_dd
    sym = symbol.upper()
    best = None
    for pattern in (os.path.join(catalog_root, "*", f"{sym}_*.json"),
                    os.path.join(catalog_root, "*", "*", f"{sym}_*.json"),
                    os.path.join(catalog_root, "*", f"{sym}_*.json.gz"),
                    os.path.join(catalog_root, "*", "*", f"{sym}_*.json.gz")):
        for path in glob.glob(pattern):
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                continue
            if best is None or mtime > best[0]:
                best = (mtime, path)
    if best is None:
        return None
    from ..catalog import cardfile
    doc = cardfile.read_json(best[1])
    dd = 0.0
    for run in doc.get("test_runs") or []:
        dd = max(dd, float(run.get("equity_max_drawdown") or 0.0),
                 float(run.get("initial_equity_drawdown_max") or 0.0))
    if dd <= 0:
        return None
    return {
        "floor": floor_worst_dd(dd),
        "source": (f"карточка {os.path.basename(best[1])} (просадка "
                   f"{_money(dd)} $ x 1.25, вариант xau_phase1 - без маржи)"),
        "kind": "card", "card": os.path.basename(best[1]), "worst_dd": dd,
    }


def estimate_floor(symbol: str, catalog_root: str = CATALOG_ROOT) -> dict | None:
    """Curves first, card second, None third (= "no data", fail closed)."""
    return (floor_from_curves(symbol, catalog_root)
            or floor_from_card(symbol, catalog_root))


# --- T41 verdict store ------------------------------------------------------

def load_verdicts(store_path: str = SCREEN_STORE) -> dict:
    try:
        with open(store_path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_verdict(symbol: str, store_path: str = SCREEN_STORE) -> dict | None:
    return load_verdicts(store_path).get(symbol.upper())


def save_verdict(record: dict, store_path: str = SCREEN_STORE) -> dict:
    """Merge one record into the store (tmp+fsync+replace, same care the
    ticket queue takes: a half-written verdict file would read as "never
    screened" and stop every launch of every symbol)."""
    data = load_verdicts(store_path)
    data[str(record["symbol"]).upper()] = record
    os.makedirs(os.path.dirname(store_path) or ".", exist_ok=True)
    tmp = f"{store_path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, store_path)
    return record


def screen_symbol(symbol: str, *, now: float | None = None,
                  store_path: str | None = SCREEN_STORE) -> dict:
    """Run T41's screen for one symbol and record the verdict.

    stage_screen is IMPORTED from scripts/leg_pipeline.py - threshold,
    window anchor and all. The gate must never own a second copy of the
    number that decides suitability. Costs ~1-2 s and reads H1 bars from
    the local cache: no farm, no MT5.
    """
    _import_root()
    from scripts.leg_pipeline import BASELINE_RUN, TREND_CEILING, stage_screen
    sym = symbol.upper()
    res = (stage_screen([sym]) or {}).get(sym) or {}
    record = {
        "symbol": sym,
        "ts": time.time() if now is None else float(now),
        "ok": bool(res.get("ok")),
        "median_run": res.get("median_run"),
        "worst_run": res.get("worst_run"),
        "threshold": round(BASELINE_RUN * TREND_CEILING, 2),
        "baseline": BASELINE_RUN,
        "ceiling": TREND_CEILING,
        "why": res.get("why"),
        "source": "leg_pipeline.stage_screen",
    }
    if store_path:
        save_verdict(record, store_path)
    return record


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------

def _safe(gate: str, fn, *a, **kw):
    """Run a collector; any exception becomes a fail-OPEN error verdict.

    Deliberately asymmetric with "no data": a gate that crashes is our
    bug and must not cost farm time, while a gate that has nothing to
    judge with has found a real hole in what we know.
    """
    try:
        return fn(*a, **kw), None
    except Exception as exc:                                  # noqa: BLE001
        return None, GateVerdict(
            gate, True, ERROR,
            f"ворота сломались ({type(exc).__name__}: {str(exc)[:160]}) - "
            f"пропускаю тикет (fail-open), но это баг ворот, а не разрешение.",
            {"error": f"{type(exc).__name__}: {exc}"})


def ticket_deposit(args: dict) -> tuple[float, str]:
    """The deposit a campaign ticket will actually run at, plus where the
    number came from (task_types._campaign is the authority).

    Never raises on a malformed value: an unparsable deposit is judged at
    the optimizer default and said out loud, because a gate that throws
    on a weird ticket would take the whole enqueue down with it.
    """
    if args.get("unlimited_deposit"):
        return UNLIMITED_DEPOSIT, "безлимитный депозит тикета"
    raw = args.get("deposit")
    if raw:
        try:
            return float(raw), "депозит тикета"
        except (TypeError, ValueError):
            return DEFAULT_DEPOSIT, (f"депозит тикета нечитаем ({raw!r}), сужу "
                                     f"по умолчанию оптимизатора 10000")
    return DEFAULT_DEPOSIT, "умолчание оптимизатора (--deposit 10000)"


def check_campaign(symbol: str, deposit: float, *, below_floor_ack=None,
                   skip_screen=None, screen_now: bool = False,
                   max_age_days: float | None = None, now: float | None = None,
                   catalog_root: str = CATALOG_ROOT,
                   store_path: str = SCREEN_STORE) -> list[GateVerdict]:
    """Both gates for one campaign. Never raises - the CLI decides what to
    do with the verdicts, and only enforcement turns them into a refusal.
    """
    max_age = screen_max_age_days() if max_age_days is None else max_age_days
    out: list[GateVerdict] = []

    floor_info, err = _safe(FLOOR_GATE, estimate_floor, symbol, catalog_root)
    if err is not None:
        out.append(err)
    else:
        out.append(floor_gate(symbol, deposit, floor_info,
                              below_floor_ack=below_floor_ack))

    if screen_now:
        verdict, err = _safe(SCREEN_GATE, screen_symbol, symbol, now=now,
                             store_path=store_path)
    else:
        verdict, err = _safe(SCREEN_GATE, load_verdict, symbol, store_path)
    if err is not None:
        out.append(err)
    else:
        out.append(screen_gate(symbol, verdict, now=now, max_age_days=max_age,
                               skip_screen=skip_screen))
    return out


def check_screen_only(symbol: str, *, skip_screen=None,
                      max_age_days: float | None = None, now: float | None = None,
                      store_path: str = SCREEN_STORE) -> list[GateVerdict]:
    """T-065 (патч B2): у ПУСКА - только скрин-ворота.

    Ворота пола здесь НЕ вызываются сознательно: их ack принимается на
    приёмке тикета и в argv кампании не переезжает, так что повторная
    проверка пола на пуске отвергала бы законно принятый тикет - двойная
    кара за один обход. Скрин же возит свою причину в argv (--skip-screen,
    патч B1), поэтому его честно проверять в обеих точках."""
    max_age = screen_max_age_days() if max_age_days is None else max_age_days
    verdict, err = _safe(SCREEN_GATE, load_verdict, symbol, store_path)
    if err is not None:
        return [err]
    return [screen_gate(symbol, verdict, now=now, max_age_days=max_age,
                        skip_screen=skip_screen)]


def check_ticket(ticket_type: str, args: dict, *, below_floor_ack=None,
                 skip_screen=None, screen_now: bool = False,
                 max_age_days: float | None = None, now: float | None = None,
                 catalog_root: str = CATALOG_ROOT,
                 store_path: str = SCREEN_STORE) -> list[GateVerdict]:
    """Entry point of the CLI hook. NON-CAMPAIGN TYPES ARE NEVER GATED -
    bench/verify/extend/fetch_ticks have no deposit and no symbol
    suitability question, and blocking them would be pure damage."""
    if ticket_type != "campaign":
        return []
    symbol = str((args or {}).get("symbol") or "").upper()
    if not symbol:
        # A campaign without a symbol cannot be built at all
        # (task_types._campaign would KeyError); not the gates' business.
        return []
    deposit, source = ticket_deposit(args or {})
    verdicts = check_campaign(
        symbol, deposit, below_floor_ack=below_floor_ack,
        skip_screen=skip_screen, screen_now=screen_now,
        max_age_days=max_age_days, now=now, catalog_root=catalog_root,
        store_path=store_path)
    for v in verdicts:
        v.detail.setdefault("deposit_source", source)
    return verdicts


def format_lines(verdicts: list[GateVerdict], enforce: bool) -> list[str]:
    """What the operator sees. Every line goes to STDERR at the call site:
    walk_forward.py parses the ticket id out of STDOUT
    (`stdout.strip().split()[1]`), so one stray stdout line from the gates
    would hand the driver a garbage ticket id."""
    lines = []
    for v in verdicts:
        mark = {OK: "OK", ACK: "ОБХОД", REFUSE: "ОТКАЗ", NO_DATA: "ОТКАЗ (нет данных)",
                ERROR: "СБОЙ ВОРОТ"}.get(v.kind, v.kind)
        lines.append(f"[ВОРОТА {v.gate}] {mark}: {v.message}")
    if any(v.blocks for v in verdicts):
        if enforce:
            lines.append("[ВОРОТА] режим ENFORCE (NEVOD_GATES=enforce): "
                         "тикет НЕ поставлен в очередь.")
        else:
            lines.append("[ВОРОТА] режим ПРЕДУПРЕЖДЕНИЯ (по умолчанию; "
                         "NEVOD_GATES=enforce включает реальный отказ) - "
                         "тикет всё равно поставлен в очередь.")
    return lines


def gate_record(verdicts: list[GateVerdict], enforce: bool) -> dict:
    """What lands in the ticket JSON: the verdicts and the reasons, so an
    override is a recorded decision instead of a lost console line."""
    rec = {"mode": "enforce" if enforce else "warn", "ts": time.time(),
           "verdicts": [v.as_dict() for v in verdicts]}
    for v in verdicts:
        for key in ("below_floor_ack", "skip_screen"):
            if v.detail.get(key):
                rec[key] = v.detail[key]
    return rec
