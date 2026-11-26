# -*- coding: utf-8 -*-
"""Passport campaigns symbol by symbol: optimizer with --objective passport on
the 4-year window, then certify the catalog and promote the best passported
card into T215_CHAMPIONS. One symbol at a time - the farm holds ~12 four-year
FX workers, and a campaign already fans out to that width.

Born 05.09 night after EURUSD (49 passports of 100 trials in 40 min of farm)
showed the recipe works; the 12 symbols still without a passport are the
default list.

    python -X utf8 scripts/t215_passport_batch.py --dry            # the plan
    python -X utf8 scripts/detach_run.py --name t215_batch -- python -X utf8 -u scripts/t215_passport_batch.py
"""
import argparse
import glob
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
sys.path.insert(0, os.path.join(ROOT, "scripts"))

DEFAULT_SYMBOLS = ["AUDCAD", "AUDNZD", "CADCHF", "CADJPY", "EURCHF", "EURGBP", "GBPCHF",
                   "GBPJPY", "GBPUSD", "NZDUSD", "USDCAD", "USDCHF"]
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000
#: The least share of the requested window [DATE_FROM, want] the chosen local tape must
#: cover (T-503, 30.09). Without it a 74-day chunk was accepted and a 4-year passport
#: campaign would run on ~2.4 months; 0.95 still lets a tape a few days short pass
#: (AUDNZD ends 2026-07-13 against the wish 07-15).
MIN_TAPE_COVERAGE = 0.95


def resolve_date_to(symbol: str, want: str = DATE_TO, root: str = None) -> str:
    """The campaign window end this machine can actually serve: the longest
    LOCAL slice that COVERS [DATE_FROM, want] and has a quality report, capped
    at `want`.
    05.09: AUDNZD's local tape ends 2026-07-13; asking for 07-15 made the
    optimizer try a fetch, fail the data gate on every attempt and fall back to
    LOCAL computation of 100 four-year trials on the operator's box.

    21.09, ВТОРАЯ ПОЧИНКА, И ЭТО ТОТ ЖЕ КЛАСС ОШИБКИ. Первая версия искала
    ленту, начинающуюся РОВНО с DATE_FROM: glob "<SYM>_2022-06-01_*.parquet".
    У AUDUSD четырёхлетняя лента начинается 2022-01-01, то есть покрывает окно
    С ЗАПАСОМ, - и под маску не попадала вовсе. Попадали только короткие куски,
    крупнейший из которых кончается 2022-08-13, и функция отдавала окно в 74
    дня вместо четырёх лет. Молча: ни исключения, ни предупреждения, кампания
    просто посчитала бы не то.
    Правило теперь то же, что у самого кэша (tick_cache._find_covering_window):
    годится лента, у которой НАЧАЛО НЕ ПОЗЖЕ DATE_FROM, а конец максимален.
    Имя файла - <SYM>_<начало>_<конец>_<хеш>.parquet, и разбирать его надо по
    ОБЕИМ датам, а не по одной."""
    root = root or ROOT
    best = None
    for p in glob.glob(os.path.join(root, "tick_cache", "%s_*.parquet" % symbol)):
        if not os.path.exists(p + ".quality.json"):
            continue
        parts = os.path.basename(p).split("_")
        if len(parts) < 4:
            continue
        beg, end = parts[1], parts[2]
        if len(beg) != 10 or len(end) != 10:
            continue
        if beg > DATE_FROM:                 # не покрывает начало окна
            continue
        if best is None or end > best[0]:
            best = (end, os.path.basename(p))
    if best is None:
        return want
    # COVERAGE, NOT JUST THE START (T-503): the longest tape can still be a short chunk
    import datetime as _dt
    d = lambda x: _dt.date.fromisoformat(x)                          # noqa: E731
    span = (d(want) - d(DATE_FROM)).days
    got = (d(min(best[0], want)) - d(DATE_FROM)).days
    if span > 0 and got < MIN_TAPE_COVERAGE * span:
        raise SystemExit("[passport] %s: лучшая локальная лента %s покрывает %d дн из %d окна %s..%s "
                         "(%.0f%%, нужно >= %.0f%%) - кампания на ней была бы не той длины"
                         % (symbol, best[1], got, span, DATE_FROM, want, 100.0 * got / span,
                            100.0 * MIN_TAPE_COVERAGE))
    return min(best[0], want)


def catalog_name(symbol: str, seed: int) -> str:
    """One catalog per seed: the optimizer counts the cards already in the
    catalog as finished trials, so a second seed into the first catalog runs
    ZERO new trials (06.09: three campaigns exited in 8 min with nothing)."""
    return "T215_PASSPORT_%s" % symbol if seed == 42 else "T215_PASSPORT_%s_s%d" % (symbol, seed)


def campaign_argv(symbol: str, n_trials: int, seed: int, remote_workers: int) -> list:
    return [sys.executable, "-X", "utf8", "-u", "-m", "python_bridge.optimize_supervisor_config_fast",
            symbol, DATE_FROM, resolve_date_to(symbol), "--n-trials", str(n_trials), "--max-workers", "1",
            "--deposit", str(DEPOSIT), "--check-stop-out", "--truncate-at-stop-out",
            "--enable-swap", "--enable-commission", "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--objective", "passport", "--catalog-dir", "run_catalog/%s" % catalog_name(symbol, seed),
            "--seed", str(seed), "--remote-host", "worker@192.0.2.40", "--remote-repo-path", "/home/worker/setka",
            "--remote-python", "./venv/bin/python", "--remote-max-workers", str(remote_workers),
            "--remote-mem-per-worker-mb", "11000"]


FARM_BUDGET_GB = 140.0          # of 188 GB on the FARMNODE: sidecars, pool server and a second campaign keep the rest
PRIVATE_GB_DEFAULT = 4.7        # measured 06.09: 18 AUDNZD workers = 85 GB used (rss 9.9 GB counts shared mmap)
PRIVATE_GB_JPY = 12.0           # GBPJPY calibration p90 (n=30) - the JPY tick count is 2-3x
WORKERS_CAP = 30


def farm_used_gb(timeout: int = 20) -> float:
    """Memory the farm already holds (free -m, used column) - other campaigns run
    beside this one since 06.09 (GBPJPY at 8 x 11 GB while USDCHF ran). Unknown is
    NOT zero: an unreachable farm answers with a conservative 60 GB."""
    import subprocess
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "worker@192.0.2.40",
                            "free -m | sed -n 2p"], capture_output=True, text=True, timeout=timeout, errors="replace")
        parts = (r.stdout or "").split()
        return int(parts[2]) / 1024.0
    except Exception:                                    # noqa: BLE001
        return 60.0


def auto_workers(symbol: str, budget_gb: float = FARM_BUDGET_GB, running_gb: float = None) -> int:
    """Farm workers for ONE campaign of this symbol, by memory, not by cores
    (T-229 gap, 06.09: the operator saw 12 workers on 120 cores). A 4-year FX
    worker is memory-bound; the cap is what the budget minus what already runs
    can hold, never more than WORKERS_CAP and never fewer than 4."""
    price = PRIVATE_GB_JPY if symbol.upper().endswith("JPY") else PRIVATE_GB_DEFAULT
    if running_gb is None:
        running_gb = farm_used_gb()
    return max(4, min(WORKERS_CAP, int((budget_gb - running_gb) / price)))


def cards_in(symbol: str, seed: int = 42) -> int:
    return len([p for p in cardfile.card_paths(os.path.join(ROOT, "run_catalog", catalog_name(symbol, seed)))
                if not p.endswith(".cert.json")])


def run_symbol(symbol: str, n_trials: int, seed: int, remote_workers: int, runner=None, force: bool = False) -> dict:
    """One campaign, then certification and the champion update. `runner`
    (argv -> returncode) is injected by the self-test."""
    runner = runner or (lambda argv: subprocess.run(argv, cwd=ROOT).returncode)
    t0 = time.time()
    have = cards_in(symbol, seed)
    if have >= n_trials and not force:
        print("[batch] %s: в каталоге уже %d карточек - кампания пропущена" % (symbol, have), flush=True)
        rc = 0
    else:
        print("[batch] %s: старт кампании, %d испытаний (в каталоге %d)" % (symbol, n_trials, have), flush=True)
        rc = runner(campaign_argv(symbol, n_trials, seed, remote_workers))
        print("[batch] %s: кампания вышла с кодом %d за %.0f мин" % (symbol, rc, (time.time() - t0) / 60.0), flush=True)
    res = {"symbol": symbol, "rc": rc, "minutes": round((time.time() - t0) / 60.0, 1)}
    if cards_in(symbol, seed) == 0:
        print("[batch] %s: карточек нет - сертифицировать нечего" % symbol, flush=True)
        return res
    import t215_certify_catalog as cert
    import t215_champions_update as upd
    summary = cert.certify(catalog_name(symbol, seed), symbol, write=True, top=5)
    res.update(passed=summary["passed"], cards=summary["cards"],
               best=(summary["top"][0]["ratio"] if summary["top"] else None))
    if summary["passed"]:
        upd.upsert(ROOT, catalog_name(symbol, seed), symbol, top_k=5, write=True)
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbols", default=",".join(DEFAULT_SYMBOLS))
    ap.add_argument("--n-trials", type=int, default=100)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--remote-max-workers", default="auto",
                    help="число или auto: по символу из бюджета памяти фермы (06.09: 4-летний "
                         "FX-воркер занимает ~4.7 ГБ приватно, JPY-класс ~12 ГБ; 12 воркеров на "
                         "120 ядрах - недогруз)")
    ap.add_argument("--dry", action="store_true", help="напечатать план и выйти")
    ap.add_argument("--force", action="store_true", help="считать кампанию даже при полном каталоге (второй seed)")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T215_passport_batch.json"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    symbols = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]
    if a.dry:
        for s in symbols:
            print("%-7s карточек %3d  %s" % (s, cards_in(s, a.seed), " ".join(campaign_argv(s, a.n_trials, a.seed, (auto_workers(s) if str(a.remote_max_workers) == "auto" else int(a.remote_max_workers)))[5:12])))
        return 0
    results = []
    for s in symbols:
        try:
            w = auto_workers(s) if str(a.remote_max_workers) == "auto" else int(a.remote_max_workers)
            print("[batch] %s: воркеров на ферме %d (%s)" % (s, w, "по памяти" if str(a.remote_max_workers) == "auto" else "из командной строки"), flush=True)
            results.append(run_symbol(s, a.n_trials, a.seed, w, force=a.force))
        except SystemExit as e:  # a symbol with no passports must not stop the batch
            print("[batch] %s: %s" % (s, e), flush=True)
            results.append({"symbol": s, "rc": -1, "error": str(e)})
        io.open(a.out, "w", encoding="utf-8").write(json.dumps(results, ensure_ascii=False, indent=1))
    print("[batch] ИТОГ: " + "; ".join("%s %s/%s best %s" % (r["symbol"], r.get("passed", "-"), r.get("cards", "-"),
                                                          ("%.2f" % r["best"]) if r.get("best") else "-")
                                      for r in results), flush=True)
    return 0 if all(r.get("rc") == 0 for r in results) else 3


def self_test() -> int:
    """The runner is a fake: it writes one certified card into the catalog, and
    the batch must count it, certify it and promote it."""
    import tempfile
    import champion_judge as cj
    import t215_certify_catalog as cert
    global ROOT
    with tempfile.TemporaryDirectory(prefix="t215_batch_") as tmp:
        old_root, old_cert, old_cj_root, old_judge = ROOT, cj.CERT_DIR, cj.ROOT, cj.judge_card
        cert_root = cert.ROOT
        ROOT = tmp
        cert.ROOT = tmp
        cj.ROOT = tmp
        cj.CERT_DIR = os.path.join(tmp, "run_catalog", "CHAMPION_CERTS")
        os.makedirs(os.path.join(tmp, "docs", "reports"))
        cj.judge_card = lambda card, symbol, profile="lab-4y", card_ref="": {"passed": True, "criteria": {}}
        try:
            def fake_runner(argv):
                sym = argv[6]
                cat = os.path.join(tmp, argv[argv.index("--catalog-dir") + 1])
                os.makedirs(cat, exist_ok=True)
                io.open(os.path.join(cat, "%s_NA_NA_NA_BS_deadbeef.json" % sym), "w", encoding="utf-8").write(json.dumps(
                    {"run_id": "deadbeef", "config": {}, "test_runs": [{"metrics": {
                        "net_profit_liquidation": 100.0, "equity_max_drawdown": -40.0, "trades": 7}}]}))
                return 0
            r = run_symbol("AUDCAD", 1, 42, 2, runner=fake_runner)
            assert r["rc"] == 0 and r["passed"] == 1 and abs(r["best"] - 2.5) < 1e-9, r
            lst = json.load(io.open(os.path.join(tmp, "run_catalog", "T215_CHAMPIONS", "champions.json"), encoding="utf-8"))
            assert lst[0]["symbol"] == "AUDCAD" and lst[0]["run_id"] == "deadbeef", lst
            r2 = run_symbol("AUDCAD", 1, 42, 2, runner=lambda argv: 99)   # already has 1 card: campaign skipped
            assert r2["rc"] == 0, r2
            r3 = run_symbol("AUDCAD", 1, 7, 2, runner=fake_runner)   # second seed: its OWN catalog, no skip
            assert r3["rc"] == 0 and r3["passed"] == 1, r3
            assert catalog_name("AUDCAD", 7) == "T215_PASSPORT_AUDCAD_s7" and catalog_name("AUDCAD", 42) == "T215_PASSPORT_AUDCAD"
            # the window end follows the LOCAL tape: a slice ending 07-13 with a
            # quality report wins over the wish 07-15; a slice without a report
            # does not count; no slice at all -> the wish, and the gate decides
            tc = os.path.join(tmp, "tick_cache")
            os.makedirs(tc)
            io.open(os.path.join(tc, "AUDNZD_2022-06-01_2026-07-13_abc.parquet"), "w").write("")
            io.open(os.path.join(tc, "AUDNZD_2022-06-01_2026-07-13_abc.parquet.quality.json"), "w").write("{}")
            io.open(os.path.join(tc, "AUDNZD_2022-06-01_2026-07-28_def.parquet"), "w").write("")
            assert resolve_date_to("AUDNZD", root=tmp) == "2026-07-13"
            io.open(os.path.join(tc, "EURGBP_2022-06-01_2026-07-28_x.parquet"), "w").write("")
            io.open(os.path.join(tc, "EURGBP_2022-06-01_2026-07-28_x.parquet.quality.json"), "w").write("{}")
            assert resolve_date_to("EURGBP", root=tmp) == "2026-07-15"
            assert resolve_date_to("XXXYYY", root=tmp) == "2026-07-15"
            # ЛЕНТА, НАЧИНАЮЩАЯСЯ РАНЬШЕ ОКНА, ГОДИТСЯ (21.09): у AUDUSD она
            # начинается 2022-01-01 и покрывает окно с запасом. Первая версия
            # искала имя, начинающееся ровно с DATE_FROM, и молча отдавала
            # окно в 74 дня по короткому куску.
            io.open(os.path.join(tc, "AUDUSD_2022-01-01_2026-07-28_w.parquet"), "w").write("")
            io.open(os.path.join(tc, "AUDUSD_2022-01-01_2026-07-28_w.parquet.quality.json"), "w").write("{}")
            io.open(os.path.join(tc, "AUDUSD_2022-06-01_2022-08-13_s.parquet"), "w").write("")
            io.open(os.path.join(tc, "AUDUSD_2022-06-01_2022-08-13_s.parquet.quality.json"), "w").write("{}")
            assert resolve_date_to("AUDUSD", root=tmp) == "2026-07-15",                 resolve_date_to("AUDUSD", root=tmp)
            # а лента, начинающаяся ПОЗЖЕ окна, не годится и не выбирается
            io.open(os.path.join(tc, "ZZZWWW_2023-01-01_2026-07-28_l.parquet"), "w").write("")
            io.open(os.path.join(tc, "ZZZWWW_2023-01-01_2026-07-28_l.parquet.quality.json"), "w").write("{}")
            assert resolve_date_to("ZZZWWW", root=tmp) == "2026-07-15"
        finally:
            ROOT = old_root
            cert.ROOT = cert_root
            cj.CERT_DIR, cj.ROOT, cj.judge_card = old_cert, old_cj_root, old_judge
    print("самопроверка t215_passport_batch: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
