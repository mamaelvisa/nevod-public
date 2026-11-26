"""T-601: a LAB-ONLY injector of per-knee tables of lots and takes.

The engine takes the lot of knee n from `tiers.lot_multiplier(settings, lvl)` (a multiple of the cycle's first
lot, uncapped and unrounded; `lvl` is the knee NUMBER) and the take of a basket with k open orders from
`tiers.tp_pips(settings, order_count)` (integer pips; the count includes pending stops).  Both are looked up as
module attributes at call time by the slow engine, the fast per-side engine, the interleaved driver and the
live engine (core-digger round 3, docs/reports/T599_lens_engine_round3_seam.txt), so a lab script can swap them
for the length of one run WITHOUT editing the package and put them back in a finally block.

What this module does and what it refuses (every refusal is a failure to honour the table, never a silent
fallback to the rule):
  * the SIDE of a settings object is learned by wrapping TickGridEngine.__init__ (the settings carry no side;
    the registry is keyed by id() and holds the objects, so an id cannot be reused);
  * a lot table needs max_lot 0 (the cap would clip it from knee 2), gap_control other than inc_lot (that path
    bypasses lot_multiplier), and every entry from knee 2 on at least 0.005 lot after the first lot (a smaller
    entry rounds to 0.00 and is a WALL, not a notch);
  * a take table needs integer entries of at least 1 (a take of 0 or less rides the ct and Invalid-stops
    fallbacks, UNVERIFIED) unless the caller allows it by name;
  * both tables must be TOTAL for the settings they serve (a knee number can pass max_open_orders after holes);
  * the settings object of a stamped engine must still be the same object at the end (adaptive mode replaces it
    per schedule row and the stamp is lost);
  * a table that was never consulted is a refusal (the run happened in another process, or the path never
    fired) - an identity alone cannot tell a neutral table from an ignored one.
The patch lives in THIS process only: the farm, the local dispatcher and the determinism gate spawn processes and
lose it, and a Windows spawn pool must patch inside the child.

    python -X utf8 scripts/t601_knee_table.py --self-test
"""
import argparse
import contextlib
import hashlib
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SIDES = ("buy", "sell")
MIN_LOT = 0.005          # below it the engine's one rounding gives 0.00 (floor(x * 100 + 0.5) / 100)
TABLE_PAD = 8            # a knee number can pass max_open_orders after holes: tables must cover this much more


class Refusal(RuntimeError):
    """The injector cannot honour the table for this run."""


class KneeTables:
    """lots[side][n]: the lot of knee n as a multiple of the cycle's first lot (index 0 and 1 are 1.0);
    takes[side][k]: the take in pips of a basket with k open orders (index 0 is unused).  A side that is not
    given is left to the rule."""

    def __init__(self, lots=None, takes=None, allow_nonpositive_take=False):
        self.lots = {}
        self.takes = {}
        self.allow_nonpositive_take = bool(allow_nonpositive_take)
        for side, tab in (lots or {}).items():
            if side not in SIDES:
                raise Refusal("unknown side %r in the lot table" % (side,))
            vals = [float(x) for x in tab]
            if len(vals) < 3:
                raise Refusal("lot table of %s is shorter than 3 entries" % side)
            if any(v < 0.0 for v in vals):
                raise Refusal("lot table of %s has a negative entry" % side)
            if vals[1] != 1.0:
                raise Refusal("lot table of %s: the multiple of knee 1 must be 1.0, got %r" % (side, vals[1]))
            self.lots[side] = vals
        for side, tab in (takes or {}).items():
            if side not in SIDES:
                raise Refusal("unknown side %r in the take table" % (side,))
            vals = []
            for x in tab:
                if float(x) != int(round(float(x))):
                    raise Refusal("take table of %s has a non-integer entry %r (the engine's pips are integers)" % (side, x))
                vals.append(int(round(float(x))))
            if len(vals) < 3:
                raise Refusal("take table of %s is shorter than 3 entries" % side)
            if not self.allow_nonpositive_take and any(v < 1 for v in vals[1:]):
                raise Refusal("take table of %s has an entry below 1 pip (UNVERIFIED territory: the ct and Invalid-stops fallbacks)" % side)
            self.takes[side] = vals

    def fingerprint(self):
        """A short digest of the tables, for the document of a run (the engine's provenance cannot see the patch)."""
        blob = json.dumps({"lots": self.lots, "takes": self.takes}, sort_keys=True)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


class Report:
    """What the injector saw: served[(kind, side, index)] = calls answered from a table, fell[kind] = calls from
    unstamped settings that went to the rule, engines = the number of engines built inside the block."""

    def __init__(self):
        self.served = Counter()
        self.fell = Counter()
        self.engines = 0
        self.calls = []          # (kind, side, index, value) in call order, for identity comparisons (index, value) pairs

    def consulted(self, kind):
        return sum(n for (k, _s, _i), n in self.served.items() if k == kind)


def _need(n_orders):
    """Entries a table must have for a settings object: indexes 0..max_open_orders + TABLE_PAD."""
    return int(n_orders) + TABLE_PAD + 1


def _check_stamped(settings, tables, side):
    """Preconditions of a stamped settings object; raise Refusal when a table cannot be honoured on it."""
    max_open = int(getattr(settings, "max_open_orders", 0) or 0)
    if side in tables.lots:
        if float(getattr(settings, "max_lot", 0.0) or 0.0) != 0.0:
            raise Refusal("a lot table needs max_lot 0: the cap runs from knee 2 and would clip the table (side %s)" % side)
        if getattr(settings, "gap_control", "op_stop") == "inc_lot":
            raise Refusal("gap_control inc_lot bypasses lot_multiplier: the lot table would be ignored (side %s)" % side)
        tab = tables.lots[side]
        if len(tab) < _need(max_open):
            raise Refusal("lot table of %s covers knees up to %d, the settings need %d (max_open_orders %d + pad %d)"
                          % (side, len(tab) - 1, _need(max_open) - 1, max_open, TABLE_PAD))
        base = float(getattr(settings, "lots", 0.0) or 0.0)
        for n in range(2, len(tab)):
            if base * tab[n] < MIN_LOT:
                raise Refusal("lot table of %s: knee %d would be %.5f lot (base %.4f x %.5f), under %.3f it rounds to 0.00 - a wall, not a notch"
                              % (side, n, base * tab[n], base, tab[n], MIN_LOT))
    if side in tables.takes:
        tab = tables.takes[side]
        if len(tab) < _need(max_open):
            raise Refusal("take table of %s covers %d orders, the settings need %d" % (side, len(tab) - 1, _need(max_open) - 1))


@contextlib.contextmanager
def knee_table(tables):
    """Install `tables` for the length of the block and restore the originals in a finally; yields a Report."""
    from python_bridge.engine import tiers
    from python_bridge.engine import tick_core as TC

    rep = Report()
    orig_lm, orig_tp, orig_init = tiers.lot_multiplier, tiers.tp_pips, TC.TickGridEngine.__init__
    side_of = {}             # id(settings) -> side
    keep = []                # strong references: an id() must not be reused while the block is open
    engines = []             # (engine, settings object at construction)

    def init(self, *a, **kw):
        orig_init(self, *a, **kw)
        side = "buy" if self.is_buy else "sell"
        s = self.settings
        if id(s) in side_of and side_of[id(s)] != side:
            raise Refusal("one settings object is shared by a buy and a sell engine: a table cannot tell them apart")
        side_of[id(s)] = side
        keep.append(s)
        engines.append((self, s))
        rep.engines += 1
        _check_stamped(s, tables, side)

    def lot_multiplier(s, lvl):
        side = side_of.get(id(s))
        tab = tables.lots.get(side) if side else None
        if tab is None:
            rep.fell["lot"] += 1
            return orig_lm(s, lvl)
        if lvl < 0 or lvl >= len(tab):
            raise Refusal("lot table of %s has no entry for knee %r" % (side, lvl))
        v = tab[lvl]
        rep.served[("lot", side, lvl)] += 1
        rep.calls.append(("lot", side, lvl, v))
        return v

    def tp_pips(s, order_count):
        side = side_of.get(id(s))
        tab = tables.takes.get(side) if side else None
        if tab is None:
            rep.fell["take"] += 1
            return orig_tp(s, order_count)
        if order_count < 0 or order_count >= len(tab):
            raise Refusal("take table of %s has no entry for %r open orders" % (side, order_count))
        v = tab[order_count]
        rep.served[("take", side, order_count)] += 1
        rep.calls.append(("take", side, order_count, v))
        return v

    tiers.lot_multiplier, tiers.tp_pips, TC.TickGridEngine.__init__ = lot_multiplier, tp_pips, init
    try:
        yield rep
        # post-run checks, only on a normal exit (an exception in the block must not be masked)
        for eng, s0 in engines:
            if eng.settings is not s0:
                raise Refusal("the settings object of an engine was replaced during the run (adaptive schedule?): the stamp was lost")
        if tables.lots and rep.engines and not rep.consulted("lot"):
            raise Refusal("the lot table was NEVER consulted: another process ran the engine, or no knee 2 opened")
        if tables.takes and rep.engines and not rep.consulted("take"):
            raise Refusal("the take table was NEVER consulted: another process ran the engine, or no basket opened")
        if (tables.lots or tables.takes) and not rep.engines:
            raise Refusal("no engine was built inside the block: the table had nothing to serve")
    finally:
        tiers.lot_multiplier, tiers.tp_pips, TC.TickGridEngine.__init__ = orig_lm, orig_tp, orig_init


def rule_tables(settings_by_side, n_knees, n_orders=None):
    """Tabulate the RULE's own values from the engine's own functions, so that a table equal to the rule must
    reproduce the unpatched run (re-deriving the multipliers by hand can flip an exact half in the lot rounding)."""
    from python_bridge.engine import tiers
    lots, takes = {}, {}
    n_orders = n_knees if n_orders is None else n_orders
    for side, s in settings_by_side.items():
        lots[side] = [1.0, 1.0] + [float(tiers.lot_multiplier(s, n)) for n in range(2, n_knees + 1)]
        takes[side] = [int(tiers.tp_pips(s, 1))] + [int(tiers.tp_pips(s, k)) for k in range(1, n_orders + 1)]
    return KneeTables(lots=lots, takes=takes)


# --------------------------------------------------------------------------------------------------------------
# self-test: the identity test on a synthetic tape, the perturbed-entry control, the refusals, the restore
# --------------------------------------------------------------------------------------------------------------
PIP, CONTRACT = 0.0001, 100000.0


def _ticks(n=6000, seed=23, vol=0.00008):
    import numpy as np
    import pandas as pd
    rng = np.random.default_rng(seed)
    mid = 1.1 + rng.normal(0, vol, n).cumsum()
    bid, ask = mid - 0.00001, mid + 0.00001
    return pd.DataFrame({"time": pd.date_range("2025-01-01", periods=n, freq="500ms"), "bid": bid, "ask": ask})


def _settings(**over):
    from python_bridge.engine.settings import EngineSettings
    base = dict(lots=0.1, grid_step=12, take_proffit=10, take_proffit_level1=2, take_proffit_level1_corr=2,
                multi_lots_level1=2, multi_lots_factor=1.6, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
                max_open_orders=8, take_profit_control_timing=0)
    base.update(over)
    return EngineSettings(**base)


def _run(cls, settings, ticks, is_buy):
    from python_bridge.engine.fills import ExecutionDelayModel
    eng = cls(settings, PIP, CONTRACT, is_buy, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
    cycles = eng.run(ticks)
    return eng, cycles


def _sig(eng, cycles):
    """What an identity compares: the open orders and every cycle, exactly."""
    return (
        [(o.open_time, o.open_price, o.lot, o.lvl) for o in eng.orders],
        [(c.direction, c.levels, c.closed, c.open_time, c.close_time, c.profit) for c in cycles],
        eng.realized_total,
    )


def self_test():
    from python_bridge.engine import tiers
    from python_bridge.engine.tick_core import TickGridEngine
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

    ticks = _ticks()
    classes = (TickGridEngine, VectorizedTickGridEngine)

    def settings_pair():
        return {"buy": _settings(), "sell": _settings()}

    orig = (tiers.lot_multiplier, tiers.tp_pips, TickGridEngine.__init__)

    # ---- the unpatched reference, per engine class and side; the deepest knee reached must be at least 4
    ref = {}
    deep = {}
    for cls in classes:
        for side in SIDES:
            eng, cyc = _run(cls, _settings(), ticks, side == "buy")
            ref[(cls.__name__, side)] = _sig(eng, cyc)
            deep[(cls.__name__, side)] = max([c.levels for c in cyc] or [0])
    deepest = min(deep.values())
    assert deepest >= 4, "the synthetic tape must open at least 4 knees on EACH side and engine for the identity to mean something (got %r)" % (deep,)
    assert any(ref[(c.__name__, "buy")][1] for c in classes), "no cycles on the synthetic tape"

    # ---- tabulated from the engine's own functions: the table equal to the rule
    s_pair = settings_pair()
    rule = rule_tables(s_pair, n_knees=8 + TABLE_PAD + 2, n_orders=8 + TABLE_PAD + 2)

    # IDENTITY, on both engines and both sides, exactly
    for cls in classes:
        for side in SIDES:
            with knee_table(rule) as rep:
                eng, cyc = _run(cls, _settings(), ticks, side == "buy")
            assert _sig(eng, cyc) == ref[(cls.__name__, side)], "identity broken: %s %s" % (cls.__name__, side)
            assert rep.consulted("lot") > 0 and rep.consulted("take") > 0, "an identity run must consult both tables"
            assert rep.fell["lot"] == 0 and rep.fell["take"] == 0, "no call may fall through to the rule"
            assert rep.engines == 1

    # the originals are back after the block
    assert (tiers.lot_multiplier, tiers.tp_pips, TickGridEngine.__init__) == orig, "originals not restored"

    # PERTURBED-ENTRY CONTROL: change knee 3 of the lot table and the take of 3 orders; the run MUST differ
    pert_lots = {s: list(rule.lots[s]) for s in SIDES}
    pert_lots["buy"][3] = rule.lots["buy"][3] * 2.0
    pert_takes = {s: list(rule.takes[s]) for s in SIDES}
    pert_takes["buy"][3] = rule.takes["buy"][3] + 7
    pert = KneeTables(lots=pert_lots, takes=pert_takes)
    for cls in classes:
        with knee_table(pert) as rep:
            eng, cyc = _run(cls, _settings(), ticks, True)
        sig = _sig(eng, cyc)
        assert sig != ref[(cls.__name__, "buy")], "a perturbed table must change the run (%s)" % cls.__name__
        lot3 = [(c[2], c[3]) for c in rep.calls if c[0] == "lot" and c[2] == 3]
        assert lot3 and all(v == pert_lots["buy"][3] for _, v in lot3), "knee 3 was not served from the perturbed entry"
        tk3 = [c[3] for c in rep.calls if c[0] == "take" and c[2] == 3]
        assert tk3 and all(v == pert_takes["buy"][3] for v in tk3), "the take of 3 orders was not served from the perturbed entry"
    # the sell side of the same perturbed table is untouched: a sell run equals the reference
    with knee_table(pert):
        eng, cyc = _run(TickGridEngine, _settings(), ticks, False)
    assert _sig(eng, cyc) == ref[("TickGridEngine", "sell")], "a buy-only perturbation leaked into the sell side"

    # BUY AND SELL DIFFER: each side reads its own table; slow and fast agree under the same table
    sell_lots = {"buy": list(rule.lots["buy"]), "sell": [1.0, 1.0] + [x * 1.5 for x in rule.lots["sell"][2:]]}
    sell_takes = {"buy": list(rule.takes["buy"]), "sell": [rule.takes["sell"][0]] + [x + 3 for x in rule.takes["sell"][1:]]}
    two = KneeTables(lots=sell_lots, takes=sell_takes)
    got = {}
    for cls in classes:
        for side in SIDES:
            with knee_table(two) as rep:
                eng, cyc = _run(cls, _settings(), ticks, side == "buy")
            got[(cls.__name__, side)] = (_sig(eng, cyc), rep.calls)
    for side in SIDES:
        a, b = got[("TickGridEngine", side)][0], got[("VectorizedTickGridEngine", side)][0]
        assert len(a[1]) == len(b[1]) and a[1], "slow and fast disagree on the number of cycles under one table (%s)" % side
        for ca, cb in zip(a[1], b[1]):
            assert ca[:5] == cb[:5] and abs(ca[5] - cb[5]) < 1e-6, "slow and fast disagree on a cycle under one table (%s)" % side
        assert abs(a[2] - b[2]) < 1e-6, "slow and fast disagree on the realised total under one table (%s)" % side
        # every call is answered from the RIGHT entry of the RIGHT side's table (the fast engine visits fewer ticks: counts are not compared)
        for cname in ("TickGridEngine", "VectorizedTickGridEngine"):
            calls = got[(cname, side)][1]
            assert calls, "no pairs served (%s %s)" % (cname, side)
            for kind, sd, idx, val in calls:
                assert sd == side, "served from the other side's table"
                want = two.lots[sd][idx] if kind == "lot" else two.takes[sd][idx]
                assert val == want, "served %r for %s %s %d, the table says %r" % (val, kind, sd, idx, want)
    assert got[("TickGridEngine", "sell")][0] != ref[("TickGridEngine", "sell")], "the 1.5x sell table changed nothing"

    # a LOT-ONLY and a TAKE-ONLY table consult only their own kind; the other kind goes to the rule and is counted
    with knee_table(KneeTables(lots=rule.lots)) as rep:
        eng, cyc = _run(TickGridEngine, _settings(), ticks, True)
    assert rep.consulted("lot") > 0 and rep.consulted("take") == 0 and rep.fell["take"] > 0 and rep.fell["lot"] == 0
    assert _sig(eng, cyc) == ref[("TickGridEngine", "buy")], "a lot-only rule table must be an identity"
    with knee_table(KneeTables(takes=rule.takes)) as rep:
        eng, cyc = _run(TickGridEngine, _settings(), ticks, True)
    assert rep.consulted("take") > 0 and rep.consulted("lot") == 0 and rep.fell["lot"] > 0 and rep.fell["take"] == 0
    assert _sig(eng, cyc) == ref[("TickGridEngine", "buy")], "a take-only rule table must be an identity"

    # ---- REFUSALS
    n_ref = [0]

    def refuses(tables, build=None, text=""):
        try:
            with knee_table(tables):
                eng, cyc = _run(TickGridEngine, build() if build else _settings(), ticks, True)
        except Refusal as e:
            assert text in str(e), "wrong refusal: %s (wanted %r)" % (e, text)
            n_ref[0] += 1
            return True
        return False

    assert refuses(rule, lambda: _settings(max_lot=5.0), "max_lot 0"), "a cap with a lot table must be refused"
    assert refuses(rule, lambda: _settings(gap_control="inc_lot"), "inc_lot"), "inc_lot must be refused"
    small = KneeTables(lots={s: [1.0, 1.0, 0.01] + [0.01] * (8 + TABLE_PAD + 1) for s in SIDES})
    assert refuses(small, None, "wall"), "an entry under 0.005 lot must be refused"
    late_wall = KneeTables(lots={s: [1.0, 1.0, 2.0, 3.0, 4.0, 5.0, 0.01] + [5.0] * (8 + TABLE_PAD - 5) for s in SIDES})
    assert refuses(late_wall, None, "wall"), "a wall at a late knee must be refused"
    short = KneeTables(lots={s: list(rule.lots[s][:6]) for s in SIDES})
    assert refuses(short, None, "covers knees up to"), "a short lot table must be refused"
    short_t = KneeTables(takes={s: list(rule.takes[s][:6]) for s in SIDES})
    assert refuses(short_t, None, "covers"), "a short take table must be refused"
    for bad_kw, text in (({"lots": {"buy": [1.0, 2.0, 3.0]}}, "multiple of knee 1"),
                         ({"lots": {"buy": [1.0, 1.0, -1.0]}}, "negative"),
                         ({"lots": {"up": [1.0, 1.0, 1.0]}}, "unknown side"),
                         ({"takes": {"buy": [0, 5, 5.5]}}, "non-integer"),
                         ({"takes": {"buy": [0, 5, 0]}}, "below 1 pip"),
                         ({"takes": {"up": [5, 5, 5]}}, "unknown side"),
                         ({"takes": {"buy": [5, 5]}}, "shorter than 3"),
                         ({"lots": {"buy": [1.0, 1.0]}}, "shorter than 3")):
        try:
            KneeTables(**bad_kw)
        except Refusal as e:
            assert text in str(e), "wrong refusal %s for %r" % (e, bad_kw)
            n_ref[0] += 1
        else:
            raise AssertionError("refusal missing for %r" % (bad_kw,))
    KneeTables(takes={"buy": [0, 5, 0]}, allow_nonpositive_take=True)          # allowed by name

    # one settings object shared by a buy and a sell engine
    shared = _settings()
    try:
        with knee_table(rule):
            _run(TickGridEngine, shared, ticks, True)
            _run(TickGridEngine, shared, ticks, False)
    except Refusal as e:
        assert "shared" in str(e)
        n_ref[0] += 1
    else:
        raise AssertionError("a settings object shared by both sides must be refused")

    # a replaced settings object (what an adaptive schedule does) is caught at the end
    import dataclasses
    try:
        with knee_table(rule):
            eng, cyc = _run(TickGridEngine, _settings(), ticks, True)
            eng.settings = dataclasses.replace(eng.settings)
    except Refusal as e:
        assert "replaced" in str(e)
        n_ref[0] += 1
    else:
        raise AssertionError("a replaced settings object must be refused")

    # a table that was never consulted: a calm tape opens no knee 2
    import pandas as pd
    calm = pd.DataFrame({"time": pd.date_range("2025-01-01", periods=50, freq="500ms"), "bid": [1.1] * 50, "ask": [1.10002] * 50})
    try:
        with knee_table(rule):
            _run(TickGridEngine, _settings(), calm, True)
    except Refusal as e:
        assert "NEVER" in str(e)
        n_ref[0] += 1
    else:
        raise AssertionError("a table that was never consulted must be refused")
    # nothing built inside the block
    try:
        with knee_table(rule):
            pass
    except Refusal as e:
        assert "no engine" in str(e)
        n_ref[0] += 1
    else:
        raise AssertionError("an empty block must be refused")

    # the originals are restored even when the block raises
    try:
        with knee_table(rule):
            raise ValueError("boom")
    except ValueError:
        pass
    assert (tiers.lot_multiplier, tiers.tp_pips, TickGridEngine.__init__) == orig, "originals not restored after an exception"

    # an UNSTAMPED settings object (what margin_check and viability use) falls through to the rule and is counted
    with knee_table(rule) as rep:
        eng, cyc = _run(TickGridEngine, _settings(), ticks, True)
        other = _settings()
        assert tiers.lot_multiplier(other, 3) == orig[0](other, 3), "an unstamped call must get the rule's multiple"
        assert tiers.tp_pips(other, 3) == orig[1](other, 3), "an unstamped call must get the rule's take"
        assert rep.fell["lot"] >= 1 and rep.fell["take"] >= 1, "an unstamped call must be counted as a fall-through"
        # a stamped call beyond the table (or below zero) is refused, never answered from the rule
        for fn, arg in ((tiers.lot_multiplier, 10000), (tiers.tp_pips, 10000), (tiers.lot_multiplier, -1), (tiers.tp_pips, -1)):
            try:
                fn(eng.settings, arg)
            except Refusal as e:
                assert "no entry" in str(e)
                n_ref[0] += 1
            else:
                raise AssertionError("a call beyond the table must be refused: %r" % (arg,))

    # the length a table needs is exact: one entry short is refused, exactly enough is served
    need = 8 + TABLE_PAD + 1
    enough = KneeTables(lots={s: list(rule.lots[s][:need]) for s in SIDES}, takes={s: list(rule.takes[s][:need]) for s in SIDES})
    with knee_table(enough) as rep:
        _run(TickGridEngine, _settings(), ticks, True)
    assert rep.consulted("lot") and rep.consulted("take")
    for kw, src in (("lots", rule.lots), ("takes", rule.takes)):
        assert refuses(KneeTables(**{kw: {s: list(src[s][:need - 1]) for s in SIDES}}), None, "covers"), "a table one entry short must be refused (%s)" % kw
    # index 0 of a take table is unused: a 0 there is fine
    KneeTables(takes={"buy": [0] + list(rule.takes["buy"][1:])})

    # a lot-only or take-only table that nobody consulted is refused by name (the engine is built, never run)
    for kw, word in (({"lots": rule.lots}, "lot table was NEVER"), ({"takes": rule.takes}, "take table was NEVER")):
        try:
            with knee_table(KneeTables(**kw)):
                TickGridEngine(_settings(), PIP, CONTRACT, True)
        except Refusal as e:
            assert word in str(e), str(e)
            n_ref[0] += 1
        else:
            raise AssertionError("an unconsulted %s table must be refused" % list(kw))

    # fingerprint: stable, and sensitive to a change of one entry
    assert rule.fingerprint() == KneeTables(lots=rule.lots, takes=rule.takes).fingerprint()
    assert rule.fingerprint() != pert.fingerprint()
    only_takes = {s: list(rule.takes[s]) for s in SIDES}
    only_takes["sell"][4] += 1
    assert KneeTables(takes=rule.takes).fingerprint() != KneeTables(takes=only_takes).fingerprint(), "the fingerprint must see the takes"
    only_lots = {s: list(rule.lots[s]) for s in SIDES}
    only_lots["sell"][4] += 0.5
    assert KneeTables(lots=rule.lots).fingerprint() != KneeTables(lots=only_lots).fingerprint(), "the fingerprint must see the lots"

    print("self-test t601_knee_table: OK (identity of a rule-valued table on the slow and the fast engine, both sides; "
          "the perturbed-entry control changes the run and only the perturbed side; buy and sell read their own tables; "
          "%d refusals; originals restored after a normal exit and after an exception; the shallowest side of the tape reaches knee %d)"
          % (n_ref[0], deepest))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
