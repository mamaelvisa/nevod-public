# -*- coding: utf-8 -*-
"""Acceptance gate for a leg: a pair of numbers, and honesty about n.

WHY (hypotheses doc, part 4.7). Everything here is still judged by the SUM
of net_liq over 30 months. For a strategy whose losses are rare and large
that is the worst available metric: it rewards precisely the behaviour that
blows up, because one good tail-free history hides the tail entirely.

The doc proposed judging on (median fold P&L, 5th percentile fold P&L) and
requiring the percentile to clear a floor. Building it exposed a problem
with the proposal itself.

YOU CANNOT ESTIMATE A 5TH PERCENTILE FROM 10 FOLDS. An empirical p-th
percentile needs at least 1/p observations before it is anything but the
minimum wearing a statistical hat: at p=0.05 that is 20 folds, and a
walk-forward run gives 10. Asking numpy for it returns a number, and the
number is an interpolation between the two worst points - it will be quoted
in reports as though the tail had been measured. That is the same class of
false confidence as a verified stamp on unreviewed data.

So this module refuses to name a percentile it cannot support, and falls
back to the worst OBSERVED fold, labelled as such. Callers get told which
they received. With 10 folds the honest tail statistic is p=0.10, and even
that is exactly the minimum.

THE GATE IS NOT A PREDICTION. The worst observed fold is the worst of what
happened, not the worst of what can happen - see the hypotheses doc on the
left tail, and Т4's block bootstrap for the wider question. This gate stops
a leg that ALREADY showed an unacceptable quarter; it cannot stop one whose
bad quarter has not arrived yet.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass


# Default floor: a single quarter may not cost more than this share of the
# reference deposit. 15% is not derived from theory - it is the working
# number the lab has been using by eye (T3's worst leg-quarter is -1651 on
# a $10k deposit, i.e. 16.5%, and that leg is the one everybody keeps
# flagging). Stated here so it can be argued with instead of re-decided
# silently in each review.
DEFAULT_MAX_QUARTER_LOSS_PCT = 15.0


def percentile_is_estimable(n: int, p: float) -> bool:
    """Can n observations support an empirical p-th percentile at all?

    Below 1/p the answer is simply the minimum, and calling it a percentile
    dresses one data point as a distribution.
    """
    return n > 0 and 0.0 < p < 1.0 and n * p >= 1.0


@dataclass(frozen=True)
class Verdict:
    n: int
    median: float
    tail: float                 # the tail statistic actually used
    tail_kind: str              # "p10" | "p05" | "worst observed"
    tail_pct_of_deposit: float
    accepted: bool
    reasons: tuple[str, ...]

    def line(self) -> str:
        mark = "ПРИНЯТА" if self.accepted else "ОТКЛОНЕНА"
        return (f"{mark}: фолдов {self.n}, медиана {self.median:+.0f}, "
                f"хвост ({self.tail_kind}) {self.tail:+.0f} = "
                f"{self.tail_pct_of_deposit:.1f}% депозита")


def tail_statistic(values: list[float], p: float = 0.05) -> tuple[float, str]:
    """The tail number, plus what it honestly is.

    Uses the requested percentile only when n supports it; otherwise steps
    down to p=0.10, and failing that reports the worst observed value. The
    label travels with the number so no report can quote a percentile that
    was never estimated.
    """
    if not values:
        raise ValueError("нет фолдов - судить не о чем")
    n = len(values)
    for cand in (p, 0.10):
        if percentile_is_estimable(n, cand):
            k = max(0, math.ceil(cand * n) - 1)
            return sorted(values)[k], f"p{int(round(cand * 100)):02d}"
    return min(values), "worst observed"


def judge(values: list[float], deposit: float,
          max_quarter_loss_pct: float = DEFAULT_MAX_QUARTER_LOSS_PCT,
          require_positive_median: bool = True,
          p: float = 0.05) -> Verdict:
    """Accept a leg on (median, tail), never on the sum.

    Two conditions, both necessary:
      * the median fold is positive - the leg earns in a typical quarter,
        not just in the lucky ones a sum would let it hide behind;
      * the tail quarter costs less than max_quarter_loss_pct of the
        deposit.

    A leg that earns a lot and occasionally loses everything fails the
    second condition automatically - which is the whole point, since it
    passes a sum-based rule with room to spare.
    """
    if deposit <= 0:
        raise ValueError("депозит должен быть положительным")
    n = len(values)
    med = statistics.median(values)
    tail, kind = tail_statistic(values, p)
    tail_pct = tail / deposit * 100.0

    reasons = []
    ok = True
    if require_positive_median and med <= 0:
        ok = False
        reasons.append(f"медианный фолд не положителен ({med:+.0f})")
    if tail_pct < -max_quarter_loss_pct:
        ok = False
        reasons.append(f"хвостовой фолд теряет {abs(tail_pct):.1f}% депозита "
                       f"при пороге {max_quarter_loss_pct:.0f}%")
    if kind == "worst observed":
        reasons.append(f"ВНИМАНИЕ: {n} фолдов не хватает даже на p10 - "
                       f"хвост взят как худший наблюдавшийся, это НЕ оценка "
                       f"процентиля")
    elif kind == "p10" and p < 0.10:
        reasons.append(f"p{int(round(p*100)):02d} по {n} фолдам не оценивается "
                       f"(нужно {math.ceil(1/p)}), взят p10")
    if ok and not reasons:
        reasons.append("оба условия выполнены")
    return Verdict(n=n, median=med, tail=tail, tail_kind=kind,
                   tail_pct_of_deposit=tail_pct, accepted=ok,
                   reasons=tuple(reasons))
