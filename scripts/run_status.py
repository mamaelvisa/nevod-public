# -*- coding: utf-8 -*-
"""СОСТОЯНИЕ ПРОГОНОВ ОДНИМ JSON: сколько ждёт, что идёт, сколько осталось.

ЗАЧЕМ (оператор, 27.09.2026): «в виджет на ПК добавить статус-бар прогонов,
понагляднее: сколько в очереди, ход выполнения, оставшееся время». Виджет на
рабочем столе показывает ферму (ядра, память, диски) и ничего не знает о том,
чем она занята.

ПОЧЕМУ НЕ ОДНА ОЧЕРЕДЬ. Прогон бывает трёх видов, и очередь знает только
первый: тикет в run_catalog/_queue, отцепленный прогон с маркером
(scripts/detach_run.py) и просто живой драйвер, запущенный руками. Полоса,
построенная на одной очереди, молчала бы «пусто» при работающей ферме - ровно
тот случай, когда ОТСУТСТВИЕ читается как порядок (T-209: провалившийся тикет
простоял двенадцать часов, пока сторож докладывал «очередь: норма»). По той же
причине здесь есть счётчик провалов за сутки, а источник, который не
прочитался, попадает в errors, а не пропадает молча.

ОТКУДА ОСТАТОК ВРЕМЕНИ, и две оценки НЕ равны по достоверности:
  * ИЗМЕРЕННАЯ (eta_kind=measured) - карточки в каталоге прогона против
    обещанного n_trials, темп из собственного прошедшего времени; так же
    считает scripts/campaign_watch.py;
  * МЕДИАННАЯ (eta_kind=median) - медиана длительности завершённых тикетов
    того же типа, когда считать нечего (определение - QueueStore.eta_sec).
Потребитель обязан их различать: виджет печатает медианную с тильдой.

ПОЧЕМУ СЧИТАЕМ САМИ, А НЕ ЗОВЁМ QueueStore.status(). status() зовёт eta_sec на
КАЖДЫЙ ждущий тикет, а каждый eta_sec перечитывает весь каталог очереди; на
899 файлах это секунды на один опрос, а виджет спрашивает раз в десять секунд.
Здесь каталог читается ОДИН раз, а формулы те же.

    python -X utf8 scripts/run_status.py            # человекочитаемо
    python -X utf8 scripts/run_status.py --json     # для виджета
    python -X utf8 scripts/run_status.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import statistics
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# Прибор зовёт ssh, а его могут запустить из-под pythonw.exe (у виджета именно
# такой запуск). Консольный потомок процесса БЕЗ консоли получает от Windows
# своё видимое окно - оператор увидел вспышки 27.09. Приём проекта закрывает
# это на весь процесс и ничего не делает, когда консоль есть.
import winquiet  # noqa: E402,F401

CARD_GLOB = "*.json.gz"          # карточки лежат сжатыми с 06.09
FAILED_WINDOW_S = 24 * 3600.0
MAX_RUNS = 6
MAX_QUEUED = 6
BACKSLASH = chr(92)

# ПУЛЬС ФЕРМЫ. Драйверы подают задания прямо в пул
# (python_bridge.remote.farm_pool --serve), МИМО run_catalog/_queue, и
# реальную загрузку знает только эта строка журнала пула (27.09.2026, сессия
# «Математическое моделирование настроек»): без неё полоса показывает «пусто»,
# когда ферма считает пятнадцатью воркерами.
FARM_LOG = "/home/worker/setka/logs/farm_pool.log"
FARM_PULSE_STALE_S = 180.0       # строка старше - пул молчит, числа не живые
FARM_SSH_TIMEOUT_S = 20

# ХОД ПОДАЧИ ЗАДАНИЙ. Драйвер пишет его в свой лог, и это единственное место,
# где виден процент: тикета в очереди у такой подачи нет вовсе (27.09, оператор:
# «идёт прогон, статус-бары пустые»). Формат строк подтверждён на живом логе:
#   [study:t464_tp_speeduB495868] 288 jobs over 3 symbols | remote_ok=3 ...
#     [77/288] ok AUDNZD__sell__B__t026__A (remote)
#   [study:...] итог: заданий 288 из 288 посчитано, провалено 0 -> код 0
DISPATCH_TAIL_BYTES = 65536
DISPATCH_FRESH_S = 600.0         # лог, не писанный дольше, подачей не считаем
DISPATCH_MAX_FILES = 12
RATE_STATE = os.path.join("logs", "run_status_rate.json")

_RE_PROGRESS = re.compile(r"^\s*\[(\d+)/(\d+)\]\s+(ok|FAIL)\b")
_RE_STUDY = re.compile(r"\[study:([^\]]+)\]\s+(\d+)\s+jobs over")
_RE_TOTAL = re.compile(r"\[study:([^\]]+)\]\s+итог: заданий (\d+) из (\d+) "
                       r"посчитано, провалено (\d+)")
_RE_STAGE = re.compile(r"(T-\d+ группа [^\r\n]*|\[t\d+\] круг [^\r\n]*"
                       r"|\[t\d+\] перекр[^\r\n]*)")
# ВТОРАЯ форма хода (04.10): локальная ветка цепочки считает не подачами, а
# остатком ячеек по паре - "[T-547] USDCAD early: осталось 98 из 100, проход 1".
# Без неё шкала такой ветки стоит пустой, хотя работа идёт.
_RE_LEFT = re.compile(r"\[T-\d+\]\s+(\S+)\s+(\S+):\s+осталось (\d+) из (\d+)")
# Шаг цепочки: after_job.py печатает их по плану logs/chains/<имя>.json
_RE_STEP = re.compile(r"\[after_job\] шаг '([^']+)':\s+код")
_RE_PLAN = re.compile(r"--plan\s+\S*?chains[/\\]([\w.-]+)\.json")


def _norm_dir(root: str, p) -> str | None:
    if not p:
        return None
    s = str(p).replace(BACKSLASH, "/")
    if not os.path.isabs(s):
        s = os.path.join(root, s)
    return os.path.normpath(s)


def count_cards(root: str, catalog_dir) -> int | None:
    """Сколько карточек уже легло. None - каталога нет, прогресс неизвестен
    (это НЕ ноль: ноль означал бы «ничего не сделано»)."""
    d = _norm_dir(root, catalog_dir)
    if not d or not os.path.isdir(d):
        return None
    return len(glob.glob(os.path.join(d, CARD_GLOB)))


def eta_measured(elapsed_s: float, done, total) -> float | None:
    """Остаток по собственному темпу прогона."""
    if not total or not done or elapsed_s <= 0:
        return None
    if done >= total:
        return 0.0
    return elapsed_s * (float(total) - done) / float(done)


def parse_pulse(line: str) -> dict | None:
    """Разбор строки ПУЛЬС журнала пула. Образец:
    ПУЛЬС: занято 12 из 104 слотов (свободно 92), память 19 из 157 ГБ, диск
    свободно 44.1 ГБ (...), пространств 7, в очереди 1, посчитано 863
    """
    if not line or "ПУЛЬС" not in line:
        return None

    def one(pat):
        m = re.search(pat, line)
        return int(m.group(1)) if m else None

    m = re.search(r"занято (\d+) из (\d+) слот", line)
    mem = re.search(r"память (\d+) из (\d+) ГБ", line)
    if not m:
        return None
    return {
        "busy": int(m.group(1)), "slots": int(m.group(2)),
        "mem_gb": None if not mem else int(mem.group(1)),
        "mem_total_gb": None if not mem else int(mem.group(2)),
        "queued": one(r"в очереди (\d+)"),
        "done": one(r"посчитано (\d+)"),
    }


def _farm_pulse(errors: list) -> dict | None:
    """Пульс пула одним ЛЁГКИМ запросом (tail и stat). Тяжёлые обходы по
    каталогам фермы сейчас запрещены: 27.09 там ловят сбросы дискового
    контроллера (556 за десять дней), идёт нагрузочная проверка."""
    try:
        try:
            import campaign_watch as cw       # тот же ключ и хост, что у сторожа
            host, key, known = cw.FARM_HOST, cw.KEY, cw.KNOWN
        except Exception:
            home = os.path.expanduser("~")
            host = "worker@192.0.2.40"
            key = os.path.join(home, ".ssh", "remote_ed25519")
            known = os.path.join(home, ".ssh", "known_hosts")
        remote = ("tail -n 400 %s | grep ПУЛЬС | tail -1; echo @@; "
                  "stat -c %%Y %s; date +%%s" % (FARM_LOG, FARM_LOG))
        out = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
             "-o", "UserKnownHostsFile=%s" % known, "-i", key, host, remote],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=FARM_SSH_TIMEOUT_S)
        if out.returncode != 0:
            errors.append("ферма: ssh rc=%d" % out.returncode)
            return None
        head, _, tail = (out.stdout or "").partition("@@")
        p = parse_pulse(head.strip())
        if p is None:
            errors.append("ферма: строки ПУЛЬС нет в журнале")
            return None
        nums = [int(x) for x in tail.split() if x.strip().isdigit()]
        # возраст строки: молчащий пул обязан читаться как молчание, а не как
        # живые числа - последняя строка висит в журнале вечно
        p["age_sec"] = max(0, nums[1] - nums[0]) if len(nums) >= 2 else None
        p["stale"] = bool(p["age_sec"] is not None
                          and p["age_sec"] > FARM_PULSE_STALE_S)
        return p
    except Exception as exc:
        errors.append("ферма: %s" % str(exc)[:50])
        return None


def short_stage(stage) -> str | None:
    """Этап в трёх словах: в полосе шириной 300 точек «перекрёстный прогон на
    половине A» не помещается, а «перекрёстный про~» бесполезно."""
    if not stage:
        return None
    m = re.search(r"перекр\S*\s+прогон на половине\s+([^\s:]+)", stage)
    if m:
        return "перекр. %s" % m.group(1)
    m = re.search(r"круг\s+(\d+)", stage)
    if m:
        return "круг %s" % m.group(1)
    m = re.search(r"(T-\d+)", stage)
    if m:
        return m.group(1)
    return stage[:14]


def parse_dispatch(text: str) -> dict | None:
    """Ход подачи из хвоста лога драйвера. Новая строка [study:...] начинает
    НОВУЮ подачу и обнуляет счёт - иначе процент от прошлой подачи read бы как
    текущий."""
    study = stage = None
    done = total = None
    fails = 0
    finished = False
    for ln in text.splitlines():
        m = _RE_TOTAL.search(ln)
        if m:
            study, done, total = m.group(1), int(m.group(2)), int(m.group(3))
            fails, finished = int(m.group(4)), True
            continue
        m = _RE_STUDY.search(ln)
        if m:
            study, total, done, fails, finished = m.group(1), int(m.group(2)), 0, 0, False
            continue
        m = _RE_PROGRESS.match(ln)
        if m:
            done, total = int(m.group(1)), int(m.group(2))
            if m.group(3) == "FAIL":
                fails += 1
            continue
        m = _RE_LEFT.search(ln)
        if m:
            # ход по ОДНОЙ паре: так считает локальная ветка. Пара едет в
            # этап, иначе её число читалось бы как ход всей кампании
            total, done = int(m.group(4)), int(m.group(4)) - int(m.group(3))
            stage, finished = "%s %s" % (m.group(1), m.group(2)), False
            continue
        m = _RE_STEP.search(ln)
        if m:
            stage = m.group(1).strip()
            continue
        m = _RE_STAGE.search(ln)
        if m:
            stage = m.group(1).strip()
    if done is None or not total:
        return None
    return {"study": study, "stage": stage, "stage_short": short_stage(stage),
            "done": done, "total": total, "fails": fails, "finished": finished}


def _tail_text(path: str, nbytes: int = DISPATCH_TAIL_BYTES) -> str:
    with open(path, "rb") as f:
        size = f.seek(0, os.SEEK_END)
        f.seek(max(0, size - nbytes))
        return f.read().decode("utf-8", "replace")


def _rate_eta(root: str, key: str, done: int, total: int, now: float):
    """Темп по ДВУМ замерам: строки хода не несут меток времени, поэтому
    скорость меряется между опросами (виджет спрашивает раз в 20 с). Состояние
    - один крошечный файл; если его не прочитать или не записать, теряется
    только оценка остатка, а не сам ход."""
    path = os.path.join(root, RATE_STATE)
    state = {}
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
    except Exception:
        state = {}
    # замеры ПО КЛЮЧАМ: веток цепочки бывает несколько сразу, и один общий
    # замер они затирали бы друг другом - темп не появился бы никогда
    if not isinstance(state, dict) or not isinstance(state.get("keys"), dict):
        state = {"keys": {}}
    keys = state["keys"]
    prev = keys.get(key) or {}
    # СРЕДНЯЯ скорость от якоря, а не мгновенная. Мгновенная с удержанием
    # прежней оценки врала втрое и больше: задания с фермы приходят пачками,
    # темп прилипал к раннему всплеску и не остывал в простое. Поймано
    # наблюдением 04.10 - 2 задания за 4 минуты, а полоса обещала 9 минут на
    # 55 оставшихся вместо примерно двух часов.
    first_done, first_ts = prev.get("first_done"), prev.get("first_ts")
    if prev.get("total") != total or first_done is None or done < first_done:
        first_done, first_ts = done, now            # новая серия
    span = now - (first_ts or now)
    if span >= 15.0 and done > first_done:
        rate = (done - first_done) / span
    else:
        rate = prev.get("rate")
    # якорь не старше получаса: кампания меняет темп, и средняя с начала
    # перестаёт за ней успевать
    if span > 1800.0 and prev.get("ts"):
        first_done, first_ts = prev.get("done"), prev["ts"]
    keys[key] = {"total": total, "done": done, "ts": now, "rate": rate,
                 "first_done": first_done, "first_ts": first_ts}
    for stale in sorted(keys, key=lambda k: keys[k].get("ts") or 0)[:-8]:
        keys.pop(stale, None)           # память не растёт: последние восемь
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp, path)
    except Exception:
        pass
    eta = None
    if rate and rate > 0 and total and done < total:
        eta = (total - done) / rate
    return rate, eta


def _apply_dispatch(row: dict, got: dict, eta) -> None:
    row["done"], row["total"] = got["done"], got["total"]
    row["pct"] = max(0, min(100, int(round(100.0 * got["done"]
                                           / float(got["total"])))))
    if eta is not None:
        row["eta_sec"], row["eta_kind"] = round(eta), "rate"
    row["stage"] = got.get("stage_short")
    row["fails"] = got.get("fails")


def _dispatch_progress(root: str, now: float, errors: list) -> dict | None:
    """Самый свежий лог с ходом подачи. Ищем по СОДЕРЖИМОМУ, а не по имени:
    имена подач у драйверов меняются на каждую отправку (сосед по дереву,
    27.09: «не привязывайся к постоянному имени»)."""
    try:
        d = os.path.join(root, "logs")
        cands = []
        with os.scandir(d) as it:
            for e in it:
                if not e.name.endswith(".log"):
                    continue
                try:
                    st = e.stat()
                except OSError:
                    continue
                if now - st.st_mtime <= DISPATCH_FRESH_S:
                    cands.append((st.st_mtime, e.path))
        cands.sort(reverse=True)
        for _, path in cands[:DISPATCH_MAX_FILES]:
            try:
                text = _tail_text(path)
            except OSError:
                continue
            got = parse_dispatch(text)
            if not got:
                continue
            got["log"] = os.path.basename(path)
            key = "%s|%s" % (got["log"], got.get("study"))
            rate, eta = _rate_eta(root, key, got["done"], got["total"], now)
            got["rate_per_sec"], got["eta_sec"] = rate, eta
            return got
    except Exception as exc:
        errors.append("ход подачи: %s" % str(exc)[:50])
    return None


def _medians(tickets) -> dict:
    """Медиана длительности DONE-тикетов по типам - то же, что
    QueueStore.eta_sec, но по одному прочтению каталога."""
    by: dict = {}
    for t in tickets:
        if t.state == "done" and t.started_at and t.finished_at:
            by.setdefault(t.type, []).append(t.finished_at - t.started_at)
    return {k: statistics.median(v) for k, v in by.items() if v}


def _label(ttype: str, args: dict) -> str:
    sym = args.get("symbol") or args.get("symbols") or ""
    return ("%s %s" % (ttype, sym)).strip()


def summarize(tickets, now: float, root: str = ROOT) -> dict:
    """Чистая часть: из списка тикетов - счётчики, работа и очередь."""
    counts = {"queued": 0, "running": 0, "paused": 0,
              "done": 0, "failed": 0, "cancelled": 0}
    for t in tickets:
        if t.state in counts:
            counts[t.state] += 1

    def _when(t):
        return t.finished_at or t.started_at or t.created_at or 0.0

    failed_24h = sum(1 for t in tickets
                     if t.state == "failed" and _when(t) >= now - FAILED_WINDOW_S)
    med = _medians(tickets)

    runs = []
    for t in tickets:
        if t.state != "running":
            continue
        args = t.args or {}
        total = args.get("n_trials")
        done = count_cards(root, args.get("catalog_dir"))
        elapsed = max(0.0, now - (t.started_at or now))
        eta = eta_measured(elapsed, done, total)
        kind = "measured" if eta is not None else None
        if eta is None and med.get(t.type) is not None:
            eta, kind = max(0.0, med[t.type] - elapsed), "median"
        pct = None
        if done is not None and total:
            pct = max(0, min(100, int(round(100.0 * done / float(total)))))
        runs.append({
            "kind": "ticket", "id": t.id, "label": _label(t.type, args),
            "pid": t.owner_pid, "elapsed_sec": round(elapsed),
            "done": done, "total": total, "pct": pct,
            "eta_sec": None if eta is None else round(eta), "eta_kind": kind,
        })

    queued = []
    for t in tickets:
        if t.state != "queued":
            continue
        queued.append({
            "type": t.type, "label": _label(t.type, t.args or {}),
            "eta_sec": None if med.get(t.type) is None else round(med[t.type]),
            "eta_kind": None if med.get(t.type) is None else "median",
        })

    return {
        "queue": {"queued": counts["queued"], "running": counts["running"],
                  "paused": counts["paused"], "failed_24h": failed_24h},
        "runs": runs,
        "queued": queued[:MAX_QUEUED],
    }


def _detached_runs(root: str, now: float, seen_pids: set, errors: list) -> list:
    out = []
    try:
        import detach_run
        table = detach_run.live_cmdlines()
        for m in detach_run.read_markers():
            if not detach_run.marker_alive(m, table):
                continue
            pid = m.get("pid")
            if pid and pid in seen_pids:
                continue
            elapsed = None
            started = m.get("started_at")
            if started:
                try:
                    import datetime as dt
                    elapsed = max(0.0, now - dt.datetime.fromisoformat(
                        str(started)).timestamp())
                except Exception:
                    elapsed = None
            out.append({
                "kind": "detached", "id": str(m.get("name")),
                "label": str(m.get("name")), "pid": pid,
                "elapsed_sec": None if elapsed is None else round(elapsed),
                "done": None, "total": None, "pct": None,
                "eta_sec": None, "eta_kind": None, "quiet": False,
            })
    except Exception as exc:
        errors.append("маркеры: %s" % str(exc)[:60])
    return out


def _uptime_of(pid) -> float | None:
    if not pid:
        return None
    try:
        import psutil
        return max(0.0, time.time() - psutil.Process(int(pid)).create_time())
    except Exception:
        return None


def _ancestors(pid, depth: int = 6) -> list:
    out = []
    try:
        import psutil
        p = psutil.Process(int(pid))
        for _ in range(depth):
            p = p.parent()
            if p is None:
                break
            out.append(p.pid)
    except Exception:
        pass
    return out


def _chain_log_of(pid, root: str) -> str | None:
    """Лог ЦЕПОЧКИ, которой принадлежит процесс. У предков ищем
    '--plan logs/chains/<имя>.json': detach_run зовёт лог тем же именем, и ход
    ветки лежит в logs/<имя>.log. Без этой связки ход доставался только одной
    строке полосы - у остальных шкала стояла пустой при идущей работе
    (оператор, 04.10: «нижний статус-бар кампании всегда пустой»)."""
    try:
        import psutil
        p = psutil.Process(int(pid))
        for _ in range(6):
            try:
                m = _RE_PLAN.search(" ".join(p.cmdline()))
            except Exception:
                break
            if m:
                return os.path.join(root, "logs", m.group(1) + ".log")
            p = p.parent()
            if p is None:
                break
    except Exception:
        return None
    return None


def _driver_label(d: dict) -> str:
    """Короткая подпись, по которой ветки РАЗЛИЧИМЫ. Три процесса одного
    драйвера (--farm, --run early, --watch) выглядели одинаково, и полоса
    показывала три строки «t528_stage1_cheap» без разницы между ними."""
    base = os.path.basename(str(d.get("script") or "")).replace(".py", "")
    m = re.match(r"(t\d+)", base)
    short = m.group(1) if m else base[:10]
    cmd = str(d.get("cmd") or "")
    tail = cmd.split(".py", 1)[1] if ".py" in cmd else ""
    toks = [t for t in tail.split() if t not in ("-u", "-X", "utf8")]
    # первый ключ плюс его значение, если оно не второй ключ: "--run early"
    # должно остаться парой, а "--watch --interval 300" - просто "watch"
    args = []
    if toks:
        args.append(toks[0].lstrip("-"))
        if len(toks) > 1 and not toks[1].startswith("-"):
            args.append(toks[1])
    return (short + " " + " ".join(args)).strip()


def _driver_runs(root: str, now: float, seen_pids: set, errors: list) -> list:
    """Драйверы, подающие работу на ферму. Их знает driver_ps по форме
    командной строки, а не по белому списку - именно они чаще всего идут мимо
    очереди (27.09: очередь пуста, а два драйвера работают)."""
    out = []
    try:
        import driver_ps
        rows = driver_ps.drivers(driver_ps.list_processes())
        pids = {d.get("pid") for d in rows if d.get("pid")}
        for d in rows:
            pid = d.get("pid")
            if pid in seen_pids:
                continue
            # ВНУТРЕННИЕ задания кампании (t509 под t528) - не отдельные
            # прогоны: иначе они вытесняют из полосы саму кампанию
            if any(a in pids for a in _ancestors(pid)):
                continue
            up = _uptime_of(pid)
            out.append({
                "kind": "driver", "id": str(pid), "label": _driver_label(d),
                "pid": pid,
                "elapsed_sec": None if up is None else round(up),
                "done": None, "total": None, "pct": None,
                "eta_sec": None, "eta_kind": None, "quiet": False,
                "chain_log": _chain_log_of(pid, root),
            })
    except Exception as exc:
        errors.append("драйверы: %s" % str(exc)[:60])
    return out


def _known_runs(now: float, seen_pids: set, errors: list) -> tuple:
    """Известные лаборатории процессы (python_bridge.procwatch): прогоны
    отдельно, живые боты - одним числом, иначе пять ботов вытеснят из полосы
    то, ради чего она заведена. МОЛЧАЩИЙ лог помечается: «жив, тих, ничего не
    делает» - отдельный класс аварии, а не разновидность работы."""
    runs, bots = [], 0
    try:
        from python_bridge import procwatch
        for p in procwatch.scan():
            if p.kind != "прогон":
                continue
            if "бот" in p.label:
                bots += 1
                continue
            if p.pid in seen_pids:
                continue
            quiet = bool(p.log and (p.log_age_s or 0) / 60.0 > procwatch.QUIET_LOG_MIN)
            runs.append({
                "kind": "process", "id": str(p.pid), "label": p.label,
                "pid": p.pid, "elapsed_sec": round(p.wall_s or 0),
                "done": None, "total": None, "pct": None,
                "eta_sec": None, "eta_kind": None, "quiet": quiet,
            })
    except Exception as exc:
        errors.append("процессы: %s" % str(exc)[:60])
    return runs, bots


def collect(root: str = ROOT, now: float | None = None,
            with_farm: bool = True) -> dict:
    now = time.time() if now is None else now
    errors: list = []
    data = {"queue": {"queued": 0, "running": 0, "paused": 0, "failed_24h": 0},
            "runs": [], "queued": []}
    try:
        from python_bridge.manager.queue_store import QueueStore
        q = QueueStore(os.path.join(root, "run_catalog", "_queue"))
        data = summarize(q.list(), now, root)
    except Exception as exc:
        errors.append("очередь: %s" % str(exc)[:60])

    seen = {r.get("pid") for r in data["runs"] if r.get("pid")}
    data["runs"].extend(_driver_runs(root, now, seen, errors))
    seen |= {r.get("pid") for r in data["runs"] if r.get("pid")}
    known, bots = _known_runs(now, seen, errors)
    data["runs"].extend(known)
    seen |= {r.get("pid") for r in data["runs"] if r.get("pid")}
    data["runs"].extend(_detached_runs(root, now, seen, errors))
    # ХОД - КАЖДОЙ ветке свой, из её собственного лога цепочки. До 04.10 ход
    # доставался одной строке, и вторая шкала стояла пустой при идущей работе.
    attached = False
    for row in data["runs"]:
        logp = row.pop("chain_log", None)
        if not logp or not os.path.isfile(logp):
            continue
        try:
            got = parse_dispatch(_tail_text(logp))
        except OSError:
            got = None
        if not got:
            continue
        got["log"] = os.path.basename(logp)
        key = "%s|%s" % (got["log"], got.get("study") or got.get("stage") or "")
        _, eta = _rate_eta(root, key, got["done"], got["total"], now)
        _apply_dispatch(row, got, eta)
        attached = True

    # запасной путь: ход есть, а чья это ветка - неизвестно (драйвер внутри
    # bash-цепочки, и driver_ps его не ловит). Тогда подача идёт отдельной
    # строкой: работа есть, и молчать о ней нельзя.
    if not attached:
        disp = _dispatch_progress(root, now, errors)
        if disp:
            row = next((r for r in data["runs"] if r["kind"] == "driver"), None)
            if row is None:
                row = {"kind": "dispatch", "id": disp["log"],
                       "label": disp["log"], "pid": None,
                       "elapsed_sec": None, "quiet": False}
                data["runs"].insert(0, row)
            _apply_dispatch(row, disp, disp.get("eta_sec"))
            data["dispatch"] = disp

    for row in data["runs"]:
        row.pop("chain_log", None)
    # строки с ходом - наверх: ради них полоса и заведена
    data["runs"].sort(key=lambda r: (r.get("pct") is None, -(r.get("pct") or 0)))
    data["runs"] = data["runs"][:MAX_RUNS]
    data["bots"] = bots
    data["farm"] = _farm_pulse(errors) if with_farm else None
    data["ts"] = int(now)
    data["errors"] = errors
    return data


def _fmt_dur(sec) -> str:
    if sec is None:
        return "?"
    sec = int(sec)
    if sec < 3600:
        return "%d мин" % (sec // 60)
    return "%d ч %02d м" % (sec // 3600, (sec % 3600) // 60)


def _print_human(d: dict) -> None:
    f = d.get("farm")
    if f:
        print("ферма: занято %s из %s слотов, в очереди %s, посчитано %s%s"
              % (f.get("busy"), f.get("slots"), f.get("queued"), f.get("done"),
                 "  ПУЛЬС МОЛЧИТ" if f.get("stale") else ""))
    q = d["queue"]
    print("очередь: ждут %d, идут %d, пауза %d, провалов за сутки %d; живых ботов %d"
          % (q["queued"], q["running"], q["paused"], q["failed_24h"],
             d.get("bots", 0)))
    if not d["runs"]:
        print("  ничего не считает")
    for r in d["runs"]:
        line = "  [%s] %s%s%s" % (r["kind"], r["label"],
                                  "  " + r["stage"] if r.get("stage") else "",
                                  "  МОЛЧИТ" if r.get("quiet") else "")
        if r.get("pct") is not None:
            line += "  %d/%s (%d%%)" % (r["done"], r["total"], r["pct"])
        if r.get("elapsed_sec") is not None:
            line += "  прошло %s" % _fmt_dur(r["elapsed_sec"])
        if r.get("eta_sec") is not None:
            tilde = "~" if r.get("eta_kind") == "median" else ""
            line += "  осталось %s%s" % (tilde, _fmt_dur(r["eta_sec"]))
        print(line)
    for e in d["queued"]:
        print("  ждёт: %s  %s%s" % (e["label"], "~" if e.get("eta_kind") else "",
                                    _fmt_dur(e.get("eta_sec"))))
    for e in d["errors"]:
        print("  !! источник не прочитан - %s" % e)


class _T:
    """Тикет-заглушка для самотеста: те же поля, что читает summarize."""

    def __init__(self, **kw):
        self.id = kw.get("id", "x")
        self.type = kw.get("type", "campaign")
        self.args = kw.get("args", {})
        self.state = kw.get("state", "queued")
        self.created_at = kw.get("created_at", 0.0)
        self.started_at = kw.get("started_at")
        self.finished_at = kw.get("finished_at")
        self.owner_pid = kw.get("owner_pid")
        self.priority = kw.get("priority", 0)


def _self_test() -> int:
    import tempfile
    now = 1000000.0
    tmp = tempfile.mkdtemp(prefix="run_status_")
    cat = os.path.join(tmp, "cards")
    os.makedirs(cat)
    for i in range(42):
        open(os.path.join(cat, "C_%d.json.gz" % i), "wb").close()
    open(os.path.join(cat, "notes.txt"), "wb").close()   # не карточка

    n = count_cards(tmp, "cards")
    assert n == 42, "карточки: ждали 42, получили %r" % n
    assert count_cards(tmp, "нет-такого") is None, "нет каталога -> None, не 0"

    e = eta_measured(3600.0, 42, 120)
    want = 3600.0 * 78 / 42
    assert abs(e - want) < 1e-6, "остаток по темпу: %r против %r" % (e, want)
    assert eta_measured(3600.0, 120, 120) == 0.0
    assert eta_measured(3600.0, None, 120) is None

    tickets = [
        _T(id="r1", state="running", started_at=now - 3600,
           args={"symbol": "AUDCAD", "n_trials": 120, "catalog_dir": cat},
           owner_pid=4242),
        _T(id="q1", state="queued", created_at=now - 10),
        _T(id="q2", state="queued", created_at=now - 5),
        _T(id="d1", state="done", started_at=now - 8000, finished_at=now - 4400),
        _T(id="d2", state="done", started_at=now - 9000, finished_at=now - 4200),
        _T(id="f1", state="failed", finished_at=now - 600),
        _T(id="f2", state="failed", finished_at=now - 5 * 24 * 3600),  # старый
    ]
    s = summarize(tickets, now, root=tmp)

    assert s["queue"] == {"queued": 2, "running": 1, "paused": 0,
                          "failed_24h": 1}, s["queue"]
    r = s["runs"][0]
    assert r["done"] == 42 and r["total"] == 120 and r["pct"] == 35, r
    assert r["eta_kind"] == "measured", r
    assert abs(r["eta_sec"] - round(want)) <= 1, r
    assert r["elapsed_sec"] == 3600, r
    # медиана DONE: 3600 и 4800 -> 4200; ждущий тикет получает её как оценку
    assert s["queued"][0]["eta_sec"] == 4200, s["queued"][0]
    assert s["queued"][0]["eta_kind"] == "median"

    # прогресс неизвестен -> остаток из медианы минус уже прошедшее
    t2 = [_T(id="r2", state="running", started_at=now - 1200, args={}),
          _T(id="d1", state="done", started_at=now - 8000, finished_at=now - 4400)]
    s2 = summarize(t2, now, root=tmp)
    r2 = s2["runs"][0]
    assert r2["pct"] is None and r2["eta_kind"] == "median", r2
    assert r2["eta_sec"] == 2400, r2      # 3600 медианы минус 1200 прошедших

    # ХОД ПОДАЧИ: живой хвост лога драйвера от 27.09
    log = (
        "[t464] перекрёстный прогон на половине B: 288\n"
        "[study:t464_tp_speeduB495868] 288 jobs over 3 symbols | remote_ok=3\n"
        "  [1/288] ok AUDNZD__sell__B__t001__A (remote)\n"
        "  [2/288] FAIL AUDNZD__sell__B__t002__A (remote)\n"
        "  [77/288] ok AUDNZD__sell__B__t026__A (remote)\n")
    dp = parse_dispatch(log)
    assert dp["done"] == 77 and dp["total"] == 288, dp
    assert dp["fails"] == 1 and dp["finished"] is False, dp
    assert dp["stage_short"] == "перекр. B", dp
    # НОВАЯ подача обнуляет счёт - иначе процент прошлой читался бы как текущий
    dp2 = parse_dispatch(log + "[study:t464_tp_speeduA496938] 288 jobs over 3 symbols\n")
    assert dp2["done"] == 0 and dp2["total"] == 288, dp2
    fin = parse_dispatch(log + "[study:t464_tp_speeduB495868] итог: заданий 288 "
                               "из 288 посчитано, провалено 0 -> код 0\n")
    assert fin["finished"] and fin["done"] == 288, fin
    assert short_stage("[t464] круг 3: попыток 5") == "круг 3"

    # ВТОРАЯ форма хода (04.10): локальная ветка цепочки считает остатком
    # ячеек по паре, и до этой правки её шкала стояла пустой
    loc = ("[after_job] шаг 'T-547: мини-прогон судим и код тот же': код 0, 0.0 мин\n"
           "[T-547] USDCAD early: осталось 98 из 100, проход 1\n")
    dl = parse_dispatch(loc)
    assert dl["done"] == 2 and dl["total"] == 100, dl
    assert dl["stage_short"] == "USDCAD early", dl
    # шаг цепочки годится как этап, когда ход считается подачами
    st = parse_dispatch("[after_job] шаг 'T-547 ферма: наша лента': код 0, 1.0 мин\n"
                        "  [39/101] ok f_49808722 (remote)\n")
    assert st["done"] == 39 and st["stage_short"] == "T-547", st

    # темп по двум замерам: 40 заданий за 20 с -> 2 в секунду, остаток 100 с
    rt = tempfile.mkdtemp(prefix="run_status_rate_")
    os.makedirs(os.path.join(rt, "logs"))
    _rate_eta(rt, "k", 100, 400, now)
    rate, eta = _rate_eta(rt, "k", 140, 400, now + 20)
    assert abs(rate - 2.0) < 1e-9, rate
    assert abs(eta - 130.0) < 1e-9, eta

    # ПУЛЬС фермы: живая строка журнала пула от 27.09
    line = ("11:13:13 ПУЛЬС: занято 12 из 104 слотов (свободно 92), память 19 "
            "из 157 ГБ, диск свободно 44.1 ГБ (живых окон 0 на 0.0 ГБ, ждут "
            "диска 0), пространств 7, в очереди 1, посчитано 863")
    p = parse_pulse(line)
    assert p == {"busy": 12, "slots": 104, "mem_gb": 19, "mem_total_gb": 157,
                 "queued": 1, "done": 863}, p
    assert parse_pulse("11:13:13 воркер поднят") is None, "не ПУЛЬС -> None"
    assert parse_pulse("") is None

    print("run_status self-test OK: карточки 42/120 -> 35%%, остаток измеренный "
          "%d с, медианный %d с, провалов за сутки 1 (старый не считается), "
          "ПУЛЬС разобран как %d из %d слотов" % (r["eta_sec"], r2["eta_sec"],
                                                  p["busy"], p["slots"]))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="машинный вывод")
    ap.add_argument("--no-farm", action="store_true",
                    help="не ходить на ферму по ssh (быстрее, но без ПУЛЬСа)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _self_test()
    d = collect(with_farm=not a.no_farm)
    if a.json:
        print(json.dumps(d, ensure_ascii=False))
    else:
        _print_human(d)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
