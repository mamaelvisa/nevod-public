# -*- coding: utf-8 -*-
"""T-467: a fragility predictor for a grid - will this side hang on its last knee?

WHAT. A model is asked a STRUCTURAL question, not a money one (operator 25.09: a model
is useful as a predictor of fragility, not as a picker of the best): is one side of a
config dead at +2 or +3 pips of spread? Dead = the T-463 rule for a side: its income
(closed cycles of that side plus its floating at the end) is not above zero, or the
account was stopped out. Data - the T-463 cloud: every leg, its champion and one-step
neighbours, worlds base 0.3 / +2 / +3; no new runs. Features come from the BASE world
only - what a campaign sees before the spread turns against it:
  geometry  take and step against the spread paid, ladder reach (step x (knees - 1)) in
            pips and against the daily range, lot factor, multiplier start/stop, knees;
  tape      median daily range (minute bars), median tape spread;
  base run  share of the side's cycles that reached the last knee, its longest cycle,
            and the E3 flag of T-463: some base cycle of the side reached the last knee.
RIVALS. The one-line rule E3 (and its continuous share), logistic regression, random
forest. VALIDATION - leave one LEG out entirely: the configs of a leg are neighbours of
one champion, so any split inside a leg would leak it. Pooled out-of-fold AUC; as a GATE
(not a picker) each predictor is read at the threshold that catches 90% of deaths -
deaths it misses and healthy sides it blocks.

    python -X utf8 scripts/t467_fragility.py              # report (caches card summaries)
    python -X utf8 scripts/t467_fragility.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CATALOG = os.path.join(ROOT, "run_catalog", "T463_WORST_CASE")
BASE, PLUS2, PLUS3 = "p030", "p230", "p330"
BASE_PAD = 0.3
ROWS_CACHE = os.path.join(ROOT, "logs", "t467_rows.json")
TAPE_CACHE = os.path.join(ROOT, "logs", "t467_tape.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T467_fragility.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T467_fragility.json")
RECALL = 0.90
SEED = 467
FEATURES = ("tp_to_spread", "step_to_spread", "reach_pips", "reach_to_adr", "lot_factor",
            "mult_start", "mult_stop", "knees", "adr_pips", "spread_pips",
            "share_last_knee", "longest_cycle_h", "e3")


def side_of(direction) -> str:
    """Cycles carry direction as an int: 1 is buy, -1 is sell (checked 27.09 against
    metrics.win_rate_by_direction counts: 1299 and 90 on NZDCHF). NOT MT5's 0/1."""
    d = str(direction).strip().lower()
    if d in ("buy", "long", "1", "+1"):
        return "buy"
    if d in ("sell", "short", "-1"):
        return "sell"
    raise ValueError("unknown cycle direction %r" % (direction,))


def card_summary(card: dict) -> dict:
    """Per-side income, cycles reaching each knee count and lifetimes, stop-out."""
    pl = card.get("payload") or {}
    so = bool(((pl.get("stop_out") or {}).get("outcome") or {}).get("stopped_out"))
    hc = pl.get("hourly_curves") or {}
    out = {"stopped_out": so}
    for side, curve in (("buy", "long"), ("sell", "short")):
        fl = [x for x in ((hc.get(curve) or {}).get("floating_close") or []) if x is not None]
        out[side] = {"closed": 0.0, "floating_end": float(fl[-1]) if fl else 0.0,
                     "levels": [], "life": []}
    for c in pl.get("cycles") or []:
        s = out[side_of(c.get("direction"))]
        if c.get("closed"):
            s["closed"] += float(c.get("profit") or 0.0)
        s["levels"].append(int(c.get("levels") or 0))
        s["life"].append(float(c.get("lifetime_hours") or 0.0))
    for side in ("buy", "sell"):
        s = out[side]
        s["income"] = s["closed"] + s["floating_end"]
        # the card's own per-side count must agree - a mismatch is a wrong side mapping
        want = (((pl.get("metrics") or {}).get("win_rate_by_direction") or {}).get(side) or {}).get("count")
        closed_n = sum(1 for c in (pl.get("cycles") or []) if c.get("closed") and side_of(c.get("direction")) == side)
        if want is not None and int(want) not in (closed_n, len(s["levels"])):
            raise ValueError("side %s: %d cycles here, metrics say %s" % (side, len(s["levels"]), want))
    return out


def side_alive(summary: dict, side: str) -> bool:
    return (not summary.get("stopped_out")) and summary[side]["income"] > 0.0


def tape_stats(sym: str) -> dict:
    """Median daily range (minute bars) and median tape spread, in pips; cached."""
    cache = {}
    if os.path.exists(TAPE_CACHE):
        cache = json.load(io.open(TAPE_CACHE, encoding="utf-8"))
    if sym in cache:
        return cache[sym]
    from datetime import datetime
    from python_bridge import adverse_runs
    import t215_realmoney as R
    from python_bridge.tick_cache import CacheMiss
    pip = R.pip_size_of(sym)
    import time as _time
    for attempt in range(6):
        try:
            try:
                times, high, low = adverse_runs.load_minute_series(sym, datetime(2022, 6, 1), datetime(2026, 7, 15))
            except CacheMiss:
                # AUDNZD's tape ends 2026-07-13 (the T-465 clamp): two weeks less do not move
                # a four-year median daily range
                times, high, low = adverse_runs.load_minute_series(sym, datetime(2022, 6, 1), datetime(2026, 7, 1))
            break
        except PermissionError as e:
            # 27.09: another session's driver held EURCHF's sidecar open while the cache
            # tried to replace it (Windows refuses os.replace on an open file); the sidecar
            # it was building becomes readable once it is written, so wait and retry
            print("[t467] %s: кэш ленты занят другим процессом (%s), жду 60 с" % (sym, e.__class__.__name__), flush=True)
            if attempt == 5:
                raise
            _time.sleep(60)
    keys = times.astype("datetime64[D]").view("i8")
    st = np.flatnonzero(np.r_[True, keys[1:] != keys[:-1]])
    rng = (np.maximum.reduceat(high, st) - np.minimum.reduceat(low, st)) / pip
    spread = R.tape_spread_pips(sym, cache_path=os.path.join(ROOT, "logs", "t467_spread_cache.json"))
    cache[sym] = {"adr_pips": float(np.median(rng)), "spread_pips": float(spread["median_pips"]),
                  "pip": pip, "days": int(len(st))}
    io.open(TAPE_CACHE, "w", encoding="utf-8").write(json.dumps(cache, indent=1))
    return cache[sym]


def features(cfg: dict, side: str, base: dict, tape: dict) -> dict:
    g = lambda k: float(cfg.get("%s_%s" % (k, side)) or 0.0)            # noqa: E731
    step, tp, knees = g("grid_step_base_pips"), g("take_proffit_base_pips"), g("max_open_orders_base")
    paid = tape["spread_pips"] + BASE_PAD
    reach = step * max(0.0, knees - 1.0)
    lv, life = base[side]["levels"], base[side]["life"]
    last = [x for x in lv if knees and x >= knees]
    return {"tp_to_spread": tp / paid if paid else 0.0, "step_to_spread": step / paid if paid else 0.0,
            "reach_pips": reach, "reach_to_adr": reach / tape["adr_pips"] if tape["adr_pips"] else 0.0,
            "lot_factor": g("multi_lots_factor_base"), "mult_start": g("mult_start_base"),
            "mult_stop": g("mult_stop_base"), "knees": knees, "adr_pips": tape["adr_pips"],
            "spread_pips": tape["spread_pips"], "share_last_knee": len(last) / len(lv) if lv else 0.0,
            "longest_cycle_h": max(life) if life else 0.0, "e3": 1.0 if last else 0.0}


def collect(refresh: bool = False, only=None) -> list:
    """Rows (leg, label, side, features, dead) over the whole T-463 cloud; cached
    (a mini-run over `only` legs is never cached)."""
    if os.path.exists(ROWS_CACHE) and not refresh and not only:
        return json.load(io.open(ROWS_CACHE, encoding="utf-8"))
    from python_bridge.catalog import cardfile
    import t463_worst_case as W
    partial = ROWS_CACHE + ".partial"
    done = {}
    if not only and os.path.exists(partial):
        done = json.load(io.open(partial, encoding="utf-8"))
    rows = [r for v in done.values() for r in v]
    for sym in (only or W.all_legs()):
        if sym in done:
            continue
        n0 = len(rows)
        card, _e = W.champion_card(sym)
        cfg0 = {k: v for k, v in (card.get("config") or {}).items() if k != "symbol"}
        tape = tape_stats(sym)
        for label, cfg in W.mutations(sym, cfg0):
            summ = {}
            for tag in (BASE, PLUS2, PLUS3):
                p = os.path.join(CATALOG, "%s__%s__%s.json.gz" % (sym, label, tag))
                if os.path.exists(p):
                    summ[tag] = card_summary(cardfile.read_json(p))
            if len(summ) < 3:
                continue
            for side in ("buy", "sell"):
                dead = not (side_alive(summ[PLUS2], side) and side_alive(summ[PLUS3], side))
                rows.append({"leg": sym, "label": label, "side": side, "dead": int(dead),
                             "base_alive": int(side_alive(summ[BASE], side)),
                             "f": features(cfg, side, summ[BASE], tape)})
        print("[t467] %s: строк %d" % (sym, len(rows)), flush=True)
        if not only:
            done[sym] = rows[n0:]
            os.makedirs(os.path.dirname(partial), exist_ok=True)
            io.open(partial, "w", encoding="utf-8").write(json.dumps(done))
    if only:
        return rows
    os.makedirs(os.path.dirname(ROWS_CACHE), exist_ok=True)
    io.open(ROWS_CACHE, "w", encoding="utf-8").write(json.dumps(rows))
    return rows


def oof_scores(X, y, groups, model_fn) -> np.ndarray:
    from sklearn.model_selection import LeaveOneGroupOut
    out = np.zeros(len(y))
    for tr, te in LeaveOneGroupOut().split(X, y, groups):
        m = model_fn()
        m.fit(X[tr], y[tr])
        out[te] = m.predict_proba(X[te])[:, 1]
    return out


def gate(y, score, recall: float = RECALL) -> dict:
    """Lowest threshold that still catches `recall` of deaths: missed deaths, blocked healthy."""
    deaths = int(y.sum())
    healthy = int(len(y) - deaths)
    order = np.sort(np.unique(score))[::-1]
    for t in order:
        hit = score >= t
        tp = int((hit & (y == 1)).sum())
        if deaths and tp >= recall * deaths:
            fp = int((hit & (y == 0)).sum())
            return {"threshold": float(t), "caught": tp, "missed": deaths - tp, "blocked_healthy": fp,
                    "healthy": healthy, "deaths": deaths}
    return {"threshold": None, "caught": 0, "missed": deaths, "blocked_healthy": 0,
            "healthy": healthy, "deaths": deaths}


def gate_lolo(y, score, groups, recall: float = RECALL) -> dict:
    """The gate with its threshold learned WITHOUT the leg it judges: for each held-out
    leg the 90%-recall threshold comes from the other legs' scores only."""
    missed = blocked = 0
    for g in sorted(set(groups)):
        m = groups == g
        thr = gate(y[~m], score[~m], recall)["threshold"]
        if thr is None:
            continue
        hit = score[m] >= thr
        missed += int(((~hit) & (y[m] == 1)).sum())
        blocked += int((hit & (y[m] == 0)).sum())
    return {"missed": missed, "blocked_healthy": blocked, "deaths": int(y.sum()),
            "healthy": int(len(y) - y.sum())}


def judge(rows: list) -> dict:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    X = np.array([[r["f"][k] for k in FEATURES] for r in rows], dtype=float)
    y = np.array([r["dead"] for r in rows], dtype=int)
    groups = np.array([r["leg"] for r in rows])
    e3 = X[:, FEATURES.index("e3")]
    share = X[:, FEATURES.index("share_last_knee")]
    lr = lambda: make_pipeline(StandardScaler(), LogisticRegression(          # noqa: E731
        C=1.0, class_weight="balanced", max_iter=2000))
    rf = lambda: RandomForestClassifier(                                      # noqa: E731
        n_estimators=500, min_samples_leaf=3, class_weight="balanced_subsample",
        random_state=SEED, n_jobs=2)
    s_lr, s_rf = oof_scores(X, y, groups, lr), oof_scores(X, y, groups, rf)
    # the one-feature rule the regression leans on: a take small against the spread paid
    # dies when the spread widens (sign fixed by the mechanism, not by the outcome)
    tp_sp = -X[:, FEATURES.index("tp_to_spread")]
    arms = {"правило E3 (цикл базы на последнем колене)": e3,
            "доля циклов базы на последнем колене": share,
            "правило: тейк к спреду (меньше - хрупче)": tp_sp,
            "логистическая регрессия": s_lr, "случайный лес": s_rf}
    res = {"rows": len(rows), "deaths": int(y.sum()), "legs": int(len(set(groups))),
           "sides_dead_in_base": int(sum(1 for r in rows if not r["base_alive"])), "arms": {}}
    for name, s in arms.items():
        res["arms"][name] = {"auc": float(roc_auc_score(y, s)), "gate": gate(y, s),
                             "gate_lolo": gate_lolo(y, s, groups)}
    full_rf = rf().fit(X, y)
    full_lr = lr().fit(X, y)
    coefs = full_lr[-1].coef_[0]
    res["signal"] = [{"feature": k, "rf_importance": float(full_rf.feature_importances_[i]),
                      "lr_coef": float(coefs[i]), "auc_alone": float(roc_auc_score(y, X[:, i]))}
                     for i, k in enumerate(FEATURES)]
    # per-leg view: does the forest miss whole legs the rule catches, or the reverse?
    thr = res["arms"]["случайный лес"]["gate"]["threshold"]
    rf_hit = (s_rf >= thr) if thr is not None else np.zeros(len(y), dtype=bool)
    legs = {}
    for g in sorted(set(groups)):
        m = groups == g
        legs[g] = {"deaths": int(y[m].sum()), "sides": int(m.sum()),
                   "e3_caught": int(((e3 >= 0.5) & (y == 1) & m).sum()),
                   "rf_caught": int((rf_hit & (y == 1) & m).sum())}
    res["legs_view"] = legs
    return res


def render(res: dict) -> list:
    from provenance import stamp
    L = ["T-467: ПРЕДСКАЗАТЕЛЬ ХРУПКОСТИ СЕТКИ - ПОВИСНЕТ ЛИ СТОРОНА НА ПОСЛЕДНЕМ КОЛЕНЕ",
         stamp(profile="robo", window="2022-06-01..2026-07-15",
               units={"единица": "сторона конфига", "метка": "мертва на +2 или +3 пипса (доход стороны <= 0 или стоп-аут)"},
               source="run_catalog/T463_WORST_CASE/*__{p030,p230,p330}.json.gz"),
         "Данные: облако T-463 - ноги, чемпион и соседи на шаг; признаки ТОЛЬКО из мира базы 0.3.",
         "Проверка: выброс одной ноги целиком (модель учится на остальных и судит невиданную ногу).",
         "",
         "строк (сторон конфигов) %d, ног %d, мёртвых на +2 или +3: %d; мёртвых уже в базе: %d"
         % (res["rows"], res["legs"], res["deaths"], res["sides_dead_in_base"]),
         "",
         "  %-46s %6s   %s" % ("предсказатель", "AUC", "как ВОРОТА на %d%% пойманных смертей: пропущено смертей / "
                                                  "задержано здоровых из всех здоровых" % int(RECALL * 100))]
    for name, a in res["arms"].items():
        g, gl = a["gate"], a["gate_lolo"]
        L.append("  %-46s %6.3f   %d / %d из %d%s;  порог без своей ноги: %d / %d" % (
            name, a["auc"], g["missed"], g["blocked_healthy"], g["healthy"],
            "" if g["threshold"] is None else " (порог %.3f)" % g["threshold"],
            gl["missed"], gl["blocked_healthy"]))
    base_auc = res["arms"]["правило E3 (цикл базы на последнем колене)"]["auc"]
    rf_auc = res["arms"]["случайный лес"]["auc"]
    L += ["", "ПРИБАВКА ЛЕСА К ПРАВИЛУ E3 ПО AUC: %+.3f (предсказано до счёта: меньше 0.05)" % (rf_auc - base_auc),
          "", "КАКИЕ ПРИЗНАКИ НЕСУТ СИГНАЛ (важность в лесу, коэффициент регрессии на стандартизованном, AUC признака в одиночку):"]
    for s in sorted(res["signal"], key=lambda s: -s["rf_importance"]):   # rank:ok - order of a table for the reader
        L.append("  %-18s %6.3f  %+7.3f  %6.3f" % (s["feature"], s["rf_importance"], s["lr_coef"], s["auc_alone"]))
    L += ["", "ПО НОГАМ (смертей / из сторон; поймано правилом E3; поймано лесом на пороге ворот):"]
    for g, v in res["legs_view"].items():
        if v["deaths"]:
            L.append("  %-8s %3d / %3d   E3 %3d   лес %3d" % (g, v["deaths"], v["sides"], v["e3_caught"], v["rf_caught"]))
    L += ["", "ЧИТАТЬ ТАК: AUC 0.5 - монетка, 1.0 - без ошибок. Ворота - не выбиральщик: сторона, которую",
          "предсказатель пометил, НЕ допускается к отбору, остальные ранжируются как раньше. Главные числа",
          "ворот - пропущенные смерти (их берёт корзина) и задержанные здоровые (их недосчитается поиск)."]
    return L


def self_test() -> int:
    # side income: closed cycles by direction plus that side's floating at the end
    card = {"payload": {"stop_out": {"outcome": {"stopped_out": False}},
                        "hourly_curves": {"long": {"floating_close": [0.0, -50.0]},
                                          "short": {"floating_close": [0.0, 0.0]}},
                        "cycles": [{"direction": 1, "closed": True, "profit": 30.0, "levels": 2, "lifetime_hours": 5},
                                   {"direction": 1, "closed": False, "profit": 0.0, "levels": 6, "lifetime_hours": 900},
                                   {"direction": -1, "closed": True, "profit": 10.0, "levels": 1, "lifetime_hours": 3}],
                        "metrics": {"win_rate_by_direction": {"buy": {"count": 1}, "sell": {"count": 1}}}}}
    s = card_summary(card)
    assert abs(s["buy"]["income"] - (-20.0)) < 1e-9 and not side_alive(s, "buy") and side_alive(s, "sell")
    f = features({"grid_step_base_pips_buy": 10, "take_proffit_base_pips_buy": 5, "max_open_orders_base_buy": 6},
                 "buy", s, {"adr_pips": 50.0, "spread_pips": 0.7})
    assert f["e3"] == 1.0 and abs(f["share_last_knee"] - 0.5) < 1e-9 and f["reach_pips"] == 50.0
    assert side_of(1) == "buy" and side_of("-1") == "sell"
    try:
        side_of(0)
        raise AssertionError("0 must not be read as a side")
    except ValueError:
        pass
    assert abs(f["reach_to_adr"] - 1.0) < 1e-9 and abs(f["tp_to_spread"] - 5.0) < 1e-9
    # gate: a perfect score catches every death with no healthy side blocked
    y = np.array([1, 1, 0, 0, 0])
    g = gate(y, np.array([0.9, 0.8, 0.1, 0.2, 0.3]))
    assert g["missed"] == 0 and g["blocked_healthy"] == 0, g
    g = gate(y, np.array([0.9, 0.1, 0.5, 0.2, 0.3]))
    assert g["missed"] == 0 and g["blocked_healthy"] == 3, g
    # the held-out threshold never sees its own leg: leg b's death (0.8) sits below the
    # threshold learned on leg a alone (0.9) and is missed - an in-sample threshold hides that
    gl = gate_lolo(np.array([1, 0, 1, 0]), np.array([0.9, 0.1, 0.8, 0.2]), np.array(["a", "a", "b", "b"]))
    assert gl["missed"] == 1 and gl["blocked_healthy"] == 0, gl
    # leave-one-leg-out on a learnable synthetic cloud: the forest must beat a coin
    rng = np.random.default_rng(1)
    rows = []
    for leg in range(8):
        for i in range(20):
            share = rng.random()
            f0 = {k: rng.random() for k in FEATURES}
            f0["share_last_knee"] = share
            f0["e3"] = 1.0 if share > 0.3 else 0.0
            rows.append({"leg": "L%d" % leg, "label": str(i), "side": "buy", "base_alive": 1,
                         "dead": int(share > 0.6), "f": f0})
    res = judge(rows)
    assert res["arms"]["случайный лес"]["auc"] > 0.9, res["arms"]
    assert res["arms"]["доля циклов базы на последнем колене"]["auc"] > 0.99
    print("t467 self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--refresh", action="store_true", help="перечитать карточки, а не кэш строк")
    ap.add_argument("--legs", help="мини-прогон: только эти ноги, без кэша и без отчёта")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.legs:
        rows = collect(only=a.legs.split(","))
        dead = sum(r["dead"] for r in rows)
        print("[t467] мини-прогон: строк %d, мёртвых %d, e3 у мёртвых %d, у живых %d" % (
            len(rows), dead, sum(1 for r in rows if r["dead"] and r["f"]["e3"]),
            sum(1 for r in rows if not r["dead"] and r["f"]["e3"])))
        for r in rows[:4]:
            print("   ", r["leg"], r["label"], r["side"], "мёртв" if r["dead"] else "жив",
                  {k: round(v, 2) for k, v in r["f"].items()})
        return 0
    rows = collect(refresh=a.refresh)
    res = judge(rows)
    lines = render(res)
    # THE POPULATION A GATE ACTUALLY SEES: a side already dead in the base world never
    # passes selection, so the gate's question is only about sides alive in base
    alive_rows = [r for r in rows if r["base_alive"]]
    res["base_alive_only"] = judge(alive_rows)
    lines += ["", "ТОЛЬКО СТОРОНЫ, ЖИВЫЕ В БАЗЕ (их и видит отбор; мёртвые в базе он и так не пустит):"]
    lines += [ln for ln in render(res["base_alive_only"])[5:] if not ln.startswith("ЧИТАТЬ ТАК")
              and "предсказатель пометил" not in ln and "ворот - пропущенные" not in ln]
    io.open(OUT_TXT, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
