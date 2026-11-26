# -*- coding: utf-8 -*-
"""T-426 п.1-3: МИКРОСКОП ДВУХ ХУДШИХ ЭПИЗОДОВ - новости по источнику, минуты против обычного дня, ворота.

ЭПИЗОДЫ (T-417, 23.09): E1 - 26-29.09.2022, у EURUSD каждый из четырёх дней даёт 95-100% пола ноги;
E2 - 05.08.2024, худший день сразу у шести ног из 21, пять из шести - франковые и иеновые кроссы. Дни -
по времени ЛЕНТЫ (сервер BrokerRа, UTC+3 летом): время новостей ниже дано в UTC и переводится так же.

П.1, НОВОСТНОЙ ФОН - ПО ИСТОЧНИКУ, А НЕ ПО ПАМЯТИ (NEWS): что было, когда стало известно и за сколько часов
до первого движения эпизода. Ссылки проверены 28.09.2026.

П.2, МИКРОСКОП ПО МИНУТАМ (перепись минут T-426: размах минуты по bid в пипсах, средний спред, тиков), на
каждый символ и день:
  путь    - сумма размахов минут за день, пипсов: сколько цена "прошла";
  макс    - самый большой размах одной минуты;
  край    - минут выше СВОЕЙ 99.9-й квантили символа по всей ленте: одна мера редкости на все символы;
  спред   - средний спред минуты; тиков - среднее число тиков в минуте;
  ход     - наибольший ход за 4 часа по часовым барам той же ленты, пипсов (направленный, в отличие от пути).
ОБЫЧНЫЙ ДЕНЬ - медиана по будням того же месяца БЕЗ эпизода и без дня до и после (иначе 23.09.2022 с
мини-бюджетом и 02.08.2024 с отчётом о занятости попали бы в "обычные"). Эпизод - среднее по его дням.
ОДНОВРЕМЕННОСТЬ - в каждом часе: у скольких символов была хоть одна крайняя минута; эпизод сравнивается с
99-й квантилью того же числа по всем часам будней месяца.

П.3, ВОРОТА В ЭПИЗОДЕ - часть без прогонов: минут со сработкой ворот (размах выше 15 пипсов, порог у всех 22
чемпионов) в день эпизода против обычного дня, и то же при равнообъёмном пороге символа (T426_gate_calibrate).
Сколько ОТКРЫТИЙ ворота отменили и сколько это стоило в деньгах, минуты не скажут - это прогон base
против off с сохранёнными циклами (T426_gate_run считался без них).

    python -X utf8 scripts/t426_microscope.py --self-test
    python -X utf8 scripts/t426_microscope.py
"""
# table:ok - описательная перепись ленты по символам, рычага и рук нет
import argparse
import datetime as dt
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

MIN_DIR = os.path.join(ROOT, "docs", "reports", "T426_minutes")
CAL = os.path.join(ROOT, "docs", "reports", "T426_gate_calibrate.json")
BARS = os.path.join(ROOT, "tick_cache", "%s_H1_*_rates.parquet")
#: the H1 file must cover both episodes
BARS_FROM, BARS_TO = "2022-08-01", "2024-09-01"
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T426_microscope.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T426_microscope.json")
GATE_PIPS = 15.0
EXTREME_Q = 0.999
TZ_SERVER_H = 3                     # EEST: the tape's server time in September 2022 and August 2024

EPISODES = {
    "E1": {"name": "сентябрь 2022", "days": ("2022-09-26", "2022-09-27", "2022-09-28", "2022-09-29")},
    "E2": {"name": "август 2024", "days": ("2024-08-05",)},
}
#: п.1 - each line: (episode, UTC date, UTC time AS THE SOURCE STATES IT or None, what, source). A time the
#: source does not state is not invented: the hours before the first move are then counted from the end of
#: that day and printed as a lower bound ("не меньше")
NEWS = (
    ("E1", "2022-09-21", "18:00", "ФРС: третье подряд повышение на 0.75 п.п., до 3-3.25% (релиз 2:00 p.m. EDT)",
     "https://www.federalreserve.gov/newsevents/pressreleases/monetary20220921a.htm"),
    ("E1", "2022-09-22", None, "Япония впервые с 1998 года покупает иену: USDJPY с 145.9 до 140.31",
     "https://www.cnbc.com/amp/2022/09/22/japan-intervenes-in-fx-market-to-stem-yen-falls-after-boj-keeps-low-rates.html"),
    ("E1", "2022-09-23", None, "мини-бюджет Квартенга ('The Growth Plan'): налоги -45 млрд фунтов к 2026/27, фунт -3% за день",
     "https://commonslibrary.parliament.uk/research-briefings/cbp-9624/"),
    ("E1", "2022-09-28", "14:00", "Банк Англии: временный выкуп длинных гилтов, первый аукцион 3-3.30pm по Лондону",
     "https://www.bankofengland.co.uk/markets/market-notices/2022/september/market-notice-28-september-2022-gilt-market-operations"),
    ("E2", "2024-07-31", None, "Банк Японии поднимает ставку до 0.25% и сокращает покупки облигаций",
     "https://www.cnbc.com/2024/07/31/boj-raises-benchmark-interest-rate-outlines-roadmap-for-trimming-bond-buying-program.html"),
    ("E2", "2024-08-02", "12:30", "отчёт о занятости США: +114 тыс. при безработице 4.3% (эмбарго до 8:30 a.m. ET)",
     "https://www.bls.gov/news.release/archives/empsit_08022024.htm"),
    ("E2", "2024-08-05", "00:00", "в ходе эпизода: открытие Токио, Nikkei -12.4% за сессию, худший день с 1987",
     "https://fsgjournal.nl/article/2024-09-25-the-collapse-of-the-yen-carry-trade"),
)
#: the moment the first move of each episode starts, UTC: the FX reopening of the episode's Monday
FIRST_MOVE_UTC = {"E1": "2022-09-25 21:00", "E2": "2024-08-04 21:00"}


def pip_size(sym: str) -> float:
    return 0.01 if sym.upper().endswith("JPY") else 0.0001


def bars_path(sym: str) -> str:
    """The longest H1 file of the tape that covers both episodes (their names carry the range)."""
    best = None
    for p in sorted(glob.glob(BARS % sym)):
        parts = os.path.basename(p).split("_")
        try:
            a, b = dt.date.fromisoformat(parts[2]), dt.date.fromisoformat(parts[3])
        except (IndexError, ValueError):
            continue
        if a <= dt.date.fromisoformat(BARS_FROM) and b >= dt.date.fromisoformat(BARS_TO):
            if best is None or (b - a).days > best[0]:
                best = ((b - a).days, p)
    return best[1] if best else None


def hours_known(episode: str) -> list:
    """(event, hours between the moment it was known and the first move, exact?, stamp, source); negative -
    it came after the first move. Without a stated time the end of the day is taken: a lower bound."""
    t1 = dt.datetime.fromisoformat(FIRST_MOVE_UTC[episode])
    out = []
    for e, day, hm, what, src in NEWS:
        if e != episode:
            continue
        t = dt.datetime.fromisoformat("%s %s" % (day, hm or "23:59"))
        out.append((what, (t1 - t).total_seconds() / 3600.0, hm is not None, "%s %s" % (day, hm or "--:--"), src))
    return out


def _weekday_step(d: dt.date, step: int) -> dt.date:
    d += dt.timedelta(days=step)
    while d.weekday() >= 5:
        d += dt.timedelta(days=step)
    return d


def ordinary_days(days: tuple) -> list:
    """Weekdays of the episode's month minus the episode and one TRADING day on each side of it (a Monday's
    day before is the Friday: 23.09.2022 carried the mini-budget, 02.08.2024 the payrolls)."""
    ds = [dt.date.fromisoformat(d) for d in days]
    lo, hi = _weekday_step(min(ds), -1), _weekday_step(max(ds), 1)
    first = ds[0].replace(day=1)
    nxt = (first + dt.timedelta(days=32)).replace(day=1)
    out, d = [], first
    while d < nxt:
        if d.weekday() < 5 and not (lo <= d <= hi):
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def day_table(mins, bars, sym: str, q999: float, gate_eq: float):
    """Per-day metrics of one symbol from its minute frame and H1 bars (pandas frames)."""
    import pandas as pd
    m = mins.copy()
    m["day"] = m["minute"].dt.date
    g = m.groupby("day")
    t = pd.DataFrame({"path": g["range"].sum(), "maxr": g["range"].max(),
                      "ext": g["range"].apply(lambda r: int((r > q999).sum())),
                      "gate": g["range"].apply(lambda r: int((r > GATE_PIPS).sum())),
                      "gate_eq": g["range"].apply(lambda r: int((r > gate_eq).sum())) if gate_eq else 0,
                      "sp": g["sp"].mean(), "ticks": g["n"].mean()})
    if bars is not None and len(bars):
        b = bars.copy()
        b["ts"] = pd.to_datetime(b["time"], unit="s")
        b["day"] = b["ts"].dt.date
        b["mv4"] = (b["close"] - b["close"].shift(4)).abs() / pip_size(sym)
        t["move4h"] = b.groupby("day")["mv4"].max()
    else:
        t["move4h"] = float("nan")
    return t


def compare(t, days: tuple) -> dict:
    """Episode (mean of its days) against the median ordinary day; rank of the episode's most active day."""
    ep = [dt.date.fromisoformat(d) for d in days]
    od = [d for d in ordinary_days(days) if d in t.index]
    epi = t.loc[[d for d in ep if d in t.index]]
    if epi.empty or not od:
        return {}
    base = t.loc[od].median()
    out = {}
    for k in ("path", "maxr", "ext", "gate", "gate_eq", "sp", "ticks", "move4h"):
        e, b = float(epi[k].mean()), float(base[k])
        out[k] = e
        out[k + "_base"] = b
        out[k + "_x"] = (e / b) if b else (float("inf") if e else 1.0)
    month = [d for d in t.index if d.year == ep[0].year and d.month == ep[0].month and d.weekday() < 5]
    top = max(epi.index, key=lambda d: t.loc[d, "path"])
    order = sorted(month, key=lambda d: -t.loc[d, "path"])
    out["rank"] = order.index(top) + 1
    out["month_days"] = len(month)
    return out


#: an hour is CROWDED when at least this many symbols had an extreme minute in it
CO_MIN = 10


def co_hours(ext_hours: dict, days: tuple) -> dict:
    """ext_hours: {symbol: set of hour stamps with an extreme minute}. Two questions, because the first one
    alone misleads (28.09: an ordinary US release hour - CPI 13.09.2022, payrolls 02.08.2024 - puts ALL 21
    symbols into their own 0.1% tail at once, exactly like the episodes' busiest hour): how wide is the
    busiest hour, and how many CROWDED hours does one day hold."""
    import numpy as np
    ep = {dt.date.fromisoformat(d) for d in days}
    d0 = min(ep).replace(day=1)
    cnt = {}
    for s, hs in ext_hours.items():
        for h in hs:
            if h.date().year == d0.year and h.date().month == d0.month:
                cnt.setdefault(h, set()).add(s)
    month_hours = []
    h = dt.datetime.combine(d0, dt.time())
    while h.month == d0.month:
        if h.weekday() < 5 and h.date() not in ep:
            month_hours.append(len(cnt.get(h, ())))
        h += dt.timedelta(hours=1)
    epi = [(h, sorted(v)) for h, v in cnt.items() if h.date() in ep]
    best = max(epi, key=lambda x: len(x[1])) if epi else (None, [])
    crowded = {}
    for hh, v in cnt.items():
        if len(v) >= CO_MIN and hh.weekday() < 5:
            crowded[hh.date()] = crowded.get(hh.date(), 0) + 1
    ordinary = sorted(((len(v), hh) for hh, v in cnt.items() if hh.date() not in ep and hh.weekday() < 5),
                      reverse=True)[:4]
    return {"q99": float(np.percentile(month_hours, 99)) if month_hours else 0.0,
            "max_ordinary": max(month_hours) if month_hours else 0,
            "best_hour": best[0].strftime("%Y-%m-%d %H:00") if best[0] else None, "best": best[1],
            "crowded_episode": {str(d): crowded.get(d, 0) for d in sorted(ep)},
            "crowded_ordinary_max": max((n for d, n in crowded.items() if d not in ep), default=0),
            "top_ordinary": [(hh.strftime("%Y-%m-%d %H:00"), n) for n, hh in ordinary]}


def collect(symbols=None) -> dict:
    import pandas as pd
    cal = {}
    if os.path.exists(CAL):
        cal = {r["symbol"]: r for r in json.load(io.open(CAL, encoding="utf-8")).get("rows") or []}
    files = sorted(glob.glob(os.path.join(MIN_DIR, "*.parquet")))
    out = {"symbols": {}, "co": {}}
    ext_h = {e: {} for e in EPISODES}
    for f in files:
        sym = os.path.basename(f)[:-8]
        if symbols and sym not in symbols:
            continue
        mins = pd.read_parquet(f)
        q999 = float(mins["range"].quantile(EXTREME_Q))
        bp = bars_path(sym)
        bars = pd.read_parquet(bp) if bp else None
        gate_eq = float((cal.get(sym) or {}).get("pips_vol") or 0.0)
        t = day_table(mins, bars, sym, q999, gate_eq)
        row = {"q999": q999, "gate_eq_pips": gate_eq}
        for e, ep in EPISODES.items():
            row[e] = compare(t, ep["days"])
            mo = dt.date.fromisoformat(ep["days"][0])
            mm = mins[(mins["minute"].dt.year == mo.year) & (mins["minute"].dt.month == mo.month)]
            ext_h[e][sym] = set(mm.loc[mm["range"] > q999, "minute"].dt.floor("h").dt.to_pydatetime())
        out["symbols"][sym] = row
        # an episode the tape does not cover prints "-", never a zero that reads as "the day was calm" (review 28.09)
        px = {e: ("x%.2f" % row[e]["path_x"]) if row[e].get("path_x") is not None else "-" for e in EPISODES}
        print("[микроскоп] %s: q99.9 %.1f пипса, E1 путь %s, E2 путь %s" % (sym, q999, px["E1"], px["E2"]),
              flush=True)
    for e, ep in EPISODES.items():
        out["co"][e] = co_hours(ext_h[e], ep["days"])
    return out


def render(res: dict) -> str:
    import provenance
    L = ["T-426 П.1-3: МИКРОСКОП ДВУХ ХУДШИХ ЭПИЗОДОВ - НОВОСТИ ПО ИСТОЧНИКУ, МИНУТЫ ПРОТИВ ОБЫЧНОГО ДНЯ, ВОРОТА",
         provenance.stamp(profile="перепись минут T-426 (размах по bid, спред, тики) и часовые бары той же ленты; прогонов нет",
                          units={"символов": len(res["symbols"]), "эпизодов": len(EPISODES)},
                          window="E1 26-29.09.2022, E2 05.08.2024; обычный день - медиана будней того же месяца",
                          source="docs/reports/T426_minutes, tick_cache H1 2022-05-15..2026-07-15, лента robo"), ""]
    for e, ep in EPISODES.items():
        L.append("=== %s %s: %s" % (e, ep["name"], ", ".join(ep["days"])))
        L.append("  НОВОСТИ (п.1), первое движение эпизода - открытие рынка %s UTC:" % FIRST_MOVE_UTC[e])
        for what, hk, exact, t, src in hours_known(e):
            when = ("ПОСЛЕ начала движения, через %.1f ч" % -hk if hk < 0 else
                    "за %.1f ч до движения" % hk if exact else "не меньше чем за %.1f ч (час в источнике не указан)" % hk)
            L.append("    %s UTC, %s: %s" % (t, when, what))
            L.append("        %s" % src)
        L.append("  символ    путь x  макс x  край(обыч)  ворота15(обыч)  равнообъём(обыч)  спред x  тиков x  ход4ч пипс x   ранг дня")
        rows = sorted(res["symbols"].items(), key=lambda kv: -(kv[1][e].get("path_x") or 0))
        for sym, r in rows:
            x = r[e]
            if not x:
                continue
            eq = ("%11.1f(%4.1f)" % (x["gate_eq"], x["gate_eq_base"]) if r.get("gate_eq_pips")
                  else "%17s" % "нет калибровки")
            L.append("  %-8s %7.2f %7.2f %6.1f(%4.1f) %9.1f(%4.1f) %s %8.2f %8.2f %6.0f %5.2f %5d/%-2d" % (
                sym, x["path_x"], x["maxr_x"], x["ext"], x["ext_base"], x["gate"], x["gate_base"], eq,
                x["sp_x"], x["ticks_x"], x.get("move4h") or 0, x.get("move4h_x") or 0, x["rank"], x["month_days"]))
        co = res["co"][e]
        L.append("  ОДНОВРЕМЕННОСТЬ: в самый людный час эпизода (%s, время ленты) крайние минуты у %d символов из %d" % (
            co["best_hour"], len(co["best"]), len(res["symbols"])))
        wider = len(co["best"]) > max((n for _h, n in co["top_ordinary"]), default=0)
        L.append("    вне эпизода самые людные часы месяца: %s - %s" % (
            ", ".join("%s - %d" % (h, n) for h, n in co["top_ordinary"]),
            "эпизод шире любого обычного часа" if wider else "ширина одного часа эпизод НЕ отличает"))
        L.append("    ЛЮДНЫХ ЧАСОВ (крайние минуты у %d+ символов) за день: в эпизоде %s; в любой другой будний день месяца "
                 "не больше %d" % (CO_MIN, ", ".join("%s: %d" % (d[5:], n) for d, n in co["crowded_episode"].items()),
                                    co["crowded_ordinary_max"]))
        L.append("")
    return "\n".join(L) + "\n"


def self_test() -> int:
    import pandas as pd
    od = ordinary_days(EPISODES["E1"]["days"])
    assert dt.date(2022, 9, 23) not in od and dt.date(2022, 9, 30) not in od and dt.date(2022, 9, 22) in od
    assert all(d.weekday() < 5 and d.month == 9 for d in od) and len(od) == 22 - 6
    assert dt.date(2024, 8, 2) not in ordinary_days(EPISODES["E2"]["days"])
    hk = {t: (h, ex) for _w, h, ex, t, _s in hours_known("E1")}
    assert hk["2022-09-21 18:00"] == (99.0, True), hk                    # Wed 18:00 -> Sun 21:00
    assert abs(hk["2022-09-23 --:--"][0] - (45.0 + 1.0 / 60.0)) < 1e-9 and not hk["2022-09-23 --:--"][1]
    assert hk["2022-09-28 14:00"][0] < 0                                  # the Bank of England came after
    assert all(src.startswith("https://") for *_x, src in NEWS)
    # a synthetic month: every weekday path 100, the episode day path 400 - x4 and rank 1
    rows = []
    for d in pd.date_range("2024-08-01", "2024-08-31", freq="D"):
        if d.weekday() < 5:
            rng = 4.0 if d.date() == dt.date(2024, 8, 5) else 1.0
            for k in range(100):
                rows.append((d + pd.Timedelta(minutes=k), 1.0, 5, rng))
    mins = pd.DataFrame(rows, columns=["minute", "sp", "n", "range"])
    t = day_table(mins, None, "EURUSD", 3.0, 2.0)
    x = compare(t, ("2024-08-05",))
    assert abs(x["path_x"] - 4.0) < 1e-9 and x["rank"] == 1 and x["ext"] == 100 and x["ext_base"] == 0, x
    co = co_hours({"A": {dt.datetime(2024, 8, 5, 3)}, "B": {dt.datetime(2024, 8, 5, 3)},
                   "C": {dt.datetime(2024, 8, 12, 9)}}, ("2024-08-05",))
    assert co["best"] == ["A", "B"] and co["best_hour"] == "2024-08-05 03:00", co
    assert co["top_ordinary"] == [("2024-08-12 09:00", 1)] and co["crowded_episode"] == {"2024-08-05": 0}, co
    many = {"S%d" % i: {dt.datetime(2024, 8, 5, 3), dt.datetime(2024, 8, 5, 9), dt.datetime(2024, 8, 2, 15)}
            for i in range(CO_MIN)}
    co = co_hours(many, ("2024-08-05",))
    assert co["crowded_episode"] == {"2024-08-05": 2} and co["crowded_ordinary_max"] == 1, co
    assert bars_path("NOSUCH") is None
    print("t426_microscope self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--symbols", nargs="*")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    res = collect(a.symbols)
    text = render(res)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
