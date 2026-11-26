# -*- coding: utf-8 -*-
"""T-185: orphaned optuna journal lock - the pair demanded by acceptance.

A DEAD holder's lock is removed at campaign start (with a log line);
a LIVE holder gets a loud refusal instead of optuna's eternal 10 s retry.
Live-holder detection is the OS file lock itself: JournalFileOpenLock
keeps the file OPEN, so os.remove on Windows is refused while the holder
breathes. The refusal path is also tested portably via a forced OSError,
because POSIX happily unlinks open files and the farm must not see a
false green.
"""
import io
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.optimize_supervisor_config_fast import (  # noqa: E402
    _clear_orphan_journal_lock,
)


def _lock_path(d):
    return os.path.join(str(d), "optuna_journal.log.lock")


def test_dead_lock_is_removed(tmp_path, capsys):
    io.open(_lock_path(tmp_path), "w", encoding="utf-8").write("orphan")
    _clear_orphan_journal_lock(str(tmp_path))
    assert not os.path.exists(_lock_path(tmp_path))
    assert "снят осиротевший лок" in capsys.readouterr().out


def test_no_lock_is_a_quiet_noop(tmp_path, capsys):
    _clear_orphan_journal_lock(str(tmp_path))
    assert capsys.readouterr().out == ""


def test_live_lock_refuses_with_words(tmp_path, monkeypatch):
    io.open(_lock_path(tmp_path), "w", encoding="utf-8").write("held")

    def deny(_p):
        raise PermissionError(32, "held by a live process")

    monkeypatch.setattr(os, "remove", deny)
    with pytest.raises(SystemExit) as e:
        _clear_orphan_journal_lock(str(tmp_path))
    msg = str(e.value)
    assert "ЖИВОЙ" in msg and "T-185" in msg, msg


@pytest.mark.skipif(os.name != "nt", reason="реальный файловый замок "
                    "Windows; на POSIX unlink открытого файла проходит")
def test_live_lock_real_windows_hold(tmp_path):
    p = _lock_path(tmp_path)
    f = io.open(p, "w", encoding="utf-8")
    try:
        with pytest.raises(SystemExit):
            _clear_orphan_journal_lock(str(tmp_path))
        assert os.path.exists(p), "живой лок обязан пережить попытку снятия"
    finally:
        f.close()
