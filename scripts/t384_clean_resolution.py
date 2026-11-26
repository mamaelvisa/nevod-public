# -*- coding: utf-8 -*-
"""T-384: ЧИСТОЕ ПРЕОБРАЗОВАНИЕ РАЗРЕШЕНИЯ - обе обещанные величины держатся, или руки нет.

ОТКУДА. Первый заход T-379 обещал разрешение лестницы вверх в k раз ПРИ ТЕХ ЖЕ дальнобойности и
экспозиции и сдержал одно обещание из трёх: дальнобойность держалась (сторож отклонения), а
правило выхода и экспозиция уехали. Ярусный тейк привязан к ЧИСЛУ ордеров, и рука на колене k*n
читала другую цель, чем контроль на колене n; мелкая часть лестницы шла по lots_base * mult^n, и
вдвое больше колен той же величины стояло на том же отрезке цены. Оператор 27.09 передал оба
долга сюда (T-379 п.1 и п.2).

ЧТО МЕНЯЕТСЯ ПРОТИВ T-379, И КАЖДОЕ ИЗ ПРИЁМКИ:
  * НОМЕРА КОЛЕН - ВСЕ, И ПО ТОЧНОМУ ОТОБРАЖЕНИЮ n -> k(n-1)+1. Колено n контроля стоит на
    расстоянии (n-1) шагов; у руки с шагом S/k то же расстояние у колена k(n-1)+1, а не k*n
    (T-379 умножал на k и подгонял шаг, компенсируя полшага). Масштабируются и те номера, которых
    T-379 не трогал: mult_stop (где останавливается рост лота), grid_stop, ярусы тейка
    take_proffit_level1/2/3 (п.1 приёмки), ярусы 3 и 4 множителя.
  * ПОПРАВКИ ТЕЙКА НА КОЛЕНО делятся на k и обязаны остаться ЦЕЛЫМИ: у советника они целые. Где
    деление не целое, честной руки при этом k НЕТ, и сторона названа поимённо (п.3); округления
    молча нет. Остаточный сдвиг цели считается по лестнице движка и печатается (п.2): даже при
    целом делении у включённого яруса остаётся постоянный сдвиг c1*(1-1/k) пипсов.
  * ЭКСПОЗИЦИЯ - БАЗОВЫМ ЛОТОМ, А НЕ КАПОМ (п.4). У чемпиона lots_base 0.01 при volume_min 0.01,
    делить нечего, поэтому ПОДНИМАЕТСЯ КОНТРОЛЬ: ctl_xK = чемпион с lots_base * k, а рука trKc
    стоит на исходном lots_base с множителем, подогнанным под профиль плавающего убытка контроля
    по лестнице САМОГО ДВИЖКА (cut_ladder.static_ladder: ярусы лота и шага движка), от 15% до
    100% дальнобойности. Подгонка - к ИЗВЕСТНОЙ ЦЕЛИ (профилю контроля), не к исходу, как и шаг
    у T-379.fit_step. Коэффициент капа остаётся прежним: кап есть коэффициент при lots_base, и
    k колен руки на месте одного колена контроля должны нести его лот, делённый на k.
  * ПРИГОДНОСТЬ РУКИ названа до прогона: дальнобойность в пределах 10% (как у T-379), сдвиг цели
    выхода не больше TP_SHIFT_MAX пипса, расхождение плавающего убытка не больше RISK_MAX, шаг не
    ниже пола разрешения (10 падов книги). Рука, не прошедшая хоть одно, в поле не ставится.
Сравнение - руки с ЕЁ контролем ctl_xK, а не с чемпионом: контроль стал масштабированной копией
(п.4 называет эту цену заранее).

    python -X utf8 scripts/t384_clean_resolution.py --self-test
    python -X utf8 scripts/t384_clean_resolution.py --plan
    python -X utf8 scripts/t384_clean_resolution.py --mini
    python -X utf8 scripts/t384_clean_resolution.py --run
    python -X utf8 scripts/t384_clean_resolution.py --report
"""
# rank:ok - руки не ранжируются: у каждой один контроль, вердикт парный
# leg:ok - честная рука существует на ОДНОЙ ноге (AUDCAD k=2), закон по одной ноге не спрашивается; четыре остальные названы поимённо без руки
import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
KS = (2, 4)
STUDY = "t384_clean_resolution"
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T384_clean_resolution.txt")
#: knee NUMBERS, mapped n -> k(n-1)+1 (0 = tier off stays 0)
KNEE_FIELDS = ("grid_level_base", "grid_level2_start_base", "grid_level3_base", "grid_stop_base",
               "mult_start_base", "multi_lots_level2_start_base", "multi_lots_level3_base", "mult4_base",
               "mult_stop_base", "max_open_orders_base",
               "take_proffit_level1_base", "take_proffit_level2_base", "take_proffit_level3_base")
#: per-knee take-profit corrections: / k, must stay integer (the EA's inputs are integers)
TP_CORR = (("take_proffit_level1_corr_base", "take_proffit_level1_base"),
           ("take_proffit_level2_corr_base", "take_proffit_level2_base"))
PIP_FIELDS = ("grid_step_base_pips",)                                  # / k, then fitted to the reach
GROWTH_FIELDS = ("grid_add_pips_base", "grid_level2_add_pips_base")    # / k^2 (T-379: quadratic term)
DEVIATION_MAX = 0.10          # reach, relative - the same gate as T-379
TP_SHIFT_MAX = 1.0            # pips: the config's own resolution of a take-profit
RISK_MAX = 0.10               # floating loss past the shallow 15% of the reach, relative
SHALLOW = 0.15
STEP_FLOOR_IN_PADS = 10.0     # T-379 p.2: a step under ten pads trades inside the spread


def km(n: int, k: int) -> int:
    n = int(n or 0)
    return k * (n - 1) + 1 if n > 0 else 0


def _side(cfg: dict, f: str, side: str, default=0):
    v = cfg.get("%s_%s" % (f, side))
    return default if v is None else v


def ladder(cfg: dict, side: str, symbol: str, n_levels: int = None) -> tuple:
    """(distances in pips of every knee from the first, lots) - the ENGINE's static ladder."""
    import cut_ladder as C
    from python_bridge import tick_cache
    from python_bridge.config import SupervisorConfig
    n = int(n_levels or _side(cfg, "max_open_orders_base", side) or 15)
    rows, _u = C.static_ladder(SupervisorConfig(symbol=symbol, **{k: v for k, v in cfg.items() if k != "symbol"}),
                               side, symbol, n)
    pip = float(tick_cache.load_pip_size(symbol))
    return [r["dist_from_first"] / pip for r in rows], [r["lot"] for r in rows]


def floating(dist: list, lots: list, d: float) -> float:
    return sum(l * (d - x) for x, l in zip(dist, lots) if x <= d)


def risk_gap(ctl: tuple, arm: tuple, points: int = 24) -> float:
    """Largest relative gap of the floating loss (lot x pips) past the shallow part of the control's reach."""
    reach = ctl[0][-1] if ctl[0] else 0.0
    worst = 0.0
    for i in range(1, points + 1):
        f = i / points
        if f < SHALLOW or reach <= 0:
            continue
        b = floating(ctl[0], ctl[1], reach * f)
        if b > 0:
            worst = max(worst, abs(floating(arm[0], arm[1], reach * f) - b) / b)
    return worst


def tp_gap(ctl_cfg: dict, arm_cfg: dict, ctl: tuple, arm: tuple, side: str, points: int = 24) -> float:
    """Largest gap in pips between the exit targets at the same price distance, both ladders by the engine."""
    import t379_resolution_sweep as T379
    reach = ctl[0][-1] if ctl[0] else 0.0
    worst = 0.0
    for i in range(1, points + 1):
        d = reach * i / points
        na = sum(1 for x in arm[0] if x <= d + 1e-9)
        nb = sum(1 for x in ctl[0] if x <= d + 1e-9)
        worst = max(worst, abs(T379.tp_target(arm_cfg, side, na) - T379.tp_target(ctl_cfg, side, nb)))
    return worst


def control_k(base: dict, k: int) -> dict:
    c = dict(base)
    for side in ("buy", "sell"):
        c["lots_base_%s" % side] = round(float(base.get("lots_base_%s" % side) or 0.01) * k, 2)
    return c


def raw_arm(base: dict, k: int) -> tuple:
    """(arm before fitting, [sides where no honest arm exists at this k, with the reason])."""
    a = dict(base)
    impossible = []
    for side in ("buy", "sell"):
        for f in KNEE_FIELDS:
            key = "%s_%s" % (f, side)
            if a.get(key):
                a[key] = km(a[key], k)
        for f in PIP_FIELDS:
            key = "%s_%s" % (f, side)
            if a.get(key):
                a[key] = max(1, int(round(float(a[key]) / k)))
        for f in GROWTH_FIELDS:
            key = "%s_%s" % (f, side)
            if a.get(key):
                a[key] = max(1, int(round(float(a[key]) / (k * k))))
        for corr, level in TP_CORR:
            key, lvl = "%s_%s" % (corr, side), int(base.get("%s_%s" % (level, side)) or 0)
            v = int(base.get(key) or 0)
            if not v or not lvl:
                continue                                  # tier off: the correction is never read
            if v % k:
                impossible.append((side, "%s %d не делится на %d" % (corr, v, k)))
            a[key] = v // k if v % k == 0 else v
        f0 = float(base.get("multi_lots_factor_base_%s" % side) or 1.0)
        a["multi_lots_factor_base_%s" % side] = f0 ** (1.0 / k)
    return a, impossible


def fit(base: dict, arm: dict, k: int, symbol: str) -> dict:
    """Integer base step to the control's reach, then the lot factor (and the tier-2 correction) to the
    control's floating-loss profile - both by the engine's own ladder, both to a KNOWN target."""
    ctl = control_k(base, k)
    out = dict(arm)
    for side in ("buy", "sell"):
        c_l = ladder(ctl, side, symbol)
        # GEOMETRY: the base step and the growth TOGETHER, to the control's knee distances at the mapped
        # knees km(n) - not the step alone to the total reach. Fitting only the step (09:31, first plan)
        # matched the reach at +1.5% while the shallow ladder stood on 10-pip steps instead of 7, and the
        # floating loss there was 42% off: the reach was right and the ladder was a different one.
        key, gkey = "grid_step_base_pips_%s" % side, "grid_add_pips_base_%s" % side
        s0 = float(base.get(key) or 1)
        g0 = float(base.get(gkey) or 0)
        n = len(c_l[0])
        best, best_d = (out.get(key), out.get(gkey)), None
        for cand in range(1, int(2 * s0 / k) + 3):
            for gc in (range(0, int(g0) + 2) if g0 else (0,)):
                probe = dict(out, **{key: cand})
                if g0:
                    probe[gkey] = gc
                a_d = ladder(probe, side, symbol)[0]
                d = 0.0
                for i in range(1, n):
                    m = km(i + 1, k) - 1
                    if m < len(a_d) and c_l[0][i] > 0:
                        d = max(d, abs(a_d[m] - c_l[0][i]) / c_l[0][i])
                if best_d is None or d < best_d:
                    best, best_d = (cand, gc if g0 else out.get(gkey)), d
        out[key] = best[0]
        if g0:
            out[gkey] = best[1]
        fk, ck = "multi_lots_factor_base_%s" % side, "multi_lots_level2_corr_base_%s" % side
        f0, c0 = float(out.get(fk) or 1.0), float(out.get(ck) or 0.0)
        best_fc, best_g = (f0, c0), None
        for fi in range(-20, 21):
            f = max(1.0, f0 * (1.0 + 0.01 * fi))
            for cj in ((c0 / k) * m for m in (0.0, 0.5, 1.0, 1.5, 2.0)) if c0 else (0.0,):
                probe = dict(out, **{fk: f, ck: cj})
                g = risk_gap(c_l, ladder(probe, side, symbol))
                if best_g is None or g < best_g:
                    best_fc, best_g = (f, cj), g
        out[fk], out[ck] = best_fc
    return out


def round_cost_pips(symbol: str, base: dict) -> float:
    """What ONE round trip costs in pips: the book's pad (the spread the run pays) plus the
    commission both ways at the window's median price. T-379 p.2 asked for the resolution floor
    WITH the commission term (passed here 27.09); the first pass had the pad alone (3.0 pips)."""
    import datetime as dt
    import t362_surrender_sweep as T362
    from python_bridge import symbol_spec, tick_cache
    pad = float(base.get("spread_pad_pips") or 0.0)
    spec = symbol_spec.load(symbol)
    bars = tick_cache.load_or_fetch_rates(symbol, "H1", dt.datetime.strptime(T362.DATE_FROM, "%Y-%m-%d"),
                                          dt.datetime.strptime(T362.DATE_TO, "%Y-%m-%d"), require_cache=True)
    price = float(bars["close"].median())
    frac = float(spec.commission_settings().percent_of_notional) / 100.0          # percent -> fraction
    return pad + 2.0 * frac * price / float(tick_cache.load_pip_size(symbol))


def plan_leg(symbol: str, base: dict, k: int) -> dict:
    """Everything the gates read, for one leg and one k."""
    from python_bridge.config import SupervisorConfig
    arm, impossible = raw_arm(base, k)
    rec = {"k": k, "impossible": impossible, "sides": {}, "problems": []}
    if impossible:
        return rec
    arm = fit(base, arm, k, symbol)
    ctl = control_k(base, k)
    for cfg, tag in ((ctl, "ctl"), (arm, "arm")):
        p = SupervisorConfig(symbol=symbol, **{a: b for a, b in cfg.items() if a != "symbol"}).validate()
        if p:
            rec["problems"].append("%s: %s" % (tag, "; ".join(p)))
    pad = round_cost_pips(symbol, base)
    for side in ("buy", "sell"):
        c_l, a_l = ladder(ctl, side, symbol), ladder(arm, side, symbol)
        rch = abs(a_l[0][-1] - c_l[0][-1]) / c_l[0][-1] if c_l[0][-1] else 0.0
        step = float(arm.get("grid_step_base_pips_%s" % side) or 0)
        rec["sides"][side] = {"reach_dev": rch, "tp_shift": tp_gap(ctl, arm, c_l, a_l, side),
                              "risk_gap": risk_gap(c_l, a_l), "step": step,
                              "floor": STEP_FLOOR_IN_PADS * pad, "knees": len(a_l[0])}
    s = rec["sides"]
    rec["ok"] = (not rec["problems"]) and all(
        v["reach_dev"] <= DEVIATION_MAX and v["tp_shift"] <= TP_SHIFT_MAX and v["risk_gap"] <= RISK_MAX
        and v["step"] >= v["floor"] for v in s.values())
    rec["arm"], rec["ctl"] = arm, ctl
    return rec


def jobs(symbol: str) -> tuple:
    import t362_surrender_sweep as T362
    base = T362.base_config(symbol)
    recs = {k: plan_leg(symbol, base, k) for k in KS}
    out = {}
    for k, r in recs.items():
        if r.get("ok"):
            out["ctl_x%d" % k] = r["ctl"]
            out["tr%dc" % k] = r["arm"]
    return out, recs, base


def catalog(symbol: str) -> str:
    return os.path.join(ROOT, "run_catalog", "T384_CLEAN_%s" % symbol.upper())


def render_plan(symbol: str, recs: dict) -> list:
    L = ["%s:" % symbol]
    for k, r in sorted(recs.items()):
        if r["impossible"]:
            L.append("  k=%d: ЧЕСТНОЙ РУКИ НЕТ - %s" % (k, "; ".join("%s: %s" % x for x in r["impossible"])))
            continue
        for side, v in sorted(r["sides"].items()):
            L.append("  k=%d %-4s колен %2d шаг %4.0f (пол %.1f) дальн. %+5.1f%% цель %4.1f п экспоз. %5.1f%%"
                     % (k, side, v["knees"], v["step"], v["floor"], 100 * v["reach_dev"], v["tp_shift"],
                        100 * v["risk_gap"]))
        for p in r["problems"]:
            L.append("  k=%d НЕВАЛИДНО: %s" % (k, p))
        L.append("  k=%d -> %s" % (k, "В ПОЛЕ" if r.get("ok") else "не ставится"))
    return L


def run(symbols, mini: bool = False) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    import farm_cache_warm as FW
    import t362_surrender_sweep as T362
    rc = 0
    for sym in symbols:
        j, recs, base = jobs(sym)
        print("\n".join(render_plan(sym, recs)), flush=True)
        if mini:
            j = {n: c for n, c in j.items() if n.endswith("2") or n == "tr2c"}
        if not j:
            continue
        for k in KS:
            if "tr%dc" % k in j:
                EM.check_or_die(j["ctl_x%d" % k], j["tr%dc" % k],
                                ["%s_*" % f for f in KNEE_FIELDS + PIP_FIELDS + GROWTH_FIELDS]
                                + ["%s_*" % c for c, _l in TP_CORR]
                                + ["multi_lots_factor_base_*", "multi_lots_level2_corr_base_*", "lots_base_*"],
                                mode="refuse", task="T-384", catalog=catalog(sym), legs=[sym],
                                legs_measure="пул T-379, одна нога на вызов",
                                recipe={"window": "%s..%s" % (T362.DATE_FROM, T362.DATE_TO),
                                        "deposit": T362.DEPOSIT, "profile": "robo",
                                        "objective": "разрешение при сохранённых дальнобойности, цели и экспозиции"})
        ok, lines = FW.warm(sym, T362.DATE_FROM, T362.DATE_TO)
        for line in lines:
            print("[прогрев] %s" % line, flush=True)
        res, fail = dispatch_configs(
            STUDY, j, sym, T362.DATE_FROM, T362.DATE_TO, T362.flags(), catalog(sym),
            mem_per_worker_mb=mem_per_worker_for(sym, T362.DATE_FROM, T362.DATE_TO),
            local_per_worker_gb=3.0, local_cap=0, job_timeout=14400,
            allow_local_fallback=False, remote_max_workers=10)
        rc = rc or study_exit(STUDY, res, fail)
    return rc


def orders_depth(card: dict) -> tuple:
    """(orders opened, deepest level) of a card: the sum and the maximum of its cycles' levels. The table's own 'trades' column counts
    CYCLES; a wider ladder buys depth and orders, and the prediction of T-384 was made in orders (x1.5-2), not in cycles."""
    tr = (card.get("test_runs") or [{}])[0] or {}
    cyc = (card.get("payload") or {}).get("cycles") or tr.get("cycles") or []
    lv = [int(x.get("levels") or 1) for x in cyc]
    return sum(lv), (max(lv) if lv else 0)


def report(symbols) -> str:
    from edge_columns import card_cycles
    from verdict_table import render
    import provenance
    import t362_surrender_sweep as T362
    import t354_short_ladder as S
    L = ["T-384: ЧИСТОЕ ПРЕОБРАЗОВАНИЕ РАЗРЕШЕНИЯ - РУКА ПРОТИВ СВОЕГО МАСШТАБИРОВАННОГО КОНТРОЛЯ",
         provenance.stamp(profile="рецепт T-362 (t362_surrender_sweep.flags), пад книги robo",
                          units={"ног": len(symbols), "k": "2, 4", "депозит": T362.DEPOSIT},
                          window="%s..%s" % (T362.DATE_FROM, T362.DATE_TO),
                          source="run_catalog/T384_CLEAN_<SYM>: ctl_xK и trKc"), "",
         "ПОРОГИ, НАЗВАННЫЕ ДО ПРОГОНА: дальнобойность %.0f%%, цель выхода %.1f пипса, плавающий убыток %.0f%%"
         " (после мелких %.0f%% дальнобойности), шаг не ниже %.0f цен круга (пад книги + комиссия туда и обратно)"
         % (100 * DEVIATION_MAX, TP_SHIFT_MAX, 100 * RISK_MAX, 100 * SHALLOW, STEP_FLOOR_IN_PADS), ""]
    for sym in symbols:
        j, recs, _base = jobs(sym)
        L += render_plan(sym, recs)
        rows = {n: (m, c) for n, m, c in T362._rows(catalog(sym))}
        for k in KS:
            c_n, a_n = "ctl_x%d" % k, "tr%dc" % k
            if c_n in rows and a_n in rows:
                pair = [("control", rows[c_n][0], rows[c_n][1]), (a_n, rows[a_n][0], rows[a_n][1])]
                L.append(render([(n, m, card_cycles(c)) for n, m, c in pair], T362.DATE_TO, T362.DEPOSIT,
                                title="%s k=%d: trKc против ctl_xK (пол движка = пол конфискации)" % (sym, k),
                                cards=[c for _n, _m, c in pair]))
                text, _res = S.piggy_table(sym, [(n, c) for n, _m, c in pair])
                L.append(text)
                od = [(n,) + orders_depth(c) for n, _m, c in pair]
                L.append("ОРДЕРОВ И ГЛУБИНА (сумма и максимум колен по циклам карточки): %s; ордеров x%.2f, циклов x%.2f" % (
                    "; ".join("%s %d ордеров, глубина %d" % x for x in od), od[1][1] / max(od[0][1], 1),
                    len(card_cycles(pair[1][2])) / max(len(card_cycles(pair[0][2])), 1)))
        L.append("")
    L.append("ЧИТАТЬ ТАК: у каждой руки свой контроль - чемпион с lots_base x k; с чемпионом рука не сравнивается.")
    L.append("Шумовой пол парной таблицы (T-449): доход 0.25%, пол 0.02%.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    assert km(1, 2) == 1 and km(4, 2) == 7 and km(15, 2) == 29 and km(0, 4) == 0 and km(2, 4) == 5
    base = {"grid_step_base_pips_buy": 14, "grid_add_pips_base_buy": 4, "grid_level_base_buy": 6,
            "max_open_orders_base_buy": 15, "mult_stop_base_buy": 15, "take_proffit_level1_base_buy": 4,
            "take_proffit_level1_corr_base_buy": 2, "multi_lots_factor_base_buy": 2.25,
            "take_proffit_level2_base_buy": 0, "take_proffit_level2_corr_base_buy": 3,
            "lots_base_buy": 0.01, "take_proffit_level1_base_sell": 2, "take_proffit_level1_corr_base_sell": -1,
            "max_open_orders_base_sell": 15, "multi_lots_factor_base_sell": 1.5, "lots_base_sell": 0.02}
    a, imp = raw_arm(base, 2)
    assert a["max_open_orders_base_buy"] == 29 and a["mult_stop_base_buy"] == 29 and a["grid_level_base_buy"] == 11
    assert a["take_proffit_level1_base_buy"] == 7 and a["take_proffit_level1_corr_base_buy"] == 1
    assert a["grid_step_base_pips_buy"] == 7 and a["grid_add_pips_base_buy"] == 1
    assert abs(a["multi_lots_factor_base_buy"] - 1.5) < 1e-12
    # the level-2 correction is never read while its tier is off - no false "impossible"
    assert all("level2" not in why for _s, why in imp)
    # an odd correction on a live tier has NO honest arm at k=2, and it is named, not rounded
    assert imp == [("sell", "take_proffit_level1_corr_base -1 не делится на 2")], imp
    assert a["take_proffit_level1_corr_base_sell"] == -1
    c = control_k(base, 4)
    assert c["lots_base_buy"] == 0.04 and c["lots_base_sell"] == 0.08 and c["max_open_orders_base_buy"] == 15
    # the floating-loss gap: two identical ladders 0; a ladder with double lots is 100% off
    ctl = ([0.0, 10.0, 20.0, 30.0], [0.01, 0.02, 0.04, 0.08])
    assert risk_gap(ctl, ctl) == 0.0
    assert abs(risk_gap(ctl, (ctl[0], [2 * x for x in ctl[1]])) - 1.0) < 1e-9
    assert abs(floating(ctl[0], ctl[1], 25.0) - (0.01 * 25 + 0.02 * 15 + 0.04 * 5)) < 1e-12
    card = {"payload": {"cycles": [{"levels": 1}, {"levels": 3}, {"levels": 10}, {}]}}
    assert orders_depth(card) == (15, 10), orders_depth(card)
    assert orders_depth({"test_runs": [{"cycles": [{"levels": 2}]}]}) == (2, 2) and orders_depth({}) == (0, 0)
    print("t384_clean_resolution self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        for sym in LEGS:
            _j, recs, _b = jobs(sym)
            print("\n".join(render_plan(sym, recs)), flush=True)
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
