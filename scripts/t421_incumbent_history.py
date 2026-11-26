# -*- coding: utf-8 -*-
"""T-421 ПИЛОТ: ОКУПАЕТСЯ ЛИ ОТБОР - ЧЕМПИОН ПРОТИВ ИНКУМБЕНТОВ НА ГОДАХ, КОТОРЫХ НЕ ВИДЕЛ НИКТО.

ОТКУДА. rank_signal измерил, что ранжирование ГЕОМЕТРИИ несёт антисигнал, а кампании продолжают выбирать
чемпиона по доход/пол на всём окне. Вопрос задачи прямой: окупается ли машина отбора, или никогда не
переоптимизированный прежний чемпион ведёт себя не хуже. Приёмка требует окна, которого не видел ни один из двух,
- и такое окно появилось 28.09: годы 2008-2021 на ленте Dukascopy (T-470). Оно есть у GBPCHF и USDJPY; у
USDJPY нет прежнего чемпиона, у USDCHF - нынешнего. Поэтому нога одна.

РУКИ, ОПРЕДЕЛЁННЫЕ МЕХАНИЧЕСКИ (п.2 приёмки):
  champion      - ac949a15, реестр T215_CHAMPIONS (паспорт lab-4y + доход/пол, 06.09);
  incumbent_v9  - ea97d832, реестр T187_CHAMPIONS (consistent_income, конец августа);
  incumbent_v8  - a8c8cf92, реестр T187_CHAMPIONS (capped_income) - реестр держал на ноге два семейства.
Каждый год с чистого старта тем же путём, что история T-470 (t470_history: окно, склейка, бары, подписанный
срез основной пары и пары конверсии USDCHF), рецепт run_fixed_pass, депозит 90 000. Мера: доход ликвидации,
капитал копилки (правило денег проекта), сделки; суд - парно по годам.

    python -X utf8 scripts/t421_incumbent_history.py --self-test
    python -X utf8 scripts/t421_incumbent_history.py --mini     # один год, три руки
    python -X utf8 scripts/t421_incumbent_history.py
"""
# table:ok - парный суд чемпиона и инкумбентов по годам, колонка сделок есть; доход и капитал порознь
import argparse
import datetime as dt
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SYMBOL = "GBPCHF"
ARMS = {"champion": ("T215_PASSPORT_GBPCHF", "ac949a15"),
        "incumbent_v9": ("V9_GBPCHF_CONS", "ea97d832"),
        "incumbent_v8": ("V8_GBPCHF_CAP", "a8c8cf92")}
YEARS = tuple(range(2008, 2022))
PART = os.path.join(ROOT, "logs", "t421_incumbent_history.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T421_incumbent_history.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T421_incumbent_history.json")


def run_arm_year(arm: str, year: int) -> dict:
    import t470_history as H
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    cat, rid = ARMS[arm]
    run_from, run_to, _mf, _mt = H.windows(year)
    H.prep(SYMBOL, year)
    t0 = time.time()
    sink = {}
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog", cat)), rid, SYMBOL, H.DEPOSIT, "none",
                       date_from=str(run_from), date_to=str(run_to), save=False, require_cache=True,
                       cache_dir=H.CACHE, sink=sink)
    row = H.summarize(SYMBOL, H.payload_of(sink, m, str(run_from), str(run_to)))
    cyc = sink.get("cycles") if isinstance(sink.get("cycles"), list) else []
    row.update(arm=arm, year=year, run_id=rid,
               capital_piggy=H.piggy_of(sink.get("hourly_curves") or m.get("hourly_curves"), cyc),
               seconds=round(time.time() - t0, 1))
    print("[T-421] %s %d %-13s доход %9.0f, копилка %s, сделок %s, %.0f с" % (
        SYMBOL, year, arm, row["income"], row["capital_piggy"], row["trades"], row["seconds"]), flush=True)
    return row


def pair(rows: dict, a: str, b: str) -> dict:
    """a against b by year: income higher, piggy capital lower, income per capital higher (won/lost/tied)."""
    out = {"income": [0, 0, 0], "capital": [0, 0, 0], "per_capital": [0, 0, 0], "years": 0}
    for y in YEARS:
        ra, rb = rows.get("%s|%d" % (a, y)), rows.get("%s|%d" % (b, y))
        if not ra or not rb:
            continue
        out["years"] += 1
        ia, ib = ra["income"], rb["income"]
        ca, cb = ra.get("capital_piggy") or 0.0, rb.get("capital_piggy") or 0.0
        out["income"][0 if ia > ib else 1 if ia < ib else 2] += 1
        out["capital"][0 if ca < cb else 1 if ca > cb else 2] += 1
        pa, pb = (ia / ca if ca else 0.0), (ib / cb if cb else 0.0)
        out["per_capital"][0 if pa > pb else 1 if pa < pb else 2] += 1
    return out


def render(rows: dict) -> str:
    import provenance
    L = ["T-421 ПИЛОТ: ЧЕМПИОН GBPCHF ПРОТИВ ИНКУМБЕНТОВ НА ГОДАХ 2008-2021, КОТОРЫХ НЕ ВИДЕЛ НИ ОДИН ИЗ НИХ",
         provenance.stamp(profile="рецепт run_fixed_pass: своп+комиссия, стоп-аут+обрезка, 0/0 задержка, плечо 1:500",
                          units={"рук": len(ARMS), "лет": len(YEARS), "депозит": 90000},
                          window="%d..%d по годам с чистого старта" % (YEARS[0], YEARS[-1]),
                          source="champion %s (%s); incumbent_v9 %s (%s); incumbent_v8 %s (%s); лента Dukascopy" % (
                              ARMS["champion"][1], ARMS["champion"][0], ARMS["incumbent_v9"][1], ARMS["incumbent_v9"][0],
                              ARMS["incumbent_v8"][1], ARMS["incumbent_v8"][0])), ""]
    hdr = "  %-5s" % "год"
    for a in ARMS:
        hdr += " | %9s %9s %6s" % ("доход " + a[:5], "копилка", "сдел")
    L.append(hdr)
    for y in YEARS:
        ln = "  %-5d" % y
        for a in ARMS:
            r = rows.get("%s|%d" % (a, y))
            ln += (" | %9.0f %9s %6s" % (r["income"], "%.0f" % r["capital_piggy"] if r.get("capital_piggy") else "-",
                                          r["trades"]) if r else " | %9s %9s %6s" % ("-", "-", "-"))
        L.append(ln)
    L.append("")
    for inc in ("incumbent_v9", "incumbent_v8"):
        p = pair(rows, "champion", inc)
        L.append("ЧЕМПИОН ПРОТИВ %s (%d лет): по доходу %d / %d / %d, по капиталу копилки %d / %d / %d, по доходу на "
                 "капитал %d / %d / %d (выиграл / проиграл / ничья)" % (
                     inc, p["years"], *p["income"], *p["capital"], *p["per_capital"]))
    for a in ARMS:
        rs = [rows[k] for k in rows if k.startswith(a + "|")]
        if rs:
            worst = max(rs, key=lambda r: r.get("capital_piggy") or 0.0)
            L.append("  %-13s сумма дохода %9.0f за %d лет, худший год по капиталу %d (%.0f), сделок всего %d" % (
                a, sum(r["income"] for r in rs), len(rs), worst["year"], worst.get("capital_piggy") or 0.0,
                sum(int(r["trades"] or 0) for r in rs)))
    return "\n".join(L) + "\n"


def self_test() -> int:
    rows = {"champion|2008": {"income": 10.0, "capital_piggy": 5.0}, "incumbent_v9|2008": {"income": 8.0, "capital_piggy": 6.0},
            "champion|2010": {"income": -1.0, "capital_piggy": 9.0}, "incumbent_v9|2010": {"income": 2.0, "capital_piggy": 4.0},
            "champion|2011": {"income": 3.0, "capital_piggy": 3.0}}                       # no pair in 2011
    p = pair(rows, "champion", "incumbent_v9")
    assert p["years"] == 2 and p["income"] == [1, 1, 0] and p["capital"] == [1, 1, 0], p
    assert p["per_capital"] == [1, 1, 0], p
    assert set(ARMS) == {"champion", "incumbent_v9", "incumbent_v8"} and YEARS[0] == 2008 and YEARS[-1] == 2021
    print("t421_incumbent_history self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--years", help="Y0-Y1: only these years (the follower runs a year once the history signed it)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    rows = json.load(io.open(PART, encoding="utf-8")) if os.path.exists(PART) else {}
    years = (2008,) if a.mini else YEARS
    if a.years:
        y0, y1 = (int(x) for x in a.years.split("-"))
        years = tuple(y for y in YEARS if y0 <= y <= y1)
    if not a.report:
        for y in years:
            for arm in ARMS:
                k = "%s|%d" % (arm, y)
                if k in rows:
                    continue
                rows[k] = run_arm_year(arm, y)
                io.open(PART, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1, default=str))
    text = render(rows)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1, default=str))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
