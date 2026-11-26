# -*- coding: utf-8 -*-
"""T-411: ВИРТУАЛЬНЫЙ ПОЛ - НАГРАЖДАЕТ ЛИ ОТБОР УДАЧУ В НАЧАЛЕ ОКНА.

ЗАМЕЧАНИЕ ОПЕРАТОРА 21.09, дословно: "надо перемерить паспорта в режиме
копилки - иначе пол у нас виртуальный, мы отбираем сеты, в которых не было
просадок в начале и было время нарастить жир. Это явный перекос".

И ЕГО ЖЕ ПОПРАВКА 22.09, без которой первая версия была неверна: "при
выводе баланс должен оставаться одним и тем же, стартовым". Флаг
--ledger-sweep и engine/ledger.py делают НЕ ЭТО: выигрыш уходит, убыток
остаётся, баланс к старту не возвращается никогда. Первая версия отчёта
приняла конфискацию за вывод и на этом построила вывод о гибели ног.

МЕХАНИЗМ, ПРОВЕРЕННЫЙ ПО ИСТОЧНИКУ. Паспортные кампании идут с
ledger_sweep=False - записано в самих карточках. Значит прибыль КОПИТСЯ, а
стоп-аут смотрит на эквити = депозит + реализованная прибыль + плавающая
(python_bridge/engine/stop_out.py, _realized_balance_curve). Две
конфигурации с одинаковым НАБОРОМ сделок и разным их ПОРЯДКОМ получают
поэтому разный пол, и целевая функция кампании эту разницу вознаграждает.

ДВА РЕЖИМА, КОТОРЫЕ ЗДЕСЬ СРАВНИВАЮТСЯ:
  НАКОПЛЕНИЕ - как считали до сих пор: реализованная прибыль вся остаётся
    на счёте и служит подушкой;
  КОПИЛКА - каждая выигранная корзина выводится немедленно и целиком,
    баланс уменьшают только убытки (python_bridge/engine/ledger.py).
Копилка - НИЖНЯЯ граница, а не истина: реальный вывод раз в месяц мягче.
Поэтому оба числа печатаются рядом как ПОЛОСА.

ЧТО СЧИТАЕТСЯ БЕЗ ЕДИНОГО НОВОГО ПРОГОНА. Копилка - постобработка закрытых
циклов, а плавающая и маржа записаны в карточке по часам. Значит требуемый
депозит в обоих режимах считается прямо из карточек:

    нужный депозит = max по t [ доля_стоп_аута * маржа(t)
                                - реализованная(t) - плавающая(t) ]

ЗАПУСК:
    python -X utf8 scripts/t411_ledger_floor.py --self-test
    python -X utf8 scripts/t411_ledger_floor.py
"""
import argparse
import datetime as dt
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T411_ledger_floor.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T411_ledger_floor.json")

STOPOUT = 0.50              # маржинальный стоп-аут 50%, как в кампаниях
SEED = 20260921
SHUFFLES = 400              # перестановок порядка циклов


def close_epoch(c) -> int:
    """Эпоха закрытия цикла в СЕКУНДАХ UTC, или 0.

    ДВЕ ЛОВУШКИ, И ОБЕ МОЛЧАЛИВЫЕ (пойманы 21.09.2026 колонкой отношений,
    в которой у всех двадцати ног стояло ровно 1.00):
      * карточка пишет время с ДЕВЯТЬЮ знаками после секунды
        ('2022-06-01T10:10:42.157000000'), а datetime.fromisoformat в
        Python 3.10 принимает три или шесть. Исключение глоталось, функция
        отдавала ноль на КАЖДЫЙ цикл, и обе кривые баланса выходили
        пустыми - то есть режимы сравнивались между двумя нулями;
      * время в карточке НАИВНОЕ, а часы кривых - эпоха UTC. Через
        .timestamp() наивное время читается как ЛОКАЛЬНОЕ, и на машине с
        UTC+3 всё уехало бы на три часа.
    """
    import calendar
    for k in ("close_time", "close_epoch", "closed_at", "time_close"):
        v = c.get(k)
        if v is None:
            continue
        if isinstance(v, (int, float)):
            return int(v)
        t = str(v).strip().replace("Z", "")
        if "." in t:                     # дробную часть режем до микросекунд
            head, frac = t.split(".", 1)
            tz = ""
            for mark in ("+", "-"):
                if mark in frac:
                    frac, tz = frac.split(mark, 1)
                    tz = mark + tz
                    break
            t = head + "." + frac[:6] + tz
        try:
            d = dt.datetime.fromisoformat(t)
        except Exception:                                # noqa: BLE001
            continue
        if d.tzinfo is not None:
            return int(d.timestamp())
        return int(calendar.timegm(d.timetuple()))       # наивное = UTC
    return 0


def realized_curve(cycles, hours, mode: str):
    """Реализованный баланс СВЕРХ депозита на каждый час сетки.

    ТРИ РЕЖИМА, И РАЗНИЦА МЕЖДУ ВТОРЫМ И ТРЕТЬИМ - ЗАМЕЧАНИЕ ОПЕРАТОРА 22.09:

    "накопление" - вся закрытая прибыль остаётся на счёте и служит подушкой.
        Так считают кампании (ledger_sweep=False).

    "вывод" - ПРАВИЛЬНАЯ модель вывода прибыли: рабочий капитал держится на
        стартовом уровне. Что выше старта - забирается, что ниже - остаётся
        отрабатывать. Баланс = депозит + u(t), где u = min(0, u + прибыль),
        то есть "насколько мы сейчас под водой относительно старта".
        ВАЖНО: u от величины депозита НЕ зависит, поэтому требуемый депозит
        считается прямой формулой, без подбора.

    "конфискация" - то, что делает python_bridge/engine/ledger.py и флаг
        --ledger-sweep: КАЖДЫЙ выигрыш уходит со счёта немедленно и целиком,
        а убытки остаются, и баланс уже никогда не возвращается к старту.
        Это НЕ вывод прибыли. Так никто не торгует, и держать его стоит
        только как нижнюю границу. Имя выбрано честное: 21.09 этот режим
        назывался "копилкой", и на нём был построен вывод, что нога гибнет
        на своём полу - оператор поймал подмену 22.09.
    """
    import numpy as np
    ev = []
    for c in cycles:
        t = close_epoch(c)
        p = c.get("profit")
        if not t or p is None:
            continue
        ev.append((t, float(p)))
    if not ev:
        return np.zeros(len(hours), dtype=float)
    ev.sort()
    t = np.array([x[0] for x in ev], dtype=np.int64)
    p = np.array([x[1] for x in ev], dtype=float)
    if mode == "накопление":
        v = p
    elif mode == "конфискация":
        v = np.where(p < 0, p, 0.0)
    elif mode == "вывод":
        # u(t) = C(t) - max(0, бегущий максимум C) - глубина под стартом
        c_cum = np.cumsum(p)
        run = np.maximum.accumulate(np.maximum(c_cum, 0.0))
        u = c_cum - run
        v = np.diff(np.concatenate(([0.0], u)))
    else:
        raise ValueError("неизвестный режим: %r" % mode)
    return _cum_at(hours, t, v)


def _cum_at(hours, times, vals):
    """Нарастающая сумма vals, отнесённая к часам сетки.

    Событие в момент t влияет на все часы h >= t, значит его место -
    первый час сетки, не меньший t. Векторно, потому что перестановочный
    тест зовёт это тысячи раз: питоновский цикл по 36 тысячам часов на
    каждую из сотен перестановок стоил бы часы счёта (21.09.2026).
    """
    import numpy as np
    idx = np.searchsorted(hours, times, side="left")
    d = np.zeros(len(hours) + 1, dtype=float)
    np.add.at(d, idx, vals)
    return np.cumsum(d[:-1])


def needed_deposit(realized, flo, mar, stopout=STOPOUT) -> float:
    """Минимальный депозит, при котором уровень маржи НИ РАЗУ не ниже порога.

    Условие выживания в час t:
        депозит + реализованная(t) + плавающая(t) >= доля * маржа(t)
    Отсюда требуемый депозит - максимум правой части минус левой без него.
    Часы без маржи (позиций нет) требования не предъявляют.
    """
    import numpy as np
    need = stopout * mar - realized - flo
    need = need[mar > 0]
    return float(np.max(need)) if len(need) else 0.0


def worst_level(realized, flo, mar, deposit: float) -> float:
    """Худший уровень маржи в процентах при данном депозите."""
    import numpy as np
    m = mar > 0
    if not m.any():
        return float("inf")
    eq = deposit + realized[m] + flo[m]
    return float(np.min(100.0 * eq / mar[m]))


def year_income(cycles, year: int) -> float:
    """Закрытая прибыль за календарный год."""
    s = 0.0
    for c in cycles:
        t = close_epoch(c)
        p = c.get("profit")
        if not t or p is None:
            continue
        if dt.datetime.utcfromtimestamp(t).year == year:
            s += float(p)
    return s


def shuffled_floor(cycles, hours, flo, mar, shuffles=SHUFFLES, seed=SEED):
    """Разброс накопительного пола при ПЕРЕСТАВЛЕННОМ порядке циклов.

    НАБОР сделок сохраняется, меняются только МЕСТА их закрытия во времени:
    прибыли раздаются по тем же моментам закрытия в случайном порядке. Это и
    есть цена ПОРЯДКА - то, чего в наборе сделок нет, а в полу есть.

    Приближение названо прямо: плавающая кривая остаётся записанной, хотя в
    другом порядке она была бы другой. Поэтому число ниже - НИЖНЯЯ оценка
    цены порядка, а не полная.
    """
    import numpy as np
    ev = [(close_epoch(c), float(c.get("profit") or 0.0)) for c in cycles
          if close_epoch(c) and c.get("profit") is not None]
    if len(ev) < 10:
        return None
    times = sorted(t for t, _ in ev)
    prof = [p for _, p in ev]
    rng = random.Random(seed)
    tt = np.array(times, dtype=np.int64)
    base = np.array(prof, dtype=float)
    got = []
    for _ in range(shuffles):
        pp = base.copy()
        rng.shuffle(pp)
        got.append(needed_deposit(_cum_at(hours, tt, pp), flo, mar))
    return {"lo": float(np.min(got)), "hi": float(np.max(got)),
            "median": float(np.median(got)),
            "spread": float(np.max(got) - np.min(got))}


def engine_pairs(rows):
    """Парные прогоны движка на полу вывода, прочитанные из карточек.

    Пара - это две руки ОДНОГО прогона на одном депозите: --ledger-mode
    none против withdraw. Нога, чей пол посчитан по одному рецепту
    издержек, а проверен на карточке с другим, в счёт НЕ идёт: пол между
    рецептами не переносится (22.09.2026, ноги из каталогов T215_ROBO_*).
    """
    import json as _json
    import math as _math
    from python_bridge.catalog import cardfile
    p = os.path.join(ROOT, "logs", "T411_leg_cards.json")
    if not os.path.exists(p):
        return {"pairs": [], "same": 0, "mismatched": []}
    cards = {x["symbol"]: x for x in
             _json.load(io.open(p, encoding="utf-8"))["legs"]}
    pairs, mism = [], []
    for r in rows:
        s = r["symbol"]
        k = cards.get(s)
        if not k:
            continue
        dep = max(200.0, _math.ceil(r["need_wdr"] / 10.0) * 10.0)
        robo = k["catalog"].startswith("T215_ROBO_")
        cat = ("V9_%s_CONS" % s) if robo else k["catalog"]
        d = os.path.join(ROOT, "run_catalog", cat)
        if not os.path.isdir(d):
            continue
        hit = [q for q in cardfile.card_paths(d)
               if str(k["run_id"]) in os.path.basename(q)]
        if not hit:
            continue
        try:
            c = cardfile.read_json(hit[0])
        except Exception:                                # noqa: BLE001
            continue
        arms = {}
        for t in (c.get("test_runs") or []):
            if abs(float(t.get("deposit") or -1) - dep) > 0.5:
                continue
            m = t.get("metrics") if isinstance(t.get("metrics"), dict) else t
            mode = t.get("ledger_mode") or (m or {}).get("ledger_mode")
            if mode is None:
                mode = "sweep" if t.get("ledger_sweep") else "none"
            arms[mode] = t
        if "none" not in arms or "withdraw" not in arms:
            continue
        if robo:
            mism.append(s)
            continue
        a_, b_ = arms["none"], arms["withdraw"]
        ia, ib = a_.get("net_profit_liquidation"), b_.get("net_profit_liquidation")
        ta, tb = a_.get("trades") or 0, b_.get("trades") or 0
        pairs.append({"symbol": s, "dep": dep, "inc_none": ia, "inc_wdr": ib,
                      "tr_none": ta, "tr_wdr": tb,
                      "same": (ia is not None and ib is not None
                               and abs(ia - ib) < 0.01 and ta == tb)})
    return {"pairs": sorted(pairs, key=lambda x: x["symbol"]),
            "same": sum(1 for x in pairs if x["same"]),
            "mismatched": sorted(mism)}


def run(shuffles: int = SHUFFLES, verbose: bool = True) -> tuple:
    """table:ok - таблица про то, как МЕНЯЕТСЯ требуемый капитал при смене
    режима вывода; две руки тут - два режима на ОДНИХ И ТЕХ ЖЕ сделках,
    и каждая нога судится сама против себя."""
    import numpy as np
    import costbook
    import provenance
    import t399_gross_summary as G

    legs, cards, head = G.load_legs(verbose=verbose)
    book, window, deposit, notes = head
    # head отдаёт депозит либо числом, либо множеством найденных - принимаем
    # оба вида, а при расхождении берём МЕНЬШИЙ: он строже к выживанию.
    if isinstance(deposit, (int, float)):
        dep = float(deposit) or 90000.0
    else:
        vals = sorted(float(x) for x in (deposit or []))
        dep = vals[0] if vals else 90000.0

    rows = []
    for l in legs:
        if l["banned"]:
            continue
        flo_d, mar_d = l["flo"], l["mar"]
        hours = np.array(sorted(set(flo_d) | set(mar_d)), dtype=np.int64)
        flo = np.array([flo_d.get(int(h), 0.0) for h in hours], dtype=float)
        mar = np.array([mar_d.get(int(h), 0.0) for h in hours], dtype=float)
        cyc = l["cycles"] or []
        # СТОРОЖ ПРОТИВ МОЛЧАЛИВОГО НУЛЯ: если время закрытия не читается,
        # обе кривые выходят пустыми и таблица показывает "режимы совпали"
        # вместо ошибки. Так и случилось 21.09.2026.
        bad = sum(1 for c in cyc if not close_epoch(c))
        if cyc and bad > 0.05 * len(cyc):
            raise SystemExit(
                "[t411] у %s не читается время закрытия у %d циклов из %d - "
                "счёт остановлен, потому что пустая кривая выглядит как "
                "совпадение режимов" % (l["symbol"], bad, len(cyc)))
        r_acc = realized_curve(cyc, hours, "накопление")
        r_wdr = realized_curve(cyc, hours, "вывод")
        r_cnf = realized_curve(cyc, hours, "конфискация")
        n_acc = needed_deposit(r_acc, flo, mar)
        n_wdr = needed_deposit(r_wdr, flo, mar)
        n_cnf = needed_deposit(r_cnf, flo, mar)
        m = l["m"]
        inc = m.get("net_profit_liquidation")
        dd = abs(m.get("equity_max_drawdown") or 0.0)
        yrs = sorted({dt.datetime.utcfromtimestamp(close_epoch(c)).year
                      for c in cyc if close_epoch(c)})
        rows.append({
            "symbol": l["symbol"],
            "income": float(inc) if inc is not None else None,
            "score": (float(inc) / dd) if (inc is not None and dd > 0) else None,
            "need_accum": n_acc, "need_wdr": n_wdr, "need_conf": n_cnf,
            "ratio": (n_wdr / n_acc) if n_acc > 0 else float("inf"),
            "ratio_conf": (n_cnf / n_acc) if n_acc > 0 else float("inf"),
            "level_accum": worst_level(r_acc, flo, mar, dep),
            "level_wdr": worst_level(r_wdr, flo, mar, dep),
            "level_conf": worst_level(r_cnf, flo, mar, dep),
            "swept": float(sum(float(c.get("profit") or 0.0) for c in cyc
                               if (c.get("profit") or 0.0) > 0)),
            "years": yrs,
            "y_income": {y: year_income(cyc, y) for y in yrs},
            "shuffle": shuffled_floor(cyc, hours, flo, mar, shuffles=shuffles),
        })

    L = []
    A = L.append
    A("T-411: ВИРТУАЛЬНЫЙ ПОЛ - ЧТО ОСТАЁТСЯ ОТ ПАСПОРТОВ ПРИ ВЫВОДЕ ПРИБЫЛИ")
    A("=" * 100)
    A(provenance.stamp(
        profile=str(book),
        units={"ног": len(rows), "депозит": "%.0f" % dep,
               "стоп-аут": "%.0f%%" % (100 * STOPOUT),
               "перестановок порядка": shuffles},
        window="%s..%s" % (window[0], window[1]),
        source="карточки паспортных кампаний: циклы + часовые кривые"))
    A(costbook.header_line(cards))
    A("")
    A("ВОПРОС ОПЕРАТОРА: не виртуален ли наш пол. Все кампании идут с")
    A("ledger_sweep=False, то есть прибыль КОПИТСЯ и служит подушкой. Здесь")
    A("тот же корпус пересчитан в режиме КОПИЛКИ: каждая выигранная корзина")
    A("уходит со счёта немедленно, баланс уменьшают только убытки.")
    A("")
    A("КОПИЛКА - НИЖНЯЯ ГРАНИЦА, А НЕ ИСТИНА: реальный вывод раз в месяц")
    A("мягче немедленного. Поэтому оба числа стоят рядом как ПОЛОСА.")
    A("")

    A("ТРЕБУЕМЫЙ КАПИТАЛ НОГА ЗА НОГОЙ")
    A("-" * 100)
    A("   %-8s %10s %10s %7s %10s %7s"
      % ("нога", "накопл", "ВЫВОД", "раз", "конфиск", "раз"))
    for r in sorted(rows, key=lambda x: -x["ratio"]):
        A("   %-8s %10.0f %10.0f %7.2f %10.0f %7.2f"
          % (r["symbol"], r["need_accum"], r["need_wdr"], r["ratio"],
             r["need_conf"], r["ratio_conf"]))
    acc = [r["need_accum"] for r in rows if r["need_accum"] > 0]
    wdr = [r["need_wdr"] for r in rows if r["need_accum"] > 0]
    cnf = [r["need_conf"] for r in rows if r["need_accum"] > 0]
    rat = [r["ratio"] for r in rows if r["need_accum"] > 0 and
           r["ratio"] != float("inf")]
    rcf = [r["ratio_conf"] for r in rows if r["need_accum"] > 0 and
           r["ratio_conf"] != float("inf")]
    dead = [r for r in rows if r["level_wdr"] < 100.0 * STOPOUT]
    A("")
    A("   медиана требуемого: накопление %.0f, ВЫВОД %.0f (в %.2f раза),"
      % (float(np.median(acc)), float(np.median(wdr)), float(np.median(rat))))
    A("   конфискация %.0f (в %.2f раза - это НИЖНЯЯ граница, не политика)."
      % (float(np.median(cnf)), float(np.median(rcf))))
    A("   ног, не доживающих на депозите %.0f при ВЫВОДЕ: %d из %d%s"
      % (dep, len(dead), len(rows),
         (" - " + ", ".join(r["symbol"] for r in dead)) if dead else ""))
    A("")

    A("ЦЕНА ПОРЯДКА: ТОТ ЖЕ НАБОР СДЕЛОК, ПЕРЕСТАВЛЕННЫЙ ВО ВРЕМЕНИ")
    A("-" * 100)
    A("   Если перекос назван верно, то ПОРЯДОК сделок обязан двигать")
    A("   накопительный пол сам по себе - при неизменном наборе. Здесь")
    A("   прибыли раздаются по тем же моментам закрытия в случайном порядке.")
    A("   Приближение названо прямо: плавающая кривая остаётся записанной,")
    A("   поэтому это НИЖНЯЯ оценка цены порядка.")
    A("")
    A("   %-8s %11s %11s %11s %9s"
      % ("нога", "как было", "мин", "макс", "размах"))
    sp = []
    for r in sorted(rows, key=lambda x: -(x["shuffle"]["spread"]
                                          if x["shuffle"] else -1)):
        s = r["shuffle"]
        if not s:
            continue
        sp.append(s["spread"] / max(r["need_accum"], 1.0))
        A("   %-8s %11.0f %11.0f %11.0f %9.0f"
          % (r["symbol"], r["need_accum"], s["lo"], s["hi"], s["spread"]))
    if sp:
        A("")
        A("   размах от перестановки порядка, в долях самого пола: медиана")
        A("   %.0f%s, максимум %.0f%s. Это то, чего в НАБОРЕ сделок нет, а в"
          % (100 * float(np.median(sp)), "%", 100 * max(sp), "%"))
        A("   отобранном сете есть.")
    A("")

    A("НАГРАЖДАЕТ ЛИ ОЦЕНКА РАННИЙ ДОХОД")
    A("-" * 100)
    A("   Предсказание (1): связь дохода ПЕРВОГО года с итоговой оценкой")
    A("   будет выше, чем у прочих лет. Контроль - те же ноги, те же оценки.")
    A("")
    import t396_tape_predicts as TP
    ok = [r for r in rows if r["score"] is not None and r["years"]]
    allyears = sorted({y for r in ok for y in r["years"]})
    A("   %-8s %8s %9s" % ("год", "ног", "rho"))
    yrho = {}
    for y in allyears:
        sub = [r for r in ok if y in r["y_income"]]
        if len(sub) < 6:
            continue
        v = TP.spearman([r["y_income"][y] for r in sub],
                        [r["score"] for r in sub])
        yrho[y] = v
        A("   %-8d %8d %+9.3f" % (y, len(sub), v))
    A("")
    if yrho:
        first = min(yrho)
        best = max(yrho, key=lambda k: yrho[k])
        A("   первый год окна %d: rho %+.3f; сильнейший год %d: rho %+.3f."
          % (first, yrho[first], best, yrho[best]))
        if best == first:
            A("   ПРЕДСКАЗАНИЕ СБЫЛОСЬ: ранний доход связан с итоговой оценкой")
            A("   сильнее прочих лет. Перекос назван верно.")
        else:
            A("   ПРЕДСКАЗАНИЕ НЕ СБЫЛОСЬ: сильнее всего не первый год, а %d."
              % best)
            A("   Значит механизм 'награждается удача в начале' этой связью")
            A("   НЕ подтверждается, и так и надо сказать - оговорка тут не")
            A("   годится.")
    A("")

    A("ПРОВЕРКА ДВИЖКОМ: ХВАТАЕТ ЛИ АРИФМЕТИЧЕСКОГО ПОЛА")
    A("-" * 100)
    A("   Формула выше замораживает траекторию: она считает пол по УЖЕ")
    A("   записанным кривым, будто торг от капитала не зависит. А он")
    A("   зависит - через ворота свободной маржи. Поэтому пол проверяется")
    A("   движком: каждая нога считается ДВАЖДЫ на депозите, равном её")
    A("   собственному полу вывода, различие ровно одно - режим.")
    A("   Если пол честный, обе руки дают ОДНО И ТО ЖЕ: при выводе")
    A("   стоп-аут не срабатывает, а закрытая прибыль от учёта не зависит.")
    A("")
    eng = engine_pairs(rows)
    if not eng["pairs"]:
        A("   ПАРНЫХ ПРОГОНОВ ЕЩЁ НЕТ. Запустить:")
        A("     run_fixed_pass.py <run_id> --deposit <пол вывода> "
          "--ledger-mode none")
        A("     то же с --ledger-mode withdraw")
    else:
        A("   %-8s %9s %13s %13s %8s %8s %7s"
          % ("нога", "депозит", "доход БЕЗ", "доход ВЫВОД", "сдел.БЕЗ",
             "сдел.ВЫВ", "равны"))
        for r in eng["pairs"]:
            A("   %-8s %9.0f %13s %13s %8d %8d %7s"
              % (r["symbol"], r["dep"], r["inc_none"], r["inc_wdr"],
                 r["tr_none"], r["tr_wdr"], "да" if r["same"] else "НЕТ"))
        A("")
        if eng["mismatched"]:
            A("   ВНЕ СЧЁТА (%d): %s. У этих ног пол посчитан по кривым"
              % (len(eng["mismatched"]), ", ".join(eng["mismatched"])))
            A("   ОДНОГО прогона, а проверен на карточке с ДРУГИМ рецептом")
            A("   издержек - пол между рецептами не переносится, и это")
            A("   названо до счёта, а не после.")
            A("")
        A("   совпали полностью %d из %d сопоставимых"
          % (eng["same"], len(eng["pairs"])))
    A("")

    A("ВЕРДИКТ")
    A("-" * 100)
    med_r = float(np.median(rat)) if rat else float("nan")
    if med_r >= 1.5 or dead:
        A("   ПОЛ БЫЛ ВИРТУАЛЕН, И ВОТ НАСКОЛЬКО. При немедленном выводе")
        A("   прибыли требуемый капитал растёт в %.2f раза по медиане, а %d"
          % (med_r, len(dead)))
        A("   ног из %d не доживают до конца окна на нынешнем депозите."
          % len(rows))
        A("   Замечание оператора подтверждается числом.")
    else:
        A("   ПЕРЕКОС МЕНЬШЕ ОЖИДАЕМОГО: медианное отношение %.2f, умерших"
          % med_r)
        A("   ног %d. Накопленная подушка оказалась не главным, что держит"
          % len(dead))
        A("   эти ноги на плаву.")
    A("")
    A("   ПОПРАВКА 22.09, И ОНА ОТ ОПЕРАТОРА. Первая версия этого отчёта")
    A("      называла выводом то, что делает python_bridge/engine/ledger.py:")
    A("      выигрыш уходит со счёта, убыток остаётся, и баланс к старту")
    A("      НИКОГДА не возвращается. Это не вывод прибыли, а конфискация")
    A("      выигрышей, и так никто не торгует. Правильная модель держит")
    A("      рабочий капитал на СТАРТОВОМ уровне: что выше старта -")
    A("      забирается, что ниже - отрабатывается. Колонка ВЫВОД считает")
    A("      именно её, колонка конфискации оставлена как нижняя граница.")
    A("   ГРАНИЦА КОРПУСА: траектория не пересчитана. Баланс влияет на торг")
    A("      только через ворота свободной маржи и стоп-аут; пока обе")
    A("      кривые держатся выше порога с запасом, разница в торге")
    A("      второго порядка. Проверка движком требует НОВОГО режима в")
    A("      python_bridge/engine/stop_out.py - это правка ядра, и она не")
    A("      делается без оператора.")

    out = {"book": book, "window": list(window), "deposit": dep,
           "stopout": STOPOUT, "rows": rows,
           "median_ratio": med_r, "dead": [r["symbol"] for r in dead],
           "engine": eng,
           "year_rho": yrho}
    return NL.join(L) + NL, out


# -------------------------------------------------------------- самотест --
def self_test() -> int:
    import numpy as np

    hours = np.array([0, 3600, 7200, 10800], dtype=np.int64)
    cyc = [{"close_time": 1, "profit": 100.0},
           {"close_time": 3601, "profit": -40.0},
           {"close_time": 7201, "profit": 60.0}]

    # 1. ТРИ РЕЖИМА НА ТРЁХ СДЕЛКАХ (+100, -40, +60), и разница между вторым
    #    и третьим - это ровно то, что поймал оператор 22.09.
    #    накопление:  0, +100, +60, +120  - прибыль копится подушкой;
    #    ВЫВОД:       0,    0, -40,    0  - что выше старта забрали, что
    #                 ниже - отработали обратно и снова на старте;
    #    конфискация: 0,    0, -40,  -40  - выигрыш ушёл и не вернулся,
    #                 баланс к старту НЕ восстанавливается НИКОГДА.
    a = realized_curve(cyc, hours, "накопление")
    w = realized_curve(cyc, hours, "вывод")
    k = realized_curve(cyc, hours, "конфискация")
    assert list(a) == [0.0, 100.0, 60.0, 120.0], list(a)
    assert list(w) == [0.0, 0.0, -40.0, 0.0], list(w)
    assert list(k) == [0.0, 0.0, -40.0, -40.0], list(k)
    # и ВЫВОД обязан лежать МЕЖДУ двумя другими в каждый час
    assert all(k[i] <= w[i] <= a[i] for i in range(len(a))), (list(k), list(w))
    # глубина под стартом не зависит от депозита - на этом стоит формула
    deep = realized_curve([{"close_time": 1, "profit": -30.0},
                           {"close_time": 3601, "profit": +10.0},
                           {"close_time": 7201, "profit": -5.0}],
                          hours, "вывод")
    assert list(deep) == [0.0, -30.0, -20.0, -25.0], list(deep)
    s = k

    # 2. ТРЕБУЕМЫЙ ДЕПОЗИТ - ЭТО РОВНО ТО, ЧЕГО НЕ ХВАТАЕТ В ХУДШИЙ ЧАС.
    #    Ставим маржу 1000 (порог 500) и плавающую -200 в третий час:
    #    накопление имеет +60 реализованных, значит нужно 500+200-60 = 640;
    #    конфискация имеет -40, значит 500+200+40 = 740.
    flo = np.array([0.0, 0.0, -200.0, 0.0])
    mar = np.array([0.0, 0.0, 1000.0, 0.0])
    assert abs(needed_deposit(a, flo, mar) - 640.0) < 1e-9, needed_deposit(a, flo, mar)
    assert abs(needed_deposit(s, flo, mar) - 740.0) < 1e-9, needed_deposit(s, flo, mar)
    # а при ВЫВОДЕ в третий час мы под стартом на 40, значит нужно 740 тоже;
    # но к четвёртому часу вернулись на старт - и это уже не конфискация
    assert abs(needed_deposit(w, flo, mar) - 740.0) < 1e-9, needed_deposit(w, flo, mar)

    # 3. ЧАС БЕЗ МАРЖИ ТРЕБОВАНИЙ НЕ ПРЕДЪЯВЛЯЕТ: позиций нет, стоп-аута нет
    flo2 = np.array([-1e9, 0.0, 0.0, 0.0])
    mar2 = np.array([0.0, 0.0, 0.0, 0.0])
    assert needed_deposit(a, flo2, mar2) == 0.0

    # 4. УРОВЕНЬ МАРЖИ СЧИТАЕТСЯ ОТ ЭКВИТИ, А НЕ ОТ БАЛАНСА: при депозите 640
    #    в третий час эквити ровно 500, то есть 50% от маржи 1000.
    assert abs(worst_level(a, flo, mar, 640.0) - 50.0) < 1e-9

    # 5. ПОРЯДОК ВАЖЕН ТОЛЬКО В НАКОПЛЕНИИ. Перестановка тех же прибылей
    #    двигает накопительный пол, а копилочный от порядка не зависит вовсе
    #    (сумма убытков не меняется) - ради этого различия задача и заведена.
    sh = shuffled_floor(cyc * 4, hours, flo, mar, shuffles=50)
    assert sh is not None
    assert sh["hi"] >= sh["lo"]
    s2 = realized_curve(list(reversed(cyc)), hours, "конфискация")
    assert abs(needed_deposit(s, flo, mar) -
               needed_deposit(s2, flo, mar)) < 1e-9

    # 6. ВРЕМЯ ЗАКРЫТИЯ ЧИТАЕТСЯ И ИЗ ISO, И ИЗ ЭПОХИ, И С ДЕВЯТЬЮ ЗНАКАМИ.
    #    Девять знаков - это РЕАЛЬНЫЙ формат карточки, и именно на нём
    #    функция молча отдавала ноль, обнуляя весь счёт.
    assert close_epoch({"close_time": 1654041600}) == 1654041600
    assert close_epoch({"close_time": "2022-06-01T00:00:00Z"}) == 1654041600
    assert close_epoch({"close_time": "2022-06-01T00:00:00"}) == 1654041600
    assert close_epoch({"close_time": "2022-06-01T10:10:42.157000000"})         == 1654078242, close_epoch({"close_time": "2022-06-01T10:10:42.157000000"})
    assert close_epoch({"close_time": "2022-06-01T00:00:00.123456"}) == 1654041600
    assert close_epoch({"nothing": 1}) == 0
    # и НИ ОДИН реальный цикл не должен читаться нулём - это ловится здесь,
    # а не в таблице, где ноль выглядит как "режимы совпали"
    assert close_epoch({"close_time": "2026-07-15T23:59:59.999999999"}) > 0

    print("self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--shuffles", type=int, default=SHUFFLES)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    txt, js = run(shuffles=a.shuffles, verbose=not a.quiet)
    with io.open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(txt)
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(js, f, ensure_ascii=False, indent=1, default=str)
    sys.stdout.write(txt)
    sys.stdout.write("%s-> %s%s" % (NL, OUT_TXT, NL))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
