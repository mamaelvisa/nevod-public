"""T-594 G2: THE LEVEL FEATURE ON AN INDEPENDENT CORPUS - the baskets of the random-geometry pool read the way table G of the census reads the champions' own.

The census (scripts/t594_hang_census.py, table G) found that x = the share of the worst floating since the open that is still carried separates the baskets that are NOT closed within a year after the age
from those that are: AUC 0.73 at 180 days and 0.99 at 365 on 34 and 25 champion baskets, the TOP of a search of 6 features at 3 ages on the same cells. Reader round 2 (docs/reports/T594_reader_recount.txt)
ran the test the project's rule 'measure the ranking before using it' asks for on baskets the census never saw: the 9010 baskets of at least 90 days of the 2136 random-geometry documents (other configs,
same pairs and eras) and found 0.705 [0.59-0.81] at 180 days and 0.831 [0.74-0.91] at 365. This module is that test as code: no number of this report was chosen after a look.

    * cohort: baskets alive at the age and watched by the tape for HORIZON further days (the census's own level_cohort); y = 1 when NOT closed within the horizon after the age;
    * AUC by rank (Mann-Whitney, ties half), a 95% interval by a CLUSTER bootstrap (BOOT resamples, seed 594) in TWO ways: over DOCUMENTS (baskets of one document share a config and a price path) and over
      PRICE PATHS (pair x era, 20 clusters: every document of a pair and era trades the same tape, so the documents are NOT independent of each other - the second interval is the honest one);
    * the AUC inside each era half and each source (f_ unselected draws, c_ campaign candidates), the AUC per pair (pairs with both classes and enough baskets) with the number of pairs where it is below 0.5;
    * the fixed threshold 0.75 of the census (never tuned): flagged, precision against the base rate, recall.

    python -X utf8 scripts/t594_level_pool.py --self-test
    python -X utf8 scripts/t594_level_pool.py --report [--write]       # reads ~3.6 GB, about 15-25 minutes, idle priority
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import gzip
import io
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import t594_hang_census as C                                             # noqa: E402
import t594_geometry_hangs as G                                          # noqa: E402

OUT = os.path.join(ROOT, "docs", "reports", "T594_level_pool.txt")
AGES = (90, 180, 365)
THRESHOLD = 0.75                                                         # the census's second fixed threshold (the first, 0.9, flags almost nothing)
BOOT = 500
SEED = 594
MIN_LEG_ROWS = 30
# a row: (age, x, y, leg, era, src, doc_id)
AGE, X, Y, LEG, ERA, SRC, DOC = range(7)


def cohort_rows(doc: dict, leg: str, era: str, src: str, doc_id: str, ages=AGES, horizon: float = C.HORIZON) -> list:
    """The rows of one run document: for every age the baskets alive at it that the tape watched for `horizon` further days, (age, x, y, leg, era, src, doc_id)."""
    out = []
    bs = C.baskets_of(doc, leg, era, min_age=min(ages))
    for age in ages:
        for b in bs:
            for x, y, e in C.level_cohort([b], age, horizon):
                out.append((age, x, y, leg, e, src, doc_id))
    return out


def avg_ranks(v) -> np.ndarray:
    """1-based ranks of the values, ties getting the mean of their ranks."""
    v = np.asarray(v, dtype=float)
    u, inv, cnt = np.unique(v, return_inverse=True, return_counts=True)
    cum = np.cumsum(cnt)
    return ((cum - cnt + 1 + cum) / 2.0)[inv]


def auc_rank(x, y):
    """P(a positive scores higher than a negative) + half the ties, by ranks; None when a class is empty."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=bool)
    n1 = int(y.sum())
    n0 = len(y) - n1
    if n1 == 0 or n0 == 0:
        return None
    r = avg_ranks(x)
    return float((r[y].sum() - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def cluster_boot(x, y, clusters, reps: int = BOOT, seed: int = SEED):
    """(lo, hi): the 2.5 and 97.5 percentiles of the AUC over `reps` resamples of the CLUSTERS with replacement (a resample with one class only is skipped); None when no resample counts."""
    x, y, clusters = np.asarray(x, dtype=float), np.asarray(y, dtype=bool), np.asarray(clusters)
    ids = sorted(set(clusters.tolist()))
    idx = [np.flatnonzero(clusters == c) for c in ids]
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(reps):
        pick = rng.integers(0, len(ids), len(ids))
        sel = np.concatenate([idx[i] for i in pick])
        a = auc_rank(x[sel], y[sel])
        if a is not None:
            vals.append(a)
    if not vals:
        return None
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def part(rows: list) -> dict:
    """n, events, AUC of a set of rows (None when a class is empty)."""
    ev = sum(1 for r in rows if r[Y])
    return {"n": len(rows), "events": ev, "auc": auc_rank([r[X] for r in rows], [bool(r[Y]) for r in rows]) if rows else None}


def summarize(rows: list, age: int, boot: int = BOOT, min_leg_rows: int = MIN_LEG_ROWS, threshold: float = THRESHOLD) -> dict:
    """Everything the report prints for one age."""
    R = [r for r in rows if r[AGE] == age]
    x, y = [r[X] for r in R], [bool(r[Y]) for r in R]
    out = {"age": age, **part(R), "clusters": len({r[DOC] for r in R}), "ci": cluster_boot(x, y, [r[DOC] for r in R], boot) if R else None,
           "path_clusters": len({(r[LEG], r[ERA]) for r in R}), "ci_path": cluster_boot(x, y, ["%s/%s" % (r[LEG], r[ERA]) for r in R], boot) if R else None}
    out["eras"] = {e: part([r for r in R if r[ERA] == e]) for e in sorted({r[ERA] for r in R})}
    out["srcs"] = {s: part([r for r in R if r[SRC] == s]) for s in sorted({r[SRC] for r in R})}
    legs = {g: part([r for r in R if r[LEG] == g]) for g in sorted({r[LEG] for r in R})}
    legs = {g: p for g, p in legs.items() if p["n"] >= min_leg_rows and p["auc"] is not None}
    out["legs"] = legs
    fl = [r for r in R if r[X] >= threshold]
    tp = sum(1 for r in fl if r[Y])
    out["thr"] = {"flagged": len(fl), "precision": (tp / len(fl)) if fl else None, "recall": (tp / out["events"]) if out["events"] else None, "base": (out["events"] / len(R)) if R else None}
    return out


def collect(files: list, pool: str, reader=None, log=print, ages=AGES) -> tuple:
    """(rows, number of documents): the f_ and c_ documents of the pool only (the ceiling corpus k<CC>_ is another population)."""
    reader = reader or (lambda p: json.load(gzip.open(p, "rt", encoding="utf-8")))
    rows, n = [], 0
    for k, f in enumerate(files):
        sym, name, win = G.FILE_RX.match(f).groups()
        if name[0] not in "fc":
            continue
        rows.extend(cohort_rows(reader(os.path.join(pool, f)), sym, "early" if win.startswith("2010") else "mid", name[0], f, ages))
        n += 1
        if log and k % 250 == 0:
            log("[T-594] level pool: %d of %d documents, %d rows" % (k, len(files), len(rows)))
    return rows, n


def fmt(v, spec="%.3f"):
    return "-" if v is None else spec % v


def render(rows: list, n_docs: int, now: str = None, boot: int = BOOT, ages=AGES, min_leg_rows: int = MIN_LEG_ROWS) -> str:
    import provenance
    now = now or dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    L = ["T-594 G2: THE LEVEL FEATURE ON THE POOL OF RANDOM-GEOMETRY DOCUMENTS (scripts/t594_level_pool.py, %s)" % now,
         provenance.stamp(profile="случайная геометрия (кандидаты пула c_ и свежие f_ рангового переноса T-509/T-528, потолок 15 колен), истории Dukascopy 2010-2022 с чистого счёта, интерливного драйвера нет; признак уровня x как в таблице G переписи",
                          units={"деньги": "не используются: считается разделение классов (AUC), не деньги"}, window="2010-05-20..2022-05-01",
                          source="документы logs/t485_hist/pool (в gitignore): числа выписаны сюда"),
         "READ WITH CARE: the feature x was chosen on the champions' own baskets (an 18-look search, FINDINGS T-594.1); this corpus is OTHER configs on the same pairs and eras, so it is an independent sample of CONFIGS, not of MARKETS.",
         "y = 1 when the basket is NOT closed within %d days after the age; the cohort is the baskets alive at the age that the tape watched for %d further days. The interval is a cluster bootstrap (%d resamples, seed %d) over documents and over price paths (pair x era)." % (C.HORIZON, C.HORIZON, boot, SEED),
         "%d documents, %d rows" % (n_docs, len(rows)), ""]
    for age in ages:
        s = summarize(rows, age, boot, min_leg_rows)
        ci = s["ci"]
        cp = s["ci_path"]
        L.append("AGE %d days: %d baskets, %d events (%s), %d clusters (documents)  AUC %s  95%% interval by document %s; by price path (pair x era, %d clusters) %s" % (
            age, s["n"], s["events"], fmt(100.0 * s["events"] / s["n"] if s["n"] else None, "%.0f%%"), s["clusters"], fmt(s["auc"]), ("[%.3f, %.3f]" % ci) if ci else "-",
            s["path_clusters"], ("[%.3f, %.3f]" % cp) if cp else "-"))
        L.append("  by era half  : " + "; ".join("%s n %d events %d AUC %s" % (e, p["n"], p["events"], fmt(p["auc"])) for e, p in s["eras"].items()))
        L.append("  by source    : " + "; ".join("%s_ n %d events %d AUC %s" % (e, p["n"], p["events"], fmt(p["auc"])) for e, p in s["srcs"].items()))
        below = sorted(g for g, p in s["legs"].items() if p["auc"] < 0.5)
        aucs = [p["auc"] for p in s["legs"].values()]
        L.append("  by pair      : %d pairs with both classes and at least %d baskets; AUC from %s to %s; below 0.5: %d %s" % (
            len(s["legs"]), min_leg_rows, fmt(min(aucs) if aucs else None), fmt(max(aucs) if aucs else None), len(below), below))
        t = s["thr"]
        L.append("  threshold x >= %.2f (fixed in advance): flagged %d, precision %s against the base rate %s, recall %s" % (THRESHOLD, t["flagged"], fmt(t["precision"]), fmt(t["base"]), fmt(t["recall"])))
        L.append("")
    return "\n".join(L).rstrip("\n") + "\n"


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    check(list(avg_ranks([3, 1, 2, 2])) == [4.0, 1.0, 2.5, 2.5] and list(avg_ranks([5, 5, 5])) == [2.0, 2.0, 2.0], avg_ranks([3, 1, 2, 2]))
    rng = np.random.default_rng(1)
    xs = rng.integers(0, 6, 40).astype(float)
    ys = rng.random(40) < 0.4
    brute = C.auc([float(a) for a, b in zip(xs, ys) if b], [float(a) for a, b in zip(xs, ys) if not b])
    check(abs(auc_rank(xs, ys) - brute) < 1e-12 and 0.0 < brute < 1.0, (auc_rank(xs, ys), brute))                      # the rank AUC is the pairwise one, ties half
    check(auc_rank([1, 2], [True, True]) is None and auc_rank([1, 2], [False, False]) is None and auc_rank([0.9, 0.1], [True, False]) == 1.0 and auc_rank([0.1, 0.9], [True, False]) == 0.0
          and auc_rank([0.5, 0.5], [True, False]) == 0.5, "AUC corners")
    # a cluster bootstrap: deterministic, brackets the estimate, one cluster resamples to itself, a one-class sample has no interval
    cl = np.repeat(np.arange(8), 5)
    ci = cluster_boot(xs, ys, cl, 200, 7)
    check(ci == cluster_boot(xs, ys, cl, 200, 7) and ci[0] <= auc_rank(xs, ys) <= ci[1] and ci[0] < ci[1], ci)
    check(cluster_boot(xs, ys, np.zeros(40, dtype=int), 50, 7) == (auc_rank(xs, ys), auc_rank(xs, ys)), "one cluster: the resample is the sample")
    check(cluster_boot([1.0, 2.0], [True, True], [0, 1], 20, 7) is None, "one class has no interval")
    check(cluster_boot([0.9, 0.8, 0.2, 0.1], [True, True, False, False], [0, 0, 1, 1], 50, 7) == (1.0, 1.0), "separable: every resample that has both classes has AUC 1")
    qs = []
    real_pct = np.percentile
    try:
        np.percentile = lambda a, q: qs.append(q) or real_pct(a, q)
        cluster_boot([0.9, 0.8, 0.2, 0.1], [True, True, False, False], [0, 0, 1, 1], 20, 7)
    finally:
        np.percentile = real_pct
    check(qs == [2.5, 97.5], qs)                                                                                              # a 95% interval
    # summarize: six baskets of age 180, three events; a seventh row of another age is left out
    def row(age, x, y, leg="A", era="early", src="f", doc="d1"):
        return (age, x, y, leg, era, src, doc)
    rows = [row(180, 0.9, 1, doc="d1"), row(180, 0.8, 1, doc="d2"), row(180, 0.7, 0, doc="d3"), row(180, 0.3, 0, leg="B", era="mid", src="c", doc="d4"), row(180, 0.2, 0, leg="B", era="mid", src="c", doc="d5"),
            row(180, 0.95, 1, leg="B", era="mid", src="c", doc="d6"), row(365, 0.1, 1, doc="d7")]
    s = summarize(rows, 180, boot=100, min_leg_rows=2)
    check(s["n"] == 6 and s["events"] == 3 and s["clusters"] == 6 and s["auc"] == 1.0 and s["ci"] == (1.0, 1.0), s)
    check(s["path_clusters"] == 2 and s["ci_path"] == (1.0, 1.0), (s["path_clusters"], s["ci_path"]))                              # the pairs A/early and B/mid; every resample of them separates the classes
    check(s["eras"]["early"] == {"n": 3, "events": 2, "auc": 1.0} and s["eras"]["mid"] == {"n": 3, "events": 1, "auc": 1.0} and s["srcs"]["f"]["n"] == 3 and s["srcs"]["c"]["events"] == 1, s)
    check(set(s["legs"]) == {"A", "B"} and summarize(rows, 180, boot=10, min_leg_rows=4)["legs"] == {}, "pairs need enough baskets")
    check(s["thr"] == {"flagged": 3, "precision": 1.0, "recall": 1.0, "base": 0.5}, s["thr"])                              # x >= 0.75: 0.9, 0.8, 0.95 - all three events
    s2 = summarize(rows, 180, boot=10, min_leg_rows=2, threshold=0.5)
    check(s2["thr"]["flagged"] == 4 and abs(s2["thr"]["precision"] - 0.75) < 1e-12 and s2["thr"]["recall"] == 1.0, s2["thr"])
    e = summarize(rows, 90, boot=10)
    check(e["n"] == 0 and e["auc"] is None and e["ci"] is None and e["thr"] == {"flagged": 0, "precision": None, "recall": None, "base": None} and e["legs"] == {}, e)
    r3 = [row(180, 0.75, 1, doc="a"), row(180, 0.74, 0, doc="b")]
    check(summarize(r3, 180, boot=10)["thr"] == {"flagged": 1, "precision": 1.0, "recall": 1.0, "base": 0.5}, "x exactly at the threshold is flagged")
    r4 = [row(180, 0.5, 1, leg="P", doc="a"), row(180, 0.5, 0, leg="P", doc="b"), row(180, 0.9, 1, leg="R", doc="c"), row(180, 0.6, 1, leg="R", doc="d"), row(180, 0.5, 0, leg="R", doc="e"), row(180, 0.7, 0, leg="R", doc="f")]
    check("  by pair      : 2 pairs with both classes and at least 2 baskets; AUC from 0.500 to 0.750; below 0.5: 0 []" in render(r4, 6, boot=10, ages=(180,), min_leg_rows=2).splitlines(), "a pair at exactly 0.5 and one at 0.75 are not below 0.5")
    # a pair whose AUC is below 0.5 is counted
    rows2 = rows + [row(180, 0.1, 1, leg="C", doc="d8"), row(180, 0.9, 0, leg="C", doc="d9")]
    txt = render(rows2, 9, now="2026-10-13 00:00", boot=20, ages=(180,), min_leg_rows=2)
    lines = txt.splitlines()
    check(lines[0].endswith("2026-10-13 00:00)") and "ПРОИСХОЖДЕНИЕ:" in lines[1] and "9 documents, 9 rows" in lines, lines[:6])
    check(any(x.startswith("AGE 180 days: 8 baskets, 4 events (50%), 8 clusters (documents)  AUC 0.656  95% interval by document [") and "; by price path (pair x era, 3 clusters) [" in x for x in lines), [x for x in lines if x.startswith("AGE")])      # 10.5 of 16 pairs; paths A/early, B/mid, C/early
    check("  by era half  : early n 5 events 3 AUC 0.417; mid n 3 events 1 AUC 1.000" in lines and "  by source    : c_ n 3 events 1 AUC 1.000; f_ n 5 events 3 AUC 0.417" in lines, [x for x in lines if "by era" in x or "by source" in x])
    check("  by pair      : 3 pairs with both classes and at least 2 baskets; AUC from 0.000 to 1.000; below 0.5: 1 ['C']" in lines, [x for x in lines if "by pair" in x])
    check("  threshold x >= 0.75 (fixed in advance): flagged 4, precision 0.750 against the base rate 0.500, recall 0.750" in lines, [x for x in lines if "threshold" in x])
    check("  by pair      : 0 pairs with both classes and at least 30 baskets; AUC from - to -; below 0.5: 0 []" in render(rows2, 9, boot=10, ages=(180,)).splitlines(), "the default minimum of baskets per pair")
    # cohort rows of a document through the census reader (replaced by a fake: the baskets are hand-made)
    DAY = C.DAY

    def bk(closed, life, further_closed):
        t0 = 1.0e9
        series = [(t0 + d * DAY, -10.0 - d) for d in range(0, int(life) + 1)]
        return {"leg": "", "era": "mid", "dir": 1, "levels": 5, "t0": t0, "t1": t0 + life * DAY, "closed": closed, "profit": -50.0 if closed else None, "life": float(life), "series": series,
                "end": (None if closed else series[-1][1]), "tape_end": t0 + 1000 * DAY}
    saved = C.baskets_of
    try:
        C.baskets_of = lambda doc, leg="", era="", min_age=None: [bk(True, 200, True), bk(False, 700, False), bk(True, 50, True)]
        cr = cohort_rows({}, "AAAAAA", "mid", "f", "doc1", ages=(100, 300), horizon=365)
    finally:
        C.baskets_of = saved
    # age 100: alive = life >= 100 -> the 200-day (closed 100 days later: y 0) and the 700-day (y 1); x = floating / worst at the age: floating -110, worst -110 -> 1.0
    # age 300: alive = the 700-day basket only (y 1)
    check(len(cr) == 3 and [(r[AGE], r[Y], r[LEG], r[ERA], r[SRC], r[DOC]) for r in cr] == [(100, 0, "AAAAAA", "mid", "f", "doc1"), (100, 1, "AAAAAA", "mid", "f", "doc1"), (300, 1, "AAAAAA", "mid", "f", "doc1")]
          and all(abs(r[X] - 1.0) < 1e-12 for r in cr), cr)
    # collect: f_ and c_ documents only; the era comes from the window
    files = ["AAAAAA_f_0000000a_2010-05-20_2014-12-01.json.gz", "AAAAAA_k08_0000000b_2015-01-20_2022-05-01.json.gz", "AAAAAA_c_0000000c_2015-01-20_2022-05-01.json.gz"]
    seen = []
    try:
        C.baskets_of = lambda doc, leg="", era="", min_age=None: [dict(bk(False, 700, False), era=era)]      # the era the collector passes is the era the row gets
        cr2, n = collect(files, "P", reader=lambda p: {}, log=seen.append, ages=(100,))
    finally:
        C.baskets_of = saved
    check(n == 2 and [(r[ERA], r[SRC], r[DOC]) for r in cr2] == [("early", "f", files[0]), ("mid", "c", files[2])] and len(seen) == 1 and "0 of 3 documents" in seen[0], (n, cr2, seen))
    many = ["AAAAAA_f_%08x_2010-05-20_2014-12-01.json.gz" % i for i in range(252)]
    seen2 = []
    try:
        C.baskets_of = lambda doc, leg="", era="", min_age=None: []
        collect(many, "P", reader=lambda p: {}, log=seen2.append)
    finally:
        C.baskets_of = saved
    check(len(seen2) == 2 and "0 of 252" in seen2[0] and "250 of 252" in seen2[1], seen2)
    a = build_parser().parse_args(["--report", "--write"])
    check(a.report and a.write and not build_parser().parse_args(["--report"]).write, "parser")
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        check(main([]) == 0, "help")
    check("usage:" in buf.getvalue(), "help text")
    print("t594_level_pool self-test: OK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", action="store_true", help="write docs/reports/T594_level_pool.txt")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        try:
            import psutil
            psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS)               # the engine runs beside this reader: do not take the disk from it
        except Exception:
            pass
        files = [f for f in sorted(os.listdir(G.POOL)) if G.FILE_RX.match(f)]
        rows, n = collect(files, G.POOL)
        txt = render(rows, n)
        print(txt)
        if a.write:
            with io.open(OUT, "w", encoding="utf-8", newline="") as f:
                f.write(txt)
            print("written:", os.path.relpath(OUT, ROOT))
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
