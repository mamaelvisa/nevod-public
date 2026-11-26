# -*- coding: utf-8 -*-
"""T-358: диагноз EURGBP - глубина убыточна, и почему именно у неё.

ЗАКАЗ ОПЕРАТОРА 19.09. Перепись глубины показала у чемпиона EURGBP картину,
которой нет ни у одной другой ноги: корзины глубже ДВУХ колен несут 95.5%
экспозиции и ОТРИЦАТЕЛЬНЫЙ вклад в доход. Доход на единицу пола у ноги 0.723 -
худший в пуле втрое. Кампания частичного выхода дала 0 выигрышей из 36 рук.
Это не "рычаг не помог", а диагноз ноги.

ПРЕДСКАЗАНИЕ, ЗАПИСАННОЕ В ЗАДАЧЕ ДО СЧЁТА: дело в отношении ШАГА СЕТКИ к
РАЗМАХУ ленты - EURGBP самая тихая пара пула, и при одинаковом шаге её
лестница углубляется там, где у волатильной пары корзина ещё не открылась бы.
И второе: убыточность глубины сосредоточена на ОДНОЙ стороне, и это сторона,
платящая перенос.

ЧТО СЧИТАЕТСЯ, всё по уже посчитанным карточкам и кэшу ленты:
  * ВКЛАД ГЛУБИНЫ ПО СТОРОНАМ: сумма profit корзин с глубиной >= k, отдельно
    buy и sell, и доля этого вклада в итоге ноги;
  * СТАВКА ПЕРЕНОСА из tick_cache/<SYM>/spec.json (swap_long, swap_short):
    сходится ли сторона-виновница со стороной, платящей перенос. Проект уже
    намерил, что на 5 ногах из 5 сторона с худшей ставкой была худшей;
  * ШАГ В ЕДИНИЦАХ РАЗМАХА: медианный дневной размах ленты в пипсах против
    базового шага сетки. Это ТА ЖЕ нормировка, которую заводит T-386, и
    здесь она проверяется на пяти ногах разом.

ЕДИНИЦА ШАГА. Пипс равен десяти пунктам у котировок с 3 и 5 знаками и одному
пункту иначе - иначе JPY-пары дадут размах в десять раз не тот.

    python -X utf8 scripts/t358_depth_diagnosis.py --self-test
    python -X utf8 scripts/t358_depth_diagnosis.py
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from python_bridge.catalog import cardfile        # noqa: E402
import t362_surrender_sweep as T362               # noqa: E402

#: пять ног поля T-379 - у них есть четырёхлетние контрольные карточки
LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
#: пороги глубины, на которых считается накопленный вклад
DEPTHS = (2, 3, 4, 6, 8, 10)


def pip_size(spec: dict) -> float:
    """Пипс: десять пунктов у 3 и 5 знаков, один пункт иначе."""
    pt = float(spec.get("point") or 0.0)
    dg = int(spec.get("digits") or 0)
    return pt * 10.0 if dg in (3, 5) else pt


def spec_of(symbol: str) -> dict:
    p = os.path.join(ROOT, "tick_cache", symbol, "spec.json")
    return json.load(io.open(p, encoding="utf-8"))


def to_days(time_col):
    """Столбец time часовых баров -> номер суток.

    ЛОВУШКА, СТОИВШАЯ ПЕРВОГО ПРОГОНА 21.09: в кэше это int64 EPOCH В СЕКУНДАХ,
    а pandas без unit читает int64 как НАНОСЕКУНДЫ - все бары сваливаются в
    1970 год, суток получается ОДНА, и "дневной размах" выходит равен размаху
    всего окна (1091 пипс у AUDCAD). Числа были абсурдны и потому замечены;
    будь они правдоподобны, вывод ушёл бы дальше.
    """
    import pandas as pd
    if np.issubdtype(np.asarray(time_col).dtype, np.integer):
        t = pd.to_datetime(time_col, unit="s")
    else:
        t = pd.to_datetime(time_col)
    return t.dt.floor("D")


def daily_range_pips(symbol: str, spec: dict):
    """Медианный ДНЕВНОЙ размах ленты в пипсах по часовым барам кэша."""
    import pandas as pd
    pats = glob.glob(os.path.join(ROOT, "tick_cache",
                                  "%s_H1_*_rates.parquet" % symbol))
    if not pats:
        return None, 0
    # САМЫЙ ДЛИННЫЙ, а не последний по алфавиту: имя файла несёт хэш, и
    # сортировка по имени выбирала бы кусок окна наугад
    best, ndf = None, None
    for q in pats:
        d = pd.read_parquet(q)
        if best is None or len(d) > len(best):
            best, ndf = d, q
    df = best
    cols = {c.lower(): c for c in df.columns}
    need = [cols.get(k) for k in ("time", "high", "low")]
    if any(c is None for c in need):
        return None, 0
    tcol, hcol, lcol = need
    g = df.groupby(to_days(df[tcol]))
    rng = (g[hcol].max() - g[lcol].min()) / pip_size(spec)
    rng = rng[rng > 0]
    return float(np.median(rng)), int(len(rng))


#: где искать четырёхлетнюю КОНТРОЛЬНУЮ карточку ноги, в порядке предпочтения.
#: Все три поля считаны одними флагами (книга ПЛАТНАЯ), окно и депозит те же,
#: поэтому контроль любого из них - один и тот же прогон чемпиона.
CONTROL_CATALOGS = ("T379_RESOLUTION_%s", "T388_REACH_%s", "T390_TIERFLAT_%s")


def card_of(symbol: str):
    """Контрольная карточка ноги из любого из трёх полей.

    Раньше искалась только в T379_RESOLUTION_*, а он покрывает ПЯТЬ ног - у
    остальных тринадцати глубина молча читалась как "нет данных". Молчание
    вместо числа - тот же класс, что глоб по *.json.
    """
    for pat in CONTROL_CATALOGS:
        p = os.path.join(ROOT, "run_catalog", pat % symbol, "control.json")
        if os.path.exists(p) or os.path.exists(p + ".gz"):
            return cardfile.read_json(p)
    return None


def depth_table(card) -> dict:
    """Вклад в доход по СТОРОНАМ и глубине. Стороны читаются из данных,
    а не предполагаются: кодировка direction проверяется на месте."""
    pay = card.get("payload") or (card.get("test_runs") or [{}])[0]
    cyc = [c for c in (pay.get("cycles") or []) if isinstance(c, dict)]
    dirs = sorted({c.get("direction") for c in cyc})
    # у сеточного бота ровно две стороны; меньшая метка - buy (long)
    buy_tag = dirs[0] if dirs else None
    out = {"total": 0.0, "sides": {}, "dirs": dirs, "n": len(cyc)}
    for c in cyc:
        side = "buy" if c.get("direction") == buy_tag else "sell"
        s = out["sides"].setdefault(side, {"total": 0.0, "n": 0, "by_depth": {}})
        pr = float(c.get("profit") or 0.0)
        lv = int(c.get("levels") or 0)
        s["total"] += pr
        s["n"] += 1
        d = s["by_depth"].setdefault(lv, {"profit": 0.0, "n": 0})
        d["profit"] += pr
        d["n"] += 1
        out["total"] += pr
    return out


def deep_share(side: dict, k: int) -> tuple:
    """(сумма profit корзин глубиной >= k, их доля числом)."""
    s = sum(v["profit"] for lv, v in side["by_depth"].items() if lv >= k)
    n = sum(v["n"] for lv, v in side["by_depth"].items() if lv >= k)
    return s, n


def report() -> int:
    L = []
    A = L.append
    A("T-358 ДИАГНОЗ ГЛУБИНЫ: где углубление корзины приносит убыток")
    A("карточки - контроли T-379 (четыре года, 2022-06-01..2026-07-15, книга robo)")
    A("")
    A("ШАГ В ЕДИНИЦАХ РАЗМАХА ЛЕНТЫ (предсказание T-358: у EURGBP шаг настроен")
    A("как у волатильной пары, и лестница углубляется на шуме):")
    A("   %-9s %10s %12s %10s %10s %9s"
      % ("нога", "шаг buy", "шаг sell", "размах", "шаг/размах", "дней"))
    ratios = {}
    for sym in LEGS:
        try:
            sp = spec_of(sym)
        except Exception:
            continue
        card = card_of(sym)
        if card is None:
            continue
        # КОНФИГА В КАРТОЧКЕ T-379 НЕТ (ключи: key/payload/study/symbol/window/
        # worker_flags), и card.get("config") молча давал пустой словарь, а шаг -
        # ноль. Берём у того же источника, что и сам прогон.
        cfg = T362.base_config(sym, "robo")
        sb = float(cfg.get("grid_step_base_pips_buy") or 0)
        ss = float(cfg.get("grid_step_base_pips_sell") or 0)
        rng, ndays = daily_range_pips(sym, sp)
        if not rng:
            continue
        r = (sb + ss) / 2.0 / rng
        ratios[sym] = r
        A("   %-9s %10.0f %12.0f %10.1f %10.4f %9d"
          % (sym, sb, ss, rng, r, ndays))
    if ratios:
        lo = min(ratios, key=lambda k: ratios[k])
        A("   САМЫЙ МЕЛКИЙ ШАГ ОТНОСИТЕЛЬНО СВОЕЙ ЛЕНТЫ: %s (%.4f)"
          % (lo, ratios[lo]))
        A("   Предсказание T-358 указывало на EURGBP. %s"
          % ("СБЫЛОСЬ." if lo == "EURGBP" else
             "НЕ СБЫЛОСЬ: мельче всех оказался %s, а EURGBP на %.4f." % (lo, ratios.get("EURGBP", float("nan")))))
    A("")

    A("ВКЛАД ГЛУБИНЫ В ДОХОД, ПО СТОРОНАМ (доля итога ноги, %):")
    A("   %-9s %-5s %10s %8s %s"
      % ("нога", "стор", "итог", "корзин", "  ".join("%7s" % (">=%d" % k) for k in DEPTHS)))
    for sym in LEGS:
        card = card_of(sym)
        if card is None:
            continue
        t = depth_table(card)
        for side in ("buy", "sell"):
            s = t["sides"].get(side)
            if not s:
                continue
            cells = []
            for k in DEPTHS:
                pr, n = deep_share(s, k)
                cells.append("%7.1f" % (100.0 * pr / t["total"]) if t["total"] else "      -")
            A("   %-9s %-5s %10.0f %8d %s"
              % (sym, side, s["total"], s["n"], "  ".join(cells)))
    A("ЧИТАТЬ ТАК: клетка - вклад корзин глубиной НЕ МЕНЬШЕ k в ИТОГ НОГИ, в")
    A("процентах. Отрицательная клетка значит: эта часть лестницы отнимает")
    A("деньги, а не добавляет. Итог ноги - сумма обеих сторон.")
    A("")

    A("СТАВКА ПЕРЕНОСА И СТОРОНА-ВИНОВНИЦА:")
    A("   %-9s %10s %10s %14s %16s %s"
      % ("нога", "swap buy", "swap sell", "платит перенос", "хуже по глубине", "сходится"))
    agree = tot = 0
    for sym in LEGS:
        try:
            sp = spec_of(sym)
        except Exception:
            continue
        card = card_of(sym)
        if card is None:
            continue
        sl, ss_ = float(sp.get("swap_long") or 0), float(sp.get("swap_short") or 0)
        pays = "buy" if sl < ss_ else ("sell" if ss_ < sl else "-")
        t = depth_table(card)
        # ВИНОВНОЙ сторона считается ТОЛЬКО когда её глубина В МИНУСЕ. Первая
        # редакция брала просто меньшую из двух, и у ноги, где обе стороны
        # зарабатывают, объявляла виноватой ту, что заработала меньше - это
        # не вина, а разный размер.
        worst, worst_v = "-", None
        for side in ("buy", "sell"):
            s = t["sides"].get(side)
            if not s:
                continue
            pr, _n = deep_share(s, 4)
            if pr < 0 and (worst_v is None or pr < worst_v):
                worst, worst_v = side, pr
        ok = (worst != "-") and (pays == worst)
        if worst != "-":
            tot += 1
            agree += 1 if ok else 0
        A("   %-9s %10.2f %10.2f %14s %16s %s"
          % (sym, sl, ss_, pays, worst,
             "ДА" if ok else ("нет" if worst != "-" else "глубина не в минусе")))
    A("   СХОДИТСЯ НА %d НОГАХ ИЗ %d, у которых глубина ВООБЩЕ В МИНУСЕ."
      % (agree, tot))
    A("")
    A("А ТЕПЕРЬ ТО ЖЕ САМОЕ ПРО ИТОГ СТОРОНЫ, А НЕ ПРО ЕЁ ГЛУБИНУ - потому что")
    A("проектное наблюдение 'сторона с худшей ставкой переноса есть худшая")
    A("сторона' говорило именно про итог:")
    A("   %-9s %12s %12s %14s %14s %s"
      % ("нога", "итог buy", "итог sell", "платит перенос", "итог хуже у", "сходится"))
    inv = same = n = 0
    for sym in LEGS:
        try:
            sp = spec_of(sym)
        except Exception:
            continue
        card = card_of(sym)
        if card is None:
            continue
        tb = depth_table(card)
        b = (tb["sides"].get("buy") or {}).get("total")
        s_ = (tb["sides"].get("sell") or {}).get("total")
        if b is None or s_ is None:
            continue
        sl, ss_ = float(sp.get("swap_long") or 0), float(sp.get("swap_short") or 0)
        pays = "buy" if sl < ss_ else ("sell" if ss_ < sl else "-")
        worse = "buy" if b < s_ else "sell"
        n += 1
        same += 1 if pays == worse else 0
        inv += 1 if pays != worse else 0
        A("   %-9s %12.0f %12.0f %14s %14s %s"
          % (sym, b, s_, pays, worse, "ДА" if pays == worse else "нет"))
    A("   СОВПАЛО %d из %d, РАЗОШЛОСЬ %d." % (same, n, inv))
    if n and same == 0:
        A("   ЗНАК ОБРАТНЫЙ ОЖИДАЕМОМУ НА ВСЕХ НОГАХ: сторона, КОТОРАЯ ПЛАТИТ")
        A("   перенос, зарабатывает БОЛЬШЕ. Осторожно с толкованием: чемпион")
        A("   отобран поиском, и он мог просто нагрузить ту сторону, что работает,")
        A("   - тогда это свойство НАШЕГО ОТБОРА, а не рынка. Различить можно")
        A("   только на НЕотобранных конфигах, и это отдельная работа.")
    A("   расхождение здесь - повод не верить ни тому, ни этому без третьего.")
    A("   ХУЖЕ ПО ГЛУБИНЕ считается по порогу 4 колена - названо заранее.")

    text = "\n".join(L)
    out = os.path.join(ROOT, "docs", "reports", "T358_depth_diagnosis.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    print(text)
    print("[t358] ->", out)
    return 0


def self_test() -> int:
    ok = True
    # 1. пипс: пять знаков - десять пунктов; три знака - тоже; четыре - один
    if abs(pip_size({"point": 1e-05, "digits": 5}) - 1e-04) > 1e-12:
        print("САМОТЕСТ 1 ПРОВАЛ: пипс пятизнака")
        ok = False
    if abs(pip_size({"point": 0.001, "digits": 3}) - 0.01) > 1e-12:
        print("САМОТЕСТ 1b ПРОВАЛ: пипс JPY")
        ok = False
    if abs(pip_size({"point": 0.0001, "digits": 4}) - 0.0001) > 1e-12:
        print("САМОТЕСТ 1c ПРОВАЛ: пипс четырёхзнака")
        ok = False

    # 2. разложение по глубине: синтетика с известным ответом
    card = {"payload": {"cycles": [
        {"direction": 1, "levels": 1, "profit": 10.0},
        {"direction": 1, "levels": 5, "profit": -4.0},
        {"direction": 2, "levels": 1, "profit": 3.0},
        {"direction": 2, "levels": 9, "profit": -20.0},
    ]}}
    t = depth_table(card)
    if abs(t["total"] - (-11.0)) > 1e-9:
        print("САМОТЕСТ 2 ПРОВАЛ: итог", t["total"])
        ok = False
    if abs(deep_share(t["sides"]["buy"], 4)[0] + 4.0) > 1e-9:
        print("САМОТЕСТ 2b ПРОВАЛ: глубина buy")
        ok = False
    if abs(deep_share(t["sides"]["sell"], 4)[0] + 20.0) > 1e-9:
        print("САМОТЕСТ 2c ПРОВАЛ: глубина sell")
        ok = False

    # 3. ПОДСАЖЕННАЯ ПОЛОМКА: стороны не смеют слипнуться в одну
    if set(t["sides"]) != {"buy", "sell"}:
        print("САМОТЕСТ 3 ПРОВАЛ: стороны не разделились", set(t["sides"]))
        ok = False
    # и метка buy берётся из ДАННЫХ, а не из константы: перевернём кодировку
    card2 = {"payload": {"cycles": [
        {"direction": -1, "levels": 5, "profit": -4.0},
        {"direction": 0, "levels": 5, "profit": 7.0}]}}
    t2 = depth_table(card2)
    if abs(t2["sides"]["buy"]["total"] + 4.0) > 1e-9:
        print("САМОТЕСТ 3b ПРОВАЛ: меньшая метка не стала buy")
        ok = False

    # 4. порог глубины включающий: >= k, а не > k
    one = {"payload": {"cycles": [{"direction": 1, "levels": 4, "profit": 5.0}]}}
    if abs(deep_share(depth_table(one)["sides"]["buy"], 4)[0] - 5.0) > 1e-9:
        print("САМОТЕСТ 4 ПРОВАЛ: порог не включающий")
        ok = False

    # 5. ПОДСАЖЕННАЯ ПОЛОМКА ПРОВОДКИ: epoch в СЕКУНДАХ обязан разбираться как
    #    секунды. Наносекундное чтение свалило бы всё в 1970 и дало ОДНИ сутки.
    import pandas as pd
    epoch = pd.Series([1723708800, 1723712400, 1723795200], dtype="int64")
    days = to_days(epoch)
    if days.nunique() != 2:
        print("САМОТЕСТ 5 ПРОВАЛ: суток вышло %d вместо 2" % days.nunique())
        ok = False
    if str(days.iloc[0].year) != "2024":
        print("САМОТЕСТ 5b ПРОВАЛ: год", days.iloc[0].year)
        ok = False

    # 6. виновная сторона называется ТОЛЬКО когда глубина в минусе
    both_ok = {"payload": {"cycles": [
        {"direction": 1, "levels": 5, "profit": 10.0},
        {"direction": 2, "levels": 5, "profit": 40.0}]}}
    tt = depth_table(both_ok)
    guilty = [s for s in ("buy", "sell")
              if tt["sides"].get(s) and deep_share(tt["sides"][s], 4)[0] < 0]
    if guilty:
        print("САМОТЕСТ 6 ПРОВАЛ: виновная сторона у прибыльной ноги", guilty)
        ok = False

    print("САМОТЕСТ T-358:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    return self_test() if a.self_test else report()


if __name__ == "__main__":
    raise SystemExit(main())
