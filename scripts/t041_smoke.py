# -*- coding: utf-8 -*-
"""T-041: проверка, что первичные пер-сторонние входы РЕАЛЬНО доезжают до
советника, а не просто появились в питоновском словаре.

Определитель детерминизма эту правку не видит вовсе - на EURUSD запасная
геометрия не торгуется, и ворота прошли байт в байт ДО и ПОСЛЕ. Инертная
правка прошла бы их так же. Поэтому здесь утверждение об ОДНОМ месте, где
правка обязана быть видна: журнал агента MT5, куда тестер печатает свои
входы перед прогоном.

Три утверждения:
  1. советник ЗАГРУЗИЛ значения конфига: S_/B_ GridStep, TakeProffit, Mult,
     MultStop, MaxLotCoef в журнале агента равны полям конфига;
  2. проверка МОГЛА провалиться: до прогона панель держала ДРУГИЕ значения
     (печатаются оба набора, «было -> стало»);
  3. дублей нет: каждый первичный вход встречается в дампе ровно один раз.

Утверждение 2 - главное. Дефект T-041 в том и состоял, что панель молча
несла остаток предыдущего прохода: замер штормового окна 14.08 шёл по
золоту с еврошными GridStep=22 / TakeProffit=21 при собственных 237/144.

    python -X utf8 scripts/t041_smoke.py
    python -X utf8 scripts/t041_smoke.py --from 2026-01-01 --to 2026-01-06
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import re
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CARD = os.path.join(ROOT, "run_catalog", "T42_XAUUSD_1M", "fold7_IS",
                    "XAUUSD_NA_NA_NA_BS_73730c78.json")
AGENT_LOGS = r"<MT5_TESTER_HOME>\Tester\Agent-127.0.0.1-3000\logs"

# EA input name -> SupervisorConfig base field prefix. Mirrors
# config._DYNAMIC_BASE_EA_INPUTS inverted; MaxOpenOrders is checked too, since
# run_backtest_pass emits it by its own route and a regression there looks
# identical from the agent log.
PRIMARY = {
    "GridStep": "grid_step_base_pips",
    "TakeProffit": "take_proffit_base_pips",
    "Mult": "multi_lots_factor_base",
    "MultStop": "mult_stop_base",
    "MaxLotCoef": "max_lot_base",
    "MaxOpenOrders": "max_open_orders_base",
}
_LINE = re.compile(r"\b([SB]_(?:" + "|".join(PRIMARY) + r"))=(\S+)")


def _newest_agent_log() -> str | None:
    logs = sorted(glob.glob(os.path.join(AGENT_LOGS, "*.log")), key=os.path.getmtime)
    return logs[-1] if logs else None


# Максимальный разрыв в СТРОКАХ внутри одного дампа входов. Группировать по
# метке времени нельзя: тестер печатает блок за две-три миллисекунды, и
# 15.08 дамп разъехался на .602/.603 - разбор объявил "S_GridStep вообще нет
# в дампе" на прогоне, где он был. Соседние проходы разделены тысячами строк,
# так что порог с большим запасом.
_DUMP_LINE_GAP = 500


def read_input_dumps(path: str) -> list[tuple[str, dict[str, str]]]:
    """Every [timestamp, {input: value}] block the tester printed in this log.
    Logs are UTF-16; a dump is one burst of input lines close together in the
    file, NOT one sharing an exact millisecond."""
    dumps: list[tuple[str, dict[str, str]]] = []
    cur = None
    last_idx = None
    with io.open(path, "r", encoding="utf-16", errors="replace") as f:
        for idx, line in enumerate(f):
            m = _LINE.search(line)
            if not m:
                continue
            parts = line.split("\t")
            ts = parts[2] if len(parts) > 2 else "?"
            if cur is None or last_idx is None or idx - last_idx > _DUMP_LINE_GAP:
                cur = (ts, {})
                dumps.append(cur)
            last_idx = idx
            # exactly-once check: a duplicate key inside ONE dump is the bug
            if m.group(1) in cur[1]:
                cur[1][m.group(1) + "  <ДУБЛЬ>"] = m.group(2)
            else:
                cur[1][m.group(1)] = m.group(2)
    return dumps


def load_cfg(symbol: str):
    from python_bridge.config import SupervisorConfig, TUNABLE_FIELDS
    c = json.load(open(CARD, encoding="utf-8"))["config"]
    cfg = SupervisorConfig(symbol=symbol, timeframe="H1")
    for field in TUNABLE_FIELDS:
        if field in c:
            setattr(cfg, field, c[field])
    cfg.use_probe = c.get("use_probe", False)
    cfg.vol_candle_max_size = 0  # тот же выключенный фильтр, что в замере 14.08
    problems = cfg.validate()
    if problems:
        raise SystemExit(f"config invalid: {problems}")
    return cfg


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--from", dest="a", default="2026-01-01")
    ap.add_argument("--to", dest="b", default="2026-01-06")
    ap.add_argument("--deposit", type=float, default=1_000_000.0)
    ap.add_argument("--timeout-sec", type=int, default=1800)
    ap.add_argument("--no-dispatch", action="store_true",
                     help="только прочитать журнал агента, без реального прохода")
    a = ap.parse_args(argv)

    cfg = load_cfg(a.symbol)
    date_from, date_to = datetime.fromisoformat(a.a), datetime.fromisoformat(a.b)

    log_path = _newest_agent_log()
    before = read_input_dumps(log_path) if log_path else []
    panel_before = before[-1][1] if before else {}
    print(f"журнал агента: {log_path}")
    print(f"панель ДО прогона (последний дамп {before[-1][0] if before else '-'}):")
    for k in sorted(panel_before):
        print(f"    {k:18} = {panel_before[k]}")

    print(f"\nконфиг 73730c78, окно {a.a}..{a.b}, депозит {a.deposit:,.0f}")
    for ea, prefix in sorted(PRIMARY.items()):
        print(f"    B_{ea:15} = {getattr(cfg, prefix + '_buy')}"
              f"      S_{ea:15} = {getattr(cfg, prefix + '_sell')}")

    if not a.no_dispatch:
        from python_bridge.config import (candle_filter_tester_inputs, global_tester_inputs,
                                          per_side_tester_inputs)
        from python_bridge.optimize_supervisor_config import (_hide_terminal_window,
                                                              _show_terminal_window,
                                                              run_backtest_pass)
        from python_bridge.precompute_backtest_overrides import precompute, schedule_path

        out = schedule_path(a.symbol, file_name=f"setka_t041smoke_{a.symbol}.jsonl")
        print(f"\nprecomputing schedule -> {out}", flush=True)
        precompute(cfg, date_from, date_to, lookback_bars=400, out_path=out)

        print("dispatching real MT5 pass ...", flush=True)
        _show_terminal_window()
        try:
            result = run_backtest_pass(
                seq=int(time.time() * 1000), ea_name="release5", symbol=a.symbol,
                timeframe="H1", date_from=date_from, date_to=date_to,
                replay_file_name=os.path.basename(out), deposit=a.deposit, currency="USD",
                leverage=500, model=4, max_spread=50,
                final_grid_date=date_to.strftime("%Y.%m.%d"), timeout_sec=a.timeout_sec,
                per_side_inputs=per_side_tester_inputs(cfg),
                max_open_orders=(cfg.max_open_orders_base_buy, cfg.max_open_orders_base_sell),
                global_inputs={**candle_filter_tester_inputs(cfg), **global_tester_inputs(cfg)},
            )
        finally:
            _hide_terminal_window()
        # T-092: trades у MT5 - это STAT_TRADES, ПОЗИЦИИ, не корзины
        print(f"REAL MT5 : profit={result.get('profit')} "
              f"trades={result.get('trades')} (позиции)")

    log_path = _newest_agent_log()
    after = read_input_dumps(log_path)
    if not after:
        print("\n[ПРОВАЛ] в журнале агента нет ни одного дампа входов")
        return 1
    ts, panel = after[-1][0], after[-1][1]
    print(f"\nпанель ПОСЛЕ прогона (дамп {ts}):")
    for k in sorted(panel):
        print(f"    {k:18} = {panel[k]}")

    ok = True

    print("\n1) советник загрузил значения конфига:")
    for ea, prefix in sorted(PRIMARY.items()):
        for side, pfx in (("buy", "B_"), ("sell", "S_")):
            key, want = f"{pfx}{ea}", getattr(cfg, f"{prefix}_{side}")
            got = panel.get(key)
            if got is None:
                print(f"  [НЕТ] {key} вообще нет в дампе")
                ok = False
            elif abs(float(got) - float(want)) > 1e-9:
                print(f"  [НЕТ] {key} = {got}, а конфиг говорит {want}")
                ok = False
            else:
                print(f"  [ДА ] {key} = {got}")

    print("\n2) проверка могла провалиться (панель когда-то держала ДРУГОЕ):")
    # Ищем НЕ предыдущий дамп, а последний ОТЛИЧАЮЩИЙСЯ. После первой же
    # успешной проверки предыдущий дамп совпадает с конфигом, и утверждение
    # выродилось бы в вечное «не показать» - то есть в третий молчащий прибор.
    witness = None
    for ts_prev, dump in reversed(before):
        diff = {k: dump[k] for k in dump
                if k in panel and dump[k] != panel[k]}
        if diff:
            witness = (ts_prev, diff)
            break
    if witness is None:
        print("  [ ? ] в этом журнале нет дампа, отличного от конфига - различие не показать")
        print("      ИСТОРИЧЕСКАЯ УЛИКА (14.08 19:53:56, до правки T-041): панель держала")
        print("      S_/B_GridStep=22, TakeProffit=21/22, Mult=1.50/1.43, MultStop=0,")
        print("      MaxLotCoef=0.00 на золотом конфиге со своими 237/144 и 41/58.")
    else:
        print(f"  [ДА ] последний отличавшийся дамп {witness[0]}:")
        for k in sorted(witness[1]):
            print(f"       {k}: было {witness[1][k]} -> стало {panel[k]}")

    print("\n3) дублей входов нет:")
    dupes = [k for k in panel if "ДУБЛЬ" in k]
    if dupes:
        print(f"  [НЕТ] задвоены: {dupes}")
        ok = False
    else:
        print("  [ДА ] каждый первичный вход встречается ровно один раз")

    print("\nИТОГ:", "ПРОЙДЕНО" if ok else "ПРОВАЛ")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
