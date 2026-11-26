# -*- coding: utf-8 -*-
"""T-214: re-select the champions on the FOUR-YEAR window, count the survivors.

WHY. Every one of the 15 V9 champions was picked on the same five months
(2025-01-02..2025-06) by consistent_income; on 2022-06..2026-07 eight of
them carry a basket open 1150-1500 days - a side dead since 2022 that the
selection window never saw. The passport (T-215) refuses all 15. The
question is not "which config is best" but "does ANY top candidate of the
same catalogs survive four years with a passport" - and if some do, how far
down the 2025 ranking they sit and what differs in their geometry.

WHAT RUNS. Candidates = the top-10 of each catalog as ranked by the real
objective (run_catalog/T187_CHAMPIONS/champions.json carries them, rank 1
is the champion). Each runs on 2022-06-01..2026-07-15 (clamped to the
tape per symbol) at one deposit for all - income and floor do not depend on
it unless a stop-out fires, and 90 000 is three floors of the deepest
champion. One dispatch_multi_symbol batch, 9000 MB per worker (T-212),
14 slots: 150 jobs, about three farm hours.

WHAT IS JUDGED. Every result card is judged by the passport (champion_judge
.judge_card with the candidate's config injected from the manifest), and
against the rank-1 champion in both window-edge extremes (verdict_table).
The report prints per symbol: passports issued, the best survivor by
liquidation income/floor, and the geometry that differs from the champion
(steps, mult starts, side lots, caps).

PREDICTION, written before the run (05.09): no_dead_side (basket <= 180
days) will refuse the majority; survivors, if any, will be few (0-2 per
symbol) and will sit BELOW rank 3 of the 2025 ranking - the 2025 objective
rewarded the aggressive mult start that hangs in 2022.

Usage:
    python -X utf8 scripts/t214_reselect.py --mini            # EURGBP, top-3
    python -X utf8 scripts/t214_reselect.py --verify --mini
    python -X utf8 scripts/t214_reselect.py                   # all 15, top-10
    python -X utf8 scripts/t214_reselect.py --report
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge.study import dispatch_multi_symbol, study_exit   # noqa: E402
from python_bridge.fleet_policy import mem_per_worker_for   # noqa: E402  (T-212)

DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90_000
STUDY = "t214_reselect"
ALL_SYMBOLS = "EURGBP,EURUSD,EURCHF,GBPCHF,GBPUSD,USDCAD,USDCHF,AUDCAD,NZDUSD,EURCAD,CADJPY,GBPJPY,AUDNZD,CADCHF,NZDCAD"
GEOMETRY = ("grid_step_base_pips_buy", "grid_step_base_pips_sell", "mult_start_base_buy",
            "mult_start_base_sell", "lots_base_buy", "lots_base_sell", "multi_lots_factor_base_buy",
            "multi_lots_factor_base_sell", "take_proffit_base_pips_buy", "take_proffit_base_pips_sell",
            "max_open_orders_base_buy", "max_open_orders_base_sell")


def _flags(deposit: int) -> list:
    return ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
            "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(deposit), "--grace-period-days", "21"]


def catalog_dir(deposit: int) -> str:
    return os.path.join(ROOT, "run_catalog", "T214_RESELECT_d%d" % deposit)


def manifest_path(deposit: int) -> str:
    return os.path.join(catalog_dir(deposit), "manifest.json")


def champions_top() -> dict:
    """symbol -> ordered list of (rank, run_id8, score) from champions.json."""
    rows = json.load(io.open(os.path.join(ROOT, "run_catalog", "T187_CHAMPIONS", "champions.json"),
                             encoding="utf-8"))
    out = {}
    for r in rows:
        cat = r.get("catalog", "")
        if not (cat.startswith("V9_") and cat.endswith("_CONS")):
            continue
        top = r.get("top") or []
        if isinstance(top, str):
            try:
                top = json.loads(top.replace("'", '"'))
            except ValueError:
                top = []
        lst = [(int(x.get("rank", i + 1)), str(x.get("run_id"))[:8], x.get("score")) for i, x in enumerate(top)]
        if not lst:
            lst = [(1, str(r["run_id"])[:8], r.get("score"))]
        out[cat[3:-5]] = sorted(lst)
    return out


def card_for(symbol: str, run_id8: str) -> str:
    hits = [p for p in cardfile.card_paths(os.path.join(ROOT, "run_catalog", "V9_%s_CONS" % symbol))
            if run_id8 in os.path.basename(p) and not p.endswith(".cert.json")]
    return hits[0] if hits else ""


def load_candidates(path: str) -> dict:
    """Alternative candidate lists: {"SYM": [[rank, run_id8, score], ...]} -
    e.g. the passport-friendly pick of scripts/t215_proxy_pick.py instead of
    the 2025 top-10."""
    raw = json.load(io.open(path, encoding="utf-8"))
    return {sym: sorted((int(r[0]), str(r[1])[:8], r[2]) for r in lst) for sym, lst in raw.items()}


def build_jobs(symbols: list, top_k: int, candidates: str = "") -> tuple:
    tops = load_candidates(candidates) if candidates else champions_top()
    tag = "p" if candidates else "r"
    jobs, manifest = {}, {}
    for sym in symbols:
        for rank, rid, score in tops.get(sym, [])[:top_k]:
            path = card_for(sym, rid)
            if not path:
                print("[t214] %s ранг %d: карточки %s нет" % (sym, rank, rid), flush=True)
                continue
            cfg = cardfile.read_json(path)["config"]
            cfg = {k: v for k, v in cfg.items() if k != "symbol"}
            key = "%s__%s%02d_%s" % (sym, tag, rank, rid)
            jobs[key] = (sym, cfg)
            manifest[key] = {"symbol": sym, "rank": rank, "run_id": rid, "score": score,
                             "source": os.path.relpath(path, ROOT), "config": cfg,
                             "is_champion": (not candidates) and rank == 1}
        if candidates:
            # the champion-2025 rides along as the control of the paired verdict
            champ = champions_top().get(sym, [])[:1]
            for rank, rid, score in champ:
                path = card_for(sym, rid)
                if not path:
                    continue
                cfg = cardfile.read_json(path)["config"]
                cfg = {k: v for k, v in cfg.items() if k != "symbol"}
                key = "%s__r%02d_%s" % (sym, rank, rid)
                jobs[key] = (sym, cfg)
                manifest[key] = {"symbol": sym, "rank": 0, "run_id": rid, "score": score,
                                 "source": os.path.relpath(path, ROOT), "config": cfg, "is_champion": True}
    return jobs, manifest


def run(symbols: list, top_k: int, deposit: int, slots: int, candidates: str = "") -> int:
    jobs, manifest = build_jobs(symbols, top_k, candidates)
    cat = catalog_dir(deposit)
    os.makedirs(cat, exist_ok=True)
    old = {}
    if os.path.exists(manifest_path(deposit)):
        old = json.load(io.open(manifest_path(deposit), encoding="utf-8"))
    old.update(manifest)
    io.open(manifest_path(deposit), "w", encoding="utf-8").write(json.dumps(old, ensure_ascii=False, indent=1))
    lock = os.path.join(ROOT, "logs", "t214_reselect.lock")
    try:
        os.makedirs(lock)
    except FileExistsError:
        print("[t214] замок %s занят - другой экземпляр уже идёт, выхожу" % lock, flush=True)
        return 0
    print("[t214] %d символов, %d кандидатов, слотов %d, депозит %d -> %s"
          % (len(symbols), len(jobs), slots, deposit, cat), flush=True)
    try:
        res, fail = dispatch_multi_symbol(
            STUDY, jobs, DATE_FROM, DATE_TO, _flags(deposit), cat,
            remote_max_workers=slots,
            mem_per_worker_mb=max(mem_per_worker_for(s, DATE_FROM, DATE_TO) for s in symbols),
            job_timeout=10800, allow_local_fallback=False)
    finally:
        try:
            os.rmdir(lock)
        except OSError:
            pass
    return study_exit(STUDY, res, fail)


def _load_cards(deposit: int) -> dict:
    from edge_columns import card_cycles
    cards = {}
    for p in cardfile.card_paths(catalog_dir(deposit)):
        if os.path.basename(p) == "manifest.json":
            continue
        try:
            d = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        m = (d.get("payload") or {}).get("metrics") or {}
        if m:
            cards[os.path.basename(p)[:-5]] = (d, m, card_cycles(d))
    return cards


def verify(deposit: int, symbols: list, top_k: int, candidates: str = "") -> int:
    """The mini-run's judge: every expected card exists, carries cycles, and
    the passport judge can read it with the injected config."""
    from champion_judge import judge_card
    jobs, manifest = build_jobs(symbols, top_k, candidates)
    cards = _load_cards(deposit)
    missing = sorted(set(jobs) - set(cards))
    if missing:
        print("[verify] ОТКАЗ: нет карточек у %d из %d: %s" % (len(missing), len(jobs), ", ".join(missing[:5])))
        return 1
    bad = 0
    for key in jobs:
        d, m, cyc = cards[key]
        if not cyc:
            print("[verify] ОТКАЗ: %s без циклов" % key)
            bad += 1
            continue
        d["config"] = manifest[key]["config"]
        cert = judge_card(d, manifest[key]["symbol"], card_ref=key)
        print("[verify] %-28s циклов %5d  паспорт %s"
              % (key, len(cyc), "ВЫДАН" if cert["passed"] else "отказ: " + ", ".join(cert["hard_fail"])))
    if bad:
        return 1
    print("[verify] ok: карточки на месте, судья читает их")
    return 0


def report(deposit: int) -> None:
    from champion_judge import judge_card
    from verdict_table import render
    from edge_columns import edge_metrics
    manifest = json.load(io.open(manifest_path(deposit), encoding="utf-8"))
    cards = _load_cards(deposit)
    if not cards:
        print("карточек нет: %s" % catalog_dir(deposit))
        return
    by_sym = {}
    for key, (d, m, cyc) in cards.items():
        info = manifest.get(key)
        if not info:
            continue
        by_sym.setdefault(info["symbol"], []).append((key, info, d, m, cyc))
    print("ПЕРЕОТБОР ЧЕМПИОНОВ НА %s..%s, депозит %d (T-214)" % (DATE_FROM, DATE_TO, deposit))
    print()
    total_surv = 0
    summary = []
    for sym in sorted(by_sym):
        rows = sorted(by_sym[sym], key=lambda r: r[1]["rank"])
        champ = [r for r in rows if r[1].get("is_champion")] or [r for r in rows if r[1]["rank"] == 1]
        ctrl_key = champ[0][0] if champ else rows[0][0]
        table = [("control" if k == ctrl_key else k.split("__", 1)[1], m, cyc)
                 for k, info, d, m, cyc in rows]
        print(render(table, DATE_TO, deposit,
                     title="=== %s: %d кандидатов, контроль = чемпион-2025 (ранг 1)" % (sym, len(rows))), end="")
        surv = []
        for k, info, d, m, cyc in rows:
            d["config"] = info["config"]
            cert = judge_card(d, sym, card_ref=k)
            e = edge_metrics(m, cyc, DATE_TO)
            fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
            tag = "ПАСПОРТ" if cert["passed"] else "отказ: " + ", ".join(cert["hard_fail"])
            print("  ранг %2d %s  доход/пол %+.3f  закрытый/пол %+.3f  возраст корзины %s  %s"
                  % (info["rank"], info["run_id"], e["liquidation"] / fl, e["closed"] / fl,
                     "-" if e["age_days"] is None else e["age_days"], tag))
            if cert["passed"]:
                surv.append((e["liquidation"] / fl, info, cert))
        total_surv += len(surv)
        if surv:
            best = max(surv, key=lambda s: s[0])
            champ_cfg = champ[0][1]["config"] if champ else {}
            diff = {g: (champ_cfg.get(g), best[1]["config"].get(g)) for g in GEOMETRY
                    if champ_cfg.get(g) != best[1]["config"].get(g)}
            print("  ВЫЖИЛО %d; лучший с паспортом - ранг %d (%s), доход/пол %+.3f; отличия от чемпиона: %s"
                  % (len(surv), best[1]["rank"], best[1]["run_id"], best[0],
                     ", ".join("%s %s->%s" % (g[:24], a, b) for g, (a, b) in diff.items()) or "нет"))
        else:
            print("  ВЫЖИЛО 0 из %d" % len(rows))
        summary.append((sym, len(rows), len(surv)))
        print()
    print("ИТОГ: символов %d, кандидатов %d, с паспортом %d." % (len(summary), sum(s[1] for s in summary), total_surv))
    print("  " + ", ".join("%s %d/%d" % s for s in summary))
    print("ЧИТАТЬ ТАК: предсказание до прогона - выживших 0-2 на символ и ниже ранга 3;")
    print("паспорт режет по no_dead_side (корзина <= 180 дн), окну и монстру; вердикт")
    print("против чемпиона-2025 парный, в обеих крайностях среза.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=ALL_SYMBOLS)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--deposit", type=int, default=DEPOSIT)
    ap.add_argument("--slots", type=int, default=14)
    ap.add_argument("--mini", action="store_true", help="EURGBP, top-3")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--candidates", default="",
                    help="JSON {SYM: [[rank, run_id, score], ...]} вместо top-10 champions.json (напр. t215_proxy_pick)")
    a = ap.parse_args()
    symbols = ["EURGBP"] if a.mini else [s for s in a.symbols.split(",") if s]
    top_k = 3 if a.mini else a.top
    if a.report:
        report(a.deposit)
        return 0
    if a.verify:
        return verify(a.deposit, symbols, top_k, a.candidates)
    return run(symbols, top_k, a.deposit, a.slots, a.candidates)


if __name__ == "__main__":
    sys.exit(main())
