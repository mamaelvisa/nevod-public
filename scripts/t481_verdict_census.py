# -*- coding: utf-8 -*-
"""T-481 ITEM 2: WHICH VERDICTS OF THE PROJECT LEANED ON AN INFLATED ENGINE FLOOR - A CENSUS BY THE SIGNATURE.

THE SIGNATURE. After a truncated stop-out the engine counted the breach loss twice: the floor
(equity_max_drawdown) got the loss booked at the breach PLUS the raw engines' floating after it (T-481.1:
25 737 against 9 866 real on a 10 000 deposit). An honest truncated run cannot lose more than its deposit -
the account is liquidated at the breach - so a registry row whose equity floor EXCEEDS the deposit is the
defect's footprint. It is a lower bound: a double count on a small breach loss can stay under the deposit.
The registries hold no stop-out flag, and the cards that do are too heavy to read by the thousand; the
signature is what can be counted in seconds.

WHAT FOLLOWS FROM THE SIGN OF THE BIAS. On a losing run the inflated floor makes income/floor LESS negative
(-7 012 / 25 737 = -0.27 against -0.71 honest): a stopped-out candidate looked less bad than it was. So a
champion (positive income) is not picked through the defect, while a paired verdict where an ARM stopped out
favoured that arm; verdict_table marks such arms since 28.09, and the engine fix makes the floor honest.

    python -X utf8 scripts/t481_verdict_census.py --self-test
    python -X utf8 scripts/t481_verdict_census.py
"""
# table:ok - a census of registry rows by a defect signature, no arms and no money verdict
import argparse
import glob
import io
import json
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T481_verdict_census.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T481_verdict_census.json")
QUERY = "SELECT run_id, deposit, equity_dd, profit FROM test_runs"


def flagged(rows) -> list:
    """Rows (run_id, deposit, equity_dd, profit) whose floor exceeds the deposit - the T-481 footprint."""
    return [r for r in rows if r[1] and r[2] is not None and abs(float(r[2])) > float(r[1]) * 1.0000001]


def census(root: str = ROOT) -> dict:
    out = {}
    for p in sorted(glob.glob(os.path.join(root, "run_catalog", "**", "registry.sqlite3"), recursive=True)):
        try:
            con = sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True)
            rows = con.execute(QUERY).fetchall()
            con.close()
        except sqlite3.Error:
            continue
        f = flagged(rows)
        if f:
            out[os.path.relpath(os.path.dirname(p), os.path.join(root, "run_catalog"))] = {
                "rows": len(rows), "flagged": len(f), "runs": len({r[0] for r in f}),
                "losing": sum(1 for r in f if (r[3] or 0.0) < 0.0),
                "worst_ratio": round(max(abs(float(r[2])) / float(r[1]) for r in f), 2)}
    return out


def classify(card: dict) -> str:
    """Why a card's floor exceeds its deposit - read from its OWN flags and stop-out block (28.09: the registry
    signature alone is ambiguous, 714 of 3 027 flagged rows ended in profit)."""
    tr = (card.get("test_runs") or [{}])[0] or {}
    flags = card.get("worker_flags") or tr.get("worker_flags") or []
    pl = card.get("payload") or tr
    so = (pl.get("stop_out") or {}) if isinstance(pl, dict) else {}
    out = so.get("outcome") if isinstance(so.get("outcome"), dict) else so
    stopped = bool((out or {}).get("stopped_out"))
    if not flags:
        # no recorded flags (older cards): the numbers still tell a truncation - a run cut at the breach reports
        # income = equity at the breach + profit withdrawn by then - deposit (V6_GBPCAD 1eca9e76: -9 650.18 =
        # 349.82 - 10 000); an absence of flags alone is not a proof of anything
        if not so:
            return "флагов и блока стоп-аута нет - проверки, по-видимому, не было"
        if not stopped:
            return "прочее: проверка есть, стоп-аута нет"
        liq = pl.get("net_profit_liquidation", pl.get("net_profit"))
        dep = pl.get("deposit")
        eq = so.get("combined_equity_usd")
        if None in (liq, dep, eq):
            return "флаги не записаны, чисел для узнавания обрезки нет - класс неизвестен"
        cut = float(eq) + float((out or {}).get("withdrawn_profit_at_breach") or 0.0) - float(dep)
        if abs(float(liq) - cut) <= max(1.0, 0.001 * float(dep)):
            return "T-481: стоп-аут с обрезкой - двойной счёт"
        return "стоп-аут без обрезки"
    if "--check-stop-out" not in flags:
        return "без проверки стоп-аута: счёт в симуляции уходит ниже нуля"
    if stopped and "--truncate-at-stop-out" in flags:
        return "T-481: стоп-аут с обрезкой - двойной счёт"
    if stopped:
        return "стоп-аут без обрезки"
    return "прочее: проверка есть, стоп-аута нет"


def sample_classes(n: int, seed: str = "t481-0928", root: str = ROOT) -> dict:
    """Exact class of a seeded sample of the flagged rows, from their cards."""
    import collections
    import hashlib
    sys.path.insert(0, root)
    from python_bridge.catalog import cardfile
    rows = []
    for p in glob.glob(os.path.join(root, "run_catalog", "**", "registry.sqlite3"), recursive=True):
        try:
            con = sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True)
            got = con.execute("SELECT r.file_path, t.deposit, t.equity_dd, t.profit FROM runs r JOIN test_runs t "
                              "ON t.run_id = r.run_id").fetchall()
            con.close()
        except sqlite3.Error:
            continue
        rows += [r for r in got if r[1] and r[2] is not None and abs(float(r[2])) > float(r[1]) * 1.0000001]
    rows.sort(key=lambda r: hashlib.sha256((seed + r[0]).encode("utf-8")).hexdigest())
    cnt, seen = collections.Counter(), 0
    for r in rows[:n]:
        path = os.path.join(root, r[0].replace("\\", os.sep))
        try:
            cnt[classify(cardfile.read_json(path))] += 1
        except Exception:                                          # noqa: BLE001 - a missing card is counted
            cnt["карточка не читается"] += 1
        seen += 1
    return {"sampled": seen, "of": len(rows), "classes": dict(cnt)}


def render(res: dict, total_regs: int, total_rows: int) -> str:
    import provenance
    L = ["T-481 П.2: ВЕРДИКТЫ, ОПИРАВШИЕСЯ НА ЗАВЫШЕННЫЙ ПОЛ ДВИЖКА - ПЕРЕПИСЬ РЕЕСТРОВ ПО ПОДПИСИ 'ПОЛ БОЛЬШЕ ДЕПОЗИТА'",
         provenance.stamp(profile="реестры run_catalog/**/registry.sqlite3, строки test_runs",
                          units={"реестров": total_regs, "строк": total_rows},
                          window="все окна реестров", source="run_catalog/**/registry.sqlite3"), "",
         "Подпись - нижняя граница: двойной счёт на малом убытке пробоя может остаться под депозитом.", "",
         "  %-44s %7s %9s %7s %8s %9s" % ("каталог", "строк", "с подписью", "конфиг.", "в минусе", "пол/деп max")]
    for k, v in sorted(res.items(), key=lambda kv: -kv[1]["flagged"]):
        L.append("  %-44s %7d %9d %7d %8d %9.2f" % (k[:44], v["rows"], v["flagged"], v["runs"], v["losing"],
                                                   v["worst_ratio"]))
    n = sum(v["flagged"] for v in res.values())
    lose = sum(v["losing"] for v in res.values())
    L += ["", "ИТОГО: строк с подписью %d в %d каталогах из %d реестров (%d строк); из них в минусе %d" % (
        n, len(res), total_regs, total_rows, lose)]
    return "\n".join(L) + "\n"


def self_test() -> int:
    rows = [("a", 10000.0, 25737.35, -7012.0), ("b", 10000.0, 9866.0, -7012.0), ("c", 0.0, 50.0, 1.0),
            ("d", 90000.0, -95000.0, -80000.0), ("e", 5000.0, None, 1.0)]
    f = flagged(rows)
    assert [r[0] for r in f] == ["a", "d"], f          # floor above the deposit, sign of the stored floor ignored
    trunc = ["--check-stop-out", "--truncate-at-stop-out"]
    assert classify({"worker_flags": trunc, "payload": {"stop_out": {"outcome": {"stopped_out": True}}}}).startswith("T-481")
    assert classify({"test_runs": [{"worker_flags": ["--check-stop-out"], "stop_out": {"stopped_out": True}}]}) \
        == "стоп-аут без обрезки"                      # the standard card format keeps flags inside test_runs[0]
    assert classify({"worker_flags": [], "payload": {}}).startswith("флагов и блока стоп-аута нет")
    v6 = {"test_runs": [{"deposit": 10000.0, "net_profit_liquidation": -9650.18, "stop_out": {
        "combined_equity_usd": 349.82, "outcome": {"stopped_out": True, "withdrawn_profit_at_breach": 0.0}}}]}
    assert classify(v6).startswith("T-481"), classify(v6)          # truncation told by the numbers
    v6["test_runs"][0]["net_profit_liquidation"] = 2500.0
    assert classify(v6) == "стоп-аут без обрезки"
    assert classify({"worker_flags": ["--interleaved"], "payload": {}}).startswith("без проверки")
    print("t481_verdict_census self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--sample", type=int, default=300, help="сколько помеченных строк разобрать по их карточкам")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    res = census()
    regs = glob.glob(os.path.join(ROOT, "run_catalog", "**", "registry.sqlite3"), recursive=True)
    total_rows = 0
    for p in regs:
        try:
            con = sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True)
            total_rows += con.execute("SELECT COUNT(*) FROM test_runs").fetchone()[0]
            con.close()
        except sqlite3.Error:
            pass
    text = render(res, len(regs), total_rows)
    smp = sample_classes(a.sample) if a.sample else None
    if smp:
        text += "\nВЫБОРКА %d ПОМЕЧЕННЫХ СТРОК ИЗ %d, КЛАСС ПО ФЛАГАМ И БЛОКУ СТОП-АУТА САМОЙ КАРТОЧКИ:\n" % (
            smp["sampled"], smp["of"])
        for k, v in sorted(smp["classes"].items(), key=lambda kv: -kv[1]):
            text += "  %-58s %4d (%.0f%%)\n" % (k, v, 100.0 * v / max(smp["sampled"], 1))
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps({"catalogs": res, "sample": smp}, ensure_ascii=False,
                                                              indent=1))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
