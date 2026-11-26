#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-195: «подселить кампанию к самой себе» - шардинг по сидам одной командой.

ЗАЧЕМ. Ферма голодает не по слотам, а по ПЕРИОДУ ПОДАЧИ: один сэмплер судит
~0.6-1.1 с на испытание, и при заданиях 16-20 с флот одной кампании упирается
в 15-30 воркеров (арифметика и замеры - FINDINGS 01.09). Когда очередь
глубокая, пустоту догружает вторая кампания (--slots 4 --pairing full;
до T-244 штатным было 2 - слот стоил локальных ядер, теперь тикет «только
на ферму» не стоит ни одного, и число слотов больше не плата за машину).
Когда подселять НЕКОГО - этот скрипт делит ОДНУ работу на K кампаний с
разными сидами: K независимых подающих потоков на общий бюджет испытаний.

ЦЕНА НАЗВАНА: каждый сэмплер учится на 1/K истории - поздние испытания чуть
менее умные. Для коротких заданий размен выгоден: подача множится на K, а
качество отбора держит ширина покрытия, не тонкость хвоста. Для ДЛИННЫХ
заданий (золото, годовые окна) шардинг не нужен - там ферма сыта и одной.

УНИВЕРСАЛЬНОСТЬ (требование оператора 01.09): скрипт не знает списка полей
кампании - он ПЕРЕДАЁТ args как есть, меняя только seed, catalog_dir
(суффикс _S1.._SK) и n_trials (делится с остатком первому). Значит шардится
любая кампания: любой символ, любая функция, любые границы полос, включая
будущие поля. Слияние не нужно никому специально: выборщики чемпионов ходят
по glob каталогов, и суффиксные шарды подбираются сами.
"""
import argparse
import json
import subprocess
import sys

BASE_SEED = 1009            # простое; сиды шардов base + 101*i - разнесены


def shard_args(args: dict, k: int, base_seed: int = BASE_SEED) -> list:
    """K копий args: свой seed, суффикс каталога, бюджет пополам-по-шардно.

    Чистая функция - проверяема без очереди. Ничего кроме трёх полей не
    трогает: универсальность держится именно на этом.
    """
    if k < 2:
        raise ValueError("шардинг имеет смысл от k=2")
    total = int(args.get("n_trials") or 0)
    if total < k:
        raise ValueError("n_trials %r меньше числа шардов %d" % (total, k))
    cat = str(args.get("catalog_dir") or "").rstrip("/")
    if not cat:
        raise ValueError("catalog_dir обязателен - шардам нужны каталоги")
    per, rem = divmod(total, k)
    out = []
    for i in range(k):
        a = dict(args)
        a["seed"] = base_seed + 101 * i
        a["n_trials"] = per + (1 if i < rem else 0)
        a["catalog_dir"] = "%s_S%d" % (cat, i + 1)
        out.append(a)
    return out


def enqueue(shards: list) -> int:
    rc = 0
    for a in shards:
        p = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "python_bridge.manager",
             "add", "campaign", "--args", json.dumps(a, ensure_ascii=False)],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=120)
        print("%s -> %s" % (a["catalog_dir"],
                            (p.stdout or p.stderr).strip()[:60]))
        rc |= p.returncode
    return rc


def self_test() -> int:
    base = {"symbol": "EURCAD", "n_trials": 2500,
            "catalog_dir": "run_catalog/VX_EURCAD",
            "objective": "consistent_income",
            "field_bounds": {"lots_base_buy": [0.01, 0.05]}}
    sh = shard_args(base, 3)
    # бюджет делится без потерь
    assert sum(a["n_trials"] for a in sh) == 2500
    assert [a["n_trials"] for a in sh] == [834, 833, 833]
    # сиды разные, каталоги суффиксные
    assert len({a["seed"] for a in sh}) == 3
    assert [a["catalog_dir"] for a in sh] == [
        "run_catalog/VX_EURCAD_S1", "run_catalog/VX_EURCAD_S2",
        "run_catalog/VX_EURCAD_S3"]
    # УНИВЕРСАЛЬНОСТЬ: всё остальное скопировано нетронутым, включая
    # вложенные структуры, о которых скрипт не знает
    for a in sh:
        assert a["field_bounds"] == base["field_bounds"]
        assert a["objective"] == base["objective"]
    # исходный словарь не изменён (без сюрпризов вызывающему)
    assert "seed" not in base
    # отказы говорят словами
    try:
        shard_args(base, 1)
    except ValueError:
        pass
    else:
        raise AssertionError("k=1 принят молча")
    try:
        shard_args({"n_trials": 2, "catalog_dir": "x"}, 3)
    except ValueError:
        pass
    else:
        raise AssertionError("бюджет меньше шардов принят молча")
    print("самопроверка shard_campaign: OK (бюджет без потерь, сиды разные, "
          "чужие поля нетронуты, отказы словами)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--args", help="JSON аргументов кампании (как у manager add)")
    ap.add_argument("--shards", type=int, default=2)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.args:
        print("нужен --args '<json>' (те же аргументы, что у manager add campaign)")
        return 2
    shards = shard_args(json.loads(a.args), a.shards)
    for s in shards:
        print(json.dumps(s, ensure_ascii=False)[:120])
    if a.dry_run:
        return 0
    return enqueue(shards)


if __name__ == "__main__":
    raise SystemExit(main())
