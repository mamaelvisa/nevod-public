# -*- coding: utf-8 -*-
"""Т8: во сколько обходится РЕАЛЬНОЕ исполнение против идеального реплея.

ЗАЧЕМ. Бэктест исполняет заявку по той цене, на которой принял решение, и
мгновенно: наши прогоны идут с delay_min_ms=delay_max_ms=0 и без модели
проскальзывания. Живой счёт так не умеет. Разница называется execution drag,
и пока она не измерена, любая доходность из бэктеста завышена на неизвестную
величину.

ОТКУДА ДАННЫЕ. Живой бот пишет журнал намерений и результатов
(C:\\MT5Live\\bot_state\\wal.jsonl):
    intent  - что бот решил: сторона, объём и ЦЕНА НА МОМЕНТ РЕШЕНИЯ;
    result  - что получилось: статус, retcode, ЦЕНА ИСПОЛНЕНИЯ, время.
Пара записей с одним cid и даёт обе величины: проскальзывание и задержку.

ЗНАК. Проскальзывание считается ПРОТИВ нас: для покупки плохо заплатить
дороже решения, для продажи - получить дешевле. Положительное число здесь
означает потерю, а не прибыль.

ОГОВОРКА, которую нельзя опускать: это ОДНА сессия демо-счёта на EURUSD.
Демо-исполнение брокера мягче боевого, а десяток сделок - не выборка.
Результат отвечает «какого порядка величина», а не «столько будет стоить».

  python -X utf8 scripts/execution_drag.py
  python -X utf8 scripts/execution_drag.py --wal C:\\MT5Live\\bot_state\\wal.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

DEFAULT_WAL = r"<MT5_LIVE_HOME>\bot_state\wal.jsonl"


def _pip(symbol: str) -> float:
    try:
        from python_bridge import symbol_spec
        return float(symbol_spec.get(symbol).pip_size)
    except Exception:                                        # noqa: BLE001
        return 0.01 if symbol.endswith("JPY") else 0.0001


def load_pairs(path: str) -> list[dict]:
    intents, results = {}, {}
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except Exception:                                    # noqa: BLE001
            continue
        cid = r.get("cid")
        if not cid:
            continue
        if r.get("t") == "intent":
            intents[cid] = r
        elif r.get("t") == "result":
            results[cid] = r
    out = []
    for cid, i in intents.items():
        r = results.get(cid)
        if not r:
            out.append({"cid": cid, "status": "БЕЗ ОТВЕТА", "intent": i})
            continue
        out.append({"cid": cid, "status": r.get("status"), "intent": i, "result": r})
    return out


def basket_cost(runs: list[str], pips: float) -> None:
    """Во что проскальзывание в `pips` обходится корзине за всё окно.

    Объём в карточках не хранится - есть число колен цикла и конфиг, а лот
    на колене растёт геометрически. Значит объём цикла восстанавливается
    суммой прогрессии: lots_base * (f^levels - 1) / (f - 1).

    ДОПУЩЕНИЯ, каждое завышает или занижает оценку, и об этом надо помнить:
      * множитель берётся из конфига и считается одинаковым по всем коленам
        (уровневые поправки multi_lots_level2/3 в поиске не участвуют и
        стоят на умолчаниях - см. разбор несимметричных сеток);
      * проскальзывание платится ДВАЖДЫ за колено: на входе и на выходе;
      * максимальный лот (max_lot_base) в оценке НЕ ограничивает
        прогрессию, так что для глубоких циклов объём завышен.
    """
    import glob
    import json as _json
    from python_bridge import symbol_spec

    print(f"\n{'=' * 66}\nЦЕНА ПРОСКАЛЬЗЫВАНИЯ {pips:+.2f} ПИПСА ДЛЯ КОРЗИНЫ\n{'=' * 66}")
    print(f"{'нога':<16}{'сделок':>9}{'объём, лотов':>15}{'$/пипс/лот':>12}{'цена, $':>12}")
    total = 0.0
    for run in runs:
        st_path = os.path.join(ROOT, "run_catalog", run, "wf_state.json")
        if not os.path.exists(st_path):
            continue
        st = _json.load(open(st_path, encoding="utf-8"))
        import re
        m = re.search(r"_([A-Z]{6})$", run)
        if not m:
            continue
        sym = m.group(1)
        try:
            spec = symbol_spec.load(sym)
            per_pip = float(spec.pip_size) * float(spec.usd_per_unit_per_lot)
        except Exception:                                    # noqa: BLE001
            continue
        # СЧИТАТЬ НАДО ПО ТЕМ ЖЕ ОКНАМ, ЧТО И ПРИБЫЛЬ. Карточка чемпиона
        # хранит прогон IS (18 месяцев на фолд), а доход корзины считается
        # по OOS (3 месяца). Объём из карточки против прибыли из OOS - это
        # завышение вшестеро, и на нём я едва не объявил, что дрейф съедает
        # весь эдж. Берём СРЕДНИЙ объём на цикл из IS (структура сетки та
        # же) и умножаем на ЧИСЛО СДЕЛОК OOS из wf_state.
        lots_is = 0.0
        cycles_is = 0
        trades = 0
        for v in (st.get("folds") or {}).values():
            rid = (v.get("is_top") or [{}])[0].get("run_id")
            if not rid:
                continue
            row = next((r for r in (v.get("oos_rows") or [])
                        if r.get("run_id") == rid), None)
            if row and row.get("oos_trades"):
                trades += int(row["oos_trades"])
            card = next(iter(glob.glob(os.path.join(v.get("catalog", ""),
                                                    f"*_{rid}.json"))), None)
            if not card:
                continue
            doc = _json.load(open(card, encoding="utf-8"))
            cfg = doc.get("config") or {}
            base = float(cfg.get("lots_base_buy") or cfg.get("lots_base") or 0.01)
            f = float(cfg.get("multi_lots_factor_base_buy")
                      or cfg.get("multi_lots_factor_base") or 1.0)
            # ПОТОЛОК ЛОТА ОБЯЗАТЕЛЕН. Без него прогрессия уходит в небо:
            # при f=1.35 и 37 коленах множитель 1.35^37 ~ 100000, и оценка
            # дала 148819$ дрейфа против 11322$ прибыли корзины - число,
            # которое не «завышено», а бессмысленно. В движке лот упирается
            # в max_lot_base, здесь тоже.
            cap = float(cfg.get("max_lot_base_buy")
                        or cfg.get("max_lot_base") or 1e9)
            for tr in (doc.get("test_runs") or []):
                for c in (tr.get("cycles") or []):
                    lv = int(c.get("levels") or 1)
                    cycles_is += 1
                    for i in range(max(1, lv)):
                        lots_is += min(base * (f ** i), cap)
        if not cycles_is or not trades:
            continue
        per_cycle = lots_is / cycles_is
        lots = per_cycle * trades
        cost = lots * 2.0 * pips * per_pip     # вход и выход
        total += cost
        print(f"{run:<16}{trades:>9}{lots:>15.1f}{per_pip:>12.2f}{cost:>12.0f}")
    print(f"{'ИТОГО':<16}{'':>9}{'':>15}{'':>12}{total:>12.0f}")
    return total


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wal", default=DEFAULT_WAL)
    ap.add_argument("--basket", nargs="*", default=None,
                    help="прогоны корзины: во что обходится измеренный дрейф")
    a = ap.parse_args()

    if not os.path.exists(a.wal):
        raise SystemExit(f"журнала нет: {a.wal}")
    pairs = load_pairs(a.wal)
    if not pairs:
        raise SystemExit("в журнале нет пар intent/result")

    print(f"журнал: {a.wal}")
    print(f"{'cid':<12}{'оп':<14}{'сторона':<9}{'решение':>10}{'исполнение':>12}"
          f"{'проскальз., пипсов':>20}{'задержка, мс':>14}")
    drags, lats, bad = [], [], []
    for p in pairs:
        i = p["intent"]
        r = p.get("result")
        sym = i.get("symbol") or "?"
        pip = _pip(sym)
        side = "покупка" if i.get("is_buy") else "продажа"
        if not r or p["status"] != "filled":
            bad.append(p)
            print(f"{p['cid']:<12}{str(i.get('op'))[:13]:<14}{side:<9}"
                  f"{i.get('price', 0):>10.5f}{'-':>12}{'-':>20}{'-':>14}"
                  f"   {p['status']}")
            continue
        pi, pf = float(i.get("price") or 0), float(r.get("price") or 0)
        # ПРОТИВ нас: покупателю плохо дороже, продавцу - дешевле
        drag = (pf - pi) if i.get("is_buy") else (pi - pf)
        drag_pips = drag / pip
        lat = (float(r.get("ts") or 0) - float(i.get("ts") or 0)) * 1000.0
        drags.append(drag_pips)
        lats.append(lat)
        print(f"{p['cid']:<12}{str(i.get('op'))[:13]:<14}{side:<9}"
              f"{pi:>10.5f}{pf:>12.5f}{drag_pips:>20.2f}{lat:>14.0f}")

    print()
    if not drags:
        print("ни одной исполненной заявки - мерить нечего")
        return 1
    n = len(drags)
    mean = statistics.fmean(drags)
    med = statistics.median(drags)
    worst = max(drags)
    against = sum(1 for d in drags if d > 0)
    print(f"исполнено заявок: {n}")
    print(f"проскальзывание, пипсов:  среднее {mean:+.2f}   медиана {med:+.2f}   "
          f"худшее {worst:+.2f}")
    print(f"   против нас: {against} из {n}, в нашу пользу: {n - against}")
    print(f"задержка, мс:  средняя {statistics.fmean(lats):.0f}   "
          f"медиана {statistics.median(lats):.0f}   худшая {max(lats):.0f}")
    if bad:
        print(f"\nНЕ исполнено: {len(bad)} - {[p['status'] for p in bad]}")

    print("\nЧТО ЭТО ЗНАЧИТ ДЛЯ БЭКТЕСТА. Наши прогоны идут с нулевой задержкой")
    print("и без модели проскальзывания, то есть исполняют по цене решения.")
    print(f"Живьём каждая заявка стоила в среднем {mean:+.2f} пипса и приходила")
    print(f"через {statistics.fmean(lats):.0f} мс. На сетке с сотнями сделок за окно это")
    print("накапливается: умножать на число сделок, а не забывать как мелочь.")
    print("\nОГОВОРКА: одна сессия демо-счёта, EURUSD, десяток сделок. Демо мягче")
    print("боевого исполнения. Это порядок величины, а не цена вопроса.")

    if a.basket:
        basket_cost(a.basket, mean)
        print("\nКАК ПОСЧИТАНО. Объёма в карточках нет: он восстановлен из числа")
        print("колен и множителя лота, с потолком max_lot (без потолка оценка")
        print("давала 148819$ - число не завышенное, а бессмысленное). Средний")
        print("объём на цикл берётся из IS, а умножается на число сделок OOS -")
        print("иначе сравнивались бы 180 фолдо-месяцев объёма против 30 месяцев")
        print("прибыли, завышение вшестеро.")
        print("\nОСТАЮЩИЕСЯ ДОПУЩЕНИЯ: множитель одинаков по коленам (уровневые")
        print("поправки стоят на умолчаниях), проскальзывание платится дважды за")
        print("колено, и сама величина 0.12 пипса измерена на EURUSD-демо -")
        print("для JPY-кросса она, скорее всего, больше.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
