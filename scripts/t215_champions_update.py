# -*- coding: utf-8 -*-
"""Upsert a symbol's PASSPORTED champion into run_catalog/T215_CHAMPIONS/
champions.json (and its tracked copy docs/reports/T215_passport_champions.json)
from a certified catalog: the best card by income/floor AMONG THOSE WITH A CERT.

Born 05.09 with the first passport campaign (T-215 p.3): 49 of 100 EURUSD cards
got a passport, and the drivers read the champion from this list - a champion
change must be a command, not a hand edit.

    python -X utf8 scripts/t215_certify_catalog.py --catalog T215_PASSPORT_EURUSD --symbol EURUSD
    python -X utf8 scripts/t215_champions_update.py --catalog T215_PASSPORT_EURUSD --symbol EURUSD
"""
import argparse
import glob
import io
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
LIST = os.path.join("run_catalog", "T215_CHAMPIONS", "champions.json")
COPY = os.path.join("docs", "reports", "T215_passport_champions.json")


def passported_cards(root: str, catalog: str) -> list:
    """(ratio, income, floor, trades, run_id, card path) of every card of the
    catalog that has a cert on disk - the judge decides, not the campaign."""
    import champion_judge as cj
    out = []
    for p in cardfile.card_paths(os.path.join(root, "run_catalog", catalog)):
        if p.endswith(".cert.json") or os.path.basename(p) in ("arms.json", "manifest.json"):
            continue
        if not os.path.exists(cj.cert_path(p)):
            continue
        try:
            card = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        tr = (card.get("test_runs") or [{}])[0] or {}
        m = tr.get("metrics") or tr
        inc, fl = m.get("net_profit_liquidation"), m.get("equity_max_drawdown")
        if inc is None or not fl:
            continue
        trades = m.get("trades") or m.get("total_trades") or tr.get("trades")
        rid = (card.get("run_id") or os.path.basename(p).rsplit("_", 1)[-1][:8])[:8]
        out.append((inc / abs(fl), inc, abs(fl), trades, rid, p))
    out.sort(reverse=True)
    return out


def upsert(root: str, catalog: str, symbol: str, top_k: int = 5, write: bool = True) -> dict:
    import champion_judge as cj
    rows = passported_cards(root, catalog)
    if not rows:
        raise SystemExit("[t215] в %s нет ни одной карточки с паспортом - сначала t215_certify_catalog" % catalog)
    lst_path = os.path.join(root, LIST)
    lst = json.load(io.open(lst_path, encoding="utf-8")) if os.path.exists(lst_path) else []
    prev = next((e for e in lst if (e.get("symbol") or "").upper() == symbol.upper()), None)
    top = [{"rank": i + 1, "run_id": rid, "score": round(r, 4),
            "source": os.path.relpath(p, root), "result_card": "%s__passport_%s" % (symbol, rid),
            "liquidation": round(inc), "floor": round(fl), "trades": trades}
           for i, (r, inc, fl, trades, rid, p) in enumerate(rows[:top_k])]
    entry = {"catalog": catalog, "family": catalog, "symbol": symbol.upper(),
             "objective": "passport lab-4y + income/floor (liquidation), certified by champion_judge",
             "judge_version": getattr(cj, "JUDGE_VERSION", "?"), "run_id": rows[0][4],
             "score": round(rows[0][0], 4), "top": top, "updated": datetime.now().strftime("%Y-%m-%d %H:%M")}
    if prev is None:
        verdict = "новый"
    elif rows[0][0] > float(prev.get("score") or 0):
        verdict = "лучше прежнего %s (%.4f)" % (prev["run_id"], prev["score"])
    else:
        verdict = "НЕ лучше прежнего %s (%.4f) - список не тронут" % (prev["run_id"], prev["score"])
    print("[t215] %s: паспортных карточек %d, лучшая %s доход/пол %.4f (доход %.0f, пол %.0f, сделок %s) - %s"
          % (symbol, len(rows), rows[0][4], rows[0][0], rows[0][1], rows[0][2], rows[0][3], verdict))
    if prev is not None and rows[0][0] <= float(prev.get("score") or 0):
        return entry
    if write:
        lst = [e for e in lst if (e.get("symbol") or "").upper() != symbol.upper()] + [entry]
        lst.sort(key=lambda e: e["symbol"])
        os.makedirs(os.path.dirname(lst_path), exist_ok=True)
        io.open(lst_path, "w", encoding="utf-8").write(json.dumps(lst, ensure_ascii=False, indent=1))
        io.open(os.path.join(root, COPY), "w", encoding="utf-8").write(json.dumps(lst, ensure_ascii=False, indent=1))
        print("[t215] список обновлён: %s (+ копия %s), записей %d" % (LIST, COPY, len(lst)))
    return entry


def self_test() -> int:
    import tempfile
    import champion_judge as cj
    with tempfile.TemporaryDirectory(prefix="t215_upd_") as tmp:
        cat = os.path.join(tmp, "run_catalog", "T215_PASSPORT_XXX")
        os.makedirs(cat)
        os.makedirs(os.path.join(tmp, "docs", "reports"))
        old_cert, old_root = cj.CERT_DIR, cj.ROOT
        cj.ROOT = tmp
        cj.CERT_DIR = os.path.join(tmp, "run_catalog", "CHAMPION_CERTS")
        os.makedirs(cj.CERT_DIR)
        try:
            for rid, inc, certified in (("aaaa1111", 300.0, True), ("bbbb2222", 900.0, False), ("cccc3333", 200.0, True)):
                p = os.path.join(cat, "XXX_NA_NA_NA_BS_%s.json" % rid)
                io.open(p, "w", encoding="utf-8").write(json.dumps({"run_id": rid, "config": {}, "test_runs": [
                    {"metrics": {"net_profit_liquidation": inc, "equity_max_drawdown": -100.0, "trades": 10}}]}))
                if certified:
                    io.open(cj.cert_path(p), "w", encoding="utf-8").write("{}")
            e = upsert(tmp, "T215_PASSPORT_XXX", "XXX", write=True)
            assert e["run_id"] == "aaaa1111", e            # bbbb has no cert: never the champion
            lst = json.load(io.open(os.path.join(tmp, LIST), encoding="utf-8"))
            assert [x["symbol"] for x in lst] == ["XXX"] and len(lst[0]["top"]) == 2, lst
            # a worse catalog does not displace the champion
            cat2 = os.path.join(tmp, "run_catalog", "T215_PASSPORT_XXX2")
            os.makedirs(cat2)
            p = os.path.join(cat2, "XXX_NA_NA_NA_BS_dddd4444.json")
            io.open(p, "w", encoding="utf-8").write(json.dumps({"run_id": "dddd4444", "config": {}, "test_runs": [
                {"metrics": {"net_profit_liquidation": 100.0, "equity_max_drawdown": -100.0, "trades": 1}}]}))
            io.open(cj.cert_path(p), "w", encoding="utf-8").write("{}")
            upsert(tmp, "T215_PASSPORT_XXX2", "XXX", write=True)
            lst = json.load(io.open(os.path.join(tmp, LIST), encoding="utf-8"))
            assert lst[0]["run_id"] == "aaaa1111", lst
        finally:
            cj.CERT_DIR, cj.ROOT = old_cert, old_root
    print("самопроверка t215_champions_update: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--catalog")
    ap.add_argument("--symbol")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.catalog or not a.symbol:
        ap.error("--catalog и --symbol обязательны")
    upsert(ROOT, a.catalog, a.symbol, a.top, write=not a.dry)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
