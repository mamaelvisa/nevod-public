# -*- coding: utf-8 -*-
"""T-558 accept 2: what does the TAIL of the tape (the grace period after date_to) give to the floor and the income of a card?

The engine is fed the tape up to min(date_to + grace_period_days, the right edge of the cache), new first orders stop at date_to, and the cycles still open at date_to
are managed to the END OF THE TAPE and valued there.  The EURCAD and EURUSD cards of T-215 ran with grace 21 on a tape that ends 2026-07-28: a tail of 13 and 12 days
beyond their nominal 2026-07-15 (found 06.10.2026, FINDINGS T-556.3).  Nobody has measured what that tail adds to the floor (equity_max_drawdown) and to the income.

    python -X utf8 scripts/t558_grace_probe.py --plan                       # what will run, from the T-215 control documents; no engine
    python -X utf8 scripts/t558_grace_probe.py --mini                       # EURCAD, the last two months, grace 21 and 0, judged (the path must fire)
    python -X utf8 scripts/t558_grace_probe.py --run EURCAD --grace 21      # ONE four-year trial (a heavy tick driver: ~7 minutes, ~11 GB), cached in logs/t558
    python -X utf8 scripts/t558_grace_probe.py --report [--write]           # the table, the control check, the answer per pair
    python -X utf8 scripts/t558_grace_probe.py --self-test

THE CALL IS THE T-215 CONTROL ARM, FLAG FOR FLAG (control.json worker_flags): --interleaved --use-ledger-sweep --check-stop-out --truncate-at-stop-out --enable-swap
--enable-commission --delay 0/0 --account-leverage 500 --stop-out-level-percent 50 --reference-deposit 90000, grace 21 or 0.  scripts/run_fixed_pass.py is NOT used: it does
not pass use_interleaved, and the per-side driver is another engine path than the farm control.  The grace-21 trial is the CONTROL against the T-215 control document: the TAPE
(tick count and checksum) must be the same to the tick - otherwise the input is not the card's input and no conclusion about the tail is drawn (CLAUDE.md: a wrong input is a
re-run, not a caveat) - and the numbers (cycles, net_profit_liquidation, equity_max_drawdown) must agree exactly or inside the bound of the engine shift of the core merge of
04.10 (T-523.1: five of ten cells identical, five apart by one or two cycles, income lower by up to 0.329%, floors unchanged); a number inside the bound is NAMED in the
report as a shift, a number outside it withholds the answer.  The tail effect is a difference between two runs of the SAME current engine, which that shift does not touch.

Prediction: predict_1006u of T-558 in docs/tasks.yaml (written before any measurement).  The decision rule (accept 3): the tail moves the floor by more than 5% ->
the list of cards with a tape longer than nominal; otherwise one FINDINGS line 'the tail does not move the floor' with the numbers.
"""
# leg:ok - the probe answers for each of its two named cards separately and claims no law across legs; whether the tail matters for the other cards is the census of accept 3 of T-558, driven by this answer

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_DIR = os.path.join(ROOT, "logs", "t558")
REPORT_TXT = os.path.join(ROOT, "docs", "reports", "T558_grace_probe.txt")
REPORT_JSON = os.path.join(ROOT, "docs", "reports", "T558_grace_probe.json")

DEPOSIT = 90000.0
FULL_WINDOW = ("2022-06-01", "2026-07-15")
MINI_WINDOW = ("2026-05-15", "2026-07-15")
GRACES = (21, 0)
FLOOR_MOVE_PCT = 5.0                           # accept 3: a tail that moves the floor by more than this needs the census of cards

PAIRS = {
    "EURCAD": {"symbol": "EURCAD", "catalog": "run_catalog/V9_EURCAD_CONS", "run_id": "402c713f",
               "control": "run_catalog/T215_ROBO_EURCAD__p402c713f/control.json"},
    "EURUSD": {"symbol": "EURUSD", "catalog": "run_catalog/T215_PASSPORT_EURUSD", "run_id": "6942bdb4",
               "control": "run_catalog/T215_ROBO_EURUSD__p6942bdb4/control.json"},
}

#: the metrics compared between the two trials (and printed)
KEYS = ("net_profit", "net_profit_liquidation", "open_cycle_floating", "equity_max_drawdown", "balance_max_drawdown_abs", "cycles", "trades",
        "gross_profit", "gross_loss", "withdrawn_profit", "active_balance")


# ---------------------------------------------------------------- pure helpers (the self-test runs these)

def cycle_key(c: dict) -> tuple:
    """A cycle is the same cycle in both trials when its side and its first-position time agree."""
    return (c.get("direction"), str(c.get("open_time")))


def _close(a, b, tol: float = 1e-6) -> bool:
    try:
        return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)), abs(float(b)))
    except (TypeError, ValueError):
        return a == b


def floor_of(metrics: dict):
    """|equity_max_drawdown|, None when it was not measured (a zero floor is no measurement either)."""
    try:
        v = abs(float(metrics.get("equity_max_drawdown")))
    except (TypeError, ValueError):
        return None
    return v or None


def compare(a: dict, b: dict, date_to: str) -> dict:
    """a = the grace-21 trial, b = the grace-0 trial of the SAME card and window.  What the tail changed, and whether the two trials agree where they must:
    the engine path up to date_to is the same, so every cycle that is CLOSED in b is the same closed cycle in a, and no cycle opens after date_to in either."""
    ca = {cycle_key(c): c for c in a.get("cycles") or []}
    cb = {cycle_key(c): c for c in b.get("cycles") or []}
    only_a, only_b = sorted(set(ca) - set(cb)), sorted(set(cb) - set(ca))
    changed = [k for k in set(ca) & set(cb)
               if bool(ca[k].get("closed")) != bool(cb[k].get("closed")) or not _close(ca[k].get("profit"), cb[k].get("profit"))]
    prefix_ok = not only_b and all(k in ca and ca[k].get("closed") and _close(ca[k].get("profit"), c.get("profit")) for k, c in cb.items() if c.get("closed"))
    after = lambda cycles: sum(1 for c in cycles if str(c.get("open_time") or "") >= date_to)    # noqa: E731  (a time string of that day is greater than the bare date: the instant date_to itself is already too late)
    ma, mb = a.get("metrics") or {}, b.get("metrics") or {}
    fa, fb = floor_of(ma), floor_of(mb)
    ia, ib = ma.get("net_profit_liquidation"), mb.get("net_profit_liquidation")
    out = {
        "ticks": [a.get("tick_count"), b.get("tick_count")],
        "tail_ticks": (a.get("tick_count") or 0) - (b.get("tick_count") or 0),
        "cycles": [len(ca), len(cb)], "only_in_21": len(only_a), "only_in_0": len(only_b), "changed": len(changed),
        "prefix_ok": bool(prefix_ok), "opened_after_date_to": [after(a.get("cycles") or []), after(b.get("cycles") or [])],
        "metrics": {k: [ma.get(k), mb.get(k)] for k in KEYS},
        "floor": [fa, fb], "income_liq": [ia, ib],
    }
    out["floor_delta"] = None if fa is None or fb is None else fa - fb
    out["floor_move_pct"] = None if fa is None or not fb else 100.0 * (fa - fb) / fb
    out["income_delta"] = None if ia is None or ib is None else ia - ib
    return out


#: THE CONTROL DOCUMENT IS THE FARM'S RUN OF 06.09; the engine moved on 04.10 (the core merge R1-R5 of T-523: FINDINGS T-523.1 measured ten cells - five identical, five apart by one or two cycles,
#: income lower by 0.0013-0.329%, floors unchanged, nothing above 1%).  So the TAPE of the control must be the same to the tick and to the checksum (a wrong input), while the numbers may
#: differ inside these bounds, which the report names; outside them the answer is withheld.  The tail effect itself is a difference between two runs of the SAME current engine, which the shift does not touch.
TAPE_ROWS = ("tick_count", "tick_cache_sha256")
DRIFT_ABS = {"cycles (list)": 3, "cycles": 3, "trades": 3}
DRIFT_REL = {"net_profit_liquidation": 0.01, "equity_max_drawdown": 0.01}
INFO_ROWS = ("open_cycle_floating",)           # the floating result of the cycle open at the end moves with any change of a close time: shown, not judged


def reproduces(control: dict, mine: dict) -> list:
    """The grace-21 trial against the T-215 control document: [(what, control, mine, status)], status 'equal' (identical), 'drift' (a number inside the bound of the 04.10 core merge),
    'info' (shown, not judged) or 'DIFF'.  The tape rows are never allowed to drift."""
    cm, mm = control.get("metrics") or {}, mine.get("metrics") or {}
    rows = [("tick_count", control.get("tick_count"), mine.get("tick_count")),
            ("tick_cache_sha256", (control.get("tick_cache_sha256") or "")[:12], (mine.get("tick_cache_sha256") or "")[:12]),
            ("cycles (list)", len(control.get("cycles") or []), len(mine.get("cycles") or []))]
    for k in ("net_profit_liquidation", "equity_max_drawdown", "open_cycle_floating", "cycles", "trades"):
        rows.append((k, cm.get(k), mm.get(k)))
    out = []
    for name, c, m in rows:
        num = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (c, m))
        if (num and _close(c, m, 1e-9)) or (not num and c == m):
            st = "equal"
        elif name in TAPE_ROWS or not num:
            st = "DIFF"
        elif name in INFO_ROWS:
            st = "info"
        elif name in DRIFT_ABS and abs(c - m) <= DRIFT_ABS[name]:
            st = "drift"
        elif name in DRIFT_REL and abs(c - m) <= DRIFT_REL[name] * max(abs(c), abs(m), 1.0):
            st = "drift"
        else:
            st = "DIFF"
        out.append((name, c, m, st))
    return out


def judge_mini(a: dict, b: dict, date_to: str) -> tuple:
    """The mini-run is judged, not merely completed: did the changed path fire (a tail exists and the two trials differ in the number of ticks), and do the two
    trials agree where they must.  -> (ok, [reasons])."""
    c = compare(a, b, date_to)
    bad = []
    if not (c["tail_ticks"] > 0):
        bad.append("the grace-21 trial has no more ticks than the grace-0 one (%s against %s): the tail was not fed, the changed path did not fire" % (c["ticks"][0], c["ticks"][1]))
    if not c["prefix_ok"]:
        bad.append("a cycle closed in the grace-0 trial is not the same closed cycle in the grace-21 trial: the two trials do not share their path up to date_to")
    if any(c["opened_after_date_to"]):
        bad.append("a cycle opened after date_to (%s): final_stop_trading did not hold" % (c["opened_after_date_to"],))
    return not bad, bad


def combined_floating(curves: dict) -> list:
    """[(hour_epoch, long + short floating at the close of the hour)] from the hourly curves of a trial.  A CLOSED hour (no ticks: the weekends, about 30% of the hours) is None on the
    curve, not zero (found 06.10 by the first real report: float(None) stopped the chain's last step); such an hour has no value and is left out, never read as a calm zero."""
    lg, sh = (curves or {}).get("long") or {}, (curves or {}).get("short") or {}
    hrs, fl, fs = lg.get("hour_epoch") or [], lg.get("floating_close") or [], sh.get("floating_close") or []
    n = min(len(hrs), len(fl), len(fs))
    return [(hrs[i], float(fl[i]) + float(fs[i])) for i in range(n) if fl[i] is not None and fs[i] is not None]


def floating_minimum(curves: dict, after_epoch=None):
    """(hour_epoch, value) of the lowest combined floating result of the trial, or of the part after `after_epoch`; None when there is no such hour.  It is the minimum of the
    FLOATING result, not of the equity: the trial does not store an equity curve, the floor itself is the engine's equity_max_drawdown."""
    pts = [p for p in combined_floating(curves) if after_epoch is None or p[0] >= after_epoch]
    return min(pts, key=lambda p: p[1]) if pts else None


def epoch_text(h) -> str:
    return "-" if h is None else dt.datetime.utcfromtimestamp(h).strftime("%d.%m.%Y %H:00")


def pack(result: dict, pair: str, grace: int, window: tuple, seconds: float) -> dict:
    """The part of run_one_trial's result a report needs, in plain JSON types."""
    w = result.get("warnings") or {}
    return {"pair": pair, "grace": grace, "window": list(window), "seconds": round(seconds, 1),
            "tick_count": result.get("tick_count"), "tick_cache_sha256": result.get("tick_cache_sha256"), "peak_memory_mb": result.get("peak_memory_mb"),
            "engine_seconds": result.get("engine_seconds"), "tape_date_to": w.get("date_to"),
            "metrics": result.get("metrics") or {}, "stop_out": result.get("stop_out"), "cycles": result.get("cycles") or [],
            "hourly_curves": result.get("hourly_curves") or {}}


def _jsonable(o):
    if hasattr(o, "item"):
        try:
            return o.item()
        except (ValueError, TypeError):
            pass
    if hasattr(o, "isoformat"):
        return o.isoformat()
    if hasattr(o, "tolist"):
        return o.tolist()
    return str(o)


def trial_path(pair: str, grace: int, window: tuple, out_dir: str = OUT_DIR) -> str:
    return os.path.join(out_dir, "%s_g%d_%s_%s.json.gz" % (pair, grace, window[0], window[1]))


def load_trial(path: str):
    if not os.path.exists(path):
        return None
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def save_trial(path: str, doc: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        json.dump(doc, fh, default=_jsonable)
    os.replace(tmp, path)


def _ensure_root_on_path() -> None:
    """python_bridge lives at the repository root; only scripts/ is on the path of this script."""
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)


def engine_runner(pair: str, grace: int, window: tuple) -> dict:
    """The T-215 control arm of `pair`, flag for flag, with the given grace.  Heavy: one four-year trial is ~7 minutes and ~11 GB."""
    _ensure_root_on_path()
    from python_bridge.catalog.store import RunCatalog
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    from python_bridge.search_space import compat_flags_from_fields
    spec = PAIRS[pair]
    cat = RunCatalog(os.path.join(ROOT, spec["catalog"]))
    try:
        doc = cat.get_document(spec["run_id"])
    finally:
        cat.close()
    cfg = doc.get("config", {})
    static_mode = compat_flags_from_fields(cfg.get("use_adx_gate", True), cfg.get("use_probe", False), cfg.get("vol_ratio_min", 0.5), cfg.get("vol_ratio_max", 3.0))["mt5_compatible"]
    return run_one_trial(cfg, spec["symbol"], dt.datetime.strptime(window[0], "%Y-%m-%d"), dt.datetime.strptime(window[1], "%Y-%m-%d"),
                         reference_deposit=DEPOSIT, grace_period_days=grace, check_stop_out=True, truncate_at_stop_out=True, account_leverage=500,
                         stop_out_level_percent=50.0, use_ledger_sweep=True, enable_swap=True, enable_commission=True, delay_min_ms=0, delay_max_ms=0,
                         static_mode=static_mode, use_interleaved=True)


def run_trial(pair: str, grace: int, window: tuple, runner=None, out_dir: str = OUT_DIR, log=print) -> dict:
    """One trial, cached: a finished trial is read from its file, never run again."""
    path = trial_path(pair, grace, window, out_dir)
    got = load_trial(path)
    if got is not None:
        log("[t558] %s grace %d %s..%s: already done (%s)" % (pair, grace, window[0], window[1], os.path.basename(path)))
        return got
    t0 = time.time()
    log("[t558] %s grace %d %s..%s: running" % (pair, grace, window[0], window[1]))
    doc = pack((runner or engine_runner)(pair, grace, window), pair, grace, window, time.time() - t0)
    save_trial(path, doc)
    m = doc["metrics"]
    log("[t558] %s grace %d: %d ticks, %s cycles, liquidation %s, floor %s, %.0f s, %s MB peak" % (
        pair, grace, doc["tick_count"] or 0, m.get("cycles"), m.get("net_profit_liquidation"), m.get("equity_max_drawdown"), doc["seconds"], doc.get("peak_memory_mb")))
    return doc


def load_control(pair: str, root: str = ROOT) -> dict:
    with open(os.path.join(root, PAIRS[pair]["control"]), encoding="utf-8") as fh:
        return json.load(fh)["payload"]


# ---------------------------------------------------------------- the report

def pair_section(pair: str, control: dict, a: dict, b: dict, date_to: str, card=None) -> tuple:
    """The text of one pair and its machine row: the control check, the table, the answer."""
    L = ["=" * 78, "%s" % pair, "=" * 78]
    rep = reproduces(control, a)
    ok = all(r[3] != "DIFF" for r in rep)
    shifted = [r[0] for r in rep if r[3] in ("drift", "info")]
    L.append("КОНТРОЛЬ: сутки 21 против документа T-215 (%s)" % PAIRS[pair]["control"])
    words = {"equal": "равно", "drift": "сдвиг в границе T-523.1", "info": "справочно", "DIFF": "РАЗНО"}
    for name, c, m, st in rep:
        L.append("  %-26s control %-22s mine %-22s %s" % (name, c, m, words[st]))
    c = compare(a, b, date_to)
    row = {"pair": pair, "control_reproduced": ok, "control_shifted": shifted, "compare": c}
    if not ok:
        L += ["", "КОНТРОЛЬ НЕ ВОСПРОИЗВЁЛ T-215: лента или числа вне границы сдвига ядра, вывод о хвосте не выносится (долг T-558: найти разницу входа и перезапустить)."]
        return "\n".join(L) + "\n", row
    if shifted:
        L += ["", "ДВИЖОК СДВИНУТ СЛИЯНИЕМ ЯДРА 04.10 (T-523.1, R1-R5): лента та же, числа контроля фермы от 06.09 и этого прогона расходятся в границе измеренного сдвига (%s); "
                  "разница хвоста берётся между двумя прогонами ОДНОГО нового движка, поэтому на неё этот сдвиг не влияет." % ", ".join(shifted)]
    from verdict_table import render
    L += ["", render([("control", a["metrics"], a["cycles"]), ("grace 0", b["metrics"], b["cycles"])], date_to, DEPOSIT,
                     title="%s: хвост ленты. control = grace 21 (лента до %s), grace 0 = лента до date_to %s" % (pair, a.get("tape_date_to"), date_to),
                     cards=[card] if card else None)]
    L.append("СХОДИМОСТЬ ПУТИ ДО date_to: циклов %s против %s, только в 21: %d, только в 0: %d, изменились: %d, закрытые нуля совпадают с закрытыми 21: %s, "
             "открыто после date_to: %s" % (c["cycles"][0], c["cycles"][1], c["only_in_21"], c["only_in_0"], c["changed"], "да" if c["prefix_ok"] else "НЕТ", c["opened_after_date_to"]))
    L.append("ТИКОВ ХВОСТА: %s (%s против %s)" % (c["tail_ticks"], c["ticks"][0], c["ticks"][1]))
    fm = floating_minimum(a.get("hourly_curves"))
    ft = floating_minimum(a.get("hourly_curves"), after_epoch=int(dt.datetime.strptime(date_to, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp()))
    L.append("МИНИМУМ ПЛАВАЮЩЕГО РЕЗУЛЬТАТА (long + short, часы ленты 21): за всю ленту %s на %s; за хвост %s на %s" % (
        "-" if fm is None else "%.0f" % fm[1], epoch_text(None if fm is None else fm[0]), "-" if ft is None else "%.0f" % ft[1], epoch_text(None if ft is None else ft[0])))
    mv = c["floor_move_pct"]
    L.append("ОТВЕТ: хвост даёт полу %s (%s), доходу по ликвидации %s; порог для переписи карточек - %.0f%% пола" % (
        "-" if c["floor_delta"] is None else "%+.0f" % c["floor_delta"], "-" if mv is None else "%+.1f%%" % mv,
        "-" if c["income_delta"] is None else "%+.0f" % c["income_delta"], FLOOR_MOVE_PCT))
    row["floor_moves"] = bool(mv is not None and abs(mv) > FLOOR_MOVE_PCT)
    return "\n".join(L) + "\n", row


def build_report(pairs: list, loader=None, root: str = ROOT, out_dir: str = OUT_DIR, cards=None) -> tuple:
    """(text, machine rows) over the pairs whose both full trials exist; the missing ones are named."""
    from provenance import stamp                                  # the origin line of the report head (T-279): the preflight check reddens a report without it
    date_to = FULL_WINDOW[1]
    texts, rows, missing = [], [], []
    units = {"депозит карточки": int(DEPOSIT), "прогонов прочитано": 0}
    for pair in pairs:
        a, b = (loader or load_trial)(trial_path(pair, 21, FULL_WINDOW, out_dir)), (loader or load_trial)(trial_path(pair, 0, FULL_WINDOW, out_dir))
        if a is None or b is None:
            missing.append("%s (grace 21: %s, grace 0: %s)" % (pair, "есть" if a else "НЕТ", "есть" if b else "НЕТ"))
            continue
        t, r = pair_section(pair, load_control(pair, root), a, b, date_to, (cards or {}).get(pair))
        texts.append(t)
        rows.append(r)
        units["прогонов прочитано"] += 2
        units["тиков %s grace 21" % pair] = a.get("tick_count")
        units["тиков %s grace 0" % pair] = b.get("tick_count")
    origin = stamp(profile="robo, карточки T-215 (%s), контроль флаг в флаг, деньги в единицах счёта карточки, движок после слияния ядра 04.10" % ", ".join(
        "%s %s" % (p, PAIRS[p]["run_id"]) for p in pairs if p in PAIRS), units=units, window="%s..%s" % FULL_WINDOW)
    head = ["T-558: ХВОСТ ЛЕНТЫ (grace 21 против grace 0) на карточках T-215", origin,
            "лента: control = T-215 control.json, flag в flag; прогнозы predict_1006u задачи T-558 - судить по пунктам ниже", ""]
    if missing:
        head.append("НЕ ХВАТАЕТ ПРОГОНОВ: " + "; ".join(missing))
        head.append("")
    return "\n".join(head) + "\n".join(texts), rows


def judge_predictions(rows: list) -> list:
    """predict_1006u item by item (written 06.10 02:45 before any measurement): (a) EURCAD: the tail moves the floor by more than 5% (35%); (b) EURUSD: it does not (70%);
    (c) the grace-21 control reproduces the cycles of the card exactly (90%)."""
    by = {r["pair"]: r for r in rows}
    out = []
    if "EURCAD" in by and by["EURCAD"]["control_reproduced"]:
        out.append("(а) EURCAD: хвост двигает пол больше чем на %.0f%% (прогноз 35%%): %s (%s)" % (
            FLOOR_MOVE_PCT, "ДА" if by["EURCAD"].get("floor_moves") else "НЕТ", "%+.1f%%" % by["EURCAD"]["compare"]["floor_move_pct"] if by["EURCAD"]["compare"]["floor_move_pct"] is not None else "-"))
    if "EURUSD" in by and by["EURUSD"]["control_reproduced"]:
        out.append("(б) EURUSD: хвост пол не двигает (прогноз 70%%): %s (%s)" % (
            "ДА" if not by["EURUSD"].get("floor_moves") else "НЕТ", "%+.1f%%" % by["EURUSD"]["compare"]["floor_move_pct"] if by["EURUSD"]["compare"]["floor_move_pct"] is not None else "-"))
    if rows:
        out.append("(в) контроль grace 21 воспроизводит документ T-215 (прогноз 90%%): %s" % ", ".join("%s %s" % (r["pair"], "ДА" if r["control_reproduced"] else "НЕТ") for r in rows))
    return out


# ---------------------------------------------------------------- commands

def cmd_plan(log=print) -> int:
    log("T-558 grace probe: план (разбор из документов контроля T-215, движок не вызывается)")
    for pair, spec in PAIRS.items():
        try:
            c = load_control(pair)
            m = c.get("metrics") or {}
            log("  %-7s карточка %s в %s; контроль: тиков %s (сумма %s), циклов %s, ликвидация %s, пол %s; окно %s..%s, депозит %.0f" % (
                pair, spec["run_id"], spec["catalog"], c.get("tick_count"), (c.get("tick_cache_sha256") or "")[:12], len(c.get("cycles") or []),
                m.get("net_profit_liquidation"), m.get("equity_max_drawdown"), FULL_WINDOW[0], FULL_WINDOW[1], DEPOSIT))
        except (OSError, ValueError, KeyError) as exc:
            log("  %-7s документ контроля не читается: %s" % (pair, exc))
    log("  прогоны: по паре grace 21 (контроль) и grace 0, каждый ~7 минут и ~11 ГБ, один за раз (ворота); кэш в logs/t558; мини-прогон: --mini")
    return 0


def cmd_mini(log=print, runner=None, out_dir: str = OUT_DIR) -> int:
    a = run_trial("EURCAD", 21, MINI_WINDOW, runner, out_dir, log)
    b = run_trial("EURCAD", 0, MINI_WINDOW, runner, out_dir, log)
    ok, bad = judge_mini(a, b, MINI_WINDOW[1])
    c = compare(a, b, MINI_WINDOW[1])
    log("[t558] МИНИ-ПРОГОН %s..%s: тиков %s против %s (хвост %s), циклов %s против %s, пол %s против %s, ликвидация %s против %s, путь до date_to общий: %s" % (
        MINI_WINDOW[0], MINI_WINDOW[1], c["ticks"][0], c["ticks"][1], c["tail_ticks"], c["cycles"][0], c["cycles"][1], c["floor"][0], c["floor"][1],
        c["income_liq"][0], c["income_liq"][1], "да" if c["prefix_ok"] else "НЕТ"))
    if ok:
        log("[t558] ПУТЬ СРАБОТАЛ: хвост подан и виден в числе тиков, пути до date_to совпадают")
        return 0
    for r in bad:
        log("[t558] МИНИ-ПРОГОН ПРОВАЛЕН: " + r)
    return 2


def cmd_report(write: bool, log=print) -> int:
    cards = {}
    try:
        _ensure_root_on_path()                                # the package lives at the root, scripts/ alone is on the path (the first real report logged ModuleNotFoundError)
        from python_bridge.catalog.store import RunCatalog
        for pair, spec in PAIRS.items():
            cat = RunCatalog(os.path.join(ROOT, spec["catalog"]))
            try:
                cards[pair] = cat.get_document(spec["run_id"])
            finally:
                cat.close()
    except Exception as exc:                                    # noqa: BLE001 - the cost book may not name itself; the table says so loudly
        log("[t558] карточки для книги издержек не открылись: %r" % (exc,))
    text, rows = build_report(list(PAIRS), cards=cards)
    preds = judge_predictions(rows)
    if preds:
        text += "\nПРОГНОЗЫ T-558 (predict_1006u) ПО ПУНКТАМ:\n" + "\n".join("  " + p for p in preds) + "\n"
    log(text)
    if write:
        with io.open(REPORT_TXT, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        with io.open(REPORT_JSON, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"rows": rows, "predictions": preds}, fh, ensure_ascii=False, indent=1, default=_jsonable)
        log("[t558] записано: %s, %s" % (os.path.relpath(REPORT_TXT, ROOT), os.path.relpath(REPORT_JSON, ROOT)))
    return 0 if rows else 1


def self_test() -> int:
    import tempfile
    bad = []

    def check(name, cond):
        if not cond:
            bad.append(name)

    def cyc(side, t, profit, closed=True):
        return {"direction": side, "open_time": t, "close_time": ("%sZ" % t) if closed else None, "profit": profit, "closed": closed, "levels": 3}

    def curves(hours, long_fl, short_fl):
        return {"long": {"hour_epoch": hours, "floating_close": long_fl}, "short": {"hour_epoch": hours, "floating_close": short_fl}}

    base = [cyc(1, "2026-07-01T10:00", 10.0), cyc(-1, "2026-07-03T10:00", 5.0), cyc(1, "2026-07-14T09:00", -300.0, closed=False)]
    a = {"tick_count": 1100, "tick_cache_sha256": "abcd" * 16, "metrics": {"net_profit_liquidation": 1000.0, "equity_max_drawdown": 1300.0, "open_cycle_floating": -300.0, "cycles": 3, "trades": 3},
         "cycles": [base[0], base[1], cyc(1, "2026-07-14T09:00", 20.0)], "hourly_curves": curves([1783900000, 1783903600, 1784500000], [-5.0, -9.0, -200.0], [0.0, -1.0, -50.0])}
    b = {"tick_count": 1000, "metrics": {"net_profit_liquidation": 900.0, "equity_max_drawdown": 1000.0, "open_cycle_floating": -300.0, "cycles": 3, "trades": 3},
         "cycles": base, "hourly_curves": {}}
    c = compare(a, b, "2026-07-15")
    check("compare: the tail ticks are the difference", c["tail_ticks"] == 100)
    check("compare: one cycle changed (open in 0, closed in 21), none only in one trial", c["changed"] == 1 and c["only_in_21"] == 0 and c["only_in_0"] == 0)
    check("compare: the closed cycles of the grace-0 trial are the closed cycles of the grace-21 trial", c["prefix_ok"] is True)
    check("compare: the floor moved by 300, 30%", c["floor_delta"] == 300.0 and abs(c["floor_move_pct"] - 30.0) < 1e-9 and c["income_delta"] == 100.0)
    check("compare: nothing opens after date_to", c["opened_after_date_to"] == [0, 0])
    b2 = dict(b, cycles=[cyc(1, "2026-07-01T10:00", 11.0)] + base[1:])
    check("compare: a closed cycle with another profit breaks the shared prefix", compare(a, b2, "2026-07-15")["prefix_ok"] is False)
    b3 = dict(b, cycles=base + [cyc(1, "2026-07-16T10:00", 1.0)])
    cc = compare(a, b3, "2026-07-15")
    check("compare: a cycle only in the grace-0 trial breaks the prefix and one opened after date_to is counted", cc["prefix_ok"] is False and cc["only_in_0"] == 1 and cc["opened_after_date_to"] == [0, 1])
    check("compare: a zero floor is no measurement", compare(a, dict(b, metrics={"net_profit_liquidation": 900.0, "equity_max_drawdown": 0}), "2026-07-15")["floor_move_pct"] is None)
    check("floor_of: a missing or zero floor is None, a negative one is its size", floor_of({}) is None and floor_of({"equity_max_drawdown": 0}) is None and floor_of({"equity_max_drawdown": -5.0}) == 5.0)
    both = [cyc(1, "2026-07-02T10:00", 7.0), cyc(-1, "2026-07-02T10:00", 8.0)]
    cs = compare(dict(a, cycles=both), dict(b, cycles=both), "2026-07-15")
    check("compare: two cycles of different sides born in the same instant stay two", cs["cycles"] == [2, 2] and cs["changed"] == 0 and cs["prefix_ok"] is True)
    b4 = dict(b, cycles=base + [cyc(1, "2026-07-14T20:00", -9.0, closed=False)])
    c4 = compare(a, b4, "2026-07-15")
    check("compare: an OPEN cycle only in the grace-0 trial breaks the prefix", c4["prefix_ok"] is False and c4["only_in_0"] == 1)
    a_open = dict(a, cycles=[dict(base[0], closed=False, close_time=None), base[1], a["cycles"][2]])
    check("compare: a cycle closed in grace 0 but open in grace 21 breaks the prefix", compare(a_open, b, "2026-07-15")["prefix_ok"] is False)
    same_profit_open = dict(a, cycles=[base[0], base[1], cyc(1, "2026-07-14T09:00", -300.0, closed=True)])
    check("compare: the same profit with another closed flag is a change", compare(same_profit_open, b, "2026-07-15")["changed"] == 1)
    edge = compare(a, dict(b, cycles=base + [cyc(1, "2026-07-15T03:00", 1.0), cyc(1, "2026-07-14T23:59", 1.0)]), "2026-07-15")
    check("compare: a cycle born on the day of date_to is already after it, one born the minute before is not", edge["opened_after_date_to"] == [0, 1])
    check("compare: a cycle born at the very instant date_to (a bare date) is after it", compare(a, dict(b, cycles=base + [cyc(1, "2026-07-15", 1.0)]), "2026-07-15")["opened_after_date_to"] == [0, 1])
    shrunk = compare(dict(a, metrics=dict(a["metrics"], equity_max_drawdown=800.0)), b, "2026-07-15")
    check("floor_moves: a tail that LOWERS the floor by more than the threshold is a move too", shrunk["floor_move_pct"] == -20.0)
    ok, why = judge_mini(a, b, "2026-07-15")
    check("judge_mini: the path fired and the prefix is shared", ok and not why)
    ok2, why2 = judge_mini(dict(a, tick_count=1000), b, "2026-07-15")
    check("judge_mini: no tail ticks is a failed mini-run", not ok2 and "did not fire" in why2[0])
    ok3, why3 = judge_mini(a, b3, "2026-07-15")
    check("judge_mini: a cycle opened after date_to and a broken prefix are named", not ok3 and len(why3) == 2)
    ctrl = {"tick_count": 1100, "tick_cache_sha256": "abcd" * 16, "metrics": {"net_profit_liquidation": 1000.0, "equity_max_drawdown": 1300.0, "open_cycle_floating": -300.0, "cycles": 3, "trades": 3}, "cycles": a["cycles"]}
    check("reproduces: the same trial reproduces itself", all(r[3] == "equal" for r in reproduces(ctrl, a)))
    rep = reproduces(dict(ctrl, tick_count=1099), a)
    check("reproduces: one tick less is a difference, named (the tape never drifts)", [r[0] for r in rep if r[3] == "DIFF"] == ["tick_count"])
    check("reproduces: another checksum is a difference", any(r[3] == "DIFF" and r[0] == "tick_cache_sha256" for r in reproduces(dict(ctrl, tick_cache_sha256="ffff" * 16), a)))
    DRIFT_ABS["tick_count"] = 5                                  # even a bound that somebody adds for the tape must not let it drift
    try:
        check("reproduces: the tape is never allowed to drift, whatever the bounds say", [r[0] for r in reproduces(dict(ctrl, tick_count=1099), a) if r[3] == "DIFF"] == ["tick_count"])
    finally:
        del DRIFT_ABS["tick_count"]

    def status(**changes):
        """{what: status} of the grace-21 trial against a control whose metrics are changed."""
        return {r[0]: r[3] for r in reproduces(dict(ctrl, metrics=dict(ctrl["metrics"], **changes)), a)}
    check("reproduces: a floor off by a cent is a drift inside the bound of the core merge, not a difference", status(equity_max_drawdown=1300.01)["equity_max_drawdown"] == "drift")
    check("reproduces: a floor off by 5% is a difference", status(equity_max_drawdown=1365.0)["equity_max_drawdown"] == "DIFF")
    check("reproduces: income off by 0.5% drifts, by 2% differs", status(net_profit_liquidation=1005.0)["net_profit_liquidation"] == "drift" and status(net_profit_liquidation=1020.0)["net_profit_liquidation"] == "DIFF")
    check("reproduces: three cycles apart drift, four differ", status(cycles=6)["cycles"] == "drift" and status(cycles=7)["cycles"] == "DIFF" and status(trades=0)["trades"] == "drift" and status(trades=-1)["trades"] == "DIFF")
    check("reproduces: the length of the cycle list drifts by three as well", {r[0]: r[3] for r in reproduces(ctrl, dict(a, cycles=a["cycles"] + [cyc(1, "2026-07-02T10:00", 1.0)] * 3))}["cycles (list)"] == "drift"
          and {r[0]: r[3] for r in reproduces(ctrl, dict(a, cycles=a["cycles"] + [cyc(1, "2026-07-02T10:00", 1.0)] * 4))}["cycles (list)"] == "DIFF")
    check("reproduces: the floating result of the open cycle is shown, never judged", status(open_cycle_floating=-900.0)["open_cycle_floating"] == "info")
    check("reproduces: a missing number against a present one is a difference", status(trades=None)["trades"] == "DIFF")
    fm = floating_minimum(a["hourly_curves"])
    check("floating_minimum: the lowest combined floating hour", fm == (1784500000, -250.0))
    check("floating_minimum: only the part after a moment", floating_minimum(a["hourly_curves"], after_epoch=1783900001) == (1784500000, -250.0) and floating_minimum(a["hourly_curves"], after_epoch=1785000000) is None)
    check("floating_minimum: no curves, no minimum", floating_minimum({}) is None and combined_floating(None) == [])
    saved_path = list(sys.path)
    try:
        sys.path[:] = [x for x in sys.path if x != ROOT]
        _ensure_root_on_path()
        check("_ensure_root_on_path: the repository root is put first when it is missing, and not twice", sys.path[0] == ROOT and (_ensure_root_on_path() or sys.path.count(ROOT) == 1))
    finally:
        sys.path[:] = saved_path
    closed = curves([1, 2, 3, 4], [-5.0, None, -9.0, None], [-1.0, None, None, -2.0])
    check("combined_floating: a CLOSED hour (None on the curve) has no value and is left out, never read as zero", combined_floating(closed) == [(1, -6.0)])
    check("floating_minimum: closed hours do not hide the minimum, nor make a calm zero one", floating_minimum(curves([1, 2, 3], [None, -4.0, None], [None, -1.0, None])) == (2, -5.0)
          and floating_minimum(curves([1, 2], [None, None], [None, None])) is None)
    check("epoch_text: a plain hour", epoch_text(1784500000) == "19.07.2026 22:00" and epoch_text(None) == "-")
    # the trial cache: a finished trial is read, never run again
    with tempfile.TemporaryDirectory() as td:
        calls = []

        def fake(pair, grace, window):
            calls.append((pair, grace, window))
            r = {"tick_count": 1100 if grace else 1000, "tick_cache_sha256": "ab" * 32, "metrics": dict((a if grace else b)["metrics"]), "cycles": (a if grace else b)["cycles"],
                 "hourly_curves": (a if grace else b)["hourly_curves"], "warnings": {"date_to": "2026-07-28T00:00:00"}, "peak_memory_mb": 1.0, "engine_seconds": 1.0}
            return r
        logs = []
        d1 = run_trial("EURCAD", 21, MINI_WINDOW, fake, td, logs.append)
        d2 = run_trial("EURCAD", 21, MINI_WINDOW, fake, td, logs.append)
        check("run_trial: the second call reads the file and does not run", len(calls) == 1 and d2["tick_count"] == d1["tick_count"] == 1100 and any("already done" in x for x in logs))
        check("run_trial: no side file is left", sorted(os.listdir(td)) == ["EURCAD_g21_2026-05-15_2026-07-15.json.gz"])
        rc = cmd_mini(logs.append, fake, td)
        check("cmd_mini: a mini-run with a tail is judged good", rc == 0 and any("ПУТЬ СРАБОТАЛ" in x for x in logs) and len(calls) == 2)
        with tempfile.TemporaryDirectory() as td2:
            def no_tail(pair, grace, window):
                return fake(pair, 21, window)
            rc2 = cmd_mini([].append, no_tail, td2)
            check("cmd_mini: no tail is a failed mini-run (exit 2)", rc2 == 2)
        # the report: a missing trial is named, a reproduced control gives the answer, a broken control withholds it
        for pair in PAIRS:
            save_trial(trial_path(pair, 21, FULL_WINDOW, td), dict(a, pair=pair, tape_date_to="2026-07-28T00:00:00"))
        text, rows = build_report(list(PAIRS), out_dir=td)
        check("build_report: a pair without the grace-0 trial is named as missing", "НЕ ХВАТАЕТ ПРОГОНОВ" in text and "EURCAD (grace 21: есть, grace 0: НЕТ)" in text and rows == [])
        check("build_report: even a report with no pair read carries the origin line in the first lines (the preflight check T-279 reads them)",
              any(ln.startswith("ПРОИСХОЖДЕНИЕ:") for ln in text.splitlines()[:8]) and "прогонов прочитано 0" in text.splitlines()[1])
        # a whole pair through a synthetic control file and a loader that serves the two trials: the origin line names what was read
        cdir = os.path.join(td, os.path.dirname(PAIRS["EURCAD"]["control"]))
        os.makedirs(cdir, exist_ok=True)
        with io.open(os.path.join(td, PAIRS["EURCAD"]["control"]), "w", encoding="utf-8") as fh:
            json.dump({"payload": ctrl}, fh)
        serve = lambda p: dict(a, tape_date_to="2026-07-28T00:00:00") if "_g21_" in os.path.basename(p) else b
        text_ok, rows_ok = build_report(["EURCAD"], loader=serve, root=td, out_dir=td)
        origin = text_ok.splitlines()[1]
        check("build_report: the origin line names the profile, the window and the tick counts of both trials",
              len(rows_ok) == 1 and origin.startswith("ПРОИСХОЖДЕНИЕ:") and "профиль robo" in origin and "2022-06-01..2026-07-15" in origin
              and "прогонов прочитано 2" in origin and "тиков EURCAD grace 21 1100" in origin and "тиков EURCAD grace 0 1000" in origin)
        # the report needs the real control documents: use the planned shape through pair_section with a synthetic control
        t, row = pair_section("EURCAD", ctrl, dict(a, tape_date_to="2026-07-28T00:00:00"), b, "2026-07-15")
        check("pair_section: the control is reproduced and the floor move is named", row["control_reproduced"] is True and row["floor_moves"] is True and "ОТВЕТ" in t and "+30.0%" in t)
        a_low = dict(a, tape_date_to="2026-07-28T00:00:00", metrics=dict(a["metrics"], equity_max_drawdown=800.0))
        t3, row3 = pair_section("EURCAD", dict(ctrl, metrics=dict(ctrl["metrics"], equity_max_drawdown=800.0)), a_low, b, "2026-07-15")
        check("pair_section: a floor that moved DOWN by 20% is a move", row3["control_reproduced"] is True and row3["floor_moves"] is True and "-20.0%" in t3)
        t4, row4 = pair_section("EURCAD", dict(ctrl, metrics=dict(ctrl["metrics"], net_profit_liquidation=1002.0)), dict(a, tape_date_to="2026-07-28T00:00:00"), b, "2026-07-15")
        check("pair_section: a control shifted inside the bound of the core merge still gives the answer, and says so",
              row4["control_reproduced"] is True and row4["control_shifted"] == ["net_profit_liquidation"] and "ДВИЖОК СДВИНУТ" in t4 and "ОТВЕТ" in t4 and "сдвиг в границе T-523.1" in t4)
        check("pair_section: an exact control says nothing about a shift", row["control_shifted"] == [] and "ДВИЖОК СДВИНУТ" not in t)
        t5, row5 = pair_section("EURCAD", dict(ctrl, metrics=dict(ctrl["metrics"], net_profit_liquidation=1100.0)), dict(a, tape_date_to="x"), b, "2026-07-15")
        check("pair_section: a control apart by 10% in income is outside the bound and withholds the answer", row5["control_reproduced"] is False and "ОТВЕТ" not in t5 and "РАЗНО" in t5)
        t2, row2 = pair_section("EURCAD", dict(ctrl, tick_count=5), dict(a, tape_date_to="x"), b, "2026-07-15")
        check("pair_section: a control that does not reproduce withholds the answer", row2["control_reproduced"] is False and "вывод о хвосте не выносится" in t2 and "ОТВЕТ" not in t2)
        preds = judge_predictions([row, dict(row2, pair="EURUSD")])
        check("judge_predictions: item (a) is judged on a reproduced EURCAD and (в) names both pairs", any(p.startswith("(а)") and "ДА" in p for p in preds) and any(p.startswith("(в)") and "EURUSD НЕТ" in p for p in preds))
        check("judge_predictions: an EURCAD whose control did not reproduce is not judged at (а)", not any(p.startswith("(а)") for p in judge_predictions([dict(row2, pair="EURCAD")])))
        down = dict(row, compare=dict(row["compare"], floor_move_pct=-20.0), floor_moves=True)
        check("judge_predictions: item (б) calls a floor that moved down a move", any(p.startswith("(б)") and "НЕТ" in p for p in judge_predictions([dict(down, pair="EURUSD")])))
    check("PAIRS: both cards and both control documents are named", set(PAIRS) == {"EURCAD", "EURUSD"} and all(v["control"].endswith("control.json") for v in PAIRS.values()))
    if os.path.isdir(os.path.join(ROOT, "run_catalog")):           # not in the temporary tree of the mutation harness, which has no catalog
        for pair in PAIRS:
            check("PAIRS: the control document of %s exists" % pair, os.path.exists(os.path.join(ROOT, PAIRS[pair]["control"])))
    print("self-test t558_grace_probe: " + ("OK" if not bad else "FAILED"))
    for b_ in bad:
        print("  - " + b_)
    return 0 if not bad else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true", help="EURCAD, the last two months, grace 21 and 0, judged")
    ap.add_argument("--run", choices=sorted(PAIRS), help="ONE four-year trial of this pair (with --grace)")
    ap.add_argument("--grace", type=int, choices=GRACES, help="grace_period_days of the trial: 21 (the control) or 0")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", action="store_true", help="with --report: write docs/reports/T558_grace_probe.{txt,json}")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        return cmd_plan()
    if a.mini:
        return cmd_mini()
    if a.run:
        if a.grace is None:
            ap.error("--run needs --grace 21 or --grace 0")
        run_trial(a.run, a.grace, FULL_WINDOW)
        return 0
    if a.report:
        return cmd_report(a.write)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
