# -*- coding: utf-8 -*-
"""T-418/T-414: ПЕРЕПРОГОН НАДБАВКИ - ЧУЖУЮ ЛЕНТУ ЭМУЛИРОВАЛИ НЕ ТЕМ ЧИСЛОМ.

ЧТО СЛУЧИЛОСЬ. 22.09 опубликован заголовок: "вся разница между лентами в
деньгах - это спред, до сорока одного цента". Доказательством служила рука,
где к НАШЕЙ ленте равномерно прибавлено 0.1743 пипса - взвешенная по тикам
разница средних спредов двух лент; она дала 4646.09 против 4646.50 у чужой.

ЧТО ИЗМЕРЕНО СЕГОДНЯ. Спред в ТЕ САМЫЕ тики, где у чемпиона реально идут
ордера, на обеих лентах:

    наша лента, наши моменты      0.3371
    ЧУЖАЯ лента, НАШИ моменты     0.3855
    чужая лента, её моменты       0.3368
    наша лента, чужие моменты     0.3998

То есть в моменты, когда мы торгуем, чужая лента дороже нашей на 0.0484
пипса, а не на 0.1743. Её среднее выше нашего в 1.76 раза за счёт ТИХИХ
часов: у Dukascopy спред раздут в неактивное время и сжат в активное, а
сетка торгует в активное (минута ордера ходит в 3.7 раза больше средней).

ПОЧЕМУ ЭТО ПЕРЕПРОГОН, А НЕ ОГОВОРКА. Правило проекта: когда ВХОДНЫЕ
УСЛОВИЯ прогона оказались неверны, ответ - перепрогон. Вчерашняя рука
переплачивала в 3.6 раза и всё равно попала в чужую ленту до 41 цента;
значит либо совпадение случайно, либо спред объясняет не всё. Надбавка
0.0484 отвечает на это прямо.

ПРЕДСКАЗАНИЕ, ЗАПИСАНО ДО ПРОГОНА 23.09.2026. По измеренному наклону
(218-239 долларов на пипс, с подлинейностью) надбавка 0.0484 стоит около
11 долларов: жду 4673 плюс-минус 5. Тогда до чужой ленты (4646.50)
останется около 27 долларов, то есть 0.6% дохода, которые спредом НЕ
объясняются. НЕОЖИДАННОСТЬЮ СЧИТАТЬ: попадание в 4646 и тут - это значило
бы, что доход не линеен по надбавке вовсе и наклон мерили не тем.

ЗАПУСК:
    python -X utf8 scripts/t418_pad_recheck.py --self-test
    python -X utf8 scripts/t418_pad_recheck.py
"""
# netprofit:ok - судит по net_profit_liquidation.
# table:ok - одна рука против двух опубликованных чисел, не вердикт рук.
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T418_pad_recheck.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T418_pad_recheck.json")
D_FROM, D_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000.0
CATALOG = "T215_PASSPORT_EURUSD"
RUN_ID = "6942bdb4"

#: Надбавка, измеренная В МОМЕНТЫ ОРДЕРОВ, а не по всей ленте.
PAD_EVENT = 0.0484
#: Вчерашняя надбавка - по взвешенному тиками среднему всей ленты.
PAD_TAPE = 0.1743
#: Опубликованные 22.09 числа, к которым всё это и относится.
PUB_OURS, PUB_PAD, PUB_FOREIGN = 4684.09, 4646.09, 4646.50


def gap_share(ours, arm, foreign):
    """Какую долю денежного разрыва между лентами объясняет надбавка.

    Единица - объясняет целиком. Ноль - не объясняет ничего.
    """
    denom = ours - foreign
    if not denom:
        return None
    return (ours - arm) / denom


def _selftest() -> int:
    # 1. ПОЛНОЕ ОБЪЯСНЕНИЕ ДАЁТ РОВНО ЕДИНИЦУ - иначе мера врёт в свою
    #    пользу на самом важном случае.
    assert abs(gap_share(100.0, 60.0, 60.0) - 1.0) < 1e-12
    # 2. ПОЛОВИНА РАЗРЫВА - РОВНО ПОЛОВИНА.
    assert abs(gap_share(100.0, 80.0, 60.0) - 0.5) < 1e-12
    # 3. ПЕРЕПЛАТА ДАЁТ БОЛЬШЕ ЕДИНИЦЫ, и это не ошибка: рука, ушедшая ниже
    #    чужой ленты, объяснила разрыв С ИЗБЫТКОМ.
    assert gap_share(100.0, 50.0, 60.0) > 1.0
    # 4. НУЛЕВОЙ РАЗРЫВ НЕ ДЕЛИТСЯ НА НОЛЬ.
    assert gap_share(100.0, 90.0, 100.0) is None
    # 5. ЧИСЛА ВЧЕРАШНЕЙ ПУБЛИКАЦИИ НЕ ПОДМЕНЕНЫ. Если кто-то поправит их
    #    в этом файле, сравнение перестанет быть сравнением с публикацией.
    assert (PUB_OURS, PUB_PAD, PUB_FOREIGN) == (4684.09, 4646.09, 4646.50)
    assert abs(gap_share(PUB_OURS, PUB_PAD, PUB_FOREIGN) - 1.0) < 0.02
    # 6. НАДБАВКА ПО СОБЫТИЯМ СИЛЬНО МЕНЬШЕ ЛЕНТОЧНОЙ - в этом весь опыт.
    #    Если однажды они сравняются, опыт потерял смысл и это видно сразу.
    assert PAD_EVENT < PAD_TAPE / 3.0
    print("t418_pad_recheck: 6 самопроверок пройдено")
    return 0


def one(pad):
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog", CATALOG)),
                       RUN_ID, "EURUSD", DEPOSIT, "none",
                       date_from=D_FROM, date_to=D_TO, save=False,
                       require_cache=True,
                       cache_dir=os.path.join(ROOT, "tick_cache"),
                       config_patch={"spread_pad_pips": pad} if pad else None)
    return {"income": float(m.get("net_profit_liquidation") or 0.0),
            "floor": abs(m.get("equity_max_drawdown") or 0.0),
            "trades": m.get("trades"), "cycles": m.get("cycles")}


def render(res):
    import provenance
    L = ["T-418: НАДБАВКА ПО МОМЕНТАМ ОРДЕРОВ ПРОТИВ НАДБАВКИ ПО ЛЕНТЕ"]
    L.append(provenance.stamp(
        profile="LAB_MANUAL полный рецепт; карточка 6942bdb4 EURUSD паспорт",
        units={"надбавка по событиям": PAD_EVENT, "надбавка по ленте": PAD_TAPE,
               "депозит": int(DEPOSIT)},
        window="%s..%s" % (D_FROM, D_TO),
        source="лента tick_cache (наша); опубликованные числа - T-414 от 22.09"))
    L.append("")
    L.append("СПРЕД В ТЕ САМЫЕ ТИКИ, ГДЕ ИДУТ ОРДЕРА (измерено 23.09):")
    L.append("  наша лента, наши моменты    0.3371")
    L.append("  ЧУЖАЯ лента, НАШИ моменты   0.3855   разница 0.0484")
    L.append("  чужая лента, её моменты     0.3368")
    L.append("  наша лента, чужие моменты   0.3998")
    L.append("")
    L.append("%-28s %10s %10s %8s %8s" % ("рука", "доход", "пол", "сделок",
                                          "корзин"))
    L.append("%-28s %10.2f %10s %8s %8s"
             % ("наша лента (опубл. 22.09)", PUB_OURS, "1213.68", "939", "940"))
    L.append("%-28s %10.2f %10s %8s %8s"
             % ("надбавка 0.1743 (опубл.)", PUB_PAD, "1214.87", "-", "941"))
    for k in ("event", "tape"):
        r = res.get(k)
        if r:
            L.append("%-28s %10.2f %10.2f %8s %8s"
                     % ("надбавка %.4f (сегодня)"
                        % (PAD_EVENT if k == "event" else PAD_TAPE),
                        r["income"], r["floor"], r["trades"], r["cycles"]))
    L.append("%-28s %10.2f %10s %8s %8s"
             % ("ЧУЖАЯ ЛЕНТА (опубл.)", PUB_FOREIGN, "1314.12", "-", "967"))
    ev = res.get("event")
    if ev:
        sh = gap_share(PUB_OURS, ev["income"], PUB_FOREIGN)
        L.append("")
        L.append("РАЗРЫВ МЕЖДУ ЛЕНТАМИ: %.2f доллара (%.2f против %.2f)."
                 % (PUB_OURS - PUB_FOREIGN, PUB_OURS, PUB_FOREIGN))
        L.append("ПРАВИЛЬНАЯ НАДБАВКА ОБЪЯСНЯЕТ %.0f%% ЭТОГО РАЗРЫВА, остальное"
                 % (100.0 * sh if sh is not None else float("nan")))
        L.append("не спред: %.2f доллара на плотности тиков и траектории."
                 % (ev["income"] - PUB_FOREIGN))
    L.append("")
    L.append("ЧИТАТЬ ТАК: вчерашняя рука переплачивала в 3.6 раза и всё равно")
    L.append("попала в чужую ленту. Совпадение двух чисел при РАЗНЫХ условиях -")
    L.append("подозрение, а не подтверждение; это записано в конституции")
    L.append("проекта и ровно так здесь и сработало.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--tape-arm", action="store_true",
                    help="повторить и вчерашнюю надбавку - сверка воспроизводимости")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    res = {}
    if os.path.exists(OUT_JSON):
        with open(OUT_JSON, encoding="utf-8") as f:
            res = json.load(f)
    jobs = [("event", PAD_EVENT)]
    if a.tape_arm:
        jobs.append(("tape", PAD_TAPE))
    for key, pad in jobs:
        if key in res:
            continue
        t0 = time.time()
        res[key] = one(pad)
        print("[надбавка] %s pad %.4f -> доход %.2f, пол %.2f (%.0f с)"
              % (key, pad, res[key]["income"], res[key]["floor"],
                 time.time() - t0), flush=True)
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
    text = render(res)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    print()
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
