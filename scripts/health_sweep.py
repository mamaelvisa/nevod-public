#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Обход здоровья лаборатории. Его гоняет планировщик, а не человек.

ЗАЧЕМ. Приборы для этого написаны давно - farm_check.py, run_health.py,
farmnode_watchdog.py, - но вызывались руками. Обнаружение того, что ферма встала,
происходило глазами оператора и с опозданием на часы: 14.08 пять осиротевших
воркеров по 8.4 ГБ держали FARMNODE пятьдесят три минуты, и снаружи это выглядело
как «ферма висит». Пункт «G. Scheduled health checks» лежал в
docs/AUTOMATION_CANDIDATES.md с 01.08 несделанным.

ЧТО ПРОВЕРЯЕТ (каждое - отдельная беда с отдельным остыванием):
  сироты фермы     работа, пережившая снятие локальной стороны;
  тихий застой     прогон, который считает или ждёт, но молчит в лог;
  бэкап            зеркала отстают от HEAD (25.07 диск был полон часами);
  хук              pre-commit не взведён на этой машине;
  очередь          приостановленные тикеты с приоритетом выше нуля;
  диск фермы       том тикового кэша подходит к полу, ниже которого воркер
                   отказывается стартовать;
  связь терминалов проба сторожа ботов (T-248): терминал без связи, без
                   разрешения торговать, с протухшим тиком в торговые часы,
                   или проба, которая сама не обновляется.

ЧЕГО НЕ ДЕЛАЕТ. Не перезапускает ничего сам. Прецедент farmnode_watchdog:
«две настоящие аварии требовали разных починок, а не одного консервного
действия». Единственное исключение - снятие СИРОТ, и только по явному ключу
--kill-orphans: сирота по определению это работа, которую уже никто не
соберёт, но даже её снятие никогда не проходит молча (голосом и в лог).

ОСТЫВАНИЕ. Тревога, которая повторяется каждые пятнадцать минут, перестаёт
быть тревогой. Про каждую беду голос звучит раз в --cooldown-hours; в лог
пишется всегда. Возврат к норме пишется в лог и снимает остывание, чтобы
следующий случай был слышен сразу.

    python -X utf8 scripts/health_sweep.py                 # один обход
    python -X utf8 scripts/health_sweep.py --kill-orphans  # + снимать сирот
    python -X utf8 scripts/health_sweep.py --self-test     # проверить тревогу
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import ntpath
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# Appended LAST so nothing in scripts/ can shadow another import; needed
# only to reach winquiet, which stops pythonw's children from flashing
# console windows on the operator's desktop.
sys.path.append(os.path.join(ROOT, "scripts"))

import winquiet  # noqa: E402,F401
import stan_alert  # noqa: E402

from python_bridge import procwatch  # noqa: E402

LOG = os.path.join(ROOT, "logs", "health_sweep.log")
STATE = os.path.join(ROOT, "logs", "health_state.json")
# winquiet.python_exe, not sys.executable: under pythonw the latter breeds
# console-less grandchildren whose ssh windows the Popen patch cannot hide.
PY = [winquiet.python_exe(), "-X", "utf8"]


class Problem:
    def __init__(self, key: str, text: str, voice: str) -> None:
        self.key, self.text, self.voice = key, text, voice


def log(line: str) -> None:
    """В файл всегда, на экран - если он есть.

    Планировщик запускает это через pythonw.exe, у которого sys.stdout это
    None: голый print() там падает с AttributeError на первой же строке, то
    есть сторож умирал бы молча ровно тем способом, который сам ищет.
    """
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(f"[{stamp}] {line}\n")
    if sys.stdout is not None:
        try:
            print(line, flush=True)
        except Exception:                                       # noqa: BLE001
            pass


def _sh(argv: list[str], timeout: int) -> tuple[int, str]:
    try:
        p = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()
    except subprocess.TimeoutExpired:
        return 124, f"таймаут {timeout} с"
    except Exception as exc:                                    # noqa: BLE001
        return 125, f"не удалось запустить: {exc}"


def load_state() -> dict:
    try:
        with open(STATE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:                                           # noqa: BLE001
        return {}


def save_state(state: dict) -> None:
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1)


def speak(text: str, severity: str = "warn", title: str | None = None,
          context: str = "") -> str:
    """One alert (T-483, 28.09.2026): a TEXT notification to the operator's
    assistant assistant via scripts/stan_alert.py; the old voice (alert_user.ps1)
    speaks only when the text path fails. Returns "stan" / "voice" / "lost"
    and never raises - the cooldown bookkeeping in main() is unchanged."""
    return stan_alert.notify("health_sweep.py", text, severity=severity,
                             title=title, context=context)


#: assistant's severity per problem key (T-483). A key is matched by its head (the
#: part before ":"), so per-ticket, per-bot and per-file keys inherit the level
#: of their check. Red tests and a FAILED self-test are "crit"; pure hygiene
#: (documents, reports, hooks, review) is "info" - and so is the synthetic
#: --self-test problem, which says of itself "это не авария". The rest: "warn".
SEVERITY_CRIT_KEYS = ("tests_red", "guard_red", "self_test:queue_failed_BLIND", "disk_wear:crit")
SEVERITY_INFO_HEADS = ("doc_size", "reports_orphans", "hooks", "findings_fresh_over",
                       "findings_digest_broken", "review_overdue", "review_never",
                       "doc_links", "self_test")


def severity_of(key: str) -> str:
    if key in SEVERITY_CRIT_KEYS:
        return "crit"
    if key.split(":", 1)[0] in SEVERITY_INFO_HEADS:
        return "info"
    return "warn"


# ------------------------------------------------------------------ проверки
#: farm_check speaks about several classes at once (orphans, read-only disks,
#: code drift). It is one ssh round trip, so it runs ONCE per sweep and every
#: check reads the same output - two subprocesses would double the farm login
#: cost and could disagree with each other.
_FARM_OUT: dict = {}


def farm_check_output(kill: bool = False) -> str:
    key = bool(kill)
    if key not in _FARM_OUT:
        argv = PY + [os.path.join(ROOT, "scripts", "farm_check.py"), "--quiet"]
        if kill:
            argv.append("--kill-orphans")
        _FARM_OUT[key] = _sh(argv, timeout=180)[1]
    return _FARM_OUT[key]


def check_detached_pulse() -> list[Problem]:
    """ПУЛЬС ОТЦЕПЛЕННЫХ ПРОГОНОВ (T-228 x 08.09). Маркер снимается только при
    коде 0, поэтому каждый убитый руками прогон оставляет его лежать навсегда:
    к вечеру 08.09 накопилось 18, и сухой прогон показал, что первая загрузка
    после блэкаута подняла бы их ВСЕ разом. Отметка живых маркеров каждые 20
    минут - это то, по чему перезапуск отличает «шло, когда погас свет» от
    «умерло давно». Беды здесь нет: это работа, а не тревога."""
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import detach_run
        detach_run.stamp_alive()
    except Exception as exc:                                    # noqa: BLE001
        return [Problem("detach_pulse",
                        "ПУЛЬС ОТЦЕПЛЕННЫХ ПРОГОНОВ НЕ ПРОСТАВЛЕН: %s: %s.\n"
                        "  Без него перезапуск после блэкаута не отличает живой прогон от давно умершего."
                        % (type(exc).__name__, exc),
                        "Пульс отцепленных прогонов не проставлен.")]
    return []


def check_live_passport() -> list[Problem]:
    """Паспорт БОЕВЫХ конфигов (решение оператора 08.09: переотбор по календарю
    выключен, пересмотр - по событию). Событие здесь ровно одно: конфиг, который
    торгует, больше не удовлетворяет критерию, под который его брали, либо его
    паспорт вообще нельзя найти. Без этой проверки «пересмотр по событию»
    означает «пересмотра нет»: раньше паспорт спрашивали у кандидатов на отбор,
    а у уже торгующих ног - никто."""
    import json as _json
    code, out = _sh(PY + [os.path.join(ROOT, "scripts", "live_passport_watch.py"), "--json"], timeout=600)
    try:
        rows = _json.loads(out.strip().splitlines()[-1]) if out.strip() else []
    except (ValueError, IndexError):
        return [Problem("live_passport:прибор",
                        "ПАСПОРТ БОЕВЫХ КОНФИГОВ: прибор не ответил (код %s):\n  %s" % (code, out[-300:]),
                        "Сторож паспорта боевых конфигов не ответил.")]
    bad = [r for r in rows if not r.get("ok")]
    if not bad:
        return []
    lines = ["  %s (%s, карточка %s): %s%s" % (r.get("name"), r.get("symbol"), r.get("card_run_id") or "-",
                                               r.get("verdict"), (" - " + r["why"]) if r.get("why") else "")
             for r in bad]
    return [Problem("live_passport",
                    "БОЕВОЙ КОНФИГ БЕЗ ДЕЙСТВУЮЩЕГО ПАСПОРТА (%d из %d):\n%s\n"
                    "  Это и есть событие для пересмотра: переотбор по календарю выключен (T-258)."
                    % (len(bad), len(rows), "\n".join(lines)),
                    "%d боевых конфигов без действующего паспорта." % len(bad))]


def check_farm_readonly(out: str | None = None) -> list[Problem]:
    """T-250 (07.09.2026): the farm answered ssh, its code matched and it had no
    orphans while / and /data sat in emergency_ro - every fold preflight died
    with EROFS and the sweep said "очередь: норма". farm_check writes a probe
    file now; this check is the half that makes the sweep SAY it."""
    out = farm_check_output() if out is None else out
    lines = [ln.strip() for ln in out.splitlines()
             if "ДИСК ФЕРМЫ READ-ONLY" in ln or "ФС ФЕРМЫ В АВАРИЙНОМ RO" in ln]
    if not lines:
        return []
    return [Problem(
        "farm_readonly",
        "ФЕРМА ТОЛЬКО ДЛЯ ЧТЕНИЯ - СЧЁТ НЕВОЗМОЖЕН:\n  " + "\n  ".join(lines)
        + "\n  Ни один фолд не посчитается: сайдкары, результаты и очередь пишутся на эти ФС."
          "\n  Лечится не перезапуском кампании, а fsck и перезагрузкой фермы (T-250).",
        "Диски фермы в режиме только для чтения, счёт невозможен. Смотри задачу T-250.")]


def check_farm_media(out: str | None = None) -> list[Problem]:
    """T-250 (27.09.2026): the controller resets that put /data read-only on 26.09
    came from a 181 GB download onto the SMR media disk, not from the runs. farm_check
    reads that disk's last sar interval and the resets of the last hour; this check
    makes the sweep SAY it while the download is still running."""
    out = farm_check_output() if out is None else out
    lines = [ln.strip() for ln in out.splitlines()
             if "МЕДИАДИСК ФЕРМЫ ЗАХЛЁБЫВАЕТСЯ" in ln or "СБРОСЫ КОНТРОЛЛЕРА ФЕРМЫ" in ln]
    if not lines:
        return []
    return [Problem(
        "farm_media",
        "МЕДИАДИСК ФЕРМЫ ПОД ДОЛГОЙ ЗАПИСЬЮ:\n  " + "\n  ".join(lines)
        + "\n  Лечится не перезапуском прогонов: остановить или отложить запись на ферму (T-250).",
        "Медиадиск фермы захлёбывается, идёт большая запись, прогоны ждут диск. Смотри задачу T-250.")]


JANITOR_LOG = os.path.join(ROOT, "logs", "disk_janitor.jsonl")
CARDS_ALARM_AFTER_H = 1.0


def check_cards_disk(path: str = JANITOR_LOG, now: float | None = None,
                     tail_lines: int = 400) -> list[Problem]:
    """T-447 (28.09.2026): the local janitor wrote "ПОЛ НЕ ВОССТАНОВЛЕН" for the cards disk
    529 times over nine days (18.09 22:35 .. 27.09 22:05) and nobody heard it - the verdict
    lived only in logs/disk_janitor.jsonl, while this sweep watched the farm's disks and
    never the local one. Now the sweep reads the janitor's latest verdicts for host "cards"
    and speaks when the floor has stayed unrestored for more than an hour: the janitor has
    nothing left to clean, so it is a human decision (what to move, what to buy)."""
    import datetime as _dt
    import json as _json
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()[-tail_lines:]
    except OSError:
        return []
    rows = []
    for ln in lines:
        try:
            r = _json.loads(ln)
        except ValueError:
            continue
        if r.get("host") == "cards":
            rows.append(r)
    if not rows or "НЕ ВОССТАНОВЛЕН" not in str(rows[-1].get("verdict")):
        return []
    first = rows[-1]
    for r in reversed(rows):
        if "НЕ ВОССТАНОВЛЕН" not in str(r.get("verdict")):
            break
        first = r
    try:
        since = _dt.datetime.fromisoformat(str(first["ts"])[:19]).timestamp()
    except (KeyError, ValueError):
        return []
    hours = ((now if now is not None else time.time()) - since) / 3600.0
    if hours < CARDS_ALARM_AFTER_H:
        return []
    free = rows[-1].get("free_before")
    return [Problem(
        "cards_disk",
        "ДИСК КАРТОЧЕК НИЖЕ ПОЛА %.0f Ч: свободно %s ГБ при поле %s, уборщику чистить нечего "
        "(logs/disk_janitor.jsonl, с %s). Решение человека: что перенести и куда (T-447)."
        % (hours, free, rows[-1].get("floor"), str(first.get("ts"))[:16]),
        "Диск карточек ниже пола уже %.0f часов, уборщику чистить нечего, нужен человек. "
        "Смотри задачу T-447." % hours)]


WEAR_LOG = os.path.join(ROOT, "logs", "disk_wear.jsonl")
WEAR_ACK = os.path.join(ROOT, "logs", "disk_wear_ack.json")     # {"until": "YYYY-MM-DD", "reason": "..."}: the operator knows, the wear alarm is silent until that date (the blind alarm never is)
WEAR_STALE_H = 24.0
WEAR_CRIT_DAYS = 14.0


def _wear_rows() -> list:
    import disk_wear as DW
    return DW.rows_of(DW.read_wmi())


def _wear_acked(ack_path: str, now: dt.datetime) -> bool:
    try:
        with open(ack_path, encoding="utf-8") as fh:
            return now.date() <= dt.date.fromisoformat(str(json.load(fh)["until"])[:10])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def check_disk_wear(log_path: str = WEAR_LOG, ack_path: str = WEAR_ACK, now: float | None = None, rows_fn=None) -> list[Problem]:
    """T-597 (17.10.2026): the SMART counter of the system SSD was read only by the briefing at the start of a session, so the rise of the write rate from 0.5 to 1.2 TB a day (12-17.10) went unseen for five days and the briefing kept
    saying '0.5 TB/day, 85 days'. The sweep now keeps logs/disk_wear.jsonl itself (a record every disk_wear.LOG_EVERY_H hours) and speaks when the working rate (the larger of the last day's and the last week's) leaves fewer than
    disk_wear.DAYS_WARN days to the vendor's passport; under WEAR_CRIT_DAYS the key is 'disk_wear:crit'. A log that has not grown for WEAR_STALE_H hours is a problem of its own: a counter nobody reads is how this was missed."""
    import disk_wear as DW
    nd = dt.datetime.fromtimestamp(now if now is not None else time.time())
    hist = DW.read_log(log_path)
    if not hist or (nd - dt.datetime.fromisoformat(hist[-1]["t"])).total_seconds() >= DW.LOG_EVERY_H * 3600.0:
        try:
            DW.append_log((rows_fn or _wear_rows)(), nd, path=log_path)
            hist = DW.read_log(log_path)
        except Exception as exc:                                # noqa: BLE001 - told below once the log is a day old
            log("  износ диска: счётчик не прочитан: %s" % exc)
    if not hist or (nd - dt.datetime.fromisoformat(hist[-1]["t"])).total_seconds() > WEAR_STALE_H * 3600.0:
        return [Problem("disk_wear_blind",
                        "ЖУРНАЛ ИЗНОСА ДИСКА НЕ ПОПОЛНЯЕТСЯ больше %.0f ч (%s, последняя запись %s): SMART не читается. Темп износа сейчас никто не меряет."
                        % (WEAR_STALE_H, os.path.basename(log_path), hist[-1]["t"] if hist else "нет"),
                        "Журнал износа системного диска не пополняется больше суток, SMART не читается.")]
    if _wear_acked(ack_path, nd):
        return []
    out = []
    for name in sorted(hist[-1]["disks"]):
        st = DW.wear_state(hist, name, nd)
        if st is None or st["days_left"] >= DW.DAYS_WARN:
            continue
        left = max(st["days_left"], 0.0)
        out.append(Problem(
            "disk_wear:crit" if left < WEAR_CRIT_DAYS else "disk_wear",
            "ИЗНОС ДИСКА %s: записано %.1f ТБ из паспорта %.0f (%.0f%%), рабочий темп %.2f ТБ в сутки (последние сутки %s, неделя %s) - паспорт через %.0f сут (%s). Найти писателя: scripts/write_census.py. "
            "Знает человек - тишина до даты: logs/disk_wear_ack.json {\"until\": \"ГГГГ-ММ-ДД\", \"reason\": \"...\"} (T-597)."
            % (name, st["tb"], st["passport"], 100.0 * st["tb"] / st["passport"], st["rate"],
               ("%.2f" % st["rate_day"]) if st["rate_day"] is not None else "-", ("%.2f" % st["rate_week"]) if st["rate_week"] is not None else "-",
               left, (nd + dt.timedelta(days=left)).strftime("%d.%m")),
            "Системный диск изнашивается быстро: паспорт через %.0f суток при нынешнем темпе, %.1f терабайта в сутки. Нужен человек, смотри задачу T-597." % (left, st["rate"])))
    return out


TAPE_PACK_LOG = os.path.join(ROOT, "logs", "tape_pack.jsonl")
TAPE_LIVE_ROOT = "C:/MT5Live"
TAPE_UNPACKED_AFTER_DAYS = 3.0


def check_tape_packed(log_path: str = TAPE_PACK_LOG, live_root: str = TAPE_LIVE_ROOT, now: float | None = None,
                      max_age_days: float = TAPE_UNPACKED_AFTER_DAYS) -> list[Problem]:
    """T-570 (07.10.2026): the finished days of a bot's tape (tape/ticks_YYYYMMDD.bin) are packed to .gz by scripts/tape_pack.py, which a schedule runs. The sweep speaks only once the packer HAS
    run on this machine (logs/tape_pack.jsonl exists: a machine that never adopted it has nothing to be late), and then in two cases: the last run is older than `max_age_days` while plain finished
    days older than that are lying around (the schedule died), or the last run reported a problem (a locked original, a failed verification)."""
    import glob as _glob
    import json as _json
    try:
        with open(log_path, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return []
    last = None
    for ln in reversed(lines):
        try:
            last = _json.loads(ln)
            break
        except ValueError:
            continue
    if not isinstance(last, dict):
        return []
    now = time.time() if now is None else now
    try:
        last_at = dt.datetime.fromisoformat(str(last["at"])[:19]).timestamp()
    except (KeyError, ValueError):
        return []
    out: list[Problem] = []
    errors = last.get("errors") or []
    if errors:
        out.append(Problem("tape_pack_errors",
                           "УПАКОВЩИК ЛЕНТЫ СООБЩИЛ О %d ПРОБЛЕМАХ в последнем прогоне (%s): файл, который держит читатель, или упаковка, не прошедшая сверку; оригинал остаётся, "
                           "лента читается как раньше (logs/tape_pack.jsonl, T-570)" % (len(errors), str(last.get("at"))[:16]),
                           "Упаковщик ленты ботов сообщил о проблемах, оригиналы остались на месте."))
    if now - last_at > max_age_days * 86400.0:
        cutoff = now - max_age_days * 86400.0
        plain = 0
        for p in _glob.glob(os.path.join(live_root, "bot_state*", "tape", "ticks_*.bin")):
            if re.match(r"^ticks_\d{8}(?:_\d+)?\.bin$", os.path.basename(p)):
                try:
                    if os.path.getmtime(p) < cutoff:
                        plain += 1
                except OSError:
                    pass
        if plain:
            out.append(Problem("tape_unpacked",
                               "УПАКОВЩИК ЛЕНТЫ НЕ ЗАПУСКАЛСЯ %.0f СУТ (последний %s), а прошедших суток без упаковки %d: расписание умерло или не взведено (scripts/tape_pack.py, T-570)"
                               % ((now - last_at) / 86400.0, str(last.get("at"))[:16], plain),
                               "Упаковщик ленты ботов не запускался больше %.0f суток, расписание не работает." % max_age_days))
    return out


def check_orphans(kill: bool) -> list[Problem]:
    out = farm_check_output(kill)
    lines = [ln for ln in out.splitlines() if "СИРОТА" in ln or "снимаю сирот" in ln]
    if not lines:
        return []
    killed = "снимаю сирот" in out
    what = "сняты" if killed else "НЕ сняты (нужен --kill-orphans)"
    return [Problem(
        "farm_orphans",
        "СИРОТЫ НА ФЕРМЕ (" + what + "):\n  " + "\n  ".join(lines),
        f"На ферме осиротевшая работа, {what}. Смотри лог обхода здоровья.")]


def check_stalls() -> list[Problem]:
    out = []
    for p in procwatch.scan():
        v = procwatch.verdict(p)
        if v == procwatch.FINE:
            continue
        out.append(Problem(
            f"stall:{p.label}",
            f"{procwatch.VERDICT_TEXT[v]}\n  {p.label} pid {p.pid}, "
            f"живёт {procwatch.fmt_age(p.wall_s)}, CPU/wall {p.ratio:.2f}, "
            f"лог молчит {procwatch.fmt_age(p.log_age_s or 0)}",
            f"Прогон {p.label} молчит {procwatch.fmt_age(p.log_age_s or 0)}."))
    return out


#: bot_liveness verdicts that are NOT an alarm. "ПОДНЯТ" joined 28.09 (T-484 item 1): by bot_liveness' own
#: definition a just-raised bot cannot have traded yet and "это не молчание" - yet it was voiced every ~6 h for
#: nineteen hours on all ten family bots (assistant's triage 10:50). A crash loop is the live watchdog's to catch.
#: "ПОСАДКА" joined 06.10: a bot the operator put on the landing (open_first_order false on both sides, T-473/T-474) that has closed its last cycle and holds
#: nothing is silent on purpose - it had been voiced as "МОЛЧИТ" at every sweep since 28.09 (three bots, 105 log lines on one of them).
BOT_QUIET_VERDICTS = ("OK", "СНЯТ", "НЕ ЗАПУСКАЛСЯ", "НЕ ВОСКРЕСНЕТ", "ПОДНЯТ", "ПАУЗА", "ПОСАДКА")


def check_bot_liveness() -> list[Problem]:
    """Жив ли КАЖДЫЙ бот - по его последней сделке и своему процессу (T-277).

    ЭТА ПРОВЕРКА СТОИЛА ДЕСЯТЬ ТЫСЯЧ. Живой бот XAUUSD умер 06.08 от дефекта кода,
    корзина осталась без управления и была снесена стоп-аутом (-9 865.25), а узнали об
    этом 13.09 - через 38 суток. Всё это время терминал был жив и канал отвечал, а
    сторож смотрел ИМЕННО НА КАНАЛ: «связь терминалов» была зелёной каждый день.
    Второй бот простоял 17 суток. Пять конфигов не запускались никогда.

    Поэтому судится не канал, а каждый конфиг поимённо, и порог считается в ТОРГОВЫХ
    днях: тревога в воскресенье на боте, торговавшем в пятницу, ложная, а ложная
    тревога учит не верить сторожу - в этот же день такое уже случилось с терминалом.
    """
    import subprocess
    try:
        r = subprocess.run([sys.executable, "-X", "utf8",
                            os.path.join(ROOT, "scripts", "bot_liveness.py"), "--json"],
                           capture_output=True, text=True, timeout=300,
                           encoding="utf-8", errors="replace")
        rows = json.loads(r.stdout or "[]")
    except Exception as exc:                                   # noqa: BLE001
        return [Problem("bot_liveness:failed",
                        "проверка живости ботов не отработала: %s" % exc,
                        "Проверка живости ботов не отработала")]
    out = []
    for row in rows:
        v = row.get("verdict")
        # "НЕ ВОСКРЕСНЕТ" НЕ ИДЁТ В ГОЛОС НАМЕРЕННО (T-277, 15.09). Бот торгует
        # исправно, и до ближайшего перебоя питания ничего не происходит - а голос
        # повторялся бы каждый обход, неся действие, которое всё равно принимает
        # человек (флаг enabled в autostart.json это решение про живые деньги).
        # Голос, звучащий без возможного действия, учит глушить сторожа: так уже
        # было с нехваткой места на ферме 18.08. Вердикт остаётся видимым в отчёте
        # bot_liveness и в брифинге сессии, где его читают осознанно.
        if v in BOT_QUIET_VERDICTS:
            continue
        out.append(Problem("bot_%s:%s" % (v, row.get("bot")),
                           "БОТ %s: %s - %s" % (row.get("bot"), v, row.get("why")),
                           "Бот %s: %s" % (row.get("bot"), v)))
    return out


def check_orphan_stalls() -> list[Problem]:
    """Висяки ВНЕ списка известных прогонов - дополнение к check_stalls.

    ЗАЧЕМ ОТДЕЛЬНАЯ ПРОВЕРКА, а не строка в procwatch.KNOWN. check_stalls
    обходит только процессы из разрешительного списка (кампания,
    walk-forward, живой бот, демоны). 31.08 набор сторожей провисел 2 часа
    45 минут и остался невидим: pytest в списке нет. Дописать pytest значило
    бы закрыть ровно этот случай и остаться на один промах позади в
    следующий раз - список уже трижды латали именно так.
    Здесь список ПЕРЕВЁРНУТ: следим за всем, что запущено из нашего дерева,
    кроме тех, кому простаивать положено. Новый вид прогона попадает под
    надзор сам.
    """
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import orphan_stalls
    bad, dropped, debris = orphan_stalls.scan(interval_s=8.0)
    out = []
    for p_ in bad:
        out.append(Problem(
            f"orphan_stall:{p_['pid']}",
            ("ВИСЯК ВНЕ СПИСКА: pid %s, живёт %.0f мин, прирост CPU %+.3f с%s"
             + chr(10) + "  %s")
            % (p_["pid"], p_["age_min"], p_["delta_cpu"],
               (" - " + p_["reason"]) if p_.get("reason") else "",
               (p_["cmd"] or "")[:90]),
            "Процесс %s стоит %.0f минут и не двигает счётчик."
            % (p_["pid"], p_["age_min"])))
    # Мусор и выброшенные замеры - в лог, но НЕ в тревогу: осиротевший
    # наблюдатель лога никого не будит, а разбудив однажды, приучит
    # пролистывать и настоящий висяк.
    for d in debris:
        log("  наблюдатель-сирота: pid %s, %.1f сут, %s"
            % (d["pid"], d["age_min"] / 1440.0, (d["cmd"] or "")[:70]))
    for d in dropped:
        log("  замер выброшен (номер переиспользован): pid %s" % d["pid"])
    return out


# Полный набор гоняется ночью; если последняя запись старше этого, канал
# протух так же надёжно, как если бы он был красным.
TESTS_STALE_HOURS = 30.0
#: T-326: guard-тесты идут после коммита; след, не догнавший HEAD за столько
#: часов, значит прогон после коммита не состоялся
GUARD_STALE_HOURS = 2.0


def check_tests_red() -> list[Problem]:
    """Красный полный набор ДОЛЖЕН будить, а не ждать открытия сессии.

    ЗАЧЕМ, числами ревью 31.08: в logs/test_state.json с 01:23 лежало
    "2502 прошли, красных 3", и первый из них покраснел ещё 30.08 в 10:52 -
    35 часов и 15 коммитов поверх красного ядра. Крик в test_sweep.py:101-108
    написан, но обёрнут в except Exception: pass, а сторож канала тревоги
    ищет подпись, которой test_sweep не пишет. Итог: ЕДИНСТВЕННЫМ читателем
    красноты остался брифинг при старте сессии, то есть человек - и только
    если он сессию открыл.
    Эта проверка закрывает случай целиком и самым дешёвым способом: обход
    здоровья идёт каждые двадцать минут сам, файл читается напрямую, и ни
    один хрупкий канал в цепочке не участвует. Ровно вчерашний вывод проекта
    - "сторож, поставленный не в той точке, опаснее отсутствующего" -
    применённый к сторожу, который эти тесты и охранял.
    ПРОТУХШИЙ набор шумит так же, как красный: молчащий канал и зелёный
    канал снаружи неразличимы, а это тот самый немой отказ.
    """
    path = os.path.join(ROOT, "logs", "test_state.json")
    try:
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError) as exc:
        return [Problem("tests_state",
                        "НЕ ЧИТАЕТСЯ logs/test_state.json: %s" % exc,
                        "Состояние тестов не читается.")]
    full = state.get("full") or {}
    failed = full.get("failed") or 0
    ids = full.get("failed_ids") or []
    at = str(full.get("at") or "")
    out = []
    if failed:
        out.append(Problem(
            "tests_red",
            ("ПОЛНЫЙ НАБОР КРАСНЫЙ: %d из %d, прогон %s" + chr(10) + "  %s")
            % (failed, (full.get("passed") or 0) + failed, at or "?",
               (chr(10) + "  ").join(str(x) for x in ids[:6])),
            "Полный набор тестов красный: %d." % failed))
    age_h = _age_hours(at)
    if age_h is not None and age_h > TESTS_STALE_HOURS:
        out.append(Problem(
            "tests_stale",
            "ПОЛНЫЙ НАБОР ПРОТУХ: последний прогон %s, это %.0f часов назад"
            % (at, age_h),
            "Полный набор тестов не гонялся %.0f часов." % age_h))
    # GUARD-СЛЕД (T-326, 16.09): набор идёт после коммита, а не в воротах, и
    # красный HEAD обязан кричать отсюда - иначе перенос из ворот купил бы
    # тишину вместо времени.
    fast = state.get("fast") or {}
    if fast:
        fids = [str(x) for x in (fast.get("failed_ids") or [])]
        fcommit = str(fast.get("commit") or "")[:12]
        if (fast.get("failed") or 0) > 0 or fast.get("rc") not in (0, None):
            out.append(Problem(
                "guard_red",
                "GUARD-ТЕСТЫ КРАСНЫЕ на %s (прогон %s): %s"
                % (fcommit[:8] or "?", str(fast.get("at") or "?"), ", ".join(fids[:6]) or "(имён нет)"),
                "Guard-тесты красные на последнем коммите."))
        else:
            _code, head = _sh(["git", "rev-parse", "HEAD"], timeout=30)
            head = (head or "").strip()[:12]
            fage = _age_hours(str(fast.get("at") or ""))
            if fcommit and head and not head.startswith(fcommit) and not fcommit.startswith(head) \
                    and fage is not None and fage > GUARD_STALE_HOURS:
                out.append(Problem(
                    "guard_stale",
                    "GUARD-ПРОГОН НЕ ДОГНАЛ HEAD: след на %s, HEAD %s, %.0f ч"
                    "\n  Руками: python -X utf8 scripts/test_sweep.py --fast" % (fcommit[:8], head[:8], fage),
                    "Guard-тесты не гонялись на текущем коммите %.0f часов." % fage))
    return out


def _age_hours(stamp: str):
    """Возраст отметки в часах. None если разобрать нечего.

    Отметка пишется с зоной (+00:00), а сравнивать её с наивным now() -
    ошибка на величину зоны; здесь это три часа, то есть десятая часть
    порога. Поэтому приводим обе стороны к UTC явно.
    """
    if not stamp:
        return None
    try:
        when = dt.datetime.fromisoformat(stamp)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    now = dt.datetime.now(dt.timezone.utc)
    return (now - when).total_seconds() / 3600.0


def check_backup() -> list[Problem]:
    code, out = _sh(PY + [os.path.join(ROOT, "scripts", "backup_push.py"),
                          "--status"], timeout=120)
    bad = [ln.strip() for ln in out.splitlines()
           if "consecutive_failures=" in ln and "consecutive_failures=0" not in ln]
    if not bad:
        return []
    return [Problem("backup", "БЭКАП ОТСТАЁТ:\n  " + "\n  ".join(bad),
                    "Бэкап проекта отстаёт, зеркало не принимает коммиты.")]


def check_hooks() -> list[Problem]:
    code, out = _sh(PY + [os.path.join(ROOT, "scripts", "install_hooks.py"),
                          "--check"], timeout=60)
    if code == 0:
        return []
    return [Problem("hooks", "ХУК НЕ ВЗВЕДЁН:\n  " + out.replace("\n", "\n  "),
                    "Проверка перед коммитом не взведена на этой машине.")]


def check_queue() -> list[Problem]:
    code, out = _sh(PY + ["-m", "python_bridge.manager", "list"], timeout=60)
    hot = [ln.strip() for ln in out.splitlines()
           if "paused" in ln and "prio=0" not in ln]
    if not hot:
        return []
    return [Problem(
        "queue_mine",
        f"МИНА В ОЧЕРЕДИ: {len(hot)} приостановленных тикетов с приоритетом "
        f"выше нуля - их пробуждение вытеснит работу с приоритетом 0 "
        f"(задача T-002):\n  " + "\n  ".join(hot),
        f"В очереди {len(hot)} приостановленных тикетов с высоким приоритетом.")]


# ОКНО ПАМЯТИ ПО ПРОВАЛАМ, Ч: за сутки провал ещё чинят, дальше он история.
QUEUE_FAILED_WINDOW_H = 24.0


def check_queue_failed(queue_dir: str | None = None,
                       window_hours: float = QUEUE_FAILED_WINDOW_H,
                       now: float | None = None) -> list[Problem]:
    """ПРОВАЛЕННЫЙ ТИКЕТ - ЭТО БЕДА, А НЕ «НЕ В РАБОТЕ» (T-209).

    check_queue выше считает бедой только приостановленный тикет с высоким
    приоритетом, то есть смотрит на то, что ПОМЕШАЕТ работать. Работа, уже
    остановившаяся, не попадала сюда вообще: тикет 20260903_070313_7b15b1 стал
    failed 04.09 в 01:44, и до 13:40 сторож каждые десять минут докладывал
    «очередь: норма». Тишина прибора была прочитана как здоровье - тот же
    класс, что и с монитором фермы 03.09.

    ОТДЕЛЬНАЯ ПРОБЛЕМА НА КАЖДЫЙ ТИКЕТ, а не одна на все: остывание считается
    по ключу, и общий ключ означал бы, что первый провал глушит следующие шесть
    часов все остальные - включая тот, который случится через минуту. Ключ
    несёт id тикета, поэтому НОВЫЙ провал слышен сразу, а старый повторяется
    не чаще --cooldown-hours.

    Печатается причина (note тикета - это код выхода от демона, расшифрованный
    study.explain_ticket_note) и путь к логу: «упал» и «дошёл до конца с дырами
    в выборке» требуют разного, и различить их обязан сторож, а не человек.
    """
    from python_bridge.manager.queue_store import DEFAULT_QUEUE_DIR, QueueStore
    from python_bridge.study import explain_ticket_note

    now = dt.datetime.now().timestamp() if now is None else now
    q = QueueStore(queue_dir or DEFAULT_QUEUE_DIR)
    out = []
    for t in q.failed_recently(window_hours * 3600.0, now=now):
        when = t.finished_at or t.started_at or t.created_at or now
        age_h = max(0.0, (now - when) / 3600.0)
        out.append(Problem(
            f"queue_failed:{t.id}",
            f"ТИКЕТ ПРОВАЛЕН ({age_h:.1f} ч назад): {t.id}  тип {t.type}\n"
            f"  причина: {explain_ticket_note(t.note) or '(причина не записана)'}\n"
            f"  лог: {os.path.join(q.dir, t.id + '.log')}",
            f"Тикет очереди провален: {t.type}."))
    return out


def selftest_queue_failed() -> list[Problem]:
    """Самопроверка ходит по НАСТОЯЩЕЙ дороге провала (T-209, п.1).

    Синтетическая беда, выдуманная прямо в main, проверяет только голос - а
    молчал сторож не голосом, а глазами. Здесь на диск кладётся настоящий
    failed-тикет во временной очереди и через него зовётся check_queue_failed:
    разбор JSON, окно суток, расшифровка кода выхода. Ключ переименован в
    self_test:*, чтобы синтетика никогда не делила остывание с живым тикетом.
    """
    import tempfile
    now = dt.datetime.now().timestamp()
    tid = "SELFTEST_00000000_000000"
    with tempfile.TemporaryDirectory(prefix="nevod_selftest_queue_") as tmp:
        with open(os.path.join(tmp, tid + ".json"), "w", encoding="utf-8") as fh:
            json.dump({"id": tid, "type": "campaign", "args": {}, "priority": 0,
                       "state": "failed", "machines": ["local"],
                       "preemptible": True, "created_at": now - 3600.0,
                       "started_at": now - 3500.0, "finished_at": now - 120.0,
                       "owner_pid": None, "note": "exit code 3",
                       "history": []}, fh, ensure_ascii=False)
        found = check_queue_failed(queue_dir=tmp, now=now)
    if not found:
        return [Problem(
            "self_test:queue_failed_BLIND",
            "САМОПРОВЕРКА ПРОВАЛЕНА: синтетический failed-тикет проверкой НЕ "
            "найден - сторож слеп на провалы очереди",
            "Самопроверка провалена: сторож не видит провал очереди.")]
    return [Problem(f"self_test:{p.key}", "САМОПРОВЕРКА: " + p.text,
                    "Самопроверка сторожа здоровья. Это не авария.")
            for p in found]


# ЗАПАС НАД ПОЛОМ, ГБ - за сколько до отказа начинать говорить.
#
# Пол берётся из политики (fleet_policy.DISK_FLOOR_GB = 15): ниже него воркер
# отказывается стартовать, и это уже не предупреждение, а остановка счёта.
# Запас назван замером 21.08, а не выбран круглым: одно 18-месячное окно
# ЗОЛОТА стоит 2.3 ГБ производного слоя (times/bid/ask по 0.77 ГБ - смотрено
# на диске фермы), плюс сам паркет при перевозе. За один золотой тикет том
# /data/tick_cache похудел с 28 до 24.1 ГБ свободных. Значит 10 ГБ запаса -
# это два-три золотых окна форы: достаточно, чтобы успеть решить, что чистить,
# и мало настолько, чтобы тревога не звучала месяцами впустую.
FARM_DISK_HEADROOM_GB = 10.0


def check_farm_disk(headroom_gb: float = FARM_DISK_HEADROOM_GB) -> list[Problem]:
    """Свободное место на томе тикового кэша фермы.

    ЗАЧЕМ ОТДЕЛЬНОЙ ПРОВЕРКОЙ. Производный слой (mmap-сайдкары) строится на
    ферме ПО ТРЕБОВАНИЮ, при первом обращении к окну, и остаётся лежать. То
    есть место тратит не человек, а сама очередь, молча и по 2-4 ГБ за тикет.
    Кончится оно не отказом с грохотом, а тем, что воркеры перестанут
    стартовать - `fleet_policy.DISK_FLOOR_GB` для того и существует, - и
    снаружи это выглядит как «ферма опять недогружена». Ровно тот класс, ради
    которого этот обход написан.

    ДВА КЛЮЧА, А НЕ ОДИН, И ЭТО НЕ ПЕДАНТИЗМ: остывание считается по ключу, и
    будь ключ общим, предупреждение заглушило бы настоящий отказ на шесть
    часов - то есть тревога тем надёжнее молчала бы, чем хуже становилось.

    НЕИЗМЕРЕННОЕ НЕ РАВНО ЗДОРОВОМУ. Ферма недоступна или проба не вернула
    нужный том - говорим об этом в лог и НЕ возвращаем «норму»; про саму
    недоступность есть кому кричать (сироты, застой).
    """
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import fleet                                            # noqa: PLC0415
    from python_bridge.fleet_policy import DISK_FLOOR_GB    # noqa: PLC0415

    s = fleet.sample_farm()
    if not getattr(s, "reachable", False):
        log(f"  диск фермы: НЕ ИЗМЕРЕН (ферма недоступна: "
            f"{getattr(s, 'error', None)}) - это не «норма»")
        return []
    disks = getattr(s, "disks", None) or {}
    path = next((p for p in disks if "tick_cache" in p), None)
    if path is None:
        log(f"  диск фермы: НЕ ИЗМЕРЕН (проба не вернула том тикового кэша; "
            f"вернула {sorted(disks)}) - это не «норма»")
        return []

    free = float(disks[path])
    if free <= DISK_FLOOR_GB:
        return [Problem(
            "farm_disk_floor",
            f"ДИСК ФЕРМЫ НИЖЕ ПОЛА: на {path} свободно {free:.1f} ГБ при "
            f"поле {DISK_FLOOR_GB:.0f} ГБ - воркеры откажутся стартовать, "
            f"и это будет выглядеть как недогруз фермы",
            f"Диск фермы ниже пола: свободно {free:.0f} гигабайт. "
            f"Воркеры перестанут стартовать.")]
    if free <= DISK_FLOOR_GB + headroom_gb:
        return [Problem(
            "farm_disk_low",
            f"ДИСК ФЕРМЫ НА ИСХОДЕ: на {path} свободно {free:.1f} ГБ, пол "
            f"{DISK_FLOOR_GB:.0f} ГБ, запас {free - DISK_FLOOR_GB:.1f} ГБ - "
            f"это два-три золотых окна производного слоя",
            f"Диск фермы на исходе: свободно {free:.0f} гигабайт "
            f"при пороге {DISK_FLOOR_GB + headroom_gb:.0f}.")]
    log(f"  диск фермы: {free:.1f} ГБ свободно на {path} "
        f"(пол {DISK_FLOOR_GB:.0f}, тревога от {DISK_FLOOR_GB + headroom_gb:.0f})")
    return []


T161_REFUSAL = os.path.join(ROOT, "logs", "t161_refusal.json")
T161_REPORT = os.path.join(ROOT, "docs", "reports", "T161_alfa_day_spreads.json")
T161_MAX_AGE_H = 30.0        # the snapshot is daily; a day and a night of slack


def check_alfa_snapshot(now: float | None = None) -> list[Problem]:
    """T-235 (07.09.2026): the daily Alfa spread snapshot (T161) must not fail
    silently. Two signals: the refusal marker the snapshot leaves when it
    cannot attach to the terminal, and the age of the last report - the
    second catches a scheduler that simply stopped firing (04.09: the task
    had no next run and nobody noticed for three days)."""
    now = time.time() if now is None else now
    out = []
    if os.path.exists(T161_REFUSAL):
        try:
            with open(T161_REFUSAL, encoding="utf-8") as fh:
                ref = json.load(fh)
        except (OSError, ValueError):
            ref = {}
        out.append(Problem(
            "alfa_snapshot:refusal",
            "СНИМОК СПРЕДОВ АЛЬФЫ (T161) ОТКАЗАН:\n  %s в %s\n  терминал %s"
            % (ref.get("why", "?"), ref.get("t", "?"), ref.get("terminal", "?")),
            "Снимок спредов Альфы не смог подключиться к терминалу."))
    try:
        age_h = (now - os.path.getmtime(T161_REPORT)) / 3600.0
    except OSError:
        age_h = None
    if age_h is None or age_h > T161_MAX_AGE_H:
        out.append(Problem(
            "alfa_snapshot:stale",
            "СНИМОК СПРЕДОВ АЛЬФЫ (T161) ПРОТУХ: %s\n  %s"
            % ("отчёта нет" if age_h is None else "последний %.0f ч назад (порог %.0f)" % (age_h, T161_MAX_AGE_H),
               T161_REPORT),
            "Дневной снимок спредов Альфы не обновлялся больше суток."))
    return out


# T-248 (07.09.2026): the link probe of scripts/live_watchdog.py attaches to
# every gateway once per half hour and writes this file; the verdict is here.
LINK_JSON = os.path.join(ROOT, "logs", "terminal_link.json")
LINK_STALE_SEC = 90 * 60     # two probe passes of the watchdog (30 min each)
TICK_STALE_SEC = 30 * 60     # a major on a live gateway never goes this quiet in trading hours


def market_is_open(ts: float) -> bool:
    """The FX week in UTC: closed from Friday 21:00 to Sunday 21:00 - all of
    Saturday, Friday from 21:00, Sunday before 21:00. Only tick FRESHNESS is
    subject to it; connected / trade_allowed are judged around the clock (a
    terminal that lost its server on Saturday will not trade on Monday
    either)."""
    d = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    wd = d.weekday()
    if wd == 5:
        return False
    if wd == 4 and d.hour >= 21:
        return False
    if wd == 6 and d.hour < 21:
        return False
    return True


def terminal_key(path: str) -> str:
    """terminal_link:<basename of the terminal's directory> - MT5Live,
    "MetaTrader 5 Alfa-Forex", MT5Cent. One key per gateway: two dead
    gateways must not share a cooldown (the farm-disk lesson, 21.08)."""
    base = ntpath.basename(ntpath.dirname(str(path)))
    return "terminal_link:" + (base or str(path))


def check_terminal_link(now: float | None = None, path: str = LINK_JSON) -> list[Problem]:
    """A terminal PROCESS that is alive says nothing about the LINK. 07.09 two
    of three terminals ran without a window (raised by boot_recovery after
    the blackout) and looked dead; a hidden terminal with a modal dialog in
    front of it (password change, expired demo, an update) is the mirror
    case - pid and bot.lock both say "fine", nothing trades. The watchdog's
    probe writes connected / trade_allowed / tick age per terminal; this
    check turns it into problems with the usual cooldown and voice.

    Failure = probe error (initialize failed, no process, timeout),
    connected=False, trade_allowed=False, or a tick older than
    TICK_STALE_SEC IN TRADING HOURS (market_is_open, so a weekend never
    cries). A file older than LINK_STALE_SEC, or missing, is the probe not
    running - a problem of its own, never silence: the entries inside it
    are then history and are NOT judged (a two-hour-old connected=False is
    not a fact about now)."""
    now = time.time() if now is None else now
    stale_key = "terminal_link:probe_stale"
    voice_stale = "Проба связи терминалов не обновляется. Сторож ботов не проходит."
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError:
        return [Problem(stale_key,
                        "ПРОБА СВЯЗИ ТЕРМИНАЛОВ НЕ ПИСАЛАСЬ: нет %s - сторож ботов "
                        "(NevodLiveWatchdog) не проходит или запущен старым кодом без "
                        "T-248; перезапустить его" % path, voice_stale)]
    except ValueError as exc:
        return [Problem(stale_key,
                        "ПРОБА СВЯЗИ ТЕРМИНАЛОВ НЕ ЧИТАЕТСЯ: %s: %s" % (path, exc),
                        voice_stale)]
    entries = {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}
    if not entries:
        return [Problem(stale_key,
                        "ПРОБА СВЯЗИ ТЕРМИНАЛОВ ПУСТА: %s - в манифесте нет ни одного "
                        "шлюза с включённым ботом?" % path, voice_stale)]
    newest = max(float(e.get("ts") or 0.0) for e in entries.values())
    age = now - newest
    if age > LINK_STALE_SEC:
        return [Problem(stale_key,
                        "ПРОБА СВЯЗИ ТЕРМИНАЛОВ НЕ ОБНОВЛЯЕТСЯ: последняя %.0f мин назад "
                        "при пороге %.0f - сторож ботов (NevodLiveWatchdog) стоит или не "
                        "доходит до пробы; записи в файле устарели и не судятся"
                        % (age / 60.0, LINK_STALE_SEC / 60.0), voice_stale)]
    out = []
    for tpath, e in entries.items():
        name = ntpath.basename(ntpath.dirname(str(tpath))) or str(tpath)
        ts = float(e.get("ts") or newest)
        reasons, short = [], []
        if e.get("error"):
            reasons.append("ОТКАЗ ПРОБЫ: %s" % e["error"])
            short.append("проба связи не прошла")
        else:
            if e.get("connected") is False:
                reasons.append("НЕТ СВЯЗИ С СЕРВЕРОМ (connected=False)")
                short.append("нет связи с сервером")
            if e.get("trade_allowed") is False:
                reasons.append("ТОРГОВЛЯ ЗАПРЕЩЕНА (trade_allowed=False: кнопка "
                               "Алготрейдинг снята или счёт только для чтения)")
                short.append("торговля запрещена")
            tick_age = e.get("tick_age_sec")
            if tick_age is not None and float(tick_age) > TICK_STALE_SEC and market_is_open(ts):
                reasons.append("ТИК ПРОТУХ: %s последний раз %.0f мин назад в торговые "
                               "часы (порог %.0f)"
                               % (e.get("symbol"), float(tick_age) / 60.0, TICK_STALE_SEC / 60.0))
                short.append("тик протух")
        if not reasons:
            continue
        out.append(Problem(
            terminal_key(tpath),
            "СВЯЗЬ ТЕРМИНАЛА %s (%s):\n  %s\n  проба %.0f мин назад, символ %s"
            % (name, tpath, "; ".join(reasons), (now - ts) / 60.0, e.get("symbol")),
            "Терминал %s: %s." % (name, ", ".join(short))))
    if not out:
        log("  связь терминалов: шлюзов %d, проба %.0f мин назад, все connected"
            % (len(entries), age / 60.0))
    return out


def check_terminal_drops(now: dt.datetime | None = None) -> list[Problem]:
    """T-619 (26.10): the terminal's own log counts the re-connections that the 30-minute link probe cannot see
    (07:52-09:00 on 26.10: Alfa 137 and Robo 80 drops, probe 'connected' every time). The count and the limit
    live in scripts/terminal_drops.py; this is its caller."""
    import terminal_drops
    return [Problem(k, t, v) for k, t, v in terminal_drops.problems(now)]


_DOC_OVER = re.compile(r"\d+(?:\.\d+)? КБ > потолка \d+ КБ")


def doc_size_lines(out: str) -> list[str]:
    """The preflight lines that report a document over its cap - ONLY the two shapes preflight prints for
    that (preflight.py: "<path>: N КБ > потолка M КБ" and "<path>: ОТСУТСТВУЕТ"). The first edition took any
    line holding the word "потолка" and so raised "document outgrew its cap" on the PASSING check
    "[OK ] местный полк не больше потолка" for eleven days (assistant's triage 28.09 17:17, T-484 item 2)."""
    out_lines = []
    for ln in out.splitlines():
        s = ln.strip()
        if s.startswith("[OK"):
            continue
        if _DOC_OVER.search(s) or s.endswith(": ОТСУТСТВУЕТ"):
            out_lines.append(s)
    return out_lines


def check_doc_sizes() -> list[Problem]:
    """Потолки обязательных документов, ПО ВСЕМУ репозиторию.

    Эта половина переехала сюда 15.08 из pre-commit. Там она была
    общерепозиторной и при двух агентах в одном дереве блокировала коммит того,
    кто беду не вызывал: реестр рос у одного, а вставал другой. Гейт теперь
    смотрит только на затронутое коммитом, а вопрос «здоров ли репозиторий»
    задаёт этот обход - и отвечает голосом, а не блокировкой. Разделение то же,
    что у install_hooks --check: «взведён ли гейт на ЭТОЙ машине» и «есть ли он
    в репозитории» - разные вопросы.
    """
    code, out = _sh(PY + [os.path.join(ROOT, "scripts", "preflight.py")], timeout=300)
    lines = doc_size_lines(out)
    if not lines:
        return []
    return [Problem("doc_size", "ДОКУМЕНТ ПЕРЕРОС ПОТОЛОК:\n  " + "\n  ".join(lines),
                    "Документ перерос потолок читаемости.")]


def check_findings_fresh() -> list[Problem]:
    """Свежих выводов в FINDINGS больше порога - пора консолидировать.

    Это ЗАПЛАНИРОВАННАЯ половина мягкого потолка (решение оператора 23.08):
    коммит числом записей не блокируется, дневной сигнал печатает старт
    сессии, а этот обход - тот же канал тревоги с шестичасовым отбоем -
    напоминает, если сигнал стоит неделю игнорированным. Порог и разбор
    живут в findings_rotate (FRESH_CAP), здесь только вызов."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    try:
        import findings_rotate as fr
        heads = fr.fresh_entries(open(fr.FINDINGS, "rb").read())
    except Exception as exc:                                    # noqa: BLE001
        return [Problem("findings_digest_broken",
                        f"дайджест FINDINGS не построился: {exc!r} - мягкий "
                        f"потолок ослеп",
                        "Дайджест выводов сломан.")]
    if len(heads) <= fr.FRESH_CAP:
        return []
    return [Problem(
        "findings_fresh_over",
        f"СВЕЖИХ ВЫВОДОВ {len(heads)} ПРИ ПОРОГЕ {fr.FRESH_CAP} - "
        f"консолидировать старейшие: python -X utf8 "
        f"scripts/findings_rotate.py --digest, затем --section ... --apply",
        "Свежие выводы переросли порог, пора консолидировать.")]


def check_alert_channel(window_hours: float = 24.0) -> list[Problem]:
    """Сам канал тревоги падал недавно - и об этом никто не узнал.

    23.08 дисковая авария фермы прошла БЕЗ ЗВУКА: четыре ALERT подряд
    кончились «alert_user.ps1 itself failed: TimeoutExpired(30)», и это было
    видно только тому, кто читает лог сторожа глазами. Канал, который обязан
    будить, не имеет права умирать молча (T-141). Проверка дешёвая: хвост
    лога сторожа FARMNODE за последние сутки на подпись отказа озвучки. Окно
    в сутки, а не «когда-либо»: старые отказы уже прожиты, тревога нужна
    про КАНАЛ СЕЙЧАС."""
    # ДВЕ ПОПРАВКИ ПО РЕВЬЮ 31.08, и обе про то, что сторож смотрел В ОДНУ
    # ТОЧКУ. Первая: логов, куда пишется отказ озвучки, несколько, а читался
    # один - из четырнадцати мест, зовущих alert_user.ps1, покрывалось одно.
    # Вторая: подписи РАЗНЫЕ. Здесь искалось «alert_user.ps1 itself failed»,
    # а live_watchdog.py:93 пишет «alert_user.ps1 failed:» - без слова
    # itself, то есть мимо фильтра. Сторож канала, слепой к половине канала,
    # опаснее отсутствующего: он создаёт впечатление проверенного.
    log_paths = [os.path.join(ROOT, "logs", n) for n in
                 ("farmnode_watchdog.log", "test_sweep.log", "live_watchdog.log",
                  "health_sweep.log")]
    SIGNS = ("alert_user.ps1 itself failed", "alert_user.ps1 failed")
    lines = []
    for log_path in log_paths:
        try:
            with open(log_path, encoding="utf-8", errors="replace") as fh:
                lines.extend(fh.readlines()[-400:])
        except OSError:
            continue       # нет лога - нет и свидетельств; не выдумываем
    if not lines:
        return []
    cutoff = dt.datetime.now() - dt.timedelta(hours=window_hours)
    bad = []
    for ln in lines:
        if not any(s in ln for s in SIGNS):
            continue
        try:
            ts = dt.datetime.strptime(ln[1:20], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if ts >= cutoff:
            bad.append(ln.strip())
    if not bad:
        return []
    return [Problem(
        "alert_channel_dead",
        f"КАНАЛ ТРЕВОГИ ПАДАЛ {len(bad)} раз(а) за последние "
        f"{window_hours:.0f} ч - озвучка умирала на настоящих авариях:\n  "
        + "\n  ".join(bad[-3:]),
        f"Канал голосовой тревоги падал {len(bad)} раз за сутки. "
        f"Аварии проходят без звука.")]


def check_review_age(max_days: float) -> list[Problem]:
    """Ревью не делалось слишком долго.

    Намеренно НЕ отдельная задача планировщика, которая раз в неделю пишет
    отчёт. Отчёт, который никто не заказывал, никто и не читает - так умерли
    четыре реестра до этого. Здесь ревью встроено в уже работающий канал
    тревоги: пока код не менялся, никто не напоминает; накопился дифф и прошёл
    срок - об этом скажут тем же голосом, что и про застрявший прогон.
    """
    anchor_path = os.path.join(ROOT, "docs", "reviews", "_anchor.json")
    try:
        with open(anchor_path, encoding="utf-8") as fh:
            anchor = json.load(fh)
        last = dt.datetime.strptime(anchor["date"], "%Y-%m-%d")
        commit = anchor.get("commit", "?")
    except Exception:                                           # noqa: BLE001
        return [Problem("review_never",
                        "РЕВЬЮ НЕ ДЕЛАЛОСЬ НИ РАЗУ (нет docs/reviews/_anchor.json)",
                        "Ревью кода не делалось ни разу.")]

    days = (dt.datetime.now() - last).days
    if days < max_days:
        return []
    code, out = _sh(["git", "log", "--oneline", f"{commit}..HEAD"], timeout=30)
    n = len([ln for ln in out.splitlines() if ln.strip()])
    if n == 0:
        return []       # код не менялся - ревьюить нечего, молчим
    return [Problem(
        "review_overdue",
        f"РЕВЬЮ ПРОСРОЧЕНО: {days} дней с прошлого ({commit}), "
        f"накопилось коммитов: {n}.\n  Запустить: python -X utf8 scripts/review.py",
        f"Ревью кода просрочено на {days} дней, накопилось {n} коммитов.")]


DOC_LINKS_STATE = os.path.join(ROOT, "logs", "doc_links_state.json")
DOC_LINKS_FILES = ("docs/FINDINGS.md", "docs/INFRA_LESSONS.md")


def check_doc_links() -> list[Problem]:
    """Полная сверка ссылок FINDINGS и INFRA_LESSONS - раз на смену HEAD (T-326).

    Из ворот коммита эта сверка ушла по условию (63-72 с на каждом коммите),
    а ссылка ломается и коммитом, который документ не трогает, - удалением
    отчёта. Поэтому полный проход живёт здесь и запускается, только когда HEAD
    сдвинулся с прошлого прохода: 90 с на коммит, ноль - на тишине."""
    code, head = _sh(["git", "rev-parse", "HEAD"], timeout=30)
    head = (head or "").strip()[:12]
    if code != 0 or not head:
        return []
    try:
        with open(DOC_LINKS_STATE, encoding="utf-8") as fh:
            last = json.load(fh)
    except (OSError, ValueError):
        last = {}
    if last.get("head") == head:
        return []
    out: list[Problem] = []
    for rel in DOC_LINKS_FILES:
        rc, text = _sh(PY + [os.path.join(ROOT, "scripts", "verify_claims.py"),
                             "--file", rel, "--quiet"], timeout=600)
        if rc != 0:
            tail = "\n  ".join((text or "").strip().splitlines()[-6:])
            out.append(Problem("doc_links:" + rel,
                               "БИТЫЕ ССЫЛКИ в %s (HEAD %s):\n  %s" % (rel, head, tail),
                               "Битые ссылки в %s." % os.path.basename(rel)))
    try:
        os.makedirs(os.path.dirname(DOC_LINKS_STATE), exist_ok=True)
        tmp = DOC_LINKS_STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"head": head, "at": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                       "problems": len(out)}, fh)
        os.replace(tmp, DOC_LINKS_STATE)
    except OSError:
        pass
    return out


def check_reports_orphans() -> list[Problem]:
    """Свежий отчёт без дороги из FINDINGS/задачи/журнала (T-326 г) - мягкая тревога:
    старый долг только считается, свежий (2 ч - 2 суток) называется по имени."""
    rc, text = _sh(PY + [os.path.join(ROOT, "scripts", "reports_orphans.py"), "--strict"],
                   timeout=120)
    if rc == 0:
        return []
    lines = (text or "").strip().splitlines()
    fresh = [ln.strip() for ln in lines if "СВЕЖИЙ БЕЗ ДОРОГИ" in ln]
    return [Problem("reports_orphans",
                    (lines[0] if lines else "сироты-отчёты") + "\n  " + "\n  ".join(fresh[:8]),
                    "Свежих отчётов без ссылки: %d." % len(fresh))]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kill-orphans", action="store_true",
                    help="снимать найденных сирот фермы (никогда не молча)")
    ap.add_argument("--cooldown-hours", type=float, default=6.0)
    ap.add_argument("--review-max-days", type=float, default=7.0,
                    help="сколько дней ревью может не делаться, пока код менялся")
    ap.add_argument("--farm-disk-headroom-gb", type=float,
                    default=FARM_DISK_HEADROOM_GB,
                    help="за сколько ГБ до пола диска фермы начинать говорить")
    ap.add_argument("--self-test", action="store_true",
                    help="подложить синтетическую беду и проверить путь тревоги")
    ap.add_argument("--no-voice", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        # THE SELF-TEST RUNS THE REAL main() - so it gets its OWN log, its OWN state and no voice (cloud audit of the self-tests,
        # 29.09, finding 3). It used to append to the real logs/health_sweep.log, POP EVERY REAL TRACKED ALARM from
        # logs/health_state.json ("снято с учёта": the live alarms forgotten, their 6 h cooldown restarted) and notify assistant -
        # documented as a routine command in LAB_MANUAL.md, so a human or an agent did run it.
        import tempfile
        global LOG, STATE, speak
        _d = tempfile.mkdtemp(prefix="health_selftest_")
        LOG, STATE = os.path.join(_d, "health_sweep.log"), os.path.join(_d, "health_state.json")
        speak = lambda text, severity="warn", title=None, context="": "selftest"       # noqa: E731

    log("=" * 60)
    log(f"обход здоровья ({'со снятием сирот' if args.kill_orphans else 'без снятия сирот'})")

    problems: list[Problem] = []
    # blind ставится ДО ветки: под --self-test её тело не выполнялось, и
    # снятие с учёта ниже падало на необъявленном имени (NameError) - то есть
    # самопроверка роняла сторож ровно тем, что должна была проверять.
    blind = False
    if args.self_test:
        problems.append(Problem("self_test",
                                "САМОПРОВЕРКА: синтетическая беда, это не авария",
                                "Самопроверка сторожа здоровья. Это не авария."))
        problems.extend(selftest_queue_failed())
    else:
        for name, fn in (("сироты", lambda: check_orphans(args.kill_orphans)),
                         ("застой", check_stalls),
                         ("висяки вне списка", check_orphan_stalls),
                         ("красные тесты", check_tests_red),
                         ("бэкап", check_backup),
                         ("хук", check_hooks),
                         ("очередь", check_queue),
                         ("провалы очереди", check_queue_failed),
                         ("диск фермы", lambda: check_farm_disk(args.farm_disk_headroom_gb)),
                         ("ферма только для чтения", check_farm_readonly),
                         ("медиадиск фермы", check_farm_media),
                         ("диск карточек", check_cards_disk),
                         ("износ диска", check_disk_wear),
                         ("лента упакована", check_tape_packed),
                         ("паспорт боевых конфигов", check_live_passport),
                         ("пульс отцепленных прогонов", check_detached_pulse),
                         ("канал тревоги", check_alert_channel),
                         ("снимок Альфы", check_alfa_snapshot),
                         ("связь терминалов", check_terminal_link),
                         ("обрывы связи терминалов", check_terminal_drops),
                         ("живость ботов", check_bot_liveness),
                         ("ревью", lambda: check_review_age(args.review_max_days)),
                         ("свежие выводы", check_findings_fresh),
                         ("размеры документов", check_doc_sizes),
                         ("ссылки документов", check_doc_links),
                         ("сироты-отчёты", check_reports_orphans)):
            try:
                found = fn()
            except Exception as exc:                            # noqa: BLE001
                # УПАВШАЯ ПРОВЕРКА - ЭТО БЕДА, А НЕ ТИШИНА. 04.09 проверка
                # «висяки вне списка» упала на сломанной регулярке, сторож
                # записал строку в лог, продолжил и доложил «бед 0» - при этом
                # СНЯВ С УЧЁТА все шесть висяков, которые эта проверка вела,
                # потому что их ключей не оказалось среди найденных. Слепота
                # прошла за выздоровление. Теперь падение само становится
                # проблемой с голосом, а пока сторож слеп хоть на одну
                # проверку, он не объявляет ничего вернувшимся в норму.
                log(f"  проверка «{name}» УПАЛА: {exc}")
                problems.append(Problem(
                    f"check_failed:{name}",
                    f"ПРОВЕРКА «{name}» УПАЛА: {exc} - сторож на неё слеп, это не здоровье",
                    f"Проверка {name} упала, сторож слеп на неё"))
                blind = True
                continue
            log(f"  {name}: {'БЕДА' if found else 'норма'}")
            problems.extend(found)

    state = load_state()
    now = dt.datetime.now().timestamp()
    seen = {p.key for p in problems}

    for key in list(state):
        if key not in seen:
            if blind:
                log(f"  НЕ снимаю с учёта {key}: сторож слеп на часть проверок")
                continue
            log(f"  снято с учёта (вернулось в норму): {key}")
            state.pop(key)

    spoke = 0
    for p in problems:
        log(p.text)
        prev = state.get(p.key, {})
        last = prev.get("last_voice", 0)
        due = (now - last) / 3600 >= args.cooldown_hours
        # Остывание двигает ТОЛЬКО настоящее озвучивание. Первая версия писала
        # текущее время всякий раз, когда тревога «назрела», в том числе под
        # --no-voice - и тогда ключ, задуманный как «тихо проверить», глушил
        # следующие шесть часов настоящих тревог. Поймано мини-прогоном.
        state[p.key] = {"last_voice": last, "since": prev.get("since", now)}
        if not due:
            log(f"  -> молчу, остывание ещё {args.cooldown_hours - (now - last) / 3600:.1f} ч")
        elif args.no_voice:
            log("  -> голос подавлен ключом --no-voice, остывание НЕ тронуто")
        else:
            # T-483: the key goes into the title - assistant's hub dedups on
            # (origin, title), and a title without the key would merge two
            # failed tickets that this sweep deliberately keys apart (T-209).
            res = speak(p.voice, severity=severity_of(p.key),
                        title=f"{p.key}: {p.voice}",
                        context=f"{p.text[:4000]}\n(ключ {p.key}, лог logs/health_sweep.log)")
            spoke += 1
            state[p.key]["last_voice"] = now
            log(f"  -> тревога: {res} ({p.key})")

    save_state(state)
    log(f"итог: бед {len(problems)}, озвучено {spoke}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
