# -*- coding: utf-8 -*-
"""The briefing reminds a resumed or restarted duty session that its wake-ups (CronCreate) died with the old session: the one-shot of the window of Saturday 10.10 (NIGHT_QUEUE Q31) would
otherwise never fire, silently. The lines are pure in `now`, silent after the standing cron's own end."""
from __future__ import annotations

import datetime as dt
import os
import sys

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import session_start as SS  # noqa: E402


def test_before_the_window_the_reminder_names_the_hours_the_cron_loss_and_how_to_recreate():
    text = "\n".join(SS.window_reminder_lines(dt.datetime(2026, 10, 7, 3, 0)))
    assert "до окна 70 ч" in text, text
    assert "CronList" in text and "'25 1 10 10 *'" in text and "Q31" in text and "The standing wake-up prompt" in text and "The window wake-up prompt" in text, text
    assert "ТОЛЬКО в сессии" in text


def test_during_the_window_the_reminder_says_the_window_is_on_or_over_and_still_warns_about_the_cron():
    text = "\n".join(SS.window_reminder_lines(dt.datetime(2026, 10, 10, 1, 40)))
    assert "окно ИДЁТ или прошло" in text and "CronList" in text, text


def test_after_the_window_only_the_standing_cron_is_named():
    lines = SS.window_reminder_lines(dt.datetime(2026, 10, 10, 6, 0))
    assert len(lines) == 1 and "истекает около 14.10" in lines[0] and "Q31" not in lines[0] and "CronList" not in lines[0], lines


def test_silent_after_the_standing_crons_end():
    assert SS.window_reminder_lines(dt.datetime(2026, 10, 14, 6, 0)) == []
    assert SS.window_reminder_lines(dt.datetime(2026, 11, 1, 12, 0)) == []


def test_the_section_prints_nothing_when_there_is_nothing_to_say(monkeypatch, capsys):
    class Later(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 1, 12, 0)

    monkeypatch.setattr(SS.dt, "datetime", Later)
    SS.section_window_reminder()
    assert capsys.readouterr().out == ""
