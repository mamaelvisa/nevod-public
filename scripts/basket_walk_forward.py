# -*- coding: utf-8 -*-
"""T52: walk-forward of the BASKET COMPOSITION itself.

Per-leg WF (T3/T13R/T36) proves each leg survives OOS. T52 asks the next
honest question: does the CHOICE OF LEGS transfer forward, or is the
current 4-leg basket a taste-overfit? The selector at fold i is trained
ONLY on folds < i (first --warmup folds are warmup, selection starts at
i = warmup): among all subsets of size [--size-min, --size-max] pick the
one maximizing

    sum of realized champion oos_net_liq over training folds
    ----------------------------------------------------------
    | min over training HOURS of the joint (summed) floating_min |

then that subset is scored on fold i (realized sum + joint hourly
floating minimum). Rolled forward and accumulated over folds
warmup .. n-1, compared against a static basket and the all-legs basket.

Data per leg (run_catalog/<RUN>/):
  wf_state.json -> folds[foldK] -> is_top[0].run_id -> matching row in
      oos_rows -> oos_net_liq  (deploy-honest realized fold result)
  <foldK>_OOS_curves/<run_id>.json -> hour_epoch / floating_min
      (hourly worst floating PnL of the fold champion, dollars, <= 0)

Honesty block: with 3-8 training folds the selector is noisy. The script
enumerates ALL candidate subsets on every test fold and reports how the
trained choice ranks against the test-best (exact-match share, percentile,
train-vs-test rank correlation), plus the full distribution of fixed
subsets held over the whole test span - adaptive must beat that noise by
a clear gap before "adaptivity works" may be claimed.

    python -X utf8 scripts/basket_walk_forward.py \
        [--legs T3_EURCAD T3_USDCAD ...] [--warmup 3] \
        [--size-min 3] [--size-max 5] \
        [--static T3_EURCAD T3_USDCAD T3_GBPUSD T13R_GBPJPY] \
        [--out run_catalog/T52_BASKET_WF/report.txt]
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402

DEFAULT_LEGS = [
    "T3_EURCAD", "T3_USDCAD", "T3_GBPUSD",
    "T13R_GBPJPY", "T13R_CADJPY",
    "T36_AUDCAD", "T36_GBPCHF", "T36_CADCHF", "T36_AUDNZD",
]
DEFAULT_STATIC = ["T3_EURCAD", "T3_USDCAD", "T3_GBPUSD", "T13R_GBPJPY"]
EPS = 1e-9  # guard for a zero joint floating minimum (never seen in practice)


def leg_label(run: str) -> str:
    """Short symbol label: T3_EURCAD -> EURCAD."""
    return run.split("_", 1)[1] if "_" in run else run


def load_leg(catalog: str, run: str):
    """Load one leg: per-fold realized champion oos_net_liq and the
    champion's hourly floating_min curve. Returns
    (fold_names, oos_windows, realized[list], curves[list of (hours, fmin)])."""
    state_path = os.path.join(catalog, run, "wf_state.json")
    with open(state_path, encoding="utf-8") as fh:
        state = json.load(fh)
    folds = state["folds"]
    names = sorted(folds, key=lambda s: int(s.replace("fold", "")))
    windows, realized, curves = [], [], []
    for fk in names:
        fold = folds[fk]
        top = (fold.get("is_top") or [])
        if not top:
            raise SystemExit(f"{run}/{fk}: empty is_top - fold not selectable")
        rid = top[0]["run_id"]
        row = next((r for r in fold.get("oos_rows") or []
                    if r.get("run_id") == rid), None)
        if row is None or row.get("oos_net_liq") is None:
            raise SystemExit(f"{run}/{fk}: champion {rid} has no oos_net_liq row")
        curve_path = os.path.join(catalog, run, f"{fk}_OOS_curves", f"{rid}.json")
        with open(curve_path, encoding="utf-8") as fh:
            curve = json.load(fh)
        hours = np.asarray(curve["hour_epoch"], dtype=np.int64)
        fmin = np.asarray(curve["floating_min"], dtype=np.float64)
        if hours.shape != fmin.shape:
            raise SystemExit(f"{run}/{fk}: curve arrays length mismatch")
        windows.append(tuple(fold["oos"]))
        realized.append(float(row["oos_net_liq"]))
        curves.append((hours, fmin))
    return names, windows, realized, curves


def build_matrices(catalog: str, legs: list):
    """Align all legs on shared fold windows and shared hourly grids.
    Returns (fold_names, windows, R, F) where
      R: (n_legs, n_folds) realized champion oos_net_liq
      F: list of n_folds matrices (n_legs, n_hours_k) of floating_min."""
    per_leg = [load_leg(catalog, run) for run in legs]
    names0, windows0 = per_leg[0][0], per_leg[0][1]
    for run, (names, windows, _, _) in zip(legs, per_leg):
        if names != names0 or windows != windows0:
            raise SystemExit(f"{run}: fold geometry differs from {legs[0]} - "
                             "legs must share OOS windows")
    n_folds = len(names0)
    R = np.array([[per_leg[i][2][k] for k in range(n_folds)]
                  for i in range(len(legs))])
    F = []
    for k in range(n_folds):
        base_hours = per_leg[0][3][k][0]
        rows = []
        for run, (_, _, _, curves) in zip(legs, per_leg):
            hours, fmin = curves[k]
            if hours.shape != base_hours.shape or not np.array_equal(hours, base_hours):
                raise SystemExit(f"{run}/{names0[k]}: hour grid differs - "
                                 "curves are not alignable by index")
            rows.append(fmin)
        F.append(np.vstack(rows))
    return names0, windows0, R, F


def joint_fold_min(F_k: np.ndarray, mask: np.ndarray) -> float:
    """Worst hourly joint floating of the masked subset on one fold
    (sum of member floating_min per hour, then min over hours)."""
    return float(F_k[mask].sum(axis=0).min())


def subset_fold_stats(R, F, mask, fold_idx):
    """(realized_sum, joint_floating_min) of a subset on one fold."""
    return float(R[mask, fold_idx].sum()), joint_fold_min(F[fold_idx], mask)


def score(realized_sum: float, worst_min: float) -> float:
    """The T52 objective: realized / |worst joint hourly floating|."""
    return realized_sum / max(abs(worst_min), EPS)


def train_score(R, F, mask, train_folds):
    """Selector objective on the training folds: total realized divided by
    the worst joint hourly floating over ALL training hours."""
    total = float(R[mask][:, train_folds].sum())
    worst = min(joint_fold_min(F[k], mask) for k in train_folds)
    return score(total, worst), total, worst


def all_masks(n_legs: int, size_min: int, size_max: int):
    """All candidate subsets as boolean masks, in a fixed canonical order
    (deterministic tie-break: first occurrence wins argmax)."""
    masks = []
    for size in range(size_min, size_max + 1):
        for combo in itertools.combinations(range(n_legs), size):
            m = np.zeros(n_legs, dtype=bool)
            m[list(combo)] = True
            masks.append(m)
    return masks


def policy_track(R, F, masks_per_fold, test_folds):
    """Per-fold (realized, joint_min) for a policy given its mask on each
    test fold; plus totals."""
    rows = []
    for k, mask in zip(test_folds, masks_per_fold):
        net, jmin = subset_fold_stats(R, F, mask, k)
        rows.append((k, net, jmin))
    total = sum(r[1] for r in rows)
    worst = min(r[2] for r in rows)
    return rows, total, worst, score(total, worst)


def fmt_set(legs, mask) -> str:
    return "+".join(leg_label(legs[i]) for i in np.flatnonzero(mask))


def main() -> None:
    ap = argparse.ArgumentParser(
        description="T52: walk-forward of the basket composition itself")
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog"))
    ap.add_argument("--legs", nargs="+", default=DEFAULT_LEGS)
    ap.add_argument("--static", nargs="+", default=DEFAULT_STATIC,
                    help="the currently accepted static basket (policy 2)")
    ap.add_argument("--warmup", type=int, default=3,
                    help="first K folds are training-only warmup")
    ap.add_argument("--size-min", type=int, default=3)
    ap.add_argument("--size-max", type=int, default=5)
    ap.add_argument("--out", default=None,
                    help="report path (default run_catalog/T52_BASKET_WF/report.txt)")
    args = ap.parse_args()

    legs = args.legs
    n_legs = len(legs)
    static_idx = [legs.index(s) for s in args.static]
    static_mask = np.zeros(n_legs, dtype=bool)
    static_mask[static_idx] = True
    all_mask = np.ones(n_legs, dtype=bool)

    fold_names, windows, R, F = build_matrices(args.catalog, legs)
    n_folds = len(fold_names)
    test_folds = list(range(args.warmup, n_folds))
    masks = all_masks(n_legs, args.size_min, args.size_max)

    # ---- adaptive selector: retrain before every test fold -------------
    chosen, chosen_train = [], []
    for i in test_folds:
        train = list(range(i))
        scores = [train_score(R, F, m, train)[0] for m in masks]
        best = int(np.argmax(scores))
        chosen.append(masks[best])
        chosen_train.append(scores[best])
    # frozen variant: the fold-warmup choice held for the whole test span
    frozen = [chosen[0]] * len(test_folds)

    # ---- policy tracks -------------------------------------------------
    pol_adapt = policy_track(R, F, chosen, test_folds)
    pol_frozen = policy_track(R, F, frozen, test_folds)
    pol_static = policy_track(R, F, [static_mask] * len(test_folds), test_folds)
    pol_all = policy_track(R, F, [all_mask] * len(test_folds), test_folds)

    # ---- honesty: train choice vs test-best, per fold ------------------
    # For every test fold score ALL subsets on that fold alone and see
    # where the trained pick lands.
    honesty = []
    for pos, i in enumerate(test_folds):
        test_scores = np.array([
            score(*subset_fold_stats(R, F, m, i)) for m in masks])
        order = np.argsort(-test_scores)  # descending
        pick = next(j for j, m in enumerate(masks)
                    if np.array_equal(m, chosen[pos]))
        rank = int(np.flatnonzero(order == pick)[0]) + 1  # 1 = test-best
        pct = 100.0 * (len(masks) - rank) / (len(masks) - 1)
        # train-vs-test rank correlation across all subsets (Spearman)
        train = list(range(i))
        tr_scores = np.array([train_score(R, F, m, train)[0] for m in masks])
        def _ranks(x):
            r = np.empty(len(x)); r[np.argsort(x)] = np.arange(len(x)); return r
        ra, rb = _ranks(tr_scores), _ranks(test_scores)
        rho = float(np.corrcoef(ra, rb)[0, 1])
        best_m = masks[int(order[0])]
        honesty.append((i, rank, pct, rho, best_m, test_scores[pick],
                        float(test_scores[order[0]])))

    # ---- honesty: distribution of FIXED subsets over the test span -----
    fixed_totals, fixed_worsts, fixed_scores = [], [], []
    for m in masks:
        _, tot, wst, sc = policy_track(R, F, [m] * len(test_folds), test_folds)
        fixed_totals.append(tot); fixed_worsts.append(wst); fixed_scores.append(sc)
    fixed_scores = np.array(fixed_scores)
    fixed_totals = np.array(fixed_totals)

    def dist_pct(value, arr):
        return 100.0 * float((arr < value).sum()) / len(arr)

    # ---- stability of the adaptive composition -------------------------
    incl = np.zeros(n_legs)
    for m in chosen:
        incl += m
    changes = [int(np.logical_xor(a, b).sum())
               for a, b in zip(chosen[:-1], chosen[1:])]

    # ---- report --------------------------------------------------------
    out = args.out or os.path.join(args.catalog, "T52_BASKET_WF", "report.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    L = []
    A = L.append
    A("T52: walk-forward выбора состава корзины (селекция ног без заглядывания)")
    A("=" * 78)
    A(f"Ноги ({n_legs}): " + ", ".join(legs))
    A(f"Фолды: {n_folds} кварталов, OOS {windows[0][0]} .. {windows[-1][1]}; "
      f"разогрев {args.warmup} фолда, тест = фолды {test_folds[0]}..{test_folds[-1]}")
    A(f"Кандидаты: все подмножества размера {args.size_min}-{args.size_max} "
      f"({len(masks)} штук); цель = sum(realized) / |min почасовой суммы floating_min| "
      "на обучающих фолдах")
    A("")
    A("Реализованный результат чемпиона по ногам (oos_net_liq, $):")
    hdr = "  fold  window            " + "".join(f"{leg_label(s):>9}" for s in legs)
    A(hdr)
    for k in range(n_folds):
        A(f"  {k:>4}  {windows[k][0]}..{windows[k][1][5:7]}  "
          + "".join(f"{R[j, k]:>9.0f}" for j in range(n_legs)))
    A("")
    A("-" * 78)
    A("ПОЛИТИКИ ПО ФОЛДАМ (net = сумма реализованных $, jmin = совместный")
    A("почасовой floating-минимум $ на фолде):")
    A("")
    A("  fold  window   | adaptive: состав                      net    jmin |"
      " static: net    jmin | all9: net    jmin")
    for pos, i in enumerate(test_folds):
        _, a_net, a_min = pol_adapt[0][pos]
        _, s_net, s_min = pol_static[0][pos]
        _, x_net, x_min = pol_all[0][pos]
        A(f"  {i:>4}  {windows[i][0][:7]}  | {fmt_set(legs, chosen[pos]):<34}"
          f" {a_net:>7.0f} {a_min:>7.0f} | {s_net:>11.0f} {s_min:>7.0f} |"
          f" {x_net:>9.0f} {x_min:>7.0f}")
    A("")
    A("ИТОГИ по тестовым фолдам:")
    A(f"  {'политика':<44}{'сумма $':>10}{'худший jmin $':>15}{'доход/|мин|':>13}")
    for name, pol in [
            ("(1) адаптивный селектор (ретрен каждый фолд)", pol_adapt),
            ("(1b) выбор на фолде %d, заморожен" % test_folds[0], pol_frozen),
            ("(2) статическая EURCAD+USDCAD+GBPUSD+GBPJPY", pol_static),
            ("(3) все 9 ног", pol_all)]:
        A(f"  {name:<44}{pol[1]:>10.0f}{pol[2]:>15.0f}{pol[3]:>13.2f}")
    A("")
    A("-" * 78)
    A("УСТОЙЧИВОСТЬ адаптивного состава:")
    for pos, i in enumerate(test_folds):
        A(f"  выбор перед фолдом {i}: {fmt_set(legs, chosen[pos])}"
          f"  (train-score {chosen_train[pos]:.2f})")
    A(f"  смены состава между соседними фолдами (размер симм. разности): "
      + ", ".join(str(c) for c in changes)
      + f"; в среднем {np.mean(changes):.1f} ноги/шаг")
    always = [leg_label(legs[j]) for j in range(n_legs) if incl[j] == len(chosen)]
    never = [leg_label(legs[j]) for j in range(n_legs) if incl[j] == 0]
    A(f"  всегда в корзине: {', '.join(always) if always else '-'}")
    A(f"  никогда в корзине: {', '.join(never) if never else '-'}")
    A("  частота включения по ногам: "
      + ", ".join(f"{leg_label(legs[j])} {int(incl[j])}/{len(chosen)}"
                  for j in range(n_legs)))
    A("")
    A("-" * 78)
    A("ЧЕСТНОСТЬ (шум селектора):")
    A("  Перебор всех подмножеств НА КАЖДОМ тестовом фолде: где выбор по")
    A("  обучению оказался в тестовом ранжировании (1 = лучший на тесте).")
    A(f"  {'fold':>6}{'ранг выбора':>13}{'перцентиль':>12}{'rho(train,test)':>17}"
      f"{'score выбора':>14}{'score лучшего':>15}  лучший на тесте")
    exact = 0
    for i, rank, pct, rho, best_m, sc_pick, sc_best in honesty:
        exact += (rank == 1)
        A(f"  {i:>6}{rank:>10}/{len(masks)}{pct:>11.0f}%{rho:>17.2f}"
          f"{sc_pick:>14.2f}{sc_best:>15.2f}  {fmt_set(legs, best_m)}")
    A(f"  доля точных совпадений train-best == test-best: "
      f"{exact}/{len(honesty)}")
    A(f"  медианный перцентиль выбора на тесте: "
      f"{np.median([h[2] for h in honesty]):.0f}%")
    A(f"  медианная корреляция рангов train-vs-test: "
      f"{np.median([h[3] for h in honesty]):.2f}")
    A("")
    A("  Распределение ФИКСИРОВАННЫХ подмножеств, прогнанных через весь тест")
    A(f"  (фолды {test_folds[0]}..{test_folds[-1]}), метрика доход/|мин|:")
    qs = np.percentile(fixed_scores, [0, 25, 50, 75, 100])
    A(f"    min {qs[0]:.2f} | p25 {qs[1]:.2f} | медиана {qs[2]:.2f} | "
      f"p75 {qs[3]:.2f} | max {qs[4]:.2f}")
    A(f"    адаптивный селектор: {pol_adapt[3]:.2f} -> перцентиль "
      f"{dist_pct(pol_adapt[3], fixed_scores):.0f}% среди фиксированных")
    A(f"    статическая корзина: {pol_static[3]:.2f} -> перцентиль "
      f"{dist_pct(pol_static[3], fixed_scores):.0f}%")
    A(f"    все 9 ног:           {pol_all[3]:.2f} -> перцентиль "
      f"{dist_pct(pol_all[3], fixed_scores):.0f}%")
    qs_t = np.percentile(fixed_totals, [0, 50, 100])
    A(f"  По сумме $: min {qs_t[0]:.0f} | медиана {qs_t[1]:.0f} | max {qs_t[2]:.0f}; "
      f"адаптивный {pol_adapt[1]:.0f} ({dist_pct(pol_adapt[1], fixed_totals):.0f}%), "
      f"статический {pol_static[1]:.0f} ({dist_pct(pol_static[1], fixed_totals):.0f}%)")
    A("")
    A("  Оговорки: jmin суммирует почасовые минимумы ног (консервативная верхняя")
    A("  оценка - худшие моменты внутри часа считаются совпавшими); корзина всех")
    A(f"  {n_legs} ног лежит вне пространства кандидатов селектора "
      f"(размеры {args.size_min}-{args.size_max}).")
    A("")
    A("-" * 78)
    A("ВЫВОД:")
    # Data-driven verdict. Noise scale = IQR of the fixed-subset score
    # distribution over the same test span; the adaptive-vs-static gap must
    # exceed it before adaptivity may be declared a winner.
    iqr = float(qs[3] - qs[1])
    gap = pol_adapt[3] - pol_static[3]
    med_rho = float(np.median([h[3] for h in honesty]))
    med_pct = float(np.median([h[2] for h in honesty]))
    A(f"  Шумовой масштаб (IQR фиксированных подмножеств по доход/|мин|): {iqr:.2f}.")
    A(f"  Разрыв адаптивный - статический: {gap:+.2f} "
      f"({pol_adapt[3]:.2f} против {pol_static[3]:.2f}).")
    if gap >= iqr:
        A("  Адаптивный селектор опережает статическую корзину с разрывом больше")
        A("  шума - выбор ног ПЕРЕНОСИТСЯ вперёд.")
    elif gap > 0:
        A("  Адаптивный селектор впереди, но разрыв меньше шума - устойчивого")
        A("  переноса выбора НЕ доказано.")
    else:
        A("  Адаптивный селектор НЕ обгоняет даже статическую корзину - переноса")
        A("  выбора ног вперёд НЕТ; ретрен состава по прошлым фолдам не окупается.")
    A(f"  По-фолдовая предсказуемость: точных попаданий train-best==test-best "
      f"{exact}/{len(honesty)}, медианный перцентиль выбора {med_pct:.0f}%, "
      f"медианная rho(train,test) {med_rho:+.2f}"
      + (" - обучающие фолды практически не предсказывают тестовое ранжирование."
         if med_rho < 0.2 else " - слабый, но положительный сигнал."))
    text = "\n".join(L) + "\n"
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)
    print(f"[written] {out}")


if __name__ == "__main__":
    main()
