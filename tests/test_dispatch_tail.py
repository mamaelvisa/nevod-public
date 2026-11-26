# -*- coding: utf-8 -*-
"""T-044: местный слот уступает общую очередь ферме, пока у той есть место.

ЗАЧЕМ. Обе стороны тянут из одной очереди, и это правильно. Но местный
воркер на тиковом символе медленнее фермерского (у этой машины потолок -
диск), поэтому взятые им задания финишируют ПОСЛЕДНИМИ и держат всю
кампанию, пока ферма простаивает. Замер fold2 золота 21.08: на 29.8-й
минуте все 250 карточек написаны, ферма посчитала 224 из 250 и опустела до
одного воркера, а остаток доедали ДВА местных. Втрое больше слотов дали не
втрое, а 1.76x.

ПОЧЕМУ ТЕСТ НА ФУНКЦИЮ, А НЕ НА КАМПАНИЮ. Политика вынесена из замыкания
именно для этого: проверить её кампанией стоит часы, а предохранители в ней
такие, что ошибка в любом означает СТОЙЛО - кампания не замедлится, а
встанет. Такое нельзя оставлять на "проверим на живом прогоне".
"""
import pytest

from python_bridge.dispatch import yield_shared_queue_to_farm as yield_to_farm

# T-087: стережёт правило, от которого зависит время каждой кампании.
pytestmark = pytest.mark.guard


def test_yields_while_the_farm_has_room():
    """Обычный случай: ферма жива и не насыщена - очередь её."""
    assert yield_to_farm(remote_alive=True, remote_free=5, waited_s=0.0)
    assert yield_to_farm(remote_alive=True, remote_free=1, waited_s=0.0)


def test_saturated_farm_gives_the_queue_back():
    """У фермы нет места - местный слот берёт САМ.

    Иначе уступка стоила бы не хвоста, а всей кампании: местные слоты
    простаивали бы всё время, пока конвейер фермы полон.
    """
    assert not yield_to_farm(remote_alive=True, remote_free=0, waited_s=0.0)
    assert not yield_to_farm(remote_alive=True, remote_free=-3, waited_s=0.0)


def test_dead_or_absent_farm_gives_the_queue_back_at_once():
    """Канал упал или фермы нет вовсе - уступать некому."""
    assert not yield_to_farm(remote_alive=False, remote_free=99, waited_s=0.0)


def test_a_silent_farm_does_not_become_a_stall():
    """Главный предохранитель: ферма жива, место есть, но она молчит.

    Достаточно, чтобы кормящий поток завис на scp (а он это умеет - там
    таймаут 300 с), и без ограничения по времени местные слоты ждали бы
    вечно. После yield_max_s задание берётся всё равно.
    """
    assert yield_to_farm(True, 5, waited_s=29.9, yield_max_s=30.0)
    assert not yield_to_farm(True, 5, waited_s=30.0, yield_max_s=30.0)
    assert not yield_to_farm(True, 5, waited_s=31.0, yield_max_s=30.0)


def test_the_rule_is_wired_into_the_local_slot():
    """Правило без вызывающего равно отсутствию правила.

    Проверка дословная по исходнику: замыкание _take_shared обязано звать
    именно эту функцию, а не хранить свою копию условия. Копия правила -
    ровно то, чем этот проект уже платил (T-119, шесть читателей payload).
    """
    import inspect

    from python_bridge import dispatch

    src = inspect.getsource(dispatch.run_jobs)
    assert "yield_shared_queue_to_farm(" in src, (
        "_take_shared перестал звать политику - правило разошлось копией")
    assert 'remote_room["alive"] = False' in src, (
        "снятие флага на закрытии канала пропало: местные слоты будут ждать "
        "ферму, которой уже нет")


#: Второй диспетчер, и настоящий для кампаний. Мини-прогон 21.08 показал, что
#: optimize_supervisor_config_fast НЕ ходит через dispatch.run_jobs: правка,
#: сделанная только там, не сработала бы ни разу, и это выяснилось за 72
#: секунды вместо трёхчасовой кампании.
def test_endgame_rule_holds_the_local_slot_only_at_the_end():
    from python_bridge.optimize_supervisor_config_fast import (
        farm_can_absorb_the_rest as absorb)

    # ЭНДШПИЛЬ: остатка меньше, чем свободного места у фермы -> уступаем.
    assert absorb(remaining_to_ask=3, inflight=21, remote_max_workers=21)
    # ровно по границе: свободно 25 - 21 = 4, остаток 4
    assert absorb(4, 21, 21)
    assert not absorb(5, 21, 21)


def test_midcampaign_local_keeps_working():
    """Середина кампании: работы много - местные слоты обязаны помогать.

    Это вторая половина правила и она важнее первой. Запретить местным
    слотам брать работу ВСЮ кампанию - значит потерять параллельность там,
    где она реальна, ради хвоста.
    """
    from python_bridge.optimize_supervisor_config_fast import (
        farm_can_absorb_the_rest as absorb)

    assert not absorb(remaining_to_ask=200, inflight=21, remote_max_workers=21)
    assert not absorb(26, 0, 21)      # конвейер пуст, но остаток всё равно больше


def test_no_farm_means_no_yielding():
    """Фермы нет - уступать некому, местный слот берёт сам.

    Без этой ветки кампания без --remote-host встала бы намертво.
    """
    from python_bridge.optimize_supervisor_config_fast import (
        farm_can_absorb_the_rest as absorb)

    assert not absorb(1, 0, 0)
    assert not absorb(0, 0, 0)


def test_saturated_farm_means_no_yielding():
    """Конвейер полон - свободного места нет, уступать нечему."""
    from python_bridge.optimize_supervisor_config_fast import (
        farm_can_absorb_the_rest as absorb)

    assert not absorb(1, 25, 21)
    assert not absorb(1, 99, 21)


def test_the_endgame_rule_is_wired_and_keeps_the_steal():
    """Правило вызвано из _local_source, и кража хвоста при этом ЖИВА.

    Кража - защита от простоя (ферма держит очередь, которую не может
    считать параллельно). Если уступка её вытеснит, эндшпиль станет хуже, а
    не лучше: местные слоты будут стоять, пока ферма доедает по одному.
    """
    import inspect

    from python_bridge import optimize_supervisor_config_fast as O

    src = inspect.getsource(O.optimize)
    i_rule = src.index("farm_can_absorb_the_rest(")
    i_ask = src.index("nxt = _ask_next()", i_rule)
    assert i_rule < i_ask, "правило обязано стоять ДО запроса нового испытания"
    tail = src[i_rule:i_ask]
    assert "_steal_remote_tail()" in tail, (
        "уступка вытеснила кражу хвоста - местные слоты будут простаивать")


def test_feed_ahead_is_one_number_for_both_places():
    """Глубина конвейера названа один раз.

    Кормящий цикл спит по `remote_max_workers + 4`, и правило считает
    свободное место по нему же. Разойдутся - правило начнёт врать в сторону,
    которую никто не заметит.
    """
    import inspect

    from python_bridge import optimize_supervisor_config_fast as O

    src = inspect.getsource(O)
    assert "FARM_FEED_AHEAD = 4" in src
    assert src.count("remote_max_workers + 4") <= 1, (
        "глубина конвейера снова размножилась литералом - свести к "
        "FARM_FEED_AHEAD")


def test_local_only_queue_is_not_yielded():
    """Задания, которым НЕЛЬЗЯ на ферму, местный слот забирает всегда.

    Тоже по исходнику: local_only обязана читаться ДО общей очереди и без
    всякой уступки, иначе уступка отняла бы у них единственного исполнителя.
    """
    import inspect

    from python_bridge import dispatch

    src = inspect.getsource(dispatch.run_jobs)
    i_local = src.index("local_only.get_nowait()")
    i_shared = src.index("key = _take_shared()")
    assert i_local < i_shared, "local_only перестала читаться первой"
