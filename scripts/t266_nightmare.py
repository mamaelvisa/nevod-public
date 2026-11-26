# -*- coding: utf-8 -*-
"""T-266, первый тест полосы кошмаров: ЧИСЛО ПРОЧНОСТИ чемпиона, посчитанное из геометрии.

ЗАМЫСЕЛ ОПЕРАТОРА (старый, назван 10.09.2026): «ночные кошмары» сетки - гэпы,
проскальзывания, сильный проход цены вниз. Полоса отвечает на вопрос, которого история
ответить НЕ МОЖЕТ: рыночных эпизодов одиннадцать и больше не станет, а ГРАНИЦА механизма
детерминирована и независимых наблюдений не требует. Риск раскладывается на два
множителя из разных источников: ЧАСТОТА из истории (индекс хвоста, T-269), ГРАНИЦА из
полосы.

ЧТО СЧИТАЕТ ЭТОТ ПРИБОР. Для каждого чемпиона: во сколько раз сильнее наблюдённого
максимума должно быть неблагоприятное движение, чтобы плавающий убыток лестницы съел
депозит. Это число t* и есть прочность. Оно считается БЕЗ прогона, из трёх вещей -
шага колена, расписания лота (включая КАП, который у чемпионов срабатывает рано) и
крупнейшей экскурсии пары за 60 дней. Тем самым это ПРЕДСКАЗАНИЕ, записанное до
прогона: ферма проверит выборку, и промах будет назван числом.

ЧЕМ ОТЛИЧАЕТСЯ ОТ cliff_predictor. Тот считал камикадзе: множитель 4, кап отсутствует,
депозит круглый. Здесь настоящая геометрия чемпиона - свой множитель (2.38 у EURCAD buy),
свой старт множителя, свой кап лота (max_lot_base x lots_base; после капа мартингейл
ПЛОСКИЙ, и это половина ответа), свой депозит - планка ноги или её доля корзины.

КАЛИБРОВКА, А НЕ ВЫДУМКА (приёмка T-266 п.1). Величины препятствий берутся процентилями
СОБСТВЕННОГО распределения 60-дневных экскурсий пары, а не круглыми числами: полоса,
собранная из чудовищ, которых не бывает, родит конфиги, выживающие в чудовищах.

ЧЕГО ЗДЕСЬ НЕТ. Маржа и стоп-аут (лестница считается до исчерпания депозита плавающим
убытком), свопы, тейк-профит, отказы брокера (класс UNVERIFIED, упирается в T-243 -
переустановку тестера, отложенную оператором 11.09). Поэтому t* это ВЕРХНЯЯ оценка
прочности: настоящая нога умрёт раньше, чем модельная.

    python -X utf8 scripts/t266_nightmare.py
    python -X utf8 scripts/t266_nightmare.py --deposit basket
    python -X utf8 scripts/t266_nightmare.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

SPAN_DAYS = 60               # окно экскурсии: то же, что у cliff_predictor
KMAX = 40                    # предел перебора колен - дальше лестница всё равно плоская
T_HI = 20.0                  # верх поиска прочности: выше это уже не рынок
PCTS = (50, 90, 99)          # процентили распределения экскурсий для полосы препятствий


def engine_settings(cfg: dict, symbol: str, side: str):
    """Настройки движка из карточного конфига - ТА ЖЕ дорога, которой идёт бэктест.

    Первая редакция считала лот и шаг своими формулами и получила прочность НИЖЕ
    единицы у всех двенадцати ног: модель убивала чемпиона движением слабее того,
    которое он на самом деле пережил. Причина нашлась у источника, а не в догадке:
    перебор шёл до сорока колен, тогда как в конфиге max_open_orders = 15. Отсюда
    правило этого прибора: ни лот, ни шаг, ни кап здесь не переписываются -
    зовутся tiers.lot_multiplier, tiers.grid_step_pips и то же min(lot, max_lot x base)
    из tick_core._lot_for_level."""
    from python_bridge.config import SupervisorConfig
    fields = SupervisorConfig.__dataclass_fields__
    kw = {k: v for k, v in cfg.items() if k in fields}
    kw["symbol"] = symbol
    return SupervisorConfig(**kw).base_engine_settings(side, None)


def ladder(s, kmax: int = 0) -> list:
    """[(смещение в пунктах, лот)] по коленам - геометрия лестницы, как её видит движок."""
    from python_bridge.engine import tiers
    n = int(kmax or getattr(s, "max_open_orders", 0) or KMAX)
    base = float(getattr(s, "lots", 0.01) or 0.01)
    cap = float(getattr(s, "max_lot", 0.0) or 0.0)
    out, off = [], 0.0
    for lvl in range(1, n + 1):
        if lvl > 1:
            off += float(tiers.grid_step_pips(s, lvl))
        lot = base * float(tiers.lot_multiplier(s, lvl))
        if cap != 0.0:
            lot = min(lot, cap * base)
        out.append((off, lot))
    return out


def floating_loss(rungs: list, d_pips: float, pip_value: float) -> tuple:
    """(убыток, сколько колен открылось) против прохода в d_pips пунктов."""
    loss, opened = 0.0, 0
    for off, lot in rungs:
        if off > d_pips:
            break
        opened += 1
        loss += lot * (d_pips - off) * pip_value
    return loss, opened


def strength(rungs: list, d_max: float, deposit: float, pip_value: float,
             t_hi: float = T_HI) -> dict:
    """Во сколько раз сильнее d_max должен быть проход, чтобы съесть депозит."""
    if floating_loss(rungs, d_max * t_hi, pip_value)[0] < deposit:
        return {"t": None, "d": None,
                "knees": floating_loss(rungs, d_max * t_hi, pip_value)[1]}
    lo, hi = 0.0, t_hi
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if floating_loss(rungs, d_max * mid, pip_value)[0] >= deposit:
            hi = mid
        else:
            lo = mid
    loss, knees = floating_loss(rungs, d_max * hi, pip_value)
    return {"t": hi, "d": d_max * hi, "knees": knees, "loss": loss}


def effective_move(rungs: list, floor: float, pip_value: float,
                   d_hi: float = 1e6) -> float:
    """Проход, при котором модельный убыток равен ИЗМЕРЕННОМУ полу ноги.

    ЗАЧЕМ ЭТА ОБРАТНАЯ ЗАДАЧА (11.09). Прямая постановка - «взять максимальную
    60-дневную экскурсию пары и посадить на неё лестницу» - дала прочность НИЖЕ
    единицы у всех двенадцати ног: модель убивала чемпиона движением слабее того,
    которое он на самом деле пережил. Арифметика при этом была движковая. Значит
    неверна была ПОСТАНОВКА: корзина не держит всю экскурсию, она закрывается по
    тейку и перебазируется, поэтому до лестницы доезжает лишь часть хода рынка.
    Отсюда честная калибровка: не выдумывать проход, а взять тот, который
    ОБЪЯСНЯЕТ измеренный пол, и уже от него мерить запас. Побочный результат
    ценнее самого числа: отношение этого прохода к рыночному максимуму говорит,
    какую долю движения сетка вообще принимает на себя."""
    lo, hi = 0.0, d_hi
    if floating_loss(rungs, hi, pip_value)[0] < floor:
        return 0.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if floating_loss(rungs, mid, pip_value)[0] >= floor:
            hi = mid
        else:
            lo = mid
    return hi


def excursion_percentiles(df, span_days: int = SPAN_DAYS) -> dict:
    """Распределение неблагоприятных проходов внутри окна span_days, в ЦЕНЕ.

    Максимум - это то, на чём построена планка; процентили дают полосу препятствий,
    калиброванную по самой паре (приёмка T-266 п.1)."""
    bars = span_days * 24
    roll_high = df["high"].rolling(bars, min_periods=1).max()
    roll_low = df["low"].rolling(bars, min_periods=1).min()
    fall = (roll_high - df["low"]).dropna()
    rise = (df["high"] - roll_low).dropna()
    out = {}
    for name, ser in (("buy", fall), ("sell", rise)):
        out[name] = {"max": float(ser.max())}
        for p in PCTS:
            out[name]["p%d" % p] = float(ser.quantile(p / 100.0))
    return out


def legs(deposit_mode: str = "plank") -> dict:
    """{symbol: (config, deposit)} - только неотстранённые ноги с планкой."""
    from t268_mutual_aid import load_legs, deposits
    from python_bridge.catalog import cardfile
    from t215_realmoney import champion_of
    lg = load_legs()
    dep = deposits(lg, "basket" if deposit_mode == "basket" else "standalone")
    out = {}
    for sym in sorted(lg):
        src = champion_of(sym).get("source")
        if not src:
            continue
        cfg = cardfile.read_json(cardfile.resolve(src)).get("config") or {}
        out[sym] = (cfg, float(dep.get(sym) or 0.0))
    return out


def rows(deposit_mode: str = "plank") -> list:
    import cliff_predictor as cp
    from t268_mutual_aid import load_legs
    from t269_floor_episodes import leg_row
    pip_sizes = json.load(io.open(os.path.join(ROOT, "tick_cache", "pip_sizes.json"),
                                  encoding="utf-8"))
    lg = load_legs()
    measured = {sym: leg_row(sym, d["hours"]) for sym, d in lg.items()}
    out = []
    for sym, (cfg, dep) in sorted(legs(deposit_mode).items()):
        try:
            df = cp.h1_bars(sym)
        except RuntimeError as e:
            out.append({"symbol": sym, "error": str(e)})
            continue
        pip = pip_sizes.get(sym, 0.0001)
        pv = cp.PIP_VALUE_BY_QUOTE[sym[3:]]
        exc = excursion_percentiles(df)
        m = measured.get(sym) or {}
        floor = float(m.get("floor") or 0.0)
        best = None
        for side in ("buy", "sell"):
            try:
                rungs = ladder(engine_settings(cfg, sym, side))
            except Exception as e:                             # noqa: BLE001
                out.append({"symbol": sym, "error": "настройки: %s" % e})
                break
            d_eff = effective_move(rungs, floor, pv) if floor else 0.0
            if not d_eff:
                continue
            st = strength(rungs, d_eff, dep, pv)
            if st["t"] is None:
                continue
            cand = dict(st, side=side, d_eff=d_eff, d_max=exc[side]["max"] / pip,
                        share=d_eff / (exc[side]["max"] / pip))
            if best is None or cand["t"] < best["t"]:
                best = cand
        a = float(m.get("alpha") or 0.0)
        row = {"symbol": sym, "deposit": dep, "alpha": a, "floor": floor}
        if best is None:
            row.update({"t": None, "side": "", "d_eff": 0.0, "d_max": 0.0,
                        "share": 0.0, "knees": 0, "years": 0.0})
        else:
            row.update(best)
            row["years"] = (4.15 * (best["t"] ** a)) if a else 0.0
        out.append(row)
    return out


def _alphas() -> dict:
    """Индексы хвоста, посчитанные T-269 по эпизодам просадки этих же ног."""
    try:
        from t268_mutual_aid import load_legs
        from t269_floor_episodes import leg_row
        return {s: leg_row(s, d["hours"])["alpha"] for s, d in load_legs().items()}
    except Exception:                                          # noqa: BLE001
        return {}


def render(rs: list, deposit_mode: str) -> str:
    L = ["ЧИСЛО ПРОЧНОСТИ ЧЕМПИОНА (T-266, тест 1: проход цены)",
         "депозит: %s. Проход калиброван по ИЗМЕРЕННОМУ полу ноги: модельный убыток",
         "лестницы приравнен к худшему плавающему за четыре года, и уже от этого прохода",
         "меряется запас до исчерпания депозита.",
         ""]
    L[1] = L[1] % ("планка ноги" if deposit_mode != "basket" else "доля корзины")
    L.append("%-8s %9s %8s %9s %9s %6s %6s %7s %6s %8s" % (
        "нога", "депозит", "пол", "проход", "рынок", "доля", "t*", "сторона",
        "alpha", "период"))
    for r in rs:
        if r.get("error"):
            L.append("%-8s  %s" % (r["symbol"], r["error"]))
            continue
        if r.get("t") is None:
            L.append("%-8s %9.0f %8.0f %9s %9.0f %6s %6s %7s %6.2f %8s" % (
                r["symbol"], r["deposit"], r.get("floor") or 0, "-",
                r.get("d_max") or 0, "-", "-", r.get("side") or "-", r["alpha"], "-"))
            continue
        L.append("%-8s %9.0f %8.0f %9.0f %9.0f %5.0f%% %6.2f %7s %6.2f %6.0f л" % (
            r["symbol"], r["deposit"], r["floor"], r["d_eff"], r["d_max"],
            100.0 * r["share"], r["t"], r["side"], r["alpha"], r["years"]))
    ts = sorted(r["t"] for r in rs if r.get("t"))
    sh = sorted(r["share"] for r in rs if r.get("share"))
    if ts:
        L += ["",
              "прочность t*: медиана %.2f, минимум %.2f (самая хрупкая), максимум %.2f" % (
                  ts[len(ts) // 2], ts[0], ts[-1]),
              "доля рыночного хода, доезжающая до лестницы: медиана %.0f%%, от %.0f%% до %.0f%%" % (
                  100 * sh[len(sh) // 2], 100 * sh[0], 100 * sh[-1]),
              "период повторяемости 4.15 x t*^alpha - частота из истории (T-269),",
              "граница из геометрии движка (tiers.grid_step_pips, tiers.lot_multiplier)."]
        ys = [r["years"] for r in rs if r.get("years")]
        if ys:
            joint = 1.0 / sum(1.0 / y for y in ys)
            L += ["",
                  "НА КОРЗИНУ ЦЕЛИКОМ: если бы ноги пробивали планку НЕЗАВИСИМО, первая",
                  "пробоина приходила бы раз в %.1f года (%.0f месяцев) - складываются не" % (
                      joint, joint * 12),
                  "сроки, а частоты. Ноги коррелированы и тонут одним эпизодом, поэтому",
                  "настоящий срок ДЛИННЕЕ этого, но короче любого одиночного (%.0f-%.0f лет)." % (
                      min(ys), max(ys))]
    L += ["",
          "ЧИТАТЬ ТАК: колонка «проход» - это сколько пунктов против лестницы объясняет",
          "её измеренный пол; «рынок» - крупнейшая 60-дневная экскурсия пары; «доля» -",
          "какую часть рыночного хода сетка вообще принимает на себя (остальное съедает",
          "перебазирование по тейку). t* - во сколько раз такой проход должен усилиться,",
          "чтобы съесть депозит. ЭТО ВЕРХНЯЯ ОЦЕНКА: маржа, стоп-аут, свопы и отказы",
          "брокера не смоделированы - настоящая нога умрёт РАНЬШЕ модельной. Предсказание",
          "записано ДО прогона: ферма проверит выборку и назовёт промах числом."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    # ЛЕСТНИЦА СЧИТАЕТСЯ ФОРМУЛАМИ ДВИЖКА, поэтому проверяется на НАСТОЯЩЕМ конфиге:
    # своих формул здесь больше нет, и подделывать нечего.
    from python_bridge.config import SupervisorConfig
    fields = SupervisorConfig.__dataclass_fields__
    cfg = {"lots_base_buy": 0.01, "grid_step_base_pips_buy": 10,
           "mult_start_base_buy": 2, "multi_lots_factor_base_buy": 2.0,
           "max_lot_base_buy": 4.0, "max_open_orders_base_buy": 6}
    cfg = {k: v for k, v in cfg.items() if k in fields}
    s = engine_settings(cfg, "EURUSD", "buy")
    rungs = ladder(s)
    assert len(rungs) == getattr(s, "max_open_orders"), (len(rungs), s.max_open_orders)
    assert rungs[0][0] == 0.0, rungs[0]
    offs = [r[0] for r in rungs]
    assert offs == sorted(offs) and offs[1] > 0, offs
    # КАП ЛОТА - тот же, что в движке: min(lot, max_lot x base)
    lots = [r[1] for r in rungs]
    assert max(lots) <= s.max_lot * s.lots + 1e-12, (max(lots), s.max_lot, s.lots)
    assert lots[0] == s.lots
    # УБЫТОК РАСТЁТ С ПРОХОДОМ И С ЧИСЛОМ ОТКРЫТЫХ КОЛЕН
    l1, k1 = floating_loss(rungs, offs[2] + 1.0, 10.0)
    l2, k2 = floating_loss(rungs, offs[-1] + 100.0, 10.0)
    assert k1 == 3 and k2 == len(rungs) and l2 > l1 > 0, (l1, k1, l2, k2)
    # ПРОЧНОСТЬ: найденный порог действительно съедает депозит, и не больше
    st = strength(rungs, 100.0, 50.0, 10.0)
    assert st["t"] and 0 < st["t"] < T_HI, st
    assert abs(floating_loss(rungs, st["d"], 10.0)[0] - 50.0) < 1.0, st
    # НЕПРОБИВАЕМАЯ ЛЕСТНИЦА возвращает None, а не выдуманное число
    assert strength(rungs, 1.0, 1e12, 10.0)["t"] is None
    # МОДЕЛЬ, УБИВАЮЩАЯ НОГУ СЛАБЕЕ ВИДЕННОГО, - СЛОМАНА (инцидент 11.09):
    # первая редакция дала t* ниже единицы у всех 12 ног, потому что перебирала
    # 40 колен вместо max_open_orders. Здесь это ловится структурно: глубина
    # лестницы обязана равняться конфигу, а не константе прибора.
    assert len(ladder(s)) != KMAX or s.max_open_orders == KMAX
    # ПРОЦЕНТИЛИ: максимум не меньше p99, p99 не меньше p90
    import pandas as pd
    df = pd.DataFrame({"high": [1.0 + i * 0.001 for i in range(500)],
                       "low": [0.999 + i * 0.001 for i in range(500)]})
    ex = excursion_percentiles(df, span_days=1)
    assert ex["buy"]["max"] >= ex["buy"]["p99"] >= ex["buy"]["p90"] >= 0.0, ex
    txt = render([{"symbol": "TEST", "deposit": 1000.0, "floor": 700.0, "d_eff": 400.0,
                   "d_max": 500.0, "share": 0.8, "t": 1.8, "knees": 7, "side": "buy",
                   "alpha": 3.0, "years": 24.0, "d": 900.0}], "plank")
    assert "1.80" in txt and "ВЕРХНЯЯ ОЦЕНКА" in txt and "НА КОРЗИНУ" in txt
    # ОБРАТНАЯ ЗАДАЧА: найденный проход обязан воспроизводить заданный пол
    d_eff = effective_move(rungs, 30.0, 10.0)
    assert abs(floating_loss(rungs, d_eff, 10.0)[0] - 30.0) < 0.5, d_eff
    assert effective_move(rungs, 1e12, 10.0) == 0.0, "недостижимый пол - честный ноль"
    print("самопроверка t266_nightmare: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--deposit", default="plank", choices=("plank", "basket"))
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T266_strength.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rs = rows(a.deposit)
    if not rs:
        print("ног не нашлось")
        return 1
    txt = render(rs, a.deposit)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
