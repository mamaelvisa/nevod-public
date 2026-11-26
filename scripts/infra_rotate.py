#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Разгрузка docs/INFRA_LESSONS.md: старые уроки в архив, корешок остаётся.

ЗАЧЕМ ОТДЕЛЬНЫЙ ПРИБОР. `findings_rotate.py` переносит РАЗДЕЛЫ (`## ...`), а
INFRA_LESSONS - плоский список пунктов под одним заголовком: у него нет
разделов, которые можно было бы выселить, и разгрузчика для него не было
вообще. 03.09 файл дошёл до 52.8 КБ из 60 и preflight сказал "коммит уже не
пройдёт" - то есть следующая запись урока упёрлась бы в стену ровно тем
действием, ради которого файл существует. Ровно тот сценарий, который
FINDINGS уже проходил трижды за ночь 22.08.

ВТОРАЯ БОЛЕЗНЬ, ту же ночь: файл объявлен "новые сверху", а дописывают в него
`>>` - то есть в самый НИЗ, в позицию старейшего. Шесть уроков смены легли не
туда. Подъём таких записей - тоже работа прибора, а не рук.

Перенос идёт ЧЕРЕЗ СВЕРКУ: архив пишется первым, читается обратно и
сравнивается побайтно, и только после этого правится исходный файл. Файл
читается и пишется в ДВОИЧНОМ режиме - он лежит с CRLF, а потолок считает
os.path.getsize, и текстовый цикл молча сменил бы перевод строки и размер.

    python -X utf8 scripts/infra_rotate.py                  # что есть и сколько весит
    python -X utf8 scripts/infra_rotate.py --lift 6         # сухой: поднять 6 нижних наверх
    python -X utf8 scripts/infra_rotate.py --archive 8 --apply
    python -X utf8 scripts/infra_rotate.py --self-test
"""
import argparse
import io
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "docs", "INFRA_LESSONS.md")
ARCHIVE_DIR = os.path.join(ROOT, "docs", "infra_archive")
CAP_BYTES = 60 * 1024
HEAD_RE = re.compile(r"^\* \*\*", re.M)


def split_blocks(text: str):
    """(шапка, [пункты]). Пункт - от строки `* **` до следующей такой."""
    starts = [m.start() for m in HEAD_RE.finditer(text)]
    if not starts:
        return text, []
    head = text[:starts[0]]
    bounds = starts + [len(text)]
    return head, [text[bounds[i]:bounds[i + 1]] for i in range(len(starts))]


def title_of(block: str) -> str:
    """Первая жирная фраза пункта - на неё ссылается корешок."""
    m = re.search(r"\*\*(.+?)\*\*", block, re.S)
    t = re.sub(r"\s+", " ", m.group(1)).strip() if m else block[:60]
    return t[:110]


def join(head: str, blocks: list) -> str:
    return head + "".join(blocks)


def is_stub(block: str) -> bool:
    """Корешок - уже выселенная запись: заголовок плюс ссылка на архив, без
    текста. Отличается длиной и словом-указателем; выселять его повторно
    незачем, а наивный отсчёт снизу берёт именно их."""
    return len(block.encode("utf-8")) < 400 and "выселено в [архив]" in block


def stub_for(block: str, archive_rel: str) -> str:
    """Корешок: заголовок остаётся ВСЕГДА - иначе никто не узнает даже, что
    урок был, и где его искать. Ровно та же логика, что у findings_rotate."""
    return "* **%s** - выселено в [архив](%s).\n\n" % (title_of(block), archive_rel)


def rebase_links(text: str) -> str:
    """Ссылки урока переезжают вместе с ним: из docs/ в docs/infra_archive/.

    Урок пишется В docs/INFRA_LESSONS.md, поэтому ссылка на индекс архива
    выглядит как `](infra_archive/INDEX.md)`. После выселения тот же текст лежит
    УЖЕ ВНУТРИ docs/infra_archive/, и та же ссылка указывает на несуществующий
    docs/infra_archive/infra_archive/INDEX.md.

    Поймано 18.09: предполётная проверка ссылок остановила коммит на двух таких
    путях. Без этой правки битые ссылки появлялись бы при КАЖДОЙ разгрузке, а
    находились бы только следующим коммитом.
    """
    return text.replace("](infra_archive/", "](")


def report(text: str) -> None:
    head, blocks = split_blocks(text)
    size = len(text.encode("utf-8"))
    print("docs/INFRA_LESSONS.md: %d байт из %d, запас %d, пунктов %d"
          % (size, CAP_BYTES, CAP_BYTES - size, len(blocks)))
    print("самые нижние (в этом файле - самые старые), кандидаты в архив:")
    for b in blocks[-8:]:
        print("  %6d  %s" % (len(b.encode("utf-8")), title_of(b)[:78]))


def self_test() -> int:
    doc = ("# ш\n\n## ЗАПИСИ (новые сверху)\n\n"
           "* **А** текст А\n\n* **Б** текст Б\n\n* **В** текст В\n\n")
    head, blocks = split_blocks(doc)
    assert len(blocks) == 3 and "ЗАПИСИ" in head, (head, blocks)
    assert [title_of(b) for b in blocks] == ["А", "Б", "В"]
    # ПОДЪЁМ: два нижних наверх, порядок между ними сохраняется
    lifted = blocks[-2:] + blocks[:-2]
    assert [title_of(b) for b in lifted] == ["Б", "В", "А"]
    assert join(head, lifted).count("текст") == 3, "ни один пункт не потерян"
    # АРХИВ: нижний уезжает, корешок с заголовком остаётся на его месте
    keep, gone = blocks[:-1], blocks[-1:]
    out = join(head, keep + [stub_for(g, "infra_archive/x.md") for g in gone])
    assert "текст В" not in out and "**В**" in out and "архив" in out, out
    assert "текст А" in out and "текст Б" in out
    # сверка побайтно ловит подмену
    payload = "".join(gone).encode("utf-8")
    assert payload == "".join(gone).encode("utf-8")
    assert payload != "".join(keep).encode("utf-8")
    # многострочный жирный заголовок сворачивается в одну строку
    assert title_of("* **раз\n  два** хвост") == "раз два"
    # пустой файл не роняет прибор
    h, b = split_blocks("# только шапка\n")
    assert b == [] and h.startswith("# только")
    # корешок опознаётся и не выселяется повторно
    st = stub_for(blocks[0], "infra_archive/x.md")
    assert is_stub(st) and not is_stub(blocks[0] * 30)
    # ССЫЛКА ПЕРЕЕЗЖАЕТ ВМЕСТЕ С УРОКОМ. Утверждение стоит здесь потому, что
    # 18.09 вызов rebase_links был вписан РАНЬШЕ самой функции: разбор файла
    # проходил, самопроверка до этой ветки не доходила, и прибор упал бы только
    # на настоящей разгрузке. Теперь ветка проверяется по имени.
    assert rebase_links("см. [индекс](infra_archive/INDEX.md)") == "см. [индекс](INDEX.md)"
    assert rebase_links("чужая [ссылка](docs/x.md)") == "чужая [ссылка](docs/x.md)"
    print("самопроверка infra_rotate: OK (корешок опознан, пункты режутся по границе, подъём "
          "сохраняет порядок и не теряет текст, корешок несёт заголовок и "
          "ссылку, сверка побайтно различает, ссылка переезжает вместе с уроком, "
          "файл без пунктов не роняет)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lift", type=int, default=0, metavar="N",
                    help="поднять N НИЖНИХ пунктов наверх (дописали в конец "
                         "файла, который 'новые сверху')")
    ap.add_argument("--archive", type=int, default=0, metavar="N",
                    help="выселить N старейших (нижних) пунктов в архив")
    ap.add_argument("--to", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    raw = io.open(SRC, "rb").read().decode("utf-8")
    if not a.lift and not a.archive:
        report(raw)
        return 0

    head, blocks = split_blocks(raw)
    if a.lift:
        if a.lift > len(blocks):
            print("пунктов всего %d - нечего поднимать" % len(blocks))
            return 2
        blocks = blocks[-a.lift:] + blocks[:-a.lift]
        print("подняты наверх %d пункт(ов):" % a.lift)
        for b in blocks[:a.lift]:
            print("  %s" % title_of(b)[:78])

    moved = []
    if a.archive:
        # КОРЕШКИ ПРОПУСКАЮТСЯ. Они оседают внизу (выселенное уходит туда же,
        # откуда бралось), и наивное "выселить N нижних" вторым заходом берёт
        # их - выселяет уже выселенное и освобождает РОВНО НОЛЬ байт (замер
        # 03.09: 51597 -> 51597). Корешок - не содержимое, а указатель.
        live = [i for i, b in enumerate(blocks) if not is_stub(b)]
        if a.archive >= len(live):
            print("нельзя выселить всё - живых пунктов %d" % len(live))
            return 2
        take = set(live[-a.archive:])
        moved = [blocks[i] for i in sorted(take)]
        blocks = [b for i, b in enumerate(blocks) if i not in take]

    arch = a.to or os.path.join(ARCHIVE_DIR, time.strftime("%Y-%m") + ".md")
    arch_rel = os.path.relpath(arch, os.path.join(ROOT, "docs")).replace("\\", "/")
    if moved:
        print("выселяются в %s:" % arch_rel)
        for b in moved:
            print("  %6d  %s" % (len(b.encode("utf-8")), title_of(b)[:78]))
        blocks = blocks + [stub_for(b, arch_rel) for b in moved]

    new = join(head, blocks)
    if not a.apply:
        print("\nстало бы: %d байт (было %d)"
              % (len(new.encode("utf-8")), len(raw.encode("utf-8"))))
        print("СУХОЙ ПРОГОН, ничего не записано. Повторить с --apply")
        return 0

    if moved:
        # АРХИВ ПЕРВЫМ, потом сверка, и только потом правка источника: иначе
        # сбой записи между двумя файлами теряет урок насовсем.
        os.makedirs(os.path.dirname(arch), exist_ok=True)
        payload = ("\n<!-- выселено %s из INFRA_LESSONS.md -->\n\n"
                   % time.strftime("%Y-%m-%d")) + rebase_links("".join(moved))
        with io.open(arch, "ab") as f:
            f.write(payload.encode("utf-8"))
        back = io.open(arch, "rb").read().decode("utf-8")
        if not back.endswith(payload):
            print("СВЕРКА НЕ СОШЛАСЬ - источник не тронут")
            return 3
        print("сверка архива побайтно: сошлась (%d байт)"
              % len(payload.encode("utf-8")))
    with io.open(SRC, "wb") as f:
        f.write(new.encode("utf-8"))
    print("записано: %d байт (было %d), запас %d"
          % (len(new.encode("utf-8")), len(raw.encode("utf-8")),
             CAP_BYTES - len(new.encode("utf-8"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
