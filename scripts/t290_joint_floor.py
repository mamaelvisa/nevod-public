# -*- coding: utf-8 -*-
"""Настоящий совместный пол корзины по ЧАСОВЫМ кривым, а не сумма одиночных полов.

ЗАЧЕМ (остаток T-290, 14.09.2026). Везде, где мы называли капитал корзины, пол складывался
по ногам - и это ВЕРХНЯЯ оценка, честная только если все ноги проваливаются одновременно.
Портфельный прогон 14.09 показал, что совпадают они 11.2% времени, но сам он считает
просадку БАЛАНСА, а пол марафона это минимум ПЛАВАЮЩЕЙ. Сравнивать их нельзя - это разные
величины, и на этом месте предсказание про депозит осталось непроверенным.

Карточка несёт hourly_curves.long/short с полями hour_epoch и floating_min. Значит
совместный пол считается прямо: по каждому часу сложить плавающую всех ног и обеих сторон,
взять минимум по времени окна. Внутри часа совпадение ПРЕДПОЛАГАЕТСЯ (берётся минимум
часа) - это осознанно консервативно: час это грубая сетка, и занижать пол догадкой о
несовпадении внутри часа прибор не имеет права.

ЧТО ЭТО ДАЁТ: отношение совместного пола к сумме одиночных и есть цена диверсификации в
капитале, а не в словах. Депозит корзины считается от совместного, а не от суммы.

    python -X utf8 scripts/t290_joint_floor.py --legs AUDCAD,EURUSD,USDCAD --months 24
    python -X utf8 scripts/t290_joint_floor.py --legs AUDCAD,EURUSD,EURCAD --top-starts 20
    python -X utf8 scripts/t290_joint_floor.py --self-test
"""
import argparse
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT = os.path.join(ROOT, "docs", "reports", "T290_joint_floor.txt")


def leg_hourly(card: dict) -> dict:
    """{час: плавающая обеих сторон} из карточки. Пол - отрицательные значения."""
    pl = card.get("payload") or {}
    hc = pl.get("hourly_curves") or {}
    out = {}
    for side in ("long", "short"):
        s = hc.get(side) or {}
        hours, mins = s.get("hour_epoch") or [], s.get("floating_min") or []
        for h, v in zip(hours, mins):
            if v is None:
                continue
            out[int(h)] = out.get(int(h), 0.0) + float(v)
    return out


def joint_floor(per_leg: list) -> float:
    """Минимум по времени от СУММЫ плавающих. Часы, где нога молчит, считаются нулём."""
    if not per_leg:
        return float("nan")
    hours = set()
    for d in per_leg:
        hours |= set(d)
    if not hours:
        return float("nan")
    worst = 0.0
    for h in hours:
        s = sum(d.get(h, 0.0) for d in per_leg)
        if s < worst:
            worst = s
    return abs(worst)


def solo_floor(d: dict) -> float:
    return abs(min(d.values())) if d else float("nan")


def q(xs, p):
    xs = sorted(x for x in xs if x == x)
    if not xs:
        return float("nan")
    return xs[min(len(xs) - 1, int(len(xs) * p))]


def hour_matrix(legs: list, profile: str, months: int, starts=None) -> tuple:
    """(старты, {старт: {нога: массив по часам}}) - один проход по карточкам на всё.

    ЗАЧЕМ ОТДЕЛЬНО ОТ main (14.09): совместный пол нужен не одному составу, а КАЖДОМУ
    возможному - иначе отбор состава по-прежнему ранжирует по сумме одиночных полов, то
    есть по верхней оценке, и предпочитает ноги, чьи просадки просто мельче, а не те, чьи
    просадки не совпадают. Матрица строится один раз, дальше любой состав считается
    сложением строк: 220 составов на 56 окон это доли секунды вместо часов.
    """
    import numpy as np
    from python_bridge.catalog import cardfile
    import t260_daily_runner as dr
    dr.PROFILE, dr.MONTHS_USED = profile, months
    files = {}
    for s in legs:
        cat = dr.catalog_dir(s, profile, months)
        files[s] = {os.path.basename(q).split(".")[0]: q
                    for q in glob.glob(os.path.join(cat, "d*.json"))
                    + glob.glob(os.path.join(cat, "d*.json.gz"))}
    common = sorted(set.intersection(*[set(files[s]) for s in legs])) if legs else []
    if starts:
        common = [c for c in common if c in set(starts)]
    out = {}
    for name in common:
        per, hours = {}, set()
        for s in legs:
            h = leg_hourly(cardfile.read_json(files[s][name]))
            per[s] = h
            hours |= set(h)
        grid = sorted(hours)
        idx = {h: i for i, h in enumerate(grid)}
        m = {}
        for s in legs:
            arr = np.zeros(len(grid), dtype=np.float64)
            for h, v in per[s].items():
                arr[idx[h]] = v
            m[s] = arr
        out[name] = m
    return common, out


def subset_joint_floor(matrix: dict, legs: list) -> float:
    """Совместный пол состава по матрице часов: минимум суммы строк, по модулю."""
    import numpy as np
    worst = 0.0
    for name, m in matrix.items():
        arrs = [m[s] for s in legs if s in m]
        if not arrs:
            continue
        v = float(np.min(np.sum(arrs, axis=0)))
        if v < worst:
            worst = v
    return abs(worst)


def render(legs: list, rows: list, months: int) -> str:
    L = ["СОВМЕСТНЫЙ ПОЛ КОРЗИНЫ ПО ЧАСОВЫМ КРИВЫМ (T-290): состав %s, окно %d мес"
         % ("+".join(legs), months),
         "Совместный пол - минимум по часам от СУММЫ плавающих всех ног и обеих сторон.",
         "Внутри часа совпадение предполагается: сетка грубая, и занижать пол догадкой",
         "о несовпадении внутри часа прибор не имеет права.",
         ""]
    if not rows:
        return NL.join(L + ["общих стартов у этих ног нет - считать нечего"]) + NL
    joint = [r["joint"] for r in rows]
    summed = [r["sum"] for r in rows]
    share = [r["joint"] / r["sum"] for r in rows if r["sum"]]
    hdr = "%-12s %12s %12s %8s" % ("старт", "совместный", "сумма одиноч", "доля")
    L += [hdr, "-" * len(hdr)]
    for r in sorted(rows, key=lambda x: -x["joint"])[:12]:
        L.append("%-12s %12.0f %12.0f %7.0f%%"
                 % (r["start"], r["joint"], r["sum"], 100.0 * r["joint"] / max(1e-9, r["sum"])))
    if len(rows) > 12:
        L.append("... и ещё %d стартов" % (len(rows) - 12))
    L += ["-" * len(hdr), ""]
    L.append("ОКОН: %d" % len(rows))
    L.append("СОВМЕСТНЫЙ ПОЛ:   p50 %.0f, p90 %.0f, худший %.0f"
             % (q(joint, 0.5), q(joint, 0.9), max(joint)))
    L.append("СУММА ОДИНОЧНЫХ:  p50 %.0f, p90 %.0f, худшая %.0f"
             % (q(summed, 0.5), q(summed, 0.9), max(summed)))
    L.append("ДОЛЯ СОВМЕСТНОГО ОТ СУММЫ: p50 %.0f%%, худшая (наименее выгодная) %.0f%%"
             % (100 * q(share, 0.5), 100 * max(share)))
    L.append("")
    L.append("ЧИТАТЬ ТАК: депозит корзины считается от СОВМЕСТНОГО пола. Разница между ним")
    L.append("и суммой одиночных - это и есть диверсификация, выраженная в деньгах.")
    return NL.join(L) + NL


def self_test() -> int:
    # ПОЛ СКЛАДЫВАЕТСЯ ПО ЧАСАМ, а не по ногам: ноги, проваливающиеся В РАЗНОЕ время,
    # дают совместный пол МЕНЬШЕ суммы одиночных - ради этого числа прибор и написан
    a = {1: -100.0, 2: 0.0}
    b = {1: 0.0, 2: -80.0}
    assert joint_floor([a, b]) == 100.0, joint_floor([a, b])
    assert solo_floor(a) == 100.0 and solo_floor(b) == 80.0
    # ОДНОВРЕМЕННЫЙ ПРОВАЛ складывается целиком - поблажки быть не должно
    c = {1: -100.0}
    d = {1: -80.0}
    assert joint_floor([c, d]) == 180.0, joint_floor([c, d])
    # МОЛЧАЩИЙ ЧАС - ЭТО НОЛЬ, а не пропуск всей точки
    e = {5: -10.0}
    assert joint_floor([c, e]) == 100.0
    # ОБЕ СТОРОНЫ СКЛАДЫВАЮТСЯ ВНУТРИ НОГИ
    card = {"payload": {"hourly_curves": {
        "long": {"hour_epoch": [1, 2], "floating_min": [-5.0, -1.0]},
        "short": {"hour_epoch": [1, 2], "floating_min": [-3.0, 0.0]}}}}
    h = leg_hourly(card)
    assert h == {1: -8.0, 2: -1.0}, h
    # ПУСТАЯ КАРТОЧКА не должна притворяться нулевым полом
    assert leg_hourly({"payload": {}}) == {}
    txt = render(["A", "B"], [{"start": "2022-06-01", "joint": 100.0, "sum": 180.0}], 24)
    assert "СОВМЕСТНЫЙ ПОЛ" in txt and "56%" in txt, txt
    assert "считать нечего" in render(["A"], [], 24)
    print("самопроверка t290_joint_floor: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--legs", default="AUDCAD,EURUSD,USDCAD")
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--months", type=int, default=24)
    ap.add_argument("--top-starts", type=int, default=0, help="взять только N стартов (мини)")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    from python_bridge.catalog import cardfile
    import t260_daily_runner as dr
    dr.PROFILE, dr.MONTHS_USED = a.profile, a.months
    legs = [s.strip().upper() for s in a.legs.split(",") if s.strip()]
    files = {}
    for s in legs:
        cat = dr.catalog_dir(s, a.profile, a.months)
        d = {}
        for p in glob.glob(os.path.join(cat, "d*.json")) + glob.glob(os.path.join(cat, "d*.json.gz")):
            d[os.path.basename(p).split(".")[0]] = p
        files[s] = d
    common = sorted(set.intersection(*[set(files[s]) for s in legs])) if legs else []
    if a.top_starts:
        common = common[:a.top_starts]
    if not common:
        print("общих стартов у %s нет" % ",".join(legs))
        return 1
    print("общих стартов: %d, ног %d - считаю час за часом" % (len(common), len(legs)), flush=True)
    rows = []
    for i, name in enumerate(common):
        per = []
        solo = 0.0
        for s in legs:
            h = leg_hourly(cardfile.read_json(files[s][name]))
            per.append(h)
            f = solo_floor(h)
            solo += 0.0 if f != f else f
        rows.append({"start": name, "joint": joint_floor(per), "sum": solo})
        if (i + 1) % 10 == 0:
            print("  посчитано %d из %d" % (i + 1, len(common)), flush=True)
    txt = render(legs, rows, a.months)
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    # ВСЕ ОКНА РЯДОМ С ОТЧЁТОМ, А НЕ ПЕРВЫЕ ДВЕНАДЦАТЬ. Текстовая таблица обрезается
    # ради читаемости, и 16.09 это стоило парного счёта: сравнить два состава по всем
    # 111 окнам оказалось нечем - в отчёте лежали только первые строки.
    import json as _json
    jp = os.path.splitext(a.out)[0] + ".json"
    io.open(jp, "w", encoding="utf-8", newline=chr(10)).write(_json.dumps(
        {"legs": legs, "months": a.months, "profile": a.profile,
         "rows": [{"start": r["start"], "joint": r["joint"], "solo_sum": r["sum"]}
                  for r in rows]},
        ensure_ascii=False, indent=1))
    print("отчёт:", os.path.relpath(a.out, ROOT), "| все окна:", os.path.relpath(jp, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
