"""T-594 accept (6): the CEILING corpus - random geometries with a LOW ceiling of knees, run on the 2010-2022 Dukascopy histories, to see where multi-year baskets sit when the ladder stops at 6, 8, 10 or 12 knees.

Why. The pool of the rank-transfer tournament (logs/t485_hist/pool, 5.5 million baskets, scripts/t594_geometry_hangs.py) holds ONE ceiling, 15 knees, and 97-98% of the baskets that lived a year or more
sit at exactly 15 knees. The operator (12.10) saw baskets of a few knees hang for years in his MT5 experiments; whether a LOW ceiling produces such baskets cannot be read off a corpus without one.
Reader round 2 (docs/reports/T594_reader_recount.txt): 'if his ceiling was 5-8 knees, the years would sit at 5-8 knees; the data cannot tell'.

Power. N = 8 candidates per ceiling and pair is small (about 23 year-long cycles expected per cell at the pool's rates, reader round 3); a longer N of the SAME draw (seed, ceilings) extends the file by the prefix rule
(fresh_draw: the first N of a longer draw are the shorter draw), so an ambiguous first look is answered by --n 16 on the same seed, not by a redraw.

What. For a pair and a ceiling C in {6, 8, 10, 12} the module draws N candidates exactly as the fresh source of T-528 does (scripts/t509_rank_transfer.py fresh_draw: i.i.d. uniform over the 16 geometry
fields, the campaign sampler's own coupled rules) around the champion's card config with BOTH ceilings lowered to C (the coupled fields that would exceed C are clamped first: a lot-multiplier stop above
the ceiling is cut to C, a second-tier start above it is switched off; whatever remains invalid stops the draw). The candidate's patch carries the ceilings, so the run document is self-describing, and its
name is k<CC>_<8 hex>. The runs are the rank-transfer tournament's (t509.run_pair / run_one, local, from a clean account, the two history windows) with the candidate source routed to this module's file
logs/t509/ceil_<SYM>.json; the documents land beside the pool's in logs/t485_hist/pool and scripts/t594_geometry_hangs.py reads them (section 7 by ceiling).

    python -X utf8 scripts/t594_ceiling_corpus.py --candidates EURCAD --ceilings 6,8,10,12 --n 8 --seed 5941
    python -X utf8 scripts/gated.py T594_ceiling -- python -u -X utf8 scripts/t594_ceiling_corpus.py --run EURCAD --eras early,mid --workers 2
    python -X utf8 scripts/t594_ceiling_corpus.py --one EURCAD early k08_xxxxxxxx           # what the runner starts (one run)
    python -X utf8 scripts/t594_ceiling_corpus.py --status EURCAD                           # candidates, documents done
    python -X utf8 scripts/t594_ceiling_corpus.py --self-test
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SOURCE = "ceil"
CEILINGS = (6, 8, 10, 12)
SEED = 5941                                         # T-594, the draw of 13.10.2026; the ceiling is added to it so that the ceilings are independent draws
N = 8
SIDES = ("buy", "sell")
CEIL_FIELDS = ("max_open_orders_base_buy", "max_open_orders_base_sell")


def ceil_file(sym: str, store: str = None) -> str:
    import t509_rank_transfer as T
    return os.path.join(store or T.STORE, "ceil_%s.json" % sym)


def repair_changes(base, ceiling: int) -> dict:
    """The fields that lowering the ceilings of `base` to `ceiling` changes: both ceilings, a lot-multiplier stop above the ceiling cut to it, a second-tier start above it (grid or lot) switched off (0).
    They MUST travel in every candidate's patch: the draw's patch is relative to the LOWERED baseline, so a drawn value equal to the repaired one would drop out of it and the run, which lays the patch
    over the champion's own config, would get the champion's original (invalid) value back (found 13.10: 10 of the first 32 EURCAD candidates were refused by validate())."""
    ch = {}
    for s in SIDES:
        ch["max_open_orders_base_" + s] = ceiling
        if getattr(base, "mult_stop_base_" + s) > ceiling:
            ch["mult_stop_base_" + s] = ceiling
        for f in ("grid_level2_start_base_", "multi_lots_level2_start_base_"):
            if getattr(base, f + s) > ceiling:
                ch[f + s] = 0
        ms = getattr(base, "mult_start_base_" + s)
        if ms > ceiling:                                                       # the lot multiplier cannot start above the ladder (validate(): mult_start in [2, ceiling]); GBPCAD sell 8 at ceiling 6
            ch["mult_start_base_" + s] = ceiling                              # a second lot tier above the old start is above the ceiling too, so the loop above already switched it off
    return ch


def lower_ceiling(base, ceiling: int):
    """The baseline `base` (a SupervisorConfig) with both ceilings at `ceiling` and the coupled fields repaired the least way (repair_changes). Raises ValueError with validate()'s messages when the result
    is still invalid, so a draw never starts from a config the EA would refuse."""
    ch = repair_changes(base, ceiling)
    out = dataclasses.replace(base, **ch)
    bad = out.validate()
    if bad:
        raise ValueError("ceiling %d: the repaired baseline is still invalid: %s" % (ceiling, "; ".join(bad)[:600]))
    return out


def ceil_name(sym: str, ceiling: int, patch: dict) -> str:
    """k<CC>_<8 hex of the sha1 of the symbol and the patch>: the same config always has the same name; the f_/c_ names of the pool cannot collide with it."""
    blob = json.dumps({"symbol": sym, "patch": patch}, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return "k%02d_%s" % (ceiling, hashlib.sha1(blob.encode("ascii")).hexdigest()[:8])


def ceil_draw(base, sym: str, ceilings: tuple, n: int, seed: int, tp_floor: int, draw=None) -> dict:
    """{names, patch, ceiling_of}: for every ceiling N candidates from t509.fresh_draw on the lowered baseline (seed + ceiling), their patches carrying the ceilings, named k<CC>_<hash>."""
    if draw is None:
        import t509_rank_transfer as T
        draw = T.fresh_draw
    names, patches, ceil_of = [], {}, {}
    for c in ceilings:
        ch = repair_changes(base, c)
        d = draw(lower_ceiling(base, c), sym, n, seed + c, tp_floor)
        for nm in d["names"]:
            p = dict(ch, **d["patch"][nm])
            p.update({f: c for f in CEIL_FIELDS})
            cn = ceil_name(sym, c, p)
            names.append(cn)
            patches[cn] = p
            ceil_of[cn] = c
    return {"names": names, "patch": patches, "ceiling_of": ceil_of}


def ceil_doc(sym: str, base, ceilings: tuple, n: int, seed: int, tp_floor: int, ref: tuple, draw=None) -> dict:
    """The candidates document in the shape t509.run_pair / run_one read (chosen, patch) plus the draw's identity."""
    d = ceil_draw(base, sym, ceilings, n, seed, tp_floor, draw)
    return {"symbol": sym, "source": SOURCE, "seed": seed, "n": n, "tp_floor": tp_floor, "ceilings": list(ceilings), "champion_ref": {"catalog": ref[0], "run_id": ref[1]},
            "note": "T-594 ceiling corpus: %d candidates per ceiling %s, i.i.d. uniform over the fresh source's 16 fields, seed %d + ceiling, take from %d pips" % (n, list(ceilings), seed, tp_floor),
            "champion": "champion", "chosen": ["champion"] + d["names"], "patch": d["patch"], "ceiling_of": d["ceiling_of"]}


def save_doc(doc: dict, path: str) -> None:
    """Writes the document; a saved file of ANOTHER draw (seed, ceilings, champion) is refused and left as it is - run documents are named after its candidates. A longer N of the same draw extends it."""
    try:
        with io.open(path, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = None
    if isinstance(old, dict):
        gap = [k for k in ("seed", "tp_floor", "ceilings", "champion_ref") if old.get(k) != doc.get(k)]
        if gap:
            raise SystemExit("[T-594] %s already holds ANOTHER draw (differs in: %s) - it is not overwritten; move it aside by hand" % (os.path.basename(path), ", ".join(gap)))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    os.replace(tmp, path)


def install() -> None:
    """Routes the rank-transfer tournament's candidate source 'ceil' to this module's file and its one-run worker to this script (in this process and, through child_argv, in every child)."""
    import t509_rank_transfer as T
    if SOURCE not in T.SOURCES:
        T.SOURCES = tuple(T.SOURCES) + (SOURCE,)
    orig = T.cand_path
    if not getattr(orig, "_ceil_patched", False):
        def cand_path(sym, source="pool"):
            return ceil_file(sym) if source == SOURCE else orig(sym, source)
        cand_path._ceil_patched = True
        T.cand_path = cand_path

    def child_argv(sym, era, name, source="pool"):
        if source != SOURCE:
            return orig_child(sym, era, name, source)
        return [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", sym, era, name]
    if not getattr(T.child_argv, "_ceil_patched", False):
        orig_child = T.child_argv
        child_argv._ceil_patched = True
        T.child_argv = child_argv


def candidates(sym: str, ceilings: tuple, n: int, seed: int, tp_floor: int, log=print) -> dict:
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    import t485_reserve as R
    import t509_rank_transfer as T
    rm.set_profile("robo")
    champ = dict(cardfile.read_json(str(cardfile.resolve(rm.champion_of(sym)["source"])))["config"])
    doc = ceil_doc(sym, T._baseline_config(sym, champ), ceilings, n, seed, tp_floor, R.champion_ref(sym))
    save_doc(doc, ceil_file(sym))
    log("[T-594] %s: %s; %d candidates saved to %s" % (sym, doc["note"], len(doc["chosen"]) - 1, os.path.basename(ceil_file(sym))))
    return doc


def status(sym: str, log=print, store: str = None, run_path=None) -> dict:
    """The candidates of the pair and how many of their two run documents exist."""
    import t509_rank_transfer as T
    run_path = run_path or T.run_path
    with io.open(ceil_file(sym, store), encoding="utf-8") as f:
        c = json.load(f)
    done = {}
    for e in ("early", "mid"):
        done[e] = sum(1 for nm in c["chosen"] if nm != "champion" and os.path.exists(run_path(sym, e, nm)))
    log("[T-594] %s: %d candidates (ceilings %s), documents done: early %d, mid %d" % (sym, len(c["chosen"]) - 1, c["ceilings"], done["early"], done["mid"]))
    return done


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--candidates", metavar="SYM")
    ap.add_argument("--ceilings", default=",".join(str(c) for c in CEILINGS))
    ap.add_argument("--n", type=int, default=N)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--tp-floor", type=int, default=5)
    ap.add_argument("--run", metavar="SYM")
    ap.add_argument("--eras", default="early,mid")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--one", nargs=3, metavar=("SYM", "ERA", "NAME"))
    ap.add_argument("--status", metavar="SYM")
    ap.add_argument("--self-test", action="store_true")
    return ap


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    from python_bridge.config import SupervisorConfig
    base = SupervisorConfig(symbol="EURCAD", max_open_orders_base_buy=15, max_open_orders_base_sell=15, mult_stop_base_buy=10, mult_stop_base_sell=7, mult_start_base_buy=4, mult_start_base_sell=4,
                            grid_level2_start_base_buy=7, grid_level2_start_base_sell=7, multi_lots_level2_start_base_buy=6, multi_lots_level2_start_base_sell=9)
    check(base.validate() == [], base.validate())
    b6 = lower_ceiling(base, 6)
    check(b6.max_open_orders_base_buy == 6 and b6.max_open_orders_base_sell == 6 and b6.mult_stop_base_buy == 6 and b6.mult_stop_base_sell == 6, b6)           # 10 and 7 are above 6: cut to the ceiling
    check(b6.grid_level2_start_base_buy == 0 and b6.grid_level2_start_base_sell == 0 and b6.multi_lots_level2_start_base_sell == 0, b6)                       # 7, 7 and 9 are above 6: switched off
    check(b6.multi_lots_level2_start_base_buy == 6 and b6.mult_start_base_buy == 4, b6)                                                                         # 6 is not above 6; untouched fields stay (validate() accepts it, see below)
    bm = SupervisorConfig(symbol="EURCAD", max_open_orders_base_buy=15, max_open_orders_base_sell=15, mult_stop_base_buy=10, mult_stop_base_sell=10, mult_start_base_buy=4, mult_start_base_sell=8,
                          grid_level2_start_base_buy=0, grid_level2_start_base_sell=0, multi_lots_level2_start_base_buy=5, multi_lots_level2_start_base_sell=12)
    check(bm.validate() == [], bm.validate())
    chm = repair_changes(bm, 6)
    check(chm == {"max_open_orders_base_buy": 6, "max_open_orders_base_sell": 6, "mult_stop_base_buy": 6, "mult_stop_base_sell": 6, "mult_start_base_sell": 6, "multi_lots_level2_start_base_sell": 0}, chm)       # the buy lot tier at 5 stays: 5 <= 6
    check(lower_ceiling(bm, 6).validate() == [] and lower_ceiling(bm, 6).mult_start_base_sell == 6 and lower_ceiling(bm, 6).mult_start_base_buy == 4, "mult_start above the ceiling is cut to it")
    check(repair_changes(bm, 8) == {"max_open_orders_base_buy": 8, "max_open_orders_base_sell": 8, "mult_stop_base_buy": 8, "mult_stop_base_sell": 8, "multi_lots_level2_start_base_sell": 0}, repair_changes(bm, 8))        # mult_start 8 is NOT above 8: no key
    b10 = lower_ceiling(base, 10)
    check(b10.mult_stop_base_buy == 10 and b10.mult_stop_base_sell == 7 and b10.grid_level2_start_base_buy == 7 and b10.multi_lots_level2_start_base_sell == 9 and b10.max_open_orders_base_sell == 10,
          b10)                                                                                                                                                  # nothing exceeds 10: nothing is touched but the ceilings
    check(base.max_open_orders_base_buy == 15, "the baseline is not mutated")
    check(ceil_name("EURCAD", 8, {"a": 1}) == ceil_name("EURCAD", 8, {"a": 1}) and ceil_name("EURCAD", 8, {"a": 1}) != ceil_name("EURCAD", 8, {"a": 2}) and ceil_name("EURCAD", 8, {"a": 1}) != ceil_name("GBPNZD", 8, {"a": 1})
          and ceil_name("EURCAD", 8, {"a": 1}).startswith("k08_") and len(ceil_name("EURCAD", 12, {})) == len("k12_") + 8 and ceil_name("EURCAD", 6, {}).startswith("k06_"), "names")
    calls = []

    def fake_draw(b, sym, n, seed, tp_floor):
        calls.append((b.max_open_orders_base_buy, b.max_open_orders_base_sell, sym, n, seed, tp_floor))
        return {"names": ["f_%08d" % (seed * 10 + i) for i in range(n)], "patch": {"f_%08d" % (seed * 10 + i): {"grid_step_base_pips_buy": 10 + i + seed % 7} for i in range(n)}}
    d = ceil_draw(base, "EURCAD", (6, 10), 3, 100, 5, draw=fake_draw)
    check(calls == [(6, 6, "EURCAD", 3, 106, 5), (10, 10, "EURCAD", 3, 110, 5)], calls)                                                                   # the draw runs on the lowered baseline with seed + ceiling
    check(len(d["names"]) == 6 and len(set(d["names"])) == 6 and all(d["patch"][nm]["max_open_orders_base_buy"] == d["ceiling_of"][nm] == d["patch"][nm]["max_open_orders_base_sell"] for nm in d["names"]), d)
    check([nm[:4] for nm in d["names"]] == ["k06_"] * 3 + ["k10_"] * 3, d)
    p6 = [d["patch"][nm] for nm in d["names"][:3]]
    p10 = [d["patch"][nm] for nm in d["names"][3:]]
    check(all(set(p) == {"grid_step_base_pips_buy", "max_open_orders_base_buy", "max_open_orders_base_sell"} for p in p10), p10)                                          # nothing to repair at 10: the draw's field and the ceilings
    check(all(set(p) == {"grid_step_base_pips_buy", "max_open_orders_base_buy", "max_open_orders_base_sell", "mult_stop_base_buy", "mult_stop_base_sell", "grid_level2_start_base_buy", "grid_level2_start_base_sell",
                         "multi_lots_level2_start_base_sell"} for p in p6), p6)                                                                                              # at 6 the repair travels with every patch
    check(all(p["mult_stop_base_buy"] == 6 and p["grid_level2_start_base_buy"] == 0 and p["multi_lots_level2_start_base_sell"] == 0 for p in p6), p6)
    drawn_over = ceil_draw(base, "EURCAD", (6,), 2, 100, 5, draw=lambda b, sym, n, seed, tp: {"names": ["f_1"], "patch": {"f_1": {"mult_stop_base_buy": 4}}})
    check(list(drawn_over["patch"].values())[0]["mult_stop_base_buy"] == 4 and list(drawn_over["patch"].values())[0]["mult_stop_base_sell"] == 6, "a drawn value wins over the repair")
    # the REAL draw: every candidate, laid over the champion-like baseline, passes validate() (the bug class: a drawn value equal to the repaired one used to drop out of the patch)
    for c in (6, 8, 10, 12):
        real = ceil_draw(base, "EURCAD", (c,), 4, 100, 5)
        check(len(real["names"]) == 4, real["names"])
        for nm in real["names"]:
            check(dataclasses.replace(base, **real["patch"][nm]).validate() == [], (c, nm, dataclasses.replace(base, **real["patch"][nm]).validate()))
    doc = ceil_doc("EURCAD", base, (6, 10), 3, 100, 5, ("V9_EURCAD_CONS", "402c713f"), draw=fake_draw)
    check(doc["chosen"] == ["champion"] + d["names"] and doc["patch"] == d["patch"] and doc["source"] == "ceil" and doc["champion_ref"] == {"catalog": "V9_EURCAD_CONS", "run_id": "402c713f"} and doc["ceilings"] == [6, 10], doc)
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "sub", "ceil_X.json")
        save_doc(doc, path)
        with io.open(path, encoding="utf-8") as f:
            check(json.load(f) == doc, "saved document")
        save_doc(doc, path)                                                  # the same draw rewrites its file
        other = dict(doc, seed=101)
        try:
            save_doc(other, path)
        except SystemExit as e:
            check("ANOTHER draw" in str(e) and "seed" in str(e), e)
        else:
            raise AssertionError("another draw must be refused")
        with io.open(path, encoding="utf-8") as f:
            check(json.load(f)["seed"] == 100, "the refused draw left the file as it was")
        check(not os.path.exists(path + ".tmp"), "no temp file left")
    import t509_rank_transfer as T
    saved = (tuple(T.SOURCES), T.cand_path, T.child_argv)
    try:
        install()
        install()                                                            # idempotent
        check(T.SOURCES.count("ceil") == 1 and T.cand_path("EURCAD", "ceil") == ceil_file("EURCAD") and T.cand_path("EURCAD", "fresh") == saved[1]("EURCAD", "fresh") and T.cand_path("EURCAD") == saved[1]("EURCAD"), T.SOURCES)
        argv = T.child_argv("EURCAD", "early", "k08_aaaaaaaa", "ceil")
        check(argv[:4] == [sys.executable, "-u", "-X", "utf8"] and os.path.basename(argv[4]) == "t594_ceiling_corpus.py" and argv[5:] == ["--one", "EURCAD", "early", "k08_aaaaaaaa"], argv)
        check(T.child_argv("EURCAD", "early", "f_aaaaaaaa", "fresh") == saved[2]("EURCAD", "early", "f_aaaaaaaa", "fresh") and T.child_argv("EURCAD", "mid", "c_aaaaaaaa") == saved[2]("EURCAD", "mid", "c_aaaaaaaa"), "other sources untouched")
    finally:
        T.SOURCES, T.cand_path, T.child_argv = saved
    check(ceil_name("X", 8, {"a": 1, "b": 2}) == ceil_name("X", 8, {"b": 2, "a": 1}), "the name does not depend on the key order")
    saved = (tuple(T.SOURCES), T.cand_path, T.child_argv, T.run_one, T.run_pair)
    try:
        install()
        p1, c1 = T.cand_path, T.child_argv
        install()
        check(T.cand_path is p1 and T.child_argv is c1, "install twice wraps once")
        calls = []
        T.run_one = lambda sym, era, name, source="pool": calls.append(("one", sym, era, name, source))
        T.run_pair = lambda sym, eras, workers, source="pool": calls.append(("pair", sym, eras, workers, source)) or 7
        check(main(["--one", "eurcad", "early", "k08_aaaaaaaa"]) == 0 and calls == [("one", "EURCAD", "early", "k08_aaaaaaaa", "ceil")], calls)
        del calls[:]
        check(main(["--run", "eurcad", "--eras", "early,mid", "--workers", "3"]) == 7 and calls == [("pair", "EURCAD", ["early", "mid"], 3, "ceil")], calls)
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            check(main([]) == 0, "help")
        check("usage:" in buf.getvalue(), "help text")
    finally:
        T.SOURCES, T.cand_path, T.child_argv, T.run_one, T.run_pair = saved
    with tempfile.TemporaryDirectory() as td:
        sdoc = {"chosen": ["champion", "k06_00000001", "k06_00000002", "k10_00000003"], "ceilings": [6, 10]}
        with io.open(os.path.join(td, "ceil_Y.json"), "w", encoding="utf-8") as f:
            json.dump(sdoc, f)
        have = {("early", "k06_00000001"), ("early", "k10_00000003"), ("mid", "k06_00000001"), ("early", "champion")}
        for e, nm in have:
            with open(os.path.join(td, "%s_%s" % (e, nm)), "w") as f:
                f.write("x")
        msgs = []
        st = status("Y", log=msgs.append, store=td, run_path=lambda sym, e, nm: os.path.join(td, "%s_%s" % (e, nm)))
        check(st == {"early": 2, "mid": 1}, st)                          # the champion's file does not count
        check(msgs == ["[T-594] Y: 3 candidates (ceilings [6, 10]), documents done: early 2, mid 1"], msgs)
    a = build_parser().parse_args(["--candidates", "EURCAD", "--ceilings", "6,8", "--n", "3"])
    check(a.candidates == "EURCAD" and a.ceilings == "6,8" and a.n == 3 and a.seed == SEED and a.tp_floor == 5 and a.workers == 2 and a.eras == "early,mid", a)
    print("t594_ceiling_corpus self-test: OK")
    return 0


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    ceilings = tuple(int(x) for x in a.ceilings.split(",") if x)
    if a.candidates:
        candidates(a.candidates.upper(), ceilings, a.n, a.seed, a.tp_floor)
        return 0
    if a.status:
        install()
        status(a.status.upper())
        return 0
    if a.one or a.run:
        install()
        import t509_rank_transfer as T
        if a.one:
            sym, era, name = a.one
            T.run_one(sym.upper(), era, name, source=SOURCE)
            return 0
        return T.run_pair(a.run.upper(), [e for e in a.eras.split(",") if e], a.workers, source=SOURCE)
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
