# -*- coding: utf-8 -*-
"""T-485 item 2b: a price sanity screen of the downloaded Dukascopy months, BEFORE they are glued, signed and run.

Why it exists: the cloud review rv-shared-4 H1 (30.09, reproduced here) found that fetch_dukascopy_ticks.decode_hour takes a NON-EMPTY body
that is not valid LZMA (a truncated stream, an HTML or proxy page) for an uncompressed hour and parses it as 20-byte tick records: the ticks
come out with absurd prices and nothing downstream (the T-470 hole check) looks at prices. The screen reads only parquet METADATA (the
min/max statistics of the bid and ask columns of every row group): no data pages, so it takes seconds for the whole cache and does not
compete with the downloads or the engine for the disk.

A monthly file is flagged when: a price column has no statistics (cannot be judged); a price is <= 0; ask or bid max/min inside ONE month
exceeds --ratio (default 1.6: the biggest single-month move in this corpus, the SNB day in January 2015, is about 1.45); or the month's
price level is further than a factor of --level (default 2.5) from the median level of the same symbol over all its months.

    python -X utf8 scripts/duka_price_sanity.py                     # the default cache, all symbols; exit 1 when anything is flagged
    python -X utf8 scripts/duka_price_sanity.py --symbols NZDCHF --write docs/reports/T485_duka_price_sanity.txt
    python -X utf8 scripts/duka_price_sanity.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import os
import re
import statistics
import sys
import tempfile

CACHE = r"<DATA>\tick_cache_duka_hist"
_MONTH = re.compile(r"^([A-Z]{6})_(\d{4})-(\d{2})-01_(\d{4})-(\d{2})-01_[0-9a-f]{16}\.parquet$")


def file_stats(path: str) -> dict:
    """{'rows', 'bid': (min, max) | None, 'ask': (min, max) | None} from the row-group statistics only."""
    import pyarrow.parquet as pq
    md = pq.ParquetFile(path).metadata
    names = [md.schema.column(j).name for j in range(md.num_columns)]
    out = {"rows": md.num_rows, "bid": None, "ask": None}
    for col in ("bid", "ask"):
        if col not in names:
            continue
        j = names.index(col)
        lo, hi, ok = None, None, md.num_row_groups > 0
        for i in range(md.num_row_groups):
            st = md.row_group(i).column(j).statistics
            if st is None or not st.has_min_max:
                ok = False
                break
            lo = st.min if lo is None else min(lo, st.min)
            hi = st.max if hi is None else max(hi, st.max)
        out[col] = (float(lo), float(hi)) if ok and lo is not None else None
    return out


def screen(files: list, ratio: float = 1.6, level: float = 2.5) -> list:
    """files: [(symbol, 'YYYY-MM', stats dict, name, span in months)] -> [(name, reason)]. Pure arithmetic over the statistics.
    The one-month range limit applies to single-month files only: a multi-year window (the older T-470 slices live in the same directory)
    has a wide range by nature and is judged by positivity and level alone."""
    flags = []
    mids: dict = {}
    for sym, ym, st, name, span in files:
        if span == 1 and st["bid"] and st["ask"]:
            mids.setdefault(sym, []).append((st["bid"][0] + st["ask"][1]) / 2.0)
    med = {s: statistics.median(v) for s, v in mids.items() if v}
    for sym, ym, st, name, span in files:
        if st["rows"] == 0:
            flags.append((name, "no rows"))
            continue
        for col in ("bid", "ask"):
            if st[col] is None:
                flags.append((name, "%s has no min/max statistics (cannot be judged)" % col))
                continue
            lo, hi = st[col]
            if lo <= 0:
                flags.append((name, "%s min %.6g <= 0" % (col, lo)))
            elif span == 1 and hi / lo > ratio:
                flags.append((name, "%s max/min %.3f over one month (limit %.2f): %.6g .. %.6g" % (col, hi / lo, ratio, lo, hi)))
        if span == 1 and st["bid"] and st["ask"] and sym in med and med[sym] > 0:
            m = (st["bid"][0] + st["ask"][1]) / 2.0
            f = max(m / med[sym], med[sym] / m) if m > 0 else float("inf")
            if f > level:
                flags.append((name, "level %.6g is %.2fx away from the symbol's median level %.6g" % (m, f, med[sym])))
    return flags


def scan(cache: str, symbols=None, ratio: float = 1.6, level: float = 2.5) -> tuple:
    files = []
    for p in sorted(glob.glob(os.path.join(cache, "*.parquet"))):
        m = _MONTH.match(os.path.basename(p))
        if not m or (symbols and m.group(1) not in symbols):
            continue
        span = (int(m.group(4)) - int(m.group(2))) * 12 + int(m.group(5)) - int(m.group(3))
        files.append((m.group(1), "%s-%s" % (m.group(2), m.group(3)), file_stats(p), os.path.basename(p), span))
    return files, screen(files, ratio, level)


def self_test() -> int:
    import pyarrow as pa
    import pyarrow.parquet as pq
    d = tempfile.mkdtemp(prefix="duka_sanity_")

    def put(sym, ym, bids, asks, name_suffix="0123456789abcdef"):
        y, m = ym
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        p = os.path.join(d, "%s_%04d-%02d-01_%04d-%02d-01_%s.parquet" % (sym, y, m, ny, nm, name_suffix))
        t = pa.table({"time": pa.array([0] * len(bids), pa.int64()), "bid": pa.array(bids, pa.float64()), "ask": pa.array(asks, pa.float64())})
        pq.write_table(t, p, row_group_size=2)
        return p

    for m in range(1, 7):                                            # six clean months around 1.10 with a 3 percent range
        put("EURUSD", (2020, m), [1.10, 1.12, 1.11, 1.13], [1.1002, 1.1202, 1.1102, 1.1302])
    put("EURUSD", (2020, 7), [1.10, 11012.0, 1.11, 1.13], [1.1002, 11013.0, 1.1102, 1.1302])   # garbage ticks: absurd price inside one month
    put("EURUSD", (2020, 8), [0.0, 1.12], [0.0002, 1.1202])                                     # a zero price
    put("EURUSD", (2020, 9), [9.5, 9.6, 9.55, 9.6], [9.5002, 9.6002, 9.5502, 9.6002])          # the whole month on another level (factor 8.7)
    wide = os.path.join(d, "EURUSD_2008-01-01_2015-01-01_0123456789abcdef.parquet")
    pq.write_table(pa.table({"time": pa.array([0, 0], pa.int64()), "bid": pa.array([1.1, 2.3]), "ask": pa.array([1.1002, 2.3002])}), wide)
    files, flags = scan(d)
    assert not any("2008-01-01" in n for n, _ in flags), flags      # a seven-year window is wide by nature
    bad = sorted({n.split("_")[1] for n, _ in flags})
    assert bad == ["2020-07-01", "2020-08-01", "2020-09-01"], bad
    assert not any("2020-0" + str(k) in n for k in range(1, 7) for n, _ in flags), flags
    none = scan(d, symbols={"GBPUSD"})
    assert none == ([], []), none
    # a file without statistics is reported, not silently passed
    p = put("EURUSD", (2020, 10), [1.1, 1.2], [1.1002, 1.2002])
    pq.write_table(pa.table({"time": pa.array([0, 0], pa.int64()), "bid": pa.array([1.1, 1.2]), "ask": pa.array([1.1002, 1.2002])}), p, write_statistics=False)
    flags2 = scan(d)[1]
    assert any("2020-10-01" in n and "statistics" in why for n, why in flags2), flags2
    print("duka_price_sanity self-test ok: garbage month, zero price, wrong level, missing statistics, symbol filter")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cache", default=CACHE)
    ap.add_argument("--symbols", default="", help="comma list; default all")
    ap.add_argument("--ratio", type=float, default=1.6)
    ap.add_argument("--level", type=float, default=2.5)
    ap.add_argument("--write", default="", help="also write the report to this path (with a provenance stamp)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    syms = {s.strip().upper() for s in a.symbols.split(",") if s.strip()} or None
    files, flags = scan(a.cache, syms, a.ratio, a.level)
    by_sym: dict = {}
    for sym, ym, st, name, span in files:
        if span == 1:
            by_sym[sym] = by_sym.get(sym, 0) + 1
    L = ["PRICE SANITY OF THE DOWNLOADED DUKASCOPY MONTHS (T-485 item 2b)",
         "ПРОИСХОЖДЕНИЕ: scripts/duka_price_sanity.py, %s, кэш %s, файлов %d (метаданные parquet, без чтения данных), порог размаха %.2f, порог уровня %.2f"
         % (dt.datetime.now().strftime("%Y-%m-%d %H:%M"), a.cache, len(files), a.ratio, a.level), ""]
    L.append("single-month files per symbol: " + ", ".join("%s %d" % kv for kv in sorted(by_sym.items())) + "; multi-month windows screened for positivity only")
    L.append("")
    if flags:
        L.append("FLAGGED %d:" % len(flags))
        for name, why in flags:
            L.append("  %s: %s" % (name, why))
    else:
        L.append("nothing flagged: every month has a positive price, a one-month range under %.2fx and a level within %.2fx of its symbol's median" % (a.ratio, a.level))
    text = "\n".join(L) + "\n"
    print(text)
    if a.write:
        with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return 1 if flags else 0


if __name__ == "__main__":
    sys.exit(main())
