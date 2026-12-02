"""Live-trading layer (docs/LIVE_CORE_CONTRACT.md, docs/LIVE_EVENT_MATRIX.md).

Started 2026-07-19 as triage groundwork; since 2026-08-02 this is the real
live<->core boundary implementation (contract §9 steps 1-3 landed):

- retcode_policy: the 6-verdict TRADE_RETCODE_* table (matrix §B: OK /
  PARTIAL / RETRY / WAIT / RECALC / FREEZE / FATAL) + RetryBudget (R1).
  Pure data + pure functions, no MT5 import.
- broker_port: the outbound execution surface (BrokerPort protocol,
  Fill/Placed/Done/Refusal results), SimBroker (perfect broker + the
  tester's terminal model for parity tests) and the golden-replay pair
  (JournalingPort / ReplayBroker).
- engine_live: LiveTickGridEngine - overrides the client-initiated
  mutators to execute through a BrokerPort (§2a) and receives server-side
  facts through the inject_* API (§2b). Terminal-side simulators are
  disabled; reconciliation is the only sensory channel.
- sim_harness: the lockstep driver shape (terminal acts first -> inject ->
  engine steps) used by the parity/replay tests and mirrored by the real
  driver later.
- preflight: fail-loud account/terminal checks - the full matrix-§A
  A1-A13 suite (run_full_preflight + LiveConfig + the S1
  SingleInstanceLock) plus the TERMINAL_CONNECTED watchdog.
- reconcile: poll-based state snapshot/diff - broker events are a POKE,
  never the source of truth; LiveReconciler (§9.6) classifies via
  history deals/orders and routes facts into the engines' inject_* API;
  cold_adopt rebuilds the grid from the broker book (A14).
- wal: the §G write-ahead journal (fsync'd intent/result pairs) and the
  crash-window resolver - the double-send guard.
- mt5_broker: MT5Broker, the REAL BrokerPort (§9.6) - owns the WAL, the
  R1 retry loop, §B/§C retcode policy and the F1 freeze gate; raises
  LiveFatal on matrix-FATAL conditions.
- driver: the combat loop (§9.6) - startup per contract §6.4, §2b
  ordering, §D health polling, snapshots, BrokerFundsAccount
  (broker-authoritative funds per contract §4).
- alerts: operator alert hub; freeze/fatal fire the box's audible
  scripts/alert_user.ps1 channel.

Parity is enforced by tests/test_live_engine.py: LiveTickGridEngine +
SimBroker must be BIT-IDENTICAL to a plain TickGridEngine on the same tape
(market-only and op_stop ladders), plus a source-hash drift guard on every
parent mutator the live layer mirrors.

NOTHING here is imported by tester/optimizer paths - the tester's own
rejection model stays exactly as verified. MT5 imports happen inside
functions so the module tree stays importable on FARMNODE (which must never
import MetaTrader5)."""
