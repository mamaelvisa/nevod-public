# -*- coding: utf-8 -*-
"""T-485 п.2(б): RULE "CUT AT THE 70% LINE" ON THE BASKET'S ONE ACCOUNT - A CHAIN OF RESTARTS, NOT AN ESTIMATE.

The operator's question behind it (28.09): can the everyday deposit plus the stash be SMALLER than the worst case? Under
"pour always and take it back" (п.2(а), T485_stash.txt) it cannot: deposit + stash equals the worst need. Only a rule
that ACCEPTS a loss can lower the total, and the plainest one is the T-366 guard on the whole account: when the joint
floating of the anchor legs reaches -70% of the deposit, close everything, keep the loss on the account (the piggy
rule: a loss stays until later TPs cover it) and trade on.

WHY A CHAIN. After a cut every grid starts from scratch, so the rest of the path is not the recorded curve: each cut
needs new engine runs of all legs from the day after it. The chain is:
  1. compose the account's legs: the plank curve up to the cut hour, nothing (flat) until the restart, the restart run
     after it; the floating each leg carried at the cut hour becomes a realized loss cycle one second later;
  2. run the money machine (t268.withdrawal_machine, piggy) over the composed legs and find the first hour after the
     last restart where the joint floating is at or below -SHARE x deposit (a death before it ends the chain);
  3. start every leg again at 00:00 of the next day, run it to the plank's end (run_fixed_pass: the champion config,
     spread_pad_pips 0.3, deposit 90 000 - the recipe of the robo plank, reproduced 29.09: the first 70 cycles of
     NZDUSD 2022-06..09 match the plank card to the cent), and repeat.
Restart runs depend on (symbol, day) only, never on the deposit, so they are cached and shared by all deposits.

THE COMPARISON on the same birthday (the plank start 2022-06-01), per deposit: cuts and their realized losses, alive or
dead, cash to the piggy, the money committed (the deposit alone) - beside rule (а) from the machine's stash (the loan
at the 70% line and at the edge, cash) and the plain account without any rule.

    python -X utf8 scripts/t485_cut_chain.py --self-test
    python -X utf8 scripts/t485_cut_chain.py --deposits 7486,9125,11029 --workers 3
"""
# table:ok - a chain of one rule per deposit; the verdict table is the report's own comparison with rule (а)
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import gzip
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("NZDCHF", "EURCAD", "GBPCAD", "NZDUSD")
START, END = "2022-06-01", "2026-07-15"
SHARE = 0.70
PAD = 0.3
RUN_DEPOSIT = 90000.0
#: the margin rule of the legs: None = the SUM of both sides (the chain of the morning of 29.09), a number = the book's hedge rule
#: x/c (t268.joint_margin). T-499 p.1: the deposits of T-485.7 are sized by the hedge rule, and a chain that judged them on the sum
#: of sides made the naked account die where the machine says it lives (9 105 and 11 022 on Robo).
XC = None
CHAIN_DIR = os.path.join(ROOT, "logs", "t485_chain")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T485_cut_chain.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T485_cut_chain.json")


def set_end(day: str) -> None:
    global END
    END = day


def set_margin(x_over_c) -> None:
    global XC
    XC = x_over_c


def _ep(day: str) -> int:
    return int(dt.datetime.strptime(day[:10], "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


def _d(e) -> str:
    return dt.datetime.fromtimestamp(int(e), dt.timezone.utc).strftime("%Y-%m-%d %H:%M") if e else "-"


def next_day(epoch: int) -> str:
    t = dt.datetime.fromtimestamp(int(epoch), dt.timezone.utc) + dt.timedelta(days=1)
    return t.strftime("%Y-%m-%d")


def _tuples(leg: dict) -> dict:
    """JSON gives lists; the plank legs and the cut losses are tuples - one kind, or sorting mixes them."""
    return {"hours": [tuple(h) for h in leg["hours"]], "cycles": [tuple(c) for c in leg["cycles"]]}


def _run_path(sym: str, day: str) -> str:
    # the END and the MARGIN RULE are in the key: a mini-run to a short end must never serve a full chain from the cache, and a leg
    # made under the sum of sides must never serve the hedge rule
    return os.path.join(CHAIN_DIR, "%s_%s_to_%s%s.json.gz" % (sym, day, END, "" if XC is None else "_xc%g" % XC))


def cache_fresh(entry: dict, cat: str, rid: str) -> bool:
    """A cached restart run is served only when it was made by the SAME champion run, and - when it recorded them - the same
    pad and deposit (cloud review 29.09: the key was (symbol, day, end) alone, so a champion change or a new PAD silently
    reused the old champion's runs). Entries written before the pad and deposit were recorded are judged by the champion."""
    if entry.get("run_id") != rid or entry.get("catalog") != cat or entry.get("xc") != XC:
        return False
    return entry.get("pad", PAD) == PAD and entry.get("deposit", RUN_DEPOSIT) == RUN_DEPOSIT


def leg_of_rule(card: dict, x_over_c=None) -> dict:
    """The leg of a card under a margin rule. None = the sum of both sides (t354.leg_of: what the chain used); a number = the book's
    hedge rule, the same joint_margin call t268.load_legs makes for the plank legs (the side series are read from the hourly curves)."""
    import t268_mutual_aid as M
    import t354_short_ladder as S
    leg = S.leg_of(card)
    if x_over_c is None:
        return leg
    import closed_hours as CH                      # T-525: the margin of a closed hour is the last live margin (the standing basket holds it), not 0.0
    hc = (card.get("payload") or card).get("hourly_curves") or {}
    ml, ms = CH.margins_of(hc, len(leg["hours"]))
    leg["hours"] = [(e, fl, M.joint_margin(ml[i], ms[i], x_over_c)) for i, (e, fl, _mg) in enumerate(leg["hours"])]
    return leg


def restart_leg(sym: str, day: str) -> dict:
    """The leg of a fresh grid started at `day`, run to END by the plank's recipe; cached on disk."""
    path = _run_path(sym, day)
    import t470_tape_overlap as O
    cat, rid = O.champion(sym)
    if os.path.exists(path):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            entry = json.load(f)
        if cache_fresh(entry, cat, rid):
            return _tuples(entry["leg"])
        print("[T-485] кэш %s не от нынешнего чемпиона/пада/депозита - считаю заново" % os.path.basename(path), flush=True)
    os.environ["NEVOD_NO_SLICE_CACHE"] = "1"
    import t354_short_ladder as S
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    t0 = time.time()
    sink = {}
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog", cat)), rid, sym, RUN_DEPOSIT, "sweep",
                       date_from=day, date_to=END, save=False, require_cache=True, sink=sink,
                       config_patch={"spread_pad_pips": PAD})
    payload = {"payload": {"hourly_curves": sink.get("hourly_curves") or m.get("hourly_curves"),
                           "cycles": sink.get("cycles") if isinstance(sink.get("cycles"), list) else m.get("cycles")}}
    leg = leg_of_rule(payload, XC)
    if XC is not None:                # the judgement of the change: hours with BOTH sides open cost less under the hedge rule than under the sum
        sum_hours = S.leg_of(payload)["hours"]
        differ = sum(1 for a, b in zip(leg["hours"], sum_hours) if abs(a[2] - b[2]) > 1e-9)
        print("[T-485] %s %s: правило хеджа x/c %g меняет маржу в %d часах из %d (пик %.0f против %.0f суммой сторон)" % (
            sym, day, XC, differ, len(sum_hours), max([h[2] for h in leg["hours"]] or [0.0]),
            max([h[2] for h in sum_hours] or [0.0])), flush=True)
    os.makedirs(CHAIN_DIR, exist_ok=True)
    with gzip.open(path + ".tmp", "wt", encoding="utf-8") as f:
        json.dump({"symbol": sym, "day": day, "catalog": cat, "run_id": rid, "pad": PAD, "deposit": RUN_DEPOSIT, "xc": XC,
                   "seconds": round(time.time() - t0, 1), "leg": leg}, f)
    os.replace(path + ".tmp", path)
    return _tuples(leg)


def _restart_worker(args):
    sym, day, end, xc = args
    set_end(end)                      # a spawned worker starts from the module default
    set_margin(xc)
    restart_leg(sym, day)
    return sym, day


def compose(base: dict, cuts: list, runs: dict, end: int) -> dict:
    """The account's legs along the chain. base: {sym: plank leg}; cuts: [{"at": epoch, "day": restart day}];
    runs: {(sym, day): leg}. Segment k of a leg is the base (k=0) or the run started at cuts[k-1]["day"], kept from
    its start up to the next cut hour INCLUSIVE (the floating read at that hour is what the cut realizes); the loss
    cycle of the cut sits one second after the cut hour, when the leg has no hours - no double count."""
    out = {}
    for s, leg in base.items():
        hours, cycles = [], []
        bounds = [(None, leg)] + [(_ep(c["day"]), runs[(s, c["day"])]) for c in cuts]
        for k, (lo, seg) in enumerate(bounds):
            hi = cuts[k]["at"] if k < len(cuts) else end
            ok = lambda e: (lo is None or e >= lo) and e <= hi          # noqa: E731
            hours += [h for h in seg["hours"] if ok(h[0])]
            cycles += [c for c in seg["cycles"] if ok(c[0])]
            if k < len(cuts):
                fl = next((h[1] for h in reversed(seg["hours"]) if h[0] <= hi and (lo is None or h[0] >= lo)), 0.0)
                if fl:
                    cycles.append((hi + 1, float(fl)))
        out[s] = {"hours": hours, "cycles": sorted(cycles)}
    return out


def first_trigger(track: list, deposit: float, after, dead_at) -> int | None:
    """The first hour after `after` where the joint floating (equity - balance) is at or below -SHARE x deposit,
    not later than the account's death."""
    for e, eq, bal, _cash in track:
        if after is not None and e <= after:
            continue
        if dead_at is not None and e >= dead_at:
            return None
        if eq - bal <= -SHARE * deposit:
            return e
    return None


def chain(base: dict, deposit: float, end: int, run_many, max_cuts: int = 25, log=print, fetch=None) -> dict:
    fetch = fetch or restart_leg
    import t268_mutual_aid as M
    cuts, runs = [], {}
    while True:
        legs = compose(base, cuts, runs, end)
        track = []
        wm = M.withdrawal_machine(legs, deposit, mode="tp", track=track)
        after = _ep(cuts[-1]["day"]) if cuts else None
        trig = first_trigger(track, deposit, after, wm.get("dead_at"))
        if trig is None or len(cuts) >= max_cuts:
            return {"deposit": deposit, "cuts": cuts, "alive": bool(wm["alive"]), "dead_at": wm.get("dead_at"),
                    "cash": wm["cash"], "years": wm["years"], "loss_sum": wm["loss_sum"],
                    "capped": trig is not None}
        per_leg = {s: next((h[1] for h in reversed(legs[s]["hours"]) if h[0] <= trig), 0.0) for s in legs}
        day = next_day(trig)
        need = [(s, day) for s in base if (s, day) not in runs]
        for s, d in run_many(need):
            runs[(s, d)] = fetch(s, d)
        cuts.append({"at": trig, "day": day, "loss": sum(per_leg.values()), "per_leg": per_leg})
        log("[T-485 срез] депозит %.0f: срез %d в %s, реализовано %.0f, заново с %s" % (
            deposit, len(cuts), _d(trig), sum(per_leg.values()), day))


def rule_stop(base: dict, deposit: float, end: int) -> dict:
    """The guard's other form (T-366 g70s, the live bots' close_all_by_drawdown_stop_trade): at the first crossing of
    the 70% line close everything and STOP. No engine run is needed - nothing trades after the cut: the account keeps
    its balance plus the realized floating, and the piggy's cash stops growing. {cut_at, loss, kept, cash} or None
    when the line is never crossed (then the account is the plain one)."""
    import t268_mutual_aid as M
    import t354_short_ladder as S
    legs = {s: S.cut(v, None, end + 1) for s, v in base.items()}
    track = []
    wm = M.withdrawal_machine(legs, deposit, mode="tp", track=track)
    trig = first_trigger(track, deposit, None, wm.get("dead_at"))
    if trig is None:
        return None
    e, eq, bal, cash = next(x for x in track if x[0] == trig)
    return {"cut_at": trig, "loss": eq - bal, "kept": eq, "cash": cash}


def rule_a(base: dict, deposit: float, end: int) -> dict:
    """Rule (а) on the same birthday: the loan of the stash at the edge and at the 70% line, and the plain account."""
    import t268_mutual_aid as M
    import t354_short_ladder as S
    legs = {s: S.cut(v, None, end + 1) for s, v in base.items()}
    edge = M.withdrawal_machine(legs, deposit, stash=float("inf"), alarm=0.0)
    line = M.withdrawal_machine(legs, deposit, stash=float("inf"), alarm=0.30)
    plain = M.withdrawal_machine(legs, deposit)
    return {"edge_loan": edge["stash"]["loan_peak"], "line_loan": line["stash"]["loan_peak"], "cash": line["cash"],
            "plain_alive": bool(plain["alive"]), "plain_dead_at": plain.get("dead_at"), "plain_cash": plain["cash"]}


def render(rows: list) -> str:
    import provenance
    L = ["T-485 П.2(б): РЕЗАТЬ У ЧЕРТЫ 70% НА ОБЩЕМ СЧЁТЕ ОПОРНЫХ - ЦЕПОЧКА ПЕРЕЗАПУСКОВ ПРОТИВ ДОЛИВА С ВОЗВРАТОМ",
         provenance.stamp(profile="машина копилки t268 на склеенных ногах: планка до среза, заново прогон движка после; маржа %s" % (
                              "сумма сторон" if XC is None else "правило хеджа x/c %g" % XC),
                          units={"депозитов": len(rows), "ног": len(LEGS)}, window="%s..%s, рождение %s" % (START, END, START),
                          source="run_fixed_pass (конфиг чемпиона, spread_pad_pips 0.3, вклад 90 000), T215_plank_robo"), "",
         "Срез - первый час, где совместный плавающий %s ниже -70%% депозита: всё закрыто, убыток остаётся на счёте," % "+".join(LEGS),
         "пока его не покроют тейки; сетки стартуют заново с полуночи следующего дня. Рядом - правило (а) на том же дне",
         "рождения: заём заначки у самого стоп-аута и у черты 70%, и голый счёт без правил. Один день рождения - ДОЛГ T-485:",
         "остальные дни рождения и история 2008-2022 после докачки.", ""]
    L.append("  %8s | %5s %11s %8s %11s | %11s %11s %11s | %s" % (
        "депозит", "срезов", "реализовано", "жив", "в копилку", "(а) заём", "(а) заём", "(а) в", "голый счёт"))
    L.append("  %8s | %5s %11s %8s %11s | %11s %11s %11s | %s" % (
        "", "", "", "", "", "у края", "у черты", "копилку", ""))
    for r in rows:
        a = r["rule_a"]
        L.append("  %8.0f | %5d %11.0f %8s %11.0f | %11.0f %11.0f %11.0f | %s" % (
            r["deposit"], len(r["cuts"]), sum(c["loss"] for c in r["cuts"]),
            "да" if r["alive"] else "умер " + _d(r["dead_at"])[:10], r["cash"], a["edge_loan"], a["line_loan"], a["cash"],
            "жив" if a["plain_alive"] else "умер %s" % _d(a["plain_dead_at"])[:10]))
    L.append("")
    for r in rows:
        L.append("депозит %.0f: %s" % (r["deposit"], "; ".join("%s -> %.0f" % (_d(c["at"]), c["loss"]) for c in r["cuts"])
                                         or "срезов нет"))
    stops = [r for r in rows if r.get("rule_stop") is not None or "rule_stop" in r]
    if stops:
        L += ["", "ГАРД ДРУГОЙ ФОРМЫ - СРЕЗАТЬ У ЧЕРТЫ И ОСТАНОВИТЬСЯ (g70s): после первого среза торговли нет, счёт хранит",
              "остаток; движок не нужен, путь до среза тот же."]
        for r in stops:
            s = r.get("rule_stop")
            L.append("  депозит %.0f: %s" % (r["deposit"], "черта не пересечена" if s is None else
                                           "срез %s, реализовано %.0f, на счёте осталось %.0f, в копилку %.0f" % (
                                               _d(s["cut_at"]), s["loss"], s["kept"], s["cash"])))
    return "\n".join(L) + "\n"


def self_test() -> int:
    # the cache key (cloud review 29.09): the same champion run serves; another champion, pad or deposit does not; an entry written
    # before pad/deposit were recorded is judged by the champion alone
    assert cache_fresh({"run_id": "r1", "catalog": "c", "pad": PAD, "deposit": RUN_DEPOSIT}, "c", "r1")
    assert cache_fresh({"run_id": "r1", "catalog": "c"}, "c", "r1")
    assert not cache_fresh({"run_id": "r2", "catalog": "c"}, "c", "r1")
    assert not cache_fresh({"run_id": "r1", "catalog": "c2"}, "c", "r1")
    assert not cache_fresh({"run_id": "r1", "catalog": "c", "pad": PAD + 0.1, "deposit": RUN_DEPOSIT}, "c", "r1")
    assert not cache_fresh({"run_id": "r1", "catalog": "c", "pad": PAD, "deposit": 1e7}, "c", "r1")
    # the MARGIN RULE (T-499 p.1): part of the cache path and of the entry; a leg of the sum of sides never serves the hedge rule
    global XC
    old_xc = XC
    try:
        set_margin(None)
        p0 = _run_path("EURCAD", "2022-06-30")
        set_margin(0.5)
        p1 = _run_path("EURCAD", "2022-06-30")
        assert p0 != p1 and p1.endswith("_xc0.5.json.gz") and "_xc" not in p0, (p0, p1)
        assert cache_fresh({"run_id": "r1", "catalog": "c", "xc": 0.5}, "c", "r1")
        assert not cache_fresh({"run_id": "r1", "catalog": "c"}, "c", "r1")               # an entry of the sum-of-sides chain
        set_margin(None)
        assert cache_fresh({"run_id": "r1", "catalog": "c"}, "c", "r1")
        assert not cache_fresh({"run_id": "r1", "catalog": "c", "xc": 0.5}, "c", "r1")
        # the leg under a rule: epoch and floating are kept, the margin is max - (1 - x/c) x min of the two sides
        card = {"payload": {"hourly_curves": {
            "long": {"hour_epoch": [0, 3600], "floating_close": [-1.0, -2.0], "margin_close": [100.0, 10.0]},
            "short": {"hour_epoch": [0, 3600], "floating_close": [0.0, 0.0], "margin_close": [40.0, 30.0]}}, "cycles": []}}
        add, hed = leg_of_rule(card, None), leg_of_rule(card, 0.5)
        assert [h[2] for h in add["hours"]] == [140.0, 40.0] and [h[2] for h in hed["hours"]] == [80.0, 25.0], (add, hed)
        assert [h[1] for h in hed["hours"]] == [-1.0, -2.0] and [h[0] for h in hed["hours"]] == [0, 3600]
    finally:
        XC = old_xc
    H = 3600
    t0 = _ep("2022-06-01")
    # one leg: floating dips to -800 at hour 10 (deposit 1000, line -700), recovers; a fresh run after the cut is flat
    base = {"X": {"hours": [(t0 + i * H, (-800.0 if 8 <= i <= 12 else -10.0), 5.0) for i in range(100)],
                  "cycles": [(t0 + 50 * H, 30.0)]}}
    fresh = {"hours": [(t0 + i * H, -5.0, 5.0) for i in range(24, 100)], "cycles": [(t0 + 60 * H, 7.0)]}
    calls = []

    def run_many(need):
        calls.extend(need)
        return list(need)
    r = chain(base, 1000.0, t0 + 99 * H, run_many, log=lambda *a: None, fetch=lambda s, d: fresh)   # no engine here
    assert len(r["cuts"]) == 1 and r["cuts"][0]["at"] == t0 + 8 * H, r["cuts"]
    assert abs(r["cuts"][0]["loss"] + 800.0) < 1e-9 and r["cuts"][0]["day"] == "2022-06-02", r["cuts"]
    assert calls == [("X", "2022-06-02")], calls
    legs = compose(base, r["cuts"], {("X", "2022-06-02"): fresh}, t0 + 99 * H)
    hx = [h[0] for h in legs["X"]["hours"]]
    assert max(e for e in hx if e <= t0 + 8 * H) == t0 + 8 * H and min(e for e in hx if e > t0 + 8 * H) == t0 + 24 * H
    # the plank's cycle at hour 50 belongs to the aborted path and is gone; the fresh one and the cut loss stay
    assert (t0 + 50 * H, 30.0) not in legs["X"]["cycles"] and (t0 + 60 * H, 7.0) in legs["X"]["cycles"]
    assert (t0 + 8 * H + 1, -800.0) in legs["X"]["cycles"]
    assert r["alive"], r                                   # 1000 - 800 on the account, fresh grid shallow: lives
    # the stop form: the same first cut, the loss realized, the rest kept, nothing after
    st = rule_stop(base, 1000.0, t0 + 99 * H)
    assert st["cut_at"] == t0 + 8 * H and abs(st["loss"] + 800.0) < 1e-9 and abs(st["kept"] - 200.0) < 1e-9, st
    print("t485_cut_chain self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--deposits", default="7486,9125,11029")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--end", default=END, help="the mini-run cuts the window short (cached apart)")
    ap.add_argument("--out", default="", help="report path suffix for a mini-run")
    ap.add_argument("--margin-book", default="", choices=("", "robo"),
                    help="judge the legs by the book's HEDGE margin rule (broker_terms x/c) instead of the sum of sides; the report gets the suffix _hedge")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    set_end(a.end)
    import t268_mutual_aid as M
    import t354_short_ladder as S
    if a.margin_book:
        set_margin(M.broker_terms(a.margin_book)["x_over_c"])
        a.out = a.out or "_hedge"
    plank = M.load_legs(profile="robo", margin_x_over_c=XC)
    end = _ep(END)
    base = {s: S.cut(plank[s], _ep(START), end + 1) for s in LEGS}

    def run_many(need):
        if not need:
            return []
        with cf.ProcessPoolExecutor(max_workers=max(1, min(a.workers, len(need)))) as ex:
            return list(ex.map(_restart_worker, [(s, d, END, XC) for s, d in need]))
    rows = []
    for dep in [float(x) for x in a.deposits.split(",") if x.strip()]:
        r = chain(base, dep, end, run_many)
        r["rule_a"] = rule_a(base, dep, end)
        r["rule_stop"] = rule_stop(base, dep, end)
        rows.append(r)
        text = render(rows)
        io.open(OUT_TXT.replace(".txt", a.out + ".txt"), "w", encoding="utf-8").write(text)
        io.open(OUT_JSON.replace(".json", a.out + ".json"), "w", encoding="utf-8").write(
            json.dumps(rows, ensure_ascii=False, indent=1, default=str))
    print(render(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
