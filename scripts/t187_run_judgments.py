#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-187 шаг 2: отсудить чемпионов V8/V9 на семейных окнах.

Берёт чемпионов из run_catalog/T187_CHAMPIONS/champions.json (их выбрал
t187_objective_champions по СОБСТВЕННЫМ функциям каталогов) и прогоняет
каждого через t159_v2_judge --champion на тех же окнах, что судились V6.

ПО УМОЛЧАНИЮ ПОСЛЕДОВАТЕЛЬНО, ПО ДВА ВОРКЕРА - так было с самого начала:
не жадность, а диск, тиковый драйвер упирается в него, и два воркера -
измеренный потолок этой машины (FINDINGS, "из 6 воркеров считал один,
пять ждали parquet"). T-198: если ноги считает ферма (--remote), диск ни
при чём - `--parallel K` гонит K судов разом через scripts/judge_pool.py,
и планировщик не даёт встретиться двум судам ОДНОГО символа: каталог
scratch/t159_<SYMBOL> у них общий.

Пишет по строке на старт и на конец каждого суда, вывод суда - в свой лог
logs/judgments/t187_<символ>_<каталог>.log; упавший суд не валит
остальных - имя и код отказа в итоге, как у ночной цепочки.
"""
import argparse
import json
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
CHAMPS = os.path.join(ROOT, "run_catalog", "T187_CHAMPIONS", "champions.json")

import judge_pool                                          # noqa: E402


def build_jobs(rows, use_remote: bool):
    """План судов: по чемпиону на каталог, символ - ключ рабочего каталога."""
    jobs = []
    for r in rows:
        cat, champ = r["catalog"], r["run_id"][:8]
        cmd = [sys.executable, "-X", "utf8",
               os.path.join(ROOT, "scripts", "t159_v2_judge.py"),
               "--v2-judge", os.path.join("run_catalog", cat),
               "--champion", champ, "--local-workers", "2"]
        if use_remote:
            cmd.append("--remote")
        jobs.append(judge_pool.Job(
            judge_pool.symbol_of_catalog(cat, symbol_of(cat)), cat, cmd,
            title="%s (чемпион %s, %s)" % (cat, champ, r.get("objective"))))
    return jobs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    judge_pool.add_parallel_flag(ap)
    ap.add_argument("--remote", action="store_true",
                    help="ноги считает ферма (флаг судьи --remote); без него "
                         "параллель только множит очередь к локальному диску")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rows = json.load(io.open(CHAMPS, encoding="utf-8"))
    jobs = judge_pool.select_jobs(build_jobs(rows, a.remote), a.only)
    if a.dry_run:
        return judge_pool.print_plan(jobs)
    print("судов к прогону: %d, параллель %d%s"
          % (len(jobs), max(1, a.parallel),
             ", ноги на ферме" if a.remote else ", ноги локально"),
          flush=True)
    if a.parallel > 1 and not a.remote:
        print("ВНИМАНИЕ: параллель без --remote - весь счёт остаётся на этой "
              "машине; --local-workers срезан до 1 на суд", flush=True)
    if not jobs:
        # пустой отбор - это ОТКАЗ, а не «нечего судить»
        return judge_pool.print_plan(jobs) if a.only else 0
    res = judge_pool.run_pool(jobs, parallel=a.parallel, runner="t187",
                              cwd=ROOT, tail_match=("СЕМЬЯ", "ОТКАЗ"),
                              tail_limit=3)
    return judge_pool.summary(res)


def self_test() -> int:
    # разбор плана: каталог -> символ выводится отрезанием префикса/суффикса
    assert symbol_of("V8_GBPJPY_CAP") == "GBPJPY"
    assert symbol_of("V9_NZDCAD_CONS") == "NZDCAD"
    assert symbol_of("V6_EURCAD_V2") == "EURCAD"
    # план: символ у job - ключ каталога scratch, argv без --remote тот же,
    # что гоняли до T-198 (K=1 обязан звать судью буква в букву)
    rows = [{"catalog": "V9_EURUSD_CONS", "run_id": "abcdef1234",
             "objective": "consistent_income"}]
    j = build_jobs(rows, False)[0]
    assert j.symbol == "EURUSD" and j.name == "V9_EURUSD_CONS"
    assert j.cmd[-4:] == ["--champion", "abcdef12", "--local-workers", "2"]
    assert "--remote" not in j.cmd
    assert build_jobs(rows, True)[0].cmd[-1] == "--remote"
    print("самопроверка t187_run_judgments: OK (символ из имени каталога, "
          "argv суда без --remote тот же, что до параллели)")
    return 0


def symbol_of(catalog: str) -> str:
    base = catalog.split("_")
    return base[1] if len(base) > 1 else catalog


if __name__ == "__main__":
    raise SystemExit(main())
