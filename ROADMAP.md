# ROADMAP — tester-orchestrator (GUI + CLI + command-prompt), draft

Status: DRAFT (2026-07-11). The core is currently being extended by the
user (multi-symbol account, deferred set start, tunables — PLAN_CORE.md;
see STATE.md's "CORE STATUS: REOPENED"). This roadmap is safe to draft
now because it's pure planning, but items marked "core-dependent" below
may need re-ordering once the extension lands (e.g. a native
multi-symbol account could retire Б1's workaround). Re-check this doc
against the finished core before executing anything on it.

End-state vision (user, 2026-07-11): the tester exposes THREE control
surfaces over the same library — GUI, a command-prompt/chat-style
interface, and scripted CLI. All three call the same functions (queue
API, catalog queries, report builders) — see
[[../.claude memory: setka-gui-bookmarks]] / TESTER_CONCEPT.md §7 for the
"library first, thin wrappers" convention this roadmap assumes throughout.

Status legend: **DONE** (shipped, verified working) / **PARTIAL** (some
of the capability exists, gap noted) / **BACKLOG** (not started) / **NEW**
(surfaced by the acceptance scenarios below, not yet a backlog line in
TESTER_CONCEPT.md).

## NOW / NEXT — actionable checklist (started 2026-07-12)

The working list — tick these off / hand chunks to whoever's building
(core session or Claude here). "NOW" = foundational, cheap today,
expensive to retrofit once other work builds on top. "NEXT" = Phase 1
wave 1 from the Suggested order section below, restated as checkboxes.
Update this list in place as items land; don't let it drift from the
detailed sections below it (those stay the source of truth for WHY).

### NOW — foundational, do before building on top

- [x] **Stable config hash** independent of field-set growth (2026-07-12,
  verified independently) — `catalog/hashing.py::param_hash()` now
  hashes only fields that DIFFER from `SupervisorConfig(symbol="")`'s
  own defaults; empirically confirmed a config missing a brand-new key
  entirely and one holding that key at its default hash IDENTICALLY,
  while an actually-changed value still changes the hash. One more
  one-time break vs. every prior hash (documented, not migrated) — by
  design the last one of this failure class. **M4**/**N** can now rely
  on this without it silently breaking on the next core extension.
- [x] **Card `kind` discriminator** (default `"run"`, 2026-07-12) —
  `create_run()` now stamps `"kind": "run"` on every document; legacy
  cards have no key at all, readers must do `doc.get("kind", "run")`.
  `catalog/store.py`'s schema docstring documents it. Verified: 525
  tests pass (was 521, +4 net), determinism gate bit-exact.
- [ ] **`computed_at` vs `added_at` timestamps** — RECHECKED before
  building (2026-07-12), turned out LESS urgent than first thought:
  `test_runs[].tested_at` (`add_test_result()`) already timestamps each
  RESULT at write time, which is indistinguishable from compute time in
  today's single-machine architecture (nothing computes now and submits
  later). The gap only materializes once **R2** (offline worker, delayed
  delivery) is real — building a distinct field now, with no offline
  worker to test it against, risks guessing the wrong shape and redoing
  it anyway. Deferred to when R2 actually gets built, not implemented
  speculatively now.
- [x] **Q3 — card change history / multi-author attribution** (2026-07-12)
  — shape decided and shipped: `provenance.seal()` gained
  `keep_history=True` (default). Before overwriting `worker`/`checksum`/
  `hmac`, the PRIOR seal (if any — i.e. this is a re-seal of a mutated
  document, not first creation) gets pushed onto `doc["seal_history"]`.
  In-card list, unbounded (cards mutate rarely — appended test_runs, set
  scores — not a hot-write path; revisit if that stops being true).
  Covered by the existing checksum (tampering with history is caught
  the same as tampering with any other field) — no change needed to
  `_canonical_bytes`. `catalog/store.py::_write_doc()` needed ZERO
  changes — it already calls `seal(doc)`, which now defaults to
  history-on. 4 new tests in `test_worker_identity.py`, full suite 525
  passed/2 skipped, determinism gate bit-exact.
- [x] **B1 rescoped** (2026-07-12) — confirmed `run_portfolio()` already
  exists and is production-used (`multicur_report.py`); B1 is now
  "generalize it for arbitrary baskets," not "build an overlay
  workaround." Done as a documentation fix; the generalization work
  itself is still NEXT/Phase 1 wave 3.

### NEXT — Phase 1 wave 1 (cheapest wins, no core dependency)

- [x] A2 core registry (2026-07-12, parallel worktree agent) —
  `python_bridge/catalog/hypotheses.py::HypothesisRegistry`: create/link_run/
  close/blacklist_set/check_blacklist/query_by_status, same `registry.sqlite3`
  as RunCatalog, `kind="hypothesis"` documents, sealed via `provenance.seal()`
  (same worker/checksum/hmac/seal_history every card gets). 13 new tests.
  Built on an isolated worktree branch — review before merging to master.
- [x] D2 personal unfinished-cards audit (2026-07-12, parallel worktree
  agent) — `python_bridge/catalog/audit.py::find_unfinished_cards()` +
  `scripts/audit_unfinished.py`: flags empty-test_runs and short-window
  (relative to same-symbol peers, needs `min_peers` before judging) cards.
  Deliberately no "interestingness" ranking (open question, left alone).
  10 new tests. Built on an isolated worktree branch — review before merging.
- [ ] M3 core (mark-incomplete, same shape as D2)
- [x] N1/N4 staleness detection + drift check (2026-07-12) —
  `python_bridge/catalog/freshness.py`: `find_stale_run_ids()` (pure SQL
  over the existing `test_runs` table, no schema change), `drift_check()`/
  `extension_fingerprint()` (rate-based fields — recovery_factor directly,
  trades normalized to trades/day, seismo_score on an absolute-points
  tolerance since it can legitimately sit near 0). 18 tests.
- [x] M4 red-ocean dedup (2026-07-12) — turned out `RunCatalog.
  find_by_param_hash()` already existed (config-only match, no period
  folding) but was NEVER CALLED from anywhere. Added `find_reusable_result()`
  (freshness.py) on top — narrows by exact period match + `is_fresh()` —
  and wired it into `optimize_supervisor_config_fast.py`'s trial loop: a
  fresh match tells optuna the historical objective and records a
  `reused_from_run_id`-tagged entry instead of dispatching a real trial.
  New `--skip-dedup` escape hatch (default off), matches the V4/V5
  toggle pattern. Stopped-out/negative matches reused exactly like wins.
  NOT integration-tested end-to-end (would need real tick data through
  the full `optimize()` path) — covered by unit tests on the underlying
  `find_reusable_result`/`is_fresh` plus manual code review; matches how
  `check_both_sides`' own wiring into the same loop is tested today.
- [x] N2 auto-generated extension tickets (2026-07-12) —
  `scripts/extend_card_window.py <run_id>` runs the missing tail (latest
  python test_run's period_end + 1 day, through today or `--new-date-to`)
  through the standard full recipe (same `WORKER_FLAGS` as
  `recompute_top.py`), appends the result, prints N4's `drift_check`
  verdict. New `"extend"` task type (`manager/task_types.py`).
  `scripts/enqueue_stale_extensions.py` scans via
  `freshness.stale_cards_needing_tickets()` (skips run_ids that already
  have an "extend" ticket in any state) and queues one per stale card,
  low priority by default (background work, doesn't preempt campaigns).
  Known limitation, documented not hidden: the recipe a card was
  ORIGINALLY tested with isn't stored per-card today, so extension
  assumes the project's standard recipe — a card tested under a
  different one wouldn't get a true continuation (visible in the
  printed report, not auto-detected). `extend_card_window.py` itself not
  integration-tested (needs real tick data through a live trial, same
  reasoning as M4) — `stale_cards_needing_tickets()` and the `"extend"`
  task-type builder are unit-tested (6 new tests).
- [ ] N3 opt-in absorb checkbox — RECHECKED before building (2026-07-12):
  unnecessary right now. The manager daemon's `next_runnable()` already
  picks ANY runnable ticket by priority, no type-based filtering exists
  to opt in/out of — N2's "extend" tickets are automatically picked up
  by local+FARMNODE like any other ticket today, at the low default
  priority already set. The "opt-in" framing was about a FUTURE scenario
  with independent community volunteers who might selectively decline
  freshness upkeep (L3-adjacent, Phase 2) — with today's single-owner
  two-machine setup there's no real preference to express. Deferred
  until Phase 2 participants exist to actually want the option.
- [x] A3 basket-level leave-one-out (2026-07-12, parallel worktree agent)
  — `python_bridge/basket_seismo.py` (new sibling to `seismo.py`, not
  merged into it — `seismo.py` stays numpy-only for the remote worker's
  hot path, basket code needs `engine.portfolio`/`engine.curves`).
  `basket_leave_one_out(build_legs, ...)` takes a caller-supplied leg
  factory (engines are stateful, can't rerun the same ones for each
  N+1 combination) rather than reimplementing B1's catalog→config→engine
  driver — reuses `run_portfolio()` directly, same as `multicur_report.py`,
  and becomes a B1 consumer once that lands. Also ships
  `dd_episode_correlation()` (pairwise Jaccard overlap of hanging hours
  across legs — concurrent vs. staggered drawdowns). Validated on a
  synthetic 3-leg basket: removing the deliberately-bad leg improved the
  joint score the most and was correctly ranked #1 black sheep; removing
  either calm leg made the score WORSE (as expected — concentrates the
  remaining cycles). 4 new tests.
- [x] B1 catalog→config→engine driver (2026-07-12, parallel worktree agent)
  — `python_bridge/basket_builder.py`: `build_legs_from_configs(configs:
  dict[symbol, SupervisorConfig], date_from, date_to, ...) -> list[
  PortfolioLeg]`, a pure config-in/legs-out function (no RunCatalog
  coupling - the caller pulls `SupervisorConfig` out of catalog documents
  first). Engine construction reuses `loadtest/supervisor_worker.py`'s own
  trial path exactly - `config.py` gained
  `SupervisorConfig.base_engine_settings(side, final_stop_trading)`,
  extracted from `run_one_trial`'s former local `_make_base` closure so
  both callers share ONE assembly instead of a second copy that could
  drift (`run_one_trial` now calls the extracted method too - refactor
  only, no behavior change). Built as `engine.tick_core.TickGridEngine`
  (not the fast engine) since `run_portfolio()` is the slow per-tick
  reference driver, same as every other caller. `account_guards` is always
  wired in from `cfg.account_guards()` (unlike `run_one_trial`, which has
  no combined floating P&L to evaluate guards against).
  `conversion_rule_for_currency(currency_profit) -> (pair, inverse) |
  None` replaces `multicur_report.py`'s hardcoded 6-symbol `CONVERSIONS`
  dict with a currency-KEYED standard-FX-quoting table (EUR/GBP/AUD/NZD
  direct, JPY/CAD/CHF inverse, USD none) - raises on anything else
  (typo-guard convention). `leg_factory_from_configs()` adapts the builder
  to `basket_seismo.py`'s `LegFactory` shape, so `basket_leave_one_out()`
  can now be driven by a real catalog-backed basket, not just a
  hand-written test factory - validated end to end in the new tests
  (`factory({exclude}) -> basket_leave_one_out(factory, ...)` on a 3-leg
  synthetic basket). `scripts/build_basket_report.py` wires run_ids ->
  catalog configs -> `build_legs_from_configs` -> `run_portfolio` ->
  printed account-level metrics (net profit, balance drawdown, stop-out),
  proving the path without a full HTML report. Validated on a synthetic
  3-leg basket (one plain USD-profit leg, one direct-quoted GBP-profit
  leg, one inverse-quoted JPY-profit leg, all I/O monkeypatched - no real
  MT5/tick cache needed): engines assembled correctly (delay 0/0, per-leg
  `GateTimers`, matching `account_leverage`), `run_portfolio()` ran
  cleanly, and each leg's closed-cycle profit matched the exact
  currency-conversion numbers `tests/test_portfolio.py`'s own
  `ConversionFeed` unit tests already proved correct. 14 new tests, full
  suite 583 passed/2 skipped (same 6 pre-existing `test_policy.py`
  Cyrillic-worktree-path failures noted under A3, still unrelated).

## PHASE SPLIT (user decision, 2026-07-11)

Two big, separately-shippable stages: **Phase 1** — the tester as a
COMPLETE, single-operator solution (testing, optimization, visualization,
statistics — everything below works with exactly one human and their own
machines). **Phase 2** — the community wrapper (multiple participants,
hypotheses as a shared social object, voting, chat, roles) — comes AFTER
Phase 1 ships, not interleaved with it. Every section below is tagged;
where a section has both a personal core and a community extension, the
two halves are split explicitly rather than the whole letter being
punted to Phase 2.

| Section(s) | Phase | Note |
|---|---|---|
| A1 | 1 | DONE |
| A2 | 1 core / 2 ext | hypothesis-as-catalog-entity + tracking = Phase 1; **L1/L2**'s multi-participant dashboard = Phase 2 |
| A3, B1-B4, C1-C3 | 1 | pure analytics/optimization, no other humans needed |
| D1, D3, D4 | 1 | |
| D2 | 1 core / 2 ext | personal unfinished-cards audit = Phase 1; "offer to other users" folds into M3's Phase-2 half |
| E1-E4 | 1 | E1/E3/E4 DONE |
| F1-F3 | 1 | |
| G1-G4 | 1 | GUI is named explicitly in the Phase 1 definition itself |
| H1, I1, J1-J2 | 1 | |
| K2, K3 | 1 | scaling the user's OWN machines — no other participants required |
| K1, K4 | 2 | full value (multi-broker hash-check, pool-scale reconnect) only once independent participants with different brokers exist; Phase 1's own multi-machine farm can just rsync (the originally-deferred simple mechanism) |
| L0-L6 | 2 | this IS the community layer, by definition — L0 is trivially true in Phase 1 (there's no hypothesis concept yet to opt out of) |
| M1, M2, M4 | 1 | |
| M3 | 1 core / 2 ext | "mark incomplete, offer to the SAME user" = Phase 1 (same shape as D2); "offer to the community" = Phase 2 |
| N1-N5, O1-O3 | 1 | |
| P1-P3 | 1 | |
| P4 | 1 (export only) | the live bot itself that CONSUMES the export is a separate, unscoped future project — neither phase of THIS roadmap |
| Q1-Q2 | 2 | admin-vs-participant roles are meaningless with exactly one operator |
| R1-R2 | 1 | fail-safe matters for the user's own multi-machine farm too |
| S1-S2 | 2 | chat is inherently multi-user |
| T1-T3 | 1 | |
| U1, U3, U4, U5, U6 | 1 | a reusable personal scenario library + an agent that drafts scenarios from a request — useful solo |
| U2 | 2 | distributing a scenario to community participants specifically |
| D1a, V1-V6, G5, G6 | 1 | 2026-07-11 additions: walk-forward reporting, launch-time run config (incl. Model-filter/ADX/leverage toggles), live results table/n-dim graph, live mid-campaign editing — all single-operator features |
| W1, W2, W4, W5 | 1 | MT5-compatibility flag, pre-check, EA health-check naming, minimize warning — apply to the user's own MT5 verification, no other participants needed |
| W3 | 1 core / 2 ext | encrypted-at-rest credential storage = Phase 1; encrypted-in-transit provisioning to remote workers = Phase 2, reuses §8's TLS plan |

**Practical effect on sequencing**: nothing tagged Phase 2 gets scheduled
before Phase 1 is a working, complete, single-operator product. The
"Suggested order" section below is now split into two blocks along this
line.

## A. Foundation

- **A1 Task & campaign manager** — **DONE** (`python_bridge/manager/`,
  `python_bridge/dispatch.py`). Priority queue, pause/resume, continuous
  cross-machine dispatch (no static shards), boot-recovery auto-start,
  ETA v1 from card durations. NOT done: ETA v2 (work-unit simulation,
  described in TESTER_CONCEPT §7 but deferred).
- **A2 Hypothesis registry** — **BACKLOG** (P1). No code found
  (`hypothesis`/`leave_one_out` grep empty). Needed for scenario #7
  below (mark unfinished-but-interesting cards, close them out) and for
  linking knowledge/HYPOTHESES.md theses to runs.
- **A3 Seismic-resistance metric** — **DONE** (2026-07-12).
  `python_bridge/seismo.py` computes a PER-RUN danger score (hang/tempo/
  concentration components, 0-100, `seismo_report.py --top N`) -
  untouched. New: `python_bridge/basket_seismo.py` adds the basket-level
  leave-one-out ("which set, if removed, most improves the joint curve" -
  the "паршивая овца" query from scenario #3/#10 below) plus DD-episode
  correlation across a basket's legs. `basket_leave_one_out(build_legs,
  ...)` drives N+1 `run_portfolio()` calls (full basket, then once per
  excluded leg - engines are stateful so each combination needs FRESH
  ones, hence the caller-supplied leg-factory signature instead of a
  catalog-query interface) and ranks legs by how much their removal
  improves the joint `seismo_components()` score (reused unchanged,
  fed a basket-shaped `joint_hourly_curves()`/`joint_cycles()`).
  `dd_episode_correlation()` answers the complementary question -
  pairwise Jaccard overlap of each leg's own hanging hours, staggered
  (diversification working) vs concurrent (it isn't). Deliberately does
  NOT build `PortfolioLeg`s from a catalog query itself - that's **B1**'s
  job (generalizing `run_portfolio` for arbitrary N-set baskets), not yet
  built; this module takes a leg factory instead and stays usable once B1
  lands (B1 becomes one possible factory implementation). Validated on a
  synthetic 3-leg basket (`tests/test_basket_seismo.py`): a deliberately
  trending "bad" leg's removal is correctly ranked #1 (score 74.5 -> 34.5,
  the two calm legs' removal makes it WORSE by concentrating the
  remaining cycles) and a synthetic concurrent-vs-staggered pair confirms
  the correlation signal tells the two cases apart (Jaccard 1.0 vs 0.0).
  Full suite: 523 passed/2 skipped (net +4 tests, all passing) plus 6
  pre-existing `test_policy.py` failures, confirmed present before this
  change too (unrelated Cyrillic-worktree-path encoding issue reading a
  real `.set` file, nothing to do with this module). **B4**
  (below) is the natural next step once a black sheep is found -
  re-optimize it, don't just flag it.

## B. Baskets and deposits

- **B1 Basket runs — DONE (2026-07-12)**: see the NOW list's own B1 entry
  for the shipped shape (`python_bridge/basket_builder.py::
  build_legs_from_configs`/`conversion_rule_for_currency`/
  `leg_factory_from_configs`, `scripts/build_basket_report.py`). History
  below kept for context - the rescoping note this was originally written
  as "equity overlay, the standing workaround for the core's missing native
  multi-symbol account" — that premise is now WRONG. `python_bridge/
  engine/portfolio.py::run_portfolio()` already exists and is real: K
  symbols × 2 sides on ONE shared account, proper account-level margin/
  equity/stop-out/piggy-ledger/guards, continuous cross-currency
  conversion (PLAN_CORE §1, done 2026-07-10) — already used in
  production by `scripts/multicur_report.py` (Старик's 6-leg basket).
  Building an "independent runs + overlay" workaround now would be
  throwaway work. **Corrected scope**: B1 is generalizing/wiring
  `run_portfolio` for ARBITRARY N-set baskets (today it's only exercised
  through the hardcoded 6-leg multicur script) — a tester-side driver
  that builds the `legs` list from a catalog query instead of a
  hand-written script, not a new overlay mechanism. Needed for scenarios
  #1, #4, #6, #10.
- **B2 Deposit sizing for a target DD — DONE (2026-07-12)**:
  `python_bridge/deposit_sizing.py`. `margin_check`'s formula floor as the
  never-search-below-this lower bound + binary search over REAL runs on
  an exact $1000-step grid (F3), single-symbol (`run_one_trial`) or
  basket (`build_legs_from_configs`+`run_portfolio`) via a pluggable
  `Callable[[float], float]` DD-measurement function. `fits_at_deposit()`
  answers scenario #4's other direction ("$7000, does this fit?").
  **KNOWN GAP, flagged prominently, not silently accepted**: the BASKET
  adapter measures DD from `report.compute_metrics()`'s BALANCE-based
  `max_drawdown` (no combined per-tick equity curve exists for a basket
  today), not the mark-to-market figure the single-symbol adapter uses —
  the same balance-curve blind spot documented elsewhere in this project
  (structurally can miss a leg hanging deep in floating loss without
  closing). The single-symbol adapter has an hourly-curve fallback for
  this; the basket adapter does NOT. **B4 (below) already proves the fix
  works** — it forces `collect_float_curve=True` and reads
  `basket_seismo.joint_hourly_curves()` for exactly this reason, and its
  cost is acceptable there because B4 runs few trials. B2's binary search
  can run more real trials per call, so it defaults to the cheaper,
  weaker measure — **do not trust a basket-mode B2 result for a real
  deposit decision without being aware of this gap**; wiring in the same
  `collect_float_curve=True` + `joint_hourly_curves()` fallback B4 already
  uses is the concrete, proven fix, just not built into B2 itself yet.
- **B4 Black-sheep re-optimization — DONE (2026-07-12)**:
  `python_bridge/black_sheep_reopt.py` + `scripts/reoptimize_black_sheep.py`.
  Real in-process Optuna search over ONLY the black-sheep leg's fields
  (`search_space.py`'s existing sampling machinery), every OTHER leg's
  config held byte-identical across trials (tested explicitly), scored by
  re-running the WHOLE basket. Objective: joint balance-based
  `recovery_factor` (matches `multicur_report.py`'s own basket-
  profitability convention) as primary, joint `seismo_score` reported
  separately (not blended — no principled blend weight) — a "rescue"
  requires BOTH to strictly improve, not just profitability. AccountGuards
  fields are NOT blocked here (unlike the fast single-symbol optimizer) —
  verified by reading `run_portfolio()`'s own guard-evaluation code
  directly: it genuinely evaluates guards on the shared account, so
  sampling them is safe and meaningful in this basket-scored mode.
- **B3 Restart-after-stop-out chain — DONE (2026-07-12)**:
  `python_bridge/restart_chain.py`. Engine-agnostic orchestrator
  (`run_restart_chain`) over a caller-supplied `RunSegmentFn`, with
  `single_symbol_run_segment`/`basket_run_segment` reference adapters.
  Deposit is held FIXED across every restart (enforced — raises if a
  segment runner returns a different deposit), each restart resumes from
  the previous segment's breach time. Reports the cumulative verdict
  explicitly (`cumulative_net_result_usd`/`is_net_positive`/`verdict_text`)
  — hand-verified test cases include a segment that looks like a $6000
  winner in isolation while the CHAIN is net-negative once an earlier
  segment's real stop-out loss is counted against it (the exact honesty
  failure this item exists to prevent). **Noted, not fixed (pre-existing,
  not introduced here)**: the basket engine's piggy-sweep rule
  (`run_portfolio`'s net account-wide per-tick delta) and the
  single-symbol engine's (`engine/ledger.py`'s per-cycle win/loss rule)
  are genuinely different mechanisms — each adapter correctly reads its
  own engine's native computation rather than reconciling them, but the
  two aren't directly comparable to each other under `ledger_sweep=True`.
  A future core-side task, not a tester-side one.

## C. History tools

- **C1 Stretch search** (longest no-pullback segment, crash windows) —
  **BACKLOG** (P2).
- **C2 "Nightmare" splice generator** — **BACKLOG** (P3). Core-side
  distortions already documented (LAB_MANUAL.md synthetic-cache
  section); tester-side generator not built. Refined (2026-07-11): build
  it as a persistent, per-symbol LIBRARY of nightmare tick sets
  ("создать базу тиков ночных кошмаров") — a reusable, catalogable store
  of synthetic stress splices, not a one-off ad-hoc generator invoked
  fresh each time. Should be selectable as a launch-time mode (**V**
  below) once it exists.
- **C3 Event calendar** — **BACKLOG** (P3).

## D. Campaign wrapping

- **D1 BSGS cycle** (3mo → valid → extend) — **BACKLOG** (P2). Distinct
  from **D1a walk-forward testing** (2026-07-11 addition, ≈TESTER_CONCEPT
  §Г1's IS/OOS ½/⅓/¼ split): BSGS iteratively GROWS a window from a
  validated 3-month seed; walk-forward runs FIXED-size rolling
  train/test folds and reports EACH stage plus a summary. Related, not
  the same tool. **PARTIAL, not pure backlog**: `python_bridge/
  walkforward.py` already has `generate_folds()`/`WalkForwardFold`/
  `sub_period_boundaries()` — fold generation exists; wiring it into a
  full campaign flow with a per-stage + summary report does not appear
  to yet (worth confirming before assuming scope).
- **D2 "Unfinished cards" audit** — **BACKLOG** (P2). Directly needed for
  scenario #7 (cheap discovery of interesting-but-incomplete cards, a
  list for the user to mark, then an overnight campaign to finish them)
  and #8 (pause/dump progress, free the machine, resume next night — the
  pause/resume half already exists in A1; the "which cards were
  in-flight" bookkeeping for a clean resume does not).
- **D3 Sampler choice** (NSGA-II option) — **BACKLOG** (P3). User added
  (2026-07-11) a specific reference for a genetic/BGA algorithm:
  mql5.com/ru/articles/14040 — not reviewed yet, log here for whenever
  D3 gets scheduled rather than fetching it speculatively now.
  **Note**: the underlying capability already SHIPPED, built as part of
  **I1** rather than D3 itself — `optimize_supervisor_config_fast.py`'s
  `make_sampler()` / `--sampler nsga2` gives a real `optuna.samplers.
  NSGAIISampler`. No head-to-head comparison campaign has been run yet
  (see I1's own "infra shipped, not yet a validated win" note), which is
  the part still actually BACKLOG here.
- **D4 Catalog cleanup by core version** — **PARTIAL**. `core_sha256` is
  already in every card's provenance (`python_bridge/provenance.py`);
  filtering by it is a plain SQL query against `registry.sqlite3`, no
  dedicated script/command exists yet.

## E. Catalog analytics

- **E1 The "Nevod report"** — **DONE** v1 (`python_bridge/reporting/`,
  `python_bridge/report.py::compute_metrics`). Full MT5-equivalent
  metrics table, piggy-aware balance curve, seismo score, MT5
  verification block, initial-equity drawdown extension. NOT done:
  history-quality section wiring into the report (the gap detector
  shipped 2026-07-11 in `tick_cache.py`, but check whether
  `reporting/builder.py` surfaces `.quality.json` yet — verify before
  assuming it's in the rendered report).
- **E2 Symbol gap score** (price-gap stats, distinct from the py-vs-MT5
  verification gap) — **BACKLOG** (P3).
- **E3 Stress-star / fragility (D3a)** — **DONE**
  (`scripts/stress_star.py`, `_xau.py`). Per-axis ± step + random cube,
  robust card, "wide mountain" selection. NOT done: pair-heatmap matrix
  visualization and fANOVA param-importance row (D3б in TESTER_CONCEPT,
  deferred to the future analyzer).
- **E4 Tick top-up + integrity (History Quality %)** — **DONE**
  (2026-07-11, `tick_cache.py` gap detector + `mark_verified`/`top_up`,
  `scripts/patch_tick_gaps.py`). This closes the HIGH-importance MT5-gap
  item from TESTER_CONCEPT §2.

## F. NEW items surfaced by the acceptance scenarios (not yet in TESTER_CONCEPT's backlog)

- **F1 Trading-block-window optimizer — DONE (2026-07-12)**:
  `python_bridge/trading_block_optimizer.py` + `scripts/optimize_trading_blocks.py`.
  Architecturally B4 with the axis swapped: real Optuna search over the
  trade-window GATING fields (weekly `trade_start/end_*` + one
  `intraday_stop_trade_window1_*` slot by default — the full 86-field
  window catalog is exposed via `ALLOWED_BLOCK_FIELDS` for an explicit
  opt-in), applied to a caller-chosen leg subset, scored by re-running
  the whole basket. **ONE shared schedule per trial across every applied
  leg** (not independent per-leg schedules) — relies on Optuna's
  same-name-same-bounds `suggest_*()` call being idempotent within a
  trial; the agent didn't trust this from memory, wrote a live smoke
  test against this project's pinned Optuna version, and kept it as a
  permanent regression guard (`test_optuna_suggest_is_idempotent_within_a_trial`)
  in case a future Optuna upgrade ever changes that contract silently.
  Single-objective (`recovery_factor`) — no second seismo axis, unlike
  B4 (the scenario's own "minimize DD, maximize profit" reads as one
  combined goal here, not two to balance).
- **F2 Add-on-grid trigger by percentile-of-hang-duration — DONE
  (2026-07-12)**: `python_bridge/addon_grids.py::percentile_hang_threshold()`
  + `scripts/addon_experiment.py --percentile-threshold`. "Classic" (for
  percentile purposes) means `close_reason` is one of `tp`/`ct_noloss`/
  `daily` — the strategy's own normal close paths — verified against
  every real `close_reason` value the engine actually assigns
  (`engine/tick_core.py`), not guessed. Deliberately NOT filtered by
  duration or knee-count (would be circular / conflates a different
  heuristic). Derives the threshold from the SAME pass-1 run
  `addon_experiment.py` already does over the requested window (the
  "fresh reference run" fallback the spec allows when no catalog history
  exists) — pulling from PRIOR catalog runs instead is a documented,
  unbuilt follow-up, not attempted here (scope: param_hash matching +
  cross-document cycle aggregation). `--min-hours` (fixed) stays the
  default for backward compatibility; the new behavior is opt-in.
- **F3 $1000-step deposit constraint**: not a standalone item, but a
  hard constraint on B2's binary search and B3's restart economics —
  noted here so it isn't lost when those get built.

## G. GUI requirements (2026-07-11 addendum — user is still adding ideas, expect more edits)

**Trial GUI — v1 built 2026-07-12** (`gui/server.py` Flask backend +
`gui/static/{index.html,app.js}` frontend, `python gui/server.py` then open
`http://127.0.0.1:8787/`). Explicitly a FIRST DRAFT for "тыкать и шлифовать"
together, not a claim against G1-G6 below — it wires real data into 4 of
the 9 mockup windows (evolved from the approved system-grey skeleton, same
CSS/drag/tab/rename chrome, kept verbatim):
- **Картотека**: real `catalog.all_runs()` browse + O1/O2 query (multi-
  symbol/date, sorted) via `query_catalog()`, O3 gap→ticket button wired to
  `not_tested_row_to_ticket()` + real queue enqueue. Distinguishes
  "в картотеке" (browse row, metrics never looked up) from a query-mode
  "pruned" match (test_run exists but every metric is null - margin_check
  rejected the trial) from a real result - found and fixed during testing,
  the naive version mislabeled all 2500 browse rows as "pruned".
- **Очередь задач**: real `QueueStore` list/status + cancel/pause/resume/
  requeue, polled every 5s.
- **Сценарии и заметки**: real `ScenarioRegistry` create/list/launch
  (enqueues a real "campaign" ticket) and real `notes.py` get/save.
- **Запуск оптимизации**: enqueues a real "campaign" ticket (symbol/dates/
  n_trials). **Known limitation, not hidden**: the ticket type only takes a
  coarse `full_recipe` bool (`manager/task_types.py::_campaign`), not
  `scenario_to_optimize_kwargs()`'s full per-field recipe/`active_fields` -
  a scenario with a non-default recipe launches with the project's
  standard recipe via the queue, not its exact recorded settings. The
  "Реализм"/"Критерии" tabs and active-fields checkboxes are still the
  static mockup (visually present, not wired) - next iteration.
- **NOT wired yet** (still the static mockup content, visibly so):
  Мониторинг прогона (needs a live per-tick push channel, this IS **G5**),
  Корзины (needs `basket_builder.py` orchestration wired to real catalog
  configs), Отчёт (needs E1's report builder called from a route), Проверка
  в MT5 (needs `verify_mt5` ticket wiring + the W1/W2 compatibility gate),
  Комьюнити (Phase 2, correctly still locked).
- Tested: `tests/test_gui_server.py` (14 tests, isolated tmp catalog/queue/
  notes via monkeypatched module globals, real `RunCatalog`/`QueueStore`
  objects underneath — not mocked), plus manual verification against the
  REAL `run_catalog/` (2500-card `EURUSD_v5_fullcosts` browsed/queried
  correctly) via headless Chrome screenshot + DOM dump. Full suite
  730/730 passing after merge. `_catalog_path()` blocks path traversal —
  confirmed Werkzeug's routing already rejects a `/`-based attempt (404
  before reaching the route), but a Windows backslash traversal
  (`..\..\secrets`) survives routing as one opaque segment and needs the
  explicit `normpath`/`startswith` guard - verified this guard is real,
  not dead code, by hitting it directly.

**Trial GUI — window-manager + classic-app chrome added 2026-07-12**
(`gui/static/winchrome.js`, new file — pure UI plumbing, no fetch calls,
loaded before `app.js`), all per explicit user requests while working
autonomously:
- **Uniform sortable columns**: every `<th data-key data-type="num|text">`
  in the Картотека and Очередь задач tables is click-to-sort — numeric
  columns default to descending (largest first), text columns to ascending
  (A-Z), a second click flips direction, blanks always sort last regardless
  of direction. `window.NevodSort.attach()`/`.sort()` is generic (comparator
  over an accessor function, not a DOM-text parser — sorts real
  `recovery_factor`/`priority` values, not the formatted "−12.4%" string) so
  the next table added later reuses it instead of a bespoke sorter.
- **Resizable + snapping windows**: a bottom-right resize handle per
  window, clamped to a `min-width`/`min-height` set per window (matched to
  each window's real content, e.g. Картотека's 9-column table needs more
  than Очередь задач's 4-column one) via CSS `min-width`/`min-height` as a
  hard backstop regardless of the JS math. Both drag and resize snap
  ("клеить") to any other window's edges or the desktop bounds within a
  10px threshold — one shared `snapPosition()`/`snapSize()` used by both
  gestures, not two divergent implementations.
- **Layout persistence**: `localStorage` auto-save/restore across reloads,
  File→"Экспортировать конфигурацию…"/"Импортировать конфигурацию…" for a
  real downloadable/loadable JSON file, Окно→"Восстановить исходное
  расположение" resets to the positions captured at first page load (before
  any restore/user edit) — captured once, not re-derived from CSS.
- **Windows-logic menu bar**: Файл / Правка / Вид / Вставка / Окно /
  Справка (added **Окно** beyond the user's literal list — cascade/tile/
  window-list is its correct classic-Windows home, not View's). Вид gets
  one checkable show/hide item per window (auto-generated from the real
  window list, not hand-maintained). Content is real where the underlying
  action already exists (layout save/export/import, cascade/tile, jump-to-
  scenario/notes) and explicitly disabled+labeled "скоро" where it doesn't
  yet (Правка has nothing to wire — no find/undo exists — Вставка's "Новая
  гипотеза" has a backend but no dedicated panel yet) — per the user's own
  instruction, content fills in "как заработают" (as features come online),
  not faked now.
- **Картотека's Фильтры tab rewired into a cascading picker** (explicit
  user ask): Брокер dropdown → С/По даты (native `<input type="date">`
  calendar pickers, used everywhere a date range exists in the app,
  including Запуск оптимизации's dates — the user's ask was app-wide, not
  Картотека-only) → one-or-more Тикер dropdowns ("+ Добавить тикер" adds
  more), all populated from the CURRENT catalog's own real cards
  (`catalog.all_runs()`'s `broker`/`symbol` fields), not a hardcoded list.
  A live "доступно тикеров в базе: N" counter updates on broker change.
  **Real gap found and worked around**: `query_catalog()` has no broker
  dimension at all — `broker` lives on the top-level catalog document, not
  inside `config`, so it never reaches a query result row (verified by
  reading `query.py::_row_for_match` directly, not assumed). Broker
  filtering is therefore enforced CLIENT-SIDE, cross-referencing each query
  result's `run_id` against the already-fetched browse listing's
  `run_id→broker` map — documented in `app.js`, not silently approximate.
- Verified via headless-Chrome DOM dump against the live server/real
  catalog (not just code review): confirmed the broker dropdown populated
  with the real `BrokerR Ltd (BrokerR-ECN)` value, the symbol dropdown
  correctly narrowed to that broker's real tickers, the live counter text,
  and exact expected counts of generated sort-arrows (12) and per-window
  View-menu items (9) — caught that a naive DOM-dump text search
  over-counted both by double-counting the CSS selector text also present
  in `--dump-dom` output, not a real bug, before concluding either number
  was correct.

**Trial GUI — charts, classic window controls, parameter picker, informer
added 2026-07-12** (same session, continued autonomously per explicit
follow-up requests):
- **Classic minimize/maximize/close trio** on every window (was: minimize
  only). Maximize fills the current scrolled viewport of the desktop (not
  the full 2180×1520 canvas — would need scrolling to see, defeating the
  point) and remembers exact pre-maximize geometry; double-click the
  titlebar also toggles it. **Close is NOT the same state as minimize** —
  found via direct user feedback ("нажимаю крестик, окно не закрывается,
  пропадает содержимое"): close now fully hides the window
  (`display:none`), minimize still collapses to a visible titlebar strip —
  distinct CSS classes (`.closed` vs `.minimized`), both restorable via
  chip/Вид-menu. **Вид-menu checkbox also fixed to match**: unchecking now
  calls the same full-hide path as ✕, not minimize — a second instance of
  the same bug the user caught, fixed the same way.
- **Taskbar chip activity indicator**: a pulsing green dot on a window's
  chip when real queue work tied to that window is `running` (`campaign`/
  `bench` → Запуск оптимизации + Мониторинг прогона, `verify_mt5` →
  Проверка в MT5, anything else → Очередь задач so nothing running is ever
  invisible) — driven by the same 5s queue poll already in place, no new
  endpoint. `prefers-reduced-motion` respected.
- **Scrollbar-reflow fix**: hovering/scrolling Картотека's list was making
  the window's width visibly jitter (`scrollbar-gutter: stable` on
  `.win-body` — the vertical scrollbar was reserving/releasing layout width
  inconsistently).
- **Terminal-grade equity/balance charts** (`gui/static/chart.js`, new,
  Canvas 2D, no charting library): real date/value axes sized to the
  actual data range, gridline toggle, resize-responsive (`ResizeObserver`,
  redraws when its container stretches), hover crosshair + value tooltip,
  double-click → larger modal view (reuses a new generic `NevodWM.
  openModal()`, also the parameter picker's host). Backend:
  `GET /api/catalog/<name>/card/<run_id>/curve?kind=balance|equity`
  (`gui/server.py::build_curve()`) reconstructs a balance step-curve from
  a card's persisted per-cycle `close_time`/`profit` (same math as
  `reporting/builder.py::_balance_curve_png`, just against catalog data
  instead of live engine objects — no re-run, no tick-cache access) and an
  equity curve by adding the persisted hourly long/short floating curves
  on top — both **confirmed never persisted for older/legacy docs**, in
  which case the endpoint returns 404 with an honest message rather than a
  fabricated flat line. Wired into the Отчёт window (was 100% static
  mockup): "Открыть" in Картотека now opens a real report (title/period/
  metrics/chart from the actual doc) instead of jumping to notes — notes
  got their own dedicated 📝 button so that action isn't lost. MT5-
  compatibility badge honestly shows "н/д" (W1/W2 flag doesn't exist yet)
  rather than a fabricated "совместим".
- **MT5-style optimization parameter picker** (explicit user ask: "как в
  MT5 — выбрать параметр, текущее значение, старт, шаг, конец диапазона").
  New PUBLIC library function `search_space.py::param_catalog(symbol,
  baseline=None) -> list[dict]` — one row per `TUNABLE_FIELDS` entry
  (182), reusing `suggest_config()`'s own bounds-resolution chain
  (`_bounds_for()`, `_ENUM_CHOICES`, the 4 coupled/probe-gated fields'
  hardcoded literal bounds, now factored into `_SPECIAL_BOUNDS` so both
  places share one source) so this can't silently drift from what a real
  campaign would sample — verified 0/182 fields unresolved. Served via
  `GET /api/params?symbol=`. GUI: replaces the old fake 5-checkbox "Ручки
  перебора" row in Запуск оптимизации with "Параметры оптимизации" → a
  "Выбрать параметры…" button opening a filterable, checkable 182-row
  table (real current value, EA name, Старт/Шаг/Конец editable for numeric
  fields). **Field SELECTION is real and wired end-to-end**: checked
  fields become `active_fields`, threaded through a real, already-existing
  CLI flag (`optimize_supervisor_config_fast.py --tune`) via a small
  `manager/task_types.py::_campaign()` extension — confirmed with a
  dedicated test that `--tune` is correctly built or correctly omitted.
  **Edited Старт/Шаг/Конец values are NOT yet wired** — no campaign-level
  custom-bounds override mechanism exists server-side (`suggest_config()`
  always resolves its own bounds internally); captured in the picker for
  review, explicitly not silently dropped. Also added, per user request:
  a "только MT5-совместимые стратегии" checkbox above the picker,
  correctly disabled+"скоро" (same W1/W2 gap as the report's compat badge)
  since nothing computes that flag yet.
- **Found, not fixed (out of scope, flagged for later)**: `manager/
  task_types.py::_campaign()`'s pre-existing `tune_ladder` arg emits
  `--tune-ladder`, a CLI flag `optimize_supervisor_config_fast.py` does
  NOT define (only `--tune` exists) — any ticket with `tune_ladder: true`
  would fail with an argparse error. Currently unreachable (nothing sets
  it, confirmed by repo-wide search) so not user-facing today, but a real
  latent bug — left alone rather than guessing the intended "ladder
  fields" semantics while already mid-way through an unrelated feature.
- **Информер window** (10th window, explicit user ask): catalog/queue
  summary dashboard, tile visibility configurable via checkboxes in the
  window itself. Backend `GET /api/catalog/<name>/stats`
  (`gui/server.py::catalog_stats()`) — `total_cards` (cheap `all_runs()`
  count), `stale_over_30d` (N1's `find_stale_run_ids(stale_after_days=30)`,
  reused as-is), `red_ocean_approx` (a single indexed SQL aggregate,
  `recovery_factor<=0` — **an approximation of ROADMAP.md M4's real
  "stopped-out/blown-deposit" definition**, since `stopped_out` only lives
  inside each card's JSON doc, not the summary SQL table a 2500-card
  catalog needs to stay fast — labeled "оценка" in the UI, not presented
  as the exact M4 metric). "Копилка"/"безлимитный депозит" completion
  counts the user asked for come back `null` with an explanatory note
  instead of a fabricated number — M1's 3-run standard format (ROADMAP.md
  §M1) has no tracked concept in the schema at all yet, this isn't a
  wiring gap to quickly close. Queue-derived tiles (идёт/в очереди/
  готово) reuse the existing queue poll, no new endpoint.
- Full suite 748/748 passing after this wave (was 730). Determinism gate
  re-run (touches `manager/task_types.py`, campaign-adjacent) — bit-exact.

**Trial GUI — parameter picker unified with real Setka .set-file
naming/order/categories 2026-07-12** (explicit user request, same
session): `search_space.py` gained `_SETKA_ORDER` — the real field
order + section grouping of an actual Setka v1.43 `.set` file (`sets/
5-коленные сеты/EA_-_Setka_v1.43_-...set`, read directly, not guessed),
14 categories (Фильтры входа / Контроль по просадке (guards) / Сетка /
Лот / Тейк-профит / Вход без индикатора / Гэпы / Фильтр объёма /
Расписание ×5 / Прочее). `param_catalog()` now returns rows SORTED by
that real order (sell-block-then-buy-block per category, matching the
file's own layout) and each row carries `setka_name` (the real B_/S_
-prefixed `.set` input name, e.g. `"S_GridStep"`) and `category`.
`ea_name_for()` gained a regex resolver for the 80 IntraDay window
fields (previously unresolved - a real gap, not by design) plus 11
newly-added `_GLOBAL_EA_NAMES` entries (gap_control, schedule fields,
etc.) — **confirmed exactly 5 fields have no real Setka name at all**
(the ADX pair + probe fields, genuinely Nevod-only inventions, verified
by grepping every `.set` file in the repo for ADX/probe input names and
finding none) — those get their own `NEVOD_ONLY_CATEGORY` and, in the
GUI, **no checkbox at all** (not opt-in/opt-out — structurally can't be
"optimized" in the Setka sense, per the user's own framing, which also
doubles as a first-cut MT5-compatibility signal: a selection touching
only real-Setka-named fields is inherently exportable, one touching a
Nevod-only field never is).

GUI picker: category header rows, `setka_name` as the primary displayed
name (python field name moved to a hover tooltip), boolean/enum
"Значение" cells are now real `<select>` true/false or choice dropdowns
(previously plain text) - edited baseline values are captured for review,
same "not yet wired to a launch-time override" honesty already applied to
edited numeric ranges. Bottom-right live combination count + theoretical
ETA (see **J2** above). "Готово" syncs "Число прогонов" to the computed
exhaustive combination count instead of leaving a stale/arbitrary default.

12 new/updated tests (search_space + one pre-existing staged_search
assertion corrected — it had asserted the OLD, incomplete IntraDay
behavior as if it were intentional). Full suite 755/755, determinism gate
bit-exact (search_space.py is engine-adjacent).

**Trial GUI — Мониторинг прогона column/filter chrome added 2026-07-12**
(explicit user request, same session): a generic right-click context-menu
primitive (`NevodWM.contextMenu()`, winchrome.js — reusable, not
Мониторинг-specific) wired to two menus: right-click the table header
toggles column visibility (checklist, stays open across clicks); right-
click the row list opens quick filters ("Нет трейдов"/"Убыточные"/
"Просадка выше порога"/"Низкий коэффициент Шарпа", each hiding matching
rows) plus "Настроить фильтры…" opening a threshold-editable panel
(reuses `NevodWM.openModal()`). Column vocabulary is `report.py::
compute_metrics()`'s real scalar output keys (net_profit, both recovery_
factor/max_drawdown/ulcer_index/martin_ratio pairs — balance vs mark-to-
market equity — profit_factor, expected_payoff, sharpe_ratio, z_score,
stopped_out), not invented names, per the user's "пихай туда все метрики
что есть". **Still operating on illustrative mock trial rows** — this
window has no real data source at all yet (**G5**'s live per-tick push
from a running campaign is the actual prerequisite, still open) — the
column/filter/threshold MECHANISM itself is real and will carry over
unchanged once G5 wires a live trial stream in, only the row source
changes. No Python changes this wave (pure frontend), full suite
unaffected (755/755).

**Trial GUI — Картотека card-detail drawer + real Setka/Nevod/HTML export
added 2026-07-12** (explicit user request, same session): clicking a new
"ℹ" action on any catalog row slides out a panel attached to the right
edge of the Картотека window (height-matched via `getBoundingClientRect()`,
repositioned reactively on drag/resize via a `MutationObserver` on the
window's own `style`/`class` attributes, closes itself if that window is
minimized/closed) with human-readable sections (basic fields, scores,
each `test_runs[]` entry, the full `config` dict) plus three real export
actions:
- **Экспорт в Setka (.set)** — `set_converter.py::export_to_set()` (P3,
  already built), gated by a NEW real compatibility check,
  `search_space.py::setka_incompatibility_reasons(cfg)`. NOT a
  placeholder: reuses the exact 5-field Nevod-only classification
  `param_catalog()` already established, refined to what actually
  matters for export — `use_adx_gate`/`use_probe` are the real ON/OFF
  gates (`policy.py:28` genuinely branches trading decisions on
  `use_adx_gate`); the underlying threshold VALUES only matter while
  their gate is on, so a config with the gate off isn't flagged just for
  carrying a leftover non-default threshold. **`use_adx_gate` defaults to
  `True`, so the common case is genuinely incompatible today, not a rare
  edge case** — surfaced honestly (button disabled + the real reason
  text), not hidden. Enforced server-side too (409 on `/export/set`), not
  just a disabled button.
- **Экспорт в файл настроек Nevod** — P4's existing logic (`scripts/
  export_nevod_config.py`, `{"symbol": ..., **doc["config"]}`) inlined as
  a route instead of shelling out to the CLI script.
- **Открыть как HTML в новой вкладке** — a NEW, deliberately simpler
  self-contained report (`gui/server.py::catalog_card_report_html()`):
  metrics table + full config dump + a REAL live chart (embeds chart.js,
  fetches the already-built `/curve` endpoint client-side). Deliberately
  NOT E1's full `reporting/builder.py::build_html()` — that one needs
  rich data (`mt5_verification`, ledger fields, real `LegReport`/cycle
  OBJECTS) essentially no catalog card actually carries, which would mean
  a page of "нет данных" placeholders instead of an honest simpler one.
7 new tests (compat + both export routes + the HTML route), full suite
764/764, determinism gate bit-exact (set_converter.py is engine-adjacent).

**Trial GUI — Верификация результата в MT5 (renamed from "Проверка в
MT5") added 2026-07-12** (explicit user request, same session):
- **Real backend gap closed first**: `scripts/verify_catalog_run.py`
  (P2's real MT5-dispatch script, fixed earlier this session) previously
  only PRINTED its real MT5 result to stdout/the ticket's captured log —
  never persisted it. Now appends a real `engine="mt5"` `test_run` to the
  catalog (`--no-save` to opt out) — this is what makes an actual
  Nevod-vs-Setka comparison buildable at all, not GUI-only plumbing.
  **Found and fixed the same day it would have been introduced**:
  `report.html`'s single "show the overall-latest test_run" logic would
  have silently HIDDEN the `engine="python"` entry the moment a
  `engine="mt5"` one landed — now shows every engine's latest entry plus
  a real side-by-side comparison table (common numeric metrics, computed
  discrepancy % per row) whenever both exist. Regression-tested.
- GUI: window renamed, EA name / tester path fields remembered
  (localStorage) — **honestly NOT wired to the actual verification
  script** (`manager/task_types.py::_verify_mt5()` takes only `run_id`/
  `catalog_dir`, confirmed by reading it, no EA-name/path flag exists at
  all) — disclosed in code comments, not silently implied to do
  something. "Обзор" uses the File System Access API
  (`showDirectoryPicker`) where the browser supports it, falls back to a
  manual text field otherwise. "Запустить проверку" enqueues a REAL
  `verify_mt5` ticket; completion is detected via the existing 5s queue
  poll (no new polling loop) and triggers the real comparison render
  in-window, with actions: open in a new tab / save (native
  `showSaveFilePicker` where available, `<a download>` fallback) / send
  to personal notes (existing notes API) / export as Setka `.set` / export
  as Nevod JSON (both reuse this session's export routes, still gated by
  the real compatibility check). The Отчёт window's previously-inert
  "Проверить в MT5" button now really jumps here with `run_id` pre-filled.
- **Default export filename** uses a fixed `тикер_датарендж_ddN_sharpeN`
  pattern (the pattern the user asked for) — **making the pattern itself
  user-configurable is explicitly deferred, per the user's own
  instruction** ("Настройку дефолт-имени сделать отдельной опцией...
  займемся позже") — logged here as the task, not built this wave.
- 2 new regression tests (verify_catalog_run.py's real-MT5 dispatch path
  itself stays untested per this project's existing convention for that
  class of script — needs a live MT5 terminal, same reasoning already
  applied to every other script in this family). Full suite 765/765,
  determinism gate bit-exact (verify_catalog_run.py is engine-adjacent).

**Trial GUI — Справка glossary added 2026-07-12** (explicit user request):
Справка → «Глоссарий (что где работает)» — a per-window/per-menu snapshot
of what's real vs mock vs unbuilt, as of this date (`app.js::
GLOSSARY_HTML`). **Deliberately static content, not auto-generated from
the DOM** — the user explicitly asked it NOT be rewritten alongside every
future edit ("не надо глоссарий переписывать с каждой правкой, только по
моей команде — экономим токены"). Future sessions: only touch
`GLOSSARY_HTML` when the user asks for a refresh, not as a side effect of
other GUI changes. No Python changes, no new tests (static content), full
suite unaffected (765/765).

**Trial GUI — Картотека overhaul, real MT5 broker detection, user
profiles added 2026-07-12** (explicit user request, single dense wave):
- **Real MT5 broker/ticker detection**: new `GET /api/mt5/detect` opens a
  REAL `mt5.initialize()` connection to whatever terminal is running
  (confirmed live against the actual BrokerR-ECN demo terminal —
  `<MT5_TESTER_HOME>`), returns `account_info().company/server` as the broker
  label plus every `symbols_get()` entry with real specs (digits, spread,
  contract size, volume min/max/step, swaps, currencies). Wired to a new
  "Определить вашего брокера" button in Картотека → Фильтры: on click,
  populates the Брокер filter (adding the option if new), refreshes every
  ticker `<select>` on the page, and stamps a spec tooltip on each ticker
  option. Same data also seeds Запуск оптимизации's ticker list. Real bug
  found+fixed en route: `SymbolInfo` has no `.symbol` attribute, only
  `.name` — caught by the live connection test, not guessed.
- **Menubar auto-close bug fixed**: `Вид` (and every other) menu was
  closing itself after every single checkbox toggle because the
  outside-click listener was bound to `document` with no target check —
  any click bubbling up, including a checkbox INSIDE the open menu, closed
  it. Fixed to `!menubar.contains(e.target)`, so a menu now only closes on
  a genuine outside click, matching what the user asked for.
- **Картотека's Список tab fully rebuilt** onto the same real
  right-click column-toggle / row-filter mechanism already proven in
  Мониторинг прогона (`CATALOG_METRICS`/`CATALOG_DEFAULT_COLS`/
  `catalogColState`/`CATALOG_FILTER_DEFS` mirroring `MONITOR_*`) — the
  previous static 6-checkbox header was decorative (toggling did nothing);
  now genuinely adds/removes 18 possible columns including the new **Ник**
  column (replacing the old always-on user-id column) and a renamed
  **MT5-совместимы** column. Six of the eighteen (`profit_factor`,
  `expected_payoff`, `z_score`, `stopped_out`, `seismo`, `mt5_compat`) are
  honestly rendered as "—" with an explanatory tooltip — confirmed by
  reading `catalog/query.py::_row_for_match()` that `query_catalog()`
  genuinely has no data source for them today; not faked, not hidden.
- **`worker_identity.json`'s existing `nick` override** (a real,
  pre-existing mechanism in `python_bridge/provenance.py`, previously
  unused — the auto-generated nick was `user@hostname`) set to `badsanta`
  so this user's own future runs stamp under that nickname.
- **Note button (📝) fixed**: previously wrote/read the note correctly but
  never showed/fronted/scrolled the "Сценарии и заметки" window itself, so
  clicking it appeared to do nothing whenever that window was
  minimized/closed/off-screen — now uses the same show+front+scrollIntoView
  pattern as `openReport`/`openCardDrawer`. The icon itself now highlights
  (real `/api/notes` index lookup, not a placeholder) whenever a note
  already exists for that run.
- **Card drawer config now Setka-ordered**: reuses `param_catalog()`'s
  real 14-category Setka field order (already built for the export
  feature) instead of an alphabetical dump, with the 5 genuinely
  Nevod-only fields (no `setka_name`) falling after every real Setka
  field. `report.html`'s config table got the identical treatment.
- **Export filenames unified**: both card-drawer export buttons
  (`.set`/Nevod JSON) now go through the one `suggestExportFilename()`
  pattern (`тикер_датарендж_ddN_sharpeN`) instead of the browser's default
  `run_id`-based name, via `downloadWithSuggestedName()` +
  `showSaveFilePicker` where available.
- **Приоритет dropdown** added to Запуск оптимизации (Низкий/Обычный/
  Высокий/Высший → real `-5/0/5/10`, `QueueStore.add()`'s pre-existing
  `priority` param, not new plumbing) — Очередь задач already sorted by
  it.
- **User settings / profiles**: window layout, Картотека/Мониторинг
  visible-columns + active-filters + thresholds, and the last-selected
  broker are now captured into one settings object
  (`captureUserSettings()`), auto-saved every 20s + on `beforeunload`, and
  auto-restored on load — wrapped in a full named-profile system
  (`localStorage`, `nevod_profiles_v1`) reachable at Файл → Профили (a
  checkable flyout listing every profile, switch-on-click) → «Настроить
  профили…» (a modal to rename/delete/set-default). "Current profile" and
  "default profile" were deliberately unified into one pointer
  (`nevod_current_profile_v1`) rather than two separate concepts, since
  switching a profile is meant to both apply immediately and persist as
  what loads next session.
2 new tests (`/api/mt5/detect` real-shape success + 503-unreachable path,
using a fake `MetaTrader5` module — same convention as every other
MT5-adjacent test in this suite). Full suite 767/767, determinism gate
bit-exact (`search_space.py`/`verify_catalog_run.py` touches this wave
were engine-adjacent only, already covered by an earlier gate run this
session).
**Deferred, not started this wave**: bulk 2-3 month test-data generation
across 4-5 tickers (some Setka-compatible, some not) — the user asked for
this explicitly but it needs a real mechanism decision first (how to
force a FIXED `use_adx_gate` value through the campaign queue, since
`active_fields` today only controls which fields get searched, not a
baseline override) before it can be built, not just launched.

- **G1 Full control-surface parity** (hard constraint, not a feature to
  schedule): the GUI must expose every knob reachable from CLI/CP, no
  subset. This falls out for free IF the library-first convention
  ([[setka-gui-bookmarks]]) is actually kept — GUI and CLI/CP are both
  thin wrappers over the same functions — but it needs to be an explicit
  acceptance check per feature, not an assumption. Add "GUI parity" to
  the definition-of-done for every future backlog item once GUI work
  starts.
- **G2 Terminal-grade charting**: real resolution + gridlines like a
  trading terminal, not a toy chart. Current state: E1's Nevod report
  renders STATIC inline-SVG charts (`reporting/builder.py`,
  `_balance_curve_png`) meant for a printed/PDF document. The GUI needs
  an INTERACTIVE charting layer (candlesticks, equity/balance curves,
  zoom/pan) — a step up from the report's static images, likely a
  different rendering path even if it reads the same card data.
- **G3 N-dimensional math-harness visualization**: this IS TESTER_CONCEPT
  §Д3б ("visualizing the n-dimensional space in the campaign report":
  pair-heatmap matrix C(n,2) with median + p10/worst-of aggregates,
  one-dimensional "star" profiles, Optuna fANOVA param-importance as the
  first row, parallel coordinates) — that item was scoped as "the
  interactive analyzer, later." The user's ask promotes it from deferred
  to active GUI scope. `sensitivity_analysis.py` is the existing seed
  (one-dim profiles); the pair-heatmap and parallel-coordinates views are
  net-new rendering, not net-new computation. **Refined (2026-07-11): must
  update LIVE while a campaign runs**, not just render post-hoc over a
  finished catalog — same "streaming" requirement as **G5** below,
  shares a data-refresh mechanism with it.
- **G5 Live results table (2026-07-11)**: a table that fills in with
  trial results AS THEY COMPLETE during a running campaign, not just
  after it finishes. Needs a push/poll channel from the running
  Optuna/dispatch process to the GUI — new plumbing, not just a
  rendering change.
- **G6 Live mid-campaign parameter editing (2026-07-11)**: while a
  campaign is running, "freeze" a parameter currently being optimized,
  or change its step/range — ETA and remaining-trial count (**J2**)
  recompute accordingly. Changes go through a confirmation pop-up before
  applying. **Real risk, not just a UI feature**: mutating the search
  space of an ALREADY-RUNNING Optuna study is exactly the kind of
  non-stationary-search-space change that TESTER_CONCEPT §Д3в's original
  deferral worried about ("breaks trial determinism and campaign
  comparability") — the SAME open question already logged under **H1**
  applies here too (does scoping the change to one parameter avoid the
  problem, or just shrink it?). Resolve H1's determinism question once,
  it answers both.
- **G4 Multi-criterion strategy search (checkbox UI)**: search/rank the
  catalog (or drive a new campaign) by ONE OR SEVERAL criteria selected
  via checkboxes, instead of a single blended scalar. This directly
  answers TESTER_CONCEPT's open "composite optimization criterion —
  discuss" row: the resolution the user is describing is Pareto-style
  multi-objective browsing in the UI, not a hand-tuned composite formula.
  Ties to **D3's NSGA-II sampler option** (Optuna's multi-objective mode
  needs a compatible sampler) — D3 stops being "P3, do if curious" and
  becomes a dependency of G4.
  Context given by the user: MT5's own 3D result visualization was
  already judged confusing rather than informative in earlier discussion
  — G3/G4 are the deliberate alternative (2D pair-heatmaps + explicit
  multi-objective selection instead of one tangled 3D scatter).

## H. Knife-edge / sign-flip swing methodology (un-defers part of §Д3в)

The project's defining fragility: changing ONE parameter can flip a
result from profitable to unprofitable (documented instances: v5's
adx_release cliff ≈15.47, LAB_MANUAL.md; XAU's fragile neighbor axes,
`run_catalog/STRESS_STAR_*`). TESTER_CONCEPT §Д3в ("swing during
optimization... deliberately DEFERRED: expensive, breaks trial
determinism and campaign comparability") shelved the general version of
this. The user's refinement is narrower and specifically un-defers it:

- **H1 Targeted correlated-parameter swing**: for parameters actively
  being tuned by a campaign, add a SMALL trial swing of only their
  RELATED/correlated parameters (not a full jitter of every fixed
  input) — study when and why the sign flips, document the instances,
  and develop a methodology/algorithm to exploit the phenomenon
  deliberately instead of only avoiding it. This differs from **E3
  stress-star**, which is a POST-HOC probe around a finished candidate
  used to SELECT AWAY from fragile points ("wide mountain, not the
  peak"). H1 is proposed as a LIVE, IN-CAMPAIGN diagnostic aimed at
  eventually riding a cliff on purpose when its structure is understood
  — a genuinely new research direction, not just more stress-testing.
  Open engineering question carried over from the original deferral:
  does a scoped swing (few related params, not all fixed params) avoid
  the "breaks trial determinism/comparability" problem that killed the
  general version, or does it reintroduce it at smaller scale? Needs a
  design pass once the correlated-parameter graph is known (which
  parameters even count as "related" to a given tunable — this may fall
  out of I1's importance analysis below).

## I. Optimizer scaling — GATE before full-knob campaigns

The core was extended so EVERY EA-marked-optimizable knob becomes
tunable, not just the pre-2026-07-11 set of 7 base + 6 ladder = 13
(LAB_MANUAL.md §Search space). **Settled 2026-07-12**: TUNABLE_FIELDS is
now 182 (re-audited directly against `logic/defines.mqh`, including the
`##number##` macro-generated IntraDay/TradePause/NewPositionPause
blocks a first pass missed); OpenFirstOrderTF/VolCandleTF remain
deliberately excluded (timeframe selection); AccountGuards fields exist
in the space but the fast Python worker PERMANENTLY cannot sample them
(`run_interleaved()` requires zero execution delay on both sides,
`tick_core.py:2103`, incompatible with the fast path's realistic
50-200ms delay — an architectural trade-off, not a gap to design
around) — I1 should plan around "fast worker = 182 fields minus
guards/timeframe, slow real-MT5 optimizer = the full set including
guards" as the stable, final shape, not a transitional one. This is a
much bigger search volume and slower Optuna (curse of dimensionality,
more correlated dims, likely costlier trials if new knobs touch more of
the engine). **"Optimization of the optimizer" needs to happen BEFORE
full-knob campaigns are attempted** — this is a hard prerequisite, not a
parallel track, because campaigns run on the exploded space would
otherwise burn compute without converging.

- **I1 Meta-optimization design — DONE 2026-07-12.** Full ranked
  comparison in `OPTIMIZER_SCALING_DESIGN.md` (repo root), backed by real
  fANOVA on the two fANOVA-capable studies on disk (`BURNIN_EURUSD`
  87 trials, `BURNIN_GBPUSD` 99 trials — both pre-expansion 7-field
  space only), a real sensitivity re-check on `EURUSD_v5_fullcosts`
  (2485 trials, reproduces STATE.md's known findings quantitatively),
  and author-armed evidence coverage across all 182 fields (84/182 have
  nonzero `harvest_optimization_ranges.py` evidence). Ranking:
  1. **Staged/hierarchical search — primary answer, ship it.**
     `python_bridge/staged_search.py`: `field_importance_proxy()` (real
     author-armed n_armed(Y) counts per EA field, all 182 fields
     covered, 0.0 for unevidenced ones — not dropped, just sorts last),
     `study_importance()` (real fANOVA from an existing study when one
     exists), `merged_importance()` (folds measured fANOVA in in favor of
     the proxy wherever both exist), `plan_stages()` (chunks
     TUNABLE_FIELDS into `active_fields`-sized stages by importance,
     `guard_*` fields default to a trailing stage since the fast worker
     can't sample them at all — see the gate note above). Zero new
     orchestration code: this is `search_space.py`'s existing
     `active_fields`/`baseline` mechanism, automated — an operator runs
     stage 0, takes its winner via `SupervisorConfig.load_best(symbol)`,
     feeds it as stage 1's baseline, etc. Independently validated:
     `plan_stages()` reproduces `search_space.DEFAULT_ACTIVE_FIELDS`
     from the live evidence, not just from memory.
  2. Sampler choice — infra shipped, not yet a validated win.
     `optimize_supervisor_config_fast.py` gained `make_sampler(name,
     seed)` / `--sampler {tpe,nsga2,cmaes,qmc}` (default stays `"tpe"`,
     bit-identical to the prior hardcoded call — confirmed via
     determinism gate). No head-to-head comparison campaign has been run
     yet; that's deliberately deferred until staged search has actual
     mileage. **Caveat for future use**: resuming a campaign with a
     different `--sampler` than it was started with silently switches
     strategy rather than erroring — an operator footgun to watch for,
     not yet guarded against in code.
  3. Warm-starting — precondition met (`param_hash` stability,
     2026-07-12), not built. Real candidate once staged search needs a
     cold-start cost cut.
  4. Importance-pruning as a *standalone* freeze-and-drop step — demoted;
     folded into staged search instead (a low-importance field still
     gets searched eventually, just later, rather than permanently
     frozen off evidence that's often 0.0-by-absence rather than
     0.0-by-measurement).
  5. Trial-cost/dispatch re-check — deferred, no new-knob slowdown
     evidence yet to act on.
  `search_space.py` gained `ea_name_for(cfg_field)` (public EA-name
  lookup reusing `_bounds_for()`'s resolution chain — the identity
  signal 1 above needs); `scripts/harvest_optimization_ranges.py`'s
  aggregation loop was extracted into `aggregate_all()` (pure refactor,
  `main()`'s CLI output unchanged, verified by diff). 716/716 tests
  passing (2 pre-existing skips), determinism gate bit-exact after
  merge.

## J. ETA prediction & pre-campaign cost estimation

Extends A1's already-noted-but-undone "ETA v2" (TESTER_CONCEPT §7: a
work-unit duration predictor from a trial's PARAMETERS, self-trained on
finished cards' `elapsed_sec`) with a concrete calibration plan and a
new user-facing deliverable.

- **J1 Trading-frequency calibration runs**: deliberately run passes
  across a range of trading frequency (grid_step/mult/etc. combinations
  that are known to produce very different cycle counts — e.g. the
  BENCH_XAU_GRID 360-point sweep is a precedent for this kind of
  systematic sweep) specifically to measure how trial duration scales
  with how much the bot actually trades. This is the calibration data
  ETA v2's predictor needs — right now A1's ETA is a flat median-by-type
  estimate (LAB_MANUAL §А1: "ETA from median durations of same-type
  cards"), not parameter-aware.
- **J2 Pre-campaign cost projection**: when the user is choosing which
  parameters to optimize (which knobs + ranges, in CLI, CP, or the
  future GUI), automatically project (a) how many trials the search will
  need and (b) approximate wall-clock time on the CURRENT hardware/worker
  pool — surfaced BEFORE the campaign launches, not after. Depends on J1
  (duration-from-parameters model) and K2 below (knowing actual current
  worker capacity, not a hardcoded --max-workers guess). Directly a G1
  parity item once GUI work starts: CLI/CP get a printed estimate, GUI
  gets a live-updating one as knobs are toggled. Also directly useful to
  **I1** (meta-optimization): a live cost projection is what makes
  "is this search space too big" an answerable question instead of a
  guess discovered only after Optuna is already running slow.
- **J2 GUI half — DONE 2026-07-12, deliberately naive.** The parameter
  picker's bottom-right shows a LIVE combination count (exact: product of
  each checked field's (end-start)/step+1, exhaustive-grid style, same
  number MT5's own optimizer tab would show) and an ETA using a single
  hardcoded placeholder constant (`THEORETICAL_SEC_PER_TRIAL = 3`, not
  measured) — explicitly labeled "теоретич." in the UI, per the user's own
  framing ("пока теоретический, позже сделаем ETA умным"). This is
  exactly the "GUI gets a live-updating one as knobs are toggled" half of
  J2 above — the REMAINING gap is J1's real parameter-aware duration
  model (this placeholder is flat-rate, not trained on `elapsed_sec` at
  all) — swapping it in only needs `app.js::THEORETICAL_SEC_PER_TRIAL`
  replaced with a real predictor call once J1 exists, the live-recompute
  wiring itself doesn't change.

## K. Remote worker scaling

The current worker pool is exactly two machines (local + FARMNODE,
`--max-workers`/`--remote-max-workers` passed by hand on every campaign
launch — LAB_MANUAL.md's entry-point examples). The user wants this
generalized to an arbitrary/growing set of remote machines. Two concrete
mechanisms to build for that, both explicitly named by the user:

- **K1 Tick-cache seeding + keep-fresh (extended 2026-07-11)**: this was
  already flagged as deliberately deferred in the 2026-07-11 tick-cache
  work (STATE.md FINDINGS LEDGER): "no worker fetches independently,
  ever... `rsync -a --update tick_cache/ worker:.../tick_cache/` after a
  top-up is the whole mechanism — not built yet, no worker to push to."
  The user now extends this: on joining, a worker states ITS broker and
  gets that broker's ticks loaded; from then on the tick base is kept
  current the same way N keeps result cards current — **weekly**
  top-ups, not one-time seeding. AND: with many workers, delivery must
  be QUEUED/rate-limited so it doesn't saturate the distribution
  channel — this maps cleanly onto **A1's existing queue** (`fetch_ticks`
  is already a declared task type — LAB_MANUAL.md — though today it
  means "this machine fetches from ITS OWN MT5"; a new "push/serve a
  window to worker W" task type is the missing piece, dispatched through
  the SAME priority queue rather than inventing a second one).
  **RESOLVED (2026-07-11) — supersedes TESTER_CONCEPT §8's "DATA AND
  BROKERS" decision.** The 2026-07-10 stance ("ticks are NOT
  distributed... EVERYONE'S brokers DIFFER — that is not noise, it is a
  MEASUREMENT") is retired: the user decided ticks must be IDENTICAL for
  everyone — the very possibility of per-broker divergence is what
  forces a single-source-of-truth model, not something to preserve as
  data. TESTER_CONCEPT.md's §8 text has been annotated in place to point
  here instead of being silently left to contradict this.
  **New mechanism ("лазейка" — the hash-check loophole)**: a worker
  fetches ticks from ITS OWN broker as before, but that fetch is now a
  VERIFICATION input, not an independent data source:
  1. worker computes a hash over its fetched window (hash + symbol +
     date_from/date_to as the comparison key);
  2. checks that hash against the central/pool cache's hash for the same
     (symbol, window) — a cheap exchange, no bulk transfer;
  3. match → worker's copy is confirmed identical, done, no data moves;
  4. mismatch → the CENTRAL copy wins — the pool pushes its canonical
     ticks to the worker, overwriting the divergent local fetch.
  This is what actually reconciles with the earlier queueing concern:
  the expensive/bandwidth-heavy path (full-window push) should be the
  RARE case (mismatches only), so the FIFO/queue requirement mainly
  gates that path, not the cheap hash-check traffic.
  **First-time-miss RESOLVED (2026-07-11)**: on a first-time miss (base
  has nothing for that symbol/window/broker yet), the BASE fetches it
  and hands it to the worker — the worker's own parallel fetch is never
  promoted to canonical. Over time the base's collection accumulates
  full coverage of the community's major brokers this way — every
  broker gets fetched into the base exactly once, by whoever asks for it
  first, and every worker after that is served from the base. Minor
  mechanic still unspecified (not blocking, just note it for whenever
  this gets built): the base fetching "a broker it may not itself have
  an account on" implies either the base holds a small farm of demo
  accounts across major brokers, or the worker's own connection is used
  as the actual data path with the base only recording/verifying the
  result — doesn't change the roadmap-level design above either way.
  **Refinement (2026-07-11)**: the worker does NOT copy ticks into its
  own `tick_cache/`-style store — it operates against its broker's OWN
  local data folder in place, to save disk space on the worker's
  machine (no duplicate copy of data MT5 already holds locally). The
  hash-check against the central base (above) is still how correctness
  gets verified; what changes is that a MATCH means "keep using your
  broker folder as-is," and a MISMATCH presumably still means "central's
  canonical copy wins" — but it's now unclear whether that means writing
  a new local copy after all (defeating the space-saving intent) or
  something else (e.g. the worker's engine reads directly from central
  over the network for just the diverging window). Needs a design pass:
  does "use the broker folder" hold even through a mismatch, or only in
  the common match case?
- **K2 Worker ETA rating (capability probe)**: a new worker runs a
  standardized calibration pass in AUTOMATIC mode and reports its rating
  back to the head machine (the one running the manager daemon).
  Currently there is no such probe — `bench` is a manager task type but
  it runs a specific experiment script (`bench_xau_grid.py`), not a
  generic capability benchmark, and `dispatch.py`'s local/remote slot
  counts are hand-specified per launch (`local_workers`, `max_workers`
  params), not self-reported. K2 needs either a dedicated lightweight
  probe (a handful of reference trials, timed) or a repurposing of the
  bench mechanism, whichever is cheaper — a design question for when
  this is scheduled. Feeds directly into J2's cost projection (real
  capacity instead of a manually typed guess) and into `dispatch.py`'s
  slot sizing (today static per invocation; K2 makes it discoverable).
  This is the near-term, "I bought another machine" version of the
  community-pool worker-reputation idea already sketched in
  TESTER_CONCEPT §8 (that one is for external/untrusted machines and
  needs fraud-resistance; K2 is for machines the user owns and trusts —
  much simpler, no duplication/quarantine logic needed).
  **Refined (2026-07-11): adaptive/online calibration instead of (or
  alongside) a one-shot synthetic probe** — give a new worker a SMALL
  number of real tasks first, measure actual completion time, size
  further feed depth proportionally, rather than requiring a dedicated
  benchmark pass up front. Rating gets RECALCULATED whenever the
  worker's resource profile changes — explicitly named case: attaching a
  worker-bot extension (**Q2**) changes capacity, so the rating that fed
  it must be re-measured, not assumed stale-but-fine.
- **K3 Capability-proportional feed sizing**: don't hand a slow worker
  10,000 trials if that's a month of work — feed depth should scale with
  K2's (adaptive) rating. `dispatch.py` already HAS a related knob
  (`feed_ahead` — "how many jobs may sit in the remote pipeline beyond
  running slots," currently a flat configured number for the FARMNODE
  feeder) — K3 turns that flat number into `f(K2 rating)` instead of a
  constant. Directly feeds **J2**'s cost projection (per-worker
  throughput is exactly what a wall-clock estimate needs).
- **K4 Reconnect reconciliation**: tying **R1/R2** (network fail-safe)
  together with the feed model — on reconnect, a worker must sync "what
  I already finished" against the shared queue's state BEFORE pulling
  more work, so the dispatcher doesn't think a locally-completed task is
  still outstanding, and the worker doesn't redo work it already has
  queued in its local outbox.

## L. Community hypothesis-testing UX (extends A2, pulls TESTER_CONCEPT §8's "horizon" nearer)

TESTER_CONCEPT §8 sketched a community pool as a distant "horizon" item
behind a binary release + fraud-resistance (duplication, canaries,
release-hash checks). The user is now specifying the day-1 UX for it
directly on top of **A2 (hypothesis registry)** — this pulls the pool
concept from "horizon" into near-term scope for the registry's design,
even though the fraud-resistance machinery in §8 can stay deferred until
actual external workers exist. (For the user's OWN machines the simpler
**K2** capability-probe applies; §8's duplication/quarantine layer is
specifically for untrusted external contributors.)

- **L0 Two coexisting modes**: the community/hypothesis flow (L1-L4, M)
  does NOT replace private use — the tester remains usable for the
  user's own optimizations and single ad-hoc runs, WITHOUT naming a
  hypothesis at all (user's clarification: "без указания гипотез" — no
  hypothesis field, not even an optional/empty one to skip). This is
  mostly already true today (A1 campaigns, `recompute_top.py`,
  `verify_catalog_run.py` etc. don't require a hypothesis) — the
  explicit ask is that the GUI/CP surface must keep BOTH paths
  first-class and structurally separate, not bury personal work behind a
  "join/pick a hypothesis" flow. Open question below on whether personal
  runs still feed the shared catalog (relevant to M4's red-ocean dedup
  and L4's points) or stay local-only.
- **L1 Hypothesis dashboard** ("sitting down at the tester, what do I
  see"): open hypotheses list, vote count per hypothesis, status (runs
  needed / done / in-progress / participant count / pool-performance —
  metric still to be designed, see below).
- **L2 Participant view**: once the user is participating in a
  hypothesis (as topic-starter OR worker — same view either role) the
  task-status list gets EXTENDED stats: a progress bar at minimum: the
  user flagged "think about what else is needed" — open, revisit once
  L1's data model exists (progress bar needs a countable unit of
  progress, which ties back to A1's ETA-v2 "progress in units of work"
  idea already noted in TESTER_CONCEPT §7).
- **L3 Role-based resource commitment**: topic-starter commits 100% of
  their machine's available power; a worker chooses how much to commit.
  This is a new parameter on top of **K2**'s capability rating and
  `dispatch.py`'s slot model — today slot counts are a flat
  per-invocation number, this adds a per-participant, per-role
  ALLOCATED FRACTION of that number.
- **L4 Rating/points system (v1, as specified)**: 0.1 rating points per
  worker-month of test-run time (counted per worker). Points are
  credited ONLY when the resulting card actually lands in the catalog —
  no credit for started-but-unlogged work (consistent with the project's
  existing "provenance card is the acceptance format" principle, §8).
  The user explicitly asked for proposals on where this goes next;
  candidate directions (not decided, for discussion):
  (a) weight by task difficulty/duration via J1's predictor instead of a
  flat rate, so many short trials can't out-earn one long valuable one
  (though the flat "per month of run-time" already scales with duration
  — may be redundant with (a), worth checking before adding it);
  (b) a bonus for runs that specifically CLOSE a hypothesis or complete
  an M3/D2 "unfinished" card, rewarding useful contribution over raw
  compute;
  (c) tie points to the §8 duplicate-match reputation once external
  workers exist — a new/unverified worker's points could be provisional
  until enough duplicate checks confirm their results are trustworthy;
  (d) a visible leaderboard/rank as a GUI (G-series) element once one
  exists.

- **L5 Participant profile ("личное дело")**: every participant gets a
  profile — stats on their catalog contributions, hypothesis
  participation, voting history. This is the natural home for L4's
  points/rating display and needs to exist before L1's dashboard can
  show "who voted" meaningfully. Implies a REGISTRATION/ACCOUNT system
  (nickname assigned at signup — user's own words re: **S1** below) that
  isn't scoped as its own item anywhere yet — it's the shared
  prerequisite under L5's profile, **Q1/Q2**'s role assignment, **S1**'s
  chat identity, and **K**'s "whose worker is this" ownership. Worth
  naming explicitly once any of these gets scheduled, rather than
  discovering it's missing mid-build.
- **L6 Vote weight tied to rating**: votes on hypotheses (L1) are not
  flat one-person-one-vote — weight scales with the voter's rating.
  Raises the stakes on L4's anti-gaming question: rating now controls
  GOVERNANCE (vote weight), not just a leaderboard, so option (c) from
  L4 (gate a new/unverified worker's rating behind duplicate-match
  reputation before it counts for much) matters more than it did as a
  cosmetic ranking.
  **Naming clash to avoid**: there are now two different "rating"
  concepts in this roadmap — **K2**'s capability rating (raw machine
  speed, feeds dispatch/ETA) and **L4/L6**'s contribution/reputation
  rating (feeds points + vote weight). Keep them as two distinct fields
  even if a UI shows both on the same profile — a fast machine
  contributing junk shouldn't out-vote a slow machine contributing
  verified-good data.

## M. Card-format completion ("добор хвостов" — filling in tails)

A new function alongside hypothesis verification: bringing existing
cards up to a still-being-designed STANDARD FORMAT. Draft minimum
contents per bot-config X (user's words, format explicitly WIP):
1. A run across the FULL tick history with an "infinite" balance
   (~$1M) — establishes the bot's actual capital requirement, unbounded
   by margin/stop-out.
2. A run at $10,000 balance, WITHOUT the piggy bank.
3. A run at $10,000 balance, WITH the piggy bank.
4. If a user ran the SAME set "for themselves" with a different
   balance, that report is pinned to the card too, not discarded —
   **data-first**: the project is deliberately collecting unique
   statistics, no run gets thrown away for being non-canonical.

Sub-items:
- **M1 Standard-format definition** — the FINAL "what counts as
  complete" question is still open (window default, whether #4's pinned
  non-canonical runs matter for completeness), but the core 3-run PYTHON
  check itself is now IMPLEMENTED and automated (2026-07-12, explicit
  user request + confirmed scope: "python-проходы, быстрые... MT5 -
  кому надо, тот сам прогонит в частном порядке"):
  `python_bridge/catalog/standard_format.py` defines completeness as all
  three of infinite-balance (deposit≥$500k)/no-piggy-$10k/piggy-$10k
  PYTHON test_runs present — MT5 verification is tracked as a SEPARATE
  `has_mt5_verified` signal, deliberately NOT required for completeness
  (a manual, per-user action, not part of the automated flow).
  `scripts/run_fixed_pass.py` runs one such pass on an EXISTING card's
  config via the SAME `supervisor_worker.run_one_trial()` every campaign
  trial uses (not a new engine path); `scripts/complete_card.py` runs
  whichever passes are still missing then promotes the card. Both are
  real queue task types (`fixed_pass`/`complete_card`,
  `manager/task_types.py`). Known simplification (disclosed in
  `run_fixed_pass.py`'s own docstring): "infinite balance" reuses the
  card's EXISTING test window rather than a true full-tick-history range
  (no tick-cache coverage-range helper exists yet) — same window, just a
  much larger deposit.
- **"Личный прогон" / RunCatalog visibility (2026-07-12, new — not
  previously in this roadmap, folds into M1)**: ad-hoc/"ковыряние"
  launches (a NEW checkbox in Запуск оптимизации, works for both a
  single trial and a multi-trial personal search) get
  `visibility="personal"` by default — held OUT of the shared картотека
  listing (`gui/server.py::catalog_cards()` now filters to
  `visibility="catalog"` by default, `?include_personal=1` bypasses it)
  — UNLESS the result is red-ocean (`recovery_factor≤0`, same threshold
  `catalog_stats()`'s `red_ocean_approx` already used), which
  auto-publishes immediately via the exact same `create_run`/
  `add_test_result` pipeline as any other card (full description by
  construction, not a stripped record — the user's own "проверь, чтобы
  шли с полным описанием" ask is satisfied structurally, not by a
  separate check). Non-red-ocean personal cards accumulate in the
  Информер window (`GET .../personal_pending`, filtered to the current
  `worker_identity.json` nick) with a real "завершена/неполная" flag per
  card, plus a "сделать проходы завершенными и отправить в картотеку"
  button that queues one `complete_card` ticket per pending card.
  **Параметры → Настройки автоматизации…** (new top-level menu, new
  modal): "автоматически доделывать карточки" (auto-enqueues
  `complete_card` for every new personal card without the button, deduped
  client-side per session) + an adaptive-vs-manual priority pair for
  those auto-tickets (adaptive: `-5` if the queue has other pending/
  running tickets at creation time else `0`, computed once per ticket,
  not a live requeue; manual: the same 4-tier dropdown Запуск
  оптимизации already uses). Both settings persist in `localStorage`
  (`nevod_automation_settings_v1`), separate from the profile system
  (a global preference, not a per-view layout setting).
  Картотека also gained 4 new real, toggleable columns fed by the same
  `standard_format.py` aggregate: **Безлимитный баланс** / **С копилкой**
  / **MT5-проверен** (has an `engine="mt5"` test_run — distinct from the
  existing static `use_adx_gate`/`use_probe`-based "MT5-совместимы"
  compatibility flag) / **Завершена (M1)**. 27 new tests across
  `store.py` (visibility/deposit/ledger_sweep schema + migration),
  `standard_format.py`, `complete_card.py`, `task_types.py`, a pure
  `_is_red_ocean()` unit, and `gui/server.py`'s new/changed routes. Full
  suite 794/794, determinism gate bit-exact. `catalog_stats()`'s
  previously-`null` "копилка"/"безлимитный депозит" Информер tiles are
  now real counts too (cards missing that pass), not placeholders.
- **M2 Capital-sufficiency report, wired into the launch-time
  pre-filter**: the card should carry BOTH the calculated (theoretical
  `minimum_safe_deposit`, already planned for the Д1 Nevod report per
  TESTER_CONCEPT §4а) AND the actual/observed capital need from M1's
  run #1. The user wants this same calculation embedded into the
  PRE-FILTER that runs before a launch — **the user explicitly asked to
  be brought back to a dedicated discussion of the pre-filter itself**
  (already implemented — `python_bridge/margin_check.py`, referenced
  from `supervisor.py`/`optimize_supervisor_config*.py`/the engine's
  `tick_core_fast*.py`/`take_profit.py`/`settings.py` — touches the
  engine, not purely a tester-side filter, worth knowing before that
  conversation). **Flagging here as a promised follow-up, not resolving
  it now** — revisit when the user is ready to go deep on it
  specifically.
  **Named field added (2026-07-11)**: the core currently applies a
  rougher filter — "Старик's Model"-based balance-sufficiency check.
  This value goes on the card as its own named metric: **"требования к
  балансу по Модели"** (balance requirement per the Model) — sits
  alongside `minimum_safe_deposit` as a SEPARATE, distinctly-labeled
  number, not merged into it (two different methodologies, both worth
  keeping visible for comparison). See **V4** for the launch-time
  on/off toggle for this specific filter.
- **M3 Non-default-run auto-flagging**: a set run with a non-default
  window/balance that produces an "interesting" result gets marked
  incomplete and offered to that user AND the community to finish. This
  is a specific trigger rule feeding **D2**'s unfinished-cards audit —
  "interesting" still needs a definition (same open question already
  logged under D2/A2 below).
- **M4 "Red ocean" catalog-first dedup**: stopped-out / blown-deposit
  cards are explicitly valuable negative-space data ("статистически red
  ocean"). Before starting ANY run (campaign trial or manual), the
  tester should check the catalog FIRST for an existing card at the same
  config+window+recipe and reuse it — both to skip configs already known
  to fail, and to avoid ever recomputing an already-finished pass.
  Generalizes TESTER_CONCEPT §8's "canaries" idea (there scoped as
  anti-fraud for external workers) into a core efficiency feature for
  every run, local or remote. Needs **D4** (core-version-aware
  filtering) to matter — a card computed on a pre-extension core
  shouldn't be silently reused as equivalent to a post-extension one.
  Also directly relevant to **I1**: skipping known-bad configs across
  STUDIES (not just within one Optuna study, which already avoids
  re-sampling within itself) is real compute saved once the search space
  is large.

## N. Catalog freshness — self-maintaining cards

Confirmed (user, 2026-07-11): ALL runs land in the shared catalog,
including private L0 work — so the real problem isn't visibility, it's
STALENESS. The user's mechanism: a "green" reference card ages; once a
relevance-decay threshold passes (3 months in the example — TBD whether
that's fixed or per-symbol), a ticket to run the missing period gets
added to the task list AUTOMATICALLY. If the missing period's trading
characteristics land within tolerance of the original card, the card
becomes current again. If a user's action touches a stale card, the
catch-up run happens transparently, charged to that user's own
resources. "The catalog takes care of staying current by itself."

- **N1 Staleness detection**: per-card check of window-end vs. today;
  past the threshold → relevance-decay flag. Needs the threshold itself
  decided (see open questions) and a place to store it (registry.sqlite3
  schema addition).
- **N2 Auto-generated extension tickets**: on staleness, automatically
  `queue add` (A1) a new task TYPE — "extend this card's window to
  present" — distinct from D2's manual "unfinished, please complete"
  audit: N2 is TIME-triggered and automatic, D2 is
  incompleteness-triggered and currently human-curated (scenario #7:
  "list for the user to mark").
- **N3 Opt-in auto-absorb checkbox**: a worker/user setting — "when
  looking for work, also pull catalog-freshness upkeep tickets" (not
  literal wording, per the user). This is a dispatch PREFERENCE next to
  **L3**'s resource-commitment slider — freshness tickets can be picked
  up by volunteers, not just the card's original owner.
- **N4 Re-validation / drift check**: compare the extension period's
  trading characteristics against the original card's (which metrics,
  what tolerance — open question, likely reuses A3's seismo components
  plus recF/DD/trade-count as the "fingerprint"). Within tolerance →
  card goes back to current/green. Outside tolerance → undefined by the
  user yet: does it become a new hypothesis candidate (A2), trigger a
  review flag, or something else? Open question below.
- **N5 Self-funded catch-up runs**: if ANY user action depends on a
  stale card (using it in a basket build, or **M4**'s red-ocean dedup
  reusing it as a ready-made result), the catch-up run is scheduled
  automatically and charged to that user's own allocation — the
  dependency is invisible until the compute cost shows up. **M4 MUST
  check card freshness before treating a catalog hit as "done, don't
  recompute"** — this is a hard dependency, not just a related item:
  M4 without N is a correctness bug (silently reusing stale results).
- **Connection to D4 / the ongoing core extension**: staleness has (at
  least) two independent axes — TIME (the data/period is old, N's
  primary case) and CORE VERSION (the engine itself changed —
  `core_sha256`, D4). Right now, mid-extension (STATE.md: "CORE STATUS:
  REOPENED"), EVERY existing card is about to become core-stale on top
  of whatever time-staleness it has. Worth deciding whether N's
  mechanism generalizes to cover both axes with one staleness model, or
  whether core-version staleness needs its own (probably much blunter —
  "re-run everything" rather than "extend the missing tail") handling.
  Flagging now because it's directly relevant to the ROADMAP being
  written WHILE the core is being rewritten, not a someday concern.

## O. Catalog browser (data-grid UX)

The user's summary: "обвязка картотеки данных должна быть как у
современной базы данных" (the catalog's wrapper should feel like a
modern database browser). Concrete requirements given:

- **O1 List view with toggleable columns — DONE (CLI/CP level).**
  `scripts/query_catalog.py --columns` (its own docstring already claims
  "O1/O2/O3/G1"): open the catalog as a list; checkboxes turn columns
  on/off — named examples: date added to catalog, user, statistical
  indicators (open-ended — likely maps to whichever metrics
  `report.py::compute_metrics`/the card schema already expose, exposed as
  pickable columns rather than a fixed table). GUI-level column-toggle
  rendering still waits on G1, same as O3's row-button wiring below.
- **O2 Sort + filter — DONE (CLI/CP level).** `scripts/query_catalog.py`'s
  repeatable `--symbol SYMBOL:FROM:TO` (multiple tickers/ranges in one
  query — the EURUSD + AUDGBP 2022 example is two `--symbol` flags in one
  invocation) plus `--sort-by`/`--descending`, over
  `python_bridge/catalog/query.py::query_catalog()`. GUI-level rendering
  still waits on G1, same as O1/O3.
- **O3 Missing-data → one-click task — DONE 2026-07-12 (CLI/CP half).**
  `python_bridge/catalog/query.py::not_tested_row_to_ticket()` is the
  ONE shared "gap → task" conversion function, reused by N2's automatic
  staleness trigger (confirmed by reading both call sites, not just the
  agent's claim) — no duplicate implementation. `query_catalog()` marks
  a gap row "не тестировалось" per the O3 spec. Still owes the GUI
  row-button wiring once **O**'s catalog browser itself exists — that
  part waits on G1, same as O1/O2. This is the MANUAL/interactive
  counterpart to **N2** (which does the same gap→task conversion
  automatically on staleness decay).
  Also a **G1 parity** item: CLI/CP need an equivalent (a query command
  that reports "not tested" for a gap and can enqueue the same task from
  the command line, not just from a GUI click).

## P. Per-card actions (from a catalog row/O-browser entry)

Four actions the user wants available on any catalog entry:

- **P1 Full report (PDF/HTML)** — **DONE**, this is exactly **E1**
  (`python_bridge/reporting/builder.py` + `report.py::compute_metrics`).
  Nothing new to build; just needs to be wired as a row-action button in
  **O**'s catalog browser once that exists.
- **P2 Validate the set in real MT5** — **PARTIAL**. The script exists
  (`scripts/verify_catalog_run.py`) and `verify_mt5` is already an A1
  task TYPE (LAB_MANUAL.md, "never preempted" — one terminal = one
  queue). What's missing is purely UI wiring: a row action in O's
  browser that enqueues the existing task, not new verification logic.
  **Gated by W1/W2 below (2026-07-11)**: only offer/run this action when
  the card is flagged MT5-compatible — don't let a user trigger a
  doomed verification on an unverifiable config. **2026-07-12: also
  fixes a real dead-code bug** — `scripts/verify_catalog_run.py` had been
  silently broken (crashing on every call) since the 2026-07-11 buy/
  sell-independence refactor, constructing `SupervisorConfig` with kwargs
  that no longer exist; rebuilt on `load_best()`'s tolerant per-field
  pattern, verified against the real `run_backtest_pass()` signature.
- **P3 Export to a native Setka .set file — DONE 2026-07-12.**
  `set_converter.py::export_to_set(cfg) -> str` (reuses the existing
  `per_side_tester_inputs()`/`global_static_overrides()` mapping
  functions rather than re-deriving field names, so import/export can't
  silently drift apart), `scripts/export_set.py` CLI. Round-trip tested:
  `convert(parse_set_file(export_to_set(cfg)))` reconstructs every field
  exactly.
- **P4 Export to "Nevod format" for the live bot** — the "export the
  config" slice is **DONE 2026-07-12** (`scripts/export_nevod_config.py`
  serializes a `SupervisorConfig` to the JSON/YAML shape a future live
  executor would read). **Known limitation, checked and low-risk**: the
  catalog card's stored `doc["config"]` is only the `TUNABLE_FIELDS`
  projection, not a full `SupervisorConfig` dump (missing `symbol`/
  `timeframe`/`bars`/`adx_period`/probe fields) — verified this poses no
  practical risk today: `timeframe` defaults to `"H1"` matching
  `SupervisorConfig.load_best()`'s own existing convention, and `bars`/
  `adx_period` are never varied by any real campaign in this project.
  The live-bot EXECUTOR itself remains **BACKLOG, NEW SCOPE** — this is
  the first mention anywhere in
  the read project docs (LAB_MANUAL/STATE/TESTER_CONCEPT/TESTER_KNOBS/
  ENGINE_PARITY) of a live-trading bot distinct from the MT5 EA (Setka)
  itself. Confirmed: it's a STANDALONE executor OUTSIDE MT5 (no MQL5
  involved at all) that reads SupervisorConfig-shaped data directly —
  meaning "export to Nevod format" is likely close to "serialize
  SupervisorConfig to JSON/YAML," much cheaper than P3's .set export
  (no bot-native text format to reverse-engineer). The live bot itself
  (the executor that CONSUMES this format — connecting to a real
  broker, placing real orders, running the same engine logic live) is a
  much bigger, entirely separate project not otherwise scoped anywhere
  in this roadmap — P4 here is just "the catalog can produce the file
  the live bot would read," not "build the live bot." Worth its own
  PLAN_ document / dedicated conversation whenever the user wants to
  scope the live bot itself — out of this tester roadmap's scope.
  **Seed notes for that future document (2026-07-11, captured here only
  so they aren't lost, NOT scoped or ordered):** paired with MT5 for
  broker connectivity (reconciles with "standalone outside MT5" above —
  reads as "not an MQL5 EA," not "no MT5 involvement at all," likely a
  Python process talking to a running MT5 terminal the same way
  `mt5_feed.py` already does for the tester); must be maximally
  lightweight (target: cheap/small VPS, tight RAM/CPU); telemetry
  (reports its own state back somewhere); external steering — a neural
  net can nudge/adjust its live behavior from outside; maximally
  fault-tolerant. **Confirmed (2026-07-11): built on the EXISTING bridge
  and engine** (`python_bridge`'s `mt5_feed.py`-style MT5 connectivity +
  the same `python_bridge/engine/` trading logic that powers backtests)
  — not a ground-up rewrite; a lightweight live-execution shell around
  code that already exists and is verified. None of this is scheduled —
  it's a placeholder for whenever the user opens a dedicated live-bot
  conversation.

## Q. Two tester editions — admin (base) vs. user (participant)

- **Q1 Admin/base edition**: full authority — mark/edit/delete catalog
  cards, administer ratings (L4/L6), moderate the in-app chat (**S2**),
  presumably runs on whatever machine
  is acting as K1's "base" (single source of truth for ticks) too —
  worth checking whether "admin edition" and "K1 base machine" end up
  being the same role or two separate ones once this is designed.
- **Q2 User/participant edition**: lightweight — submits data to the
  catalog, receives/creates tasks (both **L0** personal work and
  **L**-series hypothesis work), can attach its own worker-bots to
  extend its own capacity — explicitly "as already implemented in this
  project," i.e. this is **K1/K2** (worker onboarding, tick seeding,
  capability rating) reused as-is, not a new mechanism. No admin
  capabilities.
- **Implementation shape**: this should be an AUTHORIZATION layer over
  the SAME library functions, not a second codebase — consistent with
  the library-first convention ([[setka-gui-bookmarks]], **G1**). G1's
  "GUI must match CLI/CP" parity rule now has a dimension: parity holds
  WITHIN a permission tier (admin GUI ≈ admin CLI ≈ admin CP; user GUI ≈
  user CLI ≈ user CP), not across tiers.
- **Q4 Hidden admin panel, separate from the main tester UI (user,
  2026-07-12)**: admin actions (card moderation, rating administration,
  **user/account creation** — the first concrete mention of what "the
  registration system implied by L5" actually DOES) live behind a
  SEPARATE, hidden panel, not as extra visible chrome/menus in the main
  tester window regular users open every day. Refines Q1's "authorization
  layer over the same library" into a concrete UI shape: same backend
  functions, but the admin surface is a DIFFERENT entry point (a hidden
  route/window), not conditionally-rendered widgets bolted onto the
  everyday view. G1 parity still holds (admin CLI/CP commands exist
  alongside the hidden panel, same functions underneath) — this only
  changes where the admin GUI surface lives, not whether it exists in
  all three forms.
- **Design tension to flag — CORRECTED (2026-07-12)**: earlier text here
  said "the catalog is NOT mutated," citing `recompute_top.py`'s
  sidecar-only convention. That's true for THAT specific tool (it never
  touches the original document), but it does NOT generalize to the
  catalog format itself — checked `catalog/store.py::_write_doc()`
  directly: a card genuinely mutates in place (its own comment: "каждая
  запись перепечатывает checksum (документ мутирует: test_runs
  дописываются, scores выставляются)"). Every write re-runs
  `provenance.seal()` (`python_bridge/provenance.py`), which OVERWRITES
  the card's `worker{nick, worker_id}`/`checksum`/`hmac` block with the
  CURRENT writer's identity — there is no history of prior states or
  prior authors, only "who last resealed the whole document." See **NEW
  ITEM** below — this is a real gap, not a hypothetical. §8's anti-fraud
  model quarantines mismatched cards rather than deleting them,
  preserving SOME audit trail at the pool level, but that's a different
  mechanism (external duplicate-checking) from an in-card change log.
  Genuine hard-delete would also complicate **K1**'s hash-based
  integrity model (what does "the base" hash-check against if
  admin-edited cards can silently change?). Worth deciding whether admin
  "edit/delete" means literal mutation/removal, or a moderation STATE
  (quarantine/hide/annotate) that preserves history — leaning toward the
  latter given the project's OTHER append-only conventions (task
  tickets, `PATCH_LOG.md`), even though cards themselves turned out NOT
  to be append-only today (see the correction above) — this is a real
  decision, not a detail, flagging rather than assuming it.
- **Q3 Card change history (NEW, 2026-07-12)**: `provenance.seal()`
  re-stamps `worker{nick, worker_id}`/`checksum`/`hmac` on EVERY write,
  overwriting whoever sealed the previous state — a card touched by two
  different people over time only ever shows the LAST one. Not a
  hypothetical: this directly breaks **L4/L6** (points/vote weight per
  contribution) the moment a card gets touched by more than one
  participant — credit would silently go entirely to the last writer.
  Fix shape (not decided): either an append-only list of past
  `{worker, checksum, timestamp}` seals kept ON the card (cheap, but
  grows the document), or a separate append-only log file per card/run
  keyed by run_id (keeps cards small, needs its own read path). Cheap to
  decide NOW, before **L**-series work depends on per-contribution
  attribution being accurate.

## R. Worker network fail-safe

- **R1 Continue-through-outage**: a worker that loses network keeps
  computing its already-assigned task(s) to completion instead of
  stopping. This is exactly why **K1**'s "worker reads its broker's own
  local tick folder, not a network stream" design matters — the data
  path is already network-independent once a task has started; R1 is
  really just "don't add a network dependency where one doesn't need to
  exist," not new infrastructure on the compute side.
- **R2 Local outbox + reconnect sync**: finished cards queue locally and
  get submitted once connectivity returns — needs a small persistent
  local queue (same file-based, human-readable philosophy as A1's
  ticket store) plus a retry loop. Distinct from the EXISTING power
  fail-safe ([[nevod_power_failsafe]] — `boot_recovery.ps1`, campaigns
  resume from the optuna journal after a REBOOT): R2 is about surviving
  a network PARTITION without restarting anything, the worker just keeps
  running and holds its results.
- Touches **O1**: the catalog browser's "date added" column should
  probably distinguish computed-at vs. submitted-at timestamps once
  delayed delivery is possible — a card can finish during an outage and
  arrive hours later.

## S. In-app chat

- **S1 General chat**: everyone posts under their nickname, assigned at
  registration — reuses the account system implied by **L5**, not a
  separate identity mechanism.
- **S2 Admin moderation**: the admin/base edition (**Q1**) gets message
  administration authority — extends Q1's existing authority list
  (mark/edit/delete cards, administer ratings) with "moderate chat."

## T. Personal notes ("личное пространство")

- **T1 Private per-card notes — DONE.** `python_bridge/notes.py::add_note()`/
  `get_note()`/`delete_note()`/`list_notes()` — the user attaches notes to
  a set/card, visible ONLY to them (not even to other participants viewing
  the same card in **L**/**Q2**'s shared views) — keyed by card ID.
- **T2 Local-only storage — DONE.** `notes.py`'s own module docstring
  states the design invariant explicitly and enforces it (never imports
  `catalog/store.py`/`catalog/hashing.py`/`catalog/freshness.py`, never
  writes into a shared catalog directory) — explicitly NOT part of the
  shared catalog/sync machinery, none of K1's hash-check, M4's dedup, or
  N's freshness tracking apply to this data, it never leaves the user's
  machine on its own.
- **T3 Import/backup — DONE.** `notes.py::export_notes()`/`import_notes()`
  — a portable export/import format so notes survive a machine change or
  get backed up outside the catalog's own mechanisms (which are the wrong
  tool here, per T2).
- Connects to **O1**: when browsing the catalog, "my note" is a natural
  candidate column — but it's a CLIENT-SIDE JOIN against T1's local
  store, not a field the shared catalog query itself returns.

## U. Optimization scenario format + scenario agent

A portable, shareable spec for "how a hypothesis gets tested" —
presumably: which parameters to sweep and their ranges, symbol/window,
run recipe (swap/commission/leverage/SO — LAB_MANUAL's "full recipe"),
success criteria. This is the actual work-order **L1**'s hypothesis
dashboard hands out; making it a first-class portable object is new.

- **U1/U3/U4/U5 — DONE (2026-07-12)**: `python_bridge/catalog/scenarios.py::ScenarioRegistry`
  + `scripts/scenario.py`. Third instance of the `kind`-discriminated
  JSON-document + `provenance.seal()` + shared `registry.sqlite3` pattern
  (`RunCatalog`, `HypothesisRegistry`, now `ScenarioRegistry`) —
  `"kind": "scenario"`. Schema: symbol/window/direction/n_trials/seed,
  `active_fields` (search_space.py's own vocabulary), `baseline_overrides`
  (diff-from-EA-default, same convention as `hashing.py::param_hash` —
  invariant to future TUNABLE_FIELDS growth), and a `recipe` dict whose
  keys match `optimize()`'s own kwargs 1:1 (a straight `**spread` turns a
  saved scenario back into a real campaign launch —
  `scenario_to_optimize_kwargs()`). `hypothesis_id` is OPTIONAL and
  never required to create/use a scenario — **U4 falls out of the schema
  for free**, no separate code needed. Deliberately excludes
  WHERE/HOW-it-runs fields (catalog_dir/scratch_dir/remote_*) — those
  are U2's concern (still backlog) and would make a shared scenario
  document point at one operator's machine. Three-kind coexistence
  (run + hypothesis + scenario cards sharing one directory) tested
  explicitly — the exact bug class `rebuild_index()` had once already
  (fixed 2026-07-12) did not reopen with a third kind.
- **U2 Distribution to workers**: a hypothesis's topic-starter (**L3**)
  hands the SAME scenario to participating workers so everyone tests the
  same thing comparably — fans out through **A1**'s existing queue, not
  a new distribution channel. Still BACKLOG (Phase 2, needs L3).
- **U6 Scenario agent (new entity, user flagged as needing real
  thought)**: request a scenario from an agent instead of hand-writing
  one. The user's own words: "скорее всего это будешь ты под промптом с
  правилами составления сценариев" — most likely Claude, operating under
  a documented ruleset, not a bespoke ML model. Concretely this means:
  (a) U1's schema needs to be precise enough to be a generation TARGET;
  (b) a written ruleset (a new doc, LAB_MANUAL-shaped but for scenario
  composition) needs to encode the project's standing constraints so
  generated scenarios don't violate them — e.g. Model=4-only
  ([[setka_tick_testing_requirement]]), 1:500 leverage
  ([[setka_leverage_requirement]]), the SEARCH_BANDS per symbol, and
  whatever **I1** decides about which knobs are safe to search jointly
  without exploding trial count. Not scoping the agent's implementation
  further here — flagging that it needs its own dedicated design pass
  once U1-U3 exist to generate FOR.

## V. Launch-time run/campaign configuration

Options the user wants selectable when starting an optimization —
mostly a UI-exposure task over capability that's a mix of DONE, PARTIAL,
and genuinely missing:

- **V1 Slippage/delay/requotes**: delay (0-200ms model) is already
  **DONE** per LAB_MANUAL's "full recipe." Slippage and requotes are
  TESTER_CONCEPT §Е4 candidates that were never given their own roadmap
  letter here — doing that now: slippage is **BACKLOG**, requotes is
  explicitly **low-importance** per TESTER_CONCEPT §2's gap table (the
  delay model was judged already more conservative). This whole
  cluster is a launch-time TOGGLE requirement once built, not new
  research.
- **V2 Piggy/normal mode toggle**: the piggy bank itself is **DONE** and
  already used throughout (ADX_AB_XAU, multicur reports compare
  piggy-ON vs. off) — V2 is purely "expose the existing toggle at
  launch time" (a **G1** parity item), not new engine work.
- **V3 "Nightmare mode" as a launch option**: select **C2**'s (once
  built) nightmare tick library for this ticker instead of real
  history. Depends entirely on C2 existing first.
- **V4 Toggle the "Model" balance-sufficiency filter on/off — DONE
  (2026-07-11)**: landed on the core-extension track as expected.
  `--skip-margin-check` on both `optimize_supervisor_config_fast.py` and
  `optimize_supervisor_config.py` (matches `supervisor.py`'s existing
  live-trading flag of the same name) bypasses `margin_check.
  check_both_sides` for the whole campaign — loud one-time warning
  printed, default stays False (unchanged behavior, per the user's
  "оставь их включенными как были пока").
- **V5 Toggle ADX on/off — DONE (2026-07-11)**: landed on the same
  track. `SupervisorConfig.use_adx_gate` (default True, unchanged
  behavior) is a REAL boolean gate — `policy.build_overrides()`'s trend
  kill-switch now checks `cfg.use_adx_gate and reading.is_trending`, so
  False disables the branch unconditionally regardless of the actual ADX
  reading (vol_ratio-based grid/lot scaling — a separate ATR-driven
  mechanism — is untouched). `--no-adx-gate` forces it campaign-wide on
  both optimizer scripts (a launch-time choice, same spirit as V2, not
  sampled per-trial by default — though it's still in `TUNABLE_FIELDS`
  for any caller that wants it genuinely per-trial-searched).
- **V6 Change leverage at launch (2026-07-11)**: leverage is already a
  CLI parameter today (`--account-leverage 500`, LAB_MANUAL's entry
  points) — so this is mostly "expose the existing parameter in
  GUI/CP too" (**G1** parity), not new capability. Worth flagging: the
  project has a STANDING RULE ([[setka_leverage_requirement]]) to
  backtest/optimize at 1:500 specifically, per the original author's
  guidance — "changeable at launch" should probably mean an explicit
  override action (maybe reuse **G6**'s confirmation-modal pattern),
  not a casually-adjustable default, so the standing rule doesn't get
  silently violated by a stray click.

## W. MT5 compatibility flag + connection security

- **W1 MT5-compatibility mark on every card**: not every config CAN be
  verified in real MT5 — the project's own extensions beyond stock
  Setka (piggy bank, ADX supervisor, K-symbol portfolio on one account,
  mid-run schedule changes, synthetic splices — TESTER_CONCEPT §2's
  "our extensions beyond MT5" list) have no MT5 equivalent. This is
  ALREADY a planned REPORT-level note (TESTER_CONCEPT §4а: "the
  mandatory verifiability notice... when the run mode is not
  reproducible in MT5 — the report says so explicitly instead of
  staying silent") — **W1 promotes it to a first-class CATALOG FIELD**
  (visible in **O1**'s browser as a column, not just buried in a
  rendered report), computed from the card's own feature flags
  (piggy/ADX/portfolio/splice/etc.) rather than hand-labeled.
- **W2 Pre-check gates P2**: don't let a user trigger a verify_mt5 run
  on a card W1 already knows is unverifiable — check before enqueuing,
  not after a wasted MT5 pass. Directly wired into **P2** above.
- **W3 Credential handling for the MT5 connection**: encrypted storage
  + fraud-resistant login/password fields for the MT5 account used in
  verification. **Worth a correction to the user's own framing**
  ("нужна защита от перехвата" — need protection from interception):
  in TODAY's architecture, the tester and the MT5 terminal run on the
  SAME machine and talk over the local `MetaTrader5` Python package (IPC,
  not a network hop) — there is nothing to "intercept" in that path
  right now. What genuinely matters today is ENCRYPTED-AT-REST storage
  (don't leave login/password sitting in a plaintext config file) —
  recommend an OS-level credential store (Windows Credential
  Manager via the `keyring` package) over hand-rolled encryption, it's
  the standard tool for exactly this and avoids inventing crypto.
  Encryption-IN-TRANSIT becomes a real requirement once **K**-series
  remote workers need MT5 credentials provisioned to THEM over a
  network — that's exactly TESTER_CONCEPT §8's existing "TLS transport"
  point, already planned there, not a new requirement — W3 should reuse
  that rather than designing a second transport-security scheme.
- **W4 EA responsiveness check with a configurable name**: mostly
  ALREADY BUILT — the existing tester_control health-check
  ([[setka_tester_control_recovery]], LAB_MANUAL's "MT5 terminal"
  section: fresh "[tester_control] started, watching" in the log +
  no stale unread command file) is exactly "ask if the EA is alive and
  check it responds." New bit: the EA's NAME itself becomes a
  user-facing configurable field rather than an assumed constant —
  small addition, not new infrastructure.
- **W5 "Don't minimize MT5" warning, in plain language**: this is
  ALREADY a known constraint ([[setka_mt5_minimize_freeze]] —
  minimizing the terminal64 window freezes Tester automation) but today
  it's only operator knowledge, not a user-facing message. The user
  asked for it phrased readably; draft for whenever this gets built:
  *"Пока идёт проверка в MT5, не сворачивайте окно терминала (кнопку
  «_» не нажимайте) — это остановит проверку. Переключаться на другие
  окна и программы можно свободно. Дождитесь сообщения о завершении."*
  Show this on/near **P2**'s row action, before the MT5 pass starts.

- **W6 Bundled "pocket" portable MT5 terminal + settings validator —
  DONE (2026-07-14)**: `python_bridge/pocket_terminal.py` (a real copy of
  terminal64.exe at `mt5_pocket/terminal64.exe`, .gitignore'd - MT5's
  `/portable` switch ties its data path to the exe's OWN folder, no
  separate "/datapath" switch exists, so a shared exe couldn't give
  project-local isolation - confirmed against MetaTrader5 Help's
  "Platform Start" page before building this), `GET /api/mt5/status` +
  `POST /api/mt5/pocket/connect` (gui/server.py), File → "Подключить
  встроенный MetaTrader 5…" (only enabled when nothing is already
  connected - menu item disables itself otherwise), a modal showing
  connection state + the settings check + an explicit demo-account
  warning, and an "MT5: …" badge in the topbar (green/connected,
  amber/warn for a REAL-money account or a low maxbars, red/not
  connected) - `is_demo` is a real structural check (ACCOUNT_TRADE_MODE),
  not just advisory text. Launch doesn't block waiting for login (unlike
  mt5_feed.py's restart_terminal_process(), which relaunches an already-
  configured terminal) - a fresh pocket terminal needs the user to log in
  by hand in the window that just opened; the GUI polls /api/mt5/status
  every 5s while that modal is open. Motivating incident the same day: `terminal_
  info().maxbars` (Tools > Options > Charts > "Max bars in chart") caps
  how far back `copy_rates_range` can serve ANY bar timeframe -
  completely separate from tick history's own (much larger) capacity -
  and its factory default (100_000) silently returns exactly ONE bar,
  no exception, for any historical range past ~16 months back. This
  setting lives in the terminal's own binary profile (not `terminal.ini`/
  `common.ini`/`settings.ini` - checked directly), so it can't be
  provisioned by dropping a config file into a fresh portable folder;
  it has to be set once via the GUI and can silently revert (terminal
  update, fresh install, settings corruption). A bundled pocket terminal
  doesn't remove that risk by itself - it just makes it OUR folder
  instead of a shared one - so this item pairs the terminal with a
  settings CHECKER: on startup (or on demand), verify the handful of
  settings the tester actually depends on (maxbars above the safe floor -
  see mt5_feed.py's `_check_maxbars()`, already built as a connect()-time
  WARNING for today's shared terminal; extend the same idea to whatever
  else turns out to matter) and, if any fail, show the user plain-
  language instructions for fixing it plus a "проверить настройки ещё
  раз" button rather than letting a bad setting silently corrupt the
  next fetch. Natural home: alongside **W4/W5** (also terminal-health/
  terminal-hygiene checks) - this extends that same family from "is
  the EA alive" to "is the terminal itself configured correctly."
  Extended (2026-07-14): `connection_status()` now also checks
  `terminal_info().trade_allowed` (Algo Trading button - tester_control
  is an EA, needs this ON to run at all) and `.dlls_allowed` (Allow DLL
  imports - MTtester.mqh's WinAPI pixel-reading/clicking automation needs
  this ON) - both real MetaTrader5-package fields, verified live against
  the actual terminal before adding. Surfaced in the same "Встроенный
  MetaTrader 5" modal (per-check list) and the topbar badge (warn state).

  **W6a hide the terminal window except during a real Tester pass — DONE
  for the `verify_mt5` path only (2026-07-14)**: `optimize_supervisor_
  config.py` now has `_show_terminal_window()`/`_hide_terminal_window()`
  (Win32 `ShowWindow(hwnd, SW_RESTORE|SW_HIDE)` via `ctypes`, extending
  the existing `_restore_terminal_window()`'s EnumWindows-by-PID scaffold
  - refactored the tasklist/PID scan into a shared `_terminal_pids()`
  helper used by all three), wired into `scripts/verify_catalog_run.py`
  (show before `run_backtest_pass()`, hide in a `finally` so a raised
  exception can't leave it stuck visible) - the literal "сверка сета"
  entry point. The GUI's own "Верификация MT5 → Поставить в очередь"
  button shows the user-drafted plain-language warning (verbatim, see
  above) as a confirm() gate BEFORE queueing, not from the detached
  daemon subprocess itself - the ticket may sit queued for a while before
  the daemon actually runs it, so there's no good moment to fire a live
  OS notification exactly when the pass starts; warning at the queueing
  moment (this item's own "show it on/near P2's row action" plan)
  sidesteps that entirely. Constraint confirmed by the user: `tester_
  control` (the EA that drives Tester passes - MT5 never shipped a real
  Tester API, only .ini-file startup params) works by READING THE
  START/STOP BUTTON'S PIXEL COLOR to know the Tester's state, which needs
  the window actually RENDERED on screen - so the terminal MUST be
  visible (not hidden/minimized) for the whole duration of any real
  Tester pass, no exceptions.

  NOT yet done: `complete_card`/`complete_cards_batch`/campaign-driven
  real MT5 passes (also real Tester passes per `python_bridge/manager/
  task_types.py`'s `NON_PREEMPTIBLE_TYPES`) do NOT get the show/hide
  treatment or the pre-queue warning yet - only `verify_mt5` does. The
  terminal is also NOT hidden by default at idle/startup anywhere yet -
  `_hide_terminal_window()` only fires at the end of a `verify_mt5` pass,
  so a terminal that was never run through that path stays in whatever
  visibility state it was already in.

  **Hidden-window + plain data fetches - VERIFIED, works fine
  (2026-07-14)**: hid the live-connected terminal (`_hide_terminal_
  window()`), then ran a real `copy_ticks_range`/`copy_rates_range`
  against it (EURUSD, 2-day window) - both returned full data
  (79092 ticks, 264 M5 bars) with `last_error()=Success`, no degradation.
  The earlier caution here is resolved: a hidden terminal window is safe
  for this project's whole tick_cache/mt5_feed data layer.

- **W7 Automatic tick-data freshness + catalog re-verification workflow**
  (user idea, 2026-07-14 - draft spec, explicitly "пока так, дальше будем
  думать" - captured for design reference, NOT started):
  1. Core check: is a cached symbol's tick data stale (idea: >= 3 weeks
     since its newest tick)? Natural home: extends the same "has ticks"
     ground truth this session's W6-adjacent work just built
     (tick_cache.cached_symbols(), gui/server.py's /api/tick_cache/
     symbols) with an actual freshness/age field per symbol, not just
     presence/absence.
  2. When stale symbols exist, a refresh task appears automatically in
     the SAME task/status window the GUI already shows other queued work
     in (python_bridge/manager - QueueStore/daemon, gui's "Очередь
     задач") - not a new UI surface, an entry in the existing one - and
     starts executing on its own (no user click needed to kick it off).
  3. Symbols are topped up ONE AT A TIME, sequentially, deliberately NOT
     in parallel - "чтобы не бомбить сервер" (avoid hammering the
     broker with concurrent history requests - this session's whole
     tick-thinning saga, docs/ARCHITECTURE.md §5.9, is exactly the kind
     of broker-side flakiness concurrent/aggressive fetching risks
     making worse). Natural fit: tick_cache.top_up() already exists for
     exactly this "bring an existing window current" operation.
  4. Live progress surfaces in that same task window as it runs - user's
     own phrasing: "обновлено тикеров 5/10, портировано тиков 3/10" (two
     separate counters - symbols fully done vs. some finer-grained tick
     sub-progress within the current symbol, exact meaning of the second
     counter still TBD).
  5. Once tick refresh finishes, the GUI OFFERS (not auto-starts) a
     catalog re-verification pass: user picks which stale cards to
     re-verify via checkboxes, with a "все (N неактуальных карточек)"
     select-all-N option and a "red ocean" scope toggle defaulting OFF.
     "Red ocean" here presumably refers to an existing campaign/dataset
     name or scope filter already meaningful elsewhere in this project -
     needs pinning down against real code before implementing (not yet
     cross-checked against catalog/campaign naming in this repo).
  Open design questions before this is buildable: exact staleness
  threshold source (config? hardcoded 3 weeks?), what "актуализировать
  картотеку" concretely re-runs per card (a fresh python engine pass? an
  MT5 re-verify? both?), what "red ocean" refers to, and how the second
  progress counter ("портировано тиков X/Y") is actually measured mid-
  fetch given tick_cache's current fetch path doesn't expose incremental
  progress today.

## Acceptance scenarios (user, 2026-07-11 — informal spec, kept for design reference)

1. Build a multi-currency basket from all-broker-crosses safe+profitable
   sets, piggy mode, full tick history, top up any incomplete set runs
   first. — needs B1, E4 (have), A3 leave-one-out (partial).
2. Find sets with long-hanging grids that eventually close; at
   (80th-percentile classic-close-time + 1 day) open a second
   same-direction grid with the set's own "healthy" params; check both
   S and B scenarios; grow the base deposit only in $1000 steps if
   needed. — needs F2, F3, B2.
3. Find the optimal trading-block strategy for a basket over a period —
   minimize DD, maximize profit; track seismic compatibility during the
   runs, find "black sheep". — needs F1, A3 leave-one-out, B1.
4. "$7000 — which most reliable sets fit a basket at this deposit?" —
   needs B1, B2, A3.
5. "Aggressive sets, minimal deposit, piggy, restart at the same deposit
   from the stop-out moment — what deposit makes this profitable?" —
   needs B3, F3.
6. Same as #5 but three parallel baskets at different balances/pairs. —
   needs B3, B1, A1 (already handles concurrent campaigns).
7. Cheaply surface "unfinished but interesting" cards (e.g. a promising
   EURGBP 2021-2022 config from another experiment) for the user to mark
   and run overnight. — needs D2, A2.
8. Morning after #7: dump/remember progress, pause, free the machine,
   resume the following night. — A1's pause/resume exists; needs D2's
   in-flight bookkeeping for a clean handoff.
9. Three campaigns running, campaign 2 looks promising — reprioritize
   live (3 low, 2 max, 1 normal). — **already fully supported by A1**
   (`python -m python_bridge.manager prio <id> N`) — no new work, just
   confirm the CLI/GUI exposes it conveniently.
10. "Show profitable sets with medium seismic resistance." — a plain
    catalog query once A3's basket-level grading exists; single-run
    seismo score already supports the medium/high/low banding via
    `seismo_report.py`.
11. "Find a conservative, stable AUDNZD set." — needs tick history for
    AUDNZD (check tick_cache coverage — TESTER_CONCEPT's В1 originally
    listed AUDNZD among symbols needing top-up) and a catalog query
    filtering by low DD + positive consistency; largely a query over
    existing metrics once the data exists.

## Suggested order (draft, revisit once core extension lands)

Everything below is PLANNING ONLY until the user confirms the core
extension is done and re-verified — do not launch campaigns against it.
Split per the PHASE SPLIT table above: Phase 2 does not start before
Phase 1 is a complete, working, single-operator product.

### Phase 1 — the tester as a complete solution

0. **I1 meta-optimization design** — GATE, runs in parallel with the
   tail end of the core extension (needs the final knob list to size the
   problem, so it can't fully start before that, but shouldn't start
   AFTER either — line it up to land the moment the core work does).
   Nothing that does a full-knob campaign should proceed before this.
1. **A2 (core registry only, no L1/L2 dashboard)** + **D2 unfinished-
   cards audit (personal audit only, no community offer)** — cheapest
   wins, pure catalog-analytics, unlocks scenarios #7/#8. Independent of
   I1/core. **M3 (core: mark-incomplete only, same shape as D2)** is a
   D2 trigger rule, same wave. **M4** (red-ocean dedup) needs **N1/N4**
   (staleness detection + drift check) landed FIRST, or built together —
   reusing a catalog hit without a freshness check is a correctness bug,
   not an optimization. **N2/N3** (auto-tickets + opt-in absorb
   checkbox) are a thin A1 extension, same wave — N3 is fully useful
   solo (the user's own idle machine picks up its own freshness
   tickets), no participants needed.
2. **A3 basket-level leave-one-out** (black sheep) — extends existing
   seismo.py rather than building new, unlocks #3/#10. Independent of
   I1/core.
3. **B1 basket runs** (scope corrected 2026-07-12: wire `run_portfolio`
   generically, not an overlay workaround — see B1 above) — unlocks
   #1/#4/#6/#10.
4. **B2 deposit sizing** (with F3's $1000-step constraint) + **B3
   restart-after-SO chain** + **B4 black-sheep re-optimization** (needs
   A3 + B1 first) — unlocks #4/#5/#6.
5. **H1 correlated-parameter swing methodology** — depends on I1's
   parameter-importance/relatedness analysis existing first (same "which
   knobs are related" question both need answered once).
6. **F1 trading-block optimizer** and **F2 percentile-based add-on
   trigger** — DONE 2026-07-12.
7. **J1 trading-frequency calibration runs** — cheap, independent of
   core/I1 (uses the CURRENT core to build the duration-predictor
   dataset — the predictor can be re-trained later without re-running
   calibration once the extended core lands, unless new knobs change
   duration scaling too, worth a footnote when I1 is scoped).
8. **K2 worker rating probe + K3 feed sizing + R1/R2 network fail-safe**
   — scaling the user's OWN additional machines (e.g. a third box beyond
   local+FARMNODE); no other participants needed, so this is Phase 1 even
   though it lives in the "K" letter alongside Phase-2-only K1/K4. Plain
   rsync (already noted as the deferred mechanism) covers Phase 1's
   tick-sharing needs — K1's full hash-check/multi-broker machinery
   waits for Phase 2. K2 feeds **J2**'s real-capacity number. **M2**
   (capital-sufficiency, wired into the pre-filter) waits for the
   dedicated pre-filter conversation the user asked to return to — do
   not schedule it before that discussion happens.
9. **J2 pre-campaign cost projection** — needs J1 + K2 both done first.
10. **O1/O2 catalog query+sort/filter** — pure `RunCatalog.query()` work,
    can land as a CLI/CP capability early (independent of GUI); **O3**'s
    gap→task conversion should be built together with **N2** (shared
    function) whenever either gets scheduled. **P1/P2** are just row
    actions wired to already-existing capabilities — do them the moment
    O's browser exists, they're nearly free. **P3** (native .set export)
    and **P4** (Nevod-format export, confirmed scope) can land anytime,
    no dependencies. **T1-T3** (personal notes) can land any time after
    O1 exists (client-side join target).
11. **U1, U3-U5** DONE 2026-07-12. **U6** (scenario agent) still needs a
    written ruleset doc — not attempted yet.
12. **GUI (G1-G4, O1-O3/T rendered)** — starts once the CLI-level
    primitives above exist for the acceptance scenarios; the
    library-first convention ([[setka-gui-bookmarks]]) means this is
    additive, not a rewrite. G3's n-dim visualization wants I1's
    importance analysis and H1's swing data to have something to render;
    J2's live estimate is a G1/G4 feature once it exists. **This is
    where Phase 1 is "done"** — a complete single-operator tester with
    GUI+CLI+CP, all analytics, no community layer yet.

### Phase 2 — community layer (starts after Phase 1 ships)

Deliberately left less finely sequenced than Phase 1 above — revisit
ordering when Phase 1 is actually close to done, priorities may shift by
then. Known pieces, roughly grouped:
- **Accounts/registration** (implied by L5, named nowhere else yet) —
  the actual foundation everything below needs first.
- **L1-L6** (hypothesis dashboard, participant view, role-based resource
  commitment, rating/points, profiles, weighted voting) — the core
  community UX.
- **D2/M3's community half** ("offer to other users") + **A2's L1/L2
  dashboard extension** — layer onto Phase 1's already-built personal
  versions, not a rewrite.
- **K1's full mechanism** (multi-broker hash-check, community tick
  accumulation) + **K4** (pool-scale reconnect reconciliation).
- **Q1-Q2** (admin vs. participant editions) — needs the design tension
  (edit/delete vs. moderation state) resolved first (open questions).
- **S1-S2** (chat + moderation).
- **U2** (scenario distribution to community participants).

## PROMISED FOLLOW-UP — the pre-filter

The user explicitly asked to be brought back to a dedicated discussion
of the launch-time pre-filter (`python_bridge/margin_check.py` — already
implemented, needs to be worked through, described as touching the
engine as well as the tester side per its references in
`tick_core_fast*.py`/`take_profit.py`/`settings.py`). Not opened up in
this session — logged here so it isn't lost. Raise it explicitly next
time the user is ready to move off the idea-dump and into a focused
topic.

## Open questions for the user
- F1 (trading-block optimizer): should it search block windows as
  calendar-fixed (weekday/hour patterns) or data-driven (volatility/DD
  triggers detected per basket)? Affects whether it's closer to C3
  (calendar) or a pure Optuna-style search.
- A2/D2: is "interesting" for scenario #7 something the user always
  marks by hand, or should the audit rank candidates automatically
  (e.g. by partial recF before the card completed)?
- I1: knob list now settled enough to size against (2026-07-12: 182
  TUNABLE_FIELDS, re-audited against defines.mqh including the
  `##number##` macro blocks; OpenFirstOrderTF/VolCandleTF deliberately
  still excluded; **fast worker's guard-free/50-200ms-delay split with
  the slow real-MT5 optimizer is PERMANENT by design, not transitional
  — I1 should assume "fast = no guards" as the stable end state, not
  something to design around a future fix for**). Still open: which
  angle (importance pruning / staged search / sampler swap / warm-start)
  does the user want evaluated first, or should Claude propose a ranked
  comparison?
- H1: is the determinism/comparability concern from the original Д3в
  deferral still a hard blocker for a SCOPED (few-param) swing, or worth
  prototyping to see the actual cost?
- G2 (terminal-grade charting): any existing charting library the user
  wants to standardize on (e.g. something already used elsewhere), or
  is this open to Claude's recommendation when GUI work starts?
- K2 (worker rating probe): dedicated lightweight benchmark, or
  repurpose `bench_xau_grid.py`-style runs? And should the rating be a
  single scalar (trials/hour) or parameter-shaped like J1's predictor
  (since a machine's relative speed may not be uniform across trial
  types)?
- J2: "projected trial count" — is there an actual convergence-based
  target the user has in mind (e.g. "stop when fANOVA importance
  stabilizes"), or is this always just "user-specified n-trials ×
  predicted duration ÷ capacity", i.e. a time estimate for a budget the
  human still picks?
- L1 "pool performance" metric — genuinely undefined yet (the user said
  so explicitly). Worth a short dedicated pass once L1 is scheduled:
  candidates include trials/hour aggregate, hypotheses-closed/week, or a
  weighted mix once L4's rating system has a shape.
- L2 "what else the progress view needs" — the user flagged this as
  unresolved themselves; revisit once L1's data model exists.
- L4 rating system evolution — the user invited proposals; (a)-(d) above
  are a starting menu, not a recommendation ranked by Claude yet — do
  that ranking when L4 is actually scheduled, not speculatively now.
- L6 weighting formula — linear in rating, capped/diminishing-returns
  (so one very-high-rating user can't unilaterally decide every
  hypothesis), or tiered (rating bands = vote-weight bands)? Worth
  deciding alongside L4's anti-gaming menu since the two are now linked.
- P4: RESOLVED — standalone executor outside MT5. The export itself
  (P4) is in scope here; the live bot that consumes it is a separate,
  unscoped future project (its own PLAN_ document when the user is
  ready).
- Q: does admin "edit/delete" mean real mutation/removal of a catalog
  card, or a moderation state (quarantine/hide/annotate) that preserves
  the record? Affects K1's hash-integrity model directly.
- Q: is the admin/base tester's machine the same as K1's "base" (single
  source of truth for ticks), or two independent roles that happen to
  usually run on the same box?
- M1 "default" window/balance (tentatively $10k / last 3 years) — user
  flagged this needs discussion, not to be treated as settled. **Became
  concrete 2026-07-13**: `run_fixed_pass.py`'s known simplification
  above (each card's "infinite balance" pass silently reuses ITS OWN
  existing test window, e.g. 2025-01-01→2025-06-01, instead of a
  deliberately chosen standard window) surfaced for real when the user
  tried to widen the Картотека bulk "к эталону" run to 2022-06→today -
  `tick_cache/` only covers 2025-01-01→2025-08-30 for EURUSD (neither
  locally nor on FARMNODE), so the wider window can't run at all without
  first fetching ~4 years of tick history via MT5 (`mt5_feed.py` -
  `loadtest/scheduler.py`'s own docstring already warns a raw 36-month
  fetch OOMs the MT5 terminal itself, needs `fetch_ticks_range`'s
  chunking). Open decision needed before that fetch is worth doing: is
  the "эталонный" (standard/reference) window a FIXED calendar range
  shared by every card (e.g. always 2022-06→today, refreshed
  periodically), a rolling "last N years" that moves as time passes, or
  genuinely per-card (whatever window that card was first tested on)?
  Each has different data/compute/comparability tradeoffs - not Claude's
  call to make unilaterally.
- M3/D2 "interesting result" — still the same open definition question
  logged under D2 originally; now has two triggers waiting on it
  (D2's audit and M3's non-default-run flagging) so worth resolving once
  rather than twice.
- L0: RESOLVED (2026-07-11) — all runs land in the shared catalog,
  including private L0 work. No separate storage lane needed.
- N1: is the staleness threshold fixed (e.g. always 3 months) or
  per-symbol/per-volatility (a fast-moving instrument going stale
  faster than a calm one)?
- N4: which metrics form the "characteristics fingerprint" for the
  drift check (recF/DD/trade-count/seismo components, some subset,
  something else), and what tolerance counts as "+/- the same"? And
  when a card DOES drift outside tolerance on re-check — does that spawn
  an A2 hypothesis ("why did this set's behavior change"), just a review
  flag, something else?
- Core-version staleness (D4) vs time staleness (N) — one unified model
  or two separate mechanisms? Relevant now, mid-core-extension.
