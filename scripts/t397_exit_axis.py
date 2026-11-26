# -*- coding: utf-8 -*-
"""T-397: все рычаги ВЫХОДА - одна ось? Мерить величину, а не ручки.

ЗАЧЕМ. За 20-21.09 три поля сказали одно: всё, что заставляет глубокую
корзину выходить ДЕШЕВЛЕ, стоит денег. Но каждое мерило СВОЕЙ ручкой -
возрастом (T-362), долей сжатия цели (T-362/T-365), ярусной поправкой
(T-390, T-393). Пока ручки мерили порознь, вердикты выглядели
несвязанными, и один был прочитан задом наперёд.

ОБЩАЯ ВЕЛИЧИНА, названная числом: СДВИГ ЦЕЛИ ВЫХОДА НА ГЛУБИНЕ, в пипсах,
на опорном колене. Всё остальное - разные способы её подвинуть.

    dT(k) = цель_руки(k) - цель_контроля(k),  усреднённо по ЖИВЫМ сторонам

ПРЯМАЯ СВЕРКА ДВУХ НЕЗАВИСИМЫХ ПРОГОНОВ, И ЭТО ГЛАВНОЕ ЗДЕСЬ. Рука
flat100 из T-390 зануляет поправку, то есть равна d = -corr. Значит на
ноге, где поправка равна -1, flat100 и рука dp1 из T-393 - ОДИН И ТОТ ЖЕ
КОНФИГ, посчитанный в двух разных прогонах в разное время. Их деньги
обязаны совпасть. Не совпадут - один из прогонов неверен, и никакая ось
не спасёт. Эта сверка стоит ноль и делается первой.

ЧТО ПРОВЕРЯЕТСЯ ДАЛЬШЕ: ложатся ли вердикты полей на ОДНУ кривую
"сдвиг цели против доход/пол". Если да - ручки эквивалентны и закон один.
Если каждое поле даёт свою кривую - ручки НЕ эквивалентны, и это тоже
результат, который надо назвать, а не замести.

ЧЕГО ЭТА ОСЬ НЕ ОХВАТЫВАЕТ, сказано сразу: закрытие ПО ВОЗРАСТУ не есть
сдвиг цели вовсе - оно закрывает по любой цене, и на эту ось не ложится
по построению. Сжатие цели работает во ВРЕМЕНИ, а не в глубине, поэтому
его сдвиг зависит от возраста корзины и на общей оси представим только
условно. Об этом в отчёте сказано отдельной строкой.

    python -X utf8 scripts/t397_exit_axis.py --self-test
    python -X utf8 scripts/t397_exit_axis.py
"""
from __future__ import annotations

import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t362_surrender_sweep as T362            # noqa: E402
import t379_resolution_sweep as T379           # noqa: E402
import t390_tier_flat as T390                  # noqa: E402
import t393_deep_target_band as T393           # noqa: E402

#: опорное колено, на котором меряется сдвиг цели. Десятое - там, где
#: корзины реально живут: глубже десяти доходит меньше процента, мельче
#: четырёх ярус у большинства ног ещё не включился.
REF_KNEE = 10
#: совпадение денег у одинаковых конфигов из разных прогонов
SAME_TOL = 0.005


def dT(base: dict, arm: dict, k: int = REF_KNEE) -> float:
    """Сдвиг цели выхода на колене k, в пипсах, по ЖИВЫМ сторонам."""
    vals = []
    for side in ("buy", "sell"):
        if not T390.tier_of(base, side)["live"]:
            continue
        vals.append(T379.tp_target(arm, side, k) - T379.tp_target(base, side, k))
    return sum(vals) / len(vals) if vals else 0.0


def leg_points(symbol: str, profile: str = "robo") -> list:
    """Точки оси: (поле, рука, сдвиг цели, доход/пол против контроля)."""
    from edge_columns import card_cycles, edge_metrics
    base = T362.base_config(symbol, profile)
    out = []
    for field, cat_fn, jobs_fn in (("T-390", T390.catalog, T390.jobs_for),
                                   ("T-393", T393.catalog, T393.jobs_for)):
        cat = cat_fn(symbol, profile)
        if not os.path.isdir(cat):
            continue
        rows = T362._rows(cat)
        arms = jobs_fn(symbol, profile)
        got = {n: (m, card_cycles(c)) for n, m, c in rows if n in arms}
        if "control" not in got:
            continue

        def money(nm):
            m, cyc = got[nm]
            e = edge_metrics(m, cyc, DATE_TO_)
            fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
            return e["liquidation"], fl

        ci, cf = money("control")
        for nm in sorted(got):
            if nm == "control" or nm.startswith("lot_x"):
                continue
            i, f = money(nm)
            out.append({"field": field, "symbol": symbol, "arm": nm,
                        "dT": dT(base, arms[nm]), "inc": i, "floor": f,
                        "ratio": (i / f) / (ci / cf) if ci else float("nan")})
    return out


DATE_TO_ = T362.DATE_TO


def report(profile: str = "robo") -> int:
    import leg_or_law as LOL
    import rank_signal as RS
    legs = sorted(set(T393.LEGS) | set(T390.LEGS) | set(T390.DONE_IN_T388))
    pts, skipped = [], []
    for sym in legs:
        try:
            pts += leg_points(sym, profile)
        except SystemExit:
            skipped.append(sym)
        except Exception as e:
            skipped.append("%s(%r)" % (sym, e))
    if not pts:
        print("[t397] точек нет")
        return 1

    L = []
    A = L.append
    A("T-397 ОДНА ЛИ ОСЬ У РЫЧАГОВ ВЫХОДА: сдвиг цели на колене %d" % REF_KNEE)
    A("Общая величина - СДВИГ ЦЕЛИ ВЫХОДА НА ГЛУБИНЕ в пипсах, усреднённый по")
    A("ЖИВЫМ сторонам. Все ручки - разные способы её подвинуть.")
    if skipped:
        A("не прочлось: %s" % ", ".join(skipped[:6]))
    A("")

    # --- 1. СВЕРКА ДВУХ ПРОГОНОВ НА ОДИНАКОВЫХ КОНФИГАХ ------------------
    A("СВЕРКА ДВУХ НЕЗАВИСИМЫХ ПРОГОНОВ. flat100 зануляет поправку, то есть")
    A("равна d = -corr. Где эти руки совпадают по сдвигу цели, они суть ОДИН")
    A("конфиг, посчитанный дважды в разное время, и деньги обязаны совпасть.")
    A("   %-9s %-9s %-9s %9s %9s %9s %s"
      % ("нога", "T-390", "T-393", "сдвиг", "дп 390", "дп 393", "сходится"))
    by = {}
    for p in pts:
        by.setdefault(p["symbol"], []).append(p)
    same_ok = same_tot = 0
    for sym in sorted(by):
        a390 = [p for p in by[sym] if p["field"] == "T-390"]
        a393 = [p for p in by[sym] if p["field"] == "T-393"]
        for x in a390:
            for y in a393:
                if abs(x["dT"] - y["dT"]) > 1e-9:
                    continue
                same_tot += 1
                rel = abs(x["ratio"] - y["ratio"]) / max(abs(y["ratio"]), 1e-9)
                ok = rel <= SAME_TOL
                same_ok += 1 if ok else 0
                A("   %-9s %-9s %-9s %9.1f %9.3f %9.3f %s"
                  % (sym, x["arm"], y["arm"], x["dT"], x["ratio"], y["ratio"],
                     "ДА" if ok else "НЕТ (%.1f%%)" % (100 * rel)))
    if same_tot:
        A("   СОШЛОСЬ %d из %d пар одинаковых конфигов." % (same_ok, same_tot))
        if same_ok < same_tot:
            A("   РАСХОЖДЕНИЕ ЗНАЧИТ, ЧТО ОДИН ИЗ ПРОГОНОВ НЕВЕРЕН, и ось на")
            A("   таких ногах не строится, пока это не объяснено.")
    else:
        A("   (пар одинаковых конфигов не нашлось: поправки не совпали)")
    A("")

    # --- 2. ЛОЖАТСЯ ЛИ ПОЛЯ НА ОДНУ КРИВУЮ -------------------------------
    A("ЛОЖАТСЯ ЛИ ПОЛЯ НА ОДНУ КРИВУЮ: связь сдвига цели с доход/пол,")
    A("посчитанная ОТДЕЛЬНО по каждому полю и вместе:")
    A("   %-10s %6s %9s %s" % ("поле", "точек", "rho", "читать"))
    for field in ("T-390", "T-393", "вместе"):
        sel = pts if field == "вместе" else [p for p in pts if p["field"] == field]
        sel = [p for p in sel if p["ratio"] == p["ratio"]]
        if len(sel) < 4:
            continue
        r = RS.spearman([p["dT"] for p in sel], [p["ratio"] for p in sel])
        A("   %-10s %6d %9.3f %s"
          % (field, len(sel), r,
             "дороже выход - больше денег" if r > 0 else "дороже выход - меньше"))
    A("   ЕСЛИ ПОЛЯ ЛОЖАТСЯ НА ОДНУ КРИВУЮ, их rho близки и совпадают со")
    A("   сводной. Разные знаки значат, что ручки НЕ эквивалентны.")
    A("")

    # --- 3. ЗНАК ПО НОГАМ НА ОБЩЕЙ ОСИ -----------------------------------
    A("ЗНАК ПО НОГАМ НА ОБЩЕЙ ОСИ: для каждой ноги берём ближайшую руку,")
    A("которая цель УДЕШЕВИЛА (сдвиг ниже нуля), и смотрим, проиграла ли она.")
    eff = {}
    for sym, ps in by.items():
        cheap = [p for p in ps if p["dT"] < 0 and p["ratio"] == p["ratio"]]
        if not cheap:
            continue
        p = max(cheap, key=lambda x: x["dT"])       # ближайшая к нулю снизу
        eff[sym] = 1.0 - p["ratio"]                 # больше нуля = проиграла
    if eff:
        v = LOL.judge(eff, material=0.10, name="удешевление выхода, общая ось")
        A("   ног %d, проиграло %d, p(знак) %.4f, доля сильнейшей %.3f при"
          % (v["n_legs"], v["pos"], v["p_sign"], v["share_top"]))
        A("   равномерной %.3f, p без сильнейшей %s"
          % (v["uniform"], "-" if v["p_without_top"] != v["p_without_top"]
             else "%.4f" % v["p_without_top"]))
        A("   ВЕРДИКТ: %s" % v["verdict"])
    A("")
    A("ЧЕГО ЭТА ОСЬ НЕ ОХВАТЫВАЕТ, и это сказано, а не заметено: закрытие ПО")
    A("ВОЗРАСТУ (T-362) не есть сдвиг цели вовсе - оно закрывает по ЛЮБОЙ цене,")
    A("и на эту ось не ложится по построению. Сжатие цели работает во ВРЕМЕНИ,")
    A("а не в глубине: его сдвиг зависит от возраста корзины, и на общей оси он")
    A("представим только условно. Поэтому здесь сведены ДВА поля из четырёх, и")
    A("утверждение о единстве закона ограничено ими.")

    text = "\n".join(L)
    out = os.path.join(ROOT, "docs", "reports", "T397_exit_axis.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    print(text)
    print("[t397] ->", out)
    return 0


def self_test() -> int:
    ok = True
    base = {
        "take_proffit_base_pips_buy": 3, "take_proffit_base_pips_sell": 35,
        "take_proffit_level1_base_buy": 2, "take_proffit_level1_base_sell": 0,
        "take_proffit_level1_corr_base_buy": -1,
        "take_proffit_level1_corr_base_sell": -1,
        "take_proffit_level2_base_buy": 0, "take_proffit_level2_base_sell": 0,
        "take_proffit_level2_corr_base_buy": 0, "take_proffit_level2_corr_base_sell": 0,
        "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15,
    }
    # 1. flat100 при поправке -1 равна d=+1 - ЭТО И ЕСТЬ основание сверки
    import t388_reach_band as T388
    flat = T388.flat_tier(base)
    d_up = T393.shift_corr(base, 1)
    if abs(dT(base, flat) - dT(base, d_up)) > 1e-9:
        print("САМОТЕСТ 1 ПРОВАЛ: flat100 и d=+1 дали разный сдвиг",
              dT(base, flat), dT(base, d_up))
        ok = False
    # и сдвиг обязан быть ПОЛОЖИТЕЛЬНЫМ: убрали отрицательную поправку
    if dT(base, flat) <= 0:
        print("САМОТЕСТ 1b ПРОВАЛ: снятие отрицательной поправки не подорожало")
        ok = False
    # 2. а при поправке +2 flat100 равна d=-2, и сдвиг ОТРИЦАТЕЛЕН
    pos = dict(base)
    pos["take_proffit_level1_corr_base_buy"] = 2
    if dT(pos, T388.flat_tier(pos)) >= 0:
        print("САМОТЕСТ 2 ПРОВАЛ: снятие положительной поправки не подешевело")
        ok = False
    if abs(dT(pos, T388.flat_tier(pos)) - dT(pos, T393.shift_corr(pos, -2))) > 1e-9:
        print("САМОТЕСТ 2b ПРОВАЛ: flat100 не равна d=-corr при corr=+2")
        ok = False
    # 3. МЁРТВАЯ сторона в сдвиг не входит: у sell порог ноль
    only_buy = dT(base, T393.shift_corr(base, 1))
    if abs(only_buy - 1.0 * (REF_KNEE + 1 - 2)) > 1e-9:
        print("САМОТЕСТ 3 ПРОВАЛ: сдвиг считает мёртвую сторону", only_buy)
        ok = False
    # 4. ПОДСАЖЕННАЯ ПОЛОМКА: ось обязана быть ЗНАКОВОЙ, а не модульной -
    #    иначе удешевление и удорожание слились бы в одну точку
    if dT(base, T393.shift_corr(base, -1)) >= 0:
        print("САМОТЕСТ 4 ПРОВАЛ: удешевление дало неотрицательный сдвиг")
        ok = False
    # 5. нулевая прибавка не двигает ось
    if abs(dT(base, T393.shift_corr(base, 0))) > 1e-9:
        print("САМОТЕСТ 5 ПРОВАЛ: нулевая прибавка сдвинула цель")
        ok = False
    print("САМОТЕСТ T-397:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    return self_test() if a.self_test else report(a.profile)


if __name__ == "__main__":
    raise SystemExit(main())
