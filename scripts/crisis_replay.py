# -*- coding: utf-8 -*-
"""Т7: что сделает с набором разрыв цены, которого он не видел.

ЗАЧЕМ. Один квартал из десяти определяет всё, что мы выводим из остальных
девяти: окно 2024-06..2024-09 (разворот керри-трейда по иене) забрало 4
ноги корзины из 5 и -11483, а у CADJPY один этот квартал (-8836) перечеркнул
девять прибыльных (+4768). История, на которой мы считаем, содержит РОВНО
ОДИН такой эпизод. Ждать второго, чтобы узнать цену, - дорогой способ.

ЧТО ДЕЛАЕТ. Берёт чемпиона фолда, гоняет его дважды - как есть и с
внесённым разрывом цены - и показывает разницу. Разрыв моделируется как
мгновенный сдвиг всех последующих котировок на N пипсов: так выглядит
выходной гэп или решение центробанка, когда промежуточных цен просто нет и
сетка не может закрыться по пути.

МОМЕНТ ШОКА - НЕ СЛУЧАЙНЫЙ. Он ставится туда, где сетка держит НАИБОЛЬШУЮ
плавающую просадку по базовому прогону: именно тогда открыто больше всего
колен и мартингейл максимально уязвим. Вопрос, на который отвечает
инструмент, звучит «что если кризис придёт в худший момент», а не «что если
он придёт когда-нибудь».

НАПРАВЛЕНИЕ. Считаются оба, показывается ХУДШЕЕ: сетка держит обе стороны, и
какая из них окажется битой, заранее не известно.

ЧЕГО ЭТО НЕ ДАЁТ. Это синтетика, а не история: результат отвечает «сколько
стоит разрыв такого размера», а не «такое случится». Числа отсюда НЕ
попадают в картотеку и не должны сравниваться с настоящими прогонами как
равные - для того они и печатаются здесь, а не сохраняются карточкой.

  python -X utf8 scripts/crisis_replay.py --run T3_USDCAD --gap-pips 200
  python -X utf8 scripts/crisis_replay.py --run T13R_GBPJPY --fold fold2 \
      --gap-pips 100 300 600
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import datetime
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")

import numpy as np                                           # noqa: E402

from python_bridge import tick_cache                         # noqa: E402
from python_bridge.loadtest.supervisor_worker import run_one_trial  # noqa: E402


def _pip(symbol: str) -> float:
    try:
        from python_bridge import symbol_spec
        return float(symbol_spec.get(symbol).pip_size)
    except Exception:                                        # noqa: BLE001
        return 0.01 if symbol.endswith("JPY") else 0.0001


def _champion(run: str, fold: str | None):
    st = json.load(open(os.path.join(CATALOG, run, "wf_state.json"),
                        encoding="utf-8"))
    folds = st.get("folds") or {}
    keys = [fold] if fold else sorted(folds, key=lambda x: int(x.replace("fold", "")))
    for k in keys:
        v = folds.get(k)
        if not v or len(v.get("oos") or []) != 2:
            continue
        rid = (v.get("is_top") or [{}])[0].get("run_id")
        if not rid:
            continue
        card = next(iter(glob.glob(os.path.join(v["catalog"], f"*_{rid}.json"))), None)
        if not card:
            continue
        doc = json.load(open(card, encoding="utf-8"))
        yield k, rid, doc["config"], v["oos"][0], v["oos"][1]


def _run(cfg, symbol, a, b, shock=None):
    """Один прогон. shock=(момент, сдвиг_в_цене) накладывается на котировки."""
    real = tick_cache.load_or_fetch_mmap

    def _shocked(sym, d_from, d_to, *args, **kw):
        ta = real(sym, d_from, d_to, *args, **kw)
        if shock is None or sym != symbol:
            return ta
        at, shift = shock
        # TickArrays - шим с доступом ПО ИМЕНИ КОЛОНКИ (.values / .to_numpy),
        # атрибутов .time/.bid у него нет.
        t = ta["time"].values
        # копия обязательна: сайдкары отданы через mmap только на чтение
        bid = np.array(ta["bid"].values, dtype="float64", copy=True)
        ask = np.array(ta["ask"].values, dtype="float64", copy=True)
        i = int(np.searchsorted(t, np.datetime64(at)))
        if i < len(bid):
            bid[i:] += shift
            ask[i:] += shift
        return type(ta)(t, bid, ask)

    with patch("python_bridge.tick_cache.load_or_fetch_mmap", _shocked):
        return run_one_trial(cfg, symbol, datetime.fromisoformat(a),
                             datetime.fromisoformat(b), check_stop_out=True,
                             truncate_at_stop_out=True, use_ledger_sweep=True,
                             enable_swap=True, enable_commission=True,
                             delay_min_ms=0, delay_max_ms=0,
                             account_leverage=500)


def _stopped_out(res) -> bool:
    """Дошёл ли счёт до стоп-аута.

    stop_out - это СЛОВАРЬ с разбором, а не флаг: bool() от него истинен
    всегда, и первая версия печатала «СТОП-АУТ» у каждого прогона, включая
    базовый, который до стоп-аута не доходил. Я едва не объявил набор
    хрупким на разрыве в 50 пипсов - на собственной ошибке чтения.
    Настоящий признак лежит в stop_out.outcome.stopped_out.
    """
    so = (res or {}).get("stop_out")
    if isinstance(so, dict):
        out = so.get("outcome")
        if isinstance(out, dict):
            return bool(out.get("stopped_out"))
        return bool(so.get("stopped_out"))
    return bool(so)


def _worst_hour(res) -> tuple[str | None, float]:
    """Час наибольшей совокупной плавающей просадки базового прогона."""
    # hourly_curves лежит на ВЕРХНЕМ уровне результата, не в metrics -
    # проверено на живом прогоне; искать только в metrics значило бы всегда
    # получать «кривых нет» и молча терять момент шока.
    if not isinstance(res, dict):
        return None, 0.0
    hc = res.get("hourly_curves") or (res.get("metrics") or {}).get("hourly_curves") or {}
    sides = [s for s in ("long", "short") if hc.get(s)]
    if not sides:
        return None, 0.0
    he = hc[sides[0]].get("hour_epoch") or []
    if not he:
        return None, 0.0
    tot = [0.0] * len(he)
    for s in sides:
        arr = (hc[s] or {}).get("floating_min") or []
        for i in range(min(len(tot), len(arr))):
            if arr[i] is not None:
                tot[i] += float(arr[i])
    j = int(np.argmin(tot))
    return (str(np.datetime64(int(he[j]), "s")), tot[j])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--fold", default=None)
    ap.add_argument("--gap-pips", nargs="+", type=float, default=[200.0])
    a = ap.parse_args()

    import re
    m = re.search(r"_([A-Z]{6})$", a.run)
    if not m:
        raise SystemExit(f"не понять символ из имени прогона {a.run}")
    symbol = m.group(1)
    pip = _pip(symbol)
    print(f"символ {symbol}, размер пипса {pip}")

    for fold, rid, cfg, wa, wb in _champion(a.run, a.fold):
        base = _run(cfg, symbol, wa, wb)
        bm = base.get("metrics", base)
        at, deep = _worst_hour(base)
        print(f"\n=== {fold} {wa}..{wb} чемпион {rid} ===")
        print(f"  без шока: net_liq {bm.get('net_profit_liquidation'):+.0f}, "
              f"худший плавающий {deep:+.0f}")
        if at is None:
            print("  нет почасовых кривых - момент шока определить нечем")
            continue
        print(f"  худший момент: {at}")
        for gp in a.gap_pips:
            worst = None
            # СРАВНИВАЕМ ПО ГЛУБИНЕ, А НЕ ПО ПРИБЫЛИ. При truncate_at_stop_out
            # прогон обрывается на стоп-ауте, и чем сильнее шок, тем раньше
            # обрыв: net_liq считается по более короткому отрезку и НЕ
            # монотонен по размеру шока (разрыв 300 пипсов дал результат
            # «лучше», чем 100, - артефакт усечения, а не рынок). Тяжесть
            # меряется глубиной плавающей просадки и фактом стоп-аута.
            for sign in (+1, -1):
                r = _run(cfg, symbol, wa, wb, shock=(at, sign * gp * pip))
                _, dp = _worst_hour(r)
                if worst is None or dp < worst[0]:
                    worst = (dp, sign, r)
            if worst is None:
                print(f"  разрыв {gp:.0f} пипсов: прогон не дал результата")
                continue
            dp, sign, r = worst
            rm = r.get("metrics", r)
            v = rm.get("net_profit_liquidation")
            so = _stopped_out(r)
            mult = (dp / deep) if deep else float("nan")
            print(f"  разрыв {gp:>4.0f} пипсов {'вниз' if sign < 0 else 'вверх'}: "
                  f"плавающий {dp:+9.0f} (x{mult:.1f} к базе)"
                  + (f", net_liq {v:+.0f}" if v is not None else "")
                  + ("   СТОП-АУТ" if so else ""))

    print("\nЧИТАТЬ ПО ГЛУБИНЕ ПЛАВАЮЩЕЙ, НЕ ПО net_liq: при стоп-ауте прогон")
    print("обрывается, и прибыль считается по более короткому отрезку - она НЕ")
    print("монотонна по размеру шока и между шоками несравнима. Сам стоп-аут")
    print("и есть главный ответ: набор до конца окна не дожил.")
    print("\nЭто СИНТЕТИКА: отвечает «сколько стоит разрыв такого размера»,")
    print("а не «такое случится». В картотеку эти числа не попадают и с")
    print("настоящими прогонами как равные не сравниваются.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
