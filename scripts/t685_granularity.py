# -*- coding: utf-8 -*-
"""T-685: CAPITAL-RULE GRANULARITY - the floor read at hour vs day marks.

WHY. The era-worst moment is an intra-night 2-hour spike invisible at daily granularity
(T-672.2: the joint -45136 of 2022-09-26 04:00), floors are read from hourly curves, and the
live monitor reads at daily scale and understates. Deposit sizing (T-530/T-531/T-635), the piggy
floor and the stop-out rule are each calibrated at one granularity, and the mismatch was never
measured. This instrument reads a floating curve (hourly marks) and reports: the floor under
hourly marks, the floor under daily marks (each day's worst hour taken as the daily reading), the
ratio daily/hourly (how much capital a daily monitor understates), and the hour-of-day of the
worst hour (the night-spike question).

HONEST LIMITS: the curves on disk are the T-667 replica cells (7 legs x 3 eras, toy kernel) and
the T-672 monitor curves; the engine documents' curves live on the farm. The instrument states
which source it read; a floor from a replica curve is a replica number, not a capital
recommendation.

    python -X utf8 scripts/t685_granularity.py --apply logs/t667 docs/reports/T685_granularity.txt
    python -X utf8 scripts/t685_granularity.py --self-test
"""
# table:ok - a granularity comparison of one curve with itself: no arms, no lever
from __future__ import annotations

import argparse
import gzip
import glob
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from scripts.capital_floor import floor_estimate   # noqa: E402


def floors_of(hours: list) -> dict:
    """(floor_hourly, floor_daily, worst_epoch, worst_hour_utc, ratio) of one floating curve.
    The DAILY mark is the snapshot at each day's LAST hour (what a daily monitor reads), not the
    day's worst hour: an intra-day spike is invisible to it by construction - that is the thing
    being measured (T-672.2: the monitor missed the 2-hour night spike)."""
    h = np.asarray([r[0] for r in hours], dtype=np.int64)
    fl = np.asarray([np.nan if r[1] is None else float(r[1]) for r in hours],
                    dtype=np.float64)
    mg = np.asarray([np.nan if len(r) < 3 or r[2] is None else float(r[2])
                     for r in hours], dtype=np.float64)
    order = np.argsort(h)
    h, fl, mg = h[order], fl[order], mg[order]
    ok = ~np.isnan(fl)
    if not ok.any():
        return {}
    h, fl, mg = h[ok], fl[ok], mg[ok]
    est_h = floor_estimate(fl, mg, reserve_rule="so50", n_obs=1, obs_kind="час")
    day = (h // 86400)
    last_of_day = np.zeros(fl.size, dtype=bool)
    for i, d in enumerate(np.unique(day)):
        idx = np.where(day == d)[0]
        last_of_day[idx[-1]] = True
    daily_fl = fl[last_of_day]
    daily_mg = mg[last_of_day]
    est_d = floor_estimate(daily_fl, daily_mg, reserve_rule="so50",
                           n_obs=1, obs_kind="день")
    worst = int(np.nanargmin(fl))
    return {"floor_hourly": float(est_h.floor), "floor_daily": float(est_d.floor),
            "ratio_daily_over_hourly": float(est_d.floor / est_h.floor) if est_h.floor else None,
            "worst_epoch": int(h[worst]),
            "worst_hour_utc": int((h[worst] // 3600) % 24),
            "n_hours": int(h.size)}


def apply_legs(legs_dir: str, out_path: str | None) -> int:
    rows = []
    for path in sorted(glob.glob(os.path.join(legs_dir, "legs_*.json.gz"))):
        name = os.path.basename(path)
        legs = json.load(gzip.open(path, "rt", encoding="utf-8"))
        for arm, data in legs.items():
            hours = data.get("hours") or []
            if not hours:
                continue
            f = floors_of(hours)
            if not f:
                continue
            f["cell"] = f"{name} {arm}"
            rows.append(f)
    lines = ["ПРОИСХОЖДЕНИЕ: scripts/t685_granularity.py --apply logs/t667; кривые ячеек T-667 "
             "(реплика t653, 7 ног x 3 эпохи, часовые отметки [epoch, floating, margin]); "
             "единицы - пол по часовым отметкам (so50), пол по ДНЕВНЫМ СНИМКАМ на последнем часу "
             "суток (так читает дневной монитор), их отношение, час худшего часа UTC; "
             "ГРАНИЦА КОРПУСА: кривые реплики, не движка - гранулярность та же, величины нет.",
             "ячейка/рука, пол час, пол день, отношение день/час, худший час UTC, часов"]
    for f in sorted(rows, key=lambda r: (-(r["ratio_daily_over_hourly"] or 0))):
        import datetime as dt
        when = dt.datetime.fromtimestamp(f["worst_epoch"], tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
        lines.append(f"{f['cell']:32s} {f['floor_hourly']:10.0f} {f['floor_daily']:10.0f} "
                     f"{f['ratio_daily_over_hourly']:6.3f}  {f['worst_hour_utc']:02d}h ({when})  {f['n_hours']}")
    ratios = [f["ratio_daily_over_hourly"] for f in rows if f["ratio_daily_over_hourly"] is not None]
    if ratios:
        lines.append(f"медиана отношения день/час: {float(np.median(ratios)):.3f} по {len(ratios)} кривым")
    text = "\n".join(lines) + "\n"
    print(text)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


def self_test() -> int:
    hours = []
    for day in range(10):
        for hh in range(24):
            v = -100.0 * (1 + day % 3)
            if day == 5 and hh == 3:            # one 2-hour-style night spike
                v = -900.0
            hours.append([day * 86400 + hh * 3600, v, 10.0])
    f = floors_of(hours)
    assert f["worst_hour_utc"] == 3, f
    assert f["floor_hourly"] > f["floor_daily"], f   # daily marks hide the spike
    assert f["ratio_daily_over_hourly"] < 1.0, f
    print("самопроверка t685_granularity: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-685: capital-rule granularity")
    ap.add_argument("--apply", metavar="LEGS_DIR")
    ap.add_argument("--out", metavar="REPORT")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.apply:
        return apply_legs(args.apply, args.out)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
