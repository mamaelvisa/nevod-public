# -*- coding: utf-8 -*-
"""T-206 Layer 2: what does a volatility pause actually BUY and COST?

THE CHAIN THAT LED HERE, so the arms are not a guess:
  * layer 1 on basket failures FAILED for lack of sample - 2-8 distinct days
    per symbol, sign flipping between symbols (T206_vol_prior.txt);
  * the same variable on PRICE OUTLIERS is the only precursor all eight
    symbols agree on - 2.16x above the 80th percentile, 0.70x below the 20th
    (T207_precursors.txt);
  * and the ceiling is already known: hot days are 8.4 percent of the tape and
    cover 18.2 percent of outlier days, versus 25.3 / 29.6 for the CB calendar.
So the question left is purely causal and only a backtest answers it: is
18 percent of the danger worth 8 percent of the trading time?

NO ENGINE CHANGE. The condition was turned into a SCHEDULE offline
(scripts/vol_windows.py) and handed to the field the engine already has,
`new_position_pauses`. The depth-aware alternative lives five files deep and
leaks through the gap-ladder path - that is T-206's other half, not this one.

THE ARMS, and the third one is the point:
  control    no pauses at all
  hot80      no NEW baskets on days whose PRIOR volatility is above the 80th
             percentile of that symbol's own history
  quiet20    the mirror - pause on the calmest days (the operator asked for
             both directions, and the precursor screen says calm days carry
             0.70x the outlier rate, so this arm should LOSE if the mechanism
             is what we think)
  rnd        the SAME number of paused days, placed at random. Without it the
             comparison cannot separate "the condition carries information"
             from "we simply traded less" - and that is the whole question.

Usage:
    python -X utf8 scripts/t206_volpause_sweep.py --symbol EURGBP
    python -X utf8 scripts/t206_volpause_sweep.py --symbol EURGBP --report
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.catalog import cardfile   # noqa: E402  (T-231: cards may be .json.gz)
from python_bridge.study import dispatch_configs, study_exit   # noqa: E402
from python_bridge.fleet_policy import mem_per_worker_for   # noqa: E402  (T-212)

DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 10_000


def _flags() -> list:
    # БЕЗ --static-mode, И ЭТО НЕ НЕДОСМОТР. Флаги были скопированы из
    # золотого свипа (scripts/xau_news_pause.py), и все четыре руки упали за
    # семь секунд: "static_mode=True requires use_adx_gate=False and
    # use_probe=False". Валютные чемпионы ПОЛЬЗУЮТСЯ ADX-гейтом - это их
    # механизм, а static_mode существует ровно чтобы Nevod-only механик не
    # было. Снимать гейт ради режима значило бы мерить другой конфиг.
    return ["--interleaved",
            "--use-ledger-sweep", "--check-stop-out", "--truncate-at-stop-out",
            "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]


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


def _windows(symbol: str, pattern: str) -> list:
    """Окна ищутся ПО ОБРАЗЦУ, а не по имени с числом.

    Размер руки свой у каждого символа (45 дней у EURGBP, 122 у CADJPY -
    столько там дней выше 80-го процентиля), поэтому вбитый в код тег
    hotN45 нашёл бы окна ровно одного символа и молча пропустил остальные.
    """
    hits = sorted(glob.glob(os.path.join(ROOT, "scratch", "vol_windows",
                                         "%s_%s.json" % (symbol, pattern))))
    # ЗВЁЗДОЧКА ЖАДНА: образец hotN[0-9]* ловит и hotN94.json, и
    # hotN94_rnd7.json - то есть боевая рука подобрала бы СВОЙ ЖЕ контроль.
    # Поймано на GBPJPY и CADJPY до запуска.
    if "_rnd" not in pattern:
        hits = [h for h in hits if "_rnd" not in os.path.basename(h)]
    if not hits:
        raise SystemExit("нет окон %s_%s - сперва scripts/vol_windows.py"
                         % (symbol, pattern))
    if len(hits) > 1:
        raise SystemExit("образец %s_%s неоднозначен: %s"
                         % (symbol, pattern, [os.path.basename(h) for h in hits]))
    return json.load(io.open(hits[0], encoding="utf-8"))["intervals"]


def jobs_for(symbol: str, padded: bool = False, profile: str = "robo") -> dict:
    # КАРТОЧКА ЧЕМПИОНА ЧИТАЕТСЯ ЧЕРЕЗ cardfile, А НЕ json.load (18.09). Карточки сжаты
    # с 06.09 (T-231), и плоское чтение падает на распаковке - драйвер был сломан
    # двенадцать дней и молчал об этом до первого запуска.
    from python_bridge.catalog import cardfile
    base = cardfile.read_json(_champion_card(symbol))["config"]
    base = {k: v for k, v in base.items() if k != "symbol"}
    # ПАД КНИГИ - В ОБЕ РУКИ (T-335, 17.09). Пауза по волатильности меняет ЧИСЛО СДЕЛОК,
    # то есть оборот, и на бесплатной ленте более оборотистая рука получает фору.
    # Разрыв между руками здесь измерен и он тесный - 7.6% у EURGBP, - а пад двигает
    # доход на проценты со знаком, который не устойчив.
    if padded:
        from t215_realmoney import book_pad
        pad = book_pad(symbol, profile)
        if pad <= 0.0:
            raise SystemExit("[volpause] %s/%s: пад книги неизвестен" % (symbol, profile))
        base["spread_pad_pips"] = pad
        print("[volpause] %s: ПЛАТНАЯ рука, пад книги %.2f пипса" % (symbol, pad),
              flush=True)
    out = {"control": dict(base)}
    for arm, tag in (("hot", "hotN[0-9]*"), ("quiet", "quietN[0-9]*"),
                     ("rnd", "hotN[0-9]*_rnd7")):
        try:
            iv = _windows(symbol, tag)
        except SystemExit as e:
            print("[volpause] %s: %s" % (arm, e), flush=True)
            continue
        out[arm] = dict(base, new_position_pauses=iv)
        print("[volpause] рука %-8s интервалов %d" % (arm, len(iv)), flush=True)
    return out


def report(symbol: str) -> None:
    cat = os.path.join(ROOT, "run_catalog", "T206_VOLPAUSE_%s" % symbol)
    rows = []
    for p in cardfile.card_paths(cat):
        try:
            card = cardfile.read_json(p)
        except (OSError, ValueError, EOFError):
            continue
        m = (card.get("payload") or {}).get("metrics") or {}
        if not m:
            continue
        rows.append((cardfile.stem(p), m))
    if not rows:
        print("карточек нет: %s" % cat)
        return
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from edge_columns import card_cycles       # noqa: E402
    from verdict_table import render           # noqa: E402  (T-216: одна честная таблица)
    full = []
    for name, m in rows:
        card = cardfile.read_json(os.path.join(cat, name + ".json"))   # resolves the .gz twin
        full.append((name, m, card_cycles(card)))
    print(render(full, DATE_TO, 30000,
                 title="T-206 СВИП ПАУЗ ПО ВОЛАТИЛЬНОСТИ: %s, %s..%s" % (symbol, DATE_FROM, DATE_TO)), end="")
    print("ЧИТАТЬ ТАК: hot80 против control - что купила пауза; hot80 против rnd -")
    print("несёт ли условие информацию сверх простого сокращения торговли;")
    print("quiet20 - зеркало, оно ОБЯЗАНО проиграть, если механизм тот, что думаем.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="EURGBP")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--padded", action="store_true",
                    help="ПЛАТНЫЙ мир: пад книги в обе руки, отдельный каталог (T-335)")
    ap.add_argument("--uncertified", action="store_true",
                    help="T-215: пустить чемпиона без паспорта; результат помечается как замер на номинальном")
    a = ap.parse_args()
    if a.report:
        report(a.symbol)
        return 0
    j = jobs_for(a.symbol, a.padded)
    # ПЛАТНЫЙ И БЕСПЛАТНЫЙ МИРЫ ЖИВУТ ОТДЕЛЬНО: судья читает каталог целиком.
    cat = os.path.join(ROOT, "run_catalog", "T206_VOLPAUSE_%s" % a.symbol)
    if a.padded:
        from t215_realmoney import book_pad
        _pad = book_pad(a.symbol, "robo")
        if _pad > 0.0:
            cat += "_PAD%s" % ("%.2f" % _pad).replace(".", "p")
    print("[volpause] %d рук -> %s" % (len(j), cat), flush=True)
    res, fail = dispatch_configs(
        "t206_volpause", j, a.symbol, DATE_FROM, DATE_TO, _flags(),
        cat, mem_per_worker_mb=mem_per_worker_for(a.symbol, DATE_FROM, DATE_TO), local_per_worker_gb=3.0,
        job_timeout=10800,
        # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН (T-333): четыре руки на ферму, дома ноль.
        local_cap=0, allow_local_fallback=False)
    return study_exit("t206_volpause", res, fail)


if __name__ == "__main__":
    sys.exit(main())
