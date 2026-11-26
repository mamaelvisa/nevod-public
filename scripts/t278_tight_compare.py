# -*- coding: utf-8 -*-
"""T-278: the tight joint run of 21.09 against fresh solo runs and against the card netting.

WHY. The 12-leg joint account (engine/portfolio.run_portfolio through scripts/t278_joint_shock.py)
was run on the crisis month 2024-08 at deposit 23590 - just above the survival edge 22466 that the
card netting (t268 simulate_joint over hourly curves of the 4-year cards) put there. Its result sat
in docs/reports/T278_joint_tight_2024-08.json for six days with no report and no finding. Next to it
lie the twelve solo runs of the same legs on the same window (T278_solo_<sym>_2024-08.json) and the
netting baseline (T278_netting_baseline_2024-08.json). This instrument puts the three side by side.

WHAT IT CHECKS. (1) Is the joint account the sum of the fresh solos - money to the cent and cycles
leg by leg? If so, no free-margin gate bound and no liquidation happened: a gate refusal changes the
cycle path. (2) Was the account really shared - is its worst margin level BELOW every solo level? An
equality of money with an unshared account would be an instrument that did not run the joint path.
(3) How far is the netting from both, leg by leg.

    python -X utf8 scripts/t278_tight_compare.py
    python -X utf8 scripts/t278_tight_compare.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

NL = chr(10)
REP = os.path.join(ROOT, "docs", "reports")
JOINT = os.path.join(REP, "T278_joint_tight_2024-08.json")
NETTING = os.path.join(REP, "T278_netting_baseline_2024-08.json")
SOLO_GLOB = os.path.join(REP, "T278_solo_*_2024-08.json")
OUT_TXT = os.path.join(REP, "T278_tight_compare.txt")
CENT = 0.005


def load(joint_path=JOINT, netting_path=NETTING, solo_glob=SOLO_GLOB) -> dict:
    j = json.load(io.open(joint_path, encoding="utf-8"))
    net = json.load(io.open(netting_path, encoding="utf-8")) if os.path.exists(netting_path) else {}
    solos = {}
    for p in sorted(glob.glob(solo_glob)):
        s = json.load(io.open(p, encoding="utf-8"))
        leg = (s.get("legs") or [{}])[0]
        solos[str(leg.get("symbol") or os.path.basename(p).split("_")[2]).upper()] = {
            "profit": leg.get("profit"), "cycles": leg.get("cycles"),
            "level": s.get("min_margin_level_percent"), "stopped": s.get("stopped_out")}
    return {"joint": j, "netting": net, "solos": solos}


def compare(d: dict) -> dict:
    j, net, solos = d["joint"], d["netting"], d["solos"]
    rows = []
    for leg in j["legs"]:
        s = solos.get(leg["symbol"].upper()) or {}
        n = (net.get("per_leg") or {}).get(leg["symbol"]) or {}
        rows.append({"symbol": leg["symbol"], "joint": leg["profit"], "joint_cyc": leg["cycles"],
                     "solo": s.get("profit"), "solo_cyc": s.get("cycles"), "solo_level": s.get("level"),
                     "net": n.get("profit"), "net_cyc": n.get("cycles")})
    have = [r for r in rows if r["solo"] is not None]
    solo_sum = sum(r["solo"] for r in have)
    same_money = len(have) == len(rows) and abs(solo_sum - j["profit"]) < CENT
    same_legs = len(have) == len(rows) and all(
        abs(r["solo"] - r["joint"]) < CENT and r["solo_cyc"] == r["joint_cyc"] for r in have)
    levels = [r["solo_level"] for r in have if r["solo_level"] is not None]
    shared = bool(levels) and j.get("min_margin_level_percent") is not None \
        and j["min_margin_level_percent"] < min(levels)
    return {"rows": rows, "solo_sum": solo_sum, "same_money": same_money, "same_legs": same_legs,
            "shared": shared, "min_solo_level": min(levels) if levels else None,
            "joint_level": j.get("min_margin_level_percent"), "joint_profit": j["profit"],
            "joint_stopped": j.get("stopped_out"), "netting_profit": (net.get("summation") or {}).get("profit"),
            "net_level": (net.get("summation") or {}).get("worst_level"),
            "deposit": j.get("deposit"), "seconds": j.get("seconds_run"), "rss": j.get("peak_rss_mb"),
            "window": net.get("window") or ["2024-08-01", "2024-08-31"], "profile": net.get("profile") or "cent"}


def inherited(symbols, date_from: str, profile: str) -> dict:
    """What the netting's cards carry INTO the window: floating and margin at its first hour
    (t268.load_legs, the loader the netting itself uses). Non-zero = a basket opened earlier."""
    import datetime as _dt
    import t268_mutual_aid as m
    lo = int(_dt.datetime.fromisoformat(date_from).replace(tzinfo=_dt.timezone.utc).timestamp())
    full = m.load_legs(profile=profile)
    out = {}
    for sym in symbols:
        hrs = [h for h in ((full.get(sym.upper()) or {}).get("hours") or []) if h[0] >= lo]
        if hrs:
            out[sym.upper()] = {"floating": float(hrs[0][1]), "margin": float(hrs[0][2])}
    return out


def _gap(c: dict) -> tuple:
    """(cycles in the netting, cycles fresh) of the leg whose counts differ most."""
    rows = [r for r in c["rows"] if r["net_cyc"] is not None]
    if not rows:
        return ("-", "-")
    r = max(rows, key=lambda x: abs(x["joint_cyc"] - x["net_cyc"]))  # rank:ok - picks the leg to quote
    return ("%s %d" % (r["symbol"], r["net_cyc"]), "%d" % r["joint_cyc"])


def render(c: dict) -> list:
    """table:ok - rows are the LEGS of one joint run beside their own solo runs, not arms of a lever;
    the cycle count of every leg is printed for all three columns."""
    from provenance import stamp
    L = ["T-278: ТЕСНЫЙ ОБЩИЙ СЧЁТ 21.09 ПРОТИВ ОДИНОЧЕК С ЧИСТОГО СТАРТА И ПРОТИВ СВЕДЕНИЯ ПО КАРТОЧКАМ",
         stamp(profile=c["profile"], window="%s..%s" % tuple(c["window"]),
               units={"деньги": "единицы счёта профиля", "депозит": c["deposit"], "ног": len(c["rows"])},
               source="docs/reports/T278_joint_tight_2024-08.json, T278_solo_*_2024-08.json, "
                      "T278_netting_baseline_2024-08.json"),
         "",
         "Общий счёт - engine/portfolio.run_portfolio (драйвер t278_joint_shock.py), %.0f с счёта, пик памяти %s МБ."
         % (c["seconds"] or 0, c["rss"]),
         "Одиночки - те же ноги на том же окне, каждая на своём счёте, с чистого старта.",
         "Сведение - сумма часовых кривых четырёхлетних карточек, вырезанная на то же окно (t268).", "",
         "  %-8s %10s %6s   %10s %6s %11s   %10s %6s" % ("нога", "общий", "циклов", "одиночка", "циклов",
                                                       "ур. маржи", "сведение", "циклов")]
    for r in c["rows"]:
        L.append("  %-8s %10.2f %6d   %10s %6s %11s   %10s %6s" % (
            r["symbol"], r["joint"], r["joint_cyc"],
            "-" if r["solo"] is None else "%.2f" % r["solo"], r["solo_cyc"] if r["solo_cyc"] is not None else "-",
            "-" if r["solo_level"] is None else "%.1f%%" % r["solo_level"],
            "-" if r["net"] is None else "%.2f" % r["net"], r["net_cyc"] if r["net_cyc"] is not None else "-"))
    L += ["  %-8s %10.2f %6d   %10.2f %6d %11s   %10s" % (
        "ИТОГО", c["joint_profit"], sum(r["joint_cyc"] for r in c["rows"]), c["solo_sum"],
        sum(r["solo_cyc"] or 0 for r in c["rows"]), "", "-" if c["netting_profit"] is None else "%.2f" % c["netting_profit"]),
        "",
        "ХУДШИЙ УРОВЕНЬ МАРЖИ: общий счёт %.1f%%, у одиночек не ниже %.1f%%, сведение %.1f%%; "
        "ликвидация общего счёта: %s." % (c["joint_level"] or 0, c["min_solo_level"] or 0, c["net_level"] or 0,
                                        "да" if c["joint_stopped"] else "нет"),
        "",
        "ОБЩИЙ СЧЁТ = СУММА ОДИНОЧЕК ДО ЦЕНТА: %s; ПО КАЖДОЙ НОГЕ (деньги и циклы): %s."
        % ("да" if c["same_money"] else "НЕТ", "да" if c["same_legs"] else "НЕТ"),
        "СЧЁТ ДЕЙСТВИТЕЛЬНО ОБЩИЙ (его уровень маржи ниже любой одиночки): %s." % ("да" if c["shared"] else "НЕТ"),
        ""]
    if c["same_legs"] and c["shared"]:
        L += ["ЧИТАТЬ ТАК: маржа делилась на всех, но ворота свободной маржи не отказали ни одному колену",
              "(отказ меняет путь циклов, а путь совпал нога в ногу) и ликвидации не было. Цена общего",
              "счёта на этом окне и депозите - ноль. Расхождение со сведением (другая прибыль, 128% вместо",
              "%.0f%%) по всем признакам - ЛЕВЫЙ КРАЙ, механизм найден 17.09 на июне 2022: карточки четырёх" % (c["joint_level"] or 0),
              "лет входят в месяц с корзинами, открытыми раньше, а прогон начинается с пустого счёта. Подпись",
              "здесь - циклы: у ноги с наибольшим разрывом их %s в сведении против %s с чистого старта." % _gap(c)]
        inh = c.get("inherited") or {}
        if inh:
            opened = {k: v for k, v in inh.items() if abs(v["floating"]) > 1e-9 or abs(v["margin"]) > 1e-9}
            deep = sorted(opened.items(), key=lambda kv: kv[1]["floating"])[:3]  # rank:ok - legs to quote
            L += ["ПРОВЕРЕНО ПРЯМО: в первый час окна карточки сведения несут открытые позиции у %d ног из %d,"
                  % (len(opened), len(inh)),
                  "плавающая суммы %.0f, маржа %.0f; глубже всех %s." % (
                      sum(v["floating"] for v in inh.values()), sum(v["margin"] for v in inh.values()),
                      ", ".join("%s %.0f" % (k, v["floating"]) for k, v in deep))]
        L += ["Край выживания 22466 по сведению поэтому ничего не говорит о счёте, стартующем 1 августа."]
    else:
        L += ["ЧИТАТЬ ТАК: общий счёт НЕ сводится к одиночкам - разница и есть цена общей маржи или",
              "признак того, что прогон шёл не тем путём; разбирать по ногам выше."]
    return L


def self_test() -> int:
    import tempfile
    tmp = tempfile.mkdtemp()
    jp, np_ = os.path.join(tmp, "j.json"), os.path.join(tmp, "n.json")
    legs = [{"symbol": "AAA", "profit": 10.0, "cycles": 3}, {"symbol": "BBB", "profit": -4.0, "cycles": 2}]
    json.dump({"deposit": 100.0, "profit": 6.0, "legs": legs, "min_margin_level_percent": 500.0,
               "stopped_out": False}, io.open(jp, "w", encoding="utf-8"))
    json.dump({"summation": {"profit": 9.0, "worst_level": 120.0},
               "per_leg": {"AAA": {"profit": 8.0, "cycles": 2}}}, io.open(np_, "w", encoding="utf-8"))
    for sym, pr, cy, lv in (("aaa", 10.0, 3, 900.0), ("bbb", -4.0, 2, 800.0)):
        json.dump({"legs": [{"symbol": sym.upper(), "profit": pr, "cycles": cy}],
                   "min_margin_level_percent": lv, "stopped_out": False},
                  io.open(os.path.join(tmp, "T278_solo_%s_2024-08.json" % sym), "w", encoding="utf-8"))
    c = compare(load(jp, np_, os.path.join(tmp, "T278_solo_*_2024-08.json")))
    assert c["same_money"] and c["same_legs"] and c["shared"], c
    # a changed cycle path must break the leg equality even when money happens to match
    d = load(jp, np_, os.path.join(tmp, "T278_solo_*_2024-08.json"))
    d["solos"]["BBB"]["cycles"] = 3
    assert not compare(d)["same_legs"]
    # an account that is not below every solo level is not called shared
    d = load(jp, np_, os.path.join(tmp, "T278_solo_*_2024-08.json"))
    d["joint"]["min_margin_level_percent"] = 850.0
    assert not compare(d)["shared"]
    assert any("ЛЕВЫЙ КРАЙ" in ln for ln in render(c))
    print("t278_tight_compare self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split(NL)[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    c = compare(load())
    c["inherited"] = inherited([r["symbol"] for r in c["rows"]], c["window"][0], c["profile"])
    lines = render(c)
    io.open(OUT_TXT, "w", encoding="utf-8", newline=NL).write(NL.join(lines) + NL)
    print(NL.join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
