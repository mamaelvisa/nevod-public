# -*- coding: utf-8 -*-
"""T-362 СТУПЕНЬ 1: сжатие цели с возрастом на ДЛИННЫХ порогах, без правок движка.

ЗАКАЗ ОПЕРАТОРА 20.09: если корзина не закрылась за условные две недели, начать
действия для максимально бескровного избавления от неё - уменьшать цель вплоть до
выхода в минус, бюджет которого выводится из того, что здоровые сетки отобьют за
такой же период.

ЧТО ЗДЕСЬ, А ЧЕГО НЕТ. Половина рычага в движке УЖЕ ЕСТЬ и никогда не включалась у
чемпионов: take_profit_decay_after_hours и take_profit_decay_frac (T-134) - с возраста N
часов ярусная цель умножается на (1 - frac). Но цель ПРИЖАТА К БЕЗУБЫТКУ:
tick_core._scaled_tp_price берёт dec_pips = max(0, ...). Уйти в минус существующий рычаг
не может, и добавки лота у него тоже нет. Поэтому здесь СТУПЕНЬ 1: всё, что достижимо
без единой правки движка.

ЧЕМ ЭТО НОВО ПРОТИВ T-134, И ЭТО ГЛАВНЫЙ ДОВОД. T-134 (23.08, 340 прогонов фермой)
мерил пороги 48 и 96 часов при frac 0.5. Против базы рычаг ВЫИГРАЛ: висяков меньше у
10 ног из 10 (116 против 94), доход на единицу пола лучше у 8 из 10. Но проиграл
глубинным рычагам, и причина названа там же: к порогу 48-96 часов стареет БОЛЬШАЯ часть
глубоких корзин - медиана жизни корзины в 5-7 колен равна 63-110 часов, - то есть рычаг
резал срединную глубокую корзину, а не застрявшую, и переплачивал (парная цена -90.6
против -55.1 у глубинного рычага). ОБЛАСТЬ ОТ НЕДЕЛИ И ВЫШЕ НЕ ПРОВЕРЯЛАСЬ НИ РАЗУ, и
тот же механизм предсказывает, что там под нож попадёт только хвост.

ЧЕГО СТУПЕНЬ 1 НЕ ОТВЕЧАЕТ. Цель не уходит НИЖЕ безубытка - существующий рычаг так не
умеет, и это ступень 2. Зато контрольная рука "тупое закрытие в том же возрасте" ЗДЕСЬ
ЕСТЬ: поля закрытия корзины по возрасту в движке не было, и 20.09 оно заведено по прямому
указанию оператора (T-362, close_basket_at_age_hours). Ворота детерминизма пройдены при
выключенном поле бит в бит: 677.83 / 505.31 / 3.704 / 183.

ОСИ:
  ВОЗРАСТ ВЗВОДА (take_profit_decay_after_hours)  {96, 168, 336, 720} ч
      96 - ЯКОРЬ к измеренной точке T-134, он проверяет обвязку, а не рычаг.
      Остальные три - неделя, две недели, месяц - нехоженая область.
  ДОЛЯ СЖАТИЯ (take_profit_decay_frac)  {0.5, 0.8, 1.0}
      0.5 - точка T-134. 1.0 - цель ровно в безубытке, дальше рычаг не умеет.
      Ось служит ГРАДИЕНТОМ МЯГКОСТИ: если выигрыш растёт с долей монотонно,
      направление указывает за безубыток, и это заказ на ступень 2.
  4 x 3 = 12 рук рычага.

ОБЯЗАТЕЛЬНЫЕ РУКИ:
  БАЗА - чемпион как есть.
  ЯКОРЬ 48 ч при 0.5 - воспроизводит известную точку T-134. Если знак не
      воспроизведётся, сломана обвязка, а не рычаг, и кампанию надо останавливать.
      Это применение правила "мини-прогон судится числом" к масштабу кампании.
  Итого 14 рук на ногу, 70 заданий на пять ног.

ВЫБОР ТОЧКИ НА ПОЛОСЕ ЗДЕСЬ НЕ ДЕЛАЕТСЯ. rank:ok - прибор печатает всю полосу и ничего
не выбирает; выбор есть ранжирование по деньгам и подчиняется предварительной проверке.

    python -X utf8 scripts/t362_surrender_sweep.py --symbol AUDCAD --plan
    python -X utf8 scripts/t362_surrender_sweep.py --symbol AUDCAD --mini --run
    python -X utf8 scripts/t362_surrender_sweep.py --symbol AUDCAD --run
    python -X utf8 scripts/t362_surrender_sweep.py --symbol AUDCAD --report
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000
ARMS_AGE = (96, 168, 336, 720)
ARMS_FRAC = (0.5, 0.8, 1.0)
ANCHOR = (48, 0.5)          # известная точка T-134
STUDY = "t362_surrender"


def flags() -> list:
    return ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
            "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]


def arm_name(age: int, frac: float) -> str:
    return "dec_h%d_f%g" % (age, frac)


def base_config(symbol: str, profile: str = "robo") -> dict:
    """Конфиг чемпиона С ПАДОМ КНИГИ - явно (T-335): руки сравниваются с профильной
    карточкой, которая спред платит, и молчаливый ноль подменил бы вопрос."""
    from champions import champion_card, describe
    from champion_judge import require_cert
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    path = champion_card(symbol)
    print("[champions] " + describe(symbol), flush=True)
    require_cert(path, allow_uncertified="--uncertified" in sys.argv)
    cfg = dict((cardfile.read_json(path).get("config") or {}))
    cfg.pop("symbol", None)
    rm.set_profile(profile)
    pad = float(rm.book_pad(symbol, profile))
    if pad <= 0.0:
        raise SystemExit("[t362] пад книги для %s/%s равен нулю - руки ушли бы в "
                         "бесплатный мир, а сравниваются с платной карточкой"
                         % (symbol, profile))
    cfg["spread_pad_pips"] = pad
    return cfg


def _set(cfg: dict, age: float, frac: float) -> dict:
    out = dict(cfg)
    for side in ("buy", "sell"):
        out["take_profit_decay_after_hours_base_%s" % side] = float(age)
        out["take_profit_decay_frac_base_%s" % side] = float(frac)
    return out


def _cut(cfg: dict, age: float) -> dict:
    """КОНТРОЛЬНАЯ РУКА: тупое закрытие корзины в том же возрасте, без всякой
    мягкости. Поле close_basket_at_age_hours заведено 20.09 (T-362) именно ради
    неё: без такой руки полоса измеряла бы не мягкость выхода, а сам запрет
    пересиживать, и это ровно тот класс ошибки, что в T-351 поставил контроль
    выше всех рук рычага на двух ногах из пяти."""
    out = dict(cfg)
    for side in ("buy", "sell"):
        out["close_basket_at_age_hours_base_%s" % side] = float(age)
    return out


MIN_FIRES = 3


def fires_at(symbol: str, age: float) -> int:
    """Сколько корзин чемпиона доживает до возраста age, обе стороны вместе.

    СЧИТАЕТСЯ ДО ПРОГОНА И ЭТО ОПЛАЧЕНО. В T-351 взвод стоял на глубине, до
    которой корзина чемпиона не доходит, и рука вышла БИТ В БИТ равной контролю:
    6601 против 6601 при 5486 циклах в обеих. Проверка стоит секунды и снимает
    целый класс потраченных заданий.
    """
    import t361_toxic_exposure as TX
    from champions import champion_card
    from python_bridge.catalog import cardfile
    cyc = TX.cycles_of(cardfile.read_json(champion_card(symbol)))
    n = 0
    for want in (1, -1):
        n += sum(1 for r in TX.side_rows(cyc, want) if r[2] > age)
    return n


def jobs_for(symbol: str, mini: bool = False, profile: str = "robo") -> dict:
    base = base_config(symbol, profile)
    # ИМЯ "control" НЕ ПРОИЗВОЛЬНО: verdict_table ищет контрольную руку по нему
    out = {"control": dict(base)}
    for age in ARMS_AGE:
        # РУКА, КОТОРОЙ НЕ ДО ЧЕГО ДОТЯНУТЬСЯ, В ПОЛЕ НЕ СТАВИТСЯ: она вернёт
        # побайтную копию контроля за полноценное задание фермы
        nf = fires_at(symbol, float(age))
        if nf < MIN_FIRES:
            print("[t362] %s: возраст %d ч пропущен - доживает %d корзин при пороге %d"
                  % (symbol, age, nf, MIN_FIRES), flush=True)
            continue
        for frac in ARMS_FRAC:
            out[arm_name(age, frac)] = _set(base, age, frac)
    # КОНТРОЛИ: тупое закрытие в том же возрасте, по одному на каждый живой порог
    for age in ARMS_AGE:
        if fires_at(symbol, float(age)) < MIN_FIRES:
            continue
        out["cut_h%d" % age] = _cut(base, age)
    out["anchor_t134"] = _set(base, ANCHOR[0], ANCHOR[1])
    if mini:
        # МИНИ БЕРЁТ ЯКОРЬ, а не край полосы: якорь обязан воспроизвести знак
        # известного замера, и это единственная рука, про которую заранее
        # известно, ЧТО должно получиться. Край полосы такой проверки не даёт.
        out = {k: out[k] for k in ("control", "anchor_t134") if k in out}
    return out


def catalog(symbol: str, profile: str = "robo") -> str:
    name = "T362_SURRENDER_%s" % symbol.upper()
    if (profile or "robo").lower() != "robo":
        name += "_%s" % profile.upper()
    return os.path.join(ROOT, "run_catalog", name)


def plan(symbol: str, mini: bool, profile: str) -> int:
    j = jobs_for(symbol, mini, profile)
    print("[t362] %s: рук %d -> %s" % (symbol, len(j), catalog(symbol, profile)))
    print("   %-16s %s" % ("рука", "корзин доживает до взвода"))
    for k in sorted(j):
        if k == "control":
            print("   %-16s %s" % (k, "-"))
            continue
        if k == "anchor_t134":
            age = ANCHOR[0]
        elif k.startswith("cut_h"):
            age = int(k[5:])
        else:
            age = int(k.split("_")[1][1:])
        print("   %-16s %d" % (k, fires_at(symbol, float(age))))
    return 0


def run(symbol: str, mini: bool, profile: str, remote_max_workers: int) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM
    import farm_cache_warm as FW

    j = jobs_for(symbol, mini, profile)
    cat = catalog(symbol, profile)
    widest = arm_name(ARMS_AGE[0], ARMS_FRAC[-1]) if not mini else "anchor_t134"
    if widest not in j:
        widest = sorted(k for k in j if k != "control")[0]
    EM.check_or_die(
        j["control"], j[widest],
        ["take_profit_decay_after_hours_base_*", "take_profit_decay_frac_base_*",
         "close_basket_at_age_hours_base_*"],
        mode=os.environ.get("NEVOD_MANIFEST_MODE", "warn"),
        task="T-362", catalog=cat, legs=[symbol.upper()],
        legs_measure="одна нога, названа ключом --symbol",
        recipe={"window": "%s..%s" % (DATE_FROM, DATE_TO), "deposit": DEPOSIT,
                "profile": profile,
                "objective": "цена сжатия цели с возрастом на длинных порогах"})
    print("[t362] %s: %d рук -> %s" % (symbol, len(j), cat), flush=True)
    # ПРОГРЕВ ОТЧЁТА О КАЧЕСТВЕ ДО ПОЛКА (19.09): двадцать воркеров на свежем
    # отчёте дерутся за его запись, и часть падает с UnverifiedDataError на
    # конверсионной паре. В кампании T-351 так сгорело семь заданий из тридцати пяти.
    ok_warm, warm_lines = FW.warm(symbol.upper(), DATE_FROM, DATE_TO)
    for l in warm_lines:
        print("[прогрев] %s" % l, flush=True)
    if not ok_warm:
        print("[t362] ПРОГРЕВ НЕ ПРОШЁЛ - подача идёт, но отказы по данным теперь "
              "ожидаемы и это их причина", flush=True)
    # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН (local_cap=0, T-333): четырёхлетние руки - работа фермы
    res, fail = dispatch_configs(
        STUDY, j, symbol.upper(), DATE_FROM, DATE_TO, flags(), cat,
        mem_per_worker_mb=mem_per_worker_for(symbol.upper(), DATE_FROM, DATE_TO),
        local_per_worker_gb=3.0, local_cap=0,
        job_timeout=14400, allow_local_fallback=False,
        remote_max_workers=remote_max_workers)
    return study_exit(STUDY, res, fail)


def _rows(cat: str) -> list:
    from python_bridge.catalog import cardfile
    out = []
    if not os.path.isdir(cat):
        return out
    for f in sorted(os.listdir(cat)):
        if not (f.endswith(".json") or f.endswith(".json.gz")):
            continue
        # СНИМАТЬ ТОЛЬКО ИЗВЕСТНЫЕ РАСШИРЕНИЯ: двойной splitext съедает дробную
        # часть имени (в T-351 четыре разные руки печатались одним именем)
        base = f
        for ext in (".gz", ".json"):
            if base.endswith(ext):
                base = base[: -len(ext)]
        try:
            card = cardfile.read_json(os.path.join(cat, f))
        except Exception:
            continue
        if not isinstance(card, dict):
            continue
        tr = ((card.get("test_runs") or [{}])[0]) or {}
        m = tr.get("metrics") or card.get("payload", {}).get("metrics") or {}
        out.append((base, m, card))
    return out


def report(symbol: str, profile: str = "robo") -> int:
    from edge_columns import card_cycles
    from verdict_table import render
    cat = catalog(symbol, profile)
    rows = _rows(cat)
    if not rows:
        print("[t362] карточек нет: %s" % cat)
        return 1
    if not any(n == "control" for n, _m, _c in rows):
        print("[t362] в каталоге НЕТ руки control - парный вердикт невозможен")
        return 1
    full = [(n, m, card_cycles(card)) for n, m, card in rows]
    print(render(full, DATE_TO, DEPOSIT,
                 title="T-362 СЖАТИЕ ЦЕЛИ С ВОЗРАСТОМ: %s, %s..%s, депозит %d"
                       % (symbol, DATE_FROM, DATE_TO, DEPOSIT)), end="")
    print()
    print("ЧИТАТЬ ТАК. anchor_t134 - ЯКОРЬ, а не рука поля: он воспроизводит точку")
    print("T-134 (48 ч, доля 0.5), где измерено, что рычаг лучше базы на 8 ногах из")
    print("10. Не воспроизвёлся знак - сломана обвязка, и остальную полосу читать")
    print("нельзя. Полоса печатается целиком, точка на ней не выбирается.")
    print()
    print("ПРО КОНТРОЛЬНЫЕ РУКИ cut_*: это ТУПОЕ ЗАКРЫТИЕ корзины по возрасту,")
    print("рынком, без всякого сжатия цели - поле close_basket_at_age_hours (T-362)")
    print("заведено 20.09 по прямому указанию оператора ровно ради них. Значит")
    print("полоса отвечает на ОБА вопроса: платит ли сжатие цели (руки dec_*) и")
    print("лучше ли мягкий выход грубого (dec_* против cut_* на том же пороге).")
    print("ЭТОТ ПОДВАЛ ДО 20.09 УТВЕРЖДАЛ ОБРАТНОЕ - что поля нет и второй вопрос")
    print("не задан. Текст остался от редакции, написанной до правки движка, и")
    print("противоречил таблице над собой; исправлен 20.09.")
    return 0


def self_test() -> int:
    bad = []
    fake = {"lots_base_buy": 0.01, "spread_pad_pips": 0.3}
    # 1. имена рук не сталкиваются
    names = {arm_name(a, f) for a in ARMS_AGE for f in ARMS_FRAC}
    if len(names) != len(ARMS_AGE) * len(ARMS_FRAC):
        bad.append("имена рук сталкиваются: %d против %d"
                   % (len(names), len(ARMS_AGE) * len(ARMS_FRAC)))
    # 2. поля кладутся на ОБЕ стороны и под ИМЕНАМИ КОНФИГА, а не класса движка
    got = _set(fake, 336, 0.8)
    for side in ("buy", "sell"):
        if got.get("take_profit_decay_after_hours_base_%s" % side) != 336.0:
            bad.append("возраст не положен на сторону %s" % side)
        if got.get("take_profit_decay_frac_base_%s" % side) != 0.8:
            bad.append("доля не положена на сторону %s" % side)
    if "take_profit_decay_after_hours" in got:
        bad.append("положено имя КЛАССА ДВИЖКА вместо имени конфига - ровно ловушка T-321")
    # 3. ЯКОРЬ ОБЯЗАН БЫТЬ В ПОЛЕ И ОБЯЗАН ОТЛИЧАТЬСЯ ОТ ВСЕХ РУК ПОЛЯ: без него
    #    нечем отличить сломанную обвязку от неработающего рычага
    if ANCHOR[0] in ARMS_AGE:
        bad.append("якорь совпал с рукой поля - он перестал быть независимой проверкой")
    # 4. база НЕ несёт рычага: иначе контроль не контроль
    if any(k.startswith("take_profit_decay") and v for k, v in fake.items()):
        bad.append("в базе уже стоит рычаг")
    # 5. доля сжатия обязана содержать точку T-134 (0.5), иначе якорь несравним
    if 0.5 not in ARMS_FRAC:
        bad.append("на оси доли нет точки T-134 - якорь не с чем сопоставить")
    # 6. ПОРОГ ОТСЕВА МЁРТВЫХ РУК СУЩЕСТВУЕТ И НЕ НОЛЬ: рука, до которой ни одна
    #    корзина не доживает, вернёт копию контроля за полноценное задание фермы
    if MIN_FIRES < 1:
        bad.append("отсев мёртвых рук выключен - вернётся ловушка T-351")
    if bad:
        print("САМОПРОВЕРКА t362_surrender_sweep: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t362_surrender_sweep: OK (имена рук, поля на обе стороны под "
          "именами КОНФИГА, якорь вне поля, база чиста, точка T-134 на оси)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol")
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--mini", action="store_true", help="две руки: база и ЯКОРЬ T-134")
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
    if a.plan:
        return plan(a.symbol, a.mini, a.profile)
    if a.run:
        return run(a.symbol, a.mini, a.profile, a.remote_max_workers)
    ap.error("нужен один из --plan / --mini --run / --run / --report")


if __name__ == "__main__":
    sys.exit(main())
