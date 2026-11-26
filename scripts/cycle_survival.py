# -*- coding: utf-8 -*-
"""Кривая выживания циклов: окупается ли ОЖИДАНИЕ после возраста t.

Зачем. Т21 показала, что входного эджа нет; Т22 - что прибыль даёт именно
ожидание возврата, а принудительное закрытие её уничтожает. Значит ключевая
величина - не средняя прибыль цикла, а РАСПРЕДЕЛЕНИЕ ВРЕМЕНИ ЖИЗНИ. Если у
прибыльных циклов хвост тонкий, а у убыточных толстый, существует возраст,
после которого ждать перестаёт окупаться.

Считается post-hoc из уже сохранённых карточек: в каждой лежат cycles[] с
open_time / close_time / lifetime_hours / profit / levels / close_reason.
Ни одного нового прогона движка не требуется.

ЧТО ЭТОТ ИНСТРУМЕНТ ОТВЕЧАЕТ И ЧЕГО НЕ МОЖЕТ - важно не перепутать:
  ОТВЕЧАЕТ:  «чем КОНЧАЮТСЯ циклы, дожившие до возраста t» -
             E[profit | lifetime >= t]. Если эта величина уходит в минус
             после какого-то t*, старые циклы систематически кончаются
             плохо, и t* - кандидат в порог.
  НЕ МОЖЕТ:  сказать, что даст РЕЗ в момент t. Обрубание фиксирует
             ПЛАВАЮЩИЙ убыток на возрасте t, а он в карточке не хранится -
             там только итог. Т22 уже измерила, что слепое закрытие по
             календарю уничтожает прибыль; проверить закрытие ПО ВОЗРАСТУ
             можно будет только прогоном движка с таким правилом.

Это отличие принципиально: Т22 рубила по календарю всех подряд, здесь порог
задавался бы возрастом КОНКРЕТНОГО цикла.

  python -X utf8 scripts/cycle_survival.py --dirs T3_EURCAD T3_USDCAD
  python -X utf8 scripts/cycle_survival.py --champions-only
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")

# Границы вёдер в часах. Логарифмические: жизнь цикла тянется от минут до
# месяцев, и равномерная сетка утопила бы весь хвост в одном ведре.
BUCKETS = [1, 4, 12, 24, 72, 168, 336, 720, 2160, float("inf")]
LABELS = ["<1ч", "1-4ч", "4-12ч", "12-24ч", "1-3д", "3-7д",
          "1-2нед", "2нед-1мес", "1-3мес", ">3мес"]


def _champion_ids(run_dir: str) -> set:
    p = os.path.join(run_dir, "wf_state.json")
    out = set()
    try:
        raw = open(p, "rb").read()
        if not raw.strip(b"\x00 \t\r\n"):
            return out
        st_ = json.loads(raw.decode("utf-8"))
    except Exception:                       # noqa: BLE001
        return out
    for _k, v in (st_.get("folds") or {}).items():
        c = (v.get("is_top") or [{}])[0].get("run_id")
        if c:
            out.add(c)
    return out


def collect(dirs: list[str], champions_only: bool) -> list[dict]:
    cycles = []
    for name in dirs:
        run_dir = os.path.join(CATALOG, name)
        keep = _champion_ids(run_dir) if champions_only else None
        for p in glob.glob(os.path.join(run_dir, "**", "*.json"), recursive=True):
            base = os.path.basename(p)
            if base.startswith("_") or base.startswith("wf_state"):
                continue
            try:
                d = json.load(open(p, encoding="utf-8"))
            except Exception:               # noqa: BLE001
                continue
            if not isinstance(d, dict) or "run_id" not in d:
                continue
            if keep is not None and d["run_id"] not in keep:
                continue
            for tr in (d.get("test_runs") or []):
                for c in (tr.get("cycles") or []):
                    lt, pr = c.get("lifetime_hours"), c.get("profit")
                    if lt is None or pr is None:
                        continue
                    cycles.append({"lt": float(lt), "profit": float(pr),
                                   "levels": c.get("levels"),
                                   "closed": c.get("closed", True),
                                   "reason": c.get("close_reason")})
    return cycles


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dirs", nargs="*", default=None)
    ap.add_argument("--champions-only", action="store_true",
                    help="только циклы конфигов, которые реально пошли бы в бой")
    a = ap.parse_args()

    dirs = a.dirs or sorted(
        os.path.basename(os.path.dirname(p))
        for p in glob.glob(os.path.join(CATALOG, "*", "wf_state.json")))

    cyc = collect(dirs, a.champions_only)
    if not cyc:
        raise SystemExit("циклов не найдено")
    cyc.sort(key=lambda c: c["lt"])
    n = len(cyc)
    wins = [c for c in cyc if c["profit"] > 0]
    losses = [c for c in cyc if c["profit"] <= 0]
    print(f"циклов: {n}  (прибыльных {len(wins)}, убыточных {len(losses)})")
    print(f"медианная жизнь: прибыльные {st.median([c['lt'] for c in wins]):.1f} ч, "
          f"убыточные {st.median([c['lt'] for c in losses]):.1f} ч"
          if wins and losses else "")

    print(f"\n{'возраст':<11} {'циклов':>7} {'доля':>6} {'приб.':>6} "
          f"{'ср.профит':>10} {'медиана':>9} {'ур.':>5}")
    lo = 0.0
    for hi, lab in zip(BUCKETS, LABELS):
        b = [c for c in cyc if lo <= c["lt"] < hi]
        lo = hi
        if not b:
            continue
        share = 100 * len(b) / n
        pw = 100 * sum(1 for c in b if c["profit"] > 0) / len(b)
        lv = [c["levels"] for c in b if c["levels"] is not None]
        print(f"{lab:<11} {len(b):>7} {share:>5.1f}% {pw:>5.0f}% "
              f"{sum(c['profit'] for c in b) / len(b):>10.2f} "
              f"{st.median([c['profit'] for c in b]):>9.2f} "
              f"{(st.median(lv) if lv else 0):>5.0f}")

    # ВКЛАД В ИТОГ. Доля циклов ничего не решает - решает, сколько денег
    # приносит и уносит каждое ведро. Направление закрывается не тем, что
    # старые циклы «плохие», а тем, сколько они стоят против того, что
    # приносят.
    total = sum(c["profit"] for c in cyc)
    print(f"\nВКЛАД В ИТОГ (всего {total:+.0f}):")
    print(f"{'возраст':<11} {'вклад':>10} {'% итога':>9} {'нарастающим':>12}")
    lo, cum = 0.0, 0.0
    for hi, lab in zip(BUCKETS, LABELS):
        b = [c for c in cyc if lo <= c["lt"] < hi]
        lo = hi
        if not b:
            continue
        s = sum(c["profit"] for c in b)
        cum += s
        print(f"{lab:<11} {s:>+10.0f} {100 * s / total if total else 0:>8.1f}% "
              f"{cum:>+12.0f}")

    # ГЛАВНОЕ: чем кончаются циклы, ДОЖИВШИЕ до возраста t.
    print(f"\nУСЛОВНЫЙ ИСХОД ДОЖИВШИХ  E[profit | возраст >= t]:")
    print(f"{'t':<11} {'доживших':>9} {'ср.профит':>10} {'доля приб.':>11}")
    for thr, lab in zip(BUCKETS[:-1], LABELS[:-1]):
        tail = [c for c in cyc if c["lt"] >= thr]
        if len(tail) < 20:
            continue
        m = sum(c["profit"] for c in tail) / len(tail)
        pw = 100 * sum(1 for c in tail if c["profit"] > 0) / len(tail)
        flag = "   <- уходит в минус" if m < 0 else ""
        print(f">= {lab:<8} {len(tail):>9} {m:>10.2f} {pw:>10.0f}%{flag}")

    tails = [(thr, [c for c in cyc if c["lt"] >= thr]) for thr in BUCKETS[:-1]]
    neg = [(t, x) for t, x in tails if len(x) >= 20
           and sum(c["profit"] for c in x) / len(x) < 0]
    print()
    if neg:
        t0 = neg[0][0]
        print(f"ВЫВОД: есть возраст ({t0:.0f} ч), после которого доживший цикл в")
        print("СРЕДНЕМ кончается убытком. Это кандидат в порог - но не приговор:")
        print("обрубание на возрасте t фиксирует ПЛАВАЮЩИЙ убыток, которого в")
        print("карточке нет. Проверять прогоном движка с правилом по возрасту.")
    else:
        print("ВЫВОД: НИ ПРИ КАКОМ возрасте доживший цикл не кончается убытком в")
        print("среднем. Ожидание окупается на всём наблюдаемом диапазоне жизни -")
        print("это согласуется с Т22 (принудительное закрытие уничтожает прибыль)")
        print("и означает, что порога по возрасту в этих данных НЕТ.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
