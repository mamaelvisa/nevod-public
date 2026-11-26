# -*- coding: utf-8 -*-
"""T-525: the remainder of the dw-12 review of the code that landed on 02.10. Each test is RED on the code of that morning (checked by running the test body against the HEAD
version of the script)."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

pytestmark = pytest.mark.guard

#: the reviewer's side: step 14 / add 13 / level 6 / level2 9 (+6) / 15 knees, lots growing from the 3rd order
BASE = {"grid_step_base_pips_sell": 14, "grid_add_pips_base_sell": 13, "grid_level_base_sell": 6,
        "grid_level2_start_base_sell": 9, "grid_level2_add_pips_base_sell": 6, "max_open_orders_base_sell": 15,
        "mult_start_base_sell": 3, "multi_lots_factor_base_sell": 1.3, "max_lot_base_sell": 8.0}


def test_t379_x2_arm_scales_grid_stop_and_tier_three_like_the_other_knee_numbers():
    """C-F1: transform() left grid_stop and the tier-3 start unscaled, so on a grid_stop side the "x2 resolution" arm had a base step 1.5x COARSER (the fit raised 14 -> 21) and passed the
    10% gate; on a tier-3 side level2 went to 18 while level3 stayed at 11, which the EA's OnInit refuses (level3 must be 0 or above level2)."""
    import t379_resolution_sweep as T
    stop = dict(BASE, grid_stop_base_sell=12)
    arm = T.transform(stop, 2)
    assert arm["grid_stop_base_sell"] == 24
    fit = T._fitted(stop, arm)
    assert fit["grid_step_base_pips_sell"] < stop["grid_step_base_pips_sell"], "a x2 resolution arm must have a FINER base step than the control, got %s" % fit["grid_step_base_pips_sell"]
    assert T.deviation(stop, fit) <= T.DEVIATION_MAX
    tier3 = dict(BASE, grid_level3_base_sell=11, grid_level3_add_pips_base_sell=4)
    arm3 = T.transform(tier3, 2)
    assert arm3["grid_level3_base_sell"] == 22 and arm3["grid_level3_base_sell"] > arm3["grid_level2_start_base_sell"]
    assert arm3["grid_level3_add_pips_base_sell"] == 1                                   # growth divides by k squared, like the other two tiers
    fit3 = T._fitted(tier3, arm3)
    assert fit3["grid_step_base_pips_sell"] < tier3["grid_step_base_pips_sell"]
    assert T.deviation(tier3, fit3) <= T.DEVIATION_MAX


def test_t379_flatten_zeroes_the_tier_three_growth_too():
    import t379_resolution_sweep as T
    flat = T.flatten(dict(BASE, grid_level3_base_sell=11, grid_level3_add_pips_base_sell=4))
    assert flat["grid_add_pips_base_sell"] == 0 and flat["grid_level2_add_pips_base_sell"] == 0 and flat["grid_level3_add_pips_base_sell"] == 0


# --- A-F4: the selection half must not contain depth reached in the judging half --------------

H = 3600


def _curve(n, dips):
    """n hourly points, floating 0 except the (start, stop, value) dips; returns (hours, floating)."""
    import numpy as np
    h = np.arange(n, dtype="int64") * H
    flo = np.zeros(n)
    for a, b, v in dips:
        flo[a:b] = v
    return h, flo


def test_t417_a_straddling_episode_with_its_trough_in_the_judging_half_is_in_neither_half():
    """A-F4: -1 in half A then -500 in half B inside ONE episode, B also has its own -2. The first M4 gave A=500 (look-ahead into B) and B=2; now the straddler is purged from both."""
    import t417_floor_lottery as L
    h, flo = _curve(100, [(40, 46, -1.0), (46, 62, -500.0), (80, 83, -2.0)])             # split at 49.5: the episode 40..61 straddles, the -500 point is at index 46..61
    (ca, cb), split = L.half_floors(h, flo)
    assert split == (int(h[0]) + int(h[-1])) // 2
    assert ca["floor"] == 0.0 and ca["n_episodes"] == 0, ca                                # half A has no episode of its own: nothing from B leaks in
    assert cb["floor"] == pytest.approx(2.0), cb
    assert ca["straddling"] == 1 and cb["straddling"] == 1 and ca["straddling_depth"] == pytest.approx(500.0)


def test_t417_a_candidate_with_one_whole_window_episode_is_named_not_dropped_silently(monkeypatch):
    """A-F4 case 4: a single episode over both halves leaves both floors at 0; transfer_report used to drop such a candidate without a word, now it returns how many were dropped."""
    import t417_floor_lottery as L
    rows = []
    for i in range(5):                                                                        # five candidates with one own episode in each half
        h, flo = _curve(100, [(10, 14, -10.0 * (i + 1)), (70, 74, -7.0 * (i + 1) - 3.0 * (i % 2))])
        rows.append(("ok%d" % i, h, flo))
    h, flo = _curve(100, [(5, 95, -300.0)])                                                   # one episode that covers the split
    rows.append(("whole", h, flo))
    monkeypatch.setattr(L, "_pool_rows", lambda *a, **k: rows)
    kept, _sets, straddling, dropped = L.transfer_report()
    assert kept == 5 and dropped == 1 and straddling == 1, (kept, dropped, straddling)


def test_t417_transfer_splits_counts_every_candidate_once_and_names_the_dropped():
    """The midpoint verdict flipped three times on 02.10 with the definition of a half (one open basket across the middle decides the floor of every candidate), so the transfer is also
    read at several split points: every candidate is either in the table or counted as dropped, a candidate with one episode over the whole window is dropped at EVERY split."""
    import random
    import t417_floor_lottery as L
    rng = random.Random(5)
    rows = []
    for i in range(12):
        h, flo = _curve(300, [(20, 25, -rng.uniform(10, 100)), (250, 256, -rng.uniform(10, 100))])
        rows.append(("c%d" % i, h, flo))
    h, flo = _curve(300, [(5, 295, -50.0)])
    rows.append(("whole", h, flo))
    table = L.transfer_splits(rows, fracs=(0.4, 0.5, 0.6))
    assert len(table) == 3
    for _frac, _split, kept, dropped, cross, sig in table:
        assert kept == 12 and dropped == 1 and kept + dropped == len(rows)
        assert cross == 1                                                                    # the one purged episode of the 'whole' candidate
        assert set(sig) == {"max", "robust"}
    text = "\n".join(L.render_splits(table))
    assert text.count("\n") == 4 and "(мало" not in text                                     # two header lines and one row per split
    assert L.transfer_splits([], fracs=(0.5,)) == []


# --- D-F7: a file that merely mentions cardfile is not exempt from the blind-glob lint ----------

def test_cardfile_lint_sees_a_blind_glob_in_a_file_that_mentions_cardfile():
    import cardfile_lint as L
    blind = "from python_bridge.catalog import cardfile\nimport glob, os\nfor p in sorted(glob.glob(os.path.join(cat, '*.json'))):\n    pass\n"
    assert [x[0] for x in L.blind_globs(blind)] == [3]
    both = "import glob, os\nps = sorted(glob.glob(os.path.join(cat, '*.json'))) + sorted(glob.glob(os.path.join(cat, '*.json.gz')))\n"
    assert L.blind_globs(both) == []
    next_line = "import glob, os\npaths = sorted(glob.glob(os.path.join(cat, 'pool_*.json')))\npaths += sorted(glob.glob(os.path.join(cat, 'pool_*.json.gz')))\n"
    assert L.blind_globs(next_line) == []
    helper = "from python_bridge.catalog import cardfile\nps = cardfile.card_paths(cat)\n"
    assert L.blind_globs(helper) == []
    cert = "import glob, os\ncerts = glob.glob(os.path.join(d, '*.cert.json'))\n"
    assert L.blind_globs(cert) == []
    report = "import glob, os\nfor p in glob.glob(os.path.join(root, 'docs', 'reports', 'T274_sweep_*.json')):\n    pass\n"
    assert L.blind_globs(report) == []
    valve = "import glob, os\nn = len(glob.glob(os.path.join(p, '*.json')))  # cards:ok deliberate probe\n"
    assert L.blind_globs(valve) == []


def test_no_script_that_mentions_cardfile_still_enumerates_blind():
    import glob
    import io
    import cardfile_lint as L
    bad = []
    for p in sorted(glob.glob(os.path.join(ROOT, "scripts", "*.py"))):
        txt = io.open(p, encoding="utf-8", errors="replace").read()
        if "cardfile" in txt and "cards:ok" not in txt and os.path.basename(p) not in ("cardfile_lint.py", "catalog_gzip.py"):          # the file-level valve, as offenders() reads it
            for ln, src in L.blind_globs(txt):
                bad.append("%s:%d %s" % (os.path.basename(p), ln, src))
    assert not bad, "\n".join(bad)


# --- D-F1: a damaged .json.gz is a ValueError, not an EOFError / zlib.error that kills the driver -------

def _gz(tmp_path, name, payload=None, cut=0, flip=None):
    import gzip
    import json as _j
    data = gzip.compress(_j.dumps(payload or {"payload": {"metrics": {"net_profit": 1.0}}, "pad": "x" * 4000}).encode("utf-8"), mtime=0)
    if cut:
        data = data[:-cut]
    if flip is not None:
        b = bytearray(data)
        b[int(flip * (len(b) - 1))] ^= 0xFF                                             # flip is a fraction of the stream
        data = bytes(b)
    p = tmp_path / name
    p.write_bytes(data)
    return str(p)


def test_cardfile_read_json_turns_a_truncated_gz_into_a_value_error(tmp_path):
    from python_bridge.catalog import cardfile
    good = _gz(tmp_path, "good.json.gz")
    assert cardfile.read_json(good)["payload"]["metrics"]["net_profit"] == 1.0
    cut = _gz(tmp_path, "cut.json.gz", cut=40)
    with pytest.raises(cardfile.CardReadError) as e:
        cardfile.read_json(cut)
    assert isinstance(e.value, ValueError) and "cut.json.gz" in str(e.value)               # the lab's guards catch (OSError, ValueError), and the path is named
    with pytest.raises(cardfile.CardReadError):
        cardfile.read_bytes(cut)


def test_cardfile_read_json_never_lets_a_raw_zlib_error_or_eoferror_out(tmp_path):
    import zlib
    from python_bridge.catalog import cardfile
    for i, flip in enumerate((0.3, 0.5, 0.7, 0.85)):
        p = _gz(tmp_path, "flip%d.json.gz" % i, flip=flip)
        try:
            cardfile.read_json(p)
        except (cardfile.CardReadError, OSError, ValueError):
            pass                                                                            # a bad CRC is BadGzipFile (an OSError), the rest is CardReadError
        except (EOFError, zlib.error) as e:                                                 # pragma: no cover - this is exactly the leak
            raise AssertionError("%s escaped the card reader raw: %r" % (type(e).__name__, e))


def test_a_lab_reader_that_guards_with_oserror_valueerror_skips_a_damaged_card(tmp_path):
    """t206_vol_prior-style loop: the damaged card is skipped, the good one is read."""
    from python_bridge.catalog import cardfile
    _gz(tmp_path, "a_good.json.gz")
    _gz(tmp_path, "b_cut.json.gz", cut=40)
    ok = []
    for p in cardfile.card_paths(str(tmp_path)):
        try:
            ok.append(cardfile.stem(p))
            cardfile.read_json(p)
        except (OSError, ValueError):
            ok.remove(cardfile.stem(p))
    assert ok == ["a_good"]


# --- item 5: tests that stayed green when the hunk they pin was reverted (dw-12 table) -----------------

def _side_doc_with_closed_hours():
    ep = [0, 3600, 7200, 10800, 14400]
    n = None
    return {"sides": {"long": {"hour_epoch": ep, "floating_close": [-10.0, n, n, -4.0, n], "margin_close": [5.0, n, n, 3.0, n]},
                      "short": {"hour_epoch": ep, "floating_close": [0.0, n, n, 1.0, n], "margin_close": [2.0, n, n, 0.0, n]}}, "cycles_raw": []}


def test_t522_leg_published_reads_a_closed_hour_as_zero_and_keeps_the_margin_of_the_current_builder():
    """A F10: leg_published had no pytest, only the self-test. The published reading is floating 0 on a closed hour; margin and cycles stay as the current builder makes them."""
    import t508_floor_levers as T
    import t522_terminal_carry as C
    doc = _side_doc_with_closed_hours()
    pub = C.leg_published(doc)["hours"]
    cur = T._leg(doc)["hours"]
    assert [h[1] for h in pub] == [-10.0, 0.0, 0.0, -3.0, 0.0], pub                       # the zero reading
    assert [h[1] for h in cur] == [-10.0, -10.0, -10.0, -3.0, -3.0], cur                  # the carry
    assert [h[2] for h in pub] == [h[2] for h in cur]                                      # margin is the current builder's in both


def test_t522_a_one_leg_mini_run_does_not_overwrite_the_corpus_rows(monkeypatch):
    """M24: the rows file is written only by a FULL run (no --symbols); a one-leg mini-run must leave logs/t522/rows.json alone."""
    import t522_terminal_carry as C
    saved = []
    monkeypatch.setattr(C, "collect_both", lambda syms, log=print: [])
    monkeypatch.setattr(C, "save_rows", lambda rows: saved.append(rows))
    monkeypatch.setattr(C, "render", lambda rows: "")
    assert C.main(["--run", "--symbols", "USDJPY"]) == 0
    assert saved == [], "a mini-run overwrote the corpus rows"
    assert C.main(["--run"]) == 0
    assert len(saved) == 1


def test_t517_published_flag_switches_every_cell_to_the_zero_reading_and_restores_the_builder(monkeypatch):
    """M25: --report --published must measure under the published reading (T._leg replaced for the call) and give the current builder back afterwards."""
    import t508_floor_levers as T
    import t517_depth_search as D
    orig = T._leg
    seen = {}

    def fake_report(path=None):
        seen["floating"] = [h[1] for h in T._leg(_side_doc_with_closed_hours())["hours"]]
        return "report"
    monkeypatch.setattr(D, "report", fake_report)
    assert D.main(["--report", "--published"]) == 0
    assert seen["floating"] == [-10.0, 0.0, 0.0, -3.0, 0.0], seen
    assert T._leg is orig
    assert D.main(["--report"]) == 0
    assert seen["floating"] == [-10.0, -10.0, -10.0, -3.0, -3.0], seen


def test_t514_skip_reason_names_mult_start_once_the_cap_binds(monkeypatch):
    """M3: tests/test_dw09_findings.py asserts only `is not None`, which the cap_binds branch also satisfies, so reverting the mult_start check kept it green."""
    import dataclasses
    import t514_lever_tournament as K
    from python_bridge.config import SupervisorConfig
    cfg = dataclasses.asdict(SupervisorConfig(symbol="EURUSD"))
    cfg.pop("symbol")
    arm = max(K.DEPTH, key=K.DEPTH.get)
    k = K.DEPTH[arm]
    monkeypatch.setattr(K, "cap_binds", lambda *a, **kw: True)
    for side in ("buy", "sell"):
        cfg["max_open_orders_base_" + side] = 10
        cfg["mult_start_base_" + side] = 10 - k + 1                                          # one above the lowered cap
    reason = K.skip_reason("EURUSD", "early", arm, cfg)
    assert reason is not None and "mult_start_base" in reason, reason
    for side in ("buy", "sell"):
        cfg["mult_start_base_" + side] = 10 - k                                              # exactly at the lowered cap: allowed
    assert K.skip_reason("EURUSD", "early", arm, cfg) is None


def test_t514_cap_binds_falls_back_to_the_own_window_when_there_is_no_common_run(monkeypatch):
    """M19: only the cycles' depths are read, so NoCommonRun (a pair whose own run began before the common start) must not stop the cell."""
    import t508_floor_levers as T
    import t514_lever_tournament as K
    monkeypatch.setattr(T, "era_docs", lambda sym, flag=True: ["docs"])

    def no_common(docs):
        raise T.NoCommonRun("no common window")
    monkeypatch.setattr(T, "_era_views", no_common)
    monkeypatch.setattr(T, "_era_pick", lambda docs: {"early": {"cycles_raw": [{"levels": 10, "direction": 1}]}})
    cfg = {"max_open_orders_base_buy": 10, "max_open_orders_base_sell": 10}
    assert K.cap_binds("X", "early", cfg, 1) is True
    assert K.cap_binds("X", "early", dict(cfg, max_open_orders_base_buy=12), 1) is False


def _cell(unjudged):
    return {"first_collapse": None, "deepest": 7, "unjudged": unjudged, "last_safe": None, "best": None, "rises_to_cliff": False}


def test_t517_d2_counts_only_judged_cells():
    """M15: an unjudged cell (the control ratio is not positive) is not 'no collapse'; it leaves both the numerator and the denominator of (d2) and is named."""
    import t517_depth_search as D
    sums = {"AAA": {"early": _cell(False), "mid": _cell(False)}, "BBB": {"early": _cell(True), "mid": _cell(False)}, "EURCAD": {"early": _cell(False)}}
    d2 = [x for x in D.judge(sums, {}) if "(d2)" in x][0]
    assert "early 2 из 2" in d2 and "mid 2 из 2" in d2, d2
    assert "BBB early" in d2


# --- item 5, the dw-07 plumbing: behaviour, not a regex over the source ------------------------------

def test_t182_scan_counts_a_card_stored_as_a_plain_and_gz_pair_once(tmp_path):
    """A leftover pair (the compressor died between its two steps): the plain twin wins and the card is one card; reverted it was counted twice."""
    import time
    import t182_integrity as T
    from python_bridge.catalog import cardfile
    card = {"test_runs": [{"metrics": {"net_profit_liquidation": 5.0, "trades": 3}}]}
    cardfile.write_json(str(tmp_path / "a.json"), card)
    cardfile.write_json(str(tmp_path / "a.json.gz"), card)
    cardfile.write_json(str(tmp_path / "b.json.gz"), card)
    res = T.scan(str(tmp_path), 0, time.time() + 3600)
    assert res["inside"][T.OK] + res["outside"][T.OK] == 2, res


def test_t204_main_enumerates_a_gz_only_catalog(tmp_path, monkeypatch, capsys):
    """Reverted, main() read the catalog with a blind glob and a gz-only V9 catalog came back as 'нет каталога'."""
    import t204_bucket_rank as T
    from python_bridge.catalog import cardfile
    d = tmp_path / "run_catalog" / "V9_EURUSD_CONS"
    d.mkdir(parents=True)
    cardfile.write_json(str(d / "c1.json.gz"), {"test_runs": [{"cycles": []}]})
    monkeypatch.setattr(T, "ROOT", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["t204", "--symbols", "EURUSD", "--out", str(tmp_path / "out.txt")])
    assert T.main() == 1                                                                     # nothing to judge: one card, no cycles
    out = capsys.readouterr().out
    assert "нет каталога" not in out and "карточек после фильтра 0" in out, out


def test_side_lot_paired_reads_gz_cards_and_scores_the_proxy(tmp_path, monkeypatch, capsys):
    """Reverted, the table read no gz card: 'прокси попал 0 из 0'. Here the buy side is free (income +50% at +4% floor) and the card-based proxy said buy."""
    import side_lot_sweep as S
    from python_bridge.catalog import cardfile
    d = tmp_path / "run_catalog" / "T4_SIDELOT_EURUSD_x2_d30000"
    d.mkdir(parents=True)

    def card(inc, fl):
        return {"payload": {"metrics": {"net_profit_liquidation": inc, "equity_max_drawdown": -fl}}}
    cardfile.write_json(str(d / "control.json.gz"), card(100.0, 50.0))
    cardfile.write_json(str(d / "sell_x2.json.gz"), card(90.0, 70.0))
    cardfile.write_json(str(d / "buy_x2.json.gz"), card(150.0, 52.0))
    monkeypatch.setattr(S, "ROOT", str(tmp_path))
    monkeypatch.setattr(S, "_deposit_of", lambda cat: 30000)
    S.paired()
    out = capsys.readouterr().out
    assert "прокси buy: попал" in out and "прокси попал 1 из 1" in out, out


def test_year_verify_merge_keeps_the_order_of_same_second_ticks_on_a_realistic_entry(tmp_path, monkeypatch):
    """C M13 / F5: the fixture of tests/test_dw05_year_verify_splice.py has 7 rows, and numpy sorts so few rows with a stable insertion sort, so reverting `kind="stable"` stayed green. On a
    second-floored entry of 18 000 ticks (4 per second) the default sort reorders ticks inside a second (3 478 inversions at this size), which scrambles the bid/ask sequence the engine reads."""
    import types
    from datetime import datetime
    import numpy as np
    import pandas as pd
    import python_bridge
    import year_verify_campaign as YV
    t0 = int(pd.Timestamp("2025-06-13 10:00:00").value // 1_000_000_000)
    secs = [s for s in range(5000) if s < 2000 or s >= 3000]                          # a hole of 1000 seconds in the middle
    times = np.repeat(np.array(secs, dtype="int64"), 4) + t0
    base = pd.DataFrame({"time": pd.to_datetime(times, unit="s").astype("datetime64[ns]"), "bid": 1.0 + np.arange(len(times)) * 1e-6})
    base["ask"] = base["bid"] + 0.0001
    path = str(tmp_path / "entry.parquet")
    base.to_parquet(path)
    span = pd.DataFrame({"time": pd.to_datetime([pd.Timestamp("2025-06-13 10:00:00") + pd.Timedelta(seconds=2500, milliseconds=500)]).astype("datetime64[ns]"), "bid": [1.5], "ask": [1.5001]})
    gap = {"start": str(pd.Timestamp("2025-06-13 10:00:00") + pd.Timedelta(seconds=1999)).replace(" ", "T"),
           "end": str(pd.Timestamp("2025-06-13 10:00:00") + pd.Timedelta(seconds=3000)).replace(" ", "T"), "duration_hours": 0.28}
    written = {}
    tc = YV.tick_cache
    monkeypatch.setattr(tc, "assemble_window", lambda *a, **k: None)
    monkeypatch.setattr(tc, "load_quality", lambda *a, **k: {"gaps": [dict(gap)]})
    monkeypatch.setattr(tc, "_cache_path", lambda *a, **k: path)
    monkeypatch.setattr(tc, "_write_entry_atomic", lambda p, df, *a, **k: written.setdefault("df", df))
    monkeypatch.setattr(tc, "mark_verified", lambda *a, **k: None)
    fake = types.ModuleType("python_bridge.mt5_feed")
    fake.fetch_ticks_range = lambda sym, lo, hi, **k: span.copy()
    monkeypatch.setitem(sys.modules, "python_bridge.mt5_feed", fake)
    monkeypatch.setattr(python_bridge, "mt5_feed", fake, raising=False)
    verdict, _detail = YV._review_window("EURUSD", datetime(2025, 6, 1), datetime(2025, 7, 1))
    got = written["df"]
    assert verdict == "verified" and len(got) == len(base) + 1, (verdict, len(got), len(base))
    own = got[got["bid"] < 1.4]                                                          # the base ticks (the spliced one has bid 1.5)
    tt = own["time"].values.astype("int64")
    bid = own["bid"].values
    same = tt[1:] == tt[:-1]
    assert not (np.diff(bid)[same] < 0).any(), "ticks of one second came out in another order: %d inversions" % int((np.diff(bid)[same] < 0).sum())


def test_t162_an_arm_with_a_missing_leg_gets_no_better_or_worse_verdict_line(tmp_path, monkeypatch):
    """C M20b: tests/test_dw06_judge_arith.py asserts the header 'ОТКАЗ' and the absence of one phrase, so a judge that still printed 'ЛУЧШЕ/НЕ ЛУЧШЕ базовой' over the common legs
    stayed green. The arm's own line must say that its leg set differs and carry no verdict word."""
    import contextlib
    import io
    import json
    import t162_gold_cbm_ladder as G

    def row(fold, arm, nl, wf, err=None):
        return {"fold": fold, "arm": arm, "error": err, "net_profit_liquidation": nl, "worst_floating": wf, "trades": 100, "hang": 0.0, "net_profit": nl, "wf_net_liq": None}
    rows = [row("fold0", "base", 500.0, -1000.0), row("fold9", "base", -200000.0, -900000.0), row("fold0", "cbm1", 400.0, -900.0), row("fold9", "cbm1", None, None, err="TimeoutError")]
    state = tmp_path / "runs.json"
    state.write_text(json.dumps(rows))
    monkeypatch.setattr(G, "STATE", str(state))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = G.judge()
    out = buf.getvalue()
    line = [ln for ln in out.splitlines() if ln.strip().startswith("cbm1") and "худшая нога" in ln][0]           # the verdict line, not the statistics row
    assert "ОТКАЗ (наборы ног разные)" in line, line
    assert "ЛУЧШЕ" not in line, line                                                       # 'НЕ ЛУЧШЕ' contains it too
    assert rc != 0


def test_t200_bankroll_fraction_ignores_a_row_tagged_with_another_mode_even_at_an_exact_deposit():
    """C M23: the old test's rows were excluded by their D alone (a joker base leg sits at 10000, off every planned deposit), so removing the mode check stayed green. A joker-tagged row at an
    EXACT planned deposit must still be no bankroll row."""
    import t200_leg_grid as T
    sym = sorted(T.FLOORS)[0]
    f = T.DEPOSIT_FRACTIONS[0]
    d = round(T.FLOORS[sym] * f)
    assert T.bankroll_fraction({"symbol": sym, "D": d, "mode": "joker"}) is None
    assert T.bankroll_fraction({"symbol": sym, "D": d, "mode": "bankroll"}) == f
    assert T.bankroll_fraction({"symbol": sym, "D": d}) == f                                # an older, untagged row counts at an exact planned deposit
    assert T.bankroll_fraction({"symbol": sym, "D": d + 1, "mode": "bankroll"}) is None


def test_t200_report_joker_does_not_take_a_bankroll_row_for_its_base(monkeypatch, capsys):
    """C M27: a bankroll-tagged base row (family cons, standard deposit, L=1, G=0) is not a joker base; with the mode filter reverted the joker report found a base in the bankroll rows."""
    import t200_leg_grid as T
    row = {"family": "cons", "mode": "bankroll", "D": T.DEPOSIT_STD, "L": 1.0, "G": 0.0, "symbol": "EURUSD", "window": ["2023-01-01", "2023-06-01"], "net_profit_liquidation": 100.0}
    monkeypatch.setattr(T, "_grid_rows", lambda: {"k": row})
    assert T.report_joker() == 2
    assert "базы (L=1, G=0) в сетке нет" in capsys.readouterr().out


# --- item 5, t180: a verification that compared nothing is a refusal, and the fold-champion resolver has a test ----------

def _t180_card():
    return {"config": {"lots_base_buy": 0.01, "lots_base_sell": 0.01, "max_lot_base_buy": 1.0, "max_lot_base_sell": 1.0},
            "test_runs": [{"net_profit_liquidation": 10.0, "equity_max_drawdown": -5.0, "trades": 3}]}


def test_t180_zero_lot_verify_compares_a_gz_card_and_refuses_when_it_compared_nothing(tmp_path, capsys):
    import t180_zero_lot_census as T
    from python_bridge.catalog import cardfile
    good = tmp_path / "good"
    good.mkdir()
    cardfile.write_json(str(good / "c1.json.gz"), _t180_card())
    assert T.verify(str(good), 5) == 0
    assert "на 1 карточках" in capsys.readouterr().out                                      # it really compared the gz card (reverted read_json: skipped, 0 compared)
    bad = tmp_path / "bad"
    bad.mkdir()
    p = _gz(bad, "c1.json.gz", cut=40)                                                      # damaged: nothing readable
    assert T.verify(str(bad), 5) == 2
    assert "ОТКАЗ" in capsys.readouterr().out


def test_t180_degenerate_verify_compares_a_gz_card_and_refuses_when_it_compared_nothing(tmp_path, monkeypatch, capsys):
    import t180_degenerate_census as T
    from python_bridge.catalog import cardfile
    cat = tmp_path / "CAT"
    (cat / "good").mkdir(parents=True)
    cardfile.write_json(str(cat / "good" / "c1.json.gz"), _t180_card())
    (cat / "bad").mkdir()
    _gz(cat / "bad", "c1.json.gz", cut=40)
    monkeypatch.setattr(T, "CAT", str(cat))
    assert T.verify("good", 5) == 0
    assert "на 1 карточках" in capsys.readouterr().out
    assert T.verify("bad", 5) == 2
    assert "ОТКАЗ" in capsys.readouterr().out


def test_t180_wf_fold_champions_resolves_the_fold_champion_in_a_gz_catalog_and_skips_its_cert(tmp_path):
    """The function had no test: the champion of a fold is is_top[0].run_id resolved in the fold's IS catalog; a .cert.json.gz twin must not be taken for the card."""
    import json
    import t180_zero_lot_census as T
    from python_bridge.catalog import cardfile
    root = tmp_path
    camp = root / "run_catalog" / "CAMP"
    camp.mkdir(parents=True)
    isdir = root / "run_catalog" / "CAMP_IS0"
    isdir.mkdir(parents=True)
    rid = "abcdef0123456789"
    (camp / "wf_state.json").write_text(json.dumps({"folds": {"fold0": {"is_top": [{"run_id": rid}], "catalog": "run_catalog/CAMP_IS0"}, "fold1": {"is_top": [], "catalog": "run_catalog/CAMP_IS0"}}}), encoding="utf-8")
    cardfile.write_json(str(isdir / ("c_%s_zz.json.gz" % rid[:8])), {"config": {"lots_base_buy": 0.02}})          # sorts AFTER its cert ("." < "_"), so a resolver that takes the first hit takes the cert
    cardfile.write_json(str(isdir / ("c_%s.cert.json.gz" % rid[:8])), {"cert": True})
    got = T.wf_fold_champions(str(root), "CAMP")
    assert [g[0] for g in got] == ["fold0"], got                                            # fold1 has no champion
    assert got[0][2] == {"lots_base_buy": 0.02}, got
    assert not got[0][1].endswith(".cert.json.gz"), got


def test_t508_year_cache_key_carries_the_reading():
    """A-F11: the memo of paired-year statistics had no reading in its key, so a process that swaps the reading (the T-524 driver, the t522/t517 --published pattern) got the first one back."""
    import t354_short_ladder as S
    import t508_floor_levers as T
    ep = [i * 3600 for i in range(0, 24 * 365)]                                              # one COMPLETE calendar year (1970): the only kind of slice paired_years takes
    n = None
    fl = [-10.0 if i < 8000 else n for i in range(len(ep))]                                  # the year ends on a closed hour: the carry sees the standing -10, the zero reading 0
    doc = {"symbol": "TST", "window": ["1970-01-01", "1971-01-01"], "tape": "t", "cycles_raw": [],
           "sides": {"long": {"hour_epoch": ep, "floating_close": fl, "margin_close": [1.0] * len(ep)}, "short": {"hour_epoch": ep, "floating_close": [0.0] * len(ep), "margin_close": [0.0] * len(ep)}}}
    T._YEAR_CACHE.clear()
    carry = T._year_stats(doc, ("long", "short"))
    keep = S.carry_floating
    S.carry_floating = lambda arr: [0.0 if v is None else float(v) for v in arr or []]
    try:
        zero = T._year_stats(doc, ("long", "short"))
    finally:
        S.carry_floating = keep
        T._YEAR_CACHE.clear()
    assert carry != zero, "the zero reading was served the carry numbers"


def test_t515_ts_parses_a_space_separator_like_the_t_separator():
    """B-L5: an unparseable life reads as 1e9 = 'not a leak'; a stamp with a space instead of T must parse."""
    import t515_exposure as X
    assert X._ts("2020-01-01 10:00:01") == X._ts("2020-01-01T10:00:01")
    assert X._ts("2020-01-01 10:00:01.250000000") == X._ts("2020-01-01T10:00:01.250000000")


def test_t514_verdict_does_not_count_a_nan_ratio_as_a_tie():
    import t514_lever_tournament as K
    nan = float("nan")
    assert K.verdict(nan, 1.0) is None and K.verdict(1.0, nan) is None and K.verdict(nan, nan) is None
    assert K.verdict(1.0, 1.0) == "tie" and K.verdict(1.0, 1.5) == "win" and K.verdict(1.5, 1.0) == "loss"
