# -*- coding: utf-8 -*-
"""T-581: THE MONEY OF THE STATIC TWINS AGAINST THE CARDS - the part T-556.7 did not compare.

WHY. The 14 live bots run STATIC sets (no supervisor schedule); the catalog cards, the passports and every certified number were computed WITH the schedule (ADX gates, step / take / lot
recomputed by volatility). T-556.7 repeated the card's own pipeline without the schedule on seven pairs (run_catalog/T556_TWINC_<PAIR>/twin.json.gz) and with it as a control
(control.json.gz, which reproduces the card cycle by cycle) and compared positions, depth and hangs - "income and floor were NOT compared" (its own words). The cycle lists of those runs
carry the profit of every cycle: closed = the realized result net of the card's swap and commission, unclosed = the floating result at the end of the tape. So the income by liquidation of the
static set against the scheduled one can be read from the documents with no engine run. The FLOOR is NOT in these documents (no float curve was kept): the report says so and does not
invent it.

WHAT IT DOES. per pair: cycles, closed profit, unclosed cycles and their floating result, income by liquidation (closed + unclosed) of the control (= the card) and of the twin, and
the ratio; then the seven together, with and without the worst pair. A pair whose twin and control were not computed on the same window and tape, or whose documents do not carry the
schedule mark they should ('on' for the control, 'off' for the twin), is REFUSED and listed - it does not enter a total.

    python -X utf8 scripts/t581_twin_money.py                  # print
    python -X utf8 scripts/t581_twin_money.py --write          # and write docs/reports/T581_twin_money.txt
    python -X utf8 scripts/t581_twin_money.py --self-test
"""
# table:ok - the rows are paired by pair on one tape, split into closed and unclosed, and carry the cycles column; the verdict is a comparison of two arms, not a lever table
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAIRS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
OUT = os.path.join(ROOT, "docs", "reports", "T581_twin_money.txt")
DIR_PREFIX = "T556_TWINC_"


def doc_path(pair: str, arm: str, root: str = ROOT) -> str:
    """arm 'control' = the card's own route with its schedule on (reproduces the card); arm 'twin' = the same route with the schedule off."""
    return os.path.join(root, "run_catalog", DIR_PREFIX + pair.upper(), "control.json.gz" if arm == "control" else "twin.json.gz")


def load(path: str) -> dict | None:
    if not os.path.exists(path):
        return None
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, EOFError):
        return None


def money(doc: dict) -> dict:
    """The money of one document from its cycle list: closed cycles carry the realized profit, unclosed ones the floating result at the end of the tape."""
    cyc = doc["payload"]["cycles"]
    closed = [c for c in cyc if c.get("closed")]
    openc = [c for c in cyc if not c.get("closed")]
    c_sum = sum(float(c["profit"]) for c in closed)
    o_sum = sum(float(c["profit"]) for c in openc)
    return {"cycles": len(cyc), "closed_n": len(closed), "closed": c_sum, "open_n": len(openc), "open": o_sum, "liq": c_sum + o_sum}


def refusal(control: dict | None, twin: dict | None) -> str | None:
    """Why this pair cannot be compared (None when it can): a missing document, a wrong schedule mark, another window or another tape."""
    if control is None or twin is None:
        return "нет документа: %s" % ("control" if control is None else "twin")
    if (control.get("twin") or {}).get("schedule") != "on":
        return "документ control не несёт отметки расписания 'on'"
    if (twin.get("twin") or {}).get("schedule") != "off":
        return "документ twin не несёт отметки расписания 'off'"
    pc, pt = control["payload"], twin["payload"]
    if (pc.get("date_from"), pc.get("date_to")) != (pt.get("date_from"), pt.get("date_to")):
        return "окна различаются: control %s..%s, twin %s..%s" % (pc.get("date_from"), pc.get("date_to"), pt.get("date_from"), pt.get("date_to"))
    if pc.get("tick_cache_sha256") != pt.get("tick_cache_sha256"):
        return "ленты различаются (подпись кэша тиков)"
    return None


def compare(pairs=PAIRS, root: str = ROOT, loader=load) -> dict:
    rows, refused = [], []
    for p in pairs:
        c, t = loader(doc_path(p, "control", root)), loader(doc_path(p, "twin", root))
        why = refusal(c, t)
        if why is not None:
            refused.append((p, why))
            continue
        mc, mt = money(c), money(t)
        rows.append({"pair": p, "card": mc, "twin": mt, "window": (c["payload"]["date_from"][:10], c["payload"]["date_to"][:10])})
    return {"rows": rows, "refused": refused}


def totals(rows: list) -> dict:
    """The seven (or fewer) together and without the pair where the twin is worst relative to the card (by the difference of liquidation incomes, twin minus card)."""
    if not rows:
        return {"card": 0.0, "twin": 0.0, "worst": None, "card_wo": 0.0, "twin_wo": 0.0}
    card = sum(r["card"]["liq"] for r in rows)
    twin = sum(r["twin"]["liq"] for r in rows)
    worst = min(rows, key=lambda r: r["twin"]["liq"] - r["card"]["liq"])
    return {"card": card, "twin": twin, "worst": worst["pair"], "card_wo": card - worst["card"]["liq"], "twin_wo": twin - worst["twin"]["liq"]}


def _n(x: float) -> str:
    """Whole units, thousands separated by a space, the minus kept: -34510.4 -> '-34 510'."""
    return "{:,}".format(int(round(x))).replace(",", " ")


def _ratio(twin: float, card: float) -> str:
    return "-" if abs(card) < 1e-9 else "x%.2f" % (twin / card)


def render(res: dict, when: str | None = None) -> str:
    when = when or dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    rows, refused = res["rows"], res["refused"]
    L = ["T-581: ДЕНЬГИ СТАТИЧНЫХ ДВОЙНИКОВ ПРОТИВ КАРТОЧЕК (то, чего T-556.7 не сравнивал)",
         "ПРОИСХОЖДЕНИЕ: scripts/t581_twin_money.py, %s; документы run_catalog/T556_TWINC_<ПАРА>/control.json.gz (маршрут карточки с расписанием, повторяет карточку) и twin.json.gz (тот же маршрут без расписания); только чтение" % when,
         "единицы - единицы счёта движка при депозите карточки (90 000, стоп-аут 50%, своп и комиссия включены); окно и лента у двух рук каждой пары одни.",
         "окно ленты: %s" % ("; ".join(sorted({"%s..%s" % r["window"] for r in rows})) if rows else "нет пар для сравнения"),
         "",
         "доход при ликвидации = закрытые циклы (реализованная прибыль) + незакрытые на конец ленты (плавающий результат). Пола в документах нет (кривая плавающего не сохранялась) - он здесь НЕ считается.",
         "",
         "  пара     | карточка (расписание ВКЛ)                              | двойник (расписание ВЫКЛ, как живой бот)                | двойник к карточке",
         "           | циклов  закрытых   незакр.  плавающий   ликвидация     | циклов  закрытых   незакр.  плавающий   ликвидация      |"]
    for r in rows:
        c, t = r["card"], r["twin"]
        L.append("  %-8s | %6d %9s %8d %10s %12s    | %6d %9s %8d %10s %12s     | %s" % (r["pair"], c["cycles"], _n(c["closed"]), c["open_n"], _n(c["open"]), _n(c["liq"]),
                                                                                           t["cycles"], _n(t["closed"]), t["open_n"], _n(t["open"]), _n(t["liq"]), _ratio(t["liq"], c["liq"])))
    tot = totals(rows)
    L.append("")
    if rows:
        L.append("все пары вместе (%d): карточка %s, двойник %s, двойник к карточке %s" % (len(rows), _n(tot["card"]), _n(tot["twin"]), _ratio(tot["twin"], tot["card"])))
        L.append("без пары %s, где двойник хуже всего относительно карточки: карточка %s, двойник %s, двойник к карточке %s" % (tot["worst"], _n(tot["card_wo"]), _n(tot["twin_wo"]), _ratio(tot["twin_wo"], tot["card_wo"])))
    for p, why in refused:
        L.append("ОТКАЗ по паре %s: %s" % (p, why))
    L += ["",
          "ЧИТАТЬ ТАК. Живые боты статичны: они похожи на двойника, а не на карточку. Все сертификаты, паспорта и числа 'доход на пол' посчитаны на карточке (с расписанием). Эта таблица показывает, сколько денег",
          "на ТОЙ ЖЕ ленте даёт тот же набор без расписания. Пола двойника здесь нет, поэтому отношение доход к полу для живого набора по этой таблице не получить.",
          "ГРАНИЦА КОРПУСА: одна лента 2022-06..2026-07 на пару, пары зависимы общими событиями; зависший цикл у двойника (NZDCHF покупки с 16.06.2022, EURUSD продажи с 28.02.2025) - по одному на ленте, это событие, а не частота.",
          "ДОЛГ T-346: плавающий результат незакрытого цикла записан движком как есть; учтён ли в нём накопленный своп за ночи висения, этот прибор не проверяет (по T-346 цена закрытия кривой без переноса); число по зависшему циклу - нижняя оценка убытка."]
    return "\n".join(L) + "\n"


def run(write: bool = False, root: str = ROOT, loader=load, out: str = OUT) -> str:
    text = render(compare(PAIRS, root, loader))
    if write:
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return text


def self_test() -> int:
    import shutil
    import tempfile

    def mk(root, pair, arm, cycles, sched=None, df="2022-06-01T00:00:00", dt_="2026-07-15T00:00:00", sha="aaaa"):
        d = os.path.join(root, "run_catalog", DIR_PREFIX + pair)
        os.makedirs(d, exist_ok=True)
        doc = {"payload": {"cycles": cycles, "date_from": df, "date_to": dt_, "tick_cache_sha256": sha}, "twin": {"schedule": sched or ("on" if arm == "control" else "off")}}
        with gzip.open(os.path.join(d, "control.json.gz" if arm == "control" else "twin.json.gz"), "wt", encoding="utf-8") as f:
            json.dump(doc, f)

    def cy(profit, closed=True):
        return {"profit": profit, "closed": closed}

    root = tempfile.mkdtemp(prefix="t581_")
    try:
        # AAA: control 3 closed (10, 20, -5) + 1 unclosed (-3) -> liq 22; twin 4 closed (10 each) -> liq 40
        mk(root, "AAA", "control", [cy(10), cy(20), cy(-5), cy(-3, False)])
        mk(root, "AAA", "twin", [cy(10), cy(10), cy(10), cy(10)])
        # BBB: control closed 50 -> liq 50; twin closed 5 + unclosed -100 -> liq -95 (the hung twin)
        mk(root, "BBB", "control", [cy(30), cy(20)])
        mk(root, "BBB", "twin", [cy(5), cy(-100, False)])
        # CCC: twin document missing
        mk(root, "CCC", "control", [cy(1)])
        # DDD: windows differ
        mk(root, "DDD", "control", [cy(1)])
        mk(root, "DDD", "twin", [cy(1)], dt_="2026-06-01T00:00:00")
        # EEE: tape differs
        mk(root, "EEE", "control", [cy(1)])
        mk(root, "EEE", "twin", [cy(1)], sha="bbbb")
        # FFF: swapped marks (the 'control' file says the schedule is off)
        mk(root, "FFF", "control", [cy(1)], sched="off")
        mk(root, "FFF", "twin", [cy(1)])
        # GGG: card liq zero -> ratio '-'
        mk(root, "GGG", "control", [cy(4), cy(-4)])
        mk(root, "GGG", "twin", [cy(7)])
        # HHH: both arms lose, the twin a little more (-210 against -200): by the DIFFERENCE it is mild (-10), by a SUM it would look the worst (-410)
        mk(root, "HHH", "control", [cy(-200)])
        mk(root, "HHH", "twin", [cy(-210)])
        res = compare(("AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH"), root)
        rows = {r["pair"]: r for r in res["rows"]}
        refused = dict(res["refused"])
        assert set(rows) == {"AAA", "BBB", "GGG", "HHH"}, sorted(rows)
        assert rows["AAA"]["window"] == ("2022-06-01", "2026-07-15"), rows["AAA"]["window"]
        assert set(refused) == {"CCC", "DDD", "EEE", "FFF"}, sorted(refused)
        a, b = rows["AAA"], rows["BBB"]
        assert (a["card"]["cycles"], a["card"]["closed_n"], a["card"]["open_n"]) == (4, 3, 1), a["card"]
        assert abs(a["card"]["closed"] - 25.0) < 1e-9 and abs(a["card"]["open"] + 3.0) < 1e-9 and abs(a["card"]["liq"] - 22.0) < 1e-9, a["card"]
        assert (a["twin"]["cycles"], a["twin"]["closed_n"], a["twin"]["open_n"]) == (4, 4, 0), a["twin"]
        assert abs(a["twin"]["liq"] - 40.0) < 1e-9, a["twin"]
        assert abs(b["card"]["liq"] - 50.0) < 1e-9 and abs(b["twin"]["liq"] + 95.0) < 1e-9 and b["twin"]["open_n"] == 1, (b["card"], b["twin"])
        assert abs(b["twin"]["open"] + 100.0) < 1e-9 and abs(b["twin"]["closed"] - 5.0) < 1e-9, b["twin"]
        assert "нет документа: twin" in refused["CCC"] and "окна различаются" in refused["DDD"] and "ленты различаются" in refused["EEE"] and "control не несёт отметки" in refused["FFF"], refused
        tot = totals(res["rows"])
        # the worst relative to the card is BBB (-95 - 50 = -145); AAA +18; GGG +7; HHH -10
        assert tot["worst"] == "BBB", tot
        assert abs(tot["card"] - (22 + 50 + 0 - 200)) < 1e-9 and abs(tot["twin"] - (40 - 95 + 7 - 210)) < 1e-9, tot
        assert abs(tot["card_wo"] - (22 + 0 - 200)) < 1e-9 and abs(tot["twin_wo"] - (40 + 7 - 210)) < 1e-9, tot
        assert totals([]) == {"card": 0.0, "twin": 0.0, "worst": None, "card_wo": 0.0, "twin_wo": 0.0}, totals([])
        # the ratio: zero card -> '-', negative twin -> negative ratio; the boundary of 'zero' is 1e-9 (below it a dash, at it and above it a ratio)
        assert _ratio(7.0, 0.0) == "-" and _ratio(-95.0, 50.0) == "x-1.90" and _ratio(40.0, 22.0) == "x1.82"
        assert _ratio(1.0, 5e-10) == "-" and _ratio(1.0, 1e-9) == "x1000000000.00" and _ratio(1.0, 1.5e-9) == "x666666666.67", (_ratio(1.0, 5e-10), _ratio(1.0, 1e-9), _ratio(1.0, 1.5e-9))
        # the number format: small plain, large with spaces, negative kept
        assert _n(22.0) == "22" and _n(-95.0) == "-95" and _n(21483.0) == "21 483" and _n(-34510.4) == "-34 510", (_n(22.0), _n(-95.0), _n(21483.0), _n(-34510.4))
        text = render(res, when="01.01.2026 00:00")
        assert "ОТКАЗ по паре CCC" in text and "ОТКАЗ по паре FFF" in text and "без пары BBB" in text and "nan" not in text.lower(), text
        assert text.count("\n") > 12 and "ПРОИСХОЖДЕНИЕ:" in text.split("\n")[1] and "01.01.2026 00:00" in text.split("\n")[1], text[:300]
        assert "окно ленты: 2022-06-01..2026-07-15" in text, text[:600]
        assert "окно ленты: нет пар для сравнения" in render({"rows": [], "refused": []}, when="x"), "the empty case"
        # --write goes to the given path and is the text printed; without --write nothing is written
        out = os.path.join(root, "out.txt")
        out2 = os.path.join(root, "out2.txt")
        t2 = run(True, root, load, out)
        assert os.path.exists(out) and open(out, encoding="utf-8").read() == t2
        run(root=root, loader=load, out=out2)
        assert not os.path.exists(out2), "run() wrote a file although write was not asked"
        # an unreadable gzip is treated as a missing document
        bad = os.path.join(root, "run_catalog", DIR_PREFIX + "ZZZ")
        os.makedirs(bad, exist_ok=True)
        with open(os.path.join(bad, "control.json.gz"), "wb") as f:
            f.write(b"not gzip")
        assert load(os.path.join(bad, "control.json.gz")) is None
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("t581_twin_money self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true", help="write docs/reports/T581_twin_money.txt")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    sys.stdout.reconfigure(encoding="utf-8")
    print(run(write=a.write))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
