"""Data model for one side's (buy XOR sell) open orders and completed
cycles - mirrors logic/framework/layer/layer_order/order.mqh's fields to the
extent the engine actually needs them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class Order:
    lvl: int
    open_price: float
    lot: float
    open_time: object  # pandas Timestamp or epoch, whatever the caller's bars use
    # Set only on an order born from a BEYOND-the-TP-line pending stop
    # (calc_take_profit::get_set_tp_if's "fuse" bracket): the terminal
    # closes it on its own at one of these prices, independently of the
    # basket TP. None on every ordinarily-opened order.
    fuse_tp: float | None = None
    fuse_sl: float | None = None
    # contract_size in effect at the moment THIS order opened (portfolio.py's
    # ConversionFeed remarks engine.contract_size continuously as the cross
    # rate moves - a single-symbol run's contract_size never changes, so this
    # equals engine.contract_size for the order's whole life there). The
    # entry-deal commission is a real broker charge locked in at open time -
    # it must use this snapshot, not whatever engine.contract_size drifts to
    # later (see ENGINE_PARITY.md §8.3). None only for orders built before
    # this field existed (pre-2026-07-16 checkpoints unpickled without it).
    open_contract_size: float | None = None
    # Broker position ticket - set ONLY by the live layer (LiveTickGridEngine,
    # docs/LIVE_CORE_CONTRACT.md); always None in backtests. Identity key for
    # reconciliation - never rely on broker comments (they get overwritten).
    ticket: int | None = None


@dataclass
class PendingStop:
    """One rung of an op_stop gap ladder - a real BUY_STOP/SELL_STOP living
    in the market (logic_handler.mqh case op_stop + generate_list_order_for_
    open), NOT an instantly-filled theoretical level. lvl continues the grid
    numbering (the EA's layer_order sort reassigns lvl by price depth - our
    construction order matches it). tp/sl mirror what get_set_tp_if puts on
    the pending: before the basket-TP line -> the basket TP itself (carried
    onto the order if it fills); beyond the line -> the tight "fuse" bracket
    at +-min_distance around the rung's own price."""
    lvl: int
    price: float
    lot: float
    tp: float | None = None
    sl: float | None = None
    beyond_tp_line: bool = False
    # Broker order ticket - live layer only (see Order.ticket).
    ticket: int | None = None


@dataclass
class GridCycleResult:
    """Field names deliberately match bridge_grid_stats.mqh's JSONL schema
    (direction/levels/open_time/close_time/lifetime_hours/profit/closed) so
    the same analyze_grid_stats.py-style tooling can process either source."""
    direction: int          # 1 = buy, -1 = sell
    levels: int
    open_time: object
    close_time: Optional[object]
    lifetime_hours: float
    profit: float
    closed: bool
    # Ядро-5 (телеметрия, PLAN_CORE §6): почему цикл закрылся - tp /
    # ct_noloss / daily / guard_close_all / bite / stop_out / end_of_test;
    # None у открытого снапшота и у легаси-карточек (до 2026-07-10).
    # Чистая метка: на торговые решения не влияет.
    close_reason: Optional[str] = None
    # T-172: СУММА ЛОТ-СЕКУНД по ордерам корзины (lot * seconds_held).
    # Заведено 30.08 потому, что главная статья издержек на золоте - СВОП,
    # а он платится за лот-ночи, а не за оборот: buy-only платит -60 за лот
    # в ночь, sell получает +19 (T-167). Измерить это было НЕЧЕМ - запись
    # корзины не несла ни лота, ни времени ордера, и T-169 пришлось судить
    # версию "дроссель уменьшает лот-ночи" заменителями.
    # Агрегат, а не список: одного числа хватает и для свопа, и для T-169,
    # а cycles уже крупнейшая часть карточки. None у легаси-карточек.
    # Чистая телеметрия: на торговые решения не влияет.
    lot_seconds: Optional[float] = None
    # T-465 (2026-09-27): the same money as `profit`, but every DEAL priced at
    # its own USD contract - exit gross and exit commission at the close
    # deal's rate, each entry commission at its entry deal's rate, swap as the
    # engine already prices it (per rollover), costs rounded to cents after
    # conversion as the broker books them. Filled ONLY when the engine has
    # _deal_rate_at wired (the --interleaved --conversion-mode fast worker
    # path); None everywhere else, so every other path is untouched.
    # portfolio.reconvert_cycles_fast adopts it as `profit`. Not written into
    # the card (cycle_to_dict): after the adoption `profit` IS this number.
    profit_deal: Optional[float] = None


def cycle_to_dict(cycle: GridCycleResult) -> dict:
    """JSON-safe dict for one cycle - open_time/close_time are usually
    numpy.datetime64 (or None), not natively JSON-serializable, so this
    stringifies them (same str(...) convention already used for
    stop_out.StopOutBreach.time - see loadtest/supervisor_worker.py) rather
    than adding a custom JSON encoder. Same field set/order as
    bridge_grid_stats.mqh's own JSONL rows (see GridCycleResult's
    docstring) - a RunCatalog document's stored "cycles" list is meant to
    be readable by analyze_grid_stats.py-style tooling without translation."""
    return {
        "direction": cycle.direction,
        "levels": cycle.levels,
        "open_time": str(cycle.open_time),
        "close_time": str(cycle.close_time) if cycle.close_time is not None else None,
        "lifetime_hours": cycle.lifetime_hours,
        "profit": cycle.profit,
        "closed": cycle.closed,
        "close_reason": cycle.close_reason,
        "lot_seconds": cycle.lot_seconds,
    }
