#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-167: did the new search axes ACTUALLY rotate, or did they sit at default?

ЗАЧЕМ ЭТОТ ПРИБОР СУЩЕСТВУЕТ. Расширить TUNABLE_FIELDS - это одна строка, и
она выглядит одинаково успешной независимо от того, дошло поле до
`trial.suggest_*` или нет. Проект уже платил за этот класс: пилот Т76 - 16
прогонов, КАЖДАЯ рука молча равна базе, потому что включённого механизма в
том драйвере не существовало вовсе. Правило CLAUDE.md названо теми же
словами: у мини-прогона надо спросить, есть ли число, которое могло появиться
ТОЛЬКО если изменённый путь сработал.

Здесь такое число - количество РАЗНЫХ значений оси по карточкам кампании.
Ось, взявшая одно значение, не искалась: она стояла в умолчании, а журнал
кампании выглядел ровно так же, как если бы она искалась.

Прибор умеет ПРОВАЛИТЬ (--self-test это и доказывает: одна ось в синтетике
заморожена, и проверка обязана на ней упасть) - проверка, умеющая только
подтверждать, здесь бесполезна.

    python -X utf8 scripts/t167_axis_rotation_check.py --self-test
    python -X utf8 scripts/t167_axis_rotation_check.py \
        --catalog run_catalog/T163_MINI \
        --fields close_basket_at_floating_money_base_buy,close_basket_at_level_base_buy \
        --min-distinct 10
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import statistics
import sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)

#: The axes T-167 added. Default target of --fields so a caller does not have
#: to retype them (and cannot typo half the family into invisibility).
T167_AXES = (
    "close_basket_at_floating_money_base_buy",
    "close_basket_at_floating_money_base_sell",
    "close_basket_at_level_base_buy",
    "close_basket_at_level_base_sell",
)


def load_cards(catalog_dir: str) -> list[dict]:
    """Every run document in a catalog directory. The JSON files are the
    source of truth (catalog/store.py), so this reads them directly rather
    than the rebuildable SQLite index - which does not carry `config` at all.
    """
    cards = []
    for path in sorted(cardfile.card_paths(catalog_dir)):
        try:
            doc = cardfile.read_json(path)      # plain or .json.gz
        except (OSError, ValueError, EOFError):
            continue
        if isinstance(doc, dict) and isinstance(doc.get("config"), dict):
            cards.append(doc)
    return cards


def _card_trades(card: dict) -> float | None:
    runs = card.get("test_runs") or []
    vals = [r.get("trades") for r in runs if isinstance(r, dict) and r.get("trades") is not None]
    return float(vals[-1]) if vals else None


def axis_rotation(cards: list[dict], fields: "tuple[str, ...]") -> dict:
    """{field: {n_cards, distinct, lo, hi, nonzero, trades_median}}.

    `distinct` is the whole point: 1 means the axis never rotated, whatever
    the campaign log claims. `nonzero` separates "rotated" from "rotated into
    the paying half" - an axis that only ever drew its own off-value is
    technically rotating and practically still absent.

    Cards that simply lack the key are counted in n_cards but not in the
    value statistics, so a catalog written BEFORE the axis existed reads as
    "no evidence" rather than as a frozen axis (the absence-is-not-proof
    rule - a pre-expansion card cannot testify about a post-expansion axis).
    """
    out = {}
    for field in fields:
        vals, trades = [], []
        for card in cards:
            cfg = card.get("config") or {}
            if field not in cfg:
                continue
            v = cfg[field]
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                continue
            vals.append(float(v))
            t = _card_trades(card)
            if t is not None:
                trades.append(t)
        out[field] = {
            "n_cards": len(vals),
            "distinct": len(set(vals)),
            "lo": min(vals) if vals else None,
            "hi": max(vals) if vals else None,
            "nonzero": sum(1 for v in vals if v != 0.0),
            "trades_median": statistics.median(trades) if trades else None,
        }
    return out


def format_table(rot: dict) -> str:
    """ASCII only, and the trades column is mandatory (CLAUDE.md, 25.08):
    a results table without turnover hides the mechanism behind the number."""
    head = (f"{'ось':<46} {'карточек':>9} {'разных':>7} {'мин':>8} "
            f"{'макс':>8} {'ненулевых':>10} {'сделок медиана':>15}")
    lines = [head, "-" * len(head)]
    for field, r in rot.items():
        lo = "-" if r["lo"] is None else f"{r['lo']:.3g}"
        hi = "-" if r["hi"] is None else f"{r['hi']:.3g}"
        tm = "-" if r["trades_median"] is None else f"{r['trades_median']:.0f}"
        lines.append(f"{field:<46} {r['n_cards']:>9} {r['distinct']:>7} {lo:>8} "
                     f"{hi:>8} {r['nonzero']:>10} {tm:>15}")
    return "\n".join(lines)


def failures(rot: dict, min_distinct: int) -> list[str]:
    """Axes that did not rotate enough. Returned rather than printed so the
    test can assert on the LIST - a checker whose verdict only exists as
    console text cannot be asserted against."""
    bad = []
    for field, r in rot.items():
        if r["n_cards"] == 0:
            bad.append(f"{field}: НЕТ КАРТОЧЕК с этим полем - ось не искалась "
                       f"(или картотека написана до её появления)")
        elif r["distinct"] < min_distinct:
            bad.append(f"{field}: разных значений {r['distinct']}, нужно >= {min_distinct} "
                       f"- ось стояла в умолчании, а не перебиралась")
    return bad


def champion(cards: list[dict]) -> "tuple[dict, float] | tuple[None, None]":
    """(card, score) with the best income_per_floor - the very quantity the
    campaign maximises (optimize_supervisor_config_fast's DEFAULT_SINGLE_
    OBJECTIVE), read through the campaign's OWN scorer rather than a second
    implementation of it that could disagree.

    Cards with no test_run, or whose metrics the scorer refuses, are skipped -
    a dead config is not a champion.
    """
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from python_bridge.objective import ObjectiveUnavailable, gate_objective

    best, best_score = None, None
    for card in cards:
        runs = card.get("test_runs") or []
        if not runs:
            continue
        try:
            score = gate_objective(runs[-1])
        except (ObjectiveUnavailable, KeyError, TypeError, ValueError):
            continue
        if best_score is None or score > best_score:
            best, best_score = card, score
    return (best, best_score) if best is not None else (None, None)


def champion_line(name: str, cards: list[dict], fields: "tuple[str, ...]") -> str:
    """One ASCII row per campaign: score, trades, and what the champion chose
    on the axes in question. Trades are carried because a table of results
    without turnover hides the mechanism (CLAUDE.md, 25.08)."""
    card, score = champion(cards)
    if card is None:
        return f"{name:<22} {'-':>10} {'-':>8}  нет ни одной судимой карточки"
    trades = _card_trades(card)
    cfg = card.get("config") or {}
    chosen = ", ".join(f"{f}={cfg.get(f)}" for f in fields if f in cfg)
    return (f"{name:<22} {score:>10.4f} "
            f"{('-' if trades is None else f'{trades:.0f}'):>8}  {chosen}")


def _self_test() -> int:
    """Синтетика: одна ось вращается, вторая заморожена, третья отсутствует.
    Проверка ОБЯЗАНА пропустить первую и упасть на второй и третьей."""
    cards = []
    for i in range(20):
        cards.append({
            "config": {"rotating": i * 0.5, "frozen": 0.0},
            "test_runs": [{"trades": 100 + i}],
        })
    rot = axis_rotation(cards, ("rotating", "frozen", "absent"))
    assert rot["rotating"]["distinct"] == 20, rot["rotating"]
    assert rot["rotating"]["nonzero"] == 19, rot["rotating"]
    assert rot["rotating"]["trades_median"] == 109.5, rot["rotating"]
    assert rot["frozen"]["distinct"] == 1, rot["frozen"]
    assert rot["absent"]["n_cards"] == 0, rot["absent"]

    bad = failures(rot, min_distinct=10)
    assert len(bad) == 2, bad
    assert any(b.startswith("frozen:") for b in bad), bad
    assert any(b.startswith("absent:") for b in bad), bad
    # ...and the rotating axis must NOT be reported - a checker that fails
    # everything is as useless as one that fails nothing.
    assert not any(b.startswith("rotating:") for b in bad), bad

    # table renders and stays ASCII-clean around the digits
    text = format_table(rot)
    # 109.5 renders as 110 in the table's integer trades column
    assert "rotating" in text and "110" in text, text

    print("t167_axis_rotation_check self-test: OK "
          "(rotating passes, frozen and absent both fail)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", help="каталог с карточками кампании (*.json)")
    ap.add_argument("--fields", default=",".join(T167_AXES),
                    help="через запятую; по умолчанию четыре оси T-167")
    ap.add_argument("--min-distinct", type=int, default=10,
                    help="сколько РАЗНЫХ значений ось обязана принять (по умолчанию 10)")
    ap.add_argument("--compare", metavar="КАТАЛОГ",
                    help="вторая картотека (та же кампания на СТАРОМ пространстве): "
                         "печатает чемпиона каждой и их выбор по осям")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return _self_test()
    if not args.catalog:
        ap.error("нужен --catalog или --self-test")

    cards = load_cards(args.catalog)
    fields = tuple(f.strip() for f in args.fields.split(",") if f.strip())
    rot = axis_rotation(cards, fields)

    if args.compare:
        other = load_cards(args.compare)
        print(f"{'кампания':<22} {'доход/пол':>10} {'сделок':>8}  чемпион по осям")
        print("-" * 100)
        print(champion_line("старое пространство", other, fields))
        print(champion_line("новое пространство", cards, fields))
        print()
    print(f"карточек в {args.catalog}: {len(cards)}")
    print(format_table(rot))
    bad = failures(rot, args.min_distinct)
    if bad:
        print("\nОСИ НЕ ВРАЩАЛИСЬ:")
        for b in bad:
            print(f"  * {b}")
        return 1
    print("\nвсе оси провернулись")
    return 0


if __name__ == "__main__":
    sys.exit(main())
