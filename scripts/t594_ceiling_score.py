"""T-594: SCORE predict_1013b OF THE CEILING CORPUS BY NUMBER (docs/tasks.yaml T-594: predict_1013b with amend_1013c and note_1013g).

predict_1013b, written 13.10 04:37 BEFORE any run of the corpus (scripts/t594_ceiling_corpus.py: random geometries with both ceilings lowered to 6, 8, 10 or 12, EURCAD and USDJPY, 8 candidates per ceiling,
two history windows, 128 documents):
  (1) CHANGED PATH: at least 99% of the documents have the largest 'levels' of any cycle at most ceiling + 1, and at least 90% of the documents at ceilings 8-12 have it above 4;
  (2) INCIDENCE: baskets of 365 days or more per 100 side-years, pooled over the two legs, at ceilings 6 and 8 together are BELOW the pool's f_ documents of the same two legs at ceiling 15: ratio 0.05-1.0;
      at ceilings 10 and 12 together the ratio is 0.1-1.5;
  (3) WHERE THEY SIT: among the baskets of 365 days or more at each ceiling at least 90% have final knees at or above the ceiling;
  (4) NO TWO-YEAR BASKET AT THE LOW CEILINGS: baskets of 730 days or more at ceilings 6 and 8 together: 0 to 3;
  (5) COST: the whole set finishes in at most 10 hours of wall time.
This module reads the corpus documents (logs/t485_hist/pool/<SYM>_k<CC>_*.json.gz) and the pool's f_ documents of the same legs and prints every item as HIT or MISS WITH THE NUMBER; the reading of a miss is
written by hand in the next note. Items (2) and (4) are the ones the partial look of 13.10 14:55 (EURCAD only) already pointed against.

    python -X utf8 scripts/t594_ceiling_score.py --self-test
    python -X utf8 scripts/t594_ceiling_score.py --score [--legs EURCAD,USDJPY]            # reads ~250 pool documents, a few minutes
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import t594_geometry_hangs as G                                                    # noqa: E402

LOW = (6, 8)
HIGH = (10, 12)
LEVELS_SLACK = 1
LEVELS_USED = 4
SHARE_PATH = 0.99
SHARE_USED = 0.90
RATIO_LOW = (0.05, 1.0)
RATIO_HIGH = (0.1, 1.5)
SHARE_AT_CEILING = 0.90
MAX_730 = 3
MAX_WALL_H = 10.0


def read_meta(path: str) -> dict:
    """The facts of one corpus document the scoring needs: the ceiling of its config_patch, the largest 'levels', the seconds of the run and the modification time of the file."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        d = json.load(f)
    p = d.get("config_patch") or {}
    return {"ceiling": p.get("max_open_orders_base_buy"), "ceiling_sell": p.get("max_open_orders_base_sell"), "max_levels": max([int(c.get("levels") or 0) for c in d["cycles_raw"]] or [0]),
            "seconds": d.get("seconds") or 0.0, "mtime": os.path.getmtime(path)}


def rate(rows: list, expo: list, slot: int, sel) -> tuple:
    """(count, side-years) of the baskets (slot LIFE >= 365 / 730 via G.YEAR / G.TWO_YEARS) per `sel` over rows and exposures."""
    n = sum(1 for r in rows if sel(r) and r[G.LIFE] >= slot)
    sy = sum(e[G.LIFE] for e in expo if sel(e))
    return n, sy


def score(metas: list, rows: list, expo: list, pool_rows: list, pool_expo: list) -> list:
    """The five items as lines; `metas` the documents of the corpus, `rows`/`expo` the corpus baskets and exposures, `pool_*` the f_ documents of the same legs at ceiling 15."""
    L = []
    ok_path = [m for m in metas if m["ceiling"] is not None and m["max_levels"] <= m["ceiling"] + LEVELS_SLACK]
    mid = [m for m in metas if m["ceiling"] in (8, 10, 12)]
    used = [m for m in mid if m["max_levels"] > LEVELS_USED]
    a = len(ok_path) / float(len(metas)) if metas else 0.0
    b = len(used) / float(len(mid)) if mid else 0.0
    L.append("%s (1) the changed path: %d of %d documents have the largest levels at most ceiling + %d (%.1f%%; hit at least %.0f%%), %d of %d documents at ceilings 8-12 have it above %d (%.1f%%; hit at least %.0f%%)" % (
        "HIT " if (a >= SHARE_PATH and b >= SHARE_USED) else "MISS", len(ok_path), len(metas), LEVELS_SLACK, 100 * a, 100 * SHARE_PATH, len(used), len(mid), LEVELS_USED, 100 * b, 100 * SHARE_USED))
    pn, psy = rate(pool_rows, pool_expo, G.YEAR, lambda r: True)
    prate = 100.0 * pn / psy if psy else float("nan")
    for tag, group, band in (("ceilings 6 and 8", LOW, RATIO_LOW), ("ceilings 10 and 12", HIGH, RATIO_HIGH)):
        n, sy = rate(rows, expo, G.YEAR, lambda r, g=group: r[G.CEIL] in g)
        cr = 100.0 * n / sy if sy else float("nan")
        ratio = cr / prate if prate and prate == prate and sy else float("nan")
        L.append("%s (2) incidence at %s: %d baskets of %d days or more over %.0f side-years = %.1f per 100 side-years against the pool's %.1f (%d over %.0f) at ceiling 15: ratio %.2f (hit: %.2f-%.2f)" % (
            "HIT " if (ratio == ratio and band[0] <= ratio <= band[1]) else "MISS", tag, n, G.YEAR, sy, cr, prate, pn, psy, ratio, band[0], band[1]))
    parts = []
    allok = True
    for c in sorted({r[G.CEIL] for r in rows if r[G.CEIL] is not None}):
        yr = [r for r in rows if r[G.CEIL] == c and r[G.LIFE] >= G.YEAR]
        at = sum(1 for r in yr if r[G.KNEES] >= c)
        share = at / float(len(yr)) if yr else 1.0
        allok = allok and share >= SHARE_AT_CEILING
        parts.append("ceiling %d: %d of %d (%.1f%%)" % (c, at, len(yr), 100 * share))
    L.append("%s (3) where they sit: year-long baskets with final knees at or above the ceiling: %s (hit: at least %.0f%% at every ceiling)" % ("HIT " if allok else "MISS", "; ".join(parts), 100 * SHARE_AT_CEILING))
    n730 = sum(1 for r in rows if r[G.CEIL] in LOW and r[G.LIFE] >= G.TWO_YEARS)
    L.append("%s (4) baskets of %d days or more at ceilings 6 and 8 together: %d (hit: 0 to %d)" % ("HIT " if n730 <= MAX_730 else "MISS", G.TWO_YEARS, n730, MAX_730))
    wall = (max(m["mtime"] for m in metas) - min(m["mtime"] for m in metas) + (min(m["seconds"] for m in metas) if metas else 0.0)) / 3600.0 if metas else 0.0
    work = sum(m["seconds"] for m in metas) / 3600.0
    L.append("%s (5) cost: %d documents, %.2f worker-hours, wall time about %.2f h (first to last file plus the shortest run; hit: at most %.0f h)" % ("HIT " if wall <= MAX_WALL_H else "MISS", len(metas), work, wall, MAX_WALL_H))
    return L


def collect(legs, pool: str = None, log=print) -> tuple:
    """(metas, rows, expo, pool_rows, pool_expo) from the real directory."""
    pool = pool or G.POOL
    names = sorted(os.listdir(pool))
    k_files = [f for f in names if G.FILE_RX.match(f) and G.FILE_RX.match(f).group(2).startswith("k") and G.FILE_RX.match(f).group(1) in legs]
    f_files = [f for f in names if G.FILE_RX.match(f) and G.FILE_RX.match(f).group(2).startswith("f_") and G.FILE_RX.match(f).group(1) in legs]
    metas = [read_meta(os.path.join(pool, f)) for f in k_files]
    rows, expo = G.load_rows(k_files, pool, G.real_base_of(), log=log)
    prow, pexpo = G.load_rows(f_files, pool, G.real_base_of(), log=log)
    return metas, rows, expo, prow, pexpo


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--legs", default="EURCAD,USDJPY")
    return ap


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)

    def row(ceil, knees, life, closed=True):
        return ("S", "k", "2010", "buy", knees, float(life), closed, 10, 20, ceil, 1.5, 2000.0, None, None)

    def ex(ceil, years):
        return ("S", "k", "2010", "buy", 0, float(years), True, 10, 20, ceil, 1.5, 0.0, None, None)
    metas = [{"ceiling": 6, "ceiling_sell": 6, "max_levels": 6, "seconds": 3600.0, "mtime": 1000.0}, {"ceiling": 8, "ceiling_sell": 8, "max_levels": 8, "seconds": 3600.0, "mtime": 1000.0 + 5 * 3600.0},
             {"ceiling": 10, "ceiling_sell": 10, "max_levels": 11, "seconds": 3600.0, "mtime": 1000.0 + 6 * 3600.0}, {"ceiling": 12, "ceiling_sell": 12, "max_levels": 4, "seconds": 1800.0, "mtime": 1000.0 + 9 * 3600.0}]
    # rows: ceiling 6: one 400-day basket at 6 knees; ceiling 8: one 800-day at 8 knees, one 400-day at 5 knees; ceiling 10: one 366-day at 10; ceiling 12: none; pool: 3 baskets of a year over 10 side-years
    rows = [row(6, 6, 400), row(8, 8, 800), row(8, 5, 400), row(10, 10, 366), row(12, 3, 100)]
    expo = [ex(6, 2.0), ex(8, 4.0), ex(10, 3.0), ex(12, 1.0)]
    pr = [("S", "f", "2010", "buy", 15, 400.0, True, 10, 20, 15, 1.5, 2000.0, None, None)] * 3
    pe = [("S", "f", "2010", "buy", 0, 10.0, True, 10, 20, 15, 1.5, 0.0, None, None)]
    L = score(metas, rows, expo, pr, pe)
    check(len(L) == 6, L)
    # (1) path: all four have max levels <= ceiling + 1 (6<=7, 8<=9, 11<=11, 4<=13): 4 of 4; ceilings 8-12 documents above 4: the 8 and the 10, not the 12 (4): 2 of 3 = 66.7% -> MISS
    check(L[0].startswith("MISS (1)") and "4 of 4 documents" in L[0] and "2 of 3 documents at ceilings 8-12 have it above 4 (66.7%" in L[0], L[0])
    # (2) low: 3 baskets (400, 800, 400 days) over 6.0 side-years = 50.0 per 100; the pool 3 over 10 = 30.0: ratio 1.67 -> MISS; high: 1 over 4.0 = 25.0: ratio 0.83 -> HIT
    check(L[1].startswith("MISS (2)") and "3 baskets of 365 days or more over 6 side-years = 50.0 per 100 side-years against the pool's 30.0 (3 over 10) at ceiling 15: ratio 1.67 (hit: 0.05-1.00)" in L[1], L[1])
    check(L[2].startswith("HIT  (2)") and "1 baskets of 365 days or more over 4 side-years = 25.0 per 100" in L[2] and "ratio 0.83 (hit: 0.10-1.50)" in L[2], L[2])
    # (3) every ceiling: 6: 1 of 1; 8: 1 of 2 (50%) -> MISS
    check(L[3].startswith("MISS (3)") and "ceiling 6: 1 of 1 (100.0%); ceiling 8: 1 of 2 (50.0%); ceiling 10: 1 of 1 (100.0%); ceiling 12: 0 of 0 (100.0%)" in L[3], L[3])
    # (4) 730+: one at ceiling 8 -> 1 -> HIT
    check(L[4].startswith("HIT  (4)") and "730 days or more at ceilings 6 and 8 together: 1 (hit: 0 to 3)" in L[4], L[4])
    # (5) first file 1000, last 1000 + 9 h; the shortest run 1800 s = 0.5 h -> 9.5 h <= 10 -> HIT; 4 documents, (3600*3 + 1800)/3600 = 3.50 worker-hours
    check(L[5].startswith("HIT  (5)") and "4 documents, 3.50 worker-hours, wall time about 9.50 h" in L[5], L[5])
    # all hit
    good = [{"ceiling": 6, "ceiling_sell": 6, "max_levels": 6, "seconds": 100.0, "mtime": 0.0}, {"ceiling": 8, "ceiling_sell": 8, "max_levels": 8, "seconds": 100.0, "mtime": 0.0}]
    Lg = score(good, [row(6, 6, 400)], [ex(6, 10.0)], pr, pe)
    check(Lg[0].startswith("HIT  (1)") and Lg[1].startswith("HIT  (2)") and "ratio 0.33" in Lg[1] and Lg[3].startswith("HIT  (3)"), Lg)
    # boundaries: 99% / 90% exactly, the ratio bands, 3 and 4 two-year baskets, 10.0 and 10.1 hours
    def doc(c, mx):
        return {"ceiling": c, "ceiling_sell": c, "max_levels": mx, "seconds": 0.0, "mtime": 0.0}
    edge = [doc(8, 9)] * 90 + [doc(6, 7)] * 9 + [doc(6, 8)]
    L99 = score(edge, [], [], pr, pe)
    check(L99[0].startswith("HIT  (1)") and "99 of 100 documents" in L99[0] and "(99.0%" in L99[0] and "90 of 90 documents at ceilings 8-12" in L99[0], L99[0])        # exactly 99% is a hit
    check(score([doc(8, 9)] * 90 + [doc(6, 7)] * 8 + [doc(6, 8)] * 2, [], [], pr, pe)[0].startswith("MISS (1)"), "98 of 100 is a miss")
    check(score([doc(8, 9)] * 9 + [doc(8, 3)], [], [], pr, pe)[0].startswith("HIT  (1)") and score([doc(8, 9)] * 8 + [doc(8, 3)] * 2, [], [], pr, pe)[0].startswith("MISS (1)"), "exactly 90% of the mid ceilings in use is a hit")
    check(score([doc(None, 5)], [], [], pr, pe)[0].startswith("MISS (1)") and "0 of 1 documents" in score([doc(None, 5)], [], [], pr, pe)[0], "a document without a ceiling is not on the path")
    th = [row(6, 6, 730) for _ in range(3)]
    check(score(good, th, [ex(6, 1.0)], pr, pe)[4].startswith("HIT  (4)") and score(good, th + [row(8, 8, 730)], [ex(6, 1.0)], pr, pe)[4].startswith("MISS (4)"), "3 are allowed, 4 are not")
    hrs = [{"ceiling": 6, "ceiling_sell": 6, "max_levels": 6, "seconds": 0.0, "mtime": 0.0}, {"ceiling": 6, "ceiling_sell": 6, "max_levels": 6, "seconds": 0.0, "mtime": 36000.0}]
    check(score(hrs, [], [], pr, pe)[5].startswith("HIT  (5)") and score([hrs[0], dict(hrs[1], mtime=36360.0)], [], [], pr, pe)[5].startswith("MISS (5)"), "10.0 h is allowed, 10.1 h is not")
    check(score([], [], [], pr, pe)[0].startswith("MISS (1)") and "0 of 0 documents" in score([], [], [], pr, pe)[0], "no documents")
    # the bands are closed at both ends: a ratio exactly at an edge is a hit (pool 30.0 per 100: 0.05 -> 1.5, 1.0 -> 30.0)
    def lo_case(n_year, years):
        return score(good, [row(6, 6, 400) for _ in range(n_year)], [ex(6, years)], pr, pe)[1]
    check(lo_case(30, 100.0).startswith("HIT ") and "ratio 1.00" in lo_case(30, 100.0), lo_case(30, 100.0))                  # 30 per 100 side-years against the pool's 30.0: exactly 1.0
    check(lo_case(31, 100.0).startswith("MISS") and lo_case(15, 1000.0).startswith("HIT ") and "ratio 0.05" in lo_case(15, 1000.0), "edges 1.0 and 0.05")
    check(lo_case(14, 1000.0).startswith("MISS"), "below 0.05")
    hi = lambda n_year, years: score(good, [row(10, 10, 400) for _ in range(n_year)], [ex(10, years)], pr, pe)[2]               # noqa: E731
    check(hi(45, 100.0).startswith("HIT ") and "ratio 1.50" in hi(45, 100.0) and hi(46, 100.0).startswith("MISS") and hi(3, 100.0).startswith("HIT ") and "ratio 0.10" in hi(3, 100.0) and hi(2, 100.0).startswith("MISS"), "edges 1.5 and 0.1")
    # a year is 365 days exactly (a basket of 364.9 days is not year-long); two years are 730
    check("1 baskets of 365 days" in score(good, [row(6, 6, 365)], [ex(6, 1.0)], pr, pe)[1] and "0 baskets of 365 days" in score(good, [row(6, 6, 364.9)], [ex(6, 1.0)], pr, pe)[1], "365 days is a year")
    check(score(good, [row(6, 6, 730) for _ in range(4)], [ex(6, 1.0)], pr, pe)[4].startswith("MISS") and score(good, [row(6, 6, 729.9) for _ in range(9)], [ex(6, 1.0)], pr, pe)[4].startswith("HIT "), "730 days is two years")
    # the share at the ceiling: exactly 90% is a hit
    nine = [row(6, 6, 400)] * 9 + [row(6, 3, 400)]
    check(score(good, nine, [ex(6, 10.0)], pr, pe)[3].startswith("HIT ") and "ceiling 6: 9 of 10 (90.0%)" in score(good, nine, [ex(6, 10.0)], pr, pe)[3] and "(hit: at least 90% at every ceiling)" in score(good, nine, [ex(6, 10.0)], pr, pe)[3]
          and score(good, [row(6, 6, 400)] * 8 + [row(6, 3, 400)] * 2, [ex(6, 10.0)], pr, pe)[3].startswith("MISS"), "90% exactly")
    # the first line prints its thresholds
    check("(%.1f%%; hit at least 99%%)" % 100.0 in score(good, [], [], pr, pe)[0] and "(100.0%; hit at least 90%)" in score(good, [], [], pr, pe)[0], score(good, [], [], pr, pe)[0])
    # empty inputs: a missing pool or exposure is NaN, not a hit; empty metas: the wall is 0 and the line still prints
    check(score(good, [], [], [], [])[1].startswith("MISS") and "nan" in score(good, [], [], [], [])[1], score(good, [], [], [], [])[1])
    check(score([], [], [], pr, pe)[5].startswith("HIT ") and "0 documents, 0.00 worker-hours, wall time about 0.00 h" in score([], [], [], pr, pe)[5], score([], [], [], pr, pe)[5])
    check(score([{"ceiling": 6, "ceiling_sell": 6, "max_levels": 6, "seconds": 7200.0, "mtime": 5.0}], [], [], pr, pe)[5].startswith("HIT ") and "wall time about 2.00 h" in score([{"ceiling": 6, "ceiling_sell": 6, "max_levels": 6, "seconds": 7200.0, "mtime": 5.0}], [], [], pr, pe)[5], "one document: its own seconds")
    # collect: the file selection by pair and by name prefix (the k<CC>_ corpus against the f_ pool), on a temporary directory
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        docs = {"EURCAD_k06_00000001_2010-05-20_2014-12-01.json.gz": 6, "USDJPY_k08_00000002_2015-01-20_2022-05-01.json.gz": 8, "GBPCHF_k06_00000003_2010-05-20_2014-12-01.json.gz": 6,
                "EURCAD_f_00000004_2010-05-20_2014-12-01.json.gz": None, "EURCAD_c_00000005_2010-05-20_2014-12-01.json.gz": None, "USDJPY_f_00000006_2015-01-20_2022-05-01.json.gz": None, "AUDCAD_f_00000007_2010-05-20_2014-12-01.json.gz": None}
        for name, ceil in docs.items():
            with gzip.open(os.path.join(td, name), "wt", encoding="utf-8") as f:
                json.dump({"config_patch": ({"max_open_orders_base_buy": ceil, "max_open_orders_base_sell": ceil} if ceil else {"grid_step_base_pips_buy": 7}), "seconds": 1.0,
                           "cycles_raw": [{"direction": 1, "levels": 2, "lifetime_hours": 24.0, "closed": True, "open_time": "2010-06-01T00:00:00"}]}, f)
        saved_base = G.real_base_of
        G.real_base_of = lambda: (lambda sym: {"grid_step_base_pips_buy": 10, "grid_step_base_pips_sell": 10, "take_proffit_base_pips_buy": 20, "take_proffit_base_pips_sell": 20, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "multi_lots_factor_base_buy": 1.5, "multi_lots_factor_base_sell": 1.5})
        try:
            metas_c, rows_c, expo_c, prow_c, pexpo_c = collect(["EURCAD", "USDJPY"], pool=td, log=None)
        finally:
            G.real_base_of = saved_base
        check(sorted(m["ceiling"] for m in metas_c) == [6, 8] and len(expo_c) == 4 and sorted({e[G.CEIL] for e in expo_c}) == [6, 8] and len(pexpo_c) == 4 and {e[G.CEIL] for e in pexpo_c} == {15}
              and sorted({e[G.SYM] for e in pexpo_c}) == ["EURCAD", "USDJPY"] and all(e[G.SRC] == "f" for e in pexpo_c), (metas_c, len(expo_c), len(pexpo_c)))
    # read_meta on a real gz file
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        pth = os.path.join(td, "d.json.gz")
        with gzip.open(pth, "wt", encoding="utf-8") as f:
            json.dump({"config_patch": {"max_open_orders_base_buy": 6, "max_open_orders_base_sell": 8}, "seconds": 12.5, "cycles_raw": [{"levels": 3}, {"levels": None}, {"levels": 7}]}, f)
        m = read_meta(pth)
        check(read_meta(pth)["seconds"] == 12.5 and read_meta(pth)["max_levels"] == 7, "levels None is 0")
        check(m["ceiling"] == 6 and m["ceiling_sell"] == 8 and m["max_levels"] == 7 and m["seconds"] == 12.5 and abs(m["mtime"] - os.path.getmtime(pth)) < 1e-6, m)
        with gzip.open(pth, "wt", encoding="utf-8") as f:
            json.dump({"cycles_raw": []}, f)
        m0 = read_meta(pth)
        check(m0["ceiling"] is None and m0["max_levels"] == 0 and m0["seconds"] == 0.0, m0)
    a = build_parser().parse_args(["--score", "--legs", "EURCAD"])
    check(a.score and a.legs == "EURCAD" and build_parser().parse_args(["--score"]).legs == "EURCAD,USDJPY", a)
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        check(main([]) == 0, "help")
    check("usage:" in buf.getvalue(), "help text")
    print("t594_ceiling_score self-test: OK")
    return 0


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    if a.score:
        try:
            import psutil
            psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS)
        except Exception:
            pass
        legs = [x.upper() for x in a.legs.split(",") if x]
        metas, rows, expo, prow, pexpo = collect(legs)
        print("\n".join(score(metas, rows, expo, prow, pexpo)))
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
