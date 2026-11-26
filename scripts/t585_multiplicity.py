# -*- coding: utf-8 -*-
"""T-585: how many positive findings of the project survive a correction for multiplicity
and for the effective number of independent observations (recount, no engine runs).

THE QUESTION (T-583, 11.10, the map of the selection and power cluster). The project
corrects for multiple comparisons only in the outlier precursors (T-207) and the regime
markers (T-576). The lever tournament, the selectors and the gates do not: the best lever
("one knee shorter") has p = 0.011 one-sided, no correction, units that are leg-era
cells although legs share the events of the market, and a subset ("outside the
selection") fixed AFTER the selection window had shown a draw. This script puts every
counted positive finding of the corpus through three steps and prints the verdict:

  1. the exact one-sided p of the reported counts (sign test with ties dropped, a binomial
     against a stated baseline, or a Fisher-z correlation);
  2. the DESIGN EFFECT: the counts are scaled to the effective number of independent
     units. The factor f = PR / L comes from the participation ratio PR of the correlation
     matrix of the MONTHLY equity changes of the legs (L legs; hourly curves of the
     T-485/T-531 documents, closed cycles by close month plus the floating result at
     the last LIVE hour of the month: Monday-Thursday, Friday up to 20:00 UTC; the
     closed hours of the older documents hold a floating ZERO, not None, and read as
     month ends they made the legs look alike - found 11.10 by an independent reader,
     docs/reports/T585_reader_recount.txt); an hour whose floating result is exactly 0.0 while a basket
     is open (the margin column, the third value of an hour, is above zero) is a PLACEHOLDER of the older documents
     (closed hours and empty hourly bins) and is skipped too. PR = (sum of eigenvalues)^2 / sum of squared
     eigenvalues: L for uncorrelated legs, 1 for identical ones. Cells of a tournament
     use the seven tournament legs, everything else the nine legs of T-531; an exact permutation null (the persistence of a
     weak side) is NOT scaled: for exchangeable labels it holds whatever the dependence between the units (round 4 of the reader);
  3. the FAMILY correction: p x (the number of tests of the same search) x (the number of
     forks in the choice of the subset). Bonferroni, the first step of Holm: the table
     lists WINNERS picked out of searches, so a false-discovery rate over the table
     itself would be meaningless; the family of each search is the honest unit.

A finding is called CERTIFIED (ЗАВЕРЕНО) only if the central row (f from the data) is below 0.05 after the
family correction AND it stays below 0.05 in every point of its sensitivity grid; "certified in part of the
grid" (holds only at the central choice), "certified only without the dependence correction" and "not certified" (not refuted: the power is too
small) are the other verdicts; a count against a null that is not a coin, or explained by a mechanism, is not judged. A finding whose source already carries a correction is marked as such
and not recomputed.

THE CONTROL (accept 4). The correction machinery is run on a world with no lever at all:
random families of m arms, every cell a symmetric coin with ties; the share of families
with at least one arm below 0.05 is printed raw and after the correction. The raw share
is large, the corrected one must stay near 5%; a corrected share above 10% rejects the
instrument.

THE POWER. The smallest number of wins that certifies an arm of n cells after the family
correction, and the true win rate at which the arm is certified with 80% probability. This
is the minimum detectable effect of the project's lever tournaments.

THE WINDOWS. The autocorrelation of the yearly ratio of overlapping windows (T-531) gives
the effective number of independent windows of a leg; the project's words are "about four".

Sources of the counts: docs/findings_archive/2026-08.md, 2026-09.md, 2026-10.md and
docs/reports/T514_lever_tournament.txt, T516_ladder_depth.txt (see FINDINGS below).

Usage: python -X utf8 scripts/t585_multiplicity.py [--write] | --self-test
"""
from __future__ import annotations

import argparse
import functools
import glob
import gzip
import io
import json
import math
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT = os.path.join(ROOT, "docs", "reports", "T585_multiplicity.txt")
T531 = os.path.join(ROOT, "docs", "reports", "T531_rolling_floor.txt")
HIST = os.path.join(ROOT, "logs", "t485_hist")

LEGS9 = ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "GBPNZD", "NZDCHF", "NZDUSD", "USDCAD", "USDJPY")
TOURNEY7 = ("EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "NZDUSD", "USDCAD", "USDJPY")
ALPHA = 0.05
HISTORY_YEARS = 15.9                    # the span of the long-history windows of T-531
WINDOW_YEARS = 4.1                      # one window
CONTROL_REPS = 4000                     # families per control row
CONTROL_CELLS = 20                      # cells of an arm in the control
CONTROL_P_TIE = 0.3                     # share of tied cells in the control
CONTROL_ARMS = ((7, 585), (20, 586))    # (arms in the family, seed)
POWER_CASES = ((20, 7), (13, 14), (21, 7), (20, 20))    # (cells without ties, arms)
TOURNEY_CELLS = 20                      # cells of the seven-leg tournament (leg x era, one without a binding ceiling)
TOURNEY_ARMS = 7                        # arms of the tournament (cap, cap2, cap3, gF, gH, pause, tpause)
TOURNEY_ERAS = 3                        # eras of the tournament (early, mid, ours)
LIVE_FRIDAY_LAST_HOUR = 20              # the last hour (UTC) of Friday read as a live month end
PR_BOOT = 400                           # month resamples for the interval of the participation ratio
# months of the two clean-start windows that all nine legs share (partial first and last months dropped)
EARLY_MONTHS = ("2010-06", "2014-11")
MID_MONTHS = ("2015-02", "2022-04")
# candidate documents per leg and window (the common windows first)
EARLY_DOCS = ("common/%s_2010-05-20_2014-12-01", "%s_2010-05-20_2015-02-01")
MID_DOCS = ("common/%s_2015-01-20_2022-05-01", "%s_2015-01-20_2022-05-01")

# The positive findings of the corpus with a countable result. Every number is read from the
# source named in `source` (re-read on 11.10); `m` is the CENTRAL number of tests of the same search and
# `m_range` the low/central/high values the choice of "where to stop counting" allows (the sensitivity grid),
# `fork` the central number of forks in the choice of the subset and `fork_range` its grid, `unit` what a count is
# made of, `legs` which leg set gives the design effect (`f_fixed` replaces it where the units share one factor),
# `null` says whether the null of the count is a fair coin ("coin") or not, and `p_reported` is the p the source
# prints, when it does. The lever counts are the ones AFTER the correction T-522.1 (02.10: the closed-hour carry of
# the floating result), which superseded T-514.2 and T-516.1; the first version of this table (11.10 evening) used
# the superseded counts (11-3, 9-1, 13-3, 12-7, 11-1, 10-2) - found by the independent reader, T585_reader_recount.txt.
FINDINGS = [
    dict(key="cap1_all", label="Лестница на колено короче, все ячейки", unit="ячейки", test="sign", w=9, l=3,
         m=7, m_range=(5, 7, 11), fork=1, fork_range=(1,), legs="t7", null="coin", p_reported=0.073,
         source="findings_archive/2026-10.md T-522.1 (поправка к T-514.2: 9-3-8 из 20 ячеек, было 11-3-6); reports/T522_terminal_carry.txt"),
    dict(key="cap1_oos", label="то же, вне выборки чемпионов (early, mid)", unit="ячейки", test="sign", w=7, l=1,
         m=7, m_range=(5, 7, 11), fork=2, fork_range=(1, 2, 4), legs="t7", null="coin", p_reported=0.035,
         source="findings_archive/2026-10.md T-522.1 (7-1-5 из 13, было 9-1-3; подмножество названо после того, как на нашей ленте вышло 2-2-3; ветвей четыре: все ячейки и три подмножества без одной эры; центральное число 2 откалибровано независимым читателем: лучшая из четырёх при множителе 7 даёт 9.8% ложных, при 7 x 2 - 4.6%, при 7 x 4 - 2.1% по поправленной матрице C7, круг 4 читателя)"),
    dict(key="cap2_all", label="Лестница на 2 колена короче, все ячейки", unit="ячейки", test="sign", w=12, l=3,
         m=7, m_range=(5, 7, 11), fork=1, fork_range=(1,), legs="t7", null="coin", p_reported=None,
         source="findings_archive/2026-10.md T-522.1 (12-3-6 из 21, было 13-3-5 в T-516.1); reports/T522_terminal_carry.txt"),
    dict(key="cap3_all", label="Лестница на 3 колена короче, все ячейки", unit="ячейки", test="sign", w=11, l=8,
         m=7, m_range=(5, 7, 11), fork=1, fork_range=(1,), legs="t7", null="coin", p_reported=None,
         source="findings_archive/2026-10.md T-522.1 (11-8-2 из 21, было 12-7-2 в T-516.1)"),
    dict(key="cap2_oos", label="на 2 колена, вне выборки", unit="ячейки", test="sign", w=10, l=1,
         m=7, m_range=(5, 7, 11), fork=2, fork_range=(1, 2, 4), legs="t7", null="coin", p_reported=0.0059,
         source="findings_archive/2026-10.md T-522.1 (10-1-3 из 14, было 11-1-2)"),
    dict(key="cap3_oos", label="на 3 колена, вне выборки", unit="ячейки", test="sign", w=9, l=3,
         m=7, m_range=(5, 7, 11), fork=2, fork_range=(1, 2, 4), legs="t7", null="coin", p_reported=0.073,
         source="findings_archive/2026-10.md T-522.1 (9-3-2 из 14, было 10-2-2)"),
    dict(key="family", label="Семейная медиана не хуже чемпиона", unit="фолды", test="sign", w=151, l=83,
         m=3, m_range=(1, 3, 6), fork=1, fork_range=(1,), legs="all", null="ties as wins", p_reported=None,
         source="findings_archive/2026-08.md T-152 (151 из 234 парных фолдов, 64.5%, знак '>=': ничьи засчитаны как победы, строгого счёта в источнике нет; утечная версия 61.1% = 143 из 234)"),
    dict(key="deep_exit", label="Удешевление глубокого выхода проигрывает", unit="ноги", test="sign", w=12, l=2,
         m=1, m_range=(1, 3, 6), fork=1, fork_range=(1,), legs="all", null="coin", p_reported=0.0065,
         source="findings_archive/2026-09.md T-393.1 (12 ног из 14, шесть рук оси; направление и рука d=-1 названы в предсказании T-393 ДО прогона по прочтению читателя, поэтому центральное m = 1, а сетка идёт до шести рук)"),
    dict(key="swap_sign", label="Токсична сторона с отрицательным свопом", unit="ноги", test="sign", w=14, l=0,
         m=3, m_range=(3, 3, 3), fork=1, fork_range=(1,), legs="all", f_fixed=9.0 / 14.0, null="mechanism", p_reported=None,
         source="findings_archive/2026-09.md T-435 (14 из 14, у пяти ног молчит; две соседние гипотезы 7 из 19 и 4 из 19; в тексте находки названы 9 ног из 14); связь механическая (T-437: механизм выведен из линии тейка, раздел свопа и комиссии по сторонам не измерен), поэтому счёт не судится, а объясняется механизмом; множитель f = 9/14: шесть пар с йеной и франком делят один фактор переноса и считаются за одну (допущение, кластеризует только их)"),
    dict(key="weak_side", label="Слабая сторона пары постоянна по эпохам", unit="пары", test="persist",
         n=7, ks=(1, 1, 1), m=2, m_range=(2, 2, 2), fork=1, fork_range=(1,), legs="t7", null="coin", p_reported=None,
         alts=(dict(n=4, ks=(1, 1, 1), label="4 якоря"),),
         source="reports/T508_verdicts.txt строки 16-25: слабая сторона одна и та же во всех трёх эпохах у 7 пар из 7 (sell у шести пар, buy у NZDUSD), у 4 непросмотренных якорей из 4 (NZDUSD, EURCAD, GBPCAD, NZDCHF: слабая buy только у NZDUSD в каждой эпохе). Нуль - перестановка сторон внутри эпохи между парами с теми же долями (в каждой эпохе одна пара со слабой buy; перекос к sell дан и остаётся заданным): все семь постоянны с вероятностью (1/7)^2 = 0.0204 (счёт 'каждая эпоха совпадает со стороной первой с вероятностью 1/2' неверен: он не знает, что sell слаб почти везде). Нуль точен для обменных меток при любой зависимости между парами, поэтому множитель f к нему не применяется. Вторая точка сетки: критерий 'в двух эпохах из трёх' переписан после результатов (при двух сторонах он пуст), честный тест - только 4 якоря, на них (1/4)^2 = 0.0625, при двух пробах семейное 0.125. ДОЛГ T-590: все три эпохи прогнаны со свопом по нынешней спецификации счёта (docs/reports/T470_history_USDJPY.txt: 'ставки тех лет другие, это часть модели'); если слабая сторона - сторона, платящая своп (знака свопа по парам в таблице нет, посылка не проверена), постоянство задано постановкой, а не рынком; лечит таблица слабых сторон без свопа"),
    dict(key="floor_order", label="Порядок кандидатов по полу переносится между эпохами", unit="пары эпох", test="binom0",
         k=21, n=24, p0=0.05, m=3, m_range=(3, 3, 3), fork=1, fork_range=(1,), legs="all", null="coin", p_reported=None,
         source="findings_archive/2026-10.md T-526.1 (21 из 24 независимых пар эр; доход 18, отношение 11; базовая доля случайного 'разрешено' 0.05 принята самим прибором, в источнике её нет)"),
    dict(key="reach_D", label="Откат до досягаемости ленты объясняет фатальность", unit="точки", test="corr",
         r=0.581, n=19, m=1, m_range=(1, 1, 11), fork=1, fork_range=(1,), n_mult_range=(1.0, 0.5), legs="all", null="coin", p_reported=None,
         source="reports/T409_reach_mechanism.txt строки 8-18: утверждение 'на ВСЕХ 11 глубинах' - пересечение, поэтому судится слабейшая информативная глубина N=11 (rho +0.581, 19 точек) без множителя 11 (сетка включает 11); N=2 (rho +0.568, 46 точек) не информативна: фатальность там почти везде ноль (средняя 0.013%); '+0.27' в тексте T-409.1 для N=2 - документированная поправка (отчёт пересчитан 30.09, коммит 3fd95e7e), не расхождение; точки - стороны символа, стороны одного символа делят ленту, поэтому сетка включает n/2 (на пределе)"),
    dict(key="vol_cluster", label="Кластеризация волатильности как предвестник выброса", unit="дни", test="pre",
         m=14, m_range=(14, 14, 14), fork=1, fork_range=(1,), legs="all", null="coin", p_reported=None,
         source="findings_archive/2026-09.md T-207 (1 из 14 после Бонферрони 0.05/14 и отложенной половины ленты)"),
]


# What the source itself says about the finding (printed under the table: a reservation of the
# source, not a correction made here). Marked "по карте" where the sentence comes from the T-583
# reader map and was not re-read in the source.
NOTES = {
    "cap1_all": "ноги делят события рынка (ГРАНИЦА КОРПУСА источника); на нашей ленте, где подобраны чемпионы, ничья 2-2-3; рекомендация по конфигу чемпионов не применяется",
    "cap1_oos": "подмножество 'вне выборки' названо после того, как на нашей ленте вышла ничья (docs/reports/T581_premise_register.txt:109)",
    "cap2_all": "на нашей ленте cap2 роняет GBPCAD (ратио -99%) и GBPCHF (-130%) (источник T-516.1)",
    "cap3_all": "на нашей ленте cap3 2-5-0 с четырьмя обвалами (источник T-516.1)",
    "cap2_oos": "подмножество названо после выборки, как у cap1_oos",
    "cap3_oos": "подмножество названо после выборки, как у cap1_oos",
    "family": "вне ростера не переносится: на чужих символах 3 к 7 и 5 к 4, паспорт 1 из 7 (по карте отбора, T-152)",
    "deep_exit": "закон по прибору leg_or_law: p 0.0129, без сильнейшей ноги 0.0112; обратное не закон (монотонность на 3 ногах из 14) (источник T-393.1)",
    "swap_sign": "структурный признак: ставка свопа стоит в спецификации до первого прогона; у пяти ног платят обе стороны, и правило молчит (источник T-435)",
    "weak_side": "паспорт отвергает выключенную сторону 16 из 16, поэтому такой рычаг в паспортах не виден (по карте отбора)",
    "floor_order": "порядок по полу есть, выигрыша от отбора по нему нет: выбор по минимальному полу побил среднее 1 раз из 4 (по карте отбора, T-574)",
    "reach_D": "D берётся из самого окна: это описание окна, а не прогноз вне окна (источник T-409.1)",
    "vol_cluster": "защищает, а не предвещает: покрывает 9% календаря и накрывает 19% выбросных дней, остальные 81% приходят без признака (источник T-207)",
}


# --- exact and continuous tails ------------------------------------------------------------

@functools.lru_cache(maxsize=None)
def sign_p(w: int, l: int) -> float:
    """One-sided exact sign test: P(X >= w) for X ~ Bin(w + l, 1/2); ties are dropped by the caller."""
    n = w + l
    if n == 0:
        return 1.0
    return sum(math.comb(n, k) for k in range(w, n + 1)) / 2 ** n


def tail_beta(k: float, n: float, p0: float = 0.5) -> float:
    """P(X >= k) for X ~ Bin(n, p0) with REAL k and n (the regularized incomplete beta)."""
    from scipy.special import betainc
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    return float(betainc(k, n - k + 1.0, p0))


def corr_p(r: float, n: float) -> float:
    """One-sided p of a correlation r over n points: the exact t test, t = r * sqrt((n - 2) / (1 - r^2)) with n - 2
    degrees of freedom (n may be real: the effective number of points). The Fisher-z normal approximation gives 1.56e-4
    where the exact test gives 2.17e-4 at r = 0.57, n = 34, i.e. it is 28% too small (the independent reader,
    T585_reader_recount.txt)."""
    from scipy.stats import t as student
    if n <= 3 or r >= 1.0:
        return 1.0 if n <= 3 else 0.0
    return float(student.sf(r * math.sqrt((n - 2.0) / (1.0 - r * r)), n - 2.0))


def comb_real(x: float, k: int) -> float:
    """The binomial coefficient C(x, k) for a real x (the gamma function); 0 when x <= k - 1."""
    if x < k:
        return 0.0
    return math.exp(math.lgamma(x + 1.0) - math.lgamma(k + 1.0) - math.lgamma(x - k + 1.0))


def persist_p(n: float, ks, scale: float = 1.0) -> float:
    """P(all `n` units keep their class in every era) when the class sizes of the eras are fixed (`ks[e]` units of the rarer class in
    era e) and the classes are assigned at random WITHIN an era: the rarer-class set of every later era must equal that of the first,
    probability prod over eras 2.. of 1 / C(n, k_e); n is scaled to the effective number of units (real, by the gamma function)."""
    x = n * scale
    p = 1.0
    for k in ks[1:]:
        c = comb_real(x, k)
        if c <= 1.0:
            return 1.0
        p /= c
    return p


def persist_exact(table: dict) -> float:
    """The exact permutation p of 'at least as many units constant across the eras as observed' for a table {unit: [class per era]} of two
    classes: the class labels of every era are permuted between the units (so the class sizes of the eras stay), all arrangements enumerated."""
    import itertools
    units = sorted(table)
    eras = len(table[units[0]])
    labels = sorted({v for row in table.values() for v in row})
    if len(labels) < 2:
        return 1.0
    rare = labels[0]
    ks = [sum(1 for u in units if table[u][e] == rare) for e in range(eras)]
    obs = sum(1 for u in units if len(set(table[u])) == 1)
    total = hit = 0
    for combo in itertools.product(*[itertools.combinations(range(len(units)), k) for k in ks]):
        const = sum(1 for i in range(len(units)) if len({(i in c) for c in combo}) == 1)
        total += 1
        hit += 1 if const >= obs else 0
    return hit / total


def min_wins(n: int, alpha: float) -> int:
    """Smallest w with sign_p(w, n - w) <= alpha (n cells without ties); n + 1 when none."""
    for w in range(0, n + 1):
        if sign_p(w, n - w) <= alpha:
            return w
    return n + 1


def power_at(n: int, k_min: int, q: float) -> float:
    """P(X >= k_min) for X ~ Bin(n, q)."""
    return sum(math.comb(n, k) * q ** k * (1 - q) ** (n - k) for k in range(k_min, n + 1))


def rate_for_power(n: int, k_min: int, target: float = 0.8) -> float:
    """The smallest win rate q (step 0.005) at which an arm needing k_min wins of n is certified with probability target."""
    q = 0.5
    while q < 1.0:
        if power_at(n, k_min, q) >= target:
            return round(q, 3)
        q += 0.005
    return 1.0


# --- the effective number of independent legs ---------------------------------------------

def participation_ratio(corr: list[list[float]]) -> float:
    """(sum of eigenvalues)^2 / sum of squared eigenvalues of a correlation matrix: L for identity, 1 for all-ones."""
    import numpy as np
    a = np.array(corr, dtype=float)
    a = (a + a.T) / 2.0
    ev = np.linalg.eigvalsh(a)
    ev = np.clip(ev, 0.0, None)
    tot = float(ev.sum())
    sq = float((ev ** 2).sum())
    if sq <= 0.0:
        return 1.0
    return tot * tot / sq


def corr_matrix(cols: list[list[float]]) -> list[list[float]]:
    """Pearson correlation of equally long columns."""
    import numpy as np
    x = np.array(cols, dtype=float)
    c = np.corrcoef(x)
    return [[float(v) for v in row] for row in c]


def mean_pairwise(corr: list[list[float]]) -> float:
    n = len(corr)
    s = 0.0
    c = 0
    for i in range(n):
        for j in range(i + 1, n):
            s += corr[i][j]
            c += 1
    return s / c if c else 0.0


def pr_resamples(cols: list[list[float]], reps: int, seed: int) -> list[float]:
    """The participation ratio of `reps` bootstrap resamples of the MONTHS (the columns of the legs are resampled together,
    so the correlation structure of a month stays)."""
    import numpy as np
    x = np.array(cols, dtype=float)
    rng = np.random.default_rng(seed)
    n = x.shape[1]
    vals = []
    for _ in range(reps):
        idx = rng.integers(0, n, size=n)
        vals.append(participation_ratio(corr_matrix(x[:, idx].tolist())))
    return vals


def pr_bootstrap(cols: list[list[float]], reps: int, seed: int) -> tuple[float, float]:
    """5th and 95th percentile of the participation ratio over bootstrap resamples of the months."""
    import numpy as np
    vals = pr_resamples(cols, reps, seed)
    return float(np.percentile(vals, 5)), float(np.percentile(vals, 95))


def month_key(epoch: float) -> str:
    return time.strftime("%Y-%m", time.gmtime(epoch))


def months_between(a: str, b: str) -> list[str]:
    ya, ma = int(a[:4]), int(a[5:7])
    yb, mb = int(b[:4]), int(b[5:7])
    out = []
    y, m = ya, ma
    while (y, m) <= (yb, mb):
        out.append("%04d-%02d" % (y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def is_live_hour(epoch: float) -> bool:
    """A trading hour of the week: Monday-Thursday, Friday up to 20:00 UTC. The closed hours (Saturday, Sunday, the
    Friday evening) hold a floating ZERO in the older documents (the documents written after the T-522 fix carry the
    last live value instead), so the hour itself, not the stored value, tells whether the reading is live."""
    tm = time.gmtime(epoch)
    return tm.tm_wday <= 3 or (tm.tm_wday == 4 and tm.tm_hour <= LIVE_FRIDAY_LAST_HOUR)


def is_placeholder(hour) -> bool:
    """A floating result of exactly 0.0 while the margin is held (an open basket): the older documents write it for closed
    hours and for hourly bins without a tick; it is not a reading."""
    return hour[1] == 0.0 and len(hour) > 2 and hour[2] is not None and hour[2] > 0.0


def monthly_changes(doc: dict) -> dict[str, float]:
    """Monthly change of the equity of a leg: closed cycles by close month (realized) plus the floating result at
    the last LIVE hour of each month. The first month of the document (partial) only seeds the level."""
    realized: dict[str, float] = {}
    for c in doc["cycles_raw"]:
        if not c.get("closed"):
            continue
        realized[str(c["close_time"])[:7]] = realized.get(str(c["close_time"])[:7], 0.0) + float(c["profit"])
    float_end: dict[str, float] = {}
    for h in doc["leg"]["hours"]:
        if h[1] is None or not is_live_hour(h[0]) or is_placeholder(h):        # a closed hour has no curve value: it is NOT zero
            continue
        float_end[month_key(h[0])] = float(h[1])           # hours are in time order: the last live one of a month wins
    keys = sorted(float_end)
    out: dict[str, float] = {}
    cum = 0.0
    prev = None
    for k in keys:
        cum += realized.get(k, 0.0)
        eq = cum + float_end[k]
        if prev is not None:
            out[k] = eq - prev
        prev = eq
    if keys:
        out.pop(keys[-1], None)                            # the last month of the window is partial
    return out


def load_doc(leg: str, patterns: tuple[str, ...], hist: str = HIST) -> dict | None:
    for pat in patterns:
        path = os.path.join(hist, (pat % leg) + ".json.gz")
        if os.path.exists(path):
            with gzip.open(path, "rb") as f:
                return json.load(io.TextIOWrapper(f, encoding="utf-8"))
    return None


def leg_months(legs: tuple[str, ...], hist: str = HIST) -> tuple[list[str], dict[str, list[float]]]:
    """The common months (early and mid) and the monthly equity changes of every leg on them."""
    months = months_between(*EARLY_MONTHS) + months_between(*MID_MONTHS)
    cols: dict[str, list[float]] = {}
    for leg in legs:
        got: dict[str, float] = {}
        for pats in (EARLY_DOCS, MID_DOCS):
            doc = load_doc(leg, pats, hist)
            if doc is None:
                raise FileNotFoundError("no history document for %s %s" % (leg, pats))
            got.update(monthly_changes(doc))
        missing = [m for m in months if m not in got]
        if missing:
            raise ValueError("%s: months missing %s" % (leg, missing[:3]))
        cols[leg] = [got[m] for m in months]
    return months, cols


# --- the T-531 windows ------------------------------------------------------------------------

def parse_t531(text: str) -> dict[str, list[tuple[str, float]]]:
    """leg -> [(start date, yearly ratio)] from the per-leg tables of the T-531 report."""
    out: dict[str, list[tuple[str, float]]] = {}
    leg = None
    for line in text.split("\n"):
        head = line.split(":", 1)[0]
        if ": окон " in line and head.isalpha() and head.isupper() and len(head) == 6:
            leg = head
            out[leg] = []
            continue
        if leg is None:
            continue
        parts = line.split()
        if len(parts) >= 6 and len(parts[0]) == 10 and parts[0][4] == "-" and parts[1][4] == "-":
            try:
                out[leg].append((parts[0], float(parts[4])))
            except ValueError:
                continue
        elif not line.strip():
            leg = None
    return out


def pooled_autocorr(series: list[list[float]], max_lag: int, global_mean: bool = False) -> list[float]:
    """rho_1..rho_K pooled over series, each demeaned by its own mean (the default, as registered) or by the mean of
    all the points together (`global_mean`: the own-mean version is biased low on 17-22 points, the independent
    reader's note 9)."""
    num = [0.0] * (max_lag + 1)
    den = 0.0
    pool = [v for s in series if len(s) >= 3 for v in s]
    mu_all = sum(pool) / len(pool) if pool else 0.0
    for s in series:
        if len(s) < 3:
            continue
        mu = mu_all if global_mean else sum(s) / len(s)
        x = [v - mu for v in s]
        den += sum(v * v for v in x)
        for k in range(1, max_lag + 1):
            num[k] += sum(x[i] * x[i + k] for i in range(len(x) - k))
    if den <= 0.0:
        return [0.0] * max_lag
    return [num[k] / den for k in range(1, max_lag + 1)]


def positive_lags(rho: list[float]) -> int:
    """How many leading autocorrelations are positive (the lags window_neff sums over)."""
    c = 0
    for r in rho:
        if r <= 0.0:
            break
        c += 1
    return c


def window_neff(n: int, rho: list[float]) -> float:
    """Effective number of independent points of an n-point series with autocorrelations rho_1..rho_K.

    The sum stops at the FIRST non-positive lag (the initial positive sequence): the negative autocorrelations
    of long lags that a short series of cyclic regimes shows would cancel the positive ones and report n
    independent points for a series whose neighbours are plainly alike."""
    s = 0.0
    for k, r in enumerate(rho, start=1):
        if k >= n or r <= 0.0:
            break
        s += (1.0 - k / n) * r
    return max(1.0, min(float(n), n / (1.0 + 2.0 * s)))


# --- the verdict of a finding ------------------------------------------------------------------

def raw_p(f: dict, scale: float = 1.0) -> float:
    """p of the reported counts with the counts scaled to the effective number of units (scale = f)."""
    t = f["test"]
    if t == "sign":
        w, l = f["w"] * scale, f["l"] * scale
        n = w + l
        if n <= 0:
            return 1.0
        return tail_beta(w, n, 0.5) if scale != 1.0 else sign_p(f["w"], f["l"])
    if t == "binom0":
        k, n = f["k"] * scale, f["n"] * scale
        return tail_beta(k, n, f["p0"]) if scale != 1.0 else sum(
            math.comb(f["n"], j) * f["p0"] ** j * (1 - f["p0"]) ** (f["n"] - j) for j in range(f["k"], f["n"] + 1))
    if t == "corr":
        return corr_p(f["r"], f["n"] * scale)
    if t == "persist":
        # an exact permutation null of exchangeable labels holds whatever the dependence between the units, so there is nothing
        # to scale (round 4 of the reader: 0.0204 at the equicorrelations 0.3, 0.5 and 0.8, 0.0217 at the measured matrix)
        return persist_p(f["n"], f["ks"])
    return float("nan")


def family_p(p: float, f: dict, m: int | None = None, fork: int | None = None) -> float:
    return min(1.0, p * (f["m"] if m is None else m) * (f["fork"] if fork is None else fork))


def holm_bh(ps: list) -> tuple:
    """Holm step-down and Benjamini-Hochberg adjusted p-values, each in the order of the input."""
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    holm = [0.0] * m
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * ps[i]))
        holm[i] = run
    bh = [0.0] * m
    run = 1.0
    for rank in range(m - 1, -1, -1):
        i = order[rank]
        run = min(run, min(1.0, ps[i] * m / (rank + 1)))
        bh[i] = run
    return holm, bh


NULL_VERDICT = "нуль не монета (%s): не судится"
NULL_RU = {"ties as wins": "ничьи засчитаны как победы"}
NULL_TEXT = {"mechanism": "объяснено механизмом (T-437), счёт к суду не идёт"}
PARTIAL_PREFIX = "держится только при центральном выборе"
PARTIAL = PARTIAL_PREFIX + " (%d из %d точек)"


def verdict(p_central: float, p_full: float, test: str, null: str = "coin", grid_held: int = 0, grid_n: int = 0) -> str:
    if test == "pre":
        return "поправка уже в источнике"
    if null != "coin":
        return NULL_TEXT.get(null, NULL_VERDICT % NULL_RU.get(null, null))
    if p_central < ALPHA:
        if grid_n > 1 and grid_held < grid_n:
            return PARTIAL % (grid_held, grid_n)
        return "ЗАВЕРЕНО"
    if p_full < ALPHA:
        return "заверено только без поправки на зависимость"
    return "не заверено"


def grid_points(f: dict) -> list[tuple]:
    """The (m, fork, n multiplier) points of the sensitivity grid of a finding: the low/central/high number of tests of
    its search, the number of forks in the choice of its subset (the central one and the fewer ones), and, where the
    units are not independent, the multiplier of the number of points (1 and 1/2)."""
    ms = sorted(set(f.get("m_range", (f["m"],))) | {f["m"]})
    forks = sorted(set(f.get("fork_range", (f["fork"],))) | {f["fork"]})
    mults = sorted(set(f.get("n_mult_range", (1.0,))) | {1.0}, reverse=True)
    return [(m, k, nm) for m in ms for k in forks for nm in mults]


def tie_limit(f: dict, scale: float) -> int:
    """For a count whose source counted ties as wins: the largest number of ties among the w 'wins' for which the strict
    count still holds after the family correction (-1 when it does not even with no tie)."""
    best = -1
    for tie in range(0, f["w"] + 1):
        g = dict(f, w=f["w"] - tie)
        if family_p(raw_p(g, scale), g) < ALPHA:
            best = tie
        else:
            break
    return best


def alt_variants(f: dict) -> list:
    """The alternative readings of a finding (`alts`: overrides of its count fields, e.g. the clean anchors only) as findings."""
    return [dict(f, **{k_: v_ for k_, v_ in a_.items() if k_ != "label"}) for a_ in f.get("alts", ())]


def grid_of(f: dict, scale: float) -> list:
    """The sensitivity grid of a finding at the factor `scale`: (m, fork, n multiplier, family p) for the finding itself and then
    for each alternative reading of it (the family correction stays that of the finding)."""
    pts = []
    for g_ in [f] + alt_variants(f):
        pts += [(m_, k_, nm_, family_p(raw_p(g_, scale * nm_), f, m_, k_)) for m_, k_, nm_ in grid_points(f)]
    return pts


def p0_break_even(f: dict, scale: float) -> float:
    """The largest base rate p0 at which a `binom0` count still certifies after the family correction (bisection: p grows with p0)."""
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if family_p(raw_p(dict(f, p0=mid), scale), f) < ALPHA:
            lo = mid
        else:
            hi = mid
    return lo


def judge_findings(fac: dict[str, float], findings=None) -> list[dict]:
    out = []
    for f in (findings if findings is not None else FINDINGS):
        scale = f["f_fixed"] if "f_fixed" in f else fac[f["legs"]]
        if f["test"] == "persist":
            scale = 1.0                                 # an exact permutation null: no design effect
        row = dict(f)
        row["scale"] = scale
        if f["test"] == "pre":
            row.update(p_raw=float("nan"), p_fam_full=float("nan"), p_fam_central=float("nan"),
                       p_fam_half=float("nan"), p_fam_quarter=float("nan"), grid=[], grid_held=0, grid_n=0,
                       p_grid_min=float("nan"), p_grid_max=float("nan"))
        else:
            row["p_raw"] = raw_p(f)
            row["p_fam_full"] = family_p(row["p_raw"], f)
            row["p_fam_central"] = family_p(raw_p(f, scale), f)
            row["p_fam_half"] = family_p(raw_p(f, 0.5), f)
            row["p_fam_quarter"] = family_p(raw_p(f, 0.25), f)
            row["grid"] = grid_of(f, scale)
            row["grid_n"] = len(row["grid"])
            row["grid_held"] = sum(1 for g_ in row["grid"] if g_[3] < ALPHA)
            row["p_grid_min"] = min(g_[3] for g_ in row["grid"])
            row["p_grid_max"] = max(g_[3] for g_ in row["grid"])
            if f.get("null") == "ties as wins":
                row["tie_limit"] = tie_limit(f, scale)
            g1_ = grid_of(f, 1.0)                       # the same grid with no design effect: which labels does f decide?
            row["verdict_f1"] = verdict(row["p_fam_full"], row["p_fam_full"], f["test"], f.get("null", "coin"), sum(1 for g_ in g1_ if g_[3] < ALPHA), len(g1_))
        row["verdict"] = verdict(row["p_fam_central"], row["p_fam_full"], f["test"], f.get("null", "coin"), row["grid_held"], row["grid_n"])
        row.setdefault("verdict_f1", row["verdict"])
        out.append(row)
    judged = [r for r in out if r["test"] != "pre" and r.get("null", "coin") == "coin"]
    if judged:
        holm, bh = holm_bh([r["p_fam_central"] for r in judged])
        for r, a_, b_ in zip(judged, holm, bh):
            r["p_holm"], r["p_bh"] = a_, b_
    for r in out:
        r.setdefault("p_holm", None)
        r.setdefault("p_bh", None)
    return out


def equicorr_sign_p(w: int, n: int, rho: float, nodes: int = 120) -> float:
    """P(X >= w) for X = the number of positive signs among n zero-mean Gaussians with the same pairwise correlation rho (one common factor:
    each sign is positive with probability Phi(sqrt(rho / (1 - rho)) * z), z standard normal, integrated by Gauss-Hermite). rho = 0 is the plain
    binomial tail of a fair coin; rho -> 1 is a single coin. The sign test over legs that share the events of the market (reader, round 5: the
    unscaled p of 12 legs of 14 is 4-5 times too small)."""
    import numpy as np
    from scipy.stats import binom, norm
    if rho <= 0.0:
        return float(binom.sf(w - 1, n, 0.5))
    x, wt = np.polynomial.hermite_e.hermegauss(nodes)
    wt = wt / math.sqrt(2.0 * math.pi)
    p = norm.cdf(math.sqrt(rho / (1.0 - rho)) * x)
    return float((wt * binom.sf(w - 1, n, p)).sum())


FAMILIES = (("rows", "m = %d, десять строк как напечатано"), ("arms", "m = %d, шесть строк рычага сведены к трём рукам"), ("lever", "m = %d, шесть строк рычага сведены к одному поиску рычага"))


def table_layer(rows: list, family: str = "rows") -> dict:
    """Holm and Benjamini-Hochberg over the judged rows under a DEFINITION of the family (the second layer, accept 2). The six rows of the lever are three arms on two subsets, the arms
    correlate 0.64-0.90 and 'outside the selection' is a subset of 'all cells', so the ten rows hold five distinct findings (reader, round 6): 'rows' = the ten rows as printed;
    'arms' = each arm of the lever by its best row (cap, cap2, cap3: seven findings); 'lever' = all six rows by the best one (one search for the lever: five findings)."""
    j = {r["key"]: r["p_fam_central"] for r in rows if r.get("p_holm") is not None}
    caps = [k for k in j if k.startswith("cap")]
    others = [k for k in j if not k.startswith("cap")]
    if family == "rows":
        items = [(k, j[k]) for k in j]
    elif family == "arms":
        items = []
        for arm in sorted({k[:4] for k in caps}):
            ks = [k for k in caps if k.startswith(arm)]
            kb = min(ks, key=lambda k: j[k])
            items.append((kb, j[kb]))
        items += [(k, j[k]) for k in others]
    elif family == "lever":
        items = []
        if caps:
            kb = min(caps, key=lambda k: j[k])
            items.append((kb, j[kb]))
        items += [(k, j[k]) for k in others]
    else:
        raise ValueError(family)
    holm, bh = holm_bh([p for _k, p in items])
    return dict(m=len(items), holm=sorted(k for (k, _p), h in zip(items, holm) if h < ALPHA), bh=sorted(k for (k, _p), b in zip(items, bh) if b < ALPHA),
                p_holm={k: h for (k, _p), h in zip(items, holm)}, p_bh={k: b for (k, _p), b in zip(items, bh)})


def table_level(rows: list) -> dict:
    """The second layer over the judged rows (accept 2): the keys that hold at ALPHA after Holm and after Benjamini-Hochberg."""
    j = [r for r in rows if r.get("p_holm") is not None]
    return dict(n=len(j), holm=sorted(r["key"] for r in j if r["p_holm"] < ALPHA), bh=sorted(r["key"] for r in j if r["p_bh"] < ALPHA))


# --- the control: families of random levers ------------------------------------------------------

def simulate_control(m: int, n_cells: int, p_tie: float, reps: int, seed: int) -> dict:
    """Share of families of m random arms with at least one arm below ALPHA, raw and after Bonferroni/Holm."""
    rng = random.Random(seed)
    raw_hit = 0
    holm_hit = 0
    for _ in range(reps):
        ps = []
        for _a in range(m):
            w = l = 0
            for _c in range(n_cells):
                u = rng.random()
                if u < p_tie:
                    continue
                if u < p_tie + (1.0 - p_tie) / 2.0:
                    w += 1
                else:
                    l += 1
            ps.append(sign_p(w, l))
        if min(ps) < ALPHA:
            raw_hit += 1
        if min(ps) * m < ALPHA:                         # the smallest p is the first Holm step
            holm_hit += 1
    return dict(m=m, n_cells=n_cells, reps=reps, raw=raw_hit / reps, corrected=holm_hit / reps)


def scaled_tail(win, loss, scale: float):
    """P(X >= win * scale) for X ~ Bin((win + loss) * scale, 1/2) with REAL arguments, vectorized over arrays: the sign
    test of counts scaled to the effective number of units (1 when nothing was won)."""
    import numpy as np
    from scipy.special import betainc
    win = np.asarray(win, dtype=float)
    loss = np.asarray(loss, dtype=float)
    k, n = win * scale, (win + loss) * scale
    with np.errstate(invalid="ignore"):
        return np.where(k <= 0, 1.0, betainc(np.maximum(k, 1e-12), n - k + 1.0, 0.5))


def sample_counts(corr: list[list[float]], eras: int, m: int, n_cells: int, p_tie: float, reps: int, seed: int, shift: float = 0.0):
    """(wins, losses), each (reps, m): m arms per family, cells = eras x legs, the first n_cells counted. The sign of a cell is
    the sign of a Gaussian (plus `shift`) whose correlation across the legs of an era is `corr`, independent across eras and
    arms; a cell is tied with probability p_tie."""
    import numpy as np
    legs = len(corr)
    chol = np.linalg.cholesky(np.array(corr, dtype=float) + 1e-9 * np.eye(legs))
    rng = np.random.default_rng(seed)
    z = rng.standard_normal((reps, m, eras, legs)) @ chol.T + shift
    tie = rng.random((reps, m, eras, legs)) < p_tie
    win = ((z > 0) & ~tie).reshape(reps, m, eras * legs)[:, :, :n_cells].sum(axis=2)
    loss = ((z <= 0) & ~tie).reshape(reps, m, eras * legs)[:, :, :n_cells].sum(axis=2)
    return win, loss


def simulate_control_corr(corr: list[list[float]], eras: int, m: int, n_cells: int, p_tie: float, reps: int, seed: int,
                          scale: float, shift: float = 0.0) -> dict:
    """The same control with the legs of an era SHARING their events (see sample_counts). Share of families of m arms with
    at least one arm below ALPHA: raw, after Bonferroni, and after Bonferroni with the counts scaled to the effective size
    (`scale` = f)."""
    import numpy as np
    win, loss = sample_counts(corr, eras, m, n_cells, p_tie, reps, seed, shift)
    table = np.array([[sign_p(w_, l_) for l_ in range(n_cells + 1)] for w_ in range(n_cells + 1)])
    p_raw = table[win, loss]
    p_sc = scaled_tail(win, loss, scale)
    raw_hit = (p_raw.min(axis=1) < ALPHA).mean()
    bonf_hit = (p_raw.min(axis=1) * m < ALPHA).mean()
    scaled_hit = (p_sc.min(axis=1) * m < ALPHA).mean()
    return dict(m=m, n_cells=n_cells, reps=reps, scale=scale, raw=float(raw_hit), bonferroni=float(bonf_hit), scaled=float(scaled_hit))


# --- the report -----------------------------------------------------------------------------------

def power_table(cases) -> list:
    """For every (cells without ties, arms): the fewest wins that certify an arm after the family correction and the true
    win rate at which an arm is certified with probability 0.8 (1.0 when it cannot be certified at all)."""
    out = []
    for n, m in cases:
        k = min_wins(n, ALPHA / m)
        out.append(dict(n=n, m=m, k_min=k, rate80=rate_for_power(n, k) if k <= n else 1.0))
    return out


def unanimity(fac_t7: float, cells: int = TOURNEY_CELLS, arms: int = TOURNEY_ARMS):
    """(effective cells, wins needed to certify an arm of the tournament at that effective size). `cells` are the cells
    WITHOUT ties: a tie decides nothing."""
    n_eff = int(round(cells * fac_t7))
    return n_eff, min_wins(n_eff, ALPHA / arms)


def decisive_hurdles(rows, fac_t7: float) -> list:
    """For the six lever rows: (key, decisive cells, effective cells, wins needed at that size when the arm is one of m x fork tests)."""
    out = []
    for r in rows:
        if r["key"] in ("cap1_all", "cap2_all", "cap3_all", "cap1_oos", "cap2_oos", "cap3_oos"):
            n_dec = r["w"] + r["l"]
            n_eff, need = unanimity(fac_t7, n_dec, r["m"] * r["fork"])
            out.append((r["key"], n_dec, n_eff, need))
    return out


def judge_prediction(res: dict) -> dict:
    """predict_1011o against the numbers: (a) only the floor order holds, (b) 3-5 independent legs and 3-4 windows,
    (c) the control stays at 5%; and the killing condition (control above 10%)."""
    held = sorted(r["key"] for r in res["rows"] if r["verdict"] == "ЗАВЕРЕНО" or r["verdict"].startswith(PARTIAL_PREFIX))
    return dict(held=held, a=set(held) <= {"floor_order"}, extra=sorted(set(held) - {"floor_order"}),
                legs=3.0 <= res["pr9"] <= 5.0 and 3.0 <= res["pr7"] <= 5.0,
                blocks=3.0 <= res["blocks_nominal"] <= 4.0, neff=3.0 <= res["window_neff"] <= 4.0,
                control=all(c["corrected"] <= 0.05 for c in res["control"]),
                kill=any(c["corrected"] > 0.10 for c in res["control"]))


def compute(hist: str = HIST, t531_path: str = T531, control_reps: int = CONTROL_REPS) -> dict:
    res: dict = {}
    months, cols9 = leg_months(LEGS9, hist)
    c9 = corr_matrix([cols9[g] for g in LEGS9])
    c7 = corr_matrix([cols9[g] for g in TOURNEY7])
    res["months"] = len(months)
    res["pr9"] = participation_ratio(c9)
    res["pr7"] = participation_ratio(c7)
    res["rho9"] = mean_pairwise(c9)
    res["rho7"] = mean_pairwise(c7)
    res["corr9"] = c9
    ne = len(months_between(*EARLY_MONTHS))
    res["pr9_early"] = participation_ratio(corr_matrix([cols9[g][:ne] for g in LEGS9]))
    res["pr9_mid"] = participation_ratio(corr_matrix([cols9[g][ne:] for g in LEGS9]))
    res["pr9_ci"] = pr_bootstrap([cols9[g] for g in LEGS9], PR_BOOT, 9)
    res["pr7_ci"] = pr_bootstrap([cols9[g] for g in TOURNEY7], PR_BOOT, 7)
    res["fac"] = {"all": res["pr9"] / len(LEGS9), "t7": res["pr7"] / len(TOURNEY7)}
    with io.open(t531_path, encoding="utf-8") as fh:
        wins = parse_t531(fh.read())
    series = [[r for _s, r in wins[g]] for g in LEGS9 if g in wins]
    res["windows_legs"] = len(series)
    res["windows_n"] = sum(len(s) for s in series)
    rho = pooled_autocorr(series, 8)
    res["rho_windows"] = rho
    typical = int(round(sum(len(s) for s in series) / max(1, len(series))))
    res["window_n_typical"] = typical
    res["window_neff"] = window_neff(typical, rho)
    res["rho_windows_global"] = pooled_autocorr(series, 8, global_mean=True)
    res["window_neff_global"] = window_neff(typical, res["rho_windows_global"])
    res["rho_positive_lags"] = positive_lags(rho)
    res["blocks_nominal"] = HISTORY_YEARS / WINDOW_YEARS
    res["rows"] = judge_findings(res["fac"])
    res["control"] = [simulate_control(m_, CONTROL_CELLS, CONTROL_P_TIE, control_reps, seed_) for m_, seed_ in CONTROL_ARMS]
    ones7 = [[1.0] * len(TOURNEY7) for _ in TOURNEY7]
    creps = max(1000, control_reps * 5)
    res["control_corr"] = [
        dict(label="измеренная корреляция семи ног", **simulate_control_corr(c7, TOURNEY_ERAS, TOURNEY_ARMS, CONTROL_CELLS, CONTROL_P_TIE, creps, 587, res["fac"]["t7"])),
        dict(label="предел: ноги эры одинаковы", **simulate_control_corr(ones7, TOURNEY_ERAS, TOURNEY_ARMS, CONTROL_CELLS, CONTROL_P_TIE, creps, 588, 1.0 / len(TOURNEY7))),
        dict(label="независимые ноги", **simulate_control_corr([[1.0 if i == j else 0.0 for j in range(len(TOURNEY7))] for i in range(len(TOURNEY7))],
                                                             TOURNEY_ERAS, TOURNEY_ARMS, CONTROL_CELLS, CONTROL_P_TIE, creps, 589, 1.0)),
    ]
    res["corr7"] = c7
    res["power"] = power_table(POWER_CASES)
    return res


def render(res: dict) -> str:
    L = []
    w = L.append
    w("T-585: СКОЛЬКО ПОЛОЖИТЕЛЬНЫХ НАХОДОК ПРОЕКТА ПЕРЕЖИВАЕТ ПОПРАВКУ НА МНОЖЕСТВЕННОСТЬ И ЭФФЕКТИВНОЕ ЧИСЛО НАБЛЮДЕНИЙ (scripts/t585_multiplicity.py, %s)" % time.strftime("%Y-%m-%d %H:%M"))
    w("ПРОИСХОЖДЕНИЕ: профиль нет (пересчёт готовых счётов находок и часовых кривых T-485/T-531, прогонов движка не было; единицы счёта движка, месячные изменения капитала девяти ног на %d общих месяцах); счёта находок из docs/findings_archive (счёт рычага после поправки T-522.1, docs/reports/T522_terminal_carry.txt), docs/reports/T508_verdicts.txt, docs/reports/T409_reach_mechanism.txt, окна из docs/reports/T531_rolling_floor.txt" % res["months"])
    w("ИСПРАВЛЕНИЕ ПРИБОРА (11.10 вечером): первая версия читала месячный итог плавающего результата на ЗАКРЫТОМ часе, где старые документы хранят ноль, и получила f = 0.43; независимый читатель (docs/reports/T585_reader_recount.txt) нашёл эту ошибку и вторую - счёты рычага до поправки T-522.1. Обе исправлены, числа ниже пересчитаны: месячное значение читается на последнем живом часе (пн-чт, пт до 20:00 UTC) и не на нулевой заглушке при открытой корзине (второй круг читателя: старые документы пишут ноль и на живых часах без тиков).")
    w("")
    w("ВОПРОС. В отборе и в турнире рычагов нет поправки на число проб, а подмножество 'вне выборки' названо ПОСЛЕ того, как выборка дала ничью; ячейки ног могли считаться зависимыми, потому что ноги делят события рынка. Каждая счётная положительная находка проходит три шага: точное p по напечатанным счётам; счёт, приведённый к эффективному числу независимых единиц (множитель f = PR / L из таблицы ниже; он применяется к счётам знаков, к биномиальным счётам и к корреляциям, но не к точному перестановочному нулю; f нужен для ОДНОГО счёта по ногам - без него p занижено в 4-5 раз (раздел 3), и не нужен для семейства из семи рук лучшей руки (раздел 4); от f зависят метки строк, перечисленных под таблицей 3); p, умноженное на число проб того же поиска и на число ветвей выбора подмножества (Бонферрони, первый шаг Холма); затем второй слой: Холм и Бенджамини-Хохберг по всем судимым строкам таблицы (раздел 3в). Статус 'держится только при центральном выборе (N из M точек)' НЕ значит 'заверено': при центральном выборе p ниже 0.05, при других защитимых выборах (числа проб, ветвей, числа точек или другом чтении данных) выше.")
    w("")
    w("1. ЭФФЕКТИВНОЕ ЧИСЛО НЕЗАВИСИМЫХ НОГ (месячные изменения капитала, %d месяцев: ранняя эпоха 2010-06..2014-11, средняя 2015-02..2022-04)" % res["months"])
    w("   девять ног: отношение участия PR %.2f из 9 (f = %.2f); среднее парное rho %.2f; ранняя эпоха отдельно PR %.2f, средняя PR %.2f" % (res["pr9"], res["fac"]["all"], res["rho9"], res["pr9_early"], res["pr9_mid"]))
    w("   семь ног турнира: PR %.2f из 7 (f = %.2f); среднее парное rho %.2f" % (res["pr7"], res["fac"]["t7"], res["rho7"]))
    w("   матрица корреляции девяти ног (%s):" % " ".join(LEGS9))
    for i, g in enumerate(LEGS9):
        w("   %s  %s" % (g, " ".join("%5.2f" % v for v in res["corr9"][i])))
    w("   разброс PR при пересэмплировании месяцев (5%%-95%% бутстрепа, СМЕЩЁН ВНИЗ на 0.3-0.4 и не является доверительным интервалом): девять ног %.2f..%.2f, семь ног %.2f..%.2f" % (res["pr9_ci"][0], res["pr9_ci"][1], res["pr7_ci"][0], res["pr7_ci"][1]))
    w("   МЕСЯЦЫ ВНЕ ОКОН: месяцы 2014-12 и 2015-01 (швейцарский шок 15.01.2015, крупное событие рынка) лежат вне общих окон девяти ног и в них не входят; в скользящих документах T-531 эти месяцы есть: в 2015-01 девять ног двигались в разные стороны (от +2.9 до -12.4 стандартных отклонений ряда из 141 месяца, ниже -2 одна нога из девяти). ОЦЕНКА читателя (круг 4, docs/reports/T585_reader_recount.txt; прибором не воспроизводится): с этими двумя месяцами по четырём скользящим стартам PR девяти ног 6.84-6.85 против 6.82, PR семи 5.85-5.86 против 5.82, то есть влияние мало.")
    w("")
    w("2. ЭФФЕКТИВНОЕ ЧИСЛО НЕЗАВИСИМЫХ ОКОН (таблицы T-531: %d ног, %d окон; соседние окна перекрываются на 88%%)" % (res["windows_legs"], res["windows_n"]))
    w("   автокорреляция годового отношения соседних окон по лагам 1-8: %s" % " ".join("%.2f" % r for r in res["rho_windows"]))
    w("   две меры (мера (б) - число блоков по 4.1 года, арифметика 15.9 / 4.1, не замер), и верхняя из них: (а) по автокорреляции с обрезкой на первом неположительном лаге (%d положительных лага) у ноги с %d окнами эффективно %.1f независимых ОТНОШЕНИЙ окон; (б) по перекрытию: непересекающихся блоков по 4.1 года на 15.9 года истории %.1f. Отношения окон отличаются друг от друга быстрее, чем перекрываются, потому что в окно попадает то одно, то другое событие рынка, но событий в корпусе около семи, а лет 15.9: меру (б) читать как число независимых блоков по 4.1 года, не лет." % (res["rho_positive_lags"], res["window_n_typical"], res["window_neff"], res["blocks_nominal"]))
    w("   та же мера (а) с общим средним вместо собственного (собственное смещает оценку вниз на 17-22 точках): %.1f независимых отношений окон; лаги общего среднего: %s" % (res["window_neff_global"], " ".join("%.2f" % r for r in res["rho_windows_global"])))
    w("")
    w("3. ПОЛОЖИТЕЛЬНЫЕ НАХОДКИ ПОСЛЕ ПОПРАВОК (p односторонние; 'сырое' - как в источнике; 'семья' = p x число проб x развилки подмножества; столбцы по множителю f: данные, 1, 1/2, 1/4)")
    w("   %-54s %-10s %12s  %5s %4s %4s  %9s %9s %9s %9s  %s" % ("находка", "единицы", "счёт", "f", "m", "ветв", "семья f=1", "семья f", "f=1/2", "f=1/4", "вердикт"))
    for r in res["rows"]:
        t = r["test"]
        if t == "sign":
            cnt = "%d-%d" % (r["w"], r["l"])
        elif t == "binom0":
            cnt = "%d из %d" % (r["k"], r["n"])
        elif t == "corr":
            cnt = "r %.3f n %d" % (r["r"], r["n"])
        elif t == "persist":
            cnt = "%d из %d" % (r["n"], r["n"])
        else:
            cnt = "1 из 14"
        if t == "pre":
            w("   %-54s %-10s %12s  %5s %4d %4d  %9s %9s %9s %9s  %s" % (r["label"][:54], r["unit"], cnt, "-", r["m"], r["fork"], "-", "-", "-", "-", r["verdict"]))
        else:
            w("   %-54s %-10s %12s  %5s %4d %4d  %9.4f %9.4f %9.4f %9.4f  %s" % (r["label"][:54], r["unit"], cnt, ("%.2f" % r["scale"]) if r["test"] != "persist" else "-", r["m"], r["fork"], r["p_fam_full"], r["p_fam_central"], r["p_fam_half"], r["p_fam_quarter"], r["verdict"]))
    w("   сырое p как в источнике и пересчитанное: " + "; ".join("%s %.4f%s" % (r["key"], r["p_raw"], (" (в источнике %.4f)" % r["p_reported"]) if r.get("p_reported") else "") for r in res["rows"] if r["test"] != "pre"))
    w("   Источники счётов:")
    for r in res["rows"]:
        w("     %-12s %s" % (r["key"], r["source"]))
    w("   Что говорит о находке её собственный источник (оговорка, не поправка):")
    for r in res["rows"]:
        if r["key"] in NOTES:
            w("     %-12s %s" % (r["key"], NOTES[r["key"]]))
    held = [r["key"] for r in res["rows"] if r["verdict"] == "ЗАВЕРЕНО"]
    part = [r["key"] for r in res["rows"] if r["verdict"].startswith(PARTIAL_PREFIX)]
    only_f1 = [r["key"] for r in res["rows"] if r["verdict"].startswith("заверено только")]
    w("   ЗАВЕРЕНО после поправки на зависимость и на число проб: %s" % (", ".join(held) or "ни одна"))
    w("   держатся ТОЛЬКО при центральном выборе, то есть НЕ заверены (число точек сетки в 3б): %s" % (", ".join(part) or "ни одна"))
    ties_row = [r for r in res["rows"] if r.get("tie_limit") is not None]
    for r in ties_row:
        w("   %s: ничьи засчитаны источником как победы (151 из 234 при знаке '>='): счёт держится, если ничьих среди 151 не больше %d" % (r["key"], r["tie_limit"]))
    w("   'не заверено' у рычагов значит 'при этой мощности заверить нельзя', а не 'опровергнуто': слово 'опровергнуто' требует знака против рычага, которого здесь нет")
    w("   заверено только без поправки на зависимость: %s" % (", ".join(only_f1) or "ни одна"))
    dec_ = [r for r in res["rows"] if r["test"] != "pre" and r.get("null", "coin") == "coin" and r["verdict_f1"] != r["verdict"]]
    w("   метка при f = 1 против метки при f данных: %s. Метка при f = 1 - НИЖНЯЯ граница p, а не конкурирующий вердикт: для одного счёта по ногам без f p занижено в 4-5 раз (моделирование независимого читателя, круг 5, знаки гауссовых величин с измеренной корреляцией: P(12 и более из 14 ног) = 0.025-0.036 против 0.0065 без f и 0.0190 с f данных); принята метка при f данных" % ("; ".join("%s - '%s' против '%s'" % (r["key"], r["verdict_f1"], r["verdict"]) for r in dec_) or "ни у одной строки"))
    for r in res["rows"]:
        if r["test"] == "sign" and r["unit"] == "ноги" and r.get("null", "coin") == "coin":
            n_l = r["w"] + r["l"]
            w("   %s, один счёт по ногам (%d из %d) с зависимостью, воспроизведено прибором (знаки гауссовых величин с одной общей причиной): p = %.4f при средней парной корреляции ног %.2f (девять ног) и %.4f при 0.10, против %.4f без f и %.4f с f данных" % (
                r["key"], r["w"], n_l, equicorr_sign_p(r["w"], n_l, max(res["rho9"], 0.0)), max(res["rho9"], 0.0), equicorr_sign_p(r["w"], n_l, 0.10), r["p_raw"], raw_p(r, r["scale"])))
    pers_ = [r["key"] for r in res["rows"] if r["test"] == "persist"]
    if pers_:
        w("   %s: нуль - точная перестановка меток между единицами; для обменных меток он верен при любой зависимости между единицами, поэтому множитель f к нему не применяется" % ", ".join(pers_))
    for r in res["rows"]:
        if r["test"] == "binom0":
            alt_ = dict(r, p0=0.5)
            w("   %s при монете p0 = 0.5 вместо %.2f (базовую долю выбрал сам прибор): семья f=1 %.4f, f данных %.4f, f=1/2 %.4f, f=1/4 %.4f; заверение при f данных держится до p0 = %.2f" % (
                r["key"], r["p0"], family_p(raw_p(alt_), alt_), family_p(raw_p(alt_, r["scale"]), alt_), family_p(raw_p(alt_, 0.5), alt_), family_p(raw_p(alt_, 0.25), alt_), p0_break_even(r, r["scale"])))
    w("")
    w("3б. УСТОЙЧИВОСТЬ К ЧИСЛУ РУК m И К ВЕТВЯМ ВЫБОРА ПОДМНОЖЕСТВА (сетка при f данных; число проб поиска зависит от того, где остановить счёт: пять рук T-514, семь с T-516, одиннадцать с T-522; ветвей четыре: все ячейки и три подмножества без одной эры; у %d находок сетка из одной точки - там сетка ничего не добавляет)" % sum(1 for r_ in res["rows"] if r_["test"] != "pre" and r_["grid_n"] == 1))
    w("   %-12s %-34s %6s %8s %9s %9s" % ("находка", "сетка (m x ветви)", "точек", "держится", "p мин", "p макс"))
    for r in res["rows"]:
        if r["test"] == "pre":
            continue
        ms = sorted(set(g_[0] for g_ in r["grid"]))
        ks = sorted(set(g_[1] for g_ in r["grid"]))
        nms = sorted(set(g_[2] for g_ in r["grid"]), reverse=True)
        alt_txt = (" x критерий %s" % "/".join(["все"] + [a_["label"] for a_ in r["alts"]])) if r.get("alts") else ""
        w("   %-12s %-34s %6d %8d %9.4f %9.4f" % (r["key"], "m %s x ветви %s%s%s" % ("/".join(str(x) for x in ms), "/".join(str(x) for x in ks), (" x n %s" % "/".join("%g" % x for x in nms)) if len(nms) > 1 else "", alt_txt), r["grid_n"], r["grid_held"], r["p_grid_min"], r["p_grid_max"]))
    w("")
    tl = table_level(res["rows"])
    w("3в. ВТОРОЙ СЛОЙ: ХОЛМ И БЕНДЖАМИНИ-ХОХБЕРГ ПО СУДИМЫМ СТРОКАМ ТАБЛИЦЫ (accept 2; на p 'семья f данных'; %d судимых строк, из них РАЗЛИЧНЫХ находок пять: шесть строк рычага - три руки на двух подмножествах, руки коррелируют 0.64-0.90, 'вне выборки' - подмножество 'всех ячеек'; поверх поправки каждой строки на её собственный поиск, то есть строже, чем нужно одной находке)" % tl["n"])
    w("   %-12s %12s %10s %10s  %s" % ("находка", "p семья", "Холм", "БХ", "держится при 0.05 (Холм / БХ)"))
    for r in res["rows"]:
        if r.get("p_holm") is not None:
            w("   %-12s %12.4f %10.4f %10.4f  %s / %s" % (r["key"], r["p_fam_central"], r["p_holm"], r["p_bh"], "да" if r["p_holm"] < ALPHA else "нет", "да" if r["p_bh"] < ALPHA else "нет"))
    w("   по Холму держатся: %s; по БХ держатся: %s" % (", ".join(tl["holm"]) or "ни одна", ", ".join(tl["bh"]) or "ни одна"))
    fam_ = [(table_layer(res["rows"], fk_), lab_) for fk_, lab_ in FAMILIES]
    w("   то же при трёх определениях семейства (при m >= 5 БХ зависит от определения семейства, Холм нет):")
    for fl_, lab_ in fam_:
        w("      %-62s Холм: %-22s БХ: %s" % (lab_ % fl_["m"], ", ".join(fl_["holm"]) or "ни одна", ", ".join(fl_["bh"]) or "ни одна"))
    w("")
    w("4. КОНТРОЛЬ: СЕМЬИ СЛУЧАЙНЫХ РЫЧАГОВ (каждая ячейка - симметричная монета, 30% ничьих; доля семей, где хотя бы одна рука ниже 0.05)")
    for c in res["control"]:
        w("   рук %2d, ячеек %d, семей %d: сырой счёт %.3f, после поправки %.3f %s" % (c["m"], c["n_cells"], c["reps"], c["raw"], c["corrected"], "(руки здесь независимы; настоящие cap, cap2, cap3 по расчёту читателя коррелируют 0.64-0.90, эффективных рук около 5 из 7)" if c["m"] == TOURNEY_ARMS else "(руки здесь независимы)"))
    w("   то же с НОГАМИ, ДЕЛЯЩИМИ СОБЫТИЯ ЭРЫ (знак ячейки - знак гауссовой величины с корреляцией ног; 3 эры x 7 ног, берутся первые 20 ячеек, 30% ничьих; рук 7): доля семей хотя бы с одной рукой ниже 0.05")
    w("   %-34s %8s %8s %12s %22s" % ("корреляция ног", "семей", "сырой", "Бонферрони", "Бонферрони с f = %.2f" % res["fac"]["t7"]))
    for c in res["control_corr"]:
        w("   %-34s %8d %8.3f %12.3f %12.3f (f = %.2f)" % (c["label"], c["reps"], c["raw"], c["bonferroni"], c["scaled"], c["scale"]))
    w("   при измеренной корреляции одной поправки Бонферрони хватает для 5% у СЕМЕЙСТВА из семи рук лучшей руки (строка 'измеренная'; ничьи и малое n делают знаковый критерий консервативным); для ОДНОГО счёта по ногам без f p занижено (раздел 3), поэтому f принят; ни убивающее условие, ни предсказание (в) не используют строки с корреляцией ног")
    w("")
    w("5. МОЩНОСТЬ ТУРНИРА: наименьшее число побед, которое после поправки на число рук заверяет руку, и истинная доля побед, при которой рука заверяется с вероятностью 80%")
    for p in res["power"]:
        if p["k_min"] <= p["n"]:
            w("   ячеек без ничьих %2d, рук %2d: нужно побед %2d из %2d (%.0f%%); при истинной доле побед %.2f заверение с вероятностью 80%%" % (p["n"], p["m"], p["k_min"], p["n"], 100.0 * p["k_min"] / p["n"], p["rate80"]))
        else:
            w("   ячеек без ничьих %2d, рук %2d: заверить нельзя даже при полной победе" % (p["n"], p["m"]))
    w("   Первые четыре строки - учебные случаи турнира из N ячеек БЕЗ ничьих; настоящих таких турниров не было. Ячейки с ничьей ничего не решают: решающих ячеек у рук столько, сколько побед и поражений вместе. С эффективным числом единиц (f = %.2f) заверить руку при 7 руках (вне выборки ещё и при 2 ветвях выбора: 14 проверок) можно только так:" % res["fac"]["t7"])
    for key_, n_dec, n_eff, need in decisive_hurdles(res["rows"], res["fac"]["t7"]):
        w("      %-9s решающих ячеек %2d, эффективных %2d, %s" % (key_, n_dec, n_eff, ("нужно побед %d из %d" % (need, n_eff)) if need <= n_eff else "заверить нельзя даже при победе во всех"))
    w("")
    w("6. ПРОВЕРКА ПРЕДСКАЗАНИЯ predict_1011o (записано ДО пересчёта, docs/tasks.yaml T-585)")
    jp = judge_prediction(res)
    verdict_word = lambda ok: "СБЫЛОСЬ" if ok else "МИМО"
    w("   (а) ЗАПИСАНО: 'после поправки ни одна из зацепок не держит уровень 5%, кроме порядка пола между эпохами и связи тикер - фатальность'. Связь тикер - фатальность (T-380.1: p 0.0050 на четырёх перестановочных нулях, нуль оспорен, ДОЛГ T-380) в таблице НЕ стоит и прибором не судится.")
    ex_h = [sorted(set(fl_["holm"]) - {"floor_order"}) for fl_, _l in fam_]
    ex_b = [sorted(set(fl_["bh"]) - {"floor_order"}) for fl_, _l in fam_]
    w("       чтение по поиску (поправка на число проб своего поиска; строка, проходящая 5%% при центральном выборе, но не во всей сетке, считается прошедшей): %s - %s; не судятся: %s" % (
        ", ".join(jp["held"]) or "ни одна", "СБЫЛОСЬ" if jp["a"] else "МИМО (лишние: %s)" % ", ".join(jp["extra"]),
        ", ".join(r["key"] for r in res["rows"] if r["verdict"].startswith("нуль не монета") or r["verdict"].startswith("объяснено механизмом")) or "никто"))
    w("       чтение по таблице, Холм (m = %s): держатся %s - %s" % (" / ".join(str(fl_["m"]) for fl_, _l in fam_), " / ".join(", ".join(fl_["holm"]) or "ни одна" for fl_, _l in fam_), "СБЫЛОСЬ при каждом m" if not any(ex_h) else "МИМО (лишние по m: %s)" % " / ".join(", ".join(x) or "нет" for x in ex_h)))
    w("       чтение по таблице, БХ (m = %s): держатся %s - %s" % (" / ".join(str(fl_["m"]) for fl_, _l in fam_), " / ".join(", ".join(fl_["bh"]) or "ни одна" for fl_, _l in fam_), "СБЫЛОСЬ при каждом m" if not any(ex_b) else "МИМО при m = %s (лишние: %s)" % (", ".join(str(fl_["m"]) for (fl_, _l), x in zip(fam_, ex_b) if x), "; ".join("m = %d: %s" % (fl_["m"], ", ".join(x)) for (fl_, _l), x in zip(fam_, ex_b) if x))))
    w("       ЗАГОЛОВОК (чтение по Холму; БХ показывает свою зависимость от определения семейства): порядок пола %s; лишних по Холму %s, по БХ %s, по поиску %d (%s). Промах называется числом: Холм %s, БХ %s, поиск %d" % (
        "держится при каждом чтении" if ("floor_order" in jp["held"] and all("floor_order" in fl_["holm"] and "floor_order" in fl_["bh"] for fl_, _l in fam_)) else "держится НЕ при каждом чтении",
        "/".join(str(len(x)) for x in ex_h), "/".join(str(len(x)) for x in ex_b), len(jp["extra"]), ", ".join(jp["extra"]) or "нет",
        "/".join("%d при m = %d" % (len(x), fl_["m"]) for (fl_, _l), x in zip(fam_, ex_h)), "/".join("%d при m = %d" % (len(x), fl_["m"]) for (fl_, _l), x in zip(fam_, ex_b)), len(jp["extra"])))
    w("   ДОЛГ T-582: счёты рычага посчитаны с расписанием, видевшим час вперёд (FINDINGS T-582.1, реестр допущений C12); пересчёт на статичных и причинных руках идёт, счёт может смениться в третий раз")
    w("   ДОЛГ T-590: слабая сторона пары (weak_side) считана на прогонах со свопом по нынешней спецификации счёта во всех трёх эпохах; постоянство могло быть задано самим свопом, не рынком; лечит таблица слабых сторон без свопа")
    w("   weak_side: две точки сетки - не два выбора одного теста. Семь пар - описание, сделанное после результатов; четыре якоря (NZDUSD, EURCAD, GBPCAD, NZDCHF) - единственный тест, записанный до счёта, и он НЕ заверяет (0.0625, семейное 0.125); T-508 (а) для якорей оценено ПРОМАХ, потому что сторона пола тоже постоянна у 4 из 4")
    w("   (б) независимых ног 3-5: PR девяти %.2f, семи %.2f - %s; независимых окон 3-4: по перекрытию %.1f (арифметика 15.9 / 4.1, не замер) - не судится, по автокорреляции %.1f - %s" % (
        res["pr9"], res["pr7"], verdict_word(jp["legs"]), res["blocks_nominal"], res["window_neff"], verdict_word(jp["neff"])))
    w("   (в) контроль на случайных рычагах даёт после поправки не более 5%%: %s - %s" % (
        ", ".join("%.3f" % c["corrected"] for c in res["control"]), verdict_word(jp["control"])))
    w("   убивающее условие (контроль после поправки выше 10%%): %s" % ("сработало - прибор негоден" if jp["kill"] else "не сработало"))
    return "\n".join(L) + "\n"


# --- the self-test -------------------------------------------------------------------------------

def _st_wednesday(y: int, m: int, day: int) -> float:
    """Epoch (UTC) of 12:00 on the last Wednesday on or before `day` of the month: a live hour."""
    import calendar
    d = day
    while calendar.weekday(y, m, d) != 2:
        d -= 1
    return float(calendar.timegm((y, m, d, 12, 0, 0)))


def _st_synthetic_doc(months_profit: dict[str, float], floats: dict[str, float], none_after: tuple = (), zero_after: tuple = ()) -> dict:
    """A document with cycles closed in given months and floating values at the last live hour (a Wednesday) of given
    months; a month in none_after gets a closed hour with no curve value (None) AFTER its last real hour, a month in
    zero_after gets closed hours (Saturday, Sunday) that hold a floating ZERO, as the older documents do."""
    cyc = []
    for mk, pr in months_profit.items():
        cyc.append({"closed": True, "close_time": mk + "-15T12:00:00.000000000", "profit": pr})
    cyc.append({"closed": False, "close_time": "2099-01-01T00:00:00", "profit": -999.0})
    hours = []
    for mk, fl in floats.items():
        y, m = int(mk[:4]), int(mk[5:7])
        e1 = _st_wednesday(y, m, 10)
        e2 = _st_wednesday(y, m, 20)
        hours.append([e1, 999.0, 0.0])
        hours.append([e2, fl, 0.0])
        if mk in none_after:
            hours.append([e2 + 5 * 86400.0, None, 0.0])
        if mk in zero_after:
            hours.append([e2 + 3 * 86400.0, 0.0, 0.0])
            hours.append([e2 + 4 * 86400.0, 0.0, 0.0])
    return {"cycles_raw": cyc, "leg": {"hours": hours}}


# golden values of simulate_control(7, 20, 0.3, 300, 1): the stream of random numbers and the counting
_GOLD_RAW = 61 / 300
_GOLD_CORR = 10 / 300


def _st_pattern(period: int, n: int) -> list[float]:
    """+1/-1 square wave with the given period over n months (the patterns of 2, 4 and 8 are nearly orthogonal)."""
    half = period // 2
    return [1.0 if (i // half) % 2 == 0 else -1.0 for i in range(n)]


def _st_write_hist(tmp: str, groups: list[int]) -> None:
    """History documents for the nine legs: leg i follows the monthly pattern of period 2, 4 or 8 chosen by groups[i];
    even legs sit in common/ for both windows, odd legs in the main directory (both lookup branches are used)."""
    early = months_between(*EARLY_MONTHS)
    mid = months_between(*MID_MONTHS)
    allm = early + mid
    for i, leg in enumerate(LEGS9):
        pat = _st_pattern(groups[i], len(allm))
        prof_e = {m: pat[j] for j, m in enumerate(early)}
        prof_m = {m: pat[len(early) + j] for j, m in enumerate(mid)}
        fl_e = {m: 0.0 for m in months_between("2010-05", "2015-02")}
        fl_m = {m: 0.0 for m in months_between("2015-01", "2022-05")}
        docs = [(EARLY_DOCS[0] if i % 2 == 0 else EARLY_DOCS[1], _st_synthetic_doc(prof_e, fl_e)),
                (MID_DOCS[0] if i % 2 == 0 else MID_DOCS[1], _st_synthetic_doc(prof_m, fl_m))]
        for pat_name, doc in docs:
            path = os.path.join(tmp, (pat_name % leg) + ".json.gz")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with gzip.open(path, "wb") as fh:
                fh.write(json.dumps(doc).encode("utf-8"))


def _st_t531_text() -> str:
    """A T-531-shaped report: nine legs with 20 windows each, the ratio a slow sine with a leg-specific phase."""
    out = ["T-531 заголовок", "ПРОИСХОЖДЕНИЕ: x", ""]
    for i, leg in enumerate(LEGS9):
        out.append("%s: окон 20 из 20 спланированных; пол: медиана 1" % leg)
        out.append("   старт      конец           доход        пол      год  сделок  события в окне")
        for k in range(20):
            start = "%04d-%02d-20" % (2009 + k // 2, 1 if k % 2 else 7)
            r = 0.3 + 0.2 * math.sin(2.0 * math.pi * (k + i) / 12.0)
            out.append("   %s 2013-08-25      25281      19512 %8.2f    1745  -" % (start, r))
        out.append("")
    out.append("ПОРТФЕЛЬ ДЕВЯТИ НОГ: стартов 16; пол: медиана 1")
    return "\n".join(out)


def np_random_default(seed: int):
    import numpy as np
    return np.random.default_rng(seed)


def np_percentile(vals, q):
    import numpy as np
    return np.percentile(vals, q)


def np_close(a, b, tol: float = 1e-12) -> bool:
    import numpy as np
    return bool(np.allclose(np.asarray(a, dtype=float), np.asarray(b, dtype=float), rtol=0.0, atol=tol))


def supersession_paths(root: str) -> list:
    """The documents the supersession scan reads: the fresh findings and the archive of the tree at `root`."""
    return [os.path.join(root, "docs", "FINDINGS.md")] + sorted(glob.glob(os.path.join(root, "docs", "findings_archive", "*.md")))


def uncited_supersessions(cited, paths) -> list:
    """(cited id, its superseders) for every cited finding that a later finding in `paths` supersedes while none of
    the superseders is cited either; a path that does not exist is skipped (a copy of the tree may lack the docs). Blind to
    findings without the machine header (T-152, T-435 and T-207 predate it)."""
    import re
    sup = {}
    for pth_ in paths:
        if not os.path.exists(pth_):
            continue
        with io.open(pth_, encoding="utf-8") as fh:
            for mm_ in re.finditer(r"<!-- f: id=([^;]+);[^>]*?supersedes=([^;]*);", fh.read()):
                for old_ in [x.strip() for x in mm_.group(2).split(",") if x.strip()]:
                    sup.setdefault(old_, set()).add(mm_.group(1).strip())
    return sorted((c_, sorted(s_)) for c_, s_ in sup.items() if c_ in cited and not (s_ & cited))


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    # exact tails against hand-counted binomial sums and against the numbers the sources print
    check(abs(sign_p(11, 3) - 470 / 16384) < 1e-15, "sign_p(11,3)")
    check(abs(sign_p(9, 1) - 11 / 1024) < 1e-15, "sign_p(9,1)")
    check(abs(sign_p(12, 2) - 106 / 16384) < 1e-15, "sign_p(12,2)")
    check(sign_p(0, 0) == 1.0 and sign_p(0, 5) == 1.0 and abs(sign_p(5, 0) - 1 / 32) < 1e-15, "sign_p edges")
    check(abs(sign_p(14, 0) - 2.0 ** -14) < 1e-18, "sign_p(14,0)")
    # the continuous tail equals the exact tail at integers and is monotone in the scale
    for w_, l_ in ((11, 3), (9, 1), (13, 3), (12, 7), (151, 83), (14, 0)):
        check(abs(tail_beta(w_, w_ + l_, 0.5) - sign_p(w_, l_)) < 1e-9, "tail_beta != sign_p at %d,%d" % (w_, l_))
    check(abs(tail_beta(21, 24, 0.05) - sum(math.comb(24, j) * 0.05 ** j * 0.95 ** (24 - j) for j in range(21, 25))) < 1e-15, "tail_beta binom0")
    f0 = FINDINGS[0]
    ps = [raw_p(f0, s) for s in (1.0, 0.75, 0.5, 0.25)]
    check(ps[0] < ps[1] < ps[2] < ps[3], "p must grow when the effective n shrinks: %r" % ps)
    check(raw_p(f0, 0.25) < 1.0, "a scaled p below 1 for 11-3")
    check(tail_beta(0.0, 5.0) == 1.0 and tail_beta(6.0, 5.0) == 0.0, "tail_beta edges")
    # correlation: r = 0.5 over 28 points, one-sided exact t test with 26 degrees of freedom
    from scipy.stats import t as student
    ref_t = float(student.sf(0.5 * math.sqrt(26.0 / 0.75), 26))
    check(abs(corr_p(0.5, 28) - ref_t) < 1e-12 and 0.0030 < ref_t < 0.0037, "corr_p(0.5,28) = %r vs %r" % (corr_p(0.5, 28), ref_t))
    check(corr_p(0.5, 3) == 1.0 and corr_p(0.5, 2.0) == 1.0 and corr_p(1.0, 10) == 0.0 and corr_p(1.0, 3) == 1.0, "corr_p with n <= 3 is 1, a perfect correlation over more points is 0")
    check(abs(corr_p(0.5, 4) - 0.25) < 1e-9, "closed form at two degrees of freedom: p = (1 - t / sqrt(2 + t^2)) / 2 = 0.25 at r = 0.5, n = 4: %r" % corr_p(0.5, 4))
    check(corr_p(0.4, 30) > corr_p(0.5, 30) > corr_p(0.6, 30) and corr_p(0.5, 20) > corr_p(0.5, 30), "corr_p falls with r and with n")
    check(1e-5 < corr_p(0.568, 46) < 1e-4, "the weakest depth of T-409: %r" % corr_p(0.568, 46))
    # the sources' printed p are reproduced by the counts
    for f in FINDINGS:
        if f.get("p_reported"):
            check(abs(raw_p(f) - f["p_reported"]) < 6e-4, "%s: computed %.4f vs printed %.4f" % (f["key"], raw_p(f), f["p_reported"]))
    # the power numbers pinned by hand: 16 of 20 certifies at 0.05/7, 15 does not
    check(min_wins(20, ALPHA / 7) == 16, "min_wins(20, 0.05/7) = %r" % min_wins(20, ALPHA / 7))
    check(sign_p(16, 4) <= ALPHA / 7 < sign_p(15, 5), "the boundary of 16 wins")
    check(min_wins(3, 0.01) == 4, "an impossible certification returns n + 1")
    check(abs(power_at(10, 6, 0.5) - 386 / 1024) < 1e-12, "power_at(10,6,0.5)")
    check(power_at(10, 11, 0.9) == 0.0 and abs(power_at(5, 0, 0.3) - 1.0) < 1e-12, "power_at edges")
    r80 = rate_for_power(20, 16)
    check(0.78 <= r80 <= 0.86 and power_at(20, 16, r80) >= 0.8 > power_at(20, 16, r80 - 0.005), "rate_for_power(20,16) = %r" % r80)
    # participation ratio: identity, all ones, two perfectly correlated blocks
    ident = [[1.0 if i == j else 0.0 for j in range(6)] for i in range(6)]
    ones = [[1.0] * 6 for _ in range(6)]
    blocks = [[1.0 if (i // 3) == (j // 3) else 0.0 for j in range(6)] for i in range(6)]
    check(abs(participation_ratio(ident) - 6.0) < 1e-9, "PR identity")
    check(abs(participation_ratio(ones) - 1.0) < 1e-9, "PR all ones")
    check(abs(participation_ratio(blocks) - 2.0) < 1e-9, "PR two blocks")
    check(abs(mean_pairwise(ones) - 1.0) < 1e-12 and abs(mean_pairwise(ident)) < 1e-12 and abs(mean_pairwise([[1.0]])) < 1e-12, "mean_pairwise")
    cm = corr_matrix([[1.0, 2.0, 3.0, 4.0], [2.0, 4.0, 6.0, 8.0], [4.0, 3.0, 2.0, 1.0]])
    check(abs(cm[0][1] - 1.0) < 1e-12 and abs(cm[0][2] + 1.0) < 1e-12 and abs(cm[2][2] - 1.0) < 1e-12, "corr_matrix")
    # months
    check(months_between("2010-11", "2011-02") == ["2010-11", "2010-12", "2011-01", "2011-02"], "months_between across a year")
    check(months_between("2012-03", "2012-03") == ["2012-03"], "months_between single")
    check(month_key(1421712000) == "2015-01" and month_key(1653087600) == "2022-05", "month_key")
    # monthly changes on a synthetic document: realized by close month plus the floating at the month end
    doc = _st_synthetic_doc({"2020-01": 10.0, "2020-02": 5.0, "2020-03": 1.0}, {"2020-01": -3.0, "2020-02": -8.0, "2020-03": -2.0, "2020-04": 0.0},
                         none_after=("2020-03",))
    # equity: Jan 10-3=7 (seed), Feb 15-8=7 -> 0, Mar 16-2=14 -> +7 (the closed hour after March 20 must not turn
    # March's floating result into zero), Apr (last, partial) dropped
    mc = monthly_changes(doc)
    check(sorted(mc) == ["2020-02", "2020-03"], "monthly_changes keys %r" % sorted(mc))
    check(abs(mc["2020-02"] - 0.0) < 1e-9 and abs(mc["2020-03"] - 7.0) < 1e-9, "monthly_changes values %r" % mc)
    # the T-531 parser on a hand-written text
    txt = "\n".join([
        "T-531 заголовок", "ПРОИСХОЖДЕНИЕ: x", "",
        "USDJPY: окон 3 из 3 спланированных; пол: медиана 1",
        "   старт      конец           доход        пол      год  сделок  события в окне",
        "   2009-07-20 2013-08-25      25281      19512     0.32    1745  2011-08 евро-кризис",
        "   2010-01-20 2014-02-25      19693      20164     0.24    1421  -",
        "   2010-07-20 2014-08-25      14306      21200    -0.16    1132  -",
        "", "NZDCHF: окон 2 из 2 спланированных; пол: медиана 2",
        "   старт      конец           доход        пол      год  сделок  события в окне",
        "   2009-07-20 2013-08-25      1          2         0.50    3  -",
        "   2010-01-20 2014-02-25      1          2         0.10    3  -",
        "", "ПОРТФЕЛЬ ДЕВЯТИ НОГ: стартов 16; пол: x",
    ])
    pw = parse_t531(txt)
    check(list(pw) == ["USDJPY", "NZDCHF"], "parse legs %r" % list(pw))
    check(pw["USDJPY"] == [("2009-07-20", 0.32), ("2010-01-20", 0.24), ("2010-07-20", -0.16)], "parse USDJPY %r" % pw.get("USDJPY"))
    check(pw["NZDCHF"] == [("2009-07-20", 0.5), ("2010-01-20", 0.1)], "parse NZDCHF")
    if os.path.exists(T531):
        with io.open(T531, encoding="utf-8") as fh:
            real = parse_t531(fh.read())
        check(sorted(real) == sorted(LEGS9), "T-531 legs %r" % sorted(real))
        check(all(15 <= len(v) <= 25 for v in real.values()), "T-531 window counts %r" % {k: len(v) for k, v in real.items()})
        check(all(-1.0 < r < 2.0 for v in real.values() for _s, r in v), "T-531 ratios out of range")
    # autocorrelation and the effective number of windows: white noise, AR(1) 0.5 and 0.9
    rng = random.Random(7)
    white = [rng.gauss(0, 1) for _ in range(400)]
    rw = pooled_autocorr([white], 8)
    check(all(abs(r) < 0.2 for r in rw), "white-noise autocorrelation %r" % rw)
    check(window_neff(400, rw) > 300, "white noise keeps most of its points: %.1f" % window_neff(400, rw))
    def ar1(rho_, n_):
        x, out_ = 0.0, []
        for _ in range(n_):
            x = rho_ * x + rng.gauss(0, 1)
            out_.append(x)
        return out_
    a5 = pooled_autocorr([ar1(0.5, 4000)], 8)
    check(0.4 < a5[0] < 0.6 and 0.15 < a5[1] < 0.35, "AR(1) 0.5 lags %r" % a5[:2])
    ne5 = window_neff(4000, a5)
    check(1100 < ne5 < 1700, "AR(1) 0.5: n_eff %.0f vs theory 1333" % ne5)
    a9 = pooled_autocorr([ar1(0.9, 4000)], 8)
    check(a9[0] > 0.85, "AR(1) 0.9 lag 1 %r" % a9[0])
    check(window_neff(30, a9) < window_neff(30, a5) < window_neff(30, rw) <= 30.0, "n_eff must fall with the autocorrelation")
    check(window_neff(2, [0.9, 0.9]) >= 1.0 and window_neff(10, [-0.9] * 8) <= 10.0, "n_eff stays within [1, n]")
    check(window_neff(20, [0.5, -0.5, 0.5, 0.5]) == window_neff(20, [0.5]) and window_neff(20, [0.5]) < 20.0, "the sum stops at the first non-positive lag")
    check(window_neff(20, [0.0, 0.9]) == 20.0 and abs(window_neff(20, [0.5]) - 20 / (1 + 2 * 0.95 * 0.5)) < 1e-12, "n_eff formula on one lag")
    check(pooled_autocorr([[1.0, 1.0, 1.0]], 2) == [0.0, 0.0], "a constant series has no autocorrelation")
    # judgement of findings with a fixed factor: the verdict boundaries are strict
    check(verdict(0.049, 0.01, "sign") == "ЗАВЕРЕНО" and verdict(0.05, 0.01, "sign") == "заверено только без поправки на зависимость", "verdict at the 0.05 boundary")
    check(verdict(0.5, 0.05, "sign") == "не заверено" and verdict(float("nan"), float("nan"), "pre") == "поправка уже в источнике", "verdict not held / pre")
    check(family_p(0.02, dict(m=7, fork=2)) == min(1.0, 0.02 * 14) and family_p(0.5, dict(m=7, fork=2)) == 1.0, "family_p")
    rows = judge_findings({"t7": 0.5, "all": 1.0})
    keys = [r["key"] for r in rows]
    check(keys == [f["key"] for f in FINDINGS], "rows keep the order of the findings")
    byk = {r["key"]: r for r in rows}
    check(byk["cap1_all"]["scale"] == 0.5 and byk["deep_exit"]["scale"] == 1.0 and abs(byk["swap_sign"]["scale"] - 9.0 / 14.0) < 1e-12, "legs factor is chosen by the leg set, or fixed")
    check(abs(byk["cap1_all"]["p_fam_full"] - min(1.0, sign_p(9, 3) * 7)) < 1e-12, "cap1_all family p at f = 1")
    check(abs(byk["cap1_oos"]["p_fam_full"] - min(1.0, sign_p(7, 1) * 7 * 2)) < 1e-12, "cap1_oos: the central number of forks is two (the grid goes to four), seven arms")
    check(byk["cap1_all"]["p_fam_central"] > byk["cap1_all"]["p_fam_full"], "the dependence correction raises p")
    check(byk["vol_cluster"]["verdict"] == "поправка уже в источнике", "the precorrected finding is not recomputed")
    check(byk["swap_sign"]["p_fam_full"] < 1e-3, "14 of 14 survives three tests at f = 1")
    check(rows[0]["p_fam_quarter"] >= rows[0]["p_fam_half"] >= rows[0]["p_fam_central"], "columns grow with the dependence")
    # the control: the raw share is large, the corrected one near 5%
    c7 = simulate_control(7, 20, 0.3, 3000, 585)
    check(c7["raw"] > 0.12, "raw false-positive share of 7 arms %.3f" % c7["raw"])
    check(c7["corrected"] <= 0.065, "corrected false-positive share of 7 arms %.3f" % c7["corrected"])
    check(simulate_control(7, 20, 0.3, 200, 1) == simulate_control(7, 20, 0.3, 200, 1), "the control is deterministic for a seed")
    check(simulate_control(7, 20, 0.3, 200, 1) != simulate_control(7, 20, 0.3, 200, 2), "the seed matters")
    # rendering on a synthetic result
    res = dict(months=141, pr9=3.6, pr7=3.0, pr9_ci=(3.0, 4.2), pr7_ci=(2.5, 3.5), rho9=0.4, rho7=0.41, corr9=[[1.0] * 9 for _ in range(9)], pr9_early=3.0, pr9_mid=4.0,
               fac={"all": 0.4, "t7": 0.43}, windows_legs=9, windows_n=168, rho_windows=[0.57] * 8, window_n_typical=19,
               window_neff=5.0, rho_positive_lags=3, blocks_nominal=3.9, rows=rows, control=[c7],
               window_neff_global=4.5, rho_windows_global=[0.6] * 8,
               control_corr=[dict(label="измеренная корреляция семи ног", m=7, n_cells=20, reps=100, scale=0.5, raw=0.2, bonferroni=0.03, scaled=0.02)],
               power=[dict(n=20, m=7, k_min=16, rate80=0.82), dict(n=3, m=7, k_min=4, rate80=1.0)])
    text = render(res)
    check("ПРОИСХОЖДЕНИЕ:" in text.split("\n")[1], "the report names its provenance on the second line")
    check(all(f["key"] in text for f in FINDINGS) and sum(1 for r in rows if r["label"][:44] in text) == len(rows), "every finding appears in the report")
    check("заверить нельзя" in text and "нужно побед 16 из 20 (80%)" in text, "the power block renders both cases")
    check("ЗАВЕРЕНО после поправки" in text and "рук  7, ячеек 20" in text, "the verdict and control blocks render")
    check("6. ПРОВЕРКА ПРЕДСКАЗАНИЯ" in text and "(в) контроль" in text and "нужно побед" in text, "the prediction block and the decisive-cells lines render")
    check(all(k in NOTES for k in ("cap1_all", "swap_sign", "floor_order")) and set(NOTES) <= {f["key"] for f in FINDINGS}, "every note belongs to a finding")
    check(positive_lags([0.5, 0.2, 0.0, 0.4]) == 2 and positive_lags([-0.1, 0.5]) == 0 and positive_lags([0.3, 0.2]) == 2, "positive_lags")
    # ---- boundaries of the tails and of the helpers (each pins a branch the totals above do not reach) ----
    check(sign_p(1, 0) == 0.5 and sign_p(0, 1) == 1.0 and sign_p(5, 0) == 1 / 32, "sign_p on one cell")
    check(abs(tail_beta(3.0, 5.0) - sum(math.comb(5, j) for j in range(3, 6)) / 32) < 1e-12, "tail_beta default baseline is 1/2")
    check(abs(tail_beta(1.0, 5.0) - (1 - 1 / 32)) < 1e-12, "tail_beta(1, n) is below 1")
    check(0.24 < corr_p(0.5, 4) < 0.26, "corr_p with 4 points is a proper p: %r" % corr_p(0.5, 4))
    check(min_wins(4, 1 / 16) == 4 and min_wins(4, 1.0) == 0, "min_wins at an equal p and at alpha 1")
    from scipy.stats import binom
    check(abs(power_at(10, 6, 0.7) - float(binom.sf(5, 10, 0.7))) < 1e-12, "power_at against scipy")
    check(rate_for_power(1, 1, 0.5) == 0.5 and rate_for_power(5, 6) == 1.0, "rate_for_power at an equal power and when unreachable")
    check(abs(participation_ratio([[1.0, 0.8], [0.2, 1.0]]) - 1.6) < 1e-9 and participation_ratio([[0.0, 0.0], [0.0, 0.0]]) == 1.0, "PR symmetrizes and survives a zero matrix")
    check(abs(mean_pairwise([[1, 0.1, 0.2], [0.1, 1, 0.3], [0.2, 0.3, 1]]) - 0.2) < 1e-12, "mean_pairwise takes every pair once")
    check(pooled_autocorr([[-1.0, 1.0, -1.0, 1.0]], 3) == [-0.75, 0.5, -0.25], "pooled_autocorr by hand")
    check(pooled_autocorr([[1.0, 3.0, 2.0]], 2) == [-0.5, 0.0], "a series of three points counts")
    check(pooled_autocorr([[1.0, 2.0]], 2) == [0.0, 0.0], "a series of two points does not")
    check(abs(pooled_autocorr([[-1.0, 1.0, -1.0, 1.0], [1.0, 2.0, 3.0]], 2)[0] - (-3.0 + 0.0) / 6.0) < 1e-12 and abs(pooled_autocorr([[-1.0, 1.0, -1.0, 1.0], [1.0, 2.0, 3.0]], 2)[1] - 1.0 / 6.0) < 1e-12, "pooling adds numerators and denominators")
    check(abs(window_neff(2, [0.5, 0.5]) - 2 / 1.5) < 1e-12, "lags at or beyond n are ignored")
    check(window_neff(20, [0.5, 0.0, 0.5]) == window_neff(20, [0.5]), "a zero lag ends the sum")
    # a monthly series with two cycles in one month and a month without cycles
    d2 = _st_synthetic_doc({"2020-01": 10.0, "2020-03": 1.0}, {"2020-01": 0.0, "2020-02": 0.0, "2020-03": 0.0, "2020-04": 0.0})
    d2["cycles_raw"].append({"closed": True, "close_time": "2020-03-20T00:00:00", "profit": 2.0})
    mc2 = monthly_changes(d2)
    check(abs(mc2["2020-02"]) < 1e-12 and abs(mc2["2020-03"] - 3.0) < 1e-12, "cycles of one month add up, an empty month adds nothing: %r" % mc2)
    # the parser ignores what is not a leg table
    odd = "\n".join(["AUDCAD: окон 2 из 2", "   2009-07-20 2013-08-25 1 2 0.40 3 -", "   2010-01-20 2014-02-25 1 2 0.60 3 -", "   2010-07-20 2014-08-25 1 2 0.70",
                      "   2010-07-20x2014-08-25 1 2 0.80 3 -", "   2010-07-20 2014-08-25 1 2 abc 3 -", "   2010-07-20 2014x08-25 1 2 0.90 3 -", "",
                      "EURCA: окон 2", "   2009-07-20 2013-08-25 1 2 0.10 3 -", "eurcad: окон 2", "   2009-07-20 2013-08-25 1 2 0.10 3 -", "EURCAD окон 2", "   2009-07-20 2013-08-25 1 2 0.10 3 -"])
    check(parse_t531(odd) == {"AUDCAD": [("2009-07-20", 0.4), ("2010-01-20", 0.6)]}, "odd lines are ignored: %r" % (parse_t531(odd),))
    # raw_p on every branch and scale, against independent formulas
    fs = {f["key"]: f for f in FINDINGS}
    check(abs(raw_p(fs["cap1_all"], 0.5) - tail_beta(4.5, 6.0, 0.5)) < 1e-12 and 0.0 < raw_p(fs["cap1_all"], 0.5) < 1.0, "sign p with the counts scaled to 4.5 of 6")
    check(raw_p(dict(test="sign", w=0, l=0), 0.5) == 1.0 and raw_p(dict(test="sign", w=0, l=0), 1.0) == 1.0, "no counts, p = 1")
    check(abs(raw_p(fs["floor_order"]) - float(binom.sf(20, 24, 0.05))) < 1e-12, "binom0 exact against scipy")
    check(abs(raw_p(fs["floor_order"], 0.5) - tail_beta(10.5, 12.0, 0.05)) < 1e-12, "binom0 scaled")
    check(abs(raw_p(fs["reach_D"]) - float(student.sf(0.581 * math.sqrt(17.0 / (1 - 0.581 ** 2)), 17))) < 1e-12, "corr exact")
    check(abs(raw_p(fs["reach_D"], 0.5) - float(student.sf(0.581 * math.sqrt(7.5 / (1 - 0.581 ** 2)), 7.5))) < 1e-12, "corr scaled")
    check(math.isnan(raw_p(fs["vol_cluster"])), "a precorrected finding has no raw p")
    jr = {r["key"]: r for r in judge_findings({"t7": 0.4, "all": 0.5})}
    check(abs(jr["cap1_all"]["p_fam_quarter"] - min(1.0, raw_p(fs["cap1_all"], 0.25) * 7)) < 1e-12 and abs(jr["cap1_all"]["p_fam_half"] - min(1.0, raw_p(fs["cap1_all"], 0.5) * 7)) < 1e-12, "columns for f = 1/2 and 1/4")
    check(abs(jr["cap1_all"]["p_fam_central"] - min(1.0, raw_p(fs["cap1_all"], 0.4) * 7)) < 1e-12 and abs(jr["deep_exit"]["p_fam_central"] - min(1.0, raw_p(fs["deep_exit"], 0.5) * 1)) < 1e-12 and abs(jr["swap_sign"]["p_fam_central"] - min(1.0, raw_p(fs["swap_sign"], 9.0 / 14.0) * 3)) < 1e-12, "the central column uses the factor of the leg set, or the fixed one")
    # the control: a golden run pins the random stream and the counting
    g1 = simulate_control(7, 20, 0.3, 300, 1)
    check(g1["m"] == 7 and g1["n_cells"] == 20 and g1["reps"] == 300, "control header %r" % (g1,))
    check(g1["raw"] == _GOLD_RAW and g1["corrected"] == _GOLD_CORR, "control golden values %r" % (g1,))
    check(simulate_control(7, 4, 1.0, 10, 3)["raw"] == 0.0 and simulate_control(7, 4, 1.0, 10, 3)["corrected"] == 0.0, "all ties: no arm is ever significant")
    # compute() on a synthetic history: three blocks of three legs with orthogonal monthly patterns
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        _st_write_hist(tmp, [2, 2, 2, 4, 4, 4, 8, 8, 8])
        t531 = os.path.join(tmp, "t531.txt")
        with io.open(t531, "w", encoding="utf-8") as fh:
            fh.write(_st_t531_text())
        res = compute(hist=tmp, t531_path=t531, control_reps=400)
        check(res["months"] == 141, "months %r" % res["months"])
        check(abs(res["pr9"] - 3.0) < 0.25 and abs(res["pr7"] - 49 / 17) < 0.25, "PR of three blocks: %.3f %.3f" % (res["pr9"], res["pr7"]))
        check(res["fac"]["all"] == res["pr9"] / 9 and res["fac"]["t7"] == res["pr7"] / 7, "factors are PR over the number of legs")
        check(0.2 < res["rho9"] < 0.3 and abs(res["pr9_early"] - 3.0) < 0.5 and abs(res["pr9_mid"] - 3.0) < 0.5, "pairwise rho and the era PR: %.3f %.3f %.3f" % (res["rho9"], res["pr9_early"], res["pr9_mid"]))
        check(res["windows_legs"] == 9 and res["windows_n"] == 180 and res["window_n_typical"] == 20, "windows %r %r %r" % (res["windows_legs"], res["windows_n"], res["window_n_typical"]))
        check(res["rho_windows"][0] > 0.5 and res["rho_positive_lags"] >= 2 and 1.0 <= res["window_neff"] < 20.0 and len(res["rho_windows"]) == 8, "window autocorrelation of a slow sine: %r" % (res["rho_windows"],))
        check(res["blocks_nominal"] == HISTORY_YEARS / WINDOW_YEARS, "nominal blocks")
        check([(c["m"], c["reps"], c["n_cells"]) for c in res["control"]] == [(7, 400, 20), (20, 400, 20)], "control arms %r" % ([(c["m"], c["reps"]) for c in res["control"]],))
        ident_ = [[1.0 if i == j else 0.0 for j in range(7)] for i in range(7)]
        exp_cc = [dict(label="измеренная корреляция семи ног", **simulate_control_corr(res["corr7"], 3, 7, 20, 0.3, 2000, 587, res["fac"]["t7"])),
                  dict(label="предел: ноги эры одинаковы", **simulate_control_corr([[1.0] * 7 for _ in range(7)], 3, 7, 20, 0.3, 2000, 588, 1.0 / 7.0)),
                  dict(label="независимые ноги", **simulate_control_corr(ident_, 3, 7, 20, 0.3, 2000, 589, 1.0))]
        check(res["control_corr"] == exp_cc, "the correlated control follows its documented seeds, scales and number of families: %r" % (res["control_corr"],))
        _mo, cols_c = leg_months(LEGS9, tmp)
        check(res["pr9_ci"] == pr_bootstrap([cols_c[g] for g in LEGS9], PR_BOOT, 9) and res["pr7_ci"] == pr_bootstrap([cols_c[g] for g in TOURNEY7], PR_BOOT, 7), "the PR intervals follow their documented seeds and legs")
        check(len(res["rho_windows_global"]) == 8 and res["rho_windows_global"] != res["rho_windows"] and 1.0 <= res["window_neff_global"] <= 20.0, "the global-mean autocorrelation has eight lags and differs from the own-mean one")
        check(res["window_neff_global"] == window_neff(res["window_n_typical"], res["rho_windows_global"]), "the global-mean n_eff is computed from the global-mean lags")
        check([(p["n"], p["m"], p["k_min"]) for p in res["power"]] == [(20, 7, 16), (13, 14, 12), (21, 7, 17), (20, 20, 17)], "power cases %r" % (res["power"],))
        check(0.8 <= res["power"][0]["rate80"] <= 0.86 and 0.9 <= res["power"][1]["rate80"] <= 0.97, "rates for 80%% power %r" % ([p["rate80"] for p in res["power"]],))
        check(len(res["rows"]) == len(FINDINGS), "one row per finding")
        text2 = render(res)
        check(("PR %.2f из 9 (f = %.2f)" % (res["pr9"], res["fac"]["all"])) in text2 and ("PR %.2f из 7 (f = %.2f)" % (res["pr7"], res["fac"]["t7"])) in text2, "render: PR lines")
        check(("141 месяцев" in text2) and ("9 ног, 180 окон" in text2), "render: counts")
        for key_, n_dec, n_eff, need in decisive_hurdles(res["rows"], res["fac"]["t7"]):
            check(("%-9s решающих ячеек %2d, эффективных %2d, %s" % (key_, n_dec, n_eff, ("нужно побед %d из %d" % (need, n_eff)) if need <= n_eff else "заверить нельзя даже при победе во всех")) in text2, "render: decisive cells of %s" % key_)
        check(("эффективно %.1f независимых" % res["window_neff"]) in text2 and ("%d положительных лага" % res["rho_positive_lags"]) in text2, "render: window lines")
        # the unanimity sentence and the prediction block follow the data
        held2 = [r["key"] for r in res["rows"] if r["verdict"] == "ЗАВЕРЕНО" or r["verdict"].startswith(PARTIAL_PREFIX)]
        check((("(поправка на число проб своего поиска; строка, проходящая 5%% при центральном выборе, но не во всей сетке, считается прошедшей): %s - " %(", ".join(sorted(held2)) or "ни одна"))) in text2, "render: the held set of block 6")
        check(("%.3f, %.3f" % (res["control"][0]["corrected"], res["control"][1]["corrected"])) in text2, "render: control rates in block 6")
        # a missing document and missing months are named, not skipped
        with tempfile.TemporaryDirectory() as empty:
            try:
                leg_months(("AUDCAD",), empty)
                check(False, "a missing document must raise")
            except FileNotFoundError:
                pass
        with tempfile.TemporaryDirectory() as part:
            _st_write_hist(part, [2] * 9)
            p0 = os.path.join(part, "common", "AUDCAD_2015-01-20_2022-05-01.json.gz")
            with gzip.open(p0, "rb") as fh:
                dd = json.load(io.TextIOWrapper(fh, encoding="utf-8"))
            dd["cycles_raw"] = dd["cycles_raw"][:5]
            dd["leg"]["hours"] = dd["leg"]["hours"][:20]
            with gzip.open(p0, "wb") as fh:
                fh.write(json.dumps(dd).encode("utf-8"))
            try:
                leg_months(("AUDCAD",), part)
                check(False, "missing months must raise")
            except ValueError:
                pass
    # ---- the helpers behind the report, on their boundaries ----
    check(power_table(((9, 7),)) == [dict(n=9, m=7, k_min=9, rate80=rate_for_power(9, 9))] and 0.9 < power_table(((9, 7),))[0]["rate80"] < 1.0, "a cell count that needs unanimity: %r" % (power_table(((9, 7),)),))
    check(power_table(((3, 7),)) == [dict(n=3, m=7, k_min=4, rate80=1.0)], "an arm that cannot be certified: %r" % (power_table(((3, 7),)),))
    check(unanimity(0.7) == (14, 12) and unanimity(0.45, 20, 7) == (9, 9) and unanimity(1.0, 10, 1) == (10, min_wins(10, ALPHA)) and unanimity(0.6, 20, 7)[0] == 12, "unanimity: %r %r" % (unanimity(0.7), unanimity(0.45)))
    mk = lambda **kw: dict(dict(rows=[dict(key="floor_order", verdict="ЗАВЕРЕНО"), dict(key="cap1_all", verdict="не заверено")], pr9=4.0, pr7=4.0, blocks_nominal=3.5, window_neff=3.5,
                               control=[dict(corrected=0.02), dict(corrected=0.03)]), **kw)
    base_j = judge_prediction(mk())
    check(base_j == dict(held=["floor_order"], a=True, extra=[], legs=True, blocks=True, neff=True, control=True, kill=False), "judge_prediction on a clean case %r" % (base_j,))
    check(judge_prediction(mk(rows=[dict(key="family", verdict="ЗАВЕРЕНО"), dict(key="floor_order", verdict="ЗАВЕРЕНО")]))["extra"] == ["family"] and judge_prediction(mk(rows=[dict(key="family", verdict="ЗАВЕРЕНО")]))["a"] is False, "an extra finding that holds")
    check(judge_prediction(mk(rows=[dict(key="family", verdict="заверено только без поправки на зависимость")]))["held"] == [] and judge_prediction(mk(rows=[]))["a"] is True, "only the full verdict counts as held")
    check([judge_prediction(mk(pr9=x))["legs"] for x in (2.99, 3.0, 5.0, 5.01)] == [False, True, True, False], "PR of nine at the edges of 3..5")
    check([judge_prediction(mk(pr7=x))["legs"] for x in (2.99, 3.0, 5.0, 5.01)] == [False, True, True, False], "PR of seven at the edges of 3..5")
    check(judge_prediction(mk(pr9=6.0, pr7=4.0))["legs"] is False and judge_prediction(mk(pr9=4.0, pr7=6.0))["legs"] is False and judge_prediction(mk(pr9=2.0, pr7=2.0))["legs"] is False, "both PR must be inside")
    check([judge_prediction(mk(blocks_nominal=x))["blocks"] for x in (2.99, 3.0, 4.0, 4.01)] == [False, True, True, False], "nominal blocks at the edges of 3..4")
    check([judge_prediction(mk(window_neff=x))["neff"] for x in (2.99, 3.0, 4.0, 4.01)] == [False, True, True, False], "window n_eff at the edges of 3..4")
    check([judge_prediction(mk(control=[dict(corrected=x)]))["control"] for x in (0.04, 0.05, 0.051)] == [True, True, False], "control at 5%")
    check([judge_prediction(mk(control=[dict(corrected=x)]))["kill"] for x in (0.09, 0.10, 0.101)] == [False, False, True], "kill condition at 10%")
    check(judge_prediction(mk(control=[dict(corrected=0.02), dict(corrected=0.2)]))["control"] is False and judge_prediction(mk(control=[dict(corrected=0.2), dict(corrected=0.02)]))["kill"] is True, "any arm of the control counts")
    # raw_p on moderate numbers (the sources' own p are so small that a broken formula hides in 1e-12)
    bn = dict(test="binom0", k=3, n=6, p0=0.3)
    check(abs(raw_p(bn) - float(binom.sf(2, 6, 0.3))) < 1e-12 and abs(raw_p(bn, 0.5) - tail_beta(1.5, 3.0, 0.3)) < 1e-12 and 0.1 < raw_p(bn, 0.5) < 0.9, "binom0 on moderate numbers: %r %r" % (raw_p(bn), raw_p(bn, 0.5)))
    check(abs(raw_p(dict(test="sign", w=1, l=0), 0.5) - tail_beta(0.5, 0.5, 0.5)) < 1e-12 and raw_p(dict(test="sign", w=1, l=0), 0.5) < 1.0, "sign test with half a unit")
    check(abs(raw_p(dict(test="corr", r=0.4, n=20), 0.5) - float(student.sf(0.4 * math.sqrt(8.0 / 0.84), 8))) < 1e-12, "corr on moderate numbers")
    # the parser accepts a six-column row and a short second date, and rejects a bad first date
    six = "\n".join(["AUDCAD: окон 3", "   2009-07-20 2013-08-25 1 2 0.40 3", "   2010-01-20 2014-8-25 1 2 0.50 3 -", "   2010x07-20 2014-08-25 1 2 0.60 3 -", "   2010-07-20 2014-08-25 1 2 0.70 3 -"])
    check(parse_t531(six) == {"AUDCAD": [("2009-07-20", 0.4), ("2010-01-20", 0.5), ("2010-07-20", 0.7)]}, "six columns, a short second date, a bad first date: %r" % (parse_t531(six),))
    check(parse_t531("AUDCAD: окон 1\n   2009-07-20 2013-08-25 1 2 0.40 3 -\n\nGBPCHF: окон 1\n   2009-07-20 2013-08-25 1 2 0.10 3 -") == {"AUDCAD": [("2009-07-20", 0.4)], "GBPCHF": [("2009-07-20", 0.1)]}, "two legs")
    # autocorrelation of a small-variance series is not dropped (the denominator guard is about zero, not about one)
    check(pooled_autocorr([[0.1, 0.2, 0.1, 0.2, 0.1]], 1)[0] < -0.5, "a series with a tiny variance still has its autocorrelation")
    # the render of single rows and of the empty and the full verdict lists
    rj = judge_findings({"t7": 0.05, "all": 0.05})
    base_res = dict(months=141, pr9=4.0, pr7=4.0, pr9_ci=(3.5, 4.5), pr7_ci=(3.0, 4.0), rho9=0.3, rho7=0.3, corr9=[[1.0] * 9 for _ in range(9)], pr9_early=4.0, pr9_mid=4.0, fac={"all": 0.05, "t7": 0.7},
                    windows_legs=9, windows_n=180, rho_windows=[0.5] * 8, window_n_typical=20, window_neff=3.5, rho_positive_lags=2, blocks_nominal=3.8,
                    rows=rj, control=[dict(m=7, n_cells=20, reps=100, raw=0.2, corrected=0.03)], power=[dict(n=9, m=7, k_min=9, rate80=0.98), dict(n=3, m=7, k_min=4, rate80=1.0)],
                    window_neff_global=3.1, rho_windows_global=[0.4] * 8,
                    control_corr=[dict(label="измеренная корреляция семи ног", m=7, n_cells=20, reps=100, scale=0.7, raw=0.2, bonferroni=0.03, scaled=0.02)])
    tx = render(base_res)
    check("ЗАВЕРЕНО после поправки на зависимость и на число проб: ни одна" in tx and "заверено только без поправки на зависимость: " in tx and NULL_TEXT["mechanism"] in tx, "at f = 0.05 nothing is certified; the finding confirmed by a mechanism says so")
    rj0 = judge_findings({"t7": 0.05, "all": 0.05}, [x for x in FINDINGS if x["key"] != "swap_sign"])
    tx0 = render(dict(base_res, rows=rj0))
    check("ЗАВЕРЕНО после поправки на зависимость и на число проб: ни одна" in tx0, "no finding holds at f = 0.05 without the fixed one")
    check("нужно побед  9 из  9 (100%); при истинной доле побед 0.98" in tx and "ячеек без ничьих  3, рук  7: заверить нельзя даже при полной победе" in tx, "power lines for k = n and k > n")
    check("cap1_all  решающих ячеек 12, эффективных  8, нужно побед 8 из 8" in tx and "cap2_all  решающих ячеек 15, эффективных 10, нужно побед 10 из 10" in tx and "cap3_all  решающих ячеек 19, эффективных 13, нужно побед 12 из 13" in tx, "the decisive cells of the three lever rows at f = 0.7: %r" % ([ln for ln in tx.split(chr(10)) if "решающих" in ln],))
    cap1 = [r for r in rj if r["key"] == "cap1_all"][0]
    line_cap1 = [ln for ln in tx.split("\n") if "Лестница на колено короче, все ячейки" in ln][0]
    check(line_cap1 == "   " + ("%-54s %-10s %12s  %5.2f %4d %4d  %9.4f %9.4f %9.4f %9.4f  %s" % (cap1["label"][:54], "ячейки", "9-3", 0.05, 7, 1, cap1["p_fam_full"], cap1["p_fam_central"], cap1["p_fam_half"], cap1["p_fam_quarter"], cap1["verdict"])), "the row of a sign finding: %r" % (line_cap1,))
    line_pre = [ln for ln in tx.split("\n") if "Кластеризация волатильности" in ln][0]
    check(line_pre == "   " + ("%-54s %-10s %12s  %5s %4d %4d  %9s %9s %9s %9s  %s" % ([r for r in rj if r["key"] == "vol_cluster"][0]["label"][:54], "дни", "1 из 14", "-", 14, 1, "-", "-", "-", "-", "поправка уже в источнике")), "the row of a precorrected finding: %r" % (line_pre,))
    check("cap1_all 0.0730 (в источнике 0.0730)" in tx and "vol_cluster" not in tx.split("сырое p как в источнике и пересчитанное:")[1].split("\n")[0], "the raw p line lists the counted findings only")
    held_res = dict(base_res, rows=judge_findings({"t7": 1.0, "all": 1.0}), fac={"all": 1.0, "t7": 1.0})
    tx2 = render(held_res)
    check("ЗАВЕРЕНО после поправки на зависимость и на число проб: " in tx2 and "ни одна" not in tx2.split("ЗАВЕРЕНО после поправки на зависимость и на число проб: ")[1].split("\n")[0], "findings that hold are listed")
    check("МИМО (лишние:" in tx2 and "(а) ЗАПИСАНО" in tx2 and "чтение по поиску" in tx2, "an extra finding turns prediction (a) into a miss")
    mid_res = dict(base_res, rows=judge_findings({"t7": 0.43, "all": 0.43}), fac={"all": 0.43, "t7": 0.43})
    only_lines = [ln for ln in render(mid_res).split(chr(10)) if ln.startswith("   заверено только без поправки на зависимость: ")]
    check(len(only_lines) == 1 and only_lines[0].split(": ", 1)[1] != "ни одна" and "deep_exit" in only_lines[0], "findings that hold only without the dependence correction are listed: %r" % (only_lines,))
    # ---- T-585 rework (11.10 evening): the live-hour rule, the superseded counts, the grid, the null flags, the correlated control ----
    wed = _st_wednesday(2020, 3, 20)                               # Wednesday 2020-03-18 12:00 UTC
    mon0 = wed - 2 * 86400 - 12 * 3600                             # Monday 00:00
    fri20 = wed + 2 * 86400 + 8 * 3600                             # Friday 20:00
    check(time.gmtime(wed).tm_wday == 2 and time.gmtime(fri20).tm_wday == 4 and time.gmtime(fri20).tm_hour == 20, "the test calendar")
    check(is_live_hour(mon0) and not is_live_hour(mon0 - 3600) and is_live_hour(wed + 86400 + 11 * 3600) and is_live_hour(fri20 - 20 * 3600), "live hours: Monday 00:00, Thursday 23:00, Friday 00:00 are live, Sunday 23:00 is not")
    check(is_live_hour(fri20) and not is_live_hour(fri20 + 3600) and not is_live_hour(wed + 3 * 86400) and not is_live_hour(wed + 4 * 86400), "live hours: Friday 20:00 is the last, Friday 21:00, Saturday and Sunday are closed")
    d3 = {"cycles_raw": [{"closed": True, "close_time": "2020-01-15T12:00:00", "profit": 10.0}, {"closed": True, "close_time": "2020-02-15T12:00:00", "profit": 5.0},
                         {"closed": True, "close_time": "2020-03-15T12:00:00", "profit": 1.0}],
          "leg": {"hours": [[_st_wednesday(2020, 1, 20), -3.0, 0.0], [_st_wednesday(2020, 2, 20), -8.0, 0.0],
                            [wed, -2.0, 0.0], [fri20, -4.0, 0.0], [fri20 + 3600, 777.0, 0.0], [wed + 3 * 86400, 0.0, 0.0], [wed + 4 * 86400, 0.0, 0.0],
                            [_st_wednesday(2020, 4, 20), 0.0, 0.0]]}}
    mc3 = monthly_changes(d3)
    check(abs(mc3["2020-02"] - 0.0) < 1e-9 and abs(mc3["2020-03"] - 5.0) < 1e-9, "the month end is the last LIVE hour (Friday 20:00 = -4), not the closed zeros after it: %r" % (mc3,))
    z3 = _st_synthetic_doc({"2020-01": 10.0, "2020-02": 5.0, "2020-03": 1.0}, {"2020-01": -3.0, "2020-02": -8.0, "2020-03": -2.0, "2020-04": 0.0}, zero_after=("2020-01", "2020-02", "2020-03"))
    check(monthly_changes(z3) == monthly_changes(_st_synthetic_doc({"2020-01": 10.0, "2020-02": 5.0, "2020-03": 1.0}, {"2020-01": -3.0, "2020-02": -8.0, "2020-03": -2.0, "2020-04": 0.0})), "closed zero hours after the last live one change nothing")
    # the table holds the counts AFTER the correction T-522.1
    counts = {f["key"]: (f.get("w"), f.get("l")) for f in FINDINGS if f["test"] == "sign"}
    check(counts["cap1_all"] == (9, 3) and counts["cap1_oos"] == (7, 1) and counts["cap2_all"] == (12, 3) and counts["cap2_oos"] == (10, 1) and counts["cap3_all"] == (11, 8) and counts["cap3_oos"] == (9, 3), "the lever counts after T-522.1: %r" % (counts,))
    check(abs(sign_p(9, 3) - 299 / 4096) < 1e-15 and abs(sign_p(7, 1) - 9 / 256) < 1e-15 and abs(sign_p(10, 1) - 12 / 2048) < 1e-15 and abs(sign_p(12, 3) - 576 / 32768) < 1e-15 and abs(sign_p(11, 8) - 169766 / 524288) < 1e-12, "the p of the corrected counts by hand")
    check(len({f["key"] for f in FINDINGS}) == len(FINDINGS) and all(f["m"] in f["m_range"] and f["fork"] in f["fork_range"] for f in FINDINGS), "every finding has a unique key and its central m and fork inside its grid")
    # the sensitivity grid
    f_oos = {f["key"]: f for f in FINDINGS}["cap2_oos"]
    gp = grid_points(f_oos)
    check(sorted(gp) == sorted((m_, k_, 1.0) for m_ in (5, 7, 11) for k_ in (1, 2, 4)), "grid points of a lever subset: %r" % (gp,))
    check(grid_points(dict(m=3, fork=1)) == [(3, 1, 1.0)] and sorted(grid_points(dict(m=7, fork=2, m_range=(5, 11), fork_range=(1,)))) == [(5, 1, 1.0), (5, 2, 1.0), (7, 1, 1.0), (7, 2, 1.0), (11, 1, 1.0), (11, 2, 1.0)], "grid without a range and with a range that omits the central values")
    check(sorted(grid_points(dict(m=1, fork=1, n_mult_range=(0.5,)))) == [(1, 1, 0.5), (1, 1, 1.0)], "the multiplier 1 is always in the grid")
    r_grid = {r["key"]: r for r in judge_findings({"t7": 1.0, "all": 1.0})}["cap2_oos"]
    p_s = raw_p(f_oos, 1.0)
    check(r_grid["grid_n"] == 9 and abs(r_grid["p_grid_min"] - p_s * 5) < 1e-12 and abs(r_grid["p_grid_max"] - min(1.0, p_s * 11 * 4)) < 1e-12, "grid extremes of cap2_oos")
    check(r_grid["grid_held"] == 2 and [(m_, k_) for m_, k_, nm_, p_ in r_grid["grid"] if p_ < ALPHA] == [(5, 1), (7, 1)], "cap2_oos holds in two grid points of nine: %r" % ([(m_, k_) for m_, k_, nm_, p_ in r_grid["grid"] if p_ < ALPHA],))
    check(math.isnan(judge_findings({"t7": 1.0, "all": 1.0})[-1]["p_grid_min"]) and judge_findings({"t7": 1.0, "all": 1.0})[-1]["grid_n"] == 0, "a precorrected finding has no grid")
    # the null flags
    rows_ff = {r["key"]: r for r in judge_findings({"t7": 0.3, "all": 0.9})}
    check(abs(rows_ff["swap_sign"]["scale"] - 9.0 / 14.0) < 1e-12 and rows_ff["deep_exit"]["scale"] == 0.9 and rows_ff["cap1_all"]["scale"] == 0.3, "the leg-set factor, or the fixed one")
    check(rows_ff["swap_sign"]["verdict"] == NULL_TEXT["mechanism"] and rows_ff["family"]["verdict"] == NULL_VERDICT % NULL_RU["ties as wins"] and rows_ff["weak_side"]["verdict"] == PARTIAL % (1, 2) and rows_ff["weak_side"]["scale"] == 1.0 and abs(rows_ff["weak_side"]["p_fam_central"] - 2.0 / 49.0) < 1e-12 and abs(rows_ff["weak_side"]["p_fam_full"] - 2.0 / 49.0) < 1e-12, "a count against a null that is not a coin is not judged; a mechanism is named as one; the weak side is not scaled by f = 0.3: an exact permutation null")
    check(verdict(0.001, 0.001, "sign", "ties as wins") == NULL_VERDICT % NULL_RU["ties as wins"] and verdict(0.001, 0.001, "sign") == "ЗАВЕРЕНО" and verdict(0.001, 0.001, "sign", "coin") == "ЗАВЕРЕНО" and verdict(0.001, 0.001, "pre", "x") == "поправка уже в источнике", "verdict: the null flag and the default")
    check(abs(family_p(0.01, dict(m=7, fork=4)) - 0.28) < 1e-12 and abs(family_p(0.01, dict(m=7, fork=4), m=5, fork=2) - 0.1) < 1e-12 and family_p(0.2, dict(m=7, fork=4), m=11) == 1.0, "family_p with explicit m and fork")
    # global-mean autocorrelation by hand: [1, 2, 3, 4] and [11, 12, 13, 14]
    ga = pooled_autocorr([[1.0, 2.0, 3.0, 4.0], [11.0, 12.0, 13.0, 14.0]], 1, global_mean=True)
    oa = pooled_autocorr([[1.0, 2.0, 3.0, 4.0], [11.0, 12.0, 13.0, 14.0]], 1)
    check(abs(ga[0] - 152.5 / 210.0) < 1e-12 and abs(oa[0] - 0.25) < 1e-12, "own-mean and global-mean autocorrelation by hand: %r %r" % (ga, oa))
    check(pooled_autocorr([[1.0, 2.0]], 1, global_mean=True) == [0.0] and pooled_autocorr([], 2, global_mean=True) == [0.0, 0.0], "no usable series, no autocorrelation")
    # the correlated control: independent legs agree with the coin control, identical legs break the raw test and the scaling restores it
    ident7 = [[1.0 if i == j else 0.0 for j in range(7)] for i in range(7)]
    ones7 = [[1.0] * 7 for _ in range(7)]
    k_ind = simulate_control_corr(ident7, 3, 7, 20, 0.3, 4000, 5, 1.0)
    k_ref = simulate_control(7, 20, 0.3, 4000, 585)
    check(k_ind["m"] == 7 and k_ind["n_cells"] == 20 and k_ind["reps"] == 4000 and k_ind["scale"] == 1.0, "control header %r" % (k_ind,))
    check(abs(k_ind["raw"] - k_ref["raw"]) < 0.05 and k_ind["bonferroni"] <= 0.065, "independent legs behave like independent coins: %r vs %r" % (k_ind, k_ref))
    k_one = simulate_control_corr(ones7, 3, 7, 20, 0.3, 4000, 6, 1.0 / 7.0)
    check(k_one["raw"] > k_ind["raw"] + 0.1 and k_one["bonferroni"] > 0.15 and k_one["scaled"] <= 0.065, "identical legs: the raw and the Bonferroni test reject far too often, the scaled one does not: %r" % (k_one,))
    k_tie = simulate_control_corr(ident7, 3, 7, 20, 1.0, 100, 7, 1.0)
    check(k_tie["raw"] == 0.0 and k_tie["bonferroni"] == 0.0 and k_tie["scaled"] == 0.0, "all ties: no arm is ever significant")
    check(simulate_control_corr(ident7, 3, 7, 20, 0.3, 100, 8, 1.0) == simulate_control_corr(ident7, 3, 7, 20, 0.3, 100, 8, 1.0) and simulate_control_corr(ident7, 3, 7, 20, 0.3, 100, 8, 1.0) != simulate_control_corr(ident7, 3, 7, 20, 0.3, 100, 9, 1.0), "deterministic for a seed, the seed matters")
    check(k_ind["scaled"] <= k_ind["bonferroni"] + 0.03 and k_ind["bonferroni"] <= k_ind["raw"], "a correction never rejects more than the raw test (scaled counts only shrink the evidence)")
    # ---- second strengthening round after the strict mutants (11.10 evening) ----
    check(corr_p(1.0, 4) == 0.0 and corr_p(1.0, 3) == 1.0 and corr_p(0.5, 3.5) < 1.0, "corr_p at r = 1 and just above three points")
    check(abs(participation_ratio([[0.5, 0.0], [0.0, 0.5]]) - 2.0) < 1e-12, "PR of a matrix with small eigenvalues is not clipped to 1")
    fsx = {f["key"]: f for f in FINDINGS}
    for key_ in ("cap1_all", "cap2_oos", "cap3_all", "deep_exit", "swap_sign"):
        check(raw_p(fsx[key_]) == sign_p(fsx[key_]["w"], fsx[key_]["l"]) and raw_p(fsx[key_], 1.0) == sign_p(fsx[key_]["w"], fsx[key_]["l"]), "p at the reported counts is the exact tail (%s)" % key_)
    check(abs(raw_p(fsx["floor_order"]) - sum(math.comb(24, j) * 0.05 ** j * 0.95 ** (24 - j) for j in range(21, 25))) < 1e-15, "binom0 at the reported counts is the exact sum")
    pre_row = judge_findings({"t7": 0.5, "all": 0.5})[-1]
    check(pre_row["key"] == "vol_cluster" and pre_row["grid_held"] == 0 and pre_row["grid_n"] == 0 and pre_row["grid"] == [], "the precorrected row has an empty grid")
    sw_row = {r["key"]: r for r in judge_findings({"t7": 0.5, "all": 0.5})}["swap_sign"]
    check(abs(sw_row["p_fam_quarter"] - 3 * 0.5 ** 3.5) < 1e-12 and abs(sw_row["p_fam_half"] - 3 * 0.5 ** 7) < 1e-12 and abs(sw_row["p_fam_central"] - 3 * 0.5 ** 9.0) < 1e-12 and abs(sw_row["p_fam_full"] - 3 * 0.5 ** 14) < 1e-15,
          "14 of 14 with the counts scaled to s: p = 0.5 ** (14 s), times three tests: %r" % (sw_row,))
    gm3 = pooled_autocorr([[10.0, 10.0, 10.0], [0.0, 1.0, 0.0, 1.0]], 1, global_mean=True)
    check(abs(gm3[0] - 5288.0 / 7630.0) < 1e-12, "a series of three points belongs to the pool of the global mean: %r" % (gm3,))
    check(np_close(scaled_tail(14, 0, 0.5), 0.5 ** 7) and np_close(scaled_tail(3, 1, 1.0), 5.0 / 16.0) and np_close(scaled_tail(0, 5, 0.3), 1.0), "scaled_tail by hand")
    check(np_close(scaled_tail([2, 5], [2, 0], 1.0), [11.0 / 16.0, 1.0 / 32.0]) and np_close(scaled_tail(7, 3, 0.43), tail_beta(3.01, 4.3, 0.5)), "scaled_tail on arrays and against tail_beta at real arguments")
    check(float(scaled_tail(6, 0, 0.5)) > float(scaled_tail(6, 0, 1.0)) and float(scaled_tail(6, 2, 0.5)) > float(scaled_tail(6, 2, 1.0)), "scaling the counts down raises the p")
    check(np_close(scaled_tail(1, 5, 0.5), tail_beta(0.5, 3.0, 0.5)) and float(scaled_tail(1, 5, 0.5)) < 0.99, "less than one effective win is not the same as no win at all: %r" % (scaled_tail(1, 5, 0.5),))
    txb = render(base_res)
    rows_long = judge_findings({"t7": 0.5, "all": 0.5}, [dict(FINDINGS[0], label="Я" * 60)])
    txl = render(dict(base_res, rows=rows_long))
    long_line = [ln for ln in txl.split(chr(10)) if "Я" in ln and "9-3" in ln][0]
    check(long_line.startswith("   " + "Я" * 54 + " ") and "Я" * 55 not in long_line, "a label longer than the column is cut at 54 characters")
    b3 = txb.split("3б.")[1].split("4. КОНТРОЛЬ")[0]
    check(all(f["key"] in b3 for f in FINDINGS if f["test"] != "pre") and "vol_cluster" not in b3, "section 3b lists the counted findings only")
    # ---- meaning tests of the independent reader, round 2 (11.10 evening) ----
    # (1) a golden table: verdict, family p at f = 1 and at the central f, for every row at fixed factors (a change of a count, of m, of a fork, of a test or of a null shows here)
    gold = {
        "cap1_all": ("не заверено", 0.510986, 1.0), "cap1_oos": ("не заверено", 0.492188, 1.0), "cap2_all": ("не заверено", 0.123047, 0.695749),
        "cap3_all": ("не заверено", 1.0, 1.0), "cap2_oos": ("не заверено", 0.0820312, 0.902988), "cap3_oos": ("не заверено", 1.0, 1.0),
        "family": ("нуль не монета (ничьи засчитаны как победы): не судится", 1.55654e-05, 0.00108716), "deep_exit": (PARTIAL % (1, 3), 0.00646973, 0.0391233),
        "swap_sign": ("объяснено механизмом (T-437), счёт к суду не идёт", 0.000183105, 0.00585938), "weak_side": (PARTIAL % (1, 2), 0.0408163, 0.0408163),
        "floor_order": ("ЗАВЕРЕНО", 2.5003e-24, 7.67938e-15), "reach_D": (PARTIAL % (1, 4), 0.00454441, 0.0275674), "vol_cluster": ("поправка уже в источнике", None, None)}
    got_rows = {r["key"]: r for r in judge_findings({"t7": 0.5, "all": 0.6})}
    check(set(got_rows) == set(gold), "the golden table covers every finding")
    for key_, (vd_, pf_, pc_) in gold.items():
        r_ = got_rows[key_]
        ok_ = r_["verdict"] == vd_ and (pf_ is None or (abs(r_["p_fam_full"] - pf_) <= 1e-5 * max(pf_, 1e-30) + 1e-12 and abs(r_["p_fam_central"] - pc_) <= 1e-5 * max(pc_, 1e-30) + 1e-12))
        check(ok_, "golden row %s: %r %r %r vs %r" % (key_, r_["verdict"], r_["p_fam_full"], r_["p_fam_central"], gold[key_]))
    # (2) the lever counts are the sums of the per-era counts of the T-522 report (the source the table claims), when the report is on disk
    t522 = os.path.join(ROOT, "docs", "reports", "T522_terminal_carry.txt")
    if os.path.exists(t522):
        import re
        eras_ = {}
        with io.open(t522, encoding="utf-8") as fh:
            for ln_ in fh.read().split(chr(10)):
                mm_ = re.match(r"^\s+(cap|cap2|cap3)\s+early \d+-\d+-\d+ -> (\d+)-(\d+)-(\d+) \| mid \d+-\d+-\d+ -> (\d+)-(\d+)-(\d+) \| ours \d+-\d+-\d+ -> (\d+)-(\d+)-(\d+)", ln_)
                if mm_:
                    v_ = [int(x) for x in mm_.groups()[1:]]
                    eras_[mm_.group(1)] = dict(early=v_[0:3], mid=v_[3:6], ours=v_[6:9])
        fx = {f_["key"]: f_ for f_ in FINDINGS}
        for arm_, k_all, k_oos in (("cap", "cap1_all", "cap1_oos"), ("cap2", "cap2_all", "cap2_oos"), ("cap3", "cap3_all", "cap3_oos")):
            e_ = eras_.get(arm_)
            check(e_ is not None, "the T-522 report has the arm %s" % arm_)
            if e_:
                check((fx[k_all]["w"], fx[k_all]["l"]) == (sum(e_[x][0] for x in e_), sum(e_[x][1] for x in e_)), "%s: all cells = early + mid + ours of the T-522 report" % k_all)
                check((fx[k_oos]["w"], fx[k_oos]["l"]) == (e_["early"][0] + e_["mid"][0], e_["early"][1] + e_["mid"][1]), "%s: out of selection = early + mid of the T-522 report" % k_oos)
    # (3) the month reading does not depend on how the closed hours and the empty bins are written
    wed_ = _st_wednesday(2020, 3, 20)
    fri_ = wed_ + 2 * 86400 + 8 * 3600
    base_h = [[_st_wednesday(2020, 1, 20), -3.0, 5.0], [_st_wednesday(2020, 2, 20), -8.0, 5.0], [wed_, -2.0, 5.0], [_st_wednesday(2020, 4, 20), -1.0, 5.0]]
    cyc_ = [{"closed": True, "close_time": "2020-01-15T12:00:00", "profit": 10.0}, {"closed": True, "close_time": "2020-02-15T12:00:00", "profit": 5.0}, {"closed": True, "close_time": "2020-03-15T12:00:00", "profit": 1.0}]
    ref_ = monthly_changes({"cycles_raw": cyc_, "leg": {"hours": base_h}})
    check(abs(ref_["2020-03"] - 7.0) < 1e-9, "reference month change: %r" % (ref_,))
    for tag_, tail_ in (("zeros", [[wed_ + 3 * 86400, 0.0, 5.0], [wed_ + 4 * 86400, 0.0, 5.0]]), ("none", [[wed_ + 3 * 86400, None, 5.0], [wed_ + 4 * 86400, None, 5.0]]),
                        ("carried", [[wed_ + 3 * 86400, -2.0, 5.0], [wed_ + 4 * 86400, -2.0, 5.0]]), ("friday evening", [[fri_ + 3600, 0.0, 5.0], [fri_ + 7200, 0.0, 5.0]]),
                        ("empty bin on a live hour", [[wed_ + 86400, 0.0, 5.0]])):
        hrs_ = sorted(base_h[:3] + tail_ + base_h[3:], key=lambda x: x[0])
        check(monthly_changes({"cycles_raw": cyc_, "leg": {"hours": hrs_}}) == ref_, "month changes do not depend on the closed hours written as %s" % tag_)
    check(monthly_changes({"cycles_raw": cyc_, "leg": {"hours": sorted(base_h[:3] + [[wed_ + 86400, 0.0, 0.0]] + base_h[3:], key=lambda x: x[0])}})["2020-03"] != ref_["2020-03"], "a zero with NO open basket (margin 0) is a real reading: flat book, floating 0")
    check(is_placeholder([0, 0.0, 3.0]) and not is_placeholder([0, 0.0, 0.0]) and not is_placeholder([0, -1.0, 3.0]) and not is_placeholder([0, 0.0]) and not is_placeholder([0, 0.0, None]), "placeholder: floating exactly 0 with a margin held")
    # (4) the sampler of the correlated control: the arcsine law (two Gaussian signs with correlation rho agree with probability 1/2 + asin(rho) / pi)
    for rho_, want_ in ((0.0, 0.5), (0.8, 0.5 + math.asin(0.8) / math.pi), (1.0, 1.0)):
        wn_, ls_ = sample_counts([[1.0, rho_], [rho_, 1.0]], 1, 1, 2, 0.0, 40000, 3)
        agree_ = float(((wn_ == 0) | (wn_ == 2)).mean())
        check(abs(agree_ - want_) < 0.012 and bool(((wn_ + ls_) == 2).all()), "sign agreement at rho %.1f: %.3f vs %.3f" % (rho_, agree_, want_))
    wn_, ls_ = sample_counts([[1.0, 0.0], [0.0, 1.0]], 2, 3, 3, 1.0, 50, 1)
    check(wn_.shape == (50, 3) and not wn_.any() and not ls_.any(), "all ties: no wins and no losses, shape (reps, arms)")
    wn_, ls_ = sample_counts([[1.0]], 3, 2, 2, 0.0, 50, 1)
    check(bool(((wn_ + ls_) == 2).all()), "only the first n_cells cells count")
    wn_, ls_ = sample_counts([[1.0, 0.0], [0.0, 1.0]], 1, 1, 2, 0.0, 4000, 2, shift=3.0)
    check(float(wn_.mean()) > 1.9, "a shift raises the share of wins")
    # (5) the scaled column equals Bonferroni at scale 1 and has power where the lever really wins
    ident_c = [[1.0 if i == j else 0.0 for j in range(7)] for i in range(7)]
    k_eq = simulate_control_corr(ident_c, 3, 7, 20, 0.3, 3000, 12, 1.0)
    check(k_eq["scaled"] == k_eq["bonferroni"], "scale 1: the scaled test is the Bonferroni test: %r" % (k_eq,))
    k_pw = simulate_control_corr(ident_c, 3, 7, 20, 0.3, 500, 13, 0.9, shift=2.0)
    check(k_pw["raw"] == 1.0 and k_pw["bonferroni"] == 1.0 and k_pw["scaled"] > 0.95, "a lever that wins 98%% of its cells is certified by every column: %r" % (k_pw,))
    k_mid = simulate_control_corr([[1.0, 0.5], [0.5, 1.0]], 10, 7, 20, 0.0, 4000, 14, 0.75)
    check(k_mid["raw"] > 0.15 and k_mid["raw"] > k_mid["bonferroni"] > 0.07 and k_mid["scaled"] <= 0.05, "two legs of correlation 0.5 over ten eras (PR / L = 0.8): the raw test is far too eager, Bonferroni alone still too eager (above 7%%), the scaled one holds 5%%: %r" % (k_mid,))
    # (6) the interval of the participation ratio: independent months give a ratio near the number of legs, copies give exactly one
    rng_pr = np_random_default(5)
    ind_cols = [[float(v) for v in rng_pr.normal(size=240)] for _ in range(4)]
    lo_i, hi_i = pr_bootstrap(ind_cols, 100, 1)
    check(3.0 < lo_i < hi_i <= 4.0, "PR of four independent series: %.2f..%.2f" % (lo_i, hi_i))
    cp_cols = [ind_cols[0]] * 3
    check(pr_bootstrap(cp_cols, 30, 2) == (1.0, 1.0) or all(abs(v - 1.0) < 1e-9 for v in pr_bootstrap(cp_cols, 30, 2)), "PR of three copies of one series is one")
    check(pr_bootstrap(ind_cols, 50, 3) == pr_bootstrap(ind_cols, 50, 3), "the bootstrap is deterministic for a seed")
    # (7) a family whose source counted ties as wins: the tie limit by hand (151 'wins', 83 losses, scale 1, m 3)
    f_fam = {f_["key"]: f_ for f_ in FINDINGS}["family"]
    lim_ = tie_limit(f_fam, 1.0)
    g_ok = dict(f_fam, w=f_fam["w"] - lim_)
    g_no = dict(f_fam, w=f_fam["w"] - lim_ - 1)
    check(lim_ >= 0 and family_p(raw_p(g_ok, 1.0), g_ok) < ALPHA <= family_p(raw_p(g_no, 1.0), g_no), "the tie limit is the last tie count that still certifies: %d" % lim_)
    check(tie_limit(dict(f_fam, w=5, l=40), 1.0) == -1, "a count that never certifies has no tie limit")
    # ---- third round after the strict mutants of 11.10 (22:00) ----
    rng_b = np_random_default(8)
    cols_b = [[float(v) for v in rng_b.normal(size=60)] for _ in range(3)]
    cols_b[1] = [0.5 * a + 0.5 * b for a, b in zip(cols_b[0], cols_b[1])]
    vals_b = pr_resamples(cols_b, 80, 4)
    check(len(vals_b) == 80 and all(1.0 <= v <= 3.0 + 1e-9 for v in vals_b), "PR resamples are between one and the number of legs")
    check(pr_bootstrap(cols_b, 80, 4) == (float(np_percentile(vals_b, 5)), float(np_percentile(vals_b, 95))), "the interval is the 5th and the 95th percentile of the resamples")
    check(len(set(round(v, 9) for v in vals_b)) > 20, "the resamples differ from one another")
    check(is_placeholder([0, 0.0, 0.5]) and not is_placeholder([0, 0.0, 0.0]), "a margin of half a unit is an open basket")
    # tie limits at the smallest cases: 5-0 certifies at m = 1 only without a tie; the limit of a never-certifying count is -1
    check(tie_limit(dict(test="sign", w=5, l=0, m=1, fork=1), 1.0) == 0 and tie_limit(dict(test="sign", w=6, l=0, m=1, fork=1), 1.0) == 1 and tie_limit(dict(test="sign", w=4, l=0, m=1, fork=1), 1.0) == -1, "tie limit by hand: 1/32 certifies, 1/16 does not")
    # the n multiplier of a grid column halves the number of points (not doubles it), and the printed grid names it
    rr_reach = {r["key"]: r for r in judge_findings({"t7": 0.7, "all": 0.7})}["reach_D"]
    fx_reach = {f_["key"]: f_ for f_ in FINDINGS}["reach_D"]
    g_half = [g_ for g_ in rr_reach["grid"] if g_[0] == 1 and g_[2] == 0.5][0]
    check(abs(g_half[3] - corr_p(0.581, 19 * 0.7 * 0.5)) < 1e-12 and abs([g_ for g_ in rr_reach["grid"] if g_[0] == 11 and g_[2] == 1.0][0][3] - min(1.0, 11 * corr_p(0.581, 19 * 0.7))) < 1e-12, "reach_D grid: n halved, m = 11")
    txb2 = render(dict(base_res, rows=judge_findings({"t7": 0.7, "all": 0.7})))
    b3b = txb2.split("3б.")[1].split("4. КОНТРОЛЬ")[0]
    l_oos = [ln for ln in b3b.split(chr(10)) if ln.strip().startswith("cap1_oos")][0]
    l_reach = [ln for ln in b3b.split(chr(10)) if ln.strip().startswith("reach_D")][0]
    check("m 5/7/11 x ветви 1/2/4" in l_oos and l_oos.split()[-4:-2] == ["9", "0"] and "m 1/11 x ветви 1 x n 1/0.5" in l_reach, "section 3b names the grid: %r %r" % (l_oos, l_reach))
    check("не является доверительным интервалом): девять ног 3.50..4.50, семь ног 3.00..4.00" in txb2, "the PR interval line prints the nine-leg and the seven-leg intervals in this order")
    # ---- round 3 of the reader (11.10 22:30): the persistence null, the status in part of the grid, hurdles of the out-of-selection rows, sources tied, the grid pinned ----
    import re
    gold_grid = {"cap1_all": (3, 0, 1.0, 1.0), "cap1_oos": (9, 0, 0.802347, 1.0), "cap2_all": (3, 0, 0.496963, 1.0), "cap3_all": (3, 0, 1.0, 1.0), "cap2_oos": (9, 0, 0.322496, 1.0), "cap3_oos": (9, 0, 1.0, 1.0),
                 "family": (3, 3, 0.000362385, 0.00217431), "deep_exit": (3, 1, 0.0391233, 0.23474), "swap_sign": (1, 1, 0.00585938, 0.00585938), "weak_side": (2, 1, 0.0408163, 0.125),
                 "floor_order": (1, 1, 7.67938e-15, 7.67938e-15), "reach_D": (4, 1, 0.0275674, 1.0)}
    for key_, (gn_, gh_, gmin_, gmax_) in gold_grid.items():
        r_ = got_rows[key_]
        check(r_["grid_n"] == gn_ and r_["grid_held"] == gh_ and abs(r_["p_grid_min"] - gmin_) <= 1e-5 * max(gmin_, 1e-30) + 1e-12 and abs(r_["p_grid_max"] - gmax_) <= 1e-5 * max(gmax_, 1e-30) + 1e-12, "golden grid %s: %r vs %r" % (key_, (r_["grid_n"], r_["grid_held"], r_["p_grid_min"], r_["p_grid_max"]), gold_grid[key_]))
    # the persistence null: units constant across the eras when the classes are permuted inside an era (the sizes of the classes stay)
    tab7 = {"EURCAD": ["sell"] * 3, "GBPCAD": ["sell"] * 3, "GBPCHF": ["sell"] * 3, "NZDCHF": ["sell"] * 3, "NZDUSD": ["buy"] * 3, "USDCAD": ["sell"] * 3, "USDJPY": ["sell"] * 3}
    check(abs(persist_exact(tab7) - 1.0 / 49.0) < 1e-12 and abs(persist_p(7, (1, 1, 1)) - 1.0 / 49.0) < 1e-12, "seven pairs, one buy-weak pair per era, all constant: (1/7)^2 = 0.0204: %r %r" % (persist_exact(tab7), persist_p(7, (1, 1, 1))))
    check(abs(persist_p(7, (1, 1, 1), 0.5) - 1.0 / 12.25) < 1e-12 and persist_p(7, (1, 1, 1), 0.1) == 1.0 and persist_p(4, (2, 2), 1.0) == 1.0 / 6.0 and abs(persist_p(6, (2, 2, 2)) - 1.0 / 225.0) < 1e-12, "persistence p: scaled units, too few units, class of two, three eras")
    all_sell = {"A": ["sell"] * 3, "B": ["sell"] * 3, "C": ["sell"] * 3}
    check(persist_exact(all_sell) == 1.0 and persist_p(3, (0, 0, 0)) == 1.0, "a world where every unit is the same in every era carries no information: p = 1, where a coin binomial would say 0.0002")
    half = {"A": ["sell", "buy", "sell"], "B": ["buy", "sell", "buy"], "C": ["sell", "sell", "sell"]}
    check(abs(persist_exact(half) - persist_exact(half)) < 1e-12 and 0.0 < persist_exact(half) <= 1.0, "an inconsistent table has a proper p")
    check(abs(persist_exact({"A": ["buy", "sell"], "B": ["sell", "buy"]}) - 1.0) < 1e-12 and abs(persist_exact({"A": ["buy", "sell"], "B": ["buy", "sell"]}) - 1.0) < 1e-12, "two units, two eras: every arrangement is as constant as the observed one")
    # the status of a row certified in part of its grid, and the rows not judged
    check(verdict(0.01, 0.01, "sign", "coin", 1, 3) == PARTIAL % (1, 3) and verdict(0.01, 0.01, "sign", "coin", 3, 3) == "ЗАВЕРЕНО" and verdict(0.01, 0.01, "sign", "coin", 0, 1) == "ЗАВЕРЕНО" and verdict(0.2, 0.01, "sign", "coin", 0, 3) == "заверено только без поправки на зависимость", "verdict with a grid")
    # decisive hurdles of the six lever rows (the out-of-selection ones are one of 14 tests)
    hur = {k_: (n_, e_, nd_) for k_, n_, e_, nd_ in decisive_hurdles(judge_findings({"t7": 0.8307, "all": 0.7578}), 0.8307)}
    check(hur == {"cap1_all": (12, 10, 10), "cap2_all": (15, 12, 11), "cap3_all": (19, 16, 14), "cap1_oos": (8, 7, 8), "cap2_oos": (11, 9, 9), "cap3_oos": (12, 10, 10)}, "decisive hurdles: %r" % (hur,))
    check(hur["cap1_oos"][2] > hur["cap1_oos"][1], "cap1_oos cannot be certified at all: seven effective cells, one of 14 tests")
    # the sources of the table are tied to the reports they cite (when the reports are on disk)
    t508 = os.path.join(ROOT, "docs", "reports", "T508_verdicts.txt")
    if os.path.exists(t508):
        import re
        sides = {}
        with io.open(t508, encoding="utf-8") as fh:
            for ln_ in fh.read().split(chr(10)):
                mm_ = re.match(r"^\s+([A-Z]{6})\s+слабая (buy|sell) (buy|sell) (buy|sell)\s+ОДНА", ln_)
                if mm_:
                    sides[mm_.group(1)] = list(mm_.groups()[1:])
        check(sorted(sides) == sorted(TOURNEY7) and all(len(set(v)) == 1 for v in sides.values()) and sum(1 for v in sides.values() if v[0] == "buy") == 1, "the weak-side table of T-508 has the seven pairs, constant, one buy: %r" % (sides,))
        wk = {f_["key"]: f_ for f_ in FINDINGS}["weak_side"]
        if sorted(sides) == sorted(TOURNEY7):
            check(wk["n"] == len(sides) and tuple(wk["ks"]) == tuple(sum(1 for v in sides.values() if v[e] == "buy") for e in range(3)) and abs(persist_exact(sides) - persist_p(wk["n"], wk["ks"])) < 1e-12, "the weak_side row follows the T-508 table")
    t393 = os.path.join(ROOT, "docs", "reports", "T393_deep_target.txt")
    if os.path.exists(t393):
        dm1 = []
        with io.open(t393, encoding="utf-8") as fh:
            body_ = fh.read().split("МОНОТОННОСТЬ")[0]
        for ln_ in body_.split(chr(10)):
            mm_ = re.match(r"^\s+([A-Z]{6})\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s*$", ln_)
            if mm_:
                dm1.append(float(mm_.group(3)))
        de = {f_["key"]: f_ for f_ in FINDINGS}["deep_exit"]
        check(len(dm1) == de["w"] + de["l"] and sum(1 for v in dm1 if v < 1.0) == de["w"], "deep_exit: legs with the cheaper deep exit below 1 in the T-393 table: %d of %d" % (sum(1 for v in dm1 if v < 1.0), len(dm1)))
    t526 = os.path.join(ROOT, "docs", "reports", "T526_floor_transfer.txt")
    if os.path.exists(t526):
        with io.open(t526, encoding="utf-8") as fh:
            tx526 = fh.read()
        mm_ = re.search(r"ИТОГО направлений (\d+) \(ног \d+\): ПОЛ разрешён (\d+)", tx526)
        fo = {f_["key"]: f_ for f_ in FINDINGS}["floor_order"]
        check(mm_ is not None and int(mm_.group(2)) == 2 * fo["k"] and int(mm_.group(1)) == 2 * fo["n"], "floor_order: directions 48 and floor allowed 42 are twice the independent pairs 24 and 21")
    t409 = os.path.join(ROOT, "docs", "reports", "T409_reach_mechanism.txt")
    if os.path.exists(t409):
        rows409 = []
        with io.open(t409, encoding="utf-8") as fh:
            for ln_ in fh.read().split(chr(10)):
                mm_ = re.match(r"^\s+(\d+)\s+(\d+)\s+([+-]\d\.\d+)\s+[+-]\d\.\d+\s+да", ln_)
                if mm_:
                    rows409.append((int(mm_.group(1)), int(mm_.group(2)), float(mm_.group(3))))
        informative = [r_ for r_ in rows409 if r_[0] >= 3]
        worst = max(informative, key=lambda r_: corr_p(r_[2], r_[1]))
        rd = {f_["key"]: f_ for f_ in FINDINGS}["reach_D"]
        check(len(rows409) == 11 and (worst[1], worst[2]) == (rd["n"], rd["r"]), "reach_D is the maximum-p row of the T-409 table among the depths 3 and deeper: %r" % (worst,))
    # nothing the table cites has been superseded by a finding the table does not cite (a scan of the fresh list and the archive)
    cited = set()
    for f_ in FINDINGS:
        cited |= set(re.findall(r"T-\d+(?:\.\d+)?", f_["source"]))
    bad_ = uncited_supersessions(cited, supersession_paths(ROOT))
    check(not bad_, "a cited finding is superseded by one the table does not cite: %r" % (bad_,))
    # the scan itself, on hand-made headers: only a cited id with no cited superseder is reported
    import tempfile
    with tempfile.TemporaryDirectory() as tmp_s:
        p1_, p2_ = os.path.join(tmp_s, "a.md"), os.path.join(tmp_s, "b.md")
        with io.open(p1_, "w", encoding="utf-8") as fh:
            fh.write("x <!-- f: id=T-9.1; q=1; supersedes=T-1.1, T-2.1; z=2 -->" + chr(10) + "y <!-- f: id=T-9.2; supersedes=T-3.1; w=1 -->" + chr(10) + "n <!-- f: id=T-9.3; supersedes=; w=1 -->" + chr(10))
        with io.open(p2_, "w", encoding="utf-8") as fh:
            fh.write("<!-- f: id=T-8.1; supersedes=T-3.1; k=1 -->" + chr(10) + "<!-- f: id=T-8.2; supersedes=T-5.1; k=1 -->" + chr(10))
        miss_ = os.path.join(tmp_s, "none.md")
        got_ = uncited_supersessions({"T-1.1", "T-2.1", "T-3.1", "T-9.1"}, [p1_, miss_, p2_])
        check(got_ == [("T-3.1", ["T-8.1", "T-9.2"])], "T-1.1 and T-2.1 have the cited superseder T-9.1; T-3.1 has two superseders and neither is cited -> only T-3.1 is reported: %r" % (got_,))
        got2_ = uncited_supersessions({"T-1.1", "T-3.1", "T-9.2"}, [p1_, p2_])
        check(got2_ == [("T-1.1", ["T-9.1"])], "a superseded cited finding is reported with its superseders when none is cited: %r" % (got2_,))
        got3_ = uncited_supersessions({"T-3.1"}, [p1_, p2_])
        check(got3_ == [("T-3.1", ["T-8.1", "T-9.2"])], "several superseders are listed sorted: %r" % (got3_,))
        got4_ = uncited_supersessions({"T-3.1", "T-8.1"}, [p1_, p2_])
        check(got4_ == [], "one cited superseder is enough: %r" % (got4_,))
        got5_ = uncited_supersessions({"T-4.1"}, [p1_, p2_])
        check(got5_ == [], "a cited id nobody supersedes is not reported")
        check(uncited_supersessions({"T-1.1"}, [miss_]) == [], "a missing path gives nothing")
    # the margin column means an open basket: on one real document the placeholder rule agrees with 'a cycle is open' (cycles_raw) on 99% of the hours
    real_doc = load_doc("AUDCAD", MID_DOCS, HIST)
    if real_doc is not None:
        cyc_iv = []
        for c_ in real_doc["cycles_raw"]:
            o_ = c_.get("open_time")
            if o_ is None:
                continue
            cl_ = c_.get("close_time") if c_.get("closed") else None
            cyc_iv.append((o_[:19], (cl_ or "9999-12-31T00:00:00")[:19]))
        hrs_ = real_doc["leg"]["hours"][::97]
        agree_ = 0
        for h_ in hrs_:
            stamp_ = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(h_[0]))
            open_ = any(o_ <= stamp_ < c_ for o_, c_ in cyc_iv)
            agree_ += 1 if (h_[2] > 0.0) == open_ else 0
        check(agree_ >= 0.97 * len(hrs_), "margin above zero means an open basket: %d of %d sampled hours agree" % (agree_, len(hrs_)))
    # ---- round 4 of the reader (11.10 22:40): the permutation null is not scaled, the anchors-only point, the labels f decides, the partial clause, the base rate ----
    fx4 = {f_["key"]: f_ for f_ in FINDINGS}
    wk4 = fx4["weak_side"]
    check(raw_p(wk4, 0.1) == raw_p(wk4, 1.0) == raw_p(wk4, 0.5) and abs(raw_p(wk4) - 1.0 / 49.0) < 1e-12, "a permutation null is not scaled by f")
    rw4 = got_rows["weak_side"]
    check(rw4["scale"] == 1.0 and rw4["p_fam_central"] == rw4["p_fam_full"] == rw4["p_fam_half"] == rw4["p_fam_quarter"] and abs(rw4["p_fam_full"] - 2.0 / 49.0) < 1e-12, "weak_side: every column is the unscaled family p: %r" % (rw4["p_fam_full"],))
    check(rw4["grid_n"] == 2 and rw4["grid_held"] == 1 and abs(rw4["grid"][0][3] - 2.0 / 49.0) < 1e-12 and abs(rw4["grid"][1][3] - 2.0 / 16.0) < 1e-12 and rw4["verdict"] == PARTIAL % (1, 2), "weak_side: the 7 pairs (0.0408) and the 4 anchors (0.125) are the two grid points: %r" % (rw4["grid"],))
    check(abs(persist_p(4, (1, 1, 1)) - 1.0 / 16.0) < 1e-12 and abs(persist_p(7, (2, 2, 2)) - 1.0 / 441.0) < 1e-12 and abs(persist_p(7, (2, 2, 2), 0.5) - 1.0 / 4.375 ** 2) < 1e-12, "persistence p by hand: four anchors, classes of two, a scaled count of units")
    # the alternative readings of a finding are extra grid points with the family correction of the finding
    f_alt = dict(test="sign", w=9, l=1, m=2, fork=1, fork_range=(1,), m_range=(2,), alts=(dict(w=5, l=0, label="a"), dict(w=3, l=0, label="b")))
    pts_alt = grid_of(f_alt, 1.0)
    check(len(pts_alt) == 3 and abs(pts_alt[0][3] - 2 * sign_p(9, 1)) < 1e-12 and abs(pts_alt[1][3] - 2 * sign_p(5, 0)) < 1e-12 and abs(pts_alt[2][3] - 2 * sign_p(3, 0)) < 1e-12, "alternative readings add one grid point each: %r" % (pts_alt,))
    check(len(alt_variants(f_alt)) == 2 and alt_variants(f_alt)[0]["w"] == 5 and "label" not in alt_variants(f_alt)[0] and alt_variants(dict(test="sign", w=1, l=0)) == [], "alt_variants")
    # the labels f decides: deep_exit holds in the whole grid at f = 1 and in one point of three at f = 0.6; weak_side does not depend on f
    check(rw4["verdict_f1"] == rw4["verdict"] and got_rows["deep_exit"]["verdict_f1"] == "ЗАВЕРЕНО" and got_rows["deep_exit"]["verdict"] == PARTIAL % (1, 3) and got_rows["reach_D"]["verdict_f1"] == PARTIAL % (3, 4) and got_rows["reach_D"]["verdict"] == PARTIAL % (1, 4) and got_rows["vol_cluster"]["verdict_f1"] == "поправка уже в источнике", "labels at f = 1 against f of the data: %r %r" % (got_rows["deep_exit"]["verdict_f1"], got_rows["reach_D"]["verdict_f1"]))
    tx4 = render(dict(base_res, rows=judge_findings({"t7": 0.6, "all": 0.6})))
    ln_dec = [ln for ln in tx4.split(chr(10)) if ln.startswith("   метка при f = 1 против метки при f данных")]
    check(len(ln_dec) == 1 and "deep_exit - 'ЗАВЕРЕНО' против '%s'" % (PARTIAL % (1, 3)) in ln_dec[0] and "weak_side" not in ln_dec[0] and "cap1_all" not in ln_dec[0] and "family" not in ln_dec[0], "the render names the rows whose label f decides: %r" % (ln_dec,))
    check(any(ln.startswith("   weak_side: нуль - точная перестановка меток") for ln in tx4.split(chr(10))), "the render says the permutation null is not scaled")
    # the lines of the report that earlier survived a mutant: the count of one-point grids, the T-582 debt, the rows not judged, the tie limit, the bootstrap size
    check("у 2 находок сетка из одной точки" in tx4 and "ДОЛГ T-582" in tx4 and "реестр допущений C12" in tx4 and "не судятся: family, swap_sign" in tx4, "single-point grids are counted (swap_sign, floor_order), the T-582 debt and the rows not judged are printed")
    check(("счёт держится, если ничьих среди 151 не больше %d" % tie_limit(fx4["family"], 0.6)) in tx4 and tie_limit(fx4["family"], 0.6) >= 0, "the tie limit line prints the computed limit")
    check(PR_BOOT == 400 and MID_MONTHS == ("2015-02", "2022-04") and EARLY_MONTHS == ("2010-06", "2014-11"), "registered settings")
    # the partial clause and its boundaries (a row held in part of its grid is 'held' for the prediction and an extra when it is not the floor order)
    jp4 = judge_prediction(mk(rows=[dict(key="floor_order", verdict="ЗАВЕРЕНО"), dict(key="deep_exit", verdict=PARTIAL % (1, 3)), dict(key="weak_side", verdict="не заверено")]))
    check(jp4["held"] == ["deep_exit", "floor_order"] and jp4["a"] is False and jp4["extra"] == ["deep_exit"], "a row held in part of its grid is held and extra: %r" % (jp4,))
    check(verdict(0.01, 0.01, "sign", "coin", 2, 3) == PARTIAL % (2, 3) and verdict(0.01, 0.01, "sign", "coin", 1, 2) == PARTIAL % (1, 2) and verdict(0.01, 0.01, "sign", "coin", 2, 2) == "ЗАВЕРЕНО" and verdict(0.01, 0.01, "sign", "coin", 0, 2) == PARTIAL % (0, 2), "the partial label starts at two grid points and needs every point to hold for the full one")
    check(verdict(0.05, 0.01, "sign", "coin", 1, 1) == "заверено только без поправки на зависимость" and verdict(0.2, 0.2, "sign", "coin", 0, 1) == "не заверено", "the labels below the partial one")
    # the base rate of floor_order: a coin, and the rate at which it stops certifying
    fo4 = fx4["floor_order"]
    alt50 = dict(fo4, p0=0.5)
    check(abs(family_p(raw_p(alt50), alt50) - 3 * 2325.0 / 2 ** 24) < 1e-15, "floor_order at a coin base rate: 3 x P(X >= 21 of 24) = 3 x 2325 / 2^24")
    be1 = p0_break_even(fo4, 1.0)
    check(0.5 < be1 < 1.0 and family_p(raw_p(dict(fo4, p0=be1 - 1e-6), 1.0), fo4) < ALPHA <= family_p(raw_p(dict(fo4, p0=be1 + 1e-6), 1.0), fo4), "the break-even base rate is where the family p crosses 0.05: %r" % (be1,))
    check(abs(p0_break_even(dict(test="binom0", k=1, n=1, p0=0.3, m=1, fork=1), 1.0) - 0.05) < 1e-9 and abs(p0_break_even(dict(test="binom0", k=2, n=2, p0=0.3, m=2, fork=1), 1.0) - math.sqrt(0.025)) < 1e-9, "break-even base rate by hand: p0 = 0.05 and sqrt(0.025)")
    check(p0_break_even(fo4, 0.5) < be1, "the break-even base rate falls with the design effect")
    ln_p0 = [ln for ln in tx4.split(chr(10)) if ln.startswith("   floor_order при монете p0 = 0.5")]
    check(len(ln_p0) == 1 and "семья f=1 0.0004" in ln_p0[0] and "вместо 0.05" in ln_p0[0], "the render prints the base-rate row of floor_order: %r" % (ln_p0,))
    # the supersession scan has a positive control on the real findings: T-522.1 supersedes T-514.2 and T-516.1 (when the archive is on disk)
    arch4 = os.path.join(ROOT, "docs", "findings_archive", "2026-10.md")
    if os.path.exists(arch4):
        sc4 = dict(uncited_supersessions({"T-514.2", "T-516.1"}, [arch4]))
        check("T-522.1" in sc4.get("T-514.2", []) and "T-522.1" in sc4.get("T-516.1", []) and uncited_supersessions({"T-514.2", "T-516.1", "T-522.1"}, [arch4]) == [], "T-522.1 is found as the superseder of T-514.2 and T-516.1, and citing it clears both: %r" % (sc4,))
    # ---- round 5 of the reader (11.10 night): the second layer, the claim (a) read two ways, the debts printed, the survivors pinned ----
    h_, b_ = holm_bh([0.01, 0.04, 0.03, 0.20])
    check(np_close(h_, [0.04, 0.09, 0.09, 0.20]) and np_close(b_, [0.04, 0.0533333333333, 0.0533333333333, 0.20]), "Holm and BH by hand: %r %r" % (h_, b_))
    h1_, b1_ = holm_bh([0.3])
    check(h1_ == [0.3] and b1_ == [0.3] and holm_bh([]) == ([], []), "one p, no p")
    h2_, b2_ = holm_bh([0.6, 0.001])
    check(np_close(h2_, [0.6, 0.002]) and np_close(b2_, [0.6, 0.002]), "two p: the smallest is multiplied by 2, the largest stays: %r %r" % (h2_, b2_))
    h3_, b3_ = holm_bh([0.6, 0.7])
    check(h3_ == [1.0, 1.0] and np_close(b3_, [0.7, 0.7]), "Holm is clipped at 1 (2 x 0.6 = 1.2 prints as 1); the BH values are the running minimum from the largest: %r %r" % (h3_, b3_))
    rows_dl = {r["key"]: r for r in judge_findings({"t7": 0.8307, "all": 0.7578})}
    judged_keys = [k_ for k_, r in rows_dl.items() if r["p_holm"] is not None]
    check(sorted(judged_keys) == sorted(["cap1_all", "cap1_oos", "cap2_all", "cap3_all", "cap2_oos", "cap3_oos", "deep_exit", "weak_side", "floor_order", "reach_D"]) and all(rows_dl[k_]["p_holm"] is None and rows_dl[k_]["p_bh"] is None for k_ in ("family", "swap_sign", "vol_cluster")), "the second layer covers the ten judged rows only")
    tl_ = table_level(list(rows_dl.values()))
    check(tl_ == dict(n=10, holm=["floor_order"], bh=["floor_order"]), "only the floor order survives Holm and BH over the table: %r" % (tl_,))
    check(rows_dl["floor_order"]["p_holm"] <= 10 * rows_dl["floor_order"]["p_fam_central"] + 1e-300 and rows_dl["reach_D"]["p_holm"] >= rows_dl["reach_D"]["p_bh"] >= rows_dl["reach_D"]["p_fam_central"], "adjusted p never lower than the raw one; Holm not below BH")
    tx5r = render(dict(base_res, rows=list(rows_dl.values())))
    ln_a = [ln for ln in tx5r.split(chr(10)) if ln.strip().startswith("(а) ЗАПИСАНО")]
    check(len(ln_a) == 1 and "кроме порядка пола между эпохами и связи тикер - фатальность" in ln_a[0] and "T-380.1" in ln_a[0] and "в таблице НЕ стоит" in ln_a[0], "the claim (a) is quoted whole and the missing row is named: %r" % (ln_a,))
    check("чтение по поиску (поправка на число проб своего поиска; строка, проходящая 5% при центральном выборе, но не во всей сетке, считается прошедшей): deep_exit, floor_order, reach_D, weak_side - МИМО (лишние: deep_exit, reach_D, weak_side)" in tx5r and "чтение по таблице, Холм (m = 10 / 7 / 5): держатся floor_order / floor_order / floor_order - СБЫЛОСЬ при каждом m" in tx5r and "ЗАГОЛОВОК (чтение по Холму" in tx5r, "the readings of (a) and the headline")
    check("ДОЛГ T-590" in tx5r and "ДОЛГ T-582" in tx5r and "НЕ заверяет (0.0625, семейное 0.125)" in tx5r and "по Холму держатся: floor_order; по БХ держатся: floor_order" in tx5r, "the debts and the weak_side reading are printed")
    check("3в. ВТОРОЙ СЛОЙ" in tx5r and "10 судимых строк, из них РАЗЛИЧНЫХ находок пять" in tx5r and "P(12 и более из 14 ног) = 0.025-0.036" in tx5r and "f нужен для ОДНОГО счёта по ногам" in tx5r, "the second layer and the corrected statement about f")
    check(PARTIAL_PREFIX == "держится только при центральном выборе" and PARTIAL % (1, 3) == "держится только при центральном выборе (1 из 3 точек)", "the plain name of the status")
    # the debt owner exists in the registry (when the registry is on disk)
    tasks_yaml = os.path.join(ROOT, "docs", "tasks.yaml")
    if os.path.exists(tasks_yaml):
        with io.open(tasks_yaml, encoding="utf-8") as fh:
            ty_ = fh.read()
        check("  - id: T-590" in ty_ and "  - id: T-582" in ty_ and "  - id: T-380" in ty_, "the owners of the printed debts are in docs/tasks.yaml")
    # the paths of the supersession scan
    with tempfile.TemporaryDirectory() as tmp_p:
        os.makedirs(os.path.join(tmp_p, "docs", "findings_archive"))
        for nm_ in ("b.md", "a.md"):
            io.open(os.path.join(tmp_p, "docs", "findings_archive", nm_), "w").close()
        io.open(os.path.join(tmp_p, "docs", "findings_archive", "c.txt"), "w").close()
        check(supersession_paths(tmp_p) == [os.path.join(tmp_p, "docs", "FINDINGS.md"), os.path.join(tmp_p, "docs", "findings_archive", "a.md"), os.path.join(tmp_p, "docs", "findings_archive", "b.md")], "the scan reads FINDINGS.md first, then the archive in order")
    # the lines of the p0 row after the first number, and the 3b label
    check("семья f=1 0.0004, f данных 0.0030, f=1/2 0.0252, f=1/4 0.2218; заверение при f данных держится до p0 = 0.62" in render(dict(base_res, rows=judge_findings({"t7": 0.8307, "all": 0.7578}))), "the base-rate row of floor_order at the factors of the data")
    check("reach_D - '%s' против '%s'" % (PARTIAL % (3, 4), PARTIAL % (1, 4)) in render(dict(base_res, rows=judge_findings({"t7": 0.8307, "all": 0.7578}))), "the reach_D entry of the line about the labels f decides")
    check("m 2 x ветви 1 x критерий все/4 якоря" in render(dict(base_res, rows=judge_findings({"t7": 0.8307, "all": 0.7578}))), "the label of the criterion in 3b")
    # ---- round 6 of the reader (11.10 night): the family of the second layer, the single count over legs, the pins of the survivors ----
    def mkrow(key, p):
        return dict(key=key, p_fam_central=p, p_holm=0.0, p_bh=0.0)
    rows_b4 = [mkrow("cap1_all", 0.30), mkrow("cap1_oos", 0.20), mkrow("cap2_all", 0.50), mkrow("cap2_oos", 0.035), mkrow("cap3_all", 0.9), mkrow("cap3_oos", 0.8),
               mkrow("deep_exit", 0.019), mkrow("weak_side", 0.04), mkrow("floor_order", 1e-9), mkrow("reach_D", 0.013)]
    f10 = table_layer(rows_b4, "rows")
    f7 = table_layer(rows_b4, "arms")
    f5 = table_layer(rows_b4, "lever")
    check((f10["m"], f7["m"], f5["m"]) == (10, 7, 5), "the three families have 10, 7 and 5 members: %r" % ((f10["m"], f7["m"], f5["m"]),))
    # by hand, m = 7: the best row of each arm (cap1: cap1_oos 0.20, cap2: cap2_oos 0.035, cap3: cap3_oos 0.8) and the four others; ascending 1e-9, 0.013, 0.019, 0.035, 0.04, 0.20, 0.8
    check(abs(f7["p_holm"]["floor_order"] - 7e-9) < 1e-18 and abs(f7["p_holm"]["reach_D"] - 6 * 0.013) < 1e-12 and abs(f7["p_holm"]["deep_exit"] - 5 * 0.019) < 1e-12 and abs(f7["p_holm"]["cap2_oos"] - 4 * 0.035) < 1e-12 and set(f7["p_holm"]) == {"cap1_oos", "cap2_oos", "cap3_oos", "deep_exit", "weak_side", "floor_order", "reach_D"}, "Holm of the collapsed family by hand: %r" % (f7["p_holm"],))
    # BH adjusted p is the running minimum from the largest: reach_D takes the value of deep_exit (0.019 * 7 / 3), cap2_oos takes that of weak_side (0.04 * 7 / 5)
    check(abs(f7["p_bh"]["reach_D"] - 0.019 * 7 / 3) < 1e-12 and abs(f7["p_bh"]["deep_exit"] - 0.019 * 7 / 3) < 1e-12 and abs(f7["p_bh"]["cap2_oos"] - 0.04 * 7 / 5) < 1e-12 and abs(f7["p_bh"]["weak_side"] - 0.04 * 7 / 5) < 1e-12 and abs(f7["p_bh"]["cap1_oos"] - 0.20 * 7 / 6) < 1e-12 and abs(f7["p_bh"]["cap3_oos"] - 0.8) < 1e-12, "BH of the collapsed family by hand: %r" % (f7["p_bh"],))
    check(f7["holm"] == ["floor_order"] and f7["bh"] == ["deep_exit", "floor_order", "reach_D"] and f10["holm"] == ["floor_order"] and f10["bh"] == ["floor_order"], "BH keeps two more findings than Holm in the family of seven, none in the family of ten: %r %r %r" % (f7["holm"], f7["bh"], f10["bh"]))
    check(f5["m"] == 5 and set(f5["p_bh"]) == {"cap2_oos", "deep_exit", "weak_side", "floor_order", "reach_D"} and f5["holm"] == ["floor_order"] and f5["bh"] == ["cap2_oos", "deep_exit", "floor_order", "reach_D", "weak_side"], "one lever search: five findings, BH keeps all of them (0.04 at the top), Holm one: %r %r" % (f5["bh"], f5["holm"]))
    try:
        table_layer(rows_b4, "nope")
        check(False, "an unknown family must be refused")
    except ValueError:
        pass
    check(table_layer([], "rows")["m"] == 0 and table_layer([mkrow("floor_order", 0.001)], "lever")["holm"] == ["floor_order"], "an empty table and a table of one row")
    # the single count over legs with the dependence: rho = 0 is the plain tail, rho -> 1 one coin, between them 12 of 14 at the measured correlation (the reader: .025-.036 at .07-.10)
    check(abs(equicorr_sign_p(12, 14, 0.0) - sign_p(12, 2)) < 1e-12 and abs(equicorr_sign_p(12, 14, -0.3) - sign_p(12, 2)) < 1e-12, "no correlation is the binomial tail")
    check(0.49 < equicorr_sign_p(12, 14, 0.9999) <= 0.5 + 1e-9 and abs(equicorr_sign_p(12, 14, 0.5) - 0.2) < 0.01, "full correlation is one coin; 0.5 gives about 0.2: %r" % (equicorr_sign_p(12, 14, 0.5),))
    check(abs(equicorr_sign_p(12, 14, 0.07) - 0.0252) < 0.0005 and abs(equicorr_sign_p(12, 14, 0.10) - 0.0356) < 0.0005 and abs(equicorr_sign_p(8, 9, 0.08) - 0.044) < 0.001, "the numbers of the reader's simulation: %r %r" % (equicorr_sign_p(12, 14, 0.07), equicorr_sign_p(12, 14, 0.10)))
    check(equicorr_sign_p(12, 14, 0.2) > equicorr_sign_p(12, 14, 0.1) > equicorr_sign_p(12, 14, 0.05) > equicorr_sign_p(12, 14, 0.0) and equicorr_sign_p(14, 14, 0.1) < equicorr_sign_p(12, 14, 0.1) and abs(equicorr_sign_p(0, 14, 0.3) - 1.0) < 1e-9, "monotone in the correlation and in the count")
    tx6 = render(dict(base_res, rows=judge_findings({"t7": 0.8307, "all": 0.7578}), rho9=0.08))
    ln_eq = [ln for ln in tx6.split(chr(10)) if ln.startswith("   deep_exit, один счёт по ногам (12 из 14)")]
    check(len(ln_eq) == 1 and "p = 0.0286 при средней парной корреляции ног 0.08" in ln_eq[0] and "0.0356 при 0.10" in ln_eq[0] and "против 0.0065 без f и 0.0190 с f данных" in ln_eq[0] and not any("swap_sign, один счёт" in x for x in tx6.split(chr(10))), "the single count over legs is printed for deep_exit only: %r" % (ln_eq,))
    check("то же при трёх определениях семейства (при m >= 5 БХ зависит от определения семейства, Холм нет):" in tx6 and "m = 10, десять строк как напечатано" in tx6 and "m = 7, шесть строк рычага сведены к трём рукам" in tx6 and "m = 5, шесть строк рычага сведены к одному поиску рычага" in tx6, "the three definitions of the family are printed")
    ln_h = [ln for ln in tx6.split(chr(10)) if ln.strip().startswith("ЗАГОЛОВОК (чтение по Холму")][0]
    check("порядок пола держится при каждом чтении; лишних по Холму 0/0/0" in ln_h and "по поиску 3 (deep_exit, reach_D, weak_side)" in ln_h and "Холм 0 при m = 10/0 при m = 7/0 при m = 5, БХ 0 при m = 10/2 при m = 7/2 при m = 5, поиск 3" in ln_h, "the headline names the misses by number: %r" % (ln_h,))
    ln_bh = [ln for ln in tx6.split(chr(10)) if ln.strip().startswith("чтение по таблице, БХ")][0]
    check("МИМО при m = 7, 5 (лишние: m = 7: deep_exit, reach_D; m = 5: deep_exit, reach_D)" in ln_bh and "m = 10 / 7 / 5" in ln_bh, "BH keeps two extras in the smaller families: %r" % (ln_bh,))
    rows_pin = {r_["key"]: r_ for r_ in judge_findings({"t7": 0.8307, "all": 0.7578})}
    check(abs(rows_pin["reach_D"]["p_holm"] - 0.1201) < 0.0002 and abs(rows_pin["reach_D"]["p_bh"] - 0.0634) < 0.0002 and abs(rows_pin["deep_exit"]["p_holm"] - 0.1521) < 0.0002 and abs(rows_pin["deep_exit"]["p_bh"] - 0.0634) < 0.0002 and abs(rows_pin["weak_side"]["p_holm"] - 0.2857) < 0.0002 and abs(rows_pin["weak_side"]["p_bh"] - 0.1020) < 0.0002 and rows_pin["reach_D"]["p_holm"] > rows_pin["reach_D"]["p_bh"], "the Holm and BH fields behind the printed 3в table: %r" % ((rows_pin["reach_D"]["p_holm"], rows_pin["reach_D"]["p_bh"]),))
    weak_fo = [dict(r_, p_fam_central=0.5, verdict="не заверено") if r_["key"] == "floor_order" else r_ for r_ in judge_findings({"t7": 0.8307, "all": 0.7578})]
    txf = render(dict(base_res, rows=weak_fo, rho9=0.08))
    check("порядок пола держится НЕ при каждом чтении" in txf and "порядок пола держится при каждом чтении" in tx6, "the headline clause about the floor order is computed from the readings")
    if bad:
        for b in bad:
            print("СБОЙ САМОПРОВЕРКИ:", b)
        return 1
    print("самопроверка t585_multiplicity: ok")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T-585: positive findings after the multiplicity and effective-n correction")
    ap.add_argument("--write", action="store_true", help="also write docs/reports/T585_multiplicity.txt")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    res = compute()
    text = render(res)
    sys.stdout.write(text)
    if a.write:
        with io.open(REPORT, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        print("записано:", os.path.relpath(REPORT, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
