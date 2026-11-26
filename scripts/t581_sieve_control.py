# -*- coding: utf-8 -*-
"""T-581: THE POSITIVE CONTROL OF THE SECOND-CLASS SIEVE - does the stage-1 sieve (scripts/t577_sieve.py) SEE a trend edge of a known size?

WHY. T-577 said 'no' for five families of daily-bar rules on 36 markets. The reader S1 of the T-581 audit pointed out that the sieve has no positive control: a 'no' from an instrument that was never shown to say 'yes' to a
known edge is a weaker 'no'. Its self-test uses a strongly trending synthetic world (a drift of 0.3% a day), not an edge of a REALISTIC size. This instrument plants a persistent drift of a chosen size into synthetic daily
series (the same calendar, the real T-531 windows, the real cost mechanics: half-spread in the books, no swap) and runs the unchanged sieve functions on it: for each planted size the gross Sharpe of the TSMOM(120) sleeve and
the share of seeds in which the TSMOM and the DONCHIAN families PASS the sieve's own rule (the median share of positive windows >= 0.60 and a positive median of the worst-month means).

THE WORLD. N markets, weekdays 2008-01..2026-07. Daily return r[t] = d[t-1] + sigma e[t]; d is an AR(1) drift with a half-life of 60 days and a stationary standard deviation of EDGE x sigma (EDGE = 0 is the null world: no
predictability, the sieve must NOT pass there). The markets are independent: that makes the portfolio Sharpe larger than it would be with the real correlations of currency pairs, which is why the table prints the GROSS Sharpe
the sleeve actually achieved, and the reading is by that number, not by EDGE.

    python -X utf8 scripts/t581_sieve_control.py                    # print the power table
    python -X utf8 scripts/t581_sieve_control.py --write            # and write docs/reports/T581_sieve_control.txt
    python -X utf8 scripts/t581_sieve_control.py --self-test
"""
# table:ok - a power table of the sieve against planted edges: rows are planted sizes, columns the achieved gross Sharpe and the pass counts over seeds; no lever, no arms
from __future__ import annotations

import argparse
import datetime as dt
import math
import os
import statistics
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

OUT = os.path.join(ROOT, "docs", "reports", "T581_sieve_control.txt")
WINDOWS_SRC = os.path.join(ROOT, "docs", "reports", "T531_rolling_floor.txt")
EDGES = (0.0, 0.02, 0.04, 0.06, 0.09, 0.13)
SEEDS = tuple(range(1, 9))
N_MARKETS = 20
SIGMA = 0.006
HALF_LIFE = 60.0
HALF_SPREAD = 1.0e-4            # 1 basis point of the price per side, a typical liquid FX pair
FAMILIES = ("TSMOM", "DONCHIAN")
GROSS_PROBE = ("TSMOM", 120)


def weekday_days(d0: str, d1: str) -> np.ndarray:
    """Day numbers (days since 1970-01-01) of the weekdays d0..d1 inclusive."""
    a, b = dt.date.fromisoformat(d0).toordinal() - 719163, dt.date.fromisoformat(d1).toordinal() - 719163
    days = np.arange(a, b + 1, dtype="int64")
    return days[((days + 3) % 7) < 5]          # 1970-01-01 was a Thursday: (day + 3) % 7 = 0 for Monday .. 6 for Sunday


def synth_returns(n: int, seed: int, edge: float, sigma: float = SIGMA, half_life: float = HALF_LIFE) -> np.ndarray:
    """One market's daily returns: r[t] = d[t-1] + sigma e[t]; d AR(1) with the given half-life and a stationary standard deviation of edge x sigma."""
    rng = np.random.default_rng(seed)
    phi = 0.5 ** (1.0 / half_life)
    eta = rng.normal(0.0, edge * sigma * math.sqrt(1.0 - phi * phi), n)
    eps = rng.normal(0.0, 1.0, n)
    d = np.zeros(n)
    for t in range(1, n):
        d[t] = phi * d[t - 1] + eta[t]
    r = np.empty(n)
    r[0] = sigma * eps[0]
    r[1:] = d[:-1] + sigma * eps[1:]
    return r


def synth_universe(n_markets: int, days: np.ndarray, seed: int, edge: float, sv) -> dict:
    """{name: Series} of N independent markets (seed x 1000 + i for market i)."""
    out = {}
    for i in range(n_markets):
        r = synth_returns(len(days), seed * 1000 + i, edge)
        close = 100.0 * np.exp(np.cumsum(r))
        name = "SYN%02d" % i
        out[name] = sv.Series(name, days, close)
    return out


def books_for(universe: dict, half_spread: float = HALF_SPREAD) -> dict:
    return {n: {"hs": np.full(len(s.day), half_spread), "cl": np.zeros(len(s.day)), "cs": np.zeros(len(s.day))} for n, s in universe.items()}


def gross_sharpe(universe: dict, sv, probe=GROSS_PROBE) -> float | None:
    """Annualised Sharpe of the probe sleeve with ALL costs switched off (the spread multiplier 0): mean over sd of the daily P&L on the days a position is held, x sqrt(252)."""
    res = sv.sleeve(universe, books_for(universe), probe[0], probe[1], 0.0)
    m = res["expo"] > 0
    p = res["pnl"][m]
    if len(p) < 50 or float(np.std(p)) <= 0:
        return None
    return float(np.mean(p) / np.std(p) * math.sqrt(252.0))


def family_passes(universe: dict, windows: list, sv) -> dict:
    """{family: the family verdict of the sieve} at the cost multiplier 1 (the half-spread of the books), for the families of this control."""
    books = books_for(universe)
    out = {}
    for fam in FAMILIES:
        sums = [sv.variant_summary(sv.sleeve(universe, books, kind, param, 1.0), windows) for kind, param in sv.VARIANTS if kind == fam]
        out[fam] = sv.family_verdict(sums)
    return out


def power_row(edge: float, seeds, windows: list, sv, days: np.ndarray, n_markets: int = N_MARKETS) -> dict:
    """One planted size over the seeds: the gross Sharpe (median), the median share of positive windows of each family (median over seeds), and how many seeds pass."""
    sh, passes, shares = [], {f: 0 for f in FAMILIES}, {f: [] for f in FAMILIES}
    for seed in seeds:
        uni = synth_universe(n_markets, days, seed, edge, sv)
        g = gross_sharpe(uni, sv)
        if g is not None:
            sh.append(g)
        fp = family_passes(uni, windows, sv)
        for f in FAMILIES:
            passes[f] += 1 if fp[f]["passes"] else 0
            if fp[f]["median_share"] is not None:
                shares[f].append(fp[f]["median_share"])
    return {"edge": edge, "seeds": len(list(seeds)), "gross_sharpe": statistics.median(sh) if sh else None, "passes": passes,
            "median_share": {f: (statistics.median(v) if v else None) for f, v in shares.items()}}


def render(rows: list, n_windows: int, when: str | None = None) -> str:
    when = when or dt.datetime.now().strftime("%d.%m.%Y %H:%M")

    def f(x, spec):
        return "-" if x is None else spec % x
    L = ["T-581: ПОЛОЖИТЕЛЬНЫЙ КОНТРОЛЬ СИТА ВТОРОГО КЛАССА: ВИДИТ ЛИ ОНО ЭДЖ ИЗВЕСТНОГО РАЗМЕРА",
         "ПРОИСХОЖДЕНИЕ: scripts/t581_sieve_control.py, %s; функции сита scripts/t577_sieve.py без изменений (sleeve, variant_summary, family_verdict), окна T-531 (%d), издержки: полуспред 1 б.п. на сторону, свопа нет; только бары, синтетические ряды" % (when, n_windows),
         "мир: %d независимых рынков, будни 2008-01..2026-07, дневная доходность = дрейф вчерашнего дня + шум %.1f%% в день; дрейф AR(1) с периодом полураспада %d дней и стандартным отклонением EDGE x шум (EDGE = 0 - мир без предсказуемости)." % (N_MARKETS, 100 * SIGMA, round(HALF_LIFE)),
         "независимые рынки дают БОЛЬШИЙ портфельный Шарп, чем реальные корреляции валют: читать по колонке 'валовой Шарп', достигнутому спящим TSMOM(120) без издержек, а не по EDGE.",
         "",
         "  EDGE  | валовой Шарп TSMOM(120) | доля положительных окон (медиана семейства): TSMOM  DONCHIAN | сито ПРОПУСКАЕТ семейство в k сидах из %d: TSMOM  DONCHIAN" % (rows[0]["seeds"] if rows else 0)]
    for r in rows:
        L.append("  %-5s | %23s | %50s | %s" % (f(r["edge"], "%.2f"), f(r["gross_sharpe"], "%.2f"),
                                                "%s  %s" % (f(r["median_share"]["TSMOM"], "%.2f"), f(r["median_share"]["DONCHIAN"], "%.2f")),
                                                "%d  %d" % (r["passes"]["TSMOM"], r["passes"]["DONCHIAN"])))
    L += ["",
          "ЧИТАТЬ ТАК. Строка EDGE = 0 - ложные срабатывания: сито не должно пропускать мир без предсказуемости. Чем больше валовой Шарп, тем чаще сито должно пропускать; порог, с которого оно начинает пропускать, и есть его чувствительность.",
          "Правило сита: семейство проходит, когда МЕДИАНА по его вариантам доли положительных окон не ниже 0.60 и медиана средних по названным худшим месяцам положительна. На реальных данных (T-577.6) доли были 0.02-0.12.",
          "ГРАНИЦА КОРПУСА: синтетический мир с независимыми рынками и дрейфом AR(1), не рынок; он показывает чувствительность сита к одному виду эджа (трендовому), не ко всем."]
    return "\n".join(L) + "\n"


def run(write: bool = False, out: str = OUT, seeds=SEEDS, edges=EDGES, windows_src: str = WINDOWS_SRC, sv=None) -> str:
    if sv is None:
        import t577_sieve as sv
    windows = sv.load_windows(windows_src)
    days = weekday_days("2008-01-02", "2026-07-31")
    rows = [power_row(e, seeds, windows, sv, days) for e in edges]
    text = render(rows, len(windows))
    if write:
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    return text


def self_test() -> int:
    import tempfile
    import types
    import t577_sieve as sv

    # ---- the calendar: weekdays only, ascending, inclusive ends
    d = weekday_days("2024-01-01", "2024-01-14")                  # Monday 01.01 .. Sunday 14.01
    assert len(d) == 10 and all(((x + 3) % 7) < 5 for x in d) and list(d) == sorted(set(d)), d
    assert dt.date.fromordinal(int(d[0]) + 719163) == dt.date(2024, 1, 1) and dt.date.fromordinal(int(d[-1]) + 719163) == dt.date(2024, 1, 12)
    assert len(weekday_days("2024-01-06", "2024-01-07")) == 0 and len(weekday_days("2024-01-05", "2024-01-05")) == 1

    # ---- the returns: deterministic by seed, different by seed, no predictability at edge 0, positive autocorrelation of the 60-day sums at a large edge
    a = synth_returns(3000, 7, 0.1)
    assert np.array_equal(a, synth_returns(3000, 7, 0.1)) and not np.array_equal(a, synth_returns(3000, 8, 0.1)) and a.shape == (3000,)
    n0 = synth_returns(40000, 3, 0.0)
    assert abs(float(np.std(n0)) - SIGMA) < 0.02 * SIGMA and abs(float(np.corrcoef(n0[1:], n0[:-1])[0, 1])) < 0.02, (np.std(n0), np.corrcoef(n0[1:], n0[:-1])[0, 1])
    e = synth_returns(40000, 3, 0.2)
    ac = float(np.corrcoef(e[1:], e[:-1])[0, 1])
    assert 0.02 < ac < 0.2, ac                                       # the planted drift shows up as a positive lag-1 autocorrelation, and a larger edge a larger one
    assert float(np.corrcoef(synth_returns(40000, 3, 0.4)[1:], synth_returns(40000, 3, 0.4)[:-1])[0, 1]) > ac
    # the drift variance: var(r) = sigma^2 (1 + edge^2) at the stationary state
    assert abs(float(np.var(e)) / (SIGMA ** 2 * (1 + 0.2 ** 2)) - 1.0) < 0.05, np.var(e)
    # the persistence: at edge 1 the drift has the variance of the noise, so corr(r[t], r[t-k]) = 0.5 x 0.5 ** (k / half_life): 0.494 at lag 1, 0.25 at the half-life, 0.125 at twice of it

    def lagcorr(x, k):
        return float(np.corrcoef(x[k:], x[:-k])[0, 1])
    big = synth_returns(400000, 11, 1.0)
    assert abs(lagcorr(big, 1) - 0.494) < 0.03 and abs(lagcorr(big, 60) - 0.25) < 0.05 and abs(lagcorr(big, 120) - 0.125) < 0.05, [lagcorr(big, k) for k in (1, 60, 120)]
    short = synth_returns(400000, 11, 1.0, half_life=20.0)
    assert abs(lagcorr(short, 20) - 0.25) < 0.05 and lagcorr(short, 60) < 0.12, (lagcorr(short, 20), lagcorr(short, 60))      # the half-life is a parameter that reaches the process

    # ---- the universe and the books
    days = weekday_days("2008-01-02", "2012-12-31")
    uni = synth_universe(3, days, 5, 0.1, sv)
    assert sorted(uni) == ["SYN00", "SYN01", "SYN02"] and all(len(s.day) == len(days) and float(s.close.min()) > 0 for s in uni.values())
    assert not np.array_equal(uni["SYN00"].close, uni["SYN01"].close)
    assert np.array_equal(uni["SYN01"].close, synth_universe(3, days, 5, 0.1, sv)["SYN01"].close)
    for i in range(3):                                           # the documented contract: market i of seed s is the returns of seed s x 1000 + i, as a price starting near 100
        assert np.array_equal(uni["SYN%02d" % i].close, 100.0 * np.exp(np.cumsum(synth_returns(len(days), 5 * 1000 + i, 0.1)))), i
    bk = books_for(uni, 2e-4)
    assert set(bk) == set(uni) and float(bk["SYN00"]["hs"][0]) == 2e-4 and len(bk["SYN02"]["cl"]) == len(days) and float(np.abs(bk["SYN02"]["cs"]).sum()) == 0.0

    # ---- the gross Sharpe grows with the planted edge and is near zero without it (a real run of the sieve's sleeve on a small world)
    base = [gross_sharpe(synth_universe(6, days, s, 0.0, sv), sv) for s in (1, 2, 3, 4)]
    big = [gross_sharpe(synth_universe(6, days, s, 0.25, sv), sv) for s in (1, 2, 3, 4)]
    assert all(x is not None for x in base + big)
    assert statistics.mean(big) > statistics.mean(base) + 0.5, (base, big)
    assert gross_sharpe({}, types.SimpleNamespace(sleeve=lambda *a, **k: {"expo": np.zeros(3), "pnl": np.zeros(3)})) is None       # too few held days -> None
    # the arithmetic of the Sharpe, on a stub sleeve whose held days (P&L alternating mean -/+ amp) sit between idle days of a huge P&L
    gcalls = []

    def gstub(held, mean, amp, idle=100.0):
        def sleeve(universe, books, kind, param, mult):
            gcalls.append((kind, param, mult))
            p = np.concatenate((np.full(10, idle), np.where(np.arange(held) % 2 == 0, mean - amp, mean + amp), np.full(10, idle)))
            return {"day": np.arange(held + 20), "pnl": p, "expo": np.concatenate((np.zeros(10), np.ones(held), np.zeros(10)))}
        return types.SimpleNamespace(sleeve=sleeve)
    g = gross_sharpe({}, gstub(100, 2.0, 1.0))
    assert gcalls == [("TSMOM", 120, 0.0)], gcalls                         # the probe sleeve with every cost switched off
    assert abs(g - 2.0 * math.sqrt(252.0)) < 1e-9, g                        # mean 2 over sd 1 on the held days only, annualised by sqrt(252)
    assert abs(gross_sharpe({}, gstub(50, 2.0, 1.0)) - 2.0 * math.sqrt(252.0)) < 1e-9       # 50 held days are enough
    assert gross_sharpe({}, gstub(49, 2.0, 1.0)) is None                    # 49 are not
    assert gross_sharpe({}, gstub(100, 2.0, 0.0)) is None                   # a constant P&L has no Sharpe

    # ---- family_passes / power_row with a STUB sieve whose verdicts depend on the data in a known way
    calls = []

    class StubSV:
        VARIANTS = (("TSMOM", 20), ("TSMOM", 60), ("DONCHIAN", 20))
        Series = sv.Series

        @staticmethod
        def sleeve(universe, books, kind, param, mult):
            calls.append((kind, param, mult, len(universe)))
            # the P&L is the mean of the first market's closes' increments: positive for a rising world
            s = universe[sorted(universe)[0]]
            p = np.diff(s.close, prepend=s.close[0]) * (1.0 if mult == 0.0 else 1.0)
            return {"day": s.day, "pnl": p, "expo": np.ones(len(p))}

        @staticmethod
        def variant_summary(res, windows):
            return {"mark": float(res["pnl"].sum()), "windows": len(windows)}

        @staticmethod
        def family_verdict(summaries):
            tot = sum(x["mark"] for x in summaries)
            return {"passes": tot > 0, "median_share": 0.7 if tot > 0 else 0.2}
    uni_up = {"SYN00": sv.Series("SYN00", days, np.linspace(100.0, 200.0, len(days)))}
    uni_dn = {"SYN00": sv.Series("SYN00", days, np.linspace(200.0, 100.0, len(days)))}
    fp = family_passes(uni_up, [("w", 1, 2)], StubSV)
    assert fp["TSMOM"]["passes"] is True and fp["DONCHIAN"]["passes"] is True and calls[0] == ("TSMOM", 20, 1.0, 1), calls
    assert [c[:2] for c in calls] == [("TSMOM", 20), ("TSMOM", 60), ("DONCHIAN", 20)] and all(c[2] == 1.0 for c in calls), calls     # only the variants of the family are run, at cost multiplier 1
    assert family_passes(uni_dn, [("w", 1, 2)], StubSV)["TSMOM"]["passes"] is False

    # ---- power_row: the counts, the medians and the empty cases, with a stub sieve that answers from a script (TSMOM passes in seeds 1 and 3, DONCHIAN in seed 3; the DONCHIAN share of seed 2 is missing)
    def make_pow_sv(probe_held=True):
        script = {"TSMOM": iter([(True, 0.7), (False, 0.2), (True, 0.5)]), "DONCHIAN": iter([(False, 0.1), (False, None), (True, 0.3)])}

        class PowSV:
            VARIANTS = (("TSMOM", 20), ("DONCHIAN", 20))
            Series = sv.Series

            @staticmethod
            def sleeve(universe, books, kind, param, mult):
                s = universe["SYN00"]
                if mult == 0.0:                                       # the probe: a P&L that depends on the world
                    p = np.diff(s.close, prepend=s.close[0])
                    return {"day": s.day, "pnl": p, "expo": np.ones(len(p)) if probe_held else np.zeros(len(p))}
                return {"kind": kind}

            @staticmethod
            def variant_summary(res, windows):
                return {"kind": res["kind"]}

            @staticmethod
            def family_verdict(summaries):
                ok, share = next(script[summaries[0]["kind"]])
                return {"passes": ok, "median_share": share}
        return PowSV
    psv = make_pow_sv()
    row = power_row(0.1, (1, 2, 3), [("w", 1, 2)], psv, days, n_markets=2)
    want = statistics.median([gross_sharpe(synth_universe(2, days, s, 0.1, psv), psv) for s in (1, 2, 3)])
    assert row["edge"] == 0.1 and row["seeds"] == 3 and abs(row["gross_sharpe"] - want) < 1e-12, (row, want)
    assert row["passes"] == {"TSMOM": 2, "DONCHIAN": 1}, row["passes"]
    assert abs(row["median_share"]["TSMOM"] - 0.5) < 1e-12 and abs(row["median_share"]["DONCHIAN"] - 0.2) < 1e-12, row["median_share"]
    row0 = power_row(0.0, (4,), [("w", 1, 2)], make_pow_sv(probe_held=False), days, n_markets=2)
    assert row0["gross_sharpe"] is None and row0["seeds"] == 1, row0                  # no held days at all: the Sharpe is missing, not zero
    assert row0["passes"] == {"TSMOM": 1, "DONCHIAN": 0} and row0["median_share"] == {"TSMOM": 0.7, "DONCHIAN": 0.1}, row0

    # ---- render: a header, one line per row, the zero row is named, the empty case does not crash
    rows = [{"edge": 0.0, "seeds": 8, "gross_sharpe": 0.01, "passes": {"TSMOM": 0, "DONCHIAN": 1}, "median_share": {"TSMOM": 0.31, "DONCHIAN": 0.40}},
            {"edge": 0.09, "seeds": 8, "gross_sharpe": 1.25, "passes": {"TSMOM": 8, "DONCHIAN": 7}, "median_share": {"TSMOM": 0.95, "DONCHIAN": None}}]
    text = render(rows, 22, when="01.01.2026 00:00")
    assert "01.01.2026 00:00" in text.split("\n")[1] and "(22)" in text.split("\n")[1] and "в k сидах из 8" in text, text[:600]
    l0 = [x for x in text.split("\n") if x.strip().startswith("0.00 ")][0]
    l1 = [x for x in text.split("\n") if x.strip().startswith("0.09 ")][0]
    assert "0.01" in l0 and "0.31  0.40" in l0 and l0.rstrip().endswith("0  1"), l0
    assert "1.25" in l1 and "0.95  -" in l1 and l1.rstrip().endswith("8  7"), l1
    assert "nan" not in text.lower() and render([], 0, when="x").count("\n") > 4
    head = text.split("\n")[2]
    assert "20 независимых рынков" in head and "шум 0.6% в день" in head and "полураспада 60 дней" in head, head      # the parameters of the world are printed from the constants
    assert "в k сидах из 0" in render([], 0, when="x")
    # ---- run(): the default does not write; --write does; the windows are read from the given file through the sieve's loader
    tmp = tempfile.mkdtemp(prefix="t581c_")
    try:
        out_no, out_yes = os.path.join(tmp, "no.txt"), os.path.join(tmp, "yes.txt")
        seen = []

        class RunSV(StubSV):
            @staticmethod
            def load_windows(path):
                seen.append(path)
                return [("w1", 10, 20)]
        t_no = run(False, out_no, seeds=(1,), edges=(0.0,), windows_src="W.txt", sv=RunSV)
        assert not os.path.exists(out_no) and seen == ["W.txt"] and "EDGE" in t_no, (seen, t_no[:200])
        t_yes = run(True, out_yes, seeds=(1,), edges=(0.0, 0.05), windows_src="W2.txt", sv=RunSV)
        assert os.path.exists(out_yes) and open(out_yes, encoding="utf-8").read() == t_yes and seen == ["W.txt", "W2.txt"]
        out_def = os.path.join(tmp, "def.txt")
        run(out=out_def, seeds=(1,), edges=(0.0,), windows_src="W3.txt", sv=RunSV)
        assert not os.path.exists(out_def) and seen[-1] == "W3.txt"                  # writing is off unless asked for
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    print("t581_sieve_control self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true", help="write docs/reports/T581_sieve_control.txt")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    sys.stdout.reconfigure(encoding="utf-8")
    print(run(write=a.write))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
