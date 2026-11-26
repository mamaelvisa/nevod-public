#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-199 шаг 3 метода: СКРИНИНГ осей камикадзе дробным планом.

ЗАЧЕМ. Осей у камикадзе восемь живых, полная сетка - 435 тысяч карточек
(189 суток фермы). Перебор исключён, и уплотнять сетку до скрининга
бессмысленно: сперва надо узнать, какие оси вообще ДВИГАЮТ результат
больше шумового пола, а какие - декорация. Классический ответ на это -
не сетка, а ПЛАН ЭКСПЕРИМЕНТА: план Плакетта-Бермана на 12 прогонов
разделяет главные эффекты восьми факторов (полный факторный стоил бы
256, перебор по одной оси - 16 и слеп к взаимодействиям).

ЧТО СЧИТАЕТСЯ. 12 конфигураций, в каждой все восемь осей стоят на одном
из двух уровней по строке плана. Эффект оси = разность средних EV между
её верхним и нижним уровнем по шести прогонам каждый. Ось, чей эффект
меньше шумового пола (docs/reports/T199_noise_floor.txt), объявляется
мёртвой и фиксируется - дальше её не крутим.

ЧЕСТНАЯ ГРАНИЦА. План даёт ГЛАВНЫЕ эффекты; взаимодействия в нём смешаны
с ними (разрешение III). Это осознанный размен: 12 прогонов против 256.
Два взаимодействия, которых ждём физически (шаг x мульт и старт x
потолок), проверяются отдельными четырьмя точками ПОСЛЕ скрининга, а не
угадываются из плана.

    python -X utf8 scripts/t199_screen.py --plan      # показать план
    python -X utf8 scripts/t199_screen.py --run       # поставить на ферму
    python -X utf8 scripts/t199_screen.py --report    # эффекты осей
"""
import argparse
import glob
from datetime import datetime
import io
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kmk_key  # noqa: E402

sys.path.insert(0, os.path.join(ROOT, "scripts"))

SYMBOL = "EURGBP"
WINDOW = ("2022-06-01", "2026-07-28")

#: ось -> (низ, верх). Уровни выбраны измерениями этих суток:
#: мульт выше 18 дублирует себя по глубине; депозит ниже 2500 при большом
#: мульте вырожден; потолок лота меняет глубину 5 -> 15; старт двигает
#: глубину в полтора раза; пауза 24 ч дала EV -11.1 против -26.3.
AXES = {
    "mult":     (4.0, 18.0),
    "dep":      (2500.0, 10000.0),
    "max_lot":  (0.0, 25.0),        # 0 = потолок снят
    "start":    (2, 4),
    "ss":       (0.5, 1.0),         # множитель к шагу чемпиона
    "ts":       (0.5, 1.0),         # множитель к тейку чемпиона
    "corr":     (None, -0.05),      # None = корр чемпиона
    "pause":    (0.0, 24.0),
}

#: План Плакетта-Бермана N=12 (первая строка - образующая, дальше
#: циклические сдвиги, последняя строка - все минусы). Столбцы 1..8 идут
#: на оси в порядке AXES; столбцы 9..11 остаются НЕЗАНЯТЫМИ и служат
#: оценкой шума самого плана - если "эффект" пустого столбца сравним с
#: эффектом настоящей оси, различать нечего.
_PB12_GEN = [+1, +1, -1, +1, +1, +1, -1, -1, -1, +1, -1]


def pb12() -> list:
    rows = []
    g = list(_PB12_GEN)
    for i in range(11):
        rows.append(g[-i:] + g[:-i] if i else list(g))
    rows.append([-1] * 11)
    return rows


def plan_rows() -> list:
    names = list(AXES)
    out = []
    for i, row in enumerate(pb12()):
        cell = {}
        for j, name in enumerate(names):
            lo, hi = AXES[name]
            cell[name] = hi if row[j] > 0 else lo
        cell["_row"] = i
        cell["_signs"] = row
        out.append(cell)
    return out


def card_of(symbol: str) -> str:
    rows = json.load(io.open(os.path.join(ROOT, "run_catalog", "T187_CHAMPIONS",
                                          "champions.json"), encoding="utf-8"))
    r = [x for x in rows if x["catalog"] == "V9_%s_CONS" % symbol][0]
    return [p for p in glob.glob(os.path.join(ROOT, "run_catalog", r["catalog"],
                                              "*.json"))
            if r["run_id"][:8] in os.path.basename(p)][0]


def key_of(c: dict) -> str:
    """Ключ карточки - ВЫЗОВОМ общего правила, а не третьей его копией.

    ЭТА ФУНКЦИЯ УЖЕ БЫЛА КОПИЕЙ И УЖЕ РАСХОДИЛАСЬ ДВАЖДЫ. 03.09 скрининг
    докладывал "готово 0 из 12" при четырёх ПОСЧИТАННЫХ строках: копия всегда
    добавляла `_w2206` и `_p...`, а прогон печатает их только когда параметр
    передан. Копию тогда поправили - и 04.09 она разошлась СНОВА, теперь на
    оси корреляции: пусковик пишет `_p5_-0.05_0`, копия не писала ничего, и
    ШЕСТЬ готовых карточек лежали в каталоге невидимыми. Скрининг стоял
    "6 из 12" и отказывался считать эффекты, хотя все двенадцать строк были
    посчитаны на ферме.
    Вывод, который стоило сделать с первого раза: правило имени живёт в
    scripts/kmk_key.py, и потребитель обязан его ЗВАТЬ. Любая правка тега
    теперь доходит сюда сама.
    """
    tail = {"pause_hours": c["pause"], "step_scale": c["ss"],
            "mult_start": c["start"], "tp_scale": c["ts"]}
    if c["max_lot"]:
        tail["max_lot"] = c["max_lot"]
    if c["corr"] is not None:
        # пусковик получает --corrs, а тот раскрывается в тройку ml2
        tail["ml2"] = [5, c["corr"], 0]
    # ТИП ВАЖЕН: умолчания в kmk_key - datetime, и сравнение с date() молча
    # ложно, отчего к имени приклеивается тег окна, которого в карточках нет.
    d_from = datetime.strptime(WINDOW[0], "%Y-%m-%d")
    d_to = datetime.strptime(WINDOW[1], "%Y-%m-%d")
    return kmk_key.card_key(SYMBOL, None, None, c["mult"], c["dep"],
                            d_from, d_to, **tail)


def run(cap_runs: int) -> int:
    card = card_of(SYMBOL)
    rc = 0
    for c in plan_rows():
        args = [sys.executable, "-X", "utf8", "-u",
                os.path.join(ROOT, "scripts", "kmk_launch.py"),
                "--host", "farm", "--symbol", SYMBOL, "--base-card", card,
                "--from", WINDOW[0], "--to", WINDOW[1],
                "--steps", "champ", "--tps", "champ",
                "--mults", "%g" % c["mult"], "--deps", "%d" % int(c["dep"]),
                "--leverages", "500", "--dd-telemetry",
                "--per-worker-gb", "3", "--cap-runs", str(cap_runs),
                "--step-scales", "%g" % c["ss"], "--tp-scales", "%g" % c["ts"],
                "--mult-starts", "%d" % int(c["start"]),
                "--pauses", "%g" % c["pause"]]
        if c["max_lot"]:
            args += ["--max-lots", "%g" % c["max_lot"]]
        if c["corr"] is not None:
            args += ["--corrs", "%g" % c["corr"]]
        p = subprocess.run(args, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        print("строка %2d: rc=%d %s" % (c["_row"], p.returncode,
                                        (p.stdout or "").strip().splitlines()[-1:]),
              flush=True)
        rc |= p.returncode
    return rc


def report() -> int:
    cat = os.path.join(ROOT, "run_catalog", "KMK_%s" % SYMBOL)
    rows = plan_rows()
    evs = []
    for c in rows:
        p = os.path.join(cat, key_of(c) + ".json")
        ev = None
        if os.path.exists(p):
            try:
                s = (json.load(io.open(p, encoding="utf-8")).get("summary")
                     or {})
                ev = s.get("ev_pct_of_buyin")
            except (OSError, ValueError):
                ev = None
        evs.append(ev)
    have = [e for e in evs if e is not None]
    print("СКРИНИНГ ОСЕЙ КАМИКАДЗЕ (T-199), план Плакетта-Бермана N=12")
    print("=" * 72)
    print("символ %s, окно %s..%s; карточек готово %d из 12"
          % (SYMBOL, WINDOW[0], WINDOW[1], len(have)))
    if len(have) < 8:
        print()
        print("ОТКАЗ: готово меньше восьми строк - эффекты считать не на чем.")
        return 2
    names = list(AXES) + ["пусто9", "пусто10", "пусто11"]
    print()
    print("%-10s %10s %10s %10s" % ("ось", "верх", "низ", "эффект"))
    eff = []
    for j, name in enumerate(names):
        hi = [evs[i] for i, c in enumerate(rows)
              if c["_signs"][j] > 0 and evs[i] is not None]
        lo = [evs[i] for i, c in enumerate(rows)
              if c["_signs"][j] < 0 and evs[i] is not None]
        if not hi or not lo:
            continue
        mh, ml = sum(hi) / len(hi), sum(lo) / len(lo)
        eff.append((abs(mh - ml), name, mh - ml))
        print("%-10s %10.1f %10.1f %+10.1f" % (name, mh, ml, mh - ml))
    empties = [e[0] for e in eff if e[1].startswith("пусто")]
    print()
    if empties:
        noise = max(empties)
        print("ШУМ ПЛАНА (наибольший эффект НЕЗАНЯТОГО столбца): %.1f п.п." % noise)
        live = [e for e in eff if not e[1].startswith("пусто") and e[0] > noise]
        dead = [e for e in eff if not e[1].startswith("пусто") and e[0] <= noise]
        print("ЖИВЫЕ оси (эффект больше шума плана): %s"
              % (", ".join("%s %+.1f" % (n, d) for _, n, d in
                           sorted(live, reverse=True)) or "НЕТ НИ ОДНОЙ"))
        print("МЁРТВЫЕ (неотличимы от шума): %s"
              % (", ".join(n for _, n, _ in dead) or "нет"))
        print()
        print("Сверить с шумовым полом окон: docs/reports/T199_noise_floor.txt -")
        print("ось, чей эффект меньше РАЗМАХА МЕЖДУ ОКНАМИ, недоказуема и на")
        print("полной сетке; плотнить имеет смысл только выжившие оси.")
    return 0


def self_test() -> int:
    rows = pb12()
    assert len(rows) == 12 and all(len(r) == 11 for r in rows)
    # у столбца ровно 6 плюсов и 6 минусов - иначе эффекты смещены
    for j in range(11):
        col = [r[j] for r in rows]
        assert col.count(1) == 6 and col.count(-1) == 6, (j, col)
    # строки различны (циклический сдвиг не должен повторяться)
    assert len({tuple(r) for r in rows}) == 12
    # столбцы попарно ортогональны: скалярное произведение 0
    for a in range(11):
        for b in range(a + 1, 11):
            s = sum(rows[i][a] * rows[i][b] for i in range(12))
            assert s == 0, (a, b, s)
    p = plan_rows()
    assert len(p) == 12 and all(len(c["_signs"]) == 11 for c in p)
    # КЛЮЧ СВЕРЯЕТСЯ С НАСТОЯЩИМ ИМЕНЕМ КАРТОЧКИ, А НЕ САМ С СОБОЙ. Здесь
    # стояло `assert "_w2206" in k1` - проверка пиновала СОБСТВЕННОЕ
    # соглашение копии, и потому не заметила, как оно разошлось с прогоном:
    # скрининг докладывал "готово 0 из 12" при четырёх посчитанных строках.
    # Литералы ниже ВЗЯТЫ ИЗ run_catalog/KMK_EURGBP 03.09, файл в файл.
    real = {
        "EURGBP_stC_ml4_tpC_d25_ph24_ss1_msta2_ts1_mlot25":
            {"mult": 4.0, "dep": 2500.0, "max_lot": 25.0, "start": 2,
             "ss": 1.0, "ts": 1.0, "corr": None, "pause": 24.0},
        "EURGBP_stC_ml4_tpC_d25_ss0.5_msta2_ts0.5":
            {"mult": 4.0, "dep": 2500.0, "max_lot": 0.0, "start": 2,
             "ss": 0.5, "ts": 0.5, "corr": None, "pause": 0.0},
        "EURGBP_stC_ml18_tpC_d25_ss1_msta4_ts0.5_mlot25":
            {"mult": 18.0, "dep": 2500.0, "max_lot": 25.0, "start": 4,
             "ss": 1.0, "ts": 0.5, "corr": None, "pause": 0.0},
    }
    for name, row in real.items():
        assert key_of(row) == name, (key_of(row), name)
    # теги ss и ts печатаются при ПЕРЕДАННОМ параметре, а не при отличии от 1
    assert "_ss1" in key_of(dict(real["EURGBP_stC_ml4_tpC_d25_ph24_ss1_msta2_ts1_mlot25"]))
    a = key_of({"mult": 4.0, "dep": 10000.0, "max_lot": 0.0, "start": 2,
                "ss": 0.5, "ts": 1.0, "corr": None, "pause": 0.0})
    b = key_of({"mult": 4.0, "dep": 10000.0, "max_lot": 25.0, "start": 2,
                "ss": 0.5, "ts": 1.0, "corr": None, "pause": 0.0})
    assert a != b and "mlot25" in b and "mlot" not in a
    print("самопроверка t199_screen: OK (план сбалансирован и ортогонален, "
          "12 разных строк, ключ СОВПАДАЕТ с тремя настоящими именами карточек "
          "и различает уровни)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--cap-runs", type=int, default=60)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.plan:
        print("%-4s %6s %7s %8s %6s %5s %5s %7s %6s" %
              ("N", "мульт", "депозит", "потолок", "старт", "шаг", "тейк",
               "корр", "пауза"))
        for c in plan_rows():
            print("%-4d %6g %7g %8s %6d %5g %5g %7s %6g" %
                  (c["_row"], c["mult"], c["dep"],
                   ("снят" if not c["max_lot"] else "%g" % c["max_lot"]),
                   c["start"], c["ss"], c["ts"],
                   ("champ" if c["corr"] is None else "%g" % c["corr"]),
                   c["pause"]))
        return 0
    if a.run:
        return run(a.cap_runs)
    if a.report:
        return report()
    ap.error("нужен --plan, --run, --report или --self-test")


if __name__ == "__main__":
    raise SystemExit(main())
