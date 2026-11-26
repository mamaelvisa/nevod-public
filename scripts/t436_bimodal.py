# -*- coding: utf-8 -*-
"""T-436: У ХАОТИЧНОЙ НОГИ ДВА БУДУЩИХ ИЛИ ОБЛАКО?

ОТКУДА ВОПРОС. T-431 нашёл две ноги из двадцати, где четырёхлетний итог
решает не конфигурация, а ветка траектории: AUDCHF 7147 -> 2403 при поле
5829 -> 25031, NZDJPY 17440 -> -4203 при поле 6165 -> 16279 - от
возмущения ценой в две копейки за четыре года.

НАБЛЮДЕНИЕ, ПРЕВРАЩАЮЩЕЕ ЭТО В ТЕОРИЮ. Двойник AUDCHF пришёл в 2403 при
поле 25031. А ДРОССЕЛЬ ПО ВРЕМЕНИ - совершенно другое вмешательство,
меняющее правила открытия колен, - привёл ту же ногу в 2133 при поле
25059. Два несвязанных возмущения попали почти в одну точку. То же у
NZDJPY: ворота спреда дали -3625 при поле 15621, двойник -4203 при 16279.
Это не похоже на континуум исходов. Это похоже на ДВА АТТРАКТОРА.

ЦЕНА ВОПРОСА. Если исходов два, ветка задаётся конкретным событием в
конкретный час, и её в принципе можно РАЗЛИЧИТЬ задолго до конца окна.
Если облако - различать нечего, и такие ноги надо просто не брать.

КОНТРОЛЬНАЯ НОГА ОБЯЗАТЕЛЬНА. Без неё двугорбость неотличима от свойства
самого прибора: может, десять возмущений всегда дают два сгустка. Контроль
- EURUSD, у которого шум 0.21% по доходу и 0.01% по полу.

ВОЗМУЩЕНИЯ ЭКОНОМИЧЕСКИ НИЧТОЖНЫ И ВСЕ РАЗНЫЕ. Надбавка спреда от 0.00005
до 0.0005 пипса: наибольшая из них при типичном спреде 0.23 пипса
составляет 0.2% издержки, а на четырёхлетнем счёте меньше десяти центов.
Разные - нарочно: десять раз одно и то же возмущение дало бы десять
одинаковых чисел, движок детерминирован.

ЗАПУСК:
    python -X utf8 scripts/t436_bimodal.py --self-test
    python -X utf8 scripts/t436_bimodal.py
"""
# netprofit:ok - судит по net_profit_liquidation.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: разброс двойников, не вердикт рычага.
# rank:ok - ранжирования нет.
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

BASE = os.path.join(ROOT, "docs", "reports", "T415_breadth.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T436_bimodal.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T436_bimodal.json")
D_FROM, D_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000.0
OURS = os.path.join(ROOT, "tick_cache")

#: Две ноги, признанные хаотичными в T-431, и КОНТРОЛЬ. Список закрыт
#: нарочно: это проверка формы распределения у названных ног, а не поиск
#: новых хаотичных - поиск был бы отбором.
LEGS = ("AUDCHF", "NZDJPY", "EURUSD")
#: Десять РАЗНЫХ ничтожных возмущений. Одинаковые дали бы десять
#: одинаковых чисел: движок детерминирован.
EPS = (0.00005, 0.0001, 0.00015, 0.0002, 0.00025,
       0.0003, 0.00035, 0.0004, 0.00045, 0.0005)


def gap_split(values):
    """Наибольший разрыв в упорядоченном ряду и разброс внутри половин.

    Мера нарочно простая и без подгонки: сортируем, ищем самый большой
    шаг между соседями, и сравниваем его с ТИПИЧНЫМ шагом внутри левой и
    правой половин. Отношение много больше единицы - два сгустка;
    отношение около единицы - облако.

    Возвращает (разрыв, типичный шаг, отношение, индекс разрыва).
    """
    import statistics as st
    v = sorted(float(x) for x in values)
    if len(v) < 4:
        return None
    steps = [v[i + 1] - v[i] for i in range(len(v) - 1)]
    g = max(steps)
    k = steps.index(g)
    rest = steps[:k] + steps[k + 1:]
    typ = st.median(rest) if rest else 0.0
    ratio = (g / typ) if typ > 0 else float("inf")
    return {"gap": g, "typical": typ, "ratio": ratio, "at": k + 1,
            "left": v[:k + 1], "right": v[k + 1:]}


def base_distance(values, base):
    """Насколько БАЗА далека от места, куда сходятся двойники.

    ЗАЧЕМ ЭТА МЕРА ПОЯВИЛАСЬ 24.09. Задача спрашивала, два ли сгустка У
    ДВОЙНИКОВ. Прогон ответил иначе: у AUDCHF девять двойников легли в
    полосу шириной 11 долларов (2392..2403), а база стоит на 7147 - то
    есть вопрос не в форме облака двойников, а в том, что БАЗА НЕ ТАМ.
    Мера прямая: расстояние от базы до медианы двойников, выраженное в
    ШИРИНАХ их собственного разброса. Сто ширин - это не шум, это другая
    точка.

    Возвращает (расстояние в деньгах, ширина полосы двойников, отношение).
    Отношение None, если двойники совпали ровно - делить не на что, и
    молчаливая бесконечность тут хуже пустоты.
    """
    import statistics as st
    v = sorted(float(x) for x in values or [])
    if len(v) < 2 or base is None:
        return None
    width = v[-1] - v[0]
    dist = abs(float(base) - st.median(v))
    return {"dist": dist, "width": width,
            "ratio": (dist / width) if width > 0 else None,
            "median": st.median(v)}


def _selftest() -> int:
    # 1. ОБЛАКО ДАЁТ ОТНОШЕНИЕ ОКОЛО ЕДИНИЦЫ. Равномерный ряд - это
    #    буквально отсутствие структуры, и прибор обязан это сказать.
    flat = [10.0 + i for i in range(10)]
    r = gap_split(flat)
    assert abs(r["ratio"] - 1.0) < 1e-9, r

    # 2. ДВА СГУСТКА ДАЮТ БОЛЬШОЕ ОТНОШЕНИЕ, и разрыв находится ТАМ, где
    #    он есть, а не где удобно.
    two = [10.0, 10.1, 10.2, 10.3, 90.0, 90.1, 90.2, 90.3]
    r2 = gap_split(two)
    assert r2["ratio"] > 100, r2
    assert r2["at"] == 4, r2
    assert len(r2["left"]) == 4 and len(r2["right"]) == 4, r2

    # 3. ПОРЯДОК ВХОДА НЕ ВАЖЕН: прибор сортирует сам.
    import random
    sh = list(two)
    random.Random(7).shuffle(sh)
    assert gap_split(sh)["at"] == 4

    # 4. ОДИНАКОВЫЕ ЗНАЧЕНИЯ НЕ ДЕЛЯТ НА НОЛЬ, а дают бесконечность
    #    честно: разрыва нет, типичный шаг ноль.
    same = gap_split([5.0] * 6)
    assert same["gap"] == 0.0, same

    # 4b. РАССТОЯНИЕ БАЗЫ ОТ ПОЛОСЫ ДВОЙНИКОВ - ЭТО И ЕСТЬ ГЛАВНЫЙ ВОПРОС
    #     после прогона 24.09. Числа настоящие, с AUDCHF.
    bd = base_distance([2392, 2392, 2392, 2403, 2403, 2403], 7147.13)
    assert bd["width"] == 11.0, bd
    assert abs(bd["dist"] - 4749.63) < 0.01, bd
    assert bd["ratio"] > 400, bd
    #     совпавшие до одного числа двойники не делятся на ноль.
    same2 = base_distance([5.0, 5.0, 5.0], 9.0)
    assert same2["width"] == 0.0 and same2["ratio"] is None, same2
    #     и без базы меры нет.
    assert base_distance([1.0, 2.0], None) is None

    # 5. КОРОТКИЙ РЯД НЕ СУДИТСЯ: на трёх точках любая пара выглядит
    #    сгустком.
    assert gap_split([1.0, 2.0, 9.0]) is None
    assert gap_split([]) is None

    print("t436_bimodal: 6 самопроверок пройдено")
    return 0


def one(ch, pad):
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog",
                                               ch["catalog"])),
                       ch["run_id"], ch["symbol"], DEPOSIT, "none",
                       date_from=D_FROM, date_to=D_TO, save=False,
                       require_cache=True, cache_dir=OURS,
                       config_patch={"spread_pad_pips": pad})
    return {"income": float(m.get("net_profit_liquidation") or 0.0),
            "floor": abs(m.get("equity_max_drawdown") or 0.0),
            "trades": m.get("trades")}


def render(st):
    import costbook
    import provenance
    import statistics as sst
    L = ["T-436: У ХАОТИЧНОЙ НОГИ ДВА БУДУЩИХ ИЛИ ОБЛАКО"]
    L.append(provenance.stamp(
        profile="LAB_MANUAL полный рецепт; десять РАЗНЫХ ничтожных надбавок "
                "спреда от 0.00005 до 0.0005 пипса",
        units={"ног": len(st), "двойников на ногу": len(EPS),
               "депозит": int(DEPOSIT)},
        window="%s..%s" % (D_FROM, D_TO),
        source="чемпионы T215; база - рука off из T415_breadth.json"))
    # КНИГА ИЗДЕРЖЕК НАЗЫВАЕТСЯ ЯВНО: без строки таблица денег читается как
    # платная, а в корпусе есть и бесплатные прогоны.
    try:
        from t414_cliff_map import champions
        from python_bridge.catalog import cardfile
        cards = []
        for c in champions():
            if c["symbol"] not in LEGS:
                continue
            cat = os.path.join(ROOT, "run_catalog", c["catalog"])
            hit = [x for x in cardfile.card_paths(cat)
                   if c["run_id"][:8] in x]
            if hit:
                cards.append(cardfile.read_json(hit[0]))
        L.append(costbook.header_line(cards))
    except Exception as e:                                   # noqa: BLE001
        L.append("КНИГА ИЗДЕРЖЕК НЕ НАЗВАНА: карточки не прочитались (%r)"
                 % e)
    L.append("")
    L.append("ОТНОШЕНИЕ = наибольший разрыв в ряду, делённый на типичный шаг")
    L.append("между соседями. Около единицы - облако; много больше - два")
    L.append("сгустка. EURUSD здесь КОНТРОЛЬ: без него двугорбость нельзя")
    L.append("отличить от свойства самого прибора.")
    L.append("")
    L.append("%-8s %6s %11s %11s %11s %9s %9s"
             % ("символ", "n", "мин доход", "макс доход", "база", "разрыв",
                "отношение"))
    for sym in LEGS:
        r = st.get(sym) or {}
        vals = [v["income"] for v in (r.get("runs") or []) if "income" in v]
        if len(vals) < 4:
            continue
        g = gap_split(vals)
        # ДВОЙНИКИ ПОВТОРЯЮТСЯ ТОЧНО, и тогда типичный шаг равен нулю, а
        # отношение - бесконечности. Печатать "inf" значит пугать там, где
        # надо сказать словами: возмущения дают ОДНО И ТО ЖЕ число.
        rat = ("повтор" if g["typical"] <= 0 else "%.1f" % g["ratio"])
        L.append("%-8s %6d %11.0f %11.0f %11.0f %9.0f %9s"
                 % (sym, len(vals), min(vals), max(vals),
                    (r.get("base") or {}).get("income", float("nan")),
                    g["gap"], rat))
    L.append("")
    for sym in LEGS:
        r = st.get(sym) or {}
        vals = sorted(v["income"] for v in (r.get("runs") or []) if "income" in v)
        if len(vals) < 4:
            continue
        g = gap_split(vals)
        L.append("%s: ряд доходов %s" % (sym, ", ".join("%.0f" % v for v in vals)))
        L.append("   слева %d значений (медиана %.0f), справа %d (медиана %.0f)"
                 % (len(g["left"]), sst.median(g["left"]),
                    len(g["right"]), sst.median(g["right"])))
    L.append("")
    L.append("ГДЕ СТОИТ БАЗА ОТНОСИТЕЛЬНО ПОЛОСЫ ДВОЙНИКОВ. Задача спрашивала")
    L.append("про форму облака двойников; прогон сдвинул вопрос. Расстояние")
    L.append("от базы до медианы двойников меряется в ШИРИНАХ их собственного")
    L.append("разброса: сто ширин - это не шум, это другая точка.")
    L.append("%-8s %11s %11s %11s %11s" % ("символ", "база", "медиана",
                                           "ширина", "в ширинах"))
    for sym in LEGS:
        r = st.get(sym) or {}
        vals = [v["income"] for v in (r.get("runs") or []) if "income" in v]
        b = (r.get("base") or {}).get("income")
        bd = base_distance(vals, b)
        if not bd:
            continue
        L.append("%-8s %11.0f %11.0f %11.1f %11s"
                 % (sym, b, bd["median"], bd["width"],
                    ("%.0f" % bd["ratio"]) if bd["ratio"] is not None
                    else "двойники совпали"))
    L.append("")
    L.append("ЧИТАТЬ ТАК: если у хаотичных ног отношение велико, а у контроля")
    L.append("нет - у ноги ДВА будущих, и ветка задаётся конкретным событием.")
    L.append("Тогда её в принципе можно различить до конца окна. Если")
    L.append("отношение велико и у контроля - мера говорит о приборе, а не о")
    L.append("ногах, и вывод делать нельзя.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--render", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    from t414_cliff_map import champions
    with open(BASE, encoding="utf-8") as f:
        base = json.load(f)
    st = {}
    if os.path.exists(OUT_JSON):
        with open(OUT_JSON, encoding="utf-8") as f:
            st = json.load(f)
    if a.render:
        print(render(st))
        return 0

    chs = {c["symbol"]: c for c in champions()}
    for sym in LEGS:
        ch = chs.get(sym)
        if not ch:
            print("[бимодальность] %s: чемпиона нет, пропуск" % sym, flush=True)
            continue
        st.setdefault(sym, {})["base"] = (base.get(sym) or {}).get("off")
        st[sym].setdefault("runs", [])
        done = {r.get("eps") for r in st[sym]["runs"]}
        for eps in EPS:
            if eps in done:
                continue
            t0 = time.time()
            try:
                r = one(ch, eps)
            except Exception as e:                           # noqa: BLE001
                print("[бимодальность] %-8s eps %g ОТКАЗ %r"
                      % (sym, eps, e), flush=True)
                continue
            r["eps"] = eps
            st[sym]["runs"].append(r)
            print("[бимодальность] %-8s eps %-8g доход %9.0f, пол %9.0f "
                  "(%.0f с)" % (sym, eps, r["income"], r["floor"],
                                time.time() - t0), flush=True)
            with open(OUT_JSON, "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False, indent=1)

    text = render(st)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    print()
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
