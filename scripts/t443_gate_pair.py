# -*- coding: utf-8 -*-
"""T-443 п.3: DO THE TWO MONEY RULES INSIDE A RUN CHANGE THE TRADES - A PAIR OF ARMS AT A FLOOR-SIZED DEPOSIT.

The source answer of 29.09 (core-digger, T-443 source_0929): no champion switches on a knob that reads the balance,
but the FREE-MARGIN GATE reads it with no knob at all, and in the interleaved driver it sees the balance AFTER the
confiscation of the sweep (tick_core.py:4082-4104, :1853-1875). So the ledger mode can change trades exactly where
the gate binds: near a margin level of 100%. The cheapest decisive test the reader named: one champion at a deposit
the size of its floor, interleaved, with the sweep and without it, counting trades and the gate's own refusals
(gate_denials, counted by T-309's instrumentation - no second copy of it here).

Both arms: the champion's config with the plank's spread pad, the plank window, leverage 500, swap and commission,
zero delay, NO stop-out check (the run must go on to show what the gate did). Only use_ledger_sweep differs.

    python -X utf8 scripts/t443_gate_pair.py --self-test
    python -X utf8 scripts/t443_gate_pair.py --symbol NZDUSD --deposit 3700
"""
# table:ok - a pair of arms on one config, the lever and nothing else; trades are in the table
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

D_FROM, D_TO = "2022-06-01", "2026-07-15"
PAD = 0.3
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T443_gate_pair.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T443_gate_pair.json")


def kwargs_for(deposit: float, sweep: bool) -> dict:
    return {"use_interleaved": True, "use_ledger_sweep": bool(sweep), "check_stop_out": False,
            "truncate_at_stop_out": False, "enable_swap": True, "enable_commission": True, "enable_costs": False,
            "delay_min_ms": 0, "delay_max_ms": 0, "account_leverage": 500, "stop_out_level_percent": 50.0,
            "reference_deposit": float(deposit), "grace_period_days": 21, "direction": "both"}


def capture_engines(engines: list):
    """Keep every grid engine the run creates, to read its own gate_denials at the end. ONE wrapper on __init__ -
    T-309's instrumentation also wraps _step_tick and the driver's candidate (millions of calls), and a month of
    NZDUSD under it did not finish in ten minutes (29.09): the counters were the run."""
    from python_bridge.engine import tick_core
    cls = tick_core.TickGridEngine
    orig = cls.__init__

    def init(self, *a, **k):
        orig(self, *a, **k)
        engines.append(self)
    cls.__init__ = init
    return lambda: setattr(cls, "__init__", orig)


def one_arm(symbol: str, deposit: float, sweep: bool, d_from: str, d_to: str) -> dict:
    import t463_worst_case as W
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    os.environ["NEVOD_NO_SLICE_CACHE"] = "1"
    card, e = W.champion_card(symbol)
    cfg = dict(card.get("config") or {}, spread_pad_pips=PAD)
    engines = []
    undo = capture_engines(engines)
    t0 = time.time()
    try:
        res = run_one_trial(cfg, symbol.upper(), dt.datetime.strptime(d_from, "%Y-%m-%d"),
                            dt.datetime.strptime(d_to, "%Y-%m-%d"), **kwargs_for(deposit, sweep))
    finally:
        undo()
    den = {}
    for eng in engines:
        for k, v in (getattr(eng, "gate_denials", None) or {}).items():
            den[k] = den.get(k, 0) + int(v)
    m = (res or {}).get("metrics") or res or {}
    return {"sweep": bool(sweep), "deposit": float(deposit), "run_id": str(e.get("run_id"))[:8],
            "trades": m.get("trades"), "income_liq": m.get("net_profit_liquidation"), "income": m.get("net_profit"),
            "denials": den, "denials_total": sum(den.values()), "seconds": round(time.time() - t0, 1),
            "window": [d_from, d_to]}


FARM_STUDY = "t443_gate_pair"
FARM_CATALOG = os.path.join(ROOT, "run_catalog", "T443_GATE_PAIR_%s")


def farm_flags(deposit: float, sweep: bool) -> list:
    """The plank's worker flags minus the stop-out check (the run must go on), the deposit named, the sweep or not."""
    fl = ["--interleaved", "--enable-swap", "--enable-commission", "--delay-min-ms", "0", "--delay-max-ms", "0",
          "--account-leverage", "500", "--stop-out-level-percent", "50",
          "--reference-deposit", "%g" % float(deposit), "--grace-period-days", "21"]
    return fl + (["--use-ledger-sweep"] if sweep else [])


def farm_pair(symbol: str, deposit: float, d_from: str, d_to: str, dispatch=None, cat: str = None) -> dict:
    """Both arms on the farm, one dispatch per arm (they differ in a worker FLAG). The farm worker does not keep
    gate_denials; the verdict of accept item 3 is the trade count - equal to the unit means one rule inside the run."""
    import t463_worst_case as W
    from python_bridge.fleet_policy import mem_per_worker_for
    from python_bridge.study import dispatch_configs
    dispatch = dispatch or dispatch_configs
    card, e = W.champion_card(symbol)
    cfg = dict(card.get("config") or {}, spread_pad_pips=PAD)
    cat = cat or FARM_CATALOG % symbol.upper()
    os.makedirs(cat, exist_ok=True)
    out = {}
    for sweep in (True, False):
        arm = "sweep" if sweep else "none"
        res, fail = dispatch(FARM_STUDY, {arm: cfg}, symbol.upper(), d_from, d_to, farm_flags(deposit, sweep), cat,
                             mem_per_worker_mb=mem_per_worker_for(symbol.upper(), d_from, d_to),
                             remote_max_workers=2, local_per_worker_gb=3.0, job_timeout=10800,
                             allow_local_fallback=False)
        out[arm] = {"res": res, "fail": fail}
    return {"catalog": cat, "run_id": str(e.get("run_id"))[:8], "arms": out}


def farm_rows(cat: str) -> list:
    """The two cards back from the catalog: trades and money of each arm, by the flag each card ran with."""
    from python_bridge.catalog import cardfile
    rows = []
    for p in cardfile.card_paths(cat):
        if p.endswith(".cert.json"):
            continue
        c = cardfile.read_json(p)
        # a STUDY card keeps its flags on top and its money in payload.metrics (29.09: the first render read
        # test_runs, found nothing and fell on a None) - a champion card keeps both in test_runs[0]
        tr = (c.get("test_runs") or [{}])[0] or {}
        m = ((c.get("payload") or {}).get("metrics") or {}) or tr
        fl = c.get("worker_flags") or tr.get("worker_flags") or []
        dep = float(fl[fl.index("--reference-deposit") + 1]) if "--reference-deposit" in fl else None
        cyc = (c.get("payload") or {}).get("cycles") or tr.get("cycles") or []
        rows.append({"sweep": "--use-ledger-sweep" in fl, "deposit": dep, "trades": m.get("trades"),
                     "income_liq": m.get("net_profit_liquidation"), "income": m.get("net_profit"),
                     "denials": {}, "denials_total": 0, "window": list(c.get("window") or ["", ""]), "path": p,
                     # (open time, profit, close time) of every cycle: equal COUNTS hide a shifted opening (T-443, 29.09 evening)
                     "cycles": [(x.get("open_time"), round(float(x.get("profit") or 0.0), 6), x.get("close_time")) for x in cyc]})
    return sorted(rows, key=lambda r: not r["sweep"])


def cycle_diff(a: dict, b: dict) -> dict:
    """Index-aligned comparison of two arms' cycles: how many differ, the first one, the profit those cycles made in each arm.
    Equal trade COUNTS are not one trading: on 29.09 the NZDUSD pair showed 623 = 623 while 7 cycles of 625 opened at other times."""
    ca, cb = a.get("cycles") or [], b.get("cycles") or []
    n = min(len(ca), len(cb))
    idx = [i for i in range(n) if tuple(ca[i]) != tuple(cb[i])]
    return {"n_diff": len(idx) + abs(len(ca) - len(cb)), "first": idx[0] if idx else None,
            "first_open": (ca[idx[0]][0], cb[idx[0]][0]) if idx else None,
            "profit_a": sum(ca[i][1] for i in idx), "profit_b": sum(cb[i][1] for i in idx)}


def verdict(a: dict, b: dict, farm: bool = False) -> str:
    same = a.get("trades") == b.get("trades")
    if farm:
        # the farm worker keeps no gate_denials: a zero there is "not recorded", never "no refusal"
        if same:
            d = cycle_diff(a, b)
            if d["n_diff"]:
                return ("СДЕЛКИ СОВПАЛИ (%s), НО %d ЦИКЛОВ РАСХОДЯТСЯ (первый - номер %s, открытие %s против %s; прибыль этих циклов %.2f против %.2f): "
                        "торговля не одна; отказы ворот ферма не сохраняет" % (
                            a.get("trades"), d["n_diff"], d["first"], d["first_open"][0] if d["first_open"] else "-",
                            d["first_open"][1] if d["first_open"] else "-", d["profit_a"], d["profit_b"]))
            return "ОДНО ПРАВИЛО ПО СДЕЛКАМ И ЦИКЛАМ: сделки и циклы совпали до единицы (%s); отказы ворот ферма не сохраняет" % a.get("trades")
        return "ДВА ПРАВИЛА: сделок %s против %s - режим учёта меняет торговлю" % (a.get("trades"), b.get("trades"))
    if same and not a["denials_total"] and not b["denials_total"]:
        return "ОДНО ПРАВИЛО: сделки совпали до единицы, ворота не отказали ни разу ни в одной руке"
    if same:
        return "СДЕЛКИ СОВПАЛИ, но ворота отказывали (%d против %d) - отказы не изменили торговли на этом окне" % (
            a["denials_total"], b["denials_total"])
    return "ДВА ПРАВИЛА: сделок %s против %s, отказов ворот %d против %d - режим учёта меняет торговлю" % (
        a.get("trades"), b.get("trades"), a["denials_total"], b["denials_total"])


def render(arms: list, symbol: str, farm: bool = False) -> str:
    import provenance
    L = ["T-443 П.3: ДВА ПРАВИЛА ДЕНЕГ ВНУТРИ ПРОГОНА - ПАРА РУК ПРИ ДЕПОЗИТЕ РАЗМЕРА ПОЛА",
         provenance.stamp(profile="чередующийся драйвер, конфиг чемпиона + spread_pad_pips 0.3, плечо 500, без стоп-аута",
                          units={"рук": len(arms)}, window="%s..%s" % tuple(arms[0]["window"]),
                          source="run_one_trial(use_interleaved=True), собственный счётчик движка gate_denials"),
         "", "Руки различаются ТОЛЬКО use_ledger_sweep. Ворота свободной маржи в чередующемся драйвере видят баланс",
         "после конфискации; без неё баланс копит прибыль, и эквити в просадке выше.", ""]
    L.append("  %-8s %9s %8s %12s %12s %9s   %s" % ("символ", "депозит", "сделок", "доход ликв.", "доход закр.",
                                                 "отказов", "конфискация"))
    for x in arms:
        L.append("  %-8s %9.0f %8s %12.0f %12.0f %9s   %s" % (
            symbol, x["deposit"], x["trades"], x["income_liq"] or 0.0, x["income"] or 0.0,
            "н/д" if farm else x["denials_total"], "да" if x["sweep"] else "нет"))
    L += ["", "ВЕРДИКТ: " + verdict(arms[0], arms[1], farm=farm),
          "отказы по видам: %s" % ("не сохранены (ферма)" if farm else "; ".join(
              "%s: %s" % ("конфискация" if x["sweep"] else "без", x["denials"]) for x in arms))]
    return "\n".join(L) + "\n"


def self_test() -> int:
    kw = kwargs_for(3700.0, True)
    assert kw["use_interleaved"] and kw["use_ledger_sweep"] and not kw["check_stop_out"]
    assert kwargs_for(3700.0, False)["use_ledger_sweep"] is False
    a = {"trades": 10, "denials_total": 0}
    assert verdict(a, dict(a)).startswith("ОДНО ПРАВИЛО")
    assert verdict(a, {"trades": 10, "denials_total": 3}).startswith("СДЕЛКИ СОВПАЛИ")
    assert verdict(a, {"trades": 9, "denials_total": 3}).startswith("ДВА ПРАВИЛА")
    # on the farm a zero count of refusals is "not recorded" and the verdict must not claim "no refusal"
    assert verdict(a, dict(a), farm=True).startswith("ОДНО ПРАВИЛО ПО СДЕЛКАМ") and "не сохраняет" in \
        verdict(a, dict(a), farm=True)
    # equal COUNTS with a shifted cycle are NOT one trading (NZDUSD, 29.09: 623 = 623, 7 cycles of 625 differ)
    ca = [("t1", 1.0, "c1"), ("t2", 2.0, "c2"), ("t3", 3.0, "c3")]
    cb = [("t1", 1.0, "c1"), ("t2x", 2.5, "c2"), ("t3", 3.0, "c3")]
    x, y = {"trades": 3, "cycles": ca}, {"trades": 3, "cycles": cb}
    d = cycle_diff(x, y)
    assert d["n_diff"] == 1 and d["first"] == 1 and d["first_open"] == ("t2", "t2x") and d["profit_a"] == 2.0 and d["profit_b"] == 2.5, d
    assert cycle_diff(x, dict(x))["n_diff"] == 0 and cycle_diff(x, {"cycles": ca[:2]})["n_diff"] == 1
    vf = verdict(x, y, farm=True)
    assert vf.startswith("СДЕЛКИ СОВПАЛИ (3), НО 1 ЦИКЛОВ РАСХОДЯТСЯ") and "торговля не одна" in vf, vf
    assert verdict(x, dict(x), farm=True).startswith("ОДНО ПРАВИЛО ПО СДЕЛКАМ И ЦИКЛАМ")
    txt = render([dict(x, sweep=True, deposit=1.0, income_liq=1.0, income=1.0, denials={}, denials_total=0, window=["a", "b"]),
                  dict(y, sweep=False, deposit=1.0, income_liq=1.0, income=1.0, denials={}, denials_total=0, window=["a", "b"])],
                 "XXX", farm=True)
    assert "н/д" in txt and "не сохранены (ферма)" in txt and "  0   да" not in txt, txt
    # the farm arms differ in the sweep flag and in nothing else; no stop-out check, the deposit named
    fs, fn = farm_flags(3700.0, True), farm_flags(3700.0, False)
    assert set(fs) - set(fn) == {"--use-ledger-sweep"} and "--check-stop-out" not in fs and "3700" in fs, (fs, fn)
    calls = []

    def fake(study, cfgs, sym, d0, d1, flags, cat, **kw):
        calls.append((list(cfgs), "--use-ledger-sweep" in flags))
        return {list(cfgs)[0]: "ok"}, {}
    import t463_worst_case as W
    real = W.champion_card
    W.champion_card = lambda s: ({"config": {"lots_base_buy": 0.01}}, {"run_id": "abcdef12"})
    try:
        import tempfile
        info = farm_pair("NZDUSD", 3700.0, "2022-06-01", "2022-07-01", dispatch=fake,
                         cat=tempfile.mkdtemp(prefix="t443_"))
    finally:
        W.champion_card = real
    assert calls == [(["sweep"], True), (["none"], False)] and info["run_id"] == "abcdef12", calls
    print("t443_gate_pair self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--symbol", default="NZDUSD")
    ap.add_argument("--deposit", type=float, default=3700.0)
    ap.add_argument("--from", dest="d_from", default=D_FROM)
    ap.add_argument("--to", dest="d_to", default=D_TO)
    ap.add_argument("--out", default="")
    ap.add_argument("--farm", action="store_true", help="both arms on the farm (the local disk is shared tonight)")
    ap.add_argument("--render-only", action="store_true", help="the report from the farm catalog, no new runs")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.farm or a.render_only:
        cat = FARM_CATALOG % a.symbol.upper()
        info = farm_pair(a.symbol, a.deposit, a.d_from, a.d_to) if not a.render_only else {"catalog": cat, "arms": {}}
        arms = farm_rows(info["catalog"])
        if len(arms) != 2:
            raise SystemExit("[T-443] из фермы вернулось карточек %d, нужно 2: %s" % (len(arms), info["arms"]))
        for x in arms:
            # the card's OWN window wins (cloud review 29.09: --render-only stamped the command line's default window over it);
            # the command line only fills a card that recorded none
            if not any(x.get("window") or []):
                x["window"] = [a.d_from, a.d_to]
        text = render(arms, a.symbol, farm=True) + "(ферма: счётчик отказов ворот воркер не сохраняет - вердикт по числу сделок и по циклам)\n"
        io.open(OUT_TXT.replace(".txt", a.out + ".txt"), "w", encoding="utf-8").write(text)
        io.open(OUT_JSON.replace(".json", a.out + ".json"), "w", encoding="utf-8").write(
            json.dumps(arms, ensure_ascii=False, indent=1, default=str))
        print(text)
        return 0
    arms = [one_arm(a.symbol, a.deposit, s, a.d_from, a.d_to) for s in (True, False)]
    text = render(arms, a.symbol)
    io.open(OUT_TXT.replace(".txt", a.out + ".txt"), "w", encoding="utf-8").write(text)
    io.open(OUT_JSON.replace(".json", a.out + ".json"), "w", encoding="utf-8").write(
        json.dumps(arms, ensure_ascii=False, indent=1, default=str))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
