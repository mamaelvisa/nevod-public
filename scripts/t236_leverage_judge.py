# -*- coding: utf-8 -*-
"""T-236: judge the kamikaze leverage ladder - the same field cell at two leverages,
PAIRED cell by cell (operator 06.09: «может при плече 2000 выстрелят камикадзе»).

Cards: run_catalog/KMK_<SYMBOL>/<SYMBOL>_st<S>_ml<M>_tp<T>_d<D>_w<from>-<to>[_lev<L>].json[.gz]
(the tag rule of scripts/kmk_launch.py; leverage 500 carries no suffix). A cell is
(dep, mult); each card's `summary` holds ev_pct_of_buyin, ruins, ruins_per_month,
depth_max, orders_med, epochs. The verdict is the PAIRED count of cells where the
higher leverage has a better EV and no more ruins - sums of EV across cells prove
nothing (a cell's EV is one bankroll walk).

    python -X utf8 scripts/t236_leverage_judge.py --symbols EURGBP,EURCHF --window 2409-2603 --levs 500,1000
    python -X utf8 scripts/t236_leverage_judge.py --self-test
"""
import argparse
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402

REPORT = os.path.join(ROOT, "docs", "reports", "T236_leverage_ladder.txt")
TAG_RE = re.compile(r"^(?P<sym>[A-Z]{6})_st(?P<st>[A-Za-z0-9]+)_ml(?P<ml>[0-9.]+)_tp(?P<tp>[A-Za-z0-9]+)_d(?P<d>[0-9x]+)"
                    r"(?:_w(?P<w>[0-9]{4}(?:-[0-9]{4})?))?(?:_k\d+)?(?:_lev(?P<lev>\d+))?(?P<rest>.*?)\.json(?:\.gz)?$")


def parse_name(name: str):
    m = TAG_RE.match(name)
    if not m:
        return None
    d = m.group("d")
    dep = int(d[:-1]) if d.endswith("x") else int(d) * 100
    return {"symbol": m.group("sym"), "mult": float(m.group("ml")), "dep": dep, "window": m.group("w"),
            "lev": int(m.group("lev") or 500), "rest": m.group("rest") or ""}


def load_cells(symbol: str, window: str, root: str = ROOT) -> dict:
    """{(dep, mult): {lev: summary}} for cards of this window with no extra axes."""
    out = {}
    for p in cardfile.card_paths(os.path.join(root, "run_catalog", "KMK_" + symbol.upper())):
        meta = parse_name(os.path.basename(p))
        if not meta or meta["window"] != window or meta["rest"]:
            continue
        try:
            doc = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        s = doc.get("summary") or {}
        if not s or not s.get("traded", True):
            continue
        out.setdefault((meta["dep"], meta["mult"]), {})[meta["lev"]] = s
    return out


def judge(cells: dict, lo: int, hi: int) -> dict:
    """Paired verdict hi vs lo over the cells that have BOTH leverages."""
    rows, better_ev, worse_ev, fewer_ruins, more_ruins, same = [], 0, 0, 0, 0, 0
    for (dep, mult), by in sorted(cells.items()):
        if lo not in by or hi not in by:
            continue
        a, b = by[lo], by[hi]
        ev_a, ev_b = float(a.get("ev_pct_of_buyin") or 0.0), float(b.get("ev_pct_of_buyin") or 0.0)
        ru_a, ru_b = int(a.get("ruins") or 0), int(b.get("ruins") or 0)
        if ev_b > ev_a:
            better_ev += 1
        elif ev_b < ev_a:
            worse_ev += 1
        if ru_b < ru_a:
            fewer_ruins += 1
        elif ru_b > ru_a:
            more_ruins += 1
        else:
            same += 1
        rows.append((dep, mult, ev_a, ev_b, ru_a, ru_b, a.get("depth_max"), b.get("depth_max"),
                     a.get("orders_med"), b.get("orders_med"), a.get("ruins_per_month"), b.get("ruins_per_month")))
    return {"rows": rows, "n": len(rows), "better_ev": better_ev, "worse_ev": worse_ev,
            "fewer_ruins": fewer_ruins, "more_ruins": more_ruins, "same_ruins": same}


def render(symbol: str, window: str, lo: int, hi: int, v: dict) -> str:
    L = ["=== %s, окно %s: плечо 1:%d против 1:%d, клеток с обеими руками %d" % (symbol, window, hi, lo, v["n"])]
    L.append("  депозит  мульт   EV%% 1:%d   EV%% 1:%d  разор. %d/%d  глубина  ордеров(мед)  разор./мес" % (lo, hi, lo, hi))
    for dep, mult, ea, eb, ra, rb, da, db, oa, ob, ma, mb in v["rows"]:
        L.append("  %7d %6g %10.1f %10.1f %7d/%-3d %4s/%-4s %6s/%-6s %5s/%s" % (
            dep, mult, ea, eb, ra, rb, da, db, oa, ob, ma, mb))
    L.append("  ПАРНО: EV лучше у 1:%d в %d клетках, хуже в %d; разорений меньше в %d, больше в %d, столько же в %d"
             % (hi, v["better_ev"], v["worse_ev"], v["fewer_ruins"], v["more_ruins"], v["same_ruins"]))
    return "\n".join(L)


def self_test() -> int:
    assert parse_name("EURGBP_stC_ml12_tpC_d6_w2409-2603_lev1000.json")["lev"] == 1000
    m = parse_name("EURGBP_stC_ml12_tpC_d6_w2409-2603.json.gz")
    assert m["lev"] == 500 and m["dep"] == 600 and m["mult"] == 12.0 and m["window"] == "2409-2603"
    k = parse_name("EURGBP_stC_ml4_tpC_d100_k7.json")
    assert k["dep"] == 10000 and k["window"] is None      # old field cards carry no window tag
    assert parse_name("EURGBP_stC_ml12_tpC_d1022x_w2409.json")["dep"] == 1022
    assert parse_name("EURGBP_stC_ml12_tpC_d6_w2409-2603_mlot25.json")["rest"] == "_mlot25"
    cells = {(600, 12.0): {500: {"ev_pct_of_buyin": -13.7, "ruins": 1, "depth_max": 7, "orders_med": 401},
                           1000: {"ev_pct_of_buyin": 0.5, "ruins": 1, "depth_max": 8, "orders_med": 438}},
             (300, 4.0): {500: {"ev_pct_of_buyin": -20.0, "ruins": 3}, 1000: {"ev_pct_of_buyin": -25.0, "ruins": 2}},
             (1200, 8.0): {500: {"ev_pct_of_buyin": 1.0, "ruins": 0}}}
    v = judge(cells, 500, 1000)
    assert v["n"] == 2 and v["better_ev"] == 1 and v["worse_ev"] == 1 and v["fewer_ruins"] == 1 and v["same_ruins"] == 1
    txt = render("EURGBP", "2409-2603", 500, 1000, v)
    assert "ПАРНО: EV лучше у 1:1000 в 1 клетках" in txt and "-13.7" in txt
    print("самопроверка t236_leverage_judge: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbols", default="EURGBP,EURCHF")
    ap.add_argument("--window", default="2409-2603")
    ap.add_argument("--levs", default="500,1000")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    lo, hi = [int(x) for x in a.levs.split(",")][:2]
    out = ["ЛЕСЕНКА ПЛЕЧА КАМИКАДЗЕ (T-236): парно по клеткам поля депозит x мульт, окно %s" % a.window, ""]
    for sym in [s.strip().upper() for s in a.symbols.split(",") if s.strip()]:
        cells = load_cells(sym, a.window)
        v = judge(cells, lo, hi)
        out.append(render(sym, a.window, lo, hi, v))
        out.append("")
    txt = "\n".join(out) + "\n"
    io.open(REPORT, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    print("отчёт:", os.path.relpath(REPORT, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
