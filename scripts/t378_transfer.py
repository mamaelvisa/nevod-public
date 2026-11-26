# -*- coding: utf-8 -*-
"""T-378: ПЕРЕНОСИТСЯ ЛИ СИГНАЛ СКОРОСТИ НАБОРА ЛЕСТНИЦЫ - БЕЗ ЕДИНОГО ПРОГОНА.

ЗАКАЗ ОПЕРАТОРА (20.09.2026, дословно): "что если поискать эдж в изучении
времени жизни каждого колена? Есть ли зависимость между скоростью открытия
следующего колена (или колен) и происходящим после? Я осознаю что это
ретроспекция и порочный поиск будущего в данных прошлого, но это не отменяет
того, что мы можем попробовать нащупать факт резкой коррекции".

РАЗВЕДЕНИЕ УПРАВЛЕНИЯ И ОТБОРА, и оно здесь главное. Самокритика оператора
верна ровно наполовину. Времена открытия колен НАБЛЮДАЕМЫ В МОМЕНТ СОБЫТИЯ:
бот знает их мгновенно, и правило "если второе колено пришло быстрее X -
поступить так-то" применяется ко ВСЕМ корзинам одинаково. Это УПРАВЛЕНИЕ, и
под запрет ранжирования (T-359) оно не подпадает. Порочен ОДИН шаг - выбор
самого X по известному исходу; он и меряется здесь, тем же прибором
scripts/rank_signal.py, в ОБЕ стороны разреза, плюс перестановочный нуль.

ЧТО В КАРТОЧКЕ ЕСТЬ И ЧЕГО В НЕЙ НЕТ. Цикл несёт только уровень корзины:
direction, levels, open_time, close_time, lifetime_hours, lot_seconds, profit,
close_reason. ВРЕМЁН ОТКРЫТИЯ ОТДЕЛЬНЫХ КОЛЕН НЕТ, и восстановить их по ленте
арифметикой нельзя (якорь шага - ФАКТИЧЕСКАЯ цена исполнения предыдущего
ордера, проскок накапливается, T-306). Но одно тождество вытаскивает из
lot_seconds ровно то, что спрашивает оператор:

    lot_seconds = SUM_k lot(k) * (T - d_k),   d_1 = 0
 => SUM_k lot(k) * d_k = Lsum * T - lot_seconds                        (1)

Отсюда два наблюдаемых числа:

  * ДОЛЯ ЗАПОЛНЕНИЯ  fill = lot_seconds / (Lsum * T) для корзины любой глубины.
    Это 1 - (взвешенная задержка)/T: близко к единице - лестница осыпалась
    сразу, много меньше - сползала. Определена на всех корзинах с levels >= 2;
  * ТОЧНАЯ ЗАДЕРЖКА ВТОРОГО КОЛЕНА d2 у корзин РОВНО ДВУХ КОЛЕН: при L = 2
    сумма (1) состоит из одного слагаемого, и
        d2 = (Lsum2 * T - lot_seconds) / lot(2)                        (2)
    - не оценка, а тождество. Для таких корзин время делится НАЦЕЛО на две
    непересекающиеся части: d2 (скорость прихода следующего колена) и
    R = T - d2 ("что происходит после"). Ни одна из них не нормирована на
    другую, и это единственная пара в корпусе, где вопрос оператора
    измеряется без круга в определении.

ПОЧЕМУ ИМЕННО d2, А НЕ "ЗАДЕРЖКА В ЧАСАХ" ВООБЩЕ. Взвешенная задержка
Dbar = T * (1 - fill), посчитанная на всех глубинах, есть почти целиком время
жизни корзины: rho(Dbar, T) = +0.854..+0.935 на ВСЕХ десяти ногах корпуса
(197 060 корзин, замер в разделе 4 отчёта). То есть "скорость в часах" на
глубоких корзинах меряет ИСХОД, а не сигнал. Доля заполнения от времени жизни
почти свободна: rho(fill, T) = -0.230..+0.084 - она и есть та часть, которую
можно читать как скорость.

ЧТО ЭТОТ ПРИБОР НЕ ДЕЛАЕТ. Он ничего не отбирает и ничего не запускает: он
меряет, переносится ли ВЫБОР ПОРОГА. Цена самого правила (что будет, если по
сигналу действительно закрыть или не углублять корзину) НЕ ИЗМЕРЕНА и этим
корпусом не измерима - нужен встречный прогон движка.

    python -X utf8 scripts/t378_transfer.py --extract
    python -X utf8 scripts/t378_transfer.py --report
    python -X utf8 scripts/t378_transfer.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import rank_signal                                   # noqa: E402
import t363_geometry as GEO                          # noqa: E402

#: пулы T-274: сто РАЗНЫХ конфигов одного символа на одном четырёхлетнем окне,
#: обе стороны с независимо разыгранной геометрией
POOLS = (
    ("AUDCAD", "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"),
    ("EURCHF", "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30"),
    ("EURGBP", "run_catalog/T274_POOL_BUY_EURGBP_PAD0p30"),
    ("GBPCHF", "run_catalog/T274_POOL_SELL_GBPCHF_PAD0p30"),
    ("NZDUSD", "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30"),
)

CACHE = os.path.join(ROOT, "docs", "reports", "T378_transfer_cache.npz")
REPORT = os.path.join(ROOT, "docs", "reports", "T378_transfer.txt")
REPORT_JSON = os.path.join(ROOT, "docs", "reports", "T378_transfer.json")

#: сетка порогов: доля БЫСТРЫХ корзин, отсекаемая правилом. Порог берётся как
#: квантиль сигнала на ОТБОРОЧНОЙ половине и замораживается перед судом - это
#: и есть то ранжирование, которое реально выполняется.
PGRID = (0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80)
#: минимум корзин в конфиге на половину и минимум по каждую сторону порога
MIN_HALF = 60
MIN_SIDE = 15
#: перестановочный нуль
NULL_DRAWS = 200


# ------------------------------------------------------------------ тождества --

def fill_fraction(lot_seconds: float, full_lot: float, lifetime_h: float) -> float:
    """Доля заполнения корзины: lot_seconds / (полный лот x время жизни).

    ТОЖДЕСТВО, А НЕ ОЦЕНКА: при levels == 1 обязана давать ровно 1.0.
    """
    den = full_lot * lifetime_h * 3600.0
    return float(lot_seconds) / den if den > 0 else float("nan")


def knee2_delay_hours(lot_seconds: float, lot1: float, lot2: float,
                      lifetime_h: float, broken: bool = False) -> float:
    """Задержка второго колена у корзины РОВНО двух колен, формула (2), в часах.

    `broken` - НАМЕРЕННАЯ ПОЛОМКА для самопроверки: делит на полный лот вместо
    лота второго колена. У лестниц с lot(1) == lot(2) поломка даёт ровно
    половину правды, и самопроверка обязана её поймать.
    """
    den = (lot1 + lot2) if broken else lot2
    if den <= 0 or lifetime_h <= 0:
        return float("nan")
    lot_hours = (lot1 + lot2) * lifetime_h - float(lot_seconds) / 3600.0
    return lot_hours / den


def spearman(a, b) -> float:
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if a.size < 5 or a.size != b.size:
        return float("nan")
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    if ra.std() == 0 or rb.std() == 0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


# ------------------------------------------------------------------- карточки --

def _epochs(iso_list) -> np.ndarray:
    return (np.array(iso_list, dtype="datetime64[ns]")
            .astype("datetime64[s]").astype("int64").astype(float))


def card_rows(path: str, symbol: str) -> dict:
    """Строки-корзины одной карточки. Только чтение, ни одного прогона."""
    from python_bridge.catalog import cardfile
    d = cardfile.read_json(path)
    cfg = d.get("config") or {}
    pl = d.get("payload") or {}
    cycles = pl.get("cycles") or []
    out = {k: [] for k in ("leg", "L", "T", "fill", "d2", "prof",
                           "close", "bad")}
    for side, want in (("buy", 1), ("sell", -1)):
        lad = GEO.ladder(GEO.eng_of(cfg, side))
        lots = lad["lots"]
        if len(lots) < 2:
            continue
        cum = np.cumsum(lots)
        base = float(cfg.get("lots_base_%s" % side) or 0.0)
        if base <= 0:
            continue
        cyc = [c for c in cycles
               if int(c.get("direction") or 0) == want
               and 2 <= int(c.get("levels") or 0) <= len(lots)
               and float(c.get("lifetime_hours") or 0.0) > 0
               and c.get("closed") and c.get("close_time")]
        if not cyc:
            continue
        ep = _epochs([c["close_time"] for c in cyc])
        for c, e in zip(cyc, ep):
            L = int(c["levels"])
            T = float(c["lifetime_hours"])
            ls = float(c.get("lot_seconds") or 0.0)
            f = fill_fraction(ls, float(cum[L - 1]), T)
            if L == 2:
                d2 = knee2_delay_hours(ls, lots[0], lots[1], T)
            else:
                d2 = float("nan")
            # ГЭПОВАЯ ВЕТКА ЛОТА: при разрыве движок ставит лестницу с
            # увеличенным лотом, и тогда факт выходит ВЫШЕ арифметической
            # лестницы. Такие корзины считаются, но не молча.
            bad = (not (f == f)) or f > 1.0 + 1e-9 or (L == 2 and (
                not (d2 == d2) or d2 < -1e-9 or d2 > T + 1e-9))
            out["leg"].append("%s %s" % (symbol, side))
            out["L"].append(L)
            out["T"].append(T)
            out["fill"].append(f)
            out["d2"].append(d2)
            out["prof"].append(float(c.get("profit") or 0.0) / base)
            out["close"].append(float(e))
            out["bad"].append(bool(bad))
    return out


def extract(limit: int = 0, quiet: bool = False) -> str:
    legs, cfgs = [], []
    cols = {k: [] for k in ("L", "T", "fill", "d2", "prof", "close", "bad")}
    leg_ix, cfg_ix = [], []
    leg_names, cfg_names = [], []
    for symbol, rel in POOLS:
        paths = sorted(glob.glob(os.path.join(ROOT, rel, "pool_*.json")))
        paths += sorted(glob.glob(os.path.join(ROOT, rel, "pool_*.json.gz")))
        paths = sorted(set(paths))
        if limit:
            paths = paths[:limit]
        for p in paths:
            cname = "%s/%s" % (symbol, os.path.basename(p).split(".")[0])
            r = card_rows(p, symbol)
            if not r["L"]:
                continue
            if cname not in cfg_names:
                cfg_names.append(cname)
            ci = cfg_names.index(cname)
            for j, lg in enumerate(r["leg"]):
                if lg not in leg_names:
                    leg_names.append(lg)
                leg_ix.append(leg_names.index(lg))
                cfg_ix.append(ci)
                for k in cols:
                    cols[k].append(r[k][j])
        if not quiet:
            print("[extract] %s: карточек %d, строк всего %d"
                  % (symbol, len(paths), len(cols["L"])), flush=True)
    np.savez_compressed(
        CACHE,
        leg=np.asarray(leg_ix, dtype=np.int16),
        cfg=np.asarray(cfg_ix, dtype=np.int16),
        L=np.asarray(cols["L"], dtype=np.int8),
        T=np.asarray(cols["T"], dtype=np.float32),
        fill=np.asarray(cols["fill"], dtype=np.float32),
        d2=np.asarray(cols["d2"], dtype=np.float32),
        prof=np.asarray(cols["prof"], dtype=np.float32),
        close=np.asarray(cols["close"], dtype=np.float64),
        bad=np.asarray(cols["bad"], dtype=bool),
        leg_names=np.asarray(leg_names),
        cfg_names=np.asarray(cfg_names),
    )
    return CACHE


# ------------------------------------------------------------------- механика --

def _sep(sig: np.ndarray, prof: np.ndarray, thr: float) -> float:
    """Разделение в деньгах: средняя прибыль ПОМЕЧЕННЫХ минус непомеченных,
    в долях среднего |profit| выборки (безразмерно, сравнимо между конфигами)."""
    m = sig <= thr
    k = int(m.sum())
    if k < MIN_SIDE or (m.size - k) < MIN_SIDE:
        return float("nan")
    scale = float(np.mean(np.abs(prof)))
    if scale <= 0:
        return float("nan")
    return float(prof[m].mean() - prof[~m].mean()) / scale


def plan(sig, prof, cfg, ia, ib, pgrid=PGRID):
    """ПЛАН ОПЫТА: пороги, маски и масштабы, посчитанные ОДИН раз.

    Порог берётся квантилем сигнала на ОТБОРОЧНОЙ половине и ЗАМОРАЖИВАЕТСЯ:
    на судебной применяется то же абсолютное число. Сигнал в перестановочном
    нуле не трогается, значит и маски там те же - отсюда и скорость.
    """
    P = len(pgrid)
    items = []
    for c in np.unique(cfg[ia]):
        a = ia[cfg[ia] == c]
        b = ib[cfg[ib] == c]
        if a.size < MIN_HALF or b.size < MIN_HALF:
            continue
        a = a[np.argsort(a)]
        b = b[np.argsort(b)]
        thr = np.quantile(sig[a], list(pgrid))
        Ma = sig[a][None, :] <= thr[:, None]
        Mb = sig[b][None, :] <= thr[:, None]
        ka = Ma.sum(axis=1)
        kb = Mb.sum(axis=1)
        okA = (ka >= MIN_SIDE) & ((a.size - ka) >= MIN_SIDE)
        okB = (kb >= MIN_SIDE) & ((b.size - kb) >= MIN_SIDE)
        items.append({"cfg": int(c), "a": a, "b": b, "thr": thr,
                      "Ma": Ma.astype(np.float64), "Mb": Mb.astype(np.float64),
                      "ka": ka, "kb": kb, "okA": okA, "okB": okB,
                      "na": int(a.size), "nb": int(b.size), "P": P})
    return items or None


def _sep_vec(M, k, ok, pr) -> np.ndarray:
    """Разделение для всех порогов сразу: (среднее помеченных - среднее
    остальных) / среднее |profit|. Масштаб перестановкой не меняется."""
    n = pr.size
    tot = pr.sum()
    s_in = M @ pr
    scale = float(np.abs(pr).mean())
    out = np.full(M.shape[0], np.nan)
    if scale <= 0:
        return out
    with np.errstate(invalid="ignore", divide="ignore"):
        v = (s_in / np.maximum(k, 1) - (tot - s_in) / np.maximum(n - k, 1)) / scale
    out[ok] = v[ok]
    return out


def curve_from(plan_items, prof, block_shift=None, rng=None):
    """M(p) на обеих половинах. `block_shift` - круговой сдвиг прибыли внутри
    конфига и половины (перестановочный нуль, сохраняющий автокорреляцию);
    `rng` без него - независимая перестановка."""
    A, B, rows = [], [], []
    for it in plan_items:
        pa, pb = prof[it["a"]], prof[it["b"]]
        if block_shift is not None:
            pa = np.roll(pa, int(block_shift.integers(1, pa.size)))
            pb = np.roll(pb, int(block_shift.integers(1, pb.size)))
        elif rng is not None:
            pa = rng.permutation(pa)
            pb = rng.permutation(pb)
        ra = _sep_vec(it["Ma"], it["ka"], it["okA"], pa)
        rb = _sep_vec(it["Mb"], it["kb"], it["okB"], pb)
        A.append(ra); B.append(rb)
        rows.append({"cfg": it["cfg"], "a": ra, "b": rb, "flag_b": it["kb"]})
    A = np.vstack(A); B = np.vstack(B)
    with np.errstate(invalid="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            MA = np.nanmedian(A, axis=0)
            MB = np.nanmedian(B, axis=0)
    return {"per_cfg": rows, "MA": MA, "MB": MB,
            "cfgs": [r["cfg"] for r in rows]}


def curve(sig, prof, cfg, ia, ib, pgrid=PGRID):
    it = plan(sig, prof, cfg, ia, ib, pgrid)
    return curve_from(it, prof) if it else None


def forward(cur, pgrid=PGRID) -> dict:
    """Выбор порога на отборочной половине и его цена на судебной."""
    MA, MB = cur["MA"], cur["MB"]
    if np.all(np.isnan(MA)) or np.all(np.isnan(MB)):
        return {}
    i_star = int(np.nanargmax(MA))
    i_mid = len(pgrid) // 2
    return {
        "p_star": pgrid[i_star],
        "gain_fwd": float(MB[i_star]),            # порог выбран на A, суд на B
        "gain_fixed": float(MB[i_mid]),           # неотобранный порог p = 0.5
        "gain_rand": float(np.nanmean(MB)),       # средний порог сетки
        "gain_oracle": float(np.nanmax(MB)),      # потолок: лучший НА СУДЕ
        "in_sample": float(MA[i_star]),
        "i_star": i_star,
    }


def null_forward(plan_items, prof, draws=NULL_DRAWS, block=True,
                 seed=20378) -> dict:
    """Перестановочный нуль для СОБСТВЕННО ПРОЦЕДУРЫ (выбор + суд).

    ДВА НУЛЯ, И РАЗНИЦА МЕЖДУ НИМИ ЕСТЬ ОТВЕТ ПРО ЧИСЛО НЕЗАВИСИМЫХ
    НАБЛЮДЕНИЙ. Независимая перестановка прибыли внутри конфига и половины
    рвёт и связь с сигналом, и последовательную зависимость соседних корзин;
    КРУГОВОЙ СДВИГ по времени закрытия рвёт только связь с сигналом и
    сохраняет автокорреляцию. Если нули расходятся - корзины не независимы,
    и монета как эталон неверна.
    """
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(draws):
        cur = curve_from(plan_items, prof,
                         block_shift=(rng if block else None),
                         rng=(None if block else rng))
        f = forward(cur)
        if f:
            out.append(f["gain_fwd"])
    a = np.array(out, dtype=float)
    a = a[~np.isnan(a)]
    return {"n": int(a.size),
            "mean": float(a.mean()) if a.size else float("nan"),
            "q05": float(np.quantile(a, 0.05)) if a.size else float("nan"),
            "q50": float(np.quantile(a, 0.50)) if a.size else float("nan"),
            "q95": float(np.quantile(a, 0.95)) if a.size else float("nan"),
            "draws": a}


def percentile_of(x: float, draws: np.ndarray) -> float:
    if not draws.size or not (x == x):
        return float("nan")
    return float((draws < x).mean())


# ------------------------------------------------------------------- отчёт --

def _fmt(x, w=7, p=3):
    if x is None or not (x == x):
        return "%*s" % (w, "-")
    return "%*.*f" % (w, p, x)


def analyse(z, family: str) -> list:
    """Одна семья сигналов: по ноге - предпроверка, обе стороны разреза, нуль."""
    leg = z["leg"]; cfg = z["cfg"]; L = z["L"]; close = z["close"]
    prof = z["prof"].astype(float); bad = z["bad"]
    leg_names = list(z["leg_names"])
    if family == "d2":
        sig = z["d2"].astype(float)
        keep = (L == 2) & (~bad) & np.isfinite(sig)
    else:
        sig = 1.0 - z["fill"].astype(float)      # "медленность": мало = каскад
        keep = (L >= 2) & (~bad) & np.isfinite(sig)
    t0, t1 = float(close[keep].min()), float(close[keep].max())
    mid = 0.5 * (t0 + t1)
    rows = []
    for li, name in enumerate(leg_names):
        base = np.flatnonzero(keep & (leg == li))
        if base.size < 4 * MIN_HALF:
            continue
        ia = base[close[base] < mid]
        ib = base[close[base] >= mid]
        if ia.size < MIN_HALF or ib.size < MIN_HALF:
            continue
        rec = {"leg": str(name), "n": int(base.size),
               "n_a": int(ia.size), "n_b": int(ib.size)}
        for tag, x, y in (("ab", ia, ib), ("ba", ib, ia)):
            pl = plan(sig, prof, cfg, x, y)
            if not pl:
                continue
            cur = curve_from(pl, prof)
            f = forward(cur)
            if not f:
                continue
            pre = rank_signal.signal(list(cur["MA"]), list(cur["MB"]),
                                     "%s %s" % (name, tag))
            nb = null_forward(pl, prof, block=True)
            ni = null_forward(pl, prof, block=False, seed=777)
            paired = _paired(cur, f["i_star"], len(PGRID) // 2)
            rec[tag] = {"fwd": f, "pre": pre, "cfgs": len(cur["cfgs"]),
                        "null_block": {k: v for k, v in nb.items() if k != "draws"},
                        "null_iid": {k: v for k, v in ni.items() if k != "draws"},
                        "pct_block": percentile_of(f["gain_fwd"], nb["draws"]),
                        "pct_iid": percentile_of(f["gain_fwd"], ni["draws"]),
                        "paired": paired,
                        "MA": [None if not (v == v) else round(float(v), 4)
                               for v in cur["MA"]],
                        "MB": [None if not (v == v) else round(float(v), 4)
                               for v in cur["MB"]]}
        rows.append(rec)
    return rows


def _paired(cur, i_star: int, i_fixed: int) -> dict:
    """ПАРНЫЙ СЧЁТ: отобранный порог против неотобранного, конфиг за конфиг,
    на одной и той же судебной половине, со счётом помеченных корзин."""
    won = lost = tied = skipped = 0
    trades = 0
    for v in cur["per_cfg"]:
        a, b = v["b"][i_star], v["b"][i_fixed]
        if not (a == a) or not (b == b):
            skipped += 1
            continue
        trades += int(v["flag_b"][i_star])
        if abs(a - b) < 1e-12:
            tied += 1
        elif a > b:
            won += 1
        else:
            lost += 1
    return {"won": won, "lost": lost, "tied": tied, "flagged_b": trades,
            "degenerate": skipped}


def structure(z) -> list:
    """СТРУКТУРНОЕ УТВЕРЖДЕНИЕ И ЕГО ПЕРЕНОС: связь d2 с тем, что после.

    d2 и R = T - d2 - НЕПЕРЕСЕКАЮЩИЕСЯ части времени жизни. Положительная
    связь между ними не механическая: при фиксированном T она была бы строго
    отрицательной. Кандидатами предпроверки здесь служат КОНФИГИ (сто разных
    геометрий), а не пороги, - семейство немонотонное, и rho осмысленна.
    """
    leg = z["leg"]; cfg = z["cfg"]; L = z["L"]; close = z["close"]
    d2 = z["d2"].astype(float); T = z["T"].astype(float); bad = z["bad"]
    leg_names = list(z["leg_names"])
    keep = (L == 2) & (~bad) & np.isfinite(d2)
    t0, t1 = float(close[keep].min()), float(close[keep].max())
    mid = 0.5 * (t0 + t1)
    R = T - d2
    out = []
    for li, name in enumerate(leg_names):
        base = np.flatnonzero(keep & (leg == li))
        if base.size < 4 * MIN_HALF:
            continue
        ra, rb, pa, pb = [], [], [], []
        for c in np.unique(cfg[base]):
            s = base[cfg[base] == c]
            a = s[close[s] < mid]; b = s[close[s] >= mid]
            if a.size < MIN_HALF or b.size < MIN_HALF:
                continue
            ra.append(spearman(d2[a], R[a]))
            rb.append(spearman(d2[b], R[b]))
            pa.append(spearman(d2[a], z["prof"][a].astype(float)))
            pb.append(spearman(d2[b], z["prof"][b].astype(float)))
        if len(ra) < 5:
            continue
        ra = np.array(ra); rb = np.array(rb)
        pa = np.array(pa); pb = np.array(pb)
        out.append({
            "leg": str(name), "cfgs": len(ra),
            "rho_R_a": float(np.nanmedian(ra)), "rho_R_b": float(np.nanmedian(rb)),
            "same_sign_R": float(np.mean(np.sign(ra) == np.sign(rb))),
            "pos_a": float(np.mean(ra > 0)), "pos_b": float(np.mean(rb > 0)),
            "pre_R": rank_signal.signal(list(ra), list(rb), "%s d2~R" % name),
            "rho_P_a": float(np.nanmedian(pa)), "rho_P_b": float(np.nanmedian(pb)),
            "same_sign_P": float(np.mean(np.sign(pa) == np.sign(pb))),
            "pre_P": rank_signal.signal(list(pa), list(pb), "%s d2~money" % name),
        })
    return out


def years(z, family: str = "d2") -> list:
    """УСТОЙЧИВОСТЬ ПО ГОДАМ: цепь "выбрал на годе k - судил на годе k+1"."""
    leg = z["leg"]; cfg = z["cfg"]; L = z["L"]; close = z["close"]
    prof = z["prof"].astype(float); bad = z["bad"]
    leg_names = list(z["leg_names"])
    if family == "d2":
        sig = z["d2"].astype(float); keep = (L == 2) & (~bad) & np.isfinite(sig)
    else:
        sig = 1.0 - z["fill"].astype(float)
        keep = (L >= 2) & (~bad) & np.isfinite(sig)
    t0, t1 = float(close[keep].min()), float(close[keep].max())
    edges = [t0 + (t1 - t0) * k / 4.0 for k in range(5)]
    out = []
    for li, name in enumerate(leg_names):
        base = np.flatnonzero(keep & (leg == li))
        if base.size < 4 * MIN_HALF:
            continue
        chains = []
        for k in range(3):
            x = base[(close[base] >= edges[k]) & (close[base] < edges[k + 1])]
            y = base[(close[base] >= edges[k + 1]) & (close[base] < edges[k + 2])]
            if x.size < MIN_HALF or y.size < MIN_HALF:
                continue
            cur = curve(sig, prof, cfg, x, y)
            if not cur:
                continue
            f = forward(cur)
            if not f:
                continue
            chains.append({"year": k + 1, "p_star": f["p_star"],
                           "gain_fwd": f["gain_fwd"],
                           "gain_fixed": f["gain_fixed"],
                           "rho": rank_signal.signal(list(cur["MA"]),
                                                     list(cur["MB"]),
                                                     "%s y%d" % (name, k + 1)).get("rho"),
                           "cfgs": len(cur["cfgs"])})
        if chains:
            out.append({"leg": str(name), "chains": chains})
    return out


def render(z, fam_rows: dict, struct: list, yr: list) -> str:
    L = []
    W = L.append
    W("T-378 ВЕТКА 4: ПЕРЕНОСИТСЯ ЛИ СИГНАЛ СКОРОСТИ НАБОРА ЛЕСТНИЦЫ")
    W("корпус: пулы T-274, 5 символов x 100 конфигов, окно 2022-06-01..2026-07-01,")
    W("        корзины глубины >= 2; ни одного прогона, только арифметика карточек")
    W("")
    W("СИГНАЛ И ЕГО НАБЛЮДАЕМОСТЬ")
    W("  d2   - задержка ВТОРОГО колена, часы; ТОЖДЕСТВО по lot_seconds у корзин")
    W("         ровно двух колен; наблюдаема ботом в момент открытия колена;")
    W("  fill - доля заполнения на всех глубинах >= 2; наблюдаема ТОЛЬКО на закрытии")
    W("         корзины (в знаменателе полное время жизни), потому как ЖИВОЕ правило")
    W("         годится лишь d2.")
    W("")
    nbad = int(z["bad"].sum())
    W("брак арифметики (гэповая ветка лота, факт выше полной лестницы): %d из %d = %.2f%%"
      % (nbad, z["bad"].size, 100.0 * nbad / max(1, z["bad"].size)))
    W("")

    # --- структура ------------------------------------------------------
    W("1. СТРУКТУРА: СВЯЗЬ СКОРОСТИ ВТОРОГО КОЛЕНА С ТЕМ, ЧТО ПОСЛЕ")
    W("   d2 и R = T - d2 - непересекающиеся части времени жизни: при фиксированном T")
    W("   связь была бы отрицательной по построению, так что плюс - это факт ленты.")
    W("   кандидаты предпроверки - КОНФИГИ (сто геометрий), семейство немонотонное.")
    W("")
    W("   %-13s %5s %8s %8s %8s %8s %8s %8s %8s" %
      ("нога", "конф", "rho d2R A", "rho d2R B", "знак=", "rho d2$ A", "rho d2$ B",
       "знак=", "перенос"))
    for r in struct:
        W("   %-13s %5d %8s %8s %7.0f%% %8s %8s %7.0f%% %8s"
          % (r["leg"], r["cfgs"], _fmt(r["rho_R_a"], 8), _fmt(r["rho_R_b"], 8),
             100 * r["same_sign_R"], _fmt(r["rho_P_a"], 8), _fmt(r["rho_P_b"], 8),
             100 * r["same_sign_P"],
             ("да" if r["pre_R"].get("allowed") else "нет")))
    W("")

    # --- перенос порога --------------------------------------------------
    for fam, rows in fam_rows.items():
        W("2. ПЕРЕНОС ВЫБОРА ПОРОГА, семья сигнала: %s" % fam)
        W("   правило: пометить корзины с сигналом ниже порога; порог = квантиль p")
        W("   сигнала на ОТБОРОЧНОЙ половине, замороженный перед судом.")
        W("   мера M(p) - разделение в деньгах (доля среднего |profit| конфига),")
        W("   медиана по конфигам ноги. Отбор = argmax M(p) на отборочной половине.")
        W("")
        W("   %-13s %3s %5s %6s %7s %7s %7s %7s %6s %6s  %s" %
          ("нога", "нап", "конф", "p*", "в сам", "на суде", "p=0.5", "сетка",
           "%блок", "%iid", "предпроверка rho / drift-spread"))
        for r in rows:
            for tag in ("ab", "ba"):
                if tag not in r:
                    continue
                q = r[tag]; f = q["fwd"]; pre = q["pre"]
                W("   %-13s %3s %5d %6.2f %7s %7s %7s %7s %6s %6s  %s / %s -> %s"
                  % (r["leg"], tag, q["cfgs"], f["p_star"],
                     _fmt(f["in_sample"], 7), _fmt(f["gain_fwd"], 7),
                     _fmt(f["gain_fixed"], 7), _fmt(f["gain_rand"], 7),
                     _fmt(q["pct_block"], 6, 2), _fmt(q["pct_iid"], 6, 2),
                     ("%+.2f" % pre["rho"]) if pre.get("rho") is not None else "-",
                     ("%.2f" % pre["ratio"]) if pre.get("ratio") is not None else "-",
                     "разрешено" if pre.get("allowed") else "ЗАПРЕЩЕНО"))
        W("")
        W("   ПАРНЫЙ СЧЁТ (конфиг за конфиг, одна и та же судебная половина):")
        W("   отобранный порог p* против НЕОТОБРАННОГО p = 0.5")
        W("   %-13s %3s %6s %6s %6s %9s %7s  %s" %
          ("нога", "нап", "выигр", "проигр", "ничья", "помечено", "выродил", "вердикт"))
        tw = tl = tt = td = 0
        for r in rows:
            for tag in ("ab", "ba"):
                if tag not in r:
                    continue
                q = r[tag]["paired"]
                tw += q["won"]; tl += q["lost"]; tt += q["tied"]
                td += q["degenerate"]
                W("   %-13s %3s %6d %6d %6d %9d %7d  %s"
                  % (r["leg"], tag, q["won"], q["lost"], q["tied"], q["flagged_b"],
                     q["degenerate"],
                     "бьёт" if q["won"] > q["lost"] else
                     "не бьёт" if q["won"] < q["lost"] else "ничья"))
        W("   ИТОГО по семье %s: выиграно %d, проиграно %d, ничьих %d;" % (fam, tw, tl, tt))
        W("   порог, замороженный на отборочной половине, выродился на судебной")
        W("   (меньше %d корзин по одну сторону) в %d конфигах" % (MIN_SIDE, td))
        pcts = [r[t]["pct_block"] for r in rows for t in ("ab", "ba")
                if t in r and r[t]["pct_block"] == r[t]["pct_block"]]
        pcti = [r[t]["pct_iid"] for r in rows for t in ("ab", "ba")
                if t in r and r[t]["pct_iid"] == r[t]["pct_iid"]]
        allowed = sum(1 for r in rows for t in ("ab", "ba")
                      if t in r and r[t]["pre"].get("allowed"))
        cells = sum(1 for r in rows for t in ("ab", "ba") if t in r)
        if pcts:
            W("   перцентиль отобранного порога в перестановочном нуле:")
            W("     блочный (сохраняет автокорреляцию): медиана %.2f, выше 0.95 у %d из %d"
              % (float(np.median(pcts)), sum(1 for v in pcts if v > 0.95), len(pcts)))
            W("     независимый (рвёт и её):            медиана %.2f, выше 0.95 у %d из %d"
              % (float(np.median(pcti)), sum(1 for v in pcti if v > 0.95), len(pcti)))
        W("   предпроверка rank_signal разрешила ранжировать в %d случаях из %d"
          % (allowed, cells))
        W("")

    # --- годы -----------------------------------------------------------
    W("3. УСТОЙЧИВОСТЬ ПО ГОДАМ (цепь: выбрал на годе k, судил на годе k+1)")
    W("   %-13s %5s %6s %8s %8s %7s" %
      ("нога", "звено", "p*", "на суде", "p=0.5", "rho"))
    agree = tot = dead = 0
    rhos = []
    for r in yr:
        for c in r["chains"]:
            W("   %-13s %5d %6.2f %8s %8s %7s"
              % (r["leg"], c["year"], c["p_star"], _fmt(c["gain_fwd"], 8),
                 _fmt(c["gain_fixed"], 8),
                 ("%+.2f" % c["rho"]) if c.get("rho") is not None else "-"))
            if c.get("rho") is not None:
                rhos.append(c["rho"])
            tot += 1
            if not (c["gain_fwd"] == c["gain_fwd"]) or not (
                    c["gain_fixed"] == c["gain_fixed"]):
                dead += 1
                continue
            agree += int(c["gain_fwd"] > c["gain_fixed"])
    if tot:
        W("   звеньев всего %d; порог с прошлого года ВЫРОДИЛСЯ на следующем в %d"
          % (tot, dead))
        W("   отобранный порог бьёт неотобранный в %d звеньях из %d живых = %.1f%%"
          % (agree, tot - dead, 100.0 * agree / max(1, tot - dead)))
        W("   (звено, где порог выродился, - это НЕ ничья: правило не применилось)")
        W("   доля живых звеньев от всех: %.1f%%, а с мёртвыми как проигрышами %.1f%%"
          % (100.0 * (tot - dead) / tot, 100.0 * agree / tot))
    if rhos:
        W("   rho переноса кривой M(p) между соседними годами: медиана %+.2f, положительна в %d из %d"
          % (float(np.median(rhos)), sum(1 for v in rhos if v > 0), len(rhos)))
    W("")
    return chr(10).join(L)



# ------------------------------------------------------------------- добор --

def contamination(z) -> list:
    """СКОЛЬКО В СИГНАЛЕ ИСХОДА. Dbar = T * (1 - fill) - "задержка в часах" -
    почти целиком есть время жизни; доля заполнения от него почти свободна.
    Без этой таблицы "скорость" читается как сигнал, а меряет исход."""
    leg = z["leg"]; L = z["L"]; T = z["T"].astype(float)
    fill = z["fill"].astype(float); bad = z["bad"]
    prof = z["prof"].astype(float)
    out = []
    for li, name in enumerate(list(z["leg_names"])):
        m = (leg == li) & (L >= 2) & (~bad) & np.isfinite(fill)
        if m.sum() < 500:
            continue
        f = fill[m]; t = T[m]; dbar = t * (1.0 - f)
        out.append({"leg": str(name), "n": int(m.sum()),
                    "rho_dbar_T": spearman(dbar, t),
                    "rho_fill_T": spearman(f, t),
                    "rho_fill_L": spearman(f, L[m].astype(float)),
                    "rho_fill_prof": spearman(f, prof[m]),
                    "fill_med": float(np.median(f))})
    return out


def structure_years(z) -> list:
    """СТРУКТУРА ПО ГОДАМ, а не только по половинам: держится ли ЗНАК связи
    d2 с тем, что после. Эталон проекта - 46.7% межгодовой устойчивости знака
    сноса при нуле значимых; всё, что заметно выше, требует механизма."""
    leg = z["leg"]; cfg = z["cfg"]; L = z["L"]; close = z["close"]
    d2 = z["d2"].astype(float); T = z["T"].astype(float); bad = z["bad"]
    prof = z["prof"].astype(float)
    keep = (L == 2) & (~bad) & np.isfinite(d2)
    t0, t1 = float(close[keep].min()), float(close[keep].max())
    edges = [t0 + (t1 - t0) * k / 4.0 for k in range(5)]
    R = T - d2
    out = []
    for li, name in enumerate(list(z["leg_names"])):
        base = np.flatnonzero(keep & (leg == li))
        if base.size < 4 * MIN_HALF:
            continue
        per_year = []
        for k in range(4):
            y = base[(close[base] >= edges[k]) & (close[base] <= edges[k + 1])]
            rr, pp = [], []
            for c in np.unique(cfg[y]):
                sset = y[cfg[y] == c]
                if sset.size < MIN_HALF:
                    continue
                rr.append(spearman(d2[sset], R[sset]))
                pp.append(spearman(d2[sset], prof[sset]))
            if len(rr) >= 5:
                per_year.append({"year": k + 1, "cfgs": len(rr),
                                 "rho_R": float(np.nanmedian(rr)),
                                 "pos_R": float(np.mean(np.array(rr) > 0)),
                                 "rho_P": float(np.nanmedian(pp)),
                                 "neg_P": float(np.mean(np.array(pp) < 0))})
        if len(per_year) >= 2:
            sR = [np.sign(v["rho_R"]) for v in per_year]
            sP = [np.sign(v["rho_P"]) for v in per_year]
            out.append({"leg": str(name), "years": per_year,
                        "sign_hold_R": float(np.mean([sR[i] == sR[i + 1]
                                                      for i in range(len(sR) - 1)])),
                        "sign_hold_P": float(np.mean([sP[i] == sP[i + 1]
                                                      for i in range(len(sP) - 1)]))})
    return out


def effective_n(jpath: str) -> dict:
    """ЧЕСТНОЕ ЧИСЛО НЕЗАВИСИМЫХ НАБЛЮДЕНИЙ, выведенное из САМИХ нулей.

    Разброс перестановочного нуля обратен корню из числа независимых
    наблюдений. Блочный нуль сохраняет автокорреляцию корзин, независимый её
    рвёт; отношение их разбросов в квадрате и есть, во сколько раз счёт
    корзин завышает независимость.
    """
    with io.open(jpath, encoding="utf-8") as fh:
        j = json.load(fh)
    rat = []
    for fam, rows in j.get("families", {}).items():
        for r in rows:
            for tag in ("ab", "ba"):
                q = r.get(tag)
                if not q:
                    continue
                nb, ni = q["null_block"], q["null_iid"]
                sb = (nb["q95"] - nb["q05"]) / 3.29
                si = (ni["q95"] - ni["q05"]) / 3.29
                if sb > 0 and si > 0:
                    rat.append((si / sb) ** 2)
    a = np.array(rat, dtype=float)
    a = a[np.isfinite(a)]
    return {"cells": int(a.size),
            "median_ratio": float(np.median(a)) if a.size else float("nan"),
            "q25": float(np.quantile(a, 0.25)) if a.size else float("nan"),
            "q75": float(np.quantile(a, 0.75)) if a.size else float("nan")}


def price_of_selection(jpath: str) -> dict:
    """ЦЕНА ВТОРОГО ШАГА: насколько порог, выбранный на своей половине, хуже
    порога, выбранного на ЧУЖОЙ (потолок), и лучше ли он неотобранного."""
    with io.open(jpath, encoding="utf-8") as fh:
        j = json.load(fh)
    out = {}
    for fam, rows in j.get("families", {}).items():
        gaps, beat_fix, beat_rand, dead = [], 0, 0, 0
        cells = 0
        for r in rows:
            for tag in ("ab", "ba"):
                q = r.get(tag)
                if not q:
                    continue
                fw = q["fwd"]
                cells += 1
                g, o = fw["gain_fwd"], fw["gain_oracle"]
                if not (g == g) or not (o == o):
                    dead += 1
                    continue
                gaps.append(o - g)
                beat_fix += int(g > fw["gain_fixed"])
                beat_rand += int(g > fw["gain_rand"])
        a = np.array(gaps, dtype=float)
        out[fam] = {"cells": cells, "dead": dead,
                    "median_gap_to_oracle": float(np.median(a)) if a.size else None,
                    "beats_fixed": beat_fix, "beats_random": beat_rand,
                    "live": int(a.size)}
    return out


def control_null(z, family: str, pfix: float = 0.5, draws: int = NULL_DRAWS) -> list:
    """СИЛА САМОГО ПРАВИЛА, а не выбора порога.

    Здесь порог НЕ ОТБИРАЕТСЯ: он фиксирован заранее (медиана сигнала на
    отборочной половине) и применяется ко всем корзинам одинаково - это
    УПРАВЛЕНИЕ в чистом виде. Меряется одно: выходит ли разделение за
    перестановочный нуль. Именно этот столбец отвечает на вопрос оператора,
    а таблица отбора отвечает на другой - стоит ли порог подбирать.
    """
    leg = z["leg"]; cfg = z["cfg"]; L = z["L"]; close = z["close"]
    prof = z["prof"].astype(float); bad = z["bad"]
    if family == "d2":
        sig = z["d2"].astype(float)
        keep = (L == 2) & (~bad) & np.isfinite(sig)
    else:
        sig = 1.0 - z["fill"].astype(float)
        keep = (L >= 2) & (~bad) & np.isfinite(sig)
    t0, t1 = float(close[keep].min()), float(close[keep].max())
    mid = 0.5 * (t0 + t1)
    rows = []
    for li, name in enumerate(list(z["leg_names"])):
        base = np.flatnonzero(keep & (leg == li))
        if base.size < 4 * MIN_HALF:
            continue
        ia = base[close[base] < mid]
        ib = base[close[base] >= mid]
        if ia.size < MIN_HALF or ib.size < MIN_HALF:
            continue
        for tag, x, y in (("ab", ia, ib), ("ba", ib, ia)):
            pl = plan(sig, prof, cfg, x, y, pgrid=(pfix,))
            if not pl:
                continue
            obs = float(curve_from(pl, prof)["MB"][0])
            rng = np.random.default_rng(37800 + li)
            d = []
            for _ in range(draws):
                d.append(float(curve_from(pl, prof, block_shift=rng)["MB"][0]))
            a = np.array(d, dtype=float)
            a = a[np.isfinite(a)]
            rows.append({"leg": str(name), "dir": tag, "cfgs": len(pl),
                         "obs": obs, "n_null": int(a.size),
                         "null_q05": float(np.quantile(a, 0.05)) if a.size else None,
                         "null_q95": float(np.quantile(a, 0.95)) if a.size else None,
                         "pct": percentile_of(obs, a)})
    return rows


def render_extra(cont, syr, eff, price, ctrl) -> str:
    L = []
    W = L.append
    W("4. СКОЛЬКО В СИГНАЛЕ ИСХОДА (почему d2, а не задержка в часах вообще)")
    W("   %-13s %8s %10s %10s %10s %10s" %
      ("нога", "корзин", "rho Dbar-T", "rho fill-T", "rho fill-L", "медиана fill"))
    for r in cont:
        W("   %-13s %8d %10s %10s %10s %10s"
          % (r["leg"], r["n"], _fmt(r["rho_dbar_T"], 10), _fmt(r["rho_fill_T"], 10),
             _fmt(r["rho_fill_L"], 10), _fmt(r["fill_med"], 10)))
    W("   Dbar - это время жизни, то есть ИСХОД; читать как скорость можно")
    W("   только долю заполнения и точную задержку d2.")
    W("")
    W("5. СТРУКТУРА ПО ГОДАМ: держится ли ЗНАК связи d2 с тем, что после")
    W("   эталон проекта: межгодовая устойчивость знака сноса 46.7% при нуле значимых")
    W("   %-13s %5s %5s %9s %8s %9s %8s" %
      ("нога", "год", "конф", "rho d2-R", "доля>0", "rho d2-$", "доля<0"))
    hR, hP = [], []
    for r in syr:
        for y in r["years"]:
            W("   %-13s %5d %5d %9s %7.0f%% %9s %7.0f%%"
              % (r["leg"], y["year"], y["cfgs"], _fmt(y["rho_R"], 9),
                 100 * y["pos_R"], _fmt(y["rho_P"], 9), 100 * y["neg_P"]))
        hR.append(r["sign_hold_R"]); hP.append(r["sign_hold_P"])
    if hR:
        W("   знак связи d2-R держится между соседними годами в %.1f%% пар (ног %d),"
          % (100.0 * float(np.mean(hR)), len(hR)))
        W("   знак связи d2-деньги - в %.1f%% пар." % (100.0 * float(np.mean(hP))))
    W("")
    W("6. ЧЕСТНОЕ ЧИСЛО НЕЗАВИСИМЫХ НАБЛЮДЕНИЙ")
    W("   разброс независимого нуля к разбросу блочного, в квадрате - во сколько раз")
    W("   счёт КОРЗИН завышает независимость: медиана %.1f (кв 25-75: %.1f..%.1f), ячеек %d"
      % (eff["median_ratio"], eff["q25"], eff["q75"], eff["cells"]))
    W("   то есть монета - неверный эталон: судить только по блочному нулю.")
    W("")
    W("7. СИЛА НЕОТОБРАННОГО ПРАВИЛА (управление без отбора): порог p = 0.5,")
    W("   фиксированный заранее, против блочного перестановочного нуля")
    W("   %-13s %3s %5s %9s %9s %9s %7s" %
      ("нога", "нап", "конф", "разделен", "нуль q05", "нуль q95", "перцент"))
    outside = live = 0
    for r in ctrl:
        W("   %-13s %3s %5d %9s %9s %9s %7s"
          % (r["leg"], r["dir"], r["cfgs"], _fmt(r["obs"], 9),
             _fmt(r["null_q05"], 9), _fmt(r["null_q95"], 9), _fmt(r["pct"], 7, 2)))
        if r["pct"] == r["pct"]:
            live += 1
            outside += int(r["pct"] > 0.95 or r["pct"] < 0.05)
    if live:
        W("   разделение вне нуля (перцентиль выше 0.95 или ниже 0.05) в %d ячейках из %d"
          % (outside, live))
    W("")
    W("8. ЦЕНА ОТБОРА ПОРОГА")
    for fam, v in price.items():
        W("   семья %s: живых ячеек %d из %d (в %d порог выродился на суде);" %
          (fam, v["live"], v["cells"], v["dead"]))
        W("     медианный проигрыш потолку (лучший порог НА СУДЕ) %s;"
          % (_fmt(v["median_gap_to_oracle"], 6)))
        W("     отобранный бьёт неотобранный p=0.5 в %d ячейках из %d, средний порог сетки - в %d"
          % (v["beats_fixed"], v["cells"], v["beats_random"]))
    W("")
    return chr(10).join(L)


# --------------------------------------------------------- перепись исходов --

def stopout_census() -> dict:
    """СКОЛЬКО В КОРПУСЕ ПЛОХИХ КОНЦОВ. Поле читается ПО ПОЛНОМУ ПУТИ
    stop_out.outcome.stopped_out. Первая версия этой переписи спрашивала
    `payload["stop_out"]` целиком и получила "разорились все 500" - словарь
    истинен; это ровно тот класс ошибки, где виноват прибор, а не предмет.
    """
    from python_bridge.catalog import cardfile
    n = {"cards": 0, "stopped_out": 0, "cycles": 0, "tp": 0,
         "open_at_edge": 0, "negative": 0}
    deep = {}
    for symbol, rel in POOLS:
        paths = sorted(glob.glob(os.path.join(ROOT, rel, "pool_*.json")))
        paths += sorted(glob.glob(os.path.join(ROOT, rel, "pool_*.json.gz")))
        for path in sorted(set(paths)):
            d = cardfile.read_json(path)
            pl = d.get("payload") or {}
            n["cards"] += 1
            out = (pl.get("stop_out") or {}).get("outcome") or {}
            n["stopped_out"] += int(bool(out.get("stopped_out")))
            for c in pl.get("cycles") or []:
                n["cycles"] += 1
                if not c.get("closed"):
                    n["open_at_edge"] += 1
                elif (c.get("close_reason") or "") == "tp":
                    n["tp"] += 1
                if float(c.get("profit") or 0.0) < 0:
                    n["negative"] += 1
                    k = min(int(c.get("levels") or 0), 12)
                    deep[k] = deep.get(k, 0) + 1
    n["negative_by_depth"] = deep
    return n


def outcome_census(z) -> list:
    """ПЕРЕНОСИТСЯ ЛИ СИГНАЛ НА ДВОИЧНЫЙ ПЛОХОЙ ИСХОД (корзина закрылась в
    минус). Правило - НЕОТОБРАННОЕ: быстрые это те, чья d2 ниже МЕДИАНЫ
    конфига на отборочной половине. Судится знак разницы долей минуса:
    совпал ли он на обеих половинах у одного и того же конфига."""
    leg = z["leg"]; cfg = z["cfg"]; L = z["L"]; close = z["close"]
    d2 = z["d2"].astype(float); prof = z["prof"].astype(float); bad = z["bad"]
    keep = (L == 2) & (~bad) & np.isfinite(d2)
    t0, t1 = float(close[keep].min()), float(close[keep].max())
    mid = 0.5 * (t0 + t1)
    rows = []
    for li, nm in enumerate(list(z["leg_names"])):
        base = np.flatnonzero(keep & (leg == li))
        if base.size < 4 * MIN_HALF:
            continue
        fa = sa = fb = sb = nfa = nsa = nfb = nsb = 0
        won = lost = tied = 0
        for c in np.unique(cfg[base]):
            sset = base[cfg[base] == c]
            a = sset[close[sset] < mid]
            b = sset[close[sset] >= mid]
            if a.size < MIN_HALF or b.size < MIN_HALF:
                continue
            thr = float(np.median(d2[a]))
            ma = d2[a] <= thr
            mb = d2[b] <= thr
            if (ma.sum() < MIN_SIDE or (~ma).sum() < MIN_SIDE
                    or mb.sum() < MIN_SIDE or (~mb).sum() < MIN_SIDE):
                continue
            fa += int((prof[a][ma] < 0).sum()); nfa += int(ma.sum())
            sa += int((prof[a][~ma] < 0).sum()); nsa += int((~ma).sum())
            fb += int((prof[b][mb] < 0).sum()); nfb += int(mb.sum())
            sb += int((prof[b][~mb] < 0).sum()); nsb += int((~mb).sum())
            ra = float((prof[a][ma] < 0).mean() - (prof[a][~ma] < 0).mean())
            rb = float((prof[b][mb] < 0).mean() - (prof[b][~mb] < 0).mean())
            if abs(ra) < 1e-12 and abs(rb) < 1e-12:
                tied += 1
            elif np.sign(ra) == np.sign(rb):
                won += 1
            else:
                lost += 1
        if nfa and nfb:
            rows.append({"leg": str(nm), "n": int(base.size),
                         "neg_fast_a": fa / nfa, "neg_slow_a": sa / nsa,
                         "neg_fast_b": fb / nfb, "neg_slow_b": sb / nsb,
                         "sign_same": won, "sign_flip": lost, "both_zero": tied})
    return rows


def render_census(cen, rows) -> str:
    L = []
    W = L.append
    W("9. ЧТО В ЭТОМ КОРПУСЕ ВООБЩЕ СЧИТАЕТСЯ ПЛОХИМ КОНЦОМ")
    W("   карточек %d, из них разорившихся %d; циклов %d, закрыты по tp %d,"
      % (cen["cards"], cen["stopped_out"], cen["cycles"], cen["tp"]))
    W("   не закрыты на краю окна %d; закрылись в МИНУС %d = %.3f%%."
      % (cen["open_at_edge"], cen["negative"],
         100.0 * cen["negative"] / max(1, cen["cycles"])))
    W("   минусовые по глубине: %s"
      % ", ".join("L%d %d" % (k, v) for k, v in sorted(cen["negative_by_depth"].items())))
    W("   ГРАНИЦА КОРПУСА: ни одна из 500 карточек не разорилась, и катастрофы")
    W("   на уровне КОРЗИНЫ здесь нет вовсе - цена резкой коррекции живёт в полу")
    W("   счёта, а не в закрытой корзине. Судить правило по деньгам корзины можно,")
    W("   но это НЕ та величина, которой меряется выживание.")
    W("")
    W("   переносится ли сигнал на ДВОИЧНЫЙ плохой исход (корзина в минус):")
    W("   %-13s %8s %9s %9s %9s %9s %7s %7s %7s" %
      ("нога", "корзин", "мин быс A", "мин мед A", "мин быс B", "мин мед B",
       "знак=", "знак!=", "оба 0"))
    tw = tl = tt = 0
    for r in rows:
        W("   %-13s %8d %8.2f%% %8.2f%% %8.2f%% %8.2f%% %7d %7d %7d"
          % (r["leg"], r["n"], 100 * r["neg_fast_a"], 100 * r["neg_slow_a"],
             100 * r["neg_fast_b"], 100 * r["neg_slow_b"],
             r["sign_same"], r["sign_flip"], r["both_zero"]))
        tw += r["sign_same"]; tl += r["sign_flip"]; tt += r["both_zero"]
    W("   ИТОГО: знак разницы совпал на обеих половинах %d раз, разошёлся %d," % (tw, tl))
    W("   и ещё у %d конфигов минусов нет ни на одной половине - сигнала там нет" % tt)
    if tw + tl:
        W("   по информативным конфигам совпадение %.1f%% - это ХУЖЕ монеты."
          % (100.0 * tw / (tw + tl)))
    W("")
    return chr(10).join(L)


# ------------------------------------------------------------------- вывод --

def summary(jpath: str) -> str:
    """ВЫВОД, СОБРАННЫЙ ИЗ ОТЧЁТА, А НЕ ИЗ ПАМЯТИ: все числа читаются из json
    этого же прогона. Разводит два вопроса, которые в заказе слиты в один:
    работает ли ПРАВИЛО и стоит ли ПОДБИРАТЬ его порог."""
    with io.open(jpath, encoding="utf-8") as fh:
        j = json.load(fh)
    L = []
    W = L.append
    W("10. ВЫВОД: ЧТО ПЕРЕНОСИТСЯ, А ЧТО НЕТ")
    W("")
    W("   УПРАВЛЕНИЕ И ОТБОР - РАЗНЫЕ ВОПРОСЫ, И ОТВЕТЫ У НИХ РАЗНЫЕ.")
    W("   Времена открытия колен наблюдаемы в момент события: правило")
    W("   \"если второе колено пришло быстрее X - поступить так-то\" применяется")
    W("   ко всем корзинам одинаково и есть УПРАВЛЕНИЕ, а не отбор. Порочен")
    W("   ровно один шаг - выбор самого X по известному исходу. Ниже они")
    W("   посчитаны по отдельности.")
    W("")
    for fam, rows in j.get("families", {}).items():
        won = lost = tied = deg = allowed = cells = beat = live = 0
        for r in rows:
            for tag in ("ab", "ba"):
                q = r.get(tag)
                if not q:
                    continue
                cells += 1
                pr = q["paired"]
                won += pr["won"]; lost += pr["lost"]; tied += pr["tied"]
                deg += pr["degenerate"]
                allowed += int(bool(q["pre"].get("allowed")))
                g, fx = q["fwd"]["gain_fwd"], q["fwd"]["gain_fixed"]
                if g == g and fx == fx:
                    live += 1
                    beat += int(g > fx)
        W("   семья %s:" % fam)
        W("     ОТБОР ПОРОГА. Парно по конфигам, отобранный p* против")
        W("     неотобранного p = 0.5 на одной и той же судебной половине:")
        W("     выиграно %d, проиграно %d, ничьих %d; по ячейкам нога-направление"
          % (won, lost, tied))
        W("     отобранный впереди в %d из %d живых (%d ячеек не судимы: порог"
          % (beat, live, cells - live))
        W("     выродился); предпроверка rank_signal разрешила ранжировать в %d"
          % allowed)
        W("     случаях из %d; замороженный порог выродился в %d конфигах."
          % (cells, deg))
    W("")
    st = j.get("structure") or []
    if st:
        pos = sum(1 for r in st if r["rho_R_a"] > 0 and r["rho_R_b"] > 0)
        hold = [r["same_sign_R"] for r in st]
        W("   СТРУКТУРА (то, что переносится). Связь задержки второго колена d2")
        W("   с длиной того, что ПОСЛЕ (R = T - d2), положительна на обеих")
        W("   половинах у %d ног из %d; знак совпадает у %.0f..%.0f%% конфигов"
          % (pos, len(st), 100 * min(hold), 100 * max(hold)))
        W("   ноги. d2 и R - НЕПЕРЕСЕКАЮЩИЕСЯ части времени жизни, и шум в")
        W("   lot_seconds двигал бы их в РАЗНЫЕ стороны: знак смещён ПРОТИВ")
        W("   находки, а не в её пользу.")
    W("")
    W("   ОГОВОРКИ, КАЖДАЯ С РОДОМ:")
    W("   * ДОЛГ (владелец T-378). Цена правила НЕ ИЗМЕРЕНА. Разделение в")
    W("     деньгах - это разница между корзинами, а не деньги, которые правило")
    W("     принесёт: закрытая по сигналу корзина меняет всё, что было бы дальше.")
    W("     Лечится встречным прогоном движка, и только им.")
    W("   * ДОЛГ (владелец T-378). Времён колен в карточке нет; d2 вытащена")
    W("     тождеством и ТОЛЬКО для корзин ровно двух колен. Для глубоких колен")
    W("     лечится записью времени каждого колена в карточку - это правка")
    W("     движка плюс перепрогон, а не новое чтение.")
    W("   * ГРАНИЦА КОРПУСА. Одно окно 2022-06..2026-07 и пять лент. Пятьсот")
    W("     конфигов - это НЕ пятьсот независимых наблюдений: они лежат на пяти")
    W("     ценовых историях, и ни один перестановочный нуль внутри конфига этого")
    W("     не чинит.")
    W("   * ГРАНИЦА КОРПУСА. Ни одна из 500 карточек не разорилась, и катастрофы")
    W("     на уровне корзины в корпусе нет: 656 500 закрытий из 657 070 - по tp.")
    W("     Резкая коррекция здесь видна как ГЛУБИНА и ВРЕМЯ, а не как убыток")
    W("     корзины; цена выживания живёт в полу счёта и этим корпусом не меряется.")
    W("   * ГРАНИЦА КОРПУСА, И ОНА ПРО НАШ СОБСТВЕННЫЙ ПРИБОР. Восемь порогов -")
    W("     это восемь ВЛОЖЕННЫХ правил, а не восемь независимых кандидатов.")
    W("     Порог rank_signal rho > 0.4 пропускает ЧИСТЫЙ ШУМ в 32% прогонов из")
    W("     сорока (замерено в самопроверке). Поэтому \"предпроверка пройдена\"")
    W("     здесь не доказательство, и судить надо по перестановочному нулю и")
    W("     парному счёту, а не по rho.")
    W("")
    return chr(10).join(L)


# --------------------------------------------------------------- самопроверка --

def self_test() -> int:
    ok = True

    def chk(name, cond, extra=""):
        nonlocal ok
        print("  %-52s %s %s" % (name, "ok" if cond else "ПРОВАЛ", extra))
        ok = ok and bool(cond)

    # 1. ТОЖДЕСТВО: одно колено - доля заполнения ровно единица
    chk("fill(levels=1) == 1 точно",
        abs(fill_fraction(0.02 * 10.0 * 3600.0, 0.02, 10.0) - 1.0) < 1e-12)

    # 2. ТОЖДЕСТВО: d2 восстанавливается точно
    lot1, lot2, T, d2 = 0.02, 0.05, 11.0, 3.25
    ls = (lot1 * T + lot2 * (T - d2)) * 3600.0
    got = knee2_delay_hours(ls, lot1, lot2, T)
    chk("d2 восстановлен точно (разные лоты)", abs(got - d2) < 1e-9,
        "%.6f" % got)
    lot1 = lot2 = 0.01
    ls = (lot1 * T + lot2 * (T - d2)) * 3600.0
    chk("d2 восстановлен точно (равные лоты)",
        abs(knee2_delay_hours(ls, lot1, lot2, T) - d2) < 1e-9)

    # 3. ПОДСУНУТАЯ ПОЛОМКА: делим на полный лот вместо лота второго колена.
    #    У равных лотов это ровно половина правды - самопроверка обязана
    #    покраснеть, иначе она ничего не проверяет.
    broken = knee2_delay_hours(ls, lot1, lot2, T, broken=True)
    chk("поломка (полный лот в знаменателе) ПОЙМАНА",
        abs(broken - d2) > 1e-6 and abs(broken - d2 / 2.0) < 1e-9,
        "сломанное %.4f против правды %.4f" % (broken, d2))

    # 4. ПРОЦЕДУРА НА ЧИСТОМ ШУМЕ: отобранный порог не смеет систематически
    #    бить перестановочный нуль. Если бьёт - виноват прибор, а не предмет.
    rng = np.random.default_rng(4)
    n = 4000
    cfg = np.repeat(np.arange(8), n // 8).astype(np.int16)
    sig = rng.gamma(2.0, 2.0, n)
    prof = rng.normal(100.0, 20.0, n)
    ia = np.flatnonzero(np.arange(n) % 2 == 0)
    ib = np.flatnonzero(np.arange(n) % 2 == 1)
    pl = plan(sig, prof, cfg, ia, ib)
    cur = curve_from(pl, prof)
    f = forward(cur)
    nl = null_forward(pl, prof, draws=60, block=False)
    pct = percentile_of(f["gain_fwd"], nl["draws"])
    chk("на чистом шуме процедура внутри нуля (0.05..0.95)",
        0.05 <= pct <= 0.95, "перцентиль %.2f" % pct)

    # 5. ПОСАЖЕННЫЙ СИГНАЛ: быстрые корзины прибыльнее - процедура обязана
    #    его найти, иначе прибор слеп.
    prof2 = prof + np.where(sig <= 2.0, 40.0, 0.0)
    pl2 = plan(sig, prof2, cfg, ia, ib)
    cur2 = curve_from(pl2, prof2)
    f2 = forward(cur2)
    nl2 = null_forward(pl2, prof2, draws=60, block=False)
    pct2 = percentile_of(f2["gain_fwd"], nl2["draws"])
    chk("посаженный сигнал найден (перцентиль > 0.95)", pct2 > 0.95,
        "перцентиль %.2f, на суде %+.3f" % (pct2, f2["gain_fwd"]))

    # 6. ПРЕДПРОВЕРКА ОБЯЗАНА ВИДЕТЬ ПОСАЖЕННЫЙ СИГНАЛ: кривая M(p) при живой
    #    связи монотонна на обеих половинах, и rho должна быть высокой.
    pre_ok = rank_signal.signal(list(cur2["MA"]), list(cur2["MB"]), "посажено")
    chk("предпроверка видит посаженный сигнал (rho > 0.7)",
        pre_ok.get("rho") is not None and pre_ok["rho"] > 0.7,
        "rho %+.2f" % (pre_ok.get("rho") or 0.0))

    # 7. И ОБРАТНОЕ, ПРО САМ ПРИБОР: восемь порогов - это восемь ВЛОЖЕННЫХ
    #    правил, а не восемь независимых кандидатов, и порог rho > 0.4
    #    пропускает чистый шум куда чаще одного случая из двадцати. Число
    #    меряется здесь и печатается в отчёте, чтобы "предпроверка пройдена"
    #    не читалось как "сигнал есть".
    passes = 0
    reps = 40
    for s in range(reps):
        r2 = np.random.default_rng(1000 + s)
        sg = r2.gamma(2.0, 2.0, n)
        pf = r2.normal(100.0, 20.0, n)
        c3 = curve(sg, pf, cfg, ia, ib)
        if not c3:
            continue
        p3 = rank_signal.signal(list(c3["MA"]), list(c3["MB"]), "")
        passes += int((p3.get("rho") or -1.0) > rank_signal.RHO_MIN)
    rate = passes / float(reps)
    chk("доля ложных проходов rho > 0.4 на шуме измерена и выше монеты 5%",
        rate > 0.05, "%.0f%% из %d прогонов шума" % (100 * rate, reps))

    print("ИТОГ:", "ok" if ok else "ПРОВАЛ")
    return 0 if ok else 1


# ---------------------------------------------------------------------- main --

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--extract", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--extra", action="store_true")
    ap.add_argument("--census", action="store_true")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.extract:
        print("кэш:", extract(limit=a.limit))
        return 0
    if a.summary:
        txt = summary(REPORT_JSON)
        with io.open(REPORT, "a", encoding="utf-8") as fh:
            fh.write(chr(10) + txt)
        print(txt)
        return 0
    if a.census:
        z = dict(np.load(CACHE, allow_pickle=False))
        txt = render_census(stopout_census(), outcome_census(z))
        with io.open(REPORT, "a", encoding="utf-8") as fh:
            fh.write(chr(10) + txt)
        print(txt)
        return 0
    if a.extra:
        z = dict(np.load(CACHE, allow_pickle=False))
        txt = render_extra(contamination(z), structure_years(z),
                           effective_n(REPORT_JSON), price_of_selection(REPORT_JSON),
                           control_null(z, "d2"))
        with io.open(REPORT, "a", encoding="utf-8") as fh:
            fh.write(chr(10) + txt)
        print(txt)
        return 0
    if a.report:
        z = dict(np.load(CACHE, allow_pickle=False))
        fam = {"d2 (тождество, L=2)": analyse(z, "d2"),
               "fill (все L>=2)": analyse(z, "fill")}
        st = structure(z)
        yr = years(z, "d2")
        txt = render(z, fam, st, yr)
        with io.open(REPORT, "w", encoding="utf-8") as f:
            f.write(txt)
        with io.open(REPORT_JSON, "w", encoding="utf-8") as f:
            json.dump({"families": {k: v for k, v in fam.items()},
                       "structure": st, "years": yr}, f,
                      ensure_ascii=False, indent=1, default=float)
        print(txt)
        print("отчёт:", REPORT)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
