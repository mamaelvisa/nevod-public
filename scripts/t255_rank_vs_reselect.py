# -*- coding: utf-8 -*-
"""T-255: does rank transfer PREDICT whether re-selection is worth doing?

THE CLAIM UNDER TEST (born 08.09.2026 from T-252 п.3 and T-254). Re-selecting the
champion every fold helps only where the ORDER of configs survives a change of year.
Where it does not, re-selection shuffles noise and the chain would be better off
frozen. On the four legs measured so far the story held: EURCAD (+0.50) was the one
leg where re-selection won; AUDCAD (-0.38), NZDUSD (-0.03) and EURUSD (+0.26) were
better frozen. USDCAD and GBPUSD were decided without the rank number at all - this
tool puts both halves in one table so the claim can fail.

It reads what other instruments already wrote: the rank reports of
t252_rank_stability.py and the chain-vs-frozen reports of t253_chain_reselect.py.
Nothing is recomputed, so the table cannot quietly disagree with the reports.

    python -X utf8 scripts/t255_rank_vs_reselect.py
    python -X utf8 scripts/t255_rank_vs_reselect.py --self-test
"""
import argparse
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORTS = os.path.join(ROOT, "docs", "reports")
LEGS = ("AUDCAD", "EURUSD", "NZDUSD", "USDCAD", "GBPUSD", "EURCAD")


def rank_row(symbol: str, reports: str = REPORTS) -> dict:
    """rho и доля совпавших победителей на НЕПЕРЕСЕКАЮЩИХСЯ окнах."""
    p = os.path.join(reports, "T252_rank_stability_%s.txt" % symbol)
    try:
        txt = io.open(p, encoding="utf-8").read()
    except OSError:
        return {}
    m = re.search(r"НЕПЕРЕСЕКАЮЩИЕСЯ окна\s+пар (\d+): ранговая корреляция медиана ([+-][\d.]+).*?"
                  r"победитель тот же в (\d+)% пар", txt, flags=re.S)
    if not m:
        return {}
    return {"pairs": int(m.group(1)), "rho": float(m.group(2)), "same_top_pct": int(m.group(3))}


def outcome_row(symbol: str, reports: str = REPORTS) -> dict:
    """Суммы A (переотбор) и B (заморозка) из отчёта T-254 по ноге."""
    p = os.path.join(reports, "T254_pass0_%s.txt" % symbol)
    try:
        txt = io.open(p, encoding="utf-8").read()
    except OSError:
        return {}
    # T-520: the report line is "СУММЫ: A ..." (before 02.10), "СУММЫ КАЖДОГО СТОЛБЦА ПО ЕГО СОБСТВЕННЫМ ФОЛДАМ (...): A ..." (after dw-06 F01), and since the three accountings of the chain
    # (t253 docstring) a PAIRED line over A FLAT - the clean account of re-selection (every fold's champion from a flat start, liquidated at the end): "(A плоск X, B Y)", both over the SAME folds.
    # and, since the interval reading, a VERDICT line: B against the span between A flat and A carry - the winner is named only where B lies outside it
    v = re.search(r"ВЕРДИКТ ПО ОТРЕЗКУ A \[плоск (-?[\d.]+) \.\. carry (-?[\d.]+)\] против B (-?[\d.]+) на тех же \d+ фолдах: (B лучше|A лучше|неопределённо)", txt)
    if v:
        a, b = float(v.group(1)), float(v.group(3))
        word = {"B лучше": "заморозка", "A лучше": "переотбор"}.get(v.group(4), "неопределённо")
        return {"a": a, "b": b, "winner": word}
    f = re.search(r"ПАРНО по фолдам: B лучше A плоского в \d+ из \d+, сумма B-A плоского по этим \d+ фолдам [+-]?[\d.]+ \(A плоск (-?[\d.]+), B (-?[\d.]+)\)", txt)
    if f:
        a, b = float(f.group(1)), float(f.group(2))
        return {"a": a, "b": b, "winner": "переотбор" if a > b else "заморозка"}
    # older formats: the like-for-like comparison is the PAIRED line "сумма B-A по этим N фолдам": B is taken over the folds A has (the frozen run also has fold0, where the chain has no row)
    m = re.search(r"СУММЫ[^:\n]*: A \(переотбор\) (-?[\d.]+), B \(заморожен\) (-?[\d.]+)", txt)
    if not m:
        return {}
    a, b = float(m.group(1)), float(m.group(2))
    d = re.search(r"ПАРНО по фолдам: B лучше A в \d+ из \d+, сумма B-A по этим \d+ фолдам ([+-]?[\d.]+)", txt)
    if d:
        b = a + float(d.group(1))
    return {"a": a, "b": b, "winner": "переотбор" if a > b else "заморозка"}


def verdict(rows: list) -> dict:
    """Связка держится, если знак rho совпадает с тем, кто выиграл: rho > 0 -> переотбор."""
    ok = bad = 0
    for r in rows:
        if r.get("rho") is None or r.get("winner") in (None, "", "неопределённо"):
            continue                                   # a leg whose outcome is not determined by the span of the two chain readings is not judged
        predicted = "переотбор" if r["rho"] > 0 else "заморозка"
        if predicted == r["winner"]:
            ok += 1
        else:
            bad += 1
    return {"ok": ok, "bad": bad, "n": ok + bad}


def render(rows: list, v: dict) -> str:
    import provenance
    L = ["ПЕРЕНОС РАНГА ПРОТИВ ИСХОДА ПЕРЕОТБОРА (T-255): предсказывает ли одно другое",
         provenance.stamp(profile="отчёты docs/reports/T252_rank_stability_<нога> и T254_pass0_<нога>",
                          units={"исход": "вердикт по отрезку между плоским счётом цепи и carry (t253_chain_reselect): победитель назван только где заморозка вне отрезка"},
                          window="десять кварталов OOS", source="scripts/t255_rank_vs_reselect.py"),
         "rho - ранговая корреляция на НЕПЕРЕСЕКАЮЩИХСЯ годовых окнах (T-252 п.3);",
         "A и B - суммы OOS за десять кварталов: переотбор каждый фолд против одного замороженного конфига (T-254)",
         "",
         "%-8s %7s %10s %12s %12s %-12s %-12s %s" %
         ("нога", "rho", "победит.%", "A переотбор", "B заморозка", "кто выиграл", "по rho ждём", "сходится")]
    for r in rows:
        rho = ("%+.2f" % r["rho"]) if r.get("rho") is not None else "-"
        pred = ("переотбор" if r["rho"] > 0 else "заморозка") if r.get("rho") is not None else "-"
        ok = "-" if (pred == "-" or r.get("winner") in (None, "", "неопределённо")) else ("да" if pred == r["winner"] else "НЕТ")
        L.append("%-8s %7s %9s%% %12s %12s %-12s %-12s %s" % (
            r["symbol"], rho,
            r.get("same_top_pct", "-"),
            ("%.0f" % r["a"]) if r.get("a") is not None else "-",
            ("%.0f" % r["b"]) if r.get("b") is not None else "-",
            r.get("winner", "-"), pred, ok))
    L.append("")
    if v["n"]:
        L.append("СВЯЗКА: знак rho совпал с исходом на %d ногах из %d." % (v["ok"], v["n"]))
        if v["bad"]:
            L.append("НЕ СОВПАЛ на %d - связка НЕ ПОДТВЕРЖДЕНА в этой форме, её надо либо уточнить, либо снять."
                     % v["bad"])
    else:
        L.append("СВЯЗКА: судить нечем - нет ни одной ноги с обоими числами.")
    L.append("")
    L.append("ЧИТАТЬ ТАК: одна нога с несовпадением уже делает правило «rho > 0 - переотбор полезен» неверным")
    L.append("как закон; это не мешает ему быть полезным как ПРИЗНАК, но тогда так и надо говорить.")
    return "\n".join(L) + "\n"


def collect(legs=LEGS, reports: str = REPORTS) -> list:
    out = []
    for sym in legs:
        row = {"symbol": sym}
        row.update(rank_row(sym, reports))
        row.update(outcome_row(sym, reports))
        out.append(row)
    return out


def self_test() -> int:
    import tempfile
    d = tempfile.mkdtemp(prefix="t255_")
    io.open(os.path.join(d, "T252_rank_stability_XXXUSD.txt"), "w", encoding="utf-8").write(
        "перекрывающиеся окна     пар 352: ранговая корреляция медиана +0.58 (от -0.90 до +1.00), победитель тот же в 28% пар, его перцентиль в другом окне 75\n"
        "НЕПЕРЕСЕКАЮЩИЕСЯ окна    пар 351: ранговая корреляция медиана -0.38 (от -0.90 до +0.85), победитель тот же в 5% пар, его перцентиль в другом окне 25\n")
    io.open(os.path.join(d, "T254_pass0_XXXUSD.txt"), "w", encoding="utf-8").write(
        "СУММЫ: A (переотбор) -373, B (заморожен) 816, C (холодные старты) 3361\n")
    # the report format after dw-06 F01/F02: own-folds line + paired line; B is taken over the folds the chain has
    io.open(os.path.join(d, "T254_pass0_YYYUSD.txt"), "w", encoding="utf-8").write(
        "СУММЫ КАЖДОГО СТОЛБЦА ПО ЕГО СОБСТВЕННЫМ ФОЛДАМ (друг с другом не сопоставимы, если где-то дыра): A (переотбор) 1615, B (заморожен) 816, C (холодные старты) 3361\n"
        "ПАРНО по фолдам: B лучше A в 1 из 9, сумма B-A по этим 9 фолдам -874\n")
    o2 = outcome_row("YYYUSD", d)
    assert o2["a"] == 1615.0 and o2["b"] == 741.0 and o2["winner"] == "переотбор", o2
    # the format with the flat accounting of the chain: A flat and B over the same folds, taken from the paired line
    io.open(os.path.join(d, "T254_pass0_ZZZUSD.txt"), "w", encoding="utf-8").write(
        "СУММЫ КАЖДОГО СТОЛБЦА ПО ЕГО СОБСТВЕННЫМ ФОЛДАМ (...): A carry 1615, A плоск 1002, B (заморожен) 816, C (холодные старты) 3361; A carry-liq (...) -373\n"
        "ПАРНО по фолдам: B лучше A плоского в 3 из 9, сумма B-A плоского по этим 9 фолдам -261 (A плоск 1002, B 741)\n")
    o3 = outcome_row("ZZZUSD", d)
    assert o3["a"] == 1002.0 and o3["b"] == 741.0 and o3["winner"] == "переотбор", o3
    # the interval verdict: the winner is named only where B lies outside the span of the two chain readings; inside it the leg is not judged
    for sym, word, want in (("WWWUSD", "B лучше", "заморозка"), ("VVVUSD", "A лучше", "переотбор"), ("UUUUSD", "неопределённо", "неопределённо")):
        io.open(os.path.join(d, "T254_pass0_%s.txt" % sym), "w", encoding="utf-8").write(
            "ВЕРДИКТ ПО ОТРЕЗКУ A [плоск -5443 .. carry 2629] против B 2576 на тех же 9 фолдах: %s\n" % word)
        assert outcome_row(sym, d)["winner"] == want, (sym, outcome_row(sym, d))
    assert verdict([{"symbol": "Q", "rho": 0.4, "winner": "неопределённо"}])["n"] == 0
    r = rank_row("XXXUSD", d)
    assert r["rho"] == -0.38 and r["same_top_pct"] == 5 and r["pairs"] == 351, r
    o = outcome_row("XXXUSD", d)
    assert o["winner"] == "заморозка" and o["a"] == -373.0
    rows = collect(("XXXUSD",), d)
    v = verdict(rows)
    assert v == {"ok": 1, "bad": 0, "n": 1}, v
    txt = render(rows, v)
    assert "совпал с исходом на 1 ногах из 1" in txt and "да" in txt
    # нога, где знак не совпал, обязана ломать связку вслух
    rows2 = [{"symbol": "Z", "rho": 0.5, "a": 100.0, "b": 200.0, "winner": "заморозка", "same_top_pct": 30}]
    v2 = verdict(rows2)
    assert v2["bad"] == 1
    assert "НЕ ПОДТВЕРЖДЕНА" in render(rows2, v2)
    # нога без одного из чисел не судится вовсе
    assert verdict([{"symbol": "Q", "rho": 0.1}])["n"] == 0
    print("самопроверка t255_rank_vs_reselect: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=os.path.join(REPORTS, "T255_rank_vs_reselect.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rows = collect()
    v = verdict(rows)
    txt = render(rows, v)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 1 if v.get("bad") else 0


if __name__ == "__main__":
    sys.exit(main())
