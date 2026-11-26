# Nevod core work plan (2026-07-10)

STATUS (2026-07-10 evening): §1 ✓ (engine/portfolio.py, run_portfolio),
§2 ✓ (start_time), §3 ✓ (--tune-ladder + margin-prune over the full
geometry), §4 ✓ (tests/test_synthetic_cache.py + LAB_MANUAL "Synthetic
cache"), §5 deferred (decision 2026-07-10, review trigger — #10),
§6 ✓ (Ядро-5 telemetry, 2026-07-10 late evening).
The core plan is DONE; details live in STATE.md.

STALE NOTICE (2026-07-12): §3's checkmark predates a MUCH larger
follow-on to the same axis - the 2026-07-11 buy/sell independence +
every EA-marked-optimizable-field expansion (TUNABLE_FIELDS grew
~15->~117; commits `7f2c936`/`2fe439e`/`662dbef`, "lab:"-tagged since it
stayed inside python_bridge/config.py, search_space.py, policy.py, the
optimizer scripts and workers - engine/, logic/, framework/ were NOT
touched). This document was never updated for it and is NOT the source
of truth for that work - see STATE.md's "IDENTITY AUDIT"/"CORE FIDELITY
ON THE EXPANDED SEARCH SPACE" entries and git log instead. Not
rewriting this file's §3 in place - it's an accurate historical record
of the 07-10 decision, just no longer a complete picture of what
"TUNABLE_FIELDS extension" covers today.

Source: the user's "theory exam" — 25+ usage scenarios of the future
tester-orchestrator on top of the core. ONLY what hits the core is here.
Everything else is tester work (the user's list on the Desktop,
NEVOD_задачи_тестера.md).

## Dropped from the plan

- **RSI/CCI fork ("Джокер")** — NOT ported. Facts: 12 sets of 99, all
  dated 2018, crosses only, nothing recent; the user's verdict —
  «форк не прижился». Джокер sets are marked out-of-scope in the ledger.
  Revisit only if the справочник distillation (#10) says otherwise.

## Core tasks (by priority)

### 1. Multi-symbol shared account (size M–L)
Interleaving K×2 used to work within one symbol. Needed:
- merge K symbols' tick streams into one event loop (a FIXED
  deterministic order for equal timestamps);
- continuous cross-profit conversion (was a static tick_value/tick_size
  snapshot) — the conversion rate comes from the conversion pair's ticks;
- account-wide margin/equity/stop-out across all symbols; one piggy bank
  per basket.
Unblocks: baskets on a shared account (exam scenarios 1, 3, 4).
Dependency: tick coverage for ~20 missing symbols (tester task).
Workaround already existed: independent runs + equity overlay.

### 2. Deferred set start by time (size S)
A start_time field in the set config: the set is dead until T, alive by
its own rules after. SettingsSchedule can change parameters but cannot
"give birth" to a new set mid-run. Unblocks: the "drop a one-sided grid
onto a hang" experiment and cascade schemes in general.

### 3. TUNABLE_FIELDS / SEARCH_BANDS extension (size S)
Only step and TP used to be tunable. Added: MultStop, MaxLotCoef,
AddPips, Level2 parameters (and SEARCH_BANDS ranges under the same
anti-drift discipline). Unblocks: the "knee step × multstart × mult"
search (the GBPAUD scenario) and honest lot-pyramid optimization at all.
ATTENTION (fin-safety): new fields get clamps and margin-prune
immediately — the mult parameters are the main stop-out amplifier.

### 4. Core on a synthetic tick cache (size S)
The tester builds the splices; the core must eat a synthetic symbol
honestly. Verify and document the time-dependent-logic distortions on
fictitious dates: the Wednesday triple swap, intraday gates, candle
filters. Rule: the "nightmare stand" validates SURVIVAL, not
profitability.

### 5. D1 warmup of the candle filter (size S–M, deferred)
Known limitation: no bars before the tick window starts. 1 set of 99.
Kept deferred (decision 2026-07-10), review trigger — #10.

### 6. "Ядро-5" analytics telemetry (size S–M; approved 10.07 evening) ✓
The core says "what happened" well, "why" poorly. Added (all of it
counters/labels, no trading decision changes, the gate stayed bit-exact):
- per-run gate denial counters (spread/vol/windows/margin gate/
  no1order/stop_trade/final-date; first orders and adds separately);
- cycle close reason in GridCycleResult (tp / ct_noloss / daily /
  guard / bite / stop_out / end_of_test);
- run cost split: swap and commission as separate sums;
- minimum margin level over the run (from the interleaved minute checks);
- per-cycle MAE (peak pit) — POST-PROCESSING of floating segments when
  the curve is on (zero hot-path cost, tick-exact).
Implementation order (user decision): XAUUSD benchmark report →
Ядро-5 → stress-star (Д3 of the tester concept; the star is born with
rich cards from day one).

## What the core does NOT need (goes to the tester)
Restart after stop-out (run chains), campaign priorities, task queue,
hypothesis registry, seismic-resistance metric, event calendar, BSGS
cycles, genetic sampler (an Optuna option in the campaign wrapper),
history-stretch search, tick top-up fetching.
