# -*- coding: utf-8 -*-
"""T-479: КАП ЛОТА КАК РЫЧАГ ПОЛА - парный замер показателя переноса alpha (первый опыт T-360, п.5).

ЗАЧЕМ. T-360 (FINDINGS T-360.1): всё, что резало время удержания, проиграло, и действовать можно только
ЛОТОМ. Кап лота (max_lot_base_<сторона> - КОЭФФИЦИЕНТ при lots_base, движок режет lot = min(lot, кап x
базовый лот)) связывает 52.6-66.0% лестницы. Модель отчёта T360_lever_lot при капе x0.5: пол -32.6%,
доход от -13.3% до +12.8% - знак дохода решает одно неизмеренное число, alpha: перенос корзины растёт
как (лот) в степени (1 - alpha), потому что с меньшим лотом корзина живёт дольше. alpha > 1 - урезанный
лот платит свопа БОЛЬШЕ, семейство закрыто; alpha < 1 - открыто.

ПОЧЕМУ ДВЕ РУКИ МЕРЯТ ALPHA НАЧИСТО. Лот не входит в условие доливки (T360_lever_lot: предикат доливки
не несёт ни одного лотового условия), поэтому у руки и контроля колена наливаются в те же секунды по тем
же ценам, пока корзина не закроется: меньший глубокий лот сдвигает безубыток, цель выхода отодвигается,
и корзина живёт дольше. Сопоставляются корзины с тем же моментом открытия (1 с), обе закрытые, глубже
колена, где кап начинает связывать; по каждой паре alpha = log(T'/T) / log(R'/R), где T - время жизни, R -
нужный откат от цены последнего колена до цели выхода (безубыток лестницы движка плюс ярусный тейк).

РУКИ: контроль - карточка control кампании T-351 (тот же рецепт t351_partial_sweep, пад книги robo, та же
база; повторно не считается), рука lotcap_x05 - max_lot_base обеих сторон x0.5, в тот же каталог.
УБИЙЦА, НАЗВАННЫЙ ДО ПРОГОНА (T360_lever_lot): с меньшим капом корзина живёт дольше и уходит ГЛУБЖЕ;
если у руки выросла максимальная глубина, экономия пола поддельная - это печатается рядом с вердиктом.

    python -X utf8 scripts/t479_lot_cap.py --self-test
    python -X utf8 scripts/t479_lot_cap.py --plan
    python -X utf8 scripts/t479_lot_cap.py --mini       # AUDCAD
    python -X utf8 scripts/t479_lot_cap.py --run
    python -X utf8 scripts/t479_lot_cap.py --report
"""
# rank:ok - одна рука на ногу, ничего не выбирается
# pad:ok - база берётся t351_partial_sweep.base_config, который кладёт пад книги robo явно (T-335); контроль - карточка T-351
import argparse
import io
import math
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
C = 0.5
ARM = "lotcap_x05"
STUDY = "t479_lot_cap"
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T479_lot_cap.txt")


def set_cap(c: float) -> None:
    """The band of the rule (x0.75 / x0.5 / x0.25, accept item 3): the coefficient, the arm name and the report
    move together, and the x0.5 names stay as they were. arm_cfg is always called WITH the coefficient - its
    default is bound at definition time and would silently keep x0.5."""
    global C, ARM, OUT_TXT
    C = float(c)
    tag = ("%g" % C).replace("0.", "0")
    ARM = "lotcap_x" + tag
    OUT_TXT = os.path.join(ROOT, "docs", "reports", "T479_lot_cap.txt" if C == 0.5 else "T479_lot_cap_x%s.txt" % tag)


def arm_cfg(base: dict, c: float = C) -> dict:
    a = dict(base)
    for side in ("buy", "sell"):
        k = "max_lot_base_%s" % side
        if a.get(k):
            a[k] = round(float(a[k]) * c, 4)
    return a


def ladder(cfg: dict, side: str, symbol: str, n: int) -> tuple:
    """(distances in pips from knee 1, lots) of the engine's static ladder (cut_ladder.static_ladder)."""
    import cut_ladder as CL
    from python_bridge import tick_cache
    from python_bridge.config import SupervisorConfig
    rows, _u = CL.static_ladder(SupervisorConfig(symbol=symbol, **{k: v for k, v in cfg.items() if k != "symbol"}),
                                side, symbol, n)
    pip = float(tick_cache.load_pip_size(symbol))
    return [r["dist_from_first"] / pip for r in rows], [r["lot"] for r in rows]


def retrace(dist: list, lots: list, n: int, tp_pips: float) -> float:
    """Pips the price must come back from knee n to the basket's exit: knee n's distance minus the lot-weighted
    entry (the breakeven) plus the take - the same for both sides, distances are counted against the basket."""
    d, l = dist[:n], lots[:n]
    be = sum(x * w for x, w in zip(d, l)) / sum(l)
    return d[-1] - be + tp_pips


def bind_knee(base: dict, arm: dict, side: str, symbol: str, n_max: int = 15) -> int:
    """First knee whose lot differs between the arms (where the cap starts to bind); 0 = never within n_max."""
    _d0, l0 = ladder(base, side, symbol, n_max)
    _d1, l1 = ladder(arm, side, symbol, n_max)
    for i, (a, b) in enumerate(zip(l0, l1)):
        if abs(a - b) > 1e-12:
            return i + 1
    return 0


def _ep(s):
    import datetime as dt
    try:
        return dt.datetime.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S").timestamp()
    except (TypeError, ValueError):
        return None


def alphas(ctl_cycles: list, arm_cycles: list, r_ctl, r_arm, kbind: dict) -> list:
    """alpha per matched pair: same side, open time within 1 s, both closed, both deeper than the binding knee.
    r_ctl/r_arm: callables (side, n) -> retrace in pips."""
    idx = {}
    for c in ctl_cycles:
        t = _ep(c.get("open_time"))
        if t is not None and c.get("closed"):
            idx[(int(c.get("direction") or 0), int(round(t)))] = c
    out = []
    for c in arm_cycles:
        t = _ep(c.get("open_time"))
        if t is None or not c.get("closed"):
            continue
        d = int(c.get("direction") or 0)
        b = idx.get((d, int(round(t)))) or idx.get((d, int(round(t)) - 1)) or idx.get((d, int(round(t)) + 1))
        if b is None:
            continue
        side = "buy" if d == 1 else "sell"
        n0, n1 = int(b.get("levels") or 0), int(c.get("levels") or 0)
        kb = kbind.get(side) or 0
        if not kb or min(n0, n1) < kb:
            continue
        T0, T1 = float(b.get("lifetime_hours") or 0), float(c.get("lifetime_hours") or 0)
        R0, R1 = r_ctl(side, n0), r_arm(side, n1)
        if T0 > 0 and T1 > 0 and R0 > 0 and R1 > 0 and abs(math.log(R1 / R0)) > 1e-6:
            out.append({"side": side, "n0": n0, "n1": n1, "alpha": math.log(T1 / T0) / math.log(R1 / R0),
                        "T0": T0, "T1": T1, "R0": R0, "R1": R1})
    return out


def run(symbols, mini: bool = False, local: bool = False) -> int:
    """local=True (28.09 12:50): the farm queue orders by job cost, and the four remaining legs sat behind 128
    four-year GBPJPY jobs of T-366 for two hours without one admission. One local worker at a time computes
    the same worker code into the same catalog; the farm reproduces local cards to the cent (T-465)."""
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    import farm_cache_warm as FW
    import t351_partial_sweep as P
    rc = 0
    for sym in symbols:
        base = P.base_config(sym)
        jobs = {"control": base, ARM: arm_cfg(base, C)}
        EM.check_or_die(base, jobs[ARM], ["max_lot_base_*"], mode="refuse", task="T-479", catalog=P.catalog(sym),
                        legs=[sym], legs_measure="пул T-351, одна нога на вызов",
                        recipe={"window": "%s..%s" % (P.DATE_FROM, P.DATE_TO), "deposit": P.DEPOSIT,
                                "profile": "robo", "objective": "кап лота x0.5: пол, доход, alpha переноса"})
        if not local:
            ok, lines = FW.warm(sym, P.DATE_FROM, P.DATE_TO)
            for line in lines:
                print("[прогрев] %s" % line, flush=True)
        res, fail = dispatch_configs(
            STUDY, jobs, sym, P.DATE_FROM, P.DATE_TO, P.flags(), P.catalog(sym),
            mem_per_worker_mb=mem_per_worker_for(sym, P.DATE_FROM, P.DATE_TO),
            local_per_worker_gb=10.0 if local else 3.0, local_cap=1 if local else 0, job_timeout=14400,
            allow_local_fallback=local, remote_max_workers=10, remote=not local)
        rc = rc or study_exit(STUDY, res, fail)
    return rc


def report(symbols) -> str:
    from edge_columns import card_cycles
    from verdict_table import render
    import provenance
    import t351_partial_sweep as P
    import t354_short_ladder as S
    import t379_resolution_sweep as T379
    L = ["T-479: КАП ЛОТА x%.2f КАК РЫЧАГ ПОЛА - ПАРНО ПРОТИВ КОНТРОЛЯ T-351 И ЗАМЕР ALPHA ПЕРЕНОСА" % C,
         provenance.stamp(profile="рецепт T-351 (t351_partial_sweep.flags), пад книги robo",
                          units={"ног": len(symbols), "кап": "x%.2f" % C, "депозит": P.DEPOSIT},
                          window="%s..%s" % (P.DATE_FROM, P.DATE_TO),
                          source="run_catalog/T351_PARTIAL_<SYM>: control и " + ARM), ""]
    summary = []
    for sym in symbols:
        rows = {n: (m, c) for n, m, c in P._rows(P.catalog(sym))}
        if "control" not in rows or ARM not in rows:
            L.append("%s: карточек control/%s нет" % (sym, ARM))
            continue
        base = P.base_config(sym)
        arm = arm_cfg(base, C)
        pair = [("control", rows["control"][0], rows["control"][1]), (ARM, rows[ARM][0], rows[ARM][1])]
        L.append("=" * 100)
        L.append(render([(n, m, card_cycles(c)) for n, m, c in pair], P.DATE_TO, P.DEPOSIT,
                        title="%s: кап лота x%.2f против контроля (пол движка = пол конфискации)" % (sym, C),
                        cards=[c for _n, _m, c in pair]))
        text, res = S.piggy_table(sym, [(n, c) for n, _m, c in pair])
        L.append(text)
        cyc0 = (rows["control"][1].get("payload") or {}).get("cycles") or []
        cyc1 = (rows[ARM][1].get("payload") or {}).get("cycles") or []
        kb = {side: bind_knee(base, arm, side, sym) for side in ("buy", "sell")}
        reach = {}
        for side in ("buy", "sell"):
            d = 1 if side == "buy" else -1
            deep0 = max((int(c.get("levels") or 0) for c in cyc0 if c.get("direction") == d), default=0)
            deep1 = max((int(c.get("levels") or 0) for c in cyc1 if c.get("direction") == d), default=0)
            n_b = sum(1 for c in cyc0 if c.get("direction") == d)
            n_k = sum(1 for c in cyc0 if c.get("direction") == d and kb[side] and int(c.get("levels") or 0) >= kb[side])
            reach[side] = (deep0, deep1, n_k, n_b)
            L.append("  %s %-4s: кап связывает с колена %s; корзин контроля до него дошло %d из %d (%.2f%%); "
                     "глубина max %d -> %d%s" % (sym, side, kb[side] or "-", n_k, n_b, 100.0 * n_k / max(1, n_b),
                                                  deep0, deep1, "  УБИЙЦА: рука ушла глубже" if deep1 > deep0 else ""))
        cache = {}

        def rfun(cfg, tag):
            def f(side, n):
                key = (tag, side)
                if key not in cache:
                    cache[key] = ladder(cfg, side, sym, 30)
                dist, lots = cache[key]
                n = max(1, min(n, len(dist)))
                return retrace(dist, lots, n, float(T379.tp_target(cfg, side, n)))
            return f
        al = alphas(cyc0, cyc1, rfun(base, "c"), rfun(arm, "a"), kb)
        by = {s: [a["alpha"] for a in al if a["side"] == s] for s in ("buy", "sell")}
        for s in ("buy", "sell"):
            v = by[s]
            L.append("  alpha %s %-4s: пар %d, медиана %s, межквартиль %s" % (
                sym, s, len(v), ("%.2f" % st.median(v)) if v else "-",
                ("%.2f..%.2f" % (sorted(v)[len(v) // 4], sorted(v)[(3 * len(v)) // 4])) if len(v) >= 4 else "-"))
        allv = [a["alpha"] for a in al]
        c0, c1 = res["control"]["whole"], res[ARM]["whole"]
        summary.append((sym, c0, c1, allv, reach))
        L.append("")
    if summary:
        L.append("СВОДКА ПО НОГАМ (копилка, окно целиком): доход и капитал порознь, alpha - медиана по всем парам ноги")
        L.append("  %-7s %10s %10s %9s %10s %10s %9s %9s %8s" % ("нога", "доход к", "доход р", "d доход", "кап. к", "кап. р",
                                                            "d кап.", "alpha", "пар"))
        big = 0
        for sym, c0, c1, allv, _r in summary:
            a = st.median(allv) if allv else None
            big += 1 if (a is not None and a > 1.0) else 0
            L.append("  %-7s %10.0f %10.0f %+8.1f%% %10.0f %10.0f %+8.1f%% %9s %8d" % (
                sym, c0["income"], c1["income"], 100.0 * (c1["income"] - c0["income"]) / abs(c0["income"] or 1),
                c0["capital"], c1["capital"], 100.0 * (c1["capital"] - c0["capital"]) / (c0["capital"] or 1),
                "-" if a is None else "%.2f" % a, len(allv)))
        # LEG OR LAW (T-391): one number per leg - the change of the piggy income/capital against the control
        import leg_or_law as LL
        eff = {sym: 100.0 * (c1["ipc"] - c0["ipc"]) / abs(c0["ipc"]) for sym, c0, c1, _a, _r in summary if c0["ipc"]}
        if eff:
            L.append("")
            L.append("НОГА ИЛИ ЗАКОН (T-391): эффект - изменение доход/капитал копилки против контроля в %, крупный от 5%")
            L.append(LL.render([LL.judge(eff, material=5.0, name="кап лота x%.2f" % C)]))
        L.append("")
        L.append("ПРАВИЛО, ЗАПИСАННОЕ ДО ПРОГОНА (T360_lever_lot): alpha больше 1 на 4 ногах из 5 закрывает лотовое семейство;"
                 " иначе - полоса x0.75/0.5/0.25, 20 заданий. Ног с alpha больше 1: %d из %d." % (big, len(summary)))
    return "\n".join(L) + "\n"


def self_test() -> int:
    base = {"max_lot_base_buy": 8.72, "max_lot_base_sell": 12.65, "lots_base_buy": 0.01}
    a = arm_cfg(base)
    assert a["max_lot_base_buy"] == 4.36 and a["max_lot_base_sell"] == 6.325 and a["lots_base_buy"] == 0.01
    # retrace: three knees 0/10/20 pips, lots 1/1/2 -> breakeven 12.5 below knee 1; from knee 3 back 7.5 + tp 5
    assert abs(retrace([0.0, 10.0, 20.0], [1.0, 1.0, 2.0], 3, 5.0) - 12.5) < 1e-9
    # a SMALLER deep lot moves the breakeven less toward the price: the retrace GROWS
    assert retrace([0.0, 10.0, 20.0], [1.0, 1.0, 1.0], 3, 5.0) > retrace([0.0, 10.0, 20.0], [1.0, 1.0, 2.0], 3, 5.0)
    # alpha on one matched pair: lifetime x2 while the retrace grows x1.25 -> alpha = log 2 / log 1.25
    ctl = [{"direction": 1, "open_time": "2024-01-02T10:00:00", "closed": True, "levels": 9, "lifetime_hours": 10.0},
           {"direction": 1, "open_time": "2024-01-03T10:00:00", "closed": True, "levels": 2, "lifetime_hours": 1.0}]
    arm = [{"direction": 1, "open_time": "2024-01-02T10:00:00.4", "closed": True, "levels": 9, "lifetime_hours": 20.0},
           {"direction": 1, "open_time": "2024-01-03T10:00:00", "closed": True, "levels": 2, "lifetime_hours": 1.0}]
    al = alphas(ctl, arm, lambda s, n: 100.0, lambda s, n: 125.0, {"buy": 5, "sell": 5})
    assert len(al) == 1 and abs(al[0]["alpha"] - math.log(2) / math.log(1.25)) < 1e-9, al
    print("t479_lot_cap self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--local", action="store_true", help="one local worker instead of the farm queue")
    ap.add_argument("--cap", type=float, default=0.5, help="the band of the rule: 0.75, 0.5 or 0.25")
    ap.add_argument("--legs", nargs="*", help="a subset of LEGS")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    set_cap(a.cap)
    if a.legs and a.run:
        return run(tuple(s for s in LEGS if s in set(a.legs)), local=a.local)
    if a.plan:
        import t351_partial_sweep as P
        for sym in LEGS:
            base = P.base_config(sym)
            arm = arm_cfg(base, C)
            print("%s: кап buy %s -> %s, sell %s -> %s; связывает с колена buy %s, sell %s" % (
                sym, base.get("max_lot_base_buy"), arm.get("max_lot_base_buy"), base.get("max_lot_base_sell"),
                arm.get("max_lot_base_sell"), bind_knee(base, arm, "buy", sym) or "-",
                bind_knee(base, arm, "sell", sym) or "-"))
        return 0
    if a.mini:
        return run(("AUDCAD",), mini=True)
    if a.run:
        return run(LEGS)
    text = report(LEGS)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
