# -*- coding: utf-8 -*-
"""Что дало бы закрытие цикла ПО ВОЗРАСТУ - по уже посчитанным данным.

cycle_survival.py показал, ЧЕМ кончаются старые циклы: у ног корзины Т3
циклы старше месяца - 0.66% всех и -11073 при валовых +82368. Но он честно
не мог сказать, что даст ОБРУБАНИЕ: закрытие на возрасте t фиксирует
ПЛАВАЮЩИЙ убыток в этот момент, а не итог.

Здесь этот пробел закрывается без единого прогона движка. В карточках лежат
почасовые кривые (hour_epoch + floating_close по сторонам), а циклы на одной
стороне идут ПОСЛЕДОВАТЕЛЬНО - следующий открывается в момент закрытия
предыдущего. Значит плавающий результат в час h однозначно принадлежит тому
циклу, который в этот час открыт, и «что было бы при обрубании на возрасте
t» читается прямо из данных.

Считаем по каждому циклу, дожившему до порога:
    ждали   -> его итоговый profit
    обрубили -> floating_close в час (open_time + t)
Разница, просуммированная по всем таким циклам, и есть цена решения.

ЧЕГО ЭТА ОЦЕНКА НЕ УЧИТЫВАЕТ, и это надо помнить:
  * после обрубания сетка освободила бы маржу и могла бы начать НОВЫЙ цикл
    раньше - упущенная выгода здесь не считается (оценка КОНСЕРВАТИВНА
    против обрубания только если новые циклы прибыльны, а они прибыльны);
  * своп и комиссия за оставшееся время жизни уже сидят в итоговом profit,
    но не в плавающем срезе - то есть ожидание здесь слегка приукрашено;
  * это по-прежнему ретроспектива на одной истории.

  python -X utf8 scripts/cycle_cut_probe.py --hours 720
  python -X utf8 scripts/cycle_cut_probe.py --hours 336 --dirs T3_EURCAD
"""
from __future__ import annotations

import argparse
import bisect
import datetime as _dt
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")


def _epoch(ts: str) -> float | None:
    if not ts:
        return None
    try:
        return _dt.datetime.fromisoformat(ts[:26]).replace(
            tzinfo=_dt.timezone.utc).timestamp()
    except Exception:                       # noqa: BLE001
        return None


def _champion_ids(run_dir: str) -> set:
    p = os.path.join(run_dir, "wf_state.json")
    out = set()
    try:
        raw = open(p, "rb").read()
        if not raw.strip(b"\x00 \t\r\n"):
            return out
        stt = json.loads(raw.decode("utf-8"))
    except Exception:                       # noqa: BLE001
        return out
    for _k, v in (stt.get("folds") or {}).items():
        c = (v.get("is_top") or [{}])[0].get("run_id")
        if c:
            out.add(c)
    return out


def probe(dirs: list[str], hours: float, champions_only: bool) -> dict:
    waited = cut = 0.0
    n = skipped = 0
    worse_if_cut = better_if_cut = 0
    for name in dirs:
        run_dir = os.path.join(CATALOG, name)
        keep = _champion_ids(run_dir) if champions_only else None
        for p in glob.glob(os.path.join(run_dir, "**", "*.json"), recursive=True):
            b = os.path.basename(p)
            if b.startswith("_") or b.startswith("wf_state"):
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
                hc = tr.get("hourly_curves") or {}
                # сторона -> (отсортированные часы, плавающий на конец часа)
                series = {}
                for side in ("long", "short"):
                    s = hc.get(side) or {}
                    he, fc = s.get("hour_epoch"), s.get("floating_close")
                    if he and fc and len(he) == len(fc):
                        series[side] = (he, fc)
                for c in (tr.get("cycles") or []):
                    lt, pr = c.get("lifetime_hours"), c.get("profit")
                    if lt is None or pr is None or float(lt) < hours:
                        continue
                    side = "long" if c.get("direction", 1) == 1 else "short"
                    ser = series.get(side)
                    ot = _epoch(c.get("open_time") or "")
                    if not ser or ot is None:
                        skipped += 1
                        continue
                    he, fc = ser
                    target = ot + hours * 3600.0
                    i = bisect.bisect_left(he, target)
                    if i >= len(he):
                        skipped += 1        # цикл ещё жил за концом кривой
                        continue
                    # В кривой есть ПРОПУСКИ (None): часы без тиков - выходные,
                    # праздники, тонкая ночь. Берём последнее ИЗВЕСТНОЕ значение
                    # назад: позиция всё это время оставалась открытой, просто
                    # её не переоценивали. Ограничиваем 72 часами - дальше это
                    # уже не «состояние на пороге», а другое время.
                    fl = None
                    for j in range(i, max(-1, i - 72), -1):
                        if fc[j] is not None:
                            fl = float(fc[j])
                            break
                    if fl is None:
                        skipped += 1
                        continue
                    n += 1
                    waited += float(pr)
                    cut += fl
                    if fl < float(pr):
                        worse_if_cut += 1
                    else:
                        better_if_cut += 1
    return {"n": n, "skipped": skipped, "waited": waited, "cut": cut,
            "worse": worse_if_cut, "better": better_if_cut}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=720.0)
    ap.add_argument("--dirs", nargs="*", default=None)
    ap.add_argument("--all-configs", action="store_true",
                    help="по всем конфигам, а не только по чемпионам")
    a = ap.parse_args()

    dirs = a.dirs or ["T3_EURCAD", "T3_USDCAD", "T3_GBPUSD"]
    r = probe(dirs, a.hours, not a.all_configs)
    if not r["n"]:
        raise SystemExit("циклов старше порога с кривыми не нашлось")

    print(f"порог: {a.hours:.0f} ч ({a.hours / 24:.0f} сут) | "
          f"прогоны: {', '.join(dirs)}")
    print(f"циклов дожило до порога: {r['n']}"
          + (f" (пропущено без кривой: {r['skipped']})" if r["skipped"] else ""))
    print()
    print(f"  ЖДАЛИ   (итог как есть):        {r['waited']:+10.0f}")
    print(f"  ОБРУБИЛИ (плавающий на пороге): {r['cut']:+10.0f}")
    print(f"  разница:                        {r['cut'] - r['waited']:+10.0f}")
    print()
    print(f"циклов, где обрубание ХУЖЕ ожидания: {r['worse']}")
    print(f"циклов, где обрубание ЛУЧШЕ:         {r['better']}")
    print()
    if r["cut"] > r["waited"]:
        print("ВЫВОД: обрубание по возрасту ВЫГОДНЕЕ ожидания на этих данных.")
        print("Проверять прогоном движка с правилом по возрасту - здесь не учтён")
        print("новый цикл, который занял бы освободившуюся маржу (это в пользу")
        print("обрубания), и своп за остаток жизни (тоже в его пользу).")
    else:
        print("ВЫВОД: обрубание по возрасту ХУЖЕ ожидания - плавающий убыток на")
        print("пороге глубже, чем итог, до которого цикл в конце концов дошёл.")
        print("Это ровно тот механизм, что опроверг Т22, только теперь измеренный")
        print("адресно, а не по календарю.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
