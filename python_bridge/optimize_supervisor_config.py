"""Searches for a good per-symbol SupervisorConfig using the exact same
backtest pipeline built for manual testing (precompute_backtest_overrides +
bridge_replay), driven by optuna instead of a human picking one config by
hand.

Each trial: sample a candidate SupervisorConfig -> precompute a replay
schedule for it -> ask an already-running, already-logged-in MT5 instance to
run ONE deterministic Strategy Tester pass with SupervisorReplayEnabled
pointed at that schedule -> read back the recovery factor bridge_result.mqh
wrote via OnTester(). Sequential by construction (one Tester pass at a time),
so there's no need to touch MT5's own optimization engine or its
undocumented .opt cache format at all.

ARCHITECTURE — persistent terminal, no relaunch: earlier versions of this
script launched terminal64.exe fresh for every trial (once per ~30-50s),
which forces a full network re-authentication handshake each time. Under
rapid repeated logins that occasionally made the broker fall back to an
interactive password prompt - a hang no amount of client-side retry logic
can fully paper over, since the challenge is server-side. The fix: log in to
an isolated (non-live!) MT5 instance ONCE, keep it running, and drive its
already-open Strategy Tester panel via tools/tester_control (an EA built on
the user's MTtester.mqh WinAPI-automation library) instead of restarting the
process. This script's only job per trial is to write a command file
(schema below) and poll for the result file tester_control's target EA
already produces via OnTester() - no process launch, no login, ever again
after the one-time bootstrap.

Command file (Common\\Files\\setka_tester_command.json), written here,
consumed by tools/tester_control/tester_control.mq5:
    {"seq": <int>, "settings": "<full [Tester]/[TesterInputs] text blob>"}
"settings" deliberately excludes [Common] (login) and ShutdownTerminal/
Report (only meaningful for a fresh terminal64.exe launch) - it's exactly
the text MTTESTER::SetSettings2() pastes into the already-open Settings tab.

One-time setup this script assumes is already done (see tools/tester_control
and the project's own notes): an isolated portable MT5 instance is running,
logged in, has tester_control attached to a chart with DLL imports allowed,
and the Strategy Tester panel is open.

Usage:
    python -m python_bridge.optimize_supervisor_config EURUSD 2024-01-01 2025-01-01 --trials 30
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta

import optuna

from . import mt5_feed
from .config import (
    TUNABLE_FIELDS,
    SupervisorConfig,
    candle_filter_tester_inputs,
    global_tester_inputs,
    per_side_tester_inputs,
)
from .margin_check import NATIVE_MAX_OPEN_ORDERS, check_both_sides
from .precompute_backtest_overrides import precompute
from .search_space import DEFAULT_ACTIVE_FIELDS, suggest_config
from .write_command import common_files_dir

RESULT_FILE_NAME = "setka_tester_result.json"
COMMAND_FILE_NAME = "setka_tester_command.json"


def _build_settings_blob(
    ea_name: str,
    symbol: str,
    timeframe: str,
    date_from: datetime,
    date_to: datetime,
    replay_file_name: str,
    deposit: float,
    currency: str,
    leverage: int,
    model: int,
    max_spread: int,
    final_grid_date: str,
    stop_trade_by_drawdown_percent: int,
    no1_order_by_drawdown_percent: int,
    close_all_orders_by_drawdown_percent: float,
    raw_tester_inputs: str | None = None,
    per_side_inputs: dict | None = None,
    max_open_orders: tuple[int, int] = (NATIVE_MAX_OPEN_ORDERS, NATIVE_MAX_OPEN_ORDERS),
    global_inputs: dict | None = None,
) -> str:
    # per_side_inputs (PLAN_CORE §3 + 2026-07-11 expansion): {"S_Name": val,
    # "B_Name": val, ...} - config.per_side_tester_inputs(cfg), REAL distinct
    # values per side (only emitted when a side's value differs from the
    # shipped default, so an untouched config's blob stays byte-identical to
    # every pre-expansion run). Before 2026-07-11 this was one shared dict
    # duplicated onto both S_/B_ - buy and sell can differ now.
    # max_open_orders: (buy, sell) - unlike everything else here, ALWAYS sent
    # explicitly (not diff-based) as a safety belt: the already-open Tester
    # Settings tab this project drives can otherwise carry stale MaxOpenOrders
    # from a PRIOR pass.
    # global_inputs (2026-07-11): {**config.candle_filter_tester_inputs(cfg),
    # **config.global_tester_inputs(cfg)} - gap_control/vol_candle/
    # take_profit_control_noloss_fixpips/close-all-daily/IntraDay windows/
    # AccountGuards, plus the candle filter cluster (always explicit, same
    # safety-belt reasoning as max_open_orders - see that function's
    # docstring). One shared value for both sides, matching the real EA
    # (see the module-level per-side/global split note above CFG's
    # docstring in config.py).
    # raw_tester_inputs (task #10, .set verification): a verbatim
    # [TesterInputs] body - REPLACES the whole standard override block so a
    # real .set file's inputs run exactly as saved (no supervisor replay,
    # no neutralized candle filter). The [Tester] section (dates, deposit,
    # leverage, model) still comes from the arguments.
    if raw_tester_inputs is not None:
        return (
            "[Tester]\n"
            f"Expert={ea_name}\n"
            f"Symbol={symbol}\n"
            f"Period={timeframe}\n"
            f"Model={model}\n"
            "Optimization=0\n"
            f"FromDate={date_from.strftime('%Y.%m.%d')}\n"
            f"ToDate={date_to.strftime('%Y.%m.%d')}\n"
            "ForwardMode=0\n"
            f"Deposit={deposit}\n"
            f"Currency={currency}\n"
            f"Leverage={leverage}\n"
            "Visual=0\n"
            "\n"
            "[TesterInputs]\n"
            f"{raw_tester_inputs}\n"
        )
    # MaxSpread/CandlesToOpen1Order_MinPips/FinalGridDate are native EA inputs,
    # nothing to do with the supervisor - but their shipped defaults (5, 4,
    # 2020.12.30) silently zero out every single trade in the tester (a stale
    # spread assumption, a candle-size gate, and an expiry date that has
    # already passed). Overridden here so a trial's recovery_factor actually
    # reflects the sampled SupervisorConfig instead of "nothing ever trades".
    #
    # Model defaults to 4 ("every tick based on real ticks") - per the
    # original author's own guidance, Setka is tick-sensitive grid/martingale
    # logic and anything else (0=generic "every tick", which can still
    # synthesize ticks from OHLC even when real tick data exists; 1/2=OHLC-
    # synthesized intrabar paths) can misrepresent which grid level actually
    # got touched first. Requires real tick history in the target terminal's
    # bases\\<server>\\ticks\\<symbol> folder - falls back to synthetic ticks
    # only for gaps where real data isn't available.
    #
    # StopTrade_ByDrawdownPercent/No1Order_ByDrawdownPercent/
    # CloseAllOrders_ByDrawdownPercent all default to 0 (disabled) natively.
    # Found 2026-07-05, comparing the EA author's own real .set files
    # (Desktop\Setka и настройки\...\Сэты_старик мультиторги), that the
    # author's real configs leave mult_stop/max_lot UNCAPPED and set these
    # instead - but per the user's own correction, that's a MULTI-PAIR
    # capital-sharing safeguard ("мультиторги"), protecting the shared
    # deposit across several simultaneous symbols, not a property of the
    # strategy itself. Our single-symbol lab research explicitly does NOT
    # want it live-rescuing a dangerous config mid-Tester-pass - that would
    # mask the config's true unconstrained risk profile from margin_check.py
    # and from recovery_factor, defeating the point of calibrating against
    # it. Left here as real, wired parameters (default 0/off) rather than
    # removed, in case a future multi-symbol validation genuinely needs them.
    # РАЗРЕШЕНИЕ КОЛЛИЗИИ ЗДЕСЬ, а не у вызывающего (T-071): пять охранных
    # входов пишет и жёсткий блок ниже, и config._GUARD_EA_INPUTS через
    # global_inputs. Значение КОНФИГА побеждает - аргументы этой функции по
    # умолчанию нули, то есть «не трогать», а конфиг говорит осознанно.
    _global = dict(global_inputs or {})
    if "StopTrade_ByDrawdownPercent" in _global:
        stop_trade_by_drawdown_percent = _global.pop("StopTrade_ByDrawdownPercent")
    if "No1Order_ByDrawdownPercent" in _global:
        no1_order_by_drawdown_percent = _global.pop("No1Order_ByDrawdownPercent")
    if "CloseAllOrders_ByDrawdownPercent" in _global:
        close_all_orders_by_drawdown_percent = _global.pop("CloseAllOrders_ByDrawdownPercent")
    _off_stop = _global.pop("StopTrade_ByDrawdownPercent_Off",
                            max(float(stop_trade_by_drawdown_percent) - 3, 0))
    _off_no1 = _global.pop("No1Order_ByDrawdownPercent_Off",
                           max(float(no1_order_by_drawdown_percent) - 5, 0))

    blob = (
        "[Tester]\n"
        f"Expert={ea_name}\n"
        f"Symbol={symbol}\n"
        f"Period={timeframe}\n"
        f"Model={model}\n"
        "Optimization=0\n"
        f"FromDate={date_from.strftime('%Y.%m.%d')}\n"
        f"ToDate={date_to.strftime('%Y.%m.%d')}\n"
        "ForwardMode=0\n"
        f"Deposit={deposit}\n"
        f"Currency={currency}\n"
        f"Leverage={leverage}\n"
        "Visual=0\n"
        "\n"
        "[TesterInputs]\n"
        # ALWAYS explicit, never diff-based - a real 2026-07-11 incident:
        # the already-open Tester Settings tab had ReflectSellSettingsToBuy
        # =true left over from an EARLIER, unrelated .set-file test. With
        # it silently inherited, the BUY side just mirrored S_* the whole
        # pass, defeating buy/sell independence entirely without any error
        # - not even a wrong number, a wrong EXPERIMENT. This project's
        # SupervisorConfig-driven passes are ALWAYS independent per side by
        # design (see per_side_tester_inputs/config.py's module docstring),
        # so this is never anything but false here.
        "ReflectSellSettingsToBuy=false\n"
        "SupervisorReplayEnabled=true\n"
        f"SupervisorReplayFileName={replay_file_name}\n"
        f"MaxSpread={max_spread}\n"
        # The first-order candle filter cluster (CandlesToOpen1Order and its
        # 4 siblings) is now driven by config.candle_filter_tester_inputs(cfg)
        # via global_inputs below - ALWAYS emitted explicitly by that
        # function (not diff-based), same "0 lab default != EA's shipped 3"
        # safety-belt reasoning that made this unconditional in the first
        # place (found 2026-07-07: the EA ships the filter ON - 3 M1
        # candles, ReversSignal=true, MaxPips=20 - and silently delays/
        # blocks first orders while the Python engine ran filterless; the
        # SIGN of f0dca765's 8-month profit flipped because of it). Before
        # 2026-07-11 this line hardcoded CandlesToOpen1Order=0 unconditionally
        # (only MinPips came from a caller arg); now the whole cluster is
        # genuinely tunable and gets its real per-trial value here, still
        # defaulting to the same "off" the lab has used since 2026-07-07
        # whenever a trial doesn't touch it.
        f"FinalGridDate={final_grid_date}\n"
        # Explicit, enforced hard cap on grid depth - not left to whatever
        # the native shipped default happens to be (the author's own real
        # .set files vary this 15-20 across pairs). With the drawdown
        # circuit breaker off for our single-symbol lab context (see above),
        # this is now the ONLY thing bounding worst-case exposure alongside
        # margin_check.py's own pre-flight estimate, which already assumes
        # this exact same NATIVE_MAX_OPEN_ORDERS value - keeping them
        # explicitly in sync here rather than trusting them to silently agree.
        f"B_MaxOpenOrders={max_open_orders[0]}\n"
        f"S_MaxOpenOrders={max_open_orders[1]}\n"
        f"StopTrade_ByDrawdownPercent={stop_trade_by_drawdown_percent}\n"
        f"StopTrade_ByDrawdownPercent_Off={max(stop_trade_by_drawdown_percent - 3, 0)}\n"
        f"No1Order_ByDrawdownPercent={no1_order_by_drawdown_percent}\n"
        f"No1Order_ByDrawdownPercent_Off={max(no1_order_by_drawdown_percent - 5, 0)}\n"
        f"CloseAllOrders_ByDrawdownPercent={close_all_orders_by_drawdown_percent}\n"
        # native validation requires !StopTrade || (StopTrade && (Percent>0
        # || Money>0)) - hardcoding this true unconditionally (matching the
        # author's .set files, where the percent WAS nonzero) breaks
        # defines_validate() the moment the percent is 0 (our lab default
        # now that the drawdown breaker itself defaults off - see above),
        # causing every single pass to fail OnInit and silently run to
        # completion with zero trades instead of erroring loudly. Found
        # 2026-07-05 from the terminal's own "Неправильно задан один или
        # несколько параметров" log line, not guessed.
        f"CloseAllOrders_ByDrawdown_StopTrade={'true' if close_all_orders_by_drawdown_percent > 0 else 'false'}\n"
        + "".join(f"{name}={value}\n" for name, value in (per_side_inputs or {}).items())
        + "".join(f"{name}={value}\n" for name, value in _global.items())
    )
    _assert_no_duplicate_inputs(blob)
    return blob


#: Пять охранных входов, которые пишет и жёсткий блок выше (из аргументов этой
#: функции), и config._GUARD_EA_INPUTS (из полей конфига). Значение КОНФИГА
#: побеждает: аргументы существуют как отдельный мульти-парный механизм и по
#: умолчанию равны нулю, то есть «не трогать», а конфиг говорит осознанно.
_GUARD_COLLISIONS = (
    "StopTrade_ByDrawdownPercent",
    "StopTrade_ByDrawdownPercent_Off",
    "No1Order_ByDrawdownPercent",
    "No1Order_ByDrawdownPercent_Off",
    "CloseAllOrders_ByDrawdownPercent",
)


def _assert_no_duplicate_inputs(blob: str) -> None:
    """В [TesterInputs] один ключ - одна строка (T-071, 2026-08-15).

    Измерено на настоящем блобе: со взведёнными гардами тело несло
    `StopTrade_ByDrawdownPercent=0` И `StopTrade_ByDrawdownPercent=40.0`, и
    так же для трёх соседей.

    КТО ПОБЕЖДАЛ - ТЕПЕРЬ ИЗМЕРЕНО, а не оставлено вопросом (15.08, отдельный
    проход XAUUSD с дословным блоком `MaxSpread=50\\nMaxSpread=7`): панель
    берёт ПОСЛЕДНЕЕ вхождение. Лог агента, обе строки подряд:
        Tester                    MaxSpread=7
        release5 (XAUUSD,H1) ...  [Инфо] - MaxSpread = 7
    global_inputs дописывается в блоб последним, значит в прошлых проходах
    побеждало значение КОНФИГА, а не нулевой аргумент. Два следствия, и оба
    стоит знать: исторические сверки со взведёнными гардами шли с гардом
    ВКЛЮЧЁННЫМ (их числа не надо пересуживать), и разрешение коллизии ниже
    выбирает того же победителя - то есть чинит неоднозначность, не меняя
    поведения.

    ОДНО ПОВЕДЕНИЕ ВСЁ ЖЕ МЕНЯЕТСЯ, и оно было настоящим дефектом:
    CloseAllOrders_ByDrawdown_StopTrade не задваивался - он ОДИН и считался от
    аргумента, поэтому уезжал false, пока соседняя строка задавала порог 60%.
    Теперь считается от разрешённого значения и уезжает true.

    Дедупликация существовала, но у ОДНОГО вызывающего из четырёх (см.
    run_one_verification ниже, где три ключа выбрасываются руками) и без
    _Off-пары. verify_catalog_run её не делал вовсе. Отсюда та же развязка,
    что у сторожа карточек: разрешать коллизию в УЗЛЕ, где собирается блоб, а
    не требовать памяти от каждого писателя - и добавить утверждение, чтобы
    класс не вернулся третьим путём.
    """
    body = blob.split("[TesterInputs]", 1)[-1]
    keys = [ln.split("=", 1)[0] for ln in body.splitlines() if "=" in ln]
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    if dupes:
        raise ValueError(
            f"[TesterInputs] несёт задвоенные ключи: {dupes}. Какое значение "
            f"возьмёт панель тестера - непроверенное поведение, и проход по "
            f"такому блобу недостоверен.")


_MT5_LOG_DIR = r"<MT5_TESTER_HOME>\MQL5\Logs"


def _mql5_log_contains(needle: str, since: float | None = None) -> bool:
    """Ищет подстроку в сегодняшнем журнале экспертов терминала (UTF-16).
    Единственный честный ACK от tester_control: он НЕ удаляет файл команды
    (трекает _last_seq в памяти), так что существование command.json ничего
    не говорит - принятие видно только по строке 'applying seq=N'.

    since: a time.time()-style timestamp - when given, only a log line
    whose OWN HH:MM:SS.mmm timestamp falls AT OR AFTER `since` counts as a
    match. Without this, a needle containing a `seq=` value reused earlier
    the SAME day (a caller retrying with a fixed/hardcoded seq, or two
    unrelated passes that happen to collide) false-positives on that OLD
    line - run_backtest_pass would then believe THIS call's command was
    accepted and skip straight to polling for a result that no live pass
    is actually producing, hanging until timeout_sec (found 2026-07-16,
    task #61's probe script: a hardcoded seq=999001 across 3 terminal
    relaunches kept matching its own hours-old first acceptance).
    Known limitation: the log line's bare time-of-day is combined with
    TODAY's date (matching which log FILE gets opened), so this assumes
    the whole wait happens within one calendar day - true for every real
    caller (a single pass's accept-wait is capped at 180s)."""
    path = os.path.join(_MT5_LOG_DIR, datetime.now().strftime("%Y%m%d") + ".log")
    if not os.path.exists(path):
        return False
    try:
        with open(path, encoding="utf-16", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return False
    if since is None:
        return any(needle in line for line in lines)
    today = datetime.now().date()
    since_dt = datetime.fromtimestamp(since)
    for line in lines:
        if needle not in line:
            continue
        fields = line.split("\t")
        if len(fields) < 3:
            continue
        try:
            line_time = datetime.strptime(fields[2].strip(), "%H:%M:%S.%f").replace(
                year=today.year, month=today.month, day=today.day)
        except ValueError:
            continue
        if line_time >= since_dt:
            return True
    return False


_TESTER_LOG_DIR = r"<MT5_TESTER_HOME>\Tester\logs"
_PASS_START_TIMEOUT_SEC = 120
_RECONNECT_WAIT_SEC = 300


def _tester_pass_started(symbol: str, timeframe: str, since: float) -> bool:
    return _tester_pass_start_time(symbol, timeframe, since) is not None


def _tester_pass_start_time(symbol: str, timeframe: str, since: float) -> float | None:
    """When the Strategy Tester ACTUALLY began a pass after `since`, as a unix
    timestamp read off the Tester journal - or None if it has not.

    The TIMESTAMP, not merely the fact, because the result-provenance guard in
    run_backtest_pass needs the pass's OWN start, and the moment this function
    happens to be polled is not that. Learned the hard way 2026-08-15, on the
    first live outing of that guard: a 5-day gold pass ran 13:41:24 -> 13:41:46
    and wrote its result at 13:41:47, while the polling loop only noticed the
    start line at 13:41:51. Stamping detection time made the run's OWN result
    look like it predated its own start, and the guard deleted it - a worse
    failure than the stale-result bug it exists to prevent. The journal line
    knows when the pass started; ask it.

    ACK ('applying seq=N' in the Experts journal, _mql5_log_contains) means
    tester_control READ the command and clicked Start - NOT that a pass ran.
    When the terminal is disconnected from the broker (transient BrokerR-ECN
    drops, seen 2026-07-21 ~07:55) Start is accepted but nothing runs: no pass,
    no agent log, no result - and run_backtest_pass's blind result-wait would
    then hang the full timeout_sec (~90 min). The Tester JOURNAL (a separate
    file from the Experts journal read by _mql5_log_contains) logs the real
    start within ~3s as 'SYMBOL,TF (server): testing of Experts\\...ex5 from
    ... to ...'; its presence after dispatch is the honest 'pass started'
    signal. Same UTF-16 / tab-separated / HH:MM:SS.mmm shape as the other MT5
    logs; the symbol+TF marker + `since` filter keep a PRIOR same-symbol pass's
    start line from false-positiving (mirrors _mql5_log_contains's seq guard)."""
    path = os.path.join(_TESTER_LOG_DIR, datetime.now().strftime("%Y%m%d") + ".log")
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-16", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    today = datetime.now().date()
    since_dt = datetime.fromtimestamp(since)
    marker = f"{symbol},{timeframe}"
    for line in lines:
        if marker not in line or "testing of" not in line:
            continue
        fields = line.split("\t")
        if len(fields) < 3:
            continue
        try:
            line_time = datetime.strptime(fields[2].strip(), "%H:%M:%S.%f").replace(
                year=today.year, month=today.month, day=today.day)
        except ValueError:
            continue
        if line_time >= since_dt:
            return line_time.timestamp()
    return None


_AGENT_LOG_GLOB = r"<MT5_TESTER_HOME>\Tester\Agent-*\logs\*.log"
_INIT_FAILURE_NEEDLES = (
    "неудачной для советника",  # "Инициализация была неудачной для советника"
    "failed to initialize",
    "initialization failed",
)


def _scan_agent_log_for_init_failure(since: float) -> str | None:
    """task #92 (2026-07-18): a real, repeated incident this session - an
    EA init failure (a rejected .set field, e.g. MaxSpread>0 without
    MaxSpreadStopTradingTimining>=30, or an orphaned S_MultLevel3 - see
    CORE_LOG.md/task #61/#62) makes the Tester silently report
    profit=0/trades=0 via bridge_result.mqh's normal OnTester() write, as
    if that were a legitimate all-flat strategy result. The ONLY visible
    trace is a line in the Strategy Tester AGENT's own log (a different
    file from _MT5_LOG_DIR's Experts journal used by _mql5_log_contains
    above) - found by hand three times this session before this scan was
    written. Returns the first matching line (for the caller to surface),
    or None. Agent logs are per-agent-instance and today-dated, same
    encoding/timestamp shape as the Experts log."""
    import glob as _glob
    today = datetime.now().date()
    since_dt = datetime.fromtimestamp(since)
    for path in _glob.glob(_AGENT_LOG_GLOB):
        try:
            with open(path, encoding="utf-16", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        for line in lines:
            if not any(needle in line for needle in _INIT_FAILURE_NEEDLES):
                continue
            fields = line.split("\t")
            if len(fields) < 3:
                continue
            try:
                line_time = datetime.strptime(fields[2].strip(), "%H:%M:%S.%f").replace(
                    year=today.year, month=today.month, day=today.day)
            except ValueError:
                continue
            if line_time >= since_dt:
                return line.strip()
    return None


# --- OOS / synthetic-tick detection (2026-07-25, user: "надо научиться видеть
# OOS") -------------------------------------------------------------------
# The Strategy Tester runs in Model=4 ("every tick based on real ticks"), but
# where real ticks are MISSING for a stretch it SILENTLY falls back to synthetic
# ("every tick generation used") and only says so in the AGENT log. Those spans
# are not backed by real market data - the pass is effectively flying blind /
# out-of-(real-)sample there, and a result can look clean while a quarter of the
# window was fabricated. Example (EURJPY, 2025.02.03-07: 02.05 had zero ticks):
#   EURJPY : 2025.02.05 23:59 - no real ticks within a day
#   EURJPY : real ticks begin from 2025.02.03 00:00:00
#   EURJPY : 2025.02.03 00:00 - 2025.02.07 00:00  real ticks absent for 1431
#            minutes of 5723 total minute bars, every tick generation used
#   EURJPY : 2025.02.03 00:00 - 2025.02.07 00:00  real ticks absent for 1 whole days
# We parse these so every pass result can SEE where it ran on synthetic ticks.
_ABSENT_MIN_RE = re.compile(
    r"real ticks absent for (\d+) minutes of (\d+) total minute bars")
_ABSENT_WINDOW_RE = re.compile(
    r"([\d.]+ [\d:]+ - [\d.]+ [\d:]+)\s+real ticks absent")
_ABSENT_DAYS_RE = re.compile(r"real ticks absent for (\d+) whole days")
_TICKS_BEGIN_RE = re.compile(r"real ticks begin from ([\d.]+ [\d:]+)")
_NO_TICKS_DAY_RE = re.compile(r"([\d.]+ [\d:]+) - no real ticks within a day")
# A pass is flagged OOS-not-ok if a whole real-tick-less day fell in the window,
# or the synthetic fraction clears this floor. ANY absence means synthetic ticks
# in that region; the floor only decides whether it's loud. Weekend minutes are
# not counted by the tester's "total minute bars", so this is real-market time.
_OOS_ABSENT_FRACTION_FLOOR = 0.01


def _scan_agent_log_for_tick_gaps(since: float, symbol: str | None = None) -> dict | None:
    """Parse the Tester AGENT log (same files/encoding as
    _scan_agent_log_for_init_failure) for the Model=4 'real ticks absent /
    every tick generation used' diagnostics emitted during tick sync at pass
    start. Returns a coverage dict when any such message is found after
    `since` (optionally restricted to `symbol`), else None (full real-tick
    coverage - the normal, healthy case):

        {"symbol", "window", "real_ticks_begin",
         "absent_minutes", "total_minutes", "absent_fraction",
         "absent_whole_days", "ok" (bool), "lines" (raw matched lines)}

    ok=False means the pass ran materially on synthetic ticks (a whole
    missing day, or absent_fraction over the floor) - the numbers on the
    affected span are NOT based on real market data. NOTE: a window that
    legitimately spans a market closure (Christmas / New Year) will also show
    absence here - see tick_cache.is_holiday_closure; the caller decides
    whether the absence is a real defect (fixable by re-download) or an
    expected closure."""
    import glob as _glob
    today = datetime.now().date()
    since_dt = datetime.fromtimestamp(since)
    matched: list[str] = []
    no_tick_days: list[str] = []
    absent_minutes = total_minutes = absent_whole_days = 0
    real_ticks_begin = window = None
    for path in _glob.glob(_AGENT_LOG_GLOB):
        try:
            with open(path, encoding="utf-16", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        for line in lines:
            if "real ticks" not in line and "no real ticks" not in line:
                continue
            fields = line.split("\t")
            if len(fields) < 3:
                continue
            try:
                line_time = datetime.strptime(fields[2].strip(), "%H:%M:%S.%f").replace(
                    year=today.year, month=today.month, day=today.day)
            except ValueError:
                continue
            if line_time < since_dt:
                continue
            msg = fields[-1].strip()
            if symbol is not None and not msg.startswith(f"{symbol} "):
                continue
            m = _ABSENT_MIN_RE.search(msg)
            if m:
                absent_minutes = max(absent_minutes, int(m.group(1)))
                total_minutes = max(total_minutes, int(m.group(2)))
                mw = _ABSENT_WINDOW_RE.search(msg)  # "A - B  real ticks absent ..."
                if window is None and mw:
                    window = mw.group(1).strip()
                matched.append(msg)
                continue
            m = _ABSENT_DAYS_RE.search(msg)
            if m:
                absent_whole_days = max(absent_whole_days, int(m.group(1)))
                matched.append(msg)
                continue
            m = _TICKS_BEGIN_RE.search(msg)
            if m:
                real_ticks_begin = m.group(1)
                matched.append(msg)
                continue
            mnd = _NO_TICKS_DAY_RE.search(msg)
            if mnd:
                # "2025.02.05 23:59 - no real ticks within a day" -> the blind
                # calendar day. Most actionable detail: exactly which days ran
                # with zero real ticks (a caller decides holiday vs defect).
                day = mnd.group(1).split(" ", 1)[0]
                if day not in no_tick_days:
                    no_tick_days.append(day)
                matched.append(msg)
    if not matched:
        return None
    absent_fraction = (absent_minutes / total_minutes) if total_minutes else 0.0
    ok = absent_whole_days == 0 and absent_fraction <= _OOS_ABSENT_FRACTION_FLOOR
    return {
        "symbol": symbol,
        "window": window,
        "real_ticks_begin": real_ticks_begin,
        "absent_minutes": absent_minutes,
        "total_minutes": total_minutes,
        "absent_fraction": round(absent_fraction, 4),
        "absent_whole_days": absent_whole_days,
        "no_tick_days": no_tick_days,
        "ok": ok,
        "lines": matched,
    }


def _terminal_pids() -> set[int]:
    """PIDs of every running terminal64.exe - shared scan behind
    _restore_terminal_window()/_show_terminal_window()/
    _hide_terminal_window(). tasklist writes the console OEM codepage
    (cp866 on this box), not UTF-8 - os.popen().read() used the process's
    default text encoding and crashed on it (UnicodeDecodeError,
    2026-07-11). The PID field is plain ASCII regardless of codepage, so
    decode leniently instead of chasing the "correct" codepage."""
    pids = set()
    raw = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq terminal64.exe", "/FO", "CSV", "/NH"],
        capture_output=True,
    ).stdout
    out = raw.decode("ascii", errors="ignore")
    for line in out.splitlines():
        parts = line.split('","')
        if len(parts) > 1:
            try:
                pids.add(int(parts[1].strip('"')))
            except ValueError:
                pass
    return pids


def _for_each_terminal_window(pids: set[int], action) -> None:
    import ctypes
    import ctypes.wintypes as wt
    user32 = ctypes.windll.user32

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _cb(hwnd, _lp):
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids:
            action(user32, hwnd)
        return True

    user32.EnumWindows(_cb, 0)


def _restore_terminal_window() -> None:
    """Разворачивает свернутое окно terminal64. Свернутый терминал ломает
    клипборд-передачу настроек в панель тестера (SetSettings2): прогон
    молча стартует с НАСТРОЙКАМИ ПРЕДЫДУЩЕГО сета - реальный инцидент
    2026-07-10 (два разных сета вернули идентичный -1869.64; пользователь
    подтвердил, что мог свернуть окно механически)."""
    pids = _terminal_pids()
    if not pids:
        return
    _for_each_terminal_window(pids, lambda user32, hwnd: (
        user32.ShowWindow(hwnd, 9) if user32.IsWindowVisible(hwnd) and user32.IsIconic(hwnd) else None
    ))


_TERMINAL_MAIN_WINDOW_CLASS = "MetaQuotes::MetaTrader::5.00"


def _show_terminal_window() -> None:
    """W6a (ROADMAP.md, 2026-07-14, user idea): make terminal64's window
    visible+restored, unconditionally (unlike _restore_terminal_window()
    above, this also un-hides a window the idle-time hide below put away -
    IsWindowVisible() is False for a hidden window, so that narrower,
    per-dispatch check would never act on it). Call ONCE at the start of a
    whole real-MT5-pass session (verify_catalog_run.py etc.), not per
    dispatch - run_backtest_pass()'s own _restore_terminal_window() call
    still handles the per-dispatch minimize case during the session.
    SW_RESTORE (9) shows a hidden-but-not-minimized window in its normal
    state too, not just a minimized one - confirmed against the Win32
    ShowWindow docs, no separate SW_SHOW call needed.

    2026-07-15 real bug fixed: this used to SW_RESTORE EVERY window
    belonging to terminal64.exe's PID, not just the main trading window -
    EnumWindows also turns up the terminal's own ComboLBox popups (the
    dropdown LIST portion of a combobox - e.g. the Tester panel's "show
    previous results"/leverage selectors), which are independent top-level
    windows Win32-wise. If one of those was legitimately hidden (its
    normal closed state) at the moment _show_terminal_window() ran, the
    blanket SW_RESTORE woke it back up too - and _hide_terminal_window()'s
    own blanket SW_HIDE, if it fired while a dropdown was actually open
    on-screen, could equally strand it visible with no owner window
    routing it a close message (confirmed live: found 22 stray, visible,
    ownerless ComboLBox windows floating at the screen's top-left after
    exactly this hide/show sequence during tonight's own testing). Fixed
    by only ever touching the real main application window - identified
    by its window CLASS (MetaQuotes' own, stable across accounts/brokers,
    unlike the title text), never every window the PID happens to own."""
    pids = _terminal_pids()
    if not pids:
        return
    _for_each_terminal_window(pids, lambda user32, hwnd: (
        user32.ShowWindow(hwnd, 9) if _window_class(user32, hwnd) == _TERMINAL_MAIN_WINDOW_CLASS else None
    ))


def _window_class(user32, hwnd) -> str:
    import ctypes
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _hide_terminal_window() -> None:
    """W6a: hide terminal64's window again after a real MT5 pass session
    finishes (success OR failure - callers must do this in a `finally`).
    Nothing left for the user to accidentally minimize during plain data
    operations (mt5_feed.py's copy_ticks_range/copy_rates_range calls) -
    a hidden window's plain-API behavior is NOT yet empirically verified
    against a long/heavy fetch, per ROADMAP.md's own caveat; this is only
    wired into the actual Tester-pass path today, not left running hidden
    indefinitely by default elsewhere.

    Deliberately still hides EVERY window belonging to the PID (unlike
    _show_terminal_window()'s 2026-07-15 fix, which now only ever
    SW_RESTOREs the real main window) - hiding a stray ComboLBox popup
    that happens to be open is harmless (worst case: closes a dropdown
    the user wasn't looking at anyway, since the window is about to be
    hidden as a whole), whereas SHOWING one back is what actually stranded
    22 of them visible tonight. The asymmetry is intentional, not an
    oversight - only the show direction needed narrowing."""
    pids = _terminal_pids()
    if not pids:
        return
    _for_each_terminal_window(pids, lambda user32, hwnd: user32.ShowWindow(hwnd, 0))  # SW_HIDE


def run_backtest_pass(
    seq: int,
    ea_name: str,
    symbol: str,
    timeframe: str,
    date_from: datetime,
    date_to: datetime,
    replay_file_name: str,
    deposit: float = 10000.0,
    currency: str = "USD",
    leverage: int = 500,
    model: int = 4,
    max_spread: int = 50,
    final_grid_date: str = "2099.01.01",
    timeout_sec: int = 900,
    stop_trade_by_drawdown_percent: int = 0,
    no1_order_by_drawdown_percent: int = 0,
    close_all_orders_by_drawdown_percent: float = 0.0,
    settle_delay_sec: float = 5.0,
    raw_tester_inputs: str | None = None,
    per_side_inputs: dict | None = None,
    max_open_orders: tuple[int, int] = (NATIVE_MAX_OPEN_ORDERS, NATIVE_MAX_OPEN_ORDERS),
    global_inputs: dict | None = None,
) -> dict:
    """settle_delay_sec: a fixed pause BEFORE dispatching this pass's command
    - see module docstring's "stale result" note below. Does not replace a
    real fix (round-tripping seq through the tested EA's own OnTester()
    output, which bridge_result.mqh doesn't currently do at all - confirmed
    by grepping it for "seq": zero matches, so today there is NO way to
    verify a result file actually corresponds to the command that supposedly
    produced it), just narrows the race window in practice.

    2026-07-06 real incident: two DIFFERENT configs (different grid_step/
    ADX thresholds) produced BYTE-IDENTICAL results (profit, trades, sharpe
    all matching to the last digit) when run back-to-back with no gap -
    tester_control's own IsReady() check (the Start/Stop button's color)
    apparently returned "ready" while the PREVIOUS pass's OnTester() was
    still finishing/flushing its result write, so this call's freshly
    dispatched command landed on top of that still-settling pass. A full
    terminal restart between the two was what actually produced a
    genuinely different result - this settle_delay_sec + the mtime check
    below are a lower-effort, best-effort mitigation chosen over building a
    proper seq round-trip (that needs a new EA input + a recompile +
    redeploy of release5.ex5, out of scope for tonight)."""
    result_path = os.path.join(common_files_dir(), RESULT_FILE_NAME)
    command_path = os.path.join(common_files_dir(), COMMAND_FILE_NAME)

    if os.path.exists(result_path):
        os.remove(result_path)  # don't let a crashed pass silently reuse a stale result
    if os.path.exists(command_path):
        # чужая/протухшая команда: tester_control НЕ удаляет файл команды
        # (он трекает _last_seq в памяти), а КАЖДЫЙ рестарт терминала
        # сбрасывает _last_seq и ПЕРЕПРИМЕНЯЕТ лежащий файл - фантомный
        # прогон с анонимным result-файлом (ночь 2026-07-10)
        os.remove(command_path)

    if settle_delay_sec > 0:
        time.sleep(settle_delay_sec)

    # Single-testing readiness guard (2026-07-19, user bug): if the tester
    # panel isn't in single-testing mode (its Start button unreachable -
    # e.g. it came up on the 'Обзор' view after a config-losing launch),
    # tester_control can't dispatch and the pass would silently time out.
    # A graceful restart restores the last gracefully-SAVED layout (which
    # graceful_close_terminal now persists = single-testing) instead of
    # waiting out 180s twice. None (no window) falls through to the
    # existing not-accepted restart path below.
    ready = mt5_feed.tester_single_testing_ready()
    if ready is False:
        print("[backtest_pass] tester not in single-testing mode - graceful "
              "restart to restore the saved layout", flush=True)
        try:
            mt5_feed.restart_terminal_process(graceful=True)
        except RuntimeError as e:
            print(f"[backtest_pass] restart did not bring the terminal back ({e})", flush=True)

    settings = _build_settings_blob(
        ea_name, symbol, timeframe, date_from, date_to, replay_file_name,
        deposit, currency, leverage, model, max_spread, final_grid_date,
        stop_trade_by_drawdown_percent, no1_order_by_drawdown_percent, close_all_orders_by_drawdown_percent,
        raw_tester_inputs=raw_tester_inputs, per_side_inputs=per_side_inputs,
        max_open_orders=max_open_orders, global_inputs=global_inputs,
    )

    def _dispatch_and_ack() -> tuple[bool, float]:
        """Write the command file and wait for tester_control's ACK
        ('applying seq=N'), restarting the terminal once if it stays silent
        (the known 'silent EA detach'). Returns (accepted, dispatch_time)."""
        dt = time.time()
        for attempt in (1, 2, 3):
            # свернутое окно ломает клипборд-передачу настроек в панель
            # тестера - развернуть ДО отправки
            _restore_terminal_window()
            dt = time.time()
            # cp1251 + ensure_ascii=False, NOT ascii: tester_control reads the
            # file with FILE_ANSI (= the system codepage) and its minimal JSON
            # parser does not decode \uXXXX escapes - an escaped input name
            # silently becomes a nonexistent input and the EA falls back to the
            # default. Caught 2026-07-09 on the first verbatim-.set pass: the
            # Cyrillic С in S_MultСorrLevel3 (defines.mqh spells it that way)
            # went through as С..., the tester ran with corr=0.0 instead of 0.02.
            with open(command_path, "w", encoding="cp1251") as f:
                json.dump({"seq": seq, "settings": settings}, f, ensure_ascii=False)

            # ACK-фаза: единственное честное подтверждение приёма - строка
            # 'applying seq=N' в журнале экспертов (см. _mql5_log_contains)
            accept_deadline = time.time() + 180
            while time.time() < accept_deadline:
                if _mql5_log_contains(f"applying seq={seq}", since=dt):
                    # команду съели - удалить файл, чтобы будущий рестарт
                    # терминала не переприменил её фантомным прогоном
                    try:
                        os.remove(command_path)
                    except OSError:
                        pass
                    return True, dt
                time.sleep(2)
            if attempt < 3:
                # tester_control молчит (молчаливый отвал эксперта). ЭСКАЛАЦИЯ
                # (2026-07-25, "опять вручную правим очевидные вещи"):
                #  attempt 1 -> graceful (WM_CLOSE сохраняет раскладку/вид
                #    тестера) - лечит транзиентный отвал;
                #  attempt 2 -> ЖЁСТКИЙ рестарт (graceful=False = taskkill +
                #    /config:startup_tester_control.ini). Критично: graceful
                #    WM_CLOSE ПЕРЕСОХРАНЯЕТ профиль БЕЗ эксперта и НЕ перецепляет
                #    tester_control ([[setka-tester-control-recovery]]), поэтому
                #    genuinely-gone EA чинится только жёстким форс-конфигом. Без
                #    этой второй ступени decoy выкатывал "псевдобот не отработал"
                #    и ждал, пока человек руками накинет EA на график.
                graceful = (attempt == 1)
                mode = ("graceful, сохранение раскладки" if graceful
                        else "ЖЁСТКИЙ, форс-конфиг tester_control на график")
                print(f"[backtest_pass] seq={seq}: команда не принята за 180с - "
                      f"рестарт терминала ({mode})", flush=True)
                try:
                    mt5_feed.restart_terminal_process(graceful=graceful)
                except RuntimeError as e:
                    print(f"[backtest_pass] seq={seq}: рестарт не поднял терминал ({e})", flush=True)
        return False, dt

    # Dispatch + verify the pass ACTUALLY STARTED (2026-07-21). ACK is NOT a
    # start: on a transient broker disconnect (BrokerR-ECN dropped ~07:55
    # this day) the tester accepts Start but runs nothing - no pass, no agent
    # log, no result - and the blind result-wait below would then hang the full
    # timeout_sec (~90min). After each ACK, watch the Tester journal for the
    # real 'testing of Experts' start line; if it never comes, prefer WAITING
    # OUT a reconnect over restarting (repeated re-logins were amplifying the
    # drop into a restart storm) and re-dispatch. Bounded attempts.
    dispatch_time = time.time()
    accepted = False
    # When this pass was OBSERVED to start, per the Tester journal. This is
    # the only provenance evidence available without a seq round-trip through
    # OnTester (see this function's docstring), and the result-wait below uses
    # it: a result file older than our own start belongs to somebody else.
    pass_started_at = None
    for start_attempt in range(1, 4):
        accepted, dispatch_time = _dispatch_and_ack()
        if not accepted:
            break
        start_deadline = time.time() + _PASS_START_TIMEOUT_SEC
        started = False
        while time.time() < start_deadline:
            pass_started_at = _tester_pass_start_time(symbol, timeframe, since=dispatch_time)
            if pass_started_at is not None:
                started = True
                break
            if os.path.exists(result_path):
                # An ultra-short pass may already be done. It may ALSO be a
                # result written by a pass we do not own - see the T-016
                # incident in the result-wait guard below. Do NOT break here:
                # leave pass_started_at unset and keep watching for our own
                # start line, so the guard can still tell the two apart.
                started = True
                break
            time.sleep(2)
        if started:
            break
        # ACK but no start - almost always a dropped broker connection.
        connected = mt5_feed.terminal_connected()
        print(f"[backtest_pass] seq={seq}: ACK принят, но прогон не начался за "
              f"{_PASS_START_TIMEOUT_SEC}с (попытка {start_attempt}, connected={connected})",
              flush=True)
        if connected is False:
            # wait the reconnect out, NO restart (avoid a re-login storm)
            print(f"[backtest_pass] seq={seq}: терминал отключён от брокера - "
                  f"жду реконнекта до {_RECONNECT_WAIT_SEC}с", flush=True)
            rc_deadline = time.time() + _RECONNECT_WAIT_SEC
            while time.time() < rc_deadline:
                if mt5_feed.terminal_connected():
                    print(f"[backtest_pass] seq={seq}: связь восстановлена, передиспатч", flush=True)
                    break
                time.sleep(5)
        else:
            # connected (or unknown) but still no start - a genuinely wedged
            # tester panel; graceful restart before the next dispatch attempt.
            print(f"[backtest_pass] seq={seq}: связь есть, но тестер не стартует - "
                  f"рестарт терминала перед повтором", flush=True)
            try:
                mt5_feed.restart_terminal_process(graceful=True)
            except RuntimeError as e:
                print(f"[backtest_pass] seq={seq}: рестарт не поднял терминал ({e})", flush=True)
        accepted = False  # force a re-dispatch on the next loop turn

    if not accepted:
        try:
            os.remove(command_path)  # не оставлять зомби
        except OSError:
            pass
        raise RuntimeError(
            f"pass seq={seq}: tester_control не принял команду / прогон не стартовал даже после "
            f"реконнекта и рестарта - нужен человек (журналы {_MT5_LOG_DIR} и {_TESTER_LOG_DIR})"
        )

    # T-016 (2026-08-15): a result file can appear that belongs to a DIFFERENT,
    # still-running pass, and the mtime guard below cannot see it. That is not
    # hypothetical - it is what produced the "-116% storm-window engine gap":
    #   19:35 invocation 1 dispatches a grace-90 pass;
    #   19:50 invocation 1 gives up (timeout_sec=900) and dies - BUT ITS PASS
    #         KEEPS RUNNING, because a python-side timeout does not stop the
    #         tester;
    #   19:53:4x invocation 2 removes the (absent) result file and dispatches
    #         its own grace-21 pass;
    #   19:53:50 pass 1 finishes and writes ITS result - AFTER invocation 2's
    #         dispatch_time, so the "mtime predates dispatch" guard sees a
    #         file that looks perfectly fresh;
    #   19:53:56 invocation 2's own pass starts, and invocation 2 has already
    #         returned the other pass's numbers (recovery_factor 0.091002 =
    #         pass 1's OnTester 0.09100180754480694, to the digit).
    # Invocation 2 then reported profit +10 110 (grace 90) against a python
    # side run at grace 21, and the -73 469 gap went into the registry as an
    # engine defect. Its own pass had ended at -58 187; nobody ever read it.
    #
    # So: keep watching for our own start line while waiting, and treat any
    # result older than that start as what it is - somebody else's. Deleting
    # and continuing to wait is right rather than raising: our pass is still
    # running and its real result is still coming.
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if pass_started_at is None:
            # the journal's OWN timestamp, never time.time() - see
            # _tester_pass_start_time's docstring for the run this cost
            pass_started_at = _tester_pass_start_time(symbol, timeframe, since=dispatch_time)
        if os.path.exists(result_path):
            if pass_started_at is not None and os.path.getmtime(result_path) < pass_started_at:
                print(f"[backtest_pass] seq={seq}: НЕ МОЙ РЕЗУЛЬТАТ - файл записан "
                      f"{os.path.getmtime(result_path):.0f}, а мой прогон стартовал "
                      f"{pass_started_at:.0f}. Это результат чужого (вероятно, брошенного "
                      f"по таймауту) прохода - удаляю и жду свой.", flush=True)
                try:
                    os.remove(result_path)
                except OSError:
                    pass
            else:
                break
        time.sleep(1)

    if not os.path.exists(result_path):
        raise RuntimeError(
            f"pass seq={seq} timed out after {timeout_sec}s with no result file - check that tester_control is "
            f"still running and attached in the persistent terminal, and that its MQL5\\Logs shows "
            f"'applying seq={seq}'. ВНИМАНИЕ: этот таймаут ПИТОНОВСКИЙ, тестер от него не "
            f"останавливается - прогон почти наверняка ещё считает. Не запускать следующую "
            f"сверку, пока терминал не освободится: брошенный прогон допишет свой результат и "
            f"следующий вызов может принять его за свой (T-016, 2026-08-15)."
        )

    if _mql5_log_contains(f"SetSettings2 failed for seq={seq}", since=dispatch_time) \
            or _mql5_log_contains(f"ClickStart failed for seq={seq}", since=dispatch_time):
        raise RuntimeError(
            f"pass seq={seq}: tester_control принял команду, но панель тестера не приняла "
            f"настройки (клипборд/окно) - результат недостоверен"
        )

    # best-effort staleness guard: a result file whose own mtime predates
    # when THIS pass's command was dispatched cannot possibly be this
    # pass's real output - it's a leftover from something earlier that
    # never got cleaned up (should be rare given the os.remove() above,
    # but cheap to check and worth failing loudly on rather than silently
    # returning wrong numbers).
    result_mtime = os.path.getmtime(result_path)
    if result_mtime < dispatch_time:
        raise RuntimeError(
            f"pass seq={seq}: result file's mtime ({result_mtime}) predates when this pass's command was "
            f"dispatched ({dispatch_time}) - this is a stale leftover result, not this pass's real output. "
            f"tester_control may have accepted the command while a previous pass was still settling; try "
            f"increasing settle_delay_sec or restarting the terminal."
        )

    with open(result_path) as f:
        result = json.load(f)

    # task #92: a genuine "0 trades" strategy result and a silent EA init
    # failure are indistinguishable from bridge_result.mqh's own output
    # alone - only the agent log tells them apart. Only scanned in the
    # trades==0 case (the failure signature), not unconditionally, so a
    # normal nonzero-trades pass never pays this glob+decode cost.
    if result.get("trades") == 0:
        failure_line = _scan_agent_log_for_init_failure(dispatch_time)
        if failure_line is not None:
            raise RuntimeError(
                f"pass seq={seq}: trades=0, but the Tester agent log shows an EA "
                f"init failure, not a genuine flat result:\n  {failure_line}\n"
                f"Check the .set for a rejected field (see logic/defines.mqh's "
                f"validate() chain, e.g. MaxSpread/MaxSpreadStopTradingTimining or "
                f"an orphaned S_MultLevel3/S_Mult3)."
            )

    # "See OOS" (2026-07-25): every pass reports where the Tester ran on
    # SYNTHETIC ticks instead of real ones. A result that looks clean can hide a
    # window quarter that was fabricated (no real ticks -> "every tick generation
    # used"); attach the coverage so callers/reports never trust a blind span
    # silently. Cheap (one glob + decode) and worth it on every pass, not just
    # the trades==0 case above.
    coverage = _scan_agent_log_for_tick_gaps(dispatch_time, symbol=symbol)
    if coverage is not None:
        result["tick_coverage"] = coverage
        if not coverage["ok"]:
            print(
                f"[backtest_pass] seq={seq}: ВНИМАНИЕ - тестер шёл ЧАСТИЧНО НА СИНТЕТИКЕ "
                f"(нет реальных тиков: {coverage['absent_minutes']} мин из "
                f"{coverage['total_minutes']}, целых дней без тиков: "
                f"{coverage['absent_whole_days']}; окно {coverage.get('window')}; "
                f"дни без тиков: {coverage.get('no_tick_days') or '-'}). "
                f"Результат на этих участках 'слепой' (OOS) - не на реальном рынке. "
                f"Если это не праздничное закрытие (Рождество/Новый год) - докачать "
                f"участок и перегнать.", flush=True)

    return result


def objective(
    trial: optuna.Trial,
    symbol: str,
    date_from: datetime,
    date_to: datetime,
    timeframe: str,
    ea_name: str,
    lookback_bars: int,
    deposit: float,
    currency: str,
    leverage: int,
    model: int,
    max_spread: int,
    final_grid_date: str,
    timeout_sec: int,
    use_probe: bool = False,
    grace_period_days: int = 21,
    base_lot: float = 0.01,
    representative_price: float = 1.10,
    margin_safety_fraction: float = 0.5,
    multi_lots_level1: int = 3,
    stop_trade_by_drawdown_percent: int = 0,
    no1_order_by_drawdown_percent: int = 0,
    close_all_orders_by_drawdown_percent: float = 0.0,
    active_fields: tuple[str, ...] = DEFAULT_ACTIVE_FIELDS,
    baseline: SupervisorConfig | None = None,
    skip_margin_check: bool = False,
    use_adx_gate: bool = True,
) -> float:
    # 2026-07-11: sampling itself now lives in search_space.suggest_config -
    # ONE place shared with optimize_supervisor_config_fast.py, so the two
    # pipelines can no longer silently drift apart (see that module's
    # docstring for the active_fields/baseline design - most real campaigns
    # vary 2-4 fields, not the whole ~100-field catalog).
    base = baseline if baseline is not None else SupervisorConfig(symbol=symbol, timeframe=timeframe)
    if "mult_start_base_buy" not in active_fields and "mult_start_base_sell" not in active_fields:
        # when the ladder isn't searched, the operator's --multi-lots-level1
        # is the MultStart the pass actually runs on BOTH sides - keep the
        # config (and so the margin gate + the [TesterInputs] emission)
        # coherent with it, same intent as the pre-2026-07-11 code.
        base = SupervisorConfig(**{f.name: getattr(base, f.name)
                                   for f in SupervisorConfig.__dataclass_fields__.values()})
        base.mult_start_base_buy = multi_lots_level1
        base.mult_start_base_sell = multi_lots_level1
    cfg = suggest_config(trial, symbol, timeframe, use_probe, active_fields=active_fields, baseline=base)
    cfg.use_adx_gate = use_adx_gate  # campaign-wide choice (ROADMAP.md V5), not per-trial sampled

    # Sanity gate mirroring the native EA's own defines_validate() (see
    # SupervisorConfig.validate()'s docstring for why this can't just rely
    # on the native check - it validates the EA's own shipped input
    # defaults at OnInit, never the values our replay mechanism actually
    # sends per-bar).
    problems = cfg.validate()
    if problems:
        raise optuna.TrialPruned("invalid SupervisorConfig: " + "; ".join(problems))

    # Cheap, MT5-free pre-flight: would a grid that actually reached
    # mult_stop levels at this max_lot need more margin than the deposit can
    # safely carry? Reject obviously oversized configs before spending a
    # real Tester pass (900s timeout budget) on them - see margin_check.py.
    # 2026-07-11: buy and sell can now have independently tuned geometry -
    # a config is only safe to trial if BOTH sides pass. skip_margin_check
    # (ROADMAP.md V4): bypasses this entirely - see optimize()'s docstring.
    if not skip_margin_check:
        margin_results = check_both_sides(
            cfg, deposit=deposit, leverage=leverage, price=representative_price,
            pip_size=0.0001, contract_size=100_000.0, safety_fraction=margin_safety_fraction,
        )
        unsafe = [(side, r) for side, r in margin_results.items() if not r.safe]
        if unsafe:
            raise optuna.TrialPruned("; ".join(
                f"{side}: worst-case margin ${r.worst_case_margin_usd:.2f} "
                f"({r.margin_fraction_of_deposit:.1%} of deposit) or "
                f"worst-case floating loss ${r.worst_case_floating_loss_usd:.2f} "
                f"({r.floating_loss_fraction_of_deposit:.1%} of deposit) "
                f"exceeds the {margin_safety_fraction:.0%} safety fraction"
                for side, r in unsafe
            ))

    # Grace period: date_to is when we stop judging new cycles, not when the
    # Tester itself stops. Grids already open at date_to keep trading (adding
    # levels, closing on TP) exactly as they would live - is_can_add_order()
    # never checks FinalGridDate, only is_can_open_first_order() does (see
    # logic_handler.mqh) - so an extended Tester range with FinalGridDate set
    # to the original date_to lets in-flight grids "play out" instead of
    # getting cut off mid-cycle, which otherwise inflates unrealized floating
    # losses into a recovery_factor that doesn't reflect completed cycles.
    if grace_period_days > 0:
        tester_date_to = date_to + timedelta(days=grace_period_days)
        effective_final_grid_date = date_to.strftime("%Y.%m.%d")
    else:
        tester_date_to = date_to
        effective_final_grid_date = final_grid_date

    schedule_path = precompute(cfg, date_from, tester_date_to, lookback_bars=lookback_bars)
    schedule_name = os.path.basename(schedule_path)

    # 2026-07-11: every new GLOBAL field (candle filter + gap_control/
    # vol_candle/take_profit_control_noloss_fixpips/close-all-daily/IntraDay
    # windows/AccountGuards) - StopTrade_ByDrawdownPercent/
    # No1Order_ByDrawdownPercent/CloseAllOrders_ByDrawdownPercent are
    # dropped: this script's own stop_trade_by_drawdown_percent/
    # no1_order_by_drawdown_percent/close_all_orders_by_drawdown_percent
    # arguments (below) already own those exact EA inputs (a pre-existing,
    # unrelated multi-pair capital-sharing mechanism) - emitting both would
    # write the same key twice with two uncoordinated values.
    global_inputs = {**candle_filter_tester_inputs(cfg), **global_tester_inputs(cfg)}
    for _k in ("StopTrade_ByDrawdownPercent", "No1Order_ByDrawdownPercent", "CloseAllOrders_ByDrawdownPercent"):
        global_inputs.pop(_k, None)

    result = run_backtest_pass(
        seq=int(time.time() * 1000),  # trial.number resets to 0 per-study, but tester_control's _last_seq
                                       # persists across separate script invocations (it never restarts) -
                                       # a millisecond timestamp is always increasing regardless of process history
        ea_name=ea_name,
        symbol=symbol,
        timeframe=timeframe,
        date_from=date_from,
        date_to=tester_date_to,
        replay_file_name=schedule_name,
        deposit=deposit,
        currency=currency,
        leverage=leverage,
        model=model,
        max_spread=max_spread,
        final_grid_date=effective_final_grid_date,
        timeout_sec=timeout_sec,
        stop_trade_by_drawdown_percent=stop_trade_by_drawdown_percent,
        no1_order_by_drawdown_percent=no1_order_by_drawdown_percent,
        close_all_orders_by_drawdown_percent=close_all_orders_by_drawdown_percent,
        per_side_inputs=per_side_tester_inputs(cfg),
        max_open_orders=(cfg.max_open_orders_base_buy, cfg.max_open_orders_base_sell),
        global_inputs=global_inputs,
    )

    trial.set_user_attr("result", result)
    return result["recovery_factor"]


def optimize(
    symbol: str,
    date_from: datetime,
    date_to: datetime,
    ea_name: str = "release5",
    n_trials: int = 30,
    timeframe: str = "H1",
    lookback_bars: int = 400,
    deposit: float = 10000.0,
    currency: str = "USD",
    leverage: int = 500,
    model: int = 4,
    max_spread: int = 50,
    final_grid_date: str = "2099.01.01",
    timeout_sec: int = 900,
    use_probe: bool = False,
    grace_period_days: int = 21,
    out_path: str | None = None,
    base_lot: float = 0.01,
    margin_safety_fraction: float = 0.5,
    multi_lots_level1: int = 3,
    stop_trade_by_drawdown_percent: int = 0,
    no1_order_by_drawdown_percent: int = 0,
    close_all_orders_by_drawdown_percent: float = 0.0,
    active_fields: tuple[str, ...] = DEFAULT_ACTIVE_FIELDS,
    baseline: SupervisorConfig | None = None,
    skip_margin_check: bool = False,
    use_adx_gate: bool = True,
) -> optuna.trial.FrozenTrial:
    if skip_margin_check:
        print("WARNING: margin pre-flight SKIPPED by --skip-margin-check - "
              "no trial in this campaign is sized against the deposit/leverage")
    # Fetched once, not per-trial - it's a rough sizing constant for the
    # margin pre-check (margin_check.py), not something that needs to track
    # price movement within the test window.
    mt5_feed.connect()
    try:
        representative_price = mt5_feed.representative_price(symbol, date_from, date_to)
    finally:
        mt5_feed.shutdown()

    print(f"representative price for {symbol} over {date_from.date()}..{date_to.date()}: {representative_price:.5f}")

    def _objective(trial: optuna.Trial) -> float:
        return objective(
            trial, symbol, date_from, date_to, timeframe, ea_name, lookback_bars,
            deposit, currency, leverage, model, max_spread,
            final_grid_date, timeout_sec, use_probe, grace_period_days,
            base_lot, representative_price, margin_safety_fraction, multi_lots_level1,
            stop_trade_by_drawdown_percent, no1_order_by_drawdown_percent, close_all_orders_by_drawdown_percent,
            active_fields=active_fields, baseline=baseline,
            skip_margin_check=skip_margin_check, use_adx_gate=use_adx_gate,
        )

    study = optuna.create_study(direction="maximize", study_name=f"setka_{symbol}{'_probe' if use_probe else ''}")
    study.optimize(
        _objective,
        n_trials=n_trials,
        # A pass can still time out (tester_control not running, or the
        # Tester panel closed) - that should cost one trial, not the run.
        catch=(RuntimeError,),
    )

    completed = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE]
    if not completed:
        raise RuntimeError("every trial failed - fix the underlying issue (see warnings above) before trusting any result")

    best = study.best_trial
    print(f"best recovery_factor={best.value} params={best.params}")
    print(f"best result detail: {best.user_attrs.get('result')}")

    # adx_release_threshold is derived (adx_trend_threshold - adx_hysteresis_gap
    # in objective()), not something optuna sampled directly, so best.params
    # never contains it - it has to be reconstructed here before saving.
    params = dict(best.params)
    if "adx_trend_threshold" in params and "adx_hysteresis_gap" in params:
        params["adx_release_threshold"] = params["adx_trend_threshold"] - params.pop("adx_hysteresis_gap")

    target = out_path or os.path.join(common_files_dir(), f"setka_best_config_{symbol}.json")
    with open(target, "w") as f:
        json.dump(
            {
                "symbol": symbol,
                "recovery_factor": best.value,
                "use_probe": use_probe,
                "params": {k: v for k, v in params.items() if k in TUNABLE_FIELDS},
                "result": best.user_attrs.get("result"),
            },
            f,
            indent=2,
        )
    print(f"saved -> {target}")

    return best


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("symbol")
    parser.add_argument("date_from", help="YYYY-MM-DD (UTC)")
    parser.add_argument("date_to", help="YYYY-MM-DD (UTC)")
    parser.add_argument("--ea-name", default="release5", help="Expert name as it appears in the persistent terminal's MQL5\\Experts")
    parser.add_argument("--trials", type=int, default=30)
    parser.add_argument("--timeframe", default="H1", choices=["M1", "M5", "M15", "M30", "H1", "H4", "D1"])
    parser.add_argument("--lookback-bars", type=int, default=400)
    parser.add_argument("--deposit", type=float, default=10000.0)
    parser.add_argument("--currency", default="USD")
    parser.add_argument(
        "--leverage", type=int, default=500,
        help="grid trading needs proper leverage per the EA author's guidance (1:500), not the retail-default 1:100 - "
             "too little margin can force-close/reject deep grid levels that would be fine at proper leverage",
    )
    parser.add_argument(
        "--model", type=int, default=4, choices=[0, 1, 2, 3, 4],
        help="4=every tick based on real ticks (required for Setka per the author's own guidance), "
             "0=generic every tick (can synthesize from OHLC even with real ticks present), "
             "1=1-min OHLC, 2=open prices only, 3=math calculations",
    )
    parser.add_argument("--timeout-sec", type=int, default=900, help="max seconds to wait for a single Tester pass")
    parser.add_argument("--out", default=None, help="override where the best config gets saved")
    parser.add_argument(
        "--max-spread", type=int, default=50,
        help="overrides the EA's native MaxSpread input - the shipped default (5) blocks nearly every order "
             "against a Tester-synthesized spread",
    )
    parser.add_argument(
        "--final-grid-date", default="2099.01.01",
        help="overrides FinalGridDate (native EA input) - the shipped default (2020.12.30) has already passed "
             "and silently blocks ALL trading, backtest and live alike",
    )
    parser.add_argument(
        "--use-probe", action="store_true",
        help="also search probe_level_threshold/probe_cut_multiplier - the demo-probe risk sensor "
             "(fixed minimal grid simulated alongside the decision, see project notes)",
    )
    parser.add_argument(
        "--grace-period-days", type=int, default=21,
        help="extends the actual Tester range this many days past date_to (FinalGridDate stays at date_to) so "
             "grids still open at date_to get time to close on TP instead of being cut off mid-cycle, which "
             "otherwise inflates recovery_factor with unrealized floating losses. 0 disables this.",
    )
    parser.add_argument(
        "--base-lot", type=float, default=0.01,
        help="matches the EA's native S_MinLot/B_MinLot input - used by the margin pre-check, not sent to the EA",
    )
    parser.add_argument(
        "--margin-safety-fraction", type=float, default=0.5,
        help="reject (prune) a trial before running it if a grid that fully reached mult_stop levels at max_lot "
             "would need more than this fraction of the deposit in margin - see margin_check.py",
    )
    parser.add_argument(
        "--multi-lots-level1", type=int, default=3,
        help="matches the EA's native S_MultStart/B_MultStart input - used by the margin pre-check's lot-tier "
             "calculation AND emitted into [TesterInputs] when it differs from the shipped default; ignored "
             "when --tune includes mult_start_base_buy/_sell",
    )
    parser.add_argument(
        "--tune", default=",".join(DEFAULT_ACTIVE_FIELDS),
        help="comma-separated field names to actually sample (config.TUNABLE_FIELDS has the full "
             "catalog; most real campaigns vary 2-4 fields - Optuna's cost scales with what a trial "
             "actually samples). Default is the evidence-ranked set from "
             "scripts/harvest_optimization_ranges.py's n_armed(Y) counts. --use-probe additionally "
             "needs probe_level_threshold/probe_cut_multiplier explicitly in this list to be tuned.",
    )
    parser.add_argument(
        "--baseline-symbol", default=None,
        help="load SupervisorConfig.load_best(this symbol) as the baseline for every field NOT in "
             "--tune, instead of the EA's shipped defaults",
    )
    parser.add_argument(
        "--skip-margin-check", action="store_true",
        help="bypass the margin/balance-sufficiency pre-flight prune entirely (power-user escape "
             "hatch, matches supervisor.py's own flag; loud warning printed once)",
    )
    parser.add_argument(
        "--no-adx-gate", action="store_true",
        help="disable the ADX trend kill-switch for every trial (config.SupervisorConfig."
             "use_adx_gate=False) - a REAL off switch, not just detuning adx_trend_threshold/"
             "adx_release_threshold (ROADMAP.md V5)",
    )
    args = parser.parse_args()

    date_from = datetime.strptime(args.date_from, "%Y-%m-%d")
    date_to = datetime.strptime(args.date_to, "%Y-%m-%d")

    optimize(
        symbol=args.symbol,
        date_from=date_from,
        date_to=date_to,
        max_spread=args.max_spread,
        final_grid_date=args.final_grid_date,
        use_probe=args.use_probe,
        grace_period_days=args.grace_period_days,
        ea_name=args.ea_name,
        n_trials=args.trials,
        timeframe=args.timeframe,
        lookback_bars=args.lookback_bars,
        deposit=args.deposit,
        currency=args.currency,
        leverage=args.leverage,
        model=args.model,
        timeout_sec=args.timeout_sec,
        out_path=args.out,
        base_lot=args.base_lot,
        margin_safety_fraction=args.margin_safety_fraction,
        multi_lots_level1=args.multi_lots_level1,
        active_fields=tuple(f.strip() for f in args.tune.split(",") if f.strip()),
        baseline=SupervisorConfig.load_best(args.baseline_symbol) if args.baseline_symbol else None,
        skip_margin_check=args.skip_margin_check,
        use_adx_gate=not args.no_adx_gate,
    )


if __name__ == "__main__":
    main()
