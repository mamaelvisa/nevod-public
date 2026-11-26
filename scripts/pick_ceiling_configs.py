# -*- coding: utf-8 -*-
"""Отбор конфигов для опытов с ОТСЕЧКОЙ: у кого лестница упирается чаще.

ЗАЧЕМ. Отсечка лестницы (T-022) судится на ОДНОМ конфиге на инструмент, и
17.08 выяснилось, что её денежный результат этой выборкой не устанавливается
(docs/FINDINGS.md). Расширение выборки - T-102, и первое, что для него нужно, -
ПРАВИЛО ОТБОРА, записанное и воспроизводимое.

ПОЧЕМУ ЭТОТ СКРИПТ ВООБЩЕ ПИШЕТСЯ ЗАНОВО. Прежний отбор был разовым: его
результат лежит в logs/t022_pick.log, а самого кода нет ни в scripts/, ни в
истории. То есть выбор конфигов, на которых стоит целый вывод, воспроизвести
нельзя. Это тот самый случай, ради которого в CLAUDE.md стоит правило «ручная
работа становится кодом».

ПРАВИЛО ОТБОРА, и оно печатается в отчёте, чтобы его нельзя было забыть:
кандидат тем полезнее, чем ЧАЩЕ у него срабатывает изучаемый рычаг. Отсечка
срабатывает на корзине, дошедшей до потолка лестницы, поэтому конфиги
ранжируются по ЧИСЛУ КОРЗИН, ДОСТИГШИХ ПОТОЛКА своей стороны
(`levels >= max_open_orders_base_<сторона>`), при равенстве - по общему числу
корзин.

ОТБОР ИДЁТ НЕ ПО ДОХОДНОСТИ, И ЭТО НАМЕРЕННО. Выбрать конфиги, на которых
рычаг уже выглядит выгодным, значит подсмотреть ответ - ровно то, за что в этом
проекте отвергнут отбор чемпиона по IS-рангу. Доходность печатается рядом
СПРАВОЧНО, чтобы читатель видел, что выборка ею не отбиралась.

    python -X utf8 scripts/pick_ceiling_configs.py --self-test
    python -X utf8 scripts/pick_ceiling_configs.py --cards run_catalog/PARETO3_AUDUSD \
        run_catalog/PARETO2_AUDUSD --top 5
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def card_stats(doc: dict) -> dict | None:
    """(символ, run_id, корзин, у потолка, net_liq) или None, если карточка нема.

    Ноль корзин при непустом trades - НЕ ноль, а сломанный счётчик: карточка
    без cycles ничего не говорит о глубине, и молча считать её нулём значит
    поставить конфиг в конец рейтинга по причине, которой не измеряли.
    """
    cfg = doc.get("config") or {}
    for tr in doc.get("test_runs") or []:
        if tr.get("engine") == "mt5":
            continue
        cyc = tr.get("cycles") or []
        if not cyc:
            return None
        caps = {1: cfg.get("max_open_orders_base_buy"),
                -1: cfg.get("max_open_orders_base_sell")}
        at_cap = 0
        for c in cyc:
            cap = caps.get(int(c.get("direction") or 0))
            if cap and int(c.get("levels") or 0) >= int(cap):
                at_cap += 1
        return {"symbol": doc.get("symbol"), "baskets": len(cyc),
                "at_cap": at_cap, "caps": caps,
                "net_liq": tr.get("net_profit_liquidation")}
    return None


def collect(card_dirs) -> tuple[dict, dict]:
    per, diag = {}, {"карточек": 0, "без корзин": 0, "нечитаемых": 0}
    for d in card_dirs:
        for p in sorted(glob.glob(os.path.join(ROOT, d, "**", "*.json"),
                                  recursive=True)):
            base = os.path.basename(p)
            if base.startswith("_") or base == "manifest.json":
                continue
            try:
                with open(p, encoding="utf-8") as fh:
                    doc = json.load(fh)
            except (OSError, ValueError):
                diag["нечитаемых"] += 1
                continue
            st = card_stats(doc)
            if st is None:
                diag["без корзин"] += 1
                continue
            diag["карточек"] += 1
            rid = doc.get("run_id") or base.split("_")[-1].replace(".json", "")
            st["run_id"] = rid
            st["source"] = d
            # Одна и та же карточка может лежать в нескольких каталогах;
            # держим ту, где корзин больше - она посчитана на более длинном окне.
            key = (st["symbol"], rid)
            if key not in per or st["baskets"] > per[key]["baskets"]:
                per[key] = st
    return per, diag


def render(per: dict, diag: dict, top: int) -> str:
    out = ["ОТБОР КОНФИГОВ ДЛЯ ОПЫТОВ С ОТСЕЧКОЙ",
           "=" * 78,
           "Правило: ранг по ЧИСЛУ КОРЗИН, ДОШЕДШИХ ДО ПОТОЛКА своей стороны",
           "(levels >= max_open_orders_base_<сторона>), при равенстве - по числу",
           "корзин. Доходность НЕ участвует в отборе и стоит справочно: выбирать",
           "по ней значило бы подсмотреть ответ.",
           f"прочитано: {diag}", ""]
    by_sym = {}
    for st in per.values():
        by_sym.setdefault(st["symbol"], []).append(st)
    for sym in sorted(by_sym):
        rows = sorted(by_sym[sym], key=lambda r: (-r["at_cap"], -r["baskets"]))
        out.append("-" * 78)
        out.append(f"{sym}: карточек {len(rows)}, "
                   f"с упорами {sum(1 for r in rows if r['at_cap'])}")
        out.append(f"    {'run_id':<10}{'у потолка':>10}{'корзин':>9}"
                   f"{'потолок b/s':>13}{'net_liq (справочно)':>21}")
        for r in rows[:top]:
            cap = f"{r['caps'].get(1)}/{r['caps'].get(-1)}"
            nl = r["net_liq"]
            out.append(f"    {r['run_id']:<10}{r['at_cap']:>10}{r['baskets']:>9}"
                       f"{cap:>13}{('НЕТ' if nl is None else format(nl, ',.0f')):>21}")
        out.append("")
    return "\n".join(out)


def self_test() -> int:
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print(f"  {'OK ' if cond else 'СБОЙ'} {name}{'  - ' + detail if detail else ''}")

    def card(levels_dirs, cap_b=15, cap_s=15, trades=None):
        return {"symbol": "X", "run_id": "aa",
                "config": {"max_open_orders_base_buy": cap_b,
                           "max_open_orders_base_sell": cap_s},
                "test_runs": [{"engine": "py", "net_profit_liquidation": 1.0,
                               "trades": trades,
                               "cycles": [{"levels": lv, "direction": d}
                                          for lv, d in levels_dirs]}]}

    st = card_stats(card([(15, 1), (14, 1), (15, -1), (3, -1)]))
    check("считает упоры по СВОЕЙ стороне", st["at_cap"] == 2, str(st["at_cap"]))
    check("и общее число корзин", st["baskets"] == 4, str(st["baskets"]))

    # РАЗНЫЕ ПОТОЛКИ У СТОРОН - именно то, что ломает наивный счёт по одному
    # числу: колено 13 упор для стороны с потолком 13 и не упор для стороны с 15.
    st = card_stats(card([(13, 1), (13, -1)], cap_b=13, cap_s=15))
    check("потолок берётся пер-сторонний", st["at_cap"] == 1, str(st["at_cap"]))

    check("карточка без корзин отвергается, а не считается нулём",
          card_stats(card([], trades=900)) is None)

    # Ранжирование: побеждает тот, у кого упоров больше, а не тот, кто прибыльнее.
    per = {("X", "a"): {"symbol": "X", "run_id": "a", "baskets": 100,
                        "at_cap": 2, "caps": {1: 15, -1: 15}, "net_liq": 9999.0},
           ("X", "b"): {"symbol": "X", "run_id": "b", "baskets": 100,
                        "at_cap": 9, "caps": {1: 15, -1: 15}, "net_liq": -50.0}}
    text = render(per, {"карточек": 2}, top=2)
    first = [ln for ln in text.splitlines() if ln.strip().startswith(("a ", "b "))]
    check("первым идёт конфиг с БОЛЬШИМ числом упоров, а не с прибылью",
          first and first[0].strip().startswith("b"),
          first[0].strip()[:40] if first else "строк нет")
    check("правило отбора напечатано", "Доходность НЕ участвует" in text)

    print("\n" + ("САМОПРОВЕРКА ПРОЙДЕНА" if ok else "САМОПРОВЕРКА ПРОВАЛЕНА"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cards", nargs="*", default=[])
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.cards:
        ap.error("нужен хотя бы один каталог карточек (или --self-test)")
    per, diag = collect(a.cards)
    print(render(per, diag, a.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
