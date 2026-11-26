# -*- coding: utf-8 -*-
"""T-433: КАК ДАЛЕКО ДОЛЖНА ВЕРНУТЬСЯ ЦЕНА - АРИФМЕТИКА БЕЗУБЫТКА ПО КОЛЕНАМ.

ВОПРОС ОПЕРАТОРА 23.09: "пропорционально ли TP пододвигается к выигрышу с
каждым новым коленом?" И следом: можно ли "половить выгодное увеличение
лота на опасных коленах и придвинуть TP".

ОТВЕТ АРИФМЕТИЧЕСКИЙ, БЕЗ ЕДИНОГО ПРОГОНА. Безубыток корзины -
взвешенное по лотам среднее входов (tp_level_without_loss плюс издержки и
ярусный отступ, которые здесь не считаются: они не зависят от глубины и
сдвигают всю картину на константу). Значит вопрос сводится к тому, как
ведёт себя РАССТОЯНИЕ ОТ ПОСЛЕДНЕГО ВХОДА ДО ВЗВЕШЕННОГО СРЕДНЕГО - то
есть сколько пипсов цена обязана вернуться, чтобы корзина закрылась.

ТРИ РЕЖИМА, И ГРАНИЦА МЕЖДУ НИМИ - КАП ЛОТА.
  ПЛОСКИЙ ЛОТ: расстояние растёт ровно на ПОЛОВИНУ ШАГА за колено. Это
  нижняя граница ухудшения и она линейна.
  МАРТИНГЕЙЛ: тянет среднее к последнему входу, и рост тормозится. А вот
  УМЕНЬШИТЬСЯ расстояние может только при ПОЗДНЕМ старте мартингейла: ему
  нужна накопленная плоская голова из первых колен, которую он подтягивает.
  При старте со второго колена головы нет, и даже множитель 3.0 оставляет
  сдвиг положительным. У sell-стороны чемпиона EURUSD старт с четвёртого
  колена, и на шестом расстояние действительно уменьшается на 2.36 пипса.
  ПОСЛЕ КАПА: лот стоит, и режим возвращается к плоскому - расстояние
  снова растёт на половину шага за колено, но плавающая к этому моменту
  уже кратно больше.

ПОЧЕМУ ЭТО НЕ "ЕЩЁ ОДИН ВЗГЛЯД НА МАРТИНГЕЙЛ". Выигрыш от увеличения лота
НАСЫЩАЕТСЯ: добавив на колене n+1 лот w, среднее сдвигается на
(avg - p) * w / (W + w), то есть при w -> бесконечность сдвиг упирается в
(avg - p) и дальше не идёт. А ЦЕНА увеличения линейна: плавающая и маржа
растут пропорционально w. Ограниченная выгода против неограниченной цены -
это и есть арифметика, из-за которой кап неизбежен, а с капом неизбежен
линейный рост требуемого отката.

ЗАПУСК:
    python -X utf8 scripts/t433_breakeven_walk.py --self-test
    python -X utf8 scripts/t433_breakeven_walk.py --symbol EURUSD
    python -X utf8 scripts/t433_breakeven_walk.py
"""
# netprofit:ok - о доходе не судит вовсе, прогонов нет.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: арифметика конфига, не вердикт рук.
# rank:ok - ранжирования нет.
import argparse
import glob
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T433_breakeven_walk.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T433_breakeven_walk.json")
MAX_KNEES = 15


def lot_ladder(start, factor, cap, n):
    """Лоты колен 1..n В ЕДИНИЦАХ БАЗОВОГО ЛОТА.

    Мартингейл включается С колена `start` и множится КАЖДОЕ колено, упираясь
    в `cap`. Кап здесь - КОЭФФИЦИЕНТ к базовому лоту, а не абсолютный лот:
    это ловушка, за которую проект уже заплатил разбором (11 ордеров из 15
    несли один и тот же лот, и мартингейл оказался плоским).
    """
    out, cur = [], 1.0
    for k in range(1, int(n) + 1):
        if start and k >= int(start):
            cur = min(cur * float(factor), float(cap)) if cap else cur * float(factor)
        out.append(cur)
    return out


def retrace_needed(step_pips, lots):
    """Сколько пипсов цена обязана вернуться от ПОСЛЕДНЕГО входа до безубытка.

    Входы стоят на 0, -step, -2*step, ...; знак опущен - величина всегда
    положительная и означает "путь назад". Издержки и ярусный отступ не
    входят: они не зависят от глубины и сдвигают всю кривую на константу.
    """
    n = len(lots)
    if not n:
        return None
    W = sum(lots)
    if W <= 0:
        return None
    avg = sum(lots[i] * (i * step_pips) for i in range(n)) / W
    last = (n - 1) * step_pips
    return last - avg


def floating_pips_lots(step_pips, lots):
    """Плавающий убыток в ПИПСО-ЛОТАХ на последнем входе. Величина
    сравнимая между глубинами и не зависящая от размера базового лота."""
    n = len(lots)
    last = (n - 1) * step_pips
    return sum(lots[i] * (last - i * step_pips) for i in range(n))


def flat_rate(step_pips):
    """Скорость ухудшения при ПЛОСКОМ лоте: ровно половина шага за колено.
    Это опорная величина, с которой сравнивается всё остальное."""
    return step_pips / 2.0


def ladder_offsets(cfg, side, n):
    """Смещения входов в пипсах: шаг плюс добавка второго уровня.

    Берётся ТА ЖЕ формула, что у предсказателя обрыва
    (scripts/cliff_predictor.py:110-126), чтобы два прибора говорили об
    одной лестнице, а не о двух похожих.
    """
    step = float(cfg.get("grid_step_base_pips_%s" % side) or 0)
    l2s = cfg.get("grid_level2_start_base_%s" % side)
    l2a = float(cfg.get("grid_level2_add_pips_base_%s" % side) or 0)
    out, off = [], 0.0
    for i in range(1, int(n) + 1):
        if i > 1:
            off += step + (l2a if (l2s and i >= int(l2s)) else 0.0)
        out.append(off)
    return out


def ruin_knee(cfg, side, d_pips, capital, pip_value, lots_base=0.01, kmax=15):
    """Первое колено, на котором плавающая съедает НАЗНАЧЕННЫЙ капитал.

    ЧЕМ ЭТО ОТЛИЧАЕТСЯ ОТ ПРЕДСКАЗАТЕЛЯ ОБРЫВА. Тот считан в камикадзе-
    режиме: множитель 4, капа лота нет, депозит 10 000. Здесь берётся
    РАБОЧАЯ лестница чемпиона - его множитель, его кап - и ЕГО капитал.
    Формула потерь та же (cliff_predictor.py:110-126), поэтому числа
    сравнимы как модели, а не как замеры.

    Модель нарочно груба и это записано у предсказателя: без маржи, без
    стоп-аута, без свопа и без сброса тейка. Она отвечает на один вопрос -
    где лестница физически перестаёт помещаться в свои деньги.
    """
    if not capital or not d_pips:
        return None
    start = cfg.get("mult_start_base_%s" % side)
    factor = float(cfg.get("multi_lots_factor_base_%s" % side) or 1.0)
    cap = float(cfg.get("max_lot_base_%s" % side) or 0.0)
    offs = ladder_offsets(cfg, side, kmax)
    lots = lot_ladder(start, factor, cap, kmax)
    loss = 0.0
    for i in range(kmax):
        if offs[i] > d_pips:
            break
        loss += lots[i] * lots_base * (d_pips - offs[i]) * pip_value
        if loss >= capital:
            return i + 1
    return None


def cap_knee(start, factor, cap):
    """Первое колено, на котором лот упёрся в кап. None - не упирается."""
    if not cap or not factor or float(factor) <= 1.0:
        return None
    cur, k = 1.0, 1
    while k <= 200:
        if start and k >= int(start):
            nxt = cur * float(factor)
            if nxt >= float(cap):
                return k
            cur = nxt
        k += 1
    return None


def _selftest() -> int:
    # 1. ПЛОСКИЙ ЛОТ ДАЁТ РОВНО ПОЛОВИНУ ШАГА ЗА КОЛЕНО. Это опора всей
    #    таблицы: если прибор не воспроизводит её точно, сравнивать не с чем.
    s = 40.0
    for n in range(2, 9):
        got = retrace_needed(s, [1.0] * n)
        assert abs(got - s * (n - 1) / 2.0) < 1e-9, (n, got)
    d = [retrace_needed(s, [1.0] * n) for n in range(1, 9)]
    inc = [d[i + 1] - d[i] for i in range(len(d) - 1)]
    assert all(abs(x - flat_rate(s)) < 1e-9 for x in inc), inc

    # 2. МАРТИНГЕЙЛ ТОРМОЗИТ РОСТ - всегда.
    slow = [retrace_needed(s, lot_ladder(2, 1.2, 1e9, n)) for n in range(1, 9)]
    fast = [retrace_needed(s, lot_ladder(2, 3.0, 1e9, n)) for n in range(1, 9)]
    assert slow[-1] < d[-1], (slow[-1], d[-1])
    assert fast[-1] < slow[-1], (fast[-1], slow[-1])

    # 2b. НО РАЗВОРАЧИВАЕТ ЕГО НЕ СИЛА МНОЖИТЕЛЯ, А ПОЗДНИЙ СТАРТ. Это
    #     поправка к первой редакции прибора: расстояние уменьшается только
    #     когда мартингейлу есть что подтягивать - накопленную ПЛОСКУЮ
    #     ГОЛОВУ из первых колен. При старте со второго колена головы нет, и
    #     даже множитель 3.0 оставляет сдвиг положительным (минимум 0.03).
    head = [retrace_needed(s, lot_ladder(4, 2.5, 1e9, n)) for n in range(1, 10)]
    hinc = [head[i + 1] - head[i] for i in range(len(head) - 1)]
    assert min(hinc) < 0, hinc          # поздний старт: расстояние УМЕНЬШИЛОСЬ
    nohead = [retrace_needed(s, lot_ladder(2, 3.0, 1e9, n)) for n in range(1, 10)]
    ninc = [nohead[i + 1] - nohead[i] for i in range(len(nohead) - 1)]
    assert min(ninc) > 0, ninc          # ранний старт: только торможение

    # 3. ВЫИГРЫШ ОТ ЛОТА НАСЫЩАЕТСЯ, И ПРОВЕРЯТЬ ЭТО НАДО НА УБЫВАНИИ
    #    ПРИРОСТОВ, а не на одном удвоении: на малых добавках прирост
    #    бывает РОВНО двукратным (формула 120/(2+w) при шаге 40 и трёх
    #    коленах даёт ровно это), и наивная проверка "меньше чем вдвое"
    #    краснеет на верной арифметике. Поймано самопроверкой 23.09.
    base = retrace_needed(s, [1.0, 1.0, 1.0])
    gains = [base - retrace_needed(s, [1.0, 1.0, float(w)])
             for w in (4, 8, 16, 32)]
    steps = [gains[i + 1] - gains[i] for i in range(len(gains) - 1)]
    assert all(steps[i + 1] < steps[i] for i in range(len(steps) - 1)), steps
    #    И выигрыш ОГРАНИЧЕН сверху: сколько лот ни добавляй, дальше
    #    последнего входа безубыток не уедет.
    huge = base - retrace_needed(s, [1.0, 1.0, 1e6])
    assert huge < base, (huge, base)
    assert abs(retrace_needed(s, [1.0, 1.0, 1e6])) < 0.01

    # 4. ПОСЛЕ КАПА РЕЖИМ ВОЗВРАЩАЕТСЯ К ПЛОСКОМУ. Это и есть точка, где
    #    механизм придвигания безубытка выключается.
    lots = lot_ladder(2, 2.0, 4.0, 12)
    assert lots[-1] == 4.0 and lots[-2] == 4.0, lots
    seq = [retrace_needed(s, lot_ladder(2, 2.0, 4.0, n)) for n in range(1, 13)]
    tail = [seq[i + 1] - seq[i] for i in range(8, 11)]
    assert all(abs(x - flat_rate(s)) < 1.0 for x in tail), tail

    # 5. КОЛЕНО КАПА СЧИТАЕТСЯ ЧЕСТНО, а без капа его нет.
    assert cap_knee(2, 2.0, 4.0) == 3, cap_knee(2, 2.0, 4.0)
    assert cap_knee(2, 1.0, 4.0) is None
    assert cap_knee(2, 2.0, 0) is None

    # 6. ПЛАВАЮЩАЯ РАСТЁТ БЫСТРЕЕ ОТКАТА - в этом вся цена вопроса.
    f6 = floating_pips_lots(s, lot_ladder(2, 2.0, 100.0, 6))
    f3 = floating_pips_lots(s, lot_ladder(2, 2.0, 100.0, 3))
    r6 = retrace_needed(s, lot_ladder(2, 2.0, 100.0, 6))
    r3 = retrace_needed(s, lot_ladder(2, 2.0, 100.0, 3))
    assert (f6 / f3) > (r6 / r3), (f6 / f3, r6 / r3)

    # 7. КОЛЕНО РАЗОРЕНИЯ РАСТЁТ ВМЕСТЕ С КАПИТАЛОМ и падает вместе с
    #    ходом цены - иначе мера не про деньги.
    cfg = {"grid_step_base_pips_buy": 40.0, "mult_start_base_buy": 3,
           "multi_lots_factor_base_buy": 2.0, "max_lot_base_buy": 100.0}
    k_small = ruin_knee(cfg, "buy", 500.0, 200.0, 10.0)
    k_big = ruin_knee(cfg, "buy", 500.0, 5000.0, 10.0)
    assert k_small is not None and k_big is not None, (k_small, k_big)
    assert k_small < k_big, (k_small, k_big)
    #    А меньший ход цены отодвигает разорение ИЛИ убирает его вовсе -
    #    и None здесь законный ответ, а не пропуск: лестница просто не
    #    успевает съесть капитал.
    k_short = ruin_knee(cfg, "buy", 200.0, 200.0, 10.0)
    assert k_short is None or k_short >= k_small, (k_short, k_small)

    # 7b. ЗА ПРЕДЕЛАМИ ХОДА ЦЕНЫ КОЛЕН НЕТ: ордер, чьё смещение глубже
    #     самого хода, не открывался и в убыток не входит.
    offs = ladder_offsets(cfg, "buy", 5)
    assert offs[0] == 0.0 and abs(offs[1] - 40.0) < 1e-9, offs
    assert ruin_knee(cfg, "buy", 10.0, 1e9, 10.0) is None

    # 7c. ДОБАВКА ВТОРОГО УРОВНЯ УЧИТЫВАЕТСЯ, иначе лестница считается
    #     гуще, чем она есть, и колено разорения выходит раньше.
    cfg2 = dict(cfg, grid_level2_start_base_buy=3, grid_level2_add_pips_base_buy=20.0)
    o2 = ladder_offsets(cfg2, "buy", 4)
    assert abs(o2[2] - (40.0 + 60.0)) < 1e-9, o2

    # 8. ПУСТОЕ НЕ РОНЯЕТ.
    assert retrace_needed(s, []) is None
    assert retrace_needed(s, [0.0]) is None

    print("t433_breakeven_walk: 11 самопроверок пройдено")
    return 0


def champion_cfg(symbol):
    from t414_cliff_map import champions
    ch = [c for c in champions() if c["symbol"] == symbol]
    if not ch:
        return None, None
    ch = ch[0]
    ps = glob.glob(os.path.join(ROOT, "run_catalog", ch["catalog"],
                                "*%s*" % ch["run_id"][:8]))
    if not ps:
        return ch, None
    op = (gzip.open(ps[0], "rt", encoding="utf-8") if ps[0].endswith(".gz")
          else open(ps[0], encoding="utf-8"))
    with op as f:
        return ch, dict((json.load(f).get("config") or {}))


def walk(cfg, side, n_max=MAX_KNEES):
    step = cfg.get("grid_step_base_pips_%s" % side) or cfg.get("grid_step_base_%s" % side)
    if not step:
        return None
    start = cfg.get("mult_start_base_%s" % side)
    factor = cfg.get("multi_lots_factor_base_%s" % side) or 1.0
    cap = cfg.get("max_lot_base_%s" % side) or 0.0
    rows = []
    for n in range(1, n_max + 1):
        L = lot_ladder(start, factor, cap, n)
        rows.append({"n": n, "lot": L[-1], "lots_sum": sum(L),
                     "retrace": retrace_needed(float(step), L),
                     "floating": floating_pips_lots(float(step), L)})
    for i in range(1, len(rows)):
        rows[i]["delta"] = rows[i]["retrace"] - rows[i - 1]["retrace"]
    return {"side": side, "step": float(step), "start": start,
            "factor": float(factor), "cap": float(cap),
            "flat_rate": flat_rate(float(step)),
            "cap_knee": cap_knee(start, factor, cap), "rows": rows}


def render(data):
    import provenance
    L = ["T-433: СКОЛЬКО ПИПСОВ ЦЕНА ОБЯЗАНА ВЕРНУТЬСЯ, ПО КОЛЕНАМ"]
    L.append(provenance.stamp(
        profile="арифметика конфига чемпиона, прогонов НЕТ",
        units={"ног": len(data), "колен": MAX_KNEES},
        window="не применимо: величина не зависит от окна",
        source="конфиги чемпионов T215; безубыток - взвешенное по лотам "
               "среднее входов, издержки и ярусный отступ опущены как "
               "константа по глубине"))
    L.append("")
    L.append("ПЛОСКИЙ ЛОТ ДАЛ БЫ РОВНО ПОЛОВИНУ ШАГА ЗА КОЛЕНО. Мартингейл")
    L.append("этот рост тормозит и может развернуть; после КАПА режим")
    L.append("возвращается к плоскому, а плавающая к тому моменту уже кратно")
    L.append("больше. Кап - это и есть граница между заведением и ставкой.")
    L.append("")
    L.append("%-8s %-5s %6s %7s %7s %6s %9s %9s %9s"
             % ("символ", "стор", "шаг", "множ", "кап", "кап@", "плоско",
                "мин сдвиг", "@колене"))
    for sym in sorted(data):
        for side in ("buy", "sell"):
            w = (data[sym] or {}).get(side)
            if not w:
                continue
            deltas = [(r["delta"], r["n"]) for r in w["rows"] if "delta" in r]
            mn = min(deltas) if deltas else (float("nan"), 0)
            L.append("%-8s %-5s %6.1f %7.3f %7.2f %6s %9.2f %9.2f %9d"
                     % (sym, side, w["step"], w["factor"], w["cap"],
                        w["cap_knee"] if w["cap_knee"] else "-",
                        w["flat_rate"], mn[0], mn[1]))
    L.append("")
    L.append("КОЛОНКИ: 'плоско' - половина шага, опорная скорость ухудшения;")
    L.append("'мин сдвиг' - наименьший прирост требуемого отката за колено, то")
    L.append("есть лучшее, что даёт мартингейл; 'кап@' - колено, на котором")
    L.append("лот упёрся в потолок и механизм выключился.")
    return "\n".join(L) + "\n"


def render_one(sym, data):
    L = ["ПОДРОБНО: %s" % sym]
    for side in ("buy", "sell"):
        w = (data or {}).get(side)
        if not w:
            continue
        L.append("")
        L.append("=== %s: шаг %g пипсов, мартингейл с колена %s, множитель "
                 "%.4f, кап %.2f базового, упирается на колене %s ==="
                 % (side, w["step"], w["start"], w["factor"], w["cap"],
                    w["cap_knee"] if w["cap_knee"] else "не упирается"))
        L.append("%5s %8s %10s %11s %14s %12s"
                 % ("колен", "лот n", "сумма лот", "до отката",
                    "сдвиг за колено", "плавающая"))
        for r in w["rows"]:
            L.append("%5d %8.3f %10.3f %11.2f %14s %12.1f"
                     % (r["n"], r["lot"], r["lots_sum"], r["retrace"],
                        ("%+.2f" % r["delta"]) if "delta" in r else "-",
                        -r["floating"]))
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--symbol", default=None)
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    from t414_cliff_map import champions
    syms = [a.symbol] if a.symbol else sorted({c["symbol"] for c in champions()})
    data = {}
    for sym in syms:
        ch, cfg = champion_cfg(sym)
        if not cfg:
            print("[безубыток] %s: карточки нет, пропуск" % sym, flush=True)
            continue
        data[sym] = {side: walk(cfg, side) for side in ("buy", "sell")}
    text = render(data)
    if a.symbol:
        text += "\n" + render_one(a.symbol, data.get(a.symbol))
    else:
        with open(OUT_TXT, "w", encoding="utf-8") as f:
            f.write(text)
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
