# -*- coding: utf-8 -*-
"""T-389: ЧЕМ ОТБИРАТЬ КОНФИГИ, если доход/пол этого не умеет.

ОТКУДА ЗАДАЧА. T-387 (21.09) померил перенос между четвертями одного окна
на 14 ногах по 211-292 конфига: доход/пол даёт rho 0.216 и НЕ ПРОХОДИТ
ворота проекта (rho > 0.4 И drift/spread < 1.0) НИ НА ОДНОЙ ноге из 14.
А критерий отбора чемпиона в кампаниях записан в реестре именно так -
"паспорт lab-4y + доход/пол (ликвидация)". То есть 2500 конфигов ранжируются
величиной, которая между четвертями того же окна не переносится.
Вопрос "чем тогда отбирать" - не риторический: его можно ПОМЕРИТЬ на том
же корпусе и без единого нового прогона.

ЧЕМ ЭТО ОТЛИЧАЕТСЯ ОТ T-387, И ЭТО ГЛАВНОЕ. T-387 мерил САМОПЕРЕНОС: rho
метрики с САМОЙ СОБОЙ на чужой четверти. Для отбора нужна другая величина -
ПЕРЕКРЁСТНЫЙ перенос: метрика на четверти i против ТОГО, ЧТО НАМ НУЖНО, на
четверти j. Отбирают ведь не ради самой метрики. Величина, которая плохо
предсказывает себя, может прекрасно предсказывать доход, и наоборот - и
именно эта таблица отвечает на вопрос кампании.

МИШЕНИ ДВЕ, обе называются заранее: доход/пол на чужой четверти (то, чем
кампания судит сегодня) и просто доход на чужой четверти.

ЧТО ПРОВЕРЯЕТСЯ (проверки те же, что в T-387, и по той же причине):
  * РАВНЫЕ ЧЕТВЕРТИ по числу часов: у максимума нет инварианта к длине окна;
  * ВСЕ 12 УПОРЯДОЧЕННЫХ ПАР четвертей, а не один разрез: одна точка разреза
    и есть подгонка под одно событие;
  * ПЕРЕСТАНОВОЧНЫЙ НУЛЬ внутри ноги на каждую rho;
  * ПЛАЦЕБО (час суток худшего часа) обязан лежать у своего нуля;
  * ПОЛОЖИТЕЛЬНЫЙ КОНТРОЛЬ: сама мишень на четверти i против мишени на j -
    это верхняя планка, выше неё никакой признак прыгнуть не может;
  * НОРМИРОВКА НА ЭКСПОЗИЦИЮ: метрика может предсказывать доход просто через
    размер машины, и такой признак бесполезен - рядом стоит его вариант,
    делённый на лото-часы.

ГРАНИЦА КОРПУСА, названная до счёта: 300 конфигов одной кампании НЕ являются
300 независимыми наблюдениями - их рисовал сходящийся семплер, и соседи похожи.
Перестановочный нуль отвечает на вопрос "есть ли связь", но эффективный размер
выборки он не чинит. Поэтому решающим считается не величина rho, а СРАВНЕНИЕ
признаков между собой на одном и том же корпусе.

    python -X utf8 scripts/t389_selection_metric.py --self-test
    python -X utf8 scripts/t389_selection_metric.py --family V9 --per-leg 300
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from python_bridge.catalog import cardfile                 # noqa: E402
from scripts import rank_signal                            # noqa: E402
from scripts.capital_floor import floor_estimate           # noqa: E402
import t387_floor_transfer as T387                         # noqa: E402

BANNED = T387.BANNED
HANG_HOURS = 720.0

#: признаки-кандидаты. Порядок - порядок печати. Названы ДО счёта.
FEATURES = (
    "доход",
    "пол",
    "доход/пол",
    "корзин",
    "доход на корзину",
    "доля выигравших",
    "среднее время жизни",
    "доля висяков",
    "макс глубина",
    "доход на лото-час",
    "пол на лото-час",
    "средняя плавающая",
    "час дна (плацебо)",
)
#: мишени - то, ради чего отбирают
TARGETS = ("доход/пол", "доход")


# ---------------------------------------------------------------- чтение --
def read_one(path):
    """Как T387.read_one, но корзина несёт ещё и ГЛУБИНУ (число колен)."""
    try:
        card = cardfile.read_json(path)
    except Exception:
        return None
    pay = T387._payload(card)
    hc = pay.get("hourly_curves") or {}
    lo, sh = hc.get("long") or {}, hc.get("short") or {}
    he = lo.get("hour_epoch") or sh.get("hour_epoch")
    if not he:
        return None
    n = len(he)

    def col(side, name):
        v = side.get(name)
        if not v or len(v) != n:
            return np.zeros(n, dtype=np.float64)
        return np.asarray([0.0 if x is None else float(x) for x in v],
                          dtype=np.float64)

    fmin = col(lo, "floating_min") + col(sh, "floating_min")
    marg = col(lo, "margin_close") + col(sh, "margin_close")

    rows = []
    for c in (pay.get("cycles") or []):
        if not isinstance(c, dict):
            continue
        rows.append((T387._iso(c.get("open_time")), T387._iso(c.get("close_time")),
                     float(c.get("profit") or 0.0), bool(c.get("closed")),
                     float(c.get("lot_seconds") or 0.0),
                     int(c.get("levels") or 0),
                     float(c.get("lifetime_hours") or 0.0)))
    return {"path": path, "symbol": card.get("symbol") or pay.get("symbol") or "",
            "epoch": np.asarray(he, dtype=np.int64), "fmin": fmin, "margin": marg,
            "cycles": rows,
            "liq_total": float(pay.get("net_profit_liquidation") or 0.0),
            "net": float(pay.get("net_profit") or 0.0),
            "ocf": float(pay.get("open_cycle_floating") or 0.0)}


def money_check(r):
    """Те же три тождества, что в T-387 - карточка без них в счёт не идёт."""
    tol = max(0.05, 1e-5 * abs(r["liq_total"]))
    closed = sum(p for _o, _c, p, cl, _l, _v, _h in r["cycles"] if cl)
    opened = sum(p for _o, _c, p, cl, _l, _v, _h in r["cycles"] if not cl)
    if abs(closed - r["net"]) > tol:
        return "закрытые != net_profit"
    if abs(opened - r["ocf"]) > tol:
        return "открытые != open_cycle_floating"
    if abs(r["net"] + r["ocf"] - r["liq_total"]) > tol:
        return "net + open != ликвидация"
    return ""


# ----------------------------------------------------------- признаки --
def features(rec, i0, i1, is_last):
    """Все признаки-кандидаты на отрезке [i0, i1). Ни одного из будущего."""
    ep, fmin, marg = rec["epoch"], rec["fmin"], rec["margin"]
    seg_f, seg_m = fmin[i0:i1], marg[i0:i1]
    if seg_f.size == 0:
        return None
    floor = float(floor_estimate(seg_f, margin=seg_m, reserve_rule="so50").floor)

    t0 = float(ep[i0])
    t1 = float(ep[i1 - 1]) + 3600.0
    t_end = float(ep[-1]) + 3600.0
    closed = 0.0
    open_here = 0.0
    n_closed = 0
    n_win = 0
    life = []
    depth = 0
    hang = 0
    lot_hours = 0.0
    for otm, ctm, prof, is_closed, lot_sec, lv, lh in rec["cycles"]:
        if is_closed and ctm is not None and t0 <= ctm < t1:
            closed += prof
            n_closed += 1
            n_win += 1 if prof > 0 else 0
            life.append(lh)
            depth = max(depth, lv)
            hang += 1 if lh >= HANG_HOURS else 0
        if (not is_closed) and is_last:
            open_here += prof
            depth = max(depth, lv)
        if otm is None or lot_sec <= 0:
            continue
        end = ctm if ctm is not None else t_end
        if end <= otm:
            continue
        ov = min(end, t1) - max(otm, t0)
        if ov > 0:
            lot_hours += lot_sec * (ov / (end - otm)) / 3600.0

    liq = closed + open_here
    wi = int(np.nanargmin(seg_f)) if np.isfinite(seg_f).any() else 0
    out = {
        "доход": liq,
        "пол": floor,
        "доход/пол": liq / floor if floor > 0 else 0.0,
        "корзин": float(n_closed),
        "доход на корзину": liq / n_closed if n_closed else 0.0,
        "доля выигравших": n_win / n_closed if n_closed else 0.0,
        "среднее время жизни": float(np.mean(life)) if life else 0.0,
        "доля висяков": hang / n_closed if n_closed else 0.0,
        "макс глубина": float(depth),
        "доход на лото-час": liq / lot_hours if lot_hours > 0 else 0.0,
        "пол на лото-час": floor / lot_hours if lot_hours > 0 else 0.0,
        "средняя плавающая": float(-np.mean(seg_f)),
        "час дна (плацебо)": float(dt.datetime.utcfromtimestamp(
            int(ep[i0 + wi])).hour),
        "_lot_hours": lot_hours,
    }
    return out


# ------------------------------------------------------------- счёт --
def cross_leg(recs, k_cut=4):
    """Перекрёстная матрица одной ноги: признак на четверти i против мишени на j."""
    n = min(len(r["epoch"]) for r in recs)
    cuts = T387.cut_points(n, k_cut)
    hours = [cuts[i + 1] - cuts[i] for i in range(k_cut)]
    assert max(hours) - min(hours) <= 1, "четверти не равны по часам"

    per = []
    for i in range(k_cut):
        per.append([features(r, cuts[i], cuts[i + 1], is_last=(i == k_cut - 1))
                    for r in recs])

    out = {"hours": hours, "n_cand": len(recs), "cells": []}
    for i in range(k_cut):
        for j in range(k_cut):
            if i == j:
                continue                      # свой квартал - не предсказание
            A, B = per[i], per[j]
            if any(x is None for x in A) or any(x is None for x in B):
                continue
            for feat in FEATURES:
                a = [x[feat] for x in A]
                for tgt in TARGETS:
                    b = [x[tgt] for x in B]
                    s = rank_signal.signal(a, b, name="%s->%s" % (feat, tgt))
                    p, n95 = T387.perm_p(a, b, s["rho"])
                    out["cells"].append({
                        "i": i, "j": j, "feat": feat, "tgt": tgt,
                        "rho": s["rho"], "ratio": s["ratio"],
                        "p_perm": p, "null95": n95})
    return out


def collect(family, per_leg, legs_filter, quiet=False):
    dirs = sorted(d for d in os.listdir(os.path.join(ROOT, "run_catalog"))
                  if d.startswith(family + "_")
                  and os.path.isdir(os.path.join(ROOT, "run_catalog", d)))
    by_leg, bad, seen = {}, 0, 0
    for d in dirs:
        sym = d.split("_")[1]
        if sym in BANNED or (legs_filter and sym not in legs_filter):
            continue
        fs = [f for f in sorted(glob.glob(
            os.path.join(ROOT, "run_catalog", d, "*.json*")))
            if "_manifest" not in f]
        if not fs:
            continue
        take = fs[::max(1, len(fs) // per_leg)][:per_leg]
        got = []
        for f in take:
            seen += 1
            r = read_one(f)
            if r is None or not r["cycles"]:
                continue
            if money_check(r):
                bad += 1
                continue
            got.append(r)
        if got:
            by_leg.setdefault(sym, []).extend(got)
            if not quiet:
                print("[t389] %-22s карточек %4d" % (d, len(got)), flush=True)
    return by_leg, bad, seen


# ------------------------------------------------------------ отчёт --
def render(payload):
    L = []
    A = L.append
    legs = {k: v for k, v in payload.items() if not k.startswith("_")}
    A("T-389 ЧЕМ ОТБИРАТЬ КОНФИГИ: признак на четверти i против МИШЕНИ на j")
    A("Окно режется на 4 равные по числу часов четверти, берутся ВСЕ 12")
    A("упорядоченных пар i != j. Кандидаты - конфиги кампании на одной ноге.")
    A("")
    for tgt in TARGETS:
        A("=" * 96)
        A("МИШЕНЬ: %s на чужой четверти" % tgt)
        A("   %-22s %8s %8s %9s %9s %10s"
          % ("признак", "rho", "нуль95", "p(перест)", "ног>0.4", "лучшая нога"))
        rows = []
        for feat in FEATURES:
            rr, pp, nn, best, bestsym = [], [], [], None, ""
            for sym in sorted(legs):
                v = [c["rho"] for c in legs[sym]["cells"]
                     if c["feat"] == feat and c["tgt"] == tgt]
                if not v:
                    continue
                m = T387.med(v)
                rr.append(m)
                pp.append(T387.med([c["p_perm"] for c in legs[sym]["cells"]
                                    if c["feat"] == feat and c["tgt"] == tgt]))
                nn.append(T387.med([c["null95"] for c in legs[sym]["cells"]
                                    if c["feat"] == feat and c["tgt"] == tgt]))
                if best is None or m > best:
                    best, bestsym = m, sym
            if not rr:
                continue
            ok = sum(1 for x in rr if x > rank_signal.RHO_MIN)
            rows.append((T387.med(rr), feat, T387.med(nn), T387.med(pp), ok,
                         len(rr), best, bestsym))
        for rho, feat, n95, p, ok, tot, best, bestsym in sorted(rows, reverse=True):
            A("   %-22s %8.3f %8.3f %9.4f %6d/%-3d %6.3f %s"
              % (feat, rho, n95, p, ok, tot, best, bestsym))
        A("")
    A("ЧИТАТЬ ТАК. ВЕРХНЯЯ ПЛАНКА для мишени - строка самой мишени: признак")
    A("не может предсказывать её лучше, чем она предсказывает сама себя, и если")
    A("предсказывает - это подозрение на утечку, а не открытие.")
    A("ПЛАЦЕБО обязано лежать у СВОЕГО нуля95, а не у нуля вообще: у связанной")
    A("величины нуль шире, и это ловушка, на которой T-387 чуть не ошибся.")
    A("ГРАНИЦА КОРПУСА: 300 конфигов одной кампании не есть 300 независимых")
    A("наблюдений - их рисовал сходящийся семплер. Поэтому решает СРАВНЕНИЕ")
    A("признаков между собой, а не абсолютная величина rho.")
    return "\n".join(L)


# ---------------------------------------------------------- самотест --
def self_test() -> int:
    ok = True
    n = 400
    ep = np.arange(n, dtype=np.int64) * 3600 + 1735689600
    rec = {"epoch": ep, "fmin": -np.abs(np.random.default_rng(3).normal(0, 1, n)),
           "margin": np.zeros(n) + 10.0,
           "cycles": [(float(ep[0]), float(ep[10]), 2.0, True, 3600.0, 5, 10.0),
                      (float(ep[20]), float(ep[30]), -1.0, True, 3600.0, 9, 10.0),
                      (float(ep[40]), None, -7.0, False, 3600.0, 12, 0.0)],
           "liq_total": -6.0, "net": 1.0, "ocf": -7.0}

    # 1. признаки первой четверти: две закрытые корзины, одна выигравшая
    f = features(rec, 0, n // 4, is_last=False)
    if f["корзин"] != 2 or abs(f["доля выигравших"] - 0.5) > 1e-9:
        print("САМОТЕСТ 1 ПРОВАЛ:", f["корзин"], f["доля выигравших"])
        ok = False
    if abs(f["доход"] - 1.0) > 1e-9:
        print("САМОТЕСТ 1b ПРОВАЛ: доход четверти", f["доход"])
        ok = False
    if f["макс глубина"] != 9:
        print("САМОТЕСТ 1c ПРОВАЛ: глубина", f["макс глубина"])
        ok = False

    # 2. НЕЗАКРЫТАЯ корзина попадает ТОЛЬКО в последнюю четверть
    f4 = features(rec, 3 * n // 4, n, is_last=True)
    if abs(f4["доход"] + 7.0) > 1e-9:
        print("САМОТЕСТ 2 ПРОВАЛ: последняя четверть", f4["доход"])
        ok = False
    f2 = features(rec, n // 4, n // 2, is_last=False)
    if abs(f2["доход"]) > 1e-9:
        print("САМОТЕСТ 2b ПРОВАЛ: пустая четверть не пуста", f2["доход"])
        ok = False

    # 3. ТОЧНОЕ РАЗЛОЖЕНИЕ: сумма по четвертям == ликвидация
    cuts = T387.cut_points(n, 4)
    tot = sum(features(rec, cuts[k], cuts[k + 1], is_last=(k == 3))["доход"]
              for k in range(4))
    if abs(tot - rec["liq_total"]) > 1e-9:
        print("САМОТЕСТ 3 ПРОВАЛ: сумма по четвертям", tot)
        ok = False

    # 4. ПОДСАЖЕННАЯ ПОЛОМКА: признак НЕ СМЕЕТ видеть будущее. Меняем корзину
    #    ТОЛЬКО в четвёртой четверти - первая четверть обязана не шелохнуться.
    before = features(rec, 0, n // 4, is_last=False)
    rec2 = dict(rec)
    rec2["cycles"] = list(rec["cycles"]) + [
        (float(ep[3 * n // 4 + 1]), float(ep[3 * n // 4 + 5]), 999.0, True,
         3600.0, 3, 4.0)]
    after = features(rec2, 0, n // 4, is_last=False)
    if any(abs(before[k] - after[k]) > 1e-9 for k in before if k != "_lot_hours"):
        print("САМОТЕСТ 4 ПРОВАЛ: признак первой четверти увидел будущее")
        ok = False

    # 5. все объявленные признаки действительно считаются
    miss = [k for k in FEATURES if k not in before]
    if miss:
        print("САМОТЕСТ 5 ПРОВАЛ: не посчитаны признаки", miss)
        ok = False

    # 6. мишени обязаны быть среди признаков - иначе нет верхней планки
    if not set(TARGETS) <= set(FEATURES):
        print("САМОТЕСТ 6 ПРОВАЛ: мишень не входит в признаки, планки не будет")
        ok = False

    print("САМОТЕСТ T-389:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="V9")
    ap.add_argument("--per-leg", type=int, default=300)
    ap.add_argument("--legs", default="")
    ap.add_argument("--out", default="docs/reports/T389_selection_metric.txt")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--from-json", default="")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    out = os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    jpath = out.replace(".txt", ".json")

    if a.from_json:
        payload = json.load(io.open(os.path.join(ROOT, a.from_json),
                                    encoding="utf-8"))
    else:
        legs = [s.strip().upper() for s in a.legs.split(",") if s.strip()]
        by_leg, bad, seen = collect(a.family, a.per_leg, legs)
        print("[t389] ног %d, карточек %d, выброшено сверкой денег %d"
              % (len(by_leg), sum(len(v) for v in by_leg.values()), bad), flush=True)
        if not by_leg:
            print("[t389] нечего считать")
            return 1
        payload = {}
        for sym in sorted(by_leg):
            print("[t389] считаю %s" % sym, flush=True)
            payload[sym] = cross_leg(by_leg[sym])
            # ЧИСЛА НА ДИСК РАНЬШЕ ПЕЧАТИ - урок T-387, дважды за день
            io.open(jpath, "w", encoding="utf-8").write(
                json.dumps(payload, ensure_ascii=False, indent=1))

    text = render(payload)
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    print(text)
    print("[t389] ->", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
