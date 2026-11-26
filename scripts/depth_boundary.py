# -*- coding: utf-8 -*-
"""A-1 / T-074: граница зоны заработка ПО КАЖДОЙ ПАРЕ, в координате, которая
не зависит от геометрии лестницы.

ЗАЧЕМ. В FINDINGS и SEARCH_DESIGN записаны границы «XAUUSD медиана 14 из 15,
GBPJPY 14 из 15, EURCAD 11 из 15» при n = 30/19/14, но ВЫЧИСЛЕНИЯ за ними нет:
они считались руками, определение не сохранилось, и пересчитать их 15.08 не
удалось ни одним из четырёх естественных определений (первый отрицательный
вклад сверху; начало отрицательного хвоста; argmax накопленного; отрицательный
хвост суммы). Опора при этом воспроизводится ТОЧНО - число карточек, где
переворот существует, равно 30/19/14 при первом из них, - а значения нет.
Поэтому здесь заводится ОДНО явно записанное определение, с самопроверкой, и
его числа встают на место прежних (T-074).

ОПРЕДЕЛЕНИЕ, целиком и без умолчаний.

  вклад колена d   сумма profit ВСЕХ корзин, остановившихся на глубине d,
                   закрытых и висящих. Висящие входят намеренно: их плавающая -
                   это и есть цена глубины, а исключить их значило бы повторить
                   ровно ту слепоту, за которую T-072 забраковала recF
                   (числитель, не видящий незакрытой корзины);
  граница d*       наименьшее d, при котором ХВОСТ вклада (сумма по всем
                   коленам >= d) отрицателен. Смысл прямой: начиная с d*
                   оставшаяся часть лестницы в сумме ОТНИМАЕТ деньги;
  зона заработка   колена 1..d*-1. Если хвост нигде не отрицателен, границы нет
                   и зона заработка - вся лестница: это ОТДЕЛЬНЫЙ ответ, а не
                   пропуск;
  порог отбора     конфиг с неположительным итогом в счёт не идёт. У него нет
                   зоны заработка, а не «граница на первом колене»: делить
                   лестницу убыточного конфига на зоны бессмысленно, и молча
                   смешать его с прибыльными - тот же пул, что уже испортил
                   первую редакцию этого замера.

КООРДИНАТА - НЕ НОМЕР КОЛЕНА (SEARCH_DESIGN, возражение оператора 15.08). Шаг
гуляет 61..240 у золота и 8..40 у EURCAD, и колено 7 при шаге 61 - это 427
пунктов хода против нас, а при шаге 240 - 1680. Поэтому граница печатается
ТРИЖДЫ:

  d*            номер колена, сравнимый только при одинаковом max_open_orders;
  reach(d*)     накопленный неблагоприятный ход до границы, в цене, через
                ЯРУСНУЮ формулу движка (scripts/reach_requirement.ladder_reach,
                все три слоя шага);
  reach/ATR     он же, нормированный на ATR окна (scripts/geometry_scale.
                h1_atr_pips) - единственная из трёх величина, которую законно
                сравнивать между конфигами разной геометрии.

И главный вопрос стенда, ради которого всё считается: СЖИМАЕТ ЛИ нормировка
разброс. Если разброс reach/ATR по конфигам заметно уже, чем разброс d*, то
граница - свойство ИНСТРУМЕНТА, и её можно называть по паре. Если нет - она
свойство КОНФИГА, и говорить «граница пары» нельзя вообще. Отчёт печатает оба
разброса рядом и не выбирает за читателя.

ЗАПУСК:
    python -X utf8 scripts/depth_boundary.py --self-test
    python -X utf8 scripts/depth_boundary.py [--cards run_catalog/T80_DEPTH_V2_VC0]
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import math
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DEFAULT_CARDS = os.path.join("run_catalog", "T80_DEPTH_V2_VC0")
OUT_DIR = os.path.join(ROOT, "run_catalog", "T074_DEPTH_BOUNDARY")
SUMMARY = os.path.join(ROOT, "docs", "reports", "T074_depth_boundary.json")


# --------------------------------------------------------------------------
# Ядро определения - чистые функции, чтобы самопроверка могла их провалить
# --------------------------------------------------------------------------

def contributions(cycles, side: int | None = None) -> dict:
    """{глубина: суммарный profit корзин, остановившихся на ней}.

    side=+1/-1 отбирает сторону; None - обе. Сторону приходится разделять,
    потому что геометрия у сторон РАЗНАЯ (grid_step_base_pips_buy против
    _sell), а значит один и тот же номер колена у них означает разный ход.
    """
    acc: dict = collections.defaultdict(float)
    for c in cycles:
        lv = c.get("levels") or 0
        if not lv:
            continue
        if side is not None and c.get("direction") != side:
            continue
        acc[int(lv)] += float(c.get("profit") or 0.0)
    return dict(acc)


def boundary(acc: dict):
    """(d*, доля глубокой зоны в % от положительного вклада, итог).

    d* = наименьшее d, при котором сумма вкладов колен >= d отрицательна.
    None означает «хвост нигде не отрицателен» - зона заработка это вся
    лестница. Ноль наблюдений тоже даёт None, но с итогом 0.0, и вызывающая
    сторона обязана эти два случая различать - см. classify().

    У УБЫТОЧНОГО конфига границы НЕТ по построению, и охраняется это ЗДЕСЬ, а
    не в вызывающих. Поймано собственной самопроверкой: при отрицательном итоге
    хвост отрицателен уже от первого колена, «наименьшее d» вырождается в 1, и
    формально корректная арифметика печатала бы «зона заработка пуста» вместо
    честного «этот конфиг делить на зоны нельзя». Инвариант, живущий в одном
    месте, нельзя обойти, забыв про него у вызывающего.
    """
    if not acc:
        return None, 0.0, 0.0
    top = max(acc)
    total = sum(acc.values())
    pos = sum(v for v in acc.values() if v > 0)
    if total <= 0:
        return None, 0.0, total
    tail = 0.0
    best = None
    for d in range(top, 0, -1):
        tail += acc.get(d, 0.0)
        if tail < 0:
            best = d
    if best is None:
        return None, 0.0, total
    deep = sum(acc.get(k, 0.0) for k in range(best, top + 1))
    return best, (deep / pos * 100.0 if pos else 0.0), total


def classify(acc: dict) -> str:
    """Каждый конфиг попадает РОВНО в одну корзину, и «нет данных» - своя.

    Молчаливое слияние «зона заработка это вся лестница» с «конфиг убыточен» -
    именно та ошибка, из-за которой пуловые числа первой редакции этого замера
    пришлось отзывать.
    """
    if not acc:
        return "нет корзин"
    d, _share, total = boundary(acc)
    if total <= 0:
        return "конфиг убыточен"
    return "граница есть" if d else "граница отсутствует"


# --------------------------------------------------------------------------
# Координата: накопленный ход и его нормировка
# --------------------------------------------------------------------------

def reach_at(cfg: dict, symbol: str, side_name: str, knee: int):
    """Накопленный неблагоприятный ход до колена knee, в ЦЕНЕ.

    Через ярусную формулу движка, а не через упрощённую копию: у
    scripts/ladder_ab.py::ladder_reach_usd ярусов level2/level3 нет вовсе, и на
    конфигах этой выборки (grid_level2_start 7-15 при ненулевом level2_add) она
    неверна начиная со второго яруса. Расхождение двух копий - отдельный пункт
    T-074.
    """
    from reach_requirement import ladder_reach
    return ladder_reach(cfg, symbol, side_name, [int(knee)]).get(int(knee))


def atr_pips(symbol: str, date_from: str, date_to: str):
    """ATR окна в пипсах или None, если истории нет. None НЕ заменяется
    единицей: нормировка без ATR - это не нормировка, и притворяться нельзя."""
    try:
        from geometry_scale import h1_atr_pips
        v = h1_atr_pips(symbol, date_from, date_to)
        return float(v) if v and v > 0 else None
    except Exception as exc:  # noqa: BLE001
        print(f"[atr] {symbol} {date_from}..{date_to}: {type(exc).__name__} "
              f"{exc}", file=sys.stderr)
        return None


# --------------------------------------------------------------------------
# Чтение карточек
# --------------------------------------------------------------------------

def load_cards(cards_dir: str):
    """(run_id, symbol, config, period, cycles) каждой карточки с циклами."""
    out = []
    unreadable = 0
    for p in cardfile.card_paths(os.path.join(ROOT, cards_dir)) + cardfile.card_paths(os.path.join(ROOT, cards_dir, "*")):
        if os.path.basename(p).startswith("_"):
            continue
        try:
            doc = cardfile.read_json(p)
        except (OSError, ValueError):
            unreadable += 1
            continue
        for tr in doc.get("test_runs") or []:
            if tr.get("engine") == "mt5":
                continue
            cyc = tr.get("cycles") or []
            if not cyc:
                continue
            out.append((doc.get("run_id"), doc.get("symbol"),
                        doc.get("config") or {}, tr.get("period"), cyc))
            break
    return out, unreadable


SIDE_NAME = {1: "buy", -1: "sell"}


def card_rows(run_id, symbol, cfg, period, cycles) -> list:
    """По строке на СТОРОНУ: геометрия у сторон разная, пулить их нельзя."""
    rows = []
    for side, name in SIDE_NAME.items():
        acc = contributions(cycles, side)
        kind = classify(acc)
        d, share, total = boundary(acc)
        row = {"run_id": run_id, "symbol": symbol, "side": name,
               "kind": kind, "knee": d, "deep_share_pct": share,
               "total": total, "n_baskets": sum(1 for c in cycles
                                                if c.get("direction") == side),
               "cap": cfg.get(f"max_open_orders_base_{name}"),
               "grid_step": cfg.get(f"grid_step_base_pips_{name}"),
               "period": period}
        if kind == "граница есть":
            try:
                row["reach"] = reach_at(cfg, symbol, name, d)
            except Exception as exc:  # noqa: BLE001
                row["reach_error"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
    return rows


# --------------------------------------------------------------------------
# Самопроверка: прибор обязан уметь сказать «нет»
# --------------------------------------------------------------------------

def self_test() -> int:
    fails = []

    def check(name, cond, detail=""):
        print(f"  {'OK  ' if cond else 'ПРОВАЛ'} {name}"
              + (f" - {detail}" if detail else ""))
        if not cond:
            fails.append(name)

    # 1. Явно построенная ПРИБЫЛЬНАЯ лестница: 100 / 50 / 10 / -5 / -3.
    #    Хвост от 5 равен -3 < 0, от 4 равен -8 < 0, от 3 уже +2 -> d* = 4,
    #    глубокая зона -8 при положительном вкладе 160, то есть -5.0%.
    acc = {1: 100.0, 2: 50.0, 3: 10.0, 4: -5.0, 5: -3.0}
    d, share, total = boundary(acc)
    check("граница на построенной лестнице = 4", d == 4, f"d={d}")
    check("итог считается верно", abs(total - 152.0) < 1e-9, f"{total}")
    check("доля глубокой зоны = -5.0% от положительного",
          abs(share + 5.0) < 0.01, f"{share:.3f}%")

    # 1а. Тот же хвост, но конфиг УБЫТОЧЕН: границы быть не должно. Первая
    #     редакция самопроверки требовала здесь d = 4 и честно провалилась -
    #     при отрицательном итоге «наименьшее d» вырождается в единицу, и
    #     инвариант пришлось поставить внутрь boundary(), а не в вызывающих.
    d_bad, _s, total_bad = boundary({1: 10.0, 2: 10.0, 3: 10.0,
                                     4: -20.0, 5: -20.0})
    check("у убыточного конфига границы нет", d_bad is None, f"d={d_bad}")
    check("и его итог всё равно печатается", abs(total_bad + 10.0) < 1e-9,
          f"{total_bad}")

    # 2. Хвост нигде не отрицателен -> границы НЕТ, и это не ноль.
    d2, _s, _t = boundary({1: 5.0, 2: 3.0, 3: 1.0})
    check("растущая лестница: границы нет", d2 is None, f"d={d2}")
    check("классификация растущей", classify({1: 5.0, 2: 3.0, 3: 1.0})
          == "граница отсутствует")

    # 3. Убыточный конфиг НЕ получает границу, а получает своё имя.
    check("убыточный конфиг назван отдельно",
          classify({1: -5.0, 2: -3.0}) == "конфиг убыточен")
    check("пустой вход назван отдельно", classify({}) == "нет корзин")

    # 4. Висящая корзина обязана ВЛИЯТЬ - иначе прибор слеп там же, где recF.
    closed_only = [{"levels": 3, "profit": 10.0, "direction": 1,
                    "closed": True}]
    with_hang = closed_only + [{"levels": 3, "profit": -100.0,
                                "direction": 1, "closed": False}]
    a1 = contributions(closed_only, 1)
    a2 = contributions(with_hang, 1)
    check("висящая корзина входит во вклад",
          a1[3] == 10.0 and a2[3] == -90.0, f"{a1[3]} -> {a2[3]}")

    # 5. Сторона отбирается, а не пулится.
    mixed = [{"levels": 2, "profit": 5.0, "direction": 1},
             {"levels": 2, "profit": -7.0, "direction": -1}]
    check("стороны не смешиваются",
          contributions(mixed, 1) == {2: 5.0}
          and contributions(mixed, -1) == {2: -7.0})

    # 6. Ярусная дальнобойность ОБЯЗАНА отличаться от упрощённой там, где есть
    #    второй ярус - иначе координата ничего не чинит.
    cfg = {"grid_step_base_pips_buy": 20, "grid_add_pips_base_buy": 2,
           "grid_level_base_buy": 3, "grid_level2_start_base_buy": 7,
           "grid_level2_add_pips_base_buy": 9,
           "max_open_orders_base_buy": 15}
    try:
        tiered = reach_at(cfg, "EURUSD", "buy", 12)
        n, step, add = 12, 20.0, 2.0
        simple_pips = n * step + add * (n - 1) * n / 2.0
        from python_bridge import tick_cache
        simple = simple_pips * tick_cache.load_pip_size("EURUSD")
        check("ярусная дальнобойность отличается от упрощённой",
              tiered is not None and abs(tiered - simple) > 1e-9,
              f"ярусная {tiered}, упрощённая {simple}")
    except Exception as exc:  # noqa: BLE001
        check("ярусная дальнобойность считается", False,
              f"{type(exc).__name__}: {exc}")

    print()
    if fails:
        print(f"САМОПРОВЕРКА ПРОВАЛЕНА: {', '.join(fails)}")
        return 1
    print("САМОПРОВЕРКА ПРОЙДЕНА")
    return 0


# --------------------------------------------------------------------------
# Отчёт
# --------------------------------------------------------------------------

def spread(vals):
    """(медиана, мин, макс, межквартильный размах) или None."""
    v = sorted(float(x) for x in vals if x is not None)
    if not v:
        return None
    q1 = v[len(v) // 4]
    q3 = v[(3 * len(v)) // 4] if len(v) > 3 else v[-1]
    return st.median(v), v[0], v[-1], q3 - q1


def render(per_symbol: dict, unreadable: int) -> str:
    L, A = [], None
    A = L.append
    A("T-074 / A-1: ГРАНИЦА ЗОНЫ ЗАРАБОТКА ПО ПАРАМ")
    A("=" * 78)
    A("Определение: граница d* - наименьшее колено, начиная с которого ХВОСТ")
    A("вклада (сумма по всем коленам >= d) отрицателен. Вклад считается по ВСЕМ")
    A("корзинам, включая висящие: их плавающая и есть цена глубины.")
    A("Конфиг с неположительным итогом в счёт не идёт - у него нет зоны")
    A("заработка, а не граница на первом колене.")
    A("")
    A(f"нечитаемых карточек: {unreadable}")
    A("")
    for sym in sorted(per_symbol):
        rows = per_symbol[sym]
        kinds = collections.Counter(r["kind"] for r in rows)
        A("-" * 78)
        A(f"{sym}: сторон-конфигов {len(rows)}")
        for k, v in kinds.most_common():
            A(f"    {k}: {v}")
        have = [r for r in rows if r["kind"] == "граница есть"]
        if not have:
            A("    границы нет ни у одной стороны - сравнивать нечего")
            A("")
            continue
        knees = spread([r["knee"] for r in have])
        reaches = spread([r.get("reach") for r in have])
        norms = spread([r.get("reach_atr") for r in have])
        A("")
        A(f"    {'координата':<26}{'медиана':>10}{'мин':>9}{'макс':>9}"
          f"{'IQR':>9}{'IQR/мед':>9}")
        for name, s in (("номер колена d*", knees),
                        ("ход до границы, цена", reaches),
                        ("ход/ATR (сравнимая)", norms)):
            if not s:
                A(f"    {name:<26}{'нет данных':>10}")
                continue
            med, lo, hi, iqr = s
            rel = (iqr / med) if med else float("nan")
            A(f"    {name:<26}{med:>10.2f}{lo:>9.2f}{hi:>9.2f}{iqr:>9.2f}"
              f"{rel:>9.2f}")
        A("")
        if knees and norms and knees[0] and norms[0]:
            rel_knee = knees[3] / knees[0]
            rel_norm = norms[3] / norms[0]
            verdict = ("нормировка СЖИМАЕТ разброс - границу законно называть "
                       "по паре"
                       if rel_norm < rel_knee * 0.8 else
                       "нормировка НЕ сжимает разброс - граница свойство "
                       "КОНФИГА, а не пары")
            A(f"    ОТНОСИТЕЛЬНЫЙ РАЗБРОС: колено {rel_knee:.2f} против "
              f"ход/ATR {rel_norm:.2f}")
            A(f"    {verdict}")
        A("")
    A("-" * 78)
    A("ОПУБЛИКОВАННОЕ РАНЕЕ (FINDINGS, SEARCH_DESIGN): XAUUSD медиана 14 из 15,")
    A("GBPJPY 14 из 15, EURCAD 11 из 15 при n = 30/19/14. ЭТИ ЧИСЛА НЕ")
    A("ВОСПРОИЗВЕДЕНЫ: опора n=30/19/14 повторяется точно правилом «первый")
    A("отрицательный вклад закрывшихся корзин сверху», значения - нет, ни этим")
    A("правилом, ни тремя другими. Определение выше - замена, а не подтверждение.")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cards", default=DEFAULT_CARDS)
    ap.add_argument("--out-dir", default=OUT_DIR)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()

    cards, unreadable = load_cards(args.cards)
    if not cards:
        print(f"в {args.cards} нет карточек с циклами", file=sys.stderr)
        return 1

    per_symbol: dict = collections.defaultdict(list)
    atr_cache: dict = {}
    for run_id, symbol, cfg, period, cycles in cards:
        for row in card_rows(run_id, symbol, cfg, period, cycles):
            if row.get("reach") and period and len(period) == 2:
                key = (symbol, period[0], period[1])
                if key not in atr_cache:
                    atr_cache[key] = atr_pips(symbol, period[0], period[1])
                a = atr_cache[key]
                if a:
                    from python_bridge import tick_cache
                    pip = tick_cache.load_pip_size(symbol)
                    row["atr_pips"] = a
                    row["reach_atr"] = row["reach"] / (a * pip)
            per_symbol[symbol].append(row)

    text = render(per_symbol, unreadable)
    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "report.txt"), "w",
              encoding="utf-8") as fh:
        fh.write(text)
    os.makedirs(os.path.dirname(SUMMARY), exist_ok=True)
    with open(SUMMARY, "w", encoding="utf-8") as fh:
        json.dump({s: rows for s, rows in per_symbol.items()}, fh,
                  ensure_ascii=False, indent=1)
    print(text)
    print(f"[записано] {os.path.join(args.out_dir, 'report.txt')}")
    print(f"[записано] {SUMMARY}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
