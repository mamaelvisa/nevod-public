#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-190/T-038: stepping walk-forward - reoptimize by SIGNAL vs calendar.

THE QUESTION (operator 01.09): the basket-age signal ("a basket older
than N days = the config's geometry parted with the regime") predicts a
bad next quarter in both champion families (+20/+22 pp of loss odds).
Does REOPTIMIZING on that signal actually SAVE worst-quarter money, and
how many extra reoptimizations does it cost, against the two dumb
baselines - reoptimize every quarter (calendar) and never reoptimize?

CONSTRUCTION, and why it is cheap. Quarter grid 2023-12..2026-06 (the
same boundaries every paired verdict in this repo uses). For each fold a
campaign on the 6-month IS before it picks a champion by
consistent_income (the recipe function after T-189). The KEY economy:
a signal arm that fires at fold k adopts THE SAME champion the calendar
arm found at fold k - so no arm needs its own campaigns. Every leg any
arm can ever need lives in the upper triangle {champion_j x quarter_k,
j <= k} - 55 legs, one farm batch, and all arms replay OFFLINE from the
grid. Campaigns are sharded pairs (T-195) so the farm eats two feeders.

Deployment convention (walk_forward.py stage-1): every OOS quarter
starts FLAT; the hanging tail is priced by net_profit_liquidation. The
signal is measured INSIDE the quarter (max basket age <= 90 days by
construction) - the live bot carries baskets across boundaries, so
in-quarter age UNDERSTATES live age; thresholds are named with that.

Arms: calendar (reopt every fold), never (hold fold-0 champion),
signal(N) for N in 7/14/21/30 days (reopt at fold boundary if the arm's
OWN just-ended quarter carried a basket older than N).

Usage (phases are resumable; state in run_catalog/T190_STEP_WF/):
  --enqueue     put 10 sharded fold-campaign pairs in the queue
  --pick        champions per fold (after the queue drains)
  --legs        run the missing triangle legs (farm via dispatcher)
  --report      arms replay + paired table (trades column included)
"""
import argparse
import io
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

SYMBOL = "EURCAD"
QUARTERS = [("2023-12-01", "2024-03-01"), ("2024-03-01", "2024-06-01"),
            ("2024-06-01", "2024-09-01"), ("2024-09-01", "2024-12-01"),
            ("2024-12-01", "2025-03-01"), ("2025-03-01", "2025-06-01"),
            ("2025-06-01", "2025-09-01"), ("2025-09-01", "2025-12-01"),
            ("2025-12-01", "2026-03-01"), ("2026-03-01", "2026-06-01")]
IS_MONTHS = 6
N_TRIALS = 2500
FAMILY = "V12_%s_STEP_F%d" % (SYMBOL, 0)      # pattern; real name per fold
OUT_DIR = os.path.join(ROOT, "run_catalog", "T190_STEP_WF")
GRID = os.path.join(OUT_DIR, "grid.json")
CHAMPS = os.path.join(OUT_DIR, "fold_champions.json")
#: legs no longer valid for the current champions (T-504) - kept, not lost
GRID_SUPERSEDED = os.path.join(OUT_DIR, "grid_superseded.json")
THRESHOLDS = (7, 14, 21, 30)


def fold_family(k: int) -> str:
    return "V12_%s_STEP_F%d" % (SYMBOL, k)


def is_window(k: int) -> tuple:
    from datetime import datetime
    from dateutil.relativedelta import relativedelta
    q0 = datetime.strptime(QUARTERS[k][0], "%Y-%m-%d")
    return ((q0 - relativedelta(months=IS_MONTHS)).strftime("%Y-%m-%d"),
            QUARTERS[k][0])


def enqueue() -> int:
    import shard_campaign
    os.makedirs(OUT_DIR, exist_ok=True)
    rc = 0
    for k in range(len(QUARTERS)):
        f0, f1 = is_window(k)
        args = {"symbol": SYMBOL, "date_from": f0, "date_to": f1,
                "n_trials": N_TRIALS, "remote": True,
                "objective": "consistent_income",
                "catalog_dir": "run_catalog/" + fold_family(k),
                "max_workers": 2}
        done = all(os.path.isdir(os.path.join(
            ROOT, "run_catalog", fold_family(k) + s)) for s in ("_S1", "_S2"))
        if done:
            print("fold %d: шарды уже есть, пропуск" % k)
            continue
        rc |= shard_campaign.enqueue(shard_campaign.shard_args(args, 2))
    print("поставлено; дальше --pick после осушения очереди")
    return rc


def pick_folds() -> int:
    import t187_objective_champions as sel
    rows = []
    for k in range(len(QUARTERS)):
        dirs = [os.path.join(ROOT, "run_catalog", fold_family(k) + s)
                for s in ("_S1", "_S2")]
        dirs = [d for d in dirs if os.path.isdir(d)]
        if not dirs:
            print("fold %d: каталогов нет - кампании не досчитаны?" % k)
            return 2
        r = sel.pick(dirs, "consistent_income")
        if not r:
            print("fold %d: ПУСТО (все карточки битые?)" % k)
            return 2
        cat = r["catalog_of_best"]
        cfg = None
        rid8 = r["run_id"][:8]
        for e_path in cardfile.card_paths(cat, "*" + rid8 + "*"):
            if rid8 in os.path.basename(e_path):
                cfg = (cardfile.read_json(e_path)
                       .get("config"))
                break
        if not cfg:
            print("fold %d: карточка чемпиона %s не найдена в %s"
                  % (k, rid8, cat))
            return 2
        rows.append({"fold": k, "is": list(is_window(k)),
                     "run_id": r["run_id"], "score": r["score"],
                     "n_clean": r["n_clean"], "config": cfg})
        print("fold %d IS %s..%s чемпион %s балл %.2f (чистых %d)"
              % (k, *is_window(k), rid8, r["score"], r["n_clean"]))
    os.makedirs(OUT_DIR, exist_ok=True)
    json.dump(rows, io.open(CHAMPS, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("записано:", CHAMPS)
    return 0


def leg_fingerprint(cfg: dict, w0: str, w1: str) -> str:
    """T-504 / rv-drivers-3 H3: the grid key T190__f<j>__q<k>__<w0>__<w1> is an
    ADDRESS; re-running --pick with a new champion for fold j replayed the OLD
    champion's money under the new name. Each leg records the fingerprint of
    what it ran (config, window, worker flags, deposit) and counts only while
    it equals the current champion's."""
    from python_bridge.catalog.fingerprint import config_fingerprint
    import config_ab as cab
    from t159_v2_judge import DEPOSIT
    return config_fingerprint(dict(cfg, symbol=SYMBOL), (w0, w1),
                              worker_flags=cab._worker_flags(DEPOSIT, True),
                              deposit=DEPOSIT, ledger_sweep=True)


def _expected_fps() -> dict:
    """{grid key: fingerprint} for the champions in CHAMPS right now."""
    if not os.path.exists(CHAMPS):
        return {}
    champs = json.load(io.open(CHAMPS, encoding="utf-8"))
    out = {}
    for j, ch in enumerate(champs):
        for k in range(j, len(QUARTERS)):
            w0, w1 = QUARTERS[k]
            out["T190__f%d__q%d__%s__%s" % (j, k, w0, w1)] = \
                leg_fingerprint(ch["config"], w0, w1)
    return out


def _grid_rows() -> dict:
    """Legs of the CURRENT champions only: a row without a fingerprint
    (written before T-504) or with another one is not an answer."""
    if not os.path.exists(GRID):
        return {}
    from python_bridge.catalog.fingerprint import FP_KEY
    want = _expected_fps()
    return {r["key"]: r for r in json.load(io.open(GRID, encoding="utf-8"))
            if not r.get("error") and r.get(FP_KEY)
            and r.get(FP_KEY) == want.get(r["key"])}


def _basket_age_days(payload: dict):
    """Возраст самой старой корзины в днях, ЕСЛИ движок его записал.

    Оставлено на случай, когда нога несёт lifetime_hours_by_direction. У
    ног судьи (config_ab.payload_row, T-190 legs) его НЕТ - там сигнал
    берётся из open_baskets/hang, см. _prev_signal ниже. Возвращает None,
    когда данных нет, и тогда возрастная рука честно не срабатывает."""
    lt = payload.get("lifetime_hours_by_direction")
    if not isinstance(lt, dict):
        return None
    mx = 0.0
    for s in ("buy", "sell"):
        try:
            mx = max(mx, float((lt.get(s) or {}).get("max_hours") or 0.0))
        except (TypeError, ValueError):
            pass
    return mx / 24.0


def _had_open_basket(row: dict) -> bool:
    """Квартал закончил с НЕЗАКРЫТОЙ корзиной - ровно признак зонда T-190
    (после такого квартала следующий убыточен чаще). Поле open_baskets
    несут ноги судьи, в отличие от возраста."""
    try:
        return int(row.get("open_baskets") or 0) > 0
    except (TypeError, ValueError):
        return False


def _hang_depth(row: dict) -> float:
    """Глубина висяка на конец квартала (>= 0). 0 = ничего не висит."""
    try:
        return abs(float(row.get("hang") or 0.0))
    except (TypeError, ValueError):
        return 0.0


def run_legs(local_workers: int, use_remote: bool) -> int:
    import config_ab as cab
    from python_bridge.dispatch import LostJobsError, RemoteSpec, run_jobs
    from t159_v2_judge import DEPOSIT, JOB_TIMEOUT
    champs = json.load(io.open(CHAMPS, encoding="utf-8"))
    have = _grid_rows()
    todo = {}
    _job_cfg = {}
    for j, ch in enumerate(champs):
        for k in range(j, len(QUARTERS)):
            w0, w1 = QUARTERS[k]
            key = "T190__f%d__q%d__%s__%s" % (j, k, w0, w1)
            if key in have:
                continue
            job = dict(ch["config"])
            job["__date_from__"], job["__date_to__"] = w0, w1
            todo[key] = (job, j, k, w0, w1)
            _job_cfg[key] = ch["config"]
    print("ног в треугольнике: %d, уже есть %d, к счёту %d"
          % (sum(len(QUARTERS) - j for j in range(len(champs))),
             len(have), len(todo)))
    if not todo:
        return 0
    # every row on disk stays until a leg of the same key replaces it; the
    # replaced one goes to GRID_SUPERSEDED, never into the bin
    rows = (json.load(io.open(GRID, encoding="utf-8"))
            if os.path.exists(GRID) else [])
    import threading
    from python_bridge.catalog.fingerprint import archive_superseded
    lock = threading.Lock()

    def on_result(key, payload):
        _job, j, k, a, b = todo[key]
        row = cab.payload_row("t190", a, b, payload, [], time.time())
        row.update({"key": key, "fold_champ": j, "quarter": k,
                    "window": [a, b],
                    "basket_age_days": _basket_age_days(payload),
                    "input_fp": leg_fingerprint(_job_cfg[key], a, b)})
        with lock:
            archive_superseded(GRID_SUPERSEDED,
                               [r for r in rows if r.get("key") == key])
            rows[:] = [r for r in rows if r.get("key") != key] + [row]
            json.dump(rows, io.open(GRID, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
        print("  f%d x q%d: net_liq %10.0f возраст %s дн" %
              (j, k, row.get("net_profit_liquidation") or 0.0,
               ("%.1f" % row["basket_age_days"])
               if row.get("basket_age_days") is not None else "NA"),
              flush=True)

    w_from = min(v[3] for v in todo.values())
    w_to = max(v[4] for v in todo.values())
    scratch = os.path.join(ROOT, "scratch", "t190_step")
    try:
        _res, failures = run_jobs(
            {k: v[0] for k, v in todo.items()}, SYMBOL, w_from, w_to,
            worker_flags=cab._worker_flags(DEPOSIT, True),
            scratch=scratch, local_workers=local_workers,
            remote=RemoteSpec() if use_remote else None,
            job_timeout=JOB_TIMEOUT, on_result=on_result)
    except LostJobsError as e:
        print("ПУЛ УМЕР: %s - готовое сохранено" % e, flush=True)
        failures = e.failures
    for key, err in failures.items():
        print("  ОТКАЗ %s: %s" % (key, str(err)[:120]))
    return 1 if failures else 0


def replay_arm(grid: dict, mode: str, thr: float = 0.0):
    """[(quarter_idx, active_champ, row)] + число пере-оптимизаций.

    Правило: смена чемпиона происходит НА ГРАНИЦЕ квартала k, если рука
    решила пере-оптимизироваться по итогам квартала k-1; новый чемпион -
    свежий, фолда k (его IS кончается ровно на границе).

    Режимы: 'calendar' (каждый квартал), 'never' (держать fold 0),
    'signal_open' (prev квартал закончил с незакрытой корзиной - признак
    зонда T-190), 'signal_hang' (глубина висяка prev квартала > thr$)."""
    active = 0
    out = []
    reopts = 0
    for k in range(len(QUARTERS)):
        if k > 0:
            prev = out[-1][2]
            if mode == "calendar":
                fire = True
            elif mode == "signal_open":
                fire = _had_open_basket(prev)
            elif mode == "signal_hang":
                fire = _hang_depth(prev) > thr
            else:                                   # never
                fire = False
            if fire:
                active = k
                reopts += 1
        key = "T190__f%d__q%d__%s__%s" % (active, k, *QUARTERS[k])
        row = grid.get(key)
        if row is None:
            return None, reopts
        out.append((k, active, row))
    return out, reopts


HANG_THRESHOLDS = (1000.0, 3000.0, 5000.0)   # $ глубины висяка prev квартала


def report() -> int:
    grid = _grid_rows()
    # Возрастная лесенка (7/14/21/30 дн) заменена сигналом НЕЗАКРЫТОСТИ:
    # ноги судьи не несут возраст корзины, а несут open_baskets/hang, и сам
    # признак зонда T-190 - это НЕЗАКРЫТАЯ корзина на конец квартала, а не
    # возраст. signal_open - бинарный факт; signal_hang - лесенка по ГЛУБИНЕ
    # висяка (грубый заменитель градации возраста).
    arms = [("calendar", 0.0), ("never", 0.0), ("signal_open", 0.0)] + \
        [("signal_hang", t) for t in HANG_THRESHOLDS]
    print("ШАГОВЫЙ WALK-FORWARD %s (T-190): пере-отбор по СИГНАЛУ незакрытой "
          "корзины против календаря" % SYMBOL)
    print("=" * 76)
    base = None
    results = []
    for mode, thr in arms:
        if mode == "signal_hang":
            name = "hang>%.0fk" % (thr / 1000.0)
        else:
            name = mode
        legs, reopts = replay_arm(grid, mode, thr)
        if legs is None:
            print("%-12s НОГ НЕ ХВАТАЕТ - сначала --legs" % name)
            continue
        results.append((name, legs, reopts))
        if mode == "calendar":
            base = legs
    if base is None:
        return 2
    print("%-12s %6s %10s %10s %10s %8s %8s" %
          ("рука", "reopt", "сумма*", "медиана", "худший", "окна+",
           "сд/окно"))
    print("  (*сумма - справка, вердикт парный: alpha ~1.35)")
    for name, legs, reopts in results:
        moneys = [r.get("net_profit_liquidation") or 0.0
                  for _, _, r in legs]
        trades = sorted((r.get("trades") or 0) for _, _, r in legs)
        wins = 0
        for i, (_, _, r) in enumerate(legs):
            b = base[i][2].get("net_profit_liquidation") or 0.0
            m = r.get("net_profit_liquidation") or 0.0
            if m > b:
                wins += 1
        med = sorted(moneys)[len(moneys) // 2]
        print("%-12s %6d %10.0f %10.0f %10.0f %5d/%-2d %8.0f" %
              (name, reopts, sum(moneys), med, min(moneys), wins,
               len(legs), trades[len(trades) // 2]))
    print()
    print("Колонка 'окна+' - парный счёт руки ПРОТИВ calendar на том же")
    print("квартале. 'худший' отвечает на вопрос приёмки про деньги")
    print("худшего квартала; 'reopt' - цена в пере-оптимизациях.")
    print("signal_open: пере-опт если prev квартал закончил с незакрытой")
    print("корзиной (open_baskets>0) - прямой признак зонда T-190.")
    return 0


def self_test() -> int:
    # реплей: чётные кварталы закончили с НЕЗАКРЫТОЙ корзиной (open_baskets=1)
    # и глубоким висяком, нечётные - чисто
    g = {}
    for j in range(len(QUARTERS)):
        for k in range(j, len(QUARTERS)):
            g["T190__f%d__q%d__%s__%s" % (j, k, *QUARTERS[k])] = {
                "net_profit_liquidation": 100.0 * k - 50.0 * abs(j - k),
                "open_baskets": 1 if k % 2 == 0 else 0,
                "hang": -4000.0 if k % 2 == 0 else 0.0,
                "trades": 10}
    legs, reopts = replay_arm(g, "calendar")
    assert reopts == len(QUARTERS) - 1
    assert all(a == k for k, a, _ in legs)
    legs, reopts = replay_arm(g, "never")
    assert reopts == 0 and all(a == 0 for _, a, _ in legs)
    # signal_open: смена ПОСЛЕ квартала с незакрытой корзиной (чётные k)
    legs, reopts = replay_arm(g, "signal_open")
    assert legs[1][1] == 1, "после q0 (open_baskets=1) чемпион обязан смениться"
    assert legs[2][1] == 1, "после q1 (open_baskets=0) чемпион держится (=fold1)"
    assert 0 < reopts < len(QUARTERS) - 1
    # signal_hang порог 3000$: чётные (висяк 4000) поджигают, чистые нет
    legs, rh = replay_arm(g, "signal_hang", 3000.0)
    assert legs[1][1] == 1 and rh > 0
    # порог 5000$ выше любого висяка - вырождается в never
    _, rh_hi = replay_arm(g, "signal_hang", 5000.0)
    assert rh_hi == 0, "порог выше любого висяка обязан не срабатывать"
    # недостающая нога - честный None, не нулевая строка
    legs, _ = replay_arm({}, "never")
    assert legs is None
    # хелперы сигнала: незакрытость и глубина висяка
    assert _had_open_basket({"open_baskets": 1}) is True
    assert _had_open_basket({"open_baskets": 0}) is False
    assert _had_open_basket({}) is False
    assert _hang_depth({"hang": -3970.0}) == 3970.0
    assert _hang_depth({}) == 0.0
    # возрастной хелпер оставлен рабочим (на будущее), но у ног судьи None
    assert _basket_age_days({"lifetime_hours_by_direction":
                             {"buy": {"max_hours": 48.0},
                              "sell": {"max_hours": 96.0}}}) == 4.0
    assert _basket_age_days({}) is None
    # IS-окно: 6 месяцев до границы фолда
    assert is_window(0) == ("2023-06-01", "2023-12-01")
    assert is_window(9) == ("2025-09-01", "2026-03-01")
    print("самопроверка t190_step_wf: OK (calendar/never/signal_open/"
          "signal_hang реплей, незакрытость и глубина висяка, недостающая "
          "нога None, IS-окна)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--enqueue", action="store_true")
    ap.add_argument("--pick", action="store_true")
    ap.add_argument("--legs", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--local-workers", type=int, default=2)
    ap.add_argument("--no-remote", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.enqueue:
        return enqueue()
    if a.pick:
        return pick_folds()
    if a.legs:
        return run_legs(a.local_workers, not a.no_remote)
    if a.report:
        return report()
    ap.error("нужен --enqueue, --pick, --legs, --report или --self-test")


if __name__ == "__main__":
    raise SystemExit(main())
