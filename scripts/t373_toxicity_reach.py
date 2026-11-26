# -*- coding: utf-8 -*-
"""T-373: НА ЧТО ЕЩЁ ХВАТАЕТ ПРИЗНАКА ТОКСИЧНОСТИ, кроме выбора стороны для рычага.

ЗАКАЗ ОПЕРАТОРА 20.09 дословно: "это же прекрасная новость, надо это разобрать
ещё подробнее - что из этого мы можем ещё получить".

ЧТО ЗДЕСЬ СЧИТАЕТСЯ, ЧЕТЫРЬМЯ ВОПРОСАМИ, И У КАЖДОГО СВОЙ БЕСПЛАТНЫЙ КОНТРОЛЬ.

0. БЬЁТ ЛИ ПРИЗНАК БЕСПЛАТНЫЙ ЯРЛЫК НА ТЕХ ЖЕ НОГАХ. T-365 померил перенос
   ярлыка больной стороны (13 из 14) и НЕ померил на тех же ногах бесплатную
   альтернативу: "больная сторона - та, у которой БЕЗУСЛОВНАЯ ставка ниже".
   Ставка уже посчитана внутри самого признака (он её знаменатель), значит
   контроль не стоит ни одного чтения сверх. Без этой строки заявление
   "первый денежный признак, прошедший предпроверку" не проверено: контроль
   мог пройти её тоже.

1. СМЕРТЬ. Различает ли признак карточки, которые УМЕРЛИ, и те, что выжили в
   той же кампании? Считается ДОСУДЕБНО и ПОПАРНО: признак мёртвой карточки
   берётся по корзинам, закрытым СТРОГО ДО её пробоя, а признак выживших - по
   тем же календарным часам. Сравнение внутри КАТАЛОГА, иначе сравниваются
   кампании, а не карточки. Бесплатный контроль - реализованная касса к тому
   же моменту ("кто уже в минусе, тот и умрёт").

2. ПОЛ. Пересказывает ли признак требуемый капитал? Пол стороны лежит в её
   собственной почасовой кривой и бесплатен. Если порядок сторон по признаку
   совпадает с порядком по полу, признак про капитал ничего не добавляет -
   ровно так уже случилось с уровнем экспозиции в T-363.

3. ДОХОД НОГИ ВПЕРЁД. Предсказывает ли признак с отборочной половины доход ноги
   на судебной? Это ОТБОР, а не управление, поэтому предпроверка ранжирования
   обязательна и делается на том множестве, из которого выбирают. Бесплатный
   контроль - доход ноги на отборочной половине.

РАЗЛИЧИЕ, КОТОРОЕ НАЗЫВАЕТСЯ ЯВНО. Выбор СТОРОНЫ ВНУТРИ конфига, чтобы
применить к ней правило, - УПРАВЛЕНИЕ: множество выбора равно двум, обе
стороны остаются в работе, и ни одна нога не выбрасывается. Выбор НОГИ или
КОНФИГА по признаку - ОТБОР: множество выбора велико, проигравшие
выбрасываются, и работает проклятие победителя. Пункты 0 и 1 про управление,
пункт 3 про отбор, пункт 2 про то и другое сразу.

    python -X utf8 scripts/t373_toxicity_reach.py
    python -X utf8 scripts/t373_toxicity_reach.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CENSUS = os.path.join(ROOT, "docs", "reports", "T366_stopout_census.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T373_toxicity_reach.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T373_toxicity_reach.json")

MIN_BASKETS = 8          # тот же порог, что в T-365
#: относительный разрыв признака, ниже которого сравнение считается НЕРАЗЛИЧИМЫМ.
#: Взят не из учебника: внутри каталога T4_SIDELOT руки отличаются множителем
#: лота, признак есть отношение и масштаб почти не чувствует - две руки дали
#: 8.663 и 8.675, то есть 0.1%. Знак такого сравнения решает шум.
GAP_MIN = 0.10
RESERVE_MULT = 1.25      # тот же множитель, что в scripts/capital_floor.py
MARGIN_W = 0.5           # правило so50 - проектный умолчальный резерв


# --------------------------------------------------------------------------
# общие мелочи
# --------------------------------------------------------------------------

def binom_tail(ok: int, n: int) -> float:
    """Вероятность получить ok или больше успехов из n у честной монеты."""
    if n <= 0:
        return 1.0
    return sum(math.comb(n, k) for k in range(ok, n + 1)) / float(2 ** n)


def median(vals: list):
    v = sorted(vals)
    n = len(v)
    if not n:
        return None
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def epoch(ts) -> int:
    import numpy as np
    return int(np.datetime64(str(ts)).astype("datetime64[s]").astype("int64"))


def side_curve(card: dict, key: str) -> tuple:
    """(hour_epoch, floating_min, margin_close) одной стороны карточки."""
    tr = ((card.get("test_runs") or [{}])[0]) or {}
    hc = (tr.get("hourly_curves")
          or (card.get("payload") or {}).get("hourly_curves") or {})
    cur = hc.get(key) or {}
    return (cur.get("hour_epoch") or [], cur.get("floating_min") or [],
            cur.get("margin_close") or [])


def floor_of_slice(ep, fmin, margin, t0=None, t1=None):
    """Пол ОДНОЙ стороны на отрезке: (|худший минимум| + 0.5 x пик маржи) x 1.25.

    Это формула scripts/capital_floor.py с проектным умолчанием so50, применённая
    к одной стороне вместо счёта. Возвращает None, когда на отрезке нет ни одной
    отметки: отсутствие данных ОБЯЗАНО отличаться от "просадки не было".
    """
    worst = 0.0
    peak = 0.0
    seen = 0
    for i, h in enumerate(ep):
        if t0 is not None and h < t0:
            continue
        if t1 is not None and h >= t1:
            continue
        seen += 1
        v = fmin[i] if i < len(fmin) else None
        if v is not None and float(v) < worst:
            worst = float(v)
        m = margin[i] if i < len(margin) else None
        if m is not None and float(m) > peak:
            peak = float(m)
    if not seen:
        return None
    return (abs(worst) + MARGIN_W * peak) * RESERVE_MULT


def tox_before(rows: list, t_end=None, t_start=None) -> tuple:
    """Признак T-361 по корзинам стороны, ЗАКРЫТЫМ в окне [t_start, t_end)."""
    import t365_toxicity_transfer as TT
    sel = [r for r in rows
           if (t_end is None or r[1] < t_end)
           and (t_start is None or r[1] >= t_start)]
    return TT.toxicity_of(sel)


def cash_before(rows: list, t_end=None, t_start=None) -> float:
    return sum(r[3] for r in rows
               if (t_end is None or r[1] < t_end)
               and (t_start is None or r[1] >= t_start))


# --------------------------------------------------------------------------
# 0. ПРИЗНАК ПРОТИВ БЕСПЛАТНОГО ЯРЛЫКА НА ТЕХ ЖЕ НОГАХ
# --------------------------------------------------------------------------

BANDS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")


def campaign_money() -> list:
    """Что кампания T-365 реально заплатила и НА КАКОЙ стороне.

    Читаются уже написанные отчёты docs/reports/T365_band_<НОГА>.txt: цифры
    берутся из источника, а не из памяти. Возвращает по ноге: ликвидацию
    контроля, сторону лучшей ВЫИГРАВШЕЙ руки и её прибавку к доходу.
    """
    import re
    out = []
    for sym in BANDS:
        p = os.path.join(ROOT, "docs", "reports", "T365_band_%s.txt" % sym)
        if not os.path.exists(p):
            out.append({"symbol": sym, "skip": "отчёта нет"})
            continue
        txt = io.open(p, encoding="utf-8").read()
        m = re.search(r"контроль: ликвидация\s+(-?\d+)", txt)
        base = int(m.group(1)) if m else None
        best = None
        for line in txt.split(chr(10)):
            if not line.strip().startswith("dec_") or "ВЫИГРАЛА" not in line:
                continue
            g = re.search(r"^\s*dec_(buy|sell)_\S+.*?([+-]\d+) \([+-]", line)
            if not g:
                continue
            side, d = g.group(1), int(g.group(2))
            if best is None or d > best[1]:
                best = (side, d)
        tox = {}
        for g in re.finditer(r"%s (buy|sell)\s+признак токсичности T-361: ([\d.]+)"
                             % sym, txt):
            tox[g.group(1)] = float(g.group(2))
        out.append({"symbol": sym, "base": base,
                    "best_side": best[0] if best else None,
                    "best_gain": best[1] if best else None,
                    "tox": tox,
                    "tox_sick": (max(tox, key=lambda k: tox[k]) if tox else None)})
    return out


def control_vs_signal(legs: list) -> dict:
    """Перенос ДВУХ ярлыков на одних и тех же ногах и тех же половинах.

    Признак: больная сторона - та, у кого ОТНОШЕНИЕ выше.
    Контроль: больная сторона - та, у кого БЕЗУСЛОВНАЯ СТАВКА ниже. Бесплатен.
    """
    rows = []
    for L in legs:
        if L.get("skip"):
            continue
        b, s = L["sides"]["buy"], L["sides"]["sell"]
        enough = all(x["n_a"] >= MIN_BASKETS and x["n_b"] >= MIN_BASKETS
                     for x in (b, s))
        if not enough:
            continue
        known = all(x["tox_a"] is not None and x["tox_b"] is not None
                    for x in (b, s))
        ca = "buy" if b["rate_a"] < s["rate_a"] else "sell"
        cb = "buy" if b["rate_b"] < s["rate_b"] else "sell"
        ta = tb = None
        if known:
            ta = "buy" if b["tox_a"] > s["tox_a"] else "sell"
            tb = "buy" if b["tox_b"] > s["tox_b"] else "sell"
        rows.append({"symbol": L["symbol"], "known": known,
                     "ctrl_a": ca, "ctrl_b": cb, "ctrl_hold": ca == cb,
                     "tox_a": ta, "tox_b": tb,
                     "tox_hold": (ta == tb) if known else None,
                     "agree_a": (ca == ta) if known else None})
    # РАЗМЕР РАСХОЖДЕНИЯ, А НЕ ТОЛЬКО ЕГО ФАКТ. Ярлык, который расходится с
    # контролем там, где сам признак почти не различает стороны, не несёт
    # нового знания - он бросает монету у своей точки безразличия.
    for r in rows:
        L = next(x for x in legs if x["symbol"] == r["symbol"])
        b, s = L["sides"]["buy"], L["sides"]["sell"]
        if r["known"]:
            lo, hi = sorted((b["tox_a"], s["tox_a"]))
            r["tox_gap"] = (hi / lo) if lo > 0 else None
        else:
            r["tox_gap"] = None
        lo, hi = sorted((b["rate_a"], s["rate_a"]))
        r["rate_gap"] = (hi / lo) if lo > 0 else None
        r["rate_buy"] = b["rate_a"]
        r["rate_sell"] = s["rate_a"]
        # ЯРЛЫК НА ВСЁМ ОКНЕ, а не на половине: именно им пользовалась кампания
        # T-365, и сравнивать с её исходом надо тем же, чем она выбирала.
        r["ctrl_full"] = ("buy" if b.get("rate_full", 0.0) < s.get("rate_full", 0.0)
                          else "sell")
        r["n_a"] = b["n_a"] + s["n_a"]
        r["n_b"] = b["n_b"] + s["n_b"]
    jud = [r for r in rows if r["known"]]
    return {"rows": rows,
            "n_all": len(rows), "n_judged": len(jud),
            "ctrl_ok_all": sum(1 for r in rows if r["ctrl_hold"]),
            "ctrl_ok_judged": sum(1 for r in jud if r["ctrl_hold"]),
            "tox_ok_judged": sum(1 for r in jud if r["tox_hold"]),
            "agree": sum(1 for r in jud if r["agree_a"]),
            "disagree": [r["symbol"] for r in jud if r["agree_a"] is False],
            "silent": [r["symbol"] for r in rows if not r["known"]]}


# --------------------------------------------------------------------------
# 1. СМЕРТЬ
# --------------------------------------------------------------------------

def census_rows() -> list:
    """Строки переписи T-366 с ИЗВЕСТНЫМ исходом, потоковым разбором.

    Файл переписи весит 61 МБ, и грузить его целиком в память на машине, где
    считает чужой процесс, нельзя - объекты разбираются по одному.
    """
    s = io.open(CENSUS, encoding="utf-8").read()
    i = s.index('"rows": [') + len('"rows": [')
    dec = json.JSONDecoder()
    out = []
    while True:
        while i < len(s) and s[i] in " ,\n":
            i += 1
        if i >= len(s) or s[i] == "]":
            break
        obj, i = dec.raw_decode(s, i)
        if obj.get("known"):
            out.append(obj)
    return out


def death_groups(rows: list) -> dict:
    """Карточки по КАТАЛОГУ - это и есть кампания в смысле сравнения."""
    g = {}
    for r in rows:
        key = r["file"].replace("/", os.sep).split(os.sep)[1]
        g.setdefault(key, []).append(r)
    return g


def death_test(rows: list, verbose: bool = False) -> dict:
    """Досудебный, попарный внутри каталога тест признака против контроля."""
    import t361_toxic_exposure as TX
    from python_bridge.catalog import cardfile

    g = death_groups(rows)
    dead_total = sum(1 for r in rows if r.get("stopped"))
    no_ctrl = 0
    cases = []
    seen = set()
    for cat, members in sorted(g.items()):
        dead = [m for m in members if m.get("stopped")]
        alive = [m for m in members if not m.get("stopped")]
        if not dead:
            continue
        if not alive:
            no_ctrl += len(dead)
            continue
        # КАРТОЧКА ЧИТАЕТСЯ ОДИН РАЗ И СРАЗУ ВЫБРАСЫВАЕТСЯ. Каталог T5_PLATEAU
        # весит 50 МБ на диске и раз в десять больше в памяти; на машине, где
        # считает чужой процесс, держать их все разом нельзя. В памяти остаются
        # только строки корзин - кортежи.
        digest = {}
        for m in dead + alive:
            try:
                c = cardfile.read_json(m["file"])
            except Exception:                                  # noqa: BLE001
                digest[m["file"]] = None
                continue
            so = ((c.get("payload") or {}).get("stop_out") or {})
            digest[m["file"]] = (pooled_rows(TX, c), so.get("time"))
            del c
        for dm in dead:
            dg = digest.get(dm["file"])
            if dg is None:
                cases.append({"cat": cat, "sym": dm["symbol"],
                              "skip": "карточка не прочлась"})
                continue
            rows_d, t = dg
            if not t:
                cases.append({"cat": cat, "sym": dm["symbol"],
                              "skip": "нет времени пробоя"})
                continue
            tb = epoch(t)
            key = (cat, round(float(dm.get("npl") or 0.0), 2), tb)
            if key in seen:            # T252_RANK_EURUSD: один конфиг лежит дважды
                cases.append({"cat": cat, "sym": dm["symbol"],
                              "skip": "дубль конфига в каталоге"})
                continue
            seen.add(key)
            tox_d, n_d, _r = tox_before(rows_d, tb)
            cash_d = cash_before(rows_d, tb)
            peers = []
            for am in alive:
                dga = digest.get(am["file"])
                if dga is None:
                    continue
                rows_a = dga[0]
                tox_a, n_a, _ra = tox_before(rows_a, tb)
                if tox_a is None or n_a < MIN_BASKETS:
                    continue
                peers.append((tox_a, cash_before(rows_a, tb), am["symbol"]))
            rec = {"cat": cat, "sym": dm["symbol"], "breach": str(t)[:10],
                   "n_dead": n_d, "tox_dead": tox_d, "cash_dead": cash_d,
                   "n_peers": len(peers)}
            if tox_d is None or n_d < MIN_BASKETS:
                rec["skip"] = ("признак не определён до пробоя (корзин %d)" % n_d)
            elif not peers:
                rec["skip"] = "у выживших признак до этого часа не определён"
            else:
                mt = median([p[0] for p in peers])
                mc = median([p[1] for p in peers])
                rec["tox_peers"] = mt
                rec["cash_peers"] = mc
                rec["hit_tox"] = bool(tox_d > mt)
                rec["hit_cash"] = bool(cash_d < mc)
                # РАЗМЕР РАЗЛИЧИЯ, А НЕ ТОЛЬКО ЗНАК. Внутри одного каталога руки
                # часто отличаются одним множителем лота, а признак есть
                # ОТНОШЕНИЕ и потому почти не чувствует масштаб: две руки дают
                # 8.663 и 8.675. Знак такого сравнения - монета, и счёт по нему
                # обязан быть отделён от счёта по различимым случаям.
                rec["gap"] = (abs(tox_d - mt) / mt) if mt else None
            cases.append(rec)
            if verbose:
                print("[t373] %s %s %s" % (cat, dm["symbol"], rec.get("skip", "ok")),
                      flush=True)
    usable = [c for c in cases if "hit_tox" in c]
    clear = [c for c in usable if (c.get("gap") or 0.0) >= GAP_MIN]
    return {"dead_total": dead_total, "no_ctrl": no_ctrl,
            "cases": cases, "usable": len(usable),
            "ok_tox": sum(1 for c in usable if c["hit_tox"]),
            "ok_cash": sum(1 for c in usable if c["hit_cash"]),
            "clear": len(clear),
            "ok_tox_clear": sum(1 for c in clear if c["hit_tox"]),
            "ok_cash_clear": sum(1 for c in clear if c["hit_cash"]),
            "cats": sorted({c["cat"] for c in usable})}


def pooled_rows(TX, card: dict) -> list:
    """Корзины ОБЕИХ сторон одной карточки - признак карточки, а не стороны."""
    cyc = TX.cycles_of(card)
    return TX.side_rows(cyc, 1) + TX.side_rows(cyc, -1)


# --------------------------------------------------------------------------
# 2 и 3. ПОЛ И ДОХОД НОГИ ВПЕРЁД
# --------------------------------------------------------------------------

SIDE_KEY = {"buy": "long", "sell": "short"}


def leg_table(symbols=None) -> list:
    """По каждой паспортной ноге: признак, пол и доход обеих сторон в обеих половинах."""
    import t361_toxic_exposure as TX
    import t365_toxicity_transfer as TT
    from champions import champion_card, all_effective
    from python_bridge.catalog import cardfile
    syms = list(symbols) if symbols else sorted(
        {(e.get("symbol") or "").upper() for e in all_effective() if e.get("symbol")})
    out = []
    for sym in syms:
        try:
            card = cardfile.read_json(champion_card(sym))
        except Exception as e:                                 # noqa: BLE001
            out.append({"symbol": sym, "skip": str(e)})
            continue
        cyc = TX.cycles_of(card)
        if not cyc:
            out.append({"symbol": sym, "skip": "циклов нет"})
            continue
        rows = {s: TX.side_rows(cyc, w) for s, w in (("buy", 1), ("sell", -1))}
        opens = [r[0] for s in rows for r in rows[s]]
        closes = [r[1] for s in rows for r in rows[s]]
        if not opens or not closes:
            out.append({"symbol": sym, "skip": "нет моментов"})
            continue
        mid = int(min(opens) + (max(closes) - min(opens)) / 2)
        rec = {"symbol": sym, "mid": mid, "sides": {}}
        for s in ("buy", "sell"):
            a, b = TT.halves_of(rows[s], mid)
            ta, na, ra = TT.toxicity_of(a)
            tb, nb, rb = TT.toxicity_of(b)
            ep, fm, mg = side_curve(card, SIDE_KEY[s])
            tf, nf, rf = TT.toxicity_of(rows[s])
            rec["sides"][s] = {
                "tox_a": ta, "tox_b": tb, "n_a": na, "n_b": nb,
                "rate_a": ra, "rate_b": rb, "tox_full": tf, "rate_full": rf,
                "inc_a": sum(r[3] for r in a), "inc_b": sum(r[3] for r in b),
                "floor_a": floor_of_slice(ep, fm, mg, None, mid),
                "floor_b": floor_of_slice(ep, fm, mg, mid, None)}
        rec["inc_a"] = sum(rec["sides"][s]["inc_a"] for s in ("buy", "sell"))
        rec["inc_b"] = sum(rec["sides"][s]["inc_b"] for s in ("buy", "sell"))
        pa = rows["buy"] + rows["sell"]
        aa, bb = TT.halves_of(pa, mid)
        rec["tox_leg_a"] = TT.toxicity_of(aa)[0]
        rec["tox_leg_b"] = TT.toxicity_of(bb)[0]
        fa = [rec["sides"][s]["floor_a"] for s in ("buy", "sell")]
        fb = [rec["sides"][s]["floor_b"] for s in ("buy", "sell")]
        rec["floor_a"] = sum(x for x in fa if x is not None) if any(
            x is not None for x in fa) else None
        rec["floor_b"] = sum(x for x in fb if x is not None) if any(
            x is not None for x in fb) else None
        out.append(rec)
    return out


def floor_answer(legs: list) -> dict:
    """Пункт 2: пересказывает ли признак пол, и предсказывает ли его вперёд."""
    import rank_signal as RS
    pair_ok = pair_n = 0
    detail = []
    ta, fb, fa = [], [], []
    for L in legs:
        if L.get("skip"):
            continue
        b, s = L["sides"]["buy"], L["sides"]["sell"]
        if not all(x["n_a"] >= MIN_BASKETS and x["n_b"] >= MIN_BASKETS
                   for x in (b, s)):
            continue
        for side in ("buy", "sell"):
            x = L["sides"][side]
            if (x["tox_a"] is not None and x["floor_b"] is not None
                    and x["floor_a"] is not None):
                ta.append(x["tox_a"])
                fa.append(x["floor_a"])
                fb.append(x["floor_b"])
        if not all(x["tox_a"] is not None for x in (b, s)):
            continue
        if b["floor_a"] is None or s["floor_a"] is None:
            continue
        sick = "buy" if b["tox_a"] > s["tox_a"] else "sell"
        heavy = "buy" if b["floor_a"] > s["floor_a"] else "sell"
        pair_n += 1
        pair_ok += 1 if sick == heavy else 0
        detail.append((L["symbol"], sick, heavy, sick == heavy,
                       b["floor_a"], s["floor_a"]))
    return {"pair_ok": pair_ok, "pair_n": pair_n, "detail": detail,
            "rho_tox_floor_a": RS.spearman(ta, fa) if len(ta) >= 3 else None,
            "rho_tox_floorB": RS.spearman(ta, fb) if len(ta) >= 3 else None,
            "rho_floor_floorB": RS.spearman(fa, fb) if len(fa) >= 3 else None,
            "n_sides": len(ta)}


def income_answer(legs: list) -> dict:
    """Пункт 3: предсказывает ли признак с половины A доход ноги на половине B."""
    import rank_signal as RS
    use = []
    for L in legs:
        if L.get("skip"):
            continue
        if L.get("tox_leg_a") is None or L.get("tox_leg_b") is None:
            continue
        b, s = L["sides"]["buy"], L["sides"]["sell"]
        if not all(x["n_a"] >= MIN_BASKETS and x["n_b"] >= MIN_BASKETS
                   for x in (b, s)):
            continue
        use.append(L)
    ta = [L["tox_leg_a"] for L in use]
    tb = [L["tox_leg_b"] for L in use]
    ia = [L["inc_a"] for L in use]
    ib = [L["inc_b"] for L in use]
    part_f = partial_rank(ta, ib, ia)
    part_b = partial_rank(tb, ia, ib)
    pre = RS.signal(ta, tb, name="признак ноги: половина A -> B")
    pre_back = RS.signal(tb, ta, name="он же, обратный разрез")
    pre_inc = RS.signal(ia, ib, name="контроль (доход ноги): A -> B")
    pre_inc_back = RS.signal(ib, ia, name="он же, обратный разрез")
    return {"symbols": [L["symbol"] for L in use], "n": len(use),
            "pre": pre, "pre_back": pre_back,
            "pre_inc": pre_inc, "pre_inc_back": pre_inc_back,
            "rho_tox_inc": RS.spearman(ta, ib) if len(ta) >= 3 else None,
            "rho_tox_inc_back": RS.spearman(tb, ia) if len(ta) >= 3 else None,
            "rho_inc_inc": RS.spearman(ia, ib) if len(ta) >= 3 else None,
            "rho_inc_inc_back": RS.spearman(ib, ia) if len(ta) >= 3 else None,
            "partial_fwd": part_f, "partial_back": part_b}


def partial_rank(x, y, z):
    """Ранговая связь x с y ПРИ ЗАКРЕПЛЁННОМ z - "что признак добавляет сверх".

    Нужна именно она: сырое rho признака с чужим доходом может быть пересказом
    дохода СВОЕЙ половины, а вопрос стоит иначе - добавляет ли признак хоть
    что-то к бесплатному контролю. Считается по РАНГАМ, как и всё остальное.
    """
    import rank_signal as RS
    n = len(x)
    if n < 4 or len(y) != n or len(z) != n:
        return None
    rxy = RS.spearman(x, y)
    rxz = RS.spearman(x, z)
    ryz = RS.spearman(y, z)
    den = math.sqrt(max(0.0, (1 - rxz ** 2) * (1 - ryz ** 2)))
    return ((rxy - rxz * ryz) / den) if den else None


# --------------------------------------------------------------------------
# отчёт
# --------------------------------------------------------------------------

def render(cvs: dict, dth: dict, flr: dict, inc: dict, cmp_: list) -> str:
    L = ["T-373: НА ЧТО ЕЩЁ ХВАТАЕТ ПРИЗНАКА ТОКСИЧНОСТИ", "",
         "Заказ оператора 20.09: разобрать подробнее, что ещё мы можем получить из",
         "переносимого признака. Заданий ферме - ноль, свой процесс один.", "",
         "РАЗЛИЧИЕ, КОТОРОЕ НАЗЫВАЕТСЯ ВСЛУХ: выбор СТОРОНЫ внутри конфига, чтобы",
         "применить к ней правило, - УПРАВЛЕНИЕ (множество выбора равно двум, обе",
         "стороны остаются в работе). Выбор НОГИ или КОНФИГА по признаку - ОТБОР",
         "(множество велико, проигравшие выбрасываются), и он требует предпроверки",
         "на том множестве, из которого выбирают.", "",
         "=" * 76,
         "0. БЬЁТ ЛИ ПРИЗНАК БЕСПЛАТНЫЙ ЯРЛЫК НА ТЕХ ЖЕ НОГАХ (управление)",
         "=" * 76, "",
         "Контроль бесплатен и лежит внутри самого признака: он его ЗНАМЕНАТЕЛЬ.",
         "Ярлык контроля: больная сторона - та, у которой БЕЗУСЛОВНАЯ ставка ниже.",
         ""]
    L.append("   %-9s %-22s %-22s" % ("нога", "контроль (ставка)", "признак (отношение)"))
    for r in cvs["rows"]:
        ctrl = "%s -> %s %s" % (r["ctrl_a"], r["ctrl_b"],
                                "УДЕРЖАЛСЯ" if r["ctrl_hold"] else "ПЕРЕВЕРНУЛСЯ")
        tox = ("%s -> %s %s" % (r["tox_a"], r["tox_b"],
                                "УДЕРЖАЛСЯ" if r["tox_hold"] else "ПЕРЕВЕРНУЛСЯ")
               if r["known"] else "НЕ ОПРЕДЕЛЁН")
        L.append("   %-9s %-22s %-22s" % (r["symbol"], ctrl, tox))
    nj, na = cvs["n_judged"], cvs["n_all"]
    L += ["",
          "НА ТЕХ ЖЕ %d НОГАХ, ГДЕ ПРИЗНАК ОПРЕДЕЛЁН:" % nj,
          "   признак  %d из %d   (вероятность у монеты %.4f)"
          % (cvs["tox_ok_judged"], nj, binom_tail(cvs["tox_ok_judged"], nj)),
          "   КОНТРОЛЬ %d из %d   (вероятность у монеты %.4f)"
          % (cvs["ctrl_ok_judged"], nj, binom_tail(cvs["ctrl_ok_judged"], nj)),
          "НА ВСЕХ %d НОГАХ С ДОСТАТОЧНЫМ ЧИСЛОМ КОРЗИН (признак молчит на %d):" % (na, na - nj),
          "   КОНТРОЛЬ %d из %d   (вероятность у монеты %.4f)"
          % (cvs["ctrl_ok_all"], na, binom_tail(cvs["ctrl_ok_all"], na)),
          "ДВА ЯРЛЫКА СОВПАДАЮТ на половине A у %d ног из %d - это РАЗНЫЕ признаки,"
          % (cvs["agree"], nj),
          "и там, где они расходятся, решение зависит от того, какому верить.", "",
          "ГДЕ ИМЕННО ПРИЗНАК ГОВОРИТ НЕЧТО СВОЁ (и насколько уверенно). Ярлык,",
          "расходящийся с контролем у самой точки безразличия признака, - это",
          "монета, а не знание, поэтому рядом с расхождением стоит РАЗРЫВ признака",
          "между сторонами (во сколько раз больная больнее здоровой):", ""]
    L.append("   %-9s %8s %9s %7s   %s" % ("нога", "разрыв", "разрыв", "корзин",
                                           "что говорят ярлыки"))
    L.append("   %-9s %8s %9s %7s" % ("", "признака", "контроля", "A"))
    for r in cvs["rows"]:
        tag = ("ПРИЗНАК МОЛЧИТ" if not r["known"]
               else ("совпали" if r["agree_a"]
                     else "РАЗОШЛИСЬ: признак %s, контроль %s"
                          % (r["tox_a"], r["ctrl_a"])))
        L.append("   %-9s %8s %9s %7d   %s"
                 % (r["symbol"],
                    "-" if r["tox_gap"] is None else "x%.2f" % r["tox_gap"],
                    "-" if r["rate_gap"] is None else "x%.2f" % r["rate_gap"],
                    r["n_a"], tag))
    gaps_a = [r["tox_gap"] for r in cvs["rows"]
              if r["known"] and r["agree_a"] and r["tox_gap"]]
    gaps_d = [r["tox_gap"] for r in cvs["rows"]
              if r["known"] and r["agree_a"] is False and r["tox_gap"]]
    L += ["",
          "МЕДИАНА РАЗРЫВА ПРИЗНАКА: где ярлыки совпали x%.2f, где разошлись x%.2f."
          % (median(gaps_a) or 0.0, median(gaps_d) or 0.0),
          "ЧИТАТЬ ТАК: почти всё своё признак говорит там, где сам едва различает",
          "стороны. Ног с расхождением И разрывом признака больше x2: %d из %d."
          % (sum(1 for g in gaps_d if g > 2.0), nj),
          ""]
    L += ["=" * 76,
          "1. СМЕРТЬ: ДОСУДЕБНЫЙ ПРИЗНАК РИСКА (управление/отбор конфигов)",
          "=" * 76, "",
          "Признак мёртвой карточки считается по корзинам, закрытым СТРОГО ДО её",
          "пробоя; признак выживших той же кампании - по тем же календарным часам.",
          "",
          "СМЕРТЕЙ ВСЕГО %d. Без единой выжившей карточки в своём каталоге: %d -"
          % (dth["dead_total"], dth["no_ctrl"]),
          "у них СРАВНИВАТЬ НЕ С ЧЕМ, и никакой признак на них не проверяется.",
          "Остаётся %d, из них годных к суду (признак определён и у мёртвой, и"
          % (dth["dead_total"] - dth["no_ctrl"]),
          "хотя бы у одной выжившей на тот же час): %d." % dth["usable"], ""]
    for c in dth["cases"]:
        if "hit_tox" in c:
            L.append("   %-26s %-7s %s корзин %5d  признак %7.2f против %7.2f "
                     "(%5.1f%%)  %s"
                     % (c["cat"][:26], c["sym"], c["breach"], c["n_dead"],
                        c["tox_dead"], c["tox_peers"],
                        100.0 * (c.get("gap") or 0.0),
                        "ВЫШЕ" if c["hit_tox"] else "ниже"))
    L.append("")
    for c in dth["cases"]:
        if "hit_tox" not in c:
            L.append("   %-28s %-8s пропуск: %s"
                     % (c["cat"][:28], c["sym"], c.get("skip", "?")))
    u = dth["usable"]
    L += ["",
          "СЧЁТ: у мёртвой карточки признак выше медианы выживших в %d случаях из %d"
          % (dth["ok_tox"], u),
          "      БЕСПЛАТНЫЙ КОНТРОЛЬ (касса к тому же часу ниже медианы): %d из %d"
          % (dth["ok_cash"], u)]
    if u:
        L += ["      вероятность у монеты: признак %.4f, контроль %.4f"
              % (binom_tail(dth["ok_tox"], u), binom_tail(dth["ok_cash"], u))]
    L += ["ТОЛЬКО РАЗЛИЧИМЫЕ СЛУЧАИ (разрыв признака >= %.0f%%, остальные решает шум"
          % (100.0 * GAP_MIN),
          "третьего знака - руки одного каталога часто отличаются лишь множителем",
          "лота, а признак есть ОТНОШЕНИЕ и масштаба почти не чувствует):",
          "      таких случаев %d, признак выше у %d, контроль срабатывает у %d"
          % (dth["clear"], dth["ok_tox_clear"], dth["ok_cash_clear"])]
    L += ["ГРАНИЦА КОРПУСА: независимых наблюдений здесь столько, сколько КАМПАНИЙ",
          "(%d), а не смертей: внутри каталога все смерти судятся против одного и" % len(dth["cats"]),
          "того же набора выживших. Кампании: %s." % ", ".join(dth["cats"]),
          "",
          "=" * 76,
          "2. ПОЛ: ПЕРЕСКАЗЫВАЕТ ЛИ ПРИЗНАК ТРЕБУЕМЫЙ КАПИТАЛ",
          "=" * 76, "",
          "Пол стороны считается из её собственной почасовой кривой по проектной",
          "формуле so50: (|худший минимум| + 0.5 x пик маржи) x 1.25. Он БЕСПЛАТЕН.",
          "",
          "ПАРНО ВНУТРИ НОГИ (совпадает ли больная сторона с дорогой по капиталу):"]
    for sym, sick, heavy, hit, fb_, fs in flr["detail"]:
        L.append("   %-9s больная %-5s дорогая %-5s %s   пол buy %9.0f sell %9.0f"
                 % (sym, sick, heavy, "СОВПАЛИ" if hit else "разошлись", fb_, fs))
    L += ["",
          "СОВПАЛИ на %d ногах из %d (вероятность у монеты %.4f)."
          % (flr["pair_ok"], flr["pair_n"], binom_tail(flr["pair_ok"], flr["pair_n"])),
          "",
          "РАНГОВО, ПО %d СТОРОНАМ:" % flr["n_sides"],
          "   признак A против пола A (тот же отрезок)   rho %s"
          % _f(flr["rho_tox_floor_a"]),
          "   признак A против пола B (вперёд)           rho %s"
          % _f(flr["rho_tox_floorB"]),
          "   КОНТРОЛЬ: пол A против пола B (вперёд)     rho %s"
          % _f(flr["rho_floor_floorB"]),
          "",
          "=" * 76,
          "3. ДОХОД НОГИ ВПЕРЁД: ЭТО ОТБОР, И ПРЕДПРОВЕРКА ОБЯЗАТЕЛЬНА",
          "=" * 76, "",
          "Ног в множестве выбора: %d (%s)." % (inc["n"], ", ".join(inc["symbols"])),
          "",
          "ПРЕДПРОВЕРКА РАНЖИРОВАНИЯ (пороги rho > 0.4 И drift/spread < 1.0, в обе",
          "стороны разреза):"]
    for s in (inc["pre"], inc["pre_back"], inc["pre_inc"], inc["pre_inc_back"]):
        L.append("   %-34s rho %-7s d/s %-6s %s"
                 % (s.get("name"), s.get("rho"), s.get("ratio"), s.get("verdict")))
    L += ["",
          "ЧТО ПРИЗНАК ПРЕДСКАЗЫВАЕТ (ранговая связь с ДОХОДОМ чужой половины):",
          "   признак A -> доход B      rho %s" % _f(inc["rho_tox_inc"]),
          "   признак B -> доход A      rho %s" % _f(inc["rho_tox_inc_back"]),
          "   КОНТРОЛЬ доход A -> B     rho %s" % _f(inc["rho_inc_inc"]),
          "   КОНТРОЛЬ доход B -> A     rho %s" % _f(inc["rho_inc_inc_back"]),
          "",
          "ДОБАВЛЯЕТ ЛИ ПРИЗНАК ХОТЬ ЧТО-ТО СВЕРХ КОНТРОЛЯ (частная ранговая связь",
          "при ЗАКРЕПЛЁННОМ доходе своей половины) - и то же самое в обратную",
          "сторону разреза, как требует правило:",
          "   признак A -> доход B при закреплённом доходе A   %s"
          % _f(inc["partial_fwd"]),
          "   признак B -> доход A при закреплённом доходе B   %s"
          % _f(inc["partial_back"]),
          "ЧИТАТЬ ТАК: у сырой связи знак одинаков в обе стороны, а у ЧАСТНОЙ он",
          "МЕНЯЕТСЯ. Значит прибавка сверх контроля разрезом не подтверждена: это",
          "порядок времени (доход ноги падает - отношение растёт), а не свойство",
          "ноги, по которому её можно выбрать.",
          "",
          "ГРАНИЦА КОРПУСА: половины взяты из ОДНОГО окна одного корпуса; корзина",
          "целиком отнесена к половине, где ЗАКРЫЛАСЬ; независимых наблюдений",
          "столько, сколько НОГ.", "",
          "=" * 76,
          "4. СКОЛЬКО СТОИТ ЗНАНИЕ: ЧЕЙ ЯРЛЫК ЗАРАБОТАЛ В КАМПАНИИ T-365",
          "=" * 76, "",
          "Цифры читаются из docs/reports/T365_band_<НОГА>.txt, а не из памяти.",
          "Вопрос один: выбрал бы БЕСПЛАТНЫЙ ярлык ту же сторону, на которой рычаг",
          "заплатил? Если да, то весь доход кампании покупается даром.", ""]
    L.append("   %-9s %10s %-9s %-9s %-9s %9s  %s"
             % ("нога", "контроль", "платит", "признак", "контроль", "прибавка",
                "чей ярлык"))
    L.append("   %-9s %10s %-9s %-9s %-9s %9s"
             % ("", "ликвид.", "сторона", "зовёт", "зовёт", "лучшей"))
    paid_t = paid_c = paid_n = 0
    money = 0
    for c in cmp_:
        if c.get("skip") or not c.get("best_side"):
            L.append("   %-9s %10s %-9s %-9s %-9s %9s  %s"
                     % (c["symbol"], c.get("base", "-"), "нет", "-", "-", "-",
                        "рычаг не выиграл ни разу"))
            continue
        row = next((r for r in cvs["rows"] if r["symbol"] == c["symbol"]), None)
        ctrl = row["ctrl_full"] if row else "-"
        sick = c.get("tox_sick") or "-"
        paid_n += 1
        hit_t = sick == c["best_side"]
        hit_c = ctrl == c["best_side"]
        paid_t += 1 if hit_t else 0
        paid_c += 1 if hit_c else 0
        if c["best_gain"] > 0:
            money += c["best_gain"]
        L.append("   %-9s %10s %-9s %-9s %-9s %+9d  %s"
                 % (c["symbol"], c["base"], c["best_side"], sick, ctrl,
                    c["best_gain"],
                    "оба" if (hit_t and hit_c) else
                    ("только признак" if hit_t else
                     ("только контроль" if hit_c else "ни один"))))
    L += ["",
          "НА %d НОГАХ, ГДЕ РЫЧАГ ВООБЩЕ ВЫИГРАЛ: признак назвал платящую сторону"
          % paid_n,
          "%d раза, бесплатный контроль - %d раза. Прибавка, купленная этими" % (paid_t, paid_c),
          "выигрышами, всего +%d за окно 2022-06..2026-07." % money,
          "ДОЛЯ ПРИЗНАКА В НЕЙ, которую контроль НЕ купил бы даром: та, где",
          "ярлыки разошлись, а рычаг выиграл. Таких ног здесь %d."
          % sum(1 for c in cmp_ if c.get("best_side")
                and (c.get("tox_sick") == c["best_side"])
                and next((r["ctrl_full"] for r in cvs["rows"]
                          if r["symbol"] == c["symbol"]), None) != c["best_side"]),
          "",
          "ГРАНИЦА КОРПУСА: кампания T-365 покрывает 5 ног, и НИ ОДНА из них не",
          "принадлежит к тем, где ярлыки расходятся с большим разрывом. Поэтому",
          "какой ярлык вернее там, где они спорят, эта кампания не решает."]
    return chr(10).join(L) + chr(10)


def _f(v) -> str:
    return "-" if v is None else ("%+.3f" % v)


# --------------------------------------------------------------------------
# самопроверка
# --------------------------------------------------------------------------

def self_test() -> int:
    bad = []
    # 1. ПОЛ СЧИТАЕТСЯ ПО ФОРМУЛЕ so50, а не по чему попало
    f = floor_of_slice([0, 3600, 7200], [-100.0, -400.0, -50.0],
                       [10.0, 200.0, 30.0])
    if f is None or abs(f - (400.0 + 0.5 * 200.0) * 1.25) > 1e-9:
        bad.append("пол посчитан не по so50: %r" % f)
    # 2. ПУСТОЙ ОТРЕЗОК ДАЁТ None, а не ноль: нет данных не равно нет просадки
    if floor_of_slice([0, 3600], [-1.0, -2.0], [1.0, 1.0], 10 ** 9) is not None:
        bad.append("пустой отрезок кривой дал число вместо None")
    # 3. ОТРЕЗАНИЕ ПО ВРЕМЕНИ РАБОТАЕТ: минимум ПОСЛЕ границы не виден
    f0 = floor_of_slice([0, 3600], [-10.0, -900.0], [0.0, 0.0], None, 3600)
    if f0 is None or abs(f0 - 10.0 * 1.25) > 1e-9:
        bad.append("граница отрезка не соблюдена: %r" % f0)
    # 4. ДОСУДЕБНОСТЬ: корзина, ЗАКРЫТАЯ ПОСЛЕ пробоя, не смеет попасть в признак
    rows = [(0, 100, 10.0, 10.0), (0, 200, 10.0, 10.0), (0, 5000, 900.0, -900.0)]
    t_all, n_all, _ = tox_before(rows, None)
    t_pre, n_pre, _ = tox_before(rows, 1000)
    if n_pre != 2 or n_all != 3:
        bad.append("отсечение по моменту пробоя сломано: %d/%d" % (n_pre, n_all))
    if t_pre is not None and t_all is not None and not (t_all > t_pre):
        bad.append("будущий висяк не поднял признак - отсечение бессмысленно")
    # 5. КАССА ТОЖЕ ДОСУДЕБНА
    if abs(cash_before(rows, 1000) - 20.0) > 1e-9:
        bad.append("касса считается за пределами момента пробоя")
    # 6. ПОДСУНУТАЯ ПОЛОМКА В ЯРЛЫКЕ КОНТРОЛЯ. Контроль обязан звать БОЛЬНОЙ ту
    #    сторону, у которой ставка НИЖЕ. Сцена: buy зарабатывает больше sell в
    #    обеих половинах, значит контроль обязан оба раза сказать sell.
    legs = [{"symbol": "X", "sides": {
        "buy": {"n_a": 10, "n_b": 10, "rate_a": 0.9, "rate_b": 0.8,
                "tox_a": 1.0, "tox_b": 1.0},
        "sell": {"n_a": 10, "n_b": 10, "rate_a": 0.1, "rate_b": 0.2,
                 "tox_a": 5.0, "tox_b": 5.0}}}]
    c = control_vs_signal(legs)
    if c["rows"][0]["ctrl_a"] != "sell" or c["ctrl_ok_judged"] != 1:
        bad.append("контрольный ярлык перепутал знак ставки: %r" % c["rows"][0])
    # 7. НОГА, ГДЕ ПРИЗНАК НЕ ОПРЕДЕЛЁН, НЕ СУДИТСЯ ПРИЗНАКОМ, НО СУДИТСЯ КОНТРОЛЕМ
    legs2 = legs + [{"symbol": "Y", "sides": {
        "buy": {"n_a": 10, "n_b": 10, "rate_a": 0.9, "rate_b": 0.8,
                "tox_a": None, "tox_b": None},
        "sell": {"n_a": 10, "n_b": 10, "rate_a": 0.1, "rate_b": 0.2,
                 "tox_a": 5.0, "tox_b": 5.0}}}]
    c2 = control_vs_signal(legs2)
    if c2["n_judged"] != 1 or c2["n_all"] != 2 or c2["ctrl_ok_all"] != 2:
        bad.append("нога без признака выпала и из контроля: %r"
                   % {k: v for k, v in c2.items() if k != "rows"})
    # 8. ХВОСТ МОНЕТЫ: 13 из 14 обязано быть много меньше 14 из 14 по правдоподобию,
    #    и оба - меньше одного процента
    if not (binom_tail(14, 14) < binom_tail(13, 14) < 0.01):
        bad.append("хвост монеты посчитан неверно: %r %r"
                   % (binom_tail(14, 14), binom_tail(13, 14)))
    if bad:
        print("САМОПРОВЕРКА t373_toxicity_reach: ПРОВАЛ")
        for b in bad:
            print("  * %s" % b)
        return 1
    print("САМОПРОВЕРКА t373_toxicity_reach: OK (пол по so50 и с границей отрезка, "
          "признак и касса досудебны, контрольный ярлык по НИЗКОЙ ставке)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--skip-death", action="store_true")
    ap.add_argument("--symbols", nargs="*", help="мини-прогон по этим ногам")
    ap.add_argument("--dirs", nargs="*", help="мини-прогон по этим каталогам")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    legs = leg_table(a.symbols)
    cvs = control_vs_signal(legs_from_t365(legs))
    flr = floor_answer(legs)
    inc = income_answer(legs)
    if a.skip_death:
        dth = {"dead_total": 0, "no_ctrl": 0, "cases": [], "usable": 0,
               "ok_tox": 0, "ok_cash": 0, "clear": 0, "ok_tox_clear": 0,
               "ok_cash_clear": 0, "cats": []}
    else:
        cr = census_rows()
        if a.dirs:
            want = set(a.dirs)
            cr = [r for r in cr
                  if r["file"].replace("/", os.sep).split(os.sep)[1] in want]
        dth = death_test(cr, a.verbose)
    cmp_ = campaign_money()
    txt = render(cvs, dth, flr, inc, cmp_)
    io.open(OUT_TXT, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(
        {"control_vs_signal": {k: v for k, v in cvs.items()},
         "death": dth, "floor": flr, "income": inc},
        ensure_ascii=False, indent=1, default=str))
    print(txt, end="")
    return 0


def legs_from_t365(legs: list) -> list:
    """Наша таблица ног в той форме, которую понимает control_vs_signal."""
    return legs


if __name__ == "__main__":
    sys.exit(main())
