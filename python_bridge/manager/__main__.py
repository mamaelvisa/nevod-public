# -*- coding: utf-8 -*-
"""CLI менеджера очереди (А1, v1) - тонкая обёртка над queue_store
(вся логика в библиотеке - закладка под GUI, решение 10.07).

  python -m python_bridge.manager add <type> --args '{"k": "v"}' [--prio N]
      [--machines local,farmnode] [--not-preemptible] [--note ...]
  python -m python_bridge.manager list [--all]
  python -m python_bridge.manager pause|resume|cancel|requeue <id>
  python -m python_bridge.manager prio <id> <N>
  python -m python_bridge.manager status
  python -m python_bridge.manager screen <SYMBOL> [...]

Демон-диспетчер (запуск/вытеснение процессов) - следующий слой; до него
очередь уже полезна как персистентный план работ с приоритетами.

ПУСКОВЫЕ ВОРОТА (Т38 пол капитала + Т41 скрининг трендовости, 11.08.2026)
живут на приёмке тикета `add campaign` - это единственная дверь всех путей
запуска (GUI, драйвер walk_forward, leg_pipeline, руки). Логика - в
launch_gates.py. ПО УМОЛЧАНИЮ ВОРОТА ТОЛЬКО ПРЕДУПРЕЖДАЮТ: тикет ставится
в очередь, отказ печатается в stderr. Реальный отказ включается
переменной окружения NEVOD_GATES=enforce. Не-кампании воротами не
трогаются никогда.
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from .queue_store import DEFAULT_QUEUE_DIR, QueueStore


def _fmt_eta(sec: float | None) -> str:
    if sec is None:
        return "?"
    return f"{sec / 3600:.1f}ч" if sec >= 3600 else f"{sec / 60:.0f}м"


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m python_bridge.manager", description=__doc__)
    ap.add_argument("--queue-dir", default=DEFAULT_QUEUE_DIR)
    sub = ap.add_subparsers(dest="verb", required=True)

    p = sub.add_parser("add")
    p.add_argument("type")
    p.add_argument("--args", default="{}", help="JSON аргументов задачи")
    p.add_argument("--prio", type=int, default=0)
    p.add_argument("--machines", default="local", help="через запятую: local,farmnode")
    p.add_argument("--not-preemptible", action="store_true",
                   help="демон не будет вытеснять (MT5-проходы)")
    p.add_argument("--note", default="")
    # --- пусковые ворота Т38/Т41 (только для type=campaign) ---------------
    p.add_argument("--below-floor-ack", default=None, metavar="ПРИЧИНА",
                   help="Т38: осознанный запуск на депозите НИЖЕ оценки пола; "
                        "причина обязательна и пишется в тикет "
                        "(флаг без причины обходом НЕ считается)")
    p.add_argument("--skip-screen", default=None, metavar="ПРИЧИНА",
                   help="Т41: запуск без свежего скрининга трендовости; "
                        "причина обязательна и пишется в тикет")
    p.add_argument("--screen-now", action="store_true",
                   help="Т41: посчитать скрининг прямо здесь (H1 из "
                        "локального кэша, ~1-2 с, ферма и MT5 не нужны) и "
                        "записать вердикт")
    p.add_argument("--screen-max-age-days", type=float, default=None,
                   metavar="N",
                   help="Т41: потолок свежести вердикта, дни (умолчание 30 "
                        "или NEVOD_SCREEN_MAX_AGE_DAYS)")

    p = sub.add_parser("screen", help="Т41: посчитать и записать вердикт "
                                      "скрининга трендовости символа")
    p.add_argument("symbols", nargs="+")

    sub.add_parser("list").add_argument("--all", action="store_true")
    for verb in ("pause", "resume", "cancel", "requeue"):
        sub.add_parser(verb).add_argument("id")
    p = sub.add_parser("prio")
    p.add_argument("id")
    p.add_argument("value", type=int)
    sub.add_parser("status")
    p = sub.add_parser("farm", help="T-098: занята ли ферма и чем - по уликам "
                                    "из логов тикетов, без ssh")
    p.add_argument("--max-age-min", type=float, default=60.0)

    args = ap.parse_args()
    q = QueueStore(args.queue_dir)

    if args.verb == "add":
        from . import launch_gates as G
        from .task_types import NON_PREEMPTIBLE_TYPES
        preemptible = (not args.not_preemptible
                       and args.type not in NON_PREEMPTIBLE_TYPES)
        targs = json.loads(args.args)
        # ВОРОТА Т38/Т41. Весь вывод - в stderr: драйвер walk_forward
        # достаёт id тикета из stdout (stdout.strip().split()[1]), и любая
        # лишняя строка там отдала бы ему мусорный id.
        enforce = G.enforcing()
        try:
            verdicts = G.check_ticket(
                args.type, targs, below_floor_ack=args.below_floor_ack,
                skip_screen=args.skip_screen, screen_now=args.screen_now,
                max_age_days=args.screen_max_age_days)
            for line in G.format_lines(verdicts, enforce):
                print(line, file=sys.stderr, flush=True)
            if verdicts:
                targs["launch_gates"] = G.gate_record(verdicts, enforce)
            if args.skip_screen:
                # T-065 (патч B1): причина едет В САМИХ args тикета - оттуда
                # task_types._campaign кладёт её в argv кампании, и пусковые
                # ворота (патч B2) видят тот же обход, что и приёмка.
                targs.setdefault("skip_screen", args.skip_screen)
        except Exception as exc:                              # noqa: BLE001
            # Последняя сетка безопасности: сломанные ворота НЕ имеют права
            # ронять постановку тикета - пять живых драйверов ходят этой же
            # дверью каждые несколько минут.
            verdicts = []
            print(f"[ВОРОТА] СБОЙ приёмки ({type(exc).__name__}: "
                  f"{str(exc)[:160]}) - ставлю тикет без проверки (fail-open)",
                  file=sys.stderr, flush=True)
        if enforce and any(v.blocks for v in verdicts):
            raise SystemExit(2)
        t = q.add(args.type, targs, priority=args.prio,
                  machines=args.machines.split(","),
                  preemptible=preemptible, note=args.note)
        print(f"queued {t.id} ({t.type}, prio {t.priority}, {','.join(t.machines)})")
    elif args.verb == "screen":
        from . import launch_gates as G
        for sym in args.symbols:
            r = G.screen_symbol(sym)
            mark = "OK   " if r["ok"] else "ОТКАЗ"
            print(f"{mark} {r['symbol']}: медиана {r['median_run']}, худший "
                  f"{r['worst_run']}, порог {r['threshold']}"
                  + (f" - {r['why']}" if r["why"] else ""))
        print(f"вердикты записаны: {G.SCREEN_STORE}")
    elif args.verb == "list":
        # КОЛОНКА ГОВОРИТ ПРО СЧЁТ, А НЕ ПРО ДРАЙВЕР (T-098). Раньше здесь
        # печаталось поле `machines` - «где разрешено жить драйверу», - и
        # 16.08 по нему вывели «оба прогона локальные» ровно тогда, когда на
        # FARMNODE шли три remote_worker. Теперь колонка читает аргументы тикета.
        from . import where_compute as WC
        states = None if args.all else ("queued", "running", "paused")
        for t in q.list(states=states):
            when = time.strftime("%d.%m %H:%M", time.localtime(t.created_at))
            print(f"{t.id}  {t.state:<9} prio={t.priority:<3} {t.type:<12} "
                  f"{WC.label(t):<16} {when}  {t.note}")
    elif args.verb == "pause":
        print(q.pause(args.id).state)
    elif args.verb == "resume":
        print(q.resume(args.id).state)
    elif args.verb == "cancel":
        print(q.cancel(args.id).state)
    elif args.verb == "requeue":
        try:
            print(q.requeue_failed(args.id).state)
        except Exception as _e:  # noqa: BLE001
            # T-185: молчаливый requeue на cancelled-тикете стоил 8 минут -
            # команда отработала, не сделав ничего. Отказ говорит словами и
            # подсказывает дорогу.
            print("requeue поднимает ТОЛЬКО failed-тикеты (%s). "
                  "Отменённый руками ставится заново: manager add <тип> "
                  "--args '<json из старого тикета>'" % _e)
            raise SystemExit(1)
    elif args.verb == "prio":
        t = q.set_priority(args.id, args.value)
        print(f"{t.id} prio={t.priority}")
    elif args.verb == "status":
        from . import where_compute as WC
        s = q.status()
        by_id = {t.id: t for t in q.list(states=None)}
        print("состояния:", " ".join(f"{k}={v}" for k, v in s["counts"].items() if v))
        for r in s["running"]:
            since = time.strftime("%H:%M", time.localtime(r["since"])) if r["since"] else "?"
            t = by_id.get(r["id"])
            where = WC.label(t) if t is not None else "?"
            print(f"  running: {r['id']} {r['type']} pid={r['pid']} с {since} "
                  f"[счёт: {where}]")
        for i, item in enumerate(s["queued"], 1):
            t = by_id.get(item["id"])
            where = WC.label(t) if t is not None else "?"
            print(f"  {i}. {item['id']} {item['type']} prio={item['prio']} "
                  f"eta~{_fmt_eta(item['eta_sec'])} [счёт: {where}]")
        ev = WC.farm_evidence(args.queue_dir)
        if ev:
            print("ФЕРМА, по уликам из логов за час:")
            print(WC.render_farm(ev))
    elif args.verb == "farm":
        from . import where_compute as WC
        max_age = args.max_age_min * 60.0
        print(WC.render_farm(WC.farm_evidence(args.queue_dir, max_age_s=max_age),
                             max_age_s=max_age))


if __name__ == "__main__":
    main()
