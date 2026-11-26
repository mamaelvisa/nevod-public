# -*- coding: utf-8 -*-
"""Ждать пропавший тикет вечно нельзя (08.09.2026).

Два драйвера GBPUSD простояли 5 ч 42 мин, опрашивая тикет 20260907_232844, который
утром вынесли из очереди как разобранный провал (scripts/queue_ack_failed.py). Состояние
не появлялось никогда: `_ticket_state` возвращает None и для «ещё не завели», и для
«больше нет», а цикл ждал первого. Сторож фермы всё это время докладывал недогруз -
драйвер жив, очередь пуста.

Здесь проверяется само ПРАВИЛО, а не цикл целиком: тикет, невидимый дольше порога,
считается провалившимся, а тикет, который просто ещё не появился, - нет.
"""
import io
import os
import re
import sys

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "scripts", "walk_forward.py")


def _wait_loop_source() -> str:
    src = io.open(SRC, encoding="utf-8").read()
    i = src.index('if st["phase"] == "campaign":')
    j = src.index('if s != "done":', i)
    return src[i:j]


def test_the_loop_gives_up_on_a_ticket_that_vanished():
    body = _wait_loop_source()
    assert "missing_since" in body, "нет отметки, с какого момента тикет не виден"
    assert re.search(r"missing_since\s*>\s*900|>\s*900", body), "нет порога ожидания"
    assert 'ПРОПАЛ ИЗ ОЧЕРЕДИ' in body, "исчезновение тикета должно быть названо вслух в логе"
    assert 's = "failed"' in body, "пропавший тикет обязан приводить к перезапуску фолда"


def test_a_ticket_that_is_merely_slow_is_not_declared_failed():
    """Порог обязан считаться от ПЕРВОГО невидимого опроса и сбрасываться, как только
    состояние снова видно - иначе медленная приёмка убивала бы живые кампании."""
    body = _wait_loop_source()
    # сброс обязан стоять в ветке «состояние ВИДНО», а не только в объявлении до цикла
    reset = re.search(r"else:\s+missing_since = None", body)
    assert reset, "отметка не сбрасывается, когда тикет снова виден"
    assert body.index("missing_since = missing_since or time.time()") < reset.start()


def test_threshold_is_far_above_the_admission_delay():
    """15 минут - вдесятеро больше задержки приёмки и заведомо меньше кампании."""
    body = _wait_loop_source()
    m = re.search(r"time\.time\(\) - missing_since > (\d+)", body)
    assert m, "порог не найден"
    assert 600 <= int(m.group(1)) <= 3600, m.group(1)


def test_the_incident_is_named_in_the_code():
    """Правило без своей истории через месяц выглядит произволом."""
    body = _wait_loop_source()
    assert "08.09" in body and "GBPUSD" in body


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
