# -*- coding: utf-8 -*-
"""Repair walk-forward folds that infrastructure - not data - destroyed.

Born 2026-08-11: the cache volume filled up mid-run, every OOS leg of
T42 fold7 came back `OSError errno 28 (No space left on device)`, and the
driver recorded the fold as phase="done" with oos_incomplete=True. The
aggregate is honest about it (it counts error folds separately), but the
fold is a permanent HOLE: `done` is the one phase the resumable driver
skips, so re-launching the same walk-forward never reruns it.

That is the same defect class the driver already fixed for campaigns
(campaign_failed used to be a dead end, and GBPJPY silently shipped on
8 folds of 10). This closes it for the OOS half: an infrastructure
failure demotes the fold back to a phase the driver knows how to redo.

    python -X utf8 scripts/wf_repair.py run_catalog/T42_XAUUSD_1M
    python -X utf8 scripts/wf_repair.py run_catalog/T42_XAUUSD_1M --apply
    python -X utf8 scripts/wf_repair.py <dir> --apply --wait   # after the
                                          # owning driver exits

WHY THE OWNER CHECK IS NOT OPTIONAL: the driver loads wf_state.json ONCE
and keeps it in memory for the whole run, saving the whole dict after
every phase change. Editing the file under a live driver is not a race
that "usually works" - the next save silently overwrites the repair.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _load_wf_module():
    """Import walk_forward.py for its crash-safe state I/O.

    Re-implementing tmp->fsync->replace+.bak here would fork the very
    code whose absence cost a 26-hour run on 2026-08-07.
    """
    path = os.path.join(ROOT, "scripts", "walk_forward.py")
    spec = importlib.util.spec_from_file_location("_wf_for_repair", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def owner_pids(out_dir: str) -> list:
    """PIDs of live processes that own this walk-forward run.

    Matched on the run directory appearing in the command line - that is
    how a driver is launched (`walk_forward.py SYM ... --out-dir <dir>`),
    and it also catches a manually resumed one.
    """
    try:
        import psutil
    except Exception:                      # noqa: BLE001
        return [-1]                        # unknown: fail CLOSED, refuse
    needle = os.path.normcase(os.path.normpath(out_dir))
    tail = os.path.basename(needle.rstrip("\\/"))
    me = os.getpid()
    pids = []
    for p in psutil.process_iter(["pid", "cmdline", "name"]):
        try:
            if p.info["pid"] == me:
                continue
            cl = " ".join(p.info.get("cmdline") or [])
            if not cl or "python" not in (p.info.get("name") or "").lower():
                continue
            cln = os.path.normcase(cl)
            # A REPAIRER IS NOT A DRIVER (caught the first time this ran for
            # real, 2026-08-11): --relaunch carries the driver's own command
            # line as an argument, so this process matched itself and waited
            # for its own exit - forever. Any wf_repair process, mine or a
            # second operator's, is excluded; two repairers racing is a
            # different problem, and the state write is atomic anyway.
            if "wf_repair" in cln:
                continue
            if "walk_forward" in cln and (needle in cln or tail in cln):
                pids.append(p.info["pid"])
        except Exception:                  # noqa: BLE001
            continue
    return pids


def classify(state: dict) -> list:
    """(fold, verdict, reason) for every fold needing repair.

    Only INFRASTRUCTURE damage is repairable here. A fold whose legs
    computed fine and simply lost money is not damaged.
    """
    out = []
    for key in sorted(state.get("folds") or {}, key=_fold_order):
        st = state["folds"][key] or {}
        phase = st.get("phase")
        rows = st.get("oos_rows") or []
        if phase != "done":
            continue
        errs = [r for r in rows if r.get("error")]
        if not rows:
            out.append((key, "redo_oos", "фаза done, но результатов OOS нет"))
            continue
        if len(errs) == len(rows):
            out.append((key, "redo_oos",
                        f"все {len(rows)} прогонов OOS с ошибкой: "
                        f"{str(errs[0].get('error'))[:60]}"))
            continue
        champ = ((st.get("is_top") or [{}])[0]).get("run_id")
        ok_ids = {r["run_id"] for r in rows if not r.get("error")}
        if champ and champ not in ok_ids:
            out.append((key, "redo_oos",
                        "чемпион (is_top[0]) без валидного OOS - фолд не "
                        "деплой-честен"))
        elif errs:
            out.append((key, "partial",
                        f"{len(errs)} из {len(rows)} прогонов с ошибкой "
                        f"(чемпион цел)"))
    return out


def _fold_order(key: str) -> tuple:
    digits = "".join(c for c in key if c.isdigit())
    return (int(digits) if digits else 0, key)


def repair(state: dict, verdicts: list, include_partial: bool = False) -> int:
    """Demote damaged folds to the phase the driver knows how to redo.

    'oos' keeps the finished IS campaign and its champion list - only the
    OOS legs (minutes each) are recomputed. The campaign itself, hours of
    compute, is never thrown away.
    """
    n = 0
    for key, verdict, _reason in verdicts:
        if verdict == "partial" and not include_partial:
            continue
        st = state["folds"][key]
        st["phase"] = "oos"
        st.pop("oos_rows", None)
        st.pop("oos_incomplete", None)
        st["repaired"] = (st.get("repaired") or 0) + 1
        n += 1
    return n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out_dir", help="walk-forward run dir (holds wf_state.json)")
    ap.add_argument("--apply", action="store_true",
                    help="write the repaired state (default: dry run)")
    ap.add_argument("--partial", action="store_true",
                    help="also redo folds where only NON-champion legs "
                         "failed (default: leave - the champion is what "
                         "deploy-honest aggregates use)")
    ap.add_argument("--wait", action="store_true",
                    help="block until the owning driver exits instead of "
                         "refusing (poll every 60 s)")
    ap.add_argument("--relaunch", default=None, metavar="CMD",
                    help="after a successful repair, run this command "
                         "detached (the driver's own launch line)")
    a = ap.parse_args()

    state_path = os.path.join(a.out_dir, "wf_state.json")
    if not os.path.exists(state_path):
        print(f"нет файла состояния: {state_path}")
        return 2
    wf = _load_wf_module()
    state = wf._load_state(state_path)

    verdicts = classify(state)
    if not verdicts:
        print("повреждённых фолдов нет - ремонтировать нечего")
        return 0
    print(f"повреждённые фолды в {a.out_dir}:")
    for key, verdict, reason in verdicts:
        mark = "ПЕРЕСЧЁТ OOS" if verdict == "redo_oos" else "частично (пропуск)"
        print(f"  {key}: {mark} - {reason}")

    if not a.apply:
        print("\nэто была примерка; добавь --apply, чтобы записать "
              "(и --wait, если драйвер ещё жив)")
        return 0

    pids = owner_pids(a.out_dir)
    while pids:
        if pids == [-1]:
            print("не удалось опросить процессы (нет psutil) - отказ: "
                  "правка состояния под живым драйвером теряется молча")
            return 3
        if not a.wait:
            print(f"драйвер ещё жив (PID {', '.join(map(str, pids))}) - отказ. "
                  f"Состояние в памяти драйвера перезапишет любую правку. "
                  f"Запусти с --wait, чтобы дождаться его выхода.")
            return 3
        print(f"жду выхода драйвера (PID {', '.join(map(str, pids))})...",
              flush=True)
        time.sleep(60)
        pids = owner_pids(a.out_dir)

    n = repair(state, verdicts, include_partial=a.partial)
    wf._save_state(state_path, state)
    print(f"\nотремонтировано фолдов: {n} (фаза -> oos, кампания IS цела)")
    print("теперь перезапусти драйвер той же командой - он подхватит "
          "именно эти фолды")
    if a.relaunch:
        import subprocess
        flags = 0
        if os.name == "nt":
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | \
                getattr(subprocess, "DETACHED_PROCESS", 0)
            # Windows: without DETACHED_PROCESS the child dies with this shell
        subprocess.Popen(a.relaunch, shell=True, cwd=ROOT, creationflags=flags)
        print(f"драйвер перезапущен: {a.relaunch}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
