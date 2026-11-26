# -*- coding: utf-8 -*-
"""T-373: порог сжатия цели МЕЛКИМ ШАГОМ - какого масштаба обрыв.

ЗАЧЕМ. На CADCHF (20.09) рычаг оказался НЕ МОНОТОНЕН по порогу: на одной и той
же стороне BUY порог 336 ч даёт +81 дохода при поле -1.1%, порог 720 ч даёт
+20, а порог 168 ч уводит ногу из +2993 в -10639, поднимает пол в 7.2 раза
(2371 -> 17093), оставляет 355 циклов из 1732 и держит на конец окна корзину
возрастом 1346 суток. Правило выхода САМО породило висяк вчетверо длиннее тех,
которые оно лечит.

Пока неизвестно главное: обрыв - это ОДНА точка или целая область. От этого
зависит, можно ли вообще рекомендовать порог: если соседние пороги расходятся
на порядки, то всякая рука, чей порог не проверен прогоном, есть выбор вслепую,
и это ограничение ложится на ВСЕ наши полосы, включая победы T-365.

ДОЛЯ СЖАТИЯ НЕ БЕРЁТСЯ В ОСЬ, И ЭТО ИЗМЕРЕНО, А НЕ УПУЩЕНО: на CADCHF руки
f0.5 и f0.8 вышли ПОБАЙТНО одинаковыми на всех трёх порогах (3074/2346 на 336,
3013/2362 на 720, -10639/17093 на 168). Значит доля там инертна - цель уже
упёрта в пол безубытка (tick_core._scaled_tp_price берёт max(0, ...)), и
единственная действующая ручка это порог. Ось доли добавила бы вдвое заданий
ради побайтных копий.

ПРИБОР НЕ ТРОГАЕТ ПРОВЕРЕННЫЙ ДРАЙВЕР: t365_perside_sweep отработал кампанию на
пяти ногах и на CADCHF, и править его ради одной оси незачем. Здесь только свой
набор рук поверх его же функций.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t362_surrender_sweep as T362           # noqa: E402
import t365_perside_sweep as PS               # noqa: E402

# pad:ok - the base config comes from T362.base_config(symbol, profile), which lays book_pad(symbol, profile) into the config itself (t362_surrender_sweep.py, the line that sets
# spread_pad_pips): the pad is INHERITED here, not missing; every arm is a copy of that base, so control and arms are judged in the same cost world (07.10, the audit could not see through the import)

DATE_FROM, DATE_TO = PS.DATE_FROM, PS.DATE_TO
DEPOSIT = PS.DEPOSIT
STUDY = "t373_cliff"

SIDE = "buy"          # сторона, на которой найден обрыв
FRAC = 0.5            # доля инертна (см. докстринг), берётся одна
#: лестница порогов: гуще всего между 168 (провал) и 336 (выигрыш)
#: 252 и 258 добавлены 20.09 ПОСЛЕ того, как T-378 назвал механизм обрыва:
#: контроль и рука h240 расходятся ровно в двух циклах, и фатальная корзина
#: (открыта 2022-11-07T03:00:00) в нетронутом виде живёт 255.12283 ч. Если
#: граница есть просто её жизнь, то 252 обязан дать катастрофу, а 258 - норму.
AGES = (96, 120, 144, 168, 180, 192, 204, 216, 240, 252, 258, 264, 288, 312,
        336, 432, 576, 720)
MIN_FIRES = 3


def arm_name(age: int) -> str:
    return "h%d" % age


def jobs_for(symbol: str, side: str = SIDE, profile: str = "robo") -> dict:
    base = T362.base_config(symbol, profile)
    out = {"control": dict(base)}
    for age in AGES:
        nf = PS.fires_at_side(symbol, side, float(age))
        if nf < MIN_FIRES:
            print("[t373] %s %s: возраст %d ч пропущен - доживает %d корзин"
                  % (symbol, side, age, nf), flush=True)
            continue
        out[arm_name(age)] = PS.set_side(base, side, age, FRAC)
    return out


def catalog(symbol: str, side: str, profile: str = "robo") -> str:
    name = "T373_CLIFF_%s_%s" % (symbol.upper(), side.upper())
    if (profile or "robo").lower() != "robo":
        name += "_%s" % profile.upper()
    return os.path.join(ROOT, "run_catalog", name)


def plan(symbol: str, side: str, profile: str) -> int:
    j = jobs_for(symbol, side, profile)
    print("[t373] %s %s: рук %d -> %s"
          % (symbol, side, len(j), catalog(symbol, side, profile)))
    for k in sorted(j, key=lambda x: (x != "control", x)):
        if k == "control":
            print("   %-10s %s" % (k, "-"))
            continue
        age = float(k[1:])
        print("   %-10s доживает %d корзин"
              % (k, PS.fires_at_side(symbol, side, age)))
    return 0


def run(symbol: str, side: str, profile: str, remote_max_workers: int) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    import farm_cache_warm as FW

    j = jobs_for(symbol, side, profile)
    cat = catalog(symbol, side, profile)
    widest = sorted(k for k in j if k != "control")[0]
    EM.check_or_die(
        j["control"], j[widest],
        ["take_profit_decay_after_hours_base_*", "take_profit_decay_frac_base_*"],
        mode=os.environ.get("NEVOD_MANIFEST_MODE", "warn"),
        task="T-373", catalog=cat, legs=[symbol.upper()],
        legs_measure="одна нога, одна сторона; ось - ТОЛЬКО порог",
        recipe={"window": "%s..%s" % (DATE_FROM, DATE_TO), "deposit": DEPOSIT,
                "profile": profile,
                "objective": "масштаб обрыва по порогу сжатия цели"})
    print("[t373] %s %s: %d рук -> %s" % (symbol, side, len(j), cat), flush=True)
    ok_warm, lines = FW.warm(symbol.upper(), DATE_FROM, DATE_TO)
    for l in lines:
        print("[прогрев] %s" % l, flush=True)
    if not ok_warm:
        print("[t373] ПРОГРЕВ НЕ ПРОШЁЛ - отказы по данным теперь ожидаемы",
              flush=True)
    res, fail = dispatch_configs(
        STUDY, j, symbol.upper(), DATE_FROM, DATE_TO, T362.flags(), cat,
        mem_per_worker_mb=mem_per_worker_for(symbol.upper(), DATE_FROM, DATE_TO),
        local_per_worker_gb=3.0, local_cap=0,
        job_timeout=14400, allow_local_fallback=False,
        remote_max_workers=remote_max_workers)
    return study_exit(STUDY, res, fail)


def report(symbol: str, side: str, profile: str = "robo") -> int:
    from edge_columns import card_cycles
    from verdict_table import render
    cat = catalog(symbol, side, profile)
    rows = T362._rows(cat)
    if not rows:
        print("[t373] карточек нет: %s" % cat)
        return 1
    if not any(n == "control" for n, _m, _c in rows):
        print("[t373] нет руки control - парный вердикт невозможен")
        return 1
    full = [(n, m, card_cycles(card)) for n, m, card in rows]
    print(render(full, DATE_TO, DEPOSIT,
                 title="T-373 ОБРЫВ ПО ПОРОГУ: %s сторона %s, доля %g, %s..%s, депозит %d"
                       % (symbol, side, FRAC, DATE_FROM, DATE_TO, DEPOSIT)), end="")
    print()
    # ЛЕСТНИЦА ПО ВОЗРАСТАНИЮ ПОРОГА - главное, ради чего прибор и написан:
    # таблица вердикта сортирует по доходу на пол, и соседство порогов в ней не
    # видно, а весь вопрос именно в соседстве.
    by = {}
    for n, m, card in rows:
        if n == "control":
            continue
        try:
            by[int(n[1:])] = m
        except ValueError:
            continue
    ctl = [m for n, m, _c in rows if n == "control"][0]
    base = float(ctl.get("net_profit_liquidation") or 0.0)
    print("ПОРОГ ПО ВОЗРАСТАНИЮ (то, ради чего прибор и написан):")
    print("   %-8s %12s %12s %10s" % ("порог", "ликвидация", "d доход", "циклов"))
    print("   %-8s %12.0f %12s %10s"
          % ("контроль", base, "-", int(ctl.get("trades") or 0)))
    for age in sorted(by):
        m = by[age]
        v = float(m.get("net_profit_liquidation") or 0.0)
        print("   %-8d %12.0f %+12.0f %10d"
              % (age, v, v - base, int(m.get("trades") or 0)))
    return 0


def self_test() -> int:
    bad = []
    # 1. ОСЬ ТОЛЬКО ПОРОГ: доля одна, имена рук различимы и разбираются обратно
    names = {arm_name(a) for a in AGES}
    if len(names) != len(AGES):
        bad.append("имена рук схлопываются: %d против %d" % (len(names), len(AGES)))
    for a in AGES:
        if int(arm_name(a)[1:]) != a:
            bad.append("имя руки %r не разбирается обратно" % arm_name(a))
    # 2. ЛЕСТНИЦА ГУЩЕ ТАМ, ГДЕ ОБРЫВ: между 168 и 336 шагов должно быть больше,
    #    чем в такой же по ширине полосе выше
    dense = [a for a in AGES if 168 <= a <= 336]
    sparse = [a for a in AGES if 336 < a <= 504]
    if len(dense) <= len(sparse):
        bad.append("лестница не сгущена там, где обрыв: %d против %d"
                   % (len(dense), len(sparse)))
    # 3. ВЗВОД ИДЁТ НА ОДНУ СТОРОНУ - иначе прибор мерит не то, что найдено
    fake = {"take_profit_decay_after_hours_base_buy": 0.0,
            "take_profit_decay_after_hours_base_sell": 0.0,
            "take_profit_decay_frac_base_buy": 0.0,
            "take_profit_decay_frac_base_sell": 0.0}
    got = PS.set_side(fake, SIDE, 168.0, FRAC)
    if got["take_profit_decay_after_hours_base_sell"] != 0.0:
        bad.append("взвод протёк на вторую сторону")
    if got["take_profit_decay_after_hours_base_buy"] != 168.0:
        bad.append("взвод не встал на свою сторону")
    # 4. ПОРОГ, ДО КОТОРОГО НЕ ДОЖИВАЕТ КОРЗИНА, В ПОЛЕ НЕ СТАВИТСЯ (урок T-351:
    #    такая рука выходит бит в бит равной контролю за полноценное задание)
    if MIN_FIRES < 1:
        bad.append("сторож непустоты отключён")
    if bad:
        print("САМОПРОВЕРКА t373_cliff_sweep: ПРОВАЛ")
        for x in bad:
            print("  * %s" % x)
        return 1
    print("САМОПРОВЕРКА t373_cliff_sweep: OK (ось только порог, лестница сгущена "
          "у обрыва, взвод не течёт на вторую сторону)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol", default="CADCHF")
    ap.add_argument("--side", default=SIDE, choices=("buy", "sell"))
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--remote-max-workers", type=int, default=16)
    ap.add_argument("--uncertified", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        return report(a.symbol, a.side, a.profile)
    if a.run:
        return run(a.symbol, a.side, a.profile, a.remote_max_workers)
    return plan(a.symbol, a.side, a.profile)


if __name__ == "__main__":
    sys.exit(main())
