# -*- coding: utf-8 -*-
"""T-530: THE FIGURES OF THE SIX CLOUD REPORTS (dn-01..dn-06), RE-MEASURED LOCALLY AND WRITTEN DOWN IN ONE PLACE.

The cloud agents had no tick data and no run catalog: their numbers come from the committed tables (rounded to two decimals) and from the single cycle list in their clone. Before a
figure reaches the operator, FINDINGS or a task it is recomputed here on what the lab has - the full-precision cached cells of T-509 and the committed T-508 portfolio table - and the
report prints the agent's own figure beside ours, so a difference is read, not assumed.

  1. ERAS     portfolio income, floor and yearly ratio per era (docs/reports/T508_portfolio_duka9.txt); the income of all eras over the largest floor; the GBP trio; the share of ours;
              the diversification factor (sum of own floors over the joint floor).
  2. CAPITAL  per pair and in total: the yearly income on our tape, and the income of all eras, each over the largest of the three era floors (t509_rank_transfer.long_run).
  3. RANK     Spearman rho of the candidates' yearly ratio between each two eras, per pair; how many are above 0.4 (champion and no-op apart).
  4. TAIL     Hill index of cycle lifetime and lot-seconds on the one cycle list that is committed (AUDCAD, our tape), and the concentration of lot-seconds and of profit.
  5. SIGN     the exact binomial tails the reports quote (the cells of one pair are dependent: read them with the count of pairs, not cells).

    python -X utf8 scripts/t530_cloud_check.py --report --write docs/reports/T530_cloud_verification.txt
    python -X utf8 scripts/t530_cloud_check.py --self-test
"""
# table:ok - the report is a re-measurement of other people's figures, not a lever verdict
from __future__ import annotations

import argparse
import gzip
import io
import json
import math
import os
import random
import re
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

PORTFOLIO = os.path.join(ROOT, "docs", "reports", "T508_portfolio_duka9.txt")
CYCLES = os.path.join(ROOT, "docs", "reports", "T414_tape_swap_AUDCAD.json.cycles.gz")
CYCLES_KEY = "наша лента"
LEGS = ("USDJPY", "NZDCHF", "GBPCAD", "EURCAD", "USDCAD", "NZDUSD", "GBPCHF", "AUDCAD", "GBPNZD")
GBP = ("GBPCAD", "GBPCHF", "GBPNZD")
ERAS = ("early", "mid", "ours")


# The proposals of the six reports that were NOT taken into work, with the reason (T-530 accept item 3; docs/FINDINGS.md stood at its hard free-space minimum, so the one-liners live here).
NOT_TAKEN = (
    ("замок-хедж на глубине: встречная позиция фиксирует плавающий убыток, не реализуя его", "dn-03 P1",
     "нужен новый режим ядра, в Setka такого нет, на сохранённых прогонах не оценить (нет времён прихода колен); направление продукта за оператором"),
    ("нормировка глубины и шага на волатильность периода (static_mode: слой ATR мёртв)", "dn-03 P2", "ожидание агента x1.1-1.3; после T-531 и T-532; рука в турнире рычагов, часы локально"),
    ("фильтр медленного режима для новых корзин (12-24 месяца)", "dn-03 P3", "слабая сторона одна и та же в трёх эпохах у 7 пар из 7 (T-508.2): признак направления не виден; предпроверка rank_signal сначала, машинного времени не стоит"),
    ("управление лотом по трейлинг-волатильности", "dn-03 P4, dn-06 E5", "условные по волатильности правила здесь проигрывали (T-426.3, T-335.5); нужен график лотов в ядре"),
    ("трендовая надстройка (TSMOM) как страховка от хвоста", "dn-06 E4", "другой продукт; решение о направлении за оператором; расчёт недорог, когда оно будет"),
    ("PBO и SPA отдельными приборами", "dn-01 E5", "числа уже есть из таблиц T-509 (PBO 0.33 на 54 направлениях, 0.44 между early и mid); отдельный прибор добавил бы форму, не знание"),
    ("пол по 12 стартам на нашей ленте", "dn-01 E3", "поглощена T-531 (скользящие окна, шире и с кризисами)"),
    ("подключить плато и пошаговую проверку к пути выбора живых чемпионов", "dn-01 D7 и E4", "решение владельца конвейера, не эксперимент; схема PIPELINE_MAP.md:121 называет плато обязательным, а champions.py и t215_* его не вызывают"),
    ("проект кампании на всей истории, этап 0", "dn-05", "ждёт слова оператора и бюджета ядер, владелец T-528"),
    ("переоценка maximin вперёд на EURUSD", "dn-01 E6", "уже входит в проверку вперёд T-526 (после закачки EURUSD)"),
)


def portfolio_table(text: str) -> dict:
    """{era: {"years", "legs": {sym: (income, floor, yearly)}, "joint": (income, floor, yearly)}} from the text of a T-508 portfolio report."""
    eras, cur = {}, None
    for ln in text.splitlines():
        m = re.match(r"ЭПОХА (\w+), общее окно .*?\((\d+\.\d+) лет", ln)
        if m:
            cur = m.group(1)
            eras[cur] = {"years": float(m.group(2)), "legs": {}, "joint": None}
            continue
        if cur is None:
            continue
        m = re.match(r"\s+([A-Z]{6})\s+(-?\d+)\s+(\d+)\s+(-?\d+\.\d+)\s+\d+\s+\S+", ln)
        if m:
            eras[cur]["legs"][m.group(1)] = (float(m.group(2)), float(m.group(3)), float(m.group(4)))
        m = re.match(r"\s+ПОРТФЕЛЬ ВСЕХ \d+: доход (-?\d+), пол (\d+), год д/п (-?\d+\.\d+)", ln)
        if m:
            eras[cur]["joint"] = (float(m.group(1)), float(m.group(2)), float(m.group(3)))
    return eras


def era_economics(eras: dict, years: dict | None = None, gbp: tuple = GBP) -> dict:
    """What the three eras say together. years = calendar years per era (default: the report's own, one decimal). Pooled = the income of all eras over all years and over the largest joint
    floor (a LOWER-BOUND reading of capital, T-531); 'without ours' leaves the tuned window out; the GBP trio is judged on the mid era."""
    years = years or {e: eras[e]["years"] for e in eras}
    tot_inc = sum(eras[e]["joint"][0] for e in eras)
    tot_y = sum(years[e] for e in eras)
    fmax = max(eras[e]["joint"][1] for e in eras)
    out = {"years": years, "total_income": tot_inc, "total_years": tot_y, "per_year": tot_inc / tot_y, "largest_floor": fmax, "pooled": tot_inc / tot_y / fmax,
           "pooled_on_early_floor": tot_inc / tot_y / eras["early"]["joint"][1] if "early" in eras else None}
    rest = [e for e in eras if e != "ours"]
    if rest and len(rest) < len(eras):
        out["pooled_without_ours"] = sum(eras[e]["joint"][0] for e in rest) / sum(years[e] for e in rest) / fmax
        out["ours_income_share"] = eras["ours"]["joint"][0] / tot_inc
        out["ours_years_share"] = years["ours"] / tot_y
    out["per_era"] = {e: {"income": eras[e]["joint"][0], "floor": eras[e]["joint"][1], "income_per_year": eras[e]["joint"][0] / years[e],
                          "yearly": eras[e]["joint"][0] / years[e] / eras[e]["joint"][1], "floors_sum": sum(v[1] for v in eras[e]["legs"].values()),
                          "diversification": sum(v[1] for v in eras[e]["legs"].values()) / eras[e]["joint"][1], "legs_positive": sum(1 for v in eras[e]["legs"].values() if v[0] > 0),
                          "legs": len(eras[e]["legs"])} for e in eras}
    if "mid" in eras:
        legs = eras["mid"]["legs"]
        out["mid_gbp"] = sum(v[0] for k, v in legs.items() if k in gbp)
        out["mid_rest"] = sum(v[0] for k, v in legs.items() if k not in gbp)
    return out


def hill(xs, k: int) -> float:
    """Hill estimator of the tail index on the top k order statistics (the (k+1)-th is the threshold); positive values only."""
    s = sorted((x for x in xs if x > 0), reverse=True)
    if len(s) <= k or k < 2:
        raise ValueError("мало положительных значений для k=%d" % k)
    ref = s[k]
    return k / sum(math.log(x / ref) for x in s[:k])


def cycle_tail(cycles: list, ks: tuple = (50, 100, 200), boots: int = 300, seed: int = 7) -> dict:
    """The tail of the one cycle list: Hill index of lifetime_hours and lot_seconds at several k, a bootstrap 90% interval at k=100 (cycles are not independent: the width of the
    ESTIMATOR only), the share of lot-seconds held by the top 1% of cycles and the share of profit given by the top 1% by profit."""
    life = [c["lifetime_hours"] for c in cycles]
    ls = [c["lot_seconds"] for c in cycles]
    pr = [c["profit"] for c in cycles]
    n1 = max(1, len(cycles) // 100)
    top_ls = sorted(ls, reverse=True)[:n1]
    top_pr = sorted(pr, reverse=True)[:n1]
    out = {"n": len(cycles), "life_hill": {k: hill(life, k) for k in ks}, "ls_hill": {k: hill(ls, k) for k in ks}, "top1_n": n1,
           "top1_lot_seconds_share": sum(top_ls) / sum(ls), "top1_profit_share": sum(top_pr) / sum(pr), "negative_cycles": sum(1 for p in pr if p < 0), "worst": min(pr)}
    srt = sorted(life)
    out["life_quantiles"] = {q: srt[min(len(srt) - 1, int(q * len(srt)))] for q in (0.5, 0.9, 0.99)}
    out["life_max"] = srt[-1]
    rng = random.Random(seed)
    for key, xs in (("life", life), ("ls", ls)):
        est = sorted(hill([rng.choice(xs) for _ in xs], 100) for _ in range(boots))
        out[key + "_boot90"] = (est[int(0.05 * boots)], est[int(0.95 * boots) - 1])
    return out


def sign_tail(n: int, k: int, p: float = 0.5) -> float:
    """P(X >= k) for X ~ Binomial(n, p), exact (one-sided)."""
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def rank_rows(tabs: dict) -> dict:
    """{pair of eras: [rho per leg]} - Spearman rho of the yearly ratio of the candidates (champion and no-op apart) between two eras, per leg."""
    import rank_signal as RS
    pairs = (("early", "mid"), ("early", "ours"), ("mid", "ours"))
    out = {p: [] for p in pairs}
    for leg, tab in tabs.items():
        names = [nm for nm in tab if nm not in ("champion", "noop") and all(e in tab[nm] for e in ERAS)]
        for a, b in pairs:
            out[(a, b)].append(RS.spearman([tab[nm][a]["yearly"] for nm in names], [tab[nm][b]["yearly"] for nm in names]))
    return out


def report() -> str:
    import t509_rank_transfer as T509
    L = ["T-530 ЧИСЛА ШЕСТИ ОБЛАЧНЫХ ОТЧЁТОВ, ПЕРЕСЧИТАННЫЕ ЛОКАЛЬНО (scripts/t530_cloud_check.py --report, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: кэши метрик T-509 с полной точностью (logs/t509/metrics_*.json), таблица docs/reports/T508_portfolio_duka9.txt, список циклов docs/reports/T414_tape_swap_AUDCAD.json.cycles.gz; "
         "рядом с каждым числом - число агента (облачные отчёты docs/reports/cloud_dn-0N-*.md), расхождение читается, не предполагается.", ""]
    with io.open(PORTFOLIO, encoding="utf-8") as f:
        eras = portfolio_table(f.read())
    years = {e: T509.era_years(e) for e in ERAS}
    ec = era_economics(eras, years)
    L.append("1. ЭПОХИ ПОРТФЕЛЯ ДЕВЯТИ НОГ (чемпионы, один счёт, чистый старт; early и mid - Dukascopy, ours - лента Робо)")
    for e in ERAS:
        r = ec["per_era"][e]
        L.append("   %-5s %.2f лет: доход %+.0f (%+.0f в год), пол %.0f, годовое отношение %+.3f; сумма собственных полов %.0f, во столько раз больше общего пола: x%.2f; ног в плюсе %d из %d" % (
            e, years[e], r["income"], r["income_per_year"], r["floor"], r["yearly"], r["floors_sum"], r["diversification"], r["legs_positive"], r["legs"]))
    L.append("   доход всех эпох %+.0f за %.2f лет = %+.0f в год; на наибольший пол %.0f это %.3f в год (агенты: 0.061), на пол early %.3f, без ours %.3f (агенты: 0.029); ours несёт %.0f%% дохода за %.0f%% лет" % (
        ec["total_income"], ec["total_years"], ec["per_year"], ec["largest_floor"], ec["pooled"], ec["pooled_on_early_floor"], ec["pooled_without_ours"], 100 * ec["ours_income_share"], 100 * ec["ours_years_share"]))
    L.append("   mid: три GBP-ноги %+.0f, остальные шесть %+.0f (агенты: -184121 и +102909)" % (ec["mid_gbp"], ec["mid_rest"]))
    L.append("")
    tabs = {leg: T509.metrics(leg, log=lambda *a, **k: None) for leg in LEGS}
    L.append("2. КАПИТАЛ ВСЕХ ЭПОХ (кандидаты без чемпиона; доход ours в год на наибольший из трёх полов / доход всех эпох в год на тот же пол)")
    tot = {"n": 0, "stress": [0, 0], "pooled": [0, 0, 0]}
    for leg in LEGS:
        lr = T509.long_run(tabs[leg], years)
        if not lr:
            L.append("   %-7s нет кандидатов с тремя эпохами" % leg)
            continue
        L.append("   %-7s кандидатов %2d: стресс лучший %.3f, медиана %+.3f, чемпион %+.3f | всех эпох лучший %+.3f, медиана %+.3f, чемпион %+.3f" % (
            leg, lr["n"], lr["stress"]["best"], lr["stress"]["median"], lr["stress"]["champion"], lr["pooled"]["best"], lr["pooled"]["median"], lr["pooled"]["champion"]))
        tot["n"] += lr["n"]
        tot["stress"][0] += lr["stress"]["at"][0.5]
        tot["pooled"][0] += lr["pooled"]["at"][0.2]
        tot["pooled"][1] += lr["pooled"]["at"][0.5]
    L.append("   ИТОГО кандидатов %d: стресс не ниже 0.5 у %d (агенты dn-01: 0), всех эпох не ниже 0.2 у %d и не ниже 0.5 у %d" % (tot["n"], tot["stress"][0], tot["pooled"][0], tot["pooled"][1]))
    L.append("")
    rows = rank_rows(tabs)
    L.append("3. ПЕРЕНОС РАНГА ПО ПАРАМ (Spearman годового отношения между эпохами; агенты dn-05: двугорбый, 11 из 27 выше 0.4)")
    L.append("   %-7s %7s %7s %7s" % ("нога", "e-m", "e-o", "m-o"))
    for i, leg in enumerate(LEGS):
        L.append("   %-7s %+7.2f %+7.2f %+7.2f" % (leg, rows[("early", "mid")][i], rows[("early", "ours")][i], rows[("mid", "ours")][i]))
    allr = [r for v in rows.values() for r in v]
    L.append("   выше 0.4: %d из %d; ниже нуля: %d; между: %d; медианы по парам эпох: %s" % (
        sum(r > 0.4 for r in allr), len(allr), sum(r < 0 for r in allr), sum(0 <= r <= 0.4 for r in allr),
        ", ".join("%s-%s %+.2f" % (a[:1], b[:1], statistics.median(v)) for (a, b), v in rows.items())))
    L.append("")
    L.append("4. ХВОСТ ЦИКЛОВ (AUDCAD, наша лента: единственный список циклов в репозитории; циклы закрыты по TP, висящие на конец окна не в списке)")
    if os.path.exists(CYCLES):
        with gzip.open(CYCLES, "rt", encoding="utf-8") as f:
            cy = json.load(f)[CYCLES_KEY]
        t = cycle_tail(cy)
        L.append("   циклов %d; жизнь: медиана %.1f ч, q90 %.1f ч, q99 %.1f ч, максимум %.0f ч; в минусе %d, худший %.2f" % (
            t["n"], t["life_quantiles"][0.5], t["life_quantiles"][0.9], t["life_quantiles"][0.99], t["life_max"], t["negative_cycles"], t["worst"]))
        L.append("   индекс Хилла жизни: %s (агенты dn-06: 1.86 / 1.89 / 1.87); интервал 90%% бутстрепа при k=100: %.2f..%.2f" % (
            " / ".join("%.2f" % t["life_hill"][k] for k in sorted(t["life_hill"])), t["life_boot90"][0], t["life_boot90"][1]))
        L.append("   индекс Хилла лот-секунд: %s (агенты: 1.0 / 0.9 / 0.76); интервал 90%% при k=100: %.2f..%.2f; верхний 1%% циклов (%d) держит %.1f%% лот-секунд (агенты: 74.1%%) и даёт %.1f%% прибыли (агенты: 27.0%%)" % (
            " / ".join("%.2f" % t["ls_hill"][k] for k in sorted(t["ls_hill"])), t["ls_boot90"][0], t["ls_boot90"][1], t["top1_n"], 100 * t["top1_lot_seconds_share"], 100 * t["top1_profit_share"]))
    else:
        L.append("   файл списка циклов не найден: %s" % CYCLES)
    L.append("")
    L.append("5. СЧЁТ ПО ЗНАКУ (точный биномиальный хвост, односторонний; ячейки одной пары зависимы, поэтому ниже и счёт по девяти парам)")
    L.append("   21 из 27: p %.4f (T-526.3; агенты dn-06: 0.003 при независимых ячейках) | 13 из 19: p %.3f, двусторонний %.3f (агенты dn-01: 0.17) | 11 из 14: p %.3f, двусторонний %.3f (агенты: 0.057)" % (
        sign_tail(27, 21), sign_tail(19, 13), 2 * sign_tail(19, 13), sign_tail(14, 11), 2 * sign_tail(14, 11)))
    L.append("   по девяти парам: не менее 8 из 9: p %.3f, не менее 7 из 9: p %.3f (столько нужно, чтобы счёт по независимым парам дал p ниже 0.05 и 0.10)" % (sign_tail(9, 8), sign_tail(9, 7)))
    L.append("")
    L.append("6. ПРЕДЛОЖЕНИЯ АГЕНТОВ, НЕ ВЗЯТЫЕ В РАБОТУ (с причиной; взяты три: T-531, T-532, T-533)")
    for what, src, why in NOT_TAKEN:
        L.append("   - %s [%s]: %s" % (what, src, why))
    L.append("")
    L.append("ЧИТАТЬ ТАК: числа агентов воспроизведены, где рядом нет оговорки; расхождения в сотых - округление их таблиц. ДОЛГ T-531: полы эпох - нижняя граница капитала (окна обходят 2008-2010 и "
             "2014-12-01..2015-01-20, день отмены потолка SNB). ДОЛГ T-532: своп 2008-2021 по нынешней спецификации (T-470.2).")
    return "\n".join(L) + "\n"


def self_test() -> int:
    # portfolio_table + era_economics on a synthetic report: two legs per era, one of them a GBP leg in mid
    txt = "\n".join([
        "ЭПОХА early, общее окно 2010-05-20..2014-12-01 (4.0 лет, чистый старт)",
        "  USDJPY   400   100   1.00   10   x", "  GBPCAD   -100   300   -0.08   12   x", "  ПОРТФЕЛЬ ВСЕХ 2: доход 300, пол 300, год д/п 0.25",
        "ЭПОХА mid, общее окно 2015-01-20..2022-05-01 (8.0 лет, чистый старт)",
        "  USDJPY   -80   200   -0.05   10   x", "  GBPCAD   -400   500   -0.10   12   x", "  ПОРТФЕЛЬ ВСЕХ 2: доход -480, пол 600, год д/п -0.10",
        "ЭПОХА ours, общее окно 2022-06-01..2026-07-15 (4.0 лет, чистый старт)",
        "  USDJPY   800   50   4.00   10   x", "  GBPCAD   400   60   1.67   12   x", "  ПОРТФЕЛЬ ВСЕХ 2: доход 1200, пол 80, год д/п 3.75"])
    eras = portfolio_table(txt)
    assert set(eras) == set(ERAS) and eras["mid"]["legs"]["GBPCAD"] == (-400.0, 500.0, -0.10) and eras["ours"]["joint"] == (1200.0, 80.0, 3.75), eras
    ec = era_economics(eras)
    assert ec["total_income"] == 1020.0 and ec["total_years"] == 16.0 and abs(ec["pooled"] - 1020.0 / 16 / 600) < 1e-12, ec            # 63.75 a year on the largest floor 600
    assert abs(ec["pooled_without_ours"] - (-180.0 / 12 / 600)) < 1e-12 and abs(ec["ours_income_share"] - 1200.0 / 1020) < 1e-12 and abs(ec["ours_years_share"] - 0.25) < 1e-12, ec
    assert ec["mid_gbp"] == -400.0 and ec["mid_rest"] == -80.0 and ec["per_era"]["mid"]["legs_positive"] == 0 and abs(ec["per_era"]["early"]["diversification"] - 400.0 / 300) < 1e-12, ec
    # hill: a deterministic Pareto sample with alpha 2 (inverse CDF on a uniform grid) is read back within 10%
    n = 4000
    sample = [(1.0 - (i + 0.5) / n) ** (-1.0 / 2.0) for i in range(n)]
    assert abs(hill(sample, 200) - 2.0) < 0.2, hill(sample, 200)
    assert abs(hill([8.0, 4.0, 2.0, 1.0, -5.0], 3) - 3.0 / math.log(64.0)) < 1e-12                  # exact: the 4th largest is the threshold, a negative value is not a candidate
    try:
        hill([1.0, 2.0, 3.0], 5)
        raise AssertionError("a sample shorter than k must be refused")
    except ValueError:
        pass
    # cycle_tail: lifetimes and lot-seconds from the same Pareto grid, profit positive on all but one; the top 1% share is the exact sum of the top values
    cyc = [{"lifetime_hours": x, "lot_seconds": 3.0 * x, "profit": (1.0 if i else -2.0)} for i, x in enumerate(sample)]
    t = cycle_tail(cyc, ks=(100,), boots=20, seed=1)
    top = sorted((3.0 * x for x in sample), reverse=True)[:40]
    assert t["n"] == n and t["top1_n"] == 40 and abs(t["top1_lot_seconds_share"] - sum(top) / sum(3.0 * x for x in sample)) < 1e-12 and t["negative_cycles"] == 1 and t["worst"] == -2.0, t
    assert abs(t["life_hill"][100] - t["ls_hill"][100]) < 1e-9 and t["life_boot90"][0] <= t["life_boot90"][1], t                         # a constant factor does not move the index
    # exact binomial tails: P(X >= 8 of 9) = 10 / 512; the whole range is one; an impossible count is zero
    assert abs(sign_tail(9, 8) - 10.0 / 512) < 1e-15 and abs(sign_tail(5, 0) - 1.0) < 1e-12 and sign_tail(5, 6) == 0.0
    assert abs(sign_tail(27, 21) - 0.0030) < 1e-4, sign_tail(27, 21)
    assert NOT_TAKEN and all(len(x) == 3 and all(isinstance(s, str) and s for s in x) for x in NOT_TAKEN)           # every refused proposal carries its source and its reason
    print("t530_cloud_check self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default=None, help="file for the report (default: print)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.report:
        text = report()
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("отчёт: %s" % a.write)
        else:
            sys.stdout.write(text)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
