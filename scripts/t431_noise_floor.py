# -*- coding: utf-8 -*-
"""T-431: ШУМОВОЙ ПОЛ ПАРНОГО СРАВНЕНИЯ - НАСКОЛЬКО ДОЛЖНО ОТЛИЧАТЬСЯ, ЧТОБЫ ЗНАЧИТЬ.

ОТКУДА ВОПРОС, И ОН ПОЯВИЛСЯ ИЗ ЧУЖОГО ПРОГОНА. 23.09 в опыте про ворота
волатильности первая же нога дала: AUDCAD с выключенными воротами - доход
7262 -> 7233 (мелочь), а ПОЛ 1005 -> 1492, то есть плюс 48%. При этом
ворота запирают торговлю у AUDCAD меньше десятой доли процента времени.
Вмешательство в сотую долю процента минут двигает пол в полтора раза.

ЧТО ЭТО ЗНАЧИТ. Либо ворота работают чудом, либо пол корзинной сетки
ХАОТИЧЕН: крошечное возмущение меняет, какой тик исполнит колено, дальше
расходится вся траектория, и попадёт ли корзина в сентябрь 2022 открытой -
решает случай. Второе правдоподобнее и уже наполовину измерено: пол
делается ОДНИМ эпизодом (T-417), а не накапливается.

ПОЧЕМУ ЭТО ВАЖНЕЕ ЛЮБОГО ОТДЕЛЬНОГО РЫЧАГА. Весь проект судит рычаги
ПАРНЫМИ таблицами: выиграл / проиграл / пополам по ногам. Но ни разу не
измерено, СКОЛЬКО эта таблица даёт при НУЛЕВОМ рычаге. Если экономически
бессмысленное возмущение даёт разброс пола в десятки процентов, то всякий
вердикт "пол лучше на 20%" ничего не значит, и это надо знать до, а не
после.

КАК МЕРИТСЯ. Рука-двойник отличается от базы надбавкой спреда в 0.0001
пипса - это одна десятитысячная пипса, экономически ноль (при типичном
спреде 0.23 пипса это 0.04% издержки, а на четырёхлетнем счёте меньше
двух центов). Но она ИНОГДА меняет, какой тик пересечёт уровень, и этого
достаточно, чтобы траектория разошлась. Разброс между базой и двойником -
и есть шумовой пол.

ЧЕСТНОСТЬ МЕРЫ. Двойник НЕ ДОЛЖЕН быть лучше или хуже систематически: если
он систематически хуже, значит надбавка всё-таки экономически значима, и
мера завышена. Это проверяется знаком по ногам и печатается.

ЗАПУСК:
    python -X utf8 scripts/t431_noise_floor.py --self-test
    python -X utf8 scripts/t431_noise_floor.py
"""
# netprofit:ok - судит по net_profit_liquidation.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: разброс двойника, не вердикт рычага.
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
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T431_noise_floor.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T431_noise_floor.json")
D_FROM, D_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000.0
OURS = os.path.join(ROOT, "tick_cache")

#: Возмущение в пипсах. Одна десятитысячная пипса: при спреде 0.23 это
#: 0.04% издержки, на четырёхлетнем счёте меньше двух центов. Мельче брать
#: нельзя - float перестанет отличать; крупнее нельзя - возмущение станет
#: экономическим, и мера превратится в измерение самой надбавки.
EPS_PIPS = 0.0001
#: ЧЕСТНЫЙ РЕЖИМ (T-449, 24.09): ОБЕ руки внутри конвейера пада. База
#: берётся не нулём, а costbook.ZERO_ARM_PAD, двойник - вдвое большей
#: надбавкой. Зачем: T-448 измерил, что ноль - особая точка (движок
#: пропускает весь конвейер при точном нуле, tick_core.py:3419), и потому
#: старая пара "ноль против 0.0001" мерила ПЕРЕХОД между мирами
#: исполнения, а не шум. Экономическая разница между 1e-9 и 2e-9 - доли
#: миллиардной цента за четыре года, а конвейер проходят обе руки.
HONEST_BASE_PAD = 1e-9
HONEST_TWIN_PAD = 2e-9


def rel(a, b):
    """Относительное изменение b против a, в процентах. Ноль в базе -
    None, а не бесконечность: делить на него значило бы выдумать число."""
    if not a:
        return None
    return 100.0 * (b - a) / abs(a)


def summarize(rows):
    """Разброс двойника по ногам: медиана модуля и худший случай.

    Берётся МОДУЛЬ: шумовой пол - это "насколько может разойтись", без
    знака. Знак считается отдельно и служит проверкой честности меры.
    """
    import statistics as st
    inc = [abs(r["d_income"]) for r in rows if r.get("d_income") is not None]
    flo = [abs(r["d_floor"]) for r in rows if r.get("d_floor") is not None]
    if not inc or not flo:
        return None
    signs = [1 for r in rows if (r.get("d_income") or 0) > 0]
    return {"n": len(rows),
            "income_med": st.median(inc), "income_max": max(inc),
            "floor_med": st.median(flo), "floor_max": max(flo),
            "income_up": len(signs)}


def _selftest() -> int:
    # 1. ОТНОСИТЕЛЬНОЕ ИЗМЕНЕНИЕ СЧИТАЕТСЯ ОТ МОДУЛЯ БАЗЫ: у ноги с
    #    отрицательным доходом рост не должен выглядеть падением.
    assert abs(rel(100.0, 110.0) - 10.0) < 1e-9
    assert abs(rel(-100.0, -90.0) - 10.0) < 1e-9
    assert rel(0.0, 5.0) is None

    # 2. ШУМОВОЙ ПОЛ - ЭТО МОДУЛЬ. Две ноги, разошедшиеся на +30 и -30,
    #    дают пол 30, а не ноль; усреднение со знаком спрятало бы разброс.
    rows = [{"d_income": 30.0, "d_floor": 5.0},
            {"d_income": -30.0, "d_floor": -45.0}]
    s = summarize(rows)
    assert abs(s["income_med"] - 30.0) < 1e-9, s
    assert abs(s["floor_max"] - 45.0) < 1e-9, s

    # 3. ЗНАК СЧИТАЕТСЯ ОТДЕЛЬНО - это проверка честности: двойник не
    #    должен быть систематически хуже, иначе возмущение экономическое.
    assert s["income_up"] == 1, s

    # 4. ВОЗМУЩЕНИЕ ИМЕННО НИЧТОЖНОЕ. Подмена на 0.01 превратила бы опыт в
    #    измерение цены спреда, а не шума.
    assert EPS_PIPS == 0.0001
    # ЧЕСТНЫЙ РЕЖИМ: обе надбавки ПОЛОЖИТЕЛЬНЫ, иначе рука не зайдёт в
    # конвейер и мера снова померит переход вместо шума (T-448/T-449).
    assert HONEST_BASE_PAD > 0 and HONEST_TWIN_PAD > 0
    assert HONEST_TWIN_PAD != HONEST_BASE_PAD
    # ...и обе экономически ничтожны: вместе меньше миллионной пипса.
    assert HONEST_TWIN_PAD < 1e-6

    # 5. ПУСТОЕ НЕ РОНЯЕТ И НЕ ВЫДУМЫВАЕТ.
    assert summarize([]) is None
    assert summarize([{"d_income": None, "d_floor": None}]) is None

    print("t431_noise_floor: 5 самопроверок пройдено")
    return 0


def one(ch, pad):
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog",
                                               ch["catalog"])),
                       ch["run_id"], ch["symbol"], DEPOSIT, "none",
                       date_from=D_FROM, date_to=D_TO, save=False,
                       require_cache=True, cache_dir=OURS,
                       config_patch={"spread_pad_pips": pad} if pad else None)
    return {"income": float(m.get("net_profit_liquidation") or 0.0),
            "floor": abs(m.get("equity_max_drawdown") or 0.0),
            "trades": m.get("trades"), "cycles": m.get("cycles")}


#: Включается в main при --honest. Отчёт ОБЯЗАН называть своё настоящее
#: возмущение: шапка, врущая о том, чем двигали, - это тот самый класс, за
#: который проект платил 12.09 трижды за день.
HONEST = [False]


def render(st):
    import provenance
    rows = []
    for sym in sorted(st):
        r = st[sym]
        if "twin" not in r or "base" not in r:
            continue
        b, t = r["base"], r["twin"]
        rows.append({"symbol": sym,
                     "d_income": rel(b["income"], t["income"]),
                     "d_floor": rel(b["floor"], t["floor"]),
                     "d_trades": (t["trades"] or 0) - (b["trades"] or 0),
                     "base": b, "twin": t})
    L = ["T-431: ШУМОВОЙ ПОЛ - ЧТО ДАЁТ ПАРНАЯ ТАБЛИЦА ПРИ НУЛЕВОМ РЫЧАГЕ"]
    if HONEST[0]:
        L.append(provenance.stamp(
            profile="LAB_MANUAL полный рецепт; ЧЕСТНЫЙ РЕЖИМ T-449: ОБЕ "
                    "руки внутри конвейера пада, база %g пипса, двойник %g"
                    % (HONEST_BASE_PAD, HONEST_TWIN_PAD),
            units={"ног": len(rows), "пад базы, пипсов": HONEST_BASE_PAD,
                   "пад двойника, пипсов": HONEST_TWIN_PAD,
                   "депозит": int(DEPOSIT)},
            window="%s..%s" % (D_FROM, D_TO),
            source="чемпионы T215; ОБЕ руки посчитаны заново"))
        L.append("")
        L.append("ПОЧЕМУ ОБЕ РУКИ С ПАДОМ. T-448 измерил, что пад РОВНО НОЛЬ -")
        L.append("особая точка: движок пропускает весь конвейер надбавки при")
        L.append("нуле, и пара «ноль против надбавки» меряет ПЕРЕХОД между")
        L.append("мирами исполнения, а не шум. Здесь обе руки внутри")
        L.append("конвейера, а разница между ними - доли миллиардной цента.")
    else:
        L.append(provenance.stamp(
            profile="LAB_MANUAL полный рецепт; двойник отличается надбавкой "
                    "спреда 0.0001 пипса",
            units={"ног": len(rows), "возмущение, пипсов": EPS_PIPS,
                   "депозит": int(DEPOSIT)},
            window="%s..%s" % (D_FROM, D_TO),
            source="чемпионы T215; база - рука off из T415_breadth.json"))
        L.append("")
        L.append("ВНИМАНИЕ (T-448, 24.09): база здесь стоит на паде РОВНО")
        L.append("НОЛЬ, а это особая точка движка. Значит таблица ниже меряет")
        L.append("ПЕРЕХОД между мирами исполнения, а не только шум. Честный")
        L.append("замер - тот же прибор с --honest (T-449).")
    L.append("")
    L.append("%-8s %10s %10s %9s %9s %8s %8s"
             % ("символ", "доход баз", "доход дв", "дельта,%", "пол,%",
                "сдел баз", "сдел дв"))
    for r in sorted(rows, key=lambda z: -abs(z["d_floor"] or 0)):
        L.append("%-8s %10.0f %10.0f %9.2f %9.2f %8s %8s"
                 % (r["symbol"], r["base"]["income"], r["twin"]["income"],
                    r["d_income"] if r["d_income"] is not None else float("nan"),
                    r["d_floor"] if r["d_floor"] is not None else float("nan"),
                    r["base"]["trades"], r["twin"]["trades"]))
    s = summarize(rows)
    if s:
        L.append("")
        L.append("ШУМОВОЙ ПОЛ ПО ДОХОДУ: медиана модуля %.2f%%, худший случай "
                 "%.2f%%" % (s["income_med"], s["income_max"]))
        L.append("ШУМОВОЙ ПОЛ ПО ПОЛУ:    медиана модуля %.2f%%, худший случай "
                 "%.2f%%" % (s["floor_med"], s["floor_max"]))
        L.append("ЧЕСТНОСТЬ МЕРЫ: двойник ВЫШЕ базы по доходу у %d ног из %d."
                 % (s["income_up"], s["n"]))
        L.append("Около половины - значит возмущение действительно")
        L.append("экономически нулевое. Систематический перекос означал бы,")
        L.append("что надбавка всё-таки платится, и мера завышена.")
    L.append("")
    L.append("ЧИТАТЬ ТАК: всякая разница в парной таблице МЕНЬШЕ этого пола -")
    L.append("не результат рычага, а перебор траекторий. Это не оговорка к")
    L.append("отдельному опыту, а единица измерения для всех сразу.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--honest", action="store_true",
                    help="T-449: ОБЕ руки внутри конвейера пада - "
                         "база 1e-9, двойник 2e-9, отдельный файл")
    ap.add_argument("--limit", type=int, default=0,
                    help="сколько ног считать (0 - все)")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    from t414_cliff_map import champions
    # ФАЙЛ ЧЕСТНОГО РЕЖИМА ВЫБИРАЕТСЯ ДО ЗАГРУЗКИ СОСТОЯНИЯ, иначе он
    # прочитает СТАРЫЕ руки (база на паде ноль) и молча выдаст их за
    # честные - ровно та подмена, ради которой режим и заведён.
    if a.honest:
        HONEST[0] = True
        globals()["OUT_JSON"] = OUT_JSON + ".honest"
        globals()["OUT_TXT"] = OUT_TXT + ".honest"
    with open(BASE, encoding="utf-8") as f:
        base = json.load(f)
    st = {}
    if os.path.exists(OUT_JSON):
        with open(OUT_JSON, encoding="utf-8") as f:
            st = json.load(f)
    if a.render:
        print(render(st))
        return 0

    chs = champions()
    if a.limit:
        chs = chs[:a.limit]
    eps = HONEST_TWIN_PAD if a.honest else EPS_PIPS
    if a.honest:
        print("[шум] ЧЕСТНЫЙ РЕЖИМ (T-449): база пад %g, двойник пад %g - "
              "ОБЕ руки внутри конвейера" % (HONEST_BASE_PAD, HONEST_TWIN_PAD),
              flush=True)
    print("[шум] ног в работе: %d, возмущение %g пипса" % (len(chs), eps),
          flush=True)
    for i, ch in enumerate(chs, 1):
        sym = ch["symbol"]
        b = (base.get(sym) or {}).get("off")
        if not b or "error" in b:
            print("[шум] %-8s базы нет, пропуск" % sym, flush=True)
            continue
        st.setdefault(sym, {})
        if a.honest:
            # БАЗУ ТОЖЕ СЧИТАЕМ ЗАНОВО: та, что лежит в T415_breadth,
            # снята на паде НОЛЬ и для честной пары не годится.
            if "base" not in st[sym] or st[sym].get("base_pad") is None:
                try:
                    st[sym]["base"] = one(ch, HONEST_BASE_PAD)
                    st[sym]["base_pad"] = HONEST_BASE_PAD
                except Exception as e:                       # noqa: BLE001
                    print("[шум] %-8s БАЗА ОТКАЗ %r" % (sym, e), flush=True)
                    continue
            b = st[sym]["base"]
        else:
            st[sym]["base"] = b
        if "twin" in st[sym]:
            continue
        t0 = time.time()
        try:
            st[sym]["twin"] = one(ch, eps)
        except Exception as e:                               # noqa: BLE001
            print("[шум] %-8s ОТКАЗ %r" % (sym, e), flush=True)
        else:
            t = st[sym]["twin"]
            print("[шум] %2d/%d %-8s доход %8.0f -> %8.0f (%+.2f%%), пол "
                  "%8.0f -> %8.0f (%+.2f%%) (%.0f с)"
                  % (i, len(chs), sym, b["income"], t["income"],
                     rel(b["income"], t["income"]) or 0.0,
                     b["floor"], t["floor"], rel(b["floor"], t["floor"]) or 0.0,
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
