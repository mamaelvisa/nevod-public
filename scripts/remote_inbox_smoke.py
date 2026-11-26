#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Judged self-test of the git bus (scripts/remote_inbox.py).

WHY IT ASSERTS INSTEAD OF JUST RUNNING. This project's standing rule is that a
mini-run which finishes and returns a copy of the baseline is the failure the
rule exists to catch - the T76 pilot ran 16 arms, every one silently identical
to base. So each check below names a number or a state that could ONLY appear
if the bridge actually did its job: a ticket carrying the request id in its
note, a refusal reaching the outbox, a queue count of exactly one after two
passes over the same inbox.

Everything happens in a temporary bridge dir and a temporary QUEUE dir. It must
never touch run_catalog/_queue: the manager daemon is usually alive and would
start executing the smoke's ticket.

    python -X utf8 scripts/remote_inbox_smoke.py [-v]
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.manager import queue_store  # noqa: E402

VERBOSE = "-v" in sys.argv

CASES = {
    # id -> (filename, yaml text, must be accepted?)
    "ok": ("10-ok.yaml", """
id: R-smoke-ok
type: bench
prio: 0
why: smoke - the one request that must go through
args:
  shards: 1
  of: 1
  workers: 1
""", True),
    "cmd": ("20-cmd.yaml", """
id: R-smoke-cmd
type: cmd
why: remote code execution attempt - must be refused
args:
  argv: ["python", "-c", "print(1)"]
""", False),
    "traversal": ("30-traversal.yaml", """
id: ../../evil
type: bench
why: the id becomes a filename - must be refused
args: {shards: 1, of: 1}
""", False),
    "unbuildable": ("40-unbuildable.yaml", """
id: R-smoke-nobuild
type: bench
why: bench without shards/of does not assemble - must be refused here, not at 03:00
args:
  workers: 1
""", False),
    "script_key": ("50-script.yaml", """
id: R-smoke-script
type: bench
why: the script key picks the executable - must be refused
args:
  shards: 1
  of: 1
  script: evil.py
""", False),
    "garbage": ("60-garbage.yaml", "this: [is: not: valid: yaml\n", False),
}


class Failure(Exception):
    pass


def check(label: str, cond: bool, detail: str = "") -> None:
    if cond:
        if VERBOSE:
            print(f"  [ok ] {label}")
        return
    raise Failure(f"{label}{': ' + detail if detail else ''}")


def run_bridge(bridge_dir: str, queue_dir: str) -> str:
    p = subprocess.run(
        [sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "remote_inbox.py"),
         "--once", "--bridge-dir", bridge_dir, "--queue-dir", queue_dir],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300)
    out = (p.stdout or "") + (p.stderr or "")
    if p.returncode != 0:
        raise Failure(f"мост вышел с кодом {p.returncode}:\n{out}")
    return out


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="nevod_bridge_smoke_")
    bridge_dir = os.path.join(tmp, "bridge")
    queue_dir = os.path.join(tmp, "queue")
    os.makedirs(os.path.join(bridge_dir, "inbox"))
    os.makedirs(queue_dir)
    try:
        for _, (name, text, _ok) in CASES.items():
            with open(os.path.join(bridge_dir, "inbox", name), "w",
                      encoding="utf-8") as fh:
                fh.write(text)

        out1 = run_bridge(bridge_dir, queue_dir)
        if VERBOSE:
            print(out1)

        store = queue_store.QueueStore(queue_dir)
        tickets = store.list()

        # 1. Exactly one ticket, and it is the one request that was legal.
        check("ровно один тикет из шести заявок", len(tickets) == 1,
              f"их {len(tickets)}: {[t.type for t in tickets]}")
        t = tickets[0]
        # The note is the only thing that could carry the request id here, so it
        # is proof the ACCEPT path ran rather than something else adding a ticket.
        check("тикет помечен заявкой", t.note == "bridge:R-smoke-ok", t.note)
        check("тип тикета bench", t.type == "bench", t.type)
        check("аргументы доехали целиком", t.args == {"shards": 1, "of": 1, "workers": 1},
              str(t.args))

        # 2. Every refusal reached the outbox with a reason.
        outbox = os.listdir(os.path.join(bridge_dir, "outbox"))
        check("outbox содержит шесть ответов", len(outbox) == 6, str(sorted(outbox)))
        refusals = 0
        for name in outbox:
            with open(os.path.join(bridge_dir, "outbox", name), encoding="utf-8") as fh:
                body = fh.read()
            if body.startswith("# ОТКАЗ"):
                refusals += 1
                check(f"у отказа {name} есть причина", "причина:" in body, body[:200])
        check("пять отказов из шести заявок", refusals == 5, f"их {refusals}")

        # 3. No refusal escaped as a file outside the outbox - the traversal id
        #    must not have written anywhere else.
        check("обхода каталога не случилось",
              not os.path.exists(os.path.join(tmp, "evil.md")),
              "файл evil.md создан вне outbox")

        # 4. Second pass over the SAME inbox must add nothing: this is the
        #    ledger doing its job, and its absence would double every ticket on
        #    the machine every tick.
        out2 = run_bridge(bridge_dir, queue_dir)
        if VERBOSE:
            print(out2)
        check("повторный проход не удвоил очередь",
              len(store.list()) == 1, f"тикетов {len(store.list())}")
        check("повторный проход молчит про уже отвеченное",
              "ОТКАЗ" not in out2 and "ПРИНЯТ" not in out2, out2)

        # 5. The heartbeat is the whole point of the machine half: it must carry
        #    a queue count that could only come from the queue just built.
        with open(os.path.join(bridge_dir, "heartbeat.json"), encoding="utf-8") as fh:
            hb = json.load(fh)
        check("heartbeat считает очередь",
              hb["queue"]["counts"]["queued"] == 1, json.dumps(hb["queue"]["counts"]))
        check("heartbeat видит заявку в тикете",
              any(x["note"] == "bridge:R-smoke-ok" for x in hb["tickets"]),
              str(hb["tickets"]))
        check("heartbeat считает принятые и отказанные",
              hb["inbox"]["accepted"] == 1 and hb["inbox"]["refused"] == 5,
              json.dumps(hb["inbox"]))
        check("heartbeat знает коммит", bool(hb["head"]), str(hb.get("head")))
        # cadence_s is what makes staleness judgeable on the cloud side; a
        # single pass promises nothing, and null is the honest value.
        check("heartbeat объявляет каденцию", "cadence_s" in hb, str(hb.keys()))

        # 5b. Volume must not hide live work. The first version of the heartbeat
        #     took store.list()[:40]; on the real tree the dry run printed
        #     exactly 40, i.e. the cap. Sorted by priority then age, forty
        #     finished tickets would have evicted the one QUEUED ticket, and the
        #     cloud would have read "nothing pending" off a busy machine.
        for i in range(25):
            junk = store.add(type="bench", args={"shards": 1, "of": 1},
                             note=f"smoke-filler-{i}")
            store.mark_running(junk.id, owner_pid=os.getpid())
            store.mark_done(junk.id)
        run_bridge(bridge_dir, queue_dir)
        with open(os.path.join(bridge_dir, "heartbeat.json"), encoding="utf-8") as fh:
            hb2 = json.load(fh)
        check("живой тикет пережил 25 завершённых",
              any(x["note"] == "bridge:R-smoke-ok" and x["state"] == "queued"
                  for x in hb2["tickets"]),
              f"показано {len(hb2['tickets'])} из {hb2['queue'].get('tickets_total')}")
        check("срез истории действительно случился",
              hb2["queue"]["tickets_shown"] < hb2["queue"]["tickets_total"],
              f"{hb2['queue'].get('tickets_shown')} из {hb2['queue'].get('tickets_total')}")

        # 6. The verdict path: end the ticket and check the outbox is finished.
        store.mark_running(t.id, owner_pid=os.getpid())
        store.mark_done(t.id)
        out3 = run_bridge(bridge_dir, queue_dir)
        if VERBOSE:
            print(out3)
        with open(os.path.join(bridge_dir, "outbox", "R-smoke-ok.md"),
                  encoding="utf-8") as fh:
            final = fh.read()
        check("итог дописан в outbox", final.startswith("# R-smoke-ok — done"),
              final[:120])
        check("итог назван и в выводе", "ИТОГ R-smoke-ok" in out3, out3)

        # 7. The boss check: nothing leaked into the real queue.
        real = queue_store.DEFAULT_QUEUE_DIR
        check("боевая очередь не тронута",
              not any(f.startswith("nevod_bridge_smoke") for f in
                      (os.listdir(real) if os.path.isdir(real) else [])),
              "во временном прогоне что-то попало в run_catalog/_queue")

        print("МОСТ: все проверки пройдены "
              "(1 принят, 5 отказано, повтор не удвоил, итог дописан)")
        return 0
    except Failure as exc:
        print(f"МОСТ: ПРОВАЛ - {exc}")
        return 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
