#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-161: snapshot of LIVE Alfa-Forex spreads - the day-session leg.

The night attach (01.09 22:51, docs/reports/T161_alfa_spec.txt) caught
rollover-hour spreads and three symbols with no quote at all (CADCHF,
CADJPY, NZDCAD read spread 0 = stale book, not free trading). The verdict
on broker costs needs the DAY session: this instrument samples spreads
every few seconds over several minutes and writes MEDIANS - a single read
is one tick of the book and lies by 2x on crosses.

Attach is path-based to the RUNNING, logged-in terminal - no credentials
(standing rule: never type the password). Read-only: symbol_info only.

Output: docs/reports/T161_alfa_day_spreads.txt (+ .json beside) with
median/p90 spread per symbol in points and pips, sample count, and the
half-spread delta per trade in USD at 0.01 lot against the BrokerR tick
spread the legs are costed with - the number T-189's cost sweep prices.
Designed for Task Scheduler: exits 0/1, no prompts, UTF-8 output.
"""
import argparse
import io
import json
import os
import statistics as st
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERMINAL = r"C:\Program Files\MetaTrader 5 Alfa-Forex\terminal64.exe"
SUFFIX = "rfd"
MAJORS = ("AUDCAD", "AUDNZD", "CADCHF", "CADJPY", "EURCAD", "EURCHF",
          "EURGBP", "EURUSD", "GBPCHF", "GBPJPY", "GBPUSD", "NZDCAD",
          "NZDUSD", "USDCAD", "USDCHF", "XAUUSD",
          # the live Alfa bots also trade these three; NZDCHF had no measured spread at all (T-491 second pass, row 34)
          "GBPCAD", "NZDCHF", "USDJPY")


REFUSAL = os.path.join(ROOT, "logs", "t161_refusal.json")


def write_refusal(why: str) -> None:
    """Leave a marker for health_sweep: the snapshot could not attach."""
    os.makedirs(os.path.dirname(REFUSAL), exist_ok=True)
    with open(REFUSAL, "w", encoding="utf-8") as f:
        json.dump({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "why": why, "terminal": TERMINAL}, f, ensure_ascii=False)


def clear_refusal() -> None:
    try:
        os.remove(REFUSAL)
    except OSError:
        pass



def sample(minutes: float, period_s: float):
    import MetaTrader5 as mt5
    if not mt5.initialize(path=TERMINAL):
        # T-235 (07.09.2026): a silent "attach FAILED" in a scheduler log is how
        # two daily snapshots were lost while the Alfa terminal lay dead after
        # the 05.09 blackout. The refusal is now a MARKER that health_sweep
        # reads (check_alfa_snapshot) and voices; a later success removes it.
        why = "attach FAILED: %s (терминал должен быть запущен и залогинен)" % (mt5.last_error(),)
        print("ОТКАЗ СНИМКА: " + why)
        write_refusal(why)
        return None
    clear_refusal()
    try:
        names = [s + SUFFIX for s in MAJORS]
        for n in names:
            mt5.symbol_select(n, True)
        acc = mt5.account_info()
        spreads = {n: [] for n in names}
        t_end = time.time() + minutes * 60.0
        n_rounds = 0
        while time.time() < t_end:
            for n in names:
                si = mt5.symbol_info(n)
                if si is None:
                    continue
                # spread==0 with a dead tick is a stale book (night lesson:
                # three symbols read 0 and it meant NO quote, not free)
                tick = mt5.symbol_info_tick(n)
                if not tick or not tick.bid or not tick.ask:
                    continue
                pts = round((tick.ask - tick.bid) / si.point)
                if pts >= 0:
                    spreads[n].append(pts)
            n_rounds += 1
            time.sleep(period_s)
        return {"account": getattr(acc, "login", None),
                "server": getattr(acc, "server", None),
                "rounds": n_rounds, "spreads": spreads,
                "points": {n: mt5.symbol_info(n).point for n in names
                           if mt5.symbol_info(n)}}
    finally:
        mt5.shutdown()


def pip_of(name: str) -> float:
    return 0.01 if "JPY" in name else (0.1 if name.startswith("XAU") else
                                       0.0001)


def report(data, out_txt: str, out_json: str) -> int:
    lines = []
    lines.append("АЛЬФА-ФОРЕКС, дневной снимок спредов (%s, сервер %s)"
                 % (time.strftime("%Y-%m-%d %H:%M"), data.get("server")))
    from provenance import stamp
    lines.append(stamp(profile="живой терминал %s, дневной снимок" % data.get("server"), units={"кругов": data["rounds"]},
                       window=time.strftime("%Y-%m-%d %H:%M"), source="scripts/t161_alfa_spread_snapshot.py"))
    lines.append("выборка: %d кругов; спред в пунктах 5-значника и в пипсах"
                 % data["rounds"])
    lines.append("")
    lines.append("%-10s %8s %8s %8s %8s" % ("символ", "медиана", "p90",
                                            "пипсы", "замеров"))
    rows = {}
    for n, xs in sorted(data["spreads"].items()):
        if not xs:
            lines.append("%-10s   НЕТ КОТИРОВКИ (мёртвая книга)" % n)
            rows[n] = None
            continue
        xs2 = sorted(xs)
        med = xs2[len(xs2) // 2]
        p90 = xs2[int(0.9 * (len(xs2) - 1))]
        pt = data["points"].get(n) or 0.00001
        pips = med * pt / pip_of(n)
        rows[n] = {"median_pts": med, "p90_pts": p90, "pips": round(pips, 2),
                   "n": len(xs)}
        lines.append("%-10s %8d %8d %8.2f %8d" % (n, med, p90, pips, len(xs)))
    lines.append("")
    lines.append("Дельта полуспреда на сделку при лоте 0.01 (пипс ~0.10$):")
    lines.append("  0.5 x пипсы x 0.10$ - прибавка к цене сделки против")
    lines.append("  тикового спреда BrokerRа, который уже сидит в ногах;")
    lines.append("  сравнивать с разверткой T-189 (перелома нет до 10$).")
    txt = "\n".join(lines) + "\n"
    io.open(out_txt, "w", encoding="utf-8").write(txt)
    json.dump({"taken_at": time.time(), "server": data.get("server"),
               "rounds": data["rounds"], "rows": rows},
              io.open(out_json, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(txt)
    print("записано:", out_txt)
    return 0


def self_test() -> int:
    assert pip_of("EURUSDrfd") == 0.0001
    assert pip_of("GBPJPYrfd") == 0.01
    assert pip_of("XAUUSDrfd") == 0.1
    # отчёт не падает на мёртвой книге и пустых рядах
    data = {"server": "X", "rounds": 3,
            "spreads": {"EURUSDrfd": [14, 15, 14], "CADCHFrfd": []},
            "points": {"EURUSDrfd": 0.00001}}
    import tempfile
    d = tempfile.mkdtemp()
    rc = report(data, os.path.join(d, "t.txt"), os.path.join(d, "t.json"))
    assert rc == 0
    j = json.load(io.open(os.path.join(d, "t.json"), encoding="utf-8"))
    assert j["rows"]["CADCHFrfd"] is None
    assert j["rows"]["EURUSDrfd"]["median_pts"] == 14
    assert abs(j["rows"]["EURUSDrfd"]["pips"] - 1.4) < 1e-9
    print("самопроверка t161_alfa_spread_snapshot: OK (пипс по классу "
          "символа, мёртвая книга не роняет отчёт, медиана в пипсах)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--minutes", type=float, default=5.0)
    ap.add_argument("--period", type=float, default=3.0)
    ap.add_argument("--out", default=os.path.join(
        ROOT, "docs", "reports", "T161_alfa_day_spreads.txt"))
    ap.add_argument("--terminal", default=None,
                    help="путь к terminal64.exe другого терминала (по умолчанию BrokerA); T-246: C:/MT5Cent")
    ap.add_argument("--suffix", default=None,
                    help="суффикс символов брокера (по умолчанию rfd у Альфы; у центового Робо пусто)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    global TERMINAL, SUFFIX
    if a.terminal:
        TERMINAL = a.terminal
    if a.suffix is not None:
        # "none" / "-" mean an empty suffix: a detached .cmd wrapper drops an
        # empty argument, so "" never arrives (07.09, the cent account)
        SUFFIX = "" if a.suffix.lower() in ("none", "-", "''", '""') else a.suffix
    data = sample(a.minutes, a.period)
    if data is None:
        return 1
    return report(data, a.out, a.out[:-4] + ".json")


if __name__ == "__main__":
    raise SystemExit(main())
