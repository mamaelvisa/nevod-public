# -*- coding: utf-8 -*-
"""T-229 п.6: the optimizer's campaign as a CLIENT of the shared job server.

THE GAP (operator, 06.09.2026 20:00, "вижу недогруз"). dispatch.run_jobs
became a pool client on 06.09 and the sweep/ladder drivers followed, but the
OPTIMIZER campaigns - optimize_supervisor_config_fast with --remote-host /
--remote-max-workers - kept opening their own private batch_runner watch
session. So the pool reported "пространств 0" while the farm carried 12
workers on 120 cores: the width of a campaign was a LITERAL from the command
line, and the one thing the pool exists to do - decide admission from a
single global memory budget - was never asked.

WHAT THIS MODULE IS. One small adapter around the ONE thing that differs
between the two paths: WHERE the campaign's configs are dropped and WHAT ssh
session reports completions. Everything else in the campaign's remote branch -
the publish pool, the poller, the tar fetch, the lease thread, the stall
watchdog, the master takeover, the teardown - is untouched, because that code
is a decade of incidents written down (2026-07-09 sshd wedge, 2026-08-11
ENOSPC wedge, T-203's unwritten STOP) and rewriting it to gain a queue would
be paying for the pool with the campaign.

    private (no pool)   <repo>/scratch/campaign_watch_<token>
                        ssh: batch_runner --watch, --max-workers N
    pool (fresh pulse)  <repo>/scratch/farm_pool/campaign_watch_<token>_<pid>_<hex>
                        ssh: farm_pool --follow <pool> <ns>

Two properties are load-bearing and both are tested:

* WITH NO PULSE NOTHING CHANGES. Same directory, same pre-launch pkill and
  rm -rf, same batch_runner command, same argv. The price of the pool must
  fall on the campaigns that use it, never on the ones that do not.
* THE POOL CAN DIE MID-CAMPAIGN. Then the channel DEMOTES itself: it opens
  today's private workspace, carries the fed configs and the results already
  produced across (one cp on the farm - nothing is re-asked and nothing is
  lost), and starts a batch_runner there. That is the campaign-level twin of
  run_jobs' T-179 return windows.

WIDTH MEANS SOMETHING DIFFERENT ON THE POOL, and this is the whole point:
--remote-max-workers stops being "how many workers this campaign starts" and
becomes an UPPER BOUND on its concurrent trials (the feeder's backpressure
still holds at max_workers + FARM_FEED_AHEAD in flight). How many of those
actually run is the server's decision, taken against one global memory budget
with every other driver's work in the same queue.
"""
from __future__ import annotations

import json
import os
import subprocess
import uuid

from .farm_pool import (DEAD_NAME, HEARTBEAT_MAX_AGE_SEC, NS_META,
                        heartbeat_age_cmd, parse_heartbeat_age)

#: name prefix of a campaign's remote workspace. It is the SAME on both paths
#: on purpose: the teardown's pkill pattern (`campaign_watch_[t]oken`) and the
#: manager's process identification both key off it, and a pool namespace that
#: did not carry the token would be invisible to the reap that owns it.
NS_PREFIX = "campaign_watch_"


class CampaignChannel:
    """Where one campaign's trials go on the farm, and what reports them back.

    Built and `open()`ed once, right after the preflight. After that the
    campaign only ever reads `cfg_dir` / `out_dir` (they MOVE on a demotion,
    so read them, never copy them into a local) and calls `start()`,
    `session_alive()`, `restart()`.
    """

    def __init__(self, *, ssh_cmd: list[str], host: str, repo_path: str,
                 python: str, campaign_token: str, symbol: str,
                 date_from: str, date_to: str, worker_flags: list[str],
                 cache_dir: str, max_workers: int, mem_per_worker_mb: float,
                 pool_mem_per_worker_mb: float, job_timeout: float,
                 lease_timeout: float, expect_core: str | None = None,
                 disk_mb: float = 0.0,
                 farm_pool=None, sp=None, log=None, target=None) -> None:
        self.ssh_cmd = list(ssh_cmd)
        self.host = host
        self.repo_path = repo_path
        self.python = python
        self.token = campaign_token
        self.symbol = symbol
        self.date_from = date_from
        self.date_to = date_to
        self.worker_flags = list(worker_flags)
        self.cache_dir = cache_dir
        self.max_workers = int(max_workers)
        #: private slot price for the PRIVATE batch_runner (its flag's
        #: contract, T-124) and the window price for the POOL (its budget is
        #: global, so a four-year FX leg must not be sold as a gold leg)
        self.mem_per_worker_mb = float(mem_per_worker_mb)
        self.pool_mem_per_worker_mb = float(pool_mem_per_worker_mb)
        #: DISK price of this campaign's window (T-238), MB of mmap sidecars.
        #: Only the POOL is told: the private batch_runner runs alone on the
        #: window it was given and has no second campaign to weigh it against.
        self.disk_mb = float(disk_mb)
        self.job_timeout = job_timeout
        self.lease_timeout = float(lease_timeout)
        self.expect_core = expect_core
        self.farm_pool = farm_pool
        self.sp = sp or subprocess
        self.log = log or (lambda m: None)
        self._target = target
        #: called after the workspace MOVES (a demotion), so the campaign can
        #: plant its LEASE in the new directory before the runner's first poll
        self.on_reopen = None
        self.pool_dir: str | None = None
        self.ns: str = ""
        self.cfg_dir: str = ""
        self.out_dir: str = ""
        self.why: str = ""
        self.demoted = False

    # -- the one decision ---------------------------------------------------
    def _age(self, spec, pool_dir):
        """Heartbeat age over THIS campaign's ssh wiring (and its fakes)."""
        try:
            r = self.sp.run([*self.ssh_cmd, heartbeat_age_cmd(pool_dir)],
                            capture_output=True, text=True, timeout=30)
        except Exception:  # noqa: BLE001 - no answer at all means no pool
            return None
        return parse_heartbeat_age(getattr(r, "stdout", None))

    def _decide(self) -> tuple[str | None, str]:
        """farm_pool_target verbatim - the kill switch, the staleness rule and
        the honest line are ONE address for every client (dispatch.py)."""
        from ..dispatch import RemoteSpec, farm_pool_target
        target = self._target or farm_pool_target
        spec = RemoteSpec(host=self.host, repo_path=self.repo_path,
                          python=self.python)
        return target(spec, self.farm_pool, age_probe=self._age)

    # -- ssh helpers --------------------------------------------------------
    def _run(self, cmd: str, **kw):
        return self.sp.run([*self.ssh_cmd, cmd], **kw)

    # -- open ---------------------------------------------------------------
    def open(self) -> None:
        pool_dir, why = self._decide()
        self.why = why
        if why:
            self.log(f"[ферма] {why}")
        if pool_dir:
            self._open_pool(pool_dir)
        else:
            self._open_private()

    def _open_pool(self, pool_dir: str) -> None:
        # UNIQUE PER RUN, not per campaign, and this is not cosmetic: the
        # server writes a CLOSED marker into a namespace it has finished, and
        # skips a namespace that carries one on every later scan. A resumed
        # campaign reusing its token would therefore feed a directory nobody
        # reads - a silent stall, the exact failure class this project keeps
        # paying for. The token stays in the NAME so the teardown's pkill
        # pattern still owns these workers.
        self.pool_dir = pool_dir
        self.ns = f"{NS_PREFIX}{self.token}_{os.getpid()}_{uuid.uuid4().hex[:6]}"
        self.cfg_dir = f"{pool_dir}/{self.ns}"
        self.out_dir = self.cfg_dir + "_out"
        # THE GENERATION FENCE STILL APPLIES - its PROCESS half. A killed or
        # requeued generation's workers outlive their runner and keep eating
        # farm CPU/RAM (2 GBPUSD workers ran 1h48m past their run's death,
        # 2026-07-31); at launch the only matches for this token are those
        # zombies. Only the DIRECTORY half is private-path-only: here the
        # directory is brand new, and the neighbours' are not ours to wipe -
        # an rm -rf inside a shared pool is the 04.09 cross-kill, one floor up.
        self._run(f"pkill -9 -f '{NS_PREFIX}{self.token}[/_ ]' 2>/dev/null; true",
                  capture_output=True, timeout=60)
        self._run(f"mkdir -p {self.cfg_dir} {self.out_dir}",
                  check=True, capture_output=True, text=True, timeout=60)
        self._ship_meta()
        # VERIFY THE CARD LANDED - do not feed a queue nobody reads. The
        # server registers a namespace only once NS.meta parses, so a card
        # lost to a bad shell or a full disk would leave the campaign writing
        # jobs into a directory the pool never scans: silent, and wearing the
        # exact face of the defect this whole item exists to remove ("пул
        # видит пространств 0"). One ssh, and the answer is a decision.
        if not self._meta_landed():
            self.log("[ферма] карточка сессии НЕ легла в пул - подавать в "
                     "очередь, которую никто не читает, нельзя; ухожу на "
                     "обычную watch-сессию")
            self._open_private()
            return
        self.log(f"[ферма] пространство имён в пуле: {self.ns}; цена слота по "
                 f"окну {self.pool_mem_per_worker_mb:.0f} МБ, потолок "
                 f"одновременных испытаний {self.max_workers} (сколько "
                 f"реально пустить, решает сервер по памяти)")

    def _ship_meta(self) -> None:
        """The session card the server reads before it takes a single job."""
        meta = {
            "symbol": self.symbol,
            "date_from": self.date_from,
            "date_to": self.date_to,
            "worker_flags": list(self.worker_flags) + ["--cache-dir", self.cache_dir],
            "python": self.python,
            # THE WINDOW PRICE, not the flat private slot price (T-229 risk
            # #1): the pool's budget is global, so a four-year FX leg sold as
            # a gold leg over-admits the whole farm, not just this campaign.
            "mem_per_worker_mb": self.pool_mem_per_worker_mb,
            # THE DISK PRICE OF THE WINDOW (T-238). 06.09 21:53: thirteen
            # four-year robo windows pinned ~3.6 GB of sidecars each and /data
            # (158 GB, 118 of tape) hit 100 percent while the admission, which
            # saw memory only, kept saying yes. A campaign is exactly the
            # client that feeds many trials of ONE window - so it declares the
            # window's bytes once and the server charges it once.
            "disk_mb": self.disk_mb,
            # --remote-max-workers AS A CEILING, not a session size: the server
            # runs at most this many of OUR trials at once and decides the
            # actual number against the global budget. Without it the feeder's
            # own backpressure (max_workers + FARM_FEED_AHEAD in flight) would
            # let the pool start four more than the operator asked for - on the
            # private path those four sit in batch_runner's queue instead.
            "max_running": self.max_workers,
            "job_timeout": self.job_timeout,
            "lease_timeout_sec": self.lease_timeout,
            # PINNED CORE TRAVELS IN THE CARD: the private path verifies the
            # farm's core in the preflight and runs under the campaign's own
            # environment; the shared server was started by somebody else,
            # with somebody else's environment, and may be resynced by a
            # neighbour mid-campaign. Without this the workers would compute
            # on whatever core happens to be on disk.
            "expect_core": self.expect_core,
            "client_pid": os.getpid(),
            "priority": 0,
        }
        blob = json.dumps(meta, ensure_ascii=False).encode("utf-8")
        # atomic: the server retries an unreadable card, but a card that
        # parses HALF way would be a session with the wrong window
        self._run(f"cat > {self.cfg_dir}/NS.meta.tmp && "
                  f"mv {self.cfg_dir}/NS.meta.tmp {self.cfg_dir}/NS.meta",
                  input=blob, capture_output=True, timeout=60)

    def _meta_landed(self) -> bool:
        try:
            r = self._run(f"[ -f {self.cfg_dir}/{NS_META} ] && echo ok "
                          f"|| echo no", capture_output=True, text=True,
                          timeout=30)
        except Exception:  # noqa: BLE001 - unanswerable means "assume lost"
            return False
        return "ok" in (getattr(r, "stdout", "") or "")

    def _open_private(self) -> None:
        """Today's path, byte for byte (see the campaign's own comments)."""
        self.pool_dir = None
        self.ns = f"{NS_PREFIX}{self.token}"
        self.cfg_dir = f"{self.repo_path}/scratch/{self.ns}"
        self.out_dir = self.cfg_dir + "_out"
        self._wipe_private_workspace()

    def _wipe_private_workspace(self) -> None:
        # GENERATION FENCE (2026-07-31, "доедание за убитыми прогонами"), moved
        # here verbatim from the campaign when the two paths were split: the
        # rm -rf below wipes the previous run's stale job/result FILES, but a
        # killed/requeued generation's WORKER processes are separate and
        # survive an abrupt batch_runner kill (orphaned, reparented) - they keep
        # eating farm CPU/RAM and race the fresh generation (seen live: 2
        # GBPUSD workers ran 1h48m after their run was killed, hand-pkilled).
        # The LEASE only fences an orphan batch_runner, never its orphan
        # children. So FIRST kill every process bound to THIS campaign token's
        # scratch (its batch_runner + all its workers): the token maps one
        # campaign at a time (manager serializes), so at launch the only
        # matches are dead-generation zombies - the fresh generation has not
        # started yet. Anchored so a token that prefixes another can't cross-
        # kill, and issued as a SEPARATE ssh call - a pkill sharing a command
        # line with unbracketed paths shoots its own shell (2026-07-09
        # isolation smoke). Then wipe + recreate a clean scratch.
        self._run(f"pkill -9 -f '{NS_PREFIX}{self.token}[/_ ]' 2>/dev/null; true",
                  capture_output=True, timeout=60)
        self._run(f"rm -rf {self.cfg_dir} {self.out_dir} && "
                  f"mkdir -p {self.cfg_dir} {self.out_dir}",
                  check=True, capture_output=True, text=True, timeout=60)

    # -- the ssh session ----------------------------------------------------
    def session_command(self) -> str:
        if self.pool_dir:
            # a follower, not a runner: it tails the server's progress.log and
            # prints it in batch_runner's format, so the campaign's poller and
            # its log parser are unchanged
            return (f"cd {self.repo_path} && {self.python} "
                    f"-m python_bridge.remote.farm_pool "
                    f"--follow {self.pool_dir} {self.ns}")
        mem_knob = f"--mem-per-worker-mb {self.mem_per_worker_mb:.0f} "
        return (
            f"cd {self.repo_path} && {self.python} -m python_bridge.remote.batch_runner "
            f"{self.cfg_dir} {self.out_dir} {self.symbol} {self.date_from} {self.date_to} "
            f"--max-workers {self.max_workers} --python {self.python} --watch "
            f"--job-timeout {self.job_timeout} {mem_knob}"
            f"--lease-timeout-sec {self.lease_timeout:.0f} "
            + " ".join(self.worker_flags) + f" --cache-dir {self.cache_dir}"
        )

    def start(self, log_file):
        return self.sp.Popen([*self.ssh_cmd, self.session_command()],
                             stdout=log_file, stderr=self.sp.STDOUT,
                             stdin=self.sp.DEVNULL, text=True)

    def session_alive(self) -> bool | None:
        """Is the thing that computes our trials still breathing?

        True / False / None = "the probe itself could not answer" (the caller
        keeps its stall timer as the backstop). The QUESTION differs per path
        and that is the point: on the private path it is "is there a
        batch_runner"; on the pool it is "is the server still writing its
        heartbeat" - our follower dying is already visible through poll().
        """
        if self.pool_dir:
            age = self._age(None, self.pool_dir)
            return False if age is None else age <= HEARTBEAT_MAX_AGE_SEC
        try:
            r = self._run("pgrep -fc 'remote[.]batch_runner' || echo 0",
                          capture_output=True, text=True, timeout=30)
            return (r.stdout or "").strip().splitlines()[-1].strip() != "0"
        except Exception:  # noqa: BLE001 - probe failed, the timer decides
            return None

    def restart(self, watch_proc, log_file):
        """Re-open the session after a death, DEMOTING if the pool is gone."""
        try:
            if watch_proc is not None and watch_proc.poll() is None:
                watch_proc.kill()
        except Exception:  # noqa: BLE001 - a session we cannot kill is still dead to us
            pass
        if self.pool_dir:
            pool_dir, why = self._decide()
            if pool_dir is None:
                self.log(f"[ферма] {why} (посреди кампании) - возвращаюсь на "
                         f"свою watch-сессию")
                self._demote()
            elif self._namespace_reaped():
                # THE SERVER IS ALIVE AND HAS DISOWNED US - a stale LEASE (our
                # process was frozen past lease_timeout_sec) makes the pool
                # kill this namespace's workers and mark it DEAD. Restarting
                # the follower into a DEAD namespace returns 3 forever, which
                # would look exactly like a hang; the honest answer is the
                # same one as a dead pool - come home to a watch session.
                self.log("[ферма] сервер заданий снял наше пространство имён "
                         "(аренда просрочена) - возвращаюсь на свою watch-сессию")
                self._demote()
            else:
                self.log("[ферма] сервер заданий жив - поднимаю follow заново")
        else:
            # today's behaviour on the private path, unchanged
            self._run("pkill -f batch_runner; true", capture_output=True, timeout=60)
        return self.start(log_file)

    def _namespace_reaped(self) -> bool:
        """Has the server marked OUR namespace DEAD (stale lease)?"""
        try:
            r = self._run(f"[ -f {self.cfg_dir}/{DEAD_NAME} ] && echo dead "
                          f"|| echo live", capture_output=True, text=True,
                          timeout=30)
        except Exception:  # noqa: BLE001 - unanswerable means "assume alive"
            return False
        return "dead" in (getattr(r, "stdout", "") or "")

    def _demote(self) -> None:
        """Pool -> private, carrying the work across in one command.

        WHY CARRY AND NOT RE-ASK. The configs the feeder already published are
        `inflight`: the campaign is waiting for exactly those run_ids, and
        nothing else will re-issue them (the sampler moved on). Results the
        server produced but the poller had not fetched yet come along for the
        same reason - re-running them would buy a duplicate the master
        deduplicates anyway, at the price of a farm slot.
        """
        old_cfg, old_out = self.cfg_dir, self.out_dir
        self.pool_dir = None
        self.demoted = True
        self.ns = f"{NS_PREFIX}{self.token}"
        self.cfg_dir = f"{self.repo_path}/scratch/{self.ns}"
        self.out_dir = self.cfg_dir + "_out"
        self._wipe_private_workspace()
        try:
            self._run(f"cp {old_cfg}/*.json {self.cfg_dir}/ 2>/dev/null; "
                      f"cp {old_out}/*.result.json {self.out_dir}/ 2>/dev/null; true",
                      capture_output=True, timeout=120)
        except Exception as e:  # noqa: BLE001
            # the campaign still finishes: unanswered trials become a master
            # takeover, which is the pre-T-229 behaviour
            self.log(f"[ферма] перенос заданий из пула не удался ({e!r}) - "
                     f"неотвеченные испытания заберёт местный подхват")
        if self.on_reopen is not None:
            try:
                self.on_reopen()
            except Exception:  # noqa: BLE001
                pass
        self.log(f"[ферма] задания и готовые результаты перенесены в "
                 f"{self.cfg_dir} - кампания продолжается своей watch-сессией")
