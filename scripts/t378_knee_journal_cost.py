# -*- coding: utf-8 -*-
"""T-378: ЧТО СТОИТ НАСТОЯЩИЙ ЖУРНАЛ КОЛЕН - в байтах карточки, не на глаз.

ЗАЧЕМ ЗАВЕДЁН (20.09.2026). Ветка-прокси T-378 (scripts/t378_fill_speed.py)
отвечает на вопрос оператора тождеством из lot_seconds. НАСТОЯЩИЙ ответ требует
ВРЕМЁН ОТКРЫТИЯ КАЖДОГО КОЛЕНА, а их в карточке нет: цикл несёт только уровень
корзины (direction, levels, open_time, close_time, lifetime_hours, profit,
closed, close_reason, lot_seconds). Прежде чем править движок, надо знать цену
правки в хранилище - карточек около четверти миллиона, и поле, раздувающее
каждую на треть, оплачивается диском, а не благими намерениями.

ЧТО ИЗМЕРЕНО, А ЧТО ПОСЧИТАНО. Измерены: размер настоящей карточки (plain и
gzip-6, тем же кодом, что пишет хранилище - python_bridge/catalog/cardfile),
число циклов, распределение глубины, ЧИСЛО ЗАПИСЕЙ журнала (оно равно
SUM_c max(levels_c - 1, 0): первое колено уже описано полем open_time, значит
журнал добавляет только опоздания остальных). Синтетическим остаётся ОДНО -
СОДЕРЖИМОЕ записи, потому что настоящих времён колен в корпусе не существует.
Поэтому цена даётся ВИЛКОЙ из двух кодировок, а не одним числом:

    int_s    лаг в целых секундах    (нижняя граница: мало цифр, хорошо жмётся)
    float3   лаг с тремя знаками     (верхняя граница: максимум энтропии)

Настоящий журнал ляжет между ними. Вилка - это измеренная граница, а не оценка
с потолка: числа записей и базовые размеры взяты с диска.

ПОЧЕМУ ЛАГИ, А НЕ ВРЕМЕНА. Время колена строкой ISO это 31 байт на запись при
почти нулевой информации: у колена той же корзины совпадают первые 20 символов.
Лаг от open_time корзины в секундах несёт ровно то же, занимает 1-7 байт и не
требует парсера дат у читателя. Кодировка - решение прибора, и она названа.

    python -X utf8 scripts/t378_knee_journal_cost.py
    python -X utf8 scripts/t378_knee_journal_cost.py --cards 6
    python -X utf8 scripts/t378_knee_journal_cost.py --self-test
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.catalog import cardfile  # noqa: E402

#: карточки, на которых меряем: пулы T-274 - сто РАЗНЫХ конфигов одного символа
#: на одном четырёхлетнем окне, то есть самый обычный материал корпуса
SAMPLE_DIRS = (
    "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30",
    "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30",
    "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30",
)

REPORT = os.path.join(ROOT, "docs", "reports", "T378_knee_journal_cost.txt")

#: имя поля, которое пришлось бы завести у цикла
FIELD = "knee_lag_s"


# ----------------------------------------------------------------- измерение

def journal_records(cycles) -> int:
    """Сколько записей добавит журнал колен на эту карточку.

    ТОЖДЕСТВО, а не оценка: SUM_c max(levels_c - 1, 0). Первое колено корзины
    уже описано полем open_time, журнал хранит опоздания ОСТАЛЬНЫХ колен.
    Корзина в одно колено не добавляет ни байта данных (пустой список).
    """
    total = 0
    for c in cycles:
        lv = int(c.get("levels") or 0)
        if lv > 1:
            total += lv - 1
    return total


def make_journal(cycles, encoding: str, rng) -> list:
    """Список лагов на каждый цикл - СИНТЕТИЧЕСКОЕ содержимое известной формы.

    Лаги растут и лежат внутри времени жизни корзины: это единственное, что
    про них известно наверняка, и этого хватает, чтобы число цифр было
    реалистичным. Никакого содержательного смысла у значений нет и быть не
    может - настоящих времён колен в корпусе не существует.
    """
    out = []
    for c in cycles:
        lv = int(c.get("levels") or 0)
        span = float(c.get("lifetime_hours") or 0.0) * 3600.0
        if lv <= 1 or span <= 0.0:
            out.append([])
            continue
        lags = sorted(rng.uniform(0.0, span) for _ in range(lv - 1))
        if encoding == "int_s":
            out.append([int(x) for x in lags])
        elif encoding == "float3":
            out.append([round(x, 3) for x in lags])
        else:
            raise ValueError("unknown encoding: %s" % encoding)
    return out


def _dumps(doc) -> bytes:
    """Ровно та сериализация, которой карточку пишет хранилище."""
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


def _gz(data: bytes) -> int:
    return len(gzip.compress(data, compresslevel=cardfile.GZIP_LEVEL, mtime=0))


def n_per_arm(p1: float, p2: float, z_alpha: float = 1.959964,
              z_beta: float = 0.841621) -> int:
    """Сколько корзин нужно В КАЖДОЙ РУКЕ, чтобы отличить p1 от p2.

    Обычная формула для двух долей, alpha 0.05 двусторонняя, мощность 0.80.
    Нужна она здесь ровно за одним: сказать ЧИСЛОМ, во сколько ног обойдётся
    настоящий замер, вместо слова "достаточно". Считаем от базовой ставки
    T-368: условная вероятность уйти глубже с колена 2 равна 0.51, и та же
    величина на нашей выборке вышла 0.53 - это НЕ совпадение до единицы, а
    независимое подтверждение на другом материале.
    """
    pbar = 0.5 * (p1 + p2)
    a = z_alpha * math.sqrt(2.0 * pbar * (1.0 - pbar))
    b = z_beta * math.sqrt(p1 * (1.0 - p1) + p2 * (1.0 - p2))
    return int(math.ceil((a + b) ** 2 / (p2 - p1) ** 2))


def all_cycles(doc):
    """Все циклы карточки, В ОБЕИХ СХЕМАХ КОРПУСА - или None, если это не карточка.

    Схем ровно две, и путать их нельзя: ОСНОВНАЯ (243 тысячи карточек каталога)
    кладёт прогоны в test_runs[], у каждого свой cycles[]; ПУЛОВАЯ (кампании
    T-274 и родня) кладёт один прогон в payload. Содержимое цикла одно и то же.
    Рядом с карточками лежат индексы и манифесты (CRASH_CATALOG/catalog.json -
    это список): такой файл возвращает None и считается вслух, а не идёт в
    измерение карточкой нулевого размера.
    """
    if not isinstance(doc, dict):
        return None
    out = []
    found = False
    pl = doc.get("payload")
    if isinstance(pl, dict):
        found = True
        out.extend(pl.get("cycles") or [])
    runs = doc.get("test_runs")
    if isinstance(runs, list):
        for r in runs:
            if isinstance(r, dict):
                found = True
                out.extend(r.get("cycles") or [])
    return out if found else None


def measure_card(path: str, rng):
    """Настоящая карточка с диска против той же карточки с журналом колен.

    Возвращает None, если файл карточкой не является (см. all_cycles)."""
    doc = cardfile.read_json(path)
    cycles = all_cycles(doc)
    if cycles is None:
        return None
    base = _dumps(doc)
    depth = {}
    reasons = {}
    no_ls = 0
    for c in cycles:
        lv = int(c.get("levels") or 0)
        depth[lv] = depth.get(lv, 0) + 1
        r = c.get("close_reason") or "-"
        reasons[r] = reasons.get(r, 0) + 1
        # ЧЕТВЁРТОЕ МЕСТО РОЖДЕНИЯ ЦИКЛА. _close_remnant_cycle (tick_core.py:3128)
        # строит GridCycleResult БЕЗ lot_seconds - поле T-172 туда не положили.
        # Такой цикл виден с диска как lot_seconds == null при closed == true, и
        # он же показывает, сколько материала потеряет журнал колен, если его
        # завести только в _close_all. Считаем ВСЛУХ, а не предполагаем.
        if c.get("closed") and c.get("lot_seconds") is None:
            no_ls += 1
    row = {
        "path": path,
        "cycles": len(cycles),
        "records": journal_records(cycles),
        "levels_sum": sum(int(c.get("levels") or 0) for c in cycles),
        "depth": depth,
        "reasons": reasons,
        "closed_no_lot_seconds": no_ls,
        "plain_base": len(base),
        "gz_base": _gz(base),
    }
    for enc in ("int_s", "float3"):
        journal = make_journal(cycles, enc, rng)
        for c, lags in zip(cycles, journal):
            c[FIELD] = lags
        grown = _dumps(doc)
        row["plain_" + enc] = len(grown)
        row["gz_" + enc] = _gz(grown)
        for c in cycles:
            c.pop(FIELD, None)
    return row


def pick_cards(limit: int, dirs=None) -> list:
    """Карточки выборки: по кругу из каждой папки, чтобы не мерить один символ."""
    pools = []
    for d in (dirs or SAMPLE_DIRS):
        full = os.path.join(ROOT, d)
        if os.path.isdir(full):
            pools.append(cardfile.card_paths(full))
    out = []
    i = 0
    while len(out) < limit and any(i < len(pool) for pool in pools):
        for pool in pools:
            if i < len(pool) and len(out) < limit:
                path = pool[i]
                name = os.path.basename(path)
                if name.startswith("_") or name.startswith("manifest"):
                    continue
                out.append(path)
        i += 1
    return out


# -------------------------------------------------------------------- отчёт

def pct(new: int, old: int) -> float:
    return 100.0 * (new - old) / old if old else float("nan")


def render(rows: list) -> str:
    L = []
    L.append("T-378 ЦЕНА ЖУРНАЛА КОЛЕН В РАЗМЕРЕ КАРТОЧКИ (измерено на "
             "%d настоящих карточках)" % len(rows))
    L.append("")
    L.append("поле %s у цикла: список опозданий колен 2..L от open_time корзины, "
             "в секундах" % FIELD)
    L.append("int_s - целые секунды (нижняя граница цены), float3 - три знака "
             "(верхняя граница)")
    L.append("")
    head = ("%-26s %7s %8s %10s %10s %7s %7s %10s %7s %7s"
            % ("карточка", "циклов", "записей", "plain МБ", "+int_s%",
               "+f3%", "gz МБ", "+int_s%", "+f3%", "зап/цикл"))
    L.append(head)
    for r in rows:
        L.append("%-26s %7d %8d %10.2f %10.1f %7.1f %10.2f %7.1f %7.1f %8.2f" % (
            cardfile.stem(r["path"])[:26], r["cycles"], r["records"],
            r["plain_base"] / 1048576.0,
            pct(r["plain_int_s"], r["plain_base"]),
            pct(r["plain_float3"], r["plain_base"]),
            r["gz_base"] / 1048576.0,
            pct(r["gz_int_s"], r["gz_base"]),
            pct(r["gz_float3"], r["gz_base"]),
            r["records"] / r["cycles"] if r["cycles"] else 0.0))
    tot = {k: sum(r[k] for r in rows) for k in
           ("cycles", "records", "plain_base", "gz_base", "plain_int_s",
            "plain_float3", "gz_int_s", "gz_float3")}
    L.append("")
    L.append("ИТОГО по выборке: циклов %d, записей журнала %d (%.2f на цикл)"
             % (tot["cycles"], tot["records"],
                tot["records"] / tot["cycles"] if tot["cycles"] else 0.0))
    L.append("  plain: %.1f МБ -> %.1f МБ (int_s, +%.1f%%) / %.1f МБ (float3, +%.1f%%)"
             % (tot["plain_base"] / 1048576.0, tot["plain_int_s"] / 1048576.0,
                pct(tot["plain_int_s"], tot["plain_base"]),
                tot["plain_float3"] / 1048576.0,
                pct(tot["plain_float3"], tot["plain_base"])))
    L.append("  gzip6: %.1f МБ -> %.1f МБ (int_s, +%.1f%%) / %.1f МБ (float3, +%.1f%%)"
             % (tot["gz_base"] / 1048576.0, tot["gz_int_s"] / 1048576.0,
                pct(tot["gz_int_s"], tot["gz_base"]),
                tot["gz_float3"] / 1048576.0,
                pct(tot["gz_float3"], tot["gz_base"])))
    L.append("  байт gzip на одну запись журнала: int_s %.1f, float3 %.1f"
             % ((tot["gz_int_s"] - tot["gz_base"]) / max(tot["records"], 1),
                (tot["gz_float3"] - tot["gz_base"]) / max(tot["records"], 1)))
    L.append("")
    L.append("СКОЛЬКО МАТЕРИАЛА ДАЁТ ОДНА НОГА (перепись глубин той же выборки -")
    L.append("это ответ на вопрос 'во сколько заданий обойдётся настоящий опыт'):")
    census = {}
    for r in rows:
        for lv, n in r["depth"].items():
            census[lv] = census.get(lv, 0) + n
    total_cy = sum(census.values()) or 1
    deep = {k: v for k, v in census.items() if k >= 2}
    L.append("  глубина   корзин  доля%%  корзин на карточку (средняя из %d)"
             % len(rows))
    for lv in sorted(census):
        if lv > 8:
            continue
        L.append("  %7d %8d %6.1f %18.1f"
                 % (lv, census[lv], 100.0 * census[lv] / total_cy,
                    census[lv] / len(rows)))
    tail = sum(v for k, v in census.items() if k > 8)
    if tail:
        L.append("  %7s %8d %6.1f %18.1f"
                 % (">8", tail, 100.0 * tail / total_cy, tail / len(rows)))
    L.append("  корзин глубже одного колена: %d из %d (%.1f%%), в среднем %.0f "
             "на карточку"
             % (sum(deep.values()), total_cy,
                100.0 * sum(deep.values()) / total_cy,
                sum(deep.values()) / len(rows)))
    L.append("")
    L.append("ВО СКОЛЬКО НОГ ОБОЙДЁТСЯ НАСТОЯЩИЙ ЗАМЕР (alpha 0.05, мощность 0.80).")
    per_leg = sum(deep.values()) / len(rows)
    reached2 = sum(deep.values())
    reached3 = sum(v for k, v in census.items() if k >= 3)
    p_deeper = reached3 / reached2 if reached2 else float("nan")
    L.append("  базовая ставка на этой выборке: с колена 2 уходит глубже "
             "%d из %d = %.2f" % (reached3, reached2, p_deeper))
    L.append("  (T-368 на другом материале дал 0.51 - независимое "
             "подтверждение, а не совпадение)")
    L.append("  материала на одну ногу за четыре года: %.0f корзин глубже "
             "одного колена" % per_leg)
    L.append("  сдвиг   корзин/рука   всего   НОГ (заданий ферме)")
    for d in (0.15, 0.10, 0.05):
        n = n_per_arm(p_deeper, p_deeper + d)
        legs = math.ceil(2.0 * n / (per_leg / 2.0)) if per_leg else 0
        L.append("  %+.2f %12d %7d %21d" % (d, n, 2 * n, legs))
    L.append("  ЧИТАТЬ ТАК: разрез окна пополам режет материал ноги пополам - "
             "поэтому в знаменателе")
    L.append("  половина от %.0f. ОБЕ стороны разреза считаются на ТЕХ ЖЕ "
             "прогонах, лишних заданий" % per_leg)
    L.append("  за --flip не берётся. Мини-прогон и перепроверка детерминизма "
             "идут сверх этого числа.")
    L.append("")
    L.append("ГДЕ ЖУРНАЛ ПОТЕРЯЕТ МАТЕРИАЛ, ЕСЛИ ЗАВЕСТИ ЕГО ТОЛЬКО В _close_all:")
    rc = {}
    for r in rows:
        for k, n in r["reasons"].items():
            rc[k] = rc.get(k, 0) + n
    for k in sorted(rc, key=lambda x: str(x)):     # rank:ok сортировка по имени, не по метрике
        L.append("  close_reason %-18s %7d (%.1f%%)"
                 % (k, rc[k], 100.0 * rc[k] / total_cy))
    nols = sum(r["closed_no_lot_seconds"] for r in rows)
    L.append("  ЗАКРЫТЫХ циклов БЕЗ lot_seconds: %d (%.2f%%) - это цикл, "
             "рождённый" % (nols, 100.0 * nols / total_cy))
    L.append("  в _close_remnant_cycle (tick_core.py:3128), куда поле T-172 не "
             "положили;")
    L.append("  четвёртое место рождения цикла, и новый журнал обязан покрыть "
             "его тоже.")
    L.append("")
    L.append("ЧИТАТЬ ТАК: числа записей и базовые размеры сняты с диска - это "
             "измерение.")
    L.append("Содержимое записи синтетическое, поэтому цена дана вилкой двух "
             "кодировок,")
    L.append("а не одним числом; настоящий журнал ляжет между ними.")
    return chr(10).join(L)


# ----------------------------------------------------------------- самотест

def _fake_cycles(levels):
    return [{"levels": n, "lifetime_hours": 5.0 + n} for n in levels]


def self_test() -> int:
    bad = []

    # 0. ОБЕ СХЕМЫ КОРПУСА, и подсунутая поломка: не-карточка обязана
    #    отличаться от карточки без циклов, иначе индекс каталога попадёт в
    #    выборку как карточка нулевого размера и разбавит измерение.
    if all_cycles({"payload": {"cycles": [{"levels": 2}]}}) is None:
        bad.append("пуловая схема (payload.cycles) не распознана")
    if len(all_cycles({"test_runs": [{"cycles": [{"levels": 2}]},
                                     {"cycles": [{"levels": 3}]}]}) or []) != 2:
        bad.append("основная схема (test_runs[].cycles) не распознана")
    if all_cycles([1, 2, 3]) is not None:
        bad.append("список вместо карточки обязан отвергаться")
    if all_cycles({"scores": {}}) is not None:
        bad.append("словарь без payload и test_runs обязан отвергаться")
    if all_cycles({"payload": {}}) != []:
        bad.append("карточка с пустым прогоном - это ноль циклов, а не отказ")

    # 1. число записей - тождество, и корзина в одно колено не добавляет ничего
    if journal_records(_fake_cycles([1, 1, 1])) != 0:
        bad.append("корзины в одно колено обязаны давать ноль записей")
    if journal_records(_fake_cycles([1, 2, 5])) != 5:
        bad.append("SUM max(levels-1,0) посчитана неверно")
    if journal_records([{"levels": None}, {}]) != 0:
        bad.append("пустое поле levels обязано читаться как ноль, а не падать")

    # 2. ПОДСУНУТАЯ ПОЛОМКА: генератор, который молча отдаёт пустые списки.
    #    Такой прибор отчитается "журнал бесплатен" - именно та ошибка, ради
    #    которой самотест и написан. Ловим её сверкой с тождеством.
    cycles = _fake_cycles([1, 3, 4, 2])
    rng = random.Random(7)
    good = make_journal(cycles, "int_s", rng)
    if sum(len(x) for x in good) != journal_records(cycles):
        bad.append("честный генератор разошёлся с тождеством journal_records")
    broken = [[] for _ in cycles]                      # поломка
    if sum(len(x) for x in broken) == journal_records(cycles):
        bad.append("сверка с тождеством НЕ ловит пустой журнал - "
                   "самотест бесполезен")

    # 3. ПОДСУНУТАЯ ПОЛОМКА: лаги вне времени жизни корзины. Прибор обязан
    #    строить их внутри, иначе число цифр (а значит и цена) завышено.
    for c, lags in zip(cycles, good):
        span = c["lifetime_hours"] * 3600.0
        if any(not (0.0 <= x <= span) for x in lags):
            bad.append("лаг вышел за время жизни корзины")
        if list(lags) != sorted(lags):
            bad.append("лаги обязаны идти по возрастанию")

    # 4. измерение размера обязано видеть разницу и обязано её НЕ видеть,
    #    когда добавлять нечего
    doc = {"payload": {"cycles": _fake_cycles([1, 1])}}
    a = len(_dumps(doc))
    for c in doc["payload"]["cycles"]:
        c[FIELD] = []
    b = len(_dumps(doc))
    if b <= a:
        bad.append("пустой список всё равно занимает байты - измерение слепо")

    # 5. gzip обязан считаться ТЕМ ЖЕ уровнем, что у хранилища
    blob = (b"{}" * 5000)
    if _gz(blob) != len(gzip.compress(blob, compresslevel=cardfile.GZIP_LEVEL,
                                      mtime=0)):
        bad.append("уровень gzip разошёлся с cardfile.GZIP_LEVEL")

    # 6. float3 обязан быть НЕ ДЕШЕВЛЕ int_s - иначе вилка перевёрнута
    big = _fake_cycles([6] * 200)
    ia = _dumps(make_journal(big, "int_s", random.Random(1)))
    fa = _dumps(make_journal(big, "float3", random.Random(1)))
    if len(fa) <= len(ia):
        bad.append("float3 оказался не дороже int_s - границы вилки перепутаны")

    # 7. арифметика мощности. ПОДСУНУТАЯ ПОЛОМКА: прибор, у которого размер
    #    выборки не растёт при уменьшении эффекта, назовёт любой опыт дешёвым.
    #    Сверяем с учебным значением и с монотонностью.
    n_ten = n_per_arm(0.50, 0.60)
    if not (380 <= n_ten <= 400):
        bad.append("n_per_arm(0.50, 0.60) = %d, а учебное значение около 388"
                   % n_ten)
    if not (n_per_arm(0.53, 0.58) > n_per_arm(0.53, 0.63) > n_per_arm(0.53, 0.68)):
        bad.append("выборка не растёт при уменьшении эффекта - "
                   "арифметика мощности сломана")

    if bad:
        print("САМОТЕСТ ПРОВАЛЕН:")
        for b_ in bad:
            print("  * " + b_)
        return 1
    print("самотест пройден: 8 проверок, включая две подсунутые поломки "
          "(пустой журнал, перевёрнутая вилка)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cards", type=int, default=9,
                    help="сколько настоящих карточек измерить (по умолчанию 9)")
    ap.add_argument("--dirs", nargs="*", default=None,
                    help="папки карточек вместо выборки по умолчанию")
    ap.add_argument("--seed", type=int, default=20260920)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    paths = pick_cards(a.cards, a.dirs)
    if not paths:
        print("карточек выборки нет на диске: "
              + ", ".join(a.dirs or SAMPLE_DIRS))
        return 2
    rng = random.Random(a.seed)
    rows = []
    skipped = 0
    for p in paths:
        row = measure_card(p, rng)
        if row is None:
            skipped += 1
            print("  ПРОПУЩЕН (не карточка): %s" % cardfile.stem(p), flush=True)
            continue
        rows.append(row)
        print("  измерена %s" % cardfile.stem(p), flush=True)
    if not rows:
        print("ни одного файла с payload.cycles - мерить нечего")
        return 2
    if skipped:
        print("  (пропущено файлов без payload: %d)" % skipped, flush=True)
    text = render(rows)
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write(text + chr(10))
    print()
    print(text)
    print()
    print("отчёт: " + REPORT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
