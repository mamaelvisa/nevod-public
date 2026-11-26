# -*- coding: utf-8 -*-
"""Сжиматель каталогов обязан видеть карточки марафона, а не только карточки кампаний.

НАЙДЕНО УТРОМ 14.09.2026. Драйвер марафона честно зовёт scripts/catalog_gzip.py после
КАЖДОЙ ноги с 08.09 - и тот столь же честно отвечает "0 каталогов, 0 карточек", потому что
его образец имени ждёт СИМВОЛ_..._хэш.json, а марафон кладёт карточку по дате старта:
d20220601.json. Ни ошибки, ни предупреждения - просто ноль работы.

ЦЕНА МОЛЧАНИЯ: 18 009 карточек в 48 каталогах лежали несжатыми с восьмого сентября.

ПОПРАВКА К СВОЕМУ ЖЕ ЧИСЛУ, СДЕЛАННАЯ ЧЕРЕЗ ЧАС (14.09). Сперва я написал '6.0 ГБ
занятыми зря' по выводу du и ждал, что диск вернёт около пяти гигабайт. Диск вернул
один, и причина оказалась в том, что у каталога run_catalog стоит атрибут NTFS
Compressed: файловая система И ТАК сжимала карточки. Замер на живых каталогах:
простые .json дают 2.7-3.1 к 1, а .json.gz всего 1.1 к 1 (сжатое второй раз не жмётся).
ЧЕСТНЫЙ СЧЁТ: было 15.79 ГБ видимых и около 5.4 на диске, стало 3.00 видимых и около
2.7 на диске - выигрыш около 2.7 ГБ, а не 12.8. Это ровно та ловушка, про которую
правило говорит 'ВЫЧИСЛЕННОЕ число, принятое за измеренное': видимый размер файла на
томе со сжатием не равен занятому месту, и du про это не знает.
ЦЕННОСТЬ ПРАВКИ ОТ ЭТОГО НЕ ИСЧЕЗАЕТ (карточки проекта с 06.09 живут в .gz, и драйвер
зовёт сжиматель осознанно), но у неё есть и цена: gz распаковывает питон на каждое
чтение, а NTFS распаковывал ядром и бесплатно.

Это ровно тот класс, про который в конституции сказано: инструмент, который существует и
даже вызывается, но не делает работы, - это то же самое, что его отсутствие, только хуже,
потому что в журнале он выглядит выполненным.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import catalog_gzip as g                                          # noqa: E402


def test_marathon_card_is_a_card():
    """ГЛАВНОЕ: имя по дате старта - это карточка."""
    assert g.is_card_file("d20220601.json")
    assert g.is_card_file("d20261231.json")


def test_campaign_card_still_is_a_card():
    assert g.is_card_file("AUDCAD_NA_NA_NA_BS_90ca23f6.json")
    assert g.is_card_file("EURUSD_v4_ref_0ea6673f.json")


def test_the_pattern_did_not_become_a_sieve():
    """Расширение не должно тащить в сжатие всё подряд."""
    assert not g.is_card_file("registry.sqlite3")
    assert not g.is_card_file("d2022.json"), "короткая дата - не карточка"
    assert not g.is_card_file("d202206011.json"), "длинная дата - не карточка"
    assert not g.is_card_file("dump.json")
    assert not g.is_card_file("spec.json")
    assert not g.is_card_file("d20220601.txt")


def test_already_compressed_is_not_taken_again():
    assert not g.is_card_file("d20220601.json.gz")
    assert not g.is_card_file("AUDCAD_NA_NA_NA_BS_90ca23f6.json.gz")


def test_certificates_and_corrupt_are_still_refused():
    """Старые исключения не должны пасть жертвой расширения."""
    assert not g.is_card_file("AUDCAD_NA_NA_NA_BS_90ca23f6.cert.json")
    assert not g.is_card_file("d20220601.cert.json")
    assert not g.is_card_file("AUDCAD_x_90ca23f6.corrupt-1.json")


def test_the_plan_finds_a_real_marathon_catalog():
    """Сквозная проверка на настоящем каталоге, если он есть в дереве."""
    cat = os.path.join(ROOT, "run_catalog", "T260_DAILY_AUDCAD_M24")
    if not os.path.isdir(cat):
        return                      # корпуса нет в этом дереве - проверять нечего
    names = [n for n in os.listdir(cat) if g.is_card_file(n)]
    if not [n for n in os.listdir(cat) if n.endswith(".json")]:
        return                      # уже сжат целиком
    assert names, "в каталоге марафона не нашлось ни одной карточки - образец снова слеп"
