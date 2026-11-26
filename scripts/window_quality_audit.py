# -*- coding: utf-8 -*-
"""Аудит: на скольких РЕАЛЬНЫХ данных стоит каждый фолд.

Тот же класс, что «диапазон поиска не диапазон», только во времени. Фолд
объявлен как 18 месяцев IS и 3 месяца OOS - но внутри окна бывают дыры
тиковой истории. Механизм их МЕРИТ (в карточке лежит warnings.gaps со
списком пропусков) и ГЕЙТИТ (UnverifiedDataError при непроверенных дырах),
однако до строки результата фолда качество НЕ доходит: в oos_rows есть
только run_id и метрики. Значит фолд на данных с 8-процентной дырой в
переписи выглядит ровно как чистый, и вывод, на нём построенный, ничем не
помечен.

Здесь эти два слоя сшиваются: для каждого фолда считается суммарная
длительность пропусков в его окне и её доля.

ЧТО СЧИТАТЬ НОРМОЙ. Рынок FX закрыт на выходные - это НЕ дыра, а календарь,
и рабочие часы недели составляют примерно 120 из 168. Поэтому «дырой» здесь
считается только пропуск, объявленный самим движком в warnings.gaps: он уже
отфильтрован от штатных закрытий (рождество/Новый год помечаются отдельным
текстом, см. tick_cache).

  python -X utf8 scripts/window_quality_audit.py
  python -X utf8 scripts/window_quality_audit.py --dirs T3_USDCAD T13R_CADJPY
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")

ALARM_PCT = 3.0        # выше этого фолд стоит помечать в выводах


def _gaps_for_card(path: str) -> tuple[float, list] | None:
    try:
        d = json.load(open(path, encoding="utf-8"))
    except Exception:                       # noqa: BLE001
        return None
    if not isinstance(d, dict) or "run_id" not in d:
        return None
    for tr in (d.get("test_runs") or []):
        w = tr.get("warnings") or {}
        gaps = w.get("gaps") if isinstance(w, dict) else None
        if not gaps:
            continue
        total = 0.0
        for g in gaps:
            h = g.get("duration_hours")
            if isinstance(h, (int, float)):
                total += float(h)
        return total, gaps
    return None


def audit_run(run_dir: str) -> list[dict]:
    state = os.path.join(run_dir, "wf_state.json")
    if not os.path.exists(state):
        return []
    try:
        raw = open(state, "rb").read()
        if not raw.strip(b"\x00 \t\r\n"):
            return []
        stt = json.loads(raw.decode("utf-8"))
    except Exception:                       # noqa: BLE001
        return []
    out = []
    for k in sorted((stt.get("folds") or {}),
                    key=lambda x: int(x.replace("fold", ""))):
        v = stt["folds"][k]
        cat = os.path.join(run_dir, k + "_IS")
        if not os.path.isdir(cat):
            continue
        # берём ЛЮБУЮ карточку фолда: окно у них общее, значит и дыры общие
        got = None
        for p in glob.glob(os.path.join(cat, "**", "*.json"), recursive=True):
            got = _gaps_for_card(p)
            if got:
                break
        if not got:
            continue
        total_h, gaps = got
        is_w = v.get("is") or []
        if len(is_w) != 2:
            continue
        try:
            span_h = (dt.datetime.fromisoformat(is_w[1])
                      - dt.datetime.fromisoformat(is_w[0])).total_seconds() / 3600.0
        except Exception:                   # noqa: BLE001
            continue
        # рынок открыт примерно 120 часов из 168 в неделю
        tradable = span_h * (120.0 / 168.0)
        out.append({"fold": k, "is": is_w, "gap_h": total_h,
                    "pct": 100.0 * total_h / tradable if tradable else 0.0,
                    "n_gaps": len(gaps),
                    "worst": max((g.get("duration_hours") or 0) for g in gaps)})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dirs", nargs="*", default=None)
    a = ap.parse_args()

    names = a.dirs or sorted(
        os.path.basename(os.path.dirname(p))
        for p in glob.glob(os.path.join(CATALOG, "*", "wf_state.json")))

    print(f"{'прогон':<20} {'фолд':<8} {'IS-окно':<24} {'дыр':>4} "
          f"{'часов':>8} {'% торг.времени':>15} {'худшая, ч':>10}")
    flagged = []
    for n in names:
        rows = audit_run(os.path.join(CATALOG, n))
        for r in rows:
            mark = "  <-- ЗАМЕТНО" if r["pct"] >= ALARM_PCT else ""
            if r["pct"] >= ALARM_PCT:
                flagged.append((n, r))
            print(f"{n:<20} {r['fold']:<8} {'..'.join(r['is']):<24} "
                  f"{r['n_gaps']:>4} {r['gap_h']:>8.0f} {r['pct']:>14.2f}% "
                  f"{r['worst']:>10.0f}{mark}")

    print()
    if flagged:
        print(f"ФОЛДОВ С ЗАМЕТНЫМИ ПРОПУСКАМИ (>={ALARM_PCT}% торгового времени): "
              f"{len(flagged)}")
        for n, r in flagged:
            print(f"   {n}/{r['fold']}: {r['pct']:.1f}%, худшая дыра {r['worst']:.0f} ч")
        print("\nЭто не обязательно ошибка - брокер действительно мог не отдать")
        print("часть истории. Но вывод, опирающийся на такой фолд, стоит на")
        print("окне короче объявленного, и это должно быть видно рядом с числом.")
    else:
        print("ЧИСТО: во всех фолдах пропуски ниже порога - объявленное окно")
        print("соответствует реально доступным данным.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
