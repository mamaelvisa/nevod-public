# -*- coding: utf-8 -*-
"""T-452: переносится ли доход/пол у КОНФИГОВ, или переносятся только его половины.

ЗАЧЕМ. Критерий отбора чемпиона записан в реестре дословно: "passport lab-4y +
income/floor (liquidation)". То есть конфиг выбирается по ОТНОШЕНИЮ дохода к полу.
А T-450 нашёл у НОГ, что именно отношение и оказывается самой хрупкой величиной:
кэш за год переносится между половинами окна с rho +0.938, требуемый капитал с
+0.835, а их частное только с +0.229. Механизм арифметический - дрейфы числителя и
знаменателя независимы, и дробь теряет порядок, - значит он от природы кандидата не
зависит и обязан повториться на конфигах. Если повторится, под вопросом способ
отбора во всех кампаниях, а не одна таблица.

МАШИННОГО ВРЕМЕНИ ОПЫТ НЕ ПРОСИТ. В run_catalog лежат пять пулов кампаний по 100
карточек (AUDCAD, NZDUSD, EURCHF, EURGBP, GBPCHF), все ПЛАТНЫЕ, все на паде 0.3 -
то есть внутри конвейера, и разрыв в нуле из T-448 к ним не относится. У всех 500
есть часовые кривые и циклы, а половины окна режутся тем же приёмом, что в T-450.

ДОХОД ПОЛОВИНЫ СЧИТАЕТСЯ ПО РЫНКУ, А НЕ ПО ЗАКРЫТЫМ ЦИКЛАМ, И ЭТО НЕ ПРИДИРКА.
Цикл, открытый до границы и закрытый после, при наивном счёте достаётся ЦЕЛИКОМ
одной половине: первая недосчитывается, вторая приписывает себе чужую работу. Ровно
эта подмена однажды превратила 48 прибыльных месяцев из 50 в 44, а худший месяц
-5.8% в -19.2%. Поэтому здесь

    доход половины = сумма закрытых в ней циклов + плавающее на правой границе
                     - плавающее на левой границе,

и самопроверка требует, чтобы доходы двух половин в сумме дали доход всего окна.

ПОЛ ПОЛОВИНЫ - модуль самого глубокого плавающего внутри неё. Он не аддитивен и не
обязан им быть: пол целого окна это максимум из полов половин, что тоже проверяется.

ГРАНИЦА, КОТОРУЮ НАДО ДЕРЖАТЬ В ГОЛОВЕ ПРИ ЧТЕНИИ. Кампания выбирает не из всего
пула, а ВНУТРИ паспортных ворот. Здесь меряется весь пул, значит вывод получается
про ФОРМУ критерия, а не про конкретных чемпионов: сказать "чемпион такой-то выбран
шумом" эти числа не позволяют.

ЗАПУСК:
    python -X utf8 scripts/t452_criterion_shape.py
    python -X utf8 scripts/t452_criterion_shape.py --self-test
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

import costbook                                                   # noqa: E402
from provenance import stamp                                      # noqa: E402

POOL_MASK = os.path.join("run_catalog", "T274_POOL_*_PAD0p30")
#: величины, которые сравниваются между собой. Знак "куда лучше" тут не нужен:
#: меряется перенос ПОРЯДКА, а не выбор.
QUANTITIES = ("доход", "пол", "доход/пол")


# ------------------------------------------------------------------ карточки

def curves(card: dict):
    """(часы [(epoch, floating)], циклы [(epoch, profit)]) одной карточки.

    Стороны складываются, как это делает t268_mutual_aid.load_legs: плавающее
    конфига это сумма плавающих его сторон в тот же час."""
    pay = card.get("payload") or card
    hc = pay.get("hourly_curves") or {}
    ep = (hc.get("long") or {}).get("hour_epoch") or []
    import closed_hours as CH                      # T-525: floating_at() of a cut edge on a closed hour must see the standing basket, so a closed hour carries the last live value
    tot = CH.sum_sides((hc.get("long") or {}).get("floating_close"), (hc.get("short") or {}).get("floating_close"), len(ep))
    hours = [(int(e), tot[i]) for i, e in enumerate(ep)]
    cyc = []
    for c in (pay.get("cycles") or []):
        if not c.get("closed"):
            continue
        try:
            import datetime as _dt
            t = int(_dt.datetime.strptime(str(c["close_time"])[:19].replace("T", " "),
                                          "%Y-%m-%d %H:%M:%S")
                    .replace(tzinfo=_dt.timezone.utc).timestamp())
        except (KeyError, ValueError, TypeError):
            continue
        cyc.append((t, float(c.get("profit") or 0.0)))
    cyc.sort()
    return hours, cyc


def floating_at(hours, t) -> float:
    """Плавающее на последнем часе СТРОГО раньше t. До первого часа - ноль."""
    val = 0.0
    for e, fl in hours:
        if e >= t:
            break
        val = fl
    return val


def income_floor(hours, cyc, t0, t1):
    """(доход по рынку, пол) на полуинтервале [t0, t1).

    Доход = закрытое внутри + приращение плавающего на границах. Пол = модуль
    самого глубокого плавающего внутри; если плавающее нигде не уходило в минус,
    пол равен нулю и отношение не определено."""
    closed = sum(p for e, p in cyc if t0 <= e < t1)
    inc = closed + floating_at(hours, t1) - floating_at(hours, t0)
    inside = [fl for e, fl in hours if t0 <= e < t1]
    floor = abs(min(inside)) if inside and min(inside) < 0.0 else 0.0
    return inc, floor


def ratio(inc, floor):
    """Доход на пол. Нулевой пол ответа не имеет - None, а не бесконечность."""
    return (inc / floor) if floor and floor > 0.0 else None


# -------------------------------------------------------------------- пулы

def pool_files(d: str) -> list:
    """Файлы карточек одного пула, по имени. Порядок к деньгам отношения не имеет
    и потому отбором не является."""
    return sorted(glob.glob(os.path.join(d, "*.json"))
                  + glob.glob(os.path.join(d, "*.json.gz")))


def read_card(path: str):
    """Одна карточка с диска или None, если не читается."""
    from python_bridge.catalog import cardfile
    try:
        return cardfile.read_json(path)
    except (OSError, ValueError):
        return None


def window_of(paths) -> tuple:
    """Общее окно пула. ЧИТАЕТСЯ ПОТОКОМ, карточка за карточкой: сто карточек по
    паре мегабайт разом занимают гигабайты в памяти, а рядом идут прогоны."""
    lo, hi = None, None
    for p in paths:
        c = read_card(p)
        if c is None:
            continue
        h, _ = curves(c)
        if h:
            lo = h[0][0] if lo is None else min(lo, h[0][0])
            hi = h[-1][0] if hi is None else max(hi, h[-1][0])
        del c, h
    return (lo or 0, hi or 0)


def measure_pool(paths, books: dict = None) -> list:
    """По каждой карточке - три величины на каждой половине окна.

    Два прохода по файлам вместо одного по памяти: первый находит окно, второй
    считает. Лишний раз читать с диска дешевле, чем держать пул в оперативке."""
    if paths and isinstance(paths[0], tuple):
        # совместимость с самопроверкой: список (имя, карточка) уже в памяти
        pairs = paths
        es = []
        for _p, c in pairs:
            h, _ = curves(c)
            if h:
                es.extend((h[0][0], h[-1][0]))
        t0, t1 = (min(es), max(es)) if es else (0, 0)
    else:
        pairs = None
        t0, t1 = window_of(paths)
    mid = t0 + (t1 - t0) // 2
    rows = []
    src = pairs if pairs is not None else ((p, None) for p in paths)
    for p, c in src:
        if c is None:
            c = read_card(p)
            if c is None:
                continue
            if books is not None:
                st = costbook.book_of(c)["state"]
                books[st] = books.get(st, 0) + 1
        hours, cyc = curves(c)
        if not hours:
            continue
        ia, fa = income_floor(hours, cyc, t0, mid)
        ib, fb = income_floor(hours, cyc, mid, t1 + 1)
        rows.append({"card": os.path.basename(p),
                     "income_a": ia, "income_b": ib,
                     "floor_a": fa, "floor_b": fb,
                     "ratio_a": ratio(ia, fa), "ratio_b": ratio(ib, fb)})
        del c, hours, cyc
    return rows


def transfer(rows: list, name: str = "") -> list:
    """rho и цена переноса по трём величинам, В ОБЕ стороны раскола."""
    import rank_signal
    out = []
    pairs = (("доход", "income_a", "income_b"),
             ("пол", "floor_a", "floor_b"),
             ("доход/пол", "ratio_a", "ratio_b"))
    for title, ka, kb in pairs:
        good = [r for r in rows if r[ka] is not None and r[kb] is not None]
        a = [float(r[ka]) for r in good]
        b = [float(r[kb]) for r in good]
        fwd = rank_signal.signal(a, b, "%s %s" % (name, title))
        bwd = rank_signal.signal(b, a, "%s %s" % (name, title))
        out.append({"leg": name, "quantity": title, "n": len(good),
                    "rho": fwd.get("rho"),
                    "ratio_fwd": fwd.get("ratio"), "ratio_back": bwd.get("ratio"),
                    "allowed": bool(fwd.get("allowed") and bwd.get("allowed")),
                    "verdict": fwd.get("verdict")})
    return out


# ---------------------------------------------------- разность вместо дроби

#: сетка лямбд для формы "доход минус лямбда x пол". Печатается ВСЯ: выбрать
#: лучшую точку значило бы повторить тот самый винеровский отбор, против
#: которого вся работа и ведётся (T-455).
LAMBDAS = (0.0, 0.1, 0.25, 0.5, 1.0, 2.0, 4.0)


def meaning_lambda(rows: list):
    """Лямбда СО СМЫСЛОМ, а не с лучшим rho: медианная эффективность самого пула.

    Считается как медиана дохода делить на медиану пола по первой половине окна.
    Экономически это "сколько пул зарабатывает на единицу занятых денег", то есть
    цена капитала по самому пулу. Важно, что она посчитана ДО всякого сравнения и
    от исхода не зависит."""
    inc = sorted(float(r["income_a"]) for r in rows)
    flo = sorted(float(r["floor_a"]) for r in rows if float(r["floor_a"]) > 0)
    if not inc or not flo:
        return None
    mi = inc[len(inc) // 2]
    mf = flo[len(flo) // 2]
    return (mi / mf) if mf > 0 else None


def linear_transfer(rows: list, name: str = "", lambdas=LAMBDAS) -> list:
    """rho для формы доход - lambda x пол по всей сетке лямбд, в обе стороны."""
    import rank_signal
    out = []
    for lam in lambdas:
        a, b = [], []
        for r in rows:
            a.append(float(r["income_a"]) - lam * float(r["floor_a"]))
            b.append(float(r["income_b"]) - lam * float(r["floor_b"]))
        fwd = rank_signal.signal(a, b, "%s lam=%.2f" % (name, lam))
        bwd = rank_signal.signal(b, a, "%s lam=%.2f" % (name, lam))
        out.append({"leg": name, "lam": lam, "n": len(a), "rho": fwd.get("rho"),
                    "ratio_fwd": fwd.get("ratio"), "ratio_back": bwd.get("ratio"),
                    "allowed": bool(fwd.get("allowed") and bwd.get("allowed")),
                    "verdict": fwd.get("verdict")})
    return out


def dip_of(cur: list) -> dict:
    """Где кривая ПРОВИСАЕТ и насколько глубоко.

    Зачем это отдельной величиной: кривая оказалась не монотонной, а U-образной, и
    вся мысль задачи держится на том, ГДЕ её минимум. Если минимум стоит там, где
    два слагаемых сравнимы по величине, то дробь плоха не сама по себе - она
    просто сидит в худшей точке этого семейства."""
    good = [r for r in cur if r["rho"] is not None]
    if not good:
        return {}
    lo = min(good, key=lambda r: r["rho"])
    hi = max(good, key=lambda r: r["rho"])
    return {"lam_min": lo["lam"], "rho_min": lo["rho"],
            "lam_max": hi["lam"], "rho_max": hi["rho"],
            "depth": hi["rho"] - lo["rho"],
            "monotone": bool(good[0]["rho"] <= lo["rho"] + 1e-12
                             or good[-1]["rho"] <= lo["rho"] + 1e-12)}


def steps_between(lam_a, lam_b) -> int:
    """Сколько столбцов сетки между двумя лямбдами. Нужно, чтобы утверждение
    "лямбда со смыслом сидит в провале" было ЧИСЛОМ, а не впечатлением."""
    if lam_a is None or lam_b is None:
        return -1
    g = list(LAMBDAS)
    return abs(g.index(_nearest(lam_a)) - g.index(_nearest(lam_b)))


def render_linear(by_leg_lin: dict, by_leg: dict, meanings: dict) -> str:
    """Кривая целиком плюс дробь рядом. Лучшая точка НЕ выделяется намеренно."""
    L = ["РАЗНОСТЬ ВМЕСТО ДРОБИ: rho для формы доход - lambda x пол (T-455).",
         "Кривая печатается ЦЕЛИКОМ. Лямбда со СМЫСЛОМ помечена знаком !: это",
         "медианная эффективность пула, посчитанная до сравнения. Любая другая",
         "точка кривой, выбранная по лучшему rho, была бы подгонкой.", ""]
    head = "  %-8s %-9s" % ("нога", "дробь")
    head += " ".join("%7.2f" % x for x in LAMBDAS)
    L.append(head)
    better = 0
    gate = 0
    for leg in sorted(by_leg_lin):
        frac = None
        for r in by_leg.get(leg, []):
            if r["quantity"] == "доход/пол":
                frac = r["rho"]
        cells = []
        best_at_meaning = None
        lam_m = meanings.get(leg)
        for r in by_leg_lin[leg]:
            mark = "!" if (lam_m is not None
                           and abs(r["lam"] - _nearest(lam_m)) < 1e-12) else " "
            cells.append("%+6.3f%s" % (r["rho"] if r["rho"] is not None else 0.0,
                                       mark))
            if mark == "!":
                best_at_meaning = r
        L.append("  %-8s %+8.3f  %s" % (leg, frac if frac is not None else 0.0,
                                        " ".join(cells)))
        if best_at_meaning and frac is not None and best_at_meaning["rho"] > frac:
            better += 1
        if best_at_meaning and best_at_meaning["allowed"]:
            gate += 1
    n = len(by_leg_lin)
    L.append("")
    L.append("ЛЯМБДА СО СМЫСЛОМ ПО НОГАМ: %s"
             % ", ".join("%s %.3f" % (k, v) for k, v in sorted(meanings.items())
                         if v is not None))
    L.append("СЧЁТ ПАРНЫЙ, ПО НОГАМ (на лямбде со смыслом):")
    L.append("  разность переносится ЛУЧШЕ дроби: %d из %d" % (better, n))
    L.append("  разность прошла полные ворота: %d из %d" % (gate, n))
    L.append("")
    L.append("ГДЕ КРИВАЯ ПРОВИСАЕТ - И СИДИТ ЛИ ТАМ ЛЯМБДА СО СМЫСЛОМ:")
    L.append("  %-8s %9s %9s %9s %9s %8s  %s"
             % ("нога", "мин при", "rho мин", "макс при", "rho макс", "шагов",
                "монотонна"))
    near = mono = 0
    for leg in sorted(by_leg_lin):
        d = dip_of(by_leg_lin[leg])
        if not d:
            continue
        st = steps_between(meanings.get(leg), d["lam_min"])
        if 0 <= st <= 1:
            near += 1
        if d["monotone"]:
            mono += 1
        L.append("  %-8s %9.2f %+9.3f %9.2f %+9.3f %8d  %s"
                 % (leg, d["lam_min"], d["rho_min"], d["lam_max"], d["rho_max"],
                    st, "да" if d["monotone"] else "НЕТ"))
    L.append("  лямбда со смыслом стоит в провале или рядом с ним: %d из %d"
             % (near, n))
    L.append("  кривая монотонна: %d из %d" % (mono, n))
    return chr(10).join(L)


def _nearest(lam):
    """Ближайшая лямбда сетки к лямбде со смыслом - чтобы пометка встала в столбец."""
    return min(LAMBDAS, key=lambda x: abs(x - lam))


# ------------------------------------------- операционный перевод находки

#: отрыв чемпиона, ниже которого выбор между первым и вторым местом
#: неотличим от монетки при непереносимом ранге
COINFLIP_GAP = 1.10
CHAMPIONS = os.path.join("run_catalog", "T215_CHAMPIONS", "champions.json")


def champion_gaps(path: str = CHAMPIONS) -> dict:
    """ОТРЫВ ЧЕМПИОНА ОТ ВТОРОГО МЕСТА по реестру, поногово.

    Зачем это рядом с находкой про перенос ранга. Вывод "критерий не переносится"
    сам по себе не говорит, насколько плох КОНКРЕТНЫЙ чемпион: если он оторван от
    второго места вдвое, ошибка порядка его не достанет, а если отрыв 1.01, то
    выбор между двумя первыми - монетка, разыгранная метрикой без сигнала.
    Именно этот множитель и переводит находку в решение."""
    doc = json.load(io.open(path, encoding="utf-8"))
    rows = doc if isinstance(doc, list) else (doc.get("champions")
                                              or list(doc.values()))
    out = {}
    for r in rows:
        if not isinstance(r, dict) or not r.get("symbol"):
            continue
        top = r.get("top") or []
        first = float(top[0]["score"]) if top and top[0].get("score") else None
        second = float(top[1]["score"]) if len(top) > 1 and top[1].get("score")             else None
        out[r["symbol"]] = {
            "run_id": r.get("run_id"), "first": first, "second": second,
            "gap": (first / second) if (first and second) else None,
            "candidates": len(top),
            "coinflip": bool(first and second and (first / second) < COINFLIP_GAP),
            "objective": r.get("objective"),
        }
    return out


def render_gaps(gaps: dict, highlight=()) -> list:
    L = ["ОТРЫВ ЧЕМПИОНА ОТ ВТОРОГО МЕСТА - ОПЕРАЦИОННЫЙ ПЕРЕВОД НАХОДКИ ПРО РАНГ.",
         "Где отрыв велик, непереносимость порядка чемпиона не достаёт. Где отрыв",
         "около единицы, выбор между двумя первыми разыгран метрикой без сигнала.",
         "  %-8s %9s %9s %8s %6s  %s"
         % ("нога", "1 место", "2 место", "отрыв", "канд.", "чтение")]
    flip = 0
    for sym in sorted(gaps):
        g = gaps[sym]
        if g["gap"] is None:
            L.append("  %-8s %9s %9s %8s %6d  один кандидат - выбора не было"
                     % (sym, ("%.2f" % g["first"]) if g["first"] else "-", "-", "-",
                        g["candidates"]))
            continue
        if g["coinflip"]:
            flip += 1
        L.append("  %-8s %9.2f %9.2f %7.2fx %6d  %s%s"
                 % (sym, g["first"], g["second"], g["gap"], g["candidates"],
                    "МОНЕТКА" if g["coinflip"] else "отрыв держит",
                    "  <- в корзине" if sym in highlight else ""))
    L.append("  ног, где чемпион в пределах %.0f%% от второго места: %d из %d"
             % (100.0 * (COINFLIP_GAP - 1.0), flip, len(gaps)))
    return L


# ------------------------------------------------------------------- печать

def _f(x, fmt="%.2f"):
    return "-" if x is None else fmt % x


def render(by_leg: dict, header: str) -> str:
    L = [header, ""]
    L.append("ПЕРЕНОС ПОРЯДКА КОНФИГОВ С ПОЛОВИНЫ ОКНА НА ПОЛОВИНУ")
    L.append("  %-10s %-11s %5s %8s %10s %10s  %s"
             % ("нога", "величина", "n", "rho", "цена A->B", "цена B->A", "вердикт"))
    for leg in sorted(by_leg):
        for r in by_leg[leg]:
            L.append("  %-10s %-11s %5d %+8.3f %10s %10s  %s"
                     % (leg, r["quantity"], r["n"],
                        r["rho"] if r["rho"] is not None else 0.0,
                        _f(r["ratio_fwd"]), _f(r["ratio_back"]),
                        "ГОДЕН" if r["allowed"] else r["verdict"]))
        L.append("")
    # СЧЁТ ПО НОГАМ - ЭТО И ЕСТЬ ВЕРДИКТ, а не медиана rho: правило проекта
    # требует судить парно, окно за окном, и считать победы.
    wins = {q: 0 for q in QUANTITIES}
    gate = {q: 0 for q in QUANTITIES}
    for leg in by_leg:
        d = {r["quantity"]: r for r in by_leg[leg]}
        for q in QUANTITIES:
            if d.get(q) and d[q]["allowed"]:
                gate[q] += 1
        rr = d.get("доход/пол")
        for q in ("доход", "пол"):
            if d.get(q) and rr and d[q]["rho"] is not None and rr["rho"] is not None:
                if d[q]["rho"] > rr["rho"]:
                    wins[q] += 1
    n = len(by_leg)
    L.append("СЧЁТ ПО НОГАМ (парно, а не медианой):")
    L.append("  ворота rho > 0.4 и цена переноса меньше разброса В ОБЕ стороны прошли:")
    for q in QUANTITIES:
        L.append("    %-11s %d из %d" % (q, gate[q], n))
    L.append("  величина переносится ЛУЧШЕ, чем доход/пол:")
    for q in ("доход", "пол"):
        L.append("    %-11s %d из %d" % (q, wins[q], n))
    return "\n".join(L)


# ---------------------------------------------------------------- самопроверка

def _stamp(epoch) -> str:
    """UTC-строка вида, который кладут карточки. Время СЧИТАЕТСЯ, а не угадывается:
    самопроверка на угаданном времени один раз уже показала ложную зелень, потому
    что "через границу" попало на 15-й час при середине окна на 199-м."""
    import datetime as _dt
    return _dt.datetime.utcfromtimestamp(int(epoch)).strftime("%Y-%m-%d %H:%M:%S")


def _synth_card():
    """Карточка с известными числами: ровный час, один цикл в каждой половине и
    один ЧЕРЕЗ границу - именно он ловит подмену по закрытым циклам."""
    base = 1600000000
    hours = 400
    ep = [base + h * 3600 for h in range(hours)]
    # плавающее: ныряет до -100 в первой половине и до -40 во второй
    fl = []
    for h in range(hours):
        if h < 100:
            fl.append(-h)
        elif h < 200:
            fl.append(-(200 - h))
        elif h < 300:
            fl.append(-(h - 200) * 0.4)
        else:
            fl.append(-(400 - h) * 0.4)
    cycles = [{"closed": True, "profit": 10.0, "close_time": _stamp(base + 3 * 3600)}]
    return {"payload": {"hourly_curves": {"long": {"hour_epoch": ep,
                                                   "floating_close": fl},
                                          "short": {}},
                        "cycles": cycles}}


def self_test() -> int:
    card = _synth_card()
    hours, cyc = curves(card)
    assert len(hours) == 400 and hours[0][1] == 0.0, hours[:2]
    # 1. плавающее до первого часа - ноль, а не первое значение
    assert floating_at(hours, hours[0][0]) == 0.0
    assert floating_at(hours, hours[5][0]) == hours[4][1]
    # 2. ТОЖДЕСТВО ПО РЫНКУ: доходы половин в сумме дают доход всего окна.
    #    Это и есть защита от подмены закрытыми циклами.
    t0, t1 = hours[0][0], hours[-1][0] + 1
    mid = t0 + (t1 - t0) // 2
    whole, wfloor = income_floor(hours, cyc, t0, t1)
    ia, fa = income_floor(hours, cyc, t0, mid)
    ib, fb = income_floor(hours, cyc, mid, t1)
    assert abs((ia + ib) - whole) < 1e-9, (ia, ib, whole)
    # 3. пол целого окна равен максимуму полов половин
    assert abs(wfloor - max(fa, fb)) < 1e-9, (wfloor, fa, fb)
    assert fa > fb, (fa, fb)          # первая половина ныряет глубже - так построено
    # 4. цикл ЧЕРЕЗ границу не достаётся целиком одной половине: сдвигаем его
    #    закрытие за середину и требуем, чтобы сумма половин не изменилась
    card2 = _synth_card()
    base = hours[0][0]
    assert mid > base + 3 * 3600, (mid, base)
    card2["payload"]["cycles"] = [{"closed": True, "profit": 10.0,
                                   "close_time": _stamp(base + 250 * 3600)}]
    h2, c2 = curves(card2)
    i2a, _ = income_floor(h2, c2, t0, mid)
    i2b, _ = income_floor(h2, c2, mid, t1)
    w2, _ = income_floor(h2, c2, t0, t1)
    assert abs((i2a + i2b) - w2) < 1e-9, (i2a, i2b, w2)
    assert abs(w2 - whole) < 1e-9, (w2, whole)
    # цикл ушёл во вторую половину: первая обязана потерять его прибыль,
    # вторая приобрести, а сумма - остаться той же
    assert base + 250 * 3600 >= mid, "тестовый цикл не перешёл границу"
    assert abs(i2a - ia) > 1e-9, "цикл переехал, а первая половина не заметила"
    assert abs(i2b - ib) > 1e-9, "цикл переехал, а вторая половина не заметила"
    # 5. нулевой пол не даёт бесконечности
    assert ratio(5.0, 0.0) is None and abs(ratio(5.0, 2.0) - 2.5) < 1e-9
    # 6. незакрытые циклы в доход не идут
    card3 = _synth_card()
    card3["payload"]["cycles"] = [{"closed": False, "profit": 999.0,
                                   "close_time": _stamp(base + 3 * 3600)}]
    _h3, c3 = curves(card3)
    assert c3 == [], c3
    # 7. перенос считается по трём величинам и в обе стороны
    rows = [{"income_a": i, "income_b": i * 1.1 + (i % 3),
             "floor_a": 100.0 + i, "floor_b": 100.0 + i * 0.9,
             "ratio_a": None, "ratio_b": None} for i in range(1, 21)]
    for r in rows:
        r["ratio_a"] = ratio(r["income_a"], r["floor_a"])
        r["ratio_b"] = ratio(r["income_b"], r["floor_b"])
    tr = transfer(rows, "синтетика")
    assert [x["quantity"] for x in tr] == list(QUANTITIES), tr
    assert all(x["n"] == 20 for x in tr), tr
    assert tr[0]["rho"] > 0.9 and tr[1]["rho"] > 0.9, tr
    # 8. таблица несёт счёт по ногам, а не только медианы
    txt = render({"СИНТ": tr}, "шапка")
    assert "СЧЁТ ПО НОГАМ" in txt and "шапка" in txt and "доход/пол" in txt
    # 9. РАЗНОСТЬ ВМЕСТО ДРОБИ: лямбда со смыслом считается из пула, кривая целиком
    lr = [{"income_a": float(i), "income_b": float(i) * 1.05,
           "floor_a": 100.0 + i, "floor_b": 100.0 + i * 0.95,
           "ratio_a": None, "ratio_b": None} for i in range(1, 31)]
    for r in lr:
        r["ratio_a"] = ratio(r["income_a"], r["floor_a"])
        r["ratio_b"] = ratio(r["income_b"], r["floor_b"])
    lam = meaning_lambda(lr)
    assert lam is not None and lam > 0, lam
    # лямбда со смыслом = медиана дохода / медиана пола, и это проверяется числом
    # ИМЕНА ЗДЕСЬ СВОИ: ia и fa выше заняты доходом и полом половины, и повторное
    # их использование один раз уже уронило самопроверку на вычитании списка
    inc_sorted = sorted(r["income_a"] for r in lr)
    flo_sorted = sorted(r["floor_a"] for r in lr)
    assert abs(lam - inc_sorted[len(inc_sorted) // 2]
               / flo_sorted[len(flo_sorted) // 2]) < 1e-12, lam
    cur = linear_transfer(lr, "синт")
    assert [x["lam"] for x in cur] == list(LAMBDAS), cur
    # при лямбде ноль форма ОБЯЗАНА совпасть с чистым доходом
    plain = transfer(lr, "синт")[0]
    assert abs(cur[0]["rho"] - plain["rho"]) < 1e-12, (cur[0], plain)
    # пометка лямбды со смыслом встаёт в столбец сетки, а не мимо
    assert _nearest(lam) in LAMBDAS
    txt2 = render_linear({"СИНТ": cur}, {"СИНТ": transfer(lr, "СИНТ")},
                         {"СИНТ": lam})
    assert "!" in txt2 and "СЧЁТ ПАРНЫЙ" in txt2 and "была бы подгонкой" in txt2
    # провал кривой: величина считается, монотонность распознаётся честно
    d = dip_of(cur)
    assert d["rho_min"] <= d["rho_max"], d
    assert d["lam_min"] in LAMBDAS and d["lam_max"] in LAMBDAS, d
    assert abs(d["depth"] - (d["rho_max"] - d["rho_min"])) < 1e-12, d
    # монотонная кривая: минимум обязан стоять на краю
    upward = [{"lam": x, "rho": 0.1 * i, "n": 5, "ratio_fwd": 0.1,
               "ratio_back": 0.1, "allowed": True, "verdict": "-", "leg": "U"}
              for i, x in enumerate(LAMBDAS)]
    assert dip_of(upward)["monotone"] is True, dip_of(upward)
    # U-образная: минимум в середине, монотонной не считается
    ushape = []
    for i, x in enumerate(LAMBDAS):
        ushape.append({"lam": x, "rho": abs(i - len(LAMBDAS) // 2) * 0.1,
                       "n": 5, "ratio_fwd": 0.1, "ratio_back": 0.1,
                       "allowed": True, "verdict": "-", "leg": "U"})
    assert dip_of(ushape)["monotone"] is False, dip_of(ushape)
    assert steps_between(LAMBDAS[0], LAMBDAS[2]) == 2
    assert steps_between(None, LAMBDAS[0]) == -1
    assert "ГДЕ КРИВАЯ ПРОВИСАЕТ" in txt2
    # 10. отрыв чемпиона: монетка распознаётся порогом, один кандидат не ломает
    doc = [{"symbol": "WIDE", "run_id": "a", "top": [{"score": 4.0}, {"score": 2.0}]},
           {"symbol": "FLIP", "run_id": "b", "top": [{"score": 2.0}, {"score": 1.99}]},
           {"symbol": "ONE", "run_id": "c", "top": [{"score": 1.0}]},
           {"symbol": "NONE", "run_id": "d", "top": []}]
    import tempfile
    fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                     encoding="utf-8")
    json.dump(doc, fh, ensure_ascii=False)
    fh.close()
    g = champion_gaps(fh.name)
    os.unlink(fh.name)
    assert abs(g["WIDE"]["gap"] - 2.0) < 1e-9 and not g["WIDE"]["coinflip"], g
    assert g["FLIP"]["coinflip"] is True, g["FLIP"]
    assert g["ONE"]["gap"] is None and g["ONE"]["first"] == 1.0, g["ONE"]
    assert g["NONE"]["gap"] is None and g["NONE"]["first"] is None, g["NONE"]
    gtxt = chr(10).join(render_gaps(g, highlight=("FLIP",)))
    assert "МОНЕТКА" in gtxt and "один кандидат" in gtxt and "в корзине" in gtxt
    # 11. карточка без часов пропускается, а не роняет прибор
    assert measure_pool([("пусто", {"payload": {}})]) == []
    # 12. потоковый путь и путь по памяти дают ОДНО И ТО ЖЕ на одной карточке
    mem = measure_pool([("синт", card)])
    assert len(mem) == 1 and abs(mem[0]["income_a"] - ia) < 1e-9, (mem, ia)
    assert abs(mem[0]["floor_a"] - fa) < 1e-9, (mem, fa)
    print("самопроверка t452_criterion_shape: OK")
    return 0


# --------------------------------------------------------------------- главный

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mask", default=POOL_MASK)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T452_criterion_shape.txt"))
    ap.add_argument("--gap", action="store_true",
                    help="отрыв чемпиона от второго места - перевод находки в решение")
    ap.add_argument("--linear", action="store_true",
                    help="T-455: разность вместо дроби, по сохранённому JSON")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.gap:
        gaps = champion_gaps(os.path.join(ROOT, CHAMPIONS))
        mom = ("USDJPY", "NZDCHF", "EURCAD", "GBPCAD", "NZDUSD")
        txt = chr(10).join(render_gaps(gaps, highlight=mom))
        out = a.out.replace("T452_criterion_shape", "T452_champion_gap")
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(
            chr(10).join([
                "ОТРЫВ ЧЕМПИОНА ОТ ВТОРОГО МЕСТА (T-452, операционный перевод)",
                stamp(profile="robo", units={"метрика": "score реестра"},
                      source="run_catalog/T215_CHAMPIONS/champions.json"),
                "", txt, ""]))
        io.open(out[:-4] + ".json", "w", encoding="utf-8", newline=chr(10)).write(
            json.dumps(gaps, ensure_ascii=False, indent=1))
        print(txt)
        print(chr(10) + "записано: " + out)
        return 0
    if a.linear:
        return _linear_main(a)

    import datetime as dt
    by_leg, books, rows_all, wins = {}, {}, {}, None
    for d in sorted(glob.glob(os.path.join(ROOT, a.mask))):
        name = os.path.basename(d)
        leg = name.split("_")[3] if len(name.split("_")) > 3 else name
        paths = pool_files(d)
        if not paths:
            continue
        print("%s: карточек %d" % (leg, len(paths)), flush=True)
        rows = measure_pool(paths, books=books)
        rows_all[leg] = rows
        by_leg[leg] = transfer(rows, leg)
        t0, t1 = window_of(paths)
        wins = "%s..%s" % (dt.datetime.utcfromtimestamp(t0).strftime("%Y-%m-%d"),
                           dt.datetime.utcfromtimestamp(t1).strftime("%Y-%m-%d"))

    head = "\n".join([
        "ФОРМА КРИТЕРИЯ ОТБОРА: ПЕРЕНОСИТСЯ ЛИ ДОХОД/ПОЛ ИЛИ ТОЛЬКО ЕГО ПОЛОВИНЫ"
        " (T-452)",
        stamp(profile="robo", window=wins or "",
              units={"деньги": "USD", "пул": "T274_POOL_*_PAD0p30"},
              source="run_catalog/T274_POOL_*_PAD0p30"),
        costbook.header_line(counts=books),
        "ДОХОД ПОЛОВИНЫ СЧИТАЕТСЯ ПО РЫНКУ: закрытое внутри плюс приращение"
        " плавающего на границах.",
        "ГРАНИЦА: кампания выбирает ВНУТРИ паспортных ворот, а здесь меряется весь"
        " пул - вывод про ФОРМУ критерия, не про конкретных чемпионов.",
    ])
    txt = render(by_leg, head)
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt + "\n")
    io.open(a.out[:-4] + ".json", "w", encoding="utf-8", newline="\n").write(
        json.dumps({"window": wins, "transfer": by_leg,
                    "rows": {k: v for k, v in rows_all.items()}},
                   ensure_ascii=False, indent=1))
    print(txt)
    print("\nзаписано: %s" % a.out)
    return 0


def _linear_main(a) -> int:
    """T-455 по уже посчитанному JSON: ни одной карточки заново не читается."""
    src = a.out[:-4] + ".json"
    d = json.load(io.open(src, encoding="utf-8"))
    rows_all = d["rows"]
    by_leg = d["transfer"]
    lin, meanings = {}, {}
    for leg, rows in sorted(rows_all.items()):
        lin[leg] = linear_transfer(rows, leg)
        meanings[leg] = meaning_lambda(rows)
    head = chr(10).join([
        "РАЗНОСТЬ ВМЕСТО ДРОБИ: ПЕРЕНОСИТСЯ ЛИ ДОХОД МИНУС ЦЕНА КАПИТАЛА (T-455)",
        stamp(profile="robo", window=d.get("window") or "",
              units={"деньги": "USD", "пул": "T274_POOL_*_PAD0p30"},
              source="docs/reports/T452_criterion_shape.json"),
        costbook.header_line(counts={"ПЛАТНАЯ": sum(len(v) for v in rows_all.values())}),
        "СЧЁТА НЕ БЫЛО: доход и пол каждого конфига на обеих половинах взяты из"
        " T-452.",
        "",
    ])
    txt = head + render_linear(lin, by_leg, meanings)
    out = a.out.replace("T452_criterion_shape", "T455_linear_form")
    for _ in range(10):
        try:
            io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt + chr(10))
            break
        except OSError:
            import time as _t
            _t.sleep(3)
    io.open(out[:-4] + ".json", "w", encoding="utf-8", newline=chr(10)).write(
        json.dumps({"window": d.get("window"), "lambdas": list(LAMBDAS),
                    "meaning_lambda": meanings, "linear": lin},
                   ensure_ascii=False, indent=1))
    print(txt)
    print(chr(10) + "записано: " + out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
