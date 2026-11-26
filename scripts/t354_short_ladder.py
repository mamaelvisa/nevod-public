# -*- coding: utf-8 -*-
"""T-354: КОРОТКАЯ ЛЕСТНИЦА КАК САМОСТОЯТЕЛЬНЫЙ РЫЧАГ - потолок колен как ось, cap-1 .. cap-5.

ОТКУДА. Кампания T-351 (частичный выход) держала КОНТРОЛЬНЫЕ руки ctl_capN - рычаг выключен,
потолок колен ниже на N - и именно они заняли верх полосы на GBPCHF и NZDUSD: ctl_cap12 у NZDUSD
2.908 против 2.496 у контроля, снижение пола на 14.3% ценой 0.1% дохода. То есть где корзина
упирается в потолок лестницы, простое укорочение даёт то же снижение требования к капиталу почти
даром. Мерилось в трёх точках на двух ногах - мимоходом.

ЧТО ЗДЕСЬ. Ось ровно одна - max_open_orders от потолка минус один до потолка минус пять, пять ног
пула T-351, та же база, тот же рецепт и ТЕ ЖЕ каталоги run_catalog/T351_PARTIAL_<SYM>: контроль и
руки cap-1..cap-3 там уже посчитаны тем же рецептом (t351_partial_sweep), здесь доливаются
cap-4 и cap-5 и всё, чего не было. Рука ставится ТОЛЬКО где потолок связывает (самая глубокая
корзина чемпиона глубже нового потолка) - иначе она вернёт копию базы за полное задание; такие
руки названы в отчёте. ОДНА несвязывающая рука (AUDCAD cap-1) ставится нарочно - проверка
прибора: она обязана совпасть с базой бит в бит, и это же проверка того, что ядро фермы не
уехало с 19.09, когда считались старые карточки. mult_stop опускается вместе с потолком, как у
T-351, иначе конфиг невалиден.

ДВА ПРАВИЛА ДЕНЕГ В ОТЧЁТЕ, И ПОЧЕМУ. Карточки T-351 считались 19.09 с --use-ledger-sweep, и их
пол (equity_max_drawdown) - это пол КОНФИСКАЦИИ (t268: выигрыш уходит, убыток остаётся навсегда).
С 25.09 правило тестов - КОПИЛКА. Поэтому официальная таблица (verdict_table, пол движка) идёт
рядом с таблицей копилки: капитал - наименьший, при котором t268.withdrawal_machine (mode "tp")
доживает окно, найденный делением пополам на САМОЙ машине, второй копии правила здесь нет.
Копилка считается по окну целиком и по каждой половине окна (граница - середина по времени):
вердикт парный по половинам, в обе стороны разреза.

Полоса печатается ЦЕЛИКОМ, точка на ней не выбирается: выбор точки есть ранжирование по деньгам;
предварительная проверка (rank_signal: половина A против половины B по рукам ноги) печатается
в отчёте, и без её разрешения точка не называется.

    python -X utf8 scripts/t354_short_ladder.py --self-test
    python -X utf8 scripts/t354_short_ladder.py --plan
    python -X utf8 scripts/t354_short_ladder.py --mini      # проверка прибора + одна связывающая рука
    python -X utf8 scripts/t354_short_ladder.py --run
    python -X utf8 scripts/t354_short_ladder.py --report
"""
# rank:ok - полоса печатается целиком, точка не выбирается; пригодность ранжирования мерится rank_signal
# pad:ok - база берётся t351_partial_sweep.base_config, который кладёт пад книги robo явно (T-335); руки - её копии
import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
DS = (1, 2, 3, 4, 5)
#: non-binding arms run on purpose - each must equal the control bit for bit. AUDCAD cap-1 checks the
#: cap alone (passed 28.09 08:25: cycles and curves identical across cores 9ebe0be2 and b61346cd);
#: EURGBP cap-5 checks the TIER CLAMP below - four tier fields change there and nothing may move
CHECKS = (("AUDCAD", 1), ("EURGBP", 5))
STUDY = "t354_short_ladder"
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T354_short_ladder.txt")
#: tiers the EA's OnInit ties to max_open_orders (python_bridge/config.py validate()): a STOP field is
#: clamped to the cap, a START field of a chain is switched off (0) once it lies beyond the cap - a tier
#: that starts past the last knee never engages, so off and unreachable are the same ladder
STOPS = ("mult_stop_base", "grid_stop_base")
CHAINS = (("mult_start_base", "multi_lots_level2_start_base", "multi_lots_level3_base", "mult4_base"),
          ("grid_level_base", "grid_level2_start_base", "grid_level3_base"),
          ("take_proffit_level1_base", "take_proffit_level2_base", "take_proffit_level3_base"))
LEVER = (["max_open_orders_base_*"] + ["%s_*" % f for f in STOPS]
         + ["%s_*" % f for ch in CHAINS for f in ch if f != "mult_start_base"])
TIE = 0.0027                           # T-449 noise floor: income 0.25% + floor 0.02%, relative


def cap_arm(base: dict, new_cap: int, symbol: str = None) -> dict | None:
    """The base with the ladder cut to new_cap knees; None when that cannot be done without moving a
    knee BELOW the cap (mult_start past the cap: the EA forbids 0 there, and clamping it would change
    the lot of the last knee). With `symbol` the result is validated by the config's own validate()."""
    cfg = dict(base)
    for side in ("buy", "sell"):
        cfg["max_open_orders_base_%s" % side] = new_cap
        for f in STOPS:
            k = "%s_%s" % (f, side)
            if int(cfg.get(k) or 0) > new_cap:
                cfg[k] = new_cap
        if int(cfg.get("mult_start_base_%s" % side) or 0) > new_cap:
            return None
        for chain in CHAINS:
            for f in chain:
                k = "%s_%s" % (f, side)
                if f != "mult_start_base" and int(cfg.get(k) or 0) > new_cap:
                    cfg[k] = 0
    if symbol:
        from python_bridge.config import SupervisorConfig
        problems = SupervisorConfig(symbol=symbol, **{k: v for k, v in cfg.items() if k != "symbol"}).validate()
        if problems:
            raise ValueError("ctl_cap%d %s: %s" % (new_cap, symbol, "; ".join(problems)))
    return cfg


def field(sym: str, base: dict, cap: int, deepest: int, validate: bool = False) -> tuple:
    """({arm name: config}, [non-binding arm names]) of one leg."""
    arms, idle = {"control": dict(base)}, []
    for d in DS:
        new = cap - d
        if new < 2:
            continue
        name = "ctl_cap%d" % new
        if deepest > new or (sym, d) in CHECKS:
            arm = cap_arm(base, new, sym if validate else None)
            if arm is not None:
                arms[name] = arm
        if deepest <= new:
            idle.append(name)
    return arms, idle


def jobs(sym: str) -> tuple:
    import t351_partial_sweep as P
    base = P.base_config(sym)
    cap, deepest = P._cap_of(base), P.max_depth(sym)
    return field(sym, base, cap, deepest, validate=True) + (cap, deepest)


def run(symbols, mini: bool = False) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    import farm_cache_warm as FW
    import t351_partial_sweep as P
    rc_all = 0
    for sym in symbols:
        arms, idle, cap, deepest = jobs(sym)
        if mini:
            keep = {"control"} | {"ctl_cap%d" % (cap - d) for s_, d in CHECKS if s_ == sym}
            if sym == "NZDUSD":
                keep.add("ctl_cap%d" % (cap - 4))
            arms = {k: v for k, v in arms.items() if k in keep}
        print("[T-354] %s: потолок %d, самая глубокая %d, рук %d (%s), не связывает: %s"
              % (sym, cap, deepest, len(arms), ", ".join(sorted(arms)), ", ".join(idle) or "-"), flush=True)
        if len(arms) <= 1:
            continue
        # MANIFEST (T-320): control against the SHORTEST arm of the leg - every other arm differs from
        # the control by a subset of the same fields, so if this pair stays inside the lever, all do
        widest = min((k for k in arms if k != "control"), key=lambda k: int(k[len("ctl_cap"):]))
        EM.check_or_die(arms["control"], arms[widest], LEVER, mode="refuse", task="T-354",
                        catalog=P.catalog(sym), legs=[sym], legs_measure="пул T-351, одна нога на вызов",
                        recipe={"window": "%s..%s" % (P.DATE_FROM, P.DATE_TO), "deposit": P.DEPOSIT,
                                "profile": "robo", "objective": "потолок колен как ось, полоса целиком"})
        ok_warm, warm_lines = FW.warm(sym, P.DATE_FROM, P.DATE_TO)
        for line in warm_lines:
            print("[прогрев] %s" % line, flush=True)
        res, fail = dispatch_configs(
            STUDY, arms, sym, P.DATE_FROM, P.DATE_TO, P.flags(), P.catalog(sym),
            mem_per_worker_mb=mem_per_worker_for(sym, P.DATE_FROM, P.DATE_TO),
            local_per_worker_gb=3.0, local_cap=0, job_timeout=14400,
            allow_local_fallback=False, remote_max_workers=10)
        rc_all = rc_all or study_exit(STUDY, res, fail)
    return rc_all


# ------------------------------------------------------------------ the piggy view --

def _ep(s) -> int | None:
    import datetime as _dt
    try:
        return int(_dt.datetime.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S")
                   .replace(tzinfo=_dt.timezone.utc).timestamp())
    except (TypeError, ValueError):
        return None


def carry_floating(arr) -> list:
    """The floating column with every closed hour (None: no ticks - a weekend, a holiday) replaced by the last LIVE value before it (0.0 before the first live hour).
    A basket that stands open across a closed hour is still floating at its last price: reading the hour as 0 lost the standing floating at the end of a window that ends on a
    closed hour (both Dukascopy common windows do) and at the start of a slice that begins after one (T-522, dw-03 H1)."""
    import closed_hours as CH
    return CH.carried(arr)


def leg_of(card: dict) -> dict:
    """{hours: [(epoch, floating, margin)], cycles: [(epoch, profit)]} - the same input t268.load_legs
    builds for the machine (floating and margin at the hour close, both sides summed)."""
    pl = card.get("payload") or card
    hc = pl.get("hourly_curves") or {}
    lo, sh = hc.get("long") or {}, hc.get("short") or {}
    ep = lo.get("hour_epoch") or sh.get("hour_epoch") or []

    import closed_hours as CH

    def at(arr, i):                                # the columns are carried below, so only a dead side's missing tail is padded (with 0.0)
        return arr[i] if i < len(arr) else 0.0
    fl_l, fl_s = carry_floating(lo.get("floating_close")), carry_floating(sh.get("floating_close"))
    mg_l, mg_s = CH.carried(lo.get("margin_close")), CH.carried(sh.get("margin_close"))     # T-525: the margin of a closed hour is the last live margin too
    hours = [(int(e), at(fl_l, i) + at(fl_s, i), at(mg_l, i) + at(mg_s, i)) for i, e in enumerate(ep)]
    cycles = []
    for c in pl.get("cycles") or []:
        if c.get("closed") and c.get("profit") is not None:
            t = _ep(c.get("close_time"))
            if t is not None:
                cycles.append((t, float(c["profit"])))
    cycles.sort()
    return {"hours": hours, "cycles": cycles}


def cut(leg: dict, lo: int | None, hi: int | None) -> dict:
    ok = lambda e: (lo is None or e >= lo) and (hi is None or e < hi)      # noqa: E731
    return {"hours": [h for h in leg["hours"] if ok(h[0])], "cycles": [c for c in leg["cycles"] if ok(c[0])]}


def piggy_capital(leg: dict, machine=None) -> float:
    """The least capital with which the PIGGY machine lives through the leg - found by bisection on
    the machine itself (alive grows with capital: the deficit of uncovered losses does not depend
    on it, and neither does the floating)."""
    if machine is None:
        import t268_mutual_aid as M
        machine = lambda legs, capital: M.withdrawal_machine(legs, capital=capital, mode="tp")   # noqa: E731
    alive = lambda c: machine({"X": leg}, c)["alive"] > 0                    # noqa: E731
    if not leg["hours"]:
        return 0.0
    lo_c, hi_c = 0.0, 1000.0
    while not alive(hi_c):
        lo_c, hi_c = hi_c, hi_c * 2.0
        if hi_c > 1e10:
            return float("inf")
    for _ in range(30):
        mid = 0.5 * (lo_c + hi_c)
        if alive(mid):
            hi_c = mid
        else:
            lo_c = mid
        if hi_c - lo_c < max(0.5, 1e-5 * hi_c):
            break
    return hi_c


def half_row(leg: dict, lo: int | None, hi: int | None, machine=None) -> dict:
    """Liquidation-style income of [lo, hi) (closed cycles plus the change of the floating across
    the half - the two halves add up to the window), the piggy capital of the half, trades."""
    sl = cut(leg, lo, hi)
    before = [h for h in leg["hours"] if lo is not None and h[0] < lo]
    fl0 = before[-1][1] if before else 0.0
    fl1 = sl["hours"][-1][1] if sl["hours"] else fl0
    inc = sum(p for _t, p in sl["cycles"]) + fl1 - fl0
    cap = piggy_capital(sl, machine)
    return {"income": inc, "capital": cap, "ipc": (inc / cap) if cap else 0.0, "trades": len(sl["cycles"])}


def word(arm: float, ctl: float) -> str:
    # dw-11 L12: no `ctl and` guard - against a zero control an identical arm (0 vs 0) ties; it read "проиграла"
    if abs(arm - ctl) <= TIE * abs(ctl):
        return "ничья"
    return "выиграла" if arm > ctl else "проиграла"


def piggy_table(sym: str, rows: list, machine=None) -> tuple:
    """rows: [(name, card)] with "control" among them -> (text, {name: {whole, a, b}})."""
    legs = {n: leg_of(c) for n, c in rows}
    ep = [h[0] for h in legs["control"]["hours"]]
    mid = ep[0] + (ep[-1] - ep[0]) // 2 if ep else None
    res = {n: {"whole": half_row(l, None, None, machine), "a": half_row(l, None, mid, machine),
               "b": half_row(l, mid, None, machine)} for n, l in legs.items()}
    import datetime as _dt
    mid_s = _dt.datetime.fromtimestamp(mid, tz=_dt.timezone.utc).strftime("%Y-%m-%d") if mid else "-"
    L = ["%s, КОПИЛКА (t268 mode tp): капитал - наименьший, с которым машина доживает окно; половины делятся %s"
         % (sym, mid_s),
         "%-10s | %9s %9s %7s %6s | %9s %9s %7s %6s %-9s | %9s %9s %7s %6s %-9s" % (
             "рука", "доход", "капитал", "д/кап", "сдел", "доход A", "кап. A", "д/к A", "сд A", "A",
             "доход B", "кап. B", "д/к B", "сд B", "B")]
    c = res["control"]
    cnt = {"a": [0, 0, 0], "b": [0, 0, 0]}
    # cap arms from the highest cap down; any other arm name (T-384 reuses this table) by name
    order = ["control"] + sorted((n for n in res if n != "control"),
                                 key=lambda n: (0, -int(n[7:])) if n[:7] == "ctl_cap" and n[7:].isdigit() else (1, n))
    for n in order:
        r = res[n]
        wa = "-" if n == "control" else word(r["a"]["ipc"], c["a"]["ipc"])
        wb = "-" if n == "control" else word(r["b"]["ipc"], c["b"]["ipc"])
        for h, w in (("a", wa), ("b", wb)):
            if w != "-":
                cnt[h][("выиграла", "ничья", "проиграла").index(w)] += 1
        L.append("%-10s | %9.0f %9.0f %7.3f %6d | %9.0f %9.0f %7.3f %6d %-9s | %9.0f %9.0f %7.3f %6d %-9s" % (
            n, r["whole"]["income"], r["whole"]["capital"], r["whole"]["ipc"], r["whole"]["trades"],
            r["a"]["income"], r["a"]["capital"], r["a"]["ipc"], r["a"]["trades"], wa,
            r["b"]["income"], r["b"]["capital"], r["b"]["ipc"], r["b"]["trades"], wb))
    L.append("ПАРНЫЙ СЧЁТ по половинам (выиграла / ничья / проиграла): A %d / %d / %d, B %d / %d / %d; "
             "ничья - разница д/кап в пределах шумового пола T-449 (%.2f%%)"
             % (tuple(cnt["a"]) + tuple(cnt["b"]) + (100 * TIE,)))
    return "\n".join(L), res


def report(symbols) -> str:
    from edge_columns import card_cycles
    from verdict_table import render
    from python_bridge.catalog import cardfile
    import t351_partial_sweep as P
    import provenance
    import rank_signal as RS
    L = ["T-354: КОРОТКАЯ ЛЕСТНИЦА - ПОТОЛОК КОЛЕН КАК ОСЬ, CAP-1 .. CAP-5",
         provenance.stamp(profile="рецепт T-351 (t351_partial_sweep.flags), пад книги robo",
                          units={"ног": len(symbols), "депозит": P.DEPOSIT},
                          window="%s..%s" % (P.DATE_FROM, P.DATE_TO),
                          source="run_catalog/T351_PARTIAL_<SYM>: control и ctl_capN одного рецепта"), ""]
    rank_rows = []
    for sym in symbols:
        arms, idle, cap, deepest = jobs(sym)
        rows = [(n, m, c) for n, m, c in P._rows(P.catalog(sym)) if n == "control" or n.startswith("ctl_cap")]
        L.append("=" * 100)
        L.append("%s: потолок %d, самая глубокая корзина %d; потолок не связывает у: %s"
                 % (sym, cap, deepest, ", ".join(idle) or "никого"))
        for s_, d in CHECKS:
            if s_ != sym:
                continue
            name = "ctl_cap%d" % (cap - d)
            ctl = next(((m, c) for n, m, c in rows if n == "control"), None)
            chk = next(((m, c) for n, m, c in rows if n == name), None)
            if ctl and chk:
                keys = ("net_profit_liquidation", "net_profit", "trades", "equity_max_drawdown")
                pc = lambda card: (card.get("payload") or {})                              # noqa: E731
                same = (all(ctl[0].get(k) == chk[0].get(k) for k in keys)
                        and pc(ctl[1]).get("cycles") == pc(chk[1]).get("cycles")
                        and pc(ctl[1]).get("hourly_curves") == pc(chk[1]).get("hourly_curves"))
                moved = sorted(k for k in set(arms.get(name) or {}) | set(arms["control"])
                               if (arms.get(name) or {}).get(k) != arms["control"].get(k))
                L.append("  ПРОВЕРКА ПРИБОРА: несвязывающая %s (полей изменено: %s) %s контролю 19.09: доход %s / %s, "
                         "сделок %s / %s, пол %s / %s; циклы и кривые %s" % (
                             name, ", ".join(moved) or "-", "СОВПАЛА бит в бит с" if same else "НЕ СОВПАЛА с",
                             chk[0].get("net_profit_liquidation"), ctl[0].get("net_profit_liquidation"),
                             chk[0].get("trades"), ctl[0].get("trades"),
                             chk[0].get("equity_max_drawdown"), ctl[0].get("equity_max_drawdown"),
                             "те же" if same else "РАЗНЫЕ"))
            else:
                L.append("  ПРОВЕРКА ПРИБОРА: карточки %s ещё нет" % name)
        live = [r for r in rows if r[0] == "control" or r[0] not in idle]
        if len(live) <= 1:
            L.append("  рук, где потолок связывает, нет - нога в поле не ставится (пункт 3 приёмки)")
            L.append("")
            continue
        L.append(render([(n, m, card_cycles(c)) for n, m, c in live], P.DATE_TO, P.DEPOSIT,
                        title="%s: ОФИЦИАЛЬНАЯ ТАБЛИЦА (пол движка = пол конфискации, T-443)" % sym,
                        cards=[c for _n, _m, c in live]))
        text, res = piggy_table(sym, [(n, c) for n, _m, c in live])
        L.append(text)
        arms_only = [n for n in res if n != "control"]
        if len(arms_only) >= 3:
            r = RS.check([res[n]["a"]["ipc"] for n in arms_only], [res[n]["b"]["ipc"] for n in arms_only],
                         "%s A->B" % sym, mode="warn")
            rank_rows.append(dict(r, name="%s A->B" % sym))
        L.append("")
    if rank_rows:
        L.append(RS.render(rank_rows))
    # LEG OR LAW (T-391): one number per leg per step d - the percent change of the engine's income/floor
    # against the control; the legs where the step binds are the observations, arms are not
    import leg_or_law as LL
    law = []
    for d in DS:
        eff = {}
        for sym in symbols:
            _a, idle, cap, _deep = jobs(sym)
            name = "ctl_cap%d" % (cap - d)
            if name in idle:
                continue
            ms = {n: m for n, m, _c in P._rows(P.catalog(sym))}
            c_, a_ = ms.get("control"), ms.get(name)
            if not (c_ and a_):
                continue
            ipf = lambda m: float(m["net_profit_liquidation"]) / (abs(float(m["equity_max_drawdown"])) or 1.0)   # noqa: E731
            eff[sym] = 100.0 * (ipf(a_) - ipf(c_)) / abs(ipf(c_))
        if eff:
            law.append(LL.judge(eff, material=5.0, name="потолок минус %d (%s)" % (d, ", ".join(
                "%s %+.1f%%" % (k, v) for k, v in sorted(eff.items())))))
    if law:
        L.append("НОГА ИЛИ ЗАКОН (T-391): эффект - изменение доход/пол движка против контроля в %, крупный от 5%")
        L.append(LL.render(law))
        L.append("")
    L.append("ЧИТАТЬ ТАК: полоса целиком, точка не выбирается; пригодность выбора точки - таблица")
    L.append("ранжирования выше (порядок рук по половине A против половины B одной ноги). Правило денег")
    L.append("вердикта - копилка; официальная таблица с полом конфискации оставлена для сверки с T-351.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    base = {"max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15,
            "mult_stop_base_buy": 15, "mult_stop_base_sell": 8, "lots_base_buy": 0.02}
    arms, idle = field("NZDUSD", base, 15, 15)
    assert set(arms) == {"control", "ctl_cap14", "ctl_cap13", "ctl_cap12", "ctl_cap11", "ctl_cap10"}, arms
    a = arms["ctl_cap11"]
    assert a["max_open_orders_base_buy"] == 11 and a["mult_stop_base_buy"] == 11 and a["mult_stop_base_sell"] == 8
    diff = {k for k in base if base[k] != a[k]}
    assert diff <= {"max_open_orders_base_buy", "max_open_orders_base_sell", "mult_stop_base_buy"}, diff
    arms2, idle2 = field("AUDCAD", base, 15, 10)
    assert set(arms2) == {"control", "ctl_cap14"} and idle2 == ["ctl_cap14", "ctl_cap13", "ctl_cap12", "ctl_cap11", "ctl_cap10"]
    arms3, idle3 = field("EURCHF", base, 15, 12)
    assert set(arms3) == {"control", "ctl_cap11", "ctl_cap10"} and "ctl_cap12" in idle3
    # the tier clamp (28.09 08:25: NZDUSD cap 11 was refused by the EA's OnInit rule - MultLevel2 12 past
    # the cap): a start beyond the cap goes to 0 together with the rest of its chain, a stop is clamped,
    # a start inside the cap stays, and mult_start past the cap makes the arm impossible
    tiers = dict(base, mult_start_base_sell=2, multi_lots_level2_start_base_sell=12, multi_lots_level3_base_sell=14,
                 grid_level_base_buy=6, grid_level2_start_base_buy=11, grid_stop_base_buy=13,
                 take_proffit_level1_base_buy=4, mult_start_base_buy=4)
    t = cap_arm(tiers, 11)
    assert t["multi_lots_level2_start_base_sell"] == 0 and t["multi_lots_level3_base_sell"] == 0
    assert t["grid_level2_start_base_buy"] == 11 and t["grid_stop_base_buy"] == 11 and t["grid_level_base_buy"] == 6
    assert t["take_proffit_level1_base_buy"] == 4 and t["mult_start_base_sell"] == 2
    assert cap_arm(tiers, 10)["grid_level2_start_base_buy"] == 0
    assert cap_arm(dict(tiers, mult_start_base_buy=12), 11) is None
    assert all(any(__import__("fnmatch").fnmatch(k, p) for p in LEVER)
               for k in t if t[k] != tiers.get(k)), "a moved field outside the declared lever"

    # the piggy view on a toy leg, through a stand-in machine with the piggy's shape: death when
    # capital + deficit + floating < half the margin; the deficit is the running uncovered loss
    def toy_machine(legs, capital):
        leg = legs["X"]
        deficit, ci = 0.0, 0
        for e, fl, mg in leg["hours"]:
            while ci < len(leg["cycles"]) and leg["cycles"][ci][0] <= e:
                deficit = min(0.0, deficit + leg["cycles"][ci][1])
                ci += 1
            if mg > 0 and capital + deficit + fl < 0.5 * mg:
                return {"alive": 0}
        return {"alive": 1}
    H = 3600
    leg = {"hours": [(0, 0.0, 100.0), (H, -300.0, 100.0), (2 * H, 0.0, 100.0), (3 * H, -100.0, 100.0)],
           "cycles": [(H + 10, -50.0), (2 * H + 10, 80.0)]}
    need = piggy_capital(leg, toy_machine)
    assert abs(need - 350.0) < 1.0, need                       # hour 1: 300 floating + half of 100 margin
    leg2 = dict(leg, cycles=[(10, -200.0), (3 * H + 10, 500.0)])
    assert abs(piggy_capital(leg2, toy_machine) - 550.0) < 1.0  # 200 uncovered + 300 floating + 50
    whole = half_row(leg, None, None, toy_machine)
    a, b = half_row(leg, None, 2 * H, toy_machine), half_row(leg, 2 * H, None, toy_machine)
    assert abs(a["income"] + b["income"] - whole["income"]) < 1e-9 and whole["trades"] == 2
    assert abs(whole["income"] - (30.0 - 100.0)) < 1e-9        # closed 30, floating ends at -100
    assert word(1.0, 1.001) == "ничья" and word(1.1, 1.0) == "выиграла" and word(0.9, 1.0) == "проиграла"
    print("t354_short_ladder self-test: OK")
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
            arms, idle, cap, deepest = jobs(sym)
            print("%s: потолок %d, самая глубокая %d, рук %s, не связывает %s" % (sym, cap, deepest, sorted(arms), idle))
        return 0
    if a.mini:
        return run(("EURGBP", "NZDUSD"), mini=True)
    if a.run:
        return run(LEGS)
    text = report(LEGS)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
