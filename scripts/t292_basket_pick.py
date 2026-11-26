# -*- coding: utf-8 -*-
"""Какой состав даёт нужный доход при наименьшем депозите - перебором, а не на глаз.

ЗАЧЕМ (остаток T-292, 14.09.2026). Вопрос оператора был про 250 долларов в месяц.
Десятка ног даёт 1 522 в месяц при депозите 27 695 - это 5.5% в месяц, ВЫШЕ порога
разорения 4.5%, а уменьшить лот нельзя: он уже на минимуме брокера (стена T-286). Значит
целевой доход задаётся ВЫБОРОМ СОСТАВА, и выбор этот надо не угадывать, а перебрать: у
десяти ног всего 1 023 состава, и каждый считается точно.

ЧТО СЧИТАЕТСЯ ДЛЯ КАЖДОГО СОСТАВА:
  * ДЕПОЗИТ - максимум по часам всех окон от (SO x маржа состава - плавающая состава),
    то есть обе половины сразу, как в t292_margin_at_leverage; маржа пересчитана на
    целевое плечо, плечо корпуса прочитано из карточки;
  * ДОХОД - медиана по окнам от суммы доходов ног В ТОМ ЖЕ окне (а не сумма медиан:
    ноги проваливаются не одновременно, и сумма медиан завышает);
  * НОРМА СНЯТИЯ - доход, делённый на депозит с запасом покрытия. Порог разорения
    измерен отдельно (p* = r/L): при снятии 4.5% в месяц одно разорение на ~18 месяцев.

ОТВЕТ - НЕ ОДИН СОСТАВ, А ФРОНТ: для каждого целевого дохода самый дешёвый состав,
который его даёт, оставаясь в безопасной норме снятия.

    python -X utf8 scripts/t292_basket_pick.py --legs AUDCAD,EURUSD,USDCAD --lev 40
    python -X utf8 scripts/t292_basket_pick.py --target 250 --cover 4 --withdraw 2.5
    python -X utf8 scripts/t292_basket_pick.py --self-test
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT = os.path.join(ROOT, "docs", "reports", "T292_basket_pick.txt")
STOP_OUT_PCT = 0.50
RUIN_PCT_MONTH = 4.5


def masks(n):
    """Все непустые подмножества n ног как матрица (составов x ног) из 0 и 1."""
    import numpy as np
    out = np.zeros((2 ** n - 1, n), dtype=np.float64)
    for i in range(1, 2 ** n):
        for b in range(n):
            if i & (1 << b):
                out[i - 1, b] = 1.0
    return out


def independent_floors(win_float):
    """Сколько РАЗНЫХ значений пола стоит за этими окнами.

    ЗАЧЕМ ЭТО ПЕЧАТАЕТСЯ РЯДОМ С ДЕПОЗИТОМ (15.09). Пол задаётся редким глубоким
    эпизодом, а 24-месячные окна с шагом в неделю перекрываются на 99%: один эпизод
    попадает в десятки окон и считается заново каждым. Замер по робо: 111 окон дают
    от ТРЁХ (AUDCAD) до ОДИННАДЦАТИ (EURGBP) разных значений пола, у GBPUSD вообще
    одно. Депозит, посчитанный по такому корпусу, опирается на единицы событий - и
    число окон рядом с ним убеждает сильнее, чем вправе."""
    import numpy as np
    seen = set()
    for f in win_float:
        try:
            seen.add(round(float(np.min(np.sum(f, axis=0))), 2))
        except (ValueError, TypeError):
            continue
    return len(seen)


def need_and_income(win_margin, win_float, win_income, B, k, stop_out=STOP_OUT_PCT):
    """(депозит по составам, доход по составам) одним проходом по окнам.

    ПОЧЕМУ МАТРИЧНО: составов 1 023, окон 111, часов под 18 000 - перебор в питоне это
    миллиарды операций, а одно умножение (составы x ноги) на (ноги x часы) считает все
    составы окна разом."""
    import numpy as np
    need = np.zeros(B.shape[0], dtype=np.float64)
    inc_rows = []
    for m, f, inc in zip(win_margin, win_float, win_income):
        g = stop_out * k * m - f                 # (ноги x часы): требование в каждый час
        need = np.maximum(need, (B @ g).max(axis=1))
        inc_rows.append(B @ inc)
    return need, np.median(np.array(inc_rows), axis=0)


def judge(need, income, cover, withdraw_pct, target):
    """Депозит состава = max(покрытие пола-и-маржи, депозит под норму снятия).

    ДВА ТРЕБОВАНИЯ, И БЕРЁТСЯ БОЛЬШЕЕ: депозит обязан пережить худший час (это
    покрытие) И выдерживать снятие, не подходя к порогу разорения. Второе часто строже:
    состав может быть дёшев по просадке и при этом давать столько, что снимать с него
    целевые деньги значит снимать двузначный процент в месяц."""
    import numpy as np
    by_cover = need * float(cover)
    by_withdraw = np.where(income > 0, target / (float(withdraw_pct) / 100.0), np.inf)
    dep = np.maximum(by_cover, by_withdraw)
    ok = income >= target
    return dep, ok, by_cover, by_withdraw


#: (независимых наблюдений пола, окон) - заполняется main перед версткой
res_independent = [0, 0]


def render(rows, legs, target, cover, withdraw_pct, lev, windows,
           near=(), near_pct=5.0):
    L = ["СОСТАВ ПОД ЦЕЛЬ %.0f ДОЛЛАРОВ В МЕСЯЦ (T-292): плечо 1:%.0f, окон %d, ног %d"
         % (target, lev, windows, len(legs)),
         "Депозит = БОЛЬШЕЕ из двух: покрытие худшего часа x%.1f и снятие %.1f%% в месяц."
         % (cover, withdraw_pct),
         "Порог разорения измерен отдельно: %.1f%% в месяц - одно разорение на ~18 мес."
         % RUIN_PCT_MONTH,
         "Доход состава - МЕДИАНА ПО ОКНАМ от суммы ног в том же окне, не сумма медиан.",
         ""]
    # ДВА РАЗНЫХ ЧИСЛА НЕ ПОД ОДНИМ СЛОВОМ (14.09): ОТДАЧА - что состав вырабатывает на
    # свой депозит, СНЯТИЕ - какую долю депозита забирает цель. Первое потолок, второе
    # решение оператора; назвав оба "снятием", таблица врала бы в обе стороны
    hdr = "%-34s %9s %10s %10s %9s %8s" % ("состав", "доход/мес", "депозит", "худший час",
                                           "отдача", "снятие")
    L += [hdr, "-" * len(hdr)]
    for r in rows:
        L.append("%-34s %9.0f %10.0f %10.0f %8.2f%% %7.2f%%"
                 % (r["legs"], r["income"], r["deposit"], r["need"],
                    100.0 * r["income"] / max(1e-9, r["deposit"]),
                    100.0 * target / max(1e-9, r["deposit"])))
    L += ["-" * len(hdr), ""]
    if res_independent[0]:
        L.append("НЕЗАВИСИМЫХ НАБЛЮДЕНИЙ ПОЛА: %d на %d окон - пол задаётся редким глубоким"
                 % (res_independent[0], res_independent[1]))
        L.append("эпизодом, а окна перекрываются на 99%, и один эпизод считается заново")
        L.append("десятками окон. Взвешивать этот депозит надо по первому числу, не по второму.")
        L.append("")
    if rows:
        b = rows[0]
        L.append("САМЫЙ ДЕШЁВЫЙ СОСТАВ, ДАЮЩИЙ ЦЕЛЬ: %s" % b["legs"])
        L.append("  депозит %.0f, доход %.0f в месяц, снятие %.2f%% в месяц"
                 % (b["deposit"], b["income"], 100.0 * target / max(1e-9, b["deposit"])))
        L.append("  худший час требует %.0f - запас к депозиту %.1f раза"
                 % (b["need"], b["deposit"] / max(1e-9, b["need"])))
    if near:
        L.append("")
        L.append("НЕДОБРАЛИ ДО ЦЕЛИ МЕНЬШЕ %.0f%% - И ЭТО ВАЖНЕЕ, ЧЕМ КАЖЕТСЯ:" % near_pct)
        for r in near[:6]:
            L.append("  %-34s доход %6.0f (не хватает %4.0f), депозит %8.0f"
                     % (r["legs"], r["income"], target - r["income"], r["deposit"]))
        cheapest = rows[0]["deposit"] if rows else float("inf")
        if near[0]["deposit"] < cheapest:
            L.append("  ВНИМАНИЕ: самый дешёвый из НЕДОБРАВШИХ дешевле победителя на %.0f%%."
                     % (100.0 * (1.0 - near[0]["deposit"] / max(1e-9, cheapest))))
            L.append("  Это не преимущество победителя, это ступенька порога. Решать,")
            L.append("  стоит ли %.0f долларов в месяц такой доплаты, оператору."
                     % (rows[0]["income"] - near[0]["income"] if rows else 0.0))
    L.append("")
    L.append("ЧИТАТЬ ТАК: ОТДАЧА - потолок состава, сколько он вырабатывает на свой")
    L.append("депозит; снимать столько НЕЛЬЗЯ. СНЯТИЕ - доля депозита, которую забирает")
    L.append("цель: выше %.1f%% в месяц начинается разорение (p* = r/L)." % RUIN_PCT_MONTH)
    return NL.join(L) + NL


def self_test():
    import numpy as np
    B = masks(3)
    assert B.shape == (7, 3), B.shape
    assert B.sum(axis=1).tolist() == [1, 1, 2, 1, 2, 2, 3]
    # ДВЕ НОГИ, ПРОВАЛИВАЮЩИЕСЯ В РАЗНЫЕ ЧАСЫ: пол состава меньше суммы полов,
    # а маржа складывается целиком - ровно то, ради чего считается по часам
    m = [np.array([[10.0, 10.0], [10.0, 10.0]])]          # ноги x часы, маржа
    f = [np.array([[-100.0, 0.0], [0.0, -80.0]])]         # провалы врозь
    inc = [np.array([50.0, 30.0])]
    B2 = masks(2)
    need, income = need_and_income(m, f, inc, B2, k=1.0)
    # состав из обеих ног - третья строка масок (1,1)
    assert abs(need[2] - (0.5 * 20.0 + 100.0)) < 1e-9, need
    assert abs(need[0] - (0.5 * 10.0 + 100.0)) < 1e-9, need
    assert income.tolist() == [50.0, 30.0, 80.0], income
    # ПЕРЕСЧЁТ ПЛЕЧА БЬЁТ ТОЛЬКО ПО МАРЖЕ
    need10, _ = need_and_income(m, f, inc, B2, k=10.0)
    assert abs(need10[2] - (0.5 * 200.0 + 100.0)) < 1e-9, need10
    # ДЕПОЗИТ - БОЛЬШЕЕ ИЗ ДВУХ ТРЕБОВАНИЙ
    dep, ok, by_cover, by_wd = judge(np.array([100.0, 1000.0]), np.array([300.0, 300.0]),
                                     cover=4.0, withdraw_pct=2.5, target=250.0)
    assert by_cover.tolist() == [400.0, 4000.0]
    assert by_wd.tolist() == [10000.0, 10000.0]      # 250 при 2.5% в месяц
    assert dep.tolist() == [10000.0, 10000.0], dep   # снятие строже покрытия
    assert ok.tolist() == [True, True]
    # СОСТАВ, НЕ ДАЮЩИЙ ЦЕЛИ, ОТСЕИВАЕТСЯ
    _, ok2, _, _ = judge(np.array([100.0]), np.array([10.0]), 4.0, 2.5, 250.0)
    assert ok2.tolist() == [False]
    txt = render([{"legs": "A+B", "income": 300.0, "deposit": 10000.0, "need": 400.0}],
                 ["A", "B"], 250.0, 4.0, 2.5, 40.0, 10)
    assert "САМЫЙ ДЕШЁВЫЙ" in txt and "A+B" in txt, txt
    # КРАЙ СТУПЕНЬКИ ПОКАЗЫВАЕТСЯ (15.09). Состав, недобравший до цели два доллара,
    # выпадает из отбора целиком, и первым встаёт куда более дорогой - читается это
    # как "состав надо менять", хотя менять нечего. Прибор обязан назвать край.
    win = [{"legs": "A+B", "income": 303.0, "deposit": 20333.0, "need": 5083.0}]
    miss = [{"legs": "A+C", "income": 248.0, "deposit": 13963.0, "need": 3490.0}]
    txt2 = render(win, ["A", "B", "C"], 250.0, 4.0, 2.5, 40.0, 111,
                  near=miss, near_pct=5.0)
    assert "НЕДОБРАЛИ ДО ЦЕЛИ" in txt2 and "A+C" in txt2, txt2
    assert "ступенька порога" in txt2, txt2
    assert "не хватает" in txt2, txt2
    # БЕЗ БЛИЗКИХ ПРОМАХОВ раздела нет вовсе - лишнего шума прибор не производит
    assert "НЕДОБРАЛИ ДО ЦЕЛИ" not in render(win, ["A", "B"], 250.0, 4.0, 2.5, 40.0, 111)
    # ПРОМАХ ДОРОЖЕ ПОБЕДИТЕЛЯ - предупреждения нет, потому что ступенька тут ни при чём
    dear = [{"legs": "A+D", "income": 249.0, "deposit": 30000.0, "need": 7500.0}]
    txt3 = render(win, ["A", "B", "D"], 250.0, 4.0, 2.5, 40.0, 111, near=dear)
    assert "НЕДОБРАЛИ ДО ЦЕЛИ" in txt3 and "ступенька порога" not in txt3, txt3
    # ЧИСЛО НЕЗАВИСИМЫХ НАБЛЮДЕНИЙ ПОЛА ПЕЧАТАЕТСЯ РЯДОМ С ДЕПОЗИТОМ (15.09): окна
    # перекрываются на 99%, и один глубокий эпизод считается заново десятками окон
    assert independent_floors([np.array([[-100.0, 0.0]]),
                               np.array([[-100.0, 0.0]]),
                               np.array([[-70.0, 0.0]])]) == 2
    assert independent_floors([]) == 0
    res_independent[0], res_independent[1] = 3, 111
    txt2 = render([{"legs": "A+B", "income": 300.0, "deposit": 10000.0, "need": 400.0}],
                  ["A", "B"], 250.0, 4.0, 2.5, 40.0, 111)
    assert "НЕЗАВИСИМЫХ НАБЛЮДЕНИЙ ПОЛА: 3 на 111 окон" in txt2, txt2
    res_independent[0], res_independent[1] = 0, 0
    print("самопроверка t292_basket_pick: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--legs", default="AUDCAD,AUDNZD,EURCAD,EURCHF,EURGBP,"
                                      "EURUSD,GBPCHF,GBPUSD,NZDUSD,USDCAD")
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--months", type=int, default=24)
    ap.add_argument("--lev", type=float, default=40.0)
    ap.add_argument("--target", type=float, default=250.0, help="доход в месяц, доллары")
    ap.add_argument("--near-pct", type=float, default=5.0,
                    help="показывать составы, недобравшие до цели меньше этой доли "
                         "процентов: цель это ступенька, и рядом с ней сравнение "
                         "составов по депозиту обманывает")
    ap.add_argument("--cover", type=float, default=4.0, help="во сколько раз покрыть худший час")
    ap.add_argument("--withdraw", type=float, default=2.5, help="норма снятия, %% в месяц")
    ap.add_argument("--top", type=int, default=12, help="сколько составов показать")
    ap.add_argument("--top-starts", type=int, default=0)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    import numpy as np
    from python_bridge.catalog import cardfile
    import t260_daily_runner as dr
    import t292_margin_at_leverage as t292
    dr.PROFILE, dr.MONTHS_USED = a.profile, a.months
    legs = [s.strip().upper() for s in a.legs.split(",") if s.strip()]
    if len(legs) > 16:
        print("ног больше 16 - перебор составов не влезет в память"); return 1
    files = {}
    for s in legs:
        cat = dr.catalog_dir(s, a.profile, a.months)
        files[s] = dict((os.path.basename(p).split(".")[0], p)
                        for p in (glob.glob(os.path.join(cat, "d*.json"))
                                  + glob.glob(os.path.join(cat, "d*.json.gz"))))
    common = sorted(set.intersection(*[set(files[s]) for s in legs])) if legs else []
    if a.top_starts:
        common = common[:a.top_starts]
    if not common:
        print("общих стартов у %s нет" % ",".join(legs)); return 1
    print("общих стартов %d, ног %d, составов %d"
          % (len(common), len(legs), 2 ** len(legs) - 1), flush=True)
    lev_from = [None]
    WM, WF, WI = [], [], []
    for i, name in enumerate(common):
        per_h, inc = [], []
        for s in legs:
            c = cardfile.read_json(files[s][name])
            if lev_from[0] is None:
                lev_from[0] = t292.card_leverage(c)
            per_h.append(t292.hourly_margin_and_float(c))
            # ДОХОД ЛИКВИДАЦИОННЫЙ, А НЕ ЗАКРЫТЫЙ (T-315, 15.09.2026). objective.py:14-21
            # зовёт net_profit НЕ ТОЙ величиной: висящая корзина в неё не входит вовсе.
            # Здесь это особенно дорого: состав корзины выбирается по ДОХОДУ на единицу
            # депозита, и нога с незакрытым убытком выглядела бы выгоднее той, что тот
            # же убыток зафиксировала. Карточка без поля роняет прогон, а не молча
            # подставляет ноль: состав, посчитанный на смеси величин, хуже отсутствия.
            met = (c.get("payload") or {}).get("metrics") or {}
            if met.get("net_profit_liquidation") is None:
                raise SystemExit(
                    "карточка %s без net_profit_liquidation: состав корзины нельзя "
                    "считать на смеси величин (T-315)" % files[s][name])
            inc.append(float(met["net_profit_liquidation"]) / float(a.months))
        hours = sorted(set().union(*[set(d) for d in per_h]))
        idx = dict((h, j) for j, h in enumerate(hours))
        M = np.zeros((len(legs), len(hours)), dtype=np.float64)
        F = np.zeros((len(legs), len(hours)), dtype=np.float64)
        for r, d in enumerate(per_h):
            for h, (mm, ff) in d.items():
                M[r, idx[h]] = mm
                F[r, idx[h]] = ff
        WM.append(M), WF.append(F), WI.append(np.array(inc))
        if (i + 1) % 10 == 0:
            print("  прочитано %d из %d" % (i + 1, len(common)), flush=True)
    B = masks(len(legs))
    k = float(lev_from[0]) / float(a.lev)
    res_independent[0] = independent_floors(WF)
    res_independent[1] = len(common)
    need, income = need_and_income(WM, WF, WI, B, k)
    dep, ok, _, _ = judge(need, income, a.cover, a.withdraw, a.target)
    order = np.argsort(dep)
    rows = []
    near = []
    for j in order:
        if not ok[j]:
            # БЛИЗКИЕ ПРОМАХИ СОБИРАЮТСЯ ОТДЕЛЬНО (15.09). Цель - это СТУПЕНЬКА, и
            # рядом с ней сравнение составов по депозиту обманывает: состав, недобравший
            # два доллара из двухсот пятидесяти, выпадает из отбора ЦЕЛИКОМ, а первым в
            # таблице встаёт куда более дорогой. Я сам чуть не прочёл это как "состав
            # надо менять". Прибор обязан показывать край ступеньки, а не прятать его.
            if a.near_pct > 0 and income[j] >= a.target * (1.0 - a.near_pct / 100.0):
                near.append({"legs": "+".join(legs[b] for b in range(len(legs)) if B[j, b]),
                             "income": float(income[j]), "deposit": float(dep[j]),
                             "need": float(need[j])})
            continue
        if len(rows) < a.top:
            rows.append({"legs": "+".join(legs[b] for b in range(len(legs)) if B[j, b]),
                         "income": float(income[j]), "deposit": float(dep[j]),
                         "need": float(need[j])})
        # ПРОХОД НЕ ОБРЫВАЕТСЯ НА ЗАПОЛНЕННОЙ ТАБЛИЦЕ: близкие промахи собираются
        # по всему перебору, иначе край ступеньки виден лишь случайно - ровно та
        # ошибка, ради которой этот раздел и заведён.
        if len(rows) >= a.top and len(near) >= a.top:
            break
    near.sort(key=lambda r: r["deposit"])
    near = near[:a.top]
    txt = render(rows, legs, a.target, a.cover, a.withdraw, a.lev, len(common),
                 near=near, near_pct=a.near_pct)
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    io.open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8",
            newline="\n").write(json.dumps(
                {"target": a.target, "cover": a.cover, "withdraw": a.withdraw,
                 "lev": a.lev, "lev_from": lev_from[0], "windows": len(common),
                 "legs": legs, "rows": rows, "near": near,
                 "near_pct": a.near_pct}, ensure_ascii=False, indent=1))
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
