# -*- coding: utf-8 -*-
"""FREE THE DUKASCOPY HISTORY CACHE OF WHAT CAN BE REBUILT (T-485, 28.09.2026) - THE OPERATOR RUNS --apply.

WHY. D: holds 35 GB free, and the anchor history being downloaded for T-485 (five symbols, 2008-2022) needs about
20 GB for the monthly files and as much again for the merged windows the continuous runs read. The history cache
already carries ~71 GB that nothing needs to keep: the exact-window slices T-470 materialised for every yearly and
crisis run (the worker used to write each run's slice to disk, ~1.5 GB a year of ticks with its .npy sidecars),
and the 13-month merges its yearly prep glued. Every one of them is rebuilt from what STAYS:

  * the MONTHLY files - the download itself, never touched;
  * the LONG merged windows (from --keep-days, default 2000 days: the 7-year windows 2008-2015 and 2015-2022),
    signed or not - the tapes the continuous runs read;
  * every SIGNED merge of whole months (both dates on the 1st): its holes were asked from the feed twice, and that
    network work is what would be lost. Found on the first plan: the USDJPY 2008-2015 window is NOT signed (it
    holds the June 2009 hole the operator threw out), so the signed 2008-01..2009-06 merge is the only tape the
    2008 run can read, and a rule by length alone would have deleted it;
  * H1 bar files (small) and anything that does not look like a tick window of this cache.
What goes: the run slices (a date that is not a month's first - the 21-day grace, a crisis shift) with all their
side files, unsigned short merges, and every .npy sidecar (a pure read cache, rebuilt on demand).

WHAT IT DOES NOT DO. It never deletes on its own: without --apply it prints what would go and how much. Deleting
cache is the operator's decision (28.09: cache deletion is the operator's action, not the agent's); the command is
one line and the list is printed first. A file some process has open is skipped with a note, not forced.

    python -X utf8 scripts/duka_cache_prune.py                  # the plan: what goes, what stays, GB
    python -X utf8 scripts/duka_cache_prune.py --apply          # the operator's command
    python -X utf8 scripts/duka_cache_prune.py --self-test
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import os
import re
import sys

CACHE = r"<DATA>\tick_cache_duka_hist"
KEEP_DAYS = 2000
_WIN = re.compile(r"^([A-Z]{6})_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_([0-9a-f]+)\.parquet(.*)$")


def classify(name: str, keep_days: int = KEEP_DAYS, signed: frozenset = frozenset()) -> tuple:
    """(kind, window key) of a cache file name. kind: 'monthly' | 'long' | 'signed merge' | 'sidecar' |
    'regenerable' | 'other'. The window key groups a parquet with its side files; `signed` holds the keys whose
    quality report carries the verified stamp."""
    m = _WIN.match(name)
    if not m:
        return "other", None
    sym, a, b, h, tail = m.groups()
    d0, d1 = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    days = (d1 - d0).days
    key = "%s_%s_%s_%s.parquet" % (sym, a, b, h)
    whole = d0.day == 1 and d1.day == 1
    if whole and days <= 31:
        return "monthly", key
    if tail.endswith(".npy"):
        return "sidecar", key
    if days >= keep_days:
        return "long", key
    if whole and key in signed:
        return "signed merge", key
    return "regenerable", key


def signed_keys(cache: str) -> frozenset:
    import json
    out = set()
    for f in os.listdir(cache):
        if not f.endswith(".parquet.quality.json"):
            continue
        try:
            with open(os.path.join(cache, f), encoding="utf-8") as fh:
                if json.load(fh).get("verified"):
                    out.add(f[:-len(".quality.json")])
        except (OSError, ValueError):
            continue
    return frozenset(out)


def plan(cache: str = CACHE, keep_days: int = KEEP_DAYS) -> dict:
    out = {"regenerable": [], "keep_bytes": collections.Counter(), "drop_bytes": collections.Counter()}
    signed = signed_keys(cache)
    for f in sorted(os.listdir(cache)):
        p = os.path.join(cache, f)
        if not os.path.isfile(p):
            continue
        kind, key = classify(f, keep_days, signed)
        sym = f[:6]
        sz = os.path.getsize(p)
        if kind in ("regenerable", "sidecar"):
            out["regenerable"].append((p, sz))
            out["drop_bytes"][sym] += sz
        else:
            out["keep_bytes"]["%s %s" % (sym, kind)] += sz
    return out


def apply(pl: dict) -> tuple:
    gone, skipped, freed = 0, [], 0
    for p, sz in pl["regenerable"]:
        try:
            os.remove(p)
            gone += 1
            freed += sz
        except OSError as e:                                   # open by a live process: skip, never force
            skipped.append("%s (%s)" % (os.path.basename(p), e.__class__.__name__))
    return gone, freed, skipped


def self_test() -> int:
    import tempfile
    assert classify("GBPCHF_2008-03-01_2008-04-01_731d45234fe2b83e.parquet")[0] == "monthly"
    assert classify("GBPCHF_2008-01-01_2015-01-01_56ec0c90b068a87d.parquet.quality.json")[0] == "long"
    assert classify("USDJPY_2016-01-01_2017-01-22_89e86726c624fb20.parquet.ask.npy")[0] == "sidecar"
    assert classify("GBPCHF_2011-08-01_2011-12-22_7dbfca739479c31f.parquet")[0] == "regenerable"
    # a signed merge of whole months stays (the 2008 USDJPY tape), the same merge unsigned goes
    k = "USDJPY_2008-01-01_2009-06-01_c37425bd6c3f94ff.parquet"
    assert classify(k, signed=frozenset({k}))[0] == "signed merge"
    assert classify(k + ".quality.json", signed=frozenset({k}))[0] == "signed merge"
    assert classify(k)[0] == "regenerable"
    assert classify("USDJPY_H1_2015-01-15_2015-04-23_3198e76c55420d35_rates.parquet")[0] == "other"
    # a slice and its sidecars share one key; a month that starts mid-month is not a monthly download file
    assert classify("USDJPY_2016-01-01_2017-01-22_89e86726c624fb20.parquet.bid.npy")[1] == \
        classify("USDJPY_2016-01-01_2017-01-22_89e86726c624fb20.parquet")[1]
    assert classify("GBPCHF_2008-07-21_2008-08-20_09d41d53eb44710c.parquet")[0] == "regenerable"
    d = tempfile.mkdtemp(prefix="duka_prune_")
    names = ["EURCAD_2015-03-01_2015-04-01_aa.parquet", "EURCAD_2015-03-01_2015-04-01_aa.parquet.quality.json",
             "EURCAD_2008-01-01_2015-03-01_bb.parquet", "EURCAD_2010-01-01_2011-01-22_cc.parquet",
             "EURCAD_2010-01-01_2011-01-22_cc.parquet.times.npy", "EURCAD_H1_2010-01-01_2011-01-01_dd_rates.parquet",
             "EURCAD_2009-12-01_2011-02-01_ee.parquet", "EURCAD_2009-12-01_2011-02-01_ee.parquet.quality.json"]
    for n in names:
        with open(os.path.join(d, n), "wb") as f:
            f.write(b"x" * 10)
    with open(os.path.join(d, "EURCAD_2009-12-01_2011-02-01_ee.parquet.quality.json"), "w", encoding="utf-8") as f:
        f.write('{"verified": true}')
    pl = plan(d)
    assert sorted(os.path.basename(p) for p, _ in pl["regenerable"]) == [
        "EURCAD_2010-01-01_2011-01-22_cc.parquet", "EURCAD_2010-01-01_2011-01-22_cc.parquet.times.npy"], pl
    gone, freed, skipped = apply(pl)
    assert gone == 2 and freed == 20 and not skipped
    assert sorted(os.listdir(d)) == sorted(n for n in names if "_cc." not in n)
    print("duka_cache_prune self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cache", default=CACHE)
    ap.add_argument("--keep-days", type=int, default=KEEP_DAYS)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    pl = plan(a.cache, a.keep_days)
    gb = 2.0 ** 30
    print("ОСТАЁТСЯ:")
    for k, v in sorted(pl["keep_bytes"].items()):
        print("  %-18s %7.1f ГБ" % (k, v / gb))
    print("УХОДИТ (пересобирается из месячных файлов и длинных подписанных склеек):")
    for k, v in sorted(pl["drop_bytes"].items()):
        print("  %-18s %7.1f ГБ" % (k, v / gb))
    print("  итого %d файлов, %.1f ГБ" % (len(pl["regenerable"]), sum(sz for _p, sz in pl["regenerable"]) / gb))
    if not a.apply:
        print("(план; удаляет только --apply, и это команда оператора)")
        return 0
    gone, freed, skipped = apply(pl)
    print("удалено %d файлов, освобождено %.1f ГБ%s" % (gone, freed / gb,
                                                        ("; пропущено %d (открыты): %s" % (len(skipped), ", ".join(skipped[:5])))
                                                        if skipped else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
