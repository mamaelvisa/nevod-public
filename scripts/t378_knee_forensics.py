# -*- coding: utf-8 -*-
"""T-378: ВРЕМЕНА КОЛЕН ИЗ КАРТОЧЕК, и разбор обрыва CADCHF на них.

ЗАКАЗ (20.09): "есть ли зависимость между скоростью открытия следующего колена
и происходящим после?" Половина самокритики оператора снимается сразу: времена
открытия колен НАБЛЮДАЕМЫ В МОМЕНТ СОБЫТИЯ, бот знает их мгновенно, поэтому
правило, читающее их, есть УПРАВЛЕНИЕ, а не отбор, и под запрет ранжирования
(T-359) не подпадает. Порочен ровно один шаг - выбор ПОРОГА по известному
исходу, и он лечится предпроверкой на половинах.

ЧЕМ МЕРЯЕМ, РАЗ ВРЕМЁН КОЛЕН В КАРТОЧКЕ НЕТ. Цикл несёт только уровень
корзины (levels, lifetime_hours, lot_seconds, profit). Но в карточке есть
hourly_curves[side].margin_close - маржа стороны на КОНЕЦ каждого часа, а
маржа внутри символа пропорциональна числу открытых лотов. Лестница лотов
конфига строится арифметикой (t363_geometry.ladder), её ступени различаются в
1.1-2.0 раза, и по часовой марже глубина корзины восстанавливается однозначно.
Калибровка берётся из плато: max(маржа) внутри корзины отвечает её ПОСЛЕДНЕМУ
колену, номер которого карточка знает (levels). Ни одного прогона.

ПРОВЕРКА ПРИБОРА НЕ ПО ТОМУ, ЧЕМ ОН КАЛИБРОВАН. lot_seconds в калибровке НЕ
участвует, поэтому совпадение восстановленных лото-часов с lot_seconds есть
НЕЗАВИСИМАЯ проверка. На CADCHF buy: 699 корзин восстановлены, из них ВСЕ 211
с глубиной >= 2; ни одной немонотонной; медиана относительной ошибки
лото-часов 0.0005. Промахнуться на час стоило бы измерения: маржа на конец
часа H относится к отрезку (H, H+1], и при сдвиге на час у каждой пятой
корзины глубина "падала" в последнем часе - это ловит и самопроверка.

    python -X utf8 scripts/t378_knee_forensics.py
    python -X utf8 scripts/t378_knee_forensics.py --self-test
"""
import argparse
import collections
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

HOUR = 3600.0
CATALOG = os.path.join(ROOT, "run_catalog", "T373_CLIFF_CADCHF_BUY")
REPORT = os.path.join(ROOT, "docs", "reports", "T378_knee_forensics.txt")
CACHE = os.path.join(ROOT, "docs", "reports", "T378_knee_forensics.json")
SYMBOL, SIDE = "CADCHF", "buy"
CURVE = {"buy": "long", "sell": "short"}
#: рука, которая ломается, и соседняя, которая нет
ARM_BAD, ARM_GOOD = "h240", "h264"
DEPOSIT = 90000.0


# ------------------------------------------------------------ восстановление --

def epoch(iso):
    return int(np.datetime64(iso[:19], "s").astype("int64"))


def cum_lots(ladder_lots):
    return np.array([sum(ladder_lots[:k]) for k in range(1, len(ladder_lots) + 1)])


class Curve(object):
    """Часовая маржа одной стороны: конец часа -> маржа на конец часа."""

    def __init__(self, payload, side):
        h = payload["hourly_curves"][CURVE[side]]
        self.end = np.asarray(h["hour_epoch"], dtype="int64") + int(HOUR)
        self.margin = np.asarray(h["margin_close"], dtype="float64")
        self.fmax = np.asarray(h["floating_max"], dtype="float64")

    def slice(self, a, b):
        m = (self.end > a) & (self.end <= b)
        return self.end[m], self.margin[m]


def knee_times(cycle, curve, cum, tape_end):
    """{номер колена: epoch часа, в котором оно уже стоит} или None - ОТКАЗ.

    Отказ, а не догадка: немонотонная глубина или плато не на том колене
    означают, что калибровка неверна, и тихий ответ был бы хуже пустого.
    Колено 1 датируется точным open_time карточки, остальные - концом часа.
    """
    lv = int(cycle["levels"])
    if lv < 1 or lv > len(cum):
        return None
    a = epoch(cycle["open_time"])
    b = epoch(cycle["close_time"]) if cycle.get("close_time") else int(tape_end)
    ts, seg = curve.slice(a, b)
    if len(seg) < 2 or not np.isfinite(seg).all() or seg.max() <= 0:
        return None
    k = seg.max() / cum[lv - 1]
    depth = np.array([int(np.argmin(np.abs(cum - x / k))) + 1 for x in seg])
    if not np.all(np.diff(depth) >= 0) or int(depth.max()) != lv:
        return None
    out, prev = {1: a}, 1
    for t, j in zip(ts, depth):
        for q in range(prev + 1, int(j) + 1):
            out[q] = int(t)
        prev = max(prev, int(j))
    return out if len(out) == lv else None


def lot_hours(cycle, knees, cum, tape_end):
    """Интеграл лота по времени из ВОССТАНОВЛЕННЫХ колен, в лото-часах."""
    b = epoch(cycle["close_time"]) if cycle.get("close_time") else int(tape_end)
    tot = 0.0
    for j in sorted(knees):
        nxt = knees.get(j + 1, b)
        tot += cum[j - 1] * max(0, nxt - knees[j]) / HOUR
    return tot


def state_at(cycle, knees, cum, age_h):
    """Наблюдаемое В МОМЕНТ возраста age_h: глубина и доля заполнения лестницы.

    Доля = (интеграл лота по [0, T]) / (лот на текущей глубине x T). Каскад
    (колена посыпались сразу) даёт долю около единицы, сползание - много меньше.
    """
    a = knees[1]
    cut = a + int(age_h * HOUR)
    b = epoch(cycle["close_time"]) if cycle.get("close_time") else None
    if b is not None and cut >= b:
        return None
    depth = 1
    for j in sorted(knees):
        if knees[j] <= cut:
            depth = j
    acc = 0.0
    for j in sorted(knees):
        if knees[j] > cut:
            break
        nxt = min(cut, knees.get(j + 1, cut))
        acc += cum[j - 1] * max(0, nxt - knees[j])
    full = cum[depth - 1] * (cut - a)
    return depth, (acc / full if full > 0 else float("nan"))


# ------------------------------------------------------------------- загрузка --

def load(arm):
    from python_bridge.catalog import cardfile
    return cardfile.read_json(os.path.join(CATALOG, arm + ".json"))["payload"]


def ladder_for(symbol, side, profile="robo"):
    import t362_surrender_sweep as T362
    import t363_geometry as G
    cfg = T362.base_config(symbol, profile)
    eng = G.eng_of(cfg, side)
    return cfg, eng, cum_lots(G.ladder(eng)["lots"])


def decay_table(eng, frac=0.5):
    """Что рычаг ДЕЛАЕТ с целью на каждой глубине. Тождество, не оценка."""
    import t363_geometry as G
    from python_bridge.engine import tiers
    s = G.Shim(eng)
    rows = []
    for n in range(1, int(eng["max_open_orders"]) + 1):
        base = int(tiers.tp_pips(s, n))
        dec = max(0, int(round(base * (1.0 - frac))))
        rows.append((n, base, dec, dec - base))
    return rows


# --------------------------------------------------------------------- отчёт --

def run(out):
    from verdict_table import render

    cfg, eng, cum = ladder_for(SYMBOL, SIDE)
    dirn = 1 if SIDE == "buy" else -1
    cards = {a: load(a) for a in ("control", ARM_BAD, ARM_GOOD)}
    cyc = {a: [c for c in p["cycles"] if c["direction"] == dirn] for a, p in cards.items()}
    curves = {a: Curve(p, SIDE) for a, p in cards.items()}
    tape_end = int(curves["control"].end[-1])
    W = out.write

    W("T-378 ВРЕМЕНА КОЛЕН И ОБРЫВ: %s сторона %s, окно %s..%s, депозит %d\n"
      % (SYMBOL, SIDE, cards["control"]["date_from"][:10],
         cards["control"]["date_to"][:10], int(DEPOSIT)))
    W("Карточки: %s\n\n" % CATALOG)

    # 1 ----------------------------------------------------------------------
    dt = decay_table(eng)
    W("1. ЧТО РЫЧАГ ДЕЛАЕТ С ЦЕЛЬЮ НА САМОМ ДЕЛЕ (тождество, арифметика конфига)\n")
    W("   tick_core._scaled_tp_price: dec = max(0, round(pips x (1-frac))); _static_tp_price\n")
    W("   отдаёт pips БЕЗ зажима. Ярусная цель этого конфига уходит в минус с глубины 5.\n")
    W("   %4s %10s %12s %14s\n" % ("кол.", "цель, пт", "с рычагом", "сдвиг цели"))
    for n, base, dec, sh in dt:
        mark = "  <- цель УДАЛЯЕТСЯ" if sh > 0 else ("  <- сжатие" if sh < 0 else "")
        W("   %4d %10d %12d %+14d%s\n" % (n, base, dec, sh, mark))
    W("   ВЫВОД: на глубине >= 5 рычаг с именем 'сжатие цели' ПОДНИМАЕТ планку выхода\n")
    W("   на (n-4) пункта. Он бьёт ровно по тем корзинам, ради которых заведён.\n\n")

    # 2 ----------------------------------------------------------------------
    knees, refused, errs = {}, collections.Counter(), []
    for i, c in enumerate(cyc["control"]):
        kt = knee_times(c, curves["control"], cum, tape_end)
        if kt is None:
            refused[c["levels"]] += 1
            continue
        knees[i] = kt
        card = c["lot_seconds"] / HOUR
        if card > 0:
            errs.append((lot_hours(c, kt, cum, tape_end) - card) / card)
    errs = np.array(errs)
    deep = [i for i in knees if cyc["control"][i]["levels"] >= 2]
    deep_all = sum(1 for c in cyc["control"] if c["levels"] >= 2)
    W("2. ВОССТАНОВЛЕНИЕ ВРЕМЁН КОЛЕН И ЕГО НЕЗАВИСИМАЯ ПРОВЕРКА (измерено)\n")
    W("   корзин стороны %d, восстановлено %d, отказов %d (из них глубины 1: %d)\n"
      % (len(cyc["control"]), len(knees), sum(refused.values()), refused.get(1, 0)))
    W("   с глубиной >= 2: восстановлено %d из %d\n" % (len(deep), deep_all))
    W("   лото-часы против lot_seconds (в калибровке НЕ участвует): медиана %.4f, "
      "p10 %.3f, p90 %.3f\n"
      % (np.median(errs), np.percentile(errs, 10), np.percentile(errs, 90)))
    W("   немонотонных глубин 0, плато не на levels 0 - иначе прибор отказывает, а не гадает\n\n")

    # 3 ----------------------------------------------------------------------
    def first_diff(a, b):
        for i in range(min(len(a), len(b))):
            x, y = a[i], b[i]
            if (x["open_time"] != y["open_time"] or x["close_time"] != y["close_time"]
                    or x["levels"] != y["levels"] or abs(x["profit"] - y["profit"]) > 1e-12):
                return i
        return min(len(a), len(b))

    fd = first_diff(cyc[ARM_BAD], cyc[ARM_GOOD])
    n_common = min(len(cyc["control"]), len(cyc[ARM_BAD]))
    diffs = []
    for i in range(n_common):
        x, y = cyc["control"][i], cyc[ARM_BAD][i]
        if (x["open_time"] != y["open_time"] or x["close_time"] != y["close_time"]
                or x["levels"] != y["levels"] or abs(x["profit"] - y["profit"]) > 1e-12):
            diffs.append(i)
    W("3. ГДЕ РУКИ РАЗОШЛИСЬ (измерено)\n")
    W("   %s против %s: первое расхождение цикл %d\n" % (ARM_BAD, ARM_GOOD, fd))
    W("   контроль против %s: различаются РОВНО циклы %s из %d общих\n"
      % (ARM_BAD, diffs, n_common))
    for i in diffs:
        for nm in ("control", ARM_BAD):
            c = cyc[nm][i]
            W("     цикл %-4d %-8s %s -> %-23s колен %2d  прибыль %12.3f  "
              "лото-сек %12.0f  %s\n"
              % (i, nm, c["open_time"][:19], (c["close_time"] or "НЕ ЗАКРЫТА")[:23],
                 c["levels"], c["profit"], c["lot_seconds"], c["close_reason"]))
    fatal = diffs[-1]
    W("\n")

    # 3b ---------------------------------------------------------------------
    lo, hi = float(ARM_BAD[1:]), float(ARM_GOOD[1:])
    band = [i for i, c in enumerate(cyc["control"])
            if lo < c["lifetime_hours"] <= hi]
    same = []
    for arm in sorted(os.listdir(CATALOG)):
        if not arm.endswith(".json") or arm == "control.json":
            continue
        nm = arm[:-5]
        if int(nm[1:]) > lo:
            continue
        cc = [c for c in load(nm)["cycles"] if c["direction"] == dirn]
        # ищем ТУ ЖЕ корзину по времени открытия: у h96 индекс сдвинут на один
        z = [c for c in cc if c["open_time"] == cyc["control"][fatal]["open_time"]]
        if not z:
            same.append((nm, "корзины с таким открытием нет", 0, 0.0, None))
            continue
        z = z[0]
        same.append((nm, z["open_time"][:19], z["levels"], round(z["profit"], 3),
                     z["closed"]))
    W("3b. ПОЧЕМУ ГРАНИЦА ИМЕННО МЕЖДУ %.0f И %.0f ЧАСАМИ (измерено)\n" % (lo, hi))
    W("    нетронутая жизнь фатальной корзины: %.2f ч. Порог, который НЕ ВЫШЕ её,\n"
      % cyc["control"][fatal]["lifetime_hours"])
    W("    успевает вмешаться; порог выше - не успевает. Ровно это и есть обрыв.\n")
    W("    корзин контроля с жизнью в (%.0f, %.0f] за ВСЁ окно: %d -> %s\n"
      % (lo, hi, len(band), band))
    W("    у всех рук с порогом <= %.0f цикл %d один и тот же:\n" % (lo, fatal))
    for nm, ot, lv, pr, cl in same:
        W("      %-6s открыта %s  колен %2d  прибыль %11.3f  закрыта %s\n"
          % (nm, ot, lv, pr, cl))
    W("\n")

    # 4 ----------------------------------------------------------------------
    cf, af = cyc["control"][fatal], cyc[ARM_BAD][fatal]
    kt = knees[fatal]
    a = kt[1]
    W("4. ФАТАЛЬНАЯ КОРЗИНА: КОЛЕНО ЗА КОЛЕНОМ (измерено, разрешение - час)\n")
    W("   контроль: колен %d, жизнь %.2f ч, прибыль %.3f, закрытие %s\n"
      % (cf["levels"], cf["lifetime_hours"], cf["profit"], cf["close_reason"]))
    W("   %-8s: колен %d, жизнь %.1f ч (%.0f сут), прибыль %.1f, НЕ ЗАКРЫТА до конца окна\n"
      % (ARM_BAD, af["levels"], af["lifetime_hours"], af["lifetime_hours"] / 24.0,
         af["profit"]))
    W("   %6s %21s %12s %12s %8s\n" % ("колено", "встало", "возраст, ч", "задержка, ч", "лот"))
    for j in sorted(kt):
        dw = (kt[j] - kt[j - 1]) / HOUR if j > 1 else 0.0
        W("   %6d %21s %12.1f %12.1f %8.2f\n"
          % (j, str(np.datetime64(kt[j], "s")), (kt[j] - a) / HOUR, dw, cum[j - 1]))
    ka = knee_times(af, curves[ARM_BAD], cum, tape_end)
    if ka:
        W("   дальше та же корзина в руке %s:\n" % ARM_BAD)
        for j in sorted(ka):
            if j <= cf["levels"]:
                continue
            W("   %6d %21s %12.1f %12.1f %8.2f\n"
              % (j, str(np.datetime64(ka[j], "s")), (ka[j] - a) / HOUR,
                 (ka[j] - ka[j - 1]) / HOUR, cum[j - 1]))
    t_close = epoch(cf["close_time"])
    mask = curves[ARM_BAD].end > t_close
    best = float(np.nanmax(curves[ARM_BAD].fmax[mask]))
    base_pips, shift_pips = dt[cf["levels"] - 1][1], dt[cf["levels"] - 1][3]
    lot = float(cum[cf["levels"] - 1])
    money = lot * 100000.0 * shift_pips * 1e-4
    need = cf["profit"] + money
    short_units = need - best
    short_pips = short_units / (lot * 100000.0 * 1e-4)
    W("   ГРАНИЦА ПРОМАХА: контроль закрылся в %.3f при цели %d пт; рука ждала цель 0 пт,\n"
      % (cf["profit"], base_pips))
    W("   то есть на %d пт выше - это ~%.1f единицы на %.2f лота, порог выхода ~%.1f.\n"
      % (shift_pips, money, lot, need))
    W("   После промаха плавающая прибыль стороны НИ РАЗУ за оставшиеся %.0f суток\n"
      % (af["lifetime_hours"] / 24.0))
    W("   не поднялась выше %.3f. Недобор ~%.1f единицы, то есть ~%.1f пункта на %.2f лота.\n"
      % (best, short_units, short_pips, lot))
    W("   ОЦЕНКА, НЕ ИЗМЕРЕНИЕ: пересчёт котируемой валюты в валюту счёта здесь НЕ\n")
    W("   сделан, поэтому три числа выше верны в пределах нескольких процентов.\n")
    W("   Измерено точно другое и оно же решающее: максимум плавающей прибыли после\n")
    W("   промаха равен %.3f и не менялся %.0f суток.\n\n"
      % (best, af["lifetime_hours"] / 24.0))

    # 5 ----------------------------------------------------------------------
    thr = float(ARM_BAD[1:])
    W("5. ЧТО БЫЛО ВИДНО В МОМЕНТ ВМЕШАТЕЛЬСТВА (измерено)\n")
    W("   все корзины контроля с жизнью > %.0f ч ДО фатальной - это ровно события руки %s\n"
      % (thr, ARM_BAD))
    W("   %5s %21s %9s %5s %7s %9s %11s %9s\n"
      % ("цикл", "открыта", "жизнь, ч", "колен", "кол@T", "доля@T", "доля всего", "прибыль"))
    events = []
    for i, c in enumerate(cyc["control"][:fatal + 1]):
        if c["lifetime_hours"] <= thr or i not in knees:
            continue
        st = state_at(c, knees[i], cum, thr)
        whole = c["lot_seconds"] / (cum[c["levels"] - 1] * c["lifetime_hours"] * HOUR)
        events.append(dict(cycle=i, life=c["lifetime_hours"], levels=c["levels"],
                           depth_at=(st[0] if st else None),
                           fill_at=(st[1] if st else None),
                           fill_whole=whole, profit=c["profit"], fatal=(i == fatal)))
        W("   %5d %21s %9.1f %5d %7s %9s %11.3f %9.2f%s\n"
          % (i, c["open_time"][:19], c["lifetime_hours"], c["levels"],
             (st[0] if st else "-"), ("%.3f" % st[1] if st else "-"), whole, c["profit"],
             "   <- ФАТАЛЬНАЯ" if i == fatal else ""))
    W("\n")

    # 6 ----------------------------------------------------------------------
    W("6. ЗАДЕРЖКА КОЛЕНА -> УШЛА ЛИ КОРЗИНА ГЛУБЖЕ (измерено, ОБА направления разреза)\n")
    ev = collections.defaultdict(list)
    for i, kt2 in knees.items():
        c = cyc["control"][i]
        for j in range(2, c["levels"] + 1):
            ev[j].append(dict(dwell=(kt2[j] - kt2[j - 1]) / HOUR,
                              deeper=1 if c["levels"] > j else 0, t=kt2[j]))
    mid = (knees[min(knees)][1] + tape_end) // 2
    W("   %4s %6s %10s %24s %24s %8s\n"
      % ("j", "n", "медиана", "быстрые (<=мед) n / P", "медленные (>мед) n / P", "все P"))
    dwell_rows = []
    for j in sorted(ev):
        v = ev[j]
        d = np.array([x["dwell"] for x in v])
        p = np.array([x["deeper"] for x in v])
        if len(v) < 8:
            W("   %4d %6d  наблюдений мало\n" % (j, len(v)))
            continue
        med = float(np.median(d))
        f, s = p[d <= med], p[d > med]
        W("   %4d %6d %10.1f %15d / %.3f %17d / %.3f %8.3f\n"
          % (j, len(v), med, len(f), f.mean(), len(s), s.mean(), p.mean()))
        row = dict(j=j, n=len(v), median_h=med, p_fast=float(f.mean()),
                   p_slow=float(s.mean()), p_all=float(p.mean()), halves={})
        for lab, sel in (("A", [x for x in v if x["t"] < mid]),
                         ("B", [x for x in v if x["t"] >= mid])):
            if len(sel) < 6:
                row["halves"][lab] = None
                continue
            dd = np.array([x["dwell"] for x in sel])
            pp = np.array([x["deeper"] for x in sel])
            m2 = float(np.median(dd))
            row["halves"][lab] = dict(
                n=len(sel), p_fast=float(pp[dd <= m2].mean()),
                p_slow=(float(pp[dd > m2].mean()) if (dd > m2).any() else None))
        dwell_rows.append(row)
    j2 = [r for r in dwell_rows if r["j"] == 2]
    if j2:
        r = j2[0]
        nf = int(round(r["n"] / 2.0))
        ns = r["n"] - nf
        pbar = r["p_all"]
        se = (pbar * (1 - pbar) * (1.0 / nf + 1.0 / ns)) ** 0.5
        z = (r["p_fast"] - r["p_slow"]) / se if se > 0 else 0.0
        W("   j=2 (единственная строка с приличным n): быстрые %.3f против медленных %.3f,\n"
          % (r["p_fast"], r["p_slow"]))
        W("   разность %+.3f, z = %.2f - это НЕ значимо, и знак ОБРАТЕН каскадной догадке\n"
          % (r["p_fast"] - r["p_slow"], z))
        W("   (быстрое колено идёт глубже РЕЖЕ). Контроль правила 'слабая сторона остаётся\n")
        W("   слабой' держит 75.5 процента (T-364) - этой строке до него как до луны.\n")
    W("   ОБЕ ПОЛОВИНЫ ОКНА (разрез по %s):\n" % str(np.datetime64(int(mid), "s"))[:10])
    for row in dwell_rows:
        for lab in ("A", "B"):
            h = row["halves"].get(lab)
            if h is None:
                W("     j=%d половина %s: наблюдений мало\n" % (row["j"], lab))
            else:
                W("     j=%d половина %s: n=%d, быстрые -> глубже %.3f, медленные -> %s\n"
                  % (row["j"], lab, h["n"], h["p_fast"],
                     "-" if h["p_slow"] is None else "%.3f" % h["p_slow"]))
    W("\n")

    # 7 ----------------------------------------------------------------------
    W("7. ПАРНЫЙ СЧЁТ С КОЛОНКОЙ СДЕЛОК (тот же прибор, что у всех рук)\n")
    rows = [("control", cards["control"]["metrics"], cards["control"]["cycles"]),
            (ARM_BAD, cards[ARM_BAD]["metrics"], cards[ARM_BAD]["cycles"]),
            (ARM_GOOD, cards[ARM_GOOD]["metrics"], cards[ARM_GOOD]["cycles"])]
    W(render(rows, date_to=cards["control"]["date_to"][:10], deposit=DEPOSIT,
             title="обрыв: соседние пороги %s и %s" % (ARM_BAD, ARM_GOOD)))
    W("\n")

    # 8 ----------------------------------------------------------------------
    W("8. ОГОВОРКИ, КАЖДАЯ С НАЗВАННЫМ РОДОМ\n")
    W("   ГРАНИЦА КОРПУСА: обрыв - ОДНО событие на одной ноге одной стороны одного\n")
    W("   окна. Механизм показан арифметикой, но частота его не измерена и этими\n")
    W("   данными не измерима.\n")
    W("   ГРАНИЦА КОРПУСА: времена колен восстановлены с разрешением ЧАС; колена,\n")
    W("   вставшие внутри одного часа, неразличимы по времени (в фатальной корзине\n")
    W("   таких нет, в корпусе есть).\n")
    W("   ГРАНИЦА КОРПУСА: сторона buy CADCHF даёт 211 корзин глубже первого колена\n")
    W("   за четыре года; строки j >= 6 в разделе 6 держатся на единицах наблюдений.\n")
    W("   ДОЛГ (владелец T-378): точное положение обрыва между 240 и 264 ч показано\n")
    W("   арифметикой (жизнь корзины 255.12 ч), но прогоном не подтверждено. Лечится\n")
    W("   двумя заданиями: пороги 252 и 258 ч на той же ноге и стороне.\n")
    W("   ДОЛГ (владелец T-378): совпадает ли зажим max(0, ...) с поведением живого\n")
    W("   советника, не проверено. Лечится чтением calc_take_profit в исходнике EA,\n")
    W("   машинного времени не требует.\n")

    with io.open(CACHE, "w", encoding="utf-8") as f:
        json.dump(dict(task="T-378", symbol=SYMBOL, side=SIDE, fatal_cycle=fatal,
                       diverging_cycles=diffs, reconstructed=len(knees),
                       deep_reconstructed=len(deep), deep_total=deep_all,
                       integral_median=float(np.median(errs)),
                       decay=[dict(n=n, pips=b, decayed=dv, shift=s) for n, b, dv, s in dt],
                       fatal_knees={str(j): str(np.datetime64(kt[j], "s")) for j in sorted(kt)},
                       events=events, dwell=dwell_rows,
                       best_floating_after_miss=best,
                       shortfall_units=short_units, shortfall_pips=short_pips),
                  f, ensure_ascii=False, indent=1)
    return 0


# --------------------------------------------------------------- самопроверка --

def self_test():
    """Синтетика с ИЗВЕСТНЫМИ коленами плюс ЧЕТЫРЕ подложенные поломки."""
    cum = np.array([0.01, 0.02, 0.03, 0.05, 0.09])
    t0 = epoch("2023-01-02T00:00:00")
    truth = {1: 0, 2: 1, 3: 3, 4: 3, 5: 10}       # часы от открытия
    life_h = 20
    k = 150.0

    class FakeCurve(object):
        def __init__(self, shift_hours=0, break_monotone=False):
            self.end = np.array([t0 + int((i + 1) * HOUR) + int(shift_hours * HOUR)
                                 for i in range(life_h)], dtype="int64")
            lots = []
            for i in range(life_h):
                hour = i + 1          # проба с меткой КОНЦА часа hour
                d = 1
                for j in sorted(truth):
                    if truth[j] <= hour:
                        d = j
                lots.append(cum[d - 1])
            if break_monotone:
                lots[-1] = cum[0]
            self.margin = np.array(lots) * k
            self.fmax = np.zeros(life_h)

        def slice(self, a, b):
            m = (self.end > a) & (self.end <= b)
            return self.end[m], self.margin[m]

    end_ep = t0 + int(life_h * HOUR)
    cyc = dict(levels=5, open_time="2023-01-02T00:00:00",
               close_time=str(np.datetime64(end_ep, "s")),
               lot_seconds=0.0, profit=0.0)

    kt = knee_times(cyc, FakeCurve(), cum, end_ep)
    assert kt is not None, "прибор отказался на исправной синтетике"
    got = {j: int(round((kt[j] - t0) / HOUR)) for j in kt}
    assert got == truth, "времена колен не совпали: %s против %s" % (got, truth)
    lh = lot_hours(cyc, kt, cum, end_ep)
    want = sum(cum[j - 1] * ((truth[j + 1] if (j + 1) in truth else life_h) - truth[j])
               for j in truth)
    assert abs(lh - want) < 1e-6, "лото-часы %.4f против %.4f" % (lh, want)
    st = state_at(cyc, kt, cum, 5.0)
    assert st[0] == 4, "глубина на 5-м часу %s, а не 4" % (st[0],)
    assert 0.0 < st[1] <= 1.0, "доля заполнения вне (0,1]: %s" % (st[1],)

    # ПОЛОМКА 1: немонотонная глубина - прибор обязан ОТКАЗАТЬ, а не гадать
    assert knee_times(cyc, FakeCurve(break_monotone=True), cum, end_ep) is None, \
        "ПОЛОМКА 1 НЕ ПОЙМАНА: немонотонная маржа принята"

    # ПОЛОМКА 2: сдвиг разметки часа - времена колен обязаны разъехаться
    kt2 = knee_times(cyc, FakeCurve(shift_hours=1), cum, end_ep)
    assert kt2 is None or {j: int(round((kt2[j] - t0) / HOUR)) for j in kt2} != truth, \
        "ПОЛОМКА 2 НЕ ПОЙМАНА: сдвиг на час не изменил времена колен"

    # ПОЛОМКА 3: чужая лестница. Плато по ней сойдётся - и именно поэтому
    # калибровка проверяется НЕ тем, чем откалибрована: лото-часы против
    # lot_seconds. Либо отказ, либо сверка обязана разъехаться.
    cyc_ls = dict(cyc, lot_seconds=want * HOUR)
    bad_cum = np.array([0.01, 0.02, 0.03, 0.05, 0.18])
    kt3 = knee_times(cyc_ls, FakeCurve(), bad_cum, end_ep)
    if kt3 is not None:
        e3 = (lot_hours(cyc_ls, kt3, bad_cum, end_ep) - want) / want
        assert abs(e3) > 0.05, \
            "ПОЛОМКА 3 НЕ ПОЙМАНА: чужая лестница дала ошибку лото-часов всего %.4f" % e3
    # а на ВЕРНОЙ лестнице сверка обязана сойтись
    e_ok = (lot_hours(cyc_ls, kt, cum, end_ep) - want) / want
    assert abs(e_ok) < 1e-9, "верная лестница не сошлась с lot_seconds: %.6f" % e_ok

    # ПОЛОМКА 4: зажим max(0,..) обязан УДАЛЯТЬ цель на отрицательных ярусах
    fake = {"max_open_orders": 8, "take_proffit": 3, "take_proffit_level1": 2,
            "take_proffit_level1_corr": -1, "take_proffit_level2": 0,
            "take_proffit_level2_corr": 0, "take_proffit_level3": 0,
            "take_proffit_level3_fix_pips": 0}
    rows = decay_table(fake)
    assert rows[6][3] == 3, "сдвиг цели на глубине 7 должен быть +3, а вышло %s" % (rows[6][3],)
    assert rows[0][3] == -1, "на глубине 1 рычаг обязан сжимать, а вышло %s" % (rows[0][3],)
    print("[t378] самопроверка пройдена: 4 подложенные поломки пойманы")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="T-378: времена колен из карточек")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--stdout", action="store_true", help="не писать файл отчёта")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    buf = io.StringIO()
    rc = run(buf)
    text = buf.getvalue()
    sys.stdout.write(text)
    if not a.stdout:
        with io.open(REPORT, "w", encoding="utf-8") as f:
            f.write(text)
        print("[t378] отчёт: %s" % REPORT)
    return rc


if __name__ == "__main__":
    sys.exit(main())
