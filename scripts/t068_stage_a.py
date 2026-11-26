# -*- coding: utf-8 -*-
"""T-068, ступень A: ТЯГА БЕЗУБЫТКА НА КОЛЕНО - прямое измерение механизма.

ЗАЧЕМ. docs/FINDINGS.md сводит весь бот к одному предложению: единственное
действие с положительным матожиданием - ДОБАВИТЬ КОЛЕНО, потому что новое
колено подтягивает безубыток корзины к цене, и требуемый откат остаётся в
пределах длины лестницы. Это утверждение о МЕХАНИЗМЕ, и до сих пор оно ни разу
не было измерено как механизм - только по деньгам, то есть через хвост.

Здесь оно меряется в лоб и БЕЗ ДВИЖКА В ЦИКЛЕ: тяга есть чистая функция
геометрии. Шаг колена берётся у движка (tiers.grid_step_pips, все ярусы), лот -
у него же через scripts/ladder_shape.lot_curve (которая с T-114 вызывает
TickGridEngine, а не повторяет формулу). Своих копий прогрессии здесь нет ни
одной: две копии дальнобойности уже стоили этому проекту 34-370% ошибки (T-075).

ЧТО СЧИТАЕТСЯ. Для стороны BUY колено n открывается ниже первого на сумму шагов;
безубыток корзины - средневзвешенная цена входа по лотам:

    be(n) = sum(lot_i * price_i) / sum(lot_i)
    тяга(n) = be(n-1) - be(n)        насколько добавленное колено подтянуло
                                     безубыток В СТОРОНУ ЦЕНЫ, в пипсах
    отрыв(n) = be(n) - price(n)      сколько цене надо отыграть до безубытка

ГЛАВНАЯ ВЕЛИЧИНА - ОТНОШЕНИЕ тяги к шагу этого колена. Оно и говорит, успевает
ли безубыток за ценой: тяга/шаг близко к 1 значит "колено окупает собственный
неблагоприятный ход", близко к 0 - "лестница отстаёт и отрыв растёт".

ЧЕГО ЭТА СТУПЕНЬ НЕ ДЕЛАЕТ, и это половина её честности: она НЕ говорит, как
часто корзина доходит до колена n (это распределение глубин, ему нужны прогоны)
и сколько циклов выйдет. Две из четырёх наблюдаемых ступени A аналитические,
две требуют счёта; здесь сделаны первые две.

    python -X utf8 scripts/t068_stage_a.py --self-test
    python -X utf8 scripts/t068_stage_a.py --cards run_catalog/T022_PICK_VC0
    python -X utf8 scripts/t068_stage_a.py --sweep-mult 1.0,1.2,1.5,2.0,2.5
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import statistics as st
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def track(cfg: dict, symbol: str, side: str, n_levels: int,
          lots=None) -> dict:
    """Лоты, цены колен, безубыток, тяга и отрыв - всё в пипсах от колена 1.

    Цены СМЕЩЕНИЯМИ, а не абсолютом: тяга и отрыв инвариантны к уровню цены, а
    абсолют потребовал бы выдумать точку входа и внёс бы в результат число,
    которого в конфиге нет.
    """
    import ladder_shape as LS
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine import tiers

    s = SupervisorConfig(symbol=symbol, **cfg).static_engine_settings(side, None)
    # lots=None - форма лестницы берётся у движка. Явный список позволяет
    # судить ЧУЖУЮ форму (в том числе УБЫВАЮЩУЮ) той же арифметикой
    # безубытка: без него вопрос "а если первые колена крупнее" считался
    # бы руками, второй копией формулы рядом с этой.
    lots = (LS.lot_curve(cfg, symbol, side, n_levels) if lots is None
            else np.asarray(lots, dtype=float))
    if len(lots) != n_levels:
        raise ValueError("лотов %d, колен %d" % (len(lots), n_levels))
    # Колено 1 в нуле; колено n ниже него на сумму шагов колен 2..n (BUY).
    # Знак не важен - работаем в "пипсах против нас", одинаково для обеих сторон.
    steps = np.array([0.0] + [float(tiers.grid_step_pips(s, lvl))
                              for lvl in range(2, n_levels + 1)])
    price = np.cumsum(steps)                 # 0, step2, step2+step3, ...
    be = np.empty(n_levels)
    for n in range(1, n_levels + 1):
        w = lots[:n]
        be[n - 1] = float(np.dot(w, price[:n]) / w.sum()) if w.sum() > 0 else float("nan")
    pull = np.empty(n_levels)
    pull[0] = float("nan")                   # первому колену подтягивать нечего
    pull[1:] = be[1:] - be[:-1]              # безубыток уходит ВНИЗ, к цене
    gap = price - be                         # отрыв цены от безубытка, пипсы
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(steps > 0, pull / steps, np.nan)
    return {"lots": lots, "price": price, "be": be, "pull": pull,
            "gap": gap, "step": steps, "pull_over_step": ratio,
            "tp": float(tiers.tp_pips(s, n_levels))}


def summarise(t: dict) -> dict:
    r = t["pull_over_step"][1:]
    r = r[~np.isnan(r)]
    return {"n": len(t["lots"]),
            "pull_over_step_median": float(np.median(r)) if len(r) else float("nan"),
            "pull_over_step_last": float(r[-1]) if len(r) else float("nan"),
            "gap_last": float(t["gap"][-1]),
            "reach_pips": float(t["price"][-1]),
            "tp": t["tp"]}


def render_track(name: str, t: dict) -> str:
    out = [name, "  колено   лот   шаг  безубыток  тяга  тяга/шаг   отрыв"]
    for i in range(len(t["lots"])):
        out.append("  %6d %5.2f %5.0f %10.1f %5s %9s %7.1f" % (
            i + 1, t["lots"][i], t["step"][i], t["be"][i],
            "-" if np.isnan(t["pull"][i]) else "%.1f" % t["pull"][i],
            "-" if np.isnan(t["pull_over_step"][i]) else "%.2f" % t["pull_over_step"][i],
            t["gap"][i]))
    s = summarise(t)
    out.append("  медиана тяга/шаг %.2f, на последнем колене %.2f; отрыв в конце "
               "%.1f пипс при тейке %.0f" % (s["pull_over_step_median"],
                                             s["pull_over_step_last"],
                                             s["gap_last"], s["tp"]))
    return "\n".join(out)


def sweep_mult(values: list, symbol: str = "EURUSD", n_levels: int = 15,
               lots_base: float = 0.01, cap: float = 0.0,
               step: int = 20) -> list:
    rows = []
    for m in values:
        cfg = dict(multi_lots_factor_base_buy=float(m), lots_base_buy=lots_base,
                   max_open_orders_base_buy=n_levels, max_lot_base_buy=cap,
                   grid_step_base_pips_buy=step)
        t = track(cfg, symbol, "buy", n_levels)
        s = summarise(t)
        s["mult"] = float(m)
        s["lots_distinct"] = int(np.unique(np.round(t["lots"], 6)).size)
        rows.append(s)
    return rows


def render_sweep(rows: list, cap: float) -> str:
    out = ["ТЯГА БЕЗУБЫТКА ПРОТИВ МУЛЬТИПЛИКАТОРА",
           "=" * 70,
           "кап %s, лот 0.01, шаг 20 пипс, 15 колен." % ("выключен" if not cap else cap),
           "тяга/шаг: доля неблагоприятного хода колена, которую безубыток",
           "отыгрывает обратно. Ближе к 1 - лестница успевает за ценой.",
           "",
           "  мульт  лотов  тяга/шаг медиана  на 15-м колене   отрыв в конце"]
    for r in rows:
        out.append("  %5.2f  %5d  %15.2f  %14.2f  %14.1f" % (
            r["mult"], r["lots_distinct"], r["pull_over_step_median"],
            r["pull_over_step_last"], r["gap_last"]))
    return "\n".join(out)


def _flatten_steps(cfg: dict, side: str) -> dict:
    """The counterfactual twin: same base step / mult / cap / take, every
    tiered STEP add zeroed. The funnel form's mechanical action is then the
    paired difference track(form) - track(twin), nothing else changed."""
    twin = dict(cfg)
    for f in ("grid_add_pips_base_", "grid_level2_add_pips_base_",
              "grid_level3_add_pips_base_"):
        if f + side in twin:
            twin[f + side] = 0
    return twin


def _card_ipf(doc: dict):
    """net_liq / |own floor| - the v2 campaigns' own objective."""
    tr = (doc.get("test_runs") or [{}])[0]
    m = tr.get("metrics") or tr
    liq = m.get("net_profit_liquidation")
    hc = tr.get("hourly_curves") or {}
    worst = None
    for key in ("long", "short"):
        fm = [x for x in ((hc.get(key) or {}).get("floating_min") or [])
              if x is not None]
        if fm:
            worst = (worst or 0.0) + min(fm)
    if liq is None or not worst:
        return None
    return float(liq) / abs(worst)


def funnel_report(catalog: str, top: int, rank: str = "ipf") -> int:
    """Stage A over a catalog's top: tiered form vs flattened twin, per side.

    rank: "ipf" - the v2 campaigns' own objective (net_liq / own floor);
          "liq" - raw net_liq, band_edge_report's ordering. The two tops
          genuinely differ (measured 24.08: ipf-top median buy step 10,
          liq-top follows the FINDINGS portrait) - name which one you judge."""
    ranked = []
    for p in sorted(cardfile.card_paths(ROOT, catalog)):
        bn = os.path.basename(p)
        if bn.startswith("_") or bn == "manifest.json":
            continue
        try:
            doc = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        if not doc.get("config"):
            continue
        if rank == "ipf":
            score = _card_ipf(doc)
        else:
            tr = (doc.get("test_runs") or [{}])[0]
            m = tr.get("metrics") or tr
            score = m.get("net_profit_liquidation")
            score = float(score) if score is not None else None
        if score is not None:
            sym = doc.get("symbol") or bn.split("_")[0]
            ranked.append((score, doc.get("run_id") or bn, doc["config"], sym))
    if not ranked:
        print(f"ОТКАЗ: в {catalog} нет карточек с кривыми и деньгами")
        return 2
    ranked.sort(key=lambda r: r[0], reverse=True)
    rows = {"buy": [], "sell": []}
    print(f"ЯРУСНЫЕ ФОРМЫ ПРОТИВ РАСПЛЮЩЕННОГО БЛИЗНЕЦА: топ-{top} "
          f"{catalog} по {'income_per_floor' if rank == 'ipf' else 'net_liq'} "
          f"(карточек всего {len(ranked)})")
    for ipf, rid, cfg, sym in ranked[:top]:
        for side in ("buy", "sell"):
            cap = int(cfg.get("max_open_orders_base_" + side) or 0)
            if not cap:
                continue
            form = track(cfg, sym, side, cap)
            twin = track(_flatten_steps(cfg, side), sym, side, cap)
            rows[side].append({
                "rid": rid, "ipf": ipf,
                "step2": float(form["step"][1]),
                "step_last": float(form["step"][-1]),
                "reach": float(form["price"][-1]),
                "reach_twin": float(twin["price"][-1]),
                "ps_last": float(form["pull_over_step"][-1]),
                "ps_last_twin": float(twin["pull_over_step"][-1]),
                "gap_last": float(form["gap"][-1]),
                "gap_last_twin": float(twin["gap"][-1]),
                "lots_distinct": int(np.unique(np.round(form["lots"], 6)).size),
            })
    med = lambda xs: float(np.median(xs)) if xs else float("nan")  # noqa: E731
    for side in ("buy", "sell"):
        r = rows[side]
        if not r:
            continue
        print(f"\n  {side}: форм {len(r)}")
        print("    шаг(2) медиана %.1f, шаг(посл) %.1f (воронка x%.1f)" % (
            med([x["step2"] for x in r]), med([x["step_last"] for x in r]),
            med([x["step_last"] / x["step2"] for x in r if x["step2"]])))
        print("    reach формы/близнеца: %.0f / %.0f пипс (x%.2f медиана; "
              ">=3x у %d/%d)" % (
                  med([x["reach"] for x in r]),
                  med([x["reach_twin"] for x in r]),
                  med([x["reach"] / x["reach_twin"] for x in r
                       if x["reach_twin"]]),
                  sum(1 for x in r
                      if x["reach_twin"] and x["reach"] / x["reach_twin"] >= 3),
                  len(r)))
        print("    тяга/шаг посл: %.3f против близнеца %.3f (выше у %d/%d)" % (
            med([x["ps_last"] for x in r]),
            med([x["ps_last_twin"] for x in r]),
            sum(1 for x in r if x["ps_last"] > x["ps_last_twin"]), len(r)))
        print("    отрыв в конце: %.0f против близнеца %.0f пипс" % (
            med([x["gap_last"] for x in r]),
            med([x["gap_last_twin"] for x in r])))
        print("    различимых лотов: медиана %.0f" % (
            med([x["lots_distinct"] for x in r])))
    if rows["buy"] and rows["sell"]:
        pairs = {}
        for side in ("buy", "sell"):
            for x in rows[side]:
                pairs.setdefault(x["rid"], {})[side] = x["step2"]
        ratios = [v["sell"] / v["buy"] for v in pairs.values()
                  if "buy" in v and "sell" in v and v["buy"]]
        if ratios:
            print("\n  АСИММЕТРИЯ СТОРОН: sell-шаг(2)/buy-шаг(2) медиана "
                  "x%.1f (диапазон %.1f..%.1f)" % (
                      med(ratios), min(ratios), max(ratios)))
    return 0


def self_test() -> int:
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print("  " + ("OK  " if cond else "СБОЙ") + " " + name
              + ("  - " + detail if detail else ""))

    base = dict(lots_base_buy=0.01, max_open_orders_base_buy=15,
                max_lot_base_buy=0.0, grid_step_base_pips_buy=20)

    # ФАКТ 1: у ПЛОСКОЙ лестницы безубыток есть среднее арифметическое входов,
    # значит тяга при добавлении колена n равна ровно шаг/n и УБЫВАЕТ как 1/n.
    # Это не вкус, это арифметика, и прибор обязан её воспроизвести - иначе он
    # меряет что-то другое.
    flat = track(dict(base, multi_lots_factor_base_buy=1.0), "EURUSD", "buy", 15)
    check("плоская лестница: лот один на все колена",
          np.unique(np.round(flat["lots"], 6)).size == 1)
    # ТОЧНОЕ ТОЖДЕСТВО, а не догадка. При равных лотах безубыток есть среднее
    # арифметическое входов, поэтому тяга колена n равна
    #     (цена(n) - среднее цен предыдущих) / n
    # при ЛЮБОЙ форме шага. Первая редакция этой проверки утверждала "шаг/n" и
    # ПОКРАСНЕЛА - прибор был прав, неверна была моя формула: при постоянном
    # шаге тождество сворачивается в шаг/2, а не шаг/n, и прибор печатал ровно
    # 10.00 при шаге 20. Записано, потому что это тот самый случай, когда
    # "названное отдали за измеренное" - и поймала его самопроверка.
    pr = flat["price"]
    pred = np.array([(pr[n - 1] - pr[:n - 1].mean()) / n for n in range(2, 16)])
    check("тяга плоской лестницы равна (цена(n) - среднее прежних)/n",
          np.allclose(flat["pull"][1:], pred, atol=1e-9),
          "первые три: %.2f %.2f %.2f против %.2f %.2f %.2f"
          % (flat["pull"][1], flat["pull"][2], flat["pull"][3],
             pred[0], pred[1], pred[2]))
    check("при ПОСТОЯННОМ шаге это ровно половина шага",
          abs(flat["pull"][1] - flat["step"][1] / 2.0) < 1e-9,
          "%.2f против %.2f" % (flat["pull"][1], flat["step"][1] / 2.0))
    check("и потому тяга/шаг убывает",
          flat["pull_over_step"][1] > flat["pull_over_step"][-1])

    # ФАКТ 2: растущая лестница тянет СИЛЬНЕЕ плоской на том же колене -
    # в этом и состоит утверждение FINDINGS про единственное действие с
    # положительным матожиданием.
    grow = track(dict(base, multi_lots_factor_base_buy=2.0), "EURUSD", "buy", 15)
    check("растущая лестница тянет сильнее плоской на последнем колене",
          grow["pull_over_step"][-1] > flat["pull_over_step"][-1],
          "%.3f против %.3f" % (grow["pull_over_step"][-1],
                                flat["pull_over_step"][-1]))
    # ФАКТ 3: КАП ГАСИТ ЭТО ПРЕИМУЩЕСТВО. После того как лот упёрся, веса снова
    # равны, и тяга возвращается к плоскому режиму. Ради этого ступень и нужна:
    # ось, у которой преимущество съедается капом, действует не там, где ждали.
    capped = track(dict(base, multi_lots_factor_base_buy=2.0,
                        max_lot_base_buy=2.0), "EURUSD", "buy", 15)
    check("кап срезает преимущество растущей лестницы",
          capped["pull_over_step"][-1] < grow["pull_over_step"][-1],
          "%.3f против %.3f" % (capped["pull_over_step"][-1],
                                grow["pull_over_step"][-1]))
    check("отрыв у плоской лестницы больше, чем у растущей",
          flat["gap"][-1] > grow["gap"][-1],
          "%.1f против %.1f" % (flat["gap"][-1], grow["gap"][-1]))

    # ФАКТ 4 (ярусные формы, директива 24.08): расплющенный близнец обязан
    # быть ровно плоским по шагу, а воронка - длиннее близнеца в точности
    # на сумму ярусных добавок; у формы без добавок близнец совпадает с ней.
    funnel_cfg = dict(base, multi_lots_factor_base_buy=1.5,
                      grid_add_pips_base_buy=3,
                      grid_level2_start_base_buy=7,
                      grid_level2_add_pips_base_buy=5)
    f_t = track(funnel_cfg, "EURUSD", "buy", 15)
    tw = track(_flatten_steps(funnel_cfg, "buy"), "EURUSD", "buy", 15)
    check("близнец воронки плоский по шагу",
          np.unique(tw["step"][1:]).size == 1,
          "шаги близнеца: %s" % np.unique(tw["step"][1:]))
    check("воронка длиннее близнеца",
          f_t["price"][-1] > tw["price"][-1],
          "%.0f против %.0f" % (f_t["price"][-1], tw["price"][-1]))
    check("форма без добавок совпадает с близнецом",
          np.allclose(track(dict(base), "EURUSD", "buy", 15)["price"],
                      track(_flatten_steps(dict(base), "buy"),
                            "EURUSD", "buy", 15)["price"]))

    print("\n" + ("САМОПРОВЕРКА ПРОЙДЕНА" if ok else "САМОПРОВЕРКА ПРОВАЛЕНА"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cards", default=None)
    ap.add_argument("--limit", type=int, default=4)
    ap.add_argument("--sweep-mult", default=None,
                    help="через запятую, например 1.0,1.2,1.5,2.0,2.5")
    ap.add_argument("--cap", type=float, default=0.0)
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--funnel-catalog", default=None,
                    help="ярусные формы топа каталога против расплющенных "
                         "близнецов (директива 24.08)")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--rank", choices=("ipf", "liq"), default="ipf")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.funnel_catalog:
        return funnel_report(a.funnel_catalog, a.top, a.rank)
    if a.sweep_mult:
        vals = [float(x) for x in a.sweep_mult.split(",") if x.strip()]
        print(render_sweep(sweep_mult(vals, a.symbol, cap=a.cap), a.cap))
        return 0
    if not a.cards:
        ap.error("нужен --cards, --sweep-mult или --self-test")
    shown = 0
    for p in sorted((cardfile.card_paths(ROOT, a.cards) + cardfile.card_paths(os.path.join(ROOT, a.cards, "*")))):
        bn = os.path.basename(p)
        if bn.startswith("_") or bn == "manifest.json":
            continue
        doc = cardfile.read_json(p)
        cfg, sym = doc.get("config") or {}, doc.get("symbol")
        if not cfg or not sym:
            continue
        for side in ("buy", "sell"):
            n = cfg.get("max_open_orders_base_" + side)
            if not n:
                continue
            t = track(cfg, sym, side, int(n))
            print(render_track("%s %s %s" % (doc.get("run_id"), sym, side), t))
            print()
        shown += 1
        if shown >= a.limit:
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())
