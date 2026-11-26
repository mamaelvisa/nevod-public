# -*- coding: utf-8 -*-
"""Издержки внутрь: тот же старт на двух профилях, и держится ли ПОРЯДОК ног.

ЗАЧЕМ (T-270, считает T-295, 14.09.2026). Весь корпус посчитан на robo, где лента сама
себе стакан и пад равен слиппеджу 0.3 пипса. У цента книга своя (1.5 и 0.9), у Альфы шире
(1.6 - 4.8). Главный вопрос этапа не "сколько потеряем", а "ПЕРЕТАСУЕТСЯ ЛИ ПОРЯДОК НОГ":
если порядок держится, отбор состава можно вести на дешёвом профиле и не гонять марафон
на каждом брокере; если нет - каждый брокер требует своего корпуса.

ЧТО СЧИТАЕТСЯ ПАРОЙ: ОДИН И ТОТ ЖЕ СТАРТ у одной и той же ноги на двух профилях. Вход
общий (день старта, лента, длина окна, чемпион), различается ровно изучаемое - книга
издержек. Вердикт по ноге это СЧЁТ ПОБЕД ПО ОКНАМ, а не разница медиан: медиана сравнивает
распределения, а вопрос стоит про перенос порядка.

table:ok - здесь не изучается рычаг, и контроля-конфига быть не может: роль контроля
играет тот же старт на профиле robo. Парный счёт, разложение дохода и пола по отдельности
и колонка сделок на месте - то есть все три требования правила соблюдены, отсутствует
только сама конструкция "рука против контроля", которой в этом вопросе нет.

    python -X utf8 scripts/t295_profile_pair.py --base robo --test cent
    python -X utf8 scripts/t295_profile_pair.py --base robo --test alfa --min-pairs 30
    python -X utf8 scripts/t295_profile_pair.py --self-test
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
OUT = os.path.join(ROOT, "docs", "reports", "T295_profile_pair.txt")
LEGS = ("AUDCAD", "AUDNZD", "CADCHF", "EURCAD", "EURCHF", "EURGBP",
        "EURUSD", "GBPCHF", "GBPUSD", "NZDCAD", "NZDUSD", "USDCAD")


def leg_metrics(card):
    """(доход, пол, сделки) из карточки. Пол - модуль просадки эквити.

    ДОХОД ЛИКВИДАЦИОННЫЙ, А НЕ ЗАКРЫТЫЙ (T-315, 15.09.2026). objective.py:14-21 прямым
    текстом зовёт net_profit НЕ ТОЙ величиной: это прибыль ЗАКРЫТЫХ корзин, висящая в
    неё не входит ВООБЩЕ, и конфиг, спрятавший убыток в незакрытую корзину, выглядит по
    ней лучше того, кто убыток зафиксировал. Цена подмены, замерена на AUDNZD/alfa по
    163 окнам: сумма у контроля МИНУС 213 102 по честной величине против ПЛЮС 29 312 по
    закрытой, убыточных окон 120 против 21. Знак вердикта уцелел, величины нет.

    КАРТОЧКА БЕЗ ПОЛЯ - ПРОПУСК, А НЕ НОЛЬ: старый корпус иначе притворится корпусом с
    нулевым висяком, и сравнение книг издержек снова окажется сравнением разного.
    """
    m = ((card.get("payload") or {}).get("metrics")) or {}
    if m.get("net_profit_liquidation") is None:
        return None
    inc = float(m["net_profit_liquidation"])
    fl = abs(float(m.get("equity_max_drawdown") or 0.0))
    tr = int(m.get("trades") or 0)
    return inc, fl, tr


def med(xs):
    xs = sorted(x for x in xs if x == x)
    if not xs:
        return float("nan")
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def paired(base_rows, test_rows):
    """Счёт побед теста над базой по ОКНАМ: (выиграл, проиграл, ничья)."""
    w = l = t = 0
    for k in sorted(set(base_rows) & set(test_rows)):
        a, b = base_rows[k], test_rows[k]
        if b > a:
            w += 1
        elif b < a:
            l += 1
        else:
            t += 1
    return w, l, t


def ranks(values):
    """Место каждой ноги: 1 - лучшая. Ничьи получают средний ранг."""
    order = sorted(values, key=lambda k: -values[k])
    out, i = {}, 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        r = 0.5 * ((i + 1) + (j + 1))
        for k in range(i, j + 1):
            out[order[k]] = r
        i = j + 1
    return out


def spearman(a, b):
    """Ранговая корреляция по общим ключам. Без numpy - формула на рангах."""
    keys = sorted(set(a) & set(b))
    n = len(keys)
    if n < 3:
        return float("nan")
    ra, rb = ranks(dict((k, a[k]) for k in keys)), ranks(dict((k, b[k]) for k in keys))
    ma = sum(ra[k] for k in keys) / n
    mb = sum(rb[k] for k in keys) / n
    num = sum((ra[k] - ma) * (rb[k] - mb) for k in keys)
    da = sum((ra[k] - ma) ** 2 for k in keys) ** 0.5
    db = sum((rb[k] - mb) ** 2 for k in keys) ** 0.5
    return num / (da * db) if da and db else float("nan")


def edge_names(profile, months, legs, n):
    """Имена краевых стартов БЕЗ чтения карточек - только по именам файлов.

    ЗАЧЕМ ОТДЕЛЬНО (15.09): 12-месячный корпус несёт 1 140 стартов на ногу, и читать
    все 13 680 карточек с часовыми кривыми ради двухсот сорока краевых - это десятки
    минут впустую. Имена дают отбор бесплатно."""
    import t260_daily_runner as dr
    keep = set()
    for s in legs:
        cat = dr.catalog_dir(s, profile, months)
        names = sorted(set(os.path.basename(p).split(".")[0]
                           for p in (glob.glob(os.path.join(cat, "d*.json"))
                                     + glob.glob(os.path.join(cat, "d*.json.gz")))))
        keep |= set(names[:n]) | set(names[-n:])
    return keep


def collect(profile, months, legs, only=None):
    """{нога: {старт: (доход, пол, сделки)}} из каталога профиля."""
    from python_bridge.catalog import cardfile
    import t260_daily_runner as dr
    out = {}
    for s in legs:
        cat = dr.catalog_dir(s, profile, months)
        d = {}
        for p in (glob.glob(os.path.join(cat, "d*.json"))
                  + glob.glob(os.path.join(cat, "d*.json.gz"))):
            name = os.path.basename(p).split(".")[0]
            if only is not None and name not in only:
                continue
            try:
                got = leg_metrics(cardfile.read_json(p))
            except (OSError, ValueError):
                continue
            if got is None:            # карточка без честной величины - не участвует
                continue
            d[name] = got
        out[s] = d
    return out


def split_halves(corpus):
    """Разделить корпус каждой ноги ПО ДАТЕ пополам: (ранние окна, поздние).

    ЗАЧЕМ ЭТО КОНТРОЛЬ (15.09). Главный вывод дня - порядок ног переносится с профиля
    на профиль, корреляция 0.92. Но устойчивость порядка может быть свойством САМИХ
    НОГ, а не переносимостью издержек: если порядок держится и между двумя половинами
    ОДНОГО корпуса, значит 0.92 говорит про ноги, а не про книгу. Контроль обязан быть
    ЗАВЕДОМО НЕ СВЯЗАН с изучаемым: половины одного профиля различаются временем, а не
    издержками."""
    early, late = {}, {}
    for s, d in corpus.items():
        names = sorted(d)
        cut = len(names) // 2
        early[s] = dict((k, d[k]) for k in names[:cut])
        late[s] = dict((k, d[k]) for k in names[cut:])
    return early, late


def split_edges(corpus, n, months):
    """Первые n стартов против последних n, БЕЗ ПЕРЕКРЫТИЯ ОКОН.

    ЗАЧЕМ (T-298, 15.09). Половины корпуса перекрываются по данным: при окне 24 месяца
    и диапазоне стартов в 25 месяцев общего у них примерно половина, и корреляция 0.76
    оказывается ВЕРХНЕЙ оценкой устойчивости. Края - другое дело: если окно первого
    старта кончается раньше, чем начинается последний взятый старт, общих данных нет
    совсем. На 12-месячном корпусе (1 140 стартов на ногу, диапазон 37 месяцев) таких
    пар сколько угодно.

    Возвращает (ранние, поздние) и ФАКТ отсутствия перекрытия - проверенный, а не
    объявленный: прибор сам считает границу и отказывается, если она нарушена."""
    import datetime as dt
    early, late = {}, {}
    for s, d in corpus.items():
        names = sorted(d)
        if len(names) < 2 * n:
            continue
        early[s] = dict((k, d[k]) for k in names[:n])
        late[s] = dict((k, d[k]) for k in names[-n:])
    if not early:
        return {}, {}, False
    any_leg = sorted(early)[0]
    first = sorted(early[any_leg])[0]            # dYYYYMMDD
    last = sorted(late[any_leg])[0]
    d0 = dt.datetime.strptime(first[1:], "%Y%m%d")
    d1 = dt.datetime.strptime(last[1:], "%Y%m%d")
    end0 = d0 + dt.timedelta(days=int(round(months * 30.44)))
    return early, late, end0 <= d1


def compare(base, test, min_pairs):
    """Строки сравнения по ногам. Пара - общий старт у обоих профилей."""
    rows = []
    for s in sorted(set(base) & set(test)):
        common = sorted(set(base[s]) & set(test[s]))
        if len(common) < min_pairs:
            continue
        bi = dict((k, base[s][k][0]) for k in common)
        ti = dict((k, test[s][k][0]) for k in common)
        bf = dict((k, base[s][k][1]) for k in common)
        tf = dict((k, test[s][k][1]) for k in common)
        w, l, t = paired(bi, ti)
        bm, tm = med(list(bi.values())), med(list(ti.values()))
        bfm, tfm = med(list(bf.values())), med(list(tf.values()))
        # СКОЛЬКО ЗА ЧИСЛОМ ОКОН НЕЗАВИСИМЫХ НАБЛЮДЕНИЙ (15.09). Пол задаётся редким
        # глубоким эпизодом, а 24-месячные окна с шагом в неделю перекрываются на 99%:
        # один эпизод попадает в десятки окон. Замер по робо: 111 окон дают от ДВУХ
        # (GBPCHF) до ОДИННАДЦАТИ (EURGBP) разных значений пола, у GBPUSD вообще одно.
        # Без этой колонки таблица выглядит в десять раз убедительнее, чем есть.
        rows.append({
            "leg": s, "pairs": len(common),
            "base_floors": len(set(round(v, 2) for v in bf.values())),
            "test_floors": len(set(round(v, 2) for v in tf.values())),
            "base_income": bm, "test_income": tm,
            "base_floor": bfm, "test_floor": tfm,
            "base_trades": med([base[s][k][2] for k in common]),
            "test_trades": med([test[s][k][2] for k in common]),
            "base_ratio": bm / bfm if bfm else float("nan"),
            "test_ratio": tm / tfm if tfm else float("nan"),
            "won": w, "lost": l, "tied": t})
    return rows


def render(rows, base_name, test_name):
    L = ["ИЗДЕРЖКИ ВНУТРЬ: %s против %s на ОДНИХ И ТЕХ ЖЕ стартах (T-270)"
         % (test_name.upper(), base_name.upper()),
         "Пара - один старт одной ноги на двух профилях; различается только книга издержек.",
         "Вердикт по ноге - СЧЁТ ПОБЕД ПО ОКНАМ. Медианы справочны.",
         "table:ok - разложение не по рычагу, а по профилю издержек; контроль это тот же",
         "старт на базовом профиле. Парный счёт, обе половины отношения и сделки на месте.",
         ""]
    if not rows:
        return NL.join(L + ["парных окон не хватило - считать нечего"]) + NL
    hdr = ("%-8s %5s %10s %10s %9s %10s %10s %9s %8s %8s %11s %9s"
           % ("нога", "пар", "доход баз", "доход тест", "d дох %",
              "пол баз", "пол тест", "d пол %", "сд.баз", "сд.тест", "счёт окон",
              "независ."))
    L += [hdr, "-" * len(hdr)]
    for r in sorted(rows, key=lambda x: x["leg"]):
        di = (100.0 * (r["test_income"] - r["base_income"]) / abs(r["base_income"])
              if r["base_income"] else float("nan"))
        df = (100.0 * (r["test_floor"] - r["base_floor"]) / abs(r["base_floor"])
              if r["base_floor"] else float("nan"))
        L.append("%-8s %5d %10.0f %10.0f %8.1f%% %10.0f %10.0f %8.1f%% %8.0f %8.0f  %3d/%3d/%3d %5s/%-3s"
                 % (r["leg"], r["pairs"], r["base_income"], r["test_income"], di,
                    r["base_floor"], r["test_floor"], df,
                    r["base_trades"], r["test_trades"], r["won"], r["lost"], r["tied"],
                    r.get("base_floors", "?"), r.get("test_floors", "?")))
    L += ["-" * len(hdr), ""]
    L.append("СЧЁТ ОКОН читается так: выиграл/проиграл/ничья - у ТЕСТОВОГО профиля.")
    ind = [r.get("base_floors") for r in rows if r.get("base_floors")]
    if ind:
        L.append("НЕЗАВИСИМ. - сколько РАЗНЫХ значений пола стоит за этими окнами (база/тест).")
        L.append("Окна перекрываются на 99%%, и один глубокий эпизод попадает в десятки из")
        L.append("них: у ноги с %d разными полами число окон убеждает в десять раз сильнее,"
                 % min(ind))
        L.append("чем вправе. Выводы по ПОЛУ взвешивать по этой колонке, а не по числу пар.")
    base_r = dict((r["leg"], r["base_ratio"]) for r in rows)
    test_r = dict((r["leg"], r["test_ratio"]) for r in rows)
    rb, rt = ranks(base_r), ranks(test_r)
    same = sum(1 for k in rb if rb[k] == rt.get(k))
    rho = spearman(base_r, test_r)
    L.append("")
    L.append("ПОРЯДОК НОГ (по доходу на единицу пола, медианы):")
    hdr2 = "%-8s %12s %12s %8s %8s" % ("нога", "отдача баз", "отдача тест", "место б", "место т")
    L += [hdr2, "-" * len(hdr2)]
    for k in sorted(base_r, key=lambda x: rb[x]):
        L.append("%-8s %12.3f %12.3f %8.1f %8.1f"
                 % (k, base_r[k], test_r.get(k, float("nan")), rb[k], rt.get(k, float("nan"))))
    L += ["-" * len(hdr2), ""]
    L.append("СОВПАЛО МЕСТ: %d из %d. Ранговая корреляция: %.2f" % (same, len(rb), rho))
    L.append("")
    if rho >= 0.8 and same >= max(3, int(0.5 * len(rb))):
        L.append("ВЫВОД: порядок ДЕРЖИТСЯ. Отбор состава можно вести на дешёвом профиле,")
        L.append("марафон на каждом брокере не нужен - и это экономия суток фермы.")
    elif rho >= 0.5:
        L.append("ВЫВОД: порядок держится ЧАСТИЧНО. Верхушку переносить можно, хвост нет;")
        L.append("решение о марафоне принимается по тому, сколько ног берётся в корзину.")
    else:
        L.append("ВЫВОД: порядок ПЕРЕТАСОВАЛСЯ. Отбор, сделанный на базовом профиле, к")
        L.append("этой книге издержек не переносится - каждому брокеру нужен свой корпус.")
    return NL.join(L) + NL


def self_test():
    # ПАРНЫЙ СЧЁТ СЧИТАЕТ ОКНА, А НЕ СУММЫ: тест выигрывает 2 из 3
    b = {"d1": 10.0, "d2": 20.0, "d3": 30.0}
    t = {"d1": 11.0, "d2": 19.0, "d3": 31.0}
    assert paired(b, t) == (2, 1, 0), paired(b, t)
    # ОКНО БЕЗ ПАРЫ НЕ УЧИТЫВАЕТСЯ ВОВСЕ
    assert paired(b, {"d1": 11.0}) == (1, 0, 0)
    # НИЧЬЯ - ЭТО НИЧЬЯ, а не победа
    assert paired({"a": 1.0}, {"a": 1.0}) == (0, 0, 1)
    # РАНГИ: лучшая нога первая, ничьи делят место
    assert ranks({"a": 3.0, "b": 1.0, "c": 2.0}) == {"a": 1.0, "c": 2.0, "b": 3.0}
    assert ranks({"a": 1.0, "b": 1.0}) == {"a": 1.5, "b": 1.5}
    # КОРРЕЛЯЦИЯ: тот же порядок это 1, обратный это -1
    x = {"a": 1.0, "b": 2.0, "c": 3.0}
    assert abs(spearman(x, x) - 1.0) < 1e-9
    assert abs(spearman(x, {"a": 3.0, "b": 2.0, "c": 1.0}) + 1.0) < 1e-9
    # МЕТРИКИ ЧИТАЮТСЯ ИЗ КАРТОЧКИ, пол берётся по модулю, доход - ЛИКВИДАЦИОННЫЙ
    inc, fl, tr = leg_metrics({"payload": {"metrics": {
        "net_profit": 100.0, "net_profit_liquidation": 40.0,
        "equity_max_drawdown": -50.0, "trades": 7}}})
    assert (inc, fl, tr) == (40.0, 50.0, 7), (inc, fl, tr)
    # КАРТОЧКА БЕЗ ЧЕСТНОЙ ВЕЛИЧИНЫ - ПРОПУСК, А НЕ НОЛЬ И НЕ ПОДМЕНА ЗАКРЫТЫМ ДОХОДОМ:
    # старый корпус иначе притворится корпусом с нулевым висяком (T-315)
    assert leg_metrics({"payload": {"metrics": {"net_profit": 100.0}}}) is None
    assert leg_metrics({"payload": {}}) is None
    # СРАВНЕНИЕ ОТСЕИВАЕТ НОГУ, У КОТОРОЙ ПАР МАЛО
    base = {"X": {"d1": (10.0, 5.0, 3), "d2": (10.0, 5.0, 3)}}
    test = {"X": {"d1": (8.0, 5.0, 3), "d2": (9.0, 5.0, 3)}}
    assert compare(base, test, 3) == []
    rows = compare(base, test, 2)
    assert len(rows) == 1 and rows[0]["lost"] == 2, rows
    # ТАБЛИЦА НЕСЁТ ОБЕ ПОЛОВИНЫ И СДЕЛКИ - это требование правила
    txt = render(rows, "robo", "cent")
    assert "d дох" in txt and "d пол" in txt and "сд.баз" in txt, txt
    assert "table:ok" in txt and "СОВПАЛО МЕСТ" in txt, txt
    assert "считать нечего" in render([], "robo", "cent")
    # ДЛИНА ОКНА КАК ОТДЕЛЬНАЯ ОСЬ (T-302, 15.09). Проверяем, что строки, которые
    # прибор подменяет в отчёте, в отчёте ЕСТЬ: подстановка отсутствующей строки
    # молча ничего не делает, и отчёт уезжает оператору с чужим заголовком.
    _row = {"leg": "A", "pairs": 30, "base_income": 1.0, "test_income": 1.0,
            "base_floor": 1.0, "test_floor": 1.0, "base_trades": 1, "test_trades": 1,
            "won": 1, "lost": 1, "tied": 0, "base_ratio": 1.0, "test_ratio": 1.0,
            "ind_base": 3, "ind_test": 3}
    _t = render([_row], "alfa", "alfa")
    assert "ИЗДЕРЖКИ ВНУТРЬ: ALFA против ALFA на ОДНИХ И ТЕХ ЖЕ стартах (T-270)" in _t, _t
    assert "различается только книга издержек" in _t, _t
    assert "Вердикт по ноге - СЧЁТ ПОБЕД ПО ОКНАМ. Медианы справочны." in _t, _t
    print("самопроверка t295_profile_pair: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--test", default="cent", choices=("robo", "cent", "alfa"))
    ap.add_argument("--months", type=int, default=24)
    ap.add_argument("--test-months", type=int, default=None,
                    help="T-302: длина окна у ТЕСТОВОЙ стороны. Задать вместе с "
                         "одинаковыми --base и --test - и прибор сравнит не книги "
                         "издержек, а ДЛИНЫ ОКНА на общих стартах")
    ap.add_argument("--legs", default=",".join(LEGS))
    ap.add_argument("--min-pairs", type=int, default=20)
    ap.add_argument("--edges", type=int, default=0,
                    help="T-298: первые N стартов против последних N, без перекрытия окон")
    ap.add_argument("--control", action="store_true",
                    help="КОНТРОЛЬ: две половины одного профиля по дате вместо двух профилей")
    ap.add_argument("--allow-mixed", action="store_true",
                    help="считать даже на смешанном по издержкам корпусе (скажи зачем)")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    legs = [s.strip().upper() for s in a.legs.split(",") if s.strip()]
    # ДОПУСК ПО ОДНОРОДНОСТИ ИЗДЕРЖЕК (T-296, 14.09). Этот прибор уже выдал ложный
    # вывод "порядок держится, корреляция 0.92", сравнив пад 0.3 против карточек БЕЗ
    # пада вовсе: издержки оказались не внутрь, а наружу. Смесь режимов усреднять
    # нельзя, поэтому прибор отказывается считать до того, как посчитает.
    import corpus_costs
    import t260_daily_runner as dr
    profiles = (a.base,) if (a.edges or a.control) else (a.base, a.test)
    dirs = [dr.catalog_dir(s, prof, m) for prof in profiles for s in legs
            for m in {a.months, a.test_months or a.months}]
    dirs = [d for d in dirs if os.path.isdir(d)]
    try:
        pads = corpus_costs.require_uniform(dirs)
    except corpus_costs.MixedCosts as e:
        if not a.allow_mixed:
            print(str(e), file=sys.stderr)
            print("клапан: --allow-mixed, и тогда скажи в отчёте, зачем", file=sys.stderr)
            return 2
        pads = {}
        print("[t295] СЧИТАЮ НА СМЕШАННОМ КОРПУСЕ по требованию ключа --allow-mixed",
              file=sys.stderr)
    if pads:
        by_prof = {}
        for d, v in pads.items():
            key = a.base if ("_%s_" % a.base.upper()) in d.upper() or "DAILY" in d.upper() else a.test
            by_prof.setdefault(key, set()).add(v)
        def _shown(vals):
            named = sorted(x for x in vals if x is not None)
            return (", ".join("%.2f" % x for x in named) or "-") +                    ("" if None not in vals else " (часть без пометки)")
        print("пады корпусов: " + ", ".join("%s %s" % (k, _shown(v))
                                            for k, v in sorted(by_prof.items())), flush=True)
    print("читаю корпуса: %s и %s, ног %d" % (a.base, a.test, len(legs)), flush=True)
    if a.edges:
        whole = collect(a.base, a.months, legs,
                        only=edge_names(a.base, a.months, legs, a.edges))
        base, test, clean = split_edges(whole, a.edges, a.months)
        if not base:
            print("на каждую ногу нужно хотя бы %d стартов" % (2 * a.edges))
            return 1
        if not clean:
            print("ОТКАЗ: при %d краевых стартах окна ВСЁ РАВНО перекрываются - "
                  "возьми меньше или корпус с более длинным диапазоном" % a.edges)
            return 2
        rows = []
        for s in sorted(set(base) & set(test)):
            bi = [v[0] for v in base[s].values()]
            ti = [v[0] for v in test[s].values()]
            bf = [v[1] for v in base[s].values()]
            tf = [v[1] for v in test[s].values()]
            bm, tm, bfm, tfm = med(bi), med(ti), med(bf), med(tf)
            rows.append({"leg": s, "pairs": min(len(bi), len(ti)),
                         "base_income": bm, "test_income": tm,
                         "base_floor": bfm, "test_floor": tfm,
                         "base_floors": len(set(round(v, 2) for v in bf)),
                         "test_floors": len(set(round(v, 2) for v in tf)),
                         "base_trades": med([v[2] for v in base[s].values()]),
                         "test_trades": med([v[2] for v in test[s].values()]),
                         "base_ratio": bm / bfm if bfm else float("nan"),
                         "test_ratio": tm / tfm if tfm else float("nan"),
                         "won": 0, "lost": 0, "tied": 0})
        txt = render(rows, a.base + "-ранние", a.base + "-поздние")
        txt = txt.replace("Вердикт по ноге - СЧЁТ ПОБЕД ПО ОКНАМ. Медианы справочны.",
                          "T-298: края корпуса, окна НЕ перекрываются (проверено) - "
                          "парного счёта нет, смотрим только ПОРЯДОК.")
    elif a.control:
        # КОНТРОЛЬ: обе половины из ОДНОГО корпуса, различаются только временем.
        # Пары здесь не общие старты (их нет - половины не пересекаются), поэтому
        # парный счёт по окнам не считается; смысл контроля в ПОРЯДКЕ НОГ.
        whole = collect(a.base, a.months, legs)
        base, test = split_halves(whole)
        rows = []
        for s in sorted(set(base) & set(test)):
            if len(base[s]) < a.min_pairs or len(test[s]) < a.min_pairs:
                continue
            bi = [v[0] for v in base[s].values()]
            ti = [v[0] for v in test[s].values()]
            bf = [v[1] for v in base[s].values()]
            tf = [v[1] for v in test[s].values()]
            bm, tm = med(bi), med(ti)
            bfm, tfm = med(bf), med(tf)
            rows.append({"leg": s, "pairs": min(len(bi), len(ti)),
                         "base_income": bm, "test_income": tm,
                         "base_floor": bfm, "test_floor": tfm,
                         "base_trades": med([v[2] for v in base[s].values()]),
                         "test_trades": med([v[2] for v in test[s].values()]),
                         "base_ratio": bm / bfm if bfm else float("nan"),
                         "test_ratio": tm / tfm if tfm else float("nan"),
                         "won": 0, "lost": 0, "tied": 0})
        txt = render(rows, a.base + "-ранние", a.base + "-поздние")
        txt = txt.replace("Вердикт по ноге - СЧЁТ ПОБЕД ПО ОКНАМ. Медианы справочны.",
                          "КОНТРОЛЬ: половины НЕ пересекаются, парный счёт по окнам "
                          "невозможен - смотрим только ПОРЯДОК.")
    else:
        tm = a.test_months or a.months
        base = collect(a.base, a.months, legs)
        test = collect(a.test, tm, legs)
        rows = compare(base, test, a.min_pairs)
        txt = render(rows, a.base, a.test)
        if tm != a.months:
            # СЧЁТ ОКОН ЗДЕСЬ БЕССМЫСЛЕН, И СКАЗАТЬ ЭТО ОБЯЗАНО САМО (T-302, 15.09):
            # доход растёт с длиной окна почти линейно, поэтому длинная сторона
            # выигрывает каждое окно по построению, а не по существу. Сравнивается
            # ТОЛЬКО порядок мест; уровни на разных длинах несравнимы вовсе.
            txt = txt.replace(
                "Вердикт по ноге - СЧЁТ ПОБЕД ПО ОКНАМ. Медианы справочны.",
                "ДЛИНЫ ОКНА %d против %d мес: счёт окон НЕ читать - доход растёт с "
                "длиной окна, и длинная сторона выигрывает по построению. Судится "
                "ТОЛЬКО ПОРЯДОК мест." % (a.months, tm))
            head = ("ИЗДЕРЖКИ ВНУТРЬ: %s против %s на ОДНИХ И ТЕХ ЖЕ стартах (T-270)"
                    % (a.test.upper(), a.base.upper()))
            new_head = ("ДЛИНА ОКНА ВНУТРЬ: %s, окно %d мес против %d мес, старты общие "
                        "(T-302)" % (a.base.upper(), a.months, tm))
            # ЗАМЕНА ОБЯЗАНА СОСТОЯТЬСЯ, А НЕ "ПОПЫТАТЬСЯ": строка, которой нет,
            # заменяется молча и отчёт уезжает оператору с чужим заголовком
            assert head in txt, "заголовок отчёта изменился - поправить подстановку"
            txt = txt.replace(head, new_head)
            txt = txt.replace("различается только книга издержек",
                              "различается только ДЛИНА ОКНА")
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    io.open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8",
            newline="\n").write(json.dumps(
                {"base": a.base, "test": a.test, "months": a.months,
                 "test_months": a.test_months or a.months, "rows": rows},
                ensure_ascii=False, indent=1))
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
