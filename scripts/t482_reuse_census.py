# -*- coding: utf-8 -*-
"""T-482 п.1: СКОЛЬКО ПЕРЕИСПОЛЬЗОВАННЫХ ЗАПИСЕЙ СПОРЯТ СО СВОИМ ИСТОЧНИКОМ - по реестрам каталогов, только чтение.

ОТКУДА. Разбор кода 28.09 (T-321): дедупликация кампании переиспользует прошлый прогон при совпадении param_hash,
движка и окна - но не депозита, книги издержек, grace и флагов стоп-аута; переиспользованная запись берёт депозит
и флаг вывода ТЕКУЩЕЙ кампании, а метрики - источника.

КАК СЧИТАЕТСЯ. В каждом run_catalog/**/registry.sqlite3 строки test_runs группируются по (param_hash, окно,
движок, доход, пол, сделки). Группа из РАЗНЫХ run_id с одинаковыми деньгами - след переиспользования: независимый
прогон другого конфига не даёт того же дохода до цента. Внутри такой группы разный депозит или флаг вывода -
противоречие. Одинаковые метрики ОДНОГО run_id при разных депозитах - законные стандартные проходы карточки
(фиксированный лот не зависит от депозита) и противоречием не считаются. Пад, grace и флаги стоп-аута в реестре
не хранятся - их перепись идёт по JSON карточек и здесь не делается.

    python -X utf8 scripts/t482_reuse_census.py --self-test
    python -X utf8 scripts/t482_reuse_census.py
"""
# table:ok - перепись реестров, рук нет
import argparse
import collections
import glob
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUERY = ("SELECT r.run_id, r.param_hash, t.period_start, t.period_end, t.engine, t.profit, t.equity_dd, t.trades, "
         "t.deposit, t.ledger_sweep FROM test_runs t JOIN runs r ON r.run_id = t.run_id")


def census_rows(rows) -> dict:
    """rows: (run_id, param_hash, start, end, engine, profit, equity_dd, trades, deposit, ledger)."""
    by = collections.defaultdict(list)
    for rid, ph, a, b, eng, prof, dd, tr, dep, led in rows:
        if prof is None or tr is None:
            continue
        by[(ph, a, b, eng, round(prof, 2), round(dd or 0, 2), tr)].append((rid, round(dep or 0, 2), led))
    out = {"groups": 0, "bad_deposit": 0, "bad_ledger": 0}
    for v in by.values():
        if len({x[0] for x in v}) < 2:
            continue
        out["groups"] += 1
        out["bad_deposit"] += len({x[1] for x in v}) > 1
        out["bad_ledger"] += len({x[2] for x in v}) > 1
    return out


def run(root: str = ROOT) -> dict:
    tot = {"registries": 0, "rows": 0, "groups": 0, "bad_deposit": 0, "bad_ledger": 0}
    for p in glob.glob(os.path.join(root, "run_catalog", "**", "registry.sqlite3"), recursive=True):
        try:
            con = sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True)
            rows = con.execute(QUERY).fetchall()
            con.close()
        except sqlite3.Error:
            continue
        c = census_rows(rows)
        tot["registries"] += 1
        tot["rows"] += len(rows)
        for k in ("groups", "bad_deposit", "bad_ledger"):
            tot[k] += c[k]
    return tot


def self_test() -> int:
    rows = [("a", "h1", "2024-01-01", "2024-06-01", "python", 10.0, 5.0, 3, 1000.0, 0),
            ("b", "h1", "2024-01-01", "2024-06-01", "python", 10.0, 5.0, 3, 1000.0, 0),      # reuse, consistent
            ("c", "h2", "2024-01-01", "2024-06-01", "python", 7.0, 2.0, 1, 1000.0, 0),
            ("d", "h2", "2024-01-01", "2024-06-01", "python", 7.0, 2.0, 1, 5000.0, 1),      # reuse, contradicts
            ("e", "h3", "2024-01-01", "2024-06-01", "python", 1.0, 1.0, 1, 10000.0, 0),
            ("e", "h3", "2024-01-01", "2024-06-01", "python", 1.0, 1.0, 1, 1000000.0, 1)]   # one card, legit passes
    c = census_rows(rows)
    assert c == {"groups": 2, "bad_deposit": 1, "bad_ledger": 1}, c
    print("t482_reuse_census self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    t = run()
    print("реестров %d, записей %d; групп переиспользования (разные run_id, одни деньги) %d; из них с другим "
          "депозитом %d, с другим флагом вывода %d" % (t["registries"], t["rows"], t["groups"], t["bad_deposit"],
                                                        t["bad_ledger"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
