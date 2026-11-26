# -*- coding: utf-8 -*-
"""ДЕПОЗИТНАЯ ЛЕСТНИЦА: отбор БЕЗ единого числа и проверка его на готовых карточках.

ЗАЧЕМ. Оператор 19.09: действующий критерий (доход на единицу пола) и новая мера
19.09 (концентрация экспозиции) "каждая сама по себе справедливы, но не
самодостаточны". Свёртка двух разноразмерных величин в одно число требует
обменного курса, а курс подбирался бы под ту же выборку - довод записан в двух
местах кода проекта (python_bridge/objective.py:consistent_income и
python_bridge/black_sheep_reopt.py). Этот прибор проверяет ТРЕТИЙ путь: не
сворачивать вовсе, а публиковать границу Парето по двум ДЕКОМПОЗИРОВАННЫМ осям -
доход и пол - и резать её депозитом.

УСТРОЙСТВО (полностью по полям карточки):
  ось Y = доход      : sum(cycle.profit по циклам, закрывшимся в окне отбора)
                       плюс плавающая незакрытых на срезе; на живой кампании это
                       metrics.net_profit_liquidation;
  ось X = пол        : требование к капиталу на том же окне (здесь - соглашение
                       T-274: max по сторонам |худшего hourly_curves.floating_min|,
                       ровно то число, которым считает t274_side_doctor.halves_of,
                       чтобы колонки сходились с T274_honest_pool.json);
  ГРАНИЦА            : недоминируемые по (доход max, пол min);
  КЛАССЫ             : точки границы, различающиеся меньше чем на ИЗМЕРЕННЫЙ шум
                       осей, сливаются в один класс (якорное eps-боксирование);
  ЛЕСТНИЦА           : точка i владеет отрезком депозита [пол_i, пол_{i+1}) - при
                       депозите D ответ есть max доход среди тех, чей пол <= D.

ОТНОШЕНИЕ ДОХОД/ПОЛ НИКОГДА НЕ ОБРАЗУЕТСЯ КАК КРИТЕРИЙ. Оно печатается для чтения.
Чемпион отношения ВСЕГДА лежит на границе (если доход положителен): доминирование
по обеим осям строго увеличило бы отношение. То есть устройство не спорит с
действующим критерием, оно добавляет к нему точки, которые отношение отвергает, и
говорит, при каком депозите каждая из них - ответ.

СВОБОДНЫЕ ЧИСЛА И КАК ОНИ ЗАДАЮТСЯ БЕЗ ОКНА СУДЕЙСТВА:
  D (депозит на ногу) - внешний факт оператора, не свойство данных; подогнать его
      под судейскую половину нельзя, потому что он в ней не измеряется;
  eps_доход, eps_пол  - ИЗМЕРЯЮТСЯ внутри отборочной половины: она режется своим же
      резаком на две четверти, относительный дрейф (медиана |x1 - x2| по кандидатам,
      делённая на медианный уровень) переносится на масштаб половины. Судейская
      половина в этом не участвует.

ЧТО СЧИТАЕТ САМОПРОВЕРКА И ЧТО - ОПЫТ. --self-test проверяет арифметику границы,
боксирования и лестницы на выдуманных точках. --check гоняет ЧЕСТНЫЙ ОПЫТ по
готовым карточкам пула T-274 (по 100 конфигов на ногу) и полосы T-351: отбор на
одной половине, счёт на другой, ОБЕ стороны разреза, контрольная рука - жребий из
того же множества. Ни одного задания ферме, ни одного прогона движка.

rank:ok - ранжирование здесь и есть ИЗМЕРЯЕМЫЙ предмет: прибор считает, что
случилось бы с деньгами, если бы отбор шёл по тому или иному правилу, и печатает
предпроверку rank_signal рядом с каждым правилом. Ни одно его число не выбирает
конфиг для запуска, ставки или руки кампании.

    python -X utf8 scripts/t359_design_pareto.py --self-test
    python -X utf8 scripts/t359_design_pareto.py --check --limit 12
    python -X utf8 scripts/t359_design_pareto.py --check
"""
from __future__ import annotations

import argparse
import datetime as _dt
import glob
import io
import json
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

#: те же пять ног, что у T-274 и T-359 - иначе колонки не с чем сверить
LEGS = (
    ("AUDCAD", "sell", "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"),
    ("EURCHF", "sell", "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30"),
    ("EURGBP", "buy", "run_catalog/T274_POOL_BUY_EURGBP_PAD0p30"),
    ("GBPCHF", "sell", "run_catalog/T274_POOL_SELL_GBPCHF_PAD0p30"),
    ("NZDUSD", "buy", "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30"),
)

#: депозиты опыта - квантили пола НА ОТБОРОЧНОЙ половине (судейская не смотрится)
DEPOSIT_Q = (0.2, 0.4, 0.6, 0.8, 1.0)
#: сколько жеребьёвок в контрольной руке. ДВАДЦАТИ МАЛО, и это замечено счётом
#: 20.09: при цене смерти в целый депозит медиана по двадцати жеребьёвкам скакала
#: между двумя заходами на 15 тысяч, то есть больше, чем весь измеряемый перевес.
DRAWS = 200


# ------------------------------------------------------------ ядро устройства --

def front(points: list) -> list:
    """Недоминируемые по (доход max, пол min). points: [(имя, доход, пол, ...)].

    Возвращает список, отсортированный по ПОЛУ по возрастанию; доход вдоль него
    строго возрастает - это и есть лестница.
    """
    out = []
    for r in points:
        dom = False
        for q in points:
            if q is r:
                continue
            if q[1] >= r[1] and q[2] <= r[2] and (q[1] > r[1] or q[2] < r[2]):
                dom = True
                break
        if not dom:
            out.append(r)
    # при полном совпадении обеих осей остаются оба - берём по одному представителю
    seen, uniq = set(), []
    for r in sorted(out, key=lambda t: (t[2], -t[1])):
        key = (round(t_(r[1]), 6), round(t_(r[2]), 6))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(r)
    return uniq


def t_(x) -> float:
    return float(x)


def boxes(pts: list, eps_i: float, eps_f: float) -> list:
    """ЯКОРНОЕ боксирование: класс растёт от своей ЛЕВОЙ точки, а не от соседа.

    Цепочка "каждый близок к соседу" склеила бы всю лестницу в один класс, как бы
    далеко ни разошлись её концы. Якорь это запрещает: как только точка отошла от
    ЯКОРЯ класса дальше eps хоть по одной оси, начинается новый класс.
    """
    cls = []
    cur = []
    anchor = None
    for r in pts:
        if anchor is None:
            anchor, cur = r, [r]
            continue
        if abs(r[1] - anchor[1]) <= eps_i and abs(r[2] - anchor[2]) <= eps_f:
            cur.append(r)
        else:
            cls.append(cur)
            anchor, cur = r, [r]
    if cur:
        cls.append(cur)
    return cls


def staircase(cls: list) -> list:
    """Кому какой депозит принадлежит: класс i владеет [min пол класса i, min пол класса i+1)."""
    rows = []
    for j, c in enumerate(cls):
        lo = min(r[2] for r in c)
        hi = (min(r[2] for r in cls[j + 1]) if j + 1 < len(cls) else None)
        rows.append({"class": j + 1, "dep_from": lo, "dep_to": hi,
                     "inc_lo": min(r[1] for r in c), "inc_hi": max(r[1] for r in c),
                     "flo_lo": lo, "flo_hi": max(r[2] for r in c),
                     "arms": [r[0] for r in c]})
    return rows


def floor_margin(ratios: list, p: float = 0.90) -> float:
    """ЗАПАС ПЕРЕНОСА ПОЛА: во сколько раз пол чужой половины больше пола своей.

    БЕЗ ЭТОГО МНОЖИТЕЛЯ УСТРОЙСТВО ХУЖЕ ЖРЕБИЯ, и это замерено, а не предположено
    (19.09, пул T-274, 50 клеток: с m = 1.00 сумма устройства -20450 при смерти
    ценою депозита, жребий +14116). Множитель берётся квантилем КОРПУСА - по
    ЧУЖИМ ногам, не по этой; окно судейства этой ноги в нём не участвует.
    """
    if not ratios:
        return 1.0
    v = sorted(float(x) for x in ratios)
    k = max(0, min(len(v) - 1, int(round(p * (len(v) - 1)))))
    return max(1.0, v[k])


def transfer_ratios(rows: list) -> list:
    """Наблюдения переноса пола по одной ноге: пол чужой половины / пол своей."""
    out = []
    for src, dst in (("a", "b"), ("b", "a")):
        for r in rows:
            if r[src]["floor"] > 1.0 and r[dst]["floor"] > 0.0:
                out.append(r[dst]["floor"] / r[src]["floor"])
    return out


def pick(cands: list, deposit: float, rule: str, margin: float = 1.0):
    """Кого взять при депозите D. cands: [(имя, доход, пол)].

    ДОСТУПЕН тот, у кого пол x ЗАПАС ПЕРЕНОСА <= D. Запас - не вкус, а квантиль
    корпуса (floor_margin), и он единственный отделяет устройство от жребия.

    device - максимум ДОХОДА среди доступных;
    ipf    - максимум ОТНОШЕНИЯ среди доступных (действующий критерий под тем же
             внешним ограничением - честный соперник, построенный на той же половине);
    ipf_free - максимум отношения по ВСЕМУ множеству, то есть правило кампании как
             оно записано, без оглядки на депозит.
    """
    aff = [c for c in cands if c[2] * margin <= deposit and c[2] > 0]
    if rule == "ipf_free":
        pool = [c for c in cands if c[2] > 0]
        return max(pool, key=lambda c: c[1] / c[2]) if pool else None
    if not aff:
        return None
    if rule == "device":
        return max(aff, key=lambda c: c[1])
    if rule == "ipf":
        return max(aff, key=lambda c: c[1] / c[2])
    raise ValueError(rule)


def eps_from_quarters(rows: list, src: str) -> tuple:
    """eps по ИЗМЕРЕННОМУ шуму внутри отборочной половины.

    Половина режется на свои две четверти. Берётся ОТНОСИТЕЛЬНЫЙ дрейф - медиана
    |x1 - x2| по кандидатам, делённая на медианный уровень величины на тех же
    четвертях, - и переносится на масштаб половины. Относительный, а не абсолютный,
    потому что четверть вдвое короче: доход растёт с длиной окна линейно, а пол -
    как максимум, по проектному замеру примерно как n^0.74, и один абсолютный
    пересчёт на две разные величины не годится.
    """
    qs = (("q1", "q2") if src == "a" else ("q3", "q4"))
    out = []
    for key in ("income", "floor"):
        d, lvl = [], []
        for r in rows:
            x1 = abs(float(r[qs[0]][key]))
            x2 = abs(float(r[qs[1]][key]))
            d.append(abs(x1 - x2))
            lvl.append((x1 + x2) / 2.0)
        d.sort()
        lvl.sort()
        md = d[len(d) // 2] if d else 0.0
        ml = lvl[len(lvl) // 2] if lvl else 0.0
        rel = (md / ml) if ml > 1e-9 else 0.0
        half = sorted(abs(float(r[src][key])) for r in rows)
        mh = half[len(half) // 2] if half else 0.0
        out.append((rel * mh, rel))
    return out[0][0], out[1][0], out[0][1], out[1][1]


# --------------------------------------------------------------------- чтение --

def seg_stats(pay: dict, lo: int, hi: int) -> dict:
    """Деньги, пол и профиль глубины на отрезке [lo, hi) эпох.

    Правила ровно те же, что у t274_side_doctor.halves_of: цикл относится к отрезку
    ПО ВРЕМЕНИ ЗАКРЫТИЯ, пол - max по сторонам |худшего floating_min| внутри отрезка.
    Иначе колонки не сойдутся с T274_honest_pool.json, и сверка проводки пропадёт.
    """
    iso_lo = _dt.datetime.utcfromtimestamp(lo).strftime("%Y-%m-%dT%H:%M:%S")
    iso_hi = _dt.datetime.utcfromtimestamp(hi).strftime("%Y-%m-%dT%H:%M:%S")
    inc, trades, prof = 0.0, 0, {}
    for c in (pay.get("cycles") or []):
        t = str(c.get("close_time") or "")[:19]
        if not t or t < iso_lo or t >= iso_hi:
            continue
        inc += float(c.get("profit") or 0.0)
        trades += 1
        lv = int(c.get("levels") or 0)
        if lv > 0:
            n, p, s = prof.get(lv, (0, 0.0, 0.0))
            prof[lv] = (n + 1, p + float(c.get("profit") or 0.0),
                        s + float(c.get("lot_seconds") or 0.0))
    flo = 0.0
    hc = pay.get("hourly_curves") or {}
    for nm in ("long", "short"):
        cur = hc.get(nm) or {}
        worst = 0.0
        for h, v in zip(cur.get("hour_epoch") or [], cur.get("floating_min") or []):
            if v is None:
                continue
            if lo <= int(h) < hi:
                worst = min(worst, float(v))
        flo = max(flo, abs(worst))
    return {"income": inc, "floor": flo, "trades": trades,
            "prof": {str(k): [v[0], v[1], v[2]] for k, v in prof.items()}}


def read_leg(catalog: str, symbol: str, limit: int = 0, gate: bool = True) -> list:
    """По одной карточке за раз: вынуть строку, карточку отпустить."""
    from python_bridge.catalog import cardfile
    root = catalog if os.path.isabs(catalog) else os.path.join(ROOT, catalog)
    ps = sorted(glob.glob(os.path.join(root, "*.json"))
                + glob.glob(os.path.join(root, "*.json.gz")))
    ps = [p for p in ps if "manifest" not in os.path.basename(p)]
    if limit:
        ps = ps[:limit]
    rows = []
    for p in ps:
        card = cardfile.read_json(p)
        pay = card.get("payload") or card
        if not (pay.get("cycles") or []):
            continue
        hc = pay.get("hourly_curves") or {}
        ep = []
        for nm in ("long", "short"):
            ep += [int(x) for x in ((hc.get(nm) or {}).get("hour_epoch") or [])]
        if not ep:
            continue
        m = pay.get("metrics") or {}
        lo, hi = min(ep), max(ep) + 3600
        mid = lo + (hi - lo) // 2
        q = [lo + (hi - lo) * i // 4 for i in range(5)]
        row = {"name": re.sub(r"\.json(\.gz)?$", "", os.path.basename(p)),
               "full": {"liq": float(m.get("net_profit_liquidation") or 0.0),
                        "net": float(m.get("net_profit") or 0.0),
                        "eqdd": abs(float(m.get("equity_max_drawdown") or 0.0)),
                        "trades": int(m.get("trades") or 0),
                        "open_float": float(m.get("open_cycle_floating") or 0.0)},
               "a": seg_stats(pay, lo, mid), "b": seg_stats(pay, mid, hi)}
        for i in range(4):
            row["q%d" % (i + 1)] = seg_stats(pay, q[i], q[i + 1])
        row["passport"] = None
        if gate:
            try:
                import champion_judge as cj
                row["passport"] = bool(cj.judge_card(
                    card, symbol.upper(), "lab-4y", card_ref=row["name"]).get("passed"))
            except Exception as exc:                            # noqa: BLE001
                print("[T-359p] паспорт %s не посчитан (%s)"
                      % (row["name"], str(exc)[:60]), flush=True)
        del card
        rows.append(row)
    return rows


# ----------------------------------------------------------------- самопроверка --

def self_test() -> int:
    bad = []
    # 1. граница: доминируемая точка обязана выпасть, чемпион отношения - остаться
    pts = [("дорогой_богатый", 1000.0, 500.0), ("дешёвый_бедный", 100.0, 50.0),
           ("хлам", 90.0, 60.0), ("середина", 400.0, 100.0)]
    f = front(pts)
    names = [r[0] for r in f]
    if "хлам" in names:
        bad.append("доминируемая точка осталась на границе: %s" % names)
    champ = max(pts, key=lambda c: c[1] / c[2])[0]
    if champ not in names:
        bad.append("чемпион отношения (%s) обязан лежать на границе, его там нет" % champ)
    if [r[2] for r in f] != sorted(r[2] for r in f):
        bad.append("граница не отсортирована по полу")
    # 2. якорное боксирование не склеивает лестницу в один класс
    chain = [("p%d" % i, 100.0 * i, 10.0 * i) for i in range(10)]
    cl = boxes(chain, eps_i=150.0, eps_f=15.0)
    if len(cl) < 4:
        bad.append("якорное боксирование склеило цепочку в %d классов - это тот самый "
                   "провал транзитивности, ради которого якорь и введён" % len(cl))
    if sum(len(c) for c in cl) != len(chain):
        bad.append("боксирование потеряло точки: %d из %d"
                   % (sum(len(c) for c in cl), len(chain)))
    # 3. лестница: отрезки депозита не перекрываются и идут вверх
    st = staircase(cl)
    for j in range(len(st) - 1):
        if st[j]["dep_to"] is None or st[j]["dep_to"] != st[j + 1]["dep_from"]:
            bad.append("отрезки депозита разошлись на классе %d" % j)
    if st[-1]["dep_to"] is not None:
        bad.append("последний класс обязан владеть депозитом до бесконечности")
    # 4. выбор при депозите: ниже самого дешёвого пола ответа НЕТ, а не ноль
    cands = [("a", 100.0, 50.0), ("b", 300.0, 200.0)]
    if pick(cands, 10.0, "device") is not None:
        bad.append("при депозите ниже любого пола обязан быть отказ, а не выбор")
    if (pick(cands, 100.0, "device") or ("",))[0] != "a":
        bad.append("при депозите 100 доступен только a")
    if (pick(cands, 1000.0, "device") or ("",))[0] != "b":
        bad.append("при большом депозите устройство обязано брать БОЛЬШЕ ДЕНЕГ (b)")
    if (pick(cands, 1000.0, "ipf") or ("",))[0] != "a":
        bad.append("действующий критерий при большом депозите обязан остаться на a - "
                   "в этом вся разница двух правил")
    # 5. eps меряется на четвертях отборочной половины и НЕ смотрит в судейскую
    rows = [{"a": {"income": 100.0, "floor": 50.0}, "b": {"income": 9e9, "floor": 9e9},
             "q1": {"income": 48.0, "floor": 24.0}, "q2": {"income": 52.0, "floor": 26.0},
             "q3": {"income": 0.0, "floor": 0.0}, "q4": {"income": 0.0, "floor": 0.0}}
            for _ in range(5)]
    ei, ef, ri, rf = eps_from_quarters(rows, "a")
    if not (0.0 < ei < 100.0 and 0.0 < ef < 50.0):
        bad.append("eps вышел за здравые пределы: доход %.3f, пол %.3f" % (ei, ef))
    rows[0]["b"] = {"income": -1e9, "floor": 1e9}
    ei2, _ef2, _r, _r2 = eps_from_quarters(rows, "a")
    if abs(ei2 - ei) > 1e-9:
        bad.append("eps изменился от подмены СУДЕЙСКОЙ половины - значит он в неё смотрит")
    # 6. запас переноса: квантиль корпуса, никогда ниже единицы, и он РЕЖЕТ выбор
    if abs(floor_margin([1.0] * 9 + [5.0], 0.90) - 1.0) > 1e-9:
        bad.append("квантиль 0.90 на девяти единицах и одной пятёрке обязан дать 1.0")
    if abs(floor_margin([2.0, 2.0, 2.0], 0.90) - 2.0) > 1e-9:
        bad.append("квантиль на одинаковых наблюдениях обязан дать это же число")
    if floor_margin([0.1, 0.2, 0.3], 0.90) < 1.0:
        bad.append("запас ниже единицы недопустим: он РАЗРЕШАЛ бы то, что пол и так "
                   "запрещает")
    if (pick(cands, 1000.0, "device", margin=6.0) or ("",))[0] != "a":
        bad.append("с запасом 6 при депозите 1000 рука b (пол 200 x 6 = 1200) не по "
                   "карману, устройство обязано взять a")
    if pick(cands, 100.0, "device", margin=4.0) is not None:
        bad.append("с запасом 4 при депозите 100 недоступно ничего - обязан быть отказ")
    print("[t359_design_pareto] самопроверка: %s"
          % ("ОК" if not bad else "ПРОВАЛ"))
    for b in bad:
        print("  - " + b)
    return 1 if bad else 0


# ------------------------------------------------------------------- опыт --

def cells_for_leg(rows: list, src: str, dst: str, gate: bool, margin: float = 1.0) -> dict:
    """Одна нога, одно направление разреза: лестница на src, деньги на dst."""
    use = [r for r in rows if (r["passport"] if gate else True)]
    use = [r for r in use if r[src]["floor"] > 0 and r[src]["trades"] > 0]
    if len(use) < 4:
        return {"n": len(use), "skip": "кандидатов меньше четырёх"}
    cands = [(r["name"], r[src]["income"], r[src]["floor"]) for r in use]
    judge = {r["name"]: (r[dst]["income"], r[dst]["floor"]) for r in use}
    # ликвидационное чтение: терминальная плавающая живёт в ПОСЛЕДНЕЙ половине
    jliq = {r["name"]: (r[dst]["income"] + (r["full"]["open_float"] if dst == "b" else 0.0),
                        r[dst]["floor"]) for r in use}
    eps_i, eps_f, rel_i, rel_f = eps_from_quarters(use, src)
    fr = front(cands)
    cl = boxes(fr, eps_i, eps_f)
    st = staircase(cl)
    flo = sorted(c[2] for c in cands)
    deps = []
    for qv in DEPOSIT_Q:
        k = max(0, min(len(flo) - 1, int(round(qv * (len(flo) - 1)))))
        if flo[k] not in deps:
            deps.append(flo[k])
    rnd = random.Random(20260919)
    import rank_signal
    pre = {}
    for key in ("income", "floor"):
        pre[key] = rank_signal.signal([r[src][key] for r in use],
                                      [r[dst][key] for r in use], key)
    pre["ipf"] = rank_signal.signal(
        [r[src]["income"] / r[src]["floor"] for r in use],
        [(r[dst]["income"] / r[dst]["floor"]) if r[dst]["floor"] else 0.0 for r in use],
        "ipf")
    out = {"n": len(use), "front": len(fr), "classes": len(cl), "margin": margin,
           "precheck": pre,
           "eps_i": eps_i, "eps_f": eps_f, "rel_i": rel_i, "rel_f": rel_f,
           "stair": st, "deps": []}
    for D in deps:
        row = {"D": D}
        for rule in ("device", "ipf", "ipf_free"):
            p = pick(cands, D, rule, margin=margin)
            if p is None:
                row[rule] = None
                continue
            ji, jf = judge[p[0]]
            li, _lf = jliq[p[0]]
            row[rule] = {"name": p[0], "sel_inc": p[1], "sel_flo": p[2],
                         "j_inc": ji, "j_liq": li, "j_flo": jf,
                         "dead": bool(jf > D),
                         "affordable_sel": bool(p[2] * margin <= D)}
        aff = [c for c in cands if c[2] * margin <= D]
        draws = []
        for _ in range(DRAWS):
            if not aff:
                break
            c = aff[rnd.randrange(len(aff))]
            ji, jf = judge[c[0]]
            li, _lf = jliq[c[0]]
            draws.append((ji, li, bool(jf > D)))
        if draws:
            si = sorted(d[0] for d in draws)
            sl = sorted(d[1] for d in draws)
            # ЦЕНА СМЕРТИ ПРИМЕНЯЕТСЯ К КАЖДОЙ ЖЕРЕБЬЁВКЕ, и только потом медиана:
            # взять медиану сначала, а наказать потом - значит спросить "умерло ли
            # большинство", а это другой вопрос и другое число.
            sp = sorted((-D if d[2] else d[1]) for d in draws)
            row["random"] = {"j_inc": si[len(si) // 2], "j_liq": sl[len(sl) // 2],
                             "j_priced": sp[len(sp) // 2],
                             "deaths": sum(1 for d in draws if d[2]), "draws": len(draws),
                             "n_aff": len(aff)}
        out["deps"].append(row)
    return out


def run_check(limit: int = 0, gate: bool = True, margin_q: float = 0.90) -> dict:
    """ЧЕСТНЫЙ ОПЫТ: запас переноса пола берётся ЛЕАВЕ-ОНЕ-ОУТ - по ЧУЖИМ ногам.

    Считать его по своей ноге значило бы взять число из того же окна, в котором
    потом судят, - ровно та подмена, которую проект уже ловил.
    """
    cache = {}
    for sym, _side, cat in LEGS:
        cache[sym] = read_leg(cat, sym, limit=limit, gate=gate)
        print("[T-359p] %s: прочитано %d карточек, паспортов %d"
              % (sym, len(cache[sym]), sum(1 for r in cache[sym] if r["passport"])),
              flush=True)
    res = {"legs": [], "gate": gate, "limit": limit, "margin_q": margin_q}
    for sym, side, _cat in LEGS:
        rows = cache[sym]
        foreign = []
        for s2 in cache:
            if s2 != sym:
                foreign += transfer_ratios(cache[s2])
        m = floor_margin(foreign, margin_q)
        leg = {"symbol": sym, "side": side, "cards": len(rows), "margin": m,
               "passed": sum(1 for r in rows if r["passport"]),
               # БЕЗ ворот - весь пул; с воротами - то ранжирование, которое
               # кампания ВЫПОЛНЯЕТ НА САМОМ ДЕЛЕ; m1 - наивная версия без запаса
               "fwd": cells_for_leg(rows, "a", "b", False, margin=m),
               "bwd": cells_for_leg(rows, "b", "a", False, margin=m),
               "fwd_g": cells_for_leg(rows, "a", "b", True, margin=m),
               "bwd_g": cells_for_leg(rows, "b", "a", True, margin=m),
               "fwd_m1": cells_for_leg(rows, "a", "b", False, margin=1.0),
               "bwd_m1": cells_for_leg(rows, "b", "a", False, margin=1.0)}
        res["legs"].append(leg)
        print("[T-359p] %s: запас переноса %.2f, граница вперёд %s / назад %s, "
              "классов %s / %s"
              % (sym, m, leg["fwd"].get("front"), leg["bwd"].get("front"),
                 leg["fwd"].get("classes"), leg["bwd"].get("classes")), flush=True)
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description="депозитная лестница: устройство и его опыт")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-gate", action="store_true")
    ap.add_argument("--margin-q", type=float, default=0.90,
                    dest="margin_q", help="квантиль запаса переноса пола")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T359_design_pareto_check.json"))
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.check:
        res = run_check(limit=a.limit, gate=not a.no_gate, margin_q=a.margin_q)
        io.open(a.out, "w", encoding="utf-8").write(
            json.dumps(res, ensure_ascii=False, indent=1))
        print("[T-359p] числа: %s" % a.out)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
