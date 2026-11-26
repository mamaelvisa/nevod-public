# -*- coding: utf-8 -*-
"""Пул тормозит по ДАВЛЕНИЮ памяти, а не только по свободным гигабайтам.

ВОПРОС ОПЕРАТОРА 09.09.2026: «почти сто процентов времени работаем на половине
доступной памяти» - потому что резерв бронировался по ПИКУ каждого задания, хотя пики
разнесены во времени. Практика (cgroup v2 + PSI) решает это обратной связью: пускать по
среднему и следить за живым давлением, которое появляется РАНЬШЕ, чем кончается память.

Здесь проверяется сам тормоз: показания /proc/pressure/memory читаются, порог работает в
обе стороны, отсутствие файла ничего не ломает (машина без PSI живёт по прежнему правилу).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote import farm_pool                     # noqa: E402


def _read(tmp_path, text, monkeypatch):
    # файл пишется в ASCII: /proc/pressure тоже ASCII, а кириллица в СОДЕРЖИМОМ
    # ломала бы не прибор, а сам тест (поймано на строке про мусор)
    p = tmp_path / "pressure"
    p.write_text(text, encoding="ascii", errors="replace")
    monkeypatch.setattr(farm_pool, "MEM_PSI_PATH", str(p))
    pool = farm_pool.FarmPool.__new__(farm_pool.FarmPool)
    return pool.mem_pressure()


def test_pressure_is_read_from_the_some_line(tmp_path, monkeypatch):
    txt = ("some avg10=7.25 avg60=3.10 avg300=1.00 total=123\n"
           "full avg10=2.00 avg60=1.00 avg300=0.50 total=45\n")
    assert _read(tmp_path, txt, monkeypatch) == 7.25


def test_quiet_machine_reads_zero(tmp_path, monkeypatch):
    txt = "some avg10=0.00 avg60=0.00 avg300=0.00 total=0\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n"
    assert _read(tmp_path, txt, monkeypatch) == 0.0


def test_missing_file_returns_none_and_does_not_raise(tmp_path, monkeypatch):
    monkeypatch.setattr(farm_pool, "MEM_PSI_PATH", str(tmp_path / "нет-такого"))
    pool = farm_pool.FarmPool.__new__(farm_pool.FarmPool)
    assert pool.mem_pressure() is None


def test_garbage_never_raises(tmp_path, monkeypatch):
    assert _read(tmp_path, "мусор без чисел\n", monkeypatch) is None
    assert _read(tmp_path, "some avg10=не-число\n", monkeypatch) is None


def test_threshold_decides_both_ways():
    """Порог обязан работать в обе стороны: иначе это не тормоз, а стоп-кран."""
    assert 7.25 > farm_pool.MEM_PSI_CEILING
    assert 0.0 <= farm_pool.MEM_PSI_CEILING
    assert 0 < farm_pool.MEM_PSI_CEILING < 50, "порог вне разумного диапазона"
