# -*- coding: utf-8 -*-
"""Перепись шума отбора чемпиона по всем сохранённым walk-forward прогонам.

Вопрос, на который отвечает: во сколько раз разброс между РАВНОДОСТОЙНЫМИ
чемпионами одного фолда больше самой измеряемой прибыли. Топ-N — конфиги,
которые IS признал одинаково хорошими; их расхождение на OOS не вызвано
никаким изменением кода, это цена того, какой из равных вытянули.

Замер 07.08.2026: в 17 прогонах из 19 шум сопоставим с сигналом или больше
(медиана ~1.3x, худший 21.8x). Значит одиночный прогон НЕ отвечает на вопрос
"помогает ли X", когда эффект X меньше типичного разброса, — а именно так
формулировалось большинство задач лаборатории.

  python -X utf8 scripts/wf_noise_census.py
  python -X utf8 scripts/wf_noise_census.py --min-folds 5 --glob 'run_catalog/T*'
"""
from __future__ import annotations

import argparse
import glob as _glob
import json
import os
import statistics as st


def _rows(fold: dict) -> list:
    return [r.get("oos_net_liq") for r in (fold.get("oos_rows") or [])
            if r.get("error") is None and r.get("oos_net_liq") is not None]


def census(pattern: str, min_folds: int) -> list[dict]:
    out = []
    for p in sorted(_glob.glob(os.path.join(pattern, "wf_state.json"))):
        name = os.path.basename(os.path.dirname(p))
        try:
            raw = open(p, "rb").read()
            if not raw.strip(b"\x00 \t\r\n"):
                continue                    # обнулён обрывом питания
            d = json.loads(raw.decode("utf-8"))
        except Exception:                   # noqa: BLE001
            continue
        tot = 0.0
        n = 0
        spreads = []
        for _k, v in (d.get("folds") or {}).items():
            vals = _rows(v)
            if not vals:
                continue
            n += 1
            tot += max(vals)
            if len(vals) >= 2:
                spreads.append(max(vals) - min(vals))
        if n < min_folds:
            continue
        avg = tot / n
        med = st.median(spreads) if spreads else 0.0
        out.append({"name": name, "folds": n, "total": tot, "avg": avg,
                    "noise": med, "ratio": (med / abs(avg)) if avg else None})
    return out


def ensemble_probe(pattern: str, min_folds: int) -> list[dict]:
    """Что дал бы АНСАМБЛЬ вместо выбора одного чемпиона.

    Не статистический трюк: три конфига, развёрнутые одновременно по 1/3
    объёма, дают на фолде именно СРЕДНЕЕ их результатов - это реально
    разворачиваемая позиция, а не пересчёт отчёта. Поэтому вопрос не
    "красивее ли среднее", а "что происходит с ХУДШИМ ФОЛДОМ": ансамбль
    обязан платить за снижение разброса срезанным верхом, и если при этом
    он не улучшает хвост, смысла в нём нет.

    Сравниваются три правила на одних и тех же данных:
      чемпион  - is_top[0] (deploy-честно, как сейчас)
      лучший   - max по OOS (оптимистично, задним числом)
      ансамбль - среднее топ-N
    """
    out = []
    for p in sorted(_glob.glob(os.path.join(pattern, "wf_state.json"))):
        name = os.path.basename(os.path.dirname(p))
        try:
            raw = open(p, "rb").read()
            if not raw.strip(b"\x00 \t\r\n"):
                continue
            d = json.loads(raw.decode("utf-8"))
        except Exception:                   # noqa: BLE001
            continue
        champ_s = best_s = ens_s = 0.0
        champ_w = best_w = ens_w = None
        n = 0
        for _k, v in (d.get("folds") or {}).items():
            vals = _rows(v)
            if not vals:
                continue
            cid = (v.get("is_top") or [{}])[0].get("run_id")
            crow = next((r for r in (v.get("oos_rows") or [])
                         if r.get("run_id") == cid and r.get("error") is None), None)
            if crow is None:
                continue                    # без чемпиона фолд не deploy-честен
            n += 1
            c = crow.get("oos_net_liq") or 0.0
            b = max(vals)
            e = sum(vals) / len(vals)
            champ_s += c
            best_s += b
            ens_s += e
            champ_w = c if champ_w is None else min(champ_w, c)
            best_w = b if best_w is None else min(best_w, b)
            ens_w = e if ens_w is None else min(ens_w, e)
        if n < min_folds:
            continue
        out.append({"name": name, "folds": n,
                    "champ": champ_s, "best": best_s, "ens": ens_s,
                    "champ_w": champ_w, "best_w": best_w, "ens_w": ens_w})
    return out


def rank_test(pattern: str) -> dict:
    """Несёт ли РАНГ ПО IS хоть какую-то информацию об OOS.

    Вопрос, на котором держится весь отбор: мы выбираем конфиг №1 по
    обучающему окну и разворачиваем ЕГО. Если №1 вне выборки не лучше №3,
    то ранжирование не работает, и концентрироваться в одном конфиге
    нечем оправдать.

    Сравнение идёт ВНУТРИ фолда, поэтому разница периодов (какие-то куски
    рынка просто легче) сокращается сама. Пары берутся по всем прогонам
    сразу - вопрос методологический, а не про конкретный символ.
    """
    import math

    diffs, r1, ens = [], [], []
    wins = losses = ties = 0
    for p in sorted(_glob.glob(os.path.join(pattern, "wf_state.json"))):
        try:
            raw = open(p, "rb").read()
            if not raw.strip(b"\x00 \t\r\n"):
                continue
            d = json.loads(raw.decode("utf-8"))
        except Exception:                   # noqa: BLE001
            continue
        for _k, v in (d.get("folds") or {}).items():
            pairs = {r["run_id"]: r for r in (v.get("oos_rows") or [])
                     if r.get("error") is None}
            top = [t.get("run_id") for t in (v.get("is_top") or [])][:3]
            vals = [pairs[t]["oos_net_liq"] for t in top
                    if t in pairs and pairs[t].get("oos_net_liq") is not None]
            if len(vals) != 3:
                continue
            diffs.append(vals[0] - vals[2])
            r1.append(vals[0])
            ens.append(sum(vals) / 3)
            if vals[0] > vals[2]:
                wins += 1
            elif vals[0] < vals[2]:
                losses += 1
            else:
                ties += 1
    if not diffs:
        return {}
    n = len(diffs)
    mean = sum(diffs) / n
    sd = st.pstdev(diffs)
    se = sd / math.sqrt(n) if n > 1 else 0.0
    return {"n": n, "wins": wins, "losses": losses, "ties": ties,
            "mean": mean, "median": st.median(diffs), "sd": sd, "se": se,
            "t": (mean / se) if se else 0.0,
            "champ_sum": sum(r1), "ens_sum": sum(ens),
            "champ_worst": min(r1), "ens_worst": min(ens),
            "champ_sd": st.pstdev(r1), "ens_sd": st.pstdev(ens)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--glob", default="run_catalog/*")
    ap.add_argument("--min-folds", type=int, default=3)
    ap.add_argument("--ensemble", action="store_true",
                    help="что дал бы ансамбль топ-N вместо одного чемпиона")
    ap.add_argument("--rank-test", action="store_true",
                    help="несёт ли ранг по IS информацию об OOS (внутри фолда, "
                         "по всем прогонам сразу)")
    a = ap.parse_args()

    if a.rank_test:
        r = rank_test(a.glob)
        if not r:
            raise SystemExit("нет фолдов с полной тройкой")
        print(f"фолдов с полной тройкой: {r['n']}")
        print(f"чемпион по IS обошёл третье место вне выборки: {r['wins']}")
        print(f"чемпион ПРОИГРАЛ третьему месту:               {r['losses']}"
              + (f" (ничьих {r['ties']})" if r["ties"] else ""))
        share = 100 * r["wins"] / max(r["wins"] + r["losses"], 1)
        print(f"доля побед чемпиона: {share:.0f}%")
        print(f"\nразность (чемпион - третье): среднее {r['mean']:+.1f}, "
              f"медиана {r['median']:+.1f}, разброс {r['sd']:.0f}")
        print(f"стандартная ошибка {r['se']:.1f}  ->  t = {r['t']:.2f}")
        if abs(r["t"]) < 2:
            print("ВЫВОД: ранг по IS НЕ ОТЛИЧИМ от случайного - выбирая конфиг №1, "
                  "мы не выбираем ничего.")
            print("       Тогда концентрация в одном конфиге ничем не оправдана, и "
                  "распределение по тройке - не трюк отчётности, а верное решение "
                  "при измеренном отсутствии информации.")
        else:
            print("ВЫВОД: ранг по IS несёт сигнал - концентрация в чемпионе оправдана.")
        print(f"\nна тех же фолдах:      {'чемпион':>12} {'ансамбль':>12}")
        print(f"  сумма             {r['champ_sum']:>12.0f} {r['ens_sum']:>12.0f}")
        print(f"  худший фолд       {r['champ_worst']:>12.0f} {r['ens_worst']:>12.0f}")
        print(f"  разброс по фолдам {r['champ_sd']:>12.0f} {r['ens_sd']:>12.0f}")
        return 0

    if a.ensemble:
        rows = ensemble_probe(a.glob, a.min_folds)
        if not rows:
            raise SystemExit("подходящих прогонов не найдено")
        print(f"{'прогон':<24} {'фолд':>4} | {'СУММА: чемп':>11} {'ансамбль':>9} "
              f"{'дельта':>8} | {'ХУДШИЙ: чемп':>12} {'ансамбль':>9} {'дельта':>8}")
        better_tail = worse_tail = 0
        for r in rows:
            dt = r["ens"] - r["champ"]
            dw = r["ens_w"] - r["champ_w"]
            better_tail += dw > 0
            worse_tail += dw < 0
            print(f"{r['name']:<24} {r['folds']:>4} | {r['champ']:>11.0f} {r['ens']:>9.0f} "
                  f"{dt:>+8.0f} | {r['champ_w']:>12.0f} {r['ens_w']:>9.0f} {dw:>+8.0f}")
        print()
        print(f"худший фолд УЛУЧШИЛСЯ у {better_tail} прогонов, УХУДШИЛСЯ у {worse_tail} "
              f"из {len(rows)}")
        print("читать по ХВОСТУ, не по сумме: ансамбль обязан срезать верх, и оправдан "
              "только если взамен поднимает худший фолд.")
        return 0

    rows = census(a.glob, a.min_folds)
    if not rows:
        raise SystemExit("подходящих прогонов не найдено")

    rows.sort(key=lambda r: (r["ratio"] is None, -(r["ratio"] or 0)))
    print(f"{'прогон':<24} {'фолдов':>6} {'сумма':>9} {'ср/фолд':>9} "
          f"{'шум(мед)':>9} {'шум/сигн':>9}")
    for r in rows:
        ratio = f"{r['ratio']:.1f}x" if r["ratio"] is not None else "-"
        print(f"{r['name']:<24} {r['folds']:>6} {r['total']:>9.0f} {r['avg']:>9.0f} "
              f"{r['noise']:>9.0f} {ratio:>9}")

    ratios = [r["ratio"] for r in rows if r["ratio"] is not None]
    over = [r for r in rows if (r["ratio"] or 0) >= 1.0]
    print()
    print(f"медианное шум/сигнал: {st.median(ratios):.1f}x")
    print(f"прогонов, где шум НЕ МЕНЬШЕ сигнала: {len(over)} из {len(rows)}")
    if over:
        print("в этих прогонах пофолдовая цифра не выдерживает вывода вида "
              "'X помогает', если эффект X меньше собственного разброса тройки.")
    print("\nчто это НЕ значит: что результаты неверны. Значит - что погрешность "
          "у них шире, чем когда-либо приводилась, и сравнивать надо репликами "
          "(scripts/t26_control_run.ps1), а не одиночными прогонами.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
