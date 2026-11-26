# -*- coding: utf-8 -*-
"""MAKE A .torrent OF A FOLDER, GENTLY: the tick-history caches are 50-60 GB each, the machine is busy with engine runs and downloads, and a torrent is IMMUTABLE.

WHY A SCRIPT AND NOT THE CLIENT'S "Create torrent" BUTTON (the qBittorrent on this machine has one). Three things the button does not give: (1) it hashes at full disk speed while engines read their parquet tapes and the
Dukascopy downloads write new months - here the read is capped (--rate-mbs) and the process runs at the lowest CPU and I/O priority; (2) a file that is being written (a *.fetching marker, a *.tmp, anything touched in the last
--quiet-minutes) must NOT be inside an immutable snapshot, or the seeder's own client flags a hash failure forever - such files are skipped and LISTED; (3) the hash of every piece is checked against the file's size and mtime after the
file was read, so the torrent can never describe data other than what was hashed. The folder keeps its own name as the torrent's root, so the colleague who saves the torrent to D:\\ gets D:\\<folder>\\... - the SAME hierarchy.

PRIVATE by default (BEP 27): no DHT, no peer exchange, no local discovery; peers come only from a tracker or are added by hand (qBittorrent: the torrent's Peers tab -> Add peers -> ip:port). Nothing here starts a client, opens a port or
uploads a byte: the output is the .torrent plus <out>.manifest.txt (every file, its size, and what was skipped) and <out>.info.json (info-hash, piece length, totals).

    python -X utf8 scripts/make_torrent.py --plan D:\\Nevod_tick_cache_duka_hist                      # what would go in, the total, an estimate of the hashing time (reads no file content)
    python -X utf8 scripts/make_torrent.py --build D:\\Nevod_tick_cache_duka_hist --out D:\\torrents\\Nevod_tick_cache_duka_hist.torrent --rate-mbs 50
    python -X utf8 scripts/make_torrent.py --self-test
"""
# table:ok - the tool lists files, it does not judge a lever
# netprofit:ok - no net profit is read
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import io
import json
import os
import sys
import tempfile
import time

DEFAULT_EXCLUDE = ("*.fetching", "*.tmp", "*.part", "*.partial", "*.lock", "Thumbs.db", "desktop.ini", "$RECYCLE.BIN", "System Volume Information", "__pycache__", ".git")
CHUNK = 4 * 1024 * 1024
MiB = 1024 * 1024


# ------------------------------------------------------------------ bencode (just what a torrent needs)

def bencode(x) -> bytes:
    if isinstance(x, bool):
        raise TypeError("bool is not bencodable")
    if isinstance(x, int):
        return b"i%de" % x
    if isinstance(x, str):
        x = x.encode("utf-8")
    if isinstance(x, (bytes, bytearray)):
        return b"%d:%s" % (len(x), bytes(x))
    if isinstance(x, (list, tuple)):
        return b"l" + b"".join(bencode(i) for i in x) + b"e"
    if isinstance(x, dict):
        items = sorted(((k.encode("utf-8") if isinstance(k, str) else k), v) for k, v in x.items())
        return b"d" + b"".join(bencode(k) + bencode(v) for k, v in items) + b"e"
    raise TypeError("cannot bencode %r" % type(x))


# ------------------------------------------------------------------ the file list

def skip_reason(name: str, path: str, quiet_s: float, now: float, exclude=DEFAULT_EXCLUDE):
    """Why a file or folder is left out (None = it goes in): an exclude pattern, a symlink, or a file touched within the quiet window (it may be mid-write)."""
    for pat in exclude:
        if fnmatch.fnmatch(name, pat):
            return "по шаблону %s" % pat
    if os.path.islink(path):
        return "символическая ссылка"
    if os.path.isfile(path) and quiet_s > 0:
        try:
            if now - os.path.getmtime(path) < quiet_s:
                return "изменён менее %d мин назад (может писаться)" % int(quiet_s / 60)
        except OSError:
            return "не читается"
    return None


def list_files(root: str, quiet_minutes: float = 30.0, exclude=DEFAULT_EXCLUDE, extra_exclude=(), now: float | None = None):
    """(files, skipped): files = [(relative path parts, size, mtime_ns)] sorted by path (so the same folder always gives the same torrent), skipped = [(relative path, reason)]. Zero-length files are skipped:
    several clients stumble on them and they carry no data."""
    now = time.time() if now is None else now
    pats = tuple(exclude) + tuple(extra_exclude)
    files, skipped = [], []
    root = os.path.abspath(root)
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError as e:
            skipped.append((os.path.relpath(d, root), "папка не читается: %s" % e))
            continue
        for e in entries:
            rel = os.path.relpath(e.path, root)
            why = skip_reason(e.name, e.path, quiet_minutes * 60.0, now, pats)
            if why:
                skipped.append((rel, why))
                continue
            if e.is_dir(follow_symlinks=False):
                stack.append(e.path)
                continue
            try:
                st = e.stat(follow_symlinks=False)
            except OSError as ex:
                skipped.append((rel, "не читается: %s" % ex))
                continue
            if st.st_size == 0:
                skipped.append((rel, "пустой файл"))
                continue
            files.append((tuple(rel.split(os.sep)), int(st.st_size), int(st.st_mtime_ns)))
    files.sort(key=lambda f: f[0])
    return files, skipped


def pick_piece_length(total: int) -> int:
    """A piece length that keeps the piece count near 4000-8000 (the .torrent stays small, resume stays fine-grained): 1 MiB up to 8 GB, then doubling to 16 MiB for ~120 GB."""
    pl = MiB
    while pl < 32 * MiB and total / pl > 8000:
        pl *= 2
    return pl


# ------------------------------------------------------------------ hashing, throttled

class Throttle:
    """Caps the read rate: after every chunk sleeps until the bytes read so far fit the allowed rate (a cap of 0 or None = no cap)."""

    def __init__(self, mbs: float | None, clock=time.monotonic, sleep=time.sleep):
        self.rate = (mbs or 0.0) * MiB
        self.clock, self.sleep = clock, sleep
        self.t0, self.n = clock(), 0

    def tick(self, nbytes: int) -> None:
        self.n += nbytes
        if self.rate > 0:
            ahead = self.n / self.rate - (self.clock() - self.t0)
            if ahead > 0:
                self.sleep(ahead)


def lower_priority() -> None:
    """Lowest CPU and I/O priority of THIS process (the engines and the downloads come first); best effort."""
    try:
        import psutil
        p = psutil.Process()
        p.nice(psutil.IDLE_PRIORITY_CLASS if os.name == "nt" else 19)
        try:
            p.ionice(psutil.IOPRIO_VERYLOW if os.name == "nt" else psutil.IOPRIO_CLASS_IDLE)
        except Exception:                                        # noqa: BLE001
            pass
    except Exception:                                            # noqa: BLE001
        pass


def hash_pieces(root: str, files: list, piece_length: int, throttle: Throttle | None = None, log=print, progress_bytes: int = 2 * 1024 * MiB) -> bytes:
    """The concatenated SHA1 of every piece over the files in order. Each file's size and mtime are checked AFTER it was read: a file that changed during the hashing aborts the build (the torrent must describe
    exactly what was hashed)."""
    out = []
    buf = hashlib.sha1()
    filled = 0
    done = 0
    next_report = progress_bytes
    total = sum(f[1] for f in files)
    t0 = time.time()
    for parts, size, mtime in files:
        path = os.path.join(root, *parts)
        read = 0
        with open(path, "rb") as f:
            while read < size:
                want = min(CHUNK, size - read, piece_length - filled)
                chunk = f.read(want)
                if not chunk:
                    raise RuntimeError("файл короче, чем при составлении списка: %s" % path)
                buf.update(chunk)
                filled += len(chunk)
                read += len(chunk)
                done += len(chunk)
                if filled == piece_length:
                    out.append(buf.digest())
                    buf, filled = hashlib.sha1(), 0
                if throttle is not None:
                    throttle.tick(len(chunk))
                if done >= next_report:
                    next_report += progress_bytes
                    el = time.time() - t0
                    log("[torrent] %.1f из %.1f ГБ (%.0f%%), %.0f МБ/с" % (done / 2**30, total / 2**30, 100.0 * done / total, done / MiB / max(el, 1e-9)))
        st = os.stat(path)
        if st.st_size != size or int(st.st_mtime_ns) != mtime:
            raise RuntimeError("файл изменился во время расчёта: %s (размер %d -> %d)" % (path, size, st.st_size))
    if filled:
        out.append(buf.digest())
    return b"".join(out)


def build(root: str, out_path: str, name: str | None = None, quiet_minutes: float = 30.0, rate_mbs: float | None = 50.0, piece_mib: int | None = None, private: bool = True,
          trackers=(), comment: str = "", extra_exclude=(), log=print, now: float | None = None) -> dict:
    """Builds the .torrent of the folder `root` (its basename is the torrent's root name unless `name` is given) and writes <out>.manifest.txt and <out>.info.json next to it. Returns the info dict (info_hash etc.)."""
    root = os.path.abspath(root)
    if name is not None and (name.strip() in ("", ".", "..") or any(c in name for c in "/\\") or os.path.isabs(name)):
        # the name is the folder a client creates for the download: a path or '..' makes some clients write outside the chosen folder (T-521, dw-10 F6)
        raise SystemExit("[torrent] --name %r: имя корня - один безопасный компонент, без '/', '\\\\', '..' и абсолютного пути" % name)
    files, skipped = list_files(root, quiet_minutes, extra_exclude=extra_exclude, now=now)
    if not files:
        raise SystemExit("[torrent] %s: нечего раздавать (файлов 0, пропущено %d)" % (root, len(skipped)))
    total = sum(f[1] for f in files)
    plen = (piece_mib * MiB) if piece_mib else pick_piece_length(total)
    log("[torrent] %s: %d файлов, %.1f ГБ, пропущено %d, кусок %d МиБ" % (root, len(files), total / 2**30, len(skipped), plen // MiB))
    pieces = hash_pieces(root, files, plen, Throttle(rate_mbs), log)
    info = {"name": name or os.path.basename(root), "piece length": plen, "pieces": pieces,
            "files": [{"length": size, "path": list(parts)} for parts, size, _m in files]}
    if private:
        info["private"] = 1
    meta = {"info": info, "created by": "nevod make_torrent.py", "creation date": int(time.time() if now is None else now)}
    tr = [t for t in trackers if t]
    if tr:
        meta["announce"] = tr[0]
        meta["announce-list"] = [[t] for t in tr]
    if comment:
        meta["comment"] = comment
    raw = bencode(meta)
    info_hash = hashlib.sha1(bencode(info)).hexdigest()
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    with open(out_path + ".tmp", "wb") as f:
        f.write(raw)
    os.replace(out_path + ".tmp", out_path)
    summary = {"torrent": os.path.abspath(out_path), "name": info["name"], "info_hash": info_hash, "files": len(files), "total_bytes": total, "piece_length": plen, "pieces": len(pieces) // 20,
               "private": bool(private), "skipped": len(skipped), "created": time.strftime("%Y-%m-%d %H:%M:%S"), "root": root}
    with io.open(out_path + ".info.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    with io.open(out_path + ".manifest.txt", "w", encoding="utf-8") as f:
        f.write("# %s  info-hash %s  %d файлов  %.2f ГБ\n" % (info["name"], info_hash, len(files), total / 2**30))
        for parts, size, _m in files:
            f.write("%12d  %s\n" % (size, "/".join(parts)))
        f.write("\n# ПРОПУЩЕНО (%d):\n" % len(skipped))
        for rel, why in skipped:
            f.write("%s  <- %s\n" % (rel, why))
    log("[torrent] готово: %s, info-hash %s, кусков %d" % (out_path, info_hash, len(pieces) // 20))
    return summary


def plan(root: str, quiet_minutes: float = 30.0, rate_mbs: float = 50.0, extra_exclude=(), log=print, now: float | None = None) -> dict:
    """What a build would take, WITHOUT reading file content: the files, their total, what is skipped and why, the piece length and a rough hashing time at the capped rate."""
    files, skipped = list_files(root, quiet_minutes, extra_exclude=extra_exclude, now=now)
    total = sum(f[1] for f in files)
    plen = pick_piece_length(total) if total else MiB
    eta = total / (rate_mbs * MiB) if rate_mbs else 0.0
    log("[torrent] %s: войдёт %d файлов, %.1f ГБ, кусок %d МиБ, кусков около %d; пропущено %d; расчёт при %.0f МБ/с около %.0f мин" % (
        os.path.abspath(root), len(files), total / 2**30, plen // MiB, (total + plen - 1) // plen if total else 0, len(skipped), rate_mbs, eta / 60.0))
    reasons = {}
    for _rel, why in skipped:
        key = why.split(" менее")[0] if why.startswith("изменён") else why
        reasons[key] = reasons.get(key, 0) + 1
    for k, v in sorted(reasons.items(), key=lambda kv: -kv[1]):
        log("[torrent]   пропущено %d: %s" % (v, k))
    return {"files": len(files), "total_bytes": total, "piece_length": plen, "skipped": len(skipped), "eta_s": eta}


# ------------------------------------------------------------------ self-test: an independent decoder and an independent piece check

def _bdecode(data: bytes):
    """A small independent bdecode for the test: (value, next index)."""
    def parse(i):
        c = data[i:i + 1]
        if c == b"i":
            j = data.index(b"e", i)
            return int(data[i + 1:j]), j + 1
        if c == b"l":
            i += 1
            out = []
            while data[i:i + 1] != b"e":
                v, i = parse(i)
                out.append(v)
            return out, i + 1
        if c == b"d":
            i += 1
            out = {}
            while data[i:i + 1] != b"e":
                k, i = parse(i)
                v, i = parse(i)
                out[k] = v
            return out, i + 1
        j = data.index(b":", i)
        n = int(data[i:j])
        return data[j + 1:j + 1 + n], j + 1 + n
    return parse(0)[0]


def self_test() -> int:
    # bencode: the spec's own examples
    assert bencode(42) == b"i42e" and bencode(b"spam") == b"4:spam" and bencode(["a", 1]) == b"l1:ai1ee" and bencode({"b": 2, "a": 1}) == b"d1:ai1e1:bi2ee"
    td = tempfile.mkdtemp(prefix="mktorrent_")
    root = os.path.join(td, "Cache")
    os.makedirs(os.path.join(root, "sub"))
    rs = __import__("random").Random(5)

    def write(rel, n, age_s=3600.0):
        p = os.path.join(root, *rel.split("/"))
        with open(p, "wb") as f:
            f.write(bytes(rs.getrandbits(8) for _ in range(n)))
        t = time.time() - age_s
        os.utime(p, (t, t))
        return p
    write("a.parquet", 70000)
    write("sub/b.parquet", 33000)
    write("sub/b.parquet.quality.json", 300)
    write("c.parquet", 1)
    write("x.fetching", 500)                                     # a marker of a running download
    write("fresh.parquet", 800, age_s=5.0)                       # touched seconds ago: may be mid-write
    open(os.path.join(root, "empty.bin"), "wb").close()
    files, skipped = list_files(root, quiet_minutes=30.0)
    got = ["/".join(f[0]) for f in files]
    assert got == ["a.parquet", "c.parquet", "sub/b.parquet", "sub/b.parquet.quality.json"], got
    why = dict(skipped)
    assert "x.fetching" in why and "fresh.parquet" in why and "empty.bin" in why and "изменён менее" in why["fresh.parquet"], why
    pl = plan(root, quiet_minutes=30.0, rate_mbs=50.0, log=lambda *_a: None)
    assert pl["files"] == 4 and pl["total_bytes"] == 70000 + 300 + 1 + 33000 and pl["skipped"] == 3
    # build with a tiny piece length so that pieces span the file boundaries, then check with the INDEPENDENT decoder
    out = os.path.join(td, "out", "cache.torrent")
    summ = build(root, out, piece_mib=None, rate_mbs=None, log=lambda *_a: None)
    assert summ["files"] == 4 and summ["private"] is True
    # piece length is chosen by size (1 MiB here); force a small one through hash_pieces for the spanning check
    plen = 16384
    pieces = hash_pieces(root, files, plen, None, log=lambda *_a: None)
    blob = b"".join(open(os.path.join(root, *f[0]), "rb").read() for f in files)
    exp = b"".join(hashlib.sha1(blob[i:i + plen]).digest() for i in range(0, len(blob), plen))
    assert pieces == exp and len(pieces) // 20 == (len(blob) + plen - 1) // plen
    meta = _bdecode(open(out, "rb").read())
    info = meta[b"info"]
    assert info[b"name"] == b"Cache" and info[b"private"] == 1 and [f[b"length"] for f in info[b"files"]] == [70000, 1, 33000, 300]
    assert [b"/".join(f[b"path"]).decode() for f in info[b"files"]] == got
    assert info[b"pieces"] == hash_pieces(root, files, info[b"piece length"], None, log=lambda *_a: None)
    # the info-hash is the sha1 of the info dict as written, and a second build of the same folder gives the same one
    assert summ["info_hash"] == hashlib.sha1(bencode(info)).hexdigest()
    s2 = build(root, os.path.join(td, "out", "cache2.torrent"), rate_mbs=None, log=lambda *_a: None)
    assert s2["info_hash"] == summ["info_hash"], "the same folder must give the same info-hash"
    man = open(out + ".manifest.txt", encoding="utf-8").read()
    assert "x.fetching" in man and "fresh.parquet" in man and "sub/b.parquet" in man
    # a file that changes while it is being hashed aborts the build
    p = os.path.join(root, "a.parquet")
    files2, _s = list_files(root, quiet_minutes=30.0)
    cnt = {"n": 0}

    class Boom(Throttle):
        def tick(self, nbytes):
            cnt["n"] += 1
            if cnt["n"] == 1:
                with open(p, "ab") as f:
                    f.write(b"!")
    try:
        hash_pieces(root, files2, 16384, Boom(None), log=lambda *_a: None)
        raise AssertionError("a file changed during hashing must abort")
    except RuntimeError as e:
        assert "изменился" in str(e) or "размер" in str(e), e
    # the throttle sleeps exactly as long as the rate demands
    slept = []
    clk = {"t": 0.0}
    th = Throttle(1.0, clock=lambda: clk["t"], sleep=lambda s: (slept.append(s), clk.__setitem__("t", clk["t"] + s)))
    th.tick(2 * MiB)
    assert abs(sum(slept) - 2.0) < 1e-9, slept
    # piece length by size
    assert pick_piece_length(10 * MiB) == MiB and pick_piece_length(120 * 1024 * MiB) == 16 * MiB and pick_piece_length(10 ** 15) == 32 * MiB
    print("make_torrent self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plan", metavar="FOLDER")
    ap.add_argument("--build", metavar="FOLDER")
    ap.add_argument("--out")
    ap.add_argument("--name", help="the torrent's root name (default: the folder's own name = the same hierarchy)")
    ap.add_argument("--quiet-minutes", type=float, default=30.0)
    ap.add_argument("--rate-mbs", type=float, default=50.0, help="cap of the read rate, MB/s (0 = no cap)")
    ap.add_argument("--piece-mib", type=int)
    ap.add_argument("--public", action="store_true", help="NOT private: DHT and peer exchange allowed (anyone with the info-hash can fetch)")
    ap.add_argument("--tracker", action="append", default=[])
    ap.add_argument("--exclude", action="append", default=[], help="an extra fnmatch pattern on the file or folder name (repeatable)")
    ap.add_argument("--comment", default="")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        plan(a.plan, a.quiet_minutes, a.rate_mbs, a.exclude)
        return 0
    if a.build:
        if not a.out:
            raise SystemExit("--out is required with --build")
        lower_priority()
        build(a.build, a.out, a.name, a.quiet_minutes, a.rate_mbs or None, a.piece_mib, not a.public, a.tracker, a.comment, a.exclude)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
