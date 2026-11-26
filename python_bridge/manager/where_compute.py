# -*- coding: utf-8 -*-
"""Куда уходит СЧЁТ тикета - и занята ли ферма прямо сейчас (T-098).

ЗАЧЕМ. Поле `machines` тикета говорит, где разрешено жить ДРАЙВЕРУ, и ничего
не говорит о том, куда уходят испытания. Кампания с `machines: ['local']` и
`"remote": true` в аргументах - гибридная: драйвер и часть воркеров тут,
остальное на FARMNODE.

ЦЕНА НАЗВАНА И ОНА НЕ ГИПОТЕТИЧЕСКАЯ (16.08). Сессия решала, можно ли
обесточить FARMNODE под замену видеокарты, прочла `machines` у обоих живых
тикетов и вывела «оба прогона локальные». В ту же минуту на FARMNODE шёл
batch_runner с тремя remote_worker. Обесточивание убило бы испытания в полёте,
а за отказом фермы стоит живая мина T-018 - тикеты падают на отказе и не
возвращаются в очередь. Спасло только то, что сессия не поверила пометке.

ДВА ВОПРОСА, И ОНИ РАЗНЫЕ:
  * НАМЕРЕНИЕ - собирается ли тикет считать на ферме. Видно из его аргументов,
    отвечает `targets()`. Дёшево, работает и для очереди, и для paused.
  * ФАКТ - шла ли работа на ферму на самом деле. Видно из лога тикета: каждое
    испытание подписано `[mem-calibration] ... where=local|remote`. Отвечает
    `farm_evidence()`. Это то, ради чего не надо ходить по ssh.

Намерение без факта - обычное дело у только что поставленного тикета. ФАКТ БЕЗ
НАМЕРЕНИЯ - аномалия, и о ней надо сказать: значит счёт ушёл туда, куда по
аргументам не собирался.
"""
from __future__ import annotations

import glob
import os
import re
import time

REMOTE_ARG_KEYS = ("remote", "remote_host", "remote_repo_path",
                   "remote_max_workers", "remote_python")
# T-171: the BARE `--remote` was missing, so a cmd ticket like
# `t169_mts_ladder.py --remote --workers 2` was labelled "локально" while its
# trials ran on the farm - exactly the T-098 class that nearly powered the
# FARMNODE down under live workers. Матч по ТОКЕНУ, не подстроке: `--no-remote`
# и `--remote-off` обязаны остаться локальными, а `--remote=1` / `--remote-host`
# - фермерскими. Перепись драйверов 02.09: альтернативных имён флага фермы
# (--farm/--farmnode) НЕТ, весь класс sweep-драйверов несёт голый --remote,
# optimize_supervisor - --remote-host; оба теперь ловятся.
REMOTE_CLI_FLAGS = ("--remote", "--remote-host", "--remote-repo-path",
                    "--remote-max-workers", "--remote-python")
WHERE_RE = re.compile(r"\bwhere=(local|remote)\b")


def _argv_wants_remote(argv) -> bool:
    """True если argv несёт фермерский флаг КАК ТОКЕН (не подстрокой).

    Токен `--remote-off` и `--no-remote` не равны ни одному фермерскому
    флагу и остаются локальными; форма `--remote=1` разбирается по '='."""
    if not isinstance(argv, list):
        return False
    for tok in argv:
        head = str(tok).split("=", 1)[0]
        if head in REMOTE_CLI_FLAGS:
            return True
    return False


def targets(ticket) -> list[str]:
    """Куда тикет СОБИРАЕТСЯ считать: ['локально'] или ['локально', 'ферма'].

    Читает аргументы, а не `machines`. Для типизированных тикетов - ключи
    remote*; для универсального `cmd` - флаги в готовом argv, потому что там
    никаких ключей нет и судить больше не по чему.
    """
    args = getattr(ticket, "args", None) or {}
    out = ["локально"]
    remote = False
    for k in REMOTE_ARG_KEYS:
        v = args.get(k)
        if v not in (None, False, "", 0):
            remote = True
    if _argv_wants_remote(args.get("argv") or []):
        remote = True
    if remote:
        out.append("ферма")
    return out


def label(ticket) -> str:
    """Короткая подпись для колонки: 'локально' или 'локально+ферма'."""
    return "+".join(targets(ticket))


def farm_evidence(queue_dir: str, max_age_s: float = 3600.0,
                  now: float | None = None) -> list[dict]:
    """Что ФАКТИЧЕСКИ считалось на ферме за последние max_age_s.

    Улика - строки `[mem-calibration] ... where=remote` в логах тикетов; они
    пишутся сами с 15.08 (T-050). Свежесть берётся по mtime лога: читать весь
    хвост ради времени каждой строки дороже, чем стоит ответ, и вопрос всё
    равно грубый - «занята ли ферма ПРЯМО СЕЙЧАС».
    """
    now = time.time() if now is None else now
    out = []
    for p in sorted(glob.glob(os.path.join(queue_dir, "*.log"))):
        try:
            st = os.stat(p)
        except OSError:
            continue
        age = now - st.st_mtime
        if age > max_age_s:
            continue
        remote = local = 0
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    m = WHERE_RE.search(line)
                    if m:
                        if m.group(1) == "remote":
                            remote += 1
                        else:
                            local += 1
        except OSError:
            continue
        if remote or local:
            out.append({"ticket": os.path.splitext(os.path.basename(p))[0],
                        "remote": remote, "local": local, "age_s": age})
    return out


def render_farm(evidence: list, max_age_s: float = 3600.0) -> str:
    lines = []
    busy = [e for e in evidence if e["remote"]]
    if not evidence:
        lines.append("за последний час ни один тикет не писал строк "
                     "[mem-calibration] - о ферме сказать НЕЧЕГО")
        lines.append("Это НЕ значит «ферма свободна»: улику пишут только "
                     "кампании. Прямой ответ - scripts/farm_check.py или ssh.")
        return "\n".join(lines)
    for e in sorted(evidence, key=lambda x: x["age_s"]):
        mark = "ФЕРМА ЗАНЯТА" if e["remote"] else "только локально"
        lines.append(f"  {e['ticket']}  {mark}: испытаний remote {e['remote']}, "
                     f"local {e['local']}, лог писан {e['age_s'] / 60:.0f} мин назад")
    if not busy:
        lines.append("на ферму за этот час не ушло ни одного испытания")
    return "\n".join(lines)
