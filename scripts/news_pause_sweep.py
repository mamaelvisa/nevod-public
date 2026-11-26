# -*- coding: utf-8 -*-
"""T-205 Layer 2: does pausing NEW baskets on the one verified calendar day
(FOMC decision day +1) actually pay - or does it cost income like every other
pause measured so far?

WHAT LAYER 1 ESTABLISHED (03-04.09). Of seven central-bank calendars only two
carry a signal that survives a pre-event null control: the Fed at day +1 (5.2x
the baseline monster-swing rate on GBPJPY, 4 of 4 symbols agree) and the BoJ
on its decision day. But only 29.6 percent of outlier days sit on any
schedule at all, so the ceiling of a calendar pause is a third of the danger.
And the volatility pause - a sharper filter (2.16x) covering 18 percent of
outlier days - LOST 9.4 percent of income on EURGBP while a random pause of
the same size gained: a grid feeds on oscillation, and storm days are harvest
days. The prediction for this sweep, written before it runs: the FOMC+1 pause
will also cost income, for the same reason - decision day +1 IS a storm day.
If it does not, the calendar day differs from an ordinary storm day in a way
worth knowing.

THE ARMS, same discipline as t206_volpause_sweep:
  control   no pauses
  fomc1     no NEW baskets on FOMC day +1  (the verified day)
  rnd       the SAME number of paused days at random - the null that separates
            "the day carries information" from "we simply traded less"

NO ENGINE CHANGE: dates go into `new_position_pauses`, the field the engine
already has. Deposit 30 000 on EURGBP = 4.5 floors; stop-out excluded.

Usage:
    python -X utf8 scripts/news_pause_sweep.py --symbol EURGBP
    python -X utf8 scripts/news_pause_sweep.py --symbol EURGBP --report
"""
import argparse
import glob
import io
import json
import os
import random
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import news_windows                    # noqa: E402
from python_bridge.study import dispatch_configs, study_exit   # noqa: E402
from python_bridge.fleet_policy import mem_per_worker_for   # noqa: E402  (T-212)

DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 30_000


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


def fomc_plus1_days() -> list:
    lo, hi = datetime.strptime(DATE_FROM, "%Y-%m-%d"), datetime.strptime(DATE_TO, "%Y-%m-%d")
    out = []
    for d in news_windows.FOMC_DATES:
        day = datetime.strptime(d, "%Y-%m-%d") + timedelta(days=1)
        if lo <= day <= hi:
            out.append(day)
    return out


def _intervals(days) -> list:
    return [[d.strftime("%Y-%m-%d 00:00"), (d + timedelta(days=1)).strftime("%Y-%m-%d 00:00")]
            for d in sorted(days)]


def _random_days(n: int, seed: int) -> list:
    """Столько же дней, случайных, будних - нулевая рука."""
    rnd = random.Random(seed)
    lo, hi = datetime.strptime(DATE_FROM, "%Y-%m-%d"), datetime.strptime(DATE_TO, "%Y-%m-%d")
    pool = [lo + timedelta(days=i) for i in range((hi - lo).days + 1)]
    pool = [d for d in pool if d.weekday() < 5]
    return rnd.sample(pool, n)


def jobs_for(symbol: str, seed: int, padded: bool = False, profile: str = "robo") -> dict:
    # КАРТОЧКА ЧЕМПИОНА ЧИТАЕТСЯ ЧЕРЕЗ cardfile, А НЕ json.load (18.09). Карточки сжаты
    # с 06.09 (T-231), и плоское чтение падает на распаковке - драйвер был сломан
    # двенадцать дней и молчал об этом до первого запуска.
    from python_bridge.catalog import cardfile
    base = cardfile.read_json(_champion_card(symbol))["config"]
    base = {k: v for k, v in base.items() if k != "symbol"}
    # ПАД КНИГИ - В ОБЕ РУКИ (T-335, 17.09). Карточка чемпиона несёт spread_pad_pips = 0
    # по построению кампании, и пауза, вырезающая часть сделок, меняет ОБОРОТ: бесплатная
    # лента подыгрывает более оборотистой руке. Разрыв между руками здесь измерен и он
    # ТЕСНЫЙ - 1.6% у EURGBP и 4.7% у EURUSD, - а пад двигает доход на проценты и знак у
    # него не устойчив (от -2% до +8%). Значит именно здесь он и может перевернуть.
    if padded:
        from t215_realmoney import book_pad
        pad = book_pad(symbol, profile)
        if pad <= 0.0:
            raise SystemExit("[news_pause] %s/%s: пад книги неизвестен - платная рука "
                             "отменена" % (symbol, profile))
        base["spread_pad_pips"] = pad
        print("[news_pause] %s: ПЛАТНАЯ рука, пад книги %.2f пипса" % (symbol, pad),
              flush=True)
    ev = fomc_plus1_days()
    rnd = _random_days(len(ev), seed)
    print("[news_pause] %s: FOMC+1 дней %d, случайных %d, пересечение %d"
          % (symbol, len(ev), len(rnd), len(set(ev) & set(rnd))), flush=True)
    return {
        "control": dict(base),
        "fomc1": dict(base, new_position_pauses=_intervals(ev)),
        "rnd": dict(base, new_position_pauses=_intervals(rnd)),
    }


def report(symbol: str) -> None:
    cat = os.path.join(ROOT, "run_catalog", "T205_NEWSPAUSE_%s" % symbol)
    rows = []
    from python_bridge.catalog import cardfile        # T-525 (dw-12 D-F7): cards are *.json.gz since 06.09, the blind glob of *.json saw none of them
    for p in cardfile.card_paths(cat):
        try:
            m = (cardfile.read_json(p).get("payload") or {}).get("metrics") or {}
        except (OSError, ValueError):
            continue
        if m:
            rows.append((cardfile.stem(p), m))
    if not rows:
        print("карточек нет: %s" % cat)
        return
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from edge_columns import card_cycles       # noqa: E402
    from verdict_table import render           # noqa: E402  (T-216: одна честная таблица)
    full = [(name, m, card_cycles(cardfile.read_json(os.path.join(cat, name + ".json"))))      # read_json resolves the compressed twin
            for name, m in rows]
    print(render(full, DATE_TO, DEPOSIT,
                 title="ПАУЗА НА FOMC+1: %s, %s..%s, депозит %d" % (symbol, DATE_FROM, DATE_TO, DEPOSIT)), end="")
    base = None
    for name, m in rows:
        inc = m.get("net_profit_liquidation") or m.get("net_profit") or 0.0
        fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
        if name == "control":
            base = (inc, fl)
    if base and base[0] > 0.05 * base[1]:
        print()
        print("РАЗЛОЖЕНИЕ:")
        for name, m in rows:
            if name == "control":
                continue
            inc = m.get("net_profit_liquidation") or m.get("net_profit") or 0.0
            fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
            print("  %-8s доход %+6.1f%%, пол %+6.1f%%  ->  доход/пол %+6.1f%%"
                  % (name, 100.0 * (inc / base[0] - 1), 100.0 * (fl / base[1] - 1),
                     100.0 * ((inc / fl) / (base[0] / base[1]) - 1)))
    print()
    print("ЧИТАТЬ ТАК: предсказание до прогона - fomc1 теряет доход, как пауза по")
    print("волатильности (день +1 это шторм, а сетка кормится штормом). fomc1 против")
    print("rnd - несёт ли календарный день информацию сверх простого 'меньше торговли'.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="EURGBP")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--padded", action="store_true",
                    help="ПЛАТНЫЙ мир: пад книги в обе руки, отдельный каталог (T-335)")
    ap.add_argument("--uncertified", action="store_true",
                    help="T-215: пустить чемпиона без паспорта; результат помечается как замер на номинальном")
    a = ap.parse_args()
    if a.report:
        report(a.symbol)
        return 0
    # АТОМАРНЫЙ ЗАМОК - ЗАПУСК ИДЕМПОТЕНТЕН. Сторож, ждущий флаг предыдущей
    # цепочки, оказался в трёх экземплярах в списке процессов (nohup, его
    # bash и оболочка запроса), и различить их надёжно нельзя. Два диспетчера
    # разом рвут канал к ферме и роняют работу на локальные слоты (04.09).
    # mkdir атомарен: первый проснувшийся сторож берёт замок, остальные
    # выходят. Замок снимается в конце; висящий замок означает упавший свип.
    j = jobs_for(a.symbol, a.seed, a.padded)   # passport gate fires here, BEFORE the lock
    lock = os.path.join(ROOT, "logs", "news_pause_%s.lock" % a.symbol)
    try:
        os.makedirs(lock)
    except FileExistsError:
        print("[news_pause] замок %s занят - другой экземпляр уже идёт, выхожу" % lock, flush=True)
        return 0
    # ПЛАТНЫЙ И БЕСПЛАТНЫЙ МИРЫ ЖИВУТ ОТДЕЛЬНО: судья читает каталог целиком и смешал
    # бы два мира в одной таблице (правило заведено 17.09 на свипе стороны).
    cat = os.path.join(ROOT, "run_catalog", "T205_NEWSPAUSE_%s" % a.symbol)
    if a.padded:
        from t215_realmoney import book_pad
        _pad = book_pad(a.symbol, "robo")
        if _pad > 0.0:
            cat += "_PAD%s" % ("%.2f" % _pad).replace(".", "p")
    print("[news_pause] %d рук -> %s" % (len(j), cat), flush=True)
    try:
        res, fail = dispatch_configs(
            "news_pause", j, a.symbol, DATE_FROM, DATE_TO, _flags(DEPOSIT), cat,
            mem_per_worker_mb=mem_per_worker_for(a.symbol, DATE_FROM, DATE_TO),
            local_per_worker_gb=3.0,
            job_timeout=10800, allow_local_fallback=False,
            # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН (T-333): три руки на ферму, дома ноль.
            local_cap=0)
    finally:
        try:
            os.rmdir(lock)
        except OSError:
            pass
    return study_exit("news_pause", res, fail)


if __name__ == "__main__":
    sys.exit(main())
