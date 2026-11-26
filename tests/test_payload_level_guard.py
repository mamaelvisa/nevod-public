# -*- coding: utf-8 -*-
"""Заслонка 1: ключ, прочитанный НЕ С ТОГО УРОВНЯ, отдаёт пустоту молча.

САМЫЙ ПЛОДОВИТЫЙ КЛАСС ОШИБОК ЭТОГО ПРОЕКТА - пять экземпляров за два дня:

  tp_pips        трасса корзин         годами печатала «?»
  hourly_curves  4 скрипта             worst_floating = 0.0 -> «просадки не было»
  cycles         config_ab, quarter_census, wf_reselect
                                       open_baskets = 0, per_side = {}
  stop_out       floor_ab              stopped_out = False ВСЕГДА, включая
                                       разорённый счёт

Причина у всех одна: run_one_trial возвращает часть данных РЯДОМ с metrics,
а не внутри. `m = res.get("metrics", res)` и следом `m.get("cycles")` даёт
пустой список - всегда, на любом прогоне, без единой жалобы. И пустота
читается как законное «ничего не произошло», то есть ошибка маскируется под
результат.

ПОЧЕМУ ТЕСТ, А НЕ ОБЁРТКА В РАНТАЙМЕ. Семь скриптов УЖЕ пишут правильно:
`m.get("cycles") or res.get("cycles")`. Обёртка, которая ругается на первый
член такого выражения, сломала бы исправный код. Статическая проверка
отличает «прочитал не там и не подстраховался» от «прочитал не там, но с
запасным путём» - а именно это и есть граница между дефектом и идиомой.

Список ключей payload берётся ИЗ САМОГО supervisor_worker (ast по его
return), а не переписывается сюда руками: разъехаться они не могут.
"""
from __future__ import annotations

import ast
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(ROOT, "python_bridge", "loadtest", "supervisor_worker.py")

# Имена переменных, в которых лежит ПОЛНЫЙ payload прогона...
PAYLOAD_VARS = {"res", "payload", "result"}
# ...и имена, в которых лежит test_run КАРТОЧКИ. Там cycles/stop_out живут
# прямо внутри, и `tr.get("metrics", tr)` честно откатывается на сам tr -
# это исправная идиома, трогать её нельзя.
CARD_VARS = {"tr", "test_run", "run", "doc"}

SCAN_DIRS = ("scripts", "python_bridge")


def payload_level_keys() -> set[str]:
    """Ключи ВЕРХНЕГО уровня payload - из return-словаря run_one_trial."""
    with open(WORKER, encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=WORKER)
    # ЛЮБОЙ словарный литерал, а не только тот, что стоит прямо в return:
    # payload собирается присваиванием (`payload = {...}` и следом
    # `return payload`), и разбор, смотрящий лишь на return, находит пустоту
    # и делает весь тест бессодержательным. Поймано на себе 14.08.
    best: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        keys = {k.value for k in node.keys
                if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        if "metrics" in keys and len(keys) > len(best):
            best = keys
    return best - {"metrics"}


def _iter_py():
    for d in SCAN_DIRS:
        for base, _dirs, files in os.walk(os.path.join(ROOT, d)):
            if "__pycache__" in base:
                continue
            for fn in files:
                if fn.endswith(".py"):
                    yield os.path.join(base, fn)


_ASSIGN = re.compile(r"^\s*(\w+)\s*=\s*(\w+)\.get\(\s*[\"']metrics[\"']")


def suspicious_reads(keys: set[str]) -> list[tuple[str, int, str]]:
    """(файл, строка, текст) для чтений ключа payload из metrics БЕЗ запасного пути."""
    hits = []
    key_re = re.compile(r"(\w+)\.get\(\s*[\"'](" + "|".join(sorted(keys)) + r")[\"']")
    for path in _iter_py():
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
        # Присваивания с НОМЕРАМИ строк. По всему файлу классифицировать
        # нельзя: wf_reselect.py держит `m` и от карточки (строка 66), и от
        # payload (строка 105), и файловый набор пометил бы исправное чтение
        # карточки как дефект. Смотрим БЛИЖАЙШЕЕ ПРЕДШЕСТВУЮЩЕЕ присваивание.
        assigns = []
        for i, ln in enumerate(lines, 1):
            m = _ASSIGN.match(ln)
            if m:
                assigns.append((i, m.group(1), m.group(2)))
        if not any(src in PAYLOAD_VARS for _, _, src in assigns):
            continue
        for i, ln in enumerate(lines, 1):
            if ln.lstrip().startswith("#"):
                continue
            for var, key in key_re.findall(ln):
                src = next((s for n, v, s in reversed(assigns) if v == var and n < i), None)
                if src not in PAYLOAD_VARS:
                    continue
                # Запасной путь ищем и НАЗАД тоже: правильная идиома часто
                # пишется в два шага - сначала res, потом откат на metrics
                # (см. scripts/t80_depth_recompute.py::_one).
                window = "".join(lines[max(0, i - 3):i + 1])
                if any(f'{pv}.get("{key}"' in window or f"{pv}.get('{key}'" in window
                       for pv in PAYLOAD_VARS):
                    continue
                # ...И ВЫЗОВ КАНОНИЧЕСКОГО ИЗВЛЕКАТЕЛЯ ТОЖЕ ЗАПАСНОЙ ПУТЬ.
                # После T-119 правильная идиома для cycles - не писать откат
                # руками, а звать run_payload.cycle_list, который сам берёт
                # payload["cycles"], а потом metrics["cycles"]. Сторож про него
                # не знал и метил ИСПРАВНЫЙ код: walk_forward.py:537 стоит
                # строкой ниже `cycles = run_payload.cycle_list(res) or ...`.
                # Тест простоял красным, и красный тест прячет следующий
                # настоящий дефект - чинится сторож, а не код.
                if key == "cycles" and "cycle_list(" in window:
                    continue
                rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
                hits.append((rel, i, ln.strip()))
    return hits


#: Файл, который САМ и есть запасной путь. Не отсрочка (см. DEFERRED ниже) -
#: постоянное и обоснованное исключение: `run_payload.cycle_list` ОБЯЗАН
#: прочитать оба уровня, в этом его работа, и именно поэтому все прочие
#: читатели зовут его вместо своих копий (T-119). Ловушка сторожа была в
#: окне: проверка `payload.get("cycles")` стоит на ПЯТЬ строк выше чтения
#: metrics, а окно смотрело три.
EXTRACTOR = {
    "scripts/run_payload.py":
        "определение канонического извлекателя cycle_list: читать оба уровня "
        "- его назначение, ради этого остальные читатели и переведены на него",
}


def test_extractor_exception_stays_narrow():
    """Исключение действует, только пока файл ДЕЙСТВИТЕЛЬНО определяет извлекатель."""
    for rel in EXTRACTOR:
        p = os.path.join(ROOT, rel)
        assert os.path.exists(p), f"исключение указывает на несуществующий {rel}"
        with open(p, encoding="utf-8") as f:
            assert "def cycle_list(" in f.read(), (
                f"{rel} больше не определяет cycle_list - исключение снять")


def test_payload_keys_are_discoverable():
    keys = payload_level_keys()
    assert {"cycles", "hourly_curves", "stop_out"} <= keys, (
        f"не нашёл ключи верхнего уровня в return run_one_trial: {sorted(keys)}. "
        f"Если payload переехал - обновить разбор, а не ослаблять тест.")


# ОТЛОЖЕНО С ПРИЧИНОЙ И СРОКОМ, а не «пока сойдёт». Пополнять только так:
# файл -> почему нельзя починить прямо сейчас и кто чинит.
DEFERRED: dict[str, str] = {
    # Пусто, и это правильное состояние. Здесь стоял scripts/config_ab.py с
    # причиной «файл в эту минуту импортирует идущий A/B Т80, правка живого
    # кода на Windows убивает детей пула». A/B добежал 14.08 в 21:52, правка
    # сделана 15.08 - строка снята вместе с починкой, как и было записано.
    # Пополнять только так: файл -> почему нельзя починить прямо сейчас и кто
    # чинит. Отложенное без срока и владельца - это не отсрочка, а разрешение.
}


def test_deferred_list_does_not_rot():
    """Отложенное должно оставаться отложенным ОСОЗНАННО.

    Если файл из списка уже починен, строку надо убрать - иначе список
    тихо превращается в вечное разрешение, то есть в ту же болезнь, от
    которой заведён весь этот тест.
    """
    stale = [f for f in DEFERRED
             if not any(h[0] == f for h in suspicious_reads(payload_level_keys()))]
    assert not stale, (
        f"эти файлы уже чисты, убрать из DEFERRED: {stale}")


def test_no_payload_key_is_read_out_of_metrics():
    keys = payload_level_keys()
    hits = [h for h in suspicious_reads(keys)
            if h[0] not in DEFERRED and h[0] not in EXTRACTOR]
    if hits:
        lines = "\n".join(f"    {f}:{n}  {t}" for f, n, t in hits)
        pytest.fail(
            "Ключ уровня payload читается из metrics без запасного пути - "
            "это ВСЕГДА пустота, молча:\n" + lines +
            "\n\n  Чинить так:\n"
            "    cyc = (res.get(\"cycles\") if isinstance(res, dict) else None) "
            "or m.get(\"cycles\") or []\n"
            "  и обязательно громкий признак «trades > 0, а корзин 0» - "
            "молчащий ноль не должен пройти снова.\n"
            "  Образец: scripts/t80_depth_recompute.py::_one")
