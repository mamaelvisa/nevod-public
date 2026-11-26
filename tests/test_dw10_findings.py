# -*- coding: utf-8 -*-
"""dw-10 FINDINGS: tests that FAIL on the current code (checked 2026-10-02 on Linux, Python 3.11). Each is a defect report, not a weakened test.
Nothing here is wired to preflight: run `python -m pytest tests/test_dw10_findings.py` to see the reds.
Details, severity and how each was established: docs/reports/cloud_dw-10-tests-torrent-stan.md
"""
import json
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)

import make_torrent as mt  # noqa: E402
import stan_channel as sc  # noqa: E402

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)


@pytest.fixture()
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("NEVOD_STAN_CHANNEL_DIR", str(tmp_path / "box"))
    return tmp_path / "box"


def _raw(path, blob):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(blob)


def test_F1_torn_tail_without_newline_swallows_the_next_valid_request(box):
    """scripts/stan_channel.py:56-64 (_append) + :67-81 (_read). A crash mid-write leaves a line with no trailing newline; the NEXT append is glued to it
    ('{"id": "torn{"id": ...}') and _read drops the whole glued line. submit() returned an id, the request never shows in pending()/watch."""
    _raw(sc._paths()[0], b'{"id": "torn')
    rid, why = sc.submit("a valid request after the torn tail")
    assert rid and why is None
    assert [q["id"] for q in sc.pending()] == [rid], "an accepted request must be visible"


@pytest.mark.parametrize("bad", [b"[1, 2]\n", b"5\n", b'"text"\n', b"null\n", b"true\n"])
def test_F2_non_object_json_line_must_not_crash_readers(box, bad):
    """scripts/stan_channel.py:67-81 (_read appends any JSON value) -> :88-92 (pending: r.get / q.get). One line of valid JSON that is not an object makes
    pending(), ask(), watch(), status() raise AttributeError: the whole channel is down until somebody edits the file by hand."""
    sc.submit("ok")
    with open(sc._paths()[0], "ab") as f:
        f.write(bad)
    assert [q["text"] for q in sc.pending()] == ["ok"]


def test_F3_unhashable_id_in_replies_must_not_crash_pending(box):
    """scripts/stan_channel.py:91 (closed = {r.get('id') ...} puts an unhashable id into a set) -> TypeError. Same class as F2 for a replies line that is an object."""
    sc.submit("ok")
    with open(sc._paths()[1], "ab") as f:
        f.write(b'{"id": ["x"], "final": true}\n')
    assert len(sc.pending()) == 1


def test_F4_bom_in_the_middle_of_the_file_loses_that_record(box):
    """scripts/stan_channel.py:70 (utf-8-sig strips a BOM only at the START of the file). A Windows tool that appends with a BOM per write (PowerShell
    Add-Content/Out-File -Append -Encoding utf8 on 5.1) leaves U+FEFF at the head of a middle line; json.loads rejects it and the record is silently dropped."""
    a = json.dumps({"id": "A", "text": "x"}).encode() + b"\n"
    b = b"\xef\xbb\xbf" + json.dumps({"id": "B", "text": "y"}).encode() + b"\n"
    _raw(sc._paths()[0], a + b)
    assert [q["id"] for q in sc.pending()] == ["A", "B"]


def test_F5_max_open_is_a_check_then_append_race(box, monkeypatch):
    """scripts/stan_channel.py:104-107 (submit: len(pending()) >= MAX_OPEN, then _append, with no lock). The race window is widened here with a 20 ms pause
    after the check (deterministic); in production it is the time between two syscalls, so parallel secretary calls can overshoot the cap."""
    real_pending = sc.pending

    def slow_pending():
        r = real_pending()
        time.sleep(0.02)
        return r
    monkeypatch.setattr(sc, "pending", slow_pending)
    n = sc.MAX_OPEN + 20
    gate = threading.Barrier(n)

    def go(i):
        gate.wait()
        sc.submit("q%d" % i)
    ts = [threading.Thread(target=go, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    monkeypatch.setattr(sc, "pending", real_pending)
    assert len(sc.pending()) <= sc.MAX_OPEN, "accepted %d requests with MAX_OPEN=%d" % (len(sc.pending()), sc.MAX_OPEN)


@pytest.mark.parametrize("name", ["../evil", "/abs/path", "a/b", "a\\b"])
def test_F6_torrent_name_must_be_a_single_safe_component(tmp_path, name):
    """scripts/make_torrent.py:200 (info['name'] = name or basename) and :363-364 (--name is passed through unchecked). 'name' is the root folder a client
    creates; '../evil' or an absolute path makes some clients write outside the chosen download folder. Expected: SystemExit/ValueError, or sanitised."""
    root = tmp_path / "R"
    root.mkdir()
    (root / "f").write_bytes(b"1")
    os.utime(root / "f", (1, 1))
    out = tmp_path / "o.torrent"
    try:
        s = mt.build(str(root), str(out), name=name, rate_mbs=None, log=lambda *_a: None, now=2e9)
    except (SystemExit, ValueError):
        return
    assert s["name"] not in ("", ".", "..") and "/" not in s["name"] and "\\" not in s["name"], "torrent root name %r written as is" % s["name"]
