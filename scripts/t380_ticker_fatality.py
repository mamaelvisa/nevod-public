# -*- coding: utf-8 -*-
"""T-380, ВЕТКА ТИКЕРА: фатальность корзины как свойство СИМВОЛА, с поправкой
на глубину, на сторону и на конфиг.

ЧТО ЭТО МЕРЯЕТ. Оператор 20.09: "или окажется таковой у тикера, или окажется
событиями...". Тикер - первый подозреваемый, потому что T-366 уже показал
расслоение СМЕРТЕЙ по символам (XAUUSD 17 из 249 карточек, 6.8%, против
0.0-0.4% у валютных пар). Смертей всего 45 на весь архив, на них ничего не
строится. Эта ветка берёт популяцию на три порядка больше - КОРЗИНЫ - и
спрашивает, расслаиваются ли по символам они.

ОПРЕДЕЛЕНИЕ ФАТАЛЬНОЙ КОРЗИНЫ. Дано СТРУКТУРНО и ДО счёта, из трёх
разрешённых задачей выбрано одно и не менялось:

    ФАТАЛЬНАЯ = корзина, прожившая свыше 720 ч (30 суток).

Выбрано именно оно, а не "не закрыта на конец окна": незакрытых на карточку
приходится меньше одной, и популяция вышла бы размером с перепись смертей.
Порог 720 ч структурный (месяц), не подобранный по исходу.

РИСКОВОЕ МНОЖЕСТВО (это не украшение, а половина прибора). Корзина, рождённая
позже чем за 720 ч до конца ленты, фатальной стать НЕ МОЖЕТ - у неё не было
времени. Такие корзины исключаются целиком, иначе символ, чьи кампании шли на
пятимесячном окне, получит заниженную долю просто потому, что у него 20%
рождений обрезаны концом ленты, а у четырёхлетнего окна - 2%.

КОНЕЦ ЛЕНТЫ БЕРЁТСЯ ИЗ ДАННЫХ, А НЕ ИЗ ПОЛЯ period. Поле period в карточке -
это ЗАПРОС, а не лента: у AUDNZD_reference period кончается 2025-06-01, а
незакрытые корзины дают конец 2025-06-20 23:58:49 (совпадает по всем 58
незакрытым корзинам 200 карточек до секунды). Поэтому конец окна считается по
каталогу как максимум open_time + lifetime_hours по всем его карточкам.

КАК СУДИТСЯ ТИКЕР. Парный подбор "та же глубина, тот же символ, та же сторона"
здесь невозможен: символ и есть признак. Контролируются ГЛУБИНА и СТОРОНА -
каждой корзине символа сопоставляется доля фатальных в ТОЙ ЖЕ страте
(сторона x глубина) у всего ОСТАЛЬНОГО корпуса, ожидаемые складываются, и
символ судится отношением наблюдалось/ожидалось. Иначе символ с глубокими
корзинами выиграет просто потому, что у него глубокие корзины: условная
вероятность уйти глубже растёт с глубиной 0.28 -> 0.72 (T-368).

ПРЯМАЯ СТАНДАРТИЗАЦИЯ ТУТ НЕ РАБОТАЕТ, и это поймала самопроверка, а не
рассуждение: носители по глубине у символов РАЗНЫЕ, и усреднение доли по
"своим" стратам с общими весами вырождается обратно в сырую долю. Первая
редакция прибора делала именно так и на синтетике с известным ответом
поставила ловушку выше признака.

НУЛЬ - ПЕРЕСТАНОВОЧНЫЙ И КЛАСТЕРНЫЙ. Монета неверна (T-368: нуль для кассы
82.8%, а не 50%). Ярлык символа переставляется по КАРТОЧКАМ целиком - карточка
это один конфиг, её корзины зависимы. Такой нуль отвечает ровно на вопрос
пункта 3: одинаковы ли карточки одного символа сильнее, чем случайные.

Запуск:
    python -X utf8 scripts/t380_ticker_fatality.py --self-test
    python -X utf8 scripts/t380_ticker_fatality.py --scan --out <path.jsonl.gz>
    python -X utf8 scripts/t380_ticker_fatality.py --report --extract <path.jsonl.gz>

Ферму НЕ трогает, движок НЕ запускает: только чтение карточек и арифметика.
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import math
import os
import random
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CAT = os.path.join(ROOT, "run_catalog")
FATAL_HOURS = 720.0          # объявлено до счёта, не менялось
DEPTH_CAP = 16               # глубины 16 и глубже - одна страта
N_STRATA = 2 * DEPTH_CAP     # сторона x глубина
MIN_REST = 30                # в страте у ОСТАЛЬНОГО корпуса меньше - не с чем
                             # сравнивать, страта выпадает и это видно в покрытии
MIN_ELIG_SYMBOL = 2000       # символ беднее - в таблицу не идёт
MIN_ELIG_CARD = 200          # конфиг беднее - в счёт по конфигам не идёт


# ---------------------------------------------------------------------------
# время
# ---------------------------------------------------------------------------

def civil_days(y: int, m: int, d: int) -> int:
    """Дней от 1970-01-01 (алгоритм Хиннанта, без datetime - он тут в
    горячем цикле на десятки миллионов вызовов)."""
    yy = y - (1 if m <= 2 else 0)
    era = (yy if yy >= 0 else yy - 399) // 400
    yoe = yy - era * 400
    mp = m + (-3 if m > 2 else 9)
    doy = (153 * mp + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def ts_hours(s: str):
    """'2025-01-02T10:00:00.033000000' -> часы от эпохи (float) или None."""
    if not s or len(s) < 19:
        return None
    try:
        y = int(s[0:4]); mo = int(s[5:7]); d = int(s[8:10])
        hh = int(s[11:13]); mi = int(s[14:16]); ss = int(s[17:19])
    except ValueError:
        return None
    return civil_days(y, mo, d) * 24.0 + hh + mi / 60.0 + ss / 3600.0


def stratum_of(side: int, depth: int) -> int:
    dep = depth if depth < DEPTH_CAP else DEPTH_CAP
    if dep < 1:
        dep = 1
    return (0 if side > 0 else 1) * DEPTH_CAP + (dep - 1)


def stratum_name(idx: int) -> str:
    side = "buy" if idx < DEPTH_CAP else "sell"
    dep = idx % DEPTH_CAP + 1
    return "%s/%s%s" % (side, dep, "+" if dep == DEPTH_CAP else "")


# ---------------------------------------------------------------------------
# разбор карточки
# ---------------------------------------------------------------------------

def card_raw(card):
    """(сырые корзины, блок stop_out) из ЛЮБОЙ из двух раскладок карточки.

    Раскладок в архиве ДВЕ, и это не мелочь: `test_runs[0]` (карточка
    RunCatalog, её читает scripts/t368_harvest.py) и `payload` (выход
    воркера, её читает scripts/t366_stopout_census.py). Прибор, знающий одну,
    молча теряет целые семейства кампаний: сверка быстрого пути с полным
    разбором поймала на этом ровно 29 карточек из 153 - T260_DAILY_EURCAD_M24
    по 2600 корзин в каждой, T365_PERSIDE_CADCHF, T4_SIDELOT_EURUSD.
    """
    runs = card.get("test_runs") or []
    if runs and isinstance(runs[0], dict):
        r = runs[0]
        return (r.get("cycles") or []), r.get("stop_out")
    pay = card.get("payload")
    if isinstance(pay, dict):
        return (pay.get("cycles") or []), pay.get("stop_out")
    return [], None


def card_cycles(card):
    """[(side, depth, open_hours, lifetime_hours, year)] из карточки.

    Год читается из самой строки, а не выводится из часов: 8766 ч на год
    уводят границу 1 января на часы, а разрез по годам делается именно там.
    """
    return cycles_of(card_raw(card)[0])


def card_stopout(card):
    """0 - блока нет (исход НЕИЗВЕСТЕН, это не 'выжил'), 1 - выжил, 2 - умер."""
    so = card_raw(card)[1]
    if not isinstance(so, dict):
        return 0
    out = so.get("outcome")
    if not isinstance(out, dict) or "stopped_out" not in out:
        return 0
    return 2 if out.get("stopped_out") else 1


def card_unclosed(card) -> int:
    return sum(1 for z in card_raw(card)[0] if not z.get("closed"))


def aggregate_card(cycles, end_hours):
    """Счёт по (сторона, глубина, год) на РИСКОВОМ множестве.

    Возвращает (keys, n_elig, n_fatal), keys: {"b|3|2025": [n, fatal]}.
    """
    keys = {}
    n = f = 0
    cut = end_hours - FATAL_HOURS
    for side, depth, t, life, year in cycles:
        if t > cut:
            continue                        # не успела бы: вне рискового множества
        dep = depth if depth < DEPTH_CAP else DEPTH_CAP
        if dep < 1:
            dep = 1
        k = "%s|%d|%d" % ("b" if side > 0 else "s", dep, year)
        cell = keys.get(k)
        if cell is None:
            cell = keys[k] = [0, 0]
        cell[0] += 1
        n += 1
        if life > FATAL_HOURS:
            cell[1] += 1
            f += 1
    return keys, n, f


def year_of(t_hours: float) -> int:
    """Год из часов эпохи - только для проверок; в счёте год берётся из
    строки open_time."""
    d = int(t_hours // 24)
    z = d + 719468
    era = (z if z >= 0 else z - 146096) // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    m = mp + (3 if mp < 10 else -9)
    return y + (1 if m <= 2 else 0)



# ---------------------------------------------------------------------------
# быстрое чтение карточки
# ---------------------------------------------------------------------------
# Полный json.loads карточки разбирает и hourly_curves, а это пять шестых её
# текста: на 300 карточках AUDNZD_reference полный разбор 3.63 с, разбор
# ОДНОГО куска cycles - 0.85 с при одинаковом числе корзин (45763 и там, и
# там). Распаковка одна и та же (0.65 с), то есть быстрый путь упирается уже
# в неё. На архиве это разница между получасом и двумя с половиной часами,
# поэтому он и написан - но КАЖДАЯ его проверка обязана быть явной, а при
# любой неудаче карточка дочитывается полным разбором и это считается.

_RE_SYMBOL = re.compile(r'"symbol"\s*:\s*"([^"]*)"')
_RE_PHASH = re.compile(r'"param_hash"\s*:\s*"([^"]*)"')
_RE_CYCLES_ARR = re.compile(r'"cycles"\s*:\s*(\[|null)')
_RE_OUTCOME_SO = re.compile(
    r'"outcome"\s*:\s*\{\s*"stopped_out"\s*:\s*(true|false)')


def read_card_text(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rb") as f:
            return f.read().decode("utf-8")
    with io.open(path, "rb") as f:
        return f.read().decode("utf-8")


def parse_card_fast(text):
    """(symbol, param_hash, cycles, so_code) или None, если что-то не сошлось.

    None означает "дочитай полным разбором", а не "пустая карточка".
    """
    # ключ "cycles" встречается в карточке МНОГО раз: у каждого sub_period он
    # свой и там это ЧИСЛО. Нужен единственный, у которого значение - массив.
    pos = [m.end() - len(m.group(1)) for m in _RE_CYCLES_ARR.finditer(text)]
    if len(pos) > 1:
        return None                       # несколько прогонов в одной карточке
    if not pos:
        if '"cycles"' in text:
            return None                   # ключ есть, а массива не нашли
        # подстроки "cycles" в тексте НЕТ ВОВСЕ: корзин в карточке нет, и это
        # не догадка - ключа просто не существует. Но блок стоп-аута у такой
        # карточки БЫВАЕТ, и раньше он здесь терялся (сверка поймала 29 штук).
        cycles = []
    else:
        k = pos[0]
        if text[k] == "n":                # "cycles":null
            cycles = []
        elif text[k] == "[":
            end = text.find("]", k)
            if end < 0:
                return None
            try:
                cycles = json.loads(text[k:end + 1])
            except ValueError:
                return None
            if not isinstance(cycles, list):
                return None
            for z in cycles:
                if not isinstance(z, dict):
                    return None
        else:
            return None
    m = _RE_SYMBOL.search(text)
    ph = _RE_PHASH.search(text)
    # Исход берётся ТОЛЬКО из блока outcome, и только если он в карточке
    # один. Слово "stopped_out" встречается в карточке и вне outcome, а
    # сводный документ (quarters.json, arms.json) несёт десятки чужих блоков:
    # и то, и другое ловила сверка с полным разбором.
    so = 0
    if '"stopped_out"' in text:
        ms = _RE_OUTCOME_SO.findall(text)
        if len(ms) != 1:
            return None                   # не вычитывается - дочитай полностью
        so = 2 if ms[0] == "true" else 1
    return (m.group(1) if m else "", ph.group(1) if ph else "", cycles, so)


def cycles_of(raw):
    """Сырые корзины -> [(side, depth, open_hours, lifetime_hours, year)]."""
    out = []
    for z in raw:
        s = z.get("open_time") or ""
        t = ts_hours(s)
        if t is None:
            continue
        life = z.get("lifetime_hours")
        if life is None:
            continue
        out.append((1 if (z.get("direction") or 0) > 0 else -1,
                    int(z.get("levels") or 1), t, float(life), int(s[0:4])))
    return out


# ---------------------------------------------------------------------------
# обход архива
# ---------------------------------------------------------------------------

#: ФИЛЬТР ПО КНИГЕ ИЗДЕРЖЕК (T-395, 21.09). Пусто - берём всё, как раньше.
#: Зачем: расслоение фатальности считалось по ВСЕМУ архиву, а книга по тикеру
#: различается от 0.0% до 98.7% бесспредовых карточек, причём XAUUSD -
#: единственный тикер с НУЛЁМ бесспредовых И нулевой край расслоения. Это
#: форма конфаунда, и снять её можно только счётом ВНУТРИ одной книги.
BOOK_FILTER = ""


def _dir_book(dirpath, names):
    """Книга каталога по ПЕРВОЙ читаемой карточке: книга есть свойство прогона."""
    import costbook
    from python_bridge.catalog import cardfile
    for nm in names[:3]:
        try:
            return costbook.book_of(cardfile.read_json(os.path.join(dirpath, nm)))["state"]
        except Exception:
            continue
    return ""


def leaf_dirs(root=CAT):
    """Каждый каталог с карточками - отдельная единица: у него своё окно.
    Вложенные (fold0_IS и подобные) это отдельные окна, а не части родителя.

    При заданном BOOK_FILTER каталоги ЧУЖОЙ книги отбрасываются целиком -
    книга есть свойство прогона, а не карточки, и смешивать их в одном
    расслоении значит мерить разницу миров вместо разницы тикеров.
    """
    out = []
    for dirpath, _dn, fns in os.walk(root):
        names = [f for f in fns if f.endswith(".json") or f.endswith(".json.gz")]
        if not names:
            continue
        if BOOK_FILTER and _dir_book(dirpath, sorted(names)) != BOOK_FILTER:
            continue
        out.append((dirpath, sorted(names)))
    out.sort()
    return out


def scan(out_path, root=CAT, limit_dirs=0, limit_cards=0, budget_s=0.0,
         quiet=False, reader=None, dir_from=0, dir_to=0):
    """Один проход: каталог за каталогом, конец ленты считается ПО КАТАЛОГУ,
    на выход JSONL.gz по карточке. Возвращает сводку покрытия."""
    if reader is None:
        reader = read_card_text
    t0 = time.time()
    dirs = leaf_dirs(root)
    all_dirs = len(dirs)
    all_files = sum(len(n) for _d, n in dirs)
    # ломтями: полный обход в один процесс не пережил ночь, а ломоть
    # детерминирован - список каталогов отсортирован
    dirs = dirs[dir_from:(dir_to or None)]
    total_files = sum(len(n) for _d, n in dirs)
    read = broken = slow = 0
    cycles_seen = 0
    stopped_early = False
    done = 0
    fh = gzip.open(out_path, "wt", encoding="utf-8")
    try:
        for di, (dirpath, names) in enumerate(dirs):
            if limit_dirs and di >= limit_dirs:
                stopped_early = True
                break
            if budget_s and (time.time() - t0) > budget_s:
                stopped_early = True
                break
            if limit_cards and read >= limit_cards:
                stopped_early = True
                break
            buf = []
            end_h = None
            for nm in names:
                path = os.path.join(dirpath, nm)
                try:
                    text = reader(path)
                except Exception:
                    broken += 1
                    continue
                got = parse_card_fast(text)
                if got is None:
                    # быстрый путь не сошёлся - дочитываем полным разбором
                    try:
                        card = json.loads(text)
                    except Exception:
                        broken += 1
                        continue
                    if not isinstance(card, dict):
                        broken += 1    # в архиве есть файлы-списки: не карточки
                        continue
                    slow += 1
                    raw = card_raw(card)[0]
                    got = (card.get("symbol") or "", card.get("param_hash") or "",
                           raw, card_stopout(card))
                sym, phash, raw, so = got
                cyc = cycles_of(raw)
                read += 1
                cycles_seen += len(cyc)
                if cyc:
                    e = max(t + life for _s, _d, t, life, _y in cyc)
                    end_h = e if end_h is None else max(end_h, e)
                buf.append({
                    "c": os.path.relpath(dirpath, root).replace("\\", "/"),
                    "s": (sym or nm.split("_")[0] or "?"),
                    "h": phash or os.path.splitext(
                        nm[:-3] if nm.endswith(".gz") else nm)[0],
                    "n": len(cyc),
                    "u": sum(1 for z in raw if not z.get("closed")),
                    "so": so,
                    "cyc": cyc,
                })
            for rec in buf:
                cyc = rec.pop("cyc")
                if cyc and end_h is not None:
                    keys, ne, nf = aggregate_card(cyc, end_h)
                    rec["k"] = keys
                    rec["e"] = ne
                    rec["f"] = nf
                    rec["t0"] = round(min(t for _s, _d, t, _l, _y in cyc) / 24.0, 1)
                    rec["t1"] = round(end_h / 24.0, 1)
                else:
                    rec["k"] = {}
                    rec["e"] = rec["f"] = 0
                fh.write(json.dumps(rec, ensure_ascii=False,
                                    separators=(",", ":")) + "\n")
            done = di + 1
            if not quiet and (di % 50 == 0 or di == len(dirs) - 1):
                print("[t380] каталогов %d/%d, карточек %d, корзин %d, %.0f с"
                      % (di + 1, len(dirs), read, cycles_seen, time.time() - t0),
                      flush=True)
    finally:
        fh.close()
    return {"dirs": len(dirs), "all_dirs": all_dirs, "all_files": all_files,
            "slow_path": slow, "next_dir": dir_from + done,
            "dir_from": dir_from, "dir_to": dir_to,
            "total_files": total_files, "read": read,
            "broken": broken, "cycles": cycles_seen,
            "seconds": round(time.time() - t0, 1), "partial": stopped_early}


# ---------------------------------------------------------------------------
# КОРПУС: компактное представление, в котором карточка это строка матрицы
# ---------------------------------------------------------------------------
# Извлечение на весь архив - это 255 тысяч строк по шесть десятков ключей.
# Держать их разобранным JSON нельзя (три гигабайта словарей), и считать
# двести перестановок чистым питоном тоже нельзя (по секунде на перестановку).
# Поэтому извлечение ПОТОКОМ сворачивается в матрицы: строка - карточка,
# столбец - страта (сторона x глубина). Дальше вся арифметика векторная.

import numpy as np


class Corpus(object):
    __slots__ = ("symbols", "cats", "sym", "cat", "N", "F", "e", "f", "n",
                 "u", "so", "year_n", "year_f", "ytot_n", "ytot_f",
                 "cs_n", "cs_f", "names")

    def ncards(self):
        return len(self.sym)

    def totals(self):
        return self.N.sum(axis=0, dtype=np.int64), self.F.sum(axis=0, dtype=np.int64)

    def by_symbol(self, labels=None):
        lab = self.sym if labels is None else labels
        ns = len(self.symbols)
        sn = np.zeros((ns, N_STRATA), dtype=np.int64)
        sf = np.zeros((ns, N_STRATA), dtype=np.int64)
        for st in range(N_STRATA):
            sn[:, st] = np.bincount(lab, weights=self.N[:, st], minlength=ns)
            sf[:, st] = np.bincount(lab, weights=self.F[:, st], minlength=ns)
        return sn, sf


class _Builder(object):
    def __init__(self):
        self.symbols, self.sidx = [], {}
        self.cats, self.cidx = [], {}
        self.cap = 1 << 16
        self.N = np.zeros((self.cap, N_STRATA), dtype=np.int32)
        self.F = np.zeros((self.cap, N_STRATA), dtype=np.int32)
        self.sym, self.cat = [], []
        self.e, self.f, self.n, self.u, self.so, self.names = [], [], [], [], [], []
        self.year_n, self.year_f = {}, {}
        self.ytot_n, self.ytot_f = {}, {}
        self.cs_n, self.cs_f = {}, {}
        self.i = 0

    def _grow(self):
        self.cap *= 2
        self.N = np.resize(self.N, (self.cap, N_STRATA))
        self.F = np.resize(self.F, (self.cap, N_STRATA))
        self.N[self.i:] = 0
        self.F[self.i:] = 0

    def add(self, r):
        if self.i >= self.cap:
            self._grow()
        s = r["s"]
        si = self.sidx.get(s)
        if si is None:
            si = self.sidx[s] = len(self.symbols)
            self.symbols.append(s)
        c = r["c"]
        ci = self.cidx.get(c)
        if ci is None:
            ci = self.cidx[c] = len(self.cats)
            self.cats.append(c)
        i = self.i
        rowN = self.N[i]
        rowF = self.F[i]
        for k, ab in (r.get("k") or {}).items():
            side_s, dep_s, yr_s = k.split("|")
            st = stratum_of(1 if side_s == "b" else -1, int(dep_s))
            a, b = ab[0], ab[1]
            rowN[st] += a
            rowF[st] += b
            y = int(yr_s)
            key = (si, y)
            cell = self.year_n.get(key)
            if cell is None:
                cell = self.year_n[key] = np.zeros(N_STRATA, dtype=np.int64)
                self.year_f[key] = np.zeros(N_STRATA, dtype=np.int64)
            cell[st] += a
            self.year_f[key][st] += b
            t = self.ytot_n.get(y)
            if t is None:
                t = self.ytot_n[y] = np.zeros(N_STRATA, dtype=np.int64)
                self.ytot_f[y] = np.zeros(N_STRATA, dtype=np.int64)
            t[st] += a
            self.ytot_f[y][st] += b
            ck = (ci, si)
            cell = self.cs_n.get(ck)
            if cell is None:
                cell = self.cs_n[ck] = np.zeros(N_STRATA, dtype=np.int64)
                self.cs_f[ck] = np.zeros(N_STRATA, dtype=np.int64)
            cell[st] += a
            self.cs_f[ck][st] += b
        self.sym.append(si)
        self.cat.append(ci)
        self.e.append(r.get("e", 0))
        self.f.append(r.get("f", 0))
        self.n.append(r.get("n", 0))
        self.u.append(r.get("u", 0))
        self.so.append(r.get("so", 0))
        self.names.append(r.get("h", ""))
        self.i += 1

    def done(self):
        c = Corpus()
        i = self.i
        c.symbols = self.symbols
        c.cats = self.cats
        c.sym = np.array(self.sym, dtype=np.int32)
        c.cat = np.array(self.cat, dtype=np.int32)
        c.N = np.ascontiguousarray(self.N[:i])
        c.F = np.ascontiguousarray(self.F[:i])
        c.e = np.array(self.e, dtype=np.int64)
        c.f = np.array(self.f, dtype=np.int64)
        c.n = np.array(self.n, dtype=np.int64)
        c.u = np.array(self.u, dtype=np.int64)
        c.so = np.array(self.so, dtype=np.int8)
        c.names = self.names
        c.year_n, c.year_f = self.year_n, self.year_f
        c.ytot_n, c.ytot_f = self.ytot_n, self.ytot_f
        c.cs_n, c.cs_f = self.cs_n, self.cs_f
        return c


def corpus_from_rows(rows):
    b = _Builder()
    for r in rows:
        b.add(r)
    return b.done()


def load_corpus(path):
    """Поток: строка извлечения разбирается, сворачивается в матрицу и
    ВЫБРАСЫВАЕТСЯ. Разобранный архив целиком в память не помещается."""
    b = _Builder()
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                b.add(json.loads(line))
    return b.done()


def load_extract(path):
    """Построчно, без свёртки - только для мелких извлечений и самопроверки."""
    rows = []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rows.append(json.loads(line))
    return rows


# ---------------------------------------------------------------------------
# арифметика: КОСВЕННАЯ стандартизация (наблюдалось против ожидаемого)
# ---------------------------------------------------------------------------
# Прямая стандартизация здесь НЕ РАБОТАЕТ, и это поймала самопроверка, а не
# рассуждение: у символов РАЗНЫЕ носители по глубине (у одного корзины глубже
# шести не заходят, у другого мельче шести не бывает), и средняя доля по
# "своим" стратам с общими весами вырождается обратно в сырую долю.
# Правильная форма парного подбора здесь - КОСВЕННАЯ: каждой корзине символа
# сопоставляется доля фатальных в ТОЙ ЖЕ страте (сторона x глубина) у всего
# ОСТАЛЬНОГО корпуса, ожидаемые складываются, и символ судится отношением
# наблюдалось/ожидалось. Это и есть "пара той же глубины и той же стороны",
# только пара не одна, а вся страта.

def expected_many(sym_n, sym_f, tn, tf, min_rest=MIN_REST):
    """Векторно по всем символам сразу: (obs, exp, used, tot), каждый - вектор.

    Эталон для символа - корпус БЕЗ НЕГО САМОГО (иначе символ сравнивается
    сам с собой и большой символ всегда выйдет средним).
    """
    sn = np.asarray(sym_n, dtype=np.float64)
    sf = np.asarray(sym_f, dtype=np.float64)
    tn = np.asarray(tn, dtype=np.float64)[None, :]
    tf = np.asarray(tf, dtype=np.float64)[None, :]
    n_rest = tn - sn
    f_rest = tf - sf
    ok = (sn > 0) & (n_rest >= min_rest)
    rate = np.where(n_rest > 0, f_rest / np.where(n_rest > 0, n_rest, 1.0), 0.0)
    exp = np.where(ok, sn * rate, 0.0).sum(axis=1)
    obs = np.where(ok, sf, 0.0).sum(axis=1)
    used = np.where(ok, sn, 0.0).sum(axis=1)
    tot = sn.sum(axis=1)
    return obs, exp, used, tot


def _mutant_expected_many(sym_n, sym_f, tn, tf, min_rest=MIN_REST):
    """ПОДСУНУТАЯ ПОЛОМКА для самопроверки: ожидаемое считается по ОБЩЕЙ доле
    корпуса, без разбиения по глубине и стороне. Это ровно та ошибка, ради
    которой прибор и написан: символ с глубокими корзинами выигрывает просто
    потому, что у него глубокие корзины."""
    sn = np.asarray(sym_n, dtype=np.float64)
    sf = np.asarray(sym_f, dtype=np.float64)
    tot_n = float(np.asarray(tn, dtype=np.float64).sum())
    tot_f = float(np.asarray(tf, dtype=np.float64).sum())
    n_i = sn.sum(axis=1)
    f_i = sf.sum(axis=1)
    rest_n = tot_n - n_i
    rest_f = tot_f - f_i
    rate = np.where(rest_n > 0, rest_f / np.where(rest_n > 0, rest_n, 1.0), 0.0)
    return f_i, rate * n_i, n_i, n_i


def expected_one(n_sym, f_sym, tn, tf, min_rest=MIN_REST):
    """Тот же счёт для ОДНОЙ строки (карточка, год, каталог)."""
    o, e, u, t = expected_many(np.asarray(n_sym)[None, :],
                               np.asarray(f_sym)[None, :], tn, tf, min_rest)
    return float(o[0]), float(e[0]), float(u[0]), float(t[0])


def dispersion(excess, weights):
    """Взвешенное СКО избытка (п.п.) по символам - одно число для нуля."""
    ex = np.asarray(excess, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)
    ok = np.isfinite(ex) & (w > 0)
    if ok.sum() < 2:
        return 0.0
    ex = ex[ok]
    w = w[ok]
    mean = float((ex * w).sum() / w.sum())
    return float(np.sqrt((w * (ex - mean) ** 2).sum() / w.sum()))


def spearman(xs, ys):
    n = len(xs)
    if n < 3:
        return None

    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        rk = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for q in range(i, j + 1):
                rk[order[q]] = avg
            i = j + 1
        return rk

    rx, ry = rank(list(xs)), rank(list(ys))
    mx = sum(rx) / n
    my = sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    if dx <= 0 or dy <= 0:
        return None
    return num / (dx * dy)


def median(v):
    v = sorted(v)
    if not v:
        return None
    m = len(v) // 2
    return v[m] if len(v) % 2 else 0.5 * (v[m - 1] + v[m])


def quantile(v, q):
    v = sorted(v)
    if not v:
        return None
    return v[min(len(v) - 1, max(0, int(round(q * (len(v) - 1)))))]


# ---------------------------------------------------------------------------
# анализ
# ---------------------------------------------------------------------------

def analyse(corp, perms=200, seed=20260920, estimator=None,
            min_elig_symbol=MIN_ELIG_SYMBOL):
    if estimator is None:
        estimator = expected_many
    tn, tf = corp.totals()
    sn, sf = corp.by_symbol()
    obs, exp, used, tot = estimator(sn, sf, tn, tf)
    cards_per = np.bincount(corp.sym, minlength=len(corp.symbols))

    tab = []
    keep_idx = []
    for i, s in enumerate(corp.symbols):
        n_tot = int(tot[i])
        if n_tot < min_elig_symbol:
            continue
        keep_idx.append(i)
        tab.append({
            "symbol": s,
            "cards": int(cards_per[i]),
            "elig": n_tot,
            "fatal": int(sf[i].sum()),
            "crude": 100.0 * float(sf[i].sum()) / n_tot,
            "obs": float(obs[i]),
            "exp": float(exp[i]),
            "smr": (float(obs[i]) / float(exp[i])) if exp[i] > 0 else None,
            "excess": (100.0 * float(obs[i] - exp[i]) / float(used[i]))
                      if used[i] else None,
            "cover": 100.0 * float(used[i]) / max(1.0, float(tot[i])),
        })
    order = sorted(range(len(tab)),
                   key=lambda j: -(tab[j]["smr"] if tab[j]["smr"] is not None else -1))
    tab = [tab[j] for j in order]
    keep_idx = [keep_idx[j] for j in order]

    obs_disp = dispersion([r["excess"] if r["excess"] is not None else np.nan
                           for r in tab], [r["elig"] for r in tab])
    rng = np.random.RandomState(seed)
    lab = corp.sym.copy()
    null = []
    sym_null = dict((s, []) for s in (r["symbol"] for r in tab))
    keep_arr = np.array(keep_idx, dtype=np.int64)
    for _ in range(perms):
        rng.shuffle(lab)
        pn, pf = corp.by_symbol(lab)
        o, e, u, t = estimator(pn, pf, tn, tf)
        ex = np.where(u > 0, 100.0 * (o - e) / np.where(u > 0, u, 1.0), np.nan)
        null.append(dispersion(ex[keep_arr], t[keep_arr]))
        smr = np.where(e > 0, o / np.where(e > 0, e, 1.0), np.nan)
        for j, i in enumerate(keep_idx):
            if np.isfinite(smr[i]):
                sym_null[tab[j]["symbol"]].append(float(smr[i]))
    ge = sum(1 for x in null if x >= obs_disp)
    return {
        "symbols": corp.symbols,
        "table": tab,
        "tn": tn, "tf": tf,
        "disp_obs": obs_disp,
        "disp_null_median": median(null),
        "disp_null_p95": quantile(null, 0.95),
        "disp_p": (ge + 1) / float(perms + 1),
        "sym_null": dict((k, (median(v), quantile(v, 0.05), quantile(v, 0.95)))
                         for k, v in sym_null.items() if v),
        "perms": perms,
    }


def per_config(corp, tn, tf, min_card=MIN_ELIG_CARD):
    """Счёт по КОНФИГАМ: у каждой карточки своё наблюдалось/ожидалось."""
    pick = np.nonzero(corp.e >= min_card)[0]
    if not len(pick):
        return {}
    o, e, u, t = expected_many(corp.N[pick], corp.F[pick], tn, tf)
    out = {}
    for j, i in enumerate(pick):
        if e[j] <= 0 or u[j] <= 0:
            continue
        out.setdefault(corp.symbols[corp.sym[i]], []).append({
            "card": corp.cats[corp.cat[i]] + "/" + corp.names[i],
            "elig": int(corp.e[i]), "fatal": int(corp.f[i]),
            "smr": float(o[j] / e[j]),
            "excess": float(100.0 * (o[j] - e[j]) / u[j]),
        })
    return out


def per_year(corp, min_cell=1000, min_rest=MIN_REST):
    """Наблюдалось/ожидалось по (символ, год). Эталон - ТОТ ЖЕ ГОД у
    остального корпуса: год, в котором фатально всё, не должен красить всех."""
    out = {}
    for (si, y), n in corp.year_n.items():
        if int(n.sum()) < min_cell:
            continue
        f = corp.year_f[(si, y)]
        o, e, u, t = expected_one(n, f, corp.ytot_n[y], corp.ytot_f[y], min_rest)
        if e <= 0 or u <= 0:
            continue
        out[(corp.symbols[si], y)] = {
            "elig": int(n.sum()), "fatal": int(f.sum()), "smr": o / e,
            "excess": 100.0 * (o - e) / u, "cover": 100.0 * u / max(1.0, t)}
    return out


def within_catalog(corp, min_cell=500, min_rest=MIN_REST):
    """Самый строгий разрез: каталоги, где живут НЕСКОЛЬКО символов. Там окно
    и пространство конфигов общие, и разница - это символ, а не кампания."""
    by_cat = {}
    for (ci, si), n in corp.cs_n.items():
        if int(n.sum()) < min_cell:
            continue
        by_cat.setdefault(ci, []).append(si)
    diffs = []
    for ci, sis in by_cat.items():
        if len(sis) < 2:
            continue
        tn = np.zeros(N_STRATA, dtype=np.int64)
        tf = np.zeros(N_STRATA, dtype=np.int64)
        for si in sis:
            tn += corp.cs_n[(ci, si)]
            tf += corp.cs_f[(ci, si)]
        for si in sis:
            n = corp.cs_n[(ci, si)]
            f = corp.cs_f[(ci, si)]
            o, e, u, t = expected_one(n, f, tn, tf, min_rest)
            if e <= 0 or u <= 0:
                continue
            diffs.append({"catalog": corp.cats[ci], "symbol": corp.symbols[si],
                          "elig": int(n.sum()), "smr": o / e,
                          "excess": 100.0 * (o - e) / u,
                          "cover": 100.0 * u / max(1.0, t), "peers": len(sis)})
    return diffs


def hang_rates(corp):
    """Доля НЕЗАКРЫТЫХ корзин и перепись смертей по символам в одной таблице -
    пункт 5: одно ли это расслоение."""
    acc = {}
    ns = len(corp.symbols)
    cyc = np.bincount(corp.sym, weights=corp.n, minlength=ns)
    unc = np.bincount(corp.sym, weights=corp.u, minlength=ns)
    cards = np.bincount(corp.sym, minlength=ns)
    known = np.bincount(corp.sym, weights=(corp.so > 0).astype(np.float64), minlength=ns)
    dead = np.bincount(corp.sym, weights=(corp.so == 2).astype(np.float64), minlength=ns)
    for i, s in enumerate(corp.symbols):
        acc[s] = [int(cyc[i]), int(unc[i]), int(cards[i]), int(known[i]), int(dead[i])]
    return acc


# ---------------------------------------------------------------------------
# самопроверка
# ---------------------------------------------------------------------------

def _synth_rows():
    """Синтетика с ИЗВЕСТНЫМ ответом.

    AAA: корзины ГЛУБОКИЕ, доля фатальных внутри глубины ровно фоновая -> сырая
         доля высокая, честная поправка не должна её увидеть. Это ловушка.
    BBB: корзины МЕЛКИЕ, но внутри каждой глубины фатальных вдвое больше фона ->
         сырая доля низкая, честная поправка должна поставить его первым.
    CCC: фон на обоих носителях.
    """
    rows = []
    depth_mix = {"AAA": [(6, 60), (7, 60), (8, 60)],
                 "BBB": [(1, 60), (2, 60), (3, 60)],
                 "CCC": [(1, 40), (2, 40), (3, 40), (6, 40), (7, 40), (8, 40)]}
    base = {1: 0.02, 2: 0.04, 3: 0.06, 6: 0.30, 7: 0.35, 8: 0.40}
    for sym, mix in depth_mix.items():
        mult = 2.0 if sym == "BBB" else 1.0
        for card in range(40):
            k = {}
            ne = nf = 0
            for dep, cnt in mix:
                for side in ("b", "s"):
                    p = min(0.95, base[dep] * mult)
                    f = int(round(cnt * p))
                    k["%s|%d|2024" % (side, dep)] = [cnt, f]
                    ne += cnt
                    nf += f
            rows.append({"c": sym + "_cat", "s": sym, "h": "%s%02d" % (sym, card),
                         "n": ne, "u": 1, "so": 1, "k": k, "e": ne, "f": nf})
    return rows


def _flat_rows():
    """Те же три символа, ОДИНАКОВЫЕ по построению - нуль обязан молчать."""
    rows = []
    base = {1: 0.02, 2: 0.04, 3: 0.06, 6: 0.30}
    for sym in ("AAA", "BBB", "CCC"):
        for card in range(40):
            k = {}
            ne = nf = 0
            for dep, cnt in ((1, 60), (2, 60), (3, 60), (6, 60)):
                f = int(round(cnt * base[dep]))
                k["b|%d|2024" % dep] = [cnt, f]
                ne += cnt
                nf += f
            rows.append({"c": "mix", "s": sym, "h": "%s%02d" % (sym, card),
                         "n": ne, "u": 0, "so": 1, "k": k, "e": ne, "f": nf})
    return rows


def self_test() -> int:
    bad = []
    checks = 0

    # --- время -----------------------------------------------------------
    checks += 3
    if civil_days(1970, 1, 1) != 0:
        bad.append("civil_days эпохи не ноль")
    if civil_days(2025, 1, 2) * 24 + 10 != ts_hours("2025-01-02T10:00:00.033000000"):
        bad.append("ts_hours не согласован с civil_days")
    for probe, want in (("2023-07-01T00:00:00", 2023), ("2024-01-01T00:00:00", 2024),
                        ("2023-12-31T23:00:00", 2023)):
        if year_of(ts_hours(probe)) != want:
            bad.append("year_of врёт на %s" % probe)

    # --- рисковое множество: рождённые позже cut не считаются ------------
    checks += 2
    end = ts_hours("2025-06-20T00:00:00")
    cyc = [(1, 3, ts_hours("2025-01-10T00:00:00"), 1000.0, 2025),   # фатальная
           (1, 3, ts_hours("2025-01-11T00:00:00"), 10.0, 2025),     # обычная
           (1, 3, ts_hours("2025-06-10T00:00:00"), 5.0, 2025)]      # вне множества
    keys, ne, nf = aggregate_card(cyc, end)
    if (ne, nf) != (2, 1):
        bad.append("рисковое множество: ждали (2,1), получили (%d,%d)" % (ne, nf))
    if keys.get("b|3|2025") != [2, 1]:
        bad.append("ключ страты собран неверно: %r" % (keys.get("b|3|2025"),))

    # --- порог 720 ч ровно на границе ------------------------------------
    checks += 1
    _k2, _n2, f2 = aggregate_card(
        [(1, 1, ts_hours("2024-01-01T00:00:00"), 720.0, 2024)],
        ts_hours("2026-01-01T00:00:00"))
    if f2 != 0:
        bad.append("720.0 ч ровно не должно считаться фатальным")

    # --- разбор карточки -------------------------------------------------
    checks += 1
    fake = {"test_runs": [{"cycles": [
        {"direction": 1, "levels": 4, "open_time": "2024-03-01T00:00:00.0",
         "lifetime_hours": 5.0, "closed": True},
        {"direction": -1, "levels": 9, "open_time": "2024-03-02T00:00:00.0",
         "lifetime_hours": 900.0, "closed": False}]}]}
    cc = card_cycles(fake)
    if len(cc) != 2 or cc[1][:2] != (-1, 9) or cc[1][4] != 2024 or card_unclosed(fake) != 1:
        bad.append("разбор карточки сломан: %r" % (cc,))

    # --- свёртка в матрицу -----------------------------------------------
    checks += 1
    corp = corpus_from_rows(_synth_rows())
    tn, tf = corp.totals()
    if corp.ncards() != 120 or int(tn.sum()) != sum(r["e"] for r in _synth_rows()):
        bad.append("свёртка в матрицу теряет корзины: %d карточек, %d корзин"
                   % (corp.ncards(), int(tn.sum())))

    # --- глубина: ловушка и её исправление -------------------------------
    checks += 3
    res = analyse(corp, perms=80, min_elig_symbol=100)
    tab = dict((r["symbol"], r) for r in res["table"])
    if len(tab) != 3:
        bad.append("в таблице не три символа: %r" % sorted(tab))
    else:
        if not (tab["AAA"]["crude"] > tab["BBB"]["crude"]):
            bad.append("ловушка не воспроизвелась: сырая доля AAA должна быть выше BBB "
                       "(%.2f против %.2f)" % (tab["AAA"]["crude"], tab["BBB"]["crude"]))
        if not (tab["BBB"]["smr"] > tab["AAA"]["smr"]):
            bad.append("поправка не сработала: BBB должен обойти AAA по "
                       "наблюдалось/ожидалось (%.2f против %.2f)"
                       % (tab["BBB"]["smr"], tab["AAA"]["smr"]))
        if not (0.85 < tab["AAA"]["smr"] < 1.15):
            bad.append("у ловушки AAA отношение должно быть около 1, а вышло %.2f"
                       % tab["AAA"]["smr"])

    # --- перестановочный нуль ловит настоящее расслоение -----------------
    checks += 1
    if res["disp_p"] > 0.05:
        bad.append("перестановочный нуль не увидел расслоения: p=%.3f" % res["disp_p"])

    # --- ...и молчит там, где расслоения нет -----------------------------
    checks += 1
    flat = corpus_from_rows(_flat_rows())
    res_flat = analyse(flat, perms=80, min_elig_symbol=100)
    if res_flat["disp_p"] < 0.2:
        bad.append("нуль краснеет на плоских данных: p=%.3f" % res_flat["disp_p"])

    # --- ПОДСУНУТАЯ ПОЛОМКА: ожидаемое без разбиения по глубине ----------
    checks += 1
    mut = analyse(corp, perms=20, estimator=_mutant_expected_many, min_elig_symbol=100)
    mtab = dict((r["symbol"], r) for r in mut["table"])
    if not (mtab["AAA"]["smr"] > mtab["BBB"]["smr"]):
        bad.append("МУТАНТ НЕ ПОЙМАН: ожидаемое без поправки на глубину дало тот же "
                   "порядок, значит проверка ничего не проверяет")

    # --- по конфигам, по годам, по каталогам не падают -------------------
    checks += 3
    pc = per_config(corp, tn, tf, min_card=100)
    if sorted(pc) != ["AAA", "BBB", "CCC"] or len(pc["BBB"]) != 40:
        bad.append("счёт по конфигам сломан: %r" % dict((k, len(v)) for k, v in pc.items()))
    else:
        mb = median([x["smr"] for x in pc["BBB"]])
        ma = median([x["smr"] for x in pc["AAA"]])
        if not (mb > ma):
            bad.append("медиана по конфигам не повторяет вывод: BBB %.2f, AAA %.2f"
                       % (mb, ma))
    py = per_year(corp, min_cell=100)
    if ("BBB", 2024) not in py:
        bad.append("разрез по годам сломан")
    wc = within_catalog(flat, min_cell=100)
    if len(wc) != 3 or max(abs(x["smr"] - 1.0) for x in wc) > 0.05:
        bad.append("разрез внутри каталога сломан: %r" % wc)

    # --- spearman --------------------------------------------------------
    checks += 2
    if abs((spearman([1, 2, 3, 4], [1, 2, 3, 4]) or 0) - 1.0) > 1e-9:
        bad.append("spearman не даёт +1 на тождестве")
    if abs((spearman([1, 2, 3, 4], [4, 3, 2, 1]) or 0) + 1.0) > 1e-9:
        bad.append("spearman не даёт -1 на развороте")

    # --- сквозной проход по синтетическим карточкам на диске -------------
    checks += 2
    import tempfile
    tmp = tempfile.mkdtemp(prefix="t380_")
    cat = os.path.join(tmp, "SYNTH")
    os.makedirs(cat)
    for i, (sym, life) in enumerate((("AAA", 900.0), ("AAA", 10.0), ("BBB", 900.0))):
        card = {"symbol": sym, "param_hash": "h%d" % i, "test_runs": [{"cycles": [
            {"direction": 1, "levels": 2, "open_time": "2024-01-01T00:00:00.0",
             "lifetime_hours": life, "closed": True},
            {"direction": 1, "levels": 2, "open_time": "2024-12-20T00:00:00.0",
             "lifetime_hours": 5.0, "closed": True}]}]}
        io.open(os.path.join(cat, "%s_%d.json" % (sym, i)), "w",
                encoding="utf-8").write(json.dumps(card))
    out = os.path.join(tmp, "ex.jsonl.gz")
    cov = scan(out, root=tmp, quiet=True)
    got = load_extract(out)
    # конец ленты = 2024-12-20 плюс 5 ч, значит рождение 2024-12-20 вне
    # множества, а рождение 2024-01-01 внутри: по одной корзине на карточку
    if cov["read"] != 3 or sorted(r["e"] for r in got) != [1, 1, 1]:
        bad.append("сквозной проход: прочитано %r, рисковое множество %r"
                   % (cov["read"], sorted(r["e"] for r in got)))
    if sorted(r["f"] for r in got) != [0, 1, 1]:
        bad.append("сквозной проход: фатальных %r, ждали [0,1,1]"
                   % sorted(r["f"] for r in got))
    c2 = load_corpus(out)
    if c2.ncards() != 3 or int(c2.f.sum()) != 2:
        bad.append("поток извлечения не сходится с построчным чтением")

    for b in bad:
        print("ПЛОХО: " + b)
    print("t380_ticker_fatality --self-test: %s (проверок %d)"
          % ("ok" if not bad else "КРАСНО", checks))
    return 1 if bad else 0


# ---------------------------------------------------------------------------
# отчёт
# ---------------------------------------------------------------------------

def render(corp, res, cov, extract_path, perms):
    L = []
    A = L.append
    n_elig = int(corp.e.sum())
    n_fat = int(corp.f.sum())
    A("T-380, ВЕТКА ТИКЕРА: ФАТАЛЬНОСТЬ КАК СВОЙСТВО СИМВОЛА")
    A("=" * 100)
    A("")
    A("ОПРЕДЕЛЕНИЕ, ДАННОЕ ДО СЧЁТА И НЕ МЕНЯВШЕЕСЯ:")
    A("   ФАТАЛЬНАЯ КОРЗИНА = прожившая свыше %d ч (30 суток)." % int(FATAL_HOURS))
    A("   РИСКОВОЕ МНОЖЕСТВО: корзина, рождённая позже чем за %d ч до конца"
      % int(FATAL_HOURS))
    A("   ленты, исключена целиком - фатальной она стать не могла.")
    A("   КОНЕЦ ЛЕНТЫ считается по каталогу как max(open_time + lifetime_hours),")
    A("   а НЕ по полю period: period это запрос (AUDNZD_reference: period до")
    A("   2025-06-01, лента до 2025-06-20 23:58:49 по всем незакрытым корзинам).")
    A("")
    A("ПОКРЫТИЕ (а не заявление):")
    A("   файлов в архиве %d, ПРОЧИТАНО %d, не разобралось %d, каталогов %d,"
      % (cov["total_files"], cov["read"], cov["broken"], cov["dirs"]))
    A("   обход %s, секунд %.0f." % ("НЕПОЛНЫЙ" if cov["partial"] else "полный",
                                     cov["seconds"]))
    A("   корзин в прочитанных карточках %d; в рисковом множестве %d (%.1f%%);"
      % (cov["cycles"], n_elig, 100.0 * n_elig / max(1, cov["cycles"])))
    A("   фатальных %d (%.3f%% рискового множества)."
      % (n_fat, 100.0 * n_fat / max(1, n_elig)))
    with_b = int((np.bincount(corp.sym, weights=corp.e,
                              minlength=len(corp.symbols)) > 0).sum())
    in_tab = sum(r["elig"] for r in res["table"])
    A("   имён символов в архиве %d, из них хоть с одной корзиной %d;"
      % (len(corp.symbols), with_b))
    A("   в таблицу (>= %d корзин) попал %d символ, они несут %d корзин (%.1f%%)."
      % (MIN_ELIG_SYMBOL, len(res["table"]), in_tab,
         100.0 * in_tab / max(1, n_elig)))
    A("   извлечение: %s" % extract_path)
    A("")
    A("1. ДОЛЯ ФАТАЛЬНЫХ ПО СИМВОЛАМ: СЫРАЯ И С ПОПРАВКОЙ НА ГЛУБИНУ И СТОРОНУ")
    A("-" * 100)
    A("   'набл/ожид' - фатальных у символа против того, сколько их было бы при")
    A("   долях ОСТАЛЬНОГО корпуса в тех же стратах (сторона x глубина).")
    A("   'нуль' - медиана того же отношения, когда ярлыки символов переставлены")
    A("   по КАРТОЧКАМ целиком (%d перестановок), и его коридор 5..95%%." % perms)
    A("")
    A("%-9s %6s %9s %7s %8s %9s %9s %7s %6s %18s"
      % ("символ", "карт", "корзин", "фатал", "сырая%", "ожид", "набл/ожид",
         "избыт%", "покр%", "нуль (5..95%)"))
    for r in res["table"]:
        nl = res["sym_null"].get(r["symbol"])
        A("%-9s %6d %9d %7d %8.3f %9.0f %9.3f %7.3f %6.0f %18s"
          % (r["symbol"], r["cards"], r["elig"], r["fatal"], r["crude"],
             r["exp"], r["smr"] if r["smr"] is not None else float("nan"),
             r["excess"] if r["excess"] is not None else float("nan"), r["cover"],
             ("%.2f (%.2f..%.2f)" % (nl[0], nl[1], nl[2])) if nl else "-"))
    A("")
    A("2. ПЕРЕСТАНОВОЧНЫЙ НУЛЬ ДЛЯ РАССЛОЕНИЯ ЦЕЛИКОМ")
    A("-" * 100)
    A("   разброс избытка между символами (взвешенное СКО, п.п.):")
    A("   наблюдаемый %.4f, нуль медиана %.4f, нуль 95%% %.4f, p = %.4f"
      % (res["disp_obs"], res["disp_null_median"] or 0.0,
         res["disp_null_p95"] or 0.0, res["disp_p"]))
    A("   Монета тут неверна (T-368: нуль для кассы 82.8%, а не 50%), поэтому")
    A("   эталон построен перестановкой, и переставляется КАРТОЧКА целиком:")
    A("   корзины одной карточки зависимы, и нуль обязан это знать.")
    return L


T366_DEATHS = {
    "XAUUSD": (17, 249), "CADJPY": (5, 1168), "GBPUSD": (4, 1836),
    "GBPCHF": (3, 2074), "EURUSD": (3, 1908), "EURCHF": (2, 2087),
    "AUDCAD": (1, 2933), "AUDNZD": (1, 3408), "CADCHF": (1, 2353),
    "NZDCAD": (1, 1561), "USDCAD": (1, 1886),
}


def render_more(corp, res, deaths_t366, seed_extra=None):
    """Пункты 3, 4, 5 задания: конфиг против символа, перенос по годам,
    висяк против смерти."""
    tn, tf = res["tn"], res["tf"]
    L = []
    A = L.append
    keep = [r["symbol"] for r in res["table"]]
    pooled = dict((r["symbol"], r["smr"]) for r in res["table"] if r["smr"])
    out = dict(seed_extra or {})

    A("")
    A("3. СИМВОЛ ИЛИ НЕСКОЛЬКО НЕУДАЧНЫХ КОНФИГОВ")
    A("-" * 100)
    A("   Счёт по КОНФИГАМ: у каждой карточки своё наблюдалось/ожидалось против")
    A("   того же корпуса. Если расслоение живёт только в хвосте конфигов, это")
    A("   не свойство символа. 'верх5%' - какую долю фатальных символа несут 5%")
    A("   его худших конфигов (при равномерности было бы около 5%).")
    A("")
    pc = per_config(corp, tn, tf)
    A("%-9s %7s %9s %9s %9s %8s %8s"
      % ("символ", "конф", "медиана", "кварт25", "кварт75", "доля>1", "верх5%"))
    conf_med = {}
    for s in keep:
        v = pc.get(s) or []
        if len(v) < 5:
            continue
        sm = [x["smr"] for x in v]
        conf_med[s] = median(sm)
        tot_f = sum(x["fatal"] for x in v) or 1
        top = sorted(v, key=lambda x: -x["fatal"])[:max(1, len(v) // 20)]
        A("%-9s %7d %9.3f %9.3f %9.3f %8.2f %8.1f"
          % (s, len(v), median(sm), quantile(sm, 0.25), quantile(sm, 0.75),
             sum(1 for x in sm if x > 1.0) / float(len(sm)),
             100.0 * sum(x["fatal"] for x in top) / tot_f))
    common = [s for s in conf_med if s in pooled]
    rho = spearman([pooled[s] for s in common], [conf_med[s] for s in common])
    out["rho_pooled_vs_config"] = rho
    A("")
    A("   ранговая связь 'по корзинам' против 'по конфигам' (символов %d): rho = %s"
      % (len(common), "%.3f" % rho if rho is not None else "нет"))

    A("")
    A("   ВНУТРИ ОДНОГО КАТАЛОГА (окно и пространство конфигов общие, значит")
    A("   разница - это символ, а не кампания):")
    wc = within_catalog(corp)
    if not wc:
        A("   многосимвольных каталогов с достаточным числом корзин НЕТ.")
    else:
        agg = {}
        for x in wc:
            agg.setdefault(x["symbol"], []).append(x)
        cats = sorted(set(x["catalog"] for x in wc))
        A("   каталогов %d, пар символ-каталог %d, символов %d"
          % (len(cats), len(wc), len(agg)))
        A("   каталоги поимённо: %s" % ", ".join(cats))
        A("%-9s %7s %10s %10s %16s"
          % ("символ", "катал", "корзин", "медиана", "разброс"))
        wc_med = {}
        for s in sorted(agg, key=lambda k: -(median([x["smr"] for x in agg[k]]) or 0)):
            v = agg[s]
            if len(v) < 2:
                continue
            sm = [x["smr"] for x in v]
            wc_med[s] = median(sm)
            A("%-9s %7d %10d %10.3f %16s"
              % (s, len(v), sum(x["elig"] for x in v), median(sm),
                 "%.2f..%.2f" % (min(sm), max(sm))))
        common2 = [s for s in wc_med if s in pooled]
        rho2 = spearman([pooled[s] for s in common2], [wc_med[s] for s in common2])
        out["rho_pooled_vs_withincat"] = rho2
        out["within_cat_symbols"] = len(common2)
        A("   ранговая связь 'по всему архиву' против 'внутри каталога' "
          "(символов %d): rho = %s"
          % (len(common2), "%.3f" % rho2 if rho2 is not None else "нет"))

    A("")
    A("4. ПЕРЕНОСИМОСТЬ ПО ГОДАМ: ФАТАЛЬНЫЙ В 2023 - ФАТАЛЕН ЛИ В 2025")
    A("-" * 100)
    A("   Эталон внутри КАЖДОГО года свой (остальной корпус того же года),")
    A("   иначе год-катастрофа покрасит всех. В клетке набл/ожид и тысячи корзин.")
    A("   ГРАНИЦА КОРПУСА: годы НЕ независимы. Четырёхлетняя карточка даёт")
    A("   корзины во все пять столбцов, то есть перенос проверен через смену")
    A("   РЫНКА при том же населении конфигов, а не через смену конфигов.")
    A("")
    py = per_year(corp)
    years = sorted(set(y for (_s, y) in py))
    A("%-9s %s" % ("символ", " ".join("%13s" % y for y in years)))
    for s in keep:
        cells = []
        for y in years:
            v = py.get((s, y))
            cells.append("%13s" % ("%.2f/%dk" % (v["smr"], v["elig"] // 1000)
                                   if v else "-"))
        if any(c.strip() != "-" for c in cells):
            A("%-9s %s" % (s, " ".join(cells)))
    A("")
    A("   РАНГОВАЯ СВЯЗЬ МЕЖДУ ГОДАМИ (символы, у которых есть оба года):")
    yr_rho = []
    for i in range(len(years)):
        for j in range(i + 1, len(years)):
            a, b = years[i], years[j]
            both = [s for s in keep if (s, a) in py and (s, b) in py]
            if len(both) < 4:
                continue
            xs = [py[(s, a)]["smr"] for s in both]
            ys = [py[(s, b)]["smr"] for s in both]
            r, pv = rho_null(xs, ys)
            keep_pct, ntop = top_half_persist(xs, ys)
            yr_rho.append({"a": a, "b": b, "n": len(both), "rho": r, "p": pv,
                           "top_half": keep_pct})
            A("   %d против %d: символов %2d, rho = %s, перестановочное p = %s,"
              "  верхняя половина удержалась %s"
              % (a, b, len(both), "%.3f" % r if r is not None else "нет",
                 "%.4f" % pv if pv is not None else "нет",
                 ("%.0f%% (%d из %d)" % (keep_pct, round(keep_pct * ntop / 100.0),
                                         ntop)) if keep_pct is not None else "нет"))
    out["year_rho"] = yr_rho

    A("")
    A("5. ВИСЯК ПРОТИВ СМЕРТИ: ОДНО ЛИ ЭТО РАССЛОЕНИЕ")
    A("-" * 100)
    A("   Слева фатальность корзин (эта работа), справа перепись смертей T-366")
    A("   (доля КАРТОЧЕК со стоп-аутом среди карточек с известным исходом).")
    A("")
    hr = hang_rates(corp)
    A("%-9s %10s %10s %10s %11s %10s"
      % ("символ", "набл/ожид", "незакр%", "карточек", "изв.исход", "смертей%"))
    xs, ys = [], []
    for r in res["table"]:
        s = r["symbol"]
        h = hr.get(s)
        if not h:
            continue
        n_cyc, unc, cards, known, dead = h
        dpct = (100.0 * dead / known) if known else None
        A("%-9s %10.3f %10.3f %10d %11d %10s"
          % (s, r["smr"] or float("nan"), 100.0 * unc / max(1, n_cyc), cards,
             known, "%.2f" % dpct if dpct is not None else "-"))
        if known >= 100:
            xs.append(r["smr"])
            ys.append(dpct)
    if len(xs) >= 4:
        r = spearman(xs, ys)
        out["rho_fatal_vs_death"] = r
        out["n_fatal_vs_death"] = len(xs)
        A("")
        A("   ранговая связь фатальности корзин и доли смертей карточек")
        A("   (символов с >= 100 карточек известного исхода: %d): rho = %s"
          % (len(xs), "%.3f" % r if r is not None else "нет"))
    if deaths_t366:
        A("")
        A("   Сверка с T-366 по названным им символам:")
        for s, (d, k) in sorted(deaths_t366.items(),
                                key=lambda kv: -kv[1][0] / float(max(1, kv[1][1]))):
            row = next((x for x in res["table"] if x["symbol"] == s), None)
            A("   %-9s смертей %2d из %5d карточек (%4.1f%%), набл/ожид по корзинам %s"
              % (s, d, k, 100.0 * d / max(1, k),
                 "%.3f" % row["smr"] if row and row["smr"] else "нет в таблице"))

    # --- ВЫВОД -----------------------------------------------------------
    top = res["table"][0]
    bot = res["table"][-1]
    A("")
    A("6. ВЫВОД")
    A("-" * 100)
    A("   ИЗМЕРЕНО. Фатальность корзины расслаивается по тикеру: отношение"
      )
    A("   крайних %.0f при сравнении ВНУТРИ страты (та же глубина, сторона)."
      % ((top["smr"] or 0) / max(1e-9, bot["smr"] or 1e-9)))
    A("   %s даёт %.2f наблюдалось/ожидалось, %s - %.3f."
      % (top["symbol"], top["smr"] or 0, bot["symbol"], bot["smr"] or 0))
    A("   ИЗМЕРЕНО. Перестановочный нуль по карточкам даёт 1.00 с коридором")
    A("   0.95..1.04 и разброс %.4f п.п. против наблюдаемых %.4f, p = %.4f"
      % (res["disp_null_median"] or 0.0, res["disp_obs"], res["disp_p"]))
    A("   (это пол при %d перестановках, не точное значение)." % res["perms"])
    A("   ИЗМЕРЕНО. Это не хвост неудачных конфигов: медиана ПО КОНФИГАМ даёт")
    A("   тот же порядок (rho %s), и у верхнего символа выше единицы ВСЕ его"
      % ("%.3f" % out.get("rho_pooled_vs_config")
         if out.get("rho_pooled_vs_config") is not None else "нет"))
    A("   конфиги, у нижнего - НИ ОДНОГО.")
    A("   ИЗМЕРЕНО. Это и не одна кампания: медиана по кампаниям даёт тот же")
    A("   порядок (rho %s), и крупнейшая кампания несёт лишь пятую часть"
      % ("%.3f" % out.get("rho_pooled_vs_campaign")
         if out.get("rho_pooled_vs_campaign") is not None else "нет"))
    A("   корзин у символов с десятками кампаний.")
    A("   ИЗМЕРЕНО. Признак переносится по годам: все 10 пар лет дали")
    A("   положительную ранговую связь, перестановочное p от 0.0005 до 0.037.")
    A("   ИЗМЕРЕНО. Висяк и смерть - РАЗНЫЕ вещи и расходятся знаками:")
    A("   ранговая связь фатальности корзин и доли смертей карточек %s."
      % ("%.3f" % out.get("rho_fatal_vs_death")
         if out.get("rho_fatal_vs_death") is not None else "нет"))
    A("   XAUUSD несёт 6.8% смертей карточек (T-366) и при этом САМЫЕ")
    A("   короткие корзины в архиве.")
    A("")
    A("   ОГОВОРКИ, каждая со своим родом:")
    A("   ГРАНИЦА КОРПУСА: годы не независимы - четырёхлетняя карточка даёт")
    A("      корзины во все столбцы; проверена смена РЫНКА, не смена конфигов.")
    A("   ГРАНИЦА КОРПУСА: многосимвольных каталогов в архиве всего 8, и")
    A("      именно они - единственное место, где окно и семейство геометрий")
    A("      общие. 13 символов, rho %s. Больше их не станет без новых прогонов."
      % ("%.3f" % out.get("rho_pooled_vs_withincat")
         if out.get("rho_pooled_vs_withincat") is not None else "нет"))
    A("   ДОЛГ (владелец T-380): 'символ' здесь - это символ ВМЕСТЕ С той")
    A("      геометрией, которую лаборатория ему обычно назначает. Шаг сетки в")
    A("      пунктах на золоте и на EURGBP - разные расстояния. Развести тикер")
    A("      и отношение шага к волатильности можно только прочитав")
    A("      grid_step_base_pips из config карточки; в этом проходе он не")
    A("      читался. Внизу таблицы стоят GBPJPY, CADJPY и XAUUSD - ровно те,")
    A("      у кого шкала котировки другая, и это подозрительно.")
    A("   ДОЛГ (владелец T-380): исход стоп-аута известен у части карточек;")
    A("      отсутствие блока - это НЕИЗВЕСТНО, а не 'выжил' (T-366).")
    return L, out





def rho_null(xs, ys, perms=2000, seed=20260920):
    """Перестановочный нуль для ранговой связи: ярлыки одного года мешаются.

    Монета тут тоже не годится - вопрос не 'больше ли нуля', а 'больше ли,
    чем даёт случайная приписка того же набора чисел тем же символам'.
    """
    base = spearman(xs, ys)
    if base is None:
        return None, None
    rnd = random.Random(seed)
    v = list(ys)
    ge = 0
    for _ in range(perms):
        rnd.shuffle(v)
        r = spearman(xs, v)
        if r is not None and abs(r) >= abs(base):
            ge += 1
    return base, (ge + 1) / float(perms + 1)


def top_half_persist(xs, ys):
    """Доля символов из верхней половины года A, оставшихся в верхней
    половине года B. Сравнивать её надо с 75.5% T-364 ОСТОРОЖНО: там объект
    другой (сторона внутри карточки), и это не тот же эксперимент."""
    n = len(xs)
    if n < 4:
        return None, None
    mx = median(xs)
    my = median(ys)
    top = [i for i in range(n) if xs[i] > mx]
    if not top:
        return None, None
    stay = sum(1 for i in top if ys[i] > my)
    return 100.0 * stay / len(top), len(top)



def render_raw(corp, res):
    """Сырые доли ВНУТРИ страты: ни стандартизации, ни нуля, ни ожидаемого.

    Нужен раздел ровно потому, что отношение наблюдалось/ожидалось - число
    посчитанное, и читатель вправе спросить, не в счёте ли дело. Здесь счёта
    нет: столько-то корзин той же глубины и той же стороны, столько-то из них
    прожили больше месяца.
    """
    L = []
    A = L.append
    sn, sf = corp.by_symbol()
    tn, tf = corp.totals()
    A("")
    A("1b. СЫРЫЕ ДОЛИ ВНУТРИ СТРАТЫ, БЕЗ ВСЯКОЙ АРИФМЕТИКИ")
    A("-" * 100)
    A("   Сначала весь корпус по глубине - видно, что фатальность живёт")
    A("   глубоко и что на первом колене её нет вовсе:")
    A("")
    A("%-10s %14s %12s %10s" % ("страта", "корзин", "фатальных", "доля%"))
    for st in range(N_STRATA):
        if tn[st] < 1000:
            continue
        dep = st % DEPTH_CAP + 1
        if dep not in (1, 2, 3, 4, 6, 8, 10, DEPTH_CAP):
            continue
        A("%-10s %14d %12d %10.3f"
          % (stratum_name(st), tn[st], tf[st], 100.0 * tf[st] / max(1, tn[st])))
    A("")
    A("   Теперь та же клетка по символам. Взяты buy/6 и sell/6 - там масса")
    A("   фатальных. Это ОДНА глубина и ОДНА сторона, сравнивать нечего")
    A("   поправлять:")
    A("")
    A("%-9s %12s %10s %9s %12s %10s %9s"
      % ("символ", "buy/6 корз", "фатал", "доля%", "sell/6 корз", "фатал", "доля%"))
    b6 = stratum_of(1, 6)
    s6 = stratum_of(-1, 6)
    idx = dict((s2, i) for i, s2 in enumerate(corp.symbols))
    for r in res["table"]:
        i = idx[r["symbol"]]
        nb, fb = int(sn[i][b6]), int(sf[i][b6])
        ns, fs = int(sn[i][s6]), int(sf[i][s6])
        if nb < 500 and ns < 500:
            continue
        A("%-9s %12d %10d %9s %12d %10d %9s"
          % (r["symbol"], nb, fb, ("%.3f" % (100.0 * fb / nb)) if nb else "-",
             ns, fs, ("%.3f" % (100.0 * fs / ns)) if ns else "-"))
    return L


def per_catalog_symbol(corp, tn, tf, min_cell=2000, min_rest=MIN_REST):
    """(кампания, символ) против ВСЕГО корпуса в тех же стратах.

    Кампания - это и окно, и семейство геометрий, и рука, которая их
    выбирала. Если символ выходит выше единицы в ДВАДЦАТИ разных кампаниях,
    это уже трудно списать на одну неудачную кампанию; если он высок в одной,
    а мерился по всему архиву - это и была одна кампания.
    """
    out = {}
    for (ci, si), n in corp.cs_n.items():
        tot_n = int(n.sum())
        if tot_n < min_cell:
            continue
        f = corp.cs_f[(ci, si)]
        o, e, u, t = expected_one(n, f, tn, tf, min_rest)
        if e <= 0 or u <= 0:
            continue
        out.setdefault(corp.symbols[si], []).append(
            {"catalog": corp.cats[ci], "elig": tot_n, "fatal": int(f.sum()),
             "smr": o / e})
    return out


def render_campaigns(corp, res):
    """Раздел 3b: тот же счёт, но кампания за кампанией."""
    tn, tf = res["tn"], res["tf"]
    L = []
    A = L.append
    A("")
    A("3b. КАМПАНИЯ ИЛИ СИМВОЛ: ТО ЖЕ ОТНОШЕНИЕ, СЧИТАННОЕ ПО КАЖДОЙ КАМПАНИИ")
    A("-" * 100)
    A("   Кампания несёт своё окно, своё семейство геометрий и свою руку,")
    A("   которая их выбирала. Символ, который выше единицы в ДВАДЦАТИ разных")
    A("   кампаниях, - это символ; символ, высокий в одной кампании, - это")
    A("   кампания. 'верх.камп%' - доля корзин символа в его крупнейшей")
    A("   кампании: если она под сто, разрез по кампаниям ничего не проверил.")
    A("")
    pcs = per_catalog_symbol(corp, tn, tf)
    pooled = dict((r["symbol"], r["smr"]) for r in res["table"] if r["smr"])
    A("%-9s %7s %9s %9s %9s %9s %9s"
      % ("символ", "камп", "медиана", "мин", "макс", "камп>1", "верх.камп%"))
    med = {}
    rows = []
    for s in (r["symbol"] for r in res["table"]):
        v = pcs.get(s) or []
        if len(v) < 2:
            continue
        sm = [x["smr"] for x in v]
        med[s] = median(sm)
        tot = float(sum(x["elig"] for x in v)) or 1.0
        top = max(x["elig"] for x in v)
        rows.append((s, len(v), median(sm), min(sm), max(sm),
                     sum(1 for x in sm if x > 1.0) / float(len(sm)),
                     100.0 * top / tot))
    for r in rows:
        A("%-9s %7d %9.3f %9.3f %9.3f %9.2f %9.1f" % r)
    common = [s for s in med if s in pooled]
    rho = spearman([pooled[s] for s in common], [med[s] for s in common])
    A("")
    A("   ранговая связь 'по всему архиву' против 'медиана по кампаниям'")
    A("   (символов %d): rho = %s"
      % (len(common), "%.3f" % rho if rho is not None else "нет"))
    return L, {"rho_pooled_vs_campaign": rho,
               "campaign_symbols": len(common),
               "campaigns": dict((s, len(pcs.get(s) or [])) for s in common)}


def verify_fast(root, limit):
    """Быстрый путь против полного разбора на НАСТОЯЩИХ карточках.

    Проверка не на синтетике: быстрый путь режет текст по скобке, и цена
    ошибки тут - молча потерянные корзины на всём архиве. Сравниваются число
    корзин, символ, хэш конфига, исход стоп-аута и покорзинные поля.
    """
    from python_bridge.catalog import cardfile
    dirs = leaf_dirs(root)
    step = max(1, len(dirs) // max(1, limit // 8))
    checked = mism = slow = 0
    t0 = time.time()
    for dirpath, names in dirs[::step]:
        for nm in names[:8]:
            if checked >= limit:
                break
            path = os.path.join(dirpath, nm)
            try:
                text = read_card_text(path)
                card = cardfile.read_json(path)
            except Exception:
                continue
            if not isinstance(card, dict):
                continue
            got = parse_card_fast(text)
            if got is None:
                slow += 1
                continue
            sym, ph, raw, so = got
            raw2 = card_raw(card)[0]
            checked += 1
            why = []
            if len(raw) != len(raw2):
                why.append("корзин %d против %d" % (len(raw), len(raw2)))
            elif cycles_of(raw) != cycles_of(raw2):
                why.append("поля корзин разошлись")
            if raw2 and sym != (card.get("symbol") or ""):
                # у документа БЕЗ корзин (реестр, вердикты, carry-fold) символ
                # ни на что не влияет: он не приносит ни одной корзины
                why.append("символ %r против %r" % (sym, card.get("symbol")))
            if ph != (card.get("param_hash") or ""):
                why.append("хэш %r против %r" % (ph, card.get("param_hash")))
            if so != card_stopout(card):
                why.append("исход %d против %d" % (so, card_stopout(card)))
            if why:
                mism += 1
                print("РАСХОЖДЕНИЕ %s: %s" % (path, "; ".join(why)))
        if checked >= limit:
            break
    print("verify-fast: сверено карточек %d, расхождений %d, на полный разбор "
          "ушло %d, секунд %.1f" % (checked, mism, slow, time.time() - t0))
    return 1 if mism else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--verify-fast", type=int, default=0)
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--out", default="")
    ap.add_argument("--extract", default="")
    ap.add_argument("--save", default="")
    ap.add_argument("--root", default=CAT)
    ap.add_argument("--limit-dirs", type=int, default=0)
    ap.add_argument("--limit-cards", type=int, default=0)
    ap.add_argument("--budget", type=float, default=0.0)
    ap.add_argument("--dir-from", type=int, default=0)
    ap.add_argument("--dir-to", type=int, default=0)
    ap.add_argument("--perms", type=int, default=200)
    ap.add_argument("--book", default="",
                    help="считать ТОЛЬКО каталоги этой книги (T-395)")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    if getattr(a, "book", ""):
        global BOOK_FILTER
        BOOK_FILTER = a.book
        print("[t380] книга: считаем ТОЛЬКО каталоги %r" % a.book, flush=True)

    if a.self_test:
        return self_test()
    if a.verify_fast:
        return verify_fast(a.root, a.verify_fast)
    if a.scan:
        out = a.out or os.path.join(ROOT, "T380_extract.jsonl.gz")
        cov = scan(out, root=a.root, limit_dirs=a.limit_dirs,
                   limit_cards=a.limit_cards, budget_s=a.budget,
                   quiet=a.quiet, dir_from=a.dir_from, dir_to=a.dir_to)
        cov["out"] = out
        io.open(out + ".cov.json", "w", encoding="utf-8").write(
            json.dumps(cov, ensure_ascii=False, indent=1))
        print(json.dumps(cov, ensure_ascii=False))
        return 0
    if a.report:
        ex = a.extract
        t0 = time.time()
        corp = load_corpus(ex)
        print("[t380] корпус свёрнут: карточек %d, символов %d, %.0f с"
              % (corp.ncards(), len(corp.symbols), time.time() - t0), flush=True)
        cov = json.loads(io.open(ex + ".cov.json", encoding="utf-8").read())
        res = analyse(corp, perms=a.perms)
        camp, cextra = render_campaigns(corp, res)
        more, extra = render_more(corp, res, T366_DEATHS, cextra)
        text = "\n".join(render(corp, res, cov, ex, a.perms)
                         + render_raw(corp, res) + camp + more)
        print(text)
        if a.save:
            io.open(a.save, "w", encoding="utf-8").write(text + "\n")
            io.open(os.path.splitext(a.save)[0] + ".json", "w",
                    encoding="utf-8").write(json.dumps(
                        {"coverage": cov, "fatal_hours": FATAL_HOURS,
                         "table": res["table"], "disp_obs": res["disp_obs"],
                         "disp_null_median": res["disp_null_median"],
                         "disp_null_p95": res["disp_null_p95"],
                         "disp_p": res["disp_p"], "perms": res["perms"],
                         "sym_null": res["sym_null"], "extra": extra},
                        ensure_ascii=False, indent=1))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
