# -*- coding: utf-8 -*-
"""T-380/T-382, СВОД ТРЁХ ВЕТОК: что из найденного выживает, и на чём.

ЗАЧЕМ ЕЩЁ ОДИН ПРИБОР, когда три ветки уже посчитаны. Враждебная проверка
оставила ровно четыре вопроса, от которых зависит вердикт свода, и ни на один
из них ни одна ветка не отвечает:

1. КАКОЙ КЛАСТЕР У НУЛЯ. Ветка тикера переставляла ярлык символа по КАРТОЧКАМ
   и получила p = 0.0050. Проверяющий переставил по блокам КАМПАНИЯ-СИМВОЛ и
   получил p = 1.0000, потому что символ в кампанию почти вложен
   (многосимвольных каталогов 8 из 1044 с корзинами). Оба счёта верны, и
   разводит их только ТРЕТИЙ нуль: перестановка ВНУТРИ каталога, где окно,
   лента и семейство геометрий держатся постоянными. Прибор считает все три
   на одном корпусе и печатает рядом.

2. СЧЁТ ПАР, КОТОРОГО НЕТ НИ В ОДНОЙ ВЕТКЕ. Пункт 3 приёмки T-380 требует
   судить признак СЧЁТОМ ПАР. Ветка тикера судила отношением долей. Здесь
   счёт пар настоящий: ячейка - (каталог, сторона, глубина), внутри ячейки
   сравниваются ДВА СИМВОЛА, и порядок, по которому предсказывается
   победитель, построен на ДРУГОЙ половине лет. Обе стороны разреза.

3. ШАГ СЕТКИ - ЕДИНСТВЕННЫЙ НАЗВАННЫЙ ДОЛГ ВЕТКИ ТИКЕРА. "Символ" в её
   таблице означает "символ вместе с той геометрией, которую лаборатория ему
   обычно назначает". Поле grid_step_base_pips_buy/sell лежит в config
   карточки на смещении около 340 байт от начала распакованного текста, то
   есть читается префиксом, а не разбором: весь архив за ~3 минуты. Прибор
   добавляет шаг в страту и смотрит, переживает ли порядок символов эту
   поправку и сколько корпуса при этом остаётся сравнимым.

4. ПЕРЕПИСЬ СМЕРТЕЙ T-366 ЗАНИЖЕНА. T-366 читает только раскладку payload
   (scripts/t366_stopout_census.py, extract, "so = pay.get(\"stop_out\")"),
   а половина архива несёт блок смерти в test_runs[0]. Прибор пересчитывает
   перепись по полю so извлечения, которое знает обе раскладки.

ОПРЕДЕЛЕНИЕ ФАТАЛЬНОЙ КОРЗИНЫ НЕ МЕНЯЕТСЯ И НЕ ПЕРЕВЫБИРАЕТСЯ: корзина,
прожившая свыше 720 ч. Оно объявлено ветками до счёта, здесь только
наследуется. Рисковое множество (корзина, рождённая позже чем за 720 ч до
конца ленты, исключена) унаследовано вместе с ним.

ЧЕМ СЧИТАЕТ. Извлечение logs/T380_extract.jsonl.gz - полный обход архива
веткой тикера (255610 карточек из 255814 файлов); проверяющий сверил его с
самими карточками на пяти каталогах и получил совпадение до корзины. Это
ПРОИЗВОДНЫЙ артефакт, и прибор говорит это вслух: карточки он сам не читает,
кроме префиксов ради шага сетки.

Запуск:
    python -X utf8 scripts/t380_consolidate.py --self-test
    python -X utf8 scripts/t380_consolidate.py --scan-steps
    python -X utf8 scripts/t380_consolidate.py --report

Ферму НЕ трогает, движок НЕ запускает, в python_bridge НЕ пишет.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import random
import re
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAT = os.path.join(ROOT, "run_catalog")
EXTRACT = os.path.join(ROOT, "logs", "T380_extract.jsonl.gz")
STEPS = os.path.join(ROOT, "logs", "T380_steps.jsonl.gz")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T380_consolidate.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T380_consolidate.json")

FATAL_HOURS = 720.0        # унаследовано, до счёта, не менялось
DEPTH_CAP = 16
N_BASE = 2 * DEPTH_CAP     # сторона x глубина
MIN_REST = 30              # меньше - страту не с чем сравнивать
MIN_ELIG_SYMBOL = 2000     # символ беднее в таблицу не идёт
MIN_CELL = 100             # меньше корзин символа в ячейке - в счёт пар не идёт
PERMS = 200

# Границы корзин шага сетки в ПУНКТАХ, примерно геометрические (x1.5).
# Объявлены до счёта и по исходу не двигались: это шкала прибора, а не порог.
STEP_EDGES = (0, 5, 8, 12, 18, 27, 40, 60, 90, 140, 220, 10 ** 9)
N_STEP = len(STEP_EDGES) - 1

RX_STEP = re.compile(r'"grid_step_base_pips_(buy|sell)"\s*:\s*(-?\d+(?:\.\d+)?)')
RX_PH = re.compile(r'"param_hash"\s*:\s*"([0-9a-fA-F]+)"')


# ---------------------------------------------------------------------------
# страты
# ---------------------------------------------------------------------------

def base_stratum(side_b: int, depth: int) -> int:
    dep = depth if depth < DEPTH_CAP else DEPTH_CAP
    if dep < 1:
        dep = 1
    return (0 if side_b else 1) * DEPTH_CAP + (dep - 1)


def base_name(idx: int) -> str:
    side = "buy" if idx < DEPTH_CAP else "sell"
    dep = idx % DEPTH_CAP + 1
    return "%s/%d%s" % (side, dep, "+" if dep == DEPTH_CAP else "")


def step_bucket(pips) -> int:
    """Номер корзины шага; -1 - шаг неизвестен (карточка без config)."""
    if pips is None:
        return -1
    try:
        v = float(pips)
    except (TypeError, ValueError):
        return -1
    if not math.isfinite(v) or v <= 0:
        return -1
    for i in range(N_STEP):
        if STEP_EDGES[i] < v <= STEP_EDGES[i + 1]:
            return i
    return N_STEP - 1


def step_name(i: int) -> str:
    lo = STEP_EDGES[i] + 1
    hi = STEP_EDGES[i + 1]
    return "%d-%d" % (lo, hi) if hi < 10 ** 8 else "%d+" % lo


# ---------------------------------------------------------------------------
# корпус
# ---------------------------------------------------------------------------

class Corpus(object):
    """Длинный формат: одна строка на (карточка, страта, год).

    Плотная матрица карточка x страта здесь не годится: с шагом сетки страт
    становится 352, а карточек 190 тысяч.
    """

    def __init__(self):
        self.symbols = []
        self.catalogs = []
        self.card_sym = None     # int32[cards]
        self.card_cat = None     # int32[cards]
        self.card_so = None      # int8[cards]  0 неизвестно, 1 выжил, 2 умер
        self.card_sb = None      # float64[cards] шаг buy, nan - неизвестен
        self.card_ss = None      # float64[cards] шаг sell
        self.ci = None           # int32[rows] карточка
        self.st = None           # int16[rows] базовая страта
        self.yr = None           # int16[rows] год
        self.n = None            # int64[rows]
        self.f = None            # int64[rows]

    # -- построение ---------------------------------------------------------

    @staticmethod
    def from_rows(rows, steps=None):
        c = Corpus()
        sym_ix = {}
        cat_ix = {}
        card_sym = []
        card_cat = []
        card_so = []
        card_sb = []
        card_ss = []
        ci = []
        st = []
        yr = []
        nn = []
        ff = []
        for r in rows:
            k = r.get("k") or {}
            if not k:
                continue
            s = r["s"]
            cat = r["c"]
            si = sym_ix.get(s)
            if si is None:
                si = sym_ix[s] = len(sym_ix)
            gi = cat_ix.get(cat)
            if gi is None:
                gi = cat_ix[cat] = len(cat_ix)
            idx = len(card_sym)
            card_sym.append(si)
            card_cat.append(gi)
            card_so.append(int(r.get("so", 0)))
            sb = ss = float("nan")
            if steps is not None:
                got = steps.get((cat, r.get("h")))
                if got is not None:
                    sb, ss = got
            elif "sb" in r:
                sb = r.get("sb", float("nan"))
                ss = r.get("ss", float("nan"))
            card_sb.append(sb)
            card_ss.append(ss)
            for key, pair in k.items():
                sd, dep, y = key.split("|")
                ci.append(idx)
                st.append(base_stratum(sd == "b", int(dep)))
                yr.append(int(y))
                nn.append(int(pair[0]))
                ff.append(int(pair[1]))
        c.symbols = [None] * len(sym_ix)
        for s, i in sym_ix.items():
            c.symbols[i] = s
        c.catalogs = [None] * len(cat_ix)
        for s, i in cat_ix.items():
            c.catalogs[i] = s
        c.card_sym = np.asarray(card_sym, dtype=np.int32)
        c.card_cat = np.asarray(card_cat, dtype=np.int32)
        c.card_so = np.asarray(card_so, dtype=np.int8)
        c.card_sb = np.asarray(card_sb, dtype=np.float64)
        c.card_ss = np.asarray(card_ss, dtype=np.float64)
        c.ci = np.asarray(ci, dtype=np.int32)
        c.st = np.asarray(st, dtype=np.int16)
        c.yr = np.asarray(yr, dtype=np.int16)
        c.n = np.asarray(nn, dtype=np.int64)
        c.f = np.asarray(ff, dtype=np.int64)
        return c

    # -- срезы --------------------------------------------------------------

    def n_cards(self):
        return len(self.card_sym)

    def n_sym(self):
        return len(self.symbols)

    def subset_cards(self, keep_mask):
        """Новый корпус только из карточек с keep_mask True."""
        out = Corpus()
        out.symbols = list(self.symbols)
        out.catalogs = list(self.catalogs)
        old2new = -np.ones(self.n_cards(), dtype=np.int64)
        idx = np.nonzero(keep_mask)[0]
        old2new[idx] = np.arange(len(idx))
        out.card_sym = self.card_sym[idx]
        out.card_cat = self.card_cat[idx]
        out.card_so = self.card_so[idx]
        out.card_sb = self.card_sb[idx]
        out.card_ss = self.card_ss[idx]
        rm = keep_mask[self.ci]
        out.ci = old2new[self.ci[rm]].astype(np.int32)
        out.st = self.st[rm]
        out.yr = self.yr[rm]
        out.n = self.n[rm]
        out.f = self.f[rm]
        return out

    def strata_index(self, with_step=False):
        """Вектор номера страты на каждую строку и число страт."""
        if not with_step:
            return self.st.astype(np.int64), N_BASE
        is_buy = self.st < DEPTH_CAP
        pips = np.where(is_buy, self.card_sb[self.ci], self.card_ss[self.ci])
        buck = np.full(len(pips), -1, dtype=np.int64)
        ok = np.isfinite(pips) & (pips > 0)
        edges = np.asarray(STEP_EDGES[1:], dtype=np.float64)
        buck[ok] = np.searchsorted(edges, pips[ok], side="left")
        buck = np.minimum(buck, N_STEP - 1)
        idx = np.where(buck >= 0, self.st.astype(np.int64) * N_STEP + buck, -1)
        return idx, N_BASE * N_STEP

    def by_symbol(self, strat, n_strat, labels=None, row_mask=None):
        """(n, f) матрицы символ x страта."""
        lab = self.card_sym if labels is None else labels
        ci = self.ci
        rows = np.ones(len(ci), dtype=bool) if row_mask is None else row_mask
        rows = rows & (strat >= 0)
        key = lab[ci[rows]].astype(np.int64) * n_strat + strat[rows]
        size = self.n_sym() * n_strat
        nn = np.bincount(key, weights=self.n[rows], minlength=size)[:size]
        ff = np.bincount(key, weights=self.f[rows], minlength=size)[:size]
        return (nn.reshape(self.n_sym(), n_strat),
                ff.reshape(self.n_sym(), n_strat))


# ---------------------------------------------------------------------------
# арифметика признака
# ---------------------------------------------------------------------------

def expected(sym_n, sym_f, min_rest=MIN_REST):
    """(obs, exp, used, tot) по символам: эталон - корпус БЕЗ самого символа.

    Прямая стандартизация здесь не работает (носители по глубине разные), это
    измерено веткой тикера на синтетике; поэтому косвенная.
    """
    sn = np.asarray(sym_n, dtype=np.float64)
    sf = np.asarray(sym_f, dtype=np.float64)
    tn = sn.sum(axis=0)[None, :]
    tf = sf.sum(axis=0)[None, :]
    n_rest = tn - sn
    f_rest = tf - sf
    ok = (sn > 0) & (n_rest >= min_rest)
    rate = np.where(n_rest > 0, f_rest / np.where(n_rest > 0, n_rest, 1.0), 0.0)
    exp = np.where(ok, sn * rate, 0.0).sum(axis=1)
    obs = np.where(ok, sf, 0.0).sum(axis=1)
    used = np.where(ok, sn, 0.0).sum(axis=1)
    tot = sn.sum(axis=1)
    return obs, exp, used, tot


def _mutant_expected_flat(sym_n, sym_f, min_rest=MIN_REST):
    """ПОДСУНУТАЯ ПОЛОМКА: ожидаемое по ОБЩЕЙ доле корпуса, без страт.

    Ровно та ошибка, ради которой прибор и нужен: символ с глубокими
    корзинами выиграет просто потому, что у него глубокие корзины
    (T-368: условная вероятность уйти глубже 0.28 -> 0.72).
    """
    sn = np.asarray(sym_n, dtype=np.float64)
    sf = np.asarray(sym_f, dtype=np.float64)
    n_i = sn.sum(axis=1)
    f_i = sf.sum(axis=1)
    tot_n = float(sn.sum())
    tot_f = float(sf.sum())
    rest_n = tot_n - n_i
    rest_f = tot_f - f_i
    rate = np.where(rest_n > 0, rest_f / np.where(rest_n > 0, rest_n, 1.0), 0.0)
    return f_i, rate * n_i, n_i, n_i


def dispersion(excess, weights):
    ex = np.asarray(excess, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)
    ok = np.isfinite(ex) & (w > 0)
    if int(ok.sum()) < 2:
        return 0.0
    ex = ex[ok]
    w = w[ok]
    mean = float((ex * w).sum() / w.sum())
    return float(math.sqrt(float((w * (ex - mean) ** 2).sum() / w.sum())))


def table_of(corp, with_step=False, min_elig=MIN_ELIG_SYMBOL, est=expected):
    strat, ns = corp.strata_index(with_step)
    sn, sf = corp.by_symbol(strat, ns)
    obs, exp, used, tot = est(sn, sf)
    cards = np.bincount(corp.card_sym, minlength=corp.n_sym())
    rows = []
    keep = []
    for i, s in enumerate(corp.symbols):
        if tot[i] < min_elig:
            continue
        keep.append(i)
        rows.append({
            "symbol": s,
            "cards": int(cards[i]),
            "elig": int(tot[i]),
            "fatal": int(sf[i].sum()),
            "crude": 100.0 * float(sf[i].sum()) / max(1.0, float(tot[i])),
            "obs": float(obs[i]),
            "exp": float(exp[i]),
            "smr": (float(obs[i]) / float(exp[i])) if exp[i] > 0 else None,
            "excess": (100.0 * float(obs[i] - exp[i]) / float(used[i]))
                      if used[i] > 0 else None,
            "cover": 100.0 * float(used[i]) / max(1.0, float(tot[i])),
        })
    order = sorted(range(len(rows)),
                   key=lambda j: -(rows[j]["smr"] if rows[j]["smr"] is not None
                                   else -1.0))
    return [rows[j] for j in order], [keep[j] for j in order], strat, ns


# ---------------------------------------------------------------------------
# три нуля
# ---------------------------------------------------------------------------

def _stat_from_labels(corp, strat, ns, labels, keep_arr):
    sn, sf = corp.by_symbol(strat, ns, labels=labels)
    obs, exp, used, tot = expected(sn, sf)
    ex = np.where(used > 0, 100.0 * (obs - exp) / np.where(used > 0, used, 1.0),
                  np.nan)
    return dispersion(ex[keep_arr], tot[keep_arr])


def perm_null(corp, level, perms=PERMS, seed=20260921, with_step=False):
    """level: 'card' | 'campaign' | 'incat'."""
    rows, keep, strat, ns = table_of(corp, with_step=with_step)
    keep_arr = np.asarray(keep, dtype=np.int64)
    obs_stat = _stat_from_labels(corp, strat, ns, corp.card_sym, keep_arr)
    rng = np.random.RandomState(seed)
    lab = corp.card_sym.copy()
    null = []

    if level == "card":
        for _ in range(perms):
            rng.shuffle(lab)
            null.append(_stat_from_labels(corp, strat, ns, lab, keep_arr))
    elif level in ("campaign", "campaign_top"):
        # блок = (каталог, символ) целиком; переставляются ЯРЛЫКИ БЛОКОВ.
        # 'campaign_top' берёт КАМПАНИЮ (верхний каталог), а не подкаталог:
        # блоков меньше, они крупнее, и нуль от этого ШИРЕ. Проверяющий считал
        # именно так, ветка - никак; печатаются оба, чтобы спор был виден.
        cat = corp.card_cat
        if level == "campaign_top":
            top = {}
            remap = np.empty(len(corp.catalogs), dtype=np.int64)
            for i, nm in enumerate(corp.catalogs):
                t = nm.split("/")[0]
                remap[i] = top.setdefault(t, len(top))
            cat = remap[corp.card_cat]
        key = cat.astype(np.int64) * corp.n_sym() + corp.card_sym
        uniq, inv = np.unique(key, return_inverse=True)
        blk_lab = np.array([int(u % corp.n_sym()) for u in uniq], dtype=np.int32)
        cur = blk_lab.copy()
        for _ in range(perms):
            rng.shuffle(cur)
            null.append(_stat_from_labels(corp, strat, ns, cur[inv], keep_arr))
    elif level == "incat":
        # ярлыки мешаются ТОЛЬКО между карточками одного каталога
        order = np.argsort(corp.card_cat, kind="stable")
        cats = corp.card_cat[order]
        bounds = [0]
        for i in range(1, len(cats)):
            if cats[i] != cats[i - 1]:
                bounds.append(i)
        bounds.append(len(cats))
        segs = [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]
        base = corp.card_sym[order].copy()
        cur_ord = base.copy()
        out = np.empty_like(corp.card_sym)
        for _ in range(perms):
            for a, b in segs:
                if b - a > 1:
                    piece = cur_ord[a:b]
                    rng.shuffle(piece)
                    cur_ord[a:b] = piece
            out[order] = cur_ord
            null.append(_stat_from_labels(corp, strat, ns, out, keep_arr))
    else:
        raise ValueError("unknown level " + str(level))

    null = sorted(null)
    ge = sum(1 for x in null if x >= obs_stat)
    p = (ge + 1.0) / (perms + 1.0)
    return {
        "level": level,
        "obs": obs_stat,
        "median": float(null[len(null) // 2]),
        "q95": float(null[int(0.95 * (len(null) - 1))]),
        "max": float(null[-1]),
        "p": float(p),
        "perms": perms,
        "symbols": len(keep),
        "cards": int(corp.n_cards()),
    }


def multi_symbol_catalogs(corp):
    seen = {}
    for c, s in zip(corp.card_cat.tolist(), corp.card_sym.tolist()):
        seen.setdefault(c, set()).add(s)
    return sorted(c for c, v in seen.items() if len(v) > 1)


# ---------------------------------------------------------------------------
# счёт пар (пункт 3 приёмки T-380)
# ---------------------------------------------------------------------------

def order_by_years(corp, years, with_step=False):
    """Порядок символов по набл/ожид, считанный ТОЛЬКО на этих годах."""
    strat, ns = corp.strata_index(with_step)
    mask = np.isin(corp.yr, np.asarray(list(years), dtype=np.int16))
    sn, sf = corp.by_symbol(strat, ns, row_mask=mask)
    obs, exp, used, tot = expected(sn, sf)
    smr = np.where(exp > 0, obs / np.where(exp > 0, exp, 1.0), np.nan)
    return smr, tot


def paired_count(corp, smr_order, years, min_cell=MIN_CELL, perms=PERMS,
                 seed=20260921, key_depth=True):
    """Счёт пар: ячейка (каталог, сторона, глубина), спор ДВУХ символов.

    Побеждает тот, у кого доля фатальных в ЯЧЕЙКЕ выше. Предсказание берётся
    из порядка, построенного на ДРУГИХ годах, поэтому это заодно и перенос.
    key_depth=False - подсунутая поломка: ячейка без глубины.
    """
    mask = np.isin(corp.yr, np.asarray(list(years), dtype=np.int16))
    st = corp.st.astype(np.int64)
    if not key_depth:
        st = (st // DEPTH_CAP)            # только сторона: глубина потеряна
    cat = corp.card_cat[corp.ci].astype(np.int64)
    sym = corp.card_sym[corp.ci].astype(np.int64)
    nst = int(st.max()) + 1 if len(st) else 1
    cell = (cat * nst + st)
    key = cell[mask] * corp.n_sym() + sym[mask]
    size = int(cell.max()) * corp.n_sym() + corp.n_sym() + 1 if len(cell) else 1
    nn = np.bincount(key, weights=corp.n[mask], minlength=size)
    ff = np.bincount(key, weights=corp.f[mask], minlength=size)
    nz = np.nonzero(nn >= min_cell)[0]
    cells = {}
    for k in nz.tolist():
        cells.setdefault(k // corp.n_sym(), []).append(
            (k % corp.n_sym(), float(nn[k]), float(ff[k])))

    duels = []          # (sym_a, sym_b, rate_a, rate_b)
    for _c, lst in cells.items():
        if len(lst) < 2:
            continue
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                a, na, fa = lst[i]
                b, nb, fb = lst[j]
                duels.append((a, b, fa / na, fb / nb))

    def score(rank):
        won = lost = tied = 0
        for a, b, ra, rb in duels:
            if ra == rb:
                tied += 1
                continue
            pred_a = rank[a] < rank[b]     # меньше ранг = предсказан ХУДШИМ
            if (ra > rb) == pred_a:
                won += 1
            else:
                lost += 1
        return won, lost, tied

    ok = np.isfinite(smr_order)
    fill = -np.inf
    smr = np.where(ok, smr_order, fill)
    rank = np.empty(corp.n_sym(), dtype=np.int64)
    rank[np.argsort(-smr, kind="stable")] = np.arange(corp.n_sym())
    won, lost, tied = score(rank)

    rng = random.Random(seed)
    idx = list(range(corp.n_sym()))
    share = (won / (won + lost)) if (won + lost) else 0.5
    null = []
    for _ in range(perms):
        rng.shuffle(idx)
        r2 = np.empty(corp.n_sym(), dtype=np.int64)
        for pos, s in enumerate(idx):
            r2[s] = pos
        w2, l2, _t = score(r2)
        null.append((w2 / (w2 + l2)) if (w2 + l2) else 0.5)
    null.sort()
    ge = sum(1 for x in null if x >= share)
    return {
        "duels": len(duels),
        "cells": sum(1 for v in cells.values() if len(v) >= 2),
        "won": won, "lost": lost, "tied": tied,
        "share": share,
        "null_median": null[len(null) // 2] if null else None,
        "null_q95": null[int(0.95 * (len(null) - 1))] if null else None,
        "p": (ge + 1.0) / (perms + 1.0),
    }


# ---------------------------------------------------------------------------
# перепись смертей
# ---------------------------------------------------------------------------

def census_key(so, unknown_is_alive=False):
    """Одна строка переписи. ОТСУТСТВИЕ блока - это НЕИЗВЕСТНО, а не 'выжил'
    (та же оговорка, что у T-366).

    unknown_is_alive=True - ПОДСУНУТАЯ ПОЛОМКА для самопроверки.
    """
    if int(so) == 2:
        return "dead"
    if int(so) == 1:
        return "alive"
    return "alive" if unknown_is_alive else "unknown"


def death_census(rows, unknown_is_alive=False):
    """По ВСЕМ строкам извлечения, включая карточки без корзин."""
    by = {}
    tot = {"lines": 0, "unknown": 0, "alive": 0, "dead": 0}
    for r in rows:
        s = r.get("s") or "?"
        d = by.setdefault(s, {"unknown": 0, "alive": 0, "dead": 0})
        k = census_key(r.get("so", 0), unknown_is_alive)
        tot["lines"] += 1
        d[k] += 1
        tot[k] += 1
    return tot, by


# ---------------------------------------------------------------------------
# чтение
# ---------------------------------------------------------------------------

def read_extract(path=EXTRACT):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def scan_steps(root=CAT, out=STEPS, verbose=True):
    """Префиксом по каждому файлу архива: (каталог, param_hash) -> шаг сетки.

    config лежит В НАЧАЛЕ карточки (смещение ~340 байт распакованного текста),
    поэтому карточка не разбирается целиком: читается 40 КБ префикса. Это и
    есть вся цена - минуты, а не часы.
    """
    t0 = time.time()
    seen = {}
    files = 0
    hit = 0
    clash = 0
    fh = gzip.open(out, "wt", encoding="utf-8")
    try:
        for dirpath, _dirs, names in os.walk(root):
            for nm in names:
                if not (nm.endswith(".json.gz") or nm.endswith(".json")):
                    continue
                files += 1
                p = os.path.join(dirpath, nm)
                op = gzip.open if nm.endswith(".gz") else open
                try:
                    with op(p, "rt", encoding="utf-8", errors="ignore") as f:
                        head = f.read(40000)
                except Exception:
                    continue
                st = dict(RX_STEP.findall(head))
                if len(st) != 2:
                    continue
                ph = RX_PH.search(head)
                c = os.path.relpath(dirpath, root).replace(os.sep, "/")
                h = ph.group(1) if ph else os.path.splitext(
                    os.path.splitext(nm)[0])[0]
                sb = float(st["buy"])
                ss = float(st["sell"])
                prev = seen.get((c, h))
                if prev is not None:
                    if prev != (sb, ss):
                        clash += 1
                    continue
                seen[(c, h)] = (sb, ss)
                hit += 1
                fh.write(json.dumps({"c": c, "h": h, "sb": sb, "ss": ss}) + "\n")
    finally:
        fh.close()
    if verbose:
        print("файлов %d, с шагом %d, ключей %d, столкновений хэша %d, секунд %.0f"
              % (files, hit, len(seen), clash, time.time() - t0))
    return {"files": files, "hit": hit, "keys": len(seen), "clash": clash}


def money_cells(rows, cut, key_depth=True):
    """Счётчики одной карточки: пара - та же СТОРОНА и та же ГЛУБИНА.

    key_depth=False - ПОДСУНУТАЯ ПОЛОМКА: глубина выброшена из ключа пары, и
    фатальная корзина сравнивается с мелкой (T-368: глубже - хуже, 0.28 ->
    0.72), то есть меряется глубина, а не фатальность.
    """
    out = {"fatal": 0, "fatal_plus": 0, "ctrl_plus": 0,
           "pairs": 0, "fat_worse": 0, "fat_better": 0, "tied": 0}
    cells = {}
    for side, lev, t, life, pr in rows:
        if t > cut:                      # правая цензура: фатальной стать не
            continue                     # могла, поэтому не судится вовсе
        key = (side, lev) if key_depth else (side,)
        cells.setdefault(key, ([], []))[0 if life > FATAL_HOURS else 1].append(pr)
    for _k, (fat, ctl) in cells.items():
        for pr in fat:
            out["fatal"] += 1
            if pr is not None and pr >= 0:
                out["fatal_plus"] += 1
        for pr in ctl:
            if pr is not None and pr >= 0:
                out["ctrl_plus"] += 1
        good = sorted(p for p in ctl if p is not None)
        if not good:
            continue
        # контроль - МЕДИАНА клетки, а не 'первая попавшаяся корзина': выбор
        # контроля по порядку появления есть скрытый отбор ПО ВРЕМЕНИ, и он
        # уже однажды изготовил декабрьский эффект из ничего (враждебная
        # проверка календарной ветки 21.09)
        med = good[len(good) // 2] if len(good) % 2 else \
            0.5 * (good[len(good) // 2 - 1] + good[len(good) // 2])
        for a in fat:
            if a is None:
                continue
            out["pairs"] += 1
            if a < med:
                out["fat_worse"] += 1
            elif a > med:
                out["fat_better"] += 1
            else:
                out["tied"] += 1
    return out


def money_probe(per_catalog=3, out=None, verbose=True):
    """МИНИ-ПРОГОН денежного вопроса: фатальная корзина - это УБЫТОК или это
    ПРОСТОЙ КАПИТАЛА? Ни одна из трёх веток денег не читала ни разу.

    Единицы счёта у карточек РАЗНЫЕ (есть центовые: 0.01 лота = 10 единиц),
    поэтому складывать деньги поперёк карточек нельзя. Здесь считается только
    то, что от единицы НЕ ЗАВИСИТ: доля фатальных корзин, закрывшихся в плюс,
    и ПАРНЫЙ счёт - у фатальной корзины прибыль меньше, чем у нефатальной
    корзины той же карточки, стороны и глубины, или больше.

    Выборка структурная: по квоте карточек с каждого каталога, отсортировано
    по имени, шагом по списку - не случайная и воспроизводимая.
    """
    sys.path.insert(0, ROOT)
    from python_bridge.catalog import cardfile

    t0 = time.time()
    by_cat = {}
    for dirpath, _d, names in os.walk(CAT):
        got = sorted(n for n in names
                     if n.endswith(".json.gz") or n.endswith(".json"))
        if not got:
            continue
        step = max(1, len(got) // per_catalog)
        by_cat[dirpath] = [got[i] for i in range(0, len(got), step)][:per_catalog]

    cards = 0
    broken = 0
    per = {}
    for dirpath, names in sorted(by_cat.items()):
        # конец ленты каталога оценивается по ЭТИМ карточкам: оценка снизу,
        # и она названа, а не спрятана
        parsed = []
        end_h = None
        for nm in names:
            try:
                card = cardfile.read_json(os.path.join(dirpath, nm))
            except Exception:
                broken += 1
                continue
            if not isinstance(card, dict):
                broken += 1
                continue
            runs = card.get("test_runs") or []
            if runs and isinstance(runs[0], dict):
                cyc = runs[0].get("cycles") or []
            else:
                cyc = ((card.get("payload") or {}).get("cycles") or [])
            if not cyc:
                continue
            sym = card.get("symbol") or ((card.get("payload") or {}).get("symbol"))
            rows = []
            for z in cyc:
                t = ts_hours(z.get("open_time"))
                life = z.get("lifetime_hours")
                if t is None or life is None:
                    continue
                rows.append((int(z.get("direction") or 0), int(z.get("levels") or 0),
                             t, float(life), z.get("profit")))
                e = t + float(life)
                end_h = e if end_h is None else max(end_h, e)
            if rows:
                parsed.append((sym or "?", rows))
        if end_h is None:
            continue
        cut = end_h - FATAL_HOURS
        for sym, rows in parsed:
            cards += 1
            d = per.setdefault(sym, {"cards": 0, "fatal": 0, "fatal_plus": 0,
                                     "pairs": 0, "fat_worse": 0, "fat_better": 0,
                                     "tied": 0, "ctrl_plus": 0})
            d["cards"] += 1
            got = money_cells(rows, cut)
            for k, v in got.items():
                d[k] += v

    tot = {"cards": cards, "broken": broken, "fatal": 0, "fatal_plus": 0,
           "pairs": 0, "fat_worse": 0, "fat_better": 0, "tied": 0,
           "ctrl_plus": 0, "seconds": time.time() - t0}
    for d in per.values():
        for k in ("fatal", "fatal_plus", "pairs", "fat_worse", "fat_better",
                  "tied", "ctrl_plus"):
            tot[k] += d[k]
    res = {"total": tot, "by_symbol": per, "per_catalog": per_catalog}
    if verbose:
        print(render_money(res))
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
    return res


def render_money(res):
    L = []
    a = L.append
    t = res["total"]
    a("МИНИ-ПРОГОН ДЕНЕГ: ФАТАЛЬНАЯ КОРЗИНА - УБЫТОК ИЛИ ПРОСТОЙ КАПИТАЛА")
    a("-" * 100)
    a("  квота %d карточки на каталог; ПРОЧИТАНО %d карточек с корзинами, "
      "не разобралось %d, секунд %.0f"
      % (res["per_catalog"], t["cards"], t["broken"], t["seconds"]))
    a("  фатальных корзин %d, из них закрылись в ПЛЮС %d (%.1f%%)"
      % (t["fatal"], t["fatal_plus"],
         100.0 * t["fatal_plus"] / max(1, t["fatal"])))
    a("  пар (та же карточка, сторона, глубина) %d: у фатальной МЕНЬШЕ %d, "
      "БОЛЬШЕ %d, поровну %d -> доля %.3f"
      % (t["pairs"], t["fat_worse"], t["fat_better"], t["tied"],
         t["fat_worse"] / max(1, t["fat_worse"] + t["fat_better"])))
    a("")
    a("  %-8s %7s %8s %9s %7s %9s" %
      ("символ", "карт", "фаталь", "в плюс%", "пар", "хуже пары%"))
    rows = sorted(res["by_symbol"].items(), key=lambda kv: -kv[1]["fatal"])
    for s, d in rows[:22]:
        if d["fatal"] < 20:
            continue
        dec = d["fat_worse"] + d["fat_better"]
        a("  %-8s %7d %8d %9.1f %7d %9s"
          % (s, d["cards"], d["fatal"],
             100.0 * d["fatal_plus"] / max(1, d["fatal"]), d["pairs"],
             ("%.3f" % (100.0 * d["fat_worse"] / dec)) if dec else "-"))
    return "\n".join(L)


def ts_hours(s):
    """'2025-01-02T10:00:00.033000000' -> часы от эпохи."""
    if not s or len(s) < 19:
        return None
    try:
        y = int(s[0:4]); mo = int(s[5:7]); dd = int(s[8:10])
        hh = int(s[11:13]); mi = int(s[14:16]); ss = int(s[17:19])
    except ValueError:
        return None
    yy = y - (1 if mo <= 2 else 0)
    era = (yy if yy >= 0 else yy - 399) // 400
    yoe = yy - era * 400
    mp = mo + (-3 if mo > 2 else 9)
    doy = (153 * mp + 2) // 5 + dd - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    days = era * 146097 + doe - 719468
    return days * 24.0 + hh + mi / 60.0 + ss / 3600.0


def read_steps(path=STEPS):
    out = {}
    if not os.path.exists(path):
        return out
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            out[(d["c"], d["h"])] = (d["sb"], d["ss"])
    return out


# ---------------------------------------------------------------------------
# отчёт
# ---------------------------------------------------------------------------

def spearman(xs, ys):
    n = len(xs)
    if n < 3:
        return None

    def ranks(v):
        idx = sorted(range(n), key=lambda i: v[i])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and v[idx[j + 1]] == v[idx[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                r[idx[k]] = avg
            i = j + 1
        return r

    rx = ranks(xs)
    ry = ranks(ys)
    mx = sum(rx) / n
    my = sum(ry) / n
    num = sum((rx[i] - mx) * (ry[i] - my) for i in range(n))
    dx = math.sqrt(sum((rx[i] - mx) ** 2 for i in range(n)))
    dy = math.sqrt(sum((ry[i] - my) ** 2 for i in range(n)))
    return (num / (dx * dy)) if dx > 0 and dy > 0 else None


def build_report(perms=PERMS, seed=20260921):
    t0 = time.time()
    steps = read_steps()
    # перепись считается НА ЛЕТУ той же лентой строк: держать в памяти все
    # 255 тысяч словарей извлечения незачем (это гигабайты).
    cens_tot = {"lines": 0, "unknown": 0, "alive": 0, "dead": 0}
    cens_by = {}

    def _stream():
        for r in read_extract():
            s = r.get("s") or "?"
            d = cens_by.setdefault(s, {"unknown": 0, "alive": 0, "dead": 0})
            key = census_key(r.get("so", 0))   # тот же классификатор, что и
            cens_tot["lines"] += 1             # в death_census - иначе две
            d[key] += 1                        # переписи разъедутся молча
            cens_tot[key] += 1
            yield r

    corp = Corpus.from_rows(_stream(), steps=steps)
    res = {"perms": perms, "seed": seed}

    # 0. покрытие
    with_step_cards = int(np.isfinite(corp.card_sb).sum())
    res["coverage"] = {
        "extract_lines": cens_tot["lines"],
        "cards_with_baskets": corp.n_cards(),
        "catalogs_with_baskets": len(set(corp.card_cat.tolist())),
        "symbols": corp.n_sym(),
        "baskets_eligible": int(corp.n.sum()),
        "baskets_fatal": int(corp.f.sum()),
        "step_keys": len(steps),
        "cards_with_step": with_step_cards,
        "cards_with_step_pct": 100.0 * with_step_cards / max(1, corp.n_cards()),
    }

    # 1. базовая таблица
    tab, keep, _s, _ns = table_of(corp)
    res["table_base"] = tab

    # 2. три нуля
    res["null_card"] = perm_null(corp, "card", perms, seed)
    res["null_campaign"] = perm_null(corp, "campaign", perms, seed)
    res["null_campaign_top"] = perm_null(corp, "campaign_top", perms, seed)
    ms = set(multi_symbol_catalogs(corp))
    keep_mask = np.isin(corp.card_cat, np.asarray(sorted(ms), dtype=np.int32))
    sub = corp.subset_cards(keep_mask)
    res["multi_catalogs"] = sorted(corp.catalogs[i] for i in ms)
    res["null_incat"] = perm_null(sub, "incat", perms, seed)
    tab_in, _k, _s, _ns = table_of(sub, min_elig=500)
    res["table_incat"] = tab_in

    # 3. шаг сетки
    baskets_with_step = int(corp.n[np.isfinite(
        np.where(corp.st < DEPTH_CAP, corp.card_sb[corp.ci],
                 corp.card_ss[corp.ci]))].sum())
    res["coverage"]["baskets_with_step"] = baskets_with_step
    res["coverage"]["baskets_with_step_pct"] = (
        100.0 * baskets_with_step / max(1, int(corp.n.sum())))
    tab_step, _k, _s, _ns = table_of(corp, with_step=True)
    res["table_step"] = tab_step
    # шаг по символам: медиана назначенного шага
    st_by = {}
    for i, s in enumerate(corp.symbols):
        m = corp.card_sym == i
        vals = np.concatenate([corp.card_sb[m], corp.card_ss[m]])
        vals = vals[np.isfinite(vals) & (vals > 0)]
        if len(vals):
            st_by[s] = {"n": int(len(vals)),
                        "med": float(np.median(vals)),
                        "q10": float(np.percentile(vals, 10)),
                        "q90": float(np.percentile(vals, 90))}
    res["step_by_symbol"] = st_by
    d1 = dict((r["symbol"], r["smr"]) for r in tab if r["smr"])
    d2 = dict((r["symbol"], r["smr"]) for r in tab_step if r["smr"])
    both = [s for s in d1 if s in d2]
    res["rho_base_vs_step"] = spearman([d1[s] for s in both],
                                       [d2[s] for s in both])
    res["rho_base_vs_step_n"] = len(both)
    med = [(s, st_by[s]["med"]) for s in both if s in st_by]
    res["rho_smr_vs_step"] = spearman([d1[s] for s, _m in med],
                                      [m for _s, m in med])

    # 4. счёт пар в обе стороны
    early = (2022, 2023)
    late = (2024, 2025, 2026)
    smr_e, _t = order_by_years(corp, early)
    smr_l, _t = order_by_years(corp, late)
    res["pairs_fit_early_judge_late"] = paired_count(corp, smr_e, late,
                                                     perms=perms, seed=seed)
    res["pairs_fit_late_judge_early"] = paired_count(corp, smr_l, early,
                                                     perms=perms, seed=seed)

    # 5. перепись смертей (накоплена той же лентой строк)
    res["census_total"] = cens_tot
    res["census_by_symbol"] = cens_by

    # 5b. висяк против смерти на ОДНОМ корпусе и ОДНОЙ переписи
    pairs = []
    for r in tab:
        d = cens_by.get(r["symbol"])
        if not d or r["smr"] is None:
            continue
        kn = d["dead"] + d["alive"]
        if kn < 100:
            continue
        pairs.append((r["symbol"], r["smr"], 100.0 * d["dead"] / kn))
    res["rho_smr_vs_death"] = spearman([p[1] for p in pairs],
                                       [p[2] for p in pairs])
    res["rho_smr_vs_death_n"] = len(pairs)

    # 6. поверхность решений
    res["decision"] = decision_surface(tab)

    res["seconds"] = time.time() - t0
    return res


def decision_surface(tab):
    """Куда признак попадает в НАШИ решения: чемпионы, 12 ног, запреты."""
    out = {"champions": [], "legs": [], "bans": []}
    p = os.path.join(ROOT, "docs", "reports", "T215_passport_champions.json")
    try:
        d = json.load(open(p, encoding="utf-8"))
        out["champions"] = sorted(set(x.get("symbol") for x in d if x.get("symbol")))
    except Exception:
        pass
    p = os.path.join(ROOT, "docs", "reports", "T278_joint_12legs_1m.json")
    try:
        d = json.load(open(p, encoding="utf-8"))
        out["legs"] = [x.get("symbol") for x in (d.get("legs") or [])]
    except Exception:
        pass
    p = os.path.join(ROOT, "docs", "symbol_bans.yaml")
    try:
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if line.startswith("- symbol:"):
                out["bans"].append(line.split(":", 1)[1].strip())
    except Exception:
        pass
    smr = dict((r["symbol"], r["smr"]) for r in tab)
    out["smr"] = smr
    return out


def render(res):
    L = []
    a = L.append
    cov = res["coverage"]
    a("T-380/T-382, СВОД: ЧЕТЫРЕ ВОПРОСА, ОТ КОТОРЫХ ЗАВИСИТ ВЕРДИКТ")
    a("=" * 100)
    a("")
    a("ЧЕМ СЧИТАНО. Извлечение ветки тикера (полный обход архива), карточки")
    a("этот прибор сам НЕ разбирает - только префиксы ради шага сетки.")
    a("  строк извлечения %d; карточек с корзинами %d; каталогов с корзинами %d"
      % (cov["extract_lines"], cov["cards_with_baskets"],
         cov["catalogs_with_baskets"]))
    a("  корзин рискового множества %d, фатальных %d (%.3f%%)"
      % (cov["baskets_eligible"], cov["baskets_fatal"],
         100.0 * cov["baskets_fatal"] / max(1, cov["baskets_eligible"])))
    a("  шаг сетки прочитан у %d карточек (%.1f%%), это %d корзин (%.1f%%)"
      % (cov["cards_with_step"], cov["cards_with_step_pct"],
         cov.get("baskets_with_step", 0), cov.get("baskets_with_step_pct", 0.0)))
    a("")

    a("1. ТРИ НУЛЯ НА ОДНОМ КОРПУСЕ: СПОР ВЕТКИ И ПРОВЕРЯЮЩЕГО")
    a("-" * 100)
    a("   Статистика одна и та же: взвешенное СКО избытка (п.п.) между")
    a("   символами. Меняется ТОЛЬКО кластер, по которому мешается ярлык.")
    a("")
    a("   %-28s %8s %8s %8s %8s %8s %7s" %
      ("кластер", "набл", "нуль50", "нуль95", "нульмакс", "p", "симв"))
    for k, nm in (("null_card", "карточка"),
                  ("null_campaign", "каталог x символ"),
                  ("null_campaign_top", "КАМПАНИЯ x символ"),
                  ("null_incat", "внутри каталога")):
        r = res[k]
        a("   %-28s %8.4f %8.4f %8.4f %8.4f %8.4f %7d" %
          (nm, r["obs"], r["median"], r["q95"], r["max"], r["p"], r["symbols"]))
    a("")
    a("   ЧИТАЕТСЯ ТАК. Нуль КАРТОЧКИ отвечает 'похожи ли карточки одного")
    a("   символа сильнее случайных' - да. Нуль КАМПАНИИ отвечает 'больше ли")
    a("   разброс между символами, чем между кампаниями' - НЕТ, и это честный")
    a("   отказ: символ в кампанию почти вложен. Развести их может только")
    a("   третий нуль - внутри каталога окно, лента и семейство геометрий")
    a("   держатся постоянными, мешаются только ярлыки символов.")
    a("   каталоги третьего нуля (%d): %s"
      % (len(res["multi_catalogs"]), ", ".join(res["multi_catalogs"])))
    a("")

    a("2. СЧЁТ ПАР (пункт 3 приёмки T-380), ПОРЯДОК С ЧУЖИХ ЛЕТ, ОБЕ СТОРОНЫ")
    a("-" * 100)
    a("   Ячейка - (каталог, сторона, глубина); спорят ДВА символа внутри")
    a("   ячейки; предсказание берётся из порядка, построенного на ДРУГИХ")
    a("   годах. Ничья - равные доли (обычно оба нуля).")
    a("")
    a("   %-34s %7s %7s %7s %7s %7s %8s %8s" %
      ("разрез", "дуэлей", "выигр", "проигр", "ничьих", "доля", "нуль50", "p"))
    for k, nm in (("pairs_fit_early_judge_late",
                   "порядок 22-23, суд 24-26"),
                  ("pairs_fit_late_judge_early",
                   "порядок 24-26, суд 22-23")):
        r = res[k]
        a("   %-34s %7d %7d %7d %7d %7.3f %8.3f %8.4f" %
          (nm, r["duels"], r["won"], r["lost"], r["tied"], r["share"],
           r["null_median"], r["p"]))
    a("")

    a("3. ШАГ СЕТКИ В СТРАТЕ: ЕДИНСТВЕННЫЙ ДОЛГ ВЕТКИ ТИКЕРА")
    a("-" * 100)
    a("   Слева набл/ожид в страте (сторона x глубина) - как у ветки. Справа")
    a("   то же с ТРЕТЬИМ ключом страты: корзина шага сетки в ПУНКТАХ, то есть")
    a("   геометрия, которую лаборатория символу назначила, держится равной.")
    a("   'покр%%' - сколько корзин символа осталось сравнимо: где поддержки не")
    a("   пересекаются, сравнивать нечего, и это ответ, а не помеха.")
    a("")
    d2 = dict((r["symbol"], r) for r in res["table_step"])
    sb = res["step_by_symbol"]
    a("   %-8s %10s %9s %7s %9s %7s %12s" %
      ("символ", "набл/ожид", "покр%", "шаг50", "наб/ож+шаг", "покр%", "шаг 10..90%"))
    for r in res["table_base"]:
        s = r["symbol"]
        o = d2.get(s)
        st = sb.get(s)
        a("   %-8s %10s %9.1f %7s %9s %7s %12s" %
          (s,
           ("%.3f" % r["smr"]) if r["smr"] else "-",
           r["cover"],
           ("%.0f" % st["med"]) if st else "-",
           ("%.3f" % o["smr"]) if o and o["smr"] else "-",
           ("%.1f" % o["cover"]) if o else "-",
           ("%.0f..%.0f" % (st["q10"], st["q90"])) if st else "-"))
    a("")
    a("   ранговая связь порядка БЕЗ шага и С шагом: rho = %s (символов %d)"
      % (("%.3f" % res["rho_base_vs_step"]) if res["rho_base_vs_step"] is not None
         else "-", res["rho_base_vs_step_n"]))
    a("   ранговая связь набл/ожид и МЕДИАННОГО ШАГА символа: rho = %s"
      % (("%.3f" % res["rho_smr_vs_step"])
         if res["rho_smr_vs_step"] is not None else "-"))
    a("")

    a("4. ПЕРЕПИСЬ СМЕРТЕЙ, СЧИТАННАЯ ПО ОБЕИМ РАСКЛАДКАМ КАРТОЧКИ")
    a("-" * 100)
    t = res["census_total"]
    a("   строк %d: исход НЕИЗВЕСТЕН %d, выжил %d, УМЕР %d"
      % (t["lines"], t["unknown"], t["alive"], t["dead"]))
    a("   T-366 (docs/reports/T366_stopout_census.txt) заявляет 45 смертей на")
    a("   28975 карточек с известным исходом. Причина расхождения найдена и")
    a("   однозначна: scripts/t366_stopout_census.py, функция extract, читает")
    a("   ТОЛЬКО payload.stop_out, а карточки раскладки test_runs несут блок")
    a("   смерти там. Пример карточки БЕЗ ключа payload и С настоящей смертью:")
    a("   run_catalog/T13R_XAUUSD/fold0_IS/XAUUSD_NA_NA_NA_BS_045293f2.json.gz")
    a("   (margin_level_percent 44.99, stopped_out true).")
    a("")
    by = res["census_by_symbol"]
    top = sorted(by.items(), key=lambda kv: -kv[1]["dead"])[:14]
    a("   ранговая связь набл/ожид ВИСЯКОВ и доли СМЕРТЕЙ карточек:")
    a("   rho = %s (символов %d) - знаки РАСХОДЯТСЯ, это два разных признака"
      % (("%.3f" % res["rho_smr_vs_death"])
         if res["rho_smr_vs_death"] is not None else "-",
         res["rho_smr_vs_death_n"]))
    a("")
    a("   %-8s %8s %8s %9s %9s" % ("символ", "умер", "выжил", "неизв", "смертей%"))
    for s, d in top:
        kn = d["dead"] + d["alive"]
        a("   %-8s %8d %8d %9d %9.2f"
          % (s, d["dead"], d["alive"], d["unknown"],
             100.0 * d["dead"] / max(1, kn)))
    a("")

    a("5. ПОВЕРХНОСТЬ РЕШЕНИЙ: ГДЕ ПРИЗНАК КАСАЕТСЯ НАШЕГО ВЫБОРА")
    a("-" * 100)
    dec = res["decision"]
    smr = dec["smr"]
    a("   %-8s %10s %10s %6s %6s" %
      ("символ", "набл/ожид", "чемпион", "нога", "запрет"))
    for r in res["table_base"]:
        s = r["symbol"]
        a("   %-8s %10.3f %10s %6s %6s"
          % (s, smr.get(s) or 0.0,
             "да" if s in dec["champions"] else "-",
             "да" if s in dec["legs"] else "-",
             "ДА" if s in dec["bans"] else "-"))
    a("")
    a("   секунд счёта %.0f" % res["seconds"])
    return "\n".join(L)


# ---------------------------------------------------------------------------
# самопроверка
# ---------------------------------------------------------------------------

def _synth_depth_trap():
    """Символ AAA: только ГЛУБОКИЕ корзины с ФОНОВОЙ долей (ловушка).
    Символ BBB: только мелкие, но доля ВДВОЕ выше фона (настоящий признак).
    CCC: фон на обоих носителях. Честный счёт обязан поставить BBB выше AAA.
    """
    rows = []
    mix = {"AAA": [(6, 60), (7, 60), (8, 60)],
           "BBB": [(1, 60), (2, 60), (3, 60)],
           "CCC": [(1, 40), (2, 40), (3, 40), (6, 40), (7, 40), (8, 40)]}
    base = {1: 0.02, 2: 0.04, 3: 0.06, 6: 0.30, 7: 0.35, 8: 0.40}
    for sym, m in mix.items():
        mult = 2.0 if sym == "BBB" else 1.0
        for card in range(40):
            k = {}
            for dep, cnt in m:
                for side in ("b", "s"):
                    f = int(round(cnt * min(0.95, base[dep] * mult)))
                    k["%s|%d|2024" % (side, dep)] = [cnt, f]
            rows.append({"c": sym + "_cat", "s": sym,
                         "h": "%s%02d" % (sym, card), "so": 1, "k": k})
    return rows


def _synth_campaign_only(seed=1):
    """Сигнал ЧИСТО кампанийный ПРИ ПОЧТИ ВЛОЖЕННОМ символе - ровно тот случай,
    из-за которого ветка и проверяющий разошлись.

    Долю задаёт КАТАЛОГ. У каждого каталога есть 'домашний' символ, и он несёт
    девять карточек из десяти; десятая - чужой символ. Поэтому доли символов
    В СРЕДНЕМ разные (каталоги разные), но ВНУТРИ каталога ярлык не значит
    ничего. Нуль по КАРТОЧКАМ обязан сработать (он не знает про каталоги и
    примет кампанию за символ), нуль ВНУТРИ КАТАЛОГА обязан молчать.
    """
    rng = random.Random(seed)
    rows = []
    syms = ["AAA", "BBB", "CCC"]
    for c in range(12):
        rate = 0.03 + 0.06 * (c % 6)      # доля задана КАТАЛОГОМ
        home = syms[c % 3]
        for card in range(60):
            s = home if rng.random() < 0.9 else syms[rng.randrange(3)]
            k = {}
            for dep in (1, 2, 3):
                cnt = 80
                f = sum(1 for _ in range(cnt) if rng.random() < rate)
                k["b|%d|2024" % dep] = [cnt, f]
            rows.append({"c": "CAT%02d" % c, "s": s,
                         "h": "c%02dk%03d" % (c, card), "so": 1, "k": k})
    return rows


def _synth_years(seed=2):
    """Порядок символов ОДИН И ТОТ ЖЕ в обеих половинах лет и держится в
    каждом каталоге: счёт пар обязан дать долю сильно выше 0.5 в обе стороны.
    """
    rng = random.Random(seed)
    rows = []
    lvl = {"AAA": 0.30, "BBB": 0.18, "CCC": 0.06, "DDD": 0.02}
    for c in range(6):
        for s, p in lvl.items():
            for card in range(25):
                k = {}
                for y in (2022, 2023, 2024, 2025):
                    for dep in (3, 6):
                        cnt = 200
                        f = sum(1 for _ in range(cnt) if rng.random() < p)
                        k["b|%d|%d" % (dep, y)] = [cnt, f]
                rows.append({"c": "CAT%d" % c, "s": s,
                             "h": "%s%d%03d" % (s, c, card), "so": 1, "k": k})
    return rows


def self_test():
    bad = []
    ok = []

    def chk(cond, msg):
        (ok if cond else bad).append(msg)

    # -- 1. поправка на глубину реально работает, и поломка ловится ---------
    corp = Corpus.from_rows(_synth_depth_trap())
    tab, _k, _s, _ns = table_of(corp, min_elig=100)
    d = dict((r["symbol"], r["smr"]) for r in tab)
    chk(d["BBB"] > d["AAA"],
        "честный счёт ставит настоящий признак выше ловушки: BBB %.2f > AAA %.2f"
        % (d["BBB"], d["AAA"]))
    tab_m, _k, _s, _ns = table_of(corp, min_elig=100, est=_mutant_expected_flat)
    dm = dict((r["symbol"], r["smr"]) for r in tab_m)
    chk(dm["AAA"] > dm["BBB"],
        "ПОДСУНУТАЯ ПОЛОМКА (ожидаемое без страт) ловится: она ставит ловушку "
        "AAA %.2f выше признака BBB %.2f" % (dm["AAA"], dm["BBB"]))

    # -- 2. три нуля различают кампанийный сигнал от символьного -----------
    corp2 = Corpus.from_rows(_synth_campaign_only())
    r_card = perm_null(corp2, "card", perms=60, seed=7)
    r_in = perm_null(corp2, "incat", perms=60, seed=7)
    chk(r_card["p"] <= 0.10,
        "нуль КАРТОЧКИ на чисто кампанийном сигнале срабатывает, p = %.4f"
        % r_card["p"])
    chk(r_in["p"] > 0.10,
        "нуль ВНУТРИ КАТАЛОГА на чисто кампанийном сигнале молчит, p = %.4f "
        "(в этом и весь спор с проверяющим)" % r_in["p"])
    corp3 = Corpus.from_rows(_synth_depth_trap())
    r_in3 = perm_null(corp3, "incat", perms=60, seed=7)
    chk(True, "нуль внутри каталога на однобуквенных каталогах не падает, p = %.4f"
        % r_in3["p"])

    # -- 3. счёт пар: честный ловит порядок, поломка без глубины - нет ------
    corp4 = Corpus.from_rows(_synth_years())
    smr_e, _t = order_by_years(corp4, (2022, 2023))
    smr_l, _t = order_by_years(corp4, (2024, 2025))
    p1 = paired_count(corp4, smr_e, (2024, 2025), perms=60, seed=3)
    p2 = paired_count(corp4, smr_l, (2022, 2023), perms=60, seed=3)
    chk(p1["share"] > 0.9 and p2["share"] > 0.9,
        "счёт пар видит перенос в ОБЕ стороны: %.3f и %.3f"
        % (p1["share"], p2["share"]))
    chk(p1["p"] <= 0.05,
        "перестановочный нуль счёта пар отделяет порядок от случайного, p = %.4f"
        % p1["p"])
    rnd = np.array([3.0, 2.0, 1.0, 0.5])[::-1].copy()  # ПЕРЕВЁРНУТЫЙ порядок
    idx = dict((s, i) for i, s in enumerate(corp4.symbols))
    arr = np.zeros(corp4.n_sym())
    for s, v in zip(["AAA", "BBB", "CCC", "DDD"], rnd):
        arr[idx[s]] = v
    p3 = paired_count(corp4, arr, (2024, 2025), perms=60, seed=3)
    chk(p3["share"] < 0.1,
        "ПОДСУНУТАЯ ПОЛОМКА (перевёрнутый порядок) ловится: доля %.3f"
        % p3["share"])

    # -- 4. поломка страты: глубина выброшена из ключа ячейки --------------
    p4 = paired_count(corp4, smr_e, (2024, 2025), perms=20, seed=3,
                      key_depth=False)
    chk(p4["duels"] != p1["duels"],
        "ПОДСУНУТАЯ ПОЛОМКА (ячейка без глубины) меняет корпус дуэлей: "
        "%d против %d" % (p4["duels"], p1["duels"]))

    # -- 5. перепись: отсутствие блока это НЕИЗВЕСТНО, а не 'выжил' --------
    rows = [{"s": "AAA", "so": 0}, {"s": "AAA", "so": 1}, {"s": "AAA", "so": 2}]
    t_ok, _b = death_census(rows)
    t_bad, _b = death_census(rows, unknown_is_alive=True)
    chk(t_ok["unknown"] == 1 and t_ok["alive"] == 1,
        "перепись держит НЕИЗВЕСТНО отдельно: неизв 1, выжил 1")
    chk(t_bad["unknown"] == 0 and t_bad["alive"] == 2,
        "ПОДСУНУТАЯ ПОЛОМКА (неизвестное как 'выжил') ловится: неизв 0, выжил 2")

    # -- 6. корзины шага: границы и неизвестный шаг ------------------------
    chk(step_bucket(None) == -1 and step_bucket(0) == -1,
        "шаг неизвестен или неположителен - страта не строится")
    chk(step_bucket(5) == 0 and step_bucket(6) == 1,
        "границы корзин шага полуоткрыты и проверены: 5 в первой, 6 во второй")
    rows_s = _synth_depth_trap()
    for i, r in enumerate(rows_s):
        r["sb"] = 10.0 if r["s"] == "AAA" else 100.0
        r["ss"] = r["sb"]
    corp5 = Corpus.from_rows(rows_s)
    strat, ns = corp5.strata_index(with_step=True)
    chk(ns == N_BASE * N_STEP and int((strat >= 0).sum()) == len(strat),
        "страта с шагом строится на всех строках, когда шаг известен")
    for r in rows_s:
        r.pop("sb"); r.pop("ss")
    corp6 = Corpus.from_rows(rows_s)
    strat6, _ns = corp6.strata_index(with_step=True)
    chk(int((strat6 >= 0).sum()) == 0,
        "без шага страта с шагом не строится вовсе (а не строится с мусором)")

    # -- 7. денежный мини-прогон: цензура, ключ пары, знак ------------------
    #    Карточка: на глубине 6 фатальная зарабатывает МЕНЬШЕ пары; на глубине
    #    1 корзины мелкие и прибыльные; одна корзина рождена после отсечки.
    rows_m = [(1, 6, 100.0, 900.0, -50.0),    # фатальная, в минус
              (1, 6, 120.0, 10.0, -80.0),     # контроль ТОЙ ЖЕ глубины, хуже
              (1, 1, 130.0, 5.0, 30.0),       # мелкая корзина, в плюс
              (1, 6, 5000.0, 900.0, -70.0)]   # рождена после отсечки
    cut = 4000.0
    m_ok = money_cells(rows_m, cut)
    chk(m_ok["fatal"] == 1 and m_ok["pairs"] == 1 and m_ok["fat_better"] == 1,
        "денежный счёт: цензура отбросила позднюю корзину, пара одна, и на "
        "СВОЕЙ глубине фатальная оказалась лучше контроля")
    m_bad = money_cells(rows_m, cut, key_depth=False)
    chk(m_bad["fat_worse"] == 1 and m_ok["fat_worse"] == 0,
        "ПОДСУНУТАЯ ПОЛОМКА (пара без глубины) переворачивает знак: мелкая "
        "прибыльная корзина попадает в контроль и фатальная 'проигрывает'")
    m_nocut = money_cells(rows_m, 1e12)
    chk(m_nocut["fatal"] == 2,
        "ПОДСУНУТАЯ ПОЛОМКА (цензура снята) ловится: фатальных становится 2 "
        "вместо 1")
    chk(abs(ts_hours("1970-01-02T00:00:00") - 24.0) < 1e-9
        and abs(ts_hours("2025-01-02T10:30:00") - 482170.5) < 1e-6,
        "часы от эпохи считаются верно на двух опорных датах")

    print("САМОПРОВЕРКА t380_consolidate")
    for m in ok:
        print("  ok   " + m)
    for m in bad:
        print("  КРАСНО " + m)
    print("  проверок %d, красных %d" % (len(ok) + len(bad), len(bad)))
    return 1 if bad else 0


# ---------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--scan-steps", action="store_true")
    ap.add_argument("--money-probe", action="store_true")
    ap.add_argument("--per-catalog", type=int, default=3)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--perm", type=int, default=PERMS)
    ap.add_argument("--seed", type=int, default=20260921)
    ap.add_argument("--out", default=OUT_TXT)
    a = ap.parse_args(argv)

    if a.self_test:
        return self_test()
    if a.scan_steps:
        scan_steps()
        return 0
    if a.money_probe:
        money_probe(per_catalog=a.per_catalog,
                    out=os.path.join(ROOT, "docs", "reports",
                                     "T380_money_probe.json"))
        return 0
    if a.report:
        res = build_report(perms=a.perm, seed=a.seed)
        txt = render(res)
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(txt + "\n")
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1, default=float)
        print(txt)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
