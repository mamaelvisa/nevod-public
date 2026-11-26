# -*- coding: utf-8 -*-
"""T-470 этап 2: КРИЗИСНЫЙ СТРЕСС-ТЕСТ - старые кризисы по одному, с разным грузом на входе.

ЗАКАЗ ОПЕРАТОРА 25.09 ("надергать кризисных кусков из прошлого и мучить бота на них"), ПРИНЯТ как стресс-тест:
выживание и капитал, НЕ оценка дохода и НЕ ранжирование. Три ловушки обходятся построением (crisis_gauntlet
задачи):
  * ШВЫ - каждый кризис отдельным прогоном с чистого старта, без склейки кусков;
  * ВЫХОД - окно идёт на четыре месяца от начала кризиса: меряются и дно, и восстановление;
  * ГРУЗ НА ВХОДЕ - старт за 0, 2, 4 и 8 недель до кризиса: бот входит в него с разным числом колен.
Мера на прогон - капитал копилки (наименьший, с которым машина t268 доживает окно; правило денег проекта),
мерка планки so50 рядом, самая глубокая корзина, самый долгий цикл, сделки, доход окна. Эталон - капитал
копилки того же чемпиона на всём окне отбора 2022-2026 на той же ленте (T470_history: 7 492).

Лента - Dukascopy (D:/Nevod_tick_cache_duka_hist), подписанные склейки 2008-2022 (T-470 п.3); каждый срез
воркера подписывается t470_history.sign_slice: сначала наследованием от подписанного родителя, иначе
переспросом фида (разрешение оператора 28.09 на починку USDJPY 2008-2021).

    python -X utf8 scripts/t470_gauntlet.py --self-test
    python -X utf8 scripts/t470_gauntlet.py --symbol USDJPY --mini     # один кризис, один сдвиг
    python -X utf8 scripts/t470_gauntlet.py --symbol USDJPY
"""
# table:ok - стресс-тест выживания и капитала одного чемпиона, рычага нет; вердикт - капитал против эталона
import argparse
import datetime as dt
import io
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

#: crisis -> (its first day, the end of the window: four months from the start). Names are unique across
#: symbols, and a name shared by two symbols is one window
CRISES_ALL = {
    "2008 Lehman": ("2008-09-15", "2009-01-15"),
    "2011 интервенции BoJ": ("2011-08-01", "2011-12-01"),
    "2011 бегство в франк и потолок SNB": ("2011-08-01", "2011-12-01"),
    "2015 август": ("2015-08-15", "2015-12-15"),
    "2015 отмена потолка SNB": ("2015-01-15", "2015-05-15"),
    "2016 брексит": ("2016-06-20", "2016-10-20"),
    "2020 ковид": ("2020-02-20", "2020-06-20"),
}
#: the symbol's OWN crises: the franc's 2011 and 15.01.2015 are GBPCHF's events, not USDJPY's (28.09)
CRISES_BY_SYMBOL = {
    "USDJPY": ("2008 Lehman", "2011 интервенции BoJ", "2015 август", "2016 брексит", "2020 ковид"),
    "GBPCHF": ("2008 Lehman", "2011 бегство в франк и потолок SNB", "2015 отмена потолка SNB", "2016 брексит",
               "2020 ковид"),
}
CRISES = {c: CRISES_ALL[c] for c in CRISES_BY_SYMBOL["USDJPY"]}


def crises(sym: str) -> dict:
    return {c: CRISES_ALL[c] for c in CRISES_BY_SYMBOL.get(sym, CRISES_BY_SYMBOL["USDJPY"])}
#: widest first: every next slice is a sub-window of the previous, so its signature is inherited
SHIFTS_W = (8, 4, 2, 0)
#: WHERE THE CAPITAL IS SET is asked of the machine: the hour at which it dies with this share of the found
#: capital is the event that binds it (the bisection leaves the dead bound within 1e-5 of the live one)
BIND_SHARE = 0.999
#: a crisis EXPLAINS its year when its worst cell asks at least this share of the year's capital
EXPLAINS = 0.67


def part_path(sym: str) -> str:
    return os.path.join(ROOT, "logs", "t470_gauntlet_%s.json" % sym)


def out_path(sym: str, ext: str) -> str:
    return os.path.join(ROOT, "docs", "reports", "T470_gauntlet_%s.%s" % (sym, ext))


def window(crisis: str, shift_w: int) -> tuple:
    c0, c1 = CRISES_ALL[crisis]
    start = dt.date.fromisoformat(c0) - dt.timedelta(weeks=shift_w)
    return start, dt.date.fromisoformat(c1)


def ensure_window(sym: str, d_from: dt.date, d_to: dt.date) -> None:
    """A tick window covering [d_from, d_to] in the Dukascopy cache, glued from the monthly files when none
    exists (28.09: the 2015 SNB crisis started 8 weeks early needs 2014-11..2015-06, across the history's
    2008-2015 and 2015-2022 merges, and the GBPCHF gauntlet stopped on it). Whole months around the span, the
    same duka_merge_window the yearly prep uses; the run's own slice is then signed by sign_slice as always."""
    import t470_history as H
    from python_bridge import tick_cache
    lo, hi = (dt.datetime.combine(x, dt.time()) for x in (d_from, d_to))
    if tick_cache._find_covering_window(sym, lo, hi, H.CACHE) is not None:
        return
    m_from = d_from.replace(day=1)
    m_to = (d_to.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    env = dict(os.environ, NEVOD_TICK_CACHE_DIR=H.CACHE)
    print("[стресс] окна %s %s..%s нет - клею из месячных файлов %s..%s" % (sym, d_from, d_to, m_from, m_to),
          flush=True)
    r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "duka_merge_window.py"),
                        sym, str(m_from), str(m_to), "--cache-dir", H.CACHE], env=env)
    if r.returncode != 0:
        raise SystemExit("[стресс] склейка %s %s..%s не прошла" % (sym, m_from, m_to))


def ensure_bars(sym: str, run_from: dt.date, run_to: dt.date) -> None:
    import t470_history as H
    from python_bridge import tick_cache
    b_from = run_from - dt.timedelta(days=H.WARMUP_DAYS)
    b_to = run_to + dt.timedelta(days=H.LOOKAHEAD_DAYS)
    ensure_window(sym, b_from - dt.timedelta(days=2), b_to)     # ticks for the bars AND the run's slice
    bars = tick_cache._rate_cache_path(sym, "H1", dt.datetime.combine(b_from, dt.time()),
                                       dt.datetime.combine(b_to, dt.time()), H.CACHE)
    if os.path.exists(bars):
        return
    env = dict(os.environ, NEVOD_TICK_CACHE_DIR=H.CACHE)
    t_from = b_from - dt.timedelta(days=2)
    r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "duka_build_rates.py"),
                        sym, str(b_from), str(b_to), "--ticks-from", str(t_from), "--ticks-to", str(b_to)], env=env)
    if r.returncode != 0:
        raise SystemExit("[стресс] бары %s %s..%s не построены" % (sym, b_from, b_to))


def _utc(epoch) -> str:
    return dt.datetime.fromtimestamp(int(epoch), dt.timezone.utc).strftime("%Y-%m-%d %H:00") if epoch else None


def where_set(curves: dict, cycles: list, machine=None) -> dict:
    """THE PIGGY CAPITAL AND THE EVENT THAT SETS IT, asked of the machine itself and not of the calendar
    (28.09: the year 2011 asked 22 367 while its August crisis asked at most 6 586 - so something else in the
    year set it). The capital is the bisection of t354.piggy_capital; the event is the hour at which the same
    machine dies with BIND_SHARE of it. The deepest cycle is printed beside it."""
    import t354_short_ladder as S
    if machine is None:
        import t268_mutual_aid as M
        machine = lambda legs, capital: M.withdrawal_machine(legs, capital=capital, mode="tp")   # noqa: E731
    out = {"capital_piggy": None, "bind_at": None, "binding_cycle": None}
    if not curves or not isinstance(cycles, list) or not cycles:
        return out
    leg = S.leg_of({"payload": {"hourly_curves": curves, "cycles": cycles}})
    cap = S.piggy_capital(leg, machine=machine)
    out["capital_piggy"] = round(cap, 0)
    bind = None
    if cap and cap != float("inf"):
        bind = machine({"X": leg}, BIND_SHARE * cap).get("dead_at")
        out["bind_at"] = _utc(bind)
    # THE BASKET THAT SETS IT: the deepest cycle open at the binding hour (the whole card's deepest when the
    # hour is unknown) - every year reaches the depth cap, so "the deepest of the year" names nothing
    def live(c):
        o, e = S._ep(c.get("open_time")), S._ep(c.get("close_time")) if c.get("closed") else None
        return bind is not None and o is not None and o <= bind and (e is None or e >= bind)
    pool = [c for c in cycles if live(c)] or cycles
    b = max(pool, key=lambda c: (int(c.get("levels") or 0), -(S._ep(c.get("open_time")) or 0)))
    out["binding_cycle"] = {"levels": int(b.get("levels") or 0),
                            "side": {1: "buy", -1: "sell"}.get(b.get("direction"), "?"),
                            "open": str(b.get("open_time") or "")[:10],
                            "close": str(b.get("close_time") or "")[:10] if b.get("closed") else None,
                            "at_bind": pool is not cycles}
    return out


def _run(sym: str, run_from: dt.date, run_to: dt.date) -> dict:
    """One clean-start run of the champion on the Dukascopy tape, the bars built and the slice signed first."""
    import t470_history as H
    import t470_tape_overlap as O
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    ensure_bars(sym, run_from, run_to)
    H.sign_slice(sym, run_from, run_to + dt.timedelta(days=H.GRACE_DAYS))
    conv = H.conv_pair(sym)
    if conv:                        # GBPCHF reads USDCHF from the same cache: its slice is signed the same way
        ensure_window(conv, run_from, run_to + dt.timedelta(days=H.GRACE_DAYS))
        H.sign_slice(conv, run_from, run_to + dt.timedelta(days=H.GRACE_DAYS))
    cat, rid = O.champion(sym)
    t0 = time.time()
    sink = {}
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog", cat)), rid, sym, H.DEPOSIT, "none",
                       date_from=str(run_from), date_to=str(run_to), save=False, require_cache=True,
                       cache_dir=H.CACHE, sink=sink)
    row = H.summarize(sym, H.payload_of(sink, m, str(run_from), str(run_to)))
    cyc = sink.get("cycles") if isinstance(sink.get("cycles"), list) else []
    row.update(window="%s..%s" % (run_from, run_to),
               depth_max=max((int(c.get("levels") or 0) for c in cyc), default=0))
    row.update(where_set(sink.get("hourly_curves") or m.get("hourly_curves"), cyc))
    row["seconds"] = round(time.time() - t0, 1)
    return row


def run_cell(sym: str, crisis: str, shift_w: int) -> dict:
    run_from, run_to = window(crisis, shift_w)
    row = _run(sym, run_from, run_to)
    row.update(crisis=crisis, shift_w=shift_w)
    print("[стресс] %s %s, старт за %d нед: копилка %s (задана %s), so50 %.0f, глубина %d, доход %.0f, %.0f с" % (
        sym, crisis, shift_w, row["capital_piggy"], row["bind_at"], row["capital_so50"] or 0.0, row["depth_max"],
        row["income"], row["seconds"]), flush=True)
    return row


def run_year(sym: str, year: int) -> dict:
    """The crisis's whole calendar year through the SAME path - its capital must repeat the T470_history number
    to the unit (a free determinism check), and its binding event says whether the crisis set it."""
    import t470_history as H
    run_from, run_to, _mf, _mt = H.windows(year)
    H.prep(sym, year)
    row = _run(sym, run_from, run_to)
    row["year"] = year
    print("[стресс] %s год %d: копилка %s (задана %s), глубина %d, %.0f с" % (
        sym, year, row["capital_piggy"], row["bind_at"], row["depth_max"], row["seconds"]), flush=True)
    return row


def crisis_year(crisis: str) -> int:
    return int(CRISES_ALL[crisis][0][:4])


def inside(stamp: str, crisis: str) -> bool:
    """Does the binding hour fall in the crisis's WIDEST window (the earliest start of the gauntlet)?"""
    if not stamp:
        return False
    lo, hi = window(crisis, max(SHIFTS_W))
    return lo <= dt.date.fromisoformat(stamp[:10]) <= hi


def year_block(rows: list, years: dict, hist: dict) -> list:
    """WHERE THE YEAR'S CAPITAL IS SET: the crisis explains its year when its worst cell asks EXPLAINS of the
    year's capital; the year's binding hour, asked of the machine, says so independently."""
    L = ["", "ГДЕ ЗАДАН КАПИТАЛ ГОДА (час гибели машины копилки с %.1f%% найденного капитала - событие, которое его"
         % (100.0 * BIND_SHARE), "задаёт; кризис объясняет год, если его худшая клетка просит не меньше %.0f%% копилки года)"
         % (100.0 * EXPLAINS),
         "  %-22s %9s %9s %16s %8s %9s %16s %6s  %s" % ("кризис", "год", "повтор", "задан год", "в окне", "клетка",
                                                        "задана клетка", "доля", "вывод")]
    for c in dict.fromkeys(r["crisis"] for r in rows):
        cells = [r for r in rows if r["crisis"] == c and r.get("capital_piggy")]
        y = years.get(crisis_year(c)) or {}
        if not cells or not y.get("capital_piggy"):
            continue
        worst = max(cells, key=lambda r: r["capital_piggy"])
        share = worst["capital_piggy"] / y["capital_piggy"]
        h = (hist.get(str(crisis_year(c))) or {}).get("capital_piggy")
        d = y.get("binding_cycle") or {}
        verdict = year_verdict(c, y.get("bind_at"), d.get("open"), share)
        L.append("  %-22s %9.0f %9s %16s %8s %9.0f %16s %6.2f  %s" % (
            c, y["capital_piggy"], "%.0f" % h if h else "-", y.get("bind_at") or "-",
            "да" if inside(y.get("bind_at"), c) else "НЕТ", worst["capital_piggy"], worst.get("bind_at") or "-",
            share, verdict))
        if d:
            L.append("  %-22s корзина, задавшая капитал года: %d колен, %s, открыта %s, %s" % (
                "", d.get("levels") or 0, d.get("side") or "?", d.get("open") or "?",
                "закрыта %s" % d["close"] if d.get("close") else "не закрыта в прогоне"))
    return L


def year_verdict(crisis: str, bind_at: str, opened: str, share: float) -> str:
    """Three answers, not two (28.09, 2011): the year's event can sit INSIDE the crisis window while the basket
    that makes it expensive was opened long before the gauntlet's widest start - then the load at entry decides."""
    lo, hi = window(crisis, max(SHIFTS_W))
    if not bind_at:
        return "-"
    if dt.date.fromisoformat(bind_at[:10]) > dt.date(crisis_year(crisis) + 1, 1, 1):
        # 2020: the hour is in the January grace tail, but the basket was opened INSIDE the covid window and
        # hung for nine months - the four-month window cuts its tail off, it does not miss the crisis
        if opened and lo <= dt.date.fromisoformat(opened) <= hi:
            return "КОРЗИНА КРИЗИСА (открыта %s) ВИСИТ ДО ДОВОДКИ ПОСЛЕ КОНЦА ГОДА" % opened
        return "ГОД ЗАДАН ПОСЛЕ СВОЕГО КОНЦА, в хвосте доводки корзин"
    if not inside(bind_at, crisis):
        return "ГОД ЗАДАН ВНЕ КРИЗИСА"
    if share >= EXPLAINS:
        return "кризис задаёт год"
    if opened and dt.date.fromisoformat(opened) < lo:
        return "кризис, но корзина старше %d недель до него" % ((dt.date.fromisoformat(CRISES_ALL[crisis][0])
                                                                 - dt.date.fromisoformat(opened)).days // 7)
    return "кризис не задаёт год"


def render(sym: str, rows: list, ref: float, years: dict = None, hist: dict = None) -> str:
    import provenance
    import t470_history as H
    import t470_tape_overlap as O
    cat, rid = O.champion(sym)
    L = ["T-470 ЭТАП 2: %s - КРИЗИСНЫЙ СТРЕСС-ТЕСТ, КАЖДЫЙ КРИЗИС С ЧИСТОГО СТАРТА И С РАЗНЫМ ГРУЗОМ НА ВХОДЕ" % sym,
         provenance.stamp(profile="рецепт run_fixed_pass: своп+комиссия, стоп-аут+обрезка, 0/0 задержка, плечо 1:500",
                          units={"кризисов": len(crises(sym)), "сдвигов": len(SHIFTS_W), "депозит": int(H.DEPOSIT)},
                          window="кризисы 2008-2020, окно 4 месяца от начала кризиса плюс сдвиг старта",
                          source="чемпион %s (%s); лента Dukascopy %s" % (rid, cat, H.CACHE)),
         "копилка - наименьший капитал, с которым машина копилки (t268) доживает окно; эталон - копилка всего окна",
         "отбора 2022-2026 на той же ленте: %.0f. Стресс-тест выживания и капитала, НЕ оценка дохода." % ref, ""]
    L.append("  %-22s %6s %9s %8s %16s %8s %7s %7s %9s %7s  %s" % (
        "кризис", "старт", "копилка", "x эталон", "задана", "so50", "глуб.", "дольше", "доход", "сделок", "окно"))
    for r in rows:
        cp = r.get("capital_piggy") or 0.0
        L.append("  %-22s %4dн %9.0f %8.2f %16s %8.0f %7d %6.0fд %9.0f %7s  %s" % (
            r["crisis"], r["shift_w"], cp, cp / ref if ref else 0.0, r.get("bind_at") or "-", r["capital_so50"] or 0.0,
            r["depth_max"], r["longest_basket_days"] or 0.0, r["income"], r.get("trades") or "-", r["window"]))
    if rows:
        worst = max(rows, key=lambda r: r.get("capital_piggy") or 0.0)
        L.append("")
        L.append("ХУДШАЯ КЛЕТКА: %s, старт за %d нед - копилка %.0f, в %.2f раза больше эталона" % (
            worst["crisis"], worst["shift_w"], worst.get("capital_piggy") or 0.0,
            (worst.get("capital_piggy") or 0.0) / ref if ref else 0.0))
        for c in crises(sym):
            v = [r.get("capital_piggy") or 0.0 for r in rows if r["crisis"] == c]
            if len(v) > 1 and min(v) > 0:
                L.append("  %-22s разброс по сдвигу старта: %.0f..%.0f, в %.2f раза" % (c, min(v), max(v), max(v) / min(v)))
    if years:
        L += year_block(rows, years, hist or {})
    return "\n".join(L) + "\n"


def self_test() -> int:
    a = window("2008 Lehman", 8)
    assert a == (dt.date(2008, 7, 21), dt.date(2009, 1, 15)), a
    assert window("2020 ковид", 0) == (dt.date(2020, 2, 20), dt.date(2020, 6, 20))
    assert SHIFTS_W == tuple(sorted(SHIFTS_W, reverse=True)), "widest first - the inheritance depends on it"
    for c, (c0, c1) in CRISES_ALL.items():
        s, e = window(c, max(SHIFTS_W))
        assert s.year >= 2008 and e > s and not (dt.date(2009, 6, 12) <= e <= dt.date(2009, 7, 15)), c
    # the franc's own events belong to GBPCHF; a symbol without its own list gets USDJPY's; a crisis year is unique
    assert "2015 отмена потолка SNB" in crises("GBPCHF") and "2015 август" not in crises("GBPCHF")
    assert crises("EURUSD") == crises("USDJPY") == CRISES and all(len(v) == 5 for v in CRISES_BY_SYMBOL.values())
    for sym in CRISES_BY_SYMBOL:
        ys = [crisis_year(c) for c in crises(sym)]
        assert len(ys) == len(set(ys)), sym
    # WHERE THE CAPITAL IS SET on a known path: margin 100 every hour, floating -1000 at 03:00 and -500 at
    # 06:00, stop-out 50% - the capital is 1050 and the machine with 99.9% of it dies at 03:00, not at 06:00
    e0 = int(dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    fl = [0, 0, 0, -1000, 0, 0, -500, 0, 0, 0]
    curves = {"long": {"hour_epoch": [e0 + 3600 * i for i in range(10)], "floating_close": fl,
                       "margin_close": [100.0] * 10}, "short": {}}
    cyc = [{"closed": True, "profit": 10.0, "open_time": "2020-01-01 00:00:00", "close_time": "2020-01-01 01:00:00",
            "levels": 1, "direction": 1},
           {"closed": True, "profit": 5.0, "open_time": "2020-01-01 02:00:00", "close_time": "2020-01-01 08:00:00",
            "levels": 4, "direction": -1},
           {"closed": True, "profit": 1.0, "open_time": "2020-01-01 07:00:00", "close_time": "2020-01-01 09:00:00",
            "levels": 9, "direction": 1}]
    w = where_set(curves, cyc)
    assert abs(w["capital_piggy"] - 1050.0) <= 1.0, w
    assert w["bind_at"] == "2020-01-01 03:00", w
    # the basket open AT the binding hour, not the deepest of the card (levels 9 opened after it)
    assert w["binding_cycle"] == {"levels": 4, "side": "sell", "open": "2020-01-01", "close": "2020-01-01",
                                  "at_bind": True}, w
    assert where_set({}, cyc)["bind_at"] is None and where_set(curves, 3)["capital_piggy"] is None
    assert crisis_year("2016 брексит") == 2016 and inside("2016-06-24 07:00", "2016 брексит")
    assert not inside("2011-03-17 12:00", "2011 интервенции BoJ") and not inside(None, "2008 Lehman")
    # the three answers of the year block, on the 28.09 USDJPY numbers
    assert year_verdict("2008 Lehman", "2008-10-24 12:00", "2008-10-01", 1.01) == "кризис задаёт год"
    assert year_verdict("2011 интервенции BoJ", "2011-10-30 23:00", "2011-04-07", 0.29).startswith("кризис, но корзина старше 16")
    assert year_verdict("2020 ковид", "2021-01-05 21:00", "2020-11-02", 0.53).startswith("ГОД ЗАДАН ПОСЛЕ")
    assert year_verdict("2020 ковид", "2021-01-05 21:00", "2020-03-25", 0.53).startswith("КОРЗИНА КРИЗИСА (открыта 2020-03-25)")
    assert year_verdict("2016 брексит", "2016-12-01 10:00", "2016-11-20", 0.30) == "ГОД ЗАДАН ВНЕ КРИЗИСА"
    print("t470_gauntlet self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--symbol", default="USDJPY")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--rebind", action="store_true", help="re-run the cells counted before the binding hour existed")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    import t470_history as H
    sym = a.symbol.upper()
    part = part_path(sym)
    done = json.load(io.open(part, encoding="utf-8")) if os.path.exists(part) else {}
    cells = [(c, s) for c in crises(sym) for s in SHIFTS_W]
    if a.mini:
        cells = [("2020 ковид", 8)]

    def save():
        io.open(part, "w", encoding="utf-8").write(json.dumps(done, ensure_ascii=False, indent=1, default=str))
    if not a.report:
        for c, s in cells:
            key = "%s|%d" % (c, s)
            if key in done and not (a.rebind and "binding_cycle" not in done[key]):
                continue
            done[key] = run_cell(sym, c, s)
            save()
        for y in ([] if a.mini else sorted({crisis_year(c) for c in crises(sym)})):
            key = "год|%d" % y
            if key not in done or (a.rebind and "binding_cycle" not in done[key]):
                done[key] = run_year(sym, y)
                save()
    ref = (H.reference(sym) or {}).get("capital_piggy") or 0.0
    rows = [done["%s|%d" % (c, s)] for c in crises(sym) for s in SHIFTS_W if "%s|%d" % (c, s) in done]
    years = {int(k.split("|")[1]): v for k, v in done.items() if k.startswith("год|")}
    hp = os.path.join(ROOT, "logs", "t470_hist_%s.json" % sym)
    hist = json.load(io.open(hp, encoding="utf-8")) if os.path.exists(hp) else {}
    text = render(sym, rows, ref, years, hist)
    io.open(out_path(sym, "txt"), "w", encoding="utf-8").write(text)
    io.open(out_path(sym, "json"), "w", encoding="utf-8").write(json.dumps(
        {"cells": rows, "years": [years[y] for y in sorted(years)]}, ensure_ascii=False, indent=1, default=str))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
