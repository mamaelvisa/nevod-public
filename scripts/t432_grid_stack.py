# -*- coding: utf-8 -*-
"""T-432: СТОПКА МЕЛКИХ СЕТОК НА ОДНОМ СЧЁТЕ ПРОТИВ ОДНОЙ ГЛУБОКОЙ.

ВОПРОС ОПЕРАТОРА 23.09. Делать малоколенные сетки малым лотом; при зависании
оставлять висеть и открывать ЕЩЁ ОДНУ, и так до 3-4 штук.

ЧТО УЖЕ ИЗМЕРЕНО И ПОЧЕМУ ЭТО НЕ ПОВТОР T-211. Мелкая сетка сама по себе
измерена и проиграла всухую: 144 капнутые руки, положительных НОЛЬ, парный
счёт 0 побед и 36 поражений из 36 на каждом из четырёх символов. Но механизм
провала назван прибором прямо: "кап не умеет разрешать тренд" - первая же
экскурсия виснет на весь срок и БЛОКИРУЕТ сторону (терминальная корзина
открыта 1350-1497 дней при окне около 1500, сделок 47-127 против 444-905).
То есть T-211 мерил сетку, которая после капа СТОИТ и держит сторону занятой.
Предложение оператора отличается ровно одним: сторона ОСВОБОЖДАЕТСЯ под новую
сетку, у которой СВОЙ безубыток рядом с текущей ценой. Такого замера нет.

ЧЕСТНОЕ НАЗВАНИЕ ТОГО, ЧТО ЗДЕСЬ СЧИТАЕТСЯ. Правило "открыть новую, когда
старая зависла" условное, и вместо него берётся ПРОКСИ: N независимых мелких
сеток РАЗНОЙ геометрии работают одновременно на одном счёте. Структурное
свойство то же самое - зависшая сетка не мешает остальным торговать, - а
условной логики строить не нужно. Разница с предложением названа, а не
спрятана: у стопки все сетки работают с начала окна, а не по мере зависаний.

ЭТО НЕ ПЕРЕДЕЛКА ЯДРА. run_portfolio нигде не индексирует ноги по символу:
PortfolioLeg.symbol - ЯРЛЫК, встречается только в текстах исключений
(portfolio.py:231-249), а состояние держится по списку и по id(движка)
(portfolio.py:252-260, 617-620). Две ноги одного символа уже гоняет
существующий тест tests/test_start_time.py:163-184. Вход собирается ТРЕМЯ
отдельными вызовами build_legs_from_configs (ключ там сверяется с cfg.symbol,
basket_builder.py:195-203) и переименованием ярлыка.

СМЕЩЕНИЕ МОДЕЛИ, КОТОРОЕ НАДО НАЗВАТЬ ДО ПРОГОНА. Правило хеджированной
маржи MT5 считается ПО СИМВОЛУ (hedged_margin.py:36-52), а run_portfolio
применяет его ПО НОГЕ и складывает. Пока ноги висят в одну сторону, суммы
совпадают точно; как только две сетки стопки висят в РАЗНЫЕ стороны, движок
берёт с них до 4x маржи против настоящего брокера. Направление смещения одно:
маржа завышена -> уровень занижен -> ворота свободной маржи режут ордера
раньше и ликвидация приходит раньше. ПОЭТОМУ СУДИМ ПО ПЛАВАЮЩЕЙ, а не по
капитальной формуле: в ней член маржи весит половину, и вывод "пол стопки
ближе к сумме" был бы частично гарантирован моделью, а не рынком.

ЗАПУСК:
    python -X utf8 scripts/t432_grid_stack.py --self-test
    python -X utf8 scripts/t432_grid_stack.py --mini
    python -X utf8 scripts/t432_grid_stack.py
"""
# netprofit:ok - на общем счёте отдельного дохода ноги нет, судим по сумме
#                реализованного и по плавающей, а не по net_profit.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: две руки на одном символе, парность в тексте.
# rank:ok - ранжирования нет: геометрии не отбираются, они заданы.
import argparse
import glob
import gzip
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T432_grid_stack.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T432_grid_stack.json")
SYMBOL = "EURUSD"
#: Окно НАРОЧНО содержит 2024-08-05 - худший эпизод корпуса. Конституция:
#: капитал калибруется только на окне, КОТОРОЕ СОДЕРЖИТ кризис.
D_FROM, D_TO = "2024-05-01", "2024-11-01"
DEPOSIT = 90000.0
STOP_OUT = 50.0

#: Кап колен взят у T-211 (там перебирались 2, 3, 4) - середина. Шаги
#: разведены, чтобы три сетки не совпали в одну: совпавшие геометрии дали бы
#: три одинаковые траектории и ответили бы на другой вопрос.
CAP_KNEES = 3
STEP_MULTS = (1.0, 1.5, 2.0)


#: Имя поля шага в конфигах корпуса. ПРОВЕРЕНО ПО КАРТОЧКЕ ЧЕМПИОНА, а не
#: по памяти: у EURUSD 6942bdb4 это grid_step_base_pips_buy = 47 и
#: grid_step_base_pips_sell = 46, тогда как поля grid_step_base_buy нет
#: вовсе. Первая редакция умножала несуществующее поле, заплатка молча не
#: доезжала, и все три ноги стопки давали одинаковые -55.28 при 6 корзинах.
#: Поймал мини-прогон, а не чтение.
STEP_FIELDS = ("grid_step_base_pips_%s", "grid_step_base_%s")


def shallow(cfg: dict, cap: int, step_mult: float) -> dict:
    """Мелкая сетка из чемпионского конфига: кап колен и множитель шага.

    Меняются РОВНО два семейства полей. Всё остальное - тормоза, тейк,
    лестница лотов - остаётся чемпионским, иначе сравнение перестанет быть
    сравнением с чемпионом и станет сравнением с другим ботом.

    ОТКАЗЫВАЕТ, ЕСЛИ ШАГ НЕ НАШЁЛСЯ. Молчаливый ноль здесь стоит целого
    опыта: три одинаковые ноги выглядят как стопка и отвечают на другой
    вопрос. Поэтому при step_mult, отличном от единицы, отсутствие поля
    шага - ошибка, а не пустая правка.

    ЛОТ НЕ ТРОГАЕМ НАРОЧНО. Соблазн уменьшить лот втрое, чтобы стопка из
    трёх несла ту же экспозицию, велик - но лот измерен как тождественно
    нейтральная ручка (доход x1.990 и пол x2.025 при лоте x2), и деление
    лота просто поделило бы обе половины ответа. Экспозиция стопки выше
    втрое, и это НАЗВАНО, а не замаскировано.
    """
    out = dict(cfg)
    touched = []
    for side in ("buy", "sell"):
        out["max_open_orders_base_%s" % side] = int(cap)
        for tmpl in STEP_FIELDS:
            k = tmpl % side
            if out.get(k):
                out[k] = round(float(out[k]) * step_mult, 6)
                touched.append(k)
                break
    if abs(step_mult - 1.0) > 1e-12 and not touched:
        raise ValueError(
            "поля шага в конфиге нет - множитель %.3f молча не доехал бы, "
            "а три одинаковые ноги это не стопка (искали %s)"
            % (step_mult, ", ".join(t % "buy" for t in STEP_FIELDS)))
    # ДВИЖОК ТРЕБУЕТ mult_start <= max_open_orders (это же ограничение
    # назвал T-211): иначе лестница лотов стартует за капом и конфиг
    # отвергается.
    for side in ("buy", "sell"):
        m = "mult_start_base_%s" % side
        if out.get(m) and int(out[m]) > cap:
            out[m] = int(cap)
    return out


def labels(n: int, symbol: str = SYMBOL) -> list:
    """Ярлыки ног стопки. РАЗНЫЕ НАРОЧНО: сводки проекта складывают ноги
    zip-ом по именам (t278_joint_shock.py:114, :290, :326), и три ноги под
    одним именем дали бы ОДНУ строку - две трети результата исчезли бы без
    ошибки. Молчаливое слияние хуже падения."""
    return ["%s#%d" % (symbol, i + 1) for i in range(n)]


def digest(results, legs) -> dict:
    """Сводка руки: деньги по корзинам, число корзин, худший уровень маржи.

    Деньги считаются по КОРЗИНЕ целиком: на общем счёте отдельного дохода
    ноги нет, потому что ворота маржи одной ноги зависели от просадки
    другой (та же оговорка, что в T-278).
    """
    per, total, cyc = [], 0.0, 0
    stopped = False
    for lg, (short_cycles, long_cycles) in zip(legs, results):
        pl = 0.0
        for side in (short_cycles, long_cycles):
            for c in side:
                pl += float(getattr(c, "profit", 0.0) or 0.0)
                if str(getattr(c, "close_reason", "") or "") == "stop_out":
                    stopped = True
        n = len(short_cycles) + len(long_cycles)
        per.append({"label": getattr(lg, "symbol", "?"), "profit": round(pl, 2),
                    "cycles": n, "cycles_sell": len(short_cycles),
                    "cycles_buy": len(long_cycles)})
        total += pl
        cyc += n
    mm = []
    for lg in legs:
        for eng in (getattr(lg, "short_engine", None),
                    getattr(lg, "long_engine", None)):
            v = getattr(eng, "min_margin_level_percent", None)
            if v is not None:
                mm.append(float(v))
    return {"profit": round(total, 2), "cycles": cyc, "legs": per,
            "stopped_out": stopped,
            "min_margin_level_percent": round(min(mm), 1) if mm else None}


def _selftest() -> int:
    # 1. КАП СТАВИТСЯ НА ОБЕ СТОРОНЫ, а шаг умножается. Односторонняя правка
    #    дала бы мелкую сетку на buy и глубокую на sell - другой опыт.
    cfg = {"grid_step_base_pips_buy": 10.0, "grid_step_base_pips_sell": 12.0,
           "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15,
           "take_proffit_base_buy": 3.0}
    got = shallow(cfg, 3, 1.5)
    assert got["max_open_orders_base_buy"] == 3, got
    assert got["max_open_orders_base_sell"] == 3, got
    assert abs(got["grid_step_base_pips_buy"] - 15.0) < 1e-9, got
    assert abs(got["grid_step_base_pips_sell"] - 18.0) < 1e-9, got

    # 2. ВСЁ ОСТАЛЬНОЕ ОСТАЁТСЯ ЧЕМПИОНСКИМ, иначе сравнение с чемпионом
    #    перестаёт быть сравнением с чемпионом.
    assert got["take_proffit_base_buy"] == 3.0, got
    assert set(got) >= set(cfg), (set(cfg) - set(got))

    # 3. ЛЕСТНИЦА ЛОТОВ НЕ СТАРТУЕТ ЗА КАПОМ: движок требует
    #    mult_start <= max_open_orders, иначе конфиг отвергается.
    got2 = shallow(dict(cfg, mult_start_base_buy=8), 3, 1.0)
    assert got2["mult_start_base_buy"] == 3, got2
    got3 = shallow(dict(cfg, mult_start_base_buy=2), 3, 1.0)
    assert got3["mult_start_base_buy"] == 2, got3

    # 4. ИСХОДНЫЙ КОНФИГ НЕ ПОРТИТСЯ: стопка строится тремя вызовами из
    #    одного и того же чемпиона.
    assert cfg["max_open_orders_base_buy"] == 15, cfg
    assert cfg["grid_step_base_pips_buy"] == 10.0, cfg

    # 4b. ОТСУТСТВИЕ ПОЛЯ ШАГА - ОШИБКА, А НЕ ПУСТАЯ ПРАВКА. Первая
    #     редакция умножала поле, которого у чемпиона нет: заплатка молча не
    #     доезжала, три ноги стопки выходили одинаковыми (-55.28 и 6 корзин
    #     у каждой), и это выглядело как результат. Поймал мини-прогон.
    try:
        shallow({"max_open_orders_base_buy": 15}, 3, 1.5)
        raise AssertionError("молчаливый ноль пропущен")
    except ValueError as e:
        assert "молча не доехал" in str(e), e
    #     а при множителе РОВНО ЕДИНИЦА отсутствие шага законно: это просто
    #     кап без изменения геометрии.
    ok = shallow({"max_open_orders_base_buy": 15}, 3, 1.0)
    assert ok["max_open_orders_base_buy"] == 3, ok

    # 4c. СТАРОЕ ИМЯ ПОЛЯ ТОЖЕ ПОДДЕРЖАНО, если где-то встретится.
    old = shallow({"grid_step_base_buy": 10.0}, 3, 2.0)
    assert abs(old["grid_step_base_buy"] - 20.0) < 1e-9, old

    # 4d. ДВОЙНИК НЕ ТРОГАЕТ ГЕОМЕТРИЮ, только надбавку спреда: иначе он
    #     померил бы не шум, а другую конфигурацию.
    tw = dict(cfg, spread_pad_pips=0.0001)
    for k in ("grid_step_base_pips_buy", "max_open_orders_base_buy"):
        if k in cfg:
            assert tw[k] == cfg[k], (k, tw[k], cfg[k])
    assert tw["spread_pad_pips"] == 0.0001

    # 5. ЯРЛЫКИ РАЗНЫЕ. Три ноги под одним именем сводка сложила бы в одну
    #    строку и потеряла две трети БЕЗ ОШИБКИ (t278_joint_shock.py:114).
    ls = labels(3)
    assert len(set(ls)) == 3, ls
    assert all(l.startswith(SYMBOL) for l in ls), ls

    # 6. СВОДКА СКЛАДЫВАЕТ ДЕНЬГИ ПО ВСЕМ НОГАМ и не теряет ноги.
    class C:
        def __init__(self, p, r="tp"):
            self.profit, self.close_reason = p, r

    class L:
        def __init__(self, name):
            self.symbol = name
            self.short_engine = self.long_engine = None

    res = [([C(1.0)], [C(2.0)]), ([C(4.0)], []), ([], [C(-3.0, "stop_out")])]
    d = digest(res, [L("A"), L("B"), L("C")])
    assert abs(d["profit"] - 4.0) < 1e-9, d
    assert d["cycles"] == 4, d
    assert len(d["legs"]) == 3, d
    assert d["stopped_out"] is True, d

    print("t432_grid_stack: 9 самопроверок пройдено")
    return 0


def champion_config(symbol=SYMBOL):
    from t414_cliff_map import champions
    ch = [c for c in champions() if c["symbol"] == symbol]
    if not ch:
        raise SystemExit("чемпиона %s нет в реестре" % symbol)
    ch = ch[0]
    ps = glob.glob(os.path.join(ROOT, "run_catalog", ch["catalog"],
                                "*%s*" % ch["run_id"][:8]))
    if not ps:
        raise SystemExit("карточки чемпиона %s нет" % symbol)
    op = (gzip.open(ps[0], "rt", encoding="utf-8") if ps[0].endswith(".gz")
          else open(ps[0], encoding="utf-8"))
    with op as f:
        doc = json.load(f)
    return ch, dict(doc.get("config") or {})


def build_arm(cfgs, date_from, date_to, symbol=SYMBOL):
    """Ноги руки. ТРИ ОТДЕЛЬНЫХ ВЫЗОВА, потому что ключ словаря - символ."""
    from python_bridge.basket_builder import build_legs_from_configs
    from python_bridge.config import SupervisorConfig
    names = labels(len(cfgs), symbol)
    legs = []
    for name, cfg in zip(names, cfgs):
        sc = SupervisorConfig(symbol=symbol, **cfg)
        lg = build_legs_from_configs({symbol: sc}, date_from, date_to,
                                     collect_float_curve=True)
        lg[0].symbol = name
        legs += lg
    return legs


def floating_floor(legs):
    """Худшая СОВМЕСТНАЯ плавающая счёта, по часовым кривым всех ног.

    Именно она, а не капитальная формула: в формуле член маржи весит
    половину, а маржа у стопки смещена моделью (см. докстринг модуля).
    """
    try:
        from python_bridge.basket_seismo import joint_hourly_curves
        jc = joint_hourly_curves(legs)
    except Exception:                                        # noqa: BLE001
        return None
    vals = []
    for side in ("long", "short"):
        d = (jc or {}).get(side) or {}
        v = d.get("floating_min") or d.get("floating_close")
        if v:
            vals.append([0.0 if x is None else float(x) for x in v])
    if not vals:
        return None
    n = min(len(v) for v in vals)
    joint = [sum(v[i] for v in vals) for i in range(n)]
    return round(min(joint), 2) if joint else None


def one_arm(name, cfgs, date_from, date_to, deposit=DEPOSIT, symbol=SYMBOL):
    from python_bridge.engine.portfolio import run_portfolio
    t0 = time.time()
    legs = build_arm(cfgs, date_from, date_to, symbol)
    print("[стопка] %s: ног %d собрано (%.0f с)"
          % (name, len(legs), time.time() - t0), flush=True)
    t1 = time.time()
    res = run_portfolio(legs, deposit=deposit, stop_out_level_percent=STOP_OUT)
    d = digest(res, legs)
    d["floating_floor"] = floating_floor(legs)
    d["seconds"] = round(time.time() - t1, 1)
    d["arm"] = name
    print("[стопка] %s: деньги %.2f, корзин %d, плавающий пол %s, маржа %s%% "
          "(%.0f с)" % (name, d["profit"], d["cycles"],
                        d["floating_floor"], d["min_margin_level_percent"],
                        d["seconds"]), flush=True)
    return d


def render(st, window, symbol=SYMBOL):
    import provenance
    L = ["T-432: СТОПКА МЕЛКИХ СЕТОК ПРОТИВ ОДНОЙ ГЛУБОКОЙ, ОДИН СЧЁТ"]
    L.append(provenance.stamp(
        profile="run_portfolio, один счёт, издержки включены, плечо 1:500, "
                "стоп-аут 50%",
        units={"символ": symbol, "кап колен": CAP_KNEES,
               "множители шага": str(STEP_MULTS), "депозит": int(DEPOSIT)},
        window="%s..%s" % window,
        source="чемпион T215 того же символа; мелкие сетки - его же конфиг "
               "с капом колен и разведёнными шагами"))
    L.append("")
    L.append("ВОПРОС: освобождение стороны - и есть недостающая часть мелкой")
    L.append("сетки? T-211 мерил сетку, которая после капа СТОИТ и держит")
    L.append("сторону занятой, и проиграла она 36 из 36. Здесь зависшая сетка")
    L.append("никому не мешает: сеток три и они независимы.")
    L.append("")
    L.append("%-12s %12s %9s %14s %12s %8s"
             % ("рука", "деньги", "корзин", "плавающий пол", "маржа,%", "с"))
    for k in ("champion", "stack"):
        r = st.get(k)
        if not r:
            continue
        L.append("%-12s %12.2f %9d %14s %12s %8.0f"
                 % (k, r["profit"], r["cycles"],
                    r.get("floating_floor"), r.get("min_margin_level_percent"),
                    r.get("seconds") or 0))
    ch, sk = st.get("champion"), st.get("stack")
    if ch and sk:
        L.append("")
        L.append("ПО НОГАМ СТОПКИ:")
        for lg in sk.get("legs") or []:
            L.append("  %-12s деньги %10.2f, корзин %5d (buy %d, sell %d)"
                     % (lg["label"], lg["profit"], lg["cycles"],
                        lg["cycles_buy"], lg["cycles_sell"]))
        L.append("")
        dm = (sk["profit"] - ch["profit"])
        L.append("ДЕНЬГИ: стопка %+.2f против чемпиона, то есть %+.1f%%"
                 % (dm, 100.0 * dm / abs(ch["profit"]) if ch["profit"] else float("nan")))
        if ch.get("floating_floor") and sk.get("floating_floor"):
            L.append("ПЛАВАЮЩИЙ ПОЛ: %.2f у чемпиона против %.2f у стопки"
                     % (ch["floating_floor"], sk["floating_floor"]))
        L.append("ОБОРОТ: корзин %d против %d" % (ch["cycles"], sk["cycles"]))
    L.append("")
    L.append("СМЕЩЕНИЕ МОДЕЛИ НАЗВАНО ДО ПРОГОНА И ОСТАЁТСЯ: правило")
    L.append("хеджированной маржи MT5 считается ПО СИМВОЛУ, а run_portfolio")
    L.append("применяет его ПО НОГЕ и складывает. Пока сетки стопки висят в")
    L.append("одну сторону - суммы совпадают; как только в разные - движок")
    L.append("берёт до 4x маржи против настоящего брокера, и уровень маржи")
    L.append("занижен. Поэтому судим по ПЛАВАЮЩЕЙ, а колонка маржи здесь")
    L.append("справочная. Настоящим MT5 такая стопка не сверялась ни разу.")
    L.append("")
    L.append("ЭКСПОЗИЦИЯ СТОПКИ ВТРОЕ ВЫШЕ: лот не делился нарочно - он")
    L.append("измерен как тождественно нейтральная ручка, и деление просто")
    L.append("поделило бы обе половины ответа.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true",
                    help="неделя вокруг 05.08.2024: проверить, что стопка вообще едет")
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--twin", action="store_true",
                    help="те же руки с ничтожным возмущением: шумовой пол "
                         "ИМЕННО этого драйвера и этого окна")
    ap.add_argument("--window", nargs=2, metavar=("ОТ", "ДО"),
                    help="другое окно (T-440 п.3): сравнение двух УБЫТКОВ "
                         "вердиктом не является, поэтому опыт обязан "
                         "повториться там, где чемпион зарабатывает")
    ap.add_argument("--symbol", default=SYMBOL,
                    help="второй символ (T-440 п.3): чемпион реестра T215 этого символа; "
                         "символ входит в имя выходного файла")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    sym = a.symbol.upper()

    if a.window:
        window = (a.window[0], a.window[1])
    elif a.mini:
        window = ("2024-08-01", "2024-08-08")
    else:
        window = (D_FROM, D_TO)
    # ОКНО ВХОДИТ В ИМЯ ФАЙЛА, иначе второе окно молча затрёт первое и
    # таблица покажет одно, называя другое.
    wtag = ("" if window == (D_FROM, D_TO)
            else "." + window[0].replace("-", "") + "_"
                 + window[1].replace("-", ""))
    out_json = (OUT_JSON + ("" if sym == SYMBOL else "." + sym)
                + (".mini" if a.mini else "") + wtag + (".twin" if a.twin else ""))
    # the stamped text is named like the JSON (symbol and window before ".txt"), so a finding
    # about any symbol or window can cite a report that names its provenance (T-440, 28.09)
    out_txt = (None if a.mini or a.twin
               else OUT_TXT[:-len(".txt")] + ("" if sym == SYMBOL else "." + sym) + wtag + ".txt")
    st = {}
    if os.path.exists(out_json):
        with open(out_json, encoding="utf-8") as f:
            st = json.load(f)
    if a.render:
        text = render(st, window, sym)
        if out_txt and st:
            with open(out_txt, "w", encoding="utf-8") as f:
                f.write(text)
        print(text)
        return 0

    import datetime as dt
    df = dt.datetime.strptime(window[0], "%Y-%m-%d")
    dtl = dt.datetime.strptime(window[1], "%Y-%m-%d")
    ch, cfg = champion_config(sym)
    print("[стопка] чемпион %s %s, окно %s..%s"
          % (sym, ch["run_id"][:8], window[0], window[1]), flush=True)

    arms = {
        "champion": [cfg],
        "stack": [shallow(cfg, CAP_KNEES, m) for m in STEP_MULTS],
    }
    if a.twin:
        # ШУМОВОЙ ПОЛ ИМЕННО ЭТОГО ДРАЙВЕРА И ЭТОГО ОКНА. Число T-431
        # (0.21% по EURUSD) снято на ЧЕТЫРЁХЛЕТНЕМ окне и другим
        # драйвером, и переносить его сюда нельзя: на полугодии корзин
        # втрое меньше, усреднения меньше, шум обязан быть крупнее.
        # Возмущение то же, что в T-431: экономически ноль.
        arms = {k: [dict(c, spread_pad_pips=0.0001) for c in v]
                for k, v in arms.items()}
        print("[стопка] ДВОЙНИК: к обеим рукам добавлена надбавка спреда "
              "0.0001 пипса", flush=True)
    for name, cfgs in arms.items():
        if name in st:
            continue
        st[name] = one_arm(name, cfgs, df, dtl, symbol=sym)
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)

    text = render(st, window, sym)
    if out_txt:
        with open(out_txt, "w", encoding="utf-8") as f:
            f.write(text)
    print()
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
