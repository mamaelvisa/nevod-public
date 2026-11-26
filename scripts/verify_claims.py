#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Сверка утверждений с артефактами: «сделано» без улики не проходит.

ЗАЧЕМ. За сутки 14-15.08 три сводки о состоянии проекта содержали факт, который
не выдержал проверки диском: задача, объявленная открытой, была закрыта накануне;
дефект, названный «прибор не работает», оказался «прибор отдаёт не туда»; и мой
собственный отчёт сообщил оператору о терминале, которого сутки как не было. Все
три поймал не спор и не второе мнение, а один и тот же приём: пойти и посмотреть.
Приём дешёвый, повторяемый и потому обязан быть кодом.

ЧЕСТНАЯ ГРАНИЦА, и она здесь главное. Разобрать произвольную русскую прозу на
утверждения регулярками нельзя - выйдет мусор, который перестанут читать. Поэтому
скрипт проверяет ФОРМЫ, а не смысл: pid, идентификатор задачи, хеш коммита, путь
к файлу, ссылку вида файл:строка, имя задачи планировщика. Ровно те формы, в
которых ошибки и случились. Всё остальное он не трогает и ЧЕСТНО СЧИТАЕТ: строка
«проверяемых 9, вне проверки 23» - такой же результат, как сами находки, потому
что она говорит, какой доле текста верить нельзя.

И он НЕ РЕШАЕТ, что утверждалось. «pid 14556 стоит» и «pid 14556 снят» для него
одно и то же место; он ставит рядом ФАКТ («процесса нет») и оставляет сличение
человеку. Попытка угадать полярность фразы вернула бы сюда ровно ту ненадёжность,
ради устранения которой всё и затевалось.

    python -X utf8 scripts/verify_claims.py                 # сообщение HEAD
    python -X utf8 scripts/verify_claims.py --commit abc123
    python -X utf8 scripts/verify_claims.py --file отчёт.md
    echo "текст" | python -X utf8 scripts/verify_claims.py --stdin

Код возврата 1, если хоть одна ссылка НЕ РАЗРЕШИЛАСЬ: нет такого файла, задачи,
коммита, или строка за концом файла. Это те случаи, где ошибка однозначна.
Живость процессов и статусы задач - только доклад, они меняются сами.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

OK, BAD, INFO = "OK", "СБОЙ", "факт"

# Формы, в которых ошибки реально случались. Порядок важен: file:line ловится
# раньше голого пути, иначе путь съест ссылку и потеряет номер строки.
_RE_FILELINE = re.compile(
    r'(?<![\w/])((?:[\w./-]+/)?[\w.-]+\.(?:py|ps1|md|json|yaml|mqh|mq5)):(\d+)\b')
# ДВОЕТОЧИЕ ПОСЛЕ ПУТИ РАЗРЕШЕНО, ЕСЛИ ЗА НИМ НЕ ЦИФРА (T-116, 21.08.2026).
# Здесь стоял хвост `(?![\w:])`, запрещавший двоеточие вообще. Он берёг форму
# file.py:42 от кражи - но у формы file.py: (двоеточие без номера, обычная
# пунктуация в прозе) полное совпадение отвергалось, регулярка ОТСТУПАЛА и
# брала путь БЕЗ расширения. Живой пример 20.08: «tests/test_live_depth_
# cutoff.py:» давало красное «путь tests/test_live_depth_cutoff НЕ
# СУЩЕСТВУЕТ» при существующем файле.
# Цена не в самой ошибке, а в износе сигнала: пост-коммитная сверка ничего не
# блокирует, и вся её ценность в том, что красная строка значит красное.
_RE_PATH = re.compile(
    r'(?<![\w:/-])((?:docs|scripts|python_bridge|run_catalog|logs|tests|knowledge|gui)'
    r'/[\w./-]+|(?:STATE|LAB_MANUAL|CLAUDE|ENGINE_PARITY|CORE_LOG|ROADMAP|'
    r'TESTER_CONCEPT|PLAN_CORE)\.md)(?![\w])(?!:\d)(?!\.\w)')
_RE_TASK = re.compile(r'\b([TD]-\d{3})\b')
# Терминал в этом проекте привычно зовут голым номером («терминал 14556»), и
# именно в такой форме прошла ошибка 15.08. Расширять до любого пятизначного
# числа нельзя - оно поймает даты, размеры и счётчики; поэтому только за словом
# «терминал/terminal», плюс обычная форма с pid.
_RE_PID = re.compile(
    r'\b(?:pid|PID|ПИД)\s+(\d{2,7})\b|\b(?:терминал\w*|terminal\d*)\s+(\d{3,7})\b')
_RE_COMMIT = re.compile(r'(?<![\w])([0-9a-f]{7,40})(?![\w])')
_RE_TASKNAME = re.compile(r'\b(Nevod[A-Za-z]+)\b')


# УНЕСЁННОЕ ВСКОЛЬЗЬ. Обратная сторона сверки утверждений: не «сказал и не
# доказал», а «заметил и не проверил». Наблюдение оператора 15.08: аномалия,
# упомянутая мимоходом, через время оказывается серьёзным дефектом.
#
# История проекта это подтверждает, и с одной общей чертой - КАЖДАЯ из них в
# момент обнаружения выглядела дёшево отмахиваемой:
#   worst_floating=0.0      читалось как «просадки не было» - прятало столбец,
#                           в котором живёт цена стратегии;
#   «survived 17/17»        читалось как хорошая новость - на деле 14 из 17
#                           слили депозит за недели;
#   stops_level=0 у EURUSD  читалось как «у брокера нет ограничений» - на GBPJPY
#                           оказалось реальным отказом, отравившим месяц сверок;
#   эталон 673.76 в доках   читался как число - врал месяц.
# Ни одна не требовала исследования: каждая была в одном grep от разгадки.
#
# Проверка простая: слово-маркер незакрытого наблюдения обязано соседствовать с
# идентификатором задачи. Заметил и завёл - хорошо. Заметил и оставил в прозе -
# именно этот случай и разбирается потом неделями.
_HEDGE = (
    "не разобрано", "не разобрался", "не выяснено", "не выяснил", "непонятно",
    "неясно", "странно", "странная", "странный", "почему-то", "мимоходом",
    "подозрительно", "любопытно", "не проверял", "не проверено", "не проверена",
    "озадачивает", "загадка", "на всякий случай", "смущает", "настораживает",
    "unclear", "unexplained", "not investigated", "for some reason",
    "suspicious", "odd that", "strange that", "did not check", "unverified why",
)
_RE_HEDGE = re.compile("|".join(re.escape(w) for w in _HEDGE), re.IGNORECASE)


class Claim:
    def __init__(self, kind: str, text: str, verdict: str, note: str) -> None:
        self.kind, self.text, self.verdict, self.note = kind, text, verdict, note


def _git(args: list[str]) -> tuple[int, str]:
    p = subprocess.run(["git"] + args, cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "").strip()


def _resolve_bare(name: str) -> tuple[str | None, str]:
    """Голое имя файла -> путь, если он в репозитории ОДИН.

    Ссылка вида `symbol_spec.py:259` по сути верна, но непроверяема и, в
    репозитории с сотнями файлов .py, ещё и неоднозначна для человека. Ищем:
    единственное совпадение - разрешаем и говорим, где; несколько - это отдельная
    беда, ссылка не указывает ни на что конкретное.
    """
    code, out = _git(["ls-files", f"*/{name}", name])
    hits = [h for h in out.splitlines() if os.path.basename(h) == name]
    if len(hits) == 1:
        return hits[0], f"разрешено как {hits[0]}"
    if len(hits) > 1:
        return None, f"НЕОДНОЗНАЧНО: таких файлов {len(hits)} ({', '.join(hits[:3])}...)"
    return None, "файла нет"


# ИГНОРИРУЕМАЯ УЛИКА ЖИВЁТ ТОЛЬКО В ОСНОВНОМ ДЕРЕВЕ (T-109, посажено 21.08.2026
# с ветки claude/confident-grothendieck-488195, где пролежало с 16.08).
# run_catalog/ и logs/ под .gitignore, поэтому в git worktree их нет физически -
# а харнесс этого репозитория worktree создаёт сам. Проверка резолвила путь
# относительно ТЕКУЩЕГО дерева и объявляла шесть живых ссылок FINDINGS
# несуществующими; pre-commit вставал, причина была нечинимой изнутри worktree,
# и единственным выходом оставался --no-verify. Это ровно ложные ворота: человек
# не вызывал беду и не может её починить.
# Поэтому: не нашли здесь - спрашиваем основное дерево и говорим, что нашли
# ИМЕННО ТАМ. Проверка от этого не слабеет: улика либо есть на диске, либо нет.
#
# Кэш КЛЮЧУЕТСЯ ПО ROOT: ответ выведен из ROOT дважды (_git ходит с cwd=ROOT, и
# кандидат отвергается сравнением с ROOT), а одна глобаль отдавала бы процессу,
# сменившему ROOT, ответ ПЕРВОГО дерева - то есть резолвила бы пути в чужом
# репозитории, докладывая "улика на месте". Демонов на этой машине три.
_MAIN_TREE_CACHE: dict = {}


def main_worktree():
    """Основное дерево репозитория. None, если мы сами в нём (или git молчит).

    В worktree `--git-common-dir` даёт АБСОЛЮТНЫЙ путь к главному .git, в
    основном дереве - относительный ".git"; отсюда и различение.
    """
    key = os.path.normcase(os.path.abspath(ROOT))
    if key in _MAIN_TREE_CACHE:
        return _MAIN_TREE_CACHE[key]
    val = None
    code, out = _git(["rev-parse", "--git-common-dir"])
    if code == 0 and out:
        common = out if os.path.isabs(out) else os.path.join(ROOT, out)
        cand = os.path.dirname(os.path.abspath(common))
        if os.path.isdir(cand) and os.path.normcase(cand) != os.path.normcase(ROOT):
            val = cand
    _MAIN_TREE_CACHE[key] = val
    return val


def resolve_in_tree(rel: str):
    """-> (абсолютный путь или None, найден_ли_в_ОСНОВНОМ_дереве)."""
    here = os.path.join(ROOT, rel)
    if os.path.exists(here):
        return here, False
    main = main_worktree()
    if main:
        there = os.path.join(main, rel)
        if os.path.exists(there):
            return there, True
    return None, False


_ELSEWHERE = " (в основном дереве: под .gitignore, в worktree его нет)"


def check_fileline(path: str, line: str) -> Claim:
    full, elsewhere = resolve_in_tree(path)
    if full is None and "/" not in path:
        resolved, note = _resolve_bare(path)
        if resolved is None:
            return Claim("файл:строка", f"{path}:{line}", BAD, note)
        path = resolved
        full, elsewhere = resolve_in_tree(resolved)
    if full is None:
        return Claim("файл:строка", f"{path}:{line}", BAD, "файла нет")
    try:
        n = sum(1 for _ in open(full, encoding="utf-8", errors="replace"))
    except OSError as exc:
        return Claim("файл:строка", f"{path}:{line}", BAD, f"не прочитан: {exc}")
    if int(line) > n:
        return Claim("файл:строка", f"{path}:{line}", BAD,
                     f"в файле всего {n} строк - ссылка за концом")
    return Claim("файл:строка", f"{path}:{line}", OK,
                 f"файл есть, строк {n}" + (_ELSEWHERE if elsewhere else ""))


def check_path(path: str) -> Claim:
    full, elsewhere = resolve_in_tree(path)
    if full is None:
        return Claim("путь", path, BAD, "НЕ СУЩЕСТВУЕТ")
    tail = _ELSEWHERE if elsewhere else ""
    if os.path.isdir(full):
        return Claim("путь", path, OK, "каталог существует" + tail)
    kb = os.path.getsize(full) / 1024
    return Claim("путь", path, OK, f"файл есть, {kb:.1f} КБ" + tail)


_REGISTRY: dict = {}
_REGISTRY_TRIES = 6           # reads of docs/tasks.yaml before it is declared unreadable (a writer may be in the middle of its write)
_REGISTRY_PAUSE = 0.5         # seconds between those reads


def _registry() -> dict:
    """{id: задача} реестра, разобранный ОДИН раз на процесс (T-326, 27.09).

    Каждая ссылка на задачу разбирала весь docs/tasks.yaml заново: профиль 27.09 -
    89 ссылок в FINDINGS, 89 разборов по 3.3 с, 294 с из 310 всей проверки, и это
    три лишние минуты на КАЖДОМ коммите, трогающем FINDINGS. Ключ кэша - время
    изменения и размер файла: правка реестра в том же процессе перечитывается.
    Первое вхождение id побеждает, как и в прежнем переборе по порядку."""
    path = os.path.join(ROOT, "docs", "tasks.yaml")
    import yaml
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    why = "пуст"
    for attempt in range(_REGISTRY_TRIES):
        st = os.stat(path)
        key = (st.st_mtime_ns, st.st_size)
        if key in _REGISTRY:
            return _REGISTRY[key]
        try:
            with open(path, encoding="utf-8") as fh:
                doc = yaml.load(fh, Loader=loader)
        except yaml.YAMLError as exc:
            doc, why = None, "не разобран (%s)" % type(exc).__name__
        if isinstance(doc, dict) and doc.get("tasks"):
            reg = {}
            for t in doc["tasks"]:
                if isinstance(t, dict) and t.get("id") not in reg:
                    reg[t.get("id")] = t
            _REGISTRY.clear()
            _REGISTRY[key] = reg
            return reg
        # ПИСАТЕЛЬ В РАЗГАРЕ ЗАПИСИ: файл, записанный на месте, на миллисекунды пуст, и разбор отдаёт None
        # ('NoneType' object has no attribute 'get', 04.10 21:17: шесть ложных "реестр не прочитан" в алертах
        # сторожа). Спросить ещё раз, а не объявлять реестр нечитаемым с первой пустоты.
        time.sleep(_REGISTRY_PAUSE)
    raise ValueError("docs/tasks.yaml %s после %d попыток чтения (идёт запись реестра?)" % (why, _REGISTRY_TRIES))


def check_task(tid: str) -> Claim:
    try:
        reg = _registry()
    except Exception as exc:                                    # noqa: BLE001
        return Claim("задача", tid, BAD, f"реестр не прочитан: {exc}")
    t = reg.get(tid)
    if t is not None:
        return Claim("задача", tid, INFO,
                     f"в реестре, статус «{t.get('status')}», "
                     f"приоритет {t.get('prio', '?')}")
    return Claim("задача", tid, BAD, "В РЕЕСТРЕ НЕТ такой задачи")


def check_pid(pid: str) -> Claim:
    try:
        import psutil
        p = psutil.Process(int(pid))
        cmd = " ".join(p.cmdline() or [])[:70]
        return Claim("процесс", f"pid {pid}", INFO, f"ЖИВ: {cmd}")
    except Exception:                                           # noqa: BLE001
        return Claim("процесс", f"pid {pid}", INFO, "процесса НЕТ")


def check_commit(h: str) -> Claim | None:
    code, out = _git(["cat-file", "-t", h])
    if code != 0 or out != "commit":
        return None          # не хеш, а случайное шестнадцатеричное слово
    _, subj = _git(["log", "-1", "--format=%h %s", h])
    return Claim("коммит", h, OK, subj[:80])


def check_taskname(name: str) -> Claim | None:
    if not name.startswith("Nevod") or len(name) < 8:
        return None
    p = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"$t = Get-ScheduledTask -TaskName '{name}' -ErrorAction SilentlyContinue; "
         f"if ($t) {{ $t.State }} else {{ 'НЕТ' }}"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    state = (p.stdout or "").strip()
    if not state or state == "НЕТ":
        return Claim("задача планировщика", name, BAD, "НЕ ЗАРЕГИСТРИРОВАНА")
    return Claim("задача планировщика", name, INFO, f"состояние {state}")


def _excused_spans(text: str) -> list[tuple[int, int]]:
    """Строки с клапаном `review:ok` - их ссылки не проверяются.

    Тот же маркер, что у scripts/review.py, сознательно: один клапан на оба
    прибора, чтобы человеку было что помнить.

    Зачем клапану ПУТИ, а не только слова-маркеры (T-053, 15.08.2026).
    run_catalog/ лежит под .gitignore и чистится по расписанию, поэтому любая
    ссылка на него из документа СКОРОПОРТЯЩАЯСЯ: пять ссылок в FINDINGS уже
    умерли. Числа при этом живы - они выписаны в текст рядом, - и вывод
    остался верным; исчезла только возможность его перепроверить.

    Убрать путь из текста было бы хуже всего: тогда неизвестно даже, ГДЕ
    лежала улика. Поэтому путь остаётся, а рядом ставится клапан и слово
    «УЛИКА УТРАЧЕНА» - человек видит и ссылку, и её состояние, а прибор не
    кричит о том, что уже объявлено вслух.

    Цена честная и её надо знать: клапаном можно заглушить и НАСТОЯЩУЮ битую
    ссылку. Это осознанное человеческое действие, видимое в дифе, - ровно как
    в review.py.
    """
    spans, pos = [], 0
    for line in text.splitlines(keepends=True):
        if "review:ok" in line:
            spans.append((pos, pos + len(line)))
        pos += len(line)
    return spans


def collect(text: str) -> tuple[list[Claim], int]:
    claims: list[Claim] = []
    seen: set[tuple[str, str]] = set()
    consumed: list[tuple[int, int]] = list(_excused_spans(text))

    def add(c: Claim | None) -> None:
        if c is None:
            return
        key = (c.kind, c.text)
        if key not in seen:
            seen.add(key)
            claims.append(c)

    for m in _RE_FILELINE.finditer(text):
        if any(a <= m.start() < b for a, b in consumed):
            continue
        consumed.append(m.span())
        add(check_fileline(m.group(1), m.group(2)))
    for m in _RE_PATH.finditer(text):
        if any(a <= m.start() < b for a, b in consumed):
            continue
        add(check_path(m.group(1)))
    for m in _RE_TASK.finditer(text):
        add(check_task(m.group(1)))
    for m in _RE_PID.finditer(text):
        add(check_pid(m.group(1) or m.group(2)))
    for m in _RE_COMMIT.finditer(text):
        add(check_commit(m.group(1)))
    for m in _RE_TASKNAME.finditer(text):
        add(check_taskname(m.group(1)))

    # Сколько текста осталось вне проверки: непустые строки, в которых не нашлось
    # ни одной распознаваемой формы. Это НЕ погрешность, это область доверия.
    unchecked = 0
    forms = (_RE_FILELINE, _RE_PATH, _RE_TASK, _RE_PID, _RE_COMMIT, _RE_TASKNAME)
    for line in text.splitlines():
        if line.strip() and not any(r.search(line) for r in forms):
            unchecked += 1
    return claims, unchecked


def dangling_observations(text: str) -> list[tuple[int, str]]:
    """Слова-маркеры незакрытого наблюдения БЕЗ идентификатора задачи рядом.

    «Рядом» - тот же абзац: наблюдение и его учёт пишут вместе, а не через
    страницу. Если задача названа, наблюдение закрыто как работа, и претензий
    нет; если нет - оно осталось в прозе и через неделю его будут разбирать
    заново, уже как дефект.
    """
    paras, cur = [], []
    for line in text.splitlines():
        if line.strip():
            cur.append(line)
        elif cur:
            paras.append(cur)
            cur = []
    if cur:
        paras.append(cur)

    out: list[tuple[int, str]] = []
    lineno, idx = 0, 0
    for para in paras:
        joined = "\n".join(para)
        has_task = bool(_RE_TASK.search(joined))
        for i, line in enumerate(para):
            # Клапан общий с scripts/review.py - один маркер на оба прибора,
            # чтобы человеку было что помнить. Нужен, потому что говорить О
            # слове-маркере приходится (эта функция и её коммит - первый
            # пример: фраза «правило „будь подозрителен“» содержит маркер, но
            # ничего не отмечает).
            if "review:ok" in line:
                continue
            m = _RE_HEDGE.search(line)
            if m and not has_task:
                # номер строки в исходном тексте
                n = text[:text.index(line, idx)].count("\n") + 1 if line in text[idx:] else 0
                out.append((n, line.strip()))
        idx += len(joined)
        lineno += len(para)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--commit", default="HEAD", help="какой коммит сверять")
    ap.add_argument("--file", help="сверить текст из файла")
    ap.add_argument("--stdin", action="store_true", help="сверить текст со stdin")
    ap.add_argument("--quiet", action="store_true", help="печатать только сбои")
    args = ap.parse_args(argv)

    if args.stdin:
        text, src = sys.stdin.read(), "stdin"
    elif args.file:
        text = open(args.file, encoding="utf-8", errors="replace").read()
        src = args.file
    else:
        code, text = _git(["log", "-1", "--format=%B", args.commit])
        if code != 0:
            print(f"нет такого коммита: {args.commit}", file=sys.stderr)
            return 2
        _, h = _git(["log", "-1", "--format=%h", args.commit])
        src = f"коммит {h}"

    claims, unchecked = collect(text)
    bad = [c for c in claims if c.verdict == BAD]

    print("=" * 72)
    print(f"СВЕРКА УТВЕРЖДЕНИЙ — {src}")
    print("=" * 72)
    for c in claims:
        if args.quiet and c.verdict != BAD:
            continue
        mark = {OK: "OK  ", BAD: "СБОЙ", INFO: "факт"}[c.verdict]
        print(f"[{mark}] {c.kind:20s} {c.text:42s} {c.note}")

    dangling = dangling_observations(text)
    if dangling:
        print("-" * 72)
        print("ЗАМЕЧЕНО И НЕ ЗАКРЫТО — наблюдение без задачи рядом:")
        for n, line in dangling:
            print(f"  строка {n}: {line[:100]}")
        print("  Каждая аномалия, стоившая этому проекту дней, в момент")
        print("  обнаружения выглядела дёшево отмахиваемой и была в одном grep")
        print("  от разгадки. Либо проверить сейчас, либо завести задачу.")

    print("-" * 72)
    print(f"проверяемых ссылок: {len(claims)}, из них не разрешились: {len(bad)}")
    print(f"незакрытых наблюдений: {len(dangling)}")
    print(f"строк вне проверки: {unchecked} — про них скрипт не знает ничего, "
          f"и это область, где верить приходится на слово")
    if bad:
        print("\nНе разрешилось (однозначная ошибка, а не мнение):")
        for c in bad:
            print(f"  {c.kind}: {c.text} — {c.note}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
