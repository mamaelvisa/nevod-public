# -*- coding: utf-8 -*-
"""One command from ticker to verdict: the leg pipeline.

User directive 2026-08-10 ("Делай оркестратор"): the lab's per-leg flow
had five battle-tested stages living as five separate scripts, and the
only manual part left was running them in order - exactly the "manual
work becomes code" clause. This wires them, adds the safety interlocks
each stage learned the hard way, and refuses to skip any of them.

STAGES (each refusable, none skippable without --force):
  screen  - trendiness gate (T41): median one-way quarterly run vs the
            basket-legs baseline. Gold failed here BEFORE burning a day
            of farm time; the gate exists so that never repeats.
  verify  - data-trust gate (T34/T45): a covering cached tick window must
            exist AND pass assert_data_verified. The detector class that
            hid six two-month holes means "looks fine" is not a verdict -
            only the gate is.
  launch  - walk_forward per symbol, the T36 protocol (10 folds, IS 18m /
            OOS 3m, top-3, 35 trials), detached with logs, staggered so
            simultaneous sidecar builds don't saturate farm I/O (the
            known start-of-wave burst). Refuses while another heavy run
            (e.g. T42 gold) holds the queue, unless --force.
  verdict - after completion: acceptance gate (T43 - median + tail, never
            the sum) plus completeness accounting; joint-tail judgment vs
            the basket stays with joint_drawdown/excursion_census (needs
            OOS curves of ALL parties, so it is reported as a next step,
            not silently half-done here).

    python -X utf8 scripts/leg_pipeline.py EURGBP EURCHF GBPCAD NZDCAD
    python -X utf8 scripts/leg_pipeline.py EURGBP --stage screen,verify
    python -X utf8 scripts/leg_pipeline.py EURGBP EURCHF --launch
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

PY = sys.executable
BASELINE_RUN = 5.10        # медиана хода ног корзины, скрининг 08.08.2026
TREND_CEILING = 1.3        # "наравне" допускается до baseline * 1.3
DATE_FROM = "2022-06-01"
DATE_TO = "2026-07-15"
STAGGER_SEC = 90           # разнос стартов: одновременная сборка сайдкаров
                           # уже дважды давала ферме всплеск ввода-вывода


def _sw():
    import importlib.util
    sp = importlib.util.spec_from_file_location(
        "sw", os.path.join(ROOT, "scripts", "stress_windows.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def stage_screen(symbols: list[str]) -> dict:
    """Trendiness gate. A grid dies of sustained one-way runs, and this
    number predicted gold's failure from prices alone."""
    import statistics
    sw = _sw()
    out = {}
    for s in symbols:
        df = sw._load_h1(s)
        if df is None:
            out[s] = {"ok": False, "why": "нет H1 - дозакачать load_or_fetch_rates"}
            continue
        runs = [m["run"] for a, b in sw.rolling_windows(df, anchor="2023-12-01")
                if (m := sw.measure(df, a, b))]
        if len(runs) < 8:
            out[s] = {"ok": False, "why": f"мало кварталов ({len(runs)})"}
            continue
        med = statistics.median(runs)
        ok = med < BASELINE_RUN * TREND_CEILING
        out[s] = {"ok": ok, "median_run": round(med, 2),
                  "worst_run": round(max(runs), 2),
                  "why": None if ok else f"трендовее потолка ({med:.2f} >= "
                                         f"{BASELINE_RUN * TREND_CEILING:.2f})"}
    _persist_verdicts(out)
    return out


def _persist_verdicts(verdicts: dict) -> None:
    """Записать вердикты в общий магазин ворот Т41.

    До 2026-08-11 этот этап печатал результат и забывал его, поэтому
    ворота приёмки тикета не могли узнать, что символ ВООБЩЕ скринили -
    оркестратор проверял, а любой другой путь запуска проходил мимо. Сбой
    записи не должен ронять конвейер: скрининг уже посчитан, а вердикт
    можно пересчитать за секунды.

    ПОРОГ ПИШЕТСЯ В ЗАПИСЬ (T-027, 2026-08-15). Первая версия сохраняла
    только median_run, и отказ ворот печатался как «медианный ход 12.75
    >= порога None (BASELINE_RUN None x None)» - число, с которым
    сравнивали, терялось ровно там, где его надо предъявить. Вердикт без
    своего порога теперь считается несвежим (scripts/launch_guard.py) и
    пересчитывается.
    """
    try:
        import time as _t

        from python_bridge.manager.launch_gates import save_verdict
        for sym, v in verdicts.items():
            save_verdict({"symbol": sym, "ts": _t.time(),
                          "ok": bool(v.get("ok")),
                          "median_run": v.get("median_run"),
                          "worst_run": v.get("worst_run"),
                          "threshold": round(BASELINE_RUN * TREND_CEILING, 2),
                          "baseline": BASELINE_RUN, "ceiling": TREND_CEILING,
                          "why": v.get("why"), "source": "leg_pipeline"})
    except Exception as e:                              # noqa: BLE001
        print(f"[screen] ВНИМАНИЕ: вердикты не сохранены "
              f"({type(e).__name__}: {str(e)[:80]})", flush=True)


def stage_verify(symbols: list[str]) -> dict:
    """Data-trust gate: covering window exists and passes the verifier."""
    from python_bridge import tick_cache as tc
    out = {}
    d_from = datetime.fromisoformat(DATE_FROM)
    d_to = datetime.fromisoformat(DATE_TO)
    for s in symbols:
        files = [f for f in glob.glob(os.path.join(ROOT, "tick_cache", f"{s}_*.parquet"))
                 if "_H1_" not in f and "_rates" not in f]
        cover = None
        for p in files:
            m = re.match(rf"^{s}_(\d{{4}}-\d{{2}}-\d{{2}})_(\d{{4}}-\d{{2}}-\d{{2}})_",
                         os.path.basename(p))
            if m and m.group(1) <= DATE_FROM and m.group(2) >= DATE_TO:
                cover = p
                break
        if not cover:
            spans = sorted(os.path.basename(p)[:32] for p in files)
            out[s] = {"ok": False, "why": f"нет покрывающего окна {DATE_FROM}..{DATE_TO}; "
                                          f"есть: {spans[:3]}"}
            continue
        try:
            tc.assert_data_verified(s, d_from, d_to)
            out[s] = {"ok": True, "window": os.path.basename(cover)[:40]}
        except Exception as e:                               # noqa: BLE001
            out[s] = {"ok": False, "why": f"гейт: {str(e)[:140]}"}
    return out


def _queue_busy() -> str | None:
    """A heavy run holding the queue means the wave must wait its turn."""
    try:
        from python_bridge.manager.queue_store import QueueStore, DEFAULT_QUEUE_DIR
        for t in QueueStore(DEFAULT_QUEUE_DIR).list(states=("queued", "running")):
            a = t.args if isinstance(t.args, dict) else {}
            return f"{t.id} ({a.get('symbol')})"
    except Exception:                                        # noqa: BLE001
        return None
    return None


def stage_launch(symbols: list[str], deposit: float, apply: bool,
                 force: bool = False, skip_screen: str | None = None) -> dict:
    """Launch the per-symbol drivers.

    ВОРОТА ЗДЕСЬ ТОЖЕ (T-027, 2026-08-15), хотя этап screen стоит выше:
    `--stage launch` запускается и в одиночку, и тогда конвейер обещал
    ворота, которых на этом пути не было. Проверка идёт ДО показа
    would_run - сухой прогон, который «запустил бы» непригодный символ,
    вводит в заблуждение ровно так же, как настоящий запуск.
    """
    from scripts.launch_guard import LaunchRefused, guard
    out = {}
    for s in list(symbols):
        try:
            guard(s, skip_screen=skip_screen, context="leg_pipeline stage_launch")
        except LaunchRefused as e:
            out[s] = {"ok": False, "why": e.lines[-1]}
            symbols = [x for x in symbols if x != s]
    busy = _queue_busy()
    if busy and apply:
        if not force:
            out["__blocked__"] = (f"очередь занята: {busy} - волна ждёт; "
                                  f"--force чтобы запустить поверх")
            return out
        # forced parallel launch is an INFORMED decision (2026-08-10: the
        # user judged the farm near-idle under gold's slow fold and asked
        # for the wave alongside) - say what we are doing, then do it
        out["__note__"] = f"очередь занята ({busy}) - запускаю ПОВЕРХ по --force"
    for i, s in enumerate(symbols):
        out_dir = f"run_catalog/T58_{s}"
        log = os.path.join(ROOT, "logs", f"t58_{s.lower()}.log")
        argv = [PY, "-X", "utf8", "-u", os.path.join(ROOT, "scripts", "walk_forward.py"),
                s, DATE_FROM, DATE_TO, "--out-dir", out_dir,
                "--is-months", "18", "--oos-months", "3",
                "--top", "3", "--n-trials", "35", "--deposit", str(deposit)]
        if skip_screen:
            # причина едет ДАЛЬШЕ: драйвер стоит на тех же воротах, и без
            # неё он откажется сам, уже в отцепленном процессе, где отказ
            # увидит только лог-файл
            argv += ["--skip-screen", skip_screen]
        if not apply:
            out[s] = {"ok": True, "would_run": " ".join(argv[3:])}
            continue
        if i:
            time.sleep(STAGGER_SEC)
        # DETACHED_PROCESS: the driver must outlive this orchestrator (the
        # Start-Process pattern the T36/T42 launches already proved out)
        flags = 0x00000008 | 0x08000000        # DETACHED | CREATE_NO_WINDOW
        with open(log, "ab") as lf:
            p = subprocess.Popen(argv, cwd=ROOT, stdout=lf, stderr=lf,
                                 creationflags=flags)
        out[s] = {"ok": True, "pid": p.pid, "log": log, "out_dir": out_dir}
    return out


def _crash_mod():
    import importlib.util
    sp = importlib.util.spec_from_file_location(
        "t154_crash_catalog",
        os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "t154_crash_catalog.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def _crash_gate(wf_state: dict, symbol: str, deposit: float) -> tuple:
    """T-154 half 2: the freshest fold's champion must survive the symbol's
    OWN historical crash windows. (ok, text); no data = refusal - the leg is
    OBLIGED to pass, --force stays the operator's valve."""
    import glob as g
    done = [(int(k[4:]), k) for k, v in wf_state["folds"].items()
            if (v.get("is_top") or []) and v.get("catalog")]
    if not done:
        return False, "нет фолдов с чемпионами"
    _n, fk = max(done)
    f = wf_state["folds"][fk]
    champ = f["is_top"][0]["run_id"]
    cat = f["catalog"].replace("\\", os.sep).replace("/", os.sep)
    if not os.path.isabs(cat):
        cat = os.path.join(ROOT, cat)
    hits = g.glob(os.path.join(cat, f"*{champ}*.json"))
    if not hits:
        return False, f"карточка чемпиона {fk} не найдена"
    m = _crash_mod()
    entry = (m.load_catalog().get("symbols") or {}).get(symbol)
    if not entry or entry.get("error") or not entry.get("crashes"):
        return False, f"крэш-каталога для {symbol} нет (t154_crash_catalog)"
    cfg = json.load(open(hits[0], encoding="utf-8"))["config"]
    jobs = [(i, cfg, symbol, ev["start"], ev["end"], "both", ev["depth_pips"])
            for i, ev in enumerate(entry["crashes"], 1)]
    rows = [m._one(j) for j in jobs]
    ok, why = m.crash_rows_verdict(rows, deposit)
    return ok, f"чемпион {fk} {champ}: {why}"


def _reach_gate_mod():
    import importlib.util
    # by this file's own location, NOT by ROOT: the gate lives beside this
    # script whatever tree the verdict is pointed at (tests point ROOT away)
    sp = importlib.util.spec_from_file_location(
        "reach_gate", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "reach_gate.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def stage_verdict(symbols: list[str], deposit: float) -> dict:
    from python_bridge import acceptance as acc
    out = {}
    for s in symbols:
        wf_dir = os.path.join(ROOT, "run_catalog", f"T58_{s}")
        p = os.path.join(wf_dir, "wf_state.json")
        if not os.path.exists(p):
            out[s] = {"ok": False, "why": "прогона ещё нет"}
            continue
        st = json.load(open(p, encoding="utf-8"))
        vals, unfinished = [], []
        for k, v in st["folds"].items():
            rows = v.get("oos_rows") or []
            if not rows or any(r.get("error") for r in rows):
                unfinished.append(k)
                continue
            top = (v.get("is_top") or [{}])[0].get("run_id")
            row = next((r for r in rows if r.get("run_id") == top), rows[0])
            if row.get("oos_net_liq") is not None:
                vals.append(row["oos_net_liq"])
        if not vals:
            out[s] = {"ok": False, "why": "нет годных фолдов"}
            continue
        j = acc.judge(vals, deposit)
        ok = j.accepted
        # T-145 (half 1 wiring): before a leg ships, its champions must pass
        # the reach gate - a champion leaning on the ladder ceiling in ANY
        # fold belongs to the measured non-transfer class (FINDINGS 24.08).
        # No data is a REFUSAL, not a pass: the gate's accept says the
        # champion is OBLIGED to pass; --force remains the operator's valve.
        try:
            rg = _reach_gate_mod()
            rc = rg.gate(wf_dir, rg.THRESHOLD)
            reach = {0: "ПРОШЁЛ", 1: "ОТКАЗ: чемпион опирается на упор",
                     2: "вне суда (нет карточек с корзинами)"}[rc]
            ok = ok and rc == 0
        except Exception as exc:                             # noqa: BLE001
            reach = f"гейт не отработал ({exc.__class__.__name__})"
            ok = False
        # T-154 (half 2): the crash gate - minutes of targeted stress on
        # the symbol's own worst tape instead of trusting the WF sample.
        try:
            c_ok, crash = _crash_gate(st, s, deposit)
            ok = ok and c_ok
        except Exception as exc:                             # noqa: BLE001
            crash = f"гейт не отработал ({exc.__class__.__name__})"
            ok = False
        out[s] = {"ok": ok, "folds": len(vals), "unfinished": unfinished,
                  "sum": round(sum(vals)), "verdict": j.line(),
                  "reach_gate": reach, "crash_gate": crash,
                  "next": "совместный хвост против корзины: scripts/joint_drawdown.py "
                          "--legs <корзина> T58_" + s}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("symbols", nargs="+")
    ap.add_argument("--stage", default="screen,verify,launch,verdict")
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--launch", action="store_true",
                    help="реально запустить драйверы (без него launch - показ)")
    ap.add_argument("--force", action="store_true",
                    help="игнорировать провал ворот/занятую очередь (не рекомендуется)")
    # --force НЕ открывает ворота Т41 (T-027): он и раньше значил «поверх
    # занятой очереди», а обход скрининга обязан нести написанную причину.
    from scripts.launch_guard import GATE_EXIT_CODE, add_gate_flags
    add_gate_flags(ap)
    a = ap.parse_args()
    stages = [s.strip() for s in a.stage.split(",")]
    symbols = [s.upper() for s in a.symbols]

    passed = list(symbols)
    gate_refusals: list[str] = []
    for st in stages:
        print(f"\n===== {st.upper()} =====")
        if st == "screen":
            r = stage_screen(passed)
        elif st == "verify":
            r = stage_verify(passed)
        elif st == "launch":
            r = stage_launch(passed, a.deposit, apply=a.launch, force=a.force,
                             skip_screen=a.skip_screen)
        elif st == "verdict":
            r = stage_verdict(passed, a.deposit)
        else:
            print(f"неизвестный этап {st}")
            return 2
        note = r.pop("__note__", None)
        if note:
            print("  " + note)
        blocked = r.pop("__blocked__", None)
        if blocked:
            print("  " + blocked)
            if not a.force:
                return 1
        for s, info in r.items():
            mark = "OK " if info.get("ok") else "ОТКАЗ"
            detail = {k: v for k, v in info.items() if k != "ok"}
            print(f"  {mark} {s}: {json.dumps(detail, ensure_ascii=False)[:200]}")
        if st in ("screen", "verify") and not a.force:
            passed = [s for s in passed if r.get(s, {}).get("ok")]
            if not passed:
                print("\nни один символ не прошёл - волна пуста")
                return 1
        if st == "launch":
            # ОТКАЗ ВОРОТ - НЕ УСПЕХ (T-027). Раньше этап launch не влиял
            # ни на состав волны, ни на код возврата, и отклонённый символ
            # всё равно попадал в итоговую строку "волна: [...]" - обёртка
            # .ps1 читала бы это как «запущено».
            refused = [s for s in passed if not r.get(s, {}).get("ok")]
            passed = [s for s in passed if s not in refused]
            if refused:
                print(f"\nворота Т41 отклонили: {', '.join(refused)} "
                      f"(обход: --skip-screen \"причина\")")
                gate_refusals.extend(refused)
    print(f"\nволна: {passed}")
    return GATE_EXIT_CODE if gate_refusals else 0


if __name__ == "__main__":
    raise SystemExit(main())
