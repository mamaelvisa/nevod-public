# -*- coding: utf-8 -*-
"""T-353: СВЕРКА ПЕРЕНОСА С ПРОВОДКОЙ - прогоном, потому что иначе нечем.

ЗАКАЗ ОПЕРАТОРА 18.09 дословно: "Сверить с проводкой можно только прогоном -
ГРАНИЦА КОРПУСА для этого способа счёта - делаем".

ЧТО ЗДЕСЬ СВЕРЯЕТСЯ. 18.09 (T-343) перенос корзины считался ВЫЧИТАНИЕМ: кривая
карточки несёт только ЦЕНОВУЮ часть плавающего, а cycles[].profit - полный исход
с издержками, значит перенос = исход минус цена на закрытии. Способ дал ответ на
главный вопрос смены (перенос съедает 38% ценового преимущества корпуса), но сам
он НИ РАЗУ не был сверен с тем, что движок реально забронировал: в карточке
проводки нет, есть только итог.

Движок ведёт проводку отдельно - swap_paid и commission_paid, и это ПЕРЕСЧЁТ тех
же формул, что вошли в профит (tick_core._accumulate_cost_split). В карточку они
не попадают, поэтому сверка возможна только прогоном с доступом к объектам
движка - отсюда и слова оператора про границу корпуса.

КАК ДОБЫВАЮТСЯ ДВИЖКИ, И ПОЧЕМУ НЕ ПРАВКОЙ python_bridge. Конструктор
TickGridEngine подменяется НА ВРЕМЯ ПРОГОНА в этом процессе, движки складываются
в список. Файл python_bridge при этом не трогается ни одной буквой: правка кода
движка сменила бы его отпечаток и заставила бы ферму пересинкаться посреди
кампании, то есть считать разные ноги разным кодом.

ЧТО СЧИТАЕТСЯ ДВУМЯ СПОСОБАМИ:
  ПРОВОДКА    sum(swap_paid) + sum(commission_paid) по обеим сторонам - то, что
              движок реально забронировал за прогон;
  ВЫЧИТАНИЕМ  sum по ЗАКРЫТЫМ циклам (profit - цена на закрытии), где цена на
              закрытии берётся так же, как в T-343: максимум floating часа
              закрытия (floating_close этого часа принадлежит уже следующей
              корзине - переоткрытие мгновенное).

СОЙДУТСЯ - способ вычитания годен, и все выводы T-343 стоят на проверенном
основании. НЕ СОЙДУТСЯ - названа величина и знак расхождения, и выводы T-343
получают поправку, а не оговорку.

    python -X utf8 scripts/t353_carry_ledger.py --symbol AUDCAD
    python -X utf8 scripts/t353_carry_ledger.py --self-test
"""
from __future__ import annotations

import argparse
import io
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Окно КОРОТКОЕ намеренно: вопрос "сходится ли способ счёта" не требует четырёх
# лет, а требует нескольких сотен закрытых корзин со свопом. Четырёхлетний прогон
# стоил бы часы местной машины, которая сейчас и так держит кампанию.
WIN_FROM, WIN_TO = "2024-01-01", "2024-07-01"
DEPOSIT = 90000


def _price_at_close(payload: dict, side_key: str, close_time) -> float:
    """Ценовая часть корзины на её закрытии - тем же способом, что в T-343."""
    import numpy as np
    cur = (payload.get("hourly_curves") or {}).get(side_key) or {}
    ep = cur.get("hour_epoch") or []
    fmax = cur.get("floating_max") or []
    if not ep or not fmax:
        return float("nan")
    t = np.datetime64(str(close_time)).astype("datetime64[s]").astype("int64")
    ea = np.asarray(ep, dtype="int64")
    i = int(np.searchsorted(ea, t, side="right")) - 1
    if i < 0 or i >= len(fmax):
        return float("nan")
    v = fmax[i]
    return float("nan") if v is None else float(v)


def _price_close_at(payload: dict, side_key: str, close_time) -> float:
    """То же, но по floating_close часа закрытия - второй вариант способа."""
    import numpy as np
    cur = (payload.get("hourly_curves") or {}).get(side_key) or {}
    ep = cur.get("hour_epoch") or []
    fc = cur.get("floating_close") or []
    if not ep or not fc:
        return float("nan")
    t = np.datetime64(str(close_time)).astype("datetime64[s]").astype("int64")
    i = int(np.searchsorted(np.asarray(ep, dtype="int64"), t, side="right")) - 1
    if i < 0 or i >= len(fc):
        return float("nan")
    v = fc[i]
    return float("nan") if v is None else float(v)


def run_and_compare(symbol: str, date_from: str, date_to: str, profile: str = "robo") -> dict:
    import numpy as np
    import t351_partial_sweep as T
    from python_bridge.loadtest import supervisor_worker as SW
    from python_bridge.engine import tick_core as TC

    cfg = T.base_config(symbol, profile)

    captured = []
    orig_init = TC.TickGridEngine.__init__
    orig_split = TC.TickGridEngine._accumulate_cost_split
    # ПОЦИКЛОВАЯ ПРОВОДКА: сам счётчик движка только нарастает, поэтому дельта
    # снимается вокруг каждого вызова. Это не оценка и не реконструкция - это
    # ровно те деньги, которые движок забронировал в этот момент.
    ledger_events = []

    def spy_split(self, time, close_price, orders):
        s0, c0 = self.swap_paid, self.commission_paid
        orig_split(self, time, close_price, orders)
        ledger_events.append((str(time), bool(self.is_buy),
                              self.swap_paid - s0, self.commission_paid - c0))

    def spy(self, *a, **kw):
        orig_init(self, *a, **kw)
        captured.append(self)

    TC.TickGridEngine.__init__ = spy
    TC.TickGridEngine._accumulate_cost_split = spy_split
    try:
        payload = SW.run_one_trial(
            cfg, symbol,
            datetime.fromisoformat(date_from), datetime.fromisoformat(date_to),
            reference_deposit=DEPOSIT, grace_period_days=21, direction="both",
            check_stop_out=True, account_leverage=500, stop_out_level_percent=50.0,
            truncate_at_stop_out=True, use_ledger_sweep=True,
            enable_swap=True, enable_commission=True,
            delay_min_ms=0, delay_max_ms=0, use_interleaved=True)
    finally:
        TC.TickGridEngine.__init__ = orig_init
        TC.TickGridEngine._accumulate_cost_split = orig_split

    swap = sum(float(getattr(e, "swap_paid", 0.0) or 0.0) for e in captured)
    comm = sum(float(getattr(e, "commission_paid", 0.0) or 0.0) for e in captured)

    by_max, by_close, n_used, n_hole = 0.0, 0.0, 0, 0
    profit_sum = 0.0
    for c in payload.get("cycles") or []:
        if not c.get("closed") or not c.get("close_time"):
            continue
        side_key = "long" if int(c.get("direction") or 0) > 0 else "short"
        pmax = _price_at_close(payload, side_key, c["close_time"])
        pcl = _price_close_at(payload, side_key, c["close_time"])
        if pmax != pmax:
            n_hole += 1
            continue
        pf = float(c.get("profit") or 0.0)
        profit_sum += pf
        by_max += pf - pmax
        by_close += pf - (pcl if pcl == pcl else pmax)
        n_used += 1

    # СКОЛЬКО ПРОВОДКИ ПРИШЛОСЬ НА ЗАКРЫТИЕ КОРЗИНЫ, а сколько на откус и слив:
    # если способ вычитания промахивается, важно знать, не в этом ли дело.
    ev_sum = sum(e[2] + e[3] for e in ledger_events)

    # ГДЕ ИМЕННО ПРОМАХИВАЕТСЯ СПОСОБ. Событие проводки сводится с циклом по
    # (время закрытия, сторона), и тогда у каждой корзины есть ТОЧНЫЙ перенос.
    # Промах = оценка минус точность; печатается по полосам ГЛУБИНЫ, потому что
    # весь вопрос T-343 был про ГЛУБОКИЕ корзины, а не про средние.
    ev_by_key = {}
    for (ts, is_buy, ds, dc) in ledger_events:
        ev_by_key.setdefault((ts, bool(is_buy)), []).append(ds + dc)
    bands = [(1, 2), (3, 4), (5, 6), (7, 99)]
    band_rows = []
    for lo, hi in bands:
        n = 0
        exact = est = 0.0
        for c in payload.get("cycles") or []:
            if not c.get("closed") or not c.get("close_time"):
                continue
            lv = int(c.get("levels") or 0)
            if not (lo <= lv <= hi):
                continue
            key = (str(c["close_time"]), int(c.get("direction") or 0) > 0)
            got = ev_by_key.get(key)
            if not got:
                continue
            side_key = "long" if int(c.get("direction") or 0) > 0 else "short"
            pmax = _price_at_close(payload, side_key, c["close_time"])
            if pmax != pmax:
                continue
            n += 1
            exact += sum(got)
            est += float(c.get("profit") or 0.0) - pmax
        if n:
            band_rows.append((lo, hi, n, exact, est))
    return {"symbol": symbol, "window": "%s..%s" % (date_from, date_to),
            "engines": len(captured), "ledger_swap": swap, "ledger_comm": comm,
            "ledger_total": swap + comm, "by_subtraction": by_max,
            "by_subtraction_close": by_close, "profit_sum": profit_sum,
            "ledger_events": len(ledger_events), "ledger_events_sum": ev_sum,
            "cycles_used": n_used, "cycles_no_hour": n_hole,
            "cycles_total": len(payload.get("cycles") or []),
            "bands": band_rows,
            "tick_count": payload.get("tick_count")}


def render(r: dict) -> str:
    led = r["ledger_total"]
    sub = r["by_subtraction"]
    d = sub - led
    rel = (100.0 * d / abs(led)) if led else float("nan")
    L = ["СВЕРКА ПЕРЕНОСА С ПРОВОДКОЙ: ДВА СПОСОБА СЧЁТА НА ОДНОМ ПРОГОНЕ", "",
         "%s, окно %s, тиков %s, движков %d, циклов %d (в счёт пошло %d, без часа %d)"
         % (r["symbol"], r["window"], r["tick_count"], r["engines"],
            r["cycles_total"], r["cycles_used"], r["cycles_no_hour"]),
         "",
         "  ПРОВОДКА ДВИЖКА (что реально забронировано)",
         "      своп        %12.2f" % r["ledger_swap"],
         "      комиссия    %12.2f" % r["ledger_comm"],
         "      итого       %12.2f" % led,
         "",
         "      событий проводки %7d, их сумма %12.2f (сверка с итогом)"
         % (r.get("ledger_events", 0), r.get("ledger_events_sum", 0.0)),
         "",
         "  ВЫЧИТАНИЕМ ПО КАРТОЧКЕ",
         "      по МАКСИМУМУ часа закрытия (способ T-343)  %12.2f" % sub,
         "      по ЗАКРЫТИЮ часа                           %12.2f"
         % r.get("by_subtraction_close", float("nan")),
         "      итог закрытых циклов (для чтения)          %12.2f"
         % r.get("profit_sum", float("nan")),
         "",
         "  РАСХОЖДЕНИЕ    %12.2f  (%.1f%% от проводки)" % (d, rel),
         ""]
    if r.get("bands"):
        L += ["  ГДЕ ИМЕННО ПРОМАХ - по глубине корзины (точный перенос против оценки)",
              "    колен   корзин        точно       оценкой      промах   промах/корзину"]
        for lo, hi, n, ex, es in r["bands"]:
            L.append("  %3d-%-3d %8d %12.2f %13.2f %11.2f %14.4f"
                     % (lo, hi, n, ex, es, es - ex, (es - ex) / n))
    L += ["", "-" * 70]
    # ВЕРДИКТ СМОТРИТ НА ПОЛОСЫ, А НЕ ТОЛЬКО НА ИТОГ. Итог по всем корзинам
    # смешивает две разные популяции: мелкие корзины, живущие меньше часа, и
    # глубокие, живущие сутками. Вопрос T-343 был про ВТОРЫЕ, и вердикт, который
    # читает только сумму, ответил бы не на тот вопрос.
    deep = [(lo, hi, n, ex, es) for lo, hi, n, ex, es in (r.get("bands") or []) if lo >= 3]
    deep_n = sum(n for _lo, _hi, n, _e, _s in deep)
    deep_miss = sum(es - ex for _lo, _hi, _n, ex, es in deep)
    deep_exact = sum(ex for _lo, _hi, _n, ex, _s in deep)
    deep_ok = deep_n > 0 and (abs(deep_miss) <= max(0.02 * abs(deep_exact), 0.01))
    if led and abs(d) <= 0.02 * abs(led):
        L += ["ВЫВОД: способ вычитания СХОДИТСЯ с проводкой в пределах двух процентов",
              "на ВСЕЙ популяции. Выводы T-343 стоят на проверенном основании."]
    elif deep_ok:
        L += ["ВЫВОД: НА ГЛУБОКИХ КОРЗИНАХ СПОСОБ ТОЧЕН, а весь промах сидит в мелких.",
              "",
              "  корзины от трёх колен: %d штук, точный перенос %.2f, промах %.4f"
              % (deep_n, deep_exact, deep_miss),
              "  корзины в одно-два колена: весь остаток промаха, %.2f" % (d - deep_miss),
              "",
              "МЕХАНИЗМ, И ОН ОБЪЯСНЯЕТ ОБЕ ПОЛОВИНЫ. Цена на закрытии берётся как",
              "МАКСИМУМ часа закрытия. Корзина, живущая меньше часа, укладывается в тот",
              "же час, что и её преемница, и максимум часа принадлежит уже не ей - он",
              "завышен, и перенос выходит завышенным на ту же величину. Корзина,",
              "живущая сутками, занимает свой последний час целиком, её максимум - это",
              "её собственная вершина у самого закрытия, и способ становится точным.",
              "",
              "ЧТО ЭТО ЗНАЧИТ ДЛЯ T-343. Его вопрос был про ВИСЯКИ - корзины, живущие",
              "неделями. На них способ точен, и вывод про перенос остаётся в силе.",
              "Но ЛЮБОЕ число, посчитанное этим способом по ВСЕМ корзинам подряд,",
              "завышает перенос на величину, растущую с ЧИСЛОМ мелких корзин, а не с",
              "величиной переноса. Сводить такие суммы по всему корпусу нельзя."]
    else:
        L += ["ВЫВОД: способы РАСХОДЯТСЯ и на глубоких корзинах тоже - это поправка к",
              "T-343, а не оговорка. Величина и знак названы выше."]
    L += ["",
          "ГРАНИЦА КОРПУСА (словами оператора). Иначе как прогоном это не сверяется:",
          "проводки в карточке нет вовсе, движок ведёт её отдельными счётчиками, и",
          "они никуда не выгружаются. Сверка возможна только в том процессе, где",
          "движок живёт.",
          "",
          "ГРАНИЦА: окно короткое (полгода) и одна нога. Вопрос стоит про СПОСОБ",
          "СЧЁТА, а не про величину переноса, и способ либо сходится, либо нет -",
          "на длине окна это не меняется. Но если расхождение окажется малым и",
          "одного порядка с шумом, длинное окно его различит лучше."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    bad = []
    # 1. цена на закрытии читается из ЧАСА ЗАКРЫТИЯ, а не из соседнего
    pl = {"hourly_curves": {"long": {
        "hour_epoch": [0, 3600, 7200], "floating_max": [10.0, 20.0, 30.0]}}}
    got = _price_at_close(pl, "long", "1970-01-01T01:30:00")
    if got != 20.0:
        bad.append("час закрытия прочитан как %s, ожидалось 20.0" % got)
    # ровно на границе часа берётся НАЧАВШИЙСЯ час, а не предыдущий
    if _price_at_close(pl, "long", "1970-01-01T02:00:00") != 30.0:
        bad.append("на границе часа взят не тот час")
    # 2. ДЫРА В КРИВОЙ ОТДАЁТ NaN, А НЕ НОЛЬ. Ноль молча прибавил бы к переносу
    #    весь исход корзины, и сверка соврала бы в пользу расхождения.
    hole = {"hourly_curves": {"long": {"hour_epoch": [0], "floating_max": [None]}}}
    v = _price_at_close(hole, "long", "1970-01-01T00:30:00")
    if v == v:
        bad.append("дыра в кривой отдала %s вместо NaN" % v)
    # 3. время ДО начала кривой тоже NaN, а не крайнее значение
    v2 = _price_at_close(pl, "long", "1969-12-31T23:00:00")
    if v2 == v2:
        bad.append("время до начала кривой отдало %s вместо NaN" % v2)
    # 4. пустая кривая не роняет прибор
    if _price_at_close({"hourly_curves": {}}, "long", "1970-01-01T00:30:00") == \
            _price_at_close({"hourly_curves": {}}, "long", "1970-01-01T00:30:00"):
        bad.append("пустая кривая обязана дать NaN")
    if bad:
        print("САМОПРОВЕРКА t353_carry_ledger: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t353_carry_ledger: OK (час закрытия, граница часа, дыра и "
          "пустая кривая дают NaN, а не ноль)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="AUDCAD")
    ap.add_argument("--from", dest="date_from", default=WIN_FROM)
    ap.add_argument("--to", dest="date_to", default=WIN_TO)
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T353_carry_ledger.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    r = run_and_compare(a.symbol, a.date_from, a.date_to, a.profile)
    txt = render(r)
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print(txt, end="")
    print("записано: %s" % os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
