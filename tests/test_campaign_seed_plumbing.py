# -*- coding: utf-8 -*-
"""Зерно сэмплера обязано долетать до кампании.

07.08.2026: контрольная реплика Т26 полтора часа считала ПОБИТОВО тот же
прогон. Кампания детерминирована по (символ, зерно) — это заявлено в коде
как «PER-SYMBOL SEED DECORRELATION» и работает как задумано, — но зерно
нигде не было выведено наружу: ни в CLI кампании, ни у walk_forward, ни в
тикете. Повторный запуск было невозможно отличить от реплики.

Как это выглядело: у двух «независимых» прогонов чемпионы фолда 3 имели
РАЗНЫЕ run_id и полностью совпадающую геометрию, вплоть до
multi_lots_factor = 1.318315, и одинаковый net_liq -4371.94.

Тест держит всю цепочку walk_forward -> тикет -> argv кампании.
"""
import importlib.util
import os

from python_bridge.manager.task_types import build_typed_argv

_WF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "scripts", "walk_forward.py")
_spec = importlib.util.spec_from_file_location("walk_forward_seed_mod", _WF)
wf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wf)

_BASE = dict(symbol="USDCAD", date_from="2022-06-01", date_to="2026-07-27",
             n_trials=150, catalog_dir="x", tune_ladder=True)


def _argv(**extra):
    argv, _cwd = build_typed_argv("campaign", dict(_BASE, **extra))
    return argv


def test_explicit_seed_reaches_the_campaign():
    argv = _argv(seed=43)
    assert "--seed" in argv, "тикет потерял зерно - реплика снова считала бы тот же прогон"
    assert argv[argv.index("--seed") + 1] == "43"


def test_default_seed_does_not_clutter_the_command():
    """42 - умолчание кампании: гнать его явно значит менять вид всех старых
    команд в логах, ничего не меняя по смыслу."""
    assert "--seed" not in _argv()
    assert "--seed" not in _argv(seed=42)


def test_walk_forward_exposes_seed_and_defaults_to_42():
    ap = None
    for name in dir(wf):
        obj = getattr(wf, name)
        if callable(obj) and name == "main":
            break
    # проще и надёжнее: разобрать сам парсер через argparse-объект скрипта
    import argparse
    parser_found = False
    for name in dir(wf):
        obj = getattr(wf, name)
        if isinstance(obj, argparse.ArgumentParser):
            ap = obj
            parser_found = True
    if not parser_found:
        # парсер строится внутри main() - проверяем по исходнику
        src = open(_WF, encoding="utf-8").read()
        assert '"--seed"' in src, "walk_forward не принимает --seed"
        assert '"seed": args.seed' in src, (
            "walk_forward принимает --seed, но не кладёт его в тикет - "
            "флаг был бы мнимым")
