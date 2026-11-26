"""Reads the two diagnostic JSONL files bridge_grid_stats.mqh / bridge_result.mqh
append to on every Strategy Tester pass, and reports the numbers a human
actually wants to look at:

- setka_grid_stats.jsonl: one line per grid cycle (levels reached, direction,
  lifetime, net profit) - see logic/bridge/bridge_grid_stats.mqh.
- setka_pass_history.jsonl: one line per Tester pass (recovery_factor, profit,
  equity_dd, trades, sharpe_ratio) - see logic/bridge/bridge_result.mqh.

Both files are append-only and accumulate across an entire optuna search (or
however many manual passes you run) until deleted, so this script always
reports "everything gathered so far", not just the last run.

schema_version (2026-07-05): bridge_grid_stats.mqh's cycle-grouping algorithm
was rewritten after a real bug was found (position_id/base_ticket comment
parsing could silently merge distinct real cycles into one reported row -
see the file's own docstring for the full story). Rows written by the fixed
version carry "schema_version": 2; anything without that field predates the
fix and may have merged/mis-grouped cycles - by default this script excludes
those rows from summaries entirely rather than silently mixing trustworthy
and untrustworthy rows into one average. Pass --include-legacy to combine
them anyway (e.g. for a rough historical trend where exact level/cycle
counts don't matter).

Usage:
    python -m python_bridge.analyze_grid_stats
    python -m python_bridge.analyze_grid_stats --include-legacy
"""

from __future__ import annotations

import argparse
import json
import os

from .write_command import common_files_dir

GRID_STATS_FILE_NAME = "setka_grid_stats.jsonl"
PASS_HISTORY_FILE_NAME = "setka_pass_history.jsonl"

CURRENT_SCHEMA_VERSION = 2

LEVEL_BUCKETS = [1, 2, 3]  # anything >= 4 folds into one "4+" bucket


def _read_jsonl(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    rows = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _bucket(levels: int) -> str:
    for b in LEVEL_BUCKETS:
        if levels == b:
            return str(b)
    return "4+"


def _split_by_schema(cycles: list[dict]) -> tuple[list[dict], list[dict]]:
    """Returns (current_schema, legacy) - legacy rows predate the
    2026-07-05 cycle-grouping bugfix and have no schema_version field at
    all (or an older one), so they may have merged distinct real cycles
    into one reported row - see this module's docstring."""
    current, legacy = [], []
    for c in cycles:
        (current if c.get("schema_version") == CURRENT_SCHEMA_VERSION else legacy).append(c)
    return current, legacy


def summarize_grids(cycles: list[dict], include_legacy: bool = False) -> None:
    current, legacy = _split_by_schema(cycles)

    if legacy:
        if include_legacy:
            print(f"ВНИМАНИЕ: {len(legacy)} строк без current schema_version включены по --include-legacy - "
                  f"эти циклы могли быть неверно сгруппированы старым багом bridge_grid_stats.mqh.")
            cycles = current + legacy
        else:
            print(f"Пропускаю {len(legacy)} устаревших строк (без schema_version={CURRENT_SCHEMA_VERSION}) - "
                  f"могли быть неверно сгруппированы старым багом bridge_grid_stats.mqh. "
                  f"Используй --include-legacy, чтобы всё же учесть их.")
            cycles = current
    else:
        cycles = current

    closed = [c for c in cycles if c["closed"]]
    open_ = [c for c in cycles if not c["closed"]]

    print(f"Всего сеток (циклов): {len(cycles)}  (закрытых: {len(closed)}, ещё открытых на конец прохода: {len(open_)})")
    if not closed:
        print("Нет закрытых сеток для статистики.")
        return

    total_profit = sum(c["profit"] for c in closed)
    print(f"Суммарный net PnL по закрытым сеткам: {total_profit:.2f}")
    print()

    buckets: dict[str, list[dict]] = {}
    for c in closed:
        buckets.setdefault(_bucket(c["levels"]), []).append(c)

    order = [str(b) for b in LEVEL_BUCKETS] + ["4+"]
    header = f"{'колен':>6} | {'сеток':>6} | {'% от кол-ва':>11} | {'сумм. profit':>13} | {'% от прибыли':>12} | {'win rate':>9} | {'ср. время жизни, ч':>18}"
    print(header)
    print("-" * len(header))

    for key in order:
        rows = buckets.get(key, [])
        if not rows:
            continue
        n = len(rows)
        profit_sum = sum(r["profit"] for r in rows)
        wins = sum(1 for r in rows if r["profit"] > 0)
        avg_lifetime = sum(r["lifetime_hours"] for r in rows) / n
        pct_count = 100.0 * n / len(closed)
        pct_profit = (100.0 * profit_sum / total_profit) if total_profit != 0 else float("nan")
        win_rate = 100.0 * wins / n
        print(f"{key:>6} | {n:>6} | {pct_count:>10.1f}% | {profit_sum:>13.2f} | {pct_profit:>11.1f}% | {win_rate:>8.1f}% | {avg_lifetime:>18.1f}")


def summarize_passes(passes: list[dict]) -> None:
    print()
    print(f"Всего проходов тестера в истории: {len(passes)}")
    if not passes:
        return

    def _avg(key: str) -> float:
        vals = [p[key] for p in passes if key in p]
        return sum(vals) / len(vals) if vals else float("nan")

    print(f"Средний recovery_factor: {_avg('recovery_factor'):.3f}")
    print(f"Средний profit:          {_avg('profit'):.2f}")
    print(f"Средняя equity_dd:       {_avg('equity_dd'):.2f}")
    print(f"Средний sharpe_ratio:    {_avg('sharpe_ratio'):.3f}")
    print(f"Среднее число сделок:    {_avg('trades'):.1f}")

    best = max(passes, key=lambda p: p.get("recovery_factor", float("-inf")))
    print(f"Лучший проход по recovery_factor: {best}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--include-legacy", action="store_true",
                         help="Include rows written before the 2026-07-05 bridge_grid_stats.mqh bugfix "
                              "(no schema_version field) - they may have merged distinct cycles, excluded by default.")
    args = parser.parse_args()

    grid_stats_path = os.path.join(common_files_dir(), GRID_STATS_FILE_NAME)
    pass_history_path = os.path.join(common_files_dir(), PASS_HISTORY_FILE_NAME)

    cycles = _read_jsonl(grid_stats_path)
    passes = _read_jsonl(pass_history_path)

    print(f"Читаю {grid_stats_path}")
    print(f"Читаю {pass_history_path}")
    print()

    summarize_grids(cycles, include_legacy=args.include_legacy)
    summarize_passes(passes)


if __name__ == "__main__":
    main()
