# -*- coding: utf-8 -*-
"""T-215 п.3: ПАСПОРТ В ЦЕЛЕВОЙ ФУНКЦИИ, а не пересуд готовых карточек.

ЗАЧЕМ. T-214 (05.09) переотобрал верхнюю десятку каждого каталога V9_*_CONS
по consistent_income и отдал все 150 карточек паспортному судье на четырёх
годах: паспортов НОЛЬ. Отказ у всех 150 - no_dead_side, у 102 - ещё и
both_legs. То есть кампания честно оптимизировала ровно то, что ей велели, а
велели ей не то: критерий отбора никогда не спрашивал, живёт ли корзина
месяцами и торгует ли вторая сторона вообще. Пересуживать готовые карточки
после кампании бесполезно - если верхушка выбрана не по тому, паспортных
среди неё может не быть в принципе (и не было).

ЧТО ЗДЕСЬ. Целевая функция `passport`: доход на доллар пола у карточки,
ПРОШЕДШЕЙ жёсткие критерии паспорта, и штраф REFUSED у не прошедшей. Пороги и
сами критерии НЕ дублируются - они импортируются из scripts/champion_judge.py
(crit_both_legs / crit_no_dead_side / crit_finite_deposit / POLICY). Копия «180
дней» во втором файле - это будущее расхождение того самого класса, что уже
стоил проекту эталона детерминизма в трёх файлах с тремя разными числами.

ЧТО СУДИТСЯ ПОИСПЫТАНИЮ, А ЧТО НЕТ. Жёстких критериев паспорта шесть, но они
разной природы:

  * both_legs, no_dead_side, finite_deposit - свойства КОНФИГА. Они и
    различают испытания, поэтому они и есть ворота целевой функции.
  * window_days, has_monster - свойства ОКНА КАМПАНИИ. У всех испытаний одного
    прогона они одинаковы, значит информации о выборе не несут вовсе: сделать
    их воротами значило бы либо не тронуть ничего, либо обнулить кампанию
    целиком. Вердикт по ним считается ОДИН раз, печатается на старте и
    переносится на судью четырёх лет (t214_reselect --candidates + champion_
    judge). Прямо так и сказано в строке старта, чтобы «паспортная кампания»
    не читалась как «паспорт выдан».
  * validator_clean - его ворота у кампании СВОИ и стоят раньше: конфиг с
    замечаниями валидатора отсеивается (PRUNED) до всякой оценки. При
    --skip-validate это перестаёт быть правдой, и строка старта говорит об
    этом вслух.

ПОЛ. Знаменатель - |equity_max_drawdown|, ровно как в ранжировке T-215 п.3
(scripts/t215_proxy_pick.py), а не пол из почасовых кривых: паспортная
ранжировка обязана быть той же величиной, по которой отбирались кандидаты, и
её можно посчитать по карточке без кривых. Ниже MIN_FLOOR_USD пол не
опускается - конфиг, чья плавающая не уходила в минус, требования капитала не
имеет, и делить на него нельзя.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPTS = os.path.join(_ROOT, "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

#: штраф испытанию, отказанному в паспорте. Не -1000 (это цена «целевую
#: функцию нечем посчитать» у income_per_floor): отказ паспорта - измеренный
#: факт, а не отсутствие измерения, и путать их в одном столбце нельзя.
REFUSED = -1e12

#: имя целевой функции - одно на регистр кампании, CLI и отчёты
NAME = "passport"

#: жёсткие критерии паспорта, которые различают КОНФИГИ (см. докстринг)
PER_TRIAL_HARD = ("both_legs", "no_dead_side", "finite_deposit")

_ctx: dict = {}

#: счётчики кампании. Печатаются в конце: ноль отказов - это утверждение
#: («ворота стояли и никого не срезали»), а не отсутствие ворот.
stats: dict = {"n": 0, "refused": 0, "scored": 0, "reasons": {}}


def reset() -> None:
    _ctx.clear()
    stats.update({"n": 0, "refused": 0, "scored": 0, "reasons": {}})


def configured() -> bool:
    return bool(_ctx)


def configure(symbol: str, date_from, date_to, *, deposit: float | None = None,
              check_stop_out: bool = False, skip_validate: bool = False,
              enable_swap: bool = False, enable_commission: bool = False,
              profile: str = "lab-4y") -> dict:
    """Окно/символ/депозит кампании - всё, чего в метриках испытания нет.

    Считает ЗДЕСЬ же оба оконных критерия (они константны на кампанию) и
    возвращает контекст, по которому построена строка старта.
    """
    import champion_judge as cj

    # T-233 п.2: имя профиля приезжает по командной строке через люк "extra"
    # тикета, и опечатка в нём обязана падать ЗДЕСЬ, на старте кампании, а не
    # KeyError'ом посреди первого испытания.
    if profile not in cj.POLICY:
        raise SystemExit("[passport] профиль %r судье неизвестен - есть: %s"
                         % (profile, ", ".join(sorted(cj.POLICY))))
    P = cj.POLICY[profile]
    w0 = date_from.strftime("%Y-%m-%d") if hasattr(date_from, "strftime") else str(date_from)[:10]
    w1 = date_to.strftime("%Y-%m-%d") if hasattr(date_to, "strftime") else str(date_to)[:10]
    days = (datetime.strptime(w1, "%Y-%m-%d") - datetime.strptime(w0, "%Y-%m-%d")).days
    window_ok, window_note = cj.crit_window_days(w0, w1, P)
    try:
        monster_ok, monster_note = cj.crit_has_monster(symbol, w0, w1, P)
    except Exception as exc:  # noqa: BLE001 - лента может быть не разложена локально
        monster_ok, monster_note = False, "экскурсия ленты не прочиталась: %s" % str(exc)[:60]
    reset()
    _ctx.update({
        "symbol": symbol, "w0": w0, "w1": w1, "days": days, "profile": profile,
        "P": P, "judge_version": cj.JUDGE_VERSION,
        "deposit": deposit, "check_stop_out": check_stop_out,
        "skip_validate": skip_validate,
        "costs_on": bool(enable_swap and enable_commission),
        "window_ok": window_ok, "window_note": window_note,
        "monster_ok": monster_ok, "monster_note": monster_note,
    })
    return dict(_ctx)


def vacuous_no_dead_side() -> bool:
    """ПУСТЫЕ ЛИ ВОРОТА no_dead_side на этом окне.

    Найдено офлайновым прогоном по 4734 реальным карточкам V9_*_CONS (05.09):
    на окне 2025-01-01..2025-06-01 критерий не срезал НИ ОДНОЙ карточки, и не
    мог - корзина не живёт дольше окна, а окно 151 дн короче порога 180. То
    есть «паспортная кампания» на пяти месяцах выродилась бы в income_per_floor
    со штрафом за неторгующий конфиг, и назвать её паспортной было бы ровно
    тем номинальным чемпионом, ради которого заведена T-215. Молчать нельзя.
    """
    P = _ctx.get("P") or {}
    return bool(_ctx) and _ctx.get("days", 0) <= P.get("MAX_BASKET_DAYS", 0)


def live_criteria() -> list:
    """Жёсткие критерии, которые на этом окне РЕАЛЬНО различают конфиги."""
    out = list(PER_TRIAL_HARD)
    if not _ctx.get("check_stop_out"):
        out.remove("finite_deposit")
    if vacuous_no_dead_side():
        out.remove("no_dead_side")
    return out


def deferred_criteria() -> list:
    """Жёсткие критерии паспорта, которые ЭТА кампания проверить не может."""
    out = []
    if not _ctx.get("window_ok"):
        out.append("window_days")
    if not _ctx.get("monster_ok"):
        out.append("has_monster")
    if vacuous_no_dead_side():
        out.append("no_dead_side (окно %d дн короче порога %d - корзина не "
                   "успевает состариться)" % (_ctx.get("days", 0),
                                              (_ctx.get("P") or {}).get("MAX_BASKET_DAYS", 0)))
    if _ctx.get("skip_validate"):
        out.append("validator_clean")
    if not _ctx.get("check_stop_out"):
        out.append("finite_deposit/стоп-аут")
    return out


def gates_line() -> str:
    """Одна строка на старте кампании: чем судим и какие ворота стоят."""
    if not _ctx:
        return "[passport] контекст не задан - целевая функция не настроена"
    live = live_criteria()
    deferred = deferred_criteria()
    txt = ("[passport] целевая функция %s (судья %s, профиль %s): доход ликвидации / "
           "|просадка эквити|, ворота по паспорту %s; окно %s..%s = %d дн, депозит %s"
           % (NAME, _ctx["judge_version"], _ctx["profile"], ", ".join(live),
              _ctx["w0"], _ctx["w1"], _ctx["days"],
              ("%.0f" % _ctx["deposit"]) if _ctx.get("deposit") else "не задан"))
    if deferred:
        txt += ("; ОТЛОЖЕНО СУДЬЕ 4 ЛЕТ: %s (%s; %s)"
                % (", ".join(deferred), _ctx["window_note"], _ctx["monster_note"]))
    else:
        txt += "; окно проходит window_days и has_monster - паспорт судится целиком"
    if not _ctx["costs_on"]:
        txt += "; издержки выключены (мягкий критерий costs_on не выполнен)"
    if live == ["both_legs"]:
        txt += ("\n[passport] ВНИМАНИЕ: на этом окне ворота различают конфиги "
                "ТОЛЬКО по both_legs - критерий вырождается в income_per_floor "
                "со штрафом неторгующему. Паспортный отбор требует окна >= %d дн "
                "и --check-stop-out; иначе это отбор на номинальном паспорте."
                % _ctx["P"]["MIN_WINDOW_DAYS"])
    return txt


def _cycles_of(metrics: dict):
    """(список циклов, причина отказа). Карточка кампании несёт циклы списком
    (optimize_supervisor_config_fast кладёт payload['cycles'] прямо в
    metrics); compute_metrics до того пишет туда ЧИСЛО. Число здесь - не
    «нет висяков», а «нечем судить», и молчать об этом нельзя."""
    c = metrics.get("cycles")
    if isinstance(c, list):
        return c, ""
    if c is None:
        return None, "в карточке нет циклов - паспорт не судится"
    return None, "в карточке циклы числом (%r), а не списком - урезанный payload?" % (c,)


def _refuse(reason: str) -> float:
    stats["refused"] += 1
    stats["reasons"][reason] = stats["reasons"].get(reason, 0) + 1
    return REFUSED


def verdict(metrics: dict) -> dict:
    """Полный разбор одного испытания - {'value', 'passed', 'fail', 'income',
    'floor', 'notes'}. Целевая функция ниже берёт из него только число, но
    отчётам и тестам нужен именно разбор."""
    import champion_judge as cj
    from python_bridge.objective import MIN_FLOOR_USD

    P = _ctx.get("P") or cj.POLICY["lab-4y"]
    notes, fail = {}, []

    if metrics.get("trades", 0) == 0:
        return {"value": REFUSED, "passed": False, "fail": ["нет сделок"],
                "income": 0.0, "floor": 0.0, "notes": notes}

    cycles, why = _cycles_of(metrics)
    if cycles is None:
        return {"value": REFUSED, "passed": False, "fail": [why],
                "income": 0.0, "floor": 0.0, "notes": notes}

    ok, note = cj.crit_both_legs(cycles)
    notes["both_legs"] = note
    if not ok:
        fail.append("both_legs")

    ok, note = cj.crit_no_dead_side(cycles, _ctx.get("w1"), P)
    notes["no_dead_side"] = note
    if not ok:
        fail.append("no_dead_side")

    # finite_deposit: депозит кампании конечен по построению (это её --deposit),
    # так что здесь остаётся половина критерия - стоп-аут. Он ВИДЕН только если
    # кампания шла с --check-stop-out; без него критерий не «пройден», а не
    # измерен, и он отложен судье (см. deferred_criteria/gates_line).
    if _ctx.get("check_stop_out"):
        stopped = cj.stopped_out(metrics.get("stop_out"), metrics)
        ok, note = cj.crit_finite_deposit(_ctx.get("deposit"), stopped)
        notes["finite_deposit"] = note
        if not ok:
            fail.append("finite_deposit")

    income = metrics.get("net_profit_liquidation")
    if income is None:
        income = metrics.get("net_profit")
    if income is None:
        return {"value": REFUSED, "passed": False,
                "fail": fail + ["нет net_profit_liquidation"],
                "income": 0.0, "floor": 0.0, "notes": notes}
    floor = abs(float(metrics.get("equity_max_drawdown") or 0.0))
    if floor < MIN_FLOOR_USD:
        floor = MIN_FLOOR_USD
    value = REFUSED if fail else float(income) / floor
    return {"value": value, "passed": not fail, "fail": fail,
            "income": float(income), "floor": floor, "notes": notes}


def passport_objective(metrics: dict) -> float:
    """Число, которое кампания максимизирует."""
    stats["n"] += 1
    v = verdict(metrics)
    if v["passed"]:
        stats["scored"] += 1
        return v["value"]
    return _refuse(", ".join(v["fail"]) or "паспорт отказан")


def can_judge(metrics: dict) -> tuple:
    """Годится ли СОХРАНЁННАЯ карточка как ответ при этом критерии отбора.

    Дедупликация подставляет метрики старой карточки прямо в study.tell. У
    карточки без списка циклов паспорт не судится вовсе, и подстановка выдала
    бы REFUSED хорошему конфигу за дефект ЗАПИСИ - тот же класс, что T-073 у
    почасовых кривых. Мёртвый конфиг (trades == 0) оценим: у него законное
    значение - штраф."""
    if metrics.get("trades", 0) == 0:
        return True, ""
    cycles, why = _cycles_of(metrics)
    if cycles is None:
        return False, why
    return True, ""


def summary_line() -> str:
    """Итог кампании: сколько испытаний паспорт срезал и за что."""
    top = "; ".join("%s x%d" % (k, v) for k, v in
                    sorted(stats["reasons"].items(), key=lambda kv: -kv[1])[:5])
    return ("[passport] испытаний судимо %d, паспорт выдан %d, отказано %d%s"
            % (stats["n"], stats["scored"], stats["refused"],
               ("; причины отказа: " + top) if top else ""))
