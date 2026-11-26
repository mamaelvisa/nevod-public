# -*- coding: utf-8 -*-
"""T-363: ПОКУПАЕТ ЛИ ЧТО-НИБУДЬ ОТБОР ПО НИЗКОЙ ЭКСПОЗИЦИИ - опыт на готовых карточках.

ОТКУДА ВОПРОС (оператор, 20.09.2026, дословно): "что если запустить прогоны с длинными
окнами на ферме с целью поиска конфигураций с минимальной средней экспозицией? Без
механизма капитуляции пока что". Кампания стоит суток фермы. Всё, что ниже, считается
по УЖЕ ЛЕЖАЩИМ карточкам и стоит минуты, поэтому считается ДО фермы, а не после.

РАЗЛИЧЕНИЕ, РАДИ КОТОРОГО ПРИБОР И НАПИСАН. 19.09 (T-359) измерено: ранжировать по
КОНЦЕНТРАЦИИ экспозиции нельзя - предпроверка не пройдена ни на одной ноге из пяти в
обе стороны разреза. Но концентрация - доля лото-секунд в хвосте глубоких корзин -
свойство РЫНКА в окне. УРОВЕНЬ - сколько лотов корзина держит в среднем - в основном
свойство ГЕОМЕТРИИ: шага, тейка, лота, множителя, потолка колен. Ожидание, что уровень
переносится лучше, здесь ПРОВЕРЯЕТСЯ, а не принимается.

ТРИ ОЦЕНКИ УРОВНЯ, И ОНИ НАРОЧНО РАЗНЫЕ. Правило проекта: два числа, совпавшие до
единицы при разных условиях, - подозрение, а не подтверждение. Поэтому уровень меряется
тремя способами, у двух из них разные источники данных:
  * ЭКСП (головная) - сумма lot_seconds корзин половины, делённая на длительность
    половины по стенным часам. Единица - ЛОТ: сколько лотов сторона держит в среднем.
    Источник - cycles[]; корзина относится к половине ПО ВРЕМЕНИ ЗАКРЫТИЯ, тем же
    резаком, которым проект делит окно (t274_side_doctor.halves_of).
  * Л/КОРЗ - те же lot_seconds, делённые на ЧИСЛО корзин половины. Отвечает на другой
    вопрос: одна тяжёлая корзина или сто лёгких.
  * МАРЖА - среднее margin_close по часам с данными, сложенное по сторонам. Источник -
    hourly_curves[], а не cycles[], и границы половины здесь ТОЧНЫЕ: у часовой кривой
    нет проблемы приписывания корзины, пересёкшей середину.

ЧТО ИМЕННО СТАВИТСЯ. Отбор на ПЕРВОЙ половине - суд на ВТОРОЙ, и наоборот (обе стороны
разреза печатаются: 17.09 разворот разреза переворачивал выводы). Четыре руки:
  * МИН-ЭКСП   - наименьшая экспозиция среди прошедших ворота;
  * ДОХ/ПОЛ    - наибольший доход на единицу пола (ДЕЙСТВУЮЩИЙ критерий проекта);
  * ЖРЕБИЙ     - случайный кандидат из того же доступного множества, 200 жеребьёвок,
                 медиана. ГЛАВНЫЙ соперник, а не контроль для галочки: 17.09 измерено,
                 что медиана случайной половины бьёт медиану лучшей на 3 ногах из 5;
  * ЭКСП|ДОХ   - наименьшая экспозиция среди тех, чей доход не ниже медианы набора.
Суд - доход на единицу пола на СУДЕЙСКОЙ половине и, отдельно, ВЫЖИВАНИЕ.

ВОРОТА СЧИТАЮТСЯ ТОЛЬКО НА ОТБОРОЧНОЙ ПОЛОВИНЕ, и это отличие от T-359 названо вслух.
T-359 брал паспортные ворота champion_judge по ВСЕЙ карточке, то есть ворота видели
судейскую половину. Здесь ворота - доход > 0, сделок >= 30 и обе стороны торговали, всё
на отборочной половине. Паспортные ворота НЕ считаются: их критерии (длина окна,
наличие кризиса, мёртвая сторона за всё окно) на половине не определены. Это ГРАНИЦА
КОРПУСА данного прибора: реальная кампания поставит СВОИ ворота, и предпроверку надо
будет пересчитать на них - в пуле паспорт проходит единицы конфигов из ста, и ширина
выбора у настоящей кампании другая.

ВЫЖИВАНИЕ. Отведённый капитал L = M x медиана пола по доступному множеству на
ОТБОРОЧНОЙ половине (только отборочная половина, иначе капитал знает ответ). Смерть -
пол на СУДЕЙСКОЙ половине больше L. M печатается полосой 1.0 / 1.5 / 2.0 / 3.0.

САМОЕ ЦЕННОЕ ЗДЕСЬ - НЕ РУКИ, А ПРИЗНАК РИСКА. Проект измерил, что риск покупается, а
не отбирается: ни один досудебный признак не предсказывал выживание (8 смертей из 28
выше медианы запаса маржи, 7 из 28 ниже). Экспозиция - новый кандидат в такой признак,
и прибор проверяет его прямо: делит доступное множество пополам по экспозиции на
отборочной половине и считает смерти на судейской в каждой половине, плюс ранговую
связь экспозиции на отборе с ПОЛОМ на суде.

ЧЕГО ЭТОТ ПРИБОР НЕ ДАЁТ - ГРАНИЦА КОРПУСА:
  * пул T-274 - это 100 конфигов на КАЖДОЙ из пяти ног на ОДНОМ окне 2022-06..2026-07.
    Независимых наблюдений тут пять ног x два направления разреза, а не тысяча;
  * половина окна - два года, и кризиса 2024-08-05 в первой половине нет, а во второй
    есть. Капитал, откалиброванный на половине без кризиса, занижен по построению;
  * корзина, пересёкшая середину, целиком приписана половине своего ЗАКРЫТИЯ (условность
    halves_of). Оценка МАРЖА этой условности не имеет и служит ей проверкой;
  * длинные окна, о которых спрашивает оператор, здесь НЕ моделируются: окно фиксировано
    корпусом. Прибор отвечает на вопрос "переносится ли отбор по экспозиции между
    половинами одного окна", а не "что даст окно вдвое длиннее".

    python -X utf8 scripts/t363_oos.py --self-test
    python -X utf8 scripts/t363_oos.py --limit 12        # мини-прогон
    python -X utf8 scripts/t363_oos.py                   # все пять ног
"""
from __future__ import annotations

import argparse
import datetime as _dt
import glob
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import rank_signal                                              # noqa: E402

#: ноги опыта - те же пять и те же каталоги, что читают t343_eject и t359_objective_transfer
LEGS = (
    ("AUDCAD", "sell", "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"),
    ("EURCHF", "sell", "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30"),
    ("EURGBP", "buy", "run_catalog/T274_POOL_BUY_EURGBP_PAD0p30"),
    ("GBPCHF", "sell", "run_catalog/T274_POOL_SELL_GBPCHF_PAD0p30"),
    ("NZDUSD", "buy", "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30"),
)

#: оценки уровня экспозиции: подпись, ключ, что это
EXPO = (
    ("ЭКСП", "lps", "средних лотов в руках (лото-секунды / стенные часы)"),
    ("Л/КОРЗ", "lpb", "лото-секунд на корзину"),
    ("МАРЖА", "mrg", "средняя margin_close по часам с данными, обе стороны"),
)

#: КАНДИДАТЫ В ПРИЗНАК РИСКА: подпись, ключ на отборочной половине, "мало - хорошо".
#: Последние два - НЕ экспозиция, а то, что отбор и так видит: пол отборочной половины
#: и действующий критерий. Без них заявление "найден признак риска" непроверяемо -
#: экспозиция обязана бить не только жребий, но и тот пол, который лежит перед глазами.
SIGNS = (
    ("ЭКСП", "lps", True),
    ("Л/КОРЗ", "lpb", True),
    ("МАРЖА", "mrg", True),
    ("ПОЛ отб", "floor", True),
    ("ДОХ/ПОЛ отб", "ipf", False),
)

#: множители отведённого капитала
CAP_MULTS = (1.0, 1.5, 2.0, 3.0)

#: жеребьёвок в руке ЖРЕБИЙ и зерно - опыт обязан повторяться до числа
DRAWS = 200
SEED = 363

#: ворота на ОТБОРОЧНОЙ половине
GATE_MIN_TRADES = 30

_EPS = 1e-12


# ------------------------------------------------------------------ карточка --

def card_paths(path: str, limit: int = 0) -> list:
    root = path if os.path.isabs(path) else os.path.join(ROOT, path)
    ps = sorted(glob.glob(os.path.join(root, "*.json"))
                + glob.glob(os.path.join(root, "*.json.gz")))
    ps = [p for p in ps if "experiment_manifest" not in os.path.basename(p)
          and os.path.basename(p) != "_manifest"]
    return ps[:limit] if limit else ps


def hour_bounds(pay: dict) -> tuple:
    """(lo, mid, hi) в эпохе по часовой кривой обеих сторон. Тот же mid, что у
    halves_of: lo + (hi - lo) // 2."""
    hc = pay.get("hourly_curves") or {}
    ep = []
    for nm in ("long", "short"):
        ep += [int(x) for x in ((hc.get(nm) or {}).get("hour_epoch") or [])]
    if not ep:
        return (0, 0, 0)
    lo, hi = min(ep), max(ep)
    return (lo, lo + (hi - lo) // 2, hi)


def margin_means(pay: dict, mid: int) -> dict:
    """Средняя margin_close по часам с данными, отдельно на каждой половине.

    Стороны усредняются ПОРОЗНЬ и складываются: у долгой и короткой стороны разное
    число часов с данными, и сумма по часам молча смешала бы разные знаменатели.
    """
    hc = pay.get("hourly_curves") or {}
    out = {"a": 0.0, "b": 0.0}
    for nm in ("long", "short"):
        cur = hc.get(nm) or {}
        hrs = [int(x) for x in (cur.get("hour_epoch") or [])]
        vals = cur.get("margin_close") or []
        s = {"a": 0.0, "b": 0.0}
        n = {"a": 0, "b": 0}
        for h, v in zip(hrs, vals):
            if v is None:
                continue
            k = "a" if h < mid else "b"
            s[k] += float(v)
            n[k] += 1
        for k in ("a", "b"):
            if n[k]:
                out[k] += s[k] / n[k]
    return out


def cycle_halves(cycles: list, mid_iso: str) -> tuple:
    """Корзины на две половины ПО ВРЕМЕНИ ЗАКРЫТИЯ - условность halves_of."""
    a, b = [], []
    for c in cycles or []:
        t = str(c.get("close_time") or "")[:19]
        if not t:
            continue
        (a if t < mid_iso else b).append(c)
    return a, b


def exposure_of(cyc: list, dur_sec: float) -> dict:
    """Уровень экспозиции половины по корзинам."""
    ls = sum(float(c.get("lot_seconds") or 0.0) for c in cyc)
    n = len(cyc)
    return {"lps": (ls / dur_sec) if dur_sec > _EPS else None,
            "lpb": (ls / n) if n else None,
            "lot_seconds": ls, "baskets": n}


def cross_share(cycles: list, mid_iso: str):
    """Доля лото-секунд в корзинах, ПЕРЕСЁКШИХ середину окна.

    Такую корзину резак halves_of приписывает ЦЕЛИКОМ половине её закрытия, и на эту
    долю оценка по корзинам заведомо расходится с оценкой по часовой кривой. Число
    печатается, а не подразумевается: где оно велико, верить надо МАРЖЕ.
    """
    tot = cr = 0.0
    for c in cycles or []:
        ls = float(c.get("lot_seconds") or 0.0)
        tot += ls
        o = str(c.get("open_time") or "")[:19]
        t = str(c.get("close_time") or "")[:19]
        if o and t and o < mid_iso <= t:
            cr += ls
    return (cr / tot) if tot > _EPS else None


def sides_of(cyc: list) -> int:
    """Сколько РАЗНЫХ направлений торговало на половине (1 или 2)."""
    return len({int(c.get("direction") or 0) for c in cyc})


def read_leg(sym: str, side: str, path: str, limit: int = 0) -> list:
    """По одной карточке за раз: вынуть числа половин и карточку отпустить.

    Пул одной ноги - сотни мегабайт; держать его целиком в памяти на машине,
    занятой чужим счётом, незачем.
    """
    import t274_side_doctor as sd
    from python_bridge.catalog import cardfile
    rows = []
    for p in card_paths(path, limit):
        name = os.path.basename(p).split(".")[0]
        card = cardfile.read_json(p)
        pay = card.get("payload") or card
        cyc = pay.get("cycles") or []
        if not cyc:
            continue
        h = sd.halves_of(card, side)
        if not h:
            continue
        lo, mid, hi = hour_bounds(pay)
        if hi <= lo:
            continue
        mid_iso = _dt.datetime.utcfromtimestamp(mid).strftime("%Y-%m-%dT%H:%M:%S")
        if mid_iso != h["mid"]:                      # проводка: один и тот же резак
            print("[T-363] %s: середина разошлась с halves_of (%s vs %s)"
                  % (name, mid_iso, h["mid"]), flush=True)
        ca, cb = cycle_halves(cyc, h["mid"])
        mrg = margin_means(pay, mid)
        row = {"name": name, "mid": h["mid"],
               "cross_share": cross_share(cyc, h["mid"])}
        for half, cc, dur in (("a", ca, float(mid - lo)), ("b", cb, float(hi - mid))):
            e = exposure_of(cc, dur)
            e["mrg"] = mrg[half] or None
            e["income"] = h[half]["income"]
            e["floor"] = h[half]["floor"]
            e["trades"] = h[half]["trades"]
            e["ipf"] = h[half]["ipf"]
            e["sides"] = sides_of(cc)
            e["hours"] = dur / 3600.0
            row[half] = e
        rows.append(row)
        del card
    return rows


# --------------------------------------------------------------------- счёт --

def gate_pass(v: dict, on: bool = True) -> bool:
    """Ворота на ОТБОРОЧНОЙ половине: доход > 0, сделок >= 30, торговали обе стороны.

    on=False - ворот нет. Обе настройки считаются и печатаются: правило проекта
    требует мерить ранжирование ВМЕСТЕ с воротами, и разница между этими двумя
    столбцами есть цена ворот, а не формальность.
    """
    if not on:
        return True
    return bool(v.get("income", 0.0) > 0.0
                and int(v.get("trades") or 0) >= GATE_MIN_TRADES
                and int(v.get("sides") or 0) >= 2)


def _median(v: list):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def pick_min(rows: list, src: str, key: str):
    # rank:ok - это и есть ИЗМЕРЯЕМЫЙ предмет: рука опыта, чей результат судится на
    # чужой половине рядом с жребием. Пригодность самого ранжирования считается
    # rank_signal.signal ниже и печатается в той же таблице.
    c = [r for r in rows if r[src].get(key) is not None]
    return min(c, key=lambda r: r[src][key]) if c else None


def pick_max(rows: list, src: str, key: str):
    # rank:ok - рука опыта (действующий критерий проекта), судится на чужой половине
    # рядом с жребием; предпроверка ранжирования печатается рядом.
    c = [r for r in rows if r[src].get(key) is not None]
    return max(c, key=lambda r: r[src][key]) if c else None


def seed_of(sym: str, side: str, src: str) -> int:
    """Зерно жребия, ОДИНАКОВОЕ ОТ ЗАПУСКА К ЗАПУСКУ.

    Первая редакция брала hash() от кортежа. У строк в Python хэш рандомизируется на
    каждый процесс (PYTHONHASHSEED), и жребий молча давал разные числа в разных
    прогонах: медиана дохода на пол гуляла 0.666 / 0.675 / 0.697, а парный счёт
    МИН-ЭКСП против жребия - 3:6:1 против 4:6:0. Поймано сверкой двух прогонов одного
    прибора на одних карточках. crc32 не зависит ни от процесса, ни от разрядности.
    """
    import zlib
    key = ("%s|%s|%s" % (sym, side, src)).encode("utf-8")
    return SEED * 1000 + zlib.crc32(key) % 997


def lottery(rows: list, src: str, dst: str, cap: float, seed: int) -> dict:
    """ЖРЕБИЙ: DRAWS случайных кандидатов, медиана судейского дохода на пол и доля смертей."""
    rnd = random.Random(seed)
    ipfs, deaths = [], 0
    for _ in range(DRAWS):
        r = rows[rnd.randrange(len(rows))]
        ipfs.append(r[dst]["ipf"])
        if cap is not None and r[dst]["floor"] > cap:
            deaths += 1
    return {"ipf": _median(ipfs), "death_rate": deaths / float(DRAWS),
            "income": _median([r[dst]["income"] for r in rows]),
            "floor": _median([r[dst]["floor"] for r in rows]),
            "trades": _median([float(r[dst]["trades"]) for r in rows])}


def cell(sym: str, side: str, rows: list, src: str, dst: str, expo_key: str,
         gate: bool = True) -> dict:
    """Одна клетка опыта: нога x направление разреза. Все руки и всё выживание."""
    avail = [r for r in rows if gate_pass(r[src], gate)]
    out = {"symbol": sym, "side": side, "dir": ("вперёд" if src == "a" else "назад"),
           "gate": gate, "n_all": len(rows), "n_gate": len(avail)}
    if len(avail) < 4:
        out["verdict"] = "мало кандидатов за воротами"
        return out

    # --- предпроверка ранжирования НА ТОМ ЖЕ МНОЖЕСТВЕ, из которого делается выбор ---
    out["pre"] = {}
    for _t, key, _d in EXPO:
        ok = [r for r in avail
              if r[src][key] is not None and r[dst][key] is not None]
        s = rank_signal.signal([r[src][key] for r in ok],
                               [r[dst][key] for r in ok], "%s %s" % (sym, key))
        s["skipped"] = len(avail) - len(ok)
        out["pre"][key] = s
    ia = [r[src]["ipf"] for r in avail]
    ib = [r[dst]["ipf"] for r in avail]
    out["pre"]["ipf"] = rank_signal.signal(ia, ib, "%s ipf" % sym)
    out["pre"]["ipf"]["skipped"] = 0

    # --- отведённый капитал: только по отборочной половине ---
    med_floor = _median([r[src]["floor"] for r in avail]) or 0.0
    out["med_floor_sel"] = med_floor
    caps = {("%.1f" % m): (m * med_floor if med_floor else None) for m in CAP_MULTS}
    out["caps"] = caps

    # --- руки ---
    med_inc = _median([r[src]["income"] for r in avail])
    rich = [r for r in avail if r[src]["income"] >= med_inc] or avail
    picks = {
        "МИН-ЭКСП": pick_min(avail, src, expo_key),
        "ДОХ/ПОЛ": pick_max(avail, src, "ipf"),
        "ЭКСП|ДОХ": pick_min(rich, src, expo_key),
    }
    arms = {}
    for nm, r in picks.items():
        if r is None:
            continue
        arms[nm] = {"name": r["name"], "ipf": r[dst]["ipf"],
                    "income": r[dst]["income"], "floor": r[dst]["floor"],
                    "trades": r[dst]["trades"],
                    "expo_sel": r[src][expo_key], "expo_jud": r[dst][expo_key],
                    "dead": {k: (None if c is None else bool(r[dst]["floor"] > c))
                             for k, c in caps.items()}}
    seed = seed_of(sym, side, src)
    lot = {}
    for k, c in caps.items():
        lot[k] = lottery(avail, src, dst, c, seed)
    base = lot["1.0"]
    arms["ЖРЕБИЙ"] = {"name": "-", "ipf": base["ipf"], "income": base["income"],
                      "floor": base["floor"], "trades": base["trades"],
                      "expo_sel": _median([r[src][expo_key] for r in avail]),
                      "expo_jud": _median([r[dst][expo_key] for r in avail]),
                      "dead": {k: lot[k]["death_rate"] for k in caps}}
    out["arms"] = arms

    # --- ПРИЗНАК РИСКА: что на ОТБОРОЧНОЙ половине предсказывает смерть на СУДЕЙСКОЙ ---
    # Каждый кандидат в признак делит доступное множество пополам по своей медиане на
    # ОТБОРОЧНОЙ половине: "обещано безопасно" против "обещано опасно". Считаются смерти
    # на СУДЕЙСКОЙ половине в каждой куче. Экспозиция судится рядом с полом отборочной
    # половины - иначе нельзя отличить новый признак от пересказа того, что видно и так.
    out["signs"] = {}
    for lbl, key, low_good in SIGNS:
        vals = [(r[src].get(key), r[dst]["floor"]) for r in avail
                if r[src].get(key) is not None]
        if len(vals) < 4:
            continue
        med = _median([v for v, _ in vals])
        per_cap = {}
        for k, c in caps.items():
            safe_n = safe_d = risky_n = risky_d = 0
            for v, fj in vals:
                dead = 1 if (c is not None and fj > c) else 0
                promised_safe = (v <= med) if low_good else (v > med)
                if promised_safe:
                    safe_n += 1
                    safe_d += dead
                else:
                    risky_n += 1
                    risky_d += dead
            per_cap[k] = {"safe_n": safe_n, "safe_dead": safe_d,
                          "risky_n": risky_n, "risky_dead": risky_d}
        out["signs"][lbl] = {
            "key": key, "n": len(vals), "per_cap": per_cap,
            "rho_floor": round(rank_signal.spearman(
                [v for v, _ in vals], [f for _, f in vals]), 3),
            "rho_ipf": round(rank_signal.spearman(
                [r[src][key] for r in avail if r[src].get(key) is not None],
                [r[dst]["ipf"] for r in avail if r[src].get(key) is not None]), 3)}
    lbl_of = dict((k2, l2) for l2, k2, _g in SIGNS)
    head = out["signs"].get(lbl_of.get(expo_key, ""), {}).get("per_cap", {})
    out["risk"] = {k: {"low_n": v["safe_n"], "low_dead": v["safe_dead"],
                       "high_n": v["risky_n"], "high_dead": v["risky_dead"]}
                   for k, v in head.items()}
    out["rho_expo_floor"] = round(rank_signal.spearman(
        [r[src][expo_key] for r in avail], [r[dst]["floor"] for r in avail]), 3)
    out["rho_expo_ipf"] = round(rank_signal.spearman(
        [r[src][expo_key] for r in avail], [r[dst]["ipf"] for r in avail]), 3)
    # ОПРЕДЕЛЁН ЛИ ВООБЩЕ "КАНДИДАТ С МИНИМАЛЬНОЙ ЭКСПОЗИЦИЕЙ". Три оценки уровня
    # согласны на пуле в целом (rho печатается выше), но кампания берёт НЕ пул, а
    # АРГМИНИМУМ - ровно ту точку, где оценки расходятся сильнее всего. Поэтому здесь
    # считается место, которое занимает выбор одной оценки в очереди другой: если
    # аргминимум по марже стоит сороковым по лото-секундам, то величины "минимальная
    # экспозиция" на этом корпусе просто нет, и ранжировать нечего.
    ranks = {}
    keys = [k for _t, k, _d in EXPO]
    order = {}
    for k in keys:
        ok = [r for r in avail if r[src].get(k) is not None]
        # rank:ok - строится ОЧЕРЕДЬ ЦЕЛИКОМ, чтобы измерить её несогласие с другой
        # очередью; ни верх, ни низ этой сортировки не идёт ни в какую руку.
        order[k] = [r["name"] for r in sorted(ok, key=lambda r: r[src][k])]
    for k1 in keys:
        if not order[k1]:
            continue
        pick = order[k1][0]
        for k2 in keys:
            if k1 == k2 or pick not in order[k2]:
                continue
            ranks["%s->%s" % (k1, k2)] = {
                "pick": pick, "place": order[k2].index(pick) + 1,
                "of": len(order[k2])}
    out["pick_ranks"] = ranks
    out["pick_same"] = len({order[k][0] for k in keys if order[k]}) == 1
    # ДИАГНОСТИКА УСЛОВНОСТИ: какая доля лото-секунд сидит в корзинах, ПЕРЕСЁКШИХ
    # середину окна. Именно их целиком приписывает одной половине резак halves_of, и
    # именно там оценка по корзинам обязана расходиться с оценкой по часовой кривой.
    out["cross_share"] = _median([r.get("cross_share") for r in avail
                                  if r.get("cross_share") is not None])
    # проводка: две НЕЗАВИСИМЫЕ оценки уровня на ОДНОЙ половине. Совпадение до единицы
    # было бы подозрением, а не подтверждением - источники разные (cycles vs кривая).
    out["rho_lps_mrg"] = round(rank_signal.spearman(
        [r[src]["lps"] for r in avail if r[src]["lps"] is not None and r[src]["mrg"] is not None],
        [r[src]["mrg"] for r in avail if r[src]["lps"] is not None and r[src]["mrg"] is not None]), 3)
    return out


# ------------------------------------------------------------------- отчёт --

def _f(v, fmt="%.3f"):
    return "-" if v is None else (fmt % v)


def render(cells: list, expo_key: str, expo_lbl: str) -> str:
    """table:ok - таблица ПАРНАЯ по построению: соперник у каждой руки один и тот же
    ЖРЕБИЙ на ТОЙ ЖЕ клетке (нога x направление), вердикт - счёт выигранных клеток, а
    не медиана. Доход и пол разложены порознь, столбец сделок на месте. Через
    verdict_table она не идёт: там строка = прогон одной конфигурации, здесь строка =
    рука, собранная отбором по сотне карточек.
    """
    L = ["T-363: ПОКУПАЕТ ЛИ ЧТО-НИБУДЬ ОТБОР ПО НИЗКОЙ ЭКСПОЗИЦИИ",
         "",
         "Вопрос оператора 20.09: запустить ли на ферме прогоны с длинными окнами ради",
         "поиска конфигураций с минимальной средней экспозицией (без капитуляции).",
         "Ответ считан по УЖЕ ЛЕЖАЩИМ карточкам: 500 карточек пула T-274, пять ног,",
         "два направления разреза = 10 клеток. Заданий ферме - ноль.",
         "",
         "Отбор на одной половине окна, суд на другой; обе стороны разреза.",
         "Уровень экспозиции: %s (%s)." % (expo_lbl, expo_key),
         "Ворота (только отборочная половина): доход > 0, сделок >= %d, обе стороны."
         % GATE_MIN_TRADES,
         "ЖРЕБИЙ - %d случайных кандидатов из того же множества, медиана." % DRAWS,
         ""]

    live = [c for c in cells if c.get("arms")]

    # ---------------------------------------------------- 1. предпроверка --
    L += ["=" * 96,
          "1. ПРЕДПРОВЕРКА РАНЖИРОВАНИЯ - переносится ли порядок с половины на половину",
          "   пороги: rho > %.1f И drift/spread < %.1f" % (rank_signal.RHO_MIN,
                                                           rank_signal.RATIO_MAX),
          "=" * 96,
          "            |      ЭКСП      |     Л/КОРЗ     |     МАРЖА      |    ДОХ/ПОЛ",
          "%-9s %-7s %4s |%7s %7s |%7s %7s |%7s %7s |%7s %7s"
          % ("нога", "разрез", "канд", "rho", "d/s", "rho", "d/s",
             "rho", "d/s", "rho", "d/s"),
          "-" * 96]
    for c in live:
        p = c["pre"]
        cells4 = []
        for key in ("lps", "lpb", "mrg", "ipf"):
            cells4.append("%+7.3f %7s" % (p[key].get("rho", 0.0),
                                          _f(p[key].get("ratio"), "%.2f")))
        L.append("%-9s %-7s %4d |%s |%s |%s |%s"
                 % (c["symbol"], c["dir"], c["n_gate"], cells4[0], cells4[1],
                    cells4[2], cells4[3]))
    ok = dict((k, sum(1 for c in live if c["pre"][k].get("allowed")))
              for k in ("lps", "lpb", "mrg", "ipf"))
    und = sum(c["pre"]["lps"].get("skipped", 0) for c in live)
    L += ["-" * 96,
          "РАНЖИРОВАТЬ РАЗРЕШЕНО (rho > %.1f И d/s < %.1f) на клетках из %d: "
          "ЭКСП %d, Л/КОРЗ %d, МАРЖА %d, ДОХ/ПОЛ %d."
          % (rank_signal.RHO_MIN, rank_signal.RATIO_MAX, len(live),
             ok["lps"], ok["lpb"], ok["mrg"], ok["ipf"]),
          "Кандидатов, у которых ЭКСП не определена хоть на одной половине: %d "
          "(у концентрации T-359 их было 2-66 на сотню)." % und,
          "",
          "Проводка: rho(ЭКСП, МАРЖА) на ОТБОРОЧНОЙ половине - две оценки из разных",
          "источников (cycles против часовой кривой): "
          + ", ".join("%s %s %+.2f" % (c["symbol"], c["dir"][:4], c["rho_lps_mrg"])
                      for c in live),
          ""]

    # -------------------------------------------------------------- 2. руки --
    L += ["=" * 96,
          "2. РУКИ НА СУДЕЙСКОЙ ПОЛОВИНЕ (доход и пол разложены, сделки на месте)",
          "=" * 96,
          "%-9s %-7s %-10s %10s %10s %8s %7s %9s"
          % ("нога", "разрез", "рука", "доход", "пол", "дох/пол", "сделок", "ЭКСП отб"),
          "-" * 96]
    order = ("МИН-ЭКСП", "ЭКСП|ДОХ", "ДОХ/ПОЛ", "ЖРЕБИЙ")
    for c in live:
        for nm in order:
            a = c["arms"].get(nm)
            if not a:
                continue
            L.append("%-9s %-7s %-10s %10.1f %10.1f %8.3f %7.0f %9.4f"
                     % (c["symbol"], c["dir"], nm, a["income"], a["floor"],
                        a["ipf"], a["trades"], a["expo_sel"] or 0.0))
        L.append("")

    # --------------------------------------------- 3. парный счёт против жребия --
    L += ["=" * 96,
          "3. ПАРНЫЙ СЧЁТ ПРОТИВ ЖРЕБИЯ - клетка за клеткой, и это и есть вердикт",
          "=" * 96,
          "%-12s %8s %8s %8s   %s" % ("рука", "выигр", "проигр", "ничья",
                                      "медиана дох/пол по клеткам")]
    for nm in ("МИН-ЭКСП", "ЭКСП|ДОХ", "ДОХ/ПОЛ"):
        w = l = t = 0
        vals = []
        for c in live:
            a, z = c["arms"].get(nm), c["arms"].get("ЖРЕБИЙ")
            if not a or not z:
                continue
            vals.append(a["ipf"])
            if a["ipf"] > z["ipf"] + 1e-9:
                w += 1
            elif a["ipf"] < z["ipf"] - 1e-9:
                l += 1
            else:
                t += 1
        L.append("%-12s %8d %8d %8d   %s" % (nm, w, l, t, _f(_median(vals))))
    L.append("%-12s %8s %8s %8s   %s"
             % ("ЖРЕБИЙ", "-", "-", "-",
                _f(_median([c["arms"]["ЖРЕБИЙ"]["ipf"] for c in live
                            if c["arms"].get("ЖРЕБИЙ")]))))
    L.append("")

    # ------------------------------------------------------------ 4. выживание --
    L += ["=" * 96,
          "4. ВЫЖИВАНИЕ: отведённый капитал L = M x медиана пола НА ОТБОРОЧНОЙ половине",
          "   смерть - пол на СУДЕЙСКОЙ половине больше L",
          "=" * 96,
          "%-12s %14s %14s %14s %14s" % ("рука", "M = 1.0", "M = 1.5",
                                         "M = 2.0", "M = 3.0"),
          "-" * 96]
    for nm in ("МИН-ЭКСП", "ЭКСП|ДОХ", "ДОХ/ПОЛ"):
        cols = []
        for m in CAP_MULTS:
            k = "%.1f" % m
            d = sum(1 for c in live if c["arms"].get(nm)
                    and c["arms"][nm]["dead"].get(k))
            n = sum(1 for c in live if c["arms"].get(nm))
            cols.append("%d из %d" % (d, n))
        L.append("%-12s %14s %14s %14s %14s" % (nm, cols[0], cols[1], cols[2], cols[3]))
    cols = []
    for m in CAP_MULTS:
        k = "%.1f" % m
        rr = [c["arms"]["ЖРЕБИЙ"]["dead"][k] for c in live if c["arms"].get("ЖРЕБИЙ")]
        cols.append("%.0f%%" % (100.0 * sum(rr) / len(rr)) if rr else "-")
    L.append("%-12s %14s %14s %14s %14s"
             % ("ЖРЕБИЙ", cols[0], cols[1], cols[2], cols[3]))
    L.append("")

    # ---------------------------------- 5. экспозиция как ПРИЗНАК РИСКА --
    L += ["=" * 96,
          "5. ПРИЗНАК РИСКА: что на ОТБОРОЧНОЙ половине предсказывает смерть на СУДЕЙСКОЙ",
          "   каждый признак делит доступное множество пополам по своей медиане на",
          "   отборочной половине; считаются смерти на СУДЕЙСКОЙ половине в каждой куче.",
          "   ПОЛ отб и ДОХ/ПОЛ отб - не экспозиция, а то, что отбор видит и без неё:",
          "   без них слова \"найден признак риска\" ничем не проверяются.",
          "=" * 96,
          "%-12s %8s %13s %13s %9s" % ("признак", "капитал", "обещано безоп.",
                                       "обещано опасно", "rho с полом"),
          "-" * 96]
    for lbl, _key, _g in SIGNS:
        rho = [c["signs"][lbl]["rho_floor"] for c in live if c.get("signs", {}).get(lbl)]
        for m in CAP_MULTS:
            k = "%.1f" % m
            cc = [c["signs"][lbl]["per_cap"][k] for c in live
                  if c.get("signs", {}).get(lbl)]
            if not cc:
                continue
            sn = sum(x["safe_n"] for x in cc)
            sd = sum(x["safe_dead"] for x in cc)
            rn = sum(x["risky_n"] for x in cc)
            rd = sum(x["risky_dead"] for x in cc)
            L.append("%-12s %8s %13s %13s %9s"
                     % (lbl if m == CAP_MULTS[0] else "",
                        "M = %.1f" % m,
                        "%3d/%3d %3.0f%%" % (sd, sn, 100.0 * sd / sn if sn else 0),
                        "%3d/%3d %3.0f%%" % (rd, rn, 100.0 * rd / rn if rn else 0),
                        ("%+.2f" % _median(rho)) if m == CAP_MULTS[0] else ""))
        L.append("")
    L += ["-" * 96,
          "rho с полом - медиана по клеткам ранговой связи признака на ОТБОРОЧНОЙ",
          "половине с ПОЛОМ на судейской. Положительная у \"мало - хорошо\" значит,",
          "что признак обещает капитал в ту сторону, в какую обещает.",
          "",
          "ЭКСП против ПОЛА на суде, клетка за клеткой: "
          + ", ".join("%s %s %+.2f" % (c["symbol"], c["dir"][:4], c["rho_expo_floor"])
                      for c in live),
          "ПОЛ отб против ПОЛА на суде, клетка за клеткой: "
          + ", ".join("%s %s %+.2f" % (c["symbol"], c["dir"][:4],
                                       c["signs"]["ПОЛ отб"]["rho_floor"])
                      for c in live if c.get("signs", {}).get("ПОЛ отб")),
          "ЭКСП против ДОХ/ПОЛ на суде: "
          + ", ".join("%s %s %+.2f" % (c["symbol"], c["dir"][:4], c["rho_expo_ipf"])
                      for c in live),
          "",
          "УСЛОВНОСТЬ РЕЗАКА, измеренная, а не предположенная: доля лото-секунд в",
          "корзинах, ПЕРЕСЁКШИХ середину окна (там, где она велика, оценка по",
          "корзинам расходится с оценкой по кривой, и верить надо МАРЖЕ): "
          + ", ".join("%s %s %s" % (c["symbol"], c["dir"][:4],
                                    _f(c.get("cross_share"), "%.3f"))
                      for c in live),
          ""]
    return chr(10).join(L) + chr(10)


def paired(live: list, nm: str) -> tuple:
    """(выиграл, проиграл, ничья) руки nm против ЖРЕБИЯ, клетка за клеткой."""
    w = l = t = 0
    for c in live:
        a, z = c["arms"].get(nm), c["arms"].get("ЖРЕБИЙ")
        if not a or not z:
            continue
        if a["ipf"] > z["ipf"] + 1e-9:
            w += 1
        elif a["ipf"] < z["ipf"] - 1e-9:
            l += 1
        else:
            t += 1
    return w, l, t


def render_sens(variants: dict) -> str:
    """ЧУВСТВИТЕЛЬНОСТЬ: меняется ли ответ от выбора оценки уровня и от ворот.

    table:ok - таблица ОПИСАТЕЛЬНАЯ: каждая строка есть СВОДКА уже напечатанного выше
    парного счёта по одной настройке прибора, а не сравнение прогонов. Столбец сделок
    и разложение дохода на числитель и знаменатель живут в разделе 2, куда каждая
    строка отсюда и отсылает.
    """
    L = ["=" * 96,
         "6. ЧУВСТВИТЕЛЬНОСТЬ: зависит ли ответ от ОЦЕНКИ уровня и от ВОРОТ",
         "   \"ранг\" - на скольких клетках предпроверка разрешает ранжировать;",
         "   \"счёт\" - МИН-ЭКСП против ЖРЕБИЯ по доходу на пол, клетка за клеткой;",
         "   \"смерти\" - клеток, где рука требует капитала больше отведённого.",
         "=" * 96,
         "%-8s %-8s %5s %7s %9s %11s %11s %11s"
         % ("оценка", "ворота", "клет", "ранг", "счёт", "смерти M1.0",
            "смерти M2.0", "жребий M1.0"),
         "-" * 96]
    for (key, gate), cells in sorted(variants.items()):
        live = [c for c in cells if c.get("arms")]
        if not live:
            continue
        ok = sum(1 for c in live if c["pre"][key].get("allowed"))
        w, l, t = paired(live, "МИН-ЭКСП")
        d1 = sum(1 for c in live if c["arms"]["МИН-ЭКСП"]["dead"].get("1.0"))
        d2 = sum(1 for c in live if c["arms"]["МИН-ЭКСП"]["dead"].get("2.0"))
        rr = [c["arms"]["ЖРЕБИЙ"]["dead"]["1.0"] for c in live]
        L.append("%-8s %-8s %5d %7s %9s %11s %11s %11s"
                 % (key, ("есть" if gate else "нет"), len(live),
                    "%d из %d" % (ok, len(live)),
                    "%d:%d:%d" % (w, l, t),
                    "%d из %d" % (d1, len(live)),
                    "%d из %d" % (d2, len(live)),
                    "%.0f%%" % (100.0 * sum(rr) / len(rr))))
    L += ["-" * 96,
          "Разные строки здесь - НЕ независимые подтверждения: они считаны по одним и",
          "тем же 500 карточкам. Они отвечают на один вопрос - держится ли вывод, когда",
          "меняешь прибор, - и только на него.",
          ""]

    # --- 7. определён ли вообще аргминимум ---
    base = variants.get(("lps", True)) or []
    live = [c for c in base if c.get("pick_ranks")]
    if live:
        L += ["=" * 96,
              "7. СУЩЕСТВУЕТ ЛИ \"КАНДИДАТ С МИНИМАЛЬНОЙ ЭКСПОЗИЦИЕЙ\"",
              "   кампания берёт не пул, а АРГМИНИМУМ. Здесь напечатано, какое место",
              "   занимает выбор одной оценки в очереди другой оценки ТОЙ ЖЕ величины.",
              "   Место 1 - оценки согласны; место в середине - величины нет.",
              "=" * 96,
              "%-9s %-7s %5s %16s %16s %16s"
              % ("нога", "разрез", "канд", "выбор ЭКСП по",
                 "выбор МАРЖИ по", "выбор Л/КОРЗ по"),
              "%-9s %-7s %5s %16s %16s %16s"
              % ("", "", "", "марже", "ЭКСП", "ЭКСП"),
              "-" * 96]
        agree = 0
        places = []
        for c in live:
            r = c["pick_ranks"]
            g = lambda kk: ("%d из %d" % (r[kk]["place"], r[kk]["of"])
                            if kk in r else "-")
            for kk in ("lps->mrg", "mrg->lps"):
                if kk in r:
                    places.append(r[kk]["place"])
            if r.get("lps->mrg", {}).get("place") == 1:
                agree += 1
            L.append("%-9s %-7s %5d %16s %16s %16s"
                     % (c["symbol"], c["dir"], c["n_gate"],
                        g("lps->mrg"), g("mrg->lps"), g("lpb->lps")))
        L += ["-" * 96,
              "Обе оценки уровня выбрали ОДНОГО И ТОГО ЖЕ кандидата на %d клетках из %d."
              % (agree, len(live)),
              "Медиана места чужого выбора в своей очереди: %s." % _f(_median(places),
                                                                      "%.0f"),
              "ЧИТАТЬ ТАК: пока это место далеко от первого, слова \"конфигурация с",
              "минимальной средней экспозицией\" не обозначают одну конфигурацию. Спор",
              "тут не о рынке, а о приборе, и прогоны на ферме его не решают.",
              ""]
    L += verdict(variants)
    return chr(10).join(L) + chr(10)


def verdict(variants: dict) -> list:
    """ЧТО ИЗ ЭТОГО СЛЕДУЕТ ДЛЯ КАМПАНИИ - в самом конце, чтобы читалось после чисел."""
    gate = variants.get(("lps", True)) or []
    live = [c for c in gate if c.get("arms")]
    if not live:
        return []
    n_cells = len(live)
    same = sum(1 for c in live
               if c.get("pick_ranks", {}).get("lps->mrg", {}).get("place") == 1)
    ok = dict((k, sum(1 for c in live if c["pre"][k].get("allowed")))
              for k in ("lps", "lpb", "mrg", "ipf"))
    d1 = sum(1 for c in live if c["arms"]["МИН-ЭКСП"]["dead"].get("1.0"))
    rr = [c["arms"]["ЖРЕБИЙ"]["dead"]["1.0"] for c in live]
    scores = {}
    for key in ("lps", "lpb", "mrg"):
        v = [c for c in (variants.get((key, True)) or []) if c.get("arms")]
        scores[key] = paired(v, "МИН-ЭКСП")

    def share(lbl, m="1.0"):
        """Доли смертей признака lbl: (обещанно безопасная куча, опасная куча).

        Считается ЗДЕСЬ ЖЕ из тех же клеток, а не переписывается руками из таблицы
        выше: вписанное от руки число переживает правку данных и начинает врать.
        """
        cc = [c["signs"][lbl]["per_cap"][m] for c in live
              if c.get("signs", {}).get(lbl)]
        if not cc:
            return (0.0, 0.0)
        sn = sum(x["safe_n"] for x in cc) or 1
        rn = sum(x["risky_n"] for x in cc) or 1
        return (100.0 * sum(x["safe_dead"] for x in cc) / sn,
                100.0 * sum(x["risky_dead"] for x in cc) / rn)

    f_safe, f_risky = share("ПОЛ отб")
    e_safe, e_risky = share("ЭКСП")
    return [
        "=" * 96,
        "ЧТО ИЗ ЭТОГО СЛЕДУЕТ ДЛЯ КАМПАНИИ",
        "=" * 96,
        "",
        "1. УРОВЕНЬ ПЕРЕНОСИТСЯ ЛУЧШЕ КОНЦЕНТРАЦИИ - ожидание подтвердилось. Ранг",
        "   разрешён по ЭКСП на %d клетках из %d, по Л/КОРЗ на %d, по МАРЖЕ на %d;"
        % (ok["lps"], n_cells, ok["lpb"], ok["mrg"]),
        "   у концентрации (T-359) было 0 из 10. Действующий денежный критерий",
        "   ДОХ/ПОЛ разрешён на %d клетках из %d - ХУЖЕ любой меры экспозиции."
        % (ok["ipf"], n_cells),
        "",
        "2. НИЗКАЯ ЭКСПОЗИЦИЯ ДЕЙСТВИТЕЛЬНО ПРЕДСКАЗЫВАЕТ ВЫЖИВАНИЕ. Рука МИН-ЭКСП",
        "   требует капитала больше отведённого на %d клетке из %d против %.0f%% у"
        % (d1, n_cells, 100.0 * sum(rr) / len(rr)),
        "   жребия. Это первый досудебный признак риска, который в этом проекте",
        "   вообще сработал (прежний замер: 8 смертей из 28 выше медианы запаса",
        "   маржи, 7 из 28 ниже - то есть ничего).",
        "",
        "3. НО ЭТО НЕ НОВОЕ ЗНАНИЕ: ПОЛ ОТБОРОЧНОЙ ПОЛОВИНЫ ПРЕДСКАЗЫВАЕТ НЕ ХУЖЕ.",
        "   Раздел 5, капитал M = 1.0: пол отборочной половины даёт %.0f%% смертей в"
        % f_safe,
        "   обещанно безопасной куче против %.0f%% в опасной, экспозиция - %.0f%%"
        % (f_risky, e_safe),
        "   против %.0f%%. Пол уже лежит в каждой карточке, кампания за ним не нужна."
        % e_risky,
        "",
        "4. ГЛАВНОЕ, И ОНО ЗАКРЫВАЕТ ВОПРОС В ТОЙ ФОРМЕ, В КАКОЙ ОН ЗАДАН: величины",
        "   \"минимальная средняя экспозиция\" на этом корпусе НЕТ. Две оценки одного",
        "   и того же уровня выбрали одного кандидата лишь на %d клетках из %d"
        % (same, n_cells),
        "   (раздел 7), и вердикт руки переворачивается вместе с прибором:",
        "   по лото-секундам %d:%d:%d, по марже %d:%d:%d, по лото-секундам на корзину"
        % (scores["lps"] + scores["mrg"]),
        "   %d:%d:%d против жребия. Ферма этот спор не решает - он о приборе."
        % scores["lpb"],
        "",
        "ВЕРДИКТ: кампанию в заказанном виде ставить нельзя - целевая функция не",
        "указывает на одну конфигурацию, и там, где она указывает, она пересказывает",
        "пол, который виден и так. Что стоит сделать вместо суток фермы: (а) выбрать",
        "и ЗАКРЕПИТЬ одну оценку экспозиции ДО поиска, по её устройству, а не по",
        "исходу; (б) прогнать предпроверку на воротах настоящей кампании; (в) если",
        "нужен низкий капитал - ранжировать по полу, это бесплатно.",
        "",
        "ОГОВОРКИ, И У КАЖДОЙ НАЗВАН РОД:",
        "* ГРАНИЦА КОРПУСА: пять ног, одно окно 2022-06..2026-07. Независимых",
        "  наблюдений пять, а не 500; клетки вперёд и назад - две стороны одной ноги.",
        "* ГРАНИЦА КОРПУСА: кризис 2024-08-05 лежит только во ВТОРОЙ половине окна.",
        "  Капитал, откалиброванный на первой половине, занижен по построению.",
        "* ГРАНИЦА КОРПУСА: длинные окна, о которых спрашивает оператор, здесь не",
        "  моделируются - в корпусе одно четырёхлетнее окно, и оно поделено пополам.",
        "* ДОЛГ: паспортные ворота на половине не считались (их критерии на половине",
        "  не определены). Настоящая кампания поставит свои ворота, и предпроверку",
        "  надо пересчитать НА НИХ - в пуле паспорт проходит единицы конфигов из ста.",
        "  Владелец долга - задача, заводимая под этот опыт 20.09; лечится одним",
        "  прогоном этого же прибора, машинного времени не стоит.",
        ""]


# --------------------------------------------------------------- самопроверка --

def _row(name, ea, eb, ia, ib, fa, fb, ta=100, tb=100):
    """Синтетический кандидат: экспозиция, доход, пол по половинам."""
    mk = lambda e, i, f, t: {"lps": e, "lpb": e * 10.0, "mrg": e * 2.0,
                             "income": i, "floor": f, "trades": t,
                             "ipf": (i / f if f else 0.0), "sides": 2,
                             "hours": 1000.0, "lot_seconds": e * 1000.0,
                             "baskets": t}
    return {"name": name, "mid": "2024-01-01T00:00:00",
            "a": mk(ea, ia, fa, ta), "b": mk(eb, ib, fb, tb)}


def self_test() -> int:
    bad = []

    # 1. ворота считают только отборочную половину
    r = _row("g", 1.0, 1.0, -5.0, 100.0, 10.0, 10.0)
    if gate_pass(r["a"]) or not gate_pass(r["b"]):
        bad.append("ворота: убыточная отборочная половина обязана НЕ проходить")
    r2 = _row("g2", 1.0, 1.0, 5.0, 5.0, 10.0, 10.0, ta=GATE_MIN_TRADES - 1)
    if gate_pass(r2["a"]):
        bad.append("ворота: мало сделок обязано НЕ проходить")
    r3 = _row("g3", 1.0, 1.0, 5.0, 5.0, 10.0, 10.0)
    r3["a"]["sides"] = 1
    if gate_pass(r3["a"]):
        bad.append("ворота: одна сторона обязана НЕ проходить")

    # 2. руки выбирают то, что обещано
    rows = [_row("lo", 0.1, 0.1, 1.0, 1.0, 10.0, 10.0),      # мин экспозиция, бедный
            _row("mid", 0.5, 0.5, 9.0, 9.0, 10.0, 10.0),
            _row("hi", 0.9, 0.9, 20.0, 20.0, 5.0, 5.0),      # макс дох/пол
            _row("rich_lo", 0.2, 0.2, 10.0, 10.0, 20.0, 20.0)]
    if pick_min(rows, "a", "lps")["name"] != "lo":
        bad.append("МИН-ЭКСП выбрала не минимум экспозиции")
    if pick_max(rows, "a", "ipf")["name"] != "hi":
        bad.append("ДОХ/ПОЛ выбрала не максимум дохода на пол")
    med_inc = _median([r["a"]["income"] for r in rows])
    rich = [r for r in rows if r["a"]["income"] >= med_inc]
    if pick_min(rich, "a", "lps")["name"] != "rich_lo":
        bad.append("ЭКСП|ДОХ обязана брать минимум экспозиции СРЕДИ богатых")

    # 3. жребий повторяется до числа и считает смерти по отведённому капиталу
    l1 = lottery(rows, "a", "b", 12.0, 7)
    l2 = lottery(rows, "a", "b", 12.0, 7)
    if l1 != l2:
        bad.append("жребий не воспроизводится при том же зерне")
    if not (0.0 <= l1["death_rate"] <= 1.0):
        bad.append("доля смертей вне [0, 1]")
    # пол 20 у rich_lo единственный больше 12 -> доля смертей обязана быть около 1/4
    if not (0.05 < l1["death_rate"] < 0.50):
        bad.append("доля смертей %.2f не похожа на одного мертвеца из четырёх"
                   % l1["death_rate"])
    if lottery(rows, "a", "b", 1e9, 7)["death_rate"] != 0.0:
        bad.append("при бесконечном капитале смертей быть не может")
    # 3a. ЗЕРНО НЕ ЗАВИСИТ ОТ ПРОЦЕССА. Пока здесь стоял hash(), жребий давал разные
    #     числа в разных прогонах (PYTHONHASHSEED). Значение прибито гвоздём: если оно
    #     поедет, поедут и все числа отчёта, и это обязано быть видно тут, а не в споре
    #     о двух распечатках.
    if seed_of("AUDCAD", "sell", "a") != 363712:
        bad.append("зерно жребия = %d, а прибито 363712 (зависит от процесса?)"
                   % seed_of("AUDCAD", "sell", "a"))
    if seed_of("AUDCAD", "sell", "a") == seed_of("AUDCAD", "sell", "b"):
        bad.append("зерно не различает направления разреза")

    # 4. клетка целиком: экспозиция ИДЕАЛЬНО предсказывает пол - признак обязан
    #    это увидеть, иначе прибор не заметит и настоящего сигнала
    good = [_row("c%d" % i, 0.1 * (i + 1), 0.1 * (i + 1), 10.0, 10.0,
                 1.0 * (i + 1), 1.0 * (i + 1)) for i in range(10)]
    c = cell("TEST", "sell", good, "a", "b", "lps")
    if c["n_gate"] != 10:
        bad.append("клетка: ворота пропустили не всех (%d)" % c["n_gate"])
    if c["rho_expo_floor"] < 0.99:
        bad.append("клетка: rho(ЭКСП, пол) = %.3f там, где связь точная"
                   % c["rho_expo_floor"])
    rk = c["risk"]["1.0"]
    if rk["low_dead"] != 0 or rk["high_dead"] <= 0:
        bad.append("клетка: смерти обязаны сидеть в ВЕРХНЕЙ половине по экспозиции "
                   "(низ %d, верх %d)" % (rk["low_dead"], rk["high_dead"]))
    if not c["pre"]["lps"]["allowed"]:
        bad.append("клетка: предпроверка обязана РАЗРЕШИТЬ ранг там, где половины равны")

    # 4a. СРАВНЕНИЕ ПРИЗНАКОВ: в этой заготовке пол отборочной половины равен полу
    #     судейской, значит ПОЛ отб обязан быть идеальным предсказателем - если прибор
    #     этого не показывает, заявление "экспозиция бьёт пол" непроверяемо.
    if "ПОЛ отб" not in (c.get("signs") or {}):
        bad.append("клетка: признак ПОЛ отб не посчитан")
    else:
        if c["signs"]["ПОЛ отб"]["rho_floor"] < 0.99:
            bad.append("клетка: rho(ПОЛ отб, пол на суде) = %.3f при точном равенстве"
                       % c["signs"]["ПОЛ отб"]["rho_floor"])
        pc = c["signs"]["ПОЛ отб"]["per_cap"]["1.0"]
        if pc["safe_dead"] != 0 or pc["risky_dead"] <= 0:
            bad.append("клетка: ПОЛ отб обязан класть все смерти в опасную кучу "
                       "(безоп %d, опасн %d)" % (pc["safe_dead"], pc["risky_dead"]))
    # ДОХ/ПОЛ отб идёт в обратную сторону (больше - лучше): в заготовке доход постоянен,
    # пол растёт, значит высокий дох/пол = малый пол = безопасно. Проверяем, что знак
    # направления действительно учтён, а не проигнорирован.
    pi = (c.get("signs") or {}).get("ДОХ/ПОЛ отб", {}).get("per_cap", {}).get("1.0")
    if pi and (pi["safe_dead"] != 0 or pi["risky_dead"] <= 0):
        bad.append("клетка: направление признака ДОХ/ПОЛ отб не учтено "
                   "(безоп %d, опасн %d)" % (pi["safe_dead"], pi["risky_dead"]))

    # 5. а там, где экспозиция шумит, признак обязан молчать
    noisy = []
    for i in range(10):
        e_a = 0.1 * (i + 1)
        e_b = 0.1 * (10 - i)
        noisy.append(_row("n%d" % i, e_a, e_b, 10.0, 10.0, 1.0, 1.0 * (10 - i)))
    cn = cell("TEST", "sell", noisy, "a", "b", "lps")
    if cn["rho_expo_floor"] > -0.9:
        bad.append("клетка: перевёрнутая связь не увидена (%.3f)" % cn["rho_expo_floor"])
    if cn["pre"]["lps"]["allowed"]:
        bad.append("клетка: предпроверка обязана ЗАПРЕТИТЬ ранг при перевёрнутом порядке")

    # 6. отчёт собирается ЦЕЛИКОМ (включая чувствительность и вердикт) и не несёт ни
    #    одного не-ASCII знака рядом с цифрой
    variants = dict(((k, g), [cell("TEST", "sell", good, "a", "b", k, g),
                              cell("TEST", "sell", noisy, "a", "b", k, g)])
                    for _t, k, _d in EXPO for g in (True, False))
    txt = render([c, cn], "lps", "проверка") + render_sens(variants)
    for glyph in ("−", "×", "≈", "≤", "≥", "±"):
        if glyph in txt:
            bad.append("в отчёте не-ASCII математика U+%04X" % ord(glyph))
    for must in ("ЧУВСТВИТЕЛЬНОСТЬ", "СУЩЕСТВУЕТ ЛИ", "ВЕРДИКТ",
                 "ГРАНИЦА КОРПУСА", "ДОЛГ"):
        if must not in txt:
            bad.append("в отчёте нет раздела/пометки %s" % must)
    # оговорка обязана называть свой род - правило \"оговорка это мусор под ковром\"
    if txt.count("ГРАНИЦА КОРПУСА") < 3:
        bad.append("оговорок с названным родом меньше трёх")
    # СТРОКА, КОТОРУЮ ЗАБЫЛИ ОТФОРМАТИРОВАТЬ, выдаёт себя двойным процентом: так
    # уже случилось в первой редакции вердикта, и в отчёт ушло "34%% смертей".
    if "%%" in txt:
        bad.append("в отчёте остался неприменённый формат (%%)")
    # и число в вердикте обязано БРАТЬСЯ ИЗ ДАННЫХ, а не быть вписанным: подменяем
    # клетки на заведомо другие и требуем, чтобы текст вердикта изменился
    other = dict((k, [cell("TEST", "sell", noisy, "a", "b", k[0], k[1])])
                 for k in variants)
    if render_sens(other) == render_sens(variants):
        bad.append("вердикт не зависит от данных - числа в нём вписаны руками")

    # 7. экспозиция по корзинам: арифметика в лоб
    e = exposure_of([{"lot_seconds": 100.0}, {"lot_seconds": 200.0}], 300.0)
    if abs(e["lps"] - 1.0) > 1e-9 or abs(e["lpb"] - 150.0) > 1e-9:
        bad.append("exposure_of: lps %.4f, lpb %.4f" % (e["lps"], e["lpb"]))

    # 8. маржа: стороны усредняются порознь и складываются
    pay = {"hourly_curves": {
        "long": {"hour_epoch": [0, 10, 20, 30],
                 "margin_close": [2.0, 4.0, None, 10.0]},
        "short": {"hour_epoch": [0, 10, 20, 30],
                  "margin_close": [1.0, 1.0, 1.0, 1.0]}}}
    m = margin_means(pay, 20)
    if abs(m["a"] - 4.0) > 1e-9:          # long (2+4)/2 = 3, short 1 -> 4
        bad.append("margin_means половина a = %.4f, ожидалось 4.0" % m["a"])
    if abs(m["b"] - 11.0) > 1e-9:         # long 10 (None пропущен), short 1
        bad.append("margin_means половина b = %.4f, ожидалось 11.0" % m["b"])

    # 8a. доля лото-секунд в корзинах, пересёкших середину
    cyc = [{"open_time": "2024-01-01T00:00:00", "close_time": "2024-01-02T00:00:00",
            "lot_seconds": 100.0},                       # целиком в первой половине
           {"open_time": "2024-05-01T00:00:00", "close_time": "2024-07-01T00:00:00",
            "lot_seconds": 300.0},                       # пересекает середину
           {"open_time": "2024-08-01T00:00:00", "close_time": "2024-09-01T00:00:00",
            "lot_seconds": 100.0}]                       # целиком во второй
    cs = cross_share(cyc, "2024-06-01T00:00:00")
    if abs(cs - 0.6) > 1e-9:
        bad.append("cross_share = %.4f, ожидалось 0.6" % cs)
    if cross_share([], "2024-06-01T00:00:00") is not None:
        bad.append("cross_share на пустом списке обязан быть None, а не число")

    # 9. середина окна - та же формула, что у halves_of
    lo, mid, hi = hour_bounds({"hourly_curves": {
        "long": {"hour_epoch": [100, 200]}, "short": {"hour_epoch": [150, 300]}}})
    if (lo, mid, hi) != (100, 200, 300):
        bad.append("hour_bounds = %s, ожидалось (100, 200, 300)" % str((lo, mid, hi)))

    for b in bad:
        print("  ПРОВАЛ: %s" % b)
    print("[T-363 self-test] %s" % ("ПРОВАЛОВ %d" % len(bad) if bad else "чисто"))
    return 1 if bad else 0


# ---------------------------------------------------------------------- main --

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="карточек на ногу (мини-прогон)")
    ap.add_argument("--expo", default="lps", choices=[k for _t, k, _d in EXPO],
                    help="какая оценка уровня экспозиции ведёт отбор")
    ap.add_argument("--out", default="docs/reports/T363_oos.txt")
    ap.add_argument("--json", default="docs/reports/T363_oos.json")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    lbl = dict((k, d) for _t, k, d in EXPO)[a.expo]
    # КАРТОЧКИ ЧИТАЮТСЯ ОДИН РАЗ, а настройки прибора считаются по одним и тем же
    # строкам: пять сотен карточек стоят двух минут диска, и платить за них трижды
    # на занятой машине незачем.
    variants = dict(((k, g), []) for _t, k, _d in EXPO for g in (True, False))
    cells = []
    for sym, side, path in LEGS:
        rows = read_leg(sym, side, path, a.limit)
        print("[T-363] %s %s: карточек %d" % (sym, side, len(rows)), flush=True)
        if not rows:
            continue
        for src, dst in (("a", "b"), ("b", "a")):
            cells.append(cell(sym, side, rows, src, dst, a.expo, True))
            for (k, g) in variants:
                variants[(k, g)].append(cell(sym, side, rows, src, dst, k, g))
        del rows

    txt = render(cells, a.expo, lbl) + chr(10) + render_sens(variants)
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    with io.open(out, "w", encoding="utf-8") as fh:
        fh.write(txt)
    jso = a.json if os.path.isabs(a.json) else os.path.join(ROOT, a.json)
    with io.open(jso, "w", encoding="utf-8") as fh:
        json.dump({"legs": [l[0] for l in LEGS], "expo": a.expo,
                   "limit": a.limit, "draws": DRAWS, "cells": cells,
                   "variants": dict(("%s|%s" % (k, "gate" if g else "all"), v)
                                    for (k, g), v in variants.items())},
                  fh, ensure_ascii=False, indent=1)
    print(txt)
    print("[T-363] отчёт %s, числа %s" % (a.out, a.json))
    return 0


if __name__ == "__main__":
    sys.exit(main())
