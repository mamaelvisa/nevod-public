# -*- coding: utf-8 -*-
"""T59: pure admission control for daemon v1.5 (2 concurrent tickets).

This module answers ONE question: may ticket X start now, given what is
already running? It is deliberately a pure function over declared
footprints - no psutil, no ssh, no queue access - so it can be tested
against hand-written pools (the c26429c precedent) and so the daemon,
the dispatcher and the monitor keep arguing from the same numbers
(budgets derive from fleet_policy constants, never re-declared here).

Why a ledger of DECLARED footprints and not observed processes: a
just-admitted campaign's pool ramps for 60-90 s; a second ticket sized
from observed RAM in that window sees the first one's slots as free.
Observed-process accounting cannot close that hole (2026-08-06 farm
wedge, 2026-08-08 swap, the $1M fold6 OOM ladder are all this class).

NOT wired into daemon.py yet - v1.5 wiring is a separate, daytime step:
the running daemon may be auto-restarted at any hour and must not pick
up half-shipped semantics. Importing nothing from daemon keeps this file
inert until then.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

from python_bridge.fleet_policy import (
    DISK_FLOOR_GB,
    FARM_RESERVE_GB,
    LOCAL_RESERVE_GB,
    farm_slot_gb,
    host_ceiling,
    worker_gb_for_window,
)

MACHINES = ("local", "farm")

# Types the ledger knows to be light: one local process, small bounded
# RAM, no farm use. Listed HERE (not inferred) so a new ticket type
# cannot silently pair - an undeclared type is EXCLUSIVE by default,
# which makes v1.5 a strict superset of v1 for unknown work.
LIGHT_LOCAL_GB = 4.0
LIGHT_TYPES = {
    "py_verify",
    "fixed_pass",
    "extend",
    "fetch_ticks",
    "basket_analyze",
    "basket_reopt",
    "complete_card",
}

# Exclusive regardless of args: verify_mt5 shares the box with a live MT5
# terminal and does not survive interference; complete_cards_batch spans
# both machines unpredictably; cmd is an arbitrary argv the ledger cannot
# cost. Exclusive = occupies the whole fleet, pairs with nothing.
EXCLUSIVE_TYPES = {"verify_mt5", "complete_cards_batch", "cmd"}


@dataclass
class MachineAsk:
    """What one ticket claims on one machine."""
    workers: int = 0
    per_worker_gb: float = 0.0

    @property
    def mem_gb(self) -> float:
        return self.workers * self.per_worker_gb


@dataclass
class Footprint:
    """A ticket's declared claim on the fleet.

    `token` is the campaign identity (args.catalog_dir): the FARMNODE
    generation fence assumes one campaign token runs at a time ("manager
    serializes") - under 2 slots the ledger must enforce that from the
    outside, or a same-token twin pkills its sibling's watch runner.
    """
    ticket_id: str
    asks: dict = field(default_factory=dict)   # machine -> MachineAsk
    exclusive: bool = False
    token: str | None = None

    def ask(self, machine: str) -> MachineAsk:
        return self.asks.get(machine) or MachineAsk()


def default_budgets(local_total_gb: float = 80.0,
                    farm_total_gb: float | None = None) -> dict:
    """Memory budgets per machine = total - the SAME reserves the sizing
    policy uses. Callers with a fresher total (psutil, fleet sample) pass
    it in; the reserve is never re-declared."""
    if farm_total_gb is None:
        farm_total_gb = measured_farm_total_gb()
    return {
        "local": local_total_gb - LOCAL_RESERVE_GB,
        "farm": farm_total_gb - FARM_RESERVE_GB,
    }


# ИТОГ ПАМЯТИ ФЕРМЫ - ИЗМЕРЯЕТСЯ, А НЕ ОБЪЯВЛЯЕТСЯ (T-122, 21.08.2026).
#
# Здесь стояла константа 46.0, и она пережила железо: 17.08 ферма выросла до
# 188 ГБ, а леджер продолжал делить 46. Цена посчитана на живом прогоне
# 21.08 в 00:49 - бюджет 46 - 6 = 40 ГБ, окно золота 5.94 ГБ на воркера,
# 40 // 5.94 = 6, и ровно шесть удалённых слотов получил золотой
# walk-forward на 120-ядерной машине со 177 ГБ свободных, нулевым давлением
# ввода-вывода и load average 6.7. Потолок политики (24) при этом даже не
# участвовал в решении: его срезал бюджет, которого давно нет.
#
# Своей же докстрокой default_budgets говорила, как надо: "Callers with a
# fresher total (psutil, fleet sample) pass it in". Теперь итог спрашивается
# у машины.
#
# НАПРАВЛЕНИЕ ОТКАЗА. Если проба не ответила - берётся СТАРОЕ маленькое
# число, а не большое. Проба, которая молча выдаёт больший бюджет при
# недоступной ферме, - это способ обойти лимит, а не измерить его.
#
# ЛОКАЛЬНЫЙ ИТОГ НАРОЧНО НЕ ТРОНУТ: у этой машины потолок - ДИСК, а не
# память (из шести воркеров считал один, пятеро ждали parquet), и поднятый
# бюджет памяти просто пустил бы больше воркеров ждать диска.
FARM_TOTAL_FALLBACK_GB = 46.0
FARM_TOTAL_TTL_S = 600.0
_farm_total_cache = {"at": 0.0, "gb": None}


def measured_farm_total_gb(sampler=None, now=None,
                           ttl_s: float | None = None) -> float:
    """Сколько памяти у фермы ВСЕГО, ГБ. Замер кэшируется на ttl_s секунд.

    Кэш обязателен: проба - это ssh-заход с таймаутом 90 с, а решение о
    допуске принимается на каждом шаге демона.
    """
    ttl = FARM_TOTAL_TTL_S if ttl_s is None else ttl_s
    t = time.time() if now is None else now
    if (_farm_total_cache["gb"] is not None
            and t - _farm_total_cache["at"] < ttl):
        return _farm_total_cache["gb"]
    gb = None
    try:
        if sampler is None:
            import importlib.util
            here = os.path.dirname(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))))
            spec = importlib.util.spec_from_file_location(
                "fleet_cli_budget", os.path.join(here, "scripts", "fleet.py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            sampler = mod.sample_farm
        s = sampler()
        if getattr(s, "reachable", True) and getattr(s, "mem_total_gb", None):
            gb = float(s.mem_total_gb)
    except Exception:      # noqa: BLE001 - проба не обязана быть доступной
        gb = None
    if gb is None:
        # НЕ кэшируем неудачу: иначе одна сетевая икота держала бы ферму
        # на старом бюджете десять минут.
        return FARM_TOTAL_FALLBACK_GB
    _farm_total_cache["at"] = t
    _farm_total_cache["gb"] = gb
    return gb


def _explicit_workers(raw, blind: int) -> int:
    """Worker count from a ticket arg, where an EXPLICIT 0 survives (T-244).

    The whole rule in one place, because it was broken in the same way in
    four files: `int(args.get(key) or N)` cannot tell "the ticket said
    nothing" from "the ticket said zero", and only the first deserves the
    blind-fit default. Garbage (a string, a float, None) falls back to
    `blind` - a ticket that cannot be read has not said zero either.
    """
    if raw is None or isinstance(raw, bool):
        return blind
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return blind


def derive_footprint(ticket: dict, ticks_lookup=None) -> Footprint:
    """Compute a ticket's declared footprint from its own args.

    `ticks_lookup(window_key) -> int | None` lets the daemon re-price a
    campaign AT ADMISSION TIME (fixes enqueue-time staleness: with the
    T29 lookahead a pre-sized ticket can queue for hours). No lookup, or
    a lookup miss, prices the window as UNKNOWN - and an unknown window
    must never be cheaper than a known one (worker_gb_for_window returns
    its conservative 12 GB), or the estimate becomes a way to sneak past
    the limit.
    """
    tid = str(ticket.get("id") or "?")
    ttype = ticket.get("type") or "cmd"
    args = ticket.get("args") or {}

    if ttype in EXCLUSIVE_TYPES:
        return Footprint(tid, exclusive=True)

    if ttype in LIGHT_TYPES:
        return Footprint(tid, asks={"local": MachineAsk(1, LIGHT_LOCAL_GB)})

    if ttype == "recompute" and args.get("no_remote", False):
        return Footprint(tid, asks={"local": MachineAsk(1, LIGHT_LOCAL_GB)})

    if ttype == "campaign":
        window_ticks = None
        if ticks_lookup is not None:
            try:
                window_ticks = ticks_lookup(
                    f"{args.get('symbol')}:{args.get('date_from')}"
                    f":{args.get('date_to')}")
            except Exception:
                window_ticks = None     # unknown must price as unknown
        gb_local = worker_gb_for_window(window_ticks)
        if window_ticks is None and args.get("remote_mem_per_worker_mb"):
            # The ticket already CARRIES a window-sized estimate: the wf
            # driver computes GB-per-worker from the fold's tick count and
            # ships it as the runner's memory prior (the $1M incident fix).
            # Using it beats worker_gb_for_window's unknown-window default,
            # which is deliberately pessimistic (12 GB) and would refuse
            # every pairing on windows that are merely unmeasured here.
            gb_local = float(args["remote_mem_per_worker_mb"]) / 1024.0
        # A campaign ticket without an explicit ask gets the blind-fit
        # figure (the aec54cb lesson: a blind request must fit at ANY
        # window - ask little, not 8).
        #
        # AN EXPLICIT ZERO IS ZERO (T-244, 07.09.2026). `or 2` turned a
        # deliberate "compute nothing locally" into a request for two local
        # workers, so a REMOTE-ONLY ticket could not be expressed at all:
        # eight walk-forward campaigns queued behind a local budget of 4
        # cores while the farm ran 7-12 workers of 104. Missing/None keeps
        # the blind-fit 2 - that is a ticket that never said anything, not
        # a ticket that said zero.
        w_local = _explicit_workers(args.get("max_workers"), blind=2)
        asks = {}
        if w_local > 0:
            asks["local"] = MachineAsk(w_local, gb_local)
        if args.get("remote", False):
            # ЦЕНА СЛОТА ФЕРМЫ - ИЗМЕРЕННАЯ КОНСТАНТА, А НЕ ОЦЕНКА ПО ОКНУ
            # (T-124, 21.08.2026). Здесь стояла та же величина, что у
            # локального слота - полный след воркера по окну. На ферме она
            # неверна ПО ПОСТРОЕНИЮ: блок тиков лежит в памяти один на всех,
            # а в оценку по окну он входит целиком и оплачивается каждым
            # слотом заново. Замер того же вечера: тикет нёс 10125 МБ, пик
            # воркера этого же прогона - медиана 2334 МБ, завышение 4.3x, и
            # ферма из 48 слотов получала 4. Обоснование константы и лестница
            # до 48 воркеров - fleet_policy.FARM_PRIVATE_SLOT_GB.
            gb_farm = farm_slot_gb()
            w_farm = _explicit_workers(args.get("remote_max_workers"), blind=2)
            if w_farm > 0:
                asks["farm"] = MachineAsk(w_farm, gb_farm)
        return Footprint(tid, asks=asks,
                         token=args.get("catalog_dir") or None)

    # bench / slow_verify / anything not declared above: cost unknown.
    return Footprint(tid, exclusive=True)


@dataclass
class Decision:
    ok: bool
    reason: str        # explain-first, same philosophy as Capacity.limited_by

    def __bool__(self) -> bool:  # allows `if admit(...):`
        return self.ok


def _is_campaign(fp: Footprint) -> bool:
    return fp.token is not None


def _uses_farm(fp: Footprint) -> bool:
    return fp.ask("farm").workers > 0


def admit(candidate: Footprint,
          running: list,
          budgets: dict | None = None,
          slots: int = 2,
          allow_campaign_pair: bool = False,
          max_remote_users: int = 1,
          ceilings: dict | None = None,
          disk_free_gb: dict | None = None) -> Decision:
    """May `candidate` start alongside `running`?

    Stage knobs (see the T59 design doc, staged rollout):
      stage A: allow_campaign_pair=False           (campaign + light only)
      stage B: allow_campaign_pair=True, max_remote_users=1
      stage C: allow_campaign_pair=True, max_remote_users=2
    slots=1 reproduces v1 exactly: nothing pairs with anything.

    `disk_free_gb` = {machine: free GB on its cache volume}. RAM is not
    the only thing a run consumes: opening a window materializes a
    derived mmap layer of 24 bytes per tick (~9 GB for a 4-year gold
    window). On 2026-08-11 the local volume reached zero with five
    campaigns running - two of them and every OOS leg of a walk-forward
    fold died on errno 28, and one fold became a permanent hole. The
    fleet gate has checked this for hand-launched work since 2026-08-06;
    the manager path never did. An unknown machine (absent key) is not
    treated as full - the disk janitor is the enforcement, this is
    admission control.
    """
    budgets = budgets or default_budgets()
    ceilings = ceilings or {m: host_ceiling(m) for m in MACHINES}
    disk_free_gb = disk_free_gb or {}

    for m in MACHINES:
        if candidate.ask(m).workers and m in disk_free_gb \
                and disk_free_gb[m] < DISK_FLOOR_GB:
            return Decision(False,
                            f"{m}: disk {disk_free_gb[m]:.1f} GB free "
                            f"< floor {DISK_FLOOR_GB:.0f} GB")

    if len(running) >= slots:
        return Decision(False, f"slots full ({len(running)}/{slots})")

    # AN EMPTY FLEET IS NOT A BLANK CHEQUE (2026-08-12). There used to be a
    # `if not running: return Decision(True, "machine empty")` right here,
    # short-circuiting every capacity check below - so the FIRST campaign of
    # the day was admitted at whatever size it asked for, and the only thing
    # standing between the farm and a 200 GB ask was the driver pre-sizing
    # itself from a snapshot of free memory. That snapshot is exactly what
    # cost gold fold8 25 hours at one worker, and it cannot be removed while
    # it is also the only capacity guard on this path. Co-tenancy rules
    # (exclusivity, pairing, token, ssh budget) are all about NEIGHBOURS and
    # stay no-ops on an empty fleet; the memory/ceiling arithmetic below is
    # about the MACHINE and now always runs.
    if running and candidate.exclusive:
        return Decision(False, "candidate is exclusive and the fleet is busy")
    for r in running:
        if r.exclusive:
            return Decision(False,
                            f"{r.ticket_id} is exclusive, nothing pairs")

    for r in running:
        if candidate.token and r.token == candidate.token:
            return Decision(False,
                            f"campaign token already running ({r.ticket_id}:"
                            f" {candidate.token}) - the generation fence"
                            f" requires serialization per token")

    if _is_campaign(candidate) and not allow_campaign_pair:
        for r in running:
            if _is_campaign(r):
                return Decision(False,
                                "campaign+campaign pairing is stage 2 - "
                                "not enabled")

    remote_users = sum(1 for r in running if _uses_farm(r))
    if _uses_farm(candidate) and remote_users >= max_remote_users:
        return Decision(False,
                        f"farm users {remote_users} >= cap {max_remote_users}"
                        f" (ssh budget: one batch session per campaign)")

    for m in MACHINES:
        want = candidate.ask(m)
        if want.workers == 0:
            continue
        have_mem = sum(r.ask(m).mem_gb for r in running)
        have_w = sum(r.ask(m).workers for r in running)
        if have_mem + want.mem_gb > budgets[m]:
            return Decision(False,
                            f"{m}: {have_mem:.1f} + {want.mem_gb:.1f}"
                            f" > {budgets[m]:.1f} GB")
        if have_w + want.workers > ceilings[m]:
            return Decision(False,
                            f"{m}: workers {have_w} + {want.workers}"
                            f" > ceiling {ceilings[m]}")
    return Decision(True,
                    "; ".join(
                        f"{m}: {sum(r.ask(m).mem_gb for r in running):.1f}"
                        f" + {candidate.ask(m).mem_gb:.1f}"
                        f" <= {budgets[m]:.1f}"
                        for m in MACHINES if candidate.ask(m).workers))


def clamp_workers(candidate: Footprint,
                  running: list,
                  budgets: dict | None = None,
                  ceilings: dict | None = None) -> dict:
    """Turn "fits" into "safe": the largest worker counts per machine the
    ledger's REMAINDER allows for this candidate. The daemon rewrites
    args.max_workers / remote_max_workers down to these before build_argv,
    so the campaign's self-sizing agrees with the ledger (both price via
    worker_gb_for_window).

    Returns machine -> workers (0 = machine unavailable to it). Does not
    decide admission - a clamp to zero on a machine the ticket NEEDS is
    the caller's cue to wait, not to launch a crippled run.
    """
    budgets = budgets or default_budgets()
    ceilings = ceilings or {m: host_ceiling(m) for m in MACHINES}
    out = {}
    for m in MACHINES:
        want = candidate.ask(m)
        if want.workers == 0:
            continue
        mem_left = budgets[m] - sum(r.ask(m).mem_gb for r in running)
        w_left = ceilings[m] - sum(r.ask(m).workers for r in running)
        by_mem = int(mem_left // want.per_worker_gb) if want.per_worker_gb > 0 \
            else w_left
        out[m] = max(0, min(want.workers, by_mem, w_left))
    return out
