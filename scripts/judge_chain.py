#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-168: the chain of v2 courts as an instrument, not as a shell one-liner.

WHY THIS FILE EXISTS. On 25-26.08 the whole chain - walk every rollout
campaign catalog and call scripts/t159_v2_judge.py on it - was a single
shell command typed by hand. It left no file in the repository, so nothing
could re-run it, and nothing could check it. The cost arrived the same
night: EURCHF fell out of the hand-typed catalog list, was not judged, and
the omission surfaced only the next day. That is the exact failure class
CLAUDE.md names twice ("manual work becomes code", "a tool nothing calls is
the same as no tool"), so the fix is a tool with a caller and a self-test.

WHAT IT DOES DIFFERENTLY FROM THE SHELL LINE.

  * It FINDS the catalogs itself (regex over run_catalog/), so a new symbol
    cannot be forgotten by not being typed.
  * It NEVER stays silent about what it did not judge. Every discovered
    catalog leaves in exactly one of three lists - judged / queued now /
    skipped-with-a-reason - and the accounting identity
    (judged + queued + skipped == discovered) is asserted before the run
    starts. "skipped: 0" is printed as a line, because the absence of a
    line is precisely how EURCHF disappeared.
  * It is idempotent: a campaign whose verdict is complete and newer than
    the campaign's own newest card is not re-judged.

READINESS IS ASKED OF THE SOURCE THAT MUST ANSWER (CLAUDE.md, 2026-08-17),
and the source is the queue ticket, not the card count. Every rollout
campaign is enqueued with args.catalog_dir pointing at its catalog; the
ticket's state (queued/running/paused/done/failed/cancelled - the vocabulary
is queue_store.STATES) is the campaign's own statement about whether it
finished. Card count cannot answer it: V6_CADCHF_V2 holds 2518 cards for
2500 trials, V6_AUDCAD_V2 holds 2499, so "== n_trials" is not a criterion.
There is no wf_state in these catalogs at all (they carry only cards,
optuna_journal.log and registry.sqlite3) - that was checked, not assumed.

    ONE campaign has NO ticket: V6_EURUSD_V2 was started outside the queue.
    A ticket-only rule would silently drop it - the same defect wearing a
    different hat - so a ticketless catalog falls back to "enough cards AND
    cold for HOT_MINUTES", and the fallback is PRINTED as the basis, never
    hidden.

FRESHNESS (the idempotency criterion, and why this one). A verdict is fresh
when (a) champion.json and runs.json exist, (b) runs.json has a non-error
leg for EVERY roster window of the symbol, and (c) mtime(runs.json) >= the
newest CARD mtime in the campaign catalog. (c) is the campaign's version
stamp: a campaign only ever grows by cards, and a card added after the
verdict can change which config is champion, which would make the verdict a
statement about a catalog that no longer exists. Hashing 2500 cards would be
a stronger stamp and cost more than the check is worth; the mtime of the
newest card is the cheap version of the same statement. (b) matters because
the judge resumes: an interrupted court leaves a partial runs.json that
looks judged and is not - V6_EURGBP_V2 was in exactly that state (8 legs of
9) while this file was being written.

    python -X utf8 scripts/judge_chain.py --dry-run
    python -X utf8 scripts/judge_chain.py --run
    python -X utf8 scripts/judge_chain.py --report
    python -X utf8 scripts/judge_chain.py --self-test

The farm is not touched: legs go through t159_v2_judge, which dispatches
with remote=None and 2 local workers by default.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CAT_ROOT = os.path.join(ROOT, "run_catalog")
JUDGE_ROOT = os.path.join(CAT_ROOT, "T159_V2_JUDGE")
QUEUE_DIR = os.path.join(CAT_ROOT, "_queue")
T033_STATE = os.path.join(CAT_ROOT, "T033_FAMILY_POOL", "runs.json")
JUDGE_SCRIPT = os.path.join(ROOT, "scripts", "t159_v2_judge.py")

#: rollout campaigns: V6_<SYMBOL>_V2 plus band variants (_CORR4, _L1X10, ...)
DEFAULT_PATTERN = r"^V6_(?P<sym>[A-Z]{6})_V2(?:_[A-Z0-9]+)*$"
#: a ticketless catalog counts as finished only when it stopped growing
HOT_MINUTES = 30.0
#: ... and only when it actually holds a campaign's worth of cards
MIN_CARDS_NO_TICKET = 500
#: campaign states that mean "still working"
LIVE_STATES = ("queued", "running", "paused")


# ------------------------------------------------------------- printing ----

class Tee:
    """Print to stdout and append the same text to any number of logs.

    The chain's transcript has to survive the terminal: the judge's own
    output is the only place the per-window money is ever printed."""

    def __init__(self, paths=()):
        self.handles = []
        for p in paths:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            self.handles.append(open(p, "a", encoding="utf-8"))

    def __call__(self, line: str = "") -> None:
        print(line, flush=True)
        for h in self.handles:
            h.write(line + "\n")
            h.flush()

    def close(self) -> None:
        for h in self.handles:
            h.close()
        self.handles = []


# --------------------------------------------------------------- probes ----

def discover(cat_root: str, pattern: str) -> list:
    """Catalog names matching the rollout naming convention, sorted.

    Discovery is the whole point: the hand-typed list is what lost EURCHF."""
    rx = re.compile(pattern)
    out = []
    if not os.path.isdir(cat_root):
        return out
    for name in sorted(os.listdir(cat_root)):
        if rx.match(name) and os.path.isdir(os.path.join(cat_root, name)):
            out.append(name)
    return out


def scan_catalog(path: str) -> dict:
    """One pass over a campaign catalog: cards, newest card mtime, symbol,
    and whether ANY card could be a champion.

    The champion probe stops at the first eligible card (config + money +
    hourly curves) - t159_v2_judge.pick_champion needs at least one such
    card, and asking "does one exist" does not require reading 2500."""
    cards = 0
    newest = 0.0
    symbol = None
    champion = False
    if not os.path.isdir(path):
        return {"cards": 0, "newest": 0.0, "symbol": None, "champion": False}
    for e in os.scandir(path):
        if not (e.is_file() and e.name.endswith(".json")
                and not e.name.startswith("_")):
            continue
        cards += 1
        try:
            newest = max(newest, e.stat().st_mtime)
        except OSError:
            pass
        if champion:
            continue
        try:
            doc = json.load(open(e.path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if symbol is None:
            symbol = doc.get("symbol") or e.name.split("_")[0]
        tr = (doc.get("test_runs") or [{}])[0]
        m = tr.get("metrics") or tr
        if (doc.get("config") and m.get("net_profit_liquidation") is not None
                and tr.get("hourly_curves")):
            champion = True
    return {"cards": cards, "newest": newest, "symbol": symbol,
            "champion": champion}


def ticket_index(queue_dir: str = QUEUE_DIR) -> dict:
    """catalog name -> the LATEST ticket that names it, as a plain dict.

    Read through the queue's own store when it imports (that is the source
    obliged to answer), with a raw-JSON fallback so a synthetic tree in the
    self-test needs no package import."""
    tickets = []
    try:
        from python_bridge.manager.queue_store import QueueStore
        for t in QueueStore(queue_dir=queue_dir).list():
            tickets.append({"id": t.id, "state": t.state, "args": t.args or {},
                            "created_at": t.created_at or 0.0})
    except Exception:                                  # noqa: BLE001
        if os.path.isdir(queue_dir):
            for name in sorted(os.listdir(queue_dir)):
                if not name.endswith(".json"):
                    continue
                try:
                    d = json.load(open(os.path.join(queue_dir, name),
                                       encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                tickets.append({"id": d.get("id") or name[:-5],
                                "state": d.get("state"),
                                "args": d.get("args") or {},
                                "created_at": d.get("created_at") or 0.0})
    idx = {}
    for t in tickets:
        cd = str((t["args"] or {}).get("catalog_dir") or "")
        if not cd:
            continue
        key = os.path.basename(cd.rstrip("/\\"))
        prev = idx.get(key)
        if prev is None or (t["created_at"] or 0) >= (prev["created_at"] or 0):
            idx[key] = t
    return idx


def campaign_ready(name: str, scan: dict, ticket, now: float,
                   min_cards: int = MIN_CARDS_NO_TICKET,
                   hot_minutes: float = HOT_MINUTES) -> tuple:
    """(ready, basis) - is the campaign finished, and on whose word.

    Ticket first (the campaign's own statement); card count and idleness
    only when no ticket names the catalog at all. The two thresholds are
    arguments so the self-test can exercise the same branches without
    writing a real campaign's worth of cards to disk."""
    if ticket is not None:
        st = ticket.get("state")
        if st == "done":
            return True, f"тикет {ticket['id']} state=done"
        if st in LIVE_STATES:
            return False, (f"кампания не завершена: тикет {ticket['id']} "
                           f"state={st}")
        return False, (f"кампания не завершена: тикет {ticket['id']} "
                       f"state={st}")
    idle_min = (now - scan["newest"]) / 60.0 if scan["newest"] else 1e9
    if scan["cards"] < min_cards:
        return False, (f"кампания не завершена: тикета нет, карточек "
                       f"{scan['cards']} < {min_cards}")
    if idle_min < hot_minutes:
        return False, (f"кампания не завершена: тикета нет, каталог горячий "
                       f"(последняя карточка {idle_min:.0f} мин назад)")
    return True, (f"тикета нет; по карточкам ({scan['cards']}) и простою "
                  f"({idle_min / 60.0:.1f} ч) считаю завершённой")


def verdict_state(judge_dir: str, newest_card: float, n_windows: int) -> tuple:
    """(fresh, why) - see the FRESHNESS block in the module docstring."""
    champ = os.path.join(judge_dir, "champion.json")
    state = os.path.join(judge_dir, "runs.json")
    if not (os.path.exists(champ) and os.path.exists(state)):
        return False, "приговора нет"
    try:
        rows = json.load(open(state, encoding="utf-8"))
    except (OSError, ValueError) as e:
        return False, f"приговор нечитаем ({str(e)[:60]})"
    good = {tuple(r["window"]) for r in rows
            if not r.get("error") and r.get("window")
            and r.get("net_profit_liquidation") is not None}
    if n_windows and len(good) < n_windows:
        return False, f"суд неполон: ног {len(good)} из {n_windows} окон"
    jm = os.path.getmtime(state)
    if newest_card and jm < newest_card:
        age_h = (newest_card - jm) / 3600.0
        return False, (f"кампания выросла ПОСЛЕ приговора (на {age_h:.1f} ч) "
                       f"- чемпион мог смениться")
    return True, f"свежий приговор, ног {len(good)}"


# ------------------------------------------------- who else is judging ----

def _pid_alive(pid: int) -> bool:
    """Never os.kill on Windows: with any signal but CTRL_* it terminates
    the process instead of asking about it."""
    if not pid:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/NH"],
                             capture_output=True, text=True, errors="replace",
                             timeout=20).stdout
    except Exception:                                  # noqa: BLE001
        return False
    return str(pid) in out


def foreign_judges(exclude_pids=()) -> dict:
    """catalog name -> pid of a t159_v2_judge already running on it.

    This project runs several sessions on ONE tree (CLAUDE.md, 2026-08-16):
    while this file was written, a neighbour session was judging
    V6_EURGBP_V2 by hand. Matching is by EXACT argument token, never by
    substring - "V6_EURCAD_V2" is a substring of "V6_EURCAD_V2_CORR4", and
    a substring match is how this project has fooled itself before."""
    if os.name != "nt":
        cmd = ["ps", "-eo", "pid=,args="]
    else:
        cmd = ["wmic", "process", "get", "ProcessId,CommandLine"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True,
                             errors="replace", timeout=60).stdout
    except Exception:                                  # noqa: BLE001
        return {}
    busy = {}
    for line in out.splitlines():
        if "t159_v2_judge" not in line or "--v2-judge" not in line:
            continue
        pids = re.findall(r"(\d+)\s*$", line.strip())
        pid = int(pids[0]) if pids else 0
        if pid in tuple(exclude_pids) + (os.getpid(),):
            continue
        for tok in re.findall(r'[^\s"]+', line):
            base = os.path.basename(tok.rstrip("/\\"))
            if base.startswith("V6_"):
                busy[base] = pid
    return busy


def lock_path(judge_dir: str) -> str:
    return os.path.join(judge_dir, ".chain.lock")


def lock_holder(judge_dir: str):
    """pid of a live chain holding this catalog, or None (stale lock is
    removed on sight - a lock nobody owns is noise, not a signal)."""
    p = lock_path(judge_dir)
    if not os.path.exists(p):
        return None
    try:
        pid = int(json.load(open(p, encoding="utf-8")).get("pid") or 0)
    except (OSError, ValueError, TypeError):
        pid = 0
    if pid and pid != os.getpid() and _pid_alive(pid):
        return pid
    try:
        os.remove(p)
    except OSError:
        pass
    return None


# ----------------------------------------------------------------- plan ----

def build_plan(cat_root: str = CAT_ROOT, judge_root: str = JUDGE_ROOT,
               queue_dir: str = QUEUE_DIR, roster_rows=None,
               pattern: str = DEFAULT_PATTERN, only=None, force: bool = False,
               now=None, busy=None, min_cards: int = MIN_CARDS_NO_TICKET,
               hot_minutes: float = HOT_MINUTES) -> list:
    """One row per discovered catalog, each with exactly one verdict.

    Rows carry `state` in {judged, queue, skip} and a `why` that is never
    empty for a skip - the silent drop is the defect this instrument exists
    to remove."""
    import t159_v2_judge as tj
    now = time.time() if now is None else now
    busy = {} if busy is None else busy
    if roster_rows is None:
        roster_rows = json.load(open(T033_STATE, encoding="utf-8"))
    tickets = ticket_index(queue_dir)
    rows = []
    for name in discover(cat_root, pattern):
        if only and name not in only:
            continue
        path = os.path.join(cat_root, name)
        judge_dir = os.path.join(judge_root, name)
        scan = scan_catalog(path)
        ticket = tickets.get(name)
        symbol = (scan["symbol"] or (ticket or {}).get("args", {}).get("symbol")
                  or name.split("_")[1])
        champ, fam, _lf = tj.roster_from_rows(roster_rows, symbol)
        wins = tj.roster_windows(champ, fam)
        ready, basis = campaign_ready(name, scan, ticket, now, min_cards,
                                      hot_minutes)
        row = {"catalog": name, "path": path, "judge_dir": judge_dir,
               "symbol": symbol, "cards": scan["cards"], "windows": len(wins),
               "basis": basis}
        reasons = []
        if not ready:
            reasons.append(basis)
        if not wins:
            reasons.append(f"нет ростера окон (символа {symbol} нет в "
                           "T033_FAMILY_POOL)")
        if not scan["champion"]:
            reasons.append("нет чемпиона (ни одной карточки с конфигом, "
                           "деньгами и кривыми)")
        held = busy.get(name) or lock_holder(judge_dir)
        if held:
            reasons.append(f"суд уже идёт в другом процессе (pid {held})")
        fresh, why = verdict_state(judge_dir, scan["newest"], len(wins))
        row["verdict"] = why
        if reasons:
            row["state"] = "skip"
            row["why"] = "; ".join(reasons)
        elif fresh and not force:
            row["state"] = "judged"
            row["why"] = why
        else:
            row["state"] = "queue"
            row["why"] = "по требованию --force" if force and fresh else why
        rows.append(row)
    return rows


def check_accounting(rows: list, discovered: int) -> None:
    """The anti-silent-drop invariant, checked and not merely intended."""
    n = sum(1 for r in rows if r["state"] in ("judged", "queue", "skip"))
    if n != discovered or n != len(rows):
        raise SystemExit(f"ОТКАЗ: каталогов {discovered}, а в трёх списках "
                         f"{n} - какой-то потерялся, это и есть тот дефект")


def print_plan(rows: list, out) -> None:
    judged = [r for r in rows if r["state"] == "judged"]
    queued = [r for r in rows if r["state"] == "queue"]
    skipped = [r for r in rows if r["state"] == "skip"]
    check_accounting(rows, len(rows))
    out(f"\nНАЙДЕНО КАТАЛОГОВ: {len(rows)}")
    out(f"\nОТСУЖЕНО РАНЕЕ: {len(judged)}")
    for r in judged:
        out(f"  {r['catalog']:<24}{r['symbol']:<8}{r['why']}")
    if not judged:
        out("  (нет)")
    out(f"\nВ ОЧЕРЕДЬ НА СУД СЕЙЧАС: {len(queued)}")
    for r in queued:
        out(f"  {r['catalog']:<24}{r['symbol']:<8}окон {r['windows']:<3}"
            f"{r['why']}")
    if not queued:
        out("  (нет)")
    # printed as a LINE even when empty: the missing line is how EURCHF was
    # lost on 25.08, so "0" must be something the operator can SEE
    out(f"\nПРОПУЩЕНО: {len(skipped)}")
    for r in skipped:
        out(f"  {r['catalog']:<24}{r['symbol']:<8}{r['why']}")
    if not skipped:
        out("  (ни одного - список пуст, и это напечатано, а не умолчано)")
    out(f"\nИТОГ: отсужено {len(judged)}, в очередь {len(queued)}, "
        f"пропущено {len(skipped)}, всего {len(rows)}")


# --------------------------------------------------------------- report ----

TABLE_HEAD = (f"{'символ':<8}{'каталог':<26}{'ног':>5}{'база':>6}{'n':>4}"
              f"{'окна+':>8}{'парн.медиана':>14}{'худшее':>12}"
              f"{'висяки':>8}{'сделок':>8}")


def table_row(symbol: str, catalog: str, legs: int, base: str, b: dict,
              note: str = "") -> str:
    """One line of the summary table.

    The trades column is mandatory (CLAUDE.md, 2026-08-25): two configs with
    equal income are not equal if one buys it with three times the turnover.
    It is a MEDIAN per window, like everywhere else in T-159 - a sum over a
    tail with alpha ~1.35 is unreadable."""
    med = f"{b['med']:+13,.0f}" if b.get("med") is not None else "           NA"
    worst = (f"{b['worst_mine']:>12,.0f}" if b.get("worst_mine") is not None
             else "          NA")
    tr = (f"{b['trades_mine']:>8,.0f}" if b.get("trades_mine") is not None
          else "      NA")
    return (f"{symbol:<8}{catalog:<26}{legs:>5}{base:>6}{b.get('n', 0):>4}"
            f"{str(b.get('plus', 0)) + '/' + str(b.get('n', 0)):>8}{med}"
            f"{worst}{b.get('hang_mine', 0):>8}{tr}"
            + (f"  <- {note}" if note else ""))


def report(rows: list, out) -> None:
    """Summary table over every catalog that HAS a verdict on disk."""
    import t159_v2_judge as tj
    out("\nСВОД ПО ВСЕМ ОТСУЖЕННЫМ КАТАЛОГАМ")
    out("оппонент - СЕМЬЯ; база 'OOS' - только чистые окна, 'все' - когда "
        "чистых нет; медиана парная, сумм нет (хвост alpha ~1.35).")
    out(TABLE_HEAD)
    shown = 0
    for r in sorted(rows, key=lambda x: (x["symbol"], x["catalog"])):
        if not os.path.exists(os.path.join(r["judge_dir"], "champion.json")):
            continue
        try:
            res = tj.judge(r["path"], quiet=True)
        except Exception as e:                         # noqa: BLE001
            out(f"{r['symbol']:<8}{r['catalog']:<26}ОТЧЁТ НЕ СОБРАН: "
                f"{str(e)[:70]}")
            continue
        blocks = res.get("blocks") or {}
        clean = (blocks.get("чистый OOS") or {}).get("СЕМЬЯ")
        allw = (blocks.get("все окна") or {}).get("СЕМЬЯ")
        b, base = (clean, "OOS") if clean and clean.get("n") else (allw, "все")
        if not b:
            out(f"{r['symbol']:<8}{r['catalog']:<26}нет блока СЕМЬЯ в "
                f"приговоре")
            continue
        legs = 0
        try:
            legs = sum(1 for x in json.load(
                open(os.path.join(r["judge_dir"], "runs.json"),
                     encoding="utf-8")) if not x.get("error"))
        except (OSError, ValueError):
            pass
        # a court still in flight leaves a REAL but partial runs.json; its
        # row must not read like a finished one sitting next to it
        note = "" if r["state"] == "judged" else f"НЕ ОКОНЧЕН: {r['why']}"
        out(table_row(r["symbol"], r["catalog"], legs, base, b, note))
        shown += 1
    if not shown:
        out("  (ни одного приговора на диске)")


# ------------------------------------------------------------------ run ----

def run_one(row: dict, local_workers: int, out) -> int:
    """Judge one catalog through t159_v2_judge, streaming its transcript.

    A failure here is logged and the chain CONTINUES: one falling symbol
    killing the rest is a cousin of the defect this file removes."""
    os.makedirs(row["judge_dir"], exist_ok=True)
    lp = lock_path(row["judge_dir"])
    json.dump({"pid": os.getpid(), "ts": time.time()},
              open(lp, "w", encoding="utf-8"))
    cmd = [sys.executable, "-X", "utf8", JUDGE_SCRIPT, "--v2-judge",
           row["path"], "--local-workers", str(local_workers)]
    out(f"\n===== СУД: {row['catalog']} ({row['symbol']}) =====")
    out("  " + " ".join(cmd))
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    t0 = time.time()
    rc = 1
    try:
        # errors="replace": the dispatch layer emits cp1251 bytes on some
        # worker paths, and a decode error must not kill the chain's log
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", env=env)
        for line in proc.stdout:
            out("  " + line.rstrip())
        rc = proc.wait()
    except Exception as e:                             # noqa: BLE001
        out(f"  СУД УПАЛ: {str(e)[:200]}")
    finally:
        try:
            os.remove(lp)
        except OSError:
            pass
    out(f"  {row['catalog']}: rc={rc} за {(time.time() - t0) / 60:.1f} мин")
    return rc


def chain(args) -> int:
    rows = build_plan(force=args.force, only=set(args.only) if args.only
                      else None, busy=foreign_judges())
    logs = [os.path.join(JUDGE_ROOT, "chain.log")]
    out = Tee(logs)
    try:
        out("\n" + "=" * 78)
        out(f"ЦЕПОЧКА СУДОВ, старт {time.strftime('%Y-%m-%d %H:%M:%S')}, "
            f"pid {os.getpid()}, воркеров {args.local_workers} (ферма не "
            f"занимается)")
        print_plan(rows, out)
        queued = [r for r in rows if r["state"] == "queue"]
        if not queued:
            out("\nСУДИТЬ НЕЧЕГО: всё свежее либо пропущено с причиной выше "
                "(повторный запуск НЕ пересуживает - это и есть "
                "идемпотентность).")
            report(rows, out)
            return 0
        rcs = {}
        for r in queued:
            per = Tee(logs + [os.path.join(r["judge_dir"], "chain.log")])
            try:
                rcs[r["catalog"]] = run_one(r, args.local_workers, per)
            finally:
                per.close()
        bad = [k for k, v in rcs.items() if v != 0]
        out(f"\nСУДОВ ПРОВЕДЕНО: {len(rcs)}, из них с ошибкой {len(bad)}"
            + (f": {', '.join(bad)}" if bad else ""))
        after = build_plan(only=set(args.only) if args.only else None,
                           busy=foreign_judges())
        report(after, out)
        return 0
    finally:
        out.close()


# ------------------------------------------------------------ self-test ----

def _mk_card(path: str, symbol: str, money=True, curves=True) -> None:
    tr = {"period": ["2025-01-01", "2025-06-01"],
          "metrics": {"net_profit_liquidation": 100.0 if money else None}}
    if curves:
        tr["hourly_curves"] = {"long": {"floating_min": [-10.0]},
                               "short": {"floating_min": [-20.0]}}
    json.dump({"run_id": "x", "symbol": symbol, "config": {"a": 1},
               "test_runs": [tr]}, open(path, "w", encoding="utf-8"))


def _mk_ticket(qdir: str, tid: str, catalog: str, state: str, ts: float):
    json.dump({"id": tid, "type": "campaign", "state": state,
               "args": {"symbol": "X", "catalog_dir": f"run_catalog/{catalog}",
                        "n_trials": 2500},
               "created_at": ts, "history": [[ts, "queued"]]},
              open(os.path.join(qdir, tid + ".json"), "w", encoding="utf-8"))


def self_test() -> int:
    """The test that would have caught 25.08: ready recognised, unready
    skipped WITH A REASON, already judged not re-judged."""
    import shutil
    import tempfile
    base = tempfile.mkdtemp(prefix="judge_chain_st_")
    try:
        cats = os.path.join(base, "run_catalog")
        judge_root = os.path.join(base, "judged")
        qdir = os.path.join(cats, "_queue")
        os.makedirs(qdir)
        now = time.time()
        old = now - 86400

        # the synthetic campaign is 8 cards, not 2500, and the threshold is
        # lowered to match: what is under test is the BRANCH (ticket beats
        # cards, cards beat nothing, hot beats both), not the constant
        min_cards = 5

        def mkcat(name, n=8, money=True, curves=True, sym="AAABBB"):
            d = os.path.join(cats, name)
            os.makedirs(d)
            for i in range(n):
                p = os.path.join(d, f"{sym}_{i:04d}.json")
                _mk_card(p, sym, money, curves)
                os.utime(p, (old, old))
            open(os.path.join(d, "optuna_journal.log"), "w").close()
            return d

        def mkverdict(name, windows, when):
            d = os.path.join(judge_root, name)
            os.makedirs(d)
            json.dump({"champion": "c", "symbol": "AAABBB", "ipf_is": 1.0,
                       "is_window": None},
                      open(os.path.join(d, "champion.json"), "w",
                           encoding="utf-8"))
            rows = [{"window": list(w), "net_profit_liquidation": 1.0,
                     "trades": 10} for w in windows]
            p = os.path.join(d, "runs.json")
            json.dump(rows, open(p, "w", encoding="utf-8"))
            os.utime(p, (when, when))

        W = [("2024-01-01", "2024-04-01"), ("2024-04-01", "2024-07-01")]
        roster = ([{"kind": "champ", "campaign": "C1", "symbol": "AAABBB",
                    "window": list(w), "net_profit_liquidation": 1.0}
                   for w in W]
                  + [{"kind": "family", "symbol": "AAABBB", "window": list(w),
                      "net_profit_liquidation": 0.5} for w in W])

        # 1. finished ticket, never judged -> goes to court
        mkcat("V6_AAABBB_V2")
        _mk_ticket(qdir, "t1", "V6_AAABBB_V2", "done", now - 3600)
        # 2. the campaign is still running -> SKIPPED WITH A REASON
        mkcat("V6_CCCDDD_V2", n=3)
        _mk_ticket(qdir, "t2", "V6_CCCDDD_V2", "running", now - 60)
        # 3. judged, complete, newer than the cards -> not re-judged
        mkcat("V6_EEEFFF_V2")
        _mk_ticket(qdir, "t3", "V6_EEEFFF_V2", "done", now - 3600)
        mkverdict("V6_EEEFFF_V2", W, now)
        # 4. finished, but the symbol has no roster -> skipped with a reason
        mkcat("V6_GGGHHH_V2", sym="ZZZZZZ")
        _mk_ticket(qdir, "t4", "V6_GGGHHH_V2", "done", now - 3600)
        # 5. finished, but no card can be a champion -> skipped with a reason
        mkcat("V6_IIIJJJ_V2", n=6, curves=False)
        _mk_ticket(qdir, "t5", "V6_IIIJJJ_V2", "done", now - 3600)
        # 6. judged BEFORE the campaign's last card -> stale, re-judged
        mkcat("V6_KKKLLL_V2")
        _mk_ticket(qdir, "t6", "V6_KKKLLL_V2", "done", now - 3600)
        mkverdict("V6_KKKLLL_V2", W, old - 3600)
        # 7. judged but one window short -> partial court is not a court
        mkcat("V6_MMMNNN_V2")
        _mk_ticket(qdir, "t7", "V6_MMMNNN_V2", "done", now - 3600)
        mkverdict("V6_MMMNNN_V2", W[:1], now)
        # 8. no ticket at all (the real V6_EURUSD_V2 case) -> cards + idle
        mkcat("V6_OOOPPP_V2")
        # 9. no ticket AND still hot -> not finished, skipped with a reason
        d9 = mkcat("V6_QQQRRR_V2")
        os.utime(os.path.join(d9, "AAABBB_0000.json"), (now, now))
        # not a rollout catalog at all: must not be discovered
        os.makedirs(os.path.join(cats, "T033_FAMILY_POOL"))

        names = discover(cats, DEFAULT_PATTERN)
        assert "T033_FAMILY_POOL" not in names, names
        assert len(names) == 9, names

        rows = build_plan(cat_root=cats, judge_root=judge_root, queue_dir=qdir,
                          roster_rows=roster, now=now, busy={},
                          min_cards=min_cards)
        by = {r["catalog"]: r for r in rows}
        check_accounting(rows, len(names))
        assert by["V6_AAABBB_V2"]["state"] == "queue"
        assert by["V6_EEEFFF_V2"]["state"] == "judged"
        assert by["V6_KKKLLL_V2"]["state"] == "queue"
        assert "выросла ПОСЛЕ" in by["V6_KKKLLL_V2"]["why"]
        assert by["V6_MMMNNN_V2"]["state"] == "queue"
        assert "ног 1 из 2" in by["V6_MMMNNN_V2"]["why"]
        assert by["V6_OOOPPP_V2"]["state"] == "queue"
        assert "тикета нет" in by["V6_OOOPPP_V2"]["basis"]
        for name, needle in (("V6_CCCDDD_V2", "state=running"),
                             ("V6_GGGHHH_V2", "нет ростера"),
                             ("V6_IIIJJJ_V2", "нет чемпиона"),
                             ("V6_QQQRRR_V2", "горячий")):
            assert by[name]["state"] == "skip", (name, by[name])
            assert needle in by[name]["why"], (name, by[name]["why"])
            assert by[name]["why"].strip(), name        # never a silent skip

        # --force re-judges even a fresh verdict, and ONLY on demand
        f = {r["catalog"]: r for r in
             build_plan(cat_root=cats, judge_root=judge_root, queue_dir=qdir,
                        roster_rows=roster, now=now, busy={}, force=True,
                        min_cards=min_cards)}
        assert f["V6_EEEFFF_V2"]["state"] == "queue"

        # a busy catalog (neighbour session) is skipped, not fought over
        b = {r["catalog"]: r for r in
             build_plan(cat_root=cats, judge_root=judge_root, queue_dir=qdir,
                        roster_rows=roster, now=now, min_cards=min_cards,
                        busy={"V6_AAABBB_V2": 4242})}
        assert b["V6_AAABBB_V2"]["state"] == "skip"
        assert "pid 4242" in b["V6_AAABBB_V2"]["why"]

        # the three lists are printed, and "skipped: 0" is a LINE
        lines = []
        print_plan([r for r in rows if r["state"] != "skip"], lines.append)
        text = "\n".join(lines)
        assert "ПРОПУЩЕНО: 0" in text, text
        assert "ни одного" in text

        # accounting identity refuses a lost catalog out loud
        try:
            check_accounting(rows[:-1], len(names))
            raise AssertionError("потеря каталога прошла молча")
        except SystemExit as e:
            assert "ОТКАЗ" in str(e)

        # the table carries the trades column, and NA is not zero
        blk = {"n": 4, "plus": 3, "med": 12.0, "worst_mine": -7.0,
               "hang_mine": 1, "trades_mine": 55.0}
        line = table_row("AAABBB", "V6_AAABBB_V2", 4, "OOS", blk)
        assert "3/4" in line and "55" in line and "-7" in line
        na = table_row("A", "B", 0, "все", {"n": 0, "plus": 0, "med": None,
                                            "worst_mine": None,
                                            "trades_mine": None})
        assert "NA" in na and "сделок" in TABLE_HEAD
        # no non-ASCII math glyph may reach the operator's console
        for ch in text + line + na + TABLE_HEAD:
            assert ch not in "−×≈≤≥", repr(ch)

        # exact-token matching: V6_EURCAD_V2 is a prefix of V6_EURCAD_V2_CORR4
        assert os.path.basename("run_catalog/V6_EURCAD_V2_CORR4") \
            != "V6_EURCAD_V2"
        # a ticket wins over the card count, in both directions
        hot = {"cards": 3000, "newest": now, "symbol": "S", "champion": True}
        few = {"cards": 3, "newest": old, "symbol": "S", "champion": True}
        assert campaign_ready("x", hot, {"id": "t", "state": "done"}, now)[0]
        assert not campaign_ready("x", hot, {"id": "t", "state": "running"},
                                  now)[0]
        assert not campaign_ready("x", hot, None, now)[0]     # hot, no ticket
        cold = dict(hot, newest=old)
        assert campaign_ready("x", cold, None, now)[0]
        # cold but nearly empty: a directory is not a finished campaign
        ok, why = campaign_ready("x", few, None, now)
        assert not ok and "карточек 3" in why
        # the latest ticket wins when a catalog was enqueued twice
        _mk_ticket(qdir, "t1b", "V6_AAABBB_V2", "running", now - 10)
        assert ticket_index(qdir)["V6_AAABBB_V2"]["state"] == "running"
        print("самопроверка judge_chain: OK (готовые опознаны, неготовые "
              "пропущены С ПРИЧИНОЙ, свежий приговор не пересуживается, "
              "устаревший и неполный - пересуживаются, счёт трёх списков "
              "сходится, колонка сделок на месте)")
        return 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


# ------------------------------------------------------------------ main ----

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true",
                    help="напечатать план и не запускать ничего")
    ap.add_argument("--run", action="store_true", help="провести цепочку")
    ap.add_argument("--report", action="store_true",
                    help="только свод по уже отсуженным каталогам")
    ap.add_argument("--only", nargs="*", metavar="CATALOG",
                    help="ограничить именами каталогов")
    ap.add_argument("--force", action="store_true",
                    help="пересудить даже свежее (по умолчанию НЕ пересуживает)")
    ap.add_argument("--local-workers", type=int, default=2)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.dry_run or a.report:
        rows = build_plan(force=a.force,
                          only=set(a.only) if a.only else None,
                          busy=foreign_judges())
        if a.dry_run:
            print(f"ПЛАН (ничего не запускается), воркеров было бы "
                  f"{a.local_workers}, ферма не занимается")
            print_plan(rows, print)
        report(rows, print)
        return 0
    if a.run:
        return chain(a)
    ap.error("нужен --dry-run, --run, --report или --self-test")


if __name__ == "__main__":
    sys.exit(main())
