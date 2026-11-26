#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Ревью по диффу с прошлого ревью, по СОБСТВЕННОЙ таксономии отказов проекта.

ЗАЧЕМ ИМЕННО ТАК. У проекта есть повторяющиеся классы ошибок, каждый оплачен
часами: чтение отсутствующего ключа с безобидным дефолтом (worst_floating=0.0 в
четырёх скриптах, «survived 17/17» при четырнадцати слитых депозитах, cycles и
stop_out в config_ab), опознание процессов подстрокой (за одну сессию четыре
ложные картины), прибор без вызывающего (линтер ASCII лежал без дела, пока его
правило нарушали дважды), число из кода, скопированное в документацию и там
протухшее (эталон детерминизма месяц врал). Правило проекта — «нашёл ошибку,
преврати в код» — здесь применено к самому ревью: каждый класс стал проверкой.

ПОЧЕМУ ПО ДИФФУ, А НЕ ПО ВСЕМУ КОДУ. Замерено 14.08 перед тем, как писать: по
всему репозиторию эти проверки дают 203, 25 и 114 совпадений на 318 файлов.
Такой отчёт не читают - его закрывают. По диффу одной недели их единицы, и
каждое можно осмотреть. Полный обход остаётся под --full, но это аудит, а не
ревью, и он честно предупреждает о своём объёме.

ПО ДИФФУ - ЗНАЧИТ ПО СТРОКАМ, А НЕ ПО ФАЙЛАМ (исправлено 15.09.2026). До этой даты
обещание выше выполнялось наполовину: дифф выбирал ФАЙЛЫ, а каждый выбранный файл
читался ЦЕЛИКОМ. Правка одной строки в старом движковом файле тащила в отчёт всю его
историю, и ревью за семь дней дало 122 находки, из них 96 - легаси `except: pass`, к
правкам недели отношения не имеющие. То есть обычный режим упёрся ровно в ту беду, от
которой предупреждает абзац про --full. Теперь находка засчитывается, только если она
стоит на тронутой строке (или на следующей за ней - беда "проглоченное исключение"
отмечается на `except`, а живёт на `pass`). Тот же дифф дал 65 находок вместо 122.

ЧЕГО ЭТОТ СКРИПТ НЕ ДЕЛАЕТ. Он не судит замысел, не находит логических ошибок и
не заменяет чтение кода. Он ловит ИЗВЕСТНЫЕ ФОРМЫ уже случившихся здесь бед и
готовит почву: список изменившегося, вопросы к нему и место для вердикта.
Судящую половину делает модель - `/code-review ultra` по ветке, его запускает
оператор. Отчёт заканчивается разделом с готовыми вопросами для неё.

Находки НЕ заводятся в реестр автоматически: у эвристик есть ложные срабатывания,
а реестр, куда сыплется машинный мусор, перестают читать - ровно так умерли
четыре предыдущих списка. Завести задачу - осознанное действие человека.

    python -X utf8 scripts/review.py              # с прошлого ревью
    python -X utf8 scripts/review.py --since HEAD~20
    python -X utf8 scripts/review.py --full       # весь код (шумно)
    python -X utf8 scripts/review.py --no-anchor  # не двигать якорь
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEWS = os.path.join(ROOT, "docs", "reviews")
ANCHOR = os.path.join(REVIEWS, "_anchor.json")

# Проверяемые области. tests/ намеренно не включён: тест, глотающий исключение,
# обычно делает это осознанно.
SCAN_DIRS = ("python_bridge", "scripts", "gui")


class Finding:
    def __init__(self, cls: str, path: str, line: int, text: str) -> None:
        self.cls, self.path, self.line, self.text = cls, path, line, text


# Каждый класс: заголовок, откуда он взялся, и что с ним делать.
CLASSES = {
    "silent-default": (
        "Чтение чужой структуры с безобидным дефолтом",
        "Отсутствующий ключ возвращает 0/False/'' и читается как ИЗМЕРЕННОЕ "
        "значение. Так worst_floating=0.0 в четырёх скриптах прятал столбец, в "
        "котором живёт цена стратегии, а denya_baseline печатал «survived 17/17» "
        "при четырнадцати слитых депозитах.",
        "Либо падать на отсутствии ключа, либо возвращать None и печатать "
        "«не измерено». Дефолт, неотличимый от результата, запрещён."),
    "substring-proc": (
        "Опознание процесса подстрокой",
        "Подстрока находит собственную команду. 13.08 так возникли четыре ложные "
        "картины за день, и одна привела к снятию работающего процесса.",
        "Судить по ЦЕЛОМУ токену argv и исключать своё дерево (задача T-028)."),
    "swallowed": (
        "Глухо проглоченное исключение",
        "except -> pass/continue без следа. Отказ становится тишиной, а тишина в "
        "этом проекте неотличима от работы.",
        "Записать в лог хотя бы одной строкой, либо объяснить в комментарии, "
        "почему здесь тишина уместна."),
    "no-caller": (
        "Прибор без вызывающего",
        "Скрипт, на который никто не ссылается: ни код, ни LAB_MANUAL, ни хук, "
        "ни планировщик. Проверка без вызывающего равна отсутствию проверки - "
        "линтер ASCII пролежал так, пока его правило нарушали дважды.",
        "Либо дать вызывающего (preflight, хук, планировщик, справочник), либо "
        "признать разовым зондом и удалить."),
    "doc-number": (
        "Число из кода, скопированное в документацию",
        "Эталон детерминизма месяц стоял в STATE.md как 673.76, хотя код был "
        "перезакреплён на 677.23. Копия факта - будущая ложь.",
        "Ссылаться на модуль-авторитет, а не переписывать число."),
    "no-progress": (
        "Долгий драйвер без прогресс-вывода",
        "t39_exact_joint жёг ядро 57 часов, напечатав пять строк при старте. "
        "Отличить его от повесившегося можно было только ручным замером.",
        "Печатать «окно N из M» не реже раза в 10 минут (задача T-006)."),
}

# Сужено после первого же прогона (14.08): широкая версия дала три ложных
# срабатывания из трёх - собственный файл состояния и ключ сортировки. Опасен
# не всякий дефолт, а дефолт при чтении ЧУЖОЙ структуры (карточка прогона,
# payload воркера, метрики), где 0 неотличим от измеренного нуля. Приёмник
# теперь обязан выглядеть чужим.
_FOREIGN = (r'(?:payload|card|metrics|m|res|result|data|doc|info|blob|hc|so|'
            r'cycle|row|trial|report|out)')
_RE_SILENT_DEFAULT = re.compile(
    _FOREIGN + r'(?:\[[^\]]+\])*\.get\(\s*["\'][^"\']+["\']\s*,\s*'
    r'(?:0|0\.0|False|""|\'\')\s*\)')
# Тоже сужено: первая версия поймала `for tok in cmdline.split()` (это как раз
# ПРАВИЛЬНЫЙ разбор на токены) и пропустила настоящее `if needle not in cmd`
# двадцатью строками ниже. Ложное срабатывание и пропуск в одном файле.
# ЛЕКАРСТВО - НЕ БОЛЕЗНЬ (T-094, 18.08.2026). Прежняя редакция ловила
# `symbol not in cmd.split()`, то есть РЕКОМЕНДОВАННУЮ таксономией форму -
# сравнение целым токеном, - потому что «in cmd» в ней есть буквально. Из
# восьми находок одного ревью настоящими оказались три; отчёт, где каждая
# вторая ложная, закрывают не читая, а отчёт, который не читают, равен своему
# отсутствию. Отрицательный взгляд на `.split` и есть вся правка.
_RE_SUBSTRING_PROC = re.compile(                                  # review:ok
    r'(?:\b\w+\s+(?:not\s+)?in\s+(?:cmd|cmdline|command_line)\b'   # review:ok
    r'(?!\s*\.\s*split)'                                           # review:ok
    r'|pgrep|CommandLine\s+-match)')                               # review:ok
# Клапан выше не косметика: без него детектор находит СВОЙ СОБСТВЕННЫЙ шаблон -
# строка с 'pgrep' внутри регулярки выглядит для него как опознание подстрокой.
# Поймано первым же прогоном по свежему диффу.
_RE_FOR_LOOP = re.compile(r'\bfor\s+\w+\s+in\b')
_RE_EXCEPT = re.compile(r'^\s*except\b[^:]*:\s*$')
_RE_ONLY_PASS = re.compile(r'^\s*(?:pass|continue)\s*$')
_RE_PROC_HINT = re.compile(r'cmdline|CommandLine|process_iter|/proc/')
# Числа эталона детерминизма - их авторитет один, scripts/verify_engine_determinism.py
_RE_DET_NUMBERS = re.compile(r'\b(?:677\.23|505\.31|1\.3402|673\.76|504\.61|1\.3352)\b')


def _git(args: list[str]) -> str:
    p = subprocess.run(["git"] + args, cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return (p.stdout or "").strip()


def load_anchor() -> dict:
    try:
        with open(ANCHOR, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:                                           # noqa: BLE001
        return {}


def changed_files(since: str | None, full: bool) -> tuple[list[str], str]:
    if full:
        out = []
        for d in SCAN_DIRS:
            for root, _dirs, files in os.walk(os.path.join(ROOT, d)):
                if ".claude" in root or "__pycache__" in root:
                    continue
                out += [os.path.relpath(os.path.join(root, f), ROOT).replace("\\", "/")
                        for f in files if f.endswith((".py", ".ps1"))]
        return sorted(out), "весь код"
    if not since:
        return [], "нечего сравнивать"
    raw = _git(["diff", "--name-only", f"{since}..HEAD"]).splitlines()
    files = [f for f in raw
             if f.endswith((".py", ".ps1")) and f.split("/")[0] in SCAN_DIRS]
    return sorted(files), f"{since}..HEAD"


_RE_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def changed_lines(since: str, rel: str) -> set:
    """Номера строк файла, ТРОНУТЫХ диапазоном. Пусто - файл не менялся построчно.

    ЗАЧЕМ (T-305 x ревью 15.09.2026). Прибор ОБЕЩАЕТ в собственной шапке смотреть по
    диффу - "по диффу одной недели их единицы, и каждое можно осмотреть". Но по диффу
    он выбирал только ФАЙЛЫ, а читал их ЦЕЛИКОМ. Поэтому правка одной строки в старом
    движковом файле тащила в отчёт всю его историю: ревью за 7 дней дало 122 находки,
    из них 96 - легаси `except OSError: pass`, к правкам недели отношения не имеющие.
    Отчёт, который нельзя прочесть, равен своему отсутствию - это написано в шапке
    этого же файла про --full, и ровно в это упёрся обычный режим.
    """
    out = set()
    for ln in _git(["diff", "-U0", f"{since}..HEAD", "--", rel]).splitlines():
        m = _RE_HUNK.match(ln)
        if m:
            start, n = int(m.group(1)), int(m.group(2) or 1)
            out.update(range(start, start + n))
    return out


def scan_file(rel: str, only: set = None) -> list[Finding]:
    """`only` - номера тронутых строк; None означает весь файл (режим --full)."""
    path = os.path.join(ROOT, rel)
    if not os.path.exists(path):
        return []
    try:
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return []
    found: list[Finding] = []
    is_doc_like = rel.endswith(".md")
    # Признак «файл про процессы» берётся у ФАЙЛА, а не у строки: настоящая
    # подстрочная проверка обычно выглядит как `if needle not in cmd:` и слова
    # cmdline в себе не несёт - первый прогон её так и пропустил.
    is_proc_file = bool(_RE_PROC_HINT.search("\n".join(lines)))

    # СТРОКА ДОКУМЕНТАЦИИ - ТОЖЕ НЕ КОД (T-094). Комментарии с `#` тут
    # пропускались и раньше, а докстринги - нет. Между тем именно в них проект
    # ОПИСЫВАЕТ прошлые болезни, и детектор помечал запись о болезни как саму
    # болезнь: `proc_ident.py:367` - рассказ о том, как boot_recovery спрашивал
    # `CommandLine -match`, то есть текст ЛЕКАРСТВА. Состояние ведётся
    # счётчиком тройных кавычек: этого довольно для реального кода и не требует
    # разбора синтаксиса.
    in_doc = False

    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        ticks = line.count('"""') + line.count("'''")
        was_doc = in_doc
        if ticks % 2:
            in_doc = not in_doc
        if was_doc or in_doc:
            continue
        if stripped.startswith("#") or stripped.startswith("//"):
            continue
        # Осознанное исключение. Нужен, потому что описать инцидент про
        # протухшее число невозможно, не назвав это число; без клапана автор
        # текста начнёт обходить проверку, а не пользоваться ею.
        if "review:ok" in line:
            continue
        if _RE_SILENT_DEFAULT.search(line):
            found.append(Finding("silent-default", rel, i, stripped))
        if (is_proc_file and _RE_SUBSTRING_PROC.search(line)
                and not _RE_FOR_LOOP.search(line)):
            found.append(Finding("substring-proc", rel, i, stripped))
        if _RE_EXCEPT.match(line) and i < len(lines) and _RE_ONLY_PASS.match(lines[i]):
            found.append(Finding("swallowed", rel, i, stripped))
        if is_doc_like and _RE_DET_NUMBERS.search(line):
            found.append(Finding("doc-number", rel, i, stripped))
    if only is None:
        return found
    # ДВЕ СТРОКИ, А НЕ ОДНА: находка "глухо проглоченное исключение" отмечается на
    # строке `except`, а сама беда - на следующей (`pass`). Если тронули только её,
    # находка всё равно наша.
    return [f for f in found if f.line in only or (f.line + 1) in only]


def check_docs_for_numbers() -> list[Finding]:
    """Эталон детерминизма, переписанный в документацию. Авторитет один."""
    out: list[Finding] = []
    for rel in ("STATE.md", "LAB_MANUAL.md", "CLAUDE.md", "docs/FINDINGS.md",
                "docs/tasks.yaml"):
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            continue
        for i, line in enumerate(open(path, encoding="utf-8",
                                      errors="replace").read().splitlines(), 1):
            if _RE_DET_NUMBERS.search(line) and "review:ok" not in line:
                out.append(Finding("doc-number", rel, i, line.strip()))
    return out


def check_no_caller(files: list[str]) -> list[Finding]:
    """Скрипт, на который не ссылается ничто, кроме себя самого."""
    out: list[Finding] = []
    for rel in files:
        if not rel.startswith("scripts/") or not rel.endswith(".py"):
            continue
        base = os.path.basename(rel)
        hits = _git(["grep", "-l", "--", base]).splitlines()
        others = [h for h in hits if h != rel]
        if not others:
            out.append(Finding("no-caller", rel, 1,
                               f"{base}: ни одной ссылки вне самого файла"))
    return out


def check_no_progress(files: list[str]) -> list[Finding]:
    """Драйвер, который может идти часами и ничего не печатает по дороге."""
    out: list[Finding] = []
    heavy = ("run_one_trial", "dispatch.run_jobs", "ProcessPoolExecutor",
             "batch_runner")
    for rel in files:
        if not rel.endswith(".py"):
            continue
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            continue
        src = open(path, encoding="utf-8", errors="replace").read()
        if not any(h in src for h in heavy):
            continue
        if "flush=True" in src:
            continue
        # Сужено по вердикту 31.08: из 14 находок 8 были БИБЛИОТЕКАМИ без
        # точки входа (basket_builder, catalog/store, config, engine/costs,
        # search_space...). Класс ловил "большой файл, упоминающий тяжёлые
        # имена", а не драйвер. Драйвер - это то, что ЗАПУСКАЮТ: у него есть
        # __main__ или argparse. Библиотеку без прогресс-вывода чинит её
        # вызывающий, и находка на неё - шум, который приучает пролистывать.
        if "__main__" not in src and "argparse" not in src:
            continue
        out.append(Finding("no-progress", rel, 1,
                           "тяжёлый драйвер без единого flush-вывода"))
    return out


#: T-326 (16.09.2026): вес класса = его место в CLASSES, а это порядок цены,
#: уже заплаченной проектом (silent-default стоил больше всех). Отчёт с 63 и 122
#: находками подряд «читать нельзя ни одной» (журнал 15.09) - по README этого же
#: каталога такой отчёт закрывают, и контур умирает. Поэтому подробно печатаются
#: только TOP находок по весу; счёт по классам остаётся полным.
WEIGHT = {cls: i for i, cls in enumerate(CLASSES)}
DEFAULT_TOP = 10


def write_report(findings: list[Finding], files: list[str], scope: str,
                 since: str | None, path: str, top: int = DEFAULT_TOP) -> str:
    today = dt.date.today()
    ranked = sorted(findings, key=lambda f: (WEIGHT.get(f.cls, 99), f.path, f.line))
    shown = set(id(f) for f in (ranked[:top] if top and top > 0 else ranked))
    by_class: dict[str, list[Finding]] = {}
    for f in findings:
        by_class.setdefault(f.cls, []).append(f)

    w: list[str] = []
    w.append(f"# Ревью {today:%d.%m.%Y}")
    w.append("")
    w.append(f"Область: **{scope}**. Файлов в области: {len(files)}. "
             f"Находок: {len(findings)}.")
    w.append("")
    if top and top > 0 and len(findings) > top:
        w.append(f"Подробно показаны {top} из {len(findings)} по весу класса (T-326): "
                 "остальные только сосчитаны. Полный список: `--top 0`. Отчёт, "
                 "который не читают, равен отсутствующему.")
        w.append("")
    w.append("Это МЕХАНИЧЕСКАЯ половина ревью: она ловит известные формы уже "
             "случившихся здесь бед и НЕ судит замысел. Судящую половину делает "
             "модель - раздел «Вопросы к модели» в конце.")
    w.append("")
    if since:
        w.append("```")
        w.append(_git(["log", "--oneline", f"{since}..HEAD"]) or "(коммитов нет)")
        w.append("```")
        w.append("")

    if not findings:
        w.append("## Механических находок нет")
        w.append("")
        w.append("Это не «код в порядке» — это «известных форм не найдено».")
        w.append("")
    for cls, items in sorted(by_class.items(),
                             key=lambda kv: (WEIGHT.get(kv[0], 99), -len(kv[1]))):
        title, why, what = CLASSES[cls]
        w.append(f"## {title} — {len(items)}")
        w.append("")
        w.append(f"**Откуда класс.** {why}")
        w.append("")
        w.append(f"**Что делать.** {what}")
        w.append("")
        listed = [f for f in items if id(f) in shown][:40]
        for f in listed:
            w.append(f"- `{f.path}:{f.line}` — `{f.text[:110]}`")
        if len(items) > len(listed):
            w.append(f"- ... и ещё {len(items) - len(listed)} (сосчитаны, не показаны)")
        w.append("")

    w.append("## Вопросы к модели (механика на них не отвечает)")
    w.append("")
    w.append("Запустить судящую половину: `/code-review ultra` по ветке — это "
             "многоагентное облачное ревью, его запускает оператор.")
    w.append("")
    w.append("По изменившемуся спросить именно это:")
    w.append("")
    w.append("1. **Есть ли число, которое могло появиться только если изменённый "
             "путь сработал?** Прогон, вернувший копию базы, — провал, а не "
             "результат (пилот Т76: 16 прогонов, каждое плечо молча совпало с базой).")
    w.append("2. **Что здесь предполагается про брокера?** Любое «такое не "
             "отклонят» обязано быть либо смоделировано, либо помечено UNVERIFIED "
             "в ENGINE_PARITY.md. «Микроскопично» пометкой не считается.")
    w.append("3. **Новая проверка получила вызывающего?** preflight, хук, "
             "планировщик или справочник — иначе её нет.")
    w.append("4. **Ручная работа стала кодом?** Всё, что делалось руками в этой "
             "работе, должно быть либо в скрипте, либо в реестре как задача.")
    w.append("5. **Вывод, оплаченный машинным временем, лёг в docs/FINDINGS.md?** "
             "Особенно отрицательный — его теряют первым.")
    w.append("")
    w.append("## Вердикт")
    w.append("")
    w.append("_Заполняется человеком или сессией. Находки заводятся в "
             "docs/tasks.yaml вручную: реестр, куда сыплется машинный мусор, "
             "перестают читать._")
    w.append("")

    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Отчёт с УЖЕ ЗАПОЛНЕННЫМ вердиктом не затирается. Два прогона в один день
    # это норма (посмотреть - починить - посмотреть снова), и молча стереть
    # написанное человеком значит повторить ровно тот класс, который этот же
    # скрипт ищет: тихую потерю чужой работы.
    if os.path.exists(path):
        old = open(path, encoding="utf-8", errors="replace").read()
        # ВТОРАЯ ПРИЧИНА НЕ ЗАТИРАТЬ, найдена на себе 31.08 и стоившая 132
        # находок. Прежняя защита спрашивала только «заполнен ли вердикт
        # человеком», и в моём случае ответ был «нет»: отчёт был свежий,
        # машинный, никем ещё не читанный. Но ПЕРВЫЙ прогон СДВИНУЛ ЯКОРЬ на
        # HEAD, поэтому второй прогон в тот же день честно нашёл ноль файлов
        # и ноль находок - и полный отчёт заменился пустым. Ни одна из двух
        # половин не была ошибкой сама по себе; убийственным было их
        # сочетание. Это тот же механизм, что весь день сегодня: устойчивый
        # ЯРЛЫК (имя файла по дате) принят за устойчивый ОБЪЕКТ.
        # Правило простое и без исключений: отчёт НИКОГДА не худеет молча.
        m = re.search(r"Находок:\s*(\d+)", old)
        old_n = int(m.group(1)) if m else 0
        if old_n > len(findings):
            n = 2
            while os.path.exists(f"{path[:-3]}.{n}.md"):
                n += 1
            path = f"{path[:-3]}.{n}.md"
            print(f"в прежнем отчёте находок больше ({old_n} против "
                  f"{len(findings)}) - пишу рядом, не затираю: "
                  f"{os.path.basename(path)}")
        elif "_Заполняется человеком" not in old:
            n = 2
            while os.path.exists(f"{path[:-3]}.{n}.md"):
                n += 1
            path = f"{path[:-3]}.{n}.md"
            print(f"вердикт в прежнем отчёте заполнен - пишу рядом: "
                  f"{os.path.basename(path)}")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(w))
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", help="ref для сравнения (по умолчанию якорь)")
    ap.add_argument("--full", action="store_true", help="весь код (шумно, это аудит)")
    ap.add_argument("--no-anchor", action="store_true", help="не двигать якорь")
    ap.add_argument("--top", type=int, default=DEFAULT_TOP,
                    help=f"сколько находок печатать подробно, по весу класса "
                         f"(по умолчанию {DEFAULT_TOP}; 0 = все)")
    args = ap.parse_args(argv)

    anchor = load_anchor()
    since = args.since or anchor.get("commit")
    if not since and not args.full:
        since = _git(["rev-list", "--max-parents=0", "HEAD"]).splitlines()[-1:] or None
        since = since[0] if since else None
        print("якоря нет - беру всю историю; следующий раз пойдёт от сегодняшнего")

    files, scope = changed_files(since, args.full)
    if args.full:
        print("ВНИМАНИЕ: --full это АУДИТ, а не ревью. На всём коде эти проверки")
        print("дают сотни совпадений (замерено: 203/25/114 на 318 файлов), и такой")
        print("отчёт не читают. Для ревью нужен дифф.")

    findings: list[Finding] = []
    for rel in files:
        findings += scan_file(rel, None if args.full else changed_lines(since, rel))
    findings += check_no_caller(files)
    findings += check_no_progress(files)
    findings += check_docs_for_numbers()

    head = _git(["rev-parse", "--short", "HEAD"])
    path = os.path.join(REVIEWS, f"{dt.date.today():%Y-%m-%d}.md")
    path = write_report(findings, files, scope, since if not args.full else None, path,
                        top=0 if args.full else args.top)

    print(f"область: {scope}, файлов {len(files)}, находок {len(findings)}")
    by: dict[str, int] = {}
    for f in findings:
        by[f.cls] = by.get(f.cls, 0) + 1
    for cls, n in sorted(by.items(), key=lambda kv: -kv[1]):
        print(f"  {CLASSES[cls][0]}: {n}")
    print(f"отчёт: {os.path.relpath(path, ROOT)}")

    if not args.no_anchor and not args.full:
        os.makedirs(REVIEWS, exist_ok=True)
        with open(ANCHOR, "w", encoding="utf-8") as fh:
            json.dump({"commit": head, "date": f"{dt.date.today():%Y-%m-%d}"},
                      fh, ensure_ascii=False, indent=1)
        print(f"якорь сдвинут на {head}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
