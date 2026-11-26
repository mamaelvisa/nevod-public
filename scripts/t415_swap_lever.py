# -*- coding: utf-8 -*-
"""T-415: ЧТО ДАЁТ СВОП В ЛИНИИ БЕЗУБЫТКА - ПАРНО И НА ДВУХ ЛЕНТАХ.

ЗАЧЕМ РЫЧАГ ВООБЩЕ ЗАВЕДЁН. Линия безубытка не знает про накопленный керри,
поэтому долго висящая корзина закрывается по цели "безубыток плюс отступ" и
всё равно в минусе. Измерено 22.09 на EURUSD-чемпионе: ВСЕ ПЯТЬ убыточных
корзин из 940 - долгожители 2-5 месяцев, суммарно -357 против +5306 валовой.

ЧТО ИМЕННО СРАВНИВАЕТСЯ. Три режима на одной карточке, одном окне и одном
депозите; различие ровно одно - поле noloss_swap_mode:
  off       - как у советника (у открытой позиции MT5 отдаёт своп нулём);
  cost_only - член применяется, только когда накопленный своп ОТРИЦАТЕЛЕН,
              то есть цель уезжает ОТ рынка;
  both      - в обе стороны; на стороне с положительным свопом цель едет
              НАВСТРЕЧУ рынку и учащает брокерский отказ "Invalid stops",
              который не смоделирован нигде. Поэтому both несёт UNVERIFIED.

И ВСЁ ЭТО НА ДВУХ ЛЕНТАХ. Рычаг работает через своп, а своп зависит от
времени удержания, а время удержания - от микроструктуры ленты. Если вывод
держится только на нашем поставщике, он не вывод.

ЧТО СУДИТСЯ. Не только доход и пол: главное предсказание задачи - про ЧИСЛО
УБЫТОЧНЫХ КОРЗИН, и оно печатается отдельной колонкой. Прибор, который
показал бы только деньги, на свой же вопрос не ответил бы.

ЗАПУСК:
    python -X utf8 scripts/t415_swap_lever.py --self-test
    python -X utf8 scripts/t415_swap_lever.py
"""
# netprofit:ok - судит по net_profit_liquidation, net_profit не печатает.
import argparse
import gzip
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CARD = "6942bdb4"
CATALOG = os.path.join(ROOT, "run_catalog", "T215_PASSPORT_EURUSD")
SYMBOL = "EURUSD"
DEPOSIT = 90000.0
D_FROM, D_TO = "2022-06-01", "2026-07-15"
OURS = os.path.join(ROOT, "tick_cache")
THEIRS = os.path.join(ROOT, "tick_cache_duka")
MODES = ("off", "cost_only", "both")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T415_swap_lever.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T415_swap_lever.json")

#: Порог долгожителя - из измерения, а не из головы: все пять убыточных
#: корзин EURUSD жили от 1400 часов (два месяца) и выше, а средняя корзина
#: 66.8 часа. Любая граница между ними делит одно и то же множество.
OLD_HOURS = 720.0


def losers(cycles):
    """(сколько закрылось в минусе, сумма их убытка, сколько из них старше
    OLD_HOURS). Третье число - проверка самого объяснения: если убыточные
    корзины перестанут быть долгожителями, значит механизм другой."""
    n, total, old = 0, 0.0, 0
    for c in cycles or []:
        p = c.get("profit")
        if not isinstance(p, (int, float)) or p >= 0 or not c.get("closed"):
            continue
        n += 1
        total += p
        if float(c.get("lifetime_hours") or 0.0) >= OLD_HOURS:
            old += 1
    return n, total, old


def one(cache_dir, mode):
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    patch = None if mode == "off" else {
        "noloss_swap_mode_base_buy": mode,
        "noloss_swap_mode_base_sell": mode,
    }
    sink = {}
    m = run_fixed_pass(RunCatalog(CATALOG), CARD, SYMBOL, DEPOSIT, "none",
                       date_from=D_FROM, date_to=D_TO, save=False,
                       require_cache=True, cache_dir=cache_dir, sink=sink,
                       config_patch=patch)
    inc = float(m.get("net_profit_liquidation") or 0.0)
    fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
    n, tot, old = losers(sink.get("cycles"))
    return {"mode": mode, "income": inc, "floor": fl, "ratio": inc / fl,
            "trades": m.get("trades"), "holding": m.get("holding_hours_mean"),
            "holding_max": m.get("holding_hours_max"),
            "gross_profit": m.get("gross_profit"),
            "gross_loss": m.get("gross_loss"),
            "floating": m.get("open_cycle_floating"),
            "loss_count": n, "loss_sum": tot, "loss_old": old}


def verdict(off, on):
    """Вердикт по предсказаниям T-415, записанным ДО прогона."""
    out = []
    out.append((1, "убыточных корзин станет 0 или 1",
                "убыточных %d -> %d (из них долгожителей %d -> %d)"
                % (off["loss_count"], on["loss_count"], off["loss_old"],
                   on["loss_old"]),
                on["loss_count"] <= 1))
    d_fl = (on["floor"] - off["floor"]) / off["floor"] if off["floor"] else 0.0
    out.append((2, "пол вырастет - и это главная цена",
                "пол %.0f -> %.0f (%+.1f%%)"
                % (off["floor"], on["floor"], 100 * d_fl), d_fl > 0.0))
    d_inc = ((on["income"] - off["income"]) / abs(off["income"])
             if off["income"] else 0.0)
    out.append((3, "доход изменится мало (меньше 7%)",
                "ликвидация %.0f -> %.0f (%+.1f%%)"
                % (off["income"], on["income"], 100 * d_inc),
                abs(d_inc) < 0.07))
    out.append((4, "корзин станет меньше",
                "сделок %s -> %s" % (off["trades"], on["trades"]),
                (on["trades"] or 0) < (off["trades"] or 0)))
    return out


def surprise(off, on, tol=0.005):
    """Неожиданность, названная ДО опыта: доход ВЫРОС, а пол НЕ вырос."""
    grew = on["income"] > off["income"] * (1.0 + tol)
    floor_flat = on["floor"] <= off["floor"] * (1.0 + tol)
    return bool(grew and floor_flat)


def _selftest() -> int:
    # 1. УБЫТОЧНЫЕ СЧИТАЮТСЯ ТОЛЬКО СРЕДИ ЗАКРЫТЫХ: висяк на конце окна
    #    минусовой почти всегда, и включать его значило бы считать одно и
    #    то же дважды - он уже сидит в плавающей части ликвидации.
    cyc = [{"profit": -10.0, "closed": True, "lifetime_hours": 3000.0},
           {"profit": -5.0, "closed": False, "lifetime_hours": 4000.0},
           {"profit": 7.0, "closed": True, "lifetime_hours": 10.0},
           {"profit": -1.0, "closed": True, "lifetime_hours": 5.0}]
    n, tot, old = losers(cyc)
    assert (n, round(tot, 6), old) == (2, -11.0, 1), (n, tot, old)

    # 2. ПУСТОЙ СПИСОК - НЕ ОШИБКА, А НОЛЬ.
    assert losers([]) == (0, 0.0, 0)
    assert losers(None) == (0, 0.0, 0)

    # 3. ПРЕДСКАЗАНИЕ 1 СЧИТАЕТ ПО ПОРОГУ "НОЛЬ ИЛИ ОДИН", а не по падению.
    off = {"loss_count": 5, "loss_old": 5, "floor": 1000.0, "income": 4000.0,
           "trades": 900}
    on = {"loss_count": 2, "loss_old": 2, "floor": 1100.0, "income": 4100.0,
          "trades": 880}
    v = {x[0]: x[3] for x in verdict(off, on)}
    assert v[1] is False, v
    on2 = dict(on, loss_count=1)
    assert {x[0]: x[3] for x in verdict(off, on2)}[1] is True

    # 4. ПРЕДСКАЗАНИЕ 3 - ПРО МОДУЛЬ, в обе стороны.
    assert {x[0]: x[3] for x in verdict(off, dict(on, income=4100.0))}[3] is True
    assert {x[0]: x[3] for x in verdict(off, dict(on, income=4600.0))}[3] is False
    assert {x[0]: x[3] for x in verdict(off, dict(on, income=3600.0))}[3] is False

    # 5. НЕОЖИДАННОСТЬ - ЭТО ОБА УСЛОВИЯ СРАЗУ, а не любое улучшение.
    assert surprise(off, dict(on, income=4400.0, floor=1000.0)) is True
    assert surprise(off, dict(on, income=4400.0, floor=1300.0)) is False
    assert surprise(off, dict(on, income=4000.0, floor=1000.0)) is False

    print("t415_swap_lever: 5 самопроверок пройдено")
    return 0


def render(data) -> str:
    import provenance
    L = ["T-415: НАКОПЛЕННЫЙ СВОП В ЛИНИИ БЕЗУБЫТКА"]
    L.append(provenance.stamp(
        profile="LAB_MANUAL полный рецепт: своп+комиссия, стоп-аут+обрезка, "
                "0/0 задержка, плечо 1:500",
        units={"режимов": len(MODES), "лент": len(data), "депозит": int(DEPOSIT),
               "порог долгожителя, ч": int(OLD_HOURS)},
        window="%s..%s" % (D_FROM, D_TO),
        source="карточка %s; ленты tick_cache и tick_cache_duka" % CARD))
    L.append("")
    L.append("РЫЧАГ NEVOD-ONLY: у советника своп в линию безубытка не входит")
    L.append("(у открытой позиции MT5 отдаёт его нулём, проверено dda15b8f).")
    L.append("Карточка с включённым рычагом помечена непереносимой в MT5.")
    L.append("")
    for tag, rows in data:
        L.append("ЛЕНТА: %s" % tag)
        L.append("%-10s %11s %10s %9s %7s %8s %9s %9s %8s"
                 % ("режим", "ликвидация", "пол", "доход/пол", "сделок",
                    "убыточн", "их убыток", "долгожит", "держ,ч"))
        for r in rows:
            L.append("%-10s %11.2f %10.2f %9.3f %7s %8d %9.2f %9d %8.2f"
                     % (r["mode"], r["income"], r["floor"], r["ratio"],
                        r["trades"], r["loss_count"], r["loss_sum"],
                        r["loss_old"], r["holding"]))
        off = rows[0]
        for r in rows[1:]:
            L.append("")
            L.append("  ПРЕДСКАЗАНИЯ, ЗАПИСАННЫЕ ДО ПРОГОНА (режим %s)" % r["mode"])
            hit = miss = 0
            for num, text, fact, ok in verdict(off, r):
                hit += 1 if ok else 0
                miss += 0 if ok else 1
                L.append("    (%d) %-42s %s" % (num, text,
                                                "СБЫЛОСЬ" if ok else "МИМО   "))
                L.append("        %s" % fact)
            L.append("    ИТОГ: сбылось %d, мимо %d" % (hit, miss))
            if surprise(off, r):
                L.append("    НЕОЖИДАННОСТЬ, НАЗВАННАЯ ДО ОПЫТА: доход вырос, "
                         "а пол нет.")
                L.append("    Значит керри у долгожителей мы просто дарим, и "
                         "рычаг надо включать,")
                L.append("    а не изучать.")
        L.append("")
    L.append("ЧИТАТЬ ТАК: колонка 'убыточн' - это ответ на сам вопрос задачи,")
    L.append("а не приложение к деньгам. Колонка 'долгожит' проверяет само")
    L.append("объяснение: если убыточные корзины перестали быть долгожителями,")
    L.append("механизм другой, и вывод про своп неверен независимо от денег.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--tapes", default="both", choices=("ours", "both"))
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    tapes = [("наша (robo)", OURS)]
    if a.tapes == "both":
        tapes.append(("чужая (duka)", THEIRS))

    data, raw = [], {}
    for tag, cache in tapes:
        rows = []
        for mode in MODES:
            t0 = time.time()
            r = one(cache, mode)
            rows.append(r)
            raw.setdefault(tag, []).append(r)
            print("[T-415] %-14s %-10s: доход %8.2f, пол %8.2f, убыточных %d "
                  "(долгожителей %d), сделок %s (%.0f с)"
                  % (tag, mode, r["income"], r["floor"], r["loss_count"],
                     r["loss_old"], r["trades"], time.time() - t0), flush=True)
            with open(OUT_JSON, "w", encoding="utf-8") as f:
                json.dump(raw, f, ensure_ascii=False, indent=1)
        data.append((tag, rows))

    text = render(data)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    print()
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
