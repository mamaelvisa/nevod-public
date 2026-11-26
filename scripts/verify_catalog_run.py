# -*- coding: utf-8 -*-
"""Verify ONE catalog run against the real MT5 tester by run_id - the
generalized successor of verify_v4_top.py (which always took the catalog's
top-1). The tester natively matches the v5 full-costs recipe: swap AND
commission always charged on this demo (proven 2026-07-08), no execution
delay; the pipeline already sends CandlesToOpen1Order=0.

Usage:
    python scripts/verify_catalog_run.py <run_id> [--catalog run_catalog/EURUSD_v5_fullcosts]
                                                  [--symbol EURUSD]
"""
import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.config import (  # noqa: E402
    TUNABLE_FIELDS,
    SupervisorConfig,
    candle_filter_tester_inputs,
    global_tester_inputs,
    per_side_tester_inputs,
)
from python_bridge.search_space import (  # noqa: E402
    replay_carried_reasons, replay_incompatibility_reasons)
from python_bridge.precompute_backtest_overrides import precompute, schedule_path  # noqa: E402
from python_bridge.optimize_supervisor_config import (  # noqa: E402
    run_backtest_pass, _show_terminal_window, _hide_terminal_window,
)

DATE_FROM, DATE_TO, GRACE_DAYS = datetime(2025, 1, 1), datetime(2025, 6, 1), 90
DEPOSIT = 10000.0

# ОКНО И ДЕПОЗИТ СТАЛИ ПАРАМЕТРАМИ (13.08.2026). Они были константами
# модуля, то есть этот скрипт умел проверять ТОЛЬКО опорное окно EURUSD на
# $10k - и не годился ровно там, где реальный проход нужнее всего: когда
# два пути движка разошлись на конкретном окне другого инструмента и надо
# спросить у MT5, кто из них прав. Значения по умолчанию оставлены теми же,
# поэтому любой прежний вызов ведёт себя буква в букву как раньше.


def _snapshot_agent_log(run_id: str, symbol: str, date_from, date_to) -> str | None:
    """Копия лога агента рядом с прогоном, СРАЗУ после прохода (T-069, 15.08).

    Лог агента MT5 держит ТОЛЬКО последний проход. LAB_MANUAL говорит «после
    прохода снимите лог» с 2026-07, но говорит это ПРОЗОЙ - то есть у правила не
    было вызывающего, и оно держалось на памяти оператора. Держалось не всегда:
    15.08 я сам не снял лог штормовой сверки, а следующий же короткий проход его
    затёр, и траекторную сторону T-069 пришлось назначать заново. Инструкция без
    вызывающего - это то же самое, что её отсутствие; проект писал это правило
    про ASCII-линтер и заплатил по нему второй раз здесь.

    Снимок делается в `finally`: проход, упавший по таймауту, оставляет лог
    ЦЕННЕЕ успешного, и терять его - худший из возможных обменов. Отказ копии
    печатается и НЕ роняет сверку: снимок это улика, а не результат.
    """
    import glob
    import shutil
    src = sorted(glob.glob(r"<MT5_TESTER_HOME>\Tester\Agent-*\logs\*.log"),
                 key=os.path.getmtime)
    if not src:
        print("!! лог агента не найден - снимок не сделан", flush=True)
        return None
    dst = os.path.join(ROOT, "scripts",
                       f"_verify_{run_id}_{symbol}_"
                       f"{date_from:%Y-%m-%d}_{date_to:%Y-%m-%d}_agentlog.log")
    try:
        shutil.copy2(src[-1], dst)
    except OSError as e:
        print(f"!! снимок лога агента не удался ({e}) - лог затрут следующий проход",
              flush=True)
        return None
    print(f"снимок лога агента -> {os.path.relpath(dst, ROOT)} "
          f"({os.path.getsize(dst) / 1e6:.1f} МБ)", flush=True)
    return dst


def _fields_lost_on_python_side(cfg) -> dict:
    """{поле: (значение карточки, умолчание)} для полей, которые увидит только
    тестер (T-071, 2026-08-15).

    Питоновская сторона получает `{f: getattr(cfg, f) for f in TUNABLE_FIELDS}`
    - см. вызов run_one_trial. Тестер видит cfg ЦЕЛИКОМ: через эмиссию входов и
    через расписание, которое precompute строит из того же объекта. Поэтому поле
    cfg, отличное от умолчания и не входящее в TUNABLE_FIELDS, доедет до тестера
    и не доедет до питона - и разрыв, который проход потом напечатает, будет
    СОЗДАН ЭТИМ ПРИБОРОМ, а не измерен им.

    ЧТО ЭТО ЛОВИТ СЕГОДНЯ - НИЧЕГО, и это сказано числом. Поле такого рода в
    каталоге ровно одно, use_probe, и оно не сработает: из 17 423 карточек,
    несущих его, True нет НИ В ОДНОЙ, а умолчание датакласса тоже False. То есть
    проверка спящая, дыра структурная, и день, когда кто-то поставит use_probe,
    она встретит громко. Называю это прямо, потому что «поймало ноль» и «нечего
    ловить» - разные утверждения, и первое без второго читается как второе.
    """
    from dataclasses import fields as _dc_fields

    from python_bridge.config import SupervisorConfig
    tunable = set(TUNABLE_FIELDS) | _PASSED_BESIDES_TUNABLE
    ref = SupervisorConfig(symbol=cfg.symbol, timeframe=cfg.timeframe)
    lost = {}
    for f in _dc_fields(cfg):
        if f.name in tunable or f.name in ("symbol", "timeframe"):
            continue
        val, dflt = getattr(cfg, f.name), getattr(ref, f.name, None)
        if val != dflt:
            lost[f.name] = (val, dflt)
    return lost


# Поля, которые питоновская сторона получает ПОМИМО TUNABLE_FIELDS, и потому
# не считаются «потерянными» (T-091, 17.08.2026).
#
# `round_costs_to_cents` - не параметр стратегии, а переключатель МОДЕЛИ
# издержек: тестер и любой реальный брокер книжат комиссию в ЦЕЛЫХ ЦЕНТАХ на
# сделку, движок по умолчанию считает её без округления (эталон детерминизма
# снят при OFF и трогать его нельзя). У поля нет соответствия среди входов
# советника, поэтому сравнивать его нечему - зато от него зависит, совпадёт ли
# уровень тейка: на золоте 0.02 лота центовое округление сдвигает безубыток
# ровно на пол-пункта. Пока поле не проходило в run_one_trial, проверить это
# было нельзя вообще: `--set round_costs_to_cents=1` отвергался сторожем
# потерянных полей, который для этого поля был прав по букве и бесполезен по
# существу.
#
# `mt5_price_rounding` - того же рода (T-091, 17.08): правило нормировки цены,
# у которого нет входа у советника, потому что советник и есть эталон. Без
# него сверка не может показать починку тейка вовсе.
_PASSED_BESIDES_TUNABLE = {"round_costs_to_cents", "mt5_price_rounding"}


def refuse_if_mt5_incompatible(cfg, python_only: bool = False,
                               ack: str | None = None) -> list[str]:
    """Остановить сверку, если конфиг НЕЛЬЗЯ честно сравнивать с MT5.

    Возвращает список причин (пустой = совместим). Вынесено из main отдельной
    функцией только ради теста: гейт, который нельзя проверить иначе как
    глазами, ржавеет ровно так же, как все прочие в этом проекте.
    """
    # СУДИТСЯ ПУТЬ РАСПИСАНИЯ, А НЕ ЭКСПОРТ `.set` (T-104, 17.08.2026).
    #
    # Этот скрипт НИКОГДА не экспортирует .set: он зовёт precompute(), кладёт
    # jsonl в Common\Files и отдаёт советнику через SupervisorReplayFileName -
    # bridge_replay грузит строки, bridge_apply применяет их интервал в
    # интервал. Всё, чей эффект выражается семью полями моста (геометрия,
    # множители, оба переключателя открытия), доезжает ТОЧНО.
    #
    # Прежняя редакция звала setka_incompatibility_reasons(), который судит
    # СОВСЕМ ДРУГОЙ путь - статический экспорт. Из-за этого 16.08 честная
    # сверка штормового окна была объявлена мис-специфицированной по
    # построению, разбор T-091 встал на сутки, а настоящая причина (правило
    # округления цены) нашлась только через сутки. Ворота отвергали не то.
    carried = replay_carried_reasons(cfg)
    reasons = replay_incompatibility_reasons(cfg)
    if carried:
        print(f"\nЗАМЕТКА: конфиг не экспортируется в `.set` ({len(carried)} "
              f"причин), но расписание их ПЕРЕВОЗИТ - сверка честна:")
        for r in carried:
            print(f"   - {r}")
    if not reasons:
        return []
    if python_only:
        print(f"\nЗАМЕТКА: у советника нет такого поведения "
              f"({len(reasons)} причин), но идёт --python-only - "
              f"сравнивать не с чем.")
        return reasons
    print("\nСВЕРЯТЬ НЕЛЬЗЯ: У СОВЕТНИКА НЕТ ТАКОГО ПОВЕДЕНИЯ ВОВСЕ:")
    for r in reasons:
        print(f"   - {r}")
    if not ack:
        raise SystemExit(
            "СВЕРКА ОСТАНОВЛЕНА: перечисленного у реального бота нет как\n"
            "  ПОВЕДЕНИЯ, и расписание его не передаст - оно возит семь полей\n"
            "  (геометрия, множители, два переключателя открытия), а не новые\n"
            "  механизмы. Советник разойдётся ПО ПОСТРОЕНИЮ, а не из-за\n"
            "  дефекта движка.\n"
            "  Либо выключите механизм в конфиге, либо, если сравнение нужно\n"
            "  именно таким, --mt5-incompatible-ack 'причина' - она попадёт\n"
            "  в вывод.")
    print(f"   ПРОДОЛЖАЮ ПО ЯВНОМУ РЕШЕНИЮ: {ack}")
    return reasons


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_id", nargs="?",
                    help="строка реестра каталога; можно не давать, если задан --card")
    # --card (T-070, 2026-08-15): реестр каталога лежит под .gitignore и
    # чистится по расписанию, а этот скрипт брал конфиг ТОЛЬКО из него. 15.08
    # строки 73730c78 в реестре уже не было, хотя сама карточка уцелела - и
    # штатный путь перепроверки штормового окна оказался закрыт ровно тогда,
    # когда понадобился. Тот же класс, что T-053: вывод пережил артефакт, а
    # способ ПЕРЕПРОВЕРИТЬ вывод не пережил. Карточка самодостаточна - в ней
    # лежит тот же config, что скрипт читает по file_path из реестра.
    ap.add_argument("--card", metavar="ПУТЬ",
                    help="взять конфиг прямо из JSON-карточки, минуя реестр "
                         "(нужно, когда run_catalog подметён)")
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog", "EURUSD_v5_fullcosts"))
    ap.add_argument("--symbol", default="EURUSD", help="тикер прогона (должен совпадать с каталогом)")
    ap.add_argument("--from", dest="date_from", default=DATE_FROM.strftime("%Y-%m-%d"),
                    help="начало окна ISO (по умолчанию опорное 2025-01-01)")
    ap.add_argument("--to", dest="date_to", default=DATE_TO.strftime("%Y-%m-%d"),
                    help="конец окна ISO, он же final_grid_date (по умолчанию 2025-06-01)")
    ap.add_argument("--grace-days", type=int, default=GRACE_DAYS,
                    help="хвост после --to, чтобы висящие сетки успели закрыться "
                         "(по умолчанию 90; 0 - остановить тестер ровно на --to)")
    ap.add_argument("--deposit", type=float, default=DEPOSIT,
                    help="депозит прохода (по умолчанию 10000)")
    # ПЕРЕОПРЕДЕЛЕНИЕ ПОЛЕЙ КОНФИГА (13.08.2026). Повод: свечной фильтр
    # vol_candle_max_size=15 - умолчание, откалиброванное под FX. На золоте
    # по $4 385 это 15 центов хода минутной свечи, и реальный EA простоял
    # 29 682 отказа из ~31 700 строк лога агента, то есть проход сравнивал
    # не два движка, а движок с парализованным ботом. Оператор фильтр на
    # своём боте упразднил; чтобы проход был тождествен, его надо гасить и
    # здесь. Ключ общий, а не «выключить свечи»: тот же приём понадобится
    # любому полю, которое разошлось между питоном и EA.
    ap.add_argument("--set", action="append", metavar="ПОЛЕ=ЗНАЧЕНИЕ",
                    help="переопределить поле конфига для этого прохода "
                         "(можно несколько раз), напр. --set vol_candle_max_size=0")
    ap.add_argument("--timeout-sec", type=int, default=900)
    ap.add_argument("--no-adx-gate", action="store_true",
                     help="precompute the replay schedule with use_adx_gate=False "
                          "(2026-07-29: the gate is BAKED into the replay's "
                          "open_first_order flags - a verify pass is NOT inherently "
                          "gate-less; this flag makes it actually so, for ADX A/B "
                          "against a python OFF leg)")
    # ОТПЕЧАТОК ЗАПУСКА И СВОЯ ПИТОНОВСКАЯ СТОРОНА (14.08.2026). Повод -
    # разбор, который стоил ночи: проход гнали с --grace-days 0, а питон
    # рядом считали с умолчанием grace_period_days=21, и он домечал висящую
    # корзину на ТРИ НЕДЕЛИ позже по цене на 42 доллара выше. Разница в
    # 2 321 читалась как дефект движка и им не была. Из четырёх расхождений
    # той ночи ТРИ оказались несовпадением параметров, а не моделью.
    # Отсюда два правила, которые теперь держит код, а не внимательность:
    #   * проход ПЕЧАТАЕТ полный действующий набор параметров;
    #   * с --with-python он САМ считает питоновскую сторону ТЕМИ ЖЕ
    #     значениями, поэтому разойтись им негде.
    ap.add_argument("--with-python", action="store_true",
                    help="посчитать питоновскую сторону теми же параметрами "
                         "и сравнить (иначе печатается только отпечаток)")
    # --python-only (T-069, 15.08): пересчитать ТОЛЬКО питоновскую сторону, не
    # трогая тестер. Нужно, когда проход MT5 уже сделан и его снимок лежит
    # рядом, а переспросить надо питон - например с NEVOD_COST_STATS, чтобы
    # разложить издержки. Раньше это значило либо жечь проход MT5 второй раз,
    # либо звать run_one_trial руками СВОИМ набором аргументов - то есть
    # заводить второй источник параметров ровно там, где весь смысл этого
    # скрипта в одном. Флаг сохраняет отпечаток и все проверки, пропуская
    # только диспатч.
    ap.add_argument("--python-only", action="store_true",
                    help="не запускать MT5, посчитать только питоновскую сторону "
                         "теми же параметрами (проход уже сделан)")
    # 16.08: --python-only ОДИН, без --with-python, не считал НИЧЕГО. Он
    # выключал диспатч, а питоновская сторона висела под `if args.with_python`,
    # так что флаг печатал отпечаток и выходил с нулём измеренного - при
    # собственной справке «посчитать только питоновскую сторону». Ровно тот
    # класс, за который тут уже платили (пилот Т76: шестнадцать прогонов, у
    # каждого арм молча равен базе). Флаг теперь ВКЛЮЧАЕТ питоновскую сторону,
    # а не только выключает MT5.
    ap.add_argument("--mt5-incompatible-ack", metavar="ПРИЧИНА",
                    help="T-091: сверять с MT5 конфиг, у которого есть механизмы "
                         "без соответствия в реальном .set. Причина обязательна и "
                         "печатается в выводе - флаг без неё обходом не считается")
    # --basket-trace (T-091, 17.08). Питоновский дамп корзин снимался до сих пор
    # ОТДЕЛЬНОЙ командой со СВОИМ набором аргументов (scripts/fill_price_diff.py
    # пишет собственный драйвер и зовёт run_one_trial с use_interleaved=False,
    # тогда как этот скрипт зовёт с True). То есть след, которым сверяют
    # траекторию, снимался НЕ с того прогона, чей результат сравнивают с
    # тестером, - ровно тот класс, ради которого здесь вообще появился
    # run_params: «один источник значений для ОБЕИХ сторон». Флаг снимает след
    # с ТОГО ЖЕ вызова run_one_trial, что печатает расхождение.
    ap.add_argument("--basket-trace", metavar="ПУТЬ",
                    help="снять NEVOD_BASKET_TRACE с питоновской стороны этого же "
                         "прохода (нужен --with-python или --python-only)")
    ap.add_argument("--allow-degenerate", action="store_true",
                    help="T-180 п.3: пропустить ТОЛЬКО отказ ворот «кап лота округляется в 0.00» - "
                         "прогон нужен, чтобы увидеть, что делает настоящий тестер с такой стороной")
    ap.add_argument("--no-save", action="store_true",
                     help="don't persist the MT5 result as a new engine=\"mt5\" test_run "
                          "(2026-07-12 default: save) - print-only, e.g. for a one-off spot check")
    args = ap.parse_args()
    if args.python_only:
        args.with_python = True
    # Взводится ДО первого импорта движка: tick_core читает путь на импорте
    # модуля (_BASKET_TRACE_PATH), а верхние импорты этого скрипта его не
    # тянут - проверено. Модуль всё же патчится по месту, если кто-то втянет
    # его раньше: иначе флаг молча не сработает, а молчащий след хуже, чем его
    # отсутствие - его принимают за пустой результат.
    if args.basket_trace:
        if not args.with_python:
            raise SystemExit("--basket-trace без --with-python/--python-only: "
                             "снимать след не с чего")
        trace_path = args.basket_trace if os.path.isabs(args.basket_trace) \
            else os.path.join(ROOT, args.basket_trace)
        os.makedirs(os.path.dirname(trace_path) or ".", exist_ok=True)
        if os.path.exists(trace_path):
            os.remove(trace_path)
        os.environ["NEVOD_BASKET_TRACE"] = trace_path
        _tc = sys.modules.get("python_bridge.engine.tick_core")
        if _tc is not None:
            _tc._BASKET_TRACE_PATH = trace_path
        args.basket_trace = trace_path
    symbol = args.symbol
    date_from = datetime.fromisoformat(args.date_from)
    date_to = datetime.fromisoformat(args.date_to)
    if date_to <= date_from:
        raise SystemExit(f"окно пустое: --from {args.date_from} --to {args.date_to}")

    if not args.run_id and not args.card:
        raise SystemExit("нужен либо run_id из реестра, либо --card ПУТЬ к карточке")

    if args.card:
        doc_path = args.card if os.path.isabs(args.card) else os.path.join(ROOT, args.card)
        if not os.path.exists(doc_path):
            raise SystemExit(f"карточки нет: {doc_path}")
        with open(doc_path, encoding="utf-8") as f:
            doc = json.load(f)
        c = doc["config"]
        row = {"run_id": doc.get("run_id") or os.path.basename(doc_path)}
        # У карточки нет строки test_runs, то есть НЕТ сохранённого
        # питоновского результата для сравнения. Это не потеря: с --with-python
        # питоновская сторона всё равно считается заново теми же параметрами, а
        # именно ЭТО сравнение честное - сохранённая строка почти всегда снята
        # на другом окне (в замере 14.08 она и была с другого).
        print(f"VERIFY: карточка {doc_path}")
        print(f"  run_id={row['run_id']} (реестр не читался)")
        if not args.with_python:
            print("  ВНИМАНИЕ: без --with-python сравнивать будет не с чем - "
                  "у карточки нет сохранённой питоновской строки")
    else:
        conn = sqlite3.connect(os.path.join(args.catalog, "registry.sqlite3"))
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT r.run_id, r.file_path, t.recovery_factor, t.profit, t.equity_dd, t.trades "
            "FROM runs r JOIN test_runs t ON r.run_id = t.run_id "
            "WHERE r.run_id = ? AND t.recovery_factor IS NOT NULL", (args.run_id,)
        ).fetchone()
        conn.close()
        if row is None:
            raise SystemExit(f"run_id {args.run_id} not found (or has no completed test_run). "
                             f"Если каталог подметён, а карточка цела - дайте --card ПУТЬ")

        doc_path = row["file_path"]
        if not os.path.isabs(doc_path):
            doc_path = os.path.join(ROOT, doc_path)
        with open(doc_path, encoding="utf-8") as f:
            c = json.load(f)["config"]

        print(f"VERIFY: run_id={row['run_id']}")
        print(f"  python: profit={row['profit']}, equity_dd={row['equity_dd']}, "
              f"recovery_factor={row['recovery_factor']}, cycles={row['trades']}")
    print(f"  config: {json.dumps(c)}")

    # 2026-07-12 fix: the config dict stored in a catalog card is
    # TUNABLE_FIELDS (post buy/sell-independence expansion, ~117 keys - see
    # config.py's module docstring), not the pre-expansion symmetric
    # grid_step_base_pips/etc names this used to construct SupervisorConfig
    # from directly - SupervisorConfig() no longer accepts those kwargs at
    # all (TypeError before a single pass ran, this script was dead code).
    # Rebuilt on load_best()'s own tolerant per-field pattern instead of a
    # fixed kwarg list, so it survives future TUNABLE_FIELDS growth the same
    # way load_best() already does, and doesn't silently drop buy/sell
    # independence back to one shared value.
    cfg = SupervisorConfig(symbol=symbol, timeframe="H1")
    for field in TUNABLE_FIELDS:
        if field in c:
            setattr(cfg, field, c[field])
    cfg.use_probe = c.get("use_probe", False)
    if args.no_adx_gate:
        cfg.use_adx_gate = False

    overrides = {}
    for item in args.set or []:
        field, sep, raw = item.partition("=")
        field, raw = field.strip(), raw.strip()
        if not sep or not hasattr(cfg, field):
            raise SystemExit(f"--set {item}: нет такого поля конфига")
        cur = getattr(cfg, field)
        try:
            if isinstance(cur, bool):
                val = raw.lower() in ("1", "true", "да", "yes")
            elif isinstance(cur, int):
                val = int(raw)
            elif isinstance(cur, float):
                val = float(raw)
            else:
                val = raw
        except ValueError:
            raise SystemExit(f"--set {item}: не привожу {raw!r} к типу {type(cur).__name__}")
        overrides[field] = (cur, val)
        setattr(cfg, field, val)
    if overrides:
        print("ПЕРЕОПРЕДЕЛЕНО (проход НЕ по карточке):")
        for f, (was, now) in overrides.items():
            print(f"   {f}: {was} -> {now}")
        # Сохранять такой результат под run_id карточки нельзя: в каталоге
        # появился бы прогон, у которого конфиг не тот, что в документе, и
        # никто бы этого потом не увидел. Тот же класс, что период из
        # констант, только дороже.
        if not args.no_save:
            raise SystemExit("--set вместе с сохранением запрещён: результат "
                             "не соответствует конфигу карточки. Добавьте --no-save")

    problems = cfg.validate()
    if args.allow_degenerate:
        # T-180 p.3 (07.09.2026): the python gate refuses a side whose lot cap
        # rounds to 0.00 (p.1); this run exists to watch what the REAL tester
        # does with exactly that side, so that one reason is waved through,
        # loudly, and nothing else is.
        waved = [r for r in problems if "округляется в 0.00 лота" in r]
        if waved:
            print("  ДОПУЩЕНО --allow-degenerate (T-180 п.3, проверка брокера): " + "; ".join(waved))
        problems = [r for r in problems if r not in waved]
    if problems:
        raise SystemExit("config invalid?! " + "; ".join(problems))

    # СНАЧАЛА - СРАВНИМ ЛИ КОНФИГ ВООБЩЕ, и только потом искать дефект движка.
    #
    # Повод, 16.08.2026 (T-091). Сверка конфига 73730c78 с реальным MT5 дала
    # расхождение тейка на один пункт, и вечер ушёл на три НЕВЕРНЫХ адреса -
    # переоткрытие после тейка, костовый член, ярус, - каждый со своим прогоном
    # движка и разбором MQL. Настоящая причина: у карточки включено
    # волатильность-адаптивное масштабирование сетки и TP, которого у Setka нет
    # вовсе, поэтому советник шёл на СТАТИЧЕСКОМ B_TakeProffit=58 (объявлен
    # один раз в 00:00:00), а питон - на 74 из расписания режимов, с 59 разными
    # значениями за прогон. Сравнивались две разные стратегии, и совпадение
    # денег в -0.10% было удачей двух разнонаправленных различий.
    #
    # Ответ всё это время лежал в ОДНОМ вызове, который стоит здесь. Проверка
    # идёт по ЭФФЕКТИВНОМУ конфигу - после --set и --no-adx-gate, - потому что
    # ими несовместимость как раз и снимают (vol_ratio_min/max в 1.0,
    # use_adx_gate в False). Клапан именованный, с обязательной причиной: тот
    # же идиом, что --skip-screen и --below-floor-ack, и по той же причине -
    # флаг без причины обходом не считается.
    refuse_if_mt5_incompatible(cfg, python_only=args.python_only,
                               ack=args.mt5_incompatible_ack)

    # ОДИН источник значений для ОБЕИХ сторон - ничего не набирается руками
    # повторно. Всё, что ниже уходит и в тестер, и в run_one_trial.
    run_params = {
        "symbol": symbol,
        "date_from": f"{date_from:%Y-%m-%d}",
        "date_to": f"{date_to:%Y-%m-%d}",
        "grace_days": args.grace_days,
        "deposit": args.deposit,
        "leverage": 500,
        "model": 4,
        "max_spread_tester": 50,
        "enable_swap": True,
        "enable_commission": True,
        "delay_ms": (0, 0),
        "adx_gate": not args.no_adx_gate,
        "overrides": {k: v[1] for k, v in overrides.items()} or None,
    }
    print("\nОТПЕЧАТОК ЗАПУСКА (одинаков для обеих сторон):")
    for k, v in run_params.items():
        print(f"   {k:<18} {v}")

    # ПОКРЫТИЕ, а не совпадение значений (T-071, 15.08). Сверять поле-в-поле
    # тут нечего: обе стороны читают ОДИН объект cfg, и такая сверка сошлась бы
    # всегда, ничего не доказывая. Ломались сверки иначе - полем, которое ВИДИТ
    # одна сторона и НЕ ВИДИТ другая:
    #   * питон получает только TUNABLE_FIELDS (см. вызов run_one_trial ниже),
    #     а тестер видит весь cfg - через эмиссию входов и через расписание,
    #     которое precompute строит из cfg целиком;
    #   * значит любое поле cfg, отличное от умолчания и не входящее в
    #     TUNABLE_FIELDS, уезжает в MT5 и молча теряется на питоновской стороне.
    # Отпечаток описывал НАМЕРЕНИЕ и о таком поле не говорил ничего. Теперь
    # проход ОТКАЗЫВАЕТСЯ, а не печатает расхождение, которое сам же и создал.
    _lost = _fields_lost_on_python_side(cfg)
    if _lost:
        print("\nПОЛЯ, КОТОРЫЕ УВИДИТ ТОЛЬКО ТЕСТЕР:")
        for f, (val, dflt) in sorted(_lost.items()):
            print(f"   {f:<34} карточка {val!r}, питон возьмёт умолчание {dflt!r}")
        raise SystemExit(
            "ОТКАЗ: стороны считали бы РАЗНЫЕ конфиги. Перечисленные поля не "
            "входят в TUNABLE_FIELDS, поэтому в run_one_trial не попадут, а в "
            "тестер попадут - через расписание и эмиссию входов. Печатать "
            "расхождение после этого нельзя: оно будет создано самим прибором. "
            "Либо внесите поле в TUNABLE_FIELDS, либо верните его к умолчанию.")

    tester_to = date_to + timedelta(days=args.grace_days)
    out = schedule_path(symbol, file_name=f"setka_verify_{row['run_id']}_{symbol}.jsonl")
    print(f"окно {date_from:%Y-%m-%d}..{date_to:%Y-%m-%d}"
          f" (+{args.grace_days} д хвоста -> тестер до {tester_to:%Y-%m-%d}),"
          f" депозит {args.deposit:,.0f}")
    print(f"precomputing schedule -> {out}")
    precompute(cfg, date_from, tester_to, lookback_bars=400, out_path=out)

    # ЧТО СОВЕТНИК ПОЛУЧИТ НА САМОМ ДЕЛЕ (T-071). Отпечаток выше описывает
    # ПОСТАНОВКУ; эта таблица - ГЕОМЕТРИЮ, и её отсутствие стоило разбора T-041:
    # штормовое окно 14.08 шло по золоту с еврошными GridStep=22 / TakeProffit=21
    # при собственных 237/144 и 41/58, и увидеть это можно было только в логе
    # агента ПОСЛЕ прохода. Теперь видно ДО. Печатается пер-сторонняя первичная
    # геометрия - то, чем корзина усредняется; остальные входы уезжают тем же
    # блоком и в лог не выносятся, иначе таблицу перестанут читать.
    _per_side = per_side_tester_inputs(cfg)
    print("\nГЕОМЕТРИЯ, КОТОРАЯ УЕДЕТ В СОВЕТНИК:")
    print(f"   {'вход':<16} {'buy':>20} {'sell':>20}")
    for _ea in ("GridStep", "TakeProffit", "Mult", "MultStop", "MaxLotCoef"):
        print(f"   {_ea:<16} {_per_side.get('B_' + _ea)!s:>20} "
              f"{_per_side.get('S_' + _ea)!s:>20}")
    print(f"   {'MaxOpenOrders':<16} {cfg.max_open_orders_base_buy!s:>20} "
          f"{cfg.max_open_orders_base_sell!s:>20}")

    print(f"dispatching MT5 pass (Model={run_params['model']}, "
          f"leverage={run_params['leverage']}, deposit={run_params['deposit']:,.0f})...")
    # per_side_inputs/global_inputs (2026-07-12 fix, same as above): without
    # these the pass ran with whatever the already-open Tester Settings tab
    # happened to carry over from a PRIOR pass (per_side_tester_inputs'
    # docstring - the real 2026-07-11 ReflectSellSettingsToBuy incident this
    # project's "always explicit, never diff-based" rule exists to prevent).
    # candles_min_pips_override no longer exists on run_backtest_pass - the
    # whole candle-filter cluster is now ALWAYS emitted explicitly via
    # candle_filter_tester_inputs(), same safety-belt reasoning.
    global_inputs = {**candle_filter_tester_inputs(cfg), **global_tester_inputs(cfg)}

    # W6a (ROADMAP.md, 2026-07-14, user idea): terminal64 is hidden by
    # default between real MT5 passes - show it (unhide + un-minimize) for
    # the WHOLE duration of this actual Tester pass (tester_control reads
    # the Start/Stop button's pixel color, which needs the window genuinely
    # rendered), then hide it again unconditionally, success or failure -
    # a raised exception must not leave the terminal visibly stuck open.
    if args.python_only:
        print("--python-only: проход MT5 НЕ запускается, считаю только питон")
        result = {}
    else:
        _show_terminal_window()
    try:
        result = {} if args.python_only else run_backtest_pass(
            seq=int(time.time() * 1000), ea_name="release5", symbol=symbol, timeframe="H1",
            date_from=date_from, date_to=tester_to, replay_file_name=os.path.basename(out),
            # ИЗ run_params, а не литералами (T-071, 15.08). Те же три числа
            # были набраны здесь ВТОРОЙ раз, рядом с отпечатком, который их
            # печатает. Комментарий над run_params обещает «один источник для
            # обеих сторон», и для этих трёх он обещал неправду: правка литерала
            # в одном месте оставила бы отпечаток честно печатать старое
            # значение, а тестер получал бы новое. Отпечаток, описывающий не тот
            # прогон, - это тот же класс, что стоил разбора T-016.
            deposit=run_params["deposit"], currency="USD",
            leverage=run_params["leverage"], model=run_params["model"],
            max_spread=run_params["max_spread_tester"],
            final_grid_date=date_to.strftime("%Y.%m.%d"),
            timeout_sec=args.timeout_sec,
            per_side_inputs=per_side_tester_inputs(cfg),
            max_open_orders=(cfg.max_open_orders_base_buy, cfg.max_open_orders_base_sell),
            global_inputs=global_inputs,
        )
    finally:
        if not args.python_only:
            _hide_terminal_window()
            _snapshot_agent_log(row["run_id"], symbol, date_from, date_to)

    if not args.python_only:
        print()
        print(f"REAL MT5 : {result}")

    # ТИКОВОЕ ПОКРЫТИЕ - ПОВОД ПОСМОТРЕТЬ В ЛОГ АГЕНТА, А НЕ ПРИГОВОР.
    # 13.08.2026: сначала здесь стояло «РЕЗУЛЬТАТ НЕ ЧИТАТЬ» по одному полю
    # real_ticks_begin, и оно соврало на первом же применении. Поле сказало
    # «тики с 19-го из двадцати дней», а лог агента показал, что тестер
    # прошёл ВСЁ окно: 2026.01.01 00:00:00 -> 2026.01.19 19:45:59,
    # 4 311 166 тиков. Заодно у структуры было total_minutes=0, то есть она
    # вообще не заполнена - судить по ней было нечем.
    # Правило, оплаченное дважды за вечер: прибор, который кричит, обязан
    # говорить, ЧЕМ проверить его собственный крик.
    cov = result.get("tick_coverage") or {}
    begin = cov.get("real_ticks_begin")
    if begin:
        try:
            first = datetime.strptime(str(begin), "%Y.%m.%d %H:%M:%S")
        except ValueError:
            first = None
        if first and first > date_from:
            lost = (first - date_from).days
            trust = "" if cov.get("total_minutes") else \
                " (структура покрытия ПУСТА, total_minutes=0 - поле ненадёжно)"
            print(f"?? покрытие: real_ticks_begin {begin} против начала окна "
                  f"{date_from:%Y.%m.%d}, разрыв {lost} д{trust}")
            print("   ПРОВЕРИТЬ ПО ЛОГУ АГЕНТА - он единственный говорит, что "
                  "тестер прошёл на самом деле:")
            print(r"   <MT5_TESTER_HOME>\Tester\Agent-127.0.0.1-3000\logs\<дата>.log"
                  " (UTF-16), строки Tester 'ticks, bars generated'")
            print("   Если окно действительно обрезано - прогреть базу: "
                  "python -X utf8 scripts/warm_terminal_bases.py "
                  f"--symbols {symbol} --from {date_from:%Y-%m-%d} "
                  f"--to {date_to:%Y-%m-%d}")

    if args.with_python:
        # ТА ЖЕ функция, ТЕ ЖЕ значения из run_params - разойтись негде.
        # Именно это, а не аккуратность, закрывает класс ошибки, стоивший
        # ночи: раньше питоновскую сторону запускали отдельной командой и
        # любое поле могло молча отличаться.
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        print("\nсчитаю питоновскую сторону теми же параметрами ...", flush=True)
        py = run_one_trial(
            {f: getattr(cfg, f)
             for f in list(TUNABLE_FIELDS) + sorted(_PASSED_BESIDES_TUNABLE)
             if hasattr(cfg, f)},
            symbol, date_from, date_to,
            check_stop_out=True, truncate_at_stop_out=True, use_ledger_sweep=True,
            enable_swap=run_params["enable_swap"],
            enable_commission=run_params["enable_commission"],
            delay_min_ms=run_params["delay_ms"][0], delay_max_ms=run_params["delay_ms"][1],
            account_leverage=run_params["leverage"],
            reference_deposit=run_params["deposit"],
            grace_period_days=run_params["grace_days"],
            use_interleaved=True,
        )
        pm = py.get("metrics", py)
        p_liq = float(pm.get("net_profit_liquidation") or 0.0)
        print(f"\nPYTHON (те же параметры): net "
              f"{float(pm.get('net_profit') or 0):,.2f}  liq {p_liq:,.2f}")
        if args.basket_trace:
            # Судить след, а не констатировать запуск: пустой файл здесь
            # означал бы, что путь взведён после импорта tick_core, и следующий
            # шаг сравнивал бы ноль корзин с тремя тысячами, приняв это за
            # расхождение движков.
            n_close = 0
            if os.path.exists(args.basket_trace):
                with open(args.basket_trace, encoding="utf-8", errors="replace") as _f:
                    n_close = sum(1 for _l in _f if _l.startswith("CLOSE "))
            if not n_close:
                raise SystemExit(
                    f"--basket-trace: в {args.basket_trace} НЕТ ни одной строки "
                    "CLOSE. Путь взведён слишком поздно (tick_core уже был "
                    "импортирован) либо прогон не закрыл ни одной корзины - "
                    "сравнивать по такому следу нельзя.")
            print(f"след корзин: {args.basket_trace} ({n_close} закрытий)")
        if args.python_only:
            # Сравнивать не с чем и говорить об этом ОБЯЗАТЕЛЬНО: раньше здесь
            # печаталось "REAL MT5: profit 0.00" и расхождение -100%, то есть
            # число, похожее на разрыв движков и им не являющееся.
            print("REAL MT5                : не запускался (--python-only), "
                  "сравнивать не с чем")
        else:
            t_profit = float(result.get("profit") or 0.0)
            base = max(abs(t_profit), abs(p_liq), 1.0)
            gap = 100.0 * (p_liq - t_profit) / base
            print(f"REAL MT5                : profit {t_profit:,.2f}")
            print(f"РАСХОЖДЕНИЕ по ликвидации: {p_liq - t_profit:+,.2f} "
                  f"({gap:+.2f}% от большей по модулю базы)")
            # Полоса паритета лаборатории +-2% на профите; на базе около нуля
            # процент не значит ничего - об этом сказано, а не замолчано.
            if abs(t_profit) < 2000.0:
                print("   БАЗА МАЛА (|profit| < 2000): процент здесь не показатель, "
                      "судить по абсолюту и по составу сделок")
            elif abs(gap) > 2.0:
                print("   ВНЕ ПОЛОСЫ ПАРИТЕТА +-2% - см. LAB_MANUAL, эскалация")

    # СРАВНЕНИЕ С КАРТОЧКОЙ ИМЕЕТ СМЫСЛ ТОЛЬКО НА ЕЁ ЖЕ ОКНЕ. С --from/--to
    # в карточке лежит python по ДРУГОМУ окну, и разность двух разных
    # экспериментов печаталась как "profit gap: -99.60%" - число, которое
    # выглядит как расхождение движков и им не является.
    own_window = (args.date_from == DATE_FROM.strftime("%Y-%m-%d")
                  and args.date_to == DATE_TO.strftime("%Y-%m-%d"))
    if args.card:
        # У карточки нет строки test_runs - печатать нечего, и это ЛУЧШЕ, чем
        # печатать число с другого окна (см. комментарий выше).
        print("PYTHON   : сохранённой строки нет (шли по --card); честное "
              "сравнение - только свежий прогон выше, с --with-python")
    else:
        print(f"PYTHON   : profit={row['profit']}, equity_dd={row['equity_dd']}, "
              f"recovery_factor={row['recovery_factor']}")
        if own_window:
            gap = (result["profit"] - row["profit"]) / abs(row["profit"]) * 100 \
                if row["profit"] else float("nan")
            print(f"profit gap: {gap:+.2f}%")
        else:
            print("   ^ это питон ПО ОКНУ КАРТОЧКИ, не по запрошенному "
                  f"{date_from:%Y-%m-%d}..{date_to:%Y-%m-%d} - расхождение "
                  "не считаю, сравнивать надо со своим питоновским прогоном.")

    if args.card and not args.no_save:
        print("не сохраняю: --card идёт мимо реестра, писать результат некуда "
              "(добавьте --no-save, чтобы убрать это сообщение)")
    elif not args.no_save:
        # 2026-07-12 (GUI request - "Верификация в MT5" needs a real
        # comparison table, which needs the MT5 result actually persisted
        # somewhere queryable): this script previously only printed to
        # stdout/the queue ticket's captured log - never wrote back to the
        # catalog, so there was no structured way to compare a card's
        # python vs real-MT5 result later. Whatever keys `result` carries
        # (bridge_result.mqh's own OnTester() output schema - not
        # enumerated here, just passed through) land verbatim as this new
        # test_run's metrics, same as every other add_test_result() caller.
        from python_bridge.catalog.store import RunCatalog
        catalog = RunCatalog(args.catalog)
        try:
            catalog.add_test_result(
                row["run_id"], engine="mt5",
                # ОКНО БЕРЁТСЯ ИЗ АРГУМЕНТОВ, а не из константы: иначе проход
                # по другому окну сохранился бы в каталог под опорными датами
                # и стал бы тихой порчей карточки.
                period=(date_from.date().isoformat(), date_to.date().isoformat()),
                metrics=result,
            )
        finally:
            catalog.close()
        print(f"saved: engine=\"mt5\" test_run appended to {row['run_id']}")


if __name__ == "__main__":
    main()
