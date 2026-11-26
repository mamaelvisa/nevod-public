# -*- coding: utf-8 -*-
"""КАКОЕ КОЛЕНО СНИМАТЬ, ЕСЛИ ЦЕЛЬ - ПРИБЛИЗИТЬ БЕЗУБЫТОК, А НЕ СНЯТЬ ЛОТ.

ЗАЧЕМ ЗАВЕДЁН (T-357, 19.09.2026, вопрос оператора). Кампания T-351 снимала
ТОЛЬКО самые глубокие колена. Довод переписи лестницы был верен для ОДНОЙ цели:
на плоском хвосте мартингейла глубокие колена равны по лоту, а самое глубокое
ближе всех к рынку, значит оно снимает столько же лота дешевле всех. Но у
рычага есть вторая цель - ПРИБЛИЗИТЬ ФИНИШ, - и для неё порядок обратный, и её
никто не считал.

АРИФМЕТИКА, КОТОРУЮ ПРИБОР СЧИТАЕТ. Безубыток корзины в движке - это
лотовзвешенная средняя цена входа: engine/take_profit.py:129-132, ветка
tp_avg, base = sum(price_i * lot_i) / sum(lot_i). Значит снятие подмножества S
двигает безубыток РОВНО на

    shift = w / (W - w) * (BE_full - p_S),

где W - весь лот корзины, w - лот снятого, p_S - лотовзвешенная цена снятого.
Знак задаётся ОДНИМ сравнением: цена снятого против безубытка корзины. Для
покупки колено 1 стоит выше всех, колено D - ниже всех.

ЧТО СЧИТАЕТСЯ ДЛЯ КАЖДОГО СПОСОБА ВЫБОРА (самые глубокие k, самые мелкие k,
k из середины):
    (а) доля лота корзины, которую снимаем;
    (б) доля ЦЕНОВОГО убытка корзины, которую фиксируем в момент снятия
        (цена берётся на уровне последнего колена - полная просадка);
    (в) сдвиг безубытка ОСТАТКА в пипсах; ПОЛОЖИТЕЛЬНЫЙ = от рынка = хуже;
    (г) пипсов приближения безубытка на доллар зафиксированного убытка.

ЛОВУШКА ИМЁН (T-321) закрыта тем, что лестница строится не из руками
собранного словаря, а через SupervisorConfig(**config).static_engine_settings(),
то есть тем же переходом конфиг -> движковые поля, которым ходит воркер:
mult_start_base_<side> -> multi_lots_level1 и так далее. Самопроверка это
пиннит.

    python -X utf8 scripts/t357_knee_geometry.py --self-test
    python -X utf8 scripts/t357_knee_geometry.py
    python -X utf8 scripts/t357_knee_geometry.py --symbol AUDCAD --side buy --depth 10
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
KS = (1, 2, 3)
# доли лото-секунд, по которым выбираются глубины для таблицы - то же правило,
# что в t351_depth_census: структурный признак корзины, не её доход, поэтому
# предварительная проверка ранжирования сюда не нужна.
DEPTH_SHARES = (0.50, 0.75)


# ---------------------------------------------------------------------------
# 1. лестница
# ---------------------------------------------------------------------------

def build_settings(cfg_dict: dict, symbol: str, side: str):
    """EngineSettings стороны - ТЕМ ЖЕ переходом, которым ходит воркер.

    Руками словарь полей здесь не собирается намеренно: именно на этом стыке
    (mult_start_base_buy в конфиге против multi_lots_level1 в классе движка)
    сгорел первый пересчёт переписи лестницы 18.09.
    """
    from python_bridge.config import SupervisorConfig
    raw = dict(cfg_dict)
    raw.setdefault("symbol", symbol)
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    cfg = SupervisorConfig(**{k: v for k, v in raw.items() if k in names})
    return cfg, cfg.static_engine_settings(side, None)


def normalize_lot(lot: float, lot_exp: int) -> float:
    """NormalizeDouble движка (tick_core._normalize_lot): половина ОТ нуля."""
    import math
    scale = 10 ** int(lot_exp)
    return math.floor(lot * scale + 0.5) / scale


def ladder(settings, base_lot: float, cap_coef: float, depth: int) -> list:
    """[{level, lot, dist_pips}] - лестница как её строит движок.

    dist_pips(1) = 0; расстояние от колена lvl-1 до lvl равно
    grid_step_pips(settings, lvl) - это НЕ шаг предыдущего колена:
    tick_core:3179 берёт шаг по _next_level(), то есть по номеру НОВОГО
    колена. Лот: min(мартингейл, кап-коэффициент x базовый лот), округление
    один раз в конце.
    """
    from python_bridge.engine import tiers as engine_tiers
    if depth <= 0:
        return []
    rows, dist = [], 0.0
    for lvl in range(1, int(depth) + 1):
        if lvl > 1:
            dist += float(engine_tiers.grid_step_pips(settings, lvl))
        lot = base_lot * float(engine_tiers.lot_multiplier(settings, lvl))
        if cap_coef:
            lot = min(lot, cap_coef * base_lot)
        rows.append({"level": lvl, "lot": normalize_lot(lot, settings.lot_exp),
                     "dist_pips": dist})
    return rows


# ---------------------------------------------------------------------------
# 2. метрики снятия
# ---------------------------------------------------------------------------

def tp_at(settings, order_count: int) -> int:
    """Ярусная надбавка тейка над безубытком при таком числе ордеров."""
    from python_bridge.engine import tiers as engine_tiers
    return int(engine_tiers.tp_pips(settings, max(int(order_count), 1)))


def next_step_pips(settings, depth: int) -> float:
    """Шаг, на котором открылось бы колено depth+1."""
    from python_bridge.engine import tiers as engine_tiers
    if depth <= 0:
        return 0.0
    return float(engine_tiers.grid_step_pips(settings, int(depth) + 1))


def basket_state(rows: list) -> dict:
    """Состояние корзины при цене НА УРОВНЕ последнего колена (полная просадка).

    loss_lotpips - ценовой убыток в лото-пипсах (лот x пипсы); be_pips -
    расстояние безубытка от рынка в пипсах, оно же loss_lotpips / лот.
    """
    if not rows:
        return {"W": 0.0, "loss_lotpips": 0.0, "be_pips": 0.0, "reach_pips": 0.0}
    reach = rows[-1]["dist_pips"]
    W = sum(r["lot"] for r in rows)
    loss = sum(r["lot"] * (reach - r["dist_pips"]) for r in rows)
    return {"W": W, "loss_lotpips": loss,
            "be_pips": (loss / W) if W else 0.0, "reach_pips": reach}


def above_breakeven(rows: list) -> list:
    """Индексы колен, стоящих ДАЛЬШЕ от рынка, чем безубыток корзины.

    Ровно это множество и задаёт знак: снятие подмножества двигает безубыток
    К РЫНКУ тогда и только тогда, когда лотовзвешенная цена снятого дальше от
    рынка, чем сам безубыток. Список НЕ публикуется - он пересчитывается в
    момент решения из самой корзины.
    """
    st = basket_state(rows)
    reach = rows[-1]["dist_pips"] if rows else 0.0
    return [i for i, x in enumerate(rows)
            if (reach - x["dist_pips"]) > st["be_pips"]]


def pick(rows: list, mode: str, k: int) -> list:
    """Индексы (0-based) снимаемых колен. deep - самые глубокие, shallow -
    самые мелкие, mid - k подряд из середины лестницы, above - ВСЕ колена выше
    безубытка (k не смотрится), heavy - k самых тяжёлых по лоту среди тех, что
    выше безубытка."""
    n = len(rows)
    if n <= 0:
        return []
    if mode == "above":
        return above_breakeven(rows)
    if mode == "heavy":
        av = above_breakeven(rows)
        return sorted(sorted(av, key=lambda i: (-rows[i]["lot"], i))[:max(k, 0)])
    if k <= 0 or k > n:
        return []
    if mode == "deep":
        return list(range(n - k, n))
    if mode == "shallow":
        return list(range(0, k))
    if mode == "mid":
        start = (n - k) // 2
        return list(range(start, start + k))
    raise ValueError("неизвестный способ выбора: %s" % mode)


def cut_metrics(rows: list, idx: list, usd_per_pip_per_lot: float,
                extra_pips: float = 0.0) -> dict:
    """(а) доля лота, (б) доля ценового убытка, (в) сдвиг безубытка в пипсах,
    (г) пипсов приближения на доллар.

    extra_pips - насколько цена стоит ГЛУБЖЕ последнего колена. При нуле это
    предписанный момент "полная просадка, цена на уровне последнего колена";
    при step(D+1) это момент, в который рычаг T-351 и срабатывает - вместо
    открытия следующего колена. СДВИГ БЕЗУБЫТКА ОТ ЭТОГО НЕ ЗАВИСИТ (цена
    входит в обе средние одинаково и сокращается), а доля убытка и цена в
    долларах - зависят.

    Остаток ПУСТОЙ (сняли всё) - это не частичный выход, а катапульта:
    безубытка у остатка нет, поле be_shift_pips = None, и звонок об этом
    честнее, чем ноль."""
    st = basket_state(rows)
    if not rows or not idx:
        return {"share_lot": 0.0, "share_loss": 0.0, "be_shift_pips": 0.0,
                "loss_usd": 0.0, "pips_per_usd": None, "be_before": st["be_pips"],
                "be_after": st["be_pips"], "approach_share": 0.0, "ratio": None}
    mkt = rows[-1]["dist_pips"] + float(extra_pips)
    W = st["W"]
    w = sum(rows[i]["lot"] for i in idx)
    be_before = sum(r["lot"] * (mkt - r["dist_pips"]) for r in rows) / W
    loss_all = be_before * W
    loss_cut = sum(rows[i]["lot"] * (mkt - rows[i]["dist_pips"]) for i in idx)
    rest = [r for j, r in enumerate(rows) if j not in set(idx)]
    if not rest:
        be_after = None
        shift = None
    else:
        Wr = sum(r["lot"] for r in rest)
        be_after = sum(r["lot"] * (mkt - r["dist_pips"]) for r in rest) / Wr
        shift = be_after - be_before
    loss_usd = loss_cut * usd_per_pip_per_lot
    ppu = None
    if shift is not None and loss_usd > 0:
        ppu = (-shift) / loss_usd
    share_loss = (loss_cut / loss_all) if loss_all else 0.0
    appr = (-shift / be_before) if (shift is not None and be_before) else None
    ratio = (appr / share_loss) if (appr is not None and share_loss) else None
    return {"share_lot": (w / W) if W else 0.0,
            "share_loss": share_loss,
            "be_shift_pips": shift, "loss_usd": loss_usd, "pips_per_usd": ppu,
            "be_before": be_before, "be_after": be_after,
            "approach_share": appr, "ratio": ratio}


# ---------------------------------------------------------------------------
# 3. глубины из карточки чемпиона
# ---------------------------------------------------------------------------

def depth_weights(cycles: list, direction: int) -> dict:
    """{глубина: (корзин, лото-секунд)} по одной стороне."""
    out = collections.defaultdict(lambda: [0, 0.0])
    for c in cycles:
        if int(c.get("direction") or 0) != direction:
            continue
        lv = int(c.get("levels") or 0)
        if lv <= 0:
            continue
        out[lv][0] += 1
        out[lv][1] += float(c.get("lot_seconds") or 0.0)
    return {k: tuple(v) for k, v in out.items()}


def depths_to_show(dw: dict, shares=DEPTH_SHARES) -> list:
    """Глубины для таблицы: самая глубокая из реально встреченных плюс точки
    правила "самая большая глубина, от которой корзины несут не меньше доли X
    всех лото-секунд стороны". Правило то же, что у переписи глубины."""
    if not dw:
        return []
    total = sum(v[1] for v in dw.values())
    out = [max(dw)]
    if total > 0:
        for x in shares:
            best = None
            for k in sorted(dw):
                tail = sum(v[1] for lv, v in dw.items() if lv >= k)
                if tail >= x * total:
                    best = k
            if best is not None and best >= 2 and best not in out:
                out.append(best)
    return sorted(d for d in out if d >= 2)


# ---------------------------------------------------------------------------
# 4. сборка
# ---------------------------------------------------------------------------

def leg_rows(symbol: str, sides=("buy", "sell"), depths_override=None) -> list:
    from champions import champion_card
    from python_bridge.catalog import cardfile
    from python_bridge import symbol_spec, tick_cache
    card = cardfile.read_json(champion_card(symbol))
    cfg_dict = card.get("config") or {}
    tr = ((card.get("test_runs") or [{}])[0]) or {}
    cycles = tr.get("cycles") or []
    pip = float(tick_cache.load_pip_size(symbol))
    usd_pip = float(symbol_spec.load(symbol).usd_per_unit_per_lot) * pip
    out = []
    for side in sides:
        cfg, st = build_settings(cfg_dict, symbol, side)
        base_lot = float(getattr(cfg, "lots_base_%s" % side))
        cap = float(getattr(cfg, "max_lot_base_%s" % side))
        dw = depth_weights(cycles, 1 if side == "buy" else -1)
        depths = depths_override if depths_override else depths_to_show(dw)
        for D in depths:
            rows = ladder(st, base_lot, cap, D)
            # момент, в который рычаг T-351 и срабатывает: цена дошла туда, где
            # открылось бы колено D+1. Формула яруса определена и за потолком
            # max_open_orders, но колена там уже нет - это оценка момента, а не
            # утверждение о существующем колене.
            nxt = float(next_step_pips(st, D))
            cuts, cuts_next = {}, {}
            for mode in ("deep", "shallow", "mid", "heavy", "above"):
                for k in KS:
                    if k >= D:
                        continue
                    if mode == "above" and k != 1:
                        continue          # "все выше безубытка" - одна рука
                    sel = pick(rows, mode, k)
                    if not sel or len(sel) >= D:
                        continue
                    n_cut = len(sel)      # для above/heavy размер задаёт правило
                    m = cut_metrics(rows, sel, usd_pip)
                    # ФИНИШ - ЭТО НЕ БЕЗУБЫТОК. Тейк стоит на безубытке плюс
                    # ярусная надбавка, а надбавка считается по ЧИСЛУ ордеров
                    # (tick_core:849 order_count), которое снятие уменьшает.
                    # У трёх ног из пяти надбавка убывает с глубиной, и у двух
                    # она на большой глубине ОТРИЦАТЕЛЬНА - тейк заходит внутрь
                    # безубытка. Складывать обязательно, иначе ответ про финиш
                    # неверен на величину этой надбавки.
                    m["tp_delta_pips"] = float(tp_at(st, D - n_cut) - tp_at(st, D))
                    m["finish_shift_pips"] = (None if m["be_shift_pips"] is None
                                              else m["be_shift_pips"] + m["tp_delta_pips"])
                    m["knees"] = [i + 1 for i in sel]
                    cuts[(mode, k)] = m
                    cuts_next[(mode, k)] = cut_metrics(rows, sel, usd_pip, nxt)
            out.append({"symbol": symbol, "side": side, "depth": D,
                        "baskets": dw.get(D, (0, 0.0))[0],
                        "lot_seconds": dw.get(D, (0, 0.0))[1],
                        "usd_per_pip_per_lot": usd_pip, "next_step_pips": nxt,
                        "tp_pips_at_depth": tp_at(st, D),
                        "at_ceiling": D >= int(getattr(cfg, "max_open_orders_base_%s" % side)),
                        "ladder": rows, "state": basket_state(rows),
                        "cuts": cuts, "cuts_next": cuts_next})
    return out


MODE_RU = {"deep": "глубокие", "shallow": "мелкие  ", "mid": "середина",
           "heavy": "тяжёлые ", "above": "ВЫШЕ Б/У"}


def render(all_rows: list) -> str:
    L = ["КАКОЕ КОЛЕНО СНИМАТЬ: ГЕОМЕТРИЯ ОБЕИХ ЦЕЛЕЙ РЫЧАГА", "",
         "Считано по лестнице действующего чемпиона каждой ноги, без единого прогона.",
         "Корзина взята в ПОЛНОЙ просадке: цена стоит на уровне последнего колена.",
         "Сдвиг безубытка ПОЛОЖИТЕЛЬНЫЙ = безубыток ушёл ОТ рынка = закрывать труднее.",
         "Колонка 'обмен' = (на сколько процентов приблизился безубыток) делить на",
         "(сколько процентов ценового убытка зафиксировали). Арифметика запрещает ей",
         "быть больше 1.00 - доказательство в отчёте T357_which_knee.txt.",
         ""]
    for r in all_rows:
        st = r["state"]
        tp_now = r.get("tp_pips_at_depth", 0)
        lots = ", ".join("%.2f" % x["lot"] for x in r["ladder"])
        L += ["", "=== %s %s, глубина %d (корзин такой глубины %d) ==="
              % (r["symbol"], r["side"], r["depth"], r["baskets"]),
              "  лоты по коленам: %s   (весь лот %.2f)" % (lots, st["W"]),
              "  размах лестницы %.1f пипса, безубыток стоит в %.1f пипса от рынка,"
              % (st["reach_pips"], st["be_pips"]),
              "  ценовой убыток корзины %.2f (пипс на лот %.4f)"
              % (st["loss_lotpips"] * r["usd_per_pip_per_lot"], r["usd_per_pip_per_lot"]),
              "  тейк стоит на %+d пипса над безубытком (надбавка по числу ордеров)"
              % tp_now,
              "  способ    k  доля лота доля убытка   убыток  сдвиг б/у сдвиг финиша пипс/$  обмен",
              "  " + "-" * 82]
        for mode in ("deep", "mid", "shallow", "heavy", "above"):
            for k in KS:
                m = r["cuts"].get((mode, k))
                if m is None:
                    continue
                sh = m["be_shift_pips"]
                fin = m.get("finish_shift_pips")
                ppu = m["pips_per_usd"]
                rat = m["ratio"]
                L.append("  %s %2d %9.1f%% %10.1f%% %8.2f %10s %12s %7s %6s  %s"
                         % (MODE_RU[mode], len(m.get("knees") or []),
                            100.0 * m["share_lot"],
                            100.0 * m["share_loss"], m["loss_usd"],
                            ("%+.2f" % sh) if sh is not None else "нет остатка",
                            ("%+.2f" % fin) if fin is not None else "-",
                            ("%+.4f" % ppu) if ppu is not None else "-",
                            ("%.2f" % rat) if rat is not None else "-",
                            "+".join(str(x) for x in (m.get("knees") or []))))
        d1 = r["cuts_next"].get(("deep", 1))
        s1 = r["cuts_next"].get(("shallow", 1))
        if d1 and s1:
            L += ["  ТОТ ЖЕ РАСЧЁТ НА ШАГ ГЛУБЖЕ (+%.0f пипсов - момент, в который рычаг "
                  "T-351 и срабатывает%s):" % (r["next_step_pips"],
                                               ", колено за потолком" if r["at_ceiling"] else ""),
                  "    глубокое 1: убыток %.2f (%.1f%% ценового), сдвиг б/у %+.2f - ТОТ ЖЕ"
                  % (d1["loss_usd"], 100.0 * d1["share_loss"], d1["be_shift_pips"]),
                  "    мелкое   1: убыток %.2f (%.1f%% ценового), сдвиг б/у %+.2f - ТОТ ЖЕ"
                  % (s1["loss_usd"], 100.0 * s1["share_loss"], s1["be_shift_pips"])]
    L += summary(all_rows)
    return chr(10).join(L) + chr(10)


def summary(all_rows: list) -> list:
    """Свод по САМОЙ ГЛУБОКОЙ реально встреченной корзине каждой стороны - там,
    где рычаг и должен работать."""
    best = {}
    for r in all_rows:
        key = (r["symbol"], r["side"])
        if key not in best or r["depth"] > best[key]["depth"]:
            best[key] = r
    L = ["", "", "=" * 78,
         "СВОД: САМАЯ ГЛУБОКАЯ РЕАЛЬНО ВСТРЕЧЕННАЯ КОРЗИНА КАЖДОЙ СТОРОНЫ",
         "=" * 78,
         "'финиш' - на сколько пипсов тейк стоит от рынка ДО снятия (безубыток",
         "плюс ярусная надбавка). Дальше - сдвиг от снятия одного САМОГО ГЛУБОКОГО",
         "колена (это и есть рычаг T-351) и от снятия трёх САМЫХ МЕЛКИХ: отдельно",
         "сдвиг безубытка и сдвиг финиша, который равен ему плюс изменение надбавки.",
         "'цена' - доля ценового убытка корзины, зафиксированная снятием трёх мелких.",
         "",
         "  нога  стор  D  финиш   глуб.1: б/у  финиш   мелк.3: б/у  финиш  цена(%)  обмен",
         "  " + "-" * 78]
    for (sym, side), r in sorted(best.items()):
        d1 = r["cuts"].get(("deep", 1))
        s3 = r["cuts"].get(("shallow", 3))
        be = r["state"]["be_pips"]
        if not d1 or not s3 or not be:
            continue
        fin = be + r.get("tp_pips_at_depth", 0)
        L.append("  %-6s %-4s %2d %6.1f  %+7.1f %+7.1f  %+8.1f %+7.1f %7.1f%% %6.2f"
                 % (sym, side, r["depth"], fin,
                    d1["be_shift_pips"], d1["finish_shift_pips"],
                    s3["be_shift_pips"], s3["finish_shift_pips"],
                    100.0 * s3["share_loss"], s3["ratio"]))
    return L


# ---------------------------------------------------------------------------
# 5. самопроверка
# ---------------------------------------------------------------------------

def self_test() -> int:
    bad = []

    # 1. СИММЕТРИЧНАЯ ЛЕСТНИЦА: равные лоты, равные шаги. Снятие ПЕРВОГО и
    #    ПОСЛЕДНЕГО колена обязано дать сдвиг безубытка РАЗНОГО ЗНАКА - это и
    #    есть весь вопрос оператора, и он пиннится тут.
    sym = [{"level": i + 1, "lot": 0.10, "dist_pips": 10.0 * i} for i in range(5)]
    first = cut_metrics(sym, pick(sym, "shallow", 1), 10.0)
    last = cut_metrics(sym, pick(sym, "deep", 1), 10.0)
    if not (first["be_shift_pips"] < 0 < last["be_shift_pips"]):
        bad.append("на симметричной лестнице знаки не разошлись: первое %s, последнее %s"
                   % (first["be_shift_pips"], last["be_shift_pips"]))
    if abs(abs(first["be_shift_pips"]) - abs(last["be_shift_pips"])) > 1e-9:
        bad.append("симметрия нарушена: |%s| против |%s|"
                   % (first["be_shift_pips"], last["be_shift_pips"]))
    # середина симметричной лестницы безубыток не двигает вовсе
    mid = cut_metrics(sym, pick(sym, "mid", 1), 10.0)
    if abs(mid["be_shift_pips"]) > 1e-9:
        bad.append("середина симметричной лестницы сдвинула безубыток на %s"
                   % mid["be_shift_pips"])

    # 2. ПУСТОЙ ВХОД НЕ РОНЯЕТ ПРИБОР
    try:
        if basket_state([])["W"] != 0.0 or pick([], "deep", 1) != []:
            bad.append("пустая лестница не отдала пустоту")
        e = cut_metrics([], [], 10.0)
        if e["be_shift_pips"] != 0.0 or e["pips_per_usd"] is not None:
            bad.append("пустой вход дал не нейтральный ответ: %s" % e)
        if depths_to_show({}) != [] or depth_weights([], 1) != {}:
            bad.append("пустая карточка не отдала пустоту")
    except Exception as exc:                                # noqa: BLE001
        bad.append("пустой вход уронил прибор: %r" % (exc,))

    # 3. ЗАКРЫТАЯ ФОРМА сходится с прямым пересчётом: shift = w/(W-w)*(BE-p_S).
    #    Лестница НЕсимметричная - иначе проверка пройдёт на нулях.
    lad = [{"level": 1, "lot": 0.01, "dist_pips": 0.0},
           {"level": 2, "lot": 0.02, "dist_pips": 14.0},
           {"level": 3, "lot": 0.05, "dist_pips": 30.0},
           {"level": 4, "lot": 0.09, "dist_pips": 48.0}]
    reach = lad[-1]["dist_pips"]
    for mode in ("deep", "shallow", "mid"):
        idx = pick(lad, mode, 2)
        m = cut_metrics(lad, idx, 7.0)
        W = sum(x["lot"] for x in lad)
        w = sum(lad[i]["lot"] for i in idx)
        be = sum(x["lot"] * (reach - x["dist_pips"]) for x in lad) / W
        p_s = sum(lad[i]["lot"] * (reach - lad[i]["dist_pips"]) for i in idx) / w
        closed = w / (W - w) * (be - p_s)     # в координате "пипсов ОТ рынка"
        if abs(closed - m["be_shift_pips"]) > 1e-9:
            bad.append("%s: закрытая форма %.9f против пересчёта %.9f"
                       % (mode, closed, m["be_shift_pips"]))

    # 4. СНЯТИЕ ВСЕГО - это катапульта, а не частичный выход: остатка нет,
    #    сдвиг обязан быть None, а не ноль (ноль читался бы как "не двинулся").
    allcut = cut_metrics(lad, [0, 1, 2, 3], 7.0)
    if allcut["be_shift_pips"] is not None or allcut["pips_per_usd"] is not None:
        bad.append("снятие всей лестницы отдало сдвиг %s вместо None"
                   % allcut["be_shift_pips"])

    # 5. СДВИГ БЕЗУБЫТКА НЕ ЗАВИСИТ ОТ ЦЕНЫ. Цена входит в обе средние
    #    одинаково и сокращается; если это когда-нибудь перестанет быть так,
    #    значит в формулу пролезла цена, и вывод отчёта рассыплется.
    for mode in ("deep", "shallow", "mid"):
        idx = pick(lad, mode, 2)
        a = cut_metrics(lad, idx, 7.0, 0.0)["be_shift_pips"]
        b = cut_metrics(lad, idx, 7.0, 137.0)["be_shift_pips"]
        if abs(a - b) > 1e-9:
            bad.append("%s: сдвиг б/у поехал от цены: %.9f против %.9f" % (mode, a, b))

    # 6. ОБМЕН НЕ БЫВАЕТ ЛУЧШЕ ЕДИНИЦЫ. Доля приближения безубытка никогда не
    #    больше доли зафиксированного убытка - это и есть главный запрет
    #    отчёта, и он пиннится перебором ВСЕХ подмножеств четырёх колен.
    import itertools
    for rsz in range(1, 4):
        for idx in itertools.combinations(range(4), rsz):
            m = cut_metrics(lad, list(idx), 7.0, 11.0)
            if m["ratio"] is not None and m["ratio"] > 1.0 + 1e-9:
                bad.append("подмножество %s дало обмен %.4f > 1" % (idx, m["ratio"]))

    # 7. ЛОВУШКА ИМЁН T-321 ПРИКОЛОЧЕНА: конфиг зовёт ярус mult_start_base_buy,
    #    класс движка - multi_lots_level1. Переход обязан их связать; если
    #    однажды он сломается, лестница поедет в ноль молча.
    try:
        _cfg, st = build_settings({"mult_start_base_buy": 4,
                                   "multi_lots_factor_base_buy": 2.0,
                                   "max_lot_base_buy": 8.0, "lots_base_buy": 0.01,
                                   "grid_step_base_pips_buy": 14}, "AUDCAD", "buy")
        if st.multi_lots_level1 != 4 or abs(st.multi_lots_factor - 2.0) > 1e-9:
            bad.append("переход конфиг->движок потерял ярус: level1=%s factor=%s"
                       % (st.multi_lots_level1, st.multi_lots_factor))
        lad2 = ladder(st, 0.01, 8.0, 8)
        if len({round(x["lot"], 4) for x in lad2}) < 2:
            bad.append("лестница вышла плоской с первого колена - признак нулевого яруса")
        if abs(max(x["lot"] for x in lad2) - 0.08) > 1e-9:
            bad.append("коэффициентный кап прочтён как абсолютный лот: потолок %s"
                       % max(x["lot"] for x in lad2))
    except Exception as exc:                                # noqa: BLE001
        bad.append("переход конфиг->движок упал: %r" % (exc,))

    if bad:
        print("САМОПРОВЕРКА t357_knee_geometry: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t357_knee_geometry: OK (знаки расходятся на симметричной "
          "лестнице, пустой вход не роняет, закрытая форма сходится, кап "
          "коэффициентный, ловушка имён закрыта)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", action="append")
    ap.add_argument("--side", action="append", choices=("buy", "sell"))
    ap.add_argument("--depth", type=int, action="append",
                    help="считать на этой глубине вместо глубин из карточки")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T357_knee_geometry.txt"))
    ap.add_argument("--json", default=os.path.join(ROOT, "docs", "reports",
                                                   "T357_knee_geometry.json"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    sides = tuple(a.side) if a.side else ("buy", "sell")
    rows = []
    for sym in (a.symbol or list(LEGS)):
        try:
            rows += leg_rows(sym, sides, a.depth)
        except Exception as exc:                            # noqa: BLE001
            print("[t357] %s: пропущен (%s)" % (sym, exc))
    txt = render(rows)
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    def flat(d):
        return {"%s_%d" % kk: vv for kk, vv in d.items()}
    slim = [{k: v for k, v in r.items() if k not in ("cuts", "cuts_next")} |
            {"cuts": flat(r["cuts"]), "cuts_next": flat(r["cuts_next"])} for r in rows]
    io.open(a.json, "w", encoding="utf-8", newline=chr(10)).write(
        json.dumps(slim, ensure_ascii=False, indent=1))
    print(txt, end="")
    print("записано: %s" % os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
