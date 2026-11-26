# -*- coding: utf-8 -*-
"""T-183: отпечаток ядра - тождество КОДА, а не выкладки.

ЦЕНА ВОПРОСА, измерена 31.08-01.09: один и тот же коммит давал 127c7b88 на
этой машине (пять файлов ядра лежат CRLF) и 231e1261 на ферме (git хранит их
LF). Карточка с фермы и локальная выглядели как разные движки, не отличаясь
ни строкой логики; ворота происхождения объявили невоспроизводимыми все 39
каталогов, включая собственный HEAD; а сутками раньше на этом же различии
чуть не устоял вывод "хеш не сошёлся - значит незакоммиченные правки".

После нормализации проверено ЗАПУСКОМ на обеих машинах: локальный
core_sha256 и фермерский дали один хеш 2bb09ee4, совпавший с LF-каноном
HEAD, посчитанным прямо из git-объектов.
"""
import os
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytestmark = pytest.mark.guard

from python_bridge import provenance  # noqa: E402

_CR = chr(13).encode()
_LF = chr(10).encode()


def _hash_dir(d):
    """Та же формула, что core_sha256, но над произвольным каталогом -
    иначе тест не может подложить свои файлы."""
    import hashlib
    h = hashlib.sha256()
    for name in sorted(os.listdir(d)):
        if not name.endswith(".py"):
            continue
        h.update(name.encode("utf-8"))
        with open(os.path.join(d, name), "rb") as f:
            h.update(f.read().replace(_CR + _LF, _LF))
    return h.hexdigest()


def test_crlf_and_lf_bodies_hash_identically():
    """ГЛАВНОЕ УТВЕРЖДЕНИЕ: перекладка файла CRLF<->LF не меняет отпечаток."""
    with tempfile.TemporaryDirectory() as d1, \
            tempfile.TemporaryDirectory() as d2:
        body_lf = b"def f():" + _LF + b"    return 1" + _LF
        body_crlf = body_lf.replace(_LF, _CR + _LF)
        with open(os.path.join(d1, "a.py"), "wb") as f:
            f.write(body_lf)
        with open(os.path.join(d2, "a.py"), "wb") as f:
            f.write(body_crlf)
        assert _hash_dir(d1) == _hash_dir(d2), (
            "выкладка просочилась в отпечаток - T-183 снова открыта")


def test_a_single_logic_byte_still_changes_the_hash():
    """ПАРНОЕ УТВЕРЖДЕНИЕ: нормализация не ослепила отпечаток - байт логики
    его по-прежнему меняет. Без этой пары первая проверка прошла бы и у
    хеша-константы."""
    with tempfile.TemporaryDirectory() as d1, \
            tempfile.TemporaryDirectory() as d2:
        with open(os.path.join(d1, "a.py"), "wb") as f:
            f.write(b"x = 1" + _LF)
        with open(os.path.join(d2, "a.py"), "wb") as f:
            f.write(b"x = 2" + _LF)
        assert _hash_dir(d1) != _hash_dir(d2)


def test_live_fingerprint_matches_the_git_lf_canon():
    """Живой отпечаток дерева обязан совпадать с LF-каноном HEAD из
    git-объектов - и это ровно то равенство, которое даёт ферме и этой
    машине одно имя для одного кода. Если дерево грязное по ядру, канон
    сдвинулся законно - тогда пропуск, не провал."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    from provenance_gate import core_hashes_at, _git
    dirty = _git("status", "--porcelain", "--", "python_bridge/engine").strip()
    if dirty:
        pytest.skip("ядро правлено локально - канон HEAD законно отстаёт")
    canon = (core_hashes_at("HEAD") or {}).get("lf")
    if not canon:
        pytest.skip("git не ответил каноном (нет объектов?)")
    assert provenance.core_sha256() == canon
