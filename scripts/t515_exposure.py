# -*- coding: utf-8 -*-
"""T-515 item 1: HOW OFTEN does the armed 'Invalid stops' fallback leak after a whole-side close (depth, age, ...)?

THE DEFECT (found by the independent read of the T-514 commit, docs/tasks.yaml T-515): a basket that reaches knee k arms a fallback stage (_tp_invalid_stage); a close of the whole side on the SAME tick (by depth or by age)
does not reset it, and the first knee of the NEXT basket is then force-closed two ticks after its birth - a close with no counterpart in the EA. Signature in a run document: after a cycle closed by anything but a take
profit, the NEXT cycle of the same side is a closed 1-level cycle that lives under 5 seconds.

THE SIGNATURE ALSO HAS A NATURAL RATE (a first knee that takes profit within seconds is ordinary: 384 of 67 413 cycles of the 22 champions, 0.6%), so the census prints the baseline next to the count and the EXCESS over it:
a leak count is evidence of the defect only above that rate.

    python -X utf8 scripts/t515_exposure.py --self-test
    python -X utf8 scripts/t515_exposure.py                      # the champion cards (T215) and the study families T340, T351, T362, T365
    python -X utf8 scripts/t515_exposure.py --dirs "T3*" --write docs/reports/T515_exposure.txt

Reads cards only (cardfile), writes nothing but the optional --write file. One process, one card at a time: it competes with a running campaign for a disk, not for cores.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import io
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SHORT_S = 5.0                                   # a first knee force-closed two ticks after its birth lives well under this
DEFAULT_DIRS = ("T340*", "T351*", "T362*", "T365*")
OWN_REASONS = ("tp", None, "riskoff")           # closes that are NOT the subject: a take profit, an open cycle, and the T-514 reaction (its own reset was added with it)


def _ts(s) -> dt.datetime:
    """'2020-01-01T10:00:01' with or without a fraction of any length (the documents write nine digits; a timestamp WITHOUT one used to parse as None and a leak went uncounted: T-521, dw-09 F3)."""
    t = str(s)
    if len(t) > 10 and t[10] == " ":                      # T-525 (dw-12 B-L5): a space separator parses like the T one (the successor search of t514 already accepted both), not as an unparseable life = no leak
        t = t[:10] + "T" + t[11:]
    frac = ""
    if len(t) > 19 and t[19] == ".":
        d = 20
        while d < len(t) and t[d].isdigit():
            d += 1
        frac = t[20:d]
    return dt.datetime.strptime(t[:19] + "." + (frac + "000000")[:6], "%Y-%m-%dT%H:%M:%S.%f")


def _life(c: dict):
    f = _ts
    try:
        return (f(c["close_time"]) - f(c["open_time"])).total_seconds()
    except (KeyError, TypeError, ValueError):
        return None


def census(raw: list) -> dict:
    """One run document's cycles -> {cycles, reasons, after, leaks, leak_profit, short1, base_n}:
    after   = cycles that sit right after a closed non-tp close of the SAME side and have a successor;
    leaks   = of those, the successor is a closed 1-level cycle living under SHORT_S;
    short1  = closed 1-level cycles under SHORT_S whose predecessor was a TAKE-PROFIT close (or the first of its side): the natural rate numerator, base_n its denominator."""
    reasons = collections.Counter(c.get("close_reason") for c in raw)
    by_side = {}
    for c in raw:
        by_side.setdefault(c.get("direction"), []).append(c)
    after = leaks = short1 = base_n = 0
    leak_profit = 0.0
    for cs in by_side.values():
        cs = [c for c in cs if c.get("open_time")]
        cs.sort(key=lambda c: str(c["open_time"]))
        for i, c in enumerate(cs):
            prev = cs[i - 1] if i else None
            prev_non_tp = prev is not None and prev.get("closed") and prev.get("close_reason") not in OWN_REASONS
            lf = _life(c)
            short = c.get("levels") == 1 and c.get("closed") and lf is not None and lf < SHORT_S
            if prev_non_tp:
                after += 1
                if short:
                    leaks += 1
                    leak_profit += float(c.get("profit") or 0.0)
            else:
                base_n += 1
                short1 += 1 if short else 0
    return {"cycles": len(raw), "reasons": dict(reasons), "after": after, "leaks": leaks, "leak_profit": leak_profit, "short1": short1, "base_n": base_n}


def merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k in ("cycles", "after", "leaks", "leak_profit", "short1", "base_n"):
        out[k] = a.get(k, 0) + b.get(k, 0)
    r = collections.Counter(a.get("reasons") or {})
    r.update(b.get("reasons") or {})
    out["reasons"] = dict(r)
    return out


def card_cycles(path: str) -> list:
    from python_bridge.catalog import cardfile
    import t485_reserve as R
    c = cardfile.read_json(path)
    pl = (c.get("payload") or {}) if isinstance(c, dict) else {}
    return R.cycles_raw(pl.get("cycles")) if pl.get("cycles") is not None else []


def champion_cycles() -> list:
    """[(label, cycles_raw)] of the 22 T215 champion control cards (all closes are take profits there: the exposure of the champions is the one asked for first)."""
    import t508_floor_levers as T
    return [("T215_champions", d.get("cycles_raw") or []) for d in T.load_card_docs(None)]


def scan(patterns, log=print) -> dict:
    """{label: census} - one label per catalog directory family; cards that cannot be read are counted, not hidden."""
    out, bad = {}, 0
    out["T215_champions"] = {}
    for _lab, raw in champion_cycles():
        out["T215_champions"] = merge(out["T215_champions"], census(raw)) if out["T215_champions"] else census(raw)
    for pat in patterns:
        for d in sorted(glob.glob(os.path.join(ROOT, "run_catalog", pat))):
            if not os.path.isdir(d):
                continue
            lab = os.path.basename(d)
            n_cards = 0
            for f in sorted(glob.glob(os.path.join(d, "**", "*.json*"), recursive=True)):
                try:
                    raw = card_cycles(f)
                except Exception as e:                                # noqa: BLE001
                    bad += 1
                    log("[T-515] не читается %s: %s" % (os.path.relpath(f, ROOT), str(e)[:80]))
                    continue
                if not raw:
                    continue
                n_cards += 1
                out[lab] = merge(out[lab], census(raw)) if lab in out else census(raw)
                out[lab]["cards"] = out[lab].get("cards", 0) + 1
            log("[T-515] %s: %d карточек с циклами" % (lab, n_cards))
    out["_unreadable"] = bad
    return out


def render(res: dict) -> str:
    L = ["T-515: ПРОВЕРКА ЧАСТОТЫ ДЫРЫ ЗАПАСНОГО ВЫХОДА 'Invalid stops' ПОСЛЕ ЗАКРЫТИЯ ВСЕЙ СТОРОНЫ (чемпионы T215 и семейства исследований)",
         "ПРОИСХОЖДЕНИЕ: scripts/t515_exposure.py, %s; признак: после цикла, закрытого НЕ тейком (глубина, возраст и др.; riskoff исключён), следующий цикл той же стороны - закрытый одноколенный, живущий меньше %.0f с;" % (time.strftime("%Y-%m-%d %H:%M"), SHORT_S),
         "у признака есть естественная частота (первое колено, взявшее тейк за секунды) - она считается по циклам, чему предшествовал тейк, и вычитается: утечка - это превышение над ней", ""]
    L.append("%-26s %6s %8s | %-34s | %7s %6s %9s | %7s %9s %8s" % ("семейство", "карт.", "циклов", "закрытия не тейком", "после", "утечек", "$ утечек", "база", "ожидалось", "превыш."))
    tot = {}
    exp_fam = 0.0                                                    # the expectation summed over the families, each at ITS OWN natural rate (they run from 0.00% to 0.61%)
    for lab, c in sorted(res.items()):
        if lab.startswith("_") or not c:
            continue
        non = {k: v for k, v in c["reasons"].items() if k not in OWN_REASONS}
        base = (c["short1"] / c["base_n"]) if c["base_n"] else 0.0
        exp = base * c["after"]
        exp_fam += exp
        L.append("%-26s %6s %8d | %-34s | %7d %6d %9.1f | %6.2f%% %9.1f %+8.1f" % (lab, c.get("cards", 22) if lab == "T215_champions" else c.get("cards", 0), c["cycles"],
                                                                                  ", ".join("%s %d" % (k, v) for k, v in sorted(non.items(), key=lambda x: str(x[0]))) or "-", c["after"], c["leaks"], c["leak_profit"], 100 * base, exp, c["leaks"] - exp))
        tot = merge(tot, c) if tot else dict(c)
    if tot:
        base = (tot["short1"] / tot["base_n"]) if tot["base_n"] else 0.0
        exp = base * tot["after"]
        L.append("")
        L.append("ИТОГО: циклов %d, закрытий не тейком %d (из них с наследником %d), признак утечки у %d (%.1f $ их прибыли/убытка), естественная частота %.2f%% по всем вместе -> ожидалось %.1f, превышение %+.1f; по частотам семейств (каждое по своей) ожидалось %.1f, превышение %+.1f" % (
            tot["cycles"], sum(v for k, v in tot["reasons"].items() if k not in OWN_REASONS), tot["after"], tot["leaks"], tot["leak_profit"], 100 * base, exp, tot["leaks"] - exp, exp_fam, tot["leaks"] - exp_fam))
    if res.get("_unreadable"):
        L.append("НЕ ПРОЧИТАНО карточек: %d (названо, не скрыто)" % res["_unreadable"])
    return "\n".join(L) + "\n"


def self_test() -> int:
    def cyc(side, lv, o, c, reason, pnl=1.0, closed=True):
        return {"direction": side, "levels": lv, "open_time": o, "close_time": c, "close_reason": reason, "profit": pnl, "closed": closed}
    t = lambda s: "2020-01-01T%s.000000000" % s                  # noqa: E731
    # a depth close, then a 1-level cycle that lives 2 s: ONE leak, counted with its profit
    r1 = [cyc(1, 6, t("00:00:00"), t("10:00:00"), "basket_depth", -50.0), cyc(1, 1, t("10:00:01"), t("10:00:03"), "tp", -0.1), cyc(1, 1, t("11:00:00"), t("12:00:00"), "tp", 2.0)]
    c1 = census(r1)
    assert c1["after"] == 1 and c1["leaks"] == 1 and abs(c1["leak_profit"] + 0.1) < 1e-9 and c1["reasons"] == {"basket_depth": 1, "tp": 2}, c1
    # the same successor after a TAKE PROFIT is the natural rate, not a leak: after 0, short1 1 of base_n 2
    r2 = [cyc(1, 3, t("00:00:00"), t("10:00:00"), "tp", 5.0), cyc(1, 1, t("10:00:01"), t("10:00:03"), "tp", 0.5)]
    c2 = census(r2)
    assert c2["after"] == 0 and c2["leaks"] == 0 and c2["short1"] == 1 and c2["base_n"] == 2, c2
    # a slow successor after a depth close: exposed, not a leak; the other side does not count; an own (riskoff) close is not the subject
    r3 = [cyc(1, 6, t("00:00:00"), t("10:00:00"), "basket_age", -9.0), cyc(1, 1, t("10:00:01"), t("14:00:00"), "tp"), cyc(-1, 1, t("10:00:01"), t("10:00:02"), "tp")]
    c3 = census(r3)
    assert c3["after"] == 1 and c3["leaks"] == 0, c3
    r4 = [cyc(1, 6, t("00:00:00"), t("10:00:00"), "riskoff", -9.0), cyc(1, 1, t("10:00:01"), t("10:00:03"), "tp")]
    assert census(r4)["after"] == 0
    # a successor that is still open is not a leak (closed is required); merge adds the counters and the reason tables
    r5 = [cyc(1, 6, t("00:00:00"), t("10:00:00"), "basket_depth", -9.0), cyc(1, 1, t("10:00:01"), None, None, 0.0, closed=False)]
    assert census(r5)["leaks"] == 0
    m = merge(c1, c3)
    assert m["after"] == 2 and m["leaks"] == 1 and m["reasons"]["basket_depth"] == 1 and m["reasons"]["basket_age"] == 1, m
    txt = render({"X": dict(m, cards=2), "_unreadable": 0})
    assert "ИТОГО" in txt and "превышение" in txt and "basket_depth 1" in txt, txt
    print("t515_exposure self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--dirs", default=",".join(DEFAULT_DIRS), help="comma-separated glob patterns under run_catalog/")
    ap.add_argument("--write", metavar="PATH")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    txt = render(scan([p for p in a.dirs.split(",") if p]))
    if a.write:
        with io.open(a.write, "w", encoding="utf-8") as f:
            f.write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
