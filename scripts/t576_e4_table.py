# -*- coding: utf-8 -*-
"""T-576 / E4: THE SIX LEGS OF THE TAPE CONTROL ON ONE PAGE, AND THE JUDGEMENT OF THE PREDICTION WRITTEN BEFORE THE FIRST RUN (predict_1009h of T-576).

Every leg has its own report (docs/reports/T414_tape_swap_<LEG>.txt: one card, one window, four arms - our tape, our tape with the spread pad of the other one (median and mean) and the
Dukascopy tape).  This reads the result JSON of each leg (docs/reports/T414_tape_swap_<LEG>.json and its census) and prints, per leg: the liquidation income and the floor of the control and of
the foreign-tape arm with their changes dI and dF (a percent only on a positive base), the cycles and trades of both, the share of ticks and the spread ratio of the two tapes, the dI and dF of the
pad arms, and WHERE the floor of each arm is decided (the hour of the worst combined floating result: the same hour in both arms = the same event, another hour = a step of one event that one
tape has and the other has not: GBPCAD 22-26.09.2022, GBPNZD 21.08.2023).  Then the items of the prediction that can be judged from these numbers.

READ-ONLY, no engine.  A leg whose JSON is missing is named, never guessed.  The pilot leg AUDCAD (T-414.1, the same window and instrument) is shown as a reference row and not judged.

    python -X utf8 scripts/t576_e4_table.py [--write]          (prints; --write writes docs/reports/T576_e4_legs.txt)
    python -X utf8 scripts/t576_e4_table.py --self-test
"""
# table:ok - a summary of finished reports; the paired verdicts, the trades and the decomposition per arm are printed by scripts/t414_tape_swap.py through verdict_table (the figures here are read from it).
import argparse
import datetime as dt
import io
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORTS = os.path.join(ROOT, "docs", "reports")
OUT_TXT = os.path.join(REPORTS, "T576_e4_legs.txt")
LEGS = ("EURCAD", "GBPCAD", "GBPNZD", "NZDCHF", "NZDUSD", "USDCAD")
PILOT = ("AUDCAD",)
CONTROL, FOREIGN, PAD_MED, PAD_MEAN = "наша лента", "чужая лента", "наша+спред(мед)", "наша+спред(сред)"
BAND_DI = (-12.0, -2.0)          # predict_1009h (1): the median dI of the six lies in this band, percent
BAND_DF = (0.0, 20.0)            # (2): the median dF lies in this band
DF_BIG, DF_LOW = 25.0, -5.0      # (2): at least one leg above DF_BIG, none below DF_LOW
SAME_EVENT_HOURS = 48            # two worst hours closer than this are the same event
TIE_DI, TIE_DF = 2.0, 3.0        # predicted rule: |dI| <= 2 and |dF| <= 3 percent read as 'the tapes do not differ' for the leg


def pct(new, base):
    """Percent change of `new` against `base`, only on a positive base (None otherwise)."""
    if base is None or new is None or base <= 0:
        return None
    return 100.0 * (new - base) / base


def fmt_pct(v):
    return "-" if v is None else "%+.1f%%" % v


def fmt_num(v):
    return "-" if v is None else "%.0f" % v


def load_json(path):
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def worst_floating(metrics):
    """(epoch of the hour, value) of the worst combined floating result of the two sides (floating_min of long plus short); (None, None) when the curves are missing."""
    hc = (metrics or {}).get("hourly_curves") or {}
    lo, sh = hc.get("long") or {}, hc.get("short") or {}
    ep = lo.get("hour_epoch") or []
    n = min(len(ep), len(sh.get("hour_epoch") or []))
    if not n:
        return None, None
    best_i, best = None, None
    for i in range(n):
        a, b = (lo.get("floating_min") or [None] * n)[i], (sh.get("floating_min") or [None] * n)[i]
        tot = (0.0 if a is None else a) + (0.0 if b is None else b)
        if best is None or tot < best:
            best_i, best = i, tot
    return ep[best_i], best


def same_event(e1, e2, hours=SAME_EVENT_HOURS):
    """True when two worst hours (epochs) are less than `hours` apart; None when one is missing."""
    if e1 is None or e2 is None:
        return None
    return abs(e1 - e2) < hours * 3600


def tape_stats(census):
    """(share of ticks of the foreign tape against ours, ratio of the median monthly mean spreads foreign/ours) from the census JSON; None where it is missing."""
    try:
        t_o, t_f = census["robo"]["ticks"], census["duka"]["ticks"]
        so, sf = census["robo"]["spread_mean"], census["duka"]["spread_mean"]
    except (KeyError, TypeError):
        return None, None
    months = sorted(set(so) & set(sf))
    if not t_o or not months:
        return None, None
    mo = statistics.median(so[m] for m in months)
    mf = statistics.median(sf[m] for m in months)
    return 100.0 * t_f / t_o, (mf / mo if mo > 0 else None)


def leg_row(leg, root=REPORTS):
    """The figures of one leg from its result JSON, or {'leg': leg, 'missing': True}."""
    d = load_json(os.path.join(root, "T414_tape_swap_%s.json" % leg))
    if not d:
        return {"leg": leg, "missing": True}
    arms = {a["name"]: a for a in d.get("arms") or []}
    if CONTROL not in arms or FOREIGN not in arms:
        return {"leg": leg, "missing": True}
    c, f = arms[CONTROL]["metrics"], arms[FOREIGN]["metrics"]
    inc_c, inc_f = c.get("net_profit_liquidation"), f.get("net_profit_liquidation")
    fl_c, fl_f = c.get("equity_max_drawdown"), f.get("equity_max_drawdown")
    row = {"leg": leg, "missing": False, "card": d.get("card"), "window": d.get("window"), "inc_c": inc_c, "inc_f": inc_f, "fl_c": fl_c, "fl_f": fl_f,
           "dI": pct(inc_f, inc_c), "dF": pct(fl_f, fl_c), "cyc_c": c.get("cycles"), "cyc_f": f.get("cycles"), "tr_c": c.get("trades"), "tr_f": f.get("trades"),
           "ratio_c": (inc_c / fl_c) if inc_c is not None and fl_c else None, "ratio_f": (inc_f / fl_f) if inc_f is not None and fl_f else None}
    pad = arms.get(PAD_MED)
    row["pad_dI"] = pct(pad["metrics"].get("net_profit_liquidation"), inc_c) if pad else None
    row["pad_dF"] = pct(pad["metrics"].get("equity_max_drawdown"), fl_c) if pad else None
    row["ticks_share"], row["spread_x"] = tape_stats(load_json(os.path.join(root, "T414_tape_swap_%s.json.census" % leg)))
    ec, vc = worst_floating(c)
    ef, vf = worst_floating(f)
    row["w_c"], row["w_f"], row["v_c"], row["v_f"], row["same"] = ec, ef, vc, vf, same_event(ec, ef)
    return row


def hour_text(epoch):
    return "-" if epoch is None else dt.datetime.utcfromtimestamp(epoch).strftime("%Y-%m-%d %H:%M")


def judge(rows):
    """The items of predict_1009h that these figures can judge, over the finished legs of LEGS: [(item, words, verdict)] with verdict 'СБЫЛОСЬ' / 'МИМО' / 'ЖДЁТ'.
    The prediction wants all six legs; with fewer finished legs the verdicts are given on what exists and say 'ЖДЁТ' where the answer may still change."""
    done = [r for r in rows if r["leg"] in LEGS and not r["missing"]]
    out = []
    n = len(done)
    wait = n < len(LEGS)
    dI = [r["dI"] for r in done if r["dI"] is not None]
    dF = [r["dF"] for r in done if r["dF"] is not None]
    if dI:
        neg = sum(1 for v in dI if v < 0)
        med = statistics.median(dI)
        ok1 = neg >= 5
        out.append(("1a", "dI < 0 (доход ниже на ленте Dukascopy) не менее чем у 5 ног из 6: %d из %d готовых" % (neg, n), "ЖДЁТ" if wait and not ok1 and neg + (len(LEGS) - n) >= 5 else ("СБЫЛОСЬ" if ok1 else "МИМО")))
        out.append(("1b", "медиана dI в полосе %+.0f%%..%+.0f%%: %s" % (BAND_DI[0], BAND_DI[1], fmt_pct(med)), "ЖДЁТ" if wait else ("СБЫЛОСЬ" if BAND_DI[0] <= med <= BAND_DI[1] else "МИМО")))
    if dF:
        med = statistics.median(dF)
        out.append(("2a", "медиана dF в полосе %+.0f%%..%+.0f%%: %s" % (BAND_DF[0], BAND_DF[1], fmt_pct(med)), "ЖДЁТ" if wait else ("СБЫЛОСЬ" if BAND_DF[0] <= med <= BAND_DF[1] else "МИМО")))
        big = [r["leg"] for r in done if r["dF"] is not None and r["dF"] > DF_BIG]
        out.append(("2b", "хотя бы одна нога с dF выше %+.0f%%: %s" % (DF_BIG, ", ".join(big) if big else "нет"), "СБЫЛОСЬ" if big else ("ЖДЁТ" if wait else "МИМО")))
        low = [r["leg"] for r in done if r["dF"] is not None and r["dF"] < DF_LOW]
        out.append(("2c", "ни одной ноги с dF ниже %+.0f%%: %s" % (DF_LOW, ", ".join(low) if low else "таких нет"), "МИМО" if low else ("ЖДЁТ" if wait else "СБЫЛОСЬ")))
    if dI:
        top = max((r for r in done if r["dI"] is not None), key=lambda r: abs(r["dI"]))
        usd_done = any(r["leg"] == "USDCAD" for r in done)
        # the answer is final when USDCAD is finished and not the largest (the others can only add legs), or when all six are in
        v5 = "ЖДЁТ" if (wait and (not usd_done or top["leg"] == "USDCAD")) else ("СБЫЛОСЬ" if top["leg"] == "USDCAD" else "МИМО")
        out.append(("5", "наибольший |dI| из шести у USDCAD: пока наибольший у %s (%s)" % (top["leg"], fmt_pct(top["dI"])), v5))
    out.append(("6", "ни одной дыры дольше 48 часов вне закрытия рынка ни в одной из шести лент (нога с такой дырой не подписывается и не считается): отчёты есть у %d из %d" % (n, len(LEGS)),
                "СБЫЛОСЬ" if n == len(LEGS) else "ЖДЁТ"))
    return out


def render(rows, now):
    from provenance import stamp
    done = [r for r in rows if not r["missing"]]
    prov = stamp(profile="E4: те же карточки на ленте Robo и на ленте Dukascopy, полный рецепт издержек, четыре руки на ногу", units={"ног с результатом, с опытной": len(done)},
                 window="2022-06-20..2026-06-24 (окно прогона)", source="docs/reports/T414_tape_swap_<НОГА>.json и .census")
    L = ["T-576 / E4: ШЕСТЬ НОГ КОНТРОЛЯ ЛЕНТЫ НА ОДНОЙ СТРАНИЦЕ", prov,
         "сформирован %s скриптом scripts/t576_e4_table.py (только чтение результатов ног; деньги в единицах счёта карточки, ликвидация и пол - как в отчёте ноги)" % now.strftime("%d.%m.%Y %H:%M"), ""]
    L.append("ДЕНЬГИ: доход ликвидации и пол (просадка капитала) на нашей ленте (контроль) и на ленте Dukascopy; проценты только от положительной базы")
    L.append("нога     доход контр  доход чужая  dI       пол контр  пол чужая  dF        доход/пол контр  чужая   рука с надбавкой: dI      dF")
    for r in rows:
        if r["missing"]:
            L.append("%-8s нет результата ноги (JSON отсутствует или без обеих лент)" % r["leg"])
            continue
        L.append("%-8s %11s  %11s  %7s  %9s  %9s  %8s  %15s  %6s   %21s  %7s" % (
            r["leg"] + ("*" if r["leg"] in PILOT else ""), fmt_num(r["inc_c"]), fmt_num(r["inc_f"]), fmt_pct(r["dI"]), fmt_num(r["fl_c"]), fmt_num(r["fl_f"]), fmt_pct(r["dF"]),
            "-" if r["ratio_c"] is None else "%.3f" % r["ratio_c"], "-" if r["ratio_f"] is None else "%.3f" % r["ratio_f"], fmt_pct(r["pad_dI"]), fmt_pct(r["pad_dF"])))
    L.append("")
    L.append("ОБОРОТ И ЛЕНТА: циклы и сделки обеих рук, доля тиков ленты Dukascopy и во сколько раз шире её спред (медиана месячных средних)")
    L.append("нога     циклов контр  чужая   сделок контр  чужая   тиков чужой, %  спред чужой / наш")
    for r in rows:
        if r["missing"]:
            continue
        L.append("%-8s %12s  %6s  %12s  %6s  %14s  %s" % (r["leg"] + ("*" if r["leg"] in PILOT else ""), r["cyc_c"] if r["cyc_c"] is not None else "-", r["cyc_f"] if r["cyc_f"] is not None else "-",
                                                          r["tr_c"] if r["tr_c"] is not None else "-", r["tr_f"] if r["tr_f"] is not None else "-",
                                                          "-" if r["ticks_share"] is None else "%.1f" % r["ticks_share"], "-" if r["spread_x"] is None else "%.2f" % r["spread_x"]))
    L.append("")
    L.append("ГДЕ РЕШАЕТСЯ ПОЛ: час худшего суммарного плавающего результата в контроле и в руке Dukascopy (одно событие = один и тот же час; разные часы = ступенька, которая есть на одной ленте и нет на другой)")
    L.append("нога     контроль: час, плавающий        чужая: час, плавающий         события")
    for r in rows:
        if r["missing"]:
            continue
        L.append("%-8s %-17s %10s    %-17s %10s    %s" % (r["leg"] + ("*" if r["leg"] in PILOT else ""), hour_text(r["w_c"]), fmt_num(r["v_c"]), hour_text(r["w_f"]), fmt_num(r["v_f"]),
                                                          {True: "ТО ЖЕ (пол не от ленты)", False: "РАЗНЫЕ (ступенька)", None: "не определить"}[r["same"]]))
    L.append("")
    L.append("* опытная нога T-414.1, то же окно и тот же прибор; в суд не идёт")
    ties = [r["leg"] for r in rows if not r["missing"] and r["leg"] in LEGS and r["dI"] is not None and r["dF"] is not None and abs(r["dI"]) <= TIE_DI and abs(r["dF"]) <= TIE_DF]
    L.append("Ноги, где ленты 'не различаются' по записанному правилу (|dI| <= 2%% и |dF| <= 3%%): %s." % (", ".join(ties) if ties else "нет"))
    L.append("")
    L.append("СУД ПРОГНОЗА predict_1009h (T-576, записан 09.10 08:19 до первого счёта), пункты, которые судятся по этим числам:")
    for item, words, verdict in judge(rows):
        L.append("  (%s) %s - %s" % (item, words, verdict))
    L.append("  (3) порядок ног по годовому доход/пол одинаков на обеих лентах (ранговая корреляция по девяти ногам) и (4) доля ленты в разрыве лог-пола - НЕ СУДЯТСЯ здесь: нужны годовые отношения трёх прежних ног (AUDCAD, USDJPY, GBPCHF) и разрыв лог-пола T-414.")
    L.append("")
    L.append("ДОЛГ T-576: (3) и (4) по девяти ногам не посчитаны; проверка 'рука Robo воспроизводит карточку в пределах 1%' на подокне E4 не печатается (контроль T-556 на окне карточки повторил её до цикла).")
    L.append("ГРАНИЦА КОРПУСА. Шесть независимых ног одной эпохи 2022-2026, пары связаны общими событиями; лента Dukascopy - один из поставщиков, спред и плотность тиков у неё другие по построению.")
    return "\n".join(L).rstrip("\n") + "\n"


def run(write, root=REPORTS, now=None, out=None):
    rows = [leg_row(leg, root) for leg in PILOT + LEGS]
    text = render(rows, now or dt.datetime.now())
    if write:
        with io.open(out or OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return text


def self_test():
    import tempfile
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    check(pct(110, 100) == 10.0 and pct(90, 100) == -10.0 and pct(5, 0) is None and pct(5, -3) is None and pct(None, 5) is None and pct(5, None) is None, "pct: a percent change only on a positive base")
    check(fmt_pct(None) == "-" and fmt_pct(3.14159) == "+3.1%" and fmt_pct(-0.04) == "-0.0%" and fmt_num(None) == "-" and fmt_num(1234.6) == "1235", "formatting: a missing figure is '-', percents carry a sign")
    e0 = 1_700_000_000
    mt = {"hourly_curves": {"long": {"hour_epoch": [e0, e0 + 3600, e0 + 7200], "floating_min": [-5.0, -50.0, None]}, "short": {"hour_epoch": [e0, e0 + 3600, e0 + 7200], "floating_min": [-1.0, None, -70.0]}}}
    check(worst_floating(mt) == (e0 + 7200, -70.0) and worst_floating({}) == (None, None) and worst_floating({"hourly_curves": {"long": {"hour_epoch": [e0], "floating_min": [-3.0]}, "short": {"hour_epoch": [], "floating_min": []}}}) == (None, None),
          "worst_floating: the hour with the worst sum of the sides' floating minimum (a missing value counts as 0); no curves, no answer")
    mt2 = {"hourly_curves": {"long": {"hour_epoch": [e0, e0 + 3600], "floating_min": [-30.0, -20.0]}, "short": {"hour_epoch": [e0, e0 + 3600], "floating_min": [-30.0, -50.0]}}}
    check(worst_floating(mt2) == (e0 + 3600, -70.0), "worst_floating: the sum of the two sides at the SAME hour decides, not the worst side alone")
    check(same_event(e0, e0 + 47 * 3600) is True and same_event(e0, e0 + 48 * 3600) is False and same_event(None, e0) is None and same_event(e0, None) is None, "same_event: closer than 48 hours is one event")
    cen = {"robo": {"ticks": 1000, "spread_mean": {"2022-06": 1.0, "2022-07": 2.0, "2022-08": 6.0, "2022-09": 9.0}}, "duka": {"ticks": 500, "spread_mean": {"2022-06": 2.0, "2022-07": 4.0, "2022-08": 5.0}}}
    sh, sx = tape_stats(cen)
    check(sh == 50.0 and abs(sx - 2.0) < 1e-12 and tape_stats({}) == (None, None) and tape_stats(None) == (None, None) and tape_stats({"robo": {"ticks": 0, "spread_mean": {"a": 1.0}}, "duka": {"ticks": 5, "spread_mean": {"a": 1.0}}}) == (None, None),
          "tape_stats: the share of ticks and the ratio of the median monthly mean spreads over the months both tapes have; no census, no figure")

    def arm(name, inc, fl, cyc, tr, curves=None):
        m = {"net_profit_liquidation": inc, "equity_max_drawdown": fl, "cycles": cyc, "trades": tr}
        if curves is not None:
            m["hourly_curves"] = curves
        return {"name": name, "metrics": m, "tick_count": 1, "spread_pad_pips": 0.0}

    def curves(ep, vals):
        return {"long": {"hour_epoch": ep, "floating_min": vals}, "short": {"hour_epoch": ep, "floating_min": [0.0] * len(ep)}}

    with tempfile.TemporaryDirectory() as td:
        def put(leg, ic, fc, i_f, ff, ev_c, ev_f, census=True, with_foreign=True, d=None, with_curves=True):
            d = d or td
            arms = [arm(CONTROL, ic, fc, 100, 100, curves([e0, e0 + 3600 * 100], [-10.0, ev_c]) if with_curves else None), arm(PAD_MED, ic * 0.9, fc * 1.1, 90, 90)]
            if with_foreign:
                arms.append(arm(FOREIGN, i_f, ff, 80, 85, curves([e0, e0 + 3600 * 100], [-10.0, ev_f]) if with_curves else None))
            with io.open(os.path.join(d, "T414_tape_swap_%s.json" % leg), "w", encoding="utf-8") as fh:
                json.dump({"card": "abc", "window": ["2022-06-20", "2026-06-24"], "deposit": 90000.0, "arms": arms}, fh)
            if census:
                with io.open(os.path.join(d, "T414_tape_swap_%s.json.census" % leg), "w", encoding="utf-8") as fh:
                    json.dump(cen, fh)
        put("EURCAD", 1000.0, 100.0, 800.0, 150.0, -50.0, -60.0)
        put("GBPCAD", 2000.0, 200.0, 1900.0, 600.0, -80.0, -90.0)
        put("GBPNZD", 500.0, 0.0, 400.0, 50.0, -1.0, -2.0, census=False)
        put("NZDUSD", 1000.0, 100.0, 1100.0, 98.0, -5.0, -5.0)
        put("AUDCAD", 1000.0, 100.0, 960.0, 140.0, -5.0, -5.0)
        put("USDCAD", 1000.0, 100.0, 500.0, 100.0, -5.0, -5.0, with_foreign=False)
        r1, r2, r3, r4, r5, r6 = (leg_row(g, td) for g in ("EURCAD", "GBPCAD", "GBPNZD", "NZDUSD", "AUDCAD", "USDCAD"))
        check(r1["dI"] == -20.0 and r1["dF"] == 50.0 and r1["inc_c"] == 1000.0 and r1["fl_f"] == 150.0 and r1["cyc_c"] == 100 and r1["cyc_f"] == 80 and r1["tr_c"] == 100 and r1["tr_f"] == 85
              and abs(r1["ratio_c"] - 10.0) < 1e-12 and abs(r1["ratio_f"] - 800.0 / 150.0) < 1e-12 and abs(r1["pad_dI"] + 10.0) < 1e-9 and abs(r1["pad_dF"] - 10.0) < 1e-9 and r1["ticks_share"] == 50.0 and r1["card"] == "abc",
              "leg_row: dI and dF of the foreign arm against the control, the ratios, the cycles and trades of both arms, the pad arm and the tape share are read from the JSON: %r" % ({k: r1[k] for k in ("dI", "dF", "pad_dI", "pad_dF")},))
        check(r1["same"] is True and r2["same"] is True and r1["w_c"] == e0 + 3600 * 100 and r1["v_c"] == -50.0 and r1["v_f"] == -60.0, "leg_row: the worst hour of each arm and whether it is the same event")
        r_step = leg_row("GBPCAD", td)
        with io.open(os.path.join(td, "T414_tape_swap_GBPCAD.json"), encoding="utf-8") as fh:
            dd = json.load(fh)
        dd["arms"][2]["metrics"]["hourly_curves"] = curves([e0, e0 + 3600 * 300], [-10.0, -900.0])
        with io.open(os.path.join(td, "T414_tape_swap_GBPCAD.json"), "w", encoding="utf-8") as fh:
            json.dump(dd, fh)
        r_step = leg_row("GBPCAD", td)
        check(r_step["same"] is False and r_step["w_f"] == e0 + 3600 * 300, "leg_row: a worst hour more than 48 hours from the control's is a different event")
        check(r3["dF"] is None and r3["dI"] == -20.0 and r3["ticks_share"] is None and r3["spread_x"] is None, "leg_row: a zero floor in the control gives no dF; a missing census gives no tape figures")
        check(r6["missing"] is True and leg_row("NOPE", td)["missing"] is True and r4["dI"] == 10.0, "leg_row: a leg without a foreign-tape arm or without a file is named missing, not guessed")
        put("EURCAD", 1000.0, 100.0, 800.0, 150.0, -50.0, -60.0)
        # ---- the judgement
        rows = [leg_row(g, td) for g in ("EURCAD", "GBPCAD", "GBPNZD", "NZDCHF", "NZDUSD", "USDCAD")]
        j = {k: (w, v) for k, w, v in judge(rows)}
        check(j["1a"] == ("dI < 0 (доход ниже на ленте Dukascopy) не менее чем у 5 ног из 6: 3 из 4 готовых", "ЖДЁТ") and j["6"][1] == "ЖДЁТ" and "отчёты есть у 4 из 6" in j["6"][0],
              "judge: four of six legs finished, three negative: the count says how many finished and the verdict waits (3 + the 2 legs to come can still reach 5)")
        full = []
        for i, (ic, fl_f_, inc_f_) in enumerate([(1000, 100, 900), (1000, 100, 910), (1000, 100, 920), (1000, 100, 930), (1000, 100, 940), (1000, 100, 950)]):
            full.append({"leg": LEGS[i], "missing": False, "dI": pct(inc_f_, ic), "dF": pct(fl_f_, 100.0)})
        jf = {k: v for k, w, v in judge(full)}
        check(jf["1a"] == "СБЫЛОСЬ" and jf["1b"] == "СБЫЛОСЬ" and jf["2a"] == "СБЫЛОСЬ" and jf["2b"] == "МИМО" and jf["2c"] == "СБЫЛОСЬ" and jf["5"] == "МИМО" and jf["6"] == "СБЫЛОСЬ",
              "judge: six finished legs - 6 of 6 negative, median -7.5 percent in the band, median dF 0 in the band, none above +25, none below -5, the largest |dI| is not USDCAD: %r" % (jf,))
        for k in range(6):
            full[k]["dF"] = [30.0, 5.0, 10.0, -6.0, 15.0, 25.0][k]
        jg = {k: v for k, w, v in judge(full)}
        check(jg["2a"] == "СБЫЛОСЬ" and jg["2b"] == "СБЫЛОСЬ" and jg["2c"] == "МИМО", "judge: a leg above +25 percent satisfies 2b, a leg below -5 percent breaks 2c, the median of 30, 5, 10, -6, 15, 25 is 12.5 (in the band)")
        def all_di(v):
            return {k: vv for k, w, vv in judge([dict(f, dI=v) for f in full])}["1b"]
        check(all_di(-12.0) == "СБЫЛОСЬ" and all_di(-2.0) == "СБЫЛОСЬ" and all_di(-1.9) == "МИМО" and all_di(-12.1) == "МИМО", "judge: the band of the median dI is closed at -12 and -2 percent")
        zero = [dict(f, dI=0.0) for f in full]
        check({k: vv for k, w, vv in judge(zero)}["1a"] == "МИМО", "judge: a dI of zero is not 'lower'")
        low_edge = [dict(f, dF=-5.0) for f in full]
        big_edge = [dict(f, dF=25.0) for f in full]
        check({k: vv for k, w, vv in judge(low_edge)}["2c"] == "СБЫЛОСЬ" and {k: vv for k, w, vv in judge(big_edge)}["2b"] == "МИМО" and {k: vv for k, w, vv in judge([dict(f, dF=25.1) for f in full])}["2b"] == "СБЫЛОСЬ"
              and {k: vv for k, w, vv in judge([dict(f, dF=-5.1) for f in full])}["2c"] == "МИМО", "judge: exactly -5 percent is not below the limit, exactly +25 percent is not above it")
        flat = [dict(f, dF=0.0) for f in full]
        check({k: w for k, w, vv in judge(flat)}["2b"] == "хотя бы одна нога с dF выше +25%: нет" and {k: w for k, w, vv in judge([dict(flat[0], dF=30.0)] + flat[1:])}["2b"] == "хотя бы одна нога с dF выше +25%: EURCAD"
              and {k: w for k, w, vv in judge([dict(flat[0], dF=-6.0)] + flat[1:])}["2c"] == "ни одной ноги с dF ниже -5%: EURCAD" and {k: w for k, w, vv in judge(flat)}["2c"] == "ни одной ноги с dF ниже -5%: таких нет",
              "judge: the legs above and below the limits are named")
        check(judge(rows + [r5])[0][1] == judge(rows)[0][1] and judge(rows + [r5])[0][0] == judge(rows)[0][0], "judge: the pilot leg is not counted among the six")
        check(hour_text(e0) == "2023-11-14 22:13" and hour_text(None) == "-", "hour_text: the hour of an epoch to the minute, a missing one is '-'")
        jp = {k: vv for k, w, vv in judge(flat[:3])}
        check(jp["1b"] == "ЖДЁТ" and jp["2a"] == "ЖДЁТ" and jp["2b"] == "ЖДЁТ" and jp["2c"] == "ЖДЁТ", "judge: with three of six legs finished the median, the absence of a big leg and of a low leg still wait")
        j5 = {k: vv for k, w, vv in judge([dict(f, dI=-5.0, dF=10.0) for f in flat[:5]])}
        check(j5["1b"] == "ЖДЁТ" and j5["2a"] == "ЖДЁТ" and j5["1a"] == "СБЫЛОСЬ", "judge: five finished legs are not six - the medians wait, five negative legs already satisfy 1a")

        def all_df(v):
            return {k: vv for k, w, vv in judge([dict(f, dF=v) for f in full])}["2a"]
        check(all_df(0.0) == "СБЫЛОСЬ" and all_df(20.0) == "СБЫЛОСЬ" and all_df(-0.1) == "МИМО" and all_df(20.1) == "МИМО", "judge: the band of the median dF is closed at 0 and +20 percent")

        def rows_of(pairs):
            return [{"leg": g, "missing": False, "dI": v, "dF": 0.0} for g, v in pairs]

        def item5(pairs):
            return {k: vv for k, w, vv in judge(rows_of(pairs))}["5"]
        check(item5([("EURCAD", -3.0), ("GBPCAD", -4.0), ("GBPNZD", -5.0)]) == "ЖДЁТ" and item5([("EURCAD", -3.0), ("USDCAD", -30.0)]) == "ЖДЁТ" and item5([("EURCAD", -30.0), ("USDCAD", -3.0)]) == "МИМО"
              and item5([("EURCAD", -3.0), ("GBPCAD", -4.0), ("GBPNZD", -5.0), ("NZDCHF", -6.0), ("NZDUSD", -7.0), ("USDCAD", -30.0)]) == "СБЫЛОСЬ"
              and item5([("EURCAD", -30.0), ("GBPCAD", -4.0), ("GBPNZD", -5.0), ("NZDCHF", -6.0), ("NZDUSD", -7.0), ("USDCAD", -3.0)]) == "МИМО",
              "judge item 5: USDCAD missing - wait; USDCAD the largest so far - wait; USDCAD finished and not the largest - final no; all six in - decided")
        five = [dict(full[i], dI=v) for i, v in enumerate([-5.0, -5.0, -5.0, -5.0, -5.0, 3.0])]
        check({k: v for k, w, v in judge(five)}["1a"] == "СБЫЛОСЬ" and {k: v for k, w, v in judge([dict(f, dI=-5.0) for f in five[:4]] + [dict(five[4], dI=3.0), dict(five[5], dI=3.0)])}["1a"] == "МИМО",
              "judge: five negative legs of six are enough, four are not")
        usd = [dict(full[i], dI=v) for i, v in enumerate([-3.0, -4.0, -5.0, -6.0, -7.0, -30.0])]
        check({k: v for k, w, v in judge(usd)}["5"] == "СБЫЛОСЬ" and "USDCAD" in {k: w for k, w, v in judge(usd)}["5"], "judge: the largest absolute dI belonging to USDCAD satisfies item 5")
        o1 = os.path.join(td, "o", "x.txt")
        os.makedirs(os.path.dirname(o1))
        txt = run(False, td, dt.datetime(2026, 10, 11, 12, 0), o1)
        check("T-576 / E4: ШЕСТЬ НОГ КОНТРОЛЯ ЛЕНТЫ НА ОДНОЙ СТРАНИЦЕ" in txt.splitlines()[0] and "нет результата ноги" in txt and "AUDCAD*" in txt and "СУД ПРОГНОЗА predict_1009h" in txt
              and "ДОЛГ T-576" in txt and "ГРАНИЦА КОРПУСА" in txt and "(3) порядок ног" in txt and "ТО ЖЕ (пол не от ленты)" in txt, "render: title, a missing leg named, the pilot leg marked, the judgement, the typed debt and the corpus limit")
        check(__import__("re").search(r"\nEURCAD\s+1000\s+800\s+-20\.0%\s+100\s+150\s+\+50\.0%\s+10\.000\s+5\.333\s+-10\.0%\s+\+10\.0%\n", txt) is not None, "render: the money line of a leg - income, dI, floor, dF, ratios, the pad arm")
        check(__import__("re").search(r"\nEURCAD\s+100\s+80\s+100\s+85\s+50\.0\s+2\.00\n", txt) is not None, "render: the turnover line of a leg - cycles, trades, tape share, spread ratio")
        out_f = o1
        check(not os.path.exists(o1), "run without --write writes nothing")
        wr = run(True, td, dt.datetime(2026, 10, 11, 12, 0), out_f)
        with io.open(out_f, encoding="utf-8", newline="") as fh:
            body = fh.read()
        check(wr == txt and body == txt and "\r" not in body, "run with --write writes exactly the text it returns, with unix line ends")
        import re as re_
        check(re_.search(r"\nEURCAD\s+.*-50\s+.*-60\s+ТО ЖЕ \(пол не от ленты\)\n", txt) is not None and re_.search(r"\nGBPCAD\s+.*-80\s+.*-900\s+РАЗНЫЕ \(ступенька\)\n", txt) is not None
              and "* опытная нога T-414.1, то же окно и тот же прибор; в суд не идёт" in txt and txt.index("AUDCAD*") < txt.index("EURCAD"),
              "render: the event words of a leg (same hour / different hours), the pilot footnote and the pilot row first")
        with tempfile.TemporaryDirectory() as td2:
            put("NZDCHF", 1000.0, 100.0, 980.0, 103.0, -5.0, -5.0, d=td2)
            put("AUDCAD", 1000.0, 100.0, 980.0, 103.0, -5.0, -5.0, d=td2)
            put("EURCAD", 1000.0, 100.0, 800.0, 150.0, -5.0, -5.0, d=td2, with_curves=False)
            t2 = run(False, td2, dt.datetime(2026, 10, 11, 12, 0), o1 + ".two")
            tl = t2.split("Ноги, где ленты 'не различаются' по записанному правилу (|dI| <= 2% и |dF| <= 3%): ")[1].splitlines()[0]
            check(tl == "NZDCHF." and re_.search(r"\nEURCAD\s+-\s+0\s+-\s+0\s+не определить\n", t2) is None and "не определить" in t2,
                  "render: exactly 2.0 and 3.0 percent are a tie for a leg of the six, the pilot leg is never listed, a leg without curves says 'не определить'")
        ties = run(False, td, dt.datetime(2026, 10, 11, 12, 0), o1 + ".none")
        check("Ноги, где ленты 'не различаются'" in ties and "нет." in ties.split("Ноги, где ленты 'не различаются'")[1].splitlines()[0], "render: no leg reads as 'the tapes do not differ' here")
    import re
    check(not re.search(r"[−×≈≤≥±]", render([leg_row("ZZZ", "/nonexistent")], dt.datetime(2026, 1, 1))), "the report carries no unicode math glyph")
    if bad:
        print("t576_e4_table self-test: FAILED")
        for m in bad:
            if m:
                print("  -", m)
        return 1
    print("t576_e4_table self-test: OK")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true", help="write docs/reports/T576_e4_legs.txt")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    sys.stdout.reconfigure(encoding="utf-8")
    print(run(a.write), end="")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    raise SystemExit(main())
