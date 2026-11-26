# Nevod optimization pipeline — the full tick-to-set map

Reconstructed 2026-08-24 by an Explore agent reading only LAB_MANUAL.md,
STATE.md, docs/BACKLOG.md/tasks.yaml, docs/FINDINGS.md and scripts/
docstrings — **no such end-to-end diagram or description existed anywhere
in the repo before this file.** The closest prior things were
`python_bridge/pretester_gates.py`'s one-line comment (covers stage 5
only), `TESTER_CONCEPT.md` §1's prose layer boundary, and `docs/PLAN.md`'s
entry->deepen->hit-ceiling->hang->loss chain (that's the *trading
mechanism's* risk chain, not the *tooling* pipeline below).

Scope: this is a lab-mode map (data -> search -> validation -> deployment
format). It intentionally does not cover `python_bridge/engine/*`, `logic/`,
`framework/` internals — see CORE_LOG.md / ENGINE_PARITY.md for those, in
core bug-hunt mode only.

A companion physical version exists: 20 of these stages were printed as
58x40mm labels on the ATOL BP22 for a whiteboard mind-map (2026-08-24
session). The digital version below carries the color/arrow information
the stickers can't.

## Stages, in flow order

**01 — Symbol spec.** Fetches broker symbol metadata (spread, digits,
swaps, tick_value) needed before any window can be tested.
`scripts/symbols.py` (`spec`, `list`). Feeds -> 02.

**02 — Tick cache.** Pulls a (symbol, from, to) tick window from MT5 once,
serves everything else from a local parquet file so trials run
offline/parallel without hammering the terminal.
`python_bridge/tick_cache.py`, `python_bridge/mt5_feed.py`,
`scripts/top_up_tick_cache.py` (incremental tail-only extension),
`scripts/tick_maintenance.py` (chains top-up -> quality check -> gap
classify -> farm sync). Feeds -> 03, 06.

**03 — Tick quality / gap repair.** Detects tick-history holes, cross-checks
against M1 bars, offers supervised synthetic backfill — never patches
silently. `scripts/patch_tick_gaps.py`, `scripts/cross_check_ticks.py`.
Writes `tick_cache/PATCH_LOG.md` + a `.quality.json` sidecar that every
downstream card's `warnings` field inherits automatically. Feeds -> 06,
and syncs to the farm (loop -> 02's cache stays the single source of truth).

**04 — Search space.** Single source of truth translating an Optuna trial
into a `SupervisorConfig` (7 core knobs + optional 6-knob ladder), so the
two campaign entry points can't silently diverge.
`python_bridge/search_space.py` (`suggest_config()`), bounds from
`config.SEARCH_BANDS`/`LADDER_BANDS`. Feeds -> 05.

**05 — Pretester gates (viability pruner).** Rejects a candidate config
*before* it reaches the tick simulator — cheap, sequential,
short-circuiting, one reason logged. `python_bridge/pretester_gates.py`
(`screen_config()`): import -> validate -> mt5-compat -> deposit ->
viability (`python_bridge/loadtest/viability.py` + `excursion.py`,
analytic death-distance, O(levels) not O(ticks)). Also
`python_bridge/margin_check.py`. Feeds -> 06 (survivors only).

**06 — Trial engine.** Runs ONE supervisor-config trial (both sides, real
ticks, time-varying ADX/vol_ratio schedule) as its own subprocess.
`python_bridge/loadtest/supervisor_worker.py`, queued by
`python_bridge/loadtest/scheduler.py` (memory-estimated queue, sized off
`benchmark_memory_scaling.py` — exists specifically to avoid the "MT5
Tester just freezes" failure mode). Feeds -> 07 (ask/tell), -> 10 (catalog).

**07 — Optuna campaign.** Drives Optuna's ask/tell loop in waves sized to
available parallelism, recording each trial into the catalog immediately
as it resolves (crash-safe). `python -m
python_bridge.optimize_supervisor_config_fast` (fast/Python-engine path —
the one actually used per LAB_MANUAL; the slower `optimize_supervisor_config.py`
drives real MT5). Objective = `python_bridge/objective.py` (shared with
`scripts/objective_rerank.py` so the formula can't fork). Feeds -> 08, -> 10.

**08 — Dispatch (local pool vs. remote farm).** One shared queue; local
slots and a remote (FARMNODE) feeder both PULL work, no static split.
Remote side is exactly ONE ssh session running its own
`ProcessPoolExecutor` (`batch_runner.py --watch`) — per-job ssh logins
previously wedged sshd/PAM. `python_bridge/dispatch.py` (`run_jobs()`),
`python_bridge/remote/batch_runner.py`, `python_bridge/remote/sync_cache.py`,
`python_bridge/study.py` (hands-off wrapper). Trials tagged `where=local|remote`
by `python_bridge/manager/where_compute.py` — intent (`machines` field on
the ticket) and fact (`where` on the trial log) can disagree; that has
already caused a near-incident (almost powering off the farm mid-job).
Feeds -> 06 (workers), -> 10.

**09 — Queue/campaign manager.** NOT a step in series — the scheduling
substrate stages 06, 07, 11, 14, 17 (and anything else long-running) are
dispatched through: a file-backed ticket queue (`run_catalog/_queue`),
one daemon per machine, priority preemption, a memory-admission ledger
gating a 2nd concurrent slot by *projected* footprint (observed RSS lags
a just-started pool). `python -m python_bridge.manager`,
`python_bridge/manager/daemon.py`, `queue_store.py`, `task_types.py`,
`admission.py`.

**10 — Result catalog.** Every trial's config + metrics (net_profit,
net_profit_liquidation, equity_recovery_factor/max_drawdown,
trades/cycles, hourly_curves, seismo, stop_out, sub_periods) as one JSON
doc, SQL-indexed. `python_bridge/catalog/store.py` (`RunCatalog`),
`query.py`, `hashing.py`/`freshness.py`/`audit.py`. Location:
`run_catalog/<NAME>/registry.sqlite3` + per-run JSON (gitignored — see
CLAUDE.md's "a conclusion whose only evidence sits in .gitignore counts
as unrecorded" rule). This is the hub: fed by 06/07/08, feeds -> 11, 12,
13, 14, 16.

**11 — Recompute.** Re-scores existing catalog configs against the
*current* engine build after a core fix, same local+farm dispatch as 08,
never mutates the source catalog (writes a sidecar).
`scripts/recompute_top.py`. Fed by 10 and by 20 (post-fix loop). Feeds -> 12.

**12 — Re-rank under the acceptance objective.** Re-ranks already-computed
campaigns under three objective definitions — `recF` (what campaigns
maximize), `gate` (what acceptance actually judges:
`net_profit_liquidation / capital_floor`), `tail` (median-of-sub-periods,
needed because the loss tail has alpha ~1.35 — no finite variance, mean
is not a safe income estimator). `scripts/objective_rerank.py`,
`scripts/capital_floor.py` (`floor_estimate()`, `so50 x 1.25` by default).
This measurement is what justified the 2026-08-15 switch of the campaign
default objective to `income_per_floor` — **loop back into 07.**

**13 — Robustness / fragility screens.** Parallel gates on finalists, not
strict series: `scripts/stress_star.py` (+XAU variant) perturbs each axis
+-N% and a random cube, selects by "wide mountain" (`recf_floor`) not
peak; `scripts/plateau_gate.py` is MANDATORY before a leg ships — worst
neighbour on `net_profit_liquidation`, verdicts PASS/REJECT/ARTIFACT (the
last meaning an unresolved hanging-basket window artifact, not real
fragility); `scripts/reach_gate.py` rejects a leg leaning on the ladder
ceiling; `scripts/t145_prescreen.py` predicts the reach-gate verdict
cheaply from price history alone; `scripts/barrier_screen.py`
disqualifies symbols by spread-vs-range upstream; `scripts/depth_boundary.py`,
`scripts/seismo_report.py` (`python_bridge/seismo.py`, 0-100 danger
score). Feeds -> 14.

**14 — Walk-forward validation.** Rolling IS->OOS folds: a small campaign
per fold on IS data, top-K by IS equity RecF, each finalist re-run
flat-start on OOS; resumable (`wf_state.json`), one ticket per fold
through the manager. `scripts/walk_forward.py`,
`python_bridge/walkforward.py` (TRAIN_MONTHS/TEST_MONTHS generator).
Companions: `scripts/wf_reselect.py`, `scripts/basket_walk_forward.py`
(T52 — walk-forward over which LEGS compose the basket, trained only on
folds < i to avoid look-ahead), `scripts/wf_compare.py`, `wf_stop.py`,
`wf_floor_oos.py`, `wf_completeness_audit.py`, `wf_repair.py`. Feeds -> 15.

**15 — Acceptance gate.** Judges a leg by (median fold P&L, tail floor)
rather than raw sum-of-net-liq; explicitly refuses to estimate a
5th-percentile from too few folds. `python_bridge/acceptance.py`,
`capital_floor.py`. Feeds -> 16.

**16 — Basket / portfolio composition.** Combines accepted single-symbol
legs into a shared-account multi-symbol basket; leave-one-out "black
sheep" detection flags a leg hurting the joint curve; diversification
judged by whether drawdown episodes overlap or stagger.
`python_bridge/basket_builder.py`, `python_bridge/basket_seismo.py`
(`basket_leave_one_out()`). **Feedback loop:** a flagged black-sheep leg
triggers a targeted Optuna re-optimization of ONLY that leg, holding
every other leg byte-identical, scoring by re-running the WHOLE basket —
`python_bridge/black_sheep_reopt.py`, `scripts/basket_reopt.py`,
`scripts/reoptimize_black_sheep.py` — **loop back into 07**, then back
into basket_seismo re-score. Feeds -> 17.

**17 — Set export + MT5 verification.** `scripts/export_set.py` /
`python_bridge/set_converter.py::export_to_set()` converts a catalog card
into a native Setka `.set` file; `scripts/export_nevod_config.py` is
explicitly NOT lossless (`TUNABLE_FIELDS` excludes some dataclass
fields). Reverse: `python_bridge/set_bridge.py` bridges a hand-tuned real
`.set` back into a `SupervisorConfig`. `scripts/verify_set.py` runs the
python engine AND (unless `--no-mt5`) a real MT5 tester pass, compares.
`scripts/verify_catalog_run.py` (general path, successor to
`verify_v4_top.py`) FIRST checks MT5-comparability (refuses if the
config relies on Nevod-only mechanisms — ADX gate, vol-adaptive scaling,
probe — unless explicitly acknowledged, per T-091).
`scripts/verify_sets_batch.py` batches it. Feeds -> 18.

**18 — Parity gate.** Every MT5 comparison yields a profit gap %.
Threshold and escalation rule are in LAB_MANUAL.md's "bug-hunt
escalation" section (currently ~1.5%, lowered from 3% on 2026-07-22).
Under threshold -> 19. Over threshold (and not a trivial-base/hanging-grid
artifact) -> **escalates to core bug-hunt mode (20)**, suspending stages
04-17 of this lab pipeline entirely.

**19 — Report (leaf).** Full HTML+PDF report on demand only — writes
nothing back into the catalog. `scripts/multicur_report.py`,
`python_bridge/reporting/` (headless-Chrome HTML/PDF),
`python_bridge/report.py` (`compute_metrics`).

**20 — Core bug-hunt (escalation, out of lab scope).** Read CORE_LOG.md +
ENGINE_PARITY.md, diagnose via `NEVOD_LADDER_TRACE`/`NEVOD_BASKET_TRACE`
and `scripts/diff_cycles_v4.py`, fix on `master`, re-verify with
`scripts/verify_engine_determinism.py` + a fresh real-MT5 recheck. This
is the project's dominant historical feedback loop — STATE.md's
chronology is largely a log of this loop firing (T-016, T-041, T-069,
T-084, T-090, T-091, T-104, ...). **Loops back into 11** (recompute) once
the fix lands, since prior catalog numbers no longer match the engine.

## Feedback loops, summarized

| From | To | Trigger |
|---|---|---|
| 03 | 02 | tick gap found, cache patched |
| 12 | 07 | objective definition changed (this is what happened 2026-08-15) |
| 16 | 07 | black-sheep leg needs targeted re-optimization |
| 18 | 20 | profit gap vs real MT5 > ~1.5% |
| 20 | 11 | core fix landed, catalog needs re-scoring |

Re-optimization has no fixed cadence — it is always *triggered* (by one of
the rows above), never cyclic.

## Why this file exists

Written 2026-08-24 per the operator's request, after building the
sticker mind-map, specifically so future agents don't have to
re-reconstruct this from scattered docs+scripts the way the first pass
did (one Explore agent, ~215s, 24 tool calls). Pointer lives in CLAUDE.md.
