# -*- coding: utf-8 -*-
"""T-238: дисковый бюджет в допуске пула фермы.

АВАРИЯ, РАДИ КОТОРОЙ ЭТО НАПИСАНО (06.09.2026 21:53, тревога «диск /data
занят 100%»). Тринадцать параллельных четырёхлетних окон профиля robo
пришпилили mmap-сайдкары - по ~3.6 ГБ на окно - и том /data (158 ГБ, из них
118 лента) встал в 100 процентов; четыре руки провалились. Допуск пула
(T-229) считает ПАМЯТЬ и диска не видит вовсе, поэтому он всё это время
говорил «да»: 13 x 3.6 = 47 ГБ при 40 свободных.

ПОЧЕМУ ФЕЙКАМИ. Та же причина, что у T-229 и T-210: воспроизведение - и есть
авария. Заполнить /data фермы на 100 процентов, чтобы проверить, что сервер
этого не делает, значит устроить ту же аварию ещё раз, и ночью под чужими
прогонами. Фейковый том ведёт ту же геометрию за миллисекунды: свободное
место - число, «сайдкары встали» - множество.

ЧИСЛА, КОТОРЫМИ СУДИТСЯ ПРИЁМКА:
  * окно ценой 3.6 ГБ проходит при 100 ГБ свободных и НЕ проходит, когда
    свободного за вычетом запаса 20 ГБ остаётся 1.4 ГБ;
  * ВТОРАЯ нога того же окна не стоит ни байта (сайдкары одни на всех);
  * окно, чьи сайдкары уже стоят, не оплачивается второй раз - иначе одни и
    те же гигабайты резервируются дважды и ферма стоит на здоровом диске;
  * отказ по диску - ПРОПУСК, а не блокировка головы: сайдкары переживают
    задание, и осушение флота не освобождает ни байта.
"""
import json
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge import dispatch                               # noqa: E402
from python_bridge import fleet_policy                           # noqa: E402
from python_bridge.remote import farm_pool                       # noqa: E402
from python_bridge.remote.farm_pool import FarmPool              # noqa: E402
from python_bridge.remote.pool_feed import CampaignChannel       # noqa: E402
from test_dispatch_isolation import _FakeCompleted               # noqa: E402
from test_t229_farm_pool import _PoolFarm, _run_client           # noqa: E402

# T-087: стережёт допуск - прибор, на котором едет загрузка и ЦЕЛОСТЬ фермы.
pytestmark = pytest.mark.guard

PAYLOAD = {"metrics": {"net_profit": 1234.0}, "trades": 7}
#: цена четырёхлетнего окна robo по замеру аварии: 3.6 ГБ сайдкаров
WINDOW_GB = 3.6
WINDOW_MB = WINDOW_GB * 1024.0
CACHE = "/data/tick_cache"


# ---------------------------------------------------------------------------
# фейковый том: свободное место - число, «сайдкары встали» - множество
# ---------------------------------------------------------------------------
class _Volume:
    """/data фермы без /data фермы.

    `land()` - это то, что делает воркер на первом касании окна: три .npy
    ложатся рядом с паркетом, и свободное место падает. Именно из-за этой
    пары (обещание -> факт) леджер обязан уметь СНИМАТЬ обещание, иначе те же
    гигабайты посчитаны дважды.
    """

    def __init__(self, free_gb: float, total_gb: float = 158.0) -> None:
        self.free_mb = free_gb * 1024.0
        self.total_mb = total_gb * 1024.0
        self.present: set = set()
        self.samples = 0

    def sample(self, path):
        self.samples += 1
        return {"free_mb": self.free_mb, "total_mb": self.total_mb, "path": CACHE}

    def probe(self, window, cache_dir):
        return window in self.present

    def land(self, window, gb: float = WINDOW_GB) -> None:
        self.present.add(window)
        self.free_mb -= gb * 1024.0


def _client_writes(pool_dir, ns, jobs, symbol="EURUSD",
                   date_from="2022-01-01", date_to="2026-01-01",
                   disk_mb=WINDOW_MB, mem_mb=3000.0, priority=0):
    """То, что кладёт клиент: карточка сессии с ЦЕНОЙ ОКНА и файлы заданий."""
    d = os.path.join(pool_dir, ns)
    os.makedirs(d, exist_ok=True)
    meta = {"symbol": symbol, "date_from": date_from, "date_to": date_to,
            "worker_flags": ["--cache-dir", CACHE], "python": "py",
            "mem_per_worker_mb": mem_mb, "disk_mb": disk_mb,
            "job_timeout": 60, "priority": priority, "expect_core": "hash",
            "lease_timeout_sec": 0.0}
    with open(os.path.join(d, "NS.meta"), "w", encoding="utf-8") as f:
        json.dump(meta, f)
    for key, cost in jobs:
        with open(os.path.join(d, key + ".json"), "w", encoding="utf-8") as f:
            json.dump({"n": key, "__cost__": cost}, f)
    return d


def _pool(pool_dir, vol, runner, log, clock=None, **kw):
    return FarmPool(pool_dir, ceiling=16,
                    sampler=lambda: {"total_mb": 188 * 1024.0,
                                     "avail_mb": 150 * 1024.0,
                                     "ncpu": 120, "busy_cores": 0.0},
                    runner=runner, log=log, clock=clock,
                    disk_sampler=vol.sample, sidecar_probe=vol.probe,
                    disk_probe_every_sec=0.0, **kw)


def _quick_runner(order):
    def run(pool, ns, job):
        pool.write_result(ns, job, dict(PAYLOAD, ns=ns.name))
        order.append((ns.name, job.name))
        return {"ok": True, "secs": 1.0}
    return run


def _blocking_runner(release):
    """Воркер, который НЕ заканчивается: только так видно, что держит леджер."""
    def run(pool, ns, job):
        release.wait(20.0)
        return {"ok": True, "secs": 0.0}
    return run


def _admitted(lines):
    return [ln.split()[1] for ln in lines if ln.startswith("ДОПУСК: ")]


def _disk_lines(lines):
    return [ln for ln in lines if ln.startswith("ДИСК: окно ")]


# ---------------------------------------------------------------------------
# (a) ДОПУСК И ОТКАЗ ПО МЕСТУ
# ---------------------------------------------------------------------------
def test_a_window_is_admitted_when_the_volume_has_room(tmp_path):
    """Здоровый диск ничего не меняет: 100 ГБ свободных, окно 3.6 - идём."""
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "wf_EURUSD", [("j0", 10.0)])
    vol, lines, order = _Volume(free_gb=100.0), [], []
    pool = _pool(pool_dir, vol, _quick_runner(order), lines.append)
    for _ in range(8):
        pool.cycle()
        time.sleep(0.01)
    assert order == [("wf_EURUSD", "j0.json")], (order, lines)
    assert _disk_lines(lines) == [], lines


def test_a_second_window_waits_when_the_volume_is_short(tmp_path):
    """ГЛАВНАЯ ПРИЁМКА. Свободно 25 ГБ, запас 20 - под сайдкары 5 ГБ.

    Первое окно (3.6) проходит, второму остаётся 1.4 ГБ - и оно ЖДЁТ, а не
    доедает том. Ровно эта арифметика 06.09 не выполнялась: 13 окон по 3.6
    просили 47 ГБ при 40 свободных, и допуск пустил все тринадцать.
    """
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "nsA", [("a0", 100.0)], symbol="EURUSD")
    _client_writes(pool_dir, "nsB", [("b0", 90.0)], symbol="AUDCAD")
    vol, lines = _Volume(free_gb=25.0), []
    release = threading.Event()
    pool = _pool(pool_dir, vol, _blocking_runner(release), lines.append)
    try:
        for _ in range(8):
            pool.cycle()
            time.sleep(0.01)
        assert _admitted(lines) == ["nsA/a0.json"], (lines, pool.live_windows)
        waited = _disk_lines(lines)
        assert len(waited) == 1, lines
        assert "AUDCAD" in waited[0] and "нужно 3.6 ГБ" in waited[0], waited
        assert "свободно 1.4 ГБ" in waited[0], waited
        # и леджер держит РОВНО одно обещание, на 3.6 ГБ
        assert list(pool.live_windows.values()) == [WINDOW_MB], pool.live_windows
        assert pool.heartbeat()["disk_waiting"] == \
            ["AUDCAD 2022-01-01 2026-01-01"], pool.heartbeat()
    finally:
        release.set()


def test_the_reserve_is_never_spent(tmp_path):
    """Запас 20 ГБ - это не «почти пусто», а неприкосновенное.

    Свободно 22 ГБ, окно просит 3.6: без запаса оно бы прошло и оставило том
    в 18 ГБ - ниже DISK_FLOOR_GB, где воркеры уже отказываются стартовать.
    """
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "nsA", [("a0", 1.0)])
    vol, lines = _Volume(free_gb=22.0), []
    pool = _pool(pool_dir, vol, _quick_runner([]), lines.append)
    for _ in range(4):
        pool.cycle()
    assert _admitted(lines) == [], lines
    assert _disk_lines(lines), lines


def test_another_leg_of_a_live_window_costs_no_disk(tmp_path):
    """Сайдкары ОДНИ на окно: вторая и третья нога не стоят ни байта.

    Иначе кампания из 200 испытаний по одному окну «просила» бы 720 ГБ и
    встала бы на первом же задании - лечение оказалось бы хуже болезни.
    """
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "nsA", [("a%d" % i, 10.0 - i) for i in range(3)])
    vol, lines = _Volume(free_gb=25.0), []
    release = threading.Event()
    pool = _pool(pool_dir, vol, _blocking_runner(release), lines.append)
    try:
        for _ in range(8):
            pool.cycle()
            time.sleep(0.01)
        assert len(_admitted(lines)) == 3, lines
        assert len(pool.live_windows) == 1, pool.live_windows
        assert pool.committed_disk_mb() == WINDOW_MB, pool.live_windows
        assert _disk_lines(lines) == [], lines
    finally:
        release.set()


def test_standing_sidecars_are_not_charged_twice(tmp_path):
    """Окно, чьи сайдкары УЖЕ стоят, не оплачивается ещё раз.

    Свободного места за вычетом запаса тут всего 1 ГБ - меньше цены окна.
    Но эти 3.6 ГБ УЖЕ вычтены из свободного места самим фактом того, что
    файлы лежат: посчитать их снова значит зарезервировать одни и те же
    гигабайты дважды и остановить ферму на здоровом диске.
    """
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "nsA", [("a0", 1.0)])
    vol, lines, order = _Volume(free_gb=21.0), [], []
    vol.present.add(("EURUSD", "2022-01-01", "2026-01-01"))
    pool = _pool(pool_dir, vol, _quick_runner(order), lines.append)
    for _ in range(8):
        pool.cycle()
        time.sleep(0.01)
    assert order == [("nsA", "a0.json")], (order, lines)
    assert pool.live_windows == {}, pool.live_windows


# ---------------------------------------------------------------------------
# (b) ОСВОБОЖДЕНИЕ ОБЕЩАНИЯ
# ---------------------------------------------------------------------------
def test_the_promise_is_released_when_the_jobs_finish(tmp_path):
    """Задания окна кончились - обещание снято, очередь пошла.

    Обещание покрывает ОКНО СБОРКИ, а не жизнь задания: если задание умерло
    раньше, чем построило сайдкары, зарезервированные гигабайты никто не
    занял, и держать их - это тот же недогруз, только по диску.
    """
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "nsA", [("a0", 100.0)], symbol="EURUSD")
    _client_writes(pool_dir, "nsB", [("b0", 90.0)], symbol="AUDCAD")
    vol, lines = _Volume(free_gb=25.0), []
    release = threading.Event()
    pool = _pool(pool_dir, vol, _blocking_runner(release), lines.append)
    try:
        for _ in range(6):
            pool.cycle()
            time.sleep(0.01)
        assert _admitted(lines) == ["nsA/a0.json"], lines
    finally:
        release.set()
    for _ in range(20):
        pool.cycle()
        time.sleep(0.02)
        if len(_admitted(lines)) > 1:
            break
    assert _admitted(lines) == ["nsA/a0.json", "nsB/b0.json"], lines
    # обещание перешло от первого окна ко второму, а не сложилось с ним
    assert list(pool.live_windows) == [("AUDCAD", "2022-01-01", "2026-01-01")], \
        pool.live_windows


def test_landed_sidecars_replace_the_promise_instead_of_adding_to_it(tmp_path):
    """Сайдкары легли - обещание снимается, потому что счёт УЖЕ в свободном.

    Тонкое место всего леджера: пока файлов нет, свободное место о них не
    знает и их надо резервировать; как только легли, свободное место упало
    само - и обещание обязано исчезнуть, иначе один и тот же расход считается
    двумя способами сразу.
    """
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "nsA", [("a0", 100.0)])
    vol, lines = _Volume(free_gb=30.0), []
    release = threading.Event()
    pool = _pool(pool_dir, vol, _blocking_runner(release), lines.append)
    try:
        for _ in range(6):
            pool.cycle()
            time.sleep(0.01)
        assert pool.committed_disk_mb() == WINDOW_MB, pool.live_windows
        # воркер построил сайдкары: файлы легли, свободное место упало
        vol.land(("EURUSD", "2022-01-01", "2026-01-01"))
        pool.cycle()
        assert pool.committed_disk_mb() == 0.0, pool.live_windows
        # и суммарно с тома ушло РОВНО одно окно, а не два
        assert vol.free_mb == (30.0 - WINDOW_GB) * 1024.0, vol.free_mb
    finally:
        release.set()


# ---------------------------------------------------------------------------
# (c) ОТКАЗ ПО ДИСКУ - ПРОПУСК, А НЕ БЛОКИРОВКА ГОЛОВЫ
# ---------------------------------------------------------------------------
def test_a_disk_refusal_never_blocks_the_head_of_the_queue(tmp_path):
    """Голова ждёт диска - очередь ОБТЕКАЕТ её, и брони не возникает.

    Асимметрия с памятью, и она принципиальная: память возвращается, когда
    задания заканчиваются, поэтому придержать голову правильно (HEAD_RESERVE).
    Сайдкары ПЕРЕЖИВАЮТ задание - осушение флота не освобождает ни байта, и
    бронь по диску просто остановила бы ферму до прихода человека.
    """
    pool_dir = str(tmp_path / "farm_pool")
    # голова по цене (LPT) - дорогое окно, которому не хватает места
    _client_writes(pool_dir, "nsBig", [("big", 9999.0)], symbol="XAUUSD")
    # а следом - окно, чьи сайдкары уже стоят: диска не просит вовсе
    _client_writes(pool_dir, "nsWarm", [("warm", 1.0)], symbol="EURUSD")
    vol, lines = _Volume(free_gb=21.0), []
    vol.present.add(("EURUSD", "2022-01-01", "2026-01-01"))
    t = [1_000_000.0]
    release = threading.Event()
    pool = _pool(pool_dir, vol, _blocking_runner(release), lines.append,
                 clock=lambda: t[0])
    try:
        pool.cycle()
        t[0] += 300.0            # ВДВОЕ больше HEAD_RESERVE_SEC
        pool.cycle()
        assert _admitted(lines) == ["nsWarm/warm.json"], lines
        assert not any(ln.startswith("БРОНЬ") for ln in lines), lines
        assert not any(ln.startswith("ОЖИДАНИЕ") for ln in lines), lines
        assert _disk_lines(lines), lines
    finally:
        release.set()


def test_the_disk_line_repeats_but_does_not_flood(tmp_path):
    """Окно может ждать часами: строка повторяется раз в минуту, не раз в цикл."""
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "nsA", [("a0", 1.0)])
    vol, lines = _Volume(free_gb=21.0), []
    t = [1_000_000.0]
    pool = _pool(pool_dir, vol, _quick_runner([]), lines.append, clock=lambda: t[0])
    for _ in range(30):
        pool.cycle()
    assert len(_disk_lines(lines)) == 1, lines
    t[0] += farm_pool.DISK_WAIT_LOG_EVERY_SEC + 1.0
    pool.cycle()
    assert len(_disk_lines(lines)) == 2, lines


# ---------------------------------------------------------------------------
# (d) ЧТО СЕРВЕР ЗНАЕТ БЕЗ КЛИЕНТА
# ---------------------------------------------------------------------------
def test_an_undeclared_namespace_is_named_not_assumed_free(tmp_path):
    """Клиент не объявил цену и кэш её не знает - это ГОВОРИТСЯ вслух.

    Молчаливый ноль - это ферма до T-238, где никто не мог назвать, что
    заполняет том. Поведение остаётся прежним (окно не учитывается), но
    журнал называет пространство имён по имени.
    """
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "old_driver", [("j0", 1.0)], disk_mb=0.0)
    vol, lines, order = _Volume(free_gb=21.0), [], []
    pool = _pool(pool_dir, vol, _quick_runner(order), lines.append)
    for _ in range(6):
        pool.cycle()
        time.sleep(0.01)
    assert pool.ns.get("old_driver") is None or \
        pool.ns["old_driver"].disk_mb == 0.0
    assert any("не объявил disk_mb" in ln for ln in lines), lines
    assert order == [("old_driver", "j0.json")], order


def test_the_farm_reprices_a_window_the_client_underdeclared(tmp_path, monkeypatch):
    """Сервер берёт БОЛЬШУЮ из двух цен, а не верит карточке на слово.

    Клиент считает по СВОЕМУ кэшу: там может лежать другое покрывающее окно
    поменьше или не лежать ничего - тогда он объявляет приор неизвестного
    окна, 2.24 ГБ. Занизить диск - это как раз то направление, которым том и
    заполняется, поэтому ферма переспрашивает СВОЙ паркет (по нему сайдкары и
    будут строиться) и берёт больше.
    """
    monkeypatch.setattr(fleet_policy, "covering_parquet",
                        lambda *a, **k: "/data/tick_cache/EURUSD_x.parquet")
    monkeypatch.setattr(fleet_policy, "disk_mb_for", lambda *a, **k: WINDOW_MB)
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "thrifty", [("j0", 1.0)], disk_mb=100.0)
    vol, lines = _Volume(free_gb=100.0), []
    pool = _pool(pool_dir, vol, _quick_runner([]), lines.append)
    pool.scan()
    assert pool.ns["thrifty"].disk_mb == WINDOW_MB, pool.ns["thrifty"].disk_mb
    assert "диск 3.6 ГБ" in [ln for ln in lines if ln.startswith("ПОДКЛЮЧЁН")][0]


def test_a_job_that_moves_the_window_is_priced_as_its_own_window(tmp_path):
    """Задание сменило символ - леджер считает ЕГО окно, а не окно карточки.

    Мультисимвольный контракт (__symbol__/__date_from__/__date_to__) - это как
    раз кампания, которая гонит девять символов через одно пространство имён.
    Считать их одним окном значило бы пришпилить девять комплектов сайдкаров
    по цене одного - буквально авария 06.09, только изнутри одного клиента.
    """
    pool_dir = str(tmp_path / "farm_pool")
    d = _client_writes(pool_dir, "multi", [("a0", 10.0)], symbol="EURUSD")
    with open(os.path.join(d, "a1.json"), "w", encoding="utf-8") as f:
        json.dump({"__cost__": 9.0, "__symbol__": "GBPCHF",
                   "__disk_mb__": WINDOW_MB}, f)
    vol, lines = _Volume(free_gb=25.0), []
    release = threading.Event()
    pool = _pool(pool_dir, vol, _blocking_runner(release), lines.append)
    try:
        for _ in range(8):
            pool.cycle()
            time.sleep(0.01)
        assert _admitted(lines) == ["multi/a0.json"], lines
        assert any("GBPCHF" in ln for ln in _disk_lines(lines)), lines
    finally:
        release.set()


def test_the_heartbeat_and_status_carry_the_disk_ledger(tmp_path, capsys):
    """--status обязан отвечать «почему очередь стоит» без ssh и df."""
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "nsA", [("a0", 100.0)], symbol="EURUSD")
    _client_writes(pool_dir, "nsB", [("b0", 90.0)], symbol="AUDCAD")
    vol, lines = _Volume(free_gb=25.0), []
    release = threading.Event()
    pool = _pool(pool_dir, vol, _blocking_runner(release), lines.append)
    try:
        for _ in range(6):
            pool.cycle()
            time.sleep(0.01)
        rec = pool.heartbeat()
        assert rec["disk_path"] == CACHE, rec
        assert abs(rec["disk_free_mb"] - 25.0 * 1024.0) < 1.0, rec
        assert abs(rec["disk_reserve_mb"] - 20.0 * 1024.0) < 1.0, rec
        assert abs(rec["disk_committed_mb"] - WINDOW_MB) < 1.0, rec
        assert rec["disk_live_windows"] == 1, rec
        assert rec["disk_waiting"] == ["AUDCAD 2022-01-01 2026-01-01"], rec
        rc = farm_pool.main(["--status", "--pool-dir", pool_dir])
        out = capsys.readouterr().out
        assert rc == 0, out
        assert "диск /data/tick_cache" in out, out
        assert "ждут диска 1" in out and "AUDCAD" in out, out
    finally:
        release.set()


# ---------------------------------------------------------------------------
# (e) АРИФМЕТИКА ЦЕНЫ - В ПОЛИТИКЕ, А НЕ В СЕРВЕРЕ
# ---------------------------------------------------------------------------
def test_the_disk_price_is_ticks_times_24_bytes():
    """Цена окна = тики x 24 байта (times + bid + ask по 8 байт на тик).

    Проверка сходится с замером аварии в обе стороны: 3.6 ГБ сайдкаров - это
    окно на 161M тиков, а четырёхлетнее окно FX на 100M тиков (карты 05.09:
    EURGBP 100.1M, USDCAD 100.6M, GBPCHF 115.2M) стоит 2.29 ГБ.
    """
    assert fleet_policy.SIDECAR_BYTES_PER_TICK == 24
    assert abs(fleet_policy.sidecar_mb_for_window(161e6) / 1024.0 - 3.6) < 0.02
    assert abs(fleet_policy.sidecar_mb_for_window(100e6) / 1024.0 - 2.235) < 0.01
    assert fleet_policy.sidecar_mb_for_window(0) == 0.0
    # НЕИЗВЕСТНОЕ окно не может быть дешевле известного, иначе «не объявлять»
    # становится способом пройти мимо бюджета - тот же довод, что у памяти
    assert fleet_policy.sidecar_mb_for_window(None) == \
        fleet_policy.sidecar_mb_for_window(100e6)


def test_the_reserve_lives_in_fleet_policy(tmp_path):
    """Число, у которого есть второй дом, расходится за одну ночь."""
    pool = FarmPool(str(tmp_path / "farm_pool"), ceiling=4,
                    sampler=lambda: {"total_mb": 1.0, "avail_mb": 1.0,
                                     "ncpu": 2, "busy_cores": 0.0},
                    runner=lambda *a: {}, log=lambda m: None)
    assert pool.disk_reserve_mb == fleet_policy.FARM_DISK_RESERVE_GB * 1024.0
    src = open(os.path.join(ROOT, "python_bridge", "remote", "farm_pool.py"),
               encoding="utf-8").read()
    assert "FARM_DISK_RESERVE_GB" in src, "запас обязан ИМПОРТИРОВАТЬСЯ"


def test_the_reserve_is_settable_for_a_live_mini_run(tmp_path, monkeypatch):
    """--disk-reserve-gb: единственный способ проверить леджер НА ЖИВОЙ ферме,
    не заполняя /data. Поднимаем запас так, чтобы бюджет оказался ниже суммы
    двух настоящих окон, и смотрим, как второе ждёт. Сторож его не передаёт -
    у него по-прежнему fleet_policy.FARM_DISK_RESERVE_GB."""
    made = {}

    class _Fake(FarmPool):
        def __init__(self, *a, **kw):
            made.update(kw)

        def serve(self, interval=1.0):
            return 0

    monkeypatch.setattr(farm_pool, "FarmPool", _Fake)
    assert farm_pool.main(["--serve", "--pool-dir", str(tmp_path),
                           "--disk-reserve-gb", "60"]) == 0
    assert made["disk_reserve_mb"] == 60.0 * 1024.0, made
    made.clear()
    assert farm_pool.main(["--serve", "--pool-dir", str(tmp_path)]) == 0
    assert made["disk_reserve_mb"] is None, made


def test_sidecars_present_needs_the_whole_set(tmp_path):
    """Половина комплекта - это не оплаченное окно, а недостроенное.

    Пока лежат times и bid, а ask ещё пишется, место УЖЕ уходит, но окно ещё
    не готово: считать его «стоящим» значило бы снять обещание посреди
    сборки и пустить поверх неё второе окно.
    """
    cache = tmp_path / "tick_cache"
    cache.mkdir()
    base = cache / "EURUSD_2022-01-01_2026-01-01_abc.parquet"
    base.write_bytes(b"x" * 1024)
    args = ("EURUSD", "2022-01-01", "2026-01-01")
    assert fleet_policy.sidecars_present_mb(*args, cache_dir=str(cache)) == 0.0
    for suffix in fleet_policy.SIDECAR_SUFFIXES[:2]:
        (cache / (base.name + suffix)).write_bytes(b"y" * (1024 * 1024))
    assert fleet_policy.sidecars_present_mb(*args, cache_dir=str(cache)) == 0.0
    (cache / (base.name + fleet_policy.SIDECAR_SUFFIXES[2])).write_bytes(
        b"y" * (1024 * 1024))
    assert fleet_policy.sidecars_present_mb(*args, cache_dir=str(cache)) > 2.9


# ---------------------------------------------------------------------------
# (f) КЛИЕНТЫ ОБЪЯВЛЯЮТ ЦЕНУ
# ---------------------------------------------------------------------------
def test_dispatch_declares_the_disk_price_in_its_card(tmp_path, monkeypatch):
    """run_jobs кладёт disk_mb в карточку сессии.

    Без этого сервер знает про окно только то, что успел найти в своём кэше -
    а окно, которого на ферме ещё нет, там как раз и не найдётся: первое
    касание нового окна и есть самый дорогой по диску случай.
    """
    monkeypatch.setattr(dispatch._fleet_policy, "disk_mb_for",
                        lambda *a, **k: 3433.0)
    farm = _PoolFarm(age=1, announce=["[batch] 1 ok j0.json 12.3s\n"])
    scratch = tmp_path / "study_x"
    _run_client(monkeypatch, scratch, farm)
    sess = [d for d in os.listdir(scratch) if (scratch / d).is_dir()][0]
    meta = json.load(open(scratch / sess / "NS.meta", encoding="utf-8"))
    assert meta["disk_mb"] == 3433.0, meta


def test_the_campaign_card_carries_the_disk_price(tmp_path):
    """Кампания оптимизатора - клиент, который гонит сотни испытаний по
    ОДНОМУ окну: объявить его байты надо один раз, и посчитаны они будут
    один раз."""
    seen = {}

    class _Sp:
        DEVNULL = 0
        STDOUT = 0

        def run(self, cmd, **kw):
            text = " ".join(str(c) for c in cmd)
            if "NS.meta.tmp" in text:
                blob = kw.get("input") or b"{}"
                seen["meta"] = json.loads(blob.decode("utf-8"))
            if "NS.meta ]" in text:
                return _FakeCompleted(stdout="ok\n")
            return _FakeCompleted(stdout="")

    ch = CampaignChannel(
        ssh_cmd=["ssh", "worker@farm"], host="worker@farm", repo_path="/home/worker/setka",
        python="python3", campaign_token="tok", symbol="EURUSD",
        date_from="2022-01-01", date_to="2026-01-01", worker_flags=[],
        cache_dir=CACHE, max_workers=12, mem_per_worker_mb=2714.0,
        pool_mem_per_worker_mb=8900.0, job_timeout=3600, lease_timeout=300.0,
        expect_core="hash", disk_mb=WINDOW_MB, sp=_Sp(),
        target=lambda spec, fp, age_probe=None: ("/home/worker/setka/scratch/farm_pool", ""))
    ch.open()
    assert ch.pool_dir, "канал обязан был уйти в пул"
    assert seen["meta"]["disk_mb"] == WINDOW_MB, seen["meta"]


def test_a_real_campaign_puts_the_disk_price_in_its_card(tmp_path, monkeypatch):
    """И это НАСТОЯЩИЙ optimize(), а не канал в вакууме.

    Проводка от кампании до карточки - как раз то место, где правка руками
    молча не доезжает: цена считается в одной ветке диспетчера кампании и
    попадает в карточку через конструктор канала. Тест держит обе.
    """
    from test_campaign_breaker_exit import _GOOD_PAYLOAD
    from test_t229_campaign_pool_client import _PoolFarm as _CampaignFarm
    from test_t229_campaign_pool_client import _run_campaign

    monkeypatch.setattr(fleet_policy, "disk_mb_for", lambda *a, **k: WINDOW_MB)
    ssh = _CampaignFarm(_GOOD_PAYLOAD, age=3)
    run = _run_campaign(tmp_path, monkeypatch, ssh=ssh)
    assert "error" not in run, run.get("error")
    assert ssh.meta is not None, "карточка сессии не уехала на ферму"
    assert ssh.meta["disk_mb"] == WINDOW_MB, ssh.meta
