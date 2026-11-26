# -*- coding: utf-8 -*-
"""T-260 п.1: СРАБАТЫВАЕТ ЛИ пробный режим - и где именно, до всяких прогонов.

ЗАЧЕМ ЭТО ПЕРЕД ПРОГОНОМ. Пробный режим (python_bridge/policy.py) - это идея
оператора в единственной исполнимой сегодня форме: при достижении глубины на
ТЕНЕВОЙ сетке расширяется шаг колена и уменьшается мультипликатор лота. Прежде
чем платить 13 прогонов, надо ответить дёшево: срабатывает ли он вообще, как
часто и попадает ли в трудные участки. Расписание строится тем же строителем,
которого зовёт воркер (precompute_backtest_overrides.build_schedule_rows), так
что это не модель поведения, а само поведение - без движка.

ЧТО СЧИТАЕТСЯ по каждой ноге: доля баров, где геометрия с пробником отличается
от геометрии без него (это и есть срабатывание), во сколько раз меняется шаг, и
- главное - доля срабатываний ВНУТРИ 11 трудных участков против доли снаружи.
Если пробник одинаково включён везде, он не «отбойный молоток на завале», а
просто другая геометрия, и судить его надо как другую геометрию.

    python -X utf8 scripts/t260_probe_schedule.py
    python -X utf8 scripts/t260_probe_schedule.py --threshold 3 --cut 0.5
    python -X utf8 scripts/t260_probe_schedule.py --symbols AUDCAD,EURUSD
    python -X utf8 scripts/t260_probe_schedule.py --self-test
"""
import argparse
import dataclasses
import datetime as dt
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
LEGS = ("AUDCAD", "AUDNZD", "CADCHF", "CADJPY", "EURCAD", "EURCHF", "EURGBP",
        "EURUSD", "GBPCHF", "GBPUSD", "NZDCAD", "NZDUSD", "USDCAD")


def build_cfg(raw: dict, symbol: str, probe: bool, threshold: int, cut: float):
    from python_bridge.config import SupervisorConfig
    d = dict(raw)
    d.setdefault("symbol", symbol)
    d["use_probe"] = bool(probe)
    if probe:
        d["probe_level_threshold"] = int(threshold)
        d["probe_cut_multiplier"] = float(cut)
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    return SupervisorConfig(**{k: v for k, v in d.items() if k in names})


def geometry_rows(cfg, symbol: str, date_from: dt.datetime, date_to: dt.datetime) -> dict:
    """{bar_epoch: (long_step, long_mult, short_step, short_mult)} тем же строителем,
    которого зовёт воркер."""
    from python_bridge import tick_cache
    from python_bridge.precompute_backtest_overrides import _TF_MINUTES, build_schedule_rows
    from python_bridge import symbol_spec
    tf = getattr(cfg, "timeframe", "H1")
    lookback = date_from - dt.timedelta(minutes=_TF_MINUTES[tf] * 400)
    bars = tick_cache.load_or_fetch_rates(symbol, tf, lookback, date_to, require_cache=True)
    rows = build_schedule_rows(cfg, bars, symbol_spec.load(symbol).pip_size)
    out, last = {}, None
    for r in rows:
        lg, sh = r.get("long") or {}, r.get("short") or {}
        if "grid_step" in lg or "grid_step" in sh:
            last = (lg.get("grid_step"), lg.get("multi_lots_factor"),
                    sh.get("grid_step"), sh.get("multi_lots_factor"))
        if last is not None:
            out[int(r["time"])] = last
    return out


def compare(off: dict, on: dict) -> list:
    """[(epoch, шаг_без, шаг_с)] по барам, где геометрия РАЗЛИЧНА."""
    diff = []
    for e, a in off.items():
        b = on.get(e)
        if b is None or a == b:
            continue
        diff.append((e, a[0] or a[2], b[0] or b[2]))
    return diff


def episode_windows(root: str = ROOT) -> list:
    """Трудные участки из переписи T-260 - те самые 11 рыночных окон."""
    from t260_crisis_census import collect
    return [(c["start"], c["end"], sorted(c["legs"])) for c in collect(0.5, 14, root)["clusters"]]


def in_any(epoch: int, windows: list) -> bool:
    return any(a <= epoch <= b for a, b, _ in windows)


def leg_row(symbol: str, threshold: float, cut: float, windows: list) -> dict:
    from python_bridge.catalog import cardfile      # T-231: карточки бывают .json.gz
    from t215_realmoney import champion_of
    eff = champion_of(symbol)
    raw = cardfile.read_json(cardfile.resolve(eff["source"]))["config"]
    a = dt.datetime.strptime(DATE_FROM, "%Y-%m-%d")
    b = dt.datetime.strptime(DATE_TO, "%Y-%m-%d")
    off = geometry_rows(build_cfg(raw, symbol, False, threshold, cut), symbol, a, b)
    on = geometry_rows(build_cfg(raw, symbol, True, threshold, cut), symbol, a, b)
    diff = compare(off, on)
    bars_in = sum(1 for e in off if in_any(e, windows))
    fired_in = sum(1 for e, _, _ in diff if in_any(e, windows))
    ratios = [b1 / a1 for _, a1, b1 in diff if a1]
    ratios.sort()
    return {"symbol": symbol, "bars": len(off), "fired": len(diff),
            "bars_in": bars_in, "fired_in": fired_in,
            "ratio_med": ratios[len(ratios) // 2] if ratios else None}


def probe_depth(symbol: str, cfg, date_from: dt.datetime, date_to: dt.datetime) -> tuple:
    """(эпохи баров, глубина теневой сетки) - максимум по двум сторонам.

    Параметры пробника ФИКСИРОВАННЫЕ (probe_grid_step_pips и соседние), они не
    зависят ни от геометрии конфига, ни от порога - поэтому ряд считается один раз
    на ногу, а пороги перебираются потом без единого пересчёта."""
    from python_bridge import tick_cache, symbol_spec
    from python_bridge.probe import simulate_probe
    from python_bridge.precompute_backtest_overrides import _TF_MINUTES
    tf = getattr(cfg, "timeframe", "H1")
    lookback = date_from - dt.timedelta(minutes=_TF_MINUTES[tf] * 400)
    bars = tick_cache.load_or_fetch_rates(symbol, tf, lookback, date_to, require_cache=True)
    ps = symbol_spec.load(symbol).pip_size
    args = (bars, ps, cfg.probe_grid_step_pips, cfg.probe_take_profit_pips, cfg.probe_multi_lots_factor)
    lo = simulate_probe(*args, direction=1, base_lot=cfg.probe_base_lot)
    sh = simulate_probe(*args, direction=-1, base_lot=cfg.probe_base_lot)
    # колонка time бывает и датой, и целым: наивное деление на миллиард обнулило
    # всю выборку (08.09), поэтому единица времени определяется по величине
    raw_times = bars["time"].to_numpy()
    if str(raw_times.dtype).startswith("datetime64"):
        times = [int(t) // 1_000_000_000 for t in raw_times.astype("datetime64[ns]").astype("int64")]
    else:
        times = [int(t) // 1_000_000_000 if int(t) > 10 ** 11 else int(t) for t in raw_times]
    depth = [max(a.levels, b.levels) for a, b in zip(lo, sh)]
    lo_e = int(dt.datetime.combine(date_from.date(), dt.time()).replace(tzinfo=dt.timezone.utc).timestamp())
    keep = [(e, d) for e, d in zip(times, depth) if e >= lo_e]
    return [e for e, _ in keep], [d for _, d in keep]


def sweep_leg(symbol: str, windows: list, thresholds: tuple) -> dict:
    """Доли срабатывания при каждом пороге: всего, внутри трудных участков, снаружи."""
    from python_bridge.catalog import cardfile
    from t215_realmoney import champion_of
    raw = cardfile.read_json(cardfile.resolve(champion_of(symbol)["source"]))["config"]
    cfg = build_cfg(raw, symbol, True, min(thresholds), 0.5)
    a = dt.datetime.strptime(DATE_FROM, "%Y-%m-%d")
    b = dt.datetime.strptime(DATE_TO, "%Y-%m-%d")
    ep, depth = probe_depth(symbol, cfg, a, b)
    inside = [in_any(e, windows) for e in ep]
    n_in = sum(1 for x in inside if x)
    n_out = len(ep) - n_in
    out = {"symbol": symbol, "bars": len(ep), "bars_in": n_in,
           "depth_max": max(depth) if depth else 0, "rows": {}}
    for t in thresholds:
        fired = [d >= t for d in depth]
        f_in = sum(1 for f, i in zip(fired, inside) if f and i)
        f_all = sum(1 for f in fired if f)
        out["rows"][t] = {"share": f_all / max(1, len(ep)),
                          "share_in": f_in / max(1, n_in),
                          "share_out": (f_all - f_in) / max(1, n_out)}
    return out


def render_sweep(legs: list, thresholds: tuple) -> str:
    L = ["РАЗВЁРТКА ПРОБНОГО РЕЖИМА ПО ПОРОГУ (T-260 п.1): есть ли порог, на котором он ИЗБИРАТЕЛЕН",
         "глубина теневой сетки считается раз на ногу, пороги перебираются арифметикой; прогонов ноль",
         "",
         "%-6s %9s %11s %11s %11s %9s" %
         ("порог", "ног", "доля всего", "внутри уч.", "снаружи", "изб-ть")]
    good = [l for l in legs if not l.get("error")]
    for t in thresholds:
        sh = sorted(l["rows"][t]["share"] for l in good)
        si = sorted(l["rows"][t]["share_in"] for l in good)
        so = sorted(l["rows"][t]["share_out"] for l in good)
        if not sh:
            continue
        med = lambda v: v[len(v) // 2]
        sel = med(si) / med(so) if med(so) > 0 else float("inf")
        L.append("%-6d %9d %10.1f%% %10.1f%% %10.1f%% %9.2f" % (
            t, len(good), 100 * med(sh), 100 * med(si), 100 * med(so), sel))
    L += ["", "%-8s %8s %10s %s" % ("нога", "баров", "глубина", "доля при каждом пороге")]
    for l in legs:
        if l.get("error"):
            L.append("%-8s %s" % (l["symbol"], l["error"]))
            continue
        cells = " ".join("%d:%.0f%%" % (t, 100 * l["rows"][t]["share"]) for t in thresholds)
        L.append("%-8s %8d %10d %s" % (l["symbol"], l["bars"], l["depth_max"], cells))
    L += ["",
          "ЧИТАТЬ ТАК: избирательность - отношение доли срабатываний ВНУТРИ трудных участков",
          "к доле снаружи. Единица означает, что пробник включается везде одинаково, то есть",
          "это не починка завала, а другая геометрия под другим именем."]
    return "\n".join(L) + "\n"


def render(rows: list, threshold: int, cut: float, windows: list) -> str:
    L = ["СРАБАТЫВАНИЕ ПРОБНОГО РЕЖИМА (T-260 п.1): порог %d колен, множитель среза %.2f" % (threshold, cut),
         "расписание строится тем же строителем, что у воркера; прогонов ноль",
         "трудных участков в переписи: %d" % len(windows),
         "",
         "%-8s %8s %9s %9s %11s %11s %8s" %
         ("нога", "баров", "сработок", "доля, %", "внутри уч.", "снаружи, %", "шаг x")]
    for r in rows:
        if r.get("error"):
            L.append("%-8s %s" % (r["symbol"], r["error"]))
            continue
        share = 100.0 * r["fired"] / max(1, r["bars"])
        share_in = 100.0 * r["fired_in"] / max(1, r["bars_in"])
        out_bars = r["bars"] - r["bars_in"]
        share_out = 100.0 * (r["fired"] - r["fired_in"]) / max(1, out_bars)
        L.append("%-8s %8d %9d %8.1f%% %10.1f%% %10.1f%% %8s" % (
            r["symbol"], r["bars"], r["fired"], share, share_in, share_out,
            ("%.2f" % r["ratio_med"]) if r["ratio_med"] else "-"))
    L += ["",
          "ЧИТАТЬ ТАК: если доля внутри трудных участков не выше доли снаружи, пробник -",
          "не починка завала, а просто другая геометрия, и судить его надо как другую",
          "геометрию: парно, на тех же окнах, с колонкой сделок."]
    return "\n".join(L) + "\n"


def self_test() -> int:
    off = {100: (30, 1.6, 30, 1.6), 200: (30, 1.6, 30, 1.6), 300: (30, 1.6, 30, 1.6)}
    on = {100: (30, 1.6, 30, 1.6), 200: (60, 0.8, 60, 0.8), 300: (60, 0.8, 60, 0.8)}
    d = compare(off, on)
    assert [e for e, _, _ in d] == [200, 300], d
    assert d[0][1] == 30 and d[0][2] == 60
    wins = [(150, 250, ["A"])]
    assert in_any(200, wins) and not in_any(100, wins)
    row = {"symbol": "TEST", "bars": 3, "fired": 2, "bars_in": 1, "fired_in": 1, "ratio_med": 2.0}
    txt = render([row], 3, 0.5, wins)
    assert "TEST" in txt and "трудных участков в переписи: 1" in txt
    err = render([{"symbol": "X", "error": "баров нет"}], 3, 0.5, wins)
    assert "баров нет" in err
    sw = [{"symbol": "T", "bars": 10, "bars_in": 5, "depth_max": 7,
           "rows": {3: {"share": 0.8, "share_in": 0.8, "share_out": 0.8},
                    8: {"share": 0.0, "share_in": 0.0, "share_out": 0.0}}}]
    txt2 = render_sweep(sw, (3, 8))
    assert "изб-ть" in txt2 and "3:80%" in txt2
    print("самопроверка t260_probe_schedule: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--threshold", type=int, default=3)
    ap.add_argument("--cut", type=float, default=0.5)
    ap.add_argument("--symbols", default=",".join(LEGS))
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T260_probe_schedule.txt"))
    ap.add_argument("--sweep", action="store_true",
                    help="развёртка по порогу: избирателен ли пробник хоть на каком-то пороге")
    ap.add_argument("--thresholds", default="2,3,4,5,6,8,10,12")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    windows = episode_windows()
    if a.sweep:
        ths = tuple(int(x) for x in a.thresholds.split(",") if x.strip())
        legs = []
        for sym in [s.strip().upper() for s in a.symbols.split(",") if s.strip()]:
            try:
                legs.append(sweep_leg(sym, windows, ths))
                print("[T-260] %s: глубина до %d колен" % (sym, legs[-1]["depth_max"]), flush=True)
            except Exception as exc:                        # noqa: BLE001
                legs.append({"symbol": sym, "error": "%s: %s" % (type(exc).__name__, exc)})
                print("[T-260] %s: %s" % (sym, legs[-1]["error"]), flush=True)
        txt = render_sweep(legs, ths)
        print(txt, end="")
        out = a.out.replace(".txt", "_sweep.txt")
        io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
        print("отчёт:", os.path.relpath(out, ROOT))
        return 0
    rows = []
    for sym in [s.strip().upper() for s in a.symbols.split(",") if s.strip()]:
        try:
            rows.append(leg_row(sym, a.threshold, a.cut, windows))
            print("[T-260] %s: сработок %d из %d баров" % (sym, rows[-1]["fired"], rows[-1]["bars"]), flush=True)
        except Exception as exc:                            # noqa: BLE001
            rows.append({"symbol": sym, "error": "%s: %s" % (type(exc).__name__, exc)})
            print("[T-260] %s: %s" % (sym, rows[-1]["error"]), flush=True)
    txt = render(rows, a.threshold, a.cut, windows)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
