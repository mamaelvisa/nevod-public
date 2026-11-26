# -*- coding: utf-8 -*-
# table:ok - the tables re-read existing T-629 / T-630 floors under two booking rules of a closed cycle; every row prints floor and yearly (the two halves of the ratio are income, unchanged by the booking, and floor), the trades are unchanged by construction and printed once per leg
# leg:ok - no lever is judged here: the verdicts compared are the T-629 / T-630 ones, recomputed per leg-era exactly as their own drivers do (leg_or_law words included)
# rank:ok - nothing is ranked or selected
# money:ok - no money rule of its own: floors come from t508_floor_levers._row_of / measure (the piggy machine), only the cycle stamp differs
"""T-651 (1): THE BOOKING OF A CLOSED CYCLE IN t508_floor_levers, OLD (00:00 of the close day) vs NEW (the start of the curve hour of the close).

WHY (docs/tasks.yaml T-651; T-629 reader C2, T-630 reader check 2). Until 03.11.2026 t508_floor_levers._ep read only the date of a cycle's close
time, so the piggy machine booked every closed cycle at 00:00 of its close day, up to 24 hours before its floating left the hourly curve. The fix
(t508_floor_levers._close_ep) books it at floor(close / 3600) x 3600, the start of the curve hour whose row already shows the basket gone. This
instrument re-reads the T-629 side-burden floors and the T-630 gap-arm floors under both rules (and the exact-second rule as a reference) in ONE
process on the SAME documents, by swapping t508_floor_levers._close_ep, and prints what moved and whether any verdict moved. The OLD numbers are
checked against the published JSON (docs/reports/T629_side_burden.json, docs/reports/T630_gap_arms.json): a mismatch there means a different input.

    python -X utf8 scripts/t651_t508_stamp.py --compare [--only t629|t630] [--symbols GBPCAD] [--write]   # docs/reports/T651_t508_stamp.txt
    python -X utf8 scripts/t651_t508_stamp.py --self-test
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t508_floor_levers as F                     # noqa: E402

REPORT = os.path.join(ROOT, "docs", "reports", "T651_t508_stamp.txt")
T629_JSON = os.path.join(ROOT, "docs", "reports", "T629_side_burden.json")
T630_JSON = os.path.join(ROOT, "docs", "reports", "T630_gap_arms.json")
NEW_RULE = F._close_ep


def date_rule(s) -> int:
    """The OLD booking: 00:00 UTC of the close day (str(s)[:10]); a number is floored to its day."""
    if isinstance(s, (int, float)):
        return int(s) - int(s) % 86400
    return F._ep(s)


def second_rule(s) -> int:
    """The exact-second booking of t354_short_ladder.leg_of / t268.load_legs (a reference: one curve row late)."""
    if isinstance(s, (int, float)):
        return int(s)
    return int(dt.datetime.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp())


RULES = {"old": date_rule, "new": NEW_RULE, "sec": second_rule}


@contextlib.contextmanager
def booking(rule):
    """t508_floor_levers books every closed cycle with `rule` inside the block; the real rule is restored on exit (an exception included)."""
    real = F._close_ep
    F._close_ep = rule
    try:
        yield
    finally:
        F._close_ep = real


def _q(*_a, **_k):
    return None


# ============================================================================== T-629

def t629_rows(R: dict) -> dict:
    """{key: (floor, yearly, verdict)} of every T-629 number a verdict is read from: the leg base, the two side-offs, the portfolio base and arms,
    the leg_or_law words; plus the transfer and rule lists (as strings)."""
    import t629_side_burden as B
    out = {}
    for (sym, era), L in R["legs"].items():
        out[("leg", sym, era, "base")] = (L["base"]["floor"], L["base"]["yearly"], "-")
        for s in B.SIDES:
            out[("leg", sym, era, B.NAME[s] + "-off")] = (L["off"][s]["floor"], L["off"][s]["yearly"], L["verdict_off"][s])
        out[("leg", sym, era, "floor side")] = (None, None, L["floor_side"])
    for era, P in R["port"].items():
        out[("port", "7 legs", era, "base")] = (P["base"]["floor"], P["base"]["yearly"], "-")
        for (sym, s), a in P["arms"].items():
            out[("port", "7 legs", era, "%s %s-off" % (sym, B.NAME[s]))] = (a["floor"], a["yearly"], B.verdict(P["base"]["yearly"], a["yearly"]))
    for (era, s), j in R["judge"].items():
        out[("word", "-", era, B.NAME[s] + "-off")] = (None, None, j.get("verdict"))
    out[("list", "-", "-", "transfer")] = (None, None, json.dumps([[x, y, n, m, sorted("%s|%s" % k for k in ks)] for x, y, n, m, ks in R["transfer"]]))
    out[("list", "-", "-", "rule")] = (None, None, json.dumps([[x, y, [list(r) for r in res]] for x, y, res in R["rule"]]))
    return out


def t629_published() -> dict:
    """The published T-629 floors keyed like t629_rows (for the reproduction check of the OLD rule)."""
    if not os.path.exists(T629_JSON):
        return {}
    d = json.load(io.open(T629_JSON, encoding="utf-8"))
    out = {}
    nm = {"long": "buy", "short": "sell"}
    for k, L in d.get("legs", {}).items():
        sym, era = k.split("|")
        out[("leg", sym, era, "base")] = L["base"]["floor"]
        for s in ("long", "short"):
            out[("leg", sym, era, nm[s] + "-off")] = L["off"][s]["floor"]
    for era, P in d.get("port", {}).items():
        out[("port", "7 legs", era, "base")] = P["base"]["floor"]
        for k, a in P["arms"].items():
            sym, s = k.split("|")
            out[("port", "7 legs", era, "%s %s-off" % (sym, nm[s]))] = a["floor"]
    return out


def run_t629(symbols, rules=("old", "new", "sec"), log=print) -> dict:
    import t629_side_burden as B
    views = B.load(symbols, log=_q)
    res = {}
    for r in rules:
        t = time.time()
        with booking(RULES[r]):
            R = B.study(views, portfolio=len(symbols) == len(B.LIVE), log=_q)
        res[r] = t629_rows(R)
        log("[t651] T-629 under the %s booking: %d numbers, %.0f s" % (r, len(res[r]), time.time() - t))
    return res


# ============================================================================== T-630

def t630_rows(C: dict, W: dict, P: dict) -> dict:
    out = {}
    seen_base = set()
    for (sym, era, k), c in C["cells"].items():
        if (sym, era) not in seen_base:
            out[("leg", sym, era, "base")] = (c["base"]["floor"], c["base"]["yearly"], "-")
            seen_base.add((sym, era))
        out[("leg", sym, era, k)] = (c["arm"]["floor"], c["arm"]["yearly"], c["verdict"])
    for era, v in P.items():
        out[("port", "7 legs", era, "base")] = (v["base"]["floor"], v["base"]["yearly"], "-")
        import t629_side_burden as B
        for k, (row, _have) in v["arms"].items():
            out[("port", "7 legs", era, k)] = (row["floor"], row["yearly"], B.verdict(v["base"]["yearly"], row["yearly"]))
    for (era, k), w in W.items():
        out[("word", "-", era, k)] = (None, None, w.get("verdict"))
    return out


def t630_published() -> dict:
    if not os.path.exists(T630_JSON):
        return {}
    d = json.load(io.open(T630_JSON, encoding="utf-8"))
    out = {}
    for key, c in d.get("cells", {}).items():
        sym, era, k = key.split("|")
        out[("leg", sym, era, "base")] = c["base"]["floor"]
        out[("leg", sym, era, k)] = c["arm"]["floor"]
    for era, v in d.get("portfolio", {}).items():
        out[("port", "7 legs", era, "base")] = v["base"]["floor"]
        for k, a in v["arms"].items():
            out[("port", "7 legs", era, k)] = a["row"]["floor"]
    return out


def run_t630(symbols, rules=("old", "new", "sec"), log=print) -> dict:
    import t630_gap_farm as G
    import t514_lever_tournament as K
    real_legs, real_tie = G.LEGS, G.tie_event
    G.LEGS = tuple(symbols)
    G.tie_event = lambda *a, **k: {}               # the jump behind a divergence does not depend on the booking; not recomputed
    res = {}
    try:
        names = {s: G.arms_of(K.champion_card_config(s)) for s in symbols}
        for r in rules:
            t = time.time()
            with booking(RULES[r]):
                C = G.collect_cells(names, None, log=_q)
                W = G.judge_words(C["cells"])
                P = G.portfolio(C) if len(symbols) == len(real_legs) else {}
            res[r] = t630_rows(C, W, P)
            log("[t651] T-630 under the %s booking: %d numbers, %.0f s, missing %d" % (r, len(res[r]), time.time() - t, len(C["missing"])))
    finally:
        G.LEGS, G.tie_event = real_legs, real_tie
    return res


# ============================================================================== the comparison

def compare(res: dict, published: dict) -> dict:
    """Per key: OLD / NEW / SEC floor and yearly, the verdict under OLD and NEW, the reproduction of the published floor by OLD."""
    rows = []
    for key in sorted(res["old"], key=lambda k: tuple(str(x) for x in k)):
        o, n = res["old"][key], res["new"].get(key)
        s = (res.get("sec") or {}).get(key)
        pub = published.get(key)
        rows.append({"key": key, "old": o, "new": n, "sec": s, "pub": pub,
                     "repro": None if pub is None or o[0] is None else abs(pub - o[0]) < 1e-6,
                     "moved_floor": o[0] is not None and n is not None and abs(n[0] - o[0]) > 1e-6,
                     "moved_verdict": n is not None and o[2] != n[2]})
    return {"rows": rows, "n": len(rows), "n_floor": sum(1 for r in rows if r["old"][0] is not None),
            "moved_floor": [r for r in rows if r["moved_floor"]], "moved_verdict": [r for r in rows if r["moved_verdict"]],
            "repro_bad": [r for r in rows if r["repro"] is False], "repro_n": sum(1 for r in rows if r["repro"] is not None)}


def _f(v, spec="%.2f"):
    return "-" if v is None else spec % v


def render(title: str, cmp_: dict, full: bool = True) -> str:
    o = io.StringIO()
    p = lambda *a: print(*a, file=o)                 # noqa: E731
    p("== %s" % title)
    p("  numbers %d (floors %d); OLD reproduces the published floor on %d of %d (mismatch %d); floors moved OLD -> NEW: %d; verdicts moved: %d"
      % (cmp_["n"], cmp_["n_floor"], cmp_["repro_n"] - len(cmp_["repro_bad"]), cmp_["repro_n"], len(cmp_["repro_bad"]), len(cmp_["moved_floor"]), len(cmp_["moved_verdict"])))
    mv = [abs(r["new"][0] - r["old"][0]) for r in cmp_["moved_floor"]]
    rel = [abs(r["new"][0] - r["old"][0]) / r["old"][0] * 100.0 for r in cmp_["moved_floor"] if r["old"][0]]
    if mv:
        p("  |floor NEW - OLD|: min %.2f, max %.2f units; max %.3f percent of the floor" % (min(mv), max(mv), max(rel) if rel else 0.0))
    for r in cmp_["repro_bad"]:
        p("  REPRODUCTION MISMATCH %s: published %.2f, OLD %.2f" % ("/".join(map(str, r["key"])), r["pub"], r["old"][0]))
    p("  %-6s %-7s %-5s %-18s %12s %12s %12s %9s %9s %9s  %-8s %-8s" % ("what", "leg", "era", "row", "floor OLD", "floor NEW", "floor SEC", "yr OLD", "yr NEW", "d floor", "v OLD", "v NEW"))
    for r in cmp_["rows"]:
        if not full and not (r["moved_floor"] or r["moved_verdict"]):
            continue
        kind, sym, era, name = r["key"]
        o_, n_, s_ = r["old"], r["new"] or (None, None, None), r["sec"] or (None, None, None)
        if kind == "list":
            p("  %-6s %s: %s" % (kind, name, "SAME" if o_[2] == n_[2] else "DIFFERS"))
            continue
        d = None if o_[0] is None or n_[0] is None else n_[0] - o_[0]
        p("  %-6s %-7s %-5s %-18s %12s %12s %12s %9s %9s %9s  %-8s %-8s%s" % (kind, sym, era, name[:18], _f(o_[0]), _f(n_[0]), _f(s_[0]), _f(o_[1], "%.4f"), _f(n_[1], "%.4f"),
                                                                     _f(d), str(o_[2])[:8], str(n_[2])[:8], "  <- VERDICT MOVED" if r["moved_verdict"] else ""))
    return o.getvalue()


def cmd_compare(only: str, symbols, write: bool, out=print) -> int:
    import t629_side_burden as B
    symbols = list(symbols or B.LIVE)
    parts = []
    head = ["T-651 (1): t508_floor_levers - THE BOOKING OF A CLOSED CYCLE, OLD vs NEW, T-629 and T-630 floors re-read",
            "ПРОИСХОЖДЕНИЕ: scripts/t651_t508_stamp.py --compare%s%s; one process, the SAME documents read once per table, only t508_floor_levers._close_ep swapped."
            % (" --only " + only if only else "", " --symbols " + ",".join(symbols) if symbols != list(B.LIVE) else ""),
            "  OLD = 00:00 UTC of the close day (t508 until 03.11.2026); NEW = floor(close / 3600) x 3600, the START of the curve hour whose row already shows the",
            "  basket gone (hour_epoch = hour start, floating_close = at the hour close; the machine applies cycles stamped <= the row, then the row's floating);",
            "  SEC = the exact second (t354.leg_of / t268.load_legs): one row late, a reference only. Verdict = the driver's own word (2 percent tie band; leg_or_law words).",
            "  The OLD floors are checked against the published JSON (T629_side_burden.json, T630_gap_arms.json): equal = same inputs, not a coincidence of numbers.",
            "  Income and trades do not depend on the booking (the cycles are the same, only their stamp moves inside the window), so only floor and yearly move."]
    if only in ("", "t629"):
        res = run_t629(symbols, log=out)
        parts.append(render("T-629 side burden (legs, side-offs, the 7-leg portfolio, leg_or_law words, transfer and rule lists)", compare(res, t629_published())))
    if only in ("", "t630"):
        res = run_t630(symbols, log=out)
        parts.append(render("T-630 gap arms (base and arm floors per leg-era-arm, the 7-leg portfolio, leg_or_law words)", compare(res, t630_published())))
    text = "\n".join(head) + "\n\n" + "\n".join(parts)
    out(text)
    if write:
        with io.open(REPORT, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        out("[t651] written %s" % os.path.relpath(REPORT, ROOT))
    return 0


# ============================================================================== self-test (no document, no engine)

def self_test() -> int:
    bad = []

    def ok(c, m):
        if not c:
            bad.append(m)
    t0 = F._ep("2010-03-01")
    ok(date_rule("2010-03-01T10:37:12.2") == t0 and date_rule(t0 + 37000) == t0, "the OLD rule is the close day's midnight")
    ok(second_rule("2010-03-01T10:37:12.2") == t0 + 10 * 3600 + 2232 and second_rule(t0 + 5) == t0 + 5, "the SEC rule is the exact second")
    ok(RULES["new"]("2010-03-01T10:37:12") == t0 + 36000, "the NEW rule is t508's hour start")
    real = F._close_ep
    with booking(date_rule):
        ok(F._close_ep is date_rule, "booking() swaps the rule")
    ok(F._close_ep is real, "booking() restores the rule")
    try:
        with booking(second_rule):
            raise ValueError("x")
    except ValueError:
        pass
    ok(F._close_ep is real, "booking() restores the rule after an exception")
    # the swap reaches t508's cycle booking (the leg of a one-cycle document)
    n = 24
    ep = [t0 + i * 3600 for i in range(n)]
    doc = {"window": ["2010-03-01", "2010-03-02"], "cycles_raw": [{"direction": 1, "closed": True, "profit": -1.0, "close_time": "2010-03-01T10:37:12"}],
           "sides": {k: {"hour_epoch": ep, "floating_close": [0.0] * n, "floating_min": [0.0] * n, "margin_close": [1.0] * n} for k in ("long", "short")}}
    got = {}
    for r in ("old", "new", "sec"):
        with booking(RULES[r]):
            got[r] = F._leg(doc)["cycles"][0][0]
    ok(got == {"old": t0, "new": t0 + 36000, "sec": t0 + 38232}, "the three rules reach _leg: %s" % got)
    # compare(): reproduction, a moved floor, a moved verdict, an unchanged row
    res = {"old": {("leg", "A", "e", "base"): (100.0, 0.5, "-"), ("leg", "A", "e", "buy-off"): (90.0, 0.6, "won"), ("list", "-", "-", "rule"): (None, None, "[1]")},
           "new": {("leg", "A", "e", "base"): (101.0, 0.495, "-"), ("leg", "A", "e", "buy-off"): (90.0, 0.6, "tie"), ("list", "-", "-", "rule"): (None, None, "[1]")}}
    c = compare(res, {("leg", "A", "e", "base"): 100.0, ("leg", "A", "e", "buy-off"): 91.0})
    ok(len(c["moved_floor"]) == 1 and c["moved_floor"][0]["key"][3] == "base", "one floor moved")
    ok(len(c["moved_verdict"]) == 1 and c["moved_verdict"][0]["key"][3] == "buy-off", "one verdict moved")
    ok(c["repro_n"] == 2 and len(c["repro_bad"]) == 1 and c["repro_bad"][0]["key"][3] == "buy-off", "the reproduction check names the mismatch")
    txt = render("X", c)
    ok("VERDICT MOVED" in txt and "REPRODUCTION MISMATCH" in txt and "rule: SAME" in txt, "the render names the moved verdict, the mismatch and the list")
    if bad:
        print("[t651] self-test FAILED:")
        for b in bad:
            print("  - " + b)
        return 1
    print("[t651] self-test: OK (three booking rules, the swap and its restore, the swap reaches t508 _leg, compare and render)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--only", default="", choices=["", "t629", "t630"])
    ap.add_argument("--symbols", default="")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.compare:
        return cmd_compare(a.only, [s for s in a.symbols.split(",") if s], a.write)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
