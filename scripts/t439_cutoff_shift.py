# -*- coding: utf-8 -*-
"""T-439: СУДЕЙСКАЯ ОТСЕЧКА ВПЛОТНУЮ К КРАЮ ЛЕНТЫ - НА СКОЛЬКО ЕЁ ОТОДВИНУТЬ.

ОТКУДА ВОПРОС. Корпусное окно кончается 2026-07-15, а лента в лучшем случае
07-28. У каждой ноги на отсечке висит незакрытая корзина, и она оценена
ОДНОЙ ТОЧКОЙ - последней ценой окна. T-419 померил размер: от 0.7% до 9.4%
заявленного четырёхлетнего дохода. И дал отрицательный ответ: тринадцати
дней продлённой ленты не хватает, у шести ног из семи корзины всё ещё висят.

ПОЧЕМУ ЗДЕСЬ НЕ НУЖНО НИ ОДНОГО ПРОГОНА. Задача была записана как "судить
корпус на окне, кончающемся раньше края ленты на месяцы", то есть 21
четырёхлетний прогон. Но длинный прогон УЖЕ СОДЕРЖИТ БУДУЩЕЕ тех корзин,
которые висели бы на более ранней отсечке: если судить по 2026-04-15, то
судьба всех висевших тогда корзин известна из того же прогона вплоть до
07-15. Это ровно приём T-419 (продлённая лента как разрешение висяка),
только вместо тринадцати дней - до тринадцати месяцев, и бесплатно.

ЧТО СЧИТАЕТСЯ. Для лестницы отсечек: сколько корзин висит на отсечке,
сколько из них РАЗРЕШИЛОСЬ к концу ленты и с какими деньгами, сколько
осталось висеть даже там. И доля закрытого дохода, которая на отсечке
стояла бы на неразрешённой оценке.

ЧЕГО ЭТО НЕ ДАЁТ. Дохода на ранней отсечке в том виде, в каком его печатает
прогон: чтобы оценить висевшие корзины ЦЕНОЙ ТОЙ ОТСЕЧКИ, нужна часовая
кривая, а её здесь нет. Поэтому прибор отвечает не "каким был бы итог", а
"насколько итог был подвешен" - и это честнее: подвешенность и есть предмет
задачи. ГРАНИЦА КОРПУСА: у последней отсечки разрешения нет по построению,
её нечем продлить.

ЗАПУСК:
    python -X utf8 scripts/t439_cutoff_shift.py --self-test
    python -X utf8 scripts/t439_cutoff_shift.py
"""
# netprofit:ok - деньги берутся из корзин, а не из net_profit прогона.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: перепись висяков по отсечкам.
# rank:ok - ранжирования нет.
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T439_cutoff_shift.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T439_cutoff_shift.json")
NOISE = os.path.join(ROOT, "docs", "reports", "T431_noise_floor.json")
#: Конец корпусного окна - он же край разрешения.
TAPE_END = "2026-07-15"
#: Отсечки-кандидаты: месяц, два, три, полгода, девять месяцев, год.
#: Список закрыт нарочно - это не поиск лучшей отсечки по деньгам, а
#: перепись подвешенности, и отбирать тут нечего.
CUTS = ("2026-06-15", "2026-05-15", "2026-04-15",
        "2026-01-15", "2025-10-15", "2025-07-15")


def closed_before(cycles, cut):
    """Деньги корзин, ЗАКРЫВШИХСЯ до отсечки. Они свои деньги получили и
    к вопросу об оценке по точке отношения не имеют."""
    s, n = 0.0, 0
    for c in cycles or []:
        if not c.get("closed"):
            continue
        ct = c.get("close_time")
        if ct and str(ct) < cut:
            s += float(c.get("profit") or 0.0)
            n += 1
    return s, n


def resolution(cycles, cut):
    """Судьба корзин, висевших на отсечке, по тому же прогону дальше.

    Возвращает число висевших, из них разрешившихся к концу ленты,
    оставшихся висеть, и деньги РАЗРЕШИВШИХСЯ. Деньги неразрешившихся не
    берутся: у них та же беда, что и у исходных - оценка по точке.
    """
    from t419_terminal_option import open_at
    hang = open_at(cycles, cut)
    done, still, money = 0, 0, 0.0
    for c in hang:
        if c.get("closed") and c.get("close_time"):
            done += 1
            money += float(c.get("profit") or 0.0)
        else:
            still += 1
    return {"hang": len(hang), "resolved": done, "still": still,
            "money": money}


def _selftest() -> int:
    cyc = [
        # закрылась задолго до отсечки - к вопросу не относится
        {"open_time": "2025-01-01", "close_time": "2025-02-01",
         "closed": True, "profit": 10.0},
        # висела на отсечке и РАЗРЕШИЛАСЬ позже, в том же прогоне
        {"open_time": "2026-03-01", "close_time": "2026-06-01",
         "closed": True, "profit": -40.0},
        # висела на отсечке и висит до конца ленты
        {"open_time": "2026-03-02", "close_time": None, "closed": False,
         "profit": -7.0},
        # открылась ПОСЛЕ отсечки - на отсечке её ещё нет
        {"open_time": "2026-05-01", "close_time": None, "closed": False,
         "profit": -1.0},
    ]
    cut = "2026-04-15"

    # 1. ДЕНЬГИ ДО ОТСЕЧКИ СЧИТАЮТСЯ ТОЛЬКО ПО ЗАКРЫВШИМСЯ ДО НЕЁ.
    s, n = closed_before(cyc, cut)
    assert (s, n) == (10.0, 1), (s, n)

    # 2. ВИСЕВШИХ НА ОТСЕЧКЕ РОВНО ДВЕ, а открывшаяся позже не в счёт.
    r = resolution(cyc, cut)
    assert r["hang"] == 2, r

    # 3. РАЗРЕШЕНИЕ БЕРЁТСЯ ИЗ ТОГО ЖЕ ПРОГОНА, и деньги идут со знаком:
    #    висяк, закрывшийся в минус, - это и есть цена оценки по точке.
    assert r["resolved"] == 1 and r["money"] == -40.0, r

    # 4. ОСТАВШАЯСЯ ВИСЕТЬ СЧИТАЕТСЯ ОТДЕЛЬНО И ДЕНЕГ НЕ ДАЁТ: у неё та
    #    же беда, только на другой точке.
    assert r["still"] == 1, r

    # 5. ПОЗДНЯЯ ОТСЕЧКА ОСТАВЛЯЕТ БОЛЬШЕ НЕРАЗРЕШЁННОГО, чем ранняя -
    #    это и есть смысл задачи, и прибор обязан это воспроизводить.
    late = resolution(cyc, "2026-07-01")
    assert late["resolved"] == 0 and late["still"] == 2, late

    # 6. ПУСТОЙ ВХОД НЕ ПАДАЕТ И НЕ ВЫДУМЫВАЕТ.
    assert resolution([], cut)["hang"] == 0
    assert closed_before(None, cut) == (0.0, 0)

    # 7. ОТСЕЧКИ РАЗЛИЧНЫ И ИДУТ ОТ ПОЗДНЕЙ К РАННЕЙ: таблица читается
    #    сверху вниз как "отодвигаем дальше".
    assert len(set(CUTS)) == len(CUTS)
    assert list(CUTS) == sorted(CUTS, reverse=True)

    print("t439_cutoff_shift: 7 самопроверок пройдено")
    return 0


def render(per, noise):
    import provenance
    import statistics as st
    L = ["T-439: НАСКОЛЬКО ИТОГ ПОДВЕШЕН НА ОЦЕНКЕ ПО ОДНОЙ ТОЧКЕ"]
    L.append(provenance.stamp(
        profile="корзины чемпионов, ПОЛНАЯ книга издержек",
        units={"ног": len(per), "отсечек": len(CUTS)},
        window="2022-06-01..%s" % TAPE_END,
        source="docs/reports/T418_cycles; разрешение висяка берётся из того "
               "же прогона дальше по ленте, прогонов не делалось"))
    from t418_effective_spread import legs_line
    L.append(legs_line())
    L.append("")
    L.append("ЧИТАЕТСЯ СВЕРХУ ВНИЗ КАК «ОТОДВИГАЕМ ОТСЕЧКУ ДАЛЬШЕ ОТ КРАЯ».")
    L.append("«висит» - корзин открыто и не закрыто на отсечке; «разрешилось»")
    L.append("- из них закрылось к концу ленты; «деньги» - их итог, со знаком.")
    L.append("Доля - эти деньги против закрытой прибыли до отсечки.")
    L.append("")
    L.append("%-12s %7s %10s %8s %11s %9s" % ("отсечка", "висит", "разрешилось",
                                              "висит и", "деньги", "доля,%"))
    L.append("%-12s %7s %10s %8s %11s %9s" % ("", "", "", "дальше", "", ""))
    agg = {}
    for cut in CUTS:
        h = sum((per[s].get(cut) or {}).get("hang", 0) for s in per)
        d = sum((per[s].get(cut) or {}).get("resolved", 0) for s in per)
        st_ = sum((per[s].get(cut) or {}).get("still", 0) for s in per)
        m = sum((per[s].get(cut) or {}).get("money", 0.0) for s in per)
        base = sum((per[s].get(cut) or {}).get("closed", 0.0) for s in per)
        share = (100.0 * m / base) if base else float("nan")
        agg[cut] = {"hang": h, "resolved": d, "still": st_, "money": m,
                    "share": share}
        L.append("%-12s %7d %10d %8d %11.2f %9.2f"
                 % (cut, h, d, st_, m, share))
    L.append("")
    L.append("ПО НОГАМ НА ТРЁХМЕСЯЧНОЙ ОТСЕЧКЕ (%s)" % CUTS[2])
    L.append("%-8s %6s %10s %8s %11s %9s %9s"
             % ("нога", "висит", "разрешилось", "висит и", "деньги", "доля,%",
                "шум,%"))
    rows = []
    for sym in sorted(per):
        r = per[sym].get(CUTS[2]) or {}
        if not r:
            continue
        base = r.get("closed") or 0.0
        share = (100.0 * r["money"] / base) if base else float("nan")
        nz = (noise or {}).get(sym)
        rows.append((sym, r, share, nz))
        L.append("%-8s %6d %10d %8d %11.2f %9.2f %9s"
                 % (sym, r["hang"], r["resolved"], r["still"], r["money"],
                    share, ("%.2f" % nz) if nz is not None else "-"))
    big = [r for r in rows if r[3] is not None and abs(r[2]) > r[3]]
    L.append("")
    L.append("ПРОТИВ ШУМОВОГО ПОЛА T-431: разрешение крупнее шума у %d ног из"
             " %d" % (len(big), len([r for r in rows if r[3] is not None])))
    if big:
        L.append("  " + ", ".join("%s (%.2f против %.2f)" % (b[0], abs(b[2]),
                                                             b[3])
                                  for b in sorted(big, key=lambda x: -abs(x[2]))))
    sh = [abs(r[2]) for r in rows if r[2] == r[2]]
    if sh:
        L.append("  медиана доли %.2f%%, наибольшая %.2f%%"
                 % (st.median(sh), max(sh)))
    L.append("")
    L.append("ЧИТАТЬ ТАК: если при отодвигании отсечки «висит и дальше» падает")
    L.append("до нуля, а деньги разрешившихся малы против шума - оценка по")
    L.append("точке итог не решает, и отодвигать отсечку незачем. Если деньги")
    L.append("крупные и знак разный по ногам - публиковать итог на отсечке")
    L.append("вплотную к краю ленты нельзя. У последней отсечки разрешения нет")
    L.append("по построению: продлить её нечем (ГРАНИЦА КОРПУСА).")
    return "\n".join(L) + "\n", agg


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    import glob
    from t418_effective_spread import load_cycles, CYC_DIR
    noise = {}
    if os.path.exists(NOISE):
        try:
            with open(NOISE, encoding="utf-8") as f:
                d = json.load(f)
            # ШУМ СЧИТАЕТСЯ ИЗ ПАРЫ база/двойник, а не берётся готовым
            # числом: в файле T-431 лежат сами руки, и готового процента
            # там нет. Прочитанное "по памяти" поле давало ноль ног в
            # сравнении и молча обесценивало четвёртый пункт задачи.
            for sym, v in (d or {}).items():
                b = ((v or {}).get("base") or {}).get("income")
                t = ((v or {}).get("twin") or {}).get("income")
                if b in (None, 0) or t is None:
                    continue
                noise[sym] = abs(100.0 * (float(t) - float(b)) / float(b))
        except Exception:                                    # noqa: BLE001
            noise = {}
    per = {}
    syms = sorted(os.path.basename(x)[:-8]
                  for x in glob.glob(os.path.join(CYC_DIR, "*.json.gz")))
    for sym in syms:
        cyc = load_cycles(sym)
        if not cyc:
            continue
        if not any(c.get("profit") is not None for c in cyc):
            print("[отсечка] %s: в записи нет прибыли, пропуск - пересобрать "
                  "корзины" % sym, flush=True)
            continue
        per[sym] = {}
        for cut in CUTS:
            r = resolution(cyc, cut)
            r["closed"] = closed_before(cyc, cut)[0]
            per[sym][cut] = r
    if not per:
        print("корзин с прибылью нет - сперва пересобрать docs/reports/"
              "T418_cycles")
        return 1
    text, agg = render(per, noise)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"per_symbol": per, "total": agg}, f, ensure_ascii=False,
                  indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
