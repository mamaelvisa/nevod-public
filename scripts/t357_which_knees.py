# -*- coding: utf-8 -*-
"""T-357: КАКИЕ колена снимать - глубокие, мелкие или из середины. Счёт по геометрии, без прогонов.

ВОПРОС ОПЕРАТОРА 19.09: кампания T-351 снимала только самые глубокие колена, а пробовали ли снимать
первые или из середины. Геометрия покупки в просадке: колено 1 открыто выше всех, колено N ниже
всех и ближе всех к рынку. Безубыток остатка - средневзвешенная цена его входов. Снять глубокое -
убрать самую низкую цену: безубыток уходит ОТ рынка. Снять мелкое - убрать самую высокую: безубыток
идёт К рынку. Два рычага с противоположным знаком, измерен был только первый.

ЧТО СЧИТАЕТСЯ, на лестнице чемпиона (cut_ladder.static_ladder: лот колена по движковым ярусам с
капом, шаг сетки), в момент, когда цена дошла до уровня колена N+1 (как у cut_cost):
  * снятый лот - доля лота корзины;
  * зафиксированный убыток - в деньгах и в доле ценового убытка корзины;
  * СДВИГ БЕЗУБЫТКА ОСТАТКА в пипсах (плюс - к рынку): тот безубыток, от которого советник
    считает цель корзины - снятые колена в нём уже не участвуют;
  * пипсов приближения на доллар убытка;
  * и отдельно - СДВИГ БЕЗУБЫТКА СЧЁТА: цена, при которой остаток отбивает и себя, и
    зафиксированный убыток. Он уходит от рынка при ЛЮБОМ снятии: в момент снятия итог счёта не
    меняется, а наклон (открытый лот) становится меньше, поэтому до нуля идти дальше -
    расстояние равно модулю убытка, делённому на оставшийся лот. Это и есть запрет, о котором
    спрашивает пункт 2 приёмки.

Ловушка имён (T-321) обойдена: лестница строится движковыми ярусами из SupervisorConfig
(static_engine_settings), а не по именам полей конфига.

    python -X utf8 scripts/t357_which_knees.py --self-test
    python -X utf8 scripts/t357_which_knees.py
"""
# table:ok - геометрия лестницы, ни одного прогона и ни одного вердикта рычага
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")     # the pool of T-351
KS = (1, 2, 3)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T357_which_knees.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T357_which_knees.json")


def pick(method: str, n: int, k: int) -> list:
    """Indices (0-based) of the knees a method removes from an n-knee basket."""
    if k >= n:
        return []
    if method == "глубокие":
        return list(range(n - k, n))
    if method == "мелкие":
        return list(range(0, k))
    start = (n - k) // 2
    return list(range(start, start + k))


def measure(lots: list, dist: list, reach: float, removed: list, per_unit: float, pip: float) -> dict:
    """Geometry of removing `removed` from a basket with knees lots/dist (dist = price distance from
    knee 1 toward the market) while the price sits at `reach` (the level of knee n+1)."""
    n = len(lots)
    keep = [i for i in range(n) if i not in removed]
    tot_lot = sum(lots)
    loss_i = [lots[i] * (reach - dist[i]) for i in range(n)]          # price units x lot
    tot_loss = sum(loss_i)
    rem_loss = sum(loss_i[i] for i in removed)
    be_all = sum(lots[i] * dist[i] for i in range(n)) / tot_lot
    kl = sum(lots[i] for i in keep)
    be_rest = sum(lots[i] * dist[i] for i in keep) / kl
    # the account: remainder must earn back itself AND the realized loss; distance from reach = loss/lot
    acc_before = tot_loss / tot_lot
    acc_after = tot_loss / kl
    naive = (be_rest - be_all) / pip                                   # + = toward the market
    return {"lot_share": sum(lots[i] for i in removed) / tot_lot,
            "loss_usd": rem_loss * per_unit, "loss_share": rem_loss / tot_loss if tot_loss else 0.0,
            "be_shift_pips": naive,
            "account_be_shift_pips": -(acc_after - acc_before) / pip,
            "pips_per_usd": (naive / (rem_loss * per_unit)) if rem_loss > 0 else None}


def ladder_of(symbol: str, side: str, n_plus_1: int):
    from champions import champion_card
    from python_bridge.catalog import cardfile
    from python_bridge.config import SupervisorConfig
    from python_bridge import tick_cache
    import cut_ladder as C
    card = cardfile.read_json(champion_card(symbol))
    cfg = {k: v for k, v in (card.get("config") or {}).items() if k != "symbol"}
    rows, per_unit = C.static_ladder(SupervisorConfig(symbol=symbol, **cfg), side, symbol, n_plus_1)
    return rows, per_unit, float(tick_cache.load_pip_size(symbol)), card


def max_depth(card: dict, side: str) -> int:
    pl = card.get("payload") or ((card.get("test_runs") or [{}])[0])
    cyc = pl.get("cycles") or []
    want = 1 if side == "buy" else -1
    return max((int(c.get("levels") or 0) for c in cyc if c.get("direction") == want), default=0)


def run() -> list:
    out = []
    for sym in LEGS:
        for side in ("buy", "sell"):
            _r, _u, _p, card = ladder_of(sym, side, 2)
            n = max_depth(card, side)
            if n < 2:
                out.append({"symbol": sym, "side": side, "n": n, "rows": []})
                continue
            rows, per_unit, pip, _c = ladder_of(sym, side, n + 1)
            lots = [r["lot"] for r in rows[:n]]
            dist = [r["dist_from_first"] for r in rows[:n]]
            reach = rows[n]["dist_from_first"]
            res = []
            for method in ("глубокие", "мелкие", "середина"):
                for k in KS:
                    idx = pick(method, n, k)
                    if idx:
                        res.append(dict(measure(lots, dist, reach, idx, per_unit, pip), method=method, k=k))
            out.append({"symbol": sym, "side": side, "n": n, "lots": lots, "rows": res})
    return out


def render(data: list) -> str:
    import provenance
    L = ["T-357: КАКИЕ КОЛЕНА СНИМАТЬ - ГЕОМЕТРИЯ ЛЕСТНИЦЫ ЧЕМПИОНА, БЕЗ ЕДИНОГО ПРОГОНА",
         provenance.stamp(profile="статическая лестница чемпиона (cut_ladder.static_ladder: ярусы лота, кап, шаг)",
                          units={"ног": len(LEGS), "k": "1-3", "деньги": "USD на лотах карточки"},
                          window="момент, когда цена дошла до колена N+1; N - самая глубокая корзина стороны у чемпиона",
                          source="реестр чемпионов T215 (champions.champion_card)"),
         "",
         "безубыток остатка: от него советник считает цель корзины; плюс - к рынку",
         "безубыток счёта: остаток отбивает и себя, и зафиксированный убыток; всегда от рынка",
         ""]
    for d in data:
        L.append("%s %s, глубина N = %d колен" % (d["symbol"], d["side"], d["n"]))
        if not d["rows"]:
            L.append("  (корзин глубже одного колена нет - снимать нечего)")
            continue
        L.append("  %-9s %2s %9s %9s %9s %11s %11s %11s" % (
            "способ", "k", "лот, %", "убыток $", "убытка,%", "БУ остатка", "БУ счёта", "пипс/$"))
        for r in d["rows"]:
            L.append("  %-9s %2d %8.1f%% %9.2f %8.1f%% %+10.1fп %+10.1fп %11s" % (
                r["method"], r["k"], 100 * r["lot_share"], r["loss_usd"], 100 * r["loss_share"],
                r["be_shift_pips"], r["account_be_shift_pips"],
                "-" if r["pips_per_usd"] is None else "%+.3f" % r["pips_per_usd"]))
        L.append("")
    return "\n".join(L) + "\n"


def self_test() -> int:
    # four knees of a buy basket: lots 1,1,2,2 at 0,10,20,30 price units below knee 1; price at 40
    lots, dist, reach = [1.0, 1.0, 2.0, 2.0], [0.0, 10.0, 20.0, 30.0], 40.0
    be_all = (0 + 10 + 40 + 60) / 6.0                                   # 18.333
    deep = measure(lots, dist, reach, pick("глубокие", 4, 1), 1.0, 1.0)
    shal = measure(lots, dist, reach, pick("мелкие", 4, 1), 1.0, 1.0)
    assert pick("середина", 4, 2) == [1, 2] and pick("глубокие", 4, 4) == []
    # deepest: removes lot 2 at 30 -> remainder BE (0+10+40)/4 = 12.5 -> away from market by 5.83
    assert abs(deep["be_shift_pips"] - (12.5 - be_all)) < 1e-9 and deep["be_shift_pips"] < 0
    assert abs(deep["loss_usd"] - 2 * 10) < 1e-9 and abs(deep["lot_share"] - 2 / 6) < 1e-9
    # shallowest: removes lot 1 at 0 -> remainder BE (10+40+60)/5 = 22 -> toward the market
    assert abs(shal["be_shift_pips"] - (22 - be_all)) < 1e-9 and shal["be_shift_pips"] > 0
    assert abs(shal["loss_usd"] - 40) < 1e-9
    # the account BE recedes for ANY removal: loss/lot grows as the lot shrinks
    tot = 1 * 40 + 1 * 30 + 2 * 20 + 2 * 10                             # 130
    assert abs(shal["account_be_shift_pips"] - (-(tot / 5 - tot / 6))) < 1e-9
    assert deep["account_be_shift_pips"] < 0 and shal["account_be_shift_pips"] < 0
    print("t357_which_knees self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    data = run()
    text = render(data)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(data, ensure_ascii=False, indent=1))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
