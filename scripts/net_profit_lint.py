# -*- coding: utf-8 -*-
"""Прибор, судящий по net_profit, обязан сказать, почему это здесь уместно.

ЗАЧЕМ (T-315, 15.09.2026). python_bridge/objective.py:14-21 прямым текстом называет
`net_profit` НЕ ТОЙ величиной: это прибыль ЗАКРЫТЫХ корзин, висящая в неё не входит
ВООБЩЕ, и конфиг, спрятавший убыток в незакрытую корзину, выглядит по ней лучше того,
кто тот же убыток зафиксировал. Рядом в карточке лежит `net_profit_liquidation`
(report.py:294-295).

ЦЕНА, ЗАПЛАЧЕННАЯ 15.09. Целый день замеров ворот спреда судил по закрытому доходу.
На AUDNZD/alfa, 163 общих окна, контроль против узких ворот:
    по net_profit:  сумма 29 312 -> 16 327, убыточных окон 21 -> 0,  парно 151/12
    по net_liq:     сумма -213 102 -> +9 894, убыточных окон 120 -> 48, парно 146/17
Знак вердикта уцелел, ВСЕ ВЕЛИЧИНЫ - нет, и нынешняя корпусная настройка на альфе
оказалась убыточной там, где выглядела прибыльной.

ПОЧЕМУ ЛИНТЕР, А НЕ ПРАВИЛО В ШАПКЕ. Правило про net_profit было записано - в
objective.py, за год до этого. Его прочли и прошли мимо: я сам написал три прибора,
читая эту строку. Правило без вызывающего в этом проекте равно отсутствию правила.

ЧТО СЧИТАЕТСЯ НАРУШЕНИЕМ. Скрипт ЧИТАЕТ net_profit из словаря метрик
(`.get("net_profit")` или `["net_profit"]`) и при этом НИ РАЗУ не упоминает
net_profit_liquidation. Упоминание засчитывается любое: значит автор о различии знает.

КЛАПАН - СТРОКА `netprofit:ok` С ПРИЧИНОЙ. Он нужен, а не факультативен: половина
найденных файлов - сверщики ДВИЖКОВ (быстрый против медленного, python против MT5,
чекпойнт против прогона без него), и там net_profit уместен, потому что сравниваются
две реализации одной величины, а не две экономики. Такой файл обязан это сказать.

ХРАПОВИК ЗАВЕЛИ И ТУТ ЖЕ СНЯЛИ, потому что долга не оказалось. Первая оценка была
"130 файлов читают net_profit" - и она пугала настолько, что просилась в храповик по
образцу doc_links_check. Настоящее число: 113 упоминают, ЧИТАЮТ из словаря метрик и при
этом молчат про ликвидационный - четырнадцать, из них девять законны. Остальные пять
починены в ту же ночь, и preflight с тех пор зовёт прибор с --all: храповик заводят под
долг, а долга нет. Список CLEAN оставлен для режима без --all - он пригодится, если долг
появится снова.

    python -X utf8 scripts/net_profit_lint.py
    python -X utf8 scripts/net_profit_lint.py --all
    python -X utf8 scripts/net_profit_lint.py --self-test
"""
import argparse
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NL = chr(10)
VALVE = "netprofit:ok"
HONEST = "net_profit_liquidation"
#: чтение из словаря метрик, а не любое упоминание слова
READ = re.compile(r"""\.get\(\s*["']net_profit["']|\[\s*["']net_profit["']\s*\]""")

#: ФАЙЛЫ, КОТОРЫЕ СЕЙЧАС В ПОРЯДКЕ, и обязаны такими остаться. Пополняется по мере
#: починки долга - как и у doc_links_check, имя приходит сюда, когда файл вычищен.
CLEAN = (
    "scripts/t303_gate_pair.py",
    "scripts/t311_spread_curve.py",
    "scripts/t313_throttle_signature.py",
    "scripts/t270_yield_pair.py",
    "scripts/t270_basket_yield.py",
    "scripts/t295_profile_pair.py",
)


def offends(text: str) -> bool:
    """Читает закрытый доход и ни разу не поминает ликвидационный, без клапана."""
    if VALVE in text:
        return False
    if HONEST in text:
        return False
    return bool(READ.search(text))


def scan(root: str = ROOT, names=None) -> tuple:
    """(проверено, [(файл, беда)])."""
    if names is None:
        import glob
        names = sorted(os.path.relpath(p, root).replace(os.sep, "/")
                       for p in glob.glob(os.path.join(root, "scripts", "*.py")))
    checked, bad = 0, []
    for rel in names:
        p = os.path.join(root, rel.replace("/", os.sep))
        if not os.path.exists(p):
            bad.append((rel, "в списке чистых, но файла нет"))
            continue
        checked += 1
        try:
            txt = io.open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        if offends(txt):
            bad.append((rel, "судит по net_profit и ни разу не поминает "
                             + HONEST + "; клапан: " + VALVE + " с причиной"))
    return checked, bad


def self_test() -> int:
    good = 'x = m.get("net_profit_liquidation")' + NL + 'y = m.get("net_profit")'
    bad = 'y = m.get("net_profit")'
    valved = '# netprofit:ok - сверяет ДВИЖКИ, а не экономику' + NL + bad
    assert offends(bad), "чтение закрытого дохода без оговорки обязано краснеть"
    assert not offends(good), "файл, знающий про ликвидационный, не нарушитель"
    assert not offends(valved), "клапан обязан работать"
    # УПОМИНАНИЕ В КОММЕНТАРИИ - НЕ ЧТЕНИЕ
    assert not offends("# тут про net_profit написано, но не читается"), "слово != чтение"
    # ОБЕ ФОРМЫ ЧТЕНИЯ ЛОВЯТСЯ
    assert offends('v = m["net_profit"]'), "квадратные скобки тоже чтение"
    assert offends("v = m.get( 'net_profit' )"), "пробелы внутри вызова не спасают"
    # ЛИКВИДАЦИОННОЕ ЧТЕНИЕ НЕ ЛОВИТСЯ КАК ЗАКРЫТОЕ - иначе правильный файл краснеет
    assert not offends('v = m.get("net_profit_liquidation")'), \
        "чтение честной величины не нарушение"
    # ПРОПАВШИЙ ФАЙЛ ИЗ СПИСКА ЧИСТЫХ - ТОЖЕ БЕДА, А НЕ ТИШИНА
    checked, bad = scan(names=("scripts/нет-такого.py",))
    assert checked == 0 and bad and "файла нет" in bad[0][1], (checked, bad)
    print("самопроверка net_profit_lint: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--all", action="store_true",
                    help="весь scripts/, а не только храповик по чистым")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    checked, bad = scan(names=None if a.all else list(CLEAN))
    print("ЧЕСТНАЯ ВЕЛИЧИНА ДОХОДА (%s): проверено файлов %d, нарушителей %d"
          % ("весь scripts" if a.all else "храповик по чистым", checked, len(bad)))
    for rel, why in bad:
        print("  %s - %s" % (rel, why))
    if bad and a.all:
        print()
        print("Не всякое чтение net_profit - беда: сверщики ДВИЖКОВ сравнивают две")
        print("реализации одной величины, и там оно уместно. Но сказать об этом должен")
        print("файл, а не память: строка " + VALVE + " с причиной.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
