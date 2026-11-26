# -*- coding: utf-8 -*-
"""Отбор состава корзины как ПРОЦЕДУРА: выбрали на одной половине - показали на другой.

ЗАЧЕМ (T-271). Состав корзины у нас выбирался глазами по таблице всего периода, и это
самая дорогая форма подгонки: ноги отбираются по тем же окнам, на которых потом
показывается выигрыш. Требование задачи буквальное - вход это ноги и их карточки дневных
стартов, выход это состав, выбранный на ОДНОЙ половине, и его число на ДРУГОЙ, обязательно
рядом со строкой "все ноги" того же периода. Называть выигрыш, не показав его на чужой
половине, протокол запрещает.

ВТОРАЯ ОСЬ ДОБАВЛЕНА 14.09 ПО ИЗМЕРЕНИЮ, А НЕ ПО ЗАМЫСЛУ. Ночью выяснилось, что порядок
ног не переносится между ДЛИНАМИ ОКНА: на 24 месяцах места сменили 8 ног из 12, USDCAD
упала со второго на восьмое. Значит одной границы по времени мало - процедура обязана
отвечать и на вопрос "переживает ли отбор смену длины окна", иначе она проверяет
устойчивость не к тому.

ЧТО СЧИТАЕТСЯ ВЫИГРЫШЕМ. Корзина здесь это СУММА независимых ног (общий счёт - предмет
T-278), поэтому доход складывается, а пол складывается как ВЕРХНЯЯ оценка: ноги
проваливаются не одновременно (замер 14.09: совпадение 11.2% времени). Так и подписано в
отчёте; занижать пол догадкой о диверсификации процедура не имеет права.

    python -X utf8 scripts/t271_composition.py --profile robo --months 24
    python -X utf8 scripts/t271_composition.py --profile robo --months 24 --top 3,4,5
    python -X utf8 scripts/t271_composition.py --self-test
"""
import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import verdict_table  # noqa: E402,F401 - правило T-216, общий формат числа сделок

OUT = os.path.join(ROOT, "docs", "reports", "T271_composition.txt")
#: перевод строки ЗНАЧЕНИЕМ: правки этого файла дважды приезжали с уже развёрнутым
#: экранированием внутри строкового литерала и роняли разбор (тот же случай в farm_ps)
NL = chr(10)
#: границы раздела: доля стартов, уходящая в ОБУЧЕНИЕ (по дате, без перемешивания)
SPLITS = (0.33, 0.50, 0.67)


def med(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return float("nan")
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def split_by_date(rows: list, share: float) -> tuple:
    """(обучение, проверка) по ДАТЕ старта, без перемешивания: будущее не должно течь назад."""
    ordered = sorted(rows, key=lambda r: r["start"])
    k = max(1, min(len(ordered) - 1, int(round(len(ordered) * share))))
    return ordered[:k], ordered[k:]


def leg_stat(rows: list) -> dict:
    """Доход, пол и сделки ноги на наборе окон. Пол - модуль, как во всём проекте."""
    if not rows:
        return {"n": 0, "income": float("nan"), "floor": float("nan"),
                "trades": float("nan"), "ratio": float("nan")}
    inc = med([r.get("income") for r in rows])
    fl = med([abs(r.get("floor") or 0.0) for r in rows])
    return {"n": len(rows), "income": inc, "floor": fl,
            "trades": med([r.get("trades") for r in rows]),
            "ratio": (inc / fl) if fl else float("nan")}


def pick(train: dict, top: int) -> list:
    """Состав, выбранный ТОЛЬКО на обучении: по доходу на единицу пола."""
    order = sorted(train.items(),
                   key=lambda kv: (-(kv[1]["ratio"] if kv[1]["ratio"] == kv[1]["ratio"] else -1e18),
                                   kv[0]))
    return [s for s, _ in order[:top]]


def basket(stats: dict, legs: list) -> dict:
    """Корзина как СУММА независимых ног; пол - верхняя оценка суммой."""
    inc = sum(stats[s]["income"] for s in legs if s in stats)
    fl = sum(stats[s]["floor"] for s in legs if s in stats)
    tr = sum(stats[s]["trades"] for s in legs if s in stats)
    return {"legs": len(legs), "income": inc, "floor": fl, "trades": tr,
            "ratio": (inc / fl) if fl else float("nan")}


def joint_ratios(stats: dict, matrix: dict, k: int) -> list:
    """То же, что subset_ratios, но пол - НАСТОЯЩИЙ совместный, а не сумма одиночных.

    ЗАЧЕМ (14.09, второй шаг T-271 и ответ на T-272). Сумма одиночных полов предпочитает
    ноги, чьи просадки просто МЕЛЬЧЕ, а корзину держит не это, а НЕСОВПАДЕНИЕ просадок.
    Замер того же дня: совместный пол тройки 2 487 против суммы 3 381, то есть 74% - и эта
    разница у разных составов разная, значит она обязана участвовать в отборе, а не
    появляться потом как приятная новость."""
    import itertools
    import t290_joint_floor as jf
    out = []
    for combo in itertools.combinations(sorted(stats), k):
        inc = sum(stats[s]["income"] for s in combo)
        fl = jf.subset_joint_floor(matrix, list(combo))
        if fl and inc == inc:
            out.append((inc / fl, combo))
    return sorted(out, reverse=True)


def floor_stability(m_a: dict, m_b: dict, combo) -> float:
    """Устойчивость СОВМЕСТНОГО пола состава между двумя кусками: min/max, 0..1.

    ЗАЧЕМ (16.09, T-272 п.3). Честный суд показал, что все провалы отбора по новой
    цели сидят в составах с одной ногой, и ломает их НЕ доход, а пол: у
    AUDCAD+AUDNZD+USDCAD совместный пол 1 214 на обучении и 8 382 на проверке, у
    состава без неё 4 328 против 4 254. При этом СОБСТВЕННЫЙ пол виновной ноги между
    теми же половинами 883 против 595 - он УМЕНЬШАЕТСЯ. Значит поноговым допуском это
    не ловится в принципе: неустойчив пол СОЧЕТАНИЯ, и мерить надо его.

    Оба куска берутся ТОЛЬКО из обучения - правило, заглядывающее в проверку, мерило
    бы ясновидение.
    """
    import t290_joint_floor as jf
    a = jf.subset_joint_floor(m_a, list(combo))
    b = jf.subset_joint_floor(m_b, list(combo))
    if not a or not b:
        return 0.0
    lo, hi = (a, b) if a <= b else (b, a)
    return float(lo) / float(hi)


def joint_ratios_stable(stats: dict, matrix: dict, m_a: dict, m_b: dict, k: int,
                        keep: float = 0.5) -> tuple:
    """(лучший состав по отношению СРЕДИ УСТОЙЧИВЫХ, его устойчивость, порог).

    Порог берётся КВАНТИЛЕМ самих составов, а не из головы: keep - доля составов,
    которые допускаются к отбору. Отсекаются наименее устойчивые.
    """
    import itertools
    rows = []
    for combo in itertools.combinations(sorted(stats), k):
        inc = sum(stats[s]["income"] for s in combo)
        fl = jf_floor(matrix, combo)
        if not fl or inc != inc:
            continue
        rows.append((inc / fl, floor_stability(m_a, m_b, combo), combo))
    if not rows:
        return (), 0.0, 0.0
    stabs = sorted(r[1] for r in rows)
    idx = max(0, min(len(stabs) - 1, int(len(stabs) * (1.0 - keep))))
    thr = stabs[idx]
    good = [r for r in rows if r[1] >= thr] or rows
    good.sort(key=lambda r: -r[0])
    return good[0][2], good[0][1], thr


def jf_floor(matrix: dict, combo):
    import t290_joint_floor as jf
    return jf.subset_joint_floor(matrix, list(combo))


def subset_ratios(stats: dict, k: int) -> list:
    """Отношение доход/пол КАЖДОГО возможного состава из k ног на этом наборе окон.

    ЗАЧЕМ (14.09, поправка к собственному первому прогону). Первая редакция судила отбор
    только против строки "все ноги" - и выиграла 9 из 9, но выигрыш был тривиален: "все
    ноги" тащат GBPCHF с полом 17 395 и NZDCAD с 8 378, поэтому ЛЮБОЙ отбор по отношению
    бьёт их автоматически. Это доказывает не перенос отбора, а то, что капиталоедов брать
    не надо. Настоящий вопрос - переносится ли ПОРЯДОК, и отвечает на него положение
    обученного состава среди ВСЕХ возможных: рядом со средним - не переносится, рядом с
    оракулом - переносится."""
    import itertools
    out = []
    names = sorted(stats)
    for combo in itertools.combinations(names, k):
        b = basket(stats, list(combo))
        if b["ratio"] == b["ratio"]:
            out.append((b["ratio"], combo))
    return sorted(out, reverse=True)


def transfer(hold: dict, chosen: list) -> dict:
    """Где обученный состав стоит среди всех возможных НА ПРОВЕРКЕ: 0 - худший, 1 - оракул."""
    rs = subset_ratios(hold, len(chosen))
    if not rs:
        return {"pct": float("nan"), "oracle": float("nan"), "mean": float("nan"),
                "oracle_legs": ()}
    mine = basket(hold, chosen)["ratio"]
    worse = sum(1 for r, _ in rs if r < mine)
    return {"pct": worse / float(len(rs)), "oracle": rs[0][0],
            "mean": sum(r for r, _ in rs) / float(len(rs)),
            "oracle_legs": rs[0][1]}


def judge(chosen: dict, everything: dict) -> str:
    """Вердикт одной строкой: выигрывает ли отбор у 'всех ног' НА ЧУЖОЙ половине."""
    if chosen["ratio"] != chosen["ratio"] or everything["ratio"] != everything["ratio"]:
        return "нечем судить"
    d = 100.0 * (chosen["ratio"] - everything["ratio"]) / everything["ratio"]
    if abs(d) < 1.0:
        return "вровень (%+.0f%%)" % d
    return ("отбор ЛУЧШЕ на %+.0f%%" % d) if d > 0 else ("отбор ХУЖЕ на %+.0f%%" % d)


def render(report: list, months: int, profile: str) -> str:
    L = ["ОТБОР СОСТАВА КАК ПРОЦЕДУРА (T-271): выбрано на одной половине, показано на другой",
         "ПРОИСХОЖДЕНИЕ: профиль %s, окно %d мес, доход и пол - медианы по окнам половины."
         % (profile, months),
         "КОРЗИНА - СУММА НЕЗАВИСИМЫХ НОГ. Пол сложен как ВЕРХНЯЯ оценка: ноги проваливаются",
         "не одновременно (замер 14.09: совпадение 11.2% времени), общий счёт - предмет T-278.",
         ""]
    hdr = "%-6s %-4s %-30s %9s %9s %8s | %9s %9s %8s  %s" % (
        "делёж", "ног", "состав, выбранный на обучении",
        "дох ОБУЧ", "пол ОБУЧ", "отн ОБУЧ", "дох ПРОВ", "пол ПРОВ", "отн ПРОВ", "вердикт")
    L += [hdr, "-" * len(hdr)]
    for row in report:
        L.append("%-6s %-4d %-30s %9.0f %9.0f %8.3f | %9.0f %9.0f %8.3f  %s" % (
            row["split"], row["top"], ",".join(row["chosen"])[:30],
            row["tr_sel"]["income"], row["tr_sel"]["floor"], row["tr_sel"]["ratio"],
            row["ho_sel"]["income"], row["ho_sel"]["floor"], row["ho_sel"]["ratio"],
            row["verdict"]))
        L.append("%-6s %-4s %-30s %9.0f %9.0f %8.3f | %9.0f %9.0f %8.3f  %s" % (
            "", "все", "(строка сравнения)",
            row["tr_all"]["income"], row["tr_all"]["floor"], row["tr_all"]["ratio"],
            row["ho_all"]["income"], row["ho_all"]["floor"], row["ho_all"]["ratio"], ""))
        tf = row["transfer"]
        L.append("%-6s %-4s %-30s %9s %9s %8s | %9s %9s %8.3f  %s" % (
            "", "", "среди всех составов той же ширины", "", "", "",
            "оракул", "%.3f" % tf["oracle"], tf["mean"],
            "обученный выше %.0f%% составов, оракул %s"
            % (100 * tf["pct"], ",".join(tf["oracle_legs"])[:28])))
    L.append("-" * len(hdr))
    wins = sum(1 for r in report if r["verdict"].startswith("отбор ЛУЧШЕ"))
    ties = sum(1 for r in report if r["verdict"].startswith("вровень"))
    L.append("ИТОГ, СЛАБЫЙ КОНТРОЛЬ: отбор выиграл у 'всех ног' на чужой половине в %d из %d,"
             " вровень %d." % (wins, len(report), ties))
    L.append("Слабый он потому, что 'все ноги' тащат капиталоедов (GBPCHF с полом 17 395), и")
    L.append("любой отбор по отношению бьёт их сам собой - это не перенос порядка.")
    pcts = sorted(100.0 * r["transfer"]["pct"] for r in report
                  if r["transfer"]["pct"] == r["transfer"]["pct"])
    if not pcts:
        L.append("ИТОГ, СИЛЬНЫЙ КОНТРОЛЬ: нечем считать.")
        return NL.join(L) + NL
    lo, mid, hi = pcts[0], pcts[len(pcts) // 2], pcts[-1]
    L.append("ИТОГ, СИЛЬНЫЙ КОНТРОЛЬ: положение обученного состава среди ВСЕХ составов той же")
    L.append("ширины на чужой половине: медиана %.0f%%, худшее %.0f%%, лучшее %.0f%%."
             % (mid, lo, hi))
    if mid >= 80 and lo >= 50:
        L.append("ВЫВОД: ПОРЯДОК ПЕРЕНОСИТСЯ. Состав, выбранный на одной половине, на другой")
        L.append("стоит у верхней границы возможного, а не среди середняков.")
    elif mid >= 60:
        L.append("ВЫВОД: перенос ЧАСТИЧНЫЙ - обученный состав лучше среднего, но не у")
        L.append("оракула; отбором пользоваться можно, выигрыш называть осторожно.")
    else:
        L.append("ВЫВОД: ПОРЯДОК НЕ ПЕРЕНОСИТСЯ. Обученный состав стоит около середины всех")
        L.append("возможных, то есть отбор на этой длине окна неотличим от случайного.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    # ДЕЛЁЖ ИДЁТ ПО ДАТЕ И НЕ ПЕРЕМЕШИВАЕТ: будущее не должно течь в обучение
    rows = [{"start": "2022-0%d-01" % i, "income": i, "floor": -1, "trades": 1} for i in (1, 2, 3, 4)]
    tr, ho = split_by_date(list(reversed(rows)), 0.5)
    assert [r["start"] for r in tr] == ["2022-01-01", "2022-02-01"], tr
    assert [r["start"] for r in ho] == ["2022-03-01", "2022-04-01"], ho
    # граница не может съесть всё
    tr, ho = split_by_date(rows, 0.99)
    assert tr and ho, (tr, ho)
    # ПОЛ БЕРЁТСЯ ПО МОДУЛЮ, знак не должен переворачивать отбор
    st = leg_stat([{"income": 100, "floor": -50, "trades": 3}])
    assert st["floor"] == 50 and abs(st["ratio"] - 2.0) < 1e-9, st
    # ОТБОР ИДЁТ ПО ОТНОШЕНИЮ, а не по доходу: богатая нога с огромным полом проигрывает
    train = {"RICH": leg_stat([{"income": 1000, "floor": -1000, "trades": 1}]),
             "LEAN": leg_stat([{"income": 100, "floor": -10, "trades": 1}])}
    assert pick(train, 1) == ["LEAN"], pick(train, 1)
    # КОРЗИНА СКЛАДЫВАЕТ, и пол складывается тоже (верхняя оценка)
    b = basket(train, ["RICH", "LEAN"])
    assert b["income"] == 1100 and b["floor"] == 1010, b
    # ВЕРДИКТ НАЗЫВАЕТ СТОРОНУ И НЕ ПУТАЕТ ЗНАК
    better = judge({"ratio": 2.0}, {"ratio": 1.0})
    worse = judge({"ratio": 0.5}, {"ratio": 1.0})
    assert better.startswith("отбор ЛУЧШЕ") and worse.startswith("отбор ХУЖЕ"), (better, worse)
    assert judge({"ratio": 1.0}, {"ratio": 1.0}).startswith("вровень")
    # ОТЧЁТ БЕЗ ПОБЕД ОБЯЗАН СКАЗАТЬ ЭТО ПРЯМО, а не промолчать
    row = dict(split="0.50", top=1, chosen=["LEAN"],
               tr_sel=b, ho_sel=b, tr_all=b, ho_all=b, verdict="вровень (+0%)",
               transfer={"pct": 0.5, "oracle": 2.0, "mean": 1.0, "oracle_legs": ("LEAN",)})
    txt = render([row], 24, "robo")
    assert "строка сравнения" in txt and "СИЛЬНЫЙ КОНТРОЛЬ" in txt, txt
    # СЕРЕДИНА СРЕДИ ВСЕХ СОСТАВОВ - ЭТО ОТКАЗ, и он обязан быть назван словом
    assert "НЕ ПЕРЕНОСИТСЯ" in txt, txt
    good = dict(row, transfer={"pct": 0.95, "oracle": 2.0, "mean": 1.0, "oracle_legs": ("LEAN",)})
    assert "ПОРЯДОК ПЕРЕНОСИТСЯ" in render([good], 24, "robo")
    part = dict(row, transfer={"pct": 0.65, "oracle": 2.0, "mean": 1.0, "oracle_legs": ("LEAN",)})
    assert "ЧАСТИЧНЫЙ" in render([part], 24, "robo")
    # ПЕРЕНОС МЕРИТСЯ ПОЛОЖЕНИЕМ СРЕДИ ВСЕХ СОСТАВОВ, а не победой над "всеми ногами"
    hold = {"A": leg_stat([{"income": 100, "floor": -10, "trades": 1}]),
            "B": leg_stat([{"income": 100, "floor": -20, "trades": 1}]),
            "C": leg_stat([{"income": 100, "floor": -50, "trades": 1}])}
    rs = subset_ratios(hold, 2)
    assert len(rs) == 3 and rs[0][1] == ("A", "B"), rs
    best = transfer(hold, ["A", "B"])
    # доля СТРОГО ХУДШИХ: у лучшего из трёх составов это 2/3, а не единица - число
    # читается как "выше скольких", и на маленьком наборе единицы быть не может
    assert abs(best["pct"] - 2.0 / 3.0) < 1e-9 and best["oracle_legs"] == ("A", "B"), best
    assert abs(basket(hold, ["A", "B"])["ratio"] - best["oracle"]) < 1e-9, best
    worst = transfer(hold, ["B", "C"])
    assert worst["pct"] < 0.5, worst
    assert best["mean"] < best["oracle"], best
    # УСТОЙЧИВОСТЬ ПОЛА: заведомые матрицы, где один состав скачет, а другой нет.
    # Матрица - {окно: {нога: [часовые значения]}}, пол это модуль минимума СУММЫ.
    import numpy as np
    m_a = {"w1": {"A": np.array([-10.0, -5.0]), "B": np.array([-10.0, -5.0]),
                  "C": np.array([-1.0, -1.0])}}
    m_b = {"w2": {"A": np.array([-10.0, -5.0]), "B": np.array([-70.0, -5.0]),
                  "C": np.array([-1.0, -1.0])}}
    # состав A+C: пол 11 и 11 -> устойчив; A+B: пол 20 и 80 -> скачет вчетверо
    assert abs(floor_stability(m_a, m_b, ("A", "C")) - 1.0) < 1e-9,         floor_stability(m_a, m_b, ("A", "C"))
    assert abs(floor_stability(m_a, m_b, ("A", "B")) - 0.25) < 1e-9,         floor_stability(m_a, m_b, ("A", "B"))
    # ОТБОР СРЕДИ УСТОЙЧИВЫХ ОБЯЗАН ОТВЕРГНУТЬ БОЛЕЕ ДОХОДНЫЙ, НО СКАЧУЩИЙ СОСТАВ:
    # у A+B отношение выше, но пол пляшет, и правило обязано взять A+C
    st2 = {"A": {"income": 100.0, "floor": 1.0, "trades": 1, "ratio": 1.0, "n": 1},
           "B": {"income": 900.0, "floor": 1.0, "trades": 1, "ratio": 9.0, "n": 1},
           "C": {"income": 50.0, "floor": 1.0, "trades": 1, "ratio": 1.0, "n": 1}}
    # БЕЗ ФИЛЬТРА побеждает САМЫЙ ДОХОДНЫЙ, и он же самый скачущий: у B+C отношение
    # 950/11 = 86 против 1000/20 = 50 у A+B, а устойчивость 11/71 = 0.155 - худшая.
    # Это контроль: он показывает, что дальше решает ИМЕННО фильтр.
    combo0, st0, _thr0 = joint_ratios_stable(st2, m_a, m_a, m_b, 2, keep=1.0)
    assert combo0 == ("B", "C"), combo0
    assert st0 < 0.2, st0
    # С ФИЛЬТРОМ, допускающим только верхнюю треть, остаётся устойчивый A+C
    combo, st, thr = joint_ratios_stable(st2, m_a, m_a, m_b, 2, keep=0.3)
    assert combo == ("A", "C"), (combo, st, thr)
    assert st > 0.9 and 0.0 <= thr <= 1.0, (st, thr)
    print("самопроверка t271_composition: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--months", type=int, default=24)
    ap.add_argument("--symbols", default="")
    ap.add_argument("--top", default="3,4,5", help="сколько ног брать в состав")
    ap.add_argument("--splits", default=",".join(str(s) for s in SPLITS))
    ap.add_argument("--min-windows", type=int, default=8)
    ap.add_argument("--pick", default="ratio", choices=("ratio", "stable"),
                    help="ratio - лучший состав обучения по отношению (как было); "
                         "stable - лучший СРЕДИ УСТОЙЧИВЫХ по совместному полу "
                         "(устойчивость мерится ВНУТРИ обучения, T-272 п.3)")
    ap.add_argument("--floor", default="sum", choices=("sum", "joint"),
                    help="sum - пол складывается по ногам (верхняя оценка); "
                         "joint - настоящий совместный пол по часовым кривым")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    import t260_daily_runner as dr
    dr.PROFILE, dr.MONTHS_USED = a.profile, a.months
    legs = [s.strip().upper() for s in a.symbols.split(",") if s.strip()] or \
        [s for s in ("AUDCAD", "AUDNZD", "CADCHF", "EURCAD", "EURCHF", "EURGBP",
                     "EURUSD", "GBPCHF", "GBPUSD", "NZDCAD", "NZDUSD", "USDCAD")]
    data = {}
    for s in legs:
        r = dr.rows(s, a.profile)
        if len(r) >= a.min_windows:
            data[s] = r
    if len(data) < 3:
        print("ног с карточками меньше трёх - процедуре нечего отбирать")
        return 1
    matrix = None
    if a.floor == "joint":
        import t290_joint_floor as jf
        print("строю матрицу часов по %d ногам - это один проход по карточкам" % len(data),
              flush=True)
        _, matrix = jf.hour_matrix(sorted(data), a.profile, a.months)
        print("матрица готова: окон %d" % len(matrix), flush=True)

    def _half_matrix(share, which):
        if matrix is None:
            return None
        names = set()
        for s, r in data.items():
            part = split_by_date(r, share)[which]
            names |= {"d" + x["start"].replace("-", "") for x in part}
        return {k: v for k, v in matrix.items() if k in names}

    def _rows_matrix(parts):
        names = set()
        for s, part in parts.items():
            names |= {"d" + x["start"].replace("-", "") for x in part}
        return {k: v for k, v in matrix.items() if k in names}

    def _basket(stats, legs, half_m):
        b = basket(stats, legs)
        if half_m is not None:
            import t290_joint_floor as jf
            fl = jf.subset_joint_floor(half_m, list(legs))
            b = dict(b, floor=fl, ratio=(b["income"] / fl) if fl else float("nan"))
        return b

    report = []
    for share in [float(x) for x in a.splits.split(",") if x.strip()]:
        train = {s: leg_stat(split_by_date(r, share)[0]) for s, r in data.items()}
        hold = {s: leg_stat(split_by_date(r, share)[1]) for s, r in data.items()}
        mtr, mho = _half_matrix(share, 0), _half_matrix(share, 1)
        mq1 = mq2 = None
        if matrix is not None and a.pick == "stable":
            # ДВА КУСКА ВНУТРИ ОБУЧЕНИЯ: проверка остаётся нетронутой
            q1 = {s: split_by_date(split_by_date(r, share)[0], 0.5)[0] for s, r in data.items()}
            q2 = {s: split_by_date(split_by_date(r, share)[0], 0.5)[1] for s, r in data.items()}
            mq1 = _rows_matrix(q1)
            mq2 = _rows_matrix(q2)
        for top in [int(x) for x in a.top.split(",") if x.strip()]:
            stab_note = None
            if matrix is None:
                chosen = pick(train, top)
            elif a.pick == "stable":
                # ОТБОР СРЕДИ УСТОЙЧИВЫХ: сначала отсекаются составы, у которых
                # совместный пол скачет ВНУТРИ обучения, потом берётся лучший по
                # отношению. Оба куска - из обучения, в проверку не заглядываем.
                combo, st, thr = joint_ratios_stable(train, mtr, mq1, mq2, top)
                chosen = list(combo)
                stab_note = (st, thr)
            else:
                # ОТБОР ПО НАСТОЯЩЕМУ ПОЛУ КОРЗИНЫ: лучший состав НА ОБУЧЕНИИ из всех
                # возможных, а не жадная верхушка по одиночным отношениям
                chosen = list(joint_ratios(train, mtr, top)[0][1])
            row = dict(split="%.2f" % share, top=top, chosen=chosen,
                       tr_sel=_basket(train, chosen, mtr), ho_sel=_basket(hold, chosen, mho),
                       tr_all=_basket(train, list(data), mtr),
                       ho_all=_basket(hold, list(data), mho))
            row["verdict"] = judge(row["ho_sel"], row["ho_all"])
            if matrix is None:
                row["transfer"] = transfer(hold, chosen)
            else:
                rs = joint_ratios(hold, mho, top)
                mine = row["ho_sel"]["ratio"]
                worse = sum(1 for r, _ in rs if r < mine)
                row["transfer"] = {"pct": worse / float(len(rs)) if rs else float("nan"),
                                   "oracle": rs[0][0] if rs else float("nan"),
                                   "mean": (sum(r for r, _ in rs) / len(rs)) if rs else float("nan"),
                                   "oracle_legs": rs[0][1] if rs else ()}
            row["stab"] = stab_note
            report.append(row)
    txt = render(report, a.months, a.profile)
    if a.pick == "stable":
        L = ["", "ПРАВИЛО ОТБОРА: среди составов, УСТОЙЧИВЫХ по совместному полу.",
             "Устойчивость мерится ВНУТРИ обучения (два его куска), в проверку правило",
             "не заглядывает. Порог - квантиль самих составов, допускается половина.",
             "%-7s %-4s %-12s %-12s %s" % ("делёж", "ног", "устойчивость", "порог", "состав")]
        for r in report:
            st = r.get("stab")
            if not st:
                continue
            L.append("%-7s %-4s %-12.3f %-12.3f %s"
                     % (r["split"], r["top"], st[0], st[1], ",".join(r["chosen"])))
        txt = txt + chr(10).join(L) + chr(10)
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
