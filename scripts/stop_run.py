"""Stop a lab run properly: the driver AND everything it owns, verified.

THE ONLY SUPPORTED WAY TO STOP A RUN. A bare Stop-Process on the driver is
what produced the 13.08.2026 mess: four orphaned pool workers (one of them
holding a full core for hours on a result nobody could collect) and a
PowerShell chain wedged for seven hours on a pipe the orphans still held
open. The mechanics are in proc_tree.py's docstring.

    python -X utf8 scripts/stop_run.py --pid 24540              # что БЫ снял
    python -X utf8 scripts/stop_run.py --pid 24540 --apply
    python -X utf8 scripts/stop_run.py --match floor_ab.py      # по строке
    python -X utf8 scripts/stop_run.py --orphans --apply        # только сироты

DRY RUN BY DEFAULT, like fleet_heal.py. Nothing dies without --apply.

--match takes the FIRST token you would grep for and refuses when it hits
more than one driver, instead of guessing. It also excludes this process
and its ancestors: `--match floor_ab` appears in this tool's own command
line, and a naive search finds the diagnosis instead of the disease.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from scripts.proc_tree import (                               # noqa: E402
    MIN_AGE_SEC, find_by_match, find_orphans, kill_verified, snapshot,
    stop_tree)

LOG = os.path.join(ROOT, "logs", "stop_run.log")


def _journal(lines: list[str]) -> None:
    """Every stop is written down. An unexplained gap in a chain log is
    exactly what cost seven hours - the kill left no trace anywhere."""
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"===== {stamp} =====\n")
            for ln in lines:
                f.write(ln + "\n")
    except Exception:                                         # noqa: BLE001
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="снять прогон вместе с его воркерами")
    ap.add_argument("--pid", type=int, help="pid драйвера")
    ap.add_argument("--match", help="подстрока командной строки драйвера")
    ap.add_argument("--orphans", action="store_true",
                    help="снять всех сирот пулов на машине")
    # ГРАЦИЯ - НЕ КОНСТАНТА (13.08.2026). По умолчанию 120 с: это защита
    # периодического лекаря от гонки на старте чужого пула. Но подметание
    # СРАЗУ ПОСЛЕ шага - другой случай: владелец только что кончился, и всё,
    # что его называет, мусор по определению. С константой 120 первый же
    # опыт напоролся на своё: подметальщик напечатал «сирот пулов нет», а
    # двое были живы - просто моложе грации. Прибор, отчитавшийся об
    # отсутствии того, что есть, - ровно та поломка, ради которой всё это.
    ap.add_argument("--min-age", type=float, default=None,
                    help="возраст сироты в секундах, с которого её снимать "
                         "(по умолчанию 120; после шага цепочки - 5)")
    ap.add_argument("--apply", action="store_true", help="действительно снять")
    a = ap.parse_args(argv)

    if not (a.pid or a.match or a.orphans):
        ap.error("нужен --pid, --match или --orphans")

    said: list[str] = []

    def say(msg: str = "") -> None:
        print(msg, flush=True)
        said.append(msg)

    rc = 0
    if a.orphans:
        min_age = MIN_AGE_SEC if a.min_age is None else a.min_age
        orph = find_orphans(min_age=min_age)
        if not orph:
            young = [p for p in find_orphans(min_age=0.0)]
            if young:
                # never silently say "clean" while something is standing there
                say(f"сирот старше {min_age:.0f} с нет, но {len(young)} моложе "
                    f"(pid {', '.join(str(p['pid']) for p in young)}) - "
                    f"снять их: --orphans --min-age 0 --apply")
            else:
                say("сирот пулов нет")
        else:
            say(f"сирот пулов: {len(orph)}")
            for p in orph:
                say(f"   pid={p['pid']:>6} владелец {p['declared_parent']} мёртв, "
                    f"возраст {p['age']:.0f} с")
            killed, refused = kill_verified(orph, a.apply, log=say)
            if a.apply:
                say(f"снято {killed}, отказов {len(refused)}")
            else:
                say("СУХОЙ ПРОГОН - никто не тронут. Повторить с --apply")

    if a.pid or a.match:
        pid = a.pid
        if pid is None:
            hits = find_by_match(a.match)
            drivers = [p for p in hits if not p["pool_child"]]
            if not drivers:
                say(f"по «{a.match}» драйверов не найдено")
                _journal(said)
                return 1
            if len(drivers) > 1:
                say(f"по «{a.match}» найдено {len(drivers)} драйверов - уточните --pid:")
                for p in drivers:
                    say(f"   pid={p['pid']:>6} {p['cmd'][:140]}")
                _journal(said)
                return 2
            pid = drivers[0]["pid"]
        res = stop_tree(pid, a.apply, log=say)
        if not res["found"]:
            say(f"pid={pid} уже нет")
        rc = 1 if res.get("left") and a.apply else 0

    # A stop is not finished while any orphan of it is still on the machine.
    if a.apply:
        time.sleep(1.0)
        rest = find_orphans(min_age=0.0)
        if rest:
            say(f"ВНИМАНИЕ: на машине ещё {len(rest)} сирот пулов "
                f"(pid {', '.join(str(p['pid']) for p in rest)}) - "
                f"снять их: stop_run.py --orphans --apply")

    _journal(said)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
