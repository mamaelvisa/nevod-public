# -*- coding: utf-8 -*-
"""T-211: can a SHALLOW grid (cap 1-4 knees) skim income in the WORKING regime?

THE OPERATOR'S QUESTION (04.09 night). Most cycles are 1-3 order grids; can
we take their profit and cut everything that goes below a threshold - pick a
step, pick a take - and trade aggressively without ever diving deep?

WHAT IS ALREADY MEASURED, and why this sweep is still needed. In the
no-brakes (kamikaze) regime the answer is measured and negative: cap 1 has
0.1 percent ruin and EV -4.6 percent, cap 3 ruins 92 percent of epochs at
EV -31.9, and at deposits >= 1000 caps 1-3 stop ruining and stop earning
(EV -0.1 .. -1.3 percent over four years). No cell of the deposit x mult x
cap field passed the judge. But every one of those numbers is WITHOUT the
brakes - no ADX gate, no pauses, no mult schedule. In the working regime a
cap of 1-4 knees against the champion on the same window has never been
run: the champions carry max_open_orders 15/15, so the cap never bit.

PREDICTION, WRITTEN BEFORE THE RUN. Deep baskets (7+ knees) are 10 percent
of cycles and 60 percent of the money. A cap of 1-4 removes them, so income
falls by roughly 60 percent while the floor falls less (the shallow ladder's
stop is closer and fires more often), and the paired count against the
champion LOSES. If a capped cell wins income/floor paired on the same window
with the floor genuinely lower, that is the loophole; if not, the question
is closed in the regime that is actually traded.

THE FIELD ("do not skimp on axes" - the operator):
  cap   in {1, 2, 3, 4}          max_open_orders_base_buy/sell
  step  in {0.7, 1.0, 1.5, 2.0}  grid_step_base_pips_* scaled and rounded
  tp    in {0.7, 1.0, 1.5}       take_proffit_base_pips_* scaled and rounded
plus the untouched champion as control: 49 jobs per symbol, one dispatcher,
24 farm slots - about a quarter of an hour per symbol.

THE GATE THAT MAKES THE MINI-RUN A JUDGE, NOT A COMPLETION. `--mini` submits
control + cap1 only; `--verify` reads the cards back and demands that every
capped arm's deepest cycle is <= its cap. A run that finishes with a copy of
the control is the failure the mini-run rule exists to catch, so verify
exits non-zero and the chained full run does not start.

Usage:
    python -X utf8 scripts/t211_skim_sweep.py --symbol EURGBP --deposit 30000 --mini
    python -X utf8 scripts/t211_skim_sweep.py --symbol EURGBP --deposit 30000 --verify
    python -X utf8 scripts/t211_skim_sweep.py --symbol EURGBP --deposit 30000
    python -X utf8 scripts/t211_skim_sweep.py --symbol EURGBP --deposit 30000 --report
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.study import dispatch_configs, dispatch_multi_symbol, study_exit   # noqa: E402
from python_bridge.fleet_policy import mem_per_worker_for   # noqa: E402  (T-212)

DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
# Cap 1 is NOT in the field: the real EA's OnInit demands mult_start > 1 and
# the engine demands mult_start <= max_open_orders, so with one order no
# value satisfies both - a single-order "grid" is unrunnable in this bot, and
# the one-order answer stays the kamikaze one (EV -4.6 percent, T-199).
CAPS = (2, 3, 4)
STEPS = (0.7, 1.0, 1.5, 2.0)
TPS = (0.7, 1.0, 1.5)


def _flags(deposit: int) -> list:
    return ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
            "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(deposit), "--grace-period-days", "21"]


def _champion_card(symbol: str) -> str:
    """The effective champion: T215_CHAMPIONS (passported) first, T187 (nominal)
    otherwise - one resolver for every driver (scripts/champions.py, 05.09).
    T-215: a nominal champion runs only with --uncertified, and says so."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from champions import champion_card, describe
    from champion_judge import require_cert
    path = champion_card(symbol)
    print("[champions] " + describe(symbol), flush=True)
    require_cert(path, allow_uncertified="--uncertified" in sys.argv)
    return path


def arm_name(cap: int, step: float, tp: float) -> str:
    return "cap%d_s%g_tp%g" % (cap, step, tp)


# Parameters that name a KNEE INDEX. The engine mirrors the real EA's OnInit
# validation: with max_open_orders = k every one of these must be 0 (off) or
# <= k, otherwise the config is refused before the first tick - the first
# field (05.09) lost all 48 capped arms in one second that way. A knee the
# cap makes unreachable has no effect, so 0 is the SAME strategy, not a new
# one; the champion's values are kept wherever they fit under the cap.
KNEE_INDEX_KEYS = ("mult_start_base_%s", "mult_stop_base_%s",
                   "multi_lots_level2_start_base_%s", "multi_lots_level3_base_%s",
                   "grid_level_base_%s", "grid_level2_start_base_%s", "grid_level3_base_%s",
                   "take_proffit_level1_base_%s", "take_proffit_level2_base_%s",
                   "take_proffit_level3_base_%s", "close_basket_at_level_base_%s")


def make_arm(base: dict, cap: int, step: float, tp: float) -> dict:
    c = dict(base)
    for side in ("buy", "sell"):
        c["max_open_orders_base_%s" % side] = int(cap)
        c["grid_step_base_pips_%s" % side] = max(1, int(round(base["grid_step_base_pips_%s" % side] * step)))
        c["take_proffit_base_pips_%s" % side] = max(1, int(round(base["take_proffit_base_pips_%s" % side] * tp)))
        for pat in KNEE_INDEX_KEYS:
            k = pat % side
            v = base.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > cap:
                c[k] = 0
        # mult_start cannot be 0 (OnInit rejects 0 and 1). When the champion's
        # multiplier starts beyond the cap, every order under the cap carries
        # the base lot - so "start at 2, multiply by 1.0" is the identical
        # ladder in a form the validator accepts, not a new strategy.
        if base["mult_start_base_%s" % side] > cap:
            c["mult_start_base_%s" % side] = 2
            c["multi_lots_factor_base_%s" % side] = 1.0
    return c


def jobs_for(symbol: str, mini: bool) -> dict:
    # КАРТОЧКА ЧЕМПИОНА ЧИТАЕТСЯ ЧЕРЕЗ cardfile, А НЕ json.load (18.09). Карточки сжаты
    # с 06.09 (T-231), и плоское чтение падает на распаковке - драйвер был сломан
    # двенадцать дней и молчал об этом до первого запуска.
    from python_bridge.catalog import cardfile
    base = cardfile.read_json(_champion_card(symbol))["config"]
    base = {k: v for k, v in base.items() if k != "symbol"}
    # pad:ok - ОБЕ РУКИ В ОДНОМ МИРЕ ИЗДЕРЖЕК, И ЭТО ПРОВЕРЕНО, А НЕ ОБЪЯВЛЕНО (T-335,
    # 18.09). Контроль здесь НЕ профильная карточка, а та же самая карточка чемпиона,
    # поданная отдельным заданием в этом же пакете: один источник конфига, одни флаги
    # (_flags), один spread_pad_pips. У карточек всех действующих чемпионов он 0.0 по
    # построению кампании - значит капнутые руки судятся против контроля внутри
    # бесплатного мира, а не против чужих денег из платного.
    # ПОЧЕМУ ПЕРЕПРОГОН В ПЛАТНОМ МИРЕ ВЕРДИКТ НЕ ПЕРЕВЕРНЁТ, И ЭТО ЧИСЛА, А НЕ НАДЕЖДА.
    # В run_catalog/T211_SKIM_MULTI_d90000 лежит всё поле: 4 символа x 36 капнутых рук,
    # ПОЛОЖИТЕЛЬНЫХ РУК НОЛЬ из 144, а контроль плюсовой у всех четырёх - EURCHF 541
    # против лучшей руки -314, EURGBP 9725 против -454, EURUSD 6456 против -208,
    # GBPCHF 2842 против -667. Разрыв здесь по ЗНАКУ, а пад двигает доход на единицы
    # процентов: T-335.2 намерил от -2% до +8% на пяти ногах.
    # НАПРАВЛЕНИЕ ПЕРЕКОСА НАЗВАНО ЧЕСТНО: бесплатная лента подыгрывает оборотистой
    # руке, а оборотистая здесь - КОНТРОЛЬ (циклов 322-814 против 26-242 у капнутых),
    # то есть перекос работает ПРОТИВ выигравшего вердикта, а не за него. Но даже
    # предельные -8% с контроля (EURGBP 9725 -> ~8950, EURCHF 541 -> ~500) не доводят
    # его до минуса, в котором сидят все капнутые руки, а урезанный тейк (0.7-1.5 от
    # чемпионского) забирает у них ещё больше. Знак пад не переставляет.
    # ЕСЛИ ПОЛЕ БУДУТ ПЕРЕИГРЫВАТЬ В ПЛАТНОМ МИРЕ - класть book_pad(символ, профиль) в
    # ОБЕ руки и в ОТДЕЛЬНЫЙ каталог, как это сделано в scripts/news_pause_sweep.py:
    # судья читает каталог целиком и смешал бы два мира в одной таблице.
    jobs = {"control": dict(base)}
    if mini:
        jobs[arm_name(2, 1.0, 1.0)] = make_arm(base, 2, 1.0, 1.0)
        return jobs
    for cap in CAPS:
        for st in STEPS:
            for tp in TPS:
                jobs[arm_name(cap, st, tp)] = make_arm(base, cap, st, tp)
    return jobs


def _catalog(symbol: str, deposit: int) -> str:
    return os.path.join(ROOT, "run_catalog", "T211_SKIM_%s_d%d" % (symbol, deposit))


def _load(cat: str) -> list:
    rows = []
    from python_bridge.catalog import cardfile        # T-525 (dw-12 D-F7): cards are *.json.gz since 06.09, the blind glob of *.json saw none of them
    for p in cardfile.card_paths(cat):
        try:
            d = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        pl = d.get("payload") or {}
        m = pl.get("metrics") or {}
        runs = pl.get("test_runs") or d.get("test_runs") or []
        cyc = (runs[0].get("cycles") if runs else None) or pl.get("cycles") or []
        if m:
            rows.append((cardfile.stem(p), m, cyc))
    return rows


def _cap_of(name: str):
    return int(name[3:name.index("_")]) if name.startswith("cap") else None


def verify(symbol: str, deposit: int, mini: bool) -> int:
    """Число, которое появится только если кап сработал: глубочайший цикл руки.

    Первая редакция судила только те карточки, что есть, - и пропустила
    мини-прогон, в котором рука cap1 УПАЛА и карточки не оставила: «ни одной
    руки с нарушением капа» прочлось как «ok», и полное поле ушло на ферму с
    той же поломкой (05.09). Ожидаемые руки берутся из jobs_for; отсутствие
    карточки - отказ, а не молчание.
    """
    rows = _load(_catalog(symbol, deposit))
    if not rows:
        print("[verify] карточек нет: %s" % _catalog(symbol, deposit))
        return 2
    expected = set(jobs_for(symbol, mini))
    present = set(r[0] for r in rows)
    missing = sorted(expected - present)
    if missing:
        print("[verify] ОТКАЗ: нет карточек у %d рук из %d (упали или не дошли): %s"
              % (len(missing), len(expected), ", ".join(missing[:6])))
        return 1
    bad = 0
    for name, m, cyc in rows:
        deepest = max((c.get("levels") or 0 for c in cyc), default=0)
        cap = _cap_of(name)
        ok = cap is None or (deepest <= cap and deepest > 0)
        print("[verify] %-16s глубочайший цикл %2d  кап %-4s циклов %5s  %s"
              % (name, deepest, cap if cap else "-", m.get("cycles") or "-",
                 "ok" if ok else "КАП НЕ СРАБОТАЛ"))
        bad += 0 if ok else 1
    if bad:
        print("[verify] ОТКАЗ: %d рук без укуса капа - полный прогон не запускать" % bad)
        return 1
    ctrl = [r for r in rows if r[0] == "control"]
    caps = [r for r in rows if r[0] != "control"]
    if ctrl and caps and all(abs((r[1].get("net_profit_liquidation") or 0) - (ctrl[0][1].get("net_profit_liquidation") or 0)) < 1e-6 for r in caps):
        print("[verify] ОТКАЗ: все руки - копия контроля")
        return 1
    print("[verify] ok: кап кусает, руки отличаются от контроля")
    return 0


def _multi_catalog(deposit: int) -> str:
    return os.path.join(ROOT, "run_catalog", "T211_SKIM_MULTI_d%d" % deposit)


def run_multi(symbols: list, deposit: int, slots: int) -> int:
    """All symbols in ONE batch. One dispatch_configs call is one symbol and
    24 remote slots by default - the farm sat at a quarter of its ceiling
    under a four-symbol chain (05.09, operator: «ферма в недогрузе»).
    dispatch_multi_symbol ships every symbol's slice and runs the whole field
    on `slots` workers; the farm's memory admission is the real cap. One
    deposit for all - income and floor do not depend on it unless a stop-out
    fires, and 90 000 is three floors of the deepest control."""
    jobs = {}
    for sym in symbols:
        for arm, cfg in jobs_for(sym, False).items():
            jobs["%s__%s" % (sym, arm)] = (sym, cfg)
    cat = _multi_catalog(deposit)
    lock = os.path.join(ROOT, "logs", "t211_skim_multi.lock")
    try:
        os.makedirs(lock)
    except FileExistsError:
        print("[t211] замок %s занят - другой экземпляр уже идёт, выхожу" % lock, flush=True)
        return 0
    print("[t211] мульти-пакет: %d символов, %d заданий, слотов %d -> %s"
          % (len(symbols), len(jobs), slots, cat), flush=True)
    try:
        # 9000 MB, not the 3000 every driver copies: a four-year FX worker with
        # interleaved ticks and the ledger sweep measured 8.6 GB RSS (6.7 GB
        # private) on the farm on 05.09 - 26 of them at the old price put the
        # farm at 179 of 188 GB and 8 GB of swap (T-212).
        res, fail = dispatch_multi_symbol(
            "t211_skim", jobs, DATE_FROM, DATE_TO, _flags(deposit), cat,
            remote_max_workers=slots,
            mem_per_worker_mb=max(mem_per_worker_for(s, DATE_FROM, DATE_TO) for s in symbols),
            job_timeout=10800, allow_local_fallback=False)
    finally:
        try:
            os.rmdir(lock)
        except OSError:
            pass
    return study_exit("t211_skim", res, fail)


def _rows_for(symbol: str, deposit: int, multi: bool) -> list:
    if not multi:
        return _load(_catalog(symbol, deposit))
    pref = symbol + "__"
    return [(n[len(pref):], m, c) for n, m, c in _load(_multi_catalog(deposit)) if n.startswith(pref)]


def report(symbol: str, deposit: int, multi: bool = False) -> None:
    rows = _rows_for(symbol, deposit, multi)
    if not rows:
        print("карточек нет: %s" % (_multi_catalog(deposit) if multi else _catalog(symbol, deposit)))
        return
    ctrl = [r for r in rows if r[0] == "control"]
    if not ctrl:
        print("нет контроля")
        return
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from verdict_table import render          # noqa: E402  (T-216: одна честная таблица)
    print(render(rows, DATE_TO, deposit,
                 title="ПЕНКА С МЕЛКОЙ СЕТКИ В РАБОЧЕМ РЕЖИМЕ: %s, %s..%s, депозит %d" % (symbol, DATE_FROM, DATE_TO, deposit)),
          end="")
    deepest = {name: max((c.get("levels") or 0 for c in cyc), default=0) for name, _, cyc in rows}
    print("глубочайший цикл по рукам: " + ", ".join("%s %d" % (n, d) for n, d in sorted(deepest.items())[:12])
          + (" ..." if len(deepest) > 12 else ""))
    print("ЧИТАТЬ ТАК: предсказание до прогона - доход падает около 60 процентов (доля")
    print("глубоких корзин), пол меньше, парный счёт проигрывает. Рука, выигравшая по")
    print("доход/пол с полом НИЖЕ контроля и доходом > 0, - это лазейка; проверять её")
    print("дальше walk-forward, не суммой.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="EURGBP")
    ap.add_argument("--deposit", type=int, default=30000)
    ap.add_argument("--mini", action="store_true", help="только контроль + cap2: мини-прогон")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--multi", default="",
                    help="символы через запятую: всё поле одним пакетом (dispatch_multi_symbol)")
    ap.add_argument("--slots", type=int, default=90, help="--multi: воркеров на ферме")
    ap.add_argument("--multi-report", action="store_true",
                    help="--report по --symbol из мульти-каталога T211_SKIM_MULTI_d<deposit>")
    ap.add_argument("--uncertified", action="store_true",
                    help="T-215: пустить чемпиона без паспорта; результат помечается как замер на номинальном")
    a = ap.parse_args()
    if a.verify:
        return verify(a.symbol, a.deposit, a.mini)
    if a.report:
        report(a.symbol, a.deposit, a.multi_report)
        return 0
    if a.multi:
        return run_multi([s for s in a.multi.split(",") if s], a.deposit, a.slots)
    j = jobs_for(a.symbol, a.mini)          # passport gate fires here, BEFORE the lock
    lock = os.path.join(ROOT, "logs", "t211_skim_%s.lock" % a.symbol)
    try:
        os.makedirs(lock)
    except FileExistsError:
        print("[t211] замок %s занят - другой экземпляр уже идёт, выхожу" % lock, flush=True)
        return 0
    cat = _catalog(a.symbol, a.deposit)
    print("[t211] %s: %d рук -> %s" % (a.symbol, len(j), cat), flush=True)
    try:
        # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН (local_cap=0, T-333). Здесь мерится ГЕОМЕТРИЯ сетки
        # на четырёхлетнем окне - 37 рук на символ, и ни одна из них не про эту
        # машину: считать их должна ферма, машина оператора берёт 2-4 ядра.
        # ПОЧЕМУ НЕ ХВАТАЕТ allow_local_fallback=False, который стоит рядом: тот ключ
        # про случай, когда фермы НЕТ. Местный полк считается ДО ветки фоллбэка, по
        # СВОБОДНОЙ памяти, и каждый клиент считает его за себя, не видя остальных.
        # 17.09 пять подач, стартовав с разницей в три секунды, увидели одну и ту же
        # пустую машину и взяли по семь слотов: 16 воркеров на 37 ГБ, а соседний
        # годовой прогон получил 11 процессорных минут за 40 календарных - задушен
        # вчетверо. 18.09 то же повторилось на ОДНОЙ подаче: семь воркеров при
        # потолке четыре, рядом с идущими воротами детерминизма. Драйвер запускается
        # по символу, то есть несколькими экземплярами разом - ровно тот случай.
        res, fail = dispatch_configs(
            "t211_skim", j, a.symbol, DATE_FROM, DATE_TO, _flags(a.deposit), cat,
            mem_per_worker_mb=mem_per_worker_for(a.symbol, DATE_FROM, DATE_TO),
            local_per_worker_gb=3.0, local_cap=0,
            job_timeout=10800, allow_local_fallback=False)
    finally:
        try:
            os.rmdir(lock)
        except OSError:
            pass
    return study_exit("t211_skim", res, fail)


if __name__ == "__main__":
    sys.exit(main())
