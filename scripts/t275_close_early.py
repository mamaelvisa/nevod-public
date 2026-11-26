# -*- coding: utf-8 -*-
"""T-275: ось раннего закрытия под НОВУЮ цель - регулярность выведенного кэша.

ОТКУДА ЗАДАЧА (оператор, 11.09.2026): «нужна машина для зарабатывания стабильных денег -
деньги вложили, получили прибыль, вывели». Померено в тот же день: поток выплат рваный -
из 50 месяцев 27 ПУСТЫХ (54%), самая длинная засуха пять месяцев подряд. Причина прямая:
выводить можно только свободную маржу, а пока корзина висит, свободной маржи нет.

ПОЧЕМУ ЭТО НОВЫЙ ВОПРОС, А НЕ ПОВТОР СТАРОГО. Ось «закрывать раньше» уже мерили, и она
проигрывала: тесное закрытие убирает висяки и режет просадку в двадцать раз, но стоит
дохода. Под прежней целью (доход/пол) это был плохой размен. Под НОВОЙ целью размен
другой: висяк - это не просто просадка, это МЕСЯЦЫ БЕЗ ВЫПЛАТ, и за их устранение можно
заплатить частью дохода. Тот же опыт, другая мишень - поэтому он ставится заново.

ЧТО КРУТИТСЯ. `close_basket_at_level_base_{buy,sell}` - принудительное закрытие стороны по
рынку, когда её лестница дошла до колена k (движок: engine/tick_core.py:2030, глубина
считается как cycles[].levels - залитые ордера плюс закрытые предохранителем, НЕ висящие
отложки). У всех чемпионов он выключен (0), поэтому корзины не закрываются никогда, кроме
тейка. Значения k берутся вокруг наблюдённых глубин: у EURCAD 54% времени лестница стоит
на пятнадцатом колене.

ЧЕМ СУДИМ. Не доходом и не доход/пол, а машиной вывода (`t268_mutual_aid`): доля ПУСТЫХ
месяцев, самая длинная засуха, выведенный кэш и худший уровень маржи. Приёмка - улучшение
регулярности, оплаченное не более чем оговорённой долей кэша.

    python -X utf8 scripts/t275_close_early.py --plan
    python -X utf8 scripts/t275_close_early.py --mini EURCAD --level 8
    python -X utf8 scripts/t275_close_early.py --run --levels 6,8,10,12
    python -X utf8 scripts/t275_close_early.py --report
    python -X utf8 scripts/t275_close_early.py --self-test
"""
import argparse
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

STUDY = "t275_close_early"
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-01"
DEPOSIT = 90000.0
LEVELS = (6, 8, 10, 12)



def _rule_label() -> str:
    """Правило денег для шапки отчёта - общее с машиной вывода (T-457)."""
    from t268_mutual_aid import rule_label
    return rule_label()

def variant(cfg: dict, level: int) -> dict:
    """Конфиг с включённым закрытием по колену на ОБЕИХ сторонах."""
    out = dict(cfg)
    for side in ("buy", "sell"):
        out["close_basket_at_level_base_%s" % side] = int(level)
    return out


def tighter_tp(cfg: dict, factor: float) -> dict:
    """Конфиг с ТЕСНЕЕ тейком на обеих сторонах - закрытие раньше, но В ПРИБЫЛЬ.

    УРОК T-275 (12.09): закрытие по колену режет корзину ПО РЫНКУ, в убыток, и снимает
    97% дохода даже за два колена до упора - доход сетки живёт на последних коленах, она
    ждёт возврата. Тейк работает иначе: он не запрещает ждать, он лишь раньше признаёт
    ожидание удавшимся. Поэтому регулярность ищется здесь, а не там.

    Тейк не опускается ниже одного пункта: нулевой тейк это не «теснее», а другой
    механизм (закрытие по любому плюсу), и его надо ставить отдельным опытом."""
    out = dict(cfg)
    for side in ("buy", "sell"):
        k = "take_proffit_base_pips_%s" % side
        if k in out and out[k]:
            out[k] = max(1, int(round(float(out[k]) * float(factor))))
    return out


def catalog(symbol: str, level: int, profile: str) -> str:
    return os.path.join(ROOT, "run_catalog", "T275_CE%d_%s_%s" % (
        int(level), profile.upper(), symbol.upper()))


def catalog_tp(symbol: str, factor: float, profile: str) -> str:
    return os.path.join(ROOT, "run_catalog", "T275_TP%02d_%s_%s" % (
        int(round(factor * 100)), profile.upper(), symbol.upper()))


def _manifest(base: dict, arm: dict, levers, symbol: str, profile: str,
              catalog_dir: str, measure: str, mode: str = "warn") -> None:
    """МАНИФЕСТ ОПЫТА (T-320) ПЕРЕД ПОДАЧЕЙ: полный дифф двух рук и рецепта.

    Здесь он особенно уместен: обе руки строятся из ОДНОГО конфига чемпиона, и
    единственное законное отличие - объявленный рычаг. Любое другое поле в диффе
    означает, что базу подменили (например пад приехал не тот), и увидеть это надо
    ДО фермы, а не в таблице результатов.
    """
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from experiment_manifest import check_or_die
        check_or_die(dict(base, symbol=symbol.upper()),
                     dict(arm, symbol=symbol.upper()),
                     list(levers), mode=mode, task="T-275",
                     legs=[symbol.upper()], legs_measure=measure,
                     recipe={"profile": profile, "date_from": DATE_FROM,
                             "date_to": DATE_TO, "deposit": DEPOSIT},
                     catalog=catalog_dir)
    except SystemExit:
        raise
    except Exception as exc:                                   # noqa: BLE001
        print("[T-275] манифест не построен (%s: %s) - подача продолжается"
              % (type(exc).__name__, str(exc)[:120]), flush=True)


def run_tp(symbol: str, factor: float, profile: str = "cent",
           remote_max_workers: int = 8) -> tuple:
    from python_bridge.study import dispatch_configs
    import t215_realmoney as rm
    rm.set_profile(profile)
    base = base_config(symbol, profile)
    cfg = tighter_tp(base, factor)
    name = "%s_tp%02d" % (symbol.lower(), int(round(factor * 100)))
    _manifest(base, cfg, ["take_proffit_base_pips_*"], symbol, profile,
              catalog_tp(symbol, factor, profile),
              "одна нога, задана ключом --tp")
    # local_cap=0 - МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН, и это НЕ то же самое, что
    # allow_local_fallback=False рядом. Тот ключ отвечает на вопрос "что делать, если
    # фермы НЕТ"; местный полк считается ДО ветки фоллбэка, по СВОБОДНОЙ памяти, и
    # каждый клиент подачи считает его ЗА СЕБЯ, не видя соседей. 17.09 пять подач,
    # стартовав с разницей в три секунды, увидели одну и ту же пустую машину и взяли по
    # семь слотов каждая: 16 воркеров на 37 ГБ, а годовой прогон рядом получил 11
    # процессорных минут за 40 календарных - задушен вчетверо. 18.09 то же повторилось
    # на ОДНОЙ подаче: семь воркеров при потолке четыре. Это T-333.
    # Здесь полк не нужен по существу: опыт мерит ГЕОМЕТРИЮ (тесный тейк на четырёх
    # годах), а не саму машину, слот стоит 13 ГБ, и такое место - ферма. Машина
    # оператора берёт 2-4 ядра и не для этого.
    res, fail = dispatch_configs(
        STUDY, {name: cfg}, symbol.upper(), DATE_FROM, DATE_TO,
        rm.flags_for("realmoney", DEPOSIT), catalog_tp(symbol, factor, profile),
        mem_per_worker_mb=slot_mb(symbol), remote_max_workers=remote_max_workers,
        local_per_worker_gb=3.0, job_timeout=21600, allow_local_fallback=False,
        local_cap=0)
    return res or {}, fail or {}


#: пол цены слота: тесный тейк даёт В РАЗЫ больше циклов, а значит и памяти
SLOT_FLOOR_MB = 13000.0


def slot_mb(symbol: str) -> float:
    """Цена слота с ПОЛОМ по замеру, а не круглым числом.

    17.09 прогон EURGBP с тейком x0.5 прожил 1089 секунд, насчитав 74 секунды ЦП:
    воркер упёрся в потолок своей группы (wchan mem_cgroup_handle_over_high), потому
    что цена слота стояла 9000 МБ. Тесный тейк режет корзины чаще, циклов становится
    в разы больше, и памяти тоже. Пол выше, чем у обычного прогона (12 500 у врача
    стороны), ровно поэтому.
    """
    try:
        from python_bridge.fleet_policy import mem_per_worker_exact
        est = float(mem_per_worker_exact(symbol.upper(), DATE_FROM, DATE_TO,
                                         SLOT_FLOOR_MB))
    except Exception:                                          # noqa: BLE001
        est = SLOT_FLOOR_MB
    return max(est, SLOT_FLOOR_MB)


def _card_in(cat: str):
    """Первая НАСТОЯЩАЯ карточка каталога.

    В каталоге опыта лежит не только карточка: с 17.09 туда кладётся манифест опыта
    (experiment_manifest.json), и он сортируется РАНЬШЕ карточки. Без этой проверки
    судья брал манифест за карточку, получал пустые кривые и молча выкидывал ногу из
    состава - таблица сравнивала шесть ног с двумя. Ровно та же ловушка уже была
    поймана в t274_side_doctor, и повторилась здесь, потому что манифест приехал в
    новые каталоги.
    """
    from python_bridge.catalog import cardfile
    for f in sorted(glob.glob(os.path.join(cat, "*.json")) +
                    glob.glob(os.path.join(cat, "*.json.gz"))):
        if "experiment_manifest" in os.path.basename(f):
            continue
        d = cardfile.read_json(f)
        if ((d.get("payload") or {}).get("cycles") or d.get("cycles") or
                ((d.get("payload") or {}).get("hourly_curves"))):
            return d
    return None


def card_tp(symbol: str, factor: float, profile: str = "cent"):
    return _card_in(catalog_tp(symbol, factor, profile))


def base_config(symbol: str, profile: str = "cent") -> dict:
    """Конфиг чемпиона С ПАДОМ профиля - спред едет полем, а не флагом (урок 11.09)."""
    from python_bridge.catalog import cardfile
    from t215_realmoney import champion_of
    import t215_realmoney as rm
    rm.set_profile(profile)
    cfg = dict(cardfile.read_json(cardfile.resolve(champion_of(symbol)["source"]))["config"])
    cfg.pop("symbol", None)
    for r in rm.pad_table([symbol.upper()]):
        if r.get("skip"):
            raise SystemExit("[T-275] %s: %s" % (symbol, r["skip"]))
        cfg["spread_pad_pips"] = float(r.get("pad") or 0.0)
        break
    return cfg


def run_one(symbol: str, level: int, profile: str = "cent",
            remote_max_workers: int = 8) -> tuple:
    from python_bridge.study import dispatch_configs
    import t215_realmoney as rm
    rm.set_profile(profile)
    base = base_config(symbol, profile)
    cfg = variant(base, level)
    name = "%s_ce%d" % (symbol.lower(), int(level))
    _manifest(base, cfg, ["close_basket_at_level_base_*"], symbol, profile,
              catalog(symbol, level, profile),
              "одна нога, задана ключом --symbol")
    # local_cap=0 - по той же причине, что и в run_tp выше, и ключ повторён ЗДЕСЬ, а не
    # вынесен в общую константу, потому что полк считается на каждом вызове
    # dispatch_configs отдельно: подача без этого ключа поднимает полк независимо от
    # того, что стоит у соседней. allow_local_fallback=False в той же строке его не
    # выключает - он про отсутствие фермы, а не про совместную с ней работу (T-333,
    # 17-18.09: 16 воркеров на 37 ГБ, затем семь при потолке четыре).
    res, fail = dispatch_configs(
        STUDY, {name: cfg}, symbol.upper(), DATE_FROM, DATE_TO,
        rm.flags_for("realmoney", DEPOSIT), catalog(symbol, level, profile),
        mem_per_worker_mb=slot_mb(symbol), remote_max_workers=remote_max_workers,
        local_per_worker_gb=3.0, job_timeout=21600, allow_local_fallback=False,
        local_cap=0)
    return res or {}, fail or {}


def card(symbol: str, level: int, profile: str = "cent"):
    return _card_in(catalog(symbol, level, profile))


def legs_of(cards: dict) -> dict:
    """Карточки -> структура, которую понимает машина вывода t268."""
    import datetime as _dt
    out = {}
    for sym, d in cards.items():
        pay = d.get("payload") or {}
        hc = pay.get("hourly_curves") or {}
        ep = (hc.get("long") or {}).get("hour_epoch") or []
        if not ep:
            continue
        import closed_hours as CH                  # T-525: a closed hour carries the last live floating and margin, it is not 0.0
        hours = CH.hours_of(hc)
        cyc = []
        for c in (pay.get("cycles") or []):
            if not c.get("closed"):
                continue
            try:
                t = int(_dt.datetime.strptime(str(c["close_time"])[:19].replace("T", " "),
                                              "%Y-%m-%d %H:%M:%S")
                        .replace(tzinfo=_dt.timezone.utc).timestamp())
            except (KeyError, ValueError, TypeError):
                continue
            cyc.append((t, float(c.get("profit") or 0.0)))
        cyc.sort()
        out[sym] = {"hours": hours, "cycles": cyc, "plank": {}}
    return out


def judge(levels=LEVELS, profile: str = "cent") -> list:
    """Каждый уровень против базы, судимый МАШИНОЙ ВЫВОДА."""
    from t268_mutual_aid import load_legs, withdrawal_machine, joint_capital
    rows = []
    base = load_legs(profile=profile)
    if base:
        cap = joint_capital(base)
        r = withdrawal_machine(base, cap)
        rows.append(dict(r, level=0, legs=len(base), capital=cap))
    for lv in levels:
        cards = {}
        for sym in sorted(base or {}):
            c = card(sym, lv, profile)
            if c:
                cards[sym] = c
        lg = legs_of(cards)
        if not lg:
            continue
        cap = joint_capital(lg) if all(v.get("plank") for v in lg.values()) else \
            (rows[0]["capital"] if rows else 0.0)
        r = withdrawal_machine(lg, cap)
        rows.append(dict(r, level=lv, legs=len(lg), capital=cap))
    return rows


def judge_tp(factors, profile: str = "robo", symbols=None) -> list:
    """Каждый множитель тейка против базы ТЕХ ЖЕ НОГ, судимый МАШИНОЙ ВЫВОДА.

    КАПИТАЛ У ВСЕХ РУК ОДИН - совместный пол БАЗОВОГО состава. Иначе сравнивались бы
    размеры ставки, а не рычаг (дисциплина T-329). И база берётся по ТЕМ ЖЕ ногам, а
    не по всей книге: иначе в сравнение попадает ещё и состав.
    """
    from t268_mutual_aid import load_legs, withdrawal_machine, joint_capital
    full = load_legs(profile=profile)
    syms = sorted(symbols or full)
    base = {s: full[s] for s in syms if s in full}
    if not base:
        return []
    cap = joint_capital(base)
    rows = [dict(withdrawal_machine(base, cap), factor=1.0, legs=len(base),
                 capital=cap)]
    for f in factors:
        cards = {}
        for sym in syms:
            c = card_tp(sym, f, profile)
            if c:
                cards[sym] = c
        lg = legs_of(cards)
        # СОСТАВ РУКИ ОБЯЗАН СОВПАДАТЬ С БАЗОЙ. Нога без карточки - это НЕ "рука из
        # меньшего числа ног", это несравнимая рука: сравнивалось бы ещё и число ног.
        # 17.09 судья напечатал вердикт по 2 ногам против 6 и не сказал об этом.
        if len(lg) != len(base):
            print("[T-275] тейк x%.2f ПРОПУЩЕН: посчитано ног %d из %d (%s)"
                  % (float(f), len(lg), len(base),
                     ", ".join(sorted(set(base) - set(lg))) or "-"), flush=True)
            continue
        rows.append(dict(withdrawal_machine(lg, cap), factor=float(f),
                         legs=len(lg), capital=cap))
    return rows


def render_tp(rows: list, profile: str) -> str:
    """table:ok - таблица ПАРНАЯ по построению: каждая рука судится против базы на
    ОДНОМ капитале и одном составе; столбец сделок заменён столбцом ВЫПЛАТ, потому
    что цель опыта - регулярность выплат, и это и есть его единица счёта."""
    L = ["ТЕСНЫЙ ТЕЙК ПОД ЦЕЛЬ РЕГУЛЯРНОСТИ (T-275), книга %s" % profile,
         "судит машина вывода (%s), капитал у всех рук ОДИН" % _rule_label(),
         "",
         "%-10s %5s %11s %9s %9s %9s %9s %8s" % (
             "тейк", "ног", "кэш в год", "пустых", "засуха", "выплат",
             "уровень", "жива"),
         "-" * 80]
    base = rows[0] if rows else None
    for r in rows:
        L.append("%-10s %5d %11.0f %8.0f%% %9d %9d %8.0f%% %8s" % (
            "база" if r["factor"] == 1.0 else "x%.2f" % r["factor"],
            r["legs"], r["cash_per_year"], r["dry_share"], r["longest_dry"],
            r["payouts"], r["worst_level"], "да" if r["alive"] else "НЕТ"))
    L += ["-" * 80, ""]
    if base and len(rows) > 1:
        for r in rows[1:]:
            dc = (100.0 * (r["cash_per_year"] - base["cash_per_year"])
                  / abs(base["cash_per_year"])) if base["cash_per_year"] else 0.0
            dd = r["dry_share"] - base["dry_share"]
            L.append("тейк x%.2f: кэш %+.0f%%, пустых месяцев %+.0f процентных пункта, "
                     "засуха %d -> %d" % (r["factor"], dc, dd,
                                          base["longest_dry"], r["longest_dry"]))
        L += ["",
              "ЧИТАТЬ ТАК: опыт судится НЕ доходом. Полезной руку делает падение доли",
              "пустых месяцев и длины засухи, оплаченное приемлемой долей кэша. Если",
              "кэш падает быстрее, чем растёт регулярность, у этой сетки регулярность",
              "и доход - одна и та же величина, и купить первое за второе нельзя."]
    return chr(10).join(L) + chr(10)


def render(rows: list) -> str:
    L = ["ОСЬ РАННЕГО ЗАКРЫТИЯ ПОД ЦЕЛЬ «РЕГУЛЯРНЫЙ ВЫВОД» (T-275)",
         "судим машиной вывода: пустые месяцы важнее суммы",
         "",
         "%-10s %5s %9s %10s %9s %9s %9s %8s" % (
             "вариант", "ног", "капитал", "кэш/год", "пустых%", "засуха", "медиана", "маржа")]
    for r in rows:
        name = "чемпион" if not r["level"] else "колено %d" % r["level"]
        L.append("%-10s %5d %9.0f %10.0f %8.0f%% %8d %9.0f %7.0f%%" % (
            name, r["legs"], r["capital"], r["cash_per_year"], r["dry_share"],
            r["longest_dry"], r["pay_median"], r["worst_level"]))
    base = next((r for r in rows if not r["level"]), None)
    if base and len(rows) > 1:
        # rank:ok - лучший по регулярности берётся ДЛЯ ТЕКСТА вывода, а не для
        # отбора конфига: все руки напечатаны в таблице выше, решает читатель.
        best = min((r for r in rows if r["level"]), key=lambda x: x["dry_share"])
        L += ["",
              "лучший по регулярности: %s - пустых %.0f%% против %.0f%% у чемпиона," % (
                  "колено %d" % best["level"], best["dry_share"], base["dry_share"]),
              "засуха %d против %d месяцев, кэш %.0f против %.0f в год (%+.0f%%)" % (
                  best["longest_dry"], base["longest_dry"], best["cash_per_year"],
                  base["cash_per_year"],
                  100.0 * (best["cash_per_year"] - base["cash_per_year"]) /
                  base["cash_per_year"] if base["cash_per_year"] else 0.0),
              "",
              "ЧИТАТЬ ТАК: под прежней целью (доход/пол) раннее закрытие проигрывало, и это",
              "было верно. Здесь мишень другая: висяк это месяцы без выплат, и за их",
              "устранение можно платить частью кэша. Смотреть надо на пустые месяцы и",
              "засуху, а сумму держать рядом как цену."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    cfg = {"close_basket_at_level_base_buy": 0, "close_basket_at_level_base_sell": 0,
           "grid_step_base_pips_buy": 4, "max_spread": 50}
    v = variant(cfg, 8)
    assert v["close_basket_at_level_base_buy"] == 8
    assert v["close_basket_at_level_base_sell"] == 8
    assert v["grid_step_base_pips_buy"] == 4 and v["max_spread"] == 50, v
    assert cfg["close_basket_at_level_base_buy"] == 0, "исходный конфиг не трогаем"
    # ТЕСНЕЕ ТЕЙК: трогаем ТОЛЬКО тейк, обе стороны, и не опускаемся ниже пункта
    tp0 = {"take_proffit_base_pips_buy": 25, "take_proffit_base_pips_sell": 5,
           "grid_step_base_pips_buy": 4, "max_spread": 50}
    t = tighter_tp(tp0, 0.5)
    # round() в питоне БАНКОВСКОЕ: 12.5 -> 12, 2.5 -> 2. Для «теснее» это безразлично,
    # но ожидание 13/3 было бы неверным, и проверка это поймала.
    assert t["take_proffit_base_pips_buy"] == 12 and t["take_proffit_base_pips_sell"] == 2, t
    assert t["grid_step_base_pips_buy"] == 4 and t["max_spread"] == 50
    assert tighter_tp(tp0, 0.01)["take_proffit_base_pips_sell"] == 1, "не ниже пункта"
    assert tp0["take_proffit_base_pips_buy"] == 25, "исходный конфиг не трогаем"
    ct = catalog_tp("EURCAD", 0.5, "cent")
    assert os.path.isabs(ct) and "TP50" in ct, ct
    assert catalog_tp("EURCAD", 0.5, "cent") != catalog_tp("EURCAD", 0.75, "cent")
    # КАТАЛОГ - ПУТЬ, а не имя (урок 11.09: карточка уехала в корень репозитория)
    c = catalog("EURCAD", 8, "cent")
    assert os.path.isabs(c) and "run_catalog" in c and "CE8" in c, c
    assert catalog("EURCAD", 8, "cent") != catalog("EURCAD", 10, "cent")
    # КАРТОЧКИ -> МАШИНА ВЫВОДА: часы и циклы разбираются, пропуски не роняют
    fake = {"X": {"payload": {
        "hourly_curves": {"long": {"hour_epoch": [0, 3600], "floating_close": [0.0, -5.0],
                                   "margin_close": [10.0, 10.0]},
                          "short": {"floating_close": [None, -1.0], "margin_close": [0.0, 1.0]}},
        "cycles": [{"closed": True, "close_time": "2022-06-01T00:30:00", "profit": 7.0},
                   {"closed": False, "close_time": "2022-06-01T01:00:00", "profit": 3.0}]}}}
    lg = legs_of(fake)
    assert lg["X"]["hours"][1] == (3600, -6.0, 11.0), lg["X"]["hours"]
    assert len(lg["X"]["cycles"]) == 1 and lg["X"]["cycles"][0][1] == 7.0
    txt = render([{"level": 0, "legs": 12, "capital": 28557.0, "cash_per_year": 24285.0,
                   "dry_share": 54.0, "longest_dry": 5, "pay_median": 4751.0,
                   "worst_level": 465.0},
                  {"level": 8, "legs": 12, "capital": 28557.0, "cash_per_year": 20000.0,
                   "dry_share": 20.0, "longest_dry": 2, "pay_median": 3000.0,
                   "worst_level": 700.0}])
    assert "колено 8" in txt and "пустых" in txt
    print("самопроверка t275_close_early: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="cent", choices=("robo", "cent", "alfa"))
    ap.add_argument("--levels", default=",".join(str(x) for x in LEVELS))
    ap.add_argument("--symbols", default="")
    ap.add_argument("--mini", default="", help="одна нога")
    ap.add_argument("--level", type=int, default=8)
    ap.add_argument("--tp", type=float, default=0.0, help="мини с тейком x фактор")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--report-tp", default="",
                    help="суд тесного тейка: множители через запятую, напр. 0.7,0.5")
    ap.add_argument("--remote-max-workers", type=int, default=8)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T275_close_early.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    from t268_mutual_aid import load_legs
    syms = [x.strip().upper() for x in a.symbols.split(",") if x.strip()] or \
        sorted(load_legs(profile=a.profile))
    levels = [int(x) for x in a.levels.split(",") if x.strip()]
    if a.plan:
        print("ног %d, уровней %d -> прогонов %d" % (len(syms), len(levels), len(syms) * len(levels)))
        print("ноги:", ", ".join(syms))
        print("уровни:", levels, "| профиль", a.profile)
        cfg = base_config(syms[0], a.profile)
        print("пример %s: пад %.2f, закрытие по колену было %s" % (
            syms[0], cfg.get("spread_pad_pips", 0.0),
            cfg.get("close_basket_at_level_base_buy")))
        return 0
    if a.report_tp:
        facs = [float(x) for x in a.report_tp.split(",") if x.strip()]
        rows = judge_tp(facs, a.profile, syms)
        if not rows:
            print("карточек тесного тейка нет")
            return 1
        txt = render_tp(rows, a.profile)
        print(txt, end="")
        out = a.out
        if os.path.basename(out) == "T275_close_early.txt":
            out = os.path.join(ROOT, "docs", "reports",
                               "T275_tp_regularity_%s.txt" % a.profile)
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        import json as _json
        io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
                newline=chr(10)).write(_json.dumps(rows, ensure_ascii=False, indent=1,
                                                   default=str))
        print("отчёт:", out)
        return 0
    if a.tp and a.mini:
        res, fail = run_tp(a.mini.upper(), a.tp, a.profile, a.remote_max_workers)
        print("мини %s тейк x%.2f: ok %d, провалов %d" % (a.mini, a.tp, len(res), len(fail)))
        for k, v in list((fail or {}).items())[:2]:
            print("   ПРОВАЛ %s: %s" % (k, str(v)[:200]))
        return 0 if not fail else 1
    if a.mini:
        res, fail = run_one(a.mini.upper(), a.level, a.profile, a.remote_max_workers)
        print("мини %s колено %d: ok %d, провалов %d" % (a.mini, a.level, len(res), len(fail)))
        for k, v in list((fail or {}).items())[:2]:
            print("   ПРОВАЛ %s: %s" % (k, str(v)[:200]))
        return 0 if not fail else 1
    if a.run:
        ok = bad = 0
        for lv in levels:
            for sym in syms:
                if card(sym, lv, a.profile):
                    continue
                res, fail = run_one(sym, lv, a.profile, a.remote_max_workers)
                ok += len(res)
                bad += len(fail)
                print("[T-275] %s колено %d: ok %d, провалов %d" % (sym, lv, len(res), len(fail)),
                      flush=True)
        print("итого посчитано %d, провалов %d" % (ok, bad))
        return 0 if not bad else 1
    rows = judge(levels, a.profile)
    if not rows:
        print("нечего судить")
        return 1
    txt = render(rows)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
