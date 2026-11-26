# -*- coding: utf-8 -*-
"""T-068, ступень A0: лестница лотов считается АНАЛИТИЧЕСКИ, без движка вообще.

ЗАЧЕМ (docs/SEARCH_DESIGN.md §4, ступень A0). `max_lot` — это КОЭФФИЦИЕНТ к
базовому лоту, а не абсолютная величина (`settings.py:141`). Значит реализованная
лестница лотов есть ЧИСТАЯ ФУНКЦИЯ КОНФИГА: ценового пути в ней нет. Отсюда
следствие, ради которого ступень и заведена: для семейства параметров, задающих
ФОРМУ лестницы, взаимодействия любого порядка вычисляются ТОЧНО и бесплатно — не
моделируются, а считаются, за микросекунды.

Что это даёт немедленно:

* не «связывает ли кап», а ПОВЕРХНОСТЬ «на каком ордере связывает» над
  плоскостью (мульт, кап);
* карту ИНЕРТНЫХ областей пространства поиска — то, о чём до сих пор гадали;
* разбиение пространства на КЛАССЫ ФОРМ, после чего ступени A1 надо
  симулировать не сетку, а ПО ОДНОМУ ПРЕДСТАВИТЕЛЮ НА КЛАСС.

ФОРМУЛА НЕ ДУБЛИРУЕТСЯ. Множитель колена берётся у движка
(`python_bridge/engine/tiers.py::lot_multiplier`, все ярусы MultStart/MultLevel2/
MultCorr/Mult3), кап и квантование применяются поверх. Своя копия прогрессии в
этом проекте уже обошлась в 34-370% ошибки на дальнобойности (T-075) — вторая
копия ЛОТНОЙ лестницы не заводится ни при каких удобствах.

ГРАНИЦА МЕТОДА, называть честно. Аналитика берёт только то, что определяется
конфигом. Взаимодействия с гардами, воротами и расписанием зависят от состояния
счёта и времени — их только симуляцией, и там комбинаторика возвращается.

ЗАПУСК:
    python -X utf8 scripts/ladder_shape.py --self-test
    python -X utf8 scripts/ladder_shape.py --cards run_catalog/EURUSD_reference
    python -X utf8 scripts/ladder_shape.py --band          # карта инертности
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

OUT_DIR = os.path.join(ROOT, "run_catalog", "T068_LADDER_SHAPE")
SUMMARY = os.path.join(ROOT, "docs", "reports", "T068_ladder_shape.json")
#: Узкий прогон НЕ ИМЕЕТ ПРАВА заместить широкий. Прогон --classes по одному
#: символу однажды затёр сводку скана по семи - ту же ловушку пришлось чинить в
#: scripts/objective_rerank.py, и сюда починка не была перенесена. Имя сводки
#: теперь зависит от ОХВАТА: полный скан пишет T068_ladder_shape.json, всё
#: остальное - файл со своим именем. Та же арифметика, что у
#: capital_floor.pick_widest: больше наблюдений бьёт свежесть.
SUMMARY_CLASSES = os.path.join(ROOT, "docs", "reports",
                               "T068_shape_classes.json")

DEFAULT_VOLUME_STEP = 0.01     # шаг объёма брокера, он же квантование лота


# --------------------------------------------------------------------------
# Ядро: реализованная кривая лота
# --------------------------------------------------------------------------

def lot_curve(cfg: dict, symbol: str, side: str, n_levels: int,
              volume_step: float = DEFAULT_VOLUME_STEP) -> np.ndarray:
    """Лот КАЖДОГО колена - СПРОШЕННЫЙ У ДВИЖКА, а не воспроизведённый.

    ПОЧЕМУ ВЫЗОВ, А НЕ ФОРМУЛА (T-114, 19-20.08.2026). Прежняя редакция брала у
    движка только множитель, а кап и квантование считала сама - ровно та вторая
    копия, которой докстринг файла клялся не заводить, и она разошлась двумя
    способами сразу:

      * КАП ПРИМЕНЯЛСЯ К ПЕРВОМУ КОЛЕНУ. У движка `_lot_for_level` при lvl == 1
        возвращает `_base_lot()` ДО всякого капа (tick_core.py:666-668) - база
        цикла и есть лот первого колена, а кап считается уже от неё;
      * КВАНТОВАНИЕ ШЛО ВНИЗ. Здесь стоял floor(x/шаг), у движка
        `_normalize_lot` - это NormalizeDouble, floor(x*100 + 0.5)/100, то есть
        половина ОТ НУЛЯ (T-091). На 0.0053 копия давала 0.00, движок даёт 0.01.

    Цена расхождения замерена: конфиг 10f5c1cf/sell (lots 0.02, max_lot 0.21)
    прибор объявлял мёртвой стороной, а прогон на текущем движке дал 26 корзин
    и +66.02. Настоящая лестница там [0.02, 0.00, 0.00, ...] - первое колено
    полное, дальше нули.

    ЦЕНА ЭТОГО РЕШЕНИЯ, называть честно: мы трогаем приватные методы движка.
    Это осознанно - альтернатива в этом проекте уже стоила 34-370% ошибки на
    дальнобойности (T-075), и вторая копия ЛОТНОЙ лестницы обошлась бы так же.
    Если движок переименует их, вызов упадёт ГРОМКО, а не тихо вернётся к
    собственной формуле.

    volume_step оставлен в сигнатуре ради совместимости вызовов и БОЛЬШЕ НЕ
    ИСПОЛЬЗУЕТСЯ: квантование теперь то, которое у движка.
    """
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine.tick_core import TickGridEngine

    cfg_obj = SupervisorConfig(symbol=symbol, **cfg)
    s = cfg_obj.static_engine_settings(side, None)
    # Движок без ленты: заполняем ровно те поля, которые читают _base_lot и
    # _lot_for_level. Балансовый лот (currency_for_min_lot > 0) требует
    # контекста счёта и здесь ОТКАЗЫВАЕТ сам - пусть падает, а не гадает.
    eng = object.__new__(TickGridEngine)
    eng.settings = s
    eng._cycle_base_lot = None
    eng._account_funds_fn = None
    eng.orders = []
    eng.minlot_fallback_count = 0
    base = eng._lot_for_level(1)
    eng._cycle_base_lot = base          # как в цикле: база фиксируется коленом 1
    out = np.empty(n_levels)
    out[0] = base
    for lvl in range(2, n_levels + 1):
        out[lvl - 1] = eng._lot_for_level(lvl)
    return out


def cap_binds_at(curve: np.ndarray, cap: float, tol: float = 1e-9):
    """Номер ПЕРВОГО ордера, где лот упёрся В КАП, или None.

    Сравнение идёт С САМИМ КАПОМ, а не с «лот перестал расти». Первая редакция
    искала любое отсутствие роста и объявляла кап связавшим на 2-м ордере там,
    где он связывал на 4-м: между 1-м и 2-м лот и так не растёт (множитель
    движка равен 1.0 на обоих), и плато КВАНТОВАНИЯ выглядело как плато КАПА.
    Поймано самопроверкой. Два разных плато - две разные функции.
    """
    if not np.isfinite(cap):
        return None
    for i in range(curve.size):
        if curve[i] >= cap - tol:
            return i + 1
    return None


def cap_value(cfg: dict, symbol: str, side: str) -> float:
    """Абсолютный потолок лота = max_lot (КОЭФФИЦИЕНТ) x базовый лот.

    Отдельной функцией, потому что подставить сюда НАБЛЮДАЕМЫЙ максимум кривой
    - тихая и очень правдоподобная ошибка: у конфига, где кап не связывает,
    максимум приходится на последнее колено, и «кап связал на 15-м» печаталось
    бы там, где он не связал вовсе. Поймано на первом же прогоне: доля «кап не
    связал» вышла ровно 0%, чего не бывает.
    """
    from python_bridge.config import SupervisorConfig
    s = SupervisorConfig(symbol=symbol, **cfg).static_engine_settings(side,
                                                                     None)
    base = float(getattr(s, "lots", None) or 0.01)
    coef = float(getattr(s, "max_lot", 0.0) or 0.0)
    return coef * base if coef > 0 else float("inf")


def flat_prefix_len(curve: np.ndarray, tol: float = 1e-9) -> int:
    """Сколько ПЕРВЫХ ордеров несут один и тот же лот.

    Это инертность КВАНТОВАНИЯ, а не капа: при lots_base 0.01 умноженный лот
    долго округляется обратно в 0.01. Именно она делает мартингейл формальным
    на первых коленах, и её надо мерить отдельно от капа.
    """
    if curve.size == 0:
        return 0
    n = 1
    while n < curve.size and abs(curve[n] - curve[0]) <= tol:
        n += 1
    return n


def shape_class(curve: np.ndarray, tol: float = 1e-9) -> str:
    """Класс ФОРМЫ лестницы - то, по чему ступень A1 будет брать представителей.

    Классы намеренно грубые: их смысл в том, чтобы симулировать по одному
    представителю на класс, а не в тонкой таксономии.
    """
    if curve.size == 0:
        return "пусто"
    grows = np.diff(curve) > tol
    if not grows.any():
        return "плоская"
    if grows.all():
        return "полностью компаундирующая"
    first_stop = int(np.argmin(grows)) + 2
    frac = grows.sum() / grows.size
    if frac <= 0.34:
        return f"кап на колене {first_stop} (плато с {first_stop})"
    return f"частично компаундирующая (рост до {first_stop})"


def ladder_totals(curve: np.ndarray) -> dict:
    """Суммарный объём и во сколько раз последнее колено больше первого."""
    return {"total_lots": float(curve.sum()),
            "first": float(curve[0]) if curve.size else float("nan"),
            "last": float(curve[-1]) if curve.size else float("nan"),
            "last_over_first": (float(curve[-1] / curve[0])
                                if curve.size and curve[0] > 0
                                else float("nan")),
            "distinct_lots": int(np.unique(np.round(curve, 6)).size)}


# --------------------------------------------------------------------------
# Самопроверка: приёмка T-068 требует воспроизвести ДВА известных факта
# --------------------------------------------------------------------------

def self_test() -> int:
    fails = []

    def check(name, cond, detail=""):
        print(f"  {'OK  ' if cond else 'ПРОВАЛ'} {name}"
              + (f" - {detail}" if detail else ""))
        if not cond:
            fails.append(name)

    base = dict(grid_step_base_pips_buy=20, take_proffit_base_pips_buy=15,
                max_open_orders_base_buy=15, lots_base_buy=0.01,
                max_lot_base_buy=1000.0)

    # ФАКТ 0, ИЗМЕРЕННЫЙ ЗДЕСЬ И ПРОТИВОРЕЧАЩИЙ ДОКУМЕНТУ. SEARCH_DESIGN пишет
    # lot(n) = квант(min(lots_base * mult^(n-1), кап)). На самом деле множитель
    # движка равен 1.0 на ПЕРВЫХ ДВУХ коленах и компаундирует с ТРЕТЬЕГО, то
    # есть mult^(n-2). Это не мелочь: тяга безубытка к цене, ради которой
    # мартингейл и нужен, включается на колено позже, чем считал документ.
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine import tiers as et
    s = SupervisorConfig(symbol="EURUSD",
                         **dict(base, multi_lots_factor_base_buy=1.4)
                         ).static_engine_settings("buy", None)
    raw = [round(float(et.lot_multiplier(s, l)), 4) for l in range(1, 6)]
    check("множитель равен 1.0 на первых ДВУХ коленах",
          raw[0] == 1.0 and raw[1] == 1.0, f"{raw}")
    check("компаундирование начинается с ТРЕТЬЕГО колена: mult^(n-2)",
          abs(raw[2] - 1.4) < 1e-9 and abs(raw[3] - 1.4 ** 2) < 1e-9, f"{raw}")

    # ФАКТ 1 (приёмка): квантование при лоте 0.01 держит лот плоским на первых
    # ордерах, и тем дольше, чем меньше мульт.
    #
    # ПОРОГ ПЕРЕСДАН 20.08 (T-114), И ПРЕЖНЕЕ ЧИСЛО БЫЛО АРТЕФАКТОМ ПРИБОРА.
    # Здесь стояло «при mult 1.4 первые ЧЕТЫРЕ ордера несут один лот», и это
    # пиннило СОБСТВЕННУЮ трункацию прибора (floor вниз). Движок квантует
    # NormalizeDouble - половина ОТ НУЛЯ, - и колено 4 при мульте 1.4 равно
    # 0.0196, то есть 0.02, а не 0.01. Префикс там ТРИ.
    # Следствие крупнее самой правки: утверждение LAB_MANUAL «mult < 1.5 при
    # лоте 0.01 не растёт, фактически плоские лоты» НЕВЕРНО. Замер: лестница из
    # 15 колен остаётся плоской целиком только при mult <= 1.03; при 1.4 она
    # доходит до 0.08 к восьмому колену, при 1.49 - до 0.11.
    pref = {m: flat_prefix_len(
        lot_curve(dict(base, multi_lots_factor_base_buy=m), "EURUSD", "buy",
                  15)) for m in (1.0, 1.2, 1.4, 1.6, 2.0)}
    check("mult 1.0 плоский ЦЕЛИКОМ", pref[1.0] == 15, f"{pref}")
    check("плоский префикс тем длиннее, чем меньше мульт",
          pref[1.2] > pref[1.4] > pref[1.6] >= pref[2.0], f"{pref}")
    check("при mult 1.4 плоских ордеров ТРИ, а не четыре (округление движка)",
          pref[1.4] == 3, f"префикс {pref[1.4]}")
    # И порог инертности - тоже приёмка: он назван числом и проверяется.
    whole = {m: flat_prefix_len(
        lot_curve(dict(base, multi_lots_factor_base_buy=m), "EURUSD", "buy",
                  15)) == 15 for m in (1.03, 1.04)}
    check("лестница плоская ЦЕЛИКОМ при mult 1.03 и уже нет при 1.04",
          whole[1.03] and not whole[1.04], f"{whole}")

    # ФАКТ 2 (приёмка): кап СВЯЗЫВАЕТ, и виден номер ордера, на котором связал.
    capped = lot_curve(dict(base, multi_lots_factor_base_buy=2.0,
                            max_lot_base_buy=4.0), "EURUSD", "buy", 15)
    k = cap_binds_at(capped, 4.0 * 0.01)
    check("кап 4.0 при mult 2.0 связывает на 4-м ордере", k == 4,
          f"связал на {k}, лоты {capped[:6]}")
    check("после капа лот не растёт",
          bool(np.all(np.diff(capped[k - 1:]) <= 1e-9)))
    check("плато КАПА и плато КВАНТОВАНИЯ - разные вещи",
          flat_prefix_len(capped) == 2 and k == 4,
          f"префикс {flat_prefix_len(capped)}, кап на {k}")

    # Кап-коэффициент, а не абсолют: удвоение lots_base удваивает и потолок.
    c2 = lot_curve(dict(base, multi_lots_factor_base_buy=2.0,
                        max_lot_base_buy=4.0, lots_base_buy=0.02),
                   "EURUSD", "buy", 15)
    check("кап это КОЭФФИЦИЕНТ: вдвое больший базовый лот даёт вдвое больший "
          "потолок", abs(c2.max() - 2 * capped.max()) < 1e-9,
          f"{capped.max():g} -> {c2.max():g}")

    # Прибор обязан уметь сказать «инертно»
    inert = lot_curve(dict(base, multi_lots_factor_base_buy=1.0), "EURUSD",
                      "buy", 15)
    check("mult 1.0 инертен по построению", shape_class(inert) == "плоская")

    print()
    if fails:
        print(f"САМОПРОВЕРКА ПРОВАЛЕНА: {', '.join(fails)}")
        return 1
    print("САМОПРОВЕРКА ПРОЙДЕНА")
    return 0


# --------------------------------------------------------------------------
# Карта инертности над плоскостью (мульт, кап)
# --------------------------------------------------------------------------

def inertia_map(symbol: str = "EURUSD", n_levels: int = 15,
                mults=None, caps=None) -> dict:
    mults = mults if mults is not None else [round(m, 2) for m in
                                             np.arange(1.0, 2.55, 0.1)]
    caps = caps if caps is not None else [0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 100.0]
    base = dict(grid_step_base_pips_buy=20, take_proffit_base_pips_buy=15,
                max_open_orders_base_buy=n_levels, lots_base_buy=0.01)
    rows = []
    for m in mults:
        for c in caps:
            c_cfg = dict(base, multi_lots_factor_base_buy=m, max_lot_base_buy=c)
            cur = lot_curve(c_cfg, symbol, "buy", n_levels)
            rows.append({"mult": m, "cap": c,
                         "binds_at": cap_binds_at(cur, cap_value(c_cfg, symbol, "buy")),
                         "shape": shape_class(cur),
                         **ladder_totals(cur)})
    return {"symbol": symbol, "n_levels": n_levels, "rows": rows}


def shape_classes(symbol: str = "EURUSD", n_levels: int = 15,
                  lots_base: float = 0.01, mults=None, caps=None) -> dict:
    """Сколько РАЗНЫХ лестниц вообще существует над полосой, и кто их задаёт.

    Это плановая половина A0. Ступени A1 не нужна сетка (мульт x кап): нужен
    ОДИН ПРЕДСТАВИТЕЛЬ НА КЛАСС, потому что внутри класса лестница совпадает
    поточечно, а значит совпадает и всё, что от неё зависит. Число классов и
    есть честный размер этого куска пространства поиска.

    Подпись класса - САМА КРИВАЯ, а не её описание: две лестницы одного класса
    обязаны совпадать по каждому колену, иначе «представитель» ничего не
    представляет.
    """
    mults = mults if mults is not None else [round(1.0 + 0.02 * i, 2)
                                             for i in range(76)]
    caps = caps if caps is not None else [0.5, 1, 2, 3, 4, 6, 8, 12, 16, 24,
                                          40, 100]
    base = dict(grid_step_base_pips_buy=20, take_proffit_base_pips_buy=15,
                max_open_orders_base_buy=n_levels, lots_base_buy=lots_base)
    seen: dict = {}
    for m in mults:
        for c in caps:
            cfg = dict(base, multi_lots_factor_base_buy=m,
                       max_lot_base_buy=c)
            cur = lot_curve(cfg, symbol, "buy", n_levels)
            key = tuple(round(float(x), 6) for x in cur)
            if key not in seen:
                seen[key] = {"mult": m, "cap": c, "shape": shape_class(cur),
                             "binds_at": cap_binds_at(cur,
                                                      cap_value(cfg, symbol,
                                                                "buy")),
                             "flat_prefix": flat_prefix_len(cur),
                             "curve": [float(x) for x in cur]}
    return {"symbol": symbol, "lots_base": lots_base, "n_levels": n_levels,
            "n_points": len(mults) * len(caps), "n_classes": len(seen),
            "representatives": list(seen.values())}


def render_classes(c: dict) -> str:
    L, A = [], None
    A = L.append
    A(f"КЛАССЫ ФОРМ ЛЕСТНИЦЫ: {c['symbol']}, базовый лот {c['lots_base']}, "
      f"{c['n_levels']} колен")
    A(f"  точек полосы перебрано {c['n_points']}, РАЗНЫХ лестниц "
      f"{c['n_classes']}")
    A(f"  то есть ступени A1 хватит {c['n_classes']} прогонов вместо "
      f"{c['n_points']} - в {c['n_points'] / max(1, c['n_classes']):.0f} раз "
      f"меньше")
    A("")
    A(f"  {'мульт':>6}{'кап':>6}{'связал':>8}{'плато':>7}  первые колена лота")
    for r in sorted(c["representatives"],
                    key=lambda x: (x["binds_at"] or 99, x["mult"])):
        head = " ".join(f"{v:g}" for v in r["curve"][:7])
        A(f"  {r['mult']:>6.2f}{r['cap']:>6g}"
          f"{(r['binds_at'] or '-'):>8}{r['flat_prefix']:>7}  {head} ...")
    return "\n".join(L)


def render_map(m: dict) -> str:
    L, A = [], None
    A = L.append
    A("КАРТА ИНЕРТНОСТИ: на каком ордере лот перестаёт расти")
    A(f"(символ {m['symbol']}, лестница {m['n_levels']} колен, lots_base 0.01)")
    A("")
    caps = sorted({r["cap"] for r in m["rows"]})
    A("    мульт | " + " ".join(f"{c:>6g}" for c in caps))
    A("    " + "-" * (8 + 7 * len(caps)))
    by = {(r["mult"], r["cap"]): r for r in m["rows"]}
    for mu in sorted({r["mult"] for r in m["rows"]}):
        cells = []
        for c in caps:
            b = by[(mu, c)]["binds_at"]
            cells.append(f"{b:>6}" if b else f"{'-':>6}")
        A(f"    {mu:>5.2f} | " + " ".join(cells))
    A("")
    A("    прочерк = лот растёт до последнего колена, кап не связал")
    A("    1 = лестница ПЛОСКАЯ с самого начала (инертная область)")
    A("")
    flat = [r for r in m["rows"] if r["shape"] == "плоская"]
    A(f"    инертных точек (плоская лестница): {len(flat)} из {len(m['rows'])}"
      f" = {100.0 * len(flat) / len(m['rows']):.0f}%")
    early = [r for r in m["rows"]
             if r["binds_at"] and r["binds_at"] <= 4 and r["shape"] != "плоская"]
    A(f"    связывает на 2-4 ордере (мартингейл формален): {len(early)}")
    return "\n".join(L)


# --------------------------------------------------------------------------
# Первый замер стенда: где связывает кап в УЖЕ ОТОБРАННЫХ конфигах
# --------------------------------------------------------------------------

def scan_cards(cards_dirs, limit: int = 0, lots_base: float | None = None) -> dict:
    """Скан по НЕСКОЛЬКИМ каталогам с группировкой ПО СИМВОЛУ.

    Символ - обязательная ось, а не удобство отчёта: у разных инструментов
    разный характер, и пул по ним прячет ровно то, ради чего стенд заведён.
    Тот же класс ошибки, что уже отозвал первую редакцию таблицы глубин, где
    пуловое «90% вклада к колену 9» не встречалось НИ У ОДНОГО конфига.
    """
    if isinstance(cards_dirs, str):
        cards_dirs = [cards_dirs]
    out = collections.defaultdict(list)
    diag = collections.Counter()
    files = []
    for d in cards_dirs:
        files += [p for p in sorted(glob.glob(os.path.join(ROOT, d, "**",
                                                           "*.json"),
                                              recursive=True))
                  if not os.path.basename(p).startswith("_")]
    for p in files:
        if limit and diag["конфигов"] >= limit:
            break
        try:
            with open(p, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            diag["нечитаемых"] += 1
            continue
        cfg = doc.get("config") or {}
        symbol = doc.get("symbol")
        if not cfg or not symbol:
            continue
        for side in ("buy", "sell"):
            n = cfg.get(f"max_open_orders_base_{side}")
            if not n:
                continue
            # ПОДМЕНА БАЗОВОГО ЛОТА - РОВНО ТОТ ВОПРОС, РАДИ КОТОРОГО ЗАВЕДЕНА
            # T-076 (19.08.2026). `--lots-base` до сих пор действовал ТОЛЬКО в
            # режиме --classes, а путь карточек молча брал лот из самой
            # карточки. На вопрос "как выглядела бы ЭТА лестница при лоте 0.1"
            # прибор отвечал числами при лоте карточки - и отвечал ОДИНАКОВО
            # для 0.01, 0.02, 0.05, 0.1, 0.5 и 1.0. Шесть разных вопросов, один
            # ответ: так подмена и обнаружилась.
            # Кап - КОЭФФИЦИЕНТ к базовому лоту, поэтому подменяется только
            # лот: и прогрессия, и потолок пересчитываются сами.
            if lots_base is not None:
                cfg = dict(cfg)
                cfg[f"lots_base_{side}"] = lots_base
            try:
                cur = lot_curve(cfg, symbol, side, int(n))
            except Exception as exc:                    # noqa: BLE001
                diag[f"отказ: {type(exc).__name__}"] += 1
                continue
            out[symbol].append({
                "run_id": doc.get("run_id"), "side": side,
                "mult": cfg.get(f"multi_lots_factor_base_{side}"),
                "cap_coef": cfg.get(f"max_lot_base_{side}"),
                "lots_base": cfg.get(f"lots_base_{side}"),
                "levels": int(n),
                "binds_at": cap_binds_at(cur, cap_value(cfg, symbol, side)), "shape": shape_class(cur),
                **ladder_totals(cur)})
            diag["конфигов"] += 1
    return {"per_symbol": {k: v for k, v in out.items()}, "diag": dict(diag)}


def render_scan(scan: dict) -> str:
    L, A = [], None
    A = L.append
    A("ПЕРВЫЙ ЗАМЕР СТЕНДА: на каком ордере связывает кап в отобранных конфигах")
    A("")
    A("Вопрос из SEARCH_DESIGN §7 дословно: если на третьем-четвёртом, то")
    A("мартингейл у нас ФОРМАЛЬНЫЙ, и это меняет чтение всей линии отбора.")
    A("")
    A("диагностика: " + ", ".join(f"{k} {v}" for k, v in
                                  sorted(scan["diag"].items())))
    A("")
    for sym, rows in sorted(scan["per_symbol"].items()):
        n = len(rows)
        binds = [r["binds_at"] for r in rows if r["binds_at"]]
        flat = [r for r in rows if r["shape"] == "плоская"]
        never = [r for r in rows if r["binds_at"] is None]
        A("-" * 78)
        A(f"{sym}: сторон-конфигов {n}")
        A(f"    ПЛОСКАЯ лестница (лот не растёт вовсе): {len(flat)} "
          f"({100.0 * len(flat) / n:.0f}%)")
        A(f"    лот растёт до конца, кап не связал:      {len(never)} "
          f"({100.0 * len(never) / n:.0f}%)")
        if binds:
            b = np.array(binds, dtype=float)
            A(f"    связывает на ордере: медиана {np.median(b):.0f}, "
              f"разброс {b.min():.0f}..{b.max():.0f}")
            for k in (2, 3, 4, 5):
                share = 100.0 * (b <= k).sum() / n
                A(f"      не позже {k}-го ордера: {(b <= k).sum()} из {n} "
                  f"({share:.0f}%)")
        distinct = np.array([r["distinct_lots"] for r in rows], dtype=float)
        lv = np.array([r["levels"] for r in rows], dtype=float)
        A(f"    РАЗНЫХ значений лота на лестницу: медиана "
          f"{np.median(distinct):.0f} при {np.median(lv):.0f} коленах")
        shapes = collections.Counter(
            r["shape"].split(" (")[0] for r in rows)
        A("    классы формы: " + ", ".join(f"{k} {v}"
                                           for k, v in shapes.most_common()))
        A("")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cards", action="append", default=None,
                    help="каталог-источник, можно несколько раз")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--classes", action="store_true",
                    help="классы форм лестницы и по одному представителю на "
                         "класс - план выборки для ступени A1")
    ap.add_argument("--lots-base", type=float, default=0.01,
                    help="базовый лот: в --classes задаёт плоскость, в --cards "
                         "ПОДМЕНЯЕТ лот карточки (T-076)")
    ap.add_argument("--band", action="store_true",
                    help="аналитическая карта инертности над (мульт, кап)")
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--out-dir", default=OUT_DIR)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    import sys as _s
    _av = _s.argv[1:] if argv is None else list(argv)
    args.lots_base_given = any(str(x).startswith("--lots-base") for x in _av)

    if args.self_test:
        return self_test()

    parts, payload = [], {}
    if args.classes:
        c = shape_classes(args.symbol, lots_base=args.lots_base)
        payload["shape_classes"] = c
        parts.append(render_classes(c))
    if args.band or (not args.cards and not args.classes):
        m = inertia_map(args.symbol)
        payload["inertia_map"] = m
        parts.append(render_map(m))
    if args.cards:
        scan = scan_cards(args.cards, args.limit,
                          lots_base=args.lots_base if args.lots_base_given else None)
        payload["scan"] = scan
        parts.append(render_scan(scan))
    text = "\n".join(parts) + "\n"

    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "report.txt"), "w",
              encoding="utf-8") as fh:
        fh.write(text)
    os.makedirs(os.path.dirname(SUMMARY), exist_ok=True)
    # ТА ЖЕ ЛОВУШКА, ЧТО В КОММЕНТАРИИ У SUMMARY_CLASSES, НОВЫЙ ЭКЗЕМПЛЯР
    # (19.08.2026). Там узкий прогон не имел права заместить широкий; здесь
    # прогон при ПОДМЕНЁННОМ базовом лоте не имеет права заместить скан при
    # лоте карточек - это другой вопрос, а не более свежий ответ на тот же.
    # Поймано на себе: свип по шести базовым лотам молча переписал
    # docs/reports/T068_ladder_shape.json, то есть закоммиченную улику замера
    # 15.08, на которую ссылается FINDINGS. Восстановлено из git.
    if args.cards and args.lots_base_given:
        target = os.path.join(ROOT, "docs", "reports",
                              f"T068_ladder_shape_lb{args.lots_base:g}.json")
    else:
        target = SUMMARY if args.cards else SUMMARY_CLASSES
    with open(target, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    print(text)
    print(f"[записано] {os.path.join(args.out_dir, 'report.txt')}")
    print(f"[записано] {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
