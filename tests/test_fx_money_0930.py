# -*- coding: utf-8 -*-
"""T-503 package A, part 1 (money): seven defects of the shared lab instruments found by the
cloud review of 30.09 (docs/cloud/reports_wave2/cloud_rv-shared-1.md H1-H5,
cloud_rv-shared-4.md H3 and H10). Each test was run RED on the code of master 52ba8d1 and
GREEN after the fix; docs/reports/cloud_fx-money.md holds both output lines per item.

Hermetic: temp dirs, synthetic cards and a synthetic broker probe; no ticks, no farm, no MT5.
No python_bridge patch is needed by any test here.

    python -X utf8 -m pytest tests/test_fx_money_0930.py -q -p no:cacheprovider
"""
import importlib.util
import io
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)


def _load(name: str, alias: str):
    """A fresh copy of a script module, so module globals (PROFILE, ROOT...) never leak between tests."""
    spec = importlib.util.spec_from_file_location(alias, os.path.join(SCRIPTS, name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _flag(flags: list, name: str) -> str:
    return str(flags[flags.index(name) + 1])


def _probe(tmp_path, robo_so: float = 50.0, alfa_so: float = 81.0) -> str:
    """A synthetic docs/reports/broker_account_probe.json under tmp_path (the shape broker_terms reads)."""
    sym = {"EURUSD": {"margin_hedged": 50000.0, "contract_size": 100000.0}}
    d = {"accounts": {"67204755": {"margin_so_so": robo_so, "symbols": sym},
                      "2000125748": {"margin_so_so": alfa_so,
                                     "symbols": {"EURUSD": {"margin_hedged": 100000.0,
                                                            "contract_size": 100000.0}}}}}
    p = tmp_path / "docs" / "reports"
    p.mkdir(parents=True, exist_ok=True)
    (p / "broker_account_probe.json").write_text(json.dumps(d), encoding="utf-8")
    return str(tmp_path)


@pytest.fixture
def probe_root(tmp_path, monkeypatch):
    """broker_terms() reads the probe under t268_mutual_aid.ROOT: point it at a synthetic one."""
    import t268_mutual_aid as t268
    monkeypatch.setattr(t268, "ROOT", _probe(tmp_path))
    return tmp_path


# --- item 1: the book's stop-out, not a hard-coded 50 (rv-shared-1 H1) ----------------------

def test_item1_alfa_flags_carry_the_alfa_stop_out_81(probe_root):
    rm = _load("t215_realmoney", "rm_i1a")
    rm.set_profile("alfa")
    f = rm.flags_for("realmoney")
    assert _flag(f, "--account-leverage") == "40"
    assert float(_flag(f, "--stop-out-level-percent")) == 81.0, f


def test_item1_robo_and_cent_flags_carry_the_robo_stop_out_50(probe_root):
    rm = _load("t215_realmoney", "rm_i1b")
    for prof in ("robo", "cent"):
        rm.set_profile(prof)
        f = rm.flags_for("realmoney")
        assert float(_flag(f, "--stop-out-level-percent")) == 50.0, (prof, f)


def test_item1_the_stop_out_follows_the_probe_not_a_constant(tmp_path, monkeypatch):
    """A number that could only come from the probe: a robo book at 63% must print 63."""
    import t268_mutual_aid as t268
    monkeypatch.setattr(t268, "ROOT", _probe(tmp_path, robo_so=63.0))
    rm = _load("t215_realmoney", "rm_i1c")
    rm.set_profile("robo")
    assert float(_flag(rm.flags_for("realmoney"), "--stop-out-level-percent")) == 63.0


def test_item1_unknown_profile_and_missing_probe_refuse(tmp_path, monkeypatch):
    import t268_mutual_aid as t268
    rm = _load("t215_realmoney", "rm_i1d")
    monkeypatch.setattr(t268, "ROOT", _probe(tmp_path))
    rm.PROFILE = "robofast"                  # not a profile this driver knows a book for
    with pytest.raises(SystemExit) as e:
        rm.flags_for("realmoney")
    assert "robofast" in str(e.value)
    rm.set_profile("alfa")
    monkeypatch.setattr(t268, "ROOT", str(tmp_path / "nowhere"))
    with pytest.raises(SystemExit):
        rm.flags_for("realmoney")


def test_item1_t260_marathon_passes_its_profile(probe_root):
    t = _load("t260_daily_runner", "t260_i1")
    t.PROFILE = "alfa"
    g = t.flags()
    assert float(_flag(g, "--stop-out-level-percent")) == 81.0, g
    t.PROFILE = "robo"
    g = t.flags()
    assert float(_flag(g, "--stop-out-level-percent")) == 50.0, g


def test_item1_repo_probe_says_alfa_81():
    """The tracked probe in this clone (29.09, T-488) - the value the fix reads by default."""
    import t268_mutual_aid as t268
    assert t268.broker_terms("alfa", os.path.join(ROOT, "docs", "reports",
                                                  "broker_account_probe.json"))["stop_out"] == 81.0


# --- item 2: a missing pad is a refusal, not the free world (rv-shared-1 H2) ----------------

def _champ_tree(tmp_path, rm, manifest=None, raw: str = None):
    card = tmp_path / "champ.json"
    card.write_text(json.dumps({"config": {"symbol": "AUDCAD", "lots_base_buy": 0.01}}), encoding="utf-8")
    rm.ROOT = str(tmp_path)
    rm.champion_of = lambda sym, root=None: {"source": str(card), "run_id": "r1"}
    if manifest is not None or raw is not None:
        rm.set_profile("cent")
        cat = rm.catalog_dir("AUDCAD", "r1")
        os.makedirs(cat, exist_ok=True)
        io.open(os.path.join(cat, "manifest.json"), "w", encoding="utf-8").write(
            raw if raw is not None else json.dumps(manifest))
        rm.set_profile("alfa")


@pytest.mark.parametrize("book", ["cent", "alfa"])
def test_item2_book_pad_refuses_without_a_manifest(tmp_path, book):
    rm = _load("t215_realmoney", "rm_i2a_" + book)
    _champ_tree(tmp_path, rm)
    with pytest.raises(SystemExit) as e:
        rm.book_pad("AUDCAD", book)
    assert "AUDCAD" in str(e.value) and book in str(e.value)


def test_item2_champion_config_never_drops_the_pad_silently(tmp_path):
    rm = _load("t215_realmoney", "rm_i2b")
    _champ_tree(tmp_path, rm)
    with pytest.raises(SystemExit):
        rm.champion_config("AUDCAD", "cent")


@pytest.mark.parametrize("man,raw", [({"pad_pips": 0.0}, None), ({"symbol": "AUDCAD"}, None),
                                     (None, "{not json")])
def test_item2_zero_absent_or_unreadable_pad_refuses(tmp_path, man, raw):
    rm = _load("t215_realmoney", "rm_i2c")
    _champ_tree(tmp_path, rm, manifest=man, raw=raw)
    with pytest.raises(SystemExit):
        rm.book_pad("AUDCAD", "cent")


def test_item2_a_real_pad_still_travels_and_robo_is_the_slippage(tmp_path):
    rm = _load("t215_realmoney", "rm_i2d")
    _champ_tree(tmp_path, rm, manifest={"pad_pips": 1.5})
    assert rm.book_pad("AUDCAD", "cent") == 1.5
    assert rm.champion_config("AUDCAD", "cent")["spread_pad_pips"] == 1.5
    assert rm.PROFILE == "alfa"                       # the helper put the caller's profile back
    assert rm.champion_config("AUDCAD", "robo")["spread_pad_pips"] == rm.SLIPPAGE_PIPS


# --- item 3: resume by fingerprint, not by arm name (rv-shared-1 H3) ------------------------

def _row(rm, cat: str, pad: float) -> dict:
    return {"catalog": cat, "symbol": "EURUSD", "run_id": "x", "list": "T215", "source": "s",
            "pad": pad, "tape": 0.1, "alfa": 1.8, "deposit": 90000, "date_to": "2026-07-15",
            "arms": rm.arms_for({"symbol": "EURUSD", "lots_base_buy": 0.01}, pad=pad)}


def _fake_dispatch(calls: list):
    def dispatch(name, jobs, symbol, date_from, date_to, flags, cat, **kw):
        calls.append(sorted(jobs))
        for k in jobs:
            io.open(os.path.join(cat, k + ".json"), "w", encoding="utf-8").write(json.dumps(
                {"worker_flags": list(flags), "payload": {"metrics": {"net_profit_liquidation": 1.0}}}))
        return {k: {"ok": True} for k in jobs}, {}
    return dispatch


def test_item3_a_new_pad_recomputes_instead_of_resuming_into_the_old_card(tmp_path, probe_root):
    rm = _load("t215_realmoney", "rm_i3a")
    rm.set_profile("alfa")
    cat = str(tmp_path / "cat")
    calls = []
    rm.plan = lambda *a, **k: [_row(rm, cat, 0.3)]
    rm.run(["EURUSD"], 90000, 2, dispatch=_fake_dispatch(calls), prewarm=False)
    assert sorted(sum(calls, [])) == ["control", "realmoney"]
    calls.clear()
    rm.run(["EURUSD"], 90000, 2, dispatch=_fake_dispatch(calls), prewarm=False)
    assert calls == [], "same inputs: nothing to recompute"
    rm.plan = lambda *a, **k: [_row(rm, cat, 1.7)]       # the pad changed (new snapshot / tape)
    rm.run(["EURUSD"], 90000, 2, dispatch=_fake_dispatch(calls), prewarm=False)
    assert "realmoney" in sum(calls, []), "a card computed with pad 0.3 must not count as done for 1.7"
    man = json.load(io.open(os.path.join(cat, "manifest.json"), encoding="utf-8"))
    assert man["pad_pips"] == 1.7
    assert set(man["fingerprints"]) == {"control", "realmoney"}


def test_item3_a_card_without_a_fingerprint_is_refused(tmp_path, probe_root):
    rm = _load("t215_realmoney", "rm_i3b")
    rm.set_profile("alfa")
    cat = tmp_path / "cat"
    cat.mkdir()
    for arm in ("control", "realmoney"):                   # legacy cards: no manifest fingerprint
        (cat / (arm + ".json")).write_text("{}", encoding="utf-8")
    rm.plan = lambda *a, **k: [_row(rm, str(cat), 1.7)]
    calls = []
    with pytest.raises(SystemExit) as e:
        rm.run(["EURUSD"], 90000, 2, dispatch=_fake_dispatch(calls), prewarm=False)
    assert "--accept-unfingerprinted" in str(e.value) and "realmoney" in str(e.value)
    assert calls == []


def test_item3_accept_unfingerprinted_keeps_the_card_and_says_so(tmp_path, probe_root):
    rm = _load("t215_realmoney", "rm_i3c")
    rm.set_profile("alfa")
    cat = tmp_path / "cat"
    cat.mkdir()
    for arm in ("control", "realmoney"):
        (cat / (arm + ".json")).write_text("{}", encoding="utf-8")
    (cat / "manifest.json").write_text(json.dumps(
        {"pad_pips": 0.3, "arms": {"realmoney": {"spread_pad_pips": 0.3}}}), encoding="utf-8")
    rm.plan = lambda *a, **k: [_row(rm, str(cat), 1.7)]
    calls = []
    rm.run(["EURUSD"], 90000, 2, dispatch=_fake_dispatch(calls), prewarm=False,
           accept_unfingerprinted=True)
    assert calls == []
    man = json.load(io.open(str(cat / "manifest.json"), encoding="utf-8"))
    assert sorted(man["unfingerprinted"]) == ["control", "realmoney"]
    assert not (man.get("fingerprints") or {}).get("realmoney"), "no fingerprint is forged for an old card"
    assert man["arms"]["realmoney"]["spread_pad_pips"] == 0.3, "the old card keeps the config it was run with"


def test_item3_cli_flag_reaches_run(tmp_path, monkeypatch):
    rm = _load("t215_realmoney", "rm_i3d")
    seen = {}
    monkeypatch.setattr(rm, "ROOT", str(tmp_path))            # the study lock goes to tmp/logs
    monkeypatch.setattr(rm, "run", lambda *a, **k: seen.update(k) or 0)
    monkeypatch.setattr(sys, "argv", ["t215", "--symbols", "EURUSD", "--accept-unfingerprinted"])
    assert rm.main() == 0
    assert seen.get("accept_unfingerprinted") is True


# --- item 4: t260 --report reads the catalog of its profile and months (rv-shared-1 H4) -----

def _t260_report(tmp_path, monkeypatch, argv):
    t = _load("t260_daily_runner", "t260_i4")
    os.makedirs(os.path.join(str(tmp_path), "docs", "reports"), exist_ok=True)
    monkeypatch.setattr(t, "ROOT", str(tmp_path))
    seen = []
    monkeypatch.setattr(t, "rows", lambda sym, profile=None: seen.append(t.catalog_dir(sym, profile)) or [])
    monkeypatch.setattr(t, "warm_summary", lambda sym: {})
    monkeypatch.setattr(sys, "argv", ["t260"] + argv)
    assert t.main() == 0
    return t, seen


def test_item4_report_reads_the_cent_24_month_catalog(tmp_path, monkeypatch, capsys):
    t, seen = _t260_report(tmp_path, monkeypatch,
                           ["--symbol", "AUDCAD", "--report", "--profile", "cent", "--months", "24"])
    assert os.path.basename(seen[0]) == "T260_CENT_AUDCAD_M24"
    out = capsys.readouterr().out
    assert "окно 24 мес" in out
    rep = os.listdir(os.path.join(str(tmp_path), "docs", "reports"))
    assert rep == ["T260_daily_AUDCAD_cent_M24.txt"], rep


def test_item4_robo_12_keeps_the_old_report_name(tmp_path, monkeypatch):
    t, seen = _t260_report(tmp_path, monkeypatch, ["--symbol", "AUDCAD", "--report"])
    assert os.path.basename(seen[0]) == "T260_DAILY_AUDCAD"
    assert os.listdir(os.path.join(str(tmp_path), "docs", "reports")) == ["T260_daily_AUDCAD.txt"]


# --- item 5: a missing floor is "not measured", never 1.0 (rv-shared-1 H5) ------------------

def _cyc(p):
    return [{"closed": True, "close_time": "2026-07-01", "profit": p}]


def test_item5_missing_arm_floor_is_not_a_paired_win():
    vt = _load("verdict_table", "vt_i5a")
    ctrl = {"net_profit_liquidation": 5000.0, "equity_max_drawdown": -2000.0, "trades": 400}
    arm = {"net_profit_liquidation": 900.0, "trades": 380}          # floor not recorded
    txt = vt.render([("control", ctrl, _cyc(5000.0)), ("arm", arm, _cyc(900.0))], "2026-07-15", 90000.0)
    row = [ln for ln in txt.splitlines() if ln.startswith("arm")][0]
    assert "ВЫИГРАЛА" not in row, row
    assert "ПОЛ НЕ ИЗМЕРЕН" in row, row
    foot = [ln for ln in txt.splitlines() if ln.startswith("ПАРНЫЙ")][0]
    assert "выиграло в обеих крайностях 0" in foot and "из 0 рук" in foot, foot
    assert "пол не измерен у 1" in foot, foot


def test_item5_zero_or_missing_control_floor_takes_every_arm_out_of_the_count():
    vt = _load("verdict_table", "vt_i5b")
    ctrl = {"net_profit_liquidation": 5000.0, "equity_max_drawdown": 0.0, "trades": 400}
    arm = {"net_profit_liquidation": 900.0, "equity_max_drawdown": -100.0, "trades": 380}
    txt = vt.render([("control", ctrl, _cyc(5000.0)), ("arm", arm, _cyc(900.0))], "2026-07-15", 90000.0)
    assert "ВЫИГРАЛА" not in txt
    assert "ПОЛ НЕ ИЗМЕРЕН" in txt
    foot = [ln for ln in txt.splitlines() if ln.startswith("ПАРНЫЙ")][0]
    assert "из 0 рук" in foot and "пол не измерен у 1" in foot, foot


def test_item5_measured_floors_keep_the_old_verdict():
    vt = _load("verdict_table", "vt_i5c")
    ctrl = {"net_profit_liquidation": 5000.0, "equity_max_drawdown": -2000.0, "trades": 400}
    arm = {"net_profit_liquidation": 900.0, "equity_max_drawdown": -100.0, "trades": 380}
    txt = vt.render([("control", ctrl, _cyc(5000.0)), ("arm", arm, _cyc(900.0))], "2026-07-15", 90000.0)
    assert "ВЫИГРАЛА" in txt and "пол не измерен" not in txt.lower()


def test_item5_realmoney_summary_does_not_turn_a_missing_floor_into_1(tmp_path, monkeypatch):
    rm = _load("t215_realmoney", "rm_i5")
    import champion_judge as cj
    cat = tmp_path / "cat"
    cat.mkdir()
    ctrl = {"payload": {"metrics": {"net_profit_liquidation": 5000.0, "equity_max_drawdown": -2000.0,
                                    "trades": 400}, "cycles": _cyc(5000.0)}}
    arm = {"payload": {"metrics": {"net_profit_liquidation": 900.0, "trades": 380}, "cycles": _cyc(900.0)}}
    (cat / "control.json").write_text(json.dumps(ctrl), encoding="utf-8")
    (cat / "realmoney.json").write_text(json.dumps(arm), encoding="utf-8")
    (cat / "manifest.json").write_text(json.dumps({"pad_pips": 1.6, "tape_pips": 0.1, "alfa_pips": 1.4,
                                                       "date_to": "2026-07-15"}), encoding="utf-8")
    monkeypatch.setattr(rm, "catalog_dir", lambda sym, r: str(cat))
    monkeypatch.setattr(rm, "champion_of", lambda sym, root=None: {"run_id": "r", "list": "T215"})
    monkeypatch.setattr(cj, "judge_card", lambda card, symbol, profile="lab-4y", card_ref="": {
        "passed": True, "hard_fail": [], "warn": [], "criteria": {}})
    txt = rm.report(["EURUSD"], 90000, root=str(tmp_path), out=str(tmp_path / "r.txt"))
    row = [ln for ln in txt.split("СВОДКА ПО СИМВОЛАМ", 1)[1].splitlines() if ln.startswith("EURUSD")][0]
    assert "900.000" not in row, row                        # income/1.0 printed as a ratio
    assert "пол не измерен" in row, row


# --- item 6: the cost-book gate reads the pad wherever a card carries it (rv-shared-4 H3) ---

def _write_cards(d, cards):
    os.makedirs(d, exist_ok=True)
    for i, c in enumerate(cards):
        io.open(os.path.join(d, "d2022%04d.json" % i), "w", encoding="utf-8").write(json.dumps(c))


_READ = lambda p: json.load(io.open(p, encoding="utf-8"))           # noqa: E731


def test_item6_card_pad_reads_all_four_places():
    cc = _load("corpus_costs", "cc_i6a")
    assert cc.card_pad({"payload": {"spread_pad_pips": 0.3}}) == 0.3
    assert cc.card_pad({"spread_pad_pips": 0.4}) == 0.4
    assert cc.card_pad({"config": {"spread_pad_pips": 0.0}}) == 0.0
    assert cc.card_pad({"payload": {"config": {"spread_pad_pips": 1.2}}}) == 1.2
    assert cc.card_pad({"payload": {}}) is None


def test_item6_a_zero_spread_config_card_mixed_into_a_paid_catalog_refuses(tmp_path):
    cc = _load("corpus_costs", "cc_i6b")
    d = str(tmp_path / "mixed")
    paid = {"payload": {"spread_pad_pips": 0.3}}
    zero = {"config": {"spread_pad_pips": 0.0}}               # the cost-book format: NO SPREAD
    _write_cards(d, [paid] * 5 + [zero] * 3)
    with pytest.raises(cc.MixedCosts):
        cc.require_uniform([d], _READ)


def test_item6_payload_config_format_is_seen_too_and_a_uniform_catalog_passes(tmp_path):
    cc = _load("corpus_costs", "cc_i6c")
    d1, d2 = str(tmp_path / "a"), str(tmp_path / "b")
    _write_cards(d1, [{"payload": {"spread_pad_pips": 1.5}}] * 2 + [{"payload": {"config": {"spread_pad_pips": 0.0}}}])
    with pytest.raises(cc.MixedCosts):
        cc.require_uniform([d1], _READ)
    _write_cards(d2, [{"payload": {"spread_pad_pips": 1.5}}, {"spread_pad_pips": 1.5},
                      {"config": {"spread_pad_pips": 1.5}}])
    assert cc.require_uniform([d2], _READ) == {d2: 1.5}


# --- item 7: the passport tape must cover the window (rv-shared-4 H10) ----------------------

def _tape(tc, name):
    io.open(os.path.join(tc, name), "w").write("")
    io.open(os.path.join(tc, name + ".quality.json"), "w").write("{}")


def test_item7_a_74_day_chunk_is_refused_by_name(tmp_path):
    b = _load("t215_passport_batch", "pb_i7a")
    tc = str(tmp_path / "tick_cache")
    os.makedirs(tc)
    _tape(tc, "AUDUSD_2022-06-01_2022-08-13_s.parquet")
    with pytest.raises(SystemExit) as e:
        b.resolve_date_to("AUDUSD", root=str(tmp_path))
    assert "AUDUSD" in str(e.value) and "AUDUSD_2022-06-01_2022-08-13_s.parquet" in str(e.value)


def test_item7_a_tape_ending_before_the_window_is_refused(tmp_path):
    b = _load("t215_passport_batch", "pb_i7b")
    tc = str(tmp_path / "tick_cache")
    os.makedirs(tc)
    _tape(tc, "CADJPY_2021-01-01_2022-05-01_old.parquet")
    with pytest.raises(SystemExit):
        b.resolve_date_to("CADJPY", root=str(tmp_path))


def test_item7_near_full_and_full_tapes_still_pass(tmp_path):
    b = _load("t215_passport_batch", "pb_i7c")
    assert 0.9 < b.MIN_TAPE_COVERAGE < 1.0
    tc = str(tmp_path / "tick_cache")
    os.makedirs(tc)
    _tape(tc, "AUDNZD_2022-06-01_2026-07-13_abc.parquet")             # two days short: 99.9%
    assert b.resolve_date_to("AUDNZD", root=str(tmp_path)) == "2026-07-13"
    _tape(tc, "AUDUSD_2022-01-01_2026-07-28_w.parquet")
    _tape(tc, "AUDUSD_2022-06-01_2022-08-13_s.parquet")
    assert b.resolve_date_to("AUDUSD", root=str(tmp_path)) == "2026-07-15"
    assert b.resolve_date_to("XXXYYY", root=str(tmp_path)) == "2026-07-15"   # no tape: the wish, as before
