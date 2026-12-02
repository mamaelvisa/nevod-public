"""Wraps a remote_worker.py invocation in an SSH command so it can be
handed straight to AdaptiveScheduler.run() as an ordinary Job - the
scheduler itself needs no changes to dispatch to a remote machine, since
Job.command is already just "argv for subprocess.Popen", and `ssh host
<command>` is exactly that.

The config JSON still needs to exist ON THE REMOTE machine before the SSH
command runs - build_remote_job() copies it over via scp as a side effect
of constructing the Job (a small, synchronous cost per job; fine at the
trial counts this project runs, would need batching/reuse for a much
bigger campaign).
"""

from __future__ import annotations

import os
import subprocess
import time
from datetime import datetime

from ..loadtest.scheduler import Job

# Generated 2026-07-06 for the LAN compute server (192.0.2.40) - see
# python_bridge/remote/README.md. Without an explicit -i, ssh falls back to
# its default identity search path (~/.ssh/id_rsa etc, none of which is
# this key), and with no matching key it can fall through to interactive
# password auth - which, launched non-interactively via subprocess with no
# TTY and no password on stdin, just sits there forever reading input that
# will never come. This bit real campaign runs (2026-07-06): jobs "dispatched"
# with zero CPU usage on either end for 20+ minutes, ssh processes open but
# idle, zero remote_worker processes ever actually starting on the remote
# box - a silent hang, not a fast, loud auth failure, is exactly the trap
# missing -i sets. -o BatchMode=yes is kept as a second line of defense so
# ANY future auth misconfiguration fails fast instead of hanging the same way.
_DEFAULT_IDENTITY_FILE = os.path.join(os.path.expanduser("~"), ".ssh", "remote_ed25519")

# ConnectTimeout 15 -> 45 (2026-07-27): under a full campaign the FARMNODE's
# sshd takes 20-40s just to serve its banner (fork starved by worker I/O,
# same on BOTH the LAN and the direct-gigabit path - it's one daemon), and
# every preflight was rolling dice against a 15s limit: one slow banner ->
# FAILSAFE -> the whole campaign silently degraded to local-only.
_SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=45", "-o", "StrictHostKeyChecking=accept-new"]


def _ssh_base_args(identity_file: str) -> list[str]:
    return ["-i", identity_file, *_SSH_OPTS] if identity_file else _SSH_OPTS


# A symbolic-name -> connection-params lookup so callers (the GUI,
# task_types.py) only ever say "farmnode", not repeat host/paths - the ONE
# place to update if the checkout moves or a second worker is added.
# REPOINTED 2026-07-28 (audit): this used to target ~/nevod_worker, a
# separate checkout justified in 2026-07-13 by "~/setka has the user's own
# uncommitted core work" - but since then EVERY campaign preflight tar-
# deploys the current python_bridge into ~/setka (it IS the deploy target),
# while ~/nevod_worker was last touched 2026-07-13 and synced by NOTHING -
# every GUI remote leg through it silently computed on two-week-old code.
KNOWN_WORKERS = {
    "farmnode": {
        "remote_host": "worker@192.0.2.40",
        "remote_repo_path": "/home/worker/setka",
        "remote_python": "/home/worker/setka/venv/bin/python3",
        "remote_cache_dir": "/home/worker/setka/tick_cache",
    },
}


def _scp_with_retry(local_path: str, remote_target: str, identity_file: str,
                     attempts: int = 3, delay: float = 2.0) -> None:
    """Observed in practice (2026-07-06): a handful of scp calls in quick
    succession against this server occasionally hit a transient "Connection
    closed by ... port 22" (a retry immediately afterwards succeeded, so
    likely sshd's MaxStartups throttling several near-simultaneous new
    connections rather than a real fault) - worth a few retries before
    surfacing it as a hard failure."""
    last_error = None
    for attempt in range(attempts):
        try:
            subprocess.run(["scp", *_ssh_base_args(identity_file), local_path, remote_target],
                            check=True, capture_output=True, text=True)
            return
        except subprocess.CalledProcessError as e:
            last_error = e
            if attempt < attempts - 1:
                time.sleep(delay)
    raise RuntimeError(f"scp {local_path} -> {remote_target} failed after {attempts} attempts: "
                        f"{last_error.stderr if last_error else ''}") from last_error


def build_remote_job(
    job_id: str,
    remote_host: str,
    remote_repo_path: str,
    remote_python: str,
    local_config_path: str,
    remote_config_path: str,
    symbol: str,
    date_from: datetime,
    date_to: datetime,
    grace_period_days: int = 21,
    direction: str = "both",
    reference_deposit: float = 10000.0,
    remote_cache_dir: str | None = None,
    identity_file: str = _DEFAULT_IDENTITY_FILE,
    check_stop_out: bool = False,
    account_leverage: int = 500,
    stop_out_level_percent: float = 50.0,
    enable_costs: bool = False,
    truncate_at_stop_out: bool = False,
    use_ledger_sweep: bool = False,
    enable_swap: bool = False,
    enable_commission: bool = False,
    delay_min_ms: int = 50,
    delay_max_ms: int = 200,
) -> Job:
    """remote_host: "user@192.0.2.40". remote_repo_path: wherever the
    python_bridge package was deployed on the remote box (parent directory
    containing python_bridge/). remote_python: usually "python3".
    remote_cache_dir: defaults to remote_repo_path + "/tick_cache" if not
    given (matching sync_cache.py's own default layout). identity_file:
    pass "" to fall back to ssh's own default identity search (e.g. if the
    target uses password auth or a differently-managed key) - see this
    module's _DEFAULT_IDENTITY_FILE comment for why an explicit key matters."""
    _scp_with_retry(local_config_path, f"{remote_host}:{remote_config_path}", identity_file)

    cache_dir = remote_cache_dir or f"{remote_repo_path}/tick_cache"

    extra_flags = ""
    if check_stop_out:
        extra_flags += (
            f" --check-stop-out --account-leverage {account_leverage} "
            f"--stop-out-level-percent {stop_out_level_percent}"
        )
        if truncate_at_stop_out:
            extra_flags += " --truncate-at-stop-out"
        if use_ledger_sweep:
            extra_flags += " --use-ledger-sweep"
    if enable_costs:
        extra_flags += " --enable-costs"
    if enable_swap:
        extra_flags += " --enable-swap"
    if enable_commission:
        extra_flags += " --enable-commission"

    remote_command = (
        f"cd {remote_repo_path} && {remote_python} -m python_bridge.remote.remote_worker "
        f"{remote_config_path} {symbol} {date_from.strftime('%Y-%m-%d')} {date_to.strftime('%Y-%m-%d')} "
        f"--reference-deposit {reference_deposit} --grace-period-days {grace_period_days} "
        f"--direction {direction} --cache-dir {cache_dir}"
        f" --delay-min-ms {delay_min_ms} --delay-max-ms {delay_max_ms}{extra_flags}"
    )

    return Job(
        job_id=job_id,
        command=["ssh", *_ssh_base_args(identity_file), remote_host, remote_command],
        date_from=date_from,
        date_to=date_to,
    )


# TEMPORARY (2026-07-13): a synchronous sibling to build_remote_job() for
# scripts/run_fixed_pass.py's single-card completion flow (see
# scripts/complete_card.py --host), added to let the Картотека GUI's bulk
# "к эталону" action spread compute across this machine and FARMNODE without
# waiting for a proper multi-machine worker/routing design (tracked
# verbally, not yet a ROADMAP.md item - revisit before relying on this for
# anything beyond ad-hoc load-spreading). Unlike build_remote_job() (which
# returns a Job for AdaptiveScheduler to run later, async, as part of a
# campaign), this runs the ssh call itself and returns the parsed result -
# there is no campaign scheduler in the GUI's queue daemon to hand a Job to.
def run_remote_fixed_pass(
    remote_host: str,
    remote_repo_path: str,
    remote_python: str,
    config: dict,
    symbol: str,
    date_from: str,
    date_to: str,
    reference_deposit: float,
    use_ledger_sweep: bool,
    remote_cache_dir: str | None = None,
    identity_file: str = _DEFAULT_IDENTITY_FILE,
    account_leverage: int = 500,
    grace_period_days: int = 21,
    timeout: float = 600.0,
    static_mode: bool = False,
) -> dict:
    """Runs ONE fixed pass (the same recipe scripts/run_fixed_pass.py uses
    locally - stop-out check+truncate, swap+commission on, 0/0 delay) on
    `remote_host` via python_bridge.remote.remote_worker, over ssh/scp - no
    shared filesystem needed, matching this module's existing pattern (the
    remote side only needs its own tick_cache, never touches the catalog).
    `config` is the card's own config dict (JSON-serializable); the caller
    (run_fixed_pass.py) keeps 100% ownership of reading/writing the catalog
    - this function is compute-only, like remote_worker.py itself.
    Raises RuntimeError on any ssh/parse failure - the caller falls back to
    a normal local run rather than silently losing the pass."""
    import json
    import tempfile
    import uuid

    cache_dir = remote_cache_dir or f"{remote_repo_path}/tick_cache"
    remote_cfg_name = f"_fixed_pass_cfg_{uuid.uuid4().hex[:8]}.json"
    remote_config_path = f"{remote_repo_path}/{remote_cfg_name}"

    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(config, f)
        local_config_path = f.name
    try:
        _scp_with_retry(local_config_path, f"{remote_host}:{remote_config_path}", identity_file)
    finally:
        os.remove(local_config_path)

    remote_command = (
        f"cd {remote_repo_path} && {remote_python} -m python_bridge.remote.remote_worker "
        f"{remote_cfg_name} {symbol} {date_from} {date_to} "
        f"--reference-deposit {reference_deposit} --cache-dir {cache_dir} "
        f"--grace-period-days {grace_period_days} "
        f"--check-stop-out --account-leverage {account_leverage} --truncate-at-stop-out "
        f"{'--use-ledger-sweep ' if use_ledger_sweep else ''}"
        f"--enable-swap --enable-commission --delay-min-ms 0 --delay-max-ms 0"
        # T-224 (06.09): the second silent adaptive path - remote_worker has
        # accepted --static-mode since 08.2026 and this call never sent it, so a
        # compatible card completed on a remote worker ran adaptively while its
        # card said static. The flag now travels with the pass.
        f"{' --static-mode' if static_mode else ''}; "
        f"rm -f {remote_cfg_name}"
    )
    proc = subprocess.run(
        ["ssh", *_ssh_base_args(identity_file), remote_host, remote_command],
        capture_output=True, text=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"remote fixed pass on {remote_host} failed (exit {proc.returncode}): {proc.stderr}")
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as exc:
        raise RuntimeError(f"remote fixed pass on {remote_host}: unparseable output: {proc.stdout!r}") from exc
