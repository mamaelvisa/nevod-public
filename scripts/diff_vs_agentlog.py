# -*- coding: utf-8 -*-
"""Align python's baskets against the real tester's deals and find the FIRST
diverged link (T82 follow-up hunt, 2026-08-14).

WHY THIS EXISTS. On XAUUSD 2023-04..2023-07 the two engines trade the SAME
THING - python opens 4 890 knees, the tester 4 912 round trips, 0.45% apart,
with matching month-by-month shape - and disagree about the MONEY: python
realizes +6 275 where the tester's balance ends -1 068. An aggregate that
size over 4 890 positions is ~0.5 USD each, i.e. a per-fill effect, not a
strategy difference. Aggregates cannot name it; the first diverged link can.

READING THE AGENT LOG CORRECTLY IS PART OF THE TOOL. MT5 rotates its journal
at midnight, so a pass that straddles it lands in TWO files and reading one
of them shows an EA that "never traded before 26 May" (it traded from 3
April - the first half was in yesterday's file). This walks every file in
the directory and cuts at the LAST `expert file added`.

    python -X utf8 scripts/diff_vs_agentlog.py --limit 25
"""
import argparse
import io
import json
import os
import re
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

AGENT_LOGS = r"<MT5_TESTER_HOME>\Tester\Agent-127.0.0.1-3000\logs"
DEAL = re.compile(
    r"(\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}:\d{2})\s+deal #(\d+) (buy|sell) "
    r"([\d.]+) (\S+) at ([\d.]+) done")


def tester_deals(logs_dir: str = AGENT_LOGS) -> list[dict]:
    """Every executed deal of the LAST pass, across the midnight rotation."""
    lines: list[str] = []
    for fn in sorted(os.listdir(logs_dir)):
        if not fn.endswith(".log"):
            continue
        with io.open(os.path.join(logs_dir, fn), encoding="utf-16",
                     errors="replace") as f:
            lines.extend(f.read().splitlines())
    starts = [i for i, l in enumerate(lines) if "expert file added" in l]
    if not starts:
        raise SystemExit("в логах агента не найдено начало прохода")
    out = []
    for l in lines[starts[-1]:]:
        m = DEAL.search(l)
        if not m:
            continue
        out.append({
            "time": datetime.strptime(m.group(1), "%Y.%m.%d %H:%M:%S"),
            "ticket": int(m.group(2)), "side": m.group(3),
            "lot": float(m.group(4)), "price": float(m.group(6)),
        })
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="питон против лога агента")
    ap.add_argument("--cycles", help="json со списком циклов питона "
                                     "(иначе считается на месте)")
    ap.add_argument("--limit", type=int, default=25)
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--from", dest="a", default="2023-04-01")
    ap.add_argument("--to", dest="b", default="2023-07-01")
    ap.add_argument("--run-id", default="73730c78")
    ap.add_argument("--catalog", default=os.path.join("run_catalog", "T42_XAUUSD_1M", "fold7_IS"))
    ap.add_argument("--deposit", type=float, default=1_000_000.0)
    args = ap.parse_args()

    deals = tester_deals()
    print(f"сделок тестера в последнем проходе: {len(deals)}")
    if deals:
        print(f"  первая {deals[0]['time']}  последняя {deals[-1]['time']}")

    if args.cycles:
        cycles = json.load(open(args.cycles, encoding="utf-8"))
    else:
        cat = os.path.join(ROOT, args.catalog)
        cfg = None
        for fn in os.listdir(cat):
            if args.run_id in fn and fn.endswith(".json"):
                cfg = json.load(open(os.path.join(cat, fn), encoding="utf-8"))["config"]
                break
        if cfg is None:
            raise SystemExit(f"конфиг {args.run_id} не найден в {cat}")
        cfg = dict(cfg)
        cfg["vol_candle_max_size"] = 0
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        res = run_one_trial(cfg, args.symbol,
                            datetime.fromisoformat(args.a), datetime.fromisoformat(args.b),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0, delay_max_ms=0,
                            account_leverage=500, use_interleaved=False,
                            reference_deposit=args.deposit)
        # BESIDE metrics, not inside
        cycles = res.get("cycles") or (res.get("metrics") or {}).get("cycles") or []

    cycles = sorted(cycles, key=lambda c: str(c.get("open_time")))
    print(f"корзин питона: {len(cycles)}, колен: "
          f"{sum(int(c.get('levels') or 0) for c in cycles)}")

    # First N python baskets against the tester's first deals: the OPEN of
    # basket 1 must be the tester's first deal, same side, same second.
    print(f"\n=== ПЕРВЫЕ {args.limit} КОРЗИН ПИТОНА против сделок тестера ===")
    print(f"{'#':>3} {'открытие питона':<21}{'колен':>6} {'закрытие питона':<21}"
          f"{'profit':>10}  |  {'сделка тестера':<21}{'сторона':>8}{'цена':>10}")
    di = 0
    for i, c in enumerate(cycles[:args.limit], 1):
        ot = str(c.get("open_time"))[:19].replace("T", " ")
        ct = str(c.get("close_time"))[:19].replace("T", " ")
        d = deals[di] if di < len(deals) else None
        dtxt = (f"{d['time']:%Y-%m-%d %H:%M:%S}" if d else "-")
        side = d["side"] if d else "-"
        px = f"{d['price']:.2f}" if d else "-"
        print(f"{i:>3} {ot:<21}{int(c.get('levels') or 0):>6} {ct:<21}"
              f"{float(c.get('profit') or 0):>10.2f}  |  {dtxt:<21}{side:>8}{px:>10}")
        di += int(c.get("levels") or 0) * 2      # open+close deals per knee
    return 0


if __name__ == "__main__":
    sys.exit(main())
