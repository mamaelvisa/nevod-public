# -*- coding: utf-8 -*-
"""Реестр задач и его читатели: писатель не показывает пустой файл, читатель переспрашивает.

Найдено 04.10.2026 в 21:17: сторож здоровья (health_sweep.check_doc_links -> verify_claims) прочитал docs/tasks.yaml в тот миг,
когда `tasks.py --new-id` писал его НА МЕСТЕ (open 'w' сначала обнуляет файл, потом пишет 1.7 МБ): разбор вернул None, и
'NoneType' object has no attribute 'get' превратился в шесть ложных "реестр не прочитан" по шести задачам - два алерта у ассистента
("ПОПРАВИТЬ СТОРОЖА"), вердикт триажа false_alarm. Тот же класс, что 15.09 (реестр обнулён побайтной записью).
Лечение с обеих сторон: --new-id пишет как --set-field (временный файл рядом + os.replace, читатель видит старый или новый файл),
а verify_claims._registry() при пустом или не разобранном файле спрашивает ещё раз (до _REGISTRY_TRIES раз), а не объявляет реестр
нечитаемым с первой пустоты.
"""
import importlib.util
import inspect
import os
import shutil
import sys
import threading

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import verify_claims as V  # noqa: E402


def _tasks_module(tmp_path):
    spec = importlib.util.spec_from_file_location("tasks_race_%s" % tmp_path.name, os.path.join(ROOT, "scripts", "tasks.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    dst = tmp_path / "tasks.yaml"
    shutil.copy(os.path.join(ROOT, "docs", "tasks.yaml"), dst)
    m.TASKS = str(dst)
    m._LOCK_PATH = str(dst) + ".lock"
    return m


class _Args:
    title = None
    layer = 3
    prio = 3
    area = "infra"


def test_new_id_writes_through_the_atomic_helper_and_never_in_place():
    """Статически и без вероятности: ни одной записи реестра на месте в cmd_new_id."""
    import tasks as T
    src = inspect.getsource(T.cmd_new_id)
    assert src.count("_write_atomic(") == 2, src                        # главный реестр и реестр главного дерева
    assert 'open(TASKS, "w"' not in src and 'open(main_tasks, "w"' not in src


def test_atomic_write_leaves_the_old_file_until_the_new_one_is_whole(tmp_path):
    import tasks as T
    p = tmp_path / "reg.yaml"
    p.write_text("old\n", encoding="utf-8")
    T._write_atomic(str(p), "new text\n")
    assert p.read_text(encoding="utf-8") == "new text\n" and not (tmp_path / "reg.yaml.tmp").exists()
    assert b"\r" not in p.read_bytes()                                  # конец строки задаётся явно: LF, как у реестра в git


@pytest.mark.slow
def test_a_reader_never_sees_a_truncated_registry_while_new_id_writes(tmp_path):
    """Читатель в цикле (с паузой 10 мс между чтениями: настоящие читатели отпускают файл сразу, а читатель, не отпускающий его никогда, заставил бы
    _replace_with_retry уйти в запись на месте - ограничение Windows, описанное в его строке документации), пока --new-id выдаёт номера: ни одного усечённого
    чтения (короче 90% исходного файла; точный размер другой, потому что рабочая копия реестра CRLF, а запись идёт с LF)."""
    m = _tasks_module(tmp_path)
    size0 = os.path.getsize(m.TASKS)
    stop, seen = threading.Event(), []

    def reader():
        while not stop.is_set():
            try:
                with open(m.TASKS, "rb") as fh:
                    seen.append(len(fh.read()))
            except OSError:
                pass                                                    # os.replace на Windows может на миг не пустить открыть: это не усечённое чтение
            stop.wait(0.01)
    th = threading.Thread(target=reader)
    th.start()
    try:
        for _ in range(6):
            m.cmd_new_id(_Args())
    finally:
        stop.set()
        th.join()
    assert seen and min(seen) >= 0.9 * size0, (min(seen), size0, len(seen))


# --- читатель: пустой файл не объявляет реестр нечитаемым ---------------------------------------------------------------------

@pytest.fixture()
def fake_registry(tmp_path, monkeypatch):
    (tmp_path / "docs").mkdir()
    path = tmp_path / "docs" / "tasks.yaml"
    path.write_text("tasks:\n  - id: T-1\n    status: open\n", encoding="utf-8")
    monkeypatch.setattr(V, "ROOT", str(tmp_path))
    monkeypatch.setattr(V, "_REGISTRY", {})
    monkeypatch.setattr(V, "_REGISTRY_PAUSE", 0.0)
    return path


def test_a_registry_read_in_the_middle_of_a_write_is_asked_again(fake_registry, monkeypatch):
    import yaml
    real = yaml.load
    calls = []

    def flaky(stream, Loader=None):
        calls.append(1)
        return None if len(calls) <= 2 else real(stream, Loader=Loader)               # две пустоты подряд, потом целый файл
    monkeypatch.setattr(yaml, "load", flaky)
    reg = V._registry()
    assert list(reg) == ["T-1"] and len(calls) == 3
    assert V.check_task("T-1").verdict != V.BAD                                           # и проверка ссылки на задачу не краснеет


def test_a_registry_that_stays_empty_is_unreadable_with_a_clear_reason(fake_registry, monkeypatch):
    import yaml
    monkeypatch.setattr(yaml, "load", lambda stream, Loader=None: None)
    with pytest.raises(ValueError) as exc:
        V._registry()
    assert "пуст" in str(exc.value) and str(V._REGISTRY_TRIES) in str(exc.value)
    claim = V.check_task("T-1")
    assert claim.verdict == V.BAD and "реестр не прочитан" in claim.note                   # исход прежний, но причина названа, а не 'NoneType'
    assert "NoneType" not in claim.note


def test_a_registry_cut_down_to_its_header_is_empty_not_a_registry_without_tasks(fake_registry):
    """Файл, обрезанный до заголовка ('tasks:' без записей), разбирается в словарь с пустым списком: это тоже пустота писателя, а не реестр без задач - иначе
    каждая ссылка на задачу в FINDINGS читалась бы как 'В РЕЕСТРЕ НЕТ такой задачи'."""
    fake_registry.write_text("tasks:\n", encoding="utf-8")
    with pytest.raises(ValueError) as exc:
        V._registry()
    assert "пуст" in str(exc.value)
    assert V.check_task("T-1").note.startswith("реестр не прочитан")


def test_a_syntax_error_in_a_half_written_registry_is_asked_again_too(fake_registry, monkeypatch):
    import yaml
    real = yaml.load
    calls = []

    def flaky(stream, Loader=None):
        calls.append(1)
        if len(calls) == 1:
            raise yaml.YAMLError("could not find expected ':'")
        return real(stream, Loader=Loader)
    monkeypatch.setattr(yaml, "load", flaky)
    assert list(V._registry()) == ["T-1"] and len(calls) == 2


def test_the_cache_still_serves_an_unchanged_registry_without_rereading(fake_registry, monkeypatch):
    import yaml
    V._registry()
    monkeypatch.setattr(yaml, "load", lambda *a, **k: (_ for _ in ()).throw(AssertionError("the registry was parsed twice")))
    assert list(V._registry()) == ["T-1"]                                                 # ключ (mtime, размер) прежний: разбора нет
