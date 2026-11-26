# -*- coding: utf-8 -*-
"""Типизированные декларативные тикеты (А1 этап 3): args -> argv по
рецептам LAB_MANUAL; неизвестный тип - громкий отказ; verify_mt5 по
умолчанию невытесняемый."""

import sys

import pytest

from python_bridge.manager import task_types as T
from python_bridge.manager.daemon import build_argv
from python_bridge.manager.queue_store import QueueStore


def test_campaign_full_recipe_defaults():
    argv, cwd = T.build_typed_argv("campaign", {
        "symbol": "EURUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 2500, "catalog_dir": "run_catalog/TEST", "remote": True,
    })
    s = " ".join(argv)
    assert argv[0] == sys.executable
    assert "optimize_supervisor_config_fast" in s
    # полный рецепт LAB_MANUAL по умолчанию
    for flag in ("--check-stop-out", "--truncate-at-stop-out", "--enable-swap",
                 "--enable-commission", "--delay-min-ms 0", "--account-leverage 500",
                 "--remote-host worker@192.0.2.40", "--remote-python ./venv/bin/python"):
        assert flag in s
    assert "--tune-ladder" not in s
    assert cwd == T.ROOT


def test_campaign_active_fields_maps_to_tune_flag():
    argv, _ = T.build_typed_argv("campaign", {
        "symbol": "EURUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 60, "catalog_dir": "run_catalog/TEST",
        "active_fields": ["grid_step_base_pips_buy", "grid_step_base_pips_sell"],
    })
    assert "--tune" in argv
    assert argv[argv.index("--tune") + 1] == "grid_step_base_pips_buy,grid_step_base_pips_sell"


def test_campaign_no_active_fields_omits_tune_flag():
    argv, _ = T.build_typed_argv("campaign", {
        "symbol": "EURUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 60, "catalog_dir": "run_catalog/TEST",
    })
    assert "--tune" not in argv


def test_campaign_ladder_and_extra():
    argv, _ = T.build_typed_argv("campaign", {
        "symbol": "XAUUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 100, "catalog_dir": "c", "tune_ladder": True,
        "extra": ["--use-probe"],
    })
    s = " ".join(argv)
    assert "--tune-ladder" in s and s.endswith("--use-probe")


def test_campaign_ladder_argv_is_accepted_by_the_real_optimizer_parser():
    """Regression for ROADMAP.md's "Found, not fixed" latent bug (2026-07-12):
    _campaign() emits --tune-ladder whenever a ticket sets tune_ladder=True,
    but optimize_supervisor_config_fast.py (the script that argv actually
    dispatches to) used to have NO --tune-ladder flag defined - any such
    ticket would crash at dispatch with an argparse "unrecognized arguments"
    error. Nothing sets tune_ladder today (confirmed by a repo-wide grep), so
    this was unreachable rather than user-facing, but the dispatcher's own
    contract (build a command the target script actually accepts) was
    silently broken. Fixed 2026-07-15 by adding a real --tune-ladder flag to
    optimize_supervisor_config_fast.py (PLAN_CORE §3's ladder fields, see
    LADDER_TUNE_FIELDS/_resolve_active_fields there) - this test parses the
    REAL argv task_types.py would dispatch against the REAL argparse parser
    (via _build_parser(), not a subprocess) so a future refactor of either
    side that reintroduces the mismatch fails loudly here instead of only at
    dispatch time on a live campaign."""
    from python_bridge.optimize_supervisor_config_fast import _build_parser

    argv, _ = T.build_typed_argv("campaign", {
        "symbol": "XAUUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 100, "catalog_dir": "c", "tune_ladder": True,
    })
    # argv[0] is sys.executable, argv[1:3] are "-m"/module name (see
    # _campaign()) - the real script only ever sees argv[3:] (its own
    # sys.argv[1:]) when launched via `python -m ...`.
    assert argv[1:3] == ["-m", "python_bridge.optimize_supervisor_config_fast"]
    script_args = argv[3:]

    parser = _build_parser()
    args = parser.parse_args(script_args)  # raises SystemExit on any unrecognized flag

    assert args.tune_ladder is True


def test_campaign_default_deposit_leverage():
    # default 1:500 (setka-leverage-requirement), no explicit --deposit (CLI
    # default 10000), no unlimited artifacts
    argv, _ = T.build_typed_argv("campaign", {
        "symbol": "EURUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 60, "catalog_dir": "run_catalog/TEST",
    })
    s = " ".join(argv)
    assert "--leverage 500" in s and "--account-leverage 500" in s
    assert "--deposit" not in argv
    assert "--skip-margin-check" not in argv
    assert argv.count("--account-leverage") == 1  # not double-emitted


def test_campaign_custom_deposit_and_leverage():
    argv, _ = T.build_typed_argv("campaign", {
        "symbol": "EURUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 60, "catalog_dir": "run_catalog/TEST",
        "deposit": 5000, "leverage": 1000,
    })
    s = " ".join(argv)
    assert "--deposit 5000" in s
    assert "--leverage 1000" in s and "--account-leverage 1000" in s
    assert "--skip-margin-check" not in argv


def test_campaign_unlimited_deposit():
    # "Безлимитный": huge balance + skip margin prune (infinite-capital regime)
    argv, _ = T.build_typed_argv("campaign", {
        "symbol": "EURUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 60, "catalog_dir": "run_catalog/TEST",
        "unlimited_deposit": True, "deposit": 5000,  # unlimited wins over an explicit deposit
    })
    s = " ".join(argv)
    assert "--deposit 1000000000" in s
    assert "--skip-margin-check" in argv
    assert "--deposit 5000" not in s


def test_campaign_deposit_leverage_argv_accepted_by_real_parser():
    # the deposit/leverage/unlimited flags must exist in the real optimizer
    # parser (same guard as the ladder test) - a renamed flag fails here, not
    # only at dispatch on a live campaign
    from python_bridge.optimize_supervisor_config_fast import _build_parser
    argv, _ = T.build_typed_argv("campaign", {
        "symbol": "EURUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 60, "catalog_dir": "run_catalog/TEST",
        "unlimited_deposit": True, "leverage": 200,
    })
    args = _build_parser().parse_args(argv[3:])
    assert args.deposit == 1000000000.0
    assert args.skip_margin_check is True
    assert args.leverage == 200 and args.account_leverage == 200


def test_campaign_field_bounds_and_overrides_argv():
    argv, _ = T.build_typed_argv("campaign", {
        "symbol": "EURUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 60, "catalog_dir": "run_catalog/TEST",
        "field_bounds": {"grid_step_base_pips_buy": {"lo": 10, "hi": 40}},
        "field_overrides": {"gap_control": "op_stop", "revers_signal_to_open_first_order": False},
    })
    s = " ".join(argv)
    assert "--field-bounds" in argv
    assert argv[argv.index("--field-bounds") + 1] == "grid_step_base_pips_buy=10:40"
    assert "--field-overrides" in argv
    fo = argv[argv.index("--field-overrides") + 1]
    assert "gap_control=op_stop" in fo
    assert "revers_signal_to_open_first_order=false" in fo  # bool -> lowercase literal


def test_slow_verify_argv_top_pareto_runids():
    # fast->slow batch (#28/#29): candidate selection modes -> scripts/slow_verify.py
    base = {"catalog_dir": "run_catalog/X", "date_from": "2025-01-01", "date_to": "2025-06-01"}
    top, _ = T.build_typed_argv("slow_verify", {**base, "top": 5, "deposit": 5000})
    s = " ".join(top)
    assert "slow_verify.py" in s and "--top 5" in s and "--deposit 5000" in s
    par, _ = T.build_typed_argv("slow_verify", {**base, "pareto": True})
    assert "--pareto" in par and "--top" not in par
    rid, _ = T.build_typed_argv("slow_verify", {**base, "run_ids": ["a1", "b2"]})
    assert "--run-ids" in rid and rid[rid.index("--run-ids") + 1] == "a1,b2"


def test_slow_verify_is_a_known_type():
    assert "slow_verify" in T.known_types()


def test_bench_recompute_verify_fetch():
    argv, _ = T.build_typed_argv("bench", {"shards": "0,1", "of": 5, "workers": 8})
    assert "bench_xau_grid.py" in " ".join(argv) and "--workers 8" in " ".join(argv)

    argv, _ = T.build_typed_argv("recompute", {"catalog_dir": "run_catalog/X", "no_remote": True})
    assert "recompute_top.py" in argv[1] and "--no-remote" in argv

    argv, _ = T.build_typed_argv("py_verify", {"set_path": "sets/x.set", "symbol": "XAUUSD"})
    assert "verify_set.py" in " ".join(argv) and "--no-mt5" in argv

    argv, _ = T.build_typed_argv("verify_mt5", {"run_id": "abc123", "catalog_dir": "run_catalog/X"})
    assert "verify_catalog_run.py" in " ".join(argv) and "abc123" in argv

    argv, _ = T.build_typed_argv("fetch_ticks", {"symbol": "GBPUSD",
                                                 "date_from": "2022-01-01", "date_to": "2023-01-01"})
    assert "symbols.py" in " ".join(argv) and "fetch" in argv


def test_extend_ticket_builds_extend_card_window_argv():
    argv, _ = T.build_typed_argv("extend", {
        "run_id": "abc123", "catalog_dir": "run_catalog/X", "symbol": "EURUSD",
    })
    s = " ".join(argv)
    assert "extend_card_window.py" in s
    assert "abc123" in argv
    assert "--catalog run_catalog/X" in s
    assert "--symbol EURUSD" in s
    # new_date_to is optional - omitted when not given
    assert "--new-date-to" not in s


def test_daemon_build_argv_dispatches_typed_and_rejects_unknown(tmp_path):
    q = QueueStore(str(tmp_path))
    t = q.add("recompute", {"catalog_dir": "run_catalog/X"})
    argv, _ = build_argv(t)
    assert "recompute_top.py" in " ".join(argv)
    bad = q.add("nonsense", {})
    with pytest.raises(ValueError, match="неизвестный тип"):
        build_argv(bad)


def test_verify_mt5_is_non_preemptible_policy():
    assert "verify_mt5" in T.NON_PREEMPTIBLE_TYPES


def test_campaign_personal_flag_maps_to_personal_cli_flag():
    argv, _ = T.build_typed_argv("campaign", {
        "symbol": "EURUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 1, "catalog_dir": "run_catalog/TEST", "personal": True,
    })
    assert "--personal" in argv


def test_campaign_omits_personal_flag_by_default():
    argv, _ = T.build_typed_argv("campaign", {
        "symbol": "EURUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 60, "catalog_dir": "run_catalog/TEST",
    })
    assert "--personal" not in argv


def test_fixed_pass_builds_run_fixed_pass_argv():
    argv, _ = T.build_typed_argv("fixed_pass", {
        "run_id": "abc123", "catalog_dir": "run_catalog/X", "symbol": "EURUSD",
        "deposit": 1000000.0, "ledger_sweep": True,
    })
    s = " ".join(argv)
    assert "run_fixed_pass.py" in s
    assert "abc123" in argv
    assert "--deposit 1000000.0" in s
    assert "--ledger-sweep" in s
    assert "--catalog run_catalog/X" in s
    assert "--symbol EURUSD" in s


def test_fixed_pass_defaults_omit_ledger_sweep_flag():
    argv, _ = T.build_typed_argv("fixed_pass", {"run_id": "abc123"})
    assert "--ledger-sweep" not in argv
    assert "--deposit 10000.0" in " ".join(argv)


def test_complete_card_builds_complete_card_argv():
    argv, _ = T.build_typed_argv("complete_card", {
        "run_id": "abc123", "catalog_dir": "run_catalog/X", "symbol": "EURUSD",
    })
    s = " ".join(argv)
    assert "complete_card.py" in s
    assert "abc123" in argv
    assert "--catalog run_catalog/X" in s
    assert "--symbol EURUSD" in s


def test_basket_analyze_builds_basket_analyze_argv():
    argv, _ = T.build_typed_argv("basket_analyze", {
        "catalog_dir": "run_catalog/X", "basket_id": "bsk123",
    })
    s = " ".join(argv)
    assert "basket_analyze.py" in s
    assert "run_catalog/X" in argv
    assert "bsk123" in argv
    # optional window/deposit/leverage omitted by default
    assert "--date-from" not in s
    assert "--date-to" not in s
    assert "--deposit" not in s
    assert "--leverage" not in s


def test_basket_analyze_optional_window_and_deposit_leverage():
    argv, _ = T.build_typed_argv("basket_analyze", {
        "catalog_dir": "run_catalog/X", "basket_id": "bsk123",
        "date_from": "2025-01-01", "date_to": "2025-06-01",
        "deposit": 5000.0, "leverage": 200,
    })
    s = " ".join(argv)
    assert "--date-from 2025-01-01" in s
    assert "--date-to 2025-06-01" in s
    assert "--deposit 5000.0" in s
    assert "--leverage 200" in s


def test_basket_reopt_builds_basket_reopt_argv():
    argv, _ = T.build_typed_argv("basket_reopt", {
        "catalog_dir": "run_catalog/X", "basket_id": "bsk123", "n_trials": 30,
    })
    s = " ".join(argv)
    assert "basket_reopt.py" in s
    assert "run_catalog/X" in argv
    assert "bsk123" in argv
    assert "--n-trials 30" in s
    assert "--leg-run-id" not in s


def test_basket_reopt_includes_leg_run_id_when_given():
    argv, _ = T.build_typed_argv("basket_reopt", {
        "catalog_dir": "run_catalog/X", "basket_id": "bsk123", "n_trials": 30,
        "leg_run_id": "leg-run-1",
    })
    s = " ".join(argv)
    assert "--leg-run-id leg-run-1" in s


def test_basket_reopt_omits_leg_run_id_when_null():
    argv, _ = T.build_typed_argv("basket_reopt", {
        "catalog_dir": "run_catalog/X", "basket_id": "bsk123", "n_trials": 30,
        "leg_run_id": None,
    })
    assert "--leg-run-id" not in argv


def test_basket_types_are_known():
    assert "basket_analyze" in T.known_types()
    assert "basket_reopt" in T.known_types()
