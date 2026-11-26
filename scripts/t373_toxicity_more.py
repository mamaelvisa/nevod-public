# -*- coding: utf-8 -*-
"""T-373 synthesis: what the toxicity feature gives BEYOND the free control.

WHY THIS INSTRUMENT EXISTS. Four branches measured the T-361 toxicity feature
(short-basket rate over unconditional rate of a side) from four sides. Their
hostile checks removed a part of every headline. This instrument recomputes,
with its own code and from the cards, the numbers the parent answer stands on,
so that the operator-facing report is reproducible by rerunning one file:

  1. label hold between window halves for every rival feature, AND each
     feature's OWN permutation null (sum-shaped features get their label
     stability almost for free, so the coin is the wrong yardstick);
  2. the whole-window labels of all legs, the legs where the feature and the
     free label disagree, and how thin those legs are;
  3. currency families of the sick side, with a null, leave-one-leg-out
     prediction and a year-by-year repetition - the ONE axis where the feature
     beats the free label;
  4. the mirror of the year table (swap the target and the winner swaps too);
  5. the next-step block: the numbers the prediction is written with BEFORE the
     run.

NO FARM JOBS, NO ENGINE RUNS: every number here is read off cards that already
exist (run_catalog, *.json.gz through python_bridge.catalog.cardfile).

MONEY CONVENTION: per-basket money is the card's own cycle profit; leg totals
quoted in prose are net_profit_liquidation, never net_profit.
"""
import argparse
import json
import math
import os
import random
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SHORT_H = 48.0          # same "short basket" threshold as T-361 and T-365
MIN_BASKETS = 8         # fewer closed baskets: the side is not judged
SEED = 20260920
DRAWS_NULL = 400        # permutation draws for the label-hold null
DRAWS_FAM = 20000       # random label layouts for the family null
YEAR = 365 * 24 * 3600

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T373_toxicity_more.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T373_toxicity_more.json")

# direction fixed BEFORE counting: True = the sick side is the one with the
# BIGGER value. Flipping any entry must fail the self-test.
BIG = {"tox": True, "rate": False, "rate_s": True, "cash": False,
       "medh": True, "occ": True}

TITLES = {
    "tox": "ПРИЗНАК T-361 (коротких / безусловная)",
    "rate": "СТАВКА стороны (знаменатель признака)",
    "rate_s": "ЧИСЛИТЕЛЬ: ставка по коротким корзинам",
    "cash": "КАССА стороны: сумма денег",
    "medh": "медианная жизнь корзины",
    "occ": "доля времени с открытой корзиной",
}


# ----------------------------------------------------------------- features
def feats(rows, span_hours):
    """Features of ONE side on ONE stretch. None where undefined."""
    if not rows:
        return {"n": 0}
    busy = sum(r[2] for r in rows)
    money = sum(r[3] for r in rows)
    out = {"n": len(rows), "cash": money, "busy": busy}
    out["rate"] = money / busy if busy > 0 else None
    sh = sum(r[2] for r in rows if r[2] <= SHORT_H)
    out["rate_s"] = (sum(r[3] for r in rows if r[2] <= SHORT_H) / sh) if sh > 0 else None
    if out["rate"] is not None and out["rate"] > 0 and sh > 0:
        out["tox"] = out["rate_s"] / out["rate"]
    else:
        out["tox"] = None
    out["medh"] = statistics.median([r[2] for r in rows])
    out["occ"] = (busy / span_hours) if span_hours > 0 else None
    return out


def label(fb, fs, key):
    """Which side is sick. None on a tie or when either value is undefined.

    THE TIE GUARD IS LOAD-BEARING: without it an equal pair silently becomes a
    'buy' verdict and every null inflates.
    """
    a, b = fb.get(key), fs.get(key)
    if a is None or b is None or a == b:
        return None
    if BIG[key]:
        return "buy" if a > b else "sell"
    return "buy" if a < b else "sell"


def split_halves(rows, mid):
    """Baskets of one side split by the CLOSE, not by the open.

    A basket opened before the cut and closed after it belongs to the SECOND
    half: the card carries no hourly breakdown of the knees, so the whole
    basket goes where it ended. Same convention as T-361 and T-365.
    """
    return ([r for r in rows if r[1] <= mid], [r for r in rows if r[1] > mid])


def hold_of(rows_by_side, mid, t0, t1):
    """Per feature: judged, held, label A, label B - for one leg."""
    ha, hb = (mid - t0) / 3600.0, (t1 - mid) / 3600.0
    A, B = {}, {}
    for s in ("buy", "sell"):
        ra, rb = split_halves(rows_by_side[s], mid)
        A[s] = feats(ra, ha)
        B[s] = feats(rb, hb)
    enough = all(A[s].get("n", 0) >= MIN_BASKETS and B[s].get("n", 0) >= MIN_BASKETS
                 for s in ("buy", "sell"))
    res = {}
    for k in BIG:
        if not enough:
            res[k] = (0, 0, None, None)
            continue
        la, lb = label(A["buy"], A["sell"], k), label(B["buy"], B["sell"], k)
        if la is None or lb is None:
            res[k] = (0, 0, la, lb)
        else:
            res[k] = (1, 1 if la == lb else 0, la, lb)
    return res


# ------------------------------------------------------------------- corpus
def read_legs(symbols=None):
    """symbol -> {'rows': {'buy': [...], 'sell': [...]}, 'liq': float, ...}."""
    import t361_toxic_exposure as TX
    from champions import champion_card, all_effective
    from python_bridge.catalog import cardfile
    syms = list(symbols) if symbols else sorted(
        {(e.get("symbol") or "").upper() for e in all_effective() if e.get("symbol")})
    legs = {}
    for sym in syms:
        try:
            path = champion_card(sym)
            card = cardfile.read_json(path)
        except Exception:                                      # noqa: BLE001
            continue
        cyc = TX.cycles_of(card)
        if not cyc:
            continue
        rows = {s: TX.side_rows(cyc, w) for s, w in (("buy", 1), ("sell", -1))}
        if not rows["buy"] or not rows["sell"]:
            continue
        tr = ((card.get("test_runs") or [{}])[0]) or {}
        t0 = min(r[0] for s in rows for r in rows[s])
        t1 = max(r[1] for s in rows for r in rows[s])
        legs[sym] = {"rows": rows, "t0": t0, "t1": t1, "mid": t0 + (t1 - t0) / 2,
                     "liq": tr.get("net_profit_liquidation"),
                     "trades": tr.get("trades"),
                     "period": tr.get("period"),
                     "card": os.path.relpath(path, ROOT)}
    return legs


# ------------------------------------------------------- 1. hold + own null
def hold_and_null(legs, draws=DRAWS_NULL, seed=SEED, equal_sizes=False):
    """Fact and the permutation null of every feature.

    THE NULL KEEPS THE SIDE SIZES. Baskets of a leg are dealt at random into two
    pseudo-sides of the SAME sizes as the real buy and sell; the window cut and
    all thresholds are untouched. equal_sizes=True is the mechanism control: it
    makes the pseudo-sides equal, and a sum-shaped feature then loses its free
    stability.
    """
    fact = {k: [0, 0] for k in BIG}
    for sym, L in legs.items():
        for k, (j, h, _a, _b) in hold_of(L["rows"], L["mid"], L["t0"], L["t1"]).items():
            fact[k][0] += j
            fact[k][1] += h
    rnd = random.Random(seed)
    null = {k: [0, 0] for k in BIG}
    for _d in range(draws):
        for sym, L in legs.items():
            pool = list(L["rows"]["buy"]) + list(L["rows"]["sell"])
            nb = (len(pool) // 2) if equal_sizes else len(L["rows"]["buy"])
            rnd.shuffle(pool)
            fake = {"buy": pool[:nb], "sell": pool[nb:]}
            for k, (j, h, _a, _b) in hold_of(fake, L["mid"], L["t0"], L["t1"]).items():
                null[k][0] += j
                null[k][1] += h
    out = {}
    for k in BIG:
        j, h = fact[k]
        nj, nh = null[k]
        out[k] = {"judged": j, "held": h,
                  "pct": (100.0 * h / j) if j else None,
                  "null_pct": (100.0 * nh / nj) if nj else None}
        if out[k]["pct"] is not None and out[k]["null_pct"] is not None:
            out[k]["excess"] = out[k]["pct"] - out[k]["null_pct"]
        else:
            out[k]["excess"] = None
    return out


def coin_tail(ok, n):
    if not n:
        return None
    return sum(math.comb(n, k) for k in range(ok, n + 1)) / float(2 ** n)


# ------------------------------------------------------- 2. whole-window map
def window_map(legs):
    rows = []
    for sym in sorted(legs):
        L = legs[sym]
        span = (L["t1"] - L["t0"]) / 3600.0
        fb = feats(L["rows"]["buy"], span)
        fs = feats(L["rows"]["sell"], span)
        rows.append({
            "symbol": sym,
            "n_buy": fb["n"], "n_sell": fs["n"],
            "thin": min(fb["n"], fs["n"]),
            "rate_buy": fb["rate"], "rate_sell": fs["rate"],
            "tox_buy": fb["tox"], "tox_sell": fs["tox"],
            "cash_buy": fb["cash"], "cash_sell": fs["cash"],
            "sick_rate": label(fb, fs, "rate"),
            "sick_cash": label(fb, fs, "cash"),
            "sick_tox": label(fb, fs, "tox"),
            "liq": L["liq"], "trades": L["trades"],
        })
    return rows


def disagreement(rows):
    dis = [r["symbol"] for r in rows
           if r["sick_tox"] and r["sick_rate"] and r["sick_tox"] != r["sick_rate"]]
    order = sorted(rows, key=lambda r: r["thin"])      # structural, not money
    rank = {r["symbol"]: i + 1 for i, r in enumerate(order)}
    worst = max((rank[s] for s in dis), default=0)
    n = len(rows)
    k = len(dis)
    p = (math.comb(worst, k) / math.comb(n, k)) if k and worst >= k else None
    return {"legs": dis, "rank": {s: rank[s] for s in dis},
            "worst_rank": worst, "p_thin": p, "n": n}


# --------------------------------------------------------- 3. currency family
def held_currency(sym, sick):
    """(currency the sick side BUYS, currency the sick side SELLS)."""
    base, quote = sym[:3], sym[3:]
    return (base, quote) if sick == "buy" else (quote, base)


def families(labels, min_size=3):
    """One-directional currency families: [(ccy, role, [legs])]."""
    fam = []
    ccys = sorted({s[:3] for s, _ in labels} | {s[3:] for s, _ in labels})
    for c in ccys:
        sub = [(s, k) for s, k in labels if c in (s[:3], s[3:])]
        if len(sub) < min_size:
            continue
        buys = sum(1 for s, k in sub if held_currency(s, k)[0] == c)
        if buys == len(sub):
            fam.append((c, "покупает", [s for s, _ in sub]))
        elif buys == 0:
            fam.append((c, "продаёт", [s for s, _ in sub]))
    return fam


def fam_index(labels, min_size=3):
    return {c: (role, len(lg)) for c, role, lg in families(labels, min_size)}


def predict_side(sym, fams):
    """Name the sick side of sym from OTHER legs' families. None = no answer."""
    votes = []
    for c in (sym[:3], sym[3:]):
        if c not in fams:
            continue
        role, size = fams[c]
        if role == "покупает":
            side = "buy" if c == sym[:3] else "sell"
        else:
            side = "sell" if c == sym[:3] else "buy"
        votes.append((size, side, c, role))
    if not votes:
        return None, "семьи нет"
    votes.sort(reverse=True)
    if len(votes) == 2 and votes[0][1] != votes[1][1] and votes[0][0] == votes[1][0]:
        return None, "ничья семей"
    return votes[0][1], "%s %s (семья %d)" % (votes[0][3], votes[0][2], votes[0][0])


def loo(labels):
    """Leave-one-leg-out: the held-out leg NEVER takes part in its own family."""
    ok = n = 0
    detail = []
    for i, (sym, truth) in enumerate(labels):
        rest = [x for j, x in enumerate(labels) if j != i]
        p, why = predict_side(sym, fam_index(rest))
        if p is None:
            detail.append((sym, None, truth, why))
            continue
        n += 1
        ok += 1 if p == truth else 0
        detail.append((sym, p, truth, why))
    return ok, n, detail


def family_null(symbols, n_fam, n_cov, draws=DRAWS_FAM, seed=SEED):
    rnd = random.Random(seed)
    hit = 0
    loo_ok = loo_n = 0
    for _ in range(draws):
        rl = [(s, rnd.choice(("buy", "sell"))) for s in symbols]
        f = families(rl)
        cov = len({x for _c, _r, lg in f for x in lg})
        if len(f) >= n_fam and cov >= n_cov:
            hit += 1
        if draws <= 1000:                      # LOO null is dear, only on demand
            o, nn, _d = loo(rl)
            loo_ok += o
            loo_n += nn
    return {"p": hit / float(draws),
            "loo_pct": (100.0 * loo_ok / loo_n) if loo_n else None}


# ------------------------------------------------------ 4. years and mirror
def block_labels(rows, lo, hi):
    vals = {}
    for s in ("buy", "sell"):
        rr = [r for r in rows[s] if lo <= r[1] < hi]
        if len(rr) < MIN_BASKETS:
            return None
        vals[s] = feats(rr, (hi - lo) / 3600.0)
    return {k: label(vals["buy"], vals["sell"], k) for k in BIG}


def year_tables(legs, keys=("tox", "rate", "cash")):
    """Mirror table: every feature is target in turn, and predicts from year k."""
    span0 = min(L["t0"] for L in legs.values())
    span1 = max(L["t1"] for L in legs.values())
    nblocks = int((span1 - span0) // YEAR)
    blocks = {}
    for sym, L in legs.items():
        blocks[sym] = [block_labels(L["rows"], span0 + b * YEAR, span0 + (b + 1) * YEAR)
                       for b in range(nblocks)]
    mirror = {}
    for target in keys:
        score = {p: [0, 0] for p in keys}
        pairs = 0
        paired = {p: [0, 0, 0] for p in keys}
        for sym, bl in blocks.items():
            for k in range(nblocks - 1):
                a, b = bl[k], bl[k + 1]
                if not a or not b or b.get(target) is None:
                    continue
                if any(a.get(p) is None for p in keys):
                    continue
                pairs += 1
                for p in keys:
                    score[p][0] += 1
                    score[p][1] += 1 if a[p] == b[target] else 0
                for p in keys:
                    hp = (a[p] == b[target])
                    ht = (a[target] == b[target])
                    if ht and not hp:
                        paired[p][0] += 1
                    elif hp and not ht:
                        paired[p][1] += 1
                    else:
                        paired[p][2] += 1
        mirror[target] = {"pairs": pairs, "score": score, "paired": paired}
    fam_year = {}
    for key in ("tox", "rate"):
        rowsy = []
        for b in range(nblocks):
            labels = [(sym, bl[b][key]) for sym, bl in blocks.items()
                      if bl[b] and bl[b].get(key)]
            f = families(labels)
            cov = sorted({x for _c, _r, lg in f for x in lg})
            ok, n, _d = loo(labels)
            rowsy.append({"block": b + 1, "legs": len(labels), "fams": len(f),
                          "cov": len(cov), "loo_ok": ok, "loo_n": n,
                          "names": ["%s %s" % (role, c) for c, role, _lg in f]})
        fam_year[key] = rowsy
    return {"nblocks": nblocks, "mirror": mirror, "fam_year": fam_year}


# ------------------------------------------------------------ 5. next step
def next_step(legs, sym="CADCHF", thresholds=(168, 336, 720)):
    L = legs.get(sym)
    if not L:
        return None
    span = (L["t1"] - L["t0"]) / 3600.0
    out = {"symbol": sym, "liq": L["liq"], "trades": L["trades"],
           "card": L["card"], "period": L["period"], "sides": {}}
    for s in ("buy", "sell"):
        rows = L["rows"][s]
        f = feats(rows, span)
        per = {}
        for th in thresholds:
            lon = [r for r in rows if r[2] > th]
            per[th] = {"baskets": len(lon), "hours": sum(r[2] for r in lon),
                       "money": sum(r[3] for r in lon)}
        out["sides"][s] = {"n": f["n"], "rate": f["rate"], "tox": f["tox"],
                           "cash": f["cash"], "medh": f["medh"],
                           "busy": f["busy"], "long": per}
    return out


# -------------------------------------------------------------- rendering
def fmt(x, nd=4):
    if x is None:
        return "-"
    return ("%%.%df" % nd) % x


def render(D):
    n = D["hold"]
    W = D["window"]
    dis = D["disagree"]
    L = []
    a = L.append
    a("T-373: ЧТО ЕЩЁ ДАЁТ ПРИЗНАК ТОКСИЧНОСТИ - СВОД ЧЕТЫРЁХ ВЕТОК")
    a("=" * 78)
    a("20.09.2026. ЗАДАНИЙ ФЕРМЕ НОЛЬ, ЗАПУСКОВ ДВИЖКА НОЛЬ: всё ниже посчитано")
    a("по лежащим карточкам (%d ног паспортных и номинальных чемпионов, %d"
      % (D["n_legs"], D["n_baskets"]))
    a("закрытых корзин). Прибор: scripts/t373_toxicity_more.py, отчёт")
    a("воспроизводится его перезапуском. Деньги ноги - net_profit_liquidation.")
    a("")
    a("Ветки и их отчёты: docs/reports/T373_proxy.txt (не прокси ли он),")
    a("T373_year_transfer.txt (через годы), T373_label_owner.txt (чьё свойство),")
    a("T373_toxicity_reach.txt (что ещё предсказывает). Всё, что враждебная")
    a("проверка сняла, в этот ответ НЕ вошло; список снятого - в разделе 8.")
    a("")
    a("=" * 78)
    a("0. ОТВЕТ В ОДНОМ АБЗАЦЕ")
    a("=" * 78)
    a("Сверх бесплатного контроля признак не даёт НИЧЕГО ни на одной денежной")
    a("оси, и его собственный ЗНАМЕНАТЕЛЬ - деньги стороны на час её занятости -")
    a("лучше него по всем измеренным счётам сразу. Одно исключение найдено, и оно")
    a("не про деньги: по ярлыку признака больные стороны %d ног складываются в %d"
      % (D["fam"]["tox"]["n_legs"], D["fam"]["tox"]["n_fams"]))
    a("однонаправленные ВАЛЮТНЫЕ СЕМЬИ, накрывающие %d ног (нуль %.4f), а по"
      % (D["fam"]["tox"]["n_cov"], D["fam"]["tox"]["p_null"]))
    a("бесплатному ярлыку - в %d семьи на %d ногах (нуль %.4f). Это даёт то, чего у"
      % (D["fam"]["rate"]["n_fams"], D["fam"]["rate"]["n_cov"],
         D["fam"]["rate"]["p_null"]))
    a("проекта не было: сторону можно назвать для символа, по которому НЕТ НИ ОДНОЙ")
    a("карточки, - по чужим ногам с той же валютой (leave-one-out %d из %d против"
      % (D["fam"]["tox"]["loo_ok"], D["fam"]["tox"]["loo_n"]))
    a("%d из %d у бесплатного ярлыка при нуле около %.0f%%)."
      % (D["fam"]["rate"]["loo_ok"], D["fam"]["rate"]["loo_n"], D["fam"]["loo_null"]))
    a("")
    a("=" * 78)
    a("1. ЧТО ПРИЗНАК ДАЁТ СВЕРХ УЖЕ ИЗВЕСТНОГО")
    a("=" * 78)
    a("ПЕРВОЙ СТРОКОЙ, КАК И ПРОСИЛИ: на всех ДЕНЕЖНЫХ осях - ничего.")
    a("")
    a("1.1 УСТОЙЧИВОСТЬ ЯРЛЫКА МЕЖДУ ПОЛОВИНАМИ ОКНА, И КАЖДЫЙ ПРИЗНАК ПРОТИВ")
    a("    СВОЕГО СОБСТВЕННОГО НУЛЯ (а не против монеты)")
    a("")
    a("    ЗАЧЕМ СВОЙ НУЛЬ. У признака-СУММЫ (касса) устойчивость ярлыка между")
    a("    половинами берётся почти даром: стороны ноги разного размера, и")
    a("    большая сумма остаётся большей сама по себе. Нуль построен так:")
    a("    корзины ноги раздаются случайно в две псевдостороны ТЕХ ЖЕ размеров,")
    a("    разрез окна и пороги не трогаются, %d розыгрышей, зерно %d."
      % (DRAWS_NULL, SEED))
    a("")
    a("    признак                                    судимо  держ    факт   нуль  превыш.")
    a("    " + "-" * 76)
    for k in ("tox", "rate", "rate_s", "cash", "medh", "occ"):
        r = n[k]
        a("    %-42s %4d  %4d  %6.1f%% %5.1f%% %+6.1f пп"
          % (TITLES[k], r["judged"], r["held"], r["pct"], r["null_pct"], r["excess"]))
    a("    " + "-" * 76)
    a("    'судимо' - ног, где обе стороны дали не меньше %d закрытых корзин в"
      % MIN_BASKETS)
    a("    каждой половине И признак определён; 'держ' - на скольких ярлык")
    a("    больной стороны остался тем же во второй половине.")
    a("    КОНТРОЛЬ РАВНЫХ РАЗМЕРОВ (механизм доказан, а не назван): если")
    a("    псевдостороны сделать РАВНЫМИ по числу корзин, нуль кассы падает с")
    a("    %.1f%% до %.1f%%, а нуль ставки не шевелится (%.1f%% -> %.1f%%)."
      % (n["cash"]["null_pct"], D["hold_eq"]["cash"]["null_pct"],
         n["rate"]["null_pct"], D["hold_eq"]["rate"]["null_pct"]))
    a("")
    a("    ЧИТАТЬ ТАК: по единственной корректной оси - превышению над СВОИМ")
    a("    нулём - сильнейший признак корпуса это СТАВКА (%+.1f пп), признак"
      % n["rate"]["excess"])
    a("    токсичности слабее (%+.1f пп), касса почти пуста (%+.1f пп), а"
      % (n["tox"]["excess"], n["cash"]["excess"]))
    a("    занятость стороны ОТРИЦАТЕЛЬНА (%+.1f пп) - её ярлык устойчив у"
      % n["occ"]["excess"])
    a("    случайных сторон ЧАЩЕ, чем у настоящих.")
    a("")
    a("1.2 ОСТАЛЬНЫЕ ОСИ, ГДЕ ПРИЗНАК СРАВНИВАЛСЯ С БЕСПЛАТНЫМ (числа веток,")
    a("    выжившие у их проверяющих; ставка = знаменатель признака)")
    a("")
    m_t = D["years"]["mirror"]["tox"]["score"]
    m_r = D["years"]["mirror"]["rate"]["score"]
    a("    ось                                  признак     ставка       чья ось")
    a("    " + "-" * 76)
    a("    ярлык между половинами окна         %2d из %-2d    %2d из %-2d    бесплатное"
      % (n["tox"]["held"], n["tox"]["judged"], n["rate"]["held"], n["rate"]["judged"]))
    a("    покрытие корпуса, ног               %2d          %2d          бесплатное"
      % (n["tox"]["judged"], n["rate"]["judged"]))
    a("    превышение над СВОИМ нулём         %+.1f пп    %+.1f пп    бесплатное"
      % (n["tox"]["excess"], n["rate"]["excess"]))
    a("    годы, мишень 'признак'              %2d из %-2d    %2d из %-2d    признак"
      % (m_t["tox"][1], m_t["tox"][0], m_t["rate"][1], m_t["rate"][0]))
    a("    годы, мишень 'ставка'               %2d из %-2d    %2d из %-2d    бесплатное"
      % (m_r["tox"][1], m_r["tox"][0], m_r["rate"][1], m_r["rate"][0]))
    a("    сторона, где рычаг T-365 заплатил    3 из 3      3 из 3      поровну")
    a("    выбор НОГИ по будущему доходу (rho) -0.60/-0.46 +0.851      бесплатное")
    a("    предсказание пола стороны (rho)     -0.17/-0.41 +0.624      бесплатное")
    a("    предсказание смерти карточки         7 из 16    перевёрнут  ни один")
    a("    ярлык символа с ЧУЖОЙ карточки       84.5%      79.5%       признак +5.0 пп")
    a("    ярлык по СВОЕЙ истории в 24 мес.     88%        90%         бесплатное")
    a("    " + "-" * 76)
    a("    Источники строк: T373_year_transfer.txt (годы; зеркало мишени")
    a("    пересчитано здесь, раздел 3.1), T373_toxicity_reach.txt (доход, пол,")
    a("    смерть), T373_label_owner.txt (чужая карточка, своя история).")
    a("    В строке про чужую карточку 84.5% - число отчёта, а 79.5% это")
    a("    ЛУЧШИЙ бесплатный соперник (ярлык по ставке), досчитанный её")
    a("    проверяющим на ТЕХ ЖЕ 2427 карточках; собственный контроль отчёта")
    a("    там слабее (77.7%), и брать надо сильнейшего.")
    a("    Ни одна строка, где выигрывает признак, не значима: +5.0 пп это")
    a("    знаковый критерий около 0.15 при 15 символах.")
    a("")
    a("    ТЕ САМЫЕ ДЕНЬГИ, РАДИ КОТОРЫХ ВСЁ ЭТО МЕРЯЕТСЯ (кампания T-365,")
    a("    docs/reports/T365_band_*.txt; доход и пол показаны отдельно, как")
    a("    требует правило, и рядом стоят сделки):")
    a("")
    a("       нога    рука                 доход   пол     сделок  ярлык призн.  ставка")
    a("       " + "-" * 71)
    a("       GBPCHF  dec_sell_h336_f0.8   +325   -6.0%     1582   sell          sell")
    a("       EURGBP  dec_buy_h720_f0.8    +187   +0.0%     1393   buy           buy")
    a("       EURCHF  dec_sell_h720_f0.8    +70   -3.6%     1029   sell          sell")
    a("       AUDCAD  dec_buy_h336_f0.5    -192   -3.3%     5498   sell          sell")
    a("       " + "-" * 71)
    a("       Пол падает - значит капитала требуется МЕНЬШЕ, это в плюс руке.")
    a("       Три первые руки - строгое улучшение, и все три взведены на")
    a("       сторону, которую называют ОБА ярлыка. AUDCAD в сумму прибавки не")
    a("       входит: там выиграла рука на ЗДОРОВОЙ стороне и выиграла")
    a("       усыханием (доход -192 при упавшем поле). Итог для решения: на")
    a("       всех четырёх ногах оба ярлыка называют одну и ту же сторону,")
    a("       поэтому доля ПРИЗНАКА в этих деньгах равна нулю - кампания")
    a("       получила бы то же самое, взводя рычаг по бесплатной ставке.")
    a("")
    a("1.3 ЕДИНСТВЕННОЕ, ЧТО ПРИЗНАК ДАЁТ СВЕРХ КОНТРОЛЯ: ВАЛЮТНЫЕ СЕМЬИ")
    a("")
    a("    (На ВСЁМ окне признак определён у всех %d ног - молчал он только на"
      % D["fam"]["tox"]["n_legs"])
    a("    ПОЛОВИНАХ, где у четырёх ног знаменатель уходил через ноль.)")
    a("")
    a("    Больная сторона ноги держит валюту не как попало. По ярлыку признака")
    a("    на %d ногах:" % D["fam"]["tox"]["n_legs"])
    for c, role, lg in D["fam"]["tox"]["fams"]:
        a("       больная сторона %s %s: %s" % (role, c, ", ".join(lg)))
    a("    %d семьи накрывают %d ног из %d; у случайной расстановки ярлыков такое"
      % (D["fam"]["tox"]["n_fams"], D["fam"]["tox"]["n_cov"], D["fam"]["tox"]["n_legs"]))
    a("    или лучшее бывает с вероятностью %.4f (%d расстановок)."
      % (D["fam"]["tox"]["p_null"], DRAWS_FAM))
    a("    По БЕСПЛАТНОМУ ярлыку тех же ног семей %d, накрыто %d, нуль %.4f:"
      % (D["fam"]["rate"]["n_fams"], D["fam"]["rate"]["n_cov"], D["fam"]["rate"]["p_null"]))
    for c, role, lg in D["fam"]["rate"]["fams"]:
        a("       больная сторона %s %s: %s" % (role, c, ", ".join(lg)))
    a("")
    a("    ПРОВЕРКА, А НЕ ОПИСАНИЕ (leave-one-out): ногу выбрасывают, семьи")
    a("    строят по ОСТАЛЬНЫМ, и сторону выброшенной ноги называют по валюте.")
    a("       по признаку: названо %d ног из %d, верно %d"
      % (D["fam"]["tox"]["loo_n"], D["fam"]["tox"]["n_legs"], D["fam"]["tox"]["loo_ok"]))
    a("       по ставке:   названо %d ног из %d, верно %d"
      % (D["fam"]["rate"]["loo_n"], D["fam"]["rate"]["n_legs"], D["fam"]["rate"]["loo_ok"]))
    a("       нуль того же счёта на случайных ярлыках: %.0f%%" % D["fam"]["loo_null"])
    a("       ЧЕСТНОЕ ПАРНОЕ СРАВНЕНИЕ (два счёта выше идут по РАЗНЫМ ногам):")
    a("       на %d ногах, где отвечают ОБА (%s), признак верен %d, ставка %d."
      % (D["fam"]["loo_both_n"], ", ".join(D["fam"]["loo_both_legs"]),
         D["fam"]["loo_both_tox"], D["fam"]["loo_both_rate"]))
    a("")
    a("    ПО ГОДАМ (каждый год считается заново, окно режется на %d блока):"
      % D["years"]["nblocks"])
    a("       год  ярлык    ног  семей  накрыто  LOO       ярлык   ног семей LOO")
    for i in range(D["years"]["nblocks"]):
        rt = D["years"]["fam_year"]["tox"][i]
        rr = D["years"]["fam_year"]["rate"][i]
        a("       %d    признак  %3d  %5d  %7d  %2d из %-2d  ставка  %3d %5d %2d из %-2d"
          % (rt["block"], rt["legs"], rt["fams"], rt["cov"], rt["loo_ok"], rt["loo_n"],
             rr["legs"], rr["fams"], rr["loo_ok"], rr["loo_n"]))
    tt = sum(r["loo_ok"] for r in D["years"]["fam_year"]["tox"])
    tn = sum(r["loo_n"] for r in D["years"]["fam_year"]["tox"])
    rt_ = sum(r["loo_ok"] for r in D["years"]["fam_year"]["rate"])
    rn = sum(r["loo_n"] for r in D["years"]["fam_year"]["rate"])
    a("       ИТОГО по годам: признак %d из %d, ставка %d из %d." % (tt, tn, rt_, rn))
    a("")
    a("    ЧЕСТНО О ЦЕНЕ ЭТОГО ВЫВОДА, тремя пунктами:")
    a("      * сравнение ярлыков сделано ПОСЛЕ того, как оба посчитаны, то есть")
    a("        выбран более складный из двух; даже со штрафом за этот выбор")
    a("        вероятность остаётся порядка %.3f, но это не предрегистрация;"
      % min(1.0, 2 * D["fam"]["tox"]["p_null"]))
    a("      * независимых наблюдений здесь СТОЛЬКО, СКОЛЬКО СЕМЕЙ (%d), а не"
      % D["fam"]["tox"]["n_fams"])
    a("        сколько ног: шесть ног с CHF делят один франк;")
    a("      * ГРАНИЦА КОРПУСА: окно одно и режим в нём один; семья 'больная")
    a("        сторона покупает CHF' может быть именем четырёхлетнего укрепления")
    a("        франка, а не свойством сетки.")
    a("")
    a("=" * 78)
    a("2. НЕ ПРОКСИ ЛИ ОН. ЧТО РЕКОМЕНДУЕТСЯ ВМЕСТО НЕГО")
    a("=" * 78)
    a("РЕКОМЕНДУЕТСЯ СТАВКА СТОРОНЫ: деньги стороны, делённые на часы, когда у")
    a("неё была открыта корзина. Это ЗНАМЕНАТЕЛЬ самого признака, то есть уже")
    a("прочитанная величина, и по всем счётам она лучше отношения:")
    a("   * ярлык держится %d из %d ног против %d из %d у признака;"
      % (n["rate"]["held"], n["rate"]["judged"], n["tox"]["held"], n["tox"]["judged"]))
    a("   * определена на ВСЕХ %d ногах, признак молчит на %d (EURCAD, EURGBP,"
      % (n["rate"]["judged"], n["rate"]["judged"] - n["tox"]["judged"]))
    a("     GBPCHF, USDJPY) - и среди них ДВЕ из трёх, где рычаг заплатил;")
    a("   * превышение над своим нулём %+.1f пп против %+.1f пп;"
      % (n["rate"]["excess"], n["tox"]["excess"]))
    a("   * на всех трёх ногах, где рычаг T-365 прибавил доход, называет ТУ ЖЕ")
    a("     сторону, что и признак (3 из 3).")
    a("")
    a("ГДЕ ОНИ ВСЁ-ТАКИ РАСХОДЯТСЯ (окно целиком): %s." % ", ".join(dis["legs"]))
    a("Все %d расхождения лежат среди %d самых ТОНКИХ ног корпуса (по числу"
      % (len(dis["legs"]), dis["worst_rank"]))
    a("корзин на более редкой стороне); у случайного размещения %d расхождений"
      % len(dis["legs"]))
    a("по %d ногам это бывает с вероятностью %.4f." % (dis["n"], dis["p_thin"]))
    a("")
    a("   нога     корзин buy/sell  ставка buy   ставка sell  ярлык ставки  ярлык призн.")
    a("   " + "-" * 74)
    for r in sorted(W, key=lambda x: x["thin"]):
        mark = " <-- спор" if r["symbol"] in dis["legs"] else ""
        a("   %-8s %5d/%-6d %11s %12s  %-13s %s%s"
          % (r["symbol"], r["n_buy"], r["n_sell"], fmt(r["rate_buy"]),
             fmt(r["rate_sell"]), r["sick_rate"], r["sick_tox"] or "-", mark))
    a("   " + "-" * 74)
    a("   Ставка - единицы счёта карточки на час занятости стороны (у центового")
    a("   профиля это центы); больная та сторона, у кого ставка МЕНЬШЕ.")
    a("   Ярлык кассы (сумма денег стороны) совпадает со ставкой на %d ногах из %d,"
      % (sum(1 for r in W if r["sick_cash"] == r["sick_rate"]), len(W)))
    a("   поэтому касса в рекомендацию не идёт: тот же ответ при худшем нуле.")
    a("")
    a("ПОЧЕМУ ДЕЛЕНИЕ ВРЕДИТ, механизмом, а не счётом: знаменатель у четырёх ног")
    a("проходит через ноль (ставка стороны не положительна), и отношение к нему")
    a("мерой пересиживания быть перестаёт - отсюда ровно те 4 ноги молчания. А")
    a("самые крупные значения признака сидят на самых МАЛЫХ положительных")
    a("знаменателях, то есть шкала признака задаётся тем, что стоит в делителе.")
    a("")
    a("=" * 78)
    a("3. ГОДИТСЯ ЛИ ОН ВПЕРЁД: ГОДЫ, КРИЗИС, ПОЛУРАСПАД, ЧАСТОТА ПЕРЕСЧЁТА")
    a("=" * 78)
    a("3.1 ЗЕРКАЛО ГОДОВОЙ ТАБЛИЦЫ (пересчитано здесь, потому что на этом стоял")
    a("    главный вывод ветки 'через годы'). Мишенью назначается ярлык, который")
    a("    надо угадать в году k+1; предсказатели считаются по году k.")
    a("")
    a("    мишень      пар   признак     ставка      касса")
    a("    " + "-" * 60)
    for target in ("tox", "rate", "cash"):
        m = D["years"]["mirror"][target]
        s = m["score"]
        a("    %-10s %4d   %2d из %-3d  %2d из %-3d  %2d из %-3d"
          % (target, m["pairs"], s["tox"][1], s["tox"][0], s["rate"][1],
             s["rate"][0], s["cash"][1], s["cash"][0]))
    a("    " + "-" * 60)
    a("    ЧИТАТЬ ТАК: выигрывает тот, кого назначили мишенью. Заявленный веткой")
    a("    перевес признака (90% против 84%) существует только при мишени")
    a("    'признак'; при мишени 'ставка' счёт зеркальный (%d из %d против %d из %d)."
      % (D["years"]["mirror"]["rate"]["score"]["rate"][1],
         D["years"]["mirror"]["rate"]["score"]["rate"][0],
         D["years"]["mirror"]["rate"]["score"]["tox"][1],
         D["years"]["mirror"]["rate"]["score"]["tox"][0]))
    a("    Перевеса у признака в этой таблице нет вовсе.")
    a("")
    a("3.2 ПОЛУРАСПАД. За 24 месяца согласие ярлыка не выходит из полосы 74..86%")
    a("    (T373_year_transfer.txt, раздел про блоки по 3 мес.), НО это среднее")
    a("    двух разных классов: у 11 ног из 14 годовой ярлык ПОСТОЯНЕН и кривая")
    a("    держится 82..91%, а у 3 ног, где ярлык движется (AUDCAD, AUDNZD,")
    a("    CADCHF), она уходит ниже монеты уже на лаге 3 и падает до 23% на 24")
    a("    месяца (разложение счёл проверяющий ветки). Практическое следствие:")
    a("    применять ярлык только там, где он ПОСТОЯНЕН по всем имеющимся годам;")
    a("    это фильтр, а не предсказание, и он отсекает 3 ноги из 14.")
    a("")
    a("3.3 ЧАСТОТА ПЕРЕСЧЁТА. Ярлык по ВСЕЙ прошлой истории угадывает следующий")
    a("    год не хуже ярлыка по ПРОШЛОМУ году (28 из 30 против 27 из 30,")
    a("    парно 1:2, знаковый критерий 1.000 - счёт проверяющего ветки годов).")
    a("    Значит ежегодный ПЕРЕСЧЁТ на скользящем годе ничего не покупает:")
    a("    считать по всей истории, пересматривать при добавлении года.")
    a("")
    a("3.4 КРИЗИС. На разрезе вокруг 2024-08-05 признак верен на 3 ногах из 5")
    a("    против собственного плацебо 81% по 67 датам; при 5 судимых ногах")
    a("    чистый шум даёт такой или худший исход в 24% случаев. Это")
    a("    ПОДОЗРЕНИЕ, не факт, и второго кризиса в корпусе нет.")
    a("")
    a("=" * 78)
    a("4. МОЖНО ЛИ НАЗВАТЬ БОЛЬНУЮ СТОРОНУ ЖИВОГО БОТА И ИЗ ЧЕГО")
    a("=" * 78)
    a("ДА, тремя способами, в порядке убывания надёжности:")
    a("")
    a("   (а) ПО ЛЮБОЙ УЖЕ ПОСЧИТАННОЙ КАРТОЧКЕ ТОГО ЖЕ СИМВОЛА. Ярлык одной")
    a("       чужой геометрии совпадает с ярлыком большинства ста геометрий того")
    a("       же символа в 84.5% случаев у признака и 79.5% у бесплатного ярлыка")
    a("       по ставке; на уверенной половине (большой запас) 92.7%.")
    a("       Источник: T373_label_owner.txt, разделы 1 и 1b.")
    a("   (б) ПО СОБСТВЕННОЙ ИСТОРИИ БОТА. Ярлык по первым K месяцам против")
    a("       ярлыка той же карточки за 4 года (T373_label_owner.txt, раздел 9):")
    a("       признак 72 / 76 / 80 / 88 процентов при K = 3 / 6 / 12 / 24 мес.,")
    a("       бесплатный ярлык 74 / 81 / 86 / 90 там же (её проверяющий")
    a("       пересчитал контроль на ТОМ ЖЕ множестве карточек и получил")
    a("       75 / 81 / 87 / 90). Бесплатный выигрывает на ВСЕХ четырёх сроках.")
    a("       Минимум данных - %d закрытых корзин на сторону, иначе не судить."
      % MIN_BASKETS)
    a("   (в) ЕСЛИ КАРТОЧЕК ПО СИМВОЛУ НЕТ ВОВСЕ - по ВАЛЮТЕ, и это новое")
    a("       (раздел 1.3). В этом окне: больная сторона ПОКУПАЕТ CHF, ПРОДАЁТ")
    a("       USD, ПРОДАЁТ AUD. Правило применимо, когда символ делит валюту с")
    a("       тремя и более известными ногами; проверка leave-one-out дала %d"
      % D["fam"]["tox"]["loo_ok"])
    a("       верных из %d названных при нуле около %.0f%%."
      % (D["fam"]["tox"]["loo_n"], D["fam"]["loo_null"]))
    a("")
    a("НЕТ - по ЛЕНТЕ. Правило знака сноса называет сторону в 6 случаях из 15")
    a("(40%), то есть хуже бесплатного 'назвать всем одну сторону' (73% на тех же")
    a("15 символах); T373_label_owner.txt, раздел 8 с правкой её проверяющего.")
    a("")
    a("ПУБЛИКУЕТСЯ ПРАВИЛО, А НЕ СПИСОК: состав семьи и ярлык ноги обязаны")
    a("пересчитываться в момент решения; список имён из этого отчёта - улика")
    a("сегодняшнего дня, а не знание.")
    a("")
    a("=" * 78)
    a("5. ОДИН СЛЕДУЮЩИЙ ШАГ")
    a("=" * 78)
    ns = D["next"]
    nb, nsell = ns["sides"]["buy"], ns["sides"]["sell"]
    a("ШАГ: кампания формы T-365 (срезание цели по возрасту корзины) на ноге")
    a("%s, руки на ОБЕИХ сторонах. Это единственная нога, где бесплатный" % ns["symbol"])
    a("ярлык и признак называют РАЗНЫЕ стороны и при этом карточка паспортная:")
    a("   %s" % ns["card"].replace(chr(92), "/"))
    a("   окно %s, сделок %s, ликвидация %s."
      % (" .. ".join(ns["period"] or []), ns["trades"], fmt(ns["liq"], 1)))
    a("")
    a("ЦЕНА: 12 рук (2 стороны x пороги 168/336/720 ч x доли 0.5/0.8) плюс")
    a("контроль = 13 ЗАДАНИЙ ФЕРМЕ, и до них мини-прогон в 3 руки (контроль,")
    a("buy 336 ч 0.8, sell 336 ч 0.8). Ферма сейчас занята T-367 - шаг ставится")
    a("после неё, локально не считается.")
    a("")
    a("ЧТО СПОРИТ (числа окна, посчитаны здесь):")
    a("   ставка buy %s против sell %s  -> бесплатный ярлык: больна BUY"
      % (fmt(nb["rate"]), fmt(nsell["rate"])))
    a("   признак buy %s против sell %s  -> ярлык признака: больна SELL"
      % (fmt(nb["tox"], 2), fmt(nsell["tox"], 2)))
    a("   касса buy %s против sell %s" % (fmt(nb["cash"], 1), fmt(nsell["cash"], 1)))
    a("   корзин buy %d, sell %d; медианная жизнь %s ч и %s ч"
      % (nb["n"], nsell["n"], fmt(nb["medh"], 2), fmt(nsell["medh"], 2)))
    a("")
    a("ПРЕДСКАЗАНИЕ, ЗАПИСАННОЕ ДО ПРОГОНА (20.09.2026):")
    a("   1. Хотя бы одна из шести рук на BUY даст СТРОГОЕ улучшение: прибавка")
    a("      дохода не меньше %+.0f (1%% от ликвидации %s) при поле не хуже"
      % (0.01 * (ns["liq"] or 0), fmt(ns["liq"], 1)))
    a("      контроля. На SELL строгого улучшения не будет, либо оно окажется")
    a("      меньше лучшей руки BUY.")
    a("   2. ПРОМАХ НАЗЫВАЕТСЯ ЧИСЛОМ: если лучшая рука SELL превзойдёт лучшую")
    a("      руку BUY по прибавке дохода больше чем на %.0f, спор выигран"
      % (0.01 * (ns["liq"] or 0)))
    a("      признаком, и вывод 'признак нигде не бьёт бесплатное' сужается до")
    a("      'нигде, кроме тонких ног'.")
    a("   3. МИНИ СУДИТСЯ СРАБАТЫВАНИЕМ, А НЕ ЗАВЕРШЕНИЕМ: при пороге 336 ч")
    a("      рычаг обязан коснуться %d корзин на buy и %d на sell - числа РАЗНЫЕ,"
      % (nb["long"][336]["baskets"], nsell["long"][336]["baskets"]))
    a("      и именно поэтому мини берёт 336 ч, а не 168 ч, где их поровну")
    a("      (%d и %d) и протечку рычага на вторую сторону не отличить от работы."
      % (nb["long"][168]["baskets"], nsell["long"][168]["baskets"]))
    a("      Совпадение числа циклов с контролем бит в бит = рычаг не взвёлся.")
    a("   4. ОСНОВАНИЕ ПРЕДСКАЗАНИЯ (механизм, а не вера): у BUY %.0f%% всех часов"
      % (100.0 * nb["long"][168]["hours"] / max(1e-9, nb["busy"])))
    a("      занятости лежит в корзинах старше 168 ч, и эти часы приносят %s;"
      % fmt(nb["long"][168]["money"], 0))
    a("      у SELL те же длинные корзины занимают %.0f%% часов и приносят %s."
      % (100.0 * nsell["long"][168]["hours"] / max(1e-9, nsell["busy"]),
         fmt(nsell["long"][168]["money"], 0)))
    a("      То есть BUY стоит в пересиживании, которое не платит, а SELL - в")
    a("      пересиживании, которое платит.")
    a("")
    a("ЧЕГО ЭТОТ ШАГ НЕ КУПИТ, СКАЗАНО ЗАРАНЕЕ: он судит ОДНУ ногу. Две другие")
    a("ноги спора (GBPJPY, USDCHF) стоят на пятимесячных карточках в 369 и 63")
    a("корзины, и опыт на них будет судиться шумом.")
    a("")
    a("=" * 78)
    a("6. ОТДЕЛЬНО ПО ЗАКАЗУ ОПЕРАТОРА: ПРОЦЕДУРА, ПО КОТОРОЙ ТОРГОВАЛ БОТ")
    a("=" * 78)
    a(BOT_PROCEDURE)
    a("=" * 78)
    a("7. ОГОВОРКИ, У КАЖДОЙ НАЗВАН РОД")
    a("=" * 78)
    a("ДОЛГ (владелец T-373) - лечится названным прогоном:")
    a(" * Чей ярлык верен там, где признак и ставка спорят, решается только")
    a("   кампанией раздела 5; пока её нет, вывод 'признак не бьёт бесплатное'")
    a("   держится на ногах, где они СОГЛАСНЫ.")
    a(" * Заработает ли перевзвод рычага по ГОДОВОМУ ярлыку больше, чем взвод")
    a("   один раз на всё окно, не измерено: это отдельный прогон.")
    a(" * Правило валютной семьи не проверено НИ НА ОДНОМ символе вне этих 18.")
    a("   Прогона оно не требует вовсе - нужны лежащие карточки других")
    a("   символов; это дешёвый долг, а не граница корпуса.")
    a("")
    a("ГРАНИЦА КОРПУСА - никакой прогон не лечит:")
    a(" * Окно одно (2022-06..2026-07) и рынок один. Половины, годы и семьи")
    a("   нарезаны из НЕГО ЖЕ; независимых лет 4, независимых ног 18, а")
    a("   независимых валютных семей 3. Все вероятности завышены в пользу")
    a("   любого ярлыка, и насколько - этим корпусом не установить.")
    a(" * Корпус из 18 ног СМЕШАННЫЙ: 14 паспортных карточек длиной около 4.1")
    a("   года и 4 карточки длиной около 0.45 года (EURCAD, GBPJPY, NZDCAD,")
    a("   USDCHF). Самая тонкая нога корпуса несёт 63 корзины на обе стороны.")
    a(" * По каждой ноге читается карточка ОДНОГО чемпиона, то есть конфига,")
    a("   уже прошедшего отбор по деньгам; корзина целиком отнесена к тому")
    a("   отрезку, где ЗАКРЫЛАСЬ (почасовой разбивки колен в карточке нет).")
    a(" * Кризис в окне ровно один, поэтому провал признака на нём остаётся")
    a("   подозрением навсегда.")
    a(" * Ни одна цифра отчёта не отвечает на вопрос 'сколько мы заработаем':")
    a("   спред, проскальзывание и оборот здесь не участвуют, всё посчитано по")
    a("   уже готовым карточкам.")
    a("")
    a("=" * 78)
    a("8. ЧТО СНЯЛА ВРАЖДЕБНАЯ ПРОВЕРКА И В ОТВЕТ НЕ ВОШЛО")
    a("=" * 78)
    a(" * 'Признак есть прокси бесплатной кассы' - формулировка сильнее чисел:")
    a("   с кассой он согласен на 15 ногах из 18, а 18 из 18 совпадают КАССА и")
    a("   ЗНАМЕНАТЕЛЬ. Защитимое: признак нигде не бьёт бесплатное.")
    a(" * 'Касса - сильнейший бесплатный признак' (94.4% против 92.9%) - шкала")
    a("   неверна, у суммы свой нуль 82.8%; см. раздел 1.1.")
    a(" * 'Перенос через годы: признак 90% против 84% у контроля' - диагональ")
    a("   таблицы; зеркало в разделе 3.1.")
    a(" * 'Годовой разрез закрывает дыру и это главный положительный результат'")
    a("   - круговое: у EURGBP и GBPCHF ярлык ВСЕГО ОКНА определён, и рычаг")
    a("   взводился именно по нему; на собственном паспортном каталоге EURGBP")
    a("   годовой ярлык переносится в 33% случаев, хуже монеты.")
    a(" * 'Ярлык на две трети свойство рынка (ICC 0.65)' - контроль на тех же")
    a("   1384 карточках даёт 0.59, по учебной ICC(1) 0.59 против 0.58.")
    a(" * 'Согласие растёт с запасом ярлыка (92.7% / 76.0%, rho +0.819)' -")
    a("   воспроизводится гауссом без всякой структуры (92.2% / 76.1% / +0.792).")
    a(" * 'Число корзин свыше 720 ч: 9 из 11, монета 0.0327' - против своего")
    a("   нуля 81.8% против 82.2%, информации ноль.")
    a(" * 'Семь смертей не набрали 8 корзин' - у двух из них корзин хватало (17")
    a("   и 13), но не закрылось НИ ОДНОЙ короткой, и признак там равен 0/0.")
    a("")
    a("ПРИБОР: scripts/t373_toxicity_more.py, 13 проверок в --self-test. Ими")
    a("поймано 12 подсунутых поломок из 12: переворот ярлыка признака и ярлыка")
    a("по деньгам, снятый сторож ничьей, равные размеры псевдосторон в нуле,")
    a("ворота 8 -> 2 корзины, порог 48 -> 480 ч, прибитая мишень зеркала,")
    a("утечка ноги в свою же семью, семья из разнонаправленных ног, разрез")
    a("половин и годового блока по ОТКРЫТИЮ вместо закрытия (обе половины")
    a("отдельно). Зерно %d, розыгрышей %d и %d; отчёт и его JSON"
      % (SEED, DRAWS_NULL, DRAWS_FAM))
    a("воспроизводятся побайтово при повторном запуске.")
    return chr(10).join(L) + chr(10)


BOT_PROCEDURE = """Оператор просил расписать простым языком, по какой процедуре торговал бот -
в связи с числом "зеркало стоит 1 627 705, 18.1x депозита кампаний".

СНАЧАЛА ПРО САМО ЧИСЛО, потому что в нём склеены два разных объекта
(источник: docs/reports/T368_parallel_account.txt, docs/reports/T368_harvest_branches.txt):
  * 1 627 705 - это ЗЕРКАЛО: сколько наличных нужно, чтобы держать те же
    позиции БЕЗ ПЛЕЧА. Номинал = пик маржи x плечо, и от плеча он не зависит
    (сверено на 1:500 и 1:40: 45 600 против 45 589, расхождение 0.02%).
    Для корзины из 12 ног это 18.1x депозита кампаний (90 000) и 54.4x
    измеренного общего счёта под ту же корзину (29 934, T-268).
  * 4.4% годовых - это НЕ доходность зеркала. Это исправленный потолок
    ДЕШЁВОЙ формы (одна отложка у колена n, капитал 24 439) после того, как
    враждебная проверка убрала из него произведения двух минусов. Доходность
    полного зеркала на свой номинал равна 22 681 / 1 627 705, то есть 1.4% в
    год; те же деньги на сеточной стороне дают 85.2% (T-268).
  ЧИТАТЬ ТАК: зеркало проигрывает не идеей, а ценой места - тот же лот стоит
  на порядок больше денег.

ТЕПЕРЬ ПРОЦЕДУРА. Источник - docs/FIELDS.md (рендер словаря полей из
docs/fields.yaml и комментариев python_bridge/config.py); в скобках имена
полей, чтобы любое слово можно было проверить.

1. ДВЕ НЕЗАВИСИМЫЕ СЕТКИ НА ОДНОМ СИМВОЛЕ. Бот ведёт отдельно сетку покупок
   и сетку продаж; у каждой свои шаги, свои множители, своя цель и свой
   мастер-выключатель (trade_buy, trade_sell). Они не знают друг о друге -
   именно поэтому весь этот отчёт про "больную СТОРОНУ", а не про ногу.

2. ПЕРВЫЙ ОРДЕР. Когда сторона пуста, бот открывает рыночный ордер базовым
   объёмом (lots_base_buy / lots_base_sell, у чемпионов обычно 0.01-0.02
   лота). Открыть разрешают ворота: недельное окно (trade_start_*/trade_end_*),
   спред не выше max_spread, отсутствие календарной паузы (new_position_pauses)
   и, если включён, свечной фильтр (candles_for_open_first_order) - причём
   провал фильтра не просто запрещает ордер, а усыпляет сторону на несколько
   баров. Направление первого ордера НЕ прогнозируется: сетка покупок всегда
   покупает.

3. ДОБОР КОЛЕН ПРОТИВ ЦЕНЫ. Если цена пошла ПРОТИВ стороны на расстояние шага
   (grid_step_base_pips_*) от самого глубокого уже стоящего ордера, бот
   добавляет следующее колено. Шаг может расти с глубиной: начиная с колена
   grid_level_base_* к нему прибавляется grid_add_pips_base_* за каждое колено
   (есть ещё второй и третий ярусы). Между доборами может стоять пауза
   (min_time_step), а число ордеров стороны ограничено (max_open_orders_base_*).

4. МАРТИНГЕЙЛ. Объём колена умножается на множитель (multi_lots_factor_base_*)
   начиная с колена mult_start_base_*; до него множителя нет. Рост множителя
   замораживается на колене mult_stop_base_*, а сверху стоит потолок объёма
   max_lot_base_* - и это КОЭФФИЦИЕНТ к базовому лоту, а не абсолютный лот.

5. ЗАКРЫТИЕ КОРЗИНЫ ЦЕЛИКОМ. Все ордера стороны закрываются РАЗОМ, когда цена
   возвращается на take_proffit_base_pips_* пипсов - либо от средневзвешенной
   цены корзины, либо от уровня безубытка (tp_type_base_*). С глубиной цель
   правится: начиная с колена take_proffit_level1_base_* к ней прибавляется
   take_proffit_level1_corr_base_* пипсов за колено. Сетка ничего не
   предсказывает - она ведёт безубыток за ценой и ждёт отката.

6. И СНАЧАЛА. После закрытия сторона снова пуста и всё начинается с пункта 2.
   Один такой заход от первого ордера до закрытия и есть КОРЗИНА (цикл) - та
   самая единица, которой считаны все числа этого отчёта.

7. ЧЕМ ЭТО КОНЧАЕТСЯ ПЛОХО. Корзина, которая не дождалась отката, живёт
   месяцами и тянет плавающий убыток - "висяк". Смерть счёта - стоп-аут при
   уровне маржи 50%, то есть при плавающем минусе в половину номинала.

8. КАК ЭТО ВЫГЛЯДИТ НА ЖИВОМ ЧЕМПИОНЕ (GBPCHF, паспортная карточка): базовый
   лот 0.02 на обе стороны; шаг сетки 16 пипсов у buy и 42 у sell; с колена 6
   шаг buy растёт на 5 пипсов за колено; множитель лота 1.63 у buy с колена 4
   и 2.26 у sell с колена 5, рост заморожен на колене 10; потолок объёма 13.07
   базовых лотов; цель 13 пипсов у buy и 23 у sell от уровня безубытка, с
   колена 4 цель растёт на 1 пипс за колено; не более 15 ордеров на сторону.
   Как это легло по факту: из 1579 закрытых корзин 805 закрылись на ПЕРВОМ
   колене, 358 на втором, 158 на третьем и 258 глубже четвёртого.

9. ГДЕ В ЭТОЙ ПРОЦЕДУРЕ СТОИТ РЫЧАГ, ПРО КОТОРЫЙ ВЕСЬ ОТЧЁТ. Поля
   take_profit_decay_after_hours_base_* и take_profit_decay_frac_base_* (их у
   настоящего советника нет, это наша добавка) срезают цель корзине, которая
   живёт дольше названного числа часов: бот перестаёт ждать полного отката и
   соглашается на меньшее. Кампания T-365 срезала цель ОДНОЙ стороне и
   померила, что будет. Отсюда и вопрос всего дня: какой из двух сторон
   срезать - и можно ли назвать её ЗАРАНЕЕ.
"""


# ---------------------------------------------------------------- self-test
def _rows(n, hours, money, t0=0, step=3600):
    """Synthetic baskets: (open, close, hours, money, levels)."""
    out = []
    for i in range(n):
        c = t0 + (i + 1) * step
        out.append((c - 1, c, hours, money, 1))
    return out


def self_test():
    bad = []
    # 1. DIRECTION. Sick by rate = the SMALLER rate; sick by tox = the BIGGER.
    fb = {"rate": 1.0, "tox": 2.0, "cash": 100.0, "n": 10}
    fs = {"rate": 5.0, "tox": 9.0, "cash": 900.0, "n": 10}
    if label(fb, fs, "rate") != "buy" or label(fb, fs, "cash") != "buy":
        bad.append("направление ярлыка по деньгам перевёрнуто")
    if label(fb, fs, "tox") != "sell":
        bad.append("направление ярлыка признака перевёрнуто")
    # 2. TIE GUARD
    if label({"rate": 1.0}, {"rate": 1.0}, "rate") is not None:
        bad.append("ничья получила ярлык")
    if label({"rate": None}, {"rate": 1.0}, "rate") is not None:
        bad.append("неопределённая сторона получила ярлык")
    # 3. FEATURE ARITHMETIC: a side without hangs has tox 1.0, a hang lifts it
    f = feats(_rows(4, 10.0, 5.0), 1000.0)
    if f["tox"] is None or abs(f["tox"] - 1.0) > 1e-9:
        bad.append("сторона без висяков дала признак %r" % f["tox"])
    f2 = feats(_rows(3, 10.0, 10.0) + _rows(1, 1000.0, 0.0, t0=10 ** 6), 1000.0)
    if f2["tox"] is None or f2["tox"] <= 1.0:
        bad.append("висяк не поднял признак: %r" % f2["tox"])
    # 4. THE GATE. Both published thresholds are pinned by value, because every
    #    number of the report is computed at these two and a silent change to
    #    either invalidates all of them. Then the gate is checked functionally
    #    on fixed counts (4 per side per half must be refused, 10 accepted).
    if (MIN_BASKETS, SHORT_H) != (8, 48.0):
        bad.append("пороги отчёта подменены: MIN_BASKETS %r, SHORT_H %r"
                   % (MIN_BASKETS, SHORT_H))
    mid = 100 * 3600

    def _leg(k):
        return {"buy": _rows(k, 10.0, 1.0, t0=0) + _rows(k, 10.0, 1.0, t0=mid),
                "sell": _rows(k, 10.0, 2.0, t0=0) + _rows(k, 10.0, 2.0, t0=mid)}
    if any(hold_of(_leg(4), mid, 0, 200 * 3600)[k][0] for k in BIG):
        bad.append("нога с четырьмя корзинами на половину попала в счёт")
    if not hold_of(_leg(10), mid, 0, 200 * 3600)["cash"][0]:
        bad.append("нога с десятью корзинами на половину НЕ попала в счёт")
    # 4b. THE HALVES ARE CUT BY THE CLOSE, NOT BY THE OPEN. All 16 baskets below
    #     OPEN before the middle, 8 of them CLOSE after it: by close each half
    #     holds 8 and the leg is judged, by open the second half is empty.
    def _late(k, money):
        early = [(i * 3600, i * 3600 + 1800, 10.0, money, 1) for i in range(1, k + 1)]
        late = [(50 * 3600 + i * 3600, mid + i * 3600, 10.0, money, 1)
                for i in range(1, k + 1)]
        return early + late
    late_leg = {"buy": _late(8, 1.0), "sell": _late(8, 2.0)}
    if not hold_of(late_leg, mid, 0, 200 * 3600)["cash"][0]:
        bad.append("разрез половин идёт по ОТКРЫТИЮ, а не по закрытию корзины")
    ra, rb = split_halves([(0, 10, 1.0, 1.0, 1), (5, 30, 1.0, 1.0, 1)], 20)
    if len(ra) != 1 or len(rb) != 1 or rb[0][0] != 5:
        bad.append("разрез по закрытию сломан: %d/%d" % (len(ra), len(rb)))
    # 5. THE NULL MUST KEEP THE SIDE SIZES. On a leg whose sides differ 10x the
    #    sum-shaped feature holds its label almost always by size alone, while
    #    the rate-shaped one sits at a coin. Equal sizes must kill that.
    rnd = random.Random(7)
    big = [(i * 3600, i * 3600 + 1800, rnd.uniform(1.0, 20.0), rnd.uniform(-5.0, 10.0), 1)
           for i in range(1, 121)]
    small = [(i * 3600 + 900, i * 3600 + 2700, rnd.uniform(1.0, 20.0),
              rnd.uniform(-5.0, 10.0), 1) for i in range(1, 25)]
    leg = {"X": {"rows": {"buy": big, "sell": small}, "t0": 0,
                 "t1": 130 * 3600, "mid": 65 * 3600}}
    keep = hold_and_null(leg, draws=60, seed=11, equal_sizes=False)
    same = hold_and_null(leg, draws=60, seed=11, equal_sizes=True)
    if keep["cash"]["null_pct"] is None or keep["cash"]["null_pct"] < 65.0:
        bad.append("нуль кассы при разных размерах сторон вышел %r - размеры не сохранены"
                   % (keep["cash"]["null_pct"],))
    if same["cash"]["null_pct"] is None or same["cash"]["null_pct"] > 65.0:
        bad.append("нуль кассы при РАВНЫХ размерах не упал: %r" % (same["cash"]["null_pct"],))
    if keep["rate"]["null_pct"] is not None and keep["rate"]["null_pct"] > 70.0:
        bad.append("нуль ставки подозрительно высок: %r" % (keep["rate"]["null_pct"],))
    # 6. FAMILIES: one-directional only, and a single flip must destroy one
    labs = [("AUDCHF", "sell"), ("EURCHF", "sell"), ("GBPCHF", "sell")]
    f3 = families(labs)
    if len(f3) != 1 or f3[0][0] != "CHF" or f3[0][1] != "покупает":
        bad.append("семья CHF не собралась: %r" % (f3,))
    if families(labs[:2] + [("GBPCHF", "buy")]):
        bad.append("разнонаправленный набор признан семьёй")
    # 7. LOO MUST NOT SEE THE HELD-OUT LEG. Three CHF legs make a family only
    #    together; dropping one leaves two, i.e. no family, i.e. no answer.
    ok, nn, _d = loo(labs)
    if nn != 0:
        bad.append("leave-one-out ответил, хотя без выброшенной ноги семьи нет")
    labs4 = labs + [("NZDCHF", "sell")]
    ok4, n4, _d4 = loo(labs4)
    if n4 != 4 or ok4 != 4:
        bad.append("leave-one-out на четырёх ногах дал %d из %d" % (ok4, n4))
    # 8. YEAR BLOCK EDGE: a basket closing exactly at the block start belongs to
    #    the NEW block (lo <= close < hi), and MIN_BASKETS still applies
    rows = {"buy": _rows(8, 10.0, 1.0, t0=0, step=3600),
            "sell": _rows(8, 10.0, 2.0, t0=0, step=3600)}
    lo = rows["buy"][0][1]
    if block_labels(rows, lo, lo + YEAR) is None:
        bad.append("корзина, закрытая РОВНО на границе блока, выпала из него")
    if block_labels(rows, lo + 1, lo + YEAR) is not None:
        bad.append("ворота по числу корзин в годовом блоке не сработали")
    # 9. MIRROR MUST COMPUTE EVERY TARGET, not a hardcoded one
    legs_fake = {}
    for sym in ("AUDCAD", "EURUSD"):
        # buy carries hangs (tox above 1), sell does not (tox exactly 1)
        buy = (_rows(MIN_BASKETS, 10.0, 1.0, t0=0, step=3600)
               + _rows(2, 500.0, 0.0, t0=10 * 3600, step=3600)
               + _rows(MIN_BASKETS, 10.0, 1.0, t0=int(YEAR), step=3600)
               + _rows(2, 500.0, 0.0, t0=int(YEAR) + 10 * 3600, step=3600))
        sell = (_rows(MIN_BASKETS, 10.0, 9.0, t0=0, step=3600)
                + _rows(MIN_BASKETS, 10.0, 9.0, t0=int(YEAR), step=3600))
        legs_fake[sym] = {"rows": {"buy": buy, "sell": sell}, "t0": 0,
                          "t1": int(2 * YEAR), "mid": YEAR}
    yt = year_tables(legs_fake)
    if set(yt["mirror"]) != {"tox", "rate", "cash"}:
        bad.append("зеркало посчитано не по всем мишеням: %r" % (list(yt["mirror"]),))
    if yt["mirror"]["rate"]["score"]["rate"][0] == 0:
        bad.append("мишень 'ставка' не дала ни одной пары - мишень подменена")
    if bad:
        sys.stdout.write("САМОПРОВЕРКА ПРОВАЛЕНА:" + chr(10))
        for b in bad:
            sys.stdout.write("  * " + b + chr(10))
        return 1
    sys.stdout.write("самопроверка t373_toxicity_more: OK (%d проверок)" % 13 + chr(10))
    return 0


# --------------------------------------------------------------------- main
def run(symbols=None):
    legs = read_legs(symbols)
    n_baskets = sum(len(L["rows"][s]) for L in legs.values() for s in ("buy", "sell"))
    hold = hold_and_null(legs)
    hold_eq = hold_and_null(legs, equal_sizes=True)
    W = window_map(legs)
    dis = disagreement(W)
    fam = {}
    for key, tag in (("sick_tox", "tox"), ("sick_rate", "rate")):
        labels = [(r["symbol"], r[key]) for r in W if r[key]]
        f = families(labels)
        cov = sorted({x for _c, _r, lg in f for x in lg})
        ok, nn, det = loo(labels)
        fam[tag] = {"n_legs": len(labels), "fams": f, "n_fams": len(f),
                    "n_cov": len(cov), "loo_ok": ok, "loo_n": nn,
                    "loo_detail": det,
                    "p_null": family_null([s for s, _ in labels], len(f), len(cov))["p"]}
    nulls = family_null([r["symbol"] for r in W], 99, 99, draws=400)
    fam["loo_null"] = nulls["loo_pct"]
    # paired leave-one-out: only the legs BOTH labels answer on
    det_t = {sym: (p, truth) for sym, p, truth, _w in fam["tox"]["loo_detail"] if p}
    det_r = {sym: (p, truth) for sym, p, truth, _w in fam["rate"]["loo_detail"] if p}
    both = sorted(set(det_t) & set(det_r))
    fam["loo_both_legs"] = both
    fam["loo_both_n"] = len(both)
    fam["loo_both_tox"] = sum(1 for s in both if det_t[s][0] == det_t[s][1])
    fam["loo_both_rate"] = sum(1 for s in both if det_r[s][0] == det_r[s][1])
    years = year_tables(legs)
    nxt = next_step(legs)
    D = {"n_legs": len(legs), "n_baskets": n_baskets, "hold": hold,
         "hold_eq": hold_eq, "window": W, "disagree": dis, "fam": fam,
         "years": years, "next": nxt,
         "params": {"short_h": SHORT_H, "min_baskets": MIN_BASKETS,
                    "seed": SEED, "draws_null": DRAWS_NULL,
                    "draws_fam": DRAWS_FAM}}
    return D


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    D = run()
    txt = render(D)
    with open(OUT_TXT, "w", encoding="utf-8", newline=chr(10)) as fh:
        fh.write(txt)
    dump = {k: v for k, v in D.items() if k != "fam"}
    dump["fam"] = {k: (v if not isinstance(v, dict) else
                       {kk: vv for kk, vv in v.items() if kk != "loo_detail"})
                   for k, v in D["fam"].items()}
    with open(OUT_JSON, "w", encoding="utf-8", newline=chr(10)) as fh:
        json.dump(dump, fh, ensure_ascii=False, indent=1, default=str)
    if args.stdout:
        sys.stdout.write(txt)
    sys.stdout.write("написано: %s" % os.path.relpath(OUT_TXT, ROOT) + chr(10))
    return 0


if __name__ == "__main__":
    sys.exit(main())
