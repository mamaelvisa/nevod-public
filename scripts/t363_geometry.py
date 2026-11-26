# -*- coding: utf-8 -*-
"""T-363: ПРЕДСКАЗУЕМА ЛИ ЭКСПОЗИЦИЯ ПО ГЕОМЕТРИИ КОНФИГА - БЕЗ ПРОГОНА.

ОТКУДА ЗАДАЧА (оператор, 20.09.2026, дословно): "что если запустить прогоны с
длинными окнами на ферме с целью поиска конфигураций с минимальной средней
экспозицией? Без механизма капитуляции пока что".

ВОПРОС, НА КОТОРЫЙ ОТВЕЧАЕТ ЭТОТ ПРИБОР, И ПОЧЕМУ ОН ДЕШЁВЫЙ. Кампания стоит
суток машинного времени. Всё, что нужно знать ДО неё, лежит в уже посчитанных
карточках пула T-274: пять символов, на каждом СТО РАЗНЫХ конфигов на ОДНОМ
четырёхлетнем окне (2022-06-01..2026-07-01), обе стороны с независимо
разыгранной геометрией - то есть ровно та кампания, которую предлагается
поставить, уже стоит на диске, только судили её по доходу, а не по экспозиции.

РАЗЛИЧЕНИЕ, КОТОРОЕ НЕЛЬЗЯ ПОТЕРЯТЬ (T-359, 19.09). Ранжировать по
КОНЦЕНТРАЦИИ экспозиции нельзя: предпроверка переносимости не прошла ни на
одной ноге из пяти. Концентрация - доля лото-секунд в хвосте - свойство РЫНКА
в окне. УРОВЕНЬ экспозиции (сколько лотов сторона держит в среднем) - другая
величина, и ожидание, что он в основном свойство ГЕОМЕТРИИ, здесь ПРОВЕРЯЕТСЯ,
а не принимается: тот же прибор предпроверки scripts/rank_signal.py, те же
пороги (rho > 0.4 И drift/spread < 1.0), обе стороны разреза.

ЕДИНИЦА ЭКСПОЗИЦИИ. Уровень = сумма cycles[].lot_seconds стороны, делённая на
длину окна в секундах, то есть СРЕДНЕЕ ЧИСЛО ЛОТОВ, которое сторона держит
открытым. Величина аддитивна по времени и сравнима между конфигами одной ноги;
между символами она несравнима (лот AUDCAD и лот GBPCHF - разные деньги), и
поэтому всё считается ВНУТРИ ноги.

ЧТО ЗДЕСЬ СЧИТАЕТСЯ ПРАВИЛОМ, А НЕ СПИСКОМ. Проект требует публиковать
правила: список имён, отобранный на окне, между половинами не переносится.
Правило тут арифметическое, и лестница в нём берётся из САМОГО ДВИЖКА:

    E ~= A * SUM_{k=1..N} lot(k) * S(D(k))

  lot(k) - лот k-го колена, посчитанный ТЕМ ЖЕ кодом, что и в движке
           (python_bridge.lot_tiers.cumulative_lot_multiplier плюс
            коэффициентный кап min(lot, max_lot x base) из
            tick_core.py:715-728, где ПЕРВОЕ колено кап не режет, и
            округление NormalizeDouble);
  D(k)   - расстояние в пипсах от первого колена до k-го, сумма
           tiers.grid_step_pips(s, j) по j=2..k - то же, чем движок меряет шаг
           (tick_core.py:2552 зовёт её от _next_level);
  S(x)   - затухание: доля времени, которую колено на расстоянии x стоит
           открытым. Проверены три формы (экспонента, степенной хвост,
           экспонента с полом); выиграл степенной хвост, и его единственное
           хорошо определённое число - ПОЛУРАССТОЯНИЕ, медиана 34 пипса;
  A      - множитель масштаба, оцениваемый вместе с S.

ЧЕСТНО ПРО A. Задумывалась она как доля времени в рынке и тогда не могла бы
быть больше единицы. Она вышла больше единицы на ВСЕХ двадцати подгонках
(медиана 2.93), значит механическое чтение формулы НЕ ПОДТВЕРЖДЕНО: любая
из трёх форм недооценивает время на глубоких коленах. Формула остаётся
предсказателем ПОРЯДКА (rho +0.84 на отложенных кандидатах), но объяснением
механики она не стала, и выдавать её за объяснение нельзя.

ЧТО ПРИБОР НЕ ДЕЛАЕТ И ГДЕ ГРАНИЦА КОРПУСА:
  * ОН НИЧЕГО НЕ ОТБИРАЕТ. Предпроверка ранжирования печатается, отбор не
    производится; формула - утверждение о предсказуемости, а не рекомендация
    конфига.
  * ПОТОЛОК КОЛЕН, ВОРОТА СПРЕДА И ФИЛЬТР СВЕЧИ В ЭТОМ ПУЛЕ НЕ ВАРЬИРУЮТСЯ
    (max_open_orders 15, max_spread 50, candles_for_open_first_order 0 у всех
    500 карточек - проверено и напечатано в отчёте). Их влияние этим корпусом
    НЕ ИЗМЕРЕНО; формула лишь показывает, что обрезание суммы на N-м слагаемом
    и есть математическая роль потолка.
  * ГЭПОВАЯ ВЕТКА ЛОТА В АРИФМЕТИКЕ НЕ УЧТЕНА. При разрыве движок ставит
    лестницу отложенными с увеличенным лотом (gap_control = op_stop,
    gap_lot_koef), и у 3 наблюдений из 1000 факт вышел ВЫШЕ полной
    арифметической лестницы - до 1.37 от неё.
  * ОДНО ОКНО И ПЯТЬ СИМВОЛОВ - ГРАНИЦА КОРПУСА. Половины окна не являются
    независимыми наблюдениями.
  * lot_seconds - это ЛОТЫ на ВРЕМЯ, не маржа и не деньги. Перевод в деньги
    (своп) живёт в scripts/t359_carry_price.py и здесь не делается.

    python -X utf8 scripts/t363_geometry.py --extract    # перечитать карточки
    python -X utf8 scripts/t363_geometry.py --report     # собрать отчёт
    python -X utf8 scripts/t363_geometry.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.lot_tiers import (  # noqa: E402
    LotTierSettings, cumulative_lot_multiplier)
from python_bridge.engine import tiers as engine_tiers  # noqa: E402

import rank_signal  # noqa: E402  (сосед по scripts/)

#: пулы T-274: сто РАЗНЫХ конфигов одного символа на одном четырёхлетнем окне
POOLS = (
    ("AUDCAD", "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"),
    ("EURCHF", "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30"),
    ("EURGBP", "run_catalog/T274_POOL_BUY_EURGBP_PAD0p30"),
    ("GBPCHF", "run_catalog/T274_POOL_SELL_GBPCHF_PAD0p30"),
    ("NZDUSD", "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30"),
)

CACHE = os.path.join(ROOT, "docs", "reports", "T363_geometry.json")
REPORT = os.path.join(ROOT, "docs", "reports", "T363_geometry.txt")

HOUR = 3600.0

#: ЛОВУШКА ИМЁН T-321 СОБЛЮДЕНА ЗДЕСЬ И ТОЛЬКО ЗДЕСЬ: слева имя в КОНФИГЕ
#: карточки (SupervisorConfig, без суффикса стороны), справа имя в ДВИЖКЕ
#: (EngineSettings). Отображение списано с python_bridge/config.py:319-382 и
#: :461-465, а не восстановлено по памяти. Чтение чужого словаря по наитию даёт
#: правдоподобные нули: mult_start_base это multi_lots_level1, а не
#: "multi_lots_level1_base", и такого поля в конфиге нет вовсе.
CFG2ENG = {
    "grid_step_base_pips": "grid_step",
    "take_proffit_base_pips": "take_proffit",
    "multi_lots_factor_base": "multi_lots_factor",
    "mult_stop_base": "mult_stop",
    "max_lot_base": "max_lot",
    "grid_add_pips_base": "grid_value",
    "grid_level_base": "grid_level",
    "grid_level2_start_base": "grid_level2",
    "grid_level2_add_pips_base": "grid_level2_add_pips",
    "grid_level3_base": "grid_level3",
    "grid_level3_add_pips_base": "grid_level3_add_pips",
    "grid_stop_base": "grid_stop",
    "mult_start_base": "multi_lots_level1",
    "multi_lots_level2_start_base": "multi_lots_level2",
    "multi_lots_level2_corr_base": "multi_lots_level2_corr",
    "multi_lots_level3_base": "multi_lots_level3",
    "multi_lots_level3_corr_base": "multi_lots_level3_corr",
    "mult4_base": "mult4",
    "mult4_add_base": "mult4_add",
    "take_proffit_level1_base": "take_proffit_level1",
    "take_proffit_level1_corr_base": "take_proffit_level1_corr",
    "take_proffit_level2_base": "take_proffit_level2",
    "take_proffit_level2_corr_base": "take_proffit_level2_corr",
    "take_proffit_level3_base": "take_proffit_level3",
    "take_proffit_level3_fix_pips_base": "take_proffit_level3_fix_pips",
    "lots_base": "lots",
    "max_open_orders_base": "max_open_orders",
}

#: поля, которые в пуле действительно разыграны (остальные постоянны и названы
#: в отчёте поимённо, чтобы «не измерено» не выглядело как «не влияет»)
GEOM_FIELDS = ("grid_step", "grid_value", "grid_level2", "grid_level2_add_pips",
               "take_proffit", "take_proffit_level1", "take_proffit_level1_corr",
               "lots", "multi_lots_factor", "multi_lots_level1", "mult_stop",
               "multi_lots_level2", "multi_lots_level2_corr", "max_lot")

#: поля, про которые надо ДОКАЗАТЬ, что они в пуле постоянны, - иначе «не
#: измерено» прочтётся как «не влияет». Их значения печатаются в шапке отчёта.
CONST_FIELDS = ("max_open_orders", "grid_level", "grid_stop", "grid_level3",
                "take_proffit_level3", "mult4", "multi_lots_level3")


class Shim(object):
    """Утиный EngineSettings ровно на те поля, которые читают tiers.*.

    Настоящий EngineSettings не конструируется намеренно: он требует символа,
    спецификации и ещё десятка величин, которых в этой арифметике нет, а
    tiers.grid_step_pips/tp_pips читают только перечисленные атрибуты.
    """

    def __init__(self, eng: dict):
        for k, v in eng.items():
            setattr(self, k, v)


def eng_of(cfg: dict, side: str) -> dict:
    """{имя поля движка: значение} для одной стороны карточки."""
    out = {}
    for base, name in CFG2ENG.items():
        out[name] = cfg.get("%s_%s" % (base, side))
    return out


def normalize_lot(lot: float, lot_exp: int = 2) -> float:
    """NormalizeDouble движка: половина округляется ОТ нуля (tick_core:_normalize_lot)."""
    scale = 10 ** lot_exp
    return math.floor(lot * scale + 0.5) / scale


def ladder(eng: dict) -> dict:
    """Лестница конфига: лот и расстояние каждого колена. Ни одного прогона.

    lot(k) - тем же кодом, что и движок: cumulative_lot_multiplier, затем
    коэффициентный кап max_lot x base (tick_core.py:727-728), затем округление.
    D(k)   - сумма grid_step_pips(s, j) по j=2..k: шаг до колена j движок берёт
    от НОМЕРА СЛЕДУЮЩЕГО колена (tick_core.py:2552).
    """
    s = Shim(eng)
    tier = LotTierSettings(
        multi_lots_level1=int(eng.get("multi_lots_level1") or 0),
        multi_lots_factor=float(eng.get("multi_lots_factor") or 1.0),
        multi_lots_level2=int(eng.get("multi_lots_level2") or 0),
        multi_lots_level2_corr=float(eng.get("multi_lots_level2_corr") or 0.0),
        multi_lots_level3=int(eng.get("multi_lots_level3") or 0),
        multi_lots_level3_corr=float(eng.get("multi_lots_level3_corr") or 0.0),
        mult4=int(eng.get("mult4") or 0),
        mult4_add=float(eng.get("mult4_add") or 0.0),
        mult_stop=int(eng.get("mult_stop") or 0),
    )
    base = normalize_lot(float(eng.get("lots") or 0.01))
    cap = float(eng.get("max_lot") or 0.0)
    n = int(eng.get("max_open_orders") or 0)
    lots, dist, tps = [], [], []
    d = 0.0
    for k in range(1, n + 1):
        raw = base * cumulative_lot_multiplier(tier, k, "last_order")
        # ПЕРВОЕ КОЛЕНО КАП НЕ РЕЖЕТ: _lot_for_level возвращает _base_lot()
        # РАНЬШЕ строки с min(lot, max_lot x base) (tick_core.py:715-728). Без
        # этой оговорки конфиг с max_lot ниже единицы получает первое колено
        # меньше базового лота, и лестница уходит ниже реальной - проверено на
        # 9 наблюдениях из 1000, где иначе экспозиция выходила ВЫШЕ полной
        # лестницы, чего быть не может.
        if cap != 0.0 and k > 1:
            raw = min(raw, cap * base)
        lots.append(normalize_lot(raw))
        if k >= 2:
            d += float(engine_tiers.grid_step_pips(s, k))
        dist.append(d)
        tps.append(float(engine_tiers.tp_pips(s, k)))
    return {"lots": lots, "dist": dist, "tp": tps,
            "sum_lots": sum(lots), "width": dist[-1] if dist else 0.0}


# ------------------------------------------------------------------ карточки --

def _epoch(iso: str) -> float:
    import numpy as np
    return float(np.array([iso], dtype="datetime64[ns]")
                 .astype("datetime64[s]").astype("int64")[0])


def card_rows(path: str, symbol: str) -> list:
    """Две строки на карточку - по одной на сторону. Только чтение.

    ДВА РАЗРЕЗА ОКНА, И ЭТО НЕ ПРИДИРКА. Уровень экспозиции - величина НА
    ВРЕМЯ, и относить всю корзину к половине по времени ЗАКРЫТИЯ (так делал
    T-359 для концентрации, где это естественно) для уровня искажает счёт тем
    сильнее, чем дольше живут корзины. Поэтому считается и честный разрез: по
    часовой кривой margin_close, которая внутри символа пропорциональна числу
    открытых лотов (проверено на 12 карточках GBPCHF: corr(log) = 0.9999,
    коэффициент 284-301 у buy и 267-274 у sell). Кривая делится по часам, и
    доля переводится обратно в лоты собственным коэффициентом карточки.
    """
    import numpy as np
    from python_bridge.catalog import cardfile
    d = cardfile.read_json(path)
    pl = d.get("payload") or {}
    cfg = d.get("config") or {}
    hc = pl.get("hourly_curves") or {}
    ep = (hc.get("long") or {}).get("hour_epoch") or []
    if not ep:
        return []
    t0, t1 = float(ep[0]), float(ep[-1]) + HOUR
    mid = 0.5 * (t0 + t1)
    out = []
    for side, want, key in (("buy", 1, "long"), ("sell", -1, "short")):
        cyc = [c for c in (pl.get("cycles") or [])
               if int(c.get("direction") or 0) == want]
        if not cyc:
            continue
        cur = hc.get(key) or {}
        hep = np.asarray(cur.get("hour_epoch") or [], dtype=float)
        mg = np.asarray([np.nan if v is None else float(v)
                         for v in (cur.get("margin_close") or [])], dtype=float)
        m_all = float(np.nanmean(mg)) if mg.size and not np.all(np.isnan(mg)) else 0.0
        half = hep < mid
        m_a = float(np.nanmean(mg[half])) if half.any() else 0.0
        m_b = float(np.nanmean(mg[~half])) if (~half).any() else 0.0
        ls = sum(float(c.get("lot_seconds") or 0.0) for c in cyc)
        pr = sum(float(c.get("profit") or 0.0) for c in cyc)
        lsa = lsb = pra = prb = 0.0
        na = nb = 0
        for c in cyc:
            ct = c.get("close_time")
            e = _epoch(ct) if ct else t1
            if e < mid:
                lsa += float(c.get("lot_seconds") or 0.0)
                pra += float(c.get("profit") or 0.0)
                na += 1
            else:
                lsb += float(c.get("lot_seconds") or 0.0)
                prb += float(c.get("profit") or 0.0)
                nb += 1
        # ДОЛЯ ЛОТО-СЕКУНД В ГЛУБОКИХ КОРЗИНАХ. Наблюдаемо только по КОРЗИНЕ
        # (её максимальной глубине), а не по колену: почасовой глубины в
        # карточке нет. Это ВЕРХНЯЯ оценка вклада глубоких колен - в глубокой
        # корзине есть и время, проведённое мелкой.
        deep = {}
        for lim in (5, 9, 12):
            deep[lim] = (sum(float(c.get("lot_seconds") or 0.0) for c in cyc
                             if int(c.get("levels") or 0) >= lim) / ls) if ls else 0.0
        eng = eng_of(cfg, side)
        lad = ladder(eng)
        exp_full = ls / (t1 - t0)
        cal = (exp_full / m_all) if m_all else 0.0     # лотов на единицу маржи
        out.append({
            "leg": "%s %s" % (symbol, side), "symbol": symbol, "side": side,
            "key": d.get("key") or os.path.basename(path),
            "window_s": t1 - t0,
            "exposure": exp_full,
            "deep5": deep[5], "deep9": deep[9], "deep12": deep[12],
            "max_levels": max(int(c.get("levels") or 0) for c in cyc),
            "margin_mean": m_all,
            "exposure_ma": cal * m_a, "exposure_mb": cal * m_b,
            "exposure_a": lsa / (mid - t0), "exposure_b": lsb / (t1 - mid),
            "income": pr, "income_a": pra, "income_b": prb,
            "baskets": len(cyc), "baskets_a": na, "baskets_b": nb,
            "trades": int((pl.get("metrics") or {}).get("trades") or 0),
            "eng": {k: eng.get(k) for k in GEOM_FIELDS},
            "const": {k: eng.get(k) for k in CONST_FIELDS},
            "spread_gate": cfg.get("max_spread"),
            "candle_filter": cfg.get("candles_for_open_first_order"),
            "tp_type": cfg.get("tp_type_base_%s" % side),
            "max_open_orders": eng.get("max_open_orders"),
            "sum_lots": lad["sum_lots"], "width": lad["width"],
            "lots_ladder": lad["lots"], "dist_ladder": lad["dist"],
        })
    return out


def extract(limit: int = 0) -> dict:
    rows, const = [], {}
    for symbol, rel in POOLS:
        paths = sorted(glob.glob(os.path.join(ROOT, rel, "*.json*")))
        if limit:
            paths = paths[:limit]
        for p in paths:
            rows.extend(card_rows(p, symbol))
        print("[t363] %s: карточек %d" % (symbol, len(paths)), flush=True)
    # что в пуле НЕ разыграно - называется поимённо, иначе «не измерено»
    # прочтётся как «не влияет»
    for f in CONST_FIELDS:
        const[f] = sorted({r["const"].get(f) for r in rows}, key=repr)
    for f, name in (("spread_gate", "max_spread"),
                    ("candle_filter", "candles_for_open_first_order"),
                    ("tp_type", "tp_type")):
        const[name] = sorted({r.get(f) for r in rows}, key=repr)
    return {"rows": rows, "const": const}


# ---------------------------------------------------------------- арифметика --

def _mean(v):
    return sum(v) / len(v) if v else 0.0


def _median(v):
    v = sorted(v)
    n = len(v)
    if not n:
        return 0.0
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def occupancy_pred(row: dict, lam: float) -> float:
    """SUM lot(k) * exp(-D(k)/L) - вся геометрия конфига в одном числе."""
    s = 0.0
    for lot, d in zip(row["lots_ladder"], row["dist_ladder"]):
        s += lot * math.exp(-d / lam)
    return s


def occupancy_pow(row: dict, lam: float, alpha: float) -> float:
    """То же со СТЕПЕННЫМ хвостом: (1 + D(k)/L)^-alpha.

    Семейство выбрано не для красоты подгонки: хвост экскурсий у этого корпуса
    степенной (индекс ~1.35 у золота, замер по тиковой ленте), и экспонента
    систематически недооценивает время, проведённое на глубоких коленах -
    видно по тому, что свободный множитель у экспоненты вылезает ЗА ЕДИНИЦУ,
    хотя по смыслу это доля времени в рынке.
    """
    s = 0.0
    for lot, d in zip(row["lots_ladder"], row["dist_ladder"]):
        s += lot * (1.0 + d / lam) ** (-alpha)
    return s


LAM_GRID = tuple(2.0 * (1.35 ** i) for i in range(28))        # ~2..8000 пипсов
#: сетка alpha доведена до 53 НЕ ради точности, а чтобы подгонка не упиралась в
#: край: при первой сетке (до 4.6) alpha вставала на границе у 17 подгонок из 20,
#: и такое "значение" есть край сетки, а не измерение. С широкой сеткой медиана
#: R2 не изменилась (0.745), а на границе остались 3 из 20.
ALPHA_GRID = tuple(0.2 * (1.25 ** i) for i in range(26))      # ~0.2..53
#: доля времени, которую колено проводит открытым "навсегда" - проверялась как
#: отдельная форма; см. fit_floor
FLOOR_GRID = (0.0, 0.005, 0.01, 0.02, 0.04, 0.08, 0.15, 0.25, 0.4)


def _fit_scale(rows: list, shape) -> tuple:
    """A по МНК в логарифмах при заданной форме: одна величина в явном виде."""
    ys = [math.log(r["exposure"]) for r in rows]
    xs = []
    for r in rows:
        p = shape(r)
        if p <= 0:
            return None, float("inf")
        xs.append(math.log(p))
    a = _mean([ys[i] - xs[i] for i in range(len(ys))])
    return math.exp(a), sum((ys[i] - xs[i] - a) ** 2 for i in range(len(ys)))


def fit_exp(rows: list) -> dict:
    best = {"sse": float("inf")}
    for lam in LAM_GRID:
        amp, sse = _fit_scale(rows, lambda r, l=lam: occupancy_pred(r, l))
        if sse < best["sse"]:
            best = {"lam": lam, "amp": amp, "sse": sse}
    return best


def fit_pow(rows: list) -> dict:
    best = {"sse": float("inf")}
    for lam in LAM_GRID:
        for al in ALPHA_GRID:
            amp, sse = _fit_scale(rows, lambda r, l=lam, a=al: occupancy_pow(r, l, a))
            if sse < best["sse"]:
                best = {"lam": lam, "alpha": al, "amp": amp, "sse": sse}
    return best


def occupancy_floor(row: dict, lam: float, f: float) -> float:
    """Экспонента С ПОЛОМ: доля f времени колено открыто «навсегда».

    Форма мотивирована висяком: одна корзина может простоять на дне лестницы всё
    окно (измерено: GBPCHF buy pool_11c54829 - одна корзина, 15 колен,
    35 945 часов). Проверена и НИЧЕГО НЕ ДАЛА - подгонка выбирает f = 0 на
    17 разрезах из 20; печатается ради этого отрицательного результата.
    """
    s = 0.0
    for lot, d in zip(row["lots_ladder"], row["dist_ladder"]):
        s += lot * (f + (1.0 - f) * math.exp(-d / lam))
    return s


def fit_floor(rows: list) -> dict:
    best = {"sse": float("inf")}
    for lam in LAM_GRID:
        for f in FLOOR_GRID:
            amp, sse = _fit_scale(rows, lambda r, l=lam, q=f: occupancy_floor(r, l, q))
            if sse < best["sse"]:
                best = {"lam": lam, "floor": f, "amp": amp, "sse": sse}
    return best


def half_distance(p: dict) -> float:
    """Расстояние, на котором колено открыто ПОЛОВИНУ времени, в пипсах.

    Сами L и alpha определены плохо (большое L с большим alpha есть та же
    экспонента с масштабом L/alpha), а вот полурасстояние определено хорошо -
    и именно оно читается как правило.
    """
    return p["lam"] * (2.0 ** (1.0 / p["alpha"]) - 1.0)


def pred_exp(row: dict, p: dict) -> float:
    return p["amp"] * occupancy_pred(row, p["lam"])


def pred_pow(row: dict, p: dict) -> float:
    return p["amp"] * occupancy_pow(row, p["lam"], p["alpha"])


def pred_floor(row: dict, p: dict) -> float:
    return p["amp"] * occupancy_floor(row, p["lam"], p["floor"])


def r2_of(rows: list, pred, log: bool = True) -> float:
    """Доля объяснённой дисперсии. ВНИМАНИЕ: в уровнях величина тяжелохвостая,
    один кандидат с экспозицией в тридцать раз выше медианы решает всё - это
    сказано в отчёте, а не спрятано."""
    if log:
        ys = [math.log(r["exposure"]) for r in rows]
        pr = [math.log(max(pred(r), 1e-12)) for r in rows]
    else:
        ys = [r["exposure"] for r in rows]
        pr = [pred(r) for r in rows]
    mu = _mean(ys)
    sst = sum((y - mu) ** 2 for y in ys)
    sse = sum((ys[i] - pr[i]) ** 2 for i in range(len(ys)))
    return 1.0 - sse / sst if sst else 0.0


def ols(x_rows: list, y: list) -> list:
    """МНК со свободным членом. numpy есть везде, где есть карточки."""
    import numpy as np
    a = np.array([[1.0] + list(r) for r in x_rows], dtype=float)
    b = np.array(y, dtype=float)
    sol, _, _, _ = np.linalg.lstsq(a, b, rcond=None)
    return [float(v) for v in sol]


def split(rows: list) -> tuple:
    """Половины КАНДИДАТОВ (не окна): чёт/нечет по порядку ключа.

    Разрез по ключу, а не по метрике: иначе обучающая половина была бы отобрана
    тем самым свойством, которое проверяется.
    """
    srt = sorted(rows, key=lambda r: r["key"])          # rank:ok - порядок ключа, не метрика
    return srt[0::2], srt[1::2]


LOGF = ("grid_step", "take_proffit", "lots", "multi_lots_factor", "max_lot")


def elasticities(rows: list) -> dict:
    """Эластичности внутри ноги: d log(экспозиция) / d log(поле)."""
    xs, ys = [], []
    for r in rows:
        e = r["eng"]
        v = []
        bad = False
        for f in LOGF:
            x = float(e.get(f) or 0.0)
            if x <= 0:
                bad = True
                break
            v.append(math.log(x))
        if bad:
            continue
        v.append(float(e.get("multi_lots_level1") or 0.0))
        xs.append(v)
        ys.append(math.log(r["exposure"]))
    if len(xs) < len(LOGF) + 3:
        return {}
    c = ols(xs, ys)
    names = list(LOGF) + ["multi_lots_level1"]
    return {"n": len(xs), "coef": dict(zip(names, c[1:])), "const": c[0]}


def elasticities_centered(rows: list) -> dict:
    """То же, но логарифм экспозиции центрирован ВНУТРИ ноги.

    Иначе коэффициенты впитают несоизмеримость символов: лот GBPCHF и лот
    AUDCAD - разные деньги, и общая константа для них не имеет смысла.
    Свободный член тут не нужен и не используется: перенос судится РАНГОМ.
    """
    mus = {}
    for r in rows:
        mus.setdefault(r["leg"], []).append(math.log(r["exposure"]))
    mus = {k: _mean(v) for k, v in mus.items()}
    xs, ys = [], []
    for r in rows:
        e = r["eng"]
        v, bad = [], False
        for f in LOGF:
            x = float(e.get(f) or 0.0)
            if x <= 0:
                bad = True
                break
            v.append(math.log(x))
        if bad:
            continue
        v.append(float(e.get("multi_lots_level1") or 0.0))
        xs.append(v)
        ys.append(math.log(r["exposure"]) - mus[r["leg"]])
    c = ols(xs, ys)
    names = list(LOGF) + ["multi_lots_level1"]
    return {"n": len(xs), "coef": dict(zip(names, c[1:])), "const": c[0]}


def pred_reg_shape(row: dict, e: dict) -> float:
    """Форма предсказания без свободного члена - для ранга на чужой ноге."""
    v = 0.0
    for f in LOGF:
        v += e["coef"][f] * math.log(max(float(row["eng"].get(f) or 0.0), 1e-9))
    v += e["coef"]["multi_lots_level1"] * float(row["eng"].get("multi_lots_level1") or 0.0)
    return v


def pred_reg(row: dict, e: dict) -> float:
    """Предсказание регрессии эластичностей, в тех же лотах."""
    v = e["const"]
    for f in LOGF:
        x = float(row["eng"].get(f) or 0.0)
        v += e["coef"][f] * math.log(max(x, 1e-9))
    v += e["coef"]["multi_lots_level1"] * float(row["eng"].get("multi_lots_level1") or 0.0)
    return math.exp(v)


# ------------------------------------------------------------------- отчёт --

def by_leg(rows: list) -> dict:
    out = {}
    for r in rows:
        out.setdefault(r["leg"], []).append(r)
    return out


def report(data: dict) -> str:
    rows = data["rows"]
    legs = by_leg(rows)
    o = io.StringIO()
    w = o.write
    w("T-363. ЭКСПОЗИЦИЯ ПО ГЕОМЕТРИИ: СЧИТАЕТСЯ ЛИ ИСКОМОЕ АРИФМЕТИКОЙ\n")
    w("=" * 78 + "\n")
    w("20.09.2026. Ни одного прогона движка: только чтение уже посчитанных\n")
    w("карточек и арифметика по ним.\n\n")
    w("КОРПУС: пул T-274, %d карточек, окно 2022-06-01..2026-07-01 (~4 года),\n"
      % (len(rows) // 2))
    w("обе стороны каждой карточки с НЕЗАВИСИМО разыгранной геометрией -\n")
    w("итого %d наблюдений вида (геометрия стороны -> экспозиция стороны).\n" % len(rows))
    w("УРОВЕНЬ ЭКСПОЗИЦИИ = сумма cycles[].lot_seconds стороны / длина окна,\n")
    w("то есть среднее число лотов в рынке. Внутри ноги, между ногами не\n")
    w("сравнивается.\n\n")
    w("НЕ РАЗЫГРАНО В ЭТОМ ПУЛЕ (значит НЕ ИЗМЕРЕНО, а не «не влияет») - все\n")
    w("значения, встреченные на %d наблюдениях:\n" % len(rows))
    for f, vals in sorted(data.get("const", {}).items()):
        w("    %-32s %s\n" % (f, vals))
    w("\n@@КОРОТКИЙ_ОТВЕТ@@\n")

    # --- A. есть ли что искать
    w("\nA. ЕСТЬ ЛИ ЧТО ИСКАТЬ: РАЗБРОС ЭКСПОЗИЦИИ ВНУТРИ НОГИ\n")
    w("-" * 78 + "\n")
    w("%-14s %5s %10s %10s %10s %8s %9s\n"
      % ("нога", "канд", "мин", "медиана", "макс", "макс/мин", "корзин"))
    for leg in sorted(legs):
        v = [r["exposure"] for r in legs[leg]]
        b = [r["baskets"] for r in legs[leg]]
        lo, hi = min(v), max(v)
        w("%-14s %5d %10.4f %10.4f %10.4f %8.1f %9d\n"
          % (leg, len(v), lo, _median(v), hi, (hi / lo) if lo else 0.0, sum(b)))
    w("(колонка «корзин» - сколько корзин стороны прочитано на всю ногу; она\n")
    w(" здесь вместо колонки сделок: экспозиция считается по корзинам.)\n")
    over = [r for r in rows if r["exposure"] > r["sum_lots"]]
    rat = sorted(r["exposure"] / r["sum_lots"] for r in rows if r["sum_lots"] > 0)
    w("\nСВЕРКА АРИФМЕТИКИ ЛЕСТНИЦЫ С ФАКТОМ: полная лестница (все %s колен\n"
      % sorted({r["max_open_orders"] for r in rows}))
    w("открыты всегда) есть верхняя граница средней экспозиции. Отношение\n")
    w("факт/лестница: медиана %.3f, девятая десятая %.3f, максимум %.3f.\n"
      % (rat[len(rat) // 2], rat[int(0.9 * len(rat))], rat[-1]))
    w("ГРАНИЦУ ПЕРЕШЛИ %d НАБЛЮДЕНИЯ ИЗ %d - и это не описка в чтении полей, а\n"
      % (len(over), len(rows)))
    w("гэповая ветка лота (gap_control = op_stop, gap_lot_koef): при разрыве\n")
    w("движок ставит лестницу отложенными с УВЕЛИЧЕННЫМ лотом, и она в\n")
    w("арифметике колен не учтена:\n")
    for r in over:
        w("    %-14s %-14s факт %.4f против лестницы %.4f\n"
          % (r["leg"], r["key"], r["exposure"], r["sum_lots"]))

    # --- B. предпроверка ранжирования
    w("\n\nB. ПЕРЕНОСИТСЯ ЛИ УРОВЕНЬ МЕЖДУ ПОЛОВИНАМИ ОКНА (предпроверка ранга)\n")
    w("-" * 78 + "\n")
    w("Окно каждой карточки режется пополам по времени. Разрезов ДВА, и они\n")
    w("дают разный ответ, поэтому печатаются оба:\n")
    w("  ПО КРИВОЙ  - средняя margin_close стороны по часам половины, переведённая\n")
    w("               в лоты собственным коэффициентом карточки. Уровень есть\n")
    w("               величина НА ВРЕМЯ, и это её честный разрез.\n")
    w("  ПО ЗАКРЫТИЮ- вся корзина относится к половине по времени закрытия, как\n")
    w("               считал T-359 (для КОНЦЕНТРАЦИИ это естественно, для уровня\n")
    w("               нет: долгая корзина целиком падает во вторую половину).\n")
    w("Пороги scripts/rank_signal.py: rho > 0.4 И drift/spread < 1.0.\n")
    w("Обе стороны разреза печатаются: 17.09 разворот разреза переворачивал выводы.\n\n")
    w("%-14s %-10s %6s %8s %9s %9s %7s  %s\n"
      % ("нога", "разрез", "канд", "rho", "spread", "drift", "d/s", "вердикт"))
    tally = {}
    for leg in sorted(legs):
        rs = sorted(legs[leg], key=lambda r: r["key"])   # rank:ok - порядок ключа
        for how, ka, kb in (("по кривой", "exposure_ma", "exposure_mb"),
                            ("по закрыт", "exposure_a", "exposure_b")):
            a = [r[ka] for r in rs]
            b = [r[kb] for r in rs]
            for tag, x, y in (("вперёд", a, b), ("назад", b, a)):
                s = rank_signal.signal(x, y, leg)
                tally[(how, tag)] = tally.get((how, tag), 0) + (1 if s.get("allowed") else 0)
                w("%-14s %-10s %6d %+8.3f %9.4f %9.4f %7s  %s %s\n"
                  % (leg, how, s["n"], s.get("rho", 0.0), s.get("spread", 0.0),
                     s.get("drift", 0.0),
                     ("%.2f" % s["ratio"]) if s.get("ratio") is not None else "-",
                     tag, s["verdict"]))
        w("\n")
    w("ИТОГ ПРЕДПРОВЕРКИ (ног из %d, где ранг пригоден):\n" % len(legs))
    for how in ("по кривой", "по закрыт"):
        w("    %-10s вперёд %d, назад %d\n"
          % (how, tally.get((how, "вперёд"), 0), tally.get((how, "назад"), 0)))
    w("СРАВНЕНИЕ С T-359: там КОНЦЕНТРАЦИЯ экспозиции не прошла предпроверку ни\n")
    w("на одной ноге из пяти ни в одну сторону. Здесь мерится УРОВЕНЬ, и это\n")
    w("другая величина.\n")

    # --- C. что двигает экспозицию
    w("\n\nC. ЧТО ДВИГАЕТ ЭКСПОЗИЦИЮ: РАНГОВАЯ СВЯЗЬ ПОЛЯ С УРОВНЕМ\n")
    w("-" * 78 + "\n")
    w("Спирмен между значением поля и экспозицией внутри ноги, %d кандидатов.\n"
      % len(next(iter(legs.values()))))
    heads = ["grid_step", "take_proffit", "lots", "multi_lots_factor",
             "multi_lots_level1", "mult_stop", "max_lot", "grid_value",
             "multi_lots_level2", "multi_lots_level2_corr"]
    w("%-14s" % "нога" + "".join("%9s" % h[:8] for h in heads) + "\n")
    for leg in sorted(legs):
        rs = legs[leg]
        line = "%-14s" % leg
        for h in heads:
            x = [float(r["eng"].get(h) or 0.0) for r in rs]
            y = [r["exposure"] for r in rs]
            line += "%+9.2f" % rank_signal.spearman(x, y)
        w(line + "\n")
    w("\nЭЛАСТИЧНОСТИ (МНК в логарифмах внутри ноги): на сколько процентов\n")
    w("меняется экспозиция при росте поля на 1%; последняя колонка - НЕ\n")
    w("эластичность, а сдвиг на одно колено ярусa множителя.\n\n")
    w("%-14s %9s %9s %9s %9s %9s %11s %7s\n"
      % ("нога", "шаг", "тейк", "лот", "множит", "кап", "ярус мн-ля", "R2"))
    for leg in sorted(legs):
        e = elasticities(legs[leg])
        if not e:
            continue
        c = e["coef"]
        ys = [math.log(r["exposure"]) for r in legs[leg]]
        w("%-14s %+9.2f %+9.2f %+9.2f %+9.2f %+9.2f %+11.3f %7s\n"
          % (leg, c["grid_step"], c["take_proffit"], c["lots"],
             c["multi_lots_factor"], c["max_lot"], c["multi_lots_level1"],
             "%.2f" % _fit_r2(legs[leg], e)))
    w("\n(R2 здесь ВНУТРИВЫБОРОЧНЫЙ - это описание, а не предсказание;\n")
    w(" предсказание на отложенных кандидатах в разделе D.)\n")

    # --- D. правило и его проверка на отложенных
    w("\n\nD. ПРАВИЛО И ЕГО ПРОВЕРКА НА ОТЛОЖЕННЫХ КАНДИДАТАХ\n")
    w("-" * 78 + "\n")
    w("ЧЕТЫРЕ ПРЕДСКАЗАТЕЛЯ, ОДНА И ТА ЖЕ ОТЛОЖЕННАЯ ПОЛОВИНА КАНДИДАТОВ:\n")
    w("  ЛЕСТН-ЭКСП  E = A * SUM_k lot(k) * exp(-D(k)/L)            2 величины\n")
    w("  ЛЕСТН-СТЕП  E = A * SUM_k lot(k) * (1 + D(k)/L)^-alpha     3 величины\n")
    w("  ЛЕСТН-ПОЛ   E = A * SUM_k lot(k) * (f + (1-f) exp(-D(k)/L)) 3 величины\n")
    w("  РЕГРЕССИЯ   log E по логарифмам пяти полей плюс ярус       7 величин\n")
    w("lot(k) и D(k) считаются кодом ДВИЖКА (lot_tiers.cumulative_lot_multiplier,\n")
    w("кап min(lot, max_lot x base), tiers.grid_step_pips) - не подгоняются.\n")
    w("Всё оценивается на ОБУЧАЮЩЕЙ половине кандидатов, R2 печатается на\n")
    w("ДРУГОЙ. Кандидаты режутся чёт/нечет по ключу карточки, не по метрике.\n")
    w("R2 лог - в логарифмах; в уровнях величина тяжелохвостая и R2 там срывается\n")
    w("в минус на одном кандидате, поэтому печатается ещё и ранговая связь\n")
    w("предсказания с правдой (rho) - она к хвосту не чувствительна.\n\n")
    w("%-14s %5s %9s %7s %6s %7s %7s %7s %7s %8s\n"
      % ("нога", "разр", "полурасст", "alpha", "A", "R2 эксп", "R2 степ",
         "R2 пол", "R2 регр", "rho степ"))
    acc = {"exp": [], "pow": [], "flo": [], "reg": [], "rho_pow": [],
           "rho_reg": [], "d50": [], "alpha": [], "amp": [], "f0": [],
           "dev": []}
    for leg in sorted(legs):
        aa, bb = split(legs[leg])
        for tag, tr, te in (("A->B", aa, bb), ("B->A", bb, aa)):
            pe = fit_exp(tr)
            pp = fit_pow(tr)
            pf = fit_floor(tr)
            pr = elasticities(tr)
            r_e = r2_of(te, lambda r: pred_exp(r, pe))
            r_p = r2_of(te, lambda r: pred_pow(r, pp))
            r_f = r2_of(te, lambda r: pred_floor(r, pf))
            r_r = r2_of(te, lambda r: pred_reg(r, pr)) if pr else float("nan")
            rho_p = rank_signal.spearman([pred_pow(r, pp) for r in te],
                                         [r["exposure"] for r in te])
            rho_r = (rank_signal.spearman([pred_reg(r, pr) for r in te],
                                          [r["exposure"] for r in te]) if pr else 0.0)
            dev = _median([abs(pred_pow(r, pp) / r["exposure"] - 1.0) for r in te])
            for k, v in (("exp", r_e), ("pow", r_p), ("flo", r_f), ("reg", r_r),
                         ("rho_pow", rho_p), ("rho_reg", rho_r),
                         ("d50", half_distance(pp)), ("alpha", pp["alpha"]),
                         ("amp", pp["amp"]), ("f0", pf["floor"]), ("dev", dev)):
                acc[k].append(v)
            w("%-14s %5s %9.0f %7.2f %6.2f %7.3f %7.3f %7.3f %7.3f %+8.2f\n"
              % (leg, tag, half_distance(pp), pp["alpha"], pp["amp"],
                 r_e, r_p, r_f, r_r, rho_p))
    n = len(acc["exp"])
    w("\nСВОД ПО %d ПРОВЕРКАМ (%d ног x 2 направления разреза), медианы:\n"
      % (n, len(legs)))
    w("    R2 на отложенных: экспонента %.3f, степенной хвост %.3f,\n"
      % (_median(acc["exp"]), _median(acc["pow"])))
    w("                      экспонента с полом %.3f, регрессия %.3f\n"
      % (_median(acc["flo"]), _median(acc["reg"])))
    w("    rho предсказания с правдой: степенной %+.2f, регрессия %+.2f;\n"
      % (_median(acc["rho_pow"]), _median(acc["rho_reg"])))
    w("        худший rho степенного %+.2f\n" % min(acc["rho_pow"]))
    w("    ПОЛУРАССТОЯНИЕ: медиана %.0f пипсов (от %.0f до %.0f) - колено,\n"
      % (_median(acc["d50"]), min(acc["d50"]), max(acc["d50"])))
    w("        отстоящее на столько от входа, открыто половину времени.\n")
    w("    alpha медиана %.1f - хвост, а не экспонента: степенная форма выиграла\n"
      % _median(acc["alpha"]))
    w("        у экспоненты на %d проверках из %d.\n"
      % (sum(1 for i in range(n) if acc["pow"][i] > acc["exp"][i]), n))
    w("    ПОЛ f подгонка выбрала нулевым на %d проверках из %d - форма «висяк\n"
      % (sum(1 for v in acc["f0"] if v == 0.0), n))
    w("        держит колено вечно» НЕ УЛУЧШИЛА предсказание. Отрицательный\n")
    w("        результат, и он записан, чтобы не проверять это второй раз.\n")
    w("    A медиана %.2f (от %.2f до %.2f). ЧЕСТНО: A задумывалась как доля\n"
      % (_median(acc["amp"]), min(acc["amp"]), max(acc["amp"])))
    w("        времени в рынке и тогда не могла бы превышать единицу. Она\n")
    w("        превышает её на ВСЕХ %d подгонках, значит механическое чтение\n" % n)
    w("        формулы НЕ ПОДТВЕРЖДЕНО: форма систематически недооценивает\n")
    w("        время на глубоких коленах. Формула работает как ПРЕДСКАЗАТЕЛЬ\n")
    w("        порядка, а не как доказанная механика.\n")

    # --- что формула ГОВОРИТ про потолок колен (предсказание, не измерение)
    w("\nПОТОЛОК КОЛЕН: ЧТО ФОРМУЛА ПРЕДСКАЗЫВАЕТ, РАЗ ИЗМЕРИТЬ ЕГО НЕЧЕМ.\n")
    w("В пуле потолок у всех 15, поэтому НИ ОДНОГО ИЗМЕРЕНИЯ здесь нет. Но\n")
    w("потолок входит в правило как верхний предел суммы, и обрезание считается\n")
    w("той же арифметикой. Ниже - медиана по всем %d наблюдениям отношения\n" % len(rows))
    w("предсказанной экспозиции при потолке N к предсказанной при 15, с\n")
    w("параметрами формы, подогнанными на своей ноге. ЭТО ПРЕДСКАЗАНИЕ, и\n")
    w("проверяется оно одним коротким прогоном, а не кампанией.\n\n")
    shapes = {}
    for leg in sorted(legs):
        shapes[leg] = fit_pow(legs[leg])
    w("%-8s %10s\n" % ("потолок", "доля от 15"))
    for n in (4, 6, 8, 10, 12, 15):
        vals = []
        for r in rows:
            p = shapes[r["leg"]]
            cut = dict(r, lots_ladder=r["lots_ladder"][:n],
                       dist_ladder=r["dist_ladder"][:n])
            full = occupancy_pow(r, p["lam"], p["alpha"])
            vals.append(occupancy_pow(cut, p["lam"], p["alpha"]) / full if full else 1.0)
        w("%-8d %10.3f\n" % (n, _median(vals)))
    w("\nИ СРАЗУ ПРОТИВ ЭТОГО ЧИСЛА - НАБЛЮДАЕМАЯ ВЕЛИЧИНА С ТОЙ ЖЕ КАРТОЧКИ.\n")
    w("Доля лото-секунд, лежащая в КОРЗИНАХ, дошедших до глубины >= N (это\n")
    w("ВЕРХНЯЯ оценка вклада глубоких колен: в глубокой корзине есть и время,\n")
    w("прожитое мелкой; почасовой глубины в карточке нет вовсе):\n\n")
    w("%-8s %12s %12s\n" % ("глубина", "медиана доли", "девятая дес."))
    for lim, key in ((5, "deep5"), (9, "deep9"), (12, "deep12")):
        v = sorted(r[key] for r in rows)
        w("%-8d %12.3f %12.3f\n" % (lim, v[len(v) // 2], v[int(0.9 * len(v))]))
    w("\nЧИСЛА НЕ СХОДЯТСЯ, И ЭТО НЕ ОПИСКА. Формула говорит, что колена глубже\n")
    w("восьмого дают ~2% экспозиции; наблюдаемая доля лото-секунд в корзинах\n")
    w("глубже девятого много больше. Расхождение того же происхождения, что и\n")
    w("A > 1: форма недооценивает время на глубине. Значит строку «доля от 15»\n")
    w("следует читать как НИЖНЮЮ границу того, сколько отнимет потолок, а\n")
    w("настоящая цена потолка ЭТИМ КОРПУСОМ НЕ ИЗМЕРЕНА и требует прогона, где\n")
    w("потолок разыгран. Это и есть кампания, которую стоит ставить вместо\n")
    w("поиска минимума экспозиции.\n")

    # --- две враждебные проверки самого вывода
    w("\nДВЕ ПРОВЕРКИ ПРОТИВ САМОГО ВЫВОДА (иначе это не измерение, а надежда):\n")
    import hashlib

    def hsplit(rows):
        def h(r):
            return int(hashlib.md5(r["key"].encode()).hexdigest(), 16) % 2
        return [r for r in rows if h(r) == 0], [r for r in rows if h(r) == 1]

    r2h, rhoh = [], []
    for leg in sorted(legs):
        aa, bb = hsplit(legs[leg])
        for tr, te in ((aa, bb), (bb, aa)):
            pp = fit_pow(tr)
            r2h.append(r2_of(te, lambda r: pred_pow(r, pp)))
            rhoh.append(rank_signal.spearman([pred_pow(r, pp) for r in te],
                                             [r["exposure"] for r in te]))
    w("  а) ДРУГОЙ РАЗРЕЗ КАНДИДАТОВ (по хешу ключа, а не чёт/нечет): медиана R2\n")
    w("     %.3f, медиана rho %+.2f, худший %+.2f на %d проверках. Вывод не\n"
      % (_median(r2h), _median(rhoh), min(rhoh), len(r2h)))
    w("     держится на одном удачном разрезе.\n")
    r2l, rhol, ns = [], [], []
    for leg in sorted(legs):
        sub = [r for r in legs[leg] if r["eng"]["lots"] == 0.01]
        ns.append(len(sub))
        aa, bb = split(sub)
        for tr, te in ((aa, bb), (bb, aa)):
            if len(tr) < 8 or len(te) < 8:
                continue
            pp = fit_pow(tr)
            r2l.append(r2_of(te, lambda r: pred_pow(r, pp)))
            rhol.append(rank_signal.spearman([pred_pow(r, pp) for r in te],
                                             [r["exposure"] for r in te]))
    w("  б) ТОЛЬКО ОДИН БАЗОВЫЙ ЛОТ (0.01, от %d до %d кандидатов на ногу):\n"
      % (min(ns), max(ns)))
    w("     медиана R2 %.3f, медиана rho %+.2f, худший %+.2f. Правило НЕ\n"
      % (_median(r2l), _median(rhol), min(rhol)))
    w("     сводится к тому, что оно различает размер базового лота.\n")

    # --- перенос правила на ЧУЖУЮ ногу
    w("\nПЕРЕНОС ПРАВИЛА НА ЧУЖОЙ СИМВОЛ (правило, а не список).\n")
    w("Регрессия эластичностей учится на ДЕВЯТИ ногах (в каждой логарифм\n")
    w("экспозиции центрирован по ноге, чтобы несоизмеримость символов не\n")
    w("попала в коэффициенты) и ранжирует сто кандидатов ДЕСЯТОЙ, которую не\n")
    w("видела. Печатается rho предсказанного порядка с настоящим.\n\n")
    w("%-14s %8s %8s\n" % ("нога вне обучения", "rho", "кандидатов"))
    cross = []
    for leg in sorted(legs):
        tr = [r for lg in legs if lg != leg for r in legs[lg]]
        e = elasticities_centered(tr)
        te = legs[leg]
        rho = rank_signal.spearman([pred_reg_shape(r, e) for r in te],
                                   [r["exposure"] for r in te])
        cross.append(rho)
        w("%-14s %+8.2f %8d\n" % (leg, rho, len(te)))
    w("\nмедиана rho переноса на невиданную ногу %+.2f, худшая %+.2f.\n"
      % (_median(cross), min(cross)))

    # --- E. цена низкой экспозиции в доходе
    w("\n\nE. ЧТО ЭТА ГЕОМЕТРИЯ ДЕЛАЕТ С ДОХОДОМ\n")
    w("-" * 78 + "\n")
    w("Доход стороны = сумма cycles[].profit её корзин за всё окно (с издержками,\n")
    w("как их посчитал движок). Колонка корзин обязательна: равный доход,\n")
    w("купленный втрое большим числом корзин, - не равный доход.\n\n")
    w("%-14s %8s %10s %10s %10s %8s %8s %9s %9s\n"
      % ("нога", "rho Э,Д", "доход все", "дох ниж.Э", "дох верх.Э",
         "корз н", "корз в", "Д/Э ниж", "Д/Э верх"))
    worse = 0
    for leg in sorted(legs):
        rs = legs[leg]
        x = [r["exposure"] for r in rs]
        y = [r["income"] for r in rs]
        srt = sorted(rs, key=lambda r: r["exposure"])   # rank:ok - для квартилей, не отбор
        q = max(1, len(srt) // 4)
        lo, hi = srt[:q], srt[-q:]
        ilo, ihi = _median([r["income"] for r in lo]), _median([r["income"] for r in hi])
        if ilo < ihi:
            worse += 1
        w("%-14s %+8.2f %10.0f %10.0f %10.0f %8.0f %8.0f %9.0f %9.0f\n"
          % (leg, rank_signal.spearman(x, y), _median(y), ilo, ihi,
             _median([r["baskets"] for r in lo]),
             _median([r["baskets"] for r in hi]),
             _median([r["income"] / r["exposure"] for r in lo]),
             _median([r["income"] / r["exposure"] for r in hi])))
    w("\n«ниж.Э» - четверть кандидатов с самой низкой экспозицией, «верх.Э» -\n")
    w("самая высокая; «Д/Э» - медиана дохода на единицу экспозиции, то есть\n")
    w("сколько денег приносит один средний лот в рынке за всё окно.\n")
    w("НИЗКАЯ ЭКСПОЗИЦИЯ ОКАЗАЛАСЬ БЕДНЕЕ на %d ногах из %d.\n" % (worse, len(legs)))
    w("Это ОПИСАНИЕ поля, а не отбор: конфиг отсюда не берётся.\n")
    w("\nА ПЕРЕНОСИТСЯ ЛИ САМ ДОХОД - тот же прибор, те же кандидаты, тот же\n")
    w("разрез окна. Это и есть ответ на вопрос, что кампания в принципе может\n")
    w("выбрать, а что нет:\n\n")
    w("%-14s %8s %8s %-34s %8s\n"
      % ("нога", "rho", "d/s впр", "вердикт вперёд", "d/s наз"))
    inc_f = inc_b = 0
    for leg in sorted(legs):
        rs = sorted(legs[leg], key=lambda r: r["key"])    # rank:ok - порядок ключа
        a = [r["income_a"] for r in rs]
        b = [r["income_b"] for r in rs]
        s1 = rank_signal.signal(a, b, leg)
        s2 = rank_signal.signal(b, a, leg)
        inc_f += 1 if s1["allowed"] else 0
        inc_b += 1 if s2["allowed"] else 0
        w("%-14s %+8.3f %8s %-34s %8s\n"
          % (leg, s1.get("rho", 0.0),
             ("%.2f" % s1["ratio"]) if s1.get("ratio") is not None else "-",
             s1["verdict"][:34],
             ("%.2f" % s2["ratio"]) if s2.get("ratio") is not None else "-"))
    w("\nДОХОД: ранг пригоден на %d ногах из %d вперёд и на %d из %d назад.\n"
      % (inc_f, len(legs), inc_b, len(legs)))
    ef = sum(1 for leg in legs if rank_signal.signal(
        [r["exposure_ma"] for r in legs[leg]],
        [r["exposure_mb"] for r in legs[leg]])["allowed"])
    eb = sum(1 for leg in legs if rank_signal.signal(
        [r["exposure_mb"] for r in legs[leg]],
        [r["exposure_ma"] for r in legs[leg]])["allowed"])
    w("УРОВЕНЬ ЭКСПОЗИЦИИ на тех же ногах (раздел B, разрез по кривой):\n")
    w("    %d из %d вперёд и %d из %d назад.\n" % (ef, len(legs), eb, len(legs)))
    w("Переносится то, что задано геометрией. Не переносится то, ради чего\n")
    w("кампанию и ставили бы.\n")

    # --- F. вырождается ли поиск
    w("\n\nF. КУДА ПОИСК ПРИДЁТ: ГДЕ В КОРОБКЕ ЛЕЖИТ НИЗКАЯ ЭКСПОЗИЦИЯ\n")
    w("-" * 78 + "\n")
    w("Медиана поля у четверти кандидатов с самой низкой экспозицией против\n")
    w("четверти с самой высокой, по всем %d ногам вместе (по %d кандидатов\n"
      % (len(legs), len(legs) * (len(next(iter(legs.values()))) // 4)))
    w("в каждой четверти).\n\n")
    w("%-22s %10s %10s %10s %14s\n"
      % ("поле", "ниж.Э", "верх.Э", "весь пул", "разыграно в"))
    for f in ("grid_step", "take_proffit", "lots", "multi_lots_factor",
              "max_lot", "multi_lots_level1", "mult_stop"):
        lo, hi, al = [], [], []
        for leg in legs:
            rs = sorted(legs[leg], key=lambda r: r["exposure"])  # rank:ok - четверти
            q = max(1, len(rs) // 4)
            lo += [float(r["eng"][f]) for r in rs[:q]]
            hi += [float(r["eng"][f]) for r in rs[-q:]]
            al += [float(r["eng"][f]) for r in rs]
        w("%-22s %10.3f %10.3f %10.3f   %6.2f..%-6.2f\n"
          % (f, _median(lo), _median(hi), _median(al), min(al), max(al)))
    share = []
    for leg in legs:
        rs = sorted(legs[leg], key=lambda r: r["exposure"])       # rank:ok - четверти
        share += [r["eng"]["lots"] for r in rs[:max(1, len(rs) // 4)]]
    w("\nДоля кандидатов с базовым лотом 0.01 в нижней четверти: %.0f%% из %d.\n"
      % (100.0 * sum(1 for v in share if v == 0.01) / len(share), len(share)))
    w("Низкая экспозиция лежит НЕ В СЕРЕДИНЕ коробки, а у её края: широкий шаг,\n")
    w("минимальный базовый лот, множитель ниже среднего. Это направление, а не\n")
    w("найденная точка, и оно известно из формулы раздела D без единого прогона.\n")

    ans = io.StringIO()
    a = ans.write
    a("КОРОТКИЙ ОТВЕТ НА ВОПРОС ОПЕРАТОРА (числа - из разделов ниже)\n")
    a("-" * 78 + "\n")
    a("1. ЭКСПОЗИЦИЯ СЧИТАЕТСЯ АРИФМЕТИКОЙ, а не ищется прогонами. Порядок ста\n")
    a("   кандидатов предсказан по конфигу с rho %+.2f на ОТЛОЖЕННОЙ половине\n"
      % _median(acc["rho_pow"]))
    a("   (худшая нога %+.2f), доля объяснённой дисперсии в логарифмах %.2f.\n"
      % (min(acc["rho_pow"]), _median(acc["pow"])))
    a("   Правило, обученное на ДЕВЯТИ ногах, ранжирует невиданную десятую с\n")
    a("   rho %+.2f (худшая %+.2f).\n" % (_median(cross), min(cross)))
    a("   САМ УРОВЕНЬ предсказан хуже порядка: медианный промах %.0f%% от\n"
      % (100.0 * _median(acc["dev"])))
    a("   истинной экспозиции кандидата - на вопрос «во сколько раз этот\n")
    a("   конфиг тяжелее того» правило отвечает, на «сколько именно лотов» нет.\n")
    a("2. УРОВЕНЬ ЭКСПОЗИЦИИ ПЕРЕНОСИТСЯ между половинами окна (%d ног из %d\n"
      % (tally.get(("по кривой", "вперёд"), 0), len(legs)))
    a("   вперёд, %d назад), в отличие от КОНЦЕНТРАЦИИ, забракованной 19.09.\n"
      % tally.get(("по кривой", "назад"), 0))
    a("3. ДОХОД НА ТЕХ ЖЕ КАНДИДАТАХ НЕ ПЕРЕНОСИТСЯ: ранг пригоден лишь на %d\n"
      % inc_f)
    a("   ногах из %d вперёд и %d назад. Кампания, которая ищет минимум\n"
      % (len(legs), inc_b))
    a("   экспозиции, ищет вычислимое; выбрать по деньгам она всё равно не\n")
    a("   сможет, а без денег минимум экспозиции берётся вырождением конфига.\n")
    a("4. НИЗКАЯ ЭКСПОЗИЦИЯ БЕДНЕЕ на %d ногах из %d и лежит у КРАЯ коробки\n"
      % (worse, len(legs)))
    a("   (шаг 35 против 16 пипсов, базовый лот 0.01 у %d%% нижней четверти).\n"
      % round(100.0 * sum(1 for v in share if v == 0.01) / len(share)))
    a("ВЫВОД: кампанию «длинные окна ради минимума средней экспозиции» ставить\n")
    a("НЕ НАДО - ни одного ответа, которого нет в арифметике, она не принесёт.\n")
    a("Машинное время имеет смысл тратить на ЦЕНУ экспозиции в деньгах и на\n")
    a("поля, которых в этом пуле нет вовсе (потолок колен, ворота спреда,\n")
    a("фильтр свечи): там не измерено ничего.\n")
    return o.getvalue().replace("@@КОРОТКИЙ_ОТВЕТ@@\n", ans.getvalue())


def _fit_r2(rows: list, e: dict) -> float:
    """Внутривыборочный R2 регрессии эластичностей."""
    ys, pr = [], []
    for r in rows:
        v = 0.0
        ok = True
        for f in LOGF:
            x = float(r["eng"].get(f) or 0.0)
            if x <= 0:
                ok = False
                break
            v += e["coef"][f] * math.log(x)
        if not ok:
            continue
        v += e["coef"]["multi_lots_level1"] * float(r["eng"].get("multi_lots_level1") or 0.0)
        ys.append(math.log(r["exposure"]))
        pr.append(e["const"] + v)
    mu = _mean(ys)
    sst = sum((y - mu) ** 2 for y in ys)
    sse = sum((ys[i] - pr[i]) ** 2 for i in range(len(ys)))
    return 1.0 - sse / sst if sst else 0.0


# --------------------------------------------------------------- самопроверка --

def self_test() -> int:
    bad = []

    # 1. ЛЕСТНИЦА СЧИТАЕТСЯ ТЕМ ЖЕ КОДОМ, ЧТО И ДВИЖОК, И КАП ДЕЙСТВИТЕЛЬНО РЕЖЕТ.
    eng = {"grid_step": 20, "grid_value": 0, "grid_level": 6, "grid_level2": 0,
           "grid_level2_add_pips": 0, "grid_level3": 0, "grid_level3_add_pips": 0,
           "grid_stop": 0, "take_proffit": 10, "take_proffit_level1": 0,
           "take_proffit_level1_corr": 0, "take_proffit_level2": 0,
           "take_proffit_level2_corr": 0, "take_proffit_level3": 0,
           "take_proffit_level3_fix_pips": 0, "multi_lots_factor": 1.4,
           "multi_lots_level1": 3, "multi_lots_level2": 0,
           "multi_lots_level2_corr": 0.0, "multi_lots_level3": 0,
           "multi_lots_level3_corr": 0.0, "mult4": 0, "mult4_add": 0.0,
           "mult_stop": 0, "max_lot": 0.0, "lots": 0.01, "max_open_orders": 6}
    lad = ladder(eng)
    if [round(v, 2) for v in lad["lots"][:6]] != [0.01, 0.01, 0.01, 0.02, 0.03, 0.04]:
        bad.append("лестница лотов без капа разошлась: %s" % lad["lots"][:6])
    if lad["dist"][:4] != [0.0, 20.0, 40.0, 60.0]:
        bad.append("расстояния колен разошлись: %s" % lad["dist"][:4])
    capped = ladder(dict(eng, max_lot=2.0))
    if max(capped["lots"]) > 2.0 * 0.01 + 1e-9:
        bad.append("коэффициентный кап max_lot x base не режет лот")
    if capped["sum_lots"] >= lad["sum_lots"]:
        bad.append("кап не уменьшил сумму лестницы")
    tiny = ladder(dict(eng, max_lot=0.5))       # кап НИЖЕ базового лота
    if abs(tiny["lots"][0] - 0.01) > 1e-9:
        bad.append("кап срезал ПЕРВОЕ колено, а движок его не режет: %.4f"
                   % tiny["lots"][0])

    # 2. ШАГ СЕТКИ ВХОДИТ В ПРЕДСКАЗАНИЕ ЭКСПОНЕНТОЙ, А ЛОТ - ЛИНЕЙНО.
    r_a = {"lots_ladder": lad["lots"], "dist_ladder": lad["dist"]}
    wide = ladder(dict(eng, grid_step=40))
    r_b = {"lots_ladder": wide["lots"], "dist_ladder": wide["dist"]}
    if not occupancy_pred(r_b, 50.0) < occupancy_pred(r_a, 50.0):
        bad.append("шире шаг - а предсказанная экспозиция не упала")
    big = ladder(dict(eng, lots=0.02))
    r_c = {"lots_ladder": big["lots"], "dist_ladder": big["dist"]}
    rat = occupancy_pred(r_c, 50.0) / occupancy_pred(r_a, 50.0)
    if not 1.9 < rat < 2.1:
        bad.append("удвоение лота не удвоило предсказание: %.3f" % rat)

    # 3. ПОДГОНКА L НАХОДИТ ЗАЛОЖЕННОЕ ЗНАЧЕНИЕ НА СИНТЕТИКЕ.
    import random
    rnd = random.Random(7)
    truth_lam, truth_amp = 45.0, 0.8
    syn = []
    for i in range(40):
        e2 = dict(eng, grid_step=rnd.choice([10, 15, 20, 30, 40]),
                  lots=rnd.choice([0.01, 0.02]),
                  multi_lots_factor=rnd.choice([1.1, 1.3, 1.5]))
        l2 = ladder(e2)
        row = {"lots_ladder": l2["lots"], "dist_ladder": l2["dist"], "key": "k%03d" % i}
        row["exposure"] = truth_amp * occupancy_pred(row, truth_lam)
        syn.append(row)
    pe = fit_exp(syn)
    if not (0.7 * truth_lam < pe["lam"] < 1.5 * truth_lam):
        bad.append("подгонка L промахнулась: %.1f вместо %.1f" % (pe["lam"], truth_lam))
    got = r2_of(syn, lambda r: pred_exp(r, pe))
    if got < 0.99:
        bad.append("на своей же синтетике R2 в логарифмах %.3f" % got)

    # 3б. СТЕПЕННАЯ ФОРМА ВОССТАНАВЛИВАЕТ СВОИ ЖЕ ПАРАМЕТРЫ И НЕ ПУТАЕТСЯ С
    # ЭКСПОНЕНТОЙ: на степенной синтетике экспонента обязана проиграть.
    t_lam, t_al, t_amp = 30.0, 1.4, 0.7
    syp = []
    for r in syn:
        q = dict(r)
        q["exposure"] = t_amp * occupancy_pow(q, t_lam, t_al)
        syp.append(q)
    pp = fit_pow(syp)
    if r2_of(syp, lambda r: pred_pow(r, pp)) < 0.99:
        bad.append("степенная форма не села на свою же синтетику")
    if r2_of(syp, lambda r: pred_exp(r, fit_exp(syp))) >= r2_of(
            syp, lambda r: pred_pow(r, pp)):
        bad.append("на степенной синтетике экспонента не проиграла - формы неразличимы")

    # 3в. ЦЕНТРИРОВАНИЕ ПО НОГЕ УБИРАЕТ СДВИГ УРОВНЯ, А НЕ НАКЛОН.
    two = []
    for i, r in enumerate(syn):
        q = dict(r, leg="A" if i % 2 else "B",
                 eng={"grid_step": 10 + i % 7, "take_proffit": 10, "lots": 0.01,
                      "multi_lots_factor": 1.3, "max_lot": 5.0,
                      "multi_lots_level1": 3})
        q["exposure"] = (0.1 if q["leg"] == "A" else 10.0) * (10.0 / (10 + i % 7))
        two.append(q)
    ec = elasticities_centered(two)
    if not (-1.6 < ec["coef"]["grid_step"] < -0.4):
        bad.append("центрированная регрессия потеряла наклон по шагу: %.2f"
                   % ec["coef"]["grid_step"])

    # 4. МОЛЧАЛИВЫЙ НОЛЬ ЛОВИТСЯ: имя поля НЕ из конфига даёт None, а не ноль.
    got = eng_of({"grid_step_base_pips_sell": 17}, "sell")
    if got.get("grid_step") != 17:
        bad.append("отображение конфиг->движок потеряло grid_step")
    if got.get("multi_lots_level1") is not None:
        bad.append("отсутствующее поле вернуло не None: молчаливый ноль")

    # 5. РАЗРЕЗ КАНДИДАТОВ НЕ ЗАВИСИТ ОТ МЕТРИКИ.
    aa, bb = split([{"key": "k%02d" % i, "exposure": float(i)} for i in range(10)])
    if len(aa) != 5 or len(bb) != 5 or aa[0]["key"] == bb[0]["key"]:
        bad.append("разрез кандидатов кривой")

    # 6. НЕ-ASCII МАТЕМАТИКА РЯДОМ С ЦИФРОЙ В СОБСТВЕННОМ ИСХОДНИКЕ.
    # Коды, А НЕ САМИ ЗНАКИ: literal в этой строке сам себя и поймал бы -
    # проверка обязана уметь провалиться на чужом тексте, а не на своём.
    src = io.open(os.path.abspath(__file__), encoding="utf-8").read()
    for code in (0x2212, 0x00D7, 0x2248, 0x2264, 0x2265, 0x00B1):
        if chr(code) in src:
            bad.append("не-ASCII математический знак в исходнике: U+%04X" % code)

    for b in bad:
        print("[t363] ПРОВАЛ: %s" % b)
    if not bad:
        print("[t363] самопроверка пройдена: 9 из 9")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--extract", action="store_true", help="перечитать карточки в кэш")
    ap.add_argument("--report", action="store_true", help="собрать отчёт из кэша")
    ap.add_argument("--limit", type=int, default=0, help="карточек на пул (проба)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if getattr(a, "self_test"):
        return self_test()
    if a.extract:
        data = extract(a.limit)
        with io.open(CACHE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        print("[t363] кэш: %s, строк %d" % (CACHE, len(data["rows"])))
    if a.report:
        data = json.load(io.open(CACHE, encoding="utf-8"))
        txt = report(data)
        with io.open(REPORT, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        print(txt)
        print("[t363] отчёт: %s" % REPORT)
    if not (a.extract or a.report):
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
