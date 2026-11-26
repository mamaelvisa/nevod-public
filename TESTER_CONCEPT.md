# The Nevod tester concept — summary of ideas and plan (2026-07-10)

USER DECISIONS (10.07, the concept discussion):
- First implementation stage — А1 "Task & campaign manager".
- Forward testing (Г1) — yes, behind a campaign flag (--forward 1/3 etc).
- Д1 becomes the "NEVOD REPORT": a full HTML report after the MT5 tester
  report sample (the user provides the HTML) = all its metrics + our
  features: the MT5 verification block (pass results + convergence), the
  balance curve with the piggy bank, the seismo score, theoretical
  deposit (minimum_safe_deposit) vs actual, every measurement and rating
  in a readable form, PDF EXPORT.
- Clarification 10.07: the report is ON-DEMAND (a button later),
  strictly FOR HUMANS; machine processing stays on the library
  (RunCatalog/query + cards) — the report writes nothing into the
  catalog and is not a data source for code.

Sources: Desktop\NEVOD_задачи_тестера.md (queues/baskets/analytics),
TESTER_KNOBS.md (realism knobs), Desktop\NEVOD_vs_MT5_отчёт.md (the
differences), the gap analysis of the MT5 tester help
(metatrader5.com/ru/terminal/help/algotrading/testing, studied 10.07).
The core is NOT here (PLAN_CORE.md §1–§4 closed 10.07).
Status: a draft for discussion with the user; questions at the bottom.

## 1. What the tester is (the layer boundary)

The tester is an orchestrator ABOVE the core: task/campaign queues on
two machines, the analytics catalog, baskets/deposits, data
(ticks/splices/calendar), realism knobs. It never touches the core —
only runs it and reads cards. Form: headless CLI + the catalog
(decision 07.07: no tester GUI; visuals live in the analyzer; chart
export is knob #22 of TESTER_KNOBS).

## 2. Gap analysis against the MT5 tester (the help, 10.07)

### Already implemented (and verified against real MT5, median gap <1%)
Real Model=4-class ticks; floating spread from the data; swaps with the
triple Wednesday night (rates solved from real cycles); notional
commission; hedged margin and the free_check gate; stop-out (minute
check + index sweep + termination); execution delays (0–200ms model);
optimization resume; our own criteria (equity recovery factor +
seismo); card provenance.
Our extensions beyond MT5: dozens of parallel runs, the piggy bank,
mid-run settings changes (schedules), the ADX supervisor, margin-prune
BEFORE the run, a K-symbol × 2-side portfolio on a shared account (core
§1; stock MT5 can run a multi-symbol EA but NOT a basket of several
Setka instances on one account).

### Not implemented — with importance verdicts
| MT5 feature | Importance | Verdict |
|---|---|---|
| Tick generation from M1 (every tick/OHLC M1/open only) | low | Deliberately absent: the project's principle is real ticks only (Model=4). Needed only for epochs with no tick history. |
| MT5 synthesizes ticks from the M1 bar over a tick hole; our cache stays silent | ~~HIGH~~ DONE (2026-07-11) | Gap detector in tick_cache.py: flags tick-to-tick holes >60min, excluding the weekly closure AND a recurring-daily-break pattern auto-detected from the data (e.g. XAUUSD's ~65min nightly settlement window); one auto top-up retry per hole from MT5 on fresh fetch; bad_data_percent + gaps in a `.quality.json` sidecar, threaded into every python card's `warnings` field. PLUS an M1-bar cross-check + interactive synthetic-patch flow (`scripts/patch_tick_gaps.py --scan/--force`, OHLC-M1 fill on explicit approval only, logged to tick_cache/PATCH_LOG.md, marked synthetic_ticks_used so "real ticks only" stays honest). |
| Forward testing (auto IS/OOS split ½/⅓/¼) | **HIGH** | No automation; we were already burned (adx_release overfit to one episode). Merge with BSGS into the "windows & forward" module. |
| Report metrics: Profit Factor, Z-score, W/L streaks, MFE/MAE (+correlations), AHPR/GHPR, LR-corr/SE, holding times, hour/day/month distributions, min margin level | medium | All computable retrospectively from the catalog's cycles[]/hourly_curves — cheap, the analytics layer. MFE/MAE — an hourly-extremes approximation. |
| Requotes | low | The delay model is more conservative; a slippage knob is already in the KNOBS candidates. |
| Stops level / freeze level | low | 0 at our broker (documented); the spec carries the fields — re-check at a new broker. |
| Exchange executions by Last | — | Not our instrument class. |
| Optimization cache / pass reuse | — | Have it (the optuna journal + cards + resume). |
| Agent cloud | — | FARMNODE + the task manager (§3 А1). |
| Custom symbols | — | The core eats splices (§4 PLAN_CORE, distortions documented in LAB_MANUAL); the splice generator is tester work. |
| A composite optimization criterion | discuss | We have recF + seismo separately; a composite criterion is a methodology question. |

## 3. The consolidated tester backlog — SUPERSEDED, see ROADMAP.md
This section (А-Е, drafted 10.07) was the original backlog merge. It has
been fully absorbed and evolved into ROADMAP.md's lettered sections
(A-W — ROADMAP's own §F header literally tracks "items surfaced by the
acceptance scenarios not yet in TESTER_CONCEPT's backlog", i.e. ROADMAP
is the actively-maintained continuation of this section, not a separate
document). For current backlog status (done/in-progress/not-started per
item), READ ROADMAP.md, not this section — kept only as a historical
pointer since 2026-07-15's doc reorganization removed the duplicate
~90-line item list that used to live here.

## 4. Draft implementation order (for discussion)

Stage 0: А1 the task manager (the foundation of everything else —
  manual labor otherwise).
Stage 1: Б1 equity overlay + А3 the seismo metric + Д1 metrics (pure
  catalog analytics, no core — quick wins and decision material).
Stage 2: А2 hypotheses + Г1 windows/forward + Г2 the audit (methodology).
Stage 3: В1 top-up+integrity → В2 stretches → В3 splices (data).
Stage 4: the Е knob block as needed.
Independent, on demand: Б2/Б3, В4/Д2/Г3/Г4.

## 4а. The "Nevod report" specification (after ReportTester-67176719.html,
received from the user 10.07; the sample: broker header → full input dump
→ history quality → all metrics → 4 PNG charts → Orders/Deals tables)

Generated ON DEMAND from a catalog card (a button later), humans only;
PDF by printing a self-contained HTML (inline SVG instead of separate
PNGs; headless browser --print-to-pdf is present on this box).

1. Header: «Невод» + the core version (core_sha256/git_commit from
   provenance), the broker from SymbolSpec, symbol, window, the run
   recipe (swap/commission/delay/SO/leverage/deposit/piggy mode).
2. Config: the full dump (SupervisorConfig + schedule, or the original
   .set inputs) — like the sample's "Settings" block.
3. Data quality: ticks in the window, coverage/holes (History Quality
   from В1), the cache file name.
4. The MT5-block metrics from cycles[]: net profit/gross P/L,
   balance+equity drawdowns (abs/max/rel), Profit Factor, expected
   payoff, min margin level, recovery factor, Sharpe, Z-score,
   AHPR/GHPR, LR Correlation/Std Error, trade statistics (long/short,
   % winners, max/averages), W/L streaks, the MFE/MAE approximation
   (from hourly_curves) with correlations, holding times
   (lifetime_hours is in the cycles).
5. Our blocks: the balance+equity curve WITH THE PIGGY BANK (withdrawn
   cumulative); the seismo score with component breakdown; theoretical
   deposit (minimum_safe_deposit) vs actual; THE MT5 VERIFICATION BLOCK
   (when the card has an MT5 run: both sides' numbers, gap %, the
   convergence verdict); sub_periods; hour/day/month distributions.
6. The cycle table (the sample's "Deals" analog): times, direction,
   knees, profit, running balance/piggy.

Presentation order (decision 10.07): RESULTS, TABLES AND CHARTS FIRST;
the config/set dump — IN THE FOOTER (MT5 does the opposite — awkward).
Addition (user, 10.07): the MT5-pass analysis block gets
«СРЕДНЯЯ ПРОСАДКА ИЗНАЧАЛЬНОГО БАЛАНСА» and «МАКСИМАЛЬНАЯ ПРОСАДКА
ИЗНАЧАЛЬНОГО БАЛАНСА» — drawdowns measured FROM THE STARTING DEPOSIT
(not from local maxima as MT5 does): how deep and how typically the
run dipped BELOW the initial balance. Compute the same two metrics for
py runs (comparability in the verification block).
Plus the mandatory verifiability notice: when the run mode is not
reproducible in MT5 (piggy/portfolio/splices) — the report says so
explicitly instead of staying silent.

### The basket (multi-currency) report (user spec 10.07)
Nearly the only way to cross-check a portfolio against the old tester:
1. The Nevod multi-currency pass ON A SHARED ACCOUNT (run_portfolio)
   WITH the piggy bank — balance/equity curves.
2. The same pass WITHOUT the piggy bank — curves side by side.
3. Nevod results for the SINGLE run of each pair separately (a per-pair
   table).
4. Convergence validation: single pairs against real MT5 passes (gap %),
   because MT5 cannot reproduce the portfolio itself — the notice about
   that goes in the report.

## 4б. Старик's справочник — a component of the "smart" tester (decision 10.07)

The справочник (knowledge/starik/*) is not an appendix — it is PART of
the tester: the source of hypotheses and hints during campaign planning.

Links:
- **А2 the hypothesis registry** feeds off knowledge/HYPOTHESES.md:
  every testable line of the справочник becomes a hypothesis ticket
  (experiment formulation + expectation + the thesis-anchor link); a
  run's result closes the hypothesis and writes the verdict BACK into
  the справочник (thesis sort: спорно → подтв/откл).
- Planning hints: before a campaign on an instrument/topic the tester
  surfaces the RELEVANT theses (geometry — for step picking,
  money_management — for lots/deposit) to the operator.

TOKEN ECONOMY (hard discipline, in the protocol — now in automation
too): a session loads ONLY knowledge/starik/INDEX.md (~a page); a topic
digest (1-3KB) by point reads at the anchor; verbatim quotes only via
`distill_slice.py --pages N-M` by the thesis' page number; the raw
knowledge/raw/posts.jsonl (45MB) is FORBIDDEN to automation.
Replenishment — separate distillation sessions per DISTILL_PROTOCOL.md
on the night tariff (the first ran 11.07; progress: pages 1-35).

## 5. Order after the 10.07 decisions
Stage 0: **А1 the task manager** ✓ (shipped 10.07).
Stage 1: **Д1 the Nevod report** (v1 shipped 11.07 as
  python_bridge/reporting) + Б1 equity overlay + А3 the seismo metric
  (their numbers go straight into the report).
Stage 2: А2 hypotheses + Г1 forward-by-flag + Г2 the unfinished audit.
Then — §4 unchanged.

## 7. А1 "Task & campaign manager" design (draft; SHIPPED v1 10.07)

Requirements (from NEVOD_задачи_тестера.md): a priority queue, workers
per machine, on-the-fly priority change, pause/resume freeing the
machine, feeding idle cores, auto-start after a blackout, ETA.

### Architecture
- **Queue storage**: run_catalog/_queue/ — a JSON ticket per task
  (atomic writes, like cards): {id, type, args, priority, state
  (queued/running/paused/done/failed), owner_machine, created/started,
  eta_hint}. No database: files survive a blackout, are readable by
  eye, fixable by hand. A SQLite index is NOT needed at these volumes
  (dozens).
- **Task types v1**: campaign (optimize_fast with args), bench (a
  harness script like bench_xau_grid), recompute (recompute_top),
  verify_mt5 (a terminal semaphore queue: max 1 at a time), py_verify
  (verify_set/verify_sets_batch), fetch_ticks.
- **The daemon**: one process on the LOCAL machine (nevod_manager),
  Start-Process detached + registered in boot_recovery.ps1 (post-
  blackout auto-raise is already proven). The FARMNODE gets NO daemon of
  its own: the manager owns the farm through the existing mechanisms
  (ssh + batch_runner, per-campaign namespaces — isolation done in #30).
- **Slots**: a machine config (local N, FARMNODE M) + actual free RAM (the
  native computation as in campaign admission / bench calibration); a
  task declares its profile (slots eaten, machine shareable or not).
  Priority: a higher-prio ticket displaces ONLY via pausing the current
  one (graceful: campaigns and benches are already resumable — pause =
  kill + state=paused, resume = re-running the same command).
- **CLI**: python -m python_bridge.manager …
  queue add <type> --args … --prio N | list | pause <id> | resume <id>
  | prio <id> N | cancel <id> | status (+ ETA from median durations of
  same-type cards). The manager log is a file; NO alerts (decision
  10.07). All logic lives in the LIBRARY (a GUI bookmark): the CLI is a
  thin wrapper over the queue API; a future GUI reads the same
  files/API.
- **ETA**: from cards (elapsed_sec is already written by the bench;
  campaigns — the trials/hour pace from the optuna journal) — rough but
  honest.
- **Integration**: the manager does NOT rewrite existing scripts — it
  starts/kills/resumes them with the same commands used by hand
  (LAB_MANUAL's documented entry points). The _ACTIVE_CAMPAIGN_*
  markers stay the source of truth for boot_recovery; the manager reads
  them.

### Design risks/questions
- Pausing a campaign = killing the orchestrator+workers and resuming
  from the journal — already kill-tested; pausing an MT5 pass is NEVER
  graceful (the pass either finishes or is lost) → verify_mt5 is not
  preemptible.
- The resource contract with the user's manual launches: does the
  manager see foreign python processes? v1 — no; just a "how many slots
  are mine" config.

### THE 10.07 ~21:00 LESSON (the user caught the FARMNODE idling) — v2 priority
Static work sharding across machines WITHOUT rebalancing = guaranteed
idling of the fast machine (the FARMNODE finished its shard in 50 min and
ran air for an hour). The project ALREADY knows the right way:
continuous per-slot dispatch (recompute_top.py; the v5 campaigns — a
slot frees → the next trial, the budget self-balances). THE RULE: every
new distributed run must go through continuous dispatch, never static
shards. А1 v2 (raised in priority): the manager hands out UNITS OF WORK
(combo/trial/set) to all machines' slots continuously — universalizing
the campaign mechanism. Also there: the pool without serial calibration
(the floor formula), LPT issue order (long jobs first — surviving
configs start at t=0).
[CLOSED 11.07: python_bridge/dispatch.py — the shared-queue pull
dispatcher over local slots + one batch_runner --watch session.]

ETA v2 (the user's idea, 10.07 night, from observing LPT's "correct
silence"): ETA = a simulation of the REMAINING work, not "average ×
count":
1) a work-unit duration predictor from its PARAMETERS (for the grid:
   low ml = survival = the full window; for campaigns — the trial
   median), self-trained on finished cards' elapsed_sec;
2) running tasks by their remainder (prediction − elapsed; overstayers —
   by the distribution's tail, not zero);
3) a greedy simulation of the remainder layout over W slots;
4) PROGRESS IN UNITS OF WORK, not counts (an hour of long-runner
   silence = an honest ~40%, not "0 cards");
5) anti-jump: a new task shifts the ETA by prediction/W.
Implemented together with dispatch v2 (a shared work-unit model).

### USER DECISIONS on А1 (10.07, second iteration)
- CLI suffices for v1, but GUI BOOKMARKS are mandatory: all logic in
  the library (queue API + state files), the CLI a thin wrapper; the
  future GUI reads the same files/API, nothing gets rewritten.
- One daemon on the local machine, no FARMNODE daemon — confirmed
  (explained: the farm is a pure computer via ssh/batch_runner).
- NO voice alerts for the manager (log + status suffice).
- The file queue — ok; native-RAM slot sizing — ok; the verbs
  queue add/list/pause/resume/prio/cancel/status + ETA — ok; no
  rewriting of existing scripts — ok.
- MT5 passes are NOT mass operations: the typical meaning is "run it
  and produce a PDF report" for convergence verification. The report
  MUST mention when MT5 verification is impossible for the mode (piggy,
  portfolio, splices — the tester cannot reproduce those).

## 7а. GPU compute — evaluated and REJECTED (user question 10.07 night)
Hardware on hand: AMD RX 6600 (Navi 23 — same die as the mobile 6600M;
8GB). Analysis: the engine is a path-dependent serial state machine —
parallelism only ACROSS configs; branch divergence guts SIMD; fp64 (the
bit-exactness currency of this project) runs at 1/16 rate on RDNA2
(~0.55 TFLOPS); 186M-tick fp64 data (~12GB) doesn't fit 8GB VRAM; no
CUDA (AMD), ROCm doesn't support gfx1032 on Windows. Ceiling after a
full HIP/OpenCL core rewrite: ~2-5× one local box (≈ one more FARMNODE) at
the cost of MONTHS of work and the LOSS of bit-exactness (FMA/libm/op
order) — which underpins MT5 verification, the determinism gate and the
community-pool antifraud. VERDICT: do not pursue. The right scaling
lever is CPU cores (farm + community pool) — cheap, bit-exact, zero
rewrite. Revisit only if the CPU-pool ceiling is ever hit, and then
only on full-rate-fp64 NVIDIA silicon. RX 6600 may serve future ML
analytics over the card catalog (optional, far).

## 8. Horizon: the community tester pool (user question 10.07)

Scenario: a person installs the worker, picks a hypothesis, joins the
pool. Verdict: the current architecture does NOT contradict this —
nothing gets broken, things get added. Principles already in place that
MUST NOT be violated in interim versions:
- The provenance card (core_sha256 + checksum) is the acceptance format
  for foreign machines' results. Do not weaken.
- BIT-EXACT DETERMINISM = the antifraud: selective task duplication (a
  second worker or a local re-check) exposes garbage and forgery. Any
  core nondeterminism closes the road to the pool.
- A hypothesis (А2) = the worker's subscription unit ("picked a
  hypothesis").
- machines in the ticket is a list; community becomes another value:
  the local daemon ignores such tickets, the network facade hands them
  out.
- All manager logic in the LIBRARY: the network facade (pull model:
  lease + heartbeat + card post; workers sit behind NAT, nobody pushes
  to them) is another thin consumer next to CLI/GUI.
To add at implementation time: typed DECLARATIVE tickets
(symbol/window/config instead of a command line with local paths).
[Done in manager v1: task_types.py.]

PRODUCT DECISION (user, 10.07): a BINARY ships externally («нечего в
коде ковыряться») + protection from hostile tampering. The engineering
protection model (honestly):
- the binary (Nuitka/PyInstaller; Nuitka compiles to C — reversing is
  costlier) blocks casual poking and easy logic swaps;
- BUT client-side protection is fundamentally bypassable by a motivated
  attacker — GUARANTEES COME FROM SERVER-SIDE VALIDATION (clarified
  10.07 on the user's question: the local machine mass-recomputes
  NOTHING — the pool checks itself, ~5% overhead, the other ~95% of
  compute = pure catalog gain):
  1) SELECTIVE duplication of ~3-5% of tasks to two POOL workers (same
     broker — different brokers' data differs legitimately); bit-exact
     match = accepted+reputation, mismatch = both quarantined; where no
     same-broker pair exists — self-check (the same task re-issued to
     the same worker later: determinism obliges bit-exactness);
     newcomers get more duplicates, the proven — almost none;
  2) "canaries" — tasks whose answer ALREADY sits in the catalog
     (nothing is recomputed), mixed in invisibly;
  2а) free checks without recomputation: card field consistency
     (piggy_total = withdrawn+active+floating−deposit etc.), duration
     plausibility, the release hash;
  3) the card must carry the binary's release hash (release version =
     the release build's core_sha256; a foreign/old hash — quarantine);
  4) worker accounts + reputation (the duplicate-match history);
  5) TLS transport; the server never trusts card fields without the
     cross-checks above.
- Nothing changes inside the lab: our machines run the sources.

DATA AND BROKERS (user decision 10.07 — SUPERSEDED 2026-07-11, see
ROADMAP.md §K1: ticks must be IDENTICAL for everyone; a worker's own
fetch is now a verification input checked by hash against the central
cache, not an independent legitimate-divergence source. Kept below for
history only.): ticks are NOT distributed —
every worker logs into ITS OWN MT5 and the program fetches ticks onto
its machine itself (our own mt5_feed+tick_cache path; the worker only
needs tick top-up on a Windows machine with MT5 — the account may be
demo). EVERYONE'S brokers DIFFER — that is not noise, it is a
MEASUREMENT:
- every card MUST carry the broker identity (SymbolSpec.broker/
  broker_server — already in RunCatalog, #28а) + the cost spec
  (swaps/commission/margin_hedged) the run was computed with;
- results are aggregated and displayed PER BROKER (the broker
  dimension in reports and catalog queries);
- duplication antifraud works only within ONE broker+window (different
  brokers' ticks differ legitimately); cross-broker divergence is not
  fraud but information about the config's robustness to data;
- a new broker's spec swap rates are a starting point, not the truth
  (the EURUSD precedent: spec 2.5, tester 2.85) — the card stores both
  the spec and a "rates solved from a real pass" flag when that was
  done.

## 6. Open questions (discussed with the user)
1. Control form: manager CLI commands («queue add/pause/prio») — ok?
   A read-only web queue board — needed (reports are HTML anyway)?
2. А1: the daemon on the local machine, the FARMNODE via ssh; MT5 passes —
   a separate semaphore queue (one terminal). Right?
3. Е1: which piggy withdrawal policy takes priority?
4. Б3: restart economics = Σpiggy − Σdeposit refills?
5. Д1: the MT5 HTML report sample — the 10.07 copy was deleted by the
   user (confirmed 11.07); a FRESH export is being made (11.07 morning).
   Reconcile python_bridge/reporting/builder.py against it on arrival:
   metric-for-metric coverage of §4а item 4.
