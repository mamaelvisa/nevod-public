# -*- coding: utf-8 -*-
"""T-506: footprint probes - did a confirmed instrument defect leave a TRACE in the published outputs?

The census (scripts/defect_exposure.py) lists CANDIDATES: who imports the defective script, which reports it could have
written, which FINDINGS bullets cite them. A probe looks for the defect's OWN footprint in the artifacts, and that is a
verdict ("bit" / "did not bite"), not a candidate list. One probe per defect; each is cheap, reads only, and writes nothing
but the optional report.

  h5  rv-shared-1 H5: verdict_table.py turns a missing or zero equity_max_drawdown into floor 1.0, so income/floor equals the
      raw income and the arm can print a win. Footprint 1: a printed verdict-table row (or the control line) whose floor is
      exactly 1 and whose income/floor equals its income. Footprint 2 (the precondition): how many cards lack the field, per
      card format (study cards: payload.metrics; run-catalog run cards: test_runs[0]) - a seeded random sample.
  h3  rv-shared-4 H3: corpus_costs.card_pad reads only payload.spread_pad_pips, so a config-format card with a zero pad is
      invisible to the cost-world gate of t270/t295. Footprint: day cards (d*.json[.gz]) of the marathon catalogs that carry
      no payload pad but DO carry config.spread_pad_pips (sampled at the edges and the middle of every catalog).

    python -X utf8 scripts/t506_footprints.py --probe all --write docs/reports/T506_footprints.txt
    python -X utf8 scripts/t506_footprints.py --probe h5 --cards 900
    python -X utf8 scripts/t506_footprints.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import os
import random
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "scripts")]

# verdict_table prints per arm: name, liquidation, floor (%9.0f), income/floor (%9.3f), cycles, trades, closed, terminal
PAD_FIELD = "spread_pad_pips"
_ROW = re.compile(r"^(\S+)\s+(-?\d+)\s+(1)\s+(-?\d+\.\d{3})\s+(\S+)\s+(\S+)\s+(-?\d+)\s+(-?\d+)\s")
_CTRL = re.compile(r"^контроль: ликвидация (-?\d+), .*?пол (\d+), доход/пол (-?\d+\.\d+)")


def printed_floor_one(reports_dir: str):
    """(reports scanned, [(path, line no, kind, text)]) - rows whose printed floor is exactly 1 with income/floor == income."""
    paths = sorted(glob.glob(os.path.join(reports_dir, "*.txt")) + glob.glob(os.path.join(reports_dir, "*.md")))
    hits = []
    for p in paths:
        try:
            with io.open(p, encoding="utf-8", errors="replace") as f:
                lines = f.read().split("\n")
        except OSError:
            continue
        for i, ln in enumerate(lines):
            m = _ROW.match(ln)
            c = _CTRL.match(ln)
            if m and abs(float(m.group(4)) - float(m.group(2))) < 0.6:
                hits.append((p, i + 1, "row", ln.strip()[:150]))
            elif c and int(c.group(2)) == 1:
                hits.append((p, i + 1, "control", ln.strip()[:150]))
    return len(paths), hits


def _metrics_of(card):
    """(format, metrics dict) of a study card or a run-catalog run card, else (None, None)."""
    if not isinstance(card, dict):
        return None, None
    pl = card.get("payload")
    if isinstance(pl, dict) and isinstance(pl.get("metrics"), dict):
        return "study", pl["metrics"]
    tr = card.get("test_runs")
    if isinstance(tr, list) and tr and isinstance(tr[0], dict):
        return "run", tr[0]
    return None, None


def sample_floor_field(catalog_root: str, n: int = 900, seed: int = 930):
    """Seeded random sample of card files: {'study': [cards, without a floor], 'run': [...]}, list of study misses, files read."""
    from python_bridge.catalog import cardfile
    rng = random.Random(seed)
    pool = []
    for d in sorted(os.listdir(catalog_root)):
        full = os.path.join(catalog_root, d)
        if not os.path.isdir(full):
            continue
        try:
            names = sorted(x for x in os.listdir(full) if cardfile.is_card_name(x))
        except OSError:
            continue
        if names:
            pool.append((d, names))
    fmt = {"study": [0, 0], "run": [0, 0]}
    study_misses, read = [], 0
    for _ in range(min(n, 10 * len(pool)) if pool else 0):
        d, names = rng.choice(pool)
        name = rng.choice(names)
        try:
            card = cardfile.read_json(os.path.join(catalog_root, d, name))
        except Exception:
            continue
        read += 1
        kind, m = _metrics_of(card)
        if kind is None:
            continue
        missing = not m.get("equity_max_drawdown")
        fmt[kind][0] += 1
        fmt[kind][1] += 1 if missing else 0
        if kind == "study" and missing and len(study_misses) < 12:
            study_misses.append((d, name))
        if read >= n:
            break
    return fmt, study_misses, read


def _payload_pad(card):
    """The pad the ORIGINAL corpus_costs.card_pad read: payload.spread_pad_pips, then the top level. Kept here on purpose -
    after T-503 card_pad also reads config, and a probe of the old blind spot must not depend on the code that fixed it."""
    if not isinstance(card, dict):
        return None
    pl = card.get("payload") or {}
    v = pl.get(PAD_FIELD)
    return card.get(PAD_FIELD) if v is None else v


def blind_config_pad(catalog_root: str, prefix: str = "T260_", per_dir: int = 5):
    """(catalogs, cards read, cards with no payload pad, of those carrying config.spread_pad_pips)."""
    from python_bridge.catalog import cardfile
    dirs = sorted(d for d in glob.glob(os.path.join(catalog_root, prefix + "*")) if os.path.isdir(d))
    read = nopad = blind = 0
    for d in dirs:
        files = sorted(glob.glob(os.path.join(d, "d*.json")) + glob.glob(os.path.join(d, "d*.json.gz")))
        mid = len(files) // 2
        for p in list(dict.fromkeys(files[:2] + files[mid:mid + 1] + files[-2:]))[:per_dir]:   # edges + middle, no repeats
            try:
                c = cardfile.read_json(p)
            except Exception:
                continue
            read += 1
            if _payload_pad(c) is None:
                nopad += 1
                cfg = c.get("config") if isinstance(c, dict) else None
                if isinstance(cfg, dict) and cfg.get(PAD_FIELD) is not None:
                    blind += 1
    return len(dirs), read, nopad, blind


def self_test() -> int:
    import json
    d = tempfile.mkdtemp(prefix="t506_fp_")
    rep = os.path.join(d, "reports")
    os.makedirs(rep)
    with io.open(os.path.join(rep, "a.txt"), "w", encoding="utf-8") as f:
        f.write("контроль: ликвидация 900, закрытый 900, терминал 0 (возраст - дн), пол 1, доход/пол 900.000, циклов 5, сделок 5\n"
                "рука               ликвид.       пол доход/пол  циклов  сделок  закрытый  терминал возр.д\n"
                "armx                900         1   900.000    10     10       900         0      -    +0 (+0.0%)\n"
                "army               4007      1935     2.071    4861    4861      4007         0      -    +0 (+0.0%)\n")
    with io.open(os.path.join(rep, "b.txt"), "w", encoding="utf-8") as f:
        f.write("armz               4007      1935     2.071    4861    4861      4007         0      -    +0 (+0.0%)\n")
    n, hits = printed_floor_one(rep)
    assert n == 2 and len(hits) == 2 and {h[2] for h in hits} == {"row", "control"} and all(h[0].endswith("a.txt") for h in hits), hits
    cat = os.path.join(d, "run_catalog")
    os.makedirs(os.path.join(cat, "T260_X_M1"))
    os.makedirs(os.path.join(cat, "OPT_Y"))

    def put(path, obj):
        with io.open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)
    put(os.path.join(cat, "T260_X_M1", "d20220601.json"), {"payload": {"spread_pad_pips": 0.3, "metrics": {"equity_max_drawdown": 5.0}}})
    put(os.path.join(cat, "T260_X_M1", "d20220602.json"), {"payload": {"metrics": {"cycles": 1}}})                        # no pad, no config
    put(os.path.join(cat, "T260_X_M1", "d20220603.json"), {"payload": {"metrics": {"cycles": 1}}, "config": {"spread_pad_pips": 0.0}})
    put(os.path.join(cat, "OPT_Y", "r1.json"), {"schema_version": 1, "test_runs": [{"equity_max_drawdown": 7.0}]})
    put(os.path.join(cat, "OPT_Y", "r2.json"), {"schema_version": 1, "test_runs": [{"deposit": 1.0}]})
    put(os.path.join(cat, "OPT_Y", "notacard.txt"), {})
    fmt, misses, read = sample_floor_field(cat, n=500, seed=1)
    assert fmt["study"][0] >= 1 and fmt["run"][0] >= 1 and read >= 3, (fmt, read)      # the sampler saw both card formats
    assert fmt["study"][1] >= 1 and fmt["run"][1] >= 1, fmt                             # and counted a miss in each
    assert all(x[0] == "T260_X_M1" for x in misses), misses
    cats, rd, nopad, blind = blind_config_pad(cat)
    assert (cats, rd, nopad, blind) == (1, 3, 2, 1), (cats, rd, nopad, blind)
    print("t506_footprints self-test ok: printed floor 1 (row and control), both card formats, blind config-format pad")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--probe", default="all", choices=["h5", "h3", "all"])
    ap.add_argument("--reports", default=os.path.join(ROOT, "docs", "reports"))
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog"))
    ap.add_argument("--cards", type=int, default=900, help="h5 card sample size (seeded)")
    ap.add_argument("--write", default="", help="also write the report to this path")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    L = ["FOOTPRINT PROBES OF CONFIRMED INSTRUMENT DEFECTS (T-506)",
         "ПРОИСХОЖДЕНИЕ: scripts/t506_footprints.py, %s, отчёты %s, каталоги %s, выборка карточек %d (seed 930)"
         % (dt.datetime.now().strftime("%Y-%m-%d %H:%M"), a.reports, a.catalog, a.cards), ""]
    if a.probe in ("h5", "all"):
        n, hits = printed_floor_one(a.reports)
        L.append("H5 (verdict_table.py: a missing floor becomes 1.0): printed verdict-table rows with floor exactly 1 - %d in %d text reports"
                 % (len(hits), n))
        for p, ln, kind, t in hits[:10]:
            L.append("  %s:%d %s %s" % (os.path.relpath(p, ROOT), ln, kind, t))
        fmt, misses, read = sample_floor_field(a.catalog, a.cards)
        L.append("H5 precondition, cards without equity_max_drawdown (%d files read): study cards %d of %d, run-catalog run cards %d of %d"
                 % (read, fmt["study"][1], fmt["study"][0], fmt["run"][1], fmt["run"][0]))
        for d, nm in misses[:6]:
            L.append("  study card without a floor: %s/%s" % (d, nm))
        L.append("")
    if a.probe in ("h3", "all"):
        cats, read, nopad, blind = blind_config_pad(a.catalog)
        L.append("H3 (corpus_costs.card_pad is blind to config.spread_pad_pips): %d marathon catalogs, %d day cards read, %d without a payload pad, "
                 "of those with config.spread_pad_pips (the blind format) - %d" % (cats, read, nopad, blind))
        L.append("")
    text = "\n".join(L) + "\n"
    print(text)
    if a.write:
        with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
