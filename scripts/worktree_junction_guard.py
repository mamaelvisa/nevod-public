# -*- coding: utf-8 -*-
"""СТЫК ВНУТРИ WORKTREE - МИНА: сканер и обезвреживатель.

ЦЕНА, КОТОРОЙ ОПЛАЧЕНО (18.09.2026, docs/INFRA_LESSONS.md). Для сравнения двух
версий движка заведён git worktree, а внутрь положен junction на настоящий
tick_cache - иначе прогон не видел лент. По окончании worktree убран штатно:
git worktree remove --force, следом rd /s /q. Обе команды пошли ПО СТЫКУ и
удалили НАСТОЯЩИЕ файлы - 17 символов лент, от AUDCAD до EURNZD.

ПОЧЕМУ ЭТО НЕ ЛОВИТСЯ САМО. Для git стык - обычный подкаталог, а --force создан
ровно затем, чтобы сносить подкаталоги не спрашивая. Предупреждения не будет.
Хуже того, чистку worktree умеет запускать и сама обвязка, без человека.

ЧТО НАШЛОСЬ 19.09, КОГДА УРОК ПРЕВРАТИЛИ В ПРИБОР: в мёртвом worktree
(последняя правка 594 часа назад) лежало 304 стыка - 271 на настоящий
run_catalog, то есть на ВСЕ карточки проекта, 31 на D:/Nevod_tick_cache и 2 на
архив каталога. Мина была крупнее той, что уже взорвалась: ленты лежали на
ферме, а карточки - нигде.

ЧТО ДЕЛАЕТ ПРИБОР:
  --scan     перечисляет стыки внутри worktree, которые указывают НАРУЖУ;
  --defuse   снимает их поштучно (rmdir по стыку снимает только стык) и после
             КАЖДОГО снятия проверяет, что цель на месте; при первой пропаже
             цели останавливается, не трогая остальные;
  --strict   провал кодом возврата, если мины есть (для preflight).

ГРАНИЦА: прибор смотрит только каталоги-стыки и символические ссылки на
каталоги. Жёсткая ссылка на ФАЙЛ этой проверкой не ловится и такой опасности не
несёт - удаление жёсткой ссылки не трогает содержимое, пока жива вторая.

    python -X utf8 scripts/worktree_junction_guard.py --scan
    python -X utf8 scripts/worktree_junction_guard.py --defuse <путь worktree>
    python -X utf8 scripts/worktree_junction_guard.py --strict --quiet
"""
from __future__ import annotations

import argparse
import os
import stat
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = ("__pycache__", "node_modules", ".mypy_cache", ".pytest_cache")


def _is_junction(path: str) -> bool:
    """Каталог-стык или символическая ссылка на каталог.

    ПРИЗНАК ВЗЯТ У СИСТЕМЫ, А НЕ ВЫВЕДЕН. Первая редакция считала стыком каталог,
    у которого realpath не равен abspath, и самопроверка тут же её уронила: в
    ВОСЬМИТОЧЕЧНОМ пути (tempfile отдаёт C:/Users/836D~1/...) realpath раскрывает
    короткое имя в длинное, и стыком оказывался КАЖДЫЙ каталог. Это ровно тот
    промах, ради которого заведено правило спрашивать источник: признак
    "адреса различаются" отвечает на вопрос "путь записан иначе", а не на вопрос
    "это точка повторного разбора". Настоящий признак у Windows один -
    FILE_ATTRIBUTE_REPARSE_POINT.
    """
    if not os.path.isdir(path):
        return False
    if os.path.islink(path):
        return True
    if os.name == "nt":
        try:
            st = os.lstat(path)
        except OSError:
            return False
        return bool(getattr(st, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return False


def worktrees(root: str = ROOT) -> list:
    """Все worktree КРОМЕ главного дерева: главное дерево удалять никто не будет,
    и его стыки на D: - штатное устройство хранилища, а не мина."""
    out = []
    bundled = os.path.join(root, ".claude", "worktrees")
    if os.path.isdir(bundled):
        for n in sorted(os.listdir(bundled)):
            p = os.path.join(bundled, n)
            if os.path.isdir(p):
                out.append(p)
    try:
        r = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=root,
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        for ln in (r.stdout or "").splitlines():
            if not ln.startswith("worktree "):
                continue
            p = os.path.abspath(ln.split(" ", 1)[1])
            if os.path.normcase(p) == os.path.normcase(os.path.abspath(root)):
                continue  # главное дерево
            if os.path.isdir(p) and all(os.path.normcase(p) != os.path.normcase(q) for q in out):
                out.append(p)
    except Exception:
        pass
    return out


def mines_in(wt: str) -> list:
    """Стыки внутри одного worktree, указывающие за его пределы."""
    found = []
    # база берётся через realpath: восьмиточечное короткое имя в пути
    # иначе делает "внутренний" стык внешним и наоборот
    base = os.path.normcase(os.path.realpath(wt))
    for dp, dn, _fn in os.walk(wt):
        keep = []
        for d in dn:
            q = os.path.join(dp, d)
            if _is_junction(q):
                real = os.path.realpath(q)
                # стык ВНУТРЬ себя же безопасен: удаление съест то, что и так
                # принадлежит worktree
                if not os.path.normcase(real).startswith(base):
                    found.append((q, real))
            elif d not in SKIP_DIRS:
                keep.append(d)
        dn[:] = keep
    return found


def scan(root: str = ROOT) -> list:
    out = []
    for wt in worktrees(root):
        m = mines_in(wt)
        if m:
            out.append((wt, m))
    return out


def defuse(wt: str) -> tuple:
    """Снять стыки поштучно, сверяя цель после КАЖДОГО снятия.

    Порядок именно такой, а не "снять все, потом проверить": если снятие всё же
    пойдёт по стыку, остановиться надо на первой цели, а не на трёхсотой.
    """
    done, fail = 0, []
    for q, real in mines_in(wt):
        try:
            os.rmdir(q)
        except OSError as e:
            fail.append((q, "rmdir отказал: %s" % e))
            continue
        if not os.path.isdir(real):
            fail.append((q, "ЦЕЛЬ ИСЧЕЗЛА: %s" % real))
            break
        done += 1
    return done, fail


def render(found: list) -> str:
    if not found:
        return "стыков наружу внутри worktree нет"
    L = ["МИНЫ: стыки внутри worktree, указывающие НАРУЖУ", "",
         "Удаление такого worktree штатной командой (git worktree remove --force,",
         "rd /s /q, чистка обвязкой) пойдёт ПО СТЫКУ и сотрёт настоящие данные.", ""]
    for wt, m in found:
        L.append("  %s: %d" % (os.path.relpath(wt, ROOT), len(m)))
        for q, real in m[:5]:
            L.append("      %s -> %s" % (os.path.relpath(q, wt), real))
        if len(m) > 5:
            L.append("      ... ещё %d" % (len(m) - 5))
    L += ["", "СНЯТЬ: python -X utf8 scripts/worktree_junction_guard.py --defuse <worktree>"]
    return chr(10).join(L)


def self_test() -> int:
    bad = []
    tmp = tempfile.mkdtemp(prefix="wtjg_")
    try:
        target = os.path.join(tmp, "real_data")
        os.makedirs(target)
        with open(os.path.join(target, "tape.txt"), "w", encoding="utf-8") as f:
            f.write("ценные данные")
        wt = os.path.join(tmp, "worktree")
        os.makedirs(os.path.join(wt, "sub"))
        link = os.path.join(wt, "sub", "cache")
        made = False
        if os.name == "nt":
            # БЕЗ text=True: mklink пишет в кодировке консоли (OEM), и декодер
            # utf-8 роняет поток-читатель шумным UnicodeDecodeError, хотя код
            # возврата верен. Нужен только код возврата.
            r = subprocess.run(["cmd", "/c", "mklink", "/J", link, target],
                               capture_output=True)
            made = (r.returncode == 0)
        if not made:
            try:
                os.symlink(target, link, target_is_directory=True)
                made = True
            except OSError:
                pass
        if not made:
            print("САМОПРОВЕРКА worktree_junction_guard: ПРОПУЩЕНА "
                  "(стык не создаётся, нет прав)")
            return 0
        # 1. сканер ВИДИТ стык наружу
        m = mines_in(wt)
        if len(m) != 1:
            bad.append("сканер нашёл %d стыков, ожидался 1" % len(m))
        # 2. стык ВНУТРЬ себя же миной не считается
        inner = os.path.join(wt, "sub", "selfish")
        ok_inner = False
        if os.name == "nt":
            ok_inner = subprocess.run(["cmd", "/c", "mklink", "/J", inner,
                                       os.path.join(wt, "sub")],
                                      capture_output=True).returncode == 0
        if ok_inner and len(mines_in(wt)) != 1:
            bad.append("стык внутрь worktree засчитан как мина")
        # 3. снятие убирает СТЫК и не трогает ЦЕЛЬ - то самое, ради чего прибор
        done, fail = defuse(wt)
        if done != 1 or fail:
            bad.append("снятие: done=%d fail=%s" % (done, fail))
        if os.path.exists(link):
            bad.append("стык остался на месте после снятия")
        if not os.path.isfile(os.path.join(target, "tape.txt")):
            bad.append("СНЯТИЕ СЪЕЛО ЦЕЛЬ - прибор опаснее того, от чего стережёт")
        # 4. после снятия сканер чист
        if mines_in(wt):
            bad.append("после снятия сканер всё ещё видит мину")
    finally:
        # свой мусор убираем ТОЛЬКО когда стыков в нём уже нет - ровно тот урок
        try:
            import shutil
            if not mines_in(tmp):
                shutil.rmtree(tmp, ignore_errors=True)
        except Exception:
            pass
    if bad:
        print("САМОПРОВЕРКА worktree_junction_guard: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА worktree_junction_guard: OK (стык наружу виден, стык внутрь "
          "миной не считается, снятие убирает стык и не трогает цель)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--defuse", metavar="WORKTREE")
    ap.add_argument("--strict", action="store_true", help="мины -> код возврата 1")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.defuse:
        done, fail = defuse(a.defuse)
        print("снято стыков: %d" % done)
        for q, m in fail:
            print("  ОТКАЗ %s: %s" % (q, m))
        return 1 if fail else 0
    found = scan()
    if not a.quiet or found:
        print(render(found))
    return 1 if (found and a.strict) else 0


if __name__ == "__main__":
    sys.exit(main())
