# -*- coding: utf-8 -*-
"""T-118: парный приговор двум целевым функциям ПО ФОЛДАМ, а не по одному числу.

ЗАЧЕМ. Спор 21.08 шёл по `wf_efficiency_median` - ОДНОМУ числу на кампанию,
которое само есть медиана шести. Из четырёх посчитанных значений только одно
вышло за шумовой пол T-072 (0.21-0.34): EURCAD старая 0.374, EURCAD новая
0.180, AUDUSD новая 0.304, AUDUSD старая 0.261. Два числа внутри полосы
неразличимости, и знак разницы между символами перевернулся.

Судить это одним числом - терять одиннадцать двенадцатых данных. У каждой
кампании ШЕСТЬ фолдов, и фолд - естественная единица пары: одно и то же окно,
один и тот же seed, отличается ровно целевая функция. Двенадцать парных
наблюдений вместо двух чисел, и приговор выносит ЗНАК, как везде в этом
проекте при хвосте alpha ~1.35.

ФОРМУЛА ЭФФЕКТИВНОСТИ НЕ ПЕРЕИЗОБРЕТАЕТСЯ. Она взята дословно из
walk_forward.py:928 - медиана по топ-K отношения oos_recf/is_recf внутри
фолда. Своя копия здесь означала бы, что судья и прогон меряют разное, и
разницу списали бы на метрику.

    python -X utf8 scripts/t118_judge.py EURCAD AUDUSD
    python -X utf8 scripts/t118_judge.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from ab_stability import binom_two_sided  # noqa: E402

#: Полоса неразличимости, измеренная T-072 на шести фолдах. Не порог решения,
#: а напоминание: величина внутри неё не отличается от шума.
NOISE_FLOOR = (0.21, 0.34)


def fold_ratio(fold: dict):
    """Эффективность ОДНОГО фолда - дословно как в walk_forward.py:928.

    Медиана по топ-K отношения oos_recf/is_recf. None, если у фолда нет ни
    одной пары IS-OOS: отсутствие обязано выглядеть как отсутствие, иначе
    пустой фолд подмешает в приговор ноль, которого никто не измерял.
    """
    rows = {r["run_id"]: r for r in (fold.get("oos_rows") or [])
            if r.get("error") is None}
    vals = [rows[t["run_id"]]["oos_recf"] / t["is_recf"]
            for t in (fold.get("is_top") or [])
            if t.get("run_id") in rows and t.get("is_recf")
            and rows[t["run_id"]].get("oos_recf") is not None]
    if not vals:
        return None
    vals.sort()
    n = len(vals)
    return vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2.0


def champion_net(fold: dict):
    """Честная ликвидация ЧЕМПИОНА фолда - вторая колонка приговора.

    Эффективность говорит о ПЕРЕНОСЕ, деньги о результате; метрика может
    выиграть по одному и проиграть по другому, и это надо видеть.
    """
    champ = ((fold.get("is_top") or [{}])[0] or {}).get("run_id")
    if not champ:
        return None
    for r in (fold.get("oos_rows") or []):
        if r.get("run_id") == champ and r.get("error") is None:
            v = r.get("oos_net_liq")
            return float(v) if v is not None else None
    return None


def load_state(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def pairs_for(symbol: str, root: str = ROOT) -> list:
    """Парные фолды двух плеч одного символа. Пара - ОДНО И ТО ЖЕ ОКНО."""
    new = os.path.join(root, "run_catalog", f"WF_{symbol}_NEWOBJ",
                       "wf_state.json")
    old = os.path.join(root, "run_catalog", f"WF_{symbol}_OLDOBJ",
                       "wf_state.json")
    # EURCAD посчитан 16.08 под другим именем каталога - подставляем ЯВНО, а
    # не угадыванием: молчаливая подстановка чужого прогона в парное
    # сравнение и есть способ померить разницу ядер вместо разницы метрик.
    if symbol == "EURCAD" and not os.path.exists(new):
        new = os.path.join(root, "run_catalog", "WF_EURCAD_INCPF2",
                           "wf_state.json")
    if not (os.path.exists(new) and os.path.exists(old)):
        raise SystemExit(f"{symbol}: нет пары каталогов\n  новая: {new}\n"
                         f"  старая: {old}")
    sn, so = load_state(new)["folds"], load_state(old)["folds"]
    out = []
    for key in sorted(set(sn) & set(so)):
        fn, fo = sn[key], so[key]
        if fn.get("is") != fo.get("is") or fn.get("oos") != fo.get("oos"):
            raise SystemExit(f"{symbol} {key}: ОКНА РАЗОШЛИСЬ, пара не пара\n"
                             f"  новая {fn.get('is')} -> {fn.get('oos')}\n"
                             f"  старая {fo.get('is')} -> {fo.get('oos')}")
        out.append((symbol, key, fold_ratio(fn), fold_ratio(fo),
                    champion_net(fn), champion_net(fo)))
    return out


def judge(rows: list) -> int:
    print("T-118: ПАРНЫЙ ПРИГОВОР ПО ФОЛДАМ")
    print("=" * 76)
    print(f"Полоса неразличимости T-072: {NOISE_FLOOR[0]}-{NOISE_FLOOR[1]}. "
          "Величина внутри неё от шума не отличается.")
    print()
    print(f"  {'символ':<8}{'фолд':<7}{'эфф.новая':>11}{'эфф.старая':>12}"
          f"{'знак':>6}{'net новая':>12}{'net старая':>12}{'знак':>6}")
    eff_new_wins = eff_old_wins = 0
    net_new_wins = net_old_wins = 0
    for sym, key, en, eo, nn, no in rows:
        se = sn = "-"
        if en is not None and eo is not None:
            se = "новая" if en > eo else ("старая" if eo > en else "=")
            eff_new_wins += en > eo
            eff_old_wins += eo > en
        if nn is not None and no is not None:
            sn = "новая" if nn > no else ("старая" if no > nn else "=")
            net_new_wins += nn > no
            net_old_wins += no > nn
        f = lambda v: "  нет" if v is None else f"{v:.3f}"      # noqa: E731
        g = lambda v: "     нет" if v is None else f"{v:,.0f}"  # noqa: E731
        print(f"  {sym:<8}{key:<7}{f(en):>11}{f(eo):>12}{se:>6}"
              f"{g(nn):>12}{g(no):>12}{sn:>6}")

    print()
    for name, a, b in (("ЭФФЕКТИВНОСТЬ ПЕРЕНОСА", eff_new_wins, eff_old_wins),
                       ("ДЕНЬГИ ЧЕМПИОНА", net_new_wins, net_old_wins)):
        m = a + b
        if not m:
            print(f"  {name}: сравнимых фолдов нет")
            continue
        p = binom_two_sided(a, m)
        print(f"  {name}: новая выигрывает {a} из {m}, старая {b}; "
              f"двусторонний биномиальный p = {p:.3f}")
    print()
    print("  Приговор по ЗНАКУ, а не по сумме: при хвосте alpha ~1.35 сумма -")
    print("  один розыгрыш хвоста. Пара - это ОДНО окно и одно зерно, поэтому")
    print("  единственное, чем плечи отличаются, есть целевая функция.")
    return 0


def self_test() -> int:
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print("  " + ("OK  " if cond else "СБОЙ") + " " + name
              + ("  - " + detail if detail else ""))

    f = {"is_top": [{"run_id": "a", "is_recf": 2.0},
                    {"run_id": "b", "is_recf": 4.0}],
         "oos_rows": [{"run_id": "a", "oos_recf": 1.0, "oos_net_liq": 10.0},
                      {"run_id": "b", "oos_recf": 1.0, "oos_net_liq": 20.0}]}
    check("эффективность фолда - медиана отношений",
          abs(fold_ratio(f) - 0.375) < 1e-9, str(fold_ratio(f)))
    check("чемпион - ПЕРВЫЙ в is_top, а не лучший по OOS",
          champion_net(f) == 10.0, str(champion_net(f)))

    # Нога с ошибкой не участвует ни в чём: молчаливый ноль здесь означал бы
    # приговор по данным, которых нет.
    f2 = {"is_top": [{"run_id": "a", "is_recf": 2.0}],
          "oos_rows": [{"run_id": "a", "oos_recf": 1.0, "error": "boom"}]}
    check("сломанная нога даёт отсутствие, а не ноль",
          fold_ratio(f2) is None and champion_net(f2) is None)

    check("фолд без пар даёт None",
          fold_ratio({"is_top": [], "oos_rows": []}) is None)
    check("деление на нулевой is_recf не роняет судью",
          fold_ratio({"is_top": [{"run_id": "a", "is_recf": 0.0}],
                      "oos_rows": [{"run_id": "a", "oos_recf": 1.0}]}) is None)
    print("\n" + ("САМОПРОВЕРКА ПРОЙДЕНА" if ok else "САМОПРОВЕРКА ПРОВАЛЕНА"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("symbols", nargs="*")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test or not a.symbols:
        return self_test()
    rows = []
    for s in a.symbols:
        rows += pairs_for(s.upper())
    return judge(rows)


if __name__ == "__main__":
    sys.exit(main())
