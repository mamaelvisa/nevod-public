# -*- coding: utf-8 -*-
"""T-340 ITEMS 3-5: THE EXIT AT THE BOUNDARY m* OF ONE HALF, JUDGED ON THE OTHER - PAIRED, CONFIG BY CONFIG, BOTH WAYS.

WHERE THIS COMES FROM. The operator chose (28.09) to judge T-340 by halves instead of closing it. The free
pre-check (scripts/t340_halves.py, docs/reports/T340_halves.txt) found that the registered boundary d* (first
knee with a negative tail) does not transfer on any leg, while the sensitivity boundary m* (the knee of the MOST
negative tail) transfers both ways with the sign holding on AUDCAD, EURGBP and NZDUSD (rho +0.67..+0.83). A tail
sum is not a counterfactual - an exit at knee k re-opens the next basket from another price - so the answer
needs runs, and only on the legs the pre-check permits (the driver recomputes the gate and refuses the rest).

THE DESIGN.
  configs   a seeded random subset of the T-274 pool configs (N_PER_LEG per leg) whose m* exists on both halves -
            random, not ranked: nothing is selected by money here;
  arms      ctl  - the pool config as it is, on the JUDGED half from a clean start;
            exit - the same config plus close_basket_at_level_base_<pool side> = m* of the OTHER half;
  halves    the T-340/T-409 split: A 2022-06-01..2024-06-22, B 2024-06-22..2026-07-01; direction a_to_b takes m*
            from A and judges on B, b_to_a the reverse (the constitution: a conclusion on halves is stated both ways);
  recipe    the pool card's own worker flags (interleaved, swap+commission, stop-out, 1:500, deposit 90 000, grace
            21 days) and its spread pad 0.30;
  verdict   per config: the exit arm against its own control on the same half by income / piggy capital (t268
            machine, mode tp - the project's money rule), won / tied / lost; decomposed - income and capital
            separately - and trades, as the verdict-table rule demands.

    python -X utf8 scripts/t340_halves_runs.py --self-test
    python -X utf8 scripts/t340_halves_runs.py --plan
    python -X utf8 scripts/t340_halves_runs.py --mini          # one config, a_to_b, both arms, on the farm
    python -X utf8 scripts/t340_halves_runs.py --run
    python -X utf8 scripts/t340_halves_runs.py --report
"""
# table:ok - paired per-config count on the piggy capital with a trades column; verdict_table renders arm tables,
#            this one pairs each config with its own control, income and capital are shown separately
# rank:ok - no ranking: the configs are a seeded random subset; the only selection (the boundary m*) is gated by
#           rank_signal through t340_halves.judge before any job is dispatched
# pad:ok - the config already carries its profile card's pad: every base is resolved from a T-274 pool card of the
#          PAD0p30 world (spread_pad_pips 0.30), and jobs_for refuses a config whose pad is not POOL_PAD
import argparse
import hashlib
import io
import json
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("AUDCAD", "EURGBP", "GBPCHF", "NZDUSD")
N_PER_LEG = 24
SEED = "t340-halves-0928"
HALF = {"a": ("2022-06-01", "2024-06-22"), "b": ("2024-06-22", "2026-07-01")}
DIRECTIONS = {"a_to_b": ("m_a", "b"), "b_to_a": ("m_b", "a")}     # boundary taken from / half judged on
STUDY = "t340_halves"
POOL_PAD = 0.30          # the T-274 pool's cost world (run_catalog/T274_POOL_*_PAD0p30)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T340_halves_runs.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T340_halves_runs.json")


def catalog(sym: str) -> str:
    return os.path.join(ROOT, "run_catalog", "T340_HALVES_%s" % sym)


# ---------------------------------------------------------------------------------------------- the level guard
# dispatch_configs resumes BY CARD EXISTENCE under a job key (see study.py): a card whose key is present is
# skipped even when the config behind the key changed. On 29.09 the boundary censor moved m* of three NZDUSD configs
# (5 -> 7, 5 -> 7, 14 -> 15) and the re-run skipped their exit jobs ("2/48 jobs"): the report paired the new controls
# with exit arms computed at the OLD level, and paired five AUDCAD configs of the old plan besides. The level an exit
# card was computed at is therefore RECORDED at dispatch, and a card whose recorded level differs from the plan is
# quarantined (moved to _stale, never deleted) before the dispatch, so the key is computed again.
def levels_path(sym: str) -> str:
    return os.path.join(catalog(sym), "_manifest", "exit_levels.json")


def load_levels(sym: str) -> dict:
    try:
        return json.load(io.open(levels_path(sym), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_levels(sym: str, data: dict) -> None:
    p = levels_path(sym)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    io.open(p + ".tmp", "w", encoding="utf-8", newline=chr(10)).write(
        json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True))
    os.replace(p + ".tmp", p)


def planned_levels(jobs: dict) -> dict:
    """{exit job key: the planned close_basket_at_level} of one leg and direction."""
    out = {}
    for k, cfg in jobs.items():
        if k.endswith("__exit"):
            for kk, v in cfg.items():
                if kk.startswith("close_basket_at_level_base_") and v:
                    out[k] = int(v)
    return out


def reconcile(recorded: dict, planned: dict, existing: set, legacy: dict = None) -> tuple:
    """(stale keys, keys to adopt) among the existing exit cards. A card is STALE when the level it was computed at
    (recorded at dispatch) differs from the planned one. A card with no record has no provable level: it is adopted
    only when the FIRST plan (the pre-censor rule, `legacy`) had the same level, otherwise it is stale."""
    stale, adopt = [], {}
    for k in sorted(existing & set(planned)):
        if k in recorded:
            if recorded[k] != planned[k]:
                stale.append(k)
        elif legacy is not None and legacy.get(k) == planned[k]:
            adopt[k] = planned[k]
        else:
            stale.append(k)
    return stale, adopt


def legacy_levels(sym: str, direction: str) -> dict:
    """Exit levels of the FIRST run (28.09), made before the boundary censor: the same points under the old rule."""
    import t340_halves as TH
    was = TH.CENSOR
    TH.CENSOR = False
    try:
        pts = TH.leg_points(sym)
    finally:
        TH.CENSOR = was
    src = DIRECTIONS[direction][0]
    return {"%s__%s__exit" % (p["card"].split(".")[0], direction): int(p[src]) for p in pts if p.get(src) is not None}


def quarantine(cat: str, keys) -> list:
    """Move the cards of these job keys to <catalog>/_stale (never deletes): the next dispatch computes them again."""
    import time
    moved = []
    for k in keys:
        for ext in (".json", ".json.gz"):
            src = os.path.join(cat, k + ext)
            if os.path.exists(src):
                dst_dir = os.path.join(cat, "_stale")
                os.makedirs(dst_dir, exist_ok=True)
                dst = os.path.join(dst_dir, "%s.%s%s" % (k, time.strftime("%Y%m%d%H%M%S"), ext))
                os.replace(src, dst)
                moved.append(k)
    return moved


def seeded_subset(points: list, sym: str, n: int = N_PER_LEG) -> list:
    """Configs whose m* exists on both halves, in a seeded pseudo-random order - the first n."""
    ok = [p for p in points if p.get("m_a") is not None and p.get("m_b") is not None]
    key = lambda p: hashlib.sha256(("%s|%s|%s" % (SEED, sym, p["card"])).encode("utf-8")).hexdigest()   # noqa: E731
    return sorted(ok, key=key)[:n]


def pool_card_path(sym: str, card: str) -> str:
    import glob
    hits = glob.glob(os.path.join(ROOT, "run_catalog", "T274_POOL_*_%s_PAD0p30" % sym, card))
    if len(hits) != 1:
        raise SystemExit("[T-340] карточка пула %s %s: найдено %d" % (sym, card, len(hits)))
    return hits[0]


def points_for(sym: str, gate: bool = True) -> list:
    """The pre-check points of the leg; with gate=True the rank_signal gate of m* must be open both ways."""
    import t340_halves as TH
    pts = TH.leg_points(sym)
    verdict = TH.judge(pts, "m")
    if gate and not verdict["runs_allowed"]:
        raise SystemExit("[T-340] %s: предпроверка m* не разрешает прогоны (ворота или знак) - нога не ставится" % sym)
    return pts


def jobs_for(sym: str, direction: str, points: list, n: int = N_PER_LEG) -> tuple:
    """{key: config} for one leg and one direction, plus the pool flags (all pool cards share one recipe)."""
    import farm_repro_check as FR
    from python_bridge.catalog import cardfile
    src, _half = DIRECTIONS[direction]
    jobs, flags = {}, None
    for p in seeded_subset(points, sym, n):
        path = pool_card_path(sym, p["card"])
        card = cardfile.read_json(path)
        cfg, _how = FR.resolve_config(card, path)
        cfg = {k: v for k, v in cfg.items() if k != "symbol"}
        if abs(float(cfg.get("spread_pad_pips") or 0.0) - POOL_PAD) > 1e-9:
            raise SystemExit("[T-340] %s %s: пад %s, а мир пула %.2f - руки ушли бы в другой мир издержек" % (
                sym, p["card"], cfg.get("spread_pad_pips"), POOL_PAD))
        f = list(card.get("worker_flags") or [])
        if flags is None:
            flags = f
        elif f != flags:
            raise SystemExit("[T-340] %s: рецепт карточек пула расходится (%s)" % (sym, p["card"]))
        stem = "%s__%s" % (p["card"].split(".")[0], direction)
        jobs[stem + "__ctl"] = cfg
        jobs[stem + "__exit"] = dict(cfg, **{"close_basket_at_level_base_%s" % p["side"]: int(p[src])})
    return jobs, flags


def run(legs, mini: bool = False, remote_max_workers: int = 16) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    rc = 0
    legacy_memo = {}
    for sym in legs:
        pts = points_for(sym)
        for direction in (("a_to_b",) if mini else tuple(DIRECTIONS)):
            jobs, flags = jobs_for(sym, direction, pts, 1 if mini else N_PER_LEG)
            if mini:
                jobs = dict(list(jobs.items())[:2])
            k0 = next(iter(jobs))
            side_knob = next(k for k in jobs[k0[:-len("ctl")] + "exit"] if k.startswith("close_basket_at_level_base_")
                             and jobs[k0[:-len("ctl")] + "exit"][k])
            EM.check_or_die(dict(jobs[k0], symbol=sym), dict(jobs[k0[:-len("ctl")] + "exit"], symbol=sym),
                            [side_knob], mode="refuse", task="T-340", catalog=catalog(sym), legs=[sym],
                            legs_measure="предпроверка T340_halves: ворота m* открыты в обе стороны раскола и знак держится",
                            recipe={"window": "%s..%s" % HALF[DIRECTIONS[direction][1]], "deposit": 90000,
                                    "profile": "рецепт карточки пула T-274 (пад 0.30)",
                                    "objective": "выход на m* другой половины против того же конфига без выхода"})
            d0, d1 = HALF[DIRECTIONS[direction][1]]
            print("[T-340] %s %s: заданий %d, окно %s..%s" % (sym, direction, len(jobs), d0, d1), flush=True)
            planned = planned_levels(jobs)
            levels = load_levels(sym)
            rec = dict(levels.get(direction) or {})
            existing = {k for k in planned if os.path.exists(os.path.join(catalog(sym), k + ".json"))
                        or os.path.exists(os.path.join(catalog(sym), k + ".json.gz"))}
            if any(k not in rec for k in existing):
                legacy_memo.setdefault((sym, direction), legacy_levels(sym, direction))
            stale, adopt = reconcile(rec, planned, existing, legacy_memo.get((sym, direction)))
            if stale:
                print("[T-340] %s %s: карточек выхода на другом уровне, чем в плане: %d - в _stale, считаются заново: %s" % (
                    sym, direction, len(stale), ", ".join(stale[:6])), flush=True)
                quarantine(catalog(sym), stale)
            rec.update(adopt)
            for k in stale:
                rec.pop(k, None)
            levels[direction] = rec
            save_levels(sym, levels)
            res, fail = dispatch_configs(
                STUDY, jobs, sym, d0, d1, flags, catalog(sym),
                mem_per_worker_mb=mem_per_worker_for(sym, d0, d1), local_per_worker_gb=3.0, local_cap=0,
                job_timeout=14400, allow_local_fallback=False, remote_max_workers=remote_max_workers, remote=True)
            rc = rc or study_exit(STUDY, res, fail)
            for k in res:                         # cards computed by THIS call were computed at the planned level
                if k in planned:
                    rec[k] = planned[k]
            levels[direction] = rec
            save_levels(sym, levels)
    return rc


def card_row(card: dict, side: str) -> dict:
    """Piggy income / capital / trades of one run over its whole window, plus the pool side's deepest basket and
    its close reasons (the mini-run's proof that the exit fired)."""
    import collections
    import t354_short_ladder as S
    whole = S.half_row(S.leg_of(card), None, None)
    pl = card.get("payload") or ((card.get("test_runs") or [{}])[0])
    d = 1 if side == "buy" else -1
    cyc = [c for c in (pl.get("cycles") or []) if int(c.get("direction") or 0) == d]
    whole.update(depth_max=max([int(c.get("levels") or 0) for c in cyc] or [0]),
                 reasons=dict(collections.Counter(str(c.get("close_reason")) for c in cyc)))
    return whole


def pair_counts(pairs: list) -> dict:
    """pairs: [(ctl_row, exit_row)] -> won / tied / lost by income per capital, and the decomposition."""
    import t354_short_ladder as S
    out = {"ipc": [0, 0, 0], "income": [0, 0, 0], "capital": [0, 0, 0], "n": len(pairs)}
    for c, e in pairs:
        for key, arm, ctl, better in (("ipc", e["ipc"], c["ipc"], 1), ("income", e["income"], c["income"], 1),
                                      ("capital", e["capital"], c["capital"], -1)):
            w = S.word(better * arm, better * ctl)
            out[key][("выиграла", "ничья", "проиграла").index(w)] += 1
    out["trades_ratio_median"] = (st.median([e["trades"] / c["trades"] for c, e in pairs if c["trades"]])
                                  if pairs else None)
    return out


def report(legs) -> str:
    import provenance
    from python_bridge.catalog import cardfile
    L = ["T-340 П.3-5: ВЫХОД НА m* ОДНОЙ ПОЛОВИНЫ ПРОТИВ ТОГО ЖЕ КОНФИГА БЕЗ ВЫХОДА НА ДРУГОЙ - ПАРНО, КОНФИГ К КОНФИГУ",
         provenance.stamp(profile="рецепт карточки пула T-274 (пад 0.30), чистый старт на судимой половине",
                          units={"ног": len(legs), "конфигов на ногу": N_PER_LEG},
                          window="A %s..%s, B %s..%s" % (HALF["a"] + HALF["b"]),
                          source="run_catalog/T340_HALVES_<SYM>; граница m* - scripts/t340_halves.py"), "",
         "Счёт - рука с выходом против своего контроля (выиграла / ничья / проиграла): по доходу на капитал копилки,",
         "затем отдельно по доходу и по капиталу (капитал меньше - выигрыш). Сделки - медиана отношения рука/контроль.", ""]
    res, skipped = {}, []
    for sym in legs:
        side = "buy" if any("_BUY_" in d for d in os.listdir(os.path.join(ROOT, "run_catalog"))
                            if d.startswith("T274_POOL_") and d.endswith("_%s_PAD0p30" % sym)) else "sell"
        pts = points_for(sym)
        levels = load_levels(sym)
        for direction in DIRECTIONS:
            pairs, fired, outside, unproven = [], 0, 0, 0
            cat = catalog(sym)
            if not os.path.isdir(cat):
                continue
            src = DIRECTIONS[direction][0]
            plan = {"%s__%s" % (p["card"].split(".")[0], direction): int(p[src]) for p in seeded_subset(pts, sym)}
            rec = levels.get(direction) or {}
            for f in sorted(os.listdir(cat)):
                if not f.endswith("__%s__ctl.json" % direction):
                    continue
                stem = f[:-len("__ctl.json")]
                if stem not in plan:                       # a card of an earlier plan: not this experiment
                    outside += 1
                    continue
                if rec.get(stem + "__exit") != plan[stem]:     # the exit arm was not computed at the planned level
                    unproven += 1
                    continue
                pe = os.path.join(cat, f.replace("__ctl.json", "__exit.json"))
                if not os.path.exists(pe):
                    continue
                c = card_row(cardfile.read_json(os.path.join(cat, f)), side)
                e = card_row(cardfile.read_json(pe), side)
                fired += int(e["depth_max"] < c["depth_max"])
                pairs.append((c, e))
            if not pairs:
                continue
            pc = pair_counts(pairs)
            pc["exit_shallower"] = fired
            res["%s|%s" % (sym, direction)] = pc
            if outside or unproven:
                skipped.append("%s %s: вне плана %d, уровень выхода не доказан %d" % (sym, direction, outside, unproven))
            L.append("  %-7s %-6s %-7s конфигов %2d | д/кап %2d / %2d / %2d | доход %2d / %2d / %2d | капитал %2d / %2d / %2d"
                     " | сделки x%.2f | корзина мельче контроля у %d" % (
                         sym, side, direction, pc["n"], *pc["ipc"], *pc["income"], *pc["capital"],
                         pc["trades_ratio_median"] or 0.0, fired))
    L.append("")
    if skipped:
        L += ["Карточки, НЕ вошедшие в счёт (не этот план или выход посчитан не на плановом уровне):"] + ["  " + x for x in skipped] + [""]
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1))
    return "\n".join(L) + "\n"


def self_test() -> int:
    pts = [{"card": "pool_%02d.json" % i, "side": "sell", "m_a": 3 + i % 5, "m_b": 4 + i % 4} for i in range(40)]
    pts.append({"card": "pool_x.json", "side": "sell", "m_a": None, "m_b": 5})
    s = seeded_subset(pts, "AUDCAD", 24)
    assert len(s) == 24 and all(p["m_a"] is not None for p in s) and s == seeded_subset(pts, "AUDCAD", 24)
    assert seeded_subset(pts, "AUDCAD", 24) != seeded_subset(pts, "NZDUSD", 24)       # the seed names the leg
    c = {"ipc": 0.10, "income": 100.0, "capital": 1000.0, "trades": 100}
    e1 = {"ipc": 0.12, "income": 90.0, "capital": 750.0, "trades": 110}                  # less income, less capital
    e2 = {"ipc": 0.05, "income": 80.0, "capital": 1600.0, "trades": 120}
    pc = pair_counts([(c, e1), (c, e2)])
    assert pc["ipc"] == [1, 0, 1] and pc["income"] == [0, 0, 2] and pc["capital"] == [1, 0, 1], pc
    assert abs(pc["trades_ratio_median"] - 1.15) < 1e-9
    assert DIRECTIONS["a_to_b"] == ("m_a", "b") and HALF["a"][1] == HALF["b"][0] == "2024-06-22"
    # --- the level guard: a card computed at an OLD level under an unchanged key is stale
    planned = {"pool_a__a_to_b__exit": 7, "pool_b__a_to_b__exit": 9, "pool_c__a_to_b__exit": 4}
    rec = {"pool_a__a_to_b__exit": 7, "pool_b__a_to_b__exit": 5}          # b was computed at 5; c has no record
    stale, adopt = reconcile(rec, planned, set(planned), {"pool_c__a_to_b__exit": 4})
    assert stale == ["pool_b__a_to_b__exit"] and adopt == {"pool_c__a_to_b__exit": 4}, (stale, adopt)
    stale, adopt = reconcile({}, planned, set(planned), None)               # no record and no old plan: unprovable
    assert sorted(stale) == sorted(planned) and adopt == {}, (stale, adopt)
    stale, adopt = reconcile({}, planned, set(planned), {"pool_c__a_to_b__exit": 6})     # the old plan had ANOTHER level
    assert "pool_c__a_to_b__exit" in stale and adopt == {}, (stale, adopt)
    assert reconcile({}, planned, set(), None) == ([], {})                   # no card: nothing to judge
    jobs = {"pool_x__a_to_b__ctl": {"close_basket_at_level_base_sell": 0},
            "pool_x__a_to_b__exit": {"close_basket_at_level_base_sell": 8}}
    assert planned_levels(jobs) == {"pool_x__a_to_b__exit": 8}, planned_levels(jobs)
    import tempfile
    d = tempfile.mkdtemp()
    io.open(os.path.join(d, "pool_b__a_to_b__exit.json"), "w", encoding="utf-8").write("{}")
    assert quarantine(d, ["pool_b__a_to_b__exit", "pool_absent__a_to_b__exit"]) == ["pool_b__a_to_b__exit"]
    assert not os.path.exists(os.path.join(d, "pool_b__a_to_b__exit.json"))
    assert len(os.listdir(os.path.join(d, "_stale"))) == 1, "the card is MOVED, never deleted"
    print("t340_halves_runs self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--legs", default=",".join(LEGS))
    ap.add_argument("--workers", type=int, default=16)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    legs = [s.strip().upper() for s in a.legs.split(",") if s.strip()]
    if a.plan:
        for sym in legs:
            pts = points_for(sym)
            for direction in DIRECTIONS:
                jobs, flags = jobs_for(sym, direction, pts)
                ms = sorted(v for k, cfg in jobs.items() if k.endswith("__exit") for kk, v in cfg.items()
                            if kk.startswith("close_basket_at_level_base_") and v)
                print("[T-340] %s %s: заданий %d, m* %s, флаги %s" % (sym, direction, len(jobs), ms, " ".join(flags)))
        return 0
    if a.mini or a.run:
        rc = run(legs, mini=a.mini, remote_max_workers=2 if a.mini else a.workers)
        if rc:
            return rc
    text = report(legs)
    io.open(OUT_TXT if not a.mini else OUT_TXT.replace(".txt", "_mini.txt"), "w", encoding="utf-8").write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
