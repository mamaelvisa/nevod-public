# -*- coding: utf-8 -*-
"""Поиск ТИХИХ запасных путей - отказов, которые выглядят как осторожность.

ПОВОД (08.08.2026). Сайзинг воркеров «по окну» не сработал ни разу с
момента появления: поиск окна требовал точного совпадения дат, не находил
ничего, возвращал None, и подставлялись слепые 12 ГБ на воркер. Ничего не
падало и ничего не логировалось - ведь запасной путь вернул БОЛЬШЕЕ число,
а это выглядит как осторожность. Ферма месяц держала вчетверо меньше
воркеров, чем могла.

Класс ошибки: код обрабатывает сбой, подставляя умолчание, и НЕ говорит об
этом. Отказ становится неотличим от нормальной работы. Такой баг не ловится
ни тестами на падение, ни чтением логов - логов нет.

ЧТО ИЩЕТСЯ:
    ГЛУХОЙ EXCEPT   except ...: тело без log/print/raise/warn, только
                    return/pass/continue - сбой проглочен молча;
    НЕМОЙ ФОЛБЭК    if not X: return <литерал> - подстановка умолчания без
                    единого слова о том, что она случилась.

ЧТО ЭТО НЕ ЗНАЧИТ. Найденное - НЕ список багов. Проглотить исключение часто
правильно (разбор чужого файла, необязательная метрика). Вопрос всегда один:
если этот путь сработает молча, СМОЖЕТ ли кто-нибудь об этом узнать? Список
для того, чтобы задать его адресно, а не чтобы чинить всё подряд.

  python -X utf8 scripts/silent_fallback_audit.py
  python -X utf8 scripts/silent_fallback_audit.py --paths scripts/walk_forward.py
"""
from __future__ import annotations

import argparse
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Лаборатория не читает движок (CLAUDE.md), и его тихие пути - не её епархия.
SKIP_DIRS = ("engine", "__pycache__", "logic", "framework")

SPEAKS = ("log", "print", "warn", "_log", "logger", "logging", "raise",
          "alert", "stderr")

# Пути, где тихий фолбэк дороже всего: они дают ЧИСЛА, по которым
# принимаются решения о деньгах и о нагрузке.
CRITICAL = ("fleet", "walk_forward", "search_space", "catalog", "provenance",
            "tick_cache", "dispatch", "queue_store", "basket", "seismo")


def _speaks(node: ast.AST) -> bool:
    for n in ast.walk(node):
        if isinstance(n, ast.Raise):
            return True
        name = ""
        if isinstance(n, ast.Call):
            f = n.func
            name = (getattr(f, "id", "") or getattr(f, "attr", "") or "")
        if name and any(s in name.lower() for s in SPEAKS):
            return True
    return False


def scan(path: str) -> list[dict]:
    try:
        src = open(path, encoding="utf-8", errors="replace").read()
        tree = ast.parse(src)
    except Exception:                                        # noqa: BLE001
        return []
    lines = src.splitlines()
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue
        if _speaks(node):
            continue
        # тело только из return/pass/continue - именно тихая подстановка
        kinds = {type(s).__name__ for s in node.body}
        if not kinds <= {"Return", "Pass", "Continue", "Assign", "Expr"}:
            continue
        ret = next((s for s in node.body if isinstance(s, ast.Return)), None)
        val = ""
        if ret is not None and ret.value is not None:
            try:
                val = ast.unparse(ret.value)[:40]
            except Exception:                                # noqa: BLE001
                val = "?"
        elif ret is not None:
            val = "None"
        out.append({"line": node.lineno,
                    "returns": val,
                    "src": lines[node.lineno - 1].strip()[:60]})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--paths", nargs="*", default=None)
    ap.add_argument("--all", action="store_true",
                    help="показать и некритичные модули")
    a = ap.parse_args()

    files = []
    if a.paths:
        files = [os.path.join(ROOT, p) for p in a.paths]
    else:
        for d in ("scripts", "python_bridge"):
            for root, dirs, names in os.walk(os.path.join(ROOT, d)):
                dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
                files += [os.path.join(root, n) for n in names if n.endswith(".py")]

    total = 0
    by_file = []
    for p in sorted(files):
        rel = os.path.relpath(p, ROOT)
        crit = any(c in rel.lower() for c in CRITICAL)
        if not crit and not a.all and not a.paths:
            continue
        hits = scan(p)
        if not hits:
            continue
        total += len(hits)
        by_file.append((rel, crit, hits))

    by_file.sort(key=lambda t: -len(t[2]))
    for rel, crit, hits in by_file:
        print(f"\n{rel}  ({len(hits)} тихих)" + ("   <-- решает числами" if crit else ""))
        for h in hits[:6]:
            print(f"   :{h['line']:<5} возвращает {h['returns'] or '-':<22} {h['src']}")
        if len(hits) > 6:
            print(f"   ... и ещё {len(hits) - 6}")

    print(f"\nВСЕГО ТИХИХ ЗАПАСНЫХ ПУТЕЙ: {total} в {len(by_file)} файлах")
    print("\nЭто НЕ список багов. Вопрос к каждому один: если этот путь")
    print("сработает молча, сможет ли кто-нибудь об этом узнать? Там, где")
    print("ответ «нет», а число уходит в решение - там и живёт следующий")
    print("сайзинг, который не работал месяц.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
