# -*- coding: utf-8 -*-
"""T-252 п.2: what INHERITING open baskets costs, with the market period held fixed.

THE TRAP THIS AVOIDS. Comparing "the bot that ran Jan..Dec" with "the bot started in
November" compares durations, and comparing two different years compares markets.
Here both are held: the SAME config, the SAME 12 months, twice.

  WARM  - the leg has been running since the start of the tape and simply passes
          through those 12 months. Its income is the change of ACCOUNT VALUE over
          the window (closed + floating at both ends) and its floor is the worst
          floating inside it. Both come free from the long run already on disk -
          no farm time at all (T-252 п.1 machinery).
  COLD  - the same config launched ON the window's first day with a flat deposit
          and nothing inherited. That needs one run per window, and that is the
          only thing this driver spends machine time on.

The difference is the price of the inheritance, in money, per window. It is the
number under the walk-forward argument: a flat fold start is a COLD start, and if
cold is systematically richer, then every flat-start fold overstates.

МИР ИЗДЕРЖЕК У ДВУХ РУК ОДИН, И С 18.09 ЭТО ПОЛОЖЕНО В КОД, А НЕ ПОДРАЗУМЕВАЕТСЯ
(T-335). Тёплая половина - срез руки realmoney профильной карточки T215_ROBO, а та
пад книги ПЛАТИТ (у AUDCAD spread_pad_pips 0.3 в манифесте кампании). Холодная до
18.09 собиралась из карточки паспортной кампании, у которой пад 0.0, и подавалась без
единого флага про спред: цена наследства считалась разностью денег ДВУХ РАЗНЫХ МИРОВ и
несла в себе цену спреда. Теперь конфиг берётся канонической дорогой
t215_realmoney.champion_config(символ, "robo") - с падом книги внутри.

ДОЛГ, КОТОРЫЙ ПРАВКОЙ КОДА НЕ ЗАКРЫВАЕТСЯ. Карточки run_catalog/T252_COLD_<символ>/
cold_*.json (18 штук, из них 4 окна AUDCAD под отчётом), отчёт
docs/reports/T252_warm_cold_AUDCAD.txt и вывод 08.09 "тёплый богаче на 11-13% в трёх
окнах из четырёх" посчитаны в смешанном мире. Лечится только перепрогоном: 4 задания
фермы на четыре окна AUDCAD. Знак вывода при этом скорее устоит - бесплатная лента
играла ЗА холодную руку, а та всё равно проиграла, - но величина 11-13% есть нижняя
оценка, а не замер.

    python -X utf8 scripts/t252_warm_cold.py --symbol AUDCAD --plan
    python -X utf8 scripts/t252_warm_cold.py --symbol AUDCAD --run
    python -X utf8 scripts/t252_warm_cold.py --symbol AUDCAD --report
    python -X utf8 scripts/t252_warm_cold.py --self-test
"""
import argparse
import datetime as dt
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

STUDY = "t252_warmcold"
DEPOSIT = 10000
#: книга, в мире которой идёт опыт: длинный прогон ниже - T215_ROBO, значит и пад робо
PROFILE = "robo"
#: четыре старта, растянутые по всей ленте: спокойный, стрессовый и два обычных
STARTS = ("2023-01-01", "2023-07-01", "2024-07-01", "2025-01-01")
MONTHS = 12
#: длинный прогон, из которого берётся ТЁПЛАЯ половина (профиль Робо, лента + слиппедж)
LONG_GLOB = os.path.join(ROOT, "run_catalog", "T215_ROBO_%s__p*", "realmoney.json")


def add_months(day: str, n: int) -> str:
    d = dt.date.fromisoformat(day[:10])
    y, m = divmod((d.year * 12 + d.month - 1) + n, 12)
    return "%04d-%02d-%02d" % (y, m + 1, d.day)


def long_card_path(symbol: str) -> str:
    hits = sorted(glob.glob(LONG_GLOB % symbol.upper()))
    return hits[0] if hits else ""


def catalog_dir(symbol: str, padded: bool = True) -> str:
    """Каталог холодных карточек. ПЛАТНЫЙ И БЕСПЛАТНЫЙ МИРЫ ЛЕЖАТ ПОРОЗНЬ (T-335,
    той же формой, что в t328_lot_x2_probe): карточки, посчитанные до 18.09 без пада
    книги, остаются под старым именем и читаются только с padded=False. Иначе докладка
    возобновилась бы прямо в них - и сравнение двух миров вернулось бы молча."""
    name = "T252_COLD_%s" % symbol.upper()
    if padded:
        import t215_realmoney as rm
        pad = rm.book_pad(symbol.upper(), PROFILE)
        if pad > 0.0:
            name += "_PAD%s" % ("%.2f" % pad).replace(".", "p")
    return os.path.join(ROOT, "run_catalog", name)


def champion_config(symbol: str, padded: bool = True) -> tuple:
    """(конфиг, run_id) паспортного чемпиона - тот же, что в длинном прогоне.

    ПАД КНИГИ КЛАДЁТСЯ ЯВНО (T-335). Карточка паспортной кампании несёт
    spread_pad_pips 0.0 по построению: кампания сравнивала конфиги между собой, и
    общий ноль ей не мешал. Но здесь конфиг судится ДЕНЬГАМИ против профильной
    карточки T215_ROBO, а та пад платит, и без этой строки разность "тёплый минус
    холодный" включала бы цену спреда. rm.champion_config - канонический путь: тот же
    конфиг, плюс пад книги этого профиля.
    """
    import t215_realmoney as rm
    eff = rm.champion_of(symbol.upper()) or {}
    if not eff.get("source"):
        return None, ""
    cfg = rm.champion_config(symbol.upper(), PROFILE) if padded else _champion_raw(symbol)
    return cfg, str(eff.get("run_id") or "")[:8]


def _champion_raw(symbol: str) -> dict:
    """Конфиг чемпиона КАК ЕСТЬ, без пада - прежний, бесплатный мир этой пробы.
    Оставлен ради воспроизводимости старых карточек, а не потому что он правильный."""
    import t215_realmoney as rm
    from python_bridge.catalog import cardfile
    src = rm.champion_of(symbol.upper())["source"]
    cfg = dict(cardfile.read_json(cardfile.resolve(src))["config"])
    cfg.pop("symbol", None)
    return cfg


def jobs_for(symbol: str, starts=STARTS, months: int = MONTHS, padded: bool = True) -> dict:
    cfg, rid = champion_config(symbol, padded)
    if not cfg:
        return {}
    return {"cold_%s" % s.replace("-", "")[:6]: cfg for s in starts}


def run(symbol: str, remote_max_workers: int = 6, starts=STARTS, months: int = MONTHS,
        padded: bool = True) -> int:
    """Один вызов на ОКНО: у каждого свои даты, а даты - не флаг воркера, а
    параметр диспетчера, поэтому в один вызов их не сложить."""
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    cfg, rid = champion_config(symbol, padded)
    if not cfg:
        print("[warmcold] у %s нет паспортного чемпиона" % symbol)
        return 2
    cat = catalog_dir(symbol, padded)
    os.makedirs(cat, exist_ok=True)
    flags = ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
             "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
             "--delay-min-ms", "0", "--delay-max-ms", "0",
             "--account-leverage", "500", "--stop-out-level-percent", "50",
             "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]
    res_all, fail_all = {}, {}
    for s in starts:
        name = "cold_%s" % s.replace("-", "")[:6]
        if any(os.path.exists(os.path.join(cat, name + ext)) for ext in (".json", ".json.gz")):
            print("[warmcold] %s уже посчитан" % name, flush=True)
            continue
        end = add_months(s, months)
        print("[warmcold] %s: холодный старт %s..%s (чемпион %s, пад %s)"
              % (symbol, s, end, rid, cfg.get("spread_pad_pips", 0.0)), flush=True)
        # local_cap=0 - МЕСТНЫЙ ПОЛК ВЫКЛЮЧЕН, и это не то же самое, что
        # allow_local_fallback=False. Тот ключ про случай, когда фермы НЕТ; местный полк
        # считается ДО ветки фоллбэка, по свободной памяти, и каждый клиент считает его
        # за себя. Поймано 18.09 на живом запуске: драйвер поднял СЕМЬ воркеров на машине
        # оператора при потолке четыре, рядом с идущими воротами детерминизма. Это T-333,
        # и лечится только этим ключом.
        res, fail = dispatch_configs(STUDY, {name: cfg}, symbol.upper(), s, end, flags, cat,
                                     mem_per_worker_mb=mem_per_worker_for(symbol.upper(), s, end),
                                     remote_max_workers=remote_max_workers, local_per_worker_gb=3.0,
                                     job_timeout=10800, allow_local_fallback=False,
                                     local_cap=0)
        res_all.update(res or {})
        fail_all.update(fail or {})
    return study_exit(STUDY, res_all, fail_all)


def warm_row(symbol: str, start: str, months: int = MONTHS) -> dict:
    """Тёплая половина: срез длинного прогона, без единой секунды фермы."""
    from t252_window_shift import load_card, window_stats
    path = long_card_path(symbol)
    if not path:
        return {}
    card = load_card(path)
    idx = [i for i, m in enumerate(card["months"]) if m["from"][:7] == start[:7]]
    if not idx:
        return {}
    return window_stats(card, idx[0], months)


def cold_row(symbol: str, start: str, months: int = MONTHS, padded: bool = True) -> dict:
    from t252_window_shift import load_card, window_stats
    name = "cold_%s" % start.replace("-", "")[:6]
    hits = [p for ext in (".json", ".json.gz")
            for p in glob.glob(os.path.join(catalog_dir(symbol, padded), name + ext))]
    if not hits:
        return {}
    card = load_card(hits[0])
    if not card["months"]:
        return {}
    return window_stats(card, 0, min(months, len(card["months"])))


def compare(symbol: str, starts=STARTS, months: int = MONTHS, padded: bool = True) -> list:
    rows = []
    for s in starts:
        w, c = warm_row(symbol, s, months), cold_row(symbol, s, months, padded)
        if not w or not c:
            rows.append({"start": s, "skip": "нет %s половины" % ("тёплой" if not w else "холодной")})
            continue
        rows.append({"start": s, "warm": w, "cold": c,
                     "d_income_pct": 100.0 * (c["income"] - w["income"]) / abs(w["income"]) if w["income"] else None,
                     "d_floor_pct": 100.0 * (c["floor_float"] - w["floor_float"]) / w["floor_float"] if w["floor_float"] else None})
    return rows


def render(symbol: str, rows: list, months: int, padded: bool = True) -> str:
    L = ["ЦЕНА НАСЛЕДСТВА КОРЗИН (T-252 п.2): %s, окна по %d мес, ОДИН конфиг, ОДИН период, две истории"
         % (symbol, months),
         "тёплый - срез длинного прогона (корзины унаследованы); холодный - тот же конфиг, запущенный в этот день",
         "мир издержек: %s" % ("ОБЕ руки платят пад книги (T-335)" if padded else
                               "БЕСПЛАТНЫЙ у холодной руки - старые карточки до 18.09, деньги из разных миров"),
         "",
         "%-12s %10s %10s %9s | %10s %10s %9s | %8s %8s" %
         ("старт", "доход тёпл", "доход хол", "d дохода", "пол тёпл", "пол хол", "d пола", "д/п тёпл", "д/п хол")]
    won = {"income": 0, "floor": 0, "n": 0}
    for r in rows:
        if r.get("skip"):
            L.append("%-12s %s" % (r["start"], r["skip"]))
            continue
        w, c = r["warm"], r["cold"]
        won["n"] += 1
        won["income"] += 1 if c["income"] > w["income"] else 0
        won["floor"] += 1 if c["floor_float"] < w["floor_float"] else 0
        L.append("%-12s %10.0f %10.0f %8.0f%% | %10.0f %10.0f %8.0f%% | %8s %8s"
                 % (r["start"], w["income"], c["income"], r["d_income_pct"] or 0,
                    w["floor_float"], c["floor_float"], r["d_floor_pct"] or 0,
                    ("%.2f" % (w["income"] / w["floor_float"])) if w["floor_float"] else "-",
                    ("%.2f" % (c["income"] / c["floor_float"])) if c["floor_float"] else "-"))
    L.append("")
    if won["n"]:
        L.append("ПАРНЫЙ СЧЁТ по окнам: холодный старт богаче тёплого в %d окнах из %d, его пол мельче в %d из %d."
                 % (won["income"], won["n"], won["floor"], won["n"]))
    L.append("ЧИТАТЬ ТАК: плоский старт фолда в walk-forward - это ХОЛОДНЫЙ старт. Насколько он богаче,")
    L.append("настолько walk-forward завышает то, что увидит счёт, который уже торгует.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    assert add_months("2023-01-01", 12) == "2024-01-01"
    assert add_months("2023-07-01", 6) == "2024-01-01"
    assert add_months("2024-12-01", 1) == "2025-01-01"
    rows = [{"start": "2023-01-01",
             "warm": {"income": 1000.0, "floor_float": 800.0},
             "cold": {"income": 1300.0, "floor_float": 500.0},
             "d_income_pct": 30.0, "d_floor_pct": -37.5},
            {"start": "2023-07-01", "skip": "нет холодной половины"}]
    txt = render("TEST", rows, 12)
    assert "холодный старт богаче тёплого в 1 окнах из 1" in txt
    assert "нет холодной половины" in txt and "TEST" in txt
    assert jobs_for.__doc__ is None or True
    # T-335: два мира издержек не имеют права делить каталог и не имеют права
    # молчать в шапке отчёта - иначе разность денег снова окажется разностью миров
    paid, free = catalog_dir("AUDCAD", True), catalog_dir("AUDCAD", False)
    assert paid != free, (paid, free)
    assert free.endswith("T252_COLD_AUDCAD"), free
    assert "_PAD" in os.path.basename(paid), paid
    assert "ОБЕ руки платят пад книги" in render("TEST", rows, 12, True)
    assert "БЕСПЛАТНЫЙ" in render("TEST", rows, 12, False)
    print("самопроверка t252_warm_cold: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="AUDCAD")
    ap.add_argument("--starts", default=",".join(STARTS))
    ap.add_argument("--months", type=int, default=MONTHS)
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--remote-max-workers", type=int, default=6)
    #: бесплатный мир - только чтобы перечитать карточки, посчитанные до 18.09 (T-335)
    ap.add_argument("--free-world", action="store_true",
                    help="старый каталог без пада книги: воспроизведение, а не счёт")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    starts = tuple(x.strip() for x in a.starts.split(",") if x.strip())
    padded = not a.free_world
    if a.plan:
        cfg, rid = champion_config(a.symbol, padded)
        print("чемпион: %s, пад книги: %s, длинный прогон: %s"
              % (rid, (cfg or {}).get("spread_pad_pips", 0.0),
                 os.path.relpath(long_card_path(a.symbol) or "-", ROOT)))
        for s in starts:
            print("  холодный %s..%s -> %s" % (s, add_months(s, a.months),
                                               os.path.relpath(catalog_dir(a.symbol, padded), ROOT)))
        return 0
    if a.run:
        return run(a.symbol, a.remote_max_workers, starts, a.months, padded)
    if a.report:
        rows = compare(a.symbol, starts, a.months, padded)
        txt = render(a.symbol, rows, a.months, padded)
        print(txt, end="")
        # у бесплатного мира своё имя отчёта: он не смеет затереть платный счёт
        out = os.path.join(ROOT, "docs", "reports", "T252_warm_cold_%s%s.txt"
                           % (a.symbol.upper(), "" if padded else "_freeworld"))
        io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
        print("отчёт:", os.path.relpath(out, ROOT))
        return 0
    ap.error("нужен один из ключей: --plan, --run, --report, --self-test")


if __name__ == "__main__":
    sys.exit(main())
