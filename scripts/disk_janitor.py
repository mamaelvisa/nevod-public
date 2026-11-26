# -*- coding: utf-8 -*-
"""Disk janitor: keeps the cache volume above a floor, by itself, forever.

WHY THIS EXISTS (2026-08-11). The volume holding the tick cache filled to
ZERO while five campaigns ran. Two wave campaigns and every OOS leg of a
gold walk-forward fold died on `errno 28`, and a walk-forward fold became
a permanent hole. Nothing was broken - the cache simply grows: every new
window materializes a derived mmap layer (24 bytes/tick, ~9 GB for a
4-year gold window), every killed process leaves atomic-write debris,
every campaign leaves a TEMP optuna dir behind, and refetches leave
superseded vintages.

Cleanup tools already existed (scripts/cache_gc.py) and the FARM has run
them on a nightly timer since 2026-08-06. This box did not: cleaning was
a thing a human remembered to do. It filled up at 10:00 on a Tuesday.

The policy, in one sentence: when free space falls under the floor, spend
the CHEAPEST reclaimable bytes first and stop as soon as the target is
met - because every tier below the first costs rebuild time later.

  tier 1  orphan '.<pid>.tmp' debris      cost: none (pure garbage)
  tier 2  orphan setka_optuna_* TEMP dirs cost: none (dead campaigns)
  tier 3  superseded vintages             cost: none (newest covers them)
  tier 4  covered sub-windows             cost: re-slice from the covering
  tier 5  derived sidecars not open now   cost: rebuild, minutes per window

Tier 5 is the emergency lever and never touches a file another process
holds open. NOTHING here can delete source data: parquet vintages are
dropped only when a strictly larger one exists, and human-signed windows
are never touched (cache_gc guards, pinned by tests).

    python -X utf8 scripts/disk_janitor.py                  # check + act once
    python -X utf8 scripts/disk_janitor.py --dry-run        # show the plan
    python -X utf8 scripts/disk_janitor.py --watch 900      # every 15 min
    python -X utf8 scripts/disk_janitor.py --status         # numbers only

Install as a Windows scheduled task (the durable form):
    powershell -ExecutionPolicy Bypass -File scripts/install_disk_janitor_task.ps1
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# Appended LAST so nothing in scripts/ can shadow another import; needed
# only to reach winquiet, which stops pythonw's children from flashing
# console windows on the operator's desktop.
sys.path.append(os.path.join(ROOT, "scripts"))

import winquiet  # noqa: E402,F401
import stan_alert  # noqa: E402

CACHE = os.path.join(ROOT, "tick_cache")          # a junction to D: locally
JOURNAL = os.path.join(ROOT, "logs", "disk_janitor.jsonl")
#: where the janitor remembers when it last TOLD a shortage (06.10.2026). The cards volume sat under its floor for days, there is nothing the janitor can do about it (cards are never
#: deleted) and the same crit text went to assistant on every 15-minute run: 270 times in one week, on top of the health sweep's own six-hourly alarm for the same volume. A shortage is told
#: when it begins, again every ALERT_COOLDOWN_H hours, and at once when it got ALERT_WORSE_GB worse than at the last telling (the farm had the same cure on 18.08).
ALERT_STATE = os.path.join(ROOT, "logs", "disk_janitor_alert.json")
ALERT_COOLDOWN_H = 6.0
ALERT_WORSE_GB = 2.0

# Defaults are tied to what the fleet policy already believes: a worker
# refuses to start under DISK_FLOOR_GB, so the janitor must keep the
# volume comfortably above that, not merely at it.
try:
    from python_bridge.fleet_policy import DISK_FLOOR_GB
except Exception:                                  # noqa: BLE001
    DISK_FLOOR_GB = 15.0
DEFAULT_FLOOR_GB = DISK_FLOOR_GB * 2               # act at 30
DEFAULT_TARGET_GB = DISK_FLOOR_GB * 4              # clean up to 60

# (name, cache_gc argv tail, "costs rebuild?") - cheapest first.
TIERS = [
    # T-263 (08.09): брошенный лок стоит не места, а ЧАСОВ - каждый воркер,
    # наткнувшийся на него, спит до таймаута; поэтому он метётся первым, хотя
    # освобождает нули байт.
    ("locks",      ["--locks"],                  False),
    ("tmp",        ["--tmp"],                    False),
    ("optuna-tmp", ["--optuna-tmp"],             False),
    ("vintages",   [],                           False),
    ("covered",    ["--covered"],                False),
    ("sidecars",   ["--unused-now"],             True),
]


# ---------------------------------------------------------------------------
# ТОМ С КАРТОЧКАМИ (T-299, 15.09.2026)
#
# Уборщик вёл ДВА тома - кэш этой машины и /data фермы, - и ни один из них не
# был тем, который кончался. Карточки, рабочий сор кампаний и рабочие деревья
# агентов лежат на C:, вместе с самим репозиторием и системой; 15.09 там
# осталось 15.2 ГБ из 238.5 при дисковом поле флота 15.0, и никто этого не
# видел, потому что уборщик смотрел на D: (57 ГБ свободных) и докладывал
# "уборка не нужна". Прибор, отвечающий не на тот вопрос - это четвёртая форма
# ошибки адреса из хроники, и вот она в чистом виде.
#
# КАРТОЧКИ НЕ УДАЛЯЮТСЯ НИКОГДА. Это продукт, на него ссылаются конфиги живых
# ботов и паспорта; том с карточками уборщик ВЕДЁТ (место, тревога, счёт
# кампаний), а освобождает на нём только рабочий сор - подкаталоги заданий,
# каталоги кампаний в TEMP и мёртвые записи scratch.
CARDS = os.path.join(ROOT, "run_catalog")

#: ярусы, освобождающие ТОМ С КАРТОЧКАМИ. Ни один не стоит пересборки: это
#: сор, а не производные данные. Ярусы ленты (locks/tmp/vintages/covered/
#: sidecars) здесь бесполезны - они чистят другой том.
CARD_TIERS = [
    ("studies",       ["--studies"],     False),
    ("optuna-tmp",    ["--optuna-tmp"],  False),
    ("scratch-local", ["--scratch"],     False),
]


def tiers_for(host: str) -> list:
    """Ярусы, применимые к тому этого хоста. Список, а не фильтр по имени:
    ярус ленты на томе карточек не 'неуместен', его там просто нет."""
    return CARD_TIERS if host == "cards" else TIERS


def card_families(root: str = None) -> list:
    """[(семейство, карточек, байт, время последней записи)] - во что обходится
    ОДНА кампания.

    Семейство получается вычёркиванием символа из имени каталога:
    T260_CENT_AUDCAD_M24 -> T260_CENT_<SYM>_M24. Кампания это и есть семейство:
    один профиль, одно окно, все ноги. Считается ЗАМЕРОМ по каталогу, а не по
    памяти о том, сколько карточек было в прошлый раз.
    """
    root = root or CARDS
    fams = {}
    if not os.path.isdir(root):
        return []
    for e in os.scandir(root):
        if not e.is_dir(follow_symlinks=False):
            continue
        parts = e.name.split("_")
        key = "_".join("<SYM>" if len(p) in (6, 7) and p.isupper() and p.isalpha()
                       else p for p in parts)
        n = b = 0
        newest = 0.0
        for dp, _dn, fn in os.walk(e.path):
            for f in fn:
                try:
                    fp = os.path.join(dp, f)
                    b += os.path.getsize(fp)
                    newest = max(newest, os.path.getmtime(fp))
                    n += 1
                except OSError:
                    pass
        f = fams.setdefault(key, [0, 0, 0.0])
        f[0] += n
        f[1] += b
        f[2] = max(f[2], newest)
    return sorted(((k, v[0], v[1], v[2]) for k, v in fams.items()),
                  key=lambda x: -x[2])


def card_report(free: float, fams: list, floor: float) -> list:
    """Строки доклада по тому карточек. Чистая: число кампаний в запасе - это
    вывод, который обязан быть проверяемым без диска."""
    total_n = sum(f[1] for f in fams)
    total_b = sum(f[2] for f in fams)
    L = ["[cards] свободно %.1f ГБ (пол %.0f), карточек %d на %.1f ГБ, "
         "средняя %.2f МБ"
         % (free, floor, total_n, total_b / 2**30,
            total_b / max(1, total_n) / 2**20)]
    if not fams:
        return L + ["[cards] каталог карточек пуст - считать кампании не из чего"]
    # ТРИ, а не одна: самая дорогая семья в каталоге может быть древним свипом,
    # и запас, посчитанный по ней, отвечает не на тот вопрос. Рядом обязаны
    # стоять сегодняшние кампании, иначе число красивое и бесполезное.
    def line(tag, f):
        gb = f[2] / 2**30
        # МБ НА КАРТОЧКУ стоит рядом не для красоты: семья ИДУЩЕЙ кампании
        # неполна, и запас "в таких кампаниях" по ней завышен. Цена карточки
        # от полноты не зависит - на неё и надо умножать (T-299).
        return ("[cards] %-9s %-26s %7d карточек  %6.2f ГБ  %5.2f МБ/карточка"
                "  запаса на %5.1f таких"
                % (tag, f[0], f[1], gb, f[2] / max(1, f[1]) / 2**20,
                   free / gb if gb > 0 else float("inf")))
    for f in fams[:3]:
        L.append(line("крупные", f))
    # САМАЯ СВЕЖАЯ отдельной строкой: крупнейшая семья в каталоге может быть
    # древним свипом, и запас, посчитанный по ней, отвечает не на тот вопрос -
    # спрашивают про кампанию, которую гоняют СЕЙЧАС (T-299).
    fresh = max(fams, key=lambda f: f[3]) if fams else None
    if fresh is not None and fresh is not fams[0]:
        L.append(line("последняя", fresh))
    return L

HOSTS = ("local", "farm", "cards")
#: адрес и путь фермы берём У САМОГО cache_gc - иначе однажды они разойдутся
#: (потолок воркеров уже размножался literal-ом дважды, см. fleet_policy)
def _farm_consts():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "cache_gc_for_janitor", os.path.join(ROOT, "scripts", "cache_gc.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.REMOTE, m.REMOTE_CACHE


try:
    REMOTE, REMOTE_CACHE = _farm_consts()
except Exception:                                   # noqa: BLE001
    REMOTE, REMOTE_CACHE = "worker@192.0.2.40", "/data/tick_cache"


def free_gb(host: str = "local") -> float:
    """Свободное место тома с кэшем на этой машине или на ферме.

    ФЕРМА НУЖНА ЗДЕСЬ ПО ФАКТУ (2026-08-11): пока уборщик вёл только
    локальный том, /data на FARMNODE дорос до 150 из 158 ГБ - воркеры там
    перестали стартовать вовсе, и заметил это только флотский монитор,
    которому я в тот же час чуть не заглушил голос. Управлять одним томом
    из двух - это не половина решения, а ложное чувство, что вопрос закрыт.

    Недоступная ферма возвращает NaN: «не знаю» не должно читаться как
    «полно места» (и как «места нет» тоже - за связь отвечает монитор).
    """
    if host == "local":
        return shutil.disk_usage(os.path.realpath(CACHE)).free / 2**30
    if host == "cards":
        return shutil.disk_usage(os.path.realpath(CARDS)).free / 2**30
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", REMOTE,
             f"df -B1 --output=avail {REMOTE_CACHE} | tail -1"],
            capture_output=True, text=True, timeout=60, errors="replace")
        return float((r.stdout or "0").strip() or 0) / 2**30
    except Exception:                               # noqa: BLE001
        return float("nan")


#: ярусы, которых на ферме не существует: setka_optuna_* лежат в TEMP той
#: машины, где ЗАПУЩЕНА кампания, то есть всегда локально
LOCAL_ONLY_TIERS = {"optuna-tmp"}


def plan(free: float, floor: float, target: float,
         host: str = "local") -> list:
    """Which tiers to run, given the free space right now.

    Pure on purpose: the decision is the part that must be inspectable
    and testable, the deletion is the part that must be careful.
    """
    if free != free:                       # NaN: ферма не отвечает
        return []
    if free >= floor:
        return []
    tiers = [name for name, _argv, costs in tiers_for(host) if not costs
             and not (host == "farm" and name in LOCAL_ONLY_TIERS)]
    # The expensive tier joins only when the free tiers plainly cannot
    # cover the gap: below half the floor we are already in the failure
    # zone (campaigns write GB-sized sidecars per trial).
    # На томе карточек дорогого яруса НЕТ: сайдкары лежат на ленте, а
    # карточки не удаляются никогда - придумать себе рычаг, которого нет,
    # значит соврать вызывающему (T-299).
    if host != "cards" and (free < floor / 2 or free < target / 4):
        tiers.append("sidecars")
    return tiers


def _run_tier(name: str, dry: bool, target: float,
              host: str = "local") -> dict:
    # winquiet.python_exe, not sys.executable: under pythonw the latter
    # breeds console-less grandchildren whose ssh windows flash visibly.
    argv = [winquiet.python_exe(), "-X", "utf8", os.path.join(ROOT, "scripts",
                                                             "cache_gc.py")]
    tail = dict((n, a) for n, a, _c in tiers_for(host))[name]
    argv += tail
    if host == "farm":
        argv.append("--remote")
    if name == "sidecars":
        argv += ["--target-free-gb", str(target)]
    if not dry:
        argv.append("--apply")
    t0 = time.time()
    r = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=3600)
    out = (r.stdout or "") + (r.stderr or "")
    locked = 0
    for line in out.splitlines():
        if "пропущено занятых файлов" in line:
            try:
                locked = int(line.rsplit(":", 1)[1].strip())
            except ValueError:
                pass
    return {"tier": name, "host": host, "rc": r.returncode,
            "seconds": round(time.time() - t0, 1), "locked_skipped": locked,
            "tail": out.strip().splitlines()[-1][:200] if out.strip() else ""}


def _journal(entry: dict) -> None:
    """One line per sweep, append-only.

    The journal is what makes a silent janitor auditable: 'the disk was
    fine all week' and 'the janitor never ran' look identical from the
    outside, and only the log tells them apart.
    """
    try:
        os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as e:
        # Journalling must never be the reason a cleanup does not happen -
        # least of all when the failure is the disk being full.
        print(f"журнал не записан ({type(e).__name__}) - уборка продолжается")


def _alert_state() -> dict:
    try:
        with open(ALERT_STATE, encoding="utf-8") as fh:
            st = json.load(fh)
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        return {}


def _alert_write(st: dict) -> None:
    try:
        os.makedirs(os.path.dirname(ALERT_STATE), exist_ok=True)
        tmp = "%s.%d.tmp" % (ALERT_STATE, os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
        os.replace(tmp, ALERT_STATE)
    except OSError:
        pass                                  # the memory of an alert is never the reason a cleanup does not happen


def _alert_due(host: str, free: float, now: float = None) -> bool:
    """Whether the shortage of `host` is to be TOLD now: the first time, after ALERT_COOLDOWN_H hours, or when the free space fell by ALERT_WORSE_GB since the last telling.
    When it is, the telling is remembered.  A state that cannot be read tells: a broken memory never silences a shortage."""
    now = time.time() if now is None else now
    last = _alert_state().get(host)
    due = True
    if isinstance(last, dict):
        try:
            due = ((now - float(last["ts"])) / 3600.0 >= ALERT_COOLDOWN_H) or (float(last["free"]) - free >= ALERT_WORSE_GB)
        except (KeyError, TypeError, ValueError):
            due = True
    if due:
        st = _alert_state()
        st[host] = {"ts": now, "free": round(free, 2)}
        _alert_write(st)
    return due


def _alert_clear(host: str) -> None:
    """The volume is above its floor again: the next shortage is a NEW one and is told at once."""
    st = _alert_state()
    if host in st:
        del st[host]
        _alert_write(st)


def _alert(text: str, severity: str = "crit") -> None:
    """The same channel every other unattended failure uses - since T-483
    (28.09.2026) a TEXT notification to the operator's assistant assistant via
    scripts/stan_alert.py, the old voice (alert_user.ps1) only as its
    fallback. "crit": both callers say the floor was NOT restored, i.e. the
    space is running out and the janitor has no lever left. Never raises."""
    if stan_alert.notify("disk_janitor.py", text, severity=severity) == "lost":
        print(f"тревогу озвучить не удалось (stan_alert -> lost): {text}")


#: Zip-extraction debris of the shell (26.10.2026): a process of the operator's other projects extracted the same zip about every 4 seconds
#: for 28 hours and left 24 000 folders named <GUID>_<name>.zip.<hash> in %TEMP%\1 - 7.6 GB, the disk of this machine went from 38 to 31 GB
#: overnight with nobody at the desk. The folders are pure temp (extraction copies of a zip that still exists), so they are swept by THEIR
#: STRICT NAME and age, whatever the free space is, at every pass.
TEMP_ZIP_DIR = os.path.join(os.environ.get("TEMP") or os.environ.get("TMP") or "", "1")
ZIP_DEBRIS = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}_.+\.zip\.[0-9a-f]{3,}$", re.I)
ZIP_DEBRIS_AGE_H = 3.0


def _clear_readonly(func, path, exc_info):
    """rmtree onerror: files the shell extracts from a zip are READ-ONLY (measured 26.10: PermissionError on all 21 388 folders)."""
    import stat
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        raise


def sweep_zip_debris(root: str = None, age_h: float = ZIP_DEBRIS_AGE_H, dry: bool = False, now: float = None) -> dict:
    """Delete the zip-extraction folders older than age_h in root (default %TEMP%\1). Only a DIRECTORY whose whole name matches
    ZIP_DEBRIS, not a link, is touched; anything else in the folder is left alone. Returns the counts."""
    root = root or TEMP_ZIP_DIR
    now = time.time() if now is None else now
    res = {"root": root, "found": 0, "deleted": 0, "failed": 0, "bytes": 0}
    try:
        names = os.listdir(root)
    except OSError:
        return res
    for n in names:
        if not ZIP_DEBRIS.match(n):
            continue
        p = os.path.join(root, n)
        try:
            st = os.lstat(p)
            if not os.path.isdir(p) or os.path.islink(p) or (getattr(st, "st_file_attributes", 0) & 0x400):
                continue
            if now - st.st_mtime < age_h * 3600.0:
                continue
            res["found"] += 1
            if dry:
                continue
            shutil.rmtree(p, onerror=_clear_readonly)
            res["deleted"] += 1
        except OSError:
            res["failed"] += 1
    return res


def sweep(floor: float, target: float, dry: bool = False,
          host: str = "local") -> dict:
    before = free_gb(host)
    todo = plan(before, floor, target, host)
    entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "host": host,
             "free_before": None if before != before else round(before, 2),
             "floor": floor, "target": target, "dry_run": dry, "tiers": []}
    if before != before:                   # NaN
        entry["verdict"] = "недоступен"
        _journal(entry)
        print(f"[{host}] не отвечает - пропускаю (за связь отвечает монитор)")
        return entry
    if not todo:
        entry["verdict"] = "уборка не нужна"
        _journal(entry)
        if not dry:
            _alert_clear(host)
        print(f"[{host}] свободно {before:.1f} ГБ >= пола {floor:.0f} - "
              f"уборка не нужна")
        return entry

    print(f"[{host}] свободно {before:.1f} ГБ < пола {floor:.0f} ГБ - уборка: "
          f"{', '.join(todo)}")
    for name in todo:
        res = _run_tier(name, dry, target, host)
        now = free_gb(host)
        res["free_after"] = round(now, 2)
        entry["tiers"].append(res)
        print(f"  {name}: rc={res['rc']} {res['seconds']}s -> свободно "
              f"{now:.1f} ГБ" +
              (f" (пропущено занятых: {res['locked_skipped']})"
               if res["locked_skipped"] else ""))
        if not dry and now >= target:
            break                       # stop paying rebuild costs early

    after = free_gb(host)
    if not dry and after < floor and host != "cards" and "sidecars" not in todo:
        # LAST RESORT BEFORE WAKING A HUMAN (found in production on the very
        # first run at a raised floor, 2026-08-11): the plan is computed
        # ONCE from the free space at entry, so a shortage that looked mild
        # then could not promote itself afterwards - the janitor alerted an
        # operator without ever trying its strongest lever. Paying a rebuild
        # is always cheaper than a person.
        print("  даровые ярусы пол не восстановили - включаю платный "
              "(пересборка сайдкаров)")
        res = _run_tier("sidecars", dry, target, host)
        res["free_after"] = round(free_gb(host), 2)
        res["escalated"] = True
        entry["tiers"].append(res)
        after = free_gb(host)
        print(f"  sidecars: rc={res['rc']} {res['seconds']}s -> свободно "
              f"{after:.1f} ГБ")

    entry["free_after"] = round(after, 2)
    entry["reclaimed_gb"] = round(after - before, 2)
    if not dry and after < floor:
        entry["verdict"] = "ПОЛ НЕ ВОССТАНОВЛЕН"
        _journal(entry)
        if host == "cards":
            if _alert_due(host, after):
                _alert(f"Том с карточками не убрался: свободно {after:.0f} "
                       f"гигабайт при поле {floor:.0f}. Карточки не удаляются - "
                       f"нужен человек: снять старые корпуса или расширить том.")
        elif host == "local":
            if _alert_due(host, after):
                _alert(f"Уборка диска на этой машине не помогла: свободно "
                       f"{after:.0f} гигабайт при поле {floor:.0f}. Кампании "
                       f"будут падать на нехватке места. Нужен человек.")
        else:
            # FARM SHORTAGE IS LOG-ONLY (operator, 2026-08-18: "прибей
            # голосовой ворнинг про нехватку места на FARMNODE"). /data sat
            # 1-2 GB under the 30 GB action boundary with every window
            # human-pinned, so the janitor had no lever left and the voice
            # repeated every 15 minutes carrying no possible action. A real
            # fill-up still wakes a human: farmnode_watchdog voices at >= 90%
            # used (~16 GB free on the 158 GB volume), which is also where
            # workers refuse to start (DISK_FLOOR_GB 15).
            print(f"  [farm] пол не восстановлен ({after:.0f} ГБ < "
                  f"{floor:.0f}) - голос отключён (оператор 2026-08-18), "
                  f"только журнал")
        return entry
    entry["verdict"] = "ок"
    _journal(entry)
    if not dry:
        _alert_clear(host)
    print(f"[{host}] итог: {before:.1f} -> {after:.1f} ГБ "
          f"(+{after - before:.1f})")
    return entry


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--floor-gb", type=float, default=DEFAULT_FLOOR_GB,
                    help=f"act when free space drops below this "
                         f"(default {DEFAULT_FLOOR_GB:g}, = 2x the fleet's "
                         f"worker disk floor)")
    ap.add_argument("--target-gb", type=float, default=DEFAULT_TARGET_GB,
                    help=f"clean up to this much free (default "
                         f"{DEFAULT_TARGET_GB:g})")
    ap.add_argument("--dry-run", action="store_true",
                    help="show what each tier would reclaim, delete nothing")
    ap.add_argument("--watch", type=float, default=None, metavar="SECONDS",
                    help="run forever, checking every N seconds")
    ap.add_argument("--status", action="store_true",
                    help="print free space and the plan, then exit")
    ap.add_argument("--cards-detail", action="store_true",
                    help="с --status: пересчитать семейства карточек и "
                         "назвать ЧИСЛОМ цену одной кампании и запас в "
                         "кампаниях (обход каталога, десятки секунд)")
    ap.add_argument("--hosts", default="local,farm,cards",
                    help="какие тома вести: local (лента), farm (/data) "
                         "и cards (том с карточками). По умолчанию все три: "
                         "ферма дорастала до 150 из 158 ГБ, пока за ней никто "
                         "не следил, а том карточек 15.09 сел на 15.2 из "
                         "238.5 ГБ, пока уборщик смотрел на ленту")
    a = ap.parse_args()
    hosts = [h.strip() for h in a.hosts.split(",") if h.strip() in HOSTS]
    if not hosts:
        print(f"неизвестные хосты: {a.hosts} (известны: {', '.join(HOSTS)})")
        return 2

    if a.target_gb < a.floor_gb:
        print("цель не может быть ниже пола - поправь --target-gb")
        return 2

    if a.status:
        print(f"кэш local: {CACHE} -> {os.path.realpath(CACHE)}")
        print(f"кэш farm:  {REMOTE}:{REMOTE_CACHE}")
        print(f"карточки:  {CARDS} -> том "
              f"{os.path.splitdrive(os.path.realpath(CARDS))[0] or '/'}")
        for h in hosts:
            f = free_gb(h)
            if f != f:
                print(f"[{h}] не отвечает")
                continue
            todo = plan(f, a.floor_gb, a.target_gb, h)
            print(f"[{h}] свободно {f:.1f} ГБ | пол {a.floor_gb:g} | "
                  f"цель {a.target_gb:g} | план: "
                  f"{', '.join(todo) if todo else 'ничего не нужно'}")
            if h == "cards" and a.cards_detail:
                for line in card_report(f, card_families(), a.floor_gb):
                    print(line)
        return 0

    if a.watch:
        print(f"уборщик запущен: {', '.join(hosts)}, проверка каждые "
              f"{a.watch:g} с, пол {a.floor_gb:g} ГБ, цель "
              f"{a.target_gb:g} ГБ", flush=True)
        while True:
            try:
                z = sweep_zip_debris(dry=a.dry_run)
                if z["deleted"] or z["failed"]:
                    print(f"мусор распаковки zip в Temp/1: удалено {z['deleted']}, не вышло {z['failed']}", flush=True)
                for h in hosts:
                    sweep(a.floor_gb, a.target_gb, a.dry_run, h)
            except Exception as e:                  # noqa: BLE001
                # A janitor that dies is a janitor that is not there when
                # the disk fills - log and keep going.
                print(f"проход упал ({type(e).__name__}: {str(e)[:120]}) - "
                      f"продолжаю", flush=True)
            sys.stdout.flush()
            time.sleep(a.watch)
    else:
        z = sweep_zip_debris(dry=a.dry_run)
        print(f"мусор распаковки zip в Temp/1: найдено {z['found']}, удалено {z['deleted']}, не вышло {z['failed']}")
        for h in hosts:
            sweep(a.floor_gb, a.target_gb, a.dry_run, h)
    return 0


if __name__ == "__main__":
    sys.exit(main())
