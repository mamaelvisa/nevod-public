# -*- coding: utf-8 -*-
"""T-422: diversification or leverage - a leg's marginal contribution to the joint floor.

WHY (registry, 23.09). Independent symbols are 5.6 of 23, but that was counted on RETURNS, while
capital is set by the FLOOR. If adding a leg never lowers the joint floor, a basket is not
diversification but a loan: more risk on the same capital, called a portfolio.

YARDSTICK - T-400's to the letter, the one T-475 used (t400_leg_weights.eval_weights over the legs
of t399_gross_summary): hourly floating and margin of the paid passports on ONE tape and ONE window
for every leg (accept 1), basket floor = 1.25 x (worst floating of the sum + half the peak margin).
A sum of single-leg curves stands in for a joint run; under the piggy rule every take leaves the
account at once, so one leg's profit never cushions another's floor and the legs do not interact.

MEASURES
  1. Shapley value of each leg in the joint floor: the mean of floor(S + leg) - floor(S) over PERMS
     random orders (accept 2 - the order of addition does not decide), with the share of orders in
     which adding the leg LOWERED the floor and the lowest such step.
  2. Saving: the sum of single floors against the joint floor, all legs and the mother's basket.
  3. The saving split in three exact parts (accept 3):
       margin peaks that do not coincide           - sum of peaks minus the peak of the sum;
       floating troughs that do not coincide        - the same on the NEGATIVE parts only;
       the other side of the move (offset)          - positive floating of other legs in the trough
                                                      hour, the only way one leg can PAY for another.
  4. Prediction (3): rank correlation between a leg's currency overlap with the rest of the set and
     the share of its own floor it adds to the joint one.
The floor is one event (T-417), so both halves of the window are printed next to the full one.

    python -X utf8 scripts/t422_marginal_floor.py
    python -X utf8 scripts/t422_marginal_floor.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T422_marginal_floor.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T422_marginal_floor.json")
MOTHER_JSON = os.path.join(ROOT, "docs", "reports", "T450_mother_basket.piggy.json")
PERMS = 400
SEED = 20260927
EPS = 1e-6


def floor_parts(np, F, M):
    """(floor, worst floating of the sum, peak margin of the sum) of the rows F, M taken together."""
    import t400_leg_weights as T4
    if not len(F):
        return 0.0, 0.0, 0.0
    fmin = float(F.sum(axis=0).min())
    peak = float(M.sum(axis=0).max())
    return T4.RESERVE_MULT * (abs(min(0.0, fmin)) + T4.MARGIN_W * peak), fmin, peak


def shapley(np, F, M, subset, perms=PERMS, seed=SEED) -> dict:
    """Mean marginal floor of every leg over random orders of addition (Monte Carlo Shapley)."""
    import t400_leg_weights as T4
    rng = random.Random(seed)
    T = F.shape[1]
    acc = {i: 0.0 for i in subset}
    neg = {i: 0 for i in subset}
    low = {i: float("inf") for i in subset}
    fs = np.zeros(T)
    ms = np.zeros(T)
    for _ in range(perms):
        order = list(subset)
        rng.shuffle(order)
        fs[:] = 0.0
        ms[:] = 0.0
        prev = 0.0
        for i in order:
            np.add(fs, F[i], out=fs)
            np.add(ms, M[i], out=ms)
            cur = T4.RESERVE_MULT * (abs(min(0.0, float(fs.min()))) + T4.MARGIN_W * float(ms.max()))
            d = cur - prev
            acc[i] += d
            if d < -EPS:
                neg[i] += 1
            low[i] = min(low[i], d)
            prev = cur
    return {i: {"phi": acc[i] / perms, "neg_share": neg[i] / float(perms), "low": low[i]} for i in subset}


def decompose(np, F, M, subset) -> dict:
    """The saving of the set against its legs alone, split in three exact parts (all >= 0)."""
    import t400_leg_weights as T4
    Fs, Ms = F[subset], M[subset]
    neg = np.minimum(Fs, 0.0)
    single_f = float(sum(abs(min(0.0, float(r.min()))) for r in Fs))
    single_m = float(sum(float(r.max()) for r in Ms))
    joint_f = abs(min(0.0, float(Fs.sum(axis=0).min())))
    joint_neg = abs(float(neg.sum(axis=0).min()))
    joint_m = float(Ms.sum(axis=0).max())
    k, w = T4.RESERVE_MULT, T4.MARGIN_W
    single = k * (single_f + w * single_m)
    joint = k * (joint_f + w * joint_m)
    parts = {"margin_timing": k * w * (single_m - joint_m),
             "trough_timing": k * (single_f - joint_neg),
             "offset": k * (joint_neg - joint_f)}
    return {"single_sum": single, "joint": joint, "saving": single - joint, "parts": parts}


def currencies(sym: str) -> set:
    s = sym.upper()
    return {s[:3], s[3:6]} if len(s) >= 6 else {s}


def overlap(syms: list, subset: list) -> dict:
    """How many OTHER legs of the set share a currency with the leg."""
    return {i: sum(1 for j in subset if j != i and currencies(syms[i]) & currencies(syms[j])) for i in subset}


def judge_set(np, name, subset, F, M, syms, perms, seed, hours=None) -> dict:
    import datetime as dt
    import rank_signal as RS
    sh = shapley(np, F, M, subset, perms, seed)
    alone = {i: floor_parts(np, F[[i]], M[[i]])[0] for i in subset}
    dec = decompose(np, F, M, subset)
    ov = overlap(syms, subset)
    share = {i: (sh[i]["phi"] / alone[i]) if alone[i] > 0 else float("nan") for i in subset}
    keys = [i for i in subset if share[i] == share[i]]
    rho = RS.spearman([ov[i] for i in keys], [share[i] for i in keys]) if len(keys) >= 4 else None
    # WHICH EVENT sets the joint floor: the hour of the worst summed floating and each leg's value in it
    tot = F[subset].sum(axis=0)
    t_star = int(tot.argmin())
    when = (dt.datetime.fromtimestamp(int(hours[t_star]), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:00")
            if hours is not None and len(hours) else str(t_star))
    in_trough = {i: float(F[i, t_star]) for i in subset}
    return {"name": name, "legs": [syms[i] for i in subset],
            "rows": [{"sym": syms[i], "alone": alone[i], "phi": sh[i]["phi"], "share": share[i],
                      "neg_share": sh[i]["neg_share"], "low": sh[i]["low"], "overlap": ov[i]}
                     for i in subset],
            "phi_sum": sum(sh[i]["phi"] for i in subset), "dec": dec, "rho_overlap": rho,
            "neg_phi": sum(1 for i in subset if sh[i]["phi"] < -EPS),
            "trough_hour": when, "trough_sum": float(tot[t_star]),
            "in_trough": {syms[i]: v for i, v in in_trough.items()},
            "neg_any": sum(1 for i in subset if sh[i]["neg_share"] > 0.0)}


def transfer(res: dict) -> dict:
    """Does a leg's place in the joint floor carry over from half A to half B (all legs)?"""
    import rank_signal as RS
    J = {(r["name"], r["window"]): r for r in res["judged"]}
    name = next(k[0] for k in J if k[1] == "половина A" and k[0].startswith("все"))
    A = {x["sym"]: x for x in J[(name, "половина A")]["rows"]}
    B = {x["sym"]: x for x in J[(name, "половина B")]["rows"]}
    syms = sorted(set(A) & set(B))
    out = {}
    for key, label in (("alone", "пол ноги в одиночку"), ("phi", "вклад ноги в общий пол"),
                       ("share", "доля своего пола, которую нога вносит в общий")):
        out[key] = RS.signal([A[s][key] for s in syms], [B[s][key] for s in syms], label)
    return out


def run(perms: int = PERMS) -> tuple:
    import numpy as np
    import t399_gross_summary as G
    import t400_leg_weights as T4
    legs, cards, head = G.load_legs(verbose=False)
    book, window, deposit, _notes = head
    names = [l["symbol"] for l in legs if not l["banned"]]
    months = sorted({k for l in legs for k in l["monthly"]})
    mid = G.month_epoch(months[len(months) // 2])
    lo_all, hi_all = G.month_epoch(months[0]), G.month_epoch(months[-1]) + 1
    hours, F, M, sel = T4.build_matrix(legs, names)
    syms = [l["symbol"] for l in sel]
    cycles = {l["symbol"]: len(l.get("cycles") or []) for l in sel}
    mother = [syms.index(s) for s in json.load(io.open(MOTHER_JSON, encoding="utf-8"))["chosen"] if s in syms]
    sets = [("все %d ног" % len(sel), list(range(len(sel)))), ("корзина матери", mother)]
    windows = [("всё окно", lo_all, hi_all), ("половина A", lo_all, mid), ("половина B", mid, hi_all)]
    res = {"syms": syms, "book": book, "window": list(window), "deposit": deposit, "cycles": cycles,
           "perms": perms, "months": [months[0], months[-1]], "mid": months[len(months) // 2], "judged": []}
    for k, (wname, lo, hi) in enumerate(windows):
        _hs, Fw, Mw = T4.slice_matrix(hours, F, M, lo, hi)
        for j, (sname, sub) in enumerate(sets):
            r = judge_set(np, sname, sub, Fw, Mw, syms, perms, SEED + 10 * k + j, hours=_hs)
            r["window"] = wname
            res["judged"].append(r)
    res["transfer"] = transfer(res)
    return res, cards


def _pct(x, base):
    return 100.0 * x / base if base else float("nan")


def render(res: dict, cards) -> list:
    """table:ok - rows are LEGS of one set on one window, not arms of a run: the question is each
    leg's share of the joint floor, not a lever against a baseline; there is no income here, and the
    cycle count of every leg is printed in its row."""
    import costbook
    from provenance import stamp
    L = ["T-422: ДИВЕРСИФИКАЦИЯ ИЛИ ПЛЕЧО - ПРЕДЕЛЬНЫЙ ВКЛАД НОГИ В ОБЩИЙ ПОЛ",
         stamp(profile="платная книга, паспорта с часовыми кривыми (t399)", window="%s..%s" % tuple(res["window"]),
               units={"деньги": "USD", "депозит паспорта": int(res["deposit"])},
               source="мерка T-400: t400_leg_weights по кривым t399_gross_summary"),
         costbook.header_line(cards), "",
         "Вклад ноги - сколько пола она добавляет, если её поставить в корзину последней из случайного",
         "набора, в среднем по %d случайным порядкам добавления (значение Шепли). Сумма вкладов равна" % res["perms"],
         "общему полу корзины. Отрицательный вклад - нога СНИЖАЕТ общий пол: настоящая диверсификация.",
         "Половины окна: A до %s, B с %s." % (res["mid"], res["mid"]), ""]
    for r in res["judged"]:
        d = r["dec"]
        L.append("%s, %s (%d ног): пол каждой отдельно в сумме %.0f, общий пол %.0f, экономия %.0f (%.1f%%)" % (
            r["name"].upper(), r["window"], len(r["legs"]), d["single_sum"], d["joint"], d["saving"],
            _pct(d["saving"], d["single_sum"])))
        p = d["parts"]
        L.append("   из экономии: пики маржи не совпали %.0f (%.1f%%), провалы плавающей не совпали %.0f (%.1f%%),"
                 % (p["margin_timing"], _pct(p["margin_timing"], d["saving"]),
                    p["trough_timing"], _pct(p["trough_timing"], d["saving"])))
        L.append("   другая сторона движения (плюс других ног в час провала) %.1f (%.1f%%)"
                 % (p["offset"], _pct(p["offset"], d["saving"])))
        L.append("   ног с отрицательным вкладом: %d; ног, которые хоть в одном порядке снижали пол: %d; "
                 "сумма вкладов %.0f" % (r["neg_phi"], r["neg_any"], r["phi_sum"]))
        L.append("   связь пересечения валют с долей вклада: rho %s"
                 % (("%+.2f" % r["rho_overlap"]) if r["rho_overlap"] is not None else "-"))
        top = sorted(r["in_trough"].items(), key=lambda kv: kv[1])[:4]  # rank:ok - display order
        L.append("   час общего провала %s, плавающая суммы %.0f; глубже всех в нём: %s; в плюсе в нём ног: %d" % (
            r["trough_hour"], r["trough_sum"], ", ".join("%s %.0f" % kv for kv in top),
            sum(1 for v in r["in_trough"].values() if v > 0)))
        L.append("   %-8s %8s %8s %8s %9s %9s %6s %7s" % ("нога", "один", "вклад", "доля", "снижал", "худший", "общих",
                                                     "циклов"))
        for x in sorted(r["rows"], key=lambda z: z["share"]):  # rank:ok - display order, nothing is selected
            L.append("   %-8s %8.0f %8.0f %7.0f%% %8.1f%% %9.0f %6d %7d" % (
                x["sym"], x["alone"], x["phi"], 100.0 * x["share"], 100.0 * x["neg_share"], x["low"],
                x["overlap"], res["cycles"].get(x["sym"], 0)))
        L.append("")
    tr = res.get("transfer") or transfer(res)
    L.append("ПЕРЕНОСИТСЯ ЛИ МЕСТО НОГИ В ОБЩЕМ ПОЛУ С ПОЛОВИНЫ A НА B (все ноги, мерка rank_signal):")
    for key in ("alone", "phi", "share"):
        t = tr[key]
        L.append("   %-46s rho %+.2f, дрейф к разбросу %.2f - %s" % (t["name"], t["rho"], t["ratio"], t["verdict"]))
    L.append("")
    L += ["ЧИТАТЬ ТАК: один - пол ноги в одиночку; вклад - её доля общего пола (Шепли); доля - вклад к полу",
          "в одиночку; снижал - в какой доле порядков добавление ноги УМЕНЬШАЛО общий пол; худший - самый",
          "отрицательный шаг; общих - сколько других ног делят с ней валюту. Пол - формула T-400 по сумме",
          "кривых; по правилу копилки тейк одной ноги сразу уходит со счёта и пол другой не подпирает."]
    return L


def self_test() -> int:
    import numpy as np
    import t400_leg_weights as T4
    k, w = T4.RESERVE_MULT, T4.MARGIN_W
    # 1. two legs with troughs in different hours and one leg that is POSITIVE in the other's trough
    F = np.array([[-100.0, 0.0, 0.0], [0.0, -60.0, 0.0], [30.0, 0.0, -10.0]])
    M = np.array([[10.0, 0.0, 0.0], [0.0, 8.0, 0.0], [0.0, 0.0, 4.0]])
    dec = decompose(np, F, M, [0, 1, 2])
    single = k * ((100 + 60 + 10) + w * (10 + 8 + 4))
    joint = k * (abs(min(-70.0, -60.0, -10.0)) + w * 10.0)
    assert abs(dec["single_sum"] - single) < 1e-9 and abs(dec["joint"] - joint) < 1e-9, dec
    assert abs(sum(dec["parts"].values()) - dec["saving"]) < 1e-9, dec
    assert dec["parts"]["offset"] > 0 and all(v >= -1e-9 for v in dec["parts"].values()), dec
    # 2. Shapley is efficient: the values add up to the joint floor, in any number of orders
    sh = shapley(np, F, M, [0, 1, 2], perms=200, seed=1)
    assert abs(sum(v["phi"] for v in sh.values()) - joint) < 1e-6, sh
    # 3. the leg that pays for the others' trough has a NEGATIVE step in some order
    assert sh[2]["neg_share"] > 0.0 and sh[2]["low"] < 0.0, sh
    # 4. two identical legs share the floor equally and never lower it
    F2 = np.array([[-50.0, 0.0], [-50.0, 0.0]])
    M2 = np.array([[5.0, 5.0], [5.0, 5.0]])
    sh2 = shapley(np, F2, M2, [0, 1], perms=50, seed=2)
    assert abs(sh2[0]["phi"] - sh2[1]["phi"]) < 1e-9 and sh2[0]["neg_share"] == 0.0, sh2
    assert decompose(np, F2, M2, [0, 1])["saving"] == 0.0
    # 5. currencies and overlap
    assert currencies("NZDCHF") == {"NZD", "CHF"}
    assert overlap(["NZDCHF", "USDJPY", "GBPCHF"], [0, 1, 2]) == {0: 1, 1: 0, 2: 1}
    print("t422 self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split(NL)[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--perms", type=int, default=PERMS)
    ap.add_argument("--from-json", action="store_true", help="re-render the report from the saved json")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.from_json:
        import t399_gross_summary as G
        res = json.load(io.open(OUT_JSON, encoding="utf-8"))
        res["transfer"] = transfer(res)
        cards = G.load_legs(verbose=False)[1]
    else:
        res, cards = run(a.perms)
    lines = render(res, cards)
    io.open(OUT_TXT, "w", encoding="utf-8", newline=NL).write(NL.join(lines) + NL)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    print(NL.join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
