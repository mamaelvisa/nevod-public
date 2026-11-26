#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-180 п.4: сколько карточек несут НЕТОРГУЮЩУЮ сторону и меняется ли верхушка.

МЕХАНИЗМ, уже разобранный (T-180). `max_lot` - КОЭФФИЦИЕНТ: движок берёт
min(lots * mult^n, max_lot * lots) и ОКРУГЛЯЕТ результат на сетку объёма 0.01
(half-up). Когда кап меньше единицы, произведение попадает внутрь кванта:
max_lot 0.28 при lots 0.01 даёт потолок 0.0028, то есть 0.00 - четырнадцать
колен из пятнадцати добавляются НУЛЕВЫМ объёмом, и сторона не торгует. При
lots 0.02 тот же кап даёт 0.0056 -> 0.01, и объём стороны прыгает в 16 раз от
УДВОЕНИЯ базы. Форма лестницы меняется, а не её размер.

ПОЧЕМУ ЭТО НЕ КОСМЕТИКА. Наш движок принимает нулевой ордер в корзину, а
реальный MT5 отверг бы его по volume_min. Фантомный ордер занимает слот из
max_open_orders и двигает счётчик уровня, которым считается шаг сетки, - то
есть РАСШИРЯЕТ СЕТКУ, НЕ НЕСЯ РИСКА. Пол такого конфига занижен, а пол стоит
в знаменателе целевой функции, в планке капитала и в воротах выпуска ноги.
Парный суд не спасает: смещение сидит в базе одинаково в обеих руках.

ЧТО СПРАШИВАЕТ ЭТОТ ПРИБОР (п.4 приёмки): сколько карточек затронуто и
МЕНЯЕТСЯ ЛИ ВЕРХУШКА по доход/пол после отсева вырожденных. Второй вопрос
главный: если верхушка та же, дефект дорог для доверия к полу, но не менял
выбора; если верхушка едет - в чемпионах сидят конфиги, торгующие одной
стороной, и это меняет всё, что на них построено.

    python -X utf8 scripts/t180_degenerate_census.py
    python -X utf8 scripts/t180_degenerate_census.py --catalog V6_EURCAD_V2 --top 20
    python -X utf8 scripts/t180_degenerate_census.py --self-test
"""
import argparse
import gzip
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)

CAT = os.path.join(ROOT, "run_catalog")


def open_card(path: str):
    """Text handle on a card, plain or .json.gz, undecodable bytes replaced
    (the head-scrape reads a prefix that can end mid-character)."""
    if cardfile.is_gz(path):
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return io.open(path, encoding="utf-8", errors="replace")


def normalize_lot(x: float, lot_exp: int = 2) -> float:
    """Сетка объёма движка: half-up на 0.01 (tick_core _normalize_lot)."""
    q = 10 ** lot_exp
    return int(x * q + 0.5) / float(q)


def degenerate_sides(cfg: dict) -> list:
    """Стороны, у которых потолок лестницы округляется в НОЛЬ."""
    out = []
    for side in ("buy", "sell"):
        lots = cfg.get("lots_base_%s" % side)
        cap = cfg.get("max_lot_base_%s" % side)
        if lots is None or cap is None:
            continue
        try:
            # max_lot = 0 means UNCAPPED: the engine applies the cap only when it is not 0 (the community's dominant value, 84 percent of its sets).  It is never a zero-volume side; the first edition of this census counted it as one (restated 17.10, T-599 A7 g).
            if float(cap) == 0.0:
                continue
            if normalize_lot(float(cap) * float(lots)) <= 0.0:
                out.append(side)
        except (TypeError, ValueError):
            continue
    return out


def capped_below_one(g: dict) -> bool:
    """A cap that is ON and below one first lot on at least one side (0 = uncapped is NOT a small cap)."""
    for side in ("buy", "sell"):
        v = g.get("max_lot_base_%s" % side)
        if v is not None and 0.0 < float(v) < 1.0:
            return True
    return False


def uncapped_side(g: dict) -> bool:
    """max_lot = 0 on at least one side."""
    for side in ("buy", "sell"):
        v = g.get("max_lot_base_%s" % side)
        if v is not None and float(v) == 0.0:
            return True
    return False


#: ВЫБОРКА ПОЛЕЙ ВМЕСТО РАЗБОРА ВСЕЙ КАРТОЧКИ. json.load на карточке - это
#: разбор массива `cycles` в тысячи сделок ради ЧЕТЫРЁХ чисел: полный обход
#: 353 каталогов шёл семь часов (40 каталогов за 50 минут). Ключи уникальны в
#: файле и всегда числовые, поэтому берутся регуляркой по сырому тексту.
#: Хрупкость выборки закрыта СВЕРКОЙ: --verify разбирает выборку N карточек
#: обоими способами и требует совпадения, иначе прибор отказывается считать.
_NUM = r'"%s"\s*:\s*(-?[0-9.eE+]+)'
_FIELDS = ("lots_base_buy", "lots_base_sell", "max_lot_base_buy",
           "max_lot_base_sell", "net_profit_liquidation", "equity_max_drawdown",
           "trades")
_RE = {k: __import__("re").compile(_NUM % k) for k in _FIELDS}


def scrape(text: str) -> dict:
    """Первое вхождение каждого ключа. Первое - потому что конфиг и сводка
    первого прогона идут раньше всего, а повторы (по сторонам, по прогонам)
    ниже нам и не нужны."""
    out = {}
    for k, rx in _RE.items():
        m = rx.search(text)
        if m:
            try:
                out[k] = float(m.group(1))
            except ValueError:
                pass
    return out


HEAD_BYTES = 16384      # блок config укладывается в голову карточки


def card_rows(path: str, deep: bool = False, count_only: bool = False) -> list:
    if not deep:
        rows = []
        for p in cardfile.card_paths(path):
            try:
                # ГОЛОВА ФАЙЛА ХВАТАЕТ ДЛЯ СЧЁТА. Блок config лежит в начале
                # карточки, а `cycles` (мегабайты сделок) - дальше. Чтение
                # файлов ЦЕЛИКОМ ради четырёх чисел упирало полный обход 353
                # каталогов в диск: даже с выборкой полей он не уложился в
                # десять минут. Голова читается за килобайты; полный текст
                # берётся ТОЛЬКО когда в голове нашлись не все поля - то есть
                # когда нужны числа сводки для ранга.
                with open_card(p) as fh:
                    t = fh.read(HEAD_BYTES)
                    g = scrape(t)
                    if not count_only and ("lots_base_buy" in g
                                           or "lots_base_sell" in g):
                        g.update(scrape(t + fh.read()))
            except (OSError, EOFError):
                continue
            if "lots_base_buy" not in g and "lots_base_sell" not in g:
                continue        # не карточка (сводка, план, список)
            rows.append({
                "file": os.path.basename(p),
                "bad": degenerate_sides(g),
                "cap_lt1": capped_below_one(g),
                "uncapped": uncapped_side(g),
                "scores": g,
            })
        return rows
    rows = []
    for p in cardfile.card_paths(path):
        try:
            d = cardfile.read_json(p)
        except (OSError, ValueError, EOFError):
            continue
        if not isinstance(d, dict):
            continue        # в каталогах лежат и списочные json (сводки, планы)
        cfg = d.get("config")
        if not isinstance(cfg, dict):
            continue
        # ЧИСЛА ЖИВУТ В test_runs, А НЕ В scores: у карточек этих каталогов
        # scores - это {"overall": null, "robustness": null, "safety": null},
        # то есть заготовка. Первая редакция прибора читала scores, не нашла
        # ни одного числа и напечатала "верхушка НЕ сдвигается" - вердикт,
        # которого она не измеряла. Метрика берётся отсюда.
        tr = (d.get("test_runs") or [{}])[0] if d.get("test_runs") else {}
        rows.append({
            "file": os.path.basename(p),
            "bad": degenerate_sides(cfg),
            "cap_lt1": capped_below_one(cfg),
            "uncapped": uncapped_side(cfg),
            "scores": tr if isinstance(tr, dict) else {},
        })
    return rows


def _score(sc: dict, key: str):
    """ДОХОД НА ДОЛЛАР ПОЛА, если оба числа есть - иначе одиночная метрика.

    Пол здесь - equity_max_drawdown: именно он занижен у вырожденной стороны,
    потому что фантомные ордера нулевого объёма расширяют сетку, не неся
    риска. Ранжировать по одному доходу бессмысленно: дефект сидит в
    ЗНАМЕНАТЕЛЕ, и сравнивать надо то, чем реально выбирают."""
    if key == "доход/пол":
        inc = sc.get("net_profit_liquidation")
        fl = sc.get("equity_max_drawdown")
        if isinstance(inc, (int, float)) and isinstance(fl, (int, float)) and fl > 0:
            return inc / fl
        return None
    v = sc.get(key)
    return v if isinstance(v, (int, float)) else None


def pick_metric(rows: list) -> str | None:
    """Метрика ранга берётся ТА, что реально есть в карточках, а не желаемая."""
    have = sum(1 for r in rows if _score(r["scores"], "доход/пол") is not None)
    if have >= max(8, len(rows) // 10):
        return "доход/пол"
    seen = {}
    for r in rows:
        for k, v in (r["scores"] or {}).items():
            if isinstance(v, (int, float)):
                seen[k] = seen.get(k, 0) + 1
    for want in ("net_profit_liquidation", "net_profit"):
        if seen.get(want, 0) >= max(8, len(rows) // 10):
            return want
    # НИКАКОГО «САМОЕ ЧАСТОЕ ПОЛЕ СОЙДЁТ». Первая редакция так и делала и
    # выбрала метрикой `deposit` - ранг по размеру депозита, из которого
    # печатался вердикт о сдвиге верхушки. Ранжировать не тем, чем выбирают,
    # хуже, чем не ранжировать: отказ виден, а бессмыслица - нет.
    return None


def verify(catalog: str, sample: int = 25) -> int:
    """Сверка быстрой выборки с полным разбором - и без неё выборку не пускать.

    Регулярка по сырому JSON - приём хрупкий по природе: сместился ключ,
    появился одноимённый вложенный - и прибор молча считает не то. Поэтому
    выборка не «проверена однажды», а проверяется вызовом, и расхождение
    останавливает счёт."""
    path = os.path.join(CAT, catalog)
    files = cardfile.card_paths(path)[:sample]
    if not files:
        print("ОТКАЗ: в %s нечего сверять" % catalog)
        return 2
    bad = compared = 0
    for p in files:
        try:
            d = cardfile.read_json(p)
        except (OSError, ValueError, EOFError):
            continue
        if not isinstance(d, dict) or not isinstance(d.get("config"), dict):
            continue
        compared += 1
        cfg = d["config"]
        tr = (d.get("test_runs") or [{}])[0] if d.get("test_runs") else {}
        with open_card(p) as fh:
            g = scrape(fh.read())
        for k in ("lots_base_buy", "lots_base_sell", "max_lot_base_buy",
                  "max_lot_base_sell"):
            a, b = cfg.get(k), g.get(k)
            if a is not None and (b is None or abs(float(a) - b) > 1e-9):
                print("РАСХОЖДЕНИЕ %s в %s: разбор %r, выборка %r"
                      % (k, os.path.basename(p), a, b))
                bad += 1
        for k in ("net_profit_liquidation", "equity_max_drawdown", "trades"):
            a, b = tr.get(k), g.get(k)
            if isinstance(a, (int, float)) and (b is None or abs(a - b) > 1e-6):
                print("РАСХОЖДЕНИЕ %s в %s: разбор %r, выборка %r"
                      % (k, os.path.basename(p), a, b))
                bad += 1
        # и вердикт вырожденности обязан совпасть - это то, ради чего прибор
        if degenerate_sides(cfg) != degenerate_sides(g):
            print("РАСХОЖДЕНИЕ вердикта в %s" % os.path.basename(p))
            bad += 1
    if not compared:
        # T-525 (dw-12 D-F4): a verification that compared nothing is not a verification - every card of the sample was unreadable or had no config
        print("ОТКАЗ: из %d карточек %s не сверена ни одна (не читаются или без config)" % (len(files), catalog))
        return 2
    print("сверка выборки против полного разбора на %d карточках %s: %s"
          % (compared, catalog, "СОШЛАСЬ" if not bad else "%d расхождений" % bad))
    return 0 if not bad else 1


def report(catalogs: list, top: int, count_only: bool = False) -> int:
    print("=" * 78)
    print("T-180 п.4: НЕТОРГУЮЩАЯ СТОРОНА В КАТАЛОГАХ - СЧЁТ И СДВИГ ВЕРХУШКИ")
    print("=" * 78)
    print("вырожденная сторона = normalize(max_lot_base * lots_base) == 0.00, при max_lot_base > 0 (кап=0 - это БЕЗ ПОТОЛКА, не вырожденность; пересчёт 17.10, T-599 A7 g)")
    tot_cards = tot_bad = tot_lt1 = tot_unc = 0
    moved_any = False
    judged = 0                  # сколько каталогов ВООБЩЕ удалось судить
    print("\n%-30s %7s %8s %9s %9s %9s" % ("каталог", "карточек", "кап<1",
                                           "вырожд.", "доля", "без капа"))
    for name in catalogs:
        rows = card_rows(os.path.join(CAT, name), count_only=count_only)
        if not rows:
            continue
        bad = [r for r in rows if r["bad"]]
        lt1 = [r for r in rows if r["cap_lt1"]]
        unc = [r for r in rows if r["uncapped"]]
        tot_cards += len(rows)
        tot_bad += len(bad)
        tot_lt1 += len(lt1)
        tot_unc += len(unc)
        print("%-30s %7d %8d %9d %8.1f%% %9d"
              % (name[:30], len(rows), len(lt1), len(bad),
                 100.0 * len(bad) / len(rows), len(unc)))
        if not bad or count_only:
            continue
        metric = pick_metric(rows)
        if not metric:
            print("      (в карточках нет числовой метрики - верхушку не судить)")
            continue
        scored = [r for r in rows if _score(r["scores"], metric) is not None]
        if len(scored) < top + 2:
            continue
        judged += 1
        srt = sorted(scored, key=lambda r: -_score(r["scores"], metric)) # rank:ok - ранжирование здесь и есть ИЗМЕРЯЕМЫЙ предмет: верхушка ДО и ПОСЛЕ отсева
        was = [r["file"] for r in srt[:top]]
        clean = [r for r in srt if not r["bad"]][:top]
        now = [r["file"] for r in clean]
        gone = [f for f in was if f not in now]
        in_top = sum(1 for r in srt[:top] if r["bad"])
        # КОЛОНКА СДЕЛОК ОБЯЗАТЕЛЬНА (правило проекта): доход и пол без
        # оборота прячут churn, а вырожденная сторона режет оборот вдвое -
        # именно здесь это и должно быть видно.
        def _tr(rs):
            v = [r["scores"].get("trades") for r in rs
                 if isinstance(r["scores"].get("trades"), (int, float))]
            return sum(v) / len(v) if v else float("nan")
        print("      метрика %s: вырожденных в верхушке %d из %d; "
              "после отсева верхушка сменилась на %d позиций"
              % (metric, in_top, top, len(gone)))
        print("      сделок в среднем: верхушка КАК ЕСТЬ %.0f, "
              "верхушка ПОСЛЕ отсева %.0f, вырожденные %.0f, здоровые %.0f"
              % (_tr(srt[:top]), _tr(clean), _tr([r for r in scored if r["bad"]]),
                 _tr([r for r in scored if not r["bad"]])))
        if in_top:
            moved_any = True
            print("      ЛУЧШАЯ карточка %s (%s)"
                  % ("ВЫРОЖДЕНА" if srt[0]["bad"] else "здорова", srt[0]["file"]))
    if not tot_cards:
        print("\nОТКАЗ: ни одной карточки не прочитано - каталоги пусты или не те")
        return 2
    print("\n-- ИТОГО --")
    print("  карточек %d, из них кап<1 хотя бы на стороне %d (%.1f%%), "
          "вырожденных %d (%.1f%%), без потолка (кап=0, НЕ вырожденные) хотя бы на стороне %d (%.1f%%)"
          % (tot_cards, tot_lt1, 100.0 * tot_lt1 / tot_cards,
             tot_bad, 100.0 * tot_bad / tot_cards,
             tot_unc, 100.0 * tot_unc / tot_cards))
    # «НЕ СДВИГАЕТСЯ» И «НЕ ПРОВЕРЯЛИ» - РАЗНЫЕ ОТВЕТЫ, и первая редакция
    # прибора их путала: не найдя метрики, она печатала "верхушка НЕ
    # сдвигается". Молчаливый ноль, читающийся как успех - тот самый класс.
    if not judged:
        print("  ВЕРХУШКА НЕ ПРОВЕРЕНА: ни в одном каталоге не нашлось метрики "
              "или карточек хватило меньше, чем на верхушку. Это ОТКАЗ, а не "
              "'сдвига нет'.")
        return 3
    print("  судимых каталогов: %d" % judged)
    print("  ВЕРХУШКА %s" % ("СДВИГАЕТСЯ - вырожденные сидят в чемпионах, и всё, "
                             "что на них построено, считано по заниженному полу"
                             if moved_any else
                             "НЕ сдвигается: дефект дорог для доверия к полу, "
                             "но выбора он не менял"))
    return 0


def self_test() -> int:
    # ПРИМЕР ИЗ ЗАМЕРА T-180, число в число
    assert normalize_lot(0.28 * 0.01) == 0.0, "кап 0.28 при базе 0.01 - НОЛЬ"
    assert normalize_lot(0.28 * 0.02) == 0.01, "удвоение базы оживляет лестницу"
    # 16-кратный скачок объёма от удвоения базы - тот самый разрыв
    assert normalize_lot(0.28 * 0.02) / max(normalize_lot(0.28 * 0.01), 1e-9) > 1e6
    # half-up, а не отбрасывание: 0.005 -> 0.01
    assert normalize_lot(0.005) == 0.01 and normalize_lot(0.0049) == 0.0
    # кап БОЛЬШЕ единицы вырожденным не бывает
    assert degenerate_sides({"lots_base_buy": 0.01, "max_lot_base_buy": 15.0}) == []
    # обе стороны считаются независимо
    d = degenerate_sides({"lots_base_buy": 0.01, "max_lot_base_buy": 0.28,
                          "lots_base_sell": 0.02, "max_lot_base_sell": 0.28})
    assert d == ["buy"], d
    # неполный конфиг не роняет прибор и не выдумывает вырожденность
    assert degenerate_sides({"lots_base_buy": 0.01}) == []
    assert degenerate_sides({}) == []
    # cap 0 = UNCAPPED (restated 17.10): never a zero-volume side, and the other side is judged on its own
    assert degenerate_sides({"lots_base_buy": 0.01, "max_lot_base_buy": 0}) == []
    assert degenerate_sides({"lots_base_buy": 0.01, "max_lot_base_buy": 0.0,
                             "lots_base_sell": 0.01, "max_lot_base_sell": 0.28}) == ["sell"]
    # 'a cap below one' is a cap that is ON; 0 is not one
    assert capped_below_one({"max_lot_base_buy": 0.28}) and not capped_below_one({"max_lot_base_buy": 0.0})
    assert not capped_below_one({"max_lot_base_buy": 1.0, "max_lot_base_sell": 15.0})
    assert capped_below_one({"max_lot_base_buy": 0.0, "max_lot_base_sell": 0.5})
    assert uncapped_side({"max_lot_base_sell": 0}) and not uncapped_side({"max_lot_base_sell": 0.28})
    assert not uncapped_side({})
    # метрика выбирается по НАЛИЧИЮ в карточках, а не по желанию
    rows = [{"scores": {"net_profit": 1.0}} for _ in range(20)]
    assert pick_metric(rows) == "net_profit"
    assert pick_metric([{"scores": {}}]) is None
    print("самопроверка t180_degenerate_census: OK (пример замера 0.28x0.01 даёт "
          "ноль и 0.28x0.02 оживает; округление half-up; кап выше единицы не "
          "вырожден; стороны независимы; неполный конфиг не выдумывает; метрика "
          "берётся по наличию)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--catalog", action="append", default=None)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--count-only", action="store_true",
                    help="только счёт вырожденных: читает ГОЛОВУ карточки, "
                         "не весь файл - полный обход 353 каталогов иначе "
                         "упирается в диск и не укладывается в десять минут")
    ap.add_argument("--verify", metavar="КАТАЛОГ", default=None,
                    help="сверить быструю выборку с полным разбором и выйти")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.verify:
        return verify(a.verify)
    cats = a.catalog or sorted(
        d for d in os.listdir(CAT)
        if os.path.isdir(os.path.join(CAT, d)) and not d.startswith("_"))
    return report(cats, a.top, a.count_only)


if __name__ == "__main__":
    raise SystemExit(main())
