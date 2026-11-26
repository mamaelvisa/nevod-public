# -*- coding: utf-8 -*-
"""T-268: «братва помогает» - счёт на тикер плюс взаимная выручка с потолком.

ЗАМЫСЕЛ ОПЕРАТОРА (10.09.2026). Не один общий счёт и не тринадцать независимых, а третья
архитектура: каждой ноге свой счёт с её ДОЛЕЙ корзинного пола, а когда кто-то начинает
тонуть, остальные скидываются - по проценту от своего, с потолком. Радиус поражения
ограничен, как у предела памяти на воркера, а взаимозачёт капитала частично сохраняется.

ПОЧЕМУ ЭТО СЧИТАЕТСЯ БЕЗ ФЕРМЫ. Ни одна из тринадцати ног не дошла до стоп-аута на своей
планке, значит записанные часовые кривые - НЕОГРАНИЧЕННЫЕ траектории. Спасение меняет
только ВЫЖИВАНИЕ, а не поведение: с добавленной маржой те же циклы просто продолжаются.
Для вопроса «выжил бы» это точная модель, для вопроса «заработал бы иначе» - нет, и она
на него не отвечает.

ГРАНИЦА ПРИМЕНИМОСТИ ИЗМЕРЕНА ДО ПРИБОРА. Из одиннадцати рыночных участков в шести никто
не тонет, в четырёх тонущий есть и доноров вдоволь, а в одном - самом крупном, с июля
2022-го - тонут семеро из тринадцати и здоровых НОЛЬ. Поэтому у прибора две кассы:
живые счета и КОШЕЛЁК (копилка, куда уходит прибыль при каждом тейке). В июле 2022-го
собрать с живых было не с кого, а кошелёк к тому моменту уже накопил выведенное раньше.

ПРАВИЛО КОПИЛКИ - КОНФАУНДЕР, А НЕ ФОН (правка оператора 10.09.2026). Первая редакция
считала ветки «без помощи» вообще без вывода прибыли, а кошельковую - с выводом половины:
сравнивались разные правила. Невыведенная прибыль сама работает подушкой маржи, поэтому
её нельзя подмешивать в ответ на вопрос «спасает ли взаимовыручка». Лот у чемпионов
фиксирован (currency_for_min_lot = 0), так что оставленная прибыль НЕ разгоняет позицию -
она только страхует; тем чище её надо отделять. Отсюда база: весь TP выводится в кошелёк
(--sweep 1.0), а рефинансирование идёт ВТОРОЙ строкой (--refinance). Цена правки: на
чистой базе доли корзины без помощи дают НОЛЬ выживших из тринадцати вместо пяти, а
помощь с живых счетов рушится с одиннадцати выживших до двух - собирать не с чего.

    python -X utf8 scripts/t268_mutual_aid.py
    python -X utf8 scripts/t268_mutual_aid.py --share 0.05 --trigger 120 --from-wallet
    python -X utf8 scripts/t268_mutual_aid.py --self-test
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

#: профиль -> (планка, маска карточек). BrokerA лежит под ИСТОРИЧЕСКИМ префиксом
#: T215_REALMONEY - искать «T215_ALFA_*» значит не найти ничего (урок 11.09).
PROFILES = {
    "robo": (os.path.join("docs", "reports", "T215_plank_robo.json"),
             os.path.join("run_catalog", "T215_ROBO_*__p*", "realmoney.json")),
    # T-476: the same robo arms, every deal at its own rate (--conversion-mode fast)
    "robofast": (os.path.join("docs", "reports", "T215_plank_robofast.json"),
                 os.path.join("run_catalog", "T215_ROBOFAST_*__p*", "realmoney.json")),
    "cent": (os.path.join("docs", "reports", "T215_plank_cent.json"),
             os.path.join("run_catalog", "T215_CENT_*__p*", "realmoney.json")),
    "alfa": (os.path.join("docs", "reports", "T215_plank_realmoney.json"),
             os.path.join("run_catalog", "T215_REALMONEY_*__p*", "realmoney.json")),
}
PLANK, CARDS = PROFILES["robo"]
STOP_OUT_PCT = 50.0          # уровень брокера: ниже - принудительное закрытие
#: ПО УМОЛЧАНИЮ 50 - У РОБО ЭТО ТАК; У АЛЬФЫ СТОП-АУТ 81% (терминал, 29.09, T-488): уровень на книгу берёт
#: broker_terms() из docs/reports/broker_account_probe.json (scripts/mt5_account_probe.py), а не эта константа.


def joint_margin(mb: float, ms: float, x_over_c=None) -> float:
    """Совместная маржа символа из маржи двух сторон (счёт в хедж-режиме).

    x_over_c=None - СУММА сторон: так считала машина до 29.09 (модель, которую hedged_margin.py движка называет
    неверной; оставлена по умолчанию, чтобы старые числа не поехали). Иначе - правило движка при равных ценах
    сторон: перекрытый объём платит margin_hedged за лот, непокрытый - контракт, то есть
        max(mb, ms) - (1 - X/C) * min(mb, ms),    X/C = margin_hedged / размер контракта
    (Робо 0.5, BrokerA 1.0 по терминалам 29.09: правило воспроизвело маржу обоих брокеров на живых позициях в 0.3%)."""
    if x_over_c is None:
        return mb + ms
    return max(mb, ms) - (1.0 - float(x_over_c)) * min(mb, ms)


def broker_terms(book: str, path: str = None) -> dict:
    """{"stop_out": %, "x_over_c": доля, "source": ...} книги из эталона условий брокеров (T-488); без эталона или
    при нечитаемом счёте - отказ, а не молчаливые 50 и 0.5: именно молчаливое допущение стоило Альфе 81%."""
    logins = {"robo": "67204755", "alfa": "2000125748"}
    p = path or os.path.join(ROOT, "docs", "reports", "broker_account_probe.json")
    if book not in logins or not os.path.exists(p):
        raise SystemExit("[t268] условий брокера книги %r нет (%s): scripts/mt5_account_probe.py --record" % (book, p))
    acc = (json.load(io.open(p, encoding="utf-8")).get("accounts") or {}).get(logins[book]) or {}
    if "error" in acc or not acc.get("symbols"):
        raise SystemExit("[t268] эталон условий книги %r не читается: %s" % (book, acc.get("error", "нет символов")))
    xs = {round(s["margin_hedged"] / s["contract_size"], 6) for s in acc["symbols"].values() if s}
    if len(xs) != 1:
        raise SystemExit("[t268] у символов книги %r разные margin_hedged/контракт: %s" % (book, sorted(xs)))
    return {"stop_out": float(acc["margin_so_so"]), "x_over_c": xs.pop(), "source": "broker_account_probe.json"}


def load_legs(root: str = ROOT, profile: str = "robo", margin_x_over_c=None) -> dict:
    """{symbol: {hours: [(epoch, floating, margin)], cycles: [(epoch, profit)], plank}}.

    margin_x_over_c=None - маржа = сумма сторон (как всегда); число - совместная маржа по правилу хеджа (joint_margin)."""
    from python_bridge.catalog import cardfile
    # ОТСТРАНЁННЫЕ НОГИ НЕ ВХОДЯТ В КОРЗИНУ (11.09): запрет обязан действовать и в
    # анализе, не только в кампаниях - иначе выводы про корзину продолжают считаться
    # по паре, которую решено не торговать.
    try:
        from symbol_bans import is_banned, allowed_by_env
    except ImportError:                                        # noqa: BLE001
        is_banned = lambda s: False                            # noqa: E731
        allowed_by_env = lambda s: False                       # noqa: E731
    plank_path, cards_mask = PROFILES.get(profile, PROFILES["robo"])
    plank = {}
    for leg in json.load(io.open(os.path.join(root, plank_path), encoding="utf-8")):
        if isinstance(leg, dict) and leg.get("capital_so50"):
            if is_banned(leg["symbol"]) and not allowed_by_env(leg["symbol"]):
                continue
            plank[leg["symbol"]] = leg
    out = {}
    pats = [os.path.join(root, cards_mask), os.path.join(root, cards_mask + ".gz")]
    for p in sorted(sum((glob.glob(x) for x in pats), [])):
        d = cardfile.read_json(p)
        sym = d.get("symbol")
        if sym not in plank:
            continue
        hc = (d.get("payload") or {}).get("hourly_curves") or {}
        ep = (hc.get("long") or {}).get("hour_epoch") or []
        if not ep:
            continue
        # T-525: a closed hour (None: weekend, holiday, hole) carries the last live floating and margin - the standing basket still floats and still holds its margin.
        # Read as 0.0 it made a multi-leg sum jump at every hour one leg had no tick and the equity path "recover" over every weekend (scripts/closed_hours.py)
        import closed_hours as CH
        hours = CH.hours_of(hc, margin_join=lambda ml, ms: joint_margin(ml, ms, margin_x_over_c))
        cyc = []
        for c in ((d.get("payload") or {}).get("cycles") or []):
            if not c.get("closed"):
                continue
            try:
                import datetime as _dt
                t = int(_dt.datetime.strptime(str(c["close_time"])[:19].replace("T", " "),
                                              "%Y-%m-%d %H:%M:%S")
                        .replace(tzinfo=_dt.timezone.utc).timestamp())
            except (KeyError, ValueError, TypeError):
                continue
            cyc.append((t, float(c.get("profit") or 0.0)))
        cyc.sort()
        out[sym] = {"hours": hours, "cycles": cyc, "plank": plank[sym]}
    return out


def deposits(legs: dict, mode: str = "basket") -> dict:
    """Сколько денег у каждой ноги.

    standalone - её собственная планка (так мы считаем сейчас);
    basket - ДОЛЯ корзинного капитала: та же сумма, что нужна корзине на общем счёте,
    но разложенная по ногам пропорционально их полу. Это и есть предмет опыта:
    поодиночке такой ноге денег НЕ ХВАТАЕТ, и вопрос в том, спасает ли выручка."""
    own = {s: float(v["plank"]["capital_so50"]) for s, v in legs.items()}
    if mode == "standalone":
        return own
    floors = {s: float(v["plank"].get("floor_curve") or 0.0) for s, v in legs.items()}
    joint = joint_capital(legs)
    tot = sum(floors.values()) or 1.0
    return {s: joint * floors[s] / tot for s in legs}


def joint_capital(legs: dict) -> float:
    """Капитал корзины на ОБЩЕМ счёте: худший час суммы кривых плюс половина маржи,
    с запасом 1.25 - та же формула, что у планки."""
    idx = {s: {e: (fl, mg) for e, fl, mg in v["hours"]} for s, v in legs.items()}
    all_e = sorted({e for v in idx.values() for e in v})
    worst, mg_peak = 0.0, 0.0
    for e in all_e:
        fl = sum(idx[s][e][0] for s in idx if e in idx[s])
        mg = sum(idx[s][e][1] for s in idx if e in idx[s])
        worst = min(worst, fl)
        mg_peak = max(mg_peak, mg)
    return (abs(worst) + mg_peak / 2.0) * 1.25


#: ПРАВИЛО ДЕНЕГ ДЛЯ ТЕСТОВ - КОПИЛКА (оператор 24.09, T-457): каждый тейк уходит со
#: счёта сразу, всё сверх внесённого. "monthly" - старый режим 11.09-24.09 (вывод раз в
#: every_days и только свободной маржи); он оставлен ТОЛЬКО для сравнения старых
#: вердиктов с новыми и выбирается явно.
WITHDRAW_MODE = "tp"
#: "accumulate" - вывода нет вовсе, прибыль копится весь прогон: так идут кампании и
#: паспорта (ledger_sweep=False). Назван, чтобы T-411 сравнивал копилку ровно с тем,
#: как считали, а не с похожим; для новых выводов не годится (правило CLAUDE.md).
#: "confiscate" - каждый ВЫИГРЫШ уходит со счёта, убыток остаётся навсегда: это
#: правило, которым движок считает equity_max_drawdown, то есть "пол" цели отбора
#: (python_bridge/engine/equity.py:224, run_ledger; ответ core-digger 25.09). Назван
#: для сравнения, для новых выводов не годится.
WITHDRAW_MODES = ("tp", "monthly", "accumulate", "confiscate")
#: КРИЗИСНАЯ ЗАНАЧКА - ЗАЁМ СЧЁТУ (T-485, схема оператора 28.09: "берём мою схему"). Заначка
#: доливает на счёт, когда эквити падает ниже черты - STASH_ALARM депозита (70% просадки - там
#: режет гард T-366 g70), и всегда не ниже стоп-аута, - ровно до черты. Пока заём не вернулся, он
#: ВХОДИТ в порог копилки: иначе машина сняла бы его на первом же тейке лёгкой сетки, пока
#: тяжёлая висит (здесь снимается всё выше capital + cushion на КАЖДОМ цикле). Возврат - на тейке,
#: как только счёт и БЕЗ займа снова выше той же черты (одобрено оператором 28.09: "долив
#: возвращается, когда счёт и без него снова выше порога тревоги"); возвращается то, что лежит
#: сверх депозита: убыток, закрытый в долг, остаётся займом и гасится следующими тейками раньше
#: вывода. healed - НЕОБЯЗАТЕЛЬНЫЙ гистерезис (доля депозита для возврата), по умолчанию нет: доля
#: 0.65 не возвращала заём вовсе у ноги, чей обычный плавающий глубже 35% депозита (самопроверка
#: T-485 28.09). "keep" - контрольная рука: долив остаётся на счёте насовсем, депозит растёт
#: (кошелёк T-268 так и работал).
STASH_ALARM = 0.30
STASH_RULES = ("return", "keep")


def rule_label(every_days: float = 30.0, mode: str = None) -> str:
    """Как правило денег печатается в шапке отчёта - одна строка на все приборы, чтобы
    отчёт сам говорил, каким правилом он посчитан (T-457: восемь приборов две недели
    печатали "раз в 30 дней", и никто не спросил, правило ли это)."""
    mode = mode or WITHDRAW_MODE
    if mode == "tp":
        return "каждый тейк сразу в копилку (T-457), отчёт по %d дней" % int(every_days)
    return "СТАРЫЙ РЕЖИМ: раз в %d дней, только свободная маржа" % int(every_days)


def withdrawal_machine(legs: dict, capital: float, cushion: float = 0.0,
                      every_days: float = 30.0, stop_out_pct: float = STOP_OUT_PCT,
                      track: list = None, mode: str = None, stash: float = None,
                      stash_rule: str = "return", alarm: float = STASH_ALARM,
                      healed: float = None, stash_log: list = None) -> dict:
    """ДЕПОЗИТ - ТОРГОВЛЯ - ВЫВОД. Считается ТОЛЬКО выведенный кэш.

    ПРАВИЛО (mode="tp", по умолчанию) - КОПИЛКА. Оператор 24.09, дословно: "настоящее
    правило, по которому надо проводить тесты - вывод в копилку всего забранного по TP
    сразу же, и депозит рассчитываться должен исходя из того, что накопления на счете
    денег поверх депозита не происходит". Это его замысел 10.09 (перевод прибыли в
    кошелёк при каждом тейке) и поправка 22.09 (баланс остаётся стартовым). Каждый
    закрытый цикл меняет баланс, и всё, что оказалось выше capital + cushion, в тот же
    момент уходит в кэш. Убыток остаётся на счёте, пока его не покроют следующие тейки:
    это то же правило, что ledger.run_withdrawal и режим ВЫВОД в T-411, третьего правила
    денег не заводится (T-443). Подушки из прибыли на счёте нет НИКОГДА.

    СТАРЫЙ РЕЖИМ (mode="monthly", 11.09-24.09). Раз в every_days выводилось
    min(баланс, equity) - (capital + cushion), то есть только свободные деньги. Между
    выплатами и пока висела сетка прибыль КОПИЛАСЬ на счёте и служила подушкой - той
    самой, которой по правилу нет. Оператор 24.09: "раз в месяц" было рассуждением о том,
    сколько денег в месяц приносит бот, а не правилом тестов. Оставлен только для
    сравнения старых вердиктов с новыми (T-457).

    every_days в режиме копилки - только ПЕРИОД ОТЧЁТА: сколько денег дошло до копилки
    за период. Пустой период значит "ни одного тейка сверх внесённого", а не "вывод
    заблокирован висяком".

    Ниже уровня стоп-аута корзина закрыта целиком, выведенное ранее остаётся выведенным.

    ЧТО МЕРЯЕТСЯ: cash - сколько реально вынуто; alive - пережила ли корзина;
    worst_level - худший уровень маржи; months_to_cushion - за сколько месяцев вывод
    окупает саму подушку; loss_cycles/loss_sum - убыточные циклы, которые копилке
    пришлось покрывать следующими тейками.

    track - НЕОБЯЗАТЕЛЬНЫЙ список, куда пишется почасовой путь (epoch, equity, balance,
    cash). Добавлен 24.09 для T-450: просадку нельзя посчитать из итогов, нужен путь, а
    считать его ВТОРОЙ копией этого цикла значило бы завести второе денежное правило в
    одном проекте - ровно та беда, что описана в T-443. Пустой по умолчанию, на
    поведение не влияет.

    stash - КРИЗИСНАЯ ЗАНАЧКА вне счёта (T-485, 28.09; сумма, float("inf") - без предела).
    None - заначки нет, машина прежняя бит в бит. Правило займа и возврата - у констант
    STASH_ALARM выше; stash_rule="keep" - долив остаётся на счёте.
    alarm=0 - доливать только у самого стоп-аута (минимальная заначка, "на краю").
    stash_log - необязательный список событий ("pour"|"return", epoch, сумма, долг после)."""
    # Режим читается В МОМЕНТ ВЫЗОВА, а не при определении функции: так сверка T-457
    # может в своём процессе поставить WITHDRAW_MODE = "monthly" и получить старые
    # числа на ТЕХ ЖЕ входах у любого прибора, не трогая сами приборы.
    mode = mode or WITHDRAW_MODE
    if mode not in WITHDRAW_MODES:
        raise ValueError("withdrawal_machine: неизвестный режим вывода %r" % (mode,))
    piggy = mode == "tp"
    if stash is not None and stash_rule not in STASH_RULES:
        raise ValueError("withdrawal_machine: неизвестное правило заначки %r" % (stash_rule,))
    stash_left = float(stash) if stash is not None else 0.0
    loan = poured = returned = loan_peak = 0.0
    pours = 0
    idx = {s: {e: (fl, mg) for e, fl, mg in v["hours"]} for s, v in legs.items()}
    all_e = sorted({e for v in idx.values() for e in v})
    # Циклы всех ног в ОДНОЙ хронологии: копилка снимает сверх внесённого после КАЖДОГО
    # цикла, и порядок убытка и тейка внутри одного часа меняет, сколько ушло в кэш.
    # Сортировка устойчивая - равные моменты идут в порядке ног, как и раньше.
    merged = sorted(((c[0], c[1]) for s in legs for c in legs[s]["cycles"]),
                    key=lambda x: x[0])
    mi = 0
    keep = float(capital) + float(cushion)
    bal, cash, dead_at = keep, 0.0, None
    worst_level, next_pay = float("inf"), None
    cash_mark, loss_cycles, loss_sum = 0.0, 0, 0.0
    pays = []
    for e in all_e:
        if next_pay is None:
            next_pay = e + every_days * 86400
        took_profit = False
        while mi < len(merged) and merged[mi][0] <= e:
            profit = merged[mi][1]
            mi += 1
            bal += profit
            if profit < 0:
                loss_cycles += 1
                loss_sum += profit
            else:
                took_profit = True
            if piggy and bal > keep + loan:          # заём не выводится, пока не вернулся
                cash += bal - keep - loan
                bal = keep + loan
            elif mode == "confiscate" and profit > 0:
                bal -= profit
                cash += profit
        fl = sum((idx[s].get(e) or (0.0, 0.0))[0] for s in legs)
        mg = sum((idx[s].get(e) or (0.0, 0.0))[1] for s in legs)
        eq = bal + fl
        if stash is not None:
            line = max(alarm * capital, stop_out_pct / 100.0 * mg * 1.0001)
            if loan > 0 and took_profit and eq - loan >= (line if healed is None else healed * capital):
                ret = min(loan, bal - keep)              # сверх депозита; долг за убыток ждёт тейков
                if ret > 0:
                    bal -= ret
                    loan -= ret
                    stash_left += ret
                    returned += ret
                    eq = bal + fl
                    if stash_log is not None:
                        stash_log.append(("return", e, ret, loan))
            if mg > 0 and eq < line and stash_left > 0:
                got = min(line - eq, stash_left)
                bal += got
                stash_left -= got
                poured += got
                pours += 1
                if stash_rule == "return":
                    loan += got
                    loan_peak = max(loan_peak, loan)
                else:
                    keep += got                          # контроль: долив становится депозитом
                eq = bal + fl
                if stash_log is not None:
                    stash_log.append(("pour", e, got, loan))
        if track is not None:
            track.append((e, eq, bal, cash))
        if mg > 0:
            level = 100.0 * eq / mg
            worst_level = min(worst_level, level)
            if level < stop_out_pct:
                dead_at = e
                break
        if e >= next_pay:
            # Пустой период записывается НУЛЁМ, а не пропускается: доля пустых
            # периодов - это и есть регулярность дохода, и терять её нельзя.
            if mode == "accumulate":
                take = 0.0                  # ничего не выводится никогда
            elif piggy or mode == "confiscate":
                # Копилка уже всё сняла по ходу; здесь только отчёт за период.
                take = cash - cash_mark
                cash_mark = cash
            else:
                # СТАРЫЙ РЕЖИМ: только свободные деньги, плавающий минус не даёт выводить. Заём (долив заначки, ещё не
                # вернувшийся) - НЕ свободные деньги: месячный вывод выплачивал его как прибыль (облачное ревью 29.09,
                # T-490); без заначки loan = 0 и число прежнее.
                take = min(bal - keep - loan, eq - keep - loan)
                if take > 0:
                    bal -= take
                    cash += take
            pays.append((e, max(0.0, take)))
            next_pay = e + every_days * 86400
    died = dead_at is not None
    years = max(1e-9, (all_e[-1] - all_e[0]) / (365.25 * 86400)) if all_e else 1.0
    per_year = cash / years
    # РЕГУЛЯРНОСТЬ - ОТДЕЛЬНАЯ ВЕЛИЧИНА, И ОНА ВАЖНЕЕ СУММЫ (оператор, 11.09: «нужна
    # машина стабильных денег»). 85% годовых у этой корзины набраны потоком, где больше
    # половины месяцев ПУСТЫЕ: свободной маржи нет, пока корзины висят. Целевая функция
    # доход/пол про это не знает ничего, поэтому величина считается здесь и печатается
    # рядом с суммой всегда.
    amts = [t for _, t in pays]
    dry = sum(1 for t in amts if t <= 0)
    longest, run = 0, 0
    for t in amts:
        run = run + 1 if t <= 0 else 0
        longest = max(longest, run)
    nz = sorted(t for t in amts if t > 0)
    return {"mode": mode, "capital": float(capital), "cushion": float(cushion), "cash": cash,
            "loss_cycles": loss_cycles, "loss_sum": loss_sum,
            "alive": 0 if died else len(legs), "dead_at": dead_at,
            "worst_level": (worst_level if worst_level < float("inf") else 0.0),
            # ряд выплат по периодам - ЕДИНСТВЕННЫЙ источник для приборов, которым нужен
            # поток по месяцам (t276 держал свою копию старого правила, T-457)
            "pay_series": list(amts),
            "payouts": len(pays), "paid": len(nz), "dry": dry,
            "dry_share": (100.0 * dry / len(amts)) if amts else 0.0,
            "longest_dry": longest,
            "pay_median": (nz[len(nz) // 2] if nz else 0.0),
            "pay_min": (nz[0] if nz else 0.0), "pay_max": (nz[-1] if nz else 0.0),
            "years": years, "cash_per_year": per_year,
            "yield_pct": (100.0 * per_year / keep) if keep else 0.0,
            "months_to_cushion": ((cushion / per_year * 12.0) if per_year > 0 and cushion
                                  else 0.0),
            "stash": (None if stash is None else
                      {"rule": stash_rule, "alarm": alarm, "healed": healed, "poured": poured,
                       "returned": returned, "loan_peak": loan_peak, "loan_end": loan,
                       "stash_left": stash_left, "pours": pours, "deposit_end": keep})}


def depth_series(card: dict) -> dict:
    """{час: максимальная глубина открытой лестницы} - восстановлено из циклов.

    Часовой кривой глубины в карточке нет, но у каждого цикла есть open_time,
    close_time и levels: час накрыт циклом - значит лестница в этот час была раскрыта
    как минимум на его levels. Нужно для предела спасения: круг, брошенный корзине ЗА
    обрывом лестницы, покупает время, а не жизнь (обрыв шириной в одно колено, ниже
    него выживают все эпохи, на нём разоряется около 80%)."""
    import datetime as _dt
    out = {}
    for c in ((card.get("payload") or card).get("cycles") or []):
        try:
            a = _dt.datetime.strptime(str(c["open_time"])[:19].replace("T", " "),
                                      "%Y-%m-%d %H:%M:%S").replace(tzinfo=_dt.timezone.utc)
            b = _dt.datetime.strptime(str(c["close_time"])[:19].replace("T", " "),
                                      "%Y-%m-%d %H:%M:%S").replace(tzinfo=_dt.timezone.utc)
        except (KeyError, ValueError, TypeError):
            continue
        lv = int(c.get("levels") or 0)
        e = int(a.timestamp()) // 3600 * 3600
        end = int(b.timestamp())
        while e <= end:
            if lv > out.get(e, 0):
                out[e] = lv
            e += 3600
    return out


def simulate_joint(legs: dict, capital: float, sweep: float = 0.0,
                   stop_out_pct: float = STOP_OUT_PCT) -> dict:
    """ОДИН ОБЩИЙ СЧЁТ на всю корзину - четвёртая архитектура, до 11.09 не мерена.

    Почему её не было: у общего счёта нет ни переводов, ни кошелька, ни спасений - ноги
    делят equity автоматически, и мерить казалось нечего. Но именно поэтому у него другой
    РАДИУС ПОРАЖЕНИЯ: пробитие уровня стоп-аута закрывает ВСЮ корзину разом, а не одну
    ногу. Это и есть цена бесплатной взаимопомощи, и она обязана быть названа числом.

    Считается той же ценой, что и остальные ветки T-268: час за часом складываем
    плавающие и маржу всех живых ног, equity = капитал + закрытая прибыль + плавающая,
    уровень маржи = equity / маржа x 100. Ниже stop_out_pct - корзина закрыта целиком,
    дальше ничего не торгуется."""
    idx = {s: {e: (fl, mg) for e, fl, mg in v["hours"]} for s, v in legs.items()}
    all_e = sorted({e for v in idx.values() for e in v})
    ci = {s: 0 for s in legs}
    bal, wallet, dead_at = float(capital), 0.0, None
    worst_level = float("inf")
    for e in all_e:
        for s in legs:
            cyc = legs[s]["cycles"]
            while ci[s] < len(cyc) and cyc[ci[s]][0] <= e:
                profit = cyc[ci[s]][1]
                bal += profit
                if sweep > 0 and profit > 0:
                    take = profit * sweep
                    bal -= take
                    wallet += take
                ci[s] += 1
        fl = sum((idx[s].get(e) or (0.0, 0.0))[0] for s in legs)
        mg = sum((idx[s].get(e) or (0.0, 0.0))[1] for s in legs)
        eq = bal + fl
        if mg > 0:
            level = 100.0 * eq / mg
            worst_level = min(worst_level, level)
            if level < stop_out_pct:
                dead_at = e
                bal = max(0.0, eq)
                break
    # `dead_at is not None`, а НЕ `if dead_at`: нулевой час эпохи ложен как значение,
    # и корзина, умершая в первый же час, считалась бы живой (поймано самопроверкой).
    died = dead_at is not None
    return {"alive": 0 if died else len(legs), "dead_at": dead_at,
            "capital": float(capital), "wallet": wallet, "final": bal + wallet,
            "worst_level": (worst_level if worst_level < float("inf") else 0.0),
            "rescues": 0, "aid": 0.0, "dead": ([1] if died else [])}


def simulate(legs: dict, dep: dict, share: float = 0.0, trigger: float = 120.0,
             from_wallet: bool = False, sweep: float = 0.0, cap_per_donor: float = 0.25,
             poll_hours: float = 0.0, min_transfer: float = 0.0,
             depth_limit: dict = None, depths: dict = None) -> dict:
    """Час за часом: у кого сколько денег, кто пробил уровень, кто кого спас.

    share=0 - контрольная ветка «спасения нет». Без неё нельзя отличить пользу схемы от
    того, что тонущие и так выплывали."""
    idx = {s: {e: (fl, mg) for e, fl, mg in v["hours"]} for s, v in legs.items()}
    all_e = sorted({e for v in idx.values() for e in v})
    bal = dict(dep)
    given = {s: 0.0 for s in legs}
    ci = {s: 0 for s in legs}
    dead, wallet, rescues, aid_total = {}, 0.0, 0, 0.0
    # ЖИЗНЬ, А НЕ МОДЕЛЬ (11.09): помощь не телепортируется. Обработчик опрашивает
    # уровень маржи раз в poll_hours - это и есть настоящее узкое место, а не сам
    # перевод (оператор: «перевод через веб занимает секунд десять»). Перевод ниже
    # min_transfer не делается вовсе: в жизни нет смысла двигать копейки.
    last_look = {s: None for s in legs}
    events, skipped_small, skipped_deep = [], 0, 0
    for e in all_e:
        for s in legs:
            if s in dead:
                continue
            cyc = legs[s]["cycles"]
            while ci[s] < len(cyc) and cyc[ci[s]][0] <= e:
                profit = cyc[ci[s]][1]
                bal[s] += profit
                if sweep > 0 and profit > 0:          # копилка: часть прибыли в кошелёк
                    take = profit * sweep
                    bal[s] -= take
                    wallet += take
                ci[s] += 1
        for s in list(legs):
            if s in dead or e not in idx[s]:
                continue
            fl, mg = idx[s][e]
            equity = bal[s] + fl
            level = (equity / mg * 100.0) if mg > 0 else 1e9
            if level >= trigger or share <= 0:
                if level < STOP_OUT_PCT:
                    dead[s] = e
                continue
            # ОПРОС РАЗ В poll_hours: между опросами беда развивается без нас
            if poll_hours > 0:
                seen = last_look[s]
                if seen is not None and (e - seen) < poll_hours * 3600:
                    if level < STOP_OUT_PCT:
                        dead[s] = e
                    continue
                last_look[s] = e
            # ПРЕДЕЛ СПАСЕНИЯ: корзине глубже названного колена круг не бросаем -
            # он покупает время, а не жизнь
            if depth_limit and depths:
                lim = depth_limit.get(s)
                cur = (depths.get(s) or {}).get(e, 0)
                if lim and cur >= lim:
                    skipped_deep += 1
                    if level < STOP_OUT_PCT:
                        dead[s] = e
                    continue
            need = mg * (trigger / 100.0) - equity           # сколько не хватает до порога
            if min_transfer > 0 and need < min_transfer:
                skipped_small += 1
                if level < STOP_OUT_PCT:
                    dead[s] = e
                continue
            got = 0.0
            if from_wallet:
                got = min(need, wallet)
                wallet -= got
            else:
                for d in legs:
                    if d == s or d in dead or got >= need:
                        continue
                    room = max(0.0, dep[d] * cap_per_donor - given[d])
                    give = min(dep[d] * share, room, need - got)
                    if give <= 0:
                        continue
                    bal[d] -= give
                    given[d] += give
                    got += give
            if got > 0:
                bal[s] += got
                rescues += 1
                aid_total += got
                events.append({"symbol": s, "epoch": e, "got": got, "level": level,
                               "depth": (depths.get(s) or {}).get(e, 0) if depths else 0,
                               "under": -fl / dep[s] if dep.get(s) else 0.0})
            if mg > 0 and (bal[s] + fl) / mg * 100.0 < STOP_OUT_PCT:
                dead[s] = e
    final = {s: bal[s] + (idx[s][all_e[-1]][0] if all_e[-1] in idx[s] else 0.0)
             for s in legs if s not in dead}
    for ev in events:
        ev["saved"] = ev["symbol"] not in dead
    return {"events": events, "skipped_small": skipped_small, "skipped_deep": skipped_deep,
            "dead": dead, "alive": len(legs) - len(dead), "wallet": wallet,
            "rescues": rescues, "aid": aid_total,
            "capital": sum(dep.values()), "final": sum(final.values()) + wallet}


def insurance(legs: dict, dep: dict, trigger: float = 120.0, sweep: float = 0.5) -> dict:
    """СКОЛЬКО ДЕРЖАТЬ В КОШЕЛЬКЕ и ДО КАКИХ ПОР спасать.

    Вопрос оператора 10.09: прикинуть мани-менеджмент для двух, трёх и далее тонущих
    пар. Здесь считаются три вещи, каждая по часам ленты:

    * СКОЛЬКО ТОНЕТ РАЗОМ - распределение числа ног, одновременно оказавшихся ниже
      порога. Отсюда видно, страхуем мы одиночные беды или коллективные;
    * СКОЛЬКО ЭТО СТОИТ В МОМЕНТ - суммарная потребность в этот час. Максимум по всей
      ленте и есть РАЗМЕР КОШЕЛЬКА: меньше - и в худший час круга не хватит;
    * ОКУПАЕТСЯ ЛИ КРУГ - для каждой спасённой ноги: сколько влито и чем кончилось.
      Нога, которой влили больше, чем она принесла к концу, - это и есть предел, за
      которым круги бросать бессмысленно.
    """
    idx = {s: {e: (fl, mg) for e, fl, mg in v["hours"]} for s, v in legs.items()}
    all_e = sorted({e for v in idx.values() for e in v})
    bal = dict(dep)
    ci = {s: 0 for s in legs}
    hist, need_by_k, peak_need = {}, {}, 0.0
    got_total = {s: 0.0 for s in legs}
    wallet = 0.0
    wallet_peak_need = 0.0
    for e in all_e:
        for s in legs:
            cyc = legs[s]["cycles"]
            while ci[s] < len(cyc) and cyc[ci[s]][0] <= e:
                profit = cyc[ci[s]][1]
                bal[s] += profit
                if sweep > 0 and profit > 0:
                    take = profit * sweep
                    bal[s] -= take
                    wallet += take
                ci[s] += 1
        drowning, need_now = [], 0.0
        for s in legs:
            if e not in idx[s]:
                continue
            fl, mg = idx[s][e]
            if mg <= 0:
                continue
            equity = bal[s] + fl
            if equity / mg * 100.0 < trigger:
                drowning.append(s)
                gap = mg * (trigger / 100.0) - equity
                need_now += gap
                got_total[s] += 0.0
        k = len(drowning)
        hist[k] = hist.get(k, 0) + 1
        if k:
            need_by_k.setdefault(k, []).append(need_now)
            peak_need = max(peak_need, need_now)
            wallet_peak_need = max(wallet_peak_need, need_now)
    return {"hist": hist, "need_by_k": need_by_k, "peak_need": peak_need,
            "wallet_end": wallet, "hours": len(all_e)}


def render_insurance(r: dict, legs: dict, dep: dict) -> str:
    L = ["СТРАХОВАЯ ОЦЕНКА (T-268): сколько держать в кошельке и до каких пор спасать",
         "часов в ленте: %d, ног: %d, капитал по долям: %.0f" % (r["hours"], len(legs), sum(dep.values())),
         "",
         "%-14s %10s %10s %14s %14s" % ("тонет разом", "часов", "доля", "нужно медиана", "нужно максимум")]
    tot = max(1, r["hours"])
    for k in sorted(r["hist"]):
        needs = sorted(r["need_by_k"].get(k) or [0.0])
        med = needs[len(needs) // 2]
        L.append("%-14s %10d %9.1f%% %14.0f %14.0f" % (
            ("никто" if k == 0 else "%d ног" % k), r["hist"][k],
            100.0 * r["hist"][k] / tot, med, max(needs)))
    L += ["",
          "РАЗМЕР КОШЕЛЬКА: %.0f - столько нужно в худший час, чтобы круга хватило всем" % r["peak_need"],
          "накоплено копилкой к концу ленты: %.0f" % r["wallet_end"],
          "",
          "ЧИТАТЬ ТАК: строка «никто» - это доля времени, когда страховка не нужна вовсе;",
          "хвост распределения показывает, страхуем мы одиночную беду или коллективную.",
          "Если максимум приходится на k>=3, кошелёк обязан покрывать КОЛЛЕКТИВНЫЙ случай,",
          "а не типичный - иначе круга не хватит ровно в тот час, ради которого он копился."]
    return chr(10).join(L) + chr(10)


def render(rows: list) -> str:
    L = ["ВЗАИМНАЯ ВЫРУЧКА МЕЖДУ СЧЕТАМИ (T-268): счёт на тикер, помощь с потолком",
         "спасение меняет ВЫЖИВАНИЕ, а не траекторию: кривые записаны неограниченными",
         "",
         "%-26s %7s %7s %8s %9s %11s %11s %11s" % (
             "ветка", "живых", "умерло", "спасений", "помощь",
             "на счетах", "в кошельке", "итог")]
    for name, r in rows:
        if r is None:                       # заголовок блока: правило копилки
            L += ["", name]
            continue
        L.append("%-26s %7d %7d %8d %9.0f %11.0f %11.0f %11.0f" % (
            name, r["alive"], len(r["dead"]), r["rescues"], r["aid"],
            r["final"] - r["wallet"], r["wallet"], r["final"]))
    L += ["",
          "ЧИТАТЬ ТАК: сравнивать надо с ветками БЕЗ спасения на тех же депозитах И НА ТОМ",
          "ЖЕ правиле копилки - иначе польза схемы неотличима от подушки, которую оставила",
          "на счёте невыведенная прибыль. Ветка с кошельком отвечает на отдельный вопрос:",
          "хватает ли КОПИЛКИ там, где живые счета пусты (июль 2022: тонут семеро из",
          "тринадцати, здоровых ноль). Итог - это деньги на счетах ПЛЮС кошелёк; у умершей",
          "ноги счёт закрыт и в итог не входит, а выведенное ею раньше - входит."]
    return "\n".join(L) + "\n"


def self_test() -> int:
    H = 3600
    legs = {
        "A": {"hours": [(i * H, -10.0 * i, 100.0) for i in range(5)],
              "cycles": [(2 * H, 50.0)], "plank": {"capital_so50": 200.0, "floor_curve": 40.0}},
        "B": {"hours": [(i * H, 0.0, 100.0) for i in range(5)],
              "cycles": [(1 * H, 10.0)], "plank": {"capital_so50": 300.0, "floor_curve": 60.0}},
    }
    dep = deposits(legs, "standalone")
    assert dep == {"A": 200.0, "B": 300.0}
    d2 = deposits(legs, "basket")
    assert abs(sum(d2.values()) - joint_capital(legs)) < 1e-6, "доли обязаны складываться в капитал корзины"
    assert d2["B"] > d2["A"], "у кого пол больше, тому и доля больше"

    base = simulate(legs, {"A": 60.0, "B": 300.0}, share=0.0)
    aided = simulate(legs, {"A": 60.0, "B": 300.0}, share=0.2, trigger=150.0)
    assert base["alive"] <= aided["alive"], (base, aided)
    assert aided["rescues"] >= 1, aided
    # ПОТОЛОК ДОНОРА РАБОТАЕТ: больше своей доли никто не отдаёт
    tight = simulate(legs, {"A": 60.0, "B": 300.0}, share=0.2, trigger=150.0, cap_per_donor=0.0)
    assert tight["aid"] == 0.0, tight
    # КОШЕЛЁК: без копилки он пуст и спасать нечем
    dry = simulate(legs, {"A": 60.0, "B": 300.0}, share=0.2, trigger=150.0, from_wallet=True, sweep=0.0)
    assert dry["aid"] == 0.0, dry
    # МАШИНА ВЫВОДА: выведенное не возвращается в торговлю, и подушки нет по построению
    hour = 1.0 / 24.0            # лента самопроверки длиной в часы, не в месяцы
    wm = withdrawal_machine(legs, 1e9, cushion=0.0, every_days=hour)
    assert wm["cash"] > 0 and wm["alive"] == len(legs), wm
    poor_wm = withdrawal_machine(legs, 1.0, cushion=0.0, every_days=hour)
    assert poor_wm["alive"] == 0 and poor_wm["dead_at"] is not None, poor_wm
    # выводить нечего - не выводим в минус
    assert withdrawal_machine(legs, 1e9, every_days=1e6)["payouts"] == 0
    # РЕГУЛЯРНОСТЬ: пустые месяцы считаются, а не пропускаются
    reg = withdrawal_machine(legs, 1e9, every_days=hour)
    assert reg["payouts"] >= reg["paid"], reg
    assert 0.0 <= reg["dry_share"] <= 100.0 and reg["longest_dry"] >= 0, reg
    assert reg["pay_max"] >= reg["pay_median"] >= reg["pay_min"] > 0, reg
    # ПУТЬ ЭКВИТИ: включение track не меняет ни одного итога, только пишет дорогу
    path = []
    same = withdrawal_machine(legs, 1e9, every_days=hour, track=path)
    assert same == reg, (same, reg)
    assert len(path) > 0 and len(path[0]) == 4, path[:2]
    assert path[-1][3] == reg["cash"], (path[-1], reg["cash"])
    # КОПИЛКА (T-457): баланс НИ В ОДИН ЧАС не выше внесённого, и без убытков в кэш
    # уходят ВСЕ тейки до цента (50 у A и 10 у B), а не только свободная маржа
    assert reg["mode"] == "tp" and max(p[2] for p in path) <= 1e9 + 1e-6, path
    assert abs(reg["cash"] - 60.0) < 1e-9 and reg["loss_cycles"] == 0, reg
    # убыток остаётся на счёте, пока его не покроет следующий тейк: -30, потом +50,
    # значит в копилку 20, а не 50 (это ledger.run_withdrawal, а не конфискация)
    lossy = {"L": {"hours": [(i * H, 0.0, 10.0) for i in range(4)],
                   "cycles": [(1 * H, -30.0), (2 * H, 50.0)]}}
    lp = []
    lw = withdrawal_machine(lossy, 1000.0, every_days=hour, track=lp)
    assert abs(lw["cash"] - 20.0) < 1e-9, lw
    assert lw["loss_cycles"] == 1 and abs(lw["loss_sum"] + 30.0) < 1e-9, lw
    assert [round(p[2], 6) for p in lp] == [1000.0, 970.0, 1000.0, 1000.0], lp
    # НАКОПЛЕНИЕ (как кампании): кэша нет, баланс = депозит + все закрытые циклы
    ap = []
    acc = withdrawal_machine(legs, 1e9, every_days=hour, track=ap, mode="accumulate")
    assert acc["cash"] == 0.0 and abs(ap[-1][2] - (1e9 + 60.0)) < 1e-6, (acc, ap[-1])
    # КОНФИСКАЦИЯ (как движок считает просадку): -30 остаётся навсегда, +50 уходит целиком
    cp = []
    cw = withdrawal_machine(lossy, 1000.0, every_days=hour, track=cp, mode="confiscate")
    assert abs(cw["cash"] - 50.0) < 1e-9, cw
    assert [round(p[2], 6) for p in cp] == [1000.0, 970.0, 970.0, 970.0], cp
    # СТАРЫЙ РЕЖИМ ДОСТУПЕН ТОЛЬКО ЯВНО, и в нём прибыль КОПИТСЯ до выплаты - та самая
    # подушка, которой по правилу оператора нет
    mp = []
    old = withdrawal_machine(legs, 1e9, every_days=1e6, track=mp, mode="monthly")
    assert old["mode"] == "monthly" and old["cash"] == 0.0, old
    assert max(p[2] for p in mp) > 1e9, "старый режим обязан показывать подушку"
    try:
        withdrawal_machine(legs, 1e9, mode="раз в месяц")
        raise AssertionError("неизвестный режим вывода обязан отвергаться")
    except ValueError:
        pass
    # подушка окупается за понятный срок, и срок считается из выведенного
    wc = withdrawal_machine(legs, 1e9, cushion=100.0, every_days=hour)
    assert wc["months_to_cushion"] > 0 and wc["cash"] > 0, wc
    # ОБЩИЙ СЧЁТ: радиус поражения равен корзине - пробитие закрывает ВСЁ
    jo = simulate_joint(legs, 1000.0, sweep=0.0)
    assert jo["alive"] in (0, len(legs)), jo
    rich = simulate_joint(legs, 1e9, sweep=0.0)
    assert rich["alive"] == len(legs) and rich["dead_at"] is None, rich
    assert rich["worst_level"] > 50.0, rich
    poor = simulate_joint(legs, 1.0, sweep=0.0)
    assert poor["alive"] == 0 and poor["dead_at"] is not None, poor
    # ПРАВИЛО КОПИЛКИ - КОНФАУНДЕР: невыведенная прибыль остаётся подушкой маржи, поэтому
    # ветки сравнимы только на ОДНОМ sweep (правка оператора 10.09.2026; на живых картах
    # цена ошибки - пять выживших вместо нуля).
    keep = simulate(legs, {"A": 60.0, "B": 300.0}, share=0.0, sweep=0.0)
    give = simulate(legs, {"A": 60.0, "B": 300.0}, share=0.0, sweep=1.0)
    on_acc = lambda r: r["final"] - r["wallet"]
    assert on_acc(keep) > on_acc(give), (keep, give)
    assert give["wallet"] > keep["wallet"] == 0.0, (keep, give)
    wet = simulate(legs, {"A": 60.0, "B": 300.0}, share=0.2, trigger=150.0, from_wallet=True, sweep=1.0)
    assert wet["wallet"] >= 0.0
    txt = render([("контроль", base), ("выручка", aided)])
    assert "ЧИТАТЬ ТАК" in txt and "контроль" in txt
    # КРИЗИСНАЯ ЗАНАЧКА - ЗАЁМ (T-485, 28.09). Одна нога, депозит 1000, маржа 10: тяжёлая сетка
    # уводит плавающий до -1100 (без заначки счёт умирает), лёгкие тейки идут весь путь, тяжёлая
    # закрывается на часе 30 - тейком +50 (заём обязан вернуться целиком на этом тейке) или срезом
    # в убыток -1100 (заём гасят следующие тейки, копилка до того молчит).
    def hang(close_profit, tail_tp=1.0, tail=20):
        fl = [0.0] * 10 + [-100.0 * k for k in range(1, 12)] + [-1100.0] * 9 + [0.0] * tail
        cyc = [(i * H, (1.0 if i < 30 else tail_tp)) for i in range(1, len(fl), 2)] + [(30 * H, close_profit)]
        return {"X": {"hours": [(i * H, fl[i], 10.0) for i in range(len(fl))], "cycles": sorted(cyc)}}
    assert withdrawal_machine(hang(50.0), 1000.0)["alive"] == 0            # без заначки - смерть
    slog = []
    w = withdrawal_machine(hang(50.0), 1000.0, stash=5000.0, stash_log=slog)
    st = w["stash"]
    assert w["alive"] == 1 and abs(st["loan_peak"] - 400.0) < 1e-6, st      # долив ровно до черты 30%
    assert st["returned"] == st["poured"] == 400.0 and st["loan_end"] == 0.0, st
    assert st["stash_left"] == 5000.0, st                                   # заначка снова целая
    assert [x[1] for x in slog if x[0] == "return"] == [30 * H], slog      # вернулся на тейке тяжёлой
    assert w["cash"] > 0                                                    # лёгкие тейки шли в копилку
    k = withdrawal_machine(hang(50.0), 1000.0, stash=5000.0, stash_rule="keep")["stash"]
    assert k["poured"] == 400.0 and k["returned"] == 0.0 and k["deposit_end"] == 1400.0, k
    # срез тяжёлой в убыток: тейки по +100 сначала возвращают счёт к депозиту, потом гасят заём
    # сотнями, и только после этого копилка снова получает деньги
    ctr = []
    c = withdrawal_machine(hang(-1100.0, tail_tp=100.0, tail=30), 1000.0, stash=5000.0, stash_log=slog, track=ctr)
    backs = [x for x in slog if x[0] == "return" and x[1] > 30 * H]
    assert c["alive"] == 1 and c["stash"]["loan_end"] == 0.0 and len(backs) == 4, backs
    assert all(abs(x[2] - 100.0) < 1e-6 for x in backs), backs
    paid_at = min(x[1] for x in backs if x[3] == 0.0)
    cash_at = {e: cs for e, _eq, _b, cs in ctr}
    assert cash_at[paid_at] == cash_at[30 * H] and ctr[-1][3] > cash_at[paid_at], "копилка ждала погашения"
    try:
        withdrawal_machine(hang(50.0), 1000.0, stash=1.0, stash_rule="lend")
        raise AssertionError("неизвестное правило заначки прошло")
    except ValueError:
        pass
    # облачное ревью 29.09: месячный вывод не выплачивает заём как прибыль. Депозит 1000, долив 200 у черты, плавающий
    # вернулся к нулю, тейка нет - заём ещё на счёте; на тейке +50 он возвращается ЦЕЛИКОМ, и только остаток идёт в копилку
    _fl = [-900.0] * 3 + [0.0] * 38
    _leg = {"X": {"hours": [(i * H, _fl[i], 10.0) for i in range(len(_fl))], "cycles": [(30 * H, 50.0)]}}
    _m = withdrawal_machine(_leg, 1000.0, mode="monthly", every_days=0.5, stash=200.0)
    assert _m["alive"] == 1 and _m["stash"]["poured"] == 200.0 and _m["stash"]["loan_end"] == 0.0, _m["stash"]
    assert abs(_m["cash"] - 50.0) < 1e-9, _m["cash"]
    # T-488: совместная маржа символа - сумма сторон (по умолчанию, как всегда) или правило хеджа движка
    assert joint_margin(30.0, 10.0) == 40.0                          # прежнее сложение
    assert joint_margin(30.0, 10.0, 0.5) == 25.0                     # Робо: max - 0.5 x min
    assert joint_margin(30.0, 10.0, 1.0) == 30.0                     # BrokerA: перекрытый объём платит один контракт
    assert joint_margin(0.0, 12.0, 0.5) == 12.0 and joint_margin(7.0, 7.0, 0.5) == 3.5   # ровный хедж: 4x от суммы 14
    import tempfile as _tf
    _p = os.path.join(_tf.mkdtemp(prefix="t268_terms_"), "probe.json")
    with io.open(_p, "w", encoding="utf-8") as _f:
        json.dump({"accounts": {"2000125748": {"margin_so_so": 81.0, "symbols": {
            "A": {"margin_hedged": 100000.0, "contract_size": 100000.0}}}, "67204755": {"error": "нет"}}}, _f)
    assert broker_terms("alfa", _p) == {"stop_out": 81.0, "x_over_c": 1.0, "source": "broker_account_probe.json"}
    try:
        broker_terms("robo", _p)
        raise AssertionError("нечитаемый счёт прошёл молча")
    except SystemExit:
        pass
    print("самопроверка t268_mutual_aid: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--share", type=float, default=0.05, help="доля депозита донора на один взнос")
    ap.add_argument("--trigger", type=float, default=120.0, help="уровень маржи, ниже которого зовут на помощь")
    ap.add_argument("--cap", type=float, default=0.25, help="потолок отданного одним донором, доля депозита")
    ap.add_argument("--sweep", type=float, default=1.0,
                    help="ЧИСТАЯ БАЗА: доля прибыли, выводимая в кошелёк при тейке (1.0 = весь TP)")
    ap.add_argument("--refinance", type=float, default=0.5,
                    help="вторая строка: та же схема, но часть прибыли остаётся работать на счёте")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T268_mutual_aid.txt"))
    ap.add_argument("--insurance", action="store_true",
                    help="страховая оценка: сколько тонет разом, сколько это стоит, размер кошелька")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    legs = load_legs()
    if not legs:
        print("карточек ног не нашлось")
        return 1
    print("ног %d, капитал корзины на общем счёте %.0f, сумма планок %.0f" % (
        len(legs), joint_capital(legs), sum(deposits(legs, "standalone").values())), flush=True)
    if a.insurance:
        dep = deposits(legs, "basket")
        r = insurance(legs, dep, trigger=a.trigger, sweep=a.sweep)
        txt = render_insurance(r, legs, dep)
        print(txt, end="")
        out = a.out.replace(".txt", "_insurance.txt")
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        print("отчёт:", os.path.relpath(out, ROOT))
        return 0
    rows = []
    blocks = [(a.sweep, "БАЗА: весь TP выводится в кошелёк, лот фиксированный")]
    if a.refinance != a.sweep:
        blocks.append((a.refinance,
                       "ВТОРАЯ СТРОКА: %.0f%% прибыли выводится, остальное работает дальше"
                       % (100 * a.refinance)))
    for sweep, tag in blocks:
        rows.append((tag, None))
        for mode in ("standalone", "basket"):
            dep = deposits(legs, mode)
            label = "своя планка" if mode == "standalone" else "доля корзины"
            rows.append(("%s, без помощи" % label,
                         simulate(legs, dep, share=0.0, sweep=sweep)))
            rows.append(("%s, помощь %.0f%%" % (label, 100 * a.share),
                         simulate(legs, dep, share=a.share, trigger=a.trigger,
                                  cap_per_donor=a.cap, sweep=sweep)))
            rows.append(("%s, из кошелька" % label,
                         simulate(legs, dep, share=a.share, trigger=a.trigger,
                                  from_wallet=True, sweep=sweep)))
    txt = render(rows)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
