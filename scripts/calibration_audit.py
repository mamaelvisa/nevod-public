# -*- coding: utf-8 -*-
"""Число, снятое замером, обязано знать, ОТ ЧЕГО оно зависит.

ЗАМЕЧАНИЕ ОПЕРАТОРА (08.09.2026): «мы делаем модуль N, вешаем на него счётчик n,
потом оптимизируем модуль - а счётчик остаётся прежним, и все пробросы от него дают
ложные отчёты». В тот же вечер нашлись два таких счётчика сразу:

  * модель памяти воркера в python_bridge/fleet_policy.py (300 МБ плюс 80 МБ на
    миллион тиков, множитель 2.5) откалибрована 12.08 - ДО того, как лента переехала
    на общий mmap и до починки padded-слоя. Замер 08.09 даёт 3.6 ГБ там, где модель
    обещает 7.8, то есть ферма резервирует вдвое больше нужного и держит вдвое меньше
    воркеров;
  * peak_memory_mb в карточке на Windows значит пиковый рабочий набор, а на Linux -
    финальный RSS: модель калибровалась на СМЕСИ двух разных величин.

КАК ЭТО ЛОВИТСЯ. Реестр docs/calibration.yaml: каждое выведенное замером число
объявляет, от каких файлов оно зависит, когда мерилось и чем доказано. Аудит считает
отпечаток зависимостей и краснеет, когда исходники изменились, а число не перемерено.
Устаревшее число допустимо ровно на одном условии - оно называет ЗАДАЧУ, которая
владеет перемером (тот же порядок, что у пометок UNVERIFIED в ENGINE_PARITY.md).

Снять красноту можно только осознанно: `--bless ИМЯ --evidence ПУТЬ` требует отчёт с
новым замером и переписывает отпечаток.

    python -X utf8 scripts/calibration_audit.py
    python -X utf8 scripts/calibration_audit.py --bless fleet_memory_model --evidence docs/reports/T262_mem_profile.txt
    python -X utf8 scripts/calibration_audit.py --self-test
"""
import argparse
import hashlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
REGISTRY = os.path.join(ROOT, "docs", "calibration.yaml")


def fingerprint(paths: list, root: str = ROOT) -> str:
    """Отпечаток зависимостей: sha256 по содержимому файлов в порядке имён.

    Пропавший файл - это ТОЖЕ изменение (его записывают как отсутствие), иначе
    переименование модуля молча оставляло бы число «свежим»."""
    h = hashlib.sha256()
    for rel in sorted(paths):
        p = os.path.join(root, rel)
        h.update(rel.encode("utf-8"))
        if os.path.isfile(p):
            with io.open(p, "rb") as fh:
                h.update(fh.read())
        else:
            h.update(b"<NO FILE>")
    return h.hexdigest()[:16]


def load(path: str = REGISTRY) -> list:
    import yaml
    if not os.path.exists(path):
        return []
    with io.open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return data.get("calibrations") or []


def open_tasks(root: str = ROOT) -> set:
    """Идентификаторы задач, которые ещё открыты - только они годятся в оправдание."""
    import yaml
    p = os.path.join(root, "docs", "tasks.yaml")
    try:
        with io.open(p, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    except Exception:                                          # noqa: BLE001
        return set()
    return {str(t.get("id")) for t in (data.get("tasks") or [])
            if isinstance(t, dict) and str(t.get("status", "")).lower() != "done"}


def judge(entries: list, root: str = ROOT, tasks: set = None) -> list:
    """[(имя, состояние, пояснение)]; состояние: ok / устарело / БЕЗ ЗАДАЧИ / сломано."""
    tasks = tasks if tasks is not None else open_tasks(root)
    out = []
    for e in entries:
        name = str(e.get("name") or "?")
        deps = e.get("depends_on") or []
        if not deps:
            out.append((name, "сломано", "не названо ни одной зависимости - число не проверяемо"))
            continue
        now = fingerprint(deps, root)
        was = str(e.get("fingerprint") or "")
        if now == was:
            out.append((name, "ok", "мерено %s, зависимости не менялись" % e.get("measured", "?")))
            continue
        task = str(e.get("task") or "")
        why = ("зависимости изменились с %s (было %s, стало %s)"
               % (e.get("measured", "?"), was or "-", now))
        if task and task in tasks:
            out.append((name, "устарело", why + "; владеет " + task))
        else:
            out.append((name, "БЕЗ ЗАДАЧИ", why + "; задача не названа или уже закрыта"))
    return out


def render(rows: list) -> str:
    L = ["АУДИТ КАЛИБРОВОК: числа, снятые замером, против кода, от которого они зависят",
         ""]
    for name, state, why in rows:
        L.append("  %-10s %-24s %s" % (state, name, why))
    bad = [r for r in rows if r[1] in ("БЕЗ ЗАДАЧИ", "сломано")]
    stale = [r for r in rows if r[1] == "устарело"]
    L += ["",
          "калибровок %d, устарело %d (с задачей), без задачи или сломано %d"
          % (len(rows), len(stale), len(bad))]
    if bad:
        L += ["ЧИТАТЬ ТАК: устаревшее число допустимо, пока им ВЛАДЕЕТ открытая задача.",
              "Число без владельца - это отчёт, который врёт молча; либо перемерить и",
              "снять клеймо (--bless ИМЯ --evidence ПУТЬ), либо завести задачу."]
    return "\n".join(L) + "\n"


def bless(name: str, evidence: str, path: str = REGISTRY, root: str = ROOT,
          today: str = None) -> int:
    """Переписать отпечаток ПОСЛЕ перемера. Требует существующий отчёт: без
    доказательства это не калибровка, а замазанная краснота."""
    import datetime as dt
    import yaml
    if not os.path.exists(os.path.join(root, evidence)):
        print("нет отчёта %s - калибровка без доказательства не принимается" % evidence,
              file=sys.stderr)
        return 2
    with io.open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    hit = [e for e in (data.get("calibrations") or []) if str(e.get("name")) == name]
    if not hit:
        print("в реестре нет калибровки %r" % name, file=sys.stderr)
        return 2
    e = hit[0]
    e["fingerprint"] = fingerprint(e.get("depends_on") or [], root)
    e["measured"] = today or dt.date.today().isoformat()
    e["evidence"] = evidence
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        yaml.safe_dump(data, fh, allow_unicode=True, sort_keys=False, width=100)
    print("калибровка %s перемерена: %s, отпечаток %s" % (name, e["measured"], e["fingerprint"]))
    return 0


def self_test() -> int:
    import tempfile
    d = tempfile.mkdtemp()
    io.open(os.path.join(d, "a.py"), "w", encoding="utf-8").write("x = 1\n")
    f1 = fingerprint(["a.py"], d)
    assert f1 == fingerprint(["a.py"], d), "отпечаток обязан быть устойчивым"
    io.open(os.path.join(d, "a.py"), "w", encoding="utf-8").write("x = 2\n")
    assert fingerprint(["a.py"], d) != f1, "правка зависимости обязана менять отпечаток"
    assert fingerprint(["нет-такого.py"], d) != f1, "пропавший файл - тоже изменение"

    ok = judge([{"name": "n", "depends_on": ["a.py"], "measured": "2026-01-01",
                 "fingerprint": fingerprint(["a.py"], d)}], d, tasks=set())
    assert ok[0][1] == "ok", ok
    stale = judge([{"name": "n", "depends_on": ["a.py"], "measured": "2026-01-01",
                    "fingerprint": "старое", "task": "T-1"}], d, tasks={"T-1"})
    assert stale[0][1] == "устарело", stale
    orphan = judge([{"name": "n", "depends_on": ["a.py"], "measured": "2026-01-01",
                     "fingerprint": "старое", "task": "T-1"}], d, tasks=set())
    assert orphan[0][1] == "БЕЗ ЗАДАЧИ", orphan
    broken = judge([{"name": "n", "measured": "2026-01-01"}], d, tasks=set())
    assert broken[0][1] == "сломано", broken
    txt = render(orphan)
    assert "БЕЗ ЗАДАЧИ" in txt and "врёт молча" in txt
    print("самопроверка calibration_audit: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--registry", default=REGISTRY)
    ap.add_argument("--bless", metavar="ИМЯ", help="перемерено: переписать отпечаток")
    ap.add_argument("--evidence", default="", help="с --bless: путь к отчёту с новым замером")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.bless:
        if not a.evidence:
            print("--bless без --evidence не принимается: калибровка это ЗАМЕР, а не решение",
                  file=sys.stderr)
            return 2
        return bless(a.bless, a.evidence, a.registry)
    rows = judge(load(a.registry))
    if not a.quiet or any(r[1] in ("БЕЗ ЗАДАЧИ", "сломано") for r in rows):
        print(render(rows), end="")
    return 1 if any(r[1] in ("БЕЗ ЗАДАЧИ", "сломано") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
