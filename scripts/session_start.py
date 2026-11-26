#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Брифинг на старте сессии: где мы, что открыто, что крутится, что подозрительно.

Заменяет рукописные файлы-хендоффы (docs/tasks/СТАРТ_СЛЕДУЮЩЕЙ_СЕССИИ_*.md),
которые писались руками каждый раз и устаревали к следующему утру.

Главное, ради чего это код, а не документ: раздел «ЧТО КРУТИТСЯ» считает по
каждому долгоживущему процессу отношение CPU ко времени жизни И свежесть его
лога. Это ровно тот замер, который 14.08 пришлось делать руками, чтобы понять,
что t39_exact_joint не завис, а честно жжёт ядро 57 часов, напечатав пять строк
при старте. Класс «жив, молчит, ничего не делает» стоил проекту больше всего
часов, и распознавать его должен прибор, а не глаз оператора.

Читается так:
    CPU/wall ~1.0 и лог свежий   - работает и рассказывает об этом
    CPU/wall ~1.0 и лог мёртвый  - работает МОЛЧА: неотличим от зависшего (T-006)
    CPU/wall ~0.0 и лог мёртвый  - ждёт или завис. Смотреть руками.

    python -X utf8 scripts/session_start.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Опознание процессов и приговор «работает / молчит» живут в
# python_bridge/procwatch.py - тем же кодом пользуется scripts/health_sweep.py,
# который гоняет планировщик. Две копии этой логики уже расходились.
from python_bridge import procwatch  # noqa: E402


def _hr(title: str) -> None:
    print()
    print("=" * 72)
    print(title)
    print("=" * 72)


def _sh(argv: list[str], timeout: int = 20) -> str:
    try:
        p = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        return ((p.stdout or "") + (p.stderr or "")).strip()
    except Exception as exc:                                    # noqa: BLE001
        return f"(не удалось: {exc})"


def section_git() -> None:
    _hr("ГДЕ МЫ")
    print(_sh(["git", "log", "-1", "--format=%h  %ad  %s", "--date=format:%d.%m %H:%M"]))
    print(f"ветка: {_sh(['git', 'rev-parse', '--abbrev-ref', 'HEAD'])}")
    all_lines = [ln for ln in _sh(["git", "status", "--porcelain"]).splitlines() if ln]
    dirty = [ln for ln in all_lines if "tick_cache/" not in ln]
    # tick_cache ОТДЕЛЬНО, но НИКОГДА не молча. 15.08: я двое суток отчитывался
    # «дерево чистое», прогоняя git status через grep -v tick_cache/, и под
    # фильтром лежали 28 незакоммиченных spec.json с расписаниями сессий - без
    # них symbol_spec.py:259 ОТКАЗЫВАЕТСЯ считать символ, то есть закоммиченный
    # репозиторий не мог посчитать ни одного. Поймал это человек, посмотревший
    # нефильтрованный вывод. Фильтр ради удобства чтения становится слепым
    # пятном ровно там, где его перестают замечать, поэтому здесь он считает.
    cache = [ln for ln in all_lines if "tick_cache/" in ln]
    if dirty:
        print(f"НЕЗАКОММИЧЕНО ({len(dirty)}, кроме tick_cache):")
        for ln in dirty[:12]:
            print(f"  {ln}")
        if len(dirty) > 12:
            print(f"  ... и ещё {len(dirty) - 12}")
    else:
        print("вне tick_cache незакоммиченного нет")
    if cache:
        mod = sum(1 for ln in cache if ln[:2].strip() == "M")
        new = sum(1 for ln in cache if ln.startswith("??"))
        print(f"в tick_cache: {len(cache)} записей ({mod} изменённых, {new} новых)")
        if mod:
            print("  !! ИЗМЕНЁННЫЕ spec.json несущие: без блока sessions движок "
                  "ОТКАЗЫВАЕТСЯ считать символ (symbol_spec.py:259)")
    else:
        print("в tick_cache чисто")


def section_tasks() -> None:
    _hr("ЧТО ОТКРЫТО")
    out = _sh([sys.executable, "-X", "utf8",
               os.path.join(ROOT, "scripts", "tasks.py")])
    print(out or "(реестр не прочитан)")
    # ОТСТРАНЁННЫЕ СИМВОЛЫ печатаются здесь же (11.09): запрет исполняется в
    # champions.effective(), но агент должен знать о нём ДО того, как соберёт
    # список ног, иначе кампания упадёт на середине вместо того, чтобы не начаться.
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        from symbol_bans import load as _bans
        rows = _bans()
        if rows:
            print("  ОТСТРАНЕНЫ ОТ КАМПАНИЙ: " + ", ".join(
                "%s (%s, с %s)" % (k, v.get("task") or "?", v.get("since") or "?")
                for k, v in sorted(rows.items())))
            print("  причина - docs/symbol_bans.yaml; клапан NEVOD_ALLOW_BANNED=<символ>")
    except Exception as e:                                     # noqa: BLE001
        print("  (реестр отстранённых не прочитан: %s)" % e)
    # СЛОВАРЬ ПОЛЕЙ (T-321): число непокрытых имён печатается ЗДЕСЬ, потому что читать
    # не то поле - это не то измерение, и узнать об этом надо до постановки опыта, а не
    # после. Молчаливый ноль по несуществующему имени уже стоил проекту шести тысяч
    # карточек, объявленных было несуществующими.
    try:
        from fields_glossary import check as _fields_check
        c = _fields_check()
        print("  СЛОВАРЬ ПОЛЕЙ: читают драйверы %d, описано %d, без описания %d; "
              "ловушек имени %d" % (c["читаемых"], c["с описанием"],
                                    len(c["читаемых без описания"]),
                                    len(c["объявленных несуществующих"])))
        if c.get("метрик"):
            print("  МЕТРИКИ КАРТОЧКИ: читают скрипты %d, описано %d, без описания %d" % (
                c["метрик читают"], c["метрик описано"], len(c["метрик читаемых без описания"])))
        print("  спросить адрес имени: python -X utf8 scripts/fields_glossary.py --about <имя>")
    except Exception as e:                                     # noqa: BLE001
        print("  (словарь полей не прочитан: %s)" % e)
    # НА КАКОМ КОДЕ ИДУТ ЖИВЫЕ ПРОЦЕССЫ (T-325). Правка не догоняет процесс, который
    # файл прочитал; на момент внедрения 17.09 таких процессов было ДЕВЯТЬ из двадцати
    # двух, включая пять клиентов подачи, правленных под собой же.
    try:
        from code_stamp import live as _live
        rows = _live()
        bad = [r for r in rows if r["verdict"] != "чисто"]
        if bad:
            print("  КОД ПРОЦЕССОВ: %d из %d идут не на коде дерева (%s)"
                  % (len(bad), len(rows),
                     ", ".join(sorted({r["script"] for r in bad}))[:110]))
            print("  подробно: python -X utf8 scripts/code_stamp.py")
    except Exception as e:                                     # noqa: BLE001
        print("  (версии кода не прочитаны: %s)" % e)


def section_processes() -> None:
    _hr("ЧТО КРУТИТСЯ НА МАШИНЕ")
    found = procwatch.scan()
    if not found:
        print("ни одного известного долгого процесса не найдено "
              "(или psutil недоступен)")
        return

    for p in found:
        print(f"\n  {p.label} [{p.kind}]  pid {p.pid}")
        print(f"    запущен {p.started:%d.%m %H:%M}, "
              f"живёт {procwatch.fmt_age(p.wall_s)}, CPU/wall {p.ratio:.2f}")
        if p.log:
            state = "молчит" if (p.log_age_s or 0) / 60 > procwatch.QUIET_LOG_MIN else "пишет"
            print(f"    лог {os.path.relpath(p.log, ROOT)}: {state}, "
                  f"последняя запись {procwatch.fmt_age(p.log_age_s or 0)} назад")
        v = procwatch.verdict(p)
        if v in procwatch.VERDICT_TEXT:
            print(f"    !! {procwatch.VERDICT_TEXT[v]}")

    # КЛЮЧИ ЖИВЫХ ДРАЙВЕРОВ, А НЕ ТОЛЬКО ИХ НАЛИЧИЕ (15.09). Кампания девять часов
    # шла не тем шагом стартов и в двух копиях: скрипт правился, а запущенный процесс
    # работал со старой копией, и вторая копия пережила остановку. 'Драйвер жив' и
    # 'драйвер делает то, что велено' - разные утверждения; второе требует аргументов.
    try:
        import driver_ps
        ds = driver_ps.drivers(driver_ps.list_processes())
        al = driver_ps.alarms(ds)
        if ds:
            print()
            for d in sorted(ds, key=lambda x: x['pid']):
                k = d['keys']
                shown = ' '.join('%s %s' % (n, k[n])
                                 for n in driver_ps.MEANING_KEYS if k.get(n))
                print(f"  подаёт на ферму: pid {d['pid']} {d['script']}  {shown}")
        for line in al:
            print(f"    !! {line}")
    except Exception as exc:                       # брифинг не падает из-за проверки
        print(f"  ключи драйверов не прочитаны: {str(exc)[:80]}")

    # ПРОТУХШИЕ МАРКЕРЫ - ЗАРЯД ДЛЯ СЛЕДУЮЩЕЙ ЗАГРУЗКИ (18.09, T-229). 18.09
    # оператор снял ВОСЕМЬ маркеров мёртвых прогонов, из которых СЕМЬ несли одну
    # и ту же команду сторожа фермы: boot_recovery поднимает по маркерам, значит
    # ближайший бут поднял бы семь копий одного сторожа. drop_stale() в
    # detach_run существует с 06.09 и не вызывался ничем - прибор без
    # вызывающего. Здесь он не СНИМАЕТ (снятие - действие, его делает человек),
    # а НАЗЫВАЕТ: молчащая мина обязана краснеть сама.
    try:
        import detach_run
        table = detach_run.live_cmdlines()
        stale = [m for m in detach_run.read_markers()
                 if not detach_run.marker_alive(m, table) and detach_run.marker_stale(m)]
        if stale:
            same = {}
            for m in stale:
                same.setdefault(" ".join(str(x) for x in (m.get("argv") or [])), []).append(
                    str(m.get("name")))
            print()
            print(f"  !! ПРОТУХШИХ МАРКЕРОВ: {len(stale)} - "
                  f"столько прогонов поднимет boot_recovery на следующем буте")
            for cmd, names in sorted(same.items(), key=lambda kv: -len(kv[1]))[:5]:
                mark = " <- ОДНА И ТА ЖЕ КОМАНДА" if len(names) > 1 else ""
                print(f"     {len(names)}x {', '.join(names[:4])}{mark}")
                print(f"        {cmd[:110]}")
            print("     снять: python -X utf8 scripts/detach_run.py --drop-stale")
    except Exception as exc:                       # брифинг не падает из-за проверки
        print(f"  маркеры отцепленных прогонов не прочитаны: {str(exc)[:80]}")

    # НАБЛЮДЕНИЕ ЗА ПЕРВЫМ НАСТОЯЩИМ БУТОМ (T-228 п.4, 18.09). Приёмку закрывает
    # сухой прогон; настоящий бут - НАБЛЮДЕНИЕ, и живёт оно здесь, потому что
    # иначе ждать его некому: машина не перезагружалась с 06.09, а пункт,
    # который никто не видит, не наступает. scripts/boot_audit.py.
    print()
    try:
        import boot_audit
        for ln in boot_audit.line_for_brief(ROOT):
            print(ln)
    except Exception as exc:                       # брифинг не падает из-за проверки
        print(f"  наблюдение за бутом не построено: {str(exc)[:80]}")


def section_queue() -> None:
    _hr("ОЧЕРЕДЬ")
    out = _sh([sys.executable, "-X", "utf8", "-m", "python_bridge.manager", "list"])
    print(out or "(очередь пуста)")
    paused_hot = [ln for ln in out.splitlines()
                  if "paused" in ln and ("prio=1" not in ln and "prio=0" not in ln)]
    if paused_hot:
        print(f"\n  !! МИНА: {len(paused_hot)} приостановленных тикетов с приоритетом выше 0.")
        print("     Их пробуждение вытеснит любую работу с приоритетом 0. Задача T-002.")
    _failed_tickets_last_day()
    _running_tickets_with_dead_owner()


def section_farm_alarms(hours: float = 3.0) -> None:
    """Вердикты сторожа фермы за последние часы (logs/farm_alarms.jsonl, T-229):
    недогруз при живых драйверах, своп, OOM, диск. 06.09 оператор увидел
    недогруз глазами - прибор молчал в своём логе, которого никто не читал."""
    _hr("ТРЕВОГИ ФЕРМЫ (сторож, последние %.0f ч)" % hours)
    # ЖИВОСТЬ СТОРОЖА ИДЁТ ПЕРВОЙ СТРОКОЙ, и это не украшение (18.09, T-229).
    # 16.09 в 15:44 сторож встал, и двое суток этот раздел печатал «тихо: ни
    # одного вердикта» - молчание МЁРТВОГО прибора неотличимо от тишины на
    # здоровой ферме, если не спросить, когда он писал в последний раз. Пока
    # эта строка красная, любой вердикт ниже недостоверен.
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import farm_load_report                                  # noqa: E402
        print("  " + farm_load_report.watchdog_line())
    except Exception as exc:                                     # noqa: BLE001
        print("  живость сторожа не проверена: %s" % str(exc)[:80])
    path = os.path.join(ROOT, "logs", "farm_alarms.jsonl")
    if not os.path.exists(path):
        print("  файла тревог нет - сторож ещё не писал")
        return
    import json as _json
    since = dt.datetime.now() - dt.timedelta(hours=hours)
    rows = []
    for line in open(path, encoding="utf-8", errors="replace"):
        try:
            r = _json.loads(line)
            if dt.datetime.strptime(r["t"], "%Y-%m-%d %H:%M:%S") >= since:
                rows.append(r)
        except (ValueError, KeyError):
            continue
    if not rows:
        print("  тихо: ни одного вердикта за %.0f ч" % hours)
        return
    seen, shown = set(), 0
    for r in reversed(rows):
        key = (r.get("kind"), (r.get("text") or "")[:60])
        if key in seen:
            continue
        seen.add(key)
        print("  %s %-9s %s | воркеров %s" % (r["t"][11:16], r.get("kind"), (r.get("text") or "")[:100], r.get("workers")))
        shown += 1
        if shown >= 8:
            break
    print("  всего вердиктов за %.0f ч: %d" % (hours, len(rows)))


def _failed_tickets_last_day(queue_dir: str | None = None,
                             window_hours: float = 24.0) -> None:
    """«ОЧЕРЕДЬ ПУСТА» - НЕ ТО ЖЕ, ЧТО «ВСЁ ПОСЧИТАНО» (T-209).

    Раздел печатает вывод `manager list`, а тот по умолчанию показывает
    queued/running/paused: провалившийся тикет исчезает из брифинга целиком, и
    пустая очередь читается как порядок. 04.09 тикет 20260903_070313_7b15b1
    провалился в 01:44 и нашёлся случайно вечером, поиском по номеру.

    Печатается расшифрованный код выхода, потому что «упал на старте» и
    «дошёл до конца с дырами в выборке» требуют разного: второе требует
    ЧЕЛОВЕКА, который посмотрит, ГДЕ дыра.
    """
    try:
        sys.path.insert(0, ROOT)
        from python_bridge.manager.queue_store import QueueStore
        from python_bridge.study import explain_ticket_note
        q = QueueStore(queue_dir or os.path.join(ROOT, "run_catalog", "_queue"))
        bad = q.failed_recently(window_hours * 3600.0)
    except Exception:                                          # noqa: BLE001
        return                     # брифинг не обязан падать из-за очереди
    if not bad:
        return
    print()
    print("  !! ПРОВАЛЕНО ЗА СУТКИ: %d тикет(ов) в state=failed" % len(bad))
    for t in bad[:8]:
        when = t.finished_at or t.started_at or t.created_at or 0.0
        stamp = dt.datetime.fromtimestamp(when).strftime("%d.%m %H:%M") if when else "?"
        print("     %s  %s  %s  %s"
              % (t.id, stamp, t.type, explain_ticket_note(t.note) or "(причина не записана)"))
        print("        лог: run_catalog/_queue/%s.log" % t.id)
    if len(bad) > 8:
        print("     ... и ещё %d" % (len(bad) - 8))
    print("     Провал НЕ виден в `manager list` - тот показывает только "
          "queued/running/paused (T-209).")


def _running_tickets_with_dead_owner() -> None:
    """ЖИВОЙ ТИКЕТ НЕ ЗНАЧИТ ЖИВОЙ ПРОГОН (T-096).

    16.08 брифинг тридцать восемь минут печатал здоровую кампанию с шестью
    занятыми воркерами, пока walk-forward не мог сдвинуться на fold4: тикет
    фолда доработал штатно, а двигать его было НЕКОМУ - оркестратор умер
    вместе с сессией. Строка очереди про это молчала, потому что тикет и
    правда был в порядке.
    Здесь спрашивается ровно то, о чём та строка умалчивала: жив ли ПРОЦЕСС,
    которому тикет принадлежит. Мёртвый владелец у running-тикета читается
    как ОСТАНОВКА, а не как работа.
    """
    try:
        sys.path.insert(0, ROOT)
        import psutil

        from python_bridge.manager.queue_store import QueueStore
        q = QueueStore(os.path.join(ROOT, "run_catalog", "_queue"))
        dead = []
        for t in q.list(states=("running",)):
            pid = getattr(t, "owner_pid", None)
            if pid and not psutil.pid_exists(int(pid)):
                dead.append((t.id, pid))
    except Exception:                                          # noqa: BLE001
        return                     # брифинг не обязан падать из-за очереди
    if dead:
        print()
        print("  !! ОСТАНОВКА, А НЕ РАБОТА: " + str(len(dead))
              + " running-тикетов, чей процесс-владелец МЁРТВ:")
        for tid, pid in dead:
            print("     " + str(tid) + "  владелец pid " + str(pid) + " не существует")
        print("     Тикет в состоянии running сам по себе не значит, что "
              "работа движется (T-096).")


def section_farm_budget() -> None:
    """T-240: the operator's farm core budget, if one is active - every feeder
    and the load monitor clamp to it, so the session must know it too."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "farm_budget_ss", os.path.join(ROOT, "scripts", "farm_budget.py"))
        farm_budget = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(farm_budget)
        d = farm_budget.read()
    except Exception:                                    # noqa: BLE001
        return
    if not d:
        return
    print()
    print(farm_budget.describe())
    print("  (scripts/farm_budget.py --show / --set N --hours H / --clear; монитор и kmk_launch режут капы до бюджета)")


def section_red_tests() -> None:
    """КРАСНОТА ПОЛНОГО НАБОРА - ВНЕ --skip-health, и вот почему.

    Ночной NevodTestSweep гоняет весь набор в 04:10 и пишет след в
    logs/test_state.json. Крик при падении - голосом, то есть в пустую
    комнату, если оператора нет. Единственным читателем оставался раздел
    ЗДОРОВЬЕ брифинга, а хук зовёт брифинг с --skip-health (там дорогой
    preflight на 300 с) - значит краснота не попадала В СЕССИЮ НИ РАЗУ.
    Замер 03.09: полный набор упал в 04:19 с двумя красными, и обнаружены
    они были только вечером, когда я пустил набор руками. Один из двух
    стоял красным ещё с прошлых смен.
    Чтение состояния - это разбор одного JSON, оно ничего не стоит, поэтому
    живёт отдельно от дорогой проверки здоровья."""
    try:
        st = json.load(io.open(os.path.join(ROOT, "logs", "test_state.json"),
                               encoding="utf-8"))
    except (OSError, ValueError):
        return
    bad = []
    for kind in ("full", "fast"):
        d = st.get(kind) or {}
        n = d.get("failed")
        if isinstance(n, int) and n > 0:
            bad.append((kind, n, str(d.get("at") or "?")[:16],
                        list(d.get("failed_ids") or [])))
    # НЕСТАБИЛЬНЫЕ ТЕСТЫ ВИДНЫ ДАЖЕ КОГДА КРАСНЫХ НЕТ (T-251, 10.09.2026). Второй
    # шанс придуман, чтобы нагрузка не блокировала коммит, но он же прячет
    # ломающийся страж: тест, которому шанс нужен раз за разом, - это уже не
    # нагрузка. Счётчик печатается ЗДЕСЬ, потому что здоровье зовётся с
    # --skip-health и до сессии не доходит.
    flaky = _flaky_line()
    if not bad:
        if flaky:
            _hr("НЕСТАБИЛЬНЫЕ ТЕСТЫ")
            print(flaky)
        return
    _hr("КРАСНЫЕ ТЕСТЫ")
    if flaky:
        print(flaky)
    for kind, n, when, ids in bad:
        print("  %s: КРАСНЫХ %d (прогон %s)" % (kind, n, when))
        # ИМЕНА, А НЕ СЧЁТ: счёт говорит "что-то не так", имя говорит ЧТО.
        for i in ids[:6]:
            print("      " + i)
        if len(ids) > 6:
            print("      ... и ещё %d" % (len(ids) - 6))
    print("  краснота полного набора НЕ блокирует коммит - её обязан увидеть")
    print("  человек. Пока её печатал только раздел ЗДОРОВЬЕ, а хук зовёт")
    print("  брифинг с --skip-health, она не попадала в сессию НИ РАЗУ.")


def _flaky_line() -> str:
    """Строка про тесты, которым нужен был второй шанс за последнюю неделю.

    Пусто - значит их не было, и молчать здесь правильно: тишина о нестабильности
    и есть хорошая новость. Имя называется, когда шансов уже FLAKY_MAX и больше -
    по правилу задачи это перестаёт быть нагрузкой и становится сломанным стражем."""
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        from test_sweep import FLAKY_MAX, flaky_history
        hist = flaky_history()
    except Exception:                                            # noqa: BLE001
        return ""
    if not hist:
        return ""
    # КОГДА ПОСЛЕДНИЙ РАЗ (07.10): счётчик живёт неделю и после лечения ещё неделю зовёт 'ЧИНИТЬ ТЕСТ' - так test_every_selftest_has_a_caller (лечение 02.10) стоял в брифинге с
    # восьмью падениями до 09.10. Имя с давним последним падением не зовётся чинить: оно, скорее всего, вылечено, и это видно из даты.
    last: dict = {}
    try:
        with io.open(os.path.join(ROOT, "logs", "flaky_tests.jsonl"), encoding="utf-8") as fh:
            for ln in fh:
                try:
                    rec = json.loads(ln)
                except ValueError:
                    continue
                ts = float(rec.get("ts") or 0)
                for t in rec.get("flaky") or []:
                    last[t] = max(last.get(t, 0.0), ts)
    except OSError:
        pass
    worst = sorted(hist.items(), key=lambda kv: -kv[1])
    head = "  нестабильных за неделю: %d (второй шанс помог)" % len(worst)
    lines = [head]
    for name, n in worst[:4]:
        seen = last.get(name)
        when = (", последний раз %s" % time.strftime("%d.%m %H:%M", time.localtime(seen))) if seen else ""
        old = bool(seen) and time.time() - seen > 3 * 86400
        mark = (" - давно не падал: вероятно вылечен" if old else " - ЧИНИТЬ ТЕСТ, это уже не нагрузка") if n >= FLAKY_MAX else ""
        lines.append("      %s: %d раз%s%s" % (name, n, when, mark))
    return chr(10).join(lines)


def section_health() -> None:
    _hr("ЗДОРОВЬЕ")
    print("бэкап:")
    for line in _sh([sys.executable, "-X", "utf8",
                     os.path.join(ROOT, "scripts", "backup_push.py"),
                     "--status"]).splitlines()[:5]:
        print(f"  {line}")
    # T-087: видимый след прогонов. Приёмка задачи прямо запрещает молчаливое
    # «прогнали и всё хорошо» - вопрос «когда последний раз гоняли ВЕСЬ набор»
    # не должен быть вопросом к памяти. Быстрый набор идёт на каждом коммите
    # через preflight, полный - ночью (NevodTestSweep, 04:10).
    print("\nтесты:")
    for line in _sh([sys.executable, "-X", "utf8",
                     os.path.join(ROOT, "scripts", "test_sweep.py"),
                     "--status"]).splitlines():
        print(f"  {line}")

    # ДИСК ВИДЕН СЕССИИ, А НЕ ТОЛЬКО ЖУРНАЛУ (T-299, 15.09). Уборщик вёл два тома,
    # а кончался третий - системный, где лежат карточки и рабочий сор кампаний; он
    # сел до 15.2 ГБ из 238.5 при дисковом поле флота 15.0, и никто этого не видел,
    # потому что число жило в logs/disk_janitor.jsonl, куда не заглядывают.
    print("\nдиск:")
    for line in _sh([sys.executable, "-X", "utf8",
                     os.path.join(ROOT, "scripts", "disk_janitor.py"),
                     "--status"], timeout=180).splitlines():
        if line.startswith("["):
            print(f"  {line}")

    # БОТЫ ПОИМЁННО, А НЕ ТОЛЬКО В ГОЛОСЕ (T-277, 15.09). Вердикт "НЕ ВОСКРЕСНЕТ"
    # намеренно не озвучивается: бот торгует, действие принимает человек, а голос,
    # повторяющийся без возможного действия, учит глушить сторожа. Значит он обязан
    # быть здесь - там, где его читают осознанно, в начале смены.
    print("\nботы:")
    for line in _sh([sys.executable, "-X", "utf8",
                     os.path.join(ROOT, "scripts", "bot_liveness.py")],
                    timeout=300).splitlines():
        s = line.strip()
        if s.startswith(("ЖИВОСТЬ", "БРОШЕНА", "УПАЛ", "МОЛЧИТ", "МАГИЯ",
                         "БЕЗ ПАСПОРТА", "НЕ ВОСКРЕСНЕТ")):
            print(f"  {s}")

    # СНИМКИ ЖИВЫХ БОТОВ РАСТУТ БЕЗ ПРЕДЕЛА (T-557, 05.10): снимок - степень двойки, удвоение по числу тиков,
    # перезапись каждые 30 с. Число должно стоять перед глазами в начале смены, а не ждать, пока кто-то вспомнит замерить.
    print("\nснимки ботов:")
    for line in _sh([sys.executable, "-X", "utf8",
                     os.path.join(ROOT, "scripts", "snapshot_growth.py"), "--brief"], timeout=60).splitlines():
        print(f"  {line.strip()}")

    # ОБОЛОЧКА ФЛОТА (T-569, оператор 07.10: боты не похожи на экономные для VPS): ОЗУ процессов, снимки, ленты и журналы против доли ботов в плане VPS
    print("\nоболочка ботов (память, снимки, ленты):")
    for line in _sh([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "bot_footprint.py"), "--brief"], timeout=90).splitlines():
        print(f"  {line.rstrip()}")

    # ЗАПИСАННОЕ НА СИСТЕМНЫЙ ДИСК (T-557): снимки ботов дают ~55 МБ/с; ресурс записи у SSD конечен, число берётся из SMART самого диска
    print("\nдиск (SMART):")
    for line in _sh([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "disk_wear.py"), "--brief"], timeout=60).splitlines():
        print(f"  {line.strip()}")

    # КТО ПИШЕТ НА СИСТЕМНЫЙ ДИСК (T-568, 07.10): суточная перепись по процессам против счётчика диска; пока файла переписи нет, строка молчит
    if os.path.exists(os.path.join(ROOT, "logs", "write_census.jsonl")):
        print("\nперепись записи по процессам:")
        for line in _sh([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "write_census.py"), "--brief"], timeout=60).splitlines():
            print(f"  {line.rstrip()}")

    print("\nхуки:")
    for line in _sh([sys.executable, "-X", "utf8",
                     os.path.join(ROOT, "scripts", "install_hooks.py"),
                     "--check"]).splitlines():
        print(f"  {line}")
    print("\npreflight:")
    out = _sh([sys.executable, "-X", "utf8",
               os.path.join(ROOT, "scripts", "preflight.py")], timeout=300)
    tail = [ln for ln in out.splitlines() if ln.startswith("[") or "ЧИСТО" in ln
            or "СБОЕВ" in ln]
    for line in tail:
        print(f"  {line}")


FILLS_MIN_PAIRS = 200      # T-155: the slippage judge refuses below this many FX pairs


def _fills_judged() -> dict:
    """{broker: {'fx_pairs', 'date', 'ref'}} - the pile sizes at the last judgement (docs/reports/T155_judged.json); {} when the file is missing or broken."""
    try:
        with io.open(os.path.join(ROOT, "docs", "reports", "T155_judged.json"), encoding="utf-8") as f:
            d = json.load(f)
        return {k: v for k, v in d.items() if isinstance(v, dict) and "fx_pairs" in v}
    except (OSError, ValueError):
        return {}


def section_fills() -> None:
    """T-155 (07.09): how ripe the live-fill piggy banks are. The slippage model
    refuses to judge a broker below FILLS_MIN_PAIRS FX pairs; nobody would
    remember the date it ripens, so the briefing prints it every session from
    the pace of the last 14 days. XAUUSD (the August gold bot) is excluded: its
    1 316 fills are ripe already and say nothing about the FX legs."""
    import json
    import time
    _hr("КОПИЛКА ФИЛЛОВ (T-155)")
    now = time.time()
    base = os.path.join(ROOT, "data", "live_fills")
    if not os.path.isdir(base):
        print("  копилок нет")
        return
    for broker in sorted(os.listdir(base)):
        path = os.path.join(base, broker, "fills.jsonl")
        if not os.path.exists(path):
            continue
        fx, last14 = 0, 0
        try:
            with open(path, encoding="utf-8") as fh:
                for ln in fh:
                    if not ln.strip():
                        continue
                    try:
                        r = json.loads(ln)
                    except ValueError:
                        continue
                    if str(r.get("symbol", "")).startswith("XAUUSD"):
                        continue
                    fx += 1
                    ts = float(r.get("result_ts") or r.get("intent_ts") or 0)
                    if ts > now - 14 * 86400:
                        last14 += 1
        except OSError as exc:
            print(f"  {broker}: копилка не прочитана: {exc}")
            continue
        pace = last14 / 14.0
        need = max(0, FILLS_MIN_PAIRS - fx)
        judged = _fills_judged().get(broker)
        if not need and judged and fx < 2 * judged["fx_pairs"]:
            # the pile matured long ago and WAS judged (06.10: the line said 'matured - judge' for a week after T-500 had done it, and the night nearly judged it again)
            verdict = (f"дозрела, СУДИЛИ {judged['date']} на {judged['fx_pairs']} парах ({judged['ref']}): пересуживать, когда пар станет {2 * judged['fx_pairs']} "
                       f"(docs/reports/T155_judged.json)")
        elif not need:
            verdict = "ДОЗРЕЛА - судить: python -X utf8 scripts/t155_slippage.py --sweep"
        elif pace > 0:
            eta = time.strftime("%Y-%m-%d", time.gmtime(now + need / pace * 86400))
            verdict = f"не хватает {need}, темп {pace:.1f}/сут -> ~{eta}"
        else:
            verdict = f"не хватает {need}, за 14 дней ни одного филла - боты стоят?"
        print(f"  {broker:<6} FX-пар {fx:>4} из {FILLS_MIN_PAIRS}: {verdict}")


def section_review() -> None:
    _hr("РЕВЬЮ")
    anchor = os.path.join(ROOT, "docs", "reviews", "_anchor.json")
    if not os.path.exists(anchor):
        print("  ревью не делалось ни разу")
        print("  запустить: python -X utf8 scripts/review.py")
        return
    import json
    try:
        with open(anchor, encoding="utf-8") as fh:
            a = json.load(fh)
        last = dt.datetime.strptime(a["date"], "%Y-%m-%d")
        days = (dt.datetime.now() - last).days
        n = len([x for x in _sh(["git", "log", "--oneline",
                                 f"{a['commit']}..HEAD"]).splitlines() if x.strip()])
        print(f"  последнее {a['date']} ({days} дн. назад), от {a['commit']}")
        print(f"  накопилось коммитов с тех пор: {n}")
        if n and days >= 7:
            print("  !! просрочено - python -X utf8 scripts/review.py")
        elif not n:
            print("  код с тех пор не менялся, ревьюить нечего")
    except Exception as exc:                                    # noqa: BLE001
        print(f"  якорь не прочитан: {exc}")


def stan_inbox_counts(path: str | None = None) -> dict:
    """Entries of logs/stan_inbox.md whose status still starts with "новое", by kind (T-483, 28.09).

    assistant's notification hub only APPENDS verdicts there ("## ИНСТРУКЦИЯ - <time>", "## ПОПРАВИТЬ СТОРОЖА - ...",
    "## РЕАГИРОВАТЬ - ...", "## НЕ РАЗОБРАНО (...) - ..."), each ending with "- статус: новое"; the owning session
    rewrites the status to "в работе" / "сделано". A count nobody prints is a channel nobody reads."""
    path = path or os.path.join(ROOT, "logs", "stan_inbox.md")
    out = {"total": 0, "by_kind": {}}
    if not os.path.exists(path):
        return out
    kind = None
    with io.open(path, encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            s = ln.strip()
            if s.startswith("## "):
                kind = s[3:].split(" - ")[0].strip() or "?"
            elif s.startswith("- статус:") and s.split(":", 1)[1].strip().lower().startswith("новое"):
                out["total"] += 1
                out["by_kind"][kind or "?"] = out["by_kind"].get(kind or "?", 0) + 1
    return out


def stan_watch_alive(cmdlines=None):
    """True when a `stan_channel.py --watch` process runs (the duty session's Monitor), False when none does, None when the process list cannot be read. `cmdlines` is a test seam."""
    if cmdlines is None:
        try:
            import psutil
            cmdlines = [" ".join(p.info.get("cmdline") or []) for p in psutil.process_iter(["cmdline"])]
        except Exception:                                       # noqa: BLE001 - the briefing must not die on a side channel
            return None
    return any("stan_channel.py" in c and "--watch" in c for c in cmdlines)


def stan_channel_line(watch="detect") -> str:
    """The request mailbox of assistant (scripts/stan_channel.py, 02.10): open requests wait for the duty session; the line is printed so that a session that starts cold sees them. T-552 (05.10): it also says whether the watcher is armed - without it a request lies in the box until somebody looks."""
    try:
        import stan_channel
        n = len(stan_channel.pending())
    except Exception:                                           # noqa: BLE001 - the briefing must not die on a side channel
        return "  канал запросов ассистента (logs/stan_channel): не прочитан"
    watch = stan_watch_alive() if watch == "detect" else watch      # None = the process list could not be read
    tail = {True: "; сторож --watch взведён",
            False: "; СТОРОЖА НЕТ - взвести Monitor: python -u -X utf8 scripts/stan_channel.py --watch (без него запрос лежит, пока не заглянут)",
            None: "; сторож: список процессов не прочитан"}[watch]
    rights = "; ПРАВА запросов (слова оператора 07.10 и 11.10, на 11.10 добавлены скачивания рыночных данных): python -X utf8 scripts/stan_channel.py --rights"
    return ("  канал запросов ассистента: БЕЗ ОТВЕТА %d - python -X utf8 scripts/stan_channel.py --pending, ответ --reply ID \"текст\" (docs/STAN_CHANNEL.md)%s%s" % (n, tail, rights)
            if n else "  канал запросов ассистента: открытых запросов нет (docs/STAN_CHANNEL.md)%s%s" % (tail, rights))


def alert_noise_line() -> str:
    """One line when a single kind of alert is most of the week's channel to assistant (06.10: half of 605 messages were one disk-janitor text every fifteen minutes).
    scripts/alert_noise.py counts, the briefing only says it.  Never raises: a side line must not cost the briefing."""
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import alert_noise
        return alert_noise.briefing_line(alert_noise.read_rows())
    except Exception:                                           # noqa: BLE001
        return ""


#: The wake-ups of the duty session (CronCreate) live only as long as the session: a restart of the app or a boot resume (T-228) LOSES them without a word - on 05.10 the standing one had to be
#: created again after the operator restarted the app. The one-shot of the window of Saturday 10.10 (T-561, NIGHT_QUEUE row Q31) would simply never fire.
WINDOW_AT = dt.datetime(2026, 10, 10, 1, 25)
CRON_ENDS = dt.datetime(2026, 10, 14, 6, 0)     # the recurring one is created for 7 days at a time: the one of 07.10 (created again after the review of the window procedure) expires about 14.10


def window_reminder_lines(now: dt.datetime) -> list:
    """Reminder lines for the briefing, empty after CRON_ENDS. Pure: `now` is given."""
    if now >= CRON_ENDS:
        return []
    out = []
    if now < WINDOW_AT + dt.timedelta(hours=2):
        left = (WINDOW_AT - now).total_seconds() / 3600.0
        out.append("  ОКНО СУББОТЫ 10.10 (NIGHT_QUEUE Q31, одноразовый будильник на 01:25; слово оператора есть только на T-561): %s" % (
            "до окна %.0f ч" % left if left > 0 else "окно ИДЁТ или прошло - смотри журнал ночи"))
        out.append("  !!! будильники живут ТОЛЬКО в сессии: после ЛЮБОГО перезапуска приложения или подъёма после блэкаута вызови CronList; нет одноразового - CronCreate с cron '25 1 10 10 *' (recurring: false) и текстом "
                   "под заголовком 'The window wake-up prompt' (docs/NIGHT_QUEUE.md); нет повторяющегося - создай заново по тексту 'The standing wake-up prompt' там же")
    else:
        out.append("  будильники: повторяющийся (каждые 2 часа) истекает около 14.10 - пересоздать по тексту 'The standing wake-up prompt' (docs/NIGHT_QUEUE.md), если ночное задание ещё нужно")
    return out


def section_window_reminder() -> None:
    lines = window_reminder_lines(dt.datetime.now())
    if lines:
        _hr("БУДИЛЬНИКИ СЕССИИ (окно субботы 10.10)")
        for ln in lines:
            print(ln)


def section_stan() -> None:
    _hr("СТЭН (центр уведомлений, T-483)")
    print(stan_channel_line())
    noise = alert_noise_line()
    if noise:
        print(noise)
    c = stan_inbox_counts()
    if not c["total"]:
        print("  новых записей в logs/stan_inbox.md нет")
        return
    kinds = ", ".join("%s %d" % (k, n) for k, n in sorted(c["by_kind"].items(), key=lambda kv: (-kv[1], kv[0])))
    print(f"  ассистент: {c['total']} новых записей в logs/stan_inbox.md ({kinds})")
    print("  разбор: ИНСТРУКЦИЯ - один раз, ПОПРАВИТЬ СТОРОЖА и РЕАГИРОВАТЬ - по содержанию;"
          " статус записи -> 'в работе' / 'сделано'")


def _broker_clock_lines() -> None:
    """T-564 (06.10): когда у каждого брокера меняется время сервера (правило и дата из сохранённого отчёта scripts/broker_dst_probe.py) и есть ли в драйвере заплатка, которая
    следует за часовым сдвигом; '!!!' - смена ближе 30 дней, а заплатки нет (все боты брокера упадут FATAL stale_feed на открытии). Читает только JSON и исходник драйвера;
    сбой печатает одну строку и брифинг не ломает."""
    print("  часы серверов брокеров (T-564):")
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import broker_dst_probe
        for ln in broker_dst_probe.briefing_lines():
            print(ln)
    except Exception as e:                                       # noqa: BLE001 - the briefing must come out whatever this does
        print(f"  (часы серверов брокеров не прочитаны: {type(e).__name__}: {str(e)[:100]})")


def section_broker() -> None:
    """УСЛОВИЯ БРОКЕРА против эталона (T-488, 29.09): стоп-аут, режим маржи, margin_hedged читаются из терминалов и
    сравниваются с docs/reports/broker_account_probe.json. Уровень стоп-аута Альфы (81%, а не 50%) всплыл только
    29.09 - его никто не читал; теперь смена условий брокера видна на старте, а не задним числом.
    Дёшево (секунды), только чтение, терминалы не запускает; вне --skip-health не прячется - как красные тесты."""
    _hr("УСЛОВИЯ БРОКЕРА (T-488)")
    _broker_clock_lines()
    script = os.path.join(ROOT, "scripts", "mt5_account_probe.py")
    try:
        p = subprocess.run([sys.executable, "-X", "utf8", script, "--check", "--quiet"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=45, cwd=ROOT)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"  зонд не отработал: {type(e).__name__}: {str(e)[:100]}")
        return
    lines = [ln for ln in (p.stdout or "").splitlines() if ln.strip()]
    if p.returncode == 0:
        print("  условия брокеров совпали с эталоном (стоп-аут, маржа, margin_hedged): docs/reports/broker_account_probe.json")
        return
    for ln in lines[:8] or [(p.stderr or "зонд вернул ошибку")[-200:]]:
        print(ln)
    print("  разобрать: python -X utf8 scripts/mt5_account_probe.py ; принять новое: --record (после решения о депозитах)")


def section_cloud() -> None:
    """ОБЛАКО (T-489, 29.09): что улетело в облачные сессии, что вернулось и ждёт проверки. Только чтение реестра
    docs/cloud/runs.json, без сети: приёмка веток - `cloud_tasks.py --intake`, порядок передачи - навык /cloud-task."""
    _hr("ОБЛАКО (T-489)")
    script = os.path.join(ROOT, "scripts", "cloud_tasks.py")
    try:
        p = subprocess.run([sys.executable, "-X", "utf8", script, "--status", "--brief"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=30, cwd=ROOT)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"  реестр не прочитан: {type(e).__name__}: {str(e)[:100]}")
        return
    print((p.stdout or "").rstrip() or ("  " + (p.stderr or "реестр вернул ошибку")[-200:]))


def section_anchor_download() -> None:
    """ЗАКАЧКА ИСТОРИИ ЯКОРЕЙ (T-485, 29.09): пока в кэше истории не хватает месяцев, брифинг говорит, сколько и кто
    докачивает. Молчит, когда кэш полон. Оболочный запуск терял хвосты диапазонов молча и логировал rc=0 всегда;
    теперь докачку ведёт scripts/duka_anchors_supervisor.py и считает по самому кэшу."""
    script = os.path.join(ROOT, "scripts", "duka_anchors_supervisor.py")
    try:
        p = subprocess.run([sys.executable, "-X", "utf8", script, "--status", "--brief"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=40, cwd=ROOT)
    except (OSError, subprocess.SubprocessError):
        return
    line = (p.stdout or "").strip()
    if line:
        _hr("ЗАКАЧКА ИСТОРИИ ЯКОРЕЙ (T-485)")
        print("  " + line)


def section_live_weekly() -> None:
    """НЕДЕЛЬНАЯ СВОДКА ДЕМО-СЧЕТОВ (T-474 п.1, 29.09): молчит, пока свежая сводка (не старше 7 суток) есть; иначе называет команду.
    Сводку строит scripts/live_weekly.py из сердцебиений ботов: доход, пол копилкой, сделки по счетам и ногам."""
    import glob
    hits = sorted(glob.glob(os.path.join(ROOT, "docs", "reports", "T474_weekly_*.txt")))
    age = (dt.datetime.now().timestamp() - os.path.getmtime(hits[-1])) / 86400.0 if hits else None
    if age is not None and age <= 7.0:
        return
    _hr("СВОДКА ДЕМО-СЧЕТОВ (T-474)")
    print("  %s: python -X utf8 scripts/live_weekly.py" % (
        "последней недельной сводке %.0f сут" % age if age is not None else "недельной сводки ещё не было"))


def section_forward_ledger() -> None:
    """ЖУРНАЛ ПРОГНОЗОВ ВПЕРЁД (T-589): молчит, пока всё сделано вовремя; иначе называет команду (записать прогноз на ближайшую неделю до открытия, оценить закончившуюся,
    сбой процесса при двух пропущенных неделях подряд). Логика в scripts/forward_ledger.due_actions - вызывающий прибора здесь, чтобы про него не надо было помнить."""
    try:
        import forward_ledger as FL
        due = FL.due_actions(FL.read_ledger(), dt.datetime.now(dt.timezone.utc).timestamp())
    except Exception as e:                                   # noqa: BLE001 - брифинг не должен падать из-за журнала
        _hr("ЖУРНАЛ ПРОГНОЗОВ ВПЕРЁД (T-589)")
        print("  журнал не прочитан: %s: %s" % (type(e).__name__, str(e)[:100]))
        return
    if not due:
        return
    _hr("ЖУРНАЛ ПРОГНОЗОВ ВПЕРЁД (T-589)")
    for x in due:
        print("  " + x)


def section_findings_digest() -> None:
    """Одна строка на свежий вывод - суть FINDINGS без чтения всего файла.

    Это и есть мягкий потолок реестра (решение оператора 23.08): счёт свежих
    записей против FRESH_CAP печатается КАЖДЫЙ старт сессии, а коммит байтами
    больше не блокируется (остался лишь дальний предохранитель)."""
    _hr("СВЕЖИЕ ВЫВОДЫ FINDINGS (дайджест; полный текст - по разделу)")
    try:
        import subprocess
        out = subprocess.run(
            [sys.executable, "-X", "utf8",
             os.path.join(ROOT, "scripts", "findings_rotate.py"), "--digest"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30)
        print("\n".join("  " + ln for ln in out.stdout.splitlines()))
        if out.returncode != 0:
            print(f"  дайджест вернул код {out.returncode}: {out.stderr[:200]}")
    except Exception as exc:                                    # noqa: BLE001
        print(f"  дайджест не построился: {exc}")


def section_knob_passport() -> None:
    """Сколько ручек имеют ВЕРДИКТ, а сколько тёмных.

    ЗАЧЕМ В БРИФИНГЕ (T-428, 23.09). Поправка оператора: закрытое знание
    уплывает в архив, и следующая сессия начинает крутить заново то, что
    уже дискредитировано. Это случилось в тот же день: дроссель по времени
    был снят с повестки 06.09, а 23.09 на нём запустили 21 ногу по четыре
    года, прочитав только первую из двух записей архива. Строка здесь - не
    статистика, а напоминание задать вопрос ДО прогона.
    """
    _hr("ПАСПОРТ РУЧЕК (вердикт ручки - одной командой)")
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import knob_passport
        rs = knob_passport.rows()
        withv = [r for r in rs if r["verdict"]]
        dark = [r for r in rs if r["distinct"] == 1 and not r["verdict"]
                and not r["in_glossary"]]
        probs = [x for r in rs for x in r["problems"]]
        print("  полей %d, с вердиктом %d, тёмных (заморожено и ничего не "
              "известно) %d" % (len(rs), len(withv), len(dark)))
        by = {}
        for r in withv:
            by[r["verdict"]] = by.get(r["verdict"], 0) + 1
        if by:
            print("  " + ", ".join("%s %d" % (k, v) for k, v in sorted(by.items())))
        for x in probs[:5]:
            print("  ! %s" % x)
        print("  ПЕРЕД тем как крутить ручку: "
              "python -X utf8 scripts/knob_passport.py --about ИМЯ")
    except Exception as exc:                                    # noqa: BLE001
        print(f"  паспорт не построился: {exc}")


DUTY_FILE = os.path.join("logs", "duty_session.json")
# T-472: one JSON line per decision on the record, except the quiet refresh by
# the session that already holds it. On 26.09 "who held the record, and since
# when" took a scan of 260 MB of transcripts; this file answers it in one read,
# and --claim-duty looks a session's transcript up here.
DUTY_LOG = os.path.join("logs", "duty_session.log")
# T-472, operator 26.09: another session takes the record only after the one
# recorded has been silent this long. Measured on the main tree's transcripts:
# the duty session's longest silence 12.09-26.09 was 14 h (19.09); a 24 h
# window stops all 16 displacements since 06.09, a 30-60 min one stops 14 of
# them - the 26.09 displacement came after 127 min of silence.
DUTY_SILENCE_H = 24.0
# A session id goes into a glob and a file name: letters, digits, dashes only.
_SID_OK = re.compile(r"^[0-9A-Za-z][0-9A-Za-z-]{5,63}$")
_STAMP = "%Y-%m-%dT%H:%M:%S"


def is_headless(entrypoint: str, attended: str = "") -> bool:
    """A run with nobody at it. Operator 26.09 (T-472): such a run never takes
    another session's record and never starts one - it may only refresh its
    own, and that refresh IS the boot resume (`claude -p ... --resume <id>`).

    Two marks, both measured 26.09 by a SessionStart hook that dumped its own
    environment. CLAUDE_CODE_SESSION_ATTENDED is 0 in every `claude -p` - the
    CLI sets it per session, while the Desktop session that spawned the probe
    carried 1. CLAUDE_CODE_ENTRYPOINT is sdk-cli for the print mode (sdk-py /
    sdk-ts for the Agent SDK) - but only in a clean environment: a `claude -p`
    started from inside a Desktop session INHERITS claude-desktop, so the
    entrypoint alone would call it a person."""
    if str(attended or "").strip() == "0":
        return True
    return str(entrypoint or "").strip().lower().startswith("sdk")


def _headless_mark(entrypoint: str, attended: str) -> str:
    """Which of the two marks said "headless", for the briefing line."""
    if str(entrypoint or "").strip().lower().startswith("sdk"):
        return entrypoint
    return f"CLAUDE_CODE_SESSION_ATTENDED={attended}"


def _read_duty(path: str) -> tuple[dict | None, str]:
    """(record, state): "ok", "none" (no file) or "bad" (unreadable, or no
    session_id - boot_recovery cannot use it either, so it counts as none)."""
    if not os.path.exists(path):
        return None, "none"
    try:
        with io.open(path, encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return None, "bad"
    if not isinstance(rec, dict) or not str(rec.get("session_id") or "").strip():
        return None, "bad"
    return rec, "ok"


def _silence_h(rec: dict, now: float) -> float | None:
    """Hours since the recorded session last showed life; None = it cannot.

    The transcript's mtime is the signal that moves while a session works - the
    record's own updated_at moves only on SessionStart. A recorded transcript
    that is gone leaves `claude --resume` nothing to resume, hence None. A
    record without transcript_path (written by hand) falls back to updated_at.
    """
    tp = str(rec.get("transcript_path") or "")
    if tp:
        try:
            return max(0.0, now - os.path.getmtime(tp)) / 3600.0
        except OSError:
            return None
    try:
        t = dt.datetime.strptime(str(rec.get("updated_at") or ""), _STAMP)
    except ValueError:
        return None
    return max(0.0, now - t.timestamp()) / 3600.0


def duty_decision(prev: dict | None, sid: str, headless: bool,
                  silence_h: float | None, window_h: float = DUTY_SILENCE_H) -> str:
    """The T-472 rule, pure: what a SessionStart of `sid` does to the record.

    first          no record yet - an interactive session writes it;
    refresh        the recorded session itself (resume, compact, boot resume):
                   always allowed, quiet;
    takeover       another interactive session, and the recorded one has been
                   silent >= window_h or cannot be resumed at all;
    blocked        another interactive session while the recorded one lives;
    headless-kept  another headless run: never takes the record;
    headless-none  no record, and a headless run does not start one.

    Before T-472 every row but refresh was a silent overwrite: 46 changes of
    owner 06.09-26.09, and 38% of those 480 hours a blackout would have
    resumed a side chat instead of the duty session.
    """
    if prev is None:
        return "headless-none" if headless else "first"
    if str(prev.get("session_id") or "") == sid:
        return "refresh"
    if headless:
        return "headless-kept"
    if silence_h is None or silence_h >= window_h:
        return "takeover"
    return "blocked"


def _ago(hours: float) -> str:
    return f"{hours * 60:.0f} мин" if hours < 1 else f"{hours:.1f} ч"


def _shown(path: str) -> str:
    """Relative to the tree when inside it: a redirected record must look it."""
    try:
        rel = os.path.relpath(path, ROOT)
    except ValueError:                                          # another drive
        return path
    return path if rel.startswith("..") else rel


def _write_duty(path: str, rec: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _log_duty(root: str, entry: dict) -> None:
    """Append to the history. A failure is printed, never raised: the history
    is evidence, the record is what boot_recovery depends on."""
    try:
        path = os.path.join(root, DUTY_LOG)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as exc:
        print(f"  журнал дежурной не дописан: {exc}")


def _entry(action: str, now: float, rec: dict, prev: dict | None,
           silence_h: float | None) -> dict:
    prev = prev or {}
    return {
        "at": dt.datetime.fromtimestamp(now).strftime(_STAMP),
        "action": action,
        "session_id": rec.get("session_id", ""),
        "source": rec.get("source", ""),
        "entrypoint": rec.get("entrypoint", ""),
        "attended": rec.get("attended", ""),
        "transcript_path": rec.get("transcript_path", ""),
        "cwd": rec.get("cwd", ""),
        "prev_session_id": str(prev.get("session_id") or ""),
        "prev_transcript_path": str(prev.get("transcript_path") or ""),
        "prev_cwd": str(prev.get("cwd") or ""),
        "prev_silence_h": None if silence_h is None else round(silence_h, 2),
    }


def record_duty_session(payload: dict, root: str | None = None,
                        now: float | None = None) -> dict | None:
    """Записать id ДЕЖУРНОЙ сессии в logs/duty_session.json (T-228).

    ЗАЧЕМ. Блэкаут 06.09: машина поднялась сама (боты, очередь, сторожа), а
    сессия - нет, её через два часа поднял оператор руками. Поднять её скриптом
    можно только одним способом - `claude --resume <id>`, а id не хранился
    нигде: он живёт в полезной нагрузке хука SessionStart и умирает вместе с
    ней. Здесь он и оседает, чтобы scripts/boot_recovery.ps1 нашёл его после
    загрузки.

    Нагрузка приходит из хука (scripts/claude_hooks/session_brief.py передаёт
    её на stdin с флагом --record-session). Пустой session_id - не ошибка:
    скрипт часто зовут руками, и тогда записывать просто нечего.

    Файл ПЕР-ДЕРЕВНЫЙ: worktree агента пишет в СВОЙ logs/, а дежурная сессия
    живёт в главном дереве - его файл boot_recovery и читает.

    T-472 (26.09): the record is no longer "whoever started last". The rule is
    duty_decision(); an explicit hand-over is claim_duty_session(). Returns
    None without a session_id, else {"action", "written", "path", "line"} -
    `line` goes into the briefing, and every change of owner is LOUD, old -> new.
    """
    sid = str((payload or {}).get("session_id") or "").strip()
    if not sid:
        return None
    root = root or ROOT
    now = time.time() if now is None else now
    path = os.path.join(root, DUTY_FILE)
    prev, state = _read_duty(path)
    entry_point = str(payload.get("entrypoint") or "")
    attended = str(payload.get("attended") or "")
    silence = _silence_h(prev, now) if prev else None
    action = duty_decision(prev, sid, is_headless(entry_point, attended), silence)
    old = str(prev.get("session_id")) if prev else ""
    rec = {
        "session_id": sid,
        "cwd": str(payload.get("cwd") or root),
        "updated_at": dt.datetime.fromtimestamp(now).strftime(_STAMP),
        "source": str(payload.get("source") or ""),
        "transcript_path": str(payload.get("transcript_path") or ""),
        "entrypoint": entry_point,
        "attended": attended,
    }
    written = action in ("first", "refresh", "takeover")
    if written:
        _write_duty(path, rec)
    if action != "refresh":
        _log_duty(root, _entry(action, now, rec, prev, silence))
    tail = "её поднимет boot_recovery после блэкаута"
    if action == "first":
        was = "прежняя запись нечитаема" if state == "bad" else "записи не было"
        line = f"дежурная сессия записана: {_shown(path)} - {sid} ({was}; {tail})"
    elif action == "refresh":
        line = f"дежурная сессия записана: {_shown(path)} (та же сессия {sid[:8]}; {tail})"
    elif action == "takeover":
        why = ("у прежней нет транскрипта - её не поднять" if silence is None else
               f"прежняя молчала {_ago(silence)} при пороге {DUTY_SILENCE_H:.0f} ч")
        line = (f"!!! ДЕЖУРНАЯ СМЕНИЛАСЬ: {old} -> {sid} ({why}). Если эта сессия "
                f"не дежурная, верни запись: python -X utf8 scripts/session_start.py "
                f"--claim-duty {old}")
    elif action == "blocked":
        line = (f"!!! ЭТА СЕССИЯ НЕ ДЕЖУРНАЯ: запись осталась за {old} (писала "
                f"{_ago(silence)} назад, порог {DUTY_SILENCE_H:.0f} ч). Только если "
                f"оператор назначил дежурной ЭТУ: python -X utf8 "
                f"scripts/session_start.py --claim-duty {sid}")
    elif action == "headless-kept":
        line = (f"запись дежурной не тронута: безголовый запуск "
                f"({_headless_mark(entry_point, attended)}) чужую запись не забирает, "
                f"дежурная {old}")
    else:
        line = (f"запись дежурной не создана: безголовый запуск "
                f"({_headless_mark(entry_point, attended)}) дежурным не становится, "
                f"а записи нет - после блэкаута поднимать некого")
    return {"action": action, "written": written, "path": path, "line": line}


def _transcript_cwd(path: str) -> str:
    """The cwd a session ran in, read from its own transcript (its records
    carry it). `claude --resume` finds a session through the project directory
    of that cwd, so a wrong one is a resume that finds nothing."""
    try:
        with io.open(path, encoding="utf-8", errors="replace") as fh:
            for _ in range(50):
                ln = fh.readline()
                if not ln:
                    break
                try:
                    cwd = json.loads(ln).get("cwd")
                except (ValueError, AttributeError):
                    continue
                if cwd:
                    return str(cwd)
    except OSError as exc:
        print(f"  транскрипт {path} не читается: {exc}")
    return ""


def _find_session(sid: str, root: str, prev: dict | None) -> tuple[str, str]:
    """(transcript_path, cwd) of session `sid`, or ("", "") if nothing knows it.

    The history first - every session that met the hook here after T-472 is in
    it, and so is every owner it displaced. Then the transcript itself under the
    Claude projects directory: that file is exactly what `claude --resume` needs.
    """
    try:
        with io.open(os.path.join(root, DUTY_LOG), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        lines = []                              # no history yet: the glob answers
    for ln in reversed(lines):
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(e, dict):             # a torn or foreign line is not evidence
            continue
        for pre in ("", "prev_"):
            tp = str(e.get(pre + "transcript_path") or "")
            if e.get(pre + "session_id") == sid and tp and os.path.exists(tp):
                return tp, str(e.get(pre + "cwd") or "") or _transcript_cwd(tp)
    bases = [os.path.join(os.path.expanduser("~"), ".claude", "projects")]
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        bases.append(os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "projects"))
    if prev and prev.get("transcript_path"):
        # Where the recorded session's own transcript lives - but only when that
        # IS a projects directory. Taken blindly (dirname twice) a transcript in a
        # temp dir made the glob below walk the whole system temp dir: 45 571
        # entries, 3.8 s per claim, found by timing the self-test (04.10).
        near = os.path.dirname(os.path.dirname(str(prev["transcript_path"])))
        if os.path.basename(near) == "projects":
            bases.append(near)
    for base in dict.fromkeys(bases):
        hits = glob.glob(os.path.join(glob.escape(base), "*", sid + ".jsonl"))
        if hits:
            return hits[0], _transcript_cwd(hits[0])
    return "", ""


def claim_duty_session(sid: str, root: str | None = None,
                       now: float | None = None) -> dict:
    """Make `sid` the duty session by name (T-472) - the only way a record held
    by a live session changes owner. Refused when the session's transcript is
    not found: a record `claude --resume` cannot follow is worse than the one it
    would replace."""
    sid = str(sid or "").strip()
    root = root or ROOT
    now = time.time() if now is None else now
    path = os.path.join(root, DUTY_FILE)
    prev, _state = _read_duty(path)
    old = str(prev.get("session_id")) if prev else ""
    res = {"action": "refused", "written": False, "path": path}
    if not _SID_OK.match(sid):
        return {**res, "line": f"!!! передача отклонена: {sid!r} не похоже на id сессии"}
    if sid == old:
        return {**res, "action": "noop", "line": f"сессия {sid} уже дежурная - передавать нечего"}
    tp, cwd = _find_session(sid, root, prev)
    if not tp:
        return {**res, "line": (f"!!! передача отклонена: транскрипт сессии {sid} не "
                                f"найден - claude --resume её не поднимет")}
    rec = {"session_id": sid, "cwd": cwd or root,
           "updated_at": dt.datetime.fromtimestamp(now).strftime(_STAMP),
           "source": "claim", "transcript_path": tp, "entrypoint": "", "attended": ""}
    _write_duty(path, rec)
    _log_duty(root, _entry("claim", now, rec, prev, _silence_h(prev, now) if prev else None))
    return {"action": "claim", "written": True, "path": path,
            "line": f"!!! ДЕЖУРНАЯ ПЕРЕДАНА КОМАНДОЙ: {old or '(записи не было)'} -> {sid}"}


def _payload_from(src: str) -> dict:
    """JSON нагрузки хука: '-' читается со stdin, иначе это путь к файлу.

    Читается ТОЛЬКО когда флаг задан явно: иначе брифинг, запущенный руками,
    повис бы на пустом stdin."""
    try:
        raw = sys.stdin.read() if src == "-" else io.open(src, encoding="utf-8").read()
        data = json.loads(raw or "{}")
    except Exception:                                           # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


def section_next() -> None:
    _hr("ЧТО ЧИТАТЬ ДАЛЬШЕ")
    print("  STATE.md          - индекс: что сейчас, какие мины, где что лежит")
    print("  LAB_MANUAL.md     - как что запускается")
    print("  docs/FINDINGS.md  - что уже выяснено. ЧИТАТЬ ДО постановки опыта")
    print("  docs/BACKLOG.md   - открытая работа в читаемом виде")
    print("\n  Хронология - docs/journal/, туда ходят по ссылке, а не читают подряд.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--skip-health", action="store_true",
                    help="без бэкапа/хуков/preflight (быстрее)")
    ap.add_argument("--record-session", metavar="ФАЙЛ|-",
                    help="нагрузка хука SessionStart: записать id дежурной "
                         "сессии в logs/duty_session.json (T-228; правило "
                         "смены владельца - T-472)")
    ap.add_argument("--claim-duty", metavar="ID",
                    help="сделать сессию ID дежурной явно, без брифинга (T-472): "
                         "единственный способ забрать запись у живой дежурной")
    ap.add_argument("--duty-root", metavar="КАТАЛОГ",
                    help="где лежит logs/duty_session.json (по умолчанию корень "
                         "дерева); передаёт только самопроверка хука, чтобы "
                         "выдуманная сессия не дотянулась до настоящей записи")
    args = ap.parse_args(argv)

    if args.claim_duty:
        res = claim_duty_session(args.claim_duty, root=args.duty_root)
        print(res["line"])
        return 0 if res["action"] in ("claim", "noop") else 1

    print(f"NEVOD - брифинг на {dt.datetime.now():%d.%m.%Y %H:%M}")
    try:                                    # конфиг репозитория: отравление самопроверкой чинится и называется (29.09)
        g = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "repo_config_guard.py"), "--repair",
                            "--quiet"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, cwd=ROOT)
        for ln in (g.stdout or "").splitlines():
            print("!!! " + ln)
    except (OSError, subprocess.SubprocessError):
        pass
    if args.record_session:
        try:
            res = record_duty_session(_payload_from(args.record_session),
                                      root=args.duty_root)
        except Exception as exc:                                # noqa: BLE001
            # The record is one line of the briefing, not its precondition: a
            # locked or unwritable file must cost that line, not the whole
            # briefing every new session starts with (T-472 reads, stats and
            # appends more than the T-228 writer did).
            print(f"!!! запись дежурной сессии не сделана: {type(exc).__name__}: {exc}")
        else:
            if res:
                print(res["line"])
            else:
                print("id сессии в нагрузке хука не пришёл - "
                      "подъём после блэкаута работать не будет")
    section_git()
    section_tasks()
    section_processes()
    section_queue()
    section_farm_alarms()
    section_window_reminder()   # молчит после 14.10: будильники сессии живут только в ней (окно 10.10, Q31)
    section_stan()
    section_farm_budget()
    section_review()
    section_fills()
    section_red_tests()         # дёшево и ВНЕ --skip-health: см. её docstring
    section_broker()            # секунды, только чтение: смена условий брокера видна на старте (T-488)
    section_cloud()             # только чтение реестра: что в облаке и что ждёт проверки (T-489)
    section_anchor_download()   # молчит, когда кэш истории полон (T-485)
    section_live_weekly()       # молчит, пока сводка демо-счетов свежая (T-474)
    section_forward_ledger()    # молчит, пока журнал прогнозов вперёд в порядке (T-589)
    if not args.skip_health:
        section_health()
    section_findings_digest()
    section_knob_passport()
    section_next()
    return 0


if __name__ == "__main__":
    sys.exit(main())
