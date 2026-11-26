# -*- coding: utf-8 -*-
"""T-506, SECOND HALF: the exposure recount - ten defect x module pairs of the census, each one MEASURED.

The census (scripts/defect_exposure.py, docs/reports/defect_exposure.txt) lists CANDIDATES. This instrument takes ten
pairs from the top of its queue (ordered by live published lines; money numbers and verdicts only; H1 flags_for, H5
verdict_table, H3 corpus_costs and H10 t215_passport_batch were measured by hand before and are skipped) and, for each,
runs the SMALLEST measurement that separates "affected" from "not affected":

  P1  rv-bridge-3 F3   study.py resume keyed by the card file name only      footprint count on card headers
  P2  rv-tests-4 ...   the t215_* family: the [us] tape, the t173 arms.json    parquet schema census, catalog presence
  P3  rv-bridge-3 F1   tick_cache: loader serves the widest window, the gate the smallest   gap lists of nested windows
  P4  rv-shared-1 H2   t215_realmoney: a pad that fails to load becomes 0.0   manifest pad census
  P5  rv-shared-1 H3   t215_realmoney: resume by arm name, manifest rewritten  card header against manifest
  P6  rv-shared-1 H4   t260_daily_runner --report ignores profile and months  report header against catalog sizes
  P7  rv-shared-1 H10  t399_gross_summary: the last month leaves the half-B floor  old and fixed window, same legs
  P8  rv-shared-1 H9   t399_gross_summary: one-sided significance printed as "works"  published branch, both rules
  P9  rv-shared-3 H3   t215_plank: the last catalog in glob order, not the champion's  catalog groups against the registry
  P10 rv-shared-2 F01  t379_resolution_sweep: reach() models tier 1 only      old arms, tier-1 reach against engine reach

Every number of the report is produced by this file. A probe is a pure function of explicit inputs (the self-test feeds
synthetic ones, edges included); the runner reads the repository. A pair that the stored documents cannot answer is
labelled NOT MEASURABLE and carries the exact plan that would answer it.

    python -X utf8 scripts/t506_exposure_recount.py --run --write docs/reports/T506_exposure_recount.txt
    python -X utf8 scripts/t506_exposure_recount.py --run --pairs P1,P3 --write <partial path>
    python -X utf8 scripts/t506_exposure_recount.py --self-test
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "scripts")]

PAIR_IDS = ["P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9", "P10"]
LABELS = ("NOT AFFECTED", "AFFECTED", "NOT MEASURABLE")
#: the numbers of the predictions, exactly as PAIRS[...]["predict"] states them (the self-test compares the texts with these constants)
BAND_P1_LITERAL_MAX = 3
BAND_P1_NAMED = (40, 120)
P2_MIN_TICK_FILES = 100
BAND_P3_WINDOWS = (49, 90)
BAND_P3_PAIRS = (25, 60)
P6_REPORTS = 8
P6_WITHIN_PCT = 2.0
BAND_P7_CHANGED_LINES = (3, 25)
P7_LEG_SHARE = 4
BAND_P9_MULTI = (1, 3)
P10_EXACT = 3


def in_band(x, lo, hi) -> bool:
    """lo <= x <= hi, both ends inside."""
    return lo <= x <= hi

# ------------------------------------------------------------------------------------------------ study card headers (P1, P5, P6)
HEAD_BYTES = 4096
_STUDY_OPEN = re.compile(r'^\s*\{\s*"study"')
_PAYLOAD_AT = re.compile(r',\s*"payload"\s*:')
DAY_KEY = re.compile(r"^d(\d{4})(\d{2})(\d{2})$")
HEX_KEY = re.compile(r"^[A-Za-z]{0,3}_?[0-9a-f]{8,}$")
#: worker flags that a study driver sets PER ARM on purpose: the leverage of the real-money arm and the sweep arm's ledger flag
DESIGNED_FLAGS = ("--account-leverage", "--use-ledger-sweep")
CLUSTER_GAP_S = 12 * 3600
#: python_bridge/study.py got its input fingerprint in commit 6c7ba2aa (T-504), 2026-09-30 21:25:26 +0300
FIX_STUDY_EPOCH = int(dt.datetime(2026, 9, 30, 21, 25, 26, tzinfo=dt.timezone(dt.timedelta(hours=3))).timestamp())


def read_head(path: str, n: int = HEAD_BYTES) -> str:
    """The first n bytes of a plain or gzip JSON file, decoded; the cut may fall inside a character."""
    if path.endswith(".gz"):
        with gzip.open(path, "rb") as f:
            raw = f.read(n)
    else:
        with open(path, "rb") as f:
            raw = f.read(n)
    return raw.decode("utf-8", "replace")


def parse_study_header(head: str):
    """None = not a study card; {'bad': True} = a study card whose header does not parse inside the bytes read;
    else {study, key, symbol, window, flags}. The cut is the comma before the "payload" member, so compact and
    spaced JSON both work and a card without worker_flags (twin cards) reads flags=None."""
    if not _STUDY_OPEN.match(head):
        return None
    m = _PAYLOAD_AT.search(head)
    if not m:
        return {"bad": True}
    try:
        hd = json.loads(head[:m.start()] + "}")
    except ValueError:
        return {"bad": True}
    return {"study": hd.get("study"), "key": hd.get("key"), "symbol": hd.get("symbol"),
            "window": hd.get("window"), "flags": hd.get("worker_flags")}


def build_study_index(catalog_root: str, cache_path: str = "", log=None) -> list:
    """One record per study-format card of every catalog directory (symbolic links - the archive mounts - are skipped):
    {cat, file, mtime, size, study, key, symbol, window, flags} or {cat, file, bad: True}. Reads the first
    HEAD_BYTES of each file only. When cache_path is given the index is written there (JSON lines)."""
    rows = []
    for d in sorted(os.listdir(catalog_root)):
        p = os.path.join(catalog_root, d)
        if os.path.islink(p) or not os.path.isdir(p):
            continue
        try:
            names = sorted(os.listdir(p))
        except OSError:
            continue
        for nm in names:
            if not (nm.endswith(".json") or nm.endswith(".json.gz")):
                continue
            fp = os.path.join(p, nm)
            try:
                st = os.stat(fp)
                hd = parse_study_header(read_head(fp))
            except (OSError, EOFError, ValueError):
                continue
            if hd is None:
                continue
            if hd.get("bad"):
                rows.append({"cat": d, "file": nm, "bad": True})
                continue
            rec = {"cat": d, "file": nm, "mtime": int(st.st_mtime), "size": st.st_size}
            rec.update(hd)
            rows.append(rec)
        if log:
            log("index: %s %d" % (d, len(rows)))
    if cache_path:
        with io.open(cache_path, "w", encoding="utf-8", newline="\n") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return rows


def load_index(path: str) -> list:
    with io.open(path, encoding="utf-8") as f:
        return [json.loads(ln) for ln in f if ln.strip()]


def key_shape(key) -> str:
    k = str(key)
    if DAY_KEY.match(k):
        return "day"
    if HEX_KEY.match(k):
        return "hex"
    return "named"


def is_day_catalog(rows: list) -> bool:
    """A catalog of per-start day cards: at least 90 percent of its keys read d<YYYYMMDD>."""
    n = len(rows)
    return n > 0 and 10 * sum(1 for r in rows if DAY_KEY.match(str(r.get("key")))) >= 9 * n


def flag_map(flags) -> dict:
    """['--a', '1', '--b'] -> {'--a': ('1',), '--b': ()}; a token before the first flag is ignored."""
    out, cur = {}, None
    for t in (flags or []):
        t = str(t)
        if t.startswith("--"):
            cur = t
            out.setdefault(cur, ())
        elif cur is not None:
            out[cur] = out[cur] + (t,)
    return out


def flag_diff(a, b) -> set:
    """The names of the flags whose values differ between two worker-flag lists, or that only one list carries."""
    ma, mb = flag_map(a), flag_map(b)
    return {k for k in set(ma) | set(mb) if ma.get(k) != mb.get(k)}


def _key_date_iso(key: str):
    m = DAY_KEY.match(str(key))
    return "%s-%s-%s" % m.groups() if m else None


def study_footprint(rows: list, fix_epoch: int = FIX_STUDY_EPOCH) -> dict:
    """P1: what the card-name-only resume (study.py before T-504) would leave visible in the cards themselves.

    Visible parts: (a) a day catalog whose card carries a window start different from the date in its key; (b) a catalog
    that is not a day catalog and holds, for ONE symbol, two window starts, or two worker-flag lists that differ in
    more than the arm knobs on purpose (DESIGNED_FLAGS). The window END is counted but is not a footprint (the dispatcher
    clamps it to the cache edge per job). Invisible part: the config is not stored on a study card, so a changed config
    under an unchanged key is visible only through the key shape (named keys) and the write date (before or after the fix)."""
    good = [r for r in rows if not r.get("bad")]
    cats = collections.defaultdict(list)
    for r in good:
        cats[r["cat"]].append(r)
    out = {"cards": len(good), "bad": len(rows) - len(good), "catalogs": len(cats),
           "day_catalogs": 0, "day_cards": 0, "day_start_mismatch_cards": 0, "day_start_mismatch_catalogs": [],
           "other_catalogs": 0, "other_cards": 0, "mixed_start_catalogs": [], "mixed_end_catalogs": [],
           "flags_differ_catalogs": [], "flags_designed_only_catalogs": 0, "flags_unexplained_catalogs": [],
           "named_key_catalogs": 0, "named_key_cards": 0, "named_pre_fix": 0, "named_post_fix": 0,
           "multi_cluster_catalogs": [], "named_families": collections.Counter()}
    for c, rs in sorted(cats.items()):
        if is_day_catalog(rs):
            out["day_catalogs"] += 1
            out["day_cards"] += len(rs)
            bad_n = sum(1 for r in rs if _key_date_iso(r.get("key")) and (r.get("window") or [None])[0] != _key_date_iso(r.get("key")))
            if bad_n:
                out["day_start_mismatch_cards"] += bad_n
                out["day_start_mismatch_catalogs"].append(c)
            continue
        out["other_catalogs"] += 1
        out["other_cards"] += len(rs)
        by_sym = collections.defaultdict(list)
        for r in rs:
            by_sym[r.get("symbol")].append(r)
        mixed_s = mixed_e = flags_differ = flags_unexpl = False
        for g in by_sym.values():
            if len({tuple(x["window"])[0] for x in g if x.get("window")}) > 1:
                mixed_s = True
            if len({tuple(x["window"])[1] for x in g if x.get("window")}) > 1:
                mixed_e = True
            first = g[0].get("flags")
            for x in g[1:]:
                d = flag_diff(first, x.get("flags"))
                if d:
                    flags_differ = True
                    if d - set(DESIGNED_FLAGS):
                        flags_unexpl = True
        if mixed_s:
            out["mixed_start_catalogs"].append(c)
        if mixed_e:
            out["mixed_end_catalogs"].append(c)
        if flags_differ:
            out["flags_differ_catalogs"].append(c)
            if flags_unexpl:
                out["flags_unexplained_catalogs"].append(c)
            else:
                out["flags_designed_only_catalogs"] += 1
        if any(key_shape(r.get("key")) == "named" for r in rs):
            out["named_key_catalogs"] += 1
            out["named_key_cards"] += len(rs)
            fam = re.sub(r"__p[0-9a-f]+$", "", re.sub(r"_[A-Z]{6}(?=_|$).*", "", c))
            out["named_families"][fam] += len(rs)
            for r in rs:
                if r.get("mtime", 0) < fix_epoch:
                    out["named_pre_fix"] += 1
                else:
                    out["named_post_fix"] += 1
            ts = sorted(r.get("mtime", 0) for r in rs)
            if any(b - a > CLUSTER_GAP_S for a, b in zip(ts, ts[1:])):
                out["multi_cluster_catalogs"].append(c)
    return out


# ------------------------------------------------------------------------------------------------ P2: tape time types, catalog presence
def tick_time_types(dirs: list, schema_of=None) -> dict:
    """Census of the type of the 'time' column over the tick parquet files (names without _rates) of the given
    directories, subdirectories included. {'types': Counter, 'unreadable': [paths], 'files': n}."""
    if schema_of is None:
        import pyarrow.parquet as pq

        def schema_of(p):
            sch = pq.read_schema(p)
            return str(sch.field("time").type)
    types, bad, n = collections.Counter(), [], 0
    for d in dirs:
        for dp, _dn, fns in os.walk(d):
            for fn in sorted(fns):
                if not fn.endswith(".parquet") or "_rates" in fn:
                    continue
                n += 1
                p = os.path.join(dp, fn)
                try:
                    types[schema_of(p)] += 1
                except Exception:                                    # noqa: BLE001 - a damaged file is counted, not fatal
                    bad.append(p)
    return {"types": types, "unreadable": bad, "files": n}


def catalogs_present(catalog_root: str, names: list) -> dict:
    return {n: os.path.isdir(os.path.join(catalog_root, n)) for n in names}


# ------------------------------------------------------------------------------------------------ P3: nested tick-cache windows
CACHE_NAME = re.compile(r"^(.+)_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_[0-9a-f]{16}\.parquet$")


def _iso(s) -> dt.datetime:
    return dt.datetime.fromisoformat(str(s)[:19])


def load_cache_windows(cache_dir: str) -> list:
    """Every tick window of a cache directory with a quality sidecar: {sym, d0, d1, name, gaps[(start, end)], verified}.
    Windows without a sidecar are listed with sidecar=False (the gate treats 'no report' as 'nothing detected yet')."""
    out = []
    if not os.path.isdir(cache_dir):
        return out
    for name in sorted(os.listdir(cache_dir)):
        m = CACHE_NAME.match(name)
        if not m:
            continue
        w = {"sym": m.group(1), "d0": dt.datetime.strptime(m.group(2), "%Y-%m-%d"),
             "d1": dt.datetime.strptime(m.group(3), "%Y-%m-%d"), "name": name, "gaps": [], "verified": False, "sidecar": False}
        qp = os.path.join(cache_dir, name + ".quality.json")
        if os.path.exists(qp):
            try:
                with io.open(qp, encoding="utf-8") as f:
                    q = json.load(f)
                w["sidecar"] = isinstance(q, dict)
                w["verified"] = bool(q.get("verified")) if isinstance(q, dict) else False
                for g in (q.get("gaps") or []) if isinstance(q, dict) else []:
                    w["gaps"].append((_iso(g.get("start")), _iso(g.get("end")), str(g.get("holiday") or "")))
            except (OSError, ValueError, TypeError):
                w["sidecar"] = False
        out.append(w)
    return out


def trustworthy(w: dict) -> bool:
    """tick_cache._window_is_trustworthy: a sidecar exists and the window is signed, or has no gap at all."""
    return bool(w["sidecar"]) and (bool(w["verified"]) or not w["gaps"])


def nested_pairs(wins: list) -> list:
    """(narrow, wide) for every two windows of one symbol where wide strictly contains narrow's span."""
    out = []
    for a in wins:
        for b in wins:
            if a is b or a["sym"] != b["sym"]:
                continue
            if b["d0"] <= a["d0"] and b["d1"] >= a["d1"] and (b["d0"], b["d1"]) != (a["d0"], a["d1"]):
                out.append((a, b))
    return out


def unlisted_gaps(narrow: dict, wide: dict) -> list:
    """Gaps of the wide window that overlap the narrow window's span and overlap NO gap listed in the narrow sidecar
    (the overlap test is strict on both ends, as tick_cache._covering_quality filters them).
    Each is (start, end, where, holiday): where = 'inside' when the whole gap lies within the narrow span, else 'boundary'
    (it crosses the narrow window's first or last day: the narrow ticks end there, so the narrow sidecar cannot see it);
    holiday = the label the wide sidecar gave the gap ('' when none)."""
    out = []
    for gs, ge, hol in wide["gaps"]:
        if not (ge > narrow["d0"] and gs < narrow["d1"]):
            continue
        if any(ne > gs and ns < ge for ns, ne, _h in narrow["gaps"]):
            continue
        where = "inside" if (gs >= narrow["d0"] and ge <= narrow["d1"]) else "boundary"
        out.append((gs, ge, where, hol))
    return out


def cache_census(wins: list) -> dict:
    """Counts over the nested pairs of one cache directory. The unlisted gaps are split by where they lie (inside the narrow
    span or crossing its boundary), by the holiday label of the wide sidecar, and by whether the wide window is the one the
    loader would pick (trustworthy: signed, or without a gap)."""
    pairs = nested_pairs([w for w in wins if w["sidecar"]])
    res = {"windows": len(wins), "with_sidecar": sum(1 for w in wins if w["sidecar"]),
           "symbols": len({w["sym"] for w in wins}), "pairs": len(pairs), "pairs_wide_trustworthy": 0,
           "unlisted_pairs": [], "unlisted_gaps": 0, "unlisted_signed": 0,
           "unlisted_inside": 0, "unlisted_inside_nonholiday": 0, "unlisted_boundary": 0,
           "danger_gaps": 0, "danger_pairs": []}
    for n, w in pairs:
        trust = trustworthy(w)
        if trust:
            res["pairs_wide_trustworthy"] += 1
        u = unlisted_gaps(n, w)
        if not u:
            continue
        res["unlisted_pairs"].append((n["name"], w["name"], len(u)))
        res["unlisted_gaps"] += len(u)
        if w["verified"]:
            res["unlisted_signed"] += len(u)
        dang = 0
        for _gs, _ge, where, hol in u:
            if where == "inside":
                res["unlisted_inside"] += 1
                if not hol:
                    res["unlisted_inside_nonholiday"] += 1
                    if trust:
                        dang += 1
            else:
                res["unlisted_boundary"] += 1
        if dang:
            res["danger_gaps"] += dang
            res["danger_pairs"].append((n["name"], w["name"], dang))
    return res


# ------------------------------------------------------------------------------------------------ P4 / P5: T215 manifests against cards
def expected_pad(man: dict):
    """The pad the real-money arm must carry (scripts/t215_realmoney.py:323-330, pad_pips, and the robo rule of plan()):
    robo = the slippage alone; cent or alfa = max(0, book spread - tape spread) + slippage, rounded to 2 decimals."""
    slip = float(man["slippage_pips"]) if man.get("slippage_pips") is not None else 0.3
    prof = man.get("profile") or ("alfa" if man.get("alfa_pips") is not None else "robo")
    if prof == "robo":
        return round(slip, 2)
    if man.get("alfa_pips") is None or man.get("tape_pips") is None:
        return None
    return round(max(0.0, float(man["alfa_pips"]) - float(man["tape_pips"])) + slip, 2)


def manifest_pad_problems(man: dict) -> list:
    """Codes of what is wrong with the pad record of one manifest (empty list = consistent)."""
    out = []
    pad = man.get("pad_pips")
    try:
        padf = float(pad)
    except (TypeError, ValueError):
        padf = None
    if padf is None or padf <= 0.0:
        out.append("pad_missing_or_nonpositive")
    arms = man.get("arms") or {}
    for name, cfg in sorted(arms.items()):
        v = (cfg or {}).get("spread_pad_pips")
        if name.startswith("realmoney"):
            try:
                same = padf is not None and abs(float(v) - padf) < 1e-9
            except (TypeError, ValueError):
                same = False
            if not same:
                out.append("arm_pad_mismatch:" + name)
        elif name == "control" and v not in (None, 0, 0.0):
            out.append("control_carries_pad")
    exp = expected_pad(man)
    if exp is None or padf is None or abs(exp - padf) > 0.011:
        out.append("pad_not_recomputable")
    return out


def arm_group(key: str) -> str:
    return "control" if str(key) == "control" else "realmoney"


def card_vs_manifest(row: dict, man: dict) -> list:
    """Codes of what a card header disagrees with in its catalog's manifest: window start, window end, reference
    deposit flag, account leverage flag of the arm's group."""
    out = []
    w = row.get("window") or [None, None]
    if man.get("date_from") is not None and w[0] != man["date_from"]:
        out.append("window_start")
    if man.get("date_to") is not None and w[1] != man["date_to"]:
        out.append("window_end")
    fm = flag_map(row.get("flags"))
    dep = fm.get("--reference-deposit")
    if man.get("deposit") is not None:
        if not dep or str(dep[0]) != str(int(float(man["deposit"]))):
            out.append("deposit_flag")
    lev = (man.get("leverage") or {}).get(arm_group(row.get("key")))
    if lev is not None:
        lv = fm.get("--account-leverage")
        if not lv or str(lv[0]) != str(int(float(lev))):
            out.append("leverage_flag")
    return out


T215_PREFIXES = ("T215_ROBO_", "T215_ROBOFAST_", "T215_REALMONEY_", "T215_CENT_")


def read_manifests(catalog_root: str, prefixes=T215_PREFIXES) -> dict:
    out = {}
    for d in sorted(os.listdir(catalog_root)):
        if not d.startswith(tuple(prefixes)) or "__p" not in d:
            continue
        mp = os.path.join(catalog_root, d, "manifest.json")
        if os.path.exists(mp):
            try:
                with io.open(mp, encoding="utf-8") as f:
                    out[d] = json.load(f)
            except (OSError, ValueError):
                out[d] = None
    return out


def manifests_census(mans: dict, rows: list) -> dict:
    """P4 and P5 together over the manifests of the T215 family and the index rows of the same catalogs."""
    by_cat = collections.defaultdict(list)
    for r in rows:
        if not r.get("bad") and r["cat"] in mans:
            by_cat[r["cat"]].append(r)
    res = {"manifests": len(mans), "unreadable": [c for c, m in mans.items() if not isinstance(m, dict)],
           "pad_problems": {}, "cards": 0, "card_problems": collections.Counter(), "card_problem_cards": [],
           "fingerprints_recorded": 0, "by_profile": collections.Counter()}
    for c, m in sorted(mans.items()):
        if not isinstance(m, dict):
            continue
        res["by_profile"][m.get("profile") or "none"] += 1
        pr = manifest_pad_problems(m)
        if pr:
            res["pad_problems"][c] = pr
        if m.get("fingerprints"):
            res["fingerprints_recorded"] += 1
        for r in by_cat.get(c, []):
            res["cards"] += 1
            cp = card_vs_manifest(r, m)
            for code in cp:
                res["card_problems"][code] += 1
            if cp:
                res["card_problem_cards"].append((c, r.get("key"), cp))
    return res


# ------------------------------------------------------------------------------------------------ P6: the t260 daily reports
_T260_HEAD = re.compile(r"T-260 п\.3\): ([A-Z]{6}), окно (\d+) мес")
_T260_STARTS = re.compile(r"посчитано стартов: (\d+)")
_T260_CAT = re.compile(r"^T260_(DAILY|ALFA|CENT)_([A-Z]{6})(?:_M(\d+))?(?:_MS[\d.]+)?(?:_TF\d+)?$")


def parse_t260_report(text: str):
    """{'sym', 'months', 'starts'} of a T260_daily_<SYM>.txt, None when the header does not read."""
    lines = text.split("\n")
    m = _T260_HEAD.search(lines[0]) if lines else None
    s = _T260_STARTS.search("\n".join(lines[:3]))
    if not m or not s:
        return None
    return {"sym": m.group(1), "months": int(m.group(2)), "starts": int(s.group(1))}


def t260_catalog_sizes(rows: list) -> dict:
    """{catalog name: number of cards} for the T260 catalogs of the index."""
    cnt = collections.Counter(r["cat"] for r in rows if not r.get("bad") and r["cat"].startswith("T260_"))
    return dict(cnt)


def classify_t260_report(rep: dict, sizes: dict) -> dict:
    """The data of `--report` was ALWAYS the robo 12-month catalog T260_DAILY_<SYM> (the defect: profile and months were
    set after the report returned). So a robo-named report is consistent when its header says 12 months and its start
    count does not exceed that catalog; the count of ANOTHER catalog (alfa, cent, other months) with a header that does
    not fit is the mislabel footprint."""
    sym = rep["sym"]
    home = "T260_DAILY_%s" % sym
    n_home = sizes.get(home)
    others = {c: v for c, v in sizes.items() if c != home and _T260_CAT.match(c) and _T260_CAT.match(c).group(2) == sym}
    out = {"sym": sym, "months": rep["months"], "starts": rep["starts"], "home_cards": n_home, "status": "consistent"}
    if n_home is None:
        out["status"] = "no_home_catalog"
    elif rep["months"] != 12:
        out["status"] = "header_months_not_12"
    elif rep["starts"] > n_home:
        out["status"] = "more_starts_than_cards"
    elif rep["starts"] != n_home and any(v == rep["starts"] for v in others.values()):
        out["status"] = "count_of_another_catalog"
    out["gap_pct"] = round(100.0 * (n_home - rep["starts"]) / n_home, 2) if n_home else None
    return out


# ------------------------------------------------------------------------------------------------ P9: the plank's catalog pick
PLANK_PROFILES = {"realmoney": "T215_REALMONEY", "robo": "T215_ROBO", "robofast": "T215_ROBOFAST", "cent": "T215_CENT"}
_PLANK_NAME = re.compile(r"^(T215_(?:REALMONEY|ROBOFAST|ROBO|CENT))_([A-Z0-9]+)__p([0-9a-f]+)$")


def plank_groups(names: list, have_arm_cards=None) -> dict:
    """{profile: {symbol: [catalog names in sorted() order]}}, only the catalogs the plank would collect."""
    prefix_to_profile = {v: k for k, v in PLANK_PROFILES.items()}
    out = {p: collections.defaultdict(list) for p in PLANK_PROFILES}
    for n in sorted(names):
        m = _PLANK_NAME.match(n)
        if not m or (have_arm_cards is not None and not have_arm_cards(n)):
            continue
        out[prefix_to_profile[m.group(1)]][m.group(2)].append(n)
    return {p: dict(g) for p, g in out.items()}


def plank_old_pick(group: list) -> str:
    """The pre-dw-05 rule: the LAST catalog in sorted() order."""
    return sorted(group)[-1]


def plank_findings(groups: dict, champion_rid) -> dict:
    """For every symbol with two or more catalogs in a profile: the old pick, the champion's catalog and whether they agree.
    champion_rid(symbol) -> run id (8 hex) or ''."""
    res = {"symbols_total": 0, "multi": [], "disagree": [], "no_champion": []}
    for prof, g in sorted(groups.items()):
        for sym, names in sorted(g.items()):
            res["symbols_total"] += 1
            if len(names) < 2:
                continue
            rid = champion_rid(sym)
            old = plank_old_pick(names)
            hit = [n for n in names if rid and n.endswith("__p" + rid)]
            row = (prof, sym, list(names), old, hit[0] if len(hit) == 1 else None)
            res["multi"].append(row)
            if not hit:
                res["no_champion"].append(row)
            elif old != hit[0]:
                res["disagree"].append(row)
    return res


# ------------------------------------------------------------------------------------------------ P7 / P8: the T-399 gross summary
_T399_LEG = re.compile(r"^   ([A-Z]{6})\s+-?\d")


def published_leg_symbols(text: str) -> list:
    """The legs of section 1 of the published gross summary, in the order printed."""
    syms, inside = [], False
    for ln in text.replace("\r\n", "\n").split("\n"):
        if ln.startswith("1. НОГИ ПООТДЕЛЬНОСТИ"):
            inside = True
            continue
        if inside:
            m = _T399_LEG.match(ln)
            if m:
                syms.append(m.group(1))
            elif syms and not ln.strip():
                break
    return syms


def hi_all_old(all_months: list, month_epoch) -> int:
    """The window end before T-505: the first second of the LAST month plus one, which cut the whole last month
    out of every hour-based number (the floor) while the monthly income kept it."""
    return month_epoch(all_months[-1]) + 1


def hi_all_fixed(all_months: list, month_epoch, month_after) -> int:
    return month_epoch(month_after(all_months[-1]))


def diff_lines(a: list, b: list) -> list:
    """[(index, a line, b line)] for every position where the two renders differ, an extra tail included."""
    out = [(i, x, y) for i, (x, y) in enumerate(zip(a, b)) if x != y]
    for i in range(min(len(a), len(b)), max(len(a), len(b))):
        out.append((i, a[i] if i < len(a) else "", b[i] if i < len(b) else ""))
    return out


def lines_found(lines: list, reference: list) -> int:
    ref = set(reference)
    return sum(1 for x in lines if x in ref)


_SEL_CELLS = re.compile(r"Клеток всего (\d+)")
_SEL_SIG = re.compile(r"значимым в (\d+) из них: (.*?)\.\s*$", re.M)
SEL_MARKERS = (("none", "правило отбора состава по доход/пол не бьёт"),
               ("one_side", "значимость есть ТОЛЬКО с одной стороны"),
               ("both", "значимость держится на обеих сторонах"))


def published_selection(text: str):
    """The selection verdict block of a gross summary: {'n_cells', 'sig': [cell names], 'branch'}; None if absent."""
    text = text.replace("\r\n", "\n")
    mc, ms = _SEL_CELLS.search(text), _SEL_SIG.search(text)
    if not mc or not ms:
        return None
    sig = [] if ms.group(2).strip() in ("", "нет") else [x.strip() for x in ms.group(2).split(",")]
    branch = None
    for name, marker in SEL_MARKERS:
        if marker in text[ms.end():ms.end() + 700]:
            branch = name
            break
    return {"n_cells": int(mc.group(1)), "sig": sig, "branch": branch}


def selection_rule_old(sig: list, n_cells: int) -> str:
    """t399_gross_summary.render before T-505: significance on one side only counted as 'one_side' just while fewer than
    half of the cells were significant; otherwise it fell through to the branch that says the rule works."""
    if len(sig) == 0:
        return "none"
    sides = {k.split(":", 1)[1] for k in sig}
    if len(sides) == 1 and len(sig) < n_cells / 2:
        return "one_side"
    return "both"


def selection_rule_fixed(sig: list) -> str:
    if not sig:
        return "none"
    sides = {k.split(":", 1)[1] for k in sig}
    return "both" if len(sides) >= 2 else "one_side"


def min_bite_cells(n_cells: int):
    """The smallest number of significant cells, all on ONE side, for which the old selection rule printed 'works' (None if no number does)."""
    for k in range(1, n_cells + 1):
        if selection_rule_old(["%d:S" % i for i in range(k)], n_cells) == "both":
            return k
    return None


def tick_clause(n_us: int, files: int) -> bool:
    """P2 prediction: no [us] tick file, and at least P2_MIN_TICK_FILES tick files read."""
    return n_us == 0 and files >= P2_MIN_TICK_FILES


def months_clause(rows: list) -> bool:
    """P6 prediction: all P6_REPORTS reports say 12 months."""
    return len(rows) == P6_REPORTS and all(r.get("months") == 12 for r in rows)


def quarter_clause(changed_n: int, legs_n: int) -> bool:
    """P7 prediction: fewer than a quarter of the legs change their floor."""
    return changed_n * P7_LEG_SHARE < legs_n


def floor_shift(floor_old, floor_new) -> dict:
    """Relative change of a floor when the window end is fixed: (new - old) / old, with the zero floor named."""
    if floor_old is None or floor_new is None:
        return {"state": "no_hours"}
    if floor_old == 0:
        return {"state": "zero_old", "abs": floor_new - floor_old}
    return {"state": "ok", "rel": (floor_new - floor_old) / floor_old, "abs": floor_new - floor_old}


_RULE_P = re.compile(r"СЛУЧАЙНЫХ СОСТАВОВ, БЬЮЩИХ ПРАВИЛО: (\d+) из (\d+), p = ([\d.]+)")


def rule_p_values(text: str) -> list:
    """[(random compositions that beat the rule, of how many, p)] for every cell of a gross summary, in the order printed."""
    return [(int(m.group(1)), int(m.group(2)), float(m.group(3))) for m in _RULE_P.finditer(text.replace(chr(13) + chr(10), chr(10)))]


def fuse_state(text: str) -> dict:
    """The 0.6 fuse lines of a gross summary: how many say 'clean' and how many say the fuse fired, with the fired lines."""
    clean, fired, seq = 0, [], []
    for ln in text.replace(chr(13) + chr(10), chr(10)).split(chr(10)):
        s = ln.strip()
        if s.startswith("предохранитель 0.6: чисто"):
            clean += 1
            seq.append(("clean", s))
        elif s.startswith("ПРЕДОХРАНИТЕЛЬ СРАБОТАЛ"):
            fired.append(s)
            seq.append(("fired", s))
    return {"clean": clean, "fired": fired, "seq": seq}


def fuse_moves(seq_pub: list, seq_nav: list):
    """Cell by cell in the order printed: {'compared', 'to_fired', 'to_clean', 'first_to_fired'} - or None when the two readings print a different number of fuse lines."""
    if len(seq_pub) != len(seq_nav):
        return None
    to_fired = [nav[1] for pub, nav in zip(seq_pub, seq_nav) if pub[0] == "clean" and nav[0] == "fired"]
    to_clean = [nav for pub, nav in zip(seq_pub, seq_nav) if pub[0] == "fired" and nav[0] == "clean"]
    return {"compared": len(seq_pub), "to_fired": len(to_fired), "to_clean": len(to_clean), "first_to_fired": to_fired[0] if to_fired else ""}


H8_REL = 0.10


def rel_pct(old: float, new: float) -> float:
    """Change from old to new in percent of the old magnitude (floored at 1.0 so a zero old value does not divide by zero)."""
    return 100.0 * (new - old) / max(abs(old), 1.0)


def half_gap(a: float, b: float, rel: float = H8_REL) -> bool:
    """True when two readings of one half income differ by more than `rel` of the larger magnitude (that magnitude floored at 1.0)."""
    return abs(a - b) > rel * max(abs(a), abs(b), 1.0)


def h8_big_legs(rows: list) -> list:
    """The legs of rows = [(symbol, sub_periods half A, NAV half A, sub_periods half B, NAV half B)] with a half that differs by more than 10 percent."""
    return [r for r in rows if half_gap(r[1], r[2]) or half_gap(r[3], r[4])]


def h8_sign_flips(rows: list) -> list:
    """The legs where either half changes its sign between the two readings (zero counts as not positive)."""
    return [r for r in rows if (r[1] > 0) != (r[2] > 0) or (r[3] > 0) != (r[4] > 0)]


def h8_order(rows: list) -> list:
    """Largest relative change first (the larger of the two halves of a leg)."""
    return sorted(rows, key=lambda r: -max(abs(rel_pct(r[1], r[2])), abs(rel_pct(r[3], r[4]))))


def h8_leg_line(row: tuple) -> str:
    s, spa, na, spb, nb = row
    return "%s: A %.0f -> %.0f (%+.1f%%), B %.0f -> %.0f (%+.1f%%)" % (s, spa, na, rel_pct(spa, na), spb, nb, rel_pct(spb, nb))


def verdict_word_ru(branch_pub: str, branch_nav: str) -> str:
    """The sentence about the selection verdict word in the two readings."""
    if branch_pub != branch_nav:
        return "ВЕРДИКТ СЛОВАМИ МЕНЯЕТСЯ: отбор состава по ветке %s против %s." % (branch_nav, branch_pub)
    what = {"one_side": "НЕ УСТАНОВЛЕН в обоих чтениях", "none": "не бьёт случайный состав в обоих чтениях", "both": "РАБОТАЕТ в обоих чтениях"}.get(branch_pub, "ветка %s в обоих чтениях" % branch_pub)
    return "ВЕРДИКТ СЛОВАМИ СТОИТ: отбор состава %s." % what


def h8_correction_ru(rows: list, sel_pub: dict, sel_nav: dict, pv_pub: list, pv_nav: list, fz_pub: dict, fz_nav: dict, n_diff: int, n_lines: int, moves=None) -> list:
    """The body of a FINDINGS correction for the half-income reading (H8), Russian like the existing bullets, per-leg numbers first.
    rows = [(symbol, sub_periods half A, NAV half A, sub_periods half B, NAV half B)]."""
    big = h8_order(h8_big_legs(rows))
    L = []
    L.append("ПО НОГАМ (доход половины окна: подпериоды карточки -> календарная переоценка NAV; половина A / половина B). %d ног из %d расходятся больше чем на 10%% хотя бы в одной половине:" % (len(big), len(rows)))
    for r in big:
        L.append("  " + h8_leg_line(r))
    L.append("ОТЧЁТ T-399 ПРИ ЧТЕНИИ ПОЛОВИН ПО КАЛЕНДАРЮ: сдвигаются %d строк из %d. Значимых клеток отбора состава %d из %d вместо %d из %d (%s вместо %s); "
             "p клеток было %s, стало %s."
             % (n_diff, n_lines, len(sel_nav["sig"]), sel_nav["n_cells"], len(sel_pub["sig"]), sel_pub["n_cells"], ", ".join(sel_nav["sig"]) or "нет", ", ".join(sel_pub["sig"]) or "нет",
                ", ".join("%.3f" % p for _k, _n, p in pv_pub), ", ".join("%.3f" % p for _k, _n, p in pv_nav)))
    if moves is None:
        L.append("СТРОКИ ПРЕДОХРАНИТЕЛЯ 0.6: в двух чтениях разное число клеток (%d и %d), клетка за клеткой их не сравнить."
                 % (fz_pub["clean"] + len(fz_pub["fired"]), fz_nav["clean"] + len(fz_nav["fired"])))
    else:
        L.append("СТРОКИ ПРЕДОХРАНИТЕЛЯ 0.6 (ни одна нога не несёт больше 0.6 совместного пола), %d клеток по порядку печати: в 'сработал' переходят %d, в 'чисто' %d; сработавших было %d, стало %d%s."
                 % (moves["compared"], moves["to_fired"], moves["to_clean"], len(fz_pub["fired"]), len(fz_nav["fired"]),
                    (" (первая из перешедших в 'сработал': " + moves["first_to_fired"][:90] + ")") if moves["first_to_fired"] else ""))
    L.append(verdict_word_ru(sel_pub["branch"], sel_nav["branch"]))
    L.append("ГРАНИЦА КОРПУСА: какое чтение половины верно - по времени открытия цикла (подпериоды) или по календарной переоценке - вопрос определения; отчёт T-399 сам называет подпериоды годными для суммы, а не для половин. "
             "ДОЛГ T-506: независимое чтение этой поправки не сделано.")
    return L


# ------------------------------------------------------------------------------------------------ P10: the t379 reach
_T379_ROW = re.compile(r"^\s+(control|tr_k2|tr_k4|flat_k1|flat_k2|knees_x2|step_d2)\s+(\d+)\s+(\d+)\s+(\d+)\s+(-?[\d.]+)%")
_T379_LEG = re.compile(r"^########## ([A-Z]{6})")
DEVIATION_MAX = 0.10


def parse_t379_report(text: str) -> dict:
    """{symbol: {arm: {'buy': reach, 'sell': reach, 'knees': n, 'dev_pct': printed deviation}}} from T379_resolution.txt;
    only the first table of a leg counts (the plan table), later tables repeat the arm names."""
    out, cur = {}, None
    for ln in text.replace("\r\n", "\n").split("\n"):
        m = _T379_LEG.match(ln)
        if m:
            cur = m.group(1)
            out[cur] = {}
            continue
        r = _T379_ROW.match(ln)
        if r and cur is not None and r.group(1) not in out[cur]:
            out[cur][r.group(1)] = {"buy": float(r.group(2)), "sell": float(r.group(3)),
                                    "knees": int(r.group(4)), "dev_pct": float(r.group(5))}
    return out


def tier1_reach(cfg: dict, side: str) -> float:
    """The reach of a ladder as t379_resolution_sweep.reach() computed it up to commit 150ea183 (kept here verbatim in
    behaviour): the sum of the steps of knees 2..max_open_orders, where the step is the base step up to grid_level and then
    grows by grid_add_pips per knee. Tier 2, tier 3 and grid_stop are NOT modelled - that is the defect."""
    def g(name):
        v = cfg.get("%s_%s" % (name, side))
        return 0 if v is None else v
    step = float(g("grid_step_base_pips"))
    lvl = int(g("grid_level_base") or 0)
    add = float(g("grid_add_pips_base"))
    n = int(g("max_open_orders_base") or 0)
    total, cur = 0.0, step
    for knee in range(2, n + 1):
        if lvl and knee >= lvl:
            cur = step + add * (knee - lvl + 1)
        total += max(cur, 0.0)
    return total


def deviation_with(reach, base: dict, arm: dict) -> float:
    """The largest relative change of the reach over the two sides for a given reach function."""
    worst = 0.0
    for side in ("buy", "sell"):
        r0, r1 = reach(base, side), reach(arm, side)
        if r0 > 0:
            worst = max(worst, abs(r1 - r0) / r0)
    return worst


def gate_flips(dev_tier1: float, dev_engine: float, limit: float = DEVIATION_MAX) -> str:
    """'' when the 10 percent gate decides the same way, else which way it flips: the tier-1 reach passed an arm the
    engine reach would have dropped ('dropped_by_engine'), or the reverse ('kept_by_engine')."""
    a, b = dev_tier1 > limit, dev_engine > limit
    if a == b:
        return ""
    return "dropped_by_engine" if b else "kept_by_engine"


# ------------------------------------------------------------------------------------------------ P10: the t409 verdict prose
_T409_NULL = re.compile(r"p на ЧИСЛО ВЫИГРЫШЕЙ ([\d.]+); p на СРЕДНИЙ \|rho\(R\)\| ([\d.]+)")
_T409_GE1 = re.compile(r"клеток с R не меньше\s+единицы:\s*(\d+) из (\d+)")
_T409_ABS = re.compile(r"^\s+абсолютный (\d+) ч\s+([+-]\d\.\d+)", re.M)
_T409_DEPTH = re.compile(r"^\s+(\d+)\s+(\d+)\s+([+-]\d\.\d+)\s+([+-]\d\.\d+)\s+([+-]\d\.\d+)\s+([+-]\d\.\d+)\s+([+-]\d\.\d+)\s*$", re.M)
#: the sentences that scripts/t409_reach_vs_target.py printed as FIXED text before 433eeec9, and the number each one states
T409_SENTENCES = (("C1", "и нуль это", "the null is passed: p on the mean |rho(R)| <= 0.05"),
                  ("C2", "R нигде не подходит к единице", "no cell has R >= 1"),
                  ("C3", "у ЛЮБОГО абсолютного порога связь +0.8 и выше", "every absolute threshold has rho >= +0.8"),
                  ("C4", "связь целиком сидит в ЗНАМЕНАТЕЛЕ", "at every depth the reach partial exceeds the target partial"))


def parse_t409_report(text: str) -> dict:
    """The numbers a published T409_reach_vs_target.txt states about itself, and which of the four fixed sentences it prints."""
    text = text.replace(chr(13) + chr(10), chr(10))
    flat = re.sub(r"\s+", " ", text)
    out = {"p_wins": None, "p_mean": None, "ge1": None, "cells": None, "abs_rhos": [], "depths": [], "present": {}}
    m = _T409_NULL.search(text)
    if m:
        out["p_wins"], out["p_mean"] = float(m.group(1)), float(m.group(2))
    m = _T409_GE1.search(text)
    if m:
        out["ge1"], out["cells"] = int(m.group(1)), int(m.group(2))
    out["abs_rhos"] = [float(x.group(2)) for x in _T409_ABS.finditer(text)]
    # the per-depth decomposition table: depth, cells, rho(R), rho(target), rho(1/reach), target|reach, reach|target
    out["depths"] = [(int(x.group(1)), float(x.group(6)), float(x.group(7))) for x in _T409_DEPTH.finditer(text)]
    for cid, sentence, _what in T409_SENTENCES:
        out["present"][cid] = re.sub(r"\s+", " ", sentence) in flat
    return out


def t409_claims(rep: dict, tol: float = 0.01) -> list:
    """[(id, printed, holds_exactly, holds_within_tol, number text)] for each fixed sentence of the report."""
    out = []
    p_mean = rep.get("p_mean")
    out.append(("C1", rep["present"].get("C1", False), p_mean is not None and p_mean <= 0.05,
                p_mean is not None and p_mean <= 0.05 + tol, "p_mean %s" % p_mean))
    ge1 = rep.get("ge1")
    out.append(("C2", rep["present"].get("C2", False), ge1 == 0, ge1 == 0, "R >= 1 in %s of %s cells" % (ge1, rep.get("cells"))))
    ab = rep.get("abs_rhos") or []
    lo = min(ab) if ab else None
    out.append(("C3", rep["present"].get("C3", False), lo is not None and lo >= 0.8, lo is not None and lo >= 0.8 - tol,
                "lowest absolute-threshold rho %s" % ("%+.3f" % lo if lo is not None else "none")))
    dp = rep.get("depths") or []
    ok = bool(dp) and all(r > t for _d, t, r in dp)
    out.append(("C4", rep["present"].get("C4", False), ok, ok, "%d depths, reach partial above target partial at %d" % (len(dp), sum(1 for _d, t, r in dp if r > t))))
    return out


# ------------------------------------------------------------------------------------------------ cost of the stored cells (for the farm plans)
def card_cost(path: str) -> dict:
    """{'engine_s', 'peak_mb', 'ticks'} read from the payload of a full card (the numbers sit deep in the file, so this parses it all)."""
    from python_bridge.catalog import cardfile
    pl = (cardfile.read_json(path) or {}).get("payload") or {}
    return {"engine_s": pl.get("engine_seconds"), "peak_mb": pl.get("peak_memory_mb"), "ticks": pl.get("tick_count")}


def median(xs: list):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def t173_conflicts(entries: list, parse_key) -> list:
    """Addresses (prefix, window start, window end, rest of the key) carried by two or more recipe fingerprints in one catalog:
    the footprint of the t173 loader that kept whichever card sorted last. entries = [{'key', 'window'}]; parse_key(key) -> (prefix, fp, address) or None."""
    seen = collections.defaultdict(set)
    for e in entries:
        p = parse_key(e.get("key") or "")
        if not p:
            continue
        w = e.get("window") or ["", ""]
        seen[(p[0], p[2], str(w[0]), str(w[1]))].add(p[1])
    return sorted((addr, sorted(fps)) for addr, fps in seen.items() if len(fps) > 1)


# ================================================================================================ the pairs: texts fixed BEFORE the measurements
PRED_STAMP_FIRST = "2026-10-27 02:08"
PRED_STAMP = "2026-10-27 02:24"
PRED_STAMP_P10 = "2026-10-27 03:03"

PAIRS = {
    "P1": {
        "title": "rv-bridge-3 F3 :: python_bridge/study.py  (census row 1: 95 live lines of 133, tier p 21)",
        "ledger": "docs/cloud/verdicts_0930.md:129",
        "defect": "study.py resume was keyed by the card FILE NAME only: dispatch_configs and dispatch_multi_symbol skipped a job whenever <catalog_dir>/<key>.json existed; the config, the window and the worker flags of the stored card were never compared with the requested ones. A re-run under one catalog_dir with another geometry, window or flag printed 'all N cards present' and returned yesterday's money.",
        "fix": "commit 6c7ba2aa (T-504, 2026-09-30 21:25:26 +0300): python_bridge/study.py:112 card_fingerprint and :125 _resume_refusal; a card records input_fp, a card with a different or MISSING fingerprint is refused (not reused, not overwritten). Live since that commit; cards written before it carry no fingerprint.",
        "cited": "tier p lines of the census row (docs/reports/defect_exposure_lines.txt:5-25): T-616.4, T-616.2, f-c9a892df@2469, f-c9a892df@2499, f-33067079@2648, T-509.1, T-514.1, T-514.2, T-516.1, T-509.2, T-520.3, T-520.5, T-509.3, T-526.4, T-528.2, T-595.2, T-434.1, T-602.1, T-601.1, T-608.1, T-613.3",
        "measure": "Footprint count on the first 4096 bytes of every study-format card of run_catalog (symbolic-link archive mounts skipped): (a) in a day catalog (keys d<YYYYMMDD>) the window start must equal the date of the key; (b) in any other catalog the cards of ONE symbol must share the window start and the worker flags, except the arm knobs set on purpose (--account-leverage, --use-ledger-sweep). The part the card cannot show - a changed CONFIG under an unchanged key, the config is not stored on a study card - is bounded by the key shape (named keys) and by the write date against the fix.",
        "stamp": PRED_STAMP_FIRST,
        "predict": "index of about 27000 study-format cards in about 200 catalogs. Catalogs whose cards of ONE symbol carry two or more different window STARTS or two or more different worker_flags lists: 0 to 3, and none cited by a tier-p finding; named-key catalogs between 40 and 120. Expected: NOT AFFECTED on the visible footprint, the config part a typed DEBT.",
        "known": "the header index had finished building (26.6 s) before the stamp, but none of its rows had been read. The clause 'none cited by a tier-p finding' is not scored (the tier-p findings do not name catalogs).",
    },
    "P2": {
        "title": "rv-tests-4 G3-F1, G4-H4, G4-H1, G4-H2, G2-F01 :: the t215_* family (census row 2: 83 live lines of 130, tier p 16)",
        "ledger": "docs/cloud/verdicts_0930.md:153 (and :71, :112, :135, :166 for the [us] tape)",
        "defect": "Five members. (G3-F1) a datetime64[us] tick tape is read as nanoseconds by the engine's time helper, the stop-out never fires - LATENT on a pandas-2 tape (ledger :112: production tapes are [ns]); (G4-H4) stale-tick check UTC against server time - a live-layer defect, not a lab number; (G4-H1) scripts/t173_symbol_holdout.py ignored the fingerprint stored in arms.json, so two cards of one (arm, window) address from two recipes both sat in the catalog and the one sorted last was judged; (G4-H2) t215 resume by arm name - measured as P5; (G2-F01) slippage_model prices from the median - a different row of the census (row 76, no exposure found), left out.",
        "fix": "t173: commit 6c7ba2aa, scripts/t173_symbol_holdout.py load_cards (a card counts only if its key fingerprint equals arms.json['fingerprints'][arm]; without arms.json two recipes at one address are a refusal).",
        "cited": "tier p lines of the census row (defect_exposure_lines.txt:166-): T-616.4, T-616.2, T-509.1, T-514.1, T-514.2, T-516.1 and ten more; the t173 module itself is cited by one tier-n line.",
        "measure": "(a) pyarrow schema census of the type of the 'time' column over every tick parquet file (names without _rates) of the three tick caches; (b) presence of the catalogs T173_HOLDOUT_<SYM> of the two published holdout reports; where they are absent the question cannot be answered here and the plan for the farm is written.",
        "stamp": PRED_STAMP,
        "predict": "(P2a) tick parquet files with time type timestamp[us] = 0 (all timestamp[ns]), at least 100 tick files. (P2b) T173_HOLDOUT_<SYM> catalogs present = 0 of 2: NOT MEASURABLE here.",
        "known": "a sample of 60 cache files had shown 59 rates files (int64) and 1 tick file timestamp[ns]; and `ls run_catalog` had shown no T173 directory. So the P2b clause was known, not predicted.",
    },
    "P3": {
        "title": "rv-bridge-3 F1 :: python_bridge/tick_cache.py  (census row 3: 78 live lines, latent)",
        "ledger": "docs/cloud/verdicts_0930.md:127",
        "defect": "The mmap loader serves the WIDEST trustworthy covering window of a request, while the verified-data gate judges the quality sidecar of the SMALLEST trustworthy covering window (tick_cache.py:1238 _find_covering_window with prefer_widest, :718 _covering_quality). If the wide window lists a hole inside the request that the narrow window's sidecar does not list, a run gets data the gate never looked at. The ledger measured the real cache on 30.09: 28 symbols, 68 windows, 29 narrow-inside-wide pairs, ZERO pairs where the wide window lists a gap the narrow one does not.",
        "fix": "none (the ledger calls it latent on today's cache; owner T-502).",
        "cited": "tier p lines: T-617.1, T-588.1, T-592.1, T-614.1, T-616.1 (defect_exposure_lines.txt:318-).",
        "measure": "Re-run of the ledger census on today's three cache directories: windows with a quality sidecar, nested pairs (same symbol, wide contains narrow), and for each pair the gaps of the wide sidecar that overlap the narrow span and overlap no gap of the narrow sidecar (strict overlap, as _covering_quality filters).",
        "stamp": PRED_STAMP,
        "predict": "windows with a sidecar between 49 and 90 over the three directories, nested pairs between 25 and 60, pairs with an unlisted gap = 0. NOT AFFECTED.",
        "known": "the main cache directory had been listed (49 sidecar files).",
    },
    "P4": {
        "title": "rv-shared-1 H2 :: scripts/t215_realmoney.py  (census row 4: 71 live lines, latent)",
        "ledger": "docs/cloud/verdicts_0930.md:29",
        "defect": "Old book_pad / champion_config: `except Exception: return 0.0` then `if pad > 0` dropped the spread pad silently, so a cent or alfa leg ran in the FREE world while being compared with a paid card. Ledger: 'no current run affected'.",
        "fix": "commit 433eeec9 (T-503, 2026-09-30): scripts/t215_realmoney.py:555 book_pad refuses (SystemExit) a missing or non-positive pad; :602 champion_config always carries it.",
        "cited": "tier p lines of the census row 4 (docs/reports/defect_exposure_lines.txt:420-, 16 of them) and the 87 tier-n lines.",
        "measure": "Census of the 65 T215 manifests (ROBO, ROBOFAST, REALMONEY, CENT): pad_pips present and positive; every realmoney* arm carries spread_pad_pips equal to the manifest pad; the control arm carries none; the pad is recomputable from the manifest's own book and tape spreads (max(0, alfa - tape) + slippage, scripts/t215_realmoney.py:323-330; robo = the slippage alone).",
        "stamp": PRED_STAMP,
        "predict": "over the 65 manifests: pad missing or <= 0: 0; realmoney arm pad different from the manifest pad: 0; control arm with a pad: 0; pad not recomputable: 0. NOT AFFECTED.",
        "known": "one manifest (cent AUDCAD, pad 1.5) had been read.",
    },
    "P5": {
        "title": "rv-shared-1 H3 :: scripts/t215_realmoney.py  (census row 5: 71 live lines, latent)",
        "ledger": "docs/cloud/verdicts_0930.md:30",
        "defect": "Resume by arm NAME: a realmoney.json computed with pad 0.3 counted as done for pad 1.7, and write_manifest then stamped the new pad and config over the old card - the report and the passport judge attributed the new inputs to a number computed with the old ones.",
        "fix": "commit 433eeec9: scripts/t215_realmoney.py:483 arm_fingerprint, :510 arm_status (done | stale | bare), :456 pending_arms, :692 write_manifest records the fingerprints; stale cards are retired aside.",
        "cited": "the same tier p lines as P4 (defect_exposure_lines.txt:557-).",
        "measure": "(a) VISIBLE: for every card of the 65 catalogs the window start and end, the --reference-deposit flag and the --account-leverage flag of the arm's group are compared with the manifest. (b) INVISIBLE: the pad itself is not written on a study card (only flags, window and a payload without the config), so a stale pad cannot be seen in a card; the count of manifests that record fingerprints (written after the fix) bounds the exposure.",
        "stamp": PRED_STAMP,
        "predict": "(a) cards disagreeing with their manifest on window, deposit or leverage: 0 of about 190; (b) NOT MEASURABLE by a footprint.",
        "known": "one catalog (cent AUDCAD) had been read card by card; its window, flags and manifest were consistent.",
    },
    "P6": {
        "title": "rv-shared-1 H4 and rv-tests-5 D16 :: scripts/t260_daily_runner.py  (census rows 8 and 7: 34 and 36 live lines, tier n only)",
        "ledger": "docs/cloud/verdicts_0930.md:31 and :165",
        "defect": "`--report` returned before PROFILE and MONTHS_USED were set, so the report ALWAYS read the robo 12-month catalog T260_DAILY_<SYM>, whatever profile and months were asked, and wrote T260_daily_<SYM>.txt (the report name carried no profile). A cent or alfa or 24-month report would have been robo-12 data under a header of the requested months, in the robo file name.",
        "fix": "commit 433eeec9 (T-503): scripts/t260_daily_runner.py:704-716 sets the globals before --report; :192 report_path carries the profile and the window tail.",
        "cited": "35 and 37 tier-n lines (file-name matches only); the 8 published reports are the artifacts.",
        "measure": "For each of the 8 published T260_daily_<SYM>.txt: the header months and the start count against the card counts of the T260 catalogs of the symbol (from the card index): consistent = header 12 months and starts not above the robo catalog T260_DAILY_<SYM>; mislabelled = months not 12, more starts than the robo catalog holds, or a start count equal to another catalog's size.",
        "stamp": PRED_STAMP,
        "predict": "all 8 say 12 months; the start count of each is within 0..2 percent of the card count of T260_DAILY_<SYM>; mislabelled reports 0 of 8. NOT AFFECTED.",
        "known": "the headers (12 months and the start counts) of all 8 reports had been printed before the stamp; the catalog card counts had not.",
    },
    "P7": {
        "title": "rv-shared-1 H10 :: scripts/t399_gross_summary.py  (census row 10: 23 live lines, tier n 23)",
        "ledger": "docs/cloud/verdicts_0930.md:37",
        "defect": "`hi_all = month_epoch(last) + 1` cut the whole last month out of every hour-based number (the floor of half B) while income_in still credited that month's money.",
        "fix": "commit 433eeec9 (T-505): scripts/t399_gross_summary.py:399 window_bounds, hi_all = the first second of the month AFTER the last one.",
        "cited": "docs/reports/T399_gross_summary.txt (the only artifact of the script) and the FINDINGS lines that quote it.",
        "measure": "Re-render of the gross summary on the 17 legs of the published report with the OLD window (monkeypatched window_bounds) and with the FIXED one, same legs, same seed and permutations (200); line-by-line diff of the two renders and of the old render against the published text; plus, per leg, the floor of half B over the old and the fixed window and the date of the leg's worst floating hour.",
        "stamp": PRED_STAMP,
        "predict": "income lines identical; floor lines of half B differ in fewer than a quarter of the cells, each by less than 10 percent; the selection verdict word is the same everywhere; number of changed lines between 3 and 25 of about 330. 'AFFECTED but small' is the likely reading.",
        "known": "the first probe (22 legs of today's registry) had not been read yet; the published report text had been partly read.",
    },
    "P8": {
        "title": "rv-shared-1 H9 and H8 :: scripts/t399_gross_summary.py  (census rows 12 and 11: 23 live lines each)",
        "ledger": "docs/cloud/verdicts_0930.md:36 (H9), :35 (H8)",
        "defect": "(H9) the verdict on the selection rule printed 'works' (both sides) for significance on ONE side of the split whenever half or more of the cells were significant. (H8) half incomes are taken from the card's sub_periods, which book a cycle to its OPEN month and a hanging basket's floating to its birth month at the end-of-run price, not by calendar NAV; the file's own docstring warns that the series is good for sums, not for halves.",
        "fix": "H9: commit 433eeec9, scripts/t399_gross_summary.py:414 selection_verdict. H8: no fix (UNVERIFIED in the ledger).",
        "cited": "as P7.",
        "measure": "(H9) the cells and the printed branch of the published selection block, judged by the old and the fixed rule. (H8) per leg, the income of the two halves by sub_periods (income_in) against the income of the same halves by calendar NAV (nav_monthly), on the 17 published legs; then a full re-render of the gross summary with income_in replaced by the NAV reading of the halves, set against the published text line by line (the cells of the selection block, their p values, the 0.6 fuse lines).",
        "stamp": PRED_STAMP,
        "predict": "(H9) the published branch agrees with the fixed rule: 1 of 1. (H8) not predicted by number.",
        "known": "the published selection block (2 significant cells of 6, both on the side B -> A, branch 'one side only') had been read before the stamp: the H9 clause is a consistency check, not a blind prediction.",
    },
    "P9": {
        "title": "rv-shared-3 H3 :: scripts/t215_plank.py  (census row 13: 21 live lines, tier n 21)",
        "ledger": "docs/cloud/verdicts_0930.md:126",
        "defect": "collect() kept the LAST catalog in sorted() order per symbol - alphabetical by run id, neither 'the newest' its comment promised nor the current champion. The ledger measured on 30.09: only EURGBP of the alfa profile has two catalogs and the alphabetical pick is the newer one.",
        "fix": "commit 3c79c03a (dw-05, 2026-10-02): scripts/t215_plank.py:169 collect takes the catalog of the symbol's effective champion (scripts/champions.py) or refuses.",
        "cited": "docs/reports/T215_plank_{realmoney,robo,robofast,cent}.json and .txt.",
        "measure": "Group the catalogs the four plank globs would collect by symbol; for every symbol with two or more catalogs compare the old pick (last in sorted order) with the catalog of the symbol's effective champion; compare each published plank row with the champion's run id.",
        "stamp": PRED_STAMP,
        "predict": "symbols with two or more catalogs: between 1 and 3; old pick different from the champion's catalog: 0. NOT AFFECTED.",
        "known": "the listing of the T215_REALMONEY catalogs had shown two EURGBP catalogs (p36b31ac7, p91c989d4).",
    },
    "P10": {
        "title": "rv-shared-5 H2 :: scripts/t409_reach_vs_target.py  (census row 15: 19 live lines, tier n; replaces t379 F01, already measured by T-520.2)",
        "ledger": "docs/cloud/verdicts_0930.md:152 (rv-shared-5 H1-H4)",
        "defect": "The VERDICT prose of the report was fixed text: with the winner R it printed 'и нуль это выдерживает' and 'R нигде не подходит к единице' and 'связь целиком сидит в ЗНАМЕНАТЕЛЕ' whatever the null p-value, the count of cells with R >= 1 and the partial correlations were; the own-clock section always printed 'у ЛЮБОГО абсолютного порога связь +0.8 и выше'.",
        "fix": "commit 433eeec9: scripts/t409_reach_vs_target.py:786- the null and R clauses follow p_mean and the count of cells with R >= 1.",
        "cited": "docs/reports/T409_reach_vs_target.txt and the lines that quote it (T-409.1 and the T-340 family).",
        "measure": "Parse the published report's own numbers (p on the mean |rho(R)|, cells with R >= 1, rho at the absolute thresholds, the per-depth partials) and test each of the four fixed sentences against them, exactly and within a rounding tolerance of 0.01.",
        "stamp": PRED_STAMP_P10,
        "predict": "sentences that agree with their numbers: 3 of 4 exactly (the +0.8 sentence misses by rounding: 168 h gives +0.799) and 4 of 4 within 0.01; none contradicts its number by more than 0.01 in rho. NOT AFFECTED.",
        "known": "the report lines 55-175 had been read before this stamp, including p 0.0000, 0 of 255 and the +0.799 row: the prediction is a consistency check of numbers already seen, not a blind one. The earlier t379 prediction of 02:24 is WITHDRAWN unscored (the defect was found already measured by T-520.2 and T-527.1 before any measurement).",
    },
}

SKIPPED_ALREADY_MEASURED = (
    ("t379_resolution_sweep rv-shared-2 F01 (census row 14)", "FINDINGS T-520.2 and T-527.1 (docs/findings_archive/2026-10.md:392-396, :490-494): on the engine ladder 11 of the 18 arms that passed the 10 percent gate fail it; verdict changes in 12 of 30; the T-388 arms re-run (T-527)"),
    ("flags_for rv-shared-1 H1 (row 9)", "T-506.1 and T-607.1"),
    ("verdict_table rv-shared-1 H5 (row 6)", "T-506.2 (docs/reports/T506_footprints.txt)"),
    ("corpus_costs rv-shared-4 H3 (rows 35-37)", "T-506.2"),
    ("t215_passport_batch rv-shared-4 H10 (row 20)", "T-506 progress_0930b"),
)


def _part(sub: str, title: str, label: str, facts: list, num: dict = None) -> dict:
    assert label in LABELS, label
    return {"sub": sub, "title": title, "label": label, "facts": facts, "num": num or {}}


def _res(pid: str, parts: list, predict: list, plans: list = None, extra: dict = None) -> dict:
    return {"id": pid, "parts": parts, "predict": predict, "plans": plans or [], "extra": extra or {}}


def _counter_text(c) -> str:
    return ", ".join("%s %d" % (k, v) for k, v in sorted(c.items(), key=lambda kv: (-kv[1], str(kv[0])))) or "none"


# ================================================================================================ the runners (read the repository, call the probes)
def ctx_index(ctx: dict) -> list:
    if ctx.get("index") is None:
        path = ctx.get("index_path") or ""
        if path and os.path.exists(path):
            ctx["index"] = load_index(path)
            ctx["index_source"] = "read from %s" % path
        else:
            ctx["index"] = build_study_index(ctx["catalog"], cache_path=path)
            ctx["index_source"] = "built from %s%s" % (ctx["catalog"], (" and written to " + path) if path else "")
    return ctx["index"]


def ctx_costs(ctx: dict) -> None:
    """Median engine seconds and peak memory of the stored 4-year cells of the T215 families (for the replay plans)."""
    if "cost_text_mem" in ctx:
        return
    paths = []
    for d in sorted(os.listdir(ctx["catalog"])):
        if d.startswith(T215_PREFIXES) and "__p" in d:
            for nm in ("control.json", "realmoney.json", "control.json.gz", "realmoney.json.gz"):
                p = os.path.join(ctx["catalog"], d, nm)
                if os.path.exists(p):
                    paths.append(p)
    es, pm = [], []
    for p in paths:
        try:
            c = card_cost(p)
        except Exception:                                            # noqa: BLE001 - a damaged card is skipped, counted below
            continue
        es.append(c["engine_s"])
        pm.append(c["peak_mb"])
    ctx["cost_n"] = len(es)
    ctx["cost_text_s"] = "%.0f" % median(es) if es else "n/a"
    ctx["cost_text_mem"] = ("%.1f GB (max %.1f GB, %d cells)" % (median(pm) / 1024.0, max(x for x in pm if x is not None) / 1024.0, len(pm))) if pm else "n/a"


def run_p1(ctx: dict) -> dict:
    ctx_costs(ctx)
    rows = ctx_index(ctx)
    fp = study_footprint(rows)
    literal = sorted(set(fp["mixed_start_catalogs"]) | set(fp["flags_differ_catalogs"]))
    visible_clean = not (fp["day_start_mismatch_cards"] or fp["mixed_start_catalogs"] or fp["flags_unexplained_catalogs"])
    facts_a = [
        "index (%s): %d study-format cards in %d catalogs, %d headers unreadable" % (ctx["index_source"], fp["cards"], fp["catalogs"], fp["bad"]),
        "day catalogs (keys d<YYYYMMDD>): %d catalogs, %d cards; cards whose window start differs from the date of the key: %d" % (fp["day_catalogs"], fp["day_cards"], fp["day_start_mismatch_cards"]),
        "other catalogs: %d catalogs, %d cards; with two window STARTS for one symbol: %d; with two window ENDS for one symbol: %d (not a footprint: the dispatcher clamps the end per job)" % (fp["other_catalogs"], fp["other_cards"], len(fp["mixed_start_catalogs"]), len(fp["mixed_end_catalogs"])),
        "worker-flag lists that differ inside one catalog and one symbol: %d catalogs, of which only the arm knobs set on purpose (%s): %d, anything else: %d%s" % (
            len(fp["flags_differ_catalogs"]), ", ".join(DESIGNED_FLAGS), fp["flags_designed_only_catalogs"], len(fp["flags_unexplained_catalogs"]),
            (" - " + ", ".join(fp["flags_unexplained_catalogs"][:6])) if fp["flags_unexplained_catalogs"] else ""),
    ]
    facts_b = [
        "named-key catalogs (a key that is neither a day key nor a hash of the config): %d catalogs, %d cards in families %s" % (fp["named_key_catalogs"], fp["named_key_cards"], _counter_text(fp["named_families"])),
        "of those cards, written before the fix commit 6c7ba2aa (mtime < 2026-09-30 21:25:26 +0300): %d; after: %d" % (fp["named_pre_fix"], fp["named_post_fix"]),
        "named-key catalogs whose cards fall into two or more write-time clusters (gap over 12 h): %d (a context number: a campaign resumed on the next day looks the same)" % len(fp["multi_cluster_catalogs"]),
        "a config that changed under an unchanged key leaves NOTHING in a study card (the config is not stored on it); a stored 4-year cell of these families needs %s of memory at the median and costs %s s of engine time (see the plan)" % (ctx.get("cost_text_mem", "n/a"), ctx.get("cost_text_s", "n/a")),
    ]
    predict = [
        ("catalogs with two window starts or two worker-flag lists for one symbol: 0 to 3 (literal reading, the arm knobs NOT subtracted)", len(literal) <= BAND_P1_LITERAL_MAX,
         "%d catalogs (%d with two starts, %d with two flag lists, all %d explained by the arm knobs)" % (len(literal), len(fp["mixed_start_catalogs"]), len(fp["flags_differ_catalogs"]), fp["flags_designed_only_catalogs"])),
        ("named-key catalogs between 40 and 120", in_band(fp["named_key_catalogs"], *BAND_P1_NAMED), "%d" % fp["named_key_catalogs"]),
    ]
    plan = ("PLAN R1 (replay of one cell per named-key family; farm; the duty session launches it). Families: %s. For each family take the card with the oldest mtime in its largest catalog; "
            "rebuild its job from the card header (window, worker flags) and the catalog's manifest (T215 families: manifest.json arms[key]; T274: experiment_manifest.json; the twin and shift families carry their patch in the card; XAU_PHASE1B, T4_SIDELOT, T443, T619_CAP05: the driver's own plan file); run it through "
            "study.dispatch_configs into an EMPTY scratch catalog_dir (so the T-504 refusal cannot interfere), and compare payload.metrics net_profit_liquidation, trades, cycles and "
            "equity_max_drawdown with the stored card bit for bit. Local replay is NOT allowed: a stored 4-year cell peaks at a median of %s of memory, above the 10 GB limit. "
            "Cost: %d cells, about %s s of engine time each at the median (ДОГАДКА: the farm admits by memory, 188 GB less the 20 GB reserve)."
            % (", ".join(sorted(fp["named_families"])), ctx.get("cost_text_mem", "n/a"), len(fp["named_families"]), ctx.get("cost_text_s", "n/a")))
    return _res("P1", [
        _part("P1a", "visible footprint (window start, worker flags, day-key date)", "NOT AFFECTED" if visible_clean else "AFFECTED", facts_a,
              {"day_start_mismatch_cards": fp["day_start_mismatch_cards"], "mixed_start": len(fp["mixed_start_catalogs"]), "flags_unexplained": len(fp["flags_unexplained_catalogs"])}),
        _part("P1b", "unseen part: a changed config under an unchanged key", "NOT MEASURABLE", facts_b, {"named_key_catalogs": fp["named_key_catalogs"], "named_key_cards": fp["named_key_cards"]}),
    ], predict, [plan], {"fp": fp})


def run_p2(ctx: dict) -> dict:
    dirs = [d for d in ctx["tick_dirs"] if os.path.isdir(d)]
    tt = tick_time_types(dirs)
    n_us = sum(v for k, v in tt["types"].items() if "[us]" in k)
    n_ns = sum(v for k, v in tt["types"].items() if "[ns]" in k)
    facts_a = ["tick parquet files read: %d in %d directories (%s); unreadable: %d" % (tt["files"], len(dirs), ", ".join(dirs), len(tt["unreadable"])),
               "type of the 'time' column: %s" % _counter_text(tt["types"]),
               "timestamp[us] files (the engine would read microseconds as nanoseconds): %d; timestamp[ns]: %d" % (n_us, n_ns)]
    other = {k: v for k, v in tt["types"].items() if "[ns]" not in k and "[us]" not in k}
    label_a = "AFFECTED" if n_us else ("NOT AFFECTED" if n_ns and not other else "NOT MEASURABLE")
    if other:
        facts_a.append("time columns of another type (not classified as [ns] or [us]): %s" % _counter_text(other))
    names = ["T173_HOLDOUT_AUDNZD", "T173_HOLDOUT_EURCAD"]
    pres = catalogs_present(ctx["catalog"], names)
    reps = [os.path.basename(p) for p in sorted(glob.glob(os.path.join(ctx["reports"], "T173_holdout_*.txt")))]
    facts_b = ["catalogs of the published holdout reports (%s) present in run_catalog: %s" % (", ".join(reps), ", ".join("%s %s" % (k, "yes" if v else "NO") for k, v in sorted(pres.items())))]
    if all(pres.values()):
        idx = [r for r in ctx_index(ctx) if r["cat"] in names and not r.get("bad")]
        from leg_key import parse_key
        cf = t173_conflicts(idx, parse_key)
        facts_b.append("addresses carried by two recipe fingerprints: %d" % len(cf))
        label_b = "AFFECTED" if cf else "NOT AFFECTED"
    else:
        label_b = "NOT MEASURABLE"
        facts_b.append("the cards that could show two recipes at one address are not on this machine (the free-C: sweep removed them or they live on the farm)")
    predict = [("tick files with timestamp[us] = 0 and at least 100 tick files", tick_clause(n_us, tt["files"]), "%d [us] of %d tick files" % (n_us, tt["files"])),
               ("T173_HOLDOUT catalogs present = 0 of 2", sum(1 for v in pres.values() if v) == 0, "%d of 2" % sum(1 for v in pres.values() if v))]
    plans = []
    if label_b == "NOT MEASURABLE":
        plans.append("PLAN R2 (T173 holdout catalogs; one ssh listing, then a local run of the probe; the duty session does the ssh): "
                     "`ssh worker@192.0.2.40 \"ls -d /data*/run_catalog/T173_HOLDOUT_* /home/worker/setka/run_catalog/T173_HOLDOUT_* 2>&1\"`. If the two catalogs exist, copy them (robocopy-style, "
                     "read only) into an EMPTY directory <D>/run_catalog and run `python -X utf8 scripts/t506_exposure_recount.py --t173-root <D>/run_catalog`, which prints the addresses "
                     "(arm, window) carried by two recipe fingerprints. If they do not exist, the pair stays NOT MEASURABLE and the cure is a re-run of the two holdouts (2 symbols x their arms and windows) "
                     "on the farm with the fixed loader; its cost is not estimated here (no card of the holdout is on disk).")
    return _res("P2", [_part("P2a", "the [us] tape (latent)", label_a, facts_a, {"us": n_us, "ns": n_ns, "files": tt["files"]}),
                       _part("P2b", "t173 arms.json fingerprint ignored", label_b, facts_b, {"present": sum(1 for v in pres.values() if v)})], predict, plans, {"tt": tt})


def run_p3(ctx: dict) -> dict:
    keys = ("windows", "with_sidecar", "pairs", "pairs_wide_trustworthy", "unlisted_gaps", "unlisted_signed", "unlisted_inside", "unlisted_inside_nonholiday", "unlisted_boundary", "danger_gaps")
    tot = {k: 0 for k in keys}
    per, facts, symbols, danger = [], [], set(), []
    for d in ctx["tick_dirs"]:
        wins = load_cache_windows(d)
        if not wins:
            facts.append("%s: no tick windows" % d)
            continue
        c = cache_census(wins)
        per.append((d, c))
        symbols |= {w["sym"] for w in wins}
        for k in keys:
            tot[k] += c[k]
        danger += c["danger_pairs"]
        facts.append("%s: %d windows, %d with a sidecar, %d nested pairs (%d with a trustworthy wide window); unlisted gaps %d = inside the narrow span %d (of them without a holiday label %d) + crossing its boundary %d; "
                     "inside, no holiday label, wide window trustworthy: %d" % (d, c["windows"], c["with_sidecar"], c["pairs"], c["pairs_wide_trustworthy"], c["unlisted_gaps"], c["unlisted_inside"],
                                                                             c["unlisted_inside_nonholiday"], c["unlisted_boundary"], c["danger_gaps"]))
    facts.append("together: %d windows, %d with a sidecar, %d symbols, %d nested pairs, %d with a trustworthy wide window; unlisted gaps %d (in a signed wide window %d)" % (
        tot["windows"], tot["with_sidecar"], len(symbols), tot["pairs"], tot["pairs_wide_trustworthy"], tot["unlisted_gaps"], tot["unlisted_signed"]))
    facts.append("the dangerous class - a gap INSIDE the narrow span, with no holiday label, in a wide window the loader would pick (trustworthy), absent from the narrow sidecar: %d gaps in %d pairs" % (tot["danger_gaps"], len(danger)))
    for n, w, k in danger[:6]:
        facts.append("  danger: narrow %s, wide %s, %d gap(s)" % (n, w, k))
    main = per[0][1] if per else None
    if main is not None:
        facts.append("the main cache alone (the one the live lab runs use, %s): %d windows, %d nested pairs, %d unlisted gaps" % (per[0][0], main["with_sidecar"], main["pairs"], main["unlisted_gaps"]))
    facts.append("a crossing-boundary gap is an artifact of the narrow window: its ticks end at the cut, so no tick-to-tick gap is seen; a holiday-labelled gap is a known closure the wide sidecar names")
    if not tot["pairs"]:
        label = "NOT MEASURABLE"
    elif tot["danger_gaps"]:
        label = "AFFECTED"
    else:
        label = "NOT AFFECTED"
    predict = [("windows with a sidecar between 49 and 90 (the three directories together)", in_band(tot["with_sidecar"], *BAND_P3_WINDOWS), "%d (the main cache alone: %s)" % (tot["with_sidecar"], main["with_sidecar"] if main else "n/a")),
               ("nested pairs between 25 and 60 (together)", in_band(tot["pairs"], *BAND_P3_PAIRS), "%d (the main cache alone: %s)" % (tot["pairs"], main["pairs"] if main else "n/a")),
               ("pairs with an unlisted gap = 0 (together)", tot["unlisted_gaps"] == 0, "%d gaps (the main cache alone: %s)" % (tot["unlisted_gaps"], main["unlisted_gaps"] if main else "n/a"))]
    return _res("P3", [_part("P3", "loader widest window against the gate's smallest", label, facts, {k: tot[k] for k in keys})], predict, [], {"tot": tot, "per": per})


def ctx_census(ctx: dict) -> dict:
    if "census" not in ctx:
        mans = read_manifests(ctx["catalog"])
        ctx["census"] = manifests_census(mans, ctx_index(ctx))
        ctx["mans"] = mans
    return ctx["census"]


def run_p4(ctx: dict) -> dict:
    cs = ctx_census(ctx)
    codes = collections.Counter(c.split(":")[0] for v in cs["pad_problems"].values() for c in v)
    facts = ["manifests of T215_ROBO / ROBOFAST / REALMONEY / CENT: %d (%s), unreadable %d" % (cs["manifests"], _counter_text(cs["by_profile"]), len(cs["unreadable"])),
             "manifests with a pad problem: %d%s" % (len(cs["pad_problems"]), (" (" + _counter_text(codes) + ")") if codes else ""),
             "pad missing or not positive: %d; realmoney arm pad different from the manifest pad: %d; control arm with a pad: %d; pad not recomputable from the manifest's own book and tape spreads: %d" % (
                 codes.get("pad_missing_or_nonpositive", 0), codes.get("arm_pad_mismatch", 0), codes.get("control_carries_pad", 0), codes.get("pad_not_recomputable", 0))]
    for c, v in list(sorted(cs["pad_problems"].items()))[:6]:
        facts.append("  %s: %s" % (c, ", ".join(v)))
    label = "NOT AFFECTED" if not cs["pad_problems"] and not cs["unreadable"] and cs["manifests"] else ("AFFECTED" if cs["pad_problems"] else "NOT MEASURABLE")
    predict = [("pad missing or <= 0: 0", codes.get("pad_missing_or_nonpositive", 0) == 0, "%d" % codes.get("pad_missing_or_nonpositive", 0)),
               ("realmoney arm pad different from the manifest pad: 0", codes.get("arm_pad_mismatch", 0) == 0, "%d" % codes.get("arm_pad_mismatch", 0)),
               ("control arm with a pad: 0", codes.get("control_carries_pad", 0) == 0, "%d" % codes.get("control_carries_pad", 0)),
               ("pad not recomputable: 0", codes.get("pad_not_recomputable", 0) == 0, "%d" % codes.get("pad_not_recomputable", 0))]
    return _res("P4", [_part("P4", "pad dropped silently", label, facts, {"manifests": cs["manifests"], "problems": len(cs["pad_problems"])})], predict)


def run_p5(ctx: dict) -> dict:
    cs = ctx_census(ctx)
    cp = cs["card_problems"]
    facts_a = ["cards of the 65-manifest catalogs compared with their manifest: %d" % cs["cards"],
               "disagreeing with the manifest on window start: %d, window end: %d, reference-deposit flag: %d, account-leverage flag: %d" % (cp.get("window_start", 0), cp.get("window_end", 0), cp.get("deposit_flag", 0), cp.get("leverage_flag", 0))]
    for c, k, codes in cs["card_problem_cards"][:8]:
        facts_a.append("  %s/%s: %s" % (c, k, ", ".join(codes)))
    label_a = "NOT AFFECTED" if not cs["card_problem_cards"] and cs["cards"] else ("AFFECTED" if cs["card_problem_cards"] else "NOT MEASURABLE")
    facts_b = ["the pad is not written on a study card; manifests that record fingerprints (written by the fixed driver): %d of %d" % (cs["fingerprints_recorded"], cs["manifests"]),
               "manifests whose pad is recomputable from their own book and tape spreads: %d of %d (consistency of the manifest with itself; it cannot show which pad a card was computed with)" % (cs["manifests"] - sum(1 for v in cs["pad_problems"].values() if "pad_not_recomputable" in v), cs["manifests"])]
    predict = [("cards disagreeing with their manifest on window, deposit or leverage: 0", not cs["card_problem_cards"], "%d of %d" % (len(cs["card_problem_cards"]), cs["cards"])),
               ("the pad part is NOT MEASURABLE by a footprint", True, "no pad field on the card")]
    plans = ["PLAN R3 (pad replay; farm; the duty session launches it). For one leg per profile (robo, cent, alfa) take the stored realmoney card; rebuild the job from the manifest "
             "(arms.realmoney, worker flags from the card header, window from the manifest) and run it through study.dispatch_configs into an EMPTY scratch catalog_dir twice: with the "
             "manifest pad and with the manifest pad + 0.10; the stored card must equal the first run bit for bit (net_profit_liquidation, trades, cycles, equity_max_drawdown) and differ "
             "from the second. 6 cells; same memory and time as plan R1."]
    return _res("P5", [_part("P5a", "visible footprint (window, deposit, leverage against the manifest)", label_a, facts_a, {"cards": cs["cards"], "bad": len(cs["card_problem_cards"])}),
                       _part("P5b", "the pad itself", "NOT MEASURABLE", facts_b, {"fingerprints": cs["fingerprints_recorded"]})], predict, plans)


def run_p6(ctx: dict) -> dict:
    sizes = t260_catalog_sizes(ctx_index(ctx))
    rows, facts = [], []
    for p in sorted(glob.glob(os.path.join(ctx["reports"], "T260_daily_*.txt"))):
        if not re.match(r"^T260_daily_[A-Z]{6}\.txt$", os.path.basename(p)):
            continue
        with io.open(p, encoding="utf-8") as f:
            rep = parse_t260_report(f.read())
        if rep is None:
            facts.append("%s: header does not parse" % os.path.basename(p))
            rows.append({"status": "unparsed"})
            continue
        c = classify_t260_report(rep, sizes)
        rows.append(c)
        facts.append("%s: months %d, starts %d, T260_DAILY_%s holds %s cards (%s percent more), status %s" % (os.path.basename(p), c["months"], c["starts"], c["sym"], c["home_cards"], c["gap_pct"], c["status"]))
    bad = [r for r in rows if r.get("status") != "consistent"]
    within2 = sum(1 for r in rows if r.get("gap_pct") is not None and 0 <= r["gap_pct"] <= P6_WITHIN_PCT)
    label = "NOT AFFECTED" if rows and not bad else ("AFFECTED" if bad else "NOT MEASURABLE")
    facts.insert(0, "published robo-named reports read: %d; mislabelled or unparsed: %d" % (len(rows), len(bad)))
    facts.append("no profile-named report (T260_daily_<SYM>_cent / _alfa / _M24) exists in docs/reports: %s" % ("true" if not glob.glob(os.path.join(ctx["reports"], "T260_daily_*_*.txt")) else "FALSE"))
    predict = [("all 8 reports say 12 months", months_clause(rows), "%d of %d" % (sum(1 for r in rows if r.get("months") == 12), len(rows))),
               ("start count within 0..2 percent of the robo catalog in every report", within2 == len(rows), "%d of %d within 2 percent (largest gap %s percent)" % (within2, len(rows), max([r["gap_pct"] for r in rows if r.get("gap_pct") is not None] or [None]))),
               ("mislabelled reports = 0", not bad, "%d of %d" % (len(bad), len(rows)))]
    return _res("P6", [_part("P6", "--report ignores profile and months", label, facts, {"reports": len(rows), "bad": len(bad)})], predict)


def ctx_t399(ctx: dict):
    """(module, legs of the published report, cards, head, published text) - loaded once."""
    if "t399" not in ctx:
        import t399_gross_summary as T
        with io.open(os.path.join(ctx["reports"], "T399_gross_summary.txt"), encoding="utf-8") as f:
            pub = f.read()
        syms = published_leg_symbols(pub)
        legs, cards, head = T.load_legs(verbose=False)
        keep = [i for i, l in enumerate(legs) if l["symbol"] in set(syms)]
        ctx["t399"] = (T, [legs[i] for i in keep], [cards[i] for i in keep], head, pub, syms)
    return ctx["t399"]


def worst_hour_in_last_month(flo: dict, hi_old: int) -> bool:
    """True when the lowest floating hour of a leg lies in the month the old window end cut off (its first hour, hi_old - 1, included)."""
    if not flo:
        return False
    return min(flo, key=lambda h: flo[h]) >= hi_old - 1


def changed_floor_legs(shifts: list) -> list:
    """[(symbol, shift)] whose floor moved when the window end was fixed; a floor that rose from zero counts, missing hours do not."""
    return [(s, sh) for s, sh in shifts if sh.get("state") in ("ok", "zero_old") and sh["abs"] != 0]


def shift_text(symbol: str, sh: dict) -> str:
    if sh["state"] == "ok":
        return "%s %+.2f%%" % (symbol, 100.0 * sh["rel"])
    return "%s %+.2f (from a zero floor)" % (symbol, sh["abs"])


def run_p7(ctx: dict) -> dict:
    T, legs, cards, head, pub, syms = ctx_t399(ctx)
    all_months = sorted({k for l in legs for k in l["monthly"]})
    lo, hi_fixed, t_mid = T.window_bounds(all_months)
    hi_old = hi_all_old(all_months, T.month_epoch)
    same_fixed = hi_fixed == hi_all_fixed(all_months, T.month_epoch, T.month_after)
    facts = ["published legs found in today's registry: %d of %d (%s)" % (len(legs), len(syms), ", ".join(l["symbol"] for l in legs)),
             "window months %s..%s; hi_all old %d, fixed %d (%s), the module's window_bounds agrees with the fixed formula: %s" % (all_months[0], all_months[-1], hi_old, hi_fixed,
                                                                                            dt.datetime.utcfromtimestamp(hi_fixed).strftime("%Y-%m-%d"), same_fixed)]
    # per-leg floors of half B and the date of the worst floating hour
    in_last = 0
    shifts = []
    for l in legs:
        f_old = T.floor_of(l["flo"], l["mar"], t_mid, hi_old)
        f_new = T.floor_of(l["flo"], l["mar"], t_mid, hi_fixed)
        sh = floor_shift(f_old.floor if f_old else None, f_new.floor if f_new else None)
        shifts.append((l["symbol"], sh))
        if worst_hour_in_last_month(l["flo"], hi_old):
            in_last += 1
    changed = changed_floor_legs(shifts)
    facts.append("half-B floor of each leg over the old and the fixed window: %d legs, %d change%s; legs whose worst floating hour lies in the last month: %d" % (
        len(shifts), len(changed), (" (" + ", ".join(shift_text(s, sh) for s, sh in changed[:6]) + ")") if changed else "", in_last))
    # the joint floor of the whole published basket in half B
    jf, jm = T.joint_curves(legs, [l["symbol"] for l in legs])
    j_old, j_new = T.floor_of(jf, jm, t_mid, hi_old), T.floor_of(jf, jm, t_mid, hi_fixed)
    facts.append("joint half-B floor of all %d legs: old %.2f, fixed %.2f" % (len(legs), j_old.floor, j_new.floor))
    # the full renders
    cache = ctx.get("t399_cache") or ""
    po, pn = os.path.join(cache, "t399_old17.txt"), os.path.join(cache, "t399_new17.txt")
    if cache and os.path.exists(po) and os.path.exists(pn):
        with io.open(po, encoding="utf-8") as f:
            text_old = f.read()
        with io.open(pn, encoding="utf-8") as f:
            text_new = f.read()
        src = "read from the cache %s (md5 %s / %s)" % (cache, hashlib.md5(text_old.encode("utf-8")).hexdigest()[:12], hashlib.md5(text_new.encode("utf-8")).hexdigest()[:12])
        fired, fire_fact = None, "the old window end reached the render: not checked (the renders were read from the cache)"
    else:
        orig = T.window_bounds
        seen_hi = []

        def old_bounds(am):
            lo_, _hi, mid_ = orig(am)
            hi_ = hi_all_old(am, T.month_epoch)
            seen_hi.append(hi_)
            return lo_, hi_, mid_
        T.window_bounds = old_bounds
        try:
            text_old, _d1 = T.render(legs, cards, head, T.DEFAULT_SIZES, T.DEFAULT_PERMS)
        finally:
            T.window_bounds = orig
        text_new, _d2 = T.render(legs, cards, head, T.DEFAULT_SIZES, T.DEFAULT_PERMS)
        src = "rendered now (200 permutations each)"
        fired = bool(seen_hi)
        fire_fact = "the old window end reached the render: window_bounds was called %d time(s) during the old render, hi_all seen %s" % (len(seen_hi), sorted(set(seen_hi)))
        if cache:
            os.makedirs(cache, exist_ok=True)
            with io.open(po, "w", encoding="utf-8", newline="\n") as f:
                f.write(text_old)
            with io.open(pn, "w", encoding="utf-8", newline="\n") as f:
                f.write(text_new)
    nl = lambda s: s.replace(chr(13) + chr(10), chr(10)).split(chr(10))
    a, b, c = nl(text_old), nl(text_new), nl(pub)
    d = diff_lines(a, b)
    found_old, found_new = lines_found(a, c), lines_found(b, c)
    facts.append("renders (%s): old %d lines, fixed %d lines, published %d lines" % (src, len(a), len(b), len(c)))
    facts.append(fire_fact)
    facts.append("old-window render lines found in the published text: %d of %d; fixed-window render lines found in it: %d of %d" % (found_old, len(a), found_new, len(b)))
    facts.append("lines that differ between the old-window and the fixed-window render: %d" % len(d))
    for i, x, y in d[:10]:
        facts.append("  line %d old: %s" % (i, x.strip()[:130]))
        facts.append("  line %d new: %s" % (i, y.strip()[:130]))
    reproduces = found_old == len(a)
    label = "NOT AFFECTED" if reproduces and not d else ("AFFECTED" if reproduces and d else "NOT MEASURABLE")
    if not reproduces:
        facts.append("the old-window render does NOT reproduce the published text, so the diff cannot be read as the published numbers' shift")
    if fired is False:
        label = "NOT MEASURABLE"
        facts.append("the patched window end was never asked for during the old render, so the two renders do not differ by the window: no reading")
    predict = [("floor lines of half B differ in fewer than a quarter of the cells", quarter_clause(len(changed), len(legs)), "%d of %d legs" % (len(changed), len(legs))),
               ("number of changed lines between 3 and 25", in_band(len(d), *BAND_P7_CHANGED_LINES), "%d" % len(d)),
               ("the selection verdict word is the same everywhere", not any("ЧИТАТЬ ТАК" in (x + y) for _i, x, y in d), "%d changed lines mention the verdict" % sum(1 for _i, x, y in d if "ЧИТАТЬ ТАК" in (x + y)))]
    return _res("P7", [_part("P7", "the last month leaves the half-B floor", label, facts, {"changed_lines": len(d), "reproduces": reproduces, "found_old": found_old, "lines": len(a)})], predict, [], {"diff": d[:40]})


def nav_income_factory(T, legs: list, all_months: list):
    """income_in replaced by the calendar-NAV reading of a half: the sum of nav_monthly months inside [lo, hi); a call without
    bounds (the whole window) keeps the original sub_periods total, which equals the liquidation."""
    orig = T.income_in
    cache = {}

    def nav_of(l):
        if l["symbol"] not in cache:
            cache[l["symbol"]] = T.nav_monthly(l["cycles"], l["cur"], all_months)
        return cache[l["symbol"]]

    def income_nav(l, lo=None, hi=None):
        if lo is None and hi is None:
            return orig(l, lo, hi)
        return sum(v for k, v in nav_of(l).items() if (lo is None or T.month_epoch(k) >= lo) and (hi is None or T.month_epoch(k) < hi))
    return orig, income_nav


def run_p8(ctx: dict) -> dict:
    T, legs, cards, head, pub, syms = ctx_t399(ctx)
    sel = published_selection(pub)
    facts = []
    if sel is None:
        return _res("P8", [_part("P8a", "one-sided significance printed as 'works'", "NOT MEASURABLE", ["the selection block of the published report does not parse"])], [])
    old, new = selection_rule_old(sel["sig"], sel["n_cells"]), selection_rule_fixed(sel["sig"])
    facts.append("published selection block: %d cells, significant %d (%s); printed branch: %s" % (sel["n_cells"], len(sel["sig"]), ", ".join(sel["sig"]) or "none", sel["branch"]))
    facts.append("old rule gives %s, fixed rule gives %s; the printed branch equals the fixed rule: %s" % (old, new, sel["branch"] == new))
    k_bite = min_bite_cells(sel["n_cells"])
    facts.append("the defect would have bitten with %s one-sided cells of %d (the old rule prints '%s' for them, the fixed rule 'one_side'); the report has %d"
                 % (k_bite, sel["n_cells"], selection_rule_old(["%d:S" % i for i in range(k_bite)], sel["n_cells"]) if k_bite else "n/a", len(sel["sig"])))
    label_a = "NOT AFFECTED" if sel["branch"] == new else "AFFECTED"
    # H8: half incomes by sub_periods against calendar NAV
    all_months = sorted({k for l in legs for k in l["monthly"]})
    lo, hi, t_mid = T.window_bounds(all_months)
    orig_income, income_nav = nav_income_factory(T, legs, all_months)
    rows = []
    for l in legs:
        rows.append((l["symbol"], orig_income(l, lo, t_mid), income_nav(l, lo, t_mid), orig_income(l, t_mid, hi), income_nav(l, t_mid, hi)))
    big = h8_big_legs(rows)
    flips = h8_sign_flips(rows)
    facts_b = ["half A / half B income by sub_periods (published reading) against calendar NAV, %d legs: legs whose half income differs by more than 10 percent: %d; legs where the sign of a half flips: %d" % (len(rows), len(big), len(flips))]
    for r in h8_order(rows)[:6]:
        facts_b.append("  " + h8_leg_line(r))
    # the full re-render with the NAV reading of the halves, against the published text
    cache = ctx.get("t399_cache") or ""
    pn = os.path.join(cache, "t399_nav17.txt")
    if cache and os.path.exists(pn):
        with io.open(pn, encoding="utf-8") as f:
            text_nav = f.read()
        src = "read from the cache (md5 %s)" % hashlib.md5(text_nav.encode("utf-8")).hexdigest()[:12]
        fired8, fire8 = None, "the calendar-NAV reading reached the render: not checked (the render was read from the cache)"
    else:
        calls8 = []

        def counting(l, lo=None, hi=None):
            if lo is not None or hi is not None:
                calls8.append(1)
            return income_nav(l, lo, hi)
        T.income_in = counting
        try:
            text_nav, _d = T.render(legs, cards, head, T.DEFAULT_SIZES, T.DEFAULT_PERMS)
        finally:
            T.income_in = orig_income
        src = "rendered now (200 permutations)"
        fired8 = bool(calls8)
        fire8 = "the calendar-NAV reading reached the render: income_in was asked for a half window %d time(s) during the render" % len(calls8)
        if cache:
            os.makedirs(cache, exist_ok=True)
            with io.open(pn, "w", encoding="utf-8", newline="\n") as f:
                f.write(text_nav)
    nl = lambda s: s.replace(chr(13) + chr(10), chr(10)).split(chr(10))
    a, c = nl(text_nav), nl(pub)
    d = diff_lines(a, c)
    sel_nav = published_selection(text_nav)
    facts_b.append("re-render of the gross summary with the halves read as calendar NAV (%s): %d lines, the published text has %d; lines that differ from the published text: %d" % (src, len(a), len(c), len(d)))
    if sel_nav:
        facts_b.append("selection block under the NAV reading: %d cells, significant %d (%s), branch %s; published: significant %d (%s), branch %s" % (
            sel_nav["n_cells"], len(sel_nav["sig"]), ", ".join(sel_nav["sig"]) or "none", sel_nav["branch"], len(sel["sig"]), ", ".join(sel["sig"]) or "none", sel["branch"]))
    shown = 0
    for i, x, y in d:
        if shown >= 12:
            break
        facts_b.append("  line %d published: %s" % (i, y.strip()[:120]))
        facts_b.append("  line %d NAV halves: %s" % (i, x.strip()[:120]))
        shown += 1
    if len(d) > shown:
        facts_b.append("  ... and %d more differing lines not shown" % (len(d) - shown))
    branch_same = bool(sel_nav) and sel_nav["branch"] == sel["branch"]
    cells_same = bool(sel_nav) and sel_nav["sig"] == sel["sig"]
    pv_pub, pv_nav = rule_p_values(pub), rule_p_values(text_nav)
    fz_pub, fz_nav = fuse_state(pub), fuse_state(text_nav)
    facts_b.append("p of the 'rule beats a random composition' test per cell, published: %s; calendar-NAV halves: %s" % (
        ", ".join("%.3f" % p for _k, _n, p in pv_pub) or "none", ", ".join("%.3f" % p for _k, _n, p in pv_nav) or "none"))
    moves = fuse_moves(fz_pub["seq"], fz_nav["seq"])
    facts_b.append("0.6 fuse lines in the order printed: published %d clean and %d fired; calendar-NAV halves %d clean and %d fired; %s" % (
        fz_pub["clean"], len(fz_pub["fired"]), fz_nav["clean"], len(fz_nav["fired"]),
        ("cells that move to 'fired': %d, to 'clean': %d%s" % (moves["to_fired"], moves["to_clean"], (" (first: " + moves["first_to_fired"][:90] + ")") if moves["first_to_fired"] else ""))
        if moves is not None else "the two readings print a different number of fuse lines"))
    label_b = "AFFECTED" if d else "NOT AFFECTED"
    facts_b.append(fire8)
    if fired8 is False:
        label_b = "NOT MEASURABLE"
        facts_b.append("the NAV reading was never asked for a half window during the render, so the render is the published reading again: no reading")
    facts_b.append("reading: %s" % (("the published lines move under the calendar-NAV halves; the verdict branch %s, the significant cells %s" % (
        "STANDS" if branch_same else "CHANGES", "stand" if cells_same else "CHANGE")) if d else "no printed line moves"))
    predict = [("(H9) the published branch agrees with the fixed rule", sel["branch"] == new, "branch %s, fixed rule %s" % (sel["branch"], new))]
    corr = h8_correction_ru(rows, sel, sel_nav, pv_pub, pv_nav, fz_pub, fz_nav, len(d), len(c), moves) if d and sel_nav else []
    return _res("P8", [_part("P8a", "H9: one-sided significance printed as 'works'", label_a, facts, {"agree": sel["branch"] == new}),
                       _part("P8b", "H8: half incomes by sub_periods against calendar NAV", label_b, facts_b,
                             {"big_legs": len(big), "sign_flips": len(flips), "legs": len(rows), "changed_lines": len(d), "lines": len(c), "branch_stands": branch_same,
                              "cells": sel["n_cells"], "sig_published": len(sel["sig"]), "sig_nav": len(sel_nav["sig"]) if sel_nav else None})], predict, [],
                {"h8_rows": rows, "h8_diff": d[:60], "correction": {"P8b": {"lines": corr, "supersedes": ["T-399.1"], "id": "T-506.3", "sym": "17 ног T-399", "win": "2022-06-01..2026-07-15",
                                                                           "q": "половины окна/window halves, доход подпериодов/sub_periods income, календарная переоценка/calendar NAV, отбор состава/composition selection, предохранитель 0.6/fuse 0.6",
                                                                           "metric": "доход половины, доход/пол вне выборки, p клеток, значимых клеток",
                                                                           "headline": "ПОЛОВИНЫ ОКНА T-399 ПО ПОДПЕРИОДАМ КАРТОЧКИ И ПО КАЛЕНДАРНОЙ ПЕРЕОЦЕНКЕ ДАЮТ РАЗНЫЕ ДОХОДЫ: ПРИ ЧТЕНИИ ПО КАЛЕНДАРЮ ЗНАЧИМЫХ КЛЕТОК ОТБОРА СОСТАВА МЕНЬШЕ, А КЛЕТКИ ПРЕДОХРАНИТЕЛЯ 0.6 ПЕРЕСТАВЛЯЮТСЯ; ВЕРДИКТ 'ОТБОР СОСТАВА НЕ УСТАНОВЛЕН' СТОИТ"}}})


def real_champion_rid(sym: str) -> str:
    """run_id8 of the symbol's effective champion (scripts/champions.py), '' when the registry has none or the symbol is banned."""
    try:
        from champions import effective
        return str(effective(sym).get("run_id") or "")
    except Exception:                                                # noqa: BLE001 - a banned symbol raises SymbolBanned, which is neither SystemExit nor KeyError
        return ""


def run_p9(ctx: dict) -> dict:
    cat = ctx["catalog"]
    names = [d for d in os.listdir(cat) if os.path.isdir(os.path.join(cat, d))]
    have = lambda n: os.path.exists(os.path.join(cat, n, "manifest.json")) and os.path.exists(os.path.join(cat, n, "realmoney.json"))
    groups = plank_groups(names, have)
    rid = ctx.get("champion_rid") or real_champion_rid
    fnd = plank_findings(groups, rid)
    facts = ["catalogs with manifest and realmoney.json per profile: %s; symbol groups: %d" % (", ".join("%s %d" % (p, sum(len(v) for v in g.values())) for p, g in sorted(groups.items())), fnd["symbols_total"]),
             "symbols with two or more catalogs in a profile: %d; old pick different from the champion's catalog: %d; champion not among the catalogs: %d" % (len(fnd["multi"]), len(fnd["disagree"]), len(fnd["no_champion"]))]
    for prof, sym, ns, old, champ in fnd["multi"]:
        facts.append("  %s %s: catalogs %s; old pick %s; champion's catalog %s" % (prof, sym, ", ".join(n.split("__")[-1] for n in ns), old.split("__")[-1], (champ or "-").split("__")[-1]))
    # published rows against the champion
    pub_bad, pub_n = [], 0
    for prof in PLANK_PROFILES:
        pj = os.path.join(ctx["reports"], "T215_plank_%s.json" % prof)
        if not os.path.exists(pj):
            continue
        with io.open(pj, encoding="utf-8") as f:
            rows = json.load(f)
        for r in rows if isinstance(rows, list) else []:
            pub_n += 1
            want = rid(str(r.get("symbol")))
            if want and str(r.get("run_id")) != want:
                pub_bad.append((prof, r.get("symbol"), r.get("run_id"), want))
    facts.append("published plank rows read: %d; rows whose run id is not the symbol's effective champion today: %d%s" % (pub_n, len(pub_bad), (" (" + ", ".join("%s %s %s vs %s" % x for x in pub_bad[:5]) + ")") if pub_bad else ""))
    label = "NOT AFFECTED" if not fnd["disagree"] and not fnd["no_champion"] and not pub_bad and fnd["symbols_total"] else ("AFFECTED" if fnd["disagree"] or pub_bad else "NOT MEASURABLE")
    predict = [("symbols with two or more catalogs between 1 and 3", in_band(len(fnd["multi"]), *BAND_P9_MULTI), "%d" % len(fnd["multi"])),
               ("old pick different from the champion's catalog: 0", not fnd["disagree"], "%d" % len(fnd["disagree"]))]
    return _res("P9", [_part("P9", "the last catalog in glob order", label, facts, {"multi": len(fnd["multi"]), "disagree": len(fnd["disagree"]), "pub_bad": len(pub_bad)})], predict)


def run_p10(ctx: dict) -> dict:
    with io.open(os.path.join(ctx["reports"], "T409_reach_vs_target.txt"), encoding="utf-8") as f:
        rep = parse_t409_report(f.read())
    cl = t409_claims(rep)
    facts = ["published numbers: p on the number of wins %s, p on the mean |rho(R)| %s, cells with R >= 1: %s of %s, absolute-threshold rho %s, depths in the decomposition table: %d" % (
        rep["p_wins"], rep["p_mean"], rep["ge1"], rep["cells"], ", ".join("%+.3f" % x for x in rep["abs_rhos"]), len(rep["depths"]))]
    for cid, sentence, what in T409_SENTENCES:
        row = [c for c in cl if c[0] == cid][0]
        facts.append("%s printed=%s  claim: %s  -> %s; exactly %s, within 0.01 %s" % (cid, row[1], what, row[4], "holds" if row[2] else "FAILS", "holds" if row[3] else "FAILS"))
    exact = sum(1 for c in cl if c[1] and c[2])
    tol = sum(1 for c in cl if c[1] and c[3])
    printed = sum(1 for c in cl if c[1])
    label = "NOT AFFECTED" if printed and tol == printed else ("AFFECTED" if printed else "NOT MEASURABLE")
    predict = [("sentences that agree exactly: 3 of 4", exact == P10_EXACT, "%d of %d printed" % (exact, printed)),
               ("sentences that agree within 0.01: 4 of 4", tol == len(T409_SENTENCES), "%d of %d printed" % (tol, printed))]
    return _res("P10", [_part("P10", "verdict prose hard-coded", label, facts, {"exact": exact, "tol": tol, "printed": printed})], predict)


RUNNERS = {"P1": run_p1, "P2": run_p2, "P3": run_p3, "P4": run_p4, "P5": run_p5, "P6": run_p6, "P7": run_p7, "P8": run_p8, "P9": run_p9, "P10": run_p10}


# ================================================================================================ the report
CENSUS_ROW = {"P1": 1, "P2": 2, "P3": 3, "P4": 4, "P5": 5, "P6": 8, "P7": 10, "P8": 12, "P9": 13, "P10": 15}


def exposed_ids(lines_text: str, row: int) -> list:
    """[(tier, id)] of the FINDINGS units listed under the census row [row] of defect_exposure_lines.txt, in the order printed."""
    out, inside = [], False
    for ln in lines_text.replace(chr(13) + chr(10), chr(10)).split(chr(10)):
        m = re.match(r"^\[(\d+)\] ", ln)
        if m:
            inside = int(m.group(1)) == row
            continue
        if inside:
            r = re.match(r"^   ([phnS]) \S+\s+(\S+)\s", ln)
            if r:
                out.append((r.group(1), r.group(2)))
    return out


TABLE_NUM_WIDTH = 95


def clip_items(text: str, width: int) -> str:
    """Cut a '; '-separated list to at most `width` characters at a separator, never inside an item; '...' marks the cut."""
    if len(text) <= width:
        return text
    cut = text[:width].rfind("; ")
    return (text[:cut] if cut > 0 else text[:width]) + "; ..."


def score_predictions(predict: list) -> str:
    hit = sum(1 for _c, h, _m in predict if h)
    return "%d of %d clauses hit" % (hit, len(predict))


def _wrap(text: str, width: int = 150, indent: str = "   ") -> list:
    import textwrap
    return textwrap.wrap(text, width=width, initial_indent=indent, subsequent_indent=indent) or [indent]


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def operator_paragraph(results: dict) -> list:
    """The plain-Russian paragraph after the numbers; guesses carry the word ДОГАДКА. Numbers come from the results."""
    parts = [p for pid in PAIR_IDS if pid in results for p in results[pid]["parts"]]
    n_not = sum(1 for p in parts if p["label"] == "NOT AFFECTED")
    n_aff = sum(1 for p in parts if p["label"] == "AFFECTED")
    n_nm = sum(1 for p in parts if p["label"] == "NOT MEASURABLE")
    L = []
    L.append("ПРОСТЫМ ЯЗЫКОМ, ДЛЯ ОПЕРАТОРА. Я взял десять пар из начала очереди переписи (дефектный прибор и числа, которые на нём считались) и по каждой сделал самый дешёвый замер, "
             "который отличает «число испорчено» от «число не тронуто». Частей замера вышло %d: не затронуто %d, затронуто %d, по имеющимся документам не измерить %d." % (len(parts), n_not, n_aff, n_nm))
    if "P7" in results:
        p7 = results["P7"]["parts"][0]
        L.append("Самый наглядный результат - отчёт T-399 (готовые портфели для трейдера). Дефект выкидывал последний месяц из пола второй половины окна. Я перерисовал отчёт на тех же 17 ногах "
                 "дважды, со старым окном и с исправленным: старый вариант воспроизводит опубликованный текст в %d строках из %d, а между старым и исправленным различий строк: %d. "
                 "То есть опубликованные числа T-399 от этого дефекта не изменились." % (p7["num"].get("found_old", 0), p7["num"].get("lines", 0), p7["num"].get("changed_lines", -1)))
    if "P8" in results and len(results["P8"]["parts"]) > 1 and results["P8"]["parts"][1]["label"] == "AFFECTED":
        n8 = results["P8"]["parts"][1]["num"]
        L.append("Единственная затронутая часть - половины окна в том же отчёте T-399. Доход каждой половины там взят по подпериодам карточки, а не по календарной переоценке; "
                 "у %d ног из %d он расходится больше чем на 10%%. Если читать половины по календарю, в отчёте сдвигаются %d строк из %d, значимых клеток отбора состава "
                 "становится %s из %s вместо %s, и слово вывода «отбор состава не установлен» %s. Поправка к строке T-399.1 приложена."
                 % (n8.get("big_legs", 0), n8.get("legs", 0), n8.get("changed_lines", 0), n8.get("lines", 0), n8.get("sig_nav"), n8.get("cells"), n8.get("sig_published"),
                    "остаётся" if n8.get("branch_stands") else "меняется"))
    if "P1" in results:
        fp = results["P1"]["extra"]["fp"]
        L.append("По study.py (повторное использование чужой карточки при том же имени): в самих карточках следа нет - из %d каталогов ни в одном окно или флаги не расходятся без причины. "
                 "Но если у карточки поменялся конфиг, а имя осталось, карточка этого не выдаст: таких «именных» каталогов %d (%d карточек, из них записано до исправления %d). "
                 "Это я не смог измерить без перезапуска на ферме, план приложен." % (fp["catalogs"], fp["named_key_catalogs"], fp["named_key_cards"], fp["named_pre_fix"]))
    L.append("ДОГАДКА: нулевые находки вероятнее всего означают, что правки 30.09 и дисциплина «каталог на чемпиона» просто успели закрыть дыры раньше, чем по ним что-то публиковали, "
             "а не то, что дефекты безвредны; проверить это можно только перезапуском отдельных ячеек (планы R1-R3).")
    L.append("Нулевая экспозиция в переписи значит «связь не найдена», а не «не затронуто»: переписью охвачено 157 отчётов из 1482, остальные видны только по номеру задачи. "
             "Поэтому «не затронуто» выше относится к тем документам, которые я открыл и сосчитал, и больше ни к чему.")
    return L


def build_report(results: dict, meta: dict) -> str:
    L = []
    A = L.append
    A("T-506, SECOND HALF: EXPOSURE RECOUNT - TEN DEFECT x MODULE PAIRS OF THE CENSUS, EACH MEASURED (docs/reports/defect_exposure.txt, rows %s)"
      % ", ".join(str(CENSUS_ROW[p]) for p in PAIR_IDS))
    A("ПРОИСХОЖДЕНИЕ: written %s (machine clock) by `%s`; inputs: run_catalog study-card headers (%s), docs/reports, tick caches %s, the census files docs/reports/defect_exposure.txt and defect_exposure_lines.txt, "
      "docs/cloud/verdicts_0930.md; script md5 %s; predictions: written 02:08 (P1), 02:24 (P2-P9) and 03:03 (P10) on 27.10.2026 BEFORE the measurement each refers to, with the clauses known beforehand named per pair; "
      "T-506 progress_1024 owes this second half; ZERO farm time, one local engine job: none."
      % (meta["now"], meta["command"], meta.get("index_source", "n/a"), meta.get("tick_dirs", "n/a"), script_md5()))
    A("")
    A("WHAT THE NUMBERS ARE. Every number below is produced by scripts/t506_exposure_recount.py from files of this repository; the texts of 'defect', 'measurement' and 'prediction' are fixed constants of that file. "
      "The numbers inside the LEDGER ROW, DEFECT, FIX and CITED BY lines are quotations of docs/cloud/verdicts_0930.md, docs/reports/defect_exposure.txt, defect_exposure_lines.txt and git, with their paths; they are not measurements.")
    A("ГРАНИЦА КОРПУСА: a zero footprint says the DOCUMENTS I opened show no trace; the census joins only 157 of 1482 reports to their producing script by the provenance line, so a clean count is not a proof that no unseen report is exposed.")
    A("ГРАНИЦА КОРПУСА: a study card does not store its config; a config changed under an unchanged key is invisible in any card (parts P1b, P5b) and needs a replay (plans R1, R3).")
    A("ДОЛГ T-506: the independent reader of this report is owed (the census v2 and this recount are both unread by a second reader); the replays R1-R3 are owed to the duty session.")
    A("")
    done = [p for p in PAIR_IDS if p in results]
    pending = [p for p in PAIR_IDS if p not in results]
    if pending:
        A("NOT YET RUN IN THIS FILE: %s (partial report)" % ", ".join(pending))
        A("")
    for pid in done:
        r, m = results[pid], PAIRS[pid]
        A("=" * 150)
        A("%s. %s" % (pid, m["title"]))
        A("=" * 150)
        A("LEDGER ROW: %s" % m["ledger"])
        for ln in _wrap("DEFECT: " + m["defect"]):
            A(ln)
        for ln in _wrap("FIX: " + m["fix"]):
            A(ln)
        for ln in _wrap("CITED BY: " + m["cited"]):
            A(ln)
        for ln in _wrap("MEASUREMENT: " + m["measure"]):
            A(ln)
        for ln in _wrap("PREDICTION (written %s, before the measurement): %s" % (m["stamp"], m["predict"])):
            A(ln)
        for ln in _wrap("KNOWN BEFORE THE STAMP: " + m["known"]):
            A(ln)
        A("RESULT:")
        for part in r["parts"]:
            A("  [%s] %s -> %s" % (part["sub"], part["title"], part["label"]))
            for f in part["facts"]:
                for ln in _wrap(f, 150, "      "):
                    A(ln)
        A("PREDICTION SCORED BY CODE (%s):" % score_predictions(r["predict"]))
        for claim, hit, measured in r["predict"]:
            for ln in _wrap("%s: %s - %s" % ("HIT " if hit else "MISS", claim, measured), 150, "      "):
                A(ln)
        A("")
    A("=" * 150)
    A("TABLE: pair -> NOT AFFECTED / AFFECTED / NOT MEASURABLE")
    A("=" * 150)
    A("%-5s %-34s %-16s  %s" % ("part", "module (census row)", "label", "the number"))
    for pid in done:
        for part in results[pid]["parts"]:
            num = part["num"]
            A("%-5s %-34s %-16s  %s" % (part["sub"], (PAIRS[pid]["title"].split("::")[-1].split("(")[0].strip()[:34]) + " (%d)" % CENSUS_ROW[pid], part["label"],
                                        clip_items("; ".join("%s=%s" % (k, v) for k, v in sorted(num.items())), TABLE_NUM_WIDTH)))
    cnt = collections.Counter(p["label"] for pid in done for p in results[pid]["parts"])
    A("totals: " + ", ".join("%s %d" % (k, cnt.get(k, 0)) for k in LABELS))
    A("")
    plans = [pl for pid in done for pl in results[pid]["plans"]]
    A("PLANS FOR THE PARTS THAT CANNOT BE MEASURED HERE (they count as NOT DONE)")
    if plans:
        for pl in plans:
            for ln in _wrap(pl):
                A(ln)
            A("")
    else:
        A("   none")
        A("")
    A("SKIPPED AS ALREADY MEASURED (the brief's list, plus one found on the way)")
    for what, where in SKIPPED_ALREADY_MEASURED:
        for ln in _wrap("%s: measured in %s" % (what, where)):
            A(ln)
    A("   left out as a different census row: slippage_model 'prices from the median' (row 76, zero exposure found); the stale-tick UTC check (live layer, no lab number).")
    A("")
    A("CORRECTIONS FOR docs/FINDINGS.md (verdict=correction)")
    aff = [(pid, p) for pid in done for p in results[pid]["parts"] if p["label"] == "AFFECTED"]
    if not aff:
        A("   none: no measured part came out AFFECTED, so no published line is corrected by this recount.")
    for pid, p in aff:
        ids = meta.get("supersedes", {}).get(pid) or ["<id of the exposed line>"]
        custom = (results[pid].get("extra", {}).get("correction") or {}).get(p["sub"])
        if custom and custom.get("lines"):
            A("   --- block for %s [%s] (the duty session applies it to docs/FINDINGS.md as a fresh bullet; confirm the id with `python -X utf8 scripts/findings.py --check`) ---" % (pid, p["sub"]))
            A("   * **ПОПРАВКА К %s (H8): %s**" % (", ".join(custom["supersedes"]), custom["headline"]))
            A("     <!-- f: id=%s; q=%s; lever=; sym=%s; book=robo; win=%s; metric=%s; verdict=correction; supersedes=%s; task=T-506; date=2026-10-27; ev=docs/reports/T506_exposure_recount.txt -->" % (
                custom["id"], custom["q"], custom["sym"], custom["win"], custom["metric"], ",".join(custom["supersedes"])))
            for ln in custom["lines"]:
                for w in _wrap(ln, 150, "     "):
                    A(w)
            continue
        A("   --- block for %s [%s] (the duty session applies it; the Russian headline and the numbers come from the part's facts) ---" % (pid, p["sub"]))
        A("   * **ПОПРАВКА T-506 (%s): %s - ЗАТРОНУТО**" % (p["sub"], p["title"]))
        A("     <!-- f: id=T-506.%s; q=%s; lever=; sym=; book=lab; win=; metric=; verdict=correction; supersedes=%s; task=T-506; date=2026-10-27; ev=docs/reports/T506_exposure_recount.txt -->" % (
            p["sub"], p["title"].split(":")[0].replace(";", ","), ",".join(ids[:12])))
        for f in p["facts"][:4]:
            for ln in _wrap(f, 150, "     "):
                A(ln)
    A("")
    for ln in operator_paragraph(results):
        for w in _wrap(ln, 150, ""):
            A(w)
        A("")
    return "\n".join(L) + "\n"


def write_text(path: str, text: str) -> None:
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def run_all(ctx: dict, pairs: list, write: str, meta: dict, log=print) -> dict:
    results = {}
    lines_path = os.path.join(ctx["reports"], "defect_exposure_lines.txt")
    ltxt = io.open(lines_path, encoding="utf-8").read() if os.path.exists(lines_path) else ""
    meta["supersedes"] = {}
    for pid in pairs:
        log("== %s" % pid)
        results[pid] = RUNNERS[pid](ctx)
        meta["supersedes"][pid] = [i for t, i in exposed_ids(ltxt, CENSUS_ROW[pid]) if t in ("p", "h")] or [i for t, i in exposed_ids(ltxt, CENSUS_ROW[pid])]
        meta["index_source"] = ctx.get("index_source", "n/a")
        for part in results[pid]["parts"]:
            log("   %s -> %s" % (part["sub"], part["label"]))
        if write:
            write_text(write, build_report(results, meta))
    return results


def make_ctx(a) -> dict:
    td = [x for x in (a.tick_dirs.split(",") if a.tick_dirs else [os.path.realpath(os.path.join(ROOT, "tick_cache")), "D:/Nevod_tick_cache_duka", "D:/Nevod_tick_cache_duka_hist"]) if x]
    return {"catalog": os.path.join(ROOT, "run_catalog"), "reports": os.path.join(ROOT, "docs", "reports"), "tick_dirs": td,
            "index_path": a.index, "t399_cache": a.t399_cache, "index": None}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", action="store_true", help="run the measurements (P7 renders a report twice: about 12 minutes)")
    ap.add_argument("--pairs", default=",".join(PAIR_IDS))
    ap.add_argument("--write", default="", help="write the report here (rewritten after every pair)")
    ap.add_argument("--index", default="", help="JSON-lines cache of the study-card header index (built when absent)")
    ap.add_argument("--t399-cache", default="", help="directory for the two rendered gross summaries of P7 (reused when present)")
    ap.add_argument("--tick-dirs", default="", help="comma-separated tick cache directories")
    ap.add_argument("--t173-root", default="", help="a run_catalog directory: print the T173_HOLDOUT_* addresses carried by two recipes and exit")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.t173_root:
        from leg_key import parse_key
        rows = [r for r in build_study_index(a.t173_root) if r["cat"].startswith("T173_HOLDOUT_") and not r.get("bad")]
        by = collections.defaultdict(list)
        for r in rows:
            by[r["cat"]].append(r)
        for cat, rs in sorted(by.items()):
            cf = t173_conflicts(rs, parse_key)
            print("%s: %d cards, addresses with two recipe fingerprints: %d" % (cat, len(rs), len(cf)))
            for addr, fps in cf[:20]:
                print("   %s %s" % (addr, fps))
        if not by:
            print("no T173_HOLDOUT_* catalog under %s" % a.t173_root)
        return 0
    if not a.run:
        ap.print_help()
        return 0
    pairs = [p.strip() for p in a.pairs.split(",") if p.strip()]
    for p in pairs:
        if p not in RUNNERS:
            print("unknown pair %s" % p)
            return 2
    ctx = make_ctx(a)
    meta = {"now": dt.datetime.now().strftime("%d.%m.%Y %H:%M"), "command": "python -X utf8 scripts/t506_exposure_recount.py " + " ".join(argv if argv is not None else sys.argv[1:]),
            "tick_dirs": ", ".join(ctx["tick_dirs"])}
    results = run_all(ctx, pairs, a.write, meta)
    print(build_report(results, meta))
    return 0


def _fake_result(pid: str, label: str = "NOT AFFECTED", sub: str = None, facts=None) -> dict:
    fp = {"catalogs": 230, "named_key_catalogs": 128, "named_key_cards": 1120, "named_pre_fix": 1042, "named_families": collections.Counter({"T215_ROBO": 71})}
    num = {"n": 1, "found_old": 276, "lines": 276, "changed_lines": 0}
    return _res(pid, [_part(sub or pid, "title of %s" % pid, label, facts or ["fact one", "fact two"], num)], [("claim a", True, "1"), ("claim b", False, "2")], ["PLAN R9 for %s" % pid], {"fp": fp})


def _t409_sample() -> str:
    """A small T409 report text that carries the four fixed sentences and the numbers they state (test input only)."""
    return ("p на ЧИСЛО ВЫИГРЫШЕЙ 0.0118; p на СРЕДНИЙ |rho(R)| 0.0000\n   клеток с R не меньше\n   единицы: 0 из 255. Лента\n"
              "   порог                        rho    ср. доля\n   абсолютный 168 ч          +0.799     0.07109          35 раз\n   абсолютный 360 ч          +0.884     0.02600          85 раз\n"
              "   свои x8 медиан            +0.275     0.12599           5 раз\n"
              "   глуб    клеток    rho(R) rho(цель)  rho(1/дос)    цель|дос    дос|цель\n"
              "   2           42    +0.281    -0.180      +0.658      -0.054      +0.645\n   10          14    +0.793    +0.505      +0.828      +0.730      +0.896\n"
              "   лучше отношения дисперсий на 7 глубинах из 7, и нуль это\n   выдерживает. НО R нигде не подходит к единице (медиана\n"
              "   ЧИТАТЬ ТАК: у ЛЮБОГО абсолютного порога связь +0.8 и выше, у\n   * связь целиком\n     сидит в ЗНАМЕНАТЕЛЕ. Досягаемость\n")


def _self_test_runners(td: str, check) -> None:
    """The runners of the ten pairs on synthetic repositories: a clean case and a dirty case each, labels, numbers and prediction clauses."""
    import types

    def mk(name):
        base = os.path.join(td, "rn_" + name)
        ctx = {"catalog": os.path.join(base, "cat"), "reports": os.path.join(base, "rep"), "tick_dirs": [os.path.join(base, "ticks")], "index_path": "", "t399_cache": "", "index": None}
        for k in ("catalog", "reports"):
            os.makedirs(ctx[k], exist_ok=True)
        os.makedirs(ctx["tick_dirs"][0], exist_ok=True)
        return ctx

    def wr(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def crd(cat, key, sym="AAA", w=("2022-06-01", "2026-07-15"), flags=None, mtime=5000):
        return {"cat": cat, "file": key + ".json", "key": key, "symbol": sym, "window": list(w), "flags": flags if flags is not None else ["--a", "1"], "mtime": mtime, "size": 1}
    labels = lambda r: [p["label"] for p in r["parts"]]
    hits = lambda r: [h for _c, h, _m in r["predict"]]
    # ------------------------------------------------------------ P1
    c1 = mk("p1")
    wr(os.path.join(c1["catalog"], "T215_ROBO_AAAAAA__pabc", "control.json"), json.dumps({"payload": {"engine_seconds": 300, "peak_memory_mb": 10240}}))
    wr(os.path.join(c1["catalog"], "T215_ROBO_AAAAAA__pabc", "realmoney.json"), json.dumps({"payload": {"engine_seconds": 500, "peak_memory_mb": 20480}}))
    c1["index"] = [crd("DAY_A", "d20240101", w=("2024-01-01", "2024-12-31")), crd("DAY_A", "d20240102", w=("2024-01-02", "2024-12-31")), crd("NAMED_X", "control"), crd("NAMED_X", "realmoney")]
    c1["index_source"] = "synthetic"
    r1 = run_p1(c1)
    check("runner P1: a clean index gives NOT AFFECTED on the visible part and NOT MEASURABLE on the config part", labels(r1) == ["NOT AFFECTED", "NOT MEASURABLE"] and r1["id"] == "P1")
    check("runner P1: the cost of the stored cells is the median over the T215 cards", c1["cost_text_s"] == "400" and c1["cost_text_mem"] == "15.0 GB (max 20.0 GB, 2 cells)" and c1["cost_n"] == 2)
    check("runner P1: the plan names the family, the memory and the engine time", len(r1["plans"]) == 1 and "NAMED_X" in r1["plans"][0] and "15.0 GB" in r1["plans"][0] and "400 s" in r1["plans"][0] and r1["plans"][0].startswith("PLAN R1"))
    check("runner P1: the numbers of the parts are the footprint counts", r1["parts"][0]["num"] == {"day_start_mismatch_cards": 0, "mixed_start": 0, "flags_unexplained": 0} and r1["parts"][1]["num"] == {"named_key_catalogs": 1, "named_key_cards": 2})
    check("runner P1: the prediction clauses are scored (zero mixed catalogs hit, one named-key catalog is outside 40..120)", hits(r1) == [True, False])
    for name, extra_rows in (("a window start that is not the key date", [crd("DAY_B", "d20240105", w=("2024-01-06", "2024-12-31"))]),
                             ("two window starts for one symbol", [crd("MIXED", "a"), crd("MIXED", "b", w=("2022-07-01", "2026-07-15"))]),
                             ("flags that differ in more than the arm knobs", [crd("FL", "control", flags=["--x"]), crd("FL", "realmoney", flags=["--x", "--enable-swap"])])):
        cd = mk("p1d")
        cd["index"], cd["index_source"], cd["cost_text_mem"], cd["cost_text_s"] = c1["index"] + extra_rows, "synthetic", "n/a", "n/a"
        check("runner P1: %s makes the visible part AFFECTED" % name, labels(run_p1(cd))[0] == "AFFECTED")
    # ------------------------------------------------------------ P2
    import pyarrow as pa
    import pyarrow.parquet as pq
    c2 = mk("p2")
    for i in range(3):
        pq.write_table(pa.table({"time": pa.array([1, 2], type=pa.timestamp("ns")), "bid": [1.0, 2.0]}), os.path.join(c2["tick_dirs"][0], "t%d.parquet" % i))
    for n in ("T173_holdout_AUDNZD.txt", "T173_holdout_EURCAD.txt"):
        wr(os.path.join(c2["reports"], n), "report")
    r2 = run_p2(c2)
    check("runner P2: ns tick files and absent T173 catalogs give NOT AFFECTED and NOT MEASURABLE with the R2 plan", labels(r2) == ["NOT AFFECTED", "NOT MEASURABLE"] and len(r2["plans"]) == 1 and r2["plans"][0].startswith("PLAN R2"))
    check("runner P2: the prediction clauses (at least 100 tick files: missed with 3; zero T173 catalogs present: hit)", hits(r2) == [False, True] and r2["parts"][0]["num"] == {"us": 0, "ns": 3, "files": 3})
    pq.write_table(pa.table({"time": pa.array([1, 2], type=pa.timestamp("us")), "bid": [1.0, 2.0]}), os.path.join(c2["tick_dirs"][0], "u.parquet"))
    check("runner P2: one [us] tick file makes the tape part AFFECTED", labels(run_p2(c2))[0] == "AFFECTED")
    c2b = mk("p2b")
    pq.write_table(pa.table({"time": pa.array([1, 2], type=pa.int64()), "bid": [1.0, 2.0]}), os.path.join(c2b["tick_dirs"][0], "i.parquet"))
    pq.write_table(pa.table({"time": pa.array([1, 2], type=pa.timestamp("ns")), "bid": [1.0, 2.0]}), os.path.join(c2b["tick_dirs"][0], "n.parquet"))
    check("runner P2: a time column that is neither ns nor us makes the tape part NOT MEASURABLE", labels(run_p2(c2b))[0] == "NOT MEASURABLE")
    check("runner P2: no tick file at all is NOT MEASURABLE, not NOT AFFECTED", labels(run_p2(mk("p2c")))[0] == "NOT MEASURABLE")
    c2d = mk("p2d")
    for n in ("T173_HOLDOUT_AUDNZD", "T173_HOLDOUT_EURCAD"):
        os.makedirs(os.path.join(c2d["catalog"], n))
    c2d["index"] = [{"cat": "T173_HOLDOUT_AUDNZD", "key": "P__aaaaaa__X__y", "window": ["2022-06-01", "2026-07-15"]}, {"cat": "T173_HOLDOUT_AUDNZD", "key": "P__bbbbbb__X__y", "window": ["2022-06-01", "2026-07-15"]},
                    {"cat": "T173_HOLDOUT_EURCAD", "key": "P__aaaaaa__X__y", "window": ["2022-06-01", "2026-07-15"]}, {"cat": "OTHER", "key": "P__bbbbbb__X__y", "window": ["2022-06-01", "2026-07-15"]}]
    r2d = run_p2(c2d)
    check("runner P2: present catalogs with two recipes at one address are AFFECTED, with no plan", labels(r2d)[1] == "AFFECTED" and r2d["plans"] == [] and r2d["parts"][1]["num"] == {"present": 2})
    c2d["index"] = c2d["index"][2:3]
    check("runner P2: present catalogs without a conflict are NOT AFFECTED", labels(run_p2(c2d))[1] == "NOT AFFECTED")
    # ------------------------------------------------------------ P3
    c3 = mk("p3")
    t3 = c3["tick_dirs"][0]

    def win3(name, sidecar):
        wr(os.path.join(t3, name), "x")
        if sidecar is not None:
            wr(os.path.join(t3, name + ".quality.json"), json.dumps(sidecar))
    win3("AAA_2022-01-01_2022-12-31_0123456789abcdef.parquet", {"gaps": [], "verified": False})
    win3("AAA_2022-06-01_2022-07-01_1123456789abcdef.parquet", {"gaps": [], "verified": False})
    r3 = run_p3(c3)
    check("runner P3: a nested pair without gaps is NOT AFFECTED and the counts are the clauses", labels(r3) == ["NOT AFFECTED"] and r3["parts"][0]["num"]["pairs"] == 1 and r3["parts"][0]["num"]["unlisted_gaps"] == 0 and r3["parts"][0]["num"]["with_sidecar"] == 2)
    check("runner P3: the prediction clauses (2 windows: below 49; 1 pair: below 25; zero unlisted: hit)", hits(r3) == [False, False, True])
    win3("AAA_2022-01-01_2022-12-31_0123456789abcdef.parquet", {"gaps": [{"start": "2022-06-10T00:00:00", "end": "2022-06-12T00:00:00"}], "verified": True})
    r3b = run_p3(c3)
    check("runner P3: a signed wide window with an unlabelled inside gap that the narrow sidecar lacks is AFFECTED", labels(r3b) == ["AFFECTED"] and r3b["parts"][0]["num"]["danger_gaps"] == 1 and r3b["parts"][0]["num"]["unlisted_inside_nonholiday"] == 1)
    win3("AAA_2022-01-01_2022-12-31_0123456789abcdef.parquet", {"gaps": [{"start": "2022-06-10T00:00:00", "end": "2022-06-12T00:00:00"}], "verified": False})
    check("runner P3: the same gap in an unsigned wide window is not the dangerous class", labels(run_p3(c3)) == ["NOT AFFECTED"])
    check("runner P3: no nested pair at all is NOT MEASURABLE", labels(run_p3(mk("p3b"))) == ["NOT MEASURABLE"])
    # ------------------------------------------------------------ P4 / P5
    man = {"profile": "cent", "pad_pips": 1.5, "tape_pips": 0.6, "alfa_pips": 1.8, "slippage_pips": 0.3, "deposit": 90000, "date_from": "2022-06-01", "date_to": "2026-07-15",
           "leverage": {"control": 500, "realmoney": 40}, "arms": {"control": {"x": 1}, "realmoney": {"x": 1, "spread_pad_pips": 1.5}}}
    cat45 = "T215_CENT_AAAAAA__pabc"
    good_rows = [crd(cat45, "control", flags=["--reference-deposit", "90000", "--account-leverage", "500"]), crd(cat45, "realmoney", flags=["--reference-deposit", "90000", "--account-leverage", "40"])]

    def mk45(m, rows):
        c = mk("p45")
        wr(os.path.join(c["catalog"], cat45, "manifest.json"), json.dumps(m))
        c["index"], c["index_source"] = rows, "synthetic"
        return c
    r4 = run_p4(mk45(man, good_rows))
    check("runner P4: a consistent manifest is NOT AFFECTED and every prediction clause is a hit", labels(r4) == ["NOT AFFECTED"] and hits(r4) == [True, True, True, True] and r4["parts"][0]["num"] == {"manifests": 1, "problems": 0})
    r4b = run_p4(mk45(dict(man, pad_pips=0), good_rows))
    check("runner P4: a manifest without a positive pad is AFFECTED and the first clause misses", labels(r4b) == ["AFFECTED"] and hits(r4b)[0] is False and r4b["parts"][0]["num"]["problems"] == 1)
    check("runner P4: no manifest at all is NOT MEASURABLE", labels(run_p4(mk("p4e"))) == ["NOT MEASURABLE"])
    r5 = run_p5(mk45(man, good_rows))
    check("runner P5: matching cards are NOT AFFECTED on the visible part, the pad part is NOT MEASURABLE with the R3 plan", labels(r5) == ["NOT AFFECTED", "NOT MEASURABLE"] and r5["plans"][0].startswith("PLAN R3") and hits(r5) == [True, True])
    bad_rows = [good_rows[0], dict(good_rows[1], window=["2022-06-01", "2026-07-14"])]
    r5b = run_p5(mk45(man, bad_rows))
    check("runner P5: a card whose window end is not the manifest's makes the visible part AFFECTED", labels(r5b)[0] == "AFFECTED" and r5b["parts"][0]["num"] == {"cards": 2, "bad": 1} and hits(r5b)[0] is False)
    check("runner P5: a manifest with no card is NOT MEASURABLE on the visible part", labels(run_p5(mk45(man, [])))[0] == "NOT MEASURABLE")
    # ------------------------------------------------------------ P6
    c6 = mk("p6")
    head6 = "МАРАФОН ХОЛОДНЫХ СТАРТОВ (T-260 п.3): AAAAAA, окно %d мес, шаг старта 1 день\nпосчитано стартов: %d\n"
    wr(os.path.join(c6["reports"], "T260_daily_AAAAAA.txt"), head6 % (12, 4))
    c6["index"] = [crd("T260_DAILY_AAAAAA", "d2024010%d" % i) for i in range(1, 6)] + [crd("OTHER", "x")]
    r6 = run_p6(c6)
    check("runner P6: a robo report with fewer starts than the catalog holds is NOT AFFECTED", labels(r6) == ["NOT AFFECTED"] and r6["parts"][0]["num"] == {"reports": 1, "bad": 0})
    check("runner P6: the clauses are 8 reports expected, so a single report misses the first, and the gap of 20 percent misses the second", hits(r6)[0] is False and hits(r6)[1] is False and hits(r6)[2] is True)
    wr(os.path.join(c6["reports"], "T260_daily_AAAAAA.txt"), head6 % (24, 4))
    check("runner P6: a robo-named report that says 24 months is AFFECTED", labels(run_p6(c6)) == ["AFFECTED"])
    wr(os.path.join(c6["reports"], "T260_daily_AAAAAA.txt"), "garbage\n")
    check("runner P6: a report whose header does not read is AFFECTED (unparsed counts as mislabelled)", labels(run_p6(c6)) == ["AFFECTED"])
    os.remove(os.path.join(c6["reports"], "T260_daily_AAAAAA.txt"))
    check("runner P6: no report at all is NOT MEASURABLE", labels(run_p6(c6)) == ["NOT MEASURABLE"])
    # ------------------------------------------------------------ P9
    c9 = mk("p9")
    for n in ("T215_REALMONEY_EURGBP__p36b31ac7", "T215_REALMONEY_EURGBP__p91c989d4", "T215_ROBO_AUDCAD__p90ca23f6"):
        wr(os.path.join(c9["catalog"], n, "manifest.json"), "{}")
        wr(os.path.join(c9["catalog"], n, "realmoney.json"), "{}")
    wr(os.path.join(c9["catalog"], "T215_ROBO_USDJPY__p1", "manifest.json"), "{}")
    c9["champion_rid"] = lambda s: {"EURGBP": "91c989d4", "AUDCAD": "90ca23f6"}.get(s, "")
    wr(os.path.join(c9["reports"], "T215_plank_realmoney.json"), json.dumps([{"symbol": "EURGBP", "run_id": "91c989d4"}]))
    r9 = run_p9(c9)
    check("runner P9: the champion's catalog is the last one in order, so the old pick agrees: NOT AFFECTED", labels(r9) == ["NOT AFFECTED"] and r9["parts"][0]["num"] == {"multi": 1, "disagree": 0, "pub_bad": 0} and hits(r9) == [True, True])
    c9["champion_rid"] = lambda s: {"EURGBP": "36b31ac7", "AUDCAD": "90ca23f6"}.get(s, "")
    r9b = run_p9(c9)
    check("runner P9: a champion that is not the last catalog is AFFECTED (the old pick differs, the published row too)", labels(r9b) == ["AFFECTED"] and r9b["parts"][0]["num"]["disagree"] == 1 and r9b["parts"][0]["num"]["pub_bad"] == 1 and hits(r9b)[1] is False)
    c9["champion_rid"] = lambda s: ""
    check("runner P9: no champion among the catalogs is NOT MEASURABLE", labels(run_p9(c9)) == ["NOT MEASURABLE"])
    check("runner P9: no catalog at all is NOT MEASURABLE", labels(run_p9(mk("p9e"))) == ["NOT MEASURABLE"])
    # ------------------------------------------------------------ P10
    c10 = mk("p10")
    wr(os.path.join(c10["reports"], "T409_reach_vs_target.txt"), _t409_sample())
    r10 = run_p10(c10)
    check("runner P10: three sentences exact and four within tolerance is NOT AFFECTED and both clauses hit", labels(r10) == ["NOT AFFECTED"] and r10["parts"][0]["num"] == {"exact": 3, "tol": 4, "printed": 4} and hits(r10) == [True, True])
    wr(os.path.join(c10["reports"], "T409_reach_vs_target.txt"), _t409_sample().replace("СРЕДНИЙ |rho(R)| 0.0000", "СРЕДНИЙ |rho(R)| 0.2640"))
    r10b = run_p10(c10)
    check("runner P10: a printed 'null passed' sentence with p 0.264 is AFFECTED", labels(r10b) == ["AFFECTED"] and r10b["parts"][0]["num"]["tol"] == 3 and hits(r10b) == [False, False])
    wr(os.path.join(c10["reports"], "T409_reach_vs_target.txt"), "nothing here")
    check("runner P10: a report without any of the sentences is NOT MEASURABLE", labels(run_p10(c10)) == ["NOT MEASURABLE"])
    # ------------------------------------------------------------ P7 / P8 with a stand-in for the gross-summary module
    me = lambda k: (int(k[:4]) - 2022) * 1200 + int(k[5:7]) * 100
    after = lambda k: "%04d-%02d" % (int(k[:4]) + int(k[5:7]) // 12, int(k[5:7]) % 12 + 1)

    def floor_of(flo, mar, lo=None, hi=None):
        hrs = [h for h in flo if (lo is None or h >= lo) and (hi is None or h < hi)]
        if not hrs:
            return None
        v = min(0.0, min(flo[h] for h in hrs))
        return types.SimpleNamespace(floor=-v, fmin=v, margin_peak=0.0)

    def joint(legs, names):
        f = {}
        for l in legs:
            if l["symbol"] in names:
                for h, v in l["flo"].items():
                    f[h] = f.get(h, 0.0) + v
        return f, {}

    def income_in(l, lo=None, hi=None):
        return sum(v for k, v in l["monthly"].items() if (lo is None or me(k) >= lo) and (hi is None or me(k) < hi))
    fakeT = types.SimpleNamespace(month_epoch=me, month_after=after, window_bounds=lambda am: (me(am[0]), me(after(am[-1])), me(am[len(am) // 2])), floor_of=floor_of, joint_curves=joint,
                                  income_in=income_in, nav_monthly=lambda cycles, cur, months: cur["nav"], render=lambda *a: ("RENDERED", {}), DEFAULT_SIZES=(3,), DEFAULT_PERMS=1)
    months = {"2022-06": 10.0, "2022-07": 20.0, "2022-08": 30.0, "2022-09": 40.0}
    legs7 = [{"symbol": "AAA", "monthly": dict(months), "flo": {850: -10.0}, "mar": {}, "cycles": [], "cur": {"nav": {"2022-06": 10.0, "2022-07": 20.0, "2022-08": 30.0, "2022-09": 40.0}}},
             {"symbol": "BBB", "monthly": dict(months), "flo": {850: -10.0, 950: -30.0}, "mar": {}, "cycles": [], "cur": {"nav": {"2022-06": 10.0, "2022-07": 20.0, "2022-08": 36.0, "2022-09": 44.0}}}]
    pub7 = "1. НОГИ ПООТДЕЛЬНОСТИ\n   AAA     7262      1232   5.894\n   BBB     4684      1502   3.118\n\nИТОГ\n" + "Клеток всего 6 (x). Отбор оказался\nзначимым в 2 из них: 3:B -> A, 12:B -> A.\nЧИТАТЬ ТАК: значимость есть ТОЛЬКО с одной стороны раскола\n"
    pub7 += "СЛУЧАЙНЫХ СОСТАВОВ, БЬЮЩИХ ПРАВИЛО: 27 из 200, p = 0.139 -> x\n   предохранитель 0.6: чисто, ни одна нога не несёт больше 0.6 совместного пола\n"
    c7 = mk("p7")
    c7["t399"] = (fakeT, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub7, ["AAA", "BBB"])
    c7["t399_cache"] = os.path.join(td, "rn_p7", "cache")
    wr(os.path.join(c7["t399_cache"], "t399_old17.txt"), pub7)
    wr(os.path.join(c7["t399_cache"], "t399_new17.txt"), pub7)
    r7 = run_p7(c7)
    check("runner P7: old and fixed renders equal to the published text give NOT AFFECTED with the zero-line count", labels(r7) == ["NOT AFFECTED"] and r7["parts"][0]["num"]["changed_lines"] == 0 and r7["parts"][0]["num"]["reproduces"] is True)
    check("runner P7: the legs' floors change when the worst hour lies in the last month (BBB: 10 -> 30), which the clauses see", any("1 change" in f and "BBB +200.00%" in f for f in r7["parts"][0]["facts"]) and any("legs whose worst floating hour lies in the last month: 1" in f for f in r7["parts"][0]["facts"]))
    check("runner P7: the joint floor over the old and the fixed window is stated", any("joint half-B floor of all 2 legs: old 20.00, fixed 30.00" in f for f in r7["parts"][0]["facts"]))
    check("runner P7: the clauses (a quarter of the legs: 1 of 2 misses; 3..25 changed lines: 0 misses; verdict word the same: hit)", hits(r7) == [False, False, True])
    wr(os.path.join(c7["t399_cache"], "t399_new17.txt"), pub7.replace("p = 0.139", "p = 0.200"))
    r7b = run_p7(c7)
    check("runner P7: a fixed render that differs in one line is AFFECTED with changed_lines 1", labels(r7b) == ["AFFECTED"] and r7b["parts"][0]["num"]["changed_lines"] == 1)
    wr(os.path.join(c7["t399_cache"], "t399_old17.txt"), pub7.replace("p = 0.139", "p = 0.300"))
    check("runner P7: an old render that does not reproduce the published text is NOT MEASURABLE", labels(run_p7(c7)) == ["NOT MEASURABLE"])
    c8 = mk("p8")
    c8["t399"] = c7["t399"]
    c8["t399_cache"] = c7["t399_cache"]
    nav_text = pub7.replace("значимым в 2 из них: 3:B -> A, 12:B -> A.", "значимым в 1 из них: 3:B -> A.").replace("p = 0.139", "p = 0.184").replace("предохранитель 0.6: чисто, ни одна нога не несёт больше 0.6 совместного пола", "ПРЕДОХРАНИТЕЛЬ СРАБОТАЛ: BBB несёт 0.63")
    wr(os.path.join(c8["t399_cache"], "t399_nav17.txt"), nav_text)
    r8 = run_p8(c8)
    check("runner P8: the published branch equals the fixed rule (NOT AFFECTED) and the NAV halves move the published lines (AFFECTED)", labels(r8) == ["NOT AFFECTED", "AFFECTED"] and hits(r8) == [True])
    check("runner P8: the NAV re-render numbers are in the part (3 changed lines, 2 of 6 cells to 1, branch stands)", r8["parts"][1]["num"]["changed_lines"] == 3 and r8["parts"][1]["num"]["sig_published"] == 2 and r8["parts"][1]["num"]["sig_nav"] == 1 and r8["parts"][1]["num"]["branch_stands"] is True)
    cor = r8["extra"]["correction"]["P8b"]
    check("runner P8: the correction block carries the superseded id, the id of the new line and the Russian lines with the p values and the fuse flip", cor["supersedes"] == ["T-399.1"] and cor["id"] == "T-506.3"
          and any("0.139" in x and "0.184" in x for x in cor["lines"]) and any("в 'сработал' переходят 1, в 'чисто' 0; сработавших было 0, стало 1" in x for x in cor["lines"]))
    check("runner P8: the half incomes by sub_periods against NAV are tabulated per leg (BBB half A 30 -> 30, half B 60 -> 80)", any(r[0] == "BBB" and r[1] == 30.0 and r[2] == 30.0 and r[3] == 70.0 and r[4] == 80.0 for r in r8["extra"]["h8_rows"]))
    wr(os.path.join(c8["t399_cache"], "t399_nav17.txt"), pub7)
    r8b = run_p8(c8)
    check("runner P8: NAV halves that move nothing are NOT AFFECTED and give no correction lines", labels(r8b) == ["NOT AFFECTED", "NOT AFFECTED"] and r8b["extra"]["correction"]["P8b"]["lines"] == [])
    c8c = mk("p8c")
    c8c["t399"] = (fakeT, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub7.replace("Клеток всего", "Клеток"), ["AAA", "BBB"])
    check("runner P8: a published text without the selection block is NOT MEASURABLE", labels(run_p8(c8c)) == ["NOT MEASURABLE"])
    # a published block whose printed branch contradicts the fixed rule (3 cells of 6, one side, printed as 'both')
    c8d = mk("p8d")
    bad_pub = pub7.replace("значимым в 2 из них: 3:B -> A, 12:B -> A.", "значимым в 3 из них: 3:B -> A, 6:B -> A, 12:B -> A.").replace("значимость есть ТОЛЬКО с одной стороны раскола", "значимость держится на обеих сторонах раскола")
    c8d["t399"] = (fakeT, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), bad_pub, ["AAA", "BBB"])
    c8d["t399_cache"] = c7["t399_cache"]
    wr(os.path.join(c8d["t399_cache"], "t399_nav17.txt"), bad_pub)
    r8d = run_p8(c8d)
    check("runner P8: the old bug shape (one side, half of the cells, printed 'works') is AFFECTED on the H9 part", labels(r8d)[0] == "AFFECTED" and hits(r8d) == [False])
    # ---------------------------------------------------------------- the facts and measured strings of every runner, worked out by hand on the synthetic repositories above
    f1 = r1["parts"][0]["facts"] + r1["parts"][1]["facts"]
    check("runner P1: the facts of the clean index read as worked out by hand", f1[:6] == [
        "index (synthetic): 4 study-format cards in 2 catalogs, 0 headers unreadable",
        "day catalogs (keys d<YYYYMMDD>): 1 catalogs, 2 cards; cards whose window start differs from the date of the key: 0",
        "other catalogs: 1 catalogs, 2 cards; with two window STARTS for one symbol: 0; with two window ENDS for one symbol: 0 (not a footprint: the dispatcher clamps the end per job)",
        "worker-flag lists that differ inside one catalog and one symbol: 0 catalogs, of which only the arm knobs set on purpose (--account-leverage, --use-ledger-sweep): 0, anything else: 0",
        "named-key catalogs (a key that is neither a day key nor a hash of the config): 1 catalogs, 2 cards in families NAMED_X 2",
        "of those cards, written before the fix commit 6c7ba2aa (mtime < 2026-09-30 21:25:26 +0300): 2; after: 0"])
    check("runner P1: the cluster count and the cost sentence close the unseen part", f1[6].startswith("named-key catalogs whose cards fall into two or more write-time clusters (gap over 12 h): 0 (") and
          f1[7] == "a config that changed under an unchanged key leaves NOTHING in a study card (the config is not stored on it); a stored 4-year cell of these families needs 15.0 GB (max 20.0 GB, 2 cells) of memory at the median and costs 400 s of engine time (see the plan)")
    check("runner P1: the measured strings of the two clauses", [m for _c, _h, m in r1["predict"]] == ["0 catalogs (0 with two starts, 0 with two flag lists, all 0 explained by the arm knobs)", "1"])
    cflags = mk("p1f")
    cflags["index"], cflags["index_source"], cflags["cost_text_mem"], cflags["cost_text_s"] = [crd("FL", "control", flags=["--account-leverage", "500"]), crd("FL", "realmoney", flags=["--account-leverage", "40"])], "synthetic", "n/a", "n/a"
    rfl = run_p1(cflags)
    check("runner P1: a leverage-only difference is counted as a flag list difference of the literal clause but is explained by the arm knobs, so the part stays NOT AFFECTED",
          labels(rfl)[0] == "NOT AFFECTED" and rfl["predict"][0][2].startswith("1 catalogs (0 with two starts, 1 with two flag lists, all 1 explained by the arm knobs)") and rfl["parts"][0]["num"]["flags_unexplained"] == 0)
    check("runner P2: the facts and measured strings of the tape census", r2["parts"][0]["facts"][1:] == ["type of the 'time' column: timestamp[ns] 3", "timestamp[us] files (the engine would read microseconds as nanoseconds): 0; timestamp[ns]: 3"]
          and r2["parts"][0]["facts"][0].startswith("tick parquet files read: 3 in 1 directories (") and r2["parts"][0]["facts"][0].endswith("); unreadable: 0")
          and [m for _c, _h, m in r2["predict"]] == ["0 [us] of 3 tick files", "0 of 2"])
    check("runner P2: the facts of the absent catalogs", r2["parts"][1]["facts"][0] == "catalogs of the published holdout reports (T173_holdout_AUDNZD.txt, T173_holdout_EURCAD.txt) present in run_catalog: T173_HOLDOUT_AUDNZD NO, T173_HOLDOUT_EURCAD NO")
    check("runner P2: a time column of another type is named in the facts", labels(run_p2(c2b))[0] == "NOT MEASURABLE" and "time columns of another type (not classified as [ns] or [us]): int64 1" in run_p2(c2b)["parts"][0]["facts"])
    w173 = ["2022-06-01", "2026-07-15"]
    r2f = run_p2(dict(c2d, index=[{"cat": "T173_HOLDOUT_AUDNZD", "key": "P__aaaaaa__X__y", "window": w173}, {"cat": "T173_HOLDOUT_AUDNZD", "key": "P__bbbbbb__X__y", "window": w173},
                                  {"cat": "T173_HOLDOUT_AUDNZD", "file": "b.json", "bad": True}]))
    check("runner P2: with two catalogs present the clause reads '2 of 2' and the conflict count is 1", r2f["predict"][1][2] == "2 of 2" and r2f["predict"][1][1] is False and "addresses carried by two recipe fingerprints: 1" in r2f["parts"][1]["facts"])
    f3 = r3["parts"][0]["facts"]
    check("runner P3: the facts of the clean nested pair", f3[0].endswith(": 2 windows, 2 with a sidecar, 1 nested pairs (1 with a trustworthy wide window); unlisted gaps 0 = inside the narrow span 0 (of them without a holiday label 0) + crossing its boundary 0; inside, no holiday label, wide window trustworthy: 0")
          and f3[1] == "together: 2 windows, 2 with a sidecar, 1 symbols, 1 nested pairs, 1 with a trustworthy wide window; unlisted gaps 0 (in a signed wide window 0)"
          and f3[2] == "the dangerous class - a gap INSIDE the narrow span, with no holiday label, in a wide window the loader would pick (trustworthy), absent from the narrow sidecar: 0 gaps in 0 pairs"
          and f3[3].startswith("the main cache alone (the one the live lab runs use, ") and f3[3].endswith("): 2 windows, 1 nested pairs, 0 unlisted gaps"))
    check("runner P3: the measured strings carry the main cache alone", [m for _c, _h, m in r3["predict"]] == ["2 (the main cache alone: 2)", "1 (the main cache alone: 1)", "0 gaps (the main cache alone: 0)"])
    check("runner P3: the dangerous pair is named with its gap count", any(x.startswith("  danger: narrow AAA_2022-06-01_2022-07-01_1123456789abcdef.parquet, wide AAA_2022-01-01_2022-12-31_0123456789abcdef.parquet, 1 gap(s)") for x in r3b["parts"][0]["facts"]))
    c3c = mk("p3c")
    c3c["tick_dirs"] = [os.path.join(td, "rn_p3c", "emptyticks"), t3]
    os.makedirs(c3c["tick_dirs"][0])
    r3c = run_p3(c3c)
    check("runner P3: an empty first directory is named, the 'main cache' is the first directory that has windows",
          r3c["parts"][0]["facts"][0].endswith("emptyticks: no tick windows") and any(("(the one the live lab runs use, %s)" % t3) in x for x in r3c["parts"][0]["facts"]))
    f4 = r4["parts"][0]["facts"]
    check("runner P4: the facts of the consistent manifest", f4 == ["manifests of T215_ROBO / ROBOFAST / REALMONEY / CENT: 1 (cent 1), unreadable 0", "manifests with a pad problem: 0",
                                                                    "pad missing or not positive: 0; realmoney arm pad different from the manifest pad: 0; control arm with a pad: 0; pad not recomputable from the manifest's own book and tape spreads: 0"]
          and [m for _c, _h, m in r4["predict"]] == ["0", "0", "0", "0"])
    man_arm = dict(man, arms={"control": {"x": 1}, "realmoney": {"x": 1, "spread_pad_pips": 1.4}})
    r4c = run_p4(mk45(man_arm, good_rows))
    check("runner P4: a realmoney arm with another pad is the only problem, counted by code", labels(r4c) == ["AFFECTED"] and [m for _c, _h, m in r4c["predict"]] == ["0", "1", "0", "0"] and hits(r4c) == [True, False, True, True]
          and r4c["parts"][0]["facts"][1] == "manifests with a pad problem: 1 (arm_pad_mismatch 1)" and r4c["parts"][0]["facts"][3] == "  T215_CENT_AAAAAA__pabc: arm_pad_mismatch:realmoney")
    man_ctl = dict(man, arms={"control": {"spread_pad_pips": 0.3}, "realmoney": {"x": 1, "spread_pad_pips": 1.5}})
    man_pad = dict(man, pad_pips=2.0, arms={"control": {"x": 1}, "realmoney": {"spread_pad_pips": 2.0}})
    check("runner P4: a control arm that carries a pad, and a pad its own book does not give, are counted under their own codes",
          [m for _c, _h, m in run_p4(mk45(man_ctl, good_rows))["predict"]] == ["0", "0", "1", "0"] and [m for _c, _h, m in run_p4(mk45(man_pad, good_rows))["predict"]] == ["0", "0", "0", "1"]
          and [m for _c, _h, m in run_p4(mk45(dict(man, pad_pips=0), good_rows))["predict"]][0] == "1")
    f5 = r5["parts"][0]["facts"] + r5["parts"][1]["facts"]
    check("runner P5: the facts of the matching cards and of the pad part", f5 == [
        "cards of the 65-manifest catalogs compared with their manifest: 2",
        "disagreeing with the manifest on window start: 0, window end: 0, reference-deposit flag: 0, account-leverage flag: 0",
        "the pad is not written on a study card; manifests that record fingerprints (written by the fixed driver): 0 of 1",
        "manifests whose pad is recomputable from their own book and tape spreads: 1 of 1 (consistency of the manifest with itself; it cannot show which pad a card was computed with)"]
          and [m for _c, _h, m in r5["predict"]] == ["0 of 2", "no pad field on the card"])
    check("runner P5: a card with a wrong window end is listed with its code and counted under window end", r5b["parts"][0]["facts"][1] == "disagreeing with the manifest on window start: 0, window end: 1, reference-deposit flag: 0, account-leverage flag: 0"
          and r5b["parts"][0]["facts"][2] == "  T215_CENT_AAAAAA__pabc/realmoney: window_end")
    bad_dep = [dict(good_rows[0], flags=["--account-leverage", "500"]), dict(good_rows[1], flags=["--reference-deposit", "90000", "--account-leverage", "500"]), dict(good_rows[0], key="x", window=["2022-06-02", "2026-07-15"])]
    r5c = run_p5(mk45(man, bad_dep))
    check("runner P5: deposit, leverage and window start disagreements are each counted under their own flag", r5c["parts"][0]["facts"][1] == "disagreeing with the manifest on window start: 1, window end: 0, reference-deposit flag: 1, account-leverage flag: 2")
    r5d = run_p5(mk45(man_pad, good_rows))
    check("runner P5: a manifest whose pad does not follow from its own spreads is not counted as recomputable", r5d["parts"][1]["facts"][1].startswith("manifests whose pad is recomputable from their own book and tape spreads: 0 of 1 ("))
    c6x = mk("p6x")
    wr(os.path.join(c6x["reports"], "T260_daily_AAAAAA.txt"), head6 % (12, 5))
    wr(os.path.join(c6x["reports"], "T260_daily_BBBBBB.txt"), head6.replace("AAAAAA", "BBBBBB") % (12, 49))
    wr(os.path.join(c6x["reports"], "T260_daily_AAAAAA_cent.txt"), "x")
    c6x["index"] = [crd("T260_DAILY_AAAAAA", "d2024010%d" % i) for i in range(1, 6)] + [crd("T260_DAILY_BBBBBB", "d2024%04d" % i) for i in range(101, 151)]
    r6x = run_p6(c6x)
    check("runner P6: two reports at 0.0 and 2.0 percent are both within two percent; a profile-named report file is announced",
          labels(r6x) == ["NOT AFFECTED"] and r6x["predict"][1][2] == "2 of 2 within 2 percent (largest gap 2.0 percent)" and r6x["parts"][0]["facts"][0] == "published robo-named reports read: 2; mislabelled or unparsed: 0"
          and r6x["parts"][0]["facts"][-1] == "no profile-named report (T260_daily_<SYM>_cent / _alfa / _M24) exists in docs/reports: FALSE" and [m for _c, _h, m in r6x["predict"]][0] == "2 of 2")
    check("runner P6: the facts of the single report", r6["parts"][0]["facts"] == ["published robo-named reports read: 1; mislabelled or unparsed: 0",
                                                                                   "T260_daily_AAAAAA.txt: months 12, starts 4, T260_DAILY_AAAAAA holds 5 cards (20.0 percent more), status consistent",
                                                                                   "no profile-named report (T260_daily_<SYM>_cent / _alfa / _M24) exists in docs/reports: true"]
          and [m for _c, _h, m in r6["predict"]] == ["1 of 1", "0 of 1 within 2 percent (largest gap 20.0 percent)", "0 of 1"])
    c9b = mk("p9b")
    for n in ("T215_REALMONEY_EURGBP__p36b31ac7", "T215_REALMONEY_EURGBP__p91c989d4", "T215_ROBO_AUDCAD__p90ca23f6"):
        wr(os.path.join(c9b["catalog"], n, "manifest.json"), "{}")
        wr(os.path.join(c9b["catalog"], n, "realmoney.json"), "{}")
    wr(os.path.join(c9b["catalog"], "T215_ROBO_USDJPY__p1", "manifest.json"), "{}")
    c9b["champion_rid"] = lambda s: {"EURGBP": "91c989d4", "AUDCAD": "90ca23f6"}.get(s, "")
    wr(os.path.join(c9b["reports"], "T215_plank_realmoney.json"), json.dumps([{"symbol": "EURGBP", "run_id": "91c989d4"}]))
    r9a = run_p9(c9b)
    check("runner P9: the facts of the clean plank, a catalog with a manifest but no arm card is not counted", r9a["parts"][0]["facts"] == [
        "catalogs with manifest and realmoney.json per profile: cent 0, realmoney 2, robo 1, robofast 0; symbol groups: 2",
        "symbols with two or more catalogs in a profile: 1; old pick different from the champion's catalog: 0; champion not among the catalogs: 0",
        "  realmoney EURGBP: catalogs p36b31ac7, p91c989d4; old pick p91c989d4; champion's catalog p91c989d4",
        "published plank rows read: 1; rows whose run id is not the symbol's effective champion today: 0"] and [m for _c, _h, m in r9a["predict"]] == ["1", "0"])
    wr(os.path.join(c9b["reports"], "T215_plank_realmoney.json"), json.dumps([{"symbol": "EURGBP", "run_id": "36b31ac7"}]))
    r9p = run_p9(c9b)
    check("runner P9: a published row with another run id than the champion's is AFFECTED on its own, and named", labels(r9p) == ["AFFECTED"] and r9p["parts"][0]["facts"][3] ==
          "published plank rows read: 1; rows whose run id is not the symbol's effective champion today: 1 (realmoney EURGBP 36b31ac7 vs 91c989d4)" and r9p["parts"][0]["num"]["disagree"] == 0)
    c9b["champion_rid"] = lambda s: {"EURGBP": "36b31ac7", "AUDCAD": "90ca23f6"}.get(s, "")
    r9q = run_p9(c9b)
    check("runner P9: a champion older than the last catalog is AFFECTED on its own (the published row agrees with the champion)", labels(r9q) == ["AFFECTED"] and r9q["parts"][0]["num"] == {"multi": 1, "disagree": 1, "pub_bad": 0}
          and r9q["parts"][0]["facts"][2] == "  realmoney EURGBP: catalogs p36b31ac7, p91c989d4; old pick p91c989d4; champion's catalog p36b31ac7")
    f10 = r10["parts"][0]["facts"]
    check("runner P10: the facts name the numbers and the verdict of each sentence", f10 == [
        "published numbers: p on the number of wins 0.0118, p on the mean |rho(R)| 0.0, cells with R >= 1: 0 of 255, absolute-threshold rho +0.799, +0.884, depths in the decomposition table: 2",
        "C1 printed=True  claim: the null is passed: p on the mean |rho(R)| <= 0.05  -> p_mean 0.0; exactly holds, within 0.01 holds",
        "C2 printed=True  claim: no cell has R >= 1  -> R >= 1 in 0 of 255 cells; exactly holds, within 0.01 holds",
        "C3 printed=True  claim: every absolute threshold has rho >= +0.8  -> lowest absolute-threshold rho +0.799; exactly FAILS, within 0.01 holds",
        "C4 printed=True  claim: at every depth the reach partial exceeds the target partial  -> 2 depths, reach partial above target partial at 2; exactly holds, within 0.01 holds"]
          and [m for _c, _h, m in r10["predict"]] == ["3 of 4 printed", "4 of 4 printed"])
    wr(os.path.join(c10["reports"], "T409_reach_vs_target.txt"), _t409_sample().replace("и нуль это", "и нуль"))
    check("runner P10: only the printed sentences count, one not printed is outside both counts", run_p10(c10)["parts"][0]["num"] == {"exact": 2, "tol": 3, "printed": 3})
    # P7: the facts, the window patch during the old render, the cache files written
    f7 = r7["parts"][0]["facts"]
    check("runner P7: the facts of the legs, the window and the floors", f7[0] == "published legs found in today's registry: 2 of 2 (AAA, BBB)"
          and f7[1] == "window months 2022-06..2022-09; hi_all old 901, fixed 1000 (1970-01-01), the module's window_bounds agrees with the fixed formula: True"
          and f7[2] == "half-B floor of each leg over the old and the fixed window: 2 legs, 1 change (BBB +200.00%); legs whose worst floating hour lies in the last month: 1" and f7[3] == "joint half-B floor of all 2 legs: old 20.00, fixed 30.00")
    n7 = len(pub7.split("\n"))
    check("runner P7: the render facts count lines of the old, the fixed and the published text and the differing lines", f7[4].startswith("renders (read from the cache ") and f7[4].endswith("): old %d lines, fixed %d lines, published %d lines" % (n7, n7, n7))
          and f7[5] == "the old window end reached the render: not checked (the renders were read from the cache)"
          and f7[6] == "old-window render lines found in the published text: %d of %d; fixed-window render lines found in it: %d of %d" % (n7, n7, n7, n7) and f7[7] == "lines that differ between the old-window and the fixed-window render: 0")
    seen7 = []
    fakeT2 = types.SimpleNamespace(**vars(fakeT))
    orig_wb = fakeT2.window_bounds

    def render_rec(*a):
        seen7.append(fakeT2.window_bounds(["2022-06", "2022-07", "2022-08", "2022-09"]))
        return ("RENDERED %d" % len(seen7), {})
    fakeT2.render = render_rec
    c7x = mk("p7x")
    c7x["t399"] = (fakeT2, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub7, ["AAA", "BBB"])
    c7x["t399_cache"] = os.path.join(td, "rn_p7x", "newcache")
    r7x = run_p7(c7x)
    check("runner P7: the old render sees the old window end (901) and the fixed one the fixed end (1000), the module is restored, the two texts are cached",
          seen7 == [(600, 901, 800), (600, 1000, 800)] and fakeT2.window_bounds is orig_wb and io.open(os.path.join(c7x["t399_cache"], "t399_old17.txt"), encoding="utf-8").read() == "RENDERED 1"
          and io.open(os.path.join(c7x["t399_cache"], "t399_new17.txt"), encoding="utf-8").read() == "RENDERED 2" and "rendered now (200 permutations each)" in " ".join(r7x["parts"][0]["facts"]))
    check("runner P7: the old render asked for the old window end once and saw 901", "the old window end reached the render: window_bounds was called 1 time(s) during the old render, hi_all seen [901]" in r7x["parts"][0]["facts"])
    fakeT6 = types.SimpleNamespace(**vars(fakeT))
    fakeT6.render = lambda *a: ("X", {})
    c7q = mk("p7q")
    c7q["t399"] = (fakeT6, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), "X", ["AAA", "BBB"])
    r7q = run_p7(c7q)
    check("runner P7: a render that never asks for the window end is NOT MEASURABLE even when both renders equal the published text", labels(r7q) == ["NOT MEASURABLE"]
          and "the patched window end was never asked for during the old render, so the two renders do not differ by the window: no reading" in r7q["parts"][0]["facts"]
          and "the old window end reached the render: window_bounds was called 0 time(s) during the old render, hi_all seen []" in r7q["parts"][0]["facts"])
    check("runner P7: the diff lines are shown with the line number, the old and the new text", any(x == "  line 0 old: RENDERED 1" for x in r7x["parts"][0]["facts"]) and any(x == "  line 0 new: RENDERED 2" for x in r7x["parts"][0]["facts"]))
    wr(os.path.join(c7["t399_cache"], "t399_old17.txt"), pub7)
    wr(os.path.join(c7["t399_cache"], "t399_new17.txt"), pub7.replace("p = 0.139", "p = 0.200").replace("27 из 200", "28 из 200"))
    r7y = run_p7(c7)
    check("runner P7: the changed lines are shown as old and new with their index", any(x.startswith("  line ") and ("old: " in x or "new: " in x) for x in r7y["parts"][0]["facts"]) and r7y["parts"][0]["num"]["changed_lines"] == 1)
    # P8: the h8 facts
    f8 = r8["parts"][1]["facts"]
    check("runner P8: the half-income facts name the legs over 10 percent and their changes", f8[0] == "half A / half B income by sub_periods (published reading) against calendar NAV, 2 legs: legs whose half income differs by more than 10 percent: 1; legs where the sign of a half flips: 0"
          and f8[1] == "  BBB: A 30 -> 30 (+0.0%), B 70 -> 80 (+14.3%)" and f8[2] == "  AAA: A 30 -> 30 (+0.0%), B 70 -> 70 (+0.0%)")
    check("runner P8: the p values and the fuse lines of the two readings are stated", "p of the 'rule beats a random composition' test per cell, published: 0.139; calendar-NAV halves: 0.184" in f8
          and "0.6 fuse lines in the order printed: published 1 clean and 0 fired; calendar-NAV halves 0 clean and 1 fired; cells that move to 'fired': 1, to 'clean': 0 (first: ПРЕДОХРАНИТЕЛЬ СРАБОТАЛ: BBB несёт 0.63)" in f8)
    check("runner P8: the reading line says the branch stands and the cells change", f8[-1] == "reading: the published lines move under the calendar-NAV halves; the verdict branch STANDS, the significant cells CHANGE")
    check("runner P8: the facts of the H9 part", r8["parts"][0]["facts"][:3] == ["published selection block: 6 cells, significant 2 (3:B -> A, 12:B -> A); printed branch: one_side",
                                                                                 "old rule gives one_side, fixed rule gives one_side; the printed branch equals the fixed rule: True",
                                                                                 "the defect would have bitten with 3 one-sided cells of 6 (the old rule prints 'both' for them, the fixed rule 'one_side'); the report has 2"])
    # the operator paragraph with a mixture of labels
    mix = {p: _fake_result(p) for p in PAIR_IDS}
    mix["P1"] = _res("P1", [_part("P1a", "t", "AFFECTED", ["f"], {}), _part("P1b", "t", "NOT MEASURABLE", ["f"], {}), _part("P1c", "t", "NOT MEASURABLE", ["f"], {})], [], [], {"fp": mix["P1"]["extra"]["fp"]})
    mix["P7"] = _res("P7", [_part("P7", "t", "AFFECTED", ["f"], {"found_old": 5, "lines": 7, "changed_lines": 2})], [])
    para_mix = " ".join(operator_paragraph(mix))
    check("operator paragraph: affected and unmeasurable counts and the T-399 numbers come from the results", "Частей замера вышло 12: не затронуто 8, затронуто 2, по имеющимся документам не измерить 2" in para_mix
          and "воспроизводит опубликованный текст в 5 строках из 7, а между старым и исправленным различий строк: 2" in para_mix)
    para_none = " ".join(operator_paragraph({"P7": _res("P7", [_part("P7", "t", "NOT AFFECTED", ["f"], {})], []), "P2": _fake_result("P2")}))
    check("operator paragraph: a missing number reads as zero lines and as -1 changed lines, never a crash", "в 0 строках из 0, а между старым и исправленным различий строк: -1" in para_none)
    # run_all picks the p and h lines for the correction ids, and all lines when there is no p or h line
    rd = os.path.join(td, "rn_runall")
    wr(os.path.join(rd, "defect_exposure_lines.txt"), "[1] a :: b  x\n   p FINDINGS.md:70  T-616.4  2026-10-24 mechanism  post  a\n   n 2026-09.md:7  T-274.7  2026-09-17 works  b\n[2] c :: d  y\n   n 2026-09.md:8  T-379.3  2026-09-21 fails  c\n")
    saved3 = dict(RUNNERS)
    try:
        RUNNERS["P1"] = lambda ctx: _fake_result("P1")
        RUNNERS["P2"] = lambda ctx: _fake_result("P2")
        meta3 = {"now": "x", "command": "y", "tick_dirs": "z"}
        run_all({"reports": rd, "index_source": "idx"}, ["P1", "P2"], "", meta3, log=lambda s: None)
    finally:
        RUNNERS.clear()
        RUNNERS.update(saved3)
    check("run_all: the correction ids are the p and h lines when there are any, otherwise all lines of the row; the index source is carried", meta3["supersedes"] == {"P1": ["T-616.4"], "P2": ["T-379.3"]} and meta3["index_source"] == "idx")
    # ctx_costs: a catalog without a run id and a damaged card are not counted
    cc = mk("cost")
    wr(os.path.join(cc["catalog"], "T215_ROBO_AAAAAA__pabc", "control.json"), json.dumps({"payload": {"engine_seconds": 100, "peak_memory_mb": 1024}}))
    wr(os.path.join(cc["catalog"], "T215_ROBO_AAAAAA__pabc", "realmoney.json"), "{broken")
    wr(os.path.join(cc["catalog"], "T215_ROBO_BBBBBB", "control.json"), json.dumps({"payload": {"engine_seconds": 900, "peak_memory_mb": 9216}}))
    ctx_costs(cc)
    check("ctx_costs: only T215 catalogs with a run id count, a damaged card is skipped, one cell gives its own numbers", cc["cost_n"] == 1 and cc["cost_text_s"] == "100" and cc["cost_text_mem"] == "1.0 GB (max 1.0 GB, 1 cells)")
    cn = mk("costn")
    ctx_costs(cn)
    check("ctx_costs: with no stored card the texts say n/a", cn["cost_n"] == 0 and cn["cost_text_s"] == "n/a" and cn["cost_text_mem"] == "n/a")
    # ---------------------------------------------------------------- second pass of the runner checks
    def flagcats(n):
        out = []
        for i in range(n):
            out += [crd("FL%d" % i, "control", flags=["--account-leverage", "500"]), crd("FL%d" % i, "realmoney", flags=["--account-leverage", "40"])]
        return out
    for n_fl, want_in in ((3, True), (4, False)):
        cx = mk("p1b%d" % n_fl)
        cx["index"], cx["index_source"], cx["cost_text_mem"], cx["cost_text_s"] = flagcats(n_fl), "synthetic", "n/a", "n/a"
        check("runner P1: %d catalogs with two flag lists are %s the literal band 0 to 3" % (n_fl, "inside" if want_in else "outside"), hits(run_p1(cx))[0] is want_in)
    cx = mk("p2g")
    for n in ("T173_HOLDOUT_AUDNZD", "T173_HOLDOUT_EURCAD"):
        os.makedirs(os.path.join(cx["catalog"], n))
    cx["index"] = [{"cat": "T173_HOLDOUT_AUDNZD", "key": "P__aaaaaa__X__y", "window": w173}, {"cat": "OTHER", "key": "P__bbbbbb__X__y", "window": w173}]
    r2g = run_p2(cx)
    check("runner P2: a second recipe in a catalog that is not a T173 holdout is no conflict", labels(r2g)[1] == "NOT AFFECTED" and "addresses carried by two recipe fingerprints: 0" in r2g["parts"][1]["facts"])
    # P7 on Windows line ends, with three legs, with an existing cache directory, with a verdict line that changes
    pub7_crlf = pub7.replace(chr(10), chr(13) + chr(10))
    c7c = mk("p7c")
    c7c["t399"] = (fakeT, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub7_crlf, ["AAA", "BBB"])
    c7c["t399_cache"] = os.path.join(td, "rn_p7c", "cache")
    wr(os.path.join(c7c["t399_cache"], "t399_old17.txt"), pub7)
    wr(os.path.join(c7c["t399_cache"], "t399_new17.txt"), pub7)
    r7c = run_p7(c7c)
    check("runner P7: a published text with Windows line ends is read like the same text with Unix line ends", labels(r7c) == ["NOT AFFECTED"] and r7c["parts"][0]["num"]["reproduces"] is True)
    legs7b = legs7 + [{"symbol": "CCC", "monthly": dict(months), "flo": {850: -5.0}, "mar": {}, "cycles": [], "cur": {"nav": dict(months)}}]
    c7d = mk("p7d")
    c7d["t399"] = (fakeT, legs7b, [{}, {}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub7, ["AAA", "BBB", "CCC"])
    c7d["t399_cache"] = c7c["t399_cache"]
    r7d = run_p7(c7d)
    check("runner P7: the count of legs whose worst hour is in the last month counts those that are, not those that are not (1 of 3)", r7d["parts"][0]["facts"][2] == "half-B floor of each leg over the old and the fixed window: 3 legs, 1 change (BBB +200.00%); legs whose worst floating hour lies in the last month: 1")
    check("runner P7: the clause 'fewer than a quarter' is missed with 1 of 3 and hit with 0 of 3", hits(r7d)[0] is False and hits(run_p7(c7c))[0] is False)
    wr(os.path.join(c7c["t399_cache"], "t399_new17.txt"), pub7.replace("ЧИТАТЬ ТАК", "ЧИТАТЬ ТАКЖЕ"))
    r7e = run_p7(c7c)
    check("runner P7: a changed verdict line is counted against the clause 'the verdict word is the same'", hits(r7e)[2] is False and r7e["predict"][2][2] == "1 changed lines mention the verdict" and r7e["predict"][0][2] == "1 of 2 legs")
    c7n = mk("p7n")
    c7n["t399"] = c7["t399"]
    c7n["t399_cache"] = os.path.join(td, "rn_p7n", "cache")
    wr(os.path.join(c7n["t399_cache"], "t399_old17.txt"), pub7.replace("p = 0.139", "p = 0.300"))
    wr(os.path.join(c7n["t399_cache"], "t399_new17.txt"), pub7)
    check("runner P7: a reproducing old render has no 'does NOT reproduce' line, a non-reproducing one has it",
          not any("does NOT reproduce" in f for f in r7e["parts"][0]["facts"]) and any(f == "the old-window render does NOT reproduce the published text, so the diff cannot be read as the published numbers' shift" for f in run_p7(c7n)["parts"][0]["facts"]))
    c7z = mk("p7z")
    c7z["t399"] = (types.SimpleNamespace(**vars(fakeT)), legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub7, ["AAA", "BBB"])
    c7z["t399_cache"] = os.path.join(td, "rn_p7z", "existing")
    os.makedirs(c7z["t399_cache"])
    run_p7(c7z)
    check("runner P7: an existing cache directory is written into, not an error", os.path.exists(os.path.join(c7z["t399_cache"], "t399_old17.txt")))
    c7w = mk("p7w")
    c7w["t399"] = (types.SimpleNamespace(**vars(fakeT)), legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub7, ["AAA", "BBB"])
    c7w["t399_cache"] = os.path.join(td, "rn_p7w", "cache")
    wr(os.path.join(c7w["t399_cache"], "t399_old17.txt"), pub7)
    check("runner P7: a cache directory that holds only one of the two texts is not used (both are rendered)", any("rendered now (200 permutations each)" in f for f in run_p7(c7w)["parts"][0]["facts"]))
    # P8: render without a cache, nav text without the block, empty significant lists, the 12-line limit
    recorded = []
    fakeT4 = types.SimpleNamespace(**vars(fakeT))
    orig_income4 = fakeT4.income_in

    def render_nav(*a):
        recorded.append(fakeT4.income_in(legs7[1], 800, 1000))
        return ("RENDERED NAV", {})
    fakeT4.render = render_nav
    c8e = mk("p8e")
    c8e["t399"] = (fakeT4, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub7, ["AAA", "BBB"])
    r8e = run_p8(c8e)
    check("runner P8: without a cache the halves are rendered with the NAV reading in place (BBB half B 80, not 70) and the original reading is restored",
          recorded == [80.0] and fakeT4.income_in is orig_income4 and labels(r8e) == ["NOT AFFECTED", "AFFECTED"] and r8e["parts"][1]["num"]["sig_nav"] is None and r8e["parts"][1]["num"]["branch_stands"] is False
          and r8e["extra"]["correction"]["P8b"]["lines"] == [])
    check("runner P8: a NAV text without a selection block says the branch and the cells change, and prints no block line", r8e["parts"][1]["facts"][-1] == "reading: the published lines move under the calendar-NAV halves; the verdict branch CHANGES, the significant cells CHANGE"
          and not any(f.startswith("selection block under the NAV reading") for f in r8e["parts"][1]["facts"]))
    c8f = mk("p8f")
    c8f["t399"] = c7["t399"]
    c8f["t399_cache"] = os.path.join(td, "rn_p8f", "cache")
    wr(os.path.join(c8f["t399_cache"], "t399_nav17.txt"), pub7.replace("значимым в 2 из них: 3:B -> A, 12:B -> A.", "значимым в 0 из них: нет."))
    r8f = run_p8(c8f)
    check("runner P8: a NAV block with no significant cell reads 'none' and the published one lists its cells", "selection block under the NAV reading: 6 cells, significant 0 (none), branch one_side; published: significant 2 (3:B -> A, 12:B -> A), branch one_side" in r8f["parts"][1]["facts"]
          and r8f["parts"][1]["num"] == {"big_legs": 1, "sign_flips": 0, "legs": 2, "changed_lines": 1, "lines": len(pub7.split(chr(10))), "branch_stands": True, "cells": 6, "sig_published": 2, "sig_nav": 0})
    pub_none = pub7.replace("значимым в 2 из них: 3:B -> A, 12:B -> A.", "значимым в 0 из них: нет.").replace("значимость есть ТОЛЬКО с одной стороны раскола", "правило отбора состава по доход/пол не бьёт")
    c8g = mk("p8g")
    c8g["t399"] = (fakeT, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub_none, ["AAA", "BBB"])
    c8g["t399_cache"] = os.path.join(td, "rn_p8g", "cache")
    wr(os.path.join(c8g["t399_cache"], "t399_nav17.txt"), pub_none)
    r8g = run_p8(c8g)
    check("runner P8: a published block with no significant cell and the 'none' branch is consistent with the fixed rule; the bite example names no cells", labels(r8g)[0] == "NOT AFFECTED" and r8g["parts"][0]["facts"][0] == "published selection block: 6 cells, significant 0 (none); printed branch: none"
          and r8g["parts"][0]["num"] == {"agree": True})
    long_pub = pub7 + chr(10).join("L%d" % i for i in range(20))
    long_nav = pub7 + chr(10).join(("M%d" % i) if i < 15 else ("L%d" % i) for i in range(20))
    c8h = mk("p8h")
    c8h["t399"] = (fakeT, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), long_pub, ["AAA", "BBB"])
    c8h["t399_cache"] = os.path.join(td, "rn_p8h", "cache")
    wr(os.path.join(c8h["t399_cache"], "t399_nav17.txt"), long_nav)
    r8h = run_p8(c8h)
    check("runner P8: at most twelve differing lines are shown, with the line number, the published text and the NAV text", sum(1 for f in r8h["parts"][1]["facts"] if f.startswith("  line ") and " published: " in f) == 12 and sum(1 for f in r8h["parts"][1]["facts"] if f.startswith("  line ") and " NAV halves: " in f) == 12
          and r8h["parts"][1]["num"]["changed_lines"] == 15 and any(f.endswith("published: L11") for f in r8h["parts"][1]["facts"]) and not any(f.endswith("published: L12") for f in r8h["parts"][1]["facts"]))
    exact12_pub = pub7 + chr(10).join("L%d" % i for i in range(12))
    exact12_nav = pub7 + chr(10).join("M%d" % i for i in range(12))
    c8x = mk("p8x")
    c8x["t399"] = (fakeT, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), exact12_pub, ["AAA", "BBB"])
    c8x["t399_cache"] = os.path.join(td, "rn_p8x", "cache")
    wr(os.path.join(c8x["t399_cache"], "t399_nav17.txt"), exact12_nav)
    r8x = run_p8(c8x)
    check("runner P8: exactly twelve differing lines are all shown and no 'more lines' note is made", r8x["parts"][1]["num"]["changed_lines"] == 12 and sum(1 for f in r8x["parts"][1]["facts"] if f.startswith("  line ") and " published: " in f) == 12
          and not any(f.startswith("  ... and") for f in r8x["parts"][1]["facts"]))
    para_empty = " ".join(operator_paragraph({"P8": _res("P8", [_part("P8a", "t", "NOT AFFECTED", ["f"], {}), _part("P8b", "t", "AFFECTED", ["f"], {})], [])}))
    check("operator paragraph: an affected part with no numbers reads zeros, not ones", "у 0 ног из 0 он расходится больше чем на 10%" in para_empty and "сдвигаются 0 строк из 0" in para_empty and "становится None из None вместо None" in para_empty)
    check("runner P8: the part H9 reports the agreement as a number", r8["parts"][0]["num"] == {"agree": True})
    check("runner P8: more than twelve differing lines say how many are not shown", "  ... and 3 more differing lines not shown" in r8h["parts"][1]["facts"] and "  ... and" not in " ".join(r8["parts"][1]["facts"][:3]))
    para8 = " ".join(operator_paragraph({"P8": _res("P8", [_part("P8a", "t", "NOT AFFECTED", ["f"], {}), _part("P8b", "t", "AFFECTED", ["f"], {"big_legs": 7, "legs": 17, "changed_lines": 27, "lines": 276, "cells": 6, "sig_published": 2, "sig_nav": 1, "branch_stands": True})], [])}))
    check("operator paragraph: the only affected part is told with its numbers and the verdict word that stands", "у 7 ног из 17 он расходится больше чем на 10%" in para8 and "сдвигаются 27 строк из 276" in para8
          and "значимых клеток отбора состава становится 1 из 6 вместо 2" in para8 and "«отбор состава не установлен» остаётся" in para8)
    check("operator paragraph: a changed verdict word is told as changed, a not affected part is not told at all", "меняется" in " ".join(operator_paragraph({"P8": _res("P8", [_part("P8a", "t", "NOT AFFECTED", ["f"], {}), _part("P8b", "t", "AFFECTED", ["f"], {"branch_stands": False})], [])}))
          and "Единственная затронутая часть" not in " ".join(operator_paragraph({"P8": _res("P8", [_part("P8a", "t", "NOT AFFECTED", ["f"], {}), _part("P8b", "t", "NOT AFFECTED", ["f"], {})], [])})))
    wr(os.path.join(c10["reports"], "T409_reach_vs_target.txt"), _t409_sample().replace("СРЕДНИЙ |rho(R)| 0.0000", "СРЕДНИЙ |rho(R)| 0.2640"))
    r10c = run_p10(c10)
    check("runner P10: a failing sentence reads 'exactly FAILS, within 0.01 FAILS' with the number that fails it",
          r10c["parts"][0]["facts"][1] == "C1 printed=True  claim: the null is passed: p on the mean |rho(R)| <= 0.05  -> p_mean 0.264; exactly FAILS, within 0.01 FAILS")
    # P8 and the cache: the current directory is not a cache, an existing cache directory is written into, Windows line ends in the published text
    rec5 = []
    fakeT5 = types.SimpleNamespace(**vars(fakeT))
    fakeT5.render = lambda *a: (rec5.append(1) or "RENDERED NAV", {})
    c8w = mk("p8w")
    c8w["t399"] = (fakeT5, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub7, ["AAA", "BBB"])
    cwd_dir = os.path.join(td, "cwdtest")
    os.makedirs(cwd_dir)
    wr(os.path.join(cwd_dir, "t399_nav17.txt"), "FROM THE CURRENT DIRECTORY")
    old_cwd = os.getcwd()
    os.chdir(cwd_dir)
    try:
        run_p8(c8w)
    finally:
        os.chdir(old_cwd)
    check("runner P8: with no cache directory a file of the same name in the current directory is not read as the NAV render", rec5 == [1])
    check("runner P8: a render that never asks for a half income is NOT MEASURABLE (the NAV reading did not fire)", labels(run_p8(c8w))[1] == "NOT MEASURABLE"
          and "the NAV reading was never asked for a half window during the render, so the render is the published reading again: no reading" in run_p8(c8w)["parts"][1]["facts"])
    check("runner P8: a render that asks for a half income once reports it", "the calendar-NAV reading reached the render: income_in was asked for a half window 1 time(s) during the render" in r8e["parts"][1]["facts"])
    c8i = mk("p8i")
    c8i["t399"] = (fakeT5, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub7, ["AAA", "BBB"])
    c8i["t399_cache"] = os.path.join(td, "rn_p8i", "existing")
    os.makedirs(c8i["t399_cache"])
    run_p8(c8i)
    check("runner P8: an existing empty cache directory receives the NAV render", io.open(os.path.join(c8i["t399_cache"], "t399_nav17.txt"), encoding="utf-8").read() == "RENDERED NAV")
    c8j = mk("p8j")
    c8j["t399"] = (fakeT, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub7_crlf, ["AAA", "BBB"])
    c8j["t399_cache"] = os.path.join(td, "rn_p8j", "cache")
    wr(os.path.join(c8j["t399_cache"], "t399_nav17.txt"), pub7)
    r8j = run_p8(c8j)
    check("runner P8: a published text with Windows line ends compared with a NAV text with Unix ones moves no line", labels(r8j) == ["NOT AFFECTED", "NOT AFFECTED"] and r8j["parts"][1]["num"]["changed_lines"] == 0)
    check("expected_pad: the robo pad is rounded to two decimals, not one or three", expected_pad({"profile": "robo", "slippage_pips": 0.345}) == 0.34)
    # the NAV reading counts as fired when the render asks for a half window with either bound, not for the whole window
    for what, call, want in (("the whole window only", lambda T_: T_.income_in(legs7[1]), "NOT MEASURABLE"), ("a lower bound only", lambda T_: T_.income_in(legs7[1], 800), "AFFECTED"),
                             ("an upper bound only", lambda T_: T_.income_in(legs7[1], None, 900), "AFFECTED"), ("both bounds", lambda T_: T_.income_in(legs7[1], 800, 1000), "AFFECTED")):
        fk = types.SimpleNamespace(**vars(fakeT))
        fk.render = (lambda c_: (lambda *a: (c_(fk), ("RENDERED NAV", {}))[1]))(call)
        cf = mk("p8k")
        cf["t399"] = (fk, legs7, [{}, {}], ("ПЛАТНАЯ", ("a", "b"), 1.0, []), pub7, ["AAA", "BBB"])
        check("runner P8: a render that asks for %s is %s on the NAV part" % (what, want), labels(run_p8(cf))[1] == want)


def _self_test_body(td: str, check) -> None:
    import types
    # ---------------------------------------------------------------- P1: headers, index, footprint
    spaced = ('{"study": "t215_realmoney", "key": "control", "symbol": "AUDCAD", "window": ["2022-06-01", "2026-07-15"], '
              '"worker_flags": ["--interleaved", "--account-leverage", "500"], "payload": {"x": 1}}')
    h = parse_study_header(spaced)
    check("header: a spaced study card parses to its five fields", h == {"study": "t215_realmoney", "key": "control", "symbol": "AUDCAD", "window": ["2022-06-01", "2026-07-15"],
                                                                        "flags": ["--interleaved", "--account-leverage", "500"]})
    h2 = parse_study_header('{"study":"t556","key":"twin_AUDCAD","symbol":"AUDCAD","window":["2022-06-01","2026-07-15"],"payload":{"a":1}}')
    check("header: a compact card without worker_flags reads flags None", h2 is not None and h2["flags"] is None and h2["key"] == "twin_AUDCAD")
    check("header: JSON opening with a newline and an indent still parses", (parse_study_header('{\n "study": "s", "key": "k", "symbol": "X", "window": ["a", "b"], "payload": {}}') or {}).get("key") == "k")
    check("header: a run-format card is not a study card", parse_study_header('{"schema_version": 1, "kind": "run", "study": "x"}') is None)
    check("header: a study card cut before its payload is bad", parse_study_header('{"study": "s", "key": "k", "symbol": "X", "window": ["a", "b"], "worker_flags": ["--a"') == {"bad": True})
    check("header: an unparseable prefix is bad", parse_study_header('{"study": "s", "key": "k" "oops": 1, "payload": {}}') == {"bad": True})
    check("header: the empty string is not a card", parse_study_header("") is None)
    check("header: a list is not a card", parse_study_header("[1, 2]") is None)
    # read_head: plain, gzip, a cut inside a two-byte character
    pj = os.path.join(td, "plain.json")
    with io.open(pj, "w", encoding="utf-8", newline="\n") as f:
        f.write("ф" * 3000)
    check("read_head: a cut inside a character does not raise and keeps the first character", read_head(pj, 3) == "ф" + chr(0xFFFD))
    check("read_head: the default cut is 4096 bytes", len(read_head(pj).encode("utf-8", "replace")) <= 4096 + 2 and len(read_head(pj)) >= 2000)
    pg = os.path.join(td, "z.json.gz")
    with gzip.open(pg, "wb") as f:
        f.write(spaced.encode("utf-8"))
    check("read_head: a gzip file reads through", read_head(pg) == spaced and read_head(pg, 5) == spaced[:5])
    # build_study_index on a small catalog tree
    cat = os.path.join(td, "run_catalog")
    os.makedirs(os.path.join(cat, "DAY_X"))
    os.makedirs(os.path.join(cat, "NAMED_Y"))
    with io.open(os.path.join(cat, "DAY_X", "d20240101.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(spaced.replace('"control"', '"d20240101"'))
    with gzip.open(os.path.join(cat, "DAY_X", "d20240102.json.gz"), "wb") as f:
        f.write(spaced.replace('"control"', '"d20240102"').encode("utf-8"))
    with io.open(os.path.join(cat, "NAMED_Y", "control.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(spaced)
    with io.open(os.path.join(cat, "NAMED_Y", "broken.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write('{"study": "s", "key": "b"')
    with io.open(os.path.join(cat, "NAMED_Y", "list.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write("[1, 2, 3]")
    with io.open(os.path.join(cat, "NAMED_Y", "notes.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(spaced)
    os.makedirs(os.path.join(cat, "LINK_Z"))
    with io.open(os.path.join(cat, "LINK_Z", "d20240101.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(spaced)
    os.makedirs(os.path.join(cat, "AAA_OK"))
    os.makedirs(os.path.join(cat, "AAB_BOOM"))
    os.makedirs(os.path.join(cat, "AAC_BADGZ"))
    for dn in ("AAA_OK", "AAB_BOOM"):
        with io.open(os.path.join(cat, dn, "d20240101.json"), "w", encoding="utf-8", newline="\n") as f:
            f.write(spaced)
    with open(os.path.join(cat, "AAC_BADGZ", "x.json.gz"), "wb") as f:
        f.write(b"this is not a gzip stream")
    cache = os.path.join(td, "index.jsonl")
    real_islink, real_listdir = os.path.islink, os.listdir
    os.path.islink = lambda q: os.path.basename(q) == "LINK_Z" or real_islink(q)       # a symbolic link needs a privilege on Windows: stand it in

    def listdir_boom(q):
        if os.path.basename(str(q)) == "AAB_BOOM":
            raise OSError("listing refused")
        return real_listdir(q)
    os.listdir = listdir_boom
    try:
        rows = build_study_index(cat, cache_path=cache)
    finally:
        os.path.islink, os.listdir = real_islink, real_listdir
    keyset = sorted((r["cat"], r["file"]) for r in rows)
    check("index: study cards of both forms, one bad header, no list card, no txt file; an unlistable catalog and a damaged gzip are skipped, not fatal",
          keyset == [("AAA_OK", "d20240101.json"), ("DAY_X", "d20240101.json"), ("DAY_X", "d20240102.json.gz"), ("NAMED_Y", "broken.json"), ("NAMED_Y", "control.json")])
    check("index: a catalog that is a symbolic link is skipped", all(r["cat"] != "LINK_Z" for r in rows))
    check("index: the bad header is marked bad and carries no fields", [r for r in rows if r["file"] == "broken.json"][0] == {"cat": "NAMED_Y", "file": "broken.json", "bad": True})
    good = [r for r in rows if r["file"] == "control.json"][0]
    check("index: a good record carries mtime, size and the header fields", good["size"] > 0 and good["mtime"] > 0 and good["flags"][0] == "--interleaved" and good["window"][0] == "2022-06-01")
    check("index: the cache file round-trips through load_index", load_index(cache) == rows)
    # key shape, day catalog
    check("key_shape: a date key is a day key", key_shape("d20240724") == "day")
    check("key_shape: a date key with a missing digit is no date key (it reads as eight hex characters), a short one is named", key_shape("d2024072") == "hex" and key_shape("d20240") == "named")
    check("key_shape: a hash with a short prefix is hex", key_shape("c_4a414ba0") == "hex" and key_shape("f_0123456789abcdef") == "hex")
    check("key_shape: seven hex characters are not enough", key_shape("abcdef0") == "named")
    check("key_shape: nine digits after d are no date key; the prefix may be three letters but not four", key_shape("d202407245") == "hex" and key_shape("abc_0123456789") == "hex" and key_shape("abcd_0123456789") == "named")
    check("key_shape: an arm name is named", key_shape("control") == "named" and key_shape("eurgbp_buy_t00") == "named" and key_shape("realmoney_cbm2") == "named")
    nine = [{"key": "d2024010%d" % i} for i in range(1, 10)] + [{"key": "control"}]
    eight = [{"key": "d2024010%d" % i} for i in range(1, 9)] + [{"key": "a"}, {"key": "b"}]
    check("is_day_catalog: nine of ten is the boundary and counts", is_day_catalog(nine))
    check("is_day_catalog: eight of ten does not", not is_day_catalog(eight))
    check("is_day_catalog: an empty catalog is not a day catalog", not is_day_catalog([]))
    # flags
    check("flag_map: values follow their flag, a stray leading token is ignored", flag_map(["x", "--a", "1", "2", "--b"]) == {"--a": ("1", "2"), "--b": ()})
    check("flag_map: None reads as empty", flag_map(None) == {})
    check("flag_map: a negative number is a value, not a flag; a repeated flag keeps its first values and adds the next", flag_map(["--a", "-5"]) == {"--a": ("-5",)} and flag_map(["--a", "1", "--a", "2"]) == {"--a": ("1", "2")})
    check("flag_diff: identical lists differ in nothing", flag_diff(["--a", "1"], ["--a", "1"]) == set())
    check("flag_diff: a changed value and a flag present on one side are both named", flag_diff(["--a", "1", "--c"], ["--a", "2"]) == {"--a", "--c"})
    # study_footprint
    def row(cat, key, sym="AAA", w=("2022-06-01", "2026-07-15"), flags=None, mtime=5000):
        return {"cat": cat, "file": key + ".json", "key": key, "symbol": sym, "window": list(w), "flags": flags if flags is not None else ["--a", "1"], "mtime": mtime, "size": 1}
    rows = [row("DAY_A", "d20240101", w=("2024-01-01", "2024-12-31")), row("DAY_A", "d20240102", w=("2024-01-02", "2024-12-31")), row("DAY_A", "d20240103", w=("2024-01-04", "2024-12-31")), row("DAY_A", "d20240104", w=("2024-01-05", "2024-12-31")),
            row("MIX_START", "a", w=("2022-06-01", "2026-07-15")), row("MIX_START", "b", w=("2022-07-01", "2026-07-15")),
            row("TWO_SYMS", "a", sym="S1", w=("2022-06-01", "2026-07-15")), row("TWO_SYMS", "b", sym="S2", w=("2023-06-01", "2026-07-15")),
            row("FLAG_OK", "control", flags=["--account-leverage", "500", "--x"]), row("FLAG_OK", "realmoney", flags=["--account-leverage", "40", "--x"]),
            row("FLAG_BAD", "control", flags=["--account-leverage", "500"]), row("FLAG_BAD", "realmoney", flags=["--account-leverage", "500", "--enable-swap"]),
            row("END_MIX", "a", w=("2022-06-01", "2026-07-15")), row("END_MIX", "b", w=("2022-06-01", "2026-07-13")),
            row("T215_ROBO_AUDCAD__p90ca23f6", "control", mtime=999), row("T215_ROBO_AUDCAD__p90ca23f6", "realmoney", mtime=1000),
            row("T274_POOL_BUY_EURGBP_PAD0p30", "base", mtime=1001),
            row("HEX_ONLY", "c_4a414ba0"), row("HEX_ONLY", "c_4a414ba1"), row("HEX_MIXED", "c_4a414ba0"), row("HEX_MIXED", "named_one"),
            {"cat": "BADCAT", "file": "x.json", "bad": True}]
    fp = study_footprint(rows, fix_epoch=1000)
    check("footprint: bad records are counted apart from cards", fp["bad"] == 1 and fp["cards"] == len(rows) - 1)
    check("footprint: the day catalog is recognised with its four cards and the other catalogs are counted apart", fp["day_catalogs"] == 1 and fp["day_cards"] == 4 and fp["other_catalogs"] == 9 and fp["other_cards"] == 17 and fp["catalogs"] == 10)
    check("footprint: two day cards have a window start different from their key date, listed once per catalog", fp["day_start_mismatch_cards"] == 2 and fp["day_start_mismatch_catalogs"] == ["DAY_A"])
    check("footprint: two starts for ONE symbol is mixed, two symbols with one start each is not", fp["mixed_start_catalogs"] == ["MIX_START"])
    check("footprint: two ends alone are listed as mixed ends and not as mixed starts", fp["mixed_end_catalogs"] == ["END_MIX"] and "END_MIX" not in fp["mixed_start_catalogs"])
    check("footprint: leverage-only difference is designed, a swap flag is not", fp["flags_designed_only_catalogs"] == 1 and fp["flags_unexplained_catalogs"] == ["FLAG_BAD"] and sorted(fp["flags_differ_catalogs"]) == ["FLAG_BAD", "FLAG_OK"])
    check("footprint: named-key catalogs are those holding a key that is neither a date nor a hash (8 of them, 15 cards)", fp["named_key_catalogs"] == 8 and fp["named_key_cards"] == 15 and "HEX_ONLY" not in fp["named_families"])
    check("footprint: a write time before the fix epoch is pre-fix, at the epoch and after it is post", fp["named_pre_fix"] == 1 and fp["named_post_fix"] == 14)
    check("footprint: exactly the card at 999 is before the epoch among the T215 pair", [r["mtime"] < 1000 for r in rows if r["cat"].startswith("T215_ROBO")] == [True, False])
    check("footprint: the family is the catalog name without symbol and run id", fp["named_families"]["T215_ROBO"] == 2 and fp["named_families"]["T274_POOL_BUY"] == 1)
    gap_eq = [row("C1", "a", mtime=0), row("C1", "b", mtime=CLUSTER_GAP_S)]
    gap_gt = [row("C2", "a", mtime=0), row("C2", "b", mtime=CLUSTER_GAP_S + 1)]
    check("footprint: a gap of exactly 12 hours is one cluster, one second more is two", study_footprint(gap_eq, 10 ** 9)["multi_cluster_catalogs"] == [] and study_footprint(gap_gt, 10 ** 9)["multi_cluster_catalogs"] == ["C2"])
    gap_desc = [row("C3", "a", mtime=CLUSTER_GAP_S + 1), row("C3", "b", mtime=0)]
    check("footprint: write times are sorted before the gaps are looked at", study_footprint(gap_desc, 10 ** 9)["multi_cluster_catalogs"] == ["C3"])
    check("footprint: an empty index gives zeros", study_footprint([])["cards"] == 0 and study_footprint([])["catalogs"] == 0)
    # ---------------------------------------------------------------- P2
    types_seen = tick_time_types([os.path.join(td, "nodir")], schema_of=lambda p: "x")
    check("ticks: a missing directory reads zero files", types_seen["files"] == 0 and not types_seen["types"])
    tk = os.path.join(td, "ticks")
    os.makedirs(os.path.join(tk, "sub"))
    for rel in ("a.parquet", "b.parquet", os.path.join("sub", "c.parquet"), "d_rates.parquet", "e.parquet", "f.txt"):
        with open(os.path.join(tk, rel), "wb") as f:
            f.write(b"x")
    names = {"a.parquet": "timestamp[ns]", "b.parquet": "timestamp[us]", "c.parquet": "timestamp[ns]"}

    def stub_schema(p):
        n = os.path.basename(p)
        if n not in names:
            raise ValueError("unreadable")
        return names[n]
    tt = tick_time_types([tk], schema_of=stub_schema)
    check("ticks: types are counted, rates files skipped, subdirectories walked, non-parquet ignored", dict(tt["types"]) == {"timestamp[ns]": 2, "timestamp[us]": 1} and tt["files"] == 4)
    check("ticks: an unreadable file is counted and named, not fatal", [os.path.basename(p) for p in tt["unreadable"]] == ["e.parquet"])
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
        real = os.path.join(td, "real")
        os.makedirs(real)
        pq.write_table(pa.table({"time": pa.array([1, 2], type=pa.timestamp("ns")), "bid": [1.0, 2.0]}), os.path.join(real, "n.parquet"))
        pq.write_table(pa.table({"time": pa.array([1, 2], type=pa.timestamp("us")), "bid": [1.0, 2.0]}), os.path.join(real, "u.parquet"))
        rt = tick_time_types([real])
        check("ticks: the real pyarrow schema names ns and us", dict(rt["types"]) == {"timestamp[ns]": 1, "timestamp[us]": 1} and not rt["unreadable"])
    except ImportError:
        check("ticks: pyarrow is available for the schema census", False)
    pres = catalogs_present(cat, ["DAY_X", "NOPE"])
    check("catalogs_present: a directory is yes, a missing one no", pres == {"DAY_X": True, "NOPE": False})

    def parse_key_stub(k):
        parts = str(k).split("__")
        return (parts[0], parts[1], "__".join(parts[2:])) if len(parts) >= 3 else None
    w1, w2 = ["2022-06-01", "2026-07-15"], ["2022-06-01", "2026-07-01"]
    ents = [{"key": "P__aaaaaa__X__y", "window": w1}, {"key": "P__bbbbbb__X__y", "window": w1}, {"key": "P__aaaaaa__X__z", "window": w1},
            {"key": "P__aaaaaa__X__q", "window": w1}, {"key": "P__bbbbbb__X__q", "window": w2}, {"key": "plain", "window": w1}, {"key": "P__aaaaaa__X__y", "window": w1}]
    cf = t173_conflicts(ents, parse_key_stub)
    check("t173: one address with two recipes is a conflict, with its fingerprints sorted", cf == [(("P", "X__y", "2022-06-01", "2026-07-15"), ["aaaaaa", "bbbbbb"])])
    check("t173: the same recipe twice, another window and an unparsable key are not conflicts", len(cf) == 1)
    # ---------------------------------------------------------------- P3
    cd = os.path.join(td, "cache")
    os.makedirs(cd)

    def put_window(name, q):
        with open(os.path.join(cd, name), "wb") as f:
            f.write(b"x")
        if q is not None:
            with io.open(os.path.join(cd, name + ".quality.json"), "w", encoding="utf-8", newline="\n") as f:
                f.write(q if isinstance(q, str) else json.dumps(q))
    g_in = {"start": "2022-06-10T00:00:00", "end": "2022-06-12T00:00:00", "duration_hours": 48.0}
    g_hol = {"start": "2022-06-20T00:00:00", "end": "2022-06-21T00:00:00", "holiday": "Christmas Day"}
    put_window("AAA_2022-01-01_2022-12-31_0123456789abcdef.parquet", {"gaps": [g_in, g_hol], "verified": True})
    put_window("AAA_2022-06-01_2022-07-01_1123456789abcdef.parquet", {"gaps": [], "verified": False})
    put_window("AAA_2022-06-01_2022-06-15_2123456789abcdef.parquet", None)
    put_window("BBB_2022-06-01_2022-07-01_3123456789abcdef.parquet", "{not json")
    put_window("notacache.parquet", {"gaps": []})
    wins = load_cache_windows(cd)
    byname = {w["name"][:14]: w for w in wins}
    check("cache: only names of the cache pattern are windows", len(wins) == 4)
    check("cache: a sidecar's gaps carry start, end and the holiday label", byname["AAA_2022-01-01"]["gaps"][1][2] == "Christmas Day" and byname["AAA_2022-01-01"]["gaps"][0][2] == "" and byname["AAA_2022-01-01"]["verified"])
    nosc = [w for w in wins if w["name"].startswith("AAA_2022-06-01_2022-06-15")][0]
    badsc = [w for w in wins if w["sym"] == "BBB"][0]
    check("cache: a missing sidecar and a damaged one both read sidecar=False", not nosc["sidecar"] and not badsc["sidecar"])
    check("cache: a missing directory reads no windows", load_cache_windows(os.path.join(td, "nocache")) == [])
    wide = [w for w in wins if w["name"].startswith("AAA_2022-01-01")][0]
    narrow = [w for w in wins if w["name"].startswith("AAA_2022-06-01_2022-07-01")][0]
    check("trustworthy: signed with gaps is, unsigned with gaps is not, no gaps is, no sidecar is not",
          trustworthy(wide) and trustworthy(narrow) and not trustworthy(nosc) and not trustworthy({"sidecar": True, "verified": False, "gaps": [1]}) and trustworthy({"sidecar": True, "verified": False, "gaps": []}))
    pairs = nested_pairs(wins)
    pn = sorted((a["name"][:25], b["name"][:25]) for a, b in pairs)
    check("nested: windows of one symbol inside a wider one pair up (three here), another symbol and the window itself do not",
          ("AAA_2022-06-01_2022-07-01", "AAA_2022-01-01_2022-12-31") in pn and ("AAA_2022-06-01_2022-06-15", "AAA_2022-06-01_2022-07-01") in pn and len(pairs) == 3)
    mk = lambda s, a, b, gaps=(), ver=False: {"sym": s, "d0": dt.datetime.strptime(a, "%Y-%m-%d"), "d1": dt.datetime.strptime(b, "%Y-%m-%d"), "name": "%s_%s_%s" % (s, a, b), "gaps": list(gaps), "verified": ver, "sidecar": True}
    D = lambda s: dt.datetime.fromisoformat(s)
    check("nested: equal start with a longer end counts, a partial overlap does not, an identical span does not",
          len(nested_pairs([mk("A", "2022-01-01", "2022-02-01"), mk("A", "2022-01-01", "2022-03-01")])) == 1
          and len(nested_pairs([mk("A", "2022-01-01", "2022-02-01"), mk("A", "2022-01-15", "2022-03-01")])) == 0
          and len(nested_pairs([mk("A", "2022-01-01", "2022-02-01"), mk("A", "2022-01-01", "2022-02-01")])) == 0)
    nar = mk("A", "2022-06-01", "2022-07-01")
    inside = (D("2022-06-10T00:00:00"), D("2022-06-12T00:00:00"), "")
    check("unlisted: a gap inside the span that the narrow sidecar lacks is unlisted and 'inside'", unlisted_gaps(nar, mk("A", "2022-01-01", "2022-12-31", [inside])) == [(inside[0], inside[1], "inside", "")])
    check("unlisted: the holiday label travels with the gap", unlisted_gaps(nar, mk("A", "2022-01-01", "2022-12-31", [(inside[0], inside[1], "Christmas Day")]))[0][3] == "Christmas Day")
    cross = (D("2022-06-30T20:00:00"), D("2022-07-03T00:00:00"), "")
    check("unlisted: a gap crossing the narrow end is 'boundary'", unlisted_gaps(nar, mk("A", "2022-01-01", "2022-12-31", [cross]))[0][2] == "boundary")
    out_of = (D("2022-05-20T00:00:00"), D("2022-05-25T00:00:00"), "")
    touch = (D("2022-05-30T00:00:00"), D("2022-06-01T00:00:00"), "")
    check("unlisted: a gap outside the span, and one ending exactly at the span start, are not overlapping", unlisted_gaps(nar, mk("A", "2022-01-01", "2022-12-31", [out_of, touch])) == [])
    narrow_has = mk("A", "2022-06-01", "2022-07-01", [(D("2022-06-11T00:00:00"), D("2022-06-13T00:00:00"), "")])
    check("unlisted: an overlapping narrow gap lists it, a narrow gap that only touches does not",
          unlisted_gaps(narrow_has, mk("A", "2022-01-01", "2022-12-31", [inside])) == []
          and len(unlisted_gaps(mk("A", "2022-06-01", "2022-07-01", [(D("2022-06-12T00:00:00"), D("2022-06-13T00:00:00"), "")]), mk("A", "2022-01-01", "2022-12-31", [inside]))) == 1)
    wide_signed = mk("A", "2022-01-01", "2022-12-31", [inside], ver=True)
    c1 = cache_census([nar, wide_signed])
    check("census: a signed wide window with an inside unlabelled gap is the dangerous class", c1["pairs"] == 1 and c1["danger_gaps"] == 1 and c1["unlisted_inside_nonholiday"] == 1 and c1["unlisted_signed"] == 1 and c1["pairs_wide_trustworthy"] == 1)
    c2 = cache_census([nar, mk("A", "2022-01-01", "2022-12-31", [inside], ver=False)])
    check("census: the same gap in an UNSIGNED wide window is unlisted but not dangerous (the loader would not pick it)", c2["unlisted_gaps"] == 1 and c2["danger_gaps"] == 0 and c2["pairs_wide_trustworthy"] == 0)
    c3 = cache_census([nar, mk("A", "2022-01-01", "2022-12-31", [cross], ver=True)])
    check("census: a boundary gap is counted as boundary, never as dangerous", c3["unlisted_boundary"] == 1 and c3["danger_gaps"] == 0 and c3["unlisted_inside"] == 0)
    c4 = cache_census([nar, mk("A", "2022-01-01", "2022-12-31", [(inside[0], inside[1], "Christmas Day")], ver=True)])
    check("census: an inside gap with a holiday label is not dangerous", c4["unlisted_inside"] == 1 and c4["unlisted_inside_nonholiday"] == 0 and c4["danger_gaps"] == 0)
    check("census: windows without a sidecar make no pairs", cache_census([dict(nar, sidecar=False), wide_signed])["pairs"] == 0)
    # ---------------------------------------------------------------- P4 / P5
    man = {"profile": "cent", "pad_pips": 1.5, "tape_pips": 0.6, "alfa_pips": 1.8, "slippage_pips": 0.3, "deposit": 90000, "date_from": "2022-06-01", "date_to": "2026-07-15",
           "leverage": {"control": 500, "realmoney": 40}, "arms": {"control": {"x": 1}, "realmoney": {"x": 1, "spread_pad_pips": 1.5}, "realmoney_cbm2": {"spread_pad_pips": 1.5}}}
    check("expected_pad: book minus tape plus slippage, rounded", expected_pad(man) == 1.5)
    check("expected_pad: robo is the slippage alone", expected_pad({"profile": "robo", "slippage_pips": 0.3}) == 0.3)
    check("expected_pad: a tape wider than the book leaves the slippage", expected_pad({"profile": "alfa", "alfa_pips": 0.5, "tape_pips": 0.9, "slippage_pips": 0.3}) == 0.3)
    check("expected_pad: a cent manifest without the book spread cannot be recomputed", expected_pad({"profile": "cent", "tape_pips": 0.6}) is None)
    check("expected_pad: no profile with a book spread reads as alfa, a missing slippage as 0.3", expected_pad({"alfa_pips": 2.0, "tape_pips": 0.6, "slippage_pips": None}) == 1.7)
    check("manifest: a consistent manifest has no problem", manifest_pad_problems(man) == [])
    check("manifest: a zero pad and a text pad are both 'missing'", "pad_missing_or_nonpositive" in manifest_pad_problems(dict(man, pad_pips=0)) and "pad_missing_or_nonpositive" in manifest_pad_problems(dict(man, pad_pips="x")))
    check("manifest: a realmoney arm with another pad is named by its arm", "arm_pad_mismatch:realmoney" in manifest_pad_problems(dict(man, arms=dict(man["arms"], realmoney={"spread_pad_pips": 1.4}))))
    check("manifest: a realmoney_* arm without a pad is a mismatch too", "arm_pad_mismatch:realmoney_cbm2" in manifest_pad_problems(dict(man, arms=dict(man["arms"], realmoney_cbm2={"y": 1}))))
    check("manifest: a control arm with a pad is named, a zero pad on control is fine", "control_carries_pad" in manifest_pad_problems(dict(man, arms=dict(man["arms"], control={"spread_pad_pips": 0.3})))
          and manifest_pad_problems(dict(man, arms=dict(man["arms"], control={"spread_pad_pips": 0.0}))) == [])
    p20 = dict(man, pad_pips=2.0, arms={"control": {}, "realmoney": {"spread_pad_pips": 2.0}})
    check("manifest: a pad that its own book and tape do not give is 'not recomputable' and nothing else", manifest_pad_problems(p20) == ["pad_not_recomputable"])
    check("manifest: a rounding difference of 0.01 passes, 0.02 does not", manifest_pad_problems(dict(man, pad_pips=1.51, arms={"control": {}, "realmoney": {"spread_pad_pips": 1.51}})) == []
          and "pad_not_recomputable" in manifest_pad_problems(dict(man, pad_pips=1.52, arms={"control": {}, "realmoney": {"spread_pad_pips": 1.52}})))
    check("arm_group: control is its own group, every realmoney* arm is the realmoney group", arm_group("control") == "control" and arm_group("realmoney_cbm2") == "realmoney")
    crow = {"key": "realmoney", "window": ["2022-06-01", "2026-07-15"], "flags": ["--reference-deposit", "90000", "--account-leverage", "40"]}
    check("card_vs_manifest: a matching card has no problem", card_vs_manifest(crow, man) == [])
    check("card_vs_manifest: a wrong window start and a wrong window end are named", card_vs_manifest(dict(crow, window=["2022-06-02", "2026-07-15"]), man) == ["window_start"] and card_vs_manifest(dict(crow, window=["2022-06-01", "2026-07-14"]), man) == ["window_end"])
    check("card_vs_manifest: a missing and a wrong deposit flag are both 'deposit_flag'", card_vs_manifest(dict(crow, flags=["--account-leverage", "40"]), man) == ["deposit_flag"]
          and card_vs_manifest(dict(crow, flags=["--reference-deposit", "10000", "--account-leverage", "40"]), man) == ["deposit_flag"])
    check("card_vs_manifest: leverage is judged by the arm's group", card_vs_manifest(dict(crow, key="control", flags=["--reference-deposit", "90000", "--account-leverage", "500"]), man) == []
          and card_vs_manifest(dict(crow, key="control"), man) == ["leverage_flag"]
          and card_vs_manifest(dict(crow, key="realmoney_cbm2"), man) == [])
    check("card_vs_manifest: a manifest without leverage asks nothing of the flag, a float deposit is compared as an integer", card_vs_manifest(dict(crow, flags=["--reference-deposit", "90000"]), {k: v for k, v in man.items() if k != "leverage"}) == []
          and card_vs_manifest(crow, dict(man, deposit=90000.0)) == [])
    mc = os.path.join(td, "mcat")
    os.makedirs(os.path.join(mc, "T215_ROBO_AUDCAD__pabc123"))
    os.makedirs(os.path.join(mc, "T215_CENT_EURCAD__pdef456"))
    os.makedirs(os.path.join(mc, "T215_PASSPORT_AUDCAD"))
    os.makedirs(os.path.join(mc, "T215_ROBO_NOMAN__p1"))
    with io.open(os.path.join(mc, "T215_ROBO_AUDCAD__pabc123", "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f)
    with io.open(os.path.join(mc, "T215_CENT_EURCAD__pdef456", "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write("{broken")
    with io.open(os.path.join(mc, "T215_PASSPORT_AUDCAD", "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f)
    mans = read_manifests(mc)
    check("manifests: only the four T215 families with a run id, a damaged file reads None", sorted(mans) == ["T215_CENT_EURCAD__pdef456", "T215_ROBO_AUDCAD__pabc123"] and mans["T215_CENT_EURCAD__pdef456"] is None)
    rws = [dict(row("T215_ROBO_AUDCAD__pabc123", "control", w=("2022-06-01", "2026-07-15"), flags=["--reference-deposit", "90000", "--account-leverage", "500"])),
           dict(row("T215_ROBO_AUDCAD__pabc123", "realmoney", w=("2022-06-01", "2026-07-14"), flags=["--reference-deposit", "90000", "--account-leverage", "40"])),
           {"cat": "T215_ROBO_AUDCAD__pabc123", "file": "z.json", "bad": True}, row("OTHER_CAT", "control")]
    cs = manifests_census({"T215_ROBO_AUDCAD__pabc123": dict(man, fingerprints={"control": "a"}), "T215_CENT_EURCAD__pdef456": None, "T215_ROBO_B__p2": dict(man, pad_pips=0)}, rws)
    check("census: cards of known manifests only, the bad record and a foreign catalog are not compared", cs["cards"] == 2 and cs["card_problems"] == {"window_end": 1} and cs["card_problem_cards"] == [("T215_ROBO_AUDCAD__pabc123", "realmoney", ["window_end"])])
    check("census: an unreadable manifest is named, a pad problem is keyed by catalog, recorded fingerprints are counted", cs["unreadable"] == ["T215_CENT_EURCAD__pdef456"] and list(cs["pad_problems"]) == ["T215_ROBO_B__p2"] and cs["fingerprints_recorded"] == 1 and cs["manifests"] == 3)
    # ---------------------------------------------------------------- P6
    rep_text = "МАРАФОН ХОЛОДНЫХ СТАРТОВ (T-260 п.3): AUDCAD, окно 12 мес, шаг старта 1 день\nпосчитано стартов: 1141\n\nмера\n"
    check("t260 report: header months, symbol and start count are read", parse_t260_report(rep_text) == {"sym": "AUDCAD", "months": 12, "starts": 1141})
    check("t260 report: a header that does not read gives None", parse_t260_report("nothing\nhere") is None and parse_t260_report("") is None)
    sizes = {"T260_DAILY_AAAAAA": 1141, "T260_ALFA_AAAAAA": 163, "T260_ALFA_AAAAAA_M24": 111, "T260_DAILY_BBBBBB": 100}
    rp = lambda n, m=12, s="AAAAAA": {"sym": s, "months": m, "starts": n}
    check("t260 classify: fewer starts than the robo catalog holds is consistent, with the gap in percent", classify_t260_report(rp(1135), sizes)["status"] == "consistent" and classify_t260_report(rp(1135), sizes)["gap_pct"] == 0.53)
    check("t260 classify: the exact count is consistent with a zero gap", classify_t260_report(rp(1141), sizes)["gap_pct"] == 0.0 and classify_t260_report(rp(1141), sizes)["status"] == "consistent")
    check("t260 classify: one start more than the catalog holds is a mislabel", classify_t260_report(rp(1142), sizes)["status"] == "more_starts_than_cards")
    check("t260 classify: a header that does not say 12 months in the robo file name is a mislabel", classify_t260_report(rp(1135, 24), sizes)["status"] == "header_months_not_12")
    check("t260 classify: the size of another catalog of the symbol is a mislabel", classify_t260_report(rp(163), sizes)["status"] == "count_of_another_catalog" and classify_t260_report(rp(111), sizes)["status"] == "count_of_another_catalog")
    check("t260 classify: another symbol's catalog size is not a mislabel", classify_t260_report(rp(100), sizes)["status"] == "consistent")
    check("t260 classify: a symbol without a robo catalog has no home", classify_t260_report(rp(10, 12, "CCCCCC"), sizes)["status"] == "no_home_catalog")
    check("t260 sizes: only T260 catalogs count and bad records are skipped", t260_catalog_sizes([{"cat": "T260_DAILY_A", "file": "x"}, {"cat": "T260_DAILY_A", "file": "y"}, {"cat": "OTHER", "file": "z"}, {"cat": "T260_DAILY_A", "bad": True}]) == {"T260_DAILY_A": 2})
    # ---------------------------------------------------------------- P7 / P8
    pub = "x\n1. НОГИ ПООТДЕЛЬНОСТИ (весь период)\n----\n   нога         доход\n   AUDCAD        7262      1232   5.894\n   EURUSD        4684      1502   3.118\n\n2. ДРУГОЕ\n   GBPUSD        7295      2939\n"
    check("t399 legs: the symbols of section 1 up to the blank line", published_leg_symbols(pub) == ["AUDCAD", "EURUSD"])
    check("t399 legs: a text without the section gives no legs", published_leg_symbols("nothing") == [])
    me = lambda k: int(k[:4]) * 100 + int(k[5:7])
    check("window: the old end is the epoch of the last month plus one", hi_all_old(["2022-06", "2022-07"], me) == 202207 + 1)
    check("window: the fixed end is the epoch of the month after the last", hi_all_fixed(["2022-06", "2022-12"], me, lambda k: "2023-01") == 202301)
    check("diff_lines: a changed line and an extra tail are both reported", diff_lines(["a", "b", "c"], ["a", "x"]) == [(1, "b", "x"), (2, "c", "")] and diff_lines(["a"], ["a", "t"]) == [(1, "", "t")])
    check("diff_lines: identical renders have no difference", diff_lines(["a", "b"], ["a", "b"]) == [])
    check("lines_found: counts the lines of the first list that the reference holds", lines_found(["a", "b", "a", "z"], ["a", "b"]) == 3)
    check("floor_shift: a ten percent rise reads 0.1 relative and 10 absolute", abs(floor_shift(100.0, 110.0)["rel"] - 0.1) < 1e-12 and floor_shift(100.0, 110.0)["abs"] == 10.0 and floor_shift(100.0, 110.0)["state"] == "ok")
    check("floor_shift: states", floor_shift(0, 5)["state"] == "zero_old" and floor_shift(None, 5)["state"] == "no_hours" and floor_shift(5, None)["state"] == "no_hours" and floor_shift(7.0, 7.0)["abs"] == 0.0)
    sel_one = "   Клеток всего 6 (размеров 3 x стороны раскола 2). Отбор оказался\n   значимым в 2 из них: 3:B -> A, 12:B -> A.\n   ЧИТАТЬ ТАК: значимость есть ТОЛЬКО с одной стороны раскола\n"
    sel_none = "   Клеток всего 6 (размеров 3 x стороны раскола 2). Отбор оказался\n   значимым в 0 из них: нет.\n   ЧИТАТЬ ТАК: правило отбора состава по доход/пол не бьёт\n"
    sel_both = "   Клеток всего 6 (x). Отбор оказался\n   значимым в 4 из них: 3:A -> B, 6:A -> B, 3:B -> A, 6:B -> A.\n   ЧИТАТЬ ТАК: значимость держится на обеих сторонах раскола -\n"
    check("selection: the cells, the significant ones and the one-side branch are read", published_selection(sel_one) == {"n_cells": 6, "sig": ["3:B -> A", "12:B -> A"], "branch": "one_side"})
    check("selection: 'нет' reads as no significant cell and the none branch", published_selection(sel_none) == {"n_cells": 6, "sig": [], "branch": "none"})
    check("selection: the both-sides branch is read", published_selection(sel_both)["branch"] == "both" and len(published_selection(sel_both)["sig"]) == 4)
    check("selection: a text without the block gives None", published_selection("nothing") is None)
    check("selection rules: none for no cell, both for two sides, one_side for one side under half", selection_rule_old([], 6) == "none" and selection_rule_fixed([]) == "none"
          and selection_rule_old(["3:A -> B", "3:B -> A"], 6) == "both" and selection_rule_fixed(["3:A -> B", "3:B -> A"]) == "both"
          and selection_rule_old(["3:B -> A", "12:B -> A"], 6) == "one_side" and selection_rule_fixed(["3:B -> A", "12:B -> A"]) == "one_side")
    three = ["3:B -> A", "6:B -> A", "12:B -> A"]
    check("selection rules: exactly half of the cells on ONE side is where the old rule says 'both' (the defect) and the fixed rule 'one_side'", selection_rule_old(three, 6) == "both" and selection_rule_fixed(three) == "one_side")
    fake_t = types.SimpleNamespace(income_in=lambda l, lo=None, hi=None: 111.0, nav_monthly=lambda cycles, cur, months: {"2022-06": 1.0, "2022-07": 2.0, "2022-08": 4.0}, month_epoch=me)
    orig_i, nav_i = nav_income_factory(fake_t, [], [])
    leg = {"symbol": "AAA", "cycles": [], "cur": {}}
    check("nav income: the whole window keeps the original reading", nav_i(leg) == 111.0 and nav_i(leg, None, None) == 111.0 and orig_i(leg) == 111.0)
    check("nav income: a half sums the NAV months with lo inclusive and hi exclusive", nav_i(leg, 202207, 202208) == 2.0 and nav_i(leg, None, 202207) == 1.0 and nav_i(leg, 202207, None) == 6.0 and nav_i(leg, 202206, 202209) == 7.0)
    ptxt = ("   СЛУЧАЙНЫХ СОСТАВОВ, БЬЮЩИХ ПРАВИЛО: 27 из 200, p = 0.139 -> отбор состава НЕ ЗНАЧИМ\n   СЛУЧАЙНЫХ СОСТАВОВ, БЬЮЩИХ ПРАВИЛО: 5 из 200, p = 0.025 -> значим\n"
            "   предохранитель 0.6: чисто, ни одна нога не несёт больше 0.6 совместного пола\n   предохранитель 0.6: чисто, ни одна\n")
    check("rule p values: every cell line gives (beating, of, p) in the order printed", rule_p_values(ptxt) == [(27, 200, 0.139), (5, 200, 0.025)] and rule_p_values("nothing") == [])
    fs0 = fuse_state(ptxt)
    check("fuse state: clean lines are counted in the order printed, none fired", fs0["clean"] == 2 and fs0["fired"] == [] and [x[0] for x in fs0["seq"]] == ["clean", "clean"] and fs0["seq"][0][1].startswith("предохранитель 0.6: чисто"))
    fired_txt = ptxt + "   ПРЕДОХРАНИТЕЛЬ СРАБОТАЛ: USDJPY несёт одиночный пол 10205 = 0.63 депозита\n"
    check("fuse state: a fired line is kept with its text and sits last in the order", fuse_state(fired_txt)["clean"] == 2 and fuse_state(fired_txt)["fired"] == ["ПРЕДОХРАНИТЕЛЬ СРАБОТАЛ: USDJPY несёт одиночный пол 10205 = 0.63 депозита"]
          and [x[0] for x in fuse_state(fired_txt)["seq"]] == ["clean", "clean", "fired"])
    sq = lambda *st: [(x, "line " + x) for x in st]
    check("fuse moves: cell by cell, a flip to fired and a flip to clean are counted apart, the first flip to fired is named", fuse_moves(sq("clean", "fired", "clean"), sq("fired", "clean", "clean"))
          == {"compared": 3, "to_fired": 1, "to_clean": 1, "first_to_fired": "line fired"} and fuse_moves(sq("clean", "clean"), sq("clean", "clean")) == {"compared": 2, "to_fired": 0, "to_clean": 0, "first_to_fired": ""})
    check("fuse moves: two readings that print a different number of fuse lines cannot be compared", fuse_moves(sq("clean"), sq("clean", "fired")) is None and fuse_moves([], []) == {"compared": 0, "to_fired": 0, "to_clean": 0, "first_to_fired": ""})
    rows_h8 = [("AAA", 1000.0, 800.0, 500.0, 600.0), ("BBB", 1000.0, 950.0, 500.0, 520.0), ("CCC", 1000.0, 1000.0, 500.0, 560.0)]
    sp = {"n_cells": 6, "sig": ["3:B -> A", "12:B -> A"], "branch": "one_side"}
    sn = {"n_cells": 6, "sig": ["3:B -> A"], "branch": "one_side"}
    cor = h8_correction_ru(rows_h8, sp, sn, [(27, 200, 0.139)], [(36, 200, 0.184)], {"clean": 3, "fired": []}, {"clean": 2, "fired": ["ПРЕДОХРАНИТЕЛЬ СРАБОТАЛ: X"]}, 27, 276,
                           {"compared": 3, "to_fired": 1, "to_clean": 0, "first_to_fired": "ПРЕДОХРАНИТЕЛЬ СРАБОТАЛ: X"})
    check("h8 correction: the per-leg numbers come first and only legs over 10 percent are listed (AAA by half A, CCC by half B 10.2)", cor[0].startswith("ПО НОГАМ") and "2 ног из 3" in cor[0] and cor[1].startswith("  AAA: A 1000 -> 800 (-20.0%)")
          and cor[2].startswith("  CCC") and not any(x.startswith("  BBB") for x in cor))
    check("h8 correction: the cells, the p values, the fuse flip and the standing verdict word are all stated with their numbers",
          any("сдвигаются 27 строк из 276" in x and "1 из 6 вместо 2 из 6" in x and "0.139" in x and "0.184" in x for x in cor) and "СТРОКИ ПРЕДОХРАНИТЕЛЯ 0.6 (ни одна нога не несёт больше 0.6 совместного пола), 3 клеток по порядку печати: в 'сработал' переходят 1, в 'чисто' 0; сработавших было 0, стало 1 (первая из перешедших в 'сработал': ПРЕДОХРАНИТЕЛЬ СРАБОТАЛ: X)." in cor
          and any(x.startswith("ВЕРДИКТ СЛОВАМИ СТОИТ: отбор состава НЕ УСТАНОВЛЕН") for x in cor) and cor[-1].startswith("ГРАНИЦА КОРПУСА"))
    sn2 = {"n_cells": 6, "sig": ["3:B -> A", "12:B -> A", "6:A -> B"], "branch": "both"}
    check("h8 correction: a changed branch is said to change", any(x.startswith("ВЕРДИКТ СЛОВАМИ МЕНЯЕТСЯ") for x in h8_correction_ru(rows_h8, sp, sn2, [], [], {"clean": 0, "fired": []}, {"clean": 0, "fired": []}, 1, 2)))
    # ---------------------------------------------------------------- P9
    nm = ["T215_ROBO_AUDCAD__p90ca23f6", "T215_ROBOFAST_AUDCAD__p90ca23f6", "T215_REALMONEY_EURGBP__p36b31ac7", "T215_REALMONEY_EURGBP__p91c989d4", "T215_CENT_AUDCAD__pbac",
          "T215_PASSPORT_AUDCAD", "T215_ROBO_AUDCAD", "T215_ROBO_USDJPY__p1"]
    grp = plank_groups(nm, lambda n: not n.endswith("__p1"))
    check("plank: ROBO and ROBOFAST are told apart, passport and run-id-less names are ignored, the arm-card filter applies",
          grp["robo"] == {"AUDCAD": ["T215_ROBO_AUDCAD__p90ca23f6"]} and grp["robofast"] == {"AUDCAD": ["T215_ROBOFAST_AUDCAD__p90ca23f6"]} and grp["cent"] == {"AUDCAD": ["T215_CENT_AUDCAD__pbac"]})
    check("plank: two catalogs of one symbol come out in sorted order", grp["realmoney"] == {"EURGBP": ["T215_REALMONEY_EURGBP__p36b31ac7", "T215_REALMONEY_EURGBP__p91c989d4"]})
    check("plank: the old pick is the last in sorted order", plank_old_pick(["b", "a", "c"]) == "c")
    f1 = plank_findings(grp, lambda s: "91c989d4" if s == "EURGBP" else "")
    check("plank findings: the champion's catalog equal to the last one agrees", len(f1["multi"]) == 1 and f1["disagree"] == [] and f1["no_champion"] == [] and f1["symbols_total"] == 4)
    f2 = plank_findings(grp, lambda s: "36b31ac7" if s == "EURGBP" else "")
    check("plank findings: the champion's catalog that is NOT the last one is a disagreement", len(f2["disagree"]) == 1 and f2["disagree"][0][3].endswith("p91c989d4") and f2["disagree"][0][4].endswith("p36b31ac7"))
    f3 = plank_findings(grp, lambda s: "")
    check("plank findings: no champion among the catalogs is named apart, a single-catalog symbol is never 'multi'", len(f3["no_champion"]) == 1 and len(f3["multi"]) == 1 and f3["disagree"] == [])
    # ---------------------------------------------------------------- P10
    base_t = _t409_sample()
    r0 = parse_t409_report(base_t)
    check("t409 parse: the null p-values, the R >= 1 count, the absolute rhos and the depth rows are read", r0["p_wins"] == 0.0118 and r0["p_mean"] == 0.0 and r0["ge1"] == 0 and r0["cells"] == 255
          and r0["abs_rhos"] == [0.799, 0.884] and r0["depths"] == [(2, -0.054, 0.645), (10, 0.73, 0.896)])
    check("t409 parse: the four sentences are found even when a line break splits them", all(r0["present"][c] for c in ("C1", "C2", "C3", "C4")))
    cl0 = {c[0]: c for c in t409_claims(r0)}
    check("t409 claims: C1, C2 and C4 hold exactly, C3 fails exactly at +0.799 and holds within 0.01", cl0["C1"][2] and cl0["C2"][2] and cl0["C4"][2] and not cl0["C3"][2] and cl0["C3"][3])
    pm = lambda v: {c[0]: c for c in t409_claims(parse_t409_report(base_t.replace("СРЕДНИЙ |rho(R)| 0.0000", "СРЕДНИЙ |rho(R)| %s" % v)))}
    check("t409 claims: the null at 0.05 holds exactly, at 0.06 only within the tolerance, at 0.07 not at all", pm("0.0500")["C1"][2] and not pm("0.0600")["C1"][2] and pm("0.0600")["C1"][3] and not pm("0.0700")["C1"][3])
    ge = {c[0]: c for c in t409_claims(parse_t409_report(base_t.replace("единицы: 0 из 255", "единицы: 1 из 255")))}
    check("t409 claims: a single cell with R >= 1 breaks the 'nowhere near one' sentence", not ge["C2"][2] and not ge["C2"][3])
    lo7 = {c[0]: c for c in t409_claims(parse_t409_report(base_t.replace("+0.799", "+0.700")))}
    check("t409 claims: an absolute rho of 0.700 fails even within the tolerance", not lo7["C3"][2] and not lo7["C3"][3])
    tie = {c[0]: c for c in t409_claims(parse_t409_report(base_t.replace("-0.054      +0.645", "+0.645      +0.645")))}
    check("t409 claims: equal partials do not make the reach carry the link (strict)", not tie["C4"][2])
    nos = parse_t409_report(base_t.replace("и нуль это", "и нуль"))
    check("t409 parse: a sentence that is not printed is reported as not printed", nos["present"]["C1"] is False and t409_claims(nos)[0][1] is False)
    check("t409 parse: a text with no numbers gives empty claims, not a crash", all(not c[2] for c in t409_claims(parse_t409_report("nothing"))))
    # ---------------------------------------------------------------- the tier-1 reach and the t379 plan table (kept for the optional t379 replication)
    cfg_b = {"grid_step_base_pips_buy": 10, "grid_level_base_buy": 3, "grid_add_pips_base_buy": 2, "max_open_orders_base_buy": 5}
    check("tier1 reach: the base step up to grid_level, then growing by grid_add_pips per knee, summed over knees 2..max (10+12+14+16)", tier1_reach(cfg_b, "buy") == 52.0)
    check("tier1 reach: without grid_level every knee is the base step, a missing side is zero", tier1_reach(dict(cfg_b, grid_level_base_buy=0), "buy") == 40.0 and tier1_reach(cfg_b, "sell") == 0.0)
    check("tier1 reach: a step that would go negative counts as zero", tier1_reach({"grid_step_base_pips_buy": 1, "grid_level_base_buy": 2, "grid_add_pips_base_buy": -5, "max_open_orders_base_buy": 3}, "buy") == 0.0)
    rf = lambda cfg, side: cfg[side]
    check("deviation: the larger relative change of the two sides, a zero base side is skipped", abs(deviation_with(rf, {"buy": 100, "sell": 0}, {"buy": 110, "sell": 999}) - 0.1) < 1e-12
          and abs(deviation_with(rf, {"buy": 100, "sell": 100}, {"buy": 90, "sell": 130}) - 0.3) < 1e-12 and deviation_with(rf, {"buy": 100, "sell": 100}, {"buy": 100, "sell": 100}) == 0.0)
    check("gate flips: same decision is empty, engine stricter drops, engine looser keeps, exactly 10 percent passes on both", gate_flips(0.05, 0.05) == "" and gate_flips(0.05, 0.2) == "dropped_by_engine"
          and gate_flips(0.2, 0.05) == "kept_by_engine" and gate_flips(0.10, 0.10) == "" and gate_flips(0.1000001, 0.10) == "kept_by_engine" and gate_flips(0.2, 0.3) == "")
    t379_txt = ("########## AUDCAD\n[t379] AUDCAD: рук 2 -> x\n   рука       дальн.buy дальн.sell   колен   откл.\n   control          911      1014      15    0.0%       0.0\n"
                "   tr_k2            918      1018      30    0.8%       0.0\nЦЕЛЬ\n   control          999      999      15    9.9%       0.0\n########## EURCAD\n   control          606      201      15    0.0%\n")
    pr = parse_t379_report(t379_txt)
    check("t379 table: the plan table of each leg is read once, a later repeat of an arm name is ignored", sorted(pr) == ["AUDCAD", "EURCAD"] and pr["AUDCAD"]["control"] == {"buy": 911.0, "sell": 1014.0, "knees": 15, "dev_pct": 0.0}
          and pr["AUDCAD"]["tr_k2"]["dev_pct"] == 0.8 and pr["EURCAD"]["control"]["buy"] == 606.0)
    check("t379 table: an arm row before any leg heading is ignored", parse_t379_report("   control          911      1014      15    0.0%\n") == {})
    # ---------------------------------------------------------------- helpers and the report
    check("median: odd, even, with None and empty", median([3, 1, 2]) == 2 and median([4, 1, 2, 3]) == 2.5 and median([None, 5]) == 5 and median([]) is None and median([None]) is None)
    lines_txt = "[1] a :: b  x\n   p FINDINGS.md:70           T-616.4            2026-10-24 mechanism  post  headline\n   h 2026-10.md:604   T-539.1  2026-10-03 correction post  h2\n\n[2] c :: d  y\n   n 2026-09.md:6554          T-379.3            2026-09-21 fails            h3\n   S 2026-10.md:392           T-520.2            2026-10-02 infra            h4\n"
    check("exposed_ids: the units under one census row with their tiers", exposed_ids(lines_txt, 1) == [("p", "T-616.4"), ("h", "T-539.1")] and exposed_ids(lines_txt, 2) == [("n", "T-379.3"), ("S", "T-520.2")] and exposed_ids(lines_txt, 3) == [])
    check("score_predictions: counts the hits", score_predictions([("a", True, "1"), ("b", False, "2"), ("c", True, "3")]) == "2 of 3 clauses hit")
    cj = os.path.join(td, "card.json")
    with io.open(cj, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"payload": {"engine_seconds": 332, "peak_memory_mb": 11185, "tick_count": 5}}, f)
    check("card_cost: engine seconds, peak memory and ticks are read from the payload", card_cost(cj) == {"engine_s": 332, "peak_mb": 11185, "ticks": 5})
    check("pairs: every pair has its texts, a census row, a runner and a stamp", sorted(PAIRS) == sorted(PAIR_IDS) and sorted(RUNNERS) == sorted(PAIR_IDS) and sorted(CENSUS_ROW) == sorted(PAIR_IDS)
          and all(all(PAIRS[p].get(k) for k in ("title", "ledger", "defect", "fix", "cited", "measure", "stamp", "predict", "known")) for p in PAIR_IDS))
    check("pairs: the prediction stamps are the three recorded times", {PAIRS[p]["stamp"] for p in PAIR_IDS} == {PRED_STAMP_FIRST, PRED_STAMP, PRED_STAMP_P10} and PRED_STAMP_FIRST < PRED_STAMP < PRED_STAMP_P10)
    res_ok = {p: _fake_result(p) for p in PAIR_IDS}
    meta = {"now": "27.10.2026 04:00", "command": "python -X utf8 scripts/t506_exposure_recount.py --run", "tick_dirs": "D:/x", "index_source": "built", "supersedes": {}}
    full = build_report(res_ok, meta)
    ln = full.split("\n")
    check("report: the first line is the title and the second begins with the provenance word", ln[0].startswith("T-506, SECOND HALF") and ln[1].startswith("ПРОИСХОЖДЕНИЕ: written 27.10.2026 04:00"))
    check("report: every pair has its section, the table, the totals and the plans", all(("\n%s. " % p) in full for p in PAIR_IDS) and "TABLE: pair -> NOT AFFECTED / AFFECTED / NOT MEASURABLE" in full
          and "totals: NOT AFFECTED 10, AFFECTED 0, NOT MEASURABLE 0" in full and "PLAN R9 for P1" in full)
    check("report: the header says which numbers are quotations and which are measured", "are quotations of docs/cloud/verdicts_0930.md" in full and "Every number below is produced by scripts/t506_exposure_recount.py" in full)
    check("report: with no AFFECTED part the corrections section says none", "none: no measured part came out AFFECTED" in full and "NOT YET RUN" not in full)
    check("report: the skipped-as-measured section names the t379 pair and T-520.2", "T-520.2" in full and "t379_resolution_sweep" in full)
    part_res = {"P1": _fake_result("P1"), "P3": _fake_result("P3", "AFFECTED", facts=["gap numbers first"])}
    meta2 = dict(meta, supersedes={"P3": ["T-617.1", "T-588.1"]})
    prt = build_report(part_res, meta2)
    check("report: a partial report names what has not run", "NOT YET RUN IN THIS FILE: P2, P4, P5, P6, P7, P8, P9, P10" in prt)
    check("report: an AFFECTED part gets a correction block with the superseded ids and its first facts", "verdict=correction; supersedes=T-617.1,T-588.1" in prt and "gap numbers first" in prt and "**ПОПРАВКА T-506 (P3)" in prt)
    check("report: the totals count AFFECTED", "totals: NOT AFFECTED 1, AFFECTED 1, NOT MEASURABLE 0" in prt)
    cres = {"P8": _fake_result("P8", "AFFECTED", sub="P8b")}
    cres["P8"]["extra"] = {"correction": {"P8b": {"lines": ["PER LEG LINE", "SECOND LINE"], "supersedes": ["T-399.1"], "id": "T-506.3", "sym": "17 legs", "win": "2022-06-01..2026-07-15",
                                                  "q": "half/halves", "metric": "m", "headline": "HEADLINE TEXT"}}}
    crt = build_report(cres, dict(meta, supersedes={"P8": ["ignored"]}))
    check("report: a part with its own correction text prints the headline, the machine header with its id and supersedes, and the lines",
          "* **ПОПРАВКА К T-399.1 (H8): HEADLINE TEXT**" in crt and "id=T-506.3; q=half/halves;" in crt and "verdict=correction; supersedes=T-399.1; task=T-506; date=2026-10-27" in crt
          and "PER LEG LINE" in crt and "SECOND LINE" in crt and "ignored" not in crt)
    para = " ".join(operator_paragraph(res_ok))
    check("operator paragraph: plain Russian without the word for a basket, with the guess marked", "корзин" not in para.lower() and "ДОГАДКА" in para and "частей замера вышло 10" in para.replace("Частей", "частей"))
    check("operator paragraph: counts come from the results", "не затронуто 10" in para and "затронуто 0" in para)
    bad_glyph = re.compile("[0-9][" + chr(0x2212) + chr(0xD7) + chr(0x2248) + chr(0x2264) + chr(0x2265) + chr(0xB1) + "]|[" + chr(0x2212) + chr(0xD7) + chr(0x2248) + chr(0x2264) + chr(0x2265) + chr(0xB1) + "][0-9]")
    check("ASCII math: the built report has no typographic math glyph next to a digit", not bad_glyph.search(full) and not bad_glyph.search(prt))
    with io.open(os.path.abspath(__file__), encoding="utf-8") as f:
        src = f.read()
    check("ASCII math: neither has this source file", not bad_glyph.search(src))
    # run_all writes after every pair: the second runner raises, the file keeps the first
    saved = dict(RUNNERS)
    outp = os.path.join(td, "partial.txt")
    try:
        RUNNERS["P1"] = lambda ctx: _fake_result("P1")

        def boom(ctx):
            raise RuntimeError("second pair fails")
        RUNNERS["P2"] = boom
        raised = False
        try:
            run_all({"reports": os.path.join(td, "noreports")}, ["P1", "P2"], outp, dict(meta), log=lambda s: None)
        except RuntimeError:
            raised = True
        got = io.open(outp, encoding="utf-8").read() if os.path.exists(outp) else ""
        check("run_all: a failing second pair leaves the report of the first on disk", raised and "\nP1. " in got and "\nP2. " not in got and "NOT YET RUN IN THIS FILE" in got)
        res = run_all({"reports": os.path.join(td, "noreports")}, ["P1"], "", dict(meta), log=lambda s: None)
        check("run_all: without a path nothing is written and the results come back", list(res) == ["P1"])
    finally:
        RUNNERS.clear()
        RUNNERS.update(saved)
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc_unknown = main(["--run", "--pairs", "PX"])
        rc_help = main([])
    check("main: an unknown pair is refused with code 2", rc_unknown == 2 and "unknown pair PX" in buf.getvalue())
    check("main: without --run it only prints help and returns 0", rc_help == 0 and "--self-test" in buf.getvalue())
    # ---------------------------------------------------------------- boundaries and defaults that the first pass of strict mutants found unguarded
    no_mtime = {"cat": "NM", "file": "a.json", "key": "a", "symbol": "S", "window": ["2022-06-01", "2026-07-15"], "flags": ["--a", "1"], "size": 1}
    check("footprint: a card with no write time counts as written before a fix epoch of 1 (default 0)", study_footprint([no_mtime], fix_epoch=1)["named_pre_fix"] == 1 and study_footprint([no_mtime], fix_epoch=0)["named_post_fix"] == 1)
    check("footprint: a card with no write time is a gap of exactly one cluster width from a card at that width plus one", study_footprint([no_mtime, row("NM", "b", mtime=CLUSTER_GAP_S + 1)], 10 ** 9)["multi_cluster_catalogs"] == ["NM"])
    check("footprint: two cards one gap apart but late in time are one cluster (the difference matters, not the sum)", study_footprint([row("LATE", "a", mtime=CLUSTER_GAP_S), row("LATE", "b", mtime=2 * CLUSTER_GAP_S)], 10 ** 9)["multi_cluster_catalogs"] == [])
    day8of9 = [{"key": "d2024010%d" % i} for i in range(1, 9)] + [{"key": "control"}]
    check("is_day_catalog: eight of nine (89 percent) is not a day catalog", not is_day_catalog(day8of9))
    # microseconds in a sidecar are cut at the second
    put_window("MMM_2022-01-01_2022-12-31_0123456789abcdef.parquet", {"gaps": [{"start": "2023-12-25T09:52:52.832000", "end": "2023-12-26T00:00:04.809000"}], "verified": False})
    mm = [w for w in load_cache_windows(cd) if w["sym"] == "MMM"][0]
    check("cache: a gap with microseconds is parsed to the second", mm["sidecar"] and mm["gaps"] == [(dt.datetime(2023, 12, 25, 9, 52, 52), dt.datetime(2023, 12, 26, 0, 0, 4), "")])
    nar2 = mk("A", "2022-06-01", "2022-07-01")
    wide2 = lambda g, ver=True: mk("A", "2022-01-01", "2022-12-31", [g], ver=ver)
    check("unlisted: a gap that starts exactly where the narrow window ends does not overlap it", unlisted_gaps(nar2, wide2((D("2022-07-01T00:00:00"), D("2022-07-02T00:00:00"), ""))) == [])
    check("unlisted: a narrow gap that ends exactly where the wide gap starts does not list it",
          len(unlisted_gaps(mk("A", "2022-06-01", "2022-07-01", [(D("2022-06-08T00:00:00"), D("2022-06-10T00:00:00"), "")]), wide2((D("2022-06-10T00:00:00"), D("2022-06-12T00:00:00"), "")))) == 1)
    check("unlisted: a gap that starts at the first second of the narrow window is still inside", unlisted_gaps(nar2, wide2((D("2022-06-01T00:00:00"), D("2022-06-02T00:00:00"), "")))[0][2] == "inside")
    check("unlisted: a gap that ends at the last second of the narrow window is still inside", unlisted_gaps(nar2, wide2((D("2022-06-30T00:00:00"), D("2022-07-01T00:00:00"), "")))[0][2] == "inside")
    check("nested: windows with the same end and a longer start are nested", len(nested_pairs([mk("A", "2022-01-01", "2022-07-01"), mk("A", "2022-06-01", "2022-07-01")])) == 1)
    c0 = cache_census([nar2, mk("A", "2022-01-01", "2022-12-31")])
    check("census: a nested pair with no gap anywhere lists nothing", c0["pairs"] == 1 and c0["unlisted_pairs"] == [] and c0["unlisted_gaps"] == 0 and c0["danger_pairs"] == [] and c0["pairs_wide_trustworthy"] == 1)
    check("expected_pad: a missing slippage is 0.3, the rounding is to two decimals", expected_pad({"profile": "robo"}) == 0.3 and expected_pad({"profile": "alfa", "alfa_pips": 1.8349, "tape_pips": 0.6, "slippage_pips": 0.3}) == 1.53)
    mans2 = {"C1": dict(man, fingerprints={"a": "b"}), "C2": dict(man, fingerprints={"c": "d"}), "C3": dict(man), "C4": {k: v for k, v in man.items() if k not in ("profile", "alfa_pips")}, "C5": None}
    cs2 = manifests_census(mans2, [])
    check("census: manifests are counted per profile (a missing profile reads 'none'), fingerprints counted where recorded", dict(cs2["by_profile"]) == {"cent": 3, "none": 1} and cs2["fingerprints_recorded"] == 2 and cs2["manifests"] == 5 and cs2["cards"] == 0)
    os.makedirs(os.path.join(mc, "T215_ROBO_AUDCAD"))
    with io.open(os.path.join(mc, "T215_ROBO_AUDCAD", "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f)
    check("manifests: a catalog name without a run id is not a T215 catalog", "T215_ROBO_AUDCAD" not in read_manifests(mc))
    check("t260 report: the start count may sit on the third line, not on the fourth", parse_t260_report(rep_text.replace("\nпосчитано", "\n\nпосчитано")) == {"sym": "AUDCAD", "months": 12, "starts": 1141}
          and parse_t260_report(rep_text.replace("\nпосчитано", "\n\n\nпосчитано")) is None)
    check("t260 report: a header without a start count, and a start count without a header, are both unreadable", parse_t260_report(rep_text.split("\n")[0]) is None and parse_t260_report("посчитано стартов: 5") is None)
    pub_mid = "1. НОГИ ПООТДЕЛЬНОСТИ\n   AAAAAA     7262      1232   5.894\nпримечание в таблице\n   BBBBBB     4684      1502   3.118\n\nконец\n   CCCCCC     1 2\n"
    check("t399 legs: a note line inside the table does not end it, the blank line does", published_leg_symbols(pub_mid) == ["AAAAAA", "BBBBBB"])
    both_markers = "   Клеток всего 6 (x). Отбор оказался\n   значимым в 0 из них: нет.\n   ЧИТАТЬ ТАК: правило отбора состава по доход/пол не бьёт\n   значимость есть ТОЛЬКО с одной стороны раскола\n"
    check("selection: when two branch markers follow, the first in the fixed order wins", published_selection(both_markers)["branch"] == "none")
    aft = lambda k: "%04d-%02d" % (int(k[:4]) + int(k[5:7]) // 12, int(k[5:7]) % 12 + 1)
    check("window: the fixed end is the month after the LAST month, also across a year", hi_all_fixed(["2022-06", "2022-07", "2022-08"], me, aft) == me("2022-09") and hi_all_fixed(["2022-06", "2022-12"], me, aft) == me("2023-01"))
    check("floor_shift: a floor that rises from zero keeps its absolute change", floor_shift(0, 5) == {"state": "zero_old", "abs": 5})
    check("exposed_ids: a row before the first census heading belongs to no row", exposed_ids("   p FINDINGS.md:1  T-1.1  2026-10-24 x\n[1] a :: b  x\n   p FINDINGS.md:2  T-2.1  2026-10-24 y\n", 1) == [("p", "T-2.1")])
    rep0 = {"p_mean": 0.0, "ge1": 0, "cells": 5, "abs_rhos": [0.8], "depths": [(2, 0.0, 0.5)], "present": {}}
    c0t = {c[0]: c for c in t409_claims(rep0)}
    check("t409 claims: a sentence missing from the 'present' map reads as not printed", all(c[1] is False for c in c0t.values()))
    check("t409 claims: an absolute rho of exactly 0.8 holds exactly", c0t["C3"][2] is True)
    cl_s = {c[0]: c[4] for c in t409_claims(parse_t409_report(base_t))}
    check("t409 claims: the number texts name the values read", cl_s == {"C1": "p_mean 0.0", "C2": "R >= 1 in 0 of 255 cells", "C3": "lowest absolute-threshold rho +0.799", "C4": "2 depths, reach partial above target partial at 2"})
    tie_t = {c[0]: c[4] for c in t409_claims(parse_t409_report(base_t.replace("-0.054      +0.645", "+0.645      +0.645")))}
    check("t409 claims: a tie at one depth is not counted as the reach carrying the link", tie_t["C4"] == "2 depths, reach partial above target partial at 1")
    check("tier1 reach: a ladder whose base step is missing is zero long, whatever the knee count", tier1_reach({"max_open_orders_base_buy": 3}, "buy") == 0.0 and tier1_reach({"grid_step_base_pips_buy": 5}, "buy") == 0.0)
    check("deviation: a base reach of exactly 1 is a base (the skip is for zero)", deviation_with(rf, {"buy": 1, "sell": 0}, {"buy": 2, "sell": 0}) == 1.0)
    cnt = collections.Counter()
    cnt["c"] += 3
    cnt["b"] += 3
    cnt["a"] += 1
    check("counter text: largest first, ties by name, an empty counter says none", _counter_text(cnt) == "b 3, c 3, a 1" and _counter_text(collections.Counter()) == "none")
    check("prediction bands: the numbers in the code are the numbers in the prediction texts", "0 to 3" in PAIRS["P1"]["predict"] and "between 40 and 120" in PAIRS["P1"]["predict"] and "at least 100 tick files" in PAIRS["P2"]["predict"]
          and "between 49 and 90" in PAIRS["P3"]["predict"] and "between 25 and 60" in PAIRS["P3"]["predict"] and "within 0..2 percent" in PAIRS["P6"]["predict"] and "all 8 say 12 months" in PAIRS["P6"]["predict"]
          and "fewer than a quarter" in PAIRS["P7"]["predict"] and "between 3 and 25" in PAIRS["P7"]["predict"] and "between 1 and 3" in PAIRS["P9"]["predict"] and "3 of 4 exactly" in PAIRS["P10"]["predict"]
          and (BAND_P1_LITERAL_MAX, BAND_P1_NAMED, P2_MIN_TICK_FILES, BAND_P3_WINDOWS, BAND_P3_PAIRS, P6_REPORTS, P6_WITHIN_PCT, BAND_P7_CHANGED_LINES, P7_LEG_SHARE, BAND_P9_MULTI, P10_EXACT)
          == (3, (40, 120), 100, (49, 90), (25, 60), 8, 2.0, (3, 25), 4, (1, 3), 3))
    check("clip_items: a separator at position 0 is not a cut point, one at position 1 is", clip_items("; abcdefghij", 6) == "; abcd; ..." and clip_items("a; bcdefghij", 5) == "a; ...")
    check("clip_items: a short list is kept, a long one is cut at a separator and marked, an item longer than the width is cut hard",
          clip_items("a=1; b=2", 20) == "a=1; b=2" and clip_items("aaaa=1; bbbb=2; cccc=3", 16) == "aaaa=1; bbbb=2; ..." and clip_items("aaaa=1; bbbb=2; cccc=3", 15) == "aaaa=1; ..." and clip_items("x" * 30, 10) == "xxxxxxxxxx; ..." and clip_items("a=1; b=2", 8) == "a=1; b=2")
    check("in_band: both ends are inside", in_band(5, 5, 6) and in_band(6, 5, 6) and not in_band(4.99, 5, 6) and not in_band(6.01, 5, 6))
    # the h8 helpers at their edges
    check("half_gap: exactly ten percent of the larger magnitude is not a gap, one more is; the magnitude is floored at 1", not half_gap(100.0, 110.0) and half_gap(100.0, 112.0) and half_gap(0.0, 0.15) and not half_gap(0.0, 0.1) and not half_gap(5.0, 5.0))
    check("half_gap: the larger of the two magnitudes sets the scale, either order", half_gap(-100.0, -112.0) == half_gap(-112.0, -100.0) and half_gap(100.0, 112.0) and not half_gap(100.0, 111.0))
    check("rel_pct: the change in percent of the old magnitude, a zero old value is divided by 1", rel_pct(200.0, 250.0) == 25.0 and rel_pct(-200.0, -150.0) == 25.0 and rel_pct(0.0, 3.0) == 300.0)
    rows_e = [("A", 100.0, 100.0, 100.0, 100.0), ("B", 100.0, 90.0, 100.0, 100.0), ("C", 100.0, 100.0, 100.0, 80.0), ("D", -5.0, 5.0, 10.0, 10.0), ("E", 0.0, 0.0, 10.0, 0.0)]
    check("h8 legs: a half over 10 percent in either half makes a leg big (B 10 percent exactly is not, C 20 percent is, D sign flip is, E drop to zero is)", [r[0] for r in h8_big_legs(rows_e)] == ["C", "D", "E"])
    check("h8 flips: a change of sign in either half, zero counts as not positive", [r[0] for r in h8_sign_flips(rows_e)] == ["D", "E"])
    check("h8 order: the largest relative change of the two halves first", [r[0] for r in h8_order(rows_e)] == ["D", "E", "C", "B", "A"])
    check("h8 leg line: both halves with the old reading, the new one and the change", h8_leg_line(("GBPCHF", 14545.0, 12586.0, 10074.0, 12157.0)) == "GBPCHF: A 14545 -> 12586 (-13.5%), B 10074 -> 12157 (+20.7%)")
    check("verdict word: a changed branch is said to change, a standing one is named by what it says", verdict_word_ru("one_side", "both") == "ВЕРДИКТ СЛОВАМИ МЕНЯЕТСЯ: отбор состава по ветке both против one_side."
          and verdict_word_ru("one_side", "one_side") == "ВЕРДИКТ СЛОВАМИ СТОИТ: отбор состава НЕ УСТАНОВЛЕН в обоих чтениях." and verdict_word_ru("none", "none").endswith("не бьёт случайный состав в обоих чтениях.")
          and verdict_word_ru("both", "both").endswith("РАБОТАЕТ в обоих чтениях.") and verdict_word_ru("x", "x").endswith("ветка x в обоих чтениях."))
    check("p7 helpers: the worst hour in the last month is judged at its first hour, one before it is outside, an empty curve is outside",
          worst_hour_in_last_month({850: -10.0, 900: -30.0}, 901) and not worst_hour_in_last_month({850: -10.0, 899: -30.0}, 901) and worst_hour_in_last_month({850: -10.0, 950: -30.0}, 901) and not worst_hour_in_last_month({}, 901))
    shifts_e = [("A", floor_shift(10.0, 10.0)), ("B", floor_shift(10.0, 12.0)), ("C", floor_shift(0, 5.0)), ("D", floor_shift(None, 5.0)), ("E", floor_shift(0, 0))]
    check("p7 helpers: a floor that moved counts (also from zero), an unchanged one, missing hours and zero-to-zero do not", [s for s, _sh in changed_floor_legs(shifts_e)] == ["B", "C"])
    check("p7 helpers: the shift text gives the percent, or the absolute change from a zero floor", shift_text("B", floor_shift(10.0, 12.0)) == "B +20.00%" and shift_text("C", floor_shift(0, 5.0)) == "C +5.00 (from a zero floor)")
    # ---------------------------------------------------------------- third pass: what the fifth run of strict mutants still found unguarded
    cyr_cat = os.path.join(td, "cyr_cat")
    os.makedirs(os.path.join(cyr_cat, "CYR"))
    with io.open(os.path.join(cyr_cat, "CYR", "k.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write('{"study": "ф", "key": "k", "symbol": "X", "window": ["a", "b"], "payload": {}}')
    cyr_cache = os.path.join(td, "cyr.jsonl")
    build_study_index(cyr_cat, cache_path=cyr_cache)
    check("index: the cache file keeps non-ASCII text as it is, one record to a line", io.open(cyr_cache, encoding="utf-8").read().count("ф") == 1 and len(io.open(cyr_cache, encoding="utf-8").read().strip().split(chr(10))) == 1)
    put_window("LST_2022-01-01_2022-12-31_0123456789abcdef.parquet", "[1, 2]")
    lst = [w for w in load_cache_windows(cd) if w["sym"] == "LST"][0]
    check("cache: a sidecar that is valid JSON but not an object is no sidecar and signs nothing; a missing or damaged one signs nothing either",
          lst["sidecar"] is False and lst["verified"] is False and lst["gaps"] == [] and nosc["verified"] is False and badsc["verified"] is False)
    check("manifest: an arm pad off by 1.5e-9 is a mismatch (the tolerance is 1e-9)", "arm_pad_mismatch:realmoney" in manifest_pad_problems(dict(man, arms={"control": {"x": 1}, "realmoney": {"spread_pad_pips": 1.5 + 1.5e-9}}))
          and manifest_pad_problems(dict(man, arms={"control": {"x": 1}, "realmoney": {"spread_pad_pips": 1.5 + 5e-10}})) == [])
    check("t399 legs: a row that looks like a leg before the section heading is not a leg", published_leg_symbols("   BEFORE     7262      1232   5.894\n1. НОГИ ПООТДЕЛЬНОСТИ\n   AFTERR     4684      1502   3.118\n\n") == ["AFTERR"])
    cor_e = h8_correction_ru(rows_h8, {"n_cells": 6, "sig": [], "branch": "none"}, {"n_cells": 6, "sig": [], "branch": "none"}, [], [], {"clean": 1, "fired": []}, {"clean": 1, "fired": []}, 0, 10)
    cor_m = h8_correction_ru(rows_h8, sp, sn, [], [], {"clean": 2, "fired": ["a"]}, {"clean": 1, "fired": ["b", "c"]}, 1, 2)
    check("h8 correction: with no moves given the cell counts of both readings are clean plus fired (3 and 3)", "СТРОКИ ПРЕДОХРАНИТЕЛЯ 0.6: в двух чтениях разное число клеток (3 и 3), клетка за клеткой их не сравнить." in cor_m)
    cor_m2 = h8_correction_ru(rows_h8, sp, sn, [], [], {"clean": 2, "fired": ["a"]}, {"clean": 1, "fired": ["b"]}, 1, 2)
    check("h8 correction: the cell counts of the two readings are clean plus fired on each side", "СТРОКИ ПРЕДОХРАНИТЕЛЯ 0.6: в двух чтениях разное число клеток (3 и 2), клетка за клеткой их не сравнить." in cor_m2)
    cor_n = h8_correction_ru(rows_h8, sp, sn, [], [], {"clean": 2, "fired": []}, {"clean": 1, "fired": []}, 1, 2, {"compared": 2, "to_fired": 0, "to_clean": 1, "first_to_fired": ""})
    check("h8 correction: no flip to fired leaves out the parenthesis", "СТРОКИ ПРЕДОХРАНИТЕЛЯ 0.6 (ни одна нога не несёт больше 0.6 совместного пола), 2 клеток по порядку печати: в 'сработал' переходят 0, в 'чисто' 1; сработавших было 0, стало 0." in cor_n)
    check("h8 correction: no significant cell reads 'нет' on both sides", any("(нет вместо нет)" in x for x in cor_e))
    cor_f = h8_correction_ru(rows_h8, {"n_cells": 6, "sig": ["3:B -> A"], "branch": "one_side"}, {"n_cells": 6, "sig": [], "branch": "one_side"}, [], [], {"clean": 1, "fired": []}, {"clean": 1, "fired": []}, 0, 10)
    check("h8 correction: one side empty reads 'нет' on that side only", any("(нет вместо 3:B -> A)" in x for x in cor_f))
    saved_mod = sys.modules.get("champions")

    def effective_stub(sym):
        if sym == "BANNED":
            raise RuntimeError("banned")
        return {"run_id": None} if sym == "NONE" else {"run_id": "abc12345"}
    sys.modules["champions"] = types.SimpleNamespace(effective=effective_stub)
    try:
        got_rid = (real_champion_rid("NONE"), real_champion_rid("OK"), real_champion_rid("BANNED"))
    finally:
        if saved_mod is None:
            del sys.modules["champions"]
        else:
            sys.modules["champions"] = saved_mod
    check("real_champion_rid: a missing run id and a banned symbol read as an empty string, a run id as itself", got_rid == ("", "abc12345", ""))
    # ---------------------------------------------------------------- second pass: what the second run of strict mutants still found unguarded
    check("median: five values give the third in order (the odd branch indexes n // 2)", median([5, 1, 4, 2, 3]) == 3 and median([1, 2, 3, 4, 5, 6, 7]) == 4)
    import contextlib
    crlf = chr(13) + chr(10)
    check("fuse state: Windows line ends are normalised before the lines are read", fuse_state(ptxt.replace(chr(10), crlf))["clean"] == 2 and fuse_state(ptxt.replace(chr(10), crlf))["fired"] == [] and fuse_state(fired_txt.replace(chr(10), crlf))["fired"] == ["ПРЕДОХРАНИТЕЛЬ СРАБОТАЛ: USDJPY несёт одиночный пол 10205 = 0.63 депозита"])
    check("t409 parse: a report with Windows line ends reads like the same report with Unix line ends", parse_t409_report(base_t.replace(chr(10), crlf)) == parse_t409_report(base_t))
    check("exposed_ids: Windows line ends do not hide the rows", exposed_ids(lines_txt.replace(chr(10), crlf), 2) == [("n", "T-379.3"), ("S", "T-520.2")])
    check("t399 legs and selection: Windows line ends do not hide the table or the block", published_leg_symbols(pub.replace(chr(10), crlf)) == ["AUDCAD", "EURUSD"] and published_selection(sel_one.replace(chr(10), crlf))["sig"] == ["3:B -> A", "12:B -> A"])
    rows_f = [("F", 0.0, 5.0, 3.0, 3.0), ("G", 5.0, 0.0, 3.0, 3.0), ("H", 3.0, 3.0, 0.0, 5.0), ("I", 3.0, 3.0, 5.0, 0.0), ("J", 0.5, 0.5, 0.5, 0.5), ("K", 0.5, -3.0, 2.0, 2.0), ("L", 2.0, 2.0, 0.5, -3.0), ("M", 1.0, 1.0, 1.0, 1.0)]
    check("h8 flips: zero is not positive in each of the four positions, a small positive stays positive (0.5 is not cut at 1)", [r[0] for r in h8_sign_flips(rows_f)] == ["F", "G", "H", "I", "K", "L"])
    check("_wrap: the default width counts the indent, 150 columns fit, 151 break", len(_wrap("x" * 147)) == 1 and len(_wrap("x" * 147)[0]) == 150 and len(_wrap("x" * 148)) == 2
          and all(len(x) <= 80 for x in _wrap("word " * 40, 80, "")) and _wrap("", 80, "") == [""])
    check("clauses: no [us] file and at least 100 tick files; 8 reports all at 12 months; fewer than a quarter of the legs", tick_clause(0, 100) and not tick_clause(0, 99) and not tick_clause(1, 100)
          and months_clause([{"months": 12}] * 8) and not months_clause([{"months": 12}] * 7) and not months_clause([{"months": 12}] * 7 + [{"months": 24}]) and not months_clause([{"months": 12}] * 9)
          and quarter_clause(0, 4) and not quarter_clause(1, 4) and quarter_clause(1, 5) and not quarter_clause(3, 4))
    check("bite count: the old rule printed 'works' from half of the cells on one side (3 of 6, 2 of 4, 2 of 3), none for one cell of one", min_bite_cells(6) == 3 and min_bite_cells(4) == 2 and min_bite_cells(3) == 2 and min_bite_cells(1) == 1 and min_bite_cells(0) is None)
    saved_st = globals()["self_test"]
    globals()["self_test"] = lambda: 77
    try:
        buf4 = io.StringIO()
        with contextlib.redirect_stdout(buf4):
            rc_st = main(["--self-test"])
            rc_nost = main([])
    finally:
        globals()["self_test"] = saved_st
    check("main: --self-test runs the self-test and returns its code; without it the self-test is not run", rc_st == 77 and rc_nost == 0)
    full_rows = [x for x in full.split(chr(10)) if x.startswith("P1 ") or x.startswith("P6 ") or x.startswith("P10")]
    check("report table: the module column is the part of the title after '::' up to the bracket, with the census row", any("python_bridge/study.py (1)" in x for x in full_rows) and any("scripts/t260_daily_runner.py (8)" in x for x in full_rows) and any("scripts/t409_reach_vs_target.py (15)" in x for x in full_rows))
    ci = {"catalog": cat, "index_path": os.path.join(td, "ci.jsonl"), "index": None}
    idx1 = ctx_index(ci)
    check("ctx_index: with no cache file the index is built from the catalog and written there", len(idx1) == 7 and os.path.exists(ci["index_path"]) and ci["index_source"].startswith("built from") and "written to" in ci["index_source"])
    ci2 = {"catalog": os.path.join(td, "nonexistent"), "index_path": ci["index_path"], "index": None}
    check("ctx_index: with a cache file present the index is read from it, the catalog is not touched", ctx_index(ci2) == idx1 and ci2["index_source"].startswith("read from"))
    ci3 = {"catalog": cat, "index_path": "", "index": None}
    ctx_index(ci3)
    check("ctx_index: without a cache path nothing is written; the index is built once per context", ci3["index_source"].startswith("built from") and "written to" not in ci3["index_source"] and ctx_index(ci3) is ci3["index"])
    # main: the t173 probe on a catalog root, and a stubbed run end to end
    t173root = os.path.join(td, "t173root")
    os.makedirs(os.path.join(t173root, "T173_HOLDOUT_QQQ"))
    for k in ("P__aaaaaa__X__y", "P__bbbbbb__X__y"):
        with io.open(os.path.join(t173root, "T173_HOLDOUT_QQQ", k + ".json"), "w", encoding="utf-8", newline="\n") as f:
            f.write('{"study": "t173", "key": "%s", "symbol": "QQQ", "window": ["2022-06-01", "2026-07-15"], "payload": {}}' % k)
    with io.open(os.path.join(t173root, "T173_HOLDOUT_QQQ", "bad.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write('{"study": "t173", "key": "bad"')
    os.makedirs(os.path.join(t173root, "T174_OTHER"))
    for k in ("P__aaaaaa__X__y", "P__bbbbbb__X__y"):
        with io.open(os.path.join(t173root, "T174_OTHER", k + ".json"), "w", encoding="utf-8", newline="\n") as f:
            f.write('{"study": "t174", "key": "%s", "symbol": "QQQ", "window": ["2022-06-01", "2026-07-15"], "payload": {}}' % k)
    os.makedirs(os.path.join(td, "t173empty"))
    buf2 = io.StringIO()
    with contextlib.redirect_stdout(buf2):
        rc_t173 = main(["--t173-root", t173root])
        rc_empty = main(["--t173-root", os.path.join(td, "t173empty")])
    check("main: the t173 probe names the catalog and counts the address carried by two recipes; a bad header and a catalog of another name are not read",
          rc_t173 == 0 and "T173_HOLDOUT_QQQ: 2 cards, addresses with two recipe fingerprints: 1" in buf2.getvalue() and "T174_OTHER" not in buf2.getvalue() and "   ('P', 'X__y', '2022-06-01', '2026-07-15') ['aaaaaa', 'bbbbbb']" in buf2.getvalue())
    check("main: the t173 probe on a root without holdout catalogs says so", rc_empty == 0 and "no T173_HOLDOUT_* catalog under" in buf2.getvalue())
    buf5, buf6 = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(buf5):
        main(["--t173-root", t173root])
    with contextlib.redirect_stdout(buf6):
        main(["--t173-root", os.path.join(td, "t173empty")])
    check("main: the t173 probe prints the 'no catalog' line only when there is none", "no T173_HOLDOUT_* catalog under" not in buf5.getvalue() and "no T173_HOLDOUT_* catalog under" in buf6.getvalue())
    saved2 = dict(RUNNERS)
    try:
        RUNNERS["P1"] = lambda ctx: _fake_result("P1")
        outp2 = os.path.join(td, "main_report.txt")
        buf3 = io.StringIO()
        with contextlib.redirect_stdout(buf3):
            rc_run = main(["--run", "--pairs", "P1", "--write", outp2, "--tick-dirs", os.path.join(td, "tk1") + "," + os.path.join(td, "tk2")])
        written = io.open(outp2, encoding="utf-8").read() if os.path.exists(outp2) else ""
        check("main: --run with a stubbed pair prints and writes the report, and the provenance carries the command and the tick dirs", rc_run == 0 and "\nP1. " in written and "P1. " in buf3.getvalue()
              and "--pairs P1" in written and "tk1" in written and "tk2" in written)
    finally:
        RUNNERS.clear()
        RUNNERS.update(saved2)
    check("make_ctx: the default tick directories are the cache link target and the two Dukascopy caches; an explicit list drops empty items",
          len(make_ctx(types.SimpleNamespace(tick_dirs="", index="", t399_cache=""))["tick_dirs"]) == 3 and make_ctx(types.SimpleNamespace(tick_dirs="a,,b", index="", t399_cache=""))["tick_dirs"] == ["a", "b"])
    _self_test_runners(td, check)


def self_test() -> int:
    import shutil
    bad = []
    count = [0]

    def check(name, cond):
        count[0] += 1
        if not cond:
            bad.append(name)
    td = tempfile.mkdtemp(prefix="t506_recount_")
    try:
        _self_test_body(td, check)
    except Exception as e:                                           # noqa: BLE001 - a crashed body is a failed test with a name
        bad.append("the self-test body crashed: %s: %s" % (type(e).__name__, e))
    finally:
        shutil.rmtree(td, ignore_errors=True)
    if bad:
        print("FAILED")
        for b in bad:
            print("  - " + b)
        return 1
    print("t506_exposure_recount self-test ok (%d checks)" % count[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
