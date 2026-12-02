# Remote compute worker (Linux, no MT5)

Deployed and verified end-to-end 2026-07-06 against the actual server
(192.0.2.40, user `q`, HP ProLiant FARMNODE Gen8, 4x Xeon E7-4880 v2 = 120
logical CPUs, 48GB RAM, Xubuntu 24.04).

## What this is

`remote_worker.py` runs the exact same supervisor-config trial computation
as `loadtest/supervisor_worker.py`, but **never imports MetaTrader5 or
mt5_feed** - it reads ticks/bars/pip_size purely from a local `tick_cache/`
directory that must be synced over from a machine with real MT5 access
first. If a required cache entry is missing it raises `tick_cache.CacheMiss`
immediately instead of trying (and failing) to reach MT5.

Verified: a real run on the server reproduced the Windows-side result
bit-for-bit (16 trades, $78.49 net profit, identical distributions) for the
same (config, symbol, window).

## One-time setup (already done on 192.0.2.40, kept here for
reference/redeploying elsewhere)

```bash
# on the remote box
mkdir -p ~/setka/tick_cache
python3 -m venv ~/setka/venv
~/setka/venv/bin/pip install --upgrade pip
~/setka/venv/bin/pip install pandas numpy pyarrow psutil python-dateutil
```

```powershell
# from the Windows machine (key auth already set up - see below)
scp -i $env:USERPROFILE\.ssh\remote_ed25519 -r python_bridge worker@192.0.2.40:~/setka/
python -m python_bridge.remote.sync_cache worker@192.0.2.40 /home/worker/setka
```

SSH key auth: keypair generated at `~/.ssh/remote_ed25519` on the
Windows machine; public key added to the server's `~/.ssh/authorized_keys`
for user `q`. Port 22 opened via `ufw allow from 192.0.2.40/24 to any port
22 proto tcp` (LAN-restricted, not open to the internet).

## Running a trial directly

```bash
ssh -i ~/.ssh/remote_ed25519 worker@192.0.2.40 \
  "cd ~/setka && ./venv/bin/python -m python_bridge.remote.remote_worker \
   test_cfg.json EURUSD 2025-01-01 2025-02-01 --grace-period-days 0 \
   --cache-dir /home/worker/setka/tick_cache"
```

## Dispatching from AdaptiveScheduler

`ssh_jobs.build_remote_job(...)` builds an ordinary `loadtest.scheduler.Job`
whose `command` is `["ssh", host, "cd ... && python3 -m ... remote_worker ..."]`
- `AdaptiveScheduler.run()` needs no changes to dispatch to it, since a Job
is just "argv for subprocess.Popen" regardless of whether that argv happens
to be an SSH invocation. A full local+remote mixed-pool scheduler (splitting
one optuna campaign's trials across both machines) is the natural next step
but wasn't built this session - `build_remote_job` is the piece that makes
it straightforward to add.

## Known characteristics / caveats

- **NUMA (RE-MEASURED 2026-07-17 - the paragraph below this one is the
  OLD state, kept for history)**: after the 2026-07-16 reboot the box
  now reports **4 REAL NUMA nodes** (15 physical + 15 HT CPUs and ~16GB
  each - the BIOS is no longer interleaving memory). Fresh sweep, warm
  page cache, remote_worker on cached EURUSD:
  - short trials (1 month, ~4s solo): N=15 -> 7s/6s (unpinned/pinned),
    N=30 -> 10s/10s, N=60 -> 18s/20s. Throughput saturates ~3.3
    trials/s past ~30 workers; **pinning gains nothing and slightly
    LOSES at N=60**.
  - long trials (5 months, 23s solo): N=20 -> 38s unpinned vs 39s
    pinned - **no pinning benefit on campaign-shaped work either**
    (~12x throughput at 20x concurrency).
  Why pinning doesn't help here: initially hypothesized that the
  dominant shared traffic is the mmap'd tick file's PAGE CACHE (single
  copy, lives in whichever node first read it; `--membind` only steers
  anon allocations). That hypothesis was then TESTED DIRECTLY (user's
  follow-up, same day): 4 physical copies of the window's files
  (448MB each), each warmed from its own node, workers pinned to their
  node reading ONLY their node's copy via `--cache-dir` - result 37s vs
  a same-session shared-cache unpinned control of 35s. Per-node cache
  distribution gains NOTHING either, so the N=20 slowdown (23s solo ->
  ~37s each) is NOT any node's memory controller saturating on the tick
  cache - the ceiling is something NUMA layout cannot address (workers'
  own anon working sets are already first-touch local; residual
  suspects: QPI background, package turbo budgets, kernel/IO at spawn).
  Per-node worker pools ("NUMA rooms", task #90) REJECTED on the full
  set of numbers: added complexity + two new failure modes (per-room
  OOM under strict membind with 2-5.5GB wide-window trials; extra
  copies to manage) for zero measured gain in BOTH configurations.
  Practical guidance: size FARMNODE concurrency by MEMORY via
  mem_calibration (not blind core count), expect ~linear scaling to
  ~20-30 workers and saturation beyond; don't bother with numactl.

- **NUMA (OLD, pre-2026-07-16-reboot state - superseded above)**: the
  server reported as a single NUMA node (BIOS memory interleaving).
  Measured then: 8 concurrent trials ~69s (1 trial ~67s), 24 concurrent
  ~99.6s (~16x throughput, ~67% efficiency).
- **SSH connection limit**: firing off 24 raw `ssh` sessions simultaneously
  produced one "Connection closed by 192.0.2.40 port 22" (23/24
  succeeded) - almost certainly sshd's default `MaxStartups` throttling
  concurrent (un)authenticating connections, not a compute failure. Fine at
  the concurrency levels tested; a production dispatcher pushing much
  higher concurrency should use SSH connection multiplexing (`ControlMaster`)
  or raise `MaxStartups` server-side rather than opening N fresh sessions.
- **peak_memory_mb on Linux is NOT a true peak** - psutil's `peak_wset`
  field is Windows-only; this script falls back to current RSS at the
  moment it's read (end of the trial), which can under-report the actual
  peak versus the Windows side's genuine high-water-mark tracking.
- Per-core speed for a single trial was comparable to the Windows machine
  (~67-69s either side for the same 1-month trial) despite this being much
  older server hardware (Ivy Bridge-EX, 2013-era) - the low idle clock
  speeds `inxi` reported (~1.2GHz on most cores) turned out to just be
  idle-state throttling, not a real ceiling; cores clock up fine under load.

## Updates since this README was written (see docs/ARCHITECTURE.md for the full picture)

- **2026-07-09**: the "SSH connection limit" caveat above stopped being
  theoretical - 28 simultaneous ssh/scp logins (one per remote slot, per
  job) actually wedged sshd/PAM in a real campaign (28 authenticated
  `sshd: worker@notty` sessions sat 11+ minutes without their exec channels
  ever spawning the command). Fix: `batch_runner.py`, which runs ON the
  remote box - ONE ssh session in, then a local `ThreadPoolExecutor` fans
  jobs out across N slots. Two modes: a plain finite batch (configs
  already staged, runs them all, returns) and `--watch` (continuously
  scans a directory for new configs until a `STOP` file appears - what
  campaigns' `optimize_supervisor_config_fast.py --remote-host` uses for
  its continuous local+remote trial dispatch).
- **2026-07-13**: a SEPARATE, isolated checkout was created at
  `~/nevod_worker` on the remote box, deliberately apart from `~/setka`
  (which has the user's own in-progress, sometimes-uncommitted core-engine
  work) - scripts that dispatch ad-hoc remote compute (not full campaigns)
  point at `~/nevod_worker`, never `~/setka`. Same day: a `~/setka/venv`
  rebuild (unrelated cleanup) silently dropped `psutil` to an empty
  namespace-package stub - `remote_worker.py` failed with
  `AttributeError: module 'psutil' has no attribute 'Process'` until
  reinstalled. Lesson: after ANY venv change on the remote box, re-verify
  with a real trial run, not just `pip list`/`import psutil` (which
  doesn't catch a broken namespace-package shadow).
- **2026-07-13**: `scripts/complete_cards_batch.py` (repo root) is a new
  caller of this subsystem - groups a batch of catalog cards' missing
  standard passes and dispatches the local share via AdaptiveScheduler,
  the remote share via one `batch_runner.py` (non-watch) call. Not a
  campaign trial search - a finite, upfront-known job list.
