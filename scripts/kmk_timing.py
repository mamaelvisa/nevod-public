# -*- coding: utf-8 -*-
"""K4 mask miner (user 2026-08-03): are there GOOD calendar periods for the
kamikaze sets - hours, weekdays, months, exchange opens, news windows?

Works on ALREADY-COLLECTED epoch cards (run_catalog/XAU_KAMIKAZE) - zero
compute. Honesty protocol:
- TRAIN/TEST chronological split (--split date, default = range midpoint):
  every candidate mask is RANKED on train and REPORTED on test; picking a
  mask by its test column is self-deception.
- The mask family is FIXED and enumerated (printed count) - a guard
  against multiple-testing "discoveries".
- Boundary sensitivity: an epoch starting <1h before a masked-OFF cell
  would in reality have been cut by the mask; we report the test EV both
  with and without such epochs (a wide gap = start-time approximation is
  not trustworthy for that mask; re-measure with the driver's --mask).

Times are SERVER (EET). News windows come as UTC brackets from
python_bridge.news_windows; converted with a fixed +3h offset and +-1h
extra pad to cover both DST regimes (screening-grade; the honest --mask
run carries exact windows).

  python -X utf8 scripts/kmk_timing.py --cards "st80_ml4_tp95_d1*"
  python -X utf8 scripts/kmk_timing.py --cards "st80*" --split 2026-02-01
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import datetime, timedelta

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CATALOG = os.path.join(ROOT, "run_catalog", "XAU_KAMIKAZE")
WDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
UTC_TO_SERVER_H = 3.0   # EET summer; +-1h pad added around news brackets


def load_epochs(pattern: str):
    rows = []   # (ts: datetime, wday, hour, net_pct, so, dur_h)
    cards = 0
    for p in glob.glob(os.path.join(CATALOG, pattern + ".json")):
        card = json.load(open(p, encoding="utf-8"))
        eps = card.get("epochs") or []
        if not eps:
            continue
        cards += 1
        dep = float(card.get("deposit", 10_000.0))
        for e in eps:
            ts = datetime.fromisoformat(e["start"][:19])
            net = e["banked"] - dep + (0.0 if e["so"] else e["active_left"])
            rows.append((ts, ts.weekday(), ts.hour, net / dep * 100.0,
                         bool(e["so"]), float(e["hours"])))
    if not rows:
        sys.exit(f"no epochs match {pattern}")
    rows.sort(key=lambda r: r[0])
    return cards, rows


def news_spans(d0: datetime, d1: datetime):
    """News windows as server-time (start,end) datetime pairs, padded +-1h."""
    from python_bridge import news_windows
    spans = []
    for w0, w1, _label in news_windows.windows(d0 - timedelta(days=2),
                                               d1 + timedelta(days=2)):
        s0 = w0.astype("datetime64[s]").item() + timedelta(hours=UTC_TO_SERVER_H - 1)
        s1 = w1.astype("datetime64[s]").item() + timedelta(hours=UTC_TO_SERVER_H + 1)
        spans.append((s0, s1))
    return spans


def in_spans(ts: datetime, spans) -> bool:
    return any(s0 <= ts < s1 for s0, s1 in spans)


class Mask:
    """Weekly cell mask (+ optional news exclusion). Cells = (wday, hour)."""

    def __init__(self, name: str, drop_cells=(), keep_cells=None,
                 drop_news: bool = False):
        self.name = name
        self.drop = set(drop_cells)
        self.keep = set(keep_cells) if keep_cells is not None else None
        self.drop_news = drop_news

    def allows(self, r, nspans) -> bool:
        cell = (r[1], r[2])
        if self.keep is not None and cell not in self.keep:
            return False
        if cell in self.drop:
            return False
        if self.drop_news and in_spans(r[0], nspans):
            return False
        return True

    def kept_share(self) -> float:
        """Share of the 5x24 trading-week cells the mask keeps (weekends
        carry ~no epochs; ignore sat/sun so shares read naturally)."""
        cells = [(d, h) for d in range(5) for h in range(24)]
        kept = [c for c in cells if (self.keep is None or c in self.keep)
                and c not in self.drop]
        return len(kept) / len(cells)

    def boundary(self, r) -> bool:
        """Epoch starts <1h before a cell this mask drops (start-time
        approximation is optimistic for such epochs)."""
        nxt = r[0] + timedelta(hours=1)
        cell = (nxt.weekday(), nxt.hour)
        if self.keep is not None and cell not in self.keep:
            return True
        return cell in self.drop


def stats(rows, mask: Mask, nspans):
    kept = [r for r in rows if mask.allows(r, nspans)]
    if not kept:
        return None
    net = np.array([r[3] for r in kept])
    days = max((rows[-1][0] - rows[0][0]).days, 1) * mask.kept_share()
    core = [r for r in kept if not mask.boundary(r)]
    return {
        "n": len(kept),
        "ev": float(net.mean()),
        "ruin_mo": sum(r[4] for r in kept) / max(days, 1e-9) * 30.44,
        "netday": float(net.sum()) / max(days, 1e-9),   # % of buy-in / day
        "ev_core": float(np.mean([r[3] for r in core])) if core else float("nan"),
        "bshare": 1.0 - (len(core) / len(kept)),
    }


def hour_rank(rows):
    by_h = {h: [] for h in range(24)}
    for r in rows:
        by_h[r[2]].append(r[3])
    means = {h: np.mean(v) for h, v in by_h.items() if v}
    return sorted(means, key=means.get)   # worst first


def build_masks(train, nspans):
    worst = hour_rank(train)
    best = worst[::-1]
    allw = range(7)
    masks = []
    for k in (1, 2, 3, 4, 6):
        masks.append(Mask(f"drop-worst-{k}h",
                          drop_cells=[(d, h) for d in allw for h in worst[:k]]))
    for k in (4, 6, 8, 10):
        masks.append(Mask(f"keep-best-{k}h",
                          keep_cells=[(d, h) for d in allw for h in best[:k]]))
    by_d = {d: [] for d in range(7)}
    for r in train:
        by_d[r[1]].append(r[3])
    wd = min((d for d in by_d if by_d[d]), key=lambda d: np.mean(by_d[d]))
    masks.append(Mask(f"drop-{WDAYS[wd]}",
                      drop_cells=[(wd, h) for h in range(24)]))
    night = [(d, h) for d in allw for h in (23, 0, 1, 2)]
    masks.append(Mask("no-night(23-02)", drop_cells=night))
    masks.append(Mask("no-london-open(10)",
                      drop_cells=[(d, 10) for d in allw]))
    masks.append(Mask("no-ny-open(16-17)",
                      drop_cells=[(d, h) for d in allw for h in (16, 17)]))
    masks.append(Mask("no-news(FOMC+NFP)", drop_news=True))
    masks.append(Mask("no-night+no-news", drop_cells=night, drop_news=True))
    masks.append(Mask(f"no-night+drop-{WDAYS[wd]}",
                      drop_cells=night + [(wd, h) for h in range(24)]))
    return masks


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cards", required=True,
                    help="card glob under run_catalog/XAU_KAMIKAZE, "
                         "e.g. 'st80_ml4_tp95_d1*'")
    ap.add_argument("--split", default=None,
                    help="train/test split date (default: range midpoint)")
    args = ap.parse_args()

    cards, rows = load_epochs(args.cards)
    d0, d1 = rows[0][0], rows[-1][0]
    split = (datetime.fromisoformat(args.split) if args.split
             else d0 + (d1 - d0) / 2)
    train = [r for r in rows if r[0] < split]
    test = [r for r in rows if r[0] >= split]
    nspans = news_spans(d0, d1)
    print(f"{cards} cards, {len(rows)} epochs {d0:%F}..{d1:%F}; "
          f"split {split:%F}: train {len(train)} / test {len(test)}; "
          f"news spans {len(nspans)} (FOMC+NFP+CPI, screening-grade)")

    # descriptive: hour x weekday heatmap of mean EV% (train only)
    print("\nTRAIN mean EV% by weekday x hour (rows Mon..Fri):")
    by = {}
    for r in train:
        by.setdefault((r[1], r[2]), []).append(r[3])
    print("     " + " ".join(f"{h:>4d}" for h in range(24)))
    for d in range(5):
        cells = [f"{np.mean(by[(d, h)]):4.0f}" if (d, h) in by else "   ."
                 for h in range(24)]
        print(f"{WDAYS[d]:>4} " + " ".join(cells))

    base_tr = stats(train, Mask("all"), nspans)
    base_te = stats(test, Mask("all"), nspans)
    masks = build_masks(train, nspans)
    print(f"\n{len(masks)} candidate masks (fixed family; more masks = more "
          f"false gold). netday = sum(net)/masked-days, % of buy-in")
    hdr = (f"{'mask':24} {'kept%':>5} | {'trainEV%':>8} {'nd':>7} | "
           f"{'testEV%':>7} {'nd':>7} {'ruins/mo':>8} {'coreEV%':>7} {'bnd%':>4}")
    print(hdr)
    print(f"{'ALL (baseline)':24} {100:5.0f} | {base_tr['ev']:8.1f} "
          f"{base_tr['netday']:7.1f} | {base_te['ev']:7.1f} "
          f"{base_te['netday']:7.1f} {base_te['ruin_mo']:8.1f} "
          f"{base_te['ev_core']:7.1f} {0:4.0f}")
    scored = []
    for m in masks:
        tr, te = stats(train, m, nspans), stats(test, m, nspans)
        if tr is None or te is None:
            continue
        scored.append((tr["ev"], m, tr, te))
    scored.sort(reverse=True, key=lambda x: x[0])
    for _ev, m, tr, te in scored:
        print(f"{m.name:24} {m.kept_share() * 100:5.0f} | {tr['ev']:8.1f} "
              f"{tr['netday']:7.1f} | {te['ev']:7.1f} {te['netday']:7.1f} "
              f"{te['ruin_mo']:8.1f} {te['ev_core']:7.1f} "
              f"{te['bshare'] * 100:4.0f}")
    print("\nread: rank by trainEV, then check the SAME row's test columns; "
          "coreEV excludes boundary epochs (bnd% = their share) - a big "
          "core-vs-test gap means re-measure with xau_kamikaze --mask.")


if __name__ == "__main__":
    main()
