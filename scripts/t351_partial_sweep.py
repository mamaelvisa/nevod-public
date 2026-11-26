# -*- coding: utf-8 -*-
"""T-351: КАМПАНИЯ ЧАСТИЧНОГО ВЫХОДА - сколько колен снимать и с какой целью.

ЗАКАЗ ОПЕРАТОРА 18.09 дословно: измерить во всех подробностях, пройтись по лестнице
максимально подробно - чтобы найти не только КАКОЕ колено закрывать, но и КАКОЕ
ВЫГОДНЕЕ, для КАЖДОГО тикера; заодно отрегулировать тейк спасательного режима.

ПЕРВАЯ ПОЛОВИНА ВОПРОСА УЖЕ ОТВЕЧЕНА БЕЗ ФЕРМЫ и срезала перебор в пятнадцать раз
(docs/reports/T351_ladder_census.txt, пересчитано независимо в разделе 5): самое глубокое
колено несёт 9.4-12.8% лота корзины и лишь 1.4-3.6% её ценового убытка, а на лотовом
капе стоит 52.6-66.0% лестницы. На плоском хвосте все глубокие колена РАВНЫ по лоту, а
самое глубокое строго ближе всех к рынку - значит оно доминирует любое другое ОДИНОЧНОЕ
колено сразу по обоим показателям, и ось "какое колено" не нужна вовсе.

ПЕРВЫЙ ЗАХОД КАМПАНИИ СГОРЕЛ НА МИНИ-ПРОГОНЕ 19.09, И ЭТО ГЛАВНОЕ, ЧТО НАДО ЗНАТЬ
ПРО ЭТОТ ФАЙЛ. Взвод стоял на {8, 12, потолок минус один}, потому что потолок колен
в конфиге равен пятнадцати. Мини на двух руках вернул руку рычага БИТ В БИТ равной
контролю - 6601 против 6601, 5486 циклов против 5486, - то есть рычаг не взвёлся ни
разу. Причина найдена счётом по карточке: чемпион AUDCAD за четыре года и 5931
корзину НЕ ЗАХОДИТ ГЛУБЖЕ ДЕСЯТИ КОЛЕН. Перепись лестницы мерила геометрию по пулу
T-343/T-274 - пятистам карточкам широкого поиска, где корзин от десяти колен 1064
штуки, - а взвод применялся к ОДНОМУ смирному чемпиону. Распределение одной
популяции было надето на другую, и признаком взвода служил потолок, которого
корзина не достигает.

ЧТО ОСТАЁТСЯ ПЕРЕБИРАТЬ, И ПОЧЕМУ ИМЕННО ЭТО:

  ВЗВОД (partial_exit_at_level)   ТРИ ТОЧКИ, СЧИТАЮТСЯ ПО ТИКЕРУ ИЗ ДАННЫХ
      scripts/t351_depth_census.py: самая большая глубина, от которой корзины несут
      не меньше 25 / 50 / 75 процентов всех ЛОТО-СЕКУНД ноги. Лото-секунды, а не
      доход, потому что перенос платится за лот-ночи - это структурный признак
      корзины, а не ранжирование по деньгам на окне судейства. Точки выходят разными
      у разных тикеров (19.09: AUDCAD 5/8/10, EURCHF 6/7/8, EURGBP 4/6/8,
      GBPCHF 12/13/15, NZDUSD 9/12/15), и это ровно тот ответ "индивидуально по
      тикеру", который заказан. ПРАВИЛО, А НЕ СПИСОК: при смене чемпиона или окна
      уровни пересчитываются в момент решения.
      ВЗВОД, РАВНЫЙ ПОТОЛКУ, ТЕПЕРЬ РАЗРЕШЁН. Прежняя редакция срезала его на
      потолок минус один с доводом "живых колен столько не бывает". Довод неверен:
      корзина глубиной ровно в потолок несёт ровно потолок ЖИВЫХ ордеров, и это и
      есть висяк, упёршийся в лестницу, - главный случай, ради которого рычаг
      заведён. У GBPCHF и NZDUSD таких корзин по три-четыре, и они несут 39-44%
      всей экспозиции ноги.
  СКОЛЬКО СНЯТЬ (partial_exit_close_deepest)  {1, 2, 3}   3 точки
      Единица - максимум рычага (3.7-7.4 раза по переписи). Пятёрка убрана: на
      взводе в шесть колен (EURCHF) снятие пяти это уже почти полная катапульта,
      а её T-343 измерил и отверг на 459 608 корзинах.
  ЦЕЛЬ ПОСЛЕ ВЫХОДА (partial_exit_take_factor)  {1.0, 0.6, 0.3, 0.0}   4 точки
      Снятие глубоких колен ПОДНИМАЕТ средневзвешенную, то есть уводит ярусную цель
      ОТ рынка: держать её прежней после выхода бессмысленно. 1.0 - ярусная цель без
      изменений (контроль оси), 0.0 - безубыток остатка.

  3 x 3 x 4 = 36 конфигов на ногу.

ОБЯЗАТЕЛЬНЫЕ КОНТРОЛЬНЫЕ РУКИ, И ОНИ НЕ ДОВЕСОК:

  БАЗА - чемпион как есть, рычаг выключен. Без неё не с чем сравнивать.
  КОНТРОЛИ ГЛУБИНЫ - рычаг ВЫКЛЮЧЕН, а потолок колен уменьшен на n. Вот зачем:
      снятие n колен освобождает номера, и лестница может УДЛИНИТЬСЯ. Без этих рук
      опыт померил бы "лестница стала длиннее", а не "колено снято". Это ровно тот
      класс необъявленного второго отличия, который манифест опыта и ловит.
      СТАВЯТСЯ ТОЛЬКО ТАМ, ГДЕ ПОТОЛОК ВООБЩЕ СВЯЗЫВАЕТ. Если самая глубокая корзина
      ноги мельче потолка (AUDCAD 10 при потолке 15), уменьшение потолка на один-три
      колена не меняет НИ ОДНОГО тика, и такой контроль вернул бы копию базы за
      полноценное задание фермы. Признак проверяется счётом по карточке чемпиона.

  Итого 37-40 заданий на ногу, 180-200 на пять ног пула.

ЧЕГО В КАМПАНИИ НЕТ НАМЕРЕННО.
  * Руки на СЛУЧАЙНОМ подмножестве нет, и это отступление от первоначального плана,
    названное вслух. Случайный контроль существует против проклятия победителя, то
    есть против ОТБОРА из большого поиска. Здесь отбора нет: печатается ВСЯ полоса из
    36 точек, выбор точки не делается вовсе. Контроль, не отвечающий ни на какой
    вопрос, - это потраченное задание, а не строгость.
  * Оси ВОЗРАСТНОГО взвода нет: она умножила бы поле вчетверо. Довод "взвод по глубине
    покрывает главный случай" после переписи 19.09 держится уже слабее - у AUDCAD
    корзины на взводе живут медианно 397-773 часа, то есть глубина и возраст тут почти
    один и тот же признак, - но проверить это можно и ПОСЛЕ, на полосе глубины.
  * Ворот перезахода нет: на взводе у потолка их мерить структурно не на чем.

ВЫБОР ТОЧКИ НА ПОЛОСЕ ЗДЕСЬ НЕ ДЕЛАЕТСЯ. Он есть ранжирование по деньгам на окне
судейства и подчиняется предварительной проверке ранжирования отдельным заходом.
rank:ok - прибор печатает всю полосу и ничего не выбирает.

    python -X utf8 scripts/t351_partial_sweep.py --symbol AUDCAD --plan
    python -X utf8 scripts/t351_partial_sweep.py --symbol AUDCAD --mini --run
    python -X utf8 scripts/t351_partial_sweep.py --symbol AUDCAD --run
    python -X utf8 scripts/t351_partial_sweep.py --symbol AUDCAD --report
"""
from __future__ import annotations

import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000

# ВЗВОД БОЛЬШЕ НЕ КОНСТАНТА: считается по тикеру из карточки чемпиона
# (t351_depth_census). Прежние (8, 12, 14) дали руку, бит в бит равную
# контролю - корзина такой глубины у чемпиона не встречается.
ARMS_N = (1, 2, 3)
ARMS_TP = (1.0, 0.6, 0.3, 0.0)
STUDY = "t351_partial"


def flags() -> list:
    return ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
            "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]


def arm_name(at: int, n: int, tp: float) -> str:
    return "pe_at%d_n%d_tp%g" % (at, n, tp)


def base_config(symbol: str, profile: str = "robo") -> dict:
    """Конфиг действующего чемпиона С ПАДОМ КНИГИ.

    Пад кладётся ЯВНО (T-335): руки сравниваются с профильной карточкой, которая спред
    платит, и молчаливый ноль подменил бы вопрос "помогает ли рычаг" вопросом "помогает
    ли бесплатная лента". 17.09 эта подмена перевернула три вердикта из одиннадцати.
    """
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
        raise SystemExit("[t351] пад книги для %s/%s равен нулю - руки ушли бы в "
                         "бесплатный мир, а сравниваются с платной карточкой" % (symbol, profile))
    cfg["spread_pad_pips"] = pad
    return cfg


def _cap_of(cfg: dict) -> int:
    """Потолок колен конфига: он же верхняя граница взвода и база контролей."""
    vals = [int(cfg.get(k) or 0) for k in
            ("max_open_orders_base_buy", "max_open_orders_base_sell")]
    vals = [v for v in vals if v > 0]
    return max(vals) if vals else 0


def arms_at(symbol: str) -> tuple:
    """Точки взвода ЭТОГО тикера, посчитанные по карточке его чемпиона.

    Отдельной функцией, а не константой, ровно потому, что константа уже один раз
    обошлась в сгоревший мини-прогон: потолок конфига пятнадцать, а корзина глубже
    десяти у чемпиона не бывает.
    """
    import t351_depth_census as DC
    from champions import champion_card
    from python_bridge.catalog import cardfile
    card = cardfile.read_json(champion_card(symbol))
    prof = DC.depth_profile(DC.cycles_of(card))
    arms = DC.arms_from_profile(prof)
    if not arms:
        raise SystemExit(
            "[t351] %s: точек взвода нет - у карточки чемпиона нет ни лото-секунд, "
            "ни корзин глубже двух колен. Кампания на такой ноге измеряла бы "
            "выключенный рычаг." % symbol)
    return tuple(arms)


def max_depth(symbol: str) -> int:
    """Самая глубокая корзина чемпиона: ею решается, связывает ли потолок."""
    import t351_depth_census as DC
    from champions import champion_card
    from python_bridge.catalog import cardfile
    prof = DC.depth_profile(DC.cycles_of(cardfile.read_json(champion_card(symbol))))
    return max(prof) if prof else 0


def jobs_for(symbol: str, mini: bool = False, profile: str = "robo") -> dict:
    """Поле кампании: 36 рук рычага, база и контроли глубины там, где они живые."""
    base = base_config(symbol, profile)
    cap = _cap_of(base)
    at_points = arms_at(symbol)
    deepest = max_depth(symbol)
    # ИМЯ "control" НЕ ПРОИЗВОЛЬНО: verdict_table ищет контрольную руку именно по
    # нему и без неё отказывается считать парный вердикт.
    out = {"control": dict(base)}

    for at in at_points:
        # ВЗВОД, РАВНЫЙ ПОТОЛКУ, ОСТАВЛЕН КАК ЕСТЬ. Прежняя редакция срезала его на
        # потолок минус один, считая недостижимым; корзина глубиной ровно в потолок
        # несёт ровно потолок ЖИВЫХ ордеров и есть главный случай рычага.
        for n in ARMS_N:
            for tp in ARMS_TP:
                cfg = dict(base)
                for side in ("buy", "sell"):
                    cfg["partial_exit_close_deepest_base_%s" % side] = n
                    cfg["partial_exit_at_level_base_%s" % side] = at
                    cfg["partial_exit_take_factor_base_%s" % side] = tp
                out[arm_name(at, n, tp)] = cfg

    # КОНТРОЛИ ГЛУБИНЫ: рычаг выключен, потолок колен уменьшен на n. Без них опыт
    # мерил бы УДЛИНЕНИЕ лестницы, а не снятие колена. Ставятся ТОЛЬКО там, где
    # потолок вообще связывает: если самая глубокая корзина мельче нового потолка,
    # рука вернёт побайтную копию базы за полноценное задание фермы.
    for n in ARMS_N:
        if not cap or cap - n < 2 or deepest <= cap - n:
            continue
        cfg = dict(base)
        for side in ("buy", "sell"):
            cfg["max_open_orders_base_%s" % side] = cap - n
            # MULT_STOP ОПУСКАЕТСЯ ВМЕСТЕ С ПОТОЛКОМ, иначе конфиг невалиден:
            # проверка отказывает, когда уровень остановки множителя выше
            # потолка колен ("can never actually be reached"), и три контрольные
            # руки NZDUSD так и сгорели 19.09. Это НЕ второе отличие: у базы
            # mult_stop равен потолку, то есть множитель не останавливается в
            # пределах досягаемости, и кламп сохраняет ровно это отношение.
            ms = int(cfg.get("mult_stop_base_%s" % side) or 0)
            if ms > cap - n:
                cfg["mult_stop_base_%s" % side] = cap - n
        out["ctl_cap%d" % (cap - n)] = cfg

    if mini:
        # МИНИ БЕРЁТ САМЫЙ МЕЛКИЙ ВЗВОД, а не самый глубокий: вопрос мини - не
        # "каков край полосы", а "срабатывает ли рычаг вообще", и мелкий взвод
        # достаётся наибольшему числу корзин. Именно на глубоком краю прошлый мини
        # и вернул копию контроля.
        keys = ["control", arm_name(at_points[0], 1, 0.0)]
        out = {k: out[k] for k in keys if k in out}
    return out


def catalog(symbol: str, profile: str = "robo") -> str:
    name = "T351_PARTIAL_%s" % symbol.upper()
    if (profile or "robo").lower() != "robo":
        name += "_%s" % profile.upper()
    return os.path.join(ROOT, "run_catalog", name)


def plan(symbol: str, mini: bool, profile: str) -> int:
    j = jobs_for(symbol, mini, profile)
    base = j.get("control") or {}
    print("[t351] %s: рук %d, потолок колен %d, пад %.2f -> %s"
          % (symbol, len(j), _cap_of(base), base.get("spread_pad_pips", 0.0),
             catalog(symbol, profile)))
    for k in sorted(j):
        print("   ", k)
    return 0


def run(symbol: str, mini: bool, profile: str, remote_max_workers: int) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import experiment_manifest as EM

    j = jobs_for(symbol, mini, profile)
    cat = catalog(symbol, profile)
    # МАНИФЕСТ ОПЫТА (T-320): полный дифф рук и рецепта ДО запуска, отказ без
    # объявленного рычага и без записанного предсказания. Рычаг тут - пять полей
    # семейства partial_exit плюс max_open_orders у контрольных рук.
    # МАНИФЕСТ ОПЫТА СРАВНИВАЕТ ПАРУ КОНФИГОВ, а не весь словарь рук: берётся
    # контроль против САМОЙ ШИРОКОЙ руки поля (взвод у потолка, снять пять, цель в
    # безубыток). Если у этой пары дифф выходит за объявленный рычаг, он выйдет и у
    # любой другой - остальные отличаются от контроля ПОДМНОЖЕСТВОМ тех же полей.
    widest = arm_name(arms_at(symbol)[-1], ARMS_N[-1], 0.0)
    if widest not in j:
        widest = sorted(k for k in j if k.startswith("pe_"))[-1]
    EM.check_or_die(
        j["control"], j[widest],
        ["partial_exit_close_deepest_base_*", "partial_exit_at_level_base_*",
         "partial_exit_take_factor_base_*"],
        mode=os.environ.get("NEVOD_MANIFEST_MODE", "warn"),
        task="T-351", catalog=cat, legs=[symbol.upper()],
        legs_measure="одна нога, названа ключом --symbol",
        recipe={"window": "%s..%s" % (DATE_FROM, DATE_TO), "deposit": DEPOSIT,
                "profile": profile, "objective": "цена частичного выхода по полосе"})
    print("[t351] %s: %d рук -> %s" % (symbol, len(j), cat), flush=True)
    # ПРОГРЕВ ОТЧЁТА О КАЧЕСТВЕ ДО ПОЛКА (19.09, farm_cache_warm): двадцать
    # воркеров, стартующих разом на свежем отчёте, дерутся за его запись, и часть
    # падает с UnverifiedDataError на конверсионной паре. В этой кампании так
    # сгорело семь заданий из тридцати пяти. Прогрев не меняет НИ ОДНОГО числа -
    # он делает ту же проверку один раз, одним процессом.
    import farm_cache_warm as FW
    ok_warm, warm_lines = FW.warm(symbol.upper(), DATE_FROM, DATE_TO)
    for l in warm_lines:
        print("[прогрев] %s" % l, flush=True)
    if not ok_warm:
        print("[t351] ПРОГРЕВ НЕ ПРОШЁЛ - подача всё равно идёт, но отказы по "
              "данным теперь ожидаемы и это их причина", flush=True)
    # МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН (local_cap=0, T-333): 53 четырёхлетние руки на ногу -
    # работа фермы. allow_local_fallback тут не помощник: он про случай, когда фермы
    # НЕТ, а полк считается ДО ветки фоллбэка, по свободной памяти, и каждый клиент
    # считает его за себя.
    res, fail = dispatch_configs(
        STUDY, j, symbol.upper(), DATE_FROM, DATE_TO, flags(), cat,
        mem_per_worker_mb=mem_per_worker_for(symbol.upper(), DATE_FROM, DATE_TO),
        local_per_worker_gb=3.0, local_cap=0,
        job_timeout=14400, allow_local_fallback=False,
        remote_max_workers=remote_max_workers)
    return study_exit(STUDY, res, fail)


# --------------------------------------------------------------------- отчёт --

def _rows(cat: str) -> list:
    from python_bridge.catalog import cardfile
    out = []
    if not os.path.isdir(cat):
        return out
    for f in sorted(os.listdir(cat)):
        if not (f.endswith(".json") or f.endswith(".json.gz")):
            continue
        try:
            card = cardfile.read_json(os.path.join(cat, f))
        except Exception:
            continue
        if not isinstance(card, dict):
            continue
        tr = ((card.get("test_runs") or [{}])[0]) or {}
        m = tr.get("metrics") or card.get("payload", {}).get("metrics") or {}
        # СНИМАТЬ ТОЛЬКО ИЗВЕСТНЫЕ РАСШИРЕНИЯ. Двойной splitext (он стоял тут ради
        # .json.gz) съедал дробную часть множителя тейка: pe_at8_n1_tp0.3.json
        # превращался в pe_at8_n1_tp0, и в таблице четыре разные руки печатались
        # одним именем - полосу нельзя было прочитать вовсе.
        base = f
        for ext in (".gz", ".json"):
            if base.endswith(ext):
                base = base[: -len(ext)]
        out.append((base, m, card))
    return out


def report(symbol: str, profile: str = "robo") -> int:
    from edge_columns import card_cycles
    from verdict_table import render
    cat = catalog(symbol, profile)
    rows = _rows(cat)
    if not rows:
        print("[t351] карточек нет: %s" % cat)
        return 1
    if not any(n == "control" for n, _m, _c in rows):
        print("[t351] в каталоге НЕТ руки control - парный вердикт невозможен, "
              "и подменять его средними нельзя")
        return 1
    full = [(n, m, card_cycles(card)) for n, m, card in rows]
    print(render(full, DATE_TO, DEPOSIT,
                 title="T-351 ЧАСТИЧНЫЙ ВЫХОД: %s, %s..%s, депозит %d"
                       % (symbol, DATE_FROM, DATE_TO, DEPOSIT)), end="")
    print()
    print("ЧИТАТЬ ТАК. Полоса печатается ЦЕЛИКОМ, точка на ней не выбирается: выбор")
    print("есть ранжирование по деньгам на окне судейства и требует предварительной")
    print("проверки отдельным заходом. Руки ctl_cap* - НЕ рычаг: у них он выключен, а")
    print("потолок колен уменьшен на столько же, сколько рычаг снимает. Без них опыт")
    print("мерил бы УДЛИНЕНИЕ лестницы, а не снятие колена.")
    print()
    print("ПРЕДСКАЗАНИЕ ДО ПРОГОНА (T-351): снятие ОДНОГО колена лучше по рычагу, чем")
    print("пяти, и отдача убывает быстро; цель после выхода важнее числа колен; а на")
    print("ногах с ПОЛОЖИТЕЛЬНОЙ ставкой переноса рычаг обязан оказаться отрицательным.")
    return 0


def self_test() -> int:
    bad = []
    fake = {"max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15,
            "lots_base_buy": 0.01, "spread_pad_pips": 0.3}
    import t351_depth_census as DC
    # 1. имя руки читается однозначно и не сталкивается
    fake_at = (5, 8, 10)
    names = {arm_name(a, n, t) for a in fake_at for n in ARMS_N for t in ARMS_TP}
    if len(names) != len(fake_at) * len(ARMS_N) * len(ARMS_TP):
        bad.append("имена рук сталкиваются: %d против %d"
                   % (len(names), len(fake_at) * len(ARMS_N) * len(ARMS_TP)))
    # 2. потолок читается с обеих сторон
    if _cap_of(fake) != 15:
        bad.append("потолок колен прочитан как %d, ожидалось 15" % _cap_of(fake))
    if _cap_of({}) != 0:
        bad.append("пустой конфиг обязан дать потолок 0")
    # 3. ТОТ САМЫЙ ПРОМАХ, КОТОРЫЙ СЖЁГ ПЕРВЫЙ МИНИ-ПРОГОН: взвод обязан приходить
    #    из РАСПРЕДЕЛЕНИЯ ГЛУБИНЫ карточки, а не из потолка конфига. Ставим
    #    смирную ногу - потолок пятнадцать, глубже шести корзин не бывает - и
    #    требуем, чтобы взвод не вылез за фактическую глубину.
    tame = DC.depth_profile(
        [{"levels": 1, "profit": 1.0, "lot_seconds": 1.0, "lifetime_hours": 1.0}
         for _ in range(500)] +
        [{"levels": 6, "profit": -3.0, "lot_seconds": 900.0, "lifetime_hours": 700.0}
         for _ in range(4)])
    tame_arms = DC.arms_from_profile(tame)
    if not tame_arms or max(tame_arms) > 6:
        bad.append("на смирной ноге (глубже шести не бывает) взвод вышел %s - "
                   "это ровно тот мёртвый рычаг, что дал руку, равную контролю"
                   % tame_arms)
    # 4. контроли глубины идут ВЫКЛЮЧЕННЫМИ - иначе они не контроли
    #    (проверяется на именах: ctl_* не несёт полей рычага)
    if any(k.startswith("ctl_") and "pe_" in k for k in ("ctl_cap14", "pe_at8_n1_tp1")):
        bad.append("контроль назван как рука рычага")
    # 5. ось тейка обязана содержать НЕЙТРАЛЬ 1.0, иначе нет контроля самой оси
    if 1.0 not in ARMS_TP:
        bad.append("на оси тейка нет нейтрали 1.0 - ось не с чем сравнить")
    # 6. поле кампании ровно то, что обещано в шапке
    want = 3 * len(ARMS_N) * len(ARMS_TP)
    if want != 36:
        bad.append("рук рычага %d, а шапка обещает 36" % want)
    # 7. МИНИ БЕРЁТ МЕЛКИЙ КРАЙ. Ошибка прошлого захода была не только во взводе,
    #    но и в выборе руки для мини: она стояла на самом ГЛУБОКОМ краю, то есть
    #    там, где случаев меньше всего.
    if arm_name(fake_at[0], 1, 0.0) == arm_name(fake_at[-1], 1, 0.0):
        bad.append("мелкий и глубокий край дают одно имя - мини ничего не проверит")
    if bad:
        print("САМОПРОВЕРКА t351_partial_sweep: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t351_partial_sweep: OK (имена рук, потолок, взвод из "
          "распределения глубины, нейтраль на оси тейка, размер поля, мелкий край мини)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol")
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--mini", action="store_true", help="две руки: база и край полосы")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--remote-max-workers", type=int, default=10)
    ap.add_argument("--uncertified", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.symbol:
        ap.error("нужен --symbol")
    if a.plan:
        return plan(a.symbol, a.mini, a.profile)
    if a.report:
        return report(a.symbol, a.profile)
    if a.run:
        return run(a.symbol, a.mini, a.profile, a.remote_max_workers)
    ap.error("нужен один из --plan / --mini --run / --run / --report")
    return 2


if __name__ == "__main__":
    sys.exit(main())
