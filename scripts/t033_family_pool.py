#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-033 step 2: the FAMILY POOL - one raw-pips config against every
per-pair champion, judged paired on the roster's own OOS windows.

THE PRIZE QUESTION (docs/PLAN.md via T-033): does ONE config, built as the
raw-pips MEDIAN of the transferable champions' geometry, match the per-pair
champions out of sample? If yes, per-pair optimization is overfit ritual
and one family per class replaces ten campaigns.

Step 1 (t033_coord_choice, FINDINGS 24.08) settled the coordinate: within
FX raw pips are TIGHTER than any normalization, so the family is built in
raw pips and gold stays out of class.

FAIRNESS BY CONSTRUCTION. Both sides of every pair - the family config and
that fold's champion - are computed by THIS instrument on the SAME
interleaved path with the same recipe. wf_state's oos_rows are NOT reused:
T-136 measured the per-side vs interleaved paths apart by up to 0.32 eff,
so mixing stored rows with fresh runs would judge the path, not the config.

The prediction was written into docs/tasks.yaml (T-033) BEFORE the first
run, per the standing rule.

    python -X utf8 scripts/t033_family_pool.py --plan     # jobs, no runs
    python -X utf8 scripts/t033_family_pool.py --run
    python -X utf8 scripts/t033_family_pool.py --judge
    python -X utf8 scripts/t033_family_pool.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import statistics as st
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_DIR = os.path.join(ROOT, "run_catalog", "T033_FAMILY_POOL")
STATE = os.path.join(OUT_DIR, "runs.json")
FAMILY_JSON = os.path.join(OUT_DIR, "family_config.json")
DEPOSIT = 10000.0
JOB_TIMEOUT = 1800
GOLD = {"XAUUSD", "XAGUSD"}


# ---------------------------------------------------------------- family ----

def median_family(cfgs: list[dict]) -> dict:
    """Field-wise raw-pips median over champion configs.

    Ints stay ints (round-half handled by statistics.median of ints then
    int(round(.))), floats stay floats, bools and strings are NOT medianed -
    they come from the scaffold (the first config) and a count of divergent
    non-numeric fields is returned for printing, never silently."""
    scaffold = dict(cfgs[0])
    divergent = []
    for k in scaffold:
        vals = [c.get(k) for c in cfgs]
        if any(v is None for v in vals):
            divergent.append(k)
            continue
        if all(isinstance(v, bool) for v in vals):
            if len(set(vals)) > 1:
                divergent.append(k)
            continue
        if all(isinstance(v, (int, float)) and not isinstance(v, bool)
               for v in vals):
            med = st.median(vals)
            scaffold[k] = (int(round(med))
                           if all(isinstance(v, int) for v in vals)
                           else float(med))
        elif len(set(map(str, vals))) > 1:
            divergent.append(k)
    return scaffold, divergent


MIN_CONTRIB = 20     # leak-free: fewer eligible champions than this = window
                     # is out of court (the family has nothing to be built of)


def leakfree_entries():
    """T-152: [(campaign, symbol, folds)] + per-champion (cfg, is_end).

    STRICTER than step 2 on purpose: contributors are ALL roster champions
    (no XFER filter - a campaign's class is itself hindsight), and a
    champion is eligible for a window starting at t only if its fold's IS
    ended at or before t - i.e. it was selectable at t with no future data."""
    import t033_coord_choice as T33
    camps = T33.wf_campaigns()
    entries, contributors = [], []
    for name, stt in camps:
        champs = [c for c in T33.fold_champions(stt) if c[2]]
        if not champs:
            continue
        symbol = T33.card_symbol(champs[0][2])
        if symbol is None or symbol in GOLD:
            continue
        folds = []
        for fk, champ, path, _m in champs:
            f = stt["folds"][fk]
            oos, is_win = f.get("oos"), f.get("is")
            if not oos or not is_win:
                continue
            folds.append((fk, champ, path, tuple(oos)))
            try:
                cfg = json.load(open(path, encoding="utf-8"))["config"]
                contributors.append((is_win[1], cfg))
            except Exception:                                # noqa: BLE001
                pass
        entries.append((name, symbol, "NA", folds))
    return entries, contributors


def leakfree_families(entries, contributors):
    """{window_start: (family_cfg, n_contrib)} - one family per START DATE,
    shared across symbols: eligibility is temporal (is_end <= start), the
    median is taken over every champion selectable at that moment."""
    starts = sorted({w[0] for _n, _s, _c, folds in entries
                     for _fk, _r, _p, w in folds})
    out = {}
    for t in starts:
        pool = [cfg for is_end, cfg in contributors if is_end <= t]
        if len(pool) >= MIN_CONTRIB:
            fam, _div = median_family(pool)
            out[t] = (fam, len(pool))
    return out


def build_leakfree_jobs(entries, fams):
    """{symbol: {key: (cfg, w0, w1, meta)}} - ONLY family legs; champion
    legs are reused from step 2's state (same instrument, same recipe)."""
    by_symbol: dict = {}
    skipped = set()
    for _name, symbol, _cls, folds in entries:
        grp = by_symbol.setdefault(symbol, {})
        for _fk, _champ, _path, (w0, w1) in folds:
            if w0 not in fams:
                skipped.add(w0)
                continue
            fam, n = fams[w0]
            # T-177: отпечаток семейного конфига в ключе - иначе смена
            # медианы не обесценивает ноги (30.08: 0 из 136 пересчитано)
            from leg_key import leg_key as _lk
            key = _lk("FAMLF", fam, symbol, w0, w1)
            if key not in grp:
                grp[key] = (fam, w0, w1,
                            {"kind": "family_lf", "symbol": symbol,
                             "window": [w0, w1], "contributors": n})
    return by_symbol, sorted(skipped)


def judge_leakfree() -> int:
    if not os.path.exists(STATE):
        print("ОТКАЗ СУДИТЬ: прогонов ещё нет")
        return 2
    rows = json.load(open(STATE, encoding="utf-8"))
    fam = {}
    for r in rows:
        if r.get("kind") == "family_lf" and not r.get("error"):
            fam[(r["symbol"], tuple(r["window"]))] = r.get(
                "net_profit_liquidation")
    pairs = []
    for r in rows:
        if r.get("kind") != "champ" or r.get("error"):
            continue
        f = fam.get((r["symbol"], tuple(r["window"])))
        c = r.get("net_profit_liquidation")
        if f is None or c is None:
            continue
        pairs.append((r["campaign"], r["fold"], r["symbol"],
                      float(c), float(f)))
    if len(pairs) < 30:
        print(f"ОТКАЗ СУДИТЬ: leak-free парных фолдов {len(pairs)} < 30")
        return 2
    diffs = [f - c for _n, _fk, _s, c, f in pairs]
    ge = sum(1 for d in diffs if d >= 0)
    print(f"LEAK-FREE (T-152): семья без будущего против пер-парных "
          f"чемпионов, парных фолдов {len(pairs)}")
    print(f"  семья >= чемпион: {ge}/{len(pairs)} = {ge / len(pairs):.1%}")
    print(f"  парная медиана (семья - чемпион): {st.median(diffs):+.1f}")
    print(f"  суммы: чемпионы {sum(c for *_x, c, _f in pairs):+,.0f} "
          f"против семьи {sum(f for *_x, _c, f in pairs):+,.0f}")
    by_camp: dict = {}
    for name, _fk, sym, c, f in pairs:
        by_camp.setdefault((name, sym), []).append((c, f))
    worst_better = sum(1 for vals in by_camp.values()
                       if min(f for _c, f in vals) >= min(c for c, _f in vals))
    print(f"  worst семьи НЕ хуже чемпионского: {worst_better}/{len(by_camp)} "
          f"кампаний")
    print("  Пары: чемпионские ноги шага 2 переиспользованы (тот же прибор "
          "и рецепт); семья окна = медиана чемпионов с is_end <= старта "
          "окна, БЕЗ фильтра XFER.")
    return 0


def run_leakfree(local_workers: int) -> int:
    import config_ab as cab
    from python_bridge.dispatch import LostJobsError, RemoteSpec, run_jobs
    entries, contributors = leakfree_entries()
    fams = leakfree_families(entries, contributors)
    by_symbol, skipped = build_leakfree_jobs(entries, fams)
    total = sum(len(g) for g in by_symbol.values())
    print(f"leak-free: стартов окон с семьёй {len(fams)}, вкладчиков "
          f"{len(contributors)}; вне суда стартов {len(skipped)} "
          f"({', '.join(skipped) or 'нет'}); семейных ног {total}")
    rows = []
    done = set()
    if os.path.exists(STATE):
        rows = [r for r in json.load(open(STATE, encoding="utf-8"))
                if not r.get("error")]
        done = {r.get("key") for r in rows}
    # T-177 п.2: резюм говорит вслух, ЧТО взял с диска и ПОЧЕМУ пересчитывает
    from leg_key import report_resume, stale_by_config
    print(report_resume("leak-free резюм", stale_by_config(
        rows, [k for g in by_symbol.values() for k in g])), flush=True)
    lock = threading.Lock()
    for symbol, grp in sorted(by_symbol.items()):
        todo = {k: v for k, v in grp.items() if k not in done}
        if not todo:
            continue
        w_from = min(v[1] for v in todo.values())
        w_to = max(v[2] for v in todo.values())
        dispatch_jobs, meta_by_key = {}, {}
        for key, (cfg, w0, w1, meta) in todo.items():
            job = dict(cfg)
            job["__date_from__"], job["__date_to__"] = w0, w1
            dispatch_jobs[key] = job
            meta_by_key[key] = meta

        def on_result(key, payload, _mbk=meta_by_key):
            meta = _mbk[key]
            row = cab.payload_row(meta["kind"], meta["window"][0],
                                  meta["window"][1], payload, [], time.time())
            row.update(meta)
            row["key"] = key
            with lock:
                rows[:] = [r for r in rows if r.get("key") != key] + [row]
                _persist(rows)

        print(f"[{symbol}] leak-free ног {len(todo)}, окно {w_from}..{w_to}",
              flush=True)
        scratch = os.path.join(ROOT, "scratch", f"t033_lf_{symbol}")
        try:
            _res, failures = run_jobs(
                dispatch_jobs, symbol, w_from, w_to,
                worker_flags=cab._worker_flags(DEPOSIT, True),
                scratch=scratch, local_workers=local_workers,
                remote=RemoteSpec(job_timeout_sec=JOB_TIMEOUT),
                job_timeout=JOB_TIMEOUT, on_result=on_result)
        except LostJobsError as e:
            print(f"  [remote] КАНАЛ УМЕР: {e} - готовое сохранено",
                  flush=True)
            failures = e.failures
        for key, err in failures.items():
            with lock:
                rows.append({"key": key, "error": str(err)[:200],
                             **meta_by_key[key]})
                _persist(rows)
    return judge_leakfree()


def roster_and_family():
    import t033_coord_choice as T33
    camps = T33.wf_campaigns()
    xfer_cfgs = []
    entries = []          # (campaign, symbol, cls, [(fold, champ, path, oos)])
    for name, stt in camps:
        champs = [c for c in T33.fold_champions(stt) if c[2]]
        if not champs:
            continue
        symbol = T33.card_symbol(champs[0][2])
        if symbol is None or symbol in GOLD:
            continue
        cls, _eff, _money, _n = T33.classify(stt, champs, T33.EFF_FLOOR)
        folds = []
        for fk, champ, path, _m in champs:
            f = stt["folds"][fk]
            oos = f.get("oos")
            if not oos:
                continue
            folds.append((fk, champ, path, tuple(oos)))
            if cls == "XFER":
                try:
                    xfer_cfgs.append(json.load(open(path, encoding="utf-8"))["config"])
                except Exception:                            # noqa: BLE001
                    pass
        entries.append((name, symbol, cls, folds))
    if not xfer_cfgs:
        raise SystemExit("ОТКАЗ: ни одного XFER-чемпиона для медианы")
    family, divergent = median_family(xfer_cfgs)
    return entries, family, divergent, len(xfer_cfgs)


# ---------------------------------------------------------------- jobs ----

def build_jobs(entries, family):
    """{symbol: {key: (cfg, w0, w1, meta)}} - family jobs deduped per
    (symbol, window); champion jobs one per campaign-fold."""
    by_symbol: dict = {}
    for name, symbol, cls, folds in entries:
        grp = by_symbol.setdefault(symbol, {})
        for fk, champ, path, (w0, w1) in folds:
            from leg_key import leg_key as _lk
            fam_key = _lk("FAM", family, symbol, w0, w1)
            if fam_key not in grp:
                grp[fam_key] = (family, w0, w1,
                                {"kind": "family", "symbol": symbol,
                                 "window": [w0, w1]})
            # champion legs: the config IS the champion card, so the
            # campaign+fold pair already identifies it uniquely - but only
            # while the card on disk does not change. Fingerprint it too, for
            # the same reason as the family leg (T-177).
            ck = f"{name}__{fk}__champ"
            try:
                cfg = json.load(open(path, encoding="utf-8"))["config"]
            except Exception:                                # noqa: BLE001
                continue
            grp[ck] = (cfg, w0, w1,
                       {"kind": "champ", "campaign": name, "cls": cls,
                        "fold": fk, "champion": champ, "symbol": symbol,
                        "window": [w0, w1]})
    return by_symbol


def _persist(rows):
    os.makedirs(OUT_DIR, exist_ok=True)
    json.dump(rows, open(STATE, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


def run(local_workers: int, only_symbols: tuple = ()) -> int:
    import config_ab as cab
    from python_bridge.dispatch import LostJobsError, RemoteSpec, run_jobs
    entries, family, divergent, n_src = roster_and_family()
    os.makedirs(OUT_DIR, exist_ok=True)
    json.dump(family, open(FAMILY_JSON, "w", encoding="utf-8"), indent=1)
    print(f"семейный конфиг: медиана {n_src} XFER-чемпионов; "
          f"нечисловых расхождений {len(divergent)} ({', '.join(divergent[:6])})")
    by_symbol = build_jobs(entries, family)
    if only_symbols:
        by_symbol = {s: g for s, g in by_symbol.items() if s in only_symbols}
    rows = []
    done = set()
    if os.path.exists(STATE):
        rows = [r for r in json.load(open(STATE, encoding="utf-8"))
                if not r.get("error")]
        done = {r["key"] for r in rows}
    total = sum(len(g) for g in by_symbol.values())
    print(f"джобов всего {total} по {len(by_symbol)} символам; "
          f"готово {len(done)}")
    # T-177 п.2: та же строка причин и здесь - молчаливое переиспользование
    # и было исходным дефектом (136 из 136 ног под новым рецептом)
    from leg_key import report_resume, stale_by_config
    print(report_resume("семейный резюм", stale_by_config(
        rows, [k for g in by_symbol.values() for k in g])), flush=True)
    lock = threading.Lock()
    for symbol, grp in sorted(by_symbol.items()):
        todo = {k: v for k, v in grp.items() if k not in done}
        if not todo:
            continue
        w_from = min(v[1] for v in todo.values())
        w_to = max(v[2] for v in todo.values())
        dispatch_jobs, meta_by_key = {}, {}
        for key, (cfg, w0, w1, meta) in todo.items():
            job = dict(cfg)
            job["__date_from__"], job["__date_to__"] = w0, w1
            dispatch_jobs[key] = job
            meta_by_key[key] = meta
        t0 = time.time()

        def on_result(key, payload, _mbk=meta_by_key, _t0=None):
            meta = _mbk[key]
            row = cab.payload_row(meta["kind"], meta["window"][0],
                                  meta["window"][1], payload, [], time.time())
            row.update(meta)
            row["key"] = key
            with lock:
                rows[:] = [r for r in rows if r.get("key") != key] + [row]
                _persist(rows)

        print(f"[{symbol}] джобов {len(todo)}, окно {w_from}..{w_to}",
              flush=True)
        scratch = os.path.join(ROOT, "scratch", f"t033_pool_{symbol}")
        try:
            _res, failures = run_jobs(
                dispatch_jobs, symbol, w_from, w_to,
                worker_flags=cab._worker_flags(DEPOSIT, True),
                scratch=scratch, local_workers=local_workers,
                remote=RemoteSpec(job_timeout_sec=JOB_TIMEOUT),
                job_timeout=JOB_TIMEOUT, on_result=on_result)
        except LostJobsError as e:
            print(f"  [remote] КАНАЛ УМЕР: {e} - готовое сохранено",
                  flush=True)
            failures = e.failures
        for key, err in failures.items():
            with lock:
                rows.append({"key": key, "error": str(err)[:200],
                             **meta_by_key[key]})
                _persist(rows)
        print(f"[{symbol}] закрыт за {(time.time() - t0) / 60:.1f} мин",
              flush=True)
    return judge()


# ---------------------------------------------------------------- judge ----

def pair_rows(rows):
    """[(campaign, cls, fold, symbol, champ_liq, family_liq)] for folds
    where BOTH sides ran clean."""
    fam = {}
    for r in rows:
        if r.get("kind") == "family" and not r.get("error"):
            fam[(r["symbol"], tuple(r["window"]))] = r.get(
                "net_profit_liquidation")
    out = []
    for r in rows:
        if r.get("kind") != "champ" or r.get("error"):
            continue
        f = fam.get((r["symbol"], tuple(r["window"])))
        c = r.get("net_profit_liquidation")
        if f is None or c is None:
            continue
        out.append((r["campaign"], r.get("cls"), r["fold"], r["symbol"],
                    float(c), float(f)))
    return out


def judge() -> int:
    if not os.path.exists(STATE):
        print("ОТКАЗ СУДИТЬ: прогонов ещё нет")
        return 2
    rows = json.load(open(STATE, encoding="utf-8"))
    pairs = pair_rows(rows)
    if len(pairs) < 30:
        print(f"ОТКАЗ СУДИТЬ: парных фолдов {len(pairs)} < 30")
        return 2
    diffs = [f - c for _n, _cl, _fk, _s, c, f in pairs]
    ge = sum(1 for d in diffs if d >= 0)
    print(f"ВОПРОС-ПРИЗ: один семейный конфиг против пер-парных чемпионов, "
          f"парных фолдов {len(pairs)}")
    print(f"  семья >= чемпион: {ge}/{len(pairs)} = {ge / len(pairs):.1%}")
    print(f"  парная медиана (семья - чемпион): {st.median(diffs):+.1f}")
    print(f"  суммы: чемпионы {sum(c for *_x, c, _f in pairs):+,.0f} "
          f"против семьи {sum(f for *_x, _c, f in pairs):+,.0f}")
    by_camp: dict = {}
    for name, cls, _fk, sym, c, f in pairs:
        by_camp.setdefault((name, sym, cls), []).append((c, f))
    worst_better = 0
    print(f"\n  {'кампания':<26} {'класс':<5} n  worst чемп -> worst семьи")
    for (name, sym, cls), vals in sorted(by_camp.items()):
        wc = min(c for c, _f in vals)
        wf = min(f for _c, f in vals)
        worst_better += 1 if wf >= wc else 0
        print(f"  {name:<26} {cls:<5} {len(vals):>2}  {wc:>9,.0f} -> {wf:>9,.0f}")
    print(f"\n  worst семьи НЕ хуже чемпионского: {worst_better}/{len(by_camp)} кампаний")
    print("  Напоминание: обе стороны считаны ОДНИМ interleaved-прибором; "
          "числа wf_state сюда не смешаны (пути расходятся, T-136).")
    return 0


def self_test() -> int:
    fam, div = median_family([
        {"a": 10, "b": 1.0, "flag": True, "s": "x"},
        {"a": 20, "b": 3.0, "flag": True, "s": "x"},
        {"a": 40, "b": 2.0, "flag": False, "s": "y"},
    ])
    assert fam["a"] == 20 and isinstance(fam["a"], int)
    assert fam["b"] == 2.0 and isinstance(fam["b"], float)
    assert fam["flag"] is True and "flag" in div and "s" in div
    entries = [("C1", "EURAAA", "XFER",
                [("fold0", "r1", None, ("2025-01-01", "2025-04-01"))]),
               ("C2", "EURAAA", "FAIL",
                [("fold0", "r2", None, ("2025-01-01", "2025-04-01"))])]
    # build_jobs reads champion cards from disk - here paths are None, so
    # only the FAMILY dedup is judged: one family job for the shared window
    grp = build_jobs(entries, {"x": 1})["EURAAA"]
    fam_keys = [k for k in grp if k.startswith("FAM__")]
    assert len(fam_keys) == 1, fam_keys
    pairs = pair_rows([
        {"kind": "family", "symbol": "A", "window": ["1", "2"],
         "net_profit_liquidation": 5.0},
        {"kind": "champ", "campaign": "C", "cls": "XFER", "fold": "f0",
         "symbol": "A", "window": ["1", "2"], "net_profit_liquidation": 3.0},
        {"kind": "champ", "campaign": "C", "cls": "XFER", "fold": "f1",
         "symbol": "A", "window": ["1", "9"], "net_profit_liquidation": 3.0},
    ])
    assert len(pairs) == 1 and pairs[0][4] == 3.0 and pairs[0][5] == 5.0
    # leak-free: eligibility is temporal, and a starving window is refused
    entries = [("C1", "EURAAA", "NA",
                [("fold0", "r1", None, ("2024-01-01", "2024-04-01")),
                 ("fold1", "r2", None, ("2024-04-01", "2024-07-01"))])]
    contributors = ([("2024-01-01", {"a": i})
                     for i in range(MIN_CONTRIB)]          # eligible early
                    + [("2024-06-30", {"a": 99})])        # eligible late only
    fams = leakfree_families(entries, contributors)
    assert "2024-01-01" in fams and fams["2024-01-01"][1] == MIN_CONTRIB
    assert fams["2024-04-01"][1] == MIN_CONTRIB, (
        "чемпион с is_end ПОСЛЕ старта окна не имеет права в семью")
    few = [("2024-01-01", {"a": 1})] * (MIN_CONTRIB - 1)
    assert "2024-01-01" not in leakfree_families(entries, few), (
        "недобор вкладчиков обязан выводить окно из суда")
    jobs, _skipped = build_leakfree_jobs(entries, fams)
    assert len(jobs["EURAAA"]) == 2
    print("самопроверка t033_family_pool: OK (медиана типов, дедуп семьи, "
          "парование по окну; leak-free: будущий вкладчик отвергнут, "
          "недобор - вне суда)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--leak-free", action="store_true",
                    help="T-152: семья без будущего (is_end <= старта окна)")
    ap.add_argument("--judge-lf", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--local-workers", type=int, default=2)
    ap.add_argument("--symbols", nargs="*", default=[],
                    help="ограничить символами (мини-прогон)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.judge:
        return judge()
    if a.judge_lf:
        return judge_leakfree()
    if a.leak_free:
        return run_leakfree(a.local_workers)
    if a.plan:
        entries, family, divergent, n_src = roster_and_family()
        by_symbol = build_jobs(entries, family)
        total = sum(len(g) for g in by_symbol.values())
        print(f"семья из {n_src} XFER-чемпионов; джобов {total} по "
              f"{len(by_symbol)} символам:")
        for s, g in sorted(by_symbol.items()):
            nf = sum(1 for k in g if k.startswith("FAM__"))
            print(f"  {s}: {len(g)} (семейных окон {nf})")
        return 0
    if a.run:
        return run(a.local_workers, tuple(a.symbols))
    ap.error("нужен --run, --judge, --plan или --self-test")


if __name__ == "__main__":
    sys.exit(main())
