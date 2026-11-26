# -*- coding: utf-8 -*-
"""Acknowledge FAILED queue tickets whose cause is known and handled, so the
health sweep stops re-announcing them every cooldown for 24 hours.

WHY. 07.09 the operator was woken three times by the same class of warning:
a ticket failed at 09:16 (ssh timeout, relaunched fine at 10:11) was voiced
again at ~21:58; then twelve tickets of four T-249 campaigns failed within
25 minutes because four campaigns at once drove the farm into swap - the
drivers were stopped and relaunched two at a time, yet each of the twelve
would have been voiced again at 05:00 and 11:00. A failure that is already
understood and acted upon is a record, not an alarm.

WHAT. The ticket json (and its .log) move from run_catalog/_queue/ into
run_catalog/_queue/_acked/ with an `acked` block (reason, when, by) written
into the json first. The queue store lists only top-level *.json, so
`failed_recently` (health sweep, briefing) no longer sees them; nothing is
deleted and `--list` shows what was acknowledged. Only FAILED tickets can be
acknowledged - a running or queued ticket is refused.

    python -X utf8 scripts/queue_ack_failed.py --list
    python -X utf8 scripts/queue_ack_failed.py --since 2026-09-07T23:00 --reason "..." --apply
    python -X utf8 scripts/queue_ack_failed.py --ids 20260907_230241_1b799e --reason "..." --apply
    python -X utf8 scripts/queue_ack_failed.py --self-test
"""
import argparse
import datetime as dt
import glob
import io
import json
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE = os.path.join(ROOT, "run_catalog", "_queue")
ACKED_DIR = "_acked"


def _when(d: dict) -> float:
    return float(d.get("finished_at") or d.get("started_at") or d.get("created_at") or 0.0)


def failed_tickets(queue_dir: str) -> list:
    out = []
    for name in sorted(os.listdir(queue_dir)):
        if not name.endswith(".json"):
            continue
        p = os.path.join(queue_dir, name)
        try:
            d = json.load(io.open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("state") == "failed":
            out.append((name[:-5], p, d))
    return out


def select(tickets: list, ids: list, since: float | None, ttype: str | None) -> list:
    chosen = []
    for tid, p, d in tickets:
        if ids and tid not in ids:
            continue
        if since is not None and _when(d) < since:
            continue
        if ttype and d.get("type") != ttype:
            continue
        chosen.append((tid, p, d))
    return chosen


def referenced_tickets(root: str = ROOT) -> dict:
    """id тикета -> кампания, которая на него ССЫЛАЕТСЯ и ещё не закрыта.

    08.09: подтверждение унесло из очереди тикет 20260907_232844_eaa79b, а
    walk_forward ждал его как живой - кампания GBPUSD простояла час, печатая
    «жду кампанию». Подтверждение задним числом ломает того, кто ещё смотрит."""
    out = {}
    for p in glob.glob(os.path.join(root, "run_catalog", "*", "wf_state.json")):
        try:
            st = json.load(io.open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        camp = os.path.basename(os.path.dirname(p))
        for key, f in (st.get("folds") or {}).items():
            if not isinstance(f, dict) or f.get("phase") == "done":
                continue
            t = f.get("ticket")
            if t:
                out[str(t)] = "%s/%s" % (camp, key)
    return out


def ack(chosen: list, reason: str, queue_dir: str, apply: bool, by: str = "queue_ack_failed",
        live: dict = None) -> list:
    dest = os.path.join(queue_dir, ACKED_DIR)
    moved = []
    live = referenced_tickets() if live is None else live
    for tid, p, d in chosen:
        if d.get("state") != "failed":
            raise SystemExit("ОТКАЗ: тикет %s в состоянии %r, подтверждать можно только failed" % (tid, d.get("state")))
        if tid in live:
            raise SystemExit("ОТКАЗ: на тикет %s ССЫЛАЕТСЯ незакрытый фолд %s - подтверждение "
                             "унесёт его из очереди, и драйвер будет ждать вечно (08.09)" % (tid, live[tid]))
        if apply:
            os.makedirs(dest, exist_ok=True)
            d["acked"] = {"reason": reason, "at": time.time(), "by": by}
            io.open(p, "w", encoding="utf-8", newline="\n").write(json.dumps(d, ensure_ascii=False, indent=1))
            shutil.move(p, os.path.join(dest, os.path.basename(p)))
            log = p[:-5] + ".log"
            if os.path.exists(log):
                shutil.move(log, os.path.join(dest, os.path.basename(log)))
        moved.append(tid)
    return moved


def render(tickets: list) -> str:
    L = ["FAILED-тикеты в очереди (%d):" % len(tickets)]
    for tid, _p, d in tickets:
        L.append("  %s  %-9s  %s  %s" % (tid, d.get("type") or "-", dt.datetime.fromtimestamp(_when(d)).strftime("%d.%m %H:%M"),
                                        str(d.get("note") or "")[:70]))
    return "\n".join(L)


def self_test() -> int:
    import tempfile
    tmp = tempfile.mkdtemp(prefix="qack_")
    now = time.time()
    for tid, state, ts in (("a1", "failed", now - 100), ("a2", "failed", now - 90000), ("a3", "running", now - 50)):
        io.open(os.path.join(tmp, tid + ".json"), "w", encoding="utf-8").write(
            json.dumps({"id": tid, "state": state, "type": "campaign", "finished_at": ts}))
        io.open(os.path.join(tmp, tid + ".log"), "w", encoding="utf-8").write("log")
    t = failed_tickets(tmp)
    assert [x[0] for x in t] == ["a1", "a2"]
    assert [x[0] for x in select(t, [], now - 3600, None)] == ["a1"]
    assert [x[0] for x in select(t, ["a2"], None, "campaign")] == ["a2"]
    assert ack(select(t, [], now - 3600, None), "test", tmp, apply=False) == ["a1"]
    assert os.path.exists(os.path.join(tmp, "a1.json"))                  # dry run moves nothing
    assert ack(select(t, [], now - 3600, None), "test", tmp, apply=True) == ["a1"]
    assert not os.path.exists(os.path.join(tmp, "a1.json")) and os.path.exists(os.path.join(tmp, ACKED_DIR, "a1.log"))
    d = json.load(io.open(os.path.join(tmp, ACKED_DIR, "a1.json"), encoding="utf-8"))
    assert d["acked"]["reason"] == "test" and d["state"] == "failed"
    assert [x[0] for x in failed_tickets(tmp)] == ["a2"]                 # the acked one is out of sight
    try:
        ack([("a3", os.path.join(tmp, "a3.json"), {"state": "running"})], "x", tmp, apply=True)
        raise AssertionError("running ticket must be refused")
    except SystemExit:
        pass
    # тикет, на который смотрит незакрытый фолд, подтверждать НЕЛЬЗЯ (08.09)
    io.open(os.path.join(tmp, "a4.json"), "w", encoding="utf-8").write(
        json.dumps({"id": "a4", "state": "failed", "type": "campaign", "finished_at": now - 60}))
    try:
        ack(select(failed_tickets(tmp), ["a4"], None, None), "x", tmp, apply=True,
            live={"a4": "T58_X/fold2"})
        raise AssertionError("тикет живой кампании обязан быть отвергнут")
    except SystemExit as exc:
        assert "ССЫЛАЕТСЯ" in str(exc), exc
    assert os.path.exists(os.path.join(tmp, "a4.json"))
    assert ack(select(failed_tickets(tmp), ["a4"], None, None), "x", tmp, apply=True, live={}) == ["a4"]
    shutil.rmtree(tmp, ignore_errors=True)
    print("самопроверка queue_ack_failed: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--queue-dir", default=QUEUE)
    ap.add_argument("--list", action="store_true", help="показать failed-тикеты и выйти")
    ap.add_argument("--ids", default="", help="список id через запятую")
    ap.add_argument("--since", default="", help="только тикеты, провалившиеся не раньше (ГГГГ-ММ-ДДTЧЧ:ММ, локальное время)")
    ap.add_argument("--type", default="", help="только тикеты этого типа (campaign, verify, ...)")
    ap.add_argument("--reason", default="", help="почему провал понят и закрыт (обязательно с --apply)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    tickets = failed_tickets(a.queue_dir)
    if a.list or not (a.ids or a.since or a.type):
        print(render(tickets))
        return 0
    since = dt.datetime.strptime(a.since, "%Y-%m-%dT%H:%M").timestamp() if a.since else None
    chosen = select(tickets, [x.strip() for x in a.ids.split(",") if x.strip()], since, a.type or None)
    if not chosen:
        print("подходящих failed-тикетов нет")
        return 0
    if a.apply and not a.reason.strip():
        ap.error("--apply требует --reason")
    print(render(chosen))
    moved = ack(chosen, a.reason, a.queue_dir, a.apply)
    print("%s %d тикетов -> %s" % ("подтверждено" if a.apply else "(сухой ход) подтвердилось бы", len(moved),
                                   os.path.join(os.path.relpath(a.queue_dir, ROOT), ACKED_DIR)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
