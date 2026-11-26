# -*- coding: utf-8 -*-
"""T-029: сверка ЖИВОГО бота с движком, решение против решения, на ЕГО ленте.

ЗАЧЕМ. Демо-бот торговал 02-06.08.2026, и до сих пор ни одно его решение не
сверялось с тем, что предсказал бы движок на той же ленте. Т8 сверила только
скольжение. Расхождение живого бота с движком обесценило бы всю пирамиду
выводов лаборатории; совпадение подводит под неё фундамент.

ЧТО ЭТО НЕ ТАКОЕ, и это надо знать до чтения результата. Контракт §7 требует
ГОЛДЕН-РЕПЛЕЯ: `JournalingPort` пишет журнал вызовов брокера, `ReplayBroker`
проигрывает его назад, и поток решений обязан повториться БИТ В БИТ. Этого
здесь нет и быть не может: боевой драйвер `JournalingPort` НЕ ВЗВОДИТ (проверено
19.08 - в `live/driver.py` нет ни одного упоминания), и лога инъекций
(`event_log` из `sim_harness`) он тоже не ведёт. Значит журнала у записанной
сессии не существует, а есть три других следа:

    ticks.bin    лента КАК ПОЛУЧЕНА (24 байта на тик, см. LiveDriver._record_ticks)
    wal.jsonl    намерения и результаты: что бот РЕШИЛ и что вышло
    history.json сделки и ордера со стороны брокера

Этот скрипт сверяет ПОТОК РЕШЕНИЙ (WAL) с тем, что на той же ленте делает
обычный движок с теми же настройками. Это слабее голден-реплея (не бит в бит, а
операция против операции), но отвечает ровно на вопрос задачи.

ДВЕ ЛОВУШКИ ЛЕНТЫ, обе найдены замером и обе обрабатываются:

* ВРЕМЯ РАЗНОЕ. `ticks.bin` пишет `time_msc` терминала - СЕРВЕРНОЕ время
  (GMT+3 у этого брокера), а WAL пишет `time.time()` - unix. Без сдвига третья
  же операция промахивается мимо ленты на 182 пункта, со сдвигом - на 2.
  Сдвиг здесь не захардкожен: он ПРОВЕРЯЕТСЯ по согласию цен, и скрипт
  ОТКАЗЫВАЕТ, если согласия нет.
* ЛЕНТА МОЖЕТ НЕСТИ НУЛЕВЫЕ ДЫРЫ. В записанной сессии ровно две записи
  целиком нулевые - (0, 0.0, 0.0) подряд, индексы 127938-127939 из 175198. Это
  не рваная запись (та дала бы мусор), а дыра, которой файл дополнен после
  потерянной записи, то есть след аварийного перезапуска. Скормленные движку
  как есть, они дают цену НОЛЬ. Скрипт их считает и выбрасывает вслух.

    python -X utf8 scripts/t029_live_replay.py
    python -X utf8 scripts/t029_live_replay.py --state-dir C:\\MT5Live\\bot_state \\
        --config C:\\MT5Live\\live_demo.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

#: серверное время брокера минус unix, часы. У BrokerR-ECN это GMT+3
#: (терминал печатает его в шапке журнала). Значение ПРОВЕРЯЕТСЯ, не берётся
#: на веру - см. verify_offset().
DEFAULT_OFFSET_H = 3


def load_tape(path: str):
    """ticks.bin -> (DataFrame time/bid/ask, отчёт о целостности).

    Чтение делегировано python_bridge.live.tape (T-113): там ОТКАЗ по
    умолчанию, потому что нулевая запись - это не мусор, а ШОВ, за которым
    стоит время, которого на ленте нет. Здесь швы разрешены ЯВНО и
    называются вслух: сверка T-029 по устройству пересекает разрыв, и это
    надо читать вместе с её числами, а не узнавать потом.
    """
    from python_bridge.live.tape import load as _load, scan as _scan
    from scripts import tape_files

    sd = tape_files.state_dir_of(path)
    if sd is not None:
        # the active tape of a bot: since T-570 the finished days sit next to it (tape/), and a reader of ticks.bin alone reads ONE day silently
        rec, seams, tail = tape_files.scan_state(sd)
        df, _ = tape_files.load_state(sd, allow_seams=True)
    else:
        rec, seams, tail = _scan(path)
        df, _ = _load(path, allow_seams=True)
    dropped = int(len(rec) - len(df))
    return df, {"total": int(len(rec)), "dropped": dropped, "tail_bytes": tail,
                "seams": seams, "kept": int(len(df))}


def load_wal(path: str) -> list[dict]:
    """wal.jsonl -> поток решений: пары намерение/результат, только исполненные."""
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    intents = {r["cid"]: r for r in rows if r["t"] == "intent"}
    out = []
    for r in rows:
        if r["t"] != "result" or r.get("status") != "filled":
            continue
        it = intents.get(r["cid"])
        if it is None:
            continue
        out.append({"cid": r["cid"], "op": it["op"], "is_buy": it.get("is_buy"),
                    "lot": r.get("lot", it.get("lot")), "price": r["price"],
                    "ts": it["ts"]})
    out.sort(key=lambda d: d["ts"])
    return out


def verify_offset(tape, wal, offset_h: int) -> dict:
    """Согласие цен WAL с лентой при заданном сдвиге - ПРОВЕРКА, а не вера.

    Возвращает медиану и максимум расхождения в пунктах. Первые операции
    сессии попадают в самое начало ленты, где поиск упирается в край и
    согласие получается ложно идеальным при ЛЮБОМ сдвиге, поэтому судить надо
    по медиане всего потока.
    """
    import numpy as np
    t = tape["time"].values.astype("datetime64[ms]").astype("int64")
    devs = []
    for r in wal:
        target = int((r["ts"] + offset_h * 3600) * 1000)
        i = int(np.searchsorted(t, target))
        i = min(max(i, 0), len(tape) - 1)
        px = tape["ask"].iloc[i] if r["is_buy"] else tape["bid"].iloc[i]
        devs.append(abs(px - r["price"]) * 1e5)
    devs = np.array(devs)
    return {"median_pts": float(np.median(devs)), "max_pts": float(devs.max()),
            "n": len(devs)}


def engine_decisions(tape, cfg) -> dict:
    """Прогон обычного движка обеими сторонами на той же ленте.

    Берутся ТЕ ЖЕ настройки, что у боевого бота (live_demo.json), и тот же
    вывод pip/contract, что делает scripts/live_bot_demo.py.
    """
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.settings import EngineSettings
    from python_bridge.engine.tick_core import (GateTimers, TickGridEngine,
                                                run_interleaved)

    spec = cfg.get("expected_spec") or {}
    point = float(spec.get("point", 1e-5))
    digits = int(spec.get("digits", 5))
    pip = point * (10.0 if digits in (3, 5) else 1.0)
    contract = float(spec.get("trade_contract_size", 100000.0))

    settings = EngineSettings(**cfg["settings"])
    gates = GateTimers()

    def mk(is_buy):
        return TickGridEngine(
            settings, pip_size=pip, contract_size=contract, is_buy=is_buy,
            point_size=point, account_leverage=int(cfg.get("leverage", 500)),
            shared_gates=gates, margin_hedged=cfg.get("margin_hedged"),
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))

    short, long = mk(False), mk(True)
    short_cycles, long_cycles = run_interleaved(short, long, tape)
    return {"short": short, "long": long,
            "short_cycles": short_cycles, "long_cycles": long_cycles}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--state-dir", default=r"<MT5_LIVE_HOME>\bot_state")
    ap.add_argument("--config", default=r"<MT5_LIVE_HOME>\live_demo.json")
    ap.add_argument("--offset-hours", type=int, default=DEFAULT_OFFSET_H)
    ap.add_argument("--max-median-pts", type=float, default=5.0,
                    help="порог согласия цен; выше - отказ, лента не та")
    a = ap.parse_args(argv)

    from scripts import tape_files

    tape_path = os.path.join(a.state_dir, "ticks.bin")
    wal_path = os.path.join(a.state_dir, "wal.jsonl")
    if not tape_files.files(a.state_dir):                     # neither ticks.bin nor a finished day under tape/ (T-570)
        print(f"НЕТ ФАЙЛА: {tape_path}")
        return 2
    for p in (wal_path, a.config):
        if not os.path.exists(p):
            print(f"НЕТ ФАЙЛА: {p}")
            return 2

    tape, health = load_tape(tape_path)
    print("ЛЕНТА %s" % tape_path)
    print("  тиков записано %d, к прогону %d, оборванный хвост %d байт"
          % (health["total"], health["kept"], health["tail_bytes"]))
    for s_ in health["seams"]:
        print("  ШОВ: %s" % s_)
    if health["seams"]:
        print("  Это след обрыва ХОСТА (тот же пропуск 05.08 17:15 есть и в")
        print("  ленте золотого бота). Прогон ниже ПЕРЕСЕКАЕТ разрыв: берега")
        print("  шва идут соседними тиками, времени между ними на ленте нет.")
    print("  окно %s .. %s (серверное время)"
          % (tape["time"].iloc[0], tape["time"].iloc[-1]))

    wal = load_wal(wal_path)
    print("\nРЕШЕНИЯ ЖИВОГО БОТА (wal.jsonl): %d исполненных" % len(wal))
    for r in wal:
        print("  %s  %-14s %-4s лот %.2f по %.5f"
              % (r["cid"], r["op"], "buy" if r["is_buy"] else "sell",
                 r["lot"], r["price"]))

    off = verify_offset(tape, wal, a.offset_hours)
    print("\nСОГЛАСИЕ ЦЕН при сдвиге %+d ч: медиана %.1f пунктов, максимум %.1f (n=%d)"
          % (a.offset_hours, off["median_pts"], off["max_pts"], off["n"]))
    if off["median_pts"] > a.max_median_pts:
        print("ОТКАЗ: лента не согласуется с WAL - сверять нечего.")
        return 2
    print("  сдвиг ПОДТВЕРЖДЁН данными, а не взят на веру")

    cfg = json.load(open(a.config, encoding="utf-8"))
    res = engine_decisions(tape, cfg)
    s_closed = [c for c in res["short_cycles"] if c.closed]
    l_closed = [c for c in res["long_cycles"] if c.closed]

    live_opens = sum(1 for r in wal if r["op"] == "market_open")
    live_closes = sum(1 for r in wal if r["op"] == "close_position")

    print("\nДВИЖОК НА ТОЙ ЖЕ ЛЕНТЕ (те же настройки, обе стороны)")
    print("  закрытых циклов: short %d, long %d" % (len(s_closed), len(l_closed)))
    print("  открытых ордеров на конец: short %d, long %d"
          % (len(res["short"].orders), len(res["long"].orders)))
    print("")
    print("=== СВЕРКА ЦИКЛ ПРОТИВ ЦИКЛА ===")
    for name, cycles in (("short", s_closed), ("long", l_closed)):
        for c in cycles:
            print("  движок %-5s колен %d, закрыт %s, профит %+8.2f (%s)"
                  % (name, c.levels, str(c.close_time)[:19], c.profit, c.close_reason))
    eng_total = sum(c.profit for c in s_closed + l_closed)
    print("  движок ИТОГО по закрытым циклам: %+.2f" % eng_total)
    print("  живой бот: открытий %d, закрытий позиций %d;"
          " реализованное искать по realized= в alerts.log" % (live_opens, live_closes))

    print("")
    print("ЧТО ЭТА СВЕРКА НЕ ДОКАЗЫВАЕТ - читать вместе с числами:")
    print("  * ШКАЛЫ ОБРАБОТКИ РАЗНЫЕ. Лента дописывается СКВОЗЬ перезапуски бота,")
    print("    а курсор живого движка посессионный (heartbeat 05.08 12:11 даёт")
    print("    cursor=34448 при 175198 тиках ленты). Один непрерывный прогон по")
    print("    всей ленте и живой бот с рестартами идут по ОДНОЙ ленте, но не по")
    print("    одной шкале - совпадение ВРЕМЕНИ закрытия здесь не обязано быть")
    print("    точным, а совпадение СОСТАВА корзины и ДЕНЕГ обязано.")
    print("  * СЧЁТ ОБЩИЙ С ДРУГИМ БОТОМ: balance/equity в alerts - счёта целиком,")
    print("    на нём же торговал золотой бот, поэтому денежные гарды НЕ включены.")
    print("  * ЭТО НЕ ГОЛДЕН-РЕПЛЕЙ §7 (бит в бит): боевой драйвер не пишет журнал")
    print("    JournalingPort, поэтому поток вызовов брокера сверять не с чем.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
