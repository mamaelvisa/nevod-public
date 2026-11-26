# -*- coding: utf-8 -*-
"""Ссылки в документах ведут КУДА-ТО, а не в пустоту. И якоря тоже.

ЗАЧЕМ (T-301, 15.09.2026). Указатель архива инфраструктурных уроков - 72 ссылки с
якорями - переехал из docs/INFRA_LESSONS.md в docs/infra_archive/INDEX.md. Переезд
меняет ГЛУБИНУ пути: ссылка infra_archive/2026-09.md, верная из docs/, из самого
infra_archive/ ведёт в несуществующий docs/infra_archive/infra_archive/2026-09.md.
Такая поломка не звучит: markdown молчит, а читатель узнаёт о ней через месяц, когда
пришёл за уроком и не нашёл его.

ПРИЁМКА ЗАДАЧИ ТРЕБУЕТ ИМЕННО ПРОВЕРКИ, А НЕ ОБЕЩАНИЯ: "ни одна ссылка из указателя не
потеряна - проверено скриптом, который открывает каждую и краснеет на битой".

ЧТО ПРОВЕРЯЕТСЯ: локальные ссылки вида [текст](путь) и [текст](путь#якорь) в *.md под
docs/ и в корневых документах. Внешние (http, mailto) пропускаются - за них отвечает не
этот прибор. Якорь проверяется по заголовкам файла-цели, приведённым к виду GitHub.

    python -X utf8 scripts/doc_links_check.py
    python -X utf8 scripts/doc_links_check.py --self-test
"""
import argparse
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NL = chr(10)
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
#: где ищем документы: docs/** и корневые .md
SCAN = ("docs", ".")

#: ХРАПОВИК, А НЕ ВОРОТА НАСТЕЖЬ (T-301, 15.09.2026). Прибор по умолчанию стережёт
#: файлы, которые СЕЙЧАС чисты: они обязаны такими остаться. Долг живёт отдельной
#: задачей, и как только файл вычищен - его имя приходит сюда.
#:
#: ДОЛГ ЗАКРЫТ 15.09 (T-305): было 303 битые ссылки, осталось 9. Из 294 починенных
#: 282 - это ЯКОРЯ, которых никогда не существовало: ссылка обещала адрес `#t-016`,
#: а GitHub делает слаг из всего текста заголовка. Оставшиеся 9 лежат ВНУТРИ
#: замороженных улик findings_archive и правкой не чинятся принципиально - прибор
#: называет их отдельным классом (см. FROZEN), чтобы их не пытались лечить.
CLEAN = (
    "docs/INFRA_LESSONS.md",
    "docs/infra_archive/INDEX.md",
    "docs/infra_archive/2026-09.md",
    "docs/journal/README.md",
    "docs/CLAUDE_CHRONICLE.md",
    "docs/CLAUDE_HARNESS.md",
    "docs/PIPELINE_MAP.md",
    "STATE.md",
    "CLAUDE.md",
    "LAB_MANUAL.md",
    # ВЫЧИЩЕНО 15.09 ПО T-305 - 282 якоря поставлены, два пути исправлены. Оба файла
    # ГЕНЕРИРУЮТСЯ (tasks.py --render и findings_rotate), поэтому храповик тут стоит
    # не на человеке, а на генераторе: если он снова начнёт печатать адрес, которого
    # в целевом файле нет, коммит покраснеет в тот же день, а не через четыре недели.
    "docs/BACKLOG.md",
    "docs/FINDINGS.md",
    "docs/TASKS_INDEX.md",
    "docs/journal/2026-08.part3.md",
)


def anchor_of(title: str) -> str:
    """Якорь заголовка по правилу GitHub: вниз регистр, пробелы в дефисы,
    прочее выброшено. операторица остаётся как есть - GitHub её не транслитерует."""
    s = title.strip().lower()
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    return re.sub(r"\s+", "-", s).strip("-")


#: ЯВНЫЙ ЯКОРЬ - ТОЖЕ ЯКОРЬ (T-305, 15.09.2026). GitHub чтит <a id="x"></a> наравне с
#: заголовком, и для архива это ЕДИНСТВЕННЫЙ устойчивый адрес: слаг заголовка меняется
#: вместе с его текстом, а `#t-050` живёт, пока жив номер задачи. Прибор, не знающий
#: явного якоря, объявил бы починенные ссылки битыми и починку пришлось бы откатывать.
_EXPLICIT = re.compile(r"""<a\s+(?:id|name)\s*=\s*["']([^"']+)["']""", re.I)

#: ГДЕ ДОКУМЕНТ УЖЕ НАЗЫВАЕТ ИМЯ, НО ЯКОРЯ ИЗ НЕГО НЕ ВЫХОДИТ. Две формы, обе машинные:
#: заголовок перенесённого разбора задачи (`### T-050 - ...`, пишет tasks_compact.py) и
#: открывающий маркер перенесённого вывода (`<!-- findings-archive id=f-... -->`, пишет
#: findings_rotate.py). Имя в них есть, адреса нет - отсюда весь долг битых якорей.
_DECL = (re.compile(r"(?m)^#{1,6}\s+([TD]-\d+)\b"),
         re.compile(r"(?m)^<!-- findings-archive id=(f-[0-9a-f]+)\b"))


def anchors_in(text: str) -> set:
    out = set()
    for ln in text.split(NL):
        m = re.match(r"^#{1,6}\s+(.*)$", ln)
        if m:
            out.add(anchor_of(m.group(1)))
    out.update(x.strip().lower() for x in _EXPLICIT.findall(text))
    return out


#: ССЫЛКА В ЗАМОРОЖЕННОЙ УЛИКЕ (T-305, 15.09.2026). Байты между маркерами
#: findings-archive сверяет sha1, и договор архива прямо запрещает их править. Такая
#: битая ссылка - НЕ долг и НЕ повод лезть с правкой: она сломалась не автором, а
#: переездом текста на уровень глубже, и «починка» здесь стоила бы улики. Класс закрыт
#: у источника (findings_rotate.reroot_links правит глубину ДО хеширования); эти же
#: девять остались с прошлых переносов и так и останутся. Имя даётся, чтобы следующая
#: сессия не потратила час на попытку их вылечить.
FROZEN = "ЗАМОРОЖЕНА, правкой не чинится (улика под sha1): "
_FROZEN_OPEN = re.compile(r"(?m)^<!-- findings-archive id=\S+")
_FROZEN_CLOSE = re.compile(r"(?m)^<!-- /findings-archive id=\S+")


def frozen_spans(text: str) -> list:
    """[(начало, конец)] участков, которые запрещено править."""
    out, opens = [], [m.end() for m in _FROZEN_OPEN.finditer(text)]
    closes = [m.start() for m in _FROZEN_CLOSE.finditer(text)]
    for a in opens:
        nxt = [c for c in closes if c > a]
        if nxt:
            out.append((a, nxt[0]))
    return out


def anchor_spots(text: str) -> dict:
    """{имя: [смещения начал строк, где имя объявлено]}."""
    out = {}
    for rx in _DECL:
        for m in rx.finditer(text):
            out.setdefault(m.group(1).lower(), []).append(m.start())
    return out


def backfill_text(text: str, wanted) -> tuple:
    """Поставить явные якоря перед объявлением имени. -> (новый текст, [имена]).

    ПОЧЕМУ ПОСЛЕДНЕЕ ВХОЖДЕНИЕ, А НЕ ПЕРВОЕ. В journal/2026-08.part3.md 312 заголовков
    задач на 220 номеров: у 82 номеров их по три - рукописный разбор ночи и ДВА блока
    компактора (задачу закрывали дважды, тексты разные, байт-в-байт совпадений ноль).
    Поле archived_to несёт ОДИН адрес и переписывается при каждом переносе, значит
    указывает на последний. Первое вхождение дало бы адрес, который реестр уже забыл.

    Байты вне точек вставки не трогаются вовсе, и конец строки берётся у самого файла:
    этот проект уже терял день на правку, которая переписала переводы строк всего файла
    и дала diff в 5601 строку вместо одной.
    """
    spots = anchor_spots(text)
    have = anchors_in(text.replace("\r" + NL, NL))
    ins = [(spots[a][-1], a) for a in sorted(set(wanted))
           if a not in have and a in spots]
    if not ins:
        return text, []
    eol = "\r" + NL if "\r" + NL in text else NL
    out, prev = [], 0
    for pos, a in sorted(ins):
        out.append(text[prev:pos])
        out.append('<a id="%s"></a>%s' % (a, eol))
        prev = pos
    out.append(text[prev:])
    return "".join(out), [a for _, a in sorted(ins)]


def backfill(root: str = ROOT, apply: bool = False) -> list:
    """Починить ровно те якоря, на которые ЖАЛУЕТСЯ проверка, и ни одного лишнего."""
    _files, broken = scan(root)
    want = {}
    for src, target, why in broken:
        if not why.startswith("якоря нет"):
            continue
        path, _, anchor = target.partition("#")
        full = os.path.normpath(
            os.path.join(os.path.dirname(os.path.join(root, src)), path))
        want.setdefault(full, set()).add(anchor_of(anchor))
    done = []
    for full, names in sorted(want.items()):
        raw = io.open(full, "rb").read().decode("utf-8")
        new, added = backfill_text(raw, names)
        if not added:
            continue
        if apply:
            io.open(full, "wb").write(new.encode("utf-8"))
        done.append((os.path.relpath(full, root), len(added)))
    return done


def is_local(target: str) -> bool:
    """Внешние ссылки и чистые якоря внутри файла - не наша забота."""
    if not target or target.startswith("#"):
        return False
    return not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target)


def check_text(text: str, base_dir: str, reader=None, exists=None) -> list:
    """[(цель, беда)] - чистая функция, поэтому проверяется без диска."""
    exists = exists or os.path.exists
    reader = reader or (lambda p: io.open(p, encoding="utf-8", errors="replace").read())
    frozen = frozen_spans(text)
    bad = []
    for m in LINK.finditer(text):
        target = m.group(1)
        if not is_local(target):
            continue
        path, _, anchor = target.partition("#")
        path = path or ""
        full = os.path.normpath(os.path.join(base_dir, path)) if path else None
        why = None
        if full and not exists(full):
            why = "файла нет: " + full
        elif anchor and full:
            try:
                if anchor_of(anchor) not in anchors_in(reader(full)):
                    why = "якоря нет в " + os.path.basename(full)
            except OSError as e:
                why = "не прочитать (%s)" % type(e).__name__
        if why is None:
            continue
        if any(a <= m.start() < b for a, b in frozen):
            why = FROZEN + why
        bad.append((target, why))
    return bad


def scan_clean(root: str = ROOT, names=CLEAN) -> tuple:
    """Только те файлы, что сейчас чисты. Пропавший файл - НЕ повод молчать: имя в
    списке и отсутствие файла означают, что документ переименовали, а храповик об
    этом не узнал."""
    checked, broken = 0, []
    for rel in names:
        p = os.path.join(root, rel.replace("/", os.sep))
        if not os.path.exists(p):
            broken.append((rel, "(сам файл)", "в списке чистых, но файла нет"))
            continue
        checked += 1
        txt = io.open(p, encoding="utf-8", errors="replace").read()
        for target, why in check_text(txt, os.path.dirname(p)):
            broken.append((rel, target, why))
    return checked, broken


def scan(root: str = ROOT) -> tuple:
    files, broken = 0, []
    for base in SCAN:
        d = os.path.join(root, base)
        walker = os.walk(d) if base != "." else [(root, [], os.listdir(root))]
        for dp, _dn, fn in walker:
            if ".git" in dp or "node_modules" in dp:
                continue
            for f in fn:
                if not f.endswith(".md"):
                    continue
                p = os.path.join(dp, f)
                files += 1
                try:
                    txt = io.open(p, encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
                for target, why in check_text(txt, os.path.dirname(p)):
                    broken.append((os.path.relpath(p, root), target, why))
    return files, broken


def self_test() -> int:
    import tempfile
    d = tempfile.mkdtemp()
    io.open(os.path.join(d, "есть.md"), "w", encoding="utf-8").write("# Заголовок Раз" + NL)
    # ЖИВАЯ ССЫЛКА И ЖИВОЙ ЯКОРЬ
    assert check_text("[a](есть.md)", d) == []
    assert check_text("[a](есть.md#заголовок-раз)", d) == []
    # БИТЫЙ ФАЙЛ И БИТЫЙ ЯКОРЬ - обе беды называются, а не молчат
    assert check_text("[a](нет.md)", d)
    assert "якоря нет" in check_text("[a](есть.md#такого-нет)", d)[0][1]
    # ВНЕШНЕЕ НЕ НАША ЗАБОТА
    assert check_text("[a](https://example.com)", d) == []
    assert check_text("[a](#свой-якорь)", d) == []
    assert not is_local("mailto:x@y") and is_local("docs/x.md")
    # ГЛУБИНА ПУТИ - ТА САМАЯ ПОЛОМКА ПЕРЕЕЗДА (T-301): ссылка, верная из одного
    # каталога, из другого ведёт в пустоту, и прибор обязан это увидеть
    sub = os.path.join(d, "под")
    os.makedirs(sub, exist_ok=True)
    io.open(os.path.join(sub, "i.md"), "w", encoding="utf-8").write("x" + NL)
    assert check_text("[a](под/i.md)", d) == []
    assert check_text("[a](под/i.md)", sub), "из подкаталога тот же путь обязан быть битым"
    # ХРАПОВИК ЗАМЕЧАЕТ ПРОПАВШИЙ ФАЙЛ, А НЕ МОЛЧИТ (T-301): имя в списке чистых при
    # отсутствующем файле означает переименование, о котором храповик не узнал.
    got = scan_clean(root=d, names=("нет-такого.md",))
    assert got[0] == 0 and got[1] and "файла нет" in got[1][0][2], got
    # И НЕ ВРЁТ ПРО ЧИСТОТУ: живой файл с битой ссылкой обязан всплыть
    io.open(os.path.join(d, "гряз.md"), "w", encoding="utf-8").write("[a](нет.md)" + NL)
    checked, bad = scan_clean(root=d, names=("гряз.md",))
    assert checked == 1 and len(bad) == 1, (checked, bad)
    # ЯВНЫЙ ЯКОРЬ ЧИТАЕТСЯ НАРАВНЕ С ЗАГОЛОВКОМ (T-305)
    io.open(os.path.join(d, "як.md"), "w", encoding="utf-8").write(
        '<a id="t-050"></a>' + NL + "### T-050 — заголовок сменится завтра" + NL)
    assert check_text("[a](як.md#t-050)", d) == []
    assert check_text("[a](як.md#T-050)", d) == [], "регистр в ссылке не значит ничего"
    # ПОДСТАНОВКА: якорь встаёт перед ПОСЛЕДНИМ объявлением и не трогает остального
    src = ("### T-007 — первый разбор" + NL + "тело один" + NL
           + "### T-007 — второй разбор" + NL + "тело два" + NL)
    new, added = backfill_text(src, ["t-007"])
    assert added == ["t-007"], added
    assert new.count('<a id="t-007">') == 1, new
    assert new.index('<a id="t-007">') > new.index("тело один"), "якорь ушёл не туда"
    assert new.replace('<a id="t-007"></a>' + NL, "") == src, "тронуто лишнее"
    # ПОВТОРНЫЙ ПРОГОН НИЧЕГО НЕ ДЕЛАЕТ - иначе якоря размножатся при каждом вызове
    assert backfill_text(new, ["t-007"])[1] == []
    # КОНЕЦ СТРОКИ БЕРЁТСЯ У ФАЙЛА, А НЕ У ПЛАТФОРМЫ (цена ошибки - diff на 5601 строку)
    crlf = src.replace(NL, "\r" + NL)
    got = backfill_text(crlf, ["t-007"])[0]
    assert '<a id="t-007"></a>\r' + NL in got, repr(got[:80])
    assert NL not in got.replace("\r" + NL, ""), "в CRLF-файл затесался одинокий LF"
    # МАРКЕР ПЕРЕНЕСЁННОГО ВЫВОДА - ТОЖЕ ОБЪЯВЛЕНИЕ ИМЕНИ, И ЯКОРЬ ВСТАЁТ ПЕРЕД НИМ,
    # А НЕ ПОСЛЕ: байты ПОСЛЕ маркера - дословная улика под sha1, её трогать нельзя.
    fa = "<!-- findings-archive id=f-abc123 sha1=x bytes=1 -->" + NL + "текст" + NL
    out2, add2 = backfill_text(fa, ["f-abc123"])
    assert add2 == ["f-abc123"] and out2.startswith('<a id="f-abc123"></a>'), out2
    assert out2.endswith(fa), "улика после маркера обязана остаться нетронутой"
    # БИТАЯ ССЫЛКА В ЗАМОРОЖЕННОЙ УЛИКЕ НАЗЫВАЕТСЯ ОТДЕЛЬНО (T-305): молчать о ней
    # нельзя, но и чинить её правкой нельзя - имя класса и есть предупреждение.
    ev = ("<!-- findings-archive id=f-1 sha1=x bytes=1 -->" + NL
          + "[a](нет.md)" + NL
          + "<!-- /findings-archive id=f-1 -->" + NL
          + "[b](нет.md)" + NL)
    got = check_text(ev, d)
    assert len(got) == 2, got
    assert got[0][1].startswith(FROZEN), got[0]
    assert not got[1][1].startswith(FROZEN), "живой текст заморожен по ошибке"
    assert frozen_spans("<!-- findings-archive id=f-1 -->" + NL + "x" + NL) == [], \
        "незакрытый маркер не делает остаток файла неприкасаемым"
    print("самопроверка doc_links_check: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--all", action="store_true",
                    help="проверить ВСЕ документы, а не только список чистых: так видно "
                         "накопленный долг (303 битые ссылки на 15.09), но коммит на нём "
                         "останавливать нельзя - см. комментарий к CLEAN")
    ap.add_argument("--backfill-anchors", action="store_true",
                    help="поставить явные якоря там, куда ссылки уже ведут, а адреса "
                         "нет: заголовки перенесённых разборов и маркеры выводов")
    ap.add_argument("--apply", action="store_true", help="записать, а не показать")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.backfill_anchors:
        done = backfill(apply=a.apply)
        for rel, n in done:
            print("  %-42s якорей: %d" % (rel, n))
        print("ЯКОРЯ %s: файлов %d, якорей %d"
              % ("ПОСТАВЛЕНЫ" if a.apply else "нужны (показ, без записи)",
                 len(done), sum(n for _, n in done)))
        return 0
    files, broken = scan() if a.all else scan_clean()
    print("ССЫЛКИ В ДОКУМЕНТАХ (%s): проверено файлов %d, битых ссылок %d"
          % ("все" if a.all else "храповик по чистым", files, len(broken)))
    for path, target, why in broken[:40]:
        print("  %s -> %s (%s)" % (path, target, why))
    if len(broken) > 40:
        print("  ... и ещё %d" % (len(broken) - 40))
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
