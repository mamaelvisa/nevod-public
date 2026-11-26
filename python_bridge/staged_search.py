# -*- coding: utf-8 -*-
"""Staged/hierarchical search planning for the exploded 182-field
TUNABLE_FIELDS space (I1 meta-optimization design, ROADMAP.md "## I.
Optimizer scaling", 2026-07-12) - the #1-ranked candidate angle out of the
four ROADMAP.md names (importance pruning / staged search / sampler swap /
warm-start); see OPTIMIZER_SCALING_DESIGN.md at the repo root for the full
ranked comparison and reasoning.

Nothing here runs a campaign or calls into optuna's ask/tell loop.
search_space.suggest_config()'s existing `active_fields` parameter already
lets ONE campaign search an arbitrary subset of TUNABLE_FIELDS, and
`baseline=SupervisorConfig.load_best(symbol)` already lets a SECOND
campaign refine around the first campaign's winner (LAB_MANUAL.md's own
v5-refinement precedent used exactly this pattern by hand). Staged search
is that existing pattern, automated: rank every TUNABLE_FIELDS entry by a
real-evidence importance proxy, then slice the ranking into fixed-size
stages an operator (or a future orchestrator) launches sequentially,
carrying the previous stage's winner forward as the next stage's baseline.
No new campaign-execution code, no new Optuna concept - purely a planning
function over evidence this project already has on disk.

Two importance signals, both real, neither simulated:

1. field_importance_proxy() - scripts/harvest_optimization_ranges.py's
   n_armed(Y) count per real EA input name (how many of the 99 community
   .set files' saved MT5 genetic-optimization runs actually TURNED ON
   search for that field, out of the 31 that carry `||`-range syntax at
   all). Real, if indirect, evidence: a field the original author's own
   library never armed almost certainly isn't worth Optuna time before
   better-evidenced fields are covered. Covers all 182 TUNABLE_FIELDS
   (falls back to 0 for a field with no harvested evidence at all - most of
   the newer AccountGuards/IntraDay-window fields - which sorts it last,
   not dropped: staged search still reaches it eventually).

2. study_importance() - REAL fANOVA importance
   (optuna.importance.get_param_importances()) from an already-run Optuna
   study, keyed by the exact SupervisorConfig field names suggest_config()
   already uses as trial.suggest_*() names (no EA-name translation needed,
   unlike signal 1). As of 2026-07-12 this project has exactly two
   fANOVA-capable studies on disk (run_catalog/BURNIN_EURUSD,
   run_catalog/BURNIN_GBPUSD's optuna_journal.log) and both only ever
   varied the pre-expansion 7-field space - see OPTIMIZER_SCALING_DESIGN.md
   for the actual numbers. merged_importance() lets a caller fold measured
   fANOVA scores in wherever they exist, falling back to the proxy
   elsewhere - the honest state of the world today is "signal 2 for 7
   fields, signal 1 for the other 175", not a uniform ranking.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Iterable

from .config import TUNABLE_FIELDS
from .search_space import ea_name_for

if TYPE_CHECKING:
    import optuna


def field_importance_proxy(
    sets_dir: str | None = None,
    fields: Iterable[str] = TUNABLE_FIELDS,
) -> dict[str, float]:
    """cfg_field -> a real-evidence importance score derived from the
    community .set library's saved MT5 genetic-optimization ranges (see
    module docstring, signal 1). sets_dir defaults to
    scripts.harvest_optimization_ranges.SETS_DIR (the real 99-file
    library) - tests pass a tmp_path with a couple of fabricated .set
    files instead so this stays independent of that gitignored, machine-
    local directory.

    Score = n_armed(Y) + a small (<1, never enough to outrank a single
    real armed observation) bonus for n_obs, so a field the library at
    least RECORDS a range for (armed or not) still ranks above one it
    never mentions at all. A field ea_name_for() can't resolve, or whose
    EA name the harvester never saw, scores 0.0 - explicit, not missing:
    callers can tell "no evidence" apart from "not looked up" by checking
    the returned dict has every requested field as a key.
    """
    # Local import (like config.py's own load_best()) - keeps a `scripts`
    # dependency out of python_bridge's module-load path for code that
    # DOES ship to the FARMNODE remote worker (supervisor_worker.py/
    # remote_worker.py never import this planning-only module).
    from scripts.harvest_optimization_ranges import SETS_DIR, aggregate_all

    aggregated, _scanned, _with_ranges = aggregate_all(sets_dir or SETS_DIR)

    scores: dict[str, float] = {}
    for field in fields:
        ea_name = ea_name_for(field)
        obs = aggregated.get(ea_name, []) if ea_name else []
        armed = sum(1 for _lo, _hi, flag in obs if flag == "Y")
        scores[field] = float(armed) + min(len(obs), 9) * 0.05
    return scores


def study_importance(
    study: "optuna.Study",
    evaluator: "optuna.importance._base.BaseImportanceEvaluator | None" = None,
) -> dict[str, float]:
    """Real fANOVA importance from an already-run Optuna study (see module
    docstring, signal 2) - keyed by SupervisorConfig field names directly,
    no translation needed. Propagates whatever optuna.importance raises
    (e.g. too few completed/varied trials) rather than swallowing it - the
    caller is better placed to decide whether "not enough data yet" should
    be fatal or just mean "fall back to field_importance_proxy() alone".

    evaluator: passed straight through to optuna.importance.get_param_
    importances() - optuna's default FanovaImportanceEvaluator randomizes
    its internal tree ensemble per call (no shared seed across independent
    calls), so a caller that needs bit-exact reproducibility (e.g. a test
    comparing two calls on the same study) should pass its own seeded
    evaluator instance."""
    import optuna.importance
    return dict(optuna.importance.get_param_importances(study, evaluator=evaluator))


def merged_importance(
    proxy: dict[str, float],
    measured: dict[str, float] | None = None,
    measured_weight: float = 1000.0,
) -> dict[str, float]:
    """Combines the author-armed proxy with real measured fANOVA importance
    where available. measured_weight is deliberately large - not a tuned
    hyperparameter, just "real evidence from an actual campaign always
    outranks the armed-count proxy", since the proxy only ever stands in
    for fields nobody has searched yet. A field present in BOTH adds the
    (small) proxy score on top of the (dominant) measured one rather than
    replacing it - keeps the ranking stable/total-orderable even for two
    fields with near-identical measured importance."""
    out = dict(proxy)
    for field, score in (measured or {}).items():
        out[field] = out.get(field, 0.0) + score * measured_weight
    return out


def plan_stages(
    importance: dict[str, float] | None = None,
    fields: tuple[str, ...] = TUNABLE_FIELDS,
    stage_size: int = 8,
    exclude: tuple[str, ...] = (),
    guards_last: bool = True,
) -> list[tuple[str, ...]]:
    """Splits `fields` into ordered stages of at most stage_size fields
    each, ranked by `importance` descending (missing/unscored fields
    default to 0.0, ties broken alphabetically for a deterministic plan) -
    each returned tuple is a ready-made `active_fields` argument for
    search_space.suggest_config()/optimize_supervisor_config_fast.optimize().
    This function does not run anything (see module docstring) - the
    caller is expected to run stage[0], take its winner via
    SupervisorConfig.load_best(symbol) (or the campaign's own top catalog
    card), pass that as `baseline` for stage[1], and so on.

    stage_size=8 mirrors this project's own established practice
    (search_space.DEFAULT_ACTIVE_FIELDS is exactly 8 fields, itself ranked
    by the same n_armed(Y) evidence field_importance_proxy() uses) - most
    real campaigns here vary 2-4 fields per LAB_MANUAL.md, 8 leaves room
    for a slightly wider first stage without approaching the dimensionality
    ROADMAP.md's I section warns 182-at-once would hit.

    guard_* fields sort into their own trailing stage(s) by default
    (guards_last=True) regardless of any measured/proxy importance:
    optimize_supervisor_config_fast.py's optimize() already hard-refuses
    active_fields containing a guard_* field (the fast Python worker can't
    enforce AccountGuards - see that function's own docstring), so a
    guard-containing stage from this planner is ONLY ever meant to feed
    optimize_supervisor_config.py (the slow, real-MT5 optimizer). Set
    guards_last=False to interleave guards by importance instead - only
    sensible if every stage in the resulting plan is going through the
    slow optimizer."""
    importance = importance or {}
    universe = [f for f in fields if f not in exclude]

    if guards_last:
        normal = [f for f in universe if not f.startswith("guard_")]
        guards = [f for f in universe if f.startswith("guard_")]
    else:
        normal, guards = universe, []

    def _sort_key(f: str) -> tuple[float, str]:
        return (-importance.get(f, 0.0), f)

    normal_ranked = sorted(normal, key=_sort_key)
    guards_ranked = sorted(guards, key=_sort_key)

    def _chunk(items: list[str]) -> list[tuple[str, ...]]:
        return [tuple(items[i:i + stage_size]) for i in range(0, len(items), stage_size)]

    return _chunk(normal_ranked) + _chunk(guards_ranked)
