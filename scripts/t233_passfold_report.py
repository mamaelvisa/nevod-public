# -*- coding: utf-8 -*-
"""T-233: paired fold-by-fold verdict of PASSPORT-selected walk-forward campaigns
against their income/floor-selected bases (the eight *_PASSFOLD catalogs).

Wraps scripts/wf_compare.py (one pair at a time, rule "best") and tallies what
the standing rule asks for - a PAIRED count, not sums: per fold, is the
passport champion's OOS net_liq better or worse than the base's, and is its hang
price (net - net_liq) lower or higher. Per campaign it keeps wf_compare's own
lines (sum, worst fold, selection noise, RECF medians) so the caveat "delta is
below the selection noise" travels with the number.

    python -X utf8 scripts/t233_passfold_report.py
    python -X utf8 scripts/t233_passfold_report.py --campaigns T58_EURGBP,T58_EURCHF
    python -X utf8 scripts/t233_passfold_report.py --self-test
"""
import argparse
import io
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAMPAIGNS = ("T40A_EURCAD", "T40A_GBPJPY", "T40B_EURCAD", "T40B_GBPJPY",
             "T58_EURCHF", "T58_EURGBP", "T58_GBPCAD", "T58_NZDCAD")
SUFFIX = "_PASSFOLD"
REPORT = os.path.join(ROOT, "docs", "reports", "T233_passfold_compare.txt")
ROW_RE = re.compile(r"^(fold\d+)\s+(\S+)\s+(-?[0-9.]+)\s+(-?[0-9.]+)\s+([+-][0-9.]+)\s+±(\d+)\s+(\d+)\s+(\d+)\s*$")
KEEP_RE = re.compile(r"^(СУММА net_liq|ХУДШИЙ ФОЛД|сравнено фолдов|   кандидат лучше|   средняя разность|"
                     r"ШУМ ОТБОРА|ВЕРДИКТ|ЦЕНА ВИСЯКА|\s+кандидат медиана|КАРТИНА|RECF)")


def parse(text: str) -> dict:
    """Rows + the summary lines of one wf_compare output."""
    rows, keep = [], []
    for ln in text.splitlines():
        m = ROW_RE.match(ln)
        if m:
            rows.append({"fold": m.group(1), "window": m.group(2), "base": float(m.group(3)),
                         "cand": float(m.group(4)), "delta": float(m.group(5)), "noise": int(m.group(6)),
                         "hang_base": int(m.group(7)), "hang_cand": int(m.group(8))})
        elif KEEP_RE.match(ln):
            keep.append(ln.rstrip())
    return {"rows": rows, "keep": keep}


def tally(rows: list) -> dict:
    better = sum(1 for r in rows if r["delta"] > 0)
    worse = sum(1 for r in rows if r["delta"] < 0)
    hang_lower = sum(1 for r in rows if r["hang_cand"] < r["hang_base"])
    hang_higher = sum(1 for r in rows if r["hang_cand"] > r["hang_base"])
    hang_same = len(rows) - hang_lower - hang_higher
    heavy_base = sum(1 for r in rows if r["hang_base"] > 100)
    heavy_cand = sum(1 for r in rows if r["hang_cand"] > 100)
    return {"n": len(rows), "better": better, "worse": worse, "hang_lower": hang_lower,
            "hang_higher": hang_higher, "hang_same": hang_same, "heavy_base": heavy_base, "heavy_cand": heavy_cand}


def compare(campaign: str, rule: str = "best", base_suffix: str = "", cand_suffix: str = None) -> str:
    """base = <campaign><base_suffix>, candidate = <campaign><cand_suffix> (default SUFFIX);
    with base_suffix "_CARRY" and cand_suffix "_PASSFOLD_CARRY" the same paired verdict is
    taken on carry-over chains (T-221) instead of flat folds."""
    cand_suffix = SUFFIX if cand_suffix is None else cand_suffix
    cmd = [sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "wf_compare.py"),
           os.path.join(ROOT, "run_catalog", campaign + base_suffix),
           os.path.join(ROOT, "run_catalog", campaign + cand_suffix),
           "--rule", rule]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT, timeout=600)
    return (r.stdout or "") + ("\n[stderr] " + r.stderr[-400:] if r.returncode else "")


def render(results: dict) -> str:
    L = ["ПАСПОРТ ПО ФОЛДАМ ПРОТИВ ОТБОРА ПО ДОХОД/ПОЛ (T-233): парно по фолдам, OOS net_liq, правило best",
         "кандидат = кампания *_PASSFOLD (цель passport, профиль fold), эталон = та же кампания с целью income/floor", ""]
    tot = {"n": 0, "better": 0, "worse": 0, "hang_lower": 0, "hang_higher": 0, "hang_same": 0, "heavy_base": 0, "heavy_cand": 0}
    L.append("%-13s %5s %6s %5s | %8s %8s %6s | %10s %10s" % ("кампания", "фолд.", "лучше", "хуже", "вис.ниже", "вис.выше", "равно", "тяж.этал", "тяж.канд"))
    for name, res in results.items():
        t = tally(res["rows"])
        for k in tot:
            tot[k] += t[k]
        L.append("%-13s %5d %6d %5d | %8d %8d %6d | %10d %10d" % (
            name, t["n"], t["better"], t["worse"], t["hang_lower"], t["hang_higher"], t["hang_same"], t["heavy_base"], t["heavy_cand"]))
    L.append("%-13s %5d %6d %5d | %8d %8d %6d | %10d %10d" % (
        "ИТОГО", tot["n"], tot["better"], tot["worse"], tot["hang_lower"], tot["hang_higher"], tot["hang_same"], tot["heavy_base"], tot["heavy_cand"]))
    L.append("")
    L.append("ПАРНО: паспортный чемпион лучше эталона по OOS net_liq в %d фолдах из %d, хуже в %d; цена висяка ниже в %d, выше в %d, равна в %d; "
             "тяжёлых висяков (> 100) у эталона %d, у кандидата %d." % (
                 tot["better"], tot["n"], tot["worse"], tot["hang_lower"], tot["hang_higher"], tot["hang_same"], tot["heavy_base"], tot["heavy_cand"]))
    L.append("")
    for name, res in results.items():
        L.append("=== " + name)
        for r in res["rows"]:
            L.append("  %-6s %-24s %9.1f %9.1f %+9.1f  шум +-%-4d висяк %4d -> %-4d" % (
                r["fold"], r["window"], r["base"], r["cand"], r["delta"], r["noise"], r["hang_base"], r["hang_cand"]))
        for ln in res["keep"]:
            L.append("  " + ln)
        L.append("")
    L.append("ЧИТАТЬ ТАК: счёт парный по фолдам (правило CLAUDE.md); wf_compare в каждой кампании честно пишет, что дельта")
    L.append("меньше шума отбора топ-3 - по одной кампании это не доказательство, по восьми считается знаковый счёт фолдов.")
    L.append("Цена висяка = net - net_liq фолда (что осталось открытым на срезе); «тяжёлый» = больше 100.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    sample = ("правило отбора строки: best\n"
              "fold0    2023-12-01..2024-03-01       -291.0       42.2     +333.2     ±134       354        46\n"
              "fold2    2024-06-01..2024-09-01            -            нет данных\n"
              "fold9    2026-03-01..2026-06-01        249.2       93.6     -155.7     ±923         0        14\n"
              "\nСУММА net_liq                          752.2     2585.3    +1833.1   (+243.7%)\n"
              "сравнено фолдов: 9 из 10\n   кандидат лучше в 8, хуже в 1; знаковый тест p = 0.039\n"
              "RECF по отдельности (медианы): IS 0.933 -> 1.348 (x1.44), OOS 0.647 -> 0.785 (x1.21)\n")
    res = parse(sample)
    assert len(res["rows"]) == 2 and res["rows"][0]["hang_cand"] == 46 and res["rows"][1]["delta"] == -155.7
    t = tally(res["rows"])
    assert (t["better"], t["worse"], t["hang_lower"], t["hang_higher"], t["heavy_base"], t["heavy_cand"]) == (1, 1, 1, 1, 1, 0)
    assert any(k.startswith("RECF") for k in res["keep"]) and any(k.startswith("сравнено") for k in res["keep"])
    txt = render({"X": res})
    assert "ПАРНО: паспортный чемпион лучше эталона по OOS net_liq в 1 фолдах из 2" in txt
    print("самопроверка t233_passfold_report: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--campaigns", default=",".join(CAMPAIGNS))
    ap.add_argument("--rule", default="best")
    ap.add_argument("--base-suffix", default="", help="суффикс базы (например _CARRY - цепи T-221)")
    ap.add_argument("--cand-suffix", default=None, help="суффикс кандидата (умолчание _PASSFOLD; _PASSFOLD_CARRY для цепей)")
    ap.add_argument("--out", default=None, help="файл отчёта (умолчание docs/reports/T233_passfold_compare.txt)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    results = {}
    for c in [x.strip() for x in a.campaigns.split(",") if x.strip()]:
        results[c] = parse(compare(c, a.rule, a.base_suffix, a.cand_suffix))
        print("%s: фолдов %d" % (c, len(results[c]["rows"])), flush=True)
    txt = render(results)
    if a.base_suffix or a.cand_suffix:
        txt = txt.replace("правило best", "правило best, база %s, кандидат %s"
                          % (a.base_suffix or "(плоская)", a.cand_suffix or SUFFIX), 1)
    out = a.out or REPORT
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt.split("\n\n")[1] if "\n\n" in txt else txt)
    print("отчёт:", os.path.relpath(out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
