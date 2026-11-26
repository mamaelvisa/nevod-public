#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""One command that runs every standing check this project keeps forgetting.

The problem this solves is not "there are no checks". It is that the checks
EXIST and nothing calls them. As of 2026-08-14 `check_ascii_numbers.py`,
`farm_check.py` and `run_health.py` were referenced only in prose; the only git
hook was post-commit (backup); 185 test files had no CI. The ASCII-math rule was
broken twice while its own linter sat unused in scripts/ - which is the whole
disease in one example: a rule, a written check for it, and no caller.

So: one entry point, wired into pre-commit.

    python -X utf8 scripts/preflight.py          # fast (seconds) - the hook runs this
    python -X utf8 scripts/preflight.py --full   # + determinism gate + tests

The fast set is deliberately fast. A pre-commit hook that takes minutes gets
bypassed with --no-verify within a week, and then it protects nothing.
T-326 (2026-09-16): measured, not assumed - every run writes each check's cost
to logs/preflight_state.json and prints the gate against a 60 s budget; the
guard test set (869 tests, 310 s) runs after the commit instead of before it.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = [sys.executable, "-X", "utf8"]

# T-326 (16.09.2026): the gate's own cost is MEASURED, not assumed. The
# docstring above promised seconds; the duty session measured 10-12 minutes per
# commit, eight attempts and four refusals in one shift, about 80 minutes of
# waiting. Every run writes what each check cost, so the budget is judged by a
# number and a check that outgrows it can be moved to health_sweep by name.
PREFLIGHT_STATE = os.path.join(ROOT, "logs", "preflight_state.json")
BUDGET_SEC = 60.0

# Documents a session is REQUIRED to read in full. Past ~256 KB a file cannot be
# read at all, which is exactly how STATE.md silently broke the session-start
# protocol for a week in August 2026. The caps are well under that on purpose.
#
# docs/tasks.yaml LEFT this list on 2026-08-16, operator decision. Its 120 KB
# cap had started binding on LIVE work - 59 open tasks cost 102.9 KB while the
# closed stubs cost 6.5, and both documented remedies answered "nothing to
# compact". The cap was treating the symptom: the registry was two things at
# once, storage and mandatory reading, and those scale in opposite directions.
# Now the mandatory read is the GENERATED index (docs/TASKS_INDEX.md, one line
# per task, done included so a returning session does not reopen them), and the
# yaml is storage: parsed by tasks.py, read by humans ADDRESSED BY ID, never
# front to back. Storage growth is governed by rotation (tasks_compact.py),
# not by a commit gate that eventually blocks the wrong person.
SIZE_CAPS_KB = {
    "STATE.md": 60,
    "LAB_MANUAL.md": 60,
    "CLAUDE.md": 30,
    "docs/FINDINGS.md": 120,
    # Справочник аварии, выделен из FINDINGS 18.08.2026 (T-099). Потолок ему
    # нужен по той же причине, что и остальным: файл, который читают в момент
    # аварии, обязан оставаться пролистываемым.
    "docs/DIAGNOSTICS.md": 60,
    # Уроки про машину, выделены из FINDINGS 22.08.2026 по АДРЕСАТУ: их
    # читают, когда трогают обвязку, а не когда проектируют опыт.
    "docs/INFRA_LESSONS.md": 60,
    "docs/TASKS_INDEX.md": 16,
}

ASCII_PATHS = ["STATE.md", "LAB_MANUAL.md", "CLAUDE.md", "docs/FINDINGS.md",
               "docs/DIAGNOSTICS.md", "docs/INFRA_LESSONS.md",
               "docs/tasks.yaml", "docs/BACKLOG.md", "docs/TASKS_INDEX.md",
               "docs/journal/README.md"]

# Архив выводов - тот же текст, что вчера лежал в FINDINGS, и правило про
# ASCII-математику рядом с цифрой действует на него ровно так же. Глоб, а не
# перечисление: файлы архива заводятся по месяцам сами, а фиксированный список
# отстал бы от них так же, как отстают все списки, которые надо помнить руками.
ASCII_PATHS += sorted(
    os.path.relpath(p, ROOT).replace("\\", "/")
    for p in glob.glob(os.path.join(ROOT, "docs", "findings_archive", "*.md")))


class Check:
    """soft=True: провал ПРЕДУПРЕЖДАЕТ, но не роняет коммит.

    Заведено 22.08 под findings_audit. Разница содержательная, а не
    косметическая: «документ переполнен» - это отказ, потому что чинится он
    за минуту; «до потолка осталось десять килобайт» - это повод подумать,
    и блокировать им коммит значит научить обходить preflight ключом
    --no-verify, после чего замолчат и настоящие проверки.
    """

    def __init__(self, name: str, argv: list[str], why: str,
                 soft: bool = False) -> None:
        self.name, self.argv, self.why = name, argv, why
        self.soft = soft


def _run(check: Check) -> tuple[bool, str, float]:
    t0 = time.time()
    try:
        p = subprocess.run(check.argv, cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=1800)
    except Exception as exc:                                    # noqa: BLE001
        return False, f"не удалось запустить: {exc}", time.time() - t0
    out = (p.stdout or "") + (p.stderr or "")
    return p.returncode == 0, out.strip(), time.time() - t0


# Лекарство СВОЁ у каждого файла. Прежняя версия печатала state_rotate для
# любого переполнения и на превышении docs/tasks.yaml советовала увозить ленту
# журнала - отчёт, говорящий не о том, это тот же класс, на который проект уже
# потратил часы.
REMEDY = {
    # Переполненный ИНДЕКС не чинится пере-рендером: строк ровно столько,
    # сколько задач. 16 КБ это примерно 130 задач - если их больше, лекарство
    # называется разбором завалов, и оно ручное по существу.
    "docs/TASKS_INDEX.md": ("разобрать реестр: закрыть мёртвое, унести done в "
                            "журнал (scripts/tasks_compact.py --archive-done), "
                            "затем scripts/tasks.py --render"),
    "STATE.md": "python -X utf8 scripts/state_rotate.py --rotate",
    # Перенесено 16.08 с ветки claude/confident-grothendieck-488195, где этот
    # инструмент и написан. Общая фраза ниже предлагала человеку изобрести
    # операцию заново в тот момент, когда коммит УЖЕ заблокирован: 16.08 я
    # трижды за день выселял разделы руками, без архива и без сверки, ровно
    # потому что лекарство не было названо.
    "docs/FINDINGS.md": (
        "python -X utf8 scripts/findings_rotate.py     # какие разделы есть и сколько весят\n"
        "                    затем с --section «часть заголовка» --apply"),
}
_REMEDY_DEFAULT = "разнести файл: долговечное в свой документ, ссылку сюда"


def staged_paths() -> set[str] | None:
    """Пути, затронутые ГОТОВЯЩИМСЯ коммитом. None, если спросить не удалось."""
    try:
        p = subprocess.run(["git", "diff", "--cached", "--name-only"],
                           cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
        if p.returncode != 0:
            return None
        return {ln.strip().replace("\\", "/") for ln in p.stdout.splitlines() if ln.strip()}
    except Exception:                                           # noqa: BLE001
        return None


def staged_deleted_docs() -> set[str]:
    """Пути под docs/, которые готовящийся коммит УДАЛЯЕТ или переименовывает.
    Ссылка из FINDINGS ломается и коммитом, который FINDINGS не трогает, - если он
    сносит отчёт (замечание дежурной сессии 16.09, T-326)."""
    try:
        p = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=DR"],
                           cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
        if p.returncode != 0:
            return set()
        return {ln.strip().replace("\\", "/") for ln in p.stdout.splitlines()
                if ln.strip().replace("\\", "/").startswith("docs/")}
    except Exception:                                           # noqa: BLE001
        return set()


def check_sizes(only: set[str] | None = None) -> tuple[bool, str]:
    """Потолки размеров. `only` ограничивает проверку затронутыми файлами.

    ПОЧЕМУ ОГРАНИЧЕНИЕ (2026-08-15). Гейт был общерепозиторным, и при двух
    агентах в одном дереве переполнение реестра ОДНИМ блокировало не связанный
    с ним коммит ДРУГОГО. Это ложные ворота: человек не вызывал беду и не может
    её чинить, потому что файлом сейчас владеет сосед. А проект уже знает, чем
    кончаются ложные ворота - их обходят через --no-verify, и потом проверка
    молчит месяцами.
    Роли разделены: pre-commit отвечает «можно ли ЭТОТ коммит» и смотрит только
    на затронутое; «здоров ли репозиторий целиком» спрашивает health_sweep и
    говорит голосом, а не блокировкой. Файл может вырасти только через коммит,
    который его трогает, поэтому виноватого гейт всё равно ловит - в тот момент,
    когда он и виноват.
    """
    bad = []
    for rel, cap in SIZE_CAPS_KB.items():
        if only is not None and rel not in only:
            continue
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            bad.append((rel, f"{rel}: ОТСУТСТВУЕТ"))
            continue
        kb = os.path.getsize(path) / 1024
        if kb > cap:
            bad.append((rel, f"{rel}: {kb:.1f} КБ > потолка {cap} КБ"))
    if bad:
        lines = [msg for _, msg in bad]
        lines.append("\nФайл, который сессия обязана прочитать целиком, должен")
        lines.append("быть читаемым. Лекарство:")
        for rel, _ in bad:
            lines.append(f"  {rel}: {REMEDY.get(rel, _REMEDY_DEFAULT)}")
        return False, "\n".join(lines)
    scope = "затронутых коммитом" if only is not None else "всех обязательных"
    return True, f"размеры {scope} документов в пределах потолков"


def _record_state(args, timings: list, total: float, failures: list) -> None:
    """След ворот: когда, в каком режиме, сколько стоила каждая проверка.
    Никогда не роняет preflight - след это удобство, а не ворота."""
    rec = {
        "at": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "mode": "full" if args.full else ("scope-commit" if args.scope_commit else "fast"),
        "total_secs": round(total, 1),
        "budget_secs": args.budget_sec,
        "checks": timings,
        "failures": [name for name, _, _ in failures],
    }
    try:
        os.makedirs(os.path.dirname(PREFLIGHT_STATE), exist_ok=True)
        tmp = PREFLIGHT_STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(rec, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, PREFLIGHT_STATE)
    except OSError as exc:
        print(f"[ПРЕД] след ворот не записан: {exc}")


def _budget_line(timings: list, total: float, budget: float) -> str:
    """«ворота N с при норме M» плюс поимённо всё, что дороже десятой доли нормы."""
    heavy = sorted((t for t in timings if t["secs"] >= budget / 10), key=lambda t: -t["secs"])
    verdict = "в норме" if total <= budget else f"ДОРОЖЕ НОРМЫ в {total / budget:.1f} раза"
    line = f"ВОРОТА: {total:.0f} с при норме {budget:.0f} с - {verdict}"
    if heavy:
        line += "; дорогие: " + ", ".join(f"{t['name']} {t['secs']:.0f} с" for t in heavy[:6])
    return line


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--full", action="store_true",
                    help="добавить эталон детерминизма и тесты (минуты, не секунды)")
    ap.add_argument("--scope-commit", action="store_true",
                    help="потолки размеров проверять только у файлов, затронутых "
                         "готовящимся коммитом (режим pre-commit)")
    ap.add_argument("--budget-sec", type=float, default=BUDGET_SEC,
                    help=f"норма стоимости ворот в секундах (по умолчанию {BUDGET_SEC:.0f})")
    args = ap.parse_args(argv)
    t_start = time.time()

    only = staged_paths() if args.scope_commit else None

    checks = [
        # T-087: у тестов появился вызывающий. Здесь стоит БЫСТРАЯ половина -
        # маркер guard без slow, 48 тестов и 9 секунд: те, что стерегут приборы
        # (сверку с MT5, проверку улик, реестр, ротацию FINDINGS). Полный набор
        # (350 с) идёт ночью через scripts/test_sweep.py --full: повесить его
        # сюда - значит купить --no-verify через неделю, а обойдённая проверка
        # не защищает ничего. Три теста, из-за которых задача заведена,
        # покраснели от правки ИСХОДНИКА и простояли так сутки; отбор по
        # изменённым файлам их бы не поймал, поэтому guard гоняется всегда.
        # T-326 (16.09.2026): THE GUARD SET LEFT THE GATE. Designed as 48 tests in
        # 9 s, it had grown to 869 tests in 310 s - five of the 10-12 minutes a
        # commit cost; one shift measured eight attempts, four refusals and about
        # 80 minutes of waiting, and one refusal was a RACE (a script already on
        # disk, its self-test not yet in the table when preflight started). The set
        # now runs DETACHED from the post-commit hook and writes its trace (commit
        # hash, red ids) to logs/test_state.json; this check READS the trace and
        # WARNS on red or stale - never refuses: code is repaired by the next
        # commit, and health_sweep plus the briefing shout about a red HEAD within
        # minutes. What stays in the gate is what guards the RECORD (registry,
        # links, ASCII, sizes) - a broken record is found weeks later, code is not.
        Check("след guard-тестов", PY + ["scripts/test_sweep.py", "--trace-check"],
              "guard-тесты идут после коммита; красный или протухший след - повод "
              "посмотреть, а не стена",
              soft=True),
        # МЯГКАЯ: ветка с готовой работой - повод её разобрать, а не запрет
        # коммитить. Найдено ревью 31.08: пять веток верстаков несли работу
        # мимо master, включая ЛЕКАРСТВО к открытой задаче T-180 приоритета 1
        # (диагноз в master, починка в верстаке 16 часов - и всё это время
        # каждая новая кампания продолжала искать те же вырожденные конфиги).
        # Класс закрывали дважды руками (0dd7582, T-109) и оба раза он
        # вернулся, потому что .gitignore прячет КАТАЛОГ верстака, а ветка
        # остаётся в репозитории и никем не опрашивается.
        Check("работа мимо master", PY + ["scripts/worktree_debt.py"],
              "ветка верстака с неслитыми коммитами не видна ничему: "
              "лекарство к открытой задаче лежало так 16 часов",
              soft=True),
        Check("реестр задач", PY + ["scripts/tasks.py", "--check"],
              "задача без критерия приёмки не может быть закончена"),
        Check("BACKLOG не протух", PY + ["scripts/tasks.py", "--check-sync"],
              "BACKLOG.md производный: он обязан совпадать с tasks.yaml"),
        Check("ASCII в числах", PY + ["scripts/check_ascii_numbers.py",
                                      "--paths"] + ASCII_PATHS,
              "консоль не рисует U+2212: -2653 превращается в ?2653"),
        # T-161/03.09: задача планировщика может числиться Ready, иметь
        # включённый триггер и НЕ ЗАПУСКАТЬСЯ НИ РАЗУ - у Nevod_T161_day_spreads
        # при регистрации не закавычили путь, и Windows разрезал его по пробелу
        # в "Софт для тестирования". Нашлось СЛУЧАЙНО, разовой командой. Мягкая:
        # чинить расписание - решение человека, а блокировать коммит чужой
        # сломанной задачей значит научить обходить preflight.
        Check("задачи планировщика", PY + ["scripts/sched_audit.py", "--check"],
              "заведённая задача может не запускаться НИ РАЗУ и молчать об этом",
              soft=True),
        # T-217 (05.09): правило CLAUDE.md имеет право на прозу, только если его
        # нельзя превратить в проверку. Аудит называет для каждого правила его
        # исполнителя и того, кто исполнителя зовёт; правило без живого
        # исполнителя старше 30 дней - красное. Мягкая, пока слоение CLAUDE.md
        # не решено оператором: блокировать коммит собственной конституцией -
        # значит выучить --no-verify.
        # T-322 п.3 (29.09): значение, которое документ старта называет, а читатель исполняет (адрес фермы, цель кампании,
        # плечо рецепта, потолки), сверяется с кодом по явному списку пар; шесть противоречий аудита 16.09 были прозой-копиями
        # таких значений. Жёсткая: строка таблицы чинится за минуту, а неверная константа в брифинге стоит опыта.
        Check("константы документов сверены с кодом", PY + ["scripts/doc_facts_check.py", "--quiet"],
              "строка документа старта расходится с кодом, который владеет значением - читатель поверит не тому (T-322)"),
        Check("правила CLAUDE.md с исполнителями", PY + ["scripts/claude_md_audit.py", "--strict"],
              "правило без исполнителя старше месяца - проза, которую никто не проверяет",
              soft=True),
        # T-216 (05.09): таблица вердикта одна - verdict_table; скрипт, печатающий
        # «доход/пол» мимо неё, снова забудет парный счёт, разложение или сделки.
        Check("таблицы вердикта через verdict_table", PY + ["scripts/table_lint.py", "--strict"],
              "три правила о таблицах живут кодом в одном помощнике; обход - комментарий table:ok",
              soft=True),
        # T-333 (17.09): пять клиентов подачи, стартовав с разницей в три секунды,
        # подняли ДОМА 16 воркеров на 37 ГБ - каждый считал местный полк по свободной
        # памяти сам за себя и никто не видел остальных. Соседний прогон получил 11
        # процессорных минут за 40 календарных. Предотвращение живёт в python_bridge
        # и принадлежит T-333; эта проверка ВИДИТ перебор, и потому мягкая - она
        # говорит о состоянии машины, а не о готовящемся коммите.
        Check("местный полк не больше потолка", PY + ["scripts/local_regiment.py", "--strict", "--quiet"],
              "эта машина берёт 2-4 ядра; полком работает ферма, а не она",
              soft=True),
        # ТА ЖЕ БЕДА, НО В КОДЕ, А НЕ В ТАБЛИЦЕ ПРОЦЕССОВ (T-333, добавлено 18.09).
        # Живая перепись выше видит полк, только когда он УЖЕ поднят - то есть уже
        # задушил соседа. 18.09 это случилось при мне: драйвер поднял семь воркеров при
        # потолке четыре, рядом с идущими воротами детерминизма. Признак был в КОДЕ и
        # читался за секунду, а нашёлся запуском. Мягкая по той же причине, что и мир
        # издержек: долги названы поимённо, но чинятся разбором драйвера, а не перед
        # коммитом.
        # 18.09: git worktree remove --force пошёл ПО СТЫКУ на настоящий tick_cache и
        # снёс 17 символов лент; git status их не увидел (гитигнорное), и я объявил
        # "всё цело". 19.09, когда урок превращали в прибор, в мёртвом worktree нашлось
        # ещё 304 стыка - 271 на настоящий run_catalog, то есть на ВСЕ карточки проекта.
        # Проверка МЯГКАЯ: стык не мешает коммиту, он мешает УБОРКЕ, и снимать его надо
        # осознанно, а не под чужой коммит.
        Check("стыки внутри worktree (мина для уборки)",
              PY + ["scripts/worktree_junction_guard.py", "--strict", "--quiet"],
              "снять: scripts/worktree_junction_guard.py --defuse <worktree>; "
              "удаление worktree со стыком стирает НАСТОЯЩИЕ данные",
              soft=True),
        # "местный полк" (local_regiment --audit) and "мир издержек" (cost_world_audit)
        # moved below the list: they run BY CONDITION since T-326 (28.09).
        # T-321 (17.09): ошибка живёт на СТЫКЕ трёх словарей - настройки советника,
        # поле конфига, метрика карточки. Цена измерена 16.09: ложный ноль на 6 615
        # карточках по полю grid_step_base_buy, которого нет вовсе. Проверка мягкая,
        # пока словарь наполняется: она называет ЧИСЛО непокрытых, а не блокирует.
        # ЖЁСТКАЯ С 17.09, КАК ТОЛЬКО ПОКРЫТИЕ СТАЛО ПОЛНЫМ. Мягкой она была ровно
        # столько, сколько наполнялся словарь: 92 долга заблокировали бы каждый коммит.
        # Теперь читаемых без описания НОЛЬ из 102, и красное означает ровно одно - в
        # config.py завели поле и не сказали, что оно значит, либо в словаре осталась
        # строка под полем, которого больше нет. И то и другое чинится за минуту.
        Check("словарь полей покрывает читаемое", PY + ["scripts/fields_glossary.py", "--check", "--strict", "--quiet"],
              "поле, которое драйверы читают, обязано иметь описание хоть в одном из трёх словарей",
              soft=False),
        # 17.09: самая дешёвая проверка из всех, и её не было. Хвостовой комментарий,
        # вставленный в начало МНОГОСТРОЧНОГО выражения, съел продолжение строки, файл
        # перестал разбираться, и поймал это только набор самопроверок - через полтора
        # часа и за 160 секунд. Preflight проверял всё, кроме того, что файл является
        # питоном. Жёсткая по построению: синтаксическая ошибка не бывает спорной.
        Check("файлы коммита разбираются", PY + ["scripts/syntax_gate.py", "--staged", "--quiet"],
              "синтаксическая ошибка в скрипте коммита - это сломанный драйвер у следующей смены",
              soft=False),
        # T-325 (17.09): правка не догоняет процесс, который файл уже прочитал. Точное
        # РАСХОЖДЕНИЕ по штампу роняет код возврата, ПОДОЗРЕНИЕ по времени только
        # печатается: перезапуск стоит посчитанных заданий, решать человеку.
        Check("живые процессы на коде дерева", PY + ["scripts/code_stamp.py", "--strict", "--quiet"],
              "процесс, читавший файл до правки, считает по коду, которого в дереве уже нет",
              soft=True),
        # T-231 (06.09): карточки могут лежать как *.json.gz; скрипт, который
        # перебирает *.json в каталоге мимо cardfile, после сжатия увидит ПУСТОЙ
        # каталог - ноль карточек без ошибки. Только файлы готовящегося коммита:
        # 50 исторических скриптов с тем же идиомом остаются как есть.
        Check("карточки через cardfile", PY + ["scripts/cardfile_lint.py", "--strict", "--staged"],
              "glob('*.json') по каталогу после сжатия молча даёт ноль карточек",
              soft=True),
        # 21.09, заказ оператора: "часть карточек без спреда, часть без свопов и
        # комиссий, это постоянно заезжает в эксперименты и заново
        # переоткрывается как новость". 79% корпуса посчитано БЕЗ СПРЕДА, и это
        # записано в самих карточках - но не видно в момент чтения таблицы.
        # Только файлы коммита: 134 исторических прибора остаются как есть.
        Check("книга издержек названа", PY + ["scripts/costbook_lint.py", "--strict", "--staged"],
              "таблица денег без книги читается как платная, а в 79% корпуса спред не платился",
              soft=True),
        # T-428 (23.09), поправка оператора: "то, что это уплыло в архив и
        # теперь никто не помнит - плохо, потому что мы можем заново начать
        # крутить то, что уже себя дискредитировало". Вердикт ручки без
        # номера задачи и пути к улике - это то же самое "где-то мерили",
        # ради которого задача и заведена; а вердикт "не проверялось" у
        # ручки, которую перепись видела шевелящейся, - прямое противоречие
        # двух источников. Мягко: паспорт заполняется постепенно.
        Check("паспорт ручек", PY + ["scripts/knob_passport.py", "--check"],
              "вердикт без задачи и улики неотличим от 'помню, что где-то мерили'",
              soft=True),
        # T-430 (23.09): сторож без предела жизни ждал 38 часов, его образец
        # не совпал ни разу, и нашёл его ОПЕРАТОР, а не проверка. Второй
        # такой был написан в тот же день, уже после разбора - класс
        # воспроизводится сам. Только файлы коммита: исторические скрипты
        # чинятся по мере того, как их трогают.
        Check("сторож с пределом жизни",
              PY + ["scripts/watcher_cap_lint.py", "--staged"],
              "вечный цикл ожидания занимает слот и молчит - это зомби",
              soft=True),
        # 12.09, требование оператора «такие ошибки недопустимы»: за один день трижды
        # числа приходили из другого мира, чем заявлено (пад не доехал, каталог не
        # доехал, префикс профиля исторический), и признаком каждый раз было НЕ ТО
        # ЧИСЛО ИСХОДНЫХ ЕДИНИЦ. Поэтому отчёт, на который ссылается свежий вывод,
        # обязан называть своё происхождение в шапке.
        Check("происхождение чисел в выводах", PY + ["scripts/provenance.py", "--check"],
              "вывод, чей отчёт не называет профиль и число единиц, нечем проверить",
              soft=False),
        # 11.09: отстранённый символ (docs/symbol_bans.yaml) не должен возвращаться
        # в кампании молча. Проверка сторожит САМ реестр - запись без чисел, без
        # владельца и без даты это мнение, а не дело; исполнение запрета живёт в
        # champions.effective() и приколочено tests/test_symbol_bans.py.
        Check("реестр отстранённых символов", PY + ["scripts/symbol_bans.py", "--check"],
              "решение «эта пара нам не подходит» обязано жить в файле, а не в памяти агента",
              soft=False),
        # T-215 п.4 (05.09): чемпион без свежего паспорта - номинальный; счёт
        # паспортов на диске стоит миллисекунды, сам суд - минуту, поэтому
        # здесь только счёт. Мягкая: в день подключения паспортов 0 из 15.
        Check("паспорта чемпионов", PY + ["scripts/champion_judge.py", "--status", "--strict"],
              "всё, что измерено на чемпионе без паспорта, - замер на номинальном чемпионе",
              soft=False),   # hard since 07.09: red = the list lying, a known gap stays yellow
        # T-579 (09.10): три числа «погода или настройка» в отчёте чемпиона читают ГОТОВЫЕ отчёты T-576. Отчёт
        # переписали в другом формате или чемпион в реестре T215 сменился после расчёта - числа прежнего
        # чемпиона стоят бы под именем нового. Мягкая: жёлтая, пока кто-то не пересчитает E1 и E3b.
        Check("числа погоды чемпионов", PY + ["scripts/champion_weather.py", "--check"],
              "число прежнего чемпиона под именем нового - ложь в отчёте, которую не видно",
              soft=True),
        # T-053: ссылки FINDINGS протухают молча. run_catalog под .gitignore и
        # чистится по расписанию, и пять ссылок уже умерли незаметно - вывод
        # при этом остаётся верным (числа выписаны в текст), но перепроверить
        # его больше нечем. 2 секунды, чтобы это было видно в тот же день, а
        # не через месяц. Осознанно утраченная улика глушится клапаном
        # review:ok рядом со словами «УЛИКА УТРАЧЕНА».
        # T-264 (08.09, замечание оператора): оптимизировали модуль - счётчик,
        # снятый с него замером, остался прежним, и все отчёты от него врут молча.
        # Реестр docs/calibration.yaml держит зависимости каждого такого числа;
        # устаревшее число допустимо, только пока им владеет ОТКРЫТАЯ задача -
        # тот же порядок, что у пометок UNVERIFIED строкой ниже.
        Check("калибровки не отстали от кода",
              PY + ["scripts/calibration_audit.py", "--quiet"],
              "число, снятое замером до правки модуля, - это отчёт, который врёт молча",
              soft=True),
        Check("UNVERIFIED в ENGINE_PARITY с задачей",
              PY + ["scripts/parity_unverified_audit.py", "--quiet"],
              "непроверенное допущение брокера без задачи - забытый долг (правило CLAUDE.md, T-217)",
              soft=True),
        Check("ранжирование спросило про сигнал",
              PY + ["scripts/selection_audit.py", "--quiet"],
              "отбор лучшего по метрике без предпроверки - шаг, который 17.09 "
              "измерен как антисигнал (правило CLAUDE.md)",
              soft=True),
        # T-391 п.5 (27.09): таблица вердиктов рычага считает выигрыши по рукам ВНУТРИ
        # ноги и молчит о разбросе МЕЖДУ ногами; прибор leg_or_law есть с 21.09, но его
        # не звал никто. Жёсткая: старые скрипты в льготе по имени, краснеет только новый.
        Check("рычаг спросил: нога или закон",
              PY + ["scripts/leg_law_audit.py", "--quiet"],
              "таблица вердиктов рычага без вопроса 'свойство пары или общий закон' - "
              "дважды оплаченная ошибка (T-388, T-391)"),
        # T-677 (22.11): множественность считалась per-эксперимент и никогда ПО ПРОГРАММЕ;
        # леджер печатает число объявленных законов, ожидаемых ложных и семейный порог
        # следующего слова ЗАКОН при каждом коммите. Реестр, не вердикт - мягкая.
        Check("леждер рычагов (T-677)",
              PY + ["scripts/lever_ledger.py", "--summary"],
              "бюджет ложных открытий поверх всей программы рычагов "
              "(T-677: ЗАКОН объявляется на семейном alpha, а программа их не считала)",
              soft=True),
        # T-506 (24.10): у каждого подтверждённого дефекта облачного ревью должна быть
        # перепись опубликованных выводов на нём; отчёт сверяется с журналом по md5.
        Check("перепись экспозиции дефектов свежа",
              PY + ["scripts/defect_exposure.py", "--check"],
              "новый подтверждённый дефект в docs/cloud/verdicts_*.md без переписи опубликованных "
              "выводов на нём: кому не верить, неизвестно (T-506)",
              soft=True),
        Check("у оговорки есть род",
              PY + ["scripts/caveat_audit.py", "--quiet"],
              "оговорка без задачи-владельца пересчёта и без пометки ГРАНИЦА КОРПУСА - "
              "это мусор под ковром (правило CLAUDE.md, 17.09)",
              soft=True),
        # T-457 (25.09): правило денег в тестах одно - копилка, и живёт оно в машине
        # вывода t268. Две недели приборы судили выводом раз в месяц, а t276 держал
        # свою копию старого правила; эта проверка ловит вторую копию в тот же день.
        Check("правило денег одно - копилка",
              PY + ["scripts/money_rule_audit.py", "--quiet"],
              "вторая копия правила денег мимо машины вывода - то, из-за чего две недели "
              "судили выводом раз в месяц (правило CLAUDE.md, T-457)",
              soft=True),
        # T-525 (02.10): a closed hour of an hourly curve (None: weekend, holiday, hole) is not 0.0; it carries the last live value. Found three times in
        # three files (T-513.1, T-522, T-525) because every script wrote its own copy of the idiom; the reading now lives in scripts/closed_hours.py.
        Check("закрытый час читается переносом, не нулём",
              PY + ["scripts/closed_hour_audit.py", "--quiet"],
              "None в часовой кривой прочитан как 0.0: окно, кончающееся закрытым часом, теряет висящую корзину, а выходные режут эпизод "
              "просадки (T-513.1, T-522, T-525); читать через scripts/closed_hours.py или клапан closed:ok с причиной"),
        # T-570 (07.10): the tape of a live bot becomes a LIST of files (finished days under tape/ + the active ticks.bin); a script that opens ticks.bin alone reads ONE DAY and
        # says nothing. Every reader goes through scripts/tape_files.py; this check keeps a NEW one from walking around it (valve: `tape:ok <reason>`).
        Check("лента бота читается через tape_files",
              PY + ["scripts/tape_reader_audit.py", "--quiet"],
              "скрипт, открывающий ticks.bin мимо tape_files, после суточной ротации читает ОДНИ сутки и молчит об этом (T-570)"),
        # T-573 (07.10): a self-test helper `check(cond, msg)` called with the message first tests a non-empty string, which is always true - the self-test cannot fail and prints OK. The
        # first edition of scripts/t573_judge.py had 47 such checks; only the strict mutation run showed it. This check keeps the same slip out of every script (valve: `selftest:ok <reason>`).
        Check("помощник самопроверки не вызван строкой вместо условия",
              PY + ["scripts/selftest_helper_lint.py", "--quiet"],
              "check(\"сообщение\", условие) проверяет непустую строку, то есть всегда истину: самопроверка не может упасть и печатает OK (T-573, 07.10)"),
        # Сверка ссылок FINDINGS / INFRA_LESSONS - ниже, ПО УСЛОВИЮ (T-326).
        # Та же болезнь, что у ссылок FINDINGS, только на реестре: с
        # 15.08 разбор закрытой задачи живёт в журнале, а в tasks.yaml от неё
        # остаётся archived_to с якорем. Журнал режут на части и правят
        # заголовки - без этой проверки закрытая задача однажды укажет в
        # никуда, и узнают об этом ровно тогда, когда разбор понадобится.
        Check("ссылки реестра разрешаются",
              PY + ["scripts/verify_task_links.py", "--quiet"],
              "закрытая задача, чей разбор не находится, - потерянный разбор"),
        # T-301 (15.09): указатель архива уроков переехал из INFRA_LESSONS в сам
        # архив, и переезд меняет ГЛУБИНУ пути - ссылка, верная из docs/, изнутри
        # docs/infra_archive/ ведёт в пустоту. Markdown про это молчит, и читатель
        # узнаёт через месяц, придя за уроком. Проверка ХРАПОВИКОМ: стережёт файлы,
        # которые сейчас чисты, а накопленный долг (303 битые ссылки, почти все -
        # якоря в BACKLOG и FINDINGS) живёт отдельной задачей. Останавливать каждый
        # коммит на чужом долге значит научить обходить проверку.
        Check("ссылки документов не пачкаются",
              PY + ["scripts/doc_links_check.py"],
              "ссылка в никуда не звучит: её находят тогда, когда пришли за уроком"),
        # T-315 (15.09.2026): objective.py:14-21 год как называет net_profit НЕ ТОЙ
        # величиной - это прибыль ЗАКРЫТЫХ корзин, висящая в неё не входит вовсе.
        # Правило прочли и прошли мимо: за один день я написал три прибора, судивших
        # по ней. Цена на том же корпусе - сумма МИНУС 213 102 вместо плюс 29 312 и
        # 120 убыточных окон вместо 21; знак вердикта уцелел, все величины нет.
        # ПРОВЕРКА СРАЗУ ПО ВСЕМУ scripts/, а не храповиком по чистым: долг был закрыт
        # в ту же ночь и составил не 130 файлов, а 14, из которых девять - сверщики
        # ДВИЖКОВ (там величина уместна, и каждый говорит об этом клапаном
        # netprofit:ok с причиной). Храповик заводят под долг; долга нет.
        Check("вердикты судят по ликвидационному доходу",
              PY + ["scripts/net_profit_lint.py", "--all"],
              "закрытый доход не видит висящую корзину: конфиг, спрятавший в неё "
              "убыток, выглядит лучше того, кто убыток зафиксировал"),
        # T-023 / ENGINE_PARITY §8.5: costs.py считает своп формулой ПУНКТОВ
        # безусловно. Перепись 16.08 говорит, что все 59 спек в кэше - режим 1,
        # то есть дефект есть и не проявляется. Проверка стоит здесь, потому
        # что настоящее место отказа (SymbolSpec.swap_settings) лежит в
        # python_bridge и правится только на пустой машине; до тех пор пусть
        # хотя бы НЕ-FX символ не заводится в кэше молча.
        Check("режим свопа у символов кэша",
              PY + ["scripts/swap_mode_census.py"],
              "процент, подставленный в формулу пунктов, даёт правдоподобное "
              "и бессмысленное число, и ничего не падает"),
        # МЯГКАЯ: говорит о запасе ЗА десять килобайт до порога, чтобы решение
        # «что выселить» принималось спокойно, а не из отказавшего коммита. За
        # ночь на 22.08 FINDINGS упёрся в потолок трижды, и каждый раз выселять
        # приходилось то, что подвернулось.
        # T-323 (16.09.2026): у свежего вывода есть машинная шапка (величины, вердикт,
        # задача, дата), по ней сессия спрашивает «что известно про X» вместо чтения
        # 26 тысяч токенов. Храповик: без шапки - не ошибка до миграции, шапка с
        # ошибкой - ОТКАЗ. Жёсткая с 28.09 (T-323 п.1): мягкой она была неделю, ложных
        # срабатываний не дала, а 28.09 поймала три истинные ошибки (verdict вне словаря),
        # которые мягкий режим пропустил в коммиты.
        Check("шапки свежих выводов", PY + ["scripts/findings.py", "--check"],
              "вывод без величины в шапке не находится тем, кто спросит про ту же величину другими словами",
              soft=False),
        Check("запас в документах знания",
              PY + ["scripts/findings_audit.py", "--check"],
              "решение о выселении, принятое у стены, выселяет подвернувшееся",
              soft=True),
        # T-538 (03.10.2026): 172 корешка по 430 байт занимали 63% FINDINGS.md; корешки одной даты переноса идут одним
        # разделом. Ротация склеивает корешки СВОЕГО дня сама (findings_rotate._fold_same_day_stubs), эта проверка ловит
        # остальные пути (ручная правка, старый прибор): два корешка одной даты подряд - красное.
        Check("корешки одной даты слиты",
              PY + ["scripts/findings_stub_merge.py", "--check", "--quiet"],
              "корешок на каждый вывод съел 63% файла и однажды остановил запись новых выводов",
              soft=False),
    ]

    # T-326 (16.09.2026): сверка ссылок стоила 63-72 с (FINDINGS) и 15-17 с
    # (INFRA_LESSONS) на КАЖДОМ коммите - две трети ворот без тестов. Ссылка не
    # может сломаться коммитом, который не трогает сам документ и ничего под
    # docs/ не удаляет и не переименовывает, поэтому здесь она идёт ПО УСЛОВИЮ;
    # полную сверку раз на смену HEAD делает health_sweep (check_doc_links) -
    # условие дежурной сессии: «сужай ворота, но оставь периодическую полную
    # сверку, иначе обменяем 72 секунды на битую ссылку через месяц».
    _deleted_docs = staged_deleted_docs() if only is not None else set()
    _links_skipped: list[str] = []
    for _doc, _name, _why in (
            ("docs/FINDINGS.md", "ссылки FINDINGS живы",
             "вывод, чья единственная улика лежит в .gitignore, надо считать незаписанным"),
            # Переезд текста не должен снимать с него проверку: 22.08 из FINDINGS
            # уехали десять записей, и без этой строки их ссылки умирали бы молча.
            ("docs/INFRA_LESSONS.md", "ссылки INFRA_LESSONS живы",
             "перенесённый вывод теряет улику так же, как исходный")):
        if only is None or _doc in only or _deleted_docs:
            checks.append(Check(_name, PY + ["scripts/verify_claims.py", "--file", _doc,
                                             "--quiet"], _why))
        else:
            _links_skipped.append(_name)

    # T-326 (28.09.2026): two static audits of the DISPATCH CODE cost 21 s of an 81 s gate
    # (cost_world_audit 12.7 s, local_regiment --audit 8.3 s) against a norm of 60. Both parse
    # scripts/ and nothing else, so a commit that touches no code cannot create a debt they
    # would see - they run when the commit touches scripts/ or python_bridge/, and always in
    # --fast/--full. They are NOT moved into health_sweep: its problems speak aloud, and
    # cost_world_audit carries named live debts that would wake the operator on every HEAD.
    # T-335 (17.09): один и тот же капкан за семнадцать часов дважды - конфиг
    # приходил из источника с ДРУГИМ миром издержек, и нигде не было строки, которая
    # бы об этом спросила. В 05:20 это перевернуло три вердикта из одиннадцати, в
    # 22:00 выдало паспорт кандидату в книгу на ленте без слиппеджа. Мягкая: живые
    # долги названы поимённо, а чинить их надо с перепрогоном, а не перед коммитом.
    _code_touched = only is None or any(
        p.startswith("scripts/") or p.startswith("python_bridge/") for p in only)
    if _code_touched:
        checks += [
            Check("местный полк выключен в коде подачи",
                  PY + ["scripts/local_regiment.py", "--audit", "--strict", "--quiet"],
                  "подача обязана звать dispatch_configs с local_cap; "
                  "allow_local_fallback это ДРУГОЙ ключ и полк не выключает",
                  soft=True),
            Check("мир издержек у драйверов подачи",
                  PY + ["scripts/cost_world_audit.py", "--strict", "--quiet"],
                  "драйвер подачи обязан класть пад книги или объяснить клапаном pad:ok, почему нет",
                  soft=True),
        ]

    # Обвязка Claude Code (.claude/settings.json + scripts/claude_hooks/).
    # Хук, чья командная строка не пережила оболочку, НЕ ошибка ни для кого:
    # харнес молча продолжает без него. Проверять её на каждом коммите незачем
    # - это состояние МАШИНЫ, и о нём говорит session_start; но коммит,
    # ТРОГАЮЩИЙ обвязку, - ровно тот, который может её сломать, и вот он через
    # ворота проходить обязан.
    _harness_touched = only is None or any(
        p.startswith(".claude/") or p.startswith("scripts/claude_hooks/")
        for p in only)
    if _harness_touched:
        checks.append(
            Check("обвязка Claude Code",
                  PY + ["scripts/claude_hooks/harness_check.py"],
                  "хук, не доехавший до скрипта, молчит - и правило снова "
                  "остаётся без вызывающего"))
    # Шина облако -> машина (bridge/, scripts/remote_inbox.py). Проверять её на
    # каждом коммите незачем - три подпроцесса это полторы секунды впустую, - но
    # коммит, ТРОГАЮЩИЙ мост, обязан пройти через ворота: у моста отказы это не
    # удобство, а граница доверия (тип cmd, ключ script, обход каталога через
    # id). Правило CLAUDE.md: новая проверка приезжает ВМЕСТЕ со своим
    # вызывающим, иначе это ещё один линтер, лежащий без дела.
    _bridge_touched = only is None or any(
        p.startswith("bridge/") or p.startswith("scripts/remote_inbox")
        for p in only)
    if _bridge_touched:
        checks.append(
            Check("шина облако->машина",
                  PY + ["scripts/remote_inbox_smoke.py"],
                  "заявка из репозитория запускает код здесь: отказы cmd/script/"
                  "обход каталога - это граница, а не вкус"))

    if args.full:
        checks += [
            # --full still runs the guard set INLINE: before a long job you want
            # the answer now, not a trace from the last commit.
            Check("быстрые тесты (guard)", PY + ["scripts/test_sweep.py", "--fast",
                                                 "--quiet"],
                  "тест без вызывающего равен отсутствию теста - три простояли "
                  "красными сутки"),
            Check("эталон детерминизма",
                  PY + ["scripts/verify_engine_determinism.py"],
                  "движок обязан давать тот же ответ после правки"),
            # без --timeout: pytest-timeout в этом окружении не установлен, а
            # неизвестный флаг роняет весь прогон на разборе аргументов - то
            # есть «проверка» падала бы, ничего не проверив
            Check("быстрые тесты",
                  PY + ["-m", "pytest", "-q", "-x",
                        "tests/test_acceptance.py", "tests/test_account_guards.py"],
                  "опорные тесты движка"),
            # T-027: ворота скрининга Т41 стоят на путях запуска, и проверять
            # их некому, кроме этого списка - правило CLAUDE.md «новая
            # проверка приезжает ВМЕСТЕ со своим вызывающим». ~10 с, из них
            # шесть подпроцессов настоящих путей запуска.
            Check("пусковые ворота Т41",
                  PY + ["-m", "pytest", "-q", "tests/test_launch_guard.py",
                        "tests/test_launch_gates.py"],
                  "непроскринённый символ не должен запускаться ничем"),
        ]

    print("=" * 72)
    print("PREFLIGHT" + ("  (полный)" if args.full else "  (быстрый)"))
    print("=" * 72)

    failures = []

    if args.scope_commit and only is None:
        print("[ПРЕД] не смог спросить git о затронутых файлах - проверяю все")
    ok, msg = check_sizes(only)
    print(f"[{'OK ' if ok else 'СБОЙ'}] размеры документов")
    if not ok:
        failures.append(("размеры документов", msg,
                         "документ, который читают целиком, обязан быть читаемым"))
        print("       " + msg.replace("\n", "\n       "))

    warnings: list = []
    timings: list = []
    for c in checks:
        good, out, secs = _run(c)
        tag = "OK " if good else ("ПРЕД" if c.soft else "СБОЙ")
        print(f"[{tag}] {c.name}  ({secs:.1f} с)")
        timings.append({"name": c.name, "secs": round(secs, 1), "ok": good,
                        "soft": c.soft})
        if not good:
            (warnings if c.soft else failures).append((c.name, out, c.why))

    total = time.time() - t_start
    _record_state(args, timings, total, failures)
    print(_budget_line(timings, total, args.budget_sec))
    if _links_skipped:
        print("[--- ] " + ", ".join(_links_skipped)
              + ": коммит не трогает документ и ничего под docs/ не удаляет - полную"
                " сверку делает health_sweep при смене HEAD (T-326)")

    for name, out, why in warnings:
        print("")
        print(f"### {name} - ПРЕДУПРЕЖДЕНИЕ, коммит не блокируется")
        print(f"    зачем: {why}")
        for line in (out or "(без вывода)").splitlines():
            print(f"    {line}")

    print("-" * 72)
    if not failures:
        print("ВСЁ ЧИСТО")
        return 0
    print(f"СБОЕВ: {len(failures)}\n")
    for name, out, why in failures:
        print(f"### {name}")
        print(f"    зачем: {why}")
        for line in (out or "(без вывода)").splitlines():
            print(f"    {line}")
        print()
    return 1


if __name__ == "__main__":
    sys.exit(main())
