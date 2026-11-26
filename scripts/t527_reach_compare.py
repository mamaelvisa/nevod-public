# -*- coding: utf-8 -*-
"""T-527: the arms of the T-388 reach band REBUILT by the current code (engine ladder reach) against the arms the band actually ran.

WHY. The band's arms were fitted to a reach computed by walking tier 1 only; the engine also applies tier 2 (on by config in 40 of 44 champion sides), tier 3 and grid_stop
(dw-05, T-520.2). So an arm labelled c = 0.25 could really be 0.38 of the control's reach. The arms are rebuilt by the new builder and run into their OWN catalog family
(NEVOD_T388_PREFIX=T527_REACH): a catalog is resumed by key, never by config, so the same arm name in the old family would return the old card.

WHAT IT PRINTS, per leg: the arms that exist under the engine (an arm whose reach the ladder cannot build - even the step at the resolution floor overshoots the target - is NAMED
IMPOSSIBLE: the old card of that name measured a longer ladder than its label), old against new income, floor, trades and income/floor against the control of the same catalog; the
control of the two catalogs side by side (same config, same window: they must agree to the unit, else the engine moved between the two runs); and the pre-registered predictions of
T-527 (predict_1002b) scored by number.

    python -X utf8 scripts/t527_reach_compare.py
    python -X utf8 scripts/t527_reach_compare.py --self-test
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

OLD_PREFIX, NEW_PREFIX = "T388_REACH", "T527_REACH"
#: leg -> the arms rebuilt (the ones whose real reach was off the label by more than 10% or whose reach is at the edge)
LEGS = {"EURCAD": ("c025", "c035", "c050", "c070"), "NZDCAD": ("c025",), "AUDNZD": ("c025",)}
#: the published ratios of T-388.1 (docs/reports/T388_summary.txt, income/floor against the control), the base of predict_1002b
PUBLISHED = {("EURCAD", "c025"): 0.351, ("EURCAD", "c035"): 0.537, ("EURCAD", "c050"): 0.798, ("EURCAD", "c070"): 0.936,
             ("NZDCAD", "c025"): 0.574, ("AUDNZD", "c025"): -0.256}


def side_numbers(symbol: str, prefix: str):
    """({arm: (income, floor, trades)} of a leg's catalog family, the arms the CURRENT builder builds, the window of its control card). The farm clamps a window to the edge of the tape
    cache (AUDNZD ends 2026-07-13 against 2026-07-15 in September), so a control is comparable between the two families only on the same window."""
    import t362_surrender_sweep as T362
    import t388_reach_band as T388
    from edge_columns import card_cycles
    old = T388.CATALOG_PREFIX
    T388.CATALOG_PREFIX = prefix
    try:
        # the cards are read as they lie, WITHOUT the gate of the current builder (T388._collect drops the arms the builder no longer builds: an impossible arm would vanish from the old side)
        out, window = {}, None
        for name, m, card in T362._rows(T388.catalog(symbol, "robo")):
            i, f, _e = T388._money(m, card_cycles(card))
            out[name] = (float(i), float(f), int(m.get("trades") or 0))
            if name == "control":
                window = tuple(card.get("window") or ()) or None
        return out, T388.jobs_for(symbol, "robo"), window
    finally:
        T388.CATALOG_PREFIX = old


def impossible_arms(symbol: str) -> list:
    """Arms of the band the current builder refuses (the step at the resolution floor overshoots the target)."""
    import t362_surrender_sweep as T362
    import t388_reach_band as T388
    base = T362.base_config(symbol, "robo")
    pad = float(base.get("spread_pad_pips") or 0.0)
    _arms, _marks, impossible = T388.arms_for(base, pad)
    return sorted(impossible)


def ratio(arm: tuple, ctrl: tuple):
    """income/floor of the arm over the income/floor of the control (None when the control earned nothing: no direction)."""
    if not arm or not ctrl or ctrl[1] <= 0 or arm[1] <= 0 or ctrl[0] <= 0:
        return None
    return (arm[0] / arm[1]) / (ctrl[0] / ctrl[1])


def score(rows: dict) -> list:
    """The pre-registered predictions of T-527 (predict_1002b) against the numbers. rows[(leg, arm)] = {"old": ratio, "new": ratio or None, "impossible": bool};
    rows[(leg, "control")] = {"old": (inc, floor, trades), "new": (...)}."""
    out = []

    def r(leg, arm):
        return rows.get((leg, arm)) or {}
    # p1 EURCAD c025 and c035 are LOWER than before by at least 0.05 each
    for arm in ("c025", "c035"):
        x = r("EURCAD", arm)
        if x.get("impossible"):
            out.append(("p1 EURCAD %s ниже прежнего на 0.05" % arm, "НЕ ПРОВЕРЯЕТСЯ: рука невозможна (дальнобойность ниже пола разрешения), старая карточка мерила более длинную лестницу"))
        elif x.get("new") is not None and x.get("old") is not None:
            out.append(("p1 EURCAD %s ниже прежнего на 0.05" % arm, "СБЫЛОСЬ" if x["new"] <= x["old"] - 0.05 else "ПРОМАХ: %.3f против %.3f" % (x["new"], x["old"])))
    x = r("NZDCAD", "c025")
    if x.get("new") is not None:
        out.append(("p2 NZDCAD c025 |новое - прежнее| больше 0.10", "СБЫЛОСЬ" if abs(x["new"] - x["old"]) > 0.10 else "ПРОМАХ: %.3f против %.3f" % (x["new"], x["old"])))
    x = r("AUDNZD", "c025")
    if x.get("new") is not None:
        out.append(("p3 AUDNZD c025 не выше 0.20", "СБЫЛОСЬ" if x["new"] <= 0.20 else "ПРОМАХ: %.3f" % x["new"]))
    # p4 the controls equal to the unit
    for leg in LEGS:
        c = r(leg, "control")
        if c.get("old") and c.get("new"):
            w = c.get("windows") or (None, None)
            if w[0] != w[1]:
                out.append(("p4 контроль %s равен прежнему до единицы" % leg, "НЕ ПРОВЕРЯЕТСЯ: окна разные (прежнее %s, новое %s), ферма срезала окно по краю кэша ленты" % w))
                continue
            same = all(abs(a - b) < 0.5 for a, b in zip(c["old"], c["new"]))
            out.append(("p4 контроль %s равен прежнему до единицы" % leg, "СБЫЛОСЬ" if same else "ПРОМАХ: прежний %s, новый %s" % (c["old"], c["new"])))
    # p5 the four arms do not beat their control
    four = [("EURCAD", "c025"), ("EURCAD", "c035"), ("NZDCAD", "c025"), ("AUDNZD", "c025")]
    have = [(k, rows[k]) for k in four if k in rows and rows[k].get("new") is not None]
    if have:
        beat = [k for k, v in have if v["new"] > 1.0]
        out.append(("p5 ни одна из рук, что есть, не бьёт контроль (%d из 4 построены)" % len(have), "СБЫЛОСЬ" if not beat else "ПРОМАХ: бьют %s" % beat))
    # p6 EURCAD c050 and c070 within 0.15 of before
    for arm in ("c050", "c070"):
        x = r("EURCAD", arm)
        if x.get("new") is not None and x.get("old") is not None:
            out.append(("p6 EURCAD %s |новое - прежнее| меньше 0.15" % arm, "СБЫЛОСЬ" if abs(x["new"] - x["old"]) < 0.15 else "ПРОМАХ: %.3f против %.3f" % (x["new"], x["old"])))
    return out


def render(legs=LEGS) -> str:
    import provenance
    import t388_reach_band as T388
    import t362_surrender_sweep as T362
    L = ["T-527: РУКИ ПОЛОСЫ ДАЛЬНОБОЙНОСТИ, ПЕРЕСОБРАННЫЕ ПОД ЛЕСТНИЦУ ДВИЖКА, ПРОТИВ РУК, КОТОРЫЕ ПРОГНАЛИ В СЕНТЯБРЕ",
         provenance.stamp(profile="карточки T388_REACH_<нога> (прежние руки, сентябрь) и T527_REACH_<нога> (руки, собранные кодом 02.10)",
                          units={"доход": "ликвидация (edge_metrics), пол - максимальная просадка карточки"}, window="%s..%s" % (T388.DATE_FROM, T388.DATE_TO),
                          source="scripts/t527_reach_compare.py"), ""]
    rows = {}
    for leg, arm_names in legs.items():
        old, _arms_old, w_old = side_numbers(leg, OLD_PREFIX)
        new, arms_new, w_new = side_numbers(leg, NEW_PREFIX)
        imp = impossible_arms(leg)
        base = T362.base_config(leg, "robo")
        L.append("%s (прежний каталог %s, новый %s)" % (leg, OLD_PREFIX, NEW_PREFIX))
        # table:ok - сравнение двух каталогов одной руки; доход/пол, доход и пол (числитель и знаменатель) и сделки стоят в строке, парный вердикт по ногам печатает t388_reach_band --report
        L.append("   %-8s %6s %7s | %9s %9s %7s %8s | %9s %9s %7s %8s | %8s" % ("рука", "c", "дальн.", "доход", "пол", "сделок", "дп/контр", "доход", "пол", "сделок", "дп/контр", "сдвиг"))
        c_old, c_new = old.get("control"), new.get("control")
        rows[(leg, "control")] = {"old": c_old, "new": c_new, "windows": (w_old, w_new)}
        for arm in arm_names:
            c = int(arm[1:]) / 100.0
            if arm in imp:
                reach = "-"
                o, n = old.get(arm), None
                ro = ratio(o, c_old)
                rows[(leg, arm)] = {"old": ro, "new": None, "impossible": True}
                L.append("   %-8s %6.2f %7s | %9.0f %9.0f %7d %8s | %s" % (arm, c, reach, o[0] if o else 0, o[1] if o else 0, o[2] if o else 0,
                                                                          ("%.3f" % ro) if ro is not None else "n/a", "НЕВОЗМОЖНА: шаг на полу разрешения перелетает цель; карточка прежней руки мерила более длинную лестницу"))
                continue
            reach = "%.3f" % T388.achieved(base, arms_new[arm]) if arm in arms_new else "-"
            o, n = old.get(arm), new.get(arm)
            ro, rn = ratio(o, c_old), ratio(n, c_new)
            rows[(leg, arm)] = {"old": ro, "new": rn, "impossible": False}
            d = (rn - ro) if (rn is not None and ro is not None) else None
            L.append("   %-8s %6.2f %7s | %9s %9s %7s %8s | %9s %9s %7s %8s | %8s" % (
                arm, c, reach,
                ("%.0f" % o[0]) if o else "-", ("%.0f" % o[1]) if o else "-", ("%d" % o[2]) if o else "-", ("%.3f" % ro) if ro is not None else "n/a",
                ("%.0f" % n[0]) if n else "-", ("%.0f" % n[1]) if n else "-", ("%d" % n[2]) if n else "-", ("%.3f" % rn) if rn is not None else "n/a",
                ("%+.3f" % d) if d is not None else "-"))
        if c_old and c_new:
            L.append("   control: доход %.0f -> %.0f, пол %.0f -> %.0f, сделок %d -> %d%s" % (c_old[0], c_new[0], c_old[1], c_new[1], c_old[2], c_new[2],
                     ("; ОКНА РАЗНЫЕ: прежнее %s, новое %s" % (w_old, w_new)) if w_old != w_new else ""))
        L.append("")
    L.append("ПРЕДСКАЗАНИЯ T-527 (predict_1002b, записаны до перепрогона) ПРОТИВ ЧИСЕЛ:")
    for what, res in score(rows):
        L.append("   (%s) - %s" % (what, res))
    return "\n".join(L) + "\n"


def self_test() -> int:
    assert ratio((100.0, 50.0, 10), (200.0, 50.0, 12)) == 0.5
    assert ratio((100.0, 50.0, 10), (0.0, 50.0, 12)) is None and ratio(None, (1.0, 1.0, 1)) is None
    rows = {("EURCAD", "c025"): {"old": 0.351, "new": None, "impossible": True},
            ("EURCAD", "c035"): {"old": 0.537, "new": None, "impossible": True},
            ("EURCAD", "c050"): {"old": 0.798, "new": 0.70, "impossible": False},
            ("EURCAD", "c070"): {"old": 0.936, "new": 1.20, "impossible": False},
            ("NZDCAD", "c025"): {"old": 0.574, "new": 0.60, "impossible": False},
            ("AUDNZD", "c025"): {"old": -0.256, "new": 0.10, "impossible": False},
            ("EURCAD", "control"): {"old": (100.0, 10.0, 5), "new": (100.0, 10.0, 5)},
            ("NZDCAD", "control"): {"old": (100.0, 10.0, 5), "new": (101.0, 10.0, 5)}}
    got = dict(score(rows))
    assert got["p1 EURCAD c025 ниже прежнего на 0.05"].startswith("НЕ ПРОВЕРЯЕТСЯ")
    assert got["p2 NZDCAD c025 |новое - прежнее| больше 0.10"].startswith("ПРОМАХ")          # 0.026 < 0.10
    assert got["p3 AUDNZD c025 не выше 0.20"] == "СБЫЛОСЬ"
    assert got["p4 контроль EURCAD равен прежнему до единицы"] == "СБЫЛОСЬ"
    assert got["p4 контроль NZDCAD равен прежнему до единицы"].startswith("ПРОМАХ")            # income differs by 1
    rows[("AUDNZD", "control")] = {"old": (100.0, 10.0, 5), "new": (99.0, 10.0, 5), "windows": (("2022-06-01", "2026-07-15"), ("2022-06-01", "2026-07-13"))}
    assert dict(score(rows))["p4 контроль AUDNZD равен прежнему до единицы"].startswith("НЕ ПРОВЕРЯЕТСЯ: окна разные")      # a clamped window is not a determinism miss
    assert got["p6 EURCAD c050 |новое - прежнее| меньше 0.15"] == "СБЫЛОСЬ"
    assert got["p6 EURCAD c070 |новое - прежнее| меньше 0.15"].startswith("ПРОМАХ")           # 0.264
    p5 = [(k, v) for k, v in got.items() if k.startswith("p5")]
    assert len(p5) == 1 and "2 из 4 построены" in p5[0][0] and p5[0][1] == "СБЫЛОСЬ", p5          # the two impossible arms are not counted as built; NZDCAD 0.60 and AUDNZD 0.10 do not beat 1.0
    rows[("AUDNZD", "c025")]["new"] = 1.30
    assert [v for k, v in score(rows) if k.startswith("p5")][0].startswith("ПРОМАХ")
    print("самопроверка t527_reach_compare: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T527_reach_compare.txt"))
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    txt = render()
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
