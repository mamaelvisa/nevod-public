# -*- coding: utf-8 -*-
"""Упавший фолд обязан переподниматься, а неполный прогон - называться таким.

08.08.2026 нога GBPJPY отчиталась суммой +3958 «успешно», имея 8 фолдов из
10: кампании фолдов 3 и 4 упали в 01:09 и 01:17, когда ферма ушла в своп.
Две отдельные дыры сложились в одну тихую деградацию:

  * phase='campaign_failed' не совпадала НИ С ОДНОЙ веткой обработки, так
    что фолд пропускался - и повторный запуск его тоже не подхватывал,
    потому что состояние оставалось тем же. Тупик навсегда;
  * сводка молча пропускала всё, что не 'done', и печатала сумму как
    полную.

Сумма по неполному набору фолдов сравнима только с такой же неполной
суммой. Именно на этой ошибке (5 фолдов против 10) я уже один раз объявил
несуществующий выигрыш «+6649» в Т26.
"""
import json
import os
import re

WF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                  "scripts", "walk_forward.py")
SRC = open(WF, encoding="utf-8").read()


def test_failed_phase_is_retried_not_a_dead_end():
    """Ветка обработки campaign_failed должна существовать и возвращать
    фолд в работу, а не пропускать его."""
    assert "campaign_failed" in SRC, "состояние сбоя больше не обрабатывается"
    block = SRC.split('if st["phase"] in ("campaign_failed"')[1][:700]
    assert 'st["phase"] = "new"' in block, \
        "упавший фолд не возвращается в очередь - тупик остался"


def test_retry_is_bounded():
    """Фолд, падающий по СВОЕЙ причине, не должен крутиться вечно."""
    assert re.search(r"MAX_FOLD_RETRIES\s*=\s*[1-9]", SRC), \
        "нет потолка повторов"
    block = SRC.split('if st["phase"] in ("campaign_failed"')[1][:700]
    assert "MAX_FOLD_RETRIES" in block, "потолок объявлен, но не применяется"
    assert "retries" in block, "счётчик попыток не ведётся"


def test_aggregate_names_unfinished_folds():
    """Сводка обязана сообщать о недоделанных фолдах, а не молчать."""
    assert "folds_unfinished" in SRC, \
        "в сводке нет перечня недоделанных фолдов"
    assert "ПРОГОН НЕПОЛНЫЙ" in SRC, \
        "неполный прогон не объявляется в логе"


def test_unfinished_list_is_built_from_state_not_from_counter():
    """Перечень должен строиться по РЕАЛЬНОМУ состоянию фолдов: счётчик
    доделанных не отвечает на вопрос, каких именно не хватает."""
    m = re.search(r"unfinished\s*=\s*\[(.{0,220})", SRC, re.S)
    assert m, "перечень недоделанных не собирается"
    assert 'state["folds"]' in m.group(1), \
        "перечень строится не из состояния фолдов"


def test_state_of_the_broken_leg_is_readable_and_shows_the_failure():
    """Живая проверка на настоящем состоянии: если нога GBPJPY ещё несёт
    следы сбоя, они должны читаться именно как campaign_failed, а не как
    отсутствие фолда."""
    p = os.path.join(os.path.dirname(WF), "..", "run_catalog",
                     "T13R_GBPJPY", "wf_state.json")
    if not os.path.exists(p):
        return                                  # прогон убран - проверять нечего
    st = json.load(open(p, encoding="utf-8"))
    for k, v in (st.get("folds") or {}).items():
        ph = v.get("phase")
        assert ph is not None, f"{k}: фолд без фазы - состояние повреждено"
        if ph != "done":
            # недоделанный фолд обязан ЧЕСТНО не иметь результатов, иначе
            # сводка учтёт половинчатые данные как полные
            assert not v.get("oos_rows"), \
                f"{k}: фаза {ph}, но результаты OOS уже лежат"


def test_oos_leg_job_tuple_has_a_single_source_of_truth():
    """Кортеж _oos_leg рос трижды (кривые 08.08, депозит 09.08, направление
    11.08), и каждый раз внешние вызыватели ломались молча - backfill_oos_
    curves упал распаковкой, rerank_fill был сломан сутки. Пока кортеж
    позиционный, этот тест - единственное место, которое заставит обновить
    ВСЕХ вызывателей: он ловит сам факт изменения арности.

    Считаем по разбору синтаксиса, а не по срезу строк: прошлая версия
    читала «вторую строку функции» и сломалась ровно тогда, когда распаковка
    перестала помещаться в одну строку."""
    import ast
    import inspect
    import textwrap

    import scripts.walk_forward as wf

    tree = ast.parse(textwrap.dedent(inspect.getsource(wf._oos_leg)))
    fn = tree.body[0]
    # распаковка - ПЕРВОЕ присваивание кортежу; перед ней стоит совместимость
    # со старой арностью (см. соседний тест), поэтому ищем, а не берём [0]
    target = next(a.targets[0] for a in ast.walk(fn)
                  if isinstance(a, ast.Assign)
                  and isinstance(a.targets[0], ast.Tuple))
    fields = len(target.elts)
    # 12 с 07.09.2026 (T-221 п.2): + initial_state, export_final_state, grace.
    # Оба внешних вызывателя проверены и НЕ менялись намеренно - они шлют
    # девять полей, а достройка хвоста даёт им ровно прежнее поведение (без
    # наследования, грация 21). Менять их пришлось бы только тогда, когда
    # они сами захотят цепь.
    assert fields == 12, (
        f"арность кортежа _oos_leg изменилась ({fields}): обновите "
        f"backfill_oos_curves.py, rerank_fill.py и этот тест")


def test_oos_leg_accepts_the_previous_tuple_arity():
    """A parent that loaded walk_forward BEFORE the tuple grew still sends
    the old shape - its pool children re-import the module and get the new
    one. That mismatch killed eight live drivers on 2026-08-11 20:40 (the
    whole T58 wave and all four T40 arms), each in its OOS phase.

    Any future field must likewise carry a safe default, or be added with
    the drivers stopped."""
    import inspect
    import scripts.walk_forward as wf

    src = inspect.getsource(wf._oos_leg)
    assert "len(job) < 9" in src, "короткий кортеж обязан достраиваться"
    assert '"both"' in src, "умолчание старого родителя - двусторонний прогон"
