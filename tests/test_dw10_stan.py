# -*- coding: utf-8 -*-
"""dw-10: seeded ROBUSTNESS tests of scripts/stan_channel.py (injection and spoofing belong to run dw-02).

Green on the current code. Everything that is red lives in tests/test_dw10_findings.py (with file:line).
The N-processes x M-appends test is the O_APPEND atomicity check; on Windows it is the real test (a red there is a finding).
"""
import json
import os
import random
import subprocess
import sys
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)

import stan_channel as sc  # noqa: E402

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)

CYR = "Запрос про бота робо аудкад "


@pytest.fixture()
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("NEVOD_STAN_CHANNEL_DIR", str(tmp_path / "box"))
    return tmp_path / "box"


def req_path():
    return sc._paths()[0]


def rep_path():
    return sc._paths()[1]


# ---------------------------------------------------------------- O_APPEND atomicity: N processes x M appends
CHILD = textwrap.dedent("""
    import os, sys, time, random
    sys.path.insert(0, {scripts!r})
    import stan_channel as sc
    k, m, go = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    rng = random.Random(1000 + k)
    while not os.path.exists(go):
        time.sleep(0.001)
    path = sc._paths()[0]
    for i in range(m):
        n = rng.choice([1, 10, 200, 1000, 1990])
        text = (("\\u0416\\u0436" * n)[:n]) + "|%d|%d" % (k, i)
        sc._append(path, {{"id": "p%d_%d" % (k, i), "k": k, "i": i, "text": text}})
""")


@pytest.mark.parametrize("n_proc,m_app", [(6, 150)])
def test_parallel_appends_exactly_n_times_m_valid_lines(box, tmp_path, n_proc, m_app):
    code = CHILD.format(scripts=os.path.join(ROOT, "scripts"))
    go = str(tmp_path / "GO")
    env = dict(os.environ, NEVOD_STAN_CHANNEL_DIR=str(box))
    box.mkdir(parents=True)
    procs = [subprocess.Popen([sys.executable, "-c", code, str(k), str(m_app), go], env=env) for k in range(n_proc)]
    open(go, "w").close()
    for p in procs:
        assert p.wait(timeout=120) == 0
    raw = open(req_path(), "rb").read()
    lines = [ln for ln in raw.split(b"\n") if ln.strip()]     # T-518: each record starts with its own newline, the blank lines between records are skipped by the reader
    assert raw.endswith(b"\n") and len(lines) == n_proc * m_app, (len(lines), n_proc * m_app)
    seen = set()
    for ln in lines:
        o = json.loads(ln.decode("utf-8"))                       # every line is whole, valid UTF-8 JSON
        assert o["text"].endswith("|%d|%d" % (o["k"], o["i"]))
        seen.add((o["k"], o["i"]))
    assert seen == {(k, i) for k in range(n_proc) for i in range(m_app)}
    assert len(sc._read(req_path())) == n_proc * m_app


# ---------------------------------------------------------------- hostile / damaged files: nothing fatal
def write_raw(path, blob):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(blob)


def test_torn_line_with_newline_is_skipped_neighbours_survive(box):
    good1 = json.dumps({"id": "A", "text": "one"}).encode() + b"\n"
    good2 = json.dumps({"id": "B", "text": "two"}).encode() + b"\n"
    write_raw(req_path(), good1 + b'{"id": "torn", "te\n' + good2 + b"\x00\x00\x00\n" + b"}{\n")
    assert [q["id"] for q in sc.pending()] == ["A", "B"]
    assert sc.status() == {"requests": 2, "replies": 0, "pending": 2}


def test_bom_at_start_of_file_is_tolerated(box):
    write_raw(req_path(), b"\xef\xbb\xbf" + json.dumps({"id": "A", "text": "x"}).encode() + b"\n")
    assert [q["id"] for q in sc.pending()] == ["A"]
    write_raw(rep_path(), b"\xef\xbb\xbf" + json.dumps({"id": "A", "final": True, "text": "y"}, ensure_ascii=False).encode() + b"\n")
    assert sc.pending() == []


def test_crlf_blank_lines_and_invalid_utf8(box):
    blob = b'{"id": "A", "text": "x"}\r\n\r\n   \n{"id": "B", "text": "y\xff\xfe"}\r\n'
    write_raw(req_path(), blob)
    ps = sc.pending()
    assert [q["id"] for q in ps] == ["A", "B"] and "�" in ps[1]["text"]


def test_huge_lines_do_not_break_readers(box):
    big_ok = json.dumps({"id": "BIG", "text": "z" * (6 * 1024 * 1024)}).encode() + b"\n"
    garbage = b"{" + b"q" * (6 * 1024 * 1024) + b"\n"
    tail = json.dumps({"id": "TAIL", "text": "t"}).encode() + b"\n"
    write_raw(req_path(), big_ok + garbage + tail)
    assert [q["id"] for q in sc.pending()] == ["BIG", "TAIL"]
    lines = []
    sc.watch(poll_s=0, out=lines.append, rounds=1)
    assert len(lines) == 2 and all(len(x) < 600 for x in lines), "watch must cut a huge text (400 chars) before printing"


def test_text_is_cut_and_controls_removed_on_submit(box):
    rid, why = sc.submit(CYR * 400 + "\x07\x1b[31m\x00")
    assert rid and why is None
    t = sc.pending()[0]["text"]
    assert len(t) <= sc.TEXT_MAX + len(" [...обрезано]") and t.endswith("[...обрезано]")
    assert not any(ord(c) < 0x20 and c != "\n" or ord(c) == 0x7f for c in t)          # T-518 replaced the _CTRL regex by one sanitizer; the property is unchanged
    assert sc.submit("   \x07\x00 ")[0] is None and sc.submit(None)[0] is None
    assert len(sc.pending()) == 1


def test_one_line_per_record_even_for_multiline_and_separator_text(box):
    sc.submit("line1\nline2\r\nline3 line4\u0085line5\x0bz\x0cz")
    sc.submit("second")
    raw = open(req_path(), "rb").read()
    # T-518: every record starts with its own newline (a torn tail cannot glue onto it), so the blank lines between records are expected and skipped by the reader
    assert len([ln for ln in raw.split(b"\n") if ln.strip()]) == 2, "embedded newlines must be JSON-escaped, one physical line per record"
    assert len(sc.pending()) == 2


def test_id_is_unique_under_a_tight_loop(box):
    ids = []
    for i in range(20):
        r, _ = sc.submit("q%d" % i)
        ids.append(r)
        sc.reply(r, "ok")
    assert len(set(ids)) == 20


# ---------------------------------------------------------------- MAX_OPEN
def test_max_open_sequential(box):
    ok = [sc.submit("q%d" % i)[0] for i in range(sc.MAX_OPEN + 10)]
    assert sum(1 for x in ok if x) == sc.MAX_OPEN and len(sc.pending()) == sc.MAX_OPEN
    rid, why = sc.submit("one more")
    assert rid is None and str(sc.MAX_OPEN) in why
    sc.reply(ok[0], "done")                                   # closing one frees exactly one slot
    assert sc.submit("fits")[0] and sc.submit("full again")[0] is None


def test_ack_does_not_free_a_slot_final_does(box):
    ids = [sc.submit("q%d" % i)[0] for i in range(sc.MAX_OPEN)]
    sc.reply(ids[0], "working", final=False)
    assert sc.submit("x")[0] is None
    sc.reply(ids[0], "done")
    assert sc.submit("x")[0] is not None


def test_ask_when_box_is_full_says_so_and_exits_zero(box):
    for i in range(sc.MAX_OPEN):
        sc.submit("q%d" % i)
    out = []
    assert sc.ask("late", wait_s=0, out=out.append) == 0 and "не принят" in out[0]
    assert len(sc.pending()) == sc.MAX_OPEN


# ---------------------------------------------------------------- replies
def test_reply_to_unknown_id_and_empty_text_refused(box):
    r, _ = sc.submit("q")
    assert sc.reply("nope", "x")[0] is False and sc.reply(r, " \x07 ")[0] is False
    assert sc.replies_of(r) == []


def test_reply_to_closed_request_is_recorded_and_harmless(box):
    r, _ = sc.submit("q")
    assert sc.reply(r, "first") == (True, None)
    assert sc.reply(r, "second") == (True, None)               # current behaviour: a late final reply is accepted, not refused
    assert [x["text"] for x in sc.replies_of(r)] == ["first", "second"]
    assert sc.pending() == [] and sc.status()["replies"] == 2
    out = []
    sc.get(r, out=out.append)
    assert len(out) == 2 and "first" in out[0] and "second" in out[1]


def test_ack_after_final_does_not_reopen(box):
    r, _ = sc.submit("q")
    sc.reply(r, "done")
    sc.reply(r, "still on it", final=False)
    assert sc.pending() == []


def test_hand_written_reply_without_final_field_does_not_close(box):
    """T-518 (dw-02 F05c) reversed the old behaviour this test first pinned: only a reply that says final=true closes a request."""
    r, _ = sc.submit("q")
    with open(rep_path(), "ab") as f:
        f.write(json.dumps({"id": r, "text": "by hand"}).encode() + b"\n")
    assert [q["id"] for q in sc.pending()] == [r]


def test_ask_returns_on_final_reply_arriving_during_the_wait(box):
    state = {"t": 0.0, "slept": 0}
    holder = {}

    def sleep(s):
        state["t"] += s
        state["slept"] += 1
        rid = sc.pending()[0]["id"]
        holder["rid"] = rid
        if state["slept"] == 1:
            sc.reply(rid, "работаю", final=False)
        if state["slept"] == 2:
            sc.reply(rid, "готово")
    out = []
    assert sc.ask("q", wait_s=100, poll_s=1, sleep=sleep, clock=lambda: state["t"], out=out.append) == 0
    assert state["slept"] == 2 and any("готово" in x for x in out) and any("работаю" in x for x in out)
    assert sc.pending() == []


def test_ask_timeout_keeps_request_and_names_the_id(box):
    t = {"t": 0.0}
    out = []
    sc.ask("q", wait_s=5, poll_s=2, sleep=lambda s: t.__setitem__("t", t["t"] + s), clock=lambda: t["t"], out=out.append)
    rid = sc.pending()[0]["id"]
    assert rid in out[-1] and len(sc.pending()) == 1


def test_get_unknown_and_open(box):
    r, _ = sc.submit("q")
    out = []
    sc.get(r, out=out.append)
    sc.get("zzz", out=out.append)
    assert "пока нет" in out[0] and "нет в ящике" in out[1]


# ---------------------------------------------------------------- watch: files vanishing under it
def test_watch_survives_file_removed_mid_watch(box):
    sc.submit("first")
    seen = []
    state = {"n": 0}

    def sleep(_s):
        state["n"] += 1
        if state["n"] == 1:
            os.remove(req_path())                              # removed between two polls
        if state["n"] == 2:
            sc.submit("after recreate")                        # and created again
    sc.watch(poll_s=0, sleep=sleep, out=seen.append, rounds=4)
    assert len(seen) == 2 and "first" in seen[0] and "after recreate" in seen[1]


def test_watch_survives_whole_directory_removed_and_replies_removed(box):
    import shutil
    r, _ = sc.submit("one")
    seen = []
    state = {"n": 0}

    def sleep(_s):
        state["n"] += 1
        if state["n"] == 1:
            shutil.rmtree(str(box))
        if state["n"] == 2:
            sc.submit("two")
    sc.watch(poll_s=0, sleep=sleep, out=seen.append, rounds=4)
    assert len(seen) == 2 and "one" in seen[0] and "two" in seen[1]
    assert sc.status()["pending"] == 1


def test_watch_announces_each_request_once_and_flushes(box):
    for i in range(3):
        sc.submit("q%d" % i)
    seen, flushed = [], []
    sc.watch(poll_s=0, out=seen.append, flush=lambda: flushed.append(1), rounds=3)
    assert len(seen) == 3 and len(flushed) == 3
    sc.submit("late")
    seen2 = []
    sc.watch(poll_s=0, out=seen2.append, rounds=2)
    assert len(seen2) == 4                                       # a NEW watcher re-announces the whole backlog (by design)


def test_watch_does_not_announce_answered_requests(box):
    a, _ = sc.submit("answered")
    sc.submit("open")
    sc.reply(a, "ok")
    seen = []
    sc.watch(poll_s=0, out=seen.append, rounds=1)
    assert len(seen) == 1 and "open" in seen[0]


def test_watch_collapses_newlines_in_announce_line(box):
    sc.submit("a\nb\nc")
    seen = []
    sc.watch(poll_s=0, out=seen.append, rounds=1)
    assert len(seen) == 1 and "\n" not in seen[0]


# ---------------------------------------------------------------- CLI
def test_cli_roundtrip(box, capsys):
    assert sc.main(["--ask", "hello", "--wait", "0"]) == 0
    rid = sc.pending()[0]["id"]
    assert sc.main(["--reply", rid, "ok", "--ack"]) == 0 and len(sc.pending()) == 1
    assert sc.main(["--reply", rid, "fin"]) == 0 and sc.pending() == []
    assert sc.main(["--reply", "bad_id", "x"]) == 1
    assert sc.main(["--status"]) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1]) == {"requests": 1, "replies": 2, "pending": 0}


def test_seeded_mixed_workload_keeps_pending_equal_to_model(box):
    rng = random.Random(2024)
    model_open, model_all = [], []
    for step in range(120):
        if rng.random() < 0.6:
            rid, _ = sc.submit("q%d" % step)
            if rid:
                model_open.append(rid)
                model_all.append(rid)
        elif model_open:
            rid = model_open.pop(rng.randrange(len(model_open)))
            if rng.random() < 0.3:
                sc.reply(rid, "ack", final=False)
                model_open.append(rid)
            else:
                sc.reply(rid, "fin")
        assert sorted(q["id"] for q in sc.pending()) == sorted(model_open)
        assert len(sc.pending()) <= sc.MAX_OPEN
