# -*- coding: utf-8 -*-
"""Какие ПОСЧИТАННЫЕ результаты не прошли бы гейт СЕГОДНЯ.

ЗАЧЕМ (Т34, требование пользователя 08.08.2026: «всё что из этого
проистекает - неверно посчитанные на дырявых данных - тоже нужно
исправлять, вплоть до перепрогонов»).

ПОЧЕМУ НЕЛЬЗЯ ПРОСТО ЧИТАТЬ КАРТОЧКИ. Карточка хранит отчёт о качестве,
записанный В МОМЕНТ прогона - то есть при СЛОМАННОМ гейте. Он тогда искал
отчёт по ТОЧНОМУ окну запроса, а фолд нарезается из покрывающего файла, и
своего отчёта у окна нет. Гейт получал None, читал его как «пока ничего не
обнаружено» и пропускал. Из 20048 августовских прогонов отчёт несут 28%:
это не значит, что 72% считались на дырах - это значит, что их никто не
проверял, потому что проверка смотрела в пустоту.

Поэтому спрашиваем заново: берём каждое РАЗЛИЧНОЕ окно (символ + период) из
картотеки и прогоняем через ИСПРАВЛЕННЫЙ гейт. Различных окон сотни, а не
десятки тысяч, так что это минуты.

ЧТО ЗНАЧИТ РЕЗУЛЬТАТ:
    ПРОЙДЕТ    данные под этим результатом сегодня признаются годными;
    ОТКАЗ      под результатом дыры, которых никто не разбирал - вот эти
               прогоны и надо либо чинить (tick_doctor --repair), либо
               пересчитывать после починки;
    НЕТ ДАННЫХ окно вообще не покрыто кэшем - результат проверить нечем.

  python -X utf8 scripts/audit_results_on_unverified_data.py
  python -X utf8 scripts/audit_results_on_unverified_data.py --dirs T3_USDCAD
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")

from python_bridge import tick_cache as tc                   # noqa: E402


def collect_windows(names: list[str]) -> dict:
    """(символ, начало, конец) -> {'runs': N, 'catalogs': {...}}"""
    out: dict = {}
    for name in names:
        for p in glob.glob(os.path.join(CATALOG, name, "**", "*.json"),
                           recursive=True):
            b = os.path.basename(p)
            if b.startswith("_") or b.startswith("wf_state") or b.startswith("rerank"):
                continue
            try:
                d = json.load(open(p, encoding="utf-8"))
            except Exception:                                # noqa: BLE001
                continue
            if not isinstance(d, dict) or "run_id" not in d:
                continue
            sym = d.get("symbol")
            for tr in (d.get("test_runs") or []):
                per = tr.get("period") or []
                if not sym or len(per) != 2:
                    continue
                k = (sym, str(per[0])[:10], str(per[1])[:10])
                e = out.setdefault(k, {"runs": 0, "catalogs": set()})
                e["runs"] += 1
                e["catalogs"].add(name)
    return out


def judge(sym: str, a: str, b: str) -> tuple[str, str]:
    try:
        q = tc.assert_data_verified(sym, datetime.fromisoformat(a),
                                    datetime.fromisoformat(b))
    except tc.UnverifiedDataError as e:
        return "ОТКАЗ", str(e)[:110]
    except Exception as e:                                   # noqa: BLE001
        return "ОШИБКА", f"{type(e).__name__}: {str(e)[:90]}"
    if q is None:
        return "НЕТ ДАННЫХ", "кэш не покрывает окно"
    n = len(q.get("gaps") or [])
    return "ПРОЙДЕТ", (f"дыр в отрезке {n}"
                       + (", подписано" if q.get("verified") else ""))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dirs", nargs="*", default=None)
    a = ap.parse_args()

    names = a.dirs or sorted(os.path.basename(p)
                             for p in glob.glob(os.path.join(CATALOG, "*"))
                             if os.path.isdir(p))
    wins = collect_windows(names)
    print(f"различных окон в картотеке: {len(wins)}\n")

    verdicts = collections.Counter()
    runs_by = collections.Counter()
    bad = []
    for k in sorted(wins):
        sym, aa, bb = k
        v, why = judge(sym, aa, bb)
        verdicts[v] += 1
        runs_by[v] += wins[k]["runs"]
        if v in ("ОТКАЗ", "ОШИБКА", "НЕТ ДАННЫХ"):
            bad.append((k, v, why, wins[k]))

    print(f"{'вердикт':<14}{'окон':>8}{'прогонов под ними':>20}")
    for v in ("ПРОЙДЕТ", "ОТКАЗ", "НЕТ ДАННЫХ", "ОШИБКА"):
        if verdicts[v]:
            print(f"{v:<14}{verdicts[v]:>8}{runs_by[v]:>20}")

    if not bad:
        print("\nЧИСТО: каждое окно под каждым посчитанным результатом")
        print("проходит гейт сегодня. Перепрогонов не требуется.")
        return 0

    print(f"\nОКНА, НЕ ПРОХОДЯЩИЕ ГЕЙТ ({len(bad)}):")
    for (sym, aa, bb), v, why, info in sorted(bad, key=lambda t: -t[3]["runs"]):
        cats = ", ".join(sorted(info["catalogs"]))[:60]
        print(f"  [{v}] {sym} {aa}..{bb} - {info['runs']} прогонов")
        print(f"        {why}")
        print(f"        каталоги: {cats}")
    print("\nЧинить: scripts/tick_doctor.py --repair <символ>, затем")
    print("пересчитать затронутые прогоны. Пока окно не починено, стоящие")
    print("на нём выводы опираются на данные, которых никто не проверял.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
