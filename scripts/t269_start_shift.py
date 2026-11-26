# -*- coding: utf-8 -*-
"""T-269 п.2: одно событие превращается в ЧАСТОТУ - 1 141 холодный старт на ногу.

ЗАЧЕМ. Планка ноги, её пол и число прочности посчитаны на ОДНОЙ истории: один старт,
одно окно, один максимум. Такой максимум - свойство того, что мы смотрели четыре года, а
не свойство рынка. Марафон T-260 даёт другое: тот же чемпион, запущенный 1 141 раз с
разных дней, каждый раз на 12 месяцев. Один и тот же рынок, но 1 141 разных «дней
рождения» - и теперь «нога однажды просела до 4 719» становится вопросом «в какой доле
годов она проседает НАСТОЛЬКО».

ЧТО ЭТО ЗАКРЫВАЕТ И ЧЕГО НЕ ЗАКРЫВАЕТ. Закрывает частоту внутри виденной ленты: доля
годовых окон, где пол доходит до депозита, - прямая проверка числа прочности t* из
T-266 (оно предсказывало пробой раз в 6-8 лет на ногу). НЕ закрывает хвост за пределами
ленты: окна перекрываются и делят одни и те же кризисы, поэтому 1 141 старт - это НЕ
1 141 независимое наблюдение, а примерно четыре независимых года, нарезанных мелко.
Отсюда правило чтения: доли считать можно, доверительные интервалы по числу окон - нет.

    python -X utf8 scripts/t269_start_shift.py
    python -X utf8 scripts/t269_start_shift.py --self-test
"""
import argparse
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

STARTS_EXPECTED = 1141


def pct(vals: list, p: float) -> float:
    if not vals:
        return 0.0
    xs = sorted(vals)
    if len(xs) == 1:
        return float(xs[0])
    k = (len(xs) - 1) * (p / 100.0)
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return float(xs[lo] + (xs[hi] - xs[lo]) * (k - lo))


def leg_stats(sym: str, plank: float, rows: list) -> dict:
    """Статистика по холодным стартам одной ноги."""
    floors = [r["floor"] for r in rows if r.get("floor") is not None]
    incomes = [r["income"] for r in rows if r.get("income") is not None]
    n = len(rows)
    breach = sum(1 for f in floors if f >= plank) if plank else 0
    half = sum(1 for f in floors if f >= 0.5 * plank) if plank else 0
    worst = max(floors) if floors else 0.0
    return {
        "symbol": sym, "starts": n, "plank": plank,
        "floor_p50": pct(floors, 50), "floor_p90": pct(floors, 90),
        "floor_p99": pct(floors, 99), "floor_max": worst,
        "spread": (pct(floors, 99) / pct(floors, 50)) if pct(floors, 50) else 0.0,
        "breach": breach, "breach_share": (100.0 * breach / n) if n else 0.0,
        "half_share": (100.0 * half / n) if n else 0.0,
        "income_p10": pct(incomes, 10), "income_p50": pct(incomes, 50),
        "loss_share": (100.0 * sum(1 for x in incomes if x < 0) / len(incomes)) if incomes else 0.0,
    }


def collect(capital: str = "plank", profile: str = "robo") -> tuple:
    """Статистика ног и корзины. capital: plank - сумма планок (одиночные счета),
    basket - доли корзинного капитала (архитектура T-268, счёт на тикер).

    РАЗМЕЩЕНИЕ КАПИТАЛА МЕНЯЕТ ОТВЕТ, а не только масштаб (11.09): под планками худшим
    разбавителем выходит GBPCHF (+3.3 пункта при выбросе), под долями корзины - CADCHF
    (+2.2), потому что доля считается от ПОЛА, а не от планки, и дорогая по планке нога
    дешевеет. Поэтому линейка называется явно, а не подразумевается."""
    from t268_mutual_aid import load_legs
    import t260_daily_runner as dr
    lg = load_legs(profile=profile)
    out, per_leg, planks = [], {}, {}
    for sym in sorted(lg):
        cat = dr.catalog_dir(sym, profile)
        if not glob.glob(os.path.join(cat, "d*.json*")):
            continue
        plank = float((lg[sym]["plank"] or {}).get("capital_so50") or 0.0)
        rows = dr.rows(sym, profile)
        if capital == "basket":
            from t268_mutual_aid import deposits
            plank_for_cap = float(deposits(lg, "basket").get(sym) or 0.0)
        else:
            plank_for_cap = plank
        out.append(leg_stats(sym, plank, rows))
        per_leg[sym] = rows
        planks[sym] = plank_for_cap
    cap_of = None
    if capital == "basket":
        from t268_mutual_aid import joint_capital
        cap_of = lambda syms: joint_capital({s: lg[s] for s in syms})   # noqa: E731
    b = basket(per_leg, planks, cap_of) if per_leg else {}
    if b:
        b["loo"] = leave_one_out(per_leg, planks, cap_of)
        _cap = cap_of or (lambda syms: sum(planks.get(s, 0.0) for s in syms))
        b["split"] = split_test(per_leg, _cap)
        b["splits"] = split_many(per_leg, _cap)
        b["shape"] = shape(per_leg, planks)
    return out, b


def basket(per_leg: dict, planks, cap_of=None) -> dict:
    """Результат КОРЗИНЫ по каждому дню рождения: складываем ноги по общему старту.

    Смысл: до сих пор всё мерилось поногово, а торгуется корзина. Берутся только те
    старты, которые есть у ВСЕХ ног - иначе сумма по разному числу ног сравнивалась бы
    сама с собой. Доход складывается честно. Пол складывается тоже, и это ВЕРХНЯЯ
    оценка: полы ног приходятся на разные часы, поэтому настоящая потребность корзины
    меньше суммы - насколько, знает только почасовая сверка (T-268)."""
    common = None
    for sym, rows in per_leg.items():
        have = {r["start"] for r in rows if r.get("income") is not None}
        common = have if common is None else (common & have)
    common = sorted(common or [])
    inc, flo = [], []
    for st in common:
        i = f = 0.0
        for sym, rows in per_leg.items():
            for r in rows:
                if r["start"] == st:
                    i += float(r.get("income") or 0.0)
                    f += float(r.get("floor") or 0.0)
                    break
        inc.append(i)
        flo.append(f)
    cap = cap_of(sorted(per_leg)) if cap_of else sum(planks.values())
    return {
        "starts": len(common), "legs": len(per_leg), "capital": cap,
        "income_p10": pct(inc, 10), "income_p50": pct(inc, 50),
        "income_p90": pct(inc, 90), "income_min": min(inc) if inc else 0.0,
        "loss_share": (100.0 * sum(1 for x in inc if x < 0) / len(inc)) if inc else 0.0,
        "floor_p50": pct(flo, 50), "floor_p99": pct(flo, 99),
        "floor_max": max(flo) if flo else 0.0,
        "yield_p50": (100.0 * pct(inc, 50) / cap) if cap else 0.0,
        "yield_p10": (100.0 * pct(inc, 10) / cap) if cap else 0.0,
    }


def leave_one_out(per_leg: dict, planks: dict, cap_of=None) -> list:
    """Корзина БЕЗ каждой ноги по очереди - вклад ноги, а не её собственный вид.

    ЗАЧЕМ ИМЕННО ТАК. Нога с 31.8% убыточных лет выглядит кандидатом на вылет, но
    корзина теряет деньги в 0.5% лет именно потому, что ноги теряют в РАЗНЫЕ годы.
    Значит судить ногу надо тем, что корзина теряет, оставшись без неё - и мерить в
    ДОХОДНОСТИ НА КАПИТАЛ, потому что выброшенная нога забирает с собой и свой капитал.
    Нога «мешает», только если без неё доходность на капитал РАСТЁТ."""
    # КАПИТАЛ УРЕЗАННОЙ КОРЗИНЫ ПЕРЕСЧИТЫВАЕТСЯ, А НЕ ВЫЧИТАЕТСЯ (поймано 11.09
    # расхождением с ручным замером: +11.8 пункта против +1.6). Доля корзинного
    # капитала считается от СОВМЕСТНОГО пола, поэтому выброс ноги меняет доли всех
    # остальных; вычесть её долю значит объявить капитал меньше, чем он есть, и
    # приписать выбросу чужую доходность.
    full = basket(per_leg, planks, cap_of)
    out = []
    for sym in sorted(per_leg):
        rest = {k: v for k, v in per_leg.items() if k != sym}
        rp = {k: v for k, v in planks.items() if k != sym}
        if not rest:
            continue
        b = basket(rest, rp, cap_of)
        out.append({"dropped": sym, "yield_p50": b["yield_p50"],
                    "yield_p10": b["yield_p10"], "loss_share": b["loss_share"],
                    "capital": b["capital"],
                    "d_p50": b["yield_p50"] - full["yield_p50"],
                    "d_p10": b["yield_p10"] - full["yield_p10"]})
    return sorted(out, key=lambda r: -r["d_p50"])


def year_blocks(dates: list) -> list:
    """Неперекрывающиеся блоки СТАРТОВ по 12 месяцев.

    Окна внутри блока перекрываются (старты идут каждый день), но блоки между собой не
    делят ни одной даты начала - этого хватает, чтобы спросить о ФОРМЕ ряда."""
    out, cur, start_ym = [], [], 0
    for d in dates:
        ym = int(str(d)[:6])
        if not cur:
            cur, start_ym = [d], ym
            continue
        if (ym // 100 - start_ym // 100) * 12 + (ym % 100 - start_ym % 100) >= 12:
            out.append(cur)
            cur, start_ym = [d], ym
        else:
            cur.append(d)
    if cur:
        out.append(cur)
    return out


def shape(per_leg: dict, caps: dict, min_block: int = 200) -> dict:
    """СИНУСОИДА ИЛИ СПУСК: доходность ноги по годовым блокам плюс устойчивость ранга.

    ВОПРОС ОПЕРАТОРА 11.09: «эффективность ноги - это синусоида или нисходящий график?»
    Внутри одной выборки эти две вещи НЕ различимы в принципе: полупериод длиннее окна
    выглядит трендом. Но различима ОТНОСИТЕЛЬНАЯ форма: если проваливаются все ноги
    разом - это рынок; если нога продолжает падать, когда остальные вернулись, - это её
    собственное. Поэтому прибор печатает все ноги рядом, а не каждую отдельно.

    Второй ответ здесь же - устойчивость РАНГА ног между собой. Её нельзя путать с
    переносом ранга КОНФИГОВ внутри ноги (тот слабый, от -0.38 до +0.50): это разные
    вещи, и 11.09 они впервые оказались измерены рядом."""
    common = None
    idx = {}
    for sym, rows in per_leg.items():
        have = {r["start"] for r in rows if r.get("income") is not None}
        common = have if common is None else (common & have)
        idx[sym] = {r["start"]: float(r.get("income") or 0.0) for r in rows}
    common = sorted(common or [])
    blocks = [b for b in year_blocks(common)]
    full = [b for b in blocks if len(b) >= min_block]
    if len(full) < 2:
        return {}
    rows, ranks = [], {s: [] for s in per_leg}
    for sym in sorted(per_leg):
        ys = []
        for b in blocks:
            inc = [idx[sym].get(d, 0.0) for d in b]
            cap = caps.get(sym) or 0.0
            ys.append((100.0 * pct(inc, 50) / cap) if cap else 0.0)
        down = all(ys[i] >= ys[i + 1] for i in range(len(ys) - 1))
        up = all(ys[i] <= ys[i + 1] for i in range(len(ys) - 1))
        rows.append({"symbol": sym, "yields": ys,
                     "form": "СПУСК" if down else ("подъём" if up else "вверх-вниз")})
    for b in full:
        order = sorted(((pct([idx[s].get(d, 0.0) for d in b], 50) / (caps.get(s) or 1.0)), s)
                       for s in sorted(per_leg))
        for pos, (_y, s) in enumerate(reversed(order), 1):
            ranks[s].append(pos)
    for r in rows:
        r["ranks"] = ranks[r["symbol"]]
        r["rank_span"] = (max(r["ranks"]) - min(r["ranks"])) if r["ranks"] else 0
    return {"blocks": [(b[0], b[-1], len(b)) for b in blocks],
            "full_blocks": len(full), "rows": rows}


def render_shape(sh: dict) -> list:
    if not sh:
        return []
    nb = len(sh["blocks"])
    L = ["",
         "ФОРМА РЯДА: СИНУСОИДА ИЛИ СПУСК (доходность на капитал по годовым блокам)",
         "  блоки стартов: " + ", ".join("%s..%s (%d)" % b for b in sh["blocks"]),
         "",
         "  %-8s %s %s  %s" % ("нога", " ".join("%7s" % ("блок%d" % (i + 1))
                                                for i in range(nb)),
                               " ".join("%3s" % ("р%d" % (i + 1))
                                        for i in range(sh["full_blocks"])), "форма")]
    for r in sorted(sh["rows"], key=lambda x: sum(x["ranks"] or [99])):
        L.append("  %-8s %s %s  %s%s" % (
            r["symbol"],
            " ".join("%6.1f%%" % y for y in r["yields"]),
            " ".join("%3d" % k for k in r["ranks"]),
            r["form"],
            "" if r["rank_span"] <= 2 else " (ранг скачет на %d)" % r["rank_span"]))
    downs = [r["symbol"] for r in sh["rows"] if r["form"] == "СПУСК"]
    spans = sorted(r["rank_span"] for r in sh["rows"] if r["ranks"])
    L += ["",
          "  монотонный спуск: %s" % (", ".join(downs) if downs else "ни одной ноги"),
          "  медианный разброс ранга: %d мест из %d - порядок НОГ между собой %s" % (
              spans[len(spans) // 2] if spans else 0, len(sh["rows"]),
              "устойчив" if spans and spans[len(spans) // 2] <= 2 else "плывёт"),
          "  (не путать с переносом ранга КОНФИГОВ внутри ноги - тот слабый, -0.38..+0.50)",
          "",
          "  ЧИТАТЬ ТАК: провал, общий для всех ног, - это рынок, а не усталость конфига.",
          "  Собственный спуск ноги виден только относительно остальных: она падает, когда",
          "  другие вернулись. Внутри одной выборки длинную синусоиду от тренда не отличить."]
    return L


def split_many(per_leg: dict, cap_of, fracs=(1.0/3, 0.5, 2.0/3), min_legs: int = 6) -> list:
    """Тот же суд на НЕСКОЛЬКИХ границах - приёмка T-271 п.3.

    Один split это проверка, а не статистика: граница могла попасть удачно. Три
    границы (треть, половина, две трети) отвечают на вопрос «выживает ли перевес
    ВЕЗДЕ», и именно это, а не размер перевеса, решает, верить ли отбору."""
    return [dict(split_test(per_leg, cap_of, min_legs, frac), frac=frac) for frac in fracs]


def split_test(per_leg: dict, cap_of, min_legs: int = 6, frac: float = 0.5) -> dict:
    """ЧЕСТНЫЙ СУД ОТБОРА: состав выбирается по ПЕРВОЙ половине дней рождения и
    судится по ВТОРОЙ, которой он не видел.

    ЗАЧЕМ (11.09). Жадная обрезка корзины на всей ленте поднимает доходность с 76% до
    130% - и это ровно тот приём, за который проект уже платил: отбор по тем же данным,
    на которых меряют. Поэтому обрезка делается на первой половине стартов, а число
    называется на второй. Сравнивать надо ВНУТРИ периода: вторая половина была лучше для
    всех, поэтому «отобранный состав вырос» ничего не значит без строки «все ноги» рядом.

    ЧЕГО ЭТА ПРОВЕРКА НЕ ДАЁТ. Половины НЕ независимы: старт из первой половины торгует
    12 месяцев и заезжает в территорию второй, так что честного разделения тут около
    года, а не половина ленты. И split один - это проверка, а не статистика."""
    common = None
    idx = {}
    for sym, rows in per_leg.items():
        have = {r["start"] for r in rows if r.get("income") is not None}
        common = have if common is None else (common & have)
        idx[sym] = {r["start"]: float(r.get("income") or 0.0) for r in rows}
    common = sorted(common or [])
    if len(common) < 4:
        return {}
    cut = max(1, min(len(common) - 1, int(len(common) * float(frac))))
    mid = common[cut]
    first = [d for d in common if d < mid]
    second = [d for d in common if d >= mid]

    def stat(syms, dates):
        inc = [sum(idx[s].get(d, 0.0) for s in syms) for d in dates]
        cap = cap_of(sorted(syms))
        return {"p50": (100.0 * pct(inc, 50) / cap) if cap else 0.0,
                "p10": (100.0 * pct(inc, 10) / cap) if cap else 0.0,
                "loss": (100.0 * sum(1 for x in inc if x < 0) / len(inc)) if inc else 0.0,
                "capital": cap}

    cur = sorted(per_leg)
    while len(cur) > min_legs:
        base = stat(cur, first)["p50"]
        best = None
        for s in cur:
            r = stat([x for x in cur if x != s], first)["p50"]
            if best is None or r > best[0]:
                best = (r, s)
        if not best or best[0] <= base:
            break
        cur = [x for x in cur if x != best[1]]
    return {"boundary": mid, "first": len(first), "second": len(second),
            "picked": cur, "dropped": [s for s in sorted(per_leg) if s not in cur],
            "all_first": stat(sorted(per_leg), first), "all_second": stat(sorted(per_leg), second),
            "picked_first": stat(cur, first), "picked_second": stat(cur, second)}


def render_splits(sps: list) -> list:
    """Сводка по нескольким границам: выживает ли перевес ВЕЗДЕ."""
    sps = [x for x in sps if x]
    if not sps:
        return []
    L = ["",
         "ОТБОР НА НЕСКОЛЬКИХ ГРАНИЦАХ (T-271 п.3: один split - проверка, не статистика)",
         "  %-9s %-10s %7s %9s %9s %s" % ("граница", "дата", "ног", "на своей", "на чужой",
                                          "состав")]
    for sp in sps:
        g1 = sp["picked_first"]["p50"] - sp["all_first"]["p50"]
        g2 = sp["picked_second"]["p50"] - sp["all_second"]["p50"]
        L.append("  %-9.2f %-10s %7d %+8.1f %+9.1f %s" % (
            sp.get("frac") or 0.5, sp["boundary"], len(sp["picked"]), g1, g2,
            ", ".join(sp["picked"])))
    gains = [sp["picked_second"]["p50"] - sp["all_second"]["p50"] for sp in sps]
    core = set(sps[0]["picked"])
    for sp in sps[1:]:
        core &= set(sp["picked"])
    L += ["",
          "  перевес на ЧУЖОЙ половине: %s" % (
              "выжил на всех %d границах (%s)" % (
                  len(sps), ", ".join("%+.1f" % g for g in gains))
              if all(g > 0 for g in gains) else
              "ВЫЖИЛ НЕ ВЕЗДЕ (%s) - отбору верить нельзя" % (
                  ", ".join("%+.1f" % g for g in gains))),
          "  ядро состава (выбрано на ВСЕХ границах): %s" % (
              ", ".join(sorted(core)) if core else "пусто - состав неустойчив"),
          "  ЧИТАТЬ ТАК: доверять надо ЯДРУ, а не отдельному составу: нога, попавшая в",
          "  выбор только на одной границе, выбрана шумом деления, а не своим вкладом."]
    return L


def render_split(sp: dict) -> list:
    if not sp:
        return []
    L = ["",
         "ЧЕСТНЫЙ СУД ОТБОРА (состав выбран по первой половине, судится по второй)",
         "  граница %s: первых дней рождения %d, вторых %d" % (
             sp["boundary"], sp["first"], sp["second"]),
         "  оставлено: %s" % ", ".join(sp["picked"]),
         "  выброшено: %s" % ", ".join(sp["dropped"]),
         "",
         "  %-26s %10s %9s %10s" % ("", "медиана%", "p10%", "капитал")]
    for name, key in (("ПЕРВАЯ половина, все", "all_first"),
                      ("ПЕРВАЯ половина, отбор", "picked_first"),
                      ("ВТОРАЯ половина, все", "all_second"),
                      ("ВТОРАЯ половина, отбор", "picked_second")):
        r = sp[key]
        L.append("  %-26s %9.1f%% %8.1f%% %10.0f" % (name, r["p50"], r["p10"], r["capital"]))
    gain1 = sp["picked_first"]["p50"] - sp["all_first"]["p50"]
    gain2 = sp["picked_second"]["p50"] - sp["all_second"]["p50"]
    L += ["",
          "  перевес отбора: %+.1f пункта на СВОЕЙ половине, %+.1f на ЧУЖОЙ" % (gain1, gain2),
          "  (перевес на чужой половине и есть перенос; на своей он всегда есть)",
          "  ОГОВОРКА: половины не независимы - старт из первой торгует 12 месяцев и",
          "  заезжает во вторую, честного разделения тут около года. И split один."]
    return L


def render_loo(rows: list, full: dict) -> list:
    if not rows:
        return []
    L = ["",
         "КОРЗИНА БЕЗ ОДНОЙ НОГИ (вклад ноги, а не её собственный вид):",
         "  %-8s %10s %10s %10s %9s" % ("без кого", "медиана%", "изменение", "p10%",
                                        "убыт%")]
    for r in rows:
        L.append("  %-8s %9.1f%% %+9.1f %9.1f%% %8.1f%%" % (
            r["dropped"], r["yield_p50"], r["d_p50"], r["yield_p10"], r["loss_share"]))
    worst = rows[0]
    if worst["d_p50"] > 0:
        L.append("  БЕЗ %s корзина ДОХОДНЕЕ на %.1f пункта - нога тянет вниз" % (
            worst["dropped"], worst["d_p50"]))
    else:
        L.append("  ни одна нога не мешает: без любой доходность на капитал падает")
    return L


def render_basket(b: dict) -> list:
    if not b or not b["starts"]:
        return []
    return ["",
            "КОРЗИНА ЦЕЛИКОМ (%d ног, %d общих дней рождения, капитал %.0f):" % (
                b["legs"], b["starts"], b["capital"]),
            "  доход за год: p10 %.0f, медиана %.0f, p90 %.0f, худший %.0f" % (
                b["income_p10"], b["income_p50"], b["income_p90"], b["income_min"]),
            "  доходность на капитал: медиана %.1f%% в год, p10 %.1f%%" % (
                b["yield_p50"], b["yield_p10"]),
            "  убыточных лет: %.1f%% дней рождения" % b["loss_share"],
            "  сумма полов: медиана %.0f, p99 %.0f, максимум %.0f (ВЕРХНЯЯ оценка -" % (
                b["floor_p50"], b["floor_p99"], b["floor_max"]),
            "  полы ног приходятся на разные часы, настоящая потребность меньше)"]


CAPITAL_BASIS = {
    "basket": "совместный капитал корзины - все ноги на одном счёте (--capital basket)",
    "plank": "сумма капиталов ног - каждая нога на своём счёте (--capital plank)",
}


def render(rows: list, b: dict = None, capital: str = "plank", profile: str = None) -> str:
    L = ["ХОЛОДНЫЕ СТАРТЫ: ОДНО СОБЫТИЕ СТАЛО ЧАСТОТОЙ (T-269 п.2, марафон T-260)",
         # ЧИСЛО ИСХОДНЫХ ЕДИНИЦ В ШАПКЕ (урок 12.09): отчёт, назвавший профиль, обязан
         # печатать, сколько стартов он реально прочитал - подмена каталога ловится этим
         # за секунду, а не через вердикт, посчитанный на смеси.
         "каждая строка - один чемпион; стартов прочитано: %s" % (
             ", ".join(sorted({str(r["starts"]) for r in rows})) if rows else "0"),
         # ЛИНЕЙКА КАПИТАЛА В ШАПКЕ (28.09): докстринг collect() обещал называть её явно, а
         # текст не называл - и две сборки центового отчёта (капитал 28557 и 74809,
         # доходность 65% и 25%) читались как два разных результата, будучи одним
         # результатом на двух линейках.
         "линейка капитала: %s%s" % (CAPITAL_BASIS[capital], "; профиль %s" % profile if profile else ""),
         "",
         "%-8s %6s %9s %9s %9s %9s %7s %8s %9s %9s %7s" % (
             "нога", "стартов", "планка", "пол p50", "пол p90", "пол p99", "p99/p50",
             "пробоев", "доход p10", "доход p50", "убыт%")]
    for r in rows:
        L.append("%-8s %6d %9.0f %9.0f %9.0f %9.0f %7.2f %7.1f%% %9.0f %9.0f %6.1f%%" % (
            r["symbol"], r["starts"], r["plank"], r["floor_p50"], r["floor_p90"],
            r["floor_p99"], r["spread"], r["breach_share"], r["income_p10"],
            r["income_p50"], r["loss_share"]))
    if rows:
        sp = sorted(r["spread"] for r in rows if r["spread"])
        br = sorted(r["breach_share"] for r in rows)
        tot_b = sum(r["breach"] for r in rows)
        tot_n = sum(r["starts"] for r in rows)
        L += ["",
              "разброс пола по дню рождения (p99/p50): медиана %.2f, от %.2f до %.2f" % (
                  sp[len(sp) // 2], sp[0], sp[-1]) if sp else "",
              "пробоев планки: %d из %d годовых окон (%.2f%%), по ногам от %.1f%% до %.1f%%" % (
                  tot_b, tot_n, 100.0 * tot_b / tot_n if tot_n else 0.0, br[0], br[-1]),
              "",
              "ЧИТАТЬ ТАК: «пол p50» - типичная просадка за год, «p99» - тяжёлый год;",
              "их отношение говорит, насколько результат зависит от ДНЯ РОЖДЕНИЯ, а не от",
              "конфига. «Пробоев» - доля годовых окон, где пол дошёл до планки: это прямая",
              "проверка числа прочности T-266 (оно обещало пробой раз в 6-8 лет на ногу,",
              "то есть 12-17% годовых окон). Окна ПЕРЕКРЫВАЮТСЯ и делят одни и те же",
              "кризисы: 1 141 старт это не 1 141 независимое наблюдение, а четыре года,",
              "нарезанных мелко - доли считать можно, доверительные интервалы нет."]
        L += render_basket(b or {})
        L += render_loo((b or {}).get("loo") or [], b or {})
        L += render_split((b or {}).get("split") or {})
        L += render_splits((b or {}).get("splits") or [])
        L += render_shape((b or {}).get("shape") or {})
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    assert pct([1.0], 50) == 1.0 and pct([], 90) == 0.0
    assert abs(pct([0.0, 10.0], 50) - 5.0) < 1e-9
    assert abs(pct(list(range(101)), 99) - 99.0) < 1e-9
    rows = [{"floor": 100.0, "income": 10.0}, {"floor": 200.0, "income": -5.0},
            {"floor": 900.0, "income": 30.0}, {"floor": 300.0, "income": 20.0}]
    st = leg_stats("TEST", 800.0, rows)
    assert st["starts"] == 4 and st["breach"] == 1, st
    assert abs(st["breach_share"] - 25.0) < 1e-9
    assert st["floor_max"] == 900.0
    assert abs(st["loss_share"] - 25.0) < 1e-9
    # ПЛАНКА НОЛЬ не должна выдумывать пробои
    assert leg_stats("X", 0.0, rows)["breach"] == 0
    # ПРОПУСКИ в поле пола не роняют прибор и не считаются нулями
    holed = [{"floor": None, "income": 1.0}, {"floor": 50.0, "income": 2.0}]
    st2 = leg_stats("Y", 40.0, holed)
    assert st2["starts"] == 2 and st2["breach"] == 1, st2
    txt = render([st])
    assert "TEST" in txt and "ДНЯ РОЖДЕНИЯ" in txt
    # КОРЗИНА: только ОБЩИЕ дни рождения, иначе сумма по разному числу ног
    per = {"A": [{"start": "20220601", "income": 10.0, "floor": 100.0},
                 {"start": "20220602", "income": -4.0, "floor": 200.0}],
           "B": [{"start": "20220601", "income": 5.0, "floor": 50.0}]}
    bk = basket(per, {"A": 1000.0, "B": 500.0})
    # КАПИТАЛ МОЖЕТ ПЕРЕСЧИТЫВАТЬСЯ ФУНКЦИЕЙ, а не складываться
    bk2 = basket(per, {"A": 1000.0, "B": 500.0}, cap_of=lambda syms: 3000.0)
    assert bk2["capital"] == 3000.0 and abs(bk2["yield_p50"] - 0.5) < 1e-9, bk2
    assert bk["starts"] == 1 and abs(bk["income_p50"] - 15.0) < 1e-9, bk
    assert abs(bk["floor_p50"] - 150.0) < 1e-9 and bk["capital"] == 1500.0
    assert abs(bk["yield_p50"] - 1.0) < 1e-9, bk
    assert "КОРЗИНА ЦЕЛИКОМ" in render([st], bk)
    # the capital basis is ALWAYS named in the header (28.09: two builds read as two results)
    assert "линейка капитала: совместный капитал корзины" in render([st], bk, "basket", "cent")
    assert "линейка капитала: сумма капиталов ног" in render([st], bk)
    # ВКЛАД НОГИ: выброс ноги забирает и её капитал, поэтому меряем доходность
    per3 = {"A": [{"start": "d1", "income": 100.0, "floor": 10.0},
                  {"start": "d2", "income": 100.0, "floor": 10.0}],
            "B": [{"start": "d1", "income": 0.0, "floor": 10.0},
                  {"start": "d2", "income": 0.0, "floor": 10.0}]}
    loo = leave_one_out(per3, {"A": 1000.0, "B": 1000.0})
    top = loo[0]
    assert top["dropped"] == "B" and top["d_p50"] > 0, loo
    assert abs(top["yield_p50"] - 10.0) < 1e-9, top
    # ПЕРЕСЧЁТ КАПИТАЛА: урезанная корзина не обязана стоить «минус доля»
    caps = {("A",): 900.0, ("B",): 900.0, ("A", "B"): 2000.0}
    loo2 = leave_one_out(per3, {"A": 1000.0, "B": 1000.0},
                         cap_of=lambda syms: caps[tuple(sorted(syms))])
    assert abs(loo2[0]["yield_p50"] - 100.0 * 100.0 / 900.0) < 1e-9, loo2
    # ЧЕСТНЫЙ СУД: отбор идёт по первой половине, число называется по второй
    per4 = {"GOOD": [{"start": "d%02d" % i, "income": 100.0, "floor": 1.0} for i in range(8)],
            "BAD": [{"start": "d%02d" % i, "income": -50.0, "floor": 1.0} for i in range(8)]}
    sp = split_test(per4, cap_of=lambda syms: 100.0 * len(syms), min_legs=1)
    assert sp["picked"] == ["GOOD"], sp
    assert sp["picked_second"]["p50"] > sp["all_second"]["p50"], sp
    assert sp["first"] == 4 and sp["second"] == 4, sp
    assert "перенос" in chr(10).join(render_split(sp))
    # ТРИ ГРАНИЦЫ: ядро состава - то, что выбрано на всех
    many = split_many(per4, cap_of=lambda syms: 100.0 * len(syms), min_legs=1)
    assert len(many) == 3 and all(m["picked"] == ["GOOD"] for m in many), many
    txt_m = chr(10).join(render_splits(many))
    assert "ядро состава" in txt_m and "GOOD" in txt_m
    assert "выжил на всех 3" in txt_m, txt_m
    # ФОРМА РЯДА: спуск узнаётся, а общий провал не выдаётся за спуск
    days = ["2022%02d01" % m for m in range(6, 13)] +            ["%d%02d01" % (y, m) for y in (2023, 2024, 2025) for m in range(1, 13)]
    down = {"DOWN": [{"start": d, "income": 100.0 - 2.0 * i, "floor": 1.0}
                     for i, d in enumerate(days)],
            "WAVE": [{"start": d, "income": 50.0 + (30.0 if (i // 12) % 2 else -30.0),
                      "floor": 1.0} for i, d in enumerate(days)]}
    sh = shape(down, {"DOWN": 100.0, "WAVE": 100.0}, min_block=5)
    forms = {r["symbol"]: r["form"] for r in sh["rows"]}
    assert forms["DOWN"] == "СПУСК", forms
    assert forms["WAVE"] != "СПУСК", forms
    assert len(sh["blocks"]) >= 3, sh["blocks"]
    assert "медианный разброс ранга" in chr(10).join(render_shape(sh))
    print("самопроверка t269_start_shift: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T269_start_shift.txt"))
    ap.add_argument("--capital", default="plank", choices=("plank", "basket"),
                    help="линейка капитала: сумма планок или доли корзинного капитала")
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"),
                    help="профиль марафона: карточки и планка берутся его")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rows, b = collect(a.capital, a.profile)
    if not rows:
        print("карточек холодных стартов не нашлось")
        return 1
    txt = render(rows, b, a.capital, a.profile)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
