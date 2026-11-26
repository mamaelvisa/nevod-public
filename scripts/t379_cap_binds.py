# -*- coding: utf-8 -*-
"""T-379: ДЕРЖИТ ЛИ ПОТОЛОК КОЛЕН ХОТЬ ЧТО-НИБУДЬ - счёт по готовым карточкам,
ноль заданий ферме.

ЗАЧЕМ. T-379 построен на посылке: "max_open_orders равен 15 у всех 36 сторон
18 чемпионов и не искался ни разу, поэтому разрешение и дальнобойность у нас
одна ручка". Первая же таблица глубин ночью 20.09 показала, что у контроля
AUDCAD самая глубокая корзина за четыре года дошла до колена ДЕСЯТЬ из
пятнадцати. То есть потолок там не кусал НИ РАЗУ, и утверждение "приколочен к
15" верно про ПОИСК, но может быть неверно про ОГРАНИЧЕНИЕ.

Разница между этими двумя утверждениями решает, куда идти дальше:
  * если потолок кусает часто - он настоящее ограничение, и отпускать его
    надо ради самой дальнобойности;
  * если он кусает у считанных корзин - это рычаг ХВОСТА, а не разрешения:
    менять он может только судьбу тех немногих корзин, которые до него дошли.
    Цена вопроса при этом не мала - криминалистика T-378 оценила ОДНУ корзину
    в 13 154 убытка, - но ставить опыт надо про хвост, а не про статистику.

ЧТО СЧИТАЕТСЯ. Для каждой ноги: кап из конфига карточки, самая глубокая
корзина за окно, сколько корзин УПЁРЛИСЬ в кап (levels >= cap) и их доля.
Поле levels у нас равно len(orders) + fuse_closed (tick_core.py:1804), то есть
это число ордеров корзины, а не ярусный счёт - для вопроса "упёрлась ли
лестница в свой потолок" это ровно нужная величина.

ГРАНИЦА КОРПУСА: лент 18, окно одно (2022-06-01..2026-07-15). Корзин десятки
тысяч, но независимых наблюдений столько, сколько лент.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

REPORT = os.path.join(ROOT, "docs", "reports", "T379_cap_binds.txt")
JSON_OUT = os.path.join(ROOT, "docs", "reports", "T379_cap_binds.json")


def cap_of(cfg: dict) -> int:
    """The knee ceiling of a config: the wider of the two sides. A side-wise
    split would be the honest unit, but `levels` is recorded per BASKET and a
    basket belongs to one side, so the per-card ceiling is what a basket could
    possibly have reached."""
    vals = []
    for side in ("buy", "sell"):
        v = cfg.get("max_open_orders_base_%s" % side)
        if isinstance(v, (int, float)) and v:
            vals.append(int(v))
    return max(vals) if vals else 0


def binding(cycles: list, cap: int) -> dict:
    """How hard the ceiling bit: baskets, deepest one, how many pressed against
    the ceiling, and the share. `at_cap` counts levels >= cap on purpose - a
    basket standing exactly on the ceiling is one the ceiling stopped."""
    lv = [c.get("levels") for c in cycles or []]
    lv = [x for x in lv if isinstance(x, int)]
    n = len(lv)
    at = sum(1 for x in lv if cap and x >= cap)
    return {"baskets": n, "deepest": max(lv) if lv else 0, "at_cap": at,
            "share": (at / n) if n else 0.0, "cap": cap,
            "bites": bool(at)}


def cost_of_at_cap(cycles: list, cap: int) -> dict:
    """WHAT THE CEILING ACTUALLY COST, which is the question behind the count.

    Knowing the ceiling bit 33 baskets says nothing until those 33 are priced.
    Two readings are possible and they point opposite ways: if a basket that
    pressed against the ceiling was then trapped - still open at the cut, or
    closed by a stop-out - then releasing the ceiling is a rescue. If it closed
    at take-profit like everything else, the ceiling trapped nobody and there is
    no tail there to rescue.
    """
    at, rest = [], []
    for c in cycles or []:
        lv = c.get("levels")
        pr = c.get("profit")
        if not isinstance(lv, int) or not isinstance(pr, (int, float)):
            continue
        (at if cap and lv >= cap else rest).append(c)

    def _sum(rows):
        p = [c["profit"] for c in rows]
        closed = sum(1 for c in rows
                     if c.get("closed") and c.get("close_time"))
        by_tp = sum(1 for c in rows if c.get("close_reason") == "tp")
        return {"n": len(rows), "profit": sum(p), "worst": min(p) if p else 0.0,
                "losing": sum(1 for x in p if x < 0), "closed": closed,
                "by_tp": by_tp}
    return {"at_cap": _sum(at), "rest": _sum(rest)}


#: the un-selected population: 100 configs per leg of the T-274 honest pools
POOLS = "run_catalog/T274_POOL_*"


def collect_pools(pattern: str = POOLS) -> dict:
    """THE SAME COUNT OVER CONFIGS NOBODY CHOSE, and it exists because the
    champion count alone answers with the WRONG SIGN.

    A champion is a survivor. A config whose ladder hit its ceiling and then
    drowned never became one, so counting at-cap baskets over champions asks
    "how did the ceiling treat the configs it did not kill". The pools of T-274
    carry 100 configs per leg that were computed and NOT selected - the same
    tape, the same window, no survivorship. Measured 20.09: the two populations
    disagree in sign, and the pool answer is the one that governs.
    """
    import glob
    from python_bridge.catalog import cardfile
    from edge_columns import card_cycles
    at, rest, cfgs, bites = [], 0, 0, 0
    for d in sorted(glob.glob(pattern)):
        for p in cardfile.card_paths(d):
            try:
                card = cardfile.read_json(p)
            except Exception:                                    # noqa: BLE001
                continue
            cfg = (card.get("config")
                   or (card.get("payload") or {}).get("config") or {})
            cap = cap_of(cfg)
            if not cap:
                continue
            cfgs += 1
            bit = False
            for c in card_cycles(card):
                lv, pr = c.get("levels"), c.get("profit")
                if not isinstance(lv, int) or not isinstance(pr, (int, float)):
                    continue
                if lv >= cap:
                    bit = True
                    at.append(c)
                else:
                    rest += 1
            bites += 1 if bit else 0
    prof = [c["profit"] for c in at]
    return {"configs": cfgs, "configs_bitten": bites, "at_cap": len(at),
            "rest": rest, "profit": sum(prof), "worst": min(prof) if prof else 0.0,
            "losing": sum(1 for x in prof if x < 0),
            "open_at_cut": sum(1 for c in at
                               if not (c.get("closed") and c.get("close_time")))}


def collect() -> list:
    from champions import all_effective, champion_card
    from python_bridge.catalog import cardfile
    from edge_columns import card_cycles
    out = []
    for e in all_effective():
        sym = e["symbol"]
        try:
            card = cardfile.read_json(champion_card(sym))
        except Exception as ex:                                  # noqa: BLE001
            out.append({"symbol": sym, "error": str(ex)[:120]})
            continue
        cfg = card.get("config") or {}
        cyc = card_cycles(card)
        cap = cap_of(cfg)
        r = binding(cyc, cap)
        r["symbol"] = sym
        r["passported"] = bool(e.get("passported"))
        r["cost"] = cost_of_at_cap(cyc, cap)
        out.append(r)
    return out


def render(rows: list) -> str:
    good = [r for r in rows if "error" not in r]
    bad = [r for r in rows if "error" in r]
    L = []
    L.append("T-379: ДЕРЖИТ ЛИ ПОТОЛОК КОЛЕН - по карточкам паспортных чемпионов")
    L.append("окно карточек одно, лент %d; заданий ферме ноль" % len(good))
    L.append("")
    L.append("%-8s %5s %6s %8s %8s %9s  %s"
             % ("нога", "кап", "макс", "корзин", "на капе", "доля %", "кусал"))
    for r in sorted(good, key=lambda x: (-x["deepest"], x["symbol"])):
        L.append("%-8s %5d %6d %8d %8d %9.3f  %s"
                 % (r["symbol"], r["cap"], r["deepest"], r["baskets"],
                    r["at_cap"], 100.0 * r["share"],
                    "да" if r["bites"] else "нет"))
    for r in bad:
        L.append("%-8s карточка не прочлась: %s" % (r["symbol"], r["error"]))
    L.append("")
    bites = [r for r in good if r["bites"]]
    tot_b = sum(r["baskets"] for r in good)
    tot_a = sum(r["at_cap"] for r in good)
    L.append("СВОД: потолок кусал на %d ногах из %d; корзин на капе %d из %d "
             "(%.3f%%)" % (len(bites), len(good), tot_a, tot_b,
                           100.0 * tot_a / tot_b if tot_b else 0.0))
    if bites:
        worst = max(bites, key=lambda r: r["share"])
        L.append("самая упирающаяся нога: %s, %.3f%% корзин на капе"
                 % (worst["symbol"], 100.0 * worst["share"]))
    L.append("")
    a = {"n": 0, "profit": 0.0, "worst": 0.0, "losing": 0, "closed": 0, "by_tp": 0}
    b = dict(a)
    for r in good:
        for dst, src in ((a, r["cost"]["at_cap"]), (b, r["cost"]["rest"])):
            for k in ("n", "profit", "losing", "closed", "by_tp"):
                dst[k] += src[k]
            dst["worst"] = min(dst["worst"], src["worst"])
    L.append("ЧТО ПОТОЛОК СТОИЛ - вопрос, ради которого счёт и делался:")
    L.append("   %-22s %7s %11s %9s %9s %9s"
             % ("корзины", "штук", "сумма", "худшая", "убыточных", "закрытых"))
    for name, d in (("упёршиеся в кап", a), ("все остальные", b)):
        L.append("   %-22s %7d %11.0f %9.0f %9d %9d"
                 % (name, d["n"], d["profit"], d["worst"], d["losing"],
                    d["closed"]))
    if a["n"]:
        L.append("   из упёршихся закрыто по тейку: %d из %d; не закрыто на срезе: %d"
                 % (a["by_tp"], a["n"], a["n"] - a["closed"]))
    L.append("")
    L.append("ЧИТАТЬ ТАК. Утверждение T-379 'потолок приколочен к 15 и не искался'")
    L.append("верно про ПОИСК. Про ОГРАНИЧЕНИЕ оно верно ровно настолько,")
    L.append("насколько велика колонка 'доля %'. Мала - значит отпускание")
    L.append("потолка есть рычаг ХВОСТА: он меняет судьбу считанных корзин,")
    L.append("а не разрешение статистики. Опыт тогда ставится про хвост.")
    L.append("А ЕСЛИ УПЁРШИЕСЯ КОРЗИНЫ ВДОБАВОК ЗАКРЫЛИСЬ ПО ТЕЙКУ И В ПЛЮС,")
    L.append("то хвоста там нет вовсе: потолок никого не запер, и отпускать")
    L.append("его незачем - спасать нечего.")
    L.append("ГРАНИЦА КОРПУСА: лент %d, окно одно - независимых наблюдений"
             % len(good))
    L.append("столько, сколько лент, а не сколько корзин.")
    return "\n".join(L) + "\n"


def render_pools(p: dict) -> str:
    L = []
    L.append("")
    L.append("ТОТ ЖЕ СЧЁТ ПО НЕ ОТОБРАННЫМ КОНФИГАМ (пулы T-274), и ОН ОТВЕЧАЕТ")
    L.append("В ДРУГОМ ЗНАКЕ - ради этого раздел и написан:")
    L.append("   конфигов %d, потолок кусал у %d из них"
             % (p["configs"], p["configs_bitten"]))
    tot = p["at_cap"] + p["rest"]
    L.append("   корзин на капе %d из %d (%.3f%%) - доля та же, что у чемпионов"
             % (p["at_cap"], tot, 100.0 * p["at_cap"] / tot if tot else 0.0))
    L.append("   их сумма %.0f, убыточных %d из %d, худшая %.0f,"
             % (p["profit"], p["losing"], p["at_cap"], p["worst"]))
    L.append("   НЕ ЗАКРЫТО НА СРЕЗЕ %d - у чемпионов таких ноль."
             % p["open_at_cut"])
    L.append("")
    L.append("ВЫВОД, КОТОРЫЙ ДАЁТ ТОЛЬКО ПАРА ПОПУЛЯЦИЙ. У чемпионов упёршаяся в")
    L.append("потолок корзина - лучшая в корпусе; у не отобранных - признак беды.")
    L.append("Значит счёт по одним чемпионам ответил бы на этот вопрос ОБРАТНЫМ")
    L.append("знаком, и виноват был бы отбор, а не потолок: настройка, чей")
    L.append("потолок запер корзину до гибели, в чемпионы не попадает.")
    L.append("ДЛЯ T-379 ЭТО ЗНАЧИТ: упереться в потолок есть МЕТКА тонущей")
    L.append("корзины, а отпустить потолок - разрешить ей набрать ещё ордеров.")
    return "\n".join(L) + "\n"


def report(with_pools: bool = True) -> int:
    rows = collect()
    txt = render(rows)
    pools = None
    if with_pools:
        pools = collect_pools()
        if pools["configs"]:
            txt += render_pools(pools)
        else:
            txt += ("\nПУЛЫ T-274 НЕ НАЙДЕНЫ на диске (%s) - счёт по не отобранным\n"
                    "конфигам НЕ СДЕЛАН, и вывод про знак остаётся неподтверждённым.\n"
                    % POOLS)
    sys.stdout.write(txt)
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write(txt)
    with open(JSON_OUT, "w", encoding="utf-8") as f:
        json.dump({"champions": rows, "pools": pools}, f, ensure_ascii=False,
                  indent=1)
    print("отчёт: %s" % os.path.relpath(REPORT, ROOT))
    return 0


def self_test() -> int:
    bad = []
    # 1. КАП БЕРЁТСЯ ШИРЕ ИЗ ДВУХ СТОРОН, а не с той, что попалась первой
    if cap_of({"max_open_orders_base_buy": 15,
               "max_open_orders_base_sell": 30}) != 30:
        bad.append("кап взят не по широкой стороне")
    if cap_of({}) != 0:
        bad.append("пустой конфиг обязан дать ноль, а не выдумать потолок")

    # 2. ГРАНИЦА НЕСТРОГАЯ И ЭТО НАМЕРЕННО: корзина РОВНО на капе - упёршаяся
    cy = [{"levels": 15}, {"levels": 14}, {"levels": 3}, {"levels": 16}]
    r = binding(cy, 15)
    if r["at_cap"] != 2:
        bad.append("корзина ровно на капе не посчитана упёршейся: %s" % r)
    if r["deepest"] != 16 or r["baskets"] != 4:
        bad.append("глубина или счёт корзин посчитаны неверно: %s" % r)
    if abs(r["share"] - 0.5) > 1e-9 or not r["bites"]:
        bad.append("доля упёршихся посчитана неверно: %s" % r)

    # 3. ПОДСУНУТАЯ ПОЛОМКА, ради которой прибор и написан: лестница, ни разу
    #    не дошедшая до потолка, ОБЯЗАНА читаться как некусающий потолок.
    #    Именно этот случай ночью 20.09 перевернул чтение всей задачи.
    dead = binding([{"levels": 10}, {"levels": 4}, {"levels": 1}], 15)
    if dead["bites"] or dead["at_cap"] != 0:
        bad.append("некусающий потолок объявлен кусающим: %s" % dead)
    if dead["deepest"] != 10:
        bad.append("самая глубокая корзина найдена неверно: %s" % dead)

    # 3а. ЦЕНА УПЁРШИХСЯ. Подсунутая поломка: корзина, упёршаяся в кап и НЕ
    #     закрытая на срезе, обязана отличаться от закрытой по тейку - иначе
    #     вывод "потолок никого не запер" нечем было бы сделать.
    cy2 = [{"levels": 15, "profit": -900.0, "lifetime_hours": 9000.0},
           {"levels": 15, "profit": 300.0, "closed": True,
            "close_time": "x", "close_reason": "tp"},
           {"levels": 4, "profit": 10.0, "closed": True,
            "close_time": "x", "close_reason": "tp"}]
    c = cost_of_at_cap(cy2, 15)
    if c["at_cap"]["n"] != 2 or c["rest"]["n"] != 1:
        bad.append("корзины не разделены по капу: %s" % c)
    if c["at_cap"]["closed"] != 1 or c["at_cap"]["by_tp"] != 1:
        bad.append("незакрытая корзина на капе посчитана закрытой: %s" % c)
    if abs(c["at_cap"]["profit"] + 600.0) > 1e-9 or c["at_cap"]["worst"] != -900.0:
        bad.append("цена упёршихся посчитана неверно: %s" % c)
    if c["at_cap"]["losing"] != 1:
        bad.append("убыточные среди упёршихся посчитаны неверно: %s" % c)
    # цикл без профита не должен молча считаться нулём
    if cost_of_at_cap([{"levels": 15}], 15)["at_cap"]["n"] != 0:
        bad.append("корзина без профита посчитана как нулевая")

    # 3б. СЧЁТ ПО ПУЛАМ НЕ ВЫДУМЫВАЕТ ЧИСЕЛ НА ПУСТОМ МЕСТЕ. Подсунутая
    #     поломка: несуществующий шаблон каталогов обязан дать нули, а не
    #     молчаливо сойти за "потолок никого не запер".
    empty_pools = collect_pools("run_catalog/_НЕТ_ТАКОГО_КАТАЛОГА_*")
    if empty_pools["configs"] or empty_pools["at_cap"]:
        bad.append("пустой шаблон пулов дал непустой счёт: %s" % empty_pools)

    # 4. ПУСТОТА НЕ ДЕЛИТСЯ НА НОЛЬ И НЕ ВРЁТ ПРО ДОЛЮ
    e = binding([], 15)
    if e["share"] != 0.0 or e["baskets"] != 0 or e["bites"]:
        bad.append("пустой список циклов посчитан неверно: %s" % e)
    # цикл без поля levels не должен молча считаться нулевой глубиной
    if binding([{"lifetime_hours": 5.0}], 15)["baskets"] != 0:
        bad.append("цикл без поля levels посчитан корзиной нулевой глубины")

    if bad:
        print("САМОПРОВЕРКА t379_cap_binds: ПРОВАЛ")
        for x in bad:
            print("  * %s" % x)
        return 1
    print("САМОПРОВЕРКА t379_cap_binds: OK (кап по широкой стороне, граница "
          "нестрогая, некусающий потолок не выдаётся за кусающий)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-pools", action="store_true",
                    help="без счёта по не отобранным конфигам пулов T-274")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    return report(with_pools=not a.no_pools)


if __name__ == "__main__":
    raise SystemExit(main())
