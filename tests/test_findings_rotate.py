# -*- coding: utf-8 -*-
"""Разгрузка docs/FINDINGS.md: ни байта не теряется, и это ПРОВЕРЯЕТСЯ.

Здесь три разных утверждения, и путать их не надо:

  * перенос ТОЧЕН - блок в архиве побайтно равен разделу, который был в
    FINDINGS, включая концы строк;
  * перенос ЗАМЕТЕН - на месте раздела остаётся корешок с заголовком (в этом
    файле заголовок и есть вывод) и ссылкой с распиской;
  * расписка РАБОТАЕТ - `--verify` ловит правку архива на один символ. Проверка,
    которая не падает ни на чём, равна её отсутствию, поэтому тесты на порчу
    здесь важнее теста на успех.

Отдельный тест стоит на preflight: переполнение FINDINGS обязано печатать
КОНКРЕТНУЮ команду. Общая фраза «разнести файл» - это предложение изобрести
операцию заново в тот момент, когда коммит уже заблокирован.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import findings_rotate as FR  # noqa: E402
import preflight as PF  # noqa: E402

# T-087: стережёт ротацию FINDINGS: контракт «ни одного байта не теряется».
pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# CRLF намеренно: docs/FINDINGS.md лежит именно так, и текстовый перезапись-цикл
# сменил бы все концы строк, сдвинув РАЗМЕР файла - то есть ровно ту величину,
# ради которой всё затевалось.
SAMPLE = (
    "# FINDINGS\r\n"
    "\r\n"
    "Преамбула.\r\n"
    "\r\n"
    "## ЖИВОЙ ВЫВОД\r\n"
    "\r\n"
    "Числа: -2653 и 0.5x677.\r\n"
    "\r\n"
    "## СТАРЫЙ ВЫВОД (legacy)\r\n"
    "\r\n"
    "- строка одна\r\n"
    "- строка два\r\n"
    "\r\n"
    "## ПОМЕЧЕННЫЙ КЛАПАНОМ\r\n"
    "\r\n"
    "<!-- archive:ok -->\r\n"
    "Тело.\r\n"
).encode("utf-8")


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    """Песочница с той же раскладкой путей, что у настоящего репозитория."""
    (tmp_path / "docs").mkdir()
    findings = tmp_path / "docs" / "FINDINGS.md"
    findings.write_bytes(SAMPLE)
    monkeypatch.setattr(FR, "ROOT", str(tmp_path))
    monkeypatch.setattr(FR, "FINDINGS", str(findings))
    return tmp_path


def _run(*argv):
    return FR.main(list(argv))


def _archive(repo_path):
    d = repo_path / "docs" / "findings_archive"
    return sorted(d.glob("*.md"))[0]


# ------------------------------------------------------- разбор и склейка ---
def test_parse_is_byte_exact_on_the_real_file():
    """Главный инвариант, и проверять его надо на НАСТОЯЩЕМ файле.

    Синтетический образец разбирается тривиально; настоящий FINDINGS несёт
    два заголовка уровня 1, кириллицу, CRLF и таблицы - то есть всё, на чём
    наивный разрез и ошибается.
    """
    data = open(os.path.join(ROOT, "docs", "FINDINGS.md"), "rb").read()
    assert b"".join(s.data for s in FR.parse(data)) == data


def test_conservation_refuses_instead_of_writing():
    broken = [FR.Section(None, [b"only this\r\n"])]
    with pytest.raises(SystemExit):
        FR._verify_conservation(b"something else entirely", broken)


# --------------------------------------------------------------- перенос ---
def test_moved_text_is_byte_identical_in_the_archive(repo):
    before = (repo / "docs" / "FINDINGS.md").read_bytes()
    section = [s for s in FR.parse(before) if s.heading
               and s.heading.startswith("СТАРЫЙ")][0]

    assert _run("--section", "СТАРЫЙ", "--apply") == 0

    block = FR.extract_block(_archive(repo).read_bytes(), section.fid)
    # Побайтно, включая CRLF и заголовок. Держится, ПОКА В РАЗДЕЛЕ НЕТ
    # ОТНОСИТЕЛЬНЫХ ССЫЛОК: у них при переезде правится глубина - см.
    # test_relative_links_are_rerooted_on_the_way_into_the_archive.
    assert block == section.data


def test_no_byte_is_lost_between_the_two_files(repo):
    before = (repo / "docs" / "FINDINGS.md").read_bytes()
    _run("--section", "СТАРЫЙ", "--apply")
    after = (repo / "docs" / "FINDINGS.md").read_bytes()
    section = [s for s in FR.parse(before) if s.heading
               and s.heading.startswith("СТАРЫЙ")][0]
    block = FR.extract_block(_archive(repo).read_bytes(), section.fid)

    # Всё, что ушло из FINDINGS, обязано лежать в архиве: удалённые байты - это
    # ровно перенесённый раздел, а прибавились только байты корешка.
    assert "- строка одна\r\n- строка два\r\n".encode("utf-8") in block
    assert "- строка одна".encode("utf-8") not in after
    assert len(after) == len(before) - len(block) + len(_stub_bytes(after))


def _stub_bytes(after: bytes) -> bytes:
    """Корешок целиком - от своего заголовка до следующего раздела."""
    for s in FR.parse(after):
        if s.is_stub:
            return s.data
    raise AssertionError("корешок не найден")


def test_stub_keeps_the_heading_and_carries_a_receipt(repo):
    _run("--section", "СТАРЫЙ", "--apply")
    after = (repo / "docs" / "FINDINGS.md").read_text(encoding="utf-8")

    # Заголовок остаётся В FINDINGS: в этом файле он и есть вывод.
    assert "## СТАРЫЙ ВЫВОД (legacy)" in after
    m = FR._RE_STUB.search(after)
    assert m, "корешок без машиночитаемой расписки"
    assert m.group("to").startswith("docs/findings_archive/")
    assert int(m.group("bytes")) > 0
    assert "docs/findings_archive/" in after   # путь виден человеку, не только машине


def test_crlf_survives_the_round_trip(repo):
    _run("--section", "СТАРЫЙ", "--apply")
    after = (repo / "docs" / "FINDINGS.md").read_bytes()
    arch = _archive(repo).read_bytes()
    assert b"\r\n" in after and after.count(b"\n") == after.count(b"\r\n")
    assert arch.count(b"\n") == arch.count(b"\r\n")


def test_marked_sections_are_taken_by_the_valve(repo):
    assert _run("--marked", "--apply") == 0
    after = (repo / "docs" / "FINDINGS.md").read_text(encoding="utf-8")
    assert "Тело." not in after
    assert "## ПОМЕЧЕННЫЙ КЛАПАНОМ" in after


def test_a_retry_after_a_failed_findings_write_does_not_open_the_block_twice(repo, monkeypatch):
    """11.10.2026 (T-581): the write of FINDINGS.md failed (OSError 22) AFTER the archive had received the block. The block id is a hash of the heading, so the retry would have appended the
    same block again and `--verify` would then report it opened twice. A block already in the archive byte for byte is not appended again."""
    real = FR._write

    def failing(path, data):
        if path == FR.FINDINGS:
            raise OSError(22, "Invalid argument")
        return real(path, data)
    monkeypatch.setattr(FR, "_write", failing)
    with pytest.raises(OSError):
        _run("--section", "СТАРЫЙ", "--apply")
    first = _archive(repo).read_bytes()
    assert first.count(b"<!-- findings-archive id=") == 1 and (repo / "docs" / "FINDINGS.md").read_bytes() == SAMPLE      # the archive has the block, FINDINGS is untouched
    monkeypatch.setattr(FR, "_write", real)
    assert _run("--section", "СТАРЫЙ", "--apply") == 0
    arch = _archive(repo).read_bytes()
    assert arch == first, "the retry appended something to the archive"
    assert arch.count(b"<!-- findings-archive id=") == 1 and arch.count(b'<a id="f-') == 1
    assert FR._RE_STUB.search((repo / "docs" / "FINDINGS.md").read_text(encoding="utf-8")), "the retry did not leave the stub"
    assert _run("--verify") == 0


def test_a_block_in_the_archive_that_differs_is_refused_and_findings_is_untouched(repo):
    assert _run("--section", "СТАРЫЙ", "--apply") == 0
    (repo / "docs" / "FINDINGS.md").write_bytes(SAMPLE)                                      # the section is back in FINDINGS ...
    arch = _archive(repo)
    data = arch.read_bytes()
    assert "строка одна".encode("utf-8") in data
    arch.write_bytes(data.replace("строка одна".encode("utf-8"), "строка ОДНА".encode("utf-8")))      # ... and the archive's copy differs by a word
    with pytest.raises(SystemExit) as e:
        _run("--section", "СТАРЫЙ", "--apply")
    assert "не совпадает побайтно" in str(e.value) and "FINDINGS.md НЕ ТРОНУТ" in str(e.value)
    assert (repo / "docs" / "FINDINGS.md").read_bytes() == SAMPLE and arch.read_bytes().count(b"<!-- findings-archive id=") == 1


def test_a_stub_is_never_archived_twice(repo):
    _run("--section", "СТАРЫЙ", "--apply")
    size = _archive(repo).stat().st_size
    # Второй заход по тому же имени не находит ЖИВОГО раздела - корешок им не является.
    with pytest.raises(SystemExit):
        _run("--section", "СТАРЫЙ", "--apply")
    assert _archive(repo).stat().st_size == size


def test_ambiguous_and_missing_names_are_refused(repo):
    with pytest.raises(SystemExit):
        _run("--section", "ВЫВОД", "--apply")      # подходит к двум разделам
    with pytest.raises(SystemExit):
        _run("--section", "ТАКОГО НЕТ", "--apply")
    # ни один отказ не тронул файл
    assert (repo / "docs" / "FINDINGS.md").read_bytes() == SAMPLE


def test_dry_run_writes_nothing(repo):
    assert _run("--section", "СТАРЫЙ") == 0
    assert (repo / "docs" / "FINDINGS.md").read_bytes() == SAMPLE
    assert not (repo / "docs" / "findings_archive").exists()


# ---------------------------------------------------------------- сверка ---
def test_verify_passes_right_after_the_move(repo):
    _run("--section", "СТАРЫЙ", "--apply")
    assert _run("--verify") == 0


def test_verify_catches_a_one_character_edit_in_the_archive(repo):
    _run("--section", "СТАРЫЙ", "--apply")
    a = _archive(repo)
    a.write_bytes(a.read_bytes().replace("строка одна".encode("utf-8"),
                                         "строка ОДНА".encode("utf-8")))
    assert _run("--verify") == 1


def test_verify_catches_a_deleted_block(repo):
    _run("--section", "СТАРЫЙ", "--apply")
    a = _archive(repo)
    text = a.read_bytes()
    start = text.index(b"<!-- findings-archive")
    a.write_bytes(text[:start])
    assert _run("--verify") == 1


def test_verify_catches_a_missing_archive_file(repo):
    _run("--section", "СТАРЫЙ", "--apply")
    os.remove(_archive(repo))
    assert _run("--verify") == 1


def test_verify_is_silent_and_green_without_stubs(repo):
    assert _run("--verify", "--quiet") == 0


def test_verify_holds_for_the_real_repository():
    """То же самое, но на настоящих файлах - иначе тест проверяет песочницу."""
    assert FR.cmd_verify(quiet=True) == 0


# -------------------------------------------------------------- preflight ---
def test_preflight_names_a_concrete_remedy_for_findings():
    """Ради этого всё и делалось: лекарство, а не общая фраза."""
    remedy = PF.REMEDY.get("docs/FINDINGS.md")
    assert remedy, "у FINDINGS нет своего лекарства - preflight скажет общее"
    assert remedy != PF._REMEDY_DEFAULT
    assert "findings_rotate.py" in remedy


def test_preflight_prints_that_remedy_when_findings_overflows(monkeypatch):
    monkeypatch.setitem(PF.SIZE_CAPS_KB, "docs/FINDINGS.md", 1)   # заведомо мал
    ok, msg = PF.check_sizes({"docs/FINDINGS.md"})
    assert not ok
    assert "findings_rotate.py" in msg
    assert PF._REMEDY_DEFAULT not in msg


def test_findings_stays_under_its_hard_backstop():
    """Дальний ПРЕДОХРАНИТЕЛЬ по байтам, а не потолок на каждый день.

    ПЕРЕСТРОЕНО 23.08 решением оператора. Прежде здесь стоял жёсткий «20 КБ
    свободно», и он срабатывал на КОММИТЕ - то есть заставлял резать
    формулировки в момент работы, ровно тогда, когда дописываешь вывод. Байт
    был прокси, а настоящая беда - нечитаемость, и от неё теперь защищает
    ДАЙДЖЕСТ (одна строка на вывод в старте сессии), а не размер всего файла.
    Поэтому дневной потолок переехал на ЧИСЛО свежих записей и стал МЯГКИМ:
    его печатает старт сессии и стережёт health_sweep по расписанию
    (findings_rotate --digest, FRESH_CAP), а не стена на пути коммита.
    Здесь остаётся лишь гарантия, что один разросшийся вывод не сделает файл
    нечитаемым/незаписываемым - свободного места у настоящего потолка."""
    cap = PF.SIZE_CAPS_KB["docs/FINDINGS.md"] * 1024
    size = os.path.getsize(os.path.join(ROOT, "docs", "FINDINGS.md"))
    assert size <= cap
    need = FR.HARD_MIN_FREE_KB * 1024
    assert cap - size >= need, (
        f"свободно {cap - size} байт при предохранителе {need} - это уже НЕ "
        f"«пора консолидировать» (то говорит дайджест), а близко к настоящему "
        f"потолку: перенести старейшие findings_rotate.py --section ... --apply")


def test_digest_counts_fresh_entries_on_the_real_file():
    """Прибор дайджеста работает на НАСТОЯЩЕМ файле: считает записи «СВЕЖИХ
    ВЫВОДОВ» и выдаёт по строке на каждую. Ноль записей на живом файле означал
    бы, что разбор раздела сломался и мягкий потолок молча ослеп."""
    data = open(os.path.join(ROOT, "docs", "FINDINGS.md"), "rb").read()
    heads = FR.fresh_entries(data)
    assert len(heads) > 0, "раздел «СВЕЖИЕ ВЫВОДЫ» не разобрался - дайджест слеп"
    assert all(h.strip() for h in heads), "пустой заголовок среди свежих выводов"


def test_digest_parsing_only_counts_top_level_bullets():
    """`* ` в столбце 0 - запись; вложенный с отступом - нет. Иначе счёт
    раздувается на подпунктах и мягкий потолок врёт в опасную сторону."""
    sample = (
        "## СВЕЖИЕ ВЫВОДЫ, ОДНОЙ СТРОКОЙ\r\n"
        "\r\n"
        "> заметка в цитате, не запись\r\n"
        "\r\n"
        "* **ПЕРВЫЙ ВЫВОД - заголовок жирным** и хвост\r\n"
        "  * вложенный подпункт, не считается\r\n"
        "  обычная строка продолжения\r\n"
        "* второй вывод без жирного тоже считается\r\n"
    ).encode("utf-8")
    heads = FR.fresh_entries(sample)
    assert heads == ["ПЕРВЫЙ ВЫВОД - заголовок жирным",
                     "второй вывод без жирного тоже считается"], heads


# ------------------------------------------- переезд ломает ссылки (T-305) ---
LINKED = (
    "# FINDINGS\r\n"
    "\r\n"
    "## ВЫВОД СО ССЫЛКАМИ (legacy)\r\n"
    "\r\n"
    "Разбор в [журнале](journal/ночь.md#t-095), урок в [уроках](INFRA_LESSONS.md).\r\n"
    "Снаружи [сайт](https://example.com/journal/x.md) и [корень](/abs/x.md).\r\n"
).encode("utf-8")


def test_relative_links_are_rerooted_on_the_way_into_the_archive(repo):
    """ПЕРЕЕЗД НА УРОВЕНЬ ГЛУБЖЕ УБИВАЕТ ОТНОСИТЕЛЬНУЮ ССЫЛКУ, И ТИХО.

    Так в этом дереве умерли восемь ссылок: `journal/x.md` верна из docs/, мертва
    из docs/findings_archive/. Починить их правкой уже нельзя - байты под sha1.
    Значит чинить надо ЗДЕСЬ, до хеширования: адрес переписывается, назначение
    остаётся тем же, расписка снимается с переписанного тела.
    """
    (repo / "docs" / "FINDINGS.md").write_bytes(LINKED)
    assert _run("--section", "ВЫВОД СО ССЫЛКАМИ", "--apply") == 0
    arch = _archive(repo).read_bytes().decode("utf-8")
    assert "[журнале](../journal/ночь.md#t-095)" in arch, arch
    assert "[уроках](../INFRA_LESSONS.md)" in arch, arch
    # ВНЕШНЕЕ И АБСОЛЮТНОЕ НЕ НАШЕ ДЕЛО - их «починка» была бы порчей
    assert "[сайт](https://example.com/journal/x.md)" in arch, arch
    assert "[корень](/abs/x.md)" in arch, arch


def test_the_receipt_matches_the_rerooted_body_not_the_original(repo):
    """Расписка обязана совпадать с ТЕМ, ЧТО ЗАПИСАНО. Иначе --verify краснеет
    сразу после собственного переноса, и проверка, кричащая всегда, равна нулю."""
    (repo / "docs" / "FINDINGS.md").write_bytes(LINKED)
    assert _run("--section", "ВЫВОД СО ССЫЛКАМИ", "--apply") == 0
    assert FR.cmd_verify(quiet=True) == 0


def test_archive_block_carries_an_explicit_anchor(repo):
    """Корешок обещает адрес `архив.md#f-xxxxxxxx`. Имя лежало ВНУТРИ
    HTML-комментария, из которого якоря не выходит, - отсюда 62 битые ссылки."""
    before = (repo / "docs" / "FINDINGS.md").read_bytes()
    section = [s for s in FR.parse(before) if s.heading
               and s.heading.startswith("СТАРЫЙ")][0]
    assert _run("--section", "СТАРЫЙ", "--apply") == 0
    arch = _archive(repo).read_bytes().decode("utf-8")
    assert ('<a id="%s"></a>' % section.fid) in arch, arch
    # ЯКОРЬ СТОИТ ПЕРЕД МАРКЕРОМ, А НЕ ПОСЛЕ: после маркера - улика под sha1
    assert arch.index('<a id="%s"></a>' % section.fid) < arch.index(
        "<!-- findings-archive id=%s" % section.fid)
    assert FR.extract_block(_archive(repo).read_bytes(), section.fid) == section.data


def test_reroot_is_a_no_op_when_the_depth_does_not_change():
    """Переезд в тот же каталог не обязан трогать НИ ОДНОГО байта."""
    body = "[a](journal/x.md) и [b](../y.md)\r\n".encode("utf-8")
    assert FR.reroot_links(body, "docs/FINDINGS.md", "docs/OTHER.md") == body


# ------------------- T-538: stubs of one day standing side by side are folded ---
def _merged_headings(text):
    return [ln for ln in text.splitlines() if ln.startswith("## ПЕРЕНЕСЕНО В АРХИВ")]


def test_two_sections_rotated_in_one_run_leave_one_merged_section(repo):
    """Without the fold in cmd_rotate the file would hold two stubs under two headings; with it, one section with two
    records. The records and the CRLF convention of the file survive, and --verify finds both blocks."""
    assert _run("--section", "СТАРЫЙ", "--section", "ПОМЕЧЕННЫЙ", "--apply") == 0
    after = (repo / "docs" / "FINDINGS.md").read_bytes()
    text = after.decode("utf-8")
    assert len(_merged_headings(text)) == 1, text
    assert len(FR._RE_STUB.findall(text)) == 2
    assert "СТАРЫЙ ВЫВОД (legacy)" in text and "ПОМЕЧЕННЫЙ КЛАПАНОМ" in text      # the topics still read from the file
    assert after.count(b"\n") == after.count(b"\r\n")
    assert _run("--verify") == 0


def test_a_later_rotation_of_the_same_day_joins_the_stub_already_there(repo):
    """The second run finds one stub of today beside the section it moves: they become one section of two."""
    assert _run("--section", "СТАРЫЙ", "--apply") == 0
    assert _merged_headings((repo / "docs" / "FINDINGS.md").read_text(encoding="utf-8")) == []   # a lone stub is left alone
    assert _run("--section", "ПОМЕЧЕННЫЙ", "--apply") == 0
    text = (repo / "docs" / "FINDINGS.md").read_text(encoding="utf-8")
    assert len(_merged_headings(text)) == 1 and len(FR._RE_STUB.findall(text)) == 2, text
    assert _run("--verify") == 0


def test_a_rotation_folds_only_its_own_day(repo):
    """Two older stubs side by side wait for an explicit findings_stub_merge --apply: a rotation rewrites only what it made."""
    import findings_stub_merge as merge
    data = (repo / "docs" / "FINDINGS.md").read_bytes()
    secs = FR.parse(data)
    older = [s for s in secs if s.heading and (s.heading.startswith("ЖИВОЙ") or s.heading.startswith("СТАРЫЙ"))]
    seeded, _moved = FR.rotate(data, secs, older, "docs/findings_archive/2026-10.md", "2020-01-01")
    (repo / "docs" / "FINDINGS.md").write_bytes(seeded)
    assert _run("--section", "ПОМЕЧЕННЫЙ", "--apply") == 0
    after = (repo / "docs" / "FINDINGS.md").read_bytes()
    assert _merged_headings(after.decode("utf-8")) == []                       # neither the old pair nor today's lone stub folded
    assert after.decode("utf-8").count("ПЕРЕНЕСЕНО В АРХИВ 2020-01-01") == 2
    assert [r.date for r in merge.adjacent_runs(after)] == ["2020-01-01"]      # the old pair is still there for --apply


def test_the_fold_is_skipped_not_forced_on_line_endings_it_cannot_keep(repo):
    """A file with mixed line endings is rotated as before: the fold refuses it and the plain stubs stand.
    (The LF line sits in the preamble, a section that stays: an LF line inside a rotated section would leave the file pure CRLF.)"""
    mixed = SAMPLE.replace("Преамбула.\r\n".encode("utf-8"), "Преамбула.\n".encode("utf-8"), 1)
    assert mixed != SAMPLE
    (repo / "docs" / "FINDINGS.md").write_bytes(mixed)
    assert _run("--section", "СТАРЫЙ", "--section", "ПОМЕЧЕННЫЙ", "--apply") == 0
    text = (repo / "docs" / "FINDINGS.md").read_text(encoding="utf-8")
    assert _merged_headings(text) == [] and len(FR._RE_STUB.findall(text)) == 2
    assert _run("--verify") == 0


def _make_mixed(repo):
    """Rotate СТАРЫЙ (a valid stub appears), then put a live finding under the stub's heading: the shape found on 06.10 (a stub left inside a
    section that later received live findings)."""
    assert _run("--section", "СТАРЫЙ", "--apply") == 0
    p = repo / "docs" / "FINDINGS.md"
    text = p.read_bytes().decode("utf-8")                            # bytes, not read_text: the sample is CRLF and a text read would fold it to LF
    head = "## СТАРЫЙ ВЫВОД (legacy)\r\n\r\n"
    assert text.count(head) == 1
    p.write_bytes(text.replace(head, head + "* **ЖИВОЙ ВЫВОД ПОД СТАРЫМ ЗАГОЛОВКОМ**\r\n  текст вывода\r\n\r\n", 1).encode("utf-8"))
    return p, text.encode("utf-8")                                   # the file now, and the file as it was right after the rotation (a PURE stub)


def test_a_stub_section_that_still_holds_live_findings_is_mixed(repo):
    """The property that blocked the rotation of a 14.8 KB section on 06.10: a pure stub and a pure live section are not mixed, the combination is."""
    p, pure_stub_file = _make_mixed(repo)
    secs = {s.heading: s for s in FR.parse(p.read_bytes()) if s.heading}
    assert secs["СТАРЫЙ ВЫВОД (legacy)"].mixed is True
    assert secs["СТАРЫЙ ВЫВОД (legacy)"].is_stub is True
    assert secs["ЖИВОЙ ВЫВОД"].mixed is False                      # live, no stub inside
    pure = FR.parse(pure_stub_file)                                 # the same stub BEFORE a live finding was put under it
    assert any(s.is_stub for s in pure) and not any(s.mixed for s in pure)
    assert not any(s.mixed for s in FR.parse(SAMPLE))
    live_with_findings = FR.parse("# F\n\n## ЖИВОЙ С ВЫВОДОМ\n\n* **ВЫВОД**\n  текст\n".encode("utf-8"))   # findings WITHOUT a stub are the normal live section
    assert [s.mixed for s in live_with_findings if s.heading] == [False]


def test_a_mixed_section_is_refused_with_the_recipe_and_the_file_is_untouched(repo, capsys):
    p, _ = _make_mixed(repo)
    before = p.read_bytes()
    with pytest.raises(SystemExit) as exc:
        _run("--section", "СТАРЫЙ", "--apply")
    msg = str(exc.value)
    assert "СМЕСЬ" in msg and "ПРЕЖНИЙ заголовок" in msg and "f-" in msg, msg           # the recipe and the stub's anchor are named
    assert "нет живого раздела" not in msg                                              # not the old, uninformative refusal
    assert p.read_bytes() == before
    with pytest.raises(SystemExit) as exc2:                                             # a name that matches nothing keeps the old message
        _run("--section", "ТАКОГО НЕТ", "--apply")
    assert "нет живого раздела" in str(exc2.value)


def test_the_listing_flags_a_mixed_section_and_verify_names_it_without_failing(repo, capsys):
    p, _ = _make_mixed(repo)
    capsys.readouterr()
    assert _run() == 0
    listing = capsys.readouterr().out
    assert "СМЕСЬ" in listing and "СТАРЫЙ ВЫВОД (legacy)" in listing
    assert _run("--verify") == 0                                                        # informational: nothing is lost
    out = capsys.readouterr().out
    assert "смесей корешка и живых выводов: 1" in out and "СМЕСЬ СТАРЫЙ ВЫВОД (legacy)" in out
    assert _run("--verify", "--quiet") == 0
    assert "СМЕСЬ" not in capsys.readouterr().out                                       # --quiet prints failures only
