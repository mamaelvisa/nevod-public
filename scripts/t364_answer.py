# -*- coding: utf-8 -*-
"""T-364: the operator's question answered at the operator's own unit.

Four branches of T-364 answered at the level of a SIDE (buy or sell taken
apart).  The operator asked about SETS: "a set that earns well with its free
side while the other side carries a fatal hang that steals every plus".  A
side is not a thing you can buy; a leg is.  So this instrument counts the
class at the LEG level, in nested tiers, and then measures the one thing no
branch measured: is the hostage side identifiable EX ANTE, at a moment inside
the window, without knowing how the window ends.

Money is net_profit_liquidation (a side's money = the sum of `profit` over its
cycles, which reproduces net_profit_liquidation to the kopeck; net_profit
counts CLOSED baskets only and the whole question here is about UNCLOSED ones).

No engine, no driver, no farm: cards and arithmetic, one process.

  python -X utf8 scripts/t364_answer.py --scan        # read cards -> cache
  python -X utf8 scripts/t364_answer.py --report      # cache -> report
  python -X utf8 scripts/t364_answer.py --self-test
"""
import argparse
import datetime as dt
import io
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

CACHE = os.path.join(ROOT, "docs", "reports", "_t364_answer_legs.jsonl")
OUT = os.path.join(ROOT, "docs", "reports", "T364_answer_tables.txt")
CHAMPS = os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")

HANG_H = 720.0        # 30 days: the campaign's own longest threshold (T-362)
CONC = 0.50           # "one" hang: it carries at least half of the side's loss

# Knobs the self-test flips to plant a breakage.  Production values only here.
BREAK = {"closed_money": False,   # count net_profit instead of liquidation
         "leak": False,           # let the ex-ante signal see the whole window
         "straddle": False,       # put the basket straddling the mid into half 1
         "mixed_ge": False,       # accept a zero side as "the free side"
         "longest_worst": False}  # call the LONGEST basket the worst one


def _epoch(s):
    s = str(s or "").replace("T", " ")[:19]
    if not s:
        return None
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s, f)
        except ValueError:
            pass
    return None


def leg_facts(doc):
    """Everything this instrument needs from one card, at the LEG level."""
    tr = (doc.get("test_runs") or [{}])[0]
    cyc = tr.get("cycles") or []
    per = tuple(tr.get("period") or ())
    w0 = _epoch(per[0]) if len(per) > 0 else None
    w1 = _epoch(per[1]) if len(per) > 1 else None
    mid = (w0 + (w1 - w0) / 2) if (w0 and w1) else None
    so = tr.get("stop_out")
    if isinstance(so, dict):
        so = bool((so.get("outcome") or {}).get("stopped_out") or so.get("stopped_out"))
    f = {"run_id": str(doc.get("run_id") or "")[:8],
         "income": float(tr.get("net_profit_liquidation") or 0.0),
         "income_closed": float(tr.get("net_profit") or 0.0),
         "trades": int(tr.get("trades") or 0),
         "deposit": tr.get("deposit"),
         "period": [per[0] if per else "", per[1] if len(per) > 1 else ""],
         "flags": sorted(tr.get("worker_flags") or []),
         "stop_out": bool(so),
         "n_cycles": len(cyc),
         "sides": {}}
    for side, want in (("buy", 1), ("sell", -1)):
        rows = []
        for c in cyc:
            if int(c.get("direction") or 0) != want:
                continue
            t0 = _epoch(c.get("open_time"))
            t1 = _epoch(c.get("close_time")) if (c.get("closed") and c.get("close_time")) else None
            rows.append((t0, t1, float(c.get("lifetime_hours") or 0.0),
                         float(c.get("profit") or 0.0), int(c.get("levels") or 0)))
        prof = sum(r[3] for r in rows)
        prof_closed = sum(r[3] for r in rows if r[1] is not None)
        neg = [r for r in rows if r[3] < 0]
        neg_sum = sum(r[3] for r in neg)
        # THE WORST basket, not the LONGEST one: 38% of the corpus' longest
        # baskets end in PROFIT (T-364, ветка "есть ли эдж"), so taking the
        # longest for the hang counts winners as losses.
        if BREAK["longest_worst"]:
            worst = max(rows, key=lambda r: r[2]) if rows else None
        else:
            worst = min(rows, key=lambda r: r[3]) if rows else None
        # halves: a basket belongs to half 2 when it closes after the mid or
        # never closes.  The basket straddling the mid is NOT split - its whole
        # money lands in half 2, where the decision about it would be taken.
        h1 = h2 = 0.0
        h_str = h_new = 0.0
        age_at_mid = 0.0
        open_at_mid = False
        for t0, t1, h, p, lv in rows:
            if mid is None:
                h2 += p
                continue
            early = (t1 is not None and t1 < mid)
            if BREAK["straddle"]:
                early = (t0 is not None and t0 < mid)
            if early:
                h1 += p
            else:
                h2 += p
            if t0 is not None and t0 <= mid and (t1 is None or t1 > mid):
                open_at_mid = True
                h_str += p          # the basket standing open AT the mid
                age_at_mid = max(age_at_mid, (mid - t0).total_seconds() / 3600.0)
            elif t0 is not None and t0 > mid:
                h_new += p          # business STARTED after the mid
        f["sides"][side] = {
            "n": len(rows),
            "profit": prof if not BREAK["closed_money"] else prof_closed,
            "profit_closed": prof_closed,
            "n_open": sum(1 for r in rows if r[1] is None),
            "maxh": max((r[2] for r in rows), default=0.0),
            "worst_profit": worst[3] if worst else 0.0,
            "worst_hours": worst[2] if worst else 0.0,
            "worst_levels": worst[4] if worst else 0,
            "worst_open": bool(worst and worst[1] is None),
            "neg_sum": neg_sum,
            "conc": (worst[3] / neg_sum) if (worst and neg_sum < 0 and worst[3] < 0) else 0.0,
            "half1": h1, "half2": h2, "straddle": h_str, "half2_new": h_new,
            "age_at_mid": age_at_mid, "open_at_mid": open_at_mid}
    b, s = f["sides"]["buy"], f["sides"]["sell"]
    f["decomp_err"] = b["profit"] + s["profit"] - f["income"]
    return f


# ----------------------------------------------------------------- classes --

def tiers(f):
    """The operator's case, in nested tiers, at the LEG level."""
    b, s = f["sides"]["buy"], f["sides"]["sell"]
    if BREAK["mixed_ge"]:
        mixed = (b["profit"] >= 0 > s["profit"]) or (s["profit"] >= 0 > b["profit"])
    else:
        mixed = (b["profit"] > 0 > s["profit"]) or (s["profit"] > 0 > b["profit"])
    if not mixed:
        return {"mixed": False}
    free, hostage = ("buy", "sell") if b["profit"] > 0 else ("sell", "buy")
    F, H = f["sides"][free], f["sides"][hostage]
    net = b["profit"] + s["profit"]
    return {"mixed": True, "free": free, "hostage": hostage,
            "p_free": F["profit"], "p_hostage": H["profit"], "net": net,
            "steals_all": net <= 0.0,
            "one_hang": (H["conc"] >= CONC and H["worst_hours"] >= HANG_H),
            "hang_hours": H["worst_hours"], "hang_levels": H["worst_levels"],
            "hang_open": H["worst_open"], "conc": H["conc"]}


def ex_ante_hang(f):
    """The signal the operator actually SEES on a live account: at the mid of
    the window exactly one side is sitting on an open basket older than 720 h.
    What happens to that side afterwards?  No future knowledge is used to pick
    it - only the age of a basket that is open right now."""
    b, s = f["sides"]["buy"], f["sides"]["sell"]
    hb = b["open_at_mid"] and b["age_at_mid"] >= HANG_H
    hs = s["open_at_mid"] and s["age_at_mid"] >= HANG_H
    if BREAK["leak"]:
        hb, hs = b["profit"] < 0, s["profit"] < 0
    if hb == hs:
        return None
    side = "buy" if hb else "sell"
    other = "sell" if hb else "buy"
    H, O = f["sides"][side], f["sides"][other]
    return {"side": side, "h2": H["half2"], "o2": O["half2"],
            "loser2": H["half2"] < O["half2"],
            "loser2_new": H["half2_new"] < O["half2_new"],
            "neg2_new": H["half2_new"] < 0,
            "straddle": H["straddle"],
            "neg2": H["half2"] < 0,
            "end_neg": H["profit"] < 0,
            "leg_dead": (b["profit"] + s["profit"]) <= 0,
            "age": H["age_at_mid"]}


def ex_ante(f):
    """WITHOUT knowing the end of the window: at the mid, one side's REALIZED
    cash is negative and the other's is positive.  Does the loser stay the
    loser in the second half?  This is the online-computable signal the whole
    idea needs: you cannot manage a side you can only recognise afterwards."""
    b, s = f["sides"]["buy"], f["sides"]["sell"]
    if BREAK["leak"]:
        sig_b, sig_s = b["profit"], s["profit"]     # the whole window: a leak
    else:
        sig_b, sig_s = b["half1"], s["half1"]
    if not ((sig_b > 0 > sig_s) or (sig_s > 0 > sig_b)):
        return None
    loser = "sell" if sig_b > sig_s else "buy"
    other = "buy" if loser == "sell" else "sell"
    L, O = f["sides"][loser], f["sides"][other]
    if L["half2"] == O["half2"]:
        return {"call": loser, "kept": None}
    return {"call": loser, "kept": L["half2"] < O["half2"],
            "kept_new": L["half2_new"] < O["half2_new"],
            "l2": L["half2"], "o2": O["half2"],
            "aged": L["age_at_mid"] >= HANG_H}


# ------------------------------------------------------------------- scan --

def scan(catalogs, limit=0):
    from python_bridge.catalog import cardfile
    n = 0
    with io.open(CACHE, "w", encoding="utf-8") as fh:
        for cat in catalogs:
            paths = [p for p in cardfile.card_paths(os.path.join(ROOT, "run_catalog", cat))
                     if not p.endswith(".cert.json")]
            paths.sort()
            if limit:
                paths = paths[:limit]
            for p in paths:
                try:
                    f = leg_facts(cardfile.read_json(p))
                except Exception as exc:           # a broken card is a fact too
                    sys.stderr.write("SKIP %s: %s\n" % (os.path.basename(p), exc))
                    continue
                f["catalog"] = cat
                fh.write(json.dumps(f, ensure_ascii=False) + "\n")
                n += 1
            sys.stderr.write("%-28s %4d\n" % (cat, len(paths)))
    return n


def load():
    return [json.loads(l) for l in io.open(CACHE, encoding="utf-8") if l.strip()]


def champ_bar():
    """External bar per catalog: what the CERTIFIED champion of this very
    catalog earned on this very window.  Not a quantile of the class itself -
    that is the conditioning trap the adversarial pass caught."""
    out = {}
    if os.path.exists(CHAMPS):
        for row in json.load(io.open(CHAMPS, encoding="utf-8")):
            top = (row.get("top") or [{}])[0]
            out[row.get("catalog")] = {"income": float(top.get("liquidation") or 0.0),
                                       "floor": float(top.get("floor") or 0.0),
                                       "trades": int(top.get("trades") or 0),
                                       "run_id": row.get("run_id")}
    return out


def med(xs):
    return statistics.median(xs) if xs else float("nan")


# ----------------------------------------------------------------- report --

def report(rows):
    bars = champ_bar()
    live = [f for f in rows if not f["stop_out"] and f["n_cycles"] > 0]
    dead = [f for f in rows if f["stop_out"]]
    L = []
    P = L.append
    P("T-364: ОТВЕТ НА ВОПРОС ОПЕРАТОРА, ПОСЧИТАННЫЙ НА ЕГО ЕДИНИЦЕ (НОГА)")
    P("=" * 78)
    P("20.09.2026. Только чтение карточек и арифметика: ни одного задания ферме,")
    P("ни одного прогона движка, один процесс. Деньги - net_profit_liquidation.")
    P("")
    P("КОРПУС: %d карточек, %d каталогов; рабочих %d, умерших по стоп-ауту %d."
      % (len(rows), len(set(f["catalog"] for f in rows)), len(live), len(dead)))
    err = max((abs(f["decomp_err"]) for f in rows), default=0.0)
    P("ТОЖДЕСТВО buy+sell = net_profit_liquidation: худшее расхождение %.4f" % err)
    P("")

    P("1. КЛАСС ОПЕРАТОРА ПО СТУПЕНЯМ, СЧЁТ ПО НОГАМ (не по сторонам)")
    P("-" * 78)
    P("  СМЕШ  - одна сторона в плюсе, другая в минусе")
    P("  КРАДЁТ- и минус второй стороны съедает весь плюс первой (итог <= 0)")
    P("  ОДИН  - и минус заложницы на >= %.0f%% несёт ОДНА корзина жизнью >= %.0f ч"
      % (CONC * 100, HANG_H))
    P("  БОГАТ - и свободная сторона ОДНА зарабатывает больше, чем ЛУЧШАЯ ЦЕЛАЯ")
    P("          карточка того же каталога (планка внешняя и самая жёсткая: не")
    P("          квантиль самого класса, а лучшее, что поиск на этом символе дал)")
    P("  БОГАТ-Ч - то же, но планка - сертифицированный чемпион каталога; там,")
    P("          где чемпиона в реестре нет, стоит прочерк")
    P("  БОГАТ-М - самая мягкая планка: свободная сторона не хуже МЕДИАНЫ дохода")
    P("          ПРИБЫЛЬНЫХ карточек того же каталога")
    P("")
    P("  каталог                  карт   СМЕШ  КРАДЁТ   ОДИН  БОГАТ БОГАТ-Ч БОГАТ-М сделок(мед)")
    tot = [0, 0, 0, 0, 0, 0, 0]
    for cat in sorted(set(f["catalog"] for f in live)):
        g = [f for f in live if f["catalog"] == cat]
        t = [tiers(f) for f in g]
        m = [x for x in t if x["mixed"]]
        st = [x for x in m if x["steals_all"]]
        on = [x for x in st if x["one_hang"]]
        best = max((f["income"] for f in g), default=0.0)
        mid_ok = med([f["income"] for f in g if f["income"] > 0])
        ri = [x for x in on if x["p_free"] >= best]
        rm = [x for x in on if mid_ok == mid_ok and x["p_free"] >= mid_ok]
        bar = bars.get(cat, {}).get("income")
        rc = [x for x in on if bar is not None and x["p_free"] >= bar]
        P("  %-24s %4d   %4d    %4d   %4d   %4d %6s %6d  %8.0f"
          % (cat, len(g), len(m), len(st), len(on), len(ri),
             (str(len(rc)) if bar is not None else "-"), len(rm),
             med([f["trades"] for f in g])))
        tot = [tot[0] + len(g), tot[1] + len(m), tot[2] + len(st),
               tot[3] + len(on), tot[4] + len(ri), tot[5] + len(rc), tot[6] + len(rm)]
    P("  %-24s %4d   %4d    %4d   %4d   %4d %6d %6d"
      % ("ИТОГО", tot[0], tot[1], tot[2], tot[3], tot[4], tot[5], tot[6]))
    P("")
    P("  ДОЛИ ОТ РАБОЧИХ КАРТОЧЕК: СМЕШ %.1f%%, КРАДЁТ %.1f%%, ОДИН %.1f%%, "
      "БОГАТ %.2f%%, БОГАТ-Ч %.2f%%, БОГАТ-М %.2f%%"
      % tuple(100.0 * x / max(1, tot[0]) for x in tot[1:]))
    miss = [c for c in sorted(set(f["catalog"] for f in live))
            if bars.get(c, {}).get("income") is None]
    P("  КАТАЛОГИ БЕЗ ЧЕМПИОНА В РЕЕСТРЕ (колонка БОГАТ-Ч там пуста): %s"
      % (", ".join(x.replace("T215_PASSPORT_", "") for x in miss) or "нет"))
    P("")

    P("2. РАСЦЕПЛЕНИЕ: БЕДНА ЛИ СВОБОДНАЯ СТОРОНА У ТЕХ, У КОГО КРАДУТ")
    P("-" * 78)
    P("  Сравнение ВНУТРИ каталога и ВНУТРИ смешанных карточек: у кого крадут")
    P("  всё (итог <= 0) против тех, у кого не всё. Парный счёт по каталогам.")
    P("")
    P("  каталог                  n(крад) n(нет)  мед P_своб  мед P_своб  отнош")
    win = lose = tie = 0
    ratios = []
    for cat in sorted(set(f["catalog"] for f in live)):
        t = [tiers(f) for f in live if f["catalog"] == cat]
        a = [x["p_free"] for x in t if x["mixed"] and x["steals_all"]]
        b = [x["p_free"] for x in t if x["mixed"] and not x["steals_all"]]
        if len(a) < 5 or len(b) < 5:
            continue
        ma, mb = med(a), med(b)
        r = ma / mb if mb else float("nan")
        ratios.append(r)
        if ma > mb:
            win += 1
        elif ma < mb:
            lose += 1
        else:
            tie += 1
        P("  %-24s %6d %6d %11.1f %11.1f %6.2f" % (cat, len(a), len(b), ma, mb, r))
    P("  ПАРНЫЙ СЧЁТ: богаче в %d каталогах, беднее в %d, ничьих %d; медиана отношения %.2f"
      % (win, lose, tie, med(ratios)))
    P("  ВНИМАНИЕ: это сравнение УСЛОВНОЕ и смещено по построению - условие")
    P("  'итог <= 0' механически тянет P_своб вниз (чтобы карточка с большим")
    P("  P_своб попала в класс, нужен ещё больший минус на второй стороне).")
    P("  Расцепленное сравнение - ниже, по СТРУКТУРНОМУ признаку.")
    P("")
    P("2б. РАСЦЕПЛЕНО: ИДЁТ ЛИ БОГАТАЯ СВОБОДНАЯ СТОРОНА ВМЕСТЕ С ВИСЯКОМ")
    P("-" * 78)
    P("  Тот же вопрос, но делим смешанные карточки по СТРУКТУРНОМУ признаку -")
    P("  несёт ли заложница один висяк (>= %.0f%% её минуса, жизнь >= %.0f ч), -"
      % (CONC * 100, HANG_H))
    P("  и деньгами не пользуемся при делении вовсе. Сравнение внутри каталога.")
    P("")
    P("  каталог                  n(висяк) n(нет)  мед P_своб  мед P_своб  отнош")
    w2 = l2 = t2 = 0
    r2 = []
    for cat in sorted(set(f["catalog"] for f in live)):
        t = [tiers(f) for f in live if f["catalog"] == cat]
        a = [x["p_free"] for x in t if x["mixed"] and x["one_hang"]]
        b = [x["p_free"] for x in t if x["mixed"] and not x["one_hang"]]
        if len(a) < 5 or len(b) < 5:
            continue
        ma, mb = med(a), med(b)
        r = ma / mb if mb else float("nan")
        r2.append(r)
        if ma > mb:
            w2 += 1
        elif ma < mb:
            l2 += 1
        else:
            t2 += 1
        P("  %-24s %7d %6d %11.1f %11.1f %6.2f" % (cat, len(a), len(b), ma, mb, r))
    P("  ПАРНЫЙ СЧЁТ: богаче в %d каталогах, беднее в %d, ничьих %d; медиана отношения %.2f"
      % (w2, l2, t2, med(r2)))
    P("")

    P("3. ОПОЗНАЁТСЯ ЛИ ЗАЛОЖНИЦА ЗАРАНЕЕ (без знания конца окна)")
    P("-" * 78)
    P("  Сигнал берётся В СЕРЕДИНЕ окна и только по ЗАКРЫТЫМ к этому моменту")
    P("  корзинам: одна сторона в реализованном минусе, другая в плюсе. Вопрос -")
    P("  осталась ли названная сторона худшей во ВТОРОЙ половине окна.")
    P("  Монета дала бы 50%. Корзина, пересекающая середину, целиком отнесена")
    P("  ко второй половине: в середине решение о ней ещё только принимают.")
    P("")
    P("  ВТОРОЙ СТОЛБЕЦ 'БЕЗ висяка' считает только корзины, ОТКРЫТЫЕ ПОСЛЕ")
    P("  середины: деньги уже висящей корзины падают во вторую половину сами,")
    P("  и без этого столбца сигнал был бы частью механическим.")
    P("")
    P("  каталог                  сигнал  сбылось  БЕЗ висяка  доля  из них висяк")
    tk = tkn = tn = 0
    aged_k = aged_n = 0
    cat_rows = []
    for cat in sorted(set(f["catalog"] for f in live)):
        sg = [ex_ante(f) for f in live if f["catalog"] == cat]
        sg = [x for x in sg if x and x["kept"] is not None]
        if not sg:
            continue
        k = sum(1 for x in sg if x["kept"])
        kn = sum(1 for x in sg if x.get("kept_new"))
        tkn += kn
        tk += k
        tn += len(sg)
        ak = [x for x in sg if x["aged"]]
        aged_k += sum(1 for x in ak if x["kept"])
        aged_n += len(ak)
        cat_rows.append((cat, len(sg), kn))
        P("  %-24s %6d  %7d %11d %5.1f%%  %d из %d"
          % (cat, len(sg), k, kn, 100.0 * kn / len(sg),
             sum(1 for x in ak if x["kept"]), len(ak)))
    P("  ИТОГО                    %6d  %7d %11d %5.1f%%  %d из %d"
      % (tn, tk, tkn, 100.0 * tkn / max(1, tn), aged_k, aged_n))
    above = sum(1 for _, n, k in cat_rows if k > n - k)
    below = sum(1 for _, n, k in cat_rows if k < n - k)
    P("  ПАРНЫЙ СЧЁТ ПО КАТАЛОГАМ (по столбцу БЕЗ висяка): лучше монеты в %d,"
      " хуже в %d, всего %d" % (above, below, len(cat_rows)))
    P("")

    P("  КОНТРОЛЬ, БЕЗ КОТОРОГО ЭТИ ПРОЦЕНТЫ НИЧЕГО НЕ ЗНАЧАТ: та же величина на")
    P("  ВСЕХ карточках, где стороны в первой половине вообще различимы - то есть")
    P("  базовая устойчивость 'какая сторона на этой ленте хуже'. Если сигнал не")
    P("  бьёт контроль, он не про конфиг, а про символ.")
    P("")
    P("  каталог                    всего  слабая осталась слабой   доля")
    cn = ck = 0
    ctl_rows = []
    for cat in sorted(set(f["catalog"] for f in live)):
        g = [f for f in live if f["catalog"] == cat]
        pairs = []
        for f in g:
            b2, s2 = f["sides"]["buy"], f["sides"]["sell"]
            if b2["half1"] == s2["half1"]:
                continue
            lo = "buy" if b2["half1"] < s2["half1"] else "sell"
            hi = "sell" if lo == "buy" else "buy"
            pairs.append(f["sides"][lo]["half2_new"] < f["sides"][hi]["half2_new"])
        if not pairs:
            continue
        cn += len(pairs)
        ck += sum(pairs)
        ctl_rows.append((cat, len(pairs), sum(pairs)))
        P("  %-24s %7d %18d %7.1f%%"
          % (cat, len(pairs), sum(pairs), 100.0 * sum(pairs) / len(pairs)))
    if cn:
        P("  ИТОГО (КОНТРОЛЬ)         %7d %18d %7.1f%%" % (cn, ck, 100.0 * ck / cn))
        cab = sum(1 for _, m, a in ctl_rows if a > m - a)
        P("  ПАРНЫЙ СЧЁТ КОНТРОЛЯ: слабая сторона остаётся слабой в %d каталогах"
          " из %d" % (cab, len(ctl_rows)))
    P("")

    P("3б. СИГНАЛ, КОТОРЫЙ ОПЕРАТОР ВИДИТ ГЛАЗАМИ: ВИСЯК СТАРШЕ %.0f ч НА СЕРЕДИНЕ" % HANG_H)
    P("-" * 78)
    P("  В середине окна РОВНО ОДНА сторона сидит в открытой корзине старше")
    P("  %.0f ч. Никакого знания будущего: только возраст живой корзины." % HANG_H)
    P("  Вопрос - что с этой стороной дальше.")
    P("")
    P("  ВАЖНО: столбец 'она хуже второй' ЧАСТЬЮ МЕХАНИЧЕН - деньги самой висящей")
    P("  корзины падают во вторую половину по построению. Поэтому рядом стоит")
    P("  столбец БЕЗ НЕЁ: счёт только по корзинам, ОТКРЫТЫМ ПОСЛЕ середины. Вот он")
    P("  и отвечает, продолжает ли сторона проигрывать на НОВОМ деле.")
    P("")
    P("  каталог                 случаев  она хуже  БЕЗ висяка  её новая  нога в")
    P("                                   второй    она хуже    в минусе  минусе")
    n = k1 = k1n = k2 = k3 = 0
    rows_b = []
    for cat in sorted(set(f["catalog"] for f in live)):
        sg = [ex_ante_hang(f) for f in live if f["catalog"] == cat]
        sg = [x for x in sg if x]
        if not sg:
            continue
        a = sum(1 for x in sg if x["loser2"])
        a2 = sum(1 for x in sg if x.get("loser2_new"))
        b_ = sum(1 for x in sg if x.get("neg2_new"))
        c_ = sum(1 for x in sg if x["leg_dead"])
        n += len(sg)
        k1 += a
        k1n += a2
        k2 += b_
        k3 += c_
        rows_b.append((cat, len(sg), a2))
        P("  %-24s %7d %9d %11d %9d %7d" % (cat, len(sg), a, a2, b_, c_))
    if n:
        P("  ИТОГО                   %7d %9d %11d %9d %7d" % (n, k1, k1n, k2, k3))
        P("  ДОЛИ: она хуже второй %.1f%%; БЕЗ висяка хуже %.1f%%; её новое дело в"
          " минусе %.1f%%; нога кончает окно в минусе %.1f%%"
          % (100.0 * k1 / n, 100.0 * k1n / n, 100.0 * k2 / n, 100.0 * k3 / n))
        ab = sum(1 for _, m, a in rows_b if a > m - a)
        bl = sum(1 for _, m, a in rows_b if a < m - a)
        P("  ПАРНЫЙ СЧЁТ ПО КАТАЛОГАМ (по столбцу БЕЗ висяка): лучше монеты в %d,"
          " хуже в %d, всего %d" % (ab, bl, len(rows_b)))
    P("")

    P("4. ЧТО ВИСИТ НА ПРАВОМ КРАЕ ОКНА")
    P("-" * 78)
    op = [tiers(f) for f in live]
    op = [x for x in op if x["mixed"] and x["steals_all"] and x["one_hang"]]
    P("  Карточек класса ОДИН: %d. Из них висяк НЕ ЗАКРЫТ на конец окна: %d (%.1f%%)."
      % (len(op), sum(1 for x in op if x["hang_open"]),
         100.0 * sum(1 for x in op if x["hang_open"]) / max(1, len(op))))
    P("  Медиана жизни висяка %.0f ч (%.0f суток), медиана колен %.0f."
      % (med([x["hang_hours"] for x in op]), med([x["hang_hours"] for x in op]) / 24.0,
         med([x["hang_levels"] for x in op])))
    P("  Порог ворот no_dead_side - 180 суток = 4320 ч. Висяк класса длиннее его")
    P("  у %d карточек из %d." % (sum(1 for x in op if x["hang_hours"] > 4320), len(op)))
    P("")
    return "\n".join(L)


# --------------------------------------------------------------- self-test --

def _card(cycles, income=None, closed_income=None, w=("2022-06-01", "2026-07-15")):
    liq = sum(c["profit"] for c in cycles) if income is None else income
    cl = sum(c["profit"] for c in cycles if c.get("closed")) if closed_income is None else closed_income
    return {"run_id": "deadbeef",
            "test_runs": [{"period": list(w), "deposit": 90000, "trades": 10,
                           "net_profit_liquidation": liq, "net_profit": cl,
                           "cycles": cycles}]}


def _cyc(d, o, c, h, p, lv=3):
    return {"direction": d, "open_time": o + "T00:00:00",
            "close_time": (c + "T00:00:00") if c else None,
            "closed": bool(c), "lifetime_hours": h, "profit": p, "levels": lv}


def self_test():
    """Every case plants a specific breakage and demands that the instrument
    STOP AGREEING with the truth.  A check that only prints 'ok' is no check."""
    fails = []

    def chk(name, cond):
        if not cond:
            fails.append(name)

    # A leg exactly as the operator describes it: buy earns, sell hangs and
    # eats all of it, the loss is one unclosed basket of 5000 h.
    cyc = ([_cyc(1, "2022-07-01", "2022-08-01", 744.0, 300.0) for _ in range(4)]
           + [_cyc(-1, "2022-07-01", "2022-08-01", 744.0, 50.0),
              _cyc(-1, "2023-01-01", None, 5000.0, -1400.0, 13)])
    f = leg_facts(_card(cyc))
    t = tiers(f)
    chk("класс не опознан", t["mixed"] and t["steals_all"] and t["one_hang"])
    chk("свободная сторона не buy", t["free"] == "buy")
    chk("тождество разложения", abs(f["decomp_err"]) < 1e-9)
    chk("деньги не ликвидационные", abs(f["sides"]["sell"]["profit"] + 1350.0) < 1e-9)

    # 1. net_profit instead of liquidation: the unclosed hang vanishes and the
    #    leg reads as a healthy one-sided winner.
    BREAK["closed_money"] = True
    t2 = tiers(leg_facts(_card(cyc)))
    BREAK["closed_money"] = False
    chk("ПРОПУЩЕНА поломка: net_profit вместо ликвидационного",
        not (t2["mixed"] and t2["steals_all"]))

    # 2. the hang read off the LONGEST basket instead of the WORST one: here
    #    the long sell basket is a WINNER and the loss is a short one, so the
    #    leg must NOT be in the class - a mutant says it is.
    longw = ([_cyc(1, "2022-07-01", "2022-08-01", 744.0, 300.0) for _ in range(4)]
             + [_cyc(-1, "2022-07-01", None, 5000.0, 50.0, 13),
                _cyc(-1, "2025-01-01", "2025-01-05", 100.0, -1400.0)])
    hon = tiers(leg_facts(_card(longw)))
    chk("короткий убыток зачтён висяком", not hon["one_hang"] and hon["hang_hours"] == 100.0)
    BREAK["longest_worst"] = True
    t3 = tiers(leg_facts(_card(longw)))
    BREAK["longest_worst"] = False
    chk("ПРОПУЩЕНА поломка: висяк взят по длине, а не по убытку",
        t3["hang_hours"] == 5000.0 and t3["hang_hours"] != hon["hang_hours"])

    # 3. a zero side accepted as "the free side": an empty side must not make
    #    a leg a member of the class.
    z = [_cyc(1, "2022-07-01", "2022-08-01", 744.0, -100.0)]
    chk("нулевая сторона считается свободной", not tiers(leg_facts(_card(z)))["mixed"])
    BREAK["mixed_ge"] = True
    t4 = tiers(leg_facts(_card(z)))
    BREAK["mixed_ge"] = False
    chk("ПРОПУЩЕНА поломка: нулевая сторона зачтена свободной", t4["mixed"])

    # 4. the ex-ante signal must not see the future.  Here the first half says
    #    sell is the loser, the second half flips it: a leak turns a miss into
    #    a hit.
    flip = [_cyc(1, "2022-07-01", "2022-08-01", 744.0, 500.0),
            _cyc(-1, "2022-07-01", "2022-08-01", 744.0, -300.0),
            _cyc(1, "2025-01-01", "2025-02-01", 744.0, -900.0),
            _cyc(-1, "2025-01-01", "2025-02-01", 744.0, 400.0)]
    e = ex_ante(leg_facts(_card(flip)))
    chk("сигнал не построен", e is not None and e["call"] == "sell")
    chk("промах засчитан как попадание", e["kept"] is False)
    BREAK["leak"] = True
    e2 = ex_ante(leg_facts(_card(flip)))
    BREAK["leak"] = False
    chk("ПРОПУЩЕНА поломка: сигнал видит всё окно",
        e2 is not None and e2["call"] == "buy")

    # 5. the basket straddling the mid must land in half 2.  Planted: it is
    #    filed by its OPEN time, which hands the first half money nobody had.
    strad = [_cyc(1, "2022-07-01", "2022-08-01", 744.0, 100.0),
             _cyc(-1, "2023-01-01", "2025-06-01", 20000.0, -900.0),
             _cyc(-1, "2025-07-01", "2025-08-01", 744.0, 50.0)]
    g = leg_facts(_card(strad))
    chk("корзина через середину не во второй половине",
        abs(g["sides"]["sell"]["half1"]) < 1e-9)
    BREAK["straddle"] = True
    g2 = leg_facts(_card(strad))
    BREAK["straddle"] = False
    chk("ПРОПУЩЕНА поломка: корзина через середину отнесена к первой половине",
        abs(g2["sides"]["sell"]["half1"] + 900.0) < 1e-9)

    # 5b. the "old hang at the mid" signal must also be blind to the future
    e3 = ex_ante_hang(leg_facts(_card(cyc)))
    chk("висяк на середине не опознан", e3 is not None and e3["side"] == "sell")
    BREAK["leak"] = True
    e4 = ex_ante_hang(leg_facts(_card(flip)))
    BREAK["leak"] = False
    chk("ПРОПУЩЕНА поломка: висяк на середине взят по итогу окна",
        e4 is not None and e4["side"] == "buy"
        and ex_ante_hang(leg_facts(_card(flip))) is None)

    # 6. the age of an open basket at the mid is real time, not lifetime_hours
    #    (2023-01-01 -> mid 2024-06-22 12:00 = 538.5 суток = 12924 ч)
    chk("возраст на середине", abs(g["sides"]["sell"]["age_at_mid"] - 12924.0) < 24.0)

    print("t364_answer --self-test: %d проверок, провалов %d%s"
          % (18, len(fails), (": " + "; ".join(fails)) if fails else ""))
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--catalogs", default="T215_PASSPORT_*")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.scan:
        import fnmatch
        pats = [x.strip() for x in a.catalogs.split(",") if x.strip()]
        have = [c for c in os.listdir(os.path.join(ROOT, "run_catalog"))
                if os.path.isdir(os.path.join(ROOT, "run_catalog", c))]
        cats, seen = [], set()
        for pat in pats:            # order of the patterns is kept on purpose:
            for c in sorted(have):  # the campaign legs are read FIRST
                if fnmatch.fnmatch(c, pat) and c not in seen:
                    seen.add(c)
                    cats.append(c)
        n = scan(cats, a.limit)
        print("прочитано карточек: %d -> %s" % (n, CACHE))
    if a.report:
        txt = report(load())
        io.open(OUT, "w", encoding="utf-8").write(txt + "\n")
        print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
