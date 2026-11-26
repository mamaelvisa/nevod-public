# -*- coding: utf-8 -*-
"""ЕСТЬ ЛИ У ЧЕМПИОНОВ МАТЕРИАЛ ДЛЯ ПРАВИЛА КАПИТУЛЯЦИИ - перепись, не отбор.

ЗАЧЕМ ЗАВЕДЁН (20.09.2026, T-364). Оператор сказал про наш корпус три вещи
одним предложением и попросил поправить его, если он неправ:

    "когда мы начинаем накидывать методику на чемпионов, то работать не с чем:
     висяков нет или мало, много колен не открывается или лестницы уже
     укорочены"

Это ТРИ проверяемых утверждения, и каждое проверяется отдельно по УЖЕ ЛЕЖАЩИМ
карточкам. Заданий ферме - ноль, прогонов движка - ноль.

    1. ВИСЯКОВ НЕТ ИЛИ МАЛО - занятость стороны, самая долгая корзина, доли
       корзин старше 24 / 96 / 168 / 336 / 720 часов, незакрытые на конец окна.
    2. МНОГО КОЛЕН НЕ ОТКРЫВАЕТСЯ - потолок max_open_orders против реально
       достигнутой глубины, и отдельно колено, с которого мартингейл упирается
       в лотовый кап (глубже него лестница добавляет колена, но не лот).
    3. ЛЕСТНИЦЫ УЖЕ УКОРОЧЕНЫ - потолок чемпиона против распределения потолка
       в пуле кандидатов ТОЙ ЖЕ кампании (run_catalog/T215_PASSPORT_<SYM>/ -
       те самые сто конфигов, из которых чемпион и выбран).

И четвёртое, ради чего прибор и написан: сколько корзин на каждой ноге и
каждой стороне вообще ДОЖИВАЕТ до порогов кампании T-362 (96/168/336/720 ч)
и какую долю денег ноги эти корзины несут. Порог, до которого доживают три
корзины за четыре года, измеряет шум, и сказать это надо ДО того, как
кампания досчитает.

ПОЧЕМУ ЭТО НЕ РАНЖИРОВАНИЕ и предпроверка переносимости здесь не нужна:
прибор ничего не ОТБИРАЕТ. Он описывает уже состоявшийся отбор и считает
структурные величины корзины (возраст, глубина, лото-секунды, занятость).
Ни одна строка отчёта не выбирает конфиг по метрике.

ДЕНЬГИ. Итог ноги берётся net_profit_liquidation, а не net_profit: последний
считает только ЗАКРЫТЫЕ корзины, а весь вопрос здесь про НЕзакрытые.

    python -X utf8 scripts/t364_champion_material.py
    python -X utf8 scripts/t364_champion_material.py --no-pool
    python -X utf8 scripts/t364_champion_material.py --self-test
"""
from __future__ import annotations

import argparse
import collections
import datetime
import glob
import gzip
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

#: пороги возраста кампании T-362 плюс сутки как самая мелкая осмысленная метка
AGES = (24, 96, 168, 336, 720)
#: ноги, по которым идёт кампания T-362
CAMPAIGN_LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
#: где лежат пулы кандидатов паспортной кампании
POOL_GLOB = os.path.join(ROOT, "run_catalog", "T215_PASSPORT_*")
#: второй пул тех же конфигов, уже в виде plain json (кампания T-274)
POOL_GLOB2 = os.path.join(ROOT, "run_catalog", "T274_POOL_*")

_CAP_B = re.compile(rb'"max_open_orders_base_buy":\s*(\d+)')
_CAP_S = re.compile(rb'"max_open_orders_base_sell":\s*(\d+)')


# ---------------------------------------------------------------------------
# 1. время и объединение отрезков
# ---------------------------------------------------------------------------

def parse_ts(s):
    """'2022-06-01T00:05:02.166000000' -> datetime. Наносекунды режутся."""
    if not s:
        return None
    d, _, t = str(s).partition("T")
    if not t:
        return datetime.datetime.fromisoformat(d)
    return datetime.datetime.fromisoformat(d + "T" + t[:15])


def union_hours(spans) -> float:
    """Часы ОБЪЕДИНЕНИЯ отрезков [(a, b), ...] в часах-числах.

    Складывать длительности нельзя: две корзины одной стороны могут
    пересечься (в чемпионских карточках не пересекаются, но прибор не имеет
    права это ПРЕДПОЛАГАТЬ - именно такие молчаливые допущения и ломались).
    """
    xs = sorted((a, b) for a, b in spans if b > a)
    if not xs:
        return 0.0
    total = 0.0
    ca, cb = xs[0]
    for a, b in xs[1:]:
        if a > cb:
            total += cb - ca
            ca, cb = a, b
        else:
            cb = max(cb, b)
    return total + (cb - ca)


def overlap_hours(spans) -> float:
    """Сумма длительностей минус объединение: сколько часов посчитано дважды."""
    return sum(max(0.0, b - a) for a, b in spans) - union_hours(spans)


# ---------------------------------------------------------------------------
# 2. перепись одной стороны
# ---------------------------------------------------------------------------

def side_census(cycles: list, direction: int, t0, t1) -> dict:
    """Всё, что спрашивают три утверждения оператора, по одной стороне.

    t0, t1 - границы окна карточки в datetime. Часы считаются от t0.
    """
    cy = [c for c in cycles if int(c.get("direction") or 0) == direction]
    win_h = (t1 - t0).total_seconds() / 3600.0 if t1 and t0 else 0.0
    out = {"n": len(cy), "window_hours": win_h, "profit": 0.0, "lot_seconds": 0.0,
           "max_life": 0.0, "max_levels": 0, "unclosed": 0, "unclosed_profit": 0.0,
           "busy_hours": 0.0, "overlap_hours": 0.0, "by_age": {}, "by_depth": {},
           "neg_n": 0, "neg_sum": 0.0, "worst": None}
    if not cy:
        out["by_age"] = {a: {"n": 0, "profit": 0.0, "lot_seconds": 0.0, "years": 0,
                             "pos_n": 0, "pos": 0.0, "neg_n": 0, "neg": 0.0,
                             "neg_tp_n": 0, "neg_tp": 0.0, "neg_open_n": 0, "neg_open": 0.0}
                         for a in AGES}
        return out
    spans = []
    for c in cy:
        life = float(c.get("lifetime_hours") or 0.0)
        prof = float(c.get("profit") or 0.0)
        ls = float(c.get("lot_seconds") or 0.0)
        lv = int(c.get("levels") or 0)
        out["profit"] += prof
        out["lot_seconds"] += ls
        out["max_life"] = max(out["max_life"], life)
        out["max_levels"] = max(out["max_levels"], lv)
        if not c.get("closed"):
            out["unclosed"] += 1
            out["unclosed_profit"] += prof
        if prof < 0.0:
            out["neg_n"] += 1
            out["neg_sum"] += prof
            if out["worst"] is None or prof < out["worst"]["profit"]:
                out["worst"] = {"profit": prof, "hours": life, "levels": lv,
                                "closed": bool(c.get("closed")),
                                "open_time": c.get("open_time")}
        op = parse_ts(c.get("open_time"))
        if op is not None:
            a = (op - t0).total_seconds() / 3600.0
            spans.append((a, a + life))
        d = out["by_depth"].setdefault(lv, [0, 0.0, 0.0])
        d[0] += 1
        d[1] += prof
        d[2] += ls
    out["busy_hours"] = union_hours(spans)
    out["overlap_hours"] = overlap_hours(spans)
    for age in AGES:
        old = [c for c in cy if float(c.get("lifetime_hours") or 0.0) >= age]
        ps = [float(c.get("profit") or 0.0) for c in old]
        out["by_age"][age] = {
            "n": len(old),
            "profit": sum(ps),
            "lot_seconds": sum(float(c.get("lot_seconds") or 0.0) for c in old),
            "years": len({(parse_ts(c.get("close_time")) or parse_ts(c.get("open_time"))).year
                          for c in old if c.get("open_time")}),
            # РАЗЛОЖЕНИЕ: правило капитуляции ОТДАЁТ плюс долгих корзин и МОЖЕТ
            # спасти их минус. Нетто прячет обе половины и врёт про обе.
            "pos_n": sum(1 for v in ps if v > 0.0),
            "pos": sum(v for v in ps if v > 0.0),
            "neg_n": sum(1 for v in ps if v < 0.0),
            "neg": sum(v for v in ps if v < 0.0),
            # ступень 1 кампании T-362 опускает цель ТОЛЬКО ДО БЕЗУБЫТКА
            # (t362_surrender_sweep.py:8-12). Значит убыточная корзина, которая
            # ДОШЛА до цели и закрылась по tp, рычагу доступна - он снял бы её
            # раньше и дешевле; а корзина, не дошедшая до цели вовсе (на конец
            # окна открыта), рычагу НЕДОСТУПНА: опускать некуда, цена не вернулась.
            "neg_tp_n": sum(1 for c in old if float(c.get("profit") or 0.0) < 0.0
                            and str(c.get("close_reason") or "") == "tp"),
            "neg_tp": sum(float(c.get("profit") or 0.0) for c in old
                          if float(c.get("profit") or 0.0) < 0.0
                          and str(c.get("close_reason") or "") == "tp"),
            "neg_open_n": sum(1 for c in old if float(c.get("profit") or 0.0) < 0.0
                              and not c.get("closed")),
            "neg_open": sum(float(c.get("profit") or 0.0) for c in old
                            if float(c.get("profit") or 0.0) < 0.0 and not c.get("closed")),
        }
    return out


def lot_flat_level(cfg: dict, symbol: str, side: str, depth: int = 15):
    """Колено, НАЧИНАЯ С КОТОРОГО лот перестаёт расти (упор в лотовый кап).

    Считается тем же переходом, каким лестницу строит воркер (t357). None -
    если лот растёт до самого потолка или конфиг не читается.
    """
    try:
        from t357_knee_geometry import build_settings, ladder
        _cfg, st = build_settings(cfg, symbol, side)
        cap = float(cfg.get("max_lot_base_%s" % side) or 0.0)
        base = float(cfg.get("lots_base_%s" % side) or 0.0)
        rows = ladder(st, base, cap, depth)
    except Exception:
        return None
    lots = [r["lot"] for r in rows]
    for i in range(1, len(lots)):
        if all(abs(lots[j] - lots[i - 1]) < 1e-12 for j in range(i, len(lots))):
            return i + 1 if i < len(lots) else None
    return None


def ladder_pips(cfg: dict, symbol: str, side: str, cap: int) -> list:
    """Расстояние в пипсах от первого колена до каждого колена лестницы.

    Нужно, чтобы утверждение 'лестницы укорочены' проверялось в ЦЕНЕ, а не
    только в числе колен: колено это единица счёта, а укорочена лестница
    тогда, когда она НЕ ДОСТАЁТ по цене. Возвращает [] если конфиг не читается.
    """
    try:
        from t357_knee_geometry import build_settings, ladder
        _cfg, st = build_settings(cfg, symbol, side)
        base = float(cfg.get("lots_base_%s" % side) or 0.0)
        capc = float(cfg.get("max_lot_base_%s" % side) or 0.0)
        return [r["dist_pips"] for r in ladder(st, base, capc, max(1, int(cap)))]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# 3. сбор по чемпионам
# ---------------------------------------------------------------------------

def collect_champions(symbols=None) -> list:
    from champions import champion_card, all_effective
    from python_bridge.catalog import cardfile
    rows = []
    src = all_effective()
    if symbols:
        want = {s.upper() for s in symbols}
        src = [e for e in src if e["symbol"] in want]
    for e in src:
        sym = e["symbol"]
        try:
            card = cardfile.read_json(champion_card(sym))
        except Exception as ex:
            print("[t364] %s: карточки нет (%s)" % (sym, ex))
            continue
        tr = ((card.get("test_runs") or [{}])[0]) or {}
        cy = tr.get("cycles") or []
        cfg = card.get("config") or {}
        per = tr.get("period") or [None, None]
        t0 = parse_ts(str(per[0]) + "T00:00:00") if per[0] else None
        ends = []
        for c in cy:
            op = parse_ts(c.get("open_time"))
            if op is None:
                continue
            ends.append(op + datetime.timedelta(hours=float(c.get("lifetime_hours") or 0.0)))
        t1 = parse_ts(str(per[1]) + "T00:00:00") if per[1] else None
        if ends:
            t1 = max([t1] + ends) if t1 else max(ends)
        rows.append({
            "symbol": sym,
            "list": e.get("list"),
            "passported": bool(e.get("passported")),
            "period": list(per),
            "t0": t0, "t1": t1,
            "n_cycles": len(cy),
            "net_profit": float(tr.get("net_profit") or 0.0),
            "liq": float(tr.get("net_profit_liquidation") or 0.0),
            "floating": float(tr.get("open_cycle_floating") or 0.0),
            "cap_buy": int(cfg.get("max_open_orders_base_buy") or 0),
            "cap_sell": int(cfg.get("max_open_orders_base_sell") or 0),
            "flat_buy": lot_flat_level(cfg, sym, "buy"),
            "flat_sell": lot_flat_level(cfg, sym, "sell"),
            "pips_buy": ladder_pips(cfg, sym, "buy", int(cfg.get("max_open_orders_base_buy") or 0)),
            "pips_sell": ladder_pips(cfg, sym, "sell", int(cfg.get("max_open_orders_base_sell") or 0)),
            "buy": side_census(cy, 1, t0, t1),
            "sell": side_census(cy, -1, t0, t1),
            # глубина корзин ДОЛЬШЕ 180 СУТОК - тот же отбор, каким считан T-343
            "_lv180": [int(c.get("levels") or 0) for c in cy
                       if float(c.get("lifetime_hours") or 0.0) >= 4320.0],
        })
    return rows


# ---------------------------------------------------------------------------
# 4. пул кандидатов: менялся ли вообще потолок лестницы
# ---------------------------------------------------------------------------

def cap_of_file(path: str):
    """(потолок buy, потолок sell) из карточки без разбора JSON. None - нет поля."""
    try:
        if path.endswith(".gz"):
            with gzip.open(path, "rb") as fh:
                head = fh.read(400000)
            if not _CAP_B.search(head):
                with gzip.open(path, "rb") as fh:
                    head = fh.read()[-400000:]
        else:
            sz = os.path.getsize(path)
            with io.open(path, "rb") as fh:
                head = fh.read(400000)
            if not _CAP_B.search(head):
                with io.open(path, "rb") as fh:
                    fh.seek(max(0, sz - 400000))
                    head = fh.read()
    except OSError:
        return None
    b, s = _CAP_B.search(head), _CAP_S.search(head)
    if not b or not s:
        return None
    return int(b.group(1)), int(s.group(1))


def scan_pools() -> list:
    """[(имя пула, карточек, Counter потолков, без поля)] по пулам кандидатов."""
    out = []
    for g in (POOL_GLOB, POOL_GLOB2):
        for d in sorted(glob.glob(g)):
            if not os.path.isdir(d):
                continue
            files = sorted(glob.glob(os.path.join(d, "*.json.gz"))
                           + glob.glob(os.path.join(d, "*.json")))
            if not files:
                continue
            cnt, na = collections.Counter(), 0
            for f in files:
                v = cap_of_file(f)
                if v is None:
                    na += 1
                else:
                    cnt[v] += 1
            out.append((os.path.basename(d), len(files), cnt, na))
    return out


# ---------------------------------------------------------------------------
# 5. отчёт
# ---------------------------------------------------------------------------

def _pct(x, y):
    return 100.0 * x / y if y else 0.0


def _median(xs):
    """Медиана с усреднением середины при чётном счёте.

    sorted(xs)[n // 2] - это не медиана, а верхний средний элемент: на 36
    сторонах он даёт 3 там, где медиана 2.5. Расхождение мелкое, но число
    уходит оператору, и пусть оно значит ровно то, как называется.
    """
    s = sorted(xs)
    n = len(s)
    if not n:
        return 0.0
    return float(s[n // 2]) if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def render(rows: list, pools: list) -> str:
    L = []
    A = L.append
    A("T-364: ЕСТЬ ЛИ У ЧЕМПИОНОВ МАТЕРИАЛ ДЛЯ ПРАВИЛА КАПИТУЛЯЦИИ")
    A("")
    A("Оператор 20.09 сказал про наш корпус три вещи одним предложением:")
    A('  "висяков нет или мало, много колен не открывается или лестницы уже')
    A('   укорочены - в общем другая кухня с другими правилами".')
    A("Проверено по отдельности, по уже лежащим карточкам. Прогонов движка 0,")
    A("заданий ферме 0. Деньги ноги - net_profit_liquidation.")
    A("")

    # окна разные: группировать обязательно
    groups = collections.defaultdict(list)
    for r in rows:
        groups[tuple(r["period"])].append(r)
    A("ГРУППИРОВКА. Окна чемпионов РАЗНЫЕ, и сравнивать их числа между группами")
    A("нельзя. Группы (окно: символы):")
    for per in sorted(groups):
        hs = (groups[per][0]["t1"] - groups[per][0]["t0"]).total_seconds() / 3600.0
        A("  %s..%s  ~%d ч  %s"
          % (per[0], per[1], round(hs), ", ".join(sorted(x["symbol"] for x in groups[per]))))
    A("")

    # ---- короткий ответ на три утверждения, целиком из чисел ниже ----
    allsides = [(r, sd) for r in rows for sd in ("buy", "sell") if r[sd]["n"]]
    feeders = [(r, sd) for r, sd in allsides if r[sd]["neg_n"] == 0]
    eaten = [(r, sd) for r, sd in allsides
             if r[sd]["neg_n"] and (r[sd]["profit"] <= 0.0
                                    or abs(r[sd]["neg_sum"]) >= r[sd]["profit"])]
    lives = sorted(r[sd]["max_life"] for r, sd in allsides)
    capk = {"buy": "cap_buy", "sell": "cap_sell"}
    pipk = {"buy": "pips_buy", "sell": "pips_sell"}
    unused = sorted(r[capk[sd]] - r[sd]["max_levels"] for r, sd in allsides)
    at_cap = sum(1 for r, sd in allsides if r[capk[sd]] == r[sd]["max_levels"])
    ppct = []
    for r, sd in allsides:
        p = r[pipk[sd]]
        if p:
            got = p[min(max(1, r[sd]["max_levels"]), len(p)) - 1]
            ppct.append(_pct(p[-1] - got, p[-1]))
    ppct.sort()
    A("=" * 100)
    A("КОРОТКИЙ ОТВЕТ НА ТРИ УТВЕРЖДЕНИЯ - числа взяты из разделов ниже")
    A("=" * 100)
    A("")
    A("(1) 'ВИСЯКОВ НЕТ ИЛИ МАЛО' - ВЕРНО ПРО ЧИСЛО, НЕВЕРНО ПРО НАЛИЧИЕ.")
    A("    Сторон у чемпионов %d. Сторон БЕЗ ЕДИНОЙ убыточной корзины за окно: %d"
      % (len(allsides), len(feeders)))
    A("    Это и есть 'свободная сторона' оператора, и она у нас чиста полностью:")
    for i in range(0, len(feeders), 6):
        A("      " + ", ".join("%s %s" % (r["symbol"], sd) for r, sd in feeders[i:i + 6]))
    A("    НО на %d сторонах из %d убыточные корзины съедают ВЕСЬ"
      % (len(eaten), len(allsides)))
    A("    чистый итог своей стороны или больше:")
    for r, sd in sorted(eaten, key=lambda x: x[0]["symbol"]):  # rank:ok - порядок по имени
        s = r[sd]
        A("      %-7s %-4s минус %9.1f при итоге стороны %9.1f  (%s)"
          % (r["symbol"], sd, s["neg_sum"], s["profit"],
             ("%.0f%% итога" % (100.0 * abs(s["neg_sum"]) / s["profit"]))
             if s["profit"] > 0 else "сторона в минусе целиком"))
    A("    Самая долгая корзина: медиана по сторонам %.0f ч, максимум %.0f ч."
      % (_median(lives), lives[-1]))
    A("    ТО ЕСТЬ КОНСТРУКЦИЯ 'КОРМИЛЕЦ ПЛЮС ЗАЛОЖНИК' У ЧЕМПИОНОВ ЕСТЬ.")
    A("    Мало не висяков - мало СЛУЧАЕВ: см. раздел 4б, там их счёт по порогам.")
    A("")
    A("(2) 'МНОГО КОЛЕН НЕ ОТКРЫВАЕТСЯ' - ВЕРНО, И В ЦЕНЕ СИЛЬНЕЕ, ЧЕМ В КОЛЕНАХ.")
    A("    До потолка 15 дошли %d стороны из %d; не открылось колен: медиана %.1f."
      % (at_cap, len(allsides), _median(unused)))
    A("    В ПИПСАХ непройденный запас лестницы: медиана %.0f%% её длины, максимум %.0f%%."
      % (_median(ppct), ppct[-1]) if ppct else "")
    A("")
    pool_caps = collections.Counter()
    for _nm, _n, _cnt, _na in pools:
        pool_caps.update(_cnt)
    champ_caps = {(r["cap_buy"], r["cap_sell"]) for r in rows}
    A("(3) 'ЛЕСТНИЦЫ УЖЕ УКОРОЧЕНЫ' - см. раздел 3.")
    if not pools:
        A("    пулы не сканировались (--no-pool), утверждение не проверено")
    elif len(pool_caps) == 1 and champ_caps == set(pool_caps):
        A("    НЕВЕРНО ПРО ОТБОР. Потолок лестницы у ВСЕХ %d карточек пулов и у"
          % sum(pool_caps.values()))
        A("    всех %d чемпионов один и тот же (%s), то есть отбор его не"
          % (len(rows), ", ".join("%d/%d" % k for k in sorted(champ_caps))))
        A("    укорачивал - он им ни разу и не двигал: выбирать было не из чего.")
        A("    Укорачивает лестницу не отбор, а ЛОТОВЫЙ КАП: с колена 'плоский")
        A("    лот с' (раздел 2) колена ДОБАВЛЯЮТСЯ, а лот больше не растёт.")
    else:
        A("    потолок в пулах: %s; у чемпионов: %s - см. раздел 3"
          % (", ".join("%d/%d x%d" % (a, b, c) for (a, b), c in sorted(pool_caps.items())),
             ", ".join("%d/%d" % k for k in sorted(champ_caps))))
    A("")

    for per in sorted(groups, key=lambda p: -len(groups[p])):
        grp = sorted(groups[per], key=lambda r: r["symbol"])  # rank:ok - порядок показа по имени, не метрика
        A("=" * 100)
        A("ОКНО %s..%s, чемпионов %d" % (per[0], per[1], len(grp)))
        A("=" * 100)
        A("")
        A("1. ВИСЯКИ: ЗАНЯТОСТЬ СТОРОНЫ, САМАЯ ДОЛГАЯ КОРЗИНА, НЕЗАКРЫТЫЕ")
        A("   'занято' - доля часов окна, когда у стороны ОТКРЫТА хоть одна корзина")
        A("   (объединение отрезков, не сумма). 'дольше' - корзин старше порога.")
        A("")
        A("   символ  стор  корзин  занято  сам.долгая  >24ч  >96ч  >168ч  >336ч  >720ч  незакр  плавающие")
        A("   " + "-" * 105)
        for r in grp:
            for side, key in (("buy", "buy"), ("sell", "sell")):
                s = r[key]
                if not s["n"]:
                    A("   %-7s %-5s %7d   (стороны нет в окне)" % (r["symbol"], side, 0))
                    continue
                a = s["by_age"]
                A("   %-7s %-5s %7d %6.0f%% %11.0f %5d %5d %6d %6d %6d %7d %10.1f"
                  % (r["symbol"], side, s["n"], _pct(s["busy_hours"], s["window_hours"]),
                     s["max_life"], a[24]["n"], a[96]["n"], a[168]["n"], a[336]["n"],
                     a[720]["n"], s["unclosed"], s["unclosed_profit"]))
        A("")
        A("   ИТОГ НОГИ И ЦЕНА НЕЗАКРЫТОГО (это и есть 'крадёт все плюсы' в деньгах)")
        A("   символ  корзин   net_profit   ликвидация   плавающие  плав. в % от ликвидации")
        A("   " + "-" * 82)
        for r in grp:
            A("   %-7s %7d %12.0f %12.0f %11.1f %22.1f%%"
              % (r["symbol"], r["n_cycles"], r["net_profit"], r["liq"], r["floating"],
                 abs(_pct(r["floating"], r["liq"])) if r["liq"] else 0.0))
        A("")
        A("1б. ТОТ САМЫЙ СЛУЧАЙ ОПЕРАТОРА: СКОЛЬКО СТОРОНА ЗАРАБОТАЛА МОЛОДЫМИ")
        A("    КОРЗИНАМИ И СКОЛЬКО ИЗ ЭТОГО СЪЕЛИ СТАРЫЕ (граница 96 ч)")
        A("    'налог' - деньги старых корзин в процентах от ликвидационного итога")
        A("    ВСЕЙ ноги, со знаком: минус значит, что старые корзины воруют.")
        A("")
        A("   символ  стор  корзин  молодых  их деньги  старых  их деньги   налог ноги")
        A("   " + "-" * 82)
        for r in grp:
            for side in ("buy", "sell"):
                s = r[side]
                if not s["n"]:
                    continue
                old = s["by_age"][96]
                young_n = s["n"] - old["n"]
                young_p = s["profit"] - old["profit"]
                A("   %-7s %-5s %7d %8d %10.1f %7d %10.1f %11.1f%%"
                  % (r["symbol"], side, s["n"], young_n, young_p, old["n"], old["profit"],
                     (100.0 * old["profit"] / abs(r["liq"])) if r["liq"] else 0.0))
        A("")
        A("1в. СТОРОНА-КОРМИЛЕЦ И СТОРОНА-ЗАЛОЖНИК - ТА САМАЯ КОНСТРУКЦИЯ ОПЕРАТОРА")
        A("    'убыточных' - корзин, закрывшихся в минус (у кормильца их обычно НОЛЬ).")
        A("    'худшая' - одна самая дорогая корзина стороны: её деньги, часы, колена.")
        A("    'её доля минуса' - сколько процентов ВСЕГО минуса стороны она одна несёт.")
        A("    'минус к итогу стороны' - весь минус стороны к её же чистому итогу:")
        A("    больше 100% значит, что висяки съели больше, чем сторона заработала.")
        A("")
        A("   символ  стор   корзин  убыточных  весь минус  чистый итог  худшая корзина        "
          "её доля минуса  минус к итогу стороны")
        A("   " + "-" * 122)
        for r in grp:
            for side in ("buy", "sell"):
                s = r[side]
                if not s["n"]:
                    continue
                w = s["worst"]
                wtxt = ("%9.1f за %5.0f ч на %2d кол" % (w["profit"], w["hours"], w["levels"])
                        ) if w else "         нет убыточных"
                A("   %-7s %-5s %7d %10d %11.1f %12.1f  %-24s %13s %21s"
                  % (r["symbol"], side, s["n"], s["neg_n"], s["neg_sum"], s["profit"], wtxt,
                     ("%.0f%%" % _pct(w["profit"], s["neg_sum"])) if w else "-",
                     ("%.0f%%" % (100.0 * abs(s["neg_sum"]) / s["profit"]))
                     if s["profit"] > 0 else "-"))
        A("")
        A("2. ПОТОЛОК ЛЕСТНИЦЫ ПРОТИВ ТОГО, ЧТО РЕАЛЬНО ОТКРЫЛОСЬ")
        A("   'плоский лот с' - колено, с которого мартингейл упёрся в лотовый кап:")
        A("   глубже него лестница колена ДОБАВЛЯЕТ, а лот больше не растёт.")
        A("")
        A("   символ  стор  потолок  глубже всего  не открылось колен  плоский лот с  корзин на потолке")
        A("   " + "-" * 100)
        for r in grp:
            for side, key, capk, flatk in (("buy", "buy", "cap_buy", "flat_buy"),
                                           ("sell", "sell", "cap_sell", "flat_sell")):
                s = r[key]
                if not s["n"]:
                    continue
                cap = r[capk]
                at_cap = s["by_depth"].get(cap, [0])[0]
                A("   %-7s %-5s %7d %13d %19d %14s %18d"
                  % (r["symbol"], side, cap, s["max_levels"], max(0, cap - s["max_levels"]),
                     str(r[flatk]) if r[flatk] else "-", at_cap))
        A("")
        A("2в. ТО ЖЕ В ЦЕНЕ: ДОКУДА ЛЕСТНИЦА ДОСТАЛА И ДОКУДА МОГЛА БЫ")
        A("    Колено - единица счёта, а укорочена лестница тогда, когда не достаёт")
        A("    ПО ЦЕНЕ. 'достала' - пипсы от первого колена до самого глубокого")
        A("    открывшегося, 'потолок' - до колена 15 того же конфига.")
        A("")
        A("   символ  стор  глубже всего  достала, пипс  потолок, пипс  не пройдено, пипс  доля запаса")
        A("   " + "-" * 100)
        for r in grp:
            for side, capk, pk in (("buy", "cap_buy", "pips_buy"),
                                   ("sell", "cap_sell", "pips_sell")):
                s = r[side]
                if not s["n"]:
                    continue
                pips = r[pk]
                if not pips:
                    A("   %-7s %-5s %13d   (лестница не считается по этому конфигу)"
                      % (r["symbol"], side, s["max_levels"]))
                    continue
                got = pips[min(max(1, s["max_levels"]), len(pips)) - 1]
                full = pips[-1]
                A("   %-7s %-5s %13d %15.0f %14.0f %18.0f %11.0f%%"
                  % (r["symbol"], side, s["max_levels"], got, full, full - got,
                     _pct(full - got, full)))
        A("")

    A("=" * 100)
    A("2б. СВОДКА ПО ПОТОЛКУ ПО ВСЕМ СТОРОНАМ СРАЗУ")
    A("=" * 100)
    A("")
    sides = [(r, sd) for r in rows for sd in ("buy", "sell") if r[sd]["n"]]
    cap_of = {"buy": "cap_buy", "sell": "cap_sell"}
    reach = [r[cap_of[sd]] - r[sd]["max_levels"] for r, sd in sides]
    n_full = sum(1 for x in reach if x == 0)
    flats = [r["flat_buy"] if sd == "buy" else r["flat_sell"] for r, sd in sides]
    flats = [f for f in flats if f]
    A("   сторон всего %d; дошли до потолка 15 - %d (%.0f%%); не открылось колен:"
      % (len(sides), n_full, _pct(n_full, len(sides))))
    A("   минимум %d, медиана %.1f, максимум %d"
      % (min(reach), _median(reach), max(reach)))
    A("   лот упирается в кап на колене: минимум %d, медиана %.1f, максимум %d "
      "(сторон с растущим до конца лотом %d)"
      % (min(flats), _median(flats), max(flats), len(sides) - len(flats)))
    A("")
    A("=" * 100)
    A("3. УКОРОЧЕНЫ ЛИ ЛЕСТНИЦЫ ОТБОРОМ - ПОТОЛОК В ПУЛЕ КАНДИДАТОВ")
    A("=" * 100)
    A("")
    if not pools:
        A("   пулы не сканировались (--no-pool)")
    else:
        tot, cnt_all, na_all = 0, collections.Counter(), 0
        for name, n, cnt, na in pools:
            tot += n
            na_all += na
            cnt_all.update(cnt)
            vals = sorted(cnt)
            A("   %-34s карточек %4d  потолки %s%s"
              % (name, n, ", ".join("%d/%d x%d" % (a, b, cnt[(a, b)]) for a, b in vals) or "-",
                 "  без поля %d" % na if na else ""))
        A("")
        A("   ВСЕГО карточек пулов %d, без поля %d, потолки: %s"
          % (tot, na_all, ", ".join("%d/%d x%d" % (a, b, c)
                                    for (a, b), c in sorted(cnt_all.items()))))
        A("   Потолок чемпионов: %s"
          % ", ".join(sorted({"%d/%d" % (r["cap_buy"], r["cap_sell"]) for r in rows})))
    A("")

    A("=" * 100)
    A("4. МАТЕРИАЛ ДЛЯ ПОРОГОВ КАМПАНИИ T-362 (96 / 168 / 336 / 720 ч)")
    A("=" * 100)
    A("")
    A("   'доля денег' - сколько процентов ликвидационного итога НОГИ несут корзины,")
    A("   доживающие до порога. Правило капитуляции трогает ТОЛЬКО их, значит это")
    A("   и есть верхняя граница того, что рука вообще может сдвинуть напрямую.")
    A("")
    camp = [r for r in rows if r["symbol"] in CAMPAIGN_LEGS]
    A("   нога     стор  порог  корзин  доля корзин  их деньги  доля денег ноги  лет с такой корзиной")
    A("   " + "-" * 100)
    for r in sorted(camp, key=lambda x: x["symbol"]):  # rank:ok - порядок показа по имени, не метрика
        for side in ("buy", "sell"):
            s = r[side]
            if not s["n"]:
                continue
            for age in (96, 168, 336, 720):
                a = s["by_age"][age]
                A("   %-8s %-5s %6d %7d %11.1f%% %10.1f %15.1f%% %19d"
                  % (r["symbol"], side, age, a["n"], _pct(a["n"], s["n"]), a["profit"],
                     _pct(abs(a["profit"]), abs(r["liq"])) if r["liq"] else 0.0, a["years"]))
    A("")
    A("   ГДЕ МАТЕРИАЛА НЕТ (порог берёт меньше одной корзины в год окна):")
    years = 4.0
    empty = []
    for r in sorted(camp, key=lambda x: x["symbol"]):  # rank:ok - порядок показа по имени, не метрика
        for side in ("buy", "sell"):
            s = r[side]
            if not s["n"]:
                continue
            for age in (96, 168, 336, 720):
                a = s["by_age"][age]
                if a["n"] < years:
                    empty.append("%s %s %dч: %d корзин за окно" % (r["symbol"], side, age, a["n"]))
    if empty:
        for e in empty:
            A("     * " + e)
    else:
        A("     нет таких клеток")
    A("")
    A("4б. ТО ЖЕ, РАЗЛОЖЕННОЕ: КАКИЕ ДЕНЬГИ РУКА ВООБЩЕ БЕРЁТ В РУКИ")
    A("")
    A("    Нетто предыдущей таблицы прячет обе половины, а они РАЗНОГО РОДА.")
    A("    Корзина, дожившая до порога и закрывшаяся В ПЛЮС, - это деньги,")
    A("    которыми рука РИСКУЕТ; закрывшаяся в минус - деньги, которые она")
    A("    может уменьшить. Обе половины из net_profit_liquidation карточки.")
    A("")
    A("    ЧЕГО ЭТА ТАБЛИЦА НЕ ГОВОРИТ, И ЭТО НЕ ПРИДИРКА. Она НЕ утверждает,")
    A("    что плюс будет потерян целиком: ступень 1 кампании опускает цель")
    A("    только ДО БЕЗУБЫТКА (t362_surrender_sweep.py:8-12), значит прибыльная")
    A("    корзина теряет лишь ярусную надбавку, а не всю прибыль. Это ВЕРХНЯЯ")
    A("    ГРАНИЦА риска, а не оценка потери. Для контрольной руки с тупым")
    A("    закрытием по возрасту граница другая: там в игре плавающий результат")
    A("    В МОМЕНТ ПОРОГА, которого в карточке нет вовсе.")
    A("")
    A("    ПОТОЛОК ПОЛЬЗЫ ТОЖЕ СУЖЕН, И ПО ТОЙ ЖЕ ПРИЧИНЕ: раз цель не уходит")
    A("    ниже безубытка, убыточная корзина, которая до цели ТАК И НЕ ДОШЛА")
    A("    (открыта на конец окна), ступени 1 НЕДОСТУПНА - опускать некуда.")
    A("    Столбец 'из них по tp' - убыточные корзины, которые до цели дошли:")
    A("    только на них рычаг и может сработать.")
    A("")
    A("   нога     стор  порог  корзин  в плюс  риск плюсом  в минус  минус под рукой  из них по tp  пойман минус стороны")
    A("   " + "-" * 118)
    for r in sorted(camp, key=lambda x: x["symbol"]):  # rank:ok - порядок показа по имени, не метрика
        for side in ("buy", "sell"):
            s = r[side]
            if not s["n"]:
                continue
            for age in (96, 168, 336, 720):
                a = s["by_age"][age]
                A("   %-8s %-5s %6d %7d %7d %12.1f %8d %16.1f %5d/%9.1f %21s"
                  % (r["symbol"], side, age, a["n"], a["pos_n"], a["pos"],
                     a["neg_n"], a["neg"], a["neg_tp_n"], a["neg_tp"],
                     ("%.0f%%" % _pct(a["neg"], s["neg_sum"])) if s["neg_sum"] else "минуса нет"))
    A("")
    A("   ЧИСЛО НЕЗАВИСИМЫХ СЛУЧАЕВ, НА КОТОРЫХ РУКА ВООБЩЕ МОЖЕТ ВЫИГРАТЬ")
    A("   (убыточных корзин, доживших до порога - меньше трёх это не замер, а анекдот)")
    A("")
    A("   нога      стор   96ч  168ч  336ч  720ч   всего убыточных за окно")
    A("   " + "-" * 70)
    for r in sorted(camp, key=lambda x: x["symbol"]):  # rank:ok - порядок показа по имени, не метрика
        for side in ("buy", "sell"):
            s = r[side]
            if not s["n"]:
                continue
            A("   %-8s %-5s %5d %5d %5d %5d %25d"
              % (r["symbol"], side, s["by_age"][96]["neg_n"], s["by_age"][168]["neg_n"],
                 s["by_age"][336]["neg_n"], s["by_age"][720]["neg_n"], s["neg_n"]))
    A("")

    A("=" * 100)
    A("5. СВЕРКА С T-343: 'ДОЛЯ ВИСЯКОВ НА ПОТОЛКЕ' 83 / 66 / 62 / 26 / 7 ПРОЦЕНТОВ")
    A("=" * 100)
    A("")
    A("   Те числа посчитаны по СТА конфигам пула и по корзинам ДОЛЬШЕ 180 СУТОК")
    A("   (docs/reports/T343_ladder_stop.txt, граница названа там же). Это описание")
    A("   СЕМЕЙСТВА, а не чемпиона. Здесь - тот же счёт по карточке чемпиона.")
    A("")
    A("   нога     корзин дольше 4320 ч   из них на потолке 15   доля   медиана колен")
    A("   " + "-" * 82)
    for r in sorted(camp, key=lambda x: x["symbol"]):  # rank:ok - порядок показа по имени, не метрика
        cap = max(r["cap_buy"], r["cap_sell"])
        lv180 = r.get("_lv180") or []
        n180 = len(lv180)
        at_cap = sum(1 for lv in lv180 if lv >= cap)
        med = sorted(lv180)[n180 // 2] if n180 else 0
        A("   %-8s %19d %22d %6s %14s"
          % (r["symbol"], n180, at_cap,
             ("%.0f%%" % _pct(at_cap, n180)) if n180 else "-",
             str(med) if n180 else "-"))
    A("")
    A("   ЧИТАТЬ ТАК: если у чемпиона корзин дольше 180 суток НЕТ, число T-343")
    A("   про его символ не опровергнуто и не подтверждено - оно просто про")
    A("   другую популяцию. Противоречия между ним и словами оператора нет.")
    A("")
    A("=" * 100)
    A("6. ЧТО ИЗ ЭТОГО СЛЕДУЕТ ДЛЯ КАМПАНИИ T-362 ДО ТОГО, КАК ОНА ДОСЧИТАЕТ")
    A("=" * 100)
    A("")
    A("   Обе стороны сложены: рука кампании ставит порог на ОБЕ сразу")
    A("   (t362_surrender_sweep.py, поле на buy и на sell одновременно).")
    A("   'риск' - деньги прибыльных корзин, доживших до порога, целиком.")
    A("   'достижимый минус' - убыток корзин, которые до цели ДОШЛИ (закрылись")
    A("   по tp): только их ступень 1 и может удешевить.")
    A("   'недостижимый' - убыток корзин, до цели так и не дошедших: цель")
    A("   опускать некуда, ступень 1 их не трогает.")
    A("")
    A("   НАСКОЛЬКО 'риск' ЗАВЫШЕН - ЗАВИСИТ ОТ ДОЛИ СЖАТИЯ, И ЭТО ОЦЕНКА, НЕ")
    A("   ЗАМЕР: при frac = 1.0 цель встаёт РОВНО в безубыток, и прибыльная")
    A("   корзина, дожившая до порога, теряет почти всю свою прибыль - там")
    A("   граница почти тугая; при frac = 0.5 цель на полпути, и риск вдвое")
    A("   меньше столбца. Разложение по frac в карточках не считается ничем -")
    A("   его даст только сама кампания.")
    A("")
    A("   ОБЕ КОЛОНКИ - ИЗ БАЗОВОЙ ТРАЕКТОРИИ. Закрыв корзину раньше, рука")
    A("   меняет всё, что за ней: числа ограничивают выбор руки, а не её исход.")
    A("")
    A("   нога     порог  прибыльных   риск  убыточных достижимых  достижимый минус  недостижимый  потолок пользы к риску")
    A("   " + "-" * 118)
    for r in sorted(camp, key=lambda x: x["symbol"]):  # rank:ok - порядок показа по имени, не метрика
        for age in (96, 168, 336, 720):
            pos_n = pos = ntp = tp = nop = op = 0.0
            for side in ("buy", "sell"):
                s = r[side]
                if not s["n"]:
                    continue
                a = s["by_age"][age]
                pos_n += a["pos_n"]; pos += a["pos"]
                ntp += a["neg_tp_n"]; tp += a["neg_tp"]
                nop += a["neg_open_n"]; op += a["neg_open"]
            A("   %-8s %5d %11d %8.1f %19d %17.1f %13.1f %22s"
              % (r["symbol"], age, int(pos_n), pos, int(ntp), tp, op,
                 ("%.2f" % (abs(tp) / pos)) if pos > 0 else ("нет риска" if tp else "пусто")))
        A("")
    A("   ЧИТАТЬ ТАК. Отношение меньше 1 значит: даже если рычаг спасёт ВЕСЬ")
    A("   достижимый минус до копейки и не тронет ни одной прибыльной корзины,")
    A("   он всё равно берёт в руки больше денег, чем может спасти. Это НЕ")
    A("   предсказание исхода руки - это границы того, между чем она выбирает.")
    A("")
    A("   ГДЕ РУКА ИЗМЕРЯЕТ ШУМ: порог, до которого доживает меньше ТРЁХ")
    A("   убыточных корзин за всё окно - на нём выигрывать нечему и нечем.")
    thin = []
    for r in sorted(camp, key=lambda x: x["symbol"]):  # rank:ok - порядок показа по имени, не метрика
        for age in (96, 168, 336, 720):
            ntp = sum(r[sd]["by_age"][age]["neg_tp_n"] for sd in ("buy", "sell") if r[sd]["n"])
            nneg = sum(r[sd]["by_age"][age]["neg_n"] for sd in ("buy", "sell") if r[sd]["n"])
            if ntp < 3:
                thin.append("%s %d ч: убыточных %d, из них рычагу доступны %d"
                            % (r["symbol"], age, nneg, ntp))
    for t in thin:
        A("     * " + t)
    if not thin:
        A("     нет таких клеток")
    A("")

    A("=" * 100)
    A("7. СМЕЩЕНИЕ, КОТОРОЕ РАБОТАЕТ В ПОЛЬЗУ ОПЕРАТОРА, А НЕ ПРОТИВ НЕГО")
    A("=" * 100)
    A("")
    A("   ДОЛГ (владелец T-338, лечится прогоном, не оговоркой). Карточки всех")
    A("   чемпионов посчитаны движком, который НЕ ИСПОЛНЯЕТ ct-блок советника:")
    A("   измерено 18.09 на переписи 8071 карточки - у 16142 сторон из 16142")
    A("   советник в этот блок входит, а наш порт не входит нигде")
    A("   (docs/FINDINGS.md, T-338.2). Блок раз в 90 секунд проверяет, убыточна")
    A("   ли ярусная цель С УЧЁТОМ свопа и комиссии, и переносит цель на")
    A("   безубыток. Значит у настоящего бота корзина, которую съел перенос,")
    A("   закрывается РАНЬШЕ и МЕЛЬЧЕ, чем у нас.")
    A("")
    A("   НАПРАВЛЕНИЕ СМЕЩЕНИЯ НАЗВАНО ЯВНО: все числа выше - ВЕРХНЯЯ оценка")
    A("   висяков. У настоящего советника их было бы МЕНЬШЕ и они были бы")
    A("   КОРОЧЕ, а колен открывалось бы МЕНЬШЕ. То есть смещение работает")
    A("   в пользу оператора: если он неправ на НАШИХ карточках, на настоящем")
    A("   боте он неправ слабее, а не сильнее.")
    A("")
    A("   ОЦЕНКА, НЕ ЗАМЕР, И ОНА ПРО САМУ КАМПАНИЮ: ступень 1 T-362 (сжать")
    A("   цель к безубытку по ВОЗРАСТУ) и пропущенный ct-блок (сжать цель к")
    A("   безубытку, КОГДА ЦЕЛЬ СТАЛА УБЫТОЧНОЙ С ИЗДЕРЖКАМИ) - это один и тот")
    A("   же рычаг с разным спусковым крючком. Прочитано в двух источниках")
    A("   (T-338.2 про советника, шапка t362_surrender_sweep.py про кампанию),")
    A("   но НИ ОДНИМ прогоном не сверено. Если это так, кампания ищет порог")
    A("   возраста для механизма, у которого в оригинале спусковой крючок")
    A("   точнее по построению - он срабатывает ровно тогда, когда держать")
    A("   стало невыгодно. Проверяется одним прогоном, здесь не проверено.")
    A("")

    A("-" * 100)
    A("ГРАНИЦЫ")
    A("-" * 100)
    A("ГРАНИЦА КОРПУСА: у 14 чемпионов одно окно (2022-06..2026-07) и одна книга")
    A("издержек, у 4 - пятимесячное окно 2025 года. Независимых годовых наблюдений")
    A("столько, сколько их есть; перепись их не умножает.")
    A("ГРАНИЦА КОРПУСА: у НЕЗАКРЫТОЙ корзины lifetime_hours доходит до последнего")
    A("тика ленты, а лента бывает длиннее заказанного окна (у USDJPY на ~13 суток).")
    A("Занятость от этого завышается меньше чем на 1%, править нечем - это свойство")
    A("карточки, а не счёта.")
    A("ГРАНИЦА КОРПУСА: 'глубже всего' читается из поля levels, то есть глубина НА")
    A("МОМЕНТ ЗАКРЫТИЯ. Для лестницы, которая только доливает, это и есть максимум.")
    A("ГРАНИЦА КОРПУСА: сравнение чемпиона с пулом в разделе 3 идёт по ПОТОЛКУ")
    A("лестницы и только по нему. Пул из ста конфигов не переписан по висякам")
    A("и по глубине - это отдельная работа, и она у T-364 в соседней ветке.")
    A("ДОЛГ, ВЛАДЕЛЕЦ T-338: пропущенный ct-блок (раздел 7). Лечится прогоном с")
    A("правильными воротами против нынешних, оговоркой не лечится.")
    A("ОЦЕНКА (не измерение): доля денег порога - это то, что правило капитуляции")
    A("трогает НАПРЯМУЮ. Изменив траекторию, оно сдвинет и остальные корзины;")
    A("точную цифру даёт только прогон.")
    A("ЗАМЕР, А НЕ ОЦЕНКА: всё, что в разделах 1, 1б, 1в, 2, 2в, 3, 4, 4б и 5 -")
    A("счёт по полям карточки. Оценки в отчёте ровно две и обе помечены: доля")
    A("денег порога как мера силы рычага (выше) и родство ступени 1 с ct-блоком")
    A("(раздел 7).")
    return chr(10).join(L) + chr(10)


# ---------------------------------------------------------------------------
# 6. самопроверка
# ---------------------------------------------------------------------------

def self_test() -> int:
    bad = []
    t0 = datetime.datetime(2022, 1, 1)
    t1 = datetime.datetime(2022, 1, 11)  # 240 часов

    # 1. ОБЪЕДИНЕНИЕ, А НЕ СУММА. Два отрезка по 10 ч, пересекающиеся на 5 ч,
    #    дают занятость 15 ч. Наивная сумма дала бы 20 - и занятость > 100%.
    if abs(union_hours([(0.0, 10.0), (5.0, 15.0)]) - 15.0) > 1e-9:
        bad.append("объединение двух пересекающихся отрезков дало %.3f вместо 15"
                   % union_hours([(0.0, 10.0), (5.0, 15.0)]))
    if abs(overlap_hours([(0.0, 10.0), (5.0, 15.0)]) - 5.0) > 1e-9:
        bad.append("пересечение не опознано")
    if union_hours([]) != 0.0:
        bad.append("пустой вход дал ненулевую занятость")

    # 2. ПОРОГ ВКЛЮЧИТЕЛЬНЫЙ И НЕ СЪЕЗЖАЕТ. Корзина ровно 168.0 ч обязана
    #    попасть в порог 168 и НЕ попасть в 336.
    cyc = [{"direction": 1, "levels": 3, "open_time": "2022-01-01T00:00:00",
            "close_time": "2022-01-08T00:00:00", "lifetime_hours": 168.0,
            "profit": 10.0, "closed": True, "lot_seconds": 100.0},
           {"direction": 1, "levels": 2, "open_time": "2022-01-02T00:00:00",
            "close_time": "2022-01-08T23:00:00", "lifetime_hours": 167.9,
            "profit": 1.0, "closed": True, "lot_seconds": 10.0}]
    s = side_census(cyc, 1, t0, t1)
    if s["by_age"][168]["n"] != 1 or s["by_age"][336]["n"] != 0:
        bad.append("порог 168 взял %d корзин, 336 взял %d - ожидалось 1 и 0"
                   % (s["by_age"][168]["n"], s["by_age"][336]["n"]))
    if abs(s["by_age"][168]["profit"] - 10.0) > 1e-9:
        bad.append("деньги порога посчитаны не по тем корзинам")

    # 3. СТОРОНЫ НЕ СМЕШИВАЮТСЯ. Две корзины buy и одна sell: sell обязан
    #    вернуть ровно одну, и её деньги.
    mixed = cyc + [{"direction": -1, "levels": 9, "open_time": "2022-01-01T00:00:00",
                    "close_time": None, "lifetime_hours": 500.0, "profit": -70.0,
                    "closed": False, "lot_seconds": 9999.0}]
    sb, ss = side_census(mixed, 1, t0, t1), side_census(mixed, -1, t0, t1)
    if sb["n"] != 2 or ss["n"] != 1:
        bad.append("разделение сторон дало buy=%d sell=%d вместо 2 и 1" % (sb["n"], ss["n"]))
    if abs(ss["profit"] + 70.0) > 1e-9:
        bad.append("деньги стороны sell посчитаны неверно")

    # 4. НЕЗАКРЫТАЯ КОРЗИНА СЧИТАЕТСЯ И НЕ ТЕРЯЕТ НИ ВОЗРАСТА, НИ УБЫТКА.
    #    Это главный класс, ради которого прибор и написан: именно незакрытые
    #    выпадают из net_profit, и именно их оператор зовёт висяком.
    if ss["unclosed"] != 1 or abs(ss["unclosed_profit"] + 70.0) > 1e-9:
        bad.append("незакрытая корзина потеряна: unclosed=%d деньги=%.1f"
                   % (ss["unclosed"], ss["unclosed_profit"]))
    if ss["by_age"][336]["n"] != 1:
        bad.append("незакрытая корзина 500 ч не попала в порог 336")
    if ss["max_life"] != 500.0 or ss["max_levels"] != 9:
        bad.append("самая долгая/глубокая корзина стороны определена неверно")

    # 5. ЗАНЯТОСТЬ СЧИТАЕТСЯ ОТ НАЧАЛА ОКНА, А НЕ ОТ ПЕРВОЙ КОРЗИНЫ. Одна
    #    корзина 120 ч в окне 240 ч даёт ровно 50%.
    one = [{"direction": 1, "levels": 1, "open_time": "2022-01-03T00:00:00",
            "close_time": "2022-01-08T00:00:00", "lifetime_hours": 120.0,
            "profit": 1.0, "closed": True, "lot_seconds": 1.0}]
    s1 = side_census(one, 1, t0, t1)
    if abs(100.0 * s1["busy_hours"] / s1["window_hours"] - 50.0) > 1e-6:
        bad.append("занятость посчитана как %.2f%% вместо 50%%"
                   % (100.0 * s1["busy_hours"] / s1["window_hours"]))

    # 5б. КОРЗИНА СТОИТ ТАМ, ГДЕ ОТКРЫЛАСЬ. Две корзины по 24 ч, разнесённые
    #     на сто часов, обязаны дать 48 ч занятости. Если отрезки положить в
    #     одну точку окна, они схлопнутся в 24 - и занятость станет враньём.
    two = [{"direction": 1, "levels": 1, "open_time": "2022-01-01T00:00:00",
            "close_time": "2022-01-02T00:00:00", "lifetime_hours": 24.0,
            "profit": 1.0, "closed": True, "lot_seconds": 1.0},
           {"direction": 1, "levels": 1, "open_time": "2022-01-05T04:00:00",
            "close_time": "2022-01-06T04:00:00", "lifetime_hours": 24.0,
            "profit": 1.0, "closed": True, "lot_seconds": 1.0}]
    s2 = side_census(two, 1, t0, t1)
    if abs(s2["busy_hours"] - 48.0) > 1e-6:
        bad.append("две разнесённые корзины дали занятость %.2f ч вместо 48 - "
                   "отрезки кладутся не по времени открытия" % s2["busy_hours"])

    # 6. ПУСТОЙ ВХОД НЕ ПАДАЕТ - иначе прибор умирает на первой ноге без стороны
    e = side_census([], 1, t0, t1)
    if e["n"] != 0 or e["busy_hours"] != 0.0 or e["by_age"][720]["n"] != 0:
        bad.append("пустая сторона вернула не пустоту")

    # 7. ЧТЕНИЕ ВРЕМЕНИ С НАНОСЕКУНДАМИ - формат карточек именно такой
    if parse_ts("2022-06-01T00:05:02.166000000") != datetime.datetime(2022, 6, 1, 0, 5, 2, 166000):
        bad.append("наносекундная метка времени прочитана неверно")

    # 7б. МЕДИАНА ПРИ ЧЁТНОМ СЧЁТЕ - СРЕДНЕЕ СЕРЕДИНЫ, А НЕ ВЕРХНИЙ ЭЛЕМЕНТ.
    #     На 36 сторонах подмена даёт 3 там, где медиана 2.5, и это число
    #     уходит оператору.
    if abs(_median([0, 2, 3, 9]) - 2.5) > 1e-9 or abs(_median([1, 5, 9]) - 5.0) > 1e-9:
        bad.append("медиана чётного набора посчитана как %.3f вместо 2.5"
                   % _median([0, 2, 3, 9]))
    if _median([]) != 0.0:
        bad.append("медиана пустого набора не ноль")

    # 8. МИНУС СТОРОНЫ СЧИТАЕТСЯ ОТДЕЛЬНО ОТ ПЛЮСА, А ХУДШАЯ КОРЗИНА - САМАЯ
    #    ДОРОГАЯ, А НЕ ПЕРВАЯ И НЕ САМАЯ ДОЛГАЯ. На этом и строится весь
    #    раздел про сторону-заложника: перепутать знак или взять не ту
    #    корзину - значит назвать оператору другое число.
    # порядок НАМЕРЕННО такой, что ни самая долгая, ни самая глубокая корзина
    # не стоит последней: иначе подмена "максимум = последнее значение"
    # проходит незамеченной
    hostage = [
        {"direction": -1, "levels": 2, "open_time": "2022-01-09T00:00:00",
         "close_time": "2022-01-11T00:00:00", "lifetime_hours": 336.0,
         "profit": 40.0, "closed": True, "lot_seconds": 2.0},
        {"direction": -1, "levels": 13, "open_time": "2022-01-02T00:00:00",
         "close_time": "2022-01-09T00:00:00", "lifetime_hours": 168.0,
         "profit": -200.0, "closed": True, "lot_seconds": 9.0},
        {"direction": -1, "levels": 4, "open_time": "2022-01-01T00:00:00",
         "close_time": "2022-01-02T00:00:00", "lifetime_hours": 24.0,
         "profit": -5.0, "closed": True, "lot_seconds": 1.0},
    ]
    h = side_census(hostage, -1, t0, t1)
    if h["neg_n"] != 2 or abs(h["neg_sum"] + 205.0) > 1e-9:
        bad.append("минус стороны посчитан как %d корзин на %.1f вместо 2 на -205.0"
                   % (h["neg_n"], h["neg_sum"]))
    if not h["worst"] or abs(h["worst"]["profit"] + 200.0) > 1e-9 \
            or h["worst"]["levels"] != 13 or abs(h["worst"]["hours"] - 168.0) > 1e-9:
        bad.append("худшая корзина определена неверно: %r" % (h["worst"],))
    if abs(h["profit"] - (-165.0)) > 1e-9:
        bad.append("чистый итог стороны разошёлся с суммой корзин")
    # глубина 4, 13, 2 - самая глубокая 13, а НЕ последняя и не первая:
    # на этом числе стоит весь ответ "много колен не открывается"
    if h["max_levels"] != 13 or abs(h["max_life"] - 336.0) > 1e-9:
        bad.append("максимум по стороне взят не по всем корзинам: колен %d, часов %.0f"
                   % (h["max_levels"], h["max_life"]))

    # 8б. ХУДШАЯ - ПО ДЕНЬГАМ, А НЕ ПО ВОЗРАСТУ И НЕ ПО ГЛУБИНЕ. Отдельная
    #     выборка, где самая ДОЛГАЯ и самая ГЛУБОКАЯ убыточная корзина стоит
    #     копейки, а самая дорогая коротка и мелка: без неё обе подмены
    #     ("худшая = самая долгая", "худшая = самая глубокая") проходят молча.
    twist = [{"direction": 1, "levels": 12, "open_time": "2022-01-05T00:00:00",
              "close_time": "2022-01-09T00:00:00", "lifetime_hours": 800.0,
              "profit": -1.0, "closed": True, "lot_seconds": 1.0},
             {"direction": 1, "levels": 2, "open_time": "2022-01-01T00:00:00",
              "close_time": "2022-01-05T00:00:00", "lifetime_hours": 96.0,
              "profit": -900.0, "closed": True, "lot_seconds": 5.0}]
    tw = side_census(twist, 1, t0, t1)
    if not tw["worst"] or abs(tw["worst"]["profit"] + 900.0) > 1e-9 \
            or abs(tw["worst"]["hours"] - 96.0) > 1e-9 or tw["worst"]["levels"] != 2:
        bad.append("худшая корзина выбрана по возрасту или глубине, а не по деньгам: %r"
                   % (tw["worst"],))

    # 9. РАЗЛОЖЕНИЕ ПОРОГА НА ПЛЮС И МИНУС. Порог 168 берёт корзины 168 и 336
    #    часов: одна в минус на -200, одна в плюс на +40. Нетто +(-160) прячет
    #    обе половины, а правило капитуляции отдаёт ПЛЮС и спасает МИНУС.
    a168 = h["by_age"][168]
    if a168["n"] != 2 or a168["pos_n"] != 1 or a168["neg_n"] != 1:
        bad.append("порог 168 разложен как n=%d плюс=%d минус=%d вместо 2/1/1"
                   % (a168["n"], a168["pos_n"], a168["neg_n"]))
    if abs(a168["pos"] - 40.0) > 1e-9 or abs(a168["neg"] + 200.0) > 1e-9:
        bad.append("деньги разложения порога 168: плюс %.1f минус %.1f вместо 40.0 и -200.0"
                   % (a168["pos"], a168["neg"]))
    if abs(a168["pos"] + a168["neg"] - a168["profit"]) > 1e-9:
        bad.append("плюс и минус порога не складываются в его нетто")
    a720 = h["by_age"][720]
    if a720["n"] != 0 or a720["neg_n"] != 0 or a720["neg"] != 0.0:
        bad.append("пустой порог вернул не пустоту")

    # 9б. ДОСТУПНОСТЬ РЫЧАГУ. Ступень 1 работает только на корзине, ДОШЕДШЕЙ
    #     до цели: убыток по tp рычагу доступен, незакрытый висяк - нет.
    #     Перепутать их значит обещать оператору пользу там, где рычага нет.
    reach = [{"direction": 1, "levels": 5, "open_time": "2022-01-01T00:00:00",
              "close_time": "2022-01-09T00:00:00", "lifetime_hours": 200.0,
              "profit": -30.0, "closed": True, "close_reason": "tp", "lot_seconds": 1.0},
             {"direction": 1, "levels": 9, "open_time": "2022-01-01T00:00:00",
              "close_time": None, "lifetime_hours": 400.0,
              "profit": -70.0, "closed": False, "close_reason": None, "lot_seconds": 1.0},
             {"direction": 1, "levels": 4, "open_time": "2022-01-01T00:00:00",
              "close_time": "2022-01-09T00:00:00", "lifetime_hours": 200.0,
              "profit": -5.0, "closed": True, "close_reason": "tp", "lot_seconds": 1.0},
             {"direction": 1, "levels": 3, "open_time": "2022-01-01T00:00:00",
              "close_time": "2022-01-09T00:00:00", "lifetime_hours": 200.0,
              "profit": 11.0, "closed": True, "close_reason": "tp", "lot_seconds": 1.0}]
    # две доступные рычагу корзины против одной недоступной: счёт 2 и 1 ловит
    # подмену одного условия другим, а счёт 1 и 1 её пропускает
    rc = side_census(reach, 1, t0, t1)["by_age"][168]
    if rc["neg_n"] != 3 or rc["neg_tp_n"] != 2 or abs(rc["neg_tp"] + 35.0) > 1e-9:
        bad.append("доступный рычагу минус посчитан как %d корзин на %.1f вместо 2 на -35.0"
                   % (rc["neg_tp_n"], rc["neg_tp"]))
    if rc["neg_open_n"] != 1 or abs(rc["neg_open"] + 70.0) > 1e-9:
        bad.append("недоступный рычагу висяк потерян: %d корзин на %.1f"
                   % (rc["neg_open_n"], rc["neg_open"]))
    if rc["pos_n"] != 1 or abs(rc["pos"] - 11.0) > 1e-9:
        bad.append("прибыльная корзина попала не в ту половину")

    # 10. СТОРОНА БЕЗ УБЫТОЧНЫХ КОРЗИН - это КОРМИЛЕЦ, и он обязан
    #     отличаться от стороны, у которой минус просто не посчитан.
    feeder = side_census([{"direction": 1, "levels": 1, "open_time": "2022-01-01T00:00:00",
                           "close_time": "2022-01-02T00:00:00", "lifetime_hours": 24.0,
                           "profit": 7.0, "closed": True, "lot_seconds": 1.0}], 1, t0, t1)
    if feeder["neg_n"] != 0 or feeder["neg_sum"] != 0.0 or feeder["worst"] is not None:
        bad.append("сторона без убыточных корзин отмечена как убыточная")

    if bad:
        print("САМОПРОВЕРКА t364_champion_material: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t364_champion_material: OK (занятость объединяет отрезки, "
          "порог включительный, стороны не смешаны, незакрытая корзина не теряется, "
          "окно считается от своего начала, пустой вход не падает, минус стороны "
          "считается отдельно от плюса, худшая корзина - самая дорогая, порог "
          "разложен на отдаваемый плюс и спасаемый минус)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", action="append")
    ap.add_argument("--no-pool", action="store_true", help="не сканировать пулы кандидатов")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T364_champion_material.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    rows = collect_champions(a.symbol)
    pools = [] if a.no_pool else scan_pools()
    txt = render(rows, pools)
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print(txt, end="")
    print("записано: %s" % os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
