# -*- coding: utf-8 -*-
"""T-547: the cheap form B of stage 1 of the T-528 campaign (scripts/t528_stage1_cheap.py).

The self-test of the script pins the judge, the stop rule and the step logic on synthetic tables; these tests take what a self-test cannot give - the module's constants as the PRE-REGISTERED numbers
(registry T-547, predict_1004s, written 04.10 21:24 before any run), the command-line routing (a chain step that calls the wrong function is a night lost), the mini-run on injected modules, the slice
context that must put the real functions back, and the files the interlock hashes. Nothing here starts a run, a worker or the farm.
"""
import contextlib
import io
import os
import sys
import types

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import t528_stage1_cheap as S                           # noqa: E402


def test_constants_are_the_preregistered_numbers():
    """The registry text (T-547 why/accept/predict_1004s) names these numbers; changing one here without changing the registry is a rule changed after the data - the test makes it loud."""
    assert S.PAIRS == ("USDCAD", "GBPCHF", "EURCAD", "NZDUSD", "EURUSD", "AUDCAD", "GBPNZD") and len(set(S.PAIRS)) == 7
    assert "USDJPY" not in S.PAIRS and "NZDCHF" not in S.PAIRS and "GBPCAD" not in S.PAIRS            # the pilot's pairs are not re-run
    assert (S.N, S.SEED, S.TP_FLOOR, S.WORKERS) == (100, 1004, 5, 2)
    assert (S.LAX_RHO, S.STOP_BELOW, S.MID_CAP, S.MIN_BOTH) == (0.2, 2, 4, 60)
    import rank_signal as RS
    assert (RS.RHO_MIN, RS.RATIO_MAX) == (0.4, 1.0)                                                       # "lawful" = rho > 0.4 and drift/spread < 1.0, as the registry says


def test_the_files_the_interlock_hashes_exist_and_the_identity_names_them():
    for rel in S.FILES:
        assert os.path.isfile(os.path.join(ROOT, rel)), rel                                               # a missing file would hash to '' on both sides and the interlock would never notice an edit
    ident = S.code_identity(ROOT)
    assert set(ident) == {os.path.basename(p) for p in S.FILES} | {"core"}
    assert all(v for v in ident.values()), ident
    assert S.code_identity(ROOT) == ident                                                                 # the same tree, the same identity


def _ns(**kw):
    base = {"_cands": lambda sym, source: {"chosen": ["champion", "f1", "f2", "f3"], "sym": sym},
            "farm_jobs": lambda c, pad=None: {"champion": {"c": 1}, "f1": {"c": 2}, "f2": {"c": 3}}}
    base.update(kw)
    return types.SimpleNamespace(**base)


def test_the_slice_cuts_only_the_named_pair_and_puts_the_real_functions_back():
    T = _ns()
    real_c, real_j = T._cands, T.farm_jobs
    with S._limited(T, "A", k=2, farm_k=1):
        assert T._cands("A", "fresh")["chosen"] == ["champion", "f1", "f2"]                                # the champion stays, the first k candidates follow
        assert T._cands("B", "fresh")["chosen"] == ["champion", "f1", "f2", "f3"]                          # another pair is untouched
        assert list(T.farm_jobs({})) == ["champion", "f1"]                                                 # the farm table: the champion first, then farm_k candidates
    assert T._cands is real_c and T.farm_jobs is real_j
    with pytest.raises(RuntimeError):
        with S._limited(T, "A", k=1):
            raise RuntimeError("boom")
    assert T._cands is real_c and T.farm_jobs is real_j                                                    # restored even when the body raises
    with S._limited(T, "A", farm_k=None, k=None):
        assert T._cands("A", "fresh")["chosen"] == ["champion", "f1", "f2", "f3"] and len(T.farm_jobs({})) == 3


def _mini_env(tmp_path, early, trades, champ_early, ours, ref, rc=(0, 0)):
    T = _ns(ours_yearly=lambda sym, names, cat: {"champion": ref}, FARM_CATALOG="pool-catalog")
    table = {"champion": {"early": {"yearly": champ_early}, "ours": {"yearly": ours.get("champion")}}}
    for nm, y in early.items():
        table[nm] = {"early": {"yearly": y, "trades": trades.get(nm, 500)}}
    for nm, y in ours.items():
        if nm != "champion":
            table.setdefault(nm, {})["ours"] = {"yearly": y}
    msgs = []
    seen = {}

    def runner():
        seen["local_cut"] = T._cands("A", "fresh")["chosen"]
        return rc[0]

    def farmer():
        seen["farm_jobs"] = list(T.farm_jobs({}))
        return rc[1]

    def reader():
        seen["read_cut"] = T._cands("A", "fresh")["chosen"]
        return table
    code = S.mini("A", 2, store=str(tmp_path), log=msgs.append, runner=runner, farmer=farmer, reader=reader, identity=lambda: {"x": "1"}, T=T, names=["f1", "f2"])
    return code, S._read(str(tmp_path / "mini.json")), msgs, seen


def test_mini_run_passes_on_a_real_looking_slice_and_records_the_identity(tmp_path):
    code, rec, msgs, seen = _mini_env(tmp_path, {"f1": 0.31, "f2": 0.12}, {}, 0.07, {"champion": 1.56, "f1": 0.4}, 1.56)
    assert code == 0 and rec["ok"] and rec["identity"] == {"x": "1"} and rec["pair"] == "A", (code, rec, msgs)
    assert seen["local_cut"] == ["champion", "f1", "f2"] and seen["farm_jobs"] == ["champion", "f1"], seen        # the real functions ran on the slice
    assert seen["read_cut"] == ["champion", "f1", "f2"], seen                                                     # and the metrics were read on the slice too: the mini-run stays seconds long however far the campaign is
    assert any("ПУТЬ СРАБОТАЛ" in m for m in msgs) and "ПУТЬ НЕ СРАБОТАЛ" not in " ".join(msgs)
    assert S.check_mini(str(tmp_path), identity=lambda: {"x": "1"}, log=lambda m: None) == 0                       # and the interlock opens on exactly that identity
    assert S.check_mini(str(tmp_path), identity=lambda: {"x": "2"}, log=lambda m: None) == 2


@pytest.mark.parametrize("early,champ,ours,ref,rc,why", [
    ({"f1": 0.07, "f2": 0.12}, 0.07, {"champion": 1.56, "f1": 0.4}, 1.56, (0, 0), "совпал с чемпионом"),          # the patch did not apply: a copy of the champion
    ({"f1": 0.31, "f2": 0.12}, 0.07, {"champion": 1.2, "f1": 0.4}, 1.56, (0, 0), "не воспроизводит"),             # the farm is not the farm of T-509
    ({"f1": 0.31, "f2": 0.12}, 0.07, {"champion": 1.56}, 1.56, (0, 0), "карточек меньше двух"),                     # the candidate's card never came back
    ({"f1": 0.31, "f2": 0.12}, 0.07, {"champion": 1.56, "f1": 0.4}, 1.56, (3, 0), "коды возврата"),                  # a worker failed although its documents look fine
    ({"f1": 0.31, "f2": 0.12}, 0.07, {"champion": 1.56, "f1": 0.4}, 1.56, (0, 2), "коды возврата"),
])
def test_mini_run_fails_loudly_and_closes_the_interlock(tmp_path, early, champ, ours, ref, rc, why):
    code, rec, msgs, _ = _mini_env(tmp_path, early, {}, champ, ours, ref, rc)
    assert code == 2 and not rec["ok"] and any(why in w for w in rec["why"]), rec
    assert any("ПУТЬ НЕ СРАБОТАЛ" in m for m in msgs)
    assert S.check_mini(str(tmp_path), identity=lambda: {"x": "1"}, log=lambda m: None) == 2                       # a failed mini-run never opens the chain


def test_an_edit_during_the_mini_run_is_not_vouched_for(tmp_path):
    """The identity is taken when the mini-run STARTS: a file edited while it runs means it ran on the old code, so the record is refused and the interlock stays shut."""
    ids = iter([{"x": "1"}, {"x": "2"}, {"x": "2"}])
    T = _ns(ours_yearly=lambda sym, names, cat: {"champion": 1.56}, FARM_CATALOG="pool-catalog")
    table = {"champion": {"early": {"yearly": 0.07}, "ours": {"yearly": 1.56}}, "f1": {"early": {"yearly": 0.3, "trades": 5}, "ours": {"yearly": 0.4}}, "f2": {"early": {"yearly": 0.2, "trades": 5}}}
    msgs = []
    code = S.mini("A", 2, store=str(tmp_path), log=msgs.append, runner=lambda: 0, farmer=lambda: 0, reader=lambda: table, identity=lambda: next(ids), T=T, names=["f1", "f2"])
    rec = S._read(str(tmp_path / "mini.json"))
    assert code == 2 and not rec["ok"] and rec["identity"] == {"x": "1"} and any("ВО ВРЕМЯ" in w for w in rec["why"]), rec
    assert S.check_mini(str(tmp_path), identity=lambda: {"x": "1"}, log=lambda m: None) == 2                        # a failed record never opens the chain, even for the identity it started on


def test_the_local_steps_are_heavy_by_the_gates_own_pattern():
    """scripts/heavy_gate.py holds the machine's one heavy slot for a process whose command line matches HEAVY_RE (a tNNN lab script with --one, --run, --run-b or --mini). The local steps are spelled
    '--run ERA' so that the driver itself - not only its short-lived children - holds the slot between cells; the light steps must NOT match, or the screen would wait behind itself."""
    import heavy_gate
    plans = S.chain_plans()

    def line(step):
        return " ".join(step["cmd"])
    heavy = [line(s) for p in plans.values() for s in p["then"] if s.get("heavy")]
    light = [line(s) for p in plans.values() for s in p["then"] if not s.get("heavy")]
    assert len(heavy) == 2 and all(heavy_gate.HEAVY_RE.search(h) for h in heavy), heavy
    assert not any(heavy_gate.HEAVY_RE.search(x) for x in light), light
    assert heavy_gate.HEAVY_RE.search("python -X utf8 scripts/t528_stage1_cheap.py --mini")                          # the mini-run of this driver holds the slot too


def test_every_flag_calls_its_own_step(monkeypatch):
    calls = []
    names = {"prepare": "prepare", "check_prepared": "check_prepared", "mini": "mini", "check_mini": "check_mini", "run_farm": "run_farm", "run_final": "run_final", "run_mid": "run_mid"}
    for attr in names:
        monkeypatch.setattr(S, attr, lambda *a, _n=attr, **k: calls.append(_n) or 0)
    monkeypatch.setattr(S, "run_local", lambda era, pairs, *a, **k: calls.append("run_local:" + era) or 0)
    monkeypatch.setattr(S, "run_screen", lambda pairs, wait_farm=False, **k: calls.append("run_screen:%s" % wait_farm) or 0)
    monkeypatch.setattr(S, "write_plans", lambda *a, **k: calls.append("write_plans") or [])
    for argv, want in ((["--prepare"], ["prepare"]), (["--check-prepared"], ["check_prepared"]), (["--mini"], ["mini"]), (["--check-mini"], ["check_mini"]),
                       (["--run", "early"], ["check_mini", "run_local:early"]), (["--farm"], ["check_mini", "run_farm"]),                      # a step that RUNS something re-checks the interlock first
                       (["--screen"], ["run_screen:False"]), (["--screen", "--wait-farm"], ["run_screen:True"]), (["--run", "mid"], ["check_mini", "run_mid"]),
                       (["--final"], ["run_final"]), (["--write-plans"], ["write_plans"])):
        calls.clear()
        assert S.main(argv) == 0 and calls == want, (argv, calls)
    calls.clear()
    monkeypatch.setattr(S, "status_data", lambda pairs: {"at": "t", "prepared": True, "mini": {"ok": True, "at": "t"}, "chains": {"local": "done", "farm": "done"}, "farm_done": True, "pairs": {}, "screen": None,
                                                        "mid_pairs": None, "final": False, "disk_free_gb": 10.0})
    with contextlib.redirect_stdout(io.StringIO()) as out:
        assert S.main(["--status", "--json"]) == 0
    assert '"farm_done": true' in out.getvalue()


def test_warm_up_overlaps_the_next_pair_and_is_joined_before_the_step_returns(tmp_path):
    """The metric cache of a pair is warmed in a thread WHILE the next pair's workers run (done in line it would idle them), and the step returns only when every warm-up is finished (the screen
    must start on a warm cache)."""
    import threading
    events, release, ran = [], threading.Event(), set()

    def runner(sym):
        events.append("run:" + sym)
        ran.add(sym)
        if sym == "B":
            release.set()                                                                                   # B's workers start while A's warm-up is still blocked
        return 0

    def warm(sym):
        if sym == "A":
            assert release.wait(10.0), "A's warm-up was run in line: it blocked the next pair's workers"
        events.append("warm:" + sym)
    prog = lambda sym: {"done": 4 if sym in ran else 0, "total": 4, "missing": [] if sym in ran else ["x"]}   # noqa: E731
    rc = S.run_local("early", ("A", "B"), runner=runner, progress=prog, warm=warm, log=lambda m: None, store=str(tmp_path), min_pair=1)
    assert rc == 0 and events[:2] == ["run:A", "run:B"] and sorted(events[2:]) == ["warm:A", "warm:B"], events      # both warm-ups are done at return


def test_a_failing_warm_up_is_logged_and_does_not_stop_the_step(tmp_path):
    msgs = []
    boom = lambda sym: (_ for _ in ()).throw(OSError("corrupt document"))                                  # noqa: E731
    rc = S.run_local("early", ("A",), runner=lambda s: 0, progress=lambda s: {"done": 4, "total": 4, "missing": []}, warm=boom, log=msgs.append, store=str(tmp_path), min_pair=1)
    assert rc == 0 and any("метрики не прогрелись" in m and "OSError" in m for m in msgs), msgs


def test_a_closed_interlock_stops_every_step_that_runs_something(monkeypatch):
    """After any edit of a file of the path (by any session, at any hour) the next step that would RUN something refuses - and nothing is launched."""
    calls = []
    monkeypatch.setattr(S, "check_mini", lambda *a, **k: 2)
    for attr in ("run_local", "run_farm", "run_mid"):
        monkeypatch.setattr(S, attr, lambda *a, _n=attr, **k: calls.append(_n) or 0)
    for argv in (["--run", "early"], ["--run", "mid"], ["--farm"]):
        assert S.main(argv) == 2, argv
    assert calls == []


def test_the_pair_list_flag_narrows_every_step(monkeypatch):
    seen = []
    monkeypatch.setattr(S, "check_mini", lambda *a, **k: 0)
    monkeypatch.setattr(S, "run_local", lambda era, pairs, *a, **k: seen.append(pairs) or 0)
    S.main(["--run", "early", "--pairs", "usdcad, gbpchf"])
    assert seen == [("USDCAD", "GBPCHF")]


def test_a_chain_step_that_fails_stops_the_plan_and_the_first_step_is_the_interlock():
    """The plans are what boot_recovery re-runs after a blackout: the first step of each is the interlock, the heavy local steps carry the gate flag, the screen waits for the farm."""
    plans = S.chain_plans()
    for job in (S.LOCAL_JOB, S.FARM_JOB):
        first = plans[job]["then"][0]
        assert first["cmd"][-1] == "--check-mini" and not first.get("heavy")
    assert [s["cmd"][-2:] if s["cmd"][-1] == "--wait-farm" else s["cmd"][-1:] for s in plans[S.LOCAL_JOB]["then"]][2] == ["--screen", "--wait-farm"]
    assert all("scripts/t528_stage1_cheap.py" in s["cmd"] for p in plans.values() for s in p["then"])
    import after_job                                                                                      # the plan shape that after_job reads: {"job", "then": [{"cmd", "name", "heavy"?}]}
    for p in plans.values():
        assert isinstance(p["job"], str) and all(isinstance(s["cmd"], list) and s["name"] for s in p["then"])
    assert hasattr(after_job, "run_plan")


def test_screen_report_reads_in_words_and_asciis_its_numbers():
    rows = [S.screen_pair("USDCAD", _table(0.6)), S.screen_pair("AUDCAD", _table(-0.6)), S.screen_pair("GBPNZD", {})]
    dec = S.decide(rows)
    text = S.render_screen(rows, dec, {"at": "2026-10-05T01:00:00", "failed": ["GBPNZD"]}, {"BAD": "OSError: x"})
    lines = text.splitlines()
    assert "ПРОИСХОЖДЕНИЕ" in lines[1] and "ВЕРДИКТ:" in text and "не судится" in text and "ГРАНИЦА КОРПУСА" in text
    assert "отказ у пар: GBPNZD" in text and "ОШИБКА BAD" in text
    for ch in text:
        assert ch == "\n" or ord(ch) < 128 or "Ѐ" <= ch <= "ӿ", repr(ch)                          # Russian words and ASCII only: no typographic minus, no plus-minus, no approx sign near a digit


def _prow(sym, lawful=False, lax=None, e08=0, judged=True):
    return {"symbol": sym, "judged": judged, "rho": 0.5 if lawful else 0.1, "lawful": lawful, "lax": lawful if lax is None else lax, "ge08": {"early": e08, "ours": 0}}


def _items(rows, finals=(), dur=None, failed=0):
    pr = S.judge_prediction(rows, S.decide(rows), list(finals), dur or {}, failed)
    return {item.split(" ")[0]: text for item, text in pr}, pr


def test_the_prediction_is_judged_at_its_edges():
    """predict_1004s numbers, edge by edge: a verdict that moves by one unit at the edge is a verdict nobody checked."""
    law3 = [_prow("USDCAD", True), _prow("GBPCHF", True), _prow("EURCAD", True), _prow("AUDCAD"), _prow("GBPNZD")]
    it, _ = _items(law3)
    assert "законных 3" in it["(а)"] and it["(а)"].count("СБЫЛОСЬ") == 1 and "СБЫЛОСЬ В РАЗБРОСЕ" not in it["(а)"] and "USDCAD законна" in it["(а)"] and "AUDCAD не законна" in it["(а)"]
    for k, word in ((1, "ПРОМАХ"), (2, "СБЫЛОСЬ В РАЗБРОСЕ"), (4, "СБЫЛОСЬ В РАЗБРОСЕ"), (5, "ПРОМАХ")):
        rows = [_prow("P%d" % i, i < k) for i in range(6)]
        assert word in _items(rows)[0]["(а)"], (k, _items(rows)[0]["(а)"])
    # (б) pairs below rho 0.2: two or three is the prediction
    for n_below, ok in ((1, False), (2, True), (3, True), (4, False)):
        rows = [_prow("L%d" % i, True) for i in range(2)] + [_prow("B%d" % i, False, lax=False) for i in range(n_below)]
        assert ("СБЫЛОСЬ" in _items(rows)[0]["(б)"]) is ok, (n_below, _items(rows)[0]["(б)"])
    # (в) the stop rule did not fire
    assert "ПРОМАХ" in _items([_prow("A", True), _prow("B")])[0]["(в)"] and "СБЫЛОСЬ" in _items([_prow("A", True), _prow("B", True)])[0]["(в)"]
    # (г) the early<->mid gate lets 1-2 of the pairs that reached mid through
    def fin(sym, lawful, mid08=0):
        return {"symbol": sym, "history_lawful": lawful, "ge08": {"early": 0, "mid": mid08, "ours": 0}}
    rows = law3
    for flags, ok in (((0, 0, 0), False), ((1, 0, 0), True), ((1, 1, 0), True), ((1, 1, 1), False)):
        finals = [fin(s, bool(f)) for s, f in zip(("USDCAD", "EURCAD", "GBPCHF"), flags)]
        txt = _items(rows, finals)[0]["(г)"]
        assert ("СБЫЛОСЬ" in txt) is ok, (flags, txt)
    assert "USDCAD да" in _items(rows, [fin("USDCAD", True)])[0]["(г)"] and "USDCAD не дошла" in _items(rows, [fin("EURCAD", False)])[0]["(г)"]
    # (д) money: nothing at 0.8 on mid; on early at most 15 settings in at most two pairs
    d = [(i, t) for i, t in _items(rows, [fin("USDCAD", True, mid08=1)])[1] if i.startswith("(д) на mid")]
    assert d and "ПРОМАХ" in d[0][1] and "СБЫЛОСЬ" in [t for i, t in _items(rows, [fin("USDCAD", True)])[1] if i.startswith("(д) на mid")][0]
    for e08, pairs, ok in ((15, 2, True), (16, 1, False), (3, 3, False), (0, 0, True)):
        rws = [_prow("P%d" % i, False, e08=(e08 // pairs if pairs else 0) + (e08 % pairs if i == 0 else 0)) for i in range(pairs)] + [_prow("Z", False)]
        e = [t for i, t in _items(rws)[1] if i.startswith("(д) на early")][0]
        assert ("СБЫЛОСЬ" in e) is ok, (e08, pairs, e)
    # (е) the clock and the farm failures, inclusive at the named edges
    for le, ok in ((12.9, False), (13.0, True), (21.0, True), (21.1, False)):
        assert ("early %.1f ч: СБЫЛОСЬ" % le in _items(rows, dur={"early_h": le, "farm_h": 12.0})[0]["(е)"]) is ok, le
    for fe, ok in ((7.9, False), (8.0, True), (16.0, True), (16.1, False)):
        assert ("ферма %.1f ч: СБЫЛОСЬ" % fe in _items(rows, dur={"early_h": 17.0, "farm_h": fe})[0]["(е)"]) is ok, fe
    for failed, ok in ((3, True), (4, False)):
        assert ("отказов фермы %d: СБЫЛОСЬ" % failed in _items(rows, dur={"early_h": 17.0, "farm_h": 12.0}, failed=failed)[0]["(е)"]) is ok, failed
    assert "не измерено" in _items(rows, dur={})[0]["(е)"]


def _table(rho_sign, n=80):
    up = [i / 10.0 for i in range(n)]
    ours = up if rho_sign > 0 else list(reversed(up))
    t = {}
    for i, (x, y) in enumerate(zip(up, ours)):
        t["f%d" % i] = {"early": {"yearly": x, "income": x, "floor": 10.0, "trades": 100}, "ours": {"yearly": y, "income": y, "floor": 10.0, "trades": 200}}
    return t


def test_screen_gives_up_waiting_for_a_farm_that_never_finishes(tmp_path):
    t, msgs = [0.0], []

    def sleep(s):
        t[0] += s
    with contextlib.redirect_stdout(io.StringIO()):
        rc = S.run_screen(("A",), wait_farm=True, metrics_of=lambda s: {}, log=msgs.append, store=str(tmp_path), sleep=sleep, clock=lambda: t[0], poll=100.0, max_wait=1000.0,
                          chain_state=lambda: "running", report=str(tmp_path / "r.txt"))
    assert rc == 0 and 1000.0 < t[0] <= 1100.0 and any("не закончила" in m for m in msgs), (t, msgs)               # waits past the limit by one poll at most, then judges what exists
    assert S._read(str(tmp_path / "screen.json"))["decision"]["verdict"] in ("stop", "incomplete")


def test_a_chain_relaunched_after_a_blackout_is_still_found_under_its_new_name(tmp_path):
    """detach_run.relaunch_markers renames a chain it re-launches (T547_farm -> T547_farm_r1 -> _r2) and removes the old marker: a lookup by the original name alone reads 'done' for a chain that is
    alive, and the screen would run on a half-built tape. The family lookup finds the live member; names that only look alike are not members."""
    import json
    d = str(tmp_path)
    alive_map = {}

    def alive(m):
        return alive_map.get(m.get("name"), False)

    def mk(name, live):
        with open(os.path.join(d, name + ".marker.json"), "w", encoding="utf-8") as f:
            json.dump({"name": name}, f)
        alive_map[name] = live
    assert S.family_state("T547_farm", d, alive) == "done"                                      # no marker at all: finished clean (or never started)
    mk("T547_farm_r1", True)
    assert S.family_state("T547_farm", d, alive) == "running" and S.farm_chain_state("T547_farm", d, alive) == "running"
    alive_map["T547_farm_r1"] = False
    assert S.family_state("T547_farm", d, alive) == "failed"                                    # the marker is there and no process is alive
    mk("T547_farm_r2", True)
    assert S.family_state("T547_farm", d, alive) == "running"                                   # any live member wins over a dead one
    alive_map["T547_farm_r2"] = False
    for look_alike in ("T547_farmer", "T547_farm_rX", "XT547_farm", "T547_farm_r1_r1"):
        mk(look_alike, True)                                                                    # alive, but not members of the family
    assert S.family_state("T547_farm", d, alive) == "failed"
    mk("T547_farm", True)                                                                       # the original name itself counts too
    assert S.family_state("T547_farm", d, alive) == "running"
    assert S.family_state("T547_local", d, alive) == "done"                                     # the other chain's family is not this one
    assert S.farm_chain_state("T547_farm", str(tmp_path / "nowhere"), alive) == "running"       # an unreadable marker dir: in doubt the chain is alive


def test_unknown_chain_state_counts_as_running(monkeypatch):
    """A screen that goes on too early reads a half-built tape; when the marker cannot be read the chain is assumed alive."""
    # 05.10: this test used to patch after_job.job_state, which farm_chain_state stopped calling when family_state arrived, so it passed only while the REAL farm chain
    # was running (the live marker said "running"); when the chain ended cleanly at 06:12 the real answer became "done" and the guard sweep went red. It now makes the
    # unreadable-marker case itself, whatever the live state is.
    monkeypatch.setattr(S, "family_state", lambda *a, **k: (_ for _ in ()).throw(OSError("marker dir")))
    assert S.farm_chain_state() == "running"


def test_the_status_of_a_cold_start_is_readable_without_any_files(tmp_path):
    d = S.status_data(("A",), store=str(tmp_path), progress_local=lambda s, e: {"done": 0}, progress_farm=lambda s: {"done": 0}, chain_state=lambda j: "done")
    assert d["prepared"] is False and d["mini"]["ok"] is None and d["screen"] is None and d["final"] is False
    text = S.render_status(d)
    assert "НЕТ" in text and "не было" in text and "ещё нет" in text


def test_ranking_valve_and_table_valve_are_in_the_source():
    """selection_audit and table_lint accept this file only because of these two comments; deleting one turns preflight red, this turns the test red first."""
    src = open(os.path.join(ROOT, "scripts", "t528_stage1_cheap.py"), encoding="utf-8").read()
    assert "table:ok" in src and "rank:ok" in src
    assert "доход" + "/пол" not in src                                                                    # the phrase table_lint hunts for is not printed
