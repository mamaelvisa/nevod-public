# -*- coding: utf-8 -*-
"""T-401: КТО ТОНЕТ ВМЕСТЕ. Предельная цена капитала каждой ноги в корзине.

ОТКУДА ЗАДАЧА. [[T-400]] измерил, что потолок диверсификации задаёт не число
ног, а СОВПАДЕНИЕ их провалов: на половине окна без общего шока отдача растёт
до 16 ног, на половине с 5 августа 2024 встаёт на четырёх, и разница
объясняется долей ног, тонущих в тот же день (1 из 16 против 5 из 16).
Отсюда прямой вопрос, на который у нас нет ответа: КАКИЕ ИМЕННО ноги тонут
вместе, и сколько капитала стоит каждая из них НЕ В ОДИНОЧКУ, А В КОМПАНИИ.

ПОЧЕМУ ЭТО ДРУГАЯ ВЕЛИЧИНА, А НЕ ПЕРЕИМЕНОВАННАЯ СТАРАЯ. Одиночный доход/пол
судит ногу так, будто она торгуется одна. В корзине она стоит не свой пол, а
ПРИРАЩЕНИЕ совместного пола - сколько капитала прибавится, если её включить.
Нога с огромным одиночным полом может быть почти бесплатной, если проваливается
тогда, когда остальные в порядке; и наоборот, скромная нога может стоить всего
своего пола, если тонет ровно вместе со всеми. Это и есть ответ на вопрос
"кого держать", и он не выводится из таблицы одиночных чисел.

ЧТО СЧИТАЕТСЯ, ТРИ ВЕЛИЧИНЫ:

  1. ПОПАРНАЯ ЭКОНОМИЯ: 1 - пол(i+j) / (пол(i) + пол(j)). Ноль означает, что
     две ноги тонут в один час и вместе не дешевле, чем порознь.
  2. ПРЕДЕЛЬНАЯ ЦЕНА НОГИ: пол(вся корзина) - пол(корзина без неё). Считается
     ВЫБРАСЫВАНИЕМ ОДНОЙ (leave-one-out) - это определённая величина, но она
     НЕ АДДИТИВНА: сумма предельных цен не равна совместному полу, и складывать
     их нельзя. Говорю это здесь, потому что соблазн сложить велик.
  3. ДОХОД НА ПРЕДЕЛЬНЫЙ ДОЛЛАР: доход ноги / её предельная цена. Это
     ранжирование "кого держать в этой компании", и оно отличается от
     одиночного доход/пол настолько, насколько ноги не совпадают.

ЧЕСТНОСТЬ ОТБОРА. Порядок по предельному доходу считается на ОДНОЙ половине
окна и судится на ДРУГОЙ, обе стороны печатаются, и перед всяким выводом о
пригодности ранжирования зовётся scripts/rank_signal.py - ровно тот шаг,
который конституция требует ДО отбора, а не после.

ЗАПУСК:
    python -X utf8 scripts/t401_cosink.py --self-test
    python -X utf8 scripts/t401_cosink.py
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T401_cosink.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T401_cosink.json")

RESERVE_MULT = 1.25
MARGIN_W = 0.5


def floor_vec(w, F, M):
    """Пол корзины при включении ног по маске w. Те же формулы, что в T-399."""
    import numpy as np
    w = np.asarray(w, dtype=np.float64)
    fmin = float(np.min(w @ F)) if F.size else 0.0
    peak = float(np.max(w @ M)) if M.size else 0.0
    return RESERVE_MULT * (abs(min(0.0, fmin)) + MARGIN_W * peak)


def marginal(F, M, keep=None):
    """[предельная цена каждой ноги] - пол всей корзины минус пол без неё."""
    import numpy as np
    n = F.shape[0]
    base = np.ones(n) if keep is None else np.asarray(keep, dtype=np.float64)
    full = floor_vec(base, F, M)
    out = []
    for i in range(n):
        if base[i] <= 0:
            out.append(0.0)
            continue
        w = base.copy()
        w[i] = 0.0
        out.append(full - floor_vec(w, F, M))
    return out, full


def pair_saving(F, M, i, j):
    """1 - пол(i+j) / (пол(i) + пол(j)). Ноль - тонут вместе."""
    import numpy as np
    n = F.shape[0]
    wi, wj, wij = np.zeros(n), np.zeros(n), np.zeros(n)
    wi[i] = wj[j] = 1.0
    wij[i] = wij[j] = 1.0
    a, b = floor_vec(wi, F, M), floor_vec(wj, F, M)
    if a + b <= 0:
        return float("nan")
    return 1.0 - floor_vec(wij, F, M) / (a + b)


def run() -> tuple:
    """table:ok - таблица про ПРЕДЕЛЬНУЮ цену ноги в корзине, а не про две руки
    одного прогона: контрольной руки у неё нет по построению, сравниваются
    одиночная и предельная цена одной и той же ноги. Столбец сделок есть."""
    import numpy as np
    import costbook
    import rank_signal
    import t399_gross_summary as G
    import t400_leg_weights as W

    legs, cards, head = G.load_legs(verbose=False)
    book, window, deposit, notes = head
    names = [l["symbol"] for l in legs if not l["banned"]]
    all_months = sorted({k for l in legs for k in l["monthly"]})
    lo_all = G.month_epoch(all_months[0])
    hi_all = G.month_epoch(all_months[-1]) + 1
    mid = G.month_epoch(all_months[len(all_months) // 2])

    hours, F, M, sel = W.build_matrix(legs, names)
    syms = [l["symbol"] for l in sel]

    def inc_of(lo, hi):
        return np.array([G.income_in(l, lo, hi) for l in sel])

    L, A = [], None
    A = L.append
    A("T-401: КТО ТОНЕТ ВМЕСТЕ И СКОЛЬКО НОГА СТОИТ В КОМПАНИИ")
    A("=" * 100)
    A(costbook.header_line(cards))
    A("Окно %s..%s, ног %d, часов %d. Прогонов ноль - всё из часовых кривых."
      % (window[0], window[1], len(sel), len(hours)))
    A("")
    A("ЗАЧЕМ. Одиночный доход/пол судит ногу так, будто она торгуется одна. В")
    A("корзине она стоит не свой пол, а ПРИРАЩЕНИЕ совместного: сколько")
    A("капитала прибавится от её включения. Эти две величины совпадают ровно")
    A("настолько, насколько нога тонет вместе со всеми остальными.")
    A("")

    out = {"book": book, "window": list(window), "legs": syms, "halves": {}}

    # ------------------------------------------- предельная цена, всё окно --
    inc_all = inc_of(None, None)
    marg, full = marginal(F, M)
    solo = [floor_vec(np.eye(len(syms))[i], F, M) for i in range(len(syms))]
    A("1. ПРЕДЕЛЬНАЯ ЦЕНА НОГИ В ПОЛНОЙ КОРЗИНЕ ИЗ %d НОГ (весь период)"
      % len(syms))
    A("-" * 100)
    A("   Совместный пол всей корзины %.0f, сумма одиночных %.0f (экономия %.1f%%)."
      % (full, sum(solo), 100.0 * (1.0 - full / sum(solo))))
    A("")
    A("   %-8s %9s %9s %7s %11s %11s %8s"
      % ("нога", "одиноч", "предель", "доля", "дох/одиноч", "дох/предел", "сделок"))
    rows = []
    for i, s in enumerate(syms):
        share = marg[i] / solo[i] if solo[i] else float("nan")
        d_solo = inc_all[i] / solo[i] if solo[i] else float("nan")
        d_marg = inc_all[i] / marg[i] if marg[i] > 1e-9 else float("inf")
        tr = int(sel[i]["m"].get("trades") or 0)
        rows.append({"symbol": s, "solo": solo[i], "marginal": marg[i],
                     "share": share, "dp_solo": d_solo, "dp_marg": d_marg,
                     "income": float(inc_all[i]), "trades": tr})
        A("   %-8s %9.0f %9.0f %6.2f %11.3f %11s %8d"
          % (s, solo[i], marg[i], share, d_solo,
             ("%.3f" % d_marg) if d_marg != float("inf") else "БЕСПЛАТНА", tr))
    out["full_window"] = {"joint_floor": full, "sum_solo": float(sum(solo)),
                          "rows": rows}
    A("")
    A("   'доля' - какую часть своего одиночного пола нога стоит В КОМПАНИИ.")
    A("   Близко к 1 - нога тонет ОДНА, её никто не страхует, и она несёт")
    A("   весь свой капитал сама. Близко к 0 - её провал накрыт чужими")
    A("   спокойными часами, и она почти бесплатна.")
    A("   ПРЕДЕЛЬНЫЕ ЦЕНЫ НЕ СКЛАДЫВАЮТСЯ: их сумма %.0f против совместного"
      % sum(marg))
    A("   пола %.0f. Это свойство leave-one-out, а не ошибка счёта." % full)
    A("")

    # ----------------------------------------------- попарная экономия -----
    A("2. КТО С КЕМ ТОНЕТ: попарная экономия капитала, проценты")
    A("-" * 100)
    A("   1 - пол(пары) / (пол(i) + пол(j)). Ноль значит, что двое тонут в")
    A("   один час и вместе не дешевле, чем порознь. Чем больше, тем лучше")
    A("   пара расходится по времени.")
    A("")
    ps = np.zeros((len(syms), len(syms)))
    for i in range(len(syms)):
        for j in range(len(syms)):
            if i != j:
                ps[i, j] = 100.0 * pair_saving(F, M, i, j)
    A("   %-8s%s" % ("", "".join("%6s" % s[:6] for s in syms)))
    for i, s in enumerate(syms):
        A("   %-8s%s" % (s, "".join("%6s" % ("-" if i == j else "%.0f" % ps[i, j])
                                    for j in range(len(syms)))))
    out["pair_saving_pct"] = {syms[i]: {syms[j]: float(ps[i, j])
                                        for j in range(len(syms)) if j != i}
                              for i in range(len(syms))}
    A("")
    flat = [(ps[i, j], syms[i], syms[j]) for i in range(len(syms))
            for j in range(i + 1, len(syms))]
    flat.sort()
    A("   ХУДШИЕ ПЯТЬ ПАР (тонут вместе, диверсификации почти нет):")
    for v, a_, b_ in flat[:5]:
        A("      %-8s + %-8s экономия %.1f%%" % (a_, b_, v))
    A("   ЛУЧШИЕ ПЯТЬ ПАР (расходятся по времени):")
    for v, a_, b_ in flat[-5:][::-1]:
        A("      %-8s + %-8s экономия %.1f%%" % (a_, b_, v))
    A("")

    # -------------------------------------- переносится ли предельный ранг --
    A("3. ПЕРЕНОСИТСЯ ЛИ ПОРЯДОК ПО ПРЕДЕЛЬНОМУ ДОХОДУ")
    A("-" * 100)
    A("Порядок считается на одной половине окна и сверяется с другой. Это")
    A("шаг ПЕРЕД отбором, а не после: ранжировать позволено только при")
    A("rho выше 0.4 и drift/spread ниже 1.0.")
    A("")
    halves = {}
    for tag, lo, hi in (("A", lo_all, mid), ("B", mid, hi_all)):
        _h, Fx, Mx = W.slice_matrix(hours, F, M, lo, hi)
        mg, fl = marginal(Fx, Mx)
        ic = inc_of(lo, hi)
        halves[tag] = {"marg": mg, "floor": fl, "inc": ic,
                       "dp": [ic[i] / mg[i] if mg[i] > 1e-9 else float("nan")
                              for i in range(len(syms))]}
    a_dp = halves["A"]["dp"]
    b_dp = halves["B"]["dp"]
    good = [i for i in range(len(syms))
            if a_dp[i] == a_dp[i] and b_dp[i] == b_dp[i]]
    A("   Ног с определённой предельной ценой на ОБЕИХ половинах: %d из %d."
      % (len(good), len(syms)))
    if len(good) >= 4:
        r = rank_signal.check([a_dp[i] for i in good], [b_dp[i] for i in good],
                              name="предельный доход ноги", mode="warn")
        A("   rho %s, drift/spread %s, вердикт: %s"
          % (("%+.3f" % r["rho"]) if "rho" in r else "-",
             ("%.2f" % r["ratio"]) if r.get("ratio") is not None else "-",
             r["verdict"]))
        out["rank_signal"] = {k: v for k, v in r.items()
                              if isinstance(v, (int, float, str, bool))}
        # и тот же вопрос про ОДИНОЧНЫЙ порядок - для сравнения
        s_a = [halves["A"]["inc"][i] / solo[i] if solo[i] else float("nan")
               for i in good]
        s_b = [halves["B"]["inc"][i] / solo[i] if solo[i] else float("nan")
               for i in good]
        r2 = rank_signal.check(s_a, s_b, name="одиночный доход/пол", mode="warn")
        A("   ДЛЯ СРАВНЕНИЯ, одиночный порядок на тех же ногах: rho %s, "
          "вердикт %s" % (("%+.3f" % r2["rho"]) if "rho" in r2 else "-",
                          r2["verdict"]))
        out["rank_signal_solo"] = {k: v for k, v in r2.items()
                                   if isinstance(v, (int, float, str, bool))}
        A("")
        if "rho" in r and "rho" in r2:
            A("   ЧИТАТЬ ТАК: если предельный порядок переносится ХУЖЕ")
            A("   одиночного, значит предельная цена сильнее зависит от того,")
            A("   какой именно кризис попал в половину, - и тогда отбирать")
            A("   ноги по ней НЕЛЬЗЯ, как бы разумно она ни выглядела.")
            A("   Здесь: предельный %+.3f против одиночного %+.3f."
              % (r["rho"], r2["rho"]))
    A("")
    A("   ДВЕ ПОЛОВИНЫ ПО ОТДЕЛЬНОСТИ, доля одиночного пола в предельной цене:")
    A("   %-8s %11s %11s %11s %11s" % ("нога", "предел A", "доля A",
                                       "предел B", "доля B"))
    for i, s in enumerate(syms):
        _hA, FA, MA = W.slice_matrix(hours, F, M, lo_all, mid)
        _hB, FB, MB = W.slice_matrix(hours, F, M, mid, hi_all)
        sA = floor_vec(np.eye(len(syms))[i], FA, MA)
        sB = floor_vec(np.eye(len(syms))[i], FB, MB)
        A("   %-8s %11.0f %10.2f %11.0f %10.2f"
          % (s, halves["A"]["marg"][i],
             halves["A"]["marg"][i] / sA if sA else float("nan"),
             halves["B"]["marg"][i],
             halves["B"]["marg"][i] / sB if sB else float("nan")))
    out["halves"] = {t: {"floor": halves[t]["floor"],
                         "marginal": {syms[i]: float(halves[t]["marg"][i])
                                      for i in range(len(syms))}}
                     for t in ("A", "B")}
    A("")
    A("ЧТО ЭТА ТАБЛИЦА НЕ ГОВОРИТ")
    A("-" * 100)
    A("   ГРАНИЦА КОРПУСА: предельная цена считается на ОДНОМ окне с ОДНИМ")
    A("      крупным общим шоком (05.08.2024). Ноги, разошедшиеся по времени")
    A("      на этом окне, не обязаны расходиться на следующем.")
    A("   ГРАНИЦА КОРПУСА: leave-one-out определён, но не аддитивен - сумма")
    A("      предельных цен не равна совместному полу, и делить капитал по")
    A("      ним нельзя.")
    A("   ГРАНИЦА КОРПУСА: геометрия каждой ноги отобрана на этом же окне.")
    return NL.join(L) + NL, out


def self_test() -> int:
    import numpy as np
    ok = True

    # 1. ДВЕ НОГИ, ТОНУЩИЕ В РАЗНЫЕ ЧАСЫ: вторая почти бесплатна, потому что
    #    её провал накрыт спокойным часом первой.
    F = np.array([[-10.0, 0.0], [0.0, -6.0]])
    M = np.zeros((2, 2))
    mg, full = marginal(F, M)
    assert abs(full - 12.5) < 1e-9, full          # худший час даёт -10
    # без первой пол падает до 7.5, значит её предельная цена 5.0, а НЕ 12.5:
    # часть её провала уже оплачена провалом второй ноги
    assert abs(mg[0] - 5.0) < 1e-9, mg
    assert abs(mg[1] - 0.0) < 1e-9, mg            # вторая не двигает пол вовсе
    assert abs(pair_saving(F, M, 0, 1) - (1 - 12.5 / 20.0)) < 1e-9

    # 2. ДВЕ НОГИ, ТОНУЩИЕ В ОДИН ЧАС: экономии нет, и прибор обязан показать
    #    ноль, а не выдумать диверсификацию.
    F2 = np.array([[-10.0, 0.0], [-6.0, 0.0]])
    assert abs(pair_saving(F2, np.zeros((2, 2)), 0, 1)) < 1e-12

    # 3. ПРЕДЕЛЬНЫЕ ЦЕНЫ НЕ СКЛАДЫВАЮТСЯ - это свойство, а не ошибка, и тест
    #    его фиксирует, чтобы никто потом не "починил" его сложением. Крайний
    #    случай: три ноги тонут в ТРИ РАЗНЫХ часа на одну и ту же глубину.
    #    Пол корзины 12.5, а предельная цена КАЖДОЙ равна нулю - выбрось любую,
    #    и пол не сдвинется. Сумма нулей не равна 12.5, и это правильно.
    #    (Первый черновик теста брал пример, который случайно оказался
    #    аддитивным: две ноги в одном часе и одна в другом дают 25 = 25.)
    F3 = np.eye(3) * -10.0
    mg3, full3 = marginal(F3, np.zeros((3, 3)))
    assert abs(full3 - 12.5) < 1e-9, full3
    assert all(abs(x) < 1e-9 for x in mg3), mg3
    assert abs(sum(mg3) - full3) > 1e-6, (sum(mg3), full3)

    # 4. МАРЖА ВХОДИТ С ВЕСОМ 0.5 И МНОЖИТЕЛЕМ 1.25 - та же формула, что в
    #    T-399 и T-400; расхождение между приборами было бы худшим из багов.
    F4 = np.array([[-8.0]])
    M4 = np.array([[40.0]])
    assert abs(floor_vec([1.0], F4, M4) - (8.0 + 20.0) * 1.25) < 1e-9

    print("[t401] САМОТЕСТ: %s" % ("порядок" if ok else "ЕСТЬ ОШИБКИ"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    text, data = run()
    os.makedirs(os.path.dirname(OUT_TXT), exist_ok=True)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(
        json.dumps(data, ensure_ascii=False, indent=1, default=str) + NL)
    print(text)
    print("[t401] ->", OUT_TXT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
