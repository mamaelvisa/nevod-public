# -*- coding: utf-8 -*-
"""T-237: ферма - КЭШ локальной ленты, и джанитор обязан это знать.

06.09.2026: на /data фермы 158 ГБ, лента 118 после уборки, и 831 из 989
срезов (94 из 99 ГБ) лежали ещё и локально на D: с ТЕМ ЖЕ именем и хешем.
Имя среза - SYMBOL_from_to_HASH.parquet, хеш опознаёт байты, а префлайт
кампании досылает срез по сети при первом же прогоне, который его попросит.
Значит такой паркет на ферме стоит не «данные», а «одну пересылку», и при
нехватке диска сдавать нужно именно его - раньше, чем сайдкары живых окон
(T-219) и раньше, чем covered.

Что здесь закреплено (accept T-237):
  * копия есть локально - сдаётся; нет - остаётся (ферма была бы
    единственной копией);
  * подпись ЧЕЛОВЕКА не сдаётся никогда (решение человека не пересылается,
    в отличие от файла - круг «подписать-снести-скачать-отказать» 08.08);
    автоматический штамп «auto: ...» защитой не является;
  * окно живого воркера не трогается: файл открыт ИЛИ окно названо в
    командной строке живого процесса (между фолдами нога не держит ничего
    открытым и всё ещё работает на этом окне);
  * старейшие по atime первыми, и уборка останавливается ровно на цели по
    свободному месту: каждый сданный срез - чья-то будущая пересылка.

Проверки идут на ФЕЙКОВЫХ листингах: настоящей фермы тут нет, есть tmp_path,
который играет её ленту, и файл имён, который играет локальную.
"""

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time

import pytest

# Стережёт ПРИБОР, который удаляет файлы, - значит guard. Каждый прогон
# встроенного сметателя стоит ~3 с (psutil перечисляет открытые файлы всех
# python-процессов этой машины), поэтому на хуке остаются только четыре
# главные охраны и дешёвые проверки исходника; остальное помечено slow и
# идёт ночью.
pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GC_PATH = os.path.join(ROOT, "scripts", "cache_gc.py")

H = ["a" * 16, "b" * 16, "c" * 16, "d" * 16, "e" * 16]
BIG = 64 * 2 ** 20          # крупный файл: цель по месту меряется в байтах тома


def _module():
    spec = importlib.util.spec_from_file_location("cache_gc_t237", GC_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MOD = _module()
SCRIPT = MOD._REMOTE_SCRIPT


def _slice(d, sym="EURUSD", start="2024-01-01", end="2024-06-30", h=H[0],
           size=4096, age_days=10.0):
    """Один срез на «ферме»: паркет и его возраст по atime."""
    name = f"{sym}_{start}_{end}_{h}.parquet"
    p = d / name
    with open(p, "wb") as fh:
        fh.truncate(size)
    t = time.time() - age_days * 86400
    os.utime(p, (t, t))
    return name


def _names_file(d, names):
    p = d / "local_names.txt"
    p.write_text("\n".join(names) + ("\n" if names else ""), encoding="utf-8")
    return str(p)


def _run(cache_dir, names_path, apply=False, target_gb="999999999"):
    e = dict(os.environ)
    e.update(GC_SIDECAR_AGE_DAYS="7", GC_KEEP_SYMBOLS="", GC_DROP_SYMBOLS="",
             GC_TARGET_FREE_GB=str(target_gb),
             GC_LOCAL_NAMES=names_path or "")
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-", "1" if apply else "0",
         str(cache_dir), "farm-cache"],
        input=SCRIPT, capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=e, timeout=600)


# --- п.1: копия локально есть / нет --------------------------------------

def test_slice_with_a_local_twin_is_sold(tmp_path):
    name = _slice(tmp_path)
    r = _run(tmp_path, _names_file(tmp_path, [name]), apply=True)
    assert r.returncode == 0, r.stderr
    assert not (tmp_path / name).exists(), r.stdout
    assert "сдано 1 срезов" in r.stdout, r.stdout


def test_slice_without_a_local_twin_is_kept(tmp_path):
    """Ферма была бы ЕДИНСТВЕННОЙ копией - это уже не кэш, а данные."""
    twin = _slice(tmp_path, h=H[0])
    lonely = _slice(tmp_path, sym="AUDCAD", h=H[1])
    r = _run(tmp_path, _names_file(tmp_path, [twin]), apply=True)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / lonely).exists(), r.stdout
    assert not (tmp_path / twin).exists()
    assert "без локальной копии 1" in r.stdout, r.stdout


@pytest.mark.slow
def test_a_name_that_differs_only_by_hash_is_not_a_copy(tmp_path):
    """Хеш в имени и опознаёт байты: то же окно, другой хеш - другой файл."""
    farm = _slice(tmp_path, h=H[0])
    local_other = farm.replace(H[0], H[1])
    r = _run(tmp_path, _names_file(tmp_path, [local_other]), apply=True)
    assert (tmp_path / farm).exists(), r.stdout


# --- п.2: окно живого воркера --------------------------------------------

def test_open_file_keeps_the_window(tmp_path):
    name = _slice(tmp_path, h=H[0])
    other = _slice(tmp_path, sym="AUDCAD", h=H[1])
    holder = open(tmp_path / name, "rb")
    try:
        r = _run(tmp_path, _names_file(tmp_path, [name, other]), apply=True)
    finally:
        holder.close()
    assert r.returncode == 0, r.stderr
    assert (tmp_path / name).exists(), "открытый прямо сейчас срез сдан: " + r.stdout
    assert not (tmp_path / other).exists()
    assert "живых 1" in r.stdout, r.stdout


@pytest.mark.slow
def test_open_mmap_sidecar_keeps_the_window(tmp_path):
    """Воркер держит .npy, а не паркет - окно всё равно живое."""
    name = _slice(tmp_path, h=H[0])
    side = tmp_path / (name + ".times.npy")
    side.write_bytes(b"x" * 128)
    holder = open(side, "rb")
    try:
        r = _run(tmp_path, _names_file(tmp_path, [name]), apply=True)
    finally:
        holder.close()
    assert r.returncode == 0, r.stderr
    assert (tmp_path / name).exists(), r.stdout
    assert "живых 1" in r.stdout, r.stdout


@pytest.mark.slow
def test_window_named_in_a_live_command_line_is_kept(tmp_path):
    """Между фолдами нога не держит открытым НИЧЕГО и всё ещё жива: её окно
    названо в командной строке. Ловим настоящим живым процессом."""
    name = _slice(tmp_path, h=H[0])
    other = _slice(tmp_path, sym="AUDCAD", h=H[1])
    stem = name[:-len(".parquet")]
    child = subprocess.Popen([sys.executable, "-c",
                              "import sys, time; time.sleep(120)", stem])
    try:
        r = _run(tmp_path, _names_file(tmp_path, [name, other]), apply=True)
    finally:
        child.kill()
        child.wait(timeout=30)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / name).exists(), "окно живой командной строки сдано: " + r.stdout
    assert not (tmp_path / other).exists(), r.stdout


# --- подпись --------------------------------------------------------------

def test_human_signature_is_kept_and_an_auto_stamp_is_not(tmp_path):
    signed = _slice(tmp_path, sym="XAUUSD", h=H[0])
    auto = _slice(tmp_path, sym="AUDCAD", h=H[1])
    (tmp_path / (signed + ".quality.json")).write_text(
        json.dumps({"verified": True, "verified_by": "user"}), encoding="utf-8")
    (tmp_path / (auto + ".quality.json")).write_text(
        json.dumps({"verified": True,
                    "verified_by": "auto: every gap is a holiday closure"}),
        encoding="utf-8")
    r = _run(tmp_path, _names_file(tmp_path, [signed, auto]), apply=True)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / signed).exists(), "подписанное человеком сдано: " + r.stdout
    assert not (tmp_path / auto).exists(), "автоштамп защитой не является"
    assert "подписанных 1" in r.stdout, r.stdout


@pytest.mark.slow
def test_unreadable_quality_report_keeps_the_slice(tmp_path):
    name = _slice(tmp_path, h=H[0])
    (tmp_path / (name + ".quality.json")).write_text("{ это не json",
                                                     encoding="utf-8")
    r = _run(tmp_path, _names_file(tmp_path, [name]), apply=True)
    assert (tmp_path / name).exists(), r.stdout


# --- цель по месту и порядок ---------------------------------------------

@pytest.mark.slow
def test_target_already_met_sells_nothing(tmp_path):
    name = _slice(tmp_path, h=H[0])
    r = _run(tmp_path, _names_file(tmp_path, [name]), apply=True, target_gb="0")
    assert r.returncode == 0, r.stderr
    assert (tmp_path / name).exists(), "места хватает - платить пересылкой не за что"
    assert "БУДЕТ сдано 0" in r.stdout or "сдано 0 срезов" in r.stdout, r.stdout


@pytest.mark.slow
def test_oldest_atime_first_and_the_sweep_stops_at_the_target(tmp_path):
    """Четыре крупных среза, добрать надо заметно меньше их суммы: уходит
    ПРЕФИКС порядка по atime, самые холодные первыми, и уборка встаёт, не
    доходя до конца списка.

    Точное число сданных тут не закрепляется намеренно: цель считается от
    СВОБОДНОГО МЕСТА ТОМА, а том живой - между замером теста и замером
    уборщика на этой машине уходило до сотни МБ. Закрепляется свойство,
    которое от дрожания не зависит: сдан префикс, и не весь список."""
    order = [_slice(tmp_path, sym=s, h=h, size=4 * BIG, age_days=age)
             for s, h, age in (("EURUSD", H[0], 40.0), ("AUDCAD", H[1], 30.0),
                               ("GBPUSD", H[2], 20.0), ("NZDCAD", H[3], 10.0))]
    free = shutil.disk_usage(str(tmp_path)).free
    target_gb = (free + 250 * 2 ** 20) / 2 ** 30    # добрать ~250 МБ из 1024
    r = _run(tmp_path, _names_file(tmp_path, order), apply=False,
             target_gb=repr(target_gb))
    assert r.returncode == 0, r.stderr
    sold = [l.split("БУДЕТ сдан ")[1].split(" (")[0]
            for l in r.stdout.splitlines() if "БУДЕТ сдан " in l]
    assert 1 <= len(sold) < len(order), r.stdout
    assert sold == order[:len(sold)], r.stdout       # старейшие по atime первыми


# --- листинг: без него не трогаем ничего ---------------------------------

@pytest.mark.slow
def test_no_local_listing_touches_nothing(tmp_path):
    """Пустой или отсутствующий листинг = «нечего назвать возвратимым»."""
    name = _slice(tmp_path, h=H[0])
    for names_path in ("", str(tmp_path / "нет-такого.txt"),
                       _names_file(tmp_path, [])):
        r = _run(tmp_path, names_path, apply=True)
        assert r.returncode == 0, r.stderr
        assert (tmp_path / name).exists(), r.stdout
        assert "локального листинга нет" in r.stdout, r.stdout


# --- п.4: показ обязан назвать имя, ГБ и возраст по atime ----------------

@pytest.mark.slow
def test_dry_plan_prints_name_size_and_atime_age(tmp_path):
    name = _slice(tmp_path, h=H[0], size=BIG, age_days=33.0)
    r = _run(tmp_path, _names_file(tmp_path, [name]), apply=False)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / name).exists(), "показ ничего не удаляет"
    line = [l for l in r.stdout.splitlines() if "БУДЕТ сдан " in l]
    assert len(line) == 1, r.stdout
    assert name in line[0] and "0.06 ГБ" in line[0], line[0]
    assert re.search(r"atime 3[23]\.\d дн", line[0]), line[0]


@pytest.mark.slow
def test_plan_line_carries_no_unicode_math_glyph(tmp_path):
    """Правило проекта: рядом с цифрой только ASCII-математика."""
    name = _slice(tmp_path, h=H[0], size=BIG)
    r = _run(tmp_path, _names_file(tmp_path, [name]), apply=False)
    bad = set("−×≈≤≥÷")
    assert not (bad & set(r.stdout)), r.stdout


# --- локальная половина: имена и их отправка ------------------------------

def test_local_slice_names_walks_subdirs_and_skips_rates(tmp_path):
    flat = "EURUSD_2024-01-01_2024-06-30_%s.parquet" % H[0]
    nested = "AUDCAD_2022-06-01_2026-07-15_%s.parquet" % H[1]
    (tmp_path / flat).write_bytes(b"x")
    (tmp_path / (flat + ".sha256")).write_bytes(b"x")
    (tmp_path / ("GBPUSD_2024-01-01_2024-06-30_%s_rates.parquet" % H[2])).write_bytes(b"x")
    (tmp_path / "notaslice.parquet").write_bytes(b"x")
    sub = tmp_path / "AUDCAD"
    sub.mkdir()
    (sub / nested).write_bytes(b"x")
    (sub / "spec.json").write_bytes(b"{}")
    assert MOD.local_slice_names(str(tmp_path)) == {flat, nested}


def test_ship_local_names_goes_through_stdin_not_argv():
    """1000 имён - это ~60 КБ: файлом нормально, аргументом безрассудно."""
    seen = {}

    def runner(path, payload):
        seen["path"] = path
        seen["payload"] = payload

    MOD.ship_local_names({"b.parquet", "a.parquet"}, "/tmp/x.txt", runner=runner)
    assert seen["path"] == "/tmp/x.txt"
    assert seen["payload"] == "a.parquet\nb.parquet\n"   # отсортировано


def test_local_only_invocation_is_refused():
    """На этой машине лента - ОРИГИНАЛ; сдавать её некуда."""
    r = subprocess.run([sys.executable, "-X", "utf8", GC_PATH, "--farm-cache"],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=300, cwd=ROOT)
    assert r.returncode != 0
    assert "--remote" in (r.stderr + r.stdout)


def test_the_flag_exists_and_names_the_farm_as_a_cache():
    r = subprocess.run([sys.executable, "-X", "utf8", GC_PATH, "--help"],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=300, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    assert "--farm-cache" in r.stdout


# --- вызывающий -----------------------------------------------------------

def test_fleet_heal_sells_farm_copies_between_sidecars_and_covered():
    """Порядок рычагов - это цена сожаления: сайдкар живого окна пересобирается
    за 12 с, паркет с локальной копией стоит одной пересылки, covered дороже
    обоих. Инструмент, который никто не зовёт, - это отсутствующий инструмент."""
    src = open(os.path.join(ROOT, "scripts", "fleet_heal.py"),
               encoding="utf-8").read()
    i_un = src.find('("--unused-now",)')
    i_farm = src.find('("--farm-cache",)')
    i_cov = src.find('("--covered",)')
    assert 0 < i_un < i_farm < i_cov, "DISK_LOW: unused-now -> farm-cache -> covered"
    assert 'if s.name == "farm"' in src, \
        "--farm-cache только для фермы: локально лента - оригинал"


def test_embedded_script_still_parses():
    ast.parse(SCRIPT)
