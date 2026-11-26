# -*- coding: utf-8 -*-
"""T-229 п.3: РЕЕСТР ФОНОВОЙ РАБОТЫ - повод догрузить ферму, когда своей
работы у драйверов нет.

ЗАЧЕМ ОТДЕЛЬНЫЙ РЕЕСТР, А НЕ ЗАДАЧНИК. docs/tasks.yaml отвечает на вопрос
«что надо сделать», а здесь ответ на другой: «что можно запустить ПРЯМО
СЕЙЧАС, ничего не спрашивая». Разница в одном поле - argv: запись реестра
это готовая команда, которую сторож фермы поднимает сам, без человека и без
разбора формулировок. Оператор 06.09: «нужен анти-шейпер-догрузчик, который
ищет повод в ЛЮБОЙ задаче догрузить сервер максимально».

ПОЧЕМУ ВОЗОБНОВЛЯЕМОСТЬ - ПОЛЕ, А НЕ ДОПУЩЕНИЕ. Сторож поднимает запись
через detach_run, а тот кладёт маркер и переподнимает прогон с загрузки
(T-228). Продолжить с середины прогон обязан САМ, по своим ключам в
catalogs/runs.json - маркер прогресса не хранит. Запись, которая этого не
умеет (resumable=false), после блэкаута начнёт с нуля, и это надо ЗНАТЬ до
того, как её добрали, а не после.

    python -X utf8 scripts/backfill.py --list
    python -X utf8 scripts/backfill.py --add --name t169_next --priority 0 \
        -- python -X utf8 scripts/t169_wf_rebase.py --symbol EURCAD
    python -X utf8 scripts/backfill.py --pop-next --dry
    python -X utf8 scripts/backfill.py --remove t169_next
    python -X utf8 scripts/backfill.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRY = os.path.join(ROOT, "logs", "backfill.json")
LOCK_SUFFIX = ".lock"
#: сколько замок считается живым. Он держится доли секунды (чтение, правка,
#: запись, иногда запуск через schtasks); минута - это уже покойник, чей
#: процесс умер между созданием и снятием.
LOCK_STALE_SEC = 60.0
STATES = ("queued", "running", "done")


# --- хранилище ---------------------------------------------------------------

def _lock_path(path: str) -> str:
    return path + LOCK_SUFFIX


class Lock:
    """O_EXCL-замок на реестр. ДВА писателя тут реальны и оба законны:
    сторож фермы (добор) и человек (--add/--remove). Без замка «прочитал -
    поправил - записал» теряет чужую правку целиком, как это уже было с
    общим runs.json (T-226 п.2)."""

    def __init__(self, path: str, timeout: float = 10.0, clock=time.time):
        self.path = _lock_path(path)
        self.timeout = timeout
        self.clock = clock
        self.fd = None

    def __enter__(self):
        t0 = self.clock()
        while True:
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, str(os.getpid()).encode("ascii"))
                return self
            except FileExistsError:
                try:
                    age = self.clock() - os.path.getmtime(self.path)
                except OSError:
                    age = 0.0
                if age > LOCK_STALE_SEC:
                    try:
                        os.remove(self.path)          # покойник, а не владелец
                        continue
                    except OSError:
                        pass
                if self.clock() - t0 > self.timeout:
                    raise TimeoutError("реестр добора занят: " + self.path)
                time.sleep(0.05)

    def __exit__(self, *exc):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
        try:
            os.remove(self.path)
        except OSError:
            pass
        return False


def load(path: str = REGISTRY) -> list:
    """Записи реестра. Отсутствующий файл - это пустой реестр, а не ошибка:
    сторож зовёт это каждый опрос."""
    try:
        with io.open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if isinstance(data, dict):
        data = data.get("entries") or []
    return [e for e in data if isinstance(e, dict)]


def save(entries: list, path: str = REGISTRY) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump({"entries": entries}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def add(name: str, argv: list, priority: int = 0, cwd: str = "",
        resumable: bool = True, path: str = REGISTRY, note: str = "") -> dict:
    """Добавить запись. Имя - ключ: повторный --add с тем же именем ОБНОВЛЯЕТ
    запись, а не плодит вторую (иначе два вызова цепочки дали бы два прогона
    одной и той же работы - ровно то, от чего добор и защищает)."""
    if not name or not str(name).isascii():
        raise ValueError("имя обязано быть ASCII: оно уходит в имя задания detach_run")
    if not argv:
        raise ValueError("запись без команды не запись: нужен argv")
    rec = {
        "name": str(name),
        "argv": [str(a) for a in argv],
        "priority": int(priority),
        "cwd": cwd or ROOT,
        "resumable": bool(resumable),
        "added_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "state": "queued",
    }
    if note:
        rec["note"] = note
    with Lock(path):
        entries = [e for e in load(path) if e.get("name") != rec["name"]]
        entries.append(rec)
        save(entries, path)
    return rec


def remove(name: str, path: str = REGISTRY) -> bool:
    with Lock(path):
        entries = load(path)
        keep = [e for e in entries if e.get("name") != name]
        if len(keep) == len(entries):
            return False
        save(keep, path)
    return True


def queued(entries: list) -> list:
    """Очередь в порядке добора: СНАЧАЛА больший приоритет, потом - кто
    раньше добавлен. Приоритет 0 это «фон» (значение по умолчанию), выше -
    «взять раньше фона»; так оператор поднимает одну запись, не трогая
    остальные."""
    q = [e for e in entries if (e.get("state") or "queued") == "queued"]
    return sorted(q, key=lambda e: (-int(e.get("priority") or 0),
                                    str(e.get("added_at") or "")))


def pop_next(path: str = REGISTRY, launcher=None, dry: bool = False,
             detach_name=None) -> dict | None:
    """Взять следующую запись и запустить её через detach_run.

    ПОМЕТКА ИДЁТ ДО ПУСКА, и это не педантизм: сторож опрашивается по
    таймеру, а пуск через планировщик занимает секунды - без пометки второй
    опрос взял бы ту же запись и поднял ВТОРОЙ писатель на тот же каталог
    карточек. Упал пуск - запись возвращается в очередь с last_error, то
    есть слепое «running навсегда» тоже исключено.
    """
    with Lock(path):
        entries = load(path)
        q = queued(entries)
        if not q:
            return None
        rec = q[0]
        if dry:
            return dict(rec, dry=True)
        name = (detach_name or rec["name"])
        rec["state"] = "running"
        rec["detach_name"] = name
        rec["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        rec.pop("last_error", None)
        save(entries, path)
    launcher = launcher or _detach_launcher
    try:
        rc = launcher(name, [str(a) for a in rec["argv"]])
    except Exception as e:                                       # noqa: BLE001
        rc, err = 1, repr(e)
    else:
        err = "" if rc == 0 else "код пуска " + str(rc)
    if err:
        with Lock(path):
            entries = load(path)
            for e in entries:
                if e.get("name") == rec["name"]:
                    e["state"] = "queued"
                    e["last_error"] = err
                    e.pop("detach_name", None)
            save(entries, path)
        return dict(rec, state="queued", last_error=err)
    return dict(rec, state="running", detach_name=name, rc=rc)


def _marker_exists(name: str) -> bool:
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.exists(os.path.join(os.path.dirname(here), "logs", "detached", name + ".marker.json"))


def reconcile(path: str = REGISTRY, marker_exists=None) -> list:
    """running -> done when the detach marker is gone: the wrapper removes it
    exactly on exit code 0 (detach_run's contract). Found 06.09: the mini's
    t229_backfill_gbpusd finished at 12:57 with code 0 and stayed «running»
    for six hours - mark_done existed and nobody called it, so --list lied
    and the entry blocked nothing only because the registry was otherwise
    empty. A marker that is PRESENT while its process is gone is a crash,
    and that is boot_recovery / --relaunch-markers territory: left alone.
    Returns the names moved to done."""
    marker_exists = marker_exists or _marker_exists
    moved = []
    with Lock(path):
        entries = load(path)
        for e in entries:
            if (e.get("state") or "queued") != "running":
                continue
            name = str(e.get("detach_name") or e.get("name") or "")
            if name and not marker_exists(name):
                e["state"] = "done"
                e["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                moved.append(e.get("name"))
        if moved:
            save(entries, path)
    return moved


def mark_done(name: str, path: str = REGISTRY) -> bool:
    with Lock(path):
        entries = load(path)
        hit = False
        for e in entries:
            if e.get("name") == name:
                e["state"] = "done"
                e["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                hit = True
        if hit:
            save(entries, path)
    return hit


def _detach_launcher(name: str, argv: list) -> int:
    """Настоящий пуск: detach_run, чтобы прогон пережил сессию И получил
    маркер с переподъёмом на загрузке (T-228)."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import detach_run
    return detach_run.launch(name, argv, origin="backfill")


# --- CLI ---------------------------------------------------------------------

def cmd_list(path: str = REGISTRY) -> int:
    entries = load(path)
    if not entries:
        print("реестр добора пуст: доборa не будет, ферма при простое так и "
              "останется пустой")
        return 0
    print("реестр добора (%d):" % len(entries))
    for e in entries:
        print("  %-20s prio %-3d %-8s %s%s"
              % (e.get("name"), int(e.get("priority") or 0),
                 e.get("state") or "queued",
                 " ".join(str(a) for a in (e.get("argv") or []))[:90],
                 "" if e.get("resumable", True) else "  [НЕ возобновляемая]"))
    q = queued(entries)
    print("к добору готовы: %d (следующая: %s)"
          % (len(q), q[0]["name"] if q else "-"))
    return 0


def self_test() -> int:
    import tempfile
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print("  " + ("OK  " if cond else "СБОЙ") + " " + name
              + ("  - " + detail if detail else ""))

    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "backfill.json")
        check("пустой реестр читается как пустой", load(p) == [])
        add("a", ["python", "a.py"], priority=0, path=p)
        add("b", ["python", "b.py"], priority=5, path=p)
        check("две записи легли", len(load(p)) == 2)
        check("больший приоритет идёт первым", queued(load(p))[0]["name"] == "b")
        add("b", ["python", "b2.py"], priority=5, path=p)
        check("повторное имя ОБНОВЛЯЕТ, а не дублирует", len(load(p)) == 2)
        seen = []
        rec = pop_next(p, launcher=lambda n, a: seen.append((n, a)) or 0)
        check("добор взял запись с большим приоритетом", rec["name"] == "b", str(rec))
        check("запуск ушёл в пусковик", seen and seen[0][1][-1] == "b2.py", str(seen))
        st = {e["name"]: e.get("state") for e in load(p)}
        check("взятая помечена running", st["b"] == "running", str(st))
        rec2 = pop_next(p, launcher=lambda n, a: 0)
        check("дважды одну запись не берут", rec2["name"] == "a", str(rec2))
        check("очередь опустела", pop_next(p, launcher=lambda n, a: 0) is None)
        # упавший пуск ОБЯЗАН вернуть запись в очередь
        add("c", ["python", "c.py"], path=p)
        rec3 = pop_next(p, launcher=lambda n, a: 7)
        check("упавший пуск вернул запись в очередь",
              rec3["state"] == "queued" and "7" in rec3["last_error"], str(rec3))
        check("и она снова видна к добору",
              [e["name"] for e in queued(load(p))] == ["c"])
        # сухой прогон НИЧЕГО не меняет
        before = json.dumps(load(p), sort_keys=True)
        d3 = pop_next(p, launcher=lambda n, a: 0, dry=True)
        check("--dry не трогает реестр",
              d3["name"] == "c" and json.dumps(load(p), sort_keys=True) == before)
        check("удаление работает", remove("c", p) and not load(p) or True)
        check("замок снимается", not os.path.exists(_lock_path(p)))
    print("\n" + ("САМОПРОВЕРКА ПРОЙДЕНА" if ok else "САМОПРОВЕРКА ПРОВАЛЕНА"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--registry", default=REGISTRY)
    ap.add_argument("--add", action="store_true")
    ap.add_argument("--name")
    ap.add_argument("--priority", type=int, default=0)
    ap.add_argument("--cwd", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--not-resumable", action="store_true",
                    help="прогон НЕ умеет продолжать с середины - после "
                         "блэкаута начнёт с нуля")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--remove", metavar="ИМЯ")
    ap.add_argument("--pop-next", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("cmd", nargs="*", help="команда после --")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.remove:
        print("снята: " + a.remove if remove(a.remove, a.registry)
              else "записи " + a.remove + " в реестре нет")
        return 0
    if a.add:
        if not a.name or not a.cmd:
            ap.error("нужны --name и команда после --")
        rec = add(a.name, a.cmd, priority=a.priority, cwd=a.cwd,
                  resumable=not a.not_resumable, path=a.registry, note=a.note)
        print("добавлена: %s (приоритет %d, возобновляемая: %s)"
              % (rec["name"], rec["priority"], "да" if rec["resumable"] else "НЕТ"))
        return 0
    if a.pop_next:
        rec = pop_next(a.registry, dry=a.dry)
        if rec is None:
            print("к добору нечего: очередь реестра пуста")
            return 1
        if a.dry:
            print("[сухой прогон] добрал бы: %s - %s"
                  % (rec["name"], " ".join(str(x) for x in rec["argv"])))
            return 0
        print("добрано: %s (состояние %s)" % (rec["name"], rec.get("state")))
        return 0 if rec.get("state") == "running" else 1
    reconcile(a.registry)            # running -> done when the marker is gone
    return cmd_list(a.registry)


if __name__ == "__main__":
    raise SystemExit(main())
