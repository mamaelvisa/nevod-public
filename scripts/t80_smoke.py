# -*- coding: utf-8 -*-
"""Т80: проверка, что правило РАБОТАЕТ, а не безвредно лежит.

Определитель доказывает только одно - что при выключенном поле ничего не
сдвинулось. Инертная функция проходит его так же успешно, как рабочая, и
именно так в этом проекте уже трижды появлялся прибор, молчащий об
отсутствии того, что есть. Поэтому здесь три утверждения, и все три о
включённом поле:

  1. отсечка СРАБАТЫВАЕТ: среди циклов есть close_reason="basket_depth";
  2. отсечка ДЕРЖИТ: ни одна корзина закрытой стороны не глубже k, при том
     что в базовом прогоне такие корзины есть;
  3. ворота ДЕРЖАТ: после отсечки новая корзина той же стороны не
     открывается раньше, чем через заданную задержку торгового времени.

    python -X utf8 scripts/t80_smoke.py [--symbol XAUUSD] [--k 6]
        [--from 2023-04-01] [--to 2023-06-01] [--hours 24]
"""
# netprofit:ok - мини-прогон: печатает net как признак того, что путь вообще отработал.
# Правило и цена ошибки: scripts/net_profit_lint.py (T-315, 15.09.2026).
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CARD = os.path.join("run_catalog", "T42_XAUUSD_1M", "fold7_IS",
                    "XAUUSD_NA_NA_NA_BS_73730c78.json")


def run(cfg, symbol, a, b, deposit, interleaved=False):
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    res = run_one_trial(cfg, symbol,
                        datetime.fromisoformat(a), datetime.fromisoformat(b),
                        check_stop_out=True, truncate_at_stop_out=True,
                        use_ledger_sweep=True, enable_swap=True,
                        enable_commission=True, delay_min_ms=0, delay_max_ms=0,
                        account_leverage=500, use_interleaved=interleaved,
                        reference_deposit=deposit)
    m = res.get("metrics", res) if isinstance(res, dict) else {}
    cyc = (res.get("cycles") if isinstance(res, dict) else None) or m.get("cycles") or []
    return m, cyc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--from", dest="a", default="2023-04-01")
    ap.add_argument("--to", dest="b", default="2023-06-01")
    ap.add_argument("--k", type=int, default=6)
    ap.add_argument("--hours", type=float, default=24.0)
    ap.add_argument("--side", default="sell", choices=("buy", "sell"))
    ap.add_argument("--deposit", type=float, default=1000000.0)
    ap.add_argument("--interleaved", action="store_true",
                    help="проверить ПЕРЕПЛЕТЁННЫЙ драйвер. Обязательно перед "
                         "любым A/B против guard_* плеч: гарды СЧЁТА живут "
                         "только там, и если триггер глубины туда не доходит, "
                         "плечи k вернут базу до цента, а сравнение покажет "
                         "«правило ничего не даёт». Ровно так сгорел пилот Т76.")
    a = ap.parse_args(argv)

    base_cfg = json.load(open(os.path.join(ROOT, CARD), encoding="utf-8"))["config"]
    base_cfg = dict(base_cfg)
    base_cfg["vol_candle_max_size"] = 0        # производственная стратегия
    side_sign = 1 if a.side == "buy" else -1

    print(f"окно {a.a}..{a.b}, {a.symbol}, сторона {a.side}, k={a.k}, "
          f"задержка {a.hours} ч торгового времени", flush=True)

    print("\n[1/2] базовый прогон, поле выключено ...", flush=True)
    m0, c0 = run(base_cfg, a.symbol, a.a, a.b, a.deposit, a.interleaved)
    deep0 = [c for c in c0 if c.get("direction") == side_sign
             and (c.get("levels") or 0) > a.k]
    print(f"      корзин {len(c0):,}, из них на стороне {a.side} глубже {a.k}: "
          f"{len(deep0)}, net {m0.get('net_profit')}", flush=True)
    if not deep0:
        print(f"      НЕГОДНОЕ ОКНО: без отсечки ни одна корзина не заходит "
              f"глубже {a.k}, значит правилу нечего ловить и проверка ничего "
              f"не докажет. Возьми меньший k или другое окно.", flush=True)
        return 2

    cfg2 = dict(base_cfg)
    cfg2[f"close_basket_at_level_base_{a.side}"] = a.k
    cfg2[f"reopen_after_depth_close_hours_base_{a.side}"] = a.hours
    print("\n[2/2] прогон с включённым правилом ...", flush=True)
    m1, c1 = run(cfg2, a.symbol, a.a, a.b, a.deposit, a.interleaved)

    fired = [c for c in c1 if c.get("close_reason") == "basket_depth"]
    too_deep = [c for c in c1 if c.get("direction") == side_sign
                and (c.get("levels") or 0) > a.k]
    other_side = [c for c in c1 if c.get("direction") == -side_sign
                  and c.get("close_reason") == "basket_depth"]
    print(f"      корзин {len(c1):,}, net {m1.get('net_profit')}", flush=True)

    ok = True
    print("\nУТВЕРЖДЕНИЯ")
    if fired:
        print(f"  [ДА ] отсечка сработала: {len(fired)} корзин закрыты по глубине")
    else:
        print("  [НЕТ] отсечка НЕ сработала ни разу - правило инертно"); ok = False
    if too_deep:
        print(f"  [НЕТ] отсечка НЕ держит: {len(too_deep)} корзин глубже {a.k} "
              f"(в базовом прогоне таких {len(deep0)})"); ok = False
    else:
        print(f"  [ДА ] отсечка держит: ни одной корзины глубже {a.k} "
              f"(в базовом прогоне их было {len(deep0)})")
    if other_side:
        print(f"  [НЕТ] задета ЧУЖАЯ сторона: {len(other_side)} закрытий по "
              f"глубине там, где поле не включено"); ok = False
    else:
        print("  [ДА ] чужая сторона не тронута")

    # ворота: между отсечкой и следующей корзиной той же стороны должно
    # пройти не меньше задержки. Считаем настенные часы - это НИЖНЯЯ оценка
    # торговых, поэтому нарушение здесь означает нарушение и по торговым.
    same = sorted([c for c in c1 if c.get("direction") == side_sign],
                  key=lambda c: c.get("open_time") or "")
    worst = None
    for cut in fired:
        if cut.get("direction") != side_sign:
            continue
        t_close = cut.get("close_time")
        nxt = next((c for c in same if (c.get("open_time") or "") > t_close), None)
        if nxt is None:
            continue
        gap_h = ((datetime.fromisoformat(str(nxt["open_time"])[:26])
                  - datetime.fromisoformat(str(t_close)[:26])).total_seconds() / 3600.0)
        if worst is None or gap_h < worst[0]:
            worst = (gap_h, t_close, nxt.get("open_time"))
    if worst is None:
        print("  [ ? ] ворота не проверены: после отсечки новых корзин не было")
    elif worst[0] + 1e-9 < a.hours:
        print(f"  [НЕТ] ворота протекли: всего {worst[0]:.2f} ч настенных между "
              f"отсечкой {worst[1]} и входом {worst[2]} при пороге {a.hours}")
        ok = False
    else:
        print(f"  [ДА ] ворота держат: минимальный разрыв {worst[0]:.2f} ч "
              f"настенных при пороге {a.hours} ч торговых")

    print("\nИТОГ:", "ПРОЙДЕНО" if ok else "ПРОВАЛ")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
