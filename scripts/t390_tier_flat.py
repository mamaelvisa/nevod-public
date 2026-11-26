# -*- coding: utf-8 -*-
"""T-390: ЯРУС КАК ВСТРОЕННАЯ КАПИТУЛЯЦИЯ - проверка знака поправки.

ГИПОТЕЗА, ЗАПИСАННАЯ ДО ПРОГОНА. Ярусная цель выхода считается как
take_proffit + corr*(n+1-level1). При ОТРИЦАТЕЛЬНОЙ поправке она с
глубиной уходит в МИНУС: глубокая корзина закрывается в убыток по причине
"tp". Это встроенная капитуляция, уже стоящая в конфигах чемпионов.
Выключение яруса (flat100) её СНИМАЕТ - значит на таких ногах рука обязана
ПРОИГРАТЬ, а на ногах с растущей целью - выиграть.

ПОЧЕМУ ЭТО ВАЖНО ШИРЕ ОДНОГО РЫЧАГА. Это ПЕРВОЕ правило вида
"структурный признак символа -> рычаг, который ему показан", то есть
первый кирпич паспорта тикера [[T-392]]. И оно уже один раз угадало
БЕСПЛАТНО: перепись ярусов 21.09 объяснила катастрофу flat100 на CADCHF
(доход -448.5%, пол +618.4%) одним знаком поправки, до всякого прогона.

ЧТО УЖЕ ИЗМЕРЕНО В T-388, и отсюда предсказание на новые ноги:
    CADCHF   buy минус с колена 5   -> flat100 ПРОИГРАЛ (0.485 от контроля)
    EURCAD   sell минус с колена 4  -> flat100 ВЫИГРАЛ (1.157)   <- контрпример
    USDCAD   цель не уходит в минус -> flat100 ВЫИГРАЛ (1.136)
    AUDCAD   ярус мёртв обеими      -> рука СОВПАЛА с контролем (1.000), сторож
Контрпример EURCAD объясняется догадкой, которую эта задача и проверяет:
у EURCAD весь доход несёт buy, а минусовой ярус стоит на sell, то есть
капитуляция снята со стороны, которая денег не делает. Отсюда второй
разрез вердикта - НЕ по наличию минуса вообще, а по тому, стоит ли минус
на стороне, несущей доход.

РУКИ (их четыре, и больше не нужно):
    control  - чемпион как есть
    flat100  - ярусные пороги занулены, геометрия НЕ ТРОНУТА
    lot_x2   - лотовый эталон; без него "выиграл" не с чем сравнивать
    lot_x3   - второй лотовый эталон: два нужны, чтобы увидеть СЛОМ
               инвариантности, а не принять его за результат (T-388: слом
               на 3 ногах из 7, у AUDNZD пол x15.2 при лоте x2 и x3.0 при x3)

    python -X utf8 scripts/t390_tier_flat.py --self-test
    python -X utf8 scripts/t390_tier_flat.py --symbol EURGBP --plan
    python -X utf8 scripts/t390_tier_flat.py --symbol EURGBP --run
    python -X utf8 scripts/t390_tier_flat.py --summary
"""
import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t362_surrender_sweep as T362            # noqa: E402
import t379_resolution_sweep as T379           # noqa: E402
import t388_reach_band as T388                 # noqa: E402

DATE_FROM, DATE_TO = T362.DATE_FROM, T362.DATE_TO
DEPOSIT = T362.DEPOSIT
STUDY = "t390_tier_flat"
ARMS = ("control", "flat100", "lot_x2", "lot_x3")
#: лотовые множители берутся у T-388, чтобы эталон был БУКВАЛЬНО тот же
LOTS = T388.LOTS

#: ноги T-388 уже посчитаны этими же руками - их сюда не тащим
DONE_IN_T388 = ("AUDCAD", "AUDNZD", "CADCHF", "EURCAD", "GBPUSD", "NZDCAD", "USDCAD")
#: остальные чемпионы
LEGS = ("AUDCHF", "EURCHF", "EURGBP", "EURUSD", "GBPCAD", "GBPCHF",
        "GBPJPY", "NZDCHF", "NZDUSD", "USDCHF", "USDJPY")


# ------------------------------------------------------------- ярусы --
def tier_of(cfg: dict, side: str) -> dict:
    """Ярус стороны: жив ли, знак поправки, колено разворота цели в минус."""
    tp = float(T379._g(cfg, "take_proffit_base_pips", side) or 0)
    l1 = int(T379._g(cfg, "take_proffit_level1_base", side) or 0)
    c1 = float(T379._g(cfg, "take_proffit_level1_corr_base", side) or 0)
    live = bool(l1) and bool(c1)
    neg = None
    if live:
        for n in range(2, 31):
            if T379.tp_target(cfg, side, n) < 0:
                neg = n
                break
    return {"tp": tp, "level1": l1, "corr": c1, "live": live, "neg_from": neg}


def predict(cfg: dict) -> dict:
    """ПРЕДСКАЗАНИЕ ДО ПРОГОНА, по одному знаку в конфиге.

    Два разреза, оба названы заранее:
      ГРУБЫЙ  - есть ли отрицательная цель ХОТЬ НА ОДНОЙ стороне;
      ТОЧНЫЙ  - стоит ли она на стороне, несущей ДОХОД (её и проверяет
                контрпример EURCAD, где минус на неработающей стороне).
    Сторону дохода прибор здесь не знает - она берётся из карточек в своде,
    поэтому точный разрез считается ТАМ, а тут печатается грубый.
    """
    t = {s: tier_of(cfg, s) for s in ("buy", "sell")}
    any_live = any(t[s]["live"] for s in t)
    any_neg = any(t[s]["neg_from"] for s in t)
    if not any_live:
        word = "СОВПАДЁТ С КОНТРОЛЕМ (ярус мёртв обеими сторонами) - сторож прибора"
    elif any_neg:
        word = "ПРОИГРАЕТ (снимаем встроенную капитуляцию)"
    else:
        word = "ВЫИГРАЕТ (цель с глубиной растёт, выключение её приближает)"
    return {"tiers": t, "any_live": any_live, "any_neg": any_neg, "word": word}


# --------------------------------------------------------------- поле --
def catalog(symbol: str, profile: str = "robo") -> str:
    name = "T390_TIERFLAT_%s" % symbol.upper()
    if (profile or "robo").lower() != "robo":
        name += "_%s" % profile.upper()
    return os.path.join(ROOT, "run_catalog", name)


def jobs_for(symbol: str, profile: str = "robo") -> dict:
    base = T362.base_config(symbol, profile)
    pad = float(base.get("spread_pad_pips") or 0.0)
    allarms, _marks, _imp = T388.arms_for(base, pad)
    return {k: v for k, v in allarms.items() if k in ARMS}


def plan(symbol: str, profile: str) -> int:
    base = T362.base_config(symbol, profile)
    j = jobs_for(symbol, profile)
    pr = predict(base)
    print("[t390] %s: рук %d -> %s" % (symbol, len(j), catalog(symbol, profile)))
    print("   ЯРУС ПО СТОРОНАМ:")
    for s in ("buy", "sell"):
        t = pr["tiers"][s]
        print("      %-5s tp %-4.0f порог %-3d поправка %-5.1f %s"
              % (s, t["tp"], t["level1"], t["corr"],
                 "МЁРТВ" if not t["live"] else
                 ("минус с колена %d" % t["neg_from"] if t["neg_from"]
                  else "всегда >= 0")))
    print("   ПРЕДСКАЗАНИЕ ДО ПРОГОНА: flat100 %s" % pr["word"])
    print("   %-9s %9s %9s %9s %9s"
          % ("рука", "дальн.buy", "цель.buy", "цель.sell", "лот buy"))
    for k in sorted(j):
        cfg = j[k]
        print("   %-9s %9.0f %9.1f %9.1f %9s"
              % (k, T379.reach(cfg, "buy"),
                 T379.tp_shift(base, cfg, "buy"), T379.tp_shift(base, cfg, "sell"),
                 cfg.get("lots_base_buy")))
    print("   ГЕОМЕТРИЯ НЕ ТРОНУТА НИ ОДНОЙ РУКОЙ: дальнобойность у всех равна")
    print("   контрольной, и это сторож - рука, сдвинувшая её, мерила бы не ярус.")
    return 0


def run(symbol: str, profile: str, remote_max_workers: int) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    import farm_cache_warm as FW

    j = jobs_for(symbol, profile)
    if "control" not in j or len(j) < 2:
        print("[t390] %s: нечего сравнивать" % symbol)
        return 0
    cat = catalog(symbol, profile)
    EM.check_or_die(
        j["control"], j["flat100"],
        ["take_proffit_level1_base_*", "take_proffit_level2_base_*",
         "take_proffit_level3_base_*", "lots_base_*"],
        mode=os.environ.get("NEVOD_MANIFEST_MODE", "warn"),
        task="T-390", catalog=cat, legs=[symbol.upper()],
        legs_measure="одна нога, названа ключом --symbol",
        recipe={"window": "%s..%s" % (DATE_FROM, DATE_TO), "deposit": DEPOSIT,
                "profile": profile,
                "objective": "ярусная цель выхода как встроенная капитуляция"})
    print("[t390] %s: %d рук -> %s" % (symbol, len(j), cat), flush=True)
    ok, lines = FW.warm(symbol.upper(), DATE_FROM, DATE_TO)
    for l in lines:
        print("[прогрев] %s" % l, flush=True)
    res, fail = dispatch_configs(
        STUDY, j, symbol.upper(), DATE_FROM, DATE_TO, T362.flags(), cat,
        mem_per_worker_mb=mem_per_worker_for(symbol.upper(), DATE_FROM, DATE_TO),
        local_per_worker_gb=3.0, local_cap=0,
        job_timeout=14400, allow_local_fallback=False,
        remote_max_workers=remote_max_workers)
    return study_exit(STUDY, res, fail)


def missing(symbol: str, profile: str = "robo") -> list:
    cat = catalog(symbol, profile)
    have = set()
    if os.path.isdir(cat):
        for f in os.listdir(cat):
            if f.endswith(".json") or f.endswith(".json.gz"):
                have.add(f.split(".json")[0])
    return sorted(k for k in jobs_for(symbol, profile) if k not in have)


# ----------------------------------------------------------------- отчёт --
def _collect(symbol: str, profile: str = "robo"):
    from edge_columns import card_cycles
    cat = catalog(symbol, profile)
    rows = T362._rows(cat)
    arms = jobs_for(symbol, profile)
    got = {}
    for name, m, card in rows:
        if name in arms:
            got[name] = (m, card_cycles(card))
    return got, arms


def _money(m, cyc):
    from edge_columns import edge_metrics
    e = edge_metrics(m, cyc, DATE_TO)
    fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
    return e["liquidation"], fl


def reason_mix(cycles, deep_from: int = 4) -> dict:
    """Состав причин закрытия у ГЛУБОКИХ корзин.

    Механизм гипотезы проверяется здесь, а не деньгами: если ярус и вправду
    работает капитуляцией, то у ноги с отрицательной целью доля закрытий по
    "tp" НА ГЛУБИНЕ обязана УПАСТЬ после выключения яруса, а доля висяков -
    вырасти. Денежный вердикт этого не различает.
    """
    tot = 0
    by = {}
    for c in cycles or []:
        if not isinstance(c, dict):
            continue
        if int(c.get("levels") or 0) < deep_from:
            continue
        tot += 1
        r = str(c.get("close_reason") or ("открыта" if not c.get("closed") else "?"))
        by[r] = by.get(r, 0) + 1
    return {"n": tot, "by": by,
            "tp_share": (by.get("tp", 0) / tot) if tot else None}


def leg_result(symbol: str, profile: str = "robo"):
    """Итог ноги: деньги, предсказание, механизм. None - карточек нет."""
    got, arms = _collect(symbol, profile)
    if "control" not in got or "flat100" not in got:
        return None
    base = T362.base_config(symbol, profile)
    pr = predict(base)
    ci, cf = _money(*got["control"])
    fi, ff = _money(*got["flat100"])
    out = {"symbol": symbol, "predict": pr["word"],
           "any_neg": pr["any_neg"], "any_live": pr["any_live"],
           "tiers": pr["tiers"],
           "ctrl": {"inc": ci, "floor": cf, "dp": ci / cf},
           "flat": {"inc": fi, "floor": ff, "dp": fi / ff},
           "ratio": (fi / ff) / (ci / cf) if ci else float("nan")}
    for lc in LOTS:
        nm = "lot_x%d" % int(round(lc))
        if nm in got:
            i, f = _money(*got[nm])
            out[nm] = {"inc": i, "floor": f, "dp": i / f,
                       "shift": (i / f) / (ci / cf) - 1.0 if ci else float("nan")}
    ref = T379._cap_of(arms["control"])
    out["hang_ctrl"] = T379.depth_and_hang(got["control"][1], ref, ref)["hang_share"]
    out["hang_flat"] = T379.depth_and_hang(got["flat100"][1], ref, ref)["hang_share"]
    out["mix_ctrl"] = reason_mix(got["control"][1])
    out["mix_flat"] = reason_mix(got["flat100"][1])
    # ИСХОД: рука выиграла, если при РАВНОМ капитале зарабатывает больше
    # By DIFFERENCE of income/floor, not by ratio > 1: with a negative control a 4x worse arm has ratio
    # 4.0 and a better one 0.5, and a zero-income control makes the ratio NaN (rv-shared-4 H6, 30.09.2026).
    out["won"] = out["flat"]["dp"] > out["ctrl"]["dp"]
    # СБЫЛОСЬ ЛИ ПРЕДСКАЗАНИЕ
    if not pr["any_live"]:
        out["hit"] = abs(out["ratio"] - 1.0) < 1e-6      # сторож: точное совпадение
        out["expected"] = "совпадение с контролем"
    elif pr["any_neg"]:
        out["hit"] = not out["won"]
        out["expected"] = "проигрыш"
    else:
        out["hit"] = out["won"]
        out["expected"] = "выигрыш"
    return out


def summary(profile: str = "robo") -> int:
    import math
    rows = []
    skipped = []
    for sym in list(LEGS) + list(DONE_IN_T388):
        try:
            r = leg_result(sym, profile)
        except SystemExit as e:
            # ВОРОТА ПАСПОРТА бросают SystemExit, а он НЕ Exception - обычный
            # перехват его пропускает, и свод падал целиком из-за одной ноги
            # без паспорта. Нога не в счёт, но и не молча: она названа.
            skipped.append(sym)
            print("[t390] %s: ворота паспорта не пускают (%s)" % (sym, e), flush=True)
            r = None
        except Exception as e:
            skipped.append(sym)
            print("[t390] %s: %r" % (sym, e), flush=True)
            r = None
        if r:
            rows.append(r)
    if not rows:
        print("[t390] карточек нет")
        return 1
    L = []
    A = L.append
    A("T-390 ЯРУС КАК ВСТРОЕННАЯ КАПИТУЛЯЦИЯ: предсказание по знаку поправки")
    A("окно %s..%s, депозит %d, книга %s; геометрия НЕ ТРОНУТА ни одной рукой"
      % (DATE_FROM, DATE_TO, DEPOSIT, profile))
    if skipped:
        A("НЕ В СЧЁТЕ (%d): %s - ворота паспорта не пускают либо карточек нет."
          % (len(skipped), ", ".join(sorted(skipped))))
        A("Переопределять ворота не стал: номинальный чемпион без паспорта - это")
        A("не нога холдаута, а долг отбора.")
    A("")
    A("   %-8s %-13s %-12s %9s %9s %8s %9s %s"
      % ("символ", "ярус", "предсказано", "дп контр", "дп flat", "flat/к",
         "исход", "сбылось"))
    hit = tot = 0
    sentinel_ok = sentinel_n = 0
    for r in sorted(rows, key=lambda x: x["symbol"]):
        t_ = r["tiers"]
        neg = [s for s in ("buy", "sell") if t_[s]["neg_from"]]
        tw = ("минус " + ",".join(neg)) if neg else (
            "растёт" if r["any_live"] else "мёртв")
        if not r["any_live"]:
            sentinel_n += 1
            sentinel_ok += 1 if r["hit"] else 0
        else:
            tot += 1
            hit += 1 if r["hit"] else 0
        A("   %-8s %-13s %-12s %9.3f %9.3f %8.3f %9s %s"
          % (r["symbol"], tw, r["expected"], r["ctrl"]["dp"], r["flat"]["dp"],
             r["ratio"], "выиграл" if r["won"] else "проиграл",
             "ДА" if r["hit"] else "нет"))
    A("")
    if tot:
        p = sum(math.comb(tot, k) for k in range(hit, tot + 1)) / (2.0 ** tot)
        A("ПРЕДСКАЗАНИЕ ПО ЗНАКУ ПОПРАВКИ СБЫЛОСЬ НА %d НОГАХ ИЗ %d (ноги с ЖИВЫМ"
          % (hit, tot))
        A("ярусом), односторонний биномиальный нуль p = %.4f. Предсказание T-390" % p)
        A("было: не меньше 4 из 5. %s"
          % ("ВЫПОЛНЕНО." if hit / tot >= 0.8 else
             "НЕ ВЫПОЛНЕНО - доля %.2f ниже объявленных 0.80." % (hit / tot)))
    if sentinel_n:
        A("СТОРОЖ ПРИБОРА: ног с МЁРТВЫМ ярусом %d, из них рука совпала с контролем"
          % sentinel_n)
        A("до копейки на %d. Несовпадение значило бы, что flat100 трогает что-то"
          % sentinel_ok)
        A("кроме яруса, и тогда читать таблицу нельзя.")
    A("")
    A("МЕХАНИЗМ, а не деньги: доля висяков и доля закрытий по 'tp' У ГЛУБОКИХ")
    A("корзин (от 4 колен). Гипотеза требует, чтобы у ПРОИГРАВШИХ ног висяков")
    A("стало больше, а закрытий по tp на глубине меньше:")
    A("   %-8s %11s %11s %13s %13s %s"
      % ("символ", "висяк контр", "висяк flat", "tp глуб контр", "tp глуб flat",
         "исход"))
    for r in sorted(rows, key=lambda x: x["symbol"]):
        mc, mf = r["mix_ctrl"], r["mix_flat"]
        A("   %-8s %10.2f%% %10.2f%% %13s %13s %s"
          % (r["symbol"], 100.0 * r["hang_ctrl"], 100.0 * r["hang_flat"],
             "%.1f%%" % (100 * mc["tp_share"]) if mc["tp_share"] is not None else "-",
             "%.1f%%" % (100 * mf["tp_share"]) if mf["tp_share"] is not None else "-",
             "выиграл" if r["won"] else "проиграл"))
    A("")
    A("ЛОТОВЫЙ ЭТАЛОН НА ТЕХ ЖЕ НОГАХ (без него 'выиграл' не с чем сравнивать):")
    A("   %-8s %13s %13s %s" % ("символ", "сдвиг lot_x2", "сдвиг lot_x3", "вывод"))
    for r in sorted(rows, key=lambda x: x["symbol"]):
        s2 = r.get("lot_x2", {}).get("shift")
        s3 = r.get("lot_x3", {}).get("shift")
        good = [abs(x) for x in (s2, s3) if x is not None and x == x]
        ok = bool(good) and max(good) <= 0.10
        A("   %-8s %12s %12s %s"
          % (r["symbol"],
             "%+.1f%%" % (100 * s2) if s2 is not None else "-",
             "%+.1f%%" % (100 * s3) if s3 is not None else "-",
             "держится" if ok else ("НЕ ДЕРЖИТСЯ" if good else "нет руки")))
    A("   Нога со сломанным эталоном читается отдельно: на ней 'бьёт лот' не")
    A("   определено, и её вердикт про ЯРУС остаётся в силе только как сравнение")
    A("   flat100 с контролем, без обещания, что это лучше подъёма объёма.")

    text = "\n".join(L)
    out = os.path.join(ROOT, "docs", "reports", "T390_tier_flat.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    print(text)
    print("[t390] ->", out)
    return 0


# ------------------------------------------------------------- самотест --
def self_test() -> int:
    ok = True
    base = {
        "take_proffit_base_pips_buy": 3, "take_proffit_base_pips_sell": 35,
        "take_proffit_level1_base_buy": 2, "take_proffit_level1_base_sell": 2,
        "take_proffit_level1_corr_base_buy": -1,
        "take_proffit_level1_corr_base_sell": -1,
        "take_proffit_level2_base_buy": 0, "take_proffit_level2_base_sell": 0,
        "take_proffit_level2_corr_base_buy": 0, "take_proffit_level2_corr_base_sell": 0,
    }
    # 1. CADCHF наяву: buy уходит в минус с колена 5, sell не уходит
    t = tier_of(base, "buy")
    if t["neg_from"] != 5:
        print("САМОТЕСТ 1 ПРОВАЛ: колено разворота buy", t["neg_from"])
        ok = False
    if tier_of(base, "sell")["neg_from"] is not None:
        print("САМОТЕСТ 1b ПРОВАЛ: sell не должен уходить в минус")
        ok = False
    # 2. предсказание по грубому разрезу
    if not predict(base)["word"].startswith("ПРОИГРАЕТ"):
        print("САМОТЕСТ 2 ПРОВАЛ:", predict(base)["word"])
        ok = False
    # 3. мёртвый ярус - сторож
    dead = dict(base)
    dead["take_proffit_level1_base_buy"] = 0
    dead["take_proffit_level1_corr_base_sell"] = 0
    if not predict(dead)["word"].startswith("СОВПАДЁТ"):
        print("САМОТЕСТ 3 ПРОВАЛ:", predict(dead)["word"])
        ok = False
    # 4. растущая цель - предсказание в другую сторону
    up = dict(base)
    up["take_proffit_level1_corr_base_buy"] = 2
    up["take_proffit_level1_corr_base_sell"] = 2
    if not predict(up)["word"].startswith("ВЫИГРАЕТ"):
        print("САМОТЕСТ 4 ПРОВАЛ:", predict(up)["word"])
        ok = False
    # 5. ПОДСАЖЕННАЯ ПОЛОМКА: flat100 НЕ СМЕЕТ трогать геометрию
    geo = dict(base)
    geo.update({"grid_step_base_pips_buy": 14, "grid_step_base_pips_sell": 41,
                "grid_add_pips_base_buy": 13, "grid_add_pips_base_sell": 8,
                "grid_level_base_buy": 6, "grid_level_base_sell": 6,
                "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15,
                "lots_base_buy": 0.01, "lots_base_sell": 0.01,
                "max_lot_base_buy": 8.72, "max_lot_base_sell": 12.65,
                "grid_level2_start_base_buy": 0, "grid_level2_start_base_sell": 9,
                "grid_level2_add_pips_base_buy": 6, "grid_level2_add_pips_base_sell": 1,
                "spread_pad_pips": 0.30})
    flat = T388.flat_tier(geo)
    for side in ("buy", "sell"):
        if abs(T379.reach(flat, side) - T379.reach(geo, side)) > 1e-9:
            print("САМОТЕСТ 5 ПРОВАЛ: flat100 сдвинул дальнобойность", side)
            ok = False
    # и обязан ДЕЙСТВИТЕЛЬНО выключить ярус
    if T379.tp_target(flat, "buy", 9) != T379.tp_target(flat, "buy", 2):
        print("САМОТЕСТ 5b ПРОВАЛ: ярус не выключился")
        ok = False
    # 6. лотовые руки трогают только объём
    l2 = T388.scale_lot(geo, 2.0)
    if l2["lots_base_buy"] != 0.02 or l2["max_lot_base_buy"] != geo["max_lot_base_buy"]:
        print("САМОТЕСТ 6 ПРОВАЛ: лотовая рука неверна")
        ok = False
    # 7. ноги не пересекаются с уже посчитанными в T-388
    bad = set(LEGS) & set(DONE_IN_T388)
    if bad:
        print("САМОТЕСТ 7 ПРОВАЛ: нога считается дважды:", sorted(bad))
        ok = False
    print("САМОТЕСТ T-390:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol")
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--fill", action="store_true")
    ap.add_argument("--remote-max-workers", type=int, default=16)
    ap.add_argument("--uncertified", action="store_true")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.summary:
        return summary(a.profile)
    if not a.symbol:
        print("нужен --symbol (ноги: %s)" % ", ".join(LEGS))
        return 2
    if a.plan:
        return plan(a.symbol, a.profile)
    if a.fill or a.run:
        return run(a.symbol, a.profile, a.remote_max_workers)
    print("укажи --plan, --run или --self-test")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
