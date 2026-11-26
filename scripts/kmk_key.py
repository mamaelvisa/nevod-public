#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ОДНО правило именования прогона камикадзе (T-202). Раньше их было три.

ЧТО БЫЛО. Имя строили три независимые копии, и за двое суток каждая разошлась
с остальными, причём МОЛЧА - ни одной ошибки, только тихое "card exists" или
тихий ноль:
  * scripts/xau_kamikaze.py - имя КАРТОЧКИ, оно же признак "уже посчитано";
  * scripts/kmk_launch.py   - имя ЛОГА, по которому идёт пропуск запущенного;
  * scripts/t199_screen.py  - имя, по которому судья ИЩЕТ карточку.
Цена: депозит `d3` схлопнул 300 и 341; тег окна кодировал только НАЧАЛО, и
годовое окно шумового пола совпало с четырёхлетним окном стадии 1 (окно опыта
утрачено); судья скрининга искал ключи с `_w2206` и `_p5_..._0`, которых
прогон не печатает, и докладывал "готово 0 из 12" при четырёх посчитанных.

ДВЕ ФУНКЦИИ, А НЕ ОДНА, И ЭТО НАРОЧНО. `card_key` даёт ПУСТОЙ тег окна для
окна по умолчанию (так названы все существующие карточки), `log_name` ставит
тег окна ВСЕГДА (так названы все существующие логи). Различие законное и
историческое; сводить их в одну строку значило бы переименовать тысячи файлов
ради красоты. Общего у них - ВСЕ остальные теги, и они теперь общие буквально.

ПОРЯДОК ТЕГОВ - ЧАСТЬ ПРАВИЛА, а не деталь оформления: он определяет имя, а по
имени идёт пропуск уже посчитанного. Менять порядок нельзя без переименования.

    from kmk_key import card_key, log_name
    card_key(symbol="EURGBP", step=None, tp=None, mult=4, dep=10000, ...)
"""
import argparse
import hashlib
import json
from datetime import datetime

#: Окно по умолчанию. Пустой тег сохранён ТОЛЬКО для него целиком - иначе
#: обесценились бы все существующие золотые и FX-карточки.
DEFAULT_FROM = datetime(2022, 6, 1)
DEFAULT_TO = datetime(2026, 7, 28)


def _win_tag(date_from, date_to, always: bool) -> str:
    """Тег окна. `always=False` - правило КАРТОЧКИ (пусто для умолчания),
    `always=True` - правило ЛОГА (тег есть всегда)."""
    if not always and date_from == DEFAULT_FROM and date_to == DEFAULT_TO:
        return ""
    tag = "_w%s" % _date_tag(date_from)
    if date_to != DEFAULT_TO:
        tag += "-%s" % _date_tag(date_to)
    return tag


def _date_tag(d) -> str:
    """%y%m for a month start - every existing name - and %y%m%d otherwise
    (T-504, rv-shared-4 H4): at month resolution 2022-06-01..2026-07-15 and
    2022-06-20..2026-07-13 shared one key, and xau_kamikaze skipped the second
    window as "card exists"."""
    return d.strftime("%y%m") if d.day == 1 else d.strftime("%y%m%d")


def _num(x) -> str:
    """An exact number for a tag: an integral value as before (%d), anything
    else in full - int() turned pause 0.5 h into _ph0 and deposit 341.7 into
    d341x (rv-shared-4 H4)."""
    x = float(x)
    return "%d" % int(x) if x == int(x) else "%.10g" % x


def _dep_tag(dep: float) -> str:
    """Депозит. Круглые сотни держат прежний вид (совместимость с золотыми
    карточками), некруглые пишутся полными долларами с суффиксом x - иначе
    d{dep/100} схлопывает 300 и 341 в один `d3` (замер 02.09)."""
    return ("d%d" % int(dep / 100)) if dep >= 100 and dep % 100 == 0 \
        else "d%sx" % _num(dep)


def _tail(max_orders=None, leverage=500, mask=None, ml2=None, guard_pct=None,
          daily_close=None, pause_hours=0.0, step_scale=None, lots=0.01,
          mult_start=None, mult_stop=None, tp_scale=None, max_lot=10000.0,
          base_card=None) -> str:
    """Хвост из осей - ОБЩИЙ для карточки и лога. Порядок фиксирован."""
    out = ""
    out += ("_k%s" % max_orders) if max_orders else ""
    out += ("_lev%s" % leverage) if leverage != 500 else ""
    if mask:
        out += "_m" + hashlib.md5(
            json.dumps(mask, sort_keys=True).encode()).hexdigest()[:6]
    out += ("_p" + "_".join("%g" % x for x in ml2)) if ml2 else ""
    out += ("_g%g" % guard_pct) if guard_pct else ""
    # КАЖДАЯ РУЧКА, МЕНЯЮЩАЯ РЕЗУЛЬТАТ, ОБЯЗАНА МЕНЯТЬ КЛЮЧ: --daily-close
    # добавили без тега, и первый же прогон столкнулся с простой карточкой той
    # же геометрии - "card exists", ничего не посчитано, ошибки нет (06.08).
    out += ("_dc%s" % daily_close) if daily_close is not None else ""
    out += ("_ph%s" % _num(pause_hours)) if pause_hours and pause_hours > 0 else ""
    out += ("_ss%g" % step_scale) if step_scale else ""
    out += ("_lot%g" % lots) if lots != 0.01 else ""
    out += ("_msta%d" % int(mult_start)) if mult_start else ""
    out += ("_msto%d" % int(mult_stop)) if mult_stop is not None else ""
    out += ("_ts%g" % tp_scale) if tp_scale else ""
    out += ("_mlot%g" % max_lot) if max_lot != 10000.0 else ""
    # БАЗОВАЯ КАРТОЧКА (T-504, rv-shared-4 H5): --base-card задаёт ВСЮ базовую
    # геометрию FX (шаг, тейк, лоты по сторонам), а слота в ключе не было -
    # после смены чемпиона прогон печатал "card exists" на старой геометрии.
    # Хвостом в конце, чтобы все имена без базы остались прежними.
    if base_card is not None:
        out += "_b" + _base_tag(base_card)
    return out


def _base_tag(base_card) -> str:
    """6 hex of the base card: its CONFIG when a dict is given (what the run
    actually uses), else the id/path text as given."""
    if isinstance(base_card, dict):
        blob = json.dumps(base_card, sort_keys=True, default=str)
    else:
        blob = str(base_card)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:6]


def _head(symbol, step, tp, mult, dep) -> str:
    sym = "" if symbol == "XAUUSD" else "%s_" % symbol
    st = "C" if step is None else str(step)
    tpv = "C" if tp is None else str(tp)
    return "%sst%s_ml%g_tp%s_%s" % (sym, st, mult, tpv, _dep_tag(dep))


def card_key(symbol, step, tp, mult, dep, date_from=DEFAULT_FROM,
             date_to=DEFAULT_TO, **tail) -> str:
    """Имя КАРТОЧКИ: тег окна пуст для окна по умолчанию."""
    return (_head(symbol, step, tp, mult, dep)
            + _win_tag(date_from, date_to, always=False) + _tail(**tail))


def log_name(symbol, step, tp, mult, dep, date_from=DEFAULT_FROM,
             date_to=DEFAULT_TO, **tail) -> str:
    """Имя ЛОГА на ферме: тег окна есть ВСЕГДА."""
    return (_head(symbol, step, tp, mult, dep)
            + _win_tag(date_from, date_to, always=True) + _tail(**tail))


# --- дифференциальная самопроверка ------------------------------------------
def _reference_card_key(symbol, step, tp, mult, dep, date_from, date_to,
                        max_orders, leverage, mask, ml2, guard_pct,
                        daily_close, pause_hours, step_scale, lots,
                        mult_start, mult_stop, tp_scale, max_lot) -> str:
    """ДОСЛОВНАЯ копия правила из xau_kamikaze на 03.09.2026.

    Существует только для самопроверки: рефакторинг доказывается СРАВНЕНИЕМ с
    прежним кодом на переборе, а не обещанием "я перенёс аккуратно". Трогать
    её нельзя - она эталон, а не вторая реализация."""
    _dflt = (date_from == datetime(2022, 6, 1)
             and date_to == datetime(2026, 7, 28))
    wtag = "" if _dflt else (
        f"_w{date_from:%y%m}"
        + ("" if date_to == datetime(2026, 7, 28) else f"-{date_to:%y%m}"))
    ktag = f"_k{max_orders}" if max_orders else ""
    ltag = f"_lev{leverage}" if leverage != 500 else ""
    mtag = ""
    if mask:
        mtag = "_m" + hashlib.md5(
            json.dumps(mask, sort_keys=True).encode()).hexdigest()[:6]
    ptag = ("_p" + "_".join(f"{x:g}" for x in ml2)) if ml2 else ""
    gtag = f"_g{guard_pct:g}" if guard_pct else ""
    dtag = f"_dc{daily_close}" if daily_close is not None else ""
    htag = f"_ph{int(pause_hours)}" if pause_hours > 0 else ""
    sstag = f"_ss{step_scale:g}" if step_scale else ""
    lottag = f"_lot{lots:g}" if lots != 0.01 else ""
    mstag = f"_msta{int(mult_start)}" if mult_start else ""
    mptag = f"_msto{int(mult_stop)}" if mult_stop is not None else ""
    tstag = f"_ts{tp_scale:g}" if tp_scale else ""
    mltag = f"_mlot{max_lot:g}" if max_lot != 10_000.0 else ""
    _st = "C" if step is None else str(step)
    _tp = "C" if tp is None else str(tp)
    _sym = "" if symbol == "XAUUSD" else f"{symbol}_"
    _d = (f"d{int(dep / 100)}" if dep >= 100 and dep % 100 == 0
          else f"d{int(dep)}x")
    return (f"{_sym}st{_st}_ml{mult:g}_tp{_tp}_{_d}"
            f"{wtag}{ktag}{ltag}{mtag}{ptag}{gtag}{dtag}{htag}{sstag}"
            f"{lottag}{mstag}{mptag}{tstag}{mltag}")


def _sweep():
    """Перебор по ВСЕМ осям, каждая в двух-трёх значениях включая умолчание."""
    import itertools
    axes = dict(
        symbol=["XAUUSD", "EURGBP"], step=[None, 150], tp=[None, 95],
        mult=[4, 18.5], dep=[10000.0, 341.0, 300.0],
        date_from=[DEFAULT_FROM, datetime(2023, 6, 1)],
        date_to=[DEFAULT_TO, datetime(2024, 6, 1)],
        max_orders=[None, 3], leverage=[500, 40], mask=[None, {"a": 1}],
        ml2=[None, (5, -0.05, 0)], guard_pct=[None, 2.5],
        daily_close=[None, 17], pause_hours=[0.0, 24.0],
        step_scale=[None, 0.5], lots=[0.01, 0.02],
        mult_start=[None, 4], mult_stop=[None, 3],
        tp_scale=[None, 0.5], max_lot=[10000.0, 25.0])
    keys = list(axes)
    # полный декартов перебор - это 2^18, поэтому идём по ОДНОЙ оси за раз от
    # базы, плюс несколько случайных сочетаний: так покрыт каждый тег и
    # проверено, что теги не мешают друг другу.
    base = {k: v[0] for k, v in axes.items()}
    yield dict(base)
    for k in keys:
        for v in axes[k][1:]:
            yield dict(base, **{k: v})
    import random
    rnd = random.Random(20260903)
    for _ in range(400):
        yield {k: rnd.choice(v) for k, v in axes.items()}


def self_test() -> int:
    n = 0
    for p in _sweep():
        got = card_key(**p)
        want = _reference_card_key(**p)
        assert got == want, "РАСХОЖДЕНИЕ:\n  вынесенное %s\n  эталон     %s\n  %r" % (
            got, want, p)
        n += 1
    # ЛОГ отличается ТОЛЬКО тегом окна и только на окне по умолчанию
    d = dict(symbol="EURGBP", step=None, tp=None, mult=4, dep=10000.0)
    assert card_key(**d) == "EURGBP_stC_ml4_tpC_d100"
    assert log_name(**d) == "EURGBP_stC_ml4_tpC_d100_w2206"
    d2 = dict(d, date_to=datetime(2023, 6, 1))
    assert card_key(**d2) == "EURGBP_stC_ml4_tpC_d100_w2206-2306"
    assert log_name(**d2) == "EURGBP_stC_ml4_tpC_d100_w2206-2306"
    # имена ЖИВЫХ карточек, взятые из run_catalog 03.09 - файл в файл
    real = {
        "EURGBP_stC_ml4_tpC_d25_ph24_ss1_msta2_ts1_mlot25":
            dict(symbol="EURGBP", step=None, tp=None, mult=4, dep=2500.0,
                 pause_hours=24.0, step_scale=1.0, mult_start=2, tp_scale=1.0,
                 max_lot=25.0),
        "EURGBP_stC_ml4_tpC_d100_w2501-2502_ss0.5":
            dict(symbol="EURGBP", step=None, tp=None, mult=4, dep=10000.0,
                 date_from=datetime(2025, 1, 1), date_to=datetime(2025, 2, 1),
                 step_scale=0.5),
        "st150_ml3_tp95_d100_k1":
            dict(symbol="XAUUSD", step=150, tp=95, mult=3, dep=10000.0,
                 max_orders=1),
    }
    for name, p in real.items():
        assert card_key(**p) == name, (card_key(**p), name)
    print("самопроверка kmk_key: OK (%d сочетаний сошлись с эталоном дословно; "
          "лог и карточка расходятся ТОЛЬКО тегом окна по умолчанию; три "
          "настоящих имени из каталога воспроизведены файл в файл)" % n)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    print("модуль-правило; смотреть --self-test и вызывающих "
          "(xau_kamikaze, kmk_launch, t199_screen)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
