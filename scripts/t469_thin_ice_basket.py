# -*- coding: utf-8 -*-
"""T-469: the thin-ice leg NZDCHF inside the mother's basket, in two spread worlds.

WHAT. The mother's basket of T-450 (piggy rule) holds five legs - USDJPY, NZDCHF,
EURCAD, GBPCAD, NZDUSD. T-463 found NZDCHF dead at +2 pips of spread: its buy cycle
from 30.01.2023 never closes (1262 days). This instrument judges the basket variants on
ONE source for every arm - the T-463 champion cards of the world "base" (pad 0.3, p030)
and "+2 pips" (pad 2.3, p230), window 2022-06-01..2026-07-15, hourly curves and closed
cycles - through the project's own money machine (t450.evaluate ->
t268.withdrawal_machine, the piggy rule of T-457):

  (а) the basket as delivered (T450_mother_basket.piggy.json, field chosen);
  (б) the same without NZDCHF;
  (в) NZDCHF with the T-464 take - only if T-464's pick WON its judgment on NZDCHF.
      Read from the T-464 report at run time; when it lost, the arm is named and skipped;
  (г) the mother rule itself (t450.mother_pick) re-run with a STRUCTURAL gate before
      selection: a leg whose champion is not alive at +2 pips (income <= 0 or stopped
      out - the T-463 rule) is not eligible. Ranks, caps and width are the rule's own and
      come from the same profiles the delivered pick used. The gate list is recomputed
      from the cards at run time (CLAUDE.md: publish rules, not lists).

PAIRED. Each arm is judged year by year against (а) in the same world: yearly yield
(cash of the year over the arm's own deposit) won / lost / tied, and the full-window row
keeps the halves apart - deposit, cash per year, the piggy floor below the deposit.

    python -X utf8 scripts/t469_thin_ice_basket.py            # report
    python -X utf8 scripts/t469_thin_ice_basket.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CATALOG = os.path.join("run_catalog", "T463_WORST_CASE")
WORLDS = (("p030", "база 0.3"), ("p230", "+2 пипса"))
GATE_WORLD = "p230"
MOTHER_JSON = os.path.join(ROOT, "docs", "reports", "T450_mother_basket.piggy.json")
T464_REPORT = os.path.join(ROOT, "docs", "reports", "T464_tp_speed.txt")
THIN = "NZDCHF"
YEAR_EDGES = ("2022-06-01", "2023-06-01", "2024-06-01", "2025-06-01", "2026-07-16")
TIE = 0.5                      # yearly yield within half a percentage point = tie
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T469_thin_ice_basket.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T469_thin_ice_basket.json")


def epoch(day: str) -> int:
    return int(dt.datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


def world_legs(tag: str) -> dict:
    """Legs of one world in the machine's format, through t268.load_legs itself."""
    import t268_mutual_aid as M
    name = "t469_" + tag
    M.PROFILES[name] = (M.PROFILES["robo"][0], os.path.join(CATALOG, "*__champion__%s.json" % tag))
    return M.load_legs(profile=name)


def card_verdict(sym: str, tag: str) -> dict:
    """Income, stop-out and deals of one champion card (the T-463 row fields)."""
    from python_bridge.catalog import cardfile
    p = os.path.join(ROOT, CATALOG, "%s__champion__%s.json.gz" % (sym, tag))
    if not os.path.exists(p):
        return {}
    pl = cardfile.read_json(p).get("payload") or {}
    m = pl.get("metrics") or {}
    so = ((pl.get("stop_out") or {}).get("outcome") or {}).get("stopped_out")
    return {"income": m.get("net_profit_liquidation"), "stopped_out": bool(so),
            "trades": m.get("trades")}


def alive(v: dict) -> bool:
    """The T-463 rule (t463_worst_case.alive): income above zero, no stop-out."""
    return v.get("income") is not None and v["income"] > 0 and not v.get("stopped_out")


def t464_won(sym: str, text: str = None) -> dict:
    """Did T-464's pick beat the champion on this leg? Reads the verdict tables."""
    if text is None:
        text = io.open(T464_REPORT, encoding="utf-8").read() if os.path.exists(T464_REPORT) else ""
    blocks = re.split(r"\n(?=%s (?:buy|sell): поиск на )" % sym, text)
    won = lost = 0
    for b in blocks:
        if not re.match(r"%s (?:buy|sell): поиск на " % sym, b):
            continue
        m = re.search(r"^выбор\s.*\s(ВЫИГРАЛА|проиграла|ничья)\s*$", b, re.M)
        if m:
            won += m.group(1) == "ВЫИГРАЛА"
            lost += m.group(1) != "ВЫИГРАЛА"
    return {"won": won, "lost": lost}


def yearly(legs: dict, subset: list, capital: float, edges=YEAR_EDGES) -> list:
    """Cash withdrawn inside each slice of the window, by the machine's own track."""
    import t268_mutual_aid as M
    import t450_best_basket as B
    sub = {s: legs[s] for s in subset if s in legs}
    track = []
    M.withdrawal_machine(sub, capital, cushion=0.0, every_days=B.EVERY_DAYS, track=track)
    marks = [epoch(e) for e in edges]
    out = []
    for a, b in zip(marks, marks[1:]):
        c0 = max((p[3] for p in track if p[0] < a), default=0.0)
        c1 = max((p[3] for p in track if p[0] < b), default=0.0)
        out.append(c1 - c0)
    return out


def arm_row(legs: dict, subset: list, name: str, trades: dict) -> dict:
    import t450_best_basket as B
    ev = B.evaluate(legs, subset, name)
    if ev.get("empty"):
        return {"name": name, "empty": True}
    ev["subset"] = list(subset)
    ev["deals"] = sum(int(trades.get(s) or 0) for s in subset)
    ev["year_cash"] = yearly(legs, subset, ev["deposit"])
    ev["year_yield"] = [100.0 * c / ev["deposit"] for c in ev["year_cash"]]
    return ev


def paired(arm: dict, base: dict) -> dict:
    w = l = t = 0
    for a, b in zip(arm["year_yield"], base["year_yield"]):
        if abs(a - b) <= TIE:
            t += 1
        elif a > b:
            w += 1
        else:
            l += 1
    return {"won": w, "lost": l, "tied": t}


def build() -> dict:
    import t450_best_basket as B
    mother = json.load(io.open(MOTHER_JSON, encoding="utf-8"))
    chosen = list(mother["chosen"])
    profiles = mother["profiles"]
    corpus = sorted(profiles)
    gate = {s: card_verdict(s, GATE_WORLD) for s in corpus}
    dead = sorted(s for s, v in gate.items() if v and not alive(v))
    # rank:ok - the ranking is mother_pick's own (cash per year, transfer measured in
    # T-450: rho +0.938 both ways); this script only adds a structural gate before it.
    gated = B.mother_pick(profiles, drop=set(dead), backfill=True)
    # (д) ADDED AFTER (г) WAS SEEN (27.09): "alive at +2" let AUDCHF in, and T-463 had
    # already named that gate weak (AUDCHF loses 75.4% at +2). The stricter gate is
    # T-463's own CORE rule, fixed on 26.09 before this run: the champion loses at most
    # CORE_LOSS of its base income at +2 AND is alive at +3. Structural, not a money rank.
    core = sorted(s for s in corpus if is_core(s))
    cored = B.mother_pick(profiles, drop=set(corpus) - set(core), backfill=True)
    c464 = t464_won(THIN)
    arms_def = [("(а) как есть", chosen),
                ("(б) без " + THIN, [s for s in chosen if s != THIN]),
                ("(г) правило, ворота +2", gated),
                ("(д) правило, ворота ядра", cored)]
    worlds, by_tag = {}, {}
    need = set(chosen) | set(gated) | set(cored)
    for tag, label in WORLDS:
        legs = by_tag[tag] = world_legs(tag)
        trades = {s: (card_verdict(s, tag) or {}).get("trades") for s in need}
        rows = [arm_row(legs, sub, name, trades) for name, sub in arms_def]
        for r in rows[1:]:
            if not r.get("empty") and not rows[0].get("empty"):
                r["paired"] = paired(r, rows[0])
        worlds[tag] = {"label": label, "rows": rows, "missing": sorted(need - set(legs))}
    # STRESS: the money was put in by the base world, the spread then turned 2 pips worse.
    stress = []
    for (name, sub), base_row in zip(arms_def, worlds[WORLDS[0][0]]["rows"]):
        if base_row.get("empty"):
            continue
        ev = B.evaluate(by_tag[WORLDS[1][0]], sub, name, capital=base_row["deposit"])
        stress.append({"name": name, "deposit": base_row["deposit"], "alive": ev.get("alive"),
                       "dead_at": ev.get("dead_at"), "cash_per_year": ev.get("cash_per_year"),
                       "below_deposit_money": ev.get("below_deposit_money"),
                       "worst_level": ev.get("worst_level")})
    return {"chosen": chosen, "gate_world": GATE_WORLD, "dead_at_gate": dead, "gated_pick": gated,
            "core": core, "core_pick": cored, "t464": c464, "worlds": worlds, "stress": stress,
            "years": list(YEAR_EDGES), "tie_pp": TIE}


CORE_LOSS = 0.06


def is_core(sym: str) -> bool:
    """T-463's core: at +2 the champion keeps at least 94% of its base income, and it is
    still alive at +3 pips."""
    b, p2, p3 = (card_verdict(sym, t) for t in ("p030", "p230", "p330"))
    if not (b and p2 and p3) or not alive(b) or not alive(p3):
        return False
    return (b["income"] - p2["income"]) <= CORE_LOSS * b["income"]


def fmt(x, f="%.0f"):
    return "-" if x is None else f % x


def day(ep) -> str:
    try:
        return dt.datetime.fromtimestamp(int(ep), tz=dt.timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        return str(ep or "")


def render(res: dict) -> list:
    from provenance import stamp
    from t268_mutual_aid import rule_label
    L = ["T-469: ТОНКИЙ ЛЁД В КОРЗИНЕ МАТЕРИ - NZDCHF В ДВУХ МИРАХ СПРЕДА",
         stamp(profile="robo", window="2022-06-01..2026-07-15",
               units={"деньги": "USD", "вывод": rule_label(), "стоп-аут": "50%"},
               source="%s/*__champion__p030|p230|p330 + docs/reports/T450_mother_basket.piggy.json"
                      % CATALOG.replace(os.sep, "/")),
         "ИСТОЧНИК: карточки чемпионов T-463 (%s), миры база 0.3 и +2 пипса, окно 2022-06-01..2026-07-15;"
         % CATALOG.replace(os.sep, "/"),
         "деньги - машина копилки проекта (t450.evaluate -> t268.withdrawal_machine, каждый тейк сразу со",
         "счёта, T-457); капитал - худший час суммы кривых плюс половина маржи, запас 1.25, окно с 05.08.2024.",
         "",
         "СОСТАВ (а) как отдан оператору: %s" % ", ".join(res["chosen"]),
         "ВОРОТА (г), пересчитаны сейчас по правилу T-463 (чемпион жив на +2 пипса: доход выше нуля и без",
         "стоп-аута): не проходят %s" % (", ".join(res["dead_at_gate"]) or "никто"),
         "СОСТАВ (г) - правило матери T-450 с этими воротами до отбора: %s" % ", ".join(res["gated_pick"]),
         "ВОРОТА (д) - ЯДРО T-463 (на +2 теряет не больше %.0f%% базового дохода и жив на +3); вариант"
         % (100 * CORE_LOSS),
         "добавлен ПОСЛЕ того, как (г) пустил AUDCHF: ядро сейчас %s" % ", ".join(res["core"]),
         "СОСТАВ (д) - то же правило матери с воротами ядра: %s" % ", ".join(res["core_pick"]),
         "(в) NZDCHF С ТЕЙКОМ T-464: выбор T-464 выиграл %d, проиграл %d пар сторона-направление - %s"
         % (res["t464"]["won"], res["t464"]["lost"],
            "вариант пропущен: выигравшего тейка нет" if not res["t464"]["won"]
            else "НУЖЕН ПРОГОН 4-летнего окна с его тейком в обоих мирах"),
         ""]
    for tag, w in res["worlds"].items():
        L.append("МИР %s%s" % (w["label"], (" - НЕТ КАРТОЧЕК: " + ", ".join(w["missing"])) if w["missing"] else ""))
        L.append("  %-28s %8s %9s %7s %11s %8s %8s %7s %7s  %s"
                 % ("вариант", "депозит", "кэш/год", "%/год", "ниже внес.", "худш.мес", "циклов",
                    "сделок", "жив", "по годам против (а): выиграл/ничья/проиграл"))
        for r in w["rows"]:
            if r.get("empty"):
                L.append("  %-28s пусто" % r["name"])
                continue
            pr = r.get("paired")
            L.append("  %-28s %8s %9s %7s %11s %8s %8s %7s %7s  %s"
                     % (r["name"], fmt(r["deposit"]), fmt(r["cash_per_year"]), fmt(r["yield_pct"], "%.1f"),
                        fmt(r["below_deposit_money"]), fmt(r.get("worst_month_pct"), "%.1f%%"),
                        fmt(r["cycles"]), fmt(r["deals"]),
                        "да" if r.get("alive") else "СТОП %s" % day(r.get("dead_at")),
                        ("%d/%d/%d" % (pr["won"], pr["tied"], pr["lost"])) if pr else "-"))
            L.append("  %-28s годовая доходность, %%: %s" % ("", "  ".join(fmt(y, "%.1f") for y in r["year_yield"])))
        L.append("")
    L.append("СТРЕСС: деньги внесены по миру базы, а спред стал на 2 пипса хуже (мир +2 на депозите базы)")
    for s in res.get("stress", []):
        L.append("  %-28s депозит %6s: %s, кэш/год %s, ниже внес. %s, худший уровень маржи %s%%"
                 % (s["name"], fmt(s["deposit"]),
                    "ЖИВ" if s.get("alive") else "СТОП-АУТ %s" % day(s.get("dead_at")),
                    fmt(s.get("cash_per_year")), fmt(s.get("below_deposit_money")),
                    fmt(s.get("worst_level"))))
    L.append("")
    L += ["ЧИТАТЬ ТАК: депозит и кэш - раздельно (знаменатель и числитель); 'ниже внес.' - самая глубокая",
          "просадка счёта ниже внесённого, пол копилки; годы - %s; ничья - разница годовой доходности не"
          % " / ".join(res["years"]),
          "больше %.1f процентного пункта. Живые конфиги не трогаются - решение за оператором." % res["tie_pp"]]
    return L


def self_test() -> int:
    import t268_mutual_aid as M
    import t450_best_basket as B
    H = 3600
    t0 = epoch("2022-06-01")
    # leg A: small curve, a closed cycle every month; leg B: same plus a deep hang in year 2
    hours_a = [(t0 + i * H, -10.0, 20.0) for i in range(0, 4 * 8760, 24)]
    hours_b = [(t0 + i * H, (-500.0 if 8760 <= i < 2 * 8760 else -10.0), 20.0)
               for i in range(0, 4 * 8760, 24)]
    cyc = [(t0 + k * 30 * 24 * H, 5.0) for k in range(1, 48)]
    plank = {"capital_so50": 100.0, "floor_curve": 10.0}
    legs = {"A": {"hours": hours_a, "cycles": cyc, "plank": plank},
            "B": {"hours": hours_b, "cycles": cyc, "plank": plank}}
    both = B.evaluate(legs, ["A", "B"], "ab")
    only = B.evaluate(legs, ["A"], "a")
    assert both["deposit"] > only["deposit"] * 5, (both["deposit"], only["deposit"])
    yc = yearly(legs, ["A", "B"], both["deposit"])
    assert abs(sum(yc) - both["cash"]) < 1e-6, (sum(yc), both["cash"])
    assert alive({"income": 5.0}) and not alive({"income": -1.0}) and \
        not alive({"income": 5.0, "stopped_out": True}) and not alive({})
    txt = ("NZDCHF buy: поиск на A, суд на B\n\nрука x\nвыбор   1 2 3  проиграла\n"
           "NZDCHF sell: поиск на B, суд на A\n\nвыбор   1 2 3  ВЫИГРАЛА\n")
    assert t464_won("NZDCHF", txt) == {"won": 1, "lost": 1}
    pr = paired({"year_yield": [10.0, 5.0, 3.0]}, {"year_yield": [9.0, 5.2, 4.0]})
    assert pr == {"won": 1, "lost": 1, "tied": 1}, pr
    assert "p030" in dict(WORLDS) and M.PROFILES["robo"]
    print("t469 self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    res = build()
    lines = render(res)
    io.open(OUT_TXT, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
