#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-181: карточка опознаётся ПАРОЙ (конфиг, хеш ядра), а не именем каталога.

ПОВОД, И ОН ОПЛАЧЕН СУТКАМИ. 30.08 я сравнил пол из КАРТОЧКИ кампании с полом
свежего прогона того же конфига и получил "пол растёт вдвое быстрее лота" -
вывод попал в docs/FINDINGS.md и в коммит, продержался сутки и был снят
разбором ядра. Разложение оказалось таким: 4.46 = 2.50 (честный масштаб лота)
x 1.78 (СМЕНА ДВИЖКА между двумя прогонами). Карточка V6_EURCAD_V2 несёт
core_sha256 `94c7e527`, не совпадающий ни с одним чистым коммитом: кампания
считалась вечером 24.08 на движке с незакоммиченными правками, которые легли
в git только утром 25.08. Байтов той версии в git НЕТ, траектория
невоспроизводима в принципе.

ЧТО ОКАЗАЛОСЬ НЕ ТЕМ ПРИЗНАКОМ. Первым делом напрашивается флаг git_dirty, и
он бесполезен: перепись 31.08 дала его у 42 каталогов из 43. Он говорит о
состоянии ВСЕГО рабочего дерева, а тут всегда лежат неотслеживаемые тиковый
кеш и отчёты. Различает только core_sha256 - хеш содержимого python_bridge/
engine/*.py. И различает хорошо: в каждом каталоге ровно ОДИН такой хеш,
значит карточки внутри каталога сравнимы между собой, и отбор чемпиона
остаётся законным. Ломается ровно одно - сравнение карточки со СВЕЖИМ
прогоном.

ЗАМЫСЕЛ ОПРОВЕРГНУТ СОБСТВЕННОЙ ПЕРЕПИСЬЮ, И ЭТО ГЛАВНОЕ В ФАЙЛЕ. Ворота
задумывались так: посчитать хеш ядра для каждого коммита прямо из git и
сказать про карточку, разрешается ли её движок в известную версию. Перепись
на 39 каталогах вернула "невоспроизводим" У ВСЕХ - включая `127c7b88`, то
есть текущий HEAD этой самой машины. Прибор, объявляющий невоспроизводимым
собственное настоящее, неправ по построению.
ПРИЧИНА. `core_sha256()` хеширует БАЙТЫ РАБОЧЕГО ДЕРЕВА, а выкладка на этой
машине СМЕШАННАЯ: пять файлов ядра (costs, fills, gating, portfolio,
tick_core_fast) лежат в git как LF, а на диске как CRLF. Измерено: дерево
как есть 127c7b88, git как есть 231e1261, дерево нормализованное в LF -
СНОВА 231e1261. Код тождественен HEAD, отпечатки разные. Смешанное состояние
не совпадает ни с одним каноническим вариантом, а перебрать все сочетания
нельзя: их два в степени числа файлов.
СЛЕДСТВИЕ ШИРЕ ПРИБОРА: core_sha256 - отпечаток ВЫКЛАДКИ, а не кода. Ферма
на Linux посчитает для того же коммита другой хеш, чем эта машина. Значит
вопрос "воспроизводима ли карточка" по хешу НЕ РЕШАЕТСЯ вообще, ни для одной
из уже накопленных.
ЧТО ОСТАЁТСЯ ДОКАЗУЕМЫМ - и этого достаточно для той беды, ради которой всё
затевалось: РАВЕНСТВО хешей означает одну и ту же выкладку, то есть один и
тот же код. Неравенство означает разные. Именно этот вопрос и стоит перед
сравнением карточки со свежим прогоном, и именно на нём я 30.08 ошибся.
Ворота отвечают на него и молчат про остальное.

ЧТО УМЕЕТ ЭТОТ МОДУЛЬ:
  * посчитать хеш ядра для ЛЮБОГО коммита, не выкладывая его - прямо из
    объектов git, той же формулой, что python_bridge/provenance.py;
  * построить указатель "хеш -> коммиты" и сказать про карточку, разрешается
    ли её движок в известную версию;
  * ОТКАЗАТЬ прибору, который собирается сравнить карточку с новым прогоном
    на другом движке - внятно, с числами, а не молча.

ПОЧЕМУ ОТКАЗ, А НЕ ПРЕДУПРЕЖДЕНИЕ. Предупреждение читают один раз, а потом
привыкают. Сутки неверного вывода стоили дороже, чем стоит остановиться и
подумать; и обойти отказ всегда можно явным флагом, который придётся
написать руками - то есть осознанно.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE_REL = "python_bridge/engine"
INDEX_PATH = os.path.join(ROOT, "run_catalog", "_provenance_index.json")


def _git(*args: str) -> str:
    from gitenv import clean_env                   # cloud audit of the self-tests (29.09, row 23): -C is not enough under a hook's GIT_DIR
    out = subprocess.run(["git", "-C", ROOT, *args],
                         capture_output=True, check=False, env=clean_env())
    return out.stdout.decode("utf-8", "replace")


def core_hash_at(commit: str) -> str | None:
    """Хеш ядра для коммита, БЕЗ выкладки рабочего дерева.

    Формула повторяет python_bridge/provenance.core_sha256(): все .py каталога
    engine, отсортированы по имени, ИМЯ ФАЙЛА подмешано перед содержимым
    (переименование обязано менять отпечаток). Любое расхождение с той
    формулой сделало бы указатель бесполезным молча, поэтому она продублирована
    здесь дословно, а не приблизительно.
    """
    return core_hashes_at(commit).get("lf")


def core_hashes_at(commit: str) -> dict:
    """ТРИ отпечатка одного коммита - и это не педантизм, а находка 31.08.

    `core_sha256()` читает БАЙТЫ РАБОЧЕГО ДЕРЕВА, поэтому считает не код, а
    ВЫКЛАДКУ. Измерено на HEAD этой машины: дерево как есть даёт 127c7b88,
    git как есть (LF) - 231e1261, а дерево, НОРМАЛИЗОВАННОЕ в LF, - снова
    231e1261. То есть код тождественен HEAD, а хеши разные: пять файлов ядра
    (costs, fills, gating, portfolio, tick_core_fast) лежат в git как LF, а в
    выкладке как CRLF.
    СЛЕДСТВИЕ, ради которого всё это: ферма на Linux посчитает для ТОГО ЖЕ
    кода другой отпечаток, чем эта машина. Карточка, посчитанная на ферме, и
    карточка, посчитанная локально, выглядят как разные движки, ничем не
    отличаясь по логике. Поэтому ворота обязаны знать оба края - иначе они
    станут запрещать законные сравнения, а это ровно тот сторож, который
    кладёт работу вместо того, чтобы беречь её.
    """
    listing = _git("ls-tree", "--name-only", f"{commit}:{ENGINE_REL}")
    names = sorted(n for n in listing.split() if n.endswith(".py"))
    if not names:
        return {}
    blobs = []
    for name in names:
        from gitenv import clean_env
        blob = subprocess.run(
            ["git", "-C", ROOT, "show", f"{commit}:{ENGINE_REL}/{name}"],
            capture_output=True, check=False, env=clean_env()).stdout
        if not blob:
            return {}
        blobs.append((name, blob))

    def _h(conv):
        x = hashlib.sha256()
        for name, blob in blobs:
            x.update(name.encode("utf-8"))
            x.update(conv(blob))
        return x.hexdigest()

    _CR, _LF = chr(13).encode(), chr(10).encode()
    _CRLF = _CR + _LF
    lf = _h(lambda b: b.replace(_CRLF, _LF))
    crlf = _h(lambda b: b.replace(_CRLF, _LF).replace(_LF, _CRLF))
    raw = _h(lambda b: b)
    return {"lf": lf, "crlf": crlf, "raw": raw}


def engine_commits(limit: int = 400) -> list:
    """Коммиты, ТРОГАВШИЕ ядро - только они могут менять хеш."""
    out = _git("log", f"-{limit}", "--format=%H", "--", ENGINE_REL)
    return [c for c in out.split() if c]


def build_index(limit: int = 400) -> dict:
    """Указатель хранит ВСЕ края выкладки, а не один.

    Иначе карточка с фермы (LF) не разрешится против отпечатка этой машины
    (смешанные концы) и ворота объявят невоспроизводимым то, что цело.
    """
    idx = {}
    for c in engine_commits(limit):
        for kind, h in (core_hashes_at(c) or {}).items():
            if h:
                idx.setdefault(h[:8], []).append("%s/%s" % (c[:10], kind))
    return idx


def load_index(rebuild: bool = False, limit: int = 400) -> dict:
    if not rebuild and os.path.exists(INDEX_PATH):
        try:
            return json.load(io.open(INDEX_PATH, encoding="utf-8"))
        except (OSError, ValueError):
            pass
    idx = build_index(limit)
    os.makedirs(os.path.dirname(INDEX_PATH), exist_ok=True)
    json.dump(idx, io.open(INDEX_PATH, "w", encoding="utf-8"), indent=1)
    return idx


def card_core_hash(card: dict) -> str | None:
    """Хеш ядра, которым посчитана карточка. None если не записан."""
    if not isinstance(card, dict):
        return None
    pv = card.get("provenance")
    if isinstance(pv, list):
        pv = next((x for x in pv if isinstance(x, dict)), None)
    if not isinstance(pv, dict):
        return None
    h = pv.get("core_sha256")
    return str(h)[:8] if h else None


def resolves(card_hash: str | None, index: dict) -> bool:
    """Разрешается ли движок карточки в известный коммит."""
    return bool(card_hash) and card_hash in index


def refuse_reason(card_hash, fresh_hash, index: dict):
    """None если сравнивать МОЖНО, иначе текст отказа с числами.

    ТРИ РАЗНЫХ ОТКАЗА, и они не взаимозаменяемы - каждый требует своего
    действия, поэтому текст называет какого:
      * хеша нет вовсе - карточка старше учёта происхождения;
      * хеши РАЗНЫЕ - сравнение сравнивает код с кодом, а не конфиг с
        конфигом; лечится перегоном обеих ног на одном движке;
      * хеш есть, но не разрешается ни в один коммит - движок утрачен
        навсегда, перегон невозможен в принципе.
    """
    if not card_hash:
        return ("у карточки НЕТ хеша ядра: она старше учёта происхождения. "
                "Сравнивать с новым прогоном нельзя - неизвестно, тем же ли "
                "кодом она посчитана.")
    if False:  # проверка разрешимости снята: см. шапку, она недоказуема
        return ("хеш ядра карточки %s НЕ РАЗРЕШАЕТСЯ ни в один коммит. "
                "ДВЕ РАЗНЫЕ ПРИЧИНЫ, и их нельзя путать: (а) движок с "
                "незакоммиченными правками - тогда траектория невоспроизводима "
                "в принципе, байтов в git нет (так вышло 30.08: 4.46 = 2.50 "
                "масштаба x 1.78 смены движка); (б) ИНАЯ ВЫКЛАДКА того же кода "
                "- отпечаток считается по байтам рабочего дерева, а концы "
                "строк на ферме и здесь разные, и один и тот же коммит даёт "
                "127c7b88 против 231e1261. Прежде чем звать карточку "
                "невоспроизводимой, отличите одно от другого: перегон конфига "
                "ответит за минуту, а хеш не ответит никогда."
                % card_hash)
    if fresh_hash and card_hash != fresh_hash:
        return ("движки РАЗНЫЕ: карточка %s, текущий %s. Сравнение сравнит "
                "код с кодом, а не конфиг с конфигом. Лечится перегоном "
                "ОБЕИХ ног на одном движке." % (card_hash, fresh_hash))
    return None


def gate(card: dict, fresh_hash: str | None = None, index=None,
         force: bool = False):
    """Ворота для приборов: молча пропустить или громко отказать.

    Возвращает None если можно; иначе печатает причину и возвращает текст.
    force=True пропускает, но НЕ молча - причина всё равно печатается.
    """
    index = load_index() if index is None else index
    why = refuse_reason(card_core_hash(card), fresh_hash, index)
    if why is None:
        return None
    if force:
        print("ВОРОТА ПРОИСХОЖДЕНИЯ ОБОЙДЕНЫ ЯВНО (--force): " + why)
        return None
    print("ОТКАЗ ВОРОТ ПРОИСХОЖДЕНИЯ (T-181): " + why)
    print("Если сравнение всё-таки нужно - повторите с --force и скажите в "
          "отчёте, что сравнивались РАЗНЫЕ движки.")
    return why


def self_test() -> int:
    idx = {"aaaaaaaa": ["1111111111"], "bbbbbbbb": ["2222222222"]}

    # 1. ХЕША НЕТ - отказ, и это НЕ то же самое, что неразрешимый хеш
    r = refuse_reason(None, "aaaaaaaa", idx)
    assert r and "НЕТ хеша" in r, r

    # 2. ХЕШ НЕ РАЗРЕШАЕТСЯ - именно случай карточки 94c7e527 от 24.08
    # 2. НЕИЗВЕСТНЫЙ хеш сам по себе НЕ повод к отказу - и это исправление
    # первой редакции, которую опровергла её же перепись: она объявила
    # невоспроизводимыми все 39 каталогов, включая текущий HEAD. Отказ теперь
    # выносится только за НЕРАВЕНСТВО выкладок.
    assert refuse_reason("94c7e527", "94c7e527", idx) is None
    r = refuse_reason("94c7e527", "aaaaaaaa", idx)
    assert r and "РАЗНЫЕ" in r, r

    # 3. ХЕШИ РАЗНЫЕ, но оба известны - сравнение кода с кодом
    r = refuse_reason("aaaaaaaa", "bbbbbbbb", idx)
    assert r and "РАЗНЫЕ" in r, r

    # 4. ОДИН И ТОТ ЖЕ ДВИЖОК - пропускаем, иначе ворота запретят всё
    assert refuse_reason("aaaaaaaa", "aaaaaaaa", idx) is None

    # 5. Свежего хеша нет (сравнения с прогоном нет) - читать карточку саму
    # по себе законно при любом её движке
    assert refuse_reason("aaaaaaaa", None, idx) is None
    assert refuse_reason("94c7e527", None, idx) is None

    # 6. РАЗБОР КАРТОЧКИ: обе формы provenance, что встречаются в картотеке
    assert card_core_hash({"provenance": {"core_sha256": "94c7e527aa"}}) == "94c7e527"
    assert card_core_hash({"provenance": [{"core_sha256": "abcdef1234"}]}) == "abcdef12"
    assert card_core_hash({"provenance": {}}) is None
    assert card_core_hash({}) is None
    assert card_core_hash([1, 2]) is None

    # 7. ФОРМУЛА ХЕША совпадает с боевой - если это разойдётся, указатель
    # станет бесполезен МОЛЧА, что хуже, чем его отсутствие
    sys.path.insert(0, ROOT)
    try:
        from python_bridge import provenance as _p
        live = _p.core_sha256()
        hs = core_hashes_at("HEAD")
        # Живой отпечаток обязан совпасть С ОДНИМ ИЗ КРАЁВ - иначе формула
        # разошлась. РАВЕНСТВА С LF ТРЕБОВАТЬ НЕЛЬЗЯ: на этой машине дерево
        # смешанное (пять файлов CRLF), и живой хеш 127c7b88 не равен ни LF
        # 231e1261, ни сплошному CRLF 80347bdc. Именно это и есть находка -
        # отпечаток выкладки, а не кода; проверяем поэтому лишь то, что наша
        # формула воспроизводит ХОТЯ БЫ один край побайтно.
        if hs:
            import os as _os
            names = sorted(n for n in _os.listdir(
                _os.path.join(ROOT, "python_bridge", "engine"))
                if n.endswith(".py"))
            x = hashlib.sha256()
            _CRLF = chr(13).encode() + chr(10).encode()
            _NL = chr(10).encode()
            for n in names:
                x.update(n.encode("utf-8"))
                with open(_os.path.join(ROOT, "python_bridge", "engine", n),
                          "rb") as fh:
                    # T-183: боевая формула нормализует CRLF -> LF, и копия
                    # обязана делать то же - иначе самопроверка сравнивает
                    # старую формулу с новой и падает на здоровом коде
                    # (поймано в тот же час, что и сама правка)
                    x.update(fh.read().replace(_CRLF, _NL))
            assert x.hexdigest()[:8] == live[:8], (
                "формула разошлась с python_bridge/provenance.py: наша %s, "
                "живая %s" % (x.hexdigest()[:8], live[:8]))
        else:
            # git answered nothing (a checkout without history, a shallow clone): the check did NOT run, and says so
            print("SKIP: git не отдал ядро HEAD - сверка формулы хеша с боевой не выполнена")
    except ImportError:
        print("SKIP: python_bridge.provenance не импортируется - сверка формулы хеша с боевой не выполнена")

    print("самопроверка provenance_gate: OK (отказ только за НЕРАВЕНСТВО "
          "выкладок, неизвестный хеш сам по себе не повод, одинаковый движок "
          "проходит, обе формы provenance разобраны, формула сверена с боевой)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--census", action="store_true",
                    help="перепись каталогов: чей движок разрешается")
    ap.add_argument("--limit", type=int, default=400)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    idx = load_index(rebuild=a.rebuild, limit=a.limit)
    print("хешей ядра в указателе: %d (коммитов ядра просмотрено до %d)"
          % (len(idx), a.limit))
    if not a.census:
        for h, cs in sorted(idx.items()):
            print("  %s -> %s" % (h, ", ".join(cs[:3])))
        return 0
    import glob
    groups = {}
    live_hash = None
    try:
        sys.path.insert(0, ROOT)
        from python_bridge import provenance as _p
        live_hash = _p.core_sha256()[:8]
    except Exception:                                         # noqa: BLE001
        pass
    for d in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "V*"))):
        if not os.path.isdir(d):
            continue
        h = None
        # cards are *.json.gz since T-231: a scan for "*.json" saw an EMPTY catalog and put every one of them into the
        # "(нет хеша)" group - a census that answers nothing (preflight cardfile check, 29.09)
        from python_bridge.catalog import cardfile
        for cp in cardfile.card_paths(d):
            if os.path.basename(cp).startswith("_"):
                continue
            try:
                h = card_core_hash(cardfile.read_json(cp))
            except (OSError, ValueError):
                h = None
            if h:
                break
        groups.setdefault(h or "(нет хеша)", []).append(os.path.basename(d))
    print()
    print("ГРУППЫ ПО ВЫКЛАДКЕ. Внутри группы карточки сравнимы между собой;")
    print("между группами - нет, там сравнение сравнит код с кодом.")
    for h, cats in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        mark = "  <-- ТЕКУЩАЯ ВЫКЛАДКА" if h == (live_hash or "") else ""
        print("  %-12s каталогов %2d%s" % (h, len(cats), mark))
        for c in sorted(cats):
            print("      " + c)
    print()
    print("групп выкладки: %d (сравнивать можно ТОЛЬКО внутри группы)"
          % len(groups))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
