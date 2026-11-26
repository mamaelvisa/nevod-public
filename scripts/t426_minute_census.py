# -*- coding: utf-8 -*-
"""T-426, ШАГ 1: ПЕРЕПИСЬ МИНУТ - ЧТО ВООБЩЕ ЗНАЧИТ "15 ПИПСОВ" У КАЖДОГО.

ЗАЧЕМ. Ворота волатильности у ВСЕХ 22 чемпионов стоят одинаково:
vol_candle_max_size = 15 пипсов на свече M1, откат 60 СЕКУНД. Значение
унаследовано из наборов автора советника и ни разу не калибровалось. Но
пятнадцатипипсовая минута у EURUSD и у GBPNZD - это события разной
редкости, и пока не измерено НАСКОЛЬКО разной, спорить не о чем.

ЧТО СЧИТАЕТСЯ. Для каждого символа по всей ленте: размах минуты в пипсах,
средний спред минуты, число тиков в минуте. Хранится по минутам в отдельный
parquet - около 20 МБ на символ, считается один раз и потом переиспользуется
и микроскопом эпизодов, и развёрткой порога.

ПОЧЕМУ НЕ ИЗ ЧАСОВЫХ БАРОВ: час прячет минутный всплеск. Ровно на всплеске
и стоят ворота.

ЗАПУСК:
    python -X utf8 scripts/t426_minute_census.py --self-test
    python -X utf8 scripts/t426_minute_census.py --build
    python -X utf8 scripts/t426_minute_census.py --report
"""
# table:ok - таблица ОПИСАТЕЛЬНАЯ: перепись ленты по символам, не вердикт рук.
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CACHE = os.path.join(ROOT, "tick_cache")
OUT_DIR = os.path.join(ROOT, "docs", "reports", "T426_minutes")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T426_minute_census.txt")
D_FROM, D_TO = "2022-06-01", "2026-07-15"
GATE_PIPS = 15.0          # vol_candle_max_size у всех 22 чемпионов
BATCH = 4_000_000


def pip_size(symbol):
    return 0.01 if symbol.upper().endswith("JPY") else 0.0001


def minute_frame(path, pip, verbose=False):
    """Поминутные размах/спред/плотность из тикового файла, потоком.

    Размах берётся по bid - тем же ценам, по которым советник рисует свечу.
    Границы минут режутся ЦЕЛЫМИ минутами, поэтому пачка, разорвавшая
    минуту, склеивается через groupby по ключу, а не по порядку.
    """
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(path)
    parts = []
    for batch in pf.iter_batches(batch_size=BATCH, columns=["time", "bid", "ask"]):
        t = batch.column("time").to_numpy(zero_copy_only=False)
        bid = batch.column("bid").to_numpy(zero_copy_only=False)
        ask = batch.column("ask").to_numpy(zero_copy_only=False)
        key = t.astype("datetime64[m]")
        df = pd.DataFrame({"m": key, "bid": bid, "sp": (ask - bid) / pip})
        g = df.groupby("m", sort=True)
        parts.append(pd.DataFrame({
            "hi": g["bid"].max(), "lo": g["bid"].min(),
            "sp": g["sp"].mean(), "n": g["bid"].size()}))
    if not parts:
        return None
    all_ = pd.concat(parts)
    g = all_.groupby(level=0)
    out = pd.DataFrame({
        "hi": g["hi"].max(), "lo": g["lo"].min(),
        "sp": g.apply(lambda d: float((d["sp"] * d["n"]).sum() / d["n"].sum())),
        "n": g["n"].sum()})
    out["range"] = (out["hi"] - out["lo"]) / pip
    out = out.drop(columns=["hi", "lo"]).reset_index().rename(columns={"m": "minute"})
    return out


def build(symbols=None, verbose=True, cache=None, out_dir=None):
    import datetime as dt
    import pandas as pd
    from python_bridge import tick_cache
    # ЧУЖАЯ ЛЕНТА СЧИТАЕТСЯ ТЕМ ЖЕ ПРИБОРОМ И В ДРУГОЙ КАТАЛОГ (T-418):
    # иначе сравнение двух лент по эффективному спреду пришлось бы делать
    # вторым кодом, а два кода про одно - это два разных ответа.
    cache = cache or CACHE
    out_dir = out_dir or OUT_DIR
    os.makedirs(out_dir, exist_ok=True)
    lo = dt.datetime.strptime(D_FROM, "%Y-%m-%d")
    hi = dt.datetime.strptime(D_TO, "%Y-%m-%d")
    if symbols is None:
        import json
        reg = json.load(open(os.path.join(ROOT, "docs", "reports",
                                          "T215_passport_champions.json"),
                             encoding="utf-8"))
        symbols = sorted({c["symbol"] for c in reg})
    done = []
    for sym in symbols:
        dst = os.path.join(out_dir, "%s.parquet" % sym)
        if os.path.exists(dst):
            done.append(sym)
            continue
        path = tick_cache._find_covering_window(sym, lo, hi, cache)
        if path is None:
            if verbose:
                print("[минуты] %s: нет окна, пропуск" % sym, flush=True)
            continue
        import time as _t
        t0 = _t.time()
        fr = minute_frame(path, pip_size(sym))
        if fr is None or not len(fr):
            continue
        fr = fr[(fr["minute"] >= pd.Timestamp(lo)) & (fr["minute"] < pd.Timestamp(hi))]
        fr.to_parquet(dst, index=False)
        done.append(sym)
        if verbose:
            print("[минуты] %-8s минут %7d, выше %g пипсов %6d (%.3f%%), %.0f с"
                  % (sym, len(fr), GATE_PIPS, int((fr["range"] > GATE_PIPS).sum()),
                     100.0 * (fr["range"] > GATE_PIPS).mean(), _t.time() - t0),
                  flush=True)
    return done


def report():
    import glob
    import numpy as np
    import pandas as pd
    import provenance
    rows = []
    for p in sorted(glob.glob(os.path.join(OUT_DIR, "*.parquet"))):
        sym = os.path.basename(p)[:-8]
        fr = pd.read_parquet(p, columns=["range", "sp", "n"])
        r = fr["range"].values
        rows.append({
            "symbol": sym, "minutes": len(r),
            "share_gate": 100.0 * float((r > GATE_PIPS).mean()),
            "p50": float(np.percentile(r, 50)),
            "p99": float(np.percentile(r, 99)),
            "p999": float(np.percentile(r, 99.9)),
            "max": float(r.max()),
            "gate_pct": float((r <= GATE_PIPS).mean() * 100.0),
            "spread": float(np.median(fr["sp"].values)),
        })
    L = ["T-426: ПЕРЕПИСЬ МИНУТ - ЧТО ЗНАЧАТ 15 ПИПСОВ У КАЖДОГО СИМВОЛА"]
    L.append(provenance.stamp(
        profile="размах минуты по bid, спред средний по минуте",
        units={"символов": len(rows), "порог ворот, пипсов": GATE_PIPS},
        window="%s..%s" % (D_FROM, D_TO),
        source="лента tick_cache (наша)"))
    L.append("")
    L.append("%-8s %9s %10s %8s %8s %8s %9s %8s"
             % ("символ", "минут", "выше 15,%", "медиана", "99-я", "99.9-я",
                "максимум", "спред"))
    for r in sorted(rows, key=lambda z: -z["share_gate"]):
        L.append("%-8s %9d %10.4f %8.2f %8.2f %8.2f %9.1f %8.2f"
                 % (r["symbol"], r["minutes"], r["share_gate"], r["p50"],
                    r["p99"], r["p999"], r["max"], r["spread"]))
    if rows:
        sh = sorted(x["share_gate"] for x in rows if x["share_gate"] > 0)
        L.append("")
        L.append("ДОЛЯ МИНУТ ВЫШЕ ПОРОГА: от %.4f%% до %.4f%%, то есть в %.0f раз"
                 % (sh[0], sh[-1], sh[-1] / sh[0] if sh[0] else float("nan")))
        L.append("ЧИТАТЬ ТАК: один и тот же порог в пипсах означает у разных")
        L.append("символов события разной редкости. Если разброс велик, ворота")
        L.append("не откалиброваны, и это правится квантилью вместо пипсов.")
    text = "\n".join(L) + "\n"
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    return text


def _selftest() -> int:
    import numpy as np
    import pandas as pd
    import tempfile

    # 1. ПИПС У ИЕНОВЫХ ПАР ДРУГОЙ, и перепутать его значит ошибиться в сто раз.
    assert pip_size("EURUSD") == 0.0001
    assert pip_size("usdjpy") == 0.01

    # 2. РАЗМАХ МИНУТЫ СЧИТАЕТСЯ ПО BID И В ПИПСАХ, спред отдельно.
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "t.parquet")
        t = pd.to_datetime(["2024-03-01 10:00:05", "2024-03-01 10:00:40",
                            "2024-03-01 10:01:00"])
        pd.DataFrame({"time": t, "bid": [1.1000, 1.1012, 1.2000],
                      "ask": [1.1002, 1.1013, 1.2001]}).to_parquet(p, index=False)
        fr = minute_frame(p, 0.0001)
        assert len(fr) == 2, fr
        assert abs(float(fr.iloc[0]["range"]) - 12.0) < 1e-6, fr
        assert abs(float(fr.iloc[0]["sp"]) - 1.5) < 1e-6, fr
        assert int(fr.iloc[0]["n"]) == 2, fr

    # 3. МИНУТА, РАЗОРВАННАЯ ПАЧКОЙ, СКЛЕИВАЕТСЯ. Иначе размах занижен, и
    #    ворота молчат ровно там, где должны сработать.
    global BATCH
    was = BATCH
    try:
        BATCH = 1
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "t2.parquet")
            t = pd.to_datetime(["2024-03-01 10:00:05", "2024-03-01 10:00:40",
                                "2024-03-01 10:00:50"])
            pd.DataFrame({"time": t, "bid": [1.1000, 1.1020, 1.1005],
                          "ask": [1.1001, 1.1021, 1.1006]}).to_parquet(p, index=False)
            fr = minute_frame(p, 0.0001)
    finally:
        BATCH = was
    assert len(fr) == 1, fr
    assert abs(float(fr.iloc[0]["range"]) - 20.0) < 1e-6, fr
    assert int(fr.iloc[0]["n"]) == 3, fr

    print("t426_minute_census: 3 самопроверки пройдено")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--symbols", nargs="*", default=None)
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--out-dir", default=None)
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    if a.build or not a.report:
        build(a.symbols, cache=a.cache_dir, out_dir=a.out_dir)
    if a.report or not a.build:
        print(report())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
