# -*- coding: utf-8 -*-
"""Ноги перекрываются на одну, а общая одновременность подач не растёт.

ЗАМЕР, КОТОРЫЙ ЭТО ЗАКАЗАЛ (14.09.2026, вопрос оператора «вижу недогруз фермы, это
штатно?»). Ноги считались строго по очереди - решение 08.09, оплаченное памятью: воркеры
одной ноги делят страницы её ленты, а двенадцать лент в кеше фермы это 61 ГБ. Цена
решения не мерилась до сегодня: нога это 56 окон при 25-27 воркерах, то есть 2.2 волны по
300 с, около 11 минут счёта, и сверх них хвост последней волны, прогрев следующей ленты
(5.1 ГБ при 176 МБ/с) и разгон подач (56 окон по 1.5 с = 84 с). Живьём: после закрытия
AUDNZD пул показал 12 активных при 0 в очереди, через пять минут 27 при 29. Около двух
минут пустоты на ногу, 15% времени фермы, на 12 ногах около 25 минут.

ПОЧЕМУ ПЕРЕКРЫТИЕ ИМЕННО НА ОДНУ НОГУ: две ленты в кеше это 10.2 ГБ при 64-135 ГБ
свободных - влезает, двенадцать не влезли бы. ПОЧЕМУ ЧЕРЕЗ СЕМАФОР: без него две ноги
дали бы 2 x parallel подач, то есть 120 сессий ssh на клиенте (1.4 ГБ) и 120 sshd на
ферме - ровно тот шторм, из-за которого 13.09 легла машина оператора.
"""
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import t260_daily_runner as dr                                            # noqa: E402


import pytest                                                            # noqa: E402


@pytest.fixture(autouse=True)
def _keep_slice_cache_env():
    """ПЕРЕМЕННАЯ ОКРУЖЕНИЯ НЕ ВЫТЕКАЕТ ИЗ ЭТОГО ФАЙЛА (15.09).

    t260_daily_runner.run() ставит os.environ["NEVOD_NO_SLICE_CACHE"] = "1" на ВЕСЬ
    процесс и не снимает её. Тесты этого файла зовут dr.main(), после чего переменная
    остаётся выставленной до конца прогона - и tick_cache честно перестаёт писать
    срезы. Пять тестов test_tick_cache и пять test_tick_gc краснели именно так: своим
    файлом проходили, в полном прогоне падали, и причина выглядела ненаходимой.
    Найдено бинарным поиском по набору 15.09 (T-300)."""
    import os as _os
    had = "NEVOD_NO_SLICE_CACHE" in _os.environ
    was = _os.environ.get("NEVOD_NO_SLICE_CACHE")
    try:
        yield
    finally:
        if had:
            _os.environ["NEVOD_NO_SLICE_CACHE"] = was
        else:
            _os.environ.pop("NEVOD_NO_SLICE_CACHE", None)


def test_the_inflight_semaphore_is_one_per_process():
    dr._INFLIGHT[0] = None
    s = dr.inflight(7)
    assert s._initial_value == 7
    assert dr.inflight(99) is s, "семафор обязан ставиться один раз на процесс"
    dr._INFLIGHT[0] = None


def test_overlap_is_exactly_one_leg():
    """Не веером: двенадцать лент в кеше фермы не влезают, две влезают."""
    assert dr.LEG_OVERLAP == 2


def test_the_second_leg_starts_before_the_first_ends(monkeypatch):
    """ГЛАВНОЕ: то, ради чего правка. Иначе ферма пустеет на хвосте каждой ноги."""
    events, lock = [], threading.Lock()

    def fake_run(sym, starts, parallel, rmw, prewarm=True):
        with lock:
            events.append(("start", sym, time.time()))
        time.sleep(0.30)
        with lock:
            events.append(("end", sym, time.time()))
        return 0

    monkeypatch.setattr(dr, "run", fake_run)
    monkeypatch.setattr(dr, "catalog_dir", lambda *a, **k: os.path.join(ROOT, "run_catalog", "T260_DAILY_AUDCAD"))
    import subprocess
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["t260", "--symbols", "AUDCAD,AUDNZD,CADCHF",
                                      "--months", "24", "--limit", "1", "--parallel", "4"])
    dr.breaker_reset()
    dr._INFLIGHT[0] = None
    assert dr.main() == 0

    starts = {s: t for k, s, t in events if k == "start"}
    ends = {s: t for k, s, t in events if k == "end"}
    assert len(starts) == 3, events
    # вторая нога начата ДО конца первой - это и есть перекрытие
    assert starts["AUDNZD"] < ends["AUDCAD"], (starts, ends)
    # а ТРЕТЬЯ - нет: перекрытие ровно на одну, иначе в кеше фермы двенадцать лент
    assert starts["CADCHF"] >= ends["AUDCAD"] - 0.05, (starts, ends)
    dr._INFLIGHT[0] = None


def test_total_inflight_never_exceeds_parallel(monkeypatch):
    """Перекрытие не смеет удваивать число сессий ssh: шторм 13.09 стоил машины."""
    import python_bridge.study as st
    live, peak, lock = [0], [0], threading.Lock()

    def fake_dispatch(*a, **k):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.05)
        with lock:
            live[0] -= 1
        name = list(a[1].keys())[0]
        return {name: {"ok": 1}}, {}

    monkeypatch.setattr(st, "dispatch_configs", fake_dispatch)
    monkeypatch.setattr(st, "study_exit", lambda *a, **k: 0)
    monkeypatch.setattr(dr, "champion_config", lambda sym: ({"a": 1}, "rid1"))
    monkeypatch.setattr(dr, "pending", lambda sym, starts: list(starts))
    monkeypatch.setattr(dr, "flags", lambda: [])
    monkeypatch.setattr(dr, "LAUNCH_STAGGER_SEC", 0.0)
    dr._INFLIGHT[0] = None
    dr.breaker_reset()
    starts = ["2022-06-%02d" % d for d in range(1, 13)]
    # два потока ног разом, каждый со своим пулом на 4 - семафор обязан удержать 4
    out = [None, None]

    def leg(i, sym):
        out[i] = dr.run(sym, starts, parallel=4, remote_max_workers=8, prewarm=False)

    th = [threading.Thread(target=leg, args=(i, s)) for i, s in enumerate(("AUDCAD", "AUDNZD"))]
    for t in th:
        t.start()
    for t in th:
        t.join(60)
    assert out == [0, 0], out
    assert peak[0] <= 4, "одновременных подач %d при пределе 4" % peak[0]
    assert peak[0] >= 2, "семафор не должен превращать подачу в последовательную"
    dr._INFLIGHT[0] = None


def test_the_breaker_still_stops_everything(monkeypatch):
    """Предохранитель важнее перекрытия: отвалившаяся ферма не получает вторую ногу."""
    dr.breaker_reset()
    dr._INFLIGHT[0] = None
    seen = []
    monkeypatch.setattr(dr, "run", lambda sym, *a, **k: seen.append(sym) or 0)
    monkeypatch.setattr(dr, "catalog_dir", lambda *a, **k: os.path.join(ROOT, "run_catalog", "T260_DAILY_AUDCAD"))
    import subprocess
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["t260", "--symbols", "AUDCAD,AUDNZD,CADCHF",
                                      "--months", "24", "--limit", "1", "--parallel", "2"])
    for _ in range(dr.FARM_OUT_LIMIT):
        dr.note_farm_outcome({}, {"d": "remote unavailable"})
    assert dr.farm_is_out()
    assert dr.main() >= 2
    assert seen == [], "при сработавшем предохранителе ни одна нога не начинается"
    dr.breaker_reset()
    dr._INFLIGHT[0] = None
