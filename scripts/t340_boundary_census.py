# -*- coding: utf-8 -*-
"""T-340 п.1: СКОЛЬКО КОРЗИН ГРАНИЦА ВООБЩЕ ТРОГАЕТ - перепись пула, без единого прогона.

T-340 предлагает ограниченный выход, встроенный в правило: корзина не уходит глубже границы K
колен. Прежде чем строить границу и гонять её на ферме, приёмка требует числа: на каждом кандидатном
уровне K какая доля корзин пула до него вообще доходит - от ВСЕХ корзин и отдельно от корзин, живших
дольше 180 дней (ради них граница и затевается). Если граница трогает меньше одного процента, это и
есть ответ, и он записывается.

ПУЛ - честный пул T-274 на платной ленте (run_catalog/T274_POOL_<SIDE>_<SYM>_PAD0p30: сто конфигов
кампании на каждую из пяти ног). Корзина "тронута границей K", если её глубина (cycles[].levels) не
меньше K: при выходе на K она была бы закрыта. Деньги печатаются рядом - сколько эти корзины
принесли или отняли в самом прогоне, - чтобы было видно, что именно граница отрезает.

ЧЕГО ПЕРЕПИСЬ НЕ ГОВОРИТ: что было бы после выхода. Корзина, закрытая на K, переоткрывается с другой
цены, и путь дальше другой - это вопрос п.3 (парная таблица прогонов), а не этого счёта.

    python -X utf8 scripts/t340_boundary_census.py --self-test
    python -X utf8 scripts/t340_boundary_census.py
"""
# table:ok - перепись глубины пула, ни одного вердикта рычага; вердикт - п.3, парной таблицей прогонов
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

LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
KS = tuple(range(4, 16))
LONG_H = 180 * 24.0
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T340_boundary_census.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T340_boundary_census.json")


def pool_paths(symbol: str) -> list:
    out = []
    for d in glob.glob(os.path.join(ROOT, "run_catalog", "T274_POOL_*_%s_PAD0p30" % symbol)):
        out += glob.glob(os.path.join(d, "*.json")) + glob.glob(os.path.join(d, "*.json.gz"))
    return sorted(p for p in out if not os.path.basename(p).startswith("_"))


def tally(cycles: list, ks=KS) -> dict:
    """Counts and money of baskets at depth >= K, over all baskets and over the long ones."""
    out = {"n": 0, "n_long": 0, "profit": 0.0, "profit_long": 0.0,
           "k": {k: {"n": 0, "n_long": 0, "profit": 0.0, "profit_long": 0.0} for k in ks}}
    for c in cycles:
        lv = int(c.get("levels") or 0)
        life = float(c.get("lifetime_hours") or 0.0)
        pr = float(c.get("profit") or 0.0)
        long_ = life > LONG_H
        out["n"] += 1
        out["profit"] += pr
        if long_:
            out["n_long"] += 1
            out["profit_long"] += pr
        for k in ks:
            if lv >= k:
                t = out["k"][k]
                t["n"] += 1
                t["profit"] += pr
                if long_:
                    t["n_long"] += 1
                    t["profit_long"] += pr
    return out


def merge(a: dict, b: dict) -> dict:
    for key in ("n", "n_long", "profit", "profit_long"):
        a[key] += b[key]
    for k, t in b["k"].items():
        for key in t:
            a["k"][k][key] += t[key]
    return a


def census() -> dict:
    from python_bridge.catalog import cardfile
    res = {}
    for sym in LEGS:
        tot = tally([])
        cards = 0
        for p in pool_paths(sym):
            d = cardfile.read_json(p)
            pl = d.get("payload") or ((d.get("test_runs") or [{}])[0])
            cyc = pl.get("cycles") or []
            if not cyc:
                continue
            cards += 1
            merge(tot, tally(cyc))
        tot["cards"] = cards
        res[sym] = tot
        print("[T-340] %s: карточек %d, корзин %d, долгих %d" % (sym, cards, tot["n"], tot["n_long"]), flush=True)
    return res


def render(res: dict) -> str:
    import provenance
    L = ["T-340 П.1: СКОЛЬКО КОРЗИН ТРОГАЕТ ГРАНИЦА ГЛУБИНЫ K - ПЕРЕПИСЬ ПУЛА БЕЗ ПРОГОНОВ",
         provenance.stamp(profile="честный пул T-274 на платной ленте (пад 0.30)",
                          units={"ног": len(res), "K": "%d..%d" % (KS[0], KS[-1]), "долгая": "> 180 сут"},
                          window="окна карточек пула (2022-06..2026-07)",
                          source="run_catalog/T274_POOL_<SIDE>_<SYM>_PAD0p30"), "",
         "доля - корзины глубиной не меньше K; деньги - их итог в самом прогоне (что граница отрезала бы)", ""]
    for sym, t in res.items():
        L.append("%s: карточек %d, корзин %d, из них дольше 180 сут %d (%.3f%%); итог долгих %+.0f из %+.0f"
                 % (sym, t["cards"], t["n"], t["n_long"], 100.0 * t["n_long"] / max(1, t["n"]),
                    t["profit_long"], t["profit"]))
        L.append("   %3s %10s %9s %12s %12s %14s" % ("K", "корзин>=K", "доля", "долгих>=K", "доля долгих", "итог корзин>=K"))
        for k in KS:
            x = t["k"][k]
            L.append("   %3d %10d %8.3f%% %12d %11.1f%% %14.0f" % (
                k, x["n"], 100.0 * x["n"] / max(1, t["n"]), x["n_long"],
                100.0 * x["n_long"] / max(1, t["n_long"]) if t["n_long"] else 0.0, x["profit"]))
        L.append("")
    L.append("ЧИТАТЬ ТАК: граница, трогающая меньше 1% корзин, не рычаг - её эффект меньше шума, и это ответ п.1.")
    L.append("Доля долгих показывает, ловит ли граница именно висяки: при 100% на K висяки глубже K все.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    cyc = [{"levels": 3, "lifetime_hours": 10, "profit": 5.0},
           {"levels": 9, "lifetime_hours": 5000, "profit": -300.0},
           {"levels": 12, "lifetime_hours": 100, "profit": 40.0},
           {"levels": 5, "lifetime_hours": 4500, "profit": -20.0}]
    t = tally(cyc, ks=(4, 9, 12, 13))
    assert t["n"] == 4 and t["n_long"] == 2 and abs(t["profit_long"] + 320.0) < 1e-9
    assert t["k"][4]["n"] == 3 and t["k"][4]["n_long"] == 2
    assert t["k"][9]["n"] == 2 and t["k"][9]["n_long"] == 1 and abs(t["k"][9]["profit"] + 260.0) < 1e-9
    assert t["k"][12]["n"] == 1 and t["k"][12]["n_long"] == 0 and t["k"][13]["n"] == 0
    m = merge(tally(cyc, ks=(4,)), tally(cyc[:1], ks=(4,)))
    assert m["n"] == 5 and m["k"][4]["n"] == 3
    print("t340_boundary_census self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    res = census()
    text = render(res)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
