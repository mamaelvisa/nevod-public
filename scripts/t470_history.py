# -*- coding: utf-8 -*-
"""T-470 п.3-4: ЧЕМПИОН НА ГОДАХ, КОТОРЫХ ОН НЕ ВИДЕЛ - ЛЕНТА DUKASCOPY ДО 2022, ГОД ЗА ГОДОМ.

ЗАЧЕМ. Чемпионы отобраны на 2022-06..2026-07. Четыре года - это одна-две настоящие беды на ногу,
и капитал, откалиброванный на них, ничего не знает о 2008, 2011, иене 2013 и марте 2020. Длинная
лента Dukascopy (для USDJPY с 2008) отвечает на вопрос ВНЕ ВЫБОРКИ ПО ВРЕМЕНИ: выжил бы тот же
конфиг и сколько капитала он бы попросил. Сверка на общем отрезке (T-470 п.2, FINDINGS T-470.1)
показала, что чужая лента держит знак и порядок, а деньги - в пределах 3% дохода и 7% пола.

КАК СЧИТАЕТСЯ. Каждый год - отдельный прогон с чистого старта (вся история разом в память не
лезет, и годовой срез - это и есть вопрос "что будет, если начать в этот год"). Окно тиков
склеивается из месячных кусков на 13 месяцев - декабрь прошлого года нужен прогреву ADX-гейта
(движок просит бары с date_from минус 17 дней); бары H1 строятся из тех же тиков. Прогон -
run_fixed_pass с require_cache=True, тот же рецепт, что у сверки п.2 и паспортов T-463.
КАПИТАЛ - та же мерка, что у планки (t215_plank.leg_row: капитал при стоп-ауте 50% из часовых
кривых), и эталон считается ЕЮ ЖЕ на ТОЙ ЖЕ ленте: прогон 2022-06..2026-07 на Dukascopy из
сверки п.2 (logs/t470_<SYM>_arms.json). Сравнивать с реестром (лента BrokerRа) было бы
смешать поставщика с эпохой.

    python -X utf8 scripts/t470_history.py --self-test
    python -X utf8 scripts/t470_history.py --symbol USDJPY --years 2008-2021
    python -X utf8 scripts/t470_history.py --symbol USDJPY --report
"""
# table:ok - годы одной ноги против эталона той же ленты, рычага нет
# netprofit:ok - доход по net_profit_liquidation (leg_row), net_profit не печатается
import argparse
import datetime as dt
import io
import json
import math
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CACHE = r"<DATA>\tick_cache_duka_hist"
DEPOSIT = 90000.0
FIRST_MONTH = "2008-01-01"          # the history starts here: no December before it
WARMUP_DAYS = 17                    # the engine asks bars from date_from minus 17 days
LOOKAHEAD_DAYS = 22                 # ... and up to date_to PLUS 21 days (the 2020 mini-run's CacheMiss:
                                    # "no cached H1 bars for USDJPY 2019-12-15 08:00..2021-01-22")
GRACE_DAYS = 21                     # the worker's tick window is [date_from, date_to + grace]
#: years left out of the table ON PURPOSE, with the reason printed in the report - a silent gap
#: in a year table reads as "nothing happened that year"
EXCLUDED = {2009: "у Dukascopy нет недели 12-19.06.2009 (161 ч без тиков, фид отдаёт пусто); "
                  "оператор 28.09: год выкинуть, а не принимать дыру"}
#: the hole is USDJPY's, not the feed's: GBPCHF 2008-2015 carries five holiday gaps and no June 2009 (28.09)
EXCLUDED_BY_SYMBOL = {"USDJPY": EXCLUDED}
CRISES = {2008: "Lehman, осень", 2010: "флэш-крэш, май", 2011: "интервенции BoJ, август-октябрь",
          2013: "абэномика, иена -20%", 2015: "франк 15.01, август", 2016: "брексит, июнь",
          2020: "ковид, март"}
CRISES_BY_SYMBOL = {"USDJPY": CRISES,
                    "GBPCHF": {2008: "Lehman, осень", 2011: "бегство в франк, август; потолок SNB 06.09",
                               2015: "отмена потолка SNB 15.01", 2016: "брексит, июнь", 2020: "ковид, март"}}


def excluded(sym: str) -> dict:
    return EXCLUDED_BY_SYMBOL.get(sym.upper(), {})


def crises_of(sym: str) -> dict:
    return CRISES_BY_SYMBOL.get(sym.upper(), CRISES)


def conv_pair(sym: str) -> str:
    """The pair the worker reads to turn the symbol's profit into USD - USDCHF for GBPCHF - by the worker's own
    rule (basket_builder.conversion_rule_for_currency, as in optimize_supervisor_config_fast._conversion_pair_for);
    None when that pair is the symbol itself (USDJPY) or the profit is already USD. Its slice has to be merged and
    signed in the same Dukascopy cache: the worker loads it from there with require_cache (28.09, GBPCHF)."""
    from python_bridge import symbol_spec
    from python_bridge.basket_builder import conversion_rule_for_currency
    rule = conversion_rule_for_currency(symbol_spec.load(sym).currency_profit)
    return rule[0] if rule and rule[0] != sym.upper() else None


def part_path(sym: str) -> str:
    return os.path.join(ROOT, "logs", "t470_hist_%s.json" % sym)


def out_path(sym: str, ext: str) -> str:
    return os.path.join(ROOT, "docs", "reports", "T470_history_%s.%s" % (sym, ext))


def windows(year: int) -> tuple:
    """(run_from, run_to, merge_from, merge_to) of one year. The tick window runs from the December
    before (the ADX warm-up) to February 1 after (the engine's bar look-ahead). 2008 starts on 02-01:
    the history has no December 2007, so January 2008 is spent on the warm-up."""
    run_from = dt.date(year, 1, 1) if year > 2008 else dt.date(2008, 2, 1)
    run_to = dt.date(year + 1, 1, 1)
    merge_from = dt.date(year - 1, 12, 1) if year > 2008 else dt.date(2008, 1, 1)
    return run_from, run_to, merge_from, dt.date(year + 1, 2, 1)


def prep(sym: str, year: int) -> None:
    """The 13-month tick window and the H1 bars of one year, in the Dukascopy cache."""
    from python_bridge import tick_cache
    run_from, run_to, m_from, m_to = windows(year)
    env = dict(os.environ, NEVOD_TICK_CACHE_DIR=CACHE)
    lo = dt.datetime.combine(m_from, dt.time())
    hi = dt.datetime.combine(m_to, dt.time())
    if tick_cache._find_covering_window(sym, lo, hi, CACHE) is None:
        r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "duka_merge_window.py"),
                            sym, str(m_from), str(m_to), "--cache-dir", CACHE], env=env)
        if r.returncode != 0:
            raise SystemExit("[история] склейка %s %s..%s не прошла" % (sym, m_from, m_to))
    b_from = run_from - dt.timedelta(days=WARMUP_DAYS)
    b_to = run_to + dt.timedelta(days=LOOKAHEAD_DAYS)
    bars = tick_cache._rate_cache_path(sym, "H1", dt.datetime.combine(b_from, dt.time()),
                                       dt.datetime.combine(b_to, dt.time()), CACHE)
    if not os.path.exists(bars):
        t_from = max(m_from, b_from - dt.timedelta(days=2))
        r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "duka_build_rates.py"),
                            sym, str(b_from), str(b_to), "--ticks-from", str(t_from), "--ticks-to", str(b_to)], env=env)
        if r.returncode != 0:
            raise SystemExit("[история] бары %s %s..%s не построены" % (sym, b_from, b_to))
    sign_slice(sym, run_from, run_to + dt.timedelta(days=GRACE_DAYS))
    conv = conv_pair(sym)
    if conv:
        if tick_cache._find_covering_window(conv, lo, hi, CACHE) is None:
            r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "duka_merge_window.py"),
                                conv, str(m_from), str(m_to), "--cache-dir", CACHE], env=env)
            if r.returncode != 0:
                raise SystemExit("[история] склейка пары конверсии %s %s..%s не прошла" % (conv, m_from, m_to))
        sign_slice(conv, run_from, run_to + dt.timedelta(days=GRACE_DAYS))


def _ts(x) -> float:
    return dt.datetime.fromisoformat(str(x)[:19]).timestamp()


def inherit_from(sym: str, a, b, gaps: list) -> str:
    """Name of a SIGNED slice or window that covers [a, b] and whose holes contain every hole of this slice,
    else None (28.09, the crisis gauntlet cuts 20 windows out of signed ones - asking the feed again for holes
    already asked would only repeat the same empty answers). Edge holes at this slice's own boundaries count
    as covered when the parent has a hole there too; a hole the parent does not have means the parent had
    TICKS there, and then the slice is not a subset - it goes to the feed."""
    import glob as _g
    import json as _j
    best = None
    for qp in _g.glob(os.path.join(CACHE, "%s_20*_*.parquet.quality.json" % sym)):
        try:
            with io.open(qp, encoding="utf-8") as f:
                pq = _j.load(f)
        except Exception:                                             # noqa: BLE001
            continue
        if not pq.get("verified"):
            continue
        try:
            p0 = dt.datetime.fromisoformat(str(pq["date_from"])[:19])
            p1 = dt.datetime.fromisoformat(str(pq["date_to"])[:19])
        except Exception:                                             # noqa: BLE001
            continue
        if not (p0 <= a and p1 >= b) or (p0 == a and p1 == b):
            continue
        spans = [(_ts(g["start"]) - 1.0, _ts(g["end"]) + 1.0) for g in (pq.get("gaps") or [])]
        if all(any(s0 <= _ts(g["start"]) + 1.0 and _ts(g["end"]) - 1.0 <= s1 for s0, s1 in spans)
               or (g.get("edge") and any(s0 < _ts(g["end"]) and _ts(g["start"]) < s1 for s0, s1 in spans))
               for g in gaps):
            span = (p1 - p0).total_seconds()
            if best is None or span < best[0]:
                best = (span, os.path.basename(qp).replace(".quality.json", ""))
    return best[1] if best else None


def sign_slice(sym: str, d0, d1) -> None:
    """THE SLICE THE RUN READS gets its parent's procedure (28.09 08:19: the 2008 run stopped on it).

    The worker cuts an exact window [run_from, run_to + grace] out of the signed merge window and
    writes the slice its OWN quality report, unsigned - and that report carried two one-hour holes
    the parent's list did not (2008-05-20 and 2008-10-29, 02:00). So the slice is NOT signed by
    inheritance: its empty hours are asked from the feed (duka_repair_gaps.repair - the repair the
    operator approved on 28.09) and only then stamped, never with allow_large."""
    from python_bridge import tick_cache
    import duka_repair_gaps as R
    a, b = (dt.datetime.combine(x, dt.time()) for x in (d0, d1))
    tick_cache.load_or_fetch_mmap(sym, a, b, cache_dir=CACHE, require_cache=True)
    q = tick_cache.load_quality(sym, a, b, CACHE)
    if q is None or q.get("verified") or not (q.get("gaps") or []):
        return
    parent = inherit_from(sym, a, b, q.get("gaps") or [])
    if parent:
        tick_cache.mark_verified(sym, a, b, cache_dir=CACHE,
                                 verified_by="унаследовано от %s: дыры среза - подмножество дыр подписанного родителя; " % parent
                                 + VERIFIED_BY)
        print("[срез] %s %s..%s: дыр %d, подпись унаследована от %s" % (sym, d0, d1, len(q.get("gaps") or []), parent),
              flush=True)
        return
    print("[срез] %s %s..%s: дыр %d, не подписан - переспрашиваю фид и подписываю"
          % (sym, d0, d1, len(q.get("gaps") or [])), flush=True)
    # TWO passes like the parents' (VERIFIED_BY): hours the feed REFUSED were not answered at all, and
    # signing them after one pass would stamp "asked, empty" on hours nobody asked (2008: 7 refused)
    R.repair_until_answered(sym, a, b, CACHE)            # raises while the feed still REFUSES hours: no stamp on them
    if verify_window(sym, str(d0), str(d1)) != 0:
        raise SystemExit("[история] срез %s %s..%s не подписан" % (sym, d0, d1))


VERIFIED_BY = ("T-470 28.09: дыры Dukascopy переспрошены у фида (duka_repair_gaps.py, два прохода); "
               "часы, по которым фид отдаёт пусто, приняты как пробелы поставщика - решение оператора 28.09 "
               "('докачиваем и чиним'); крупные дыры не принимаются, год с такой дырой выкидывается (2009)")


def verify_window(sym: str, d0: str, d1: str) -> int:
    """Stamp one merged Dukascopy window as reviewed - NEVER with allow_large: a window holding an
    oversized hole is refused, and the year behind it goes to EXCLUDED instead (operator 28.09)."""
    from python_bridge import tick_cache
    a = dt.datetime.strptime(d0, "%Y-%m-%d")
    b = dt.datetime.strptime(d1, "%Y-%m-%d")
    q = tick_cache.load_quality(sym, a, b, CACHE)
    if q is None:
        print("[проверка] %s %s..%s: окна нет" % (sym, d0, d1))
        return 2
    try:
        tick_cache.mark_verified(sym, a, b, cache_dir=CACHE, verified_by=VERIFIED_BY)
    except Exception as e:                                          # LargeHoleError and kin
        print("[проверка] %s %s..%s: ОТКАЗ - %s" % (sym, d0, d1, str(e)[:200]))
        return 3
    print("[проверка] %s %s..%s: подписано, дыр %d, плохих данных %s%%"
          % (sym, d0, d1, len(q.get("gaps") or []), q.get("bad_data_percent")))
    return 0


def payload_of(sink: dict, metrics: dict, d0: str, d1: str) -> dict:
    return {"metrics": metrics, "hourly_curves": metrics.get("hourly_curves") or sink.get("hourly_curves"),
            "stop_out": sink.get("stop_out"), "date_from": d0, "date_to": d1}


def summarize(sym: str, payload: dict) -> dict:
    """The plank's own row for one run (capital at stop-out 50% from the hourly curves)."""
    import t215_plank as P
    r = P.leg_row(sym, {}, {"payload": payload}, None)
    keep = ("income", "years", "floor_engine", "floor_curve", "margin_peak", "capital_so50",
            "trades", "cycles", "longest_basket_days", "hang_depth_max", "stop_out", "p_star_month")
    return {k: r.get(k) for k in keep}


def piggy_of(curves: dict, cycles: list) -> float:
    """THE PROJECT'S MONEY RULE (CLAUDE.md, 25.09): the least capital with which the piggy machine
    (t268.withdrawal_machine, mode tp) lives through the run - bisection on the machine itself
    (t354_short_ladder.piggy_capital), no second copy of the rule here. П.3 of T-470 asks for the
    floor BY THE PIGGY; the plank's so50 capital stays beside it as the old yardstick."""
    import t354_short_ladder as S
    if not curves or not isinstance(cycles, list) or not cycles:       # metrics carry the COUNT under the same key
        return None
    need = S.piggy_capital(S.leg_of({"payload": {"hourly_curves": curves, "cycles": cycles}}))
    # CEIL, not round: the bisection returns the ALIVE side and rounding it to the nearest dollar can land BELOW the
    # threshold - a capital that then dies (cloud review 29.09, T-485.7). The value is the least whole-dollar capital.
    return need if math.isinf(need) else float(math.ceil(need))


def run_year(sym: str, year: int) -> dict:
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    import t470_tape_overlap as O
    cat, rid = O.champion(sym)
    run_from, run_to, _mf, _mt = windows(year)
    t0 = time.time()
    sink = {}
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog", cat)), rid, sym, DEPOSIT, "none",
                       date_from=str(run_from), date_to=str(run_to), save=False, require_cache=True,
                       cache_dir=CACHE, sink=sink)
    row = summarize(sym, payload_of(sink, m, str(run_from), str(run_to)))
    row.update(year=year, window="%s..%s" % (run_from, run_to), ticks=sink.get("tick_count"),
               seconds=round(time.time() - t0, 1),
               capital_piggy=piggy_of(sink.get("hourly_curves") or m.get("hourly_curves"),
                                      sink.get("cycles") if isinstance(sink.get("cycles"), list) else m.get("cycles")))
    print("[история] %s %d: доход %.0f, капитал %.0f, сделок %s, стоп-аут %s, %.0f с" % (
        sym, year, row["income"], row["capital_so50"] or 0.0, row["trades"], row["stop_out"], row["seconds"]), flush=True)
    return row


def reference(sym: str) -> dict:
    """The same yardstick on the SAME tape for 2022-06..2026-07: the foreign arm of the п.2 overlap."""
    p = os.path.join(ROOT, "logs", "t470_%s_arms.json" % sym)
    if not os.path.exists(p):
        return {}
    arm = json.load(io.open(p, encoding="utf-8")).get("чужая лента") or {}
    m = arm.get("metrics") or {}
    row = summarize(sym, payload_of({"stop_out": m.get("stop_out")}, m, "2022-06-01", "2026-07-15"))
    cyc = arm.get("cycles") if isinstance(arm.get("cycles"), list) else m.get("cycles")
    row["capital_piggy"] = piggy_of(m.get("hourly_curves"), cyc)
    return row


def render(sym: str, rows: list, ref: dict) -> str:
    import provenance
    import t470_tape_overlap as O
    cat, rid = O.champion(sym)
    L = ["T-470 п.3-4: %s - ЧЕМПИОН НА ГОДАХ ДО 2022, ЛЕНТА DUKASCOPY, КАЖДЫЙ ГОД С ЧИСТОГО СТАРТА" % sym,
         provenance.stamp(profile="рецепт run_fixed_pass: своп+комиссия, стоп-аут+обрезка, 0/0 задержка, плечо 1:500",
                          units={"лет": len(rows), "депозит": int(DEPOSIT), "деньги": "USD"},
                          window="%s..%s" % (rows[0]["window"].split("..")[0], rows[-1]["window"].split("..")[1]) if rows else "-",
                          source="чемпион %s (%s), отобран на 2022-06..2026-07; лента Dukascopy %s" % (rid, cat, CACHE)),
         "копилка - наименьший капитал, с которым машина копилки (t268, правило денег проекта) доживает год;",
         "so50 - прежняя мерка планки (стоп-аут 50%, из часовых кривых); эталон - те же мерки на той же ленте 2022-06..2026-07",
         "своп и комиссия - по нынешней спецификации счёта: ставки тех лет другие, это часть модели, а не лента",
         ""]
    L.append("  %-5s %9s %9s %9s %9s %8s %8s %7s %7s  %s" % ("год", "доход", "копилка", "so50", "пол", "сделок",
                                                              "циклов", "дольше", "стоп", "беда года"))
    for r in rows:
        L.append("  %-5d %9.0f %9s %9.0f %9.0f %8d %8d %6.0fд %7s  %s" % (
            r["year"], r["income"], "-" if r.get("capital_piggy") is None else "%.0f" % r["capital_piggy"],
            r["capital_so50"] or 0.0, r["floor_curve"] or 0.0, r["trades"], r["cycles"],
            r["longest_basket_days"] or 0.0, "ДА" if r["stop_out"] else "-", crises_of(sym).get(r["year"], "")))
    if ref:
        L.append("  %-5s %9.0f %9s %9.0f %9.0f %8d %8d %6.0fд %7s  %s" % (
            "22-26", ref["income"], "-" if ref.get("capital_piggy") is None else "%.0f" % ref["capital_piggy"],
            ref["capital_so50"] or 0.0, ref["floor_curve"] or 0.0, ref["trades"], ref["cycles"],
            ref["longest_basket_days"] or 0.0, "ДА" if ref["stop_out"] else "-", "эталон: 4.1 года, та же лента"))
    for y, why in sorted(excluded(sym).items()):
        L.append("  %-5d ВЫКИНУТ: %s" % (y, why))
    L.append("")
    if rows and ref and ref.get("capital_so50"):
        # the piggy is the money rule; so50 stays as the old yardstick on its own line
        key = "capital_piggy" if ref.get("capital_piggy") and all(r.get("capital_piggy") for r in rows)             else "capital_so50"
        worst = max(rows, key=lambda r: r[key] or 0.0)
        k = (worst[key] or 0.0) / ref[key]
        dead = [r["year"] for r in rows if r["stop_out"]]
        neg = [r["year"] for r in rows if r["income"] < 0]
        over = [r["year"] for r in rows if (r[key] or 0.0) > 2.0 * ref[key]]
        L.append("КАПИТАЛ НА ДЛИННОЙ ИСТОРИИ (%s): худший год %d просит %.0f против %.0f эталона 2022-2026 - в %.2f раза;"
                 " больше двух эталонов - годы %s" % ("копилка" if key == "capital_piggy" else "so50", worst["year"],
                                                      worst[key] or 0.0, ref[key], k, ", ".join(map(str, over)) or "нет"))
        if key == "capital_piggy":
            w2 = max(rows, key=lambda r: r["capital_so50"] or 0.0)
            L.append("   та же мерка планки so50: худший год %d, %.0f против %.0f - в %.2f раза" % (
                w2["year"], w2["capital_so50"] or 0.0, ref["capital_so50"], (w2["capital_so50"] or 0.0) / ref["capital_so50"]))
        L.append("ГОДЫ СО СТОП-АУТОМ: %s; ГОДЫ В МИНУСЕ: %s" % (", ".join(map(str, dead)) or "нет",
                                                              ", ".join(map(str, neg)) or "нет"))
        L.append("ПРЕДСКАЗАНИЕ T-470 (2), ЗАПИСАНО 25.09: висяк глубже, чем в 2022-2026, и капитал больше чем вдвое - %s"
                 % ("СБЫЛОСЬ" if k > 2.0 else "НЕ СБЫЛОСЬ (по этой ноге)"))
    return "\n".join(L) + "\n"


def self_test() -> int:
    a = windows(2009)
    assert a == (dt.date(2009, 1, 1), dt.date(2010, 1, 1), dt.date(2008, 12, 1), dt.date(2010, 2, 1)), a
    assert a[1] + dt.timedelta(days=LOOKAHEAD_DAYS) < a[3], "the bar look-ahead must fit in the tick window"
    assert 2009 in EXCLUDED and "161" in EXCLUDED[2009], "the excluded year must carry its reason"
    # the June 2009 hole is USDJPY's; GBPCHF converts through USDCHF, USDJPY through itself (no second slice)
    assert 2009 in excluded("USDJPY") and excluded("GBPCHF") == {}
    assert conv_pair("GBPCHF") == "USDCHF" and conv_pair("USDJPY") is None and conv_pair("EURUSD") is None
    assert "SNB" in crises_of("GBPCHF")[2015] and crises_of("EURUSD") is CRISES
    b = windows(2008)
    assert b[0] == dt.date(2008, 2, 1) and b[2] == dt.date(2008, 1, 1), b
    rows = [dict(year=2009, window="2009-01-01..2010-01-01", income=100.0, capital_so50=500.0, floor_curve=300.0,
                 trades=10, cycles=10, longest_basket_days=3.0, stop_out=False),
            dict(year=2011, window="2011-01-01..2012-01-01", income=-50.0, capital_so50=1200.0, floor_curve=900.0,
                 trades=12, cycles=12, longest_basket_days=40.0, stop_out=True)]
    ref = dict(income=400.0, capital_so50=500.0, floor_curve=300.0, trades=40, cycles=40, longest_basket_days=5.0,
               stop_out=False)
    # render needs the registry and provenance; the arithmetic of its verdict is checked here
    worst = max(rows, key=lambda r: r["capital_so50"])
    assert worst["year"] == 2011 and abs(worst["capital_so50"] / ref["capital_so50"] - 2.4) < 1e-12
    print("t470_history self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--symbol", default="USDJPY")
    ap.add_argument("--years", default="2008-2021")
    ap.add_argument("--report", action="store_true", help="только отчёт из сохранённых лет")
    ap.add_argument("--rerun", action="store_true",
                    help="пересчитать и уже посчитанные годы (28.09: у старых строк не было капитала копилки)")
    ap.add_argument("--verify-window", nargs=2, metavar=("FROM", "TO"),
                    help="подписать склеенное окно символа после доборки (никогда не с крупной дырой)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.verify_window:
        return verify_window(a.symbol.upper(), a.verify_window[0], a.verify_window[1])
    sym = a.symbol.upper()
    part = part_path(sym)
    done = json.load(io.open(part, encoding="utf-8")) if os.path.exists(part) else {}
    if not a.report:
        y0, y1 = (int(x) for x in a.years.split("-"))
        for y in range(y0, y1 + 1):
            if y in excluded(sym) or (str(y) in done and not a.rerun):
                continue
            prep(sym, y)
            done[str(y)] = run_year(sym, y)
            io.open(part, "w", encoding="utf-8").write(json.dumps(done, ensure_ascii=False, indent=1, default=str))
    rows = [done[k] for k in sorted(done)]
    text = render(sym, rows, reference(sym))
    io.open(out_path(sym, "txt"), "w", encoding="utf-8").write(text)
    io.open(out_path(sym, "json"), "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1, default=str))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
