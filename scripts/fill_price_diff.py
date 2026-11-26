# -*- coding: utf-8 -*-
"""Fill-price diff: python's own fills against the tester's, basket by basket.

WHERE THIS SITS. The gross gap on XAUUSD 2023-04..2023-07 is 27.0 points per
round trip (3 186 USD over 118.15 one-way lots) against a spread of 4-6 and a
take-profit of 41-58 - so python takes about half a take-profit extra per
cycle. Costs are eliminated (python OVERcharges by 913) and the tape is
eliminated (tick counts identical, 699/699 quotes reproduced exactly). What
is left can only be answered by the prices themselves.

Neither side needed new engine code:
  * python already has NEVOD_BASKET_TRACE - every basket close with its close
    price and every order's open price;
  * the tester's stream is reconstructed by basket_diff.mt5_baskets().

MT5 SPLITS A PASS THAT STRADDLES MIDNIGHT across two journal files, so the
agent log is reassembled here before parsing - reading one half is how an EA
that traded from 3 April looked like it started on 26 May.

    python -X utf8 scripts/fill_price_diff.py
    python -X utf8 scripts/fill_price_diff.py --rows 40
"""
import argparse
import io
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

AGENT_LOGS = r"<MT5_TESTER_HOME>\Tester\Agent-127.0.0.1-3000\logs"
SCRATCH = os.path.join(ROOT, "scratch", "fill_price_diff")


def combined_agent_log() -> str:
    """One utf-16-le file holding the LAST pass, across the midnight split."""
    os.makedirs(SCRATCH, exist_ok=True)
    out = os.path.join(SCRATCH, "agent_combined.log")
    lines: list[str] = []
    for fn in sorted(os.listdir(AGENT_LOGS)):
        if fn.endswith(".log"):
            with io.open(os.path.join(AGENT_LOGS, fn), encoding="utf-16",
                         errors="replace") as f:
                lines.extend(f.read().splitlines())
    with io.open(out, "w", encoding="utf-16-le") as f:
        f.write("\n".join(lines) + "\n")
    return out


TRACE_CLOSE = re.compile(
    r"^CLOSE (BUY|SELL)\s+(\S+ \S+|\S+) reason=(\S+) at ([\d.]+) levels=(\d+) "
    r"pendings=(\d+) lots=([\d.]+) wavg=([\d.]+)")
TRACE_ORD = re.compile(r"^\s+ORD lvl=(\d+) lot=([\d.]+) open=([\d.]+)")


def py_baskets(trace_path: str) -> dict:
    """{'BUY': [...], 'SELL': [...]} from NEVOD_BASKET_TRACE."""
    out = {"BUY": [], "SELL": []}
    cur = None
    with io.open(trace_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = TRACE_CLOSE.match(line)
            if m:
                cur = {"side": m.group(1).strip(), "close_time": m.group(2),
                       "reason": m.group(3), "close_price": float(m.group(4)),
                       "levels": int(m.group(5)), "lots": float(m.group(7)),
                       "wavg": float(m.group(8)), "orders": []}
                out[cur["side"]].append(cur)
                continue
            o = TRACE_ORD.match(line)
            if o and cur is not None:
                cur["orders"].append({"lvl": int(o.group(1)), "lot": float(o.group(2)),
                                      "open": float(o.group(3))})
    return out


def run_python(symbol, a, b, deposit, run_id, catalog) -> str:
    """Run the calm window with the basket trace armed. Subprocess, because
    the trace path is read at MODULE IMPORT time in tick_core."""
    os.makedirs(SCRATCH, exist_ok=True)
    trace = os.path.join(SCRATCH, "py_baskets.trace")
    if os.path.exists(trace):
        os.remove(trace)
    driver = os.path.join(SCRATCH, "_run.py")
    with io.open(driver, "w", encoding="utf-8") as f:
        f.write(f'''import json, os, sys
from datetime import datetime
sys.path.insert(0, r"{ROOT}")
os.chdir(r"{ROOT}")
cat = r"{catalog}"
cfg = None
for fn in os.listdir(cat):
    if "{run_id}" in fn and fn.endswith(".json"):
        cfg = json.load(open(os.path.join(cat, fn), encoding="utf-8"))["config"]
        break
cfg = dict(cfg); cfg["vol_candle_max_size"] = 0
from python_bridge.loadtest.supervisor_worker import run_one_trial
r = run_one_trial(cfg, "{symbol}", datetime.fromisoformat("{a}"), datetime.fromisoformat("{b}"),
                  check_stop_out=True, truncate_at_stop_out=True, use_ledger_sweep=True,
                  enable_swap=True, enable_commission=True, delay_min_ms=0, delay_max_ms=0,
                  account_leverage=500, use_interleaved=False, reference_deposit={deposit})
m = r.get("metrics", r)
print("PY net", m.get("net_profit"), "liq", m.get("net_profit_liquidation"))
''')
    env = dict(os.environ, NEVOD_BASKET_TRACE=trace)
    r = subprocess.run([sys.executable, "-X", "utf8", "-u", driver],
                       env=env, capture_output=True, text=True, cwd=ROOT)
    print((r.stdout or "").strip()[-300:])
    if r.returncode != 0:
        print((r.stderr or "")[-1500:])
        raise SystemExit("питоновский прогон упал")
    return trace


def main() -> int:
    ap = argparse.ArgumentParser(description="сверка цен фиксации py против тестера")
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--from", dest="a", default="2023-04-01")
    ap.add_argument("--to", dest="b", default="2023-07-01")
    ap.add_argument("--deposit", type=float, default=1_000_000.0)
    ap.add_argument("--run-id", default="73730c78")
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog", "T42_XAUUSD_1M", "fold7_IS"))
    ap.add_argument("--mt5-profit", type=float, default=-1068.2)
    ap.add_argument("--rows", type=int, default=25)
    ap.add_argument("--reuse-trace", action="store_true")
    a = ap.parse_args()

    from basket_diff import mt5_baskets                       # noqa: E402

    log = combined_agent_log()
    print(f"лог прохода собран: {log}")
    mb = mt5_baskets(log, a.symbol, a.mt5_profit)
    for s in ("BUY", "SELL"):
        print(f"  тестер {s}: {len(mb.get(s, []))} корзин")

    trace = os.path.join(SCRATCH, "py_baskets.trace")
    if not (a.reuse_trace and os.path.exists(trace)):
        trace = run_python(a.symbol, a.a, a.b, a.deposit, a.run_id, a.catalog)
    pb = py_baskets(trace)
    for s in ("BUY", "SELL"):
        print(f"  питон  {s}: {len(pb.get(s, []))} корзин")

    point = 0.01 if a.symbol.startswith("XAU") else 0.0001
    for side in ("BUY", "SELL"):
        m_list = sorted(mb.get(side, []), key=lambda x: str(x.get("open_time")))
        p_list = pb.get(side, [])
        n = min(len(m_list), len(p_list), a.rows)
        if not n:
            continue
        print(f"\n=== {side}: первые {n} корзин, ЦЕНЫ ===")
        print(f"{'#':>3} {'закрытие тестера':<20}{'вход':>10}{'выход':>10}  |  "
              f"{'закрытие питона':<20}{'вход(1)':>10}{'выход':>10}  |  "
              f"{'Δвход':>8}{'Δвыход':>8}")
        dins, douts = [], []
        for i in range(n):
            mm, pp = m_list[i], p_list[i]
            m_in = float(mm.get("first_price") or 0)
            m_out = float(mm.get("last_price") or 0)
            p_in = pp["orders"][0]["open"] if pp["orders"] else 0.0
            p_out = pp["close_price"]
            din = (p_in - m_in) / point
            dout = (p_out - m_out) / point
            dins.append(din); douts.append(dout)
            print(f"{i+1:>3} {str(mm.get('close_time'))[:19]:<20}{m_in:>10.2f}{m_out:>10.2f}  |  "
                  f"{str(pp['close_time'])[:19]:<20}{p_in:>10.2f}{p_out:>10.2f}  |  "
                  f"{din:>8.0f}{dout:>8.0f}")
        if dins:
            dins.sort(); douts.sort()
            print(f"  медиана Δвход {dins[len(dins)//2]:+.0f} п,  "
                  f"Δвыход {douts[len(douts)//2]:+.0f} п")
    return 0


if __name__ == "__main__":
    sys.exit(main())
