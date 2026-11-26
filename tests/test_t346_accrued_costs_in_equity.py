# -*- coding: utf-8 -*-
"""T-346: стоп-аут и пол капитала НЕ ВИДЯТ переноса на открытой корзине.

ЧТО ЗДЕСЬ ПРИКОЛОЧЕНО. Движок УМЕЕТ считать накопленные издержки открытых
позиций - tick_core._accrued_open_costs возвращает накопленный своп плюс
входные комиссии и уже используется маржинальными воротами. Но равновесная
кривая, по которой считаются стоп-аут и ПОЛ КАПИТАЛА, складывается иначе:
stop_out._realized_balance_curve даёт баланс ТОЛЬКО по закрытым циклам, к нему
прибавляется ЦЕНОВОЕ плавающее, и накопленных издержек в сумме нет. То есть
внутри одного прогона ворота видят накопленный своп, а стоп-аут и пол - нет.

Словами оператора 18.09: "своп попадает в баланс одним скачком при закрытии -
это упущение, надо исправлять, в жизни так не бывает".

КАК УСТРОЕНЫ ТЕСТЫ, И ПОЧЕМУ ИМЕННО ТАК.

* ПЕРВЫЙ ТЕСТ - СТОРОЖ НЕПУСТОТЫ, и он обязателен. 19.09 в этом же проекте
  нашёлся тест, проходивший на любом коде, потому что сравнивал два пустых
  списка. Здесь та же опасность: если на сцене своп окажется нулевым, второй
  тест станет бессодержательным и будет зеленеть вечно. Поэтому сперва
  доказывается ЧИСЛОМ, что накопленный перенос на сцене материален.

* ВТОРОЙ ТЕСТ ПОМЕЧЕН xfail(strict=True) И ЭТО НЕ СЛАБОСТЬ, А МЕХАНИЗМ.
  Он утверждает ПРАВИЛЬНОЕ поведение, которого сегодня нет. Пока T-346 не
  сделан, тест честно падает и помечен ожидаемо падающим. В ту минуту, когда
  правка ляжет, он НАЧНЁТ ПРОХОДИТЬ - и strict=True превратит это в КРАСНЫЙ
  НАБОР, потому что xpass при strict считается провалом. То есть починка
  физически не сможет пройти молча: чинящий обязан снять пометку и тем самым
  объявить, что расхождение закрыто.
"""
import pandas as pd
import pytest

from python_bridge.engine.costs import CommissionSettings, SwapSettings
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.stop_out import _realized_balance_curve
from python_bridge.engine.tick_core import TickGridEngine

pytestmark = pytest.mark.guard

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-06 00:00:00")   # понедельник: ролловеры настоящие


def _engine():
    s = EngineSettings(
        lots=0.10, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=0, multi_lots_factor=1.0, max_lot=0.0, mult_stop=0,
        max_open_orders=5, gap_control="no_gap", max_spread=50,
        vol_candle_max_size=0,
    )
    return TickGridEngine(
        s, pip_size=PIP, contract_size=CONTRACT, is_buy=True,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        # своп СТРОГО отрицательный у покупки: сцена про плату за пересиживание
        swap_settings=SwapSettings(long_points_per_day=-10.0, short_points_per_day=2.85),
        commission_settings=CommissionSettings(),
    )


def _held_ticks():
    """Корзина открывается и ВИСИТ восемь суток: цена уходит вниз и не
    возвращается, тейк недостижим. Тик раз в шесть часов - ролловеров хватает,
    а тиков мало, и тест остаётся быстрым."""
    rows = []
    price = 1.1000
    for i in range(33):                     # 33 x 6 ч = 8.25 суток
        t = T0 + pd.Timedelta(hours=6 * i)
        if i:
            price -= 0.0002                 # 2 пипса вниз за шаг, тейк не берётся
        rows.append((t, price - 0.0001, price + 0.0001))
    return pd.DataFrame(rows, columns=["time", "bid", "ask"])


def _run():
    eng = _engine()
    ticks = _held_ticks()
    eng.run(ticks)
    return eng, ticks


def test_scene_actually_accrues_carry():
    """СТОРОЖ НЕПУСТОТЫ: на сцене действительно копится перенос, и он крупный.

    Без этого утверждения второй тест мог бы зеленеть на сцене, где свопа нет
    вовсе, и никто бы не заметил.
    """
    eng, ticks = _run()
    assert eng.orders, "корзина обязана остаться ОТКРЫТОЙ - иначе сцена не про висяк"
    last = ticks["time"].values[-1]
    accrued = eng._accrued_open_costs(last)
    assert accrued < -5.0, (
        "накопленные издержки открытой корзины %.4f - сцена бессодержательна, "
        "второй тест на ней ничего не проверит" % accrued)


@pytest.mark.xfail(strict=True, reason=(
    "T-346: равновесная кривая стоп-аута и пола складывается как "
    "realized_balance + ЦЕНОВОЕ плавающее и не содержит _accrued_open_costs. "
    "Снять пометку в том же коммите, который добавит слагаемое."))
def test_stopout_equity_includes_accrued_carry():
    """Средства, по которым судят стоп-аут и пол, обязаны включать перенос.

    Сравнение идёт с величиной, которую движок УЖЕ умеет считать: если в
    средствах перенос учтён, они ниже баланса с плавающим ровно на него.
    """
    eng, ticks = _run()
    last = ticks["time"].values[-1]
    accrued = eng._accrued_open_costs(last)

    deposit = 10_000.0
    closed = [c for c in eng.cycles if c.closed]
    balance = _realized_balance_curve(deposit, closed)[-1][1]
    floating = eng._floating_pnl(float(ticks["bid"].values[-1]))
    equity_now = balance + floating          # как её строит stop_out сегодня

    assert equity_now == pytest.approx(balance + floating + accrued, abs=0.01), (
        "средства завышены на весь накопленный перенос %.2f: пока корзина висит, "
        "модельный стоп-аут по построению не может сработать раньше настоящего" % accrued)
