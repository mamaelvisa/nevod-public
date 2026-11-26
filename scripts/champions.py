# -*- coding: utf-8 -*-
"""Which card is THE champion of a symbol right now - one answer for every
driver (operator, 05.09: «переключай драйверы на T215_CHAMPIONS»).

Two lists exist:
  run_catalog/T215_CHAMPIONS/champions.json - cards with a PASSPORT (T-215):
      judged on 2022-06..2026-07, deposit 90 000; today EURCAD and NZDCAD.
  run_catalog/T187_CHAMPIONS/champions.json - the nominal champions of the
      five-month 2025 selection, one per symbol, passport 0 of 15.

The rule: the passported list wins wherever it has the symbol; otherwise
the nominal champion is returned, and the passport gate (champion_judge
.require_cert) refuses it unless the driver was told --uncertified. Every
answer says which list it came from, so a report can print «паспортный» or
«номинальный» next to the number instead of leaving the reader to guess.

    from champions import champion_card, effective, all_effective
    champion_card("NZDCAD")   -> run_catalog/V9_NZDCAD_CONS/<card>.json (T215)
    champion_card("EURGBP")   -> run_catalog/V9_EURGBP_CONS/<card>.json (T187)
"""
import glob
import io
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys  # noqa: E402
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
T215_LIST = os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")
T187_LIST = os.path.join(ROOT, "run_catalog", "T187_CHAMPIONS", "champions.json")


def _load(path: str) -> list:
    if not os.path.exists(path):
        return []
    try:
        return json.load(io.open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _card_by_run_id(catalog: str, run_id8: str, root: str = ROOT) -> str:
    hits = [p for p in cardfile.card_paths(os.path.join(root, "run_catalog", catalog))
            if run_id8 in os.path.basename(p) and not p.endswith(".cert.json")]
    return hits[0] if hits else ""


def effective(symbol: str, t215: str = T215_LIST, t187: str = T187_LIST, root: str = ROOT) -> dict:
    """{"symbol", "list", "passported", "run_id", "catalog", "source"}.
    `source` is the card path (empty when the card cannot be found).

    УЗКОЕ МЕСТО ЗАПРЕТА (11.09.2026). Отстранённый символ (docs/symbol_bans.yaml)
    сюда не проходит: решение «эта пара нам не подходит» обязано жить в файле, а не
    в памяти агента, иначе следующая кампания вернёт её из списка ног молча. Клапан
    именной: NEVOD_ALLOW_BANNED=<символ>."""
    symbol = symbol.upper()
    try:
        from symbol_bans import check_allowed
    except ImportError:                                        # noqa: BLE001
        check_allowed = None
    if check_allowed is not None:
        check_allowed(symbol)
    for r in _load(t215):
        if (r.get("symbol") or "").upper() == symbol:
            top = r.get("top") or []
            src = (top[0].get("source") if top else None) or ""
            # the list names the card as it was written (.json); since T-231 the file
            # may be its .json.gz twin - resolve, or every passported champion "vanishes"
            path = cardfile.resolve(os.path.join(root, src)) if src else _card_by_run_id(
                r.get("catalog", "V9_%s_CONS" % symbol), str(r.get("run_id"))[:8], root)
            return {"symbol": symbol, "list": "T215", "passported": True, "run_id": str(r.get("run_id"))[:8],
                    "catalog": r.get("catalog", "V9_%s_CONS" % symbol), "source": path if os.path.exists(path) else "",
                    "realmoney": r.get("realmoney")}
    for r in _load(t187):
        if r.get("catalog") == "V9_%s_CONS" % symbol:
            path = _card_by_run_id(r["catalog"], str(r["run_id"])[:8], root)
            return {"symbol": symbol, "list": "T187", "passported": False, "run_id": str(r["run_id"])[:8],
                    "catalog": r["catalog"], "source": path}
    return {"symbol": symbol, "list": "", "passported": False, "run_id": "", "catalog": "", "source": ""}


def champion_card(symbol: str, **kw) -> str:
    """Path of the effective champion card; raises when no list knows the symbol."""
    e = effective(symbol, **kw)
    if not e["source"]:
        raise SystemExit("[champions] у %s нет чемпиона ни в T215_CHAMPIONS, ни в T187_CHAMPIONS" % symbol)
    return e["source"]


def all_effective(**kw) -> list:
    """The effective champion of every symbol known to either list."""
    syms = []
    for r in _load(kw.get("t215", T215_LIST)):
        s = (r.get("symbol") or "").upper()
        if s and s not in syms:
            syms.append(s)
    for r in _load(kw.get("t187", T187_LIST)):
        cat = r.get("catalog", "")
        if cat.startswith("V9_") and cat.endswith("_CONS") and cat[3:-5] not in syms:
            syms.append(cat[3:-5])
    # ПЕРЕЧИСЛЕНИЕ ПРОПУСКАЕТ, ПРЯМОЙ ЗАПРОС ОТКАЗЫВАЕТ (11.09). Отстранённый символ
    # выпадает из списка ног молча - иначе всякий перебор чемпионов падал бы на нём,
    # включая счёт паспортов в preflight. Отказ остаётся там, где символ НАЗВАН.
    try:
        from symbol_bans import filter_symbols
        syms = filter_symbols(sorted(syms))[0]
    except ImportError:                                        # noqa: BLE001
        syms = sorted(syms)
    return [effective(s, **kw) for s in syms]


def realmoney_word(e: dict) -> str:
    """«real-money: выжил» / «паспорт ЛАБОРАТОРНЫЙ (real-money: НЕТ ...)» / empty when
    the profile was never run for the symbol (T-215, 06.09)."""
    rm = e.get("realmoney") or {}
    if not rm or rm.get("passport") is None:
        return ""
    if rm.get("passport"):
        return " [real-money: выжил, %.2f]" % float(rm.get("ratio") or 0.0)
    return " [паспорт ЛАБОРАТОРНЫЙ - real-money: НЕТ, %s]" % ", ".join(rm.get("hard_fail") or ["?"])


def describe(symbol: str) -> str:
    e = effective(symbol)
    return "%s: %s чемпион %s (%s)%s" % (symbol, "паспортный" if e["passported"] else "НОМИНАЛЬНЫЙ",
                                         e["run_id"] or "-", e["list"] or "нет в списках", realmoney_word(e))


if __name__ == "__main__":
    for e in all_effective():
        print("%-7s %-5s %-12s %s" % (e["symbol"], e["list"], "паспорт" if e["passported"] else "номинальный",
                                     e["run_id"] or "-"))
