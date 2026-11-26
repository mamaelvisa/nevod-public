# -*- coding: utf-8 -*-
"""T-034: ЗАПАС ДО ОБРЫВА - критический множитель лота, БЕЗ бисекции.

ЗАЧЕМ. Т49 ставит вопрос так: чемпионы с запасом k=1.3 и k=6 сейчас
неразличимы для ворот приёмки, а это разные животные. Мерить предлагалось
бисекцией - масштабировать лот на k и гонять окно заново до стоп-аута,
"~5-7 прогонов на фолд".

ЗДЕСЬ ПРОГОНОВ НОЛЬ, и вот почему это законно. Стоп-аут - утверждение об
ОТНОШЕНИИ средств к марже, а при умножении всех лотов на k маржа и плавающая
растут ровно в k раз (обе линейны по лоту). Значит для уровня L (в процентах)

    100 * (D + k*E(t)) / (k*m(t)) <= L        <=>        D/k <= L*m(t)/100 - E(t)

где D - депозит, m(t) - суммарная маржа обеих сторон, E(t) - то, что висит
на счёте сверх депозита: плавающая открытых корзин плюс непокрытый убыток
закрытых. Прибыль закрытых корзин в E НЕ входит - правило копилки (CLAUDE.md,
2026-09-25): прибыль каждого TP уходит со счёта сразу, убыток остаётся, пока
его не покроют следующие TP (ledger.run_withdrawal; dw-06, rv-drivers-2 B1).
Отсюда критический множитель берётся в замкнутом виде:

    k* = D / max_t [ L*m(t)/100 - E(t) ]

то есть ОДНА уже посчитанная кривая отвечает на вопрос, ради которого
задумывались семь прогонов. Кривые лежат в карточке (`hourly_curves`), так
что вся популяция каталога считается разом.

ПОЧЕМУ ЭТО НИЖНЯЯ ГРАНИЦА, а не точное значение - и почему это ровно та
сторона, которая нужна. Линейность ломают ДВА зажима, и оба при k>1 играют
в пользу выживания:

  * кап лота (max_lot): при большом k лестница упирается в потолок, лоты
    перестают расти вместе с k, маржа растёт МЕДЛЕННЕЕ, чем в модели;
  * ворота свободной маржи: дорогое колено просто не откроется, корзина
    выйдет меньше модельной.

В обоих случаях настоящий k* БОЛЬШЕ расчётного. Т49 прямо просит трактовать
величину "как нижнюю границу запаса, не гарантию" - формула даёт именно её,
и ошибается в безопасную сторону.

ЧЕГО ЗДЕСЬ НЕТ, и это надо знать. Сетка ЧАСОВАЯ: в карточке лежит худшая
плавающая часа (`floating_min`) и маржа на закрытии часа (`margin_close`).
Внутричасовой пик маржи не виден, поэтому число - оценка по часам, а не по
тикам. Для сравнения чемпионов между собой этого довольно (все меряются
одной линейкой); для утверждения "этот конфиг переживёт k=3" - нет, там
нужен прогон, и он же служит проверкой формулы (--verify).

    python -X utf8 scripts/t034_margin_to_cliff.py --self-test
    python -X utf8 scripts/t034_margin_to_cliff.py --cards run_catalog/WF_XAUUSD_VC0_R2/fold0_IS --limit 20
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

#: Уровень стоп-аута счёта, %. Не объявляется здесь заново - берётся у движка,
#: иначе это вторая копия числа, от которой зависит весь ответ.
from python_bridge.engine.stop_out import MARGIN_SO_SO_DEFAULT  # noqa: E402

sys.path.insert(0, os.path.join(ROOT, "scripts"))
# T-119: список корзин достаётся ОДНИМ извлекателем. Здесь это не украшение -
# первый же прогон с выключенной копилкой уронил прибор на
# "TypeError: 'int' object is not iterable": у ЭТОГО test_run `cycles` лежит
# СЧЁТЧИКОМ. Шестая копия правила была бы ровно тем, из-за чего заводилась
# T-119.
from run_payload import cycle_list  # noqa: E402


def piggy_by_hour(cycles: list, hours: np.ndarray) -> np.ndarray:
    """What closed baskets leave ON THE ACCOUNT under the piggy-bank rule.

    dw-06 (rv-drivers-2 B1): the money rule of every test is the PIGGY BANK
    (CLAUDE.md, 2026-09-25): every TP's profit leaves at once, a loss stays
    until later TPs cover it - ledger.run_withdrawal, active_balance =
    min(deposit, active_balance + profit). So closed baskets can only ever
    pull equity BELOW the deposit; crediting their profit as cushion (the old
    realized_by_hour term) pushed k* UP - D=1000, m=100, L=50, floating -400
    and a +200 TP gave k* 4.00 instead of 2.22. The deficit does not depend on
    the deposit (ledger.py), so the ledger runs from 0 and scales with k like
    the floating does.

    A basket counts from the hour that BEGINS AFTER its close, not from the
    hour of the close: the hour's danger bottom (`floating_min`) may lie
    before the close inside that hour, and a result from the future would
    then move the cliff after the fact (the self-test caught exactly that on
    its first run with a profit closed at 02:00 saving the danger hour 01:00).
    Open baskets go nowhere here: their part already sits in the floating.
    """
    from types import SimpleNamespace
    from python_bridge.engine.ledger import run_withdrawal
    if len(hours) == 0:
        return np.zeros(0)
    closed = []
    for c in cycles:
        if not c.get("closed") or c.get("close_time") is None:
            continue
        try:
            ts = np.datetime64(str(c["close_time"])[:19]).astype("datetime64[s]").astype(np.int64)
        except Exception:      # noqa: BLE001 - у корзины может не быть времени
            continue
        closed.append(SimpleNamespace(close_time=int(ts), profit=float(c.get("profit") or 0.0)))
    closed.sort(key=lambda c: c.close_time)
    out = np.zeros(len(hours))
    for step in run_withdrawal(closed, 0.0):
        i = int(np.searchsorted(hours, step.close_time, side="left"))
        if i < len(hours):
            out[i:] = step.active_balance     # the balance after this close, until the next one
    return out


def ffill_floating(vals) -> np.ndarray:
    """Плавающая по часам с протяжкой пустых часов вперёд.

    ЧТО ЗНАЧИТ ПУСТО. `supervisor_worker._round2` пишет None там, где час
    вышел NaN, а NaN у `hourly_floating_extremes` означает ЧАС БЕЗ ТИКОВ
    (рынок закрыт, данных нет) - НЕ "позиции не было". Проверено прямым
    счётом на карточке fold0: из 4418 пустых часов у long-стороны 3217
    имеют НЕнулевую маржу, то есть позиция в этот час открыта.

    Отсюда и правило. В час без тиков цена не двигалась, значит плавающая
    осталась прежней - её надо ПРОТЯНУТЬ. Подстановка нуля утверждала бы,
    что в этот час просадки не было, и завышала бы запас до обрыва: ошибка
    в приятную сторону, ровно та, которой здесь быть не должно. Маржа
    протянута уже писателем (searchsorted по margin_curve), так что обе
    величины после этого живут на одной сетке.

    До первого тика позиции нет - там ноль, а не протяжка.
    """
    a = np.asarray(vals, dtype=float)
    if len(a) == 0:
        return a
    known = ~np.isnan(a)
    if not known.any():
        return np.zeros(len(a))
    idx = np.where(known, np.arange(len(a)), 0)
    idx = np.maximum.accumulate(idx)
    out = a[idx]
    out[:int(np.argmax(known))] = 0.0
    return out


def k_critical(card: dict, level_pct: float = MARGIN_SO_SO_DEFAULT) -> dict:
    """Критический множитель лота для одной карточки.

    Возвращает k*, а также час и величины, на которых он достигнут - без
    них число нечем проверить, а непроверяемое число здесь не нужно.
    """
    tr = (card.get("test_runs") or [{}])[0]
    hc = tr.get("hourly_curves") or {}
    dep = float(tr.get("deposit") or 0.0)
    if dep <= 0:
        return {"k": None, "why": "нет депозита в карточке"}

    # ВЫВОД ПРИБЫЛИ ЛОМАЕТ СЧЁТ СРЕДСТВ, И ЛОМАЕТ В ОПАСНУЮ СТОРОНУ.
    #
    # Формула считает, что вся реализованная прибыль осталась на счёте. У
    # карточек с «копилкой» (ledger_sweep) она уходит в безопасность, и счёт
    # беднее модели на всю выведенную сумму. Найдено оракулом, а не
    # рассуждением: EURUSD_KOPILKA_2022_2026/..._12c4693b - движок пишет
    # stopped_out=True, а формула давала k* = 3.715, потому что дарила счёту
    # 11568.37 уже выведенных долларов при остатке 92.22.
    #
    # Отказ, а не поправка: чтобы считать честно, нужен РЯД выводов по
    # времени, а в карточке лежит только итог. Правдоподобное оптимистичное
    # число здесь хуже пустоты - оно выглядит как измерение.
    # (dw-06: формула теперь сама считает копилку, но ledger_sweep - это
    # КОНФИСКАЦИЯ, где убыток не покрывается никогда, T-443: движок такой
    # карточки беднее копилки, и отказ остаётся законным.)
    # КЛЮЧ - ТОЛЬКО ФЛАГ. Первая редакция добавляла сюда
    # `withdrawn_profit > 0`, и это отвергало ВСЁ подряд: карточка держит
    # `withdrawn_profit` и `active_balance` как ПАРАЛЛЕЛЬНЫЕ колонки «что было
    # бы, если прибыль выводить», и заполняет их независимо от режима.
    # Проверено на прогоне с выключенной копилкой (043d499a, 21.08):
    # ledger_sweep=False, а withdrawn_profit=1767.78 равен всей прибыли и
    # active_balance равен депозиту. Условие по этой колонке отказывало бы
    # даже той карточке, которую специально посчитали для сверки.
    if tr.get("ledger_sweep"):
        return {"k": None,
                "why": "прибыль выводилась (ledger_sweep) - средства на счёте "
                       "не равны депозиту плюс реализованное, а ряда выводов "
                       "в карточке нет"}

    grids = []
    for side in ("long", "short"):
        s = hc.get(side) or {}
        h = s.get("hour_epoch")
        if h:
            grids.append(np.asarray(h, dtype=np.int64))
    if not grids:
        return {"k": None, "why": "нет часовых кривых"}
    hours = np.unique(np.concatenate(grids))

    margin = np.zeros(len(hours))
    floating = np.zeros(len(hours))
    for side in ("long", "short"):
        s = hc.get(side) or {}
        h = s.get("hour_epoch")
        if not h:
            continue
        ht = np.asarray(h, dtype=np.int64)
        idx = np.searchsorted(hours, ht)
        m = np.nan_to_num(np.asarray(s.get("margin_close") or [], dtype=float))
        f = ffill_floating(s.get("floating_min") or [])
        if len(m) == len(ht):
            margin[idx] += m
        # ХУДШАЯ плавающая часа, а не закрытие: обрыв случается на дне,
        # а не в конце часа. Это единственное место, где часовая сетка
        # сознательно берётся с запасом в сторону опасности.
        if len(f) == len(ht):
            floating[idx] += f

    # СПИСКА НЕТ - ОТКАЗ, А НЕ НОЛЬ. Без корзин непокрытый убыток закрытых
    # корзин неизвестен, и подстановка нуля дала бы правдоподобное число,
    # скрывающее этот убыток - то есть ЗАВЫШЕННЫЙ запас (dw-06: под копилкой
    # закрытые корзины могут только приблизить обрыв).
    if not isinstance(tr.get("cycles"), list):
        return {"k": None,
                "why": "в прогоне нет СПИСКА корзин (лежит счётчик) - "
                       "убыток закрытых корзин не восстановить"}
    # piggy bank, not the accumulating account (dw-06, rv-drivers-2 B1)
    E = piggy_by_hour(cycle_list(tr), hours) + floating
    need = level_pct * margin / 100.0 - E        # сколько депозита не хватает
    live = margin > 0                            # без открытой позиции обрыва нет
    if not live.any() or not (need[live] > 0).any():
        return {"k": None, "why": "маржа ни разу не связывала - обрыва нет",
                "hours": int(len(hours))}
    need = np.where(live, need, -np.inf)
    i = int(np.argmax(need))
    return {"k": dep / float(need[i]),
            "hour_epoch": int(hours[i]),
            "margin": float(margin[i]),
            "equity_gain": float(E[i]),
            "deposit": dep,
            "hours": int(len(hours))}


def self_test() -> int:
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print("  " + ("OK  " if cond else "СБОЙ") + " " + name
              + ("  - " + detail if detail else ""))

    # Ровно один час под нагрузкой, ничего не реализовано, плавающая ноль.
    # Тогда условие обрыва: 100*D/(k*m) = L, то есть k* = 100*D/(L*m).
    # D = 1000, m = 100, L = 50  ->  k* = 100*1000/(50*100) = 20.
    card = {"test_runs": [{"deposit": 1000.0, "cycles": [],
                           "hourly_curves": {"long": {
                               "hour_epoch": [0, 3600],
                               "margin_close": [0.0, 100.0],
                               "floating_min": [0.0, 0.0]}}}]}
    r = k_critical(card, level_pct=50.0)
    check("голая маржа: k* = 100*D/(L*m)", abs(r["k"] - 20.0) < 1e-9,
          "%.4f против 20" % r["k"])

    # Та же маржа, но в этот час висит минус 400. Теперь
    # D/k <= L*m/100 - E = 50 - (-400) = 450, значит k* = 1000/450.
    card["test_runs"][0]["hourly_curves"]["long"]["floating_min"] = [0.0, -400.0]
    r = k_critical(card, level_pct=50.0)
    check("плавающий минус приближает обрыв",
          abs(r["k"] - 1000.0 / 450.0) < 1e-9,
          "%.4f против %.4f" % (r["k"], 1000.0 / 450.0))

    # КОПИЛКА: прибыль TP ушла со счёта и обрыв НЕ отодвигает (dw-06, B1;
    # прежняя редакция требовала обратного - k* 4.00 вместо 2.22).
    card["test_runs"][0]["cycles"] = [
        {"closed": True, "close_time": "1970-01-01T00:00:10", "profit": 200.0}]
    r2 = k_critical(card, level_pct=50.0)
    check("прибыль TP ушла в копилку - обрыв не отодвинут",
          abs(r2["k"] - r["k"]) < 1e-9, "%.4f против %.4f" % (r2["k"], r["k"]))

    # А убыток остаётся на счёте и ПРИБЛИЖАЕТ обрыв: 50 - (-400 - 100) = 550.
    card["test_runs"][0]["cycles"] = [
        {"closed": True, "close_time": "1970-01-01T00:00:10", "profit": -100.0}]
    r4 = k_critical(card, level_pct=50.0)
    check("непокрытый убыток приближает обрыв",
          abs(r4["k"] - 1000.0 / 550.0) < 1e-9,
          "%.4f против %.4f" % (r4["k"], 1000.0 / 550.0))

    # Корзина, закрывшаяся ПОСЛЕ опасного часа, не имеет права на него
    # влиять: это был бы результат из будущего.
    card["test_runs"][0]["cycles"] = [
        {"closed": True, "close_time": "1970-01-01T02:00:00", "profit": -100.0}]
    r3 = k_critical(card, level_pct=50.0)
    check("результат из будущего не влияет", abs(r3["k"] - r["k"]) < 1e-9,
          "%.4f против %.4f" % (r3["k"], r["k"]))

    # ПУСТОЙ ЧАС - ЭТО ЧАС БЕЗ ТИКОВ, а не час без позиции: плавающая
    # тянется вперёд, а не обнуляется.
    ff = ffill_floating([None, -100.0, None, None, -50.0])
    check("пустые часы протянуты, а не обнулены",
          list(ff) == [0.0, -100.0, -100.0, -100.0, -50.0], str(list(ff)))
    check("до первого тика ноль", ffill_floating([None, None])[0] == 0.0)

    # КАРТОЧКА С ВЫВОДОМ ПРИБЫЛИ ОБЯЗАНА ПОЛУЧИТЬ ОТКАЗ, А НЕ ЧИСЛО.
    # Проверка родилась из живого расхождения с оракулом движка, см.
    # комментарий в k_critical.
    swept = {"test_runs": [{"deposit": 1000.0, "cycles": [],
                            "ledger_sweep": True, "withdrawn_profit": 11568.37,
                            "hourly_curves": {"long": {
                                "hour_epoch": [0, 3600],
                                "margin_close": [0.0, 100.0],
                                "floating_min": [0.0, 0.0]}}}]}
    r = k_critical(swept, level_pct=50.0)
    check("вывод прибыли даёт ОТКАЗ, а не оптимистичное число",
          r["k"] is None and "ledger_sweep" in r["why"], str(r)[:90])

    # Без открытой позиции обрыва не бывает ни при каком k.
    flat = {"test_runs": [{"deposit": 1000.0, "cycles": [],
                           "hourly_curves": {"long": {
                               "hour_epoch": [0, 3600],
                               "margin_close": [0.0, 0.0],
                               "floating_min": [0.0, 0.0]}}}]}
    check("без маржи обрыва нет", k_critical(flat)["k"] is None)

    print("\n" + ("САМОПРОВЕРКА ПРОЙДЕНА" if ok else "САМОПРОВЕРКА ПРОВАЛЕНА"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cards", default=None, help="каталог с карточками")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--level", type=float, default=MARGIN_SO_SO_DEFAULT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test or not a.cards:
        return self_test()

    rows = []
    files = sorted(cardfile.card_paths(a.cards))
    for p in files:
        bn = os.path.basename(p)
        if bn.startswith("_") or bn == "manifest.json":
            continue
        try:
            r = k_critical(cardfile.read_json(p), a.level)
        except Exception as e:      # noqa: BLE001
            r = {"k": None, "why": "%s: %s" % (type(e).__name__, e)}
        r["file"] = bn
        rows.append(r)
        if len(rows) >= a.limit:
            break

    live = [r for r in rows if r.get("k")]
    print("карточек прочитано: %d, из них с обрывом при каком-то k: %d"
          % (len(rows), len(live)))
    if not live:
        print("маржа не связывала ни в одной - при таком депозите обрыва нет")
        return 0
    live.sort(key=lambda r: r["k"])
    ks = np.array([r["k"] for r in live])
    print("k* : минимум %.2f, медиана %.2f, максимум %.2f"
          % (ks.min(), float(np.median(ks)), ks.max()))
    print("\nсамые близкие к обрыву:")
    for r in live[:8]:
        print("  %-46s k* = %7.2f  (маржа %.0f, на счёте сверх депозита %.0f)"
              % (r["file"][:46], r["k"], r["margin"], r["equity_gain"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
