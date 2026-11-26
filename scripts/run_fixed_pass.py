# -*- coding: utf-8 -*-
"""Runs ONE fixed-config Python-engine pass for an EXISTING catalog card
(by run_id), with an explicit deposit/piggy-bank (ledger_sweep) override,
and persists it as a new test_run - the building block behind
scripts/complete_card.py's M1 standard-format completion (ROADMAP.md §M,
still WIP) and the manager "fixed_pass" task type.

Deliberately NOT a search (no Optuna involved) - the card's config is
already known, this just re-runs it under different money settings, via
the SAME real single-trial function every optimization campaign trial
uses (python_bridge.loadtest.supervisor_worker.run_one_trial), under the
LAB_MANUAL full recipe (swap+commission, stop-out check+truncate,
0/0 delay, 1:500 leverage) so it's comparable to every other catalog
entry.

Usage:
    python scripts/run_fixed_pass.py <run_id> --deposit 1000000
        [--catalog run_catalog/EURUSD_v5_fullcosts] [--symbol EURUSD]
        [--ledger-sweep] [--date-from 2025-01-01] [--date-to 2025-06-01]

date_from/date_to default to the card's own most recent python-engine
test_run period (same window every other standard pass for this card
uses) when omitted - there is no "full tick history" lookup yet (that
would need a tick_cache coverage-range helper that doesn't exist today,
see python_bridge/catalog/standard_format.py's module docstring); M1's
"infinite balance run across the FULL tick history" draft is therefore
only partially met - same window, just a very large deposit - disclosed
here rather than silently assumed correct.
"""
# netprofit:ok - печатает итог одного фиксированного прохода по существующей карточке, вердикта не выносит.
# Правило и цена ошибки: scripts/net_profit_lint.py (T-315, 15.09.2026).
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.catalog.store import RunCatalog  # noqa: E402
from python_bridge.loadtest.supervisor_worker import run_one_trial  # noqa: E402
from python_bridge.search_space import compat_flags_from_fields  # noqa: E402


def _existing_period(doc: dict) -> tuple[str, str]:
    for tr in reversed(doc.get("test_runs", [])):
        if tr.get("engine") == "python" and tr.get("period"):
            p = tr["period"]
            if p[0] and p[1]:
                return p[0], p[1]
    raise ValueError(
        f"run_id {doc.get('run_id')!r} has no python-engine test_run to reuse a period from - "
        f"pass --date-from/--date-to explicitly"
    )


def _static_twin_armed_levers(config: dict, symbol: str) -> dict:
    """T-600 E3: {"field (side)": value} of the nevod-only levers a card's config carries that static mode would switch off (python_bridge.config.static_off_levers); {} when it carries none."""
    import dataclasses
    from python_bridge.config import SupervisorConfig, static_off_levers
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    return static_off_levers(SupervisorConfig(symbol=symbol, **{k: v for k, v in config.items() if k in names and k != "symbol"}))


def run_fixed_pass(catalog: RunCatalog, run_id: str, symbol: str, deposit: float,
                    ledger_sweep: bool, date_from: str | None = None,
                    date_to: str | None = None, save: bool = True,
                    host: str | None = None, grace_period_days: int = 21,
                    require_cache: bool = False,
                    cache_dir: str | None = None,
                    sink: dict | None = None,
                    config_patch: dict | None = None,
                    delay_ms: tuple | None = None,
                    enable_swap: bool = True,
                    force_static: bool = False,
                    use_interleaved: bool = False) -> dict:
    """Real engine call + real persistence - the one implementation both
    this script's main() and scripts/complete_card.py import, so neither
    duplicates the recipe/call shape. Returns run_one_trial()'s metrics
    dict. save=False mirrors verify_catalog_run.py's --no-save escape
    hatch (print/inspect without writing).

    host: TEMPORARY (2026-07-13, see python_bridge.remote.ssh_jobs's
    KNOWN_WORKERS/run_remote_fixed_pass docstrings) - a symbolic worker name
    ("farmnode") to run the compute-heavy engine call there over ssh instead of
    locally. The catalog read/write around it stays 100% local either way -
    only run_one_trial() itself moves."""
    doc = catalog.get_document(run_id)
    # config_patch (T-414, 22.09.2026): ТОЧЕЧНАЯ правка конфига карточки для
    # опыта, где надо развести два различия. Пример, ради которого добавлено:
    # чужая лента отличается от нашей И спредом, И плотностью тиков. Рука
    # "наши тики с чужим спредом" (spread_pad_pips) отделяет одно от другого;
    # без неё вывод звучал бы "что-то из двух". Карточка на диске не меняется
    # - правится только копия, уходящая в движок.
    if config_patch:
        doc = dict(doc)
        doc["config"] = dict(doc.get("config", {}), **config_patch)
    if date_from is None or date_to is None:
        date_from, date_to = _existing_period(doc)

    dt_from = datetime.strptime(date_from[:10], "%Y-%m-%d")
    dt_to = datetime.strptime(date_to[:10], "%Y-%m-%d")

    # static_mode auto-detection (task #62/#96 follow-up, 2026-07-18): this
    # card's config already carries use_adx_gate/use_probe/vol_ratio_min/max
    # (however it was created) - the SAME canonical check the catalog's
    # mt5_compatible column/.set export use decides whether THIS pass should
    # also be genuinely static (no schedule, no policy.py at all), so every
    # one of a card's M1 standard passes stays consistently static or
    # consistently adaptive, never a mix. A card whose config isn't
    # compatible runs adaptively as before - nothing changes for it.
    cfg_for_check = doc.get("config", {})
    static_mode = compat_flags_from_fields(
        cfg_for_check.get("use_adx_gate", True), cfg_for_check.get("use_probe", False),
        cfg_for_check.get("vol_ratio_min", 0.5), cfg_for_check.get("vol_ratio_max", 3.0),
    )["mt5_compatible"]
    # force_static (T-582, 11.10.2026): the STATIC twin of a card - the schedule is OFF whatever the card's own fields say. The detection above keeps
    # every champion adaptive (use_adx_gate True, vol_ratio bounds not pinned), but the live bots trade without a schedule; the twin of
    # scripts/t556_static_twin.py reaches the same mode through run_one_trial(static_mode=True). False (the default) keeps the detection word for word.
    if force_static:
        static_mode = True
        # T-600 E3 (18.10.2026): the static mode switches the nevod-only levers off WITHOUT a word (config.STATIC_OFF_LEVERS: the depth close, the take decay, the money and age closes, the partial exit,
        # the risk-off, the no-loss swap), and the T-477 refusal does not see it (it reads the settings AFTER the zeroing). A twin that quietly drops the lever its config or its patch carries is a
        # different thing wearing the champion's name, so it is refused here, where the card and the patch are both in hand; a patch that clears the field says the twin is meant to run without it.
        _armed = _static_twin_armed_levers(doc.get("config", {}), symbol)
        if _armed:
            raise ValueError("run_fixed_pass: force_static=True (the static twin) would switch off, without a word, %s - nevod-only levers the real EA has no counterpart for (T-600 E3). "
                             "Run the non-static route to keep them, or clear them in config_patch to say that the twin is meant to run without them."
                             % ", ".join("%s=%r" % kv for kv in _armed.items()))

    # THE MODE IS NORMALISED BEFORE EITHER PATH (T-480, 28.09.2026). The local path is safe because the
    # engine normalises the strings itself (stop_out._ledger_mode); the REMOTE path handed the string on to
    # ssh_jobs, which only asks whether it is non-empty - so "none" reached the farm worker as
    # --use-ledger-sweep, the stop-out was judged in sweep mode, and the card was labelled "none". The farm
    # worker has no withdraw mode at all, so withdraw is refused there instead of silently becoming sweep.
    mode_name = ("none" if ledger_sweep in (False, None, "none")
                 else ("sweep" if ledger_sweep in (True, "sweep") else str(ledger_sweep)))
    if host and mode_name not in ("none", "sweep"):
        raise ValueError("run_fixed_pass: the remote worker has no ledger mode %r (only none and sweep)"
                         % mode_name)

    # enable_swap (T-532, 03.10.2026): False is the SWAP-OFF arm of the long-history question 'is the era contrast partly today's swap
    # rates applied to 2008-2022?'. Static lots keep the trades identical, only the account is not charged; the default True is the
    # recipe word for word. The remote worker has no such switch, so it is refused instead of silently running with swap.
    if host and use_interleaved:
        raise ValueError("run_fixed_pass: the remote worker has no interleaved driver here (use_interleaved is local only; T-594)")
    if host and not enable_swap:
        raise ValueError("run_fixed_pass: the remote worker cannot switch swap off (enable_swap=False is local only)")
    if host:
        # The remote path carries static_mode too (T-224, 06.09.2026). The
        # 2026-07-18 note here said remote_worker had no --static-mode flag;
        # it has had one since 08.2026, and this call simply never passed it -
        # the second silent adaptive path found by the T-224 review.
        from python_bridge.remote.ssh_jobs import KNOWN_WORKERS, run_remote_fixed_pass
        worker = KNOWN_WORKERS[host]
        result = run_remote_fixed_pass(
            worker["remote_host"], worker["remote_repo_path"], worker["remote_python"],
            doc.get("config", {}), symbol, date_from[:10], date_to[:10],
            reference_deposit=deposit, use_ledger_sweep=(mode_name == "sweep"),
            remote_cache_dir=worker.get("remote_cache_dir"),
            grace_period_days=grace_period_days,
            static_mode=static_mode,
        )
    else:
        result = run_one_trial(
            doc.get("config", {}), symbol, dt_from, dt_to,
            reference_deposit=deposit, grace_period_days=grace_period_days,
            check_stop_out=True, truncate_at_stop_out=True,
            account_leverage=500, use_ledger_sweep=ledger_sweep,
            enable_swap=bool(enable_swap), enable_commission=True,
            # delay_ms (T-416, 23.09.2026): ИЗМЕРЕННАЯ задержка вместо
            # нулевой. Живой журнал даёт медиану 0.311 с и 95-ю квантиль
            # 1.178 с; весь корпус считан при 0/0, и это допущение стоило
            # проверить, а не объявить безвредным. None - прежний путь
            # слово в слово.
            delay_min_ms=(delay_ms[0] if delay_ms else 0),
            delay_max_ms=(delay_ms[1] if delay_ms else 0),
            static_mode=static_mode,
            # ЧУЖАЯ ЛЕНТА (T-414, 22.09.2026). cache_dir уводит загрузку в
            # ОТДЕЛЬНОЕ хранилище, а require_cache запрещает молчаливый
            # добор из MT5: без него промах кэша ушёл бы к нашему брокеру и
            # подменил бы опыт наполовину, не сказав ни слова. Значения по
            # умолчанию (False/None) повторяют прежний путь дословно.
            require_cache=require_cache, cache_dir=cache_dir,
            # T-594 (12.10.2026): the interleaved driver (both sides in one pass, delay 0/0): the ONLY local driver that executes close_basket_at_age_hours
            # (T-477: the per-side fast engine refuses it). False repeats the earlier call word for word.
            use_interleaved=bool(use_interleaved),
        )
    # sink: СЫРОЙ результат наружу, когда вызывающему нужны не только
    # метрики (T-414: список корзин для парной таблицы, число тиков
    # ленты и spread_pad_pips - книга издержек руки). По умолчанию
    # None, и тогда поведение прежнее слово в слово.
    if sink is not None:
        sink.update(result)
    metrics = result["metrics"]
    if result.get("stop_out") is not None:
        metrics["stop_out"] = result["stop_out"]

    # Real footprint logging (2026-07-13) - closes a gap flagged in
    # PROGRESS.txt back when AdaptiveScheduler's live peak_wset tracking
    # was added: optimize_supervisor_config_fast.py already prints a
    # "[mem-calibration] tick_count=... peak_memory_mb=..." line per
    # campaign trial specifically so REAL data could someday replace the
    # coarse "~2x the light-worker estimate" guess the memory model has
    # used since - but run_fixed_pass.py (this project's OTHER heavy-
    # recipe caller, same run_one_trial call shape) never surfaced the
    # same numbers, even though run_one_trial/remote_worker already
    # compute them. Persisted onto the metrics dict too (not just
    # printed) - every REAL run from here on adds one more honest data
    # point for python_bridge/loadtest/benchmark_memory_scaling_heavy.py's
    # eventual refit, without needing a dedicated sweep every time.
    if result.get("tick_count") is not None and result.get("peak_memory_mb") is not None:
        print(f"[mem-calibration] run={run_id} tick_count={result['tick_count']} "
              f"peak_memory_mb={result['peak_memory_mb']} deposit={deposit} host={host or 'local'}",
              file=sys.stderr)
        metrics["_tick_count"] = result["tick_count"]
        metrics["_peak_memory_mb"] = result["peak_memory_mb"]

    # T-073: кривые приезжают в result и раньше не переносились в карточку.
    if result.get("hourly_curves"):
        metrics["hourly_curves"] = result["hourly_curves"]
    # РЕЖИМ ПИШЕТСЯ ДВАЖДЫ, И ЭТО НЕ ИЗБЫТОЧНОСТЬ. Колонка ledger_sweep в
    # реестре - целочисленная (store.py:564 делает int()), поэтому строка
    # "withdraw" её рушит: 22.09.2026 так погибли четыре готовых прогона -
    # движок отработал 132 млн тиков, а запись упала. В колонку идёт
    # булево "вывод вообще был", а ИМЕННО КАКОЙ режим - в метрики, где оно
    # переживёт и будет видно тому, кто станет сравнивать карточки.
    metrics["ledger_mode"] = mode_name
    if save:
        catalog.add_test_result(
            run_id, engine="python", period=(date_from[:10], date_to[:10]),
            metrics=metrics, warnings=result.get("warnings"),
            deposit=deposit, ledger_sweep=(mode_name != "none"),
            tick_cache_sha256=result.get("tick_cache_sha256"),
        )
    return metrics


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_id")
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog", "EURUSD_v5_fullcosts"))
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--ledger-sweep", action="store_true",
                    help="alias for --ledger-mode sweep (kept for old callers)")
    ap.add_argument("--ledger-mode", choices=("none", "sweep", "withdraw"),
                    default=None,
                    help="none: profit stays on the account (real MT5). "
                         "withdraw: working capital kept at the STARTING "
                         "level, the excess is taken out, a loss is worked "
                         "off first - this is what withdrawing profit means. "
                         "sweep: every win leaves for good and losses stay - "
                         "confiscation, a pessimistic bound, not a policy.")
    ap.add_argument("--date-from", default=None, help="YYYY-MM-DD (default: reuse the card's own period)")
    ap.add_argument("--date-to", default=None, help="YYYY-MM-DD (default: reuse the card's own period)")
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--host", default=None, help="run the engine call on a remote worker, e.g. farmnode (TEMPORARY, see ssh_jobs.KNOWN_WORKERS)")
    ap.add_argument("--grace-period-days", type=int, default=21,
                     help="extra lookback so a still-open grid at date_to can close naturally - see run_one_trial's docstring. Clamped to now() by tick_cache.py if date_to+this overshoots the present.")
    args = ap.parse_args()

    # --ledger-mode бьёт --ledger-sweep, а вместе они спорят - и это
    # говорится вслух, а не разрешается молча в чью-то пользу.
    if args.ledger_mode and args.ledger_sweep and args.ledger_mode != "sweep":
        ap.error("--ledger-sweep и --ledger-mode %s противоречат друг другу"
                 % args.ledger_mode)
    mode = args.ledger_mode or ("sweep" if args.ledger_sweep else "none")

    catalog = RunCatalog(args.catalog)
    try:
        metrics = run_fixed_pass(
            catalog, args.run_id, args.symbol, args.deposit, mode,
            date_from=args.date_from, date_to=args.date_to, save=not args.no_save,
            host=args.host,
            # T-558 (06.10.2026): the flag was parsed above and never passed on, so the CLI always ran with 21.
            grace_period_days=args.grace_period_days,
        )
    finally:
        catalog.close()

    print(f"deposit={args.deposit} ledger_mode={mode}: "
          f"profit={metrics.get('net_profit')}, "
          f"recovery_factor={metrics.get('equity_recovery_factor', metrics.get('recovery_factor'))}")
    if not args.no_save:
        print(f"saved: engine=\"python\" test_run appended to {args.run_id}")


if __name__ == "__main__":
    main()
