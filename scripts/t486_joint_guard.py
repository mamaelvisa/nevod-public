# -*- coding: utf-8 -*-
"""T-486 ITEM 1: HOW OFTEN THE MOTHER BASKET'S JOINT FLOATING REACHES 70% OF THE DEPOSIT - BEFORE ANY LIVE CODE.

The operator approved the T-366 guard for the live demo basket (28.09). A guard per LEG at a share of the deposit was
refused by a check (the legs' ordinary drawdowns are 3.7-6.8 k$ against a 1.4 k$ threshold); the analog of T-366 for
a shared account is a guard on the JOINT floating of all legs. This instrument asks the existing curves, free:

  * the joint account is the project's money machine itself - t268.withdrawal_machine, piggy rule - over the legs'
    hourly curves (t268.load_legs: floating and margin at the hour close, both sides, the plank's champion cards);
  * an EPISODE is a stretch where the joint floating stays below -threshold, closed when it recovers above half of it;
  * for each episode: when, how deep, whether the account without a guard died in it (stop-out 50% of margin);
  * the deposits are the live demo balances at deployment (27.09): Robo 10 269 (5 legs), Alfa 10 424 (4 legs).

The hour close under-states a tick-level minimum: a crossing counted here certainly happened, one missed here may
still have happened inside an hour - the report says so.

    python -X utf8 scripts/t486_joint_guard.py --self-test
    python -X utf8 scripts/t486_joint_guard.py
"""
# table:ok - a census of guard episodes on existing curves, no arms and no money verdict
import argparse
import datetime as dt
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

BOOKS = {"robo": (("USDJPY", "NZDCHF", "EURCAD", "GBPCAD", "NZDUSD"), 10269.0),
         "alfa": (("USDJPY", "GBPCAD", "NZDUSD", "EURCAD"), 10424.0)}
SHARE = 0.70
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T486_joint_guard.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T486_joint_guard.json")


def episodes(track: list, threshold: float) -> list:
    """track: [(epoch, equity, balance, cash)] -> [{start, end, min_floating, at_min}] of joint floating below
    -threshold, an episode closing when the floating recovers above -threshold/2 (a chatter at the line is one)."""
    out, cur = [], None
    for e, eq, bal, _cash in track:
        fl = eq - bal
        if cur is None and fl <= -threshold:
            cur = {"start": e, "end": e, "min_floating": fl, "at_min": e}
        elif cur is not None:
            cur["end"] = e
            if fl < cur["min_floating"]:
                cur["min_floating"], cur["at_min"] = fl, e
            if fl > -threshold / 2.0:
                out.append(cur)
                cur = None
    if cur is not None:
        out.append(cur)
    return out


def _d(e) -> str:
    return dt.datetime.fromtimestamp(int(e), dt.timezone.utc).strftime("%Y-%m-%d %H:%M") if e else "-"


def book(name: str, deposit: float = None) -> dict:
    import t268_mutual_aid as M
    import t485_reserve as T
    symbols, deposit0 = BOOKS[name]
    deposit = float(deposit or deposit0)
    terms = M.broker_terms(name)          # T-488: the book's REAL stop-out and hedge rule (Alfa 81%, X/C 1.0), never a silent 50
    legs_all = M.load_legs(profile=name, margin_x_over_c=terms["x_over_c"])
    legs = {s: legs_all[s] for s in symbols if s in legs_all}
    missing = [s for s in symbols if s not in legs_all]
    track = []
    wm = M.withdrawal_machine(legs, deposit, cushion=0.0, mode="tp", track=track, stop_out_pct=terms["stop_out"])
    # the piggy machine's own need of these legs over the whole window (T-485 need_of, rounded UP): the deposit a guard
    # census belongs at. The plank formula below (worst floating + half margin, x1.25) is NOT that number (cloud red-team
    # 29.09: T-486.1 called 13 989 "the model's piggy capital"; the piggy need was 11 0xx)
    segs = T.segments(legs)
    t0, t1 = T.span(segs)
    with T.broker(name):
        piggy_need = T.need_of(legs, t0, t1 + 1)["need"] if legs and t0 is not None else None
    thr = SHARE * deposit
    eps = episodes(track, thr)
    dead = wm.get("dead_at")
    for x in eps:
        x["died_in_it"] = bool(dead and x["start"] <= dead <= x["end"])
    try:
        joint = M.joint_capital(legs)
    except Exception:                                          # noqa: BLE001
        joint = None
    return {"book": name, "legs": sorted(legs), "missing": missing, "deposit": deposit, "threshold": thr,
            "terms": terms, "piggy_need": piggy_need,
            "hours": len(track), "alive": bool(wm.get("alive")), "dead_at": _d(dead), "cash": wm.get("cash"),
            "worst_joint_floating": min((eq - bal for _e, eq, bal, _c in track), default=0.0),
            "joint_capital": joint,
            "episodes": [dict(x, start_s=_d(x["start"]), end_s=_d(x["end"]), at_min_s=_d(x["at_min"])) for x in eps]}


def render(res: list) -> str:
    import provenance
    L = ["T-486 П.1: СОВМЕСТНЫЙ ПЛАВАЮЩИЙ КОРЗИНЫ МАТЕРИ ПРОТИВ 70% ДЕПОЗИТА - КАК ЧАСТО СРАБОТАЛ БЫ ГАРД СЧЁТА",
         provenance.stamp(profile="машина копилки t268 на совместном счёте, кривые ног планки (закрытие часа)",
                          units={"книг": len(res), "доля порога": SHARE}, window="окно карточек планки (2022-06..2026-07)",
                          source="t268_mutual_aid.load_legs, T215_plank_<книга>"), "",
         "Эпизод - отрезок, где совместный плавающий ниже -порога; кончается, когда вернулся выше половины порога.",
         "Закрытие часа занижает тиковый минимум: пересечение здесь было наверняка, пропущенное могло быть внутри часа.", ""]
    for r in res:
        L.append("%s: ноги %s%s; условия брокера: стоп-аут %.0f%%, margin_hedged/контракт %.2f (T-488); депозит %.0f, порог %.0f; "
                 "потребность копилки на всё окно %s; капитал по ФОРМУЛЕ ПЛАНКИ (худший плавающий + половина маржи, x1.25 - "
                 "это не потребность копилки) %s; худший совместный плавающий %.0f; счёт без гарда %s" % (
                     r["book"].upper(), ", ".join(r["legs"]),
                     (" (нет карточек: %s)" % ", ".join(r["missing"])) if r["missing"] else "",
                     r["terms"]["stop_out"], r["terms"]["x_over_c"], r["deposit"], r["threshold"],
                     "-" if r["piggy_need"] is None else "%.0f" % r["piggy_need"],
                     "-" if r["joint_capital"] is None else "%.0f" % r["joint_capital"],
                     r["worst_joint_floating"], "ДОЖИЛ" if r["alive"] else "УМЕР %s" % r["dead_at"]))
        if not r["episodes"]:
            L.append("  пересечений порога нет ни одного")
        for x in r["episodes"]:
            L.append("  %s .. %s  минимум %.0f (%s)%s" % (x["start_s"], x["end_s"], x["min_floating"], x["at_min_s"],
                                                         "  - В ЭТОМ ЭПИЗОДЕ СЧЁТ БЕЗ ГАРДА УМЕР" if x["died_in_it"] else ""))
        L.append("")
    return "\n".join(L) + "\n"


def self_test() -> int:
    H = 3600
    tr = [(i * H, 10000.0 + fl, 10000.0, 0.0) for i, fl in enumerate(
        [0, -3000, -7500, -7100, -7600, -3000, -2000, -8000, -9000, -1000, 0])]
    eps = episodes(tr, 7000.0)
    assert len(eps) == 2, eps                            # -7500/-7100/-7600 chatter is ONE, recovered at -3000
    assert eps[0]["min_floating"] == -7600.0 and eps[0]["start"] == 2 * H and eps[0]["end"] == 5 * H, eps[0]
    assert eps[1]["min_floating"] == -9000.0 and eps[1]["end"] == 9 * H, eps[1]
    assert episodes([(0, 10000.0, 10000.0, 0.0)], 7000.0) == []
    print("t486_joint_guard self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--deposits", default="", help="robo deposits to scan besides the live one, comma-separated "
                                                    "(the piggy need of the five legs first, then the plank formula's "
                                                    "13 989 and the ask 15 469)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    res = [book(b) for b in BOOKS]
    res += [book("robo", float(x)) for x in a.deposits.split(",") if x.strip()]
    text = render(res)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
