# -*- coding: utf-8 -*-
"""T-364, ВРАЖДЕБНАЯ ПРОВЕРКА переписи docs/reports/T364_hostage_census.txt.

Прибор НЕ импортирует проверяемый scripts/t364_hostage_census.py: величины
считаются заново из карточек, своим разбором, чтобы совпадение (если оно будет)
означало воспроизведение, а не общий вызов одной функции.

ЧТО ПРОВЕРЯЕТСЯ, каждый пункт - отдельная таблица отчёта:

  1. ВОСПРОИЗВЕДЕНИЕ. Наборы B (паспортный пул, все T215_PASSPORT_*) и C (пул
     T-274 с доказанными издержками) читаются ЦЕЛИКОМ, головные числа переписи
     пересчитываются независимо.
  2. ПУСТОТА СТРУКТУРНОГО УСЛОВИЯ. 'Захват' у автора = (кража >= 1.00) И (висяк
     >= 25% окна). Первое условие тождественно 'итог карточки <= 0'. Считаем,
     сколько убыточных карточек ОТСЕКАЕТ второе: если почти ноль, класс назван
     висяком, а измерен убытком.
  3. РАСЦЕПЛЕНИЕ. Вывод автора 'свободная сторона захваченного БЕДНЕЕ' получен
     при условии 'итог <= 0', а это условие само тянет P_A вниз. Тот же вопрос
     задаётся БЕЗ условия на итог: заработок стороны A у карточек С долгим
     висяком против карточек БЕЗ него.
  4. ПРИЗНАК T-361 КАК ОТНОШЕНИЕ. feature = (short_p/short_h)/(p/busy) несёт p
     в ЗНАМЕНАТЕЛЕ. Корреляция такого отношения с самим p отрицательна
     механически. Считаем три rho: с признаком, с одним 1/p и с ЧИСЛИТЕЛЕМ без
     p - последнее и есть содержательная часть.
  5. НУЛЕВАЯ ГИПОТЕЗА ДЛЯ 'ОДНОГО МЕСЯЦА'. Начало висяка = W - длительность, а
     длительность у класса >= 0.25 W, то есть начало ЗАПЕРТО в первых 75% окна.
     Пересчитываем ожидание по ДОСТУПНОМУ диапазону и смотрим, совпадает ли
     модальный месяц МЕЖДУ каталогами.
  6. ВЫБРОШЕННЫЕ СМЕРТИ. Карточки со стоп-аутом вынуты из переписи - а это
     ровно те, где висяк оказался фатальным.

    python -X utf8 scripts/t364_census_audit.py --self-test
    python -X utf8 scripts/t364_census_audit.py --out docs/reports/T364_census_ADVERSARIAL.txt
"""
from __future__ import annotations

import argparse
import datetime
import io
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

HANG_SHARE = 0.25
MONTH_H = 720.0


def parse_ts(s):
    """Своя разборка времени: fromisoformat не берёт наносекунды, отрезаем дробь."""
    if s is None:
        return None
    t = str(s)
    if "." in t:
        t = t.split(".")[0]
    try:
        return datetime.datetime.fromisoformat(t)
    except ValueError:
        return None


def _run(card):
    trs = card.get("test_runs")
    if isinstance(trs, list) and trs and isinstance(trs[0], dict):
        return trs[0]
    pl = card.get("payload")
    if isinstance(pl, dict) and isinstance(pl.get("metrics"), dict):
        m = dict(pl["metrics"])
        m["cycles"] = pl.get("cycles") or m.get("cycles") or []
        win = card.get("window")
        if not (isinstance(win, (list, tuple)) and len(win) == 2):
            win = [pl.get("date_from"), pl.get("date_to")]
        m["period"] = list(win)
        wf = card.get("worker_flags") or []
        dep = None
        if isinstance(wf, list) and "--reference-deposit" in wf:
            try:
                dep = float(wf[wf.index("--reference-deposit") + 1])
            except (IndexError, ValueError):
                dep = None
        m["deposit"] = dep
        return m
    return {}


def side(cycles, want):
    p = po = pc = 0.0
    nc = no = 0
    longest = longest_open = busy = 0.0
    short_p = short_h = 0.0
    spans = []
    for c in cycles:
        if int(c.get("direction") or 0) != want:
            continue
        pr = float(c.get("profit") or 0.0)
        h = float(c.get("lifetime_hours") or 0.0)
        p += pr
        busy += h
        if h > longest:
            longest = h
        if c.get("closed"):
            pc += pr
            nc += 1
            if h <= 48.0:
                short_p += pr
                short_h += h
        else:
            po += pr
            no += 1
            if h > longest_open:
                longest_open = h
        t0 = parse_ts(c.get("open_time"))
        if t0 is not None:
            a = t0.timestamp()
            spans.append((a, a + h * 3600.0))
    spans.sort()   # rank:ok - хронология отрезков, не отбор кандидатов
    ov = 0.0
    for i in range(1, len(spans)):
        if spans[i][0] < spans[i - 1][1] - 1.0:      # допуск 1 с: дробные доли срезаны
            ov += (spans[i - 1][1] - spans[i][0]) / 3600.0
    rate = (p / busy) if busy > 0 else 0.0
    rate_hi = (short_p / short_h) if short_h > 0 else rate
    return dict(p=p, p_open=po, p_closed=pc, n_closed=nc, n_open=no, busy=busy,
                longest=longest, longest_open=longest_open, ov=ov,
                rate=rate, rate_hi=rate_hi, short_p=short_p, short_h=short_h)


def row(card, path=""):
    tr = _run(card)
    cy = tr.get("cycles") or []
    per = tr.get("period")
    ok_per = isinstance(per, (list, tuple)) and len(per) == 2
    t0 = parse_ts(per[0]) if ok_per else None
    t1 = parse_ts(per[1]) if ok_per else None
    W = (t1 - t0).total_seconds() / 3600.0 if (t0 and t1) else 0.0
    b, s = side(cy, 1), side(cy, -1)
    A, B, an = (b, s, "buy") if b["p"] >= s["p"] else (s, b, "sell")
    liq = tr.get("net_profit_liquidation")
    liq = float(liq) if isinstance(liq, (int, float)) else float("nan")
    so = tr.get("stop_out")
    outc = so.get("outcome") if isinstance(so, dict) else None
    lc_n = lc_pos = lo_n = 0
    lc_p = lo_p = 0.0
    lim = HANG_SHARE * W
    for c in cy:
        if lim <= 0 or float(c.get("lifetime_hours") or 0.0) < lim:
            continue
        pr = float(c.get("profit") or 0.0)
        if c.get("closed"):
            lc_n += 1
            lc_p += pr
            lc_pos += 1 if pr > 0 else 0
        else:
            lo_n += 1
            lo_p += pr
    return dict(path=path, sym=card.get("symbol"), W=W,
                dep=float(tr.get("deposit") or 0.0), liq=liq,
                net=float(tr.get("net_profit") or 0.0),
                trades=int(tr.get("trades") or 0),
                A=an, PA=A["p"], PB=B["p"], PBo=B["p_open"], PBc=B["p_closed"],
                nA=A["n_closed"], nB=B["n_closed"], nBo=B["n_open"],
                Blong=B["longest"], Blongo=B["longest_open"],
                Arate=A["rate"], ArateHi=A["rate_hi"],
                Brate=B["rate"], BrateHi=B["rate_hi"],
                Abusy=A["busy"], Bbusy=B["busy"],
                AshortP=A["short_p"], AshortH=A["short_h"],
                BshortP=B["short_p"], BshortH=B["short_h"],
                lc_n=lc_n, lc_pos=lc_pos, lc_p=lc_p, lo_n=lo_n, lo_p=lo_p,
                sum_sides=b["p"] + s["p"], ov=b["ov"] + s["ov"],
                ncyc=len(cy),
                stopped=bool(outc.get("stopped_out")) if isinstance(outc, dict) else None,
                masked=(tr.get("seismo") or {}).get("masked_hang_frac"),
                pruned=bool(tr.get("pruned_reason")), err=bool(tr.get("error")))


def steal(r):
    return (-r["PB"] / r["PA"]) if r["PA"] > 0 else float("nan")


def hshare(r):
    return (r["Blong"] / r["W"]) if r["W"] > 0 else 0.0


def working(r):
    return r["PA"] > 0 and r["nA"] >= 10


def hostage(r, th=1.0, sh=HANG_SHARE):
    return working(r) and steal(r) >= th and hshare(r) >= sh


def spearman(xs, ys):
    n = len(xs)
    if n < 3:
        return float("nan")

    def rk(v):
        order = sorted(range(len(v)), key=lambda i: v[i])   # rank:ok - ранги для rho
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            a = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                r[order[k]] = a
            i = j + 1
        return r

    rx, ry = rk(list(xs)), rk(list(ys))
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return (num / (dx * dy)) if dx > 0 and dy > 0 else float("nan")


def med(v):
    v = sorted(v)
    return v[len(v) // 2] if v else float("nan")


def pct(a, b):
    return (100.0 * a / b) if b else 0.0


def catalogs(prefix):
    root = os.path.join(ROOT, "run_catalog")
    return sorted(d for d in os.listdir(root)
                  if d.startswith(prefix) and os.path.isdir(os.path.join(root, d)))


def read_set(cats, limit=0):
    from python_bridge.catalog import cardfile
    rows = []
    skip = {"не карточка": 0, "отсечён пробником": 0, "упал с ошибкой": 0, "нет окна или итога": 0}
    read = 0
    for cat in cats:
        d = os.path.join(ROOT, "run_catalog", cat)
        ps = [x for x in cardfile.card_paths(d) if not x.endswith(".cert.json")]
        if limit:
            ps = ps[:limit]
        for p in ps:
            try:
                c = cardfile.read_json(p)
            except Exception:                                    # noqa: BLE001
                continue
            read += 1
            if not isinstance(c, dict) or not _run(c):
                skip["не карточка"] += 1
                continue
            r = row(c, os.path.join(cat, os.path.basename(p)))
            if not (r["W"] > 0) or r["liq"] != r["liq"]:
                skip["отсечён пробником" if r["pruned"]
                     else ("упал с ошибкой" if r["err"] else "нет окна или итога")] += 1
                continue
            r["cat"] = cat
            rows.append(r)
    return rows, skip, read


def populations(rows):
    nocyc = [r for r in rows if (r["nA"] + r["nB"] + r["nBo"]) == 0]
    rest = [r for r in rows if (r["nA"] + r["nB"] + r["nBo"]) > 0]
    dead = [r for r in rest if abs(r["sum_sides"] - r["liq"]) > 0.01]
    keep = [r for r in rest if abs(r["sum_sides"] - r["liq"]) <= 0.01]
    return keep, nocyc, dead


# --------------------------------------------------------------------- блоки


def block_replicate(name, rows, skip, read, L):
    keep, nocyc, dead = populations(rows)
    work = [r for r in keep if working(r)]
    hos = [r for r in work if hostage(r)]
    heal = [r for r in work if not hostage(r)]
    gaps = [abs(r["sum_sides"] - r["liq"]) for r in keep]
    L.append("=" * 78)
    L.append("1. ВОСПРОИЗВЕДЕНИЕ НАБОРА %s СВОИМ КОДОМ (каталоги прочитаны ЦЕЛИКОМ)" % name)
    L.append("   прочитано карточек: %d" % read)
    for k, v in sorted(skip.items()):
        if v:
            L.append("      отброшено '%s': %d" % (k, v))
    L.append("   без корзин %d, умерло по стоп-ауту (тождество рвётся) %d, в перепись %d"
             % (len(nocyc), len(dead), len(keep)))
    L.append("   тождество сумма сторон = net_profit_liquidation: расхождений > 0.01 у %d "
             "из %d, максимум %.4f" % (sum(1 for g in gaps if g > 0.01), len(keep),
                                       max(gaps) if gaps else float("nan")))
    L.append("   наложение корзин одной стороны (допуск 1 с): суммарно %.1f ч, карточек %d"
             % (sum(r["ov"] for r in keep), sum(1 for r in keep if r["ov"] > 1e-6)))
    L.append("   рабочих (P_A > 0 и >= 10 закрытых корзин у A): %d" % len(work))
    L.append("   ЗАХВАЧЕНО (кража >= 1.00 и висяк >= 25%% окна): %d, это %.1f%% рабочих"
             % (len(hos), pct(len(hos), len(work))))
    ph = [r["PA"] / r["dep"] for r in hos if r["dep"] > 0]
    pn = [r["PA"] / r["dep"] for r in heal if r["dep"] > 0]
    L.append("   медиана P_A/депозит: захваченные %.4f (n=%d), остальные %.4f (n=%d), "
             "отношение %.2f" % (med(ph), len(ph), med(pn), len(pn),
                                 (med(ph) / med(pn)) if med(pn) else float("nan")))
    qn = sorted(pn)
    hi = qn[int(0.75 * (len(qn) - 1))] if qn else float("nan")
    rich = [r for r in hos if r["dep"] > 0 and r["PA"] / r["dep"] >= hi]
    L.append("   ТОЧНЫЙ СЛУЧАЙ ОПЕРАТОРА (порог P_A/депозит >= %.4f): %d, это %.2f%% рабочих"
             % (hi, len(rich), pct(len(rich), len(work))))
    theft = sum(-r["PB"] for r in hos)
    unreal = sum(-r["PBo"] for r in hos)
    real = sum(-r["PBc"] for r in hos)
    L.append("   кража всего %+.0f, из неё нереализованная %+.0f, зафиксированная %+.0f "
             "(доля нереализованной %.1f%%)" % (theft, unreal, real, pct(unreal, theft)))
    L.append("   карточек, где ЗАФИКСИРОВАННАЯ часть слабой стороны в ПЛЮС: %d из %d (%.1f%%)"
             % (sum(1 for r in hos if r["PBc"] > 0), len(hos),
                pct(sum(1 for r in hos if r["PBc"] > 0), len(hos))))
    op = [r for r in hos if r["Blongo"] >= r["Blong"] - 1e-6]
    L.append("   висяк НЕ ЗАКРЫТ на конец окна у %d из %d (%.1f%%)"
             % (len(op), len(hos), pct(len(op), len(hos))))
    lc_n = sum(r["lc_n"] for r in keep)
    lc_pos = sum(r["lc_pos"] for r in keep)
    lc_p = sum(r["lc_p"] for r in keep)
    L.append("   долгих корзин, успевших закрыться: %d, в плюс %d (%.1f%%), сумма %+.0f"
             % (lc_n, lc_pos, pct(lc_pos, lc_n), lc_p))
    ms = [r["masked"] for r in keep if isinstance(r.get("masked"), (int, float))]
    L.append("   masked_hang_frac >= 0.10: %d из %d (%.2f%%); из захваченных с masked >= 0.10: %d"
             % (sum(1 for v in ms if v >= 0.10), len(ms),
                pct(sum(1 for v in ms if v >= 0.10), len(ms)),
                sum(1 for r in hos if isinstance(r.get("masked"), (int, float))
                    and r["masked"] >= 0.10)))
    L.append("")
    return keep, work, hos, dead


def block_vacuity(name, work, L):
    loss = [r for r in work if r["PA"] + r["PB"] <= 0]
    hos = [r for r in work if hostage(r)]
    lh = [r for r in work if hshare(r) >= HANG_SHARE]
    only_loss = [r for r in loss if not hostage(r)]
    L.append("=" * 78)
    L.append("2. ЧТО НА САМОМ ДЕЛЕ ОТСЕКАЕТ ТРЕБОВАНИЕ К ВИСЯКУ - набор %s" % name)
    L.append("   рабочих карточек                                     %6d" % len(work))
    L.append("   УБЫТОЧНЫХ (P_A + P_B <= 0, то есть кража >= 1.00)     %6d (%.1f%% рабочих)"
             % (len(loss), pct(len(loss), len(work))))
    L.append("   из них с висяком >= 25%% окна = 'ЗАХВАЧЕНО'            %6d (%.1f%% рабочих)"
             % (len(hos), pct(len(hos), len(work))))
    L.append("   УБЫТОЧНЫХ, КОТОРЫХ ТРЕБОВАНИЕ К ВИСЯКУ ВЫБРОСИЛО      %6d (%.1f%% убыточных)"
             % (len(only_loss), pct(len(only_loss), len(loss))))
    L.append("   карточек с висяком >= 25%% окна ВСЕГО                  %6d (%.1f%% рабочих);"
             % (len(lh), pct(len(lh), len(work))))
    L.append("      из них убыточных %d (%.1f%%) - долгий висяк САМ ПО СЕБЕ убытка не значит"
             % (len(hos), pct(len(hos), len(lh))))
    L.append("   ЧИТАТЬ ТАК: если предпоследняя строка близка к нулю, слово 'висяк' в")
    L.append("   определении класса не работает, и перепись считает просто убыточные конфиги.")
    L.append("")
    return loss, lh


def block_decouple(name, work, L):
    lh = [r for r in work if hshare(r) >= HANG_SHARE and r["dep"] > 0]
    nh = [r for r in work if hshare(r) < HANG_SHARE and r["dep"] > 0]
    prof = [r for r in work if r["PA"] + r["PB"] > 0 and r["dep"] > 0]
    plh = [r for r in prof if hshare(r) >= HANG_SHARE]
    pnh = [r for r in prof if hshare(r) < HANG_SHARE]
    L.append("=" * 78)
    L.append("3. РАСЦЕПЛЕНИЕ: БЕДНА ЛИ СВОБОДНАЯ СТОРОНА У КОНФИГОВ С ДОЛГИМ ВИСЯКОМ,")
    L.append("   ЕСЛИ НЕ ОБУСЛАВЛИВАТЬСЯ УБЫТКОМ - набор %s" % name)
    L.append("   Условие 'итог <= 0' само тянет P_A вниз, поэтому сравнение автора не")
    L.append("   отвечает на вопрос оператора. Сравниваем по ОДНОМУ признаку - висяку.")
    L.append("   группа                                   n    медиана P_A/депозит  медиана сделок")
    for nm, g in (("с висяком >= 25% окна", lh), ("без такого висяка", nh)):
        L.append("   %-36s %5d %18.4f %14d"
                 % (nm, len(g), med([r["PA"] / r["dep"] for r in g]),
                    med([r["trades"] for r in g]) if g else 0))
    L.append("   ОТНОШЕНИЕ МЕДИАН (с висяком / без): %.2f"
             % ((med([r["PA"] / r["dep"] for r in lh]) /
                 med([r["PA"] / r["dep"] for r in nh]))
                if nh and med([r["PA"] / r["dep"] for r in nh]) else float("nan")))
    L.append("   ТОЛЬКО СРЕДИ ПРИБЫЛЬНЫХ КАРТОЧЕК (итог > 0) - там убыток не мешает:")
    for nm, g in (("с висяком >= 25% окна", plh), ("без такого висяка", pnh)):
        L.append("   %-36s %5d %18.4f %14d"
                 % (nm, len(g), med([r["PA"] / r["dep"] for r in g]),
                    med([r["trades"] for r in g]) if g else 0))
    L.append("   ОТНОШЕНИЕ МЕДИАН среди прибыльных: %.2f"
             % ((med([r["PA"] / r["dep"] for r in plh]) /
                 med([r["PA"] / r["dep"] for r in pnh]))
                if pnh and med([r["PA"] / r["dep"] for r in pnh]) else float("nan")))
    L.append("")


def block_ratio(name, keep, L):
    """rho признака T-361 с итогом стороны: сколько в ней от 1/p."""
    byc = {}
    for r in keep:
        for nm in ("A", "B"):
            rate = r[nm + "rate"]
            n = r["nA"] if nm == "A" else r["nB"]
            if not (rate > 0 and n >= 10):
                continue
            hi = r[nm + "rateHi"]
            p = r["PA"] if nm == "A" else r["PB"]
            busy = r[nm + "busy"]
            sp, sh = r[nm + "shortP"], r[nm + "shortH"]
            num = (sp / sh) * busy if sh > 0 else rate * busy   # числитель отношения без p
            byc.setdefault(r.get("cat", "-"), []).append((hi / rate, num, p))
    L.append("=" * 78)
    L.append("4. ПРИЗНАК T-361 - ЭТО ОТНОШЕНИЕ С p В ЗНАМЕНАТЕЛЕ. Набор %s" % name)
    L.append("   feature = (short_p/short_h) / (p/busy) = ЧИСЛИТЕЛЬ / p. Корреляция такой")
    L.append("   величины с самим p отрицательна БЕЗ всякого содержания. Три столбца:")
    L.append("   rho(feature, p) - как у автора; rho(1/p, p) - чистая механика;")
    L.append("   rho(ЧИСЛИТЕЛЬ, p) - то же наблюдение, из которого p убран.")
    L.append("   каталог                        сторон  rho(feat,p)  rho(1/p,p)  rho(числ,p)")
    a1 = a2 = a3 = []
    a1, a2, a3 = [], [], []
    for cat, fs in sorted(byc.items()):
        if len(fs) < 30:
            continue
        f = [x[0] for x in fs]
        nu = [x[1] for x in fs]
        p = [x[2] for x in fs]
        inv = [(1.0 / v) if v else 0.0 for v in p]
        r1, r2, r3 = spearman(f, p), spearman(inv, p), spearman(nu, p)
        a1.append(r1)
        a2.append(r2)
        a3.append(r3)
        L.append("   %-28s %7d %12.3f %11.3f %12.3f" % (cat[:28], len(fs), r1, r2, r3))
    if a1:
        L.append("   МЕДИАНЫ ПО КАТАЛОГАМ: rho(feat,p) %+.3f; rho(1/p,p) %+.3f; rho(числ,p) %+.3f"
                 % (med(a1), med(a2), med(a3)))
        L.append("   каталогов с rho <= -0.4: по признаку %d, по одному 1/p %d, по числителю %d "
                 "(всего %d)" % (sum(1 for v in a1 if v <= -0.4),
                                 sum(1 for v in a2 if v <= -0.4),
                                 sum(1 for v in a3 if v <= -0.4), len(a1)))
    L.append("")


def block_month(name, hos, L):
    L.append("=" * 78)
    L.append("5. 'ОДИН МЕСЯЦ' - ПРОТИВ ЧЕГО ЕГО СРАВНИВАТЬ. Набор %s" % name)
    L.append("   Начало висяка = W - длительность, а класс ТРЕБУЕТ длительность >= 0.25 W,")
    L.append("   то есть начало заперто в первых 75 процентах окна; длительности жмут")
    L.append("   сильнее. Ожидание 1/(W/720) у автора считает месяцы, куда начало попасть")
    L.append("   НЕ МОГЛО.")
    byc = {}
    for r in hos:
        byc.setdefault(r.get("cat", "-"), []).append(r)
    L.append("   каталог                       захв  мода  доля   месяцев  доля при")
    L.append("                                           мес.         дост.  равномерном")
    share, naive, honest, modes = [], [], [], {}
    for cat, rs in sorted(byc.items()):
        if len(rs) < 10:
            continue
        starts = [(r["W"] - r["Blong"]) for r in rs]
        b = {}
        for st in starts:
            k = int(st // MONTH_H)
            b[k] = b.get(k, 0) + 1
        top = max(b.values())
        kmode = max(b.items(), key=lambda kv: (kv[1], -kv[0]))[0]  # rank:ok - мода
        avail = max(1.0, (max(starts) - min(starts)) / MONTH_H + 1.0)
        W = med([r["W"] for r in rs])
        share.append(top / float(len(rs)))
        naive.append(1.0 / max(1.0, W / MONTH_H))
        honest.append(1.0 / avail)
        modes.setdefault(kmode, []).append(cat)
        L.append("   %-28s %5d %5d %5.1f%% %8.1f %11.1f%%"
                 % (cat[:28], len(rs), kmode, 100.0 * top / len(rs), avail, 100.0 / avail))
    if share:
        L.append("   МЕДИАНА доли в модальном месяце: %.1f%%" % (100.0 * med(share)))
        L.append("   ожидание У АВТОРА (1 месяц из всего окна):        %.1f%% -> превышение %.1f x"
                 % (100.0 * med(naive), med(share) / med(naive)))
        L.append("   ожидание по ДОСТУПНОМУ диапазону начал:           %.1f%% -> превышение %.1f x"
                 % (100.0 * med(honest), med(share) / med(honest)))
        L.append("   СОВПАДАЕТ ЛИ МОДАЛЬНЫЙ МЕСЯЦ МЕЖДУ КАТАЛОГАМИ (если да - один рыночный")
        L.append("   эпизод на весь набор; если нет - эпизод у каждого символа свой):")
        for k, cs in sorted(modes.items(), key=lambda kv: -len(kv[1])):   # rank:ok - показ
            L.append("      месяц %3d: каталогов %d  (%s)" % (k, len(cs), ", ".join(c[:18] for c in cs[:6])))
    L.append("")


def block_paired(name, work, L):
    """ПАРНЫЙ вердикт по правилу проекта: каталог против самого себя, счёт
    выиграло/проиграло/ничья, и колонка сделок. Автор сравнивал захваченных со
    здоровыми ПО ВСЕМУ НАБОРУ, смешивая символы и кампании, - а его же отчёт в
    разделе 5 запрещает это делать ('карточки разных кампаний в деньгах
    несравнимы'). Здесь то же сравнение, но внутри каталога."""
    byc = {}
    for r in work:
        if r["dep"] > 0:
            byc.setdefault(r.get("cat", "-"), []).append(r)
    L.append("=" * 78)
    L.append("7. ПАРНО, ВНУТРИ КАТАЛОГА: БЕДНА ЛИ СВОБОДНАЯ СТОРОНА ЗАХВАЧЕННОГО - %s" % name)
    L.append("   каталог                      n_зах n_здор  мед P_A/деп  мед P_A/деп  отнош  сделок  сделок")
    L.append("                                                  захвач.     здоровых          зах.   здор.")
    won = lost = tied = 0
    ratios = []
    for cat, rs in sorted(byc.items()):
        h = [r for r in rs if hostage(r)]
        n = [r for r in rs if not hostage(r)]
        if len(h) < 10 or len(n) < 10:
            continue
        mh = med([r["PA"] / r["dep"] for r in h])
        mn = med([r["PA"] / r["dep"] for r in n])
        rt = (mh / mn) if mn else float("nan")
        ratios.append(rt)
        if rt > 1.02:
            won += 1
        elif rt < 0.98:
            lost += 1
        else:
            tied += 1
        L.append("   %-28s %5d %6d %12.4f %12.4f %6.2f %7d %7d"
                 % (cat[:28], len(h), len(n), mh, mn, rt,
                    med([r["trades"] for r in h]), med([r["trades"] for r in n])))
    if ratios:
        L.append("   СЧЁТ: свободная сторона захваченного БОГАЧЕ в %d каталогах, БЕДНЕЕ в %d, "
                 "ничья в %d" % (won, lost, tied))
        L.append("   медиана отношения по каталогам: %.2f (у автора по набору целиком: "
                 "0.16 / 0.41 / 0.33)" % med(ratios))
    else:
        L.append("   каталогов с >= 10 карточками в обеих группах нет")
    L.append("")


def block_dead(name, dead, L):
    L.append("=" * 78)
    L.append("6. ВЫБРОШЕННЫЕ СМЕРТИ СЧЁТА - набор %s" % name)
    L.append("   Карточки со стоп-аутом исключены из переписи. Это ровно те случаи, где")
    L.append("   висяк оказался ФАТАЛЬНЫМ, а именно это слово и стоит в вопросе оператора.")
    if not dead:
        L.append("   таких карточек нет")
        L.append("")
        return
    so = sum(1 for r in dead if r["stopped"] is True)
    L.append("   карточек с разрывом тождества: %d; из них поле stop_out подтверждает "
             "смерть у %d" % (len(dead), so))
    lh = sum(1 for r in dead if hshare(r) >= HANG_SHARE)
    L.append("   у %d из %d (%.1f%%) слабая сторона держала висяк >= 25%% окна"
             % (lh, len(dead), pct(lh, len(dead))))
    L.append("   медиана итога карточки (net_profit_liquidation): %+.0f; медиана суммы "
             "сторон: %+.0f" % (med([r["liq"] for r in dead]),
                                med([r["sum_sides"] for r in dead])))
    L.append("")


# --------------------------------------------------------------------- проверка


def _cyc(direction, open_h, life_h, profit, closed=True):
    t0 = datetime.datetime(2025, 1, 1) + datetime.timedelta(hours=open_h)
    t1 = t0 + datetime.timedelta(hours=life_h)
    return {"direction": direction, "open_time": t0.isoformat(),
            "close_time": (t1.isoformat() if closed else None),
            "lifetime_hours": life_h, "profit": profit, "closed": closed}


def _card(cycles, liq=None, period=("2025-01-01", "2025-06-01"), dep=10000.0, stopped=False):
    tot = sum(c["profit"] for c in cycles)
    net = sum(c["profit"] for c in cycles if c["closed"])
    return {"symbol": "TESTPAIR", "test_runs": [{
        "period": list(period), "deposit": dep, "cycles": cycles,
        "net_profit": net, "trades": sum(1 for c in cycles if c["closed"]),
        "net_profit_liquidation": (tot if liq is None else liq),
        "stop_out": {"outcome": {"stopped_out": stopped}},
        "seismo": {"masked_hang_frac": 0.3}}]}


def self_test():
    bad = []
    W = 151 * 24.0
    r = row(_card([_cyc(1, i * 3.0, 2.0, 20.0) for i in range(50)]
                  + [_cyc(-1, 10.0, 0.60 * W, -1200.0, closed=False)]))
    if abs(r["W"] - W) > 1e-6:
        bad.append("окно %.1f вместо %.1f" % (r["W"], W))
    if not (abs(r["PA"] - 1000.0) < 1e-6 and abs(r["PB"] + 1200.0) < 1e-6):
        bad.append("стороны разобраны неверно PA=%.2f PB=%.2f" % (r["PA"], r["PB"]))
    if not hostage(r):
        bad.append("головной случай не опознан")

    # ПОДСУНУТАЯ ПОЛОМКА 1: считать сторону по ЗАКРЫТЫМ корзинам (net_profit).
    broken = dict(r)
    broken["PB"] = r["PBc"]
    if hostage(broken):
        bad.append("подложная величина (только закрытые) тоже опознала захват")

    # ПОДСУНУТАЯ ПОЛОМКА 2: наложение корзин одной стороны обязано быть ВИДНО.
    two = row(_card([_cyc(1, 0.0, 10.0, 1.0), _cyc(1, 5.0, 10.0, 1.0)]))
    if abs(two["ov"] - 5.0) > 1e-3:
        bad.append("наложение 5 ч не поймано: %.3f" % two["ov"])
    touch = row(_card([_cyc(1, 0.0, 10.0, 1.0), _cyc(1, 10.0, 10.0, 1.0)]))
    if touch["ov"] > 1e-6:
        bad.append("встык считается наложением: %.6f" % touch["ov"])

    # ПОДСУНУТАЯ ПОЛОМКА 3: rho отношения с его же знаменателем обязана быть -1,
    # иначе проверка пункта 4 ничего не доказывает.
    ps = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
    feat = [100.0 / p for p in ps]
    if abs(spearman(feat, ps) + 1.0) > 1e-9:
        bad.append("rho(1/p, p) не равна -1: %.4f" % spearman(feat, ps))
    # ... а при НЕЗАВИСИМОМ числителе она обязана остаться сильно отрицательной:
    nums = [5.0, 1.0, 9.0, 3.0, 7.0, 2.0, 8.0, 4.0]
    rr = spearman([n / p for n, p in zip(nums, ps)], ps)
    if not (rr < -0.4):
        bad.append("rho отношения со случайным числителем не отрицательна: %.3f" % rr)
    if abs(spearman(nums, ps)) > 0.6:
        bad.append("контрольный числитель сам по себе коррелирует: %.3f" % spearman(nums, ps))

    # ПОДСУНУТАЯ ПОЛОМКА 4: отсев популяций. Умерший счёт обязан отделиться.
    keep, nocyc, dead = populations([
        row(_card([_cyc(1, i * 3.0, 2.0, 20.0) for i in range(50)]
                  + [_cyc(-1, 10.0, 0.6 * W, -1200.0, closed=False)])),
        row(_card([])),
        row(_card([_cyc(1, i * 3.0, 2.0, 20.0) for i in range(50)], liq=-9999.0,
                  stopped=True))])
    if not (len(keep) == 1 and len(nocyc) == 1 and len(dead) == 1):
        bad.append("отсев популяций: %d/%d/%d" % (len(keep), len(nocyc), len(dead)))
    if dead and dead[0]["stopped"] is not True:
        bad.append("поле stop_out не прочитано")

    # ПОДСУНУТАЯ ПОЛОМКА 5: тождество 'кража >= 1.00' == 'итог <= 0'.
    ok = row(_card([_cyc(1, i * 3.0, 2.0, 20.0) for i in range(50)]
                   + [_cyc(-1, 10.0, 0.6 * W, -999.0, closed=False)]))
    if not (steal(ok) < 1.0 and ok["PA"] + ok["PB"] > 0):
        bad.append("тождество кража/итог нарушено на контрольной карточке")

    if bad:
        print("САМОПРОВЕРКА t364_census_audit: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t364_census_audit: OK - поймано 5 подсунутых поломок "
          "(счёт стороны по закрытым корзинам, пропущенное наложение, наложение встык, "
          "rho отношения с собственным знаменателем, неотсев умершего счёта).")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T364_census_ADVERSARIAL.txt"))
    ap.add_argument("--extra", default="", help="доп. каталоги через запятую (набор A)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    t0 = time.time()
    L = ["ВРАЖДЕБНАЯ ПРОВЕРКА T-364: перепись 'богатая сторона в заложниках'",
         "проверяемый отчёт: docs/reports/T364_hostage_census.txt",
         "проверяемый прибор: scripts/t364_hostage_census.py",
         "счёт независимый: карточки читаются заново, разбор свой, движок не звался.",
         ""]
    sets = [("B-паспорт-4года", catalogs("T215_PASSPORT_")),
            ("C-T274-платный", catalogs("T274_POOL_"))]
    if a.extra:
        sets.append(("A-каталоги-5мес-целиком", [c.strip() for c in a.extra.split(",")]))
    for name, cats in sets:
        rows, skip, read = read_set(cats)
        L.append("#" * 78)
        L.append("НАБОР %s: каталогов %d" % (name, len(cats)))
        keep, work, hos, dead = block_replicate(name, rows, skip, read, L)
        block_vacuity(name, work, L)
        block_decouple(name, work, L)
        block_paired(name, work, L)
        block_ratio(name, keep, L)
        block_month(name, hos, L)
        block_dead(name, dead, L)
    L.append("время счёта %.0f с" % (time.time() - t0))
    txt = chr(10).join(L) + chr(10)
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print(txt, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
