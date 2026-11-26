# -*- coding: utf-8 -*-
"""Re-run the python side of the 48 YEAR_VERIFY jobs whose py numbers were
computed on THIN tick data (2026-07-26, see refetch_thin_windows.py for the
discovery). The MT5 baselines are proven valid (fresh CHFJPY_s5 re-dispatch
reproduced the stored pass to the cent) and are NOT touched - this recomputes
ONLY st["python_results"] for the affected keys and regenerates the report.

Guards:
  - refuses to run unless logs/refetch_thin_windows_last.json says every
    window was installed dense (fail-loud chain, no blind trust);
  - state.json backed up first;
  - remote (FARMNODE) is AUTO-ENABLED with a failsafe (user directive
    2026-07-26 "проверь чтобы перепрогон АВТОМАТИЧЕСКИ распределился и на
    FARMNODE"): probe -> ship the 5 fresh dense slices (overwriting the thin
    same-hash files) -> DELETE the remote's stale .npy mmap sidecars (the
    mmap loader PREFERS them over the parquet, so a stale sidecar would
    silently serve thin data from under a dense parquet) -> resync code +
    density registry via _remote_preflight. Any failure -> LOCAL-ONLY +
    loud alert, never a silent half-sync. Even if something slips through,
    the density gate on the remote worker refuses thin data at run time -
    the run fails loudly instead of producing wrong numbers;
  - prior python_failures are merged back so the report keeps history.

Run detached AFTER the refetch:
    python scripts/rerun_thin_py.py
"""
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import stan_alert  # noqa: E402

THIN = {"AUDUSD", "EURUSD", "USDCAD", "USDJPY", "XAUUSD"}
REMOTE = "worker@192.0.2.40"
REMOTE_REPO = "/home/worker/setka"


def _log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def _alert(msg, severity="warn"):
    """T-483: a text to assistant via scripts/stan_alert.py (the old voice is its
    fallback); never raises. "warn" for the local fallback, "info" for the
    completion note."""
    stan_alert.notify("rerun_thin_py.py", msg, severity=severity)


def _sync_remote_dense(man) -> bool:
    """Make FARMNODE safe for this rerun: fresh dense slices + no stale mmap
    sidecars + current code + density registry. True only when EVERYTHING
    succeeded; any failure returns False (caller falls back to local)."""
    import year_verify_campaign as yv
    from python_bridge import tick_cache
    from python_bridge.dispatch import SSH_OPTS
    from python_bridge.optimize_supervisor_config_fast import _remote_preflight

    if not yv.probe_remote():
        return False
    d_from, _, fetch_to = yv._window(man)
    for sym in sorted(THIN):
        local = tick_cache._cache_path(sym, d_from, fetch_to, tick_cache._DEFAULT_CACHE_DIR)
        if not (os.path.exists(local) and tick_cache._parquet_ok(local)):
            _log(f"remote sync: local dense entry for {sym} missing/corrupt - abort remote")
            return False
        base = os.path.basename(local)
        # 1) kill the remote's STALE mmap sidecars FIRST (if the scp below
        #    dies midway we must never leave dense-parquet + thin-sidecars)
        subprocess.run(["ssh", *SSH_OPTS, REMOTE,
                        f"rm -f {REMOTE_REPO}/tick_cache/{base}.times.npy "
                        f"{REMOTE_REPO}/tick_cache/{base}.bid.npy "
                        f"{REMOTE_REPO}/tick_cache/{base}.ask.npy "
                        f"{REMOTE_REPO}/tick_cache/{base}.sha256"],
                       check=True, capture_output=True, timeout=30)
        # 2) ship the dense parquet + its verified quality sidecar
        files = [local, local + ".quality.json"]
        t0 = time.time()
        subprocess.run(["scp", *SSH_OPTS, "-q", *files,
                        f"{REMOTE}:{REMOTE_REPO}/tick_cache/"],
                       check=True, timeout=1800)
        _log(f"remote sync: {sym} dense slice shipped "
             f"({os.path.getsize(local)/1e6:.0f}MB, {time.time()-t0:.0f}s)")
    # 3) code + density registry (tar-over-ssh resync; also verifies the
    #    symbol cache presence for the heaviest conversion pair)
    if not _remote_preflight(REMOTE, REMOTE_REPO, "USDJPY"):
        _log("remote sync: _remote_preflight failed after slice ship")
        return False
    _log("remote sync: FARMNODE fully synced (slices + sidecars purged + code + registry)")
    return True


def main() -> int:
    import year_verify_campaign as yv

    # fail-loud chain guard: the refetch must have installed every window
    ref_path = os.path.join(ROOT, "logs", "refetch_thin_windows_last.json")
    try:
        ref = json.load(open(ref_path, encoding="utf-8"))
    except OSError:
        _log("refetch report missing - run refetch_thin_windows.py first")
        return 1
    bad = [r for r in ref if not r.get("ok")]
    if bad or {r["symbol"] for r in ref} != THIN:
        _log(f"refetch incomplete/failed for {[r['symbol'] for r in bad] or 'missing symbols'} - aborting")
        return 1

    man = yv.manifest()
    st = yv.load_state()
    shutil.copy2(yv.STATE_PATH, yv.STATE_PATH.replace("state.json", "state.preThinRerun.json"))

    affected = [j["key"] for j in man["jobs"]
                if (j["symbol"] in THIN or j.get("conversion_pair") in THIN)
                and j["key"] in st["python_results"]]
    _log(f"clearing {len(affected)} thin-data python results: {affected}")
    old_failures = dict(st.get("python_failures") or {})
    for k in affected:
        del st["python_results"][k]

    # AUTO-DISTRIBUTE to FARMNODE with a failsafe (user directive): remote is on
    # ONLY after a complete successful sync; anything less runs local + alerts.
    try:
        remote_ok = _sync_remote_dense(man)
    except Exception as e:  # noqa: BLE001
        _log(f"remote sync FAILED ({type(e).__name__}: {e}) - falling back to local")
        remote_ok = False
    st["remote_ok"] = remote_ok
    if not remote_ok:
        _alert("Пере-прогон 48 джобов: FARMNODE недоступен/не синкнулся - считаю ЛОКАЛЬНО (медленнее)")
    yv.save_state(st)

    _log(f"=== phase python (48 jobs, remote={'ON (FARMNODE)' if remote_ok else 'OFF - local only'}) ===")
    yv.phase_python(st, man)
    # merge failure history (phase_python overwrites with only this run's)
    st["python_failures"] = {**old_failures, **(st.get("python_failures") or {})}
    yv.save_state(st)
    _log("=== phase compare (regenerate report) ===")
    yv.write_report(st, man, final=True)
    yv.save_state(st)

    redone = [k for k in affected if k in st["python_results"]]
    _log(f"DONE. recomputed {len(redone)}/{len(affected)}; report regenerated")
    _alert(f"Пере-прогон py-стороны на плотных тиках завершён: "
           f"{len(redone)} из {len(affected)} джобов, отчёт обновлён", severity="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
