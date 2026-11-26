# -*- coding: utf-8 -*-
"""dw-10: seeded tests of scripts/make_torrent.py (the file a colleague downloads).

Independent oracle: a strict bdecoder and a hashlib piece check written HERE, not imported from the script.
Every test must be green on the current code; anything that is red lives in tests/test_dw10_findings.py.
"""
import hashlib
import json
import os
import random
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)

import make_torrent as mt  # noqa: E402

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)

MiB = 1024 * 1024
NOW = 2_000_000_000.0
OLD = NOW - 86400.0
NAMES = ["a.parquet", "b.bin", "данные.parquet", "Папка с пробелом", "EURUSD_2024-01.parquet",
         "x y z", "..." if os.name != "nt" else "...x", "a..b", "été.dat", "q"]        # Windows cannot create a name made of dots only: the tree builder would write into the parent


def quiet(*_a):
    return None


# ---------------------------------------------------------------- an independent, STRICT bdecoder
def bdecode(data: bytes):
    def parse(i):
        c = data[i:i + 1]
        if c == b"i":
            j = data.index(b"e", i)
            s = data[i + 1:j]
            assert s == b"0" or (s.lstrip(b"-")[:1] not in (b"0", b"") and s != b"-0"), "non-canonical integer %r" % s
            return int(s), j + 1
        if c == b"l":
            i += 1
            out = []
            while data[i:i + 1] != b"e":
                v, i = parse(i)
                out.append(v)
            return out, i + 1
        if c == b"d":
            i += 1
            out, last = {}, None
            while data[i:i + 1] != b"e":
                k, i = parse(i)
                assert isinstance(k, bytes), "dict key must be a string"
                assert last is None or k > last, "dict keys must be sorted and unique: %r after %r" % (k, last)
                last = k
                v, i = parse(i)
                out[k] = v
            return out, i + 1
        assert c.isdigit(), "bad token at %d: %r" % (i, c)
        j = data.index(b":", i)
        s = data[i:j]
        assert s == b"0" or not s.startswith(b"0"), "leading zero in length"
        n = int(s)
        assert j + 1 + n <= len(data), "string runs past the end"
        return data[j + 1:j + 1 + n], j + 1 + n

    v, end = parse(0)
    assert end == len(data), "trailing garbage after the top-level value"
    return v


def info_bytes(raw: bytes) -> bytes:
    """The exact bytes of the info dict as it sits inside the file (cut out by a walker, not re-encoded)."""
    def skip(j):
        c = raw[j:j + 1]
        if c in (b"d", b"l"):
            j += 1
            while raw[j:j + 1] != b"e":
                j = skip(j)
            return j + 1
        if c == b"i":
            return raw.index(b"e", j) + 1
        k = raw.index(b":", j)
        return k + 1 + int(raw[j:k])
    i = raw.index(b"4:info") + len(b"4:info")
    return raw[i:skip(i)]


def make_tree(base, rng, plen, nfiles=None, with_empty=True):
    """A random tree under base; returns {rel path (posix): bytes}. Sizes hit piece boundaries on purpose."""
    base.mkdir(parents=True, exist_ok=True)
    spec = {}
    n = nfiles if nfiles is not None else rng.randint(1, 12)
    sizes = [1, 2, plen - 1, plen, plen + 1, 2 * plen, 2 * plen + 1, 3 * plen - 1]
    if with_empty:
        sizes.append(0)
    for _ in range(n):
        parts = [rng.choice(NAMES) for _ in range(rng.randint(0, 3))]
        rel = "/".join(parts + [rng.choice(NAMES) + "_%d" % rng.randint(0, 999)])
        if any(rel == k or k.startswith(rel + "/") or rel.startswith(k + "/") for k in spec):
            continue
        size = rng.choice(sizes) if rng.random() < 0.7 else rng.randint(0, 3 * plen)
        data = bytes(rng.getrandbits(8) for _ in range(min(size, 64))) * (size // 64 + 1)
        spec[rel] = data[:size]
    for rel, data in spec.items():
        p = base.joinpath(*rel.split("/"))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        os.utime(p, (OLD, OLD))
    return spec


def expected_listing(spec):
    return sorted(k for k, v in spec.items() if len(v) > 0)


def oracle_pieces(spec, listing, plen):
    blob = b"".join(spec[k] for k in listing)
    return b"".join(hashlib.sha1(blob[i:i + plen]).digest() for i in range(0, len(blob), plen))


def touch_old(path):
    os.utime(path, (OLD, OLD))


# ---------------------------------------------------------------- bencode round trip
def _rand_value(rng, depth=0):
    r = rng.random()
    if depth > 3 or r < 0.35:
        return rng.choice([0, 1, -1, 7, 10 ** 12, -(10 ** 12), rng.randint(-10 ** 9, 10 ** 9)])
    if r < 0.6:
        return bytes(rng.getrandbits(8) for _ in range(rng.randint(0, 40)))
    if r < 0.7:
        return rng.choice(NAMES)
    if r < 0.85:
        return [_rand_value(rng, depth + 1) for _ in range(rng.randint(0, 4))]
    return {rng.choice(NAMES) + str(rng.randint(0, 99)): _rand_value(rng, depth + 1) for _ in range(rng.randint(0, 4))}


def _norm(v):
    if isinstance(v, str):
        return v.encode("utf-8")
    if isinstance(v, list):
        return [_norm(i) for i in v]
    if isinstance(v, dict):
        return {k.encode("utf-8"): _norm(x) for k, x in v.items()}
    return v


@pytest.mark.parametrize("seed", range(20))
def test_bencode_round_trip_with_independent_decoder(seed):
    v = _rand_value(random.Random(seed))
    assert bdecode(mt.bencode(v)) == _norm(v)


def test_bencode_rejects_bool_and_unknown_types():
    for bad in (True, False, 1.5, None, {1, 2}):
        with pytest.raises(TypeError):
            mt.bencode(bad)


def test_bencode_dict_keys_sorted_as_bytes():
    keys = list(bdecode(mt.bencode({"Ａ": 1, "é": 2, "b": 3, "B": 4})).keys())
    assert keys == [b"B", b"b", "é".encode(), "Ａ".encode()]


# ---------------------------------------------------------------- the piece-length rule
def test_piece_length_rule():
    f = mt.pick_piece_length
    assert f(0) == MiB and f(1) == MiB and f(8000 * MiB) == MiB
    assert f(8000 * MiB + 1) == 2 * MiB
    for total in [10 ** k for k in range(0, 16)] + [8000 * MiB * 2 ** j + d for j in range(0, 6) for d in (-1, 0, 1)]:
        pl = f(total)
        assert pl & (pl - 1) == 0 and MiB <= pl <= 32 * MiB, (total, pl)
        if pl < 32 * MiB:
            assert total / pl <= 8000, (total, pl)
        if pl > MiB:
            assert total / (pl // 2) > 8000, (total, pl)        # the SMALLEST power of two that fits
    assert f(120 * 1024 * MiB) == 16 * MiB and f(10 ** 15) == 32 * MiB
    seq = [f(t) for t in range(0, 600 * 1024 * MiB, 7 * 1024 * MiB)]
    assert seq == sorted(seq)


# ---------------------------------------------------------------- listing
@pytest.mark.parametrize("seed", range(8))
def test_list_files_matches_independent_walk(tmp_path, seed):
    spec = make_tree(tmp_path / "Root", random.Random(100 + seed), 4096)
    files, skipped = mt.list_files(str(tmp_path / "Root"), quiet_minutes=30.0, now=NOW)
    assert ["/".join(f[0]) for f in files] == expected_listing(spec)
    assert [f[1] for f in files] == [len(spec[k]) for k in expected_listing(spec)]
    assert sorted(r for r, _w in skipped) == sorted(k.replace("/", os.sep) for k, v in spec.items() if not v)


def test_skip_rules_with_injected_now(tmp_path):
    root = tmp_path / "R"
    root.mkdir()
    q = 30 * 60.0

    def put(name, age):
        p = root / name
        p.write_bytes(b"x" * 10)
        os.utime(p, (NOW - age, NOW - age))
    put("old.parquet", q + 1)
    put("edge.parquet", q)                                   # exactly the quiet window: `<` keeps it
    put("young.parquet", q - 1)
    put("future.parquet", -5)                                # clock skew: mtime ahead of now counts as too fresh
    put("m.fetching", 99999)
    put("w.tmp", 99999)
    put("keep.parquet.quality.json", 99999)
    put("Thumbs.db", 99999)
    (root / ".git").mkdir()
    (root / ".git" / "cfg").write_bytes(b"x")
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "m.pyc").write_bytes(b"x")
    files, skipped = mt.list_files(str(root), 30.0, now=NOW)
    got = {"/".join(f[0]) for f in files}
    why = dict(skipped)
    assert {"old.parquet", "edge.parquet", "keep.parquet.quality.json"} <= got
    assert not ({"young.parquet", "future.parquet", "m.fetching", "w.tmp", "Thumbs.db"} & got)
    assert {"young.parquet", "future.parquet", "m.fetching", ".git", "__pycache__"} <= set(why)
    assert not any(p.startswith((".git", "__pycache__")) for p in got)
    assert (".git" + os.sep + "cfg") not in why, "a pruned folder is listed once, not per file"
    files0, _s0 = mt.list_files(str(root), 0.0, now=NOW)       # a quiet window of 0 switches the age rule off, name rules stay
    g0 = {"/".join(f[0]) for f in files0}
    assert {"young.parquet", "future.parquet"} <= g0 and "m.fetching" not in g0


def test_extra_excludes_apply_to_files_and_folders(tmp_path):
    root = tmp_path / "R"
    (root / "keepdir").mkdir(parents=True)
    (root / "skipdir" / "deep").mkdir(parents=True)
    for rel in ("a.parquet", "b.csv", "keepdir/c.csv", "keepdir/d.parquet", "skipdir/deep/e.parquet"):
        p = root / rel
        p.write_bytes(b"1")
        touch_old(p)
    files, skipped = mt.list_files(str(root), 30.0, extra_exclude=("*.csv", "skipdir"), now=NOW)
    assert ["/".join(f[0]) for f in files] == ["a.parquet", "keepdir/d.parquet"]
    assert {r for r, _w in skipped} == {"b.csv", os.path.join("keepdir", "c.csv"), "skipdir"}


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlinks")
def test_symlinks_are_skipped_and_listed(tmp_path):
    root = tmp_path / "R"
    root.mkdir()
    (tmp_path / "outside.bin").write_bytes(b"secret")
    (root / "real.bin").write_bytes(b"1")
    touch_old(root / "real.bin")
    try:
        os.symlink(str(tmp_path / "outside.bin"), str(root / "link.bin"))
        os.symlink(str(tmp_path), str(root / "linkdir"))
    except OSError:
        pytest.skip("cannot symlink here")
    files, skipped = mt.list_files(str(root), 30.0, now=NOW)
    assert ["/".join(f[0]) for f in files] == ["real.bin"]
    assert {r for r, _w in skipped} == {"link.bin", "linkdir"}


# ---------------------------------------------------------------- hashing: pieces across file boundaries
@pytest.mark.parametrize("seed", range(10))
@pytest.mark.parametrize("plen", [7, 4096])
def test_pieces_equal_hashlib_over_concatenation(tmp_path, seed, plen):
    spec = make_tree(tmp_path / "R", random.Random(500 + seed), 4096 if plen > 100 else 20)
    files, _s = mt.list_files(str(tmp_path / "R"), 30.0, now=NOW)
    listing = ["/".join(f[0]) for f in files]
    assert listing == expected_listing(spec)
    got = mt.hash_pieces(str(tmp_path / "R"), files, plen, None, log=quiet)
    assert got == oracle_pieces(spec, listing, plen)
    assert len(got) == 20 * -(-sum(f[1] for f in files) // plen)


def test_hash_pieces_zero_length_entries_in_the_middle(tmp_path):
    root = tmp_path / "R"
    root.mkdir()
    data = {"a": b"A" * 100, "z0": b"", "b": b"B" * 50, "z1": b"", "z2": b"", "c": b"C" * 7}
    for k, v in data.items():
        (root / k).write_bytes(v)
        touch_old(root / k)
    entries = [((k,), len(v), int((root / k).stat().st_mtime_ns)) for k, v in data.items()]    # zero-length kept on purpose
    blob = b"".join(data.values())
    for plen in (1, 10, 100, 150, 157, 1000):
        exp = b"".join(hashlib.sha1(blob[i:i + plen]).digest() for i in range(0, len(blob), plen))
        assert mt.hash_pieces(str(root), entries, plen, None, log=quiet) == exp, plen


def test_hash_pieces_read_chunk_smaller_than_files(tmp_path, monkeypatch):
    monkeypatch.setattr(mt, "CHUNK", 13)                     # the 4 MiB read chunk, shrunk so the loop crosses it often
    rng = random.Random(9)
    root = tmp_path / "R"
    root.mkdir()
    blobs = [bytes(rng.getrandbits(8) for _ in range(n)) for n in (1, 13, 14, 26, 200, 5)]
    entries = []
    for i, b in enumerate(blobs):
        p = root / ("f%d" % i)
        p.write_bytes(b)
        touch_old(p)
        entries.append((("f%d" % i,), len(b), int(p.stat().st_mtime_ns)))
    blob = b"".join(blobs)
    for plen in (10, 13, 17, 64):
        exp = b"".join(hashlib.sha1(blob[i:i + plen]).digest() for i in range(0, len(blob), plen))
        assert mt.hash_pieces(str(root), entries, plen, None, log=quiet) == exp


class _Hook(mt.Throttle):
    """Runs `action` on the first tick, i.e. while the first file is being hashed."""

    def __init__(self, action):
        super().__init__(None)
        self.action, self.fired = action, False

    def tick(self, nbytes):
        if not self.fired:
            self.fired = True
            self.action()


def _two_files(tmp_path):
    root = tmp_path / "R"
    root.mkdir()
    for n in ("a", "b"):
        (root / n).write_bytes(n.encode() * 100)
        touch_old(root / n)
    files, _s = mt.list_files(str(root), 30.0, now=NOW)
    return root, files


def test_file_grown_during_hashing_aborts(tmp_path):
    root, files = _two_files(tmp_path)

    def grow():
        with open(root / "a", "ab") as f:
            f.write(b"!")
    with pytest.raises(RuntimeError):
        mt.hash_pieces(str(root), files, 16, _Hook(grow), log=quiet)


def test_file_rewritten_same_size_new_mtime_aborts(tmp_path):
    root, files = _two_files(tmp_path)

    def rewrite():
        (root / "a").write_bytes(b"Z" * 100)
        os.utime(root / "a", (OLD + 99, OLD + 99))
    with pytest.raises(RuntimeError):
        mt.hash_pieces(str(root), files, 16, _Hook(rewrite), log=quiet)


def test_file_truncated_during_hashing_aborts(tmp_path):
    root, files = _two_files(tmp_path)

    def cut():
        os.truncate(str(root / "a"), 10)
    with pytest.raises(RuntimeError):
        mt.hash_pieces(str(root), files, 7, _Hook(cut), log=quiet)


def test_changed_file_aborts_build_and_leaves_no_torrent(tmp_path, monkeypatch):
    root, _files = _two_files(tmp_path)
    out = tmp_path / "o" / "r.torrent"
    out.parent.mkdir()
    out.write_bytes(b"previous torrent")

    def grow_on_first_tick(self, nbytes):
        if not getattr(grow_on_first_tick, "done", False):
            grow_on_first_tick.done = True
            with open(root / "a", "ab") as f:
                f.write(b"!")
    monkeypatch.setattr(mt.Throttle, "tick", grow_on_first_tick)
    with pytest.raises(RuntimeError):
        mt.build(str(root), str(out), rate_mbs=None, log=quiet, now=NOW)
    assert out.read_bytes() == b"previous torrent", "an aborted build must not touch an existing .torrent"
    assert not os.path.exists(str(out) + ".tmp") and not os.path.exists(str(out) + ".info.json")


def test_throttle_sleeps_exactly_as_long_as_the_rate_demands():
    slept, clk = [], {"t": 0.0}
    th = mt.Throttle(1.0, clock=lambda: clk["t"], sleep=lambda s: (slept.append(s), clk.__setitem__("t", clk["t"] + s)))
    th.tick(2 * MiB)
    assert abs(sum(slept) - 2.0) < 1e-9
    th.tick(MiB)
    assert abs(sum(slept) - 3.0) < 1e-9
    slept.clear()
    free = mt.Throttle(None, clock=lambda: 0.0, sleep=slept.append)
    free.tick(10 * MiB)
    assert slept == []


# ---------------------------------------------------------------- build(): the .torrent as a colleague's client sees it
def build_it(root, out, **kw):
    kw.setdefault("rate_mbs", None)
    kw.setdefault("log", quiet)
    kw.setdefault("now", NOW)
    return mt.build(str(root), str(out), **kw)


@pytest.mark.parametrize("seed", range(4))
def test_build_full_roundtrip_piece_boundary_sizes(tmp_path, seed):
    rng = random.Random(900 + seed)
    root = tmp_path / ("Кэш тиков_%d" % seed)
    spec = make_tree(root, rng, MiB, nfiles=rng.randint(2, 4))
    for rel, data in (("а/б.bin", b"z" * (MiB - 1)), ("а/в.bin", b"y"), ("а/г.bin", b"w" * (MiB + 1))):
        spec[rel] = data
        p = root.joinpath(*rel.split("/"))
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(data)
        touch_old(p)
    out = tmp_path / "o" / "x.torrent"
    summ = build_it(root, out)
    raw = out.read_bytes()
    meta = bdecode(raw)
    info = meta[b"info"]
    listing = expected_listing(spec)
    assert [b"/".join(f[b"path"]).decode("utf-8") for f in info[b"files"]] == listing
    assert [f[b"length"] for f in info[b"files"]] == [len(spec[k]) for k in listing]
    plen = info[b"piece length"]
    assert plen == mt.pick_piece_length(sum(len(spec[k]) for k in listing)) == MiB
    assert info[b"pieces"] == oracle_pieces(spec, listing, plen)
    assert info[b"name"] == root.name.encode("utf-8") and info[b"private"] == 1
    assert meta[b"creation date"] == int(NOW)
    assert summ["info_hash"] == hashlib.sha1(info_bytes(raw)).hexdigest()
    assert summ["pieces"] == len(info[b"pieces"]) // 20 and summ["files"] == len(listing)


def test_info_hash_stable_across_builds_and_sensitive_to_content(tmp_path):
    root = tmp_path / "Cache"
    spec = make_tree(root, random.Random(77), 4096, nfiles=8, with_empty=False)
    a = build_it(root, tmp_path / "a.torrent", now=NOW)
    b = build_it(root, tmp_path / "b.torrent", now=NOW + 12345, comment="other", trackers=["http://t/announce"])
    assert a["info_hash"] == b["info_hash"], "creation date, comment and trackers are outside the info dict"
    victim = root.joinpath(*sorted(spec)[0].split("/"))
    raw = bytearray(victim.read_bytes())
    raw[len(raw) // 2] ^= 1
    victim.write_bytes(bytes(raw))
    touch_old(victim)
    c = build_it(root, tmp_path / "c.torrent")
    assert c["info_hash"] != a["info_hash"], "one flipped bit must change the info-hash"
    d = build_it(root, tmp_path / "d.torrent", private=False)
    assert d["info_hash"] != c["info_hash"], "BEP 27: the private flag is inside the info dict"


def test_private_flag(tmp_path):
    root = tmp_path / "R"
    root.mkdir()
    (root / "f").write_bytes(b"1")
    touch_old(root / "f")
    build_it(root, tmp_path / "p.torrent")
    build_it(root, tmp_path / "u.torrent", private=False)
    assert bdecode((tmp_path / "p.torrent").read_bytes())[b"info"][b"private"] == 1
    assert b"private" not in bdecode((tmp_path / "u.torrent").read_bytes())[b"info"]


def test_trackers_and_comment(tmp_path):
    root = tmp_path / "R"
    root.mkdir()
    (root / "f").write_bytes(b"1")
    touch_old(root / "f")
    build_it(root, tmp_path / "t.torrent", trackers=["http://a/x", "", "http://b/y"], comment="привет")
    m = bdecode((tmp_path / "t.torrent").read_bytes())
    assert m[b"announce"] == b"http://a/x" and m[b"announce-list"] == [[b"http://a/x"], [b"http://b/y"]]
    assert m[b"comment"] == "привет".encode()
    build_it(root, tmp_path / "n.torrent")
    m = bdecode((tmp_path / "n.torrent").read_bytes())
    assert b"announce" not in m and b"comment" not in m


@pytest.mark.parametrize("arg_style", ["abs", "trailing_slash", "dotdot", "relative_dot"])
def test_root_name_equals_folder_name(tmp_path, monkeypatch, arg_style):
    root = tmp_path / "Nevod_tick_cache_duka_hist"
    (root / "s").mkdir(parents=True)
    (root / "s" / "f").write_bytes(b"1")
    touch_old(root / "s" / "f")
    arg = {"abs": str(root), "trailing_slash": str(root) + os.sep, "dotdot": str(root / "s" / ".."), "relative_dot": "."}[arg_style]
    if arg_style == "relative_dot":
        monkeypatch.chdir(root)
    out = tmp_path / "o.torrent"
    summ = mt.build(arg, str(out), rate_mbs=None, log=quiet, now=NOW)
    assert bdecode(out.read_bytes())[b"info"][b"name"] == b"Nevod_tick_cache_duka_hist" and summ["name"] == "Nevod_tick_cache_duka_hist"


def test_name_override(tmp_path):
    root = tmp_path / "R"
    root.mkdir()
    (root / "f").write_bytes(b"1")
    touch_old(root / "f")
    build_it(root, tmp_path / "o.torrent", name="Other")
    assert bdecode((tmp_path / "o.torrent").read_bytes())[b"info"][b"name"] == b"Other"


@pytest.mark.parametrize("seed", range(6))
def test_no_absolute_or_dotdot_components(tmp_path, seed):
    root = tmp_path / "R"
    make_tree(root, random.Random(1300 + seed), 512, with_empty=False)
    dots = "..." if os.name != "nt" else "...x"                     # Windows cannot create a name made of dots only
    (root / dots).mkdir(exist_ok=True)
    (root / dots / "dots").write_bytes(b"1")
    touch_old(root / dots / "dots")
    out = tmp_path / "o.torrent"
    build_it(root, out)
    info = bdecode(out.read_bytes())[b"info"]
    assert info[b"name"] not in (b"", b".", b"..") and b"/" not in info[b"name"] and b"\\" not in info[b"name"]
    for f in info[b"files"]:
        assert f[b"path"], "empty path list"
        for comp in f[b"path"]:
            assert comp not in (b"", b".", b".."), f
            assert b"/" not in comp and b"\\" not in comp and b"\x00" not in comp, f
        assert not os.path.isabs(b"/".join(f[b"path"]).decode("utf-8"))


def test_build_outputs_manifest_and_info_json(tmp_path):
    root = tmp_path / "R"
    root.mkdir()
    (root / "a.parquet").write_bytes(b"1" * 5)
    (root / "x.fetching").write_bytes(b"1")
    (root / "empty").write_bytes(b"")
    for n in ("a.parquet", "x.fetching", "empty"):
        touch_old(root / n)
    out = tmp_path / "o" / "r.torrent"
    s = build_it(root, out)
    man = (tmp_path / "o" / "r.torrent.manifest.txt").read_text(encoding="utf-8")
    assert "a.parquet" in man and "x.fetching" in man and "empty" in man and "info-hash " + s["info_hash"] in man
    j = json.loads((tmp_path / "o" / "r.torrent.info.json").read_text(encoding="utf-8"))
    assert j["info_hash"] == s["info_hash"] and j["skipped"] == 2 and j["files"] == 1 and j["total_bytes"] == 5
    assert not (tmp_path / "o" / "r.torrent.tmp").exists()


def test_build_nothing_to_share_exits(tmp_path):
    root = tmp_path / "R"
    root.mkdir()
    (root / "empty").write_bytes(b"")
    (root / "m.fetching").write_bytes(b"1")
    with pytest.raises(SystemExit):
        build_it(root, tmp_path / "o.torrent")
    assert not (tmp_path / "o.torrent").exists()


def test_build_quiet_window_uses_injected_now(tmp_path):
    root = tmp_path / "R"
    root.mkdir()
    for n, age in (("old", 4000), ("young", 100)):
        (root / n).write_bytes(b"1")
        os.utime(root / n, (NOW - age, NOW - age))
    out = tmp_path / "o.torrent"
    build_it(root, out, quiet_minutes=30.0)
    assert [f[b"path"] for f in bdecode(out.read_bytes())[b"info"][b"files"]] == [[b"old"]]
    build_it(root, out, quiet_minutes=1.0)
    assert [f[b"path"] for f in bdecode(out.read_bytes())[b"info"][b"files"]] == [[b"old"], [b"young"]]
    with pytest.raises(SystemExit):
        build_it(root, tmp_path / "none.torrent", quiet_minutes=30.0, extra_exclude=("old",))


def test_plan_reads_no_content_and_agrees_with_build(tmp_path):
    root = tmp_path / "R"
    spec = make_tree(root, random.Random(3), 4096, nfiles=6)
    pl = mt.plan(str(root), 30.0, 50.0, log=quiet, now=NOW)
    s = build_it(root, tmp_path / "o.torrent")
    assert pl["files"] == s["files"] and pl["total_bytes"] == s["total_bytes"] == sum(len(v) for v in spec.values()) and pl["piece_length"] == s["piece_length"]
