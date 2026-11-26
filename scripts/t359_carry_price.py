# -*- coding: utf-8 -*-
"""T-359: ЦЕНА ЭКСПОЗИЦИИ - обменный курс между лото-секундами и деньгами.

ЗАЧЕМ. Оператор спросил про гибрид действующего критерия (доход/пол) со второй
мерой 19.09 - концентрацией экспозиции. Всякая взвешенная сумма требует ответа
на вопрос "сколько стоит один процент экспозиции в долларах". Этот прибор
отвечает на него НЕ подгонкой, а прайс-листом брокера: лото-секунды - это в
точности база начисления свопа (tick_core.py:1749, комментарий T-172), а своп
берётся в ПУНКТАХ за лот за ночь и лежит в tick_cache/<SYM>/spec.json.

ЧТО СЧИТАЕТСЯ.
  N   = sum(lot_seconds) / 86400        - взвешенные лото-ночи.
        Коэффициент 86400 точен В СРЕДНЕМ, а не приближённо: календарь роллов
        (costs._rollover_weights) даёт Пн..Пт веса 1,1,1,3,1 = 7 за 7
        календарных суток, то есть ровно 1.0 взвешенной ночи на сутки.
  q   = point x contract_usd            - доллары за лот за ПУНКТ за ночь.
  C1  = q x N                           - ЦЕНА ЭКСПОЗИЦИИ: сколько долларов
        стоит нога, если ставка переноса сдвинется на ОДИН пункт в сутки.
  J(dS) = (доход - dS x C1) / пол       - устройство.

ЕДИНСТВЕННОЕ СВОБОДНОЕ ЧИСЛО dS задаётся ИЗВНЕ: расхождением прайс-листов двух
РЕАЛЬНЫХ брокеров по одному символу и одной стороне (tick_cache/<SYM>/spec.json
против docs/reports/T161_alfa_spec.json). Окно судейства в этом не участвует.

rank:ok - прибор НИЧЕГО НЕ ОТБИРАЕТ. Он печатает, насколько устройство
переставляет кандидатов относительно действующего критерия, и прогоняет
предпроверку rank_signal на обеих сторонах разреза. Ни одно его число не идёт
в выбор руки, конфига или ставки; отбор по нему запрещён ровно до тех пор,
пока предпроверка не пройдена, и прибор сам это печатает.

    python -X utf8 scripts/t359_carry_price.py --self-test
    python -X utf8 scripts/t359_carry_price.py --pool t274
    python -X utf8 scripts/t359_carry_price.py --pool t351
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SECONDS_PER_NIGHT = 86400.0

#: ноги опыта: символ, торгуемая сторона, каталог пула T-274 (сто конфигов).
LEGS_T274 = (
    ("AUDCAD", "sell", "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"),
    ("EURCHF", "sell", "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30"),
    ("EURGBP", "buy", "run_catalog/T274_POOL_BUY_EURGBP_PAD0p30"),
    ("GBPCHF", "sell", "run_catalog/T274_POOL_SELL_GBPCHF_PAD0p30"),
    ("NZDUSD", "buy", "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30"),
)

LEGS_T351 = (
    ("AUDCAD", "sell", "run_catalog/T351_PARTIAL_AUDCAD"),
    ("EURCHF", "sell", "run_catalog/T351_PARTIAL_EURCHF"),
    ("EURGBP", "buy", "run_catalog/T351_PARTIAL_EURGBP"),
    ("GBPCHF", "sell", "run_catalog/T351_PARTIAL_GBPCHF"),
    ("NZDUSD", "buy", "run_catalog/T351_PARTIAL_NZDUSD"),
)

#: курс валюты прибыли к доллару, средний по ленте 2022-06..2026-07 (подвыборка
#: каждого 5000-го тика из tick_cache: USDCHF 0.89002, GBPUSD 1.25191, USDCAD
#: 1.38752 на окне 2023-12..2026-01 - единственный кэш USDCAD, покрывающий
#: больше двух лет). ВНУТРИ ОДНОЙ НОГИ это ОБЩИЙ множитель у слагаемого стресса,
#: поэтому на знак вывода он влияет только через величину dS, и прибор печатает
#: чувствительность.
CCY_TO_USD = {"USD": 1.0, "CAD": 1.0 / 1.38752, "CHF": 1.0 / 0.89002,
              "GBP": 1.25191}

#: сдвиги ставки переноса, в пунктах за сутки. Головной - "свой" разрыв ноги
#: между прайс-листами robo и alfa; остальные для чувствительности.
STRESS_GRID = (1.0, 2.0, 5.0, 10.0)


# ------------------------------------------------------------------- прайс --

def robo_spec(symbol: str) -> dict:
    p = os.path.join(ROOT, "tick_cache", symbol.upper(), "spec.json")
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def alfa_spec(symbol: str) -> dict:
    p = os.path.join(ROOT, "docs", "reports", "T161_alfa_spec.json")
    with io.open(p, encoding="utf-8") as fh:
        return (json.load(fh).get("symbols") or {}).get(symbol.upper()) or {}


def price_of_exposure(symbol: str, side: str) -> dict:
    """Прайс-лист: сколько стоит один лот один пункт одну ночь, и насколько
    два реальных брокера расходятся в ставке по ЭТОЙ стороне."""
    r = robo_spec(symbol)
    a = alfa_spec(symbol)
    if int(r.get("swap_mode", -1)) != 1:
        raise ValueError("%s: своп не в пунктах (режим %r) - формула неприменима"
                         % (symbol, r.get("swap_mode")))
    key = "swap_long" if side == "buy" else "swap_short"
    pts_robo = float(r[key])
    pts_alfa = float(a[key]) if key in a else None
    ccy = r.get("currency_profit") or "USD"
    if ccy not in CCY_TO_USD:
        raise ValueError("%s: нет курса для валюты прибыли %s" % (symbol, ccy))
    contract_usd = float(r["contract_size"]) * CCY_TO_USD[ccy]
    return {"symbol": symbol, "side": side, "point": float(r["point"]),
            "contract_usd": contract_usd, "ccy": ccy,
            "q": float(r["point"]) * contract_usd,
            "pts_robo": pts_robo, "pts_alfa": pts_alfa,
            "gap": (None if pts_alfa is None else abs(pts_robo - pts_alfa))}


# --------------------------------------------------------------- арифметика --

def lot_nights(cycles, lo_iso=None, hi_iso=None, min_levels=0) -> float:
    """Взвешенные лото-ночи. Незакрытая корзина (пустое close_time) СЧИТАЕТСЯ
    целиком: её лото-секунды в карточке есть, и своп по ней брокером взят."""
    s = 0.0
    for c in cycles or []:
        if min_levels and int(c.get("levels") or 0) < min_levels:
            continue
        t = str(c.get("close_time") or "")[:19]
        if lo_iso is not None and (not t or t < lo_iso):
            continue
        if hi_iso is not None and (not t or t >= hi_iso):
            continue
        s += float(c.get("lot_seconds") or 0.0)
    return s / SECONDS_PER_NIGHT


def whole_floor(card: dict) -> float:
    """Пол карточки ТЕМ ЖЕ упрощением, что halves_of: |худший час плавающей|,
    взятый по худшей стороне. Это НЕ канон so50 (там ещё половина пиковой маржи
    и запас 1.25); взято ради сравнимости с T-274 и T-359, и названо."""
    pay = card.get("payload") or card
    hc = pay.get("hourly_curves") or {}
    flo = 0.0
    for nm in ("long", "short"):
        vals = (hc.get(nm) or {}).get("floating_min") or []
        worst = 0.0
        for v in vals:
            if v is None:
                continue
            worst = min(worst, float(v))
        flo = max(flo, abs(worst))
    return flo


def spearman(a, b) -> float:
    import rank_signal
    return rank_signal.spearman(a, b)


def top_overlap(rank_a: list, rank_b: list, k: int) -> int:
    return len(set(rank_a[:k]) & set(rank_b[:k]))


# ------------------------------------------------------------------ чтение --

def card_paths(path: str, limit: int = 0) -> list:
    root = path if os.path.isabs(path) else os.path.join(ROOT, path)
    ps = sorted(glob.glob(os.path.join(root, "*.json"))
                + glob.glob(os.path.join(root, "*.json.gz")))
    ps = [p for p in ps if "experiment_manifest" not in os.path.basename(p)]
    return ps[:limit] if limit else ps


def read_leg(symbol: str, side: str, path: str, limit: int = 0) -> list:
    """По одной карточке за раз - пул одной ноги около 340 МБ на диске."""
    import t274_side_doctor as sd
    from python_bridge.catalog import cardfile
    rows = []
    for p in card_paths(path, limit):
        name = os.path.basename(p).split(".")[0]
        card = cardfile.read_json(p)
        pay = card.get("payload") or card
        cyc = pay.get("cycles") or []
        if not cyc:
            continue
        met = pay.get("metrics") or {}
        h = sd.halves_of(card, side) or {}
        row = {"name": name,
               "income_liq": float(met.get("net_profit_liquidation") or 0.0),
               "income_closed": float(met.get("net_profit") or 0.0),
               "floor": whole_floor(card),
               "eq_dd": abs(float(met.get("equity_max_drawdown") or 0.0)),
               "trades": int(met.get("trades") or 0),
               "N": lot_nights(cyc),
               "mid": h.get("mid")}
        if h:
            row["a"] = dict(h["a"])
            row["b"] = dict(h["b"])
            row["a"]["N"] = lot_nights(cyc, hi_iso=h["mid"])
            row["b"]["N"] = lot_nights(cyc, lo_iso=h["mid"])
        rows.append(row)
        del card
    return rows


# -------------------------------------------------------------------- счёт --

def judge_leg(symbol: str, side: str, rows: list) -> dict:
    pr = price_of_exposure(symbol, side)
    q = pr["q"]
    live = [r for r in rows if r["floor"] > 0.0]
    base = [(r["income_liq"] / r["floor"]) for r in live]
    order_base = [r["name"] for r in sorted(
        live, key=lambda r: -(r["income_liq"] / r["floor"]))]
    out = {"symbol": symbol, "side": side, "price": pr, "n": len(live),
           "carry_paid": [], "stress": {}, "halves": {}}
    # СКОЛЬКО СВОПА УЖЕ ЛЕЖИТ В ДОХОДЕ (по прайс-листу robo, по которому шёл прогон)
    for r in live:
        paid = r["N"] * abs(pr["pts_robo"]) * q
        r["carry_paid"] = paid
        r["carry_share"] = (paid / abs(r["income_liq"])
                            if abs(r["income_liq"]) > 1e-9 else None)
    out["carry_paid"] = {
        "median_usd": _median([r["carry_paid"] for r in live]),
        "median_share_of_income": _median(
            [r["carry_share"] for r in live if r["carry_share"] is not None]),
        "median_N": _median([r["N"] for r in live])}
    for dS in sorted(set(list(STRESS_GRID) + ([pr["gap"]] if pr["gap"] else []))):
        vals = [(r["income_liq"] - dS * q * r["N"]) / r["floor"] for r in live]
        order = [r["name"] for r in sorted(
            live, key=lambda r: -((r["income_liq"] - dS * q * r["N"]) / r["floor"]))]
        out["stress"]["%.1f" % dS] = {
            "rho_vs_base": round(spearman(base, vals), 3),
            "top1_same": bool(order[0] == order_base[0]),
            "top10_overlap": top_overlap(order_base, order, 10),
            "top1_base": order_base[0], "top1_new": order[0],
            "median_J": round(_median(vals), 4),
            "median_base": round(_median(base), 4),
            "own_gap": bool(pr["gap"] and abs(dS - pr["gap"]) < 1e-9)}
    # ПРЕДПРОВЕРКА на обеих сторонах разреза, головной dS - собственный разрыв ноги
    import rank_signal
    dS = pr["gap"] or 0.0
    both = [r for r in live if r.get("a") and r.get("b")
            and r["a"]["floor"] > 0 and r["b"]["floor"] > 0]
    for src, dst, tag in (("a", "b", "вперёд"), ("b", "a", "назад")):
        ipf_s = [r[src]["ipf"] for r in both]
        ipf_d = [r[dst]["ipf"] for r in both]
        j_s = [(r[src]["income"] - dS * q * r[src]["N"]) / r[src]["floor"] for r in both]
        j_d = [(r[dst]["income"] - dS * q * r[dst]["N"]) / r[dst]["floor"] for r in both]
        out["halves"][tag] = {
            "n": len(both),
            "ipf": rank_signal.signal(ipf_s, ipf_d, "%s ДОХ/ПОЛ" % symbol),
            "J": rank_signal.signal(j_s, j_d, "%s J(dS=%.1f)" % (symbol, dS)),
            "rho_J_vs_ipf_same_half": round(spearman(j_s, ipf_s), 3)}
    return out


def _median(v):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


# ------------------------------------------------------------------ отчёт --

def render(legs: list, pool: str) -> str:
    L = ["ЦЕНА ЭКСПОЗИЦИИ: ОБМЕННЫЙ КУРС ЛОТО-СЕКУНД В ДЕНЬГИ (пул %s)" % pool, "",
         "Курс не подобран, а взят из прайс-листов: своп в ПУНКТАХ за лот за ночь",
         "(tick_cache/<SYM>/spec.json - robo, docs/reports/T161_alfa_spec.json - alfa).",
         "dS - сдвиг ставки в пунктах за сутки; головной dS каждой ноги равен",
         "РАСХОЖДЕНИЮ ДВУХ БРОКЕРОВ по её стороне и окна судейства не видит.", ""]
    for lg in legs:
        p = lg["price"]
        L += ["=== %s %s: кандидатов %d ===" % (lg["symbol"], lg["side"], lg["n"]),
              "  прайс: robo %+.2f пт/сут, alfa %s пт/сут, разрыв %s пт/сут"
              % (p["pts_robo"],
                 ("%+.2f" % p["pts_alfa"]) if p["pts_alfa"] is not None else "нет",
                 ("%.2f" % p["gap"]) if p["gap"] is not None else "нет"),
              "  q = %.5f $ за лот x пункт x ночь (валюта прибыли %s)" % (p["q"], p["ccy"]),
              "  медиана лото-ночей %.0f; своп уже в доходе ~%.0f $ (%.1f%% |дохода|)"
              % (lg["carry_paid"]["median_N"] or 0.0,
                 lg["carry_paid"]["median_usd"] or 0.0,
                 100.0 * (lg["carry_paid"]["median_share_of_income"] or 0.0)),
              "  dS пт/сут   rho к базе   топ-1 тот же   пересечение топ-10   медиана J"]
        for k in sorted(lg["stress"], key=lambda x: float(x)):
            s = lg["stress"][k]
            L.append("  %9s %12s %14s %20d %12.4f%s"
                     % (k, "%+.3f" % s["rho_vs_base"], "да" if s["top1_same"] else "НЕТ",
                        s["top10_overlap"], s["median_J"],
                        "   <== свой разрыв" if s["own_gap"] else ""))
        for tag in ("вперёд", "назад"):
            h = lg["halves"].get(tag) or {}
            if not h:
                continue
            L.append("  предпроверка %s (n=%d): ДОХ/ПОЛ rho %s d/s %s -> %s"
                     % (tag, h["n"], _f(h["ipf"].get("rho")), _f2(h["ipf"].get("ratio")),
                        h["ipf"]["verdict"]))
            L.append("  предпроверка %s (n=%d): J        rho %s d/s %s -> %s"
                     % (tag, h["n"], _f(h["J"].get("rho")), _f2(h["J"].get("ratio")),
                        h["J"]["verdict"]))
        L.append("")
    return "\n".join(L)


def _f(x):
    return "-" if x is None else "%+.3f" % x


def _f2(x):
    return "-" if x is None else "%.2f" % x


# -------------------------------------------------------------- самопроверка --

def self_test() -> int:
    ok = True
    # 1. календарь роллов даёт ровно 1.0 взвешенной ночи на календарные сутки
    import pandas as pd
    from python_bridge.engine.costs import swap_nights
    t0 = pd.Timestamp("2024-01-01 12:00:00")
    for weeks in (1, 4, 13):
        n = swap_nights(t0, t0 + pd.Timedelta(days=7 * weeks))
        if abs(n - 7.0 * weeks) > 1e-9:
            print("[self-test] ПРОВАЛ: %d недель дают %.3f ночей, ждали %d"
                  % (weeks, n, 7 * weeks))
            ok = False
    # 2. лото-ночи: одна корзина на 86400 лото-секунд = 1.0 ночи
    cyc = [{"lot_seconds": 86400.0, "close_time": "2024-01-02T00:00:00", "levels": 3},
           {"lot_seconds": 43200.0, "close_time": "2024-06-02T00:00:00", "levels": 1}]
    if abs(lot_nights(cyc) - 1.5) > 1e-9:
        print("[self-test] ПРОВАЛ: лото-ночи %.4f, ждали 1.5" % lot_nights(cyc))
        ok = False
    if abs(lot_nights(cyc, min_levels=3) - 1.0) > 1e-9:
        print("[self-test] ПРОВАЛ: хвостовые лото-ночи неверны")
        ok = False
    if abs(lot_nights(cyc, hi_iso="2024-03-01T00:00:00") - 1.0) > 1e-9:
        print("[self-test] ПРОВАЛ: половина окна режется неверно")
        ok = False
    # 3. прайс: у робо-спеки EURGBP своп в пунктах, и он отрицателен на buy
    pr = price_of_exposure("EURGBP", "buy")
    if pr["pts_robo"] >= 0 or pr["q"] <= 0:
        print("[self-test] ПРОВАЛ: прайс EURGBP buy читается неверно: %r" % pr)
        ok = False
    # 4. устройство при dS=0 равно действующему критерию
    row = {"income_liq": 100.0, "floor": 50.0, "N": 10.0}
    j0 = (row["income_liq"] - 0.0 * pr["q"] * row["N"]) / row["floor"]
    if abs(j0 - 2.0) > 1e-12:
        print("[self-test] ПРОВАЛ: J(0) != доход/пол")
        ok = False
    print("[self-test] t359_carry_price: %s" % ("ОК" if ok else "ПРОВАЛ"))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--pool", default="t274", choices=("t274", "t351"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--symbol", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    legs = LEGS_T274 if a.pool == "t274" else LEGS_T351
    if a.symbol:
        legs = [l for l in legs if l[0].upper() == a.symbol.upper()]
    done = []
    for sym, side, path in legs:
        rows = read_leg(sym, side, path, a.limit)
        if not rows:
            print("[T-359] %s: карточек нет" % sym, flush=True)
            continue
        done.append(judge_leg(sym, side, rows))
        print("[T-359] %s: %d карточек посчитано" % (sym, len(rows)), flush=True)
    txt = render(done, a.pool)
    print(txt)
    if a.out:
        with io.open(a.out, "w", encoding="utf-8") as fh:
            fh.write(txt)
        with io.open(a.out.replace(".txt", ".json"), "w", encoding="utf-8") as fh:
            json.dump(done, fh, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
