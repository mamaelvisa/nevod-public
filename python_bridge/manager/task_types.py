# -*- coding: utf-8 -*-
"""Типизированные тикеты менеджера (А1, этап 3): args несёт ПАРАМЕТРЫ
задачи (символ/окно/каталог), командную строку строит исполняющая
сторона. Декларативность - прямой задел community-пула (TESTER_CONCEPT
§8: воркер сообщества получает те же args и строит команду у себя).

Каждый билдер возвращает (argv, cwd). Дефолты повторяют документированные
рецепты LAB_MANUAL (полный рецепт кампании: swap+commission, delay 0/0,
SO+truncate, плечо 1:500). Ключ "extra" (список строк) - люк для флагов,
не покрытых декларацией."""

from __future__ import annotations

import os
import sys

from python_bridge.fleet_policy import FARM_SLOT_CEILING

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_PY = sys.executable

#: типы, которые демон НИКОГДА не вытесняет (MT5-проход не переживает kill)
NON_PREEMPTIBLE_TYPES = {"verify_mt5", "complete_cards_batch"}


def _script(name: str) -> str:
    return os.path.join(ROOT, "scripts", name)


def _campaign(a: dict) -> list[str]:
    argv = [_PY, "-m", "python_bridge.optimize_supervisor_config_fast",
            a["symbol"], a["date_from"], a["date_to"],
            "--n-trials", str(a["n_trials"]), "--catalog-dir", a["catalog_dir"]]
    if a.get("active_fields"):
        # GUI parameter picker (2026-07-12, search_space.py::param_catalog) -
        # maps directly onto the CLI's own --tune flag (comma-separated
        # TUNABLE_FIELDS names, same default DEFAULT_ACTIVE_FIELDS the CLI
        # itself falls back to when this key is absent).
        argv += ["--tune", ",".join(a["active_fields"])]
    if a.get("field_bounds"):
        # GUI parameter picker custom Старт/Конец (2026-07-25): per-field
        # sampled-range overrides -> the CLI's --field-bounds 'field=lo:hi,...'
        # (search_space.suggest_config replaces AUTHOR_RANGES for these fields).
        parts = []
        for f, b in a["field_bounds"].items():
            # Список [lo, hi] и словарь {lo, hi} равноправны (01.09, T-188):
            # постановка приняла list-форму молча, а сборка падала на .get -
            # и тикет клинил очередь. Кто принял, тот обязан понять.
            if isinstance(b, (list, tuple)) and len(b) == 2:
                lo, hi = b[0], b[1]
            else:
                lo, hi = (b or {}).get("lo"), (b or {}).get("hi")
            if lo is not None and hi is not None:
                parts.append(f"{f}={lo}:{hi}")
        if parts:
            argv += ["--field-bounds", ",".join(parts)]
    if a.get("field_overrides"):
        # GUI picker "Значение" (2026-07-25): baseline overrides for NON-optimized
        # fields -> --field-overrides 'field=value,...' (suggest_config pins them).
        ov = []
        for f, v in a["field_overrides"].items():
            sv = "true" if v is True else "false" if v is False else str(v)
            ov.append(f"{f}={sv}")
        if ov:
            argv += ["--field-overrides", ",".join(ov)]
    if a.get("spread_pad_pips"):
        # жёсткий спред #18: +N синтетических пипсов к реальному спреду
        argv += ["--spread-pad-pips", str(a["spread_pad_pips"])]
    if a.get("skip_screen"):
        # T-065 (патч B1): письменная причина обхода скрин-ворот, принятая на
        # ПРИЁМКЕ тикета, обязана ДОЖИТЬ до пуска - оптимизатор сам стоит за
        # воротами (патч B2), и тикет, чья причина потерялась по дороге, был
        # бы отвергнут там. Порядок применения патчей поэтому B1 -> B2.
        argv += ["--skip-screen", str(a["skip_screen"])]
    if a.get("objective"):
        # T-072: КРИТЕРИЙ ОТБОРА одноцелевой кампании. Проброшен явно, потому
        # что умолчание сменилось 15.08 (recF -> доход на доллар пола), и
        # тикет, не назвавший критерий, через месяц неотличим от тикета,
        # заказанного при прежнем умолчании.
        argv += ["--objective", str(a["objective"])]
    if a.get("objectives"):
        # многокритериальная оптимизация #27 (Парето): 2-4 цели -> NSGA-II
        argv += ["--objectives", ",".join(a["objectives"])]
    if a.get("auto_slow_verify"):
        # авто fast->slow #28: в конце кампании поставить slow_verify (топ-N/Парето)
        argv += ["--auto-slow-verify", str(a["auto_slow_verify"])]
    # Deposit + leverage (2026-07-25, GUI). Default 10000 / 1:500. NOTE 1:500 is
    # the original author's standing requirement ([[setka-leverage-requirement]]);
    # the selector defaults to it. "Безлимитный" deposit = infinite-capital
    # regime (huge balance + skip the margin pre-flight prune) so margin/stop-out
    # never bind - a DIFFERENT regime from a real account (oversized-balance TLAP
    # caveat), for probing raw strategy edge, not for account-faithful numbers.
    lev = int(a.get("leverage") or 500)
    argv += ["--leverage", str(lev), "--account-leverage", str(lev)]
    if a.get("unlimited_deposit"):
        argv += ["--deposit", "1000000000", "--skip-margin-check"]
    elif a.get("deposit"):
        argv += ["--deposit", str(a["deposit"])]
    if a.get("full_recipe", True):
        argv += ["--check-stop-out", "--truncate-at-stop-out",
                 "--enable-swap", "--enable-commission",
                 "--delay-min-ms", "0", "--delay-max-ms", "0"]
    # `is not None`, НЕ truthiness (T-244, 07.09.2026). Здесь ноль молча
    # ИСЧЕЗАЛ: тикет просил «локально не считать», флаг не уезжал, оптимизатор
    # видел max_workers=None и поднимал пул по умолчанию (cpu_count - 2). То
    # есть леджер уже умел бы пропустить тикет без локальной заявки, а прогон
    # всё равно занимал бы машину - разошлись бы намерение и факт.
    if a.get("max_workers") is not None:
        argv += ["--max-workers", str(int(a["max_workers"]))]
    if a.get("remote", False):
        argv += ["--remote-host", a.get("remote_host", "worker@192.0.2.40"),
                 "--remote-repo-path", a.get("remote_repo_path", "/home/worker/setka"),
                 "--remote-python", a.get("remote_python", "./venv/bin/python"),
                 # 24 -> 48 (17.08.2026, память FARMNODE 46 -> 188 ГиБ). Это
                 # ПОТОЛОК, реальную ширину по-прежнему выбирает адаптивный
                 # допуск batch_runner; обоснование и замер - у
                 # RemoteSpec.max_workers в dispatch.py, само число - в
                 # fleet_policy.FARM_SLOT_CEILING (T-124: тут литерал 48 стоял
                 # рядом с литералом 24 в леджере, и резал именно леджер).
                 "--remote-max-workers",
                 str(a.get("remote_max_workers", FARM_SLOT_CEILING))]
        if a.get("remote_mem_per_worker_mb"):
            # per-window-class PRIVATE memory prior for the FARMNODE admission
            # (2026-07-29, gold double-swap incident): batch_runner's 1700MB
            # default is campaign-window-calibrated; a 4-year gold window's
            # workers balloon to 4-6GB over 10-30min trials - far slower
            # than the feedback loop can learn - so the prior MUST come
            # from the caller for heavy windows (batch_runner's own
            # docstring demanded this; the campaign path just never had
            # the plumbing).
            argv += ["--remote-mem-per-worker-mb", str(a["remote_mem_per_worker_mb"])]
    if a.get("direction") and a["direction"] != "both":
        # ОДНОСТОРОННИЙ ПРОГОН (задача #36). Флаг у оптимизатора был с самого
        # начала, а тикет его не возил - поэтому направленные каталоги золота
        # (XAUUSD_KOPILKA_B/S) заводились вручную и остались пустыми.
        argv += ["--direction", str(a["direction"])]
    if a.get("tune_ladder", False):
        argv += ["--tune-ladder"]
    # Зерно доносим ТОЛЬКО когда оно задано явно и не равно умолчанию: иначе
    # каждая старая команда в логах поменяла бы вид без единого изменения
    # смысла. Без этой строки --seed у walk_forward был бы мнимым - тикет
    # молча ронял бы его, и "реплика" опять считала бы тот же прогон.
    if a.get("seed") is not None and int(a["seed"]) != 42:
        argv += ["--seed", str(int(a["seed"]))]
    if a.get("personal", False):
        # "личный прогон" (2026-07-12): ad-hoc/"ковыряние" launches default
        # to NOT landing in the shared catalog unless red-ocean - see
        # optimize_supervisor_config_fast.py's --personal flag and
        # RunCatalog visibility field.
        argv += ["--personal"]
    return argv


def _bench(a: dict) -> list[str]:
    argv = [_PY, "-X", "utf8", _script(a.get("script", "bench_xau_grid.py")),
            "--shards", str(a["shards"]), "--of", str(a["of"])]
    if a.get("workers") is not None:
        argv += ["--workers", str(a["workers"])]
    return argv


def _recompute(a: dict) -> list[str]:
    argv = [_PY, _script("recompute_top.py"), a["catalog_dir"], "--top", str(a.get("top", 50))]
    if a.get("no_remote", False):
        argv += ["--no-remote"]
    return argv


def _py_verify(a: dict) -> list[str]:
    argv = [_PY, "-X", "utf8", _script("verify_set.py"), a["set_path"], "--no-mt5"]
    if a.get("symbol"):
        argv += ["--symbol", a["symbol"]]
    if a.get("date_from"):
        argv += ["--date-from", a["date_from"]]
    if a.get("date_to"):
        argv += ["--date-to", a["date_to"]]
    return argv


def _verify_mt5(a: dict) -> list[str]:
    argv = [_PY, "-X", "utf8", _script("verify_catalog_run.py"), a["run_id"]]
    if a.get("catalog_dir"):
        argv += ["--catalog", a["catalog_dir"]]
    return argv


def _fetch_ticks(a: dict) -> list[str]:
    return [_PY, "-X", "utf8", _script("symbols.py"), "fetch",
            a["symbol"], a["date_from"], a["date_to"]]


def _fixed_pass(a: dict) -> list[str]:
    # M1 standard-format completion (ROADMAP.md §M, 2026-07-12): one
    # explicit deposit/piggy-bank pass on an EXISTING card's config - see
    # scripts/run_fixed_pass.py.
    argv = [_PY, "-X", "utf8", _script("run_fixed_pass.py"), a["run_id"],
            "--deposit", str(a.get("deposit", 10000.0))]
    if a.get("catalog_dir"):
        argv += ["--catalog", a["catalog_dir"]]
    if a.get("symbol"):
        argv += ["--symbol", a["symbol"]]
    if a.get("ledger_sweep", False):
        argv += ["--ledger-sweep"]
    if a.get("date_from"):
        argv += ["--date-from", a["date_from"]]
    if a.get("date_to"):
        argv += ["--date-to", a["date_to"]]
    return argv


def _complete_card(a: dict) -> list[str]:
    # Информер's "сделать проходы завершенными и отправить в картотеку"
    # (2026-07-12): runs whichever of the 3 standard passes a personal
    # card is still missing, then promotes it to visibility="catalog" -
    # see scripts/complete_card.py.
    argv = [_PY, "-X", "utf8", _script("complete_card.py"), a["run_id"]]
    if a.get("catalog_dir"):
        argv += ["--catalog", a["catalog_dir"]]
    if a.get("symbol"):
        argv += ["--symbol", a["symbol"]]
    if a.get("compute_host"):
        # TEMPORARY (2026-07-13) - see scripts/complete_card.py --host and
        # ssh_jobs.KNOWN_WORKERS. GUI-assigned load-spreading, not a real
        # scheduler decision.
        argv += ["--host", a["compute_host"]]
    return argv


def _complete_cards_batch(a: dict) -> list[str]:
    # Картотека's "привести все отображаемые карточки к эталону" bulk
    # button (2026-07-13) - real cross-machine parallelism (AdaptiveScheduler
    # + batch_runner.py, see scripts/complete_cards_batch.py's docstring),
    # unlike _complete_card's one-ticket-per-card path above. run_ids can be
    # thousands long - written to a scratch file rather than argv (no OS
    # argv-length concern, and the ticket's own JSON already holds the list
    # losslessly - this file is just what the subprocess CLI needs).
    import json
    import time
    import uuid
    scratch_dir = os.path.join(ROOT, "run_catalog", "_queue", "_batch_args")
    os.makedirs(scratch_dir, exist_ok=True)
    ids_path = os.path.join(scratch_dir, f"{int(time.time())}_{uuid.uuid4().hex[:8]}.json")
    with open(ids_path, "w", encoding="utf-8") as f:
        json.dump({"run_ids": a["run_ids"]}, f)

    argv = [_PY, "-X", "utf8", _script("complete_cards_batch.py"),
            "--run-ids-file", ids_path, "--catalog", a["catalog_dir"], "--symbol", a["symbol"]]
    if a.get("remote_host"):
        argv += ["--remote-host", a["remote_host"]]
    if a.get("remote_fraction") is not None:
        argv += ["--remote-fraction", str(a["remote_fraction"])]
    if a.get("remote_max_workers"):
        argv += ["--remote-max-workers", str(a["remote_max_workers"])]
    if a.get("local_max_workers"):
        argv += ["--local-max-workers", str(a["local_max_workers"])]
    if a.get("date_from") and a.get("date_to"):
        argv += ["--date-from", a["date_from"], "--date-to", a["date_to"]]
    if a.get("grace_period_days") is not None:
        argv += ["--grace-period-days", str(a["grace_period_days"])]
    return argv


def _extend(a: dict) -> list[str]:
    # ROADMAP.md N2 (2026-07-12): extends ONE stale card's window to the
    # present - TIME-triggered and automatic (see catalog/freshness.py's
    # find_stale_run_ids), distinct from "recompute" (re-runs configs on
    # the CURRENT core, doesn't extend the tested period) and from D2's
    # manual "unfinished, please complete" human-curated audit.
    argv = [_PY, "-X", "utf8", _script("extend_card_window.py"), a["run_id"]]
    if a.get("catalog_dir"):
        argv += ["--catalog", a["catalog_dir"]]
    if a.get("symbol"):
        argv += ["--symbol", a["symbol"]]
    if a.get("new_date_to"):
        argv += ["--new-date-to", a["new_date_to"]]
    return argv


def _basket_analyze(a: dict) -> list[str]:
    # basket_seismo.py's leave-one-out (A3) over a PERSISTED basket
    # (catalog/baskets.py::BasketRegistry) - see scripts/basket_analyze.py's
    # own docstring for why this is a new script (no existing script does
    # JUST the leave-one-out step) and why it saves the result onto the
    # basket doc itself rather than daemon.py doing it after the fact
    # (daemon.py has no per-task-type completion hook at all).
    argv = [_PY, "-X", "utf8", _script("basket_analyze.py"), a["catalog_dir"], a["basket_id"]]
    if a.get("date_from"):
        argv += ["--date-from", a["date_from"]]
    if a.get("date_to"):
        argv += ["--date-to", a["date_to"]]
    if a.get("deposit") is not None:
        argv += ["--deposit", str(a["deposit"])]
    if a.get("leverage") is not None:
        argv += ["--leverage", str(a["leverage"])]
    return argv


def _basket_reopt(a: dict) -> list[str]:
    # targeted black-sheep re-optimization (B4) over a PERSISTED basket -
    # see scripts/basket_reopt.py's own docstring. leg_run_id omitted (or
    # null) lets the script auto-detect the black sheep via basket_seismo.py
    # ::basket_leave_one_out(), same as scripts/reoptimize_black_sheep.py's
    # own --black-sheep-symbol-omitted CLI behavior.
    argv = [_PY, "-X", "utf8", _script("basket_reopt.py"), a["catalog_dir"], a["basket_id"],
            "--n-trials", str(a["n_trials"])]
    if a.get("leg_run_id"):
        argv += ["--leg-run-id", a["leg_run_id"]]
    if a.get("date_from"):
        argv += ["--date-from", a["date_from"]]
    if a.get("date_to"):
        argv += ["--date-to", a["date_to"]]
    if a.get("deposit") is not None:
        argv += ["--deposit", str(a["deposit"])]
    if a.get("leverage") is not None:
        argv += ["--leverage", str(a["leverage"])]
    return argv


def _slow_verify(a: dict) -> list[str]:
    # fast->slow (#28/#29): re-run selected candidates on the SLOW reference
    # engine IN PARALLEL, persist as engine="python_slow" (cycles+curve) -
    # scripts/slow_verify.py. Candidates: run_ids | pareto | top-N.
    argv = [_PY, "-X", "utf8", _script("slow_verify.py"),
            a["catalog_dir"], a["date_from"], a["date_to"]]
    if a.get("run_ids"):
        argv += ["--run-ids", ",".join(a["run_ids"])]
    elif a.get("pareto"):
        argv += ["--pareto"]
    else:
        argv += ["--top", str(a.get("top", 10))]
    if a.get("deposit"):
        argv += ["--deposit", str(a["deposit"])]
    if a.get("leverage"):
        argv += ["--leverage", str(a["leverage"])]
    if a.get("max_workers"):
        argv += ["--max-workers", str(a["max_workers"])]
    return argv


_BUILDERS = {
    "campaign": _campaign,
    "bench": _bench,
    "slow_verify": _slow_verify,
    "recompute": _recompute,
    "py_verify": _py_verify,
    "verify_mt5": _verify_mt5,
    "fetch_ticks": _fetch_ticks,
    "extend": _extend,
    "fixed_pass": _fixed_pass,
    "complete_card": _complete_card,
    "complete_cards_batch": _complete_cards_batch,
    "basket_analyze": _basket_analyze,
    "basket_reopt": _basket_reopt,
}


def known_types() -> tuple:
    return tuple(_BUILDERS) + ("cmd",)


def build_typed_argv(type: str, args: dict) -> tuple[list[str], str] | None:
    """(argv, cwd) для типизированного тикета; None - тип не типизирован
    (демон дальше пробует cmd)."""
    builder = _BUILDERS.get(type)
    if builder is None:
        return None
    argv = builder(args)
    argv += [str(x) for x in args.get("extra", [])]
    return argv, args.get("cwd", ROOT)
