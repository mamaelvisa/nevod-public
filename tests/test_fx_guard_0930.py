# -*- coding: utf-8 -*-
"""T-503 package A, part 2 (cloud brief fx-guard, 30.09): protection of the stand.

Each test was written BEFORE its fix and was red on the unchanged code (the red lines are in
docs/reports/cloud_fx-guard.md). All of them are hermetic: temp dirs, synthetic books and archives,
no terminal, no bot process, no network.

  item 1 - scripts/live_pause.py: pause() must not overwrite an operator's own stop.flag, and resume() must not
           start a bot the tool did not pause (rv-shared-3 H1);
  item 2 - scripts/bot_liveness.py: a dead bot whose OWN terminal did not answer must fall back to its snapshot and
           read as ABANDONED, not as 'did not start' (rv-drivers-1 r3, case a);
  item 4 - scripts/findings_rotate.py --verify must fail on a duplicated archive block id and on a block whose
           header sha1/bytes do not match its own body (verdicts_0930 rt-s08-01 4).
"""
import contextlib
import datetime as dt
import hashlib
import io
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import bot_liveness as BL  # noqa: E402
import findings_rotate as FR  # noqa: E402
import live_pause as LP  # noqa: E402

# guards three instruments (the pause tool, the liveness watchdog, the archive verifier): runs on every commit
pytestmark = pytest.mark.guard


# ------------------------------------------------------------------ item 1 ---
def _bots(tmp_path, n=2):
    out = []
    for i in range(n):
        sd = tmp_path / ("state_B%d" % i)
        sd.mkdir()
        out.append({"name": "B%d" % i, "config": str(tmp_path / ("b%d.json" % i)), "state_dir": str(sd),
                    "login": 67204755})
    return out


def _quiet(fn, *a, **k):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        res = fn(*a, **k)
    return res, buf.getvalue()


def test_pause_keeps_an_operator_flag_and_reports_the_bot(tmp_path):
    bots = _bots(tmp_path)
    op_flag = LP._flag(bots[0]["state_dir"])
    io.open(op_flag, "w", encoding="utf-8").write("operator's own stop - keep B0 down\n")
    rec = str(tmp_path / "rec.json")
    got, out = _quiet(LP.pause, bots, pids_of=lambda _b: {}, sleep=lambda s: None, record=rec)
    assert io.open(op_flag, encoding="utf-8").read().startswith("operator's own stop"), "operator flag overwritten"
    assert got["paused"] == ["B1"], got                           # B0 is not ours to pause
    assert LP._is_ours(LP._flag(bots[1]["state_dir"]))            # B1 (no flag) is still flagged by us
    assert "B0" in out and "не наш" in out, out                   # the skip is REPORTED, not silent


def test_resume_never_starts_a_bot_the_operator_stopped(tmp_path):
    bots = _bots(tmp_path, 1)
    flag = LP._flag(bots[0]["state_dir"])
    io.open(flag, "w", encoding="utf-8").write("operator's own stop - keep B0 down\n")
    rec = str(tmp_path / "rec.json")
    _quiet(LP.pause, bots, pids_of=lambda _b: {}, sleep=lambda s: None, record=rec)
    started = []
    with pytest.raises(SystemExit):
        _quiet(LP.resume, bots, pids_of=lambda _b: {"B0": 1} if started else {},
               run_recovery=lambda: started.append("B0"), sleep=lambda s: None, wait_s=0.5, record=rec)
    assert os.path.exists(flag) and not started


def test_resume_skips_a_recorded_bot_whose_flag_the_operator_replaced(tmp_path):
    # a record written by an older pause (or before the operator stepped in): B0 is in the record, but its flag is now
    # the operator's. Only B1, whose flag is ours, is resumed.
    bots = _bots(tmp_path)
    rec = str(tmp_path / "rec.json")
    _quiet(LP.pause, bots, pids_of=lambda _b: {}, sleep=lambda s: None, record=rec)
    assert LP._read_record(rec)["paused"] == ["B0", "B1"]
    op_flag = LP._flag(bots[0]["state_dir"])
    io.open(op_flag, "w", encoding="utf-8").write("operator: B0 stays down\n")
    got, out = _quiet(LP.resume, bots, pids_of=lambda _b: {"B1": 2}, run_recovery=lambda: None,
                      sleep=lambda s: None, wait_s=0.5, record=rec)
    assert got["resumed"] == ["B1"], got
    assert os.path.exists(op_flag) and io.open(op_flag, encoding="utf-8").read().startswith("operator")
    assert "B0" in out


def test_live_pause_self_test_still_green():
    assert _quiet(LP.self_test)[0] == 0


# ------------------------------------------------------------------ item 2 ---
NOW = dt.datetime(2026, 9, 30, 12, 0)


def _state(tmp_path, positions, pendings=0, magic=5):
    st = tmp_path / "state"
    st.mkdir(exist_ok=True)
    (st / "history.json").write_text(json.dumps(
        {"magic": magic, "dumped_at": NOW.timestamp() - 3600,
         "book": {"positions": [{}] * positions, "pendings": [{}] * pendings}}), encoding="utf-8")
    return str(st)


def test_dead_bot_whose_terminal_did_not_answer_reads_abandoned(tmp_path):
    # rv-drivers-1 r3 (a): the bot lives on terminal B (not running); terminal A answered with another bot's book.
    st = _state(tmp_path, 3)
    cfg = {"name": "b", "magic": 5, "state_dir": st, "symbol": "EURCAD", "terminal_path": r"<MT5_HOME>B\terminal64.exe"}
    books = {BL._term_key(r"<MT5_HOME>A\terminal64.exe"): {(9, "GBPJPY"): (1, 0)}}
    v = BL.judge(cfg, set(), {}, NOW, books=books)
    assert v["verdict"] == "БРОШЕНА" and v["positions"] == 3, v


def test_terminal_books_keys_by_terminal_path_and_skips_the_silent_one(tmp_path, monkeypatch):
    # terminal A answers, terminal B is not running: B must be ABSENT from the result, not merged into A's book
    a, b = tmp_path / "a.exe", tmp_path / "b.exe"
    a.write_bytes(b""), b.write_bytes(b"")

    class _P:
        def __init__(self, magic, symbol):
            self.magic, self.symbol = magic, symbol

    class _FakeMT5:
        def initialize(self, path):
            assert path == str(a), "a terminal that is not running was touched: %s" % path
            return True

        def positions_get(self):
            return [_P(9, "GBPJPY")]

        def orders_get(self):
            return []

        def shutdown(self):
            pass
    monkeypatch.setitem(sys.modules, "MetaTrader5", _FakeMT5())
    got = BL.terminal_books([str(a), str(b)], _cache={}, is_running=lambda p: [1] if p == str(a) else [])
    assert set(got) == {BL._term_key(str(a))}, got
    assert got[BL._term_key(str(a))] == {(9, "GBPJPY"): (1, 0)}


def test_own_terminal_answered_keeps_the_terminal_over_the_snapshot(tmp_path):
    # the live book still beats the snapshot when it IS this bot's terminal (the 14.09 behaviour, per terminal now)
    st = _state(tmp_path, 2, magic=771010)
    term = r"<MT5_HOME>A\terminal64.exe"
    cfg = {"name": "r", "magic": 771010, "state_dir": st, "symbol": "EURCAD", "terminal_path": term}
    closed = BL.judge(cfg, set(), {}, NOW, books={BL._term_key(term): {(771011, "AUDNZD"): (1, 0)}})
    assert closed["verdict"] != "БРОШЕНА", closed                  # operator closed it by hand: terminal says 0
    live = BL.judge(cfg, set(), {}, NOW, books={BL._term_key(term): {(771010, "EURCAD"): (4, 1)}})
    assert live["verdict"] == "БРОШЕНА" and live["positions"] == 4, live


def test_orphan_state_of_a_silent_terminal_keeps_its_snapshot(tmp_path):
    # an orphan state (no config) has no known terminal: a magic absent from the answered terminals is not 'flat'
    base = tmp_path / "live"
    base.mkdir()
    lost = base / "bot_state_lost"
    lost.mkdir()
    (lost / "history.json").write_text(json.dumps(
        {"magic": 771020, "dumped_at": 1.0, "book": {"positions": [{"t": 1}, {"t": 2}], "pendings": []}}),
        encoding="utf-8")
    orp = BL.orphan_states([], str(base / "bot_state_*"), books={BL._term_key(r"<MT5_HOME>A\t.exe"): {(9, "GBPJPY"): (1, 0)}})
    assert len(orp) == 1 and orp[0]["positions"] == 2, orp


def test_bot_liveness_self_test_still_green():
    assert _quiet(BL.self_test)[0] == 0


# ------------------------------------------------------------------ item 4 ---
def _block(fid, body, sha1=None, size=None):
    sha1 = sha1 or hashlib.sha1(body).hexdigest()
    size = len(body) if size is None else size
    return (FR._open_marker(fid, sha1, size, "2026-08-17").encode() + b"\n" + body
            + FR._close_marker(fid).encode() + b"\n")


def _stub(fid, body, rel="docs/findings_archive/2026-08.md"):
    return ("<!-- findings-stub id=%s to=%s sha1=%s bytes=%d -->\n"
            % (fid, rel, hashlib.sha1(body).hexdigest(), len(body))).encode()


@pytest.fixture()
def arch_repo(tmp_path, monkeypatch):
    (tmp_path / "docs" / "findings_archive").mkdir(parents=True)
    monkeypatch.setattr(FR, "ROOT", str(tmp_path))
    monkeypatch.setattr(FR, "FINDINGS", str(tmp_path / "docs" / "FINDINGS.md"))
    monkeypatch.setattr(FR, "ARCHIVE_ALLOWLIST", frozenset(), raising=False)
    return tmp_path


def _write_repo(repo, archive: bytes, stubs: bytes):
    (repo / "docs" / "FINDINGS.md").write_bytes(b"# FINDINGS\n\n## X\n\n" + stubs)
    (repo / "docs" / "findings_archive" / "2026-08.md").write_bytes(archive)


def _verify(repo):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = FR.main(["--verify"])
    return rc, buf.getvalue()


BODY_A = b"## A\n\nbody a, -1 and 2x3\n"
BODY_B = b"## B\n\nbody b\n"


def test_verify_green_on_a_clean_synthetic_archive(arch_repo):
    _write_repo(arch_repo, _block("f-a", BODY_A) + b"\n" + _block("f-b", BODY_B), _stub("f-a", BODY_A) + _stub("f-b", BODY_B))
    rc, out = _verify(arch_repo)
    assert rc == 0, out


def test_verify_fails_on_a_duplicated_block_id(arch_repo):
    # the real f-03694c1d shape: the same id opens two blocks with byte-identical bodies (here the 2nd header also lies)
    bad_header = hashlib.sha1(b"something else").hexdigest()
    arch = _block("f-a", BODY_A) + b"\n" + _block("f-a", BODY_A, sha1=bad_header, size=len(BODY_A) + 146)
    _write_repo(arch_repo, arch, _stub("f-a", BODY_A))
    rc, out = _verify(arch_repo)
    assert rc == 1, out
    assert "f-a" in out and "дважды" in out and "строки 1, 7" in out, out   # names the id and both lines


def test_verify_fails_on_a_header_that_does_not_match_its_body(arch_repo):
    # a single block, no duplicate, but its own header lies about sha1/bytes (a block no stub points at)
    arch = _block("f-a", BODY_A) + b"\n" + _block("f-orphan", BODY_B, sha1="0" * 40, size=999)
    _write_repo(arch_repo, arch, _stub("f-a", BODY_A))
    rc, out = _verify(arch_repo)
    assert rc == 1, out
    assert "f-orphan" in out and "строка 7" in out, out


def test_allowlisted_id_is_reported_but_does_not_fail(arch_repo, monkeypatch):
    monkeypatch.setattr(FR, "ARCHIVE_ALLOWLIST", frozenset({"f-a"}), raising=False)
    bad_header = hashlib.sha1(b"something else").hexdigest()
    arch = _block("f-a", BODY_A) + b"\n" + _block("f-a", BODY_A, sha1=bad_header, size=len(BODY_A) + 146)
    _write_repo(arch_repo, arch, _stub("f-a", BODY_A))
    rc, out = _verify(arch_repo)
    assert rc == 0, out
    assert "f-a" in out, out                                          # still visible, never silent


def test_real_archive_duplicate_is_the_only_allowlisted_case():
    # the one real case stays pinned to the allowlist and the allowlist holds nothing else
    assert FR.ARCHIVE_ALLOWLIST == frozenset({"f-03694c1d"})
    rc, out = _verify(None)
    assert rc == 0, out
    assert "f-03694c1d" in out, out
