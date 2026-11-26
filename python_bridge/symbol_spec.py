# -*- coding: utf-8 -*-
"""SymbolSpec (task #19): the broker's own instrument parameters, fetched
once from mt5.symbol_info() and cached at tick_cache/<SYMBOL>/spec.json so
Linux workers (FARMNODE) and offline runs read the same numbers.

Why it exists: until 2026-07-09 the engine/costs carried BrokerR-EURUSD
constants (contract 100k, point 1e-5, swap -10/+2.85, commission 0.001%).
That silently breaks on any other instrument - XAUUSD alone has digits=2,
contract=100, swap -60/+19.

P&L UNIT (the subtle one): the engine's profit formula is
    delta_price * usd_per_unit_per_lot * lot
For pairs whose profit currency IS the account currency (USD here),
usd_per_unit_per_lot == trade_contract_size exactly - and we USE the
contract size verbatim so EURUSD/XAUUSD runs stay bit-identical to the
pre-SymbolSpec engine (tick_value/tick_size would introduce a 1-ulp
difference: 1.0/1e-5 != 1e5 in float64). For cross/JPY pairs the profit
currency differs and usd_per_unit_per_lot = tick_value/tick_size AT THE
SNAPSHOT MOMENT - a static approximation of what MT5 recomputes
continuously (v1.54 notes say the EA refreshes tickvalue hourly); GOOD
ENOUGH for research, and the spec stores its fetch timestamp so a
verification pass can judge staleness.

SWAP RATE CAVEAT: the tester was PROVEN to charge EURUSD short +2.85
while symbol_info reports +2.5 (solved from real cycles, 2026-07-09) -
for a new symbol, trust the spec as the starting point but re-solve the
rates from a real pass before bit-parity work (costs.py's decomposition
recipe)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

_TICK_CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tick_cache")

# T82 named schedules. A synthetic symbol (tests, spliced tapes, fixtures)
# has no broker to probe, so it must STATE its schedule instead of
# inheriting one - that is the whole point of the mandatory-sessions rule.
# These exist so such a caller is explicit and greppable; production symbols
# get theirs from scripts/probe_symbol_sessions.py, never from here.
_MON_FRI = (1, 2, 3, 4, 5)


def _weekday_sessions(open_min: int, close_min: int) -> dict:
    """Mon-Fri [open_min, close_min), weekend closed - MT5 day enum 0=Sun."""
    return {
        "trade": {str(d): ([[open_min, close_min]] if d in _MON_FRI else [])
                  for d in range(7)},
        "quote": {str(d): ([[open_min, close_min]] if d in _MON_FRI else [])
                  for d in range(7)},
    }


# 24/5: no closed windows at all inside a trading day. This is what most
# synthetic tapes assume implicitly; naming it makes the assumption visible.
SESSIONS_ALWAYS_OPEN = dict(server="synthetic", probed_at="constant",
                            **_weekday_sessions(0, 1440))
# The probed BrokerR-ECN FX schedule (trade 00:05-23:55), i.e. the closed
# windows [(0,5),(1435,1440)] that every anchored parity number was measured
# under. Fixtures that predate T82 want THIS, not always-open, or they
# silently change the behaviour they were written to pin.
SESSIONS_ROBOFOREX_FX = dict(server="BrokerR-ECN", probed_at="constant",
                             **_weekday_sessions(5, 1435))

# what the pre-SymbolSpec engine hardcoded; kept as the EURUSD fallback so
# nothing changes when the spec file is absent (e.g. old FARMNODE caches)
_EURUSD_FALLBACK = dict(
    symbol="EURUSD", digits=5, point=0.00001, contract_size=100000.0,
    volume_min=0.01, volume_step=0.01, volume_max=500.0,
    stops_level=0, freeze_level=0,
    swap_mode=1, swap_long=-10.0, swap_short=2.85, swap_rollover3days=3,
    tick_value=1.0, tick_size=0.00001, margin_hedged=50000.0,
    currency_base="EUR", currency_profit="USD", currency_margin="EUR",
    commission_percent_of_notional=0.001,
    fetched_at="hardcoded-fallback",
    # the historical constants above ARE this account's numbers (proven
    # cost decomposition 2026-07-08/09), so the broker identity is known
    # even for the pre-spec fallback
    broker="BrokerR Ltd",
    broker_server="BrokerR-ECN",
    # T82 (2026-08-13): sessions are MANDATORY, and the fallback carries the
    # PROBED BrokerR-ECN EURUSD schedule (session_probe.mq5 via a real
    # tester pass) so the determinism gate keeps running offline. Trade
    # 00:05-23:55 Mon-Fri == closed windows [(0,5),(1435,1440)] == exactly
    # the empirical FX windows the anchor 677.23/183 was re-anchored on.
    sessions=dict(
        server="BrokerR-ECN", probed_at="hardcoded-fallback",
        trade={"0": [], "1": [[5, 1435]], "2": [[5, 1435]], "3": [[5, 1435]],
               "4": [[5, 1435]], "5": [[5, 1435]], "6": []},
        quote={"0": [], "1": [[0, 1439]], "2": [[0, 1439]], "3": [[0, 1439]],
               "4": [[0, 1439]], "5": [[0, 1439]], "6": []},
    ),
)


class UnsupportedSwapMode(ValueError):
    """Своп символа считается не по пунктам, а движок умеет только пункты.

    Отдельный класс, а не голый ValueError, потому что вызывающий обязан иметь
    возможность отличить «этот символ нам не по зубам» от «конфиг битый»: у
    первого есть законный обход (считать без свопа), у второго нет.
    """


@dataclass
class SymbolSpec:
    symbol: str
    digits: int
    point: float
    contract_size: float
    volume_min: float
    volume_step: float
    volume_max: float
    stops_level: int
    freeze_level: int
    swap_mode: int
    swap_long: float
    swap_short: float
    swap_rollover3days: int
    tick_value: float
    tick_size: float
    currency_base: str
    currency_profit: str
    currency_margin: str
    # not part of symbol_info - broker's commission model, carried here so
    # one file describes the full cost surface (default = the proven
    # BrokerR-ECN 0.001% of notional per deal leg)
    commission_percent_of_notional: float = 0.001
    fetched_at: str = ""
    # who quoted these numbers - mt5.account_info() at fetch time; empty on
    # spec.json files cached before 2026-07-09 (re-run fetch-spec to fill)
    broker: str = ""
    broker_server: str = ""
    # SYMBOL_MARGIN_HEDGED: per-lot contract the hedged (overlapping
    # buy/sell) volume is margined at - feeds the engine's margin gate.
    # XAUUSD = 100 (full contract), EURUSD = 50000 (half). 0 = unknown
    # (pre-2026-07-09 spec.json) -> engine falls back to contract_size.
    margin_hedged: float = 0.0
    # T82 (2026-08-13, operator's order): the symbol's QUOTE/TRADE sessions
    # as probed from the tester itself (tools/session_probe/session_probe.mq5
    # via scripts/probe_symbol_sessions.py) - the schedule the tester
    # enforces when it answers [Market closed]. None = pre-T82 spec.json;
    # load() REFUSES to serve such a spec, because "no schedule" silently
    # meant "trade 24/5", and on XAUUSD that fantasy cost 11 624 rejected
    # operations on one calm quarter and a sign-flipped quarterly P&L.
    sessions: dict | None = None

    @property
    def pip_size(self) -> float:
        """The project's pip convention: 10 points on 3/5-digit symbols,
        1 point otherwise (layer_account::bit_multiplier semantics)."""
        return self.point * 10.0 if self.digits in (3, 5) else self.point

    @property
    def usd_per_unit_per_lot(self) -> float:
        """Profit per 1.0 price unit per 1.0 lot, in account currency.
        Exact contract size for USD-profit pairs (bit-parity with the
        pre-spec engine); tick_value/tick_size snapshot otherwise."""
        if self.currency_profit == "USD":
            return self.contract_size
        return self.tick_value / self.tick_size

    def broker_label(self) -> str:
        """Human-readable broker identity for run-catalog documents, e.g.
        "BrokerR Ltd (BrokerR-ECN)"; "" when the spec predates the
        broker fields (re-run fetch-spec to fill them)."""
        if not self.broker and not self.broker_server:
            return ""
        if self.broker_server and self.broker_server != self.broker:
            return f"{self.broker} ({self.broker_server})" if self.broker else self.broker_server
        return self.broker

    # Режимы свопа MT5 (SYMBOL_SWAP_MODE_*). Движок считает РОВНО ОДИН - по
    # пунктам; всё остальное он посчитал бы той же формулой и получил
    # правдоподобное, но бессмысленное число.
    SWAP_MODE_DISABLED = 0
    SWAP_MODE_POINTS = 1
    _SWAP_MODE_NAMES = {
        0: "свопов нет (DISABLED)",
        1: "по пунктам (POINTS)",
        2: "в валюте символа (CURRENCY_SYMBOL)",
        3: "в валюте маржи (CURRENCY_MARGIN)",
        4: "в валюте депозита (CURRENCY_DEPOSIT)",
        5: "процент годовых от текущей цены (INTEREST_CURRENT)",
        6: "процент годовых от цены открытия (INTEREST_OPEN)",
        7: "перезакрытие по текущей цене (REOPEN_CURRENT)",
        8: "перезакрытие по bid (REOPEN_BID)",
    }

    def swap_settings(self):
        """Единственная воронка из спецификации символа в модель издержек.

        ОТКАЗЫВАЕТ НА ЧУЖОМ РЕЖИМЕ (T-023, 18.08.2026). До этой правки поле
        `swap_mode` читалось из спеки, клалось в карточку, ехало дальше - и НЕ
        УЧАСТВОВАЛО НИ В ОДНОМ РАСЧЁТЕ: `costs.swap_usd` безусловно считает по
        формуле ПУНКТОВ. Для FX это верно (режим 1), поэтому дефект был
        невидим: перепись 16.08 нашла 59 спек в кэше, и у ВСЕХ режим 1.
        У CFD на индексы, нефть и акции режим обычно процентный, и подстановка
        процента в формулу пунктов даёт правдоподобное, но бессмысленное число
        - молча, в графе издержек, где его никто не перепроверяет.

        Тот же почерк, что stops_level=0 у EURUSD, прятавший отказы брокера до
        GBPJPY: эталонный символ дефекта не видит.

        РЕЖИМ 0 - ТОЖЕ ОТКАЗ, и это осознанно. «Свопов нет» и «свопы по
        пунктам» - разные миры, а спека с режимом 0 и ненулевыми swap_long/
        swap_short внутренне противоречива. Молча вернуть по ней нули значило
        бы принять непроверенное утверждение о брокере - ровно тот класс, что
        стоящее правило проекта запрещает («никаких неподтверждённых
        допущений о том, чего брокер не делает»).
        """
        from .engine.costs import SwapSettings
        mode = getattr(self, "swap_mode", None)
        if mode != self.SWAP_MODE_POINTS:
            human = self._SWAP_MODE_NAMES.get(mode, f"неизвестный ({mode!r})")
            raise UnsupportedSwapMode(
                f"{self.symbol}: swap_mode={mode!r} - {human}. Движок считает "
                f"своп ТОЛЬКО по пунктам (режим {self.SWAP_MODE_POINTS}), и "
                f"подставить сюда что-то другое значит получить правдоподобное "
                f"бессмысленное число в издержках. Пока процентная ветка не "
                f"реализована и не сверена с реальным проходом MT5, прогон по "
                f"этому символу НЕДОСТОВЕРЕН - см. ENGINE_PARITY.md, "
                f"раздел 8.5, и задачу T-023.")
        return SwapSettings(long_points_per_day=self.swap_long,
                            short_points_per_day=self.swap_short)

    def commission_settings(self):
        from .engine.costs import CommissionSettings
        return CommissionSettings(percent_of_notional=self.commission_percent_of_notional)


def _spec_path(symbol: str) -> str:
    return os.path.join(_TICK_CACHE_DIR, symbol, "spec.json")


def fetch_from_broker(symbol: str) -> SymbolSpec:
    """Live mt5.symbol_info() -> SymbolSpec + cache write. Requires an
    open mt5_feed connection (mt5_feed.connect())."""
    import MetaTrader5 as mt5
    mt5.symbol_select(symbol, True)
    s = mt5.symbol_info(symbol)
    if s is None:
        raise RuntimeError(f"symbol_info({symbol}) returned None - unknown symbol? (scripts/symbols.py list)")
    account = mt5.account_info()
    spec = SymbolSpec(
        symbol=s.name, digits=s.digits, point=s.point, contract_size=s.trade_contract_size,
        volume_min=s.volume_min, volume_step=s.volume_step, volume_max=s.volume_max,
        stops_level=s.trade_stops_level, freeze_level=s.trade_freeze_level,
        swap_mode=s.swap_mode, swap_long=s.swap_long, swap_short=s.swap_short,
        swap_rollover3days=s.swap_rollover3days,
        tick_value=s.trade_tick_value, tick_size=s.trade_tick_size,
        currency_base=s.currency_base, currency_profit=s.currency_profit,
        currency_margin=s.currency_margin,
        fetched_at=datetime.now(timezone.utc).isoformat(),
        broker=account.company if account else "",
        broker_server=account.server if account else "",
        margin_hedged=s.margin_hedged,
    )
    path = _spec_path(symbol)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(asdict(spec), f, indent=1)
    os.replace(tmp, path)
    return spec


def trade_closed_windows(spec: "SymbolSpec") -> list[tuple[int, int]]:
    """Daily TRADE-session-closed windows, [start_minute, end_minute) of
    server time, during which the tester REJECTS order operations with
    [Market closed] even though quote ticks can already be flowing.

    Task #107 (2026-07-19): established EMPIRICALLY from real agent logs,
    not from a sessions API (the MetaTrader5 python package exposes no
    SymbolInfoSessionTrade equivalent):
    - XAUUSD: 432x `failed market buy ... [Market closed]` between
      01:01:00 and 01:04:58 (scripts/_diag_xau6_agentlog.log) - quotes
      resume ~01:00 after the metal's overnight break, trading at 01:05.
      Until this was modeled, python OPENED orders in [01:00, 01:05) that
      the real tester rejects on every tick.
    - FX (every currency pair): `failed modify ... [Market closed]`
      clusters between 00:01:31 and 00:04:55 across EVERY saved EURUSD
      verification log - FX trading closes [00:00, 00:05) daily.

    WIDENED 2026-07-24 (core #108 UPDATE 42), from a rejection census over
    the YEAR_VERIFY agent logs:
    - FX ALSO closes the EVENING edge [23:55, 24:00): CHFJPY_s4's tester
      rejected `failed market buy ... [Market closed]` at exactly 23:55:00
      on four dates - python opened there, and one such unrejected order
      was held for EIGHT MONTHS (exposure distortion, not just profit).
      EURUSD logs show no ticks in that window, so the wider window is a
      no-op where quotes genuinely stop.
    - metals' overnight break is far wider than the old (60, 65): XAUUSD_s1
      alone holds 7457 `failed market ... [Market closed]` between 00:20
      and 01:04 - quote ticks flow through much of the break while trading
      stays closed until 01:05. Window is now the full [00:00, 01:05).
    Weekend/Friday-close edges still need no modeling: no quote ticks
    exist then, so a tick-driven engine can't act anyway.

    T82 (2026-08-13, operator's order): windows are now built from the
    symbol's PROBED trade sessions (spec.sessions, session_probe.mq5 via a
    real tester pass) instead of the per-asset-class hardcode above. The
    probe CONFIRMED the empirical windows to the minute on both classes
    (XAUUSD trade 01:05-23:55 == closed (0,65)+(1435,1440); EURUSD trade
    00:05-23:55 == closed (0,5)+(1435,1440)), so every anchored parity
    number is unchanged - what changed is that a symbol WITHOUT a probed
    schedule now refuses instead of silently inheriting the FX guess.

    The engine's window model is minute-of-day WITHOUT a weekday axis, and
    that stays honest only while every trading day shares one schedule
    (true for this broker: Mon-Fri identical, Sat/Sun tickless). A symbol
    whose trading days DIFFER refuses loudly here - modeling it wrong
    silently is exactly the class this task exists to kill."""
    if spec.sessions is None:
        raise RuntimeError(
            f"{spec.symbol}: spec.json has no trade sessions (pre-T82 spec) - "
            f"run `python -X utf8 scripts/probe_symbol_sessions.py "
            f"{spec.symbol}` on the MT5 box first; the engine no longer "
            f"guesses a schedule")
    trade = spec.sessions.get("trade") or {}
    day_patterns = {}
    for day, sess in trade.items():
        if sess:
            day_patterns[str(day)] = tuple(tuple(int(x) for x in pair) for pair in sess)
    if not day_patterns:
        raise RuntimeError(f"{spec.symbol}: probed sessions contain no trading "
                           f"days at all - refusing to simulate a dead symbol")
    unique = set(day_patterns.values())
    if len(unique) > 1:
        raise RuntimeError(
            f"{spec.symbol}: trade sessions differ between weekdays "
            f"({day_patterns}) - the engine's minute-of-day window model "
            f"cannot represent this; extend tick_core's session gate before "
            f"running this symbol")
    opens = sorted(unique.pop())
    closed: list[tuple[int, int]] = []
    cursor = 0
    for a, b in opens:
        if a > cursor:
            closed.append((cursor, a))
        cursor = max(cursor, b)
    if cursor < 1440:
        closed.append((cursor, 1440))
    return closed


def load(symbol: str, allow_fetch: bool = False) -> SymbolSpec:
    """Cached spec; EURUSD falls back to the historical hardcoded values
    when no spec file exists (bit-parity with every pre-spec run).
    allow_fetch=True goes to the broker on a cache miss (needs MT5)."""
    path = _spec_path(symbol)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        spec = SymbolSpec(**data)
        # T82 MANDATORY-SESSIONS GATE (operator's order 13.08.2026): a spec
        # without a probed trade schedule is refused, not defaulted. The
        # old path silently handed every symbol the FX windows guess; on
        # gold the guess happened to be right for OPENS but the engine
        # still filled CLOSES in the break - "no spec -> no run" is the
        # only shape of this rule that cannot rot silently.
        if spec.sessions is None:
            raise RuntimeError(
                f"{symbol}: spec.json predates T82 and carries no trade "
                f"sessions - run `python -X utf8 scripts/"
                f"probe_symbol_sessions.py {symbol}` on the MT5 box, then "
                f"re-run. The engine refuses to guess a trading schedule.")
        if spec.stops_level or spec.freeze_level:
            # task #107 fail-loud boundary: every rejection-model claim in
            # ENGINE_PARITY was verified on symbols with stops_level ==
            # freeze_level == 0 (a 28-symbol census of this broker found no
            # exception). A nonzero-level symbol enters a regime where the
            # tester can reject PLACEMENTS by distance - unmodeled and
            # unverified. Warn loudly instead of silently simulating.
            print(f"[symbol_spec] WARNING: {symbol} has stops_level="
                  f"{spec.stops_level}/freeze_level={spec.freeze_level} - "
                  f"distance-based broker rejections are NOT modeled or "
                  f"verified for this regime (ENGINE_PARITY task #107); "
                  f"treat python results as unverified for this symbol",
                  flush=True)
        return spec
    if symbol == "EURUSD":
        return SymbolSpec(**_EURUSD_FALLBACK)
    if allow_fetch:
        return fetch_from_broker(symbol)
    raise FileNotFoundError(
        f"no cached spec for {symbol} ({path}); run "
        f"`python scripts/symbols.py fetch-spec {symbol}` on the MT5 box first"
    )
