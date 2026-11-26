# -*- coding: utf-8 -*-
"""T-363: ПЕРЕНОСИТСЯ ЛИ УРОВЕНЬ ЭКСПОЗИЦИИ - шаг ПЕРЕД кампанией длинных окон.

ОТКУДА ВОПРОС (оператор, 20.09.2026, дословно): "что если запустить прогоны с
длинными окнами на ферме с целью поиска конфигураций с минимальной средней
экспозицией? Без механизма капитуляции пока что". Кампания стоит суток фермы;
правило проекта (CLAUDE.md, оплачено замером 17.09) запрещает ранжировать по
мере, чья предварительная проверка не пройдена, и объявляет выход такого поиска
непригодным ЦЕЛИКОМ - ни верх, ни среднее. Значит предпроверку надо посчитать ДО
кампании, и она считается по уже лежащим карточкам за минуты.

ЧЕМ ЭТО ОТЛИЧАЕТСЯ ОТ T-359, И РАЗЛИЧЕНИЕ ЗДЕСЬ ГЛАВНОЕ. 19.09 измерена и
забракована КОНЦЕНТРАЦИЯ экспозиции - доля лото-секунд, сидящая в хвосте глубоких
корзин. Концентрация есть свойство РЫНКА в окне: где рынок сходил далеко, там и
хвост. УРОВЕНЬ - сколько лото-секунд корзина держит в среднем - должен быть в
основном свойством ГЕОМЕТРИИ конфига: шага, тейка, лота, множителя. Это ожидание,
а не знание, и прибор его ПРОВЕРЯЕТ. Колонка концентрации считается здесь заново
на тех же карточках, а не цитируется: если числа 19.09 не воспроизведутся, это
тоже результат.

ЧЕТЫРЕ ВЕЛИЧИНЫ, И СМЕШИВАТЬ ИХ НЕЛЬЗЯ:

  ЛС/КОРЗ  средние лото-секунды НА КОРЗИНУ - сколько держит одна корзина;
  ЛС/ЧАС   лото-секунды на ЧАС окна - интенсивность, от числа корзин не зависит;
  ЖИЗНЬ    средняя длительность жизни корзины в часах;
  ЗАНЯТО   доля времени, когда сторона занята хоть одной корзиной.

Первые три считаются по ВСЕМ корзинам карточки (обе стороны: пул T-274 есть пул
кампании, в нём меняется геометрия ОБЕИХ сторон - проверено по штампам, ниже в
отчёте напечатано, сколько полей меняется). ЗАНЯТО есть величина стороны по
определению, и печатается по названной стороне ноги.

ДЛЯ СРАВНЕНИЯ, И БЕЗ НИХ ЧИСЛО НЕ ЗНАЧИТ НИЧЕГО:
  ДОХ/ПОЛ  действующий критерий проекта;
  КОНЦ     доля лото-секунд хвоста (мера T-359).
Может оказаться, что и действующий критерий не переносится, и тогда вопрос
оператора совсем другой.

ЧЕМ РЕЖЕТСЯ ОКНО. Тем же резаком, которым проект режет окно для честного суда
(t274_side_doctor.halves_of): граница по ВРЕМЕНИ, середина окна; корзина относится
к половине по времени ЗАКРЫТИЯ. Незакрытая корзина не попадает никуда. ОБЕ СТОРОНЫ
РАЗРЕЗА печатаются: 17.09 разворот разреза переворачивал выводы.

ИНВАРИАНТ "У СТОРОНЫ ЖИВА НЕ БОЛЬШЕ ОДНОЙ КОРЗИНЫ" не берётся на веру и не берётся
по ссылке на T-343: он проверяется на ТЕХ САМЫХ карточках, по которым считается
ЗАНЯТО, и число проверенных корзин с числом пересечений печатается в отчёте. Без
инварианта ЗАНЯТО считалось бы суммой перекрывающихся отрезков и могло бы
превысить единицу.

ВОРОТА. Предпроверка обязана мерить то ранжирование, которое ВЫПОЛНЯЕТСЯ, вместе
с воротами. Кампании по экспозиции ещё нет, поэтому печатается двое: без ворот
(весь пул) и паспортные ворота champion_judge - те самые, под которыми отбирались
чемпионы. Если кампания поставит другие ворота, предпроверку пересчитать на НИХ.

МЕХАНИЗМ, А НЕ ТОЛЬКО ЧИСЛО. Если уровень переносится - то потому ли, что он
определяется геометрией? Прибор берёт поля конфига из штампа карточки и строит
лог-линейную модель уровня БЕЗ всякого прогона. Судится она на ОТЛОЖЕННЫХ
кандидатах (пятикратная нарезка) и на ЧУЖОЙ половине окна разом: модель учится на
половине A обучающих кандидатов, а спрашивают её про половину B отложенных. Если
предсказуемость высока, кампания не нужна в принципе: уровень считается из конфига
арифметикой.

ГРАНИЦА КОРПУСА, снять её нельзя ничем:
  * ЛОТО-СЕКУНДЫ НЕ ЕСТЬ ДЕНЬГИ. Это то, за что платится перенос, но цена лота
    разная у разных символов; ноги сравниваются только внутри себя;
  * ЭТО НЕ КОНТРФАКТ КАМПАНИИ. Пул T-274 есть случайный поиск вокруг чемпиона на
    окне 2022-06-01..2026-07-01, а не кампания по экспозиции. Он отвечает на
    вопрос "переносится ли ПОРЯДОК кандидатов по этой мере", и только;
  * ОДНО ОКНО НА ВСЕ ПЯТЬ НОГ, половины соседние и не независимые;
  * КАПИТУЛЯЦИИ В ЭТИХ КАРТОЧКАХ НЕТ, и оператор её и не просит: числа описывают
    сетку без механизма выхода.

    python -X utf8 scripts/t363_exposure_transfer.py --self-test
    python -X utf8 scripts/t363_exposure_transfer.py --limit 8   # мини-прогон
    python -X utf8 scripts/t363_exposure_transfer.py             # все пять ног
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import rank_signal                                              # noqa: E402
from t351_depth_census import arms_from_profile, depth_profile  # noqa: E402

#: ноги опыта - те же пять и те же каталоги, что читают t343_eject и t359
LEGS = (
    ("AUDCAD", "sell", "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"),
    ("EURCHF", "sell", "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30"),
    ("EURGBP", "buy", "run_catalog/T274_POOL_BUY_EURGBP_PAD0p30"),
    ("GBPCHF", "sell", "run_catalog/T274_POOL_SELL_GBPCHF_PAD0p30"),
    ("NZDUSD", "buy", "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30"),
)

#: доля лото-секунд, по которой правило берёт порог хвоста для колонки КОНЦ
HEAD_SHARE = 0.50
HOUR = 3600.0
_EPS = 1e-12

#: меры в том порядке, в каком они печатаются
METRICS = (
    ("ЛС/КОРЗ", "ls_per_basket", "средние лото-секунды на корзину (УРОВЕНЬ)"),
    ("ЛС/ЧАС", "ls_per_hour", "лото-секунды на час окна (ИНТЕНСИВНОСТЬ)"),
    ("ЖИЗНЬ", "life_hours", "средняя жизнь корзины в часах (УРОВЕНЬ)"),
    ("ЗАНЯТО", "busy_share", "доля времени, когда сторона занята (УРОВЕНЬ)"),
    ("КОНЦ", "conc", "доля лото-секунд хвоста (КОНЦЕНТРАЦИЯ, мера T-359)"),
    ("ДОХ/ПОЛ", "ipf", "действующий критерий проекта (ДЕНЬГИ)"),
)

#: поля геометрии, по которым уровень пробуют предсказать БЕЗ прогона.
#: Шаблон "%s" подставляется обеими сторонами: в пуле кампании меняются обе.
GEOM_FIELDS = (
    "grid_step_base_pips_%s",
    "take_proffit_base_pips_%s",
    "lots_base_%s",
    "max_lot_base_%s",
    "multi_lots_factor_base_%s",
    "mult_start_base_%s",
    "mult_stop_base_%s",
    "grid_add_pips_base_%s",
    "max_open_orders_base_%s",
    "grid_level_base_%s",
)

#: цели, которые модель геометрии пробует предсказать
GEOM_TARGETS = ("ls_per_basket", "ls_per_hour", "life_hours", "busy_share")

#: сколько кандидатов в руке опыта и каким зерном берётся случайная рука
ARM_N = 10
ARM_SEED = 20260920


# ------------------------------------------------------------------- время --

def _ep(iso: str) -> int:
    """ISO карточки (с наносекундами) -> эпоха в секундах."""
    return int(np.array([iso], dtype="datetime64[ns]")
               .astype("datetime64[s]").astype(np.int64)[0])


def annotate_epochs(cycles: list) -> list:
    """Проставить корзинам эпохи открытия и закрытия ОДНИМ векторным вызовом.

    Не украшение: поштучный разбор ISO съедал полсекунды на карточку, то есть
    четыре минуты на пул, а ответ от этого не меняется ни на секунду. Корзина без
    времени закрытия помечается пустотой и дальше не участвует.
    """
    if not cycles:
        return cycles
    ot = np.array([str(c.get("open_time") or "1970-01-01T00:00:00")
                   for c in cycles], dtype="datetime64[ns]") \
        .astype("datetime64[s]").astype(np.int64)
    ct = np.array([str(c.get("close_time") or "1970-01-01T00:00:00")
                   for c in cycles], dtype="datetime64[ns]") \
        .astype("datetime64[s]").astype(np.int64)
    for i, c in enumerate(cycles):
        c["_o"] = int(ot[i])
        c["_c"] = (int(ct[i]) if c.get("close_time") else None)
    return cycles


def _oc(c):
    """(открытие, закрытие) корзины: из пометки, если она есть, иначе разбором."""
    if "_o" in c:
        return c["_o"], c.get("_c")
    ct = str(c.get("close_time") or "")
    return _ep(str(c.get("open_time"))), (_ep(ct) if ct else None)


def window_of(card: dict) -> tuple:
    """(lo, mid, hi) в секундах: те же lo/hi/mid, что считает halves_of.

    hi берётся как НАЧАЛО последнего часа плюс час: окно кончается концом часа,
    а не его началом, иначе последний час выпал бы из знаменателя ЗАНЯТО.
    """
    pay = card.get("payload") or card
    hc = pay.get("hourly_curves") or {}
    ep = []
    for nm in ("long", "short"):
        ep += [int(x) for x in ((hc.get(nm) or {}).get("hour_epoch") or [])]
    if not ep:
        return ()
    lo, hi = min(ep), max(ep)
    return lo, lo + (hi - lo) // 2, hi + int(HOUR)


# --------------------------------------------------------------- арифметика --

def split_by_mid(cycles: list, mid_iso: str) -> tuple:
    """Корзины на две половины ПО ВРЕМЕНИ ЗАКРЫТИЯ (условность halves_of).

    Строки ISO сравниваются лексикографически ровно как даты. Незакрытая корзина
    не попадает никуда: иначе половины считались бы по-разному.
    """
    a, b = [], []
    for c in cycles or []:
        t = str(c.get("close_time") or "")[:19]
        if not t:
            continue
        (a if t < mid_iso else b).append(c)
    return a, b


def level_of(cycles: list, span_h: float) -> dict:
    """Три меры УРОВНЯ по набору корзин. None там, где знаменателя нет."""
    n = len(cycles)
    if n == 0 or span_h <= 0:
        return {"ls_per_basket": None, "ls_per_hour": None, "life_hours": None,
                "ls_total": 0.0, "n": n}
    ls = sum(float(c.get("lot_seconds") or 0.0) for c in cycles)
    life = sum(float(c.get("lifetime_hours") or 0.0) for c in cycles)
    return {"ls_per_basket": ls / n, "ls_per_hour": ls / span_h,
            "life_hours": life / n, "ls_total": ls, "n": n}


def busy_share(cycles: list, direction: int, t0: int, t1: int) -> float:
    """Доля отрезка [t0, t1), занятая корзинами ОДНОЙ стороны.

    Отрезок корзины ОБРЕЗАЕТСЯ границей половины, а не относится к ней целиком по
    времени закрытия: висяк в 180 суток иначе засчитался бы чужой половине
    полностью. Обрезка законна ровно потому, что стороны не пересекаются, - и
    это проверяется, а не предполагается (overlaps_of).
    """
    span = float(t1 - t0)
    if span <= 0:
        return 0.0
    busy = 0.0
    for c in cycles:
        if int(c.get("direction") or 0) != direction:
            continue
        o, cl = _oc(c)
        if cl is None:
            continue
        lo, hi = max(o, t0), min(cl, t1)
        if hi > lo:
            busy += float(hi - lo)
    return busy / span


def overlaps_of(cycles: list, direction: int) -> tuple:
    """(сколько корзин стороны проверено, сколько пересечений найдено)."""
    cc = [c for c in cycles
          if int(c.get("direction") or 0) == direction and c.get("close_time")]
    cc.sort(key=lambda c: str(c.get("open_time")))
    prev, bad = None, 0
    for c in cc:
        o, cl = _oc(c)
        if prev is not None and o < prev:
            bad += 1
        prev = cl
    return len(cc), bad


def pooled(profiles) -> dict:
    """Профиль глубины, сложенный по нескольким карточкам."""
    out = {}
    for pr in profiles:
        for lv, v in (pr or {}).items():
            n, p, s, _h = out.get(lv, (0, 0.0, 0.0, []))
            out[lv] = (n + v[0], p + v[1], s + v[2], [])
    return out


def tail_exp(prof: dict, k) -> float:
    """Доля лото-секунд, которую несёт хвост от колена k. None без знаменателя."""
    if not prof or k is None:
        return None
    tot = sum(v[2] for v in prof.values())
    if tot <= _EPS:
        return None
    return sum(v[2] for lv, v in prof.items() if lv >= k) / tot


def pairs_of(rows: list, key: str, src: str, dst: str) -> tuple:
    """Пары (мера на отборочной половине, мера на судебной) по кандидатам.

    Кандидат без числа хоть на одной половине выпадает ЦЕЛИКОМ, и их число
    возвращается рядом: молча считать rho по урезанному набору значило бы прятать,
    что мера определена не у всех.
    """
    a, b, names, skipped = [], [], [], 0
    for r in rows:
        va, vb = r[src].get(key), r[dst].get(key)
        if va is None or vb is None:
            skipped += 1
            continue
        a.append(float(va))
        b.append(float(vb))
        names.append(r["name"])
    return a, b, names, skipped


def sign_flips(rows: list, key: str) -> int:
    """Сколько кандидатов меняют ЗНАК меры между половинами."""
    n = 0
    for r in rows:
        va, vb = r["a"].get(key), r["b"].get(key)
        if va is None or vb is None:
            continue
        if (va > 0) != (vb > 0):
            n += 1
    return n


# -------------------------------------------------------------------- чтение --

def card_paths(path: str, limit: int = 0) -> list:
    root = path if os.path.isabs(path) else os.path.join(ROOT, path)
    ps = sorted(glob.glob(os.path.join(root, "*.json"))
                + glob.glob(os.path.join(root, "*.json.gz")))
    ps = [p for p in ps if "experiment_manifest" not in os.path.basename(p)]
    return ps[:limit] if limit else ps


def passport_of(card: dict, symbol: str, name: str):
    """Паспортные ворота champion_judge - те же, под которыми отбирались чемпионы."""
    try:
        import champion_judge as cj
        return bool(cj.judge_card(card, symbol.upper(), "lab-4y",
                                  card_ref=name).get("passed"))
    except Exception as exc:                                    # noqa: BLE001
        print("[T-363] паспорт %s не посчитан (%s)" % (name, str(exc)[:70]),
              flush=True)
        return None


def half_view(card: dict, cycles: list, lo: int, hi: int) -> dict:
    """The card as a run of ONE half [lo, hi) - accept item 2 of T-363 (27.09).

    The 4-year passport sees the judging half, and the "fold" profile alone does not
    cure that: it moves only window_days and the monster search, while both_legs,
    no_dead_side and finite_deposit still read the whole card. So the card is cut
    first: the window is the half; cycles are those OPENED inside it, and a cycle
    that outlives the half is open at its edge with its age counted to the edge;
    the stop-out counts only when the breach falls inside the half. The gate then
    uses nothing from the judging half - lawful, the same for every candidate.
    """
    import datetime as _dt
    cut = []
    for c in cycles:
        o, cl = _oc(c)
        if o is None or not (lo <= o < hi):
            continue
        c2 = {k: v for k, v in c.items() if not k.startswith("_")}
        if cl is None or cl >= hi:
            c2["closed"] = False
            c2["close_time"] = None
            c2["lifetime_hours"] = (hi - o) / 3600.0
        cut.append(c2)
    pay = dict(card.get("payload") or {})
    m = dict(pay.get("metrics") or {})
    so = pay.get("stop_out") or {}
    stopped = bool((so.get("outcome") or {}).get("stopped_out") or so.get("stopped_out")
                   or m.get("stopped_out_at"))
    at = m.get("stopped_out_at")
    if stopped:
        # the breach time; a truncated card without one ends at the breach
        try:
            b = _ep(str(at)) if at else max(max(_oc(c)[0], _oc(c)[1] or 0) for c in cycles)
        except (TypeError, ValueError):
            b = None
        stopped = b is not None and lo <= b < hi
    m["stopped_out_at"] = at if stopped else None
    pay["metrics"] = m
    pay["stop_out"] = {"outcome": {"stopped_out": stopped}}
    pay["cycles"] = cut

    def day(e):
        return _dt.datetime.fromtimestamp(e, tz=_dt.timezone.utc).strftime("%Y-%m-%d")
    view = {k: v for k, v in card.items() if k not in ("payload", "test_runs")}
    view["payload"] = pay
    view["window"] = [day(lo), day(hi)]
    return view


def half_passport(card: dict, cycles: list, symbol: str, name: str, lo: int, hi: int):
    """Passport of one half: champion_judge profile "fold" on the cut card."""
    try:
        import champion_judge as cj
        _memo_excursion(cj)
        v = half_view(card, cycles, lo, hi)
        return bool(cj.judge_card(v, symbol.upper(), "fold", card_ref=name + "@half",
                                  is_window=tuple(v["window"])).get("passed"))
    except Exception as exc:                                    # noqa: BLE001
        print("[T-363] паспорт половины %s не посчитан (%s)" % (name, str(exc)[:70]), flush=True)
        return None


def _memo_excursion(cj) -> None:
    """The monster search reads the H1 tape from disk on every call; 500 cards times
    three passports would read it 1500 times for a dozen distinct windows."""
    if not getattr(cj.max_excursion, "_t363_memo", False):
        import functools
        f = functools.lru_cache(maxsize=None)(cj.max_excursion)
        f._t363_memo = True
        cj.max_excursion = f


def read_leg(sym: str, side: str, path: str, limit: int = 0,
             gate: bool = True) -> tuple:
    """По одной карточке за раз: вынуть меры половин, карточку отпустить.

    Пул одной ноги около 340 МБ на диске; держать его в памяти целиком на машине,
    занятой чужим счётом, незачем.
    """
    import t274_side_doctor as sd
    from python_bridge.catalog import cardfile
    want = 1 if side == "buy" else -1
    other = -want
    rows, inv = [], {"cycles": 0, "overlaps": 0, "cards": 0}
    for p in card_paths(path, limit):
        name = os.path.basename(p).split(".")[0]
        card = cardfile.read_json(p)
        pay = card.get("payload") or card
        cyc = annotate_epochs(pay.get("cycles") or [])
        if not cyc:
            continue
        h = sd.halves_of(card, side)
        w = window_of(card)
        if not h or not w:
            continue
        lo, mid, hi = w
        ca, cb = split_by_mid(cyc, h["mid"])
        span = {"a": (mid - lo) / HOUR, "b": (hi - mid) / HOUR}
        # ИНВАРИАНТ ПРОВЕРЯЕТСЯ НА ЭТИХ ЖЕ КАРТОЧКАХ, а не по ссылке на T-343.
        for d in (want, other):
            n_c, n_b = overlaps_of(cyc, d)
            inv["cycles"] += n_c
            inv["overlaps"] += n_b
        inv["cards"] += 1
        half = {}
        for tag, cc, t0, t1 in (("a", ca, lo, mid), ("b", cb, mid, hi)):
            v = level_of(cc, span[tag])
            v["busy_share"] = busy_share(cyc, want, t0, t1)
            v["busy_other"] = busy_share(cyc, other, t0, t1)
            v["ipf"] = h[tag]["ipf"]
            v["income"] = h[tag]["income"]
            v["floor"] = h[tag]["floor"]
            v["trades"] = h[tag]["trades"]
            half[tag] = v
        rows.append({
            "name": name, "mid": h["mid"], "span_h": span,
            "passport": (passport_of(card, sym, name) if gate else None),
            "pass_a": (half_passport(card, cyc, sym, name, lo, mid) if gate else None),
            "pass_b": (half_passport(card, cyc, sym, name, mid, hi) if gate else None),
            "prof_a": depth_profile(ca), "prof_b": depth_profile(cb),
            "cfg": dict(card.get("config") or {}),
            "a": half["a"], "b": half["b"]})
        del card
    return rows, inv


# --------------------------------------------------------------------- счёт --

def measure_leg(sym: str, side: str, rows: list, inv: dict) -> dict:
    """Все меры, обе стороны разреза, с воротами и без.

    rank:ok - ранжирование здесь и есть ИЗМЕРЯЕМЫЙ предмет: прибор не выбирает
    конфиг, он считает, переносится ли порядок кандидатов. Ни одно число отсюда не
    идёт в выбор руки, кампании или ставки; выбор запрещён самим вердиктом, если
    вердикт отрицателен.
    """
    out = {"symbol": sym, "side": side, "cards": len(rows),
           "mids": sorted({r["mid"] for r in rows}),
           "invariant": inv,
           "trades_a": sum(r["a"]["trades"] for r in rows),
           "trades_b": sum(r["b"]["trades"] for r in rows),
           "varying": varying_fields(rows),
           "dirs": {}}
    for src, dst, tag in (("a", "b", "вперёд"), ("b", "a", "назад")):
        k = arms_from_profile(pooled(r["prof_%s" % src] for r in rows),
                              shares=(HEAD_SHARE,))
        k = k[0] if k else None
        vals = []
        for r in rows:
            va, vb = dict(r["a"]), dict(r["b"])
            va["conc"] = tail_exp(r["prof_a"], k)
            vb["conc"] = tail_exp(r["prof_b"], k)
            vals.append({"name": r["name"], "a": va, "b": vb,
                         "passport": r["passport"], "hpass": r.get("pass_%s" % src)})
        sigs = {}
        for _t, key, _d in METRICS:
            a, b, _nm, skipped = pairs_of(vals, key, src, dst)
            s = rank_signal.signal(a, b, "%s %s" % (sym, key))
            s["skipped"] = skipped
            s["flips"] = sign_flips(vals, key)
            s["med_a"] = _med([v[src].get(key) for v in vals])
            s["med_b"] = _med([v[dst].get(key) for v in vals])
            sigs[key] = s
        gated = [v for v in vals if v.get("passport")]
        gsigs = {}
        for _t, key, _d in METRICS:
            a, b, _nm, skipped = pairs_of(gated, key, src, dst)
            gs = rank_signal.signal(a, b, "%s %s (ворота)" % (sym, key))
            gs["skipped"] = skipped
            gsigs[key] = gs
        hgated = [v for v in vals if v.get("hpass")]
        hsigs = {}
        for _t, key, _d in METRICS:
            a, b, _nm, skipped = pairs_of(hgated, key, src, dst)
            hs = rank_signal.signal(a, b, "%s %s (ворота половины)" % (sym, key))
            hs["skipped"] = skipped
            hsigs[key] = hs
        cross = {}
        for _t, key, _d in METRICS:
            if key in ("ipf",):
                continue
            xa = [v[src][key] for v in vals if v[src].get(key) is not None
                  and v[dst].get("ipf") is not None]
            yb = [v[dst]["ipf"] for v in vals if v[src].get(key) is not None
                  and v[dst].get("ipf") is not None]
            cross[key] = {"n": len(xa),
                          "rho_vs_ipf": round(rank_signal.spearman(xa, yb), 3)}
        out["dirs"][tag] = {"k_head": k, "sig": sigs, "cross": cross,
                            "gated": {"n": len(gated), "of": len(vals),
                                      "sig": gsigs},
                            "hgated": {"n": len(hgated), "of": len(vals),
                                       "unknown": sum(1 for v in vals if v.get("hpass") is None),
                                       "sig": hsigs},
                            "arms": arms_block(vals, src, dst)}
    out["geometry"] = geometry_block(rows)
    return out


def _med(v):
    v = sorted(x for x in v if x is not None)
    return round(float(v[len(v) // 2]), 4) if v else None


def _medf(v):
    v = sorted(x for x in v if x is not None)
    return float(v[len(v) // 2]) if v else None


def arms_block(vals: list, src: str, dst: str) -> dict:
    """ПОЛЕ ОПЫТА С КОНТРОЛЬНЫМИ РУКАМИ: что покупает отбор по экспозиции.

    Предпроверка отвечает только на "переносится ли порядок". Она не отвечает на
    "что за это заплачено", и 17.09 проект уже выяснил, что это РАЗНЫЕ вопросы.
    Поэтому рядом с ней стоит поле опыта, и каждая рука в нём построена НА ТОЙ ЖЕ
    половине, на которой построены остальные:

      МИН-ЭКСП   десять кандидатов с наименьшими лото-секундами на корзину;
      МАКС-ЭКСП  десять с наибольшими - вторая граница, без неё знак не читается;
      МИН-ЛС/ЧАС десять с наименьшей интенсивностью (другая мера экспозиции);
      СЛУЧАЙ     десять случайных с постоянным зерном. ЭТО НЕ ДОБАВКА, а часть
                 опыта: только она отличает "отбор помог" от "повезло половине";
      ВЕСЬ ПУЛ   все сто - справочная строка.

    Судятся руки на ЧУЖОЙ половине, и контроль построен на той же половине, что и
    руки, - чемпион кампании сюда не зовётся намеренно: его число на судебной
    половине внутривыборочное, он справка, а не соперник (правило 17.09).
    """
    import random
    have = [v for v in vals if v[src].get("ls_per_basket") is not None]
    if len(have) < 3 * ARM_N:
        return {}
    by_ls = sorted(have, key=lambda v: v[src]["ls_per_basket"])
    by_hr = sorted((v for v in have if v[src].get("ls_per_hour") is not None),
                   key=lambda v: v[src]["ls_per_hour"])
    rnd = random.Random(ARM_SEED)
    picks = {
        "МИН-ЭКСП": by_ls[:ARM_N],
        "МАКС-ЭКСП": by_ls[-ARM_N:],
        "МИН-ЛС/ЧАС": by_hr[:ARM_N],
        "СЛУЧАЙ": rnd.sample(sorted(have, key=lambda v: v["name"]), ARM_N),
        "ВЕСЬ ПУЛ": have,
    }
    out = {}
    for nm, arm in picks.items():
        out[nm] = {
            "n": len(arm),
            "ls_sel": _medf([v[src].get("ls_per_basket") for v in arm]),
            "ls_jud": _medf([v[dst].get("ls_per_basket") for v in arm]),
            "inc": _medf([v[dst].get("income") for v in arm]),
            "flo": _medf([v[dst].get("floor") for v in arm]),
            "ipf": _medf([v[dst].get("ipf") for v in arm]),
            "trades": _medf([v[dst].get("trades") for v in arm]),
        }
    ctrl = out["СЛУЧАЙ"]
    for nm, a in out.items():
        a["vs_ctrl_ipf"] = (None if a["ipf"] is None or ctrl["ipf"] is None
                            else a["ipf"] - ctrl["ipf"])
        a["vs_ctrl_inc"] = (None if a["inc"] is None or ctrl["inc"] is None
                            else a["inc"] - ctrl["inc"])
        a["vs_ctrl_flo"] = (None if a["flo"] is None or ctrl["flo"] is None
                            else a["flo"] - ctrl["flo"])
    return out


# ---------------------------------------------------------------- геометрия --

def varying_fields(rows: list) -> dict:
    """Какие числовые поля конфига вообще меняются в пуле - и сколько их."""
    seen = {}
    for r in rows:
        for k, v in (r.get("cfg") or {}).items():
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                continue
            seen.setdefault(k, set()).add(float(v))
    var = {k: len(v) for k, v in seen.items() if len(v) > 1}
    return {"n_numeric": len(seen), "n_varying": len(var),
            "buy": sorted(k for k in var if k.endswith(("_buy",))),
            "sell": sorted(k for k in var if k.endswith(("_sell",)))}


def geom_matrix(rows: list) -> tuple:
    """Матрица признаков геометрии и их имена.

    ПРЕОБРАЗОВАНИЕ НАЗВАНО ЯВНО: строго положительное поле берётся логарифмом,
    остальные как есть. Причина физическая, а не вкусовая: лото-секунды растут
    произведением лота на множитель на время, и в логарифмах это сложение.
    Поле, которое в этой ноге не меняется, выбрасывается - оно ничего не объясняет
    и только портит обусловленность.
    """
    names, cols = [], []
    for tpl in GEOM_FIELDS:
        for sd_ in ("buy", "sell"):
            f = tpl % sd_
            col = [float((r.get("cfg") or {}).get(f, float("nan"))) for r in rows]
            arr = np.asarray(col, dtype=np.float64)
            if np.isnan(arr).any():
                continue
            if float(np.nanmax(arr) - np.nanmin(arr)) <= 0:
                continue
            if float(np.nanmin(arr)) > 0:
                arr = np.log(arr)
                f = "log " + f
            names.append(f)
            cols.append(arr)
    if not cols:
        return np.zeros((len(rows), 0)), []
    return np.vstack(cols).T, names


def _fit_predict(xtr, ytr, xte):
    """МНК со столбцом единиц; признаки стандартизуются по ОБУЧАЮЩЕЙ части."""
    mu, sg = xtr.mean(axis=0), xtr.std(axis=0)
    sg = np.where(sg > 1e-12, sg, 1.0)
    ztr = np.hstack([np.ones((xtr.shape[0], 1)), (xtr - mu) / sg])
    zte = np.hstack([np.ones((xte.shape[0], 1)), (xte - mu) / sg])
    beta, *_ = np.linalg.lstsq(ztr, ytr, rcond=None)
    return zte @ beta, float(ytr.mean())


def kfold_predict(x, y, folds: int = 5) -> dict:
    """Предсказание ОТЛОЖЕННЫХ кандидатов: нарезка детерминированная, по остатку
    индекса. Никакой случайности - прибор обязан давать одно и то же число."""
    n = len(y)
    if n < 2 * folds or x.shape[1] == 0:
        return {"n": n, "rho": None, "r2": None}
    pred = np.zeros(n, dtype=np.float64)
    base = np.zeros(n, dtype=np.float64)
    for f in range(folds):
        te = np.arange(n) % folds == f
        tr = ~te
        if tr.sum() <= x.shape[1] + 1 or te.sum() == 0:
            return {"n": n, "rho": None, "r2": None}
        p, m = _fit_predict(x[tr], y[tr], x[te])
        pred[te] = p
        base[te] = m                      # базовая линия - среднее ОБУЧАЮЩЕЙ части
    sse = float(((y - pred) ** 2).sum())
    sst = float(((y - base) ** 2).sum())
    return {"n": n, "rho": round(rank_signal.spearman(list(pred), list(y)), 3),
            "r2": round(1.0 - sse / sst, 3) if sst > _EPS else None}


def geometry_block(rows: list) -> dict:
    """Предсказуем ли УРОВЕНЬ по конфигу БЕЗ прогона.

    Три разных вопроса, и они печатаются порознь:
      СВОЯ     - учим на половине A, спрашиваем про половину A отложенных
                 кандидатов. Это потолок: половина та же;
      ЧУЖАЯ    - учим на половине A, спрашиваем про половину B отложенных. Ровно
                 то, что нужно кампании: конфиг известен, окно будущее;
      ОДНО ПОЛЕ - ранговая связь каждого поля по отдельности с уровнем на A.

    И ОБА НАПРАВЛЕНИЯ РАЗРЕЗА, не одно: правило проекта требует этого от вывода,
    сделанного на половинах, и 17.09 разворот разреза уже переворачивал вывод.
    Учить на B и спрашивать про A - не то же самое, что наоборот: половины несут
    разные рынки, и обусловленность признаков на них разная.
    """
    x, names = geom_matrix(rows)
    out = {"features": names, "n": len(rows), "targets": {}}
    for key in GEOM_TARGETS:
        ya = np.asarray([r["a"].get(key) if r["a"].get(key) is not None
                         else np.nan for r in rows], dtype=np.float64)
        yb = np.asarray([r["b"].get(key) if r["b"].get(key) is not None
                         else np.nan for r in rows], dtype=np.float64)
        ok = ~(np.isnan(ya) | np.isnan(yb))
        if ok.sum() < 12 or x.shape[1] == 0:
            out["targets"][key] = {"n": int(ok.sum()), "dirs": {}, "single": []}
            continue
        xs = x[ok]
        n = int(ok.sum())
        logs = {"a": np.log(np.clip(ya[ok], 1e-9, None)),
                "b": np.log(np.clip(yb[ok], 1e-9, None))}
        dirs = {}
        for src, dst, tag in (("a", "b", "вперёд"), ("b", "a", "назад")):
            ltr, lju = logs[src], logs[dst]
            pred, base, bad = np.zeros(n), np.zeros(n), False
            for f in range(5):
                te = np.arange(n) % 5 == f
                tr = ~te
                if tr.sum() <= xs.shape[1] + 1 or te.sum() == 0:
                    bad = True
                    break
                p, m = _fit_predict(xs[tr], ltr[tr], xs[te])
                pred[te] = p
                base[te] = m
            if bad:
                dirs[tag] = {"n": n, "self": {"rho": None, "r2": None},
                             "cross": {"rho": None, "r2": None}}
                continue
            sse_s = float(((ltr - pred) ** 2).sum())
            sst_s = float(((ltr - base) ** 2).sum())
            sse_c = float(((lju - pred) ** 2).sum())
            sst_c = float(((lju - base) ** 2).sum())
            dirs[tag] = {
                "n": n,
                "self": {"rho": round(rank_signal.spearman(list(pred), list(ltr)), 3),
                         "r2": round(1.0 - sse_s / sst_s, 3) if sst_s > _EPS else None},
                "cross": {"rho": round(rank_signal.spearman(list(pred), list(lju)), 3),
                          "r2": round(1.0 - sse_c / sst_c, 3) if sst_c > _EPS else None}}
        single = sorted(
            ((names[j], round(rank_signal.spearman(list(xs[:, j]), list(logs["a"])), 3))
             for j in range(xs.shape[1])), key=lambda t: -abs(t[1]))[:5]
        out["targets"][key] = {"n": n, "dirs": dirs, "single": single,
                               "self": dirs.get("вперёд", {}).get("self"),
                               "cross": dirs.get("вперёд", {}).get("cross")}
    return out


# -------------------------------------------------------------------- отчёт --

def wiring_check(legs: list) -> list:
    """СВЕРКА ПРОВОДКИ с T-359, и это НЕ подтверждение арифметики.

    Правило проекта: два числа, совпавшие до единицы, - подозрение, а не
    подтверждение. Здесь совпадение ОБЯЗАНО быть точным по построению: оба прибора
    зовут ОДИН резак halves_of, ОДИН depth_profile и ОДНУ спирменову формулу на
    ОДНИХ карточках. Условия не разные, и потому сверка ловит ровно одно -
    разошедшийся каталог, набор кандидатов, порог хвоста или ворота.
    """
    src = os.path.join(ROOT, "docs", "reports", "T359_objective_transfer.json")
    head = ["СВЕРКА ПРОВОДКИ С T-359 (не подтверждение арифметики: те же карточки,",
            "тот же резак, та же формула - ловится разошедшийся каталог или порог)."]
    if not os.path.exists(src):
        return head + ["  T359_objective_transfer.json не найден - сверка невозможна."]
    try:
        d = json.load(io.open(src, encoding="utf-8"))
    except Exception as exc:                                    # noqa: BLE001
        return head + ["  не прочиталось: %s" % str(exc)[:80]]
    ref = {lg.get("symbol"): lg for lg in d.get("legs") or []}
    out = list(head)
    for lg in legs:
        ol = ref.get(lg["symbol"])
        if not ol:
            out.append("  %-8s в T-359 нет" % lg["symbol"])
            continue
        parts = []
        for tag in ("вперёд", "назад"):
            try:
                pk = ol["dirs"][tag]["per_k"]["%.2f" % HEAD_SHARE]
                mine_c = lg["dirs"][tag]["sig"]["conc"].get("rho")
                mine_i = lg["dirs"][tag]["sig"]["ipf"].get("rho")
                ok = (abs(mine_c - pk["sig"]["exp"]["rho"]) < 1e-3
                      and abs(mine_i - pk["sig"]["ipf"]["rho"]) < 1e-3
                      and lg["dirs"][tag]["k_head"] == pk["k"])
            except Exception:                                   # noqa: BLE001
                ok = False
            parts.append("%s %s" % (tag, "сошлось" if ok else "РАЗОШЛОСЬ"))
        gate_ok = (lg["dirs"]["вперёд"]["gated"]["n"]
                   == ((ol.get("gated") or {}).get("вперёд") or {}).get("n"))
        out.append("  %-8s %s, ворота %s"
                   % (lg["symbol"], ", ".join(parts),
                      "сошлись" if gate_ok else "РАЗОШЛИСЬ"))
    return out


def _f(x, w=9, p=3, sign=False):
    if x is None:
        return "-".rjust(w)
    fmt = "%+.*f" if sign else "%.*f"
    return (fmt % (p, x)).rjust(w)


def render(legs: list, limit: int) -> str:
    """table:ok - таблица ОПИСАТЕЛЬНАЯ: она про пригодность ранжирования, а не про
    сравнение двух рук одного прогона. Парного счёта по окнам и столбца сделок у
    неё не бывает по построению; сделки ноги напечатаны строкой выше, а число
    кандидатов стоит в каждой строке."""
    from provenance import stamp
    L = ["T-363: ПЕРЕНОСИТСЯ ЛИ УРОВЕНЬ ЭКСПОЗИЦИИ С ПОЛОВИНЫ НА ПОЛОВИНУ",
         stamp(profile="robo, spread_pad 0.30", window="2022-06-01..2026-07-01",
               units={"экспозиция": "лото-секунды", "ворота": "паспорт champion_judge: lab-4y и fold по половине"},
               source="run_catalog/T274_POOL_* (пять ног по сто карточек)"),
         "",
         "Вопрос оператора 20.09: ставить ли кампанию длинных окон ради конфигов",
         "с минимальной средней экспозицией. Правило проекта требует предпроверки",
         "ранжирования ДО отбора; она считается по готовым карточкам за минуты.", "",
         "Пул T-274 (штамп _manifest: 'пул кампании целиком, сто конфигов'),",
         "окно 2022-06-01..2026-07-01, robo, spread_pad 0.30. Окно режется пополам",
         "по времени; корзина относится к половине по времени ЗАКРЫТИЯ.", "",
         "МЕРЫ:"]
    for t, _k, d in METRICS:
        L.append("  %-9s %s" % (t, d))
    L += ["",
          "ПОРОГИ ПРИГОДНОСТИ взяты у scripts/rank_signal.py и оплачены замером",
          "17.09: ранжировать можно при rho > 0.4 И drift/spread < 1.0.",
          "spread - межквартильный разброс МЕЖДУ кандидатами на отборочной половине,",
          "drift - медиана |b - a| у ОДНОГО кандидата.", ""]
    if limit:
        L.append("ВНИМАНИЕ: мини-прогон, карточек на ногу не больше %d." % limit)
        L.append("")
    for lg in legs:
        L += ["=" * 92,
              "%s %s: карточек %d, сделок в первой половине %d, во второй %d, "
              "середина окна %s"
              % (lg["symbol"], lg["side"], lg["cards"], lg["trades_a"],
                 lg["trades_b"], (lg["mids"] or ["-"])[0][:10])]
        inv = lg.get("invariant") or {}
        L.append("  ИНВАРИАНТ (проверен здесь, не по ссылке): корзин %d на %d карточках, "
                 "пересечений внутри стороны %d"
                 % (inv.get("cycles", 0), inv.get("cards", 0),
                    inv.get("overlaps", 0)))
        var = lg.get("varying") or {}
        L.append("  ШТАМП: числовых полей %d, меняется %d (полей buy %d, полей sell %d) "
                 "- в пуле кампании меняются ОБЕ стороны"
                 % (var.get("n_numeric", 0), var.get("n_varying", 0),
                    len(var.get("buy") or []), len(var.get("sell") or [])))
        for tag in ("вперёд", "назад"):
            d = lg["dirs"][tag]
            L += ["",
                  "  %s (%s). Порог хвоста для КОНЦ по правилу: k=%s"
                  % (tag.upper(),
                     "первая выбирает, вторая судит" if tag == "вперёд"
                     else "вторая выбирает, первая судит", d["k_head"]),
                  "    мера       канд       rho     spread     drift     d/s   "
                  "нет числа   вердикт",
                  "    " + "-" * 88]
            for t, key, _dd in METRICS:
                s = d["sig"][key]
                L.append("    %-9s %5d %s %s %s %s %8d   %s"
                         % (t, s.get("n", 0), _f(s.get("rho"), 9, 3, True),
                            _f(s.get("spread"), 10, 4), _f(s.get("drift"), 9, 4),
                            _f(s.get("ratio"), 7, 2), s.get("skipped", 0),
                            s.get("verdict", "-")))
            g = d["gated"]
            L.append("    ВОРОТА (паспорт champion_judge): прошли %d из %d"
                     % (g["n"], g["of"]))
            for t, key, _dd in METRICS:
                s = g["sig"][key]
                L.append("      %-9s %4d %s %s   %s"
                         % (t, s.get("n", 0), _f(s.get("rho"), 9, 3, True),
                            _f(s.get("ratio"), 7, 2), s.get("verdict", "-")))
            hg = d.get("hgated")
            if hg:
                L.append("    ВОРОТА НА ОТБОРОЧНОЙ ПОЛОВИНЕ (паспорт fold по обрезанной карточке): "
                         "прошли %d из %d, не посчитано %d" % (hg["n"], hg["of"], hg.get("unknown", 0)))
                for t, key, _dd in METRICS:
                    s = hg["sig"][key]
                    L.append("      %-9s %4d %s %s   %s"
                             % (t, s.get("n", 0), _f(s.get("rho"), 9, 3, True),
                                _f(s.get("ratio"), 7, 2), s.get("verdict", "-")))
            arms = d.get("arms") or {}
            if arms:
                L += ["    ПОЛЕ ОПЫТА: руки строятся на отборочной половине, судятся на "
                      "судебной. Медианы руки.",
                      "      рука         канд   ЛС/КОРЗ отбор  ЛС/КОРЗ суд      ДОХ "
                      "      ПОЛ  ДОХ/ПОЛ   сделок   d ДОХ/ПОЛ к случаю",
                      "      " + "-" * 104]
                for nm in ("МИН-ЭКСП", "МИН-ЛС/ЧАС", "СЛУЧАЙ", "МАКС-ЭКСП",
                           "ВЕСЬ ПУЛ"):
                    a = arms.get(nm) or {}
                    if not a:
                        continue
                    L.append("      %-12s %4d %s %s %s %s %s %s   %s"
                             % (nm, a["n"], _f(a["ls_sel"], 13, 0),
                                _f(a["ls_jud"], 12, 0), _f(a["inc"], 9, 0),
                                _f(a["flo"], 9, 0), _f(a["ipf"], 8, 3),
                                _f(a["trades"], 8, 0),
                                _f(a["vs_ctrl_ipf"], 8, 3, True)))
            cr = d.get("cross") or {}
            L.append("    СПРАВКА (это НЕ предпроверка, величины разные): rho(мера на "
                     "отборочной, ДОХ/ПОЛ на судебной)")
            L.append("      " + ", ".join(
                "%s %s" % (t, _f((cr.get(key) or {}).get("rho_vs_ipf"), 6, 3, True))
                for t, key, _dd in METRICS if key != "ipf"))
        gb = lg.get("geometry") or {}
        L += ["",
              "  ГЕОМЕТРИЯ: предсказуем ли уровень по полям конфига БЕЗ прогона.",
              "  Признаков %d, кандидатов %d; нарезка пятикратная, кандидат судится "
              "только чужой моделью." % (len(gb.get("features") or []),
                                         gb.get("n", 0)),
              "    цель        разрез   n    своя rho   своя R2   чужая rho  чужая R2"
              "   сильнейшее одиночное поле",
              "    " + "-" * 100]
        for key in GEOM_TARGETS:
            t = (gb.get("targets") or {}).get(key) or {}
            top = (t.get("single") or [("-", None)])[0]
            for tag in ("вперёд", "назад"):
                dd = ((t.get("dirs") or {}).get(tag) or {})
                s_, c_ = (dd.get("self") or {}), (dd.get("cross") or {})
                L.append("    %-10s %-8s %4d %s %s  %s %s   %s %s"
                         % (key, tag, t.get("n", 0), _f(s_.get("rho"), 10, 3, True),
                            _f(s_.get("r2"), 9, 3, True),
                            _f(c_.get("rho"), 10, 3, True),
                            _f(c_.get("r2"), 9, 3, True),
                            top[0] if tag == "вперёд" else "",
                            _f(top[1], 7, 3, True) if tag == "вперёд" else ""))
    L += ["", "=" * 92, "СВОД: сколько ног из %d разрешают ранжировать" % len(legs),
          "", "    мера        вперёд   назад   обе стороны   ворота вперёд"
              "   ворота половины: вперёд назад обе",
          "    " + "-" * 100]
    for t, key, _d in METRICS:
        fw = sum(1 for lg in legs if lg["dirs"]["вперёд"]["sig"][key].get("allowed"))
        bw = sum(1 for lg in legs if lg["dirs"]["назад"]["sig"][key].get("allowed"))
        both = sum(1 for lg in legs
                   if lg["dirs"]["вперёд"]["sig"][key].get("allowed")
                   and lg["dirs"]["назад"]["sig"][key].get("allowed"))
        gw = sum(1 for lg in legs
                 if lg["dirs"]["вперёд"]["gated"]["sig"][key].get("allowed"))
        def _h(lg, tag):
            sig = ((lg["dirs"][tag].get("hgated") or {}).get("sig") or {}).get(key) or {}
            return bool(sig.get("allowed"))
        hf = sum(1 for lg in legs if _h(lg, "вперёд"))
        hb = sum(1 for lg in legs if _h(lg, "назад"))
        hbo = sum(1 for lg in legs if _h(lg, "вперёд") and _h(lg, "назад"))
        L.append("    %-9s %7d %7d %13d %15d %25d %6d %4d" % (t, fw, bw, both, gw, hf, hb, hbo))
    L += ["", "ПАРНЫЙ СЧЁТ ПОЛЯ ОПЫТА: рука против СЛУЧАЙНОЙ руки, построенной на той",
          "же половине. Пар - нога на сторону разреза, по %d штук." % (2 * len(legs)),
          "", "    рука         выиграла  проиграла  вничью   медиана d ДОХ/ПОЛ   "
          "отбор удержался",
          "    " + "-" * 82]
    for nm in ("МИН-ЭКСП", "МИН-ЛС/ЧАС", "МАКС-ЭКСП"):
        won = lost = tied = 0
        deltas, held = [], 0
        pairs = 0
        for lg in legs:
            for tag in ("вперёд", "назад"):
                a = ((lg["dirs"][tag].get("arms") or {}).get(nm) or {})
                c = ((lg["dirs"][tag].get("arms") or {}).get("СЛУЧАЙ") or {})
                if not a or not c or a.get("ipf") is None or c.get("ipf") is None:
                    continue
                pairs += 1
                d = a["ipf"] - c["ipf"]
                deltas.append(d)
                if abs(d) < 1e-9:
                    tied += 1
                elif d > 0:
                    won += 1
                else:
                    lost += 1
                if a.get("ls_jud") is not None and c.get("ls_jud") is not None:
                    lower = a["ls_jud"] < c["ls_jud"]
                    held += int(lower if nm != "МАКС-ЭКСП" else not lower)
        L.append("    %-12s %8d %10d %7d %s   %d из %d"
                 % (nm, won, lost, tied, _f(_medf(deltas), 18, 3, True),
                    held, pairs))
    L += ["", "ЧТО ИМЕННО ПОКУПАЕТ РУКА МИН-ЭКСП: отношение её медианы к медиане",
          "СЛУЧАЙНОЙ руки на судебной половине. Столбец сделок обязателен (T-155):",
          "равный доход, купленный втрое большим оборотом, не равный.",
          "", "    нога     сторона   ЛС/КОРЗ   сделок    доход      пол   d ДОХ/ПОЛ",
          "    " + "-" * 68]
    rat = {"ls": [], "tr": [], "inc": [], "flo": []}
    for lg in legs:
        for tag in ("вперёд", "назад"):
            a = ((lg["dirs"][tag].get("arms") or {}).get("МИН-ЭКСП") or {})
            c = ((lg["dirs"][tag].get("arms") or {}).get("СЛУЧАЙ") or {})
            if not a or not c:
                continue
            def _r(k):
                va, vc = a.get(k), c.get(k)
                if va is None or vc is None or abs(vc) < 1e-12:
                    return None
                return va / vc
            r = {"ls": _r("ls_jud"), "tr": _r("trades"),
                 "inc": _r("inc"), "flo": _r("flo")}
            for k, v in r.items():
                if v is not None:
                    rat[k].append(v)
            L.append("    %-8s %-8s %s %s %s %s %s"
                     % (lg["symbol"], tag, _f(r["ls"], 9, 3), _f(r["tr"], 8, 2),
                        _f(r["inc"], 8, 2), _f(r["flo"], 8, 2),
                        _f(a.get("vs_ctrl_ipf"), 11, 3, True)))
    L.append("    %-17s %s %s %s %s" % ("МЕДИАНА", _f(_medf(rat["ls"]), 9, 3),
                                        _f(_medf(rat["tr"]), 8, 2),
                                        _f(_medf(rat["inc"]), 8, 2),
                                        _f(_medf(rat["flo"]), 8, 2)))
    L += ["",
          "СТОЛБЕЦ 'ОТБОР УДЕРЖАЛСЯ' говорит только о ЛОТО-СЕКУНДАХ: осталась ли рука",
          "на чужой половине с той стороны по экспозиции, с какой её отбирали. Он и",
          "должен быть высоким там, где предпроверка прошла, - это та же величина.",
          "Столбцы выигрышей говорят о ДЕНЬГАХ, и это другой вопрос.",
          "",
          "ЧИТАТЬ ЭТОТ СВОД ТАК: строка КОНЦ есть воспроизведение T-359, строка",
          "ДОХ/ПОЛ - действующий критерий, остальные четыре - то, о чём спросил",
          "оператор. Если уровень разрешён там, где действующий критерий запрещён,",
          "это не победа экспозиции над доходом: это разные величины, и вторая",
          "измеряет деньги, а первая нет.",
          "",
          ""] + wiring_check(legs) + ["",
          "ГРАНИЦА КОРПУСА:",
          "  * лото-секунды не есть деньги; ноги сравнимы только сами с собой;",
          "  * пул T-274 есть случайный поиск вокруг чемпиона, а не кампания по",
          "    экспозиции: измерен ПОРЯДОК кандидатов, а не исход кампании;",
          "  * одно окно на пять ног, половины соседние и не независимые;",
          "  * механизма капитуляции в этих карточках нет, и оператор его не просит.",
          ""]
    return chr(10).join(L) + chr(10)


# -------------------------------------------------------------- самопроверка --

def _cyc(direction, levels, profit, ls, life, ot, ct):
    return {"direction": direction, "levels": levels, "profit": profit,
            "lot_seconds": ls, "lifetime_hours": life,
            "open_time": ot, "close_time": ct}


def self_test() -> int:
    bad = []

    # 1. РЕЗАК ПО ВРЕМЕНИ. Граница принадлежит ВТОРОЙ половине, корзина без
    #    времени закрытия не попадает никуда (условность halves_of).
    mid = "2024-01-01T00:00:00"
    cy = [_cyc(1, 1, 1.0, 10.0, 1.0, "2023-12-31T00:00:00", "2023-12-31T23:59:59"),
          _cyc(1, 1, 1.0, 10.0, 1.0, "2023-12-31T20:00:00", "2024-01-01T00:00:00"),
          _cyc(1, 1, 1.0, 10.0, 1.0, "2024-05-01T00:00:00", "2024-06-01T00:00:00"),
          _cyc(1, 1, 1.0, 10.0, 1.0, "2024-07-01T00:00:00", "")]
    a, b = split_by_mid(cy, mid)
    if len(a) != 1 or len(b) != 2:
        bad.append("резак дал %d/%d, ожидалось 1/2 и одна корзина в никуда"
                   % (len(a), len(b)))

    # 2. АРИФМЕТИКА УРОВНЯ ТОЧНАЯ. Три корзины по 10 и одна на 70 лото-секунд,
    #    жизни 2/2/2/6 часов, окно 100 часов.
    lv = level_of([_cyc(1, 1, 0.0, 10.0, 2.0, "x", "y")] * 3
                  + [_cyc(1, 1, 0.0, 70.0, 6.0, "x", "y")], 100.0)
    if abs(lv["ls_per_basket"] - 25.0) > 1e-9:
        bad.append("ЛС/КОРЗ %.6f, ожидалось 25.0" % lv["ls_per_basket"])
    if abs(lv["ls_per_hour"] - 1.0) > 1e-9:
        bad.append("ЛС/ЧАС %.6f, ожидалось 1.0" % lv["ls_per_hour"])
    if abs(lv["life_hours"] - 3.0) > 1e-9:
        bad.append("ЖИЗНЬ %.6f, ожидалось 3.0" % lv["life_hours"])
    if level_of([], 100.0)["ls_per_basket"] is not None:
        bad.append("пустая половина дала число вместо пустоты")
    if level_of([_cyc(1, 1, 0.0, 1.0, 1.0, "x", "y")], 0.0)["ls_per_hour"] is not None:
        bad.append("нулевое окно дало ЛС/ЧАС вместо пустоты")

    # 3. ЗАНЯТО ОБРЕЗАЕТСЯ ГРАНИЦЕЙ, а не относится к половине целиком. Корзина
    #    живёт 2024-01-01..2024-01-03, половина кончается 2024-01-02: занято ровно
    #    половина суток из суток окна.
    t0 = _ep("2024-01-01T00:00:00")
    t1 = _ep("2024-01-02T00:00:00")
    cc = [_cyc(1, 1, 0.0, 1.0, 48.0, "2024-01-01T12:00:00", "2024-01-03T00:00:00")]
    got = busy_share(cc, 1, t0, t1)
    if abs(got - 0.5) > 1e-9:
        bad.append("ЗАНЯТО %.6f, ожидалось 0.5 (обрезка границей не работает)" % got)
    if abs(busy_share(cc, -1, t0, t1)) > 1e-12:
        bad.append("ЗАНЯТО посчитало чужую сторону")
    #    ВЕКТОРНЫЙ РАЗБОР ВРЕМЕНИ ОБЯЗАН СОВПАСТЬ С ПОШТУЧНЫМ - и это сверка
    #    проводки, а не подтверждение: один код есть векторная форма другого, и
    #    ловится здесь только разошедшийся разбор строки, ничего сверх.
    ann = annotate_epochs([dict(c) for c in cc])
    if _oc(ann[0]) != (_ep("2024-01-01T12:00:00"), _ep("2024-01-03T00:00:00")):
        bad.append("векторный разбор времени разошёлся с поштучным")
    if abs(busy_share(ann, 1, t0, t1) - 0.5) > 1e-9:
        bad.append("ЗАНЯТО по помеченным корзинам разошлось с непомеченными")
    nocl = annotate_epochs([_cyc(1, 1, 0.0, 1.0, 1.0, "2024-01-01T00:00:00", "")])
    if nocl[0]["_c"] is not None or busy_share(nocl, 1, t0, t1) != 0.0:
        bad.append("незакрытая корзина попала в ЗАНЯТО")

    # 4. ИНВАРИАНТ ЛОВИТ ПЕРЕСЕЧЕНИЕ. Две корзины одной стороны внахлёст.
    ov = [_cyc(1, 1, 0.0, 1.0, 1.0, "2024-01-01T00:00:00", "2024-01-05T00:00:00"),
          _cyc(1, 1, 0.0, 1.0, 1.0, "2024-01-03T00:00:00", "2024-01-06T00:00:00")]
    if overlaps_of(ov, 1) != (2, 1):
        bad.append("инвариант не поймал пересечение: %s" % (overlaps_of(ov, 1),))
    ok2 = [_cyc(1, 1, 0.0, 1.0, 1.0, "2024-01-01T00:00:00", "2024-01-05T00:00:00"),
           _cyc(1, 1, 0.0, 1.0, 1.0, "2024-01-05T00:00:00", "2024-01-06T00:00:00")]
    if overlaps_of(ok2, 1) != (2, 0):
        bad.append("инвариант обругал мгновенное переоткрытие")

    # 5. КАНДИДАТ БЕЗ ЧИСЛА ВЫПАДАЕТ ЦЕЛИКОМ И СЧИТАЕТСЯ.
    rr = [{"name": "ok", "a": {"x": 0.1}, "b": {"x": 0.2}},
          {"name": "half", "a": {"x": None}, "b": {"x": 0.3}}]
    pa, pb, nm, sk = pairs_of(rr, "x", "a", "b")
    if pa != [0.1] or pb != [0.2] or sk != 1 or nm != ["ok"]:
        bad.append("пары собраны неверно: %s %s skipped=%s" % (pa, pb, sk))

    # 6. СКВОЗНОЙ СЧЁТ: прибор обязан ОТЛИЧИТЬ перенос от шума. Двадцать
    #    кандидатов; у первого набора уровень на половинах одинаковый, у второго
    #    переставлен. Ожидание: rho высокая на первом, низкая на втором.
    def leg_rows(stable: bool):
        out, n = [], 20
        for i in range(n):
            la = 100.0 + 8.0 * i
            lb = la if stable else 100.0 + 8.0 * ((i * 7) % n)
            cyc_a = [_cyc(1, 4, 1.0, la, 3.0, "2023-01-0%dT00:00:00" % (i % 9 + 1),
                          "2023-01-0%dT03:00:00" % (i % 9 + 1))]
            cyc_b = [_cyc(1, 4, 1.0, lb, 3.0, "2025-01-0%dT00:00:00" % (i % 9 + 1),
                          "2025-01-0%dT03:00:00" % (i % 9 + 1))]
            ha = level_of(cyc_a, 1000.0)
            hb = level_of(cyc_b, 1000.0)
            ha["busy_share"] = 0.01 * (i + 1)
            hb["busy_share"] = 0.01 * (i + 1) if stable else 0.01 * ((i * 7) % n + 1)
            ha["ipf"] = hb["ipf"] = float(i)
            ha["income"] = hb["income"] = 1.0
            ha["floor"] = hb["floor"] = 1.0
            ha["trades"] = hb["trades"] = 1
            out.append({"name": "c%02d" % i, "mid": "2024-01-01T00:00:00",
                        "span_h": {"a": 1000.0, "b": 1000.0}, "passport": False,
                        "prof_a": depth_profile(cyc_a), "prof_b": depth_profile(cyc_b),
                        "cfg": {"lots_base_buy": 0.01 + 0.001 * i,
                                "grid_step_base_pips_buy": 5.0 + i,
                                "take_proffit_base_pips_buy": 3.0 + (i % 5)},
                        "a": ha, "b": hb})
        return out

    inv0 = {"cycles": 40, "overlaps": 0, "cards": 20}
    m_ok = measure_leg("TEST", "buy", leg_rows(True), inv0)
    m_no = measure_leg("TEST", "buy", leg_rows(False), inv0)
    s_ok = m_ok["dirs"]["вперёд"]["sig"]["ls_per_basket"]
    s_no = m_no["dirs"]["вперёд"]["sig"]["ls_per_basket"]
    if not (s_ok.get("rho", 0) > 0.9):
        bad.append("устойчивый уровень дал rho %s" % s_ok.get("rho"))
    if s_no.get("rho", 1.0) > 0.5:
        bad.append("переставленный уровень дал rho %s - прибор не отличает шум"
                   % s_no.get("rho"))
    if not (m_ok["dirs"]["вперёд"]["sig"]["busy_share"].get("rho", 0) > 0.9):
        bad.append("ЗАНЯТО не перенеслось на идеальной синтетике")
    if set(m_ok["dirs"]) != {"вперёд", "назад"}:
        bad.append("посчитана не обе стороны разреза: %s" % sorted(m_ok["dirs"]))

    # 7. МОДЕЛЬ ГЕОМЕТРИИ: точная функция полей предсказывается на ОТЛОЖЕННЫХ
    #    кандидатах, шум - нет. Без второй половины проверки первая ничего не
    #    доказывает: МНК с шестью признаками на двадцати точках подгонится подо
    #    что угодно ВНУТРИ обучения.
    n = 40
    xg = np.vstack([np.linspace(0.5, 2.0, n),
                    np.linspace(-1.0, 1.0, n)[::-1]]).T
    yg = 3.0 * xg[:, 0] - 2.0 * xg[:, 1] + 1.0
    got = kfold_predict(xg, yg)
    if got["rho"] is None or got["rho"] < 0.95 or got["r2"] < 0.95:
        bad.append("точная линейная цель не восстановлена: %s" % got)
    rng = np.random.RandomState(7)
    noise = kfold_predict(xg, rng.normal(size=n))
    if noise["rho"] is not None and abs(noise["rho"]) > 0.6:
        bad.append("шум предсказан с rho %s - модель переобучается молча"
                   % noise["rho"])

    # 8. ПОЛЕ ОПЫТА: рука МИН-ЭКСП обязана взять НИЖНИЙ конец, МАКС-ЭКСП верхний,
    #    случайная рука - быть между ними, а разность с контролем считаться по
    #    судебной половине. Сорок кандидатов: руки по десять, как в деле.
    vv = []
    for i in range(40):
        vv.append({"name": "c%02d" % i, "passport": False,
                   "a": {"ls_per_basket": 100.0 + i, "ls_per_hour": 1.0 + i,
                         "income": 0.0, "floor": 1.0, "ipf": 0.0, "trades": 1},
                   "b": {"ls_per_basket": 100.0 + i, "ls_per_hour": 1.0 + i,
                         "income": float(i), "floor": 1.0, "ipf": float(i),
                         "trades": 1}})
    ab = arms_block(vv, "a", "b")
    if not ab or abs(ab["МИН-ЭКСП"]["ls_sel"] - 105.0) > 1e-9:
        bad.append("МИН-ЭКСП взяла не нижний конец: %s"
                   % (ab.get("МИН-ЭКСП", {}).get("ls_sel")))
    if abs(ab["МАКС-ЭКСП"]["ls_sel"] - 135.0) > 1e-9:
        bad.append("МАКС-ЭКСП взяла не верхний конец: %s"
                   % ab["МАКС-ЭКСП"]["ls_sel"])
    if not (ab["МИН-ЭКСП"]["vs_ctrl_ipf"] < 0 < ab["МАКС-ЭКСП"]["vs_ctrl_ipf"]):
        bad.append("разность с контролем посчитана неверно: мин %s, макс %s"
                   % (ab["МИН-ЭКСП"]["vs_ctrl_ipf"], ab["МАКС-ЭКСП"]["vs_ctrl_ipf"]))
    if abs(ab["СЛУЧАЙ"]["vs_ctrl_ipf"]) > 1e-12 or ab["ВЕСЬ ПУЛ"]["n"] != 40:
        bad.append("контроль не равен сам себе или пул собран не весь")
    if arms_block(vv[:12], "a", "b") != {}:
        bad.append("поле опыта собралось там, где кандидатов меньше трёх рук")

    txt = render([m_ok], 0)
    for must in ("ГРАНИЦА КОРПУСА", "ИНВАРИАНТ", "ГЕОМЕТРИЯ", "СВОД"):
        if must not in txt:
            bad.append("отчёт собрался без раздела %s" % must)

    # 9. ПАСПОРТ ПОЛОВИНЫ НЕ ВИДИТ СУДЕБНУЮ ПОЛОВИНУ (27.09). Корзина, открытая в A и
    #    закрытая в B, для A открыта на срезе с возрастом до края; корзина из B в A не
    #    попадает; стоп-аут в B для A не существует, для B - существует.
    lo, md, hi = _ep("2023-01-01T00:00:00"), _ep("2024-01-01T00:00:00"), _ep("2025-01-01T00:00:00")
    cyh = annotate_epochs([
        {"direction": 1, "open_time": "2023-03-01T00:00:00", "close_time": "2023-03-02T00:00:00",
         "closed": True, "lifetime_hours": 24.0},
        {"direction": -1, "open_time": "2023-12-01T00:00:00", "close_time": "2024-02-01T00:00:00",
         "closed": True, "lifetime_hours": 62 * 24.0},
        {"direction": 1, "open_time": "2024-05-01T00:00:00", "close_time": "2024-05-02T00:00:00",
         "closed": True, "lifetime_hours": 24.0}])
    card_h = {"window": ["2023-01-01", "2025-01-01"],
              "payload": {"metrics": {"stopped_out_at": "2024-06-01T00:00:00"},
                          "stop_out": {"outcome": {"stopped_out": True}}}}
    va = half_view(card_h, cyh, lo, md)
    vb = half_view(card_h, cyh, md, hi)
    ca = va["payload"]["cycles"]
    if len(ca) != 2 or ca[1]["closed"] or abs(ca[1]["lifetime_hours"] - 31 * 24.0) > 1e-6:
        bad.append("паспорт половины A видит закрытие в B: %r" % (ca,))
    if len(vb["payload"]["cycles"]) != 1 or va["window"] != ["2023-01-01", "2024-01-01"]:
        bad.append("паспорт половины B взял чужие корзины или окно")
    if va["payload"]["stop_out"]["outcome"]["stopped_out"] or not vb["payload"]["stop_out"]["outcome"]["stopped_out"]:
        bad.append("стоп-аут половины B протёк в половину A или потерялся в B")

    if bad:
        print("САМОПРОВЕРКА T-363: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА T-363: 9 проверок пройдено (паспорт половины без судебной половины, резак по времени, арифметика "
          "уровня, обрезка ЗАНЯТО границей, инвариант одной корзины, выпадение "
          "кандидата, сквозной счёт отличает перенос от шума, модель геометрии "
          "не выдаёт шум за предсказание, поле опыта берёт концы и контроль)")
    return 0


# --------------------------------------------------------------------- вход --

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="карточек на ногу (0 - все)")
    ap.add_argument("--symbol", action="append", help="только эти ноги")
    ap.add_argument("--no-gate", action="store_true", help="не считать ворота")
    ap.add_argument("--from-json", default="", help="перерисовать отчёт по JSON")
    ap.add_argument("--out", default="docs/reports/T363_exposure_transfer.txt")
    ap.add_argument("--json", default="docs/reports/T363_exposure_transfer.json")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()

    want = {s.upper() for s in (a.symbol or [])}
    legs = []
    if a.from_json:
        src = (a.from_json if os.path.isabs(a.from_json)
               else os.path.join(ROOT, a.from_json))
        d = json.load(io.open(src, encoding="utf-8"))
        legs = [lg for lg in d["legs"] if not want or lg["symbol"] in want]
        a.limit = d.get("limit", 0)
        print("[T-363] перерисовка по %s: ног %d" % (a.from_json, len(legs)),
              flush=True)
    for sym, side, path in ([] if a.from_json else LEGS):
        if want and sym not in want:
            continue
        if not os.path.isdir(os.path.join(ROOT, path)):
            print("[T-363] нет каталога %s - нога пропущена" % path, flush=True)
            continue
        rows, inv = read_leg(sym, side, path, a.limit, gate=not a.no_gate)
        if len(rows) < 4:
            print("[T-363] %s: карточек с циклами %d - мало для меры"
                  % (sym, len(rows)), flush=True)
            continue
        legs.append(measure_leg(sym, side, rows, inv))
        print("[T-363] %s: карточек %d, корзин %d, пересечений %d"
              % (sym, len(rows), inv["cycles"], inv["overlaps"]), flush=True)
    if not legs:
        print("[T-363] ни одной ноги не посчитано")
        return 1
    txt = render(legs, a.limit)
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    jp = a.json if os.path.isabs(a.json) else os.path.join(ROOT, a.json)
    io.open(jp, "w", encoding="utf-8", newline=chr(10)).write(
        json.dumps({"limit": a.limit, "legs": legs}, ensure_ascii=False, indent=1))
    print(txt, end="")
    print("[T-363] записано %s и %s" % (a.out, a.json))
    return 0


if __name__ == "__main__":
    sys.exit(main())
