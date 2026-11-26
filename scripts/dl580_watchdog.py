# -*- coding: utf-8 -*-
"""Watches for FARMNODE sitting idle while a local campaign SHOULD be using
it, and for the local manager daemon getting silently wedged - both real
incidents this session (2026-07-14/15, see STATE.md's "KNOWN ISSUE"
entries): a manually pause/cancel'd RUNNING ticket left the daemon stuck
retrying the same illegal state transition forever (never dispatching
anything again), and separately 7/9 overnight campaigns crashed at
startup on a git-encoding bug, both looking identical from the outside -
"no load on FARMNODE" - for completely different reasons. User request,
2026-07-15: "можешь подключиться к этому скрипту [farmnode_stats_server.py]
и мониторить зависания, чтобы не стоять больше на паузе".

Data sources:
- FARMNODE's own stats HTTP endpoint (farmnode_stats_server.py, already running
  there for the ESP32 physical monitor - polled here read-only, zero
  extra load added to FARMNODE, same JSON the ESP32 itself consumes).
- The local queue (QueueStore) for whether a campaign ticket is currently
  "running" - the only ticket type that dispatches real remote work today
  (see manager/task_types.py) - so it's the only state FARMNODE load should
  ever correlate with.
- The local daemon's own log tail, watching for the exact wedge
  signature: the same "step error" line repeated back-to-back.

Deliberately does NOT auto-restart anything - tonight's two real
incidents needed genuinely different fixes (one a code bug, one a stuck
process), not a single canned recovery action. Alerts a human via
scripts/alert_user.ps1 (sound + Russian TTS) instead, with a cooldown so
one ongoing stall doesn't spam it. Runs forever; Ctrl+C or taskkill to
stop.
"""
import importlib
import os
import re
import subprocess
import sys
import time
from collections import deque

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# scripts/ appended LAST (nothing there may shadow another import) - for stan_alert (T-483)
sys.path.append(os.path.join(ROOT, "scripts"))

from python_bridge.manager.queue_store import QueueStore, DEFAULT_QUEUE_DIR  # noqa: E402
import stan_alert  # noqa: E402

FARMNODE_STATS_URL = "http://192.0.2.40:8790/farmnode"
DAEMON_LOG_CANDIDATES = [
    os.path.join(ROOT, "logs", "manager_daemon_stdout2.log"),
    os.path.join(ROOT, "logs", "manager_daemon_stdout.log"),
    os.path.join(ROOT, "logs", "manager_daemon.log"),
]
WATCHDOG_LOG = os.path.join(ROOT, "logs", "farmnode_watchdog.log")

POLL_INTERVAL_SEC = 60
# Load monitor (2026-09-03): this watchdog watches IDLENESS, the daemon and the
# disks - it never looked at memory, swap, OOM kills or feed depth, and that is
# exactly where under-load formed silently three times on 02-03.09 (cap
# literals diverged, feed_ahead pinned at 4, gold-derived slot ceiling). The
# monitor lives in its own module with its own self-test; it is CALLED here so
# no fifth daemon appears. Rare, like the disk check: each poll is an SSH probe.
LOAD_CHECK_EVERY_SEC = 10 * 60
# T-326 (д), 16.09.2026: the pool SERVER liveness is one ssh probe, and it used
# to ride only inside the ten-minute load pass - a deliberate server restart
# then waited up to ten minutes for the watchdog (16.09: two minutes of waiting
# read as «the watchdog did not raise it»). The probe now runs every minute in
# this loop; the load pass keeps its own call, so nothing there changes.
POOL_CHECK_EVERY_SEC = 60
IDLE_CORES_THRESHOLD = 5       # fewer busy cores than this counts as "idle" (120 total on FARMNODE)
STALL_STRIKES = 5              # consecutive idle-while-should-be-busy polls before alerting (~5 min)
WEDGE_REPEAT_THRESHOLD = 5     # identical consecutive daemon log lines = the known wedge signature
ALERT_COOLDOWN_SEC = 15 * 60   # don't re-alert for the same ongoing condition more than this often

# Disk-space guard (2026-07-25): the 100%-full FARMNODE disk silently killed the
# git backup and the cache sync for hours. Catch the fill PROACTIVELY, before
# it breaks anything, by checking a few filesystems every DISK_CHECK_EVERY_SEC
# and alerting once any crosses DISK_WARN_PERCENT. Checked far less often than
# the 60s poll (a disk fills over hours, not seconds, and each check is an SSH
# round-trip).
DISK_CHECK_EVERY_SEC = 10 * 60
DISK_WARN_PERCENT = 90
FARMNODE_SSH = "worker@192.0.2.40"
FARMNODE_FILESYSTEMS = ("/", "/home/worker/setka/tick_cache")  # root + the cache partition


def _log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(WATCHDOG_LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _alert(message: str, severity: str = "warn") -> None:
    """T-483 (28.09.2026): a TEXT notification to the operator's assistant
    assistant via scripts/stan_alert.py; the old voice (alert_user.ps1) speaks
    only when the text path fails. A lost alert keeps the old log signature
    (health_sweep.check_alert_channel greps it)."""
    _log(f"ALERT: {message}")
    if stan_alert.notify("farmnode_watchdog.py", message, severity=severity) == "lost":
        _log("  (alert_user.ps1 itself failed: stan_alert -> lost, logs/stan_alert.log)")


def _farmnode_cores_busy() -> int | None:
    try:
        # 15s, not 5 (2026-07-28): under a full campaign the FARMNODE's stats
        # service legitimately answers in 5-10s (same fork/IO starvation as
        # sshd) - a short timeout made the watchdog read "stats unavailable"
        # for whole evenings while the box was merely busy.
        r = requests.get(FARMNODE_STATS_URL, timeout=15)
        r.raise_for_status()
        return r.json().get("cores_busy")
    except Exception as e:  # noqa: BLE001
        _log(f"  (farmnode stats fetch failed: {e!r})")
        return None


def _local_running_campaign() -> str | None:
    store = QueueStore(DEFAULT_QUEUE_DIR)
    for t in store.list(states=("running",)):
        if t.type == "campaign":
            return t.id
    return None


def _daemon_log_path() -> str | None:
    """The daemon's log path, picked by FRESHNESS (newest mtime), not by a
    fixed priority order. Real incident (2026-07-15): the old order picked
    the first EXISTING candidate regardless of whether it was still being
    written to - a dead daemon's log from a stale run (mtime frozen at the
    moment it was killed) permanently shadowed a freshly-restarted daemon's
    live log if the stale file happened to sit earlier in
    DAEMON_LOG_CANDIDATES, so this watchdog kept re-alerting about a wedge
    that had already been fixed and restarted away, forever (every
    ALERT_COOLDOWN_SEC), because it never even looked at the live file."""
    candidates = [p for p in DAEMON_LOG_CANDIDATES if os.path.exists(p)]
    if not candidates:
        return None
    return max(candidates, key=os.path.getmtime)


def _tail_lines(path: str, n: int = 20) -> list[str]:
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.readlines()[-n:]


def _farmnode_disk_percent() -> dict:
    """Used-percent of each watched FARMNODE filesystem via one SSH df call.
    Empty dict on any failure (host down / ssh error) - a disk check that
    can't reach the box is not a disk problem, so it must never alert."""
    try:
        fields = " ".join(FARMNODE_FILESYSTEMS)
        r = subprocess.run(
            ["ssh", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes", FARMNODE_SSH,
             f"df --output=target,pcent {fields}"],
            capture_output=True, text=True, timeout=25,
        )
        if r.returncode != 0:
            return {}
        out = {}
        for line in r.stdout.splitlines()[1:]:  # skip header
            parts = line.split()
            if len(parts) >= 2 and parts[-1].endswith("%"):
                out[" ".join(parts[:-1])] = int(parts[-1].rstrip("%"))
        return out
    except Exception as e:  # noqa: BLE001
        _log(f"  (farmnode disk check failed: {e!r})")
        return {}


def _local_disk_percent() -> int | None:
    """Used-percent of the drive holding this repo (the local tick_cache +
    git repo live here). None on failure."""
    try:
        import shutil
        total, used, _free = shutil.disk_usage(os.path.abspath(os.sep.join([WATCHDOG_LOG, ".."])))
        return round(100.0 * used / total)
    except Exception:  # noqa: BLE001
        return None


def _check_disks(last_alert_ts: dict) -> None:
    """Alert (once per cooldown) if any watched filesystem - local or the two
    FARMNODE ones - is at/over DISK_WARN_PERCENT. Proactive guard for the exact
    2026-07-25 silent-fill incident."""
    local = _local_disk_percent()
    farmnode = _farmnode_disk_percent()  # one SSH call
    hot = []
    if local is not None and local >= DISK_WARN_PERCENT:
        hot.append(f"локальный диск {local}%")
    for fs, pct in farmnode.items():
        if pct >= DISK_WARN_PERCENT:
            hot.append(f"FARMNODE {fs} {pct}%")
    summary = f"local {local}%, " + (", ".join(f"{fs} {p}%" for fs, p in farmnode.items()) or "farmnode n/a")
    if hot:
        now = time.time()
        if now - last_alert_ts.get("disk", 0) > ALERT_COOLDOWN_SEC:
            _alert("Диск заканчивается: " + ", ".join(hot)
                   + f" (порог {DISK_WARN_PERCENT}%). Бэкапы/синк скоро начнут молча падать - "
                     f"почистить (scripts/tick_doctor.py, ~/.cache) или добавить места")
            last_alert_ts["disk"] = now
    else:
        _log(f"disk check: {summary}")


def _monitor_module():
    """farm_load_monitor, перечитанный, если его исходник правили (см. ниже)."""
    _here = os.path.dirname(os.path.abspath(__file__))
    if _here not in sys.path:            # ROOT is on the path, scripts/ is not
        sys.path.append(_here)
    import farm_load_monitor as _flm
    if getattr(_flm, "_source_changed", lambda: 0.0)() > 0:
        _flm = importlib.reload(_flm)
    return _flm


def main() -> None:
    os.makedirs(os.path.dirname(WATCHDOG_LOG), exist_ok=True)
    _log("watchdog started")
    idle_strikes = 0
    last_alert_ts: dict[str, float] = {}
    seen_wedge_line = None
    wedge_repeat_count = 0
    last_disk_check = 0.0
    last_load_check = 0.0
    last_pool_check = 0.0

    while True:
        now_top = time.time()
        # ПРОБА ПУЛЬСА ПУЛА РАЗ В МИНУТУ (T-326 д). Пропускается в ту минуту, когда
        # идёт тяжёлый проход: он зовёт ensure_pool сам, второй зов подряд -
        # лишний ssh и лишняя строка в журнале.
        if (now_top - last_pool_check >= POOL_CHECK_EVERY_SEC
                and now_top - last_load_check < LOAD_CHECK_EVERY_SEC):
            last_pool_check = now_top
            try:
                _line = _monitor_module().ensure_pool()
                if _line:
                    _log("  " + _line)
            except Exception as exc:                        # noqa: BLE001
                _log(f"  проба пульса пула не удалась: {exc}")
        if now_top - last_disk_check >= DISK_CHECK_EVERY_SEC:
            _check_disks(last_alert_ts)
            last_disk_check = now_top

        if now_top - last_load_check >= LOAD_CHECK_EVERY_SEC:
            last_load_check = now_top
            try:
                _here = os.path.dirname(os.path.abspath(__file__))
                if _here not in sys.path:        # ROOT is on the path, scripts/ is not
                    sys.path.append(_here)
                import farm_load_monitor as _flm
                # ПЕРЕЧИТАТЬ ПРИБОР, ЕСЛИ ЕГО ИСХОДНИК ПРАВИЛИ. python
                # кэширует модуль при ПЕРВОМ импорте и держит его всю жизнь
                # процесса - а сторож живёт сутками. 03.09 это стоило ложной
                # тревоги о свопе: порог починили в 20:48, сторож поднят в
                # 07:51 и до полуночи кричал редакцией, которой в файле уже
                # не было. Снаружи неразличимо - лог свежий, файл верный.
                # Модуль маленький и без состояния, перезагрузка идёт между
                # опросами, а не внутри воркеров, поэтому безопасна.
                if getattr(_flm, "_source_changed", lambda: 0.0)() > 0:
                    _flm = importlib.reload(_flm)
                    _log("монитор догруза перечитан: исходник правился после импорта")
                _flm.once()
            except Exception as e:      # noqa: BLE001 - сторож переживает прибор
                _log(f"монитор догруза упал: {e!r}")

        running_ticket = _local_running_campaign()
        cores_busy = _farmnode_cores_busy()

        if running_ticket and cores_busy is not None:
            if cores_busy < IDLE_CORES_THRESHOLD:
                idle_strikes += 1
                _log(f"ticket {running_ticket} running, FARMNODE cores_busy={cores_busy} "
                     f"(strike {idle_strikes}/{STALL_STRIKES})")
            else:
                if idle_strikes:
                    _log(f"FARMNODE back to cores_busy={cores_busy}, resetting stall counter")
                idle_strikes = 0
        else:
            idle_strikes = 0
            if running_ticket:
                _log(f"ticket {running_ticket} running, FARMNODE stats unavailable this poll")

        if idle_strikes >= STALL_STRIKES:
            now = time.time()
            if now - last_alert_ts.get("stall", 0) > ALERT_COOLDOWN_SEC:
                # LOG-ONLY since 2026-07-27 (user: «отключи голосовое о
                # зависании farmnode») - the evening's admission-control ramps
                # and long 4-year trials produce legitimate multi-minute
                # idle windows, and the voice alert cried wolf repeatedly.
                # Disk and daemon-wedge alerts keep their voice.
                _log(f"STALL (лог, без голоса): FARMNODE простаивает {STALL_STRIKES} минут подряд "
                     f"при запущенной кампании {running_ticket}")
                last_alert_ts["stall"] = now

        log_path = _daemon_log_path()
        if log_path:
            tail = _tail_lines(log_path)
            if tail:
                last = tail[-1]
                if last == seen_wedge_line and "step error" in last:
                    wedge_repeat_count += 1
                elif "step error" in last:
                    seen_wedge_line = last
                    wedge_repeat_count = 1
                else:
                    seen_wedge_line = None
                    wedge_repeat_count = 0
                if wedge_repeat_count >= WEDGE_REPEAT_THRESHOLD:
                    now = time.time()
                    if now - last_alert_ts.get("wedge", 0) > ALERT_COOLDOWN_SEC:
                        _alert("Демон очереди застрял - повторяет одну и ту же ошибку, "
                               "новые задачи не запускаются")
                        last_alert_ts["wedge"] = now

        time.sleep(POLL_INTERVAL_SEC)


if __name__ == "__main__":
    main()
