# -*- coding: utf-8 -*-
"""T55 (offline half): SESSION SPREAD MAP - per-instrument hour-of-day
spread statistics from the local tick cache.

    python -X utf8 scripts/spread_hours_map.py
    python -X utf8 scripts/spread_hours_map.py --symbols EURGBP,USDCAD \\
        --from 2025-01-01 --to 2025-03-01 --out run_catalog/T55_SPREAD_MAP/smoke

Produces, per symbol and per UTC hour (0-23): median / p75 / p95 spread in
pips and the hour's share of ticks; plus the symbol's overall median spread
and median daily range (pips) for normalization. The deliverable for the
A/B step ("do not open the first knee in the worst spread hours") is the
list of BAD HOURS - hours whose median spread is >= --factor (default 1.5)
times the symbol's overall median - with their share of ticks, rollover
hours flagged explicitly.

Design notes (why it looks the way it does):
  * Streaming: row groups are read one at a time and folded into fixed-size
    histograms (24 x 100001 int64 = ~19 MB), so RSS stays flat no matter how
    many ticks the window holds. Quantiles are computed EXACTLY from the
    histogram (spread is discrete in points; bins are 0.1 point).
  * Cached tick times are SERVER time (EET/EEST - see scripts/kmk_timing.py
    "Times are SERVER (EET)" and scripts/patch_cross_gap.py). The map is
    requested in UTC, so times are converted DST-aware via Europe/Bucharest
    (EU transition rules, matches the broker's EET/EEST). A flat +2 or +3
    would smear every boundary by an hour for half the year.
  * Rollover: 00:00 server = 21:00 UTC in summer, 22:00 UTC in winter, so
    UTC hours 21 and 22 are flagged as rollover hours.
  * Zero/negative spreads are excluded from spread quantiles (they are tick
    plumbing, not quotable prices - see barrier_screen.py's rationale) but
    kept in the per-hour tick-count shares; their share is reported.
  * Data before 2023-03 sits behind the spread seam (source switch, see
    spread_seam.py / STATE 06.08) - hence the default --from 2023-03-01.
    Anything measured across the seam mixes two cost regimes.

Row-group pruning uses parquet column statistics on `time`, so a short
--from/--to window reads only the groups that overlap it.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "tick_cache")
NAME = re.compile(r"^([A-Z0-9]{6})_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_")

DEFAULT_SYMBOLS = ("EURCAD,USDCAD,GBPUSD,GBPJPY,AUDCAD,"
                   "GBPCHF,EURGBP,EURCHF,GBPCAD,NZDCAD")
DEFAULT_FROM = "2023-03-01"          # spread seam of 2023-03 (STATE 06.08)
SERVER_TZ_DEFAULT = "Europe/Bucharest"   # broker EET/EEST, EU DST rules
ROLLOVER_UTC_HOURS = (21, 22)        # 00:00 server = 21 UTC summer / 22 UTC winter

BIN_PER_POINT = 10                   # histogram resolution: 0.1 point
MAX_BIN = 100_000                    # 10000 points; wider spreads clip here
NS_PER_DAY = 86_400_000_000_000


# ------------------------------------------------------------- time helpers
def to_utc_index(times, server_tz: str) -> pd.DatetimeIndex:
    """Naive cache timestamps (server time) -> tz-aware UTC DatetimeIndex.

    DST-aware: EET/EEST via zoneinfo. Ambiguous times (the repeated
    fall-back hour, one hour per year) are resolved as DST; nonexistent
    times (spring-forward gap) are shifted forward. Both affect a
    negligible sliver of ticks and only twice a year.
    """
    idx = pd.DatetimeIndex(times)
    if idx.tz is not None:
        return idx.tz_convert("UTC")
    if not server_tz or server_tz.upper() == "UTC":
        return idx.tz_localize("UTC")
    try:
        loc = idx.tz_localize(server_tz, ambiguous=True,
                              nonexistent="shift_forward")
    except Exception:  # noqa: BLE001 - older pandas: scalar ambiguous unsupported
        loc = idx.tz_localize(server_tz,
                              ambiguous=np.ones(len(idx), dtype=bool),
                              nonexistent="shift_forward")
    return loc.tz_convert("UTC")


# ------------------------------------------------------------ histogram math
def quantile_from_hist(row: np.ndarray, q: float) -> int | None:
    """Exact lower-quantile bin index from an integer histogram row."""
    total = int(row.sum())
    if total <= 0:
        return None
    target = max(1, int(np.ceil(q * total)))
    cum = np.cumsum(row)
    return int(np.searchsorted(cum, target, side="left"))


def bin_to_pips(b: int | None, point: float, pip: float) -> float | None:
    if b is None:
        return None
    return b * point / (BIN_PER_POINT * pip)


def find_bad_hours(hours: list[dict], overall_median_pips: float | None,
                   factor: float = 1.5,
                   min_share: float = 0.0005) -> tuple[list[int], float]:
    """Bad hours = median hourly spread >= factor x overall median.

    Hours with no ticks (median is None) or with a vanishing tick share
    (< min_share - not enough data to judge) never qualify. Returns the
    sorted hour list and their combined share of ticks.
    """
    if overall_median_pips is None or overall_median_pips <= 0:
        return [], 0.0
    bad, share = [], 0.0
    for h in hours:
        med = h.get("median_pips")
        if med is None or h.get("share", 0.0) < min_share:
            continue
        if med >= factor * overall_median_pips:
            bad.append(int(h["hour"]))
            share += float(h.get("share", 0.0))
    return sorted(bad), share


# --------------------------------------------------------------- aggregator
class SpreadHourAgg:
    """Streaming per-UTC-hour spread aggregator (fixed memory).

    Feed time-sorted chunks via add(); result() yields per-hour medians /
    p75 / p95 in pips, tick shares, the overall median and the median daily
    range. Pure in-memory - unit-testable on synthetic ticks.
    """

    def __init__(self, point: float, pip: float,
                 server_tz: str = SERVER_TZ_DEFAULT):
        self.point, self.pip, self.server_tz = float(point), float(pip), server_tz
        self.hist = np.zeros((24, MAX_BIN + 1), dtype=np.int64)
        self.hour_ticks = np.zeros(24, dtype=np.int64)
        self.zero_ticks = 0
        self.day_range: dict[int, list[float]] = {}   # UTC day ord -> [lo, hi]

    def add(self, times, bid, ask) -> None:
        bid = np.asarray(bid, dtype=np.float64)
        ask = np.asarray(ask, dtype=np.float64)
        if len(bid) == 0:
            return
        idx = to_utc_index(times, self.server_tz)
        hours = np.asarray(idx.hour, dtype=np.int64)
        self.hour_ticks += np.bincount(hours, minlength=24)

        spread = ask - bid
        pos = spread > 0
        self.zero_ticks += int((~pos).sum())
        if pos.any():
            bins = np.rint(spread[pos] / self.point * BIN_PER_POINT).astype(np.int64)
            np.clip(bins, 0, MAX_BIN, out=bins)
            flat = hours[pos] * (MAX_BIN + 1) + bins
            self.hist += np.bincount(
                flat, minlength=24 * (MAX_BIN + 1)).reshape(24, MAX_BIN + 1)

        ok = (bid > 0) & (ask > 0)
        if ok.any():
            mid = (bid[ok] + ask[ok]) / 2.0
            days = idx.asi8[ok] // NS_PER_DAY
            if len(days) > 1 and (np.diff(days) < 0).any():
                # unsorted chunk (should not happen in the cache) - safe path
                s = pd.Series(mid, index=days)
                g = s.groupby(level=0)
                uniq = g.max().index.to_numpy()
                hi, lo = g.max().to_numpy(), g.min().to_numpy()
            else:
                uniq, first = np.unique(days, return_index=True)
                hi = np.maximum.reduceat(mid, first)
                lo = np.minimum.reduceat(mid, first)
            for d, h, l in zip(uniq.tolist(), hi.tolist(), lo.tolist()):
                cur = self.day_range.get(int(d))
                if cur is None:
                    self.day_range[int(d)] = [l, h]
                else:
                    cur[0] = min(cur[0], l)
                    cur[1] = max(cur[1], h)

    def result(self, factor: float = 1.5,
               min_share: float = 0.0005) -> dict:
        total_ticks = int(self.hour_ticks.sum())
        total_hist = self.hist.sum(axis=0)
        overall_med = bin_to_pips(quantile_from_hist(total_hist, 0.5),
                                  self.point, self.pip)
        hours = []
        for h in range(24):
            row = self.hist[h]
            n = int(self.hour_ticks[h])
            entry = {
                "hour": h,
                "ticks": n,
                "share": (n / total_ticks) if total_ticks else 0.0,
                "median_pips": bin_to_pips(quantile_from_hist(row, 0.5),
                                           self.point, self.pip),
                "p75_pips": bin_to_pips(quantile_from_hist(row, 0.75),
                                        self.point, self.pip),
                "p95_pips": bin_to_pips(quantile_from_hist(row, 0.95),
                                        self.point, self.pip),
                "rollover": h in ROLLOVER_UTC_HOURS,
                "server_hour_winter": (h + 2) % 24,
                "server_hour_summer": (h + 3) % 24,
            }
            hours.append(entry)
        ranges = [(hi - lo) / self.pip for lo, hi in self.day_range.values()
                  if hi > lo]
        med_range = float(np.median(ranges)) if ranges else None
        bad, bad_share = find_bad_hours(hours, overall_med, factor, min_share)
        return {
            "ticks_total": total_ticks,
            "zero_spread_share": (self.zero_ticks / total_ticks)
                                 if total_ticks else 0.0,
            "overall_median_pips": overall_med,
            "median_daily_range_pips": med_range,
            "days_seen": len(self.day_range),
            "hours": hours,
            "bad_hours_utc": bad,
            "bad_hours_tick_share": bad_share,
            "bad_hours_rollover": [h for h in bad if h in ROLLOVER_UTC_HOURS],
            "bad_hour_threshold_pips": (factor * overall_med)
                                       if overall_med is not None else None,
        }


# ------------------------------------------------------------- cache access
def load_pip(symbol: str) -> tuple[float, float, str]:
    """(pip, point, source). spec.json when present; naming fallback else."""
    spec_path = os.path.join(CACHE, symbol, "spec.json")
    if os.path.exists(spec_path):
        with open(spec_path, encoding="utf-8") as fh:
            spec = json.load(fh)
        point = float(spec["point"])
        digits = int(spec["digits"])
        pip = point * 10.0 if digits in (3, 5) else point
        return pip, point, "spec.json"
    pip = 0.01 if (symbol.endswith("JPY") or symbol.startswith("XAU")) else 0.0001
    return pip, pip / 10.0, "fallback(имя символа)"


def pick_window(symbol: str, d_from: datetime,
                d_to: datetime | None) -> tuple[str, datetime, datetime] | None:
    """The cached window with the largest overlap of the requested range.

    Ties break toward the wider window (same choice a study would make).
    """
    best = None
    for p in glob.glob(os.path.join(CACHE, "*.parquet")):
        if p.endswith("_rates.parquet"):
            continue
        m = NAME.match(os.path.basename(p))
        if not m or m.group(1) != symbol:
            continue
        f0 = datetime.fromisoformat(m.group(2))
        f1 = datetime.fromisoformat(m.group(3))
        hi = min(f1, d_to) if d_to else f1
        overlap = (hi - max(f0, d_from)).days
        width = (f1 - f0).days
        if overlap <= 0:
            continue
        key = (overlap, width)
        if best is None or key > best[0]:
            best = (key, p, f0, f1)
    if best is None:
        return None
    return best[1], best[2], best[3]


def stream_symbol(path: str, agg: SpreadHourAgg, d_from: datetime,
                  d_to: datetime, stride: int = 1) -> tuple[int, int]:
    """Fold every row group overlapping [d_from, d_to) into agg.

    Bounds are applied in server time as stored (a <=3h edge slack vs UTC -
    irrelevant for a map aggregated over months). Returns (groups_read,
    groups_failed).
    """
    import pyarrow.parquet as pq
    f = pq.ParquetFile(path)
    n_rg = f.metadata.num_row_groups
    lo = pd.Timestamp(d_from)
    hi = pd.Timestamp(d_to)
    read = failed = 0
    for i in range(0, n_rg, max(1, stride)):
        try:
            st = f.metadata.row_group(i).column(0).statistics
            if st is not None and st.min is not None and st.max is not None:
                if pd.Timestamp(st.max) < lo or pd.Timestamp(st.min) >= hi:
                    continue
        except Exception:  # noqa: BLE001 - no stats -> read and mask anyway
            pass
        try:
            t = f.read_row_group(i, columns=["time", "bid", "ask"]).to_pandas()
        except Exception:  # noqa: BLE001 - one bad group must not kill the symbol
            failed += 1
            continue
        tm = t["time"].to_numpy()
        mask = (tm >= np.datetime64(lo)) & (tm < np.datetime64(hi))
        if mask.any():
            agg.add(tm[mask], t["bid"].to_numpy()[mask],
                    t["ask"].to_numpy()[mask])
            read += 1
    return read, failed


# ------------------------------------------------------------------ reports
def fmt(v: float | None, w: int = 7, prec: int = 2) -> str:
    return f"{v:{w}.{prec}f}" if v is not None else " " * (w - 4) + "нет "


def render_report(payload: dict) -> str:
    """RUSSIAN report: table per symbol + cross-symbol worst-hours summary."""
    p = payload["params"]
    out = []
    out.append("СЕССИОННАЯ КАРТА СПРЕДА (Т55, оффлайн-половина)")
    out.append(f"период: {p['from']} .. {p['to'] or 'конец кэша (по символу)'}, "
               f"часы UTC")
    out.append(f"порог плохого часа: медиана часа >= {p['factor']}x медианы "
               f"символа за период")
    out.append("время кэша серверное (EET/EEST), переведено в UTC с учётом "
               "перехода на летнее время;")
    out.append("ролловер 00:00 сервера = 21 UTC летом / 22 UTC зимой - часы "
               "21-22 UTC помечены как ролловерные.")
    out.append("нулевые спреды исключены из квантилей (это не котируемая "
               "цена), но входят в доли тиков.")
    out.append("")

    for sym in payload["symbols_order"]:
        rec = payload["symbols"][sym]
        if "error" in rec:
            out.append(f"=== {sym}: {rec['error']} ===")
            out.append("")
            continue
        st = rec["stats"]
        out.append(f"=== {sym} (файл {os.path.basename(rec['file'])}, "
                   f"пипс {rec['pip']:g}) ===")
        out.append(f"окно данных: {rec['effective_from']} .. "
                   f"{rec['effective_to']}; тиков {st['ticks_total']}; "
                   f"дней {st['days_seen']}; нулевых спредов "
                   f"{st['zero_spread_share'] * 100:.1f}%")
        out.append(f"медиана спреда за период: "
                   f"{fmt(st['overall_median_pips'], 5).strip()} пипс; "
                   f"медианный дневной ход: "
                   f"{fmt(st['median_daily_range_pips'], 7, 1).strip()} пипс")
        out.append("час UTC | медиана | p75    | p95    | доля тиков | флаги")
        for h in st["hours"]:
            flags = []
            if h["hour"] in st["bad_hours_utc"]:
                flags.append("ПЛОХОЙ")
            if h["rollover"]:
                flags.append("ролловер")
            if h["ticks"] == 0:
                flags.append("нет тиков")
            out.append(f"  {h['hour']:5d} | {fmt(h['median_pips'])} | "
                       f"{fmt(h['p75_pips'], 6)} | {fmt(h['p95_pips'], 6)} | "
                       f"{h['share'] * 100:9.2f}% | {', '.join(flags)}")
        if st["bad_hours_utc"]:
            hrs = ", ".join(str(h) for h in st["bad_hours_utc"])
            out.append(f"плохие часы UTC (порог "
                       f"{fmt(st['bad_hour_threshold_pips'], 5).strip()} пипс): "
                       f"{hrs}; доля тиков в них "
                       f"{st['bad_hours_tick_share'] * 100:.1f}%")
            if st["bad_hours_rollover"]:
                ro = ", ".join(str(h) for h in st["bad_hours_rollover"])
                out.append(f"из них ролловерные: {ro}")
        else:
            out.append("плохих часов по порогу нет")
        out.append("")

    # cross-symbol summary
    counts = {h: [] for h in range(24)}
    n_ok = 0
    for sym in payload["symbols_order"]:
        rec = payload["symbols"][sym]
        if "error" in rec:
            continue
        n_ok += 1
        for h in rec["stats"]["bad_hours_utc"]:
            counts[h].append(sym)
    out.append("=== СВОДКА: худшие часы по всем символам ===")
    ranked = sorted((h for h in counts if counts[h]),
                    key=lambda h: (-len(counts[h]), h))
    if not ranked:
        out.append("ни один час не плох сразу у нескольких символов")
    for h in ranked:
        tag = " (ролловер)" if h in ROLLOVER_UTC_HOURS else ""
        out.append(f"час {h:2d} UTC{tag}: плохой у {len(counts[h])}/{n_ok} "
                   f"символов ({', '.join(counts[h])})")
    out.append("")
    out.append("читать: это карта ИЗДЕРЖЕК, не входной фильтр (те опровергнуты"
               " - 1.5 отчёта гипотез). Следующий шаг Т55 - заданный A/B "
               "«не открывать ПЕРВОЕ колено в плохие часы» на 2-3 профилях; "
               "плохие часы брать из bad_hours_utc в JSON рядом. Перевод в "
               "серверные часы для конфига: зимой +2, летом +3 (поля "
               "server_hour_winter/summer в JSON).")
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--symbols", default=DEFAULT_SYMBOLS,
                    help="comma-separated; XAUUSD only when explicitly asked "
                         "(302M ticks)")
    ap.add_argument("--from", dest="date_from", default=DEFAULT_FROM,
                    help="start date; default 2023-03-01 (spread seam)")
    ap.add_argument("--to", dest="date_to", default=None,
                    help="end date; default = cache end per symbol")
    ap.add_argument("--out", default=os.path.join("run_catalog",
                                                  "T55_SPREAD_MAP"))
    ap.add_argument("--factor", type=float, default=1.5,
                    help="bad hour = median >= factor x overall median")
    ap.add_argument("--min-share", type=float, default=0.0005,
                    help="hours with a smaller tick share are never 'bad'")
    ap.add_argument("--stride", type=int, default=1,
                    help="read every Nth row group (1 = all, exact map)")
    ap.add_argument("--server-tz", default=SERVER_TZ_DEFAULT,
                    help="tz of cached timestamps; 'UTC' disables conversion")
    args = ap.parse_args()

    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    d_from = datetime.fromisoformat(args.date_from)
    d_to = datetime.fromisoformat(args.date_to) if args.date_to else None

    out_dir = args.out if os.path.isabs(args.out) else os.path.join(ROOT, args.out)
    os.makedirs(out_dir, exist_ok=True)

    payload = {
        "task": "T55 session spread map (offline half)",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "params": {"from": args.date_from, "to": args.date_to,
                   "factor": args.factor, "min_share": args.min_share,
                   "stride": args.stride, "server_tz": args.server_tz,
                   "rollover_utc_hours": list(ROLLOVER_UTC_HOURS)},
        "symbols_order": symbols,
        "symbols": {},
    }

    for sym in symbols:
        win = pick_window(sym, d_from, d_to)
        if win is None:
            print(f"{sym}: в кэше нет окна, пересекающего "
                  f"{args.date_from}..{args.date_to or 'конец'}", flush=True)
            payload["symbols"][sym] = {
                "error": "нет данных в кэше на запрошенном окне"}
            continue
        path, f0, f1 = win
        eff_from = max(f0, d_from)
        eff_to = min(f1, d_to) if d_to else f1
        pip, point, pip_src = load_pip(sym)
        print(f"{sym}: файл {os.path.basename(path)}, окно "
              f"{eff_from.date()}..{eff_to.date()}, пипс {pip:g} ({pip_src})",
              flush=True)
        agg = SpreadHourAgg(point, pip, args.server_tz)
        read, failed = stream_symbol(path, agg, eff_from, eff_to, args.stride)
        st = agg.result(args.factor, args.min_share)
        del agg
        if st["ticks_total"] == 0:
            payload["symbols"][sym] = {
                "error": f"групп прочитано {read}, тиков в окне 0"}
            print(f"  {sym}: тиков в окне нет", flush=True)
            continue
        payload["symbols"][sym] = {
            "file": os.path.basename(path),
            "cache_window": [str(f0.date()), str(f1.date())],
            "effective_from": str(eff_from.date()),
            "effective_to": str(eff_to.date()),
            "pip": pip, "point": point, "pip_source": pip_src,
            "row_groups_read": read, "row_groups_failed": failed,
            "stats": st,
        }
        bad = ", ".join(str(h) for h in st["bad_hours_utc"]) or "нет"
        print(f"  тиков {st['ticks_total']}, медиана "
              f"{st['overall_median_pips']:.2f} пипс, плохие часы UTC: {bad} "
              f"(доля тиков {st['bad_hours_tick_share'] * 100:.1f}%)",
              flush=True)

    json_path = os.path.join(out_dir, "spread_map.json")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    report_path = os.path.join(out_dir, "report.txt")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(render_report(payload))
    print(f"\nJSON: {json_path}\nотчёт: {report_path}", flush=True)


if __name__ == "__main__":
    main()
