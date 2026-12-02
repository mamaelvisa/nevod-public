<!-- README for GitHub. Copy to the repository root as README.md. Russian version: README.ru.md -->
# Nevod

**A high-fidelity Python backtesting and research lab for grid trading strategies**
(Setka v1.43 family, MetaTrader 5). Built to measure, not to promise.

[English](README.md) | [Русский](README.ru.md)

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-lightgrey)
![License](https://img.shields.io/badge/License-GPL--3.0-blue)
![CI](https://github.com/mamaelvisa/nevod-public/actions/workflows/ci.yml/badge.svg)
![Status](https://img.shields.io/badge/Status-active%20research-green)

---

## What it is

Nevod is a line-by-line Python port of the trading logic of the **Setka v1.43**
grid expert advisor (MT5), plus a full laboratory around it: mass search,
optimization, walk-forward validation, cost books, and a results catalog with
provenance. The name comes from the Russian fishing seine ("nevod"): the grid
catches price with orders, Nevod drags the space of configurations.

The port is verified against the real MT5 tester, cycle by cycle, and is fast
enough to replace it for mass search. Around the verified core the lab grew
capabilities the MT5 tester does not have at all:

- **multi-symbol portfolios on one shared account** - joint margin, joint
  floor, basket composition, leave-one-out diagnostics;
- **a live trading layer** - the same core runs against a live broker feed,
  with a flight recorder, a watchdog, and "static twins" that reproduce a
  live bot's route tick by tick;
- **non-standard configurations and complex scenarios** - levers that do not
  exist in the original EA, synthetic tapes, crisis replays, null worlds,
  and a withdrawal machine for honest money accounting.

The lab's default answer to a hypothesis is a measurement, and negative
results are recorded as first-class citizens.

> **Disclaimer.** Nevod is a research instrument, not a trading advisor and
> not financial advice. It does not manage real money. Grid strategies carry
> the risk of losing the entire deposit; the whole point of the lab is to
> measure that risk honestly before anyone trades.

## Why it exists

- The MT5 strategy tester takes ~10 minutes per pass. A grid strategy has
  7+ coupled knobs; exploring them needs thousands of passes.
- The real tester is a black box: you cannot see which assumption broke, and
  a "profit gap" is unexplained by construction.
- The tester cannot run what the strategy needs most: baskets on a shared
  account, synthetic worlds, withdrawal regimes, and per-knee lever profiles.
- Grid strategies have a heavy tail (see *What the lab has measured*):
  conclusions drawn from a few lucky windows are worth nothing.

So the core was ported to Python and verified until it stopped being the
variable in the experiment.

## Verified fidelity

Two kinds of claims live here, and they are not the same thing:

- **Historical, reproducible by us only**: the parity with the real MT5
  tester below was measured in July 2026 on a tick corpus (tick_cache) that
  stays in the private workspace. The full verification report is in the
  repository - [CORE_VERIFICATION_REPORT.md](CORE_VERIFICATION_REPORT.md) -
  but a third party cannot re-run that comparison without an MT5 terminal
  and the corpus.
- **Reproducible by anyone**: `scripts/demo_verification.py` generates a
  deterministic synthetic tape (no data files, no MT5) and runs it through
  BOTH engines - the reference port and the fast event-driven engine - and
  checks the seven metrics bit-exact, twice, for a stable verdict. This is
  the determinism gate in miniature, and it is what CI runs on every push.

| Claim | Measurement |
|---|---|
| Cycle parity with the real MT5 tester | **90 of 90 cycles match to the second** (BUY 70/70, SELL 20/20), including a hung 15-knee basket built knee for knee (real -1062.99, core -1070.04) |
| Per-cycle profit residue | median **-0.002 USD/cycle** (machine zero); the rest is intra-second tick "knives" at TP boundaries |
| End-to-end profit gaps on reference configs | -0.18%, -0.45%, -0.83%; native asymmetric `.set` with all features: +0.50% |
| Community-set wave | 26 of 26 converted sets verified, median \|gap\| < 1% |
| Determinism gate | the reference config on a full 18.6M-tick window must reproduce 7 metrics **bit-exact** after any code change |
| Cross-platform parity | 94/94 sweeps bit-exact Windows vs Linux workers |
| Independent second engine | a from-scratch spec-written replica reproduces 73 198 of 73 201 baskets to the cent on 7 live legs across 3 eras |
| Live-route fidelity | a static twin of a live bot reproduced 24 of 24 cycles in a week, in order and depth |
| Speed | one run ~30 s (fast engine, 57x the reference engine) vs ~10 min in the MT5 tester; a 2500-trial campaign finishes in ~2.5 h |

Seven causes of divergence were found and closed, each down to the first
diverging tick: candle filter, schedule application timing, ULP price
arithmetic, demo-tester commission, MaxSpread x10 pre-multiplication,
reopen on the TP tick, and the swap-night calendar.

## Beyond the MT5 strategy tester

The MT5 tester is the reference for correctness, but not for research.
What the lab adds on top of the verified core:

| Area | MT5 strategy tester | Nevod |
|---|---|---|
| Portfolio testing | one symbol per agent pass; joint margin and joint floor are manual | many legs on one shared account: joint floating P&L, joint floor, one margin pool, per-leg contribution to the worst joint window |
| Basket tools | none | basket composition, leave-one-out "black sheep" detection, targeted re-optimization of one leg holding the rest byte-identical |
| Non-standard levers | only what the EA implements | levers beyond the EA: close-at-depth / close-at-age / close-at-floating thresholds, take-profit tiers per knee, falling take tiers, partial exits, take decay over basket age, add-on grids on a hung basket, risk-off windows |
| Complex scenarios | a fixed tape | synthetic tapes (AR(1) replicas, block-bootstrap worlds, spliced history, mirrored tapes), crisis replay with injected gaps, null campaigns to calibrate what search finds under no signal |
| Money rules | fixed deposit, no withdrawals | a withdrawal machine (profit leaves the account at TP; losses stay until covered) - the lab's money rule, with audits of every alternative |
| Search objectives | the EA's own report metrics | pluggable objectives: income per floor, capped income, consistent income, Pareto fronts; objective re-ranking of existing catalogs without recomputation |
| Walk-forward | manual folds | rolling IS/OOS folds with carry-over of open baskets, honest OOS floor, a noise floor for transfer claims |
| Result integrity | a report you must trust | sealed cards (SHA-256/HMAC), bit-exact determinism gate, a second independent engine as a cross-check |
| Scale | one pass at a time | one queue over local and remote workers, memory-priced admission, resumable campaigns |

## Interface and workflow

The project is built to be operated **through an AI agent**, not through a
graphical interface.

- A session starts with a machine-generated briefing and a documented
  protocol (what to read, what is running, what is open); the agent works
  from it, designs experiments, launches runs and writes findings into the
  registries.
- Every lab instrument is a script with a `--self-test`; every rule of the
  methodology has an executor (preflight checks and hooks). The workflow is
  rules-as-code end to end - the agent and the human both rely on the same
  enforced checks, not on memory.
- Graphical interface drafts exist (a strategy-tester GUI, a live-bots
  monitoring window, a portable-browser setup), but their functionality and
  implementation are **incomplete**. They are conveniences and monitoring
  aids, not the primary interface; the primary interface is the agent
  conversation plus the command line.

## Features

**Core and fidelity**

- Two engines - a slow reference port and a fast event-driven engine,
  compared bit-exact against each other on random tick streams.
- The determinism gate: the standing regression test for the core; no code
  change lands silently.
- A second, independent engine written from the specification, as a
  cross-check of the first.
- Cost books: swap, commission, spread pad, per-broker profiles; the same
  tape can be judged under several cost books at once.

**Search and optimization**

- Optuna single/multi-objective campaigns with sane search bands per
  instrument class (FX, XAUUSD), memory-priced scheduling, crash-safe resume.
- Pretester gates that refuse unviable candidates before the simulator
  (import, validation, MT5-compatibility, deposit, viability).
- Robustness screens on finalists: per-axis perturbation with worst-neighbour
  verdict, plateau gate, reach gate, danger scoring.
- Objective re-ranking: re-score existing catalogs under a different
  objective without recomputing a single trial.

**Portfolio and multi-symbol**

- One shared account for many legs: joint margin, joint drawdown, joint floor
  (measured at ~74% of the sum of individual floors on the basket studied).
- Basket composition with leave-one-out "black sheep" detection and targeted
  single-leg re-optimization.
- Per-leg judges (law / law by sign / property of the pair / nothing) and a
  global lever ledger with family-wise false-discovery accounting.

**Live layer**

- The same core runs against a live broker feed (demo accounts) through a
  live feed, live account and broker bridge, with a flight recorder.
- Static twins: any live route is reproducible in the backtester tick by
  tick, so a live bot's behaviour can be re-judged offline at any time.
- A watchdog with self-healing for stalled bots, a monitoring GUI window,
  and a portable-browser setup that runs on a minimal VPS.

**Scenario and synthetic worlds**

- Tick pipeline: symbol spec -> parquet tick cache -> gap detection and
  supervised repair -> quality sidecars travelling with every result.
- Synthetic tapes: AR(1) and block-bootstrap worlds, spliced history,
  mirrored tapes, injected gaps for crisis replay.
- Null campaigns: the production search run on no-signal worlds, to calibrate
  the "search maximum under the null" before believing any champion.
- A withdrawal machine (piggy-bank money rule) with audits of the old
  monthly-withdrawal regime.

**Methodology as code**

- Sealed result catalog: every run lands as a card with config, metrics,
  hourly curves, cycle log, and SHA-256/HMAC provenance; SQL-indexed.
- Champion passport: a leg is a champion only with a passport (1000+ day
  window, both sides alive, finite deposit, cost book applied).
- Rules as code: ASCII-math guard, table linter, caveat audit, ranking
  pre-check, money-rule audit - the methodology is enforced by preflight
  checks and hooks, not by memory.

## How it works

The pipeline is 20 stages, tick to set:

`symbol spec -> tick cache -> quality/gap repair -> search space ->
pretester gates -> trial engine -> Optuna campaign -> dispatch (local+remote)
-> queue manager -> result catalog -> recompute -> re-rank -> robustness
screens -> walk-forward -> acceptance -> basket composition -> .set export +
MT5 verification -> parity gate -> report`.

The full map with feedback loops: [docs/PIPELINE_MAP.md](docs/PIPELINE_MAP.md).

## Repository layout

```
python_bridge/   Python core: engine, search space, dispatch, catalog, reporting
logic/           original EA logic (MQL5), kept as the reference for the port
framework/       original EA framework (MQL5), reference only
scripts/         lab instruments: judges, audits, sweeps, gates, drivers
knowledge/       distilled community canon (grid methodology), with an INDEX
docs/            plan, findings registry, journal, task registry, reports
tests/           unit + self-tests for every lab instrument
```

## What is NOT in this mirror

The public repository is an export of a private research workspace, and it
is deliberately missing:

- **the tick corpus and the result catalogs** (tick_cache/, run_catalog/) -
  broker tick data and tens of thousands of sealed result cards stay
  private; the lab's tests detect "data absent" and skip such cases instead
  of failing (see tests/conftest.py, incident T-174);
- **the operational layer** - farm admission scripts, the assistant alert
  channel (a no-op stub keeps imports working), live-bot maintenance tools
  and the internal registries (findings, task registry, journal, operator
  manual) stay in the private workspace;
- **tests that cannot run without the private corpus or the operational
  machines** - they are excluded from the mirror; every test that IS
  published runs green (or self-skips on absent data) in CI;
- **the community set library** - only the sets quoted in the published
  canon digest are included.

Everything in this repository passes a sanitize audit: private IPs, account
logins, machine names and local paths are neutralized by the export script;
the audit fails the build on any leftover marker.

## Repository history

The project has been developed since 2026-07 in a private working tree
(3700+ commits). This public mirror started on 2026-11-26 as a sanitized
export, which is why the public history is short. New findings land here
through the same export path.

## Getting started

### Requirements

- Windows 10/11 (developed on Windows; remote workers run on Linux)
- Python 3.10+ (developed on 3.10.11)
- Python packages: `numpy`, `pandas`, `pyarrow`, `optuna`, `psutil`, `scipy`,
  plus `MetaTrader5` (MT5-related tests), `flask` (the GUI drafts) and
  `scikit-learn` (one Optuna-importance test)
- An MT5 terminal (only to export tick history once; everything else runs
  offline from the local cache)
- ~30 GB free disk space for a multi-year multi-symbol tick cache

### Install

```bash
git clone git@github.com:<owner>/nevod.git
cd nevod
python -m venv venv
venv\Scripts\activate        # Windows
pip install numpy pandas pyarrow optuna psutil scipy
```

### First steps

```bash
# core verification demo: synthetic tape, both engines, bit-exact (no data needed)
python -X utf8 scripts/demo_verification.py

# live briefing: open tasks, what is running, farm budget, health
python -X utf8 scripts/session_start.py

# core determinism gate (must stay green after any code change)
python scripts/verify_engine_determinism.py

# a small campaign on a cached tick window (launch detached from PowerShell)
python -m python_bridge.optimize_supervisor_config_fast EURUSD 2025-01-01 2025-06-01 ^
  --n-trials 500 --catalog-dir run_catalog/MY_FIRST --max-workers 4 ^
  --check-stop-out --truncate-at-stop-out --enable-swap --enable-commission ^
  --account-leverage 500

# verdict table and per-leg judge for a finished catalog
python scripts/verdict_table.py run_catalog/MY_FIRST
```

## Documentation

| Document | Purpose |
|---|---|
| [docs/PLAN.md](docs/PLAN.md) | why the project exists, the layers, the stop criterion |
| [docs/PIPELINE_MAP.md](docs/PIPELINE_MAP.md) | the 20-stage tick-to-set pipeline |
| [TESTER_CONCEPT.md](TESTER_CONCEPT.md) | the tester and reporting concept |
| [CORE_VERIFICATION_REPORT.md](CORE_VERIFICATION_REPORT.md) | how the core was verified against the real MT5 tester |
| [ROADMAP.md](ROADMAP.md) | GUI/CLI tester roadmap (draft) |
| [knowledge/starik/INDEX.md](knowledge/starik/INDEX.md) | distilled community canon of grid methodology |
| *(internal)* | the findings registry, the task registry, the journal and the operator manual stay in the private workspace |

## What the lab has measured (selected)

The lab's value is the measurement itself, including the negative ones:

- **The tail cannot be out-lengthened.** Excursion tail alpha ~1.35: the mean
  exists, the variance does not. 15 knees cover 99.89% of excursions, 80 knees
  cover 99.98% - quadrupling the ladder buys 0.09 points for triple the
  capital. The whole class of "make the grid tougher" solutions is closed by
  arithmetic; the lever that remains is truncation.
- **The cliff is per symbol.** The knee cliff is a step one knee wide; it
  lands at a different knee for every pair, and it is predictable.
- **Ranking geometry carries no signal.** On 5 legs the random half of
  candidates beats the selected half; ranking is allowed only where the
  pre-check (rank_signal) permits it.
- **The floor is calibrated by a crisis.** Capital requirements change by a
  factor of ~3 depending on whether one hour (2024-08-05) is inside the window;
  diversification saves 24-33% and saturates at 4 legs when the crisis is in.
- **A short window cannot tell a champion from noise.** The null campaign:
  the same production search on a five-month tape with no signal reaches
  income/floor 1.36-3.18. Any five-month maximum below ~3.1 is not "above
  zero" without a named null plank.
- **The broker changes the floor, not the income.** Leg ranking survives the
  switch of the cost book (rho 0.92-0.95), and does not survive the switch of
  the period.
- **Carry costs are first-order.** Swap and commission take ~7% of closed
  income per year; the side with the worse carry rate is the side with the
  worse result on 5 legs of 5.

All of this is quoted from the lab's internal findings registry (kept in the
private workspace); every number there carries its source.

## Contributing

Contributions in the lab's style are welcome:

- every claim carries a source (file:line, commit hash, or command output);
- a code change is followed by a judged mini-run before any long run;
- findings and tasks go to their registries (kept in the private workspace),
  not into prose;
- preflight checks (ASCII-math, table lint, caveat audit, ranking pre-check,
  money-rule audit) must stay green;
- `master` is the only working branch; `core` is a frozen rollback anchor -
  never commit to it.

## Status

Active research. The project follows an explicit stop criterion: if the
current directions do not yield a positive out-of-sample transfer, the honest
negative answer becomes the project's result (see docs/PLAN.md).

## License

The whole repository is licensed under the **GNU General Public License
v3.0** (see [LICENSE](LICENSE)). The vendor MQL5 framework under
`framework/` (InGrid, 2017) carries its own GPLv3 notice
(`framework/LICENSE`), which is compatible; the EA sources are freeware
whose authors published the sources of an older version. Contributions are
accepted under the same license.
