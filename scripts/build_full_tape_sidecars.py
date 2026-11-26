# -*- coding: utf-8 -*-
"""Достроить сайдкары ПОЛНОЙ ленты символа - по одной копии на машину вместо копии в воркере.

T-281. Подокно теперь отдаётся ВИДОМ на сайдкары покрывающего окна (tick_cache.py), и это
работает ровно там, где сайдкары покрывающего окна есть. На 13.09 они были у трёх ног из
двенадцати - у остальных вид брать не с чего, и воркер по-прежнему поднимал pandas-фрейм
всей ленты в приватную память.

ЦЕНА И ПРЕДОХРАНИТЕЛЬ. Сайдкары стоят 24 байта на тик: около 3 ГБ на четырёхлетнюю ленту
одной ноги, порядка 27 ГБ на девять недостающих при 40 свободных. Поэтому перед КАЖДОЙ
ногой проверяется остаток, и работа прекращается, не доходя до порога. Том, доведённый до
нуля, контроллер гасит без предупреждения, и этот проект уже терял так ночь (T-250) -
здесь поэтому не «постараемся влезть», а «остановимся заранее».

Строит ровно то, чего нет: у ноги с готовыми сайдкарами ничего не делает и говорит об этом.

    python -X utf8 scripts/build_full_tape_sidecars.py --plan
    python -X utf8 scripts/build_full_tape_sidecars.py --apply
    python -X utf8 scripts/build_full_tape_sidecars.py --self-test
"""
import argparse
import glob
import os
import re
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

#: ниже этого остатка не начинаем ещё одну ногу, МБ
FREE_FLOOR_MB = 12000
#: имя тикового parquet: SYMBOL_YYYY-MM-DD_YYYY-MM-DD_<hash>.parquet (без _rates)
NAME_RE = re.compile(r"^([A-Z0-9]+)_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_[0-9a-f]+\.parquet$")


def widest_windows(cache_dir: str) -> dict:
    """{символ: (путь, начало, конец, дней)} - самое широкое ТИКОВОЕ окно каждой ноги."""
    best = {}
    for p in glob.glob(os.path.join(cache_dir, "*.parquet")):
        name = os.path.basename(p)
        if "_rates" in name or name.startswith(("M1_", "H1_", "M5_")):
            continue
        m = NAME_RE.match(name)
        if not m:
            continue
        sym, a, b = m.group(1), m.group(2), m.group(3)
        import datetime as dt
        days = (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days
        cur = best.get(sym)
        if cur is None or days > cur[3]:
            best[sym] = (p, a, b, days)
    return best


def missing_sidecars(path: str, suffixes) -> list:
    return [path + s for s in suffixes if not os.path.exists(path + s)]


def free_mb(path: str) -> float:
    return shutil.disk_usage(path).free / (1024.0 * 1024.0)


def plan(cache_dir: str, suffixes) -> list:
    """[(символ, путь, чего не хватает, оценка МБ)] - что предстоит построить."""
    out = []
    for sym, (p, a, b, days) in sorted(widest_windows(cache_dir).items()):
        miss = missing_sidecars(p, suffixes)
        if not miss:
            continue
        # оценка: сайдкары суммарно 24 байта на тик, а parquet примерно 9.1 - значит
        # around 2.6x от размера parquet; берём с запасом
        est = os.path.getsize(p) / (1024.0 * 1024.0) * 2.7 * (len(miss) / max(1, len(suffixes)))
        out.append((sym, p, miss, est, "%s..%s" % (a, b)))
    return out


def self_test() -> int:
    import tempfile, datetime as dt                            # noqa: E401
    d = tempfile.mkdtemp()
    for n in ("EURUSD_2022-06-01_2026-07-15_abc123.parquet",
              "EURUSD_2024-01-01_2024-06-01_def456.parquet",
              "M1_2024-07-01_2025-07-06_aaa111_rates.parquet",
              "EURUSD_2022-06-01_2026-07-15_abc123.parquet.times.npy"):
        open(os.path.join(d, n), "w").close()
    w = widest_windows(d)
    # САМОЕ ШИРОКОЕ, а не первое попавшееся; бары в расчёт не идут
    assert set(w) == {"EURUSD"}, w
    assert w["EURUSD"][3] > 1400, w["EURUSD"]
    sfx = (".times.npy", ".bid.npy", ".ask.npy")
    miss = missing_sidecars(w["EURUSD"][0], sfx)
    assert len(miss) == 2 and all(m.endswith((".bid.npy", ".ask.npy")) for m in miss), miss
    # ПЛАН НЕ ВКЛЮЧАЕТ ГОТОВОЕ: у ноги со всеми сайдкарами делать нечего
    for s in sfx:
        open(w["EURUSD"][0] + s, "w").close()
    assert plan(d, sfx) == []
    print("самопроверка build_full_tape_sidecars: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache-dir", default="/data/tick_cache")
    ap.add_argument("--symbols", default="", help="через запятую; по умолчанию все найденные")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--floor-mb", type=float, default=FREE_FLOOR_MB)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    from python_bridge import tick_cache
    sfx = tuple(s for s, _c in tick_cache._SIDECARS)
    todo = plan(a.cache_dir, sfx)
    if a.symbols:
        want = {x.strip().upper() for x in a.symbols.split(",") if x.strip()}
        todo = [t for t in todo if t[0] in want]

    print("КЭШ: %s | свободно %.0f МБ | порог остановки %.0f МБ"
          % (a.cache_dir, free_mb(a.cache_dir), a.floor_mb))
    if not todo:
        print("строить нечего: у всех найденных ног сайдкары полной ленты на месте")
        return 0
    total = sum(t[3] for t in todo)
    print("ног к достройке: %d, оценка %.0f МБ" % (len(todo), total))
    for sym, p, miss, est, win in todo:
        print("  %-8s %s  не хватает %d из %d, около %.0f МБ" % (sym, win, len(miss), len(sfx), est))
    if not a.apply:
        print("\nэто план. Запуск: --apply")
        return 0

    import datetime as dt
    built = 0
    for sym, p, miss, est, win in todo:
        left = free_mb(a.cache_dir)
        if left - est < a.floor_mb:
            print("СТОП перед %s: осталось %.0f МБ, нога просит %.0f, порог %.0f"
                  % (sym, left, est, a.floor_mb))
            print("   (это не сбой, а предохранитель: том, доведённый до нуля, гасят без слова)")
            break
        a_s, b_s = win.split("..")
        t0 = time.time()
        try:
            tick_cache.load_or_fetch_mmap(
                sym, dt.datetime.fromisoformat(a_s), dt.datetime.fromisoformat(b_s),
                cache_dir=a.cache_dir, require_cache=True)
        except Exception as e:                                 # noqa: BLE001
            print("  %-8s НЕ вышло: %s" % (sym, str(e)[:90]))
            continue
        still = missing_sidecars(p, sfx)
        built += 1
        print("  %-8s готово за %.0f с, не хватает теперь %d, свободно %.0f МБ"
              % (sym, time.time() - t0, len(still), free_mb(a.cache_dir)))
    print("достроено ног: %d из %d" % (built, len(todo)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
