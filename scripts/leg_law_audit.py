# -*- coding: utf-8 -*-
"""КТО СУДИТ РЫЧАГ ТАБЛИЦЕЙ ВЕРДИКТОВ И СПРОСИЛ ЛИ, НОГА ЭТО ИЛИ ЗАКОН (T-391, пункт 5).

ЗАЧЕМ. Вопрос оператора 21.09: "а не свойство ли это валютной пары, а не общий
закон?" Прибор для ответа есть с того же дня (scripts/leg_or_law.py: знак по ногам,
перестановочный нуль по меткам ног, концентрация на одной ноге, связь со свойствами
ленты), но его не зовёт никто: парная таблица scripts/verdict_table.py считает
выигрыши ПО РУКАМ внутри ноги и ничего не говорит про разброс МЕЖДУ ногами. Цена
уже оплачена дважды - закон дальнобойности 4 ноги из 5 дал 1 из 6 на холдауте
(T-388), список "строго доминирующих" рук оказался ниже случайного уровня. Прибор,
который существует, но который никто не зовёт, - тот же провал, что три проверки,
упомянутые только в прозе (14.08).

ПРАВИЛО. Скрипт в scripts/, который строит таблицу вердиктов рычага (импортирует
verdict_table), обязан либо позвать leg_or_law (импорт или вызов), либо нести
клапан `leg:ok` С ПРИЧИНОЙ: "одна нога", "свод по ногам делает t3xx_summary.py".
Клапан без причины - это молчание, а не объяснение.

СТАРЫЕ СКРИПТЫ получают льготу ПО ИМЕНИ (GRANDFATHERED), а не по дате: они писались
до правила, и переписывать отчёты, уже отданные оператору, значит подделывать
улики. Новый скрипт в список не вписывается - он зовёт прибор или объясняет, почему
не зовёт.

    python -X utf8 scripts/leg_law_audit.py
    python -X utf8 scripts/leg_law_audit.py --quiet
    python -X utf8 scripts/leg_law_audit.py --self-test
"""
import argparse
import glob
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

IMPORTS_TABLE = re.compile(r"^\s*(from\s+verdict_table\s+import|import\s+verdict_table)", re.M)
CALLS_LAW = re.compile(r"\bleg_or_law\b")
VALVE = re.compile(r"leg:ok\s*[-:,(]?\s*(.*)$", re.M)
MIN_REASON = 4

#: написаны до правила (27.09.2026) - льгота по имени, список не пополняется
GRANDFATHERED = frozenset((
    "news_pause_sweep.py", "side_lot_sweep.py", "t173_symbol_holdout.py", "t206_volpause_sweep.py",
    "t211_skim_sweep.py", "t214_reselect.py", "t215_realmoney.py", "t271_composition.py",
    "t290_leg_ranking.py", "t351_partial_sweep.py", "t362_surrender_sweep.py", "t365_perside_sweep.py",
    "t367_class_counterfactual.py", "t373_cliff_sweep.py", "t378_knee_forensics.py",
    "t379_resolution_sweep.py", "t385_flat_ladder.py", "t388_reach_band.py", "t414_tape_swap.py",
    "t464_tp_speed.py", "t466_search_arms.py",
))
EXEMPT = frozenset(("verdict_table.py", "leg_or_law.py", "leg_law_audit.py"))


def judge(name: str, text: str) -> tuple:
    """(нарушитель ли, почему). Не нарушитель - если таблицы нет, прибор зовётся,
    клапан с причиной стоит или скрипт в списке льготы."""
    if name in EXEMPT or not IMPORTS_TABLE.search(text):
        return False, "таблицы вердиктов нет"
    if CALLS_LAW.search(text):
        return False, "leg_or_law зовётся"
    for m in VALVE.finditer(text):
        if len(m.group(1).strip()) >= MIN_REASON:
            return False, "клапан leg:ok: %s" % m.group(1).strip()[:60]
    if name in GRANDFATHERED:
        return False, "льгота по имени (написан до правила)"
    if VALVE.search(text):
        return True, "клапан leg:ok БЕЗ причины"
    return True, "строит таблицу вердиктов и не спрашивает, нога это или закон"


def audit(root: str = ROOT) -> list:
    bad = []
    for path in sorted(glob.glob(os.path.join(root, "scripts", "*.py"))):
        try:
            text = io.open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        name = os.path.basename(path)
        is_bad, why = judge(name, text)
        if is_bad:
            bad.append((os.path.relpath(path, root).replace(os.sep, "/"), why))
    return bad


def self_test() -> int:
    table = "from verdict_table import render\n"
    cases = [
        ("new_sweep.py", table + "print(render(rows))\n", True),
        ("new_sweep.py", table + "import leg_or_law as LL\nLL.judge(eff)\n", False),
        ("new_sweep.py", table + "# leg:ok - одна нога, судить по ногам нечего\n", False),
        ("new_sweep.py", table + "# leg:ok\n", True),
        ("t385_flat_ladder.py", table, False),
        ("plain.py", "print('нет таблицы')\n", False),
        ("new_sweep.py", "def f():\n    import verdict_table as VT\n    VT.render([])\n", True),
    ]
    for name, text, want in cases:
        got, why = judge(name, text)
        if got != want:
            print("САМОПРОВЕРКА leg_law_audit: ПРОВАЛ на %s (%r): ждал %s, вышло %s (%s)"
                  % (name, text[:40], want, got, why))
            return 1
    print("САМОПРОВЕРКА leg_law_audit: OK (таблица без прибора ловится, клапан требует причину, "
          "льгота только по имени)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    bad = audit()
    if bad:
        print("[leg_law_audit] таблица вердиктов рычага без вопроса 'нога или закон' (T-391):")
        for path, why in bad:
            print("  %s - %s" % (path, why))
        print("  лечение: позвать scripts/leg_or_law.py (judge по эффекту на ногу) или "
              "клапан 'leg:ok' с причиной")
        return 1
    if not a.quiet:
        print("[leg_law_audit] чисто: скриптов с таблицей вердиктов %d, из них в льготе по имени %d"
              % (sum(1 for p in glob.glob(os.path.join(ROOT, "scripts", "*.py"))
                     if IMPORTS_TABLE.search(io.open(p, encoding="utf-8", errors="replace").read())
                     and os.path.basename(p) not in EXEMPT), len(GRANDFATHERED)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
