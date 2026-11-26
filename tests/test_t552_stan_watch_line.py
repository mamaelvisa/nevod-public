# -*- coding: utf-8 -*-
"""T-552: the session briefing says whether the assistant mailbox has a watcher (a `stan_channel.py --watch` process).
Without a watcher a request from assistant lies in the box until somebody looks, so a cold start must be told."""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import session_start as SS  # noqa: E402


def test_watcher_is_seen_in_a_command_line():
    cmds = ["C:/Python310/python.exe -u -X utf8 scripts/stan_channel.py --watch", "python other.py"]
    assert SS.stan_watch_alive(cmds) is True


def test_no_watcher_when_only_other_modes_or_other_scripts_run():
    assert SS.stan_watch_alive([]) is False
    assert SS.stan_watch_alive(["python scripts/stan_channel.py --pending", "python scripts/stan_ask.py --watch"]) is False
    assert SS.stan_watch_alive(["python scripts/t528_stage1_cheap.py --watch --interval 300"]) is False


def test_line_names_the_missing_watcher_and_how_to_arm_it():
    line = SS.stan_channel_line(watch=False)
    assert "СТОРОЖА НЕТ" in line and "scripts/stan_channel.py --watch" in line


def test_line_confirms_an_armed_watcher_and_survives_an_unreadable_process_list():
    assert "сторож --watch взведён" in SS.stan_channel_line(watch=True)
    assert "список процессов не прочитан" in SS.stan_channel_line(watch=None)


def test_line_keeps_the_open_request_count():
    import stan_channel
    real = stan_channel.pending
    try:
        stan_channel.pending = lambda: [object(), object()]
        line = SS.stan_channel_line(watch=True)
    finally:
        stan_channel.pending = real
    assert "БЕЗ ОТВЕТА 2" in line and "--reply ID" in line and "взведён" in line
