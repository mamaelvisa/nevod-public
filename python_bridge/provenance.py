# -*- coding: utf-8 -*-
"""Провенанс и целостность JSON-карточек (идея пользователя, 2026-07-10):
каждая карточка результата (сайдкар сверки, документ RunCatalog) несёт
отпечаток ядра, на котором считалась, и контрольную сумму самой себя -
для разбора полётов («какой код дал эту цифру?») и детекта порчи данных.

Два независимых идентификатора кода, потому что каждый по отдельности
врёт в свою сторону:
- git_commit: полная история («что это за состояние репо»), но грязное
  рабочее дерево делает его неточным (флаг git_dirty), а на FARMNODE код
  разъезжается rsync'ом БЕЗ .git - там коммита нет вовсе;
- core_sha256: содержимое python_bridge/engine/*.py как оно есть на диске
  в момент прогона - честен всегда и везде (включая грязные деревья и
  rsync-копии), но без истории. Разбор полётов: ищем core_sha256 среди
  коммитов git-историей, когда git_commit отсутствует/грязный.

Контрольная сумма карточки: SHA-256 канонического JSON (sort_keys,
компактные разделители, UTF-8) всех полей КРОМЕ самих полей checksum/hmac.
Ловит порчу файла (битый диск, оборванная запись, случайная правка
руками); от намеренной подделки НЕ защищает - подделыватель пересчитает.

ИДЕНТИЧНОСТЬ ВОРКЕРА + HMAC (решение пользователя 10.07, задел под
community-пул): каждая машина-воркер несёт worker_identity.json (ник,
уникальный worker_id, секретный ключ; создаётся при первом seal), карточка
получает блок worker{nick, worker_id} и поле hmac = HMAC-SHA256
канонической формы на ключе воркера. Модель угроз честно: HMAC привязывает
карточку к воркеру и ловит вмешательство ТРЕТЬЕЙ стороны в готовую
карточку (подмена в хранилище/транзите без ключа невозможна); подделку
САМИМ владельцем ключа не ловит - для этого серверные дубли/канарейки
(TESTER_CONCEPT §8). Сервер комьюнити хранит ключи воркеров, выданные при
регистрации, и проверяет verify_hmac своей копией ключа.
"""

from __future__ import annotations

import hashlib
import hmac as _hmac
import json
import os
import platform
import secrets
import subprocess
import time
from datetime import datetime, timezone

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ENGINE_DIR = os.path.join(_ROOT, "python_bridge", "engine")

CHECKSUM_FIELD = "checksum"
HMAC_FIELD = "hmac"
WORKER_FIELD = "worker"
HISTORY_FIELD = "seal_history"
_IDENTITY_PATH = os.path.join(_ROOT, "worker_identity.json")
_identity_cache: dict | None = None


def load_worker_identity(path: str = _IDENTITY_PATH, create: bool = True) -> dict:
    """{nick, worker_id, key}: идентичность этой машины-воркера. Создаётся
    при первом обращении (ник по умолчанию user@host - правится руками в
    worker_identity.json; ключ - 32 случайных байта, НЕ коммитить в git).
    Кэшируется на процесс."""
    global _identity_cache
    if _identity_cache is not None and path == _IDENTITY_PATH:
        return _identity_cache
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            ident = json.load(f)
    elif create:
        import getpass
        import uuid
        ident = {
            "nick": f"{getpass.getuser()}@{platform.node()}",
            "worker_id": uuid.uuid4().hex,
            "key": secrets.token_hex(32),
        }
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(ident, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    else:
        raise FileNotFoundError(path)
    if path == _IDENTITY_PATH:
        _identity_cache = ident
    return ident


def core_sha256() -> str:
    """SHA-256 содержимого всех .py ядра (python_bridge/engine/, сортировка
    по имени, имя файла подмешано - переименование меняет отпечаток).

    T-183 (01.09): перед хешированием CRLF нормализуется в LF - отпечаток
    обязан быть тождеством КОДА, а не выкладки. До этого один и тот же
    коммит давал 127c7b88 на этой машине (пять файлов ядра лежат CRLF) и
    231e1261 на ферме (git хранит их LF): карточка с фермы и локальная
    выглядели как разные движки, не отличаясь ни строкой логики, а ворота
    происхождения объявили невоспроизводимыми все 39 каталогов, включая
    собственный HEAD. Ровно тот класс, что записан в FINDINGS 31.08:
    стабильный ярлык, принятый за стабильный объект.
    Старые карточки НЕ переписываются: их хеши остаются отпечатками
    выкладки, сравнивать их можно только внутри группы с равным хешем
    (scripts/provenance_gate.py --census печатает группы)."""
    h = hashlib.sha256()
    _CRLF = chr(13).encode() + chr(10).encode()
    _LF = chr(10).encode()
    for name in sorted(os.listdir(_ENGINE_DIR)):
        if not name.endswith(".py"):
            continue
        h.update(name.encode("utf-8"))
        with open(os.path.join(_ENGINE_DIR, name), "rb") as f:
            h.update(f.read().replace(_CRLF, _LF))
    return h.hexdigest()


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", _ROOT, *args],
            # 2026-07-15 real bug fixed: text=True alone decodes with
            # locale.getpreferredencoding() - cp1251 on this box, not
            # UTF-8 - so any Cyrillic path/content `git status`/`git diff`
            # echoes back (e.g. this repo's own community-set/topic-crawl
            # files) raised UnicodeDecodeError INSIDE subprocess's reader
            # thread, silently leaving out.stdout as None and crashing
            # every caller's .strip() with AttributeError - confirmed live,
            # took down 7/9 overnight reference campaigns via
            # engine_fingerprint()'s own `_git("status", "--porcelain")`
            # call. Git's own output is UTF-8 by default (core.quotepath) -
            # decode as that explicitly, tolerating anything truly invalid
            # rather than failing the whole fingerprint over it.
            capture_output=True, encoding="utf-8", errors="replace", timeout=10,
        )
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def engine_fingerprint(engine: str | None = None) -> dict:
    """Отпечаток кода/окружения для карточки результата. engine - имя
    прогонщика, каким его знает вызывающий («slow-interleaved»,
    «fast-interleaved», «supervisor-worker», ...). Git-поля равны None на
    копиях без .git (rsync-деплой FARMNODE) - core_sha256 там единственный
    идентификатор кода, он обязан быть всегда."""
    import numpy
    import pandas

    commit = _git("rev-parse", "HEAD")
    dirty = None
    if commit is not None:
        status = _git("status", "--porcelain")
        dirty = bool(status) if status is not None else None

    fp = {
        "core_sha256": core_sha256(),
        "git_commit": commit,
        "git_dirty": dirty,
        "nevod_flags": nevod_flags(),
        "python": platform.python_version(),
        "numpy": numpy.__version__,
        "pandas": pandas.__version__,
        "host": platform.node(),
        "os": f"{platform.system()} {platform.release()}",
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if engine is not None:
        fp["engine"] = engine
    return fp


def nevod_flags() -> dict:
    """Every NEVOD_* environment variable currently set (2026-07-25). Captured
    into the fingerprint so a card records the behavior flags it ran under -
    the night4b class of bug where a sweep silently ran with NEVOD_TOUCH_EPS
    OFF after the flag was lost on relaunch (core #108 UPDATE 43). Grabbing
    the whole NEVOD_* namespace means a future flag is covered for free."""
    return {k: v for k, v in sorted(os.environ.items()) if k.startswith("NEVOD_")}


class ProvenanceMismatch(RuntimeError):
    """Raised by check_worker() when a worker's engine/commit/flags do not
    match the dispatcher's pinned expectation under NEVOD_STRICT_PROVENANCE=1."""


def diff_fingerprint(expected: dict, actual: dict | None = None) -> list[str]:
    """Human-readable mismatches between an EXPECTED fingerprint and the
    actual one (defaults to capturing now). Empty == the worker matches the
    current picture. Only the keys present in `expected` are compared, so a
    caller can assert just the core, or the core AND flags. core_sha256 is the
    load-bearing check - a differing core is "старое ядро/тики" (the exact
    recurring bite); git_dirty True means the result is not reproducible from
    any commit; a flag present-vs-absent-or-changed is the lost-env-var case."""
    actual = actual or engine_fingerprint()
    out: list[str] = []
    if "core_sha256" in expected and expected["core_sha256"] != actual.get("core_sha256"):
        out.append(f"CORE MISMATCH: expected engine {expected['core_sha256'][:12]}, "
                   f"worker has {str(actual.get('core_sha256'))[:12]} (stale ядро/ticks-handling code)")
    if expected.get("git_commit") and expected["git_commit"] != actual.get("git_commit"):
        out.append(f"commit differs: expected {expected['git_commit'][:12]}, "
                   f"worker at {str(actual.get('git_commit'))[:12]}")
    if actual.get("git_dirty"):
        out.append("worker tree is DIRTY - result not reproducible from a commit")
    if "nevod_flags" in expected:
        exp_f, act_f = expected["nevod_flags"] or {}, actual.get("nevod_flags") or {}
        for k in sorted(set(exp_f) | set(act_f)):
            if exp_f.get(k) != act_f.get(k):
                out.append(f"flag {k}: expected {exp_f.get(k, '(unset)')}, "
                           f"worker has {act_f.get(k, '(unset)')}")
    return out


def install_parent_watchdog(env_var: str = "NEVOD_PARENT_PID",
                            poll_sec: float = 20.0) -> bool:
    """Self-reaping for orphaned workers (2026-07-26, user directive: the
    operator manually pkill'ed orphaned supervisor_workers TWICE today after
    hard-killing a driver - that manual step is now code). A dispatcher that
    spawns a worker sets NEVOD_PARENT_PID to its own pid; this starts a
    daemon thread that polls the parent's existence and hard-exits the
    worker (os._exit(3)) the moment the parent is gone. A hard-killed
    controller can run no cleanup - so the CHILD must be the one watching.

    No env var set -> inert no-op (manual/interactive runs unaffected).
    Returns True when the watchdog was armed."""
    ppid_s = os.environ.get(env_var)
    if not ppid_s:
        return False
    try:
        ppid = int(ppid_s)
    except ValueError:
        return False

    def _alive(pid: int) -> bool:
        try:
            import psutil
            return psutil.pid_exists(pid)
        except ImportError:
            pass
        if os.name == "nt":
            # OpenProcess with limited rights; a reused pid is an accepted
            # (rare, bounded) false-negative - the watchdog then simply
            # never fires, which is the safe direction
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            ctypes.windll.kernel32.CloseHandle(h)
            return True
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def _watch() -> None:
        import threading as _t  # noqa: F401 - keep import local to the thread body
        while True:
            time.sleep(poll_sec)
            if not _alive(ppid):
                print(f"[provenance] parent {ppid} is gone - orphaned worker "
                      f"self-terminating", file=__import__('sys').stderr, flush=True)
                os._exit(3)

    import threading
    threading.Thread(target=_watch, daemon=True, name="parent-watchdog").start()
    return True


def check_worker(engine: str | None = None, strict_env: str = "NEVOD_STRICT_PROVENANCE") -> dict:
    """Worker-startup preflight: verify THIS process matches the picture the
    dispatcher expects, and surface any mismatch LOUDLY. The dispatcher pins
    expectations via env: NEVOD_EXPECT_CORE (core_sha256), NEVOD_EXPECT_COMMIT,
    NEVOD_EXPECT_FLAGS (JSON of required NEVOD_* values). On mismatch it prints
    a banner to stderr; if NEVOD_STRICT_PROVENANCE=1 AND an expectation was
    pinned, it RAISES ProvenanceMismatch so a campaign refuses to compute on a
    stale worker (the "работают на старом ядре/тиках" class). Interactive runs
    with nothing pinned only get warned about a dirty tree. Returns the
    captured fingerprint - stamp it into the result card.

    Designed to be called once at the top of supervisor_worker/remote_worker's
    run, before any ticks are loaded, so a stale worker is caught before it
    wastes a pass producing numbers from the wrong ground."""
    fp = engine_fingerprint(engine)
    expected: dict = {}
    if os.environ.get("NEVOD_EXPECT_CORE"):
        expected["core_sha256"] = os.environ["NEVOD_EXPECT_CORE"]
    if os.environ.get("NEVOD_EXPECT_COMMIT"):
        expected["git_commit"] = os.environ["NEVOD_EXPECT_COMMIT"]
    if os.environ.get("NEVOD_EXPECT_FLAGS"):
        try:
            expected["nevod_flags"] = json.loads(os.environ["NEVOD_EXPECT_FLAGS"])
        except json.JSONDecodeError:
            pass
    mismatches = diff_fingerprint(expected, fp) if expected else \
        (["worker tree is DIRTY - result not reproducible from a commit"] if fp.get("git_dirty") else [])
    if mismatches:
        import sys
        print("[provenance] MISMATCH - worker is NOT running the current picture:",
              file=sys.stderr, flush=True)
        for m in mismatches:
            print(f"[provenance]   - {m}", file=sys.stderr, flush=True)
        # A DIRTY tree alone never blocks: core_sha256 hashes the actual
        # engine bytes on disk, so a matching NEVOD_EXPECT_CORE already proves
        # the engine IS the expected one regardless of uncommitted non-engine
        # edits. Strict mode blocks only a HARD mismatch (core/commit/flags
        # differ from what the dispatcher pinned).
        hard = [m for m in mismatches if "DIRTY" not in m]
        if hard and expected and os.environ.get(strict_env) == "1":
            raise ProvenanceMismatch("; ".join(hard))
    return fp


def _canonical_bytes(doc: dict) -> bytes:
    body = {k: v for k, v in doc.items() if k not in (CHECKSUM_FIELD, HMAC_FIELD)}
    return json.dumps(body, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def card_checksum(doc: dict) -> str:
    """SHA-256 канонической формы карточки (без поля checksum). Канонизация
    (sort_keys + компактные разделители) делает сумму независимой от
    порядка ключей и pretty-печати - переформатирование файла без смены
    ДАННЫХ сумму не ломает."""
    return hashlib.sha256(_canonical_bytes(doc)).hexdigest()


def seal(doc: dict, sign: bool = True, keep_history: bool = True) -> dict:
    """Проставляет на месте: блок worker{nick, worker_id}, checksum
    (целостность) и, при sign=True, hmac на ключе этой машины (привязка к
    воркеру + защита готовой карточки от чужого вмешательства). Возвращает
    doc (однострочная запись: json.dump(seal(doc), ...)).

    keep_history (2026-07-12, ROADMAP.md Q3 - найденная дыра): карточка
    catalog/store.py мутирует на месте (test_runs дописываются, scores
    выставляются), и КАЖДАЯ такая перезапись раньше просто затирала
    предыдущий worker/checksum/hmac - карточку, тронутую двумя разными
    людьми, атрибутировало только последнему писавшему, след первого
    терялся без следа. Теперь: если в doc уже есть worker (значит это
    ПЕРЕПЕЧАТКА мутировавшего документа, а не первое создание), прежний
    блок worker/checksum/hmac уходит в doc["seal_history"] ПЕРЕД тем, как
    быть перезаписанным. При первом seal() (create_run, worker в doc ещё
    нет) история не пишется - создавать её не из чего. Список неограничен
    по длине сознательно - карточка мутирует редко (единицы раз за жизнь:
    дозаписать test_run, выставить scores), не горячий путь записи; если
    это окажется неправдой - тогда и ограничивать."""
    if keep_history and WORKER_FIELD in doc:
        doc.setdefault(HISTORY_FIELD, []).append({
            WORKER_FIELD: doc[WORKER_FIELD],
            CHECKSUM_FIELD: doc.get(CHECKSUM_FIELD),
            HMAC_FIELD: doc.get(HMAC_FIELD),
        })
    if sign:
        ident = load_worker_identity()
        doc[WORKER_FIELD] = {"nick": ident["nick"], "worker_id": ident["worker_id"]}
    doc[CHECKSUM_FIELD] = card_checksum(doc)
    if sign:
        doc[HMAC_FIELD] = card_hmac(doc, ident["key"])
    return doc


def card_hmac(doc: dict, key_hex: str) -> str:
    """HMAC-SHA256 канонической формы (без checksum/hmac) на ключе."""
    return _hmac.new(bytes.fromhex(key_hex), _canonical_bytes(doc),
                     hashlib.sha256).hexdigest()


def verify_card(doc: dict) -> bool:
    """True, если карточка запечатана и сумма сходится. Карточка БЕЗ поля
    checksum (записана кодом до 2026-07-10) - False: вызывающий сам решает,
    считать ли легаси-карточки доверенными."""
    stored = doc.get(CHECKSUM_FIELD)
    return stored is not None and stored == card_checksum(doc)


def verify_hmac(doc: dict, key_hex: str) -> bool:
    """Серверная проверка: подпись сходится с копией ключа воркера,
    выданной при регистрации. Отсутствие hmac - False."""
    stored = doc.get(HMAC_FIELD)
    return stored is not None and _hmac.compare_digest(
        stored, card_hmac(doc, key_hex))
