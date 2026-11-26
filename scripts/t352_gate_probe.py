# -*- coding: utf-8 -*-
"""T-352: ДЕШЁВЫЙ РАЗЛИЧИТЕЛЬ ПОРТФЕЛЬНЫХ ВОРОТ - та же корзина, короткое окно.

ЗАЧЕМ. Портфельные ворота (scripts/verify_portfolio_determinism.py) красны с
17.07 и никто не знал два месяца. Причина молчания измерена: один проход стоит
9 493 секунды одного ядра, а проходов два - полный прогон 5.3 часа. Приёмка
T-352 требует двух вещей, и обе упираются в эту цену: назвать КОММИТ, сдвинувший
числа (это прогон на нескольких точках истории), и дать воротам ПРИЗНАК ЖИЗНИ
дешевле пяти часов.

ЧТО ЭТО. Ровно та же корзина (EURUSD плюс GBPJPY, депозит 10 000, плечо 500,
стоп-аут 50, издержки включены, sweep выключен) и ровно тот же путь
(build_legs_from_configs -> run_portfolio -> compute_metrics), но окно короче в
десять с лишним раз. Числа тут СВОИ, они не сравниваются с эталоном больших
ворот - прибор отвечает на вопрос "эти два состояния кода дают одно и то же
или разное", а не "правильно ли это".

netprofit:ok - прибор НЕ судит конфиги, а сравнивает две реализации одной
величины между двумя состояниями кода. Он берёт ровно тот набор метрик, что
записан в эталоне больших ворот (net_profit, expected_payoff, trades,
balance_max_drawdown_abs), и обязан брать именно его: подмена величины на
ликвидационную сделала бы отпечаток несравнимым с эталоном, ради которого
прибор и заведён. Вопрос "какой конфиг лучше" тут не задаётся вовсе.

ЧЕГО ПРИБОР НЕ ДЕЛАЕТ, И ЭТО ВАЖНО СКАЗАТЬ. Он не заменяет ворота. Короткое
окно может не содержать события, на котором расходятся две версии, и тогда
молчание прибора не означает совпадения. Поэтому он годен для ДВОИЧНОГО ПОИСКА
(где расхождение уже показано на самом окне) и для ежедневного признака жизни,
но пересдавать эталон по нему нельзя.

    python -X utf8 scripts/t352_gate_probe.py
    python -X utf8 scripts/t352_gate_probe.py --to 2025-02-01 --json
    python -X utf8 scripts/t352_gate_probe.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Окно по умолчанию - ДВЕ НЕДЕЛИ от той же даты, с которой начинаются большие
# ворота: начало общее, значит расхождение, живущее в первых днях, видно обоим.
DATE_FROM_DEFAULT = "2025-01-01"
DATE_TO_DEFAULT = "2025-01-15"
DEPOSIT = 10_000.0
KEYS = ("net_profit", "expected_payoff", "trades", "balance_max_drawdown_abs")


def probe(date_from: str, date_to: str, cache_dir: str | None = None) -> dict:
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine.portfolio import run_portfolio
    from python_bridge.basket_builder import build_legs_from_configs
    from python_bridge.basket_seismo import joint_cycles
    from python_bridge.report import compute_metrics

    d_from = datetime.fromisoformat(date_from)
    d_to = datetime.fromisoformat(date_to)
    configs = {"EURUSD": SupervisorConfig(symbol="EURUSD"),
               "GBPJPY": SupervisorConfig(symbol="GBPJPY")}
    kw = {}
    if cache_dir:
        kw["cache_dir"] = cache_dir
    t0 = time.time()
    legs = build_legs_from_configs(configs, d_from, d_to, leverage=500,
                                   grace_period_days=21, enable_costs=True,
                                   collect_float_curve=False, **kw)
    results = run_portfolio(legs, deposit=DEPOSIT, stop_out_level_percent=50.0,
                            ledger_sweep=False)
    metrics = compute_metrics(joint_cycles(results), reference_deposit=DEPOSIT)
    out = {k: metrics.get(k) for k in KEYS}
    for leg, (sc, lc) in zip(legs, results):
        out["cycles_" + leg.symbol] = len([c for c in (sc + lc) if c.closed])
    out["seconds"] = round(time.time() - t0, 1)
    out["window"] = "%s..%s" % (date_from, date_to)
    return out


def fingerprint(d: dict) -> str:
    """Одна строка, по которой два состояния кода сравниваются глазами и grep.

    Время прогона в отпечаток НЕ входит: оно меняется от загрузки машины, и
    сравнение по нему объявляло бы разным одинаковое.
    """
    parts = []
    for k in sorted(d):
        if k in ("seconds", "window"):
            continue
        v = d[k]
        parts.append("%s=%s" % (k, ("%.4f" % v) if isinstance(v, float) else v))
    return " ".join(parts)


def self_test() -> int:
    bad = []
    # 1. отпечаток НЕ зависит от времени прогона и от порядка ключей
    a = {"net_profit": 1.0, "trades": 5, "seconds": 10.0, "window": "x"}
    b = {"trades": 5, "window": "y", "seconds": 999.9, "net_profit": 1.0}
    if fingerprint(a) != fingerprint(b):
        bad.append("отпечаток зависит от времени прогона или порядка ключей")
    # 2. отпечаток РАЗЛИЧАЕТ числа - иначе двоичный поиск ничего не найдёт
    c = dict(a)
    c["net_profit"] = 1.0001
    if fingerprint(a) == fingerprint(c):
        bad.append("отпечаток не различает 1.0 и 1.0001 - поиск слеп")
    # 3. None не притворяется нулём: метрика, которой нет, обязана быть видна
    d = {"net_profit": None, "trades": 5}
    if "net_profit=None" not in fingerprint(d):
        bad.append("отсутствующая метрика не видна в отпечатке")
    if bad:
        print("САМОПРОВЕРКА t352_gate_probe: ПРОВАЛ")
        for x in bad:
            print("  *", x)
        return 1
    print("САМОПРОВЕРКА t352_gate_probe: OK (отпечаток без времени прогона, "
          "различает числа, показывает отсутствующую метрику)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="date_from", default=DATE_FROM_DEFAULT)
    ap.add_argument("--to", dest="date_to", default=DATE_TO_DEFAULT)
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    r = probe(a.date_from, a.date_to, a.cache_dir)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, sort_keys=True))
    else:
        print("окно %s, секунд %s" % (r["window"], r["seconds"]))
        print("ОТПЕЧАТОК: %s" % fingerprint(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
