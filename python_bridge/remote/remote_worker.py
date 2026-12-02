"""Compute-only trial runner for a machine WITHOUT MT5 access (Linux - the
MetaTrader5 Python package doesn't exist there, MT5 is a Windows application).

Since 2026-08-01 this is a THIN ADAPTER: it delegates to the ONE canonical
run_one_trial in loadtest/supervisor_worker.py with require_cache=True (every
tick/bar/rates load is cache-only - a miss raises tick_cache.CacheMiss instead of
a live fetch). Before this, remote had its OWN copy of run_one_trial, and the two
drifted twice in one session (the static_mode gap that broke the dispatcher; the
vol/trade-window field defaults) - exactly the "two copies diverge" class. There
is now one implementation.

Linux-safety is preserved by construction: supervisor_worker has no module-level
MT5 import, and its run_one_trial imports mt5_feed LAZILY inside the
require_cache=False branch only - so this delegation (require_cache=True) never
touches MetaTrader5. This module still never imports mt5_feed itself.

Usage:
    python3 -m python_bridge.remote.remote_worker <config.json> <symbol> <date_from> <date_to> [options]

Deploy: copy the whole python_bridge/ package to the remote machine, sync
tick_cache/ (see sync_cache.py), pip install the pure-Python deps (pandas, numpy,
pyarrow - NOT MetaTrader5), then invoke exactly like supervisor_worker.py.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime

from python_bridge.loadtest.supervisor_worker import run_one_trial as _core_run_one_trial


def run_one_trial(cfg_dict: dict, symbol: str, date_from: datetime, date_to: datetime,
                  reference_deposit: float = 10000.0, grace_period_days: int = 21,
                  direction: str = "both", cache_dir: str | None = None,
                  check_stop_out: bool = False, account_leverage: int = 500,
                  stop_out_level_percent: float = 50.0, enable_costs: bool = False,
                  truncate_at_stop_out: bool = False, use_ledger_sweep: bool = False,
                  enable_swap: bool = False, enable_commission: bool = False,
                  delay_min_ms: int = 50, delay_max_ms: int = 200,
                  use_interleaved: bool = False, static_mode: bool = False,
                  conversion_mode: str = "static") -> dict:
    """Delegate to the canonical run_one_trial with require_cache=True (no-MT5,
    cache-only). Byte-identical to loadtest/supervisor_worker on cached data -
    verified by scripts/diff_workers.py."""
    return _core_run_one_trial(
        cfg_dict, symbol, date_from, date_to, reference_deposit=reference_deposit,
        grace_period_days=grace_period_days, direction=direction,
        check_stop_out=check_stop_out, account_leverage=account_leverage,
        stop_out_level_percent=stop_out_level_percent, enable_costs=enable_costs,
        truncate_at_stop_out=truncate_at_stop_out, use_ledger_sweep=use_ledger_sweep,
        enable_swap=enable_swap, enable_commission=enable_commission,
        delay_min_ms=delay_min_ms, delay_max_ms=delay_max_ms,
        use_interleaved=use_interleaved, static_mode=static_mode,
        require_cache=True, cache_dir=cache_dir, conversion_mode=conversion_mode)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config_path")
    parser.add_argument("symbol")
    parser.add_argument("date_from", help="YYYY-MM-DD")
    parser.add_argument("date_to", help="YYYY-MM-DD")
    parser.add_argument("--reference-deposit", type=float, default=10000.0)
    parser.add_argument("--grace-period-days", type=int, default=21)
    parser.add_argument("--direction", choices=["both", "buy", "sell"], default="both")
    parser.add_argument("--cache-dir", default=None)
    parser.add_argument("--no-slice-cache", action="store_true",
                        help="не оставлять на диске parquet среза покрывающего окна "
                             "(кампании на тысячу окон: 470 срезов по 334 МБ довели /data "
                             "до 100% 08.09); провенанс называет покрывающее окно")
    parser.add_argument("--check-stop-out", action="store_true")
    parser.add_argument("--account-leverage", type=int, default=500)
    parser.add_argument("--stop-out-level-percent", type=float, default=50.0)
    parser.add_argument("--enable-costs", action="store_true")
    parser.add_argument("--truncate-at-stop-out", action="store_true")
    parser.add_argument("--use-ledger-sweep", action="store_true")
    parser.add_argument("--enable-swap", action="store_true")
    parser.add_argument("--enable-commission", action="store_true")
    parser.add_argument("--delay-min-ms", type=int, default=50)
    parser.add_argument("--delay-max-ms", type=int, default=200)
    parser.add_argument("--conversion-mode", choices=("static", "portfolio", "fast"), default="static",
                        help="static = one spec-fetch-time rate (default, unchanged); "
                             "portfolio = per-tick ConversionFeed (CORE_LOG #108 UPDATE 18)")
    parser.add_argument("--interleaved", action="store_true",
                        help="run both sides through the fast interleaved driver on one "
                             "shared account so the EA's account-level guards actually "
                             "fire - mirrors loadtest/supervisor_worker.py's flag")
    parser.add_argument("--static-mode", action="store_true",
                        help="run the config's own base geometry with no ATR/vol/ADX/"
                             "schedule layer (for a bridged .set) - mirrors "
                             "loadtest/supervisor_worker.py's flag")
    args = parser.parse_args()

    # КЛАПАН СРЕЗА (09.09.2026): включаем ДО первой загрузки ленты. Переменная
    # среды сюда не доезжает - воркеров поднимает сервер очереди со своим
    # окружением, поэтому решение едет флагом задания и оседает в worker_flags
    # карточки: по ней потом видно, материализовался срез или нет.
    if getattr(args, "no_slice_cache", False):
        import os as _os                      # модуль не импортирует os наверху
        _os.environ["NEVOD_NO_SLICE_CACHE"] = "1"

    # Provenance preflight (2026-07-25): the FARMNODE remote box is synced by
    # scp/rsync WITHOUT git, so an old core can silently linger here - exactly
    # the "работают на старом ядре/тиках" bite. check_worker() fingerprints the
    # engine on disk (core_sha256, git-independent) and, if the dispatcher
    # pinned NEVOD_EXPECT_CORE/_COMMIT/_FLAGS, refuses to run on a mismatch
    # under NEVOD_STRICT_PROVENANCE=1. Stamped into the result below.
    from python_bridge import provenance
    prov = provenance.check_worker(engine="remote-worker")
    # self-reap when batch_runner dies (NEVOD_PARENT_PID; 2026-07-26) - the
    # lease suicide/hard kill path must never leave workers grinding orphaned
    provenance.install_parent_watchdog()

    with open(args.config_path) as f:
        cfg_dict = json.load(f)

    result = run_one_trial(
        cfg_dict, args.symbol,
        datetime.strptime(args.date_from, "%Y-%m-%d"),
        datetime.strptime(args.date_to, "%Y-%m-%d"),
        reference_deposit=args.reference_deposit,
        grace_period_days=args.grace_period_days,
        direction=args.direction,
        cache_dir=args.cache_dir,
        check_stop_out=args.check_stop_out,
        account_leverage=args.account_leverage,
        stop_out_level_percent=args.stop_out_level_percent,
        enable_costs=args.enable_costs,
        truncate_at_stop_out=args.truncate_at_stop_out,
        use_ledger_sweep=args.use_ledger_sweep,
        enable_swap=args.enable_swap,
        enable_commission=args.enable_commission,
        delay_min_ms=args.delay_min_ms,
        delay_max_ms=args.delay_max_ms,
        use_interleaved=args.interleaved,
        static_mode=args.static_mode,
        conversion_mode=args.conversion_mode,
    )
    result["provenance"] = prov
    print(json.dumps(result, default=str))


if __name__ == "__main__":
    main()
