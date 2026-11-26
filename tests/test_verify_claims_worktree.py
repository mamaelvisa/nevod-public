# -*- coding: utf-8 -*-
"""Сверка утверждений под git worktree: улика под .gitignore живёт не здесь.

ЗАЧЕМ (2026-08-16). run_catalog/ и logs/ лежат под .gitignore, поэтому в
worktree их физически нет - а харнес этого репозитория worktree создаёт сам.
check_path резолвил путь относительно ТЕКУЩЕГО дерева и объявлял шесть живых
ссылок docs/FINDINGS.md несуществующими. Pre-commit вставал, причина была
нечинимой изнутри worktree, и единственным выходом оставался --no-verify -
ровно те ложные ворота, про которые preflight.check_sizes() уже писал.

Вторая редакция (T-081): кэш найденного дерева ключуется по ROOT, и тесты
больше НЕ трогают приватных глобалей - деревья здесь НАСТОЯЩИЕ (git init +
git worktree add), поэтому путь определения проверяется там, где ответ
известен заранее, а не на живом репозитории, где его нельзя утверждать.

Пришиты оба конца, и второй важнее: запасной путь обязан находить живое и
обязан по-прежнему ронять выдуманное. Послабление, переставшее ловить
настоящую битую ссылку, было бы хуже исходной беды - оно молчит.
"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import verify_claims as VC  # noqa: E402


def _git(cwd, *args):
    # `git -C` does NOT override GIT_DIR / GIT_INDEX_FILE, which git exports into hooks: without this scrub the temp repos of
    # this fixture were the REAL (or any hook's) repository - config, commits, worktrees (cloud audit of the self-tests, 29.09,
    # finding 1; the same defect broke the main repo's config twice that day in cloud_tasks)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    p = subprocess.run(["git", "-C", str(cwd)] + list(args),
                       capture_output=True, text=True, encoding="utf-8", env=env)
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


@pytest.fixture()
def pair(tmp_path):
    """Настоящая пара: основное дерево с уликами + пустой worktree от него."""
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-q")
    _git(main, "config", "user.email", "t@t")
    _git(main, "config", "user.name", "t")
    _git(main, "commit", "--allow-empty", "-q", "-m", "seed")
    _git(main, "worktree", "add", "-q", str(tmp_path / "wt"))
    # улики: существуют только в основном дереве, git их не отслеживает -
    # ровно судьба run_catalog/ и logs/ под .gitignore
    (main / "run_catalog" / "CAMPAIGN").mkdir(parents=True)
    (main / "logs").mkdir()
    (main / "logs" / "fleet.log").write_text("строка\nвторая\n", encoding="utf-8")
    return main, tmp_path / "wt"


def _use(monkeypatch, tree):
    monkeypatch.setattr(VC, "ROOT", str(tree))


# ------------------------------------------------- путь определения --------
def test_worktree_finds_its_main_tree(pair, monkeypatch):
    main, wt = pair
    _use(monkeypatch, wt)
    found = VC.main_worktree()
    assert found is not None and os.path.samefile(found, main)


def test_the_main_tree_itself_has_no_fallback(pair, monkeypatch):
    main, _ = pair
    _use(monkeypatch, main)
    assert VC.main_worktree() is None


def test_cache_is_keyed_by_root_two_roots_two_answers(pair, monkeypatch):
    """Приёмка T-081: смена ROOT в ОДНОМ процессе меняет ответ, и ни одна
    приватная глобаль не тронута. Первая редакция вернула бы здесь ответ
    первого дерева оба раза."""
    main, wt = pair
    _use(monkeypatch, wt)
    first = VC.main_worktree()
    _use(monkeypatch, main)
    second = VC.main_worktree()
    assert first is not None and os.path.samefile(first, main)
    assert second is None


# ------------------------------------------------------ разрешение --------
def test_a_directory_only_in_the_main_tree_resolves(pair, monkeypatch):
    _, wt = pair
    _use(monkeypatch, wt)
    c = VC.check_path("run_catalog/CAMPAIGN")
    assert c.verdict == VC.OK
    # и ГОВОРИТ, где нашёл: молчаливое разрешение скрыло бы, что здесь улики нет
    assert "основном дереве" in c.note


def test_a_file_only_in_the_main_tree_resolves(pair, monkeypatch):
    _, wt = pair
    _use(monkeypatch, wt)
    assert VC.check_path("logs/fleet.log").verdict == VC.OK


def test_file_line_honours_the_same_fallback(pair, monkeypatch):
    """file:line - отдельный проход, и он обязан жить по тому же правилу."""
    _, wt = pair
    _use(monkeypatch, wt)
    assert VC.check_fileline("logs/fleet.log", "2").verdict == VC.OK
    # за концом файла - по-прежнему сбой, счёт строк идёт по НАЙДЕННОМУ файлу
    assert VC.check_fileline("logs/fleet.log", "99").verdict == VC.BAD


def test_a_path_in_neither_tree_still_fails(pair, monkeypatch):
    """Главный тест файла: запас не должен превращаться в амнистию."""
    _, wt = pair
    _use(monkeypatch, wt)
    assert VC.check_path("run_catalog/ТАКОГО_НЕТ_НИГДЕ").verdict == VC.BAD


def test_resolution_in_the_main_tree_needs_no_note(pair, monkeypatch):
    main, _ = pair
    _use(monkeypatch, main)
    c = VC.check_path("run_catalog/CAMPAIGN")
    assert c.verdict == VC.OK and "основном дереве" not in c.note


# ------------------------------------------------------------- цена --------
def test_git_is_asked_once_per_tree_not_once_per_link(pair, monkeypatch):
    """Приёмка T-081, вторая половина: число вызовов git не растёт с числом
    ссылок. 50 промахов подряд - один rev-parse."""
    _, wt = pair
    _use(monkeypatch, wt)
    calls = []
    real = VC._git

    def counting(args):
        calls.append(args[0])
        return real(args)

    monkeypatch.setattr(VC, "_git", counting)
    for i in range(50):
        VC.check_path(f"run_catalog/НЕТ_{i}")
    assert calls.count("rev-parse") <= 1


# ------------------------------------------------------ живой репозиторий --
def test_findings_resolves_completely_in_this_tree():
    """Приёмка ложных ворот: в ЛЮБОМ дереве ссылки FINDINGS разрешаются."""
    with open(os.path.join(ROOT, "docs", "FINDINGS.md"), encoding="utf-8") as f:
        claims, _ = VC.collect(f.read())
    bad = [c.text for c in claims if c.verdict == VC.BAD]
    assert not bad, bad
