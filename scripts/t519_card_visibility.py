# -*- coding: utf-8 -*-
"""T-519: how many cards the eleven scripts of dw-07 could see before and after they read through python_bridge.catalog.cardfile.

Cards are plain *.json or compressed *.json.gz (compression began on 2026-09-06, T-231). Before dw-07 these scripts enumerated with glob("*.json"): they saw ONLY the plain cards of a
catalog. The question of the debt is whether any published number of theirs was computed on a partial set. A partial set needs a MIXED catalog (plain next to gz) or a run after a
catalog was compressed; a catalog with no gz at all is seen whole by both versions, a catalog with no plain card at all is seen as empty by the old one (an empty report, not a
partial number).

    python -X utf8 scripts/t519_card_visibility.py                      # print the table
    python -X utf8 scripts/t519_card_visibility.py --write docs/reports/T519_card_visibility.txt
    python -X utf8 scripts/t519_card_visibility.py --self-test

Reads directory listings only (no card is opened).
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, "run_catalog")
#: *.json files of a catalog that are not cards (registries, states, certificates)
NONCARD = re.compile(r"(^|\.)(champion|manifest|wf_state|grid|meta|runs|family_config|state|cert|champions|summary|index)\b.*\.json$|\.cert\.json$|^_")
#: script -> (catalog glob patterns under run_catalog, the published reports whose last commit date is the date of the last run)
SCRIPTS = {
    "side_lot_sweep": (["T4_SIDELOT_*"], ["docs/reports/T207_side_lot_paired.txt"]),
    "t167_axis_rotation_check": (["T163_MINI"], []),
    "t173_symbol_holdout": (["T033_FAMILY_POOL", "T173_HOLDOUT_*"], ["docs/reports/T173_holdout_AUDNZD.txt", "docs/reports/T173_holdout_EURCAD.txt"]),
    "t180_degenerate_census": (["V9_*_CONS", "V6_EURCAD_V2"], ["docs/reports/T180_degenerate_census.txt"]),
    "t180_zero_lot_census": (["V9_*_CONS", "V6_EURCAD_V2"], ["docs/reports/T180_zero_lot_census.txt"]),
    "t182_integrity": (["*"], ["docs/reports/T182_integrity.txt"]),
    "t189_cost_experiment": (["V9_*_CONS", "T159_V2_JUDGE"], ["docs/reports/T189_cost_experiment.txt"]),
    "t199_judge": (["KMK_*"], ["docs/reports/T199_deep_luck.txt"]),
    "t204_bucket_rank": (["V9_*_CONS"], ["docs/reports/T204_bucket_rank.txt"]),
    "t206_volpause_sweep": (["T206_VOLPAUSE_*"], []),
    "t207_precursors": (["T4_SIDELOT_*", "V9_*_CONS"], ["docs/reports/T207_precursors.txt"]),
}
COMPRESSION_BEGAN = "2026-09-06"


def count_catalog(cat: str) -> tuple:
    """(gz cards, plain cards) of one catalog directory, one level (a card is a *.json or *.json.gz that is not a registry or a certificate)."""
    try:
        names = os.listdir(cat)
    except OSError:
        return 0, 0
    gz = sum(1 for f in names if f.endswith(".json.gz") and not f.endswith(".cert.json.gz") and not f.startswith("_"))
    pl = sum(1 for f in names if f.endswith(".json") and not NONCARD.search(f))
    return gz, pl


def table(root: str = CATALOG, scripts: dict = None) -> list:
    """One row per script: (script, dirs, plain cards, gz cards, catalogs seen EMPTY by the old version, MIXED catalogs, share the old version saw)."""
    rows = []
    for name, (pats, _reports) in (scripts or SCRIPTS).items():
        dirs = sorted({d for p in pats for d in glob.glob(os.path.join(root, p)) if os.path.isdir(d)})
        gz = pl = empty_old = mixed = 0
        for d in dirs:
            g, p = count_catalog(d)
            gz += g
            pl += p
            if g and not p:
                empty_old += 1
            if g and p:
                mixed += 1
        rows.append((name, len(dirs), pl, gz, empty_old, mixed, (100.0 * pl / (pl + gz)) if pl + gz else 100.0))
    return rows


def last_report_date(path: str) -> str:
    r = subprocess.run(["git", "log", "-1", "--format=%ad", "--date=short", "--", path], cwd=ROOT, capture_output=True, text=True)
    return (r.stdout or "").strip() or "-"


def verdict(row: tuple, last: str) -> str:
    name, dirs, pl, gz, empty_old, mixed, share = row
    if not gz:
        return "no shift: the catalogs hold no compressed card, both versions see every card"
    if last != "-" and last < COMPRESSION_BEGAN:
        return "no shift: last published %s is before the compression (%s), every card was plain then; the old version sees %d of %d now%s" % (
            last, COMPRESSION_BEGAN, pl, pl + gz, ("; %d mixed catalog(s) would matter only for a later run" % mixed) if mixed else "")
    if mixed:
        return "CHECK: %d mixed catalog(s) and last published %s, a run after the compression saw a partial set" % (mixed, last)
    return "CHECK: last published %s, the old version sees %d of %d cards now" % (last, pl, pl + gz)


def render(root: str = CATALOG) -> str:
    rows = table(root)
    checks = []
    L = ["T-519: CARD VISIBILITY OF THE ELEVEN dw-07 SCRIPTS (old = glob of *.json, new = cardfile.card_paths)",
         "ПРОИСХОЖДЕНИЕ: scripts/t519_card_visibility.py, %s; перечень каталогов run_catalog без открытия карточек; карточка = *.json или *.json.gz, не реестр и не сертификат" % time.strftime("%Y-%m-%d %H:%M"), "",
         "%-26s %5s %8s %8s %12s %6s %9s  %s" % ("script", "dirs", "plain", "gz", "empty(old)", "mixed", "old sees", "last published / verdict")]
    for row in rows:
        reports = SCRIPTS[row[0]][1]
        last = max((last_report_date(p) for p in reports), default="-") if reports else "-"
        v = verdict(row, last)
        if v.startswith("CHECK"):
            checks.append(row[0])
        L.append("%-26s %5d %8d %8d %12d %6d %8.1f%%  %s" % (row[0], row[1], row[2], row[3], row[4], row[5], row[6], v))
    tot_g = tot_p = 0
    for d in glob.glob(os.path.join(root, "*")):
        if os.path.isdir(d):
            for dirpath, _dn, fns in os.walk(d):
                for f in fns:
                    if f.endswith(".json.gz"):
                        tot_g += 1
                    elif f.endswith(".json"):
                        tot_p += 1
    L += ["", "WHOLE CATALOG (every *.json and *.json.gz file below run_catalog, registries included): %d plain, %d gz, the old reading sees %.1f%% of the files" % (tot_p, tot_g, 100.0 * tot_p / max(1, tot_p + tot_g)),
          "A partial set needs a MIXED catalog or a run after a catalog was compressed (an all-plain catalog is seen whole by both versions, an all-gz one as empty, which is an empty report and not a partial number)."]
    if checks:
        L.append("TO CHECK (a published report may rest on a partial set): " + ", ".join(checks))
    else:
        L.append("No script of the eleven has a published report from after the compression began on a catalog with compressed cards: no published number was computed on a partial set.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    import tempfile
    from importlib import import_module
    with tempfile.TemporaryDirectory() as td:
        for cat, plain, gz in (("A_ALLPLAIN", 3, 0), ("B_ALLGZ", 0, 4), ("C_MIXED", 2, 5)):
            os.makedirs(os.path.join(td, cat))
            for i in range(plain):
                open(os.path.join(td, cat, "c%d.json" % i), "w").close()
            for i in range(gz):
                open(os.path.join(td, cat, "c%d.json.gz" % i), "w").close()
        open(os.path.join(td, "C_MIXED", "champion.json"), "w").close()                 # a registry is not a card
        open(os.path.join(td, "C_MIXED", "c9.cert.json.gz"), "w").close()               # nor is a certificate
        assert count_catalog(os.path.join(td, "C_MIXED")) == (5, 2)
        rows = table(td, {"s1": (["A_*"], []), "s2": (["B_*"], []), "s3": (["C_*"], [])})
        assert rows[0][1:] == (1, 3, 0, 0, 0, 100.0)
        assert rows[1][1:5] == (1, 0, 4, 1) and rows[1][5] == 0 and rows[1][6] == 0.0
        assert rows[2][1:6] == (1, 2, 5, 0, 1) and abs(rows[2][6] - 100.0 * 2 / 7) < 1e-9
        assert verdict(rows[0], "-").startswith("no shift")
        assert verdict(rows[1], "2026-09-03").startswith("no shift") and "before the compression" in verdict(rows[1], "2026-09-03")
        assert verdict(rows[1], "2026-09-20").startswith("CHECK")
        assert verdict(rows[2], "2026-08-01").startswith("no shift") and "mixed" in verdict(rows[2], "2026-08-01")      # before the compression every card was plain
        assert verdict(rows[2], "2026-09-20").startswith("CHECK") and "mixed" in verdict(rows[2], "2026-09-20")
        assert count_catalog(os.path.join(td, "NOPE")) == (0, 0)
    assert import_module("t519_card_visibility") is not None
    print("t519_card_visibility self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", metavar="PATH")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    text = render()
    print(text)
    if a.write:
        with open(a.write, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sys.exit(main())
