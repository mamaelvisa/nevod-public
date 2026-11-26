# -*- coding: utf-8 -*-
"""T-274: врач стороны - найти «слабых на сторону» и назвать, что именно лечить.

ОТКУДА ЗАДАЧА (оператор, 11.09.2026). Симметризация показала, что перекос экспозиции
у EURCAD (16.25 к 1) целиком НАШ: при одинаковой геометрии сторон он схлопывается до
0.71. Оператор назвал причину точнее прибора: это результат нашей же оптимизации -
в поиске 18 полей, ПО ДЕВЯТЬ НА СТОРОНУ, и обе стороны крутились свободно и независимо.
Методика не потеряна (python_bridge/search_space.py, black_sheep_reopt.py), но вывод из
неё был забыт: асимметрия чемпиона - не свойство рынка, а след процедуры.

ЧТО ДЕЛАЕТ ЭТОТ ПРИБОР. Разбирает ногу ПО СТОРОНАМ по её собственной карточке и говорит,
какая сторона слабая и чем именно: доходом, экспозицией (лот-секунды прямо в цикле),
полом или живучестью корзин. Затем выписывает рецепт - какие девять полей поиска
крутить, оставив сильную сторону ЗАМОРОЖЕННОЙ. Смысл заморозки: свободный поиск уже
однажды дал асимметрию, и повторять его - значит получить её снова.

ЧЕМ «СЛАБАЯ» ОТЛИЧАЕТСЯ ОТ «МЁРТВОЙ». Мёртвая сторона не торгует вовсе и лечится
выключением. Слабая торгует много и приносит мало: у EURCAD sell делает 4 632 цикла и
приносит 835 при 648 циклах и 17 283 у buy. Такая сторона не бесполезна - она держит
пол и жрёт маржу, то есть платит за право не зарабатывать.

ПОЧЕМУ СУДИТЬ ПО ПОЛУ, А НЕ ПО ЧИСЛУ ВИСЯКОВ (приёмка T-266 п.5): у NZDUSD сторона с
четырёхкратной экспозицией и сторона с 13 висяками из 19 - РАЗНЫЕ.

    python -X utf8 scripts/t274_side_doctor.py
    python -X utf8 scripts/t274_side_doctor.py --symbol EURCAD --prescribe
    python -X utf8 scripts/t274_side_doctor.py --self-test
"""
import argparse
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

#: девять полей поиска на сторону - ровно те, что крутит search_space
SIDE_FIELDS = ("max_lot_base_%s", "lots_base_%s", "mult_start_base_%s",
               "grid_step_base_pips_%s", "take_proffit_base_pips_%s",
               "mult_stop_base_%s", "multi_lots_factor_base_%s",
               "take_proffit_level1_base_%s", "take_proffit_level1_corr_base_%s")

#: ниже этой доли дохода сторона считается слабой при заметной экспозиции
WEAK_INCOME_SHARE = 0.25
#: ниже этой доли экспозиции сторона считается почти мёртвой, а не слабой
DEAD_EXPOSURE_SHARE = 0.05


def card_of(symbol: str, profile: str = "robo"):
    from python_bridge.catalog import cardfile
    pref = {"robo": "T215_ROBO", "cent": "T215_CENT", "alfa": "T215_REALMONEY"}.get(
        profile, "T215_%s" % profile.upper())
    pat = os.path.join(ROOT, "run_catalog", "%s_%s__p*" % (pref, symbol),
                       "realmoney.json")
    hits = sorted(glob.glob(pat) + glob.glob(pat + ".gz"))
    return cardfile.read_json(hits[0]) if hits else None


def sides(card: dict) -> dict:
    """{side: {cycles, income, exposure, floor, lifetime}} по одной карточке.

    Экспозиция берётся из lot_seconds САМОГО цикла - это честные лот-часы, а не
    прокси через маржу. Пол берётся из часовой кривой своей стороны."""
    if not card:
        return {}
    pay = card.get("payload") or card
    out = {}
    for name, code in (("buy", 1), ("sell", -1)):
        rows = [c for c in (pay.get("cycles") or [])
                if int(c.get("direction") or 0) == code]
        curve = ((pay.get("hourly_curves") or {}).get("long" if code == 1 else "short")
                 or {}).get("floating_min") or []
        vals = [v for v in curve if v is not None]
        out[name] = {
            "cycles": len(rows),
            "income": sum(float(c.get("profit") or 0.0) for c in rows),
            "exposure": sum(float(c.get("lot_seconds") or 0.0) for c in rows) / 3600.0,
            "floor": abs(min([0.0] + vals)),
            "lifetime": (max([float(c.get("lifetime_hours") or 0.0) for c in rows])
                         if rows else 0.0),
            "levels": (max([int(c.get("levels") or 0) for c in rows]) if rows else 0),
        }
    return out


def verdict(sd: dict) -> dict:
    """Кто слабый и почему - одной строкой и машинно."""
    if not sd:
        return {}
    tot_i = sum(max(0.0, s["income"]) for s in sd.values()) or 1.0
    tot_e = sum(s["exposure"] for s in sd.values()) or 1.0
    out = {}
    for name, s in sd.items():
        out[name] = {
            "income_share": max(0.0, s["income"]) / tot_i,
            "exposure_share": s["exposure"] / tot_e,
            "per_lot_hour": (s["income"] / s["exposure"]) if s["exposure"] else 0.0,
        }
    weak, why = None, ""
    for name in ("buy", "sell"):
        o, s = out[name], sd[name]
        if o["exposure_share"] < DEAD_EXPOSURE_SHARE:
            if s["cycles"] == 0:
                weak, why = name, "МЁРТВАЯ: не торгует вовсе - лечится выключением"
                break
            continue
        if o["income_share"] < WEAK_INCOME_SHARE and o["exposure_share"] > 0.2:
            weak = name
            why = ("СЛАБАЯ: %.0f%% дохода при %.0f%% экспозиции - платит маржой за право "
                   "не зарабатывать" % (100 * o["income_share"], 100 * o["exposure_share"]))
            break
        if s["income"] < 0:
            weak, why = name, "УБЫТОЧНАЯ: сторона в минусе целиком"
            break
    # сторона, несущая ПОЛ, называется отдельно - это не всегда та же (T-266 п.5)
    floor_side = max(sd, key=lambda k: sd[k]["floor"])
    return {"weak": weak, "why": why, "floor_side": floor_side, "detail": out}


def switch_off(sd: dict, weak: str) -> dict:
    """ОЦЕНКА выключения слабой стороны по уже посчитанной карточке.

    Считается так: доход становится доходом оставшейся стороны, пол - её СОБСТВЕННЫМ
    полом (часовая кривая стороны записана отдельно). Это ОЦЕНКА, а не прогон, и она
    завышает пользу по двум причинам: оставшаяся сторона без напарницы открывалась бы
    иначе (нет хеджа - другая маржа, другие отказы), и часть циклов слабой стороны
    закрывала корзины сильной. Поэтому число отсюда - повод поставить прогон, а не
    основание что-то выключать.

    ЗАЧЕМ ВООБЩЕ: планка ноги строится по ПОЛУ, а у шести ног из девяти пол держит
    именно слабая сторона. Если так, капитал корзины оплачен сторонами, которые почти
    не зарабатывают, и это пересматривает всю кампанию, а не одну ногу."""
    if not sd or not weak:
        return {}
    keep = "sell" if weak == "buy" else "buy"
    a, b = sd[keep], sd[weak]
    before_i = a["income"] + b["income"]
    before_f = max(a["floor"], b["floor"])       # нижняя оценка совместного пола
    return {"keep": keep, "off": weak,
            "income_before": before_i, "income_after": a["income"],
            "floor_before": before_f, "floor_after": a["floor"],
            "ipf_before": (before_i / before_f) if before_f else 0.0,
            "ipf_after": (a["income"] / a["floor"]) if a["floor"] else 0.0,
            "d_income": (100.0 * (a["income"] - before_i) / before_i) if before_i else 0.0,
            "d_floor": (100.0 * (a["floor"] - before_f) / before_f) if before_f else 0.0}


def prescribe(symbol: str, side: str) -> dict:
    """Рецепт: какие поля крутить и какие ЗАМОРОЗИТЬ."""
    other = "sell" if side == "buy" else "buy"
    return {"symbol": symbol, "side": side,
            "tune": [f % side for f in SIDE_FIELDS],
            "freeze": [f % other for f in SIDE_FIELDS]}


#: окно и депозит те же, что у базовых карточек - иначе сравнивать не с чем
DATE_FROM, DATE_TO, DEPOSIT = "2022-06-01", "2026-07-01", 90000.0


def catalog_off(symbol: str, side: str, profile: str = "robo") -> str:
    """ПОЛНЫЙ путь: dispatch_configs делает makedirs от того, что дали (урок 11.09).

    ПРОФИЛЬ В ИМЕНИ, НО НЕ У ROBO. Одиннадцать прогонов robo уже лежат под старыми
    именами, и переименовывать улику ради красоты нельзя - ссылки на неё стоят в
    находках и в задаче. Поэтому robo сохраняет прежнее имя, а торговые книги получают
    суффикс. Без этого прогон на центе молча лёг бы поверх робовского, и сравнение
    "пережило ли выключение издержки" мерило бы само себя.
    """
    name = "T274_OFF_%s_%s" % (side.upper(), symbol.upper())
    if (profile or "robo").lower() != "robo":
        name += "_%s" % profile.upper()
    return os.path.join(ROOT, "run_catalog", name)


#: метка версии счёта: прогоны ДО правки ядра 17.09 и после - разные прогоны
OFF_TAG = "fix274"


def name_off(symbol: str, side: str, pad: float, tag: str = OFF_TAG,
             champ: str = "") -> str:
    """Имя карточки выключения НЕСЁТ ПАД И МЕТКУ СЧЁТА.

    ПАД: иначе бесплатный прогон и платный лежат под одним именем, и судья молча берёт
    тот, что раньше по алфавиту (17.09, поймано на переносе на торговые книги).
    МЕТКА: 17.09 в движке закрыта утечка - выключатель стороны пропускал первый ордер
    ленты. Карточки ДО и ПОСЛЕ правки - РАЗНЫЕ прогоны, и складывать их под одним
    именем значит потерять и старую улику, и новую. Подача пропускает уже посчитанное
    ПО ИМЕНИ, поэтому без метки пересчёт просто не состоялся бы.

    ЧЕМПИОН: добавлено 18.09 и куплено ночным промахом на паузных свипах. Руки этого
    драйвера строятся ОТ ЧЕМПИОНА, а имя каталога и карточки про чемпиона не говорило
    ничего - и старые карточки, посчитанные с ДРУГИМ чемпионом, лежали рядом с новыми и
    выглядели сравнимыми. У свипа лота идентификатор чемпиона в имени стоял всегда
    (T4_SIDELOT_..._p90ca23f6), здесь его не было. Теперь есть: смена чемпиона делает имя
    другим, подача не пропустит карточку как посчитанную, а старая улика остаётся на
    месте под своим именем.
    """
    tail = "" if pad <= 0.0 else "_pad%s" % ("%.2f" % pad).replace(".", "p")
    if tag:
        tail += "_" + tag
    if champ:
        tail += "_p" + str(champ)[:8]
    return "%s_no_%s%s" % (symbol.lower(), side, tail)


def champion_id(symbol: str, profile: str = "robo") -> str:
    """Короткий идентификатор ДЕЙСТВУЮЩЕГО чемпиона ноги - из имени его карточки."""
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    rm.set_profile(profile)
    try:
        src = os.path.basename(str(cardfile.resolve(rm.champion_of(symbol)["source"])))
        return src.split(".")[0].split("_")[-1][:8]
    except Exception:                                          # noqa: BLE001
        return ""


def pad_of(symbol: str, profile: str = "robo") -> float:
    """Пад спреда ЭТОЙ книги для ЭТОЙ ноги - из манифеста кампании, а не из головы.

    ЛОВУШКА, ПОЙМАННАЯ 17.09 В 05:20, И ОНА СТОИЛА БЫ ВСЕГО ПУНКТА 5 ПРИЁМКИ.
    run_off строил конфиг из champion_of(...)['source'] - карточки паспортной
    кампании, у которой spread_pad_pips РАВЕН НУЛЮ. Профильная карточка, с которой
    прогон потом сравнивался (card_of), это рука 'realmoney' - она СО спредом. То есть
    сравнивался чемпион, платящий спред, с выключением, которое его не платит, и
    вопрос "помогает ли выключение" незаметно подменялся вопросом "помогает ли
    бесплатная лента". На robo перекос мал (CADCHF: контроль 1.57 против 1.52 с падом,
    то есть 3%), на cent и alfa пад в три-шестнадцать раз больше, и там он решал бы всё.

    ВТОРАЯ ПОЛОВИНА ТОЙ ЖЕ ЛОВУШКИ, ПОЙМАННАЯ 17.09 В 22:00. Манифест кампании есть
    только у ног КНИГИ. У символа вне книги его нет, и функция молча отдавала ноль -
    то есть ровно бесплатную ленту. Так прошли семь новых ног T-330: паспорт получила
    USDJPY, и получила его в мире без слиппеджа, который платят все действующие ноги.
    На robo лента И ЕСТЬ BrokerR, поэтому пад там равен слиппеджу и от символа не
    зависит вовсе (rm.SLIPPAGE_PIPS); молчаливый ноль для незнакомого символа - не
    осторожность, а подарок кандидату.
    """
    import t215_realmoney as rm
    rm.set_profile(profile)
    try:
        _eff, _cat, man = rm._manifest_of(symbol.upper(), ROOT)   # noqa: SLF001
        pad = float(man.get("pad_pips") or 0.0)
        if pad > 0.0:
            return pad
    except Exception:                                              # noqa: BLE001
        pass
    if (profile or "robo").lower() == "robo":
        return float(getattr(rm, "SLIPPAGE_PIPS", 0.0))
    return 0.0


def run_off(symbol: str, side: str, profile: str = "robo",
            remote_max_workers: int = 16, slot_override: float = 0.0) -> tuple:
    """Прогон ноги с ПОГАШЕННОЙ стороной - штатным переключателем trade_buy/trade_sell.

    Гасим master-переключателем, а не обнулением лота: нулевой лот это другой отказ
    (минимальный объём брокера), и он проверял бы не то, что спрашивают."""
    from python_bridge.study import dispatch_configs
    from python_bridge.catalog import cardfile
    from t215_realmoney import champion_of
    import t215_realmoney as rm
    rm.set_profile(profile)
    cfg = dict(cardfile.read_json(cardfile.resolve(champion_of(symbol)["source"]))["config"])
    cfg.pop("symbol", None)
    cfg["trade_%s" % side] = False
    # ПАД КНИГИ СТАВИТСЯ ЯВНО: без него выключение судилось бы на бесплатной ленте
    # против чемпиона, платящего спред (см. pad_of). Ноль оставляется нулём - это
    # честный случай "пад не объявлен", а не молчаливая подмена.
    pad = pad_of(symbol, profile)
    if pad > 0.0:
        cfg["spread_pad_pips"] = pad
    name = name_off(symbol, side, pad, champ=champion_id(symbol, profile))
    print("[T-274] %s/%s: пад книги %.2f пипса -> в конфиг" % (symbol, profile, pad),
          flush=True)
    res, fail = dispatch_configs(
        "t274_side_off", {name: cfg}, symbol.upper(), DATE_FROM, DATE_TO,
        rm.flags_for("realmoney", DEPOSIT), catalog_off(symbol, side, profile),
        mem_per_worker_mb=(slot_override or slot_mb(symbol)),
        remote_max_workers=remote_max_workers,
        local_per_worker_gb=3.0, job_timeout=21600, allow_local_fallback=False,
        # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН НАМЕРЕННО (T-333). local_cap=0 - НЕ то же самое, что
        # стоящий строкой выше allow_local_fallback=False: тот ключ про случай, когда
        # фермы НЕТ вовсе, а местный полк считается РАНЬШЕ ветки фоллбэка - вызовом
        # _size_local_workers по СВОБОДНОЙ памяти, - и каждый клиент подачи считает его
        # ЗА СЕБЯ, не видя соседей. 17.09 пять подач, стартовавших с разницей в три
        # секунды, увидели одну и ту же пустую машину и взяли по семь слотов: 16
        # воркеров на 37 ГБ, а шедший рядом годовой прогон получил 11 процессорных
        # минут за 40 календарных - был задушен вчетверо. 18.09 то же повторилось на
        # ОДНОЙ подаче: семь воркеров при потолке четыре, рядом с идущими воротами
        # детерминизма, и снимать их пришлось руками. Этому опыту местное исполнение не
        # нужно по существу: гасится сторона чемпиона на четырёхлетнем окне, машина
        # оператора в предмет замера не входит, и всё тяжёлое принадлежит ферме.
        local_cap=0)
    # КОНФИГ ВПИСЫВАЕТСЯ В КАРТОЧКУ, И С 18.09 ЭТО НЕ УДОБСТВО, А УСЛОВИЕ ДОПУСКА.
    # Студийная карточка конфига не несёт (ловушка, пойманная 16.09 на T-294), а
    # односторонний класс паспорта включается ТОЛЬКО по объявлению trade_buy/trade_sell
    # в конфиге - иначе судья не отличит выключенную сторону от умершей самой и обязан
    # отказать. Без этой строки решение оператора "односторонние допускаем" не доходит
    # до ворот вовсе.
    if not fail:
        import t294_live_passport_run as _T294
        try:
            _T294.stamp_config(catalog_off(symbol, side, profile), name, cfg, symbol.upper())
        except Exception as exc:                               # noqa: BLE001
            print("[T-274] конфиг не вписан в %s (%s)" % (name, str(exc)[:80]), flush=True)
    return res or {}, fail or {}


def off_card(symbol: str, side: str, profile: str = "robo", want_pad: bool = True):
    """Карточка выключения. С паданной книгой берётся карточка С ПАДОМ, если она есть.

    ПОЧЕМУ НЕ ПРОСТО hits[0]: карточка без пада ("cadchf_no_buy") сортируется РАНЬШЕ
    карточки с падом ("cadchf_no_buy_pad0p30"), и судья молча брал бы бесплатный
    прогон даже после того, как посчитан платный.
    """
    from python_bridge.catalog import cardfile
    cat = catalog_off(symbol, side, profile)
    hits = sorted(glob.glob(os.path.join(cat, "*.json")) +
                  glob.glob(os.path.join(cat, "*.json.gz")))
    if not hits:
        return None
    if want_pad:
        pad = pad_of(symbol, profile)
        if pad > 0.0:
            # ПОРЯДОК ПРЕДПОЧТЕНИЯ: сначала карточка ДЕЙСТВУЮЩЕГО чемпиона (с 18.09
            # его идентификатор стоит в имени), потом прежние поколения. Так судья
            # никогда не возьмёт прогон, посчитанный с другим чемпионом, если есть
            # прогон с нынешним.
            wanted = (name_off(symbol, side, pad, champ=champion_id(symbol, profile)),
                      name_off(symbol, side, pad),
                      name_off(symbol, side, pad, tag=""))
            for want in wanted:
                for h in hits:
                    if os.path.basename(h).split(".")[0] == want:
                        return cardfile.read_json(h)
            # NO FALLBACK TO hits[0] IN A PAID BOOK (rv-shared-2 F03, dw-05): hits[0]
            # is the pad-less free-tape card, so the judge would weigh a free-tape
            # switch-off against a champion that pays the spread - the 17.09 class.
            # Absent is honest; the caller already treats None as "no card".
            print("[t274] %s %s: no switch-off card for pad %.2f in %s; looked for %s"
                  % (symbol, side, pad, cat, ", ".join(wanted)), file=sys.stderr)
            return None
    return cardfile.read_json(hits[0])


def judge_off(symbol: str, side: str, profile: str = "robo") -> dict:
    """Прогон против ОЦЕНКИ: сошлась ли оценка по карточке с настоящим прогоном."""
    base = card_of(symbol, profile)
    got = off_card(symbol, side, profile)
    if not base or not got:
        return {}
    sd = sides(base)
    est = switch_off(sd, side)
    g = sides(got)
    keep = est["keep"]
    real_i = g[keep]["income"] + g[side]["income"]
    real_f = max(g["buy"]["floor"], g["sell"]["floor"])
    return {"symbol": symbol, "off": side,
            "est_income": est["income_after"], "real_income": real_i,
            "est_floor": est["floor_after"], "real_floor": real_f,
            "est_ipf": est["ipf_after"], "real_ipf": (real_i / real_f) if real_f else 0.0,
            "base_ipf": est["ipf_before"],
            "leak_cycles": g[side]["cycles"]}


def sample_side(base_cfg: dict, symbol: str, side: str, n: int, seed: int = 42) -> dict:
    """N кандидатов, у которых меняются ТОЛЬКО девять полей одной стороны.

    Границы берутся у штатного поиска (`search_space._bounds_for`), а не выдумываются:
    иначе свип родит конфиги вне того пространства, в котором чемпион был найден, и
    сравнение поедет. Сэмплирование равномерное - это честный случайный поиск, а не
    TPE: optuna здесь не крутится, потому что каждый кандидат считается на ферме
    отдельным заданием, а не в одном процессе."""
    import random
    from python_bridge.search_space import _bounds_for, _dataclass_field_type
    rnd = random.Random(seed)
    fields = prescribe(symbol, side)["tune"]
    out, tries = {}, 0
    # ДВИЖОК ВАЛИДИРУЕТ КОНФИГ, И ПОДАВАТЬ НЕВАЛИДНЫЙ - ЗНАЧИТ ЖЕЧЬ ФЕРМУ ВПУСТУЮ
    # (11.09: три кандидата из трёх упали с «mult_stop_base_sell (24) exceeds
    # max_open_orders_base_sell (15)» и «take_proffit_level1 (1) must be 0 or > 1»).
    # Равномерный сэмплер не знает про связи между полями, поэтому каждый кандидат
    # прогоняется через ТОТ ЖЕ SupervisorConfig.validate(), что и воркер, и негодный
    # пересэмплируется. Это дешевле любой ручной таблицы ограничений и не отстанет от
    # движка, когда ограничения поменяются.
    while len(out) < int(n) and tries < int(n) * 60:
        tries += 1
        cfg = dict(base_cfg)
        for f in fields:
            try:
                lo, hi = _bounds_for(f, symbol)
            except Exception:                                  # noqa: BLE001
                continue
            v = rnd.uniform(float(lo), float(hi))
            try:
                if _dataclass_field_type(f) is int:
                    v = int(round(v))
            except Exception:                                  # noqa: BLE001
                pass
            cfg[f] = v
        if validate_cfg(cfg, symbol):
            continue
        out["%s_%s_t%02d" % (symbol.lower(), side, len(out))] = cfg
    return out


def validate_cfg(cfg: dict, symbol: str) -> list:
    """Претензии движка к конфигу - ТОТ ЖЕ вызов, что и в воркере перед прогоном."""
    from python_bridge.config import SupervisorConfig
    fields = SupervisorConfig.__dataclass_fields__
    kw = {k: v for k, v in cfg.items() if k in fields}
    kw["symbol"] = symbol
    try:
        return list(SupervisorConfig(**kw).validate() or [])
    except Exception as e:                                     # noqa: BLE001
        return ["не собрался: %s" % e]


#: пол цены слота: ниже этого числа оценка не опускается ни для какой ноги
SLOT_FLOOR_MB = 12500.0


def slot_mb(symbol: str) -> float:
    """Цена слота с ПОЛОМ, а не голая оценка по тикам.

    ЗАМЕР 17.09, ЗА КОТОРЫЙ ЗАПЛАЧЕНО НОЧЬЮ. Свип EURGBP шёл с mem_per_worker_mb=9000,
    ферма подняла 17 воркеров, и каждый занял 11-12.5 ГБ: 188 ГБ памяти кончились,
    4.2 ГБ ушло в своп, процессы встали в состояние D и считали 0.15 процессорной
    секунды в секунду. Это не счёт, а молотилка, и прогон был остановлен.
    ОЦЕНКА ПО ТИКАМ (fleet_policy.mem_per_worker_exact) НЕ СПАСЛА БЫ: она дала EURGBP
    7 920 МБ против 12 500 замером и вдобавок перепутала порядок - AUDCAD у неё
    дороже EURGBP (10 365), а на деле дешевле (8.5 ГБ). Поэтому здесь берётся
    МАКСИМУМ из оценки и пола: оценка полезна там, где нога дороже пола, и не
    смеет опускать полк ниже измеренного.
    """
    try:
        from python_bridge.fleet_policy import mem_per_worker_exact
        est = float(mem_per_worker_exact(symbol.upper(), DATE_FROM, DATE_TO,
                                         SLOT_FLOOR_MB))
    except Exception:                                          # noqa: BLE001
        est = SLOT_FLOOR_MB
    return max(est, SLOT_FLOOR_MB)


def catalog_sweep(symbol: str, side: str, profile: str = "robo",
                  padded: bool = True) -> str:
    """Каталог свипа. ПЛАТНЫЙ И БЕСПЛАТНЫЙ СВИПЫ ЖИВУТ ОТДЕЛЬНО.

    До 17.09 свип шёл со spread_pad_pips = 0 - конфиг брался из паспортной карточки,
    где пад нулевой. Это внутренне согласованный, но БЕСПЛАТНЫЙ мир: и чемпион, и
    кандидаты не платят спред. Класть платный пересчёт в тот же каталог нельзя -
    судья читает каталог целиком и смешал бы два мира в одной таблице. Старая улика
    остаётся на месте и читается ключом padded=False.
    """
    name = "T274_SWEEP_%s_%s" % (side.upper(), symbol.upper())
    if padded and pad_of(symbol, profile) > 0.0:
        name += "_PAD%s" % ("%.2f" % pad_of(symbol, profile)).replace(".", "p")
        if (profile or "robo").lower() != "robo":
            name += "_%s" % profile.upper()
    return os.path.join(ROOT, "run_catalog", name)


def run_sweep(symbol: str, side: str, trials: int = 24, profile: str = "robo",
              remote_max_workers: int = 16, seed: int = 42,
              manifest_mode: str = "warn") -> tuple:
    """Свип односторонних кандидатов ОДНИМ заданием на ферму."""
    from python_bridge.study import dispatch_configs
    from python_bridge.catalog import cardfile
    from t215_realmoney import champion_of
    import t215_realmoney as rm
    rm.set_profile(profile)
    base = dict(cardfile.read_json(cardfile.resolve(champion_of(symbol)["source"]))["config"])
    base.pop("symbol", None)
    # ПАД КНИГИ - В БАЗУ, а значит и во всех кандидатов, которые из неё делаются.
    # Иначе свип судит геометрию в мире без издержек, а вывод читается как про
    # торговлю (та же ловушка, что поймана на выключении 17.09 в 05:20).
    pad = pad_of(symbol, profile)
    if pad > 0.0:
        base["spread_pad_pips"] = pad
    print("[T-274] свип %s/%s: пад книги %.2f пипса -> в базу и в кандидатов"
          % (symbol, profile, pad), flush=True)
    jobs = sample_side(base, symbol.upper(), side, trials, seed)
    jobs["%s_%s_base" % (symbol.lower(), side)] = base     # чемпион в том же прогоне
    # МАНИФЕСТ ОПЫТА (T-320) И ПУНКТ 1 ПРИЁМКИ T-274 - ОДНА И ТА ЖЕ ПРОВЕРКА, и поэтому
    # он стоит здесь, а не рядом с отчётом. Приёмка требует, чтобы поля СИЛЬНОЙ стороны
    # совпадали с чемпионом побайтно; полный дифф манифеста - ровно тот прибор, который
    # это показывает, и показывает ДО отправки на ферму, а не после.
    # РУКА ЗДЕСЬ СИНТЕТИЧЕСКАЯ И НАЗВАНА ТАКОЙ. Кандидатов двадцать с лишним, у каждого
    # свой дифф; манифест на одном из них сказал бы про одного. Поэтому рука собирается
    # как база плюс ВСЕ поля, которые сдвинул хоть один кандидат: её дифф и есть
    # множество тронутого ЗА ВЕСЬ СВИП. Если в нём окажется поле сильной стороны или
    # поле вне девятки - свип не тот, что объявлен, и это видно до первого воркера.
    try:
        from experiment_manifest import check_or_die
        union = dict(base)
        for cfg in jobs.values():
            for k, v in cfg.items():
                if base.get(k) != v:
                    union[k] = v
        check_or_die(dict(base, symbol=symbol.upper()),
                     dict(union, symbol=symbol.upper()),
                     [f % side for f in SIDE_FIELDS],
                     mode=manifest_mode, task="T-274", legs=[symbol.upper()],
                     legs_measure="одна нога, слабая сторона названа врачом стороны "
                                  "(доля дохода ниже %.0f%% при заметной экспозиции)"
                                  % (100 * WEAK_INCOME_SHARE),
                     recipe={"profile": profile, "date_from": DATE_FROM,
                             "date_to": DATE_TO, "deposit": DEPOSIT,
                             "trials": int(trials), "seed": int(seed),
                             "side": side},
                     catalog=catalog_sweep(symbol, side, profile))
    except SystemExit:
        raise
    except Exception as exc:                                   # noqa: BLE001
        # Манифест - сторож, а не участник счёта: его поломка не смеет ронять подачу,
        # но и молчать о себе не должна.
        print("[T-274] манифест не построен (%s: %s) - подача продолжается"
              % (type(exc).__name__, str(exc)[:120]), flush=True)
    res, fail = dispatch_configs(
        "t274_side_sweep", jobs, symbol.upper(), DATE_FROM, DATE_TO,
        rm.flags_for("realmoney", DEPOSIT), catalog_sweep(symbol, side, profile),
        mem_per_worker_mb=slot_mb(symbol), remote_max_workers=remote_max_workers,
        local_per_worker_gb=3.0, job_timeout=21600, allow_local_fallback=False,
        # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН НАМЕРЕННО (T-333), и здесь это дороже, чем у соседей:
        # свип подаёт двадцать с лишним кандидатов ОДНИМ заданием, то есть перебор дома
        # получился бы самым крупным из трёх подач этого драйвера. local_cap=0 - НЕ то
        # же самое, что стоящий рядом allow_local_fallback=False: тот ключ про случай,
        # когда фермы НЕТ вовсе, а местный полк считается РАНЬШЕ ветки фоллбэка, по
        # СВОБОДНОЙ памяти, и каждый клиент подачи считает его ЗА СЕБЯ, не видя соседей.
        # 17.09 пять подач, стартовавших с разницей в три секунды, увидели одну и ту же
        # пустую машину и взяли по семь слотов: 16 воркеров на 37 ГБ, а шедший рядом
        # годовой прогон получил 11 процессорных минут за 40 календарных - был задушен
        # вчетверо. 18.09 то же повторилось на ОДНОЙ подаче: семь воркеров при потолке
        # четыре, и снимали их руками. Свип меряет ГЕОМЕТРИЮ стороны на ленте, а не
        # машину оператора, - местное исполнение ему не нужно ни для чего.
        local_cap=0)
    # КОНФИГ ВПИСЫВАЕТСЯ В КАРТОЧКУ. Студийная карточка dispatch_configs его НЕ несёт
    # (ловушка, пойманная 16.09 на T-294), а без конфига судья не может сказать, каким
    # ЛОТОМ торговал кандидат, - и сравнивал бы ставки разного размера как одну.
    import t294_live_passport_run as _T294
    for nm, cfg in jobs.items():
        if nm in (fail or {}):
            continue
        try:
            _T294.stamp_config(catalog_sweep(symbol, side, profile), nm, cfg,
                               symbol.upper())
        except Exception as exc:                               # noqa: BLE001
            print("[T-274] конфиг не вписан в %s (%s)" % (nm, str(exc)[:80]), flush=True)
    return res or {}, fail or {}


def is_median_arm(name: str) -> bool:
    """Медианные руки лежат в ТОМ ЖЕ каталоге, что и свип, и это правильно - они
    считаны на том же окне и том же паде. Но КАНДИДАТАМИ свипа они не являются:
    кандидат - случайная проба, а медиана построена ИЗ кандидатов. Считать их
    населением значит мерить население вместе с выводом из него (17.09: счёт
    кандидатов вырос с 24 до 27, и статистика поехала).
    """
    return "_med_" in name


def norm_lot(lot) -> float:
    """Лот, каким его ВИДИТ движок: floor(lot*100+0.5)/100 (tick_core.py:633-646).

    Это не косметика. Границы поиска у lots_base - 0.01..0.02, а шаг лестницы 0.01,
    значит равномерная проба это МОНЕТКА между одинарной и ДВОЙНОЙ ставкой, а удвоение
    лота не есть масштабирование (T-328: у висячей ноги настоящий пол вдвое глубже
    расчётного). Кандидат с лотом 0.02 нельзя сравнивать с чемпионом по доход/пол
    напрямую - это сравнение размеров ставки, а не геометрии (урок T-318).
    """
    try:
        return int(float(lot) * 100 + 0.5) / 100.0
    except Exception:                                          # noqa: BLE001
        return 0.0


def judge_sweep(symbol: str, side: str, seed: int = 42, profile: str = "robo",
                padded: bool = True) -> list:
    """Строка на кандидата: деньги, пол, класс лота и что стало со СЛАБОЙ стороной."""
    from python_bridge.catalog import cardfile
    cfgs = configs_for(symbol, side, seed, profile, padded)
    out = []
    for p in sorted(glob.glob(os.path.join(catalog_sweep(symbol, side, profile, padded), "*.json")) +
                    glob.glob(os.path.join(catalog_sweep(symbol, side, profile, padded), "*.json.gz"))):
        d = cardfile.read_json(p)
        # В КАТАЛОГЕ ЛЕЖАТ НЕ ТОЛЬКО КАРТОЧКИ. Манифест опыта (experiment_manifest.json)
        # кладётся туда намеренно - улика должна лежать рядом с картами, - но судья
        # обязан его пропускать: 17.09 мини-прогон вписал его в таблицу строкой нулей
        # и раздул счёт кандидатов с двух до трёх.
        if not ((d.get("payload") or {}).get("cycles") or d.get("cycles")):
            continue
        sd = sides(d)
        inc = sum(x["income"] for x in sd.values())
        flo = max(x["floor"] for x in sd.values()) if sd else 0.0
        name = os.path.basename(p).split(".")[0]
        cfg = cfgs.get(name) or {}
        weak = sd.get(side) or {}
        strong = sd.get("buy" if side == "sell" else "sell") or {}
        out.append({"name": name, "income": inc,
                    "floor": flo, "ipf": (inc / flo) if flo else 0.0,
                    "lot": norm_lot(cfg.get("lots_base_%s" % side)),
                    "weak_income": weak.get("income", 0.0),
                    "weak_exposure": weak.get("exposure", 0.0),
                    "weak_floor": weak.get("floor", 0.0),
                    "weak_cycles": weak.get("cycles", 0),
                    "strong_floor": strong.get("floor", 0.0),
                    "trades": sum(x["cycles"] for x in sd.values()),
                    "base": name.startswith("%s_%s_base" % (symbol.lower(), side))})
    return sorted(out, key=lambda r: -r["ipf"])


def sides_half(card: dict, half: str) -> dict:
    """То же, что sides(), но ТОЛЬКО по одной половине окна.

    Нужна для честного суда ВЫКЛЮЧЕНИЯ. Само выключение ничего не подгоняет - в нём
    нет отбора среди кандидатов, - но РЕШЕНИЕ, какую сторону гасить, принималось по
    всему окну. Значит честный вопрос такой: если назвать слабую сторону по ПЕРВОЙ
    половине, выигрывает ли выключение на ВТОРОЙ.
    """
    pay = card.get("payload") or card
    hc = pay.get("hourly_curves") or {}
    ep = []
    for nm in ("long", "short"):
        ep += [int(x) for x in ((hc.get(nm) or {}).get("hour_epoch") or [])]
    if not ep:
        return {}
    lo, hi = min(ep), max(ep)
    mid = lo + (hi - lo) // 2
    import datetime as _dt
    mid_iso = _dt.datetime.utcfromtimestamp(mid).strftime("%Y-%m-%dT%H:%M:%S")
    out = {}
    for name, code, curve in (("buy", 1, "long"), ("sell", -1, "short")):
        rows = []
        for c in (pay.get("cycles") or []):
            if int(c.get("direction") or 0) != code:
                continue
            t = str(c.get("close_time") or "")[:19]
            hit = (t < mid_iso) if half == "a" else (t >= mid_iso)
            if t and hit:
                rows.append(c)
        cur = hc.get(curve) or {}
        hrs = [int(x) for x in (cur.get("hour_epoch") or [])]
        vals = cur.get("floating_min") or []
        worst = 0.0
        for h, v in zip(hrs, vals):
            if v is None:
                continue
            if (h < mid) if half == "a" else (h >= mid):
                worst = min(worst, float(v))
        out[name] = {
            "cycles": len(rows),
            "income": sum(float(c.get("profit") or 0.0) for c in rows),
            "exposure": sum(float(c.get("lot_seconds") or 0.0) for c in rows) / 3600.0,
            "floor": abs(worst), "lifetime": 0.0, "levels": 0}
    return out


def off_half(symbol: str, side: str, profile: str = "robo") -> dict:
    """Честный суд ВЫКЛЮЧЕНИЯ: сторона названа по первой половине, счёт на второй."""
    from python_bridge.catalog import cardfile
    base = card_of(symbol, profile)
    off = off_card(symbol, side, profile)
    if not base or not off:
        return {}
    ha = sides_half(base, "a")
    if not ha:
        return {}
    v = verdict(ha)
    res = {"symbol": symbol, "side": side, "profile": profile,
           "weak_first_half": v.get("weak"), "agrees": v.get("weak") == side}
    for nm, card in (("base", base), ("off", off)):
        h = halves_of(card, side)
        res[nm] = {"a": h.get("a"), "b": h.get("b")}
    return res


def render_off_half(rows: list) -> str:
    """table:ok - таблица ПАРНАЯ: у каждой ноги выключение судится против её же
    чемпиона на одной и той же чужой половине; сделки и обе части отношения на месте."""
    L = ["ЧЕСТНЫЙ СУД ВЫКЛЮЧЕНИЯ (T-274 x T-271): сторона названа по ПЕРВОЙ половине,",
         "деньги и пол сочтены на ВТОРОЙ. Выключение ничего не подгоняет, но РЕШЕНИЕ,",
         "какую сторону гасить, раньше принималось по всему окну - здесь оно не так.",
         "",
         "%-8s %5s %8s %9s %8s %9s %8s %9s %10s" % (
             "нога", "стор", "слаб.1п", "чем дох", "чем пол", "выкл дох",
             "выкл пол", "д/пол чем", "д/пол выкл"),
         "-" * 92]
    win = 0
    for r in rows:
        b, o = r["base"]["b"], r["off"]["b"]
        # ТА ЖЕ ПОЛОСА В 1%, ЧТО И У ЛЕЧЕНИЯ: разница в третьем знаке не победа.
        if o["ipf"] - b["ipf"] > 0.01 * max(1e-9, abs(b["ipf"])):
            win += 1
        # ПУСТАЯ СЛАБАЯ СТОРОНА - НЕ "ДРУГАЯ СТОРОНА", а ОТСУТСТВИЕ вердикта, и путать
        # это нельзя: первое значит "выбор не переносится", второе - "выбора не было".
        if r["agrees"]:
            note = ""
        elif not r["weak_first_half"]:
            note = "   (на первой половине слабой стороны НЕТ - выбор недоступен)"
        else:
            note = "   (первая половина зовёт ДРУГУЮ сторону)"
        L.append("%-8s %5s %8s %9.0f %8.0f %9.0f %8.0f %9.2f %10.2f%s" % (
            r["symbol"], r["side"], r["weak_first_half"] or "нет",
            b["income"], b["floor"], o["income"], o["floor"], b["ipf"], o["ipf"], note))
    L += ["-" * 92, "",
          "%-8s %9s %9s" % ("нога", "сделок чем", "сделок выкл"),
          "-" * 30]
    for r in rows:
        L.append("%-8s %9d %9d" % (r["symbol"], r["base"]["b"]["trades"],
                                   r["off"]["b"]["trades"]))
    same = sum(1 for r in rows if r["agrees"])
    honest = [r for r in rows if r["agrees"] and
              r["off"]["b"]["ipf"] - r["base"]["b"]["ipf"]
              > 0.01 * max(1e-9, abs(r["base"]["b"]["ipf"]))]
    L += ["-" * 30, "",
          "ВЫКЛЮЧЕНИЕ ВЫИГРАЛО НА ЧУЖОЙ ПОЛОВИНЕ: %d ног из %d" % (win, len(rows)),
          "ИЗ НИХ ЧЕСТНО, то есть сторона названа ПЕРВОЙ половиной и выигрыш на ВТОРОЙ: "
          "%d - %s" % (len(honest), ", ".join(r["symbol"] for r in honest) or "никаких"),
          "СТОРОНА, НАЗВАННАЯ ПО ПЕРВОЙ ПОЛОВИНЕ, СОВПАЛА С ПОГАШЕННОЙ: %d из %d"
          % (same, len(rows)),
          "",
          "ЧИТАТЬ ТАК: несовпадение в последнем счёте - не мелочь. Если первая половина",
          "зовёт слабой ДРУГУЮ сторону, значит выбор стороны сам по себе не переносится,",
          "и выигрыш на второй половине куплен знанием второй половины."]
    return chr(10).join(L) + chr(10)


def configs_for(symbol: str, side: str, seed: int = 42, profile: str = "robo",
                padded: bool = True) -> dict:
    """{имя кандидата: конфиг} - из штампа карточки, а если штампа нет, восстановлением.

    ОДИН ИСТОЧНИК НА ОБЕ ВЕТВИ СУДА. 17.09 ветка половин читала только штамп и без него
    печатала лот 0.00 у всех, то есть считала двойную ставку тем же классом, что и
    одинарную, - ровно ту ошибку, ради которой класс лота и заведён.
    """
    from python_bridge.catalog import cardfile
    out, need = {}, []
    for p in sorted(glob.glob(os.path.join(catalog_sweep(symbol, side, profile, padded), "*.json")) +
                    glob.glob(os.path.join(catalog_sweep(symbol, side, profile, padded), "*.json.gz"))):
        name = os.path.basename(p).split(".")[0]
        if "experiment_manifest" in name:
            continue
        cfg = (cardfile.read_json(p) or {}).get("config") or {}
        if cfg:
            out[name] = cfg
        else:
            need.append(name)
    if need:
        # КАРТОЧКИ БЕЗ ШТАМПА (посчитаны до 17.09): сэмплер детерминирован по зерну,
        # значит конфиг кандидата восстанавливается ровно тот же.
        try:
            from t215_realmoney import champion_of
            base = dict(cardfile.read_json(cardfile.resolve(
                champion_of(symbol)["source"]))["config"])
            base.pop("symbol", None)
            got = dict(sample_side(base, symbol.upper(), side,
                                   len([n for n in need if "_base" not in n]), seed))
            got["%s_%s_base" % (symbol.lower(), side)] = base
            for n in need:
                out.setdefault(n, got.get(n) or {})
        except Exception:                                      # noqa: BLE001
            for n in need:
                out.setdefault(n, {})
    return out


def halves_of(card: dict, side: str) -> dict:
    """Две половины ОКНА по одной карточке: деньги и пол отдельно в каждой.

    ЧЕСТНЫЙ СУД ТРЕБУЕТ ЧУЖОЙ ПОЛОВИНЫ, а свип считает одно четырёхлетнее окно. Делить
    его можно прямо по карточке: часовая кривая несёт hour_epoch, цикл несёт close_time.
    Граница берётся ПО ВРЕМЕНИ (середина окна), а не по числу циклов: половина по
    сделкам у разных кандидатов пришлась бы на разные даты, и сравнивать их было бы
    нечестно. ЧЕГО ЭТО НЕ ДАЁТ: это НЕ протокол половин дней рождения (T-271) - там
    половинами делятся холодные старты марафона, а не одно окно. Разница названа
    в отчёте, а не замазана.
    """
    pay = card.get("payload") or card
    hc = pay.get("hourly_curves") or {}
    ep = []
    for nm in ("long", "short"):
        ep += [int(x) for x in ((hc.get(nm) or {}).get("hour_epoch") or [])]
    if not ep:
        return {}
    lo, hi = min(ep), max(ep)
    mid = lo + (hi - lo) // 2
    import datetime as _dt
    mid_iso = _dt.datetime.utcfromtimestamp(mid).strftime("%Y-%m-%dT%H:%M:%S")
    # HALF INCOME IS NAV, not "cycles closed in the half" (T-505, rv-shared-2 F02):
    # a basket open at the cut or at the end of the window used to add nothing to
    # income while its depth reached the floor. NAV = closed by close time plus the
    # floating at the cut, the same form as t399.nav_monthly: half A gets the
    # floating at its last hour, half B the floating at the end minus that value.
    # floating_close carries no swap (see t399.nav_monthly), and a side without
    # floating_close contributes zero floating, i.e. the old closed-only figure.
    wk = "short" if side == "sell" else "long"
    cut, end, wcut, wend = 0.0, 0.0, 0.0, 0.0
    for nm in ("long", "short"):
        cur = hc.get(nm) or {}
        fc = [(int(h), float(v)) for h, v in zip(cur.get("hour_epoch") or [],
                                                 cur.get("floating_close") or [])
              if v is not None]
        at_cut = max((p for p in fc if p[0] < mid), default=(None, 0.0))[1]
        at_end = max(fc, default=(None, 0.0))[1]
        cut += at_cut
        end += at_end
        if nm == wk:
            wcut, wend = at_cut, at_end
    out = {}
    for half in ("a", "b"):
        if half == "a":
            inc, weak_inc = cut, wcut
        else:
            inc, weak_inc = end - cut, wend - wcut
        flo, trades = 0.0, 0
        for c in (pay.get("cycles") or []):
            # ЦИКЛ ОТНОСИТСЯ К ПОЛОВИНЕ ПО ВРЕМЕНИ ЗАКРЫТИЯ, а строки ISO сравниваются
            # лексикографически ровно как даты - обрезка до секунд это сохраняет.
            t = str(c.get("close_time") or "")[:19]
            hit = (t < mid_iso) if half == "a" else (t >= mid_iso)
            if not t or not hit:
                continue
            inc += float(c.get("profit") or 0.0)
            trades += 1
            if int(c.get("direction") or 0) == (-1 if side == "sell" else 1):
                weak_inc += float(c.get("profit") or 0.0)
        for nm in ("long", "short"):
            cur = hc.get(nm) or {}
            hrs = [int(x) for x in (cur.get("hour_epoch") or [])]
            vals = cur.get("floating_min") or []
            worst = 0.0
            for h, v in zip(hrs, vals):
                if v is None:
                    continue
                if (h < mid) if half == "a" else (h >= mid):
                    worst = min(worst, float(v))
            flo = max(flo, abs(worst))
        out[half] = {"income": inc, "floor": flo, "trades": trades,
                     "ipf": (inc / flo) if flo else 0.0, "weak_income": weak_inc}
    out["mid"] = mid_iso
    return out


def judge_half(symbol: str, side: str, seed: int = 42, profile: str = "robo",
               padded: bool = True) -> list:
    """Тот же список кандидатов, но с числами ОТДЕЛЬНО по половинам окна."""
    from python_bridge.catalog import cardfile
    cfgs = configs_for(symbol, side, seed, profile, padded)
    out = []
    for p in sorted(glob.glob(os.path.join(catalog_sweep(symbol, side, profile, padded), "*.json")) +
                    glob.glob(os.path.join(catalog_sweep(symbol, side, profile, padded), "*.json.gz"))):
        d = cardfile.read_json(p)
        if not ((d.get("payload") or {}).get("cycles") or d.get("cycles")):
            continue
        h = halves_of(d, side)
        if not h:
            continue
        name = os.path.basename(p).split(".")[0]
        cfg = cfgs.get(name) or {}
        out.append({"name": name, "a": h["a"], "b": h["b"], "mid": h["mid"],
                    "lot": norm_lot(cfg.get("lots_base_%s" % side)),
                    "base": name.startswith("%s_%s_base" % (symbol.lower(), side))})
    return out


def render_half(symbol: str, side: str, rows: list) -> str:
    """ОТБОР НА ПЕРВОЙ ПОЛОВИНЕ, ЧИСЛО НА ВТОРОЙ - рядом со строкой чемпиона.

    table:ok - таблица парная по построению: у каждой руки своя строка на ОДНОМ и том
    же окне, и сравнение идёт по половинам, а не по медианам. Столбец сделок на месте,
    числитель и знаменатель разложены.
    """
    base = next((r for r in rows if r["base"]), None)
    cand = [r for r in rows if not r["base"] and not is_median_arm(r["name"])]
    L = ["ЧЕСТНЫЙ СУД СВИПА (T-274 x T-271): выбрано на ПЕРВОЙ половине, показано на ВТОРОЙ",
         "нога %s, слабая сторона %s, граница окна %s"
         % (symbol, side, rows[0]["mid"] if rows else "-"),
         "ЭТО НЕ ПОЛОВИНЫ ДНЕЙ РОЖДЕНИЯ: делится одно окно, а не холодные старты марафона",
         ""]
    if not base or not cand:
        return chr(10).join(L + ["кандидатов или чемпиона нет"]) + chr(10)
    same = [r for r in cand if abs(r["lot"] - base["lot"]) < 1e-9]
    L += ["%-22s %5s %9s %9s %8s %9s %9s %8s" % (
        "кандидат", "лот", "дох A", "пол A", "д/пол A", "дох B", "пол B", "д/пол B"),
        "-" * 88]
    for r in sorted(cand, key=lambda x: -x["a"]["ipf"])[:8] + [base]:
        L.append("%-22s %5.2f %9.0f %9.0f %8.2f %9.0f %9.0f %8.2f%s" % (
            r["name"], r["lot"], r["a"]["income"], r["a"]["floor"], r["a"]["ipf"],
            r["b"]["income"], r["b"]["floor"], r["b"]["ipf"],
            "  <- чемпион" if r["base"] else ""))
    L += ["-" * 88, ""]
    pick_all = max(cand, key=lambda r: r["a"]["ipf"])
    lines = [("ЛУЧШИЙ НА ПЕРВОЙ ПОЛОВИНЕ (любой лот)", pick_all)]
    if same:
        lines.append(("ЛУЧШИЙ НА ПЕРВОЙ ПОЛОВИНЕ ПРИ ТОМ ЖЕ ЛОТЕ",
                      max(same, key=lambda r: r["a"]["ipf"])))
    for title, w in lines:
        # НИЧЬЯ ОБЯЗАНА НАЗЫВАТЬСЯ НИЧЬЁЙ. 17.09 строгое сравнение объявило победой
        # 0.78 против 0.78 у GBPCHF: разница была в третьем знаке, а читатель видел
        # "лечение ВЫИГРАЛО". Полоса в 1% - не косметика, а честность вердикта.
        d = w["b"]["ipf"] - base["b"]["ipf"]
        lim = 0.01 * max(1e-9, abs(base["b"]["ipf"]))
        verdict = ("ВЫИГРАЛО" if d > lim else
                   "ПРОИГРАЛО" if d < -lim else "ВНИЧЬЮ (в пределах 1%)")
        L += ["%s: %s" % (title, w["name"]),
              "  первая половина: доход/пол %.2f против %.2f у чемпиона"
              % (w["a"]["ipf"], base["a"]["ipf"]),
              "  ВТОРАЯ (чужая): доход/пол %.3f против %.3f у чемпиона - лечение %s"
              % (w["b"]["ipf"], base["b"]["ipf"], verdict),
              "  доход %.0f -> %.0f, пол %.0f -> %.0f, сделок %d -> %d (вторая половина)"
              % (base["b"]["income"], w["b"]["income"], base["b"]["floor"],
                 w["b"]["floor"], base["b"]["trades"], w["b"]["trades"]),
              ""]
    better_a = sum(1 for r in cand if r["a"]["ipf"] > base["a"]["ipf"])
    better_b = sum(1 for r in cand if r["b"]["ipf"] > base["b"]["ipf"])
    # ДВА РАЗНЫХ ВОПРОСА, И ИХ НЕЛЬЗЯ ПУТАТЬ. "Сколько кандидатов лучше на ЧУЖОЙ
    # половине" - это про НАСЕЛЕНИЕ: плохо ли поставлена слабая сторона у чемпиона.
    # "Выиграл ли ОТОБРАННЫЙ" - это про ПРОЦЕДУРУ: ловит ли отбор этот выигрыш.
    # Ответы расходятся (17.09, EURCHF: население 16 из 24, а отбор проиграл).
    same_b = sum(1 for r in same if r["b"]["ipf"] > base["b"]["ipf"])
    L += ["кандидатов лучше чемпиона на ПЕРВОЙ половине: %d из %d" % (better_a, len(cand)),
          "кандидатов лучше чемпиона на ВТОРОЙ половине: %d из %d" % (better_b, len(cand)),
          "то же ПРИ ТОМ ЖЕ ЛОТЕ, вторая половина: %d из %d - это про НАСЕЛЕНИЕ "
          "(плохо ли поставлена слабая сторона), а не про отбор" % (same_b, len(same)),
          "",
          "ЧИТАТЬ ТАК: решает только строка 'ВТОРАЯ (чужая)'. Число первой половины -",
          "то самое, ради которого отбор и делается, и верить ему нельзя по построению."]
    return chr(10).join(L) + chr(10)


def render_sweep(symbol: str, side: str, rows: list) -> str:
    """Таблица свипа: деньги, пол, сделки, и ОТДЕЛЬНО класс лота.

    table:ok - это РАНЖИРОВКА кандидатов одного окна, а не сравнение двух рук по окнам;
    парного счёта здесь не бывает по построению. Числитель и знаменатель разложены,
    столбец сделок на месте, а сравнение с чемпионом считается ВНУТРИ класса лота.
    """
    base = next((r for r in rows if r["base"]), None)
    rows = [r for r in rows if r["base"] or not is_median_arm(r["name"])]
    L = ["ВРАЧ СТОРОНЫ (T-274): свип девяти полей СЛАБОЙ стороны при замороженной сильной",
         "нога %s, слабая сторона %s, кандидатов %d плюс чемпион"
         % (symbol, side, len([r for r in rows if not r["base"]])),
         "окно оптимизации: %s..%s - это ещё НЕ честный суд, а сито" % (DATE_FROM, DATE_TO),
         "",
         "%-22s %5s %7s %10s %9s %7s %8s %9s %8s" % (
             "кандидат", "лот", "сделок", "доход", "пол", "д/пол",
             "слаб.цикл", "слаб.эксп", "слаб.пол"),
         "-" * 100]
    for r in rows[:14]:
        L.append("%-22s %5.2f %7d %10.0f %9.0f %7.2f %8d %9.0f %8.0f%s" % (
            r["name"], r["lot"], r["trades"], r["income"], r["floor"], r["ipf"],
            r["weak_cycles"], r["weak_exposure"], r["weak_floor"],
            "  <- чемпион" if r["base"] else ""))
    L += ["-" * 100, ""]
    if base:
        same = [r for r in rows
                if not r["base"] and abs(r["lot"] - base["lot"]) < 1e-9]
        other = [r for r in rows if not r["base"] and r not in same]
        b_all = [r for r in rows if not r["base"] and r["ipf"] > base["ipf"]]
        b_same = [r for r in same if r["ipf"] > base["ipf"]]
        L += ["ЧЕМПИОН: доход %.0f, пол %.0f, доход/пол %.2f, лот %.2f, сделок %d"
              % (base["income"], base["floor"], base["ipf"], base["lot"], base["trades"]),
              "СЛАБАЯ СТОРОНА У ЧЕМПИОНА: циклов %d, экспозиция %.0f лот-часов, "
              "доход %.0f, пол %.0f"
              % (base["weak_cycles"], base["weak_exposure"], base["weak_income"],
                 base["weak_floor"]),
              "",
              "лучше чемпиона по доход/пол ВСЕГО: %d из %d" % (len(b_all), len(rows) - 1),
              "лучше чемпиона ПРИ ТОМ ЖЕ ЛОТЕ: %d из %d" % (len(b_same), len(same)),
              "кандидатов с ДРУГИМ лотом: %d - их сравнение с чемпионом мерит размер "
              "ставки, а не геометрию" % len(other)]
        if b_same:
            w = b_same[0]
            L += ["",
                  "ЛУЧШИЙ ПРИ ТОМ ЖЕ ЛОТЕ: %s - доход/пол %.2f против %.2f (+%.0f%%)"
                  % (w["name"], w["ipf"], base["ipf"],
                     100.0 * (w["ipf"] - base["ipf"]) / base["ipf"] if base["ipf"] else 0),
                  "  что сдвинулось: доход %.0f -> %.0f, пол %.0f -> %.0f, "
                  "сделок %d -> %d" % (base["income"], w["income"], base["floor"],
                                       w["floor"], base["trades"], w["trades"]),
                  "  слабая сторона: экспозиция %.0f -> %.0f лот-часов, доход %.0f -> %.0f"
                  % (base["weak_exposure"], w["weak_exposure"],
                     base["weak_income"], w["weak_income"])]
    L += ["",
          "ЧИТАТЬ ТАК: это отбор на окне оптимизации. Число, которому можно верить,",
          "даёт честный суд (отбор на одной половине, показ на другой); здесь его нет."]
    return chr(10).join(L) + chr(10)


def summary_rows(root: str = ROOT) -> list:
    """Свод по всем ногам, у которых есть и сито, и честный суд.

    Пункт 3 приёмки T-274 требует назвать ЧИСЛОМ, что дало лечение каждой ноге:
    доход/пол, экспозицию слабой стороны и пол - до и после. Собирать это глазами по
    десяти файлам - ровно та ручная работа, которую устав велит превращать в код.
    """
    import json as _json
    out = []
    for p in sorted(glob.glob(os.path.join(root, "docs", "reports",
                                           "T274_sweep_*.json"))):
        try:
            sw = _json.load(io.open(p, encoding="utf-8"))
        except Exception:                                      # noqa: BLE001
            continue
        sym, side = sw.get("symbol"), sw.get("side")
        hp = os.path.join(root, "docs", "reports",
                          "T274_half_%s_%s.json" % (sym, side))
        if not os.path.exists(hp):
            continue
        hf = _json.load(io.open(hp, encoding="utf-8"))
        base = next((r for r in sw["rows"] if r["base"]), None)
        hbase = next((r for r in hf["rows"] if r["base"]), None)
        if not base or not hbase:
            continue
        same = [r for r in sw["rows"]
                if not r["base"] and not is_median_arm(r["name"])
                and abs(r["lot"] - base["lot"]) < 1e-9]
        hsame = [r for r in hf["rows"]
                 if not r["base"] and not is_median_arm(r["name"])
                 and abs(r["lot"] - base["lot"]) < 1e-9]
        if not hsame:
            continue
        pick = max(hsame, key=lambda r: r["a"]["ipf"])
        best_sito = max(same, key=lambda r: r["ipf"]) if same else base
        pop = sum(1 for r in hsame if r["b"]["ipf"] > hbase["b"]["ipf"])
        d = pick["b"]["ipf"] - hbase["b"]["ipf"]
        lim = 0.01 * max(1e-9, abs(hbase["b"]["ipf"]))
        out.append({
            "symbol": sym, "side": side, "lot": base["lot"],
            "ipf_base": base["ipf"], "ipf_sito": best_sito["ipf"],
            "sito_better": sum(1 for r in same if r["ipf"] > base["ipf"]),
            "sito_n": len(same),
            "weak_exposure_base": base["weak_exposure"],
            "weak_exposure_pick": next(
                (r["weak_exposure"] for r in sw["rows"] if r["name"] == pick["name"]),
                0.0),
            "weak_floor_base": base["weak_floor"],
            "weak_floor_pick": next(
                (r["weak_floor"] for r in sw["rows"] if r["name"] == pick["name"]),
                0.0),
            "floor_base": base["floor"],
            "trades_base": base["trades"],
            "trades_pick": next(
                (r["trades"] for r in sw["rows"] if r["name"] == pick["name"]), 0),
            "half_base": hbase["b"]["ipf"], "half_pick": pick["b"]["ipf"],
            "verdict": ("выиграло" if d > lim else
                        "проиграло" if d < -lim else "вничью"),
            "pop_better": pop, "pop_n": len(hsame)})
    return out


def median_config(symbol: str, side: str, pick: str = "top", seed: int = 42,
                  profile: str = "robo", padded: bool = True) -> tuple:
    """Построчная МЕДИАНА девяти полей по подмножеству кандидатов свипа.

    ЗАЧЕМ ЭТОТ ОПЫТ. Свип 17.09 показал две вещи сразу: у трёх ног из пяти слабая
    сторона поставлена НЕ ЛУЧШЕ ЖРЕБИЯ (население кандидатов бьёт чемпиона на чужой
    половине в 5-8 случаях из 10-14), и при этом ОТБОР лучшего по своей половине
    проигрывает на чужой почти всегда. То есть пространство хорошее, а выбор плохой.
    Самый сильный результат проекта говорит ровно это же с другой стороны: T-152 -
    построчная медиана геометрии переносимых чемпионов бьёт пер-парных чемпионов в
    151 фолде из 234. Значит надо не ВЫБИРАТЬ, а УСРЕДНЯТЬ.

    ТРИ РУКИ И ЗАЧЕМ КАЖДАЯ:
      top  - медиана лучшей половины по ПЕРВОЙ половине окна. Это и есть предложение;
      rand - медиана СЛУЧАЙНОЙ половины. Контроль, отделяющий "усреднение помогает"
             от "ранжирование несёт сигнал": если top не лучше rand, ранг не при чём,
             а работает сам факт усреднения (или не работает ничего);
      same - медиана лучшей половины ТОЛЬКО среди кандидатов класса лота чемпиона.

    ЛОТ ЗАМОРОЖЕН НА ЧЕМПИОНСКОМ во всех трёх руках: границы поиска 0.01..0.02 при
    шаге лестницы 0.01 делают медиану лота монеткой между одинарной и двойной
    ставкой, а сравнение ставок разного размера - не сравнение геометрии (T-318).
    """
    import random as _rnd
    from python_bridge.search_space import _dataclass_field_type
    rows = judge_half(symbol, side, seed, profile, padded)
    cfgs = configs_for(symbol, side, seed, profile, padded)
    base = next((r for r in rows if r["base"]), None)
    # МЕДИАННЫЕ РУКИ - НЕ КАНДИДАТЫ, И ЗДЕСЬ ЭТО ВАЖНЕЕ, ЧЕМ В ОТЧЁТЕ: строя медиану
    # из набора, куда попали прошлые медианы, я усреднял бы собственный вывод и
    # называл это данными. Поймано мини-прогоном 17.09 по строке "взято 13 из 27".
    cand = [r for r in rows if not r["base"] and not is_median_arm(r["name"])]
    if not base or len(cand) < 4:
        return {}, {}
    bcfg = cfgs.get(base["name"]) or {}
    if pick == "same":
        cand = [r for r in cand if abs(r["lot"] - base["lot"]) < 1e-9] or cand
    order = sorted(cand, key=lambda r: -r["a"]["ipf"])
    half = max(2, len(order) // 2)
    if pick == "rand":
        rr = _rnd.Random(seed + 7)
        chosen = rr.sample(cand, half)
    elif pick == "all":
        # НЕ ОТБИРАТЬ ВОВСЕ. Достраивает опыт до полного: без этой руки нельзя
        # сказать, выигрывает ли усреднение само по себе или только в сравнении с
        # плохим отбором. Случайная половина - несмещённая подвыборка из всех,
        # значит "все" отличаются от неё только меньшей дисперсией.
        chosen = list(cand)
    else:
        chosen = order[:half]
    fields = [f % side for f in SIDE_FIELDS]
    out = dict(bcfg)
    used = []
    for f in fields:
        vals = [cfgs[r["name"]][f] for r in chosen
                if r["name"] in cfgs and f in cfgs[r["name"]]]
        if not vals:
            continue
        vals = sorted(float(v) for v in vals)
        med = vals[len(vals) // 2] if len(vals) % 2 else (
            0.5 * (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]))
        try:
            if _dataclass_field_type(f) is int:
                med = int(round(med))
        except Exception:                                      # noqa: BLE001
            pass
        out[f] = med
        used.append(f)
    # ЛОТ ВОЗВРАЩАЕТСЯ ЧЕМПИОНСКИЙ - см. докстринг: ставка не рычаг этого опыта.
    lotf = "lots_base_%s" % side
    if lotf in bcfg:
        out[lotf] = bcfg[lotf]
    meta = {"pick": pick, "n_taken": len(chosen), "n_cand": len(cand),
            "fields": used, "base_name": base["name"]}
    return out, meta


def run_medians(symbol: str, side: str, profile: str = "robo",
                remote_max_workers: int = 8, seed: int = 42,
                slot_override: float = 0.0, local: bool = False) -> tuple:
    """Три медианные руки ОДНИМ заданием, в тот же каталог, что и свип."""
    from python_bridge.study import dispatch_configs
    import t215_realmoney as rm
    rm.set_profile(profile)
    jobs, metas = {}, {}
    for pick in ("top", "rand", "same", "all"):
        cfg, meta = median_config(symbol, side, pick, seed, profile)
        if not cfg:
            continue
        nm = "%s_%s_med_%s" % (symbol.lower(), side, pick)
        jobs[nm] = cfg
        metas[nm] = meta
    if not jobs:
        return {}, {"нет": "кандидатов свипа не хватает"}
    print("[T-274] медианные руки %s:%s - %s" % (
        symbol, side, ", ".join("%s (взято %d из %d)"
                                % (m["pick"], m["n_taken"], m["n_cand"])
                                for m in metas.values())), flush=True)
    cat = catalog_sweep(symbol, side, profile)
    res, fail = dispatch_configs(
        "t274_side_median", jobs, symbol.upper(), DATE_FROM, DATE_TO,
        rm.flags_for("realmoney", DEPOSIT), cat,
        mem_per_worker_mb=(slot_override or slot_mb(symbol)),
        remote_max_workers=(0 if local else remote_max_workers),
        # ЛОКАЛЬНО - ПОТОМУ ЧТО ПОТОЛОК ГРУППЫ НА ФЕРМЕ НЕ ПОДНИМАЕТСЯ ВЫШЕ ~11.75 ГБ
        # (замер 17.09: запрос 22 000 МБ дал именно столько, а медианной руке нужно
        # больше - построчная медиана может дать тесный шаг и тесный тейк разом, и
        # число циклов множится). На машине памяти больше и cgroup нет; цена -
        # одно ядро и очередь по одному заданию.
        local_per_worker_gb=(20.0 if local else 3.0), job_timeout=21600,
        # ЕДИНСТВЕННОЕ МЕСТО ДРАЙВЕРА, ГДЕ МЕСТНЫЙ ПОЛК ЗАКОНЕН, И ОН ЗАДАН ЧИСЛОМ, А НЕ
        # ОСТАВЛЕН НА УСМОТРЕНИЕ ПРИБОРА (T-333). С --local ферма этой руке отказывает
        # по построению - потолок группы ~11.75 ГБ ниже её аппетита (см. комментарий
        # выше), - поэтому единица: ровно один воркер, очередь по одному заданию, и это
        # та самая цена, которая названа строкой выше. Без --local дома НОЛЬ.
        # ПОЧЕМУ ЧИСЛО, А НЕ УМОЛЧАНИЕ: местный полк считается вызовом
        # _size_local_workers по СВОБОДНОЙ памяти, и КАЖДЫЙ клиент подачи считает его ЗА
        # СЕБЯ, не видя соседей; при умолчании cap=8 и цене 20 ГБ на воркер пустая
        # машина выдала бы две-три медианные руки разом. Стоящий рядом
        # allow_local_fallback этого НЕ решает ни в какую сторону: он про случай, когда
        # фермы НЕТ, и проверяется ПОЗЖЕ, чем посчитан полк. 17.09 пять подач,
        # стартовавших с разницей в три секунды, увидели одну и ту же пустую машину и
        # взяли по семь слотов: 16 воркеров на 37 ГБ, а шедший рядом годовой прогон
        # получил 11 процессорных минут за 40 календарных - был задушен вчетверо. 18.09
        # то же повторилось на ОДНОЙ подаче: семь воркеров при потолке четыре, и снимали
        # их руками.
        local_cap=(1 if local else 0),
        allow_local_fallback=bool(local))
    import t294_live_passport_run as _T294
    for nm, cfg in jobs.items():
        if nm in (fail or {}):
            continue
        try:
            _T294.stamp_config(cat, nm, cfg, symbol.upper())
        except Exception as exc:                               # noqa: BLE001
            print("[T-274] конфиг не вписан в %s (%s)" % (nm, str(exc)[:80]), flush=True)
    return res or {}, fail or {}


def rank_signal(symbol: str, side: str, seed: int = 42, profile: str = "robo",
                padded: bool = True) -> dict:
    """Пригодность ранжирования кандидатов свипа - ОБЩИМ прибором, а не своей копией.

    Формула живёт в scripts/rank_signal.py: две копии одной меры разъезжаются молча,
    и тогда один драйвер разрешает отбор, который другой запрещает. Здесь только
    подготовка пар (метрика на отборочной половине, метрика на судебной).
    Медианные руки исключены: они построены ИЗ кандидатов и кандидатами не являются.
    """
    import rank_signal as RS
    rows = [r for r in judge_half(symbol, side, seed, profile, padded)
            if not r["base"] and not is_median_arm(r["name"])]
    if len(rows) < 4:
        return {}
    r = RS.signal([x["a"]["ipf"] for x in rows], [x["b"]["ipf"] for x in rows],
                  "%s:%s" % (symbol, side))
    r["symbol"], r["side"] = symbol, side
    return r


def render_signal(rows: list) -> str:
    """table:ok - таблица ОПИСАТЕЛЬНАЯ про свойство корпуса, а не сравнение двух рук;
    парного счёта у неё не бывает. Сделок здесь нет намеренно: это не результат
    прогона, а мера пригодности ранжирования, считанная по уже готовым карточкам."""
    L = ["СКОЛЬКО СИГНАЛА В РАНЖИРОВАНИИ (T-274, шаг ПЕРЕД отбором)",
         "rho - переносится ли порядок кандидатов с первой половины на вторую",
         "drift/spread - цена переноса против разброса между кандидатами",
         "",
         "%-8s %5s %6s %9s %8s %8s  %s" % (
             "нога", "стор", "канд", "rho", "spread", "drift", "вердикт"),
         "-" * 74]
    for r in rows:
        L.append("%-8s %5s %6d %+9.3f %8.3f %8.3f  %s" % (
            r["symbol"], r["side"], r["n"], r["rho"], r["spread"], r["drift"],
            r["verdict"]))
    L += ["-" * 74, ""]
    bad = [r for r in rows if not r.get("allowed")]
    L += ["РАНЖИРОВАТЬ НЕЛЬЗЯ на %d ногах из %d" % (len(bad), len(rows)),
          "",
          "ЧИТАТЬ ТАК: это шаг ПЕРЕД отбором, а не после. Если порядок кандидатов не",
          "переносится (rho около нуля) или цена переноса больше разброса между ними",
          "(drift >= spread), то верх списка набран ошибкой измерения, и ранжировать",
          "нельзя - вершину не брать, остаётся действующий конфиг (усреднение набора замером 17.09 не подтвердилось)."]
    return chr(10).join(L) + chr(10)


def render_medians(symbol: str, side: str, rows: list) -> str:
    """Три медианные руки против чемпиона НА ЧУЖОЙ ПОЛОВИНЕ.

    table:ok - таблица парная по построению: каждая рука судится против ТОГО ЖЕ
    чемпиона на ТОЙ ЖЕ второй половине окна; сделки на месте, числитель и
    знаменатель разложены.
    """
    base = next((r for r in rows if r["base"]), None)
    med = {r["name"].rsplit("_", 1)[-1]: r for r in rows if "_med_" in r["name"]}
    best_pick = max((r for r in rows if not r["base"] and "_med_" not in r["name"]),
                    key=lambda r: r["a"]["ipf"], default=None)
    L = ["МЕДИАНА ВМЕСТО ВЫБОРА (T-274 x T-152): нога %s, слабая сторона %s"
         % (symbol, side),
         "отбор идёт по ПЕРВОЙ половине окна, числа - на ВТОРОЙ",
         "",
         "%-14s %5s %9s %9s %8s %9s %9s %8s %8s" % (
             "рука", "лот", "дох A", "пол A", "д/пол A", "дох B", "пол B",
             "д/пол B", "сделок B"),
         "-" * 92]
    def _row(tag, r):
        if not r:
            return
        L.append("%-14s %5.2f %9.0f %9.0f %8.2f %9.0f %9.0f %8.3f %8d" % (
            tag, r["lot"], r["a"]["income"], r["a"]["floor"], r["a"]["ipf"],
            r["b"]["income"], r["b"]["floor"], r["b"]["ipf"], r["b"]["trades"]))
    _row("чемпион", base)
    _row("медиана top", med.get("top"))
    _row("медиана rand", med.get("rand"))
    _row("медиана same", med.get("same"))
    _row("медиана всех", med.get("all"))
    _row("лучший выбор", best_pick)
    L += ["-" * 92, ""]
    if base:
        lim = 0.01 * max(1e-9, abs(base["b"]["ipf"]))
        for tag, key in (("top", "top"), ("rand", "rand"), ("same", "same"),
                         ("all", "all")):
            r = med.get(key)
            if not r:
                continue
            d = r["b"]["ipf"] - base["b"]["ipf"]
            L.append("медиана %-5s против чемпиона на ЧУЖОЙ половине: %.3f против "
                     "%.3f - %s" % (tag, r["b"]["ipf"], base["b"]["ipf"],
                                    "ВЫИГРАЛА" if d > lim else
                                    "проиграла" if d < -lim else
                                    "вничью (в пределах 1%)"))
        t, rd = med.get("top"), med.get("rand")
        if t and rd:
            dd = t["b"]["ipf"] - rd["b"]["ipf"]
            # НАПРАВЛЕНИЕ РАЗНИЦЫ - ЧАСТЬ ВЕРДИКТА, А НЕ ПОДРОБНОСТЬ. top ХУЖЕ rand
            # это не "сигнал", а АНТИСИГНАЛ: отбор лучших по своей половине делает
            # состав хуже на чужой. Первая редакция звала сигналом оба случая
            # (поймано 17.09 на EURCHF, где top 1.096 против rand 1.160).
            lim2 = 0.01 * max(1e-9, abs(rd["b"]["ipf"]))
            verdict2 = ("ранг несёт сигнал" if dd > lim2 else
                        "ранг несёт АНТИСИГНАЛ: отбор по своей половине делает хуже "
                        "на чужой" if dd < -lim2 else
                        "ранг сигнала НЕ несёт, работает само усреднение")
            L += ["",
                  "КОНТРОЛЬ, РАДИ КОТОРОГО ОПЫТ И СТАВИЛСЯ: top против rand на чужой "
                  "половине %.3f против %.3f - %s." % (
                      t["b"]["ipf"], rd["b"]["ipf"], verdict2),
                  "Если top не лучше rand, отбор по своей половине не при чём, и",
                  "медиана - это просто центр коробки поиска, а не умный конфиг."]
    return chr(10).join(L) + chr(10)


def medians_summary(pairs, seed: int = 42, profile: str = "robo",
                    padded: bool = True) -> list:
    """Одна строка на ногу: чемпион, отобранный лучшим и четыре медианные руки."""
    out = []
    for sym, side in pairs:
        rows = judge_half(sym.upper(), side.lower(), seed, profile, padded)
        if not rows:
            continue
        base = next((r for r in rows if r["base"]), None)
        med = {r["name"].rsplit("_", 1)[-1]: r for r in rows if "_med_" in r["name"]}
        cand = [r for r in rows if not r["base"] and not is_median_arm(r["name"])]
        same = [r for r in cand if base and abs(r["lot"] - base["lot"]) < 1e-9]
        pick = max(same or cand, key=lambda r: r["a"]["ipf"]) if cand else None
        sig = rank_signal(sym.upper(), side.lower(), seed, profile, padded)
        out.append({
            "symbol": sym.upper(), "side": side.lower(),
            "base": base["b"]["ipf"] if base else None,
            "pick": pick["b"]["ipf"] if pick else None,
            "top": med.get("top", {}).get("b", {}).get("ipf"),
            "rand": med.get("rand", {}).get("b", {}).get("ipf"),
            "same": med.get("same", {}).get("b", {}).get("ipf"),
            "all": med.get("all", {}).get("b", {}).get("ipf"),
            "rho": sig.get("rho"), "ratio": sig.get("ratio"),
            "rank_ok": bool(sig.get("allowed")),
            "trades_base": base["b"]["trades"] if base else 0,
            "trades_all": med.get("all", {}).get("b", {}).get("trades", 0)})
    return out


def fair_check(symbol: str, side: str, seed: int = 42, profile: str = "robo",
               padded: bool = True) -> dict:
    """ЧЕСТНЫЙ СУД ЛЕЧЕНИЯ И ЗАМЕР ЗАГРЯЗНЕНИЯ КОМПАРАТОРА - без единого прогона.

    ЗАЧЕМ. Чемпион выбран паспортной кампанией на ПОЛНОМ окне, значит его число на
    любой половине in-sample, и вердикт "лечение проиграло чемпиону" смещён в пользу
    чемпиона. Переизбрать чемпиона честно стоило бы 500 прогонов (100 конфигов пула
    на пять ног), но размер смещения меряется даром:

      РАНГ ЧЕМПИОНА среди 25 кандидатов (он сам плюс 24 варианта) на ПЕРВОЙ половине
      и на ВТОРОЙ. Если он высок на обеих - выбор кампании держится и без второй
      половины, загрязнение мало. Если он середина на первой и верх на второй -
      преимущество куплено знанием судимой половины, и это число, а не рассуждение.

    И ЛЕЧЕНИЕ СУДИТСЯ В ОБЕ СТОРОНЫ: отбор на первой половине с судом на второй И
    отбор на второй с судом на первой. Загрязнение чемпиона симметрично по половинам,
    поэтому сравнение двух направлений от него не зависит.

    Сравнение всегда внутри класса лота чемпиона: иначе мерится размер ставки.
    """
    rows = judge_half(symbol, side, seed, profile, padded)
    base = next((r for r in rows if r["base"]), None)
    cand = [r for r in rows if not r["base"] and not is_median_arm(r["name"])]
    if not base or len(cand) < 4:
        return {}
    same = [r for r in cand if abs(r["lot"] - base["lot"]) < 1e-9]
    pool = same + [base]
    n = len(pool)

    def _rank_of(row, half):
        """1 - лучший. Ранг ЧЕМПИОНА среди всех кандидатов своего класса лота."""
        v = sorted((x[half]["ipf"] for x in pool), reverse=True)
        return 1 + v.index(row[half]["ipf"])

    out = {"symbol": symbol, "side": side, "n_pool": n,
           "champ_rank_a": _rank_of(base, "a"), "champ_rank_b": _rank_of(base, "b"),
           "champ_a": base["a"]["ipf"], "champ_b": base["b"]["ipf"]}
    for src, dst, tag in (("a", "b", "forward"), ("b", "a", "back")):
        pick = max(same, key=lambda r: r[src]["ipf"])
        d = pick[dst]["ipf"] - base[dst]["ipf"]
        lim = 0.01 * max(1e-9, abs(base[dst]["ipf"]))
        out[tag] = {"pick": pick["name"], "pick_src": pick[src]["ipf"],
                    "pick_dst": pick[dst]["ipf"], "base_dst": base[dst]["ipf"],
                    "verdict": ("выиграло" if d > lim else
                                "проиграло" if d < -lim else "вничью")}
    return out


def render_fair(rows: list) -> str:
    """table:ok - счёт ПАРНЫЙ: каждая рука против ТОГО ЖЕ чемпиона на ТОЙ ЖЕ судимой
    половине; обе стороны разреза в одной таблице, что и есть требование правила.
    Столбец сделок вынесен в поноговые отчёты - здесь мера смещения, а не денег."""
    L = ["ЛЕЧЕНИЕ ПРОТИВ ЧЕМПИОНА В ОБЕ СТОРОНЫ И ЗАМЕР ЗАГРЯЗНЕНИЯ КОМПАРАТОРА",
         "чемпион выбран на ПОЛНОМ окне, поэтому его ранг на половинах и есть мера",
         "того, насколько его преимущество куплено знанием судимой половины",
         "",
         "%-8s %6s %9s %9s %11s %11s" % (
             "нога", "пул", "ранг чемп A", "ранг чемп B", "отбор A -> B",
             "отбор B -> A"),
         "-" * 74]
    for r in rows:
        L.append("%-8s %6d %9s %9s %11s %11s" % (
            r["symbol"], r["n_pool"],
            "%d из %d" % (r["champ_rank_a"], r["n_pool"]),
            "%d из %d" % (r["champ_rank_b"], r["n_pool"]),
            r["forward"]["verdict"], r["back"]["verdict"]))
    L += ["-" * 74, ""]
    for r in rows:
        L.append("%-8s A->B: %.3f против %.3f | B->A: %.3f против %.3f" % (
            r["symbol"], r["forward"]["pick_dst"], r["forward"]["base_dst"],
            r["back"]["pick_dst"], r["back"]["base_dst"]))
    up = sum(1 for r in rows if r["champ_rank_b"] < r["champ_rank_a"])
    fw = sum(1 for r in rows if r["forward"]["verdict"] == "выиграло")
    bk = sum(1 for r in rows if r["back"]["verdict"] == "выиграло")
    L += ["",
          "ЛЕЧЕНИЕ ВЫИГРАЛО: вперёд (отбор A, суд B) %d из %d; назад (отбор B, суд A) "
          "%d из %d" % (fw, len(rows), bk, len(rows)),
          "ЧЕМПИОН СТОИТ ВЫШЕ НА СУДИМОЙ ПОЛОВИНЕ, чем на отборочной: %d ног из %d"
          % (up, len(rows)),
          "",
          "ЧИТАТЬ ТАК: если ранг чемпиона высок на ОБЕИХ половинах, выбор кампании",
          "держится и без судимой половины - загрязнение мало, и вердикт лечения",
          "можно читать как есть. Если ранг на судимой половине систематически выше,",
          "преимущество чемпиона куплено знанием этой половины, и проигрыш лечения",
          "ему - не доказательство негодности лечения."]
    return chr(10).join(L) + chr(10)


def render_medians_summary(rows: list) -> str:
    """ИТОГ ОПЫТА "МЕДИАНА ВМЕСТО ВЫБОРА" ОДНОЙ ТАБЛИЦЕЙ.

    table:ok - счёт ПАРНЫЙ по построению: каждая рука судится против ТОГО ЖЕ чемпиона
    на ТОЙ ЖЕ чужой половине одной ноги; сделки вынесены отдельной колонкой, а
    числитель и знаменатель уже свёрнуты в доход/пол, разложение стоит в поноговых
    отчётах T274_medians_*.txt.
    """
    L = ["МЕДИАНА ВМЕСТО ВЫБОРА (T-274 x T-152): итог по пяти ногам",
         "все числа - доход/пол на ЧУЖОЙ половине окна, лента со спредом книги",
         "отбор и медианы строятся ТОЛЬКО по первой половине",
         "",
         "%-8s %8s %8s %8s %8s %8s %8s %8s %7s" % (
             "нога", "чемпион", "выбор", "мед top", "мед rand", "мед same",
             "мед всех", "rho", "ранг"),
         "-" * 84]
    def _f(v):
        return ("%8.3f" % v) if isinstance(v, (int, float)) else "%8s" % "-"
    for r in rows:
        L.append("%-8s %s %s %s %s %s %s %+8.3f %7s" % (
            r["symbol"], _f(r["base"]), _f(r["pick"]), _f(r["top"]), _f(r["rand"]),
            _f(r["same"]), _f(r["all"]), r["rho"] or 0.0,
            "можно" if r["rank_ok"] else "НЕЛЬЗЯ"))
    L += ["-" * 84, ""]

    def _cnt(key, ref):
        n = 0
        for r in rows:
            a, b = r.get(key), r.get(ref)
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                if a - b > 0.01 * max(1e-9, abs(b)):
                    n += 1
        return n
    tot = len(rows)
    L += ["СЧЁТ ПРОТИВ ЧЕМПИОНА (побед из %d): выбор %d, мед top %d, мед rand %d, "
          "мед same %d, мед всех %d" % (
              tot, _cnt("pick", "base"), _cnt("top", "base"), _cnt("rand", "base"),
              _cnt("same", "base"), _cnt("all", "base")),
          "СЧЁТ ПРОТИВ МЕДИАНЫ ВСЕХ (побед из %d): выбор %d, мед top %d, мед rand %d"
          % (tot, _cnt("pick", "all"), _cnt("top", "all"), _cnt("rand", "all")),
          "МЕДИАНА ВСЕХ ПРОТИВ МЕДИАНЫ ЛУЧШЕЙ ПОЛОВИНЫ: %d побед из %d"
          % (_cnt("all", "top"), tot),
          ""]
    ok = [r for r in rows if r["rank_ok"]]
    L += ["ГДЕ ПРЕДПРОВЕРКА РАЗРЕШАЛА РАНЖИРОВАТЬ: %s"
          % (", ".join(r["symbol"] for r in ok) or "нигде"),
          "",
          "ЧИТАТЬ ТАК: колонка 'выбор' - это то, как лаборатория работала раньше:",
          "взять лучшего по своей половине. Колонка 'мед всех' - не отбирать вовсе.",
          "Если вторая не хуже первой, шаг отбора не нужен, а вреден."]
    return chr(10).join(L) + chr(10)


def render_summary(rows: list) -> str:
    """table:ok - таблица поноговая и ПАРНАЯ по построению: у каждой ноги лечение
    судится против её же чемпиона на одной и той же чужой половине. Столбец сделок
    на месте, числитель и знаменатель разложены столбцами дохода и пола."""
    L = ["ВРАЧ СТОРОНЫ (T-274): СВОД ПО НОГАМ - лечение против чемпиона",
         "лечение = свип девяти полей СЛАБОЙ стороны при замороженной сильной,",
         "сравнение ВСЕГДА внутри одного класса лота (иначе мерится размер ставки)",
         "",
         "%-8s %5s %5s %8s %9s %9s %9s %9s %10s" % (
             "нога", "стор", "лот", "д/пол", "сито луч", "чужая чем",
             "чужая леч", "вердикт", "население"),
         "-" * 92]
    for r in rows:
        L.append("%-8s %5s %5.2f %8.2f %9.2f %9.3f %9.3f %9s %6d из %-3d" % (
            r["symbol"], r["side"], r["lot"], r["ipf_base"], r["ipf_sito"],
            r["half_base"], r["half_pick"], r["verdict"],
            r["pop_better"], r["pop_n"]))
    L += ["-" * 92, "",
          "СЛАБАЯ СТОРОНА: экспозиция и пол ДО и ПОСЛЕ лечения (лот-часы и деньги)",
          "%-8s %11s %11s %10s %10s %9s %9s" % (
              "нога", "эксп до", "эксп после", "пол до", "пол после",
              "сделок до", "после"),
          "-" * 76]
    for r in rows:
        L.append("%-8s %11.0f %11.0f %10.0f %10.0f %9d %9d" % (
            r["symbol"], r["weak_exposure_base"], r["weak_exposure_pick"],
            r["weak_floor_base"], r["weak_floor_pick"],
            r["trades_base"], r["trades_pick"]))
    L += ["-" * 76, ""]
    won = [r for r in rows if r["verdict"] == "выиграло"]
    tie = [r for r in rows if r["verdict"] == "вничью"]
    L += ["ЛЕЧЕНИЕ ВЫИГРАЛО НА ЧУЖОЙ ПОЛОВИНЕ: %d ног из %d (%s); вничью %d"
          % (len(won), len(rows), ", ".join(r["symbol"] for r in won) or "никаких",
             len(tie)),
          "",
          "ДВА РАЗНЫХ ВОПРОСА, И ОТВЕТЫ РАСХОДЯТСЯ:",
          "  'население' - сколько кандидатов лучше чемпиона на ЧУЖОЙ половине при том",
          "  же лоте. Это про то, ПЛОХО ЛИ ПОСТАВЛЕНА слабая сторона у чемпиона.",
          "  'вердикт' - выиграл ли ОТОБРАННЫЙ на своей половине. Это про ПРОЦЕДУРУ.",
          "  Нога, у которой население около половины, а отбор проигрывает, говорит:",
          "  сторона поставлена не лучше жребия, но поймать это отбором нельзя."]
    return chr(10).join(L) + chr(10)


def stability(symbol: str, step: int = 10, profile: str = "robo") -> dict:
    """ЦЕЛЬНАЯ ХАРАКТЕРИСТИКА ТИКЕРА ИЛИ СВОЙСТВО ПЕРИОДА? (вопрос оператора 11.09)

    Выключать сторону по одному четырёхлетнему окну - ровно тот приём, за который проект
    уже платил: решение принято там же, где измерено. Но у нас есть 1 141 холодный старт
    марафона, каждый на 12 месяцев. Если виноватая сторона одна и та же почти во всех
    окнах - это свойство ПАРЫ, и выключение не подгонка. Если она скачет - свойство
    ПЕРИОДА, и выключение заметает мусор под ковёр.

    Берётся каждый step-й старт: соседние окна перекрываются на 364 дня из 365, и
    считать их все - значит считать одно и то же.

    Меряются ДВЕ вещи по отдельности, потому что они расходятся (T-266 п.5): какая
    сторона СЛАБАЯ по доходу и какая несёт ПОЛ."""
    import t260_daily_runner as dr
    from python_bridge.catalog import cardfile
    # ПРОФИЛЬ - ПАРАМЕТР ВСЕГО ПУТИ (урок 12.09): без него проверка устойчивости шла по
    # БЕССПРЕДОВЫМ карточкам robo, хотя торгуем на центе. Вывод «слабая сторона - свойство
    # тикера» от этого не обязан меняться (речь о ленте, а не об издержках), но проверять
    # его надо на том профиле, на котором принимают решение.
    cat = dr.catalog_dir(symbol, profile)
    paths = sorted(glob.glob(os.path.join(cat, "d*.json")) +
                   glob.glob(os.path.join(cat, "d*.json.gz")))[::max(1, int(step))]
    weak_hits, floor_hits, n = {"buy": 0, "sell": 0}, {"buy": 0, "sell": 0}, 0
    for p in paths:
        try:
            sd = sides(cardfile.read_json(p))
        except Exception:                                      # noqa: BLE001
            continue
        if not sd or not any(x["cycles"] for x in sd.values()):
            continue
        n += 1
        lo = min(sd, key=lambda k: sd[k]["income"])
        weak_hits[lo] += 1
        floor_hits[max(sd, key=lambda k: sd[k]["floor"])] += 1
    if not n:
        return {}
    wside = max(weak_hits, key=lambda k: weak_hits[k])
    fside = max(floor_hits, key=lambda k: floor_hits[k])
    return {"symbol": symbol, "windows": n,
            "weak_side": wside, "weak_share": weak_hits[wside] / n,
            "floor_side": fside, "floor_share": floor_hits[fside] / n}


def supervisor_configs(symbols=None) -> dict:
    """{symbol: SupervisorConfig} чемпионов - вход переоптимизатора.

    Штатный CLI reoptimize_black_sheep.py берёт конфиги из индекса RunCatalog по
    run_id, а у паспортных чемпионов id короткий и лежит в другом месте - поэтому
    собираем прямо из карточек тем же путём, что и остальные приборы смены."""
    from python_bridge.catalog import cardfile
    from python_bridge.config import SupervisorConfig
    from t215_realmoney import champion_of
    from t268_mutual_aid import load_legs
    fields = SupervisorConfig.__dataclass_fields__
    out = {}
    for sym in sorted(symbols or load_legs()):
        eff = champion_of(sym)
        if not eff or not eff.get("source"):
            continue
        cfg = cardfile.read_json(cardfile.resolve(eff["source"]))["config"]
        kw = {k: v for k, v in cfg.items() if k in fields}
        kw["symbol"] = sym
        out[sym] = SupervisorConfig(**kw)
    return out


def reopt(symbol: str, side: str, trials: int = 30, deposit: float = DEPOSIT,
          seed: int = 42) -> dict:
    """Односторонняя переоптимизация: крутим девять полей ОДНОЙ стороны.

    Сильная сторона и все остальные ноги держатся намертво - переоптимизатор так и
    устроен, и судит он по метрикам КОРЗИНЫ целиком, а не одной ноги. Это ровно та
    целевая функция, к которой пришла смена 11.09 (T-272)."""
    import datetime as _dt
    from python_bridge.black_sheep_reopt import reoptimize_black_sheep
    cfgs = supervisor_configs()
    if symbol not in cfgs:
        raise SystemExit("нет конфига чемпиона для %s" % symbol)
    fields = tuple(prescribe(symbol, side)["tune"])
    return reoptimize_black_sheep(
        cfgs, symbol,
        _dt.datetime.fromisoformat(DATE_FROM), _dt.datetime.fromisoformat(DATE_TO),
        n_trials=int(trials), active_fields=fields, deposit=deposit,
        stop_out_level_percent=50.0, seed=seed)


def render(rows: list) -> str:
    from provenance import stamp
    ok = sum(1 for r in rows if r.get("sides"))
    L = ["ВРАЧ СТОРОНЫ (T-274): кто слаб на сторону и чем именно",
         "экспозиция - настоящие лот-часы из lot_seconds цикла, не прокси через маржу",
         stamp(profile=PROFILE_USED[0] or "robo",
               units={"ног с карточкой": ok, "ног всего": len(rows)},
               source="четырёхлетние карточки T215"),
         "",
         "%-8s %-5s %7s %10s %10s %9s %8s %7s" % (
             "нога", "стор", "циклов", "доход", "лот-часы", "на лот-час", "пол", "доля")]
    for r in rows:
        if not r.get("sides"):
            L.append("%-8s  карточки нет" % r["symbol"])
            continue
        for name in ("buy", "sell"):
            s, d = r["sides"][name], r["verdict"]["detail"][name]
            mark = " <<<" if r["verdict"].get("weak") == name else ""
            L.append("%-8s %-5s %7d %10.0f %10.0f %9.2f %8.0f %6.0f%%%s" % (
                r["symbol"] if name == "buy" else "", name, s["cycles"], s["income"],
                s["exposure"], d["per_lot_hour"], s["floor"],
                100 * d["income_share"], mark))
        v = r["verdict"]
        if v.get("weak"):
            L.append("%-8s  -> %s %s; пол несёт %s" % (
                "", v["weak"], v["why"], v["floor_side"]))
        else:
            L.append("%-8s  -> обе стороны в деле" % "")
    offs = []
    for r in rows:
        v = r.get("verdict") or {}
        if v.get("weak"):
            o = switch_off(r.get("sides") or {}, v["weak"])
            if o:
                offs.append(dict(o, symbol=r["symbol"]))
    if offs:
        L += ["",
              "ЕСЛИ ВЫКЛЮЧИТЬ СЛАБУЮ СТОРОНУ (оценка по карточке, НЕ прогон):",
              "  %-8s %-5s %10s %10s %9s %9s %8s %8s" % (
                  "нога", "гасим", "доход до", "доход по", "пол до", "пол после",
                  "д/пол до", "после")]
        for o in sorted(offs, key=lambda x: -(x["ipf_after"] - x["ipf_before"])):
            L.append("  %-8s %-5s %10.0f %10.0f %9.0f %9.0f %8.2f %8.2f" % (
                o["symbol"], o["off"], o["income_before"], o["income_after"],
                o["floor_before"], o["floor_after"], o["ipf_before"], o["ipf_after"]))
        better = [o for o in offs if o["ipf_after"] > o["ipf_before"]]
        L += ["",
              "  доход/пол растёт у %d ног из %d; капитал корзины упал бы с %.0f до %.0f" % (
                  len(better), len(offs),
                  sum(o["floor_before"] for o in offs),
                  sum(o["floor_after"] for o in offs)),
              "  ОЦЕНКА ЗАВЫШЕНА: оставшаяся сторона без напарницы открывалась бы иначе",
              "  (нет хеджа - другая маржа), и часть циклов слабой закрывала корзины",
              "  сильной. Это повод поставить прогон, а не основание выключать."]
    weak = [r for r in rows if (r.get("verdict") or {}).get("weak")]
    if rows:
        same = sum(1 for r in weak if r["verdict"]["weak"] == r["verdict"]["floor_side"])
        L += ["",
              "слабых на сторону: %d из %d" % (len(weak), len(rows)),
              "у %d из %d слабая сторона И несёт пол - у остальных это РАЗНЫЕ стороны," % (
                  same, len(weak)),
              "и лечить надо ту, что названа полом (T-266 п.5: у NZDUSD они разошлись)",
              "",
              "ЧИТАТЬ ТАК: асимметрия чемпиона - след НАШЕЙ оптимизации: в поиске 18 полей,",
              "по девять на сторону, и обе крутились свободно. Поэтому рецепт - крутить",
              "девять полей слабой стороны, ЗАМОРОЗИВ сильную: свободный поиск уже однажды",
              "дал эту асимметрию и даст её снова."]
    return chr(10).join(L) + chr(10)


#: профиль последнего разбора - чтобы шапка отчёта не врала про источник
PROFILE_USED = [""]


def rows_for(symbols=None, profile: str = "robo") -> list:
    from t268_mutual_aid import load_legs
    PROFILE_USED[0] = profile
    out = []
    for sym in sorted(symbols or load_legs(profile=profile)):
        c = card_of(sym, profile)
        sd = sides(c)
        out.append({"symbol": sym, "sides": sd, "verdict": verdict(sd)})
    return out


def self_test() -> int:
    card = {"payload": {
        "cycles": [{"direction": 1, "profit": 100.0, "lot_seconds": 36000.0,
                    "lifetime_hours": 5.0, "levels": 3}] * 10 +
                  [{"direction": -1, "profit": 1.0, "lot_seconds": 360000.0,
                    "lifetime_hours": 900.0, "levels": 12}] * 50,
        "hourly_curves": {"long": {"floating_min": [0.0, -10.0]},
                          "short": {"floating_min": [0.0, -500.0]}}}}
    sd = sides(card)
    assert sd["buy"]["cycles"] == 10 and sd["sell"]["cycles"] == 50
    assert abs(sd["buy"]["income"] - 1000.0) < 1e-9
    assert abs(sd["buy"]["exposure"] - 100.0) < 1e-9, sd["buy"]["exposure"]
    assert sd["sell"]["floor"] == 500.0 and sd["buy"]["floor"] == 10.0
    v = verdict(sd)
    assert v["weak"] == "sell", v
    assert "СЛАБАЯ" in v["why"] and "%" in v["why"]
    assert v["floor_side"] == "sell"
    # НА ЛОТ-ЧАС: сторона, торгующая много и мало приносящая, обязана быть хуже
    assert v["detail"]["sell"]["per_lot_hour"] < v["detail"]["buy"]["per_lot_hour"]
    # МЁРТВАЯ сторона отличается от слабой
    dead = {"payload": {"cycles": [{"direction": 1, "profit": 5.0, "lot_seconds": 3600.0}],
                        "hourly_curves": {}}}
    vd = verdict(sides(dead))
    assert vd["weak"] == "sell" and "МЁРТВАЯ" in vd["why"], vd
    # РЕЦЕПТ: крутим девять полей слабой, замораживаем девять сильной
    pr = prescribe("EURCAD", "sell")
    assert len(pr["tune"]) == 9 and len(pr["freeze"]) == 9
    assert all(f.endswith("_sell") for f in pr["tune"])
    assert all(f.endswith("_buy") for f in pr["freeze"])
    assert "grid_step_base_pips_sell" in pr["tune"]
    # рецепт обязан совпадать с НАСТОЯЩИМ пространством поиска, а не с выдумкой
    from python_bridge.search_space import DEFAULT_ACTIVE_FIELDS
    assert set(pr["tune"]) | set(pr["freeze"]) == set(DEFAULT_ACTIVE_FIELDS), \
        set(DEFAULT_ACTIVE_FIELDS) ^ (set(pr["tune"]) | set(pr["freeze"]))
    # ВЫКЛЮЧЕНИЕ: доход теряет вклад слабой, пол становится полом оставшейся
    off = switch_off(sd, "sell")
    assert off["keep"] == "buy" and off["floor_after"] == 10.0, off
    assert off["floor_before"] == 500.0 and off["income_after"] == 1000.0
    assert off["ipf_after"] > off["ipf_before"], off
    assert switch_off({}, "sell") == {} and switch_off(sd, None) == {}
    # СВИП МЕНЯЕТ ТОЛЬКО СВОЮ СТОРОНУ - если тронет чужую, сравнение поедет
    base_cfg = {"grid_step_base_pips_buy": 4, "grid_step_base_pips_sell": 30,
                "mult_start_base_buy": 4, "mult_start_base_sell": 4,
                "max_lot_base_buy": 9.0, "max_lot_base_sell": 13.0,
                "lots_base_buy": 0.01, "lots_base_sell": 0.01, "max_spread": 50}
    cand = sample_side(base_cfg, "EURGBP", "sell", 3, seed=1)
    assert len(cand) == 3
    # НИ ОДИН КАНДИДАТ НЕ ДОЛЖЕН БЫТЬ ОТВЕРГНУТ ДВИЖКОМ - иначе ферма жжётся впустую
    for _nm2, _c2 in cand.items():
        assert validate_cfg(_c2, "EURGBP") == [], (_nm2, validate_cfg(_c2, "EURGBP"))
    # и сам валидатор обязан ЛОВИТЬ известную поломку, а не молчать
    bad = dict(base_cfg, mult_stop_base_sell=99, max_open_orders_base_sell=15)
    assert validate_cfg(bad, "EURGBP"), "валидатор пропустил заведомо негодный конфиг"
    for _nm, _c in cand.items():
        for _k, _v in base_cfg.items():
            if _k.endswith("_buy") or _k == "max_spread":
                assert _c[_k] == _v, (_nm, _k, _c[_k], _v)
        assert any(_c[_k] != base_cfg[_k] for _k in base_cfg if _k.endswith("_sell")), _nm
    # КАТАЛОГ СВИПА - тоже путь
    assert os.path.isabs(catalog_sweep("EURGBP", "sell"))
    # КАТАЛОГ ПРОГОНА - путь, а не имя (урок 11.09 на симметризации)
    assert os.path.isabs(catalog_off("USDCAD", "sell")) and "run_catalog" in catalog_off("USDCAD", "sell")
    txt = render([{"symbol": "T", "sides": sd, "verdict": v}])
    assert "слабых на сторону" in txt and "<<<" in txt
    assert "ЕСЛИ ВЫКЛЮЧИТЬ" in txt and "ОЦЕНКА ЗАВЫШЕНА" in txt
    # ЛОТ ОКРУГЛЯЕТСЯ ТАК ЖЕ, КАК В ДВИЖКЕ, и на этом стоит весь вывод свипа: граница
    # поиска 0.01..0.02 при шаге 0.01 - это монетка между одинарной и двойной ставкой.
    assert norm_lot(0.01) == 0.01 and norm_lot(0.0112) == 0.01, norm_lot(0.0112)
    assert norm_lot(0.015) == 0.02 and norm_lot(0.0199) == 0.02, norm_lot(0.0199)
    assert norm_lot(None) == 0.0 and norm_lot("x") == 0.0
    # СРАВНЕНИЕ СЧИТАЕТСЯ ВНУТРИ КЛАССА ЛОТА: кандидат с двойной ставкой не смеет
    # попадать в число "лучше чемпиона при том же лоте" (урок T-318).
    def _row(n, ipf, lot, base=False):
        return {"name": n, "income": 100 * ipf, "floor": 100.0, "ipf": ipf, "lot": lot,
                "weak_income": 1.0, "weak_exposure": 2.0, "weak_floor": 3.0,
                "weak_cycles": 4, "strong_floor": 5.0, "trades": 6, "base": base}
    rows = [_row("x_sell_t01", 3.0, 0.02), _row("x_sell_t02", 2.0, 0.01),
            _row("x_sell_base", 1.5, 0.01, True)]
    t = render_sweep("X", "sell", rows)
    assert "лучше чемпиона по доход/пол ВСЕГО: 2 из 2" in t, t
    assert "лучше чемпиона ПРИ ТОМ ЖЕ ЛОТЕ: 1 из 1" in t, t
    assert "с ДРУГИМ лотом: 1" in t, t
    assert "сделок" in t and "ЧЕСТНЫЙ СУД" in t.upper()
    assert "кандидатов 2 плюс чемпион" in t, t
    # НИЧЬЯ В ПРЕДЕЛАХ ПОЛОСЫ НЕ СМЕЕТ ЗВАТЬСЯ ПОБЕДОЙ
    def _h(n, a, b, lot, base=False):
        half = lambda v: {"income": 100 * v, "floor": 100.0, "ipf": v, "trades": 7,
                          "weak_income": 1.0}
        return {"name": n, "a": half(a), "b": half(b), "mid": "2024-01-01T00:00:00",
                "lot": lot, "base": base}
    th = render_half("X", "sell", [_h("x_sell_t00", 2.56, 0.7801, 0.01),
                                   _h("x_sell_base", 1.73, 0.7799, 0.01, True)])
    assert "ВНИЧЬЮ (в пределах 1%)" in th, th
    print("самопроверка t274_side_doctor: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="", help="одна нога")
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--prescribe", action="store_true", help="показать рецепт полей")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T274_sides.txt"))
    ap.add_argument("--stability", action="store_true",
                    help="одна ли виноватая сторона во всех годовых окнах марафона")
    ap.add_argument("--step", type=int, default=10)
    ap.add_argument("--stability-profile", default="", help="профиль марафона для устойчивости")
    ap.add_argument("--sweep", default="", help="свип одной стороны на ферме: СИМВОЛ:сторона")
    ap.add_argument("--judge-sweep", default="", help="разбор свипа: СИМВОЛ:сторона")
    ap.add_argument("--off-half", default="",
                    help="честный суд выключения по всем ногам с прогоном: ЛЮБОЕ значение")
    ap.add_argument("--fair", default="",
                    help="лечение в обе стороны и замер загрязнения компаратора")
    ap.add_argument("--medians-summary", default="",
                    help="итог опыта медиан одной таблицей: пары СИМВОЛ:сторона")
    ap.add_argument("--rank-signal", default="",
                    help="сигнал в ранжировании ДО отбора: СИМВОЛ:сторона через запятую")
    ap.add_argument("--judge-medians", default="",
                    help="суд медианных рук против чемпиона: СИМВОЛ:сторона")
    ap.add_argument("--medians", default="",
                    help="три медианные руки вместо выбора: СИМВОЛ:сторона")
    ap.add_argument("--summary", action="store_true",
                    help="свод врача стороны по всем ногам: лечение против чемпиона")
    ap.add_argument("--judge-half", default="",
                    help="ЧЕСТНЫЙ суд свипа по половинам окна: СИМВОЛ:сторона")
    ap.add_argument("--reopt", default="", help="односторонняя переоптимизация: СИМВОЛ:сторона")
    ap.add_argument("--trials", type=int, default=30)
    ap.add_argument("--run-off", default="", help="прогон с погашенной стороной: СИМВОЛ:сторона")
    ap.add_argument("--judge-off", default="", help="сверить прогон с оценкой: СИМВОЛ:сторона")
    ap.add_argument("--remote-max-workers", type=int, default=10)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--no-pad", action="store_true",
                    help="читать СТАРЫЙ свип без пада книги (улика до 17.09)")
    ap.add_argument("--local", action="store_true",
                    help="считать на этой машине: на ферме потолок группы не "
                         "поднимается выше ~11.75 ГБ, а медианной руке нужно больше")
    ap.add_argument("--slot-mb", type=float, default=0.0,
                    help="цена слота вручную; 0 - по замеру с полом. Нужна, когда нога "
                         "упирается в потолок группы: воркер уходит в D-сон с "
                         "wchan=mem_cgroup_handle_over_high и считает 2 процента ЦП")
    ap.add_argument("--manifest-mode", default="warn", choices=("warn", "refuse"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.stability:
        from t268_mutual_aid import load_legs
        base = {r["symbol"]: r["verdict"] for r in rows_for()}
        print("%-8s %6s  %-6s %8s  %-6s %8s  %s" % (
            "нога", "окон", "слабая", "доля", "пол", "доля", "совпало с 4-летним"))
        for sym in sorted(load_legs()):
            st = stability(sym, a.step, a.stability_profile or a.profile)
            if not st:
                print("%-8s  карточек марафона нет" % sym)
                continue
            b = base.get(sym) or {}
            mark = []
            if b.get("weak"):
                mark.append("слабая %s" % ("да" if b["weak"] == st["weak_side"] else "НЕТ"))
            if b.get("floor_side"):
                mark.append("пол %s" % ("да" if b["floor_side"] == st["floor_side"] else "НЕТ"))
            print("%-8s %6d  %-6s %7.0f%%  %-6s %7.0f%%  %s" % (
                sym, st["windows"], st["weak_side"], 100 * st["weak_share"],
                st["floor_side"], 100 * st["floor_share"], ", ".join(mark)))
        return 0
    if a.sweep:
        sym, _, side = a.sweep.partition(":")
        res, fail = run_sweep(sym.upper(), side.lower(), a.trials, a.profile,
                              a.remote_max_workers, a.seed, a.manifest_mode)
        print("свип %s:%s - посчитано %d, провалов %d" % (sym, side, len(res), len(fail)))
        for k, v in list((fail or {}).items())[:3]:
            print("   ПРОВАЛ %s: %s" % (k, str(v)[:160]))
        return 0 if not fail else 1
    if a.judge_sweep:
        sym, _, side = a.judge_sweep.partition(":")
        rows = judge_sweep(sym.upper(), side.lower(), a.seed, a.profile,
                           not a.no_pad)
        if not rows:
            print("карточек свипа нет")
            return 1
        txt = render_sweep(sym.upper(), side.lower(), rows)
        print(txt, end="")
        out = a.out
        if os.path.basename(out) == "T274_sides.txt":
            out = os.path.join(ROOT, "docs", "reports", "T274_sweep_%s_%s.txt"
                               % (sym.upper(), side.lower()))
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        import json as _json
        io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
                newline=chr(10)).write(_json.dumps(
                    {"symbol": sym.upper(), "side": side.lower(), "rows": rows},
                    ensure_ascii=False, indent=1))
        print("отчёт:", out)
        return 0
    if a.fair:
        pairs = [tuple(x.split(":")) for x in a.fair.split(",") if ":" in x]
        rows = [r for r in (fair_check(x.upper(), y.lower(), a.seed, a.profile,
                                       not a.no_pad) for x, y in pairs) if r]
        if not rows:
            print("карточек нет")
            return 1
        txt = render_fair(rows)
        print(txt, end="")
        out = a.out
        if os.path.basename(out) == "T274_sides.txt":
            out = os.path.join(ROOT, "docs", "reports", "T274_fair_comparator.txt")
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        import json as _json
        io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
                newline=chr(10)).write(_json.dumps(rows, ensure_ascii=False, indent=1))
        print("отчёт:", out)
        return 0
    if a.medians_summary:
        pairs = [tuple(x.split(":")) for x in a.medians_summary.split(",") if ":" in x]
        rows = medians_summary(pairs, a.seed, a.profile, not a.no_pad)
        if not rows:
            print("карточек нет")
            return 1
        txt = render_medians_summary(rows)
        print(txt, end="")
        out = a.out
        if os.path.basename(out) == "T274_sides.txt":
            out = os.path.join(ROOT, "docs", "reports", "T274_medians_summary.txt")
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        import json as _json
        io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
                newline=chr(10)).write(_json.dumps(rows, ensure_ascii=False, indent=1))
        print("отчёт:", out)
        return 0
    if a.rank_signal:
        pairs = [tuple(x.split(":")) for x in a.rank_signal.split(",") if ":" in x]
        rows = []
        for sym, side in pairs:
            r = rank_signal(sym.upper(), side.lower(), a.seed, a.profile, not a.no_pad)
            if r:
                rows.append(r)
        if not rows:
            print("кандидатов не хватает")
            return 1
        txt = render_signal(rows)
        print(txt, end="")
        out = a.out
        if os.path.basename(out) == "T274_sides.txt":
            out = os.path.join(ROOT, "docs", "reports", "T274_rank_signal.txt")
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        import json as _json
        io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
                newline=chr(10)).write(_json.dumps(rows, ensure_ascii=False, indent=1))
        print("отчёт:", out)
        return 0
    if a.judge_medians:
        sym, _, side = a.judge_medians.partition(":")
        rows = judge_half(sym.upper(), side.lower(), a.seed, a.profile, not a.no_pad)
        if not rows:
            print("карточек нет")
            return 1
        txt = render_medians(sym.upper(), side.lower(), rows)
        print(txt, end="")
        out = a.out
        if os.path.basename(out) == "T274_sides.txt":
            out = os.path.join(ROOT, "docs", "reports",
                               "T274_medians_%s_%s.txt" % (sym.upper(), side.lower()))
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        print("отчёт:", out)
        return 0
    if a.medians:
        sym, _, side = a.medians.partition(":")
        res, fail = run_medians(sym.upper(), side.lower(), a.profile,
                                a.remote_max_workers, a.seed, a.slot_mb, a.local)
        print("медианы %s:%s - посчитано %d, провалов %d" % (sym, side, len(res),
                                                             len(fail)))
        for k, v in list((fail or {}).items())[:3]:
            print("   ПРОВАЛ %s: %s" % (k, str(v)[:160]))
        return 0 if not fail else 1
    if a.off_half:
        pairs = [tuple(x.split(":")) for x in a.off_half.split(",") if ":" in x]
        rows = []
        for sym, side in pairs:
            r = off_half(sym.upper(), side.lower(), a.profile)
            if r:
                rows.append(r)
            else:
                print("нет пары карточек у %s:%s" % (sym, side))
        if not rows:
            return 1
        txt = render_off_half(rows)
        print(txt, end="")
        out = a.out
        if os.path.basename(out) == "T274_sides.txt":
            out = os.path.join(ROOT, "docs", "reports",
                               "T274_off_half%s.txt" % ("" if a.profile == "robo"
                                                        else "_" + a.profile))
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        import json as _json
        io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
                newline=chr(10)).write(_json.dumps(rows, ensure_ascii=False, indent=1))
        print("отчёт:", out)
        return 0
    if a.summary:
        rows = summary_rows()
        if not rows:
            print("ног с готовым ситом И честным судом нет")
            return 1
        txt = render_summary(rows)
        print(txt, end="")
        out = a.out
        if os.path.basename(out) == "T274_sides.txt":
            out = os.path.join(ROOT, "docs", "reports", "T274_treatment_summary.txt")
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        import json as _json
        io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
                newline=chr(10)).write(_json.dumps(rows, ensure_ascii=False, indent=1))
        print("свод:", out)
        return 0
    if a.judge_half:
        sym, _, side = a.judge_half.partition(":")
        rows = judge_half(sym.upper(), side.lower(), a.seed, a.profile,
                          not a.no_pad)
        if not rows:
            print("карточек свипа нет")
            return 1
        txt = render_half(sym.upper(), side.lower(), rows)
        print(txt, end="")
        out = a.out
        if os.path.basename(out) == "T274_sides.txt":
            out = os.path.join(ROOT, "docs", "reports", "T274_half_%s_%s.txt"
                               % (sym.upper(), side.lower()))
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        import json as _json
        io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
                newline=chr(10)).write(_json.dumps(
                    {"symbol": sym.upper(), "side": side.lower(), "rows": rows},
                    ensure_ascii=False, indent=1))
        print("отчёт:", out)
        return 0
    if a.reopt:
        import json as _json
        sym, _, side = a.reopt.partition(":")
        res = reopt(sym.upper(), side.lower(), a.trials)
        print(_json.dumps(res, ensure_ascii=False, default=str)[:4000])
        return 0
    if a.run_off:
        sym, _, side = a.run_off.partition(":")
        res, fail = run_off(sym.upper(), side.lower(), a.profile, a.remote_max_workers,
                            a.slot_mb)
        print("прогон %s без %s: результатов %d, провалов %d" % (sym, side, len(res), len(fail)))
        for k, v in (fail or {}).items():
            print("   ПРОВАЛ %s: %s" % (k, str(v)[:200]))
        return 0 if not fail else 1
    if a.judge_off:
        sym, _, side = a.judge_off.partition(":")
        j = judge_off(sym.upper(), side.lower(), a.profile)
        if not j:
            print("нет карточки прогона или базы")
            return 1
        print("%s без %s: доход оценка %.0f -> прогон %.0f | пол оценка %.0f -> прогон %.0f" % (
            j["symbol"], j["off"], j["est_income"], j["real_income"],
            j["est_floor"], j["real_floor"]))
        print("  доход/пол: было %.2f, оценка обещала %.2f, прогон дал %.2f" % (
            j["base_ipf"], j["est_ipf"], j["real_ipf"]))
        print("  циклов у погашенной стороны в прогоне: %d (обязан быть НОЛЬ)" % j["leak_cycles"])
        return 0
    syms = [a.symbol.upper()] if a.symbol else None
    rs = rows_for(syms, a.profile)
    if not rs:
        print("ног не нашлось")
        return 1
    txt = render(rs)
    print(txt, end="")
    if a.prescribe:
        for r in rs:
            w = (r.get("verdict") or {}).get("weak")
            if not w:
                continue
            pr = prescribe(r["symbol"], w)
            print("РЕЦЕПТ %s: крутить %s" % (pr["symbol"], ", ".join(pr["tune"])))
            print("         заморозить %s" % ", ".join(pr["freeze"]))
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
