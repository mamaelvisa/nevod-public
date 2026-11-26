# -*- coding: utf-8 -*-
"""T-569: THE FOOTPRINT OF THE LIVE FLEET - memory per bot process, state folders and write load against the VPS budget.

WHY. The operator, 07.10: the live bots are not the lean, VPS-sized bots that were meant. Measured that day (read-only): 14 bot processes hold 2.7 GB of RAM (114-348 MB each), and the
size of a process follows the size of its snapshot almost one to one (the per-tick floating curve of the engine lives in memory AND is rewritten whole into snapshot.pkl every 30 s); the
tape ticks.bin of every bot keeps every tick since the bot started (24 bytes a tick, about 41 MB a day for the fleet) and never rotates. The VPS plan (docs/VPS_MIGRATION_PLAN.md,
section 2) budgets about 3 GB of RAM for everything that moves. The number must stand in front of the eyes at the start of every session, not wait for someone to measure it.

    python -X utf8 scripts/bot_footprint.py            # the table: one row per bot process
    python -X utf8 scripts/bot_footprint.py --brief    # the lines the session briefing prints
    python -X utf8 scripts/bot_footprint.py --self-test

The state folder of a process is read from the 'state_dir' of the config on its command line (the folder names do not always match the config names: alfa_eurcad lives in
bot_state_alfa_eurcad_t239). Nothing is opened but file sizes and process counters: no snapshot is read (a reader that holds the file makes the bot's os.replace fail, driver.py)."""
# table:ok - a monitoring table of sizes and counters, no arms and no verdict between configs
from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

LIVE_ROOT = "C:/MT5Live"
BOTS_BUDGET_MB = 2365.0         # docs/VPS_MIGRATION_PLAN.md section 2: about 3 GB without the OS for everything that moves, minus the terminals (235 MB) and the helpers (~400 MB)
HORIZON_DAYS = 30.0             # the forecast looks this far ahead
FIT_MIN_POINTS = 4              # a line through fewer processes is not a model
FIT_MIN_SPREAD_MB = 5.0         # snapshots all of one size (after T-557: about 0.1 MB each) carry no slope: the model is not used
FIT_MIN_R2 = 0.90               # the forecast is printed only when the line explains the processes
CURVE_OFF_MB = 1.0              # a snapshot below this has no per-tick curve in it
SAMPLES = 4                     # readings of every process per run (see bot_processes: the save of the snapshot makes memory spike)
SAMPLE_GAP_S = 3.0
TICK_BYTES = 24                 # python_bridge/live/tape.py: (int64 time_msc, float64 bid, float64 ask)
LOG_FILES = ("alerts.log", "stdout.log", "wal.jsonl", "journal.jsonl", "history.json")


def mb(n) -> float:
    return n / 1e6


def norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(p))


# ------------------------------------------------------------------ processes
def bot_processes(procs=None, samples: int = SAMPLES, gap_s: float = SAMPLE_GAP_S) -> list:
    """[{pid, config, state_dir, rss_mb, rss_peak_mb, private_mb, up_h}] for every live_bot_demo.py process.

    A bot's memory is NOT flat: the snapshot save pickles every curve array through a transient copy, so a process spikes by one to three array sizes for a second or two every 30 s
    (07.10 series, 24 samples of 10 s: the bot with a 268 MB snapshot sat at 364 MB and was caught at 432, 498 and 566 MB). One reading is therefore a random phase of that cycle. So the
    processes are read `samples` times `gap_s` apart: rss_mb is the LOWEST reading (the standing size), rss_peak_mb the highest seen. (A reading can also be LOW: the first reading of that day, 2.7 GB
    at 07:33, was 0.23 GB below the 2.93 GB that every later reading agreed on; the cause is not established - the operating system trimming idle working sets is the suspect.)
    `procs` (tests): dicts {pid, cmdline, rss | rss_samples, private, age_s}; None = look at the machine with psutil."""
    if procs is None:
        import time
        import psutil
        found = []
        now = time.time()
        for p in psutil.process_iter(["pid", "cmdline", "create_time"]):
            cl = p.info.get("cmdline") or []
            if any("live_bot_demo.py" in c for c in cl):
                found.append({"p": p, "cmdline": cl, "age_s": now - p.info["create_time"], "rss_samples": []})
        for k in range(max(1, samples)):
            if k:
                time.sleep(gap_s)
            for f in found:
                try:
                    f["rss_samples"].append(f["p"].memory_info().rss)
                except Exception:                              # noqa: BLE001 - a process that vanished between two readings keeps the readings it has
                    pass
        procs = []
        for f in found:
            if not f["rss_samples"]:
                continue                                       # gone before the first reading: not a row
            try:
                priv = getattr(f["p"].memory_full_info(), "uss", f["rss_samples"][-1])
            except Exception:                                  # noqa: BLE001
                priv = f["rss_samples"][-1]
            procs.append({"pid": f["p"].pid, "cmdline": f["cmdline"], "rss_samples": f["rss_samples"], "private": priv, "age_s": f["age_s"]})
    out = []
    for p in procs:
        cl = " ".join(p["cmdline"]) if isinstance(p["cmdline"], list) else p["cmdline"]
        m = re.search(r"--config\s+(\S+)", cl)
        cfg = m.group(1) if m else ""
        state_dir = ""
        try:
            with open(cfg, encoding="utf-8") as f:
                state_dir = json.load(f).get("state_dir", "")
        except (OSError, ValueError):
            pass
        seq = p.get("rss_samples") or [p["rss"]]
        out.append({"pid": p["pid"], "config": cfg, "state_dir": norm(state_dir) if state_dir else "", "rss_mb": mb(min(seq)), "rss_peak_mb": mb(max(seq)), "private_mb": mb(p["private"]), "up_h": p["age_s"] / 3600.0})
    return out


# ------------------------------------------------------------------ state folders
def folder_stats(state_dir: str) -> dict:
    """Sizes of what a bot keeps in its folder: snapshot, tape (the active ticks.bin and the finished days under tape/), logs and the rest (bytes)."""
    import tape_files as TF
    sizes = {"snapshot": 0, "tape": 0, "logs": 0, "other": 0}
    if not state_dir or not os.path.isdir(state_dir):
        return sizes
    for root, _dirs, files in os.walk(state_dir):
        for f in files:
            try:
                n = os.path.getsize(os.path.join(root, f))
            except OSError:
                continue
            if f == "snapshot.pkl":
                sizes["snapshot"] += n
            elif f == "snapshot.pkl.tmp":
                sizes["other"] += n                              # the half-written copy the next save replaces
            elif f == "ticks.bin" or (os.path.basename(root) == "tape" and TF.is_day_name(f)):      # T-570: the finished days of the tape sit under tape/
                sizes["tape"] += n
            elif f in LOG_FILES:
                sizes["logs"] += n
            else:
                sizes["other"] += n
    return sizes


# ------------------------------------------------------------------ the model: process memory follows the snapshot
def fit_line(xs: list, ys: list) -> dict | None:
    """Least squares y = a + b x over the processes; None when the line is not a model (too few points, no spread in x)."""
    n = len(xs)
    if n < FIT_MIN_POINTS or (max(xs) - min(xs)) < FIT_MIN_SPREAD_MB:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    b = sxy / sxx
    a = my - b * mx
    ss_tot = sum((y - my) ** 2 for y in ys)
    ss_res = sum((y - (a + b * x)) ** 2 for x, y in zip(xs, ys))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    return {"a": a, "b": b, "r2": r2}


def capacity_ticks(ticks: int) -> int:
    import snapshot_growth as SG
    return SG.capacity_ticks(ticks)


def projected_snapshot_mb(now_mb: float, ticks: int | None, rate: float | None, days: float) -> float:
    """The snapshot after `days`: a snapshot with a per-tick curve doubles when the tick count passes its capacity; one without (below CURVE_OFF_MB) does not grow."""
    if now_mb < CURVE_OFF_MB or not ticks or not rate:
        return now_mb
    cap_now, cap_then = capacity_ticks(ticks), capacity_ticks(int(ticks + rate * days))
    return now_mb * cap_then / float(cap_now)


# ------------------------------------------------------------------ the fleet
def fleet(root: str = LIVE_ROOT, procs=None, growth_rows=None, days: float = HORIZON_DAYS, samples: int = SAMPLES, gap_s: float = SAMPLE_GAP_S) -> dict:
    """One dict: the rows (process joined to its folder), the totals, the fit of RSS against the snapshot and the forecast."""
    rows = []
    gr = {os.path.normcase(os.path.normpath(r["name"])): r for r in (growth_rows if growth_rows is not None else _growth_rows(root))}
    for p in bot_processes(procs, samples, gap_s):
        st = folder_stats(p["state_dir"])
        g = gr.get(os.path.normcase(os.path.basename(p["state_dir"].rstrip("/\\"))))
        row = dict(p, snapshot_mb=mb(st["snapshot"]), tape_mb=mb(st["tape"]), logs_mb=mb(st["logs"]), other_mb=mb(st["other"]),
                   ticks=g["ticks"] if g else None, rate=g["rate"] if g else None)
        row["name"] = os.path.basename(p["state_dir"].rstrip("/\\")).replace("bot_state_", "") or os.path.basename(p["config"])
        row["snapshot_future_mb"] = projected_snapshot_mb(row["snapshot_mb"], row["ticks"], row["rate"], days)
        row["tape_per_day_mb"] = mb((row["rate"] or 0.0) * TICK_BYTES)
        rows.append(row)
    rows.sort(key=lambda r: -r["rss_mb"])
    fit = fit_line([r["snapshot_mb"] for r in rows], [r["rss_mb"] for r in rows])
    tot = {k: sum(r[k] for r in rows) for k in ("rss_mb", "private_mb", "snapshot_mb", "tape_mb", "logs_mb", "other_mb", "tape_per_day_mb", "snapshot_future_mb")}
    spike = max(rows, key=lambda r: r["rss_peak_mb"] - r["rss_mb"], default=None)
    tot["spike_mb"] = (spike["rss_peak_mb"] - spike["rss_mb"]) if spike else 0.0
    tot["spike_name"] = spike["name"] if spike else ""
    forecast = None
    if fit and fit["r2"] >= FIT_MIN_R2:
        forecast = sum(r["rss_mb"] + fit["b"] * (r["snapshot_future_mb"] - r["snapshot_mb"]) for r in rows)
    elif rows and all(r["snapshot_mb"] < CURVE_OFF_MB for r in rows):
        forecast = tot["rss_mb"]                                    # no per-tick curve anywhere: nothing in the snapshot grows
    return {"rows": rows, "total": tot, "fit": fit, "forecast_rss_mb": forecast, "days": days, "budget_mb": BOTS_BUDGET_MB}


def _growth_rows(root: str) -> list:
    try:
        import snapshot_growth as SG
        return SG.rows(root)
    except Exception:                                              # noqa: BLE001 - the footprint is still printed without the tick rates
        return []


def render(f: dict, brief: bool = False) -> list:
    rows, t = f["rows"], f["total"]
    if not rows:
        return ["оболочка ботов: работающих процессов live_bot_demo.py нет"]
    L = []
    pct = 100.0 * t["rss_mb"] / f["budget_mb"]
    L.append("ОБОЛОЧКА БОТОВ (T-569): %d процессов, ОЗУ в покое %.2f ГБ из доли ботов в плане VPS %.1f ГБ (%.0f%%), при записи снимка скачок до +%.0f МБ (%s); снимки %.2f ГБ (пишутся целиком каждые 30 с), ленты %.2f ГБ (+%.0f МБ в сутки), журналы %.0f МБ" % (
        len(rows), t["rss_mb"] / 1000.0, f["budget_mb"] / 1000.0, pct, t["spike_mb"], t["spike_name"], t["snapshot_mb"] / 1000.0, t["tape_mb"] / 1000.0, t["tape_per_day_mb"], t["logs_mb"]))
    fit = f["fit"]
    if f["forecast_rss_mb"] is not None:
        fc = f["forecast_rss_mb"]
        model = ("модель: ОЗУ = %.0f МБ + %.2f x снимок, R2 %.2f, по %d процессам сегодня" % (fit["a"], fit["b"], fit["r2"], len(rows))) if fit else "в снимках нет кривой по тикам, они не растут"
        L.append("  через %.0f сут ОЗУ ботов %.2f ГБ (%.0f%% доли ботов; %s)%s" % (f["days"], fc / 1000.0, 100.0 * fc / f["budget_mb"], model, "  <- ВЫШЕ ДОЛИ БОТОВ В ПЛАНЕ VPS" if fc > f["budget_mb"] else ""))
    elif fit:
        L.append("  прогноз ОЗУ не печатается: линия ОЗУ-от-снимка объясняет процессы слабо (R2 %.2f < %.2f)" % (fit["r2"], FIT_MIN_R2))
    if brief:
        return L
    L.append("%-26s %6s %9s %9s %9s %10s %9s %9s %7s" % ("бот", "pid", "покой МБ", "пик МБ", "своё МБ", "снимок МБ", "лента МБ", "журналы МБ", "жив ч"))
    for r in rows:
        L.append("%-26s %6d %9.0f %9.0f %9.0f %10.1f %9.1f %9.1f %7.1f" % (r["name"][:26], r["pid"], r["rss_mb"], r["rss_peak_mb"], r["private_mb"], r["snapshot_mb"], r["tape_mb"], r["logs_mb"], r["up_h"]))
    return L


# ------------------------------------------------------------------ self-test
def self_test() -> int:
    import tempfile
    n = 0

    def check(c, m):
        nonlocal n
        n += 1
        assert c, m
    # the line: exact on exact data, refused when it is not a model
    xs = [33.6, 67.2, 134.3, 268.5, 67.2, 134.3]
    fit = fit_line(xs, [83.0 + 0.96 * x for x in xs])
    check(fit and abs(fit["a"] - 83.0) < 1e-6 and abs(fit["b"] - 0.96) < 1e-9 and fit["r2"] > 0.999999, fit)
    check(fit_line([0.1] * 6, [90.0, 95.0, 100.0, 85.0, 91.0, 99.0]) is None, "snapshots of one size carry no slope")
    check(fit_line([10.0, 200.0, 300.0], [1.0, 2.0, 3.0]) is None, "three points are not a model")
    noisy = fit_line([10.0, 20.0, 30.0, 40.0, 50.0], [100.0, 500.0, 120.0, 480.0, 110.0])
    check(noisy and noisy["r2"] < FIT_MIN_R2, noisy)
    # the doubling of the snapshot: a curve snapshot doubles when ticks pass the capacity, a compact one never grows
    check(abs(projected_snapshot_mb(134.3, 4_000_000, 100_000.0, 30.0) - 268.6) < 0.1, projected_snapshot_mb(134.3, 4_000_000, 100_000.0, 30.0))   # 4.0M + 3.0M = 7.0M -> capacity 8.39M (x2)
    check(projected_snapshot_mb(134.3, 2_500_000, 10_000.0, 30.0) == 134.3 * 4194304 / capacity_ticks(2_500_000), "no doubling while the capacity holds")
    check(projected_snapshot_mb(0.11, 4_000_000, 100_000.0, 30.0) == 0.11, "a compact snapshot does not grow")
    check(projected_snapshot_mb(134.3, None, None, 30.0) == 134.3, "without a tick rate there is no forecast: the snapshot as it is")
    with tempfile.TemporaryDirectory() as td:
        cfgs, procs = [], []
        for i, (name, snap_mb, tape_mb) in enumerate((("a", 10.0, 6.0), ("b", 20.0, 12.0), ("c", 40.0, 18.0), ("d", 80.0, 36.0), ("e", 20.0, 9.0))):
            sd = os.path.join(td, "bot_state_" + name + ("_t239" if name == "c" else ""))        # a folder name that does not match the config name
            os.makedirs(sd)
            for fn, size in (("snapshot.pkl", int(snap_mb * 1e6)), ("ticks.bin", int(tape_mb * 1e6)), ("alerts.log", 1_000_000), ("stdout.log", 100_000), ("snapshot.pkl.tmp", 50_000)):
                with open(os.path.join(sd, fn), "wb") as fh:
                    fh.truncate(size)
            cfg = os.path.join(td, "live_family_%s.json" % name)
            with open(cfg, "w", encoding="utf-8") as fh:
                json.dump({"state_dir": sd}, fh)
            procs.append({"pid": 100 + i, "cmdline": ["python", "scripts/live_bot_demo.py", "--config", cfg], "rss": int((83.0 + 0.96 * snap_mb) * 1e6), "private": int((60.0 + 0.96 * snap_mb) * 1e6), "age_s": 3600.0 * (i + 1)})
        procs.append({"pid": 999, "cmdline": ["python", "scripts/live_bot_demo.py", "--config", os.path.join(td, "missing.json")], "rss": 90_000_000, "private": 70_000_000, "age_s": 10.0})
        growth = [{"name": "bot_state_" + nm, "ticks": tk, "rate": rt} for nm, tk, rt in (("a", 900_000, 90_000.0), ("b", 1_900_000, 200_000.0), ("c_t239", 3_000_000, 100_000.0), ("d", 5_900_000, 145_000.0), ("e", 1_100_000, 90_000.0))]
        f = fleet(td, procs, growth, 30.0)
        by = {r["name"]: r for r in f["rows"]}
        check(len(f["rows"]) == 6 and "c_t239" in by, [r["name"] for r in f["rows"]])
        check(abs(by["c_t239"]["snapshot_mb"] - 40.0) < 0.01 and abs(by["c_t239"]["tape_mb"] - 18.0) < 0.01 and abs(by["a"]["logs_mb"] - 1.1) < 0.01, "the folder comes from the config's state_dir")
        check(abs(by["a"]["other_mb"] - 0.05) < 1e-6, "the half-written copy is 'other', not a second snapshot")
        orphan = [r for r in f["rows"] if r["state_dir"] == ""]
        check(len(orphan) == 1 and orphan[0]["snapshot_mb"] == 0.0 and orphan[0]["pid"] == 999, "a process whose config cannot be read is a row without a folder, not a crash")
        check(abs(f["total"]["rss_mb"] - (sum(83.0 + 0.96 * s for s in (10.0, 20.0, 40.0, 80.0, 20.0)) + 90.0)) < 1e-6, f["total"])
        check(f["fit"] is None or f["fit"]["r2"] > 0.5, "the orphan row is in the data; the line is judged on what it explains")
        check(f["rows"][0]["rss_mb"] >= f["rows"][-1]["rss_mb"], "rows are sorted by memory, biggest first")
        check(abs(by["a"]["tape_per_day_mb"] - 90_000.0 * TICK_BYTES / 1e6) < 1e-9, "the tape grows by rate x 24 bytes a day")
        # a clean forecast: only the five real bots
        f2 = fleet(td, procs[:5], growth, 30.0)
        check(f2["fit"] and f2["fit"]["r2"] > 0.999 and abs(f2["fit"]["b"] - 0.96) < 1e-6, f2["fit"])
        exp = sum((83.0 + 0.96 * r["snapshot_mb"]) + 0.96 * (r["snapshot_future_mb"] - r["snapshot_mb"]) for r in f2["rows"])
        check(abs(f2["forecast_rss_mb"] - exp) < 1e-6 and f2["forecast_rss_mb"] > f2["total"]["rss_mb"], (f2["forecast_rss_mb"], exp))
        # memory is not flat: the lowest reading is the standing size, the highest the spike of a snapshot save (07.10: 364 -> 432 / 498 / 566 MB)
        spiky = [dict(procs[0], rss_samples=[364_000_000, 566_000_000, 364_000_000, 432_000_000])] + procs[1:5]
        f5 = fleet(td, spiky, growth, 30.0)
        r0 = [r for r in f5["rows"] if r["pid"] == procs[0]["pid"]][0]
        check(abs(r0["rss_mb"] - 364.0) < 1e-9 and abs(r0["rss_peak_mb"] - 566.0) < 1e-9 and abs(f5["total"]["spike_mb"] - 202.0) < 1e-9 and f5["total"]["spike_name"] == r0["name"], (r0["rss_mb"], r0["rss_peak_mb"], f5["total"]["spike_mb"]))
        check("скачок до +202 МБ" in render(f5, brief=True)[0] and abs(f5["total"]["rss_mb"] - (f2["total"]["rss_mb"] - f2["rows"][[r["pid"] for r in f2["rows"]].index(procs[0]["pid"])]["rss_mb"] + 364.0)) < 1e-6, render(f5, brief=True)[0])
        lines = render(f2, brief=True)
        check(len(lines) == 2 and "5 процессов" in lines[0] and "доли ботов в плане VPS 2.4 ГБ" in lines[0] and "через 30 сут" in lines[1], lines)
        # after T-557: every snapshot is compact, the memory forecast is the memory as it is, no model needed
        for r in procs[:5]:
            r["rss"] = 100_000_000
        compact_dirs = [os.path.join(td, d) for d in os.listdir(td) if d.startswith("bot_state_")]
        for d in compact_dirs:
            with open(os.path.join(d, "snapshot.pkl"), "wb") as fh:
                fh.truncate(110_000)
        f3 = fleet(td, procs[:5], growth, 30.0)
        check(f3["fit"] is None and abs(f3["forecast_rss_mb"] - f3["total"]["rss_mb"]) < 1e-9, f3["forecast_rss_mb"])
        l3 = render(f3, brief=True)
        check("не растут" in l3[1] and "ВЫШЕ ДОЛИ" not in l3[1], l3)
        # over the budget: the line says so
        for r in procs[:5]:
            r["rss"] = 700_000_000
        f4 = fleet(td, procs[:5], growth, 30.0)
        check("ВЫШЕ ДОЛИ БОТОВ" in render(f4, brief=True)[1], render(f4, brief=True))
        full = render(f2, brief=False)
        check(len(full) == 2 + 1 + 5 and full[2].startswith("бот"), full)
    check(render({"rows": [], "total": {}, "fit": None, "forecast_rss_mb": None, "days": 30.0, "budget_mb": 2365.0}) == ["оболочка ботов: работающих процессов live_bot_demo.py нет"], "no processes")
    print("bot_footprint self-test: OK (%d checks)" % n)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--brief", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--days", type=float, default=HORIZON_DAYS)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    print("\n".join(render(fleet(days=a.days), brief=a.brief)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
