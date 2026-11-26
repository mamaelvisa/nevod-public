# -*- coding: utf-8 -*-
"""spread_prep (2026-07-29): the pad/force pipeline moved out of the
engines into a shared, disk-cached, chunked builder. These tests pin the
BIT-IDENTITY contract against the engines' old whole-array expressions
and the cache mechanics."""
from __future__ import annotations

import numpy as np
import pytest

from python_bridge.engine import spread_prep
from python_bridge.engine.spread_prep import prepare_spread_arrays


def _old_engine_math(bids, asks, pad, pip_size, force, max_spread, bit_mult, point_size):
    """Verbatim copy of the pre-2026-07-29 tick_core/_fast blocks."""
    if pad > 0.0:
        _pmid = (bids + asks) / 2.0
        _phalf = (asks - bids) / 2.0 + (pad * pip_size) / 2.0
        bids = _pmid - _phalf
        asks = _pmid + _phalf
    if force and max_spread > 0:
        _thr_pts = max_spread * bit_mult
        _need = np.rint((asks - bids) / point_size) <= _thr_pts
        _mid = (bids + asks) / 2.0
        _half = (_thr_pts * point_size) / 2.0
        bids = np.where(_need, _mid - _half, bids)
        asks = np.where(_need, _mid + _half, asks)
    return bids, asks


def _synth(n=100_000, seed=3):
    rng = np.random.default_rng(seed)
    mid = 2400.0 + np.cumsum(rng.normal(0, 0.02, n))
    half = np.abs(rng.normal(0.03, 0.02, n)) + 0.01
    return mid - half, mid + half


PARAMS = dict(pad=12.0, pip_size=0.01, force=True, max_spread=50.0,
              bit_mult=1.0, point_size=0.01)


def test_inram_path_bit_identical_to_old_blocks():
    b, a = _synth()
    ref_b, ref_a = _old_engine_math(b, a, PARAMS["pad"], PARAMS["pip_size"],
                                    PARAMS["force"], PARAMS["max_spread"],
                                    PARAMS["bit_mult"], PARAMS["point_size"])
    got_b, got_a = prepare_spread_arrays(b, a, PARAMS["pad"], PARAMS["pip_size"],
                                         PARAMS["force"], PARAMS["max_spread"],
                                         PARAMS["bit_mult"], PARAMS["point_size"])
    assert got_b.tobytes() == ref_b.tobytes()
    assert got_a.tobytes() == ref_a.tobytes()


def test_disk_path_bit_identical_and_cached(tmp_path, monkeypatch):
    b, a = _synth(n=50_000)
    bp, ap_ = str(tmp_path / "SYN_w.parquet.bid.npy"), str(tmp_path / "SYN_w.parquet.ask.npy")
    np.save(bp, b)
    np.save(ap_, a)
    mb = np.load(bp, mmap_mode="r")
    ma = np.load(ap_, mmap_mode="r")
    monkeypatch.setattr(spread_prep, "_MIN_DISK_LEN", 1_000)
    monkeypatch.setattr(spread_prep, "_CHUNK", 7_001)  # deliberately unaligned
    got_b, got_a = prepare_spread_arrays(mb, ma, PARAMS["pad"], PARAMS["pip_size"],
                                         PARAMS["force"], PARAMS["max_spread"],
                                         PARAMS["bit_mult"], PARAMS["point_size"])
    ref_b, ref_a = _old_engine_math(b, a, PARAMS["pad"], PARAMS["pip_size"],
                                    PARAMS["force"], PARAMS["max_spread"],
                                    PARAMS["bit_mult"], PARAMS["point_size"])
    assert np.asarray(got_b).tobytes() == ref_b.tobytes()
    assert np.asarray(got_a).tobytes() == ref_a.tobytes()
    assert isinstance(got_b, np.memmap)  # served from disk, shareable
    cache_files = sorted(p.name for p in tmp_path.iterdir())
    assert any(".sp_p" in n and n.endswith(".bid.npy") for n in cache_files)
    # second call: served from the existing cache (same bytes, no rebuild)
    import os
    marker = [p for p in tmp_path.iterdir() if ".sp_p" in p.name and p.name.endswith(".bid.npy")][0]
    mtime = os.path.getmtime(marker)
    got_b2, _ = prepare_spread_arrays(mb, ma, PARAMS["pad"], PARAMS["pip_size"],
                                      PARAMS["force"], PARAMS["max_spread"],
                                      PARAMS["bit_mult"], PARAMS["point_size"])
    assert os.path.getmtime(marker) == mtime
    assert np.asarray(got_b2).tobytes() == ref_b.tobytes()


def test_pad_only_and_force_only_match_old(tmp_path):
    b, a = _synth(n=30_000, seed=9)
    for pad, force in ((7.5, False), (0.0, True)):
        ref = _old_engine_math(b, a, pad, 0.0001, force, 4.0, 10.0, 0.00001)
        got = prepare_spread_arrays(b, a, pad, 0.0001, force, 4.0, 10.0, 0.00001)
        assert got[0].tobytes() == ref[0].tobytes()
        assert got[1].tobytes() == ref[1].tobytes()


def test_both_off_is_identity_passthrough():
    b, a = _synth(n=1_000)
    got_b, got_a = prepare_spread_arrays(b, a, 0.0, 0.01, False, 50.0, 1.0, 0.01)
    assert got_b is b and got_a is a


def test_corrupt_cache_self_heals(tmp_path, monkeypatch):
    b, a = _synth(n=20_000, seed=11)
    bp, ap_ = str(tmp_path / "SYN2_w.parquet.bid.npy"), str(tmp_path / "SYN2_w.parquet.ask.npy")
    np.save(bp, b)
    np.save(ap_, a)
    mb, ma = np.load(bp, mmap_mode="r"), np.load(ap_, mmap_mode="r")
    monkeypatch.setattr(spread_prep, "_MIN_DISK_LEN", 1_000)
    tag = spread_prep._tag(PARAMS["pad"], PARAMS["force"], PARAMS["max_spread"], PARAMS["bit_mult"])
    bad = str(tmp_path / f"SYN2_w.parquet.{tag}.bid.npy")
    with open(bad, "wb") as f:
        f.write(b"garbage not npy")
    with open(str(tmp_path / f"SYN2_w.parquet.{tag}.ask.npy"), "wb") as f:
        f.write(b"garbage not npy")
    got_b, got_a = prepare_spread_arrays(mb, ma, PARAMS["pad"], PARAMS["pip_size"],
                                         PARAMS["force"], PARAMS["max_spread"],
                                         PARAMS["bit_mult"], PARAMS["point_size"])
    ref_b, ref_a = _old_engine_math(b, a, PARAMS["pad"], PARAMS["pip_size"],
                                    PARAMS["force"], PARAMS["max_spread"],
                                    PARAMS["bit_mult"], PARAMS["point_size"])
    assert np.asarray(got_b).tobytes() == ref_b.tobytes()
    assert np.asarray(got_a).tobytes() == ref_a.tobytes()
