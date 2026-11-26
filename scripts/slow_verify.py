# -*- coding: utf-8 -*-
"""Fast->slow batch (#28/#29, 2026-07-25): re-run selected catalog candidates on
the SLOW reference engine IN PARALLEL and persist each as an engine="python_slow"
test_run (cycles+hourly_curves -> Отчёт balance/equity chart + trades table).

Candidate selection (pick one):
  --run-ids a,b,c   explicit (manual pick from the monitor)
  --pareto          the run_ids in <catalog>/_pareto_front.json (multi-objective)
  --top N           top-N completed trials by equity recovery factor (default)

Parallelism (2026-07-26, "максимально уходить от ручного пропихивания"):
LOCAL pool via loadtest.scheduler.AdaptiveScheduler (memory-aware) AND a
FARMNODE pool of ssh slots, auto-enabled with the standard failsafe. The remote
machine never sees the catalog: specs (job_spec JSONs) travel out, payloads
travel back, every add_test_result happens here. Remote preflight reuses
optimize_supervisor_config_fast._remote_preflight (code tar-resync + density
registry + AUTO-SHIP of the symbol/conversion-pair slices). Any remote
failure -> that job re-queues locally; preflight failure -> all local + alert.

Usage:
  python scripts/slow_verify.py <catalog_dir> <date_from> <date_to> [--top N | --pareto | --run-ids ...] [--no-remote]
"""
# netprofit:ok - сверяет быстрый движок с медленным на одних конфигах - обе стороны считают одну и ту же величину.
# Правило и цена ошибки: scripts/net_profit_lint.py (T-315, 15.09.2026).
import argparse
import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.catalog.store import RunCatalog  # noqa: E402
from python_bridge.loadtest.scheduler import AdaptiveScheduler, Job  # noqa: E402

REMOTE = "worker@192.0.2.40"
REMOTE_REPO = "/home/worker/setka"
REMOTE_PY = f"{REMOTE_REPO}/venv/bin/python"
REMOTE_SLOTS = 8
REMOTE_JOB_TIMEOUT = 4 * 3600


def _select_candidates(cat: RunCatalog, catalog_dir: str, args) -> list[str]:
    if args.run_ids:
        return [r.strip() for r in args.run_ids.split(",") if r.strip()]
    if args.pareto:
        path = os.path.join(catalog_dir, "_pareto_front.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return list(json.load(f).get("run_ids") or [])
        print("[slow-verify] нет _pareto_front.json - сначала прогони многокритериальную кампанию", flush=True)
        return []
    # default: top-N by SQL recovery_factor (which is the EQUITY RF, store.py
    # _sql_summary_fields), deduped, most-recent test_run per run wins via GROUP.
    df = cat.query("SELECT run_id, MAX(recovery_factor) AS rf FROM test_runs "
                   "WHERE recovery_factor IS NOT NULL GROUP BY run_id ORDER BY rf DESC")
    return [str(r) for r in list(df["run_id"])[:args.top]] if df is not None and len(df) else []


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("catalog_dir")
    ap.add_argument("date_from", help="YYYY-MM-DD")
    ap.add_argument("date_to", help="YYYY-MM-DD")
    ap.add_argument("--run-ids", default=None)
    ap.add_argument("--pareto", action="store_true")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--leverage", type=int, default=500)
    ap.add_argument("--max-workers", type=int, default=None)
    ap.add_argument("--no-remote", action="store_true",
                    help="disable the FARMNODE pool (default: auto-distribute with failsafe)")
    a = ap.parse_args()

    cat = RunCatalog(a.catalog_dir)
    cands = _select_candidates(cat, a.catalog_dir, a)
    if not cands:
        print("[slow-verify] нет кандидатов", flush=True)
        return 0
    df_dt = datetime.strptime(a.date_from, "%Y-%m-%d")
    dt_dt = datetime.strptime(a.date_to, "%Y-%m-%d")

    # build the catalog-free specs ONCE (also what travels to FARMNODE)
    from python_bridge.slow_verify_worker import job_spec
    specs = {}
    for rid in cands:
        s = job_spec(a.catalog_dir, rid)
        if s.get("error"):
            print(f"[slow-verify] {rid}: {s['error']} - пропуск", flush=True)
            continue
        specs[rid] = s
    if not specs:
        print("[slow-verify] нет валидных кандидатов", flush=True)
        return 0

    # ---- remote (FARMNODE) auto-enable with the standard failsafe ----------
    remote_ok = False
    if not a.no_remote:
        try:
            from python_bridge.optimize_supervisor_config_fast import _remote_preflight
            syms = sorted({s["symbol"] for s in specs.values()})
            remote_ok = all(_remote_preflight(REMOTE, REMOTE_REPO, sym,
                                              date_from=df_dt, date_to=dt_dt)
                            for sym in syms)
            if remote_ok:
                spec_dir = os.path.join(ROOT, "scratch", "slow_specs")
                os.makedirs(spec_dir, exist_ok=True)
                paths = []
                for rid, s in specs.items():
                    p = os.path.join(spec_dir, f"{rid}.json")
                    json.dump(s, open(p, "w", encoding="utf-8"))
                    paths.append(p)
                from python_bridge.dispatch import SSH_OPTS
                subprocess.run(["ssh", *SSH_OPTS, REMOTE,
                                f"mkdir -p {REMOTE_REPO}/scratch/slow_specs"],
                               check=True, capture_output=True, timeout=30)
                subprocess.run(["scp", *SSH_OPTS, "-q", *paths,
                                f"{REMOTE}:{REMOTE_REPO}/scratch/slow_specs/"],
                               check=True, timeout=600)
        except Exception as e:  # noqa: BLE001
            print(f"[slow-verify] ⚠ remote preflight/шиппинг упал ({type(e).__name__}: {e}) "
                  f"- считаю только локально", flush=True)
            remote_ok = False
        if not remote_ok:
            print("[slow-verify] ⚠ FAILSAFE: FARMNODE не готова - только локальный пул", flush=True)

    local_workers = a.max_workers or max(2, (os.cpu_count() or 8) - 2)
    rids = list(specs)
    if remote_ok:
        # weighted round-robin split by slot counts; a remote FAILURE re-queues
        # the job into the local list afterwards (never silently lost)
        k = REMOTE_SLOTS / (REMOTE_SLOTS + local_workers)
        remote_rids = rids[: int(round(len(rids) * k))]
        local_rids = rids[len(remote_rids):]
    else:
        remote_rids, local_rids = [], rids
    print(f"[slow-verify] {len(rids)} кандидат(ов) на МЕДЛЕННОМ движке "
          f"{a.date_from}..{a.date_to}: локально {len(local_rids)} (пул {local_workers}), "
          f"FARMNODE {len(remote_rids)} (слотов {REMOTE_SLOTS})", flush=True)

    lock = threading.Lock()
    done = {"ok": 0, "fail": 0}
    requeue_local: list[str] = []

    def _on_complete(res):
        try:
            last = (res.stdout or "").strip().splitlines()[-1]
            payload = json.loads(last)
        except Exception as e:  # noqa: BLE001
            with lock:
                done["fail"] += 1
            print(f"[slow-verify] {res.job_id}: не разобрал вывод ({e!r}); stderr: {(res.stderr or '')[-200:]}", flush=True)
            return
        m = payload.get("metrics")
        if not m or payload.get("error"):
            with lock:
                done["fail"] += 1
            print(f"[slow-verify] {res.job_id}: ОШИБКА {payload.get('error')}", flush=True)
            return
        # T-073: кривые приезжают в payload и раньше не переносились в
        # карточку - пол по такой карточке не считается, а значит и критерий
        # приёмки. Медленный путь пишет карточки наравне с быстрым.
        if payload.get("hourly_curves"):
            m["hourly_curves"] = payload["hourly_curves"]
        with lock:  # RunCatalog is one sqlite handle - serialize writes
            cat.add_test_result(res.job_id, engine="python_slow",
                                period=(a.date_from, a.date_to), metrics=m, deposit=a.deposit)
            done["ok"] += 1
        print(f"[slow-verify] {res.job_id}: OK [{getattr(res, 'where', 'local')}] "
              f"({len(payload.get('cycles') or m.get('cycles') or [])} циклов, "
              f"net={m.get('net_profit')}, trades={m.get('trades')})", flush=True)

    def _run_remote_one(rid: str):
        from python_bridge.dispatch import SSH_OPTS
        cmd = ["ssh", *SSH_OPTS, REMOTE,
               f"cd {REMOTE_REPO} && {REMOTE_PY} -m python_bridge.slow_verify_worker - - "
               f"{a.date_from} {a.date_to} --spec scratch/slow_specs/{rid}.json "
               f"--deposit {a.deposit} --leverage {a.leverage}"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=REMOTE_JOB_TIMEOUT)
            payload_line = (r.stdout or "").strip().splitlines()[-1] if (r.stdout or "").strip() else ""
            json.loads(payload_line)  # parse check only - _on_complete re-parses
            _on_complete(SimpleNamespace(job_id=rid, stdout=r.stdout,
                                         stderr=r.stderr, where="FARMNODE"))
        except Exception as e:  # noqa: BLE001 - remote hiccup => job returns home
            print(f"[slow-verify] {rid}: FARMNODE сорвался ({type(e).__name__}) - вернул в локальную очередь", flush=True)
            with lock:
                requeue_local.append(rid)

    def _local_jobs(rid_list):
        out = []
        for rid in rid_list:
            cmd = [sys.executable, "-m", "python_bridge.slow_verify_worker",
                   a.catalog_dir, rid, a.date_from, a.date_to,
                   "--deposit", str(a.deposit), "--leverage", str(a.leverage)]
            out.append(Job(job_id=rid, command=cmd, date_from=df_dt, date_to=dt_dt))
        return out

    remote_pool = None
    if remote_rids:
        remote_pool = ThreadPoolExecutor(max_workers=REMOTE_SLOTS, thread_name_prefix="farmnode-slow")
        remote_futures = [remote_pool.submit(_run_remote_one, rid) for rid in remote_rids]
    if local_rids:
        AdaptiveScheduler(max_workers=a.max_workers).run(_local_jobs(local_rids),
                                                          on_complete=_on_complete)
    if remote_pool is not None:
        for f in remote_futures:
            f.result()
        remote_pool.shutdown(wait=True)
    if requeue_local:
        print(f"[slow-verify] дочитываю локально {len(requeue_local)} джоб(ы) после сбоев FARMNODE", flush=True)
        AdaptiveScheduler(max_workers=a.max_workers).run(_local_jobs(requeue_local),
                                                          on_complete=_on_complete)
    try:
        cat.close()
    except Exception:  # noqa: BLE001
        pass
    print(f"[slow-verify] готово: {done['ok']} ok, {done['fail']} ошибок", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
