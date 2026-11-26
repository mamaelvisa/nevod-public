# -*- coding: utf-8 -*-
"""T-476: the registry's plank in two money worlds, leg by leg.

The static world (T215_ROBO_*: the account valued at the spec-date rate) against the fast world
(T215_ROBOFAST_*: every deal at its own rate, the floor and the hourly curves at every tick's -
T-465, the world closest to the live bot and the broker). Same configs, same tape, same pad, same
flags but one. What must NOT move is the trade path: trades are compared piece by piece and a
single mismatch is printed as a failure of the premise, not as a result. What moves is money:
income, the floor and the capital the operator is told to deposit.

    python -X utf8 scripts/t476_world_compare.py
    python -X utf8 scripts/t476_world_compare.py --self-test
"""
# table:ok - two money worlds of the same legs, not a lever verdict: nothing is won or lost
import argparse
import io
import json
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

STATIC = os.path.join(ROOT, "docs", "reports", "T215_plank_robo.json")
FAST = os.path.join(ROOT, "docs", "reports", "T215_plank_robofast.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T476_world_compare.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T476_world_compare.json")


def _pct(a, b):
    return None if a is None or not b else 100.0 * (a - b) / abs(b)


def compare(static: list, fast: list) -> list:
    """[{symbol, currency, trades/control trades in both worlds, capital, income, %/yr, deltas}]."""
    s = {r["symbol"]: r for r in static}
    out = []
    for f in fast:
        sym = f["symbol"]
        o = s.get(sym)
        if not o:
            continue
        oc, fc = o.get("control") or {}, f.get("control") or {}
        out.append({
            "symbol": sym, "currency": sym[3:],
            "trades": (o.get("trades"), f.get("trades")),
            "trades_control": (oc.get("trades"), fc.get("trades")),
            "capital": (o.get("capital_so50"), f.get("capital_so50")),
            "income": (o.get("income"), f.get("income")),
            "yield_pct": (o.get("income_per_capital_year_pct"), f.get("income_per_capital_year_pct")),
            "d_capital": _pct(f.get("capital_so50"), o.get("capital_so50")),
            "d_income": _pct(f.get("income"), o.get("income")),
        })
    return out


def by_currency(rows: list, key: str) -> dict:
    cur = {}
    for r in rows:
        if r[key] is not None:
            cur.setdefault(r["currency"], []).append(r[key])
    return {c: (st.median(v), len(v)) for c, v in sorted(cur.items())}


def render(rows: list) -> str:
    import provenance
    same = [r for r in rows if r["trades"][0] == r["trades"][1] and r["trades_control"][0] == r["trades_control"][1]]
    L = ["T-476: ПЛАНКА РЕЕСТРА В ДВУХ МИРАХ ДЕНЕГ - СТАТИЧЕСКИЙ КУРС ПРОТИВ КУРСА КАЖДОЙ СДЕЛКИ",
         provenance.stamp(profile="robo 1:500, пад 0.30, копилка планки T-215; мир fast = --conversion-mode fast",
                          units={"ног": len(rows), "деньги": "USD"}, window="2022-06-01..2026-07-15",
                          source="docs/reports/T215_plank_robo.json против docs/reports/T215_plank_robofast.json"),
         "",
         "ПУТЬ СДЕЛОК: совпал поштучно у %d ног из %d (realmoney и control)" % (len(same), len(rows))]
    for r in rows:
        if r not in same:
            L.append("  НЕ СОВПАЛ: %s сделок %s -> %s, control %s -> %s" % (
                r["symbol"], r["trades"][0], r["trades"][1], r["trades_control"][0], r["trades_control"][1]))
    L += ["", "  %-8s %-4s %9s %9s %7s   %9s %9s %7s   %7s %7s   %6s" % (
        "нога", "вал.", "капитал", "fast", "d, %", "доход", "fast", "d, %", "%/год", "fast", "сделок")]
    for r in sorted(rows, key=lambda x: -(x["d_capital"] or 0.0)):  # rank:ok - display order only
        c, i, y = r["capital"], r["income"], r["yield_pct"]
        L.append("  %-8s %-4s %9.0f %9.0f %+7.1f   %9.0f %9.0f %+7.1f   %7.1f %7.1f   %6s" % (
            r["symbol"], r["currency"], c[0] or 0.0, c[1] or 0.0, r["d_capital"] or 0.0,
            i[0] or 0.0, i[1] or 0.0, r["d_income"] or 0.0, y[0] or 0.0, y[1] or 0.0, r["trades"][1]))
    L.append("")
    L.append("ПО ВАЛЮТЕ ПРИБЫЛИ, медиана сдвига (ног): капитал " + "; ".join(
        "%s %+.1f%% (%d)" % (c, m, n) for c, (m, n) in by_currency(rows, "d_capital").items()))
    L.append("                                          доход   " + "; ".join(
        "%s %+.1f%% (%d)" % (c, m, n) for c, (m, n) in by_currency(rows, "d_income").items()))
    tot = [sum((r["capital"][k] or 0.0) for r in rows) for k in (0, 1)]
    L.append("СУММА ОДИНОЧНЫХ КАПИТАЛОВ: %.0f -> %.0f (%+.1f%%)" % (tot[0], tot[1], _pct(tot[1], tot[0]) or 0.0))
    return "\n".join(L) + "\n"


def self_test() -> int:
    st_rows = [{"symbol": "EURCAD", "trades": 10, "capital_so50": 100.0, "income": 50.0,
                "income_per_capital_year_pct": 12.0, "control": {"trades": 11}},
               {"symbol": "NZDCHF", "trades": 20, "capital_so50": 200.0, "income": 80.0,
                "income_per_capital_year_pct": 10.0, "control": {"trades": 21}}]
    fa_rows = [dict(st_rows[0], capital_so50=92.0, income=46.0),
               dict(st_rows[1], capital_so50=226.0, income=86.4, trades=19)]
    rows = compare(st_rows, fa_rows)
    assert abs(rows[0]["d_capital"] + 8.0) < 1e-9 and abs(rows[1]["d_capital"] - 13.0) < 1e-9, rows
    bc = by_currency(rows, "d_capital")
    assert bc == {"CAD": (-8.0, 1), "CHF": (13.0, 1)}, bc
    same = [r for r in rows if r["trades"][0] == r["trades"][1]]
    assert [r["symbol"] for r in same] == ["EURCAD"], "a changed trade count must be caught"
    print("t476_world_compare self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    rows = compare(json.load(io.open(STATIC, encoding="utf-8")), json.load(io.open(FAST, encoding="utf-8")))
    text = render(rows)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
