# -*- coding: utf-8 -*-
"""Один способ достать СПИСОК КОРЗИН из payload прогона (T-119).

ЗАЧЕМ ОТДЕЛЬНЫЙ МОДУЛЬ. 19.08 задача T-092 решила давнюю коллизию имён
ПОДПИСЬЮ: имя `trades` сохранено (на нём каталог, целевые функции и все
посчитанные карточки), а рядом положен ключ `cycles` с тем же значением -
ЧИСЛОМ закрытых циклов (`report.py:64`). Для карточек это верно и полезно.

Но в payload прогона по ключу `cycles` уже лежал СПИСОК корзин. С той минуты
любой читатель, спрашивающий метрики ПЕРВЫМИ, получает int вместо списка:

    cycles = m.get("cycles") or res.get("cycles")     # <- ловушка

20.08 это стоило золотого walk-forward: каждая OOS-нога падала с
"TypeError: 'int' object is not iterable", то есть прогон досчитал бы дорогие
IS-кампании и выдал НОЛЬ OOS - ровно то состояние, ради выхода из которого
заведена T-001.

ПОЧЕМУ ОДНА ФУНКЦИЯ, А НЕ ПРАВИЛО В ДОКУМЕНТЕ. Копия правила лежала в шести
местах, и пять из них были неверны - разница между сломанным и целым сводилась
к ПОРЯДКУ операндов в `or`. Правило, размноженное копированием, чинится ровно
так же по одному месту за раз; функция чинится один раз.

ЧТО ЗДЕСЬ СПРАШИВАЕТСЯ - ТИП, А НЕ ПОРЯДОК. Порядок здесь уже подвёл однажды, а
счётчик и список останутся жить под одним именем: решение T-092 верно для
карточек и не отменяется.

ГРАНИЦА: это про payload ПРОГОНА. У КАРТОЧКИ каталога список лежит в
`test_run["cycles"]` и счётчика рядом нет - `scripts/catalog_vacuum.py` читает
именно карточку и потому исправен; в первой редакции T-119 он был назван
сломанным по ошибке.
"""
from __future__ import annotations


def cycle_list(payload) -> list:
    """Список корзин из payload прогона. ВСЕГДА список, возможно пустой.

    Никогда не возвращает int: величина, которой нет, обязана выглядеть как
    отсутствие, а не как правдоподобное число - то же правило, что у
    молчаливого нуля.
    """
    if not isinstance(payload, dict):
        return []
    direct = payload.get("cycles")
    if isinstance(direct, list):
        return direct
    metrics = payload.get("metrics")
    if isinstance(metrics, dict):
        inner = metrics.get("cycles")
        if isinstance(inner, list):
            return inner
    return []


def self_test() -> int:
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print("  " + ("OK  " if cond else "СБОЙ") + " " + name
              + ("  - " + detail if detail else ""))

    lst = [{"levels": 3}, {"levels": 5}]

    # ТОТ САМЫЙ СЛУЧАЙ, который сломал walk-forward: метрики несут счётчик,
    # payload несёт список. Обязан вернуться СПИСОК.
    got = cycle_list({"cycles": lst, "metrics": {"cycles": 2, "trades": 2}})
    check("метрики со счётчиком не заслоняют список payload", got == lst,
          str(type(got).__name__))

    # Списка нет нигде, а счётчик есть - обязана вернуться ПУСТОТА, не int.
    got = cycle_list({"metrics": {"cycles": 7, "trades": 7}})
    check("счётчик без списка даёт пустоту, а не число", got == [],
          repr(got))

    # Старая форма, где список лежал в метриках, обязана продолжать работать.
    got = cycle_list({"metrics": {"cycles": lst}})
    check("список внутри метрик по-прежнему находится", got == lst)

    check("не-словарь даёт пустоту", cycle_list(None) == []
          and cycle_list([1, 2]) == [] and cycle_list(5) == [])
    check("пустой список остаётся списком, а не подменяется",
          cycle_list({"cycles": [], "metrics": {"cycles": 9}}) == [])

    print("\n" + ("САМОПРОВЕРКА ПРОЙДЕНА" if ok else "САМОПРОВЕРКА ПРОВАЛЕНА"))
    return 0 if ok else 1


if __name__ == "__main__":
    import sys
    sys.exit(self_test() if "--self-test" in sys.argv else self_test())
