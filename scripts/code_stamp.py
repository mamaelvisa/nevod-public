# -*- coding: utf-8 -*-
"""НА КАКОМ КОДЕ ИДЁТ ЖИВОЙ ПРОЦЕСС - и не разошёлся ли он с деревом.

ЗАЧЕМ (T-325). Правка файла НЕ ДОГОНЯЕТ процесс, который его уже прочитал, и это в
проекте случалось столько раз, что стало отдельным классом:

  * 15.09: сервер очереди прожил 19.3 часа со старым кодом, и правка пула не давала
    эффекта, пока его не перезапустили;
  * 17.09 вечером: пять клиентов подачи шли, пока драйвер под ними правился трижды;
    числа они считали по коду, которого в дереве уже не было.

ДВА СПОСОБА УЗНАТЬ, И ОБА ЗДЕСЬ, потому что у каждого своя слепота:

  ШТАМП (точный). Процесс при старте сам записывает sha256 своего файла и core_sha
  пакета python_bridge в logs/code_stamps.jsonl. Сверка потом точная: тот же файл или
  другой. Слепота: работает только у тех, кто штамп поставил.

  ВРЕМЯ (грубый, но всеобщий). Файл драйвера изменён ПОЗЖЕ, чем процесс стартовал ->
  процесс идёт на старом коде. Ничего не требует от процесса и потому ловит всех, в
  том числе чужие сессии. Слепота: `touch` без изменения содержимого даст ложную
  тревогу, а правка ДО старта, но после импорта - ложное "чисто". Поэтому время
  отвечает "ПОДОЗРЕНИЕ", а не "расхождение", и так и печатается.

ЧЕГО ЭТОТ ПРИБОР НЕ ДЕЛАЕТ: он не убивает и не перезапускает. Решение о перезапуске
стоит денег (посчитанные задания теряются), и принимает его человек или процедура,
знающая цену.

    python -X utf8 scripts/code_stamp.py                 # таблица живых
    python -X utf8 scripts/code_stamp.py --stamp <файл>  # поставить штамп (зовёт драйвер)
    python -X utf8 scripts/code_stamp.py --self-test
"""
import argparse
import hashlib
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAMPS = os.path.join(ROOT, "logs", "code_stamps.jsonl")

#: файлы пакета, по которым считается core_sha - те, чья правка меняет числа
CORE_GLOB = ("python_bridge/engine", "python_bridge/config.py")


def sha_file(path: str) -> str:
    try:
        return hashlib.sha256(io.open(path, "rb").read()).hexdigest()[:16]
    except Exception:                                          # noqa: BLE001
        return ""


def core_sha(root: str = ROOT) -> str:
    """Отпечаток ядра: сумма по отсортированным файлам, а не по каталогу целиком -
    иначе кэш .pyc и мусор редактора меняли бы отпечаток без правки кода."""
    import glob
    h = hashlib.sha256()
    for base in CORE_GLOB:
        p = os.path.join(root, base)
        files = ([p] if os.path.isfile(p)
                 else sorted(glob.glob(os.path.join(p, "**", "*.py"), recursive=True)))
        for f in files:
            try:
                h.update(os.path.relpath(f, root).replace("\\", "/").encode())
                h.update(io.open(f, "rb").read())
            except Exception:                                  # noqa: BLE001
                continue
    return h.hexdigest()[:16]


def stamp(driver: str, pid: int = 0, root: str = ROOT, path: str = STAMPS) -> dict:
    """ЗАПИСАТЬ ШТАМП. Зовётся драйвером ОДИН раз при старте, до первой работы."""
    rec = {"pid": int(pid or os.getpid()),
           "driver": os.path.relpath(os.path.abspath(driver), root).replace("\\", "/"),
           "driver_sha": sha_file(driver), "core_sha": core_sha(root),
           "started": time.time()}
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "a", encoding="utf-8", newline=chr(10)) as f:
            f.write(json.dumps(rec, ensure_ascii=False) + chr(10))
    except Exception as exc:                                   # noqa: BLE001
        print("[штамп] не записан: %s" % str(exc)[:80], flush=True)
    return rec


def load_stamps(path: str = STAMPS) -> dict:
    """{pid: последний штамп}. Последний выигрывает: pid переиспользуются системой."""
    out = {}
    if not os.path.exists(path):
        return out
    for ln in io.open(path, encoding="utf-8", errors="replace"):
        ln = ln.strip()
        if not ln:
            continue
        try:
            r = json.loads(ln)
        except Exception:                                      # noqa: BLE001
            continue
        if r.get("pid"):
            out[int(r["pid"])] = r
    return out


def live(root: str = ROOT, path: str = STAMPS, procs=None) -> list:
    """Живые питоновские процессы с их вердиктом по коду."""
    if procs is None:
        procs = []
        try:
            import psutil
            me = os.getpid()
            for p in psutil.process_iter(["pid", "name", "cmdline", "create_time"]):
                info = p.info
                if info["pid"] == me:
                    continue
                if not (info["name"] or "").lower().startswith("python"):
                    continue
                cmd = " ".join(info["cmdline"] or [])
                if not cmd:
                    continue
                procs.append((info["pid"], cmd, float(info["create_time"] or 0)))
        except Exception:                                      # noqa: BLE001
            return []
    stamps = load_stamps(path)
    now_core = core_sha(root)
    out = []
    for pid, cmd, started in procs:
        script = ""
        for part in cmd.split():
            if part.endswith(".py"):
                script = part
                break
        if not script:
            continue
        full = script if os.path.isabs(script) else os.path.join(root, script)
        st = stamps.get(pid)
        verdict, why = "чисто", ""
        if st and st.get("driver_sha"):
            if st["driver_sha"] != sha_file(full):
                verdict, why = "РАСХОЖДЕНИЕ", "файл драйвера изменён после старта"
            elif st.get("core_sha") and st["core_sha"] != now_core:
                verdict, why = "РАСХОЖДЕНИЕ", "ядро изменено после старта"
        else:
            try:
                mtime = os.path.getmtime(full)
            except Exception:                                  # noqa: BLE001
                mtime = 0.0
            if mtime and started and mtime > started:
                verdict, why = "ПОДОЗРЕНИЕ", "файл правлен позже старта (штампа нет)"
        out.append({"pid": pid, "script": os.path.basename(script),
                    "age_min": round((time.time() - started) / 60.0, 1) if started else 0.0,
                    "stamped": bool(st), "verdict": verdict, "why": why})
    return out


def render(rows: list) -> str:
    """table:ok - перепись живых процессов машины, а не сравнение двух рук прогона."""
    bad = [r for r in rows if r["verdict"] != "чисто"]
    L = ["КОД ЖИВЫХ ПРОЦЕССОВ: всего %d, со штампом %d, не чисто %d"
         % (len(rows), sum(1 for r in rows if r["stamped"]), len(bad)),
         ""]
    if bad:
        L += ["%-8s %-28s %8s %-13s %s" % ("pid", "драйвер", "мин", "вердикт", "почему"),
              "-" * 78]
        for r in sorted(bad, key=lambda r: -r["age_min"]):
            L.append("%-8d %-28s %8.1f %-13s %s" % (
                r["pid"], r["script"][:28], r["age_min"], r["verdict"], r["why"]))
        L += ["-" * 78, "",
              "ЧИТАТЬ ТАК: РАСХОЖДЕНИЕ - точный ответ по штампу, файл действительно другой.",
              "ПОДОЗРЕНИЕ - грубый ответ по времени: файл правлен позже старта, но правка",
              "могла быть косметической. Перезапуск стоит посчитанных заданий, поэтому",
              "прибор только ГОВОРИТ, а решает человек."]
    else:
        L.append("все живые процессы идут на коде дерева")
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        root = tmp
        os.makedirs(os.path.join(root, "logs"))
        drv = os.path.join(root, "drv.py")
        io.open(drv, "w", encoding="utf-8").write("print(1)" + chr(10))
        sp = os.path.join(root, "logs", "stamps.jsonl")
        rec = stamp(drv, pid=4242, root=root, path=sp)
        assert rec["driver_sha"], rec
        # ШТАМП СОВПАЛ - ЧИСТО
        rows = live(root=root, path=sp, procs=[(4242, "python drv.py", time.time() - 60)])
        assert rows and rows[0]["verdict"] == "чисто", rows
        # ФАЙЛ ИЗМЕНИЛСЯ - ТОЧНОЕ РАСХОЖДЕНИЕ
        io.open(drv, "w", encoding="utf-8").write("print(2)" + chr(10))
        rows = live(root=root, path=sp, procs=[(4242, "python drv.py", time.time() - 60)])
        assert rows[0]["verdict"] == "РАСХОЖДЕНИЕ", rows
        assert "РАСХОЖДЕНИЕ" in render(rows)
        # БЕЗ ШТАМПА И ФАЙЛ СВЕЖЕЕ СТАРТА - ПОДОЗРЕНИЕ, А НЕ ПРИГОВОР
        rows = live(root=root, path=sp, procs=[(777, "python drv.py", time.time() - 3600)])
        assert rows[0]["verdict"] == "ПОДОЗРЕНИЕ", rows
        # БЕЗ ШТАМПА, НО ФАЙЛ СТАРШЕ ПРОЦЕССА - ЧИСТО
        rows = live(root=root, path=sp, procs=[(778, "python drv.py", time.time() + 60)])
        assert rows[0]["verdict"] == "чисто", rows
        assert "все живые процессы идут на коде дерева" in render(rows)
    print("самопроверка code_stamp: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stamp", default="", help="поставить штамп на этот файл драйвера")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--strict", action="store_true", help="расхождение это код возврата 1")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.stamp:
        r = stamp(a.stamp)
        print("[штамп] %s sha %s, ядро %s" % (r["driver"], r["driver_sha"], r["core_sha"]))
        return 0
    rows = live()
    bad = [r for r in rows if r["verdict"] == "РАСХОЖДЕНИЕ"]
    if not a.quiet or bad:
        print(render(rows), end="")
    return 1 if (a.strict and bad) else 0


if __name__ == "__main__":
    sys.exit(main())
