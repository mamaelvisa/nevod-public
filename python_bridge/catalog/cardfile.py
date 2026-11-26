# -*- coding: utf-8 -*-
"""Card files: plain ``*.json`` or gzip-compressed ``*.json.gz`` (T-231, 06.09.2026).

The catalog is 87 GB of JSON and 95% of it is the per-basket payload the
judges read (cycles[], hourly_curves); gzip-6 takes a card to one sixth of
its size at 20 MB/s per core. A card is written PLAIN by the store while a
campaign runs and compressed later by scripts/catalog_gzip.py (the janitor
calls it); every reader goes through this module so both forms are one
thing to it. When a stem exists in both forms the PLAIN one wins - the
store rewrites a card plain (test_runs appended, scores set) and removes
the old path, so a leftover pair means the compressor died between its two
steps and the plain file is the newer truth.

    read_json(path)     # path may name either form; the other is tried
    write_json(path, obj)  # atomic; gzip when the name ends with .gz
    card_paths(dir_)    # every card once, sorted by stem
    resolve(path)       # the form that exists on disk
"""
import glob
import gzip
import io
import json
import os
import zlib

GZ = ".gz"
PLAIN = ".json"
GZIP_LEVEL = 6


def is_card_name(name: str) -> bool:
    return name.endswith(PLAIN) or name.endswith(PLAIN + GZ)


def is_gz(path: str) -> bool:
    return path.endswith(GZ)


def plain_name(name: str) -> str:
    """``X.json.gz`` -> ``X.json``; a plain name is returned unchanged."""
    return name[:-len(GZ)] if name.endswith(PLAIN + GZ) else name


def stem(path: str) -> str:
    """Basename without ``.json`` / ``.json.gz``."""
    base = plain_name(os.path.basename(path))
    return base[:-len(PLAIN)] if base.endswith(PLAIN) else base


def resolve(path: str) -> str:
    """The form of ``path`` that exists: itself, else its twin (.json <->
    .json.gz). A missing card resolves to the name given, so the caller's
    own error still names what it asked for."""
    if os.path.exists(path):
        return path
    if path.endswith(PLAIN + GZ):
        twin = path[:-len(GZ)]
    elif path.endswith(PLAIN):
        twin = path + GZ
    else:
        return path
    return twin if os.path.exists(twin) else path


def open_text(path: str, mode: str = "r"):
    if is_gz(path):
        return gzip.open(path, mode + "t", encoding="utf-8")
    return io.open(path, mode, encoding="utf-8")


def read_bytes(path: str) -> bytes:
    path = resolve(path)
    if is_gz(path):
        try:
            with gzip.open(path, "rb") as f:
                return f.read()
        except (EOFError, zlib.error) as e:
            raise CardReadError("damaged card file %s: %s: %s" % (path, type(e).__name__, e)) from e
    with io.open(path, "rb") as f:
        return f.read()


class CardReadError(ValueError):
    """A card file whose compressed stream is damaged (cut short or corrupt). T-525 (dw-12 D-F1): the lab's readers guard a card read with ``except (OSError, ValueError)``, and
    a truncated or corrupt ``.json.gz`` escaped that as EOFError / zlib.error (neither is a subclass of those) and killed the whole driver; before the compressor existed such a
    file was never opened at all (the readers globbed ``*.json``). It is a ValueError, so every existing guard already skips it."""


def read_json(path: str):
    p = resolve(path)
    try:
        with open_text(p) as f:
            return json.load(f)
    except (EOFError, zlib.error) as e:
        raise CardReadError("damaged card file %s: %s: %s" % (p, type(e).__name__, e)) from e


def write_json(path: str, obj, **dump_kw) -> str:
    """tmp + replace, gzip by suffix. ``dump_kw`` go to json.dump (the store
    passes ensure_ascii/separators). mtime=0 inside the gzip header keeps
    the bytes a pure function of the content."""
    dump_kw.setdefault("ensure_ascii", False)
    data = json.dumps(obj, **dump_kw).encode("utf-8")
    tmp = path + ".tmp"
    with io.open(tmp, "wb") as f:
        f.write(gzip.compress(data, compresslevel=GZIP_LEVEL, mtime=0) if is_gz(path) else data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return path


def card_paths(dir_: str, pattern: str = "*") -> list:
    """Every card in ``dir_`` once, plain form preferred, sorted by stem.
    ``pattern`` is the glob before the suffix (``"*_ab12cd34"``)."""
    seen = {}
    for p in glob.glob(os.path.join(dir_, pattern + PLAIN + GZ)):
        seen[stem(p)] = p
    for p in glob.glob(os.path.join(dir_, pattern + PLAIN)):
        seen[stem(p)] = p            # plain wins over its gz twin
    return [seen[k] for k in sorted(seen)]


def card_names(dir_: str, pattern: str = "*") -> list:
    return [os.path.basename(p) for p in card_paths(dir_, pattern)]


def find_card(dir_: str, pattern: str):
    """First card matching ``pattern`` (before the suffix) or None."""
    hits = card_paths(dir_, pattern)
    return hits[0] if hits else None
