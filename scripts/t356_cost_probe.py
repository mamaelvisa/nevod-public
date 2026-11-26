# -*- coding: utf-8 -*-
"""T-356: ПЛАТИЛА ЛИ МОЛЧАЩАЯ КАРТОЧКА ИЗДЕРЖКИ - ответ БЕЗ перепрогона.

ЗАЧЕМ. 19.09 перепись T-346 показала: у 167 385 карточек из 198 319 нет поля
worker_flags ни наверху, ни внутри test_runs, и запись гласила "проверить нечем".
Проверить есть чем. Поле начали писать 05.09 (T-215,
python_bridge/optimize_supervisor_config_fast.py:2638), поэтому его отсутствие -
это возраст карточки, а не решение о мире издержек; а сам перенос виден В ДАННЫХ
карточки и достаётся вычитанием.

СПОСОБ - ЧУЖОЙ И УЖЕ СВЕРЕННЫЙ С ПРОВОДКОЙ. Часовая кривая несёт ТОЛЬКО ценовую
часть плавающего (T-343), а cycles[].profit - полный исход. Остаток
profit - floating_max(час закрытия) есть перенос корзины. T-353 сверил его с
проводкой движка на прогоне AUDCAD: у корзин ОТ ТРЁХ КОЛЕН точный перенос -23.22
против оценки -23.21, промах 0.0049; у корзин в одно-два колена промах -44.82,
то есть весь. Поэтому здесь считаются ТОЛЬКО корзины levels >= 3 и жизнью
>= 24 часов.

ПОЧЕМУ ОТВЕТ ДОКАЗАТЕЛЕН, А НЕ ПРАВДОПОДОБЕН. Погрешность способа односторонняя:
floating_max - это МАКСИМУМ часа, значит цена на закрытии не больше него, значит
остаток при НУЛЕВЫХ издержках не может быть положительным. У некоторых пар своп
на одной стороне НАЧИСЛЯЕТСЯ (спецификация символа: покупка GBPCHF +5.00 на
лото-сутки). Строго положительная ставка на стороне поэтому НЕ ОБЪЯСНИМА
погрешностью и есть прямое доказательство, что своп начислялся, то есть издержки
были включены.

ЧЕГО ПРИБОР НЕ ДЕЛАЕТ. Он ничего не говорит про ПАД СПРЕДА - это другой мир и
другое поле (config.spread_pad_pips, T-285), оно на карточке есть. Он не судит
карточку без циклов, без lot_seconds и без часовых кривых - таких в корпусе
14 937 из 167 257, и они остаются неизвестностью честно.

    python -X utf8 scripts/t356_cost_probe.py run_catalog/V9_AUDCAD_CONS
    python -X utf8 scripts/t356_cost_probe.py --cards 3 run_catalog/V9_*
    python -X utf8 scripts/t356_cost_probe.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

#: T-353: ниже этой глубины способ врёт, и врёт ВЕСЬ промах
MIN_LEVELS = 3
#: корзина, живущая меньше часа, делит последний час с преемницей
MIN_HOURS = 24.0
#: полоса, внутри которой ставка неотличима от нуля, на лото-сутки
ZERO_BAND = 0.05

SIDE = {1: "long", -1: "short", "1": "long", "-1": "short",
        "long": "long", "short": "short", "buy": "long", "sell": "short"}


def _hour_utc(stamp) -> int | None:
    """Час закрытия В UTC. hour_epoch карточки - UTC, а timestamp() у наивного
    времени считает его ЛОКАЛЬНЫМ: на этой машине это сдвиг на три часа, лишний
    час кривой и ЧУЖОЙ максимум. Поймано на себе 19.09 - знак остатка вышел
    положительным у всех, что и выдало ошибку."""
    s = str(stamp)
    if "." in s:
        head, frac = s.split(".", 1)
        s = head + "." + frac[:6]
    s = s.replace("Z", "")
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    t = t.replace(minute=0, second=0, microsecond=0, tzinfo=dt.timezone.utc)
    return int(t.timestamp())


def carry_rates(card: dict, min_levels: int = MIN_LEVELS, min_hours: float = MIN_HOURS) -> dict:
    """{"long": {...}, "short": {...}} - остаток, лото-сутки, число корзин и ставка."""
    out = {"long": {"resid": 0.0, "lotdays": 0.0, "n": 0, "rate": None},
           "short": {"resid": 0.0, "lotdays": 0.0, "n": 0, "rate": None},
           "cycles": 0, "curves": False, "lot_seconds": False}
    if not isinstance(card, dict):
        return out
    runs = card.get("test_runs") or [{}]
    tr = runs[0] if isinstance(runs[0], dict) else {}
    curves = tr.get("hourly_curves") or {}
    out["curves"] = bool(curves)
    idx = {}
    for side, cur in curves.items():
        key = SIDE.get(side, side)
        idx[key] = dict(zip(cur.get("hour_epoch") or [], cur.get("floating_max") or []))
    cycles = tr.get("cycles") or []
    out["cycles"] = len(cycles)
    out["lot_seconds"] = bool(cycles) and (cycles[0].get("lot_seconds") is not None)
    for cy in cycles:
        if not cy.get("closed"):
            continue
        if cy.get("close_reason") not in ("tp", "take_profit", "takeprofit"):
            continue
        if (cy.get("levels") or 0) < min_levels:
            continue
        if (cy.get("lifetime_hours") or 0.0) < min_hours:
            continue
        side = SIDE.get(cy.get("direction"))
        if side not in idx:
            continue
        ep = _hour_utc(cy.get("close_time"))
        if ep is None:
            continue
        price = idx[side].get(ep)
        if price is None:
            price = idx[side].get(float(ep))
        if price is None:
            continue
        ld = (cy.get("lot_seconds") or 0.0) / 86400.0
        if ld <= 0:
            continue
        out[side]["resid"] += cy.get("profit", 0.0) - price
        out[side]["lotdays"] += ld
        out[side]["n"] += 1
    for s in ("long", "short"):
        if out[s]["lotdays"] > 0:
            out[s]["rate"] = out[s]["resid"] / out[s]["lotdays"]
    return out


def verdict(r: dict, zero_band: float = ZERO_BAND) -> str:
    """Один из четырёх ответов, и каждый значит РОВНО то, что сказано."""
    rates = [r[s]["rate"] for s in ("long", "short") if r[s]["rate"] is not None]
    if not rates:
        if not r["cycles"]:
            return "не рассудима: циклов нет"
        if not r["lot_seconds"]:
            return "не рассудима: нет lot_seconds"
        if not r["curves"]:
            return "не рассудима: нет часовых кривых"
        return "не рассудима: нет корзин от трёх колен"
    if max(rates) > zero_band:
        return "издержки БЫЛИ: доказано начисленным свопом"
    if max(abs(x) for x in rates) < zero_band:
        return "похоже на бесплатный мир: обе ставки в нуле"
    return "издержки БЫЛИ: согласуется, обе стороны платят"


def _mk_card(cycles, curves=None, lot_seconds=True):
    """Синтетическая карточка для самопроверки."""
    cy = []
    for i, (side, levels, hours, profit, price_hour, ls) in enumerate(cycles):
        c = {"direction": side, "levels": levels, "lifetime_hours": hours,
             "profit": profit, "closed": True, "close_reason": "tp",
             "close_time": "2024-01-%02dT12:30:00.000000" % (i + 1)}
        if lot_seconds:
            c["lot_seconds"] = ls
        cy.append(c)
    if curves is None:
        curves = {}
        for i, (side, levels, hours, profit, price_hour, ls) in enumerate(cycles):
            key = "long" if side == 1 else "short"
            ep = _hour_utc("2024-01-%02dT12:30:00" % (i + 1))
            d = curves.setdefault(key, {"hour_epoch": [], "floating_max": []})
            d["hour_epoch"].append(ep)
            d["floating_max"].append(price_hour)
    return {"test_runs": [{"cycles": cy, "hourly_curves": curves}]}


def self_test() -> int:
    bad = []
    # 1. НАЧИСЛЕННЫЙ СВОП: остаток положителен - погрешностью это невозможно
    c = _mk_card([(1, 5, 100.0, 120.0, 100.0, 86400.0)])
    r = carry_rates(c)
    if r["long"]["rate"] is None or abs(r["long"]["rate"] - 20.0) > 1e-9:
        bad.append("ставка получающей стороны посчитана неверно: %s" % r["long"]["rate"])
    if "доказано" not in verdict(r):
        bad.append("положительная ставка обязана читаться как доказательство свопа")
    # 2. ПЛАТЯЩАЯ СТОРОНА
    c = _mk_card([(-1, 4, 100.0, 80.0, 100.0, 86400.0)])
    if "согласуется" not in verdict(carry_rates(c)):
        bad.append("отрицательная ставка обязана читаться как согласие, а не как доказательство")
    # 3. БЕСПЛАТНЫЙ МИР: исход равен цене
    c = _mk_card([(1, 5, 100.0, 100.0, 100.0, 86400.0)])
    if "бесплатный" not in verdict(carry_rates(c)):
        bad.append("нулевой остаток обязан читаться как подозрение на бесплатный мир")
    # 4. МЕЛКИЕ КОРЗИНЫ НЕ СУДЯТСЯ (T-353: весь промах сидит там)
    c = _mk_card([(1, 2, 100.0, 80.0, 100.0, 86400.0)])
    if "не рассудима" not in verdict(carry_rates(c)):
        bad.append("корзина в два колена обязана быть отвергнута - на ней способ врёт")
    # 5. КОРОТКАЯ ЖИЗНЬ НЕ СУДИТСЯ
    c = _mk_card([(1, 5, 2.0, 80.0, 100.0, 86400.0)])
    if "не рассудима" not in verdict(carry_rates(c)):
        bad.append("корзина жизнью два часа обязана быть отвергнута")
    # 6. НЕТ ЦИКЛОВ / НЕТ lot_seconds - это НЕИЗВЕСТНОСТЬ, а не ответ
    if "циклов нет" not in verdict(carry_rates({"test_runs": [{}]})):
        bad.append("карточка без циклов обязана давать неизвестность")
    c = _mk_card([(1, 5, 100.0, 80.0, 100.0, 86400.0)], lot_seconds=False)
    if "не рассудима" not in verdict(carry_rates(c)):
        bad.append("карточка без lot_seconds обязана давать неизвестность")
    # 7. ЧАС БЕРЁТСЯ В UTC. Час закрытия 12:30 UTC - это эпоха 12:00 UTC, и
    #    никакая местная зона его не двигает. Это ровно та ошибка, что дала
    #    положительный остаток у всех карточек подряд 19.09.
    ep = _hour_utc("2024-01-01T12:30:00")
    want = int(dt.datetime(2024, 1, 1, 12, 0, tzinfo=dt.timezone.utc).timestamp())
    if ep != want:
        bad.append("час закрытия взят не в UTC: %s против %s" % (ep, want))
    # 8. сломанное время не роняет прибор
    if _hour_utc("не время") is not None:
        bad.append("нечитаемое время обязано давать None, а не падение")
    if bad:
        print("САМОПРОВЕРКА t356_cost_probe: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t356_cost_probe: OK (положительная ставка это доказательство, "
          "мелкие и короткие корзины отвергнуты, час в UTC, неизвестность не выдаётся за ответ)")
    return 0


def scan_dir(path: str, cards: int = 3) -> dict:
    from python_bridge.catalog import cardfile
    try:
        names = sorted(f for f in os.listdir(path)
                       if f.endswith(".json") or f.endswith(".json.gz"))
    except OSError:
        return {}
    acc = {"long": [0.0, 0.0, 0], "short": [0.0, 0.0, 0], "read": 0}
    # ПОЧЕМУ ЭТИ ТРИ СЧИТАЮТСЯ, А НЕ ПОДСТАВЛЯЮТСЯ: первая редакция клала сюда
    # True, и каталог без lot_seconds печатал "нет корзин от трёх колен" - то
    # есть называл НЕ ТУ причину неизвестности. Причина неизвестности и есть
    # весь ответ такой строки.
    have = {"cycles": 0, "lot_seconds": False, "curves": False}
    for nm in names[:cards]:
        try:
            c = cardfile.read_json(os.path.join(path, nm))
        except Exception:                                      # noqa: BLE001
            continue
        if not isinstance(c, dict):
            continue
        acc["read"] += 1
        r = carry_rates(c)
        have["cycles"] += r["cycles"]
        have["lot_seconds"] = have["lot_seconds"] or r["lot_seconds"]
        have["curves"] = have["curves"] or r["curves"]
        for s in ("long", "short"):
            acc[s][0] += r[s]["resid"]
            acc[s][1] += r[s]["lotdays"]
            acc[s][2] += r[s]["n"]
    out = {"read": acc["read"], "n_files": len(names)}
    merged = dict(have)
    for s in ("long", "short"):
        merged[s] = {"resid": acc[s][0], "lotdays": acc[s][1], "n": acc[s][2],
                     "rate": (acc[s][0] / acc[s][1]) if acc[s][1] > 0 else None}
    out["rates"] = merged
    out["verdict"] = verdict(merged)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dirs", nargs="*", help="каталоги run_catalog")
    ap.add_argument("--cards", type=int, default=3, help="сколько карточек с каталога")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.dirs:
        ap.error("нужен хотя бы один каталог (или --self-test)")
    print("%-38s %6s  %-26s %-26s %s"
          % ("каталог", "карт", "покупка", "продажа", "вердикт"))
    for d in a.dirs:
        r = scan_dir(d, a.cards)
        if not r:
            print("%-38s нет каталога" % os.path.basename(d.rstrip("/\\")))
            continue
        m = r["rates"]

        def cell(s):
            v = m[s]["rate"]
            return ("n=%-4d ставка=%9.3f" % (m[s]["n"], v)) if v is not None else ("n=%-4d ставка=---" % m[s]["n"])
        print("%-38s %6d  %-26s %-26s %s"
              % (os.path.basename(d.rstrip("/\\")), r["n_files"], cell("long"), cell("short"), r["verdict"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
