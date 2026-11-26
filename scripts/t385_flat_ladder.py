# -*- coding: utf-8 -*-
"""T-385: РОВНАЯ ЛЕСТНИЦА КАК КАПИТАЛЬНЫЙ РЫЧАГ - полоса по ДОЛЕ РОСТА шага при
постоянной дальнобойности.

ОТКУДА ВЗЯЛОСЬ. Поле T-379 строилось про разрешение и дальнобойность, а
систематически снижала требование к капиталу совсем другая рука: flat_k1 - рост
шага занулён, дальнобойность добрана РОВНЫМ шагом, число колен то же. Пол вниз на
4 ногах из 5, парных побед 2 из 5 - больше, чем у любой другой руки поля.

ПОЧЕМУ ЭТО ПРАВДОПОДОБНО. Рост шага велик во ВСЕХ наших конфигах: у чемпиона
AUDCAD из 911 пипсов дальнобойности 715, то есть 78%, даёт именно рост. Причина
историческая - пока потолок колен приколочен к 15, рост шага был ЕДИНСТВЕННЫМ
способом достать далеко. T-379 измерил, что отпускать потолок незачем (доход вниз
на 5 ногах из 5), а дальнобойность добирается ровным шагом при тех же 15 коленах.
Значит рост шага перестал быть вынужденным и обязан окупаться сам.

ЧТО ЗДЕСЬ ОСЬ. Доля роста g: grid_add_pips умножается на g, а базовый шаг
подбирается перебором по целым так, чтобы дальнобойность сошлась с контролем.
g = 1.0 есть контроль, g = 0.0 есть ровная лестница. Полоса, а не выключатель:
flat_k1 давала только концы, и по двум точкам немонотонность не видна.

ЧЕГО ЭТА ПОЛОСА НЕ СОХРАНЯЕТ, И ЭТО НАЗВАНО ДО ПРОГОНА. Колена физически
переезжают по цене, поэтому на одном и том же расстоянии цены корзина стоит на
другом колене и читает с ярусной схемы другую цель выхода. Это САМ РЫЧАГ, а не
артефакт (в отличие от T-379, где номера колен умножались искусственно при тех же
ценах), но на ногах с наклонной схемой два эффекта складываются. Поэтому первой
идёт AUDCAD: у неё ярусная схема плоская и сдвиг цели выхода равен нулю на всей
полосе - вердикт там нельзя списать на долг T-384.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t379_resolution_sweep as T379           # noqa: E402
import t362_surrender_sweep as T362            # noqa: E402

DATE_FROM, DATE_TO = T379.DATE_FROM, T379.DATE_TO
DEPOSIT = T379.DEPOSIT
STUDY = "t385_flat_ladder"

#: доли роста шага; 1.0 - это контроль и отдельной рукой не ставится
FRACTIONS = (0.0, 0.25, 0.5, 0.75)
#: поля роста шага - именно они умножаются на долю
GROWTH_FIELDS = ("grid_add_pips_base", "grid_level2_add_pips_base")
DEVIATION_MAX = T379.DEVIATION_MAX


def arm_name(g: float) -> str:
    return "g%03d" % int(round(g * 100))


def growth_arm(base: dict, g: float) -> dict:
    """Доля роста g при сохранённой дальнобойности.

    Порядок важен: сначала ужимается рост, потом ПОДБИРАЕТСЯ целый базовый шаг
    под известную заранее цель (дальнобойность контроля). Подгонки под ИСХОД
    здесь нет - цель известна до прогона, как и в T-379.
    """
    a = dict(base)
    for side in ("buy", "sell"):
        for f in GROWTH_FIELDS:
            key = "%s_%s" % (f, side)
            v = a.get(key)
            if v:
                a[key] = max(0, int(round(float(v) * g)))
    for side in ("buy", "sell"):
        a = T379.fit_step(base, a, side)
    return a


def arms_for(base: dict) -> dict:
    out = {"control": dict(base)}
    for g in FRACTIONS:
        out[arm_name(g)] = growth_arm(base, g)
    return out


def catalog(symbol: str, profile: str = "robo") -> str:
    return os.path.join(ROOT, "run_catalog",
                        "T385_FLAT_%s" % symbol.upper()
                        + ("" if profile == "robo" else "_%s" % profile.upper()))


def jobs_for(symbol: str, profile: str = "robo", strict: bool = True) -> dict:
    base = T362.base_config(symbol, profile)
    pad = float(base.get("spread_pad_pips") or 0.0)
    out = {}
    for name, cfg in arms_for(base).items():
        if name == "control":
            out[name] = cfg
            continue
        d = T379.deviation(base, cfg)
        if strict and d > DEVIATION_MAX:
            print("[t385] %s %s: пропущена - дальнобойность уехала на %.1f%%"
                  % (symbol, name, 100.0 * d), flush=True)
            continue
        # ПОЛ РАЗРЕШЕНИЯ наследуется от T-379. Здесь шаг РАСТЁТ, а не мельчает,
        # поэтому нарушить пол трудно - но проверка стоит, потому что ворота,
        # которых нет, однажды пропустят именно тот случай, ради которого их
        # ставили.
        thin = T379.below_floor(cfg, pad)
        if strict and thin:
            side, s, floor = thin[0]
            print("[t385] %s %s: пропущена - шаг %.0f на стороне %s ниже пола %.1f"
                  % (symbol, name, s, side, floor), flush=True)
            continue
        out[name] = cfg
    return out


def plan(symbol: str, profile: str) -> int:
    base = T362.base_config(symbol, profile)
    j = jobs_for(symbol, profile)
    print("[t385] %s: рук %d -> %s" % (symbol, len(j), catalog(symbol, profile)))
    print("   %-8s %9s %9s %8s %9s %9s %8s"
          % ("рука", "дальн.buy", "дальн.sell", "откл.", "шаг.buy", "шаг.sell",
             "цель"))
    for k in sorted(j):
        cfg = j[k]
        print("   %-8s %9.0f %9.0f %7.1f%% %9s %9s %7.1f"
              % (k, T379.reach(cfg, "buy"), T379.reach(cfg, "sell"),
                 100.0 * T379.deviation(base, cfg),
                 cfg.get("grid_step_base_pips_buy"),
                 cfg.get("grid_step_base_pips_sell"),
                 max(T379.tp_shift(base, cfg, "buy"),
                     T379.tp_shift(base, cfg, "sell"))))
    print("ЦЕЛЬ - сдвиг цели выхода в пипсах на том же расстоянии цены. Здесь это")
    print("САМ РЫЧАГ (колена переезжают по цене), а не артефакт нумерации, как было")
    print("в T-379. Но на ноге с плоской ярусной схемой он равен нулю, и такая нога")
    print("судит рычаг начисто - потому AUDCAD и стоит первой.")
    return 0


def run(symbol: str, profile: str, remote_max_workers: int) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    import farm_cache_warm as FW

    j = jobs_for(symbol, profile)
    if len(j) < 2:
        print("[t385] %s: рук меньше двух - нога пропущена" % symbol)
        return 0
    cat = catalog(symbol, profile)
    widest = sorted(k for k in j if k != "control")[0]
    EM.check_or_die(
        j["control"], j[widest],
        ["grid_add_pips_*", "grid_level2_add_pips_*", "grid_step_base_pips_*"],
        mode=os.environ.get("NEVOD_MANIFEST_MODE", "warn"),
        task="T-385", catalog=cat, legs=[symbol.upper()],
        legs_measure="одна нога, названа ключом --symbol",
        recipe={"window": "%s..%s" % (DATE_FROM, DATE_TO), "deposit": DEPOSIT,
                "profile": profile,
                "objective": "доля роста шага при постоянной дальнобойности"})
    print("[t385] %s: %d рук -> %s" % (symbol, len(j), cat), flush=True)
    ok_warm, lines = FW.warm(symbol.upper(), DATE_FROM, DATE_TO)
    for l in lines:
        print("[прогрев] %s" % l, flush=True)
    res, fail = dispatch_configs(
        STUDY, j, symbol.upper(), DATE_FROM, DATE_TO, T362.flags(), cat,
        mem_per_worker_mb=mem_per_worker_for(symbol.upper(), DATE_FROM, DATE_TO),
        local_per_worker_gb=3.0, local_cap=0,
        job_timeout=14400, allow_local_fallback=False,
        remote_max_workers=remote_max_workers)
    return study_exit(STUDY, res, fail)


def report(symbol: str, profile: str = "robo") -> int:
    from edge_columns import card_cycles
    from verdict_table import render
    cat = catalog(symbol, profile)
    rows = T362._rows(cat)
    if not rows:
        print("[t385] карточек нет: %s" % cat)
        return 1
    lawful = set(jobs_for(symbol, profile))
    rows = [r for r in rows if r[0] in lawful]
    if not any(n == "control" for n, _m, _c in rows):
        print("[t385] нет руки control - парный вердикт невозможен")
        return 1
    full = [(n, m, card_cycles(card)) for n, m, card in rows]
    print(render(full, DATE_TO, DEPOSIT,
                 title="T-385 ДОЛЯ РОСТА ШАГА: %s, %s..%s, депозит %d"
                       % (symbol, DATE_FROM, DATE_TO, DEPOSIT)), end="")
    print()
    arms = jobs_for(symbol, profile)
    ref_cap = T379._cap_of(arms["control"])
    print("ГЛУБИНА, ОБОРОТ И ВИСЯКИ:")
    print("   %-8s %5s %5s %10s %7s %14s"
          % ("рука", "кап", "макс", "ордеров", "x контр", "висяков >720ч"))
    d_by = {}
    for name, _m, card in sorted(rows, key=lambda r: r[0]):
        d_by[name] = T379.depth_and_hang(card_cycles(card),
                                         T379._cap_of(arms[name]), ref_cap)
    ctrl = (d_by.get("control") or {}).get("orders") or 0
    for name in sorted(d_by):
        d = d_by[name]
        print("   %-8s %5d %5d %10d %7.2f %7d (%5.2f%%)"
              % (name, d["cap"], d["max"], d["orders"],
                 (d["orders"] / ctrl) if ctrl else 0.0,
                 d["hang"], 100.0 * d["hang_share"]))
    print("ОБОРОТ СЧИТАЕТСЯ ОРДЕРАМИ: колонка 'сделок' денежной таблицы равна числу")
    print("КОРЗИН, и для рычага, меняющего геометрию лестницы, читается наоборот.")
    print()
    # ПОЛОСА ПЕЧАТАЕТСЯ ПО ВОЗРАСТАНИЮ ДОЛИ РОСТА, а не по величине метрики:
    # предсказание T-385 говорит про МОНОТОННОСТЬ, и увидеть её можно только в
    # порядке оси. Таблица выше отсортирована по деньгам и для этого не годится.
    band = {r["arm"]: r for r in
            [T379.parse_verdict_line(l)
             for l in render(full, DATE_TO, DEPOSIT, title="x").splitlines()]
            if r}
    print("ПОЛОСА ПО ДОЛЕ РОСТА (то, ради чего прибор написан), в порядке оси:")
    print("   %-8s %10s %10s %10s %10s  %s"
          % ("доля", "дох/пол", "d доход%", "d пол%", "ордеров", "вердикт"))
    for g in sorted(FRACTIONS) + [1.0]:
        name = "control" if g == 1.0 else arm_name(g)
        d = d_by.get(name)
        if name == "control":
            print("   %-8s %10s %10s %10s %10d  %s"
                  % ("1.00 контр", "-", "-", "-", ctrl, "-"))
            continue
        r = band.get(name)
        if r is None or d is None:
            print("   %-8s карточки нет" % ("%.2f" % g))
            continue
        print("   %-8s %10s %10s %10s %10d  %s"
              % ("%.2f" % g, r["ratio"], r["d_income"], r["d_floor"],
                 d["orders"], r["verdict"]))
    print("ЧИТАТЬ ТАК: доля 1.00 есть контроль (рост шага как у чемпиона), 0.00 -")
    print("ровная лестница. ПРЕДСКАЗАНИЕ T-385: полоса немонотонна по доходу, оптимум")
    print("не на нуле, а пол падает МОНОТОННО с уменьшением доли роста. Монотонность")
    print("пола - прямое следствие заявленного механизма; если её нет, механизм")
    print("назван неверно, и объяснять падение пола надо иначе.")
    return 0


def self_test() -> int:
    bad = []
    base = {}
    for side in ("buy", "sell"):
        base["grid_step_base_pips_%s" % side] = 14
        base["grid_add_pips_base_%s" % side] = 13
        base["grid_level_base_%s" % side] = 6
        base["grid_level2_start_base_%s" % side] = 0
        base["grid_level2_add_pips_base_%s" % side] = 0
        base["mult_start_base_%s" % side] = 4
        base["multi_lots_level2_start_base_%s" % side] = 9
        base["max_open_orders_base_%s" % side] = 15
        base["max_lot_base_%s" % side] = 8.72

    a = arms_for(base)

    # 1. ГЛАВНЫЙ ИНВАРИАНТ: КАЖДАЯ рука сохраняет дальнобойность. Без этого
    #    полоса меряет достижимость, а не форму.
    for name, cfg in a.items():
        d = T379.deviation(base, cfg)
        if d > DEVIATION_MAX:
            bad.append("рука %s не сохранила дальнобойность: %.1f%%" % (name, 100.0 * d))

    # 2. КОНЦЫ ПОЛОСЫ ДЕЛАЮТ ИМЕННО ТО, ЧТО ОБЕЩАЮТ
    if a["g000"]["grid_add_pips_base_buy"] != 0:
        bad.append("g000 не занулила рост шага: %s" % a["g000"]["grid_add_pips_base_buy"])
    if a["g000"]["grid_step_base_pips_buy"] <= base["grid_step_base_pips_buy"]:
        bad.append("ровная лестница обязана ПОДНЯТЬ базовый шаг, иначе дальнобойность не добрать")
    if a["g075"]["grid_add_pips_base_buy"] != 10:      # round(13 * 0.75)
        bad.append("доля 0.75 посчитана неверно: %s" % a["g075"]["grid_add_pips_base_buy"])

    # 3. ЧИСЛО КОЛЕН НЕ ТРОГАЕТСЯ - в этом вся разница с T-379, и если полоса
    #    начнёт его двигать, она перестанет быть осью ФОРМЫ
    for name, cfg in a.items():
        if cfg["max_open_orders_base_buy"] != 15:
            bad.append("рука %s тронула потолок колен: %s"
                       % (name, cfg["max_open_orders_base_buy"]))
        if cfg["max_lot_base_buy"] != base["max_lot_base_buy"]:
            bad.append("рука %s тронула лотовый кап" % name)

    # 4. ПОЛОСА МОНОТОННА ПО БАЗОВОМУ ШАГУ: чем меньше доля роста, тем выше
    #    базовый шаг. Немонотонность здесь означала бы сбой подгонки.
    steps = [a[arm_name(g)]["grid_step_base_pips_buy"] for g in sorted(FRACTIONS)]
    if steps != sorted(steps, reverse=True):
        bad.append("базовый шаг немонотонен по доле роста: %s" % steps)

    # 5. ПОДСУНУТАЯ ПОЛОМКА: забыть подгонку шага - дальнобойность обязана
    #    уехать, и сторож обязан это увидеть. Именно ради этой проверки полоса
    #    и держит fit_step, а не делит рост "на глазок".
    broken = dict(base)
    for side in ("buy", "sell"):
        broken["grid_add_pips_base_%s" % side] = 0
    if T379.deviation(base, broken) <= DEVIATION_MAX:
        bad.append("занулённый рост БЕЗ подгонки шага не поймался - проверка пуста")

    # 6. ИМЕНА РУК НЕ СХЛОПЫВАЮТСЯ
    names = {arm_name(g) for g in FRACTIONS}
    if len(names) != len(FRACTIONS):
        bad.append("имена рук схлопываются: %d против %d" % (len(names), len(FRACTIONS)))
    if "control" in names:
        bad.append("рука полосы названа как контроль")

    if bad:
        print("САМОПРОВЕРКА t385_flat_ladder: ПРОВАЛ")
        for x in bad:
            print("  * %s" % x)
        return 1
    print("САМОПРОВЕРКА t385_flat_ladder: OK (дальнобойность держат все руки, "
          "колена и кап не тронуты, забытая подгонка шага ловится)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol")
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--remote-max-workers", type=int, default=16)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.symbol:
        ap.error("нужен --symbol")
    if a.report:
        return report(a.symbol, a.profile)
    if a.run:
        return run(a.symbol, a.profile, a.remote_max_workers)
    return plan(a.symbol, a.profile)


if __name__ == "__main__":
    raise SystemExit(main())
