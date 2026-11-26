# -*- coding: utf-8 -*-
"""Торговый терминал брокера - не висяк, даже если он в нашем каталоге.

ИНЦИДЕНТ 13.09.2026. Оператор получил тревогу "процесс 11444 висит". Это был
terminal64.exe из C:/MT5Live: 1.6% процессора за семь суток - для терминала норма, он
спит между тиками, а тревога пришла в ВОСКРЕСЕНЬЕ, когда рынок закрыт вовсе.

Механизм ложной тревоги: is_mine засчитывает процесс своим по трём признакам, и третий -
РАБОЧИЙ КАТАЛОГ. Терминал запустили из папки проекта, он унаследовал её и стал "нашим",
после чего его судили нашей меркой простоя. Признак каталога убирать нельзя: он оплачен
инцидентом 31.08, когда сторож насчитал пять осиротевших наблюдателей вместо тридцати
трёх, и тринадцать из пропущенных жгли по 2 900-3 270 секунд процессора каждый.

Цена ложной тревоги тоже не нулевая: сторож, кричащий волком на нормальный терминал,
перестаёт быть услышанным - а ему ещё докладывать о трёх РЕАЛЬНО мёртвых ботах.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import orphan_stalls as o                                      # noqa: E402

TERMINAL = r'"<MT5_LIVE_HOME>\terminal64.exe" /skipupdate:E836042EC5C3EF8EB5D48C04DBFB271B /portable'


def test_terminal_is_allowed_to_idle():
    assert o.is_idle_ok(TERMINAL), "терминал снова считается висяком"


def test_our_worker_is_still_not_allowed_to_idle():
    """Послабление узкое: наш воркер обязан работать, и это не изменилось."""
    assert not o.is_idle_ok("python -m python_bridge.remote.remote_worker cfg.json AUDCAD")
    assert not o.is_idle_ok("python -X utf8 scripts/t260_daily_runner.py --profile cent")


def test_cwd_still_makes_a_foreign_helper_ours():
    """Признак рабочего каталога остаётся: им ловятся осиротевшие наблюдатели логов."""
    assert o.is_mine(r"grep -E ^\[(v6|wf)/ run.log", ROOT), "признак каталога потерян"


def test_idle_terminal_in_our_cwd_produces_no_alarm():
    """Сквозная проверка на снимках: свой по каталогу, ноль прироста CPU - и молчание."""
    base = {"birth": 1.0, "age_min": 10000.0, "cmd": TERMINAL,
            "cwd": ROOT, "orphan": True, "pulse_min": None}
    a = {11444: dict(base, cpu=9456.0)}
    b = {11444: dict(base, cpu=9456.0)}
    bad, dropped, debris = o.suspects(a, b, 8.0)
    assert bad == [], bad
    assert dropped == [] and debris == []
