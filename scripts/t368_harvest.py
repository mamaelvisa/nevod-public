# -*- coding: utf-8 -*-
"""СВОД ТРЁХ ВЕТОК ДОЖАТИЯ (T-368): ДВЕ ПРОВЕРКИ, НА КОТОРЫХ СТОИТ СВОД.

ЗАЧЕМ. Три ветки оператора (попутный ордер, вычисленная отложка, параллельный
счёт без плеча) посчитаны тремя приборами. Враждебная проверка сняла у каждого
по несколько заявлений, и ДВА снятия меняют не оттенок, а знак вывода. Этот
прибор - не четвёртый счёт той же арифметики, а ВЫЗЫВАЮЩИЙ для двух проверок,
без которых свод нельзя отдавать оператору:

1. --provenance. Ветка 1 заявлена на "18 паспортных чемпионах, окно
   2022-06-01..2026-07-15, депозит 90000". Провенанс не проверялся ни разу.
   Прибор открывает КАЖДУЮ карточку из champions.all_effective() и печатает её
   каталог, флаг паспорта, ОКНО и ДЕПОЗИТ, после чего называет ноги, чьё окно
   отличается от окна большинства, и их долю в циклах и в доходе. Проект уже
   платил за это (память: "15 чемпионов T187 отобраны на 5 месяцах 2025").

2. --signcheck. Ветка 3 считает деньги зеркала как profit * share, где share
   выведена из ПРЕДПОЛОЖЕННОГО закрытия корзины. У мелкого колена в глубокой
   корзине share отрицательна; если при этом отрицателен и profit (висяк,
   оценённый плавающей), произведение положительно и печатается как ДОХОД.
   Прибор меряет, какая доля потолка ветки 3 состоит из таких произведений.
   Он НЕ чинит ветку 3 - он называет размер заражения.

ЧЕГО ПРИБОР НЕ ДЕЛАЕТ. Не считает пол, не считает издержки, не ходит на ферму
и не запускает движок: только чтение карточек и арифметика над ними.

Запуск:
    python -X utf8 scripts/t368_harvest.py --self-test
    python -X utf8 scripts/t368_harvest.py --provenance
    python -X utf8 scripts/t368_harvest.py --signcheck
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

YEARS_WINDOW = 4.12

# колено, на котором ветка 3 берёт свой потолок по каждой ноге (максимум по
# тому же окну - так его и брал scripts/t368_parallel_account.py)
BRANCH3_BEST_KNEE = {
    "AUDCAD": 7, "AUDNZD": 7, "CADCHF": 3, "EURCAD": 3, "EURCHF": 3,
    "EURGBP": 3, "EURUSD": 3, "GBPCHF": 3, "GBPUSD": 3, "NZDCAD": 3,
    "NZDUSD": 9, "USDCAD": 3,
}


# ---------------------------------------------------------------------------
# 1. провенанс корпуса
# ---------------------------------------------------------------------------

def card_provenance(entry, reader):
    """Окно, депозит, циклы и доход ОДНОЙ карточки чемпиона.

    reader(path) -> карточка; подменяется самопроверкой.
    """
    card = reader(entry["source"])
    run = card["test_runs"][0]
    period = run["period"]
    return {
        "symbol": entry["symbol"],
        "catalog": entry.get("catalog", ""),
        "passported": bool(entry.get("passported")),
        "start": str(period[0])[:10],
        "end": str(period[1])[:10],
        "deposit": float(run.get("deposit") or 0.0),
        "cycles": len(run.get("cycles") or []),
        "income": float(run.get("net_profit_liquidation") or 0.0),
    }


def majority_window(rows):
    """Окно, на котором стоит БОЛЬШИНСТВО ног - оно и объявляется корпусом."""
    tally = {}
    for r in rows:
        key = (r["start"], r["end"][:7])
        tally[key] = tally.get(key, 0) + 1
    return max(tally.items(), key=lambda kv: kv[1])[0]


def rogue_rows(rows, window_key=None):
    """Ноги, чьё окно НЕ совпадает с окном большинства.

    Сравнение по началу окна и по месяцу конца: хвост в несколько дней это
    та же лента (AUDNZD кончается 07-13 вместо 07-15), а пять месяцев 2025 -
    другой корпус.
    """
    key = window_key or majority_window(rows)
    return [r for r in rows if (r["start"], r["end"][:7]) != key]


def provenance_report(rows):
    key = majority_window(rows)
    rogue = rogue_rows(rows, key)
    tot_c = sum(r["cycles"] for r in rows) or 1
    tot_i = sum(r["income"] for r in rows) or 1.0
    return {
        "window": key,
        "legs": len(rows),
        "rogue": rogue,
        "rogue_legs": len(rogue),
        "rogue_cycles": sum(r["cycles"] for r in rogue),
        "rogue_cycles_pct": 100.0 * sum(r["cycles"] for r in rogue) / tot_c,
        "rogue_income": sum(r["income"] for r in rogue),
        "rogue_income_pct": 100.0 * sum(r["income"] for r in rogue) / tot_i,
        "not_passported": [r["symbol"] for r in rows if not r["passported"]],
        "deposits": sorted({r["deposit"] for r in rows}),
        "cycles": sum(r["cycles"] for r in rows),
        "income": sum(r["income"] for r in rows),
    }


def render_provenance(rows, rep):
    out = []
    out.append("ПРОВЕНАНС КОРПУСА ВЕТКИ 1: КАЖДАЯ КАРТОЧКА ОТКРЫТА, ОКНО ПРОЧИТАНО")
    out.append("=" * 100)
    out.append("%-8s %-26s %-6s %-24s %10s %7s %10s"
               % ("нога", "каталог", "паспорт", "окно", "депозит", "корзин", "доход"))
    out.append("-" * 100)
    for r in sorted(rows, key=lambda x: x["symbol"]):
        out.append("%-8s %-26s %-6s %-24s %10.0f %7d %10.0f"
                   % (r["symbol"], r["catalog"], "да" if r["passported"] else "НЕТ",
                      r["start"] + ".." + r["end"], r["deposit"], r["cycles"], r["income"]))
    out.append("-" * 100)
    out.append("окно большинства: %s..%s*, ног %d, корзин %d, доход %.0f"
               % (rep["window"][0], rep["window"][1], rep["legs"], rep["cycles"], rep["income"]))
    if rep["rogue"]:
        out.append("НОГИ НА ДРУГОМ ОКНЕ: %d из %d - %s"
                   % (rep["rogue_legs"], rep["legs"],
                      ", ".join(r["symbol"] for r in sorted(rep["rogue"], key=lambda x: x["symbol"]))))
        out.append("  они несут %d корзин (%.1f%%) и %.0f дохода (%.1f%%)"
                   % (rep["rogue_cycles"], rep["rogue_cycles_pct"],
                      rep["rogue_income"], rep["rogue_income_pct"]))
        out.append("  депозиты в корпусе: %s - НЕ ОДИН"
                   % ", ".join("%.0f" % d for d in rep["deposits"]))
    else:
        out.append("все ноги на одном окне")
    if rep["not_passported"]:
        out.append("БЕЗ ПАСПОРТА: %s" % ", ".join(rep["not_passported"]))
    return "\n".join(out)


def provenance_live():
    from champions import all_effective
    from python_bridge.catalog import cardfile
    rows = [card_provenance(e, cardfile.read_json) for e in all_effective()]
    return rows, provenance_report(rows)


# ---------------------------------------------------------------------------
# 2. заражение знаком в дешёвой форме ветки 3
# ---------------------------------------------------------------------------

def knee_share(lots, dist, tp, n):
    """Доля прибыли корзины у ВТОРОЙ копии колена n - формула ветки 3.

    Повторена здесь дословно (scripts/t368_parallel_account.py:219), чтобы
    заражение мерилось на ТОЙ ЖЕ формуле, а не на её пересказе.
    """
    x = sum(lots)
    if x <= 0.0 or tp <= 0.0 or not (1 <= n <= len(lots)):
        return 0.0
    a = sum(l * d for l, d in zip(lots, dist)) / x
    return lots[n - 1] * (dist[n - 1] - a + tp) / (x * tp)


def sign_inversion(cycles, ladders, n, profit_of=lambda c: float(c["profit"])):
    """Сколько денег потолка ветки 3 сделано произведением двух минусов.

    profit_of подменяется самопроверкой на abs(profit) - на таком чтении
    заражение ОБЯЗАНО обнулиться, иначе прибор меряет не то, что заявляет.
    """
    money = 0.0
    tainted = 0.0
    events = 0
    tainted_events = 0
    worst = None
    for c in cycles:
        k = int(c["levels"])
        lad = ladders[c["direction"]]
        if k < n or k > len(lad["lots"]) or n > len(lad["lots"]):
            continue
        lots = lad["lots"][:k]
        dist = lad["dist"][:k]
        tp = lad["tp"][k - 1]
        if sum(lots) <= 0.0 or tp <= 0.0:
            continue
        share = knee_share(lots, dist, tp, n)
        profit = profit_of(c)
        value = profit * share
        money += value
        events += 1
        if share < 0.0 and profit < 0.0:
            tainted += value
            tainted_events += 1
            if worst is None or value > worst["money"]:
                worst = {"money": value, "profit": profit, "share": share,
                         "levels": k, "close_reason": c.get("close_reason"),
                         "lifetime_hours": c.get("lifetime_hours")}
    return {"n": n, "events": events, "money": money, "tainted": tainted,
            "tainted_events": tainted_events,
            "tainted_pct": (100.0 * tainted / money) if money else 0.0,
            "worst": worst}


def _cent_dirs():
    cat = os.path.join(ROOT, "run_catalog")
    out = {}
    for d in os.listdir(cat):
        if d.startswith("T215_CENT_"):
            out[d.split("__")[0].replace("T215_CENT_", "")] = os.path.join(cat, d)
    return out


def signcheck_live(knees=None):
    from python_bridge.catalog import cardfile
    from t363_geometry import ladder, eng_of
    knees = knees or BRANCH3_BEST_KNEE
    dirs = _cent_dirs()
    rows = []
    for sym, n in sorted(knees.items()):
        cat = dirs.get(sym)
        if not cat:
            continue
        man = cardfile.read_json(os.path.join(cat, "manifest.json"))
        cfg = man["arms"]["realmoney"]
        card = cardfile.read_json(os.path.join(cat, "realmoney.json"))
        cycles = card["payload"]["cycles"]
        lads = {1: ladder(eng_of(cfg, "buy")), -1: ladder(eng_of(cfg, "sell"))}
        r = sign_inversion(cycles, lads, n)
        r["symbol"] = sym
        rows.append(r)
    return rows


def render_signcheck(rows):
    out = []
    out.append("ЗАРАЖЕНИЕ ЗНАКОМ В ПОТОЛКЕ ВЕТКИ 3 (дешёвая форма, колено максимума)")
    out.append("=" * 92)
    out.append("%-8s %3s %7s %12s %12s %7s %8s"
               % ("нога", "n", "событий", "потолок/год", "из них знак", "случаев", "доля"))
    out.append("-" * 92)
    tot = tot_t = 0.0
    tot_e = tot_te = 0
    for r in sorted(rows, key=lambda x: x["symbol"]):
        tot += r["money"]
        tot_t += r["tainted"]
        tot_e += r["events"]
        tot_te += r["tainted_events"]
        out.append("%-8s %3d %7d %12.1f %12.1f %7d %7.1f%%"
                   % (r["symbol"], r["n"], r["events"], r["money"] / YEARS_WINDOW,
                      r["tainted"] / YEARS_WINDOW, r["tainted_events"], r["tainted_pct"]))
    out.append("-" * 92)
    out.append("ИТОГО потолок %.1f в год, из них произведением двух минусов %.1f (%.1f%%), случаев %d из %d"
               % (tot / YEARS_WINDOW, tot_t / YEARS_WINDOW,
                  100.0 * tot_t / tot if tot else 0.0, tot_te, tot_e))
    worst = None
    for r in rows:
        w = r.get("worst")
        if w and (worst is None or w["money"] > worst[1]["money"]):
            worst = (r["symbol"], w)
    if worst:
        sym, w = worst
        out.append("самая крупная выдуманная строка: %s, корзина %d колен, причина закрытия %s, "
                   "жизнь %.0f ч, прибыль %.1f x доля %.3f = +%.1f"
                   % (sym, w["levels"], w["close_reason"], w["lifetime_hours"] or 0.0,
                      w["profit"], w["share"], w["money"]))
    return "\n".join(out)


# ---------------------------------------------------------------------------
# самопроверка
# ---------------------------------------------------------------------------

def _fake_entries():
    # чужая нога стоит ПЕРВОЙ нарочно: эталон окна обязан браться голосованием,
    # а не у первой попавшейся карточки (подсунутая поломка 4)
    base = [("EURCAD", "V9_EURCAD_CONS", True, "2025-01-01", "2025-06-01", 10000.0, 1000, 4500.0),
            ("AUDCAD", "T215_PASSPORT_AUDCAD", True, "2022-06-01", "2026-07-15", 90000.0, 5000, 7000.0),
            ("AUDCHF", "T215_PASSPORT_AUDCHF", True, "2022-06-01", "2026-07-15", 90000.0, 3000, 7000.0),
            ("AUDNZD", "T215_PASSPORT_AUDNZD", True, "2022-06-01", "2026-07-13", 90000.0, 800, 1500.0)]
    entries, cards = [], {}
    for sym, cat, pas, s, e, dep, cyc, inc in base:
        src = "fake://" + sym
        entries.append({"symbol": sym, "catalog": cat, "passported": pas, "source": src})
        cards[src] = {"test_runs": [{"period": [s, e], "deposit": dep,
                                     "cycles": [0] * cyc, "net_profit_liquidation": inc}]}
    return entries, (lambda p: cards[p])


def _fake_basket():
    """Лестница 15 колен и три корзины: закрытая мелкая, закрытая глубокая и
    ВИСЯК с отрицательной прибылью - ровно та тройка, на которой рождается
    выдуманный доход."""
    lots = [0.01 * (1.3 ** i) for i in range(15)]
    dist = [0.0]
    for i in range(1, 15):
        dist.append(dist[-1] + 10.0 + i)
    lad = {"lots": lots, "dist": dist, "tp": [12.0] * 15}
    lads = {1: lad, -1: lad}
    cycles = [
        {"direction": 1, "levels": 3, "profit": 40.0, "close_reason": "tp", "lifetime_hours": 2.0},
        {"direction": 1, "levels": 12, "profit": 260.0, "close_reason": "tp", "lifetime_hours": 900.0},
        {"direction": -1, "levels": 15, "profit": -8000.0, "close_reason": None, "lifetime_hours": 9000.0},
    ]
    return cycles, lads


def self_test():
    ok = True

    # -- 1. провенанс: чужое окно обязано быть НАЗВАНО -----------------------
    entries, reader = _fake_entries()
    rows = [card_provenance(e, reader) for e in entries]
    rep = provenance_report(rows)
    if rep["rogue_legs"] != 1 or rep["rogue"][0]["symbol"] != "EURCAD":
        print("[t368-harvest] ПРОВАЛ: чужое окно не опознано: %r" % (rep["rogue_legs"],))
        ok = False
    if rep["window"][0] != "2022-06-01":
        print("[t368-harvest] ПРОВАЛ: окно большинства определено неверно: %r" % (rep["window"],))
        ok = False
    # хвост в двое суток - НЕ чужое окно (AUDNZD кончается 07-13)
    if any(r["symbol"] == "AUDNZD" for r in rep["rogue"]):
        print("[t368-harvest] ПРОВАЛ: хвост в двое суток принят за чужой корпус")
        ok = False
    if abs(rep["rogue_income_pct"] - 100.0 * 4500.0 / 20000.0) > 1e-6:
        print("[t368-harvest] ПРОВАЛ: доля дохода чужого окна посчитана неверно: %.3f"
              % rep["rogue_income_pct"])
        ok = False

    # ПОДСУНУТАЯ ПОЛОМКА 1: сравнение окон отключено (окно берётся у первой
    # ноги как эталон "по определению"). Аудит обязан ОСЛЕПНУТЬ.
    blind = rogue_rows(rows, window_key=("2025-01-01", "2025-06"))
    if [r["symbol"] for r in blind] == ["EURCAD"]:
        print("[t368-harvest] ПРОВАЛ: подсунутая поломка 1 не поймана "
              "(сравнение с ЧУЖИМ эталоном дало тот же ответ)")
        ok = False
    if len(blind) != 3:
        print("[t368-harvest] ПРОВАЛ: поломка 1 дала неожиданный ответ: %d" % len(blind))
        ok = False

    # -- 2. заражение знаком -------------------------------------------------
    cycles, lads = _fake_basket()
    r = sign_inversion(cycles, lads, 3)
    if r["tainted_events"] != 1:
        print("[t368-harvest] ПРОВАЛ: произведение двух минусов не опознано: %r"
              % (r["tainted_events"],))
        ok = False
    if r["tainted"] <= 0.0:
        print("[t368-harvest] ПРОВАЛ: заражение обязано быть ПОЛОЖИТЕЛЬНЫМ (в том и беда): %.3f"
              % r["tainted"])
        ok = False
    sh = knee_share(lads[1]["lots"][:15], lads[1]["dist"][:15], 12.0, 3)
    if sh >= 0.0:
        print("[t368-harvest] ПРОВАЛ: доля мелкого колена в глубокой корзине обязана быть "
              "отрицательной, получено %.3f" % sh)
        ok = False

    # ПОДСУНУТАЯ ПОЛОМКА 2: прибыль читается по модулю (как если бы висяк
    # считался прибыльным). Измеритель заражения обязан обнулиться.
    r_abs = sign_inversion(cycles, lads, 3, profit_of=lambda c: abs(float(c["profit"])))
    if r_abs["tainted_events"] != 0 or abs(r_abs["tainted"]) > 1e-9:
        print("[t368-harvest] ПРОВАЛ: подсунутая поломка 2 не поймана - заражение "
              "нашлось там, где убытков нет: %r" % (r_abs["tainted_events"],))
        ok = False

    # ПОДСУНУТАЯ ПОЛОМКА 3: тейк раздут так, что доля мелкого колена становится
    # положительной; тогда выдуманного дохода нет и мерить нечего.
    lad_wide = {"lots": lads[1]["lots"], "dist": lads[1]["dist"], "tp": [10000.0] * 15}
    r_wide = sign_inversion(cycles, {1: lad_wide, -1: lad_wide}, 3)
    if r_wide["tainted_events"] != 0:
        print("[t368-harvest] ПРОВАЛ: подсунутая поломка 3 не поймана - заражение "
              "нашлось при положительной доле")
        ok = False

    if ok:
        print("[t368-harvest] самопроверка пройдена, включая ЧЕТЫРЕ подсунутые поломки")
        return 0
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--provenance", action="store_true")
    ap.add_argument("--signcheck", action="store_true")
    a = ap.parse_args(argv)

    if a.self_test:
        return self_test()
    if a.provenance:
        rows, rep = provenance_live()
        print(render_provenance(rows, rep))
        return 0
    if a.signcheck:
        print(render_signcheck(signcheck_live()))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
