"""StubMT5 - an in-memory imitation of the python MetaTrader5 bridge
surface the live layer touches (§9.6 tests; no terminal anywhere).

Default behavior is a perfect little exchange: order_send() executes
against an internal book and records history deals/orders exactly like a
real account would (IN/OUT deals with position_id, reason EXPERT,
comments carried). Failure scenarios are scripted by pushing canned
results (or callables) onto `send_script` - one per order_send call;
`None` entries make order_send return None with `last_error_code`."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

# mirror of mt5_broker's local enums
ACTION_DEAL = 1
ACTION_PENDING = 5
ACTION_SLTP = 6
ACTION_MODIFY = 7
ACTION_REMOVE = 8
TYPE_BUY = 0
TYPE_SELL = 1
TYPE_BUY_STOP = 4
TYPE_SELL_STOP = 5
DEAL_ENTRY_IN = 0
DEAL_ENTRY_OUT = 1
DEAL_REASON_EXPERT = 3
DEAL_REASON_SL = 4
DEAL_REASON_TP = 5
DEAL_REASON_SO = 6
ORDER_STATE_CANCELED = 2
ORDER_STATE_FILLED = 4

TICK_DTYPE = np.dtype([("time", "<i8"), ("bid", "<f8"), ("ask", "<f8"),
                       ("last", "<f8"), ("volume", "<u8"),
                       ("time_msc", "<i8"), ("flags", "<u4"),
                       ("volume_real", "<f8")])


def tick_array(rows):
    """rows: [(epoch_ms, bid, ask), ...] -> bridge-shaped structured array."""
    arr = np.zeros(len(rows), dtype=TICK_DTYPE)
    for i, (ms, bid, ask) in enumerate(rows):
        arr[i] = (ms // 1000, bid, ask, 0.0, 0, ms, 0, 0.0)
    return arr


class StubMT5:
    def __init__(self, *, symbol="EURUSD", login=111, currency="USD",
                 leverage=500, digits=4, point=0.0001, clock=None):
        self.symbol = symbol
        self.login = login
        self.currency = currency
        self.leverage = leverage
        self.digits = digits
        self.point = point
        self.clock = clock or (lambda: 1735732800.0)   # 2025-01-01 12:00 UTC

        self.connected = True
        self.term_trade_allowed = True
        self.acc_trade_allowed = True
        self.trade_expert = True
        self.margin_mode = 2                     # RETAIL_HEDGING
        self.trade_mode = 4                      # FULL
        self.visible = True
        self.filling_mode = 2                    # IOC advertised
        self.stops_level = 0
        self.freeze_level = 0
        self.balance = 10_000.0
        self.equity = 10_000.0
        self.margin = 0.0
        self.margin_free = 10_000.0
        self.margin_level = 0.0

        self.bid = 1.1000
        self.ask = 1.1002

        self.book_positions: dict[int, SimpleNamespace] = {}
        self.book_orders: dict[int, SimpleNamespace] = {}
        self.hist_orders: list[SimpleNamespace] = []
        self.hist_deals: list[SimpleNamespace] = []
        self.next_ticket = 1000
        self.next_deal = 5000

        self.send_script: list = []      # canned results / callables / None
        self.sent: list[dict] = []       # every request order_send received
        self.last_error_code = (1, "ok")
        self.tick_batches: list = []     # queued copy_ticks_from results

    # ------------------------------------------------------------- info ---

    def terminal_info(self):
        return SimpleNamespace(connected=self.connected,
                               trade_allowed=self.term_trade_allowed)

    def account_info(self):
        return SimpleNamespace(
            login=self.login, currency=self.currency, leverage=self.leverage,
            trade_allowed=self.acc_trade_allowed, trade_expert=self.trade_expert,
            margin_mode=self.margin_mode, balance=self.balance,
            equity=self.equity, margin=self.margin,
            margin_free=self.margin_free, margin_level=self.margin_level)

    def symbol_info(self, symbol):
        if symbol != self.symbol:
            return None
        return SimpleNamespace(
            digits=self.digits, point=self.point, trade_mode=self.trade_mode,
            visible=self.visible, filling_mode=self.filling_mode,
            trade_stops_level=self.stops_level, trade_freeze_level=self.freeze_level,
            volume_min=0.01, volume_step=0.01, volume_max=100.0,
            trade_contract_size=100_000.0)

    def symbol_info_tick(self, symbol):
        now = self.clock()
        return SimpleNamespace(bid=self.bid, ask=self.ask,
                               time=int(now), time_msc=int(now * 1000))

    def last_error(self):
        return self.last_error_code

    # ------------------------------------------------------------- book ---

    def _tkt(self):
        self.next_ticket += 1
        return self.next_ticket

    def add_position(self, *, ticket=None, magic=7, is_buy=True, lot=0.01,
                     price=None, tp=0.0, sl=0.0, comment="", t=None):
        ticket = ticket or self._tkt()
        t = self.clock() if t is None else t
        self.book_positions[ticket] = SimpleNamespace(
            ticket=ticket, magic=magic, symbol=self.symbol,
            type=TYPE_BUY if is_buy else TYPE_SELL, volume=lot,
            price_open=price if price is not None else self.ask,
            tp=tp, sl=sl, comment=comment, time=int(t), time_msc=int(t * 1000))
        return ticket

    def add_pending(self, *, ticket=None, magic=7, is_buy_stop=True, lot=0.01,
                    price=1.1050, tp=0.0, sl=0.0, comment="", t=None):
        ticket = ticket or self._tkt()
        t = self.clock() if t is None else t
        self.book_orders[ticket] = SimpleNamespace(
            ticket=ticket, magic=magic, symbol=self.symbol,
            type=TYPE_BUY_STOP if is_buy_stop else TYPE_SELL_STOP,
            volume_current=lot, volume_initial=lot, price_open=price,
            tp=tp, sl=sl, comment=comment, state=1,
            time_setup=int(t), time_setup_msc=int(t * 1000))
        return ticket

    def add_deal(self, *, position_id, entry, is_buy, lot, price,
                 reason=DEAL_REASON_EXPERT, comment="", t=None, magic=7):
        t = self.clock() if t is None else t
        self.next_deal += 1
        d = SimpleNamespace(
            ticket=self.next_deal, order=position_id, position_id=position_id,
            magic=magic, symbol=self.symbol,
            type=TYPE_BUY if is_buy else TYPE_SELL, entry=entry, volume=lot,
            price=price, reason=reason, comment=comment,
            time=int(t), time_msc=int(t * 1000))
        self.hist_deals.append(d)
        return d

    def close_position_server_side(self, ticket, price, reason):
        """Server closed a position (TP/SO/manual): drop from book, write
        the OUT deal - what reconciliation must then discover."""
        pos = self.book_positions.pop(ticket)
        self.add_deal(position_id=ticket, entry=DEAL_ENTRY_OUT,
                      is_buy=pos.type != TYPE_BUY, lot=pos.volume, price=price,
                      reason=reason, comment=pos.comment, magic=pos.magic)

    def fill_pending_server_side(self, ticket, price):
        o = self.book_orders.pop(ticket)
        o.state = ORDER_STATE_FILLED
        self.hist_orders.append(o)
        self.book_positions[ticket] = SimpleNamespace(
            ticket=ticket, magic=o.magic, symbol=o.symbol,
            type=TYPE_BUY if o.type == TYPE_BUY_STOP else TYPE_SELL,
            volume=o.volume_initial, price_open=price, tp=o.tp, sl=o.sl,
            comment=o.comment, time=int(self.clock()),
            time_msc=int(self.clock() * 1000))
        self.add_deal(position_id=ticket, entry=DEAL_ENTRY_IN,
                      is_buy=o.type == TYPE_BUY_STOP, lot=o.volume_initial,
                      price=price, comment=o.comment, magic=o.magic)

    def cancel_pending_server_side(self, ticket):
        o = self.book_orders.pop(ticket)
        o.state = ORDER_STATE_CANCELED
        self.hist_orders.append(o)

    # ------------------------------------------------------------ queries ---

    def positions_get(self, symbol=None, ticket=None):
        if ticket is not None:
            p = self.book_positions.get(ticket)
            return (p,) if p is not None else ()
        return tuple(p for p in self.book_positions.values()
                     if symbol in (None, p.symbol))

    def orders_get(self, symbol=None, ticket=None):
        if ticket is not None:
            o = self.book_orders.get(ticket)
            return (o,) if o is not None else ()
        return tuple(o for o in self.book_orders.values()
                     if symbol in (None, o.symbol))

    def history_orders_get(self, *args, ticket=None):
        if ticket is not None:
            return tuple(o for o in self.hist_orders if o.ticket == ticket)
        return tuple(self.hist_orders)

    def history_deals_get(self, *args, position=None):
        if position is not None:
            return tuple(d for d in self.hist_deals if d.position_id == position)
        return tuple(self.hist_deals)

    def copy_ticks_from(self, symbol, frm, count, flags):
        if not self.tick_batches:
            return tick_array([])
        return self.tick_batches.pop(0)

    # --------------------------------------------------------- order_send ---

    def _result(self, retcode, order=0, deal=0, price=0.0, volume=0.0, comment=""):
        return SimpleNamespace(retcode=retcode, order=order, deal=deal,
                               price=price, volume=volume, comment=comment)

    def order_send(self, req):
        self.sent.append(dict(req))
        if self.send_script:
            item = self.send_script.pop(0)
            if callable(item):
                return item(req)
            return item                      # canned result or None
        return self._default_execute(req)

    def _default_execute(self, req):
        action = req["action"]
        if action == ACTION_DEAL:
            if "position" in req:            # close
                ticket = req["position"]
                pos = self.book_positions.pop(ticket, None)
                if pos is None:
                    return self._result(10036)
                self.add_deal(position_id=ticket, entry=DEAL_ENTRY_OUT,
                              is_buy=req["type"] == TYPE_BUY, lot=pos.volume,
                              price=req["price"], comment=req.get("comment", ""),
                              magic=pos.magic)
                self.balance += 0.0          # PnL not modeled in the stub
                return self._result(10009, order=ticket, price=req["price"],
                                    volume=pos.volume)
            ticket = self._tkt()             # open
            self.book_positions[ticket] = SimpleNamespace(
                ticket=ticket, magic=req.get("magic", 0), symbol=req["symbol"],
                type=req["type"], volume=req["volume"], price_open=req["price"],
                tp=0.0, sl=0.0, comment=req.get("comment", ""),
                time=int(self.clock()), time_msc=int(self.clock() * 1000))
            self.add_deal(position_id=ticket, entry=DEAL_ENTRY_IN,
                          is_buy=req["type"] == TYPE_BUY, lot=req["volume"],
                          price=req["price"], comment=req.get("comment", ""),
                          magic=req.get("magic", 0))
            return self._result(10009, order=ticket, price=req["price"],
                                volume=req["volume"])
        if action == ACTION_PENDING:
            ticket = self._tkt()
            self.book_orders[ticket] = SimpleNamespace(
                ticket=ticket, magic=req.get("magic", 0), symbol=req["symbol"],
                type=req["type"], volume_current=req["volume"],
                volume_initial=req["volume"], price_open=req["price"],
                tp=req.get("tp", 0.0), sl=req.get("sl", 0.0),
                comment=req.get("comment", ""), state=1,
                time_setup=int(self.clock()),
                time_setup_msc=int(self.clock() * 1000))
            return self._result(10008, order=ticket, price=req["price"],
                                volume=req["volume"])
        if action == ACTION_MODIFY:
            o = self.book_orders.get(req["order"])
            if o is None:
                return self._result(10023)
            o.price_open = req["price"]
            o.tp = req.get("tp", o.tp)
            o.sl = req.get("sl", o.sl)
            return self._result(10009, order=o.ticket)
        if action == ACTION_REMOVE:
            o = self.book_orders.pop(req["order"], None)
            if o is None:
                return self._result(10023)
            o.state = ORDER_STATE_CANCELED
            self.hist_orders.append(o)
            return self._result(10009, order=req["order"])
        if action == ACTION_SLTP:
            pos = self.book_positions.get(req["position"])
            if pos is None:
                return self._result(10036)
            pos.tp = req.get("tp", 0.0)
            pos.sl = req.get("sl", 0.0)
            return self._result(10009, order=req["position"])
        raise AssertionError(f"stub got unknown action {action!r}")
