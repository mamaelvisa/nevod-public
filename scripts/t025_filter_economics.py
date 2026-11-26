# -*- coding: utf-8 -*-
"""T-025, вторая половина: СКОЛЬКО СТОИТ фильтр рождения висяка.

ЗАЧЕМ. 16.08 разделимость перестала быть под вопросом: на починенном приборе
(T-095) семейство adverse разделяет у XAUUSD, GBPJPY и EURCAD, а atr_pips - у
GBPUSD. Но в самой задаче записано, и это половина результата: разделимость НЕ
равна фильтру. При базовой доле в доли процента ложные срабатывания способны
съесть доход раньше, чем фильтр спасёт от висяка. До сих пор эту арифметику
никто не считал - её и считает этот скрипт.

ЧТО ИМЕННО СЧИТАЕТСЯ. Фильтр запрещает ОТКРЫВАТЬ корзину, если признак в момент
её рождения по одну сторону порога. Значит корзина не состоится, и её вклад в
P&L исчезает целиком:

    ценность фильтра = -(сумма profit заблокированных корзин)

Формулировка нарочно такая: она не делит корзины на "пойманные висяки" и
"ложные срабатывания" и потому не даёт спрятать вторые за первыми. Заблокировал
прибыльную - заплатил её прибыль; заблокировал висяк - забрал его убыток себе в
плюс. Итог один и тот же по знаку и величине.

ПЕРЕСТАНОВОЧНЫЙ НУЛЬ ОБЯЗАТЕЛЕН, и это главное отличие от наивного замера.
Перебор порога с выбором ЛУЧШЕГО - это максимум по многим попыткам, и на чистом
шуме он положителен всегда: случайное блуждание имеет максимум выше нуля.
Поэтому та же дисциплина, что в hang_birth: тасуем profit относительно признака,
повторяем весь перебор и берём 95-й процентиль лучшего значения. Фильтр
считается окупившимся, только если он ПРЕВЫШАЕТ этот нуль.

ПОТОЛОК ИДЕАЛЬНОГО ПРЕДВИДЕНИЯ печатается рядом: сколько дал бы фильтр, знающий
заранее, какая корзина повиснет. Это верхняя граница всего направления, и если
она мала - спорить о признаках уже незачем.

ОГОВОРКА, БЕЗ КОТОРОЙ ЧИСЛО СОВРЁТ. Корзины сетки не независимы: не открыв одну,
бот изменит и последующие - уровни, лестницу, момент входа. Здесь считается
эффект ПЕРВОГО ПОРЯДКА, то есть верхняя оценка изолированного вклада, ровно как
в прежних замерах "при идеальном предвидении". Настоящий ответ дал бы только
прогон с включённым фильтром.

    python -X utf8 scripts/t025_filter_economics.py --self-test
    python -X utf8 scripts/t025_filter_economics.py --cards run_catalog/T80_DEPTH_V2_VC0
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import hang_birth as HB                                          # noqa: E402

N_PERMUTATIONS = 400
CAP_FRAC = 0.05        # "фильтр, а не отказ от торговли": не более 5% входов
DEFAULT_CARDS = os.path.join("run_catalog", "T80_DEPTH_V2_VC0")


def load(cards_dir: str):
    """(symbol -> {признак: массив, 'y': метка висяка, 'profit': деньги}).

    Повторяет обход hang_birth.build_table, но тащит ещё и profit - без него
    экономику не посчитать. Признаки берутся ЕГО функциями, чтобы починенная
    ось H1 (T-095) была ровно та же и второй раз не разошлась.
    """
    per = collections.defaultdict(lambda: collections.defaultdict(list))
    diag = collections.Counter()
    for p in cardfile.card_paths(os.path.join(ROOT, cards_dir)) + cardfile.card_paths(os.path.join(ROOT, cards_dir, "*")):
        if os.path.basename(p).startswith("_"):
            continue
        try:
            doc = cardfile.read_json(p)
        except (OSError, ValueError):
            diag["нечитаемых"] += 1
            continue
        cfg = doc.get("config") or {}
        symbol = doc.get("symbol")
        for tr in doc.get("test_runs") or []:
            if tr.get("engine") == "mt5":
                continue
            cyc, period = tr.get("cycles") or [], tr.get("period")
            if not cyc or not period:
                continue
            opp_cnt, opp_since = HB.opposite_state(cyc)
            opens = np.array([np.datetime64(str(c["open_time"])[:19]) for c in cyc])
            try:
                feats = HB.h1_features(symbol, period, opens)
            except Exception as exc:                             # noqa: BLE001
                diag[f"без H1: {type(exc).__name__}"] += 1
                break
            caps = {1: cfg.get("max_open_orders_base_buy"),
                    -1: cfg.get("max_open_orders_base_sell")}
            y, profit = [], []
            for c in cyc:
                cap = caps.get(int(c.get("direction") or 0))
                lv = int(c.get("levels") or 0)
                y.append(1 if (cap and lv >= int(cap)) else 0)
                profit.append(float(c.get("profit") or 0.0))
            d = per[symbol]
            d["y"].append(np.array(y, dtype=np.int8))
            d["profit"].append(np.array(profit, dtype=np.float64))
            dirs = np.array([int(c.get("direction") or 0) for c in cyc],
                            dtype=np.float64)
            for k, v in feats.items():
                v = np.asarray(v, dtype=np.float64)
                d[k].append(v)
                if k.startswith("move_"):
                    d[k.replace("move_", "adverse_")].append(v * (-dirs))
            d["hour"].append(opens.astype("datetime64[h]").astype(np.int64) % 24)
            d["dow"].append(((opens.astype("datetime64[D]").astype(np.int64)
                              + 4) % 7).astype(np.float64))
            d["opp_open"].append(opp_cnt)
            d["opp_since_h"].append(opp_since)
            # ДЕНЬ ОТКРЫТИЯ - не признак, а средство судить о НЕЗАВИСИМОСТИ.
            # Каталог может оказаться набором конфигов на ОДНОМ окне, и тогда
            # одно календарное событие входит в выборку столько раз, сколько
            # карточек. Перестановочный нуль тасует корзины по одной и такую
            # склейку разрушает, то есть занижает себя. Проверяется по этому
            # полю: во сколько разных дней укладывается заблокированное.
            d["_day"].append(opens.astype("datetime64[D]").astype(np.int64))
            diag["карточек"] += 1
            break
    return ({s: {k: np.concatenate(v) for k, v in d.items()}
             for s, d in per.items()}, diag)


def sweep(x: np.ndarray, profit: np.ndarray, order: np.ndarray | None = None,
          max_frac: float | None = None):
    """Лучший порог по признаку x и ценность фильтра при нём.

    Считается разом для ВСЕХ порогов: сортируем по признаку, и накопленная
    сумма profit с каждого конца сразу даёт ценность блокировки "верхних k" и
    "нижних k" при любом k. Возвращает (лучшая ценность, доля блокированных,
    сторона).

    `order` можно передать готовым: в перестановочном нуле признак не меняется,
    меняется только profit, и пересортировывать полмиллиона строк по 400 раз
    незачем - сортировка там вся стоимость, накопленная сумма почти бесплатна.
    """
    if order is None:
        order = np.argsort(x, kind="stable")
    pr = profit[order]
    n = len(pr)
    if n == 0:
        return 0.0, 0.0, "-"
    # блокируем ВЕРХНИЕ k: ценность = -сумма их profit
    top = -np.cumsum(pr[::-1])
    # блокируем НИЖНИЕ k
    bot = -np.cumsum(pr)
    # ОГРАНИЧЕНИЕ НА ДОЛЮ. Без него максимум почти всегда достигается
    # блокировкой десятков процентов корзин - а это уже не фильтр, а отказ от
    # торговли, и сравнивать его с "предохранителем против висяка" нельзя.
    if max_frac is not None:
        lim = max(1, int(n * max_frac))
        top, bot = top[:lim], bot[:lim]
    # CUT ONLY AT GROUP BOUNDARIES. Inside a group of equal x the stable order is card/time order, so a cut
    # in the middle of a group silently means "the k earliest rows of the lowest group" - a time filter,
    # not a feature filter - and the day-block null (which destroys the time order) never reproduces it
    # (rv-drivers-2 A6, 30.09.2026: an independent 3-level feature read value 8340 against a null of 1273).
    xs = x[order]
    edge = xs[:-1] != xs[1:]
    ok_bot = np.r_[edge, True]                # bot[k-1] blocks the k lowest rows: legal if xs[k-1] != xs[k]
    ok_top = np.r_[edge[::-1], True]          # top[k-1] blocks the k highest rows: legal if xs[n-k-1] != xs[n-k]
    if max_frac is not None:
        ok_bot, ok_top = ok_bot[:lim], ok_top[:lim]
    top = np.where(ok_top, top, -np.inf)
    bot = np.where(ok_bot, bot, -np.inf)
    i_top, i_bot = int(np.argmax(top)), int(np.argmax(bot))
    if not np.isfinite(top[i_top]) and not np.isfinite(bot[i_bot]):
        return 0.0, 0.0, "-"                  # the feature has no legal cut inside the cap: block nothing
    if top[i_top] >= bot[i_bot]:
        return float(top[i_top]), (i_top + 1) / n, "выше порога"
    return float(bot[i_bot]), (i_bot + 1) / n, "ниже порога"


def null_95(x: np.ndarray, profit: np.ndarray, k: int, rng,
            max_frac: float | None = None,
            day: np.ndarray | None = None) -> float:
    """95-й процентиль ЛУЧШЕЙ ценности, когда связи нет.

    Тасуется profit, признак остаётся на месте: так сохраняются и его
    распределение, и сама процедура выбора лучшего порога - а именно она и
    создаёт положительный результат из ничего.

    ТАСОВАТЬ НАДО ДНИ, А НЕ КОРЗИНЫ, если день передан, и это не тонкость.
    Замерено 16.08: у «прибыльных» фильтров вся ценность сидит в одном-трёх
    календарных днях (GBPUSD: 781 заблокированная корзина укладывается в 5
    дней, 72.4% ценности даёт ОДИН; XAUUSD: 59.4% в одном дне). Корзины внутри
    дня - не независимые наблюдения, а один и тот же обвал, к тому же
    повторённый столькими карточками, сколько конфигов в каталоге. Тасовка по
    одной корзине эту склейку разрушает, нуль выходит заниженным, и любой
    коррелированный со временем признак объявляется окупившимся.
    Блочная тасовка сохраняет внутридневную структуру и рвёт связь день <->
    признак ровно на том уровне, на котором наблюдения независимы.
    """
    order = np.argsort(x, kind="stable")
    best = np.empty(k, dtype=np.float64)
    if day is None:
        pr = profit.copy()
        for i in range(k):
            rng.shuffle(pr)
            best[i] = sweep(x, pr, order, max_frac)[0]
        return float(np.percentile(best, 95))

    by_day = np.argsort(day, kind="stable")          # позиции, сгруппированные по дню
    bounds = np.flatnonzero(np.diff(day[by_day])) + 1
    blocks = np.split(by_day, bounds)                # индексы каждого дня
    vals = [profit[b] for b in blocks]
    pr = np.empty_like(profit)
    idx_all = np.concatenate(blocks)
    for i in range(k):
        perm = rng.permutation(len(vals))
        pr[idx_all] = np.concatenate([vals[j] for j in perm])
        best[i] = sweep(x, pr, order, max_frac)[0]
    return float(np.percentile(best, 95))


def day_concentration(x, profit, day, val, frac, side):
    """(в скольких РАЗНЫХ днях лежит заблокированное, доля ценности худшего дня).

    Фильтр, у которого больше половины ценности приходит из одного дня, - это
    одно наблюдение, а не закономерность, сколько бы корзин в него ни попало.
    """
    if day is None or not val:
        return 0, 0.0
    n = len(profit)
    order = np.argsort(x, kind="stable")
    k = max(1, int(round(frac * n)))
    idx = order[-k:] if side == "выше порога" else order[:k]
    days = day[idx]
    uniq = np.unique(days)
    by = {int(u): -float(profit[idx][days == u].sum()) for u in uniq}
    top = max(by.values()) if by else 0.0
    return len(uniq), (top / val if val else 0.0)


def judge(sym: str, d: dict, k: int = N_PERMUTATIONS) -> dict:
    y, profit = d["y"], d["profit"]
    n, n1 = len(y), int(y.sum())
    total = float(profit.sum())
    hang_loss = float(profit[y == 1].sum())
    res = {"symbol": sym, "n": n, "n_hang": n1, "total_profit": total,
           "hang_profit": hang_loss, "ceiling": -hang_loss, "rows": []}
    rng = np.random.default_rng(2508)
    for name in HB.FEATURES:
        x = d.get(name)
        if x is None or len(np.unique(x)) < 3:
            continue
        day = d.get("_day")
        val, frac, side = sweep(x, profit)
        nul = null_95(x, profit, k, rng, day=day)
        # ТО ЖЕ, НО ПРИ ОГРАНИЧЕНИИ. Свободный максимум почти всегда достигается
        # блокировкой десятков процентов корзин, и это уже не предохранитель, а
        # другая стратегия. Вопрос, на который отвечает задача, звучит иначе:
        # окупается ли фильтр, который трогает МАЛУЮ часть входов.
        v5, f5, s5 = sweep(x, profit, max_frac=CAP_FRAC)
        n5 = null_95(x, profit, k, rng, max_frac=CAP_FRAC, day=day)
        # КОНЦЕНТРАЦИЯ ПО ДНЯМ - печатается ВСЕГДА, а не по просьбе.
        # Именно она 16.08 опровергла первую редакцию вывода: "прибыльный
        # фильтр" оказывался одним-тремя календарными днями, и об этом
        # приходилось догадываться отдельной пробой. О чём надо помнить -
        # то и забывают, поэтому колонка стоит в отчёте.
        ndays, top1 = day_concentration(x, profit, day, v5, f5, s5)
        res["rows"].append({"feature": name, "value": val, "null95": nul,
                            "excess": val - nul, "blocked": frac, "side": side,
                            "value5": v5, "null5": n5, "excess5": v5 - n5,
                            "blocked5": f5, "side5": s5,
                            "days": ndays, "top_day_share": top1})
    res["rows"].sort(key=lambda r: -r["excess5"])
    return res


def render(results: list) -> str:
    out = []
    A = out.append
    A("T-025: ЭКОНОМИКА ФИЛЬТРА РОЖДЕНИЯ ВИСЯКА")
    A("=" * 78)
    A("Ценность фильтра = -(сумма profit заблокированных корзин): не открыли -")
    A("вклад корзины исчез целиком, с прибылью или с убытком. Порог перебирается")
    A("весь, берётся лучший, поэтому рядом стоит ПЕРЕСТАНОВОЧНЫЙ НУЛЬ: на шуме")
    A("лучший порог тоже положителен, а на убыточной в сумме выборке любой")
    A("отказ от части входов положителен тем более. Окупился только тот фильтр,")
    A(f"который нуль ПРЕВЫШАЕТ. Колонка с {100 * CAP_FRAC:.0f}% - тот же расчёт при")
    A("ограничении: фильтру разрешено трогать малую долю входов, иначе это не")
    A("предохранитель, а другая стратегия.")
    A("")
    for r in results:
        A("-" * 78)
        A(f"{r['symbol']}: корзин {r['n']:,}, висяков {r['n_hang']} "
          f"({100.0 * r['n_hang'] / max(1, r['n']):.4f}%)")
        A(f"    сумма по всем корзинам {r['total_profit']:>14,.0f}")
        A(f"    из них висяки          {r['hang_profit']:>14,.0f}")
        A(f"    ПОТОЛОК идеального предвидения {r['ceiling']:,.0f} - он превратил бы "
          f"{r['total_profit']:,.0f} в {r['total_profit'] + r['ceiling']:,.0f}")
        A("")
        A(f"    {'признак':<18}{'превыш. при ' + format(100 * CAP_FRAC, '.0f') + '%':>16}"
          f"{'блок':>7}{'дней':>7}{'худший день':>13}  вердикт")
        for w in r["rows"]:
            v = "ОКУПАЕТСЯ" if w["excess5"] > 0 else "не окупается"
            if w["excess5"] > 0 and w["top_day_share"] >= 0.5:
                v = "ОДИН ДЕНЬ, не механизм"
            A(f"    {w['feature']:<18}{w['excess5']:>16,.0f}"
              f"{100 * w['blocked5']:>6.1f}%{w['days']:>7}"
              f"{100 * w['top_day_share']:>12.0f}%  {v}")
        A("")
    A("-" * 78)
    A("ОГОВОРКА. Корзины сетки не независимы: не открыв одну, бот изменит и")
    A("последующие. Это эффект ПЕРВОГО ПОРЯДКА, верхняя оценка изолированного")
    A("вклада. Настоящий ответ дал бы только прогон с включённым фильтром.")
    return "\n".join(out)


def self_test() -> int:
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print(f"  {'OK ' if cond else 'СБОЙ'} {name}{'  - ' + detail if detail else ''}")

    rng = np.random.default_rng(1)
    n = 20000
    profit = rng.normal(10, 5, n)
    x = rng.normal(0, 1, n)
    # 200 "висяков" с большим убытком, все при ВЫСОКОМ x
    idx = np.argsort(x)[-200:]
    profit[idx] = -500.0

    val, frac, side = sweep(x, profit)
    check("идеальный признак окупается", val > 90000, f"{val:,.0f}")
    check("и блокирует малую долю", frac < 0.03, f"{100 * frac:.2f}%")
    check("сторона названа верно", side == "выше порога", side)

    nul = null_95(x, profit, 200, np.random.default_rng(2))
    check("нуль НЕ выродился в ноль", nul > 0, f"{nul:,.0f}")
    check("настоящий сигнал пробивает нуль", val > nul, f"{val:,.0f} против {nul:,.0f}")

    # ШУМ: проверяется КАЛИБРОВКА нуля, а не один случай. Одиночное сравнение
    # "шум не превысил 95-й процентиль" обязано проваливаться примерно в 5%
    # запусков ПО ПОСТРОЕНИЮ - первая редакция этой самопроверки в них и
    # попала (1730 против 1404) и объявила прибор сломанным. Правильное
    # утверждение: из многих независимых шумовых признаков нуль превышает
    # МЕНЬШИНСТВО, около одного из двадцати.
    exceed = 0
    trials = 20
    for t in range(trials):
        xs = np.random.default_rng(100 + t).normal(0, 1, n)
        if sweep(xs, profit)[0] > null_95(xs, profit, 150,
                                          np.random.default_rng(200 + t)):
            exceed += 1
    check("нуль откалиброван: шум пробивает его редко",
          exceed <= 5, f"{exceed} из {trials} (ожидание около 1)")
    check("потолок равен убытку висяков", abs(-profit[idx].sum() - 100000) < 1,
          f"{-profit[idx].sum():,.0f}")

    # РАДИ ЧЕГО ЗАВЕДЁН БЛОЧНЫЙ НУЛЬ. Обвал, сидящий в ОДНОМ дне, - не
    # закономерность, а одно наблюдение, сколько бы корзин в него ни попало.
    # Поштучная тасовка размазывает его и объявляет фильтр окупившимся;
    # тасовка ДНЕЙ переносит день целиком и такого вывода не даёт.
    m = 30000
    day = np.repeat(np.arange(300), m // 300)          # 300 дней
    pd_ = np.full(m, 5.0)
    # День берётся КРАЙНИЙ, а не средний: порог односторонний (верхний или
    # нижний срез), и опасная зона в середине диапазона ему недостижима в
    # принципе. Первая редакция теста посадила обвал в день 137 из 300 и
    # получила ценность -5 - прибор был прав, неверен был вопрос.
    bad = day == 299                                   # весь убыток в одном дне
    pd_[bad] = -400.0
    xd = day.astype(np.float64) + rng.normal(0, 0.01, m)   # признак = день
    v = sweep(xd, pd_, max_frac=CAP_FRAC)[0]
    n_flat = null_95(xd, pd_, 200, np.random.default_rng(7), max_frac=CAP_FRAC)
    n_block = null_95(xd, pd_, 200, np.random.default_rng(7), max_frac=CAP_FRAC,
                      day=day)
    check("однодневный обвал ПРОБИВАЕТ поштучный нуль", v > 10 * n_flat,
          f"{v:,.0f} против {n_flat:,.0f}")
    # Утверждать "и НЕ пробивает блочный" НЕЛЬЗЯ: при 300 днях и допуске 5%
    # один плохой день попадает в срез ровно в 5% случаев, то есть проверка
    # снова села бы на границу и падала бы каждый двадцатый запуск - та же
    # ошибка, что и с калибровкой выше. Проверяется то, ради чего блочный нуль
    # заведён: он поднимает планку на порядки, и однодневный обвал перестаёт
    # выглядеть явным сигналом.
    check("блочный нуль поднимает планку на порядки", n_block > 20 * n_flat,
          f"{n_block:,.0f} против {n_flat:,.0f}")
    check("и однодневный обвал перестаёт быть явным сигналом", v < 2 * n_block,
          f"{v:,.0f} против {n_block:,.0f}")

    print("\n" + ("САМОПРОВЕРКА ПРОЙДЕНА" if ok else "САМОПРОВЕРКА ПРОВАЛЕНА"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cards", default=DEFAULT_CARDS)
    ap.add_argument("--permutations", type=int, default=N_PERMUTATIONS)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()

    table, diag = load(a.cards)
    print(f"диагностика чтения: {dict(diag)}", flush=True)
    results = [judge(s, d, a.permutations) for s, d in sorted(table.items())]
    print(render(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
