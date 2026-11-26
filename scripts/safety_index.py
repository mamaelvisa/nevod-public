# -*- coding: utf-8 -*-
"""T-511: THE TRADING SAFETY INDICATOR (market x book) - a report and a signal for the OPERATOR. It trades nothing.

WHY. Operator 01.10: a hybrid indicator of trading safety / crisis swings / regime change, before any lever in the core. What T-510 measured: the market alarms (vol, cusum, ticks) are
one common factor, weak for the bot's damage days (AUC 0.53-0.56) and better for the worst hours of the floors (the vote of two of the three on the day of the worst hour at 10 events of 20 at
a burden of 12.6% of the days); the state of the book (the open volume in units of the smallest open volume) is informative (AUC 0.81) - the days with a volume of 64 units and more are
24.5% of the hours and hold about 76% of the floor. So the indicator is two axes, not an average of the alarms:

  M - how many of three alarms are on today (each by ONE causal rule: the rank of the score against the trailing 250 days above 80): vol = the mean daily range of the 5 days before,
      cusum = the CUSUM state of the standardised log range, ticks = the tick count of the eve;
  V - the open volume at the close of the previous day in units of the smallest open volume of the leg (live: the total open lot / the base lot of the symbol).

  level 0 NORMAL      V < 64
  level 1 HEAVY BOOK  V >= 64 and M <= 1
  level 2 HEAVY BOOK AND TURBULENT MARKET  V >= 64 and M >= 2

The rule is written in docs/tasks.yaml (T-511) before any number and is not fitted. --history replays it on the cells of T-510 (seven legs x three eras): the share of the days per level,
the share of the damage (the positive increments of the drawdown) per level, the level on the day of the worst hour, the load on the operator (episodes of level 2 per year) and the
share of level-2 days followed by a damage day within five trading days. --now is the LIVE slice: the terminal's bars and open positions, READ ONLY, a table per symbol, a message to
assistant only on a change of level (the pattern of scripts/live_hang_monitor.py).

    python -X utf8 scripts/safety_index.py --self-test
    python -X utf8 scripts/safety_index.py --history --write docs/reports/T511_safety_index.txt
    python -X utf8 scripts/safety_index.py --now [--no-alert]

The DAILY run is the Windows task NevodSafetyIndex (scripts/install_safety_index_task.ps1, 01:30 Moscow time, after the daily bar has closed on the broker servers): it runs --now, appends a few
lines to logs/safety_index.log (a windowless pythonw run has no console) and exits 0 when every enabled demo bot was read, 1 when some were not, 2 when none were - the code that
scripts/sched_audit.py shows when the daily task goes quiet.
"""
# table:ok - the tables describe the behaviour of an indicator on the corpus, not a lever verdict
# netprofit:ok - no net profit is read
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t510_regime_markers as T                         # noqa: E402  the markers, the cells of the corpus, the damage days (one code path with the lab)

HEAVY_V = 64.0                  # the book is heavy from this open volume (units of the smallest open volume): fixed before any number (T-511)
VOTE_PCT = 80.0                 # an alarm is on above this trailing rank
LEVEL_NAMES = {0: "НОРМА", 1: "ТЯЖЁЛАЯ КНИГА", 2: "ТЯЖЁЛАЯ КНИГА И ТУРБУЛЕНТНЫЙ РЫНОК"}
AHEAD = 5                       # trading days a level-2 day is followed for a damage day
STATE_FILE = os.path.join(ROOT, "logs", "safety_index_state.json")
LOG_FILE = os.path.join(ROOT, "logs", "safety_index.log")


def market_votes(rng: np.ndarray, ticks: np.ndarray):
    """(votes, ranks): votes[i] = how many of vol, cusum, ticks are on at day i (-1 where one of them is undefined); ranks - the three trailing ranks. All causal: day i sees days before i."""
    r = {"vol": T.trailing_rank(T.prior_mean(rng, 5)), "cusum": T.trailing_rank(T.cusum_state(rng)), "ticks": T.trailing_rank(np.r_[np.nan, ticks[:-1]])}
    de = ~np.isnan(r["vol"]) & ~np.isnan(r["cusum"]) & ~np.isnan(r["ticks"])
    v = sum((r[k] > VOTE_PCT).astype(int) for k in r)
    return np.where(de, v, -1), r


def level_of(v: float, m: int) -> int:
    """The level of one day: -1 undefined, 0 normal, 1 heavy book, 2 heavy book and a turbulent market."""
    if v is None or np.isnan(v) or m < 0:
        return -1
    if v < HEAVY_V:
        return 0
    return 2 if m >= 2 else 1


def levels_of(v: np.ndarray, m: np.ndarray) -> np.ndarray:
    return np.array([level_of(float(a), int(b)) for a, b in zip(v, m)], dtype=int)


def runs(flag: np.ndarray) -> list:
    """Lengths of the maximal runs of True."""
    out, k = [], 0
    for x in flag.tolist():
        if x:
            k += 1
        elif k:
            out.append(k)
            k = 0
    if k:
        out.append(k)
    return out


def history_cell(cell: dict, sday: np.ndarray, votes: np.ndarray) -> dict:
    """What the levels say over the days of one (leg, era) cell: shares of the days and of the damage per level, the level on the day of the worst hour, the episodes of level 2, and how often a
    level-2 day is followed within AHEAD trading days by a damage day (top 5% of the cell's days by the day's positive drawdown increments)."""
    ud, dmg, flag = T.damage_days(cell)
    v = T.book_at_day_start(cell, ud)
    mv = T.scores_on_days(ud, sday, votes.astype(float))
    m = np.where(np.isnan(mv), -1.0, mv).astype(int)                       # a day the tape does not have is undefined, like a vote of -1
    lev = levels_of(v, m)
    ok = lev >= 0
    n_ok = int(ok.sum())
    tot_dmg = float(dmg[ok].sum())
    out = {"days": n_ok, "years": cell["years"], "share": {}, "dmg": {}, "lift": {}}
    for k in (0, 1, 2):
        sel = lev == k
        out["share"][k] = float(sel.sum()) / n_ok if n_ok else 0.0
        out["dmg"][k] = float(dmg[sel].sum()) / tot_dmg if tot_dmg > 0 else 0.0
        out["lift"][k] = (out["dmg"][k] / out["share"][k]) if out["share"][k] > 0 else None
    ep = runs(lev == 2)
    out["episodes"] = len(ep)
    out["episodes_per_year"] = len(ep) / cell["years"] if cell["years"] else 0.0
    out["episode_len"] = float(np.median(ep)) if ep else 0.0
    ahead = np.zeros(len(ud), dtype=bool)
    for i in range(len(ud)):
        ahead[i] = bool(flag[i + 1:i + 1 + AHEAD].any())
    cand = ok & (np.arange(len(ud)) < len(ud) - AHEAD)
    out["base_ahead"] = float(ahead[cand].mean()) if cand.any() else None
    c2 = cand & (lev == 2)
    out["l2_ahead"] = float(ahead[c2].mean()) if c2.any() else None
    out["l2_days"] = int(c2.sum())
    ev = None
    if cell["bind"] is not None:
        i = int(np.searchsorted(ud, int(cell["bind"]) // T.SECONDS_DAY, side="right")) - 1
        if i >= 0 and lev[i] >= 0:
            ev = int(lev[i])
    out["event_level"] = ev
    return out


def analyse_history(legs: tuple = T.LEGS, log=print) -> dict:
    cells_out = []
    for sym in legs:
        cells = T.load_cells(sym, log)
        for era, c in cells.items():
            tape = T.tape_of(era)
            d = T.daily(sym, tape)
            if not d:
                continue
            votes, _r = market_votes(T.range_pct(d), d["ticks"])
            h = history_cell(c, d["day"], votes)
            h.update({"sym": sym, "era": era})
            cells_out.append(h)
        del cells
        log("[T-511] %s: готово" % sym)
    return {"cells": cells_out}


def _median(v: list):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def render_history(res: dict) -> str:
    cells = res["cells"]
    L = ["T-511 ИНДИКАТОР БЕЗОПАСНОСТИ ТОРГОВ: ИСТОРИЯ НА КОРПУСЕ T-510 (семь ног x три эпохи; без прогонов движка; предсказание predict_1001 записано до счёта)",
         "ПРОИСХОЖДЕНИЕ: scripts/safety_index.py --history, %s. Правило: V - открытый объём на конец прошлого дня в единицах наименьшего открытого объёма ячейки; M - число включённых из vol, cusum, ticks (ранг против скользящих "
         "250 дней выше %.0f); уровень 0 - V меньше %.0f, уровень 1 - V не меньше %.0f и M не больше 1, уровень 2 - V не меньше %.0f и M не меньше 2. День ущерба - верхние 5%% дней ячейки по приросту просадки." % (
             time.strftime("%Y-%m-%d %H:%M"), VOTE_PCT, HEAVY_V, HEAVY_V, HEAVY_V), ""]
    L.append("1. ДОЛЯ ДНЕЙ И ДОЛЯ УЩЕРБА ПО УРОВНЯМ (медианы по ячейкам; подъём = доля ущерба / доля дней):")
    L.append("   %-22s %6s | %-34s | %-34s | %-34s" % ("лента", "ячеек", "уровень 0: дни / ущерб / подъём", "уровень 1: дни / ущерб / подъём", "уровень 2: дни / ущерб / подъём"))
    groups = (("все", T.ERAS), ("Dukascopy (early, mid)", ("early", "mid")), ("наша лента (ours)", ("ours",)))
    meds = {}
    for name, eras in groups:
        cs = [c for c in cells if c["era"] in eras]
        if not cs:
            continue
        parts = []
        for k in (0, 1, 2):
            sh, dm = _median([c["share"][k] for c in cs]), _median([c["dmg"][k] for c in cs])
            li = _median([c["lift"][k] for c in cs])
            meds[(name, k)] = (sh, dm, li)
            parts.append("%5.1f%% / %5.1f%% / %-8s" % (100 * sh, 100 * dm, "-" if li is None else "%.1f" % li))
        L.append("   %-22s %6d | %-34s | %-34s | %-34s" % (name, len(cs), *parts))
    pool = {k: [sum(c["dmg"][k] * 1.0 for c in cells) / len(cells)] for k in (0, 1, 2)}
    L.append("   (средняя по ячейкам доля ущерба в днях уровня 0, 1, 2: %.1f%%, %.1f%%, %.1f%%)" % tuple(100 * pool[k][0] for k in (0, 1, 2)))
    L.append("")
    L.append("2. УРОВЕНЬ В ДЕНЬ ГИБЕЛИ ПОЛА (час, задающий пол копилки чемпиона; день начала - V на конец прошлого дня, M на начало дня):")
    ev = [(c["sym"], c["era"], c["event_level"]) for c in sorted(cells, key=lambda x: (x["sym"], T.ERAS.index(x["era"])))]
    cnt = {k: sum(1 for _s, _e, lv in ev if lv == k) for k in (0, 1, 2)}
    und = sum(1 for _s, _e, lv in ev if lv is None)
    L.append("   событий %d: уровень 0 - %d, уровень 1 - %d, уровень 2 - %d, без значения - %d" % (len(ev), cnt[0], cnt[1], cnt[2], und))
    L.append("   " + "; ".join("%s %s: %s" % (s, e, "-" if lv is None else lv) for s, e, lv in ev))
    L.append("")
    L.append("3. НАГРУЗКА НА ОПЕРАТОРА И ТОЧНОСТЬ УРОВНЯ 2:")
    for name, eras in groups:
        cs = [c for c in cells if c["era"] in eras]
        if not cs:
            continue
        L.append("   %-22s эпизодов уровня 2 в год на ногу (медиана) %.1f, длительность эпизода (медиана) %.0f дн.; после дня уровня 2 в следующие %d торговых дней есть день ущерба: %s против базы %s" % (
            name, _median([c["episodes_per_year"] for c in cs]), _median([c["episode_len"] for c in cs]), AHEAD,
            "-" if _median([c["l2_ahead"] for c in cs]) is None else "%.0f%%" % (100 * _median([c["l2_ahead"] for c in cs])),
            "-" if _median([c["base_ahead"] for c in cs]) is None else "%.0f%%" % (100 * _median([c["base_ahead"] for c in cs]))))
    L.append("")
    L += judge_history(cells, meds, cnt)
    return "\n".join(L) + "\n"


def judge_history(cells: list, meds: dict, cnt: dict) -> list:
    """predict_1001 of T-511 against the numbers; a miss is named by its number."""
    L = ["ПРЕДСКАЗАНИЯ T-511 (predict_1001, записаны до счёта) ПРОТИВ ЧИСЕЛ:"]
    s2 = meds.get(("все", 2))
    s1 = meds.get(("все", 1))
    if s2 and s1:
        ok = s2[0] <= 0.05 and 0.15 <= s1[0] + s2[0] <= 0.35
        L.append("  (i1) уровень 2 не более 5%% дней (медиана %.1f%%), уровни 1 и 2 вместе на 15-35%% дней (%.1f%%) - %s" % (100 * s2[0], 100 * (s1[0] + s2[0]), "СБЫЛОСЬ" if ok else "НЕ СБЫЛОСЬ"))
    n = cnt[0] + cnt[1] + cnt[2]
    ok2 = (cnt[1] + cnt[2]) >= 17 and cnt[2] >= 7
    L.append("  (i2) в день гибели пола уровень 1 или 2 у не менее 17 событий из 20 (%d из %d), уровень 2 у не менее 7 (%d) - %s" % (cnt[1] + cnt[2], n, cnt[2], "СБЫЛОСЬ" if ok2 else "НЕ СБЫЛОСЬ"))
    if s2:
        d12 = _median([c["dmg"][1] + c["dmg"][2] for c in cells])
        ok3 = s2[1] >= 0.10 and s2[0] <= 0.05 and s2[2] is not None and s2[2] >= 2.5 and d12 >= 0.70
        L.append("  (i3) доля ущерба в днях уровня 2 %.1f%% (не меньше 10%%) при доле дней %.1f%% (не больше 5%%), подъём %s (не меньше 2.5), в днях уровней 1 и 2 вместе %.1f%% (не меньше 70%%) - %s" % (
            100 * s2[1], 100 * s2[0], "-" if s2[2] is None else "%.1f" % s2[2], 100 * d12, "СБЫЛОСЬ" if ok3 else "НЕ СБЫЛОСЬ"))
    epy, eln = _median([c["episodes_per_year"] for c in cells]), _median([c["episode_len"] for c in cells])
    L.append("  (i4) эпизодов уровня 2 не больше 8 в год на ногу (медиана %.1f) и длительность не больше 6 дней (медиана %.0f) - %s" % (epy, eln, "СБЫЛОСЬ" if epy <= 8 and eln <= 6 else "НЕ СБЫЛОСЬ"))
    a2, ab = _median([c["l2_ahead"] for c in cells]), _median([c["base_ahead"] for c in cells])
    if a2 is not None:
        L.append("  (i5) после дня уровня 2 в следующие %d дней есть день ущерба не менее чем в 35%% случаев (%.0f%%) против базы около 22%% (%.0f%%) - %s" % (AHEAD, 100 * a2, 100 * (ab or 0.0), "СБЫЛОСЬ" if a2 >= 0.35 else "НЕ СБЫЛОСЬ"))
    du = [c for c in cells if c["era"] in ("early", "mid")]
    ou = [c for c in cells if c["era"] == "ours"]
    if du and ou:
        sd, so = _median([c["share"][2] for c in du]), _median([c["share"][2] for c in ou])
        ld, lo = _median([c["lift"][2] for c in du]), _median([c["lift"][2] for c in ou])
        okr = sd and so and 0.5 <= (so / sd) <= 2.0 and ld and lo and 0.5 <= (lo / ld) <= 2.0
        L.append("  (i6) нашa лента того же порядка, что Dukascopy: доля дней уровня 2 %.1f%% против %.1f%%, подъём ущерба %s против %s (в пределах двух раз) - %s" % (
            100 * (so or 0.0), 100 * (sd or 0.0), "-" if lo is None else "%.1f" % lo, "-" if ld is None else "%.1f" % ld, "СБЫЛОСЬ" if okr else "НЕ СБЫЛОСЬ"))
    return L


# ------------------------------------------------------------------ the live slice: READ ONLY

def snapshot_symbol(sym: str, rates, positions, base_lot: float, name: str = "") -> dict:
    """The state of one symbol from its daily bars (completed days only, oldest first: a structured array with high, low, close, tick_volume) and its open positions (an iterable of objects with a
    volume attribute). The market votes are those of TODAY (the day after the last completed bar), V is the open volume over the base lot."""
    hi = np.asarray(rates["high"], dtype=float)
    lo = np.asarray(rates["low"], dtype=float)
    tv = np.asarray(rates["tick_volume"], dtype=float)
    rng = (hi - lo) / ((hi + lo) / 2.0) * 100.0
    rng_e, tv_e = np.r_[rng, np.nan], np.r_[tv, np.nan]               # one day past the last completed bar: the day whose state is asked
    votes, r = market_votes(rng_e, tv_e)
    vol = float(sum(float(p.volume) for p in positions))
    v = vol / base_lot if base_lot > 0 else float("nan")
    m = int(votes[-1])
    return {"symbol": sym, "name": name or sym, "bars": int(len(rng)), "V": v, "open_lots": vol, "M": m, "ranks": {k: float(x[-1]) for k, x in r.items()}, "level": level_of(v, m)}


def live_bots(manifest: str = r"<MT5_LIVE_HOME>\autostart.json") -> list:
    """The ENABLED bots on DEMO logins (the real account is not read here, as in scripts/mt5_account_probe.py): name, login, terminal exe, symbol, magic and the base lot - the smaller of the first
    lots of the two sides, the unit of V."""
    import mt5_account_probe as P
    with io.open(manifest, encoding="utf-8-sig") as f:
        m = json.load(f)
    out = []
    for b in (m.get("bots") if isinstance(m, dict) else m) or []:
        if not (isinstance(b, dict) and b.get("enabled")):
            continue
        with io.open(b["config"], encoding="utf-8-sig") as f:
            cfg = json.load(f)
        login = int(cfg.get("login") or 0)
        if login not in P.DEMO_LOGINS:
            continue
        lots = [float((cfg.get(k) or {}).get("lots") or 0.0) for k in ("settings_buy", "settings_sell")]
        lots = [x for x in lots if x > 0]
        out.append({"name": b.get("name") or os.path.basename(b["config"]), "login": login, "path": cfg.get("terminal_path"), "symbol": str(cfg.get("symbol") or ""),
                    "magic": int(cfg.get("magic") or 0), "base_lot": min(lots) if lots else 0.0})
    return out


def snapshot(bots=None, bars: int = 400, log=print) -> list:
    """The live slice. PURE READ and PASSIVE: a terminal that is not running is not started (scripts/mt5_account_probe.terminal_running), a terminal is attached by its own path one at a time and
    released, only positions_get and copy_rates_from_pos are called (no order, no symbol selection, no setting)."""
    import mt5_account_probe as P
    import MetaTrader5 as mt5                                         # noqa: N813
    bots = bots if bots is not None else live_bots()
    by_path: dict = {}
    for b in bots:
        by_path.setdefault(b["path"], []).append(b)
    out = []
    for path, group in sorted(by_path.items(), key=lambda kv: str(kv[0])):
        if not path or not P.terminal_running(path):
            log("[T-511] терминал не запущен, срез его не поднимает: %s" % path)
            continue
        if not mt5.initialize(path=path):
            log("[T-511] initialize не удался: %s" % (mt5.last_error(),))
            continue
        try:
            pos = mt5.positions_get() or []
            for b in group:
                mine = [p for p in pos if p.symbol == b["symbol"] and int(p.magic) == b["magic"]]
                rates = mt5.copy_rates_from_pos(b["symbol"], mt5.TIMEFRAME_D1, 1, bars)       # start 1: the current day is not complete
                if rates is None or len(rates) < 100 or b["base_lot"] <= 0:
                    log("[T-511] %s: нет баров (%s) или базового лота" % (b["name"], mt5.last_error()))
                    continue
                out.append(dict(snapshot_symbol(b["symbol"], rates, mine, b["base_lot"], name=b["name"]), login=b["login"]))
        finally:
            mt5.shutdown()
    return out


def render_snapshot(rows: list) -> str:
    L = ["%-14s %-9s %7s %9s %4s %-22s %s" % ("бот", "символ", "V", "лотов", "M", "ранги vol/cusum/ticks", "уровень")]
    for r in rows:
        L.append("%-14s %-9s %7.1f %9.2f %4s %-22s %d %s" % (r.get("name", r["symbol"]), r["symbol"], r["V"], r["open_lots"], "-" if r["M"] < 0 else r["M"],
                                                            "/".join("%.0f" % r["ranks"][k] if not np.isnan(r["ranks"][k]) else "-" for k in ("vol", "cusum", "ticks")), r["level"], LEVEL_NAMES.get(r["level"], "нет значения")))
    return "\n".join(L)


def alert_on_change(rows: list, alert=True, state_file: str = STATE_FILE, log=print) -> list:
    """Messages only on a CHANGE to a higher level than the saved one (never per poll); the saved state is rewritten. Returns the messages."""
    try:
        with io.open(state_file, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raw = {}
    old = {}                                                             # T-521 (dw-08 F03): valid JSON of another shape, or a bad value under one key, counts as 'nothing saved' instead of killing the daily slice
    if isinstance(raw, dict):
        for k, v in raw.items():
            try:
                if isinstance(k, str) and not isinstance(v, bool):
                    old[k] = int(v)
            except (TypeError, ValueError):
                continue
    msgs = []
    new = dict(old)                                                      # a bot that was not read today keeps its saved level: its return is not a "rise"
    for r in rows:
        key = r.get("name") or r["symbol"]
        if r["level"] < 0:                                               # T-521 (dw-08 F02): an UNREADABLE slice (level -1) is 'not read today' too: stored, its next readable day would look like a rise and alert again
            continue
        new[key] = r["level"]
        if r["level"] > int(old.get(key, 0)) and r["level"] >= 1:
            msgs.append("Индикатор безопасности: %s (%s) уровень %d (%s): объём книги %.0f единиц, тревог рынка %s из 3." % (key, r["symbol"], r["level"], LEVEL_NAMES[r["level"]], r["V"], "-" if r["M"] < 0 else r["M"]))
    os.makedirs(os.path.dirname(state_file), exist_ok=True)
    tmp = state_file + ".tmp"                                            # T-521 (dw-08 F04): temp file + replace; a kill mid-write used to leave a half file that the next run read as EMPTY and re-alerted every bot
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(new, f)
    os.replace(tmp, state_file)
    if alert and msgs:
        try:
            import stan_alert
            for m in msgs:
                stan_alert.notify("safety_index.py", m, severity="warn")
        except Exception as e:                                           # noqa: BLE001  best effort: an alert must never kill the slice
            log("[T-511] сигнал ассистенту не ушёл: %s" % e)
    return msgs


def log_line(msg: str, path: str = LOG_FILE) -> None:
    """Print and append to the log: the daily run is windowless (pythonw has no stdout), so the log is its only trace."""
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    try:
        print(line)
    except Exception:                                                    # noqa: BLE001  no console under pythonw
        pass
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def run_now(alert: bool = True, bots=None, reader=None, state_file: str = STATE_FILE, log_path: str = LOG_FILE) -> int:
    """One live slice for the scheduler and for the hand: read every enabled demo bot, print the table, log a summary (a line per bot above level 0 and per bot NOT read), message assistant on a rise
    of a level. Exit code 0 - every expected bot was read, 1 - some were not, 2 - none (or the manifest did not load): the daily task must not go quiet looking healthy."""
    def log(msg):
        log_line(msg, log_path)
    try:
        bots = bots if bots is not None else live_bots()
    except Exception as e:                                               # noqa: BLE001  a missing or broken manifest is the loud failure, not an empty slice
        log("[T-511] манифест ботов не прочитан: %r" % (e,))
        return 2
    rows = (reader or snapshot)(bots, log=log)
    print(render_snapshot(rows))
    read = {r.get("name") or r["symbol"] for r in rows}
    missing = [b["name"] for b in bots if b["name"] not in read]
    cnt = [sum(1 for r in rows if r["level"] == k) for k in (0, 1, 2)]
    log("[T-511] срез: прочитано %d из %d ботов, уровни 0/1/2: %d/%d/%d" % (len(rows), len(bots), cnt[0], cnt[1], cnt[2]))
    for r in rows:
        if r["level"] >= 1:
            log("[T-511] %s (%s): уровень %d (%s), объём %.1f единиц, тревог рынка %s из 3" % (r.get("name") or r["symbol"], r["symbol"], r["level"], LEVEL_NAMES[r["level"]], r["V"], "-" if r["M"] < 0 else r["M"]))
    for name in missing:
        log("[T-511] НЕ ПРОЧИТАН: %s" % name)
    for m in alert_on_change(rows, alert=alert, state_file=state_file, log=log):
        log("[T-511] СИГНАЛ: %s" % m)
    return 2 if not rows else (1 if missing else 0)


def self_test() -> int:
    import tempfile
    # the level rule
    assert level_of(63.9, 3) == 0 and level_of(64.0, 1) == 1 and level_of(64.0, 2) == 2 and level_of(500.0, 0) == 1 and level_of(float("nan"), 2) == -1 and level_of(100.0, -1) == -1
    # the market votes are causal and count the three alarms: a quiet random series has about a fifth of the days with a vote, a jump of the range turns votes on within days
    rng_state = np.random.default_rng(11)
    n = 700
    rng = np.abs(rng_state.standard_normal(n)) * 0.3 + 0.6
    ticks = 1000.0 + rng_state.standard_normal(n) * 50.0
    rng[500:530] *= 3.0
    ticks[500:530] *= 2.0
    v_full, r_full = market_votes(rng, ticks)
    v_cut, _r = market_votes(rng[:600], ticks[:600])
    assert np.array_equal(v_full[:600], v_cut), "the votes of the days before the cut must not change"
    assert (v_full[:MIN_H] == -1).all() and v_full[505:528].max() >= 2 and (v_full[130:480] >= 0).all() and (v_full[130:480] >= 2).mean() < 0.25      # the cusum rank is defined from about day 121
    # the history of a cell: a day of damage in a heavy book with two alarms is level 2 and holds the damage
    ep = np.arange(0, 40 * 24, dtype=np.int64) * 3600
    fl = np.zeros(len(ep))
    fl[25 * 24 + 3:25 * 24 + 8] = -300.0                                                         # damage on day 25
    mg = np.full(len(ep), 2.0)
    mg[20 * 24:30 * 24] = 400.0                                                                  # a heavy book on days 20-29 (200 units of the smallest volume, 2.0)
    cell = {"ep": ep, "fl": fl, "mg": mg, "years": 0.2, "bind": int(ep[25 * 24 + 5])}
    days = np.arange(0, 40)
    votes = np.zeros(40, dtype=int)
    votes[24:27] = 3                                                                             # a turbulent market on days 24-26
    h = history_cell(cell, days, votes)
    assert h["event_level"] == 2 and h["episodes"] == 1 and abs(h["episode_len"] - 3.0) < 1e-9, h
    assert h["dmg"][2] > 0.99 and h["share"][2] < 0.15 and h["lift"][2] > 6.0 and h["share"][1] > 0.1, h               # the damage sits in the level-2 days
    assert h["l2_ahead"] is not None and h["base_ahead"] is not None
    # a snapshot of one symbol from synthetic daily bars and two positions
    class P:                                                                                     # noqa: N801
        def __init__(self, volume):
            self.volume = volume
    dt_ = np.dtype([("high", "f8"), ("low", "f8"), ("tick_volume", "f8")])
    bars = np.zeros(400, dtype=dt_)
    bars["high"] = 1.10 + np.abs(rng_state.standard_normal(400)) * 0.002
    bars["low"] = 1.10 - np.abs(rng_state.standard_normal(400)) * 0.002
    bars["tick_volume"] = 5000.0 + rng_state.standard_normal(400) * 100.0
    snap = snapshot_symbol("TST", bars, [P(0.50), P(0.30)], 0.01)
    assert abs(snap["V"] - 80.0) < 1e-9 and snap["M"] in (0, 1, 2, 3) and snap["level"] in (1, 2), snap
    snap0 = snapshot_symbol("TST", bars, [P(0.05)], 0.01)
    assert snap0["level"] == 0 and abs(snap0["V"] - 5.0) < 1e-9
    # the alert fires only on a rise of the level, and the state is saved
    sf = os.path.join(tempfile.mkdtemp(prefix="t511_"), "state.json")
    rows = [dict(snap, level=2), dict(snap0, symbol="T0", name="T0")]
    m1 = alert_on_change(rows, alert=False, state_file=sf)
    m2 = alert_on_change(rows, alert=False, state_file=sf)
    m3 = alert_on_change([dict(snap, level=1), dict(snap0, symbol="T0", name="T0")], alert=False, state_file=sf)
    m4 = alert_on_change([dict(snap, level=2), dict(snap0, symbol="T0", name="T0")], alert=False, state_file=sf)
    assert len(m1) == 1 and "TST" in m1[0] and m2 == [] and m3 == [] and len(m4) == 1, (m1, m2, m3, m4)
    # a bot that was not read today keeps its saved level, so its return at the same level is not a rise
    m5 = alert_on_change([dict(snap0, symbol="T0", name="T0")], alert=False, state_file=sf)
    m6 = alert_on_change([dict(snap, level=2), dict(snap0, symbol="T0", name="T0")], alert=False, state_file=sf)
    assert m5 == [] and m6 == [], (m5, m6)
    # the scheduled slice: exit 0 when every expected bot was read, 1 when some were not, 2 when none or the manifest is broken; the log keeps the summary, the raised levels and the bots not read
    d = tempfile.mkdtemp(prefix="t511_")
    lg, sf3 = os.path.join(d, "log.txt"), os.path.join(d, "state.json")
    got = [dict(snap, level=2), dict(snap0, symbol="T0", name="T0")]
    two = [{"name": "TST", "symbol": "TST"}, {"name": "T0", "symbol": "T0"}]
    three = two + [{"name": "GONE", "symbol": "GONE"}]
    assert run_now(False, two, lambda b, log=None: got, sf3, lg) == 0
    assert run_now(False, three, lambda b, log=None: got, sf3, lg) == 1
    assert run_now(False, three, lambda b, log=None: [], sf3, lg) == 2
    real_live_bots = live_bots

    def broken_manifest(*_a, **_k):
        raise OSError("no manifest")
    globals()["live_bots"] = broken_manifest
    try:
        assert run_now(False, None, lambda b, log=None: got, sf3, lg) == 2
    finally:
        globals()["live_bots"] = real_live_bots
    with io.open(lg, encoding="utf-8") as f:
        txt = f.read()
    assert "прочитано 2 из 2" in txt and "НЕ ПРОЧИТАН: GONE" in txt and "уровень 2" in txt and "прочитано 0 из 3" in txt and "манифест ботов не прочитан" in txt, txt
    # the rendering does not raise on an empty history
    assert "ПРЕДСКАЗАНИЯ T-511" in render_history({"cells": [dict(h, sym="A", era="ours"), dict(h, sym="B", era="early")]})
    print("safety_index self-test: OK")
    return 0


MIN_H = T.MIN_HIST


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--now", action="store_true")
    ap.add_argument("--no-alert", action="store_true")
    ap.add_argument("--legs", default=",".join(T.LEGS))
    ap.add_argument("--write", metavar="PATH")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.history:
        txt = render_history(analyse_history(tuple(x for x in a.legs.split(",") if x)))
        if a.write:
            with io.open(a.write, "w", encoding="utf-8") as f:
                f.write(txt)
        print(txt)
        return 0
    if a.now:
        return run_now(alert=not a.no_alert)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
