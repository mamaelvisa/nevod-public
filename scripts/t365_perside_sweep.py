# -*- coding: utf-8 -*-
"""T-365: сжатие цели с возрастом, взведённое НА ОДНУ СТОРОНУ.

ЗАЧЕМ ОТДЕЛЬНОЕ ПОЛЕ, А НЕ ПОВТОР T-362. Кампания T-362 (20.09, 90 заданий)
взводила рычаг ПО КОНФИГУ: take_profit_decay_after_hours_base_buy и _base_sell
менялись вместе. А T-361 предписывал порог по СТОРОНЕ, и предписание было
записано до кампании и не выполнено. Цена ошибки видна числом на GBPCHF: её
buy - самая богатая сторона корпуса (итог 23959) при НАИМЕНЬШЕМ признаке
токсичности (1.4), её sell - 1383 при 13.1. Взводя рычаг на обе стороны сразу,
кампания резала цель здоровой богатой стороне ради больной бедной, и доход
ноги упал во всех тринадцати руках, от -6.9% до -39.3%. Выигрыш на sell, если
он там есть, в такой постановке принципиально ненаблюдаем.

ЧЕМ ЭТО ПОЛЕ ОТВЕЧАЕТ НА ГЛАВНЫЙ ВОПРОС. Здесь рычаг взводится ровно на одну
сторону, а вторая остаётся нетронутой. Значит у каждой ноги есть две руки
одного и того же порога - на БОЛЬНОЙ стороне и на ЗДОРОВОЙ. Контрольная рука
не пристраивается сбоку, она встроена в конструкцию: если выигрыш на здоровой
стороне такой же, как на больной, то признак токсичности не управляет ничем и
вся конструкция T-361 держится на совпадении.

ПОРОГИ И ДОЛИ СУЖЕНЫ ПО ИЗМЕРЕНИЮ, А НЕ ПО ВКУСУ. T-362 показал, что на
четырёх ногах из пяти порог 96 ч и доля 1.0 - худшие концы обеих осей
(на AUDCAD доля 1.0 при 96 ч стоит -21.3% дохода и +49.1% пола). Поэтому
поле берёт {168, 336, 720} x {0.5, 0.8}. ИСКЛЮЧЕНИЕ - EURGBP: там всё
наоборот, верх полосы заняли короткий порог и ПОЛНОЕ сжатие, и там берутся
обе оси целиком. Это не подгонка под исход, а перенос измеренного механизма:
EURGBP buy несёт наибольший признак токсичности корпуса (44.8).
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t362_surrender_sweep as T362           # noqa: E402  корпус тот же

DATE_FROM, DATE_TO = T362.DATE_FROM, T362.DATE_TO
DEPOSIT = T362.DEPOSIT
STUDY = "t365_perside"

SIDES = ("buy", "sell")
WANT = {"buy": 1, "sell": -1}                 # направление цикла в карточке
CURVE_KEY = {"buy": "long", "sell": "short"}   # ключ почасовой кривой стороны в карточке (T-520, dw05-n3)
ARMS_AGE = (168, 336, 720)
ARMS_FRAC = (0.5, 0.8)
WIDE_AGE = (96, 168, 336, 720)                # для ноги, где измерено обратное
WIDE_FRAC = (0.5, 0.8, 1.0)
WIDE_LEGS = ("EURGBP",)
MIN_FIRES = 3


def axes_for(symbol: str) -> tuple:
    if symbol.upper() in WIDE_LEGS:
        return WIDE_AGE, WIDE_FRAC
    return ARMS_AGE, ARMS_FRAC


def arm_name(side: str, age: int, frac: float) -> str:
    return "dec_%s_h%d_f%g" % (side, age, frac)


def set_side(cfg: dict, side: str, age: float, frac: float) -> dict:
    """Взвести рычаг РОВНО НА ОДНОЙ стороне. Вторая обязана остаться как есть -
    это и есть вся суть задачи, поэтому самопроверка ловит нарушение."""
    assert side in SIDES, side
    out = dict(cfg)
    out["take_profit_decay_after_hours_base_%s" % side] = float(age)
    out["take_profit_decay_frac_base_%s" % side] = float(frac)
    return out


def _side_rows(symbol: str, side: str) -> list:
    import t361_toxic_exposure as TX
    from champions import champion_card
    from python_bridge.catalog import cardfile
    cyc = TX.cycles_of(cardfile.read_json(champion_card(symbol)))
    return TX.side_rows(cyc, WANT[side])


def fires_at_side(symbol: str, side: str, age: float) -> int:
    """Сколько корзин ЭТОЙ стороны доживает до возраста age.

    Считается ДО прогона и это оплачено дважды: в T-351 рука, до взвода которой
    корзина не доживает, вышла бит в бит равной контролю за полноценное задание
    фермы. Здесь риск выше, чем в T-362: там порог проверялся на двух сторонах
    сразу, и редкая сторона пряталась за частой.
    """
    return sum(1 for r in _side_rows(symbol, side) if r[2] > age)


def toxicity(symbol: str, side: str) -> float:
    """Признак T-361: во сколько раз сторона съедает сама себя.

    Отношение ставки по КОРОТКИМ корзинам к безусловной ставке стороны. Печатается
    в плане и в отчёте, чтобы предсказание (выигрыш там, где признак высок) можно
    было судить числом, а не на глаз. ВАЖНО: признак посчитан по деньгам окна,
    поэтому ОТБИРАТЬ по нему сторону нельзя без проверки переносимости. Здесь он
    не отбирает - руки ставятся на ОБЕ стороны каждой ноги, - а только называет,
    какая из двух больная. Это управление, а не отбор.
    """
    import t361_toxic_exposure as TX
    from champions import champion_card
    from python_bridge.catalog import cardfile
    card = cardfile.read_json(champion_card(symbol))
    rows = _side_rows(symbol, side)
    # T-520 (dw05-n3): the curve key is "long"/"short" (the card's own), not "buy"/"sell" -
    # with "buy" the curve was EMPTY (harmless only because rate_hi / rate do not read it)
    ep, val = TX.curves_of(card, CURVE_KEY[side])
    a = TX.judge_side(rows, ep, val)
    r = a.get("rate") or 0.0
    return (a.get("rate_hi") / r) if r > 0 else float("inf")


def jobs_for(symbol: str, mini: bool = False, profile: str = "robo") -> dict:
    base = T362.base_config(symbol, profile)
    ages, fracs = axes_for(symbol)
    out = {"control": dict(base)}
    for side in SIDES:
        for age in ages:
            nf = fires_at_side(symbol, side, float(age))
            if nf < MIN_FIRES:
                print("[t365] %s %s: возраст %d ч пропущен - доживает %d корзин "
                      "при пороге %d" % (symbol, side, age, nf, MIN_FIRES),
                      flush=True)
                continue
            for frac in fracs:
                out[arm_name(side, age, frac)] = set_side(base, side, age, frac)
    if mini:
        # МИНИ БЕРЁТ ПАРУ ОДНОГО ПОРОГА НА ДВУХ СТОРОНАХ, а не край полосы:
        # именно эта пара и есть вопрос задачи, и только на ней видно, что
        # стороны разошлись. Одна рука ответила бы "рычаг сработал" и не
        # ответила бы "стороны разные".
        keep = ["control"]
        for side in SIDES:
            nm = arm_name(side, 336, 0.5)
            if nm in out:
                keep.append(nm)
        out = {k: out[k] for k in keep}
    return out


def catalog(symbol: str, profile: str = "robo") -> str:
    name = "T365_PERSIDE_%s" % symbol.upper()
    if (profile or "robo").lower() != "robo":
        name += "_%s" % profile.upper()
    return os.path.join(ROOT, "run_catalog", name)


def plan(symbol: str, mini: bool, profile: str) -> int:
    j = jobs_for(symbol, mini, profile)
    print("[t365] %s: рук %d -> %s" % (symbol, len(j), catalog(symbol, profile)))
    for side in SIDES:
        print("   %s %-4s признак токсичности %.1f" % (symbol, side,
                                                       toxicity(symbol, side)))
    print("   %-22s %s" % ("рука", "корзин стороны доживает до взвода"))
    for k in sorted(j):
        if k == "control":
            print("   %-22s %s" % (k, "-"))
            continue
        _d, side, hh, _f = k.split("_")
        print("   %-22s %d" % (k, fires_at_side(symbol, side, float(hh[1:]))))
    return 0


def run(symbol: str, mini: bool, profile: str, remote_max_workers: int) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    import farm_cache_warm as FW

    j = jobs_for(symbol, mini, profile)
    cat = catalog(symbol, profile)
    widest = sorted(k for k in j if k != "control")[0]
    EM.check_or_die(
        j["control"], j[widest],
        ["take_profit_decay_after_hours_base_*", "take_profit_decay_frac_base_*"],
        mode=os.environ.get("NEVOD_MANIFEST_MODE", "warn"),
        task="T-365", catalog=cat, legs=[symbol.upper()],
        legs_measure="одна нога, названа ключом --symbol; наблюдений ДВА - стороны",
        recipe={"window": "%s..%s" % (DATE_FROM, DATE_TO), "deposit": DEPOSIT,
                "profile": profile,
                "objective": "цена сжатия цели, взведённого на ОДНУ сторону"})
    print("[t365] %s: %d рук -> %s" % (symbol, len(j), cat), flush=True)
    ok_warm, warm_lines = FW.warm(symbol.upper(), DATE_FROM, DATE_TO)
    for l in warm_lines:
        print("[прогрев] %s" % l, flush=True)
    if not ok_warm:
        print("[t365] ПРОГРЕВ НЕ ПРОШЁЛ - подача идёт, но отказы по данным теперь "
              "ожидаемы и это их причина", flush=True)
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
        print("[t365] карточек нет: %s" % cat)
        return 1
    if not any(n == "control" for n, _m, _c in rows):
        print("[t365] в каталоге НЕТ руки control - парный вердикт невозможен")
        return 1
    full = [(n, m, card_cycles(card)) for n, m, card in rows]
    print(render(full, DATE_TO, DEPOSIT,
                 title="T-365 СЖАТИЕ ЦЕЛИ НА ОДНОЙ СТОРОНЕ: %s, %s..%s, депозит %d"
                       % (symbol, DATE_FROM, DATE_TO, DEPOSIT)), end="")
    print()
    print("ЧИТАТЬ ТАК. Рычаг взведён РОВНО НА ОДНОЙ стороне, вторая нетронута.")
    for side in SIDES:
        print("  %s %-4s признак токсичности T-361: %.1f" % (symbol, side,
                                                             toxicity(symbol, side)))
    print("КОНТРОЛЬ ВСТРОЕН В КОНСТРУКЦИЮ, а не пристроен сбоку: руки одного")
    print("порога на больной и на здоровой стороне сравниваются между собой. Если")
    print("выигрыш одинаков, признак токсичности не управляет ничем, и это")
    print("отрицательный результат для всей конструкции T-361, а не мелочь.")
    print()
    print("ЧЕГО ЗДЕСЬ НЕТ: тупого закрытия по возрасту. Оно измерено в T-362 и")
    print("проиграло 20 руками из 20, уводя GBPCHF из +28864 в -8985 при росте")
    print("пола на 47.7..64.2%; повторять его по сторонам незачем.")
    return 0


def self_test() -> int:
    bad = []
    fake = {"lots_base_buy": 0.01, "spread_pad_pips": 0.3,
            "take_profit_decay_after_hours_base_buy": 0.0,
            "take_profit_decay_after_hours_base_sell": 0.0,
            "take_profit_decay_frac_base_buy": 0.0,
            "take_profit_decay_frac_base_sell": 0.0}

    # 1. ГЛАВНЫЙ ИНВАРИАНТ ЗАДАЧИ: взвод одной стороны НЕ ТРОГАЕТ вторую.
    #    Ровно это нарушение и было в T-362, и оно стоило кампании.
    got = set_side(fake, "buy", 336.0, 0.5)
    if got.get("take_profit_decay_after_hours_base_buy") != 336.0:
        bad.append("рычаг не взвёлся на своей стороне")
    if got.get("take_profit_decay_after_hours_base_sell") != 0.0 or \
            got.get("take_profit_decay_frac_base_sell") != 0.0:
        bad.append("взвод стороны buy изменил сторону sell - это и есть дефект T-362")
    other = set_side(fake, "sell", 336.0, 0.5)
    if other.get("take_profit_decay_after_hours_base_buy") != 0.0:
        bad.append("взвод стороны sell изменил сторону buy")

    # 2. ровно два поля на руку, а не четыре
    diff = [k for k in got if got[k] != fake.get(k)]
    if sorted(diff) != ["take_profit_decay_after_hours_base_buy",
                        "take_profit_decay_frac_base_buy"]:
        bad.append("рука меняет не два поля, а %r" % sorted(diff))

    # 3. имена рук различимы
    names = {arm_name(s, a, f) for s in SIDES for a in WIDE_AGE for f in WIDE_FRAC}
    if len(names) != len(SIDES) * len(WIDE_AGE) * len(WIDE_FRAC):
        bad.append("имена рук схлопываются: %d против %d"
                   % (len(names), len(SIDES) * len(WIDE_AGE) * len(WIDE_FRAC)))

    # 4. имя руки разбирается обратно тем же способом, что в plan()
    for s in SIDES:
        nm = arm_name(s, 336, 0.5)
        p = nm.split("_")
        if len(p) != 4 or p[1] != s or p[2] != "h336":
            bad.append("имя руки %r не разбирается обратно" % nm)

    # 5. ось широкая только у названной ноги
    if axes_for("EURGBP") != (WIDE_AGE, WIDE_FRAC):
        bad.append("EURGBP не получил широкую ось")
    if axes_for("GBPCHF") != (ARMS_AGE, ARMS_FRAC):
        bad.append("узкая ось протекла на чужую ногу")
    if 96 in ARMS_AGE or 1.0 in ARMS_FRAC:
        bad.append("узкая ось несёт концы, забракованные в T-362")

    # 6. СТОРОНЫ НЕ ПЕРЕПУТАНЫ. Проверяется по опубликованной таблице T-361, где
    #    порядок сторон РАЗНЫЙ на двух ногах: у EURGBP больная buy (44.8 против
    #    5.3), у GBPCHF - sell (13.1 против 1.4). Перестановка WANT сломает
    #    ровно одну из двух проверок, поэтому берутся обе.
    try:
        if toxicity("EURGBP", "buy") <= toxicity("EURGBP", "sell"):
            bad.append("EURGBP: больной стороной вышла не buy - стороны перепутаны")
        if toxicity("GBPCHF", "sell") <= toxicity("GBPCHF", "buy"):
            bad.append("GBPCHF: больной стороной вышла не sell - стороны перепутаны")
        both = (fires_at_side("EURGBP", "buy", 168.0)
                + fires_at_side("EURGBP", "sell", 168.0))
        if both != T362.fires_at("EURGBP", 168.0):
            bad.append("счёт по сторонам не сходится с общим счётом T-362: "
                       "%d против %d" % (both, T362.fires_at("EURGBP", 168.0)))
    except Exception as e:
        bad.append("проверка сторон по карточкам не отработала: %s" % e)

    if bad:
        print("САМОПРОВЕРКА t365_perside_sweep: ПРОВАЛ")
        for b in bad:
            print("  * %s" % b)
        return 1
    print("САМОПРОВЕРКА t365_perside_sweep: OK (взвод не протекает на вторую "
          "сторону, имена разбираются, стороны не перепутаны)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol")
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--mini", action="store_true",
                    help="три руки: база и порог 336 ч на обеих сторонах")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--remote-max-workers", type=int, default=20)
    ap.add_argument("--uncertified", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.symbol:
        ap.error("нужен --symbol")
    if a.report:
        return report(a.symbol, a.profile)
    if a.run:
        return run(a.symbol, a.mini, a.profile, a.remote_max_workers)
    return plan(a.symbol, a.mini, a.profile)


if __name__ == "__main__":
    sys.exit(main())
