# -*- coding: utf-8 -*-
"""T-328 пункт 6: НАСТОЯЩИЙ прогон при lots_base x2 против масштабированной кривой.

ЗАЧЕМ ЭТО ЕДИНСТВЕННЫЙ ОСТАВШИЙСЯ ДОЛГ T-286. Все числа руки с поднятым лотом там
ПРОИЗВОДНЫЕ: t286_basket_trim.scaled() умножает часовую кривую на два, и движок с
lots_base 0.02 не запускался ни разу. Чтение движка 16.09 показало, что поордерно
удвоение ломается округлением к 0.01 (4 колена из 15 на дефолтах, накопленный объём
мелкой корзины до +16.7% сверх 2x, база тейка съезжает до 0.14 шага сетки), а значит
корзина закрывается по ДРУГОЙ цене - это не масштаб, а другая траектория. Аудитор
потребовал закрыть класс замером, и он прав: правило "тратить не больше половины
освободившегося пола" держится на четырёх процентных пунктах запаса маржи (128% против
132% в честном суде), и прибавка объёма их съедает.

ЧТО СРАВНИВАЕТСЯ. Одна нога, одна лента, один старт, две руки: чемпион как есть и он же
с удвоенным базовым объёмом обеих сторон. Измеренная кривая руки x2 против кривой руки
x1, УМНОЖЕННОЙ на два - той самой, на которой построен T-286. Разница называется числом
по четырём величинам: худшая плавающая, пиковая маржа, пол по формуле планки и доход.
Отдельно - сделки: если их число разошлось, значит поменялась ТРАЕКТОРИЯ, а не размер.

ПОРОГ, НАЗВАННЫЙ ДО ПРОГОНА: расхождение пола больше 10% означает, что доли траты T-286
пересуживаются на настоящих прогонах поднятых ног, а не на кривых.

table:ok - здесь сверка ДВУХ КРИВЫХ одной ноги (пол, маржа, доход, сделки), а не
вердикт рычага по окнам; парный суд по окнам живёт в T-286.

    python -X utf8 scripts/t328_lot_x2_probe.py --symbol AUDCAD --profile robo --run
    python -X utf8 scripts/t328_lot_x2_probe.py --symbol AUDCAD --profile robo --judge
    python -X utf8 scripts/t328_lot_x2_probe.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

STUDY = "t328_lot_x2"
FLOOR_TOL_PCT = 10.0


def catalog(symbol, profile, padded=False):
    """Каталог рук. ПЛАТНЫЙ И БЕСПЛАТНЫЙ МИРЫ ЖИВУТ ОТДЕЛЬНО (T-335, 17.09): карточки,
    посчитанные без пада книги, остаются под старым именем и читаются padded=False."""
    name = "T328_LOTX2_%s_%s" % (profile.upper(), symbol.upper())
    if padded:
        from t215_realmoney import book_pad
        pad = book_pad(symbol, profile)
        if pad > 0.0:
            name += "_PAD%s" % ("%.2f" % pad).replace(".", "p")
    return os.path.join(ROOT, "run_catalog", name)


def _champion_raw(symbol, profile):
    """Конфиг чемпиона КАК ЕСТЬ, без пада книги - прежний, бесплатный мир этой пробы.
    Оставлен ради воспроизводимости старых карточек, а не потому что он правильный."""
    import t215_realmoney as rm
    from python_bridge.catalog import cardfile
    rm.set_profile(profile)
    eff = rm.champion_of(symbol.upper())
    if not eff or not eff.get("source"):
        raise SystemExit("нет чемпиона для %s на книге %s" % (symbol, profile))
    cfg = dict(cardfile.read_json(cardfile.resolve(eff["source"]))["config"])
    cfg.pop("symbol", None)
    return cfg


def arms(symbol, profile, padded=False):
    """Две руки: чемпион как есть и он же с удвоенным базовым объёмом.

    Удваивается ИМЕННО базовый объём обеих сторон - это ровно то, что делает
    scaled(), когда множит кривую на два, и потому сравнение честное.

    ПОЧЕМУ ЗДЕСЬ НУЖЕН ПАД КНИГИ, ХОТЯ ОБЕ РУКИ В ОДНОМ МИРЕ (T-335, 17.09). Сначала я
    решил, что общий ноль сократится в сравнении, раз число сделок у рук почти равно
    (AUDCAD 5 921 против 5 969, CADCHF 1 826 против 1 833). Замер это отменил: пад - не
    пропорциональный налог, а ДРУГОЙ ПУТЬ. Тот же конфиг чемпиона в двух мирах даёт
    разницу дохода от -2% (AUDCAD, платная лента ДОРОЖЕ) до +8% (EURGBP), знак не
    устойчив, и часть колен не открывается вовсе. Перенести вывод из бесплатного мира
    в платный рассуждением нельзя, а вывод этой пробы кормит правило капитала.
    """
    import t215_realmoney as rm
    rm.set_profile(profile)
    cfg = (rm.champion_config(symbol.upper(), profile) if padded
           else _champion_raw(symbol, profile))
    two = dict(cfg)
    for key in ("lots_base_buy", "lots_base_sell"):
        if two.get(key):
            two[key] = round(float(two[key]) * 2.0, 2)
    return {"x1": cfg, "x2": two}


def curve(card):
    """(часы, циклы) карточки - тем же чтением, что и t268_mutual_aid."""
    import datetime as dt
    hc = (card.get("payload") or {}).get("hourly_curves") or {}
    import closed_hours as CH                      # T-525: a closed hour carries the last live floating and margin, it is not 0.0
    hours = CH.hours_of(hc) if (hc.get("long") or {}).get("hour_epoch") else []
    cyc = []
    for c in ((card.get("payload") or {}).get("cycles") or []):
        if not c.get("closed"):
            continue
        try:
            t = int(dt.datetime.strptime(str(c["close_time"])[:19].replace("T", " "),
                                         "%Y-%m-%d %H:%M:%S")
                    .replace(tzinfo=dt.timezone.utc).timestamp())
        except (KeyError, ValueError, TypeError):
            continue
        cyc.append((t, float(c.get("profit") or 0.0)))
    cyc.sort()
    return hours, cyc


def measures(hours, cycles, k=1.0):
    """Худшая плавающая, пиковая маржа, пол планки, доход и сделки - при лоте k."""
    worst = min([fl for _e, fl, _m in hours] or [0.0]) * k
    peak = max([mg for _e, _f, mg in hours] or [0.0]) * k
    inc = sum(p for _t, p in cycles) * k
    return {"worst_floating": worst, "peak_margin": peak,
            "floor": (abs(worst) + peak / 2.0) * 1.25,
            "income": inc, "trades": len(cycles)}


def compare(m1, m2):
    """Расхождение ИЗМЕРЕННОЙ руки x2 и масштабированной x1, в процентах."""
    out = {}
    for k in ("worst_floating", "peak_margin", "floor", "income"):
        base = abs(m1[k]) or 1e-12
        # ХУДШАЯ ПЛАВАЮЧАЯ СРАВНИВАЕТСЯ ПО МОДУЛЮ: она отрицательна, и разность
        # "как есть" дала бы МИНУС там, где просадка стала ГЛУБЖЕ. Читать такую
        # таблицу пришлось бы задом наперёд, а это ровно тот класс ошибок, за
        # который заплачено правилом про разложение вердикта.
        if k == "worst_floating":
            out[k] = 100.0 * (abs(m2[k]) - abs(m1[k])) / base
        else:
            out[k] = 100.0 * (m2[k] - m1[k]) / base
    out["trades_x1"], out["trades_x2"] = m1["trades"], m2["trades"]
    out["trades_pct"] = (100.0 * (m2["trades"] - m1["trades"]) / m1["trades"]
                         if m1["trades"] else 0.0)
    return out


def render(symbol, profile, m1, m2, d):
    L = ["T-328 п.6: НАСТОЯЩИЙ ПРОГОН ПРИ ЛОТЕ x2 ПРОТИВ МАСШТАБИРОВАННОЙ КРИВОЙ",
         "нога %s, книга %s; рука x1 умножена на 2 и сверена с измеренной рукой x2" % (
             symbol, profile),
         "",
         "%-22s %14s %14s %12s" % ("величина", "x1 x 2 (счёт)", "x2 (замер)", "разница"),
         "-" * 66]
    for k, name in (("worst_floating", "худшая плавающая"),
                    ("peak_margin", "пиковая маржа"),
                    ("floor", "пол планки"),
                    ("income", "доход закрытый")):
        L.append("%-22s %14.1f %14.1f %11.1f%%" % (name, m1[k], m2[k], d[k]))
    L.append("%-22s %14d %14d %11.1f%%" % ("сделок", d["trades_x1"], d["trades_x2"],
                                           d["trades_pct"]))
    L += ["-" * 66, ""]
    if abs(d["floor"]) > FLOOR_TOL_PCT:
        L += ["ПОЛ РАЗОШЁЛСЯ БОЛЬШЕ ЧЕМ НА %.0f%%: доли траты T-286 обязаны"
              % FLOOR_TOL_PCT,
              "пересуживаться на НАСТОЯЩИХ прогонах поднятых ног, а не на кривых.",
              "Порог был назван ДО прогона, и он сработал."]
    else:
        L += ["ПОЛ СОШЁЛСЯ В ПРЕДЕЛАХ %.0f%%: масштабирование кривой годится для пола,"
              % FLOOR_TOL_PCT,
              "и выводы T-286 в этой части стоят. Это НЕ распространяется на доход:"]
    L += ["",
          "СДЕЛКИ - ОТДЕЛЬНЫЙ ОТВЕТ. Если их число разошлось, поменялся не размер",
          "ставки, а ТРАЕКТОРИЯ: база тейка у поднятого лота съезжает (округление",
          "объёма колена к 0.01), корзина закрывается на другом тике и по другой цене.",
          "Тогда доход руки x2 нельзя получить умножением ни при каком множителе."]
    return chr(10).join(L) + chr(10)


def series(card):
    """(часы, суммарная плавающая) - обе стороны сложены, как в формуле пола."""
    hc = (card.get("payload") or {}).get("hourly_curves") or {}
    epo = (hc.get("long") or {}).get("hour_epoch") or []
    import closed_hours as CH                      # T-525: the window around an episode may start on a closed hour, which carries the standing floating
    return epo, CH.sum_sides((hc.get("long") or {}).get("floating_close"), (hc.get("short") or {}).get("floating_close"), len(epo))


def worst_near(epo, tot, h, win_h=48):
    """Худшая плавающая В ОКРЕСТНОСТИ часа h - эпизод сравнивается с эпизодом.

    Окрестность нужна, потому что у поднятого лота тот же эпизод достигает дна на
    несколько часов раньше или позже: сравнение ровно по одному часу подменило бы
    величину "глубина эпизода" величиной "значение в конкретную секунду".
    """
    lo, hi = h - win_h * 3600, h + win_h * 3600
    v = [tot[i] for i, e in enumerate(epo) if lo <= e <= hi]
    return min(v) if v else 0.0


def episodes_split(symbol, profile, root=ROOT, padded=False):
    """РАЗДЕЛЕНИЕ ДВУХ МЕХАНИЗМОВ, из-за которых масштабирование по лоту врёт.

    Механизм 1 - АРИФМЕТИКА: тот же эпизод растёт не ровно вдвое (округление объёма
    колена). Механизм 2 - НОВОЕ СОБЫТИЕ: при поднятом лоте главным становится эпизод,
    которого при базовом лоте не было вовсе.
    Различить их можно только так: взять худший час КАЖДОЙ руки и посмотреть обе
    кривые в обеих точках.
    """
    from python_bridge.catalog import cardfile
    cat = catalog(symbol, profile, padded)
    cards = {}
    for arm in ("x1", "x2"):
        for ext in (".json.gz", ".json"):
            q = os.path.join(cat, arm + ext)
            if os.path.exists(q):
                cards[arm] = cardfile.read_json(q)
                break
    if len(cards) != 2:
        return None
    e1, t1 = series(cards["x1"])
    e2, t2 = series(cards["x2"])
    if not e1 or not e2:
        return None
    h1 = e1[min(range(len(t1)), key=lambda i: t1[i])]
    h2 = e2[min(range(len(t2)), key=lambda i: t2[i])]
    out = {"symbol": symbol.upper(), "same_hour": abs(h2 - h1) <= 86400,
           "shift_days": abs(h2 - h1) / 86400.0, "episodes": []}
    seen = []
    for h, who in ((h1, "худший у x1"), (h2, "худший у x2")):
        if any(abs(h - x) <= 86400 for x in seen):
            continue
        seen.append(h)
        v1, v2 = worst_near(e1, t1, h), worst_near(e2, t2, h)
        out["episodes"].append({
            "when": h, "x1": v1, "x2": v2,
            "growth": (v2 / v1) if abs(v1) > 1e-9 else None, "who": who})
    return out


def spearman(xs, ys):
    """Ранговая корреляция; связки усредняются рангом."""
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r
    if len(xs) < 3:
        return None
    a, b = rank(xs), rank(ys)
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    num = sum((a[i] - ma) * (b[i] - mb) for i in range(n))
    da = sum((a[i] - ma) ** 2 for i in range(n)) ** 0.5
    db = sum((b[i] - mb) ** 2 for i in range(n)) ** 0.5
    return num / (da * db) if da and db else None


def summary(profile, root=ROOT):
    """Все посчитанные ноги разом: ошибка масштабирования против признака T-319.

    ВОПРОС, РАДИ КОТОРОГО СВОДКА: два замера показали, что у спокойной ноги
    умножение кривой верно, а у висячей занижает пол вдвое. Если это так у всей
    книги, то признак "вторая глубина к первой" отмечает не только обрыв
    выживания, но и ту ногу, у которой ломается сама арифметика T-286.
    """
    import glob as _g
    import t319_floor_quality as q
    rich = q.load_rich(profile=profile)
    signs = {s: q.quality(rich[s])["вторая_к_первой"] for s in rich}
    rows = []
    for path in sorted(_g.glob(os.path.join(root, "docs", "reports",
                                            "T328_lot_x2_%s_*.json" % profile))):
        d = json.load(io.open(path, encoding="utf-8"))
        sym = d.get("symbol", "").upper()
        if sym not in signs:
            continue
        rows.append({"sym": sym, "sign": signs[sym],
                     "floor_pct": d["diff_pct"]["floor"],
                     "income_pct": d["diff_pct"]["income"],
                     "trades_pct": d["diff_pct"]["trades_pct"]})
    rows.sort(key=lambda r: -r["sign"])
    return rows, signs


def render_summary(profile, rows, signs):
    import t319_floor_quality as q
    vals = sorted(signs.values())
    thr = q.quantile(vals, 0.75)
    L = ["T-328 п.6, СВОДКА: ОШИБКА МАСШТАБИРОВАНИЯ ПРОТИВ ПРИЗНАКА, книга %s" % profile,
         "признак - 'вторая глубина к первой' (T-319); порог правила q75 = %.3f" % thr,
         "ошибка пола = насколько НАСТОЯЩИЙ пол при лоте x2 глубже масштабированного",
         "",
         "%-8s %8s %7s %12s %12s %10s" % ("нога", "признак", "запрет",
                                          "ошибка пола", "ошибка дохода", "сделки"),
         "-" * 64]
    for r in rows:
        L.append("%-8s %8.2f %7s %11.1f%% %11.1f%% %9.1f%%" % (
            r["sym"], r["sign"], "да" if r["sign"] > thr else "нет",
            r["floor_pct"], r["income_pct"], r["trades_pct"]))
    L += ["-" * 64]
    if len(rows) >= 3:
        rho = spearman([r["sign"] for r in rows], [r["floor_pct"] for r in rows])
        ban = [r for r in rows if r["sign"] > thr]
        keep = [r for r in rows if r["sign"] <= thr]
        med = lambda v: sorted(v)[len(v) // 2] if v else 0.0
        L += ["РАНГОВАЯ КОРРЕЛЯЦИЯ признака и ошибки пола: %s" % (
                  ("%.2f" % rho) if rho is not None else "не считается"),
              "медиана ошибки пола: у запрещённых %.1f%% (%d ног), у остальных %.1f%% (%d)"
              % (med([r["floor_pct"] for r in ban]), len(ban),
                 med([r["floor_pct"] for r in keep]), len(keep)),
              "ног с ошибкой пола больше 10%%: %d из %d"
              % (sum(1 for r in rows if abs(r["floor_pct"]) > FLOOR_TOL_PCT), len(rows)),
              "",
              "ЧИТАТЬ ТАК: если ошибка сидит у ЗАПРЕЩЁННЫХ, то правило T-328 закрывает",
              "сразу две дыры - обрыв выживания и негодность масштабирования. Если",
              "ошибка размазана по всем, то числа T-286 надо пересуживать целиком, а не",
              "только у висячих ног."]
    return chr(10).join(L) + chr(10)


def self_test():
    # МАСШТАБ УМНОЖАЕТ ВСЁ, КРОМЕ ЧИСЛА СДЕЛОК - именно поэтому оно и показательно
    hours = [(0, -100.0, 40.0), (3600, -50.0, 20.0)]
    cyc = [(1800, 10.0), (7200, 5.0)]
    m1 = measures(hours, cyc, 2.0)
    assert abs(m1["worst_floating"] - (-200.0)) < 1e-9, m1
    assert abs(m1["peak_margin"] - 80.0) < 1e-9, m1
    assert abs(m1["floor"] - (200.0 + 40.0) * 1.25) < 1e-9, m1
    assert abs(m1["income"] - 30.0) < 1e-9, m1
    assert m1["trades"] == 2, m1            # число сделок НЕ множится
    # ИЗМЕРЕННАЯ рука с более глубоким полом даёт ПОЛОЖИТЕЛЬНОЕ расхождение
    hours2 = [(0, -230.0, 82.0), (3600, -100.0, 41.0)]
    m2 = measures(hours2, [(1800, 21.0), (7200, 9.0), (9000, 1.0)])
    d = compare(m1, m2)
    assert d["worst_floating"] > 0 and d["floor"] > 0, d
    assert d["trades_x2"] == 3 and abs(d["trades_pct"] - 50.0) < 1e-9, d
    txt = render("X", "robo", m1, m2, d)
    assert "ПОЛ РАЗОШЁЛСЯ" in txt, txt
    # и наоборот: сошлось - сказано, что сошлось ТОЛЬКО про пол
    m3 = measures([(0, -201.0, 80.2), (3600, -50.0, 20.0)], cyc)
    d3 = compare(m1, m3)
    assert abs(d3["floor"]) <= FLOOR_TOL_PCT, d3
    assert "ПОЛ СОШЁЛСЯ" in render("X", "robo", m1, m3, d3)
    # УДВОЕНИЕ КОНФИГА трогает ТОЛЬКО базовый объём
    cfg = {"lots_base_buy": 0.01, "lots_base_sell": 0.01, "grid_step_base_pips_buy": 47}
    two = dict(cfg)
    for key in ("lots_base_buy", "lots_base_sell"):
        two[key] = round(float(two[key]) * 2.0, 2)
    assert two["lots_base_buy"] == 0.02 and two["lots_base_sell"] == 0.02, two
    assert two["grid_step_base_pips_buy"] == 47, two
    # РАНГОВАЯ КОРРЕЛЯЦИЯ: проверяется на случае, где ответ известен точно
    assert abs(spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1.0) < 1e-9
    assert abs(spearman([1, 2, 3, 4], [40, 30, 20, 10]) + 1.0) < 1e-9
    assert spearman([1, 2], [1, 2]) is None, "на двух точках корреляции нет"
    # связки не роняют счёт
    assert spearman([1, 1, 2], [5, 5, 9]) is not None
    print("самопроверка t328_lot_x2_probe: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="AUDCAD", help="одна нога или список через запятую")
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--padded", action="store_true",
                    help="ПЛАТНЫЙ мир: пад книги в обе руки, отдельный каталог (T-335)")
    ap.add_argument("--summary", action="store_true",
                    help="сводка по всем посчитанным ногам книги")
    ap.add_argument("--episodes", action="store_true",
                    help="разделить два механизма: арифметика против нового события")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.episodes:
        import datetime as _dt
        rows, _signs = summary(a.profile)
        L = ["T-328 п.6: ДВА МЕХАНИЗМА, ИЗ-ЗА КОТОРЫХ МАСШТАБИРОВАНИЕ ПО ЛОТУ ВРЁТ",
             "книга %s; эпизод сравнивается с эпизодом в окне +-48 часов" % a.profile,
             "",
             "%-8s %-12s %11s %11s %7s  %s" % ("нога", "эпизод", "x1", "x2",
                                               "рост", "чей худший час"),
             "-" * 72]
        newev, arith = [], []
        for r in rows:
            d = episodes_split(r["sym"], a.profile, padded=getattr(a, "padded", False))
            if not d:
                continue
            for e in d["episodes"]:
                g = e["growth"]
                L.append("%-8s %-12s %11.0f %11.0f %7s  %s" % (
                    r["sym"],
                    _dt.datetime.utcfromtimestamp(e["when"]).strftime("%Y-%m-%d"),
                    e["x1"], e["x2"], ("%.2f" % g) if g else "-", e["who"]))
                if g and g > 5.0:
                    newev.append((r["sym"], g))
                elif g and e["who"] == "худший у x1":
                    arith.append((r["sym"], g))
            if d["same_hour"]:
                L.append("%-8s %-12s %11s %11s %7s  худший час ОДИН И ТОТ ЖЕ" % (
                    r["sym"], "", "", "", ""))
        gs = sorted(g for _s, g in arith)
        L += ["-" * 72, "",
              "МЕХАНИЗМ 1 - АРИФМЕТИКА: тот же эпизод растёт не ровно вдвое.",
              "  рост по %d ногам: от %.2f до %.2f (ровно 2.00 было бы точным масштабом)"
              % (len(gs), gs[0] if gs else 0, gs[-1] if gs else 0),
              "  это округление объёма колена к 0.01, и оно даёт единицы-десятки процентов.",
              "",
              "МЕХАНИЗМ 2 - НОВОЕ СОБЫТИЕ: главным становится эпизод, которого при",
              "базовом лоте НЕ БЫЛО. Таких ног %d: %s." % (
                  len(newev), ", ".join("%s (x%.0f)" % (s, g) for s, g in newev) or "нет"),
              "  Это не ошибка арифметики: при базовом лоте там просадка в единицы",
              "  единиц счёта, то есть событие неотличимо от тысяч обычных колебаний.",
              "  Никакой признак, посчитанный по кривой БАЗОВОГО лота, его не пометит -",
              "  не потому, что признак плох, а потому, что помечать там нечего."]
        txt = chr(10).join(L) + chr(10)
        print(txt, end="")
        out = a.out or os.path.join(ROOT, "docs", "reports",
                                    "T328_lot_x2_episodes_%s.txt" % a.profile)
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        print("[T-328 п.6] разбор эпизодов:", out)
        return 0
    if a.summary:
        rows, signs = summary(a.profile)
        if not rows:
            print("посчитанных ног нет")
            return 1
        txt = render_summary(a.profile, rows, signs)
        print(txt, end="")
        out = a.out or os.path.join(ROOT, "docs", "reports",
                                    "T328_lot_x2_summary_%s.txt" % a.profile)
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
                newline=chr(10)).write(json.dumps(rows, ensure_ascii=False, indent=1))
        print("[T-328 п.6] сводка:", out)
        return 0
    syms = [x.strip().upper() for x in a.symbol.split(",") if x.strip()]
    if len(syms) > 1:
        # НЕСКОЛЬКО НОГ - ПО ОЧЕРЕДИ, а не в один вызов: dispatch_configs берёт ОДИН
        # символ, и попытка подать список молча посчитала бы всё по первому.
        rc = 0
        for s in syms:
            b = argparse.Namespace(**vars(a))
            b.symbol = s
            sys.argv = [sys.argv[0], "--symbol", s, "--profile", a.profile]
            if a.run:
                sys.argv.append("--run")
            if a.judge:
                sys.argv.append("--judge")
            print("=" * 70, flush=True)
            rc |= _one(b)
        return rc
    return _one(a)


def _one(a):
    cat = catalog(a.symbol, a.profile, getattr(a, 'padded', False))
    if a.run:
        import t215_realmoney as rm
        from python_bridge.fleet_policy import mem_per_worker_exact
        from python_bridge.study import dispatch_configs
        from t215_passport_batch import resolve_date_to
        rm.set_profile(a.profile)
        # КОНЕЦ ОКНА БЕРЁТСЯ ТЕМ ЖЕ РЕШАТЕЛЕМ, ЧТО У T-215: лента у символов кончается
        # в разные дни, и своя дата здесь означала бы другое окно, а не ту же ленту.
        date_to = resolve_date_to(a.symbol.upper(), rm.DATE_TO, ROOT)
        jobs = arms(a.symbol, a.profile, getattr(a, 'padded', False))
        # МАНИФЕСТ ОПЫТА (T-320) ПЕРЕД ПОДАЧЕЙ. Здесь руки заданы КОНФИГАМИ, значит
        # дифф считается полностью: объявленный рычаг - базовый объём обеих сторон, и
        # любое другое расхождение из 239 полей поднимет отказ до того, как ферма
        # потратит четыре года ленты на несравнимые руки.
        from experiment_manifest import check_or_die
        check_or_die(jobs["x1"], jobs["x2"], ["lots_base_*"],
                     mode=os.environ.get("NEVOD_MANIFEST_MODE", "warn"),
                     task="T-328", catalog=cat,
                     legs=[a.symbol.upper()],
                     legs_measure="одна нога, названа ключом --symbol",
                     recipe={"profile": a.profile, "date_from": rm.DATE_FROM,
                             "date_to": date_to, "objective": "пол и доход при лоте x2"})
        mb = mem_per_worker_exact(a.symbol.upper(), rm.DATE_FROM, date_to, 13000.0)
        print("[T-328 п.6] %s %s: окно %s..%s, цена слота %.0f МБ, рук %d"
              % (a.symbol, a.profile, rm.DATE_FROM, date_to, mb, len(jobs)), flush=True)
        res, fail = dispatch_configs(
            STUDY, jobs, a.symbol.upper(), rm.DATE_FROM, date_to,
            rm.flags_for("realmoney"), cat, mem_per_worker_mb=mb,
            remote_max_workers=4, job_timeout=14400, allow_local_fallback=False,
            # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН (T-333, 17.09): allow_local_fallback про случай,
            # когда фермы НЕТ, а домашние слоты он не трогает - пять подач разом взяли
            # по семь каждая и задушили соседний прогон вчетверо.
            local_cap=0)
        # КОНФИГ ВПИСЫВАЕТСЯ В КАРТОЧКУ (T-294, 16.09; здесь добавлено 17.09). Студийная
        # карточка конфига НЕ несёт, и без него судья не скажет ни каким лотом торговала
        # рука, ни в каком МИРЕ ИЗДЕРЖЕК она посчитана: разделить платный и бесплатный
        # прогон можно было бы только по имени каталога, то есть на честное слово.
        import t294_live_passport_run as _T294
        for _nm, _cfg in jobs.items():
            if _nm in (fail or {}):
                continue
            try:
                _T294.stamp_config(cat, _nm, _cfg, a.symbol.upper())
            except Exception as _e:                            # noqa: BLE001
                print("[T-328 п.6] конфиг не вписан в %s (%s)" % (_nm, str(_e)[:80]))
        print("[T-328 п.6] посчитано %d, провалено %d" % (len(res or {}), len(fail or {})))
        for k, v in (fail or {}).items():
            print("   ОТКАЗ %s: %s" % (k, str(v)[:200]))
        if not a.judge:
            return 0
    from python_bridge.catalog import cardfile
    cards = {}
    for arm in ("x1", "x2"):
        p = None
        for ext in (".json.gz", ".json"):
            q = os.path.join(cat, arm + ext)
            if os.path.exists(q):
                p = q
                break
        if p is None:
            print("нет карточки руки %s в %s" % (arm, cat))
            return 1
        cards[arm] = cardfile.read_json(p)
    h1, c1 = curve(cards["x1"])
    h2, c2 = curve(cards["x2"])
    m1 = measures(h1, c1, 2.0)              # МАСШТАБИРОВАННАЯ x1 - то, на чём стоит T-286
    m2 = measures(h2, c2, 1.0)              # ИЗМЕРЕННАЯ x2
    d = compare(m1, m2)
    txt = render(a.symbol, a.profile, m1, m2, d)
    print(txt, end="")
    out = a.out or os.path.join(ROOT, "docs", "reports",
                                "T328_lot_x2_%s_%s.txt" % (a.profile, a.symbol))
    io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
            newline=chr(10)).write(json.dumps(
                {"symbol": a.symbol, "profile": a.profile, "scaled_x1": m1,
                 "measured_x2": m2, "diff_pct": d}, ensure_ascii=False, indent=1))
    print("[T-328 п.6] отчёт:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
