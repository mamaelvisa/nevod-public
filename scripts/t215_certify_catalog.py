# -*- coding: utf-8 -*-
"""Judge EVERY card of a catalog with champion_judge, write certs for the
passported ones, print the top by income/floor with a trades column.

Born 05.09 from the first passport campaign (T-215 p.3): the optimizer's own
gate said 49 of 100, and the only honest count is the judge's, card by card.

    python -X utf8 scripts/t215_certify_catalog.py --catalog T215_PASSPORT_EURUSD --symbol EURUSD
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def ratio_of(card: dict):
    tr = (card.get("test_runs") or [{}])[0] or {}
    m = tr.get("metrics") or tr
    inc, fl = m.get("net_profit_liquidation"), m.get("equity_max_drawdown")
    trades = m.get("trades") or m.get("total_trades") or tr.get("trades")
    if inc is None or not fl:
        return None, inc, fl, trades
    return inc / abs(fl), inc, abs(fl), trades


def certify(catalog: str, symbol: str, write: bool = True, top: int = 10) -> dict:
    import champion_judge as cj
    load_card, write_cert = cj.load_card, cj.write_cert
    cat = os.path.join(ROOT, "run_catalog", catalog)
    rows, passed, refused = [], 0, {}
    for p in cardfile.card_paths(cat):
        if p.endswith(".cert.json") or os.path.basename(p) in ("arms.json", "manifest.json"):
            continue
        try:
            card = load_card(p)
        except Exception:  # noqa: BLE001 - not a card
            continue
        if "config" not in card:
            continue
        cert = cj.judge_card(card, symbol, "lab-4y", card_ref=os.path.relpath(p, ROOT))
        r, inc, fl, trades = ratio_of(card)
        ok = bool(cert.get("passed"))
        if ok:
            passed += 1
            if write:
                write_cert(cert, p)
        else:
            for k, v in (cert.get("criteria") or {}).items():
                if not v.get("ok") and k in ("window_days", "has_monster", "both_legs", "no_dead_side",
                                             "finite_deposit", "validator_clean"):
                    refused[k] = refused.get(k, 0) + 1
        rows.append((r if r is not None else -1e9, inc, fl, trades, ok, os.path.basename(p)))
    rows.sort(reverse=True)
    print("СЕРТИФИКАЦИЯ КАТАЛОГА %s (%s): карточек %d, паспорт %d, отказ %d; причины отказа %s"
          % (catalog, symbol, len(rows), passed, len(rows) - passed,
             ", ".join("%s x%d" % kv for kv in sorted(refused.items(), key=lambda x: -x[1])) or "-"))
    print("%-9s %9s %9s %7s  %-8s %s" % ("доход/пол", "доход", "пол", "сделок", "паспорт", "карточка"))
    for r, inc, fl, trades, ok, name in rows[:top]:
        print("%9.3f %9.0f %9.0f %7s  %-8s %s" % (r, inc or 0, fl or 0, trades if trades is not None else "-",
                                                 "ДА" if ok else "нет", name))
    return {"cards": len(rows), "passed": passed, "refused": refused,
            "top": [dict(ratio=r, income=inc, floor=fl, trades=trades, passport=ok, card=name)
                    for r, inc, fl, trades, ok, name in rows[:top]]}


def self_test() -> int:
    """Counting and cert writing, with the judge replaced by a marker: the judge
    itself is tested in tests/test_judge_card_fallbacks.py and needs the real
    tape (has_monster) - a synthetic card can never pass it."""
    import tempfile
    import champion_judge as cj
    with tempfile.TemporaryDirectory(prefix="t215_cert_") as tmp:
        cat = os.path.join(tmp, "run_catalog", "T215_X")
        os.makedirs(cat)
        old_root, old_cert, old_judge, old_cj_root = globals()["ROOT"], cj.CERT_DIR, cj.judge_card, cj.ROOT
        globals()["ROOT"] = tmp
        cj.ROOT = tmp
        cj.CERT_DIR = os.path.join(tmp, "run_catalog", "CHAMPION_CERTS")

        def fake_judge(card, symbol, profile="lab-4y", card_ref=""):
            ok = bool(card["config"].get("ok"))
            return {"passed": ok, "criteria": {"both_legs": {"ok": ok, "note": "маркер"}}}
        cj.judge_card = fake_judge
        try:
            for name, ok, inc in (("X_a", True, 100.0), ("X_b", False, 300.0)):
                io.open(os.path.join(cat, name + ".json"), "w", encoding="utf-8").write(json.dumps(
                    {"config": {"ok": ok}, "test_runs": [{"metrics": {
                        "net_profit_liquidation": inc, "equity_max_drawdown": -50.0, "trades": 3}}]}))
            res = certify("T215_X", "EURUSD", write=True, top=5)
            assert res["cards"] == 2 and res["passed"] == 1, res
            assert res["refused"].get("both_legs") == 1, res
            assert res["top"][0]["card"] == "X_b.json" and not res["top"][0]["passport"], res
            certs = glob.glob(os.path.join(cj.CERT_DIR, "*.cert.json"))
            assert len(certs) == 1, certs
        finally:
            globals()["ROOT"] = old_root
            cj.CERT_DIR = old_cert
            cj.judge_card = old_judge
            cj.ROOT = old_cj_root
    print("самопроверка t215_certify_catalog: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--catalog")
    ap.add_argument("--symbol")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--dry", action="store_true", help="судить, паспорта не писать")
    ap.add_argument("--out", default=None, help="json с итогом")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.catalog or not a.symbol:
        ap.error("--catalog и --symbol обязательны")
    res = certify(a.catalog, a.symbol, write=not a.dry, top=a.top)
    if a.out:
        io.open(a.out, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
