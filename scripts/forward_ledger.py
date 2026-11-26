# -*- coding: utf-8 -*-
"""T-589: a ledger of FORWARD predictions for the live demo bots - written BEFORE the week's data, scored after it.

WHY (T-583, 11.10). The project has no frozen, pre-registered forward test: the live bots are static and their twins
repeat them cycle for cycle (24 of 24), but a prediction made before the data and scored after it is nowhere written
down, and nobody counts how often the lab's predictions come true. The arithmetic of power says what a year of
forward evidence can and cannot do (a yearly ratio of 0.8 is told from zero in ~0.65 years, 0.5 in ~1.7, 0.2 in ~10),
so the ledger starts on COUNTS that need no money scale and no waiting: the number of closed cycles of a week and
the depth reached. It refutes a big claim fast and it counts floor events; it is not an edge detector.

WHAT IS WRITTEN. For every enabled bot, once per week and BEFORE the week opens (a record written after the week
start is marked `late` and does not count as frozen), the band of the weekly number of CLOSED CYCLES (the empirical 5th
and 95th percentile of that number over the weeks of the bot's pair in its STATIC TWIN, run_catalog/T556_TWIN_<PAIR>/
twin.json.gz, 4 years on our tape) and the probability that a cycle active in the week reaches 12 or more positions
(the share of twin weeks in which one did). The set the bot trades is fingerprinted (sha256 of its family file) and
compared with the twin's: a different set is stated, not hidden (Alfa bots use the Robo twin of the pair: spreads and
the set differ, so their band is approximate).

WHAT IS SCORED. After the week: the cycles the bot closed (the reset-safe sum of the increments of the heartbeat
counter `c` of both sides, 5-minute granularity) against the band (a HIT inside it, inclusive), and the number of UP-crossings of 12
open positions on one side between two heartbeats (a DEPTH EVENT is a week with at least one: a deep cycle that was
not there before; a cycle that hangs from a previous week is a state, not an event, and is only reported as max_depth). A week with fewer than 12 heartbeats is
not scored (the bot was off). The report counts hits against the 90% the band is built for, and depth events against
the sum of the predicted weekly probabilities of a new deep cycle (the share of twin weeks in which one was opened).

    python -X utf8 scripts/forward_ledger.py --write            # Sunday evening, before the market opens
    python -X utf8 scripts/forward_ledger.py --score            # after a week has passed
    python -X utf8 scripts/forward_ledger.py --report
    python -X utf8 scripts/forward_ledger.py --self-test
"""
# table:ok - a monitoring ledger of live demo bots, no arms and no verdict
from __future__ import annotations

import argparse
import datetime as dt
import glob
import gzip
import hashlib
import io
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEDGER = os.path.join(ROOT, "docs", "data", "forward_ledger.jsonl")
DEPTH_EVENT = 12            # positions on one side
MIN_HEARTBEATS = 12         # a week with fewer heartbeats is not scored
WEEK_S = 7 * 86400
BAND_LO, BAND_HI = 0.05, 0.95


# --- the twin's weekly statistics ---------------------------------------------------------------------------

def parse_iso(s: str) -> float:
    """Epoch seconds of 'YYYY-MM-DDTHH:MM:SS[.ffffff]' read as UTC (the twin keeps the tape's own clock; the week
    boundary may be off by the server offset, which is hours against a week)."""
    s = s.split(".")[0]
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()


def monday_of(t: float) -> float:
    """Epoch of the Monday 00:00 (UTC) at or before t."""
    day = int(t // 86400)
    wd = (day + 3) % 7                       # 1970-01-01 was a Thursday: Monday = 0
    return float((day - wd) * 86400)


def twin_weekly(cycles: list) -> dict:
    """Weekly statistics of closed cycles and of depth from a twin's cycle list.

    cycles: dicts with open_time, close_time (None while open) and levels. The weeks are the Monday-aligned weeks
    strictly between the first and the last cycle (the partial first and last week are dropped)."""
    rows = []
    for c in cycles:
        o = parse_iso(c["open_time"])
        cl = parse_iso(c["close_time"]) if c.get("close_time") else None
        rows.append((o, cl, int(c["levels"])))
    if not rows:
        raise ValueError("no cycles")
    t0 = min(r[0] for r in rows)
    t1 = max((r[1] if r[1] is not None else r[0]) for r in rows)
    w0 = monday_of(t0) + WEEK_S
    w1 = monday_of(t1)
    weeks = []
    w = w0
    while w < w1:
        weeks.append(w)
        w += WEEK_S
    if len(weeks) < 8:
        raise ValueError("fewer than 8 full weeks")
    nw = len(weeks)
    counts = [0] * nw
    depths = [0] * nw
    newdeep = [0] * nw
    for o, cl, lv in rows:
        oi = int((o - w0) // WEEK_S)
        if 0 <= oi < nw and lv >= DEPTH_EVENT:
            newdeep[oi] += 1                                   # a deep cycle is counted in the week it was OPENED
        if cl is not None:
            ci = int((monday_of(cl) - w0) // WEEK_S)
            if 0 <= ci < nw:
                counts[ci] += 1
        end = cl if cl is not None else t1
        lo = max(0, int((o - w0) // WEEK_S))
        hi = min(nw - 1, int((end - w0) // WEEK_S))
        for i in range(lo, hi + 1):
            if lv > depths[i]:
                depths[i] = lv
    n = len(counts)
    mean = sum(counts) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in counts) / n)
    srt = sorted(counts)

    def quant(q: float) -> float:
        pos = q * (n - 1)
        lo = int(math.floor(pos))
        hi = int(math.ceil(pos))
        return srt[lo] + (srt[hi] - srt[lo]) * (pos - lo)

    return dict(weeks=n, cycles_mean=mean, cycles_sd=sd, cycles_p5=int(math.floor(quant(BAND_LO))), cycles_p95=int(math.ceil(quant(BAND_HI))),
                p_depth=sum(1 for d in depths if d >= DEPTH_EVENT) / n, depth_median=sorted(depths)[n // 2],
                p_new_depth=sum(1 for x in newdeep if x > 0) / n, new_depth_mean=sum(newdeep) / n)


def find_twin(pair: str, root: str = ROOT) -> str | None:
    p = os.path.join(root, "run_catalog", "T556_TWIN_%s" % pair, "twin.json.gz")
    return p if os.path.exists(p) else None


def load_twin(path: str) -> dict:
    with gzip.open(path, "rb") as f:
        return json.load(io.TextIOWrapper(f, encoding="utf-8"))


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with io.open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


# --- predictions ----------------------------------------------------------------------------------------------

def predictions(week: float, bots: list, now: float, twins: dict | None = None) -> list:
    """One record per bot with a twin. `bots`: [{name, broker, pair, family_sha}]; `twins`: pair -> loaded twin document
    (loaded from run_catalog when not given)."""
    out = []
    cache: dict = {}
    for b in bots:
        pair = b["pair"]
        if pair not in cache:
            doc = (twins or {}).get(pair)
            if doc is None:
                path = find_twin(pair)
                doc = load_twin(path) if path else None
            cache[pair] = (twin_weekly(doc["payload"]["cycles"]), doc["twin"].get("family_sha256"), doc.get("window")) if doc else None
        if cache[pair] is None:
            out.append(dict(kind="skip", week=week_label(week), bot=b["name"], broker=b["broker"], pair=pair, note="no twin for this pair"))
            continue
        st, twin_sha, window = cache[pair]
        out.append(dict(kind="pred", week=week_label(week), written=now, late=bool(now >= week), bot=b["name"], broker=b["broker"], pair=pair,
                        family_sha=b.get("family_sha"), exact_twin=bool(b.get("family_sha") and twin_sha and b["family_sha"] == twin_sha),
                        cycles_mean=round(st["cycles_mean"], 3), cycles_sd=round(st["cycles_sd"], 3), cycles_p5=st["cycles_p5"], cycles_p95=st["cycles_p95"],
                        p_depth=round(st["p_depth"], 4), depth_median=st["depth_median"], p_new_depth=round(st["p_new_depth"], 4),
                        new_depth_mean=round(st["new_depth_mean"], 4), twin_weeks=st["weeks"], twin_window=window))
    return out


def week_label(week: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(week))


# --- the ledger file -------------------------------------------------------------------------------------------

def read_ledger(path: str = LEDGER) -> list:
    out = []
    if not os.path.exists(path):
        return out
    with io.open(path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if ln:
                out.append(json.loads(ln))
    return out


def append_records(recs: list, path: str = LEDGER) -> int:
    """Append the records whose (kind, week, bot) is not in the ledger yet; returns how many were written."""
    have = {(r["kind"], r["week"], r["bot"]) for r in read_ledger(path)}
    new = [r for r in recs if (r["kind"], r["week"], r["bot"]) not in have]
    if new:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "a", encoding="utf-8", newline="") as f:
            for r in new:
                f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    return len(new)


# --- observations -----------------------------------------------------------------------------------------------

def observe(hb: list, t0: float, t1: float) -> dict | None:
    """Closed cycles and the deepest side of a bot in [t0, t1) from its heartbeats (dicts as live_weekly.parse_heartbeats
    returns them). None when there are fewer than MIN_HEARTBEATS."""
    sel = [h for h in hb if t0 <= h["t"] < t1]
    if len(sel) < MIN_HEARTBEATS:
        return None
    cycles = 0
    new_deep = 0
    prev = None
    prev_h = None
    for h in sel:
        c = h["cyc_long"] + h["cyc_short"]
        if prev is not None:
            d = c - prev
            cycles += d if d >= 0 else c            # a restart resets the counter: what is counted since is new
        prev = c
        if prev_h is not None:
            for side in ("open_long", "open_short"):
                if prev_h[side] < DEPTH_EVENT <= h[side]:
                    new_deep += 1                   # an UP-crossing of the threshold: a deep cycle that was not there before
        prev_h = h
    return dict(cycles=cycles, new_deep=new_deep, max_depth=max(max(h["open_long"], h["open_short"]) for h in sel), heartbeats=len(sel))


def score(pred: dict, obs: dict | None) -> dict:
    """The scored record of one prediction."""
    base = dict(kind="obs", week=pred["week"], bot=pred["bot"], broker=pred["broker"], pair=pred["pair"])
    if obs is None:
        base.update(scored=False, note="fewer than %d heartbeats" % MIN_HEARTBEATS)
        return base
    base.update(scored=True, cycles=obs["cycles"], max_depth=obs["max_depth"], new_deep=obs["new_deep"], heartbeats=obs["heartbeats"],
                hit=bool(pred["cycles_p5"] <= obs["cycles"] <= pred["cycles_p95"]), depth_event=bool(obs["new_deep"] >= 1),
                frozen=not pred.get("late", False))
    return base


def report(recs: list) -> str:
    preds = {(r["week"], r["bot"]): r for r in recs if r["kind"] == "pred"}
    obs = [r for r in recs if r["kind"] == "obs" and r.get("scored")]
    L = []
    L.append("ЖУРНАЛ ПРОГНОЗОВ ВПЕРЁД (scripts/forward_ledger.py): прогнозов %d, оценено %d, пропущено без двойника %d" % (
        len(preds), len(obs), sum(1 for r in recs if r["kind"] == "skip")))
    if not obs:
        L.append("   оценённых недель ещё нет")
        return "\n".join(L) + "\n"
    hits = sum(1 for o in obs if o["hit"])
    ev = sum(1 for o in obs if o["depth_event"])
    exp_ev = sum(preds[(o["week"], o["bot"])]["p_new_depth"] for o in obs if (o["week"], o["bot"]) in preds)
    L.append("   циклы в полосе 5-95%%: %d из %d (%.0f%%; полоса строится на 90%%)" % (hits, len(obs), 100.0 * hits / len(obs)))
    L.append("   недель с новым глубоким циклом (переход через %d позиций на стороне вверх): %d, ожидалось по прогнозам %.1f" % (DEPTH_EVENT, ev, exp_ev))
    frozen = sum(1 for o in obs if o.get("frozen"))
    L.append("   из оценённых записаны ДО недели: %d из %d" % (frozen, len(obs)))
    bots = sorted({o["bot"] for o in obs})
    for b in bots:
        ob = [o for o in obs if o["bot"] == b]
        L.append("   %-22s недель %2d, в полосе %2d, событий глубины %d" % (b, len(ob), sum(1 for o in ob if o["hit"]), sum(1 for o in ob if o["depth_event"])))
    return "\n".join(L) + "\n"


def week_epoch(label: str) -> float:
    """Epoch seconds of the Monday 00:00 UTC named by a ledger label 'YYYY-MM-DD'."""
    return dt.datetime.strptime(label, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp()


def due_actions(recs: list, now: float) -> list:
    """What the ledger needs from a person or the cron at `now` (T-589): a list of texts, empty when it is up to date.
    * the coming week has no prediction and starts within 72 hours: write it BEFORE the market opens (a record written after the start is marked late and does not count as frozen);
    * a week whose end has passed has predictions without a scored record: score it;
    * the current week and the weeks before it have no prediction at all: one missed week is said, TWO IN A ROW are the failure of the process (the kill condition of predict_1011s)."""
    preds = [r for r in recs if r["kind"] == "pred"]
    weeks = {r["week"] for r in preds}
    done = {(r["week"], r["bot"]) for r in recs if r["kind"] == "obs"}
    out = []
    coming = monday_of(now) + WEEK_S
    hours = (coming - now) / 3600.0
    if week_label(coming) not in weeks and hours <= 72.0:
        out.append("прогноз на неделю %s не записан, до её начала %.0f ч: python -X utf8 scripts/forward_ledger.py --write (запись после начала недели не заморожена)" % (week_label(coming), hours))
    pend = sorted({p["week"] for p in preds if (p["week"], p["bot"]) not in done and week_epoch(p["week"]) + WEEK_S <= now})
    if pend:
        out.append("неделя %s закончилась, оценки нет: python -X utf8 scripts/forward_ledger.py --score" % ", ".join(pend))
    if weeks:
        first = min(week_epoch(w) for w in weeks)
        missed, w = [], monday_of(now)
        while w > first and week_label(w) not in weeks:
            missed.append(week_label(w))
            w -= WEEK_S
        if len(missed) >= 2:
            out.append("СБОЙ ПРОЦЕССА: %d недели подряд без прогноза (%s); убивающее условие predict_1011s: открыть как сбой" % (len(missed), ", ".join(reversed(missed))))
        elif missed:
            out.append("неделя %s началась без прогноза (запись теперь не заморожена: --write --allow-late пометит её late)" % missed[0])
    return out


def forecast_vs_fact(recs: list, week: str | None = None) -> str:
    """The 'forecast / fact' block of the weekly report of the live demo accounts (T-589 accept 3): per bot the band of weekly closed cycles that was written BEFORE the week against what the bot
    did, the probability of a new deep cycle against what happened; the latest scored week unless `week` is given, then the totals of the whole ledger."""
    preds = {(r["week"], r["bot"]): r for r in recs if r["kind"] == "pred"}
    obs = [r for r in recs if r["kind"] == "obs" and r.get("scored")]
    L = ["ПРОГНОЗ / ФАКТ (журнал прогнозов вперёд T-589, docs/data/forward_ledger.jsonl; прогноз записан ДО недели из статичного двойника)"]
    if not preds:
        L.append("   журнал пуст")
        return "\n".join(L) + "\n"
    if week is None and obs:
        week = max(o["week"] for o in obs)
    rows = sorted((o for o in obs if o["week"] == week and (o["week"], o["bot"]) in preds), key=lambda o: o["bot"])
    if not rows:
        last = max(p["week"] for p in preds.values())
        L.append("   оценённых недель ещё нет; последний прогноз записан на неделю %s (%d ботов); оценка идёт после конца недели: python -X utf8 scripts/forward_ledger.py --score" % (
            last, sum(1 for p in preds.values() if p["week"] == last)))
        return "\n".join(L) + "\n"
    L.append("   неделя %s: бот, полоса циклов за неделю (5-95%% двойника), факт, попадание, вероятность нового цикла на %d+ позиций, факт" % (week, DEPTH_EVENT))
    for o in rows:
        p = preds[(o["week"], o["bot"])]
        L.append("   %-22s %3d..%-3d  факт %3d  %-8s  p %.3f  %s%s" % (o["bot"], p["cycles_p5"], p["cycles_p95"], o["cycles"], "в полосе" if o["hit"] else "МИМО", p["p_new_depth"],
                                                                      "событие ДА" if o["depth_event"] else "события нет", "" if o.get("frozen") else "  (запись поздняя, не заморожена)"))
    L.append("   всего по журналу: " + report(recs).split("\n")[0])
    return "\n".join(L) + "\n"


# --- the live side ----------------------------------------------------------------------------------------------

def live_bots() -> list:
    """[{name, broker, pair, family_sha, state_dir}] of the enabled bots."""
    import live_pause as LP
    import live_weekly as LW
    out = []
    for b in LP.enabled_bots():
        with io.open(b["config"], encoding="utf-8-sig") as f:
            cfg = json.load(f)
        broker = LW.BOOK_OF_LOGIN.get(b["login"])
        if not broker:
            continue
        out.append(dict(name=b["name"], broker=broker, pair=str(cfg.get("symbol") or "")[:6].upper(), family_sha=sha256_file(b["config"]), state_dir=b["state_dir"]))
    return out


def cmd_write(now: float, allow_late: bool, week_arg: str = "", bots: list | None = None, twins: dict | None = None, path: str = LEDGER) -> int:
    bots = bots if bots is not None else live_bots()
    if week_arg:
        week = dt.datetime.strptime(week_arg, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp()
        if monday_of(week) != week:
            print("ОТКАЗ: --week должна быть понедельником")
            return 2
    else:
        week = monday_of(now) + WEEK_S                # the coming Monday 00:00 UTC
    recs = predictions(week, bots, now, twins=twins)
    if any(r.get("late") for r in recs) and not allow_late:
        print("ОТКАЗ: запись позже начала недели не заморожена (--allow-late пометит её late)")
        return 2
    n = append_records(recs, path)
    print("записано %d из %d записей на неделю %s" % (n, len(recs), week_label(week)))
    return 0


def heartbeats_of(bot: dict, since: float) -> list:
    """The heartbeats of a bot from its alerts.log (the live reader; the self-test injects its own)."""
    import live_weekly as LW
    return LW.parse_heartbeats(LW.read_tail(os.path.join(bot["state_dir"], "alerts.log")), since)


def cmd_score(now: float, path: str = LEDGER, bots: list | None = None, reader=heartbeats_of) -> int:
    recs = read_ledger(path)
    preds = [r for r in recs if r["kind"] == "pred"]
    done = {(r["week"], r["bot"]) for r in recs if r["kind"] == "obs"}
    bots = {b["name"]: b for b in (bots if bots is not None else live_bots())}
    new = []
    for p in preds:
        if (p["week"], p["bot"]) in done:
            continue
        t0 = dt.datetime.strptime(p["week"], "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp()
        t1 = t0 + WEEK_S
        if now < t1:
            continue
        b = bots.get(p["bot"])
        hb = reader(b, t0 - 1) if b else []
        new.append(score(p, observe(hb, t0, t1)))
    n = append_records(new, path)
    print("оценено %d записей" % n)
    return 0


# --- the self-test ----------------------------------------------------------------------------------------------

def _st_cycles(weeks: int, per_week: int, deep_week: int | None):
    """A synthetic twin cycle list: `per_week` cycles closed in every week starting at 2022-06-06 (a Monday); the cycle
    opened in week `deep_week` reaches 13 levels and stays open one week longer."""
    out = []
    base = dt.datetime(2022, 6, 6, 12, 0, 0, tzinfo=dt.timezone.utc).timestamp()
    for w in range(weeks):
        for k in range(per_week):
            o = base + w * WEEK_S + k * 3600
            c = o + 1800
            lv = 13 if (deep_week is not None and w == deep_week and k == 0) else 1
            if lv == 13:
                c = o + WEEK_S + 3600
            out.append({"open_time": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(o)), "close_time": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(c)), "levels": lv})
    return out


def _st_hb(t0: float, n: int, step: float, cyc0: int, per_hb: int, depth: int) -> list:
    return [dict(t=t0 + i * step, open_long=depth if i == n - 1 else 1, open_short=0, cyc_long=cyc0 + i * per_hb, cyc_short=0, realized=0.0, balance=0.0, equity=0.0, free=0.0) for i in range(n)]


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    # time helpers: 2026-10-12 is a Monday
    mon = dt.datetime(2026, 10, 12, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp()
    check(monday_of(mon) == mon and monday_of(mon + 6 * 86400 + 86399) == mon and monday_of(mon - 1) == mon - WEEK_S, "monday_of")
    check(week_label(mon) == "2026-10-12" and parse_iso("2026-10-12T00:00:00.123456") == mon and parse_iso("2026-10-12T01:00:01") == mon + 3601, "labels and iso")
    # the twin statistics of a perfectly regular synthetic twin: 5 cycles a week, one deep cycle in week 10
    cy = _st_cycles(30, 5, 10)
    bots_probe = [dict(name="FAM_P", broker="robo", pair="EURCAD", family_sha="x")]
    st = twin_weekly(cy)
    check(st["weeks"] >= 25 and abs(st["cycles_mean"] - 5.0) < 0.5, "twin weekly mean %r" % (st,))
    check(st["cycles_p5"] <= 5 <= st["cycles_p95"] and st["cycles_p5"] >= 3, "band around 5 %r" % (st,))
    check(2 / st["weeks"] - 1e-9 <= st["p_depth"] <= 3 / st["weeks"] + 1e-9, "the deep cycle spans two weeks: p_depth %r" % (st["p_depth"],))
    check(twin_weekly(_st_cycles(30, 5, None))["p_depth"] == 0.0 and twin_weekly(_st_cycles(30, 5, None))["depth_median"] == 1, "no deep cycle, no depth probability")
    check(abs(st["p_new_depth"] - 1 / st["weeks"]) < 1e-12 and abs(st["new_depth_mean"] - 1 / st["weeks"]) < 1e-12, "one deep cycle opened in one week: %r" % (st,))
    check(twin_weekly(_st_cycles(30, 5, None))["p_new_depth"] == 0.0 and twin_weekly(_st_cycles(30, 5, None))["new_depth_mean"] == 0.0, "no deep cycle opened")
    check("p_new_depth" in predictions(mon, bots_probe, mon - 1, twins={"EURCAD": {"payload": {"cycles": cy}, "twin": {"family_sha256": "x"}, "window": None}})[0], "the prediction carries the new-deep probability")
    check(twin_weekly(_st_cycles(30, 5, None))["cycles_sd"] < 1.0 and twin_weekly(_st_cycles(30, 3, None))["cycles_p95"] <= 4, "sd and band follow the rate")
    try:
        twin_weekly(_st_cycles(5, 5, None))
        check(False, "a short twin must be refused")
    except ValueError:
        pass
    try:
        twin_weekly([])
        check(False, "an empty twin must be refused")
    except ValueError:
        pass
    # predictions: a bot with a twin gets a record, a bot without one a skip; the exact-twin flag follows the fingerprint
    twin_doc = {"payload": {"cycles": cy}, "twin": {"family_sha256": "abc"}, "window": ["2022-06-01", "2026-07-15"]}
    bots = [dict(name="FAM_A", broker="robo", pair="EURCAD", family_sha="abc"), dict(name="FAM_B", broker="alfa", pair="EURCAD", family_sha="zzz"), dict(name="FAM_C", broker="alfa", pair="AUDNZD", family_sha="q")]
    global find_twin
    real_find = find_twin
    find_twin = lambda pair, root=ROOT: None                  # no twin directory is consulted by the self-test
    try:
        pr = predictions(mon, bots, mon - 3600, twins={"EURCAD": twin_doc})
    finally:
        find_twin = real_find
    check(pr[2]["kind"] == "skip" and pr[2]["bot"] == "FAM_C", "a pair without a twin is skipped, not guessed")
    check([r["kind"] for r in pr[:2]] == ["pred", "pred"] and pr[0]["exact_twin"] is True and pr[1]["exact_twin"] is False, "exact twin flag %r" % ([(r["kind"], r.get("exact_twin")) for r in pr],))
    check(all(r["late"] is False for r in pr[:2]) and pr[0]["week"] == "2026-10-12" and pr[0]["twin_weeks"] == st["weeks"], "frozen before the week")
    late = predictions(mon, bots[:1], mon + 1, twins={"EURCAD": twin_doc})
    check(late[0]["late"] is True, "a record written after the week start is late")
    # the ledger file: idempotent append, read back
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        lp = os.path.join(tmp, "sub", "ledger.jsonl")
        check(append_records(pr[:2], lp) == 2 and append_records(pr[:2], lp) == 0 and len(read_ledger(lp)) == 2, "append is idempotent")
        check(read_ledger(os.path.join(tmp, "nothing.jsonl")) == [], "a missing ledger reads empty")
        check(append_records([dict(kind="obs", week="2026-10-12", bot="FAM_A", scored=False)], lp) == 1 and len(read_ledger(lp)) == 3, "a different kind of the same week and bot is a new record")
    # observations: the reset-safe increment sum, the depth, the up-crossings, the window and the minimum of heartbeats
    hb = _st_hb(mon, 20, 300.0, 100, 1, 12)
    ob = observe(hb, mon, mon + WEEK_S)
    check(ob == dict(cycles=19, new_deep=1, max_depth=12, heartbeats=20), "observe %r" % (ob,))
    check(observe(hb[:11], mon, mon + WEEK_S) is None and observe(hb[:12], mon, mon + WEEK_S)["heartbeats"] == 12, "the minimum number of heartbeats")
    check(observe(hb, mon + 5 * 300.0, mon + WEEK_S)["heartbeats"] == 15 and observe(hb, mon, mon + 12 * 300.0)["heartbeats"] == 12 and observe(hb, mon, mon + 11 * 300.0) is None, "the window is half open [t0, t1)")
    rs = _st_hb(mon, 20, 300.0, 100, 1, 3)
    for i in range(10, 20):
        rs[i]["cyc_long"] = i - 10                       # the counter restarts at heartbeat 10
    ob2 = observe(rs, mon, mon + WEEK_S)
    check(ob2["cycles"] == 9 + 0 + 9 and ob2["new_deep"] == 0, "restart: 9 increments before, the new count 0 at the restart, 9 after: %r" % (ob2,))
    shorts = _st_hb(mon, 15, 60.0, 0, 0, 1)
    for h in shorts:
        h["open_long"], h["open_short"] = 2, 7
    check(observe(shorts, mon, mon + WEEK_S)["max_depth"] == 7, "the deeper of the two sides counts")
    # the up-crossings of 12 positions: the first heartbeat is a state, 11 -> 12 counts, 12 -> 13 does not, both sides count
    def depth_run(longs, shorts_):
        seq = _st_hb(mon, len(longs), 60.0, 0, 0, 1)
        for h, lo_, sh_ in zip(seq, longs, shorts_):
            h["open_long"], h["open_short"] = lo_, sh_
        return seq
    z = [0] * 14
    check(observe(depth_run([1, 12, 12, 1, 12, 12, 12, 12, 1, 1, 1, 1, 1, 1], z), mon, mon + WEEK_S)["new_deep"] == 2, "two crossings of an alternating run")
    check(observe(depth_run([12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12], z), mon, mon + WEEK_S)["new_deep"] == 0, "a cycle that hangs from before is a state, not an event")
    check(observe(depth_run([11, 12, 13, 14, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1], z), mon, mon + WEEK_S)["new_deep"] == 1, "11 to 12 counts once, 12 to 13 does not")
    check(observe(depth_run([1, 12] + [1] * 12, [1, 12] + [1] * 12), mon, mon + WEEK_S)["new_deep"] == 2, "both sides crossing at once count twice")
    check(observe(depth_run([1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 12, 1, 1], [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]), mon, mon + WEEK_S)["new_deep"] == 1, "a crossing at the 11th heartbeat")
    # scoring: inside the band inclusive; a depth event is a NEW deep cycle, not a deep state
    p0 = dict(week="2026-10-12", bot="FAM_A", broker="robo", pair="EURCAD", cycles_p5=3, cycles_p95=8, p_new_depth=0.1, late=False)
    o = lambda c, nd, md=12: dict(cycles=c, new_deep=nd, max_depth=md, heartbeats=20)
    check(score(p0, o(3, 0))["hit"] is True and score(p0, o(8, 0))["hit"] is True, "band edges are inclusive")
    check(score(p0, o(2, 0))["hit"] is False and score(p0, o(9, 0))["hit"] is False, "outside the band is a miss")
    check(score(p0, o(5, 1))["depth_event"] is True and score(p0, o(5, 0, 13))["depth_event"] is False and score(p0, o(5, 3))["new_deep"] == 3, "a new deep cycle is the event, a deep state is not")
    check(score(p0, None)["scored"] is False and score(dict(p0, late=True), o(5, 0))["frozen"] is False and score(p0, o(5, 0))["frozen"] is True, "unscored and late records")
    sc = score(p0, o(5, 0, 9))
    check(sc["cycles"] == 5 and sc["max_depth"] == 9 and sc["heartbeats"] == 20 and sc["week"] == "2026-10-12" and sc["bot"] == "FAM_A" and sc["kind"] == "obs", "scored record fields")
    # the report
    recs = [dict(p0, kind="pred", p_new_depth=0.25), dict(p0, kind="pred", bot="FAM_B", p_new_depth=0.25), score(p0, o(5, 1)), score(dict(p0, bot="FAM_B"), o(20, 0, 1)), dict(kind="skip", week="2026-10-12", bot="FAM_C")]
    txt = report(recs)
    check("прогнозов 2, оценено 2, пропущено без двойника 1" in txt and "в полосе 5-95%: 1 из 2 (50%" in txt and "недель с новым глубоким циклом (переход через 12 позиций на стороне вверх): 1, ожидалось по прогнозам 0.5" in txt, "report text %r" % (txt,))
    check("FAM_A" in txt and "недель  1, в полосе  1, событий глубины 1" in txt and "записаны ДО недели: 2 из 2" in txt, "report per bot")
    check("оценённых недель ещё нет" in report([dict(p0, kind="pred")]), "report without scored weeks")
    # ---- a hand-made twin with known weekly counts: every statistic is computed by hand ----
    M0 = dt.datetime(2022, 6, 6, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp()          # a Monday
    iso = lambda x: time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(x))
    counts = {1: 3, 2: 5, 3: 4, 4: 6, 5: 2, 6: 7, 7: 5, 8: 4, 9: 3, 10: 5}
    hand = [{"open_time": iso(M0 + 3600), "close_time": iso(M0 + 7200), "levels": 1}]                      # week 0: partial, dropped
    for j, n_ in counts.items():
        for k in range(n_ - (1 if j == 5 else 0)):                                                       # week 5 also closes the long cycle
            o = M0 + j * WEEK_S + 3600 * (k + 1)
            hand.append({"open_time": iso(o), "close_time": iso(o + 600), "levels": 15 if (j == 8 and k == 0) else 1})
    hand.append({"open_time": iso(M0 + 3 * WEEK_S + 86400), "close_time": iso(M0 + 5 * WEEK_S + 86400), "levels": 12})      # opened in week 3, closed in week 5
    hand.append({"open_time": iso(M0 + 11 * WEEK_S + 3600), "close_time": iso(M0 + 11 * WEEK_S + 7200), "levels": 1})     # week 11: partial, dropped
    hs = twin_weekly(hand)
    check(hs["weeks"] == 10, "ten full weeks: %r" % (hs["weeks"],))
    check(abs(hs["cycles_mean"] - 4.4) < 1e-12 and abs(hs["cycles_sd"] - math.sqrt(2.04)) < 1e-12, "mean and sd by hand: %r %r" % (hs["cycles_mean"], hs["cycles_sd"]))
    check(hs["cycles_p5"] == 2 and hs["cycles_p95"] == 7, "band by hand: %r %r" % (hs["cycles_p5"], hs["cycles_p95"]))
    check(abs(hs["p_new_depth"] - 0.2) < 1e-12 and abs(hs["new_depth_mean"] - 0.2) < 1e-12, "deep cycles OPENED in weeks 3 and 8: %r" % (hs,))
    check(abs(hs["p_depth"] - 0.4) < 1e-12 and hs["depth_median"] == 1, "deep ACTIVE weeks 3, 4, 5 and 8: %r" % (hs,))
    # the same twin with one more deep cycle opened in week 10 and still open (no close time)
    open_tail = hand[:-1] + [{"open_time": iso(M0 + 10 * WEEK_S + 3600), "close_time": None, "levels": 14}, hand[-1]]
    ho = twin_weekly(open_tail)
    check(abs(ho["p_new_depth"] - 0.3) < 1e-12 and abs(ho["p_depth"] - 0.5) < 1e-12, "an open deep cycle counts from its opening week: %r" % (ho,))
    # interpolated quantiles: twelve weeks 1, 2, ..., 12 closed cycles -> p5 pos 0.55, p95 pos 10.45
    lin = [{"open_time": iso(M0 + 3600), "close_time": iso(M0 + 7200), "levels": 1}]
    for j in range(1, 13):
        for k in range(j):
            o = M0 + j * WEEK_S + 3600 * (k + 1)
            lin.append({"open_time": iso(o), "close_time": iso(o + 600), "levels": 1})
    lin.append({"open_time": iso(M0 + 13 * WEEK_S + 3600), "close_time": iso(M0 + 13 * WEEK_S + 7200), "levels": 1})
    ls = twin_weekly(lin)
    check(ls["weeks"] == 12 and ls["cycles_p5"] == 1 and ls["cycles_p95"] == 12 and abs(ls["cycles_mean"] - 6.5) < 1e-12, "linear counts: %r" % (ls,))
    # ---- the commands, with injected bots, twins, ledger path and heartbeat reader ----
    import contextlib
    with tempfile.TemporaryDirectory() as tmp2:
        lp2 = os.path.join(tmp2, "l.jsonl")
        bots2 = [dict(name="FAM_A", broker="robo", pair="EURCAD", family_sha="abc", state_dir=tmp2)]
        tw2 = {"EURCAD": twin_doc}
        def run_write(now_, allow, week_arg=""):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_ = cmd_write(now_, allow, week_arg, bots=bots2, twins=tw2, path=lp2)
            return rc_, buf.getvalue()
        rc1, o1 = run_write(mon - 3600, False)
        check(rc1 == 0 and "записано 1 из 1 записей на неделю 2026-10-12" in o1, "first write: %r" % (o1,))
        rc2, o2 = run_write(mon - 3000, False)
        check(rc2 == 0 and "записано 0 из 1" in o2 and len(read_ledger(lp2)) == 1, "a second write adds nothing: %r" % (o2,))
        rc3, o3 = run_write(mon + 10, False, "2026-10-12")
        check(rc3 == 2 and "ОТКАЗ" in o3 and "не заморожена" in o3 and len(read_ledger(lp2)) == 1, "a late write is refused: %r" % (o3,))
        rc4, o4 = run_write(mon + 10, True, "2026-10-12")
        check(rc4 == 0 and "записано 0 из 1" in o4, "a late write of an existing week adds nothing")
        rc5, o5 = run_write(mon - 3600, False, "2026-10-13")
        check(rc5 == 2 and "понедельником" in o5, "a week that is not a Monday is refused: %r" % (o5,))
        rc6, o6 = run_write(mon + 10, True, "2026-10-19")
        check(rc6 == 0 and "записано 1 из 1 записей на неделю 2026-10-19" in o6, "an explicit future week: %r" % (o6,))
        led = read_ledger(lp2)
        check([(r["week"], r["late"]) for r in led] == [("2026-10-12", False), ("2026-10-19", False)], "ledger content %r" % ([(r["week"], r.get("late")) for r in led],))
        # a late record for a new week is kept and marked
        rc7, o7 = run_write(mon + 8 * 86400, True, "2026-10-19")
        check(rc7 == 0 and "записано 0 из 1" in o7, "the same week again adds nothing")
        seen = []
        hbw = _st_hb(mon + 3600, 20, 300.0, 100, 1, 3)
        def reader(b, since):
            seen.append((b["name"], since))
            return hbw
        def run_score(now_):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                cmd_score(now_, path=lp2, bots=bots2, reader=reader)
            return buf.getvalue()
        check("оценено 0" in run_score(mon + WEEK_S - 10) and seen == [], "a week that has not ended is not scored")
        o8 = run_score(mon + WEEK_S + 10)
        check("оценено 1" in o8 and seen == [("FAM_A", mon - 1)], "the week that has ended is scored with since = start - 1: %r %r" % (o8, seen))
        obs = [r for r in read_ledger(lp2) if r["kind"] == "obs"]
        check(len(obs) == 1 and obs[0]["scored"] is True and obs[0]["cycles"] == 19 and obs[0]["week"] == "2026-10-12" and obs[0]["frozen"] is True, "scored record %r" % (obs,))
        check("оценено 0" in run_score(mon + WEEK_S + 20) and len([r for r in read_ledger(lp2) if r["kind"] == "obs"]) == 1, "a scored week is not scored twice")
        # a bot that is no longer enabled is not scored from heartbeats: an unscored record
        buf9 = io.StringIO()
        with contextlib.redirect_stdout(buf9):
            cmd_score(mon + 2 * WEEK_S + 10, path=lp2, bots=[], reader=reader)
        o9 = [r for r in read_ledger(lp2) if r["kind"] == "obs" and r["week"] == "2026-10-19"]
        check(len(o9) == 1 and o9[0]["scored"] is False, "a bot without a manifest entry gives an unscored record: %r" % (o9,))
        # main: the report goes through the injected ledger path, no arguments print the help
        buf10 = io.StringIO()
        with contextlib.redirect_stdout(buf10):
            rc10 = main(["--report"], path=lp2)
        check(rc10 == 0 and "прогнозов 2, оценено 1" in buf10.getvalue(), "main --report: %r" % (buf10.getvalue(),))
        buf11 = io.StringIO()
        with contextlib.redirect_stdout(buf11):
            rc11 = main([], path=lp2)
        check(rc11 == 0 and "usage" in buf11.getvalue(), "main without arguments prints the help")
        before = len(read_ledger(lp2))
        with open(lp2, "a", encoding="utf-8") as fh:
            fh.write("\n\n")
        check(before == 4 and len(read_ledger(lp2)) == before, "blank lines of the ledger are skipped: %d" % len(read_ledger(lp2)))
    # ---- T-589 accept 3: the forecast / fact block of the weekly report, by hand ----
    pr_a = dict(kind="pred", week="2026-10-12", bot="B_A", broker="robo", pair="EURCAD", cycles_p5=4, cycles_p95=83, p_new_depth=0.172, late=False)
    pr_b = dict(kind="pred", week="2026-10-12", bot="B_B", broker="alfa", pair="AUDCAD", cycles_p5=5, cycles_p95=78, p_new_depth=0.005, late=True)
    pr_c = dict(kind="pred", week="2026-10-12", bot="B_C", broker="alfa", pair="NZDUSD", cycles_p5=1, cycles_p95=9, p_new_depth=0.05, late=False)
    ob_a = dict(kind="obs", week="2026-10-12", bot="B_A", broker="robo", pair="EURCAD", scored=True, cycles=90, max_depth=13, new_deep=1, heartbeats=2000, hit=False, depth_event=True, frozen=True)
    ob_b = dict(kind="obs", week="2026-10-12", bot="B_B", broker="alfa", pair="AUDCAD", scored=True, cycles=10, max_depth=5, new_deep=0, heartbeats=2000, hit=True, depth_event=False, frozen=False)
    ob_c = dict(kind="obs", week="2026-10-12", bot="B_C", broker="alfa", pair="NZDUSD", scored=False, note="fewer than 12 heartbeats")
    blk = forecast_vs_fact([pr_a, pr_b, pr_c, ob_a, ob_b, ob_c])
    bl = blk.rstrip("\n").split("\n")
    check(len(bl) == 5 and bl[0].startswith("ПРОГНОЗ / ФАКТ (журнал прогнозов вперёд T-589") and bl[1].startswith("   неделя 2026-10-12: ") and "вероятность нового цикла на 12+ позиций" in bl[1], "the block: head, week, %d+ positions: %r" % (DEPTH_EVENT, bl))
    check(bl[2].split() == ["B_A", "4..83", "факт", "90", "МИМО", "p", "0.172", "событие", "ДА"], "a miss with a depth event: %r" % (bl[2].split(),))
    check(bl[3].split() == ["B_B", "5..78", "факт", "10", "в", "полосе", "p", "0.005", "события", "нет", "(запись", "поздняя,", "не", "заморожена)"], "a hit, no event, a late record is named: %r" % (bl[3].split(),))
    check(bl[4] == "   всего по журналу: " + report([pr_a, pr_b, pr_c, ob_a, ob_b, ob_c]).split("\n")[0] and "прогнозов 3, оценено 2" in bl[4], "the totals line is the first line of the report: %r" % (bl[4],))
    check("B_C" not in blk, "an unscored week of a bot (off) does not appear in the table")
    old_ob = dict(ob_a, week="2026-10-05", cycles=3, hit=False, depth_event=False)
    old_pr = dict(pr_a, week="2026-10-05")
    two = forecast_vs_fact([pr_a, ob_a, old_pr, old_ob])
    check("неделя 2026-10-12:" in two and "неделя 2026-10-05" not in two, "without `week` the latest scored week is shown")
    one = forecast_vs_fact([pr_a, ob_a, old_pr, old_ob], week="2026-10-05")
    check("неделя 2026-10-05:" in one and "факт   3" in one and "неделя 2026-10-12" not in one, "an older week on request: %r" % (one,))
    nobs = forecast_vs_fact([pr_a, pr_b])
    check("оценённых недель ещё нет" in nobs and "последний прогноз записан на неделю 2026-10-12 (2 ботов)" in nobs and "forward_ledger.py --score" in nobs, "no scored week yet: the block says what to run: %r" % (nobs,))
    check("журнал пуст" in forecast_vs_fact([]) and "журнал пуст" in forecast_vs_fact([dict(kind="skip", week="2026-10-12", bot="X")]), "an empty ledger is said")

    # ---- T-589: what is due, by hand (all times UTC; 2026-10-11 is a Sunday, 2026-10-12 a Monday) ----
    def at(day: str, hour: int = 0) -> float:
        return dt.datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp() + hour * 3600.0
    p1 = dict(kind="pred", week="2026-10-12", bot="B_A", late=False)
    p2 = dict(kind="pred", week="2026-10-12", bot="B_B", late=False)
    check(due_actions([], at("2026-10-10", 12)) == ["прогноз на неделю 2026-10-12 не записан, до её начала 36 ч: python -X utf8 scripts/forward_ledger.py --write (запись после начала недели не заморожена)"], "an empty ledger on the Saturday before: write the first week")
    check(due_actions([], at("2026-10-08", 12)) == [], "four days before the start nothing is due yet (72 h window)")
    check(len(due_actions([], at("2026-10-09", 0))) == 1 and due_actions([], at("2026-10-08", 23)) == [], "the window opens exactly 72 hours before the Monday")
    check(due_actions([p1, p2], at("2026-10-11", 12)) == [], "the coming week is recorded: nothing is due")
    check(due_actions([p1, p2], at("2026-10-14", 12)) == [], "in mid-week with the week recorded nothing is due")
    sun = due_actions([p1, p2], at("2026-10-18", 12))
    check(len(sun) == 1 and sun[0].startswith("прогноз на неделю 2026-10-19 не записан, до её начала 12 ч"), "the Sunday before the next week: write it (week 2026-10-12 has not ended yet): %r" % (sun,))
    mnd = due_actions([p1, p2], at("2026-10-19", 8))
    check(len(mnd) == 2 and mnd[0].startswith("неделя 2026-10-12 закончилась, оценки нет") and "--score" in mnd[0] and mnd[1].startswith("неделя 2026-10-19 началась без прогноза"), "Monday after: score the finished week, and the new week began without a record: %r" % (mnd,))
    ob1 = dict(kind="obs", week="2026-10-12", bot="B_A", scored=True)
    half = due_actions([p1, p2, ob1], at("2026-10-19", 8))
    check(half[0].startswith("неделя 2026-10-12 закончилась"), "one bot of two still unscored keeps the week pending: %r" % (half,))
    ob2 = dict(kind="obs", week="2026-10-12", bot="B_B", scored=False)
    fin = due_actions([p1, p2, ob1, ob2], at("2026-10-19", 8))
    check(len(fin) == 1 and fin[0].startswith("неделя 2026-10-19 началась без прогноза"), "an unscored record counts as handled: %r" % (fin,))
    fail = due_actions([p1, p2, ob1, ob2], at("2026-10-27", 8))
    check(any(x.startswith("СБОЙ ПРОЦЕССА: 2 недели подряд без прогноза (2026-10-19, 2026-10-26)") for x in fail), "two missed weeks in a row are a process failure: %r" % (fail,))
    p3 = dict(kind="pred", week="2026-10-26", bot="B_A", late=False)
    gap = due_actions([p1, p2, ob1, ob2, p3], at("2026-10-27", 8))
    check(not any("СБОЙ" in x for x in gap) and not any("началась без прогноза" in x for x in gap), "a gap that was closed is not a failure: %r" % (gap,))
    sk = due_actions([dict(kind="skip", week="2026-10-12", bot="X")], at("2026-10-11", 12))
    check(len(sk) == 1 and sk[0].startswith("прогноз на неделю 2026-10-12 не записан"), "a skip is not a prediction: the week still needs its record: %r" % (sk,))
    at_end = due_actions([p1, p2], at("2026-10-19", 0))
    check(any(x.startswith("неделя 2026-10-12 закончилась") for x in at_end), "a week is finished at its very last second (== is enough): %r" % (at_end,))
    check(all("факт  90" not in ln for ln in one.split("\n")), "an older week on request shows only its own rows")

    # the command --due: silent text when all is well, the texts when not, exit 1 only for a failed process
    with tempfile.TemporaryDirectory() as tmp4:
        lp4 = os.path.join(tmp4, "l.jsonl")
        buf4 = io.StringIO()
        with contextlib.redirect_stdout(buf4):
            rc4 = main(["--due"], path=lp4)
        check(rc4 == 0 and (buf4.getvalue() == "журнал в порядке: ничего не требуется\n" or buf4.getvalue().startswith("прогноз на неделю ")), "--due on an empty ledger: %r" % (buf4.getvalue(),))
        with io.open(lp4, "w", encoding="utf-8", newline="") as fh4:
            fh4.write(json.dumps(dict(kind="pred", week="2020-01-06", bot="B_A", late=False)) + "\n")
        buf5 = io.StringIO()
        with contextlib.redirect_stdout(buf5):
            rc5 = main(["--due"], path=lp4)
        check(rc5 == 1 and "СБОЙ ПРОЦЕССА" in buf5.getvalue() and "--score" in buf5.getvalue(), "--due after a long silence: failure, exit 1: %r" % (buf5.getvalue(),))
    # ---- the survivors of the strict mutants (12.10), pinned by hand ----
    def twin_of(levels_by_week, last_levels=1, partial_before=None):
        """One cycle a week closed inside the week with the given levels, the partial first and last weeks around them; `partial_before` = (levels, week index of its close) is a cycle opened in the partial week 0."""
        if partial_before is None:
            cyc = [{"open_time": iso(M0 + 3600), "close_time": iso(M0 + 7200), "levels": 1}]
        else:
            cyc = [{"open_time": iso(M0 + 3600), "close_time": iso(M0 + partial_before[1] * WEEK_S + 7200), "levels": partial_before[0]}]
        for j_, lv_ in enumerate(levels_by_week, start=1):
            cyc.append({"open_time": iso(M0 + j_ * WEEK_S + 3600), "close_time": iso(M0 + j_ * WEEK_S + 7200), "levels": lv_})
        n_w = len(levels_by_week)
        cyc.append({"open_time": iso(M0 + (n_w + 1) * WEEK_S + 3600), "close_time": iso(M0 + (n_w + 1) * WEEK_S + 7200), "levels": last_levels})
        return cyc
    check(twin_weekly(twin_of([1] * 8))["weeks"] == 8, "exactly eight full weeks are enough")
    try:
        twin_weekly(twin_of([1] * 7))
        check(False, "seven full weeks must be refused")
    except ValueError:
        pass
    f10 = twin_weekly(twin_of([13] + [1] * 9))
    check(f10["weeks"] == 10 and abs(f10["p_new_depth"] - 0.1) < 1e-12 and abs(f10["p_depth"] - 0.1) < 1e-12, "a deep cycle opened in the FIRST full week counts: %r" % (f10,))
    tail = twin_weekly(twin_of([1] * 8, last_levels=14))
    check(tail["p_new_depth"] == 0.0 and tail["p_depth"] == 0.0, "a deep cycle opened in the partial last week is outside the weeks: %r" % (tail,))
    pb = twin_weekly(twin_of([1] * 10, partial_before=(13, 2)))
    check(abs(pb["p_depth"] - 0.2) < 1e-12 and pb["p_new_depth"] == 0.0, "a deep cycle opened in the partial week 0 is ACTIVE in weeks 0 and 1 but was not opened inside: %r" % (pb,))
    check(twin_weekly(twin_of([1, 1, 1, 1, 5, 5, 5, 5, 5, 5]))["depth_median"] == 5 and twin_weekly(twin_of([1, 1, 1, 1, 13, 13, 13, 13, 13, 13]))["p_depth"] == 0.6, "the depth median is the middle week, not a third of the way")

    def twin_counts(counts, deep_week=None):
        cyc = [{"open_time": iso(M0 + 3600), "close_time": iso(M0 + 7200), "levels": 1}]
        for j_, c_ in enumerate(counts, start=1):
            for k_ in range(c_):
                o_ = M0 + j_ * WEEK_S + 3600 * (k_ + 1)
                cyc.append({"open_time": iso(o_), "close_time": iso(o_ + 600), "levels": 13 if (j_ == deep_week and k_ == 0) else 1})
        cyc.append({"open_time": iso(M0 + (len(counts) + 1) * WEEK_S + 3600), "close_time": iso(M0 + (len(counts) + 1) * WEEK_S + 7200), "levels": 1})
        return cyc
    ninew = twin_counts([4, 4, 4, 5, 5, 5, 4, 4, 5], deep_week=1)
    tw9 = {"EURCAD": {"payload": {"cycles": ninew}, "twin": {"family_sha256": "x"}, "window": None}}
    rec9 = predictions(mon, [dict(name="FAM_P", broker="robo", pair="EURCAD", family_sha="x")], mon - 1, twins=tw9)[0]
    check(rec9["cycles_mean"] == 4.444 and rec9["cycles_sd"] == 0.497 and rec9["p_depth"] == 0.1111 and rec9["p_new_depth"] == 0.1111 and rec9["new_depth_mean"] == 0.1111 and rec9["cycles_p5"] == 4 and rec9["cycles_p95"] == 5, "the written numbers are rounded to 3 and 4 decimals: %r" % (rec9,))
    check(predictions(mon, [dict(name="FAM_P", broker="robo", pair="EURCAD", family_sha="x")], mon, twins=tw9)[0]["late"] is True and rec9["late"] is False, "a record written at the very second of the start is late")
    # the observer: both counters, a constant counter, a restart
    hb2 = _st_hb(0.0, 12, 300.0, 0, 1, 1)
    for i_, h_ in enumerate(hb2):
        h_["cyc_short"] = 2 * i_
    check(observe(hb2, 0.0, 1e9)["cycles"] == 33, "closed cycles of both sides are summed: 11 steps x (1 + 2)")
    check(observe(_st_hb(0.0, 12, 300.0, 5, 0, 1), 0.0, 1e9)["cycles"] == 0, "a counter that does not move closed nothing")
    hbr = _st_hb(0.0, 12, 300.0, 0, 0, 1)
    for h_, v_ in zip(hbr, [10, 11, 12, 3, 4, 4, 4, 4, 4, 4, 4, 4]):
        h_["cyc_long"] = v_
    check(observe(hbr, 0.0, 1e9)["cycles"] == 6, "a restart resets the counter: what is counted since is new (1 + 1 + 3 + 1)")
    sc0 = score(dict(kind="pred", week="2026-10-12", bot="B", broker="robo", pair="X", cycles_p5=1, cycles_p95=3), dict(cycles=2, new_deep=0, max_depth=3, heartbeats=20))
    check(sc0["frozen"] is True and sc0["hit"] is True, "a prediction without the `late` field was written in time")
    # the report per bot, asymmetric on purpose
    base_p = dict(kind="pred", broker="robo", pair="EURCAD", p_new_depth=0.1)
    base_o = dict(kind="obs", broker="robo", pair="EURCAD", scored=True, frozen=True)
    rr = [dict(base_p, week="2026-10-12", bot="FAM_A"), dict(base_p, week="2026-10-19", bot="FAM_A"), dict(base_p, week="2026-10-12", bot="FAM_B"),
          dict(base_o, week="2026-10-12", bot="FAM_A", hit=True, depth_event=False), dict(base_o, week="2026-10-19", bot="FAM_A", hit=True, depth_event=False),
          dict(base_o, week="2026-10-12", bot="FAM_B", hit=False, depth_event=True)]
    lines_r = [ln.split() for ln in report(rr).split("\n")]
    check(["FAM_A", "недель", "2,", "в", "полосе", "2,", "событий", "глубины", "0"] in lines_r and ["FAM_B", "недель", "1,", "в", "полосе", "0,", "событий", "глубины", "1"] in lines_r, "per-bot lines: %r" % (lines_r,))
    # a week is scored at the very second it ends
    with tempfile.TemporaryDirectory() as tmp3:
        lp3 = os.path.join(tmp3, "l.jsonl")
        bots3 = [dict(name="FAM_A", broker="robo", pair="EURCAD", family_sha="abc", state_dir=tmp3)]
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_write(mon - 3600, False, "", bots=bots3, twins={"EURCAD": twin_doc}, path=lp3)
        buf3 = io.StringIO()
        with contextlib.redirect_stdout(buf3):
            cmd_score(mon + WEEK_S, path=lp3, bots=bots3, reader=lambda b_, since_: _st_hb(mon + 3600, 20, 300.0, 100, 1, 3))
        check("оценено 1" in buf3.getvalue(), "a week is scored at its last second: %r" % (buf3.getvalue(),))

    if bad:
        for x in bad:
            print("СБОЙ САМОПРОВЕРКИ:", x)
        return 1
    print("самопроверка forward_ledger: ok")
    return 0


def main(argv=None, path: str = LEDGER) -> int:
    ap = argparse.ArgumentParser(description="T-589: forward ledger of the live demo bots")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--allow-late", action="store_true")
    ap.add_argument("--week", default="", help="Monday (YYYY-MM-DD) to write for; default is the coming Monday")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--due", action="store_true", help="what the ledger needs right now (write the coming week, score a finished week, a failed process); exit 1 on a failed process")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    now = time.time()
    if a.due:
        due = due_actions(read_ledger(path), now)
        sys.stdout.write("\n".join(due) + "\n" if due else "журнал в порядке: ничего не требуется\n")
        return 1 if any(x.startswith("СБОЙ ПРОЦЕССА") for x in due) else 0
    if a.write:
        return cmd_write(now, a.allow_late, a.week, path=path)
    if a.score:
        return cmd_score(now, path)
    if a.report:
        sys.stdout.write(report(read_ledger(path)))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
