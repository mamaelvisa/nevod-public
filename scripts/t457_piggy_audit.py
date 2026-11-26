# -*- coding: utf-8 -*-
"""T-457: всё, что судила машина вывода «раз в месяц», пересчитать режимом копилки.

ЗАЧЕМ. Оператор 24.09: "настоящее правило, по которому надо проводить тесты - вывод в
копилку всего забранного по TP сразу же, и депозит рассчитываться должен исходя из того,
что накопления на счете денег поверх депозита не происходит". А машина вывода
t268_mutual_aid.withdrawal_machine с 11.09 выводила раз в 30 дней и только свободную
маржу: между выплатами и пока висела сетка, прибыль копилась на счёте подушкой. Ею
судили семь приборов (t275, t276, t286, t329, t331, t403, t450), около сорока отчётов.

КАК ОТДЕЛЯЕТСЯ ПРАВИЛО ОТ ВСЕГО ОСТАЛЬНОГО. Каждый отчёт прогоняется ДВАЖДЫ на одном и
том же коде и одних и тех же входах: старым правилом (monthly) и копилкой (tp). Разница
между этими двумя - это и есть цена правила, и ничего больше. Старый отчёт, лежащий в
docs/reports/, сравнивается со старым прогоном отдельно: если они расходятся, значит с
тех пор поменялись входы или код, и это называется, а не смешивается с правилом.

ОТЧЁТЫ НЕ ПЕРЕПИСЫВАЮТСЯ. Пересчёт копилкой ложится рядом со старым с суффиксом .piggy;
старый прогон заново - в logs/t457_legacy/ (это рабочий материал, числа из него попадают
в сводку T457_piggy_audit.txt, которая и есть улика).

КАК ПЕРЕКЛЮЧАЕТСЯ ПРАВИЛО. Не переменной окружения (правило денег не должно утекать в
чужие прогоны), а в СВОЁМ процессе: этот же скрипт с --exec ставит
t268_mutual_aid.WITHDRAW_MODE и исполняет прибор через runpy. Приборы не знают, что их
гоняют дважды.

    python -X utf8 scripts/t457_piggy_audit.py --list
    python -X utf8 scripts/t457_piggy_audit.py --run T331_grid_robo T403_withdrawable
    python -X utf8 scripts/t457_piggy_audit.py --run all
    python -X utf8 scripts/t457_piggy_audit.py --report
    python -X utf8 scripts/t457_piggy_audit.py --self-test
"""
import argparse
import difflib
import io
import os
import re
import runpy
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, ROOT)
sys.path.insert(0, SCRIPTS)

NL = chr(10)
REPORTS = os.path.join(ROOT, "docs", "reports")
LEGACY_DIR = os.path.join(ROOT, "logs", "t457_legacy")
OUT_TXT = os.path.join(REPORTS, "T457_piggy_audit.txt")
SUFFIX = ".piggy"
#: сколько изменившихся строк показывать на один отчёт - дальше счёт, а не текст
SHOW = 40

SHARES5 = "0,0.25,0.5,0.75,1.0"
GRID11 = "0.2,0.3,0.4,0.5,0.6,0.7,0.8,0.9,1.0,1.1,1.2"
GRID9 = "0.2,0.3,0.4,0.5,0.6,0.7,0.8,0.9,1.0"
SH4 = "0.3,0.5,0.7,1.0"
#: книга robo/cent до 17.09 - ровно те ноги, что покрывает марафон стартов T-260
BOOK12 = ("AUDCAD,AUDNZD,CADCHF,EURCAD,EURCHF,EURGBP,EURUSD,GBPCHF,GBPUSD,NZDCAD,"
          "NZDUSD,USDCAD")

#: РЕЕСТР ПРОГОНОВ. old - отчёт, как он лежит сейчас; tpl - шаблон --out для приборов,
#: которые выводят имя отчёта из шаблона (t450). Аргументы восстановлены по JSON самих
#: отчётов (там записаны профиль, доли, cap, flip) и по FINDINGS; верность восстановления
#: проверяет старый прогон: он обязан повторить старый отчёт.
RUNS = [
    # --- T-450: корзина матери, 24.09 ---------------------------------------------
    {"id": "T450_best_basket", "script": "t450_best_basket.py", "args": [],
     "old": "T450_best_basket.txt", "tpl": "T450_best_basket"},
    {"id": "T450_mother_basket", "script": "t450_best_basket.py", "args": ["--mother"],
     "old": "T450_mother_basket.txt", "tpl": "T450_best_basket"},
    {"id": "T450_mother_capital", "script": "t450_best_basket.py",
     "args": ["--recommend", "2"], "old": "T450_mother_capital.txt",
     "tpl": "T450_best_basket"},
    {"id": "T450_mother_capital_gate", "script": "t450_best_basket.py",
     "args": ["--recommend", "2", "--gate", "без-добора"],
     "old": "T450_mother_capital_gate.txt", "tpl": "T450_best_basket"},
    {"id": "T450_mother_capital_gate_fill", "script": "t450_best_basket.py",
     "args": ["--recommend", "2", "--gate", "с-добором"],
     "old": "T450_mother_capital_gate_fill.txt", "tpl": "T450_best_basket"},
    {"id": "T456_linear_legs", "script": "t450_best_basket.py", "args": ["--linear"],
     "old": "T456_linear_legs.txt", "tpl": "T450_best_basket"},
    # числа "при равном капитале 18 223" ушли оператору 24.09 из разовой прикидки,
    # отчёта у них нет - старого файла нет, есть только сравнение двух правил
    {"id": "T450_equal_capital", "script": "t450_best_basket.py",
     "args": ["--equal-capital", "18223"], "old": "T450_equal_capital.txt",
     "tpl": "T450_best_basket"},
    # --- T-403: сколько из дохода снимается, 21.09 --------------------------------
    {"id": "T403_withdrawable", "script": "t403_withdrawable.py", "args": [],
     "old": "T403_withdrawable.txt"},
    # --- T-276: машина вывода по дню рождения, 12.09 ------------------------------
    # Марафон стартов покрывает ровно ту книгу 12 ног, что была 12.09; сегодня в книге
    # 16 ног, и старт "со всеми ногами" не находится ни один (поймано 25.09: стартов 0).
    # Поэтому состав и депозит задаются явно - те, что стоят в шапке старого отчёта.
    {"id": "T276_withdraw_shift_robo", "script": "t276_withdraw_shift.py",
     "args": ["--profile", "robo", "--need", "12", "--capital", "29934"],
     "old": "T276_withdraw_shift_robo.txt"},
    {"id": "T276_withdraw_shift_cent", "script": "t276_withdraw_shift.py",
     "args": ["--profile", "cent", "--need", "12", "--capital", "28557"],
     "old": "T276_withdraw_shift_cent.txt"},
    # --- T-275: тесный тейк под цель регулярности, 17.09 --------------------------
    # Пять ног, у которых есть карточки тесного тейка (T-275: шестая, EURGBP, на x0.5
    # не посчитана); без --symbols прибор берёт всю сегодняшнюю книгу из 16 ног, и
    # рук с тесным тейком не находится ни одной (поймано 25.09).
    {"id": "T275_tp_regularity_robo", "script": "t275_close_early.py",
     "args": ["--profile", "robo", "--report-tp", "0.7,0.5",
              "--symbols", "AUDCAD,GBPCAD,NZDUSD,USDCAD,USDJPY"],
     "old": "T275_tp_regularity_robo.txt"},
    # --- T-286: снятие капиталоедов при равном капитале, 13-16.09 -----------------
    {"id": "T286_basket_trim", "script": "t286_basket_trim.py",
     "args": ["--profile", "cent", "--calibrate", "--drop", "EURGBP,AUDNZD"],
     "old": "T286_basket_trim.txt"},
    {"id": "T286_contrib_alfa", "script": "t286_basket_trim.py",
     "args": ["--profile", "alfa", "--calibrate", "--drop", "EURCHF,GBPCHF",
              "--holdout", "--share", SHARES5], "old": "T286_contrib_alfa.txt"},
    {"id": "T286_contrib_cent", "script": "t286_basket_trim.py",
     "args": ["--profile", "cent", "--calibrate", "--drop", "EURCHF,CADCHF,AUDNZD",
              "--holdout", "--share", SHARES5], "old": "T286_contrib_cent.txt"},
    # robo 16.09 - книга из 12 ног; сегодня в ней 16 (поймано 25.09: пол A 29 934
    # против 46 779). Книга того дня задаётся явно.
    {"id": "T286_contrib_robo", "script": "t286_basket_trim.py",
     "args": ["--profile", "robo", "--calibrate", "--holdout", "--share", SHARES5,
              "--symbols", BOOK12], "old": "T286_contrib_robo.txt"},
    {"id": "T286_nolift_robo", "script": "t286_basket_trim.py",
     "args": ["--profile", "robo", "--calibrate", "--holdout", "--share", "0.75,1.0",
              "--no-lift", "EURCHF", "--symbols", BOOK12], "old": "T286_nolift_robo.txt"},
    # --- T-329: турнир критериев состава, 16-17.09 ----------------------------------
    # Нынешний код прибора - это серия T329g (признак качества пола, книга 16 ног).
    # Серии T329, b, c, f той же ночи сделаны кодом, которого больше нет, и заменены
    # серией g за несколько часов - их не перепрогнать и незачем. Копилка кладётся под
    # СВОЙ префикс T329p: свод t329_digest собирает клетки глобом по префиксу, и файл
    # T329g_..._s0.5.piggy.json попал бы в свод старой серии.
] + [
    {"id": "T329g_criteria_%s_s%s" % (p, s), "script": "t329_composition_criteria.py",
     "args": ["--profile", p, "--budget-share", s],
     "old": "T329g_criteria_%s_s%s.txt" % (p, s),
     "piggy": "T329p_criteria_%s_s%s.txt" % (p, s),
     "legacy": os.path.join("docs", "reports", "T329g_criteria_%s_s%s.txt" % (p, s))}
    for p in ("alfa", "cent", "robo") for s in ("0.3", "0.5", "0.7")
] + [
    {"id": "T329g_digest", "script": "t329_digest.py",
     "args_tp": ["--prefix", "T329p"],
     "args_monthly": ["--prefix", "T329g", "--root", LEGACY_DIR],
     "old": "T329g_digest.txt", "piggy": "T329p_digest.txt"},
    # --- T-331: предложение книги, 17.09 -------------------------------------------
    {"id": "T331_book_offer_robo", "script": "t331_book_offer.py",
     "args": ["--profile", "robo", "--cap", "0.6", "--shares", SH4],
     "old": "T331_book_offer_robo.txt"},
    {"id": "T331_book_offer_robo_cap40", "script": "t331_book_offer.py",
     "args": ["--profile", "robo", "--cap", "0.4", "--shares", SH4],
     "old": "T331_book_offer_robo_cap40.txt"},
    {"id": "T331_book_offer_robo_cap60", "script": "t331_book_offer.py",
     "args": ["--profile", "robo", "--cap", "0.6", "--shares", SH4],
     "old": "T331_book_offer_robo_cap60.txt"},
    {"id": "T331_book_offer_alfa_cap0", "script": "t331_book_offer.py",
     "args": ["--profile", "alfa", "--shares", SH4], "old": "T331_book_offer_alfa_cap0.txt"},
    {"id": "T331_book_offer_alfa_cap0.6", "script": "t331_book_offer.py",
     "args": ["--profile", "alfa", "--cap", "0.6", "--shares", SH4],
     "old": "T331_book_offer_alfa_cap0.6.txt"},
    {"id": "T331_book_offer_cent_cap0", "script": "t331_book_offer.py",
     "args": ["--profile", "cent", "--shares", SH4], "old": "T331_book_offer_cent_cap0.txt"},
    {"id": "T331_book_offer_cent_cap0.6", "script": "t331_book_offer.py",
     "args": ["--profile", "cent", "--cap", "0.6", "--shares", SH4],
     "old": "T331_book_offer_cent_cap0.6.txt"},
    {"id": "T331_grid_robo", "script": "t331_book_offer.py",
     "args": ["--profile", "robo", "--shares", GRID11], "old": "T331_grid_robo.txt"},
    {"id": "T331_grid_robo_cap60", "script": "t331_book_offer.py",
     "args": ["--profile", "robo", "--cap", "0.6", "--shares", GRID11],
     "old": "T331_grid_robo_cap60.txt"},
    {"id": "T331_grid_robo_flip", "script": "t331_book_offer.py",
     "args": ["--profile", "robo", "--flip", "--shares", GRID9],
     "old": "T331_grid_robo_flip.txt"},
    {"id": "T331_survival_robo", "script": "t331_book_offer.py",
     "args": ["--profile", "robo", "--survival"], "old": "T331_survival_robo.txt"},
    {"id": "T331_survival_robo_flip", "script": "t331_book_offer.py",
     "args": ["--profile", "robo", "--survival", "--flip"],
     "old": "T331_survival_robo_flip.txt"},
    {"id": "T331_death_robo_s0.50", "script": "t331_book_offer.py",
     "args": ["--profile", "robo", "--explain-death", "0.5"],
     "old": "T331_death_robo_s0.50.txt"},
]


# ------------------------------------------------------------------ пути

def with_suffix(name: str, suffix: str = SUFFIX) -> str:
    """T331_grid_robo.txt -> T331_grid_robo.piggy.txt"""
    base, ext = os.path.splitext(name)
    return base + suffix + ext


def targets(run: dict, mode: str) -> tuple:
    """(что передать в --out, какой файл прибор на деле напишет) для режима."""
    if mode == "tp":
        d, suf = REPORTS, SUFFIX
        name = run.get("piggy") or with_suffix(run["old"], suf)
    else:
        d, suf = LEGACY_DIR, ""
        name = run.get("legacy") or run["old"]
    produced = os.path.join(d, name)
    if run.get("tpl"):
        return os.path.join(d, run["tpl"] + suf + ".txt"), produced
    return produced, produced


def args_of(run: dict, mode: str) -> list:
    """Аргументы прибора в режиме: обычно одни и те же, у свода - свои."""
    return list(run.get("args_" + mode, run.get("args", [])))


# --------------------------------------------------------------- исполнение

def exec_in_mode(mode: str, script: str, args: list) -> int:
    """Исполнить прибор В ЭТОМ процессе под заданным правилом денег."""
    import t268_mutual_aid as m
    if mode not in m.WITHDRAW_MODES:
        raise SystemExit("неизвестный режим %r" % mode)
    m.WITHDRAW_MODE = mode
    path = os.path.join(SCRIPTS, script)
    sys.argv = [path] + list(args)
    try:
        runpy.run_path(path, run_name="__main__")
    except SystemExit as e:
        return int(e.code or 0) if not isinstance(e.code, str) else 1
    return 0


def run_one(run: dict, mode: str) -> dict:
    out_arg, produced = targets(run, mode)
    os.makedirs(os.path.dirname(produced), exist_ok=True)
    cmd = [sys.executable, "-X", "utf8", os.path.abspath(__file__), "--exec", mode,
           run["script"], "--"] + args_of(run, mode) + ["--out", out_arg]
    t0 = time.time()
    p = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    tail = p.stdout.decode("utf-8", "replace").strip().splitlines()[-3:]
    return {"id": run["id"], "mode": mode, "rc": p.returncode,
            "seconds": round(time.time() - t0, 1), "produced": produced,
            "exists": os.path.exists(produced), "tail": tail}


# ------------------------------------------------------------------ сверка

#: строки, которые меняются от самого факта прогона, а не от чисел: штамп происхождения
#: и строки с путями к отчётам
_VOLATILE = re.compile(r"^(ПРОИСХОЖДЕНИЕ|записано|отчёт|\[t403\]|\[T-)")
#: подпись правила денег в шапке меняется по построению - её не считаем разницей
_RULE = re.compile(r"(каждый тейк сразу в копилку \(T-457\), отчёт по \d+ дней|"
                   r"СТАРЫЙ РЕЖИМ: раз в \d+ дней, только свободная маржа|"
                   r"раз в \d+ дней|вывод раз в месяц|"
                   r"Вывод раз в 30 дней, правило - СВОБОДНАЯ МАРЖА|"
                   r"выводится СВОБОДНАЯ маржа|машина вывода, месяц)")


def _lines(path: str) -> list:
    if not os.path.exists(path):
        return []
    out = []
    for x in io.open(path, encoding="utf-8").read().splitlines():
        x = x.rstrip()
        if _VOLATILE.match(x.strip()):
            continue
        out.append(_RULE.sub("<ПРАВИЛО>", x))
    return out


def changed(a: list, b: list) -> list:
    """Изменившиеся строки: пары (старая, новая) и одиночные вставки/удаления."""
    out = []
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        olds, news = a[i1:i2], b[j1:j2]
        for k in range(max(len(olds), len(news))):
            out.append((olds[k] if k < len(olds) else None,
                        news[k] if k < len(news) else None))
    return out


def compare(run: dict) -> dict:
    old = os.path.join(REPORTS, run["old"])
    _o, leg = targets(run, "monthly")
    _p, pig = targets(run, "tp")
    lo, ll, lp = _lines(old), _lines(leg), _lines(pig)
    drift = changed(lo, ll) if (lo and ll) else None
    rule = changed(ll, lp) if (ll and lp) else None
    return {"id": run["id"], "old": old, "legacy": leg, "piggy": pig,
            "have": (bool(lo), bool(ll), bool(lp)),
            "drift": drift, "rule": rule}


def render(rows: list) -> str:
    from provenance import stamp
    L = ["T-457: ВСЁ, ЧТО СУДИЛА МАШИНА ВЫВОДА «РАЗ В МЕСЯЦ», ПЕРЕСЧИТАНО КОПИЛКОЙ",
         stamp(profile="robo, cent, alfa (как в каждом отчёте)",
               units={"отчётов": len(rows), "прогонов": 2 * len(rows),
                      "деньги": "USD, центовая книга - центы"},
               window="окна самих отчётов, 2022-06..2026-07",
               source="реестр RUNS в scripts/t457_piggy_audit.py, карточки run_catalog"),
         "=" * 100,
         "Правило копилки (оператор 24.09): каждый тейк сразу уходит со счёта, всё сверх",
         "внесённого; убыток остаётся на счёте, пока его не покроют следующие тейки.",
         "Старое правило (11.09-24.09): раз в 30 дней, только свободная маржа.",
         "",
         "КАЖДЫЙ ОТЧЁТ ПРОГНАН ДВАЖДЫ на одном коде и одних входах. «ЦЕНА ПРАВИЛА» - строки,",
         "которыми копилка отличается от старого правила. «ДРЕЙФ» - чем старый прогон сегодня",
         "отличается от отчёта, лежащего в docs/reports/: это входы или код, поменявшиеся",
         "с тех пор, и к правилу денег это НЕ относится.",
         "",
         "%-34s %6s %6s %6s  %s" % ("отчёт", "старый", "дрейф", "правило", "файл копилки"),
         "-" * 100]
    for r in rows:
        have = r["have"]
        dr = "-" if r["drift"] is None else str(len(r["drift"]))
        ru = "-" if r["rule"] is None else str(len(r["rule"]))
        L.append("%-34s %6s %6s %6s  %s" % (
            r["id"], "есть" if have[0] else "НЕТ", dr, ru,
            os.path.relpath(r["piggy"], ROOT) if have[2] else "НЕ ПОСЧИТАН"))
    for r in rows:
        L += ["", "=" * 100, r["id"], "-" * 100]
        if r["drift"]:
            L.append("ДРЕЙФ (старый отчёт -> старое правило сегодня), строк %d:"
                     % len(r["drift"]))
            for o, n in r["drift"][:8]:
                L.append("  было : %s" % (o if o is not None else "(нет строки)"))
                L.append("  стало: %s" % (n if n is not None else "(нет строки)"))
            if len(r["drift"]) > 8:
                L.append("  ... ещё %d" % (len(r["drift"]) - 8))
        elif r["drift"] is not None:
            L.append("ДРЕЙФА НЕТ: старое правило сегодня повторяет отчёт строка в строку.")
        if r["rule"] is None:
            L.append("ЦЕНА ПРАВИЛА: не посчитана (нет одного из двух прогонов).")
            continue
        L.append("ЦЕНА ПРАВИЛА (старое правило -> копилка), строк %d:" % len(r["rule"]))
        for o, n in r["rule"][:SHOW]:
            L.append("  старое : %s" % (o if o is not None else "(нет строки)"))
            L.append("  копилка: %s" % (n if n is not None else "(нет строки)"))
        if len(r["rule"]) > SHOW:
            L.append("  ... ещё %d строк - полный текст в %s"
                     % (len(r["rule"]) - SHOW, os.path.relpath(r["piggy"], ROOT)))
    return NL.join(L) + NL


# --------------------------------------------------------------- самопроверка

def self_test() -> int:
    assert with_suffix("T331_grid_robo.txt") == "T331_grid_robo.piggy.txt"
    assert with_suffix("T331_book_offer_alfa_cap0.6.txt") == \
        "T331_book_offer_alfa_cap0.6.piggy.txt"
    r = {"id": "x", "old": "T450_mother_capital_gate.txt", "tpl": "T450_best_basket"}
    o, p = targets(r, "tp")
    assert o.endswith("T450_best_basket.piggy.txt"), o
    assert p.endswith("T450_mother_capital_gate.piggy.txt"), p
    o2, p2 = targets(r, "monthly")
    assert p2.startswith(LEGACY_DIR) and p2.endswith("T450_mother_capital_gate.txt"), p2
    assert o2.endswith("T450_best_basket.txt") and o2.startswith(LEGACY_DIR), o2
    r2 = {"id": "y", "old": "T403_withdrawable.txt"}
    assert targets(r2, "tp")[0] == targets(r2, "tp")[1]
    # копилка T-329 лежит под своим префиксом: глоб свода "T329g_criteria_*_s*.json"
    # её не видит, а старый прогон лежит вне docs/reports
    import fnmatch
    for x in RUNS:
        if x["script"] == "t329_composition_criteria.py":
            pj = os.path.splitext(os.path.basename(targets(x, "tp")[1]))[0] + ".json"
            assert not fnmatch.fnmatch(pj, "T329g_criteria_*_s*.json"), pj
            assert targets(x, "monthly")[1].startswith(LEGACY_DIR), x
    dg = [x for x in RUNS if x["id"] == "T329g_digest"][0]
    assert args_of(dg, "tp") == ["--prefix", "T329p"], args_of(dg, "tp")
    assert LEGACY_DIR in args_of(dg, "monthly"), args_of(dg, "monthly")
    # у каждого прогона свой старый отчёт, и ни один не пишется поверх старого
    ids = [x["id"] for x in RUNS]
    assert len(ids) == len(set(ids)), "повтор id в реестре"
    for x in RUNS:
        for mode in ("tp", "monthly"):
            assert os.path.normcase(targets(x, mode)[1]) != \
                os.path.normcase(os.path.join(REPORTS, x["old"])), x
    # сверка: подпись правила не считается разницей, числа - считаются
    a = ["шапка вывод раз в 30 дней", "кэш 100", "пустых 30%"]
    b = ["шапка вывод каждый тейк сразу в копилку (T-457), отчёт по 30 дней", "кэш 101",
         "пустых 30%"]
    na = [_RULE.sub("<ПРАВИЛО>", x) for x in a]
    nb = [_RULE.sub("<ПРАВИЛО>", x) for x in b]
    ch = changed(na, nb)
    assert ch == [("кэш 100", "кэш 101")], ch
    assert changed(["a"], ["a"]) == []
    assert changed(["a"], []) == [("a", None)]
    txt = render([{"id": "x", "old": "o", "legacy": "l", "piggy": "p",
                   "have": (True, True, True), "drift": [],
                   "rule": [("кэш 100", "кэш 101")]}])
    assert "ДРЕЙФА НЕТ" in txt and "копилка: кэш 101" in txt, txt
    print("самопроверка t457_piggy_audit: OK")
    return 0


def main() -> int:
    if len(sys.argv) > 2 and sys.argv[1] == "--exec":
        mode, script = sys.argv[2], sys.argv[3]
        rest = sys.argv[4:]
        if rest and rest[0] == "--":
            rest = rest[1:]
        return exec_in_mode(mode, script, rest)
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--run", nargs="*", default=None,
                    help="id прогонов или all; каждый - дважды, старым правилом и копилкой")
    ap.add_argument("--modes", default="monthly,tp")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--out", default=OUT_TXT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.list:
        for r in RUNS:
            print("%-34s %s %s" % (r["id"], r["script"], " ".join(args_of(r, "tp"))))
        return 0
    if a.run is not None:
        want = set(a.run)
        todo = [r for r in RUNS if "all" in want or r["id"] in want]
        unknown = want - {r["id"] for r in RUNS} - {"all"}
        if unknown:
            raise SystemExit("нет в реестре: %s" % ", ".join(sorted(unknown)))
        for r in todo:
            for mode in [x for x in a.modes.split(",") if x]:
                res = run_one(r, mode)
                print("[t457] %-34s %-7s rc=%d %6.1fs %s" % (
                    res["id"], mode, res["rc"], res["seconds"],
                    "ok" if res["exists"] and res["rc"] == 0 else
                    "СБОЙ: " + " | ".join(res["tail"])), flush=True)
    if a.report:
        rows = [compare(r) for r in RUNS]
        txt = render(rows)
        io.open(a.out, "w", encoding="utf-8", newline=NL).write(txt)
        print(txt[:3000])
        print("[t457] отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
