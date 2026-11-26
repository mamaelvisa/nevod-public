# -*- coding: utf-8 -*-
"""T-260 п.2: суд пробного режима - по всей ленте и ОТДЕЛЬНО на трудных участках.

ЧТО СУДИТСЯ. Рука realmoney (пробник выключен) против рук realmoney_probe3 и
realmoney_probe12 в ОДНОМ каталоге ноги: одна лента, одно окно, один чемпион,
различие ровно в пробном режиме. Пробник - идея оператора о починке завала в той
форме, которую движок умеет сегодня: при достижении глубины на теневой сетке шаг
колена расширяется, мультипликатор лота уменьшается.

ТРИ ТАБЛИЦЫ, потому что три разных вопроса:
  1. ВСЯ ЛЕНТА - парный вердикт через verdict_table (доход, пол, доход/пол, сделки).
  2. ТРУДНЫЕ УЧАСТКИ - 11 рыночных окон переписи T-260: доход и пол ВНУТРИ каждого,
     счёт побед по окнам. Это и есть ответ на вопрос «проходит ли он завал».
  3. ЦЕНА В ОБЫЧНОЕ ВРЕМЯ - дневная сетка стартов: p10, медиана, доля убыточных
     годовых окон. Починка, купленная доходом остальных лет, - не починка.

    python -X utf8 scripts/t260_probe_judge.py
    python -X utf8 scripts/t260_probe_judge.py --arms realmoney_probe3
    python -X utf8 scripts/t260_probe_judge.py --self-test
"""
import argparse
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
CATALOGS = os.path.join("run_catalog", "T215_ROBO_*__p*")
BASE_ARM = "realmoney"
ARMS = ("realmoney_probe3", "realmoney_probe12")


def leg_cards(symbol_dir: str, arms: tuple) -> dict:
    """{имя руки: путь к карточке} - только те руки, что уже посчитаны."""
    from python_bridge.catalog import cardfile      # T-231: карточка бывает .json.gz
    out = {}
    for arm in (BASE_ARM,) + tuple(arms):
        p = cardfile.resolve(os.path.join(symbol_dir, arm + ".json"))
        if os.path.exists(p):
            out[arm] = p
    return out


def episode_stats(card: dict, windows: list) -> list:
    """Доход и пол ноги ВНУТРИ каждого трудного участка."""
    from t252_window_shift import window_span
    rows = []
    for a, b, legs in windows:
        w = window_span(card, a, b)
        if w:
            rows.append({"from": w["start"], "income": w["income"],
                         "floor": w["floor_float"], "legs": legs})
    return rows


def daily_stats(card: dict, months: int = 12) -> dict:
    from t259_daily_grid import build, windows as daily_windows, summarize
    return summarize(daily_windows(build(card), months, 1))


def paired(base: list, arm: list) -> dict:
    """Счёт побед по окнам: доход выше и пол не глубже - это и есть вердикт."""
    won = lost = tied = 0
    for b, a in zip(base, arm):
        if abs(a["income"] - b["income"]) < 1e-9:
            tied += 1
        elif a["income"] > b["income"]:
            won += 1
        else:
            lost += 1
    floor_better = sum(1 for b, a in zip(base, arm) if a["floor"] < b["floor"] - 1e-9)
    return {"won": won, "lost": lost, "tied": tied, "floor_better": floor_better,
            "n": min(len(base), len(arm))}


def render(legs: list, windows: list) -> str:
    L = ["СУД ПРОБНОГО РЕЖИМА (T-260 п.2): рука без пробника против рук с пробником",
         "одна лента, одно окно, один чемпион; трудных участков в переписи: %d" % len(windows),
         "",
         "ТАБЛИЦА 1. ВСЯ ЛЕНТА",
         "%-8s %-16s %10s %10s %9s %8s %10s %10s" %
         ("нога", "рука", "доход", "пол", "доход/пол", "сделок", "d доход", "d пол")]
    for leg in legs:
        for name, m in leg["arms"].items():
            d_inc = m["income"] - leg["arms"][BASE_ARM]["income"]
            d_flo = m["floor"] - leg["arms"][BASE_ARM]["floor"]
            L.append("%-8s %-16s %10.0f %10.0f %9s %8d %10.0f %10.0f" % (
                leg["symbol"], name, m["income"], m["floor"],
                ("%.2f" % (m["income"] / m["floor"])) if m["floor"] else "-",
                m["trades"], d_inc, d_flo))
    L += ["", "ТАБЛИЦА 2. ТРУДНЫЕ УЧАСТКИ (парно по окнам)",
          "%-8s %-16s %8s %8s %8s %12s %12s" %
          ("нога", "рука", "выиграл", "проиграл", "ничья", "пол лучше", "сумма дохода")]
    for leg in legs:
        for name, ep in leg["episodes"].items():
            if name == BASE_ARM:
                continue
            p = paired(leg["episodes"][BASE_ARM], ep)
            L.append("%-8s %-16s %8d %8d %8d %10d/%d %12.0f" % (
                leg["symbol"], name, p["won"], p["lost"], p["tied"],
                p["floor_better"], p["n"], sum(r["income"] for r in ep)))
    L += ["", "ТАБЛИЦА 3. ЦЕНА В ОБЫЧНОЕ ВРЕМЯ (дневная сетка стартов, годовые окна)",
          "%-8s %-16s %10s %10s %10s %10s" % ("нога", "рука", "p10", "медиана", "убыт. окон", "окон")]
    for leg in legs:
        for name, d in leg["daily"].items():
            if not d:
                continue
            L.append("%-8s %-16s %10.0f %10.0f %9.0f%% %10d" % (
                leg["symbol"], name, d["p10"], d["median"], 100 * d["neg_share"], d["n"]))
    L += ["",
          "ЧИТАТЬ ТАК: вердикт даёт ТАБЛИЦА 2 в паре с ТАБЛИЦЕЙ 3. Выигрыш на трудных",
          "участках, оплаченный падением p10 в обычное время, - не починка, а другая",
          "геометрия: та же цена, просто взятая в другом месте."]
    return "\n".join(L) + "\n"


def collect(arms: tuple, root: str = ROOT) -> tuple:
    from t252_window_shift import load_card
    from t260_crisis_census import collect as census
    windows = [(c["start"], c["end"], sorted(c["legs"])) for c in census(0.5, 14, root)["clusters"]]
    legs = []
    for d in sorted(glob.glob(os.path.join(root, CATALOGS))):
        cards = leg_cards(d, arms)
        if len(cards) < 2:                       # только база - сравнивать не с чем
            continue
        leg = {"symbol": os.path.basename(d).split("_")[2], "arms": {}, "episodes": {}, "daily": {}}
        for name, path in cards.items():
            card = load_card(path)
            hours = card.get("hours") or []
            cyc = card.get("cycles") or []
            leg["arms"][name] = {
                # доход всей ленты = закрытая прибыль плюс плавающая на конце окна,
                # ровно как в дневной сетке: иначе открытая корзина исчезает из счёта
                "income": sum(v for _, v in cyc) + ((card.get("closes") or [(0, 0.0)])[-1][1]),
                "floor": abs(min([f for _, f in hours] or [0.0])),
                "trades": len(cyc)}
            leg["episodes"][name] = episode_stats(card, windows)
            leg["daily"][name] = daily_stats(card)
        legs.append(leg)
    return legs, windows


def self_test() -> int:
    base = [{"income": 100.0, "floor": 50.0}, {"income": -20.0, "floor": 80.0}]
    arm = [{"income": 120.0, "floor": 40.0}, {"income": -60.0, "floor": 90.0}]
    p = paired(base, arm)
    assert p == {"won": 1, "lost": 1, "tied": 0, "floor_better": 1, "n": 2}, p
    same = paired(base, base)
    assert same["tied"] == 2 and same["won"] == 0
    legs = [{"symbol": "TEST",
             "arms": {BASE_ARM: {"income": 100.0, "floor": 50.0, "trades": 10},
                      "realmoney_probe3": {"income": 60.0, "floor": 30.0, "trades": 4}},
             "episodes": {BASE_ARM: base, "realmoney_probe3": arm},
             "daily": {BASE_ARM: {"p10": 10.0, "median": 50.0, "neg_share": 0.1, "n": 100},
                       "realmoney_probe3": {"p10": -5.0, "median": 30.0, "neg_share": 0.3, "n": 100}}}]
    txt = render(legs, [(0, 1, ["TEST"])])
    assert "ТАБЛИЦА 2" in txt and "realmoney_probe3" in txt and "-40" in txt
    d = leg_cards(os.path.join(ROOT, "run_catalog", "нет такого"), ("realmoney_probe3",))
    assert d == {}
    print("самопроверка t260_probe_judge: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T260_probe_judge.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    arms = tuple(x.strip() for x in a.arms.split(",") if x.strip())
    legs, windows = collect(arms)
    if not legs:
        print("рук с пробником ещё нет ни в одном каталоге - судить нечего")
        return 1
    txt = render(legs, windows)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
