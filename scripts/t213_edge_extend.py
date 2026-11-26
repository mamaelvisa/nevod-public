# -*- coding: utf-8 -*-
"""T-213 п.3: stretch the window to the end of the tape and see which terminal
baskets resolve.

WHAT THE EDGE LOOKS LIKE. On the 2022-06-01..2026-07-15 window the control of
every free-side sweep ends with an open basket (docs/reports/terminal_baskets.txt):
eight of fifteen are 1150-1500 days old - a side dead since 2022, no cut
will resolve them - but four are young: EURGBP 106 days, EURUSD 65, GBPCHF
44, EURCAD 12. Those are genuine censoring, and the tape on the farm runs
past 07-15 for some symbols (to 07-28). Thirteen more days is a cheap,
honest test of "does the young basket close if the window is longer" -
and of how much the liquidation extreme moves when it does.

WHAT RUNS. The fifteen champions (nominal - no passport, T-215; this study
judges the WINDOW, not the champion) at deposit 100 000, one batch, with
date_to at the tape end; the dispatcher clamps per symbol, so a symbol whose
farm tape stops at 07-15 simply reproduces its 07-15 card and reports
"нет запаса ленты".

Usage:
    python -X utf8 scripts/t213_edge_extend.py                # run all 15
    python -X utf8 scripts/t213_edge_extend.py --report       # 07-15 vs tape end
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge.study import dispatch_multi_symbol, study_exit   # noqa: E402
from python_bridge.fleet_policy import mem_per_worker_for   # noqa: E402  (T-212)

DATE_FROM, DATE_TO_SHORT, DATE_TO_LONG = "2022-06-01", "2026-07-15", "2026-08-09"
DEPOSIT = 100_000
STUDY = "t213_edge"
ALL_SYMBOLS = "EURGBP,EURUSD,EURCHF,GBPCHF,GBPUSD,USDCAD,USDCHF,AUDCAD,NZDUSD,EURCAD,CADJPY,GBPJPY,AUDNZD,CADCHF,NZDCAD"


def _flags(deposit: int) -> list:
    return ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
            "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(deposit), "--grace-period-days", "21"]


def catalog_dir(deposit: int) -> str:
    return os.path.join(ROOT, "run_catalog", "T213_EDGE_d%d" % deposit)


def champion_cfg(symbol: str) -> dict:
    rows = json.load(io.open(os.path.join(ROOT, "run_catalog", "T187_CHAMPIONS", "champions.json"),
                             encoding="utf-8"))
    r = [x for x in rows if x["catalog"] == "V9_%s_CONS" % symbol][0]
    p = [p for p in glob.glob(os.path.join(ROOT, "run_catalog", r["catalog"], "*.json"))
         if r["run_id"][:8] in os.path.basename(p) and not p.endswith(".cert.json")][0]
    cfg = json.load(io.open(p, encoding="utf-8"))["config"]
    return {k: v for k, v in cfg.items() if k != "symbol"}


def run(symbols: list, deposit: int, slots: int) -> int:
    jobs = {"%s__long" % s: (s, champion_cfg(s)) for s in symbols}
    cat = catalog_dir(deposit)
    lock = os.path.join(ROOT, "logs", "t213_edge.lock")
    try:
        os.makedirs(lock)
    except FileExistsError:
        print("[t213] замок %s занят - другой экземпляр уже идёт, выхожу" % lock, flush=True)
        return 0
    print("[t213] %d символов до конца ленты (запрошено %s), депозит %d, слотов %d -> %s"
          % (len(jobs), DATE_TO_LONG, deposit, slots, cat), flush=True)
    print("[t213] чемпионы номинальные (паспорт 0 из 15) - судится ОКНО, не чемпион", flush=True)
    try:
        res, fail = dispatch_multi_symbol(
            STUDY, jobs, DATE_FROM, DATE_TO_LONG, _flags(deposit), cat,
            remote_max_workers=slots,
            mem_per_worker_mb=max(mem_per_worker_for(s, DATE_FROM, DATE_TO_SHORT) for s in symbols),
            job_timeout=10800, allow_local_fallback=False)
    finally:
        try:
            os.rmdir(lock)
        except OSError:
            pass
    return study_exit(STUDY, res, fail)


def _short_control(symbol: str):
    """The 07-15 control card of the free-side sweep at 100 000 (or any deposit)."""
    from edge_columns import card_cycles
    for d in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T4_SIDELOT_%s*" % symbol)),
                    key=lambda d: (0 if "d100000" in d else 1, d)):
        p = os.path.join(d, "control.json")
        if os.path.exists(p):
            card = json.load(io.open(p, encoding="utf-8"))
            return card, (card.get("payload") or {}).get("metrics") or {}, card_cycles(card)
    return None, {}, []


def report(deposit: int) -> None:
    from edge_columns import card_cycles, edge_metrics
    cat = catalog_dir(deposit)
    print("КРАЙ ОКНА, ДОТЯНУТЫЙ ДО КОНЦА ЛЕНТЫ (T-213 п.3): депозит %d, чемпионы номинальные" % deposit)
    print()
    print("%-7s %-11s %10s %9s %6s | %-11s %10s %9s %6s  %s" % (
        "символ", "окно 07-15", "ликвид.", "терминал", "возр", "окно длин.", "ликвид.", "терминал", "возр", "что стало с корзиной"))
    resolved = 0; n = 0
    for p in sorted(glob.glob(os.path.join(cat, "*__long.json"))):
        sym = os.path.basename(p).split("__")[0]
        card = json.load(io.open(p, encoding="utf-8"))
        m = (card.get("payload") or {}).get("metrics") or {}
        cyc = card_cycles(card)
        w = card.get("window") or [DATE_FROM, DATE_TO_LONG]
        to_long = str(w[1])[:10]
        e_long = edge_metrics(m, cyc, to_long)
        _, m_s, cyc_s = _short_control(sym)
        e_s = edge_metrics(m_s, cyc_s, DATE_TO_SHORT) if m_s else None
        if e_s is None:
            print("%-7s нет контроля 07-15 для сравнения" % sym)
            continue
        n += 1
        if to_long <= DATE_TO_SHORT:
            what = "нет запаса ленты на ферме"
        elif e_s["age_days"] and (e_long["age_days"] is None or e_long["age_days"] < e_s["age_days"]):
            what = "корзина ЗАКРЫЛАСЬ (или сменилась моложе)"; resolved += 1
        else:
            what = "висит дальше"
        print("%-7s %-11s %10.0f %9.0f %6s | %-11s %10.0f %9.0f %6s  %s" % (
            sym, DATE_TO_SHORT, e_s["liquidation"], e_s["terminal"], e_s["age_days"] if e_s["age_days"] is not None else "-",
            to_long, e_long["liquidation"], e_long["terminal"], e_long["age_days"] if e_long["age_days"] is not None else "-", what))
    print()
    print("Символов %d, корзина разрешилась у %d." % (n, resolved))
    print("ЧИТАТЬ ТАК: молодые корзины (EURGBP 106 дн, EURUSD 65, GBPCHF 44, EURCAD 12 на 07-15)")
    print("- настоящая цензура среза; 1150-1500 дн - мёртвая сторона, её не разрешит никакое окно.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=ALL_SYMBOLS)
    ap.add_argument("--deposit", type=int, default=DEPOSIT)
    ap.add_argument("--slots", type=int, default=10)
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.report:
        report(a.deposit)
        return 0
    return run([s for s in a.symbols.split(",") if s], a.deposit, a.slots)


if __name__ == "__main__":
    sys.exit(main())
