# -*- coding: utf-8 -*-
"""Бюджет пула спрашивается у МАШИНЫ, а не берётся долей от общей памяти.

ИНЦИДЕНТ 14.09.2026, вечер. Пул держал 24 воркера и отказывал новым по бюджету: доля
MEM_FRACTION 0.64 давала 121 ГБ из 189, занято было 116.8. Машина в ту же секунду
сообщала 83 ГБ ДОСТУПНЫХ сверх занятого: страничный кэш ленты (59 ГБ) вытесняем, и
MemAvailable это уже учитывает, а доля от общей памяти - нет. Константа запрещала то,
что машина разрешала.

ПОЧЕМУ ДОЛЯ ВООБЩЕ ПОЯВИЛАСЬ (10.09): бюджет пула разъехался с потолком группы -
пул считал по 160 ГБ и впускал 28 заданий на слайс, который держит 140; группа
упиралась в memory.high и вместо счёта ползала в реклейме при давлении 84-94%. Долю
опустили до 0.64, чтобы числа совпали. Урок верный, средство грубое: потолок группы
надо СПРАШИВАТЬ, а не приближать константой.

ЧТО ЗАКРЕПЛЕНО ЗДЕСЬ:
  * живая доступная память ПОДНИМАЕТ бюджет выше доли - иначе повторится 14.09;
  * потолок группы остаётся ЖЁСТКИМ сверху - иначе повторится 10.09;
  * без Linux и без замеров поведение ровно прежнее - это не авария;
  * цена слота считается по ПРИВАТНОЙ памяти группы, а не по её заряду: заряд несёт
    страничный кэш, который общий и вытесняемый (14.09: anon 103.7 против current 107.5,
    и сумма RssAnon по 24 воркерам сошлась именно с anon).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote import farm_pool as fp                  # noqa: E402

GB = 1024.0
#: числа инцидента 14.09
TOTAL, AVAIL, COMMITTED = 189 * GB, 83 * GB, 116.8 * GB


class _Job:
    def __init__(self, sym):
        self.window = (sym, "2022-06-01", "2024-06-01")


def _pool(fraction=0.64, shared=0.0, avail_floor=6144.0, tapes=None, flying=()):
    p = fp.FarmPool.__new__(fp.FarmPool)
    p.mem_fraction = fraction
    p.shared_mb = shared
    p.avail_floor_mb = avail_floor
    p.tape_by_symbol = dict(tapes or {})
    p.futures = dict((i, _Job(s)) for i, s in enumerate(flying))
    return p


def test_the_incident_cannot_repeat(monkeypatch):
    """ГЛАВНОЕ: на числах 14.09 бюджет обязан вырасти против доли."""
    monkeypatch.setattr(fp, "slice_ceiling_mb", lambda: 0.0)
    monkeypatch.setattr(fp, "slice_anon_mb", lambda: 0.0)   # берём резерв
    p = _pool(tapes={"AUDCAD": 2970.0}, flying=("AUDCAD",))
    by_fraction = TOTAL * 0.64
    got = p.budget_mb(TOTAL, AVAIL, COMMITTED)
    assert got > by_fraction, (got, by_fraction)
    # занятое плюс доступное минус рабочий набор ленты и пол живой памяти, НО НЕ ВЫШЕ
    # физической памяти минус тот же пол: сумма занятого и доступного может её превысить,
    # когда MemAvailable не успел отразить только что допущенных (найдено тестом T-229)
    want = min(COMMITTED + AVAIL - p.tape_working_set_mb() - 6144.0, TOTAL - 6144.0)
    assert abs(got - want) < 1.0, (got, want)
    # и этого хватает на воркеров сверх нынешних 24 при цене слота 4 454
    assert int(got / 4454.0) >= 33, got / 4454.0


def test_group_ceiling_stays_hard(monkeypatch):
    """УРОК 10.09: бюджет выше потолка группы покупает реклейм, а не счёт."""
    monkeypatch.setattr(fp, "slice_ceiling_mb", lambda: 140 * GB)
    p = _pool()
    got = p.budget_mb(TOTAL, AVAIL, COMMITTED)
    assert got <= 140 * GB - fp.SLICE_HEADROOM_MB + 1.0, got
    # даже когда живая память обещает больше
    assert got < COMMITTED + AVAIL


def test_ceiling_absent_is_not_a_failure(monkeypatch):
    """Нет cgroup (не Linux) - решают доля и живой замер, и это не авария."""
    monkeypatch.setattr(fp, "slice_ceiling_mb", lambda: 0.0)
    p = _pool(tapes={"X": 3000.0}, flying=("X",))
    assert p.budget_mb(TOTAL, AVAIL, COMMITTED) > 0


def test_without_live_numbers_behaviour_is_the_old_one(monkeypatch):
    """Старый вызов с одним аргументом обязан дать старый ответ."""
    monkeypatch.setattr(fp, "slice_ceiling_mb", lambda: 0.0)
    p = _pool(shared=1000.0)
    assert p.budget_mb(TOTAL) == TOTAL * 0.64 - 1000.0
    assert p.budget_mb(float("inf")) == float("inf")


def test_budget_shrinks_when_the_machine_tightens(monkeypatch):
    """ОБРАТНАЯ СВЯЗЬ, А НЕ КОНСТАНТА: упала доступная - упал бюджет.

    Это и есть то, чего не умеет доля: она одинакова и когда машина свободна, и когда
    она забита чужой работой."""
    monkeypatch.setattr(fp, "slice_ceiling_mb", lambda: 0.0)
    monkeypatch.setattr(fp, "slice_anon_mb", lambda: 0.0)
    # ЗАМЕР ЛЕНТЫ ОБЯЗАТЕЛЕН ДЛЯ ЖИВОГО БЮДЖЕТА: пока его нет, прибор осторожничает и
    # держится доли - он не знает, сколько оставить под страничный кэш
    p = _pool(tapes={"X": 3000.0}, flying=("X",))
    wide = p.budget_mb(TOTAL, 60 * GB, COMMITTED)
    tight = p.budget_mb(TOTAL, 20 * GB, COMMITTED)
    assert tight < wide, (tight, wide)
    assert abs((wide - tight) - 40 * GB) < 1.0, (wide, tight)


def test_budget_never_negative(monkeypatch):
    """Забитая машина даёт ноль, а не отрицательное число."""
    monkeypatch.setattr(fp, "slice_ceiling_mb", lambda: 1.0)
    p = _pool()
    assert p.budget_mb(TOTAL, 0.0, 0.0) == 0.0


def test_slot_price_is_private_memory_not_charge(monkeypatch):
    """ЦЕНА СЛОТА ПО ANON: заряд группы несёт страничный кэш, который общий.

    14.09: current 107.5 ГБ против anon 103.7 при 24 воркерах - разница 3.8 ГБ, то есть
    160 МБ на воркера чужой памяти в его цене. При плотной загрузке эта доля растёт."""
    anon, charge, active = 103.7 * GB, 107.5 * GB, 24
    by_anon = fp.kernel_price_mb(anon, active, 0.0)
    by_charge = fp.kernel_price_mb(charge, active, 0.0)
    assert by_anon < by_charge, (by_anon, by_charge)
    assert 4300 <= by_anon <= 4500, by_anon


def test_slice_readers_never_raise():
    """Спрашивать группу можно откуда угодно: на Windows это просто нули."""
    for fn in (fp.slice_ceiling_mb, fp.slice_anon_mb, fp.slice_charge_mb):
        v = fn()
        assert isinstance(v, float) and v >= 0.0, (fn.__name__, v)


def test_anon_falls_back_to_charge(monkeypatch):
    """Если anon не прочитался, цена берётся по заряду - хуже, но не ноль."""
    monkeypatch.setattr(fp, "slice_anon_mb", lambda: 0.0)
    monkeypatch.setattr(fp, "slice_charge_mb", lambda: 100 * GB)
    assert fp.kernel_price_mb(fp.slice_anon_mb() or fp.slice_charge_mb(), 20, 0.0) > 0


def test_working_set_follows_the_flight_not_a_constant(monkeypatch):
    """РАБОЧИЙ НАБОР СЧИТАЕТСЯ ПО ПОЛЁТУ (требование оператора 14.09).

    Длину окна в этом проекте уже зашивали числом, и оно устаревало на следующей же
    кампании: 12 месяцев стали 24, и всё, что от них измерялось, поехало. Поэтому
    объём ленты берётся по СИМВОЛАМ, которые считаются прямо сейчас."""
    tapes = {"AUDCAD": 2970.0, "USDCAD": 2250.0, "GBPCHF": 4300.0}
    # две ноги в полёте: их ленты плюс запас в одну самую крупную
    p = _pool(tapes=tapes, flying=("AUDCAD", "USDCAD"))
    assert p.tape_working_set_mb() == 2970.0 + 2250.0 + 4300.0
    # ДВА ВОРКЕРА НА ОДНОМ СИМВОЛЕ ЧИТАЮТ ОДИН ФАЙЛ - лента не удваивается
    p2 = _pool(tapes=tapes, flying=("AUDCAD", "AUDCAD"))
    assert p2.tape_working_set_mb() == 2970.0 + 4300.0
    # сменилась нога - сменился набор, без единой правки числа
    p3 = _pool(tapes=tapes, flying=("GBPCHF",))
    assert p3.tape_working_set_mb() == 4300.0 + 4300.0
    # замеров ещё нет - прежнее поведение, один общий блок
    p4 = _pool(shared=9000.0)
    assert p4.tape_working_set_mb() == 9000.0


def test_budget_counts_memory_held_not_promised(monkeypatch):
    """Бюджет считается от ФАКТИЧЕСКИ занятого группой, а не от суммы цен.

    14.09: резерв 116.8 ГБ при 103 ГБ приватной памяти. Сложив резерв с доступным, мы
    посчитали бы разницу дважды и раздули бюджет на 14 ГБ из воздуха."""
    monkeypatch.setattr(fp, "slice_ceiling_mb", lambda: 0.0)
    monkeypatch.setattr(fp, "slice_anon_mb", lambda: 103.0 * GB)
    p = _pool(tapes={"AUDCAD": 2970.0}, flying=("AUDCAD",))
    # МАШИНА ПОСВОБОДНЕЕ НАМЕРЕННО: при 83 ГБ доступных сумма занятого и доступного
    # упирается в потолок физической памяти, и сравнение "по факту против по обещанию"
    # меряло бы уже потолок, а не разницу этих двух способов счёта
    narrow = 40 * GB
    by_held = p.budget_mb(TOTAL, narrow, COMMITTED)
    monkeypatch.setattr(fp, "slice_anon_mb", lambda: 0.0)
    by_promise = p.budget_mb(TOTAL, narrow, COMMITTED)
    assert by_held < by_promise, (by_held, by_promise)
    assert abs((by_promise - by_held) - (COMMITTED - 103.0 * GB)) < 1.0
