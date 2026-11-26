# -*- coding: utf-8 -*-
"""T-263: лок сборки обязан нести владельца, а ждущий - уметь его спросить.

08.09.2026, инцидент: два лок-файла возрастом двое суток остановили кампанию.
Воркеры спали тактами по две секунды, потому что лок создавался НУЛЕВЫМ - ни pid,
ни отметки времени - и правила протухания в модуле не было. Пролежав тридцать минут,
ждущий уходил считать padded-ленту приватно, в свою память; следующий трайл платил
те же тридцать минут снова, и так навсегда для пары (окно, тег).

Тесты держат ОБЕ стороны решения. Отобрать брошенный лок - половина; НЕ ТРОГАТЬ
живой - вторая, и без неё правка вернула бы давку, ради защиты от которой лок писался.
"""
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.engine import lockpulse                     # noqa: E402


def test_lock_carries_its_owner(tmp_path):
    """Пустой лок - это и есть корень инцидента: спросить некого."""
    lock = str(tmp_path / "a.lock")
    assert lockpulse.take(lock) is True
    assert os.path.getsize(lock) > 0, "лок обязан нести подпись, иначе владельца не спросишь"
    pid, host, beat = lockpulse.owner(lock)
    assert pid == os.getpid() and host and time.time() - beat < 60
    assert lockpulse.take(lock) is False, "второй раз тот же лок не берётся"


def test_live_owner_is_not_robbed(tmp_path):
    """ЖИВОЙ владелец со свежим пульсом неприкосновенен."""
    lock = str(tmp_path / "b.lock")
    lockpulse.take(lock)
    assert lockpulse.abandoned(lock) is False
    slept = []
    got = lockpulse.wait_or_claim(lock, wait_sec=0.05, poll_sec=0.01,
                                  sleep=lambda s: slept.append(s))
    assert got is False, "лок живого владельца отбирать нельзя"
    assert os.path.exists(lock)


def test_dead_owner_is_reclaimed(tmp_path):
    """Владельца нет среди живых - лок отбирается СРАЗУ, без ожидания."""
    lock = str(tmp_path / "c.lock")
    with open(lock, "w", encoding="ascii") as fh:
        fh.write("999999999 %s %.3f" % (lockpulse.platform.node(), time.time()))
    assert lockpulse.abandoned(lock) is True
    assert lockpulse.wait_or_claim(lock, wait_sec=5.0, poll_sec=0.01) is True
    assert lockpulse.owner(lock)[0] == os.getpid()


def test_silent_owner_is_reclaimed_even_when_alive(tmp_path):
    """Владелец жив, но молчит дольше порога - завис, лок отбирается.

    Именно этот случай отличает пульс от проверки живости: процесс может быть
    жив и не работать."""
    lock = str(tmp_path / "d.lock")
    with open(lock, "w", encoding="ascii") as fh:
        fh.write("%d %s %.3f" % (os.getpid(), lockpulse.platform.node(), time.time() - 10_000))
    assert lockpulse.abandoned(lock, stale_sec=120.0) is True
    assert lockpulse.abandoned(lock, stale_sec=100_000.0) is False, "порог обязан работать в обе стороны"


def test_empty_lock_of_the_old_scheme_is_judged_by_age(tmp_path):
    """Локи 06.09 были нулевыми. Без этой ветки они лежали бы вечно."""
    lock = str(tmp_path / "e.lock")
    open(lock, "w").close()
    os.utime(lock, (time.time() - 3600, time.time() - 3600))
    assert lockpulse.owner(lock) is None
    assert lockpulse.abandoned(lock, stale_sec=120.0) is True
    fresh = str(tmp_path / "f.lock")
    open(fresh, "w").close()
    assert lockpulse.abandoned(fresh, stale_sec=120.0) is False


def test_release_never_removes_someone_elses_lock(tmp_path):
    """Владелец, чей лок отобрали, не должен снести лок преемника в своём finally -
    иначе охрана вырождается в совещательную и давка каскадит."""
    lock = str(tmp_path / "g.lock")
    with open(lock, "w", encoding="ascii") as fh:
        fh.write("999999999 %s %.3f" % (lockpulse.platform.node(), time.time()))
    lockpulse.release(lock)
    assert os.path.exists(lock), "чужой лок снимать нельзя"
    os.remove(lock)
    lockpulse.take(lock)
    lockpulse.release(lock)
    assert not os.path.exists(lock), "свой лок снимается"


def test_touch_moves_the_pulse(tmp_path):
    lock = str(tmp_path / "h.lock")
    lockpulse.take(lock)
    with open(lock, "w", encoding="ascii") as fh:
        fh.write("%d %s %.3f" % (os.getpid(), lockpulse.platform.node(), time.time() - 10_000))
    assert lockpulse.abandoned(lock, stale_sec=120.0) is True
    lockpulse.touch(lock)
    assert lockpulse.abandoned(lock, stale_sec=120.0) is False


def test_publish_survives_a_lost_race(tmp_path, monkeypatch):
    """На Windows замена файла, открытого другим процессом, падает с PermissionError.
    Проигрыш гонки - УСПЕХ: содержимое детерминировано, победитель написал то же.
    Раньше исключение улетало наверх и убивало воркер."""
    tmp = tmp_path / "x.tmp"
    dst = tmp_path / "x.npy"
    tmp.write_text("новое", encoding="utf-8")
    dst.write_text("победитель", encoding="utf-8")

    def boom(a, b):
        raise PermissionError("WinError 5")

    monkeypatch.setattr(os, "replace", boom)
    lockpulse.publish(str(tmp), str(dst), sleep=lambda s: None)
    assert dst.read_text(encoding="utf-8") == "победитель", "чужой результат не портим"
    assert not tmp.exists(), "временный файл убирается за собой"


def test_publish_retries_when_destination_is_absent(tmp_path, monkeypatch):
    """Отказ БЕЗ готового результата - не успех: повторяем, а не тихо уходим."""
    tmp = tmp_path / "y.tmp"
    dst = tmp_path / "y.npy"
    tmp.write_text("данные", encoding="utf-8")
    calls = {"n": 0}
    real = os.replace

    def flaky(a, b):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError("WinError 5")
        real(a, b)

    monkeypatch.setattr(os, "replace", flaky)
    lockpulse.publish(str(tmp), str(dst), sleep=lambda s: None)
    assert calls["n"] == 3 and dst.read_text(encoding="utf-8") == "данные"


@pytest.mark.parametrize("bad", ["", "мусор", "12", "нет 1 2 3"])
def test_unreadable_lock_never_raises(tmp_path, bad):
    """Прибор, падающий на мусоре в локе, останавливал бы сборку вернее самого лока."""
    lock = str(tmp_path / "z.lock")
    with open(lock, "w", encoding="utf-8") as fh:
        fh.write(bad)
    assert lockpulse.owner(lock) is None or isinstance(lockpulse.owner(lock), tuple)
    assert lockpulse.abandoned(lock, stale_sec=1e9) in (True, False)
