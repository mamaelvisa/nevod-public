#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The git bus: work asked for from a cloud session, executed on this machine.

WHY THIS EXISTS. A Claude Code session running in the cloud has the repository
(30 MB tracked) but not the data: tick_cache/ and run_catalog/ are gitignored
and weigh tens of gigabytes, and MT5 lives on this box. So a cloud session can
read, reason, write code and set tasks - and cannot measure anything. This
script is the half that measures. The cloud writes a REQUEST file and pushes;
this machine pulls, turns the request into a manager ticket, and pushes back a
verdict plus a heartbeat.

The bus is git on purpose, not a tunnel. A tunnel makes the reliability of a
20-hour run equal to the reliability of the link; the bus is asynchronous and
does not notice that nobody was watching.

OWNERSHIP OF PATHS - the rule that keeps merges automatic:

    bridge/inbox/*.yaml     written by the CLOUD only
    bridge/outbox/*.md      written by THIS MACHINE only
    bridge/heartbeat.json   written by THIS MACHINE only
    bridge/ledger.json      written by THIS MACHINE only

Nothing is written by both sides, so a fast-forward pull never conflicts. This
matters more than it looks: two sessions in one working tree already collide
silently (T-086), and the cloud is a third writer.

TRUST BOUNDARY, stated plainly. A request file is data arriving from a remote,
and acting on it means running code on this machine. Therefore:
  * type `cmd` (a ready argv) is REFUSED - it would be remote code execution
    by design;
  * the arg key `script` is REFUSED, because bench's builder takes the script
    name from the request (task_types.py:129) and that is the same hole with a
    smaller door;
  * everything else builds a FIXED argv from declarative arguments through
    task_types.build_typed_argv, which is also the validation: a request whose
    arguments do not assemble is refused before it reaches the queue.
Whoever can push to the repository can queue work here. That is the boundary,
and it is now the security of the git remote's account.

    python -X utf8 scripts/remote_inbox.py --once            # local tree only
    python -X utf8 scripts/remote_inbox.py --once --pull --push
    python -X utf8 scripts/remote_inbox.py --watch 300 --pull --push
    python -X utf8 scripts/remote_inbox.py --once --dry-run  # says, touches nothing
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import yaml  # noqa: E402

from python_bridge import procwatch  # noqa: E402
from python_bridge.manager import queue_store, task_types  # noqa: E402

DEFAULT_BRIDGE_DIR = os.path.join(ROOT, "bridge")

# A request id becomes a FILENAME in bridge/outbox and a ledger key. This regex
# is what keeps "../../.git/config" out of both.
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")

REFUSED_TYPES = ("cmd",)
REFUSED_ARG_KEYS = ("script",)

MAX_REQUEST_BYTES = 64 * 1024


# --------------------------------------------------------------- utilities

def _atomic_write(path: str, text: str) -> None:
    """tmp + fsync + replace. The fsync is not decoration: the queue lost a
    ticket to a power cut in exactly this spot (queue_store.py:98)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _sh(argv: list[str], timeout: int = 120) -> tuple[int, str]:
    try:
        p = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()
    except Exception as exc:                                    # noqa: BLE001
        return 127, f"(не удалось: {exc})"


def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


class Bridge:
    def __init__(self, bridge_dir: str, queue_dir: str | None = None) -> None:
        self.dir = bridge_dir
        self.inbox = os.path.join(bridge_dir, "inbox")
        self.outbox = os.path.join(bridge_dir, "outbox")
        self.ledger_path = os.path.join(bridge_dir, "ledger.json")
        self.heartbeat_path = os.path.join(bridge_dir, "heartbeat.json")
        self.queue_dir = queue_dir or queue_store.DEFAULT_QUEUE_DIR
        os.makedirs(self.inbox, exist_ok=True)
        os.makedirs(self.outbox, exist_ok=True)

    # ------------------------------------------------------------- ledger
    def load_ledger(self) -> dict:
        if not os.path.exists(self.ledger_path):
            return {}
        try:
            with open(self.ledger_path, encoding="utf-8") as fh:
                return json.load(fh)
        except (json.JSONDecodeError, OSError) as exc:
            # Loud, not silent: an unreadable ledger means every accepted
            # request looks new again, and the next tick would double every
            # ticket on the machine.
            print(f"[мост] ЛЕДЖЕР НЕЧИТАЕМ ({type(exc).__name__}): {exc}",
                  file=sys.stderr, flush=True)
            raise SystemExit(2)

    def save_ledger(self, led: dict) -> None:
        _atomic_write(self.ledger_path,
                      json.dumps(led, ensure_ascii=False, indent=1,
                                 sort_keys=True) + "\n")

    # ------------------------------------------------------------ requests
    def read_requests(self) -> list[tuple[str, dict | None, str | None]]:
        """[(filename, request or None, error or None)] for every inbox yaml."""
        out = []
        for name in sorted(os.listdir(self.inbox)):
            if not name.endswith((".yaml", ".yml")):
                continue
            path = os.path.join(self.inbox, name)
            try:
                size = os.path.getsize(path)
                if size > MAX_REQUEST_BYTES:
                    out.append((name, None,
                                f"файл {size} Б больше потолка {MAX_REQUEST_BYTES} Б"))
                    continue
                with open(path, encoding="utf-8") as fh:
                    req = yaml.safe_load(fh)
            except (yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
                out.append((name, None, f"не разобран: {type(exc).__name__}: {exc}"))
                continue
            if not isinstance(req, dict):
                out.append((name, None, "верхний уровень не отображение (mapping)"))
                continue
            out.append((name, req, None))
        return out

    @staticmethod
    def validate(req: dict) -> str | None:
        """None if the request may be queued, otherwise the refusal reason."""
        rid = req.get("id")
        if not isinstance(rid, str) or not ID_RE.match(rid):
            return (f"id {rid!r} недопустим: нужен [A-Za-z0-9][A-Za-z0-9_.-]{{0,63}} "
                    f"(он же имя файла в outbox)")

        rtype = req.get("type")
        if not isinstance(rtype, str):
            return "нет поля type"
        if rtype in REFUSED_TYPES:
            return (f"тип {rtype!r} запрещён на шине: это готовый argv, то есть "
                    f"выполнение произвольного кода по пушу в репозиторий")
        if rtype not in task_types.known_types():
            return (f"тип {rtype!r} неизвестен; допустимы: "
                    f"{', '.join(sorted(set(task_types.known_types()) - set(REFUSED_TYPES)))}")

        args = req.get("args")
        if not isinstance(args, dict):
            return "нет поля args либо оно не отображение"
        for key in REFUSED_ARG_KEYS:
            if key in args:
                return (f"аргумент {key!r} запрещён: он выбирает исполняемый файл, "
                        f"а не данные (task_types.py:129)")

        prio = req.get("prio", 0)
        if not isinstance(prio, int) or isinstance(prio, bool) or not -10 <= prio <= 10:
            return f"prio {prio!r} должен быть целым в диапазоне -10..10"

        machines = req.get("machines", ["local"])
        if (not isinstance(machines, list) or not machines
                or not all(isinstance(m, str) for m in machines)):
            return f"machines {machines!r} должен быть непустым списком строк"

        # The real validation: the argv must actually assemble. A missing
        # required arg (bench without shards/of) dies here, in the outbox,
        # instead of at 03:00 inside the daemon.
        try:
            built = task_types.build_typed_argv(rtype, args)
        except Exception as exc:                                # noqa: BLE001
            return f"аргументы не собираются в команду: {type(exc).__name__}: {exc}"
        if built is None:
            return f"тип {rtype!r} не собирается в команду (build_typed_argv вернул None)"
        return None

    # ------------------------------------------------------------- outbox
    def write_outbox(self, rid: str, lines: list[str]) -> None:
        _atomic_write(os.path.join(self.outbox, f"{rid}.md"),
                      "\n".join(lines) + "\n")

    # --------------------------------------------------------------- tick
    def apply_inbox(self, dry_run: bool = False) -> list[str]:
        """Turn new requests into tickets. Returns operator-facing lines."""
        led = self.load_ledger()
        store = queue_store.QueueStore(self.queue_dir)
        events: list[str] = []
        changed = False

        for name, req, err in self.read_requests():
            if err is not None:
                # Unparseable file: no id to key on, so key on the filename.
                key = f"file:{name}"
                if led.get(key, {}).get("state") == "refused":
                    continue
                events.append(f"ОТКАЗ {name}: {err}")
                if not dry_run:
                    self.write_outbox(re.sub(r"[^A-Za-z0-9_.\-]", "_", name),
                                      ["# ОТКАЗ", "", f"файл: `{name}`",
                                       f"когда: {_now_iso()}", "", f"причина: {err}"])
                    led[key] = {"state": "refused", "at": _now_iso(), "file": name}
                    changed = True
                continue

            path = os.path.join(self.inbox, name)
            with open(path, "rb") as fh:
                sha = hashlib.sha256(fh.read()).hexdigest()[:16]

            reason = self.validate(req)
            rid = req.get("id") if reason is None else None

            if reason is not None:
                key = f"file:{name}"
                prev = led.get(key, {})
                if prev.get("state") == "refused" and prev.get("sha") == sha:
                    continue          # already told them; do not shout every tick
                events.append(f"ОТКАЗ {name}: {reason}")
                if not dry_run:
                    self.write_outbox(re.sub(r"[^A-Za-z0-9_.\-]", "_", name),
                                      ["# ОТКАЗ", "", f"файл: `{name}`",
                                       f"когда: {_now_iso()}", "", f"причина: {reason}"])
                    led[key] = {"state": "refused", "at": _now_iso(),
                                "sha": sha, "file": name}
                    changed = True
                continue

            prev = led.get(rid)
            if prev is not None:
                if prev.get("sha") != sha and not prev.get("edit_warned"):
                    # An accepted request edited after the fact is a lie waiting
                    # to happen: the ticket already runs the OLD arguments.
                    events.append(f"ВНИМАНИЕ {rid}: файл изменён ПОСЛЕ приёма; "
                                  f"тикет {prev.get('ticket')} исполняет прежние аргументы")
                    if not dry_run:
                        self.write_outbox(rid, self._outbox_edited(rid, prev, sha))
                        led[rid]["edit_warned"] = True
                        changed = True
                continue

            if dry_run:
                events.append(f"поставил бы {rid}: {req['type']}")
                continue

            ticket = store.add(type=req["type"], args=req["args"],
                               priority=req.get("prio", 0),
                               machines=req.get("machines", ["local"]),
                               note=f"bridge:{rid}")
            led[rid] = {"state": "accepted", "ticket": ticket.id, "sha": sha,
                        "at": _now_iso(), "file": name, "type": req["type"],
                        "reported": False}
            changed = True
            events.append(f"ПРИНЯТ {rid} -> тикет {ticket.id} ({req['type']})")
            self.write_outbox(rid, [
                f"# {rid} — принят",
                "",
                f"тикет: `{ticket.id}`",
                f"тип: {req['type']}",
                f"приоритет: {req.get('prio', 0)}",
                f"машины: {', '.join(req.get('machines', ['local']))}",
                f"принят: {_now_iso()}",
                "",
                f"зачем (со слов заявки): {req.get('why', '(не сказано)')}",
                "",
                "состояние: **в очереди**. Итог допишется сюда же, когда демон "
                "доведёт тикет до done или failed.",
            ])

        if changed and not dry_run:
            self.save_ledger(led)
        return events

    @staticmethod
    def _outbox_edited(rid: str, prev: dict, sha: str) -> list[str]:
        return [f"# {rid} — заявка изменена после приёма", "",
                f"тикет: `{prev.get('ticket')}`",
                f"принят: {prev.get('at')}",
                f"sha при приёме: {prev.get('sha')}", f"sha сейчас: {sha}", "",
                "Тикет исполняет АРГУМЕНТЫ НА МОМЕНТ ПРИЁМА. Правка файла его не "
                "меняет. Нужны новые аргументы - новая заявка с новым id."]

    def collect_verdicts(self, dry_run: bool = False) -> list[str]:
        """Finish the outbox entry of any accepted request whose ticket ended."""
        led = self.load_ledger()
        store = queue_store.QueueStore(self.queue_dir)
        events: list[str] = []
        changed = False

        for rid, rec in led.items():
            if rec.get("state") != "accepted" or rec.get("reported"):
                continue
            tid = rec.get("ticket")
            try:
                ticket = store.get(tid)
            except (OSError, json.JSONDecodeError, TypeError):
                events.append(f"ВНИМАНИЕ {rid}: тикет {tid} не читается")
                continue
            if ticket.state not in ("done", "failed", "cancelled"):
                continue

            events.append(f"ИТОГ {rid}: тикет {tid} -> {ticket.state}")
            if dry_run:
                continue
            secs = ((ticket.finished_at or 0) - (ticket.started_at or 0))
            self.write_outbox(rid, [
                f"# {rid} — {ticket.state}",
                "",
                f"тикет: `{tid}`",
                f"тип: {ticket.type}",
                f"поставлен: {_now_iso()}" if not rec.get("at") else f"принят: {rec['at']}",
                f"закончен: {dt.datetime.fromtimestamp(ticket.finished_at):%Y-%m-%d %H:%M:%S}"
                if ticket.finished_at else "закончен: (время неизвестно)",
                f"длился: {secs / 60:.1f} мин" if secs > 0 else "длился: (неизвестно)",
                "",
                f"примечание тикета: {ticket.note or '(пусто)'}",
                "",
                "Числа результата лежат в run_catalog (он под .gitignore и через "
                "шину не едет). Чтобы вывод пережил уборку каталога, его надо "
                "выписать в docs/FINDINGS.md ЧИСЛАМИ, а не ссылкой - правило "
                "CLAUDE.md про утраченную улику.",
            ])
            led[rid]["reported"] = True
            led[rid]["result"] = ticket.state
            changed = True

        if changed and not dry_run:
            self.save_ledger(led)
        return events

    # ---------------------------------------------------------- heartbeat
    def collect_heartbeat(self, watch_s: int | None = None) -> dict:
        """What the cloud session cannot see by itself: this machine.

        session_start.py reads the local process table, so a cloud session's
        briefing prints an EMPTY "what is running" section and looks calm. This
        file is that section, shipped over the bus.
        """
        procs = []
        try:
            for p in procwatch.scan():
                procs.append({
                    "pid": p.pid, "label": p.label, "kind": p.kind,
                    "started": p.started.isoformat(timespec="seconds"),
                    "wall_s": round(p.wall_s, 1), "cpu_wall_ratio": round(p.ratio, 2),
                    "log": os.path.relpath(p.log, ROOT).replace("\\", "/") if p.log else None,
                    "log_age_s": round(p.log_age_s, 1) if p.log_age_s is not None else None,
                    "verdict": procwatch.verdict(p),
                })
        except Exception as exc:                                # noqa: BLE001
            procs = [{"error": f"procwatch недоступен: {type(exc).__name__}: {exc}"}]

        try:
            store = queue_store.QueueStore(self.queue_dir)
            qstatus = store.status()
            # LIVE TICKETS ARE NEVER TRUNCATED. The first version took
            # store.list()[:40] and the dry run on the real tree printed exactly
            # 40 - the cap, not a count. That list is sorted by priority then
            # age, so forty finished tickets from July would have pushed the one
            # QUEUED ticket out of the heartbeat, and the cloud would have read
            # "nothing pending" off a machine with work waiting on it. Terminal
            # tickets are history and may be cut; live ones are the answer.
            live, dead = [], []
            for t in store.list():
                row = {"id": t.id, "type": t.type, "state": t.state,
                       "prio": t.priority, "note": t.note}
                (live if t.state in ("queued", "running", "paused") else dead).append(row)
            tickets = live + dead[-20:]
            qstatus["tickets_shown"] = len(tickets)
            qstatus["tickets_total"] = len(live) + len(dead)
        except Exception as exc:                                # noqa: BLE001
            qstatus, tickets = {"error": str(exc)}, []

        _, head = _sh(["git", "log", "-1", "--format=%h|%s"])
        _, branch = _sh(["git", "rev-parse", "--abbrev-ref", "HEAD"])
        _, status_raw = _sh(["git", "status", "--porcelain"])
        dirty = [ln for ln in status_raw.splitlines()
                 if ln.strip() and "tick_cache/" not in ln]

        led = self.load_ledger()
        return {
            "generated_at": _now_iso(),
            "host": socket.gethostname(),
            # Without this the cloud cannot tell a quiet machine from a dead
            # bridge: staleness is only judgeable against a promised cadence.
            "cadence_s": watch_s,
            "head": head.split("|", 1)[0] if "|" in head else head,
            "head_subject": head.split("|", 1)[1] if "|" in head else "",
            "branch": branch,
            "dirty_outside_tick_cache": len(dirty),
            "processes": procs,
            "queue": qstatus,
            "tickets": tickets,
            "inbox": {
                "accepted": sum(1 for v in led.values() if v.get("state") == "accepted"),
                "refused": sum(1 for v in led.values() if v.get("state") == "refused"),
                "awaiting_verdict": sum(1 for v in led.values()
                                        if v.get("state") == "accepted"
                                        and not v.get("reported")),
            },
        }

    def write_heartbeat(self, watch_s: int | None = None) -> dict:
        hb = self.collect_heartbeat(watch_s)
        _atomic_write(self.heartbeat_path,
                      json.dumps(hb, ensure_ascii=False, indent=1) + "\n")
        return hb


# ------------------------------------------------------------------- git

def git_pull(remote: str, branch: str) -> tuple[bool, str]:
    """Fast-forward only. A merge started by a background bridge in a tree that
    also has a human working in it is how you lose an evening."""
    rc, out = _sh(["git", "fetch", remote, branch], timeout=300)
    if rc != 0:
        return False, f"fetch не удался: {out}"
    rc, out = _sh(["git", "merge", "--ff-only", f"{remote}/{branch}"], timeout=120)
    if rc != 0:
        return False, (f"ff-only слияние отказано: {out}\n"
                       f"      Это НЕ повод сливать вручную из фонового процесса - "
                       f"разберись глазами, ветки разошлись.")
    return True, out or "уже свежее"


def git_publish(remote: str, branch: str, bridge_rel: str,
                push: bool) -> tuple[bool, str]:
    """Commit ONLY machine-owned paths, then optionally push.

    `git add` is narrowed on purpose: a neighbouring session edits the same
    tree, and a broad add commits its half-finished work under this message.
    """
    paths = [f"{bridge_rel}/outbox", f"{bridge_rel}/heartbeat.json",
             f"{bridge_rel}/ledger.json"]
    existing = [p for p in paths if os.path.exists(os.path.join(ROOT, p))]
    if not existing:
        return True, "нечего публиковать"
    rc, out = _sh(["git", "add", "--"] + existing)
    if rc != 0:
        return False, f"git add не удался: {out}"
    rc, staged = _sh(["git", "diff", "--cached", "--name-only", "--"] + existing)
    if not staged.strip():
        return True, "изменений в машинных путях нет"
    rc, out = _sh(["git", "commit", "-m",
                   "bridge: outbox and heartbeat", "--"] + existing, timeout=300)
    if rc != 0:
        return False, f"коммит не удался: {out}"
    if not push:
        return True, "закоммичено (без пуша)"
    rc, out = _sh(["git", "push", remote, f"HEAD:{branch}"], timeout=300)
    if rc != 0:
        return False, f"push не удался: {out}"
    return True, "закоммичено и запушено"


# ------------------------------------------------------------------ main

def tick(bridge: Bridge, args) -> int:
    print(f"--- {_now_iso()} ---")

    if args.pull:
        ok, msg = git_pull(args.remote, args.branch)
        print(f"  pull: {'ok' if ok else 'СБОЙ'} - {msg}")
        if not ok:
            print("  дальше работаю с тем, что лежит на диске")

    events = bridge.apply_inbox(dry_run=args.dry_run)
    events += bridge.collect_verdicts(dry_run=args.dry_run)
    if events:
        for e in events:
            print(f"  {e}")
    else:
        print("  заявок нет, итогов нет")

    if args.dry_run:
        hb = bridge.collect_heartbeat(args.watch)
        print(f"  heartbeat (не записан): процессов {len(hb['processes'])}, "
              f"тикетов {len(hb['tickets'])}")
        return 0

    hb = bridge.write_heartbeat(args.watch)
    print(f"  heartbeat: процессов {len(hb['processes'])}, "
          f"тикетов {len(hb['tickets'])}, "
          f"незакоммиченного вне tick_cache {hb['dirty_outside_tick_cache']}")

    if args.commit or args.push:
        rel = os.path.relpath(bridge.dir, ROOT).replace("\\", "/")
        ok, msg = git_publish(args.remote, args.branch, rel, args.push)
        print(f"  публикация: {'ok' if ok else 'СБОЙ'} - {msg}")
        if not ok:
            return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--once", action="store_true", help="один проход (по умолчанию)")
    ap.add_argument("--watch", type=int, metavar="SEC",
                    help="крутиться, повторяя проход каждые SEC секунд")
    ap.add_argument("--pull", action="store_true",
                    help="перед проходом git fetch + merge --ff-only")
    ap.add_argument("--commit", action="store_true",
                    help="коммитить машинные пути (outbox/heartbeat/ledger)")
    ap.add_argument("--push", action="store_true",
                    help="коммитить И пушить (подразумевает --commit)")
    ap.add_argument("--remote", default="github")
    ap.add_argument("--branch", default="master")
    ap.add_argument("--dry-run", action="store_true",
                    help="сказать, что было бы сделано, и не трогать ничего")
    ap.add_argument("--bridge-dir", default=DEFAULT_BRIDGE_DIR)
    ap.add_argument("--queue-dir", default=None,
                    help="каталог очереди (по умолчанию боевой run_catalog/_queue)")
    args = ap.parse_args(argv)

    bridge = Bridge(args.bridge_dir, args.queue_dir)

    if not args.watch:
        return tick(bridge, args)

    print(f"[мост] цикл каждые {args.watch} с; Ctrl-C чтобы выйти")
    while True:
        try:
            tick(bridge, args)
        except KeyboardInterrupt:
            print("[мост] остановлен оператором")
            return 0
        except Exception as exc:                                # noqa: BLE001
            # A bridge that dies on one bad tick stops being a bridge; the
            # heartbeat's staleness is what tells the cloud something is wrong.
            print(f"[мост] проход упал: {type(exc).__name__}: {exc}",
                  file=sys.stderr, flush=True)
        time.sleep(args.watch)


if __name__ == "__main__":
    sys.exit(main())
