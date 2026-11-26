# -*- coding: utf-8 -*-
"""Compress finished catalog cards to ``*.json.gz`` (T-231, operator 06.09.2026:
«сжимай карточки в gz»).

Measured on V9_CADJPY_CONS before writing this: gzip-6 takes 40 cards from
33.3 MB to 5.6 MB (x6.0) at 21 MB/s per core; the catalog was 87.3 GB, 82.8
of them JSON. Readers go through python_bridge/catalog/cardfile.py, which
opens either form, so a compressed catalog is the same catalog to the store,
the judges and the drivers.

What is compressed: CARD files only - names shaped SYMBOL_..._<hex id>.json
(run cards, BSK_/HYP_/SCN_ cards). State files (wf_state.json, manifest.json,
arms.json, champions.json, _pareto_front.json, *.cert.json) stay plain, so a
driver that reads its own state never meets a .gz. Skipped whole: a catalog
written to within --quiet-hours, a catalog whose name appears in a live
process's command line, a git-tracked catalog (YEAR_VERIFY), and everything
when the process table cannot be read (unknown is not empty - the rule from
the scratch reaper).

Each card: gzip-6 into <card>.json.gz.tmp, fsync, decompress and compare
BYTES to the original, replace, keep the original mtime, only then remove
the .json. The registry.sqlite3 file_path columns are rewritten to the new
name; cardfile.resolve() covers a registry that was not.

    python -X utf8 scripts/catalog_gzip.py                  # plan (dry)
    python -X utf8 scripts/catalog_gzip.py --apply --workers 2
    python -X utf8 scripts/catalog_gzip.py --apply --only V9_CADJPY_CONS
    python -X utf8 scripts/catalog_gzip.py --apply --max-gb 8   # janitor pass
    python -X utf8 scripts/catalog_gzip.py --inflate V6_EURCAD_V2  # back to .json
"""
import argparse
import concurrent.futures as cf
import glob
import gzip
import importlib.util
import io
import os
import re
import sqlite3
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_ROOT = os.path.join(ROOT, "run_catalog")
LOG = os.path.join(ROOT, "logs", "catalog_gzip.log")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402

CARD_RE = re.compile(r"^[A-Z][A-Z0-9]*_.+_[0-9a-f]{6,}\.json$")
#: КАРТОЧКА МАРАФОНА ЗОВЁТСЯ ПО ДАТЕ СТАРТА, А НЕ ПО СИМВОЛУ И ХЭШУ (14.09.2026).
#: t260_daily_runner кладёт d20220601.json, и образец выше её не принимал - поэтому
#: сжиматель, которого драйвер честно зовёт после КАЖДОЙ ноги с 08.09, молча
#: возвращал "0 каталогов, 0 карточек" и не сжал ни одной. Цена молчания замерена
#: утром 14.09: 18 065 несжатых карточек на 6.0 ГБ при 28 ГБ свободных на C.
#: Это тот самый класс "инструмент есть, вызов есть, работы нет".
DAILY_CARD_RE = re.compile(r"^d\d{8}\.json$")
REGISTRY_TABLES = ("runs", "baskets", "hypotheses", "scenarios")


def is_card_file(name: str) -> bool:
    """A run/basket/hypothesis/scenario card and nothing else."""
    if name.endswith(".cert.json") or ".corrupt-" in name:
        return False
    return bool(CARD_RE.match(name) or DAILY_CARD_RE.match(name))


def _cache_gc():
    spec = importlib.util.spec_from_file_location("cache_gc_for_gzip", os.path.join(ROOT, "scripts", "cache_gc.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def local_cmdlines() -> list:
    try:
        return _cache_gc()._local_cmdlines()
    except Exception:                                    # noqa: BLE001
        return []


def tracked_catalogs(root: str = ROOT) -> set:
    """Catalog directories with files under git (YEAR_VERIFY): compressing
    those would show as deletions in every git status."""
    try:
        r = subprocess.run(["git", "ls-files", "run_catalog"], cwd=root, capture_output=True, text=True, timeout=60)
        out = set()
        for ln in (r.stdout or "").splitlines():
            parts = ln.strip().replace("\\", "/").split("/")
            if len(parts) >= 2:
                out.add(parts[1])
        return out
    except Exception:                                    # noqa: BLE001
        return set()


def catalog_newest_mtime(cat_dir: str) -> float:
    newest = 0.0
    for dp, _dn, fn in os.walk(cat_dir):
        for f in fn:
            try:
                newest = max(newest, os.path.getmtime(os.path.join(dp, f)))
            except OSError:
                pass
    return newest


def plan(root: str = CATALOG_ROOT, quiet_hours: float = 2.0, only=None, cmdlines=None,
         tracked=None, now: float = None) -> dict:
    """{"todo": [(cat_dir, [card paths], bytes)], "skipped": [(name, reason)]}.
    ``cmdlines`` None means "ask the process table"; an EMPTY table is a
    refusal (unknown), reported as skipped for every catalog."""
    now = now or time.time()
    cmdlines = local_cmdlines() if cmdlines is None else cmdlines
    # the compressor's own command line (and the shell that launched it with
    # --only NAME) names the catalog it is about to take: not a writer. The
    # process-identification trap from memory - a substring finds yourself.
    cmdlines = [c for c in cmdlines if "catalog_gzip" not in c]
    tracked = tracked_catalogs() if tracked is None else tracked
    todo, skipped = [], []
    names = sorted(n for n in os.listdir(root) if os.path.isdir(os.path.join(root, n)))
    if only:
        names = [n for n in names if n in set(only)]
    for name in names:
        cat_dir = os.path.join(root, name)
        if name.startswith("_") or name in tracked:
            skipped.append((name, "служебный или под git"))
            continue
        # cards sit at the top of a catalog and, for walk-forward campaigns and
        # the T26 families, one level down (fold directories with their own
        # registry): 58.8 GB at the top, 20.7 GB nested on 06.09.
        cards = [p for p in glob.glob(os.path.join(cat_dir, "*.json")) + glob.glob(os.path.join(cat_dir, "*", "*.json"))
                 if is_card_file(os.path.basename(p))]
        if not cards:
            continue
        if not cmdlines:
            skipped.append((name, "таблица процессов не прочитана - неизвестно, кто пишет"))
            continue
        if any(name in c for c in cmdlines):
            skipped.append((name, "имя каталога в командной строке живого процесса"))
            continue
        age_h = (now - catalog_newest_mtime(cat_dir)) / 3600.0
        if age_h < quiet_hours:
            skipped.append((name, "писали %.1f ч назад (< %.1f)" % (age_h, quiet_hours)))
            continue
        todo.append((cat_dir, sorted(cards), sum(os.path.getsize(p) for p in cards)))
    return {"todo": todo, "skipped": skipped}


def compress_card(path: str) -> tuple:
    """(bytes in, bytes out). Verified byte-for-byte before the plain file goes."""
    st = os.stat(path)
    with io.open(path, "rb") as f:
        raw = f.read()
    gz_path = path + cardfile.GZ
    tmp = gz_path + ".tmp"
    blob = gzip.compress(raw, compresslevel=cardfile.GZIP_LEVEL, mtime=0)
    with io.open(tmp, "wb") as f:
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())
    with io.open(tmp, "rb") as f:
        back = gzip.decompress(f.read())
    if back != raw:
        os.remove(tmp)
        raise RuntimeError("round trip differs: " + path)
    os.replace(tmp, gz_path)
    os.utime(gz_path, (st.st_atime, st.st_mtime))
    os.remove(path)
    return len(raw), len(blob)


def inflate_card(gz_path: str) -> tuple:
    st = os.stat(gz_path)
    with gzip.open(gz_path, "rb") as f:
        raw = f.read()
    path = gz_path[:-len(cardfile.GZ)]
    tmp = path + ".tmp"
    with io.open(tmp, "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    os.utime(path, (st.st_atime, st.st_mtime))
    os.remove(gz_path)
    return st.st_size, len(raw)


def update_registry(cat_dir: str, renames: list) -> int:
    """Point registry.sqlite3 file_path columns at the new names. ``renames``
    is [(old_path, new_path)]. Rows are matched by BASENAME and the column
    keeps its own style: registries hold relative paths with mixed
    separators ('run_catalog/V9_X\\CARD.json') or, before the 2026-07-09
    move, absolute ones rooted at the old tree - only the suffix changes."""
    db = os.path.join(cat_dir, "registry.sqlite3")
    if not os.path.exists(db) or not renames:
        return 0
    n = 0
    conn = sqlite3.connect(db)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for t in REGISTRY_TABLES:
            if t not in tables:
                continue
            for old, new in renames:
                if new.endswith(cardfile.GZ):
                    cur = conn.execute("UPDATE %s SET file_path = file_path || ? WHERE file_path LIKE ?" % t,
                                       (cardfile.GZ, "%" + os.path.basename(old)))
                else:
                    cur = conn.execute("UPDATE %s SET file_path = substr(file_path, 1, length(file_path) - ?) "
                                       "WHERE file_path LIKE ?" % t,
                                       (len(cardfile.GZ), "%" + os.path.basename(old)))
                n += cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return n


def apply_catalog(cat_dir: str, cards: list, workers: int = 2, direction: str = "gz") -> dict:
    fn = compress_card if direction == "gz" else inflate_card
    total_in = total_out = 0
    renames, errors = [], []
    with cf.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = {ex.submit(fn, p): p for p in cards}
        for fut in cf.as_completed(futs):
            p = futs[fut]
            try:
                a, b = fut.result()
            except Exception as e:                       # noqa: BLE001
                errors.append((p, str(e)))
                continue
            total_in += a
            total_out += b
            new = p + cardfile.GZ if direction == "gz" else p[:-len(cardfile.GZ)]
            renames.append((p, new))
    rows = 0
    by_dir = {}
    for old, new in renames:
        by_dir.setdefault(os.path.dirname(old), []).append((old, new))
    for d, rn in by_dir.items():
        rows += update_registry(d, rn)
    return {"in": total_in, "out": total_out, "n": len(renames), "registry_rows": rows, "errors": errors}


def _log(line: str) -> None:
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with io.open(LOG, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
    except OSError:
        pass


LOCK = os.path.join(ROOT, "logs", "catalog_gzip.lock")
LOCK_STALE_S = 3 * 3600


def take_lock(path: str = LOCK, now: float = None) -> bool:
    """One compressor at a time: the janitor's bounded pass and a hand-launched
    full run would otherwise race on the same card (both verify before they
    delete, so no data is lost, but every collision is an error line). A lock
    older than three hours is a dead owner and is taken over."""
    now = now or time.time()
    try:
        if os.path.exists(path) and now - os.path.getmtime(path) > LOCK_STALE_S:
            os.remove(path)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except FileExistsError:
        return False
    except OSError:
        return True


def release_lock(path: str = LOCK) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def run(apply: bool, quiet_hours: float, only, workers: int, max_gb: float, force: bool = False) -> dict:
    # LOCK is read here, at call time, on purpose: a default argument binds
    # the path at import and a test that monkeypatches LOCK would then take
    # the REAL lock and compress the REAL catalog - which is exactly what
    # happened on 06.09 (31 catalogs, 15 917 cards, before the timeout).
    lock = LOCK
    if apply and not take_lock(lock):
        print("компрессор уже идёт (%s) - этот проход пропущен" % lock)
        return {"cats": 0, "cards": 0, "in": 0, "out": 0, "skipped": [("*", "замок занят")]}
    try:
        return _run(apply, quiet_hours, only, workers, max_gb, force)
    finally:
        if apply:
            release_lock(lock)


def _run(apply: bool, quiet_hours: float, only, workers: int, max_gb: float, force: bool = False) -> dict:
    pl = plan(quiet_hours=quiet_hours, only=only, cmdlines=(["--force"] if force else None))
    todo, skipped = pl["todo"], pl["skipped"]
    budget = max_gb * 2**30 if max_gb else None
    done_in = done_out = n_cards = n_cats = 0
    for cat_dir, cards, size in todo:
        name = os.path.basename(cat_dir)
        if budget is not None and done_in + size > budget and n_cats > 0:
            print("  бюджет %.1f ГБ исчерпан, остальное в следующий проход" % max_gb)
            break
        if not apply:
            print("  %-42s %5d карт. %7.1f МБ" % (name, len(cards), size / 2**20))
            n_cards += len(cards)
            done_in += size
            n_cats += 1
            continue
        t0 = time.time()
        r = apply_catalog(cat_dir, cards, workers=workers)
        dt = time.time() - t0
        ratio = (r["in"] / r["out"]) if r["out"] else 0.0
        line = "%-42s %5d карт. %7.1f -> %6.1f МБ (x%.1f) за %.0f с, реестр %d строк%s" % (
            name, r["n"], r["in"] / 2**20, r["out"] / 2**20, ratio, dt, r["registry_rows"],
            "; ОШИБОК %d" % len(r["errors"]) if r["errors"] else "")
        print("  " + line, flush=True)
        _log(line)
        for p, e in r["errors"][:5]:
            print("    ОШИБКА %s: %s" % (os.path.basename(p), e))
        done_in += r["in"]
        done_out += r["out"]
        n_cards += r["n"]
        n_cats += 1
    if apply:
        tot = "ИТОГ: %d каталогов, %d карточек, %.2f -> %.2f ГБ" % (n_cats, n_cards, done_in / 2**30, done_out / 2**30)
        _log(tot)
    else:
        tot = "ПЛАН: %d каталогов, %d карточек, %.2f ГБ на входе (ожидается ~x6)" % (n_cats, n_cards, done_in / 2**30)
    print(tot)
    if skipped:
        print("пропущено %d:" % len(skipped))
        for name, why in skipped[:25]:
            print("  %-42s %s" % (name, why))
        if len(skipped) > 25:
            print("  ... ещё %d" % (len(skipped) - 25))
    return {"cats": n_cats, "cards": n_cards, "in": done_in, "out": done_out, "skipped": skipped}


def inflate(name: str, workers: int = 2) -> dict:
    cat_dir = os.path.join(CATALOG_ROOT, name)
    cards = sorted(glob.glob(os.path.join(cat_dir, "*.json.gz")))
    r = apply_catalog(cat_dir, cards, workers=workers, direction="inflate")
    line = "%s: распаковано %d карточек, реестр %d строк%s" % (
        name, r["n"], r["registry_rows"], "; ОШИБОК %d" % len(r["errors"]) if r["errors"] else "")
    print(line)
    _log("inflate " + line)
    return r


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--apply", action="store_true", help="без флага - только план")
    ap.add_argument("--only", nargs="*", help="имена каталогов")
    ap.add_argument("--quiet-hours", type=float, default=2.0, help="не трогать каталог, писанный позже")
    ap.add_argument("--workers", type=int, default=2, help="потоков gzip (локально 2-4 ядра)")
    ap.add_argument("--max-gb", type=float, default=0.0, help="потолок входных ГБ за проход (джанитор)")
    ap.add_argument("--force", action="store_true", help="не спрашивать таблицу процессов")
    ap.add_argument("--inflate", metavar="CATALOG", help="обратно в .json (для старого скрипта)")
    a = ap.parse_args()
    if a.inflate:
        r = inflate(a.inflate, workers=a.workers)
        return 1 if r["errors"] else 0
    run(a.apply, a.quiet_hours, a.only, a.workers, a.max_gb, force=a.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
