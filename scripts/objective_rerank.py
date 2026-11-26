# -*- coding: utf-8 -*-
"""T-072: переранжирует ли уже посчитанные кампании метрика, которой судит приёмка.

ВОПРОС, РАДИ КОТОРОГО НАПИСАНО. Кампания максимизирует
`equity_recovery_factor` (optimize_supervisor_config_fast.py:569), а ворота
приёмки судят ДОХОД НА ДОЛЛАР ПОЛА. Что это разные величины - видно из кода;
чего до сих пор никто не мерил - НАСКОЛЬКО по-разному они упорядочивают один и
тот же набор испытаний. Приёмка T-072 требует именно этого замера и прямо
называет честный ноль результатом: если ранжировка не меняется, менять было
нечего.

ПРОГОНЫ НЕ НУЖНЫ. Карточка кампании уже несёт всё: `hourly_curves` (почасовые
плавающая и маржа обеих сторон) дают пол по канонической функции Т38, а
`sub_periods` дают помесячную выборку для квантильного оценивателя и частоты.

ТРИ КОЛОНКИ, А НЕ ДВЕ - обвинений против recF два, и лечатся они разным:

    recF   net_profit / equity_max_drawdown - что кампания оптимизирует СЕЙЧАС.
           Числитель не видит висящей корзины вовсе, знаменатель её видит;
    gate   net_profit_liquidation / пол - величина приёмки, как она есть;
    tail   та же величина, но доход оценён МЕДИАНОЙ под-периода: при alpha
           ~1.35 сумма несостоятельна, квантиль состоятелен.

recF -> gate меряет «не та ВЕЛИЧИНА», gate -> tail меряет «не тот
ОЦЕНИВАТЕЛЬ». Слить их в одно число значило бы не суметь ответить, что чинить.

ПРИБОР ОБЯЗАН УМЕТЬ ПРОВАЛИТЬСЯ (FINDINGS, раздел про приборы, умеющие только
подтвердить). `--self-test` проверяет это отдельными утверждениями: ранг против
самого себя обязан дать ровно 1.0, против своего отрицания ровно -1.0, пол на
опубликованном референсе 4-ножки обязан совпасть с 6225, а пересчёт recF из
собственных полей карточки - с записанным в ней значением.

ЗАПУСК:
    python -X utf8 scripts/objective_rerank.py --catalog EURUSD_reference
    python -X utf8 scripts/objective_rerank.py --self-test

Отчёт: run_catalog/T072_RERANK/report.txt (+ rerank.json), и КОМПАКТНАЯ сводка
в docs/reports/ - run_catalog под .gitignore и чистится по расписанию, а вывод,
чья единственная улика лежит в .gitignore, считается незаписанным (CLAUDE.md).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.objective import (  # noqa: E402
    ObjectiveUnavailable, floor_of, gate_objective, hang_frequency,
    legacy_objective, median_ci, sub_period_incomes, wilson)
from python_bridge.progress import Progress  # noqa: E402

DEFAULT_CATALOGS = ["EURUSD_reference", "AUDNZD_reference",
                    "PARETO3_EURUSD", "EURUSD_KOPILKA_LADDER_2022_2026"]
DEFAULT_TOP = 10

#: ШУМОВОЙ ПОЛ ПЕРЕНОСА, уже измеренный этим проектом: реплики USDCAD дали
#: 0.21-0.34 по доходу на доллар пола, и «эффект меньше ~0.13 одной парой
#: неразличим» (docs/journal/2026-08.part1.md, запись про запуск Т40). Величина
#: та же самая, что считает `gate`, поэтому полосу можно применять напрямую:
#: два кандидата, разошедшиеся меньше чем на неё, различаются не данными.
#: Приёмка T-072 требует именно этого - назвать РАЗЛИЧИМЫЙ эффект, а не
#: объявлять «слабым» то, что на деле неразличимо.
NOISE_FLOOR_LO = 0.21
NOISE_FLOOR_HI = 0.34


# --------------------------------------------------------------------------
# Ранговая арифметика. Своя, не scipy: правило проекта - считаться на коробке,
# где scipy не гарантирован (scripts/drift_persistence.py:119).
# --------------------------------------------------------------------------

def _avg_ranks(x: np.ndarray) -> np.ndarray:
    """Средние ранги со связями (как у Спирмена по определению)."""
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(x.size, dtype=np.float64)
    sx = x[order]
    i = 0
    while i < x.size:
        j = i
        while j + 1 < x.size and sx[j + 1] == sx[i]:
            j += 1
        ranks[order[i:j + 1]] = 0.5 * (i + j) + 1.0
        i = j + 1
    return ranks


def spearman(a, b) -> float:
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    if a.size < 3:
        return float("nan")
    ra, rb = _avg_ranks(a), _avg_ranks(b)
    ra = ra - ra.mean()
    rb = rb - rb.mean()
    den = math.sqrt(float((ra * ra).sum()) * float((rb * rb).sum()))
    return float((ra * rb).sum() / den) if den > 0 else float("nan")


def _tie_term(x: np.ndarray) -> float:
    _, counts = np.unique(x, return_counts=True)
    return float(np.sum(counts * (counts - 1) / 2.0))


def kendall_tau_b(a, b) -> float:
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    n = a.size
    if n < 3:
        return float("nan")
    s = 0.0
    for i in range(n - 1):
        s += float(np.sum(np.sign(a[i + 1:] - a[i]) * np.sign(b[i + 1:] - b[i])))
    n0 = n * (n - 1) / 2.0
    d = math.sqrt((n0 - _tie_term(a)) * (n0 - _tie_term(b)))
    return float(s / d) if d > 0 else float("nan")


# --------------------------------------------------------------------------
# Чтение карточек
# --------------------------------------------------------------------------

def discover_catalogs(catalog_root: str, min_scored: int) -> list:
    """Каталоги, где есть что ранжировать, - по SQL-индексу, а не по чтению.

    Список каталогов, набранный руками, протухает первым: это ровно тот случай,
    когда «сделано вручную» обязано стать кодом. Индекс отвечает за
    миллисекунды, полное чтение карточек - за минуты.
    """
    import sqlite3

    out = []
    for name in sorted(os.listdir(catalog_root)):
        db = os.path.join(catalog_root, name, "registry.sqlite3")
        if not os.path.isfile(db):
            continue
        try:
            con = sqlite3.connect(
                "file:%s?mode=ro" % db.replace("\\", "/"), uri=True)
            n = con.execute("select count(*) from test_runs "
                            "where profit is not null").fetchone()[0]
            con.close()
        except Exception:  # noqa: BLE001 - битый индекс это «нечего ранжировать»
            continue
        if n >= min_scored:
            out.append((name, n))
    return [name for name, _n in sorted(out, key=lambda kv: -kv[1])]


def iter_scored(catalog_dir: str, stats: dict | None = None):
    """(run_id, doc, test_run) каждой карточки, где испытание реально считалось.

    Потоково и по одной: карточка четырёхлетней кампании весит до 3 МБ, и
    держать каталог в памяти незачем.

    `stats` СЧИТАЕТ нечитаемые карточки, и это не украшение. Молча пропущенная
    битая карточка уменьшает n ранжировки, ничего об этом не сказав, - ровно тот
    класс тишины, который в этом проекте уже прятал цену стратегии. Отчёт
    печатает счётчик; ноль там - утверждение, а не отсутствие проверки.
    """
    names = sorted(n for n in os.listdir(catalog_dir)
                   if n.endswith(".json") and not n.startswith("_"))
    for name in names:
        path = os.path.join(catalog_dir, name)
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as exc:
            if stats is not None:
                stats["unreadable"] = stats.get("unreadable", 0) + 1
                stats.setdefault("unreadable_examples", []).append(
                    f"{name}: {type(exc).__name__}")
            continue
        for tr in doc.get("test_runs") or []:
            if tr.get("net_profit") is None or tr.get("error"):
                continue
            yield doc.get("run_id") or name[:-5], doc, tr
            break


def trial_row(run_id: str, tr: dict, reserve_rule: str) -> dict:
    """Все три целевые функции одного испытания + всё, чем их читают."""
    row = {
        "run_id": run_id,
        "trades": tr.get("trades"),
        "net_profit": tr.get("net_profit"),
        "net_liq": tr.get("net_profit_liquidation"),
        "equity_dd": tr.get("equity_max_drawdown"),
        "recF": legacy_objective(tr),
        "period": tr.get("period"),
        "deposit": tr.get("deposit"),
    }
    try:
        est, mode, hours = floor_of(tr, reserve_rule=reserve_rule)
        row.update(floor=est.floor, floor_base=est.base, fmin=est.fmin,
                   margin_peak=est.margin_peak, curve_mode=mode,
                   curve_hours=hours)
    except ObjectiveUnavailable as exc:
        row["floor_error"] = str(exc)
    for name, kw in (("gate", {}), ("tail", {"tail_safe": True})):
        try:
            row[name] = gate_objective(tr, reserve_rule=reserve_rule, **kw)
        except ObjectiveUnavailable as exc:
            row[name + "_error"] = str(exc)
    subs = sub_period_incomes(tr)
    row["n_sub"] = len(subs)
    if subs:
        row["median_sub"] = float(np.median(subs))
        # T-176 follow-up (30.08): the CAPPED candidate. gate and tail are
        # both RATIOS with the floor in the denominator, and that is the
        # exploit measured on V7_EURCAD_V3: a champion doubled the IS score
        # (4.86 -> 8.74) by loading the exit family, which crushes the floor,
        # then lost 0 of 10 OOS windows.
        # A ratio rewards capital EFFICIENCY - which pays only if the freed
        # capital can be redeployed. We deploy a FIXED deposit at a FIXED
        # lot, so a config with a 215-dollar floor does not let us run three
        # of them; it simply earns less. Right there in this catalog: floor
        # 215 earns 1 577 and scores 7.49, while floor 758 earns 2 757 and
        # scores 3.64.
        # So: MONEY, tail-safe (median sub-period, because at alpha ~1.35 a
        # sum is not consistent), REFUSED outright when the floor exceeds a
        # named share of the deposit. No denominator, hence no exploit; risk
        # bounded by an explicit line instead of a quotient.
        # share of the deposit above which the floor is refused outright
        _CAP_SHARE = 0.25
        _dep = row.get("deposit") or 10000.0
        _fl = row.get("floor")
        # MONEY here is net_profit_liquidation - the window's actual result
        # with the hanging basket paid for - NOT the median sub-period. The
        # first cut used the median and its top-5 all had liquidation income
        # of exactly ZERO while scoring 475-726: a median is honest about the
        # typical period and blind to the one that ruins the window, which is
        # the very thing we are trying not to buy. Median stays the right
        # tool for JUDGING a lever across windows; it is the wrong tool for
        # SELECTING inside one.
        _money = row.get("net_liq")
        row["cap"] = (_money
                      if (_fl is not None and _money is not None
                          and _fl <= _CAP_SHARE * _dep)
                      else None)
        row["cap_share"] = _CAP_SHARE
        # T-176: КОМПЛЕКСНЫЙ критерий - те же деньги, но с воротами по доле
        # прибыльных под-периодов. Считаем здесь же, чтобы сравнить все
        # кандидаты на одних и тех же оплаченных карточках.
        _share = (sum(1 for v in subs if v > 0) / float(len(subs))
                  if subs else None)
        row["share_pos"] = _share
        row["cons"] = (row["cap"]
                       if (row.get("cap") is not None and _share is not None
                           and len(subs) >= 3 and _share >= 0.5)
                       else None)
        row["worst_sub"] = float(min(subs))
        lo, hi = median_ci(subs)
        row["median_lo"], row["median_hi"] = lo, hi
        med = row["median_sub"]
        row["worst_to_median"] = (row["worst_sub"] / med) if med > 0 else None
    k, n = hang_frequency(tr)
    row["hang_k"], row["hang_n"] = k, n
    if n:
        lo, hi = wilson(k, n)
        row["hang_frac"], row["hang_lo"], row["hang_hi"] = k / n, lo, hi
    return row


# --------------------------------------------------------------------------
# Сравнение ранжировок
# --------------------------------------------------------------------------

def compare(rows: list, key_a: str, key_b: str, top: int) -> dict:
    """Переранжировка A против B на общем подмножестве, где обе величины есть."""
    both = [r for r in rows
            if r.get(key_a) is not None and r.get(key_b) is not None]
    if len(both) < 3:
        return {"n": len(both), "error": "слишком мало испытаний с обеими "
                                         "величинами"}
    a = np.array([float(r[key_a]) for r in both])
    b = np.array([float(r[key_b]) for r in both])
    ord_a = sorted(both, key=lambda r: -float(r[key_a]))
    ord_b = sorted(both, key=lambda r: -float(r[key_b]))
    top_a = [r["run_id"] for r in ord_a[:top]]
    top_b = [r["run_id"] for r in ord_b[:top]]
    idx_b = {r["run_id"]: i + 1 for i, r in enumerate(ord_b)}
    idx_a = {r["run_id"]: i + 1 for i, r in enumerate(ord_a)}
    return {
        "n": len(both),
        "spearman": spearman(a, b),
        "kendall_tau_b": kendall_tau_b(a, b),
        "top": top,
        "top_overlap": len(set(top_a) & set(top_b)),
        "champion_a": top_a[0],
        "champion_a_rank_in_b": idx_b[top_a[0]],
        "champion_b": top_b[0],
        "champion_b_rank_in_a": idx_a[top_b[0]],
        "top_a": top_a,
        "top_b": top_b,
    }


def indistinguishable(rows: list, key: str, top: int) -> dict:
    """Сколько из верхушки НЕОТЛИЧИМО от лидера при этом числе под-периодов.

    Полоса берётся из непараметрического интервала для медианы под-периода
    (median_ci) и переводится в единицы целевой функции делением на СВОЙ пол.
    Смысл ровно тот, которого требует приёмка T-072: решение, различающее
    меньше полосы, объявляется НЕРАЗЛИЧИМЫМ, а не «слабым».
    """
    have = [r for r in rows if r.get(key) is not None and r.get("floor")
            and r.get("median_lo") is not None
            and not math.isnan(r.get("median_lo", float("nan")))]
    if not have:
        return {"n": 0, "error": "нет испытаний с оценимой полосой"}
    ordered = sorted(have, key=lambda r: -float(r[key]))[:top]
    lead = ordered[0]
    n_sub = lead["n_sub"]
    lead_lo = lead["median_lo"] * n_sub / lead["floor"]
    lead_hi = lead["median_hi"] * n_sub / lead["floor"]
    n_overlap = 0
    band_rows = []
    for r in ordered:
        lo = r["median_lo"] * r["n_sub"] / r["floor"]
        hi = r["median_hi"] * r["n_sub"] / r["floor"]
        ov = not (hi < lead_lo or lo > lead_hi)
        n_overlap += int(ov)
        band_rows.append({"run_id": r["run_id"], "value": float(r[key]),
                          "n_sub": r["n_sub"],
                          "lo": lo, "hi": hi, "overlaps_leader": ov})
    return {"n": len(ordered), "leader": lead["run_id"], "n_sub": n_sub,
            "leader_lo": lead_lo, "leader_hi": lead_hi,
            "indistinguishable": n_overlap, "rows": band_rows}


# --------------------------------------------------------------------------
# Самопроверка: прибор обязан уметь сказать «нет»
# --------------------------------------------------------------------------

def within_noise_floor(rows: list, key: str, top: int) -> dict:
    """Сколько из верхушки лежит ВНУТРИ уже измеренного шумового пола переноса.

    Это второй, независимый ответ на «что здесь вообще различимо». Первый
    (indistinguishable) берёт полосу из СОБСТВЕННОЙ выборки под-периодов
    конфига; этот - из ВНЕШНЕГО замера реплик, который стоил машинного времени
    и записан в журнале. Совпадут - вывод крепче; разойдутся - это само по себе
    предмет для разбора, а не повод выбрать удобное.
    """
    have = [r for r in rows if r.get(key) is not None]
    if not have:
        return {"n": 0}
    ordered = sorted(have, key=lambda r: -float(r[key]))[:top]
    lead = float(ordered[0][key])
    return {
        "n": len(ordered),
        "leader": ordered[0]["run_id"],
        "leader_value": lead,
        "within_lo": sum(1 for r in ordered
                         if lead - float(r[key]) <= NOISE_FLOOR_LO),
        "within_hi": sum(1 for r in ordered
                         if lead - float(r[key]) <= NOISE_FLOOR_HI),
        "spread_top": lead - float(ordered[-1][key]),
    }


def self_test() -> int:
    from scripts.capital_floor import floor_estimate

    fails = []

    def check(name, cond, detail=""):
        print(f"  {'OK  ' if cond else 'ПРОВАЛ'} {name}"
              + (f" - {detail}" if detail else ""))
        if not cond:
            fails.append(name)

    x = np.array([3.0, 1.0, 4.0, 1.5, 9.0, 2.6, 5.0, 8.0])
    check("ранг против самого себя = 1.0",
          abs(spearman(x, x) - 1.0) < 1e-12, f"{spearman(x, x):.6f}")
    check("ранг против своего отрицания = -1.0",
          abs(spearman(x, -x) + 1.0) < 1e-12, f"{spearman(x, -x):.6f}")
    check("тау против самого себя = 1.0",
          abs(kendall_tau_b(x, x) - 1.0) < 1e-12)
    check("тау против своего отрицания = -1.0",
          abs(kendall_tau_b(x, -x) + 1.0) < 1e-12)
    # известное значение: полностью перевёрнутая пара обязана дать ровно -1,
    # а независимая перестановка - что-то заметно меньше единицы по модулю.
    rng = np.random.default_rng(42)
    y = rng.permutation(x)
    check("случайная перестановка НЕ даёт 1.0", abs(spearman(x, y)) < 0.99,
          f"{spearman(x, y):.3f}")

    # Референс 4-ножки из докстринга scripts/capital_floor.py: там он назван
    # округлённо («= 6225»), точная арифметика (4641 + 677 x 0.5) x 1.25 даёт
    # 6224.375. Проверка написана по АРИФМЕТИКЕ, а не по округлению из текста:
    # первая редакция утверждала 6225.125 и честно провалилась - ровно то, ради
    # чего самопроверка и существует.
    est = floor_estimate([-4641.0], margin_const=677.0, reserve_rule="so50")
    check("пол на опубликованном референсе 4-ножки = 6224.375",
          abs(est.floor - 6224.375) < 0.01, f"{est.floor:.3f}")

    m = {"trades": 10, "equity_recovery_factor": 2.5}
    check("recF копия совпадает с кампанией", legacy_objective(m) == 2.5)
    check("мёртвый конфиг наказан", legacy_objective({"trades": 0}) == -1000.0)

    # непараметрический интервал: на 6 наблюдениях он обязан существовать,
    # на 5 - честно отсутствовать, а не выдумываться.
    lo, hi = median_ci([1, 2, 3, 4, 5, 6])
    check("интервал медианы на 6 наблюдениях есть",
          not math.isnan(lo) and lo <= 3.5 <= hi, f"[{lo}, {hi}]")
    check("интервал медианы на 5 наблюдениях отсутствует",
          math.isnan(median_ci([1, 2, 3, 4, 5])[0]))

    lo, hi = wilson(3, 18)
    check("Уилсон воспроизводит 3 из 18 = 5.8%..39.2%",
          abs(lo - 0.058) < 0.002 and abs(hi - 0.392) < 0.002,
          f"{lo * 100:.1f}%..{hi * 100:.1f}%")

    # отказ обязан быть громким
    try:
        gate_objective({"trades": 5, "net_profit_liquidation": 100.0})
        check("конфиг без кривых отвергнут", False, "не поднял исключение")
    except ObjectiveUnavailable as exc:
        check("конфиг без кривых отвергнут", True, str(exc))

    print()
    if fails:
        print(f"САМОПРОВЕРКА ПРОВАЛЕНА: {len(fails)} из проверок - "
              + ", ".join(fails))
        return 1
    print("САМОПРОВЕРКА ПРОЙДЕНА")
    return 0


# --------------------------------------------------------------------------
# Отчёт
# --------------------------------------------------------------------------

def _fmt(v, nd=2, dash="-"):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return dash
    return f"{v:.{nd}f}"


def catalog_report(name: str, rows: list, top: int, reserve_rule: str,
                   read_stats: dict | None = None) -> dict:
    scored = len(rows)
    # ОДНО ОКНО НА РАНЖИРОВКУ. recF механически падает на длинных окнах
    # (максимум просадки растёт как n^(1/alpha)), поэтому смешать в одном
    # порядке испытания разных окон значило бы ранжировать длину окна, а не
    # конфиг. Каталог обычно однороден, но не обязан быть: карточку могли
    # пересчитать на другом окне или депозите. Берётся МОДАЛЬНОЕ окно, всё
    # остальное отбрасывается СО СЧЁТОМ, а не молча.
    periods = {}
    for r in rows:
        key = tuple(r.get("period") or ("?", "?"))
        periods[key] = periods.get(key, 0) + 1
    modal = max(periods, key=periods.get) if periods else ("?", "?")
    dropped = [r for r in rows
               if tuple(r.get("period") or ("?", "?")) != modal]
    rows = [r for r in rows
            if tuple(r.get("period") or ("?", "?")) == modal]
    deposits = sorted({r.get("deposit") for r in rows
                       if r.get("deposit") is not None})
    with_floor = [r for r in rows if r.get("floor")]
    res = {
        "catalog": name,
        "reserve_rule": reserve_rule,
        "n_scored": scored,
        "period": list(modal),
        "n_other_period": len(dropped),
        "n_periods": len(periods),
        "deposits": deposits,
        "n_with_floor": len(with_floor),
        "n_unreadable": int((read_stats or {}).get("unreadable", 0)),
        "unreadable_examples": list(
            (read_stats or {}).get("unreadable_examples", []))[:3],
        "floor_errors": {},
        "curve_modes": {},
    }
    for r in rows:
        if r.get("floor_error"):
            key = r["floor_error"].split(" - ")[0][:60]
            res["floor_errors"][key] = res["floor_errors"].get(key, 0) + 1
        if r.get("curve_mode"):
            res["curve_modes"][r["curve_mode"]] = \
                res["curve_modes"].get(r["curve_mode"], 0) + 1
    res["recF_vs_gate"] = compare(rows, "recF", "gate", top)
    res["recF_vs_tail"] = compare(rows, "recF", "tail", top)
    res["gate_vs_tail"] = compare(rows, "gate", "tail", top)
    res["gate_vs_cap"] = compare(rows, "gate", "cap", top)
    res["recF_vs_cap"] = compare(rows, "recF", "cap", top)
    res["band_gate"] = indistinguishable(rows, "gate", top)
    res["noise_gate"] = within_noise_floor(rows, "gate", top)

    # РАЗРЕЗ ПО ВИСЯКУ - главный вопрос механизма, а не ещё одна колонка.
    # recF считает прибыль ЗАКРЫТЫХ корзин, ворота - ликвидационную. Там, где
    # висяка нет, обе величины отличаются почти константой (пол примерно
    # пропорционален просадке эквити), и ранжировки обязаны почти совпасть.
    # Значит расхождение целиком живёт на конфигах С ВИСЯКОМ, и мерить его
    # надо ОТДЕЛЬНО: общее ро по каталогу разбавлено безвисячным большинством
    # ровно так же, как пул сторон разбавлял таблицу токсичности.
    def _hangs(r):
        np_, nl = r.get("net_profit"), r.get("net_liq")
        if np_ is None or nl is None:
            return None
        return abs(float(np_) - float(nl)) > 0.01

    hung = [r for r in rows if _hangs(r) is True]
    clean = [r for r in rows if _hangs(r) is False]
    res["n_hung"] = len(hung)
    res["n_clean"] = len(clean)
    res["recF_vs_gate_hung"] = compare(hung, "recF", "gate", top)
    res["recF_vs_gate_clean"] = compare(clean, "recF", "gate", top)

    # Что видно только если посмотреть: сколько чемпионов старой метрики
    # ТЕРЯЮТ деньги, когда висящую корзину считают.
    both = [r for r in rows if r.get("gate") is not None]
    if both:
        top_recF = sorted(both, key=lambda r: -r["recF"])[:top]
        res["top_recF_negative_net_liq"] = sum(
            1 for r in top_recF if (r.get("net_liq") or 0.0) < 0)
        res["top_recF_rows"] = [
            {k: r.get(k) for k in ("run_id", "recF", "gate", "tail",
                                   "net_profit", "net_liq", "floor",
                                   "hang_k", "hang_n", "n_sub")}
            for r in top_recF]
        capped = [r for r in rows if r.get("cap") is not None]
        res["n_cap_ok"] = len(capped)
        res["n_cap_refused"] = len(rows) - len(capped)
        consed = [r for r in rows if r.get("cons") is not None]
        res["n_cons_ok"] = len(consed)
        res["top_cons"] = [
            {k: r.get(k) for k in ("run_id", "recF", "gate", "cap", "cons",
                                   "share_pos", "net_liq", "floor",
                                   "hang_k", "hang_n")}
            for r in sorted(consed, key=lambda r: -r["cons"])[:top]]
        res["top_cap"] = [
            {k: r.get(k) for k in ("run_id", "recF", "gate", "tail", "cap",
                                   "net_profit", "net_liq",
                                   "floor", "hang_k", "hang_n")}
            for r in sorted(capped, key=lambda r: -r["cap"])[:top]]
        top_gate = sorted(both, key=lambda r: -r["gate"])[:top]
        res["top_gate_rows"] = [
            {k: r.get(k) for k in ("run_id", "recF", "gate", "tail",
                                   "net_profit", "net_liq", "floor",
                                   "hang_k", "hang_n", "n_sub")}
            for r in top_gate]
    return res


def render(res_all: list, top: int) -> str:
    L = []
    A = L.append
    A("T-072: ПЕРЕРАНЖИРУЕТ ЛИ ЦЕЛЕВАЯ ФУНКЦИЯ ПРИЁМКИ УЖЕ ПОСЧИТАННЫЕ "
      "КАМПАНИИ")
    A("=" * 78)
    A("recF = net_profit / equity_max_drawdown  - что кампания оптимизирует "
      "сейчас")
    A("gate = net_profit_liquidation / пол      - величина ворот приёмки")
    A("tail = n_sub x медиана(под-период) / пол - та же величина квантильным "
      "оценивателем")
    A("пол  = (|мин. плавающей счёта| + 0.5 x пик маржи) x 1.25, правило "
      "so50 (Т38)")
    A("")
    A("Читать так: recF -> gate меряет «НЕ ТА ВЕЛИЧИНА», gate -> tail меряет")
    A("«НЕ ТОТ ОЦЕНИВАТЕЛЬ». Ро Спирмена 1.00 значило бы, что менять было "
      "нечего.")
    A("")
    for res in res_all:
        A("-" * 78)
        A(f"КАМПАНИЯ {res['catalog']}")
        per = res.get("period") or ["?", "?"]
        dep = res.get("deposits") or []
        A(f"  окно {per[0]}..{per[1]}, депозит "
          + (", ".join(f"{d:.0f}" for d in dep) if dep else "?")
          + (f"; ИСПЫТАНИЙ НА ДРУГИХ ОКНАХ ОТБРОШЕНО {res['n_other_period']}"
             if res.get("n_other_period") else ""))
        A(f"  испытаний с числами: {res['n_scored']}, из них с полом: "
          f"{res['n_with_floor']}, нечитаемых карточек: "
          f"{res.get('n_unreadable', 0)}"
          + (" (" + ", ".join(res["unreadable_examples"]) + ")"
             if res.get("unreadable_examples") else ""))
        if res["floor_errors"]:
            for k, v in sorted(res["floor_errors"].items(), key=lambda kv: -kv[1]):
                A(f"    без пола ({v}): {k}")
        if res["curve_modes"]:
            A("    сетки сторон: " + ", ".join(
                f"{k} {v}" for k, v in sorted(res["curve_modes"].items())))
        A("")
        for label, key in (("recF против gate", "recF_vs_gate"),
                           ("recF против tail", "recF_vs_tail"),
                           ("gate против tail", "gate_vs_tail"),
                           (f"recF против gate, ТОЛЬКО С ВИСЯКОМ "
                            f"({res['n_hung']})", "recF_vs_gate_hung"),
                           (f"recF против gate, БЕЗ ВИСЯКА "
                            f"({res['n_clean']})", "recF_vs_gate_clean")):
            c = res[key]
            if c.get("error"):
                A(f"  {label}: {c['error']} (n={c['n']})")
                continue
            A(f"  {label}: n={c['n']}, ро Спирмена {_fmt(c['spearman'], 3)}, "
              f"тау {_fmt(c['kendall_tau_b'], 3)}")
            A(f"      верхушка {c['top']}: общих {c['top_overlap']} из "
              f"{c['top']}; чемпион левой метрики стоит "
              f"{c['champion_a_rank_in_b']}-м по правой, чемпион правой - "
              f"{c['champion_b_rank_in_a']}-м по левой")
        A("")
        if res.get("top_recF_rows"):
            A(f"  ВЕРХУШКА {top} ПО ДЕЙСТВУЮЩЕЙ МЕТРИКЕ (recF), и что она "
              "стоит по воротам:")
            A(f"    {'run_id':<10}{'recF':>8}{'gate':>9}{'tail':>9}"
              f"{'net $':>10}{'net_liq $':>11}{'пол $':>10}{'висяк':>8}")
            for r in res["top_recF_rows"]:
                hang = (f"{r['hang_k']}/{r['hang_n']}"
                        if r.get("hang_n") else "-")
                A(f"    {str(r['run_id']):<10}{_fmt(r['recF'], 2):>8}"
                  f"{_fmt(r.get('gate'), 3):>9}{_fmt(r.get('tail'), 3):>9}"
                  f"{_fmt(r.get('net_profit'), 0):>10}"
                  f"{_fmt(r.get('net_liq'), 0):>11}"
                  f"{_fmt(r.get('floor'), 0):>10}{hang:>8}")
            A(f"    из них с ОТРИЦАТЕЛЬНЫМ ликвидационным доходом: "
              f"{res.get('top_recF_negative_net_liq')} из {top}")
            A("")
        if res.get("top_gate_rows"):
            A(f"  ВЕРХУШКА {top} ПО ВОРОТАМ (gate):")
            A(f"    {'run_id':<10}{'recF':>8}{'gate':>9}{'tail':>9}"
              f"{'net $':>10}{'net_liq $':>11}{'пол $':>10}{'висяк':>8}")
            for r in res["top_gate_rows"]:
                hang = (f"{r['hang_k']}/{r['hang_n']}"
                        if r.get("hang_n") else "-")
                A(f"    {str(r['run_id']):<10}{_fmt(r['recF'], 2):>8}"
                  f"{_fmt(r.get('gate'), 3):>9}{_fmt(r.get('tail'), 3):>9}"
                  f"{_fmt(r.get('net_profit'), 0):>10}"
                  f"{_fmt(r.get('net_liq'), 0):>11}"
                  f"{_fmt(r.get('floor'), 0):>10}{hang:>8}")
            A("")
        band = res.get("band_gate") or {}
        if band.get("rows"):
            A(f"  ПОЛОСА РАЗЛИЧИМОСТИ при {band.get('n_sub', '?')}"
              f" под-периодах (непараметрический интервал медианы):")
            A(f"    лидер {band['leader']}: gate в полосе "
              f"[{_fmt(band['leader_lo'], 3)}, {_fmt(band['leader_hi'], 3)}]")
            A(f"    НЕОТЛИЧИМЫ от лидера: {band['indistinguishable']} из "
              f"{band['n']} верхушки")
            A("    то есть выбор внутри этой группы не опирается на данные - "
              "это шум,")
            A("    а не «слабый, но лучший» кандидат.")
            A("")
        noise = res.get("noise_gate") or {}
        if noise.get("n"):
            A(f"  ТОТ ЖЕ ВОПРОС ПО ВНЕШНЕМУ ШУМОВОМУ ПОЛУ ПЕРЕНОСА "
              f"({NOISE_FLOOR_LO}-{NOISE_FLOOR_HI}, реплики USDCAD):")
            A(f"    лидер {noise['leader']} = {_fmt(noise['leader_value'], 3)}; "
              f"размах верхушки {_fmt(noise['spread_top'], 3)}")
            A(f"    в пределах {NOISE_FLOOR_LO} от лидера: "
              f"{noise['within_lo']} из {noise['n']}; в пределах "
              f"{NOISE_FLOOR_HI}: {noise['within_hi']} из {noise['n']}")
            A("")
    A("-" * 78)
    A("ЧЕСТНЫЙ НОЛЬ, если он случится: ро 1.00 и полное совпадение верхушек "
      "значит,")
    A("что менять целевую функцию было незачем. Это тоже ответ, и приёмка "
      "T-072 его")
    A("прямо допускает.")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="T-072: сравнение ранжировок по recF и по метрике ворот "
                    "приёмки на уже посчитанных кампаниях")
    ap.add_argument("--catalog", nargs="+", default=DEFAULT_CATALOGS)
    ap.add_argument("--all", action="store_true",
                    help="взять ВСЕ каталоги, где посчитано >= --min-scored "
                         "испытаний (список ищется по SQL-индексу)")
    ap.add_argument("--min-scored", type=int, default=40)
    ap.add_argument("--catalog-root", default=os.path.join(ROOT, "run_catalog"))
    ap.add_argument("--top", type=int, default=DEFAULT_TOP)
    ap.add_argument("--limit", type=int, default=0,
                    help="взять не больше N карточек из каталога (мини-прогон)")
    ap.add_argument("--reserve-rule", default="so50",
                    choices=["so50", "margin_full"])
    ap.add_argument("--out-dir",
                    default=os.path.join(ROOT, "run_catalog", "T072_RERANK"))
    ap.add_argument("--summary-dir", default=os.path.join(ROOT, "docs", "reports"))
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()

    catalogs = (discover_catalogs(args.catalog_root, args.min_scored)
                if args.all else list(args.catalog))
    if args.all:
        print(f"[поиск] каталогов с >= {args.min_scored} посчитанными "
              f"испытаниями: {len(catalogs)}", file=sys.stderr, flush=True)

    res_all = []
    prog = Progress(len(catalogs), label="каталог", every_sec=60.0)
    prog.start()
    for name in catalogs:
        d = os.path.join(args.catalog_root, name)
        if not os.path.isdir(d):
            print(f"[пропуск] нет каталога {d}", file=sys.stderr)
            prog.step(note=f"{name}: нет каталога")
            continue
        rows = []
        read_stats: dict = {}
        for i, (run_id, _doc, tr) in enumerate(iter_scored(d, read_stats)):
            if args.limit and i >= args.limit:
                break
            rows.append(trial_row(run_id, tr, args.reserve_rule))
            prog.tick(note=f"{name}: {len(rows)} карточек")
        if not rows:
            prog.step(note=f"{name}: ни одного посчитанного испытания")
            continue
        # Построчная выгрузка - чтобы ЛЮБОЙ следующий разрез (по висяку, по
        # символу, по длине окна) считался за секунду, а не за новый двадцати-
        # минутный проход по гигабайтам карточек. Величины скалярные, файл
        # маленький.
        os.makedirs(args.out_dir, exist_ok=True)
        with open(os.path.join(args.out_dir, f"rows_{name}.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(rows, fh, ensure_ascii=False)
        res_all.append(catalog_report(name, rows, args.top, args.reserve_rule,
                                      read_stats))
        prog.step(note=f"{name}: {len(rows)} испытаний"
                       + (f", НЕЧИТАЕМЫХ {read_stats['unreadable']}"
                          if read_stats.get("unreadable") else ""))
    prog.finish()

    if not res_all:
        print("нечего сравнивать: ни один каталог не дал посчитанных "
              "испытаний", file=sys.stderr)
        return 1

    text = render(res_all, args.top)
    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "report.txt"), "w",
              encoding="utf-8") as fh:
        fh.write(text)
    with open(os.path.join(args.out_dir, "rerank.json"), "w",
              encoding="utf-8") as fh:
        json.dump(res_all, fh, ensure_ascii=False, indent=1)
    # Компактная сводка в git: улика из run_catalog скоропортящаяся.
    #
    # ИМЯ ЗАВИСИТ ОТ ОХВАТА, и это не педантизм. Первая редакция писала одно имя
    # всегда, и прогон по ОДНОМУ каталогу молча затёр сводку по двадцати шести -
    # поймано в тот же час. Та же арифметика, что у capital_floor.pick_widest:
    # более широкая выборка бьёт более свежую, и узкий прогон не имеет права
    # заместить широкий.
    os.makedirs(args.summary_dir, exist_ok=True)
    summary = [{k: v for k, v in r.items()
                if k not in ("top_recF_rows", "top_gate_rows")}
               for r in res_all]
    summary_path = os.path.join(
        args.summary_dir,
        "T072_rerank.json" if args.all else "T072_rerank_partial.json")
    with open(summary_path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)

    print(text)
    print(f"[записано] {os.path.join(args.out_dir, 'report.txt')}")
    print(f"[записано] {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
