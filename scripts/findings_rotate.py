#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Разгрузка docs/FINDINGS.md: старый вывод уезжает в архив, ссылка остаётся.

ЗАЧЕМ. У реестра задач такое лекарство есть с 15.08 (scripts/tasks_compact.py),
у FINDINGS не было ничего: preflight на переполнении печатал общую фразу
«разнести файл», то есть предлагал человеку изобрести операцию заново в тот
момент, когда коммит уже заблокирован. 16.08 файл подошёл к потолку 120 КБ
вплотную - 122773 байта при 122880, свободно 107 байт, - и ОДНОЙ строки нового
вывода хватало, чтобы остановить любой коммит, ТРОГАЮЩИЙ этот файл. То есть
дописать вывод стало нельзя ровно тем действием, ради которого файл существует.

Потолок при этом НЕ поднимается, и причина та же, что записана в шапке
docs/tasks.yaml: 120 КБ - это прокси, а беда не в байтах. FINDINGS читают ЦЕЛИКОМ
и ПЕРЕД опытом; растущий файл перестают читать, и тогда он не защищает ни от
чего - ровно так STATE.md дорос до 362 КБ и похоронил собственный индекс.

ЧТО ИМЕННО ПЕРЕНОСИТСЯ - решает человек, а не эвристика, и это осознанно.
У задачи есть `status: done`, у вывода такого поля нет и быть не может: вывод не
закрывается, он устаревает или перестаёт менять решения. Угадать это регуляркой
нельзя, а угаданная неверно ротация выносит из поля зрения ровно то, ради чего
файл читают. Поэтому: `--list` показывает разделы и вес, человек называет раздел
`--section`, либо ставит в разделе клапан `<!-- archive:ok -->` и зовёт
`--marked`. Тот же клапанный идиом, что `review:ok` и `ascii:ok`.

КОНТРАКТ, тот же что у state_rotate и tasks_compact: НИ ОДНОГО БАЙТА НЕ ТЕРЯЕТСЯ.
Здесь он на шаг строже - архив не только пишется первым, но и ПЕРЕЧИТЫВАЕТСЯ с
диска, и перенесённый текст сверяется побайтно; FINDINGS.md правится только после
того, как сверка сошлась. Заголовок раздела остаётся в FINDINGS всегда: в этом
файле заголовок и есть вывод («КРИВЫЕ НИКТО НЕ ОТКЛЮЧАЛ РАДИ МЕСТА - ЭТО БЫЛА
ПОТЕРЯ»), поэтому корешок сохраняет и сам вывод, и путь к его разбору.

    python -X utf8 scripts/findings_rotate.py                       # что есть и сколько весит
    python -X utf8 scripts/findings_rotate.py --section "LEDGER"    # сухой прогон
    python -X utf8 scripts/findings_rotate.py --section "LEDGER" --apply
    python -X utf8 scripts/findings_rotate.py --verify              # улика на месте и не менялась

Файл читается и пишется в ДВОИЧНОМ режиме, и это не педантизм: docs/FINDINGS.md
лежит с CRLF, а потолок считает os.path.getsize. Текстовый перезапись-цикл молча
сменил бы все 1348 концов строк и сдвинул размер файла на 1348 байт - при запасе
в 107 байт такая «починка» сама по себе и есть авария.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINDINGS_REL = "docs/FINDINGS.md"
FINDINGS = os.path.join(ROOT, "docs", "FINDINGS.md")
ARCHIVE_DIR_REL = "docs/findings_archive"

# Клапан: раздел, помеченный им, забирается режимом --marked.
MARK = "<!-- archive:ok -->"

# Раздел, который читают ПЕРЕД опытом и правят каждый день. Потолок теперь
# считается ЕГО записями, а не байтами файла (решение оператора 23.08): байт -
# прокси, и он срабатывал на коммите, заставляя резать формулировки в момент
# работы. Настоящая беда - нечитаемость, а от неё защищает дайджест (одна
# строка на вывод в старте сессии) плюс порог на ЧИСЛО свежих записей.
FRESH_HEADING_KEY = "СВЕЖИЕ ВЫВОДЫ"
# Типовая находка - около 2 КБ; 14 свежих это ~28 КБ, читается за один взгляд.
# Превышение - не авария, а сигнал «пора консолидировать старейшие в
# тематический раздел». Держится тестом (жёстко) и печатается в старте сессии
# (мягко, каждый день).
FRESH_CAP = 14
# Дальний предохранитель по БАЙТАМ: не защита от переполнения на каждый день
# (для этого счётчик), а гарантия, что один разросшийся вывод не сделает файл
# нечитаемым/незаписываемым. Свободного места у настоящего потолка (120 КБ).
# 03.10.2026: ненадолго стоял 2 (мост по слову оператора: корешки заняли 63% файла,
# запас над 4 КБ сжался до 340 байт); возвращён на 4 тем же днём, когда слияние
# корешков по дням (T-538, scripts/findings_stub_merge.py) освободило 26.8 КБ.
HARD_MIN_FREE_KB = 4

# Корешок в FINDINGS и обрамление блока в архиве. Оба машиночитаемы, потому что
# --verify обязан находить перенесённый текст ТОЧНО, а не «где-то в файле»: T-053
# показал, чем кончается ссылка вида «файл плюс грепай» - улика умирает молча.
_RE_STUB = re.compile(
    r"<!-- findings-stub id=(?P<id>[\w-]+) to=(?P<to>\S+) "
    r"sha1=(?P<sha1>[0-9a-f]{40}) bytes=(?P<bytes>\d+) -->")


# Archive ids that --verify reports but does not fail on. The archive is edited only by this tool, and what to do with
# a broken block is the owner's call, not the checker's; an id sits here only while that decision is pending.
ARCHIVE_ALLOWLIST = frozenset({
    "f-03694c1d",   # owner decision pending, T-503 item 6 (2026-08.md lines 295 and 445: the same block twice)
})

_RE_ARCH_OPEN = re.compile(
    rb"<!-- findings-archive id=(?P<id>[\w-]+) sha1=(?P<sha1>[0-9a-f]{40}) bytes=(?P<bytes>\d+)[^>]*-->\r?\n")


def _open_marker(fid: str, sha1: str, size: int, moved: str) -> str:
    return (f"<!-- findings-archive id={fid} sha1={sha1} bytes={size} "
            f"from={FINDINGS_REL} moved={moved} -->")


def _close_marker(fid: str) -> str:
    return f"<!-- /findings-archive id={fid} -->"


def _read(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def _write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def _newline(data: bytes) -> bytes:
    """Стиль перевода строки САМОГО файла, а не платформы."""
    return b"\r\n" if b"\r\n" in data else b"\n"


# ------------------------------------------------------------- разбор ------
class Section:
    """Кусок файла: либо раздел `## ...`, либо структурная обвязка вокруг."""

    def __init__(self, heading: str | None, lines: list[bytes]) -> None:
        self.heading = heading            # None у преамбулы и у заголовков `# `
        self.lines = lines

    @property
    def data(self) -> bytes:
        return b"".join(self.lines)

    @property
    def size(self) -> int:
        return len(self.data)

    @property
    def fid(self) -> str:
        """Якорь раздела. От ЗАГОЛОВКА, а не от тела: тело правят, и якорь,
        считанный от него, менялся бы при каждой правке - то есть ссылка
        протухала бы от опечатки."""
        h = hashlib.sha1((self.heading or "").encode("utf-8")).hexdigest()
        return "f-" + h[:8]

    @property
    def is_stub(self) -> bool:
        return _RE_STUB.search(self.data.decode("utf-8", "replace")) is not None

    @property
    def mixed(self) -> bool:
        """A stub section that STILL carries live findings (06.10: a 14.8 KB section nobody could rotate; two such sections stood in the file).
        Live findings were put under a heading whose old text had been archived - the stub stayed inside the section - and `--section`
        refuses a section holding a stub, answering only "no live section". The listing now says СМЕСЬ and the refusal carries the recipe."""
        return self.is_stub and b"\n* **" in self.data

    @property
    def marked(self) -> bool:
        return MARK.encode("utf-8") in self.data


def parse(data: bytes) -> list[Section]:
    """Файл -> разделы. Склейка разделов обязана давать исходные байты.

    Границей считается строка `## ` (раздел) или `# ` (структурный заголовок,
    в FINDINGS их два: шапка файла и «Историческая часть»). Уровень 1 не
    архивируется никогда - это каркас документа, а не вывод.
    """
    out: list[Section] = []
    for raw in data.splitlines(keepends=True):
        if raw.startswith(b"## "):
            heading = raw.decode("utf-8", "replace").rstrip("\r\n")[3:].strip()
            out.append(Section(heading, [raw]))
        elif raw.startswith(b"# "):
            out.append(Section(None, [raw]))
        elif out:
            out[-1].lines.append(raw)
        else:
            out.append(Section(None, [raw]))       # преамбула до первого `#`
    return out


def _verify_conservation(original: bytes, sections: list[Section]) -> None:
    joined = b"".join(s.data for s in sections)
    if joined != original:
        raise SystemExit(
            "ОТКАЗ ПИСАТЬ: разбор файла не сходится побайтно.\n"
            f"  на входе {len(original)} байт, после склейки {len(joined)}\n"
            "Разрез потерял бы или изменил текст. Ничего не записано.")


def _stub(section: Section, archive_rel: str, sha1: str, size: int,
          nl: bytes, today: str) -> bytes:
    """Корешок вместо раздела: заголовок цел, дальше ссылка с распиской.

    Расписка (sha1 и размер) лежит ЗДЕСЬ, а не в архиве, сознательно: она нужна
    той стороне, которая утверждает «текст перенесён». Тогда --verify ловит и
    правку архива, и подмену корешка, а не верит ни одному файлу на слово.
    """
    href = archive_rel.split("/", 1)[1]            # ссылка относительно docs/
    body = [
        section.lines[0].rstrip(b"\r\n"),
        b"",
        f"ПЕРЕНЕСЕНО В АРХИВ {today}, дословно: "
        f"[{archive_rel}]({href}#{section.fid})".encode("utf-8"),
        f"<!-- findings-stub id={section.fid} to={archive_rel} "
        f"sha1={sha1} bytes={size} -->".encode("utf-8"),
        b"",
    ]
    return b"".join(line + nl for line in body)


# ------------------------------------------------------------ операция -----
# Шапка НОВОГО файла архива - три строки и ссылка. Договор описан ОДИН раз, в
# docs/findings_archive/README.md: файлы здесь заводятся помесячно, и длинная
# преамбула, скопированная в каждый, разъехалась бы между копиями - ровно так в
# этом проекте уже жили четыре бэклога, из которых ни один не был живым.
_ARCHIVE_HEADER = """\
# Архив выводов {stamp}

Перенесено из docs/FINDINGS.md. Блоки между маркерами `findings-archive` НЕ
ПРАВЯТ: это дословная улика, её сверяет `scripts/findings_rotate.py --verify`.
Договор и как этим пользоваться - [README.md](README.md).
"""


_LINK = re.compile(r"(?<=\]\()([^)\s#]+)((?:#[^)\s]*)?)(?=\))")


def reroot_links(body: bytes, src_rel: str, dst_rel: str) -> bytes:
    """Переезд на уровень глубже ломает ОТНОСИТЕЛЬНЫЕ ссылки внутри текста.

    ЦЕНА, ЗАПЛАЧЕННАЯ ДО ЭТОЙ ФУНКЦИИ (T-305, 15.09.2026): восемь ссылок в
    findings_archive/2026-08.md и 2026-09.md указывают на journal/... и
    INFRA_LESSONS.md - верно из docs/, мертво из docs/findings_archive/. Починить их
    правкой уже НЕЛЬЗЯ: байты под sha1, а договор архива прямо запрещает трогать
    перенесённое. Класс закрывается только здесь - до хеширования.

    ССЫЛКА - АДРЕС, А НЕ УТВЕРЖДЕНИЕ. Переписать `journal/x.md` в `../journal/x.md`
    значит сохранить НАЗНАЧЕНИЕ; оставить как есть - сохранить байты и потерять смысл.
    Улика обещает «вывод, который ты читал, лежит тут и не менялся ПОСЛЕ переноса», и
    расписка (sha1) снимается уже с переписанного тела - сверка сходится, а ссылка
    ведёт туда же, куда вела.
    """
    src_dir, dst_dir = os.path.dirname(src_rel), os.path.dirname(dst_rel)
    if src_dir == dst_dir:
        return body

    def one(m: "re.Match") -> str:
        target, anchor = m.group(1), m.group(2)
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("/"):
            return target + anchor          # внешнее и абсолютное не наше дело
        new = os.path.relpath(os.path.join(src_dir, target), dst_dir)
        return new.replace(os.sep, "/") + anchor

    return _LINK.sub(lambda m: one(m), body.decode("utf-8")).encode("utf-8")


def rotate(data: bytes, sections: list[Section], chosen: list[Section],
           archive_rel: str, today: str
           ) -> tuple[bytes, list[tuple[Section, bytes, str, bytes]]]:
    """-> (новый FINDINGS, [(раздел, блок для архива, sha1, перенесённое тело)]).

    `sections` - РАЗБОР ТОГО ЖЕ `data`, из которого выбраны `chosen`: выбор
    опознаётся по тождеству объекта, и повторный parse() здесь дал бы новые
    объекты, то есть молча не перенёс бы ничего.

    ТЕЛО ОТДАЁТСЯ ОТДЕЛЬНО, потому что оно больше не равно s.data: глубина ссылок
    правится при переезде (см. reroot_links), и перечитывание обязано сверяться с
    ТЕМ, ЧТО ЗАПИСАНО, а не с тем, что лежало в FINDINGS.md до переезда.
    """
    nl = _newline(data)
    moved: list[tuple[Section, bytes, str, bytes]] = []
    chosen_ids = {id(s) for s in chosen}
    parts: list[bytes] = []
    for s in sections:
        if id(s) not in chosen_ids:
            parts.append(s.data)
            continue
        body = reroot_links(s.data, FINDINGS_REL, archive_rel)
        sha1 = hashlib.sha1(body).hexdigest()
        block = (_open_marker(s.fid, sha1, len(body), today).encode("utf-8") + nl
                 + body
                 + _close_marker(s.fid).encode("utf-8") + nl)
        moved.append((s, block, sha1, body))
        parts.append(_stub(s, archive_rel, sha1, len(body), nl, today))
    return b"".join(parts), moved


def _fold_same_day_stubs(data: bytes, today: str) -> bytes:
    """T-538: stubs moved TODAY that stand side by side become ONE section (scripts/findings_stub_merge.py), so a batch of
    rotations costs one heading instead of one per stub. Only today's stubs: older runs wait for an explicit
    findings_stub_merge.py --apply, a rotation does not rewrite history. The fold is checked there before it is used; on any
    refusal the plain bytes stand and the rotation goes on as it always did. Imported here because that module imports this one."""
    import findings_stub_merge as merge
    try:
        folded = merge.merge_data(data, only_date=today)
    except merge.Refusal:
        return data
    problems = merge.verify_equivalence(data, folded, merge.DEFAULT_TITLE_CHARS, {}, {}, only_date=today)
    if problems:
        print("слияние корешков одной даты пропущено (T-538): " + "; ".join(problems[:3]))
        return data
    return folded


def extract_block(archive: bytes, fid: str) -> bytes | None:
    """Точные байты между маркерами блока. None, если блока нет.

    ПЕРЕВОД СТРОКИ ПОСЛЕ МАРКЕРА - ЛЮБОЙ, а не доминирующий в архиве
    (20.08.2026). Прежде здесь стояло `re.escape(_newline(archive))`, и это
    сорвало живой перенос: FINDINGS к тому дню стал LF (направление T-100
    плюс переписывания текстовым режимом), архив остался CRLF, блок был
    дописан с LF после маркера - и перечитывание, сверяющее факт на диске,
    ответило "блока нет". Итог - сирота в архиве при нетронутом FINDINGS;
    не откажи проверка, байты бы задвоились молча.
    Конвенция файла в целом ни при чём: блок - непрозрачные байты, их
    сверяет sha1, а маркеру достаточно ЛЮБОГО конца строки.
    """
    open_pat = re.compile(
        rb"<!-- findings-archive id=" + re.escape(fid.encode()) + rb"[^>]*-->"
        + rb"\r?\n")
    m = open_pat.search(archive)
    if not m:
        return None
    close = re.escape(_close_marker(fid).encode("utf-8"))
    m2 = re.search(close, archive[m.end():])
    if not m2:
        return None
    return archive[m.end():m.end() + m2.start()]


# ---------------------------------------------------- свежие выводы --------
def fresh_section(data: bytes) -> "Section | None":
    for s in parse(data):
        if s.heading is not None and FRESH_HEADING_KEY in s.heading:
            return s
    return None


def fresh_entries(data: bytes) -> list[str]:
    """Заголовки записей раздела «СВЕЖИЕ ВЫВОДЫ», по одной строке на вывод.

    Запись - маркер верхнего уровня `* ` в столбце 0 (вложенные идут с
    отступом и не считаются). Заголовок берётся из жирного `**...**` в начале
    записи ЦЕЛИКОМ, даже если он перенесён на две-три строки; если жирного
    нет - сам текст первой строки. Заголовок и есть вывод, поэтому этого
    хватает и для дайджеста, и для счёта."""
    s = fresh_section(data)
    if s is None:
        return []
    out: list[str] = []
    lines = s.data.decode("utf-8", "replace").splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        if raw.startswith("* "):
            body = raw[2:].lstrip()
            if body.startswith("**"):
                # The bold heading usually WRAPS onto the next line or two: read
                # until the closing ** instead of cutting at the first line end
                # (16.09: all eleven digest lines ended mid-sentence that way).
                acc = body[2:]
                j = i
                while "**" not in acc and j + 1 < len(lines)                         and not lines[j + 1].startswith("* "):
                    j += 1
                    acc += " " + lines[j].strip()
                head = acc.split("**", 1)[0]
            else:
                head = body
            out.append(" ".join(head.split()).strip().rstrip("*").strip())
        i += 1
    return out


def cmd_digest(data: bytes, cap: int) -> int:
    """Одна строка на свежий вывод плюс счёт - то, что читают в старте сессии
    вместо всего файла, и то, чем меряется потолок."""
    heads = fresh_entries(data)
    n = len(heads)
    print(f"СВЕЖИЕ ВЫВОДЫ: {n} из {cap}"
          + ("  <-- ПОРА КОНСОЛИДИРОВАТЬ старейшие в тематический раздел"
             if n > cap else ""))
    import textwrap
    for i, h in enumerate(heads, 1):
        mark = "  " if i <= cap else " !"
        lead = f" {mark}{i:>2}. "
        for k, ln in enumerate(textwrap.wrap(h, width=96) or [""]):
            print((lead if k == 0 else " " * len(lead)) + ln)
    if n > cap:
        print("\nПеренести старейшие: findings_rotate.py --section «...» --apply,"
              "\nлибо сжать в тематический раздел ниже. Это НЕ блокирует коммит -"
              "\nсчёт держит тест как приёмку, а не как стену на пути записи.")
    return 0


# -------------------------------------------------------------- режимы -----
def cmd_list(data: bytes, cap_kb: int) -> int:
    sections = parse(data)
    _verify_conservation(data, sections)
    size = len(data)
    print(f"{FINDINGS_REL}: {size} байт ({size / 1024:.1f} КБ), "
          f"потолок {cap_kb} КБ ({cap_kb * 1024} байт), "
          f"свободно {cap_kb * 1024 - size} байт")
    print("-" * 72)
    for s in sections:
        if s.heading is None:
            continue
        flags = []
        if s.marked:
            flags.append("archive:ok")
        if s.is_stub:
            flags.append("КОРЕШОК")
        if s.mixed:
            flags.append("СМЕСЬ: живые выводы и корешок в одном разделе, --section его не берёт")
        tail = ("  [" + ", ".join(flags) + "]") if flags else ""
        print(f"{s.size:>7}  {s.heading[:58]}{tail}")
    print("-" * 72)
    print("Перенести раздел:  --section «часть заголовка» --apply")
    print("Либо поставить в разделе клапан " + MARK + " и звать --marked")
    return 0


def _choose(sections: list[Section], wanted: list[str], marked: bool
            ) -> list[Section]:
    live = [s for s in sections if s.heading is not None and not s.is_stub]
    chosen: list[Section] = []
    if marked:
        chosen += [s for s in live if s.marked]
    for w in wanted or []:
        hits = [s for s in live if w.lower() in (s.heading or "").lower()]
        if not hits:
            mixed = [s for s in sections if s.heading is not None and s.mixed and w.lower() in (s.heading or "").lower()]
            if mixed:
                s = mixed[0]
                m = _RE_STUB.search(s.data.decode("utf-8", "replace"))
                raise SystemExit(
                    f"«{w}»: раздел «{s.heading}» - СМЕСЬ, а не живой: в нём и живые выводы, и корешок уже перенесённого текста "
                    f"(якорь {m.group('id') if m else '?'}), поэтому как живой он не выбирается.\n"
                    "Лекарство (06.10 так освободили 14.8 КБ): над строкой «ПЕРЕНЕСЕНО В АРХИВ ...» поставить ПРЕЖНИЙ заголовок корешка "
                    "(якорь корешка - sha1 этого заголовка, он и был у раздела, чей текст уехал), а заголовок над живыми выводами "
                    "переименовать (например, добавить «, продолжение»); затем повторить --section с новым именем, "
                    "потом --verify и tests/test_findings_rotate.py.")
            raise SystemExit(f"нет живого раздела, содержащего «{w}» в заголовке")
        if len(hits) > 1:
            names = "\n  ".join(h.heading or "" for h in hits)
            raise SystemExit(
                f"«{w}» подходит к {len(hits)} разделам - уточните:\n  {names}")
        if hits[0] not in chosen:
            chosen.append(hits[0])
    return chosen


def cmd_rotate(args: argparse.Namespace, cap_kb: int) -> int:
    data = _read(FINDINGS)
    sections = parse(data)
    _verify_conservation(data, sections)
    chosen = _choose(sections, args.section, args.marked)
    if not chosen:
        print("нечего переносить: ни один раздел не назван и не помечен "
              + MARK)
        return 0

    archive_rel = args.to or f"{ARCHIVE_DIR_REL}/{dt.date.today():%Y-%m}.md"
    today = f"{dt.date.today():%Y-%m-%d}"
    new_data, moved = rotate(data, sections, chosen, archive_rel, today)
    new_data = _fold_same_day_stubs(new_data, today)

    # Склейка обратно: корешки плюс перенесённое обязаны покрыть исходный файл.
    for s, block, _, _ in moved:
        if _close_marker(s.fid).encode("utf-8") in s.data:
            raise SystemExit(f"раздел «{s.heading}» уже содержит закрывающий "
                             f"маркер архива - перенос остановлен")
    print(f"переносится разделов: {len(moved)}")
    for s, _, sha1, _ in moved:
        print(f"   {s.fid}  {s.size:>7} байт  sha1 {sha1[:12]}  {(s.heading or '')[:46]}")
    print(f"{FINDINGS_REL}: {len(data)} -> {len(new_data)} байт "
          f"({len(data) / 1024:.1f} -> {len(new_data) / 1024:.1f} КБ, "
          f"потолок {cap_kb} КБ, останется свободно "
          f"{cap_kb * 1024 - len(new_data)} байт)")
    print(f"архив: {archive_rel}")
    if not args.apply:
        print("\nСУХОЙ ПРОГОН, ничего не записано. Повторить с --apply")
        return 0

    # СНАЧАЛА архив, и с ПЕРЕЧИТЫВАНИЕМ: вывод не должен исчезнуть из одного
    # места, не появившись в другом. Проверяется не намерение записать, а факт
    # на диске - между ними лежит весь класс молчаливых потерь этого проекта.
    apath = os.path.join(ROOT, archive_rel)
    existing = _read(apath) if os.path.exists(apath) else b""
    nl = _newline(data)
    if not existing:
        stamp = os.path.basename(archive_rel)[:-3]
        existing = (_ARCHIVE_HEADER.format(stamp=stamp)
                    .replace("\n", nl.decode()).encode("utf-8"))
    # ЯВНЫЙ ЯКОРЬ ПЕРЕД МАРКЕРОМ, А НЕ ПОСЛЕ (T-305, 15.09.2026). Корешок в FINDINGS.md
    # обещает адрес `архив.md#f-xxxxxxxx`, но id живёт внутри HTML-комментария, из
    # которого якоря не выходит - так накопилось 62 битые ссылки. Строка встаёт ПЕРЕД
    # открывающим маркером: всё, что после него, - дословная улика под sha1.
    # ПОВТОР ПОСЛЕ СБОЯ ВТОРОЙ ЗАПИСИ (11.10.2026, T-581): запись FINDINGS.md упала (OSError 22) уже ПОСЛЕ того, как архив получил блок; повтор дописал бы тот же блок
    # второй раз (id - хэш заголовка, он тот же), и `--verify` потом видел бы «блок открыт дважды». Блок, который уже лежит в архиве байт в байт, не дописывается;
    # лежащий там же, но другой, - отказ: ни молчаливого задвоения, ни молчаливой подмены.
    fresh = []
    for s, block, sha1, body in moved:
        have = extract_block(existing, s.fid)
        if have is None:
            fresh.append((s, block))
        elif have == body and hashlib.sha1(have).hexdigest() == sha1:
            print(f"  блок {s.fid} уже лежит в {archive_rel} байт в байт (прошлая попытка записала архив, но не FINDINGS.md) - второй раз не дописывается")
        else:
            raise SystemExit(f"ОТКАЗ: блок {s.fid} уже есть в {archive_rel} и не совпадает побайтно с переносимым разделом - разберите руками, FINDINGS.md НЕ ТРОНУТ.")
    addition = b"".join(nl + f'<a id="{s.fid}"></a>'.encode("utf-8") + nl + block
                        for s, block in fresh)
    if addition:
        _write(apath, existing + addition)

    check = _read(apath)
    for s, _, sha1, body in moved:
        got = extract_block(check, s.fid)
        if got is None:
            raise SystemExit(f"ОТКАЗ: блок {s.fid} не читается из {archive_rel} "
                             f"после записи. FINDINGS.md НЕ ТРОНУТ.")
        if hashlib.sha1(got).hexdigest() != sha1 or got != body:
            raise SystemExit(f"ОТКАЗ: блок {s.fid} в {archive_rel} не совпал "
                             f"побайтно с исходным разделом. FINDINGS.md НЕ ТРОНУТ.")
    print(f"  записан {archive_rel}, перенесённый текст перечитан и сошёлся "
          f"побайтно ({len(moved)} блоков)")

    _write(FINDINGS, new_data)
    print(f"  записан {FINDINGS_REL} ({os.path.getsize(FINDINGS)} байт)")
    return 0


def _matches(body: bytes, want_sha1: str, want_bytes: int) -> bool:
    """The same line-ending tolerance as the stub check below (T-174): as is, LF or CRLF."""
    lf = body.replace(b"\r\n", b"\n")
    return any(len(v) == want_bytes and hashlib.sha1(v).hexdigest() == want_sha1
               for v in (body, lf, lf.replace(b"\n", b"\r\n")))


def audit_archive(archive: bytes, rel: str) -> list[tuple[str, str]]:
    """[(id, problem)] for the archive file ITSELF, not only for what a stub points at (T-503 item 6, rt-s08-01 4).

    The stub check reads the FIRST block of an id and nothing else, so a second block with the same id was invisible:
    '--verify' printed 0 discrepancies over 2026-08.md holding f-03694c1d twice (lines 295 and 445). (Its second header,
    sha1 a62e63eb / 14966 bytes, is the CRLF form of the same body, 7c746b99 / 14820 bytes as LF: 146 bytes = 146 line
    ends, so under the T-174 tolerance below it is consistent; the duplication is the defect.) Two checks: an id opens
    more than one block; a block's header sha1/bytes match its own body in none of the three line-ending forms."""
    out: list[tuple[str, str]] = []
    lines: dict[str, list[int]] = {}
    for m in _RE_ARCH_OPEN.finditer(archive):
        fid = m.group("id").decode("ascii")
        line = archive.count(b"\n", 0, m.start()) + 1
        lines.setdefault(fid, []).append(line)
        close = re.search(re.escape(_close_marker(fid).encode("utf-8")), archive[m.end():])
        if close is None:
            out.append((fid, f"{rel} строка {line}: блок не закрыт"))
            continue
        body = archive[m.end():m.end() + close.start()]
        if not _matches(body, m.group("sha1").decode("ascii"), int(m.group("bytes"))):
            out.append((fid, f"{rel} строка {line}: шапка блока (sha1 {m.group('sha1').decode()[:8]}, "
                             f"{int(m.group('bytes'))} байт) не совпадает с его телом "
                             f"(sha1 {hashlib.sha1(body).hexdigest()[:8]}, {len(body)} байт)"))
    for fid, ls in lines.items():
        if len(ls) > 1:
            out.append((fid, f"{rel}: блок открыт дважды и больше, строки {', '.join(map(str, ls))}"))
    return out


def cmd_verify(quiet: bool) -> int:
    """Каждый корешок обязан находить свой текст, и текст обязан совпасть."""
    data = _read(FINDINGS)
    text = data.decode("utf-8", "replace")
    stubs = list(_RE_STUB.finditer(text))
    bad: list[str] = []
    cache: dict[str, bytes] = {}
    for m in stubs:
        fid, rel = m.group("id"), m.group("to")
        want_sha1, want_bytes = m.group("sha1"), int(m.group("bytes"))
        path = os.path.join(ROOT, rel)
        if rel not in cache:
            cache[rel] = _read(path) if os.path.exists(path) else b""
        if not cache[rel]:
            bad.append(f"{fid}: архива {rel} нет на диске")
            continue
        got = extract_block(cache[rel], fid)
        if got is None:
            bad.append(f"{fid}: в {rel} нет блока с таким якорем")
            continue
        # КОНЦЫ СТРОК - НЕ ТЕКСТ (T-174, 05.09): корешок обещает байты того
        # вида, в каком архив лежал в момент переноса, а свежий worktree или
        # клон получает файл с другими концами строк от git - и та же самая
        # улика «расходится» на 59 байт (5203 против 5262). Сверка принимает
        # текст в любом из трёх видов: как есть, LF, CRLF; sha1 обязан сойтись
        # хотя бы в одном - изменённый текст не сойдётся ни в каком.
        lf = got.replace(b"\r\n", b"\n")
        variants = (got, lf, lf.replace(b"\n", b"\r\n"))
        if not any(len(v) == want_bytes for v in variants):
            bad.append(f"{fid}: в {rel} {len(got)} байт, корешок обещает {want_bytes}")
            continue
        if not any(len(v) == want_bytes and hashlib.sha1(v).hexdigest() == want_sha1 for v in variants):
            bad.append(f"{fid}: текст в {rel} изменился после переноса (sha1 разошёлся)")
    arch_dir = os.path.join(ROOT, *ARCHIVE_DIR_REL.split("/"))
    rels = set(cache) | {f"{ARCHIVE_DIR_REL}/{n}" for n in (os.listdir(arch_dir) if os.path.isdir(arch_dir) else ())
                         if n.endswith(".md")}
    allowed: list[str] = []
    for rel in sorted(rels):
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            continue                                   # a missing archive is already reported per stub
        for fid, problem in audit_archive(cache.get(rel) or _read(path), rel):
            (allowed if fid in ARCHIVE_ALLOWLIST else bad).append(f"{fid}: {problem}")
    if not quiet or bad:
        print(f"корешков в {FINDINGS_REL}: {len(stubs)}, "
              f"расхождений: {len(bad)}")
    for a in (allowed if not quiet else ()):
        print(f"  ДОПУЩЕНО (решение владельца не принято, T-503 п.6) {a}")
    mixed = [s.heading for s in parse(data) if s.heading is not None and s.mixed]
    if mixed and not quiet:                     # informational: nothing is lost, the section just cannot be rotated as it stands
        print(f"смесей корешка и живых выводов: {len(mixed)} (--section их не берёт; лекарство названо в отказе):")
        for h in mixed:
            print(f"  СМЕСЬ {h[:90]}")
    for b in bad:
        print(f"  СБОЙ {b}")
    if bad:
        print("\nПеренесённый вывод - это улика, и она обязана быть на месте и\n"
              "неизменной. Расхождение чинят возвратом текста, а не правкой\n"
              "корешка: корешок - расписка, а не источник.")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--section", action="append", metavar="ЧАСТЬ_ЗАГОЛОВКА",
                    help="перенести раздел, чей заголовок содержит эту строку "
                         "(повторяемо; совпадение обязано быть единственным)")
    ap.add_argument("--marked", action="store_true",
                    help=f"перенести все разделы с клапаном {MARK}")
    ap.add_argument("--to", metavar="ПУТЬ",
                    help=f"файл архива (по умолчанию {ARCHIVE_DIR_REL}/ГГГГ-ММ.md)")
    ap.add_argument("--apply", action="store_true", help="записать изменения")
    ap.add_argument("--verify", action="store_true",
                    help="сверить корешки с архивом побайтно (для preflight)")
    ap.add_argument("--digest", action="store_true",
                    help="одна строка на свежий вывод плюс счёт (для старта сессии)")
    ap.add_argument("--max-fresh", type=int, default=FRESH_CAP,
                    help=f"порог числа свежих выводов (по умолчанию {FRESH_CAP})")
    ap.add_argument("--quiet", action="store_true", help="печатать только сбои")
    ap.add_argument("--cap-kb", type=int, default=120,
                    help="потолок, о котором докладывать (см. preflight.SIZE_CAPS_KB)")
    args = ap.parse_args(argv)

    if args.verify:
        return cmd_verify(args.quiet)
    if args.digest:
        return cmd_digest(_read(FINDINGS), args.max_fresh)
    if args.section or args.marked:
        return cmd_rotate(args, args.cap_kb)
    return cmd_list(_read(FINDINGS), args.cap_kb)


if __name__ == "__main__":
    sys.exit(main())
