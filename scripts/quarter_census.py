# -*- coding: utf-8 -*-
"""T4b: one config across EVERY real quarter - the trend-preserving census.

WHY THIS AND NOT MORE BOOTSTRAP (2026-08-12). The weekly-block bootstrap
of fold7 returned 30 positive paths and ZERO hangs, while the real
quarter lost -67886 and sat outside the whole resampled distribution.
The reason is in the method, not in the market: reshuffling weekly blocks
destroys the persistent direction, and persistent direction is exactly
what drowns a grid. So the resampled world answered a question nobody
asked - "how does this config do in a detrended version of that
quarter" - and its P(hang) = 0 must never be fed to the ruin arithmetic.

The trend-preserving version of the same question needs no synthesis at
all: run the SAME config over every real quarter the cache holds. Each
quarter carries its own real trend, its own spread regime and its own
news. The result is a small sample (17-ish quarters) of an honest
distribution, instead of a large sample of a fabricated one.

WHAT IT IS NOT: a walk-forward. The config is FROZEN - it was chosen on
fold7's IS window and is deliberately applied to quarters it never saw,
including quarters that came BEFORE it. That is not a deployment claim,
it is a stress census: how does this geometry behave when the market
does something else.

    python -X utf8 scripts/quarter_census.py run_catalog/T42_XAUUSD_1M/fold7_IS \\
        73730c78 XAUUSD --deposit 1000000 --workers 3
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import time
from datetime import datetime

from dateutil.relativedelta import relativedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def cached_span(symbol: str, cache_dir: str) -> tuple:
    """Widest (from, to) the local tick cache covers for this symbol."""
    lo, hi = None, None
    pat = re.compile(rf"^{re.escape(symbol)}_(\d{{4}}-\d{{2}}-\d{{2}})_"
                     rf"(\d{{4}}-\d{{2}}-\d{{2}})_[0-9a-f]{{16}}\.parquet$")
    for p in glob.glob(os.path.join(cache_dir, f"{symbol}_*.parquet")):
        m = pat.match(os.path.basename(p))
        if not m:
            continue
        a, b = m.group(1), m.group(2)
        lo = a if lo is None or a < lo else lo
        hi = b if hi is None or b > hi else hi
    return lo, hi


def quarters(date_from: str, date_to: str, months: int = 3) -> list:
    """Non-overlapping windows of `months`, oldest first."""
    out = []
    cur = datetime.fromisoformat(date_from)
    end = datetime.fromisoformat(date_to)
    while True:
        nxt = cur + relativedelta(months=months)
        if nxt > end:
            break
        out.append((cur.strftime("%Y-%m-%d"), nxt.strftime("%Y-%m-%d")))
        cur = nxt
    return out


def baskets_measured(row: dict) -> bool:
    """True, если корзины этой строки действительно разобраны, а не отсутствуют молча.

    Каждая строка, записанная до 14.08.2026, несёт per_side {} рядом с 761-1875
    сделками - она непригодна, и её больше никогда нельзя читать как «в этом
    квартале не осталось открытых корзин». По-настоящему бессделочный квартал
    честно даёт пустую разбивку, поэтому trades == 0 считается измеренным.
    """
    if row.get("silent_zero") or row.get("per_side") is None:
        return False
    return bool(row.get("per_side")) or not row.get("trades")


# Пол-цента. Висяк - это «ликвидация открытых корзин меняет результат», а
# net_liq и net считаются разными путями, так что точного равенства у закрытого
# квартала требовать нельзя.
_HANG_EPS_USD = 0.005


def hang_from_column(row: dict) -> bool | None:
    """ГЛАВНЫЙ счёт висяка: по колонке висяк, net_liq != net.

    Почему главный, а не per_side (T-054, 15.08.2026). per_side собирается из
    cycles, а cycles могут не приехать - и тогда строка молча выглядит как
    квартал БЕЗ висяков. Ровно это и случилось: раздел 2 опубликованной
    переписи напечатал «кварталов с открытой корзиной 0 из 18 = 0.0%» и
    «в месяц 0.0% (95%: 0.0%..5.9%)» прямо под строкой «порог разорения
    p* = 5.6%/мес» - то есть отчёт читался как «весь интервал НИЖЕ порога»,
    хотя его собственная таблица этажом выше показывала три висяка, а честный
    счёт кладёт точку РОВНО НА порог (3 из 18 = 5.6%/мес).

    net_profit и net_profit_liquidation приходят из metrics и опустеть не
    могут. None здесь означает «строку нечем судить», и такая строка выбывает
    из знаменателя, а не считается кварталом без висяка.

    Слепое пятно, ради которого сверка по per_side и оставлена: корзина,
    открытая ровно в нуле, этой колонкой не видна. per_side её видит.
    """
    net = row.get("net_profit")
    liq = row.get("net_profit_liquidation")
    if net is None or liq is None:
        return None
    return abs(liq - net) > _HANG_EPS_USD


def hang_from_per_side(row: dict) -> bool | None:
    """НЕЗАВИСИМАЯ сверка: открытые корзины в разбивке по сторонам.

    None - «корзины этой строки не разобраны», что НЕ ЕСТЬ «висяков нет»:
    именно подмена одного другим и напечатала ноль. Отчёт печатает такие
    строки отдельным числом.
    """
    if not baskets_measured(row):
        return None
    per = row.get("per_side") or {}
    return bool((per.get("buy") or {}).get("open", 0)
                or (per.get("sell") or {}).get("open", 0))


def parse_set(items):
    """['ПОЛЕ=ЗНАЧЕНИЕ', ...] -> {'поле': значение}. Копия НЕ заводится:
    поведение обязано совпадать с scripts/t80_depth_recompute.py, поэтому
    оттуда же и импортируется, а эта обёртка существует ради понятного отказа,
    если тот скрипт когда-нибудь переедет."""
    from t80_depth_recompute import parse_set as _ps
    return _ps(items)


def _one(job):
    """Run the frozen config over one window; never raise into the pool."""
    cfg, symbol, a, b, deposit = job
    t0 = time.time()
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        res = run_one_trial(cfg, symbol, datetime.fromisoformat(a),
                            datetime.fromisoformat(b),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            reference_deposit=deposit)
        m = res.get("metrics", res) if isinstance(res, dict) else {}
        # РЯДОМ с metrics, не внутри. Читалось из metrics, поэтому весь блок
        # per_side был пуст {} во ВСЕХ 18 строках переписи при 967-1499
        # сделках в каждой - подтверждено данными 14.08.
        cycles = ((res.get("cycles") if isinstance(res, dict) else None)
                  or m.get("cycles") or [])
        # ВТОРАЯ ПОЛОВИНА ПРАВКИ, восстановлена 15.08 из брошенного worktree.
        # Читать из верного места - мало: если корзин нет, а сделки есть, это
        # СЛОМАННЫЙ ПРИБОР, а не спокойный квартал. Тогда per_side остаётся
        # None (никогда {}), и строка выбывает из статистики висяков вместо
        # того, чтобы считаться кварталом без них. Ровно этот молчаливый нуль
        # заставил раздел 2 отчёта насчитать «0 из 18 кварталов с открытой
        # корзиной», пока его же таблица показывала три.
        trades = m.get("trades")
        silent_zero = bool(trades) and not cycles
        per = {}
        for c in cycles:
            d = c.get("direction")
            side = "buy" if d in (1, "1", "buy", "B") else "sell"
            s = per.setdefault(side, {"closed": 0, "open": 0, "realized": 0.0,
                                      "floating": 0.0, "levels_max": 0})
            if c.get("closed"):
                s["closed"] += 1
                s["realized"] += float(c.get("profit") or 0.0)
            else:
                s["open"] += 1
                s["floating"] += float(c.get("profit") or 0.0)
            s["levels_max"] = max(s["levels_max"], int(c.get("levels") or 0))
        # CURVES LIVE BESIDE metrics, NOT INSIDE IT (bug found 2026-08-13).
        # This read m["hourly_curves"], which is always absent, and the
        # loop below then left worst/margin at their initial 0.0 - so every
        # row of the whole 18-quarter census recorded "worst_floating 0.0",
        # which reads as "this config never went underwater". It did:
        # measured properly, a QUIET quarter shows -5 441. The same typo
        # was in config_ab.py and offset_fleet.py. Nothing about P&L is
        # affected; every floating number written before this date is void.
        # And the initial value is now None, not 0.0: a measurement that
        # did not happen must never again look like a measurement of zero.
        hc = (res.get("hourly_curves") if isinstance(res, dict) else None) or {}
        worst = None
        margin_peak = None
        for key in ("long", "short"):
            cur = hc.get(key) or {}
            fm = [x for x in (cur.get("floating_min") or []) if x is not None]
            mg = [x for x in (cur.get("margin_close") or []) if x is not None]
            if fm:
                worst = (worst or 0.0) + min(fm)
            if mg:
                margin_peak = (margin_peak or 0.0) + max(mg)
        net = m.get("net_profit")
        liq = m.get("net_profit_liquidation")
        return {"window": [a, b], "net_profit": net,
                "net_profit_liquidation": liq,
                "hang": (liq - net) if (net is not None and liq is not None) else None,
                "trades": trades,
                "per_side": None if silent_zero else per,
                "silent_zero": silent_zero,
                "worst_floating": worst, "margin_peak": margin_peak,
                # payload -> "outcome" -> "stopped_out"; из metrics всегда False
                "stopped_out": bool(((res.get("stop_out") or {}).get("outcome")
                                     or {}).get("stopped_out")),
                "seconds": round(time.time() - t0, 1), "error": None}
    except Exception as e:                                  # noqa: BLE001
        return {"window": [a, b], "error": f"{type(e).__name__}: {str(e)[:160]}",
                "seconds": round(time.time() - t0, 1)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("catalog_dir")
    ap.add_argument("run_id")
    ap.add_argument("symbol")
    ap.add_argument("--deposit", type=float, default=1000000.0)
    ap.add_argument("--months", type=int, default=3)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--out", default=None)
    # Пересборка отчёта из quarters.json без единого прогона (T-054). Раньше
    # это работало «само» ровно тогда, когда все окна уже посчитаны, но всё
    # равно требовало живого каталога с конфигом - то есть отчёт нельзя было
    # пересобрать после того, как run_catalog подчистили. Теперь это явный режим.
    ap.add_argument("--window", action="append", dest="windows",
                    metavar="ОТ..ДО",
                    help="считать ТОЛЬКО названные окна, можно несколько раз. "
                         "Заведено 15.08: --max-windows берёт последние, а срез "
                         "для обкатки ВМЕШАТЕЛЬСТВА обязан содержать события, "
                         "на которые оно действует - иначе плечо возвращает "
                         "базу и выглядит инертным, не будучи им")
    ap.add_argument("--max-windows", type=int, default=0, metavar="N",
                    help="взять только N ПОСЛЕДНИХ окон вместо всех, что "
                         "покрывает кэш. Заведено 15.08 для обкатки цепочки: "
                         "перепись - самое длинное звено, и прогнать её "
                         "урезанной надо ДО того, как тратить часы на полную. "
                         "Берутся последние, а не первые: свежие окна ближе "
                         "к тому режиму, в котором конфиг будет жить")
    ap.add_argument("--set", action="append", dest="sets", metavar="ПОЛЕ=ЗНАЧ",
                    help="переопределить поле конфига перед счётом, например "
                         "vol_candle_max_size=0 (боевой бот без свечного "
                         "фильтра). Неизвестное поле - ОТКАЗ, а не тихий "
                         "пропуск. Тот же ключ и тот же разбор, что у "
                         "scripts/t80_depth_recompute.py")
    ap.add_argument("--report-only", action="store_true",
                    help="пересобрать отчёт из quarters.json, ничего не считая")
    a = ap.parse_args()

    lo, hi = cached_span(a.symbol, os.path.join(ROOT, "tick_cache"))
    if not lo:
        print(f"в кэше нет окон для {a.symbol}")
        return 2
    wins = quarters(lo, hi, a.months)
    out_dir = a.out or os.path.join(ROOT, "run_catalog",
                                    f"T4B_QUARTER_CENSUS_{a.run_id}")
    os.makedirs(out_dir, exist_ok=True)
    state_path = os.path.join(out_dir, "quarters.json")
    done = {}
    if os.path.exists(state_path):
        try:
            done = {tuple(r["window"]): r for r in
                    json.load(open(state_path, encoding="utf-8"))["rows"]}
        except Exception:                                   # noqa: BLE001
            done = {}
    todo = [] if a.report_only else [w for w in wins if tuple(w) not in done]
    if a.report_only:
        if not done:
            print(f"--report-only, но {state_path} пуст или отсутствует - "
                  f"пересобирать не из чего")
            return 2
        print(f"--report-only: {len(done)} кварталов из {state_path}, "
              f"ничего не считаю", flush=True)
    else:
        if a.windows:
            want = {tuple(w.split("..")) for w in a.windows}
            miss = want - {tuple(x) for x in wins}
            if miss:
                raise SystemExit("--window: таких окон в покрытии кэша нет: "
                                 + ", ".join("..".join(m) for m in sorted(miss)))
            wins = [w for w in wins if tuple(w) in want]
            todo = [w for w in wins if tuple(w) not in done]
            print(f"[window] выбрано окон вручную: {len(wins)}", flush=True)
        if a.max_windows and len(wins) > a.max_windows:
            # УРЕЗАНИЕ НАЗЫВАЕТСЯ ВСЛУХ. Молча укоротить выборку - это тот же
            # класс, что оценка пола без названного охвата (T-024): число без
            # выборки нельзя ни принять, ни отвергнуть. Берутся ПОСЛЕДНИЕ окна:
            # свежие ближе к режиму, в котором конфиг будет жить.
            print(f"[max-windows] УРЕЗАНО: взято {a.max_windows} последних "
                  f"окон из {len(wins)}. Это ОБКАТКА, не замер - выборка "
                  f"неполная.", flush=True)
            wins = wins[-a.max_windows:]
            todo = [w for w in wins if tuple(w) not in done]
        print(f"кэш покрывает {lo}..{hi}: {len(wins)} кварталов, "
              f"посчитано ранее {len(done)}, осталось {len(todo)}", flush=True)

    jobs = []
    if todo:
        # Конфиг нужен ТОЛЬКО чтобы считать. Загрузка перенесена сюда, чтобы
        # отчёт пересобирался и после того, как каталог с конфигом подчистили
        # (run_catalog под .gitignore и чистится по расписанию - T-053).
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        from hang_side import load_config
        cfg = load_config(a.catalog_dir, a.run_id)
        # --set (T-022, 15.08): перепись задаёт БАЗОВОЕ плечо для config_ab, и
        # без этого ключа база считалась только при параметрах карточки. У всех
        # карточек этой эпохи vol_candle_max_size = 15, а на боевом боте фильтра
        # НЕТ - то есть плечи с --set пришлось бы сравнивать с базой в другом
        # режиме, молча, и разница читалась бы как эффект изучаемого правила.
        # Ключ и его разбор взяты у t80_depth_recompute.py, где та же нужда уже
        # решена; вторая копия семантики не заводится.
        if a.sets:
            overrides = parse_set(a.sets)
            unknown = [k for k in overrides if k not in cfg]
            if unknown:
                raise SystemExit(
                    "--set: поля нет в конфиге карточки: " + ", ".join(unknown)
                    + ". Молча применить его нельзя - оно ничего не изменит, а "
                      "прогон будет выглядеть как изменённый.")
            cfg = dict(cfg)
            cfg.update(overrides)
            print(f"[set] применено к конфигу: {overrides}", flush=True)
        jobs = [(cfg, a.symbol, w[0], w[1], a.deposit) for w in todo]
    rows = list(done.values())

    def save():
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"symbol": a.symbol, "run_id": a.run_id,
                       "deposit": a.deposit, "months": a.months,
                       "rows": sorted(rows, key=lambda r: r["window"][0])},
                      f, ensure_ascii=False, indent=1)

    if jobs:
        import multiprocessing as mp
        with mp.Pool(processes=max(1, a.workers)) as pool:
            for i, r in enumerate(pool.imap_unordered(_one, jobs), 1):
                rows.append(r)
                save()                       # чекпойнт после КАЖДОГО квартала
                if r.get("error"):
                    print(f"{r['window'][0]}: ОШИБКА {r['error']} "
                          f"[{i}/{len(jobs)}]", flush=True)
                else:
                    print(f"{r['window'][0]}: net_liq {r['net_profit_liquidation']:>12,.0f} "
                          f"| висяк {r['hang']:>12,.0f} | {r['seconds']:.0f} с "
                          f"[{i}/{len(jobs)}]", flush=True)

    ok = [r for r in rows if not r.get("error")]
    # T-054: висяк считается из КОЛОНКИ ВИСЯК, per_side - независимая сверка.
    # См. докстринги hang_from_column / hang_from_per_side.
    judged = [r for r in ok if hang_from_column(r) is not None]
    hangs = [r for r in judged if hang_from_column(r)]
    unjudged = [r for r in ok if hang_from_column(r) is None]
    crosschecked = [r for r in ok if hang_from_per_side(r) is not None]
    unmeasured = [r for r in ok if not baskets_measured(r)]
    disagree = [r for r in crosschecked
                if hang_from_per_side(r) != hang_from_column(r)]
    liqs = sorted(r["net_profit_liquidation"] for r in ok
                  if r.get("net_profit_liquidation") is not None)

    def pct(xs, q):
        if not xs:
            return float("nan")
        i = min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))
        return xs[i]

    lines = [
        "Т4b: ОДИН КОНФИГ НА ВСЕХ РЕАЛЬНЫХ КВАРТАЛАХ (тренд сохранён)",
        "=" * 78, "",
        f"конфиг {a.run_id} на {a.symbol}, депозит {a.deposit:,.0f} $, "
        f"кварталов посчитано {len(ok)} из {len(wins)}",
        f"кэш покрывает {lo}..{hi}; окна НЕПЕРЕСЕКАЮЩИЕСЯ по {a.months} мес",
        "рецепт: копилка, своп+комиссия, задержка 0/0, плечо 1:500, "
        "стоп-аут+усечение",
        "",
        "ЧТО ЭТО НЕ ЕСТЬ: не walk-forward. Конфиг ЗАМОРОЖЕН - он выбран на "
        "IS-окне fold7 и намеренно применён к кварталам, которых не видел, "
        "включая более ранние. Это не заявка на деплой, а перепись стресса.",
        "", "-" * 78, "",
        "1. ИТОГ ПО КВАРТАЛАМ", "",
        f"{'квартал':24} {'net':>12} {'net_liq':>12} {'висяк':>12} {'сделок':>7}",
    ]
    for r in sorted(ok, key=lambda r: r["window"][0]):
        lines.append(f"{r['window'][0]}..{r['window'][1]:12} "
                     f"{(r['net_profit'] or 0):>12,.0f} "
                     f"{(r['net_profit_liquidation'] or 0):>12,.0f} "
                     f"{(r['hang'] or 0):>12,.0f} {(r['trades'] or 0):>7}")
    bad = [r for r in rows if r.get("error")]
    if bad:
        lines += ["", "НЕ ПОСЧИТАЛИСЬ:"]
        lines += [f"  {r['window'][0]}: {r['error']}" for r in bad]

    n = len(judged)
    k = len(hangs)
    lines += ["", "-" * 78, "", "2. ЧАСТОТА ВИСЯКА НА РЕАЛЬНЫХ ЛЕНТАХ", ""]
    if n:
        share = 100.0 * k / n
        # Уилсон 95%
        import math
        z = 1.96
        p = k / n
        den = 1 + z * z / n
        cen = (p + z * z / (2 * n)) / den
        half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
        lo95, hi95 = max(0.0, cen - half), min(1.0, cen + half)
        lines += [
            f"  кварталов с ВИСЯКОМ на срезе (net_liq != net): {k} из {n} = "
            f"{share:.1f}% (Уилсон 95%: {100*lo95:.1f}%..{100*hi95:.1f}%)",
            f"  в месяц: {share/3:.1f}% "
            f"(95%: {100*lo95/3:.1f}%..{100*hi95/3:.1f}%)",
            f"  порог арифметики разорения p* = 5.6%/мес "
            f"(scripts/ruin_math.py, 4.5%/мес при потере 80% капитала)",
        ]
        if unjudged:
            lines.append(f"  строк, которые нечем судить (нет net/net_liq): "
                         f"{len(unjudged)} - они НЕ в знаменателе")
        # СВЕРКА, а не источник (T-054). Печатается всегда, в том числе когда
        # сверять нечем: «корзины не разобраны» обязано быть видно отдельным
        # числом, иначе оно снова притворится нулём висяков.
        lines += ["", "  СВЕРКА ПО КОРЗИНАМ (per_side, независимый источник):"]
        lines.append(f"    корзины разобраны: {len(crosschecked)} из {len(ok)} строк")
        if unmeasured:
            lines += [
                f"    корзины НЕ разобраны: {len(unmeasured)} строк - по ним "
                f"независимой сверки НЕТ.",
                "    Это не «висяков нет»: строки, записанные до 14.08.2026,",
                "    несут per_side {} рядом с сотнями сделок. Ровно эта подмена",
                "    и напечатала «0 из 18 = 0.0%» под порогом разорения.",
            ]
        if disagree:
            lines.append(f"    РАСХОЖДЕНИЕ с колонкой висяк: {len(disagree)} строк -")
            for r in sorted(disagree, key=lambda r: r["window"][0]):
                lines.append(
                    f"      {r['window'][0]}: колонка висяк "
                    f"{'ДА' if hang_from_column(r) else 'нет'}, per_side "
                    f"{'ДА' if hang_from_per_side(r) else 'нет'} "
                    f"(висяк {(r.get('hang') or 0):,.2f})")
        elif crosschecked:
            lines.append("    расхождений с колонкой висяк нет")
        lines += [
            "",
            "  СРАВНЕНИЕ С ДЕТРЕНДИРОВАННЫМ МИРОМ: блочный бутстреп того же",
            "  конфига по НЕДЕЛЬНЫМ блокам дал 0 висяков из 30, потому что",
            "  перестановка блоков уничтожает устойчивое направление. Разница",
            "  между этими двумя числами и есть вклад ТРЕНДА.",
        ]
        if liqs:
            lines += ["", "3. РАСПРЕДЕЛЕНИЕ net_liq ПО КВАРТАЛАМ", "",
                      f"  минимум  {liqs[0]:>12,.0f}",
                      f"  p10      {pct(liqs, 0.10):>12,.0f}",
                      f"  медиана  {pct(liqs, 0.50):>12,.0f}",
                      f"  p90      {pct(liqs, 0.90):>12,.0f}",
                      f"  максимум {liqs[-1]:>12,.0f}",
                      f"  в плюсе  {sum(1 for x in liqs if x > 0)} из {len(liqs)}"]
    lines += ["", "-" * 78, "", "ОГОВОРКИ", "",
              "  * выборка маленькая: кварталов единицы, доверительный",
              "    интервал широкий - это измерение порядка величины, а не",
              "    точная вероятность;",
              "  * конфиг заморожен и применён к чужим кварталам, в том числе",
              "    более ранним, чем его собственное обучающее окно;",
              "  * депозит фиксирован; на другом депозите стоп-аут меняет",
              "    судьбу тех же путей;",
              "  * кварталы НЕПЕРЕСЕКАЮЩИЕСЯ, но соседние - не независимые",
              "    наблюдения: режим тянется через границу квартала."]

    report = os.path.join(out_dir, "report.txt")
    with open(report, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    if not a.report_only:      # пересборка отчёта не трогает состояние прогона
        save()
    print("\n".join(lines[-24:]))
    print(f"\nотчёт -> {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
