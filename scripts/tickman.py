# -*- coding: utf-8 -*-
"""Tick Manager CLI (docs/TICK_MANAGER_SPEC.md; тонкая обёртка над
python_bridge.tick_manager - та же библиотека, что и GUI-модуль).

  python scripts/tickman.py status [--all]        сводка по парам брокера
  python scripts/tickman.py update SYMBOL         конвейер обновления пары
  python scripts/tickman.py recheck SYMBOL        «проверить тики ещё раз»
  python scripts/tickman.py gate SYMBOL FROM TO   гейт-проверка окна (spec §7)
  python scripts/tickman.py pairs add|remove SYM  править список пар
  python scripts/tickman.py freshness DAYS        стандарт свежести
  python scripts/tickman.py watch [--interval S]  фоновый надзор (foreground)
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import tick_cache, tick_manager  # noqa: E402

V_ICON = {"green": "[ok]", "stale": "[..]", "defects": "[! ]",
          "red_cross": "[XX]", "updating": "[~ ]", "no_data": "[--]"}


def cmd_status(args) -> None:
    rows = tick_manager.status_all()
    print(f"брокер: {tick_cache.get_active_broker()}, пар: {len(rows)}")
    for st in rows:
        if not args.all and st["verdict"] == "green":
            line_extra = ""
        holes = sum(1 for s in st["segments"] if s["kind"] == "hole")
        patched = sum(1 for s in st["segments"] if s["kind"] == "patched")
        print(f"{V_ICON.get(st['verdict'], '[??]')} {st['symbol']:8s} "
              f"{st['covered_from'] or '—':10s}..{st['covered_to'] or '—':10s} "
              f"возраст {st['age_days'] if st['age_days'] is not None else '—':>6} дн  "
              f"дыр:{holes} заплаток:{patched}"
              + (f"  | {st['progress'] or st['reason']}" if (st['progress'] or st['reason']) else ""))


def cmd_update(args) -> None:
    st = tick_manager.update_pair(args.symbol.upper())
    print(f"итог: {st['verdict']} {st['reason'] or st['progress']}")


def cmd_recheck(args) -> None:
    st = tick_manager.recheck_pair(args.symbol.upper())
    print(f"итог: {st['verdict']} {st['reason'] or st['progress']}")


def cmd_gate(args) -> None:
    r = tick_manager.assert_ready(args.symbol.upper(),
                                  datetime.fromisoformat(args.date_from),
                                  datetime.fromisoformat(args.date_to))
    print("READY" if r["ready"] else f"NOT READY: {r['reason']}")
    if r.get("checksum"):
        print(f"checksum: {r['checksum']}")
    sys.exit(0 if r["ready"] else 2)


def cmd_plan(args) -> None:
    """Spec §8: what a MULTI-pair task can run now vs what it pauses for.
    Exit 0 = everything ready, 3 = partial (run some, pause for the rest),
    2 = nothing ready - so a shell caller can branch without parsing text."""
    part = tick_manager.partition_ready(
        [s.upper() for s in args.symbols],
        datetime.fromisoformat(args.date_from),
        datetime.fromisoformat(args.date_to))
    for sym in part["ready"]:
        print(f"[ok] {sym}")
    for sym, why in part["blocked"].items():
        print(f"[--] {sym}: {why}")
    print(f"итог: {part['verdict']} "
          f"(готовы {len(part['ready'])}, ждут тиков {len(part['blocked'])})")
    sys.exit({"all_ready": 0, "partial": 3, "none_ready": 2}[part["verdict"]])


def cmd_pairs(args) -> None:
    cfg = tick_manager.load_config()
    broker = tick_cache.get_active_broker()
    pairs = cfg["brokers"].setdefault(broker, {"pairs": [], "freshness_days":
                                               tick_manager.DEFAULT_FRESHNESS_DAYS})["pairs"]
    sym = args.symbol.upper()
    if args.action == "add" and sym not in pairs:
        pairs.append(sym)
        pairs.sort()
    elif args.action == "remove" and sym in pairs:
        pairs.remove(sym)
    tick_manager.save_config(cfg)
    print(f"{broker}: {len(pairs)} пар: {', '.join(pairs)}")


def cmd_freshness(args) -> None:
    cfg = tick_manager.load_config()
    broker = tick_cache.get_active_broker()
    cfg["brokers"].setdefault(broker, {"pairs": []})["freshness_days"] = args.days
    tick_manager.save_config(cfg)
    print(f"{broker}: стандарт свежести = {args.days} дн")


def cmd_watch(args) -> None:
    w = tick_manager.FreshnessWatcher(interval_sec=args.interval)
    print(f"фоновый надзор каждые {args.interval:.0f}с (Ctrl+C для выхода)")
    w.start()
    try:
        while True:
            import time
            time.sleep(60)
    except KeyboardInterrupt:
        w.stop()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("status"); p.add_argument("--all", action="store_true"); p.set_defaults(fn=cmd_status)
    p = sub.add_parser("update"); p.add_argument("symbol"); p.set_defaults(fn=cmd_update)
    p = sub.add_parser("recheck"); p.add_argument("symbol"); p.set_defaults(fn=cmd_recheck)
    p = sub.add_parser("gate"); p.add_argument("symbol"); p.add_argument("date_from"); p.add_argument("date_to"); p.set_defaults(fn=cmd_gate)
    p = sub.add_parser("plan"); p.add_argument("date_from"); p.add_argument("date_to"); p.add_argument("symbols", nargs="+"); p.set_defaults(fn=cmd_plan)
    p = sub.add_parser("pairs"); p.add_argument("action", choices=["add", "remove"]); p.add_argument("symbol"); p.set_defaults(fn=cmd_pairs)
    p = sub.add_parser("freshness"); p.add_argument("days", type=int); p.set_defaults(fn=cmd_freshness)
    p = sub.add_parser("watch"); p.add_argument("--interval", type=float, default=3600.0); p.set_defaults(fn=cmd_watch)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
