# -*- coding: utf-8 -*-
"""T-356: МЕНЯЮТ ЛИ ИЗДЕРЖКИ САМУ ТРАЕКТОРИЮ, А НЕ ТОЛЬКО СЧЁТ.

ЗАМЕЧАНИЕ ОПЕРАТОРА 20.09 дословно: "свопы неизбежно изменяют траекторию
прохождения ленты ботом хотя бы потому, что TP сдвигается и сделки закрываются и
открываются со смещением, которое без прогона не вычислить".

ПОЧЕМУ ЭТО РЕШАЕТ СУДЬБУ ЦЕЛОГО КОРПУСА. Если карточка, посчитанная без
издержек, прошла ленту ТЕМ ЖЕ путём и отличается только бухгалтерией, её можно
поправить арифметикой. Если путь ДРУГОЙ - у неё другие корзины, другие глубины,
другие моменты входа, и поправить её нельзя ничем, кроме перепрогона. От этого
зависит, что делать со 167 тысячами молчащих карточек.

ЧТО НАЙДЕНО ЧТЕНИЕМ ИСТОЧНИКА, И ЧЕМ ЭТО ОТЛИЧАЕТСЯ ОТ ЗАМЕЧАНИЯ.
  * В линию безубыточного тейка входит НЕ своп, а КОМИССИЯ: take_profit.py:139
    прибавляет e.cost, а tick_core._basket_entries (:806) кладёт туда только
    ВХОДНУЮ КОМИССИЮ. Рядом стоит комментарий, объясняющий почему: советник
    читает своп открытой позиции как ноль (tool_take_profit.mqh:59).
  * У свопа остаются другие двери - ворота свободной маржи (tick_core:3732),
    денежное закрытие (:2360), гард просадки. НО У НАШЕГО КОРПУСА ОНИ ЗАКРЫТЫ:
    enable_free_margin_check по умолчанию False и кампания его не включает, а у
    всех пяти чемпионов пороги денежного закрытия и гарда равны нулю.
  * Значит вывод оператора может оказаться ВЕРНЫМ ПО СУЩЕСТВУ и НЕВЕРНЫМ ПО
    НАЗВАННОЙ ПРИЧИНЕ: путь меняет комиссия, а не своп. Это не спор о словах:
    флаги --enable-swap и --enable-commission независимы, и карточка могла
    нести один без другого.

ЧТО ДЕЛАЕТ ПРИБОР. Один и тот же конфиг на одном окне прогоняется ТРИЖДЫ:
  (а) без свопа и без комиссии,
  (б) только своп,
  (в) своп и комиссия.
Сравниваются не деньги, а СЛЕД: кортеж (сторона, глубина, время открытия, время
закрытия) каждой корзины. Совпал след - издержки были чистой бухгалтерией;
разошёлся - путь другой, и арифметическая поправка невозможна.

ПРЕДСКАЗАНИЕ ДО ПРОГОНА, записанное здесь: (а) и (б) дадут ОДИНАКОВЫЙ след и
разные деньги; (в) разойдётся с обоими уже на первых корзинах. Если (а) и (б)
разойдутся - значит у свопа есть дверь, которой я не нашёл, и её надо искать.

    python -X utf8 scripts/t356_cost_trajectory.py --symbol AUDCAD
    python -X utf8 scripts/t356_cost_trajectory.py --self-test
"""
from __future__ import annotations

import argparse
import io
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

WIN_FROM, WIN_TO = "2024-01-01", "2024-07-01"
DEPOSIT = 90000

ARMS = (
    ("без издержек", False, False),
    ("только своп", True, False),
    ("своп и комиссия", True, True),
)


def trace(payload: dict) -> list:
    """СЛЕД прогона: что открывалось и когда закрывалось, без единой денежной
    величины. Деньги тут запрещены намеренно - они различаются ВСЕГДА, и по ним
    вопрос про траекторию не решается."""
    out = []
    for c in payload.get("cycles") or []:
        out.append((int(c.get("direction") or 0),
                    int(c.get("levels") or 0),
                    str(c.get("open_time")),
                    str(c.get("close_time"))))
    return out


def first_divergence(a: list, b: list) -> tuple:
    """(индекс первого расхождения, запись a, запись b) или (None, None, None)."""
    for i in range(min(len(a), len(b))):
        if a[i] != b[i]:
            return i, a[i], b[i]
    if len(a) != len(b):
        i = min(len(a), len(b))
        return i, (a[i] if i < len(a) else None), (b[i] if i < len(b) else None)
    return None, None, None


def run_arm(symbol: str, swap: bool, comm: bool, date_from: str, date_to: str,
            profile: str = "robo") -> dict:
    import t351_partial_sweep as T
    from python_bridge.loadtest import supervisor_worker as SW
    cfg = T.base_config(symbol, profile)
    return SW.run_one_trial(
        cfg, symbol,
        datetime.fromisoformat(date_from), datetime.fromisoformat(date_to),
        reference_deposit=DEPOSIT, grace_period_days=21, direction="both",
        check_stop_out=True, account_leverage=500, stop_out_level_percent=50.0,
        truncate_at_stop_out=True, use_ledger_sweep=True,
        enable_swap=swap, enable_commission=comm,
        delay_min_ms=0, delay_max_ms=0, use_interleaved=True)


def render(rows: list) -> str:
    L = ["МЕНЯЮТ ЛИ ИЗДЕРЖКИ ТРАЕКТОРИЮ, А НЕ ТОЛЬКО СЧЁТ", "",
         "Один конфиг, одно окно, три мира издержек. Сравнивается СЛЕД - кортеж",
         "(сторона, глубина, время открытия, время закрытия) по каждой корзине.",
         "Денежных величин в сравнении нет: они различаются всегда и вопроса не решают.",
         ""]
    for name, n_cyc, npl, sec in rows:
        L.append("  %-18s корзин %5d   ликвидационный доход %12.2f   секунд %6.0f"
                 % (name, n_cyc, npl, sec))
    L.append("")
    return chr(10).join(L)


def compare_block(name_a: str, name_b: str, ta: list, tb: list) -> list:
    i, ra, rb = first_divergence(ta, tb)
    L = ["  %s ПРОТИВ %s: корзин %d и %d" % (name_a, name_b, len(ta), len(tb))]
    if i is None:
        L.append("      СЛЕД СОВПАЛ ПОЛНОСТЬЮ - путь один и тот же, разница только в счёте")
    else:
        L.append("      РАСХОЖДЕНИЕ с корзины N %d из %d (%.2f%% пути)"
                 % (i, min(len(ta), len(tb)), 100.0 * i / max(1, min(len(ta), len(tb)))))
        L.append("      %s: %s" % (name_a, ra))
        L.append("      %s: %s" % (name_b, rb))
    return L


def self_test() -> int:
    bad = []
    # 1. след НЕ содержит денег: подмена профита не меняет след
    p1 = {"cycles": [{"direction": 1, "levels": 3, "open_time": "a", "close_time": "b",
                      "profit": 1.0}]}
    p2 = {"cycles": [{"direction": 1, "levels": 3, "open_time": "a", "close_time": "b",
                      "profit": 999.0}]}
    if trace(p1) != trace(p2):
        bad.append("след зависит от денег - тогда он отвечает не на тот вопрос")
    # 2. след РАЗЛИЧАЕТ сдвиг времени закрытия хотя бы на строку
    p3 = {"cycles": [{"direction": 1, "levels": 3, "open_time": "a", "close_time": "c"}]}
    if trace(p1) == trace(p3):
        bad.append("след не видит сдвига времени закрытия - он слеп к тому, что ищем")
    # 3. поиск первого расхождения: индекс верный
    i, ra, rb = first_divergence([1, 2, 3], [1, 2, 9])
    if i != 2 or ra != 3 or rb != 9:
        bad.append("первое расхождение найдено неверно: %s %s %s" % (i, ra, rb))
    # 4. РАЗНАЯ ДЛИНА - это расхождение, а не совпадение префикса
    i2, _, _ = first_divergence([1, 2], [1, 2, 3])
    if i2 != 2:
        bad.append("более длинный след засчитан совпадающим - так пропускается "
                   "случай 'путь тот же, но корзин больше'")
    # 5. полное совпадение отдаёт None, а не ноль (ноль - это расхождение на первой)
    if first_divergence([1, 2], [1, 2])[0] is not None:
        bad.append("совпадение неотличимо от расхождения на первой корзине")
    if bad:
        print("САМОПРОВЕРКА t356_cost_trajectory: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t356_cost_trajectory: OK (след без денег, видит сдвиг времени, "
          "разная длина это расхождение, совпадение отличимо от расхождения на первой)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="AUDCAD")
    ap.add_argument("--from", dest="date_from", default=WIN_FROM)
    ap.add_argument("--to", dest="date_to", default=WIN_TO)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T356_cost_trajectory.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()

    import time
    traces, rows = {}, []
    for name, sw, cm in ARMS:
        t0 = time.time()
        print("[траектория] %s ..." % name, flush=True)
        pl = run_arm(a.symbol, sw, cm, a.date_from, a.date_to)
        tr = trace(pl)
        traces[name] = tr
        m = (pl.get("metrics") or {})
        rows.append((name, len(tr), float(m.get("net_profit_liquidation") or 0.0),
                     time.time() - t0))
        print("      корзин %d, секунд %.0f" % (len(tr), time.time() - t0), flush=True)

    L = [render(rows).rstrip("\n"), ""]
    names = [n for n, _s, _c in ARMS]
    L += compare_block(names[0], names[1], traces[names[0]], traces[names[1]])
    L.append("")
    L += compare_block(names[1], names[2], traces[names[1]], traces[names[2]])
    L.append("")
    L += compare_block(names[0], names[2], traces[names[0]], traces[names[2]])
    L += ["", "-" * 70,
          "ЧИТАТЬ ТАК. Совпавший след означает, что в ЭТОМ мире настроек издержки были",
          "чистой бухгалтерией и старую карточку можно поправить арифметикой.",
          "Разошедшийся след означает, что поправить нельзя ничем, кроме перепрогона:",
          "у прогонов разные корзины, а не разные числа у одних корзин.",
          "",
          "ГРАНИЦА: один символ, одно окно, один конфиг. Вывод про МЕХАНИЗМ (какая",
          "статья издержек двигает путь) переносится, вывод про РАЗМЕР расхождения -",
          "нет. У конфига с ненулевыми порогами денежного закрытия или с включёнными",
          "воротами свободной маржи дверей у свопа больше, и там след может разойтись",
          "и от него - у наших пяти чемпионов эти пороги нулевые, проверено по конфигу."]
    txt = chr(10).join(L) + chr(10)
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print(txt, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
