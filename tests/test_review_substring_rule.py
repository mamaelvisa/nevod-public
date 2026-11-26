"""T-094: проверяющий не должен помечать как дефект ту форму, которая от
дефекта лечит.

ПОЧЕМУ ОБА КОНЦА В ОДНОМ ФАЙЛЕ. Ослабление эвристики рискует ложными
ОТРИЦАТЕЛЬНЫМИ, а они дороже ложных положительных: пропущенное опознание
подстрокой один раз уже привело к снятию работающего процесса. Поэтому здесь
рядом стоят два требования - «лекарство не ловится» и «болезнь ловится», - и
ослабить правило, не уронив тест, нельзя.

ЦЕНА, ИЗ-ЗА КОТОРОЙ ЗАДАЧА ЗАВЕДЕНА. В одном ревью из восьми находок
`substring-proc` настоящими были три. Остальные пять: `wf_stop.py`
(`symbol not in cmd.split()` - сравнение ЦЕЛЫМ токеном, рекомендованная
таксономией форма) и докстринги `procwatch.py` / `proc_ident.py`, где описано,
что раньше было НЕВЕРНО. Отчёт, где каждая вторая находка ложная, закрывают не
читая, а отчёт, который не читают, равен своему отсутствию.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import review  # noqa: E402


def _scan(tmp_path, body: str) -> list:
    """Кладём файл в дерево проекта: scan_file принимает путь относительно
    корня, а признак «файл про процессы» берётся из его же содержимого."""
    rel = os.path.join("scratch", "t094_probe.py")
    path = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("import psutil\nfor p in psutil.process_iter():\n    pass\n")
        f.write(body)
    try:
        return [x for x in review.scan_file(rel) if x.cls == "substring-proc"]
    finally:
        os.remove(path)


# --- ЛЕКАРСТВО: ловиться НЕ должно ---------------------------------------

def test_whole_token_comparison_is_not_flagged(tmp_path):
    """Рекомендованная форма: сравнение целым токеном через split()."""
    hits = _scan(tmp_path, "def f(symbol, cmd):\n"
                           "    if symbol not in cmd.split():\n"
                           "        return None\n")
    assert hits == [], f"помечена рекомендованная форма: {[h.text for h in hits]}"


def test_whole_token_comparison_with_spaces_is_not_flagged(tmp_path):
    hits = _scan(tmp_path, "def f(needle, cmdline):\n"
                           "    return needle in cmdline . split()\n")
    assert hits == []


def test_a_docstring_describing_the_old_disease_is_not_flagged(tmp_path):
    """В докстрингах проект ОПИСЫВАЕТ прошлые болезни. Запись о болезни - не
    болезнь; ровно так помечался proc_ident.py:367."""
    hits = _scan(tmp_path, 'def f():\n'
                           '    """Раньше boot_recovery спрашивал\n'
                           '    `CommandLine -match farmnode_watchdog` - подстрокой,\n'
                           '    и это было неверно.\n'
                           '    """\n'
                           '    return 1\n')
    assert hits == [], f"помечен докстринг: {[h.text for h in hits]}"


def test_a_hash_comment_is_still_not_flagged(tmp_path):
    hits = _scan(tmp_path, "def f(cmd):\n"
                           "    # раньше здесь было: needle in cmd\n"
                           "    return 1\n")
    assert hits == []


# --- БОЛЕЗНЬ: ловиться ОБЯЗАНА -------------------------------------------

def test_a_real_substring_check_is_still_caught(tmp_path):
    """Настоящее опознание подстрокой - то, что стоило снятия живого процесса."""
    hits = _scan(tmp_path, "def f(needle, cmd):\n"
                           "    if needle not in cmd:\n"
                           "        return None\n")
    assert len(hits) == 1, "настоящая подстрока перестала ловиться - это дороже"


def test_pgrep_is_still_caught(tmp_path):
    hits = _scan(tmp_path, "import subprocess\n"
                           "def f(name):\n"
                           "    subprocess.run(['pgrep', '-f', name])\n")
    assert len(hits) == 1


def test_powershell_commandline_match_is_still_caught(tmp_path):
    hits = _scan(tmp_path, "def f():\n"
                           "    return 'Get-Process | ? { $_.CommandLine -match \"x\" }'\n")
    assert len(hits) == 1


def test_split_on_a_different_object_is_still_caught(tmp_path):
    """`.split()` спасает только когда режут ТУ САМУЮ строку команды."""
    hits = _scan(tmp_path, "def f(needle, cmd, other):\n"
                           "    if needle in cmd and other.split():\n"
                           "        return 1\n")
    assert len(hits) == 1


# --- живые файлы проекта --------------------------------------------------

def test_the_projects_own_recommended_forms_are_clean():
    """Три адреса, названные в T-094 поимённо."""
    for rel in ("scripts/wf_stop.py", "python_bridge/proc_ident.py",
                "python_bridge/procwatch.py"):
        hits = [x for x in review.scan_file(rel) if x.cls == "substring-proc"]
        assert hits == [], f"{rel}: {[h.line for h in hits]}"


# --- ОБЛАСТЬ РЕВЬЮ: ТРОНУТЫЕ СТРОКИ, А НЕ ВЕСЬ ФАЙЛ (ревью 15.09.2026) -------
#
# Прибор обещает в собственной шапке смотреть ПО ДИФФУ: "по диффу одной недели их
# единицы, и каждое можно осмотреть". По диффу он выбирал только ФАЙЛЫ, а читал их
# целиком, и правка одной строки в старом файле тащила всю его историю. Ревью за
# семь дней дало 122 находки, из них 96 - легаси `except OSError: pass`, к правкам
# недели отношения не имеющие. Отчёт, который нельзя прочесть, равен отсутствию
# отчёта - это сказано в шапке про --full, и ровно в это упёрся обычный режим.

def _probe(body: str, only):
    rel = os.path.join("scratch", "t305_scope_probe.py")
    path = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)
    try:
        return review.scan_file(rel, only)
    finally:
        os.remove(path)


BODY = (
    "def a():\n"
    "    try:\n"
    "        x()\n"
    "    except OSError:\n"          # 4
    "        pass\n"                 # 5
    "\n"
    "def b():\n"
    "    try:\n"
    "        y()\n"
    "    except ValueError:\n"       # 10
    "        pass\n"                 # 11
)


def test_only_touched_lines_are_reported():
    """Тронули вторую беду - в отчёте только она."""
    got = [f.line for f in _probe(BODY, {10, 11})]
    assert got == [10], got


def test_the_pass_line_alone_is_enough():
    """Находка стоит на строке except, а беда - на следующей: если тронули
    только `pass`, находка всё равно наша."""
    assert [f.line for f in _probe(BODY, {5})] == [4]


def test_untouched_legacy_is_silent():
    """Файл в области, но правка прошла мимо - ни одной находки."""
    assert _probe(BODY, {1, 7}) == []


def test_full_audit_still_sees_everything():
    """--full остаётся аудитом: None означает весь файл."""
    assert [f.line for f in _probe(BODY, None)] == [4, 10]


def test_hunk_header_parsing_counts_lines_not_offsets():
    """@@ -a,b +c,d @@ - d это ЧИСЛО строк, а не последняя строка."""
    import re
    m = review._RE_HUNK.match("@@ -12,3 +40,2 @@ def f():")
    assert m and (int(m.group(1)), int(m.group(2))) == (40, 2)
    one = review._RE_HUNK.match("@@ -1 +7 @@")
    assert one and int(one.group(1)) == 7 and one.group(2) is None
