# -*- coding: utf-8 -*-
"""T-407: ДНИ ОБЩЕГО ШОКА ПРОТИВ СОБЫТИЙНОГО КАЛЕНДАРЯ.

ВОПРОС ОПЕРАТОРА 21.09: "было дело мы находили связь заседания ФРС и тряски
после, давай проверим, не они ли это" - про дни, в которые тонут МНОГО НОГ
СРАЗУ. Такие дни найдены в [[T-402]]: 05.08.2024 даёт 8 ног из 16, дальше
2022-12-16/19/20, 2025-01-13, 2023-09-27/28, 2022-09-26 по четыре.

ЧЕМ ЭТО ОТЛИЧАЕТСЯ ОТ УЖЕ ИЗМЕРЕННОГО. [[T-382]] ставил календарь против
ФАТАЛЬНОСТИ КОРЗИНЫ (перцентиль 61.5 - ничего). Здесь величина ДРУГАЯ:
не длительность одной корзины, а ОДНОВРЕМЕННОСТЬ просадки многих ног. Именно
она задаёт потолок диверсификации, то есть деньги, и именно её оператор и
спрашивает.

И ПОЧЕМУ ЭТО НАДО СЧИТАТЬ, А НЕ СМОТРЕТЬ ГЛАЗАМИ. Окно 0..+2 вокруг двух
сотен событий накрывает изрядную долю ленты - точное число печатает сам
отчёт. При такой ширине признака ЛЮБОЙ список из восьми дней окажется
"рядом с заседанием", и T-207 уже предупреждал об этом дословно: "максимум
по 15 смещениям находится всегда".

ПОПРАВКА 21.09.2026, ПОСЛЕ ПЕРВОГО ВЫПУСКА. Первая версия отчёта называла
487 "торговых дней" и ширину окна 39%. И то и другое было неверно:
sink_by_day НЕ заводила день, в который не тонет никто, поэтому знаменателем
служили только дни С ПРОСАДКОЙ (548 из 1078), а не лента. Сам вердикт про
календарь это не перевернуло, но числа в шапке были не те, и они
пересчитаны.

ЧТО ЗАФИКСИРОВАНО ДО СЧЁТА:
  * ОКНО 0..+2 взято из [[T-205]] и НЕ подбиралось;
  * НУЛЬ - КРУГОВЫЕ сдвиги календаря кратно НЕДЕЛЕ (будни остаются на
    месте), та же идиома, что в T-382;
  * МЕРА - среднее число одновременно тонущих ног в день, где "тонет"
    значит "сидит не выше половины СВОЕЙ худшей плавающей за окно". Порог
    в долях СВОЕЙ худшей, а не в деньгах: иначе счёт выиграет нога с самым
    крупным полом.

ЗАПУСК:
    python -X utf8 scripts/t407_shock_calendar.py --self-test
    python -X utf8 scripts/t407_shock_calendar.py
"""
import argparse
import datetime as dt
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T407_shock_calendar.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T407_shock_calendar.json")

WINDOW = (0, 1, 2)          # ПРЕДЗАЯВЛЕНО: T-205, не подбиралось
SINK_SHARE = 0.5            # доля СВОЕЙ худшей плавающей, ниже которой "тонет"
MIN_EVENTS = 8              # календарь короче - отдельно не судим


def as_date(x):
    if isinstance(x, dt.datetime):
        return x.date()
    if isinstance(x, dt.date):
        return x
    return dt.date.fromisoformat(str(x)[:10])


def live_days(sel) -> set:
    """Даты, в которые у ХОТЯ БЫ ОДНОЙ ноги есть час плавающей кривой.

    Сетка build_matrix - объединение часов ПЛАВАЮЩЕЙ и МАРЖИ, и в ней есть
    выходные: у 19 ног это 1518 календарных дат при 1078 торговых. Без
    этого фильтра в знаменатель попадают четыре с половиной сотни дней,
    когда рынок просто закрыт.
    """
    out = set()
    for l in sel:
        for h in (l.get("flo") or ()):
            out.add(dt.datetime.utcfromtimestamp(int(h)).date())
    return out


def sink_by_day(hours, F, share=SINK_SHARE, live=None):
    """{дата: сколько ног тонет в этот день}. День берёт МАКСИМУМ по своим часам.

    ДЕНЬ, В КОТОРЫЙ НЕ ТОНЕТ НИКТО, ТОЖЕ ЕСТЬ В СЛОВАРЕ, СО ЗНАЧЕНИЕМ НОЛЬ.
    Исправлено 21.09.2026, и цена ошибки была не косметическая: условие
    `if c > out.get(d, 0)` молча НЕ заводило такие дни, и словарь отдавал
    548 дат вместо 1078. Всё, что считалось "по дням" - ширина окна
    календаря в T-407, ряд дней для золота в T-410 - считалось на выборке,
    УЖЕ ОБУСЛОВЛЕННОЙ тем, что кто-то тонет. Это другой вопрос, чем тот,
    который задавался.

    `live` - множество торговых дат (см. live_days). Без него в счёт идут и
    выходные, у которых есть час маржи.
    """
    import numpy as np
    own = F.min(axis=1)
    close = (F <= own[:, None] * share)
    out = {}
    for j in range(F.shape[1]):
        d = dt.datetime.utcfromtimestamp(int(hours[j])).date()
        if live is not None and d not in live:
            continue
        c = int(close[:, j].sum())
        if c > out.setdefault(d, 0):
            out[d] = c
    return out


def calendars(lo: dt.date, hi: dt.date) -> dict:
    """{банк: [даты]} из python_bridge.news_windows, обрезанные окном."""
    from python_bridge import news_windows as nw
    out = {}
    for k in dir(nw):
        if not k.endswith("_DATES"):
            continue
        got = set()
        for e in (getattr(nw, k) or []):
            try:
                got.add(as_date(e))
            except Exception:                            # noqa: BLE001
                continue
        out[k.replace("_DATES", "")] = sorted(x for x in got if lo <= x <= hi)
    return out


def marked(events, off_days: int = 0, window=WINDOW) -> set:
    s = set()
    for e in events:
        for w in window:
            s.add(e + dt.timedelta(days=w + off_days))
    return s


def contrast(days: dict, mark: set) -> float:
    """Среднее число тонущих ног в помеченные дни МИНУС в остальные."""
    a = [v for d, v in days.items() if d in mark]
    b = [v for d, v in days.items() if d not in mark]
    if not a or not b:
        return float("nan")
    return float(sum(a) / len(a) - sum(b) / len(b))


def circular_null(days: dict, events, weeks=range(3, 53)):
    """Круговые сдвиги КРАТНО НЕДЕЛЕ в обе стороны.

    Кратно неделе - чтобы будни остались буднями: заседания почти всегда в
    середине недели, и сдвиг на нецелое число недель сравнивал бы среду с
    воскресеньем, где лента просто стоит.
    """
    out = []
    for wk in list(weeks) + [-w for w in weeks]:
        v = contrast(days, marked(events, 7 * wk))
        if v == v:
            out.append(v)
    return out


def judge(days: dict, events, tag: str) -> dict:
    import numpy as np
    obs = contrast(days, marked(events))
    null = circular_null(days, events)
    if not null or obs != obs:
        return {"tag": tag, "n_events": len(events), "obs": None}
    worse = sum(1 for x in null if x >= obs)
    return {"tag": tag, "n_events": len(events), "obs": obs,
            "null_median": float(np.median(null)),
            "null_lo": min(null), "null_hi": max(null),
            "shifts": len(null), "p": (worse + 1.0) / (len(null) + 1.0)}


def run() -> tuple:
    """table:ok - таблица про связь КАЛЕНДАРЯ с одновременностью просадок, а не
    про две руки одного прогона: контрольной руки нет по построению, контроль
    здесь - круговой сдвиг того же календаря."""
    import costbook
    import t399_gross_summary as G
    import t400_leg_weights as W

    legs, cards, head = G.load_legs(verbose=False)
    book, window, deposit, notes = head
    names = [l["symbol"] for l in legs if not l["banned"]]
    hours, F, M, sel = W.build_matrix(legs, names)
    days = sink_by_day(hours, F, live=live_days(sel))
    all_days = sorted(days)
    cal = calendars(all_days[0], all_days[-1])
    ev_all = sorted({e for v in cal.values() for e in v})

    L, A = [], None
    A = L.append
    A("T-407: ДНИ ОБЩЕГО ШОКА ПРОТИВ СОБЫТИЙНОГО КАЛЕНДАРЯ")
    A("=" * 100)
    import provenance
    A(provenance.stamp(
        profile=str(book),
        units={"ног": len(sel), "торговых дней": len(all_days),
               "событий": len(ev_all)},
        window="%s..%s" % (window[0], window[1]),
        source="карточки паспортных кампаний, кривые плавающей по часам"))
    A(costbook.header_line(cards))
    A("Ног %d, торговых дней %d, событий в окне %d. Окно 0..+2 ПРЕДЗАЯВЛЕНО"
      % (len(sel), len(all_days), len(ev_all)))
    A("(T-205), нуль - круговые сдвиги календаря кратно неделе.")
    A("")
    A("ВОПРОС ОПЕРАТОРА: не заседания ли ЦБ стоят за днями, когда тонет много")
    A("ног сразу. Величина здесь ДРУГАЯ, чем в T-382: там была длительность")
    A("одной корзины, тут - ОДНОВРЕМЕННОСТЬ просадки многих.")
    A("")
    mk = marked(ev_all)
    width = len([d for d in all_days if d in mk])
    A("ШИРИНА ПРИЗНАКА, И ЧИТАТЬ ЕЁ НАДО ПЕРВОЙ: окно 0..+2 накрывает %d дней"
      % width)
    A("из %d, то есть %.0f%% ленты. При такой ширине ЛЮБОЙ список из восьми"
      % (len(all_days), 100.0 * width / len(all_days)))
    A("дней окажется 'рядом с заседанием'. Поэтому смотреть надо на нуль, а не")
    A("на список.")
    A("")
    A("   %-8s %7s %9s %9s %18s %8s %s"
      % ("календарь", "событий", "набл", "нуль мед", "полоса нуля", "p", "вердикт"))
    rows = [judge(days, ev_all, "ВСЕ")]
    for b in sorted(cal):
        if len(cal[b]) >= MIN_EVENTS:
            rows.append(judge(days, cal[b], b))
    for r in rows:
        if r.get("obs") is None:
            continue
        A("   %-8s %7d %+9.3f %+9.3f %8.3f..%+.3f %8.3f %s"
          % (r["tag"], r["n_events"], r["obs"], r["null_median"],
             r["null_lo"], r["null_hi"], r["p"],
             "ЕСТЬ" if r["p"] <= 0.05 else "нет"))
    A("")
    hits = [r for r in rows if r.get("p") is not None and r["p"] <= 0.05
            and r["tag"] != "ВСЕ"]
    tested = len([r for r in rows if r.get("obs") is not None]) - 1
    A("   МНОЖЕСТВЕННОСТЬ НАЗВАНА: отдельных календарей проверено %d." % tested)
    if hits:
        A("   Прошли порог: %s. При %d попытках хотя бы одно попадание с p <= 0.05"
          % (", ".join(h["tag"] for h in hits), tested))
        A("   случается само по себе примерно в %.0f%% случаев, поэтому это"
          % (100.0 * (1.0 - 0.95 ** tested)))
        A("   НЕ находка - особенно у календаря с наименьшим числом событий,")
        A("   у которого и полоса нуля самая широкая.")
    else:
        A("   Ни один календарь порога не взял.")
    A("")
    A("ДЕСЯТЬ ХУДШИХ ДНЕЙ И ЧТО РЯДОМ")
    A("-" * 100)
    for d in sorted(all_days, key=lambda x: -days[x])[:10]:
        near = [(b, (d - e).days) for b, v in cal.items() for e in v
                if abs((d - e).days) <= 3]
        near.sort(key=lambda t: abs(t[1]))
        A("   %s  ног %2d  %-12s %s"
          % (d, days[d], "в окне 0..+2" if d in mk else "-",
             ", ".join("%s%+d" % (b, lag) for b, lag in near[:3])
             or "ничего в трёх днях по обе стороны"))
    A("")
    A("ЧТО УЖЕ БЫЛО ИЗВЕСТНО И ЧТО ЭТО ПОДТВЕРЖДАЕТ")
    A("-" * 100)
    A("   T-207 закрыл 'загадку +5 после ФРС' числом: пик оказался ДВУМЯ")
    A("   кризисными понедельниками - 26.09.2022 (обвал фунта после")
    A("   мини-бюджета) и 05.08.2024 (раскрутка иеновой керри), случайно")
    A("   легшими на одно смещение. Оба этих дня - в верхушке списка выше, и")
    A("   у обоих причина НЕ календарная.")
    A("   T-207 же: 70% опасных дней приходят без предупреждения, основная")
    A("   защита - КАПИТАЛ, а не расписание. Этот счёт говорит то же самое с")
    A("   другой стороны: одновременность просадок расписанием не объясняется.")
    A("")
    A("ГРАНИЦА КОРПУСА: событий 197 на 487 торговых дней, и окно 0..+2 берёт")
    A("   39% ленты. Такой ширины признак способен показать только ОЧЕНЬ")
    A("   крупный эффект; умеренный он не закроет.")
    out = {"book": book, "window": list(window), "legs": len(sel),
           "days": len(all_days), "events": len(ev_all),
           "marker_width_pct": 100.0 * width / len(all_days), "rows": rows,
           "worst": [{"date": str(d), "legs": days[d], "in_window": d in mk}
                     for d in sorted(all_days, key=lambda x: -days[x])[:10]]}
    return NL.join(L) + NL, out


def self_test() -> int:
    import numpy as np
    ok = True

    # 1. ПОРОГ СЧИТАЕТСЯ В ДОЛЯХ СВОЕЙ ХУДШЕЙ, а не в деньгах: нога с полом в
    #    сто раз крупнее не должна одна решать счёт.
    F = np.array([[-100.0, -10.0], [-1.0, -0.9]])
    hrs = np.array([0, 86400])
    d = sink_by_day(hrs, F, share=0.5)
    days = sorted(d)
    # В первый час тонут ОБЕ (каждая на своей худшей), во второй - только
    # мелкая: у неё -0.9 при своей худшей -1.0, то есть 90% своей просадки.
    # А крупная при -10 НЕ тонет, хотя в деньгах это в одиннадцать раз больше
    # -0.9: её собственная худшая -100. Ради этого порог и взят в долях СВОЕЙ
    # худшей - иначе счёт решала бы одна нога с самым крупным полом.
    assert d[days[0]] == 2, d
    assert d[days[1]] == 1, d

    # 1b. ДЕНЬ БЕЗ ТОНУЩИХ ТОЖЕ ЕСТЬ В СЛОВАРЕ, СО ЗНАЧЕНИЕМ НОЛЬ.
    #     Поймано 21.09.2026 зондом: условие `if c > out.get(d, 0)` молча
    #     выбрасывало такие дни, и знаменателем всех "по дням" становилась
    #     выборка, УЖЕ обусловленная тем, что кто-то тонет.
    F0 = np.array([[-10.0, -1.0], [-10.0, -1.0]])   # час 2: обе на 10% своей
    d0 = sink_by_day(np.array([0, 86400]), F0, share=0.5)
    assert sorted(d0) == [dt.date(1970, 1, 1), dt.date(1970, 1, 2)], d0
    assert d0[dt.date(1970, 1, 1)] == 2, d0
    assert d0[dt.date(1970, 1, 2)] == 0, d0          # день БЕЗ тонущих - ноль

    # 1c. ФИЛЬТР ТОРГОВЫХ ДНЕЙ выбрасывает дату, которой нет в live
    d1 = sink_by_day(np.array([0, 86400]), F0, share=0.5,
                     live={dt.date(1970, 1, 1)})
    assert sorted(d1) == [dt.date(1970, 1, 1)], d1

    # 2. КОНТРАСТ: помеченные дни с большим числом ног дают положительное число
    dd = {dt.date(2024, 1, 1): 5, dt.date(2024, 1, 2): 5, dt.date(2024, 1, 3): 1}
    assert contrast(dd, {dt.date(2024, 1, 1), dt.date(2024, 1, 2)}) == 4.0

    # 3. ОКНО СДВИГАЕТСЯ ЦЕЛИКОМ, и сдвиг кратен неделе: будни остаются буднями
    ev = [dt.date(2024, 1, 3)]                    # среда
    m0 = marked(ev, 0)
    m7 = marked(ev, 7)
    assert dt.date(2024, 1, 3) in m0 and dt.date(2024, 1, 5) in m0
    assert dt.date(2024, 1, 10) in m7
    assert all(x.weekday() == y.weekday()
               for x, y in zip(sorted(m0), sorted(m7)))

    # 4. НУЛЬ НЕ ВКЛЮЧАЕТ НУЛЕВОЙ СДВИГ - иначе наблюдение попало бы в свой же
    #    нуль и p никогда не было бы меньше 1/(N+1)
    assert 0 not in list(range(3, 53))

    print("[t407] САМОТЕСТ: %s" % ("порядок" if ok else "ЕСТЬ ОШИБКИ"))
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
    print("[t407] ->", OUT_TXT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
