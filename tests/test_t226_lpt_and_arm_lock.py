# -*- coding: utf-8 -*-
"""T-226: хвост пачки на одном ядре - подача по цене и замок плеча.

ДВА ДЕФЕКТА, оба замерены оператором 05.09.2026 («всего одно ядро загружено -
почему не дробить последние задания на свободные ядра?»).

  1. ПОРЯДОК ПОДАЧИ. Одну ногу (конфиг x окно) дробить нельзя: симуляция
     последовательна по тикам. Но хвост берётся не из неделимости, а из
     ПОРЯДКА: диспетчер наполнял общую очередь в порядке словаря заданий, и
     18-месячная IS-нога оказывалась последней - она стартовала, когда ферма
     уже пуста, и держала кампанию одна. Замер: последняя кампания плеча
     mts14400 - три ноги по 60+ минут на трёх ядрах при 120 свободных, хвост
     около 40 минут. Лекарство - LPT (longest processing time first): цена
     задания приходит от вызывающего, очередь наполняется по её убыванию.
  2. ОБЩИЙ runs.json. Следующее плечо не могло стартовать поверх дожигания
     предыдущего: оба писателя держали свой снимок списка строк и писали его
     целиком, так что чей json.dump лёг последним, того и файл.

ПОЧЕМУ ФЕЙКИ, А НЕ ПРОГОН. Оба дефекта видны только на ферме, а проверка
«два плеча разом» на настоящей ферме и ЕСТЬ авария, которую тест описывает.
Фейковая ферма из tests/test_dispatch_isolation.py даёт ту же геометрию за
секунды: порядок подачи читается из argv, а замок - из настоящего каталога.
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

from python_bridge import dispatch                                # noqa: E402
from python_bridge.dispatch import RemoteSpec, run_jobs           # noqa: E402
from test_dispatch_isolation import (WORKER_MODULES,              # noqa: E402
                                     _FakeFarm)

# T-087: стережёт диспетчер и файл кампании - приборы, на которых едет ночь.
pytestmark = pytest.mark.guard


# ---------------------------------------------------------------------------
# п.1 - подача по цене (LPT)
# ---------------------------------------------------------------------------
class _OrderFarm(_FakeFarm):
    """Фейковая ферма, которая ЗАПОМИНАЕТ ПОРЯДОК.

    Родитель хранит команды строкой, а пути в этом дереве содержат пробелы и
    двоеточие диска - разбирать их обратно значит проверять свой же сплиттер.
    Здесь запоминается argv как есть: местные запуски по модулю воркера,
    фермерская подача - по адресату scp (у подачи он удалённый, у забора
    результатов локальный).
    """

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.local_keys: list[str] = []
        self.fed_keys: list[str] = []

    def run(self, cmd, **kw):
        argv = [str(c) for c in cmd]
        if any(m in argv for m in WORKER_MODULES):
            for a in argv:
                if a.endswith(".json"):
                    self.local_keys.append(os.path.basename(a)[:-5])
                    break
        elif argv and argv[0] == "scp" and argv[-1].startswith("worker@farm:"):
            self.fed_keys.extend(os.path.basename(a)[:-5] for a in argv[1:-1]
                                 if a.endswith(".json"))
        return super().run(cmd, **kw)


def _fakes(monkeypatch, farm):
    monkeypatch.setattr(dispatch, "subprocess", farm)
    monkeypatch.setattr(dispatch, "_live_terminal_running", lambda: True)
    from python_bridge import provenance
    monkeypatch.setattr(provenance, "core_sha256", lambda: "core-test-hash")


#: словарь СПЕЦИАЛЬНО в «плохом» порядке: самое дорогое задание последнее -
#: ровно то, что делает драйвер, собирающий задания по фолдам и плечам
JOBS = {"cheap": {"c": 1.0}, "mid": {"c": 5.0}, "dear": {"c": 9.0}}


def _cost(_key, job):
    return job["c"]


def _local_order(monkeypatch, tmp_path, job_cost):
    farm = _OrderFarm()
    _fakes(monkeypatch, farm)
    results, failures = run_jobs(
        jobs=JOBS, symbol="EURGBP", date_from="2025-01-01", date_to="2025-06-01",
        worker_flags=[], scratch=str(tmp_path), local_workers=1, remote=None,
        job_timeout=60, progress=False, job_cost=job_cost)
    assert not failures and len(results) == 3, (results, failures)
    return farm.local_keys


def test_without_a_cost_estimator_the_order_is_todays_order(tmp_path, monkeypatch):
    """Умолчание обязано остаться байт в байт сегодняшним.

    Тихая смена порядка у всех вызывающих стоила бы больше, чем починенный
    хвост: LPT - осознанный шаг одного драйвера, а не новая политика.
    """
    assert _local_order(monkeypatch, tmp_path, None) == ["cheap", "mid", "dear"]


def test_a_cost_estimator_feeds_the_dearest_first(tmp_path, monkeypatch):
    """Один слот - значит порядок запуска виден целиком и без гонки."""
    assert _local_order(monkeypatch, tmp_path, _cost) == ["dear", "mid", "cheap"]


def test_equal_costs_keep_the_dictionary_order(tmp_path, monkeypatch):
    """Задания одного окна (dispatch_configs) стоят одинаково.

    Сортировка обязана быть УСТОЙЧИВОЙ, иначе кампания с равными ценами
    получала бы новый порядок на каждом запуске - невоспроизводимость там,
    где менять было нечего.
    """
    assert _local_order(monkeypatch, tmp_path, lambda k, j: 7.0) \
        == ["cheap", "mid", "dear"]


def test_a_broken_estimator_is_loud_and_not_fatal(tmp_path, monkeypatch, capsys):
    """Оценщик - код вызывающего; его поломка не должна ронять кампанию,
    но и молчать о ней нельзя: молча она читается как «LPT работает»."""
    def boom(key, _job):
        if key == "mid":
            raise ValueError("оценщик сломан")
        return {"cheap": 1.0, "dear": 9.0}[key]

    order = _local_order(monkeypatch, tmp_path, boom)
    assert order == ["dear", "cheap", "mid"], order   # цена 0 уходит в конец
    assert "оценка цены задания mid упала" in capsys.readouterr().out


def test_the_farm_is_fed_dearest_first(tmp_path, monkeypatch, capsys):
    """ТА САМАЯ ветка: подача на ферму, а не местный слот.

    local_workers=0 - и потому, что это штатный режим ночных кампаний
    (правило «пока живы боевые терминалы»), и потому, что без местных слотов
    порядок подачи не с чем спутать.
    """
    farm = _OrderFarm(announce=[f"[batch] 1 ok {k}.json 12.3s\n" for k in
                                ("dear", "mid", "cheap")])
    _fakes(monkeypatch, farm)
    results, failures = run_jobs(
        jobs=JOBS, symbol="EURGBP", date_from="2025-01-01", date_to="2025-06-01",
        worker_flags=[], scratch=str(tmp_path), local_workers=0,
        remote=RemoteSpec(host="worker@farm", repo_path="/home/worker/setka",
                          max_workers=6),
        job_timeout=60, progress=False, job_cost=_cost)
    assert not failures and len(results) == 3, (results, failures)
    assert farm.fed_keys == ["dear", "mid", "cheap"], farm.fed_keys
    assert farm.local_keys == [], farm.local_keys
    out = capsys.readouterr().out
    assert "подача по цене: первые 3 задания dear, mid, cheap" in out
    assert "последнее cheap" in out


def test_the_reorder_line_is_silent_when_nothing_moved(tmp_path, monkeypatch, capsys):
    """Строка о перестановке печатается ТОЛЬКО когда перестановка была -
    иначе она перестаёт быть уликой и становится шумом."""
    _local_order(monkeypatch, tmp_path, lambda k, j: 7.0)
    assert "подача по цене" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# п.1 - оценщик t136: IS вперёд OOS, длинные вперёд коротких
# ---------------------------------------------------------------------------
def _wf():
    import t136_wf_exit_family as wf
    return wf


def test_t136_cost_puts_is_legs_before_oos():
    wf = _wf()
    jobs = {                                    # порядок словаря - «плохой»
        "fold3__mts14400__oos": {"__date_from__": "2024-07-01",
                                 "__date_to__": "2025-01-01"},
        "fold9__mts14400__is": {"__date_from__": "2024-01-01",
                                "__date_to__": "2024-07-01"},
        "fold3__mts14400__is": {"__date_from__": "2023-01-01",
                                "__date_to__": "2024-07-01"},
        "fold9__mts14400__oos": {"__date_from__": "2025-01-01",
                                 "__date_to__": "2025-04-01"},
    }
    order = sorted(jobs, key=lambda k: -wf.job_cost(k, jobs[k]))
    assert order == ["fold3__mts14400__is",     # 18 месяцев IS - первой
                     "fold9__mts14400__is",     # 6 месяцев IS - второй
                     "fold3__mts14400__oos",    # 6 месяцев OOS
                     "fold9__mts14400__oos"], order
    # ЛЮБАЯ IS дороже ЛЮБОЙ OOS, даже когда OOS длиннее по календарю
    assert wf.job_cost("f__a__is", {"__date_from__": "2025-01-01",
                                    "__date_to__": "2025-01-08"}) \
        > wf.job_cost("f__a__oos", {"__date_from__": "2020-01-01",
                                    "__date_to__": "2026-01-01"})


def test_t136_cost_is_wired_into_its_dispatch_call():
    """Оценщик без вызывающего равен отсутствию оценщика (CLAUDE.md)."""
    src = open(os.path.join(ROOT, "scripts", "t136_wf_exit_family.py"),
               encoding="utf-8").read()
    assert "job_cost=job_cost" in src, "run_jobs зовётся без цены задания"


# ---------------------------------------------------------------------------
# п.2 - замок плеча над runs.json
# ---------------------------------------------------------------------------
def _row(fold, arm, leg="is", **kw):
    return {"fold": fold, "arm": arm, "leg": leg, "error": None, **kw}


def test_two_arms_writing_at_once_lose_no_rows(tmp_path):
    """ГЛАВНАЯ приёмка п.2: два плеча пишут один файл кампании.

    До замка каждый писал свой снимок целиком, поэтому строки того, кто
    записал раньше, исчезали. Здесь оба плеча пишут по 40 строк вперемешку;
    в файле обязаны оказаться все 80 и оба плеча.
    """
    wf = _wf()
    state = str(tmp_path / "runs.json")
    n = 40
    errors: list = []

    def writer(arm):
        try:
            for i in range(n):
                wf.persist(state, [_row(f"fold{i}", arm, recf=float(i))])
        except Exception as e:                          # noqa: BLE001
            errors.append(repr(e))

    ts = [threading.Thread(target=writer, args=(a,))
          for a in ("base_il", "mts14400")]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errors, errors

    rows = json.load(open(state, encoding="utf-8"))
    keys = {(r["fold"], r["arm"], r["leg"]) for r in rows}
    assert len(rows) == 2 * n, f"строк {len(rows)}, ждали {2 * n}"
    assert len(keys) == 2 * n, "дубликаты ключей - слияние идёт не по ключу"
    for arm in ("base_il", "mts14400"):
        assert sum(1 for r in rows if r["arm"] == arm) == n, arm
    assert not os.path.exists(wf.lock_path(state)), "замок остался висеть"


def test_lock_survives_a_windows_access_denied_storm(tmp_path):
    """НАСТОЯЩАЯ ГОНКА, найденная 11.09 по T-267, а не нестабильность теста.

    На Windows mkdir, попавший ровно в чужой rmdir, отвечает не FileExistsError,
    а PermissionError (WinError 5): каталог ещё существует, но помечен на удаление.
    Раньше это исключение улетало наружу и убивало плечо кампании вместо ожидания.
    Напор шести потоков давал 8 таких отказов на 2 400 захватов - один на триста,
    ровно та частота, с которой страж просил второй шанс.

    Тест намеренно НЕ меряет время: он давит на замок и требует НОЛЬ исключений.
    """
    state = str(tmp_path / "runs.json")
    errors: list = []
    seen: list = []

    def worker():
        for _ in range(150):
            try:
                with _wf().arm_lock(state):
                    seen.append(1)
            except Exception as e:                      # noqa: BLE001
                errors.append(repr(e))

    ts = [threading.Thread(target=worker) for _ in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errors, errors[:3]
    assert len(seen) == 6 * 150, len(seen)
    assert not os.path.exists(_wf().lock_path(state)), "замок остался висеть"


def test_a_stale_lock_is_reclaimed(tmp_path, capsys):
    """Упавший писатель не имеет права остановить кампанию навсегда.

    Каталог-замок переживает смерть процесса, поэтому единственный признак
    трупа - ВОЗРАСТ. Порог 300 с при записи в миллисекунды.
    """
    wf = _wf()
    state = str(tmp_path / "runs.json")
    lock = wf.lock_path(state)
    os.mkdir(lock)
    old = time.time() - 10 * wf.LOCK_STALE_SEC
    os.utime(lock, (old, old))

    rows = wf.persist(state, [_row("fold0", "cm2")])
    assert [r["arm"] for r in rows] == ["cm2"], rows
    assert not os.path.exists(lock), "протухший замок не снят"
    assert "старше" in capsys.readouterr().out, "снятие замка должно быть громким"


def test_a_live_lock_actually_blocks(tmp_path):
    """Обратная половина: пока замок НЕ протух, он держит.

    Без этой проверки «замок» мог бы оказаться каталогом, который снимают
    всегда, и тест выше был бы зелёным при полном отсутствии взаимного
    исключения.
    """
    wf = _wf()
    state = str(tmp_path / "runs.json")
    os.mkdir(wf.lock_path(state))
    with pytest.raises(TimeoutError):
        with wf.arm_lock(state, stale_sec=1e9, wait_sec=0.2):
            pass


def test_a_failure_row_never_erases_a_finished_leg(tmp_path):
    """Оплаченная машинная работа сильнее строки об ошибке.

    Повторный заход по сорванному каналу пишет ошибку на тот же ключ; если
    бы она вытесняла досчитанную ногу, кампания теряла бы фолд целиком.
    """
    wf = _wf()
    state = str(tmp_path / "runs.json")
    wf.persist(state, [_row("fold0", "cm2", recf=1.5)])
    rows = wf.persist(state, [dict(_row("fold0", "cm2"), error="канал умер",
                                   recf=None)])
    assert len(rows) == 1 and rows[0]["error"] is None, rows
    assert rows[0]["recf"] == 1.5, rows
    # ...а наоборот - можно: досчитанная нога вытесняет прежнюю ошибку
    rows = wf.persist(state, [_row("fold1", "cm2", error="боль")])
    rows = wf.persist(state, [_row("fold1", "cm2", recf=2.5)])
    got = [r for r in rows if r["fold"] == "fold1"]
    assert len(got) == 1 and got[0]["error"] is None and got[0]["recf"] == 2.5, got


def test_the_writer_is_the_only_way_the_driver_writes(tmp_path):
    """Замок мимо вызывающего - это отсутствие замка.

    Обе ветки драйвера (местный пул и ферма) обязаны идти через persist, а
    не через собственный json.dump - иначе один путь защищён, а второй нет.
    """
    src = open(os.path.join(ROOT, "scripts", "t136_wf_exit_family.py"),
               encoding="utf-8").read()
    body = src.split("def run_local(", 1)[1].split("# ------", 1)[0]
    assert "json.dump" not in body, "драйвер пишет runs.json мимо замка"
    assert body.count("persist(state_path, [") >= 3, body.count("persist(")
