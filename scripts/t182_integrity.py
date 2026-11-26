#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-182: целы ли карточки, посчитанные в окно голода памяти.

ПОВОД. Сессия починки нашла 31.08, что машина с вечера 30.08 до 19:20
стояла на пределе коммита: служба Realtek утекла ~92 GB, Windows записал 218
событий Resource-Exhaustion за трое суток, а python.exe падал в pandas в
05:23, 07:20, 17:57 и 19:13. Воркеры по ~1 GB спавнились в самый голод.
Аллокация могла отказать и БЕЗ падения - тогда прогон не умирает, а тихо
возвращает урезанный результат.

ЧЕМ ЭТОТ ПРИБОР ОТЛИЧАЕТСЯ ОТ «ПОСЧИТАТЬ БИТЫЕ». Число битых карточек само
по себе не значит ничего: в картотеке 150 590 файлов, и какая-то доля брака
есть всегда - от снятых кампаний, от отменённых тикетов, от нехватки места.
Поэтому здесь считается ДОЛЯ и сравнивается ПАРНО: та же доля внутри окна и
вне его. Вердикт выносит разница, а не абсолютное число. Это тот же урок,
что записан в CLAUDE.md про парный счёт, только применённый к целостности:
без базы «пять битых» одинаково читается и как норма, и как катастрофа.

ЧТО СЧИТАЕТСЯ ПОВРЕЖДЕНИЕМ, тремя разными признаками - потому что голод
памяти проявляется по-разному на разных стадиях записи:
  * НЕЧИТАЕМА - json не разбирается: запись оборвалась на полуслове. Самый
    честный признак, подделать его нечем.
  * БЕЗ МЕТРИК - json целый, но нет ни net_profit_liquidation, ни trades:
    прогон умер до того, как посчитал итог, а обёртка карточку всё равно
    записала.
  * НОЛЬ СДЕЛОК ПРИ ЦЕЛЫХ МЕТРИКАХ - подозрительно, но НЕ улика сама по
    себе: конфиг может честно не открыть ни одной сделки (узкая полоса,
    жёсткие ворота). Поэтому печатается отдельной строкой и сравнивается с
    базой; вердикт даёт превышение над базой, а не факт.

ОКНО ЗАДАЁТСЯ ПО mtime ФАЙЛА, и это осознанное упрощение с известной ценой:
файл, переписанный позже, уедет из окна. Для карточек это безопасно - их
пишут один раз и больше не трогают.

Прогонов НОЛЬ: прибор только читает уже лежащее.
"""
import argparse
import datetime as _dt
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)

# Окно голода, названное сессией починки. Границы держатся здесь, а не в
# командной строке, чтобы повторный запуск судил ТО ЖЕ окно - иначе две
# проверки разойдутся и спорить будет не о чем.
WINDOW_FROM = "2026-08-30 21:00"
WINDOW_TO = "2026-08-31 19:20"

OK = "ok"
UNREADABLE = "unreadable"
NO_METRICS = "no_metrics"
ZERO_TRADES = "zero_trades"
NOT_A_CARD = "not_a_card"
NEVER_RAN = "never_ran"
ERRORED = "errored"
PRUNED = "pruned"

# ТРЕТЬЯ ПРАВКА, И ОБЕ ОШИБКИ БЫЛИ ЛОЖНЫМИ ТРЕВОГАМИ - первый полный проход
# объявил "СЛЕД ЕСТЬ" на 0.57 процентного пункта, и обе половины этого следа
# оказались моими:
#   * СПИСОК - не повреждение. runs.json судьи и repick.json перевыбора это
#     json-СПИСКИ; они разбираются без единой ошибки, но прежний классификатор
#     звал нечитаемым всё, что не словарь. А писались они как раз в окно
#     голода (пересуд шёл 02:00-08:00), то есть весь ложный сигнал садился
#     ровно туда, где я искал настоящий. Нечитаемость - это ОТКАЗ РАЗБОРА и
#     ничего больше.
#   * ОТСЕЧЁННОЕ ИСПЫТАНИЕ - не повреждение. Карточка с pruned_reason это
#     штатная работа optuna: испытание прервано по плану, метрик там не
#     должно быть. В каталоге кампании таких много, и все они попадали в
#     "без метрик".
# Урок ровно тот же, что записан выше про ярлык и объект: прежде чем звать
# что-то поломкой, спроси, не является ли это нормальной формой.

# ВТОРАЯ ПРАВКА ПО ЖИВОМУ ЗАМЕРУ. После отсева отчётов осталось 23 процента
# "без метрик" - и это тоже оказалось не браком, а ДВУМЯ разными вещами,
# слепленными в одну кучу:
#   * test_runs: [] - карточка заведена, но не считалась (запечатанные
#     community-карточки лежат так годами и это норма);
#   * test_run с полем error - прогон СОСТОЯЛСЯ и провалился, причина
#     записана словами.
# Второе для этого расследования - главная улика: если воркер умер от
# нехватки памяти, текст скажет это сам. Слепив их вместе, прибор превращал
# готовый ответ в непрозрачные 23 процента.

# ПОЙМАНО СВОИМ ЖЕ МИНИ-ПРОГОНОМ, и это стоит держать перед глазами: первая
# редакция считала карточкой ЛЮБОЙ json в run_catalog и объявила 24.6
# процента "без метрик". Их там нет - в каталоге живут сводки, джойны и
# отчёты (BASKET_FRONTS_*.json, T076_A0_join.json, TICK_DOCTOR_REPORT.json),
# у которых метрик и не должно быть. Прибор мерил не то, что спрашивали.
# Поэтому не-карточки отсеиваются ЯВНО и СО СЧЁТОМ: молчаливый отсев - это
# как раз способ спрятать следующую такую ошибку.
CARD_MARKERS = ("run_id", "test_runs", "config", "params", "metrics")
# "metrics" в списке потому, что формат карточки менялся и старые лежат
# БЕЗ обёртки test_runs - самопроверка поймала это сразу же, на первом
# прогоне после правки. Ни одна из трёх настоящих не-карточек каталога
# ключа metrics не несёт, так что признак не размывает отсев.


def error_key(err) -> str:
    """Последняя содержательная строка трейсбека - тип исключения.

    Резать текст с НАЧАЛА бесполезно: первые семьдесят знаков любого
    трейсбека это "Traceback (most recent call last)" плюс путь к runpy, и
    четыреста разных отказов схлопываются в одну строку. Отвечает на вопрос
    ровно последняя строка, поэтому группируем по ней.
    """
    s = str(err or "").strip()
    if not s:
        return "(пусто)"
    lines = [x.strip() for x in s.splitlines() if x.strip()]
    return (lines[-1] if lines else s)[:70]


def parse_stamp(s: str) -> float:
    return _dt.datetime.strptime(s, "%Y-%m-%d %H:%M").timestamp()


def classify(card) -> str:
    """Одна карточка -> один из четырёх исходов.

    Принимает уже разобранный json (или None, если он не разобрался), чтобы
    самопроверка могла звать эту функцию без файлов на диске.
    """
    if card is None:
        return UNREADABLE          # только отказ разбора, ничего больше
    if not isinstance(card, dict):
        return NOT_A_CARD          # список/строка: разобрался, но не карточка
    if not any(k in card for k in CARD_MARKERS):
        return NOT_A_CARD
    runs = card.get("test_runs")
    if isinstance(runs, list) and not runs:
        return NEVER_RAN
    tr = runs[0] if isinstance(runs, list) and runs else card
    if not isinstance(tr, dict):
        return NO_METRICS
    if tr.get("error"):
        return ERRORED
    if tr.get("pruned_reason"):
        return PRUNED
    m = tr.get("metrics")
    if not isinstance(m, dict):
        m = tr
    liq = m.get("net_profit_liquidation")
    trades = m.get("trades")
    if liq is None and trades is None:
        return NO_METRICS
    if trades == 0:
        return ZERO_TRADES
    return OK


def scan(root: str, t_from: float, t_to: float, limit: int = 0) -> dict:
    """Обход картотеки. Возвращает счётчики отдельно ВНУТРИ окна и ВНЕ его."""
    inside = {OK: 0, UNREADABLE: 0, NO_METRICS: 0, ZERO_TRADES: 0,
              NOT_A_CARD: 0, NEVER_RAN: 0, ERRORED: 0, PRUNED: 0}
    outside = dict(inside)
    bad_paths = []
    errs_in, errs_out = {}, {}
    n = 0
    unstatted = 0
    for base, _dirs, files in os.walk(root):
        names = set(files)             # T-525 (dw-12 D-F6): a set, the twin test below was a linear scan per gz name (4.5 s at 20 000 cards)
        for f in files:
            if not cardfile.is_card_name(f) or f.startswith("_"):
                continue
            if f.endswith(cardfile.GZ) and f[:-len(cardfile.GZ)] in names:
                continue            # plain twin of a half-compressed card wins
            p = os.path.join(base, f)
            try:
                mt = os.path.getmtime(p)
            except OSError:
                # Ревью 31.08: непрочитанный stat выпадал из знаменателя
                # МОЛЧА - у переписи, чья собственная заявка "тихой потери
                # не было". Счётчик, не строка на каждый файл.
                unstatted += 1
                continue
            n += 1
            if limit and n > limit:
                break
            try:
                card = cardfile.read_json(p)
            except (OSError, ValueError, EOFError):
                # ПОЙМАНО НА ЖИВОЙ КАМПАНИИ 31.08: карточка, прочитанная В
                # МОМЕНТ ЗАПИСИ, не разбирается - и прежняя редакция звала её
                # нечитаемой, то есть повреждённой. При повторном чтении через
                # долю секунды тот же файл разобрался, и таких было 1 из 187.
                # Прибор, который обходит картотеку ПОКА идут кампании, обязан
                # переспросить: иначе он меряет собственную скорость обхода, а
                # не целостность. Один повтор, не цикл - настоящий обрыв не
                # заживает.
                time.sleep(0.05)
                try:
                    card = cardfile.read_json(p)
                except (OSError, ValueError, EOFError):
                    card = None
            verdict = classify(card)
            in_window = t_from <= mt <= t_to
            bucket = inside if in_window else outside
            bucket[verdict] += 1
            if verdict == ERRORED and isinstance(card, dict):
                runs = card.get("test_runs") or []
                msg = ""
                if runs and isinstance(runs[0], dict):
                    msg = error_key(runs[0].get("error"))
                d = errs_in if in_window else errs_out
                d[msg] = d.get(msg, 0) + 1
            if verdict in (UNREADABLE, NO_METRICS) and bucket is inside:
                if len(bad_paths) < 40:
                    bad_paths.append(os.path.relpath(p, ROOT))
        if limit and n > limit:
            break
    return {"inside": inside, "outside": outside, "bad": bad_paths,
            "errs_in": errs_in, "errs_out": errs_out, "unstatted": unstatted}


def share(d: dict, key: str) -> float:
    """Доля СРЕДИ КАРТОЧЕК: не-карточки в знаменатель не входят, иначе
    отчёты в каталоге разбавляли бы долю повреждений и прятали её."""
    tot = sum(v for k, v in d.items()
              if k not in (NOT_A_CARD, NEVER_RAN, PRUNED))
    return (100.0 * d[key] / tot) if tot else 0.0


def mix_shift(res: dict, top: int = 3) -> list:
    """Причины, доминирующие В ОКНЕ и отсутствующие в базе (и наоборот).

    Отвечает на вопрос, которого доля не задаёт: изменилось ли ТО, ОТ ЧЕГО
    падают прогоны. Одинаковая доля при полной смене причин - не "всё как
    обычно", а "сломалось другое место".
    """
    a = res.get("errs_in") or {}
    b = res.get("errs_out") or {}
    if not a:
        return []
    sa, sb = sum(a.values()) or 1, sum(b.values()) or 1
    out = []
    for msg, cnt in sorted(a.items(), key=lambda kv: -kv[1])[:top]:
        share_in = 100.0 * cnt / sa
        share_out = 100.0 * b.get(msg, 0) / sb
        if share_in - share_out < 10.0:
            continue
        out.append("%5.1f%% в окне против %4.1f%% в базе: %s"
                   % (share_in, share_out, msg[:60]))
    return out


def report(res: dict) -> int:
    ins, out = res["inside"], res["outside"]
    skip = (NOT_A_CARD, NEVER_RAN, PRUNED)
    n_in = sum(v for k, v in ins.items() if k not in skip)
    n_out = sum(v for k, v in out.items() if k not in skip)
    print()
    print("ЦЕЛОСТНОСТЬ КАРТОТЕКИ, окно голода %s - %s" % (WINDOW_FROM, WINDOW_TO))
    print("=" * 78)
    print("%-22s %12s %12s %12s" % ("", "в окне", "вне окна", "разница"))
    print("%-22s %12d %12d" % ("карточек", n_in, n_out))
    print("%-22s %12d %12d   (сводки и отчёты, не карточки)"
          % ("отсеяно", ins[NOT_A_CARD], out[NOT_A_CARD]))
    print("%-22s %12d %12d   (заведены, но не считались)"
          % ("не запускались", ins[NEVER_RAN], out[NEVER_RAN]))
    if res.get("unstatted"):
        print("%-22s %12s" % ("НЕ ПРОЧИТАН stat", res["unstatted"]))
    print("%-22s %12d %12d   (штатная отсечка optuna)"
          % ("отсечены", ins[PRUNED], out[PRUNED]))
    print("-" * 78)
    worst = 0.0
    for key, name in ((UNREADABLE, "НЕЧИТАЕМЫХ"),
                      (ERRORED, "с ошибкой прогона"),
                      (NO_METRICS, "без метрик"),
                      (ZERO_TRADES, "ноль сделок")):
        a, b = share(ins, key), share(out, key)
        d = a - b
        worst = max(worst, d) if key != ZERO_TRADES else worst
        print("%-22s %11.2f%% %11.2f%% %+11.2f%%   (%d против %d)"
              % (name, a, b, d, ins[key], out[key]))
    print("-" * 78)
    for label, d in (("В ОКНЕ", res.get("errs_in") or {}),
                     ("вне окна", res.get("errs_out") or {})):
        if not d:
            continue
        print("причины отказов %s (топ 6 из %d видов):" % (label, len(d)))
        for msg, cnt in sorted(d.items(), key=lambda kv: -kv[1])[:6]:
            print("  %5d  %s" % (cnt, msg))
        print()
    if res["bad"]:
        print("битые В ОКНЕ, первые %d:" % min(len(res["bad"]), 40))
        for p in res["bad"][:40]:
            print("   " + p)
        print()
    # Вердикт словами, а не только числом: превышение доли повреждений в
    # окне над базой - это и есть след голода.
    if n_in == 0:
        print("ВЕРДИКТ: в окне не найдено ни одной карточки - проверять нечего.")
        print("  Это САМО ПО СЕБЕ подозрительно, если кампании в это время шли:")
        print("  значит они не дописали НИ ОДНОЙ карточки, и смотреть надо в")
        print("  журналы кампаний, а не в картотеку.")
        return 0
    # СОСТАВ ПРИЧИН - ОТДЕЛЬНЫЙ ВОПРОС, И ОН ВАЖНЕЕ ДОЛИ. Первый честный
    # проход дал доли 2.61 против 2.57 процента и вердикт "следа нет", а
    # состав причин в это время кричал обратное: вне окна это промахи кеша,
    # права доступа и переполнение диска, в окне - 629 отказов выделения
    # памяти из 730. Голод не ДОБАВИЛ отказов, он ПОДМЕНИЛ их причину, и
    # прибор, смотрящий только на долю, это пропускает целиком.
    mix = mix_shift(res)
    if mix:
        print("СМЕНА СОСТАВА ПРИЧИН (доля могла не двинуться - смотри сюда):")
        for line in mix:
            print("  " + line)
        print()
    if worst <= 0.5:
        print("ВЕРДИКТ ПО ДОЛЕ: следа голода в карточках НЕТ - доля повреждений")
        print("  в окне не превышает базу (разница %+.2f пункта)." % worst)
        print("  Это НЕ значит, что голода не было: он мог убить воркеры до")
        print("  записи карточки. Дыры в счёте испытаний ищет другой прибор.")
        return 0
    print("ВЕРДИКТ: СЛЕД ЕСТЬ - доля повреждений в окне выше базы на %.2f"
          % worst)
    print("  процентных пункта. Перечисленные выше карточки пересчитать,")
    print("  выводы, опирающиеся на них, заморозить до пересчёта.")
    return 0


def self_test() -> int:
    # разбор исходов: каждый признак проверяется отдельно, включая тот,
    # который НЕ должен считаться уликой
    assert classify(None) == UNREADABLE
    # СПИСОК РАЗОБРАЛСЯ - значит не нечитаем; это стоило ложной тревоги
    assert classify([1, 2]) == NOT_A_CARD
    assert classify("строка") == NOT_A_CARD
    # ...а нечитаемость это ровно отказ разбора
    assert classify(None) == UNREADABLE
    # отсечённое испытание - штатная работа, а не поломка
    assert classify({"test_runs": [{"pruned_reason": "median"}]}) == PRUNED
    # ошибка важнее отсечки: если прогон УПАЛ, это не отсечка
    assert classify({"test_runs": [{"error": "boom",
                                    "pruned_reason": "median"}]}) == ERRORED
    assert classify({"test_runs": [{"metrics": {}}]}) == NO_METRICS
    # ДВА исхода, которые первая редакция слепила в "без метрик"
    assert classify({"run_id": "x", "test_runs": []}) == NEVER_RAN
    assert classify({"test_runs": [{"error": "MemoryError"}]}) == ERRORED
    # группировка по ПОСЛЕДНЕЙ строке: иначе четыреста разных отказов
    # схлопываются в общее начало трейсбека и причина исчезает
    _tb = ("Traceback (most recent call last):" + chr(10)
           + "  File x, line 1, in <module>" + chr(10)
           + "MemoryError: out of memory")
    assert error_key(_tb) == "MemoryError: out of memory"
    assert error_key("") == "(пусто)"
    assert error_key(None) == "(пусто)"
    # ошибка важнее отсутствия метрик: причина названа, её и печатаем
    assert classify({"test_runs": [{"error": "boom",
                                    "metrics": {}}]}) == ERRORED
    # ...и незапускавшиеся не разбавляют знаменатель, как и не-карточки
    assert share({OK: 1, UNREADABLE: 1, NO_METRICS: 0, ZERO_TRADES: 0,
                  NOT_A_CARD: 98, NEVER_RAN: 900, ERRORED: 0, PRUNED: 500},
                 UNREADABLE) == 50.0
    # НЕ-КАРТОЧКИ, на которых прибор ошибся в первой редакции - именно те
    # формы, что лежат в каталоге на самом деле
    assert classify({"fronts": [], "generated": "x"}) == NOT_A_CARD
    assert classify({"cache_dir": "d", "results": []}) == NOT_A_CARD
    assert classify({"0.01": 1, "1.0": 2}) == NOT_A_CARD
    # ...и они не должны разбавлять знаменатель
    assert share({OK: 1, UNREADABLE: 1, NO_METRICS: 0, ZERO_TRADES: 0,
                  NOT_A_CARD: 98, NEVER_RAN: 0, ERRORED: 0, PRUNED: 0},
                 UNREADABLE) == 50.0
    assert classify({"test_runs": [{"metrics":
                                    {"net_profit_liquidation": 5.0,
                                     "trades": 10}}]}) == OK
    assert classify({"test_runs": [{"metrics":
                                    {"net_profit_liquidation": 0.0,
                                     "trades": 0}}]}) == ZERO_TRADES
    # карточка без обёртки test_runs читается так же - формат менялся
    assert classify({"metrics": {"net_profit_liquidation": 1.0,
                                 "trades": 3}}) == OK
    # доля считается от суммы, а пустой словарь не делит на ноль
    assert share({OK: 1, UNREADABLE: 1, NO_METRICS: 0, ZERO_TRADES: 0},
                 UNREADABLE) == 50.0
    assert share({OK: 0, UNREADABLE: 0, NO_METRICS: 0, ZERO_TRADES: 0},
                 UNREADABLE) == 0.0
    # СМЕНА СОСТАВА видна даже когда доли равны - ради этого функция и есть
    same_rate = {"errs_in": {"MemoryError": 90, "прочее": 10},
                 "errs_out": {"CacheMiss": 90, "прочее": 10}}
    sh = mix_shift(same_rate)
    assert sh and "MemoryError" in sh[0], sh
    # ...и молчит, когда состав тот же
    assert not mix_shift({"errs_in": {"CacheMiss": 90, "x": 10},
                          "errs_out": {"CacheMiss": 90, "x": 10}})
    assert not mix_shift({"errs_in": {}, "errs_out": {"a": 5}})

    # окно разбирается в момент времени и не молчит на мусоре
    assert parse_stamp("2026-08-30 21:00") < parse_stamp("2026-08-31 19:20")
    try:
        parse_stamp("не дата")
    except ValueError:
        pass
    else:
        raise AssertionError("мусорная граница окна принята молча")
    print("самопроверка t182_integrity: OK (смена состава причин видна при "
          "равной доле, восемь исходов, не-карточка "
          "отсеяна и не разбавляет долю, ноль сделок не улика сам по себе, "
          "доля не делит на ноль, окно проверяется)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=os.path.join(ROOT, "run_catalog"))
    ap.add_argument("--from", dest="t_from", default=WINDOW_FROM)
    ap.add_argument("--to", dest="t_to", default=WINDOW_TO)
    ap.add_argument("--limit", type=int, default=0,
                    help="оборвать обход после N файлов (для мини-прогона)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not os.path.isdir(a.root):
        print("ОТКАЗ: нет каталога %s" % a.root)
        return 1
    res = scan(a.root, parse_stamp(a.t_from), parse_stamp(a.t_to), a.limit)
    return report(res)


if __name__ == "__main__":
    raise SystemExit(main())
