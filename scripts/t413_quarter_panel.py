# -*- coding: utf-8 -*-
"""T-413: ПАНЕЛЬ КВАРТАЛ НА СИМВОЛ - много признаков ленты против дохода СЛЕДУЮЩЕГО квартала.

ВОПРОС ОПЕРАТОРА 22.09: "намайнить сразу много гипотетических признаков и искать те, которые работают на обеих
половинах". Между 23 символами корпус арифметически запрещает вывод (лучший из тысячи признаков берёт |rho|
0.863 под нулём); единица (символ, квартал) даёт около 330 ячеек, и тест становится ОПЕРЕЖАЮЩИМ.

ПОСТРОЕНИЕ (записано в задачу до счёта, design_0928):
  ячейка     - (символ, календарный квартал), кварталы 2022Q4..2026Q2;
  исход      - доход ликвидации чемпиона в квартале по базовому прогону карточки: закрытые циклы квартала плюс
               изменение плавающего через квартал, делённый на средний модуль дохода символа ПО ОБУЧАЮЩИМ кварталам;
  признаки   - только из часовых баров той же ленты, окно кончается ДО начала квартала (30 и 90 дней);
  плацебо    - AR(1) по кварталам внутри символа с автокорреляцией, равной медиане настоящих признаков;
  отбор      - наибольший |rho| ВНУТРИСИМВОЛЬНЫЙ (z-оценки признака и исхода внутри символа по обучающим
               кварталам, пул ячеек, Спирмен); рядом - сырой межсимвольный;
  нуль       - перестановка символов ЦЕЛИКОМ (строки исхода между символами, кварталы выровнены), максимум |rho|
               по всем признакам, плацебо включительно;
  холдаут    - последние четыре квартала; открывается ОДИН раз, после записи отбора в файл, и отбор после этого
               не меняется (сверка хеша); z-оценка отложенных ячеек - по среднему и разбросу ОБУЧАЮЩИХ кварталов.

    python -X utf8 scripts/t413_quarter_panel.py --self-test
    python -X utf8 scripts/t413_quarter_panel.py --train       # панель, отбор, нуль; отбор пишется в файл
    python -X utf8 scripts/t413_quarter_panel.py --holdout     # открыть отложенный год (после --train)
"""
# rank:ok - отбор признака и есть предмет опыта: нуль на лучшего, плацебо и отложенный год встроены по приёмке
# table:ok - таблица признаков, не рук; вердикт - перенос на отложенный год
import argparse
import datetime as dt
import glob
import gzip
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

WINDOW = ("2022-06-01", "2026-07-15")
QUARTERS = tuple((y, q) for y in range(2022, 2027) for q in range(1, 5) if (2022, 4) <= (y, q) <= (2026, 2))
HOLDOUT = 4
LOOKBACKS = (30, 90)
N_PLACEBO = 16
N_PERM = 2000
SEED = 413
PANEL = os.path.join(ROOT, "logs", "t413_panel.json")
SELECTION = os.path.join(ROOT, "logs", "t413_selection.json")
OPENED = os.path.join(ROOT, "logs", "t413_holdout_opened.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T413_quarter_panel.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T413_quarter_panel.json")
BARS = os.path.join(ROOT, "tick_cache", "%s_H1_*_rates.parquet")


def q_bounds(y: int, q: int) -> tuple:
    """Epoch seconds of the quarter's first moment and of the next quarter's."""
    a = dt.datetime(y, 3 * (q - 1) + 1, 1, tzinfo=dt.timezone.utc)
    b = dt.datetime(y + (q == 4), 1 if q == 4 else 3 * q + 1, 1, tzinfo=dt.timezone.utc)
    return int(a.timestamp()), int(b.timestamp())


def _ep(s) -> int:
    return int(dt.datetime.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S")
               .replace(tzinfo=dt.timezone.utc).timestamp())


def quarter_income(tr: dict, a: int, b: int) -> float:
    """Liquidation income of [a, b): closed cycles plus the change of the floating (both sides, at the hour close)
    across the quarter - the two halves of the idiom of t354.half_row, so adjacent quarters add up."""
    import numpy as np
    hc = tr["hourly_curves"]
    ep = np.asarray(hc["long"]["hour_epoch"], dtype="int64")
    fl = np.zeros(len(ep))
    for side in ("long", "short"):
        arr = hc.get(side, {}).get("floating_close") or []
        fl += np.array([0.0 if x is None else float(x) for x in arr] + [0.0] * (len(ep) - len(arr)))[:len(ep)]

    def at(t):
        i = int(np.searchsorted(ep, t, side="left")) - 1
        return float(fl[i]) if i >= 0 else 0.0
    closed = sum(float(c.get("profit") or 0.0) for c in tr.get("cycles") or []
                 if c.get("closed") and a <= _ep(c.get("close_time")) < b)
    return closed + at(b) - at(a)


def bars_path(sym: str) -> str:
    best = None
    for p in sorted(glob.glob(BARS % sym)):
        parts = os.path.basename(p).split("_")
        try:
            a, b = dt.date.fromisoformat(parts[2]), dt.date.fromisoformat(parts[3])
        except (IndexError, ValueError):
            continue
        if a <= dt.date(2022, 6, 1) and b >= dt.date(2026, 6, 30) and (best is None or (b - a).days > best[0]):
            best = ((b - a).days, p)
    return best[1] if best else None


def pip_of(sym: str) -> float:
    return 0.01 if sym.upper().endswith("JPY") else 0.0001


def feats(bars, t0: int, pip: float) -> dict:
    """Features of the bars STRICTLY before t0 (the quarter's start). bars: DataFrame time/high/low/close/spread/
    tick_volume, time in epoch seconds."""
    import numpy as np
    out = {}
    for L in LOOKBACKS:
        sub = bars[(bars["time"] >= t0 - L * 86400) & (bars["time"] < t0)]
        c = sub["close"].to_numpy(dtype=float)
        if len(c) < 24 * L // 3:
            return {}
        r = np.diff(np.log(c))
        vol = float(np.std(r))
        day = (sub["time"].to_numpy() // 86400)
        d = sub.assign(day=day).groupby("day").agg(h=("high", "max"), lo=("low", "min"), c=("close", "last"))
        dr = np.diff(np.log(d["c"].to_numpy(dtype=float)))
        path = float(np.sum(np.abs(np.diff(c)))) or 1e-12
        run_max = np.maximum.accumulate(c)
        k = "_%d" % L
        out["vol" + k] = vol
        out["rng_rel" + k] = float(((d["h"] - d["lo"]) / d["c"]).mean())
        out["rng_pips" + k] = float((d["h"] - d["lo"]).mean() / pip)
        out["vr" + k] = float(np.var(dr) / (24.0 * np.var(r))) if np.var(r) > 0 and len(dr) > 2 else 1.0
        out["er" + k] = float(abs(c[-1] - c[0]) / path)
        out["trend" + k] = float(np.log(c[-1] / c[0]) / (vol * np.sqrt(len(r)))) if vol > 0 else 0.0
        out["abs_trend" + k] = abs(out["trend" + k])
        out["acf1" + k] = float(np.corrcoef(r[1:], r[:-1])[0, 1]) if len(r) > 3 else 0.0
        out["kurt" + k] = float(((r - r.mean()) ** 4).mean() / (np.var(r) ** 2) - 3.0) if np.var(r) > 0 else 0.0
        out["skew" + k] = float(((r - r.mean()) ** 3).mean() / (np.var(r) ** 1.5)) if np.var(r) > 0 else 0.0
        out["tail3" + k] = float(np.mean(np.abs(r) > 3 * vol)) if vol > 0 else 0.0
        out["spread" + k] = float((sub["spread"].to_numpy(dtype=float) * pip / 10.0 / c).mean())
        out["ticks" + k] = float(sub["tick_volume"].to_numpy(dtype=float).mean())
        out["mdd" + k] = float(np.max((run_max - c) / run_max))
        out["updays" + k] = float(np.mean(dr > 0)) if len(dr) else 0.5
    # 90-day-only: the reach of T-409 by direction, and the change of volatility
    sub = bars[(bars["time"] >= t0 - 90 * 86400) & (bars["time"] < t0)]
    day = sub["time"].to_numpy() // 86400
    d = sub.assign(day=day).groupby("day").agg(h=("high", "max"), lo=("low", "min"), c=("close", "last"))
    h, lo, cc = d["h"].to_numpy(float), d["lo"].to_numpy(float), d["c"].to_numpy(float)
    ups, dns = [], []
    for i in range(0, max(0, len(cc) - 22)):            # 22 trading days - one month ahead inside the window
        ups.append((h[i + 1:i + 23].max() - cc[i]) / cc[i])
        dns.append((cc[i] - lo[i + 1:i + 23].min()) / cc[i])
    out["reach_up_90"] = float(np.median(ups)) if ups else 0.0
    out["reach_dn_90"] = float(np.median(dns)) if dns else 0.0
    c = sub["close"].to_numpy(dtype=float)
    r = np.diff(np.log(c))
    n30 = int(len(r) / 3)
    out["vol_change_90"] = float(np.std(r[-n30:]) / np.std(r[:-n30])) if n30 > 10 and np.std(r[:-n30]) > 0 else 1.0
    return out


def build_panel() -> dict:
    """{symbols, quarters, features, X[s][q][k], Y[s][q]} from the champion cards and the tape's H1 bars."""
    import pandas as pd
    import t417_floor_lottery as T
    from t414_cliff_map import champions
    syms, X, Y = [], [], []
    fnames = None
    for ch in champions():
        sym = ch["symbol"]
        hit = None
        for p in glob.glob(os.path.join(ROOT, "run_catalog", ch["catalog"], "*%s*" % ch["run_id"][:8])):
            op = gzip.open(p, "rt", encoding="utf-8") if p.endswith(".gz") else open(p, encoding="utf-8")
            with op as fh:
                hit = json.load(fh)
            break
        tr = T.pick_run(hit, WINDOW) if hit else None
        bp = bars_path(sym)
        if tr is None or not isinstance(tr.get("cycles"), list) or not tr["cycles"] or bp is None:
            # some cards keep only the COUNT of cycles under the same key (28.09: CADJPY) - no list, no income
            print("[панель] %s: нет базового прогона со списком циклов или баров - символ выпадает целиком" % sym,
                  flush=True)
            continue
        bars = pd.read_parquet(bp)[["time", "high", "low", "close", "spread", "tick_volume"]]
        xs, ys = [], []
        for (yq, qq) in QUARTERS:
            a, b = q_bounds(yq, qq)
            f = feats(bars, a, pip_of(sym))
            if not f:
                break
            xs.append(f)
            ys.append(quarter_income(tr, a, b))
        if len(xs) != len(QUARTERS):
            print("[панель] %s: не у всех кварталов есть признаки - символ выпадает целиком" % sym, flush=True)
            continue
        fnames = fnames or sorted(xs[0])
        syms.append(sym)
        X.append([[x[k] for k in fnames] for x in xs])
        Y.append(ys)
        # the held-out quarters' incomes are NOT printed: the analyst does not look at them before the opening
        print("[панель] %s: кварталов %d, доход обучающих %s" % (
            sym, len(ys), " ".join("%.0f" % v for v in ys[:len(ys) - HOLDOUT])), flush=True)
    return {"symbols": syms, "quarters": ["%dQ%d" % q for q in QUARTERS], "features": fnames, "X": X, "Y": Y}


def _rankz(v):
    """Standardised ranks (average ranks for ties) - Spearman as a Pearson of ranks."""
    import numpy as np
    from scipy.stats import rankdata
    r = rankdata(v, axis=0)
    r = r - r.mean(axis=0)
    s = r.std(axis=0)
    s[s == 0] = 1.0
    return r / s


def zwithin(A, ntrain: int):
    """z-score along quarters within each symbol by the TRAIN quarters' mean and std (A: S x Q [x K])."""
    import numpy as np
    m = A[:, :ntrain].mean(axis=1, keepdims=True)
    s = A[:, :ntrain].std(axis=1, keepdims=True)
    s = np.where(s == 0, 1.0, s)
    return (A - m) / s


def placebos(S: int, Q: int, phi: float, n: int, seed: int = SEED):
    """AR(1) series along quarters, one per (symbol, placebo), stationary start."""
    import numpy as np
    rng = np.random.default_rng(seed)
    P = np.zeros((S, Q, n))
    P[:, 0, :] = rng.standard_normal((S, n))
    for t in range(1, Q):
        P[:, t, :] = phi * P[:, t - 1, :] + np.sqrt(max(1e-9, 1 - phi ** 2)) * rng.standard_normal((S, n))
    return P


def analyse(panel: dict, n_perm: int = N_PERM, seed: int = SEED) -> dict:
    """The training half only: both tables, the null of the best, effective dimension, placebos, the selection."""
    import numpy as np
    X = np.asarray(panel["X"], dtype=float)                 # S x Q x K
    Y = np.asarray(panel["Y"], dtype=float)                 # S x Q
    S, Q, K = X.shape
    nt = Q - HOLDOUT
    names = list(panel["features"])
    # placebo autocorrelation = median of the real features' lag-1 autocorrelation along TRAIN quarters
    ac = []
    for k in range(K):
        z = zwithin(X[:, :, k], nt)[:, :nt]
        a, b = z[:, 1:].ravel(), z[:, :-1].ravel()
        if a.std() > 0 and b.std() > 0:
            ac.append(float(np.corrcoef(a, b)[0, 1]))
    phi = float(np.median(ac)) if ac else 0.0
    P = placebos(S, Q, phi, N_PLACEBO, seed)
    XA = np.concatenate([X, P], axis=2)
    names_all = names + ["ПЛАЦЕБО_%02d" % i for i in range(N_PLACEBO)]
    KA = XA.shape[2]
    # within-symbol: z by train quarters, pooled over train cells
    ZX = np.stack([zwithin(XA[:, :, k], nt) for k in range(KA)], axis=2)[:, :nt, :].reshape(S * nt, KA)
    ZY = zwithin(Y, nt)[:, :nt]
    RX = _rankz(ZX)
    ry = _rankz(ZY.reshape(-1, 1))[:, 0]
    rho_w = RX.T @ ry / len(ry)
    # raw cross-symbol: outcome scaled by the symbol's mean |income| over train quarters, features as they are
    scale = np.abs(Y[:, :nt]).mean(axis=1, keepdims=True)
    scale[scale == 0] = 1.0
    YS = (Y / scale)[:, :nt]
    RXr = _rankz(XA[:, :nt, :].reshape(S * nt, KA))
    ryr = _rankz(YS.reshape(-1, 1))[:, 0]
    rho_r = RXr.T @ ryr / len(ryr)
    # the null of the BEST: permute whole symbols' outcome rows, max |rho| over all features
    rng = np.random.default_rng(seed + 1)
    mx_w, mx_r = [], []
    zy_rows = ZY.copy()
    ys_rows = YS.copy()
    for _ in range(n_perm):
        pi = rng.permutation(S)
        a = _rankz(zy_rows[pi].reshape(-1, 1))[:, 0]
        b = _rankz(ys_rows[pi].reshape(-1, 1))[:, 0]
        mx_w.append(float(np.max(np.abs(RX.T @ a / len(a)))))
        mx_r.append(float(np.max(np.abs(RXr.T @ b / len(b)))))
    order_w = sorted(range(KA), key=lambda k: -abs(rho_w[k]))
    order_r = sorted(range(KA), key=lambda k: -abs(rho_r[k]))
    # effective dimension of the REAL features' space (within-symbol, train cells)
    C = np.corrcoef(ZX[:, :K], rowvar=False)
    C = np.nan_to_num(C)
    lam = np.clip(np.linalg.eigvalsh(C), 0, None)
    pr = float(lam.sum() ** 2 / (lam ** 2).sum()) if (lam ** 2).sum() > 0 else 0.0
    best_w = abs(rho_w[order_w[0]])
    return {"S": S, "Q": Q, "K": K, "ntrain": nt, "cells_train": S * nt, "phi": phi, "names": names_all,
            "rho_within": [float(v) for v in rho_w], "rho_raw": [float(v) for v in rho_r],
            "order_within": order_w, "order_raw": order_r,
            "p_best_within": float(np.mean(np.asarray(mx_w) >= best_w)),
            "p_best_raw": float(np.mean(np.asarray(mx_r) >= abs(rho_r[order_r[0]]))),
            "null_q95_within": float(np.percentile(mx_w, 95)), "null_q95_raw": float(np.percentile(mx_r, 95)),
            "eff_dim": pr, "top1": names_all[order_w[0]], "top3": [names_all[k] for k in order_w[:3]],
            "placebo_in_top3": any(names_all[k].startswith("ПЛАЦЕБО") for k in order_w[:3])}


def holdout(panel: dict, sel: dict) -> dict:
    """Open the held-out quarters once: z by each symbol's TRAIN mean/std, pooled Spearman for the selection."""
    import numpy as np
    X = np.asarray(panel["X"], dtype=float)
    Y = np.asarray(panel["Y"], dtype=float)
    S, Q, K = X.shape
    nt = Q - HOLDOUT
    names = list(panel["features"])
    out = {}
    zy = zwithin(Y, nt)[:, nt:].ravel()
    ry = _rankz(zy.reshape(-1, 1))[:, 0]
    for name in names:
        k = names.index(name)
        zx = zwithin(X[:, :, k], nt)[:, nt:].ravel()
        out[name] = float(_rankz(zx.reshape(-1, 1))[:, 0] @ ry / len(ry))
    t = sel["rho_within"][sel["names"].index(sel["top1"])]
    h = out.get(sel["top1"])
    edge = h is not None and (h * t > 0) and abs(h) >= 0.5 * abs(t)
    return {"rho_holdout": out, "cells_holdout": S * HOLDOUT, "top1": sel["top1"], "train": t, "holdout": h,
            "edge": bool(edge)}


def _sha(obj) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def render(panel: dict, sel: dict, ho: dict = None) -> str:
    import provenance
    names = sel["names"]
    L = ["T-413: ПАНЕЛЬ КВАРТАЛ НА СИМВОЛ - ПРИЗНАКИ ЛЕНТЫ ПРОШЛОГО КВАРТАЛА ПРОТИВ ДОХОДА ЧЕМПИОНА В СЛЕДУЮЩЕМ",
         provenance.stamp(profile="карточки чемпионов (базовый прогон t417.pick_run) и часовые бары ленты robo; прогонов нет",
                          units={"символов": sel["S"], "кварталов": sel["Q"], "обучающих ячеек": sel["cells_train"],
                                 "признаков": sel["K"], "плацебо": N_PLACEBO, "перестановок": N_PERM},
                          window="%s..%s, отложенный год - последние %d квартала" % (
                              panel["quarters"][0], panel["quarters"][-1], HOLDOUT),
                          source="t414_cliff_map.champions, tick_cache H1"), ""]
    if sel["placebo_in_top3"]:
        L += ["!!! ПЛАЦЕБО В ТРОЙКЕ ЛУЧШИХ ВНУТРИСИМВОЛЬНЫХ - ОТБОР НЕ РАБОТАЕТ (приёмка п.6)", ""]
    L.append("ЭФФЕКТИВНАЯ РАЗМЕРНОСТЬ ПРИЗНАКОВ: %.1f из %d (отношение участия собственных чисел)" % (sel["eff_dim"], sel["K"]))
    L.append("НУЛЬ НА ЛУЧШЕГО (перестановка символов целиком): внутри символа лучший |rho| %.3f, p = %.3f, 95-я "
             "квантиль нуля %.3f; межсимвольный лучший %.3f, p = %.3f, квантиль %.3f" % (
                 abs(sel["rho_within"][sel["order_within"][0]]), sel["p_best_within"], sel["null_q95_within"],
                 abs(sel["rho_raw"][sel["order_raw"][0]]), sel["p_best_raw"], sel["null_q95_raw"]))
    L.append("")
    L.append("  %-16s %8s %6s   |   %-16s %8s %6s" % ("внутри символа", "rho", "место", "межсимвольный", "rho", "место"))
    for i in range(12):
        a, b = sel["order_within"][i], sel["order_raw"][i]
        L.append("  %-16s %+8.3f %6d   |   %-16s %+8.3f %6d" % (
            names[a], sel["rho_within"][a], sel["order_raw"].index(a) + 1, names[b], sel["rho_raw"][b],
            sel["order_within"].index(b) + 1))
    import numpy as np
    pl = [abs(sel["rho_within"][k]) for k, n in enumerate(names) if n.startswith("ПЛАЦЕБО")]
    L.append("  плацебо внутри символа: медиана |rho| %.3f, максимум %.3f" % (float(np.median(pl)), max(pl)))
    top_raw = [names[k] for k in sel["order_raw"][:5]]
    top_w = [names[k] for k in sel["order_within"][:5]]
    L.append("  пятёрки сырой и внутрисимвольной таблиц общих признаков: %d (%s)" % (
        len(set(top_raw) & set(top_w)), ", ".join(sorted(set(top_raw) & set(top_w))) or "-"))
    L.append("")
    L.append("ОТБОР (записан до открытия холдаута, %s): %s, тройка %s" % (
        sel.get("saved_at", "?"), sel["top1"], ", ".join(sel["top3"])))
    if ho:
        L.append("ХОЛДАУТ (%d ячеек): %s - обучение %+.3f, отложенный год %+.3f -> %s" % (
            ho["cells_holdout"], ho["top1"], ho["train"], ho["holdout"] if ho["holdout"] is not None else float("nan"),
            "ЭДЖ: тот же знак и не меньше половины" if ho["edge"] else "НЕ ПЕРЕНОСИТСЯ: меньше половины или другой знак"))
        for n in sel["top3"]:
            if n in ho["rho_holdout"]:
                L.append("  %-16s обучение %+.3f, отложенный год %+.3f" % (
                    n, sel["rho_within"][names.index(n)], ho["rho_holdout"][n]))
    else:
        L.append("ХОЛДАУТ ЕЩЁ НЕ ОТКРЫТ")
    return "\n".join(L) + "\n"


def self_test() -> int:
    import numpy as np
    assert QUARTERS[0] == (2022, 4) and QUARTERS[-1] == (2026, 2) and len(QUARTERS) == 15
    a, b = q_bounds(2024, 4)
    assert dt.datetime.fromtimestamp(a, dt.timezone.utc) == dt.datetime(2024, 10, 1, tzinfo=dt.timezone.utc)
    assert dt.datetime.fromtimestamp(b, dt.timezone.utc) == dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc)
    # quarter income: closed cycles in the quarter plus the floating's change; adjacent quarters add up
    e0 = q_bounds(2024, 1)[0]
    hrs = [e0 - 3600, e0 + 3600, q_bounds(2024, 2)[0] + 3600]
    tr = {"hourly_curves": {"long": {"hour_epoch": hrs, "floating_close": [-50.0, -20.0, 0.0]},
                            "short": {"hour_epoch": hrs, "floating_close": [0.0, None, -5.0]}},
          "cycles": [{"closed": True, "profit": 30.0, "close_time": "2024-02-01T00:00:00"},
                     {"closed": True, "profit": 7.0, "close_time": "2024-04-02T00:00:00"}]}
    q1 = quarter_income(tr, *q_bounds(2024, 1))
    q2 = quarter_income(tr, *q_bounds(2024, 2))
    assert abs(q1 - (30.0 + (-20.0) - (-50.0))) < 1e-9, q1         # 30 closed, floating -50 -> -20
    assert abs(q2 - (7.0 + (-5.0) - (-20.0))) < 1e-9, q2
    # PLANTED features must be selected and beat the null; with three real ones the placebos stay out of the top
    # three (with ONE real feature places 2-3 are noise and a placebo may take them - the accept's rule then says
    # "selection does not work" for the three, which is literally true)
    rng = np.random.default_rng(1)
    S, Q, K = 20, 15, 6
    X = rng.standard_normal((S, Q, K))
    Y = (0.9 * X[:, :, 2] + 0.6 * X[:, :, 4] + 0.5 * X[:, :, 0] + 0.4 * rng.standard_normal((S, Q))
         + rng.standard_normal((S, 1)) * 3.0)
    panel = {"symbols": ["S%d" % i for i in range(S)], "quarters": ["q%d" % i for i in range(Q)],
             "features": ["f%d" % k for k in range(K)], "X": X.tolist(), "Y": Y.tolist()}
    sel = analyse(panel, n_perm=200)
    assert sel["top1"] == "f2" and sel["p_best_within"] < 0.01 and not sel["placebo_in_top3"], sel["top1"]
    ho = holdout(panel, sel)
    assert ho["edge"] and ho["holdout"] > 0.3, ho["holdout"]
    # no relation at all: the best is not significant under the symbol-block null
    panel0 = dict(panel, Y=(rng.standard_normal((S, Q)) + rng.standard_normal((S, 1))).tolist())
    s0 = analyse(panel0, n_perm=200)
    assert s0["p_best_within"] > 0.05, s0["p_best_within"]
    assert _sha({"a": 1}) == _sha({"a": 1}) != _sha({"a": 2})
    print("t413_quarter_panel self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--train", action="store_true")
    ap.add_argument("--holdout", action="store_true")
    ap.add_argument("--rebuild", action="store_true", help="rebuild the panel from cards and bars")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.rebuild or not os.path.exists(PANEL):
        panel = build_panel()
        io.open(PANEL, "w", encoding="utf-8").write(json.dumps(panel, ensure_ascii=False))
    panel = json.load(io.open(PANEL, encoding="utf-8"))
    if a.train:
        if os.path.exists(OPENED):
            raise SystemExit("[панель] холдаут уже открыт (%s) - отбор больше не пересчитывается" % OPENED)
        sel = analyse(panel)
        sel["saved_at"] = dt.datetime.now().strftime("%d.%m.%Y %H:%M")
        sel["panel_sha"] = _sha(panel)
        io.open(SELECTION, "w", encoding="utf-8").write(json.dumps(sel, ensure_ascii=False, indent=1))
        text = render(panel, sel)
    elif a.holdout:
        if not os.path.exists(SELECTION):
            raise SystemExit("[панель] отбора нет - сначала --train")
        sel = json.load(io.open(SELECTION, encoding="utf-8"))
        if sel.get("panel_sha") != _sha(panel):
            raise SystemExit("[панель] панель изменилась после отбора - холдаут не открывается")
        if os.path.exists(OPENED):
            op = json.load(io.open(OPENED, encoding="utf-8"))
            if op.get("selection_sha") != _sha(sel):
                raise SystemExit("[панель] отбор изменён после открытия холдаута - отказ")
        else:
            io.open(OPENED, "w", encoding="utf-8").write(json.dumps(
                {"opened_at": dt.datetime.now().strftime("%d.%m.%Y %H:%M"), "selection_sha": _sha(sel)}))
        ho = holdout(panel, sel)
        text = render(panel, sel, ho)
        io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps({"selection": sel, "holdout": ho},
                                                                  ensure_ascii=False, indent=1))
    else:
        sel = json.load(io.open(SELECTION, encoding="utf-8")) if os.path.exists(SELECTION) else analyse(panel)
        text = render(panel, sel)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
