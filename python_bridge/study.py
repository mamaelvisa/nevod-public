# -*- coding: utf-8 -*-
"""Study dispatcher - the structural cure for hand-steering study processes
(user 2026-08-01: "чтобы для прогонов не требовалось постоянное подруливание").

An ad-hoc pool pinned to one box is blind to that box's load: a local RAM gate
can only WAIT, never RELOCATE, so it "works correctly" yet hangs, and a human
ends up killing it and moving it to the free machine by hand. This routes a batch
of SupervisorConfig jobs through dispatch.run_jobs instead - the lab's
cross-machine puller (local + FARMNODE pull from one queue; the remote side
mem-admits itself). On top of run_jobs it adds the two things a hands-off study
needs:

  * PLACEMENT that protects the box: local_workers is sized from ACTUAL free RAM
    at launch, minus a reserve for the other streams. A loaded box gets 0 local
    workers and the whole study runs on the idle remote - no OOM, no manual move.
  * A resync + data failsafe (_remote_preflight): the remote's python_bridge is
    re-tar'd every launch (so a just-edited worker flag actually ships) and a
    missing tick window is auto-slice-shipped; if the box is unreachable the
    study falls back to local-only, loudly, instead of failing.

Combined with set_bridge (a real .set -> cfg_dict), a study of hand-tuned sets is
now a first-class dispatched job. Resumable: one card per key in catalog_dir.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------- exit codes
# A DRIVER'S EXIT CODE MUST SAY WHICH OF THE TWO THINGS HAPPENED (T-209).
#
# `return 1 if failures else 0` reads as "the process died" to everything that
# watches it: the queue daemon writes `exit code 1` onto the ticket and the
# operator reads a crash. On 2026-09-04 that 1 actually meant "218 of 2080 jobs
# did not compute" - all 60 batches finished, the report built, and the hole sat
# in the thin-leg part of the sample where it shifted q on small deposits. The
# two outcomes need different reactions (a crash is relaunched, a HOLE is looked
# at by a human), so they get different codes:
#
#   0  every job of this call produced a card - or there was nothing to do
#   2  nothing produced: jobs failed and not one result came back
#   3  partial: results present AND some jobs failed - a hole in the sample
#
# 1 stays what it always was - the process itself died (exception, kill), which
# python reports on its own. Nothing here ever returns 1.
EXIT_OK = 0
EXIT_NOTHING = 2
EXIT_PARTIAL = 3

_EXIT_MEANING = {
    EXIT_OK: "все задания посчитаны",
    1: "процесс упал (исключение или снятие)",
    EXIT_NOTHING: "ничего не посчитано - выборки нет",
    EXIT_PARTIAL: "завершён, но часть заданий провалилась - дыра в выборке",
}
_EXIT_NOTE_RE = re.compile(r"exit code (-?\d+)")


def describe_exit_code(code: int) -> str:
    """What a study driver's exit code means, in one phrase."""
    return _EXIT_MEANING.get(code, "неизвестный исход")


def explain_ticket_note(note: str) -> str:
    """A failed ticket's note plus what its exit code MEANS.

    The daemon writes `exit code N` and nothing more (daemon.py::_reap), so
    every reader of a failed ticket had to carry this table in their head -
    which is how "218 jobs missing" was read as "the run crashed".

    NAMED AS A CONVENTION, NOT AS A FACT, and that is not pedantry: the queue
    holds tickets that failed long before this table existed (a campaign of
    2026-08-11 sits at `exit code 2`, which meant whatever the optimizer meant
    by it then). An unknown code is returned UNTOUCHED rather than labelled -
    an instrument that answers confidently about the wrong question is the
    failure this task is made of.
    """
    note = (note or "").strip()
    m = _EXIT_NOTE_RE.search(note)
    if not m or int(m.group(1)) not in _EXIT_MEANING:
        return note
    return f"{note} (по соглашению драйверов: {describe_exit_code(int(m.group(1)))})"


def study_exit(name: str, results: dict, failures: dict) -> int:
    """(results, failures) from dispatch_* -> exit code + one honest line.

    The drivers used to `return 0` unconditionally: a batch that lost a third
    of its jobs looked exactly like a clean one, both to the shell and to the
    queue. Prints N of M so the reader sees the size of the hole, not just its
    existence (the trade/turnover-column rule, applied to jobs)."""
    done, bad = len(results or {}), len(failures or {})
    total = done + bad
    code = EXIT_OK if not bad else (EXIT_NOTHING if not done else EXIT_PARTIAL)
    print(f"[study:{name}] итог: заданий {done} из {total} посчитано, "
          f"провалено {bad} -> код {code} ({describe_exit_code(code)})", flush=True)
    if bad:
        keys = sorted(failures)
        print(f"[study:{name}] провалены: {', '.join(keys[:8])}"
              f"{' ...' if len(keys) > 8 else ''}", flush=True)
    return code


def _card_path(catalog_dir: str, key: str) -> str:
    return os.path.join(catalog_dir, f"{key}.json")


def card_fingerprint(symbol: str, cfg: dict, date_from: str, date_to: str,
                     worker_flags: list) -> str:
    """The input fingerprint a study card records (T-504). Resume used to be
    keyed by the card FILE NAME only: a re-run with another geometry, window
    or worker flag under the same catalog_dir printed "all N cards present"
    and exited 0 on yesterday's money (rv-bridge-3 F3). The window is the
    one REQUESTED by the caller, so a re-run with the same arguments matches."""
    from python_bridge.catalog.fingerprint import config_fingerprint
    body = {k: v for k, v in (cfg or {}).items() if k != "symbol"}
    return config_fingerprint(dict(body, symbol=symbol), (date_from, date_to),
                              worker_flags=list(worker_flags or []))


def _resume_refusal(catalog_dir: str, key: str, fp: str, cfg: dict | None = None) -> str | None:
    """None = the existing card was computed from THIS input, skip it.
    Otherwise the reason it cannot stand for this job. The card is never
    overwritten or deleted here: a card without a fingerprint (written before
    T-504) is "unknown", and a foreign one is someone's paid-for evidence -
    the operator moves it or picks another catalog_dir.

    cfg (T-523, R4): the job's config - the card does not store it. When it asks
    for the selective risk-off lever, a card whose fingerprint matches is
    reusable only if its payload carries `riskoff_stats`: a worker on a stale
    copy of the code drops the lever keys silently, returns the OFF run, and the
    card is stored under the lever-ON fingerprint (see
    fingerprint.lever_marker_missing)."""
    from python_bridge.catalog.fingerprint import fp_state, lever_marker_missing
    try:
        with open(_card_path(catalog_dir, key), encoding="utf-8") as f:
            card = json.load(f)
    except (OSError, ValueError) as e:
        return f"card {key} unreadable ({type(e).__name__}) - not overwritten"
    state = fp_state(card if isinstance(card, dict) else {}, fp)
    if state == "match":
        if cfg is not None and lever_marker_missing(cfg, card):
            return (f"card {key} matches the lever-ON fingerprint but its payload carries no "
                    f"riskoff_stats - the worker that computed it did not execute the risk-off "
                    f"rule (a stale copy of the code drops the keys silently) - refused, not "
                    f"reused and not overwritten; move it away or use another catalog_dir")
        return None
    return (f"card {key} exists but was computed from "
            f"{'an UNKNOWN input (no fingerprint)' if state == 'unknown' else 'ANOTHER input'}"
            f" - refused, not reused and not overwritten; move it away or use "
            f"another catalog_dir")


def _size_local_workers(reserve_gb: float, per_worker_gb: float, cap: int) -> int:
    """Local slot count, delegated to the SHARED fleet policy (T17).

    It used to be memory-only, which had two consequences worth keeping in
    mind: an 8-core box was happily handed 8+ workers because RAM allowed
    it, and scripts/fleet.py - judging load by its own constants - would
    then report an UNDERLOAD nobody could act on. One policy now answers
    both questions, so "running < target" means exactly one thing.

    Falls back to the old arithmetic if the policy import fails: a study
    must not die because the monitor's module moved.
    """
    import psutil
    avail_gb = psutil.virtual_memory().available / 2**30
    try:
        from python_bridge.fleet_policy import HostSample, target_workers
        s = HostSample(name="local",
                       cores=psutil.cpu_count(logical=False) or 1,
                       mem_total_gb=psutil.virtual_memory().total / 2**30,
                       mem_avail_gb=avail_gb,
                       swap_used_gb=psutil.swap_memory().used / 2**30,
                       swap_is_pressure=False,
                       disks={"cache": psutil.disk_usage(
                           os.path.realpath(os.path.join(ROOT, "tick_cache"))).free / 2**30})
        return target_workers(s, per_worker_gb, cap=cap,
                              reserve_gb=reserve_gb).target
    except Exception:   # noqa: BLE001
        return int(max(0, min(cap, (avail_gb - reserve_gb) // per_worker_gb)))


def wait_for_io_headroom(remote_host: str, max_full_pct: float = 20.0,
                         max_wait_sec: float = 1800.0,
                         poll_sec: float = 60.0) -> bool:
    """I/O-CONCURRENCY GATE (2026-08-04 incident): the farm's admission
    control counts RAM only, so four studies streaming multi-GB tick
    windows off the single /data volume saturated the disk queue - load
    hit 110 on a 120-core box purely from D-state tasks, and sshd could
    not even finish a banner exchange for 11 minutes (ping and iLO stayed
    fine the whole time; RAM and CPU were never the constraint - the
    proof was /proc/pressure/io `full avg60=22.67` vs cpu `full=0`).

    A study about to add its own multi-GB streams therefore waits until
    the remote's I/O stall pressure drops below max_full_pct. Advisory
    and self-limiting: it throttles only the CALLER, never other
    sessions' runs. Returns True when there is headroom, False if the
    wait ran out (the caller decides whether to proceed anyway - a study
    that never starts is its own kind of failure)."""
    import subprocess
    import time as _time
    from python_bridge.dispatch import SSH_OPTS

    deadline = _time.time() + max_wait_sec
    waited = 0.0
    while True:
        try:
            out = subprocess.run(
                ["ssh", *SSH_OPTS, remote_host, "cat /proc/pressure/io"],
                capture_output=True, text=True, timeout=30).stdout
            full = next((ln for ln in out.splitlines() if ln.startswith("full")), "")
            pct = float(dict(kv.split("=") for kv in full.split()[1:]).get("avg60", 0.0))
        except Exception as e:  # noqa: BLE001 - unreadable pressure must not block a study
            print(f"[study] I/O gate: cannot read remote pressure ({e!r}) - proceeding",
                  flush=True)
            return True
        if pct <= max_full_pct:
            if waited:
                print(f"[study] I/O gate: remote calm again "
                      f"(io full avg60={pct:.1f}% after {waited/60:.0f} min) - starting",
                      flush=True)
            return True
        if _time.time() >= deadline:
            print(f"[study] I/O gate: still busy (io full avg60={pct:.1f}%) after "
                  f"{max_wait_sec/60:.0f} min - starting ANYWAY (loud)", flush=True)
            return False
        print(f"[study] I/O gate: remote disk saturated (io full avg60={pct:.1f}% > "
              f"{max_full_pct:.0f}%) - waiting {poll_sec:.0f}s so this study does not "
              f"pile onto another session's streams", flush=True)
        _time.sleep(poll_sec)
        waited += poll_sec


def _write_cards(name: str, symbol: str, date_from: str, date_to: str,
                 worker_flags: list, catalog_dir: str, results: dict,
                 configs: dict | None = None) -> None:
    """One card per finished job (atomic; the catalog is the resume unit).
    configs {key: cfg}: when given, the card records its input fingerprint
    (T-504) - the thing resume compares, since the config itself is not
    stored on a study card."""
    for key, payload in results.items():
        card = {"study": name, "key": key, "symbol": symbol,
                "window": [date_from, date_to], "worker_flags": worker_flags,
                "payload": payload}
        if configs is not None and key in configs:
            card["input_fp"] = card_fingerprint(symbol, configs[key], date_from,
                                                date_to, worker_flags)
        path = _card_path(catalog_dir, key)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(card, f, ensure_ascii=False, default=str)
        os.replace(tmp, path)


def clamp_window_to_cache(symbol: str, date_from: str, date_to: str,
                          clamp: bool = True) -> str:
    """CACHE-EDGE GUARD (2026-08-02, user directive after the DENYA
    baseline quietly fell to slow local-only): a study window whose
    date_to lies past the tick-cache edge makes _remote_preflight fail
    "no covering window" and the WHOLE study grinds local-only while the
    farm idles - correct-looking, silently degraded. Studies are
    cache-only consumers, so the honest options are: LOUDLY clamp
    date_to to the covered edge (default - подстройка), or refuse.
    The conversion pair's edge caps the window too (both feeds ride the
    same fetch window in the worker). Returns the (possibly clamped)
    date_to as ISO; raises when nothing covers date_from at all."""
    from . import tick_cache
    from .basket_builder import conversion_rule_for_currency
    from . import symbol_spec

    d_from = datetime.fromisoformat(date_from)
    d_to = datetime.fromisoformat(date_to)
    edges = {}
    edges[symbol] = tick_cache.cache_edge(symbol, d_from)
    try:
        conv_rule = conversion_rule_for_currency(symbol_spec.load(symbol).currency_profit)
    except Exception:  # noqa: BLE001 - no spec = no conv knowledge; symbol edge decides
        conv_rule = None
    if conv_rule is not None and conv_rule[0] != symbol:
        edges[conv_rule[0]] = tick_cache.cache_edge(conv_rule[0], d_from)

    missing = [s for s, e in edges.items() if e is None]
    if missing:
        raise RuntimeError(
            f"[study] NO cached tick window covering {date_from} for "
            f"{','.join(missing)} - sync the cache first (study would silently "
            f"degrade to local-only broker-fetch paths)")
    edge = min(edges.values())
    if edge >= d_to:
        return date_to
    if not clamp:
        raise RuntimeError(
            f"[study] window {date_from}..{date_to} exceeds the cache edge "
            f"{edge:%Y-%m-%d} for {','.join(edges)} and clamping is disabled")
    print(f"[study] WINDOW CLAMPED to cache edge: {date_to} -> {edge:%Y-%m-%d} "
          f"(edges: {', '.join(f'{s}={e:%Y-%m-%d}' for s, e in edges.items())}) - "
          f"refetch the symbol to run the full window", flush=True)
    return edge.strftime("%Y-%m-%d")


#: Тиков в СУТКИ у четырёхлетнего FX-окна - не догадка, а тот же замеренный
#: пункт, на котором стоит fleet_policy.slot_mb_for_ticks: 100e6 тиков за
#: ~1460 суток. Нужен ровно там, где локального паркета нет и window_ticks
#: молчит: без общего масштаба измеренные окна (десятки миллионов) и
#: неизмеренные (десятки суток) нельзя класть в один порядок.
TICKS_PER_DAY_FX = 100e6 / 1460.0


def tick_cost(symbol: str, date_from: str, date_to: str):
    """Оценщик цены задания для run_jobs (T-226): тики ЕГО окна.

    Возвращает cost_of(key, job) - LPT-хук диспетчера кормит ферму в порядке
    убывания этой величины. Задания ОДНОГО dispatch_configs делят окно, и
    цена у них равна: там перестановки не будет и не должно быть. Смысл
    появляется у dispatch_multi_symbol (у каждого задания свои
    __symbol__/__date_from__/__date_to__) и у прогонных драйверов, чьи ноги
    разной длины - там четырёхлетнее окно уходило в хвост просто потому, что
    его ключ стоял в словаре последним.

    Тиковый счёт берётся из МЕТАДАННЫХ паркета (window_ticks не читает
    данные), поэтому один и тот же (symbol, from, to) считается один раз на
    вызов: словарь заданий кампании - это сотни ключей на единицы окон.
    """
    from python_bridge.fleet_policy import window_ticks

    cache: dict = {}

    def cost_of(_key: str, job: dict) -> float:
        sym = job.get("__symbol__", symbol)
        d0 = job.get("__date_from__", date_from)
        d1 = job.get("__date_to__", date_to)
        ck = (sym, d0, d1)
        if ck not in cache:
            n = window_ticks(sym, d0, d1)
            if n is None:
                # паркета под это окно на ЭТОЙ машине нет (типовой случай для
                # фермерских кампаний). Длина окна в сутках x цена суток -
                # оценка грубая, но монотонная по тому же признаку, который и
                # решает: длинное окно считается дольше короткого
                try:
                    days = (datetime.fromisoformat(str(d1))
                            - datetime.fromisoformat(str(d0))).days
                except Exception:       # noqa: BLE001 - окно без дат = цена 0
                    days = 0
                n = max(0, days) * TICKS_PER_DAY_FX
            cache[ck] = float(n)
        return cache[ck]

    return cost_of


def dispatch_multi_symbol(name: str, jobs: dict, date_from: str, date_to: str,
                          worker_flags: list, catalog_dir: str, *,
                          remote_host: str = "worker@192.0.2.40",
                          remote_repo: str = "/home/worker/setka",
                          remote_max_workers: int | None = None,
                          mem_per_worker_mb: float = 3000.0, job_timeout: int = 10800,
                          local_workers: int = 0,
                          allow_local_fallback: bool = True) -> tuple[dict, dict]:
    """Multi-symbol batch in ONE run_jobs call (2026-08-02, user: «почему
    на 580 заняты только 4-5 ядер?» - the per-symbol dispatch_configs loop
    runs ONE worker at a time for single-job-per-symbol studies like the
    DENYA baseline; run_jobs already supports per-job __symbol__ meta, so
    a cross-pair study should ship as one parallel batch).

    jobs: {key: (symbol, cfg_dict)}. Per symbol: the cache-edge clamp is
    applied to ITS OWN window (per-job __date_to__), and _remote_preflight
    ships its slice; symbols whose preflight fails are skipped loudly
    (with allow_local_fallback=False) or left to local workers. Cards are
    written exactly like dispatch_configs. Resumable by existing cards."""
    from python_bridge.dispatch import RemoteSpec, run_jobs
    from python_bridge.optimize_supervisor_config_fast import _remote_preflight

    os.makedirs(catalog_dir, exist_ok=True)
    todo = {}
    symbols = {}
    failures: dict = {}
    fps = {key: card_fingerprint(sym, cfg, date_from, date_to, worker_flags)
           for key, (sym, cfg) in jobs.items()}
    for key, (sym, cfg) in jobs.items():
        if os.path.exists(_card_path(catalog_dir, key)):
            # T-504: an existing card counts as done only if it was computed
            # from THIS input; otherwise a loud failure, never a silent skip
            why = _resume_refusal(catalog_dir, key, fps[key], cfg)
            if why:
                print(f"[study:{name}] {why}", flush=True)
                failures[key] = why
            continue
        symbols.setdefault(sym, []).append(key)
        todo[key] = {**{k: v for k, v in cfg.items() if k != "symbol"},
                     "__symbol__": sym, "__date_from__": date_from}
    if not todo:
        if failures:
            print(f"[study:{name}] nothing to run: {len(failures)} card(s) of "
                  f"another input refused", flush=True)
        else:
            print(f"[study:{name}] all {len(jobs)} cards present, nothing to do", flush=True)
        return {}, failures

    remote_ok: set = set()
    for sym in sorted(symbols):
        try:
            d_to = clamp_window_to_cache(sym, date_from, date_to, clamp=True)
        except RuntimeError as e:
            print(f"[study:{name}] {sym}: {e}", flush=True)
            for k in symbols[sym]:
                failures[k] = str(e)
                todo.pop(k, None)
            continue
        for k in symbols[sym]:
            todo[k]["__date_to__"] = d_to
        if _remote_preflight(remote_host, remote_repo, sym,
                             datetime.fromisoformat(date_from),
                             datetime.fromisoformat(d_to)):
            remote_ok.add(sym)
        else:
            print(f"[study:{name}] {sym}: remote preflight FAILED", flush=True)
            if not allow_local_fallback:
                for k in symbols[sym]:
                    failures[k] = "remote preflight failed (local fallback disabled)"
                    todo.pop(k, None)
    if not todo:
        print(f"[study:{name}] nothing eligible after preflight", flush=True)
        return {}, failures

    eligible = {k for k, cfg in todo.items() if cfg["__symbol__"] in remote_ok}
    if remote_max_workers is None:
        # T-210 п.5 (05.09): the literal 24 sat here while the farm policy said
        # 104 - every sweep driver inherited a quarter of the ceiling. The
        # policy is the default; a caller still narrows it (memory, T-212).
        from python_bridge.fleet_policy import FARM_SLOT_CEILING
        remote_max_workers = FARM_SLOT_CEILING
    remote_spec = RemoteSpec(host=remote_host, repo_path=remote_repo,
                             max_workers=remote_max_workers,
                             mem_per_worker_mb=mem_per_worker_mb,
                             job_timeout_sec=job_timeout) if remote_ok else None
    print(f"[study:{name}] {len(todo)} jobs over {len(symbols)} symbols | "
          f"remote_ok={len(remote_ok)} | local_workers={local_workers}", flush=True)

    scratch = os.path.join(ROOT, "scratch", f"study_{name}")
    def _persist_one(key, payload):
        """Write the card the moment its job finishes (T-210 п.4, 05.09): the
        multi path wrote every card AFTER the batch, so a 148-job field ran
        four hours with nothing on disk and a dead dispatcher would have lost
        all of it - the 2026-08-06 lesson of dispatch_configs, one path over."""
        card = {"study": name, "key": key, "symbol": jobs[key][0],
                "window": [date_from, todo.get(key, {}).get("__date_to__", date_to)],
                "worker_flags": worker_flags, "payload": payload,
                "input_fp": fps[key]}
        path = _card_path(catalog_dir, key)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(card, f, ensure_ascii=False, default=str)
        os.replace(tmp, path)

    results, run_failures = run_jobs(
        jobs=todo, symbol=next(iter(symbols)), date_from=date_from, date_to=date_to,
        worker_flags=worker_flags, scratch=scratch, local_workers=local_workers,
        remote=remote_spec, job_timeout=job_timeout, remote_eligible=eligible,
        allow_local_fallback=allow_local_fallback, on_result=_persist_one,
        # T-226: у каждого задания СВОЁ окно - здесь LPT и решает
        job_cost=tick_cost(next(iter(symbols)), date_from, date_to))
    failures.update(run_failures)

    for key, payload in results.items():      # backstop: same writer, second pass is free
        _persist_one(key, payload)
    if failures:
        print(f"[study:{name}] {len(failures)} FAILED: "
              f"{list(failures)[:6]}{'...' if len(failures) > 6 else ''}", flush=True)
    return results, failures


def dispatch_configs(name: str, jobs: dict, symbol: str, date_from: str, date_to: str,
                     worker_flags: list, catalog_dir: str, *,
                     remote: bool = True, remote_host: str = "worker@192.0.2.40",
                     remote_repo: str = "/home/worker/setka", remote_max_workers: int | None = None,
                     mem_per_worker_mb: float = 3000.0, job_timeout: int = 10800,
                     local_reserve_gb: float = 8.0, local_per_worker_gb: float = 2.6,
                     local_cap: int = 8, clamp_to_cache: bool = True,
                     allow_local_fallback: bool = True) -> tuple[dict, dict]:
    """jobs: {key: cfg_dict} (a bridged SupervisorConfig WITHOUT 'symbol' - it is
    stripped here if present, since supervisor_worker injects it). Writes one
    card per NEW key to catalog_dir (existing cards are skipped -> resumable) and
    returns (results, failures) for the keys actually run this call."""
    from python_bridge.dispatch import RemoteSpec, run_jobs

    # cache-edge guard BEFORE anything else: a past-the-edge window must
    # clamp loudly (or refuse), never silently strand the study local-only
    date_to = clamp_window_to_cache(symbol, date_from, date_to, clamp=clamp_to_cache)

    os.makedirs(catalog_dir, exist_ok=True)
    todo = {}
    refused: dict = {}
    for k, cfg in jobs.items():
        if os.path.exists(_card_path(catalog_dir, k)):
            # T-504: resume by name only reused cards of another input
            why = _resume_refusal(catalog_dir, k, card_fingerprint(
                symbol, cfg, date_from, date_to, worker_flags), cfg)
            if why:
                print(f"[study:{name}] {why}", flush=True)
                refused[k] = why
            continue
        todo[k] = {kk: vv for kk, vv in cfg.items() if kk != "symbol"}
    if not todo:
        if refused:
            print(f"[study:{name}] nothing to run: {len(refused)} card(s) of "
                  f"another input refused", flush=True)
        else:
            print(f"[study:{name}] all {len(jobs)} cards present, nothing to do", flush=True)
        return {}, refused

    if remote_max_workers is None:
        # T-210 п.5: the policy ceiling is the default, not a literal 24
        from python_bridge.fleet_policy import FARM_SLOT_CEILING
        remote_max_workers = FARM_SLOT_CEILING
    remote_spec = None
    if remote:
        from python_bridge.optimize_supervisor_config_fast import _remote_preflight
        ok = _remote_preflight(remote_host, remote_repo, symbol,
                               datetime.fromisoformat(date_from), datetime.fromisoformat(date_to))
        if ok:
            remote_spec = RemoteSpec(host=remote_host, repo_path=remote_repo,
                                     max_workers=remote_max_workers,
                                     mem_per_worker_mb=mem_per_worker_mb,
                                     job_timeout_sec=job_timeout)
        else:
            print(f"[study:{name}] REMOTE PREFLIGHT FAILED -> local-only (loud)", flush=True)

    local_workers = _size_local_workers(local_reserve_gb, local_per_worker_gb, local_cap)
    if remote_spec is None:
        if not allow_local_fallback:
            # REMOTE-REQUIRED mode (2026-08-02: while the live bot owns local
            # MT5, a forced local worker pokes the live terminal's IPC) -
            # fail the batch loudly instead of grinding local
            print(f"[study:{name}] remote unavailable and local fallback DISABLED - "
                  f"skipping {len(todo)} job(s)", flush=True)
            return {}, {**refused,
                        **{k: "remote unavailable (local fallback disabled)" for k in todo}}
        local_workers = max(1, local_workers)   # local-only must make progress
    print(f"[study:{name}] {len(todo)}/{len(jobs)} jobs | local_workers={local_workers} "
          f"| remote={'ON('+str(remote_max_workers)+')' if remote_spec else 'OFF'}", flush=True)

    if remote_spec is not None:
        wait_for_io_headroom(remote_host)

    scratch = os.path.join(ROOT, "scratch", f"study_{name}")
    from python_bridge.dispatch import LostJobsError

    def _persist(key, payload):
        """Write each card the moment its job finishes.

        Cards used to be written only after the whole batch returned, so an
        interruption discarded everything already computed - the 2026-08-06
        blackout took 8 of 13 finished plateau runs with it. The catalog is
        resumable BY CARD EXISTENCE, so persisting per job makes a campaign
        restart pick up exactly where it stopped.
        """
        _write_cards(name, symbol, date_from, date_to, worker_flags,
                     catalog_dir, {key: payload}, configs=todo)

    try:
        results, failures = run_jobs(
            jobs=todo, symbol=symbol, date_from=date_from, date_to=date_to,
            worker_flags=worker_flags, scratch=scratch, local_workers=local_workers,
            remote=remote_spec, job_timeout=job_timeout, on_result=_persist,
            # T-210: REMOTE-REQUIRED must hold on the channel-death branch too
            allow_local_fallback=allow_local_fallback,
            # T-226: задания этого вызова делят окно, поэтому цена у них
            # РАВНА и порядок остаётся словарным (равные цены сортируются по
            # исходному индексу). Оценщик стоит здесь не ради перестановки
            # сегодня, а чтобы драйвер, встроивший в задание своё окно, попал
            # под LPT без правки этого файла
            job_cost=tick_cost(symbol, date_from, date_to))
    except LostJobsError as e:
        # a dead channel must not erase the runs that DID finish: write their
        # cards (resumable catalog), then let the loud failure propagate
        _write_cards(name, symbol, date_from, date_to, worker_flags,
                     catalog_dir, e.results, configs=todo)
        print(f"[study:{name}] {len(e.results)} finished card(s) SAVED before "
              f"the lost-jobs failure", flush=True)
        raise

    # backstop: on_result already wrote each card as its job finished, but a
    # second pass costs nothing and covers any callback that was skipped.
    # Goes through _write_cards on purpose - the inline copy that used to
    # live here wrote to a SHARED "<path>.tmp" with no pid, the same
    # concurrent-scratch-file race fixed in tick_cache today.
    _write_cards(name, symbol, date_from, date_to, worker_flags,
                 catalog_dir, results, configs=todo)
    failures = {**refused, **failures}
    if failures:
        print(f"[study:{name}] {len(failures)} FAILED: "
              f"{list(failures)[:5]}{'...' if len(failures) > 5 else ''}", flush=True)
    return results, failures
