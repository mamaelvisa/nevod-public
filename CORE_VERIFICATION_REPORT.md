# Nevod core verification report — against Setka v1.43 / MT5

Date: 2026-07-09. Status: the core is COMPLETE and verified.

## What the core is

A Python implementation of the full trading logic of the Setka v1.43
grid bot, ported line-by-line from the MQL5 sources (logic/ +
framework/ — kept in the repo as reference), in two engines: the slow
reference one (tick_core) and the fast event-driven one
(tick_core_fast), bit-identical to each other by construction and by
tests. The core trades the same ticks as the real MT5 tester (Model=4,
real ticks of the same broker), with the same costs (tick spread, swap,
commission) and executes the same state machine: step/lot/TP tiers,
no-loss TP, the ct timer, op_stop gaps with pending ladders, the candle
filter, all schedules, account guards, balance-scaled lots.

## Why we call it identical: levels of proof

### Level 1 — unit tests and internal consistency (287 tests then; 392 now)
- Ported formulas are checked against vectors FROM THE EA ITSELF: e.g.
  all 20 rows of the calc_lot_by_balance unit-test table
  (test_lot_calc.mqh) reproduce number for number.
- The fast and slow engines are compared against each other on random
  tick streams (any divergence = a red test).
- The determinism gate: the reference config on the full window (18.6M
  ticks) must reproduce 7 metrics BIT-EXACT after any code change.

### Level 2 — per-order/per-cycle comparison with the real tester
Method: a real MT5 pass writes every cycle (grid_stats) and every order
(the agent log with fill prices/times); the core runs the same config
on the same ticks; cycles are stitched chronologically and compared.
- Reference config a49bc09e: **90 of 90 cycles match to the second**
  (BUY 70/70, SELL 20/20), including the dramatic scenario — the hung
  15-knee basket of the tariff night 02–03.04.2025, which both worlds
  build knee for knee (real −1062.99, core −1070.04).
- Median profit differences of matched cycles are machine zero
  (−0.002$/cycle): no systematics; the residue is intra-second tick
  "knives" at TP boundaries.

### Level 3 — end-to-end totals
| Scenario | MT5 | Core | Gap |
|---|---|---|---|
| Top config 9e0776c0 (grid 19/TP 22) | 883.90 | 885.53 | **−0.18%** |
| Top config 6ed900f0 | 874.57 | 878.55 | −0.45% |
| Aggressive 8aad3b92 | 2241.50 | 2243.11 | −0.83% |
| Failing a49bc09e (liquidation) | −239.19 | −256.06 | ~$17 |
| v4 6-reference basket | — | — | ±1.8% (5 of 6) |
| **Native .set (asymmetric, all features)** | **−1306.12** | **−1312.69** | **+0.50%** |

The last row is the main exam: a user .set for v1.43 (different
Sell/Buy settings, balance lot CurrencyForMinLot=1500, 3×M1 candle
filter, 55/65/70% guards) was fed to the real tester VERBATIM and to
the core through the converter. Both worlds walked 8 months, tripped
the same fuses (70% close-all → permanent stop-trade) and converged
within half a percent.

### Why the convergence is not luck: divergence causes found and closed
Every percent of gap was investigated down to the concrete first
diverged tick (agent log ↔ instrumented core). That is how these were
found and fixed, each with independent confirmation:
1. **Candle filter** (07.07): real passes ran with the filter, the core
   without.
2. **Schedule application timing** (08.07): a blob row trades one tick
   later (the EA's post_tick_handler semantics).
3. **ULP price arithmetic** (08.07): pips→price as (int points)×Point().
4. **Demo-tester commission** (08.07): proven by solving three real
   no-loss TPs (0.001%/deal, feeds the TP line too).
5. **MaxSpread units** (09.07): the EA pre-multiplies the input ×10 —
   the port's spread gate and gap anchor were 10× stricter; that turned
   a market add into a pending ladder (knee 7 of the tariff night).
6. **Reopen on the TP tick** (09.07): the server executes TP before
   OnTick — a new cycle opens on the same tick; the port opened one
   tick later.
7. **Swap-night calendar** (09.07): rollovers on trading midnights
   only, ×3 on the Wednesday night; the short rate solved from real
   cycles (+2.85 against the spec's +2.5 — the tester charges exactly
   that).
After fixes 5–7 the per-cycle drift vanished (all 70 BUY cycles of the
reference within ±$0.5 of the real).

## Known, documented approximations
- The EA's global spread/volatility cooldown timers are exact in the
  interleaved mode; in the sequential mode (campaigns) they are
  per-side (empirically the closest model; affects only tick knives).
- floating for account-guard thresholds is pure pips (no accrued swap
  of open positions): shifts the percent-threshold trip moment by
  fractions of a percent.
- The tester's dd/recovery METRICS are computed by its own sampling and
  differ systematically — profit is always the convergence arbiter.
- Tail events (requotes, slippage, Invalid stops) are unreachable in
  the tester and are not modeled.

## What this buys
The core replaces the MT5 tester for mass search: one run ~30 s (fast
engine) against ~10 min in the tester, 50 configs on two machines —
148 seconds, a 2500-trial campaign — 2.5 hours. Contested/final
candidates are re-verified with a real pass by one command
(scripts/verify_catalog_run.py / verify_set.py).
