# -*- coding: utf-8 -*-
"""T-393: ПОЛОСА ПО ГЛУБОКОЙ ЦЕЛИ - прямая проверка закона, склеившего три поля.

ЗАКОН, КОТОРЫЙ ЗДЕСЬ ПРОВЕРЯЕТСЯ, И ОТКУДА ОН ВЗЯЛСЯ. За 20-21.09 три разных
поля сказали одно и то же, и только после T-390 стало видно, что это ОДНО
утверждение:
  * тупое закрытие по возрасту - яд на чемпионах, 20 рук из 20 (T-362);
  * сжатие цели выхода продаёт доход, переносится максимум на 2 ноги из 5;
  * выключение ЯРУСНОЙ цели выигрывает ровно там, где она уходит В МИНУС, и
    проигрывает на всех пяти ногах, где она РАСТЁТ (T-390, 0 из 7 к исходному
    предсказанию, то есть точная его инверсия).
Общий знаменатель: ВСЁ, ЧТО ЗАСТАВЛЯЕТ ГЛУБОКУЮ КОРЗИНУ ВЫХОДИТЬ ДЕШЕВЛЕ,
СТОИТ ДЕНЕГ. Три поля крутили эту величину с трёх сторон и ни разу прямо.

ПОЧЕМУ НУЖНА НОВАЯ ПРОВЕРКА, А НЕ ЕЩЁ ОДНА НОГА. Перевёрнутое правило T-390
выведено ИЗ ТЕХ ЖЕ семи ног, на которых оно даёт 7 из 7; на независимом
наборе шести ног T-388 оно берёт лишь 4 из 6 (p 0.3438). Свежих ног среди
чемпионов не осталось - все восемнадцать уже в деле, две не пускают ворота
паспорта. Значит честная проверка возможна не НОВОЙ НОГОЙ, а НОВЫМ РЫЧАГОМ:
если закон верен, он обязан работать не только на выключателе яруса, но и на
НЕПРЕРЫВНОЙ оси глубокой цели.

ОСЬ ВЫБРАНА АДДИТИВНОЙ, И ЭТО НЕ МЕЛОЧЬ. Ярусная цель считается как
take_proffit + corr*(n+1-level1). Умножать corr нельзя: у ноги с ОТРИЦАТЕЛЬНОЙ
поправкой умножение делает глубокую цель МЕНЬШЕ, а у ноги с положительной -
БОЛЬШЕ, и одна и та же рука двигала бы величину в разные стороны на разных
ногах. Поэтому ось - ПРИБАВКА d к поправке: corr -> corr + d. Тогда глубокая
цель растёт с d у ЛЮБОЙ ноги, и полоса читается одинаково везде.

    d = -1, +1, +2 плюс контроль (d = 0) плюс лотовый эталон.
    Рука flat100 из T-390 есть частный случай d = -corr.

ПРЕДСКАЗАНИЕ ЗАПИСАНО В ЗАДАЧНИКЕ ДО ПРОГОНА (T-393).

СТОРОЖ, БЕЗ КОТОРОГО ПОЛОСА БЕССМЫСЛЕННА: геометрия НЕ ТРОГАЕТСЯ ни одной
рукой - дальнобойность, шаг, число колен и лот у всех равны контрольным.
Двигается ровно одно число на сторону.

ГРАНИЦА ПО ЗДРАВОМУ СМЫСЛУ, названа заранее: если у руки цель на ПОСЛЕДНЕМ
колене уходит ниже -200 пипсов, рука в поле не ставится. Это уже не "дешёвый
выход", а закрытие по любой цене, и оно меряет другое.

    python -X utf8 scripts/t393_deep_target_band.py --self-test
    python -X utf8 scripts/t393_deep_target_band.py --symbol EURCHF --plan
    python -X utf8 scripts/t393_deep_target_band.py --symbol EURCHF --run
    python -X utf8 scripts/t393_deep_target_band.py --summary
"""
import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t362_surrender_sweep as T362            # noqa: E402
import t379_resolution_sweep as T379           # noqa: E402
import t388_reach_band as T388                 # noqa: E402
import t390_tier_flat as T390                  # noqa: E402

DATE_FROM, DATE_TO = T362.DATE_FROM, T362.DATE_TO
DEPOSIT = T362.DEPOSIT
STUDY = "t393_deep_target"
LOTS = T388.LOTS

#: ось: прибавка к ярусной поправке. Ноль есть контроль и в список не входит.
BAND = (-1, 1, 2)
#: цель на последнем колене ниже этого - рука мерит не "дешёвый выход",
#: а закрытие по любой цене; в поле не ставится
TARGET_FLOOR_PIPS = -200.0

#: ноги с ЖИВЫМ ярусом хотя бы на одной стороне (перепись T-390 21.09)
LEGS = ("AUDCHF", "AUDNZD", "CADCHF", "EURCAD", "EURCHF", "EURGBP", "EURUSD",
        "GBPCAD", "GBPCHF", "NZDCAD", "NZDCHF", "NZDUSD", "USDCAD", "USDJPY")


def shift_corr(cfg: dict, d: int) -> dict:
    """Прибавить d к ярусной поправке на ОБЕИХ сторонах, где ярус ЖИВ.

    Сторона с мёртвым ярусом не трогается: у неё порог ноль, поправка в
    формулу не входит вовсе, и прибавка к ней ничего не изменила бы - но
    сделала бы конфиг непохожим на контрольный без причины.
    """
    out = dict(cfg)
    for side in ("buy", "sell"):
        t = T390.tier_of(cfg, side)
        if not t["live"]:
            continue
        key = "take_proffit_level1_corr_base_%s" % side
        out[key] = float(out.get(key) or 0.0) + d
    return out


def deepest_target(cfg: dict) -> float:
    """Ярусная цель на ПОСЛЕДНЕМ колене, худшая по сторонам."""
    worst = None
    for side in ("buy", "sell"):
        n = int(T379._g(cfg, "max_open_orders_base", side) or 0)
        if n < 2:
            continue
        v = T379.tp_target(cfg, side, n)
        if worst is None or v < worst:
            worst = v
    return 0.0 if worst is None else float(worst)


def arm_name(d: int) -> str:
    return ("d%+d" % d).replace("+", "p").replace("-", "m")


def arms_for(base: dict) -> tuple:
    """(руки, отсеянные). Геометрия не трогается ни одной рукой."""
    out = {"control": dict(base)}
    dropped = {}
    for d in BAND:
        arm = shift_corr(base, d)
        dt = deepest_target(arm)
        if dt < TARGET_FLOOR_PIPS:
            dropped[arm_name(d)] = dt
            continue
        out[arm_name(d)] = arm
    for lc in LOTS:
        out["lot_x%d" % int(round(lc))] = T388.scale_lot(base, lc)
    return out, dropped


def catalog(symbol: str, profile: str = "robo") -> str:
    name = "T393_DEEPTGT_%s" % symbol.upper()
    if (profile or "robo").lower() != "robo":
        name += "_%s" % profile.upper()
    return os.path.join(ROOT, "run_catalog", name)


def jobs_for(symbol: str, profile: str = "robo") -> dict:
    base = T362.base_config(symbol, profile)
    arms, dropped = arms_for(base)
    for k, v in sorted(dropped.items()):
        print("[t393] %s %s: не ставится - цель на последнем колене %.0f пипсов, "
              "ниже названной границы %.0f" % (symbol, k, v, TARGET_FLOOR_PIPS),
              flush=True)
    return arms


def plan(symbol: str, profile: str) -> int:
    base = T362.base_config(symbol, profile)
    j = jobs_for(symbol, profile)
    print("[t393] %s: рук %d -> %s" % (symbol, len(j), catalog(symbol, profile)))
    print("   %-9s %9s %9s %11s %11s %9s %9s"
          % ("рука", "попр buy", "попр sell", "цель@кап buy", "цель@кап sell",
             "дальн.buy", "лот buy"))
    for k in sorted(j, key=lambda x: (0 if x == "control" else 1, x)):
        cfg = j[k]
        nb = int(T379._g(cfg, "max_open_orders_base", "buy") or 0)
        ns = int(T379._g(cfg, "max_open_orders_base", "sell") or 0)
        print("   %-9s %9.1f %9.1f %11.0f %11.0f %9.0f %9s"
              % (k,
                 float(T379._g(cfg, "take_proffit_level1_corr_base", "buy") or 0),
                 float(T379._g(cfg, "take_proffit_level1_corr_base", "sell") or 0),
                 T379.tp_target(cfg, "buy", nb) if nb >= 2 else 0,
                 T379.tp_target(cfg, "sell", ns) if ns >= 2 else 0,
                 T379.reach(cfg, "buy"), cfg.get("lots_base_buy")))
    print("ЦЕЛЬ@КАП - ярусная цель на ПОСЛЕДНЕМ колене, то есть та самая величина,")
    print("которую ось и двигает. Она обязана расти с d монотонно на любой ноге -")
    print("ради этого ось сделана ПРИБАВКОЙ, а не множителем.")
    print("ДАЛЬН - сторож: геометрия не тронута, у всех рук равна контрольной.")
    return 0


def run(symbol: str, profile: str, remote_max_workers: int) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    import farm_cache_warm as FW

    j = jobs_for(symbol, profile)
    if len(j) < 3:
        print("[t393] %s: рук мало - нога пропущена" % symbol)
        return 0
    cat = catalog(symbol, profile)
    other = sorted(k for k in j if k != "control")[0]
    EM.check_or_die(
        j["control"], j[other],
        ["take_proffit_level1_corr_base_*", "lots_base_*"],
        mode=os.environ.get("NEVOD_MANIFEST_MODE", "warn"),
        task="T-393", catalog=cat, legs=[symbol.upper()],
        legs_measure="одна нога, названа ключом --symbol",
        recipe={"window": "%s..%s" % (DATE_FROM, DATE_TO), "deposit": DEPOSIT,
                "profile": profile,
                "objective": "полоса по ярусной цели на глубине"})
    print("[t393] %s: %d рук -> %s" % (symbol, len(j), cat), flush=True)
    ok, lines = FW.warm(symbol.upper(), DATE_FROM, DATE_TO)
    for l in lines:
        print("[прогрев] %s" % l, flush=True)
    res, fail = dispatch_configs(
        STUDY, j, symbol.upper(), DATE_FROM, DATE_TO, T362.flags(), cat,
        mem_per_worker_mb=mem_per_worker_for(symbol.upper(), DATE_FROM, DATE_TO),
        local_per_worker_gb=3.0, local_cap=0,
        job_timeout=14400, allow_local_fallback=False,
        remote_max_workers=remote_max_workers)
    return study_exit(STUDY, res, fail)


# ----------------------------------------------------------------- свод --
def _leg(symbol: str, profile: str = "robo"):
    """Итог ноги: деньги по оси d, лотовый эталон, оборот. None - карточек нет."""
    from edge_columns import card_cycles, edge_metrics
    cat = catalog(symbol, profile)
    rows = T362._rows(cat)
    arms = jobs_for(symbol, profile)
    got = {}
    for name, m, card in rows:
        if name in arms:
            got[name] = (m, card_cycles(card))
    if "control" not in got:
        return None

    def money(nm):
        m, cyc = got[nm]
        e = edge_metrics(m, cyc, DATE_TO)
        fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
        return e["liquidation"], fl, (m.get("cycles") or 0)

    ci, cf, cc = money("control")
    ref = T379._cap_of(arms["control"])
    out = {"symbol": symbol, "ctrl": {"inc": ci, "floor": cf, "dp": ci / cf,
                                      "cycles": cc}, "band": {}, "lots": {}}
    for nm in got:
        if nm == "control":
            continue
        i, f, n = money(nm)
        d = T379.depth_and_hang(got[nm][1], T379._cap_of(arms[nm]), ref)
        rec = {"inc": i, "floor": f, "dp": i / f, "cycles": n,
               "ratio": (i / f) / (ci / cf) if ci else float("nan"),
               "orders": d["orders"], "hang": d["hang_share"]}
        if nm.startswith("lot_x"):
            out["lots"][nm] = rec
        else:
            # имя руки: d, затем m или p, затем число ("dm1", "dp2")
            rec["d"] = int(nm[2:]) * (-1 if nm[1] == "m" else 1)
            out["band"][nm] = rec
    dc = T379.depth_and_hang(got["control"][1], ref, ref)
    out["ctrl"]["orders"] = dc["orders"]
    out["ctrl"]["hang"] = dc["hang_share"]
    return out


def summary(profile: str = "robo") -> int:
    import math
    import leg_or_law as LOL
    rows, skipped = [], []
    for sym in LEGS:
        try:
            r = _leg(sym, profile)
        except SystemExit as e:
            skipped.append(sym)
            print("[t393] %s: ворота паспорта (%s)" % (sym, e), flush=True)
            r = None
        except Exception as e:
            skipped.append(sym)
            print("[t393] %s: %r" % (sym, e), flush=True)
            r = None
        if r and r["band"]:
            rows.append(r)
    if not rows:
        print("[t393] карточек нет")
        return 1

    L = []
    A = L.append
    A("T-393 ПОЛОСА ПО ГЛУБОКОЙ ЦЕЛИ: прямая проверка закона трёх полей")
    A("окно %s..%s, депозит %d, книга %s. Ось - ПРИБАВКА d к ярусной поправке"
      % (DATE_FROM, DATE_TO, DEPOSIT, profile))
    A("на ЖИВЫХ сторонах: глубокая цель растёт с d у любой ноги. Геометрия не")
    A("тронута ни одной рукой.")
    if skipped:
        A("НЕ В СЧЁТЕ (%d): %s" % (len(skipped), ", ".join(sorted(skipped))))
    A("")
    order = ["dm1", "dp1", "dp2"]
    A("ДОХОД/ПОЛ ПРОТИВ КОНТРОЛЯ (во сколько раз). Больше 1.000 - рука бьёт")
    A("контроль при равном капитале:")
    A("   %-9s %10s %s" % ("нога", "дп контр", "".join("%10s" % o for o in order)))
    for r in sorted(rows, key=lambda x: x["symbol"]):
        A("   %-9s %10.3f %s"
          % (r["symbol"], r["ctrl"]["dp"],
             "".join(("%10.3f" % r["band"][o]["ratio"]) if o in r["band"]
                     else "%10s" % "X" for o in order)))
    A("")
    A("МОНОТОННОСТЬ ПО ОСИ: предсказание T-393 требует РОСТА доход/пол с d.")
    A("   %-9s %9s %9s %9s %s" % ("нога", "d=-1", "d=0", "d=+2", "монотонна?"))
    mono = up = tot = 0
    signs = {}
    for r in sorted(rows, key=lambda x: x["symbol"]):
        seq = []
        for o in ("dm1", None, "dp1", "dp2"):
            if o is None:
                seq.append(1.0)
            elif o in r["band"]:
                seq.append(r["band"][o]["ratio"])
        ok_m = all(seq[k] <= seq[k + 1] for k in range(len(seq) - 1))
        tot += 1
        mono += 1 if ok_m else 0
        # ЗНАК ГЛАВНОГО ПРЕДСКАЗАНИЯ: d=-1 (дешевле выход) обязан проиграть
        if "dm1" in r["band"]:
            lost = r["band"]["dm1"]["ratio"] < 1.0
            up += 1 if lost else 0
            signs[r["symbol"]] = 1.0 - r["band"]["dm1"]["ratio"]
        A("   %-9s %9s %9.3f %9s %s"
          % (r["symbol"],
             "%.3f" % r["band"]["dm1"]["ratio"] if "dm1" in r["band"] else "X",
             1.0,
             "%.3f" % r["band"]["dp2"]["ratio"] if "dp2" in r["band"] else "X",
             "ДА" if ok_m else "нет"))
    A("   МОНОТОННА на %d ногах из %d." % (mono, tot))
    if signs:
        n = len(signs)
        p = sum(math.comb(n, k) for k in range(up, n + 1)) / (2.0 ** n)
        A("   ГЛАВНОЕ: удешевление выхода (d=-1) ПРОИГРАЛО на %d ногах из %d,"
          % (up, n))
        A("   односторонний биномиальный нуль по ногам p = %.4f." % p)
        A("   Предсказание T-393 было: не меньше 10 ног из 14. %s"
          % ("ВЫПОЛНЕНО." if up >= 10 else "НЕ ВЫПОЛНЕНО."))
    A("")
    if signs:
        v = LOL.judge(signs, material=0.10, name="удешевление выхода")
        A("ВЕРДИКТ ПРИБОРА 'НОГА ИЛИ ЗАКОН' по эффекту d=-1:")
        A("   ног %d, знак %d из %d, p(знак) %.4f, доля сильнейшей %.3f при"
          % (v["n_legs"], v["pos"], v["n_signed"], v["p_sign"], v["share_top"]))
        A("   равномерной %.3f, p без сильнейшей %s" %
          (v["uniform"], "-" if v["p_without_top"] != v["p_without_top"]
           else "%.4f" % v["p_without_top"]))
        A("   ВЕРДИКТ: %s" % v["verdict"])
    A("")
    A("КРАЙ СВЕРХУ: цель нельзя задирать бесконечно - корзина перестанет")
    A("закрываться. Смотрим циклы и висяки на d=+2 против контроля:")
    A("   %-9s %10s %10s %9s %10s %10s" % ("нога", "циклов к", "циклов +2",
                                           "доля", "висяк к", "висяк +2"))
    edge = 0
    for r in sorted(rows, key=lambda x: x["symbol"]):
        if "dp2" not in r["band"]:
            continue
        b = r["band"]["dp2"]
        share = b["cycles"] / r["ctrl"]["cycles"] if r["ctrl"]["cycles"] else 0
        if share < 0.5:
            edge += 1
        A("   %-9s %10d %10d %8.2f %9.2f%% %9.2f%%"
          % (r["symbol"], r["ctrl"]["cycles"], b["cycles"], share,
             100 * r["ctrl"]["hang"], 100 * b["hang"]))
    A("   Ног, где циклов стало меньше половины: %d." % edge)
    A("   Предсказание T-393: край покажется хотя бы на двух ногах. %s"
      % ("ВЫПОЛНЕНО." if edge >= 2 else "НЕ ВЫПОЛНЕНО."))
    A("")
    A("ЛОТОВЫЙ ЭТАЛОН НА ТЕХ ЖЕ НОГАХ:")
    A("   %-9s %13s %13s %s" % ("нога", "сдвиг lot_x2", "сдвиг lot_x3", "вывод"))
    for r in sorted(rows, key=lambda x: x["symbol"]):
        s2 = (r["lots"].get("lot_x2") or {}).get("ratio")
        s3 = (r["lots"].get("lot_x3") or {}).get("ratio")
        good = [abs(x - 1.0) for x in (s2, s3) if x is not None]
        okk = bool(good) and max(good) <= 0.10
        A("   %-9s %12s %12s %s"
          % (r["symbol"],
             "%+.1f%%" % (100 * (s2 - 1)) if s2 is not None else "-",
             "%+.1f%%" % (100 * (s3 - 1)) if s3 is not None else "-",
             "держится" if okk else ("НЕ ДЕРЖИТСЯ" if good else "нет руки")))

    text = "\n".join(L)
    out = os.path.join(ROOT, "docs", "reports", "T393_deep_target.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    print(text)
    print("[t393] ->", out)
    return 0


def self_test() -> int:
    ok = True
    base = {
        "take_proffit_base_pips_buy": 3, "take_proffit_base_pips_sell": 35,
        "take_proffit_level1_base_buy": 2, "take_proffit_level1_base_sell": 0,
        "take_proffit_level1_corr_base_buy": -1,
        "take_proffit_level1_corr_base_sell": -1,
        "take_proffit_level2_base_buy": 0, "take_proffit_level2_base_sell": 0,
        "take_proffit_level2_corr_base_buy": 0, "take_proffit_level2_corr_base_sell": 0,
        "grid_step_base_pips_buy": 14, "grid_step_base_pips_sell": 41,
        "grid_add_pips_base_buy": 13, "grid_add_pips_base_sell": 8,
        "grid_level_base_buy": 6, "grid_level_base_sell": 6,
        "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15,
        "lots_base_buy": 0.01, "lots_base_sell": 0.01,
        "max_lot_base_buy": 8.72, "max_lot_base_sell": 12.65,
        "spread_pad_pips": 0.30,
    }
    # 1. ГЛУБОКАЯ ЦЕЛЬ РАСТЁТ С d МОНОТОННО НА ЖИВОЙ СТОРОНЕ - ради этого ось
    #    сделана прибавкой, а не множителем. Проверять надо ИМЕННО живую
    #    сторону: deepest_target берёт МИНИМУМ по сторонам, и он упирается в
    #    константу мёртвой стороны - самотест это и поймал 21.09, утверждение
    #    было неверным, а прибор прав.
    def per_side(cfg0, side):
        n = int(T379._g(cfg0, "max_open_orders_base", side) or 0)
        return [T379.tp_target(shift_corr(cfg0, d), side, n) for d in (-1, 0, 1, 2)]

    for cfg0, lab in ((base, "отрицательная поправка"), (None, "положительная")):
        if cfg0 is None:
            cfg0 = dict(base)
            cfg0["take_proffit_level1_corr_base_buy"] = 2
        v = per_side(cfg0, "buy")
        if v != sorted(v) or len(set(v)) != 4:
            print("САМОТЕСТ 1 ПРОВАЛ (%s): цель не монотонна по d" % lab, v)
            ok = False
    # 1b. а МЁРТВАЯ сторона обязана стоять на месте при любом d
    dead = [T379.tp_target(shift_corr(base, d), "sell",
                           int(base["max_open_orders_base_sell"])) for d in (-1, 0, 1, 2)]
    if len(set(dead)) != 1:
        print("САМОТЕСТ 1b ПРОВАЛ: мёртвая сторона поехала", dead)
        ok = False
    # 2. МЁРТВАЯ сторона не трогается: у sell порог 0, поправка в формулу не входит
    s = shift_corr(base, 2)
    if s["take_proffit_level1_corr_base_sell"] != base["take_proffit_level1_corr_base_sell"]:
        print("САМОТЕСТ 2 ПРОВАЛ: тронута мёртвая сторона")
        ok = False
    if s["take_proffit_level1_corr_base_buy"] != 1.0:
        print("САМОТЕСТ 2b ПРОВАЛ: живая сторона не сдвинулась", s["take_proffit_level1_corr_base_buy"])
        ok = False
    # 3. ПОДСАЖЕННАЯ ПОЛОМКА: ни одна рука не смеет тронуть геометрию
    arms, _dr = arms_for(base)
    for name, cfg in arms.items():
        if name.startswith("lot_x"):
            continue
        for side in ("buy", "sell"):
            if abs(T379.reach(cfg, side) - T379.reach(base, side)) > 1e-9:
                print("САМОТЕСТ 3 ПРОВАЛ: %s сдвинула дальнобойность %s" % (name, side))
                ok = False
            for f in ("max_open_orders_base", "grid_step_base_pips", "lots_base"):
                k = "%s_%s" % (f, side)
                if cfg.get(k) != base.get(k):
                    print("САМОТЕСТ 3b ПРОВАЛ: %s тронула %s" % (name, k))
                    ok = False
    # 4. ГРАНИЦА по здравому смыслу отсекает руку с бездонной целью
    deep = dict(base)
    deep["take_proffit_level1_corr_base_buy"] = -20
    _a, dr = arms_for(deep)
    if not dr:
        print("САМОТЕСТ 4 ПРОВАЛ: бездонная цель не отсеяна, %s"
              % [deepest_target(shift_corr(deep, d)) for d in BAND])
        ok = False
    # 5. flat100 из T-390 есть частный случай d = -corr, и это надо уметь показать
    flat = T390.T388.flat_tier(base)
    d_equiv = shift_corr(base, 1)      # corr -1 -> 0
    if T379.tp_target(flat, "buy", 12) != T379.tp_target(d_equiv, "buy", 12):
        print("САМОТЕСТ 5 ПРОВАЛ: d=-corr не совпал с flat100",
              T379.tp_target(flat, "buy", 12), T379.tp_target(d_equiv, "buy", 12))
        ok = False
    # 6. лотовые руки на месте и трогают только объём
    if "lot_x2" not in arms or arms["lot_x2"]["lots_base_buy"] != 0.02:
        print("САМОТЕСТ 6 ПРОВАЛ: лотовой руки нет или она неверна")
        ok = False
    print("САМОТЕСТ T-393:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol")
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--fill", action="store_true")
    ap.add_argument("--remote-max-workers", type=int, default=8)
    ap.add_argument("--uncertified", action="store_true")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.summary:
        return summary(a.profile)
    if not a.symbol:
        print("нужен --symbol (ноги: %s)" % ", ".join(LEGS))
        return 2
    if a.plan:
        return plan(a.symbol, a.profile)
    if a.run or a.fill:
        return run(a.symbol, a.profile, a.remote_max_workers)
    print("укажи --plan, --run или --self-test")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
