# -*- coding: utf-8 -*-
"""КОМПИЛИРУЕТСЯ ЛИ ТО, ЧТО КОММИТИТСЯ. Самая дешёвая проверка из всех возможных.

ЗАЧЕМ (17.09.2026, поймано набором самопроверок через полтора часа после поломки).
Я вставлял клапан `rank:ok` хвостовым комментарием в двенадцать мест разом, и в одном
строка оказалась началом МНОГОСТРОЧНОГО выражения:

    for s, leg in sorted(plank.items(), key=lambda kv: -kv[1]["..."] # rank:ok - ...):

Комментарий съел продолжение, скобка осталась незакрытой, файл перестал разбираться.
Preflight этого не увидел: он проверяет ASCII-математику, таблицы, карточки, ссылки -
всё, кроме того, что файл вообще является питоном. Поломка прожила полтора часа и
была поймана только набором самопроверок, который идёт ПОСЛЕ коммита и стоит 160 с.

ЧТО ЗДЕСЬ. Разбор синтаксиса (ast.parse) без исполнения. По умолчанию - только файлы
ГОТОВЯЩЕГОСЯ коммита, это сотые доли секунды; --all разбирает все 513 скриптов за
2.6 с. Проверка ЖЁСТКАЯ по построению: синтаксическая ошибка не бывает спорной.

ЛОВУШКА, НА КОТОРОЙ ЭТА ПРОВЕРКА ЧУТЬ НЕ СОВРАЛА САМА: пять файлов репозитория несут
BOM (U+FEFF), и ast.parse по строке, прочитанной как utf-8, падает на них с "invalid
non-printable character" - хотя питон их импортирует прекрасно. Читать надо utf-8-sig,
иначе прибор объявил бы сломанными пять исправных файлов в первый же запуск.

    python -X utf8 scripts/syntax_gate.py --staged
    python -X utf8 scripts/syntax_gate.py --all
    python -X utf8 scripts/syntax_gate.py --self-test
"""
import argparse
import ast
import glob
import io
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def check_file(path: str) -> str:
    """Пустая строка - разобралось; иначе текст ошибки с номером строки."""
    try:
        # utf-8-sig, а не utf-8: BOM не ошибка, см. докстринг
        src = io.open(path, encoding="utf-8-sig").read()
    except Exception as exc:                                   # noqa: BLE001
        return "не прочитан: %s" % str(exc)[:80]
    try:
        ast.parse(src, filename=path)
    except SyntaxError as exc:
        return "строка %s: %s" % (exc.lineno, exc.msg)
    except Exception as exc:                                   # noqa: BLE001
        return "%s: %s" % (type(exc).__name__, str(exc)[:80])
    return ""


def staged_python(root: str = ROOT) -> list:
    """Питоновские файлы ГОТОВЯЩЕГОСЯ коммита. Удалённые пропускаются."""
    try:
        p = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
                           cwd=root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
    except Exception:                                          # noqa: BLE001
        return []
    out = []
    for ln in (p.stdout or "").splitlines():
        ln = ln.strip()
        if ln.endswith(".py") and os.path.exists(os.path.join(root, ln)):
            out.append(os.path.join(root, ln))
    return out


def audit(paths) -> list:
    return [{"file": os.path.relpath(p, ROOT).replace("\\", "/"), "error": e}
            for p, e in ((p, check_file(p)) for p in paths) if e]


def render(rows: list, total: int) -> str:
    """table:ok - перечень сломанных файлов, а не сравнение двух рук прогона."""
    if not rows:
        return "СИНТАКСИС: разобрано %d файлов, сломанных нет%s" % (total, chr(10))
    L = ["СИНТАКСИС: сломанных файлов %d из %d" % (len(rows), total), ""]
    for r in rows:
        L.append("  %-44s %s" % (r["file"], r["error"]))
    L += ["",
          "ЧИНИТЬ ДО КОММИТА. Синтаксическая ошибка не бывает спорной, и стоит она",
          "дороже, чем кажется: 17.09 хвостовой комментарий, вставленный в начало",
          "многострочного выражения, съел продолжение строки и прожил полтора часа -",
          "preflight проверял всё, кроме того, что файл является питоном."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        good = os.path.join(tmp, "good.py")
        io.open(good, "w", encoding="utf-8").write("x = sorted([1, 2])" + chr(10))
        bad = os.path.join(tmp, "bad.py")
        io.open(bad, "w", encoding="utf-8").write(
            "for a in sorted(xs, key=lambda k: k[0] # хвост съел скобку):" + chr(10)
            + "    pass" + chr(10))
        bom = os.path.join(tmp, "bom.py")
        io.open(bom, "w", encoding="utf-8-sig").write("y = 1" + chr(10))
        assert not check_file(good), check_file(good)
        assert check_file(bad), "незакрытая скобка обязана ловиться"
        # BOM - НЕ ОШИБКА: пять файлов репозитория несут его и прекрасно импортируются
        assert not check_file(bom), check_file(bom)
        rows = audit([good, bad, bom])
        assert len(rows) == 1, rows
        txt = render(rows, 3)
        assert "сломанных файлов 1 из 3" in txt, txt
        assert "сломанных нет" in render([], 3)
    print("самопроверка syntax_gate: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--staged", action="store_true", help="только файлы коммита")
    ap.add_argument("--all", action="store_true", help="все scripts/*.py")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    paths = (sorted(glob.glob(os.path.join(ROOT, "scripts", "*.py")))
             if a.all or not a.staged else staged_python())
    rows = audit(paths)
    if not a.quiet or rows:
        print(render(rows, len(paths)), end="")
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
