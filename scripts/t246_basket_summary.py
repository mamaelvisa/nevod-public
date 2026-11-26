# -*- coding: utf-8 -*-
"""T-246: one table per broker profile - deposit requirement and income per leg and
per champion basket, Alfa (1:40) and BrokerR (1:500), zero runs.

Per leg (from the real-money plank JSON): capital so50 = (floor + margin/2) x 1.25,
income per year and per month (closed P&L of the plank window), %/year and %/month
on that capital, p* = income/month / (floor + margin/2), the hang frequency the
income carries. Per basket: the JOINT floor (worst hour of the SUM of the legs'
hourly floating curves, from the realmoney arm cards) instead of the sum of floors;
margins add up (they are always in use). All numbers are IN-SAMPLE (the cards were
selected on the same window); the WF efficiency measured on other symbols is
0.4-0.6, so income is printed twice - as measured and at the 0.5 haircut.

    python -X utf8 scripts/t246_basket_summary.py
    python -X utf8 scripts/t246_basket_summary.py --cents
    python -X utf8 scripts/t246_basket_summary.py --self-test
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
PROFILES = {
    "alfa": {"label": "АЛЬФА-ФОРЕКС, плечо 1:40, спред Альфы + 0.3 пипса", "plank": "T215_plank_realmoney.json",
             "catalogs": "T215_REALMONEY_*__p*"},
    "robo": {"label": "РОБОФОРЕКС ECN, плечо 1:500, лента + 0.3 пипса", "plank": "T215_plank_robo.json",
             "catalogs": "T215_ROBO_*__p*"},
    "cent": {"label": "РОБОФОРЕКС ProCent (реальный центовый), плечо 1:500, книга цента + 0.3 пипса",
             "plank": "T215_plank_cent.json", "catalogs": "T215_CENT_*__p*"},
}
WF_MAP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "reports", "T247_wf_efficiency.json")
BASKETS = [("AUDCAD", "EURUSD"), ("AUDCAD", "EURUSD", "EURCHF"), ("AUDCAD", "EURUSD", "EURCAD", "NZDUSD"),
           ("AUDCAD", "EURUSD", "EURCAD", "NZDUSD", "EURCHF", "USDCAD"),
           ("AUDCAD", "EURUSD", "EURCAD", "NZDUSD", "EURCHF", "USDCAD", "GBPUSD")]
HANG_N = (8, 16, 26)
HAIRCUT = 0.5


def load_plank(profile: str, root: str = ROOT) -> dict:
    p = os.path.join(root, "docs", "reports", PROFILES[profile]["plank"])
    legs = json.load(io.open(p, encoding="utf-8"))
    return {l["symbol"]: l for l in legs if isinstance(l, dict) and l.get("capital_so50")}


def passport_words(profile: str, root: str = ROOT) -> dict:
    """symbol -> passport verdict text from the plank TXT (the JSON has no verdict)."""
    p = os.path.join(root, "docs", "reports", PROFILES[profile]["plank"][:-5] + ".txt")
    out = {}
    try:
        for ln in io.open(p, encoding="utf-8"):
            parts = ln.split()
            if len(parts) > 10 and len(parts[0]) == 6 and parts[0].isupper():
                out.setdefault(parts[0], "выжил" if "выжил" in ln else ("НЕТ" if "НЕТ" in ln else "-"))
    except OSError:
        pass
    return out


def load_curves(profile: str, root: str = ROOT) -> dict:
    from t215_plank import combined_curves
    out = {}
    for p in sorted(glob.glob(os.path.join(root, "run_catalog", PROFILES[profile]["catalogs"], "realmoney.json"))):
        sym = os.path.basename(os.path.dirname(p)).split("_")[2]
        doc = json.load(io.open(p, encoding="utf-8"))
        flo, mar = combined_curves(doc.get("payload") or doc)
        if flo:
            out[sym] = (flo, mar)
    return out


def wf_coefficients(path: str = WF_MAP) -> dict:
    """symbol -> (coefficient, source). Measured WF efficiency (T-247), capped at
    1.0; a symbol whose OOS sum is not positive keeps the default haircut, the
    ratio says nothing there (EURUSD: 0.97 with a -3 844 fold)."""
    out = {}
    try:
        d = json.load(io.open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return out
    for sym, row in d.items():
        if not isinstance(row, dict) or "wf_efficiency_median" not in row:
            continue
        camp = row.get("campaign", "WF")
        if "chain_sum" in row:                      # carry-over chains measured: the honest number
            if float(row["chain_sum"]) > 0:
                out[sym] = (min(1.0, float(row["chain_efficiency_median"])), "%s, цепи" % camp)
            else:
                out[sym] = (HAIRCUT, "%s: OOS-сумма IS-чемпионов на цепях %d <= 0, коэффициент не судится, стоит 0.5"
                            % (camp, int(row["chain_sum"])))
        elif float(row.get("champion_sum") or 0) > 0:
            out[sym] = (min(1.0, float(row["wf_efficiency_median"])), "%s, плоские фолды" % camp)
        else:
            out[sym] = (HAIRCUT, "%s: OOS-сумма <= 0, коэффициент не судится" % camp)
    return out


#: сколько окон считаем и с каким шагом; вторая сетка сдвинута на полмесяца -
#: это и есть двойная проверка, которая забраковала «худший год» (T-259)
BAD_YEAR_Q = 0.10
GRID_STEP_DAYS = 1


def _pct(vals: list, q: float):
    v = sorted(vals)
    if not v:
        return None
    i = max(0, min(len(v) - 1, int(round(q * (len(v) - 1)))))
    return v[i]


def bad_year(symbol: str, catalogs: str, months: int = 12, q: float = BAD_YEAR_Q) -> dict:
    """ПЛОХОЙ ГОД ноги: p10 дохода по ВСЕМ годовым окнам с шагом старта в ОДИН ДЕНЬ.

    Не минимум: минимум - экстремум одной нарезки, он скачет на 99% от сдвига сетки
    на две недели и у двух ног меняет знак (T-259). И не грубая сетка: на 76 окнах
    десятый процентиль сам ещё шумит - у GBPCHF он давал 981 там, где дневная сетка
    из 1 141 окна показывает 195. Дневная сетка стоит секунду на ногу, поэтому берём
    её: вопрос «где ставить границу окна» исчезает вместе с выбором границы."""
    import glob as _g
    from t252_window_shift import load_card
    from t259_daily_grid import build, windows
    _base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "run_catalog", catalogs.replace("*", symbol, 1), "realmoney.json")
    hits = _g.glob(_base) + _g.glob(_base + ".gz")      # T-231: карточка бывает сжатой
    if not hits:
        return {}
    inc = [r["income"] for r in windows(build(load_card(hits[0])), months, GRID_STEP_DAYS)]
    if not inc:
        return {}
    neg = sum(1 for x in inc if x < 0) / len(inc)
    return {"bad": _pct(inc, q), "median": _pct(inc, 0.5), "worst": min(inc),
            "windows": len(inc), "neg_share": neg}


def leg_stats(leg: dict) -> dict:
    floor, margin = float(leg["floor_curve"]), float(leg.get("margin_peak") or 0)
    cap = float(leg["capital_so50"])
    inc = float(leg["income_per_year"])
    denom = floor + margin / 2.0
    ps = inc / 12.0 / denom if denom else 0.0
    n = next((k for k in HANG_N if 1.0 / (3.0 * k) < ps), None)
    return {"capital": cap, "income_year": inc, "income_month": inc / 12.0, "pct_year": 100 * inc / cap if cap else 0,
            "pct_month": 100 * inc / 12.0 / cap if cap else 0, "p_star": ps, "hang_n": n, "floor": floor, "margin": margin,
            "trades": int(leg.get("trades") or 0)}


def basket_stats(names: list, plank: dict, curves: dict) -> dict:
    names = [s for s in names if s in plank and s in curves]
    if len(names) < 2:
        return {}
    n = min(len(curves[s][0]) for s in names)
    joint = [sum(curves[s][0][i] for s in names) for i in range(n)]
    jf = abs(min(0.0, min(joint)))
    sf = sum(abs(min(0.0, min(curves[s][0][:n]))) for s in names)
    mh = sum(max(curves[s][1][:n]) for s in names) / 2.0
    inc = sum(float(plank[s]["income_per_year"]) for s in names)
    cap_sum = sum(float(plank[s]["capital_so50"]) for s in names)
    cap_joint = (jf + mh) * 1.25
    ps = inc / 12.0 / (jf + mh) if (jf + mh) else 0.0
    return {"names": names, "joint_floor": jf, "sum_floor": sf, "capital_sum": cap_sum, "capital_joint": cap_joint,
            "income_year": inc, "income_month": inc / 12.0, "pct_year": 100 * inc / cap_joint if cap_joint else 0,
            "pct_month": 100 * inc / 12.0 / cap_joint if cap_joint else 0, "p_star": ps,
            "hang_n": next((k for k in HANG_N if 1.0 / (3.0 * k) < ps), None)}


def render(profile: str, plank: dict, curves: dict, words: dict, cents: bool, wf: dict = None) -> str:
    k = 100.0 if cents else 1.0
    unit = "центов" if cents else "$"
    wf = wf or {}

    def coef(sym: str) -> float:
        return wf.get(sym, (HAIRCUT, ""))[0]
    L = ["=== %s (%s; внутривыборочно, окно 2022-06..2026-07; доход также при поправке x%.1f по WF)" % (PROFILES[profile]["label"], unit, HAIRCUT), ""]
    L.append("НОГИ ПО ОТДЕЛЬНОСТИ (лоты карточки 0.01-0.02)")
    L.append("%-7s %11s %11s %10s %7s %7s %8s %6s %11s %11s %11s %7s" % (
        "нога", "депозит", "доход/год", "доход/мес", "%/год", "%/мес", "p*/мес", "висяк",
        "доход x0.5", "доход x WF", "плохой год", "паспорт"))
    # rank:ok - порядок строк сводной таблицы, состав от него не меняется
    for s, leg in sorted(plank.items(), key=lambda kv: -kv[1]["income_per_capital_year_pct"]):
        st = leg_stats(leg)
        # каталог берётся ПО ПРОФИЛЮ: у альфы своя лента и своё плечо, поэтому её
        # плохой год нельзя брать с робо-карточки - только со своей (08.09)
        by = bad_year(s, PROFILES[profile]["catalogs"])
        bad_txt = ("%11.0f" % (by["bad"] * k)) if by.get("bad") is not None else "%11s" % "-"
        L.append("%-7s %11.0f %11.0f %10.0f %7.1f %7.2f %7.1f%% %6s %11.0f %6.0f(%.2f) %s %7s" % (
            s, st["capital"] * k, st["income_year"] * k, st["income_month"] * k, st["pct_year"], st["pct_month"],
            100 * st["p_star"], ("N=%d" % st["hang_n"]) if st["hang_n"] else "нет", st["income_year"] * k * HAIRCUT,
            st["income_year"] * k * coef(s), coef(s), bad_txt, words.get(s, "?")))
    L.append("")
    L.append("КОРЗИНЫ ИЗ ЧЕМПИОНОВ (депозит по СОВМЕСТНОМУ полу: худший час суммы кривых, маржи складываются)")
    L.append("%-44s %11s %11s %11s %10s %7s %7s %8s %6s %11s %11s" % ("корзина", "деп.суммой", "деп.совм.", "доход/год", "доход/мес", "%/год", "%/мес", "p*/мес", "висяк", "доход x0.5", "доход x WF"))
    allowed = [s for s in plank if words.get(s, "-") != "НЕТ"]
    rows = [(None, [s for s in names if s in allowed]) for names in BASKETS]
    rows.append(("все ноги без отказа в паспорте", [s for s in allowed if s in curves]))
    seen = set()
    for label, names in rows:
        b = basket_stats(list(names), plank, curves)
        if not b or (label is None and tuple(b["names"]) in seen):
            continue
        seen.add(tuple(b["names"]))
        wf_income = sum(float(plank[x]["income_per_year"]) * coef(x) for x in b["names"])
        L.append("%-44s %11.0f %11.0f %11.0f %10.0f %7.1f %7.2f %7.1f%% %6s %11.0f %11.0f" % (
            (label + " (%d)" % len(b["names"])) if label else "+".join(b["names"]),
            b["capital_sum"] * k, b["capital_joint"] * k, b["income_year"] * k, b["income_month"] * k, b["pct_year"], b["pct_month"],
            100 * b["p_star"], ("N=%d" % b["hang_n"]) if b["hang_n"] else "нет", b["income_year"] * k * HAIRCUT, wf_income * k))
    L.append("")
    return "\n".join(L)


def self_test() -> int:
    leg = {"symbol": "X", "capital_so50": 1000.0, "income_per_year": 600.0, "floor_curve": 700.0, "margin_peak": 200.0, "trades": 10,
           "income_per_capital_year_pct": 60.0}
    st = leg_stats(leg)
    assert abs(st["pct_year"] - 60.0) < 1e-9 and abs(st["income_month"] - 50.0) < 1e-9 and st["hang_n"] == 8
    plank = {"A": dict(leg, symbol="A"), "B": dict(leg, symbol="B")}
    curves = {"A": ([-100.0, -700.0, 0.0], [200.0, 200.0, 200.0]), "B": ([-700.0, -100.0, 0.0], [200.0, 200.0, 200.0])}
    b = basket_stats(["A", "B"], plank, curves)
    assert abs(b["joint_floor"] - 800.0) < 1e-9 and abs(b["sum_floor"] - 1400.0) < 1e-9
    assert abs(b["capital_joint"] - (800 + 200) * 1.25) < 1e-9 and abs(b["income_year"] - 1200.0) < 1e-9
    import t246_basket_summary as _self
    _self.bad_year = lambda *a, **k: {"bad": 111.0, "median": 222.0, "worst": 0.0, "windows": 76}
    txt = render("robo", plank, curves, {"A": "выжил", "B": "НЕТ"}, cents=True)
    assert "центов" in txt and "A+B" not in txt          # a refused passport leaves every basket
    txt = render("robo", plank, curves, {"A": "выжил", "B": "выжил"}, cents=True, wf={"A": (0.25, "x")})
    assert "все ноги без отказа в паспорте (2)" in txt
    assert "(0.25)" in txt and "(0.50)" in txt          # measured coefficient on A, default on B
    print("самопроверка t246_basket_summary: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cents", action="store_true", help="печатать в центах (x100), для центового счёта")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    out = ["СВОД ТРЕБОВАНИЙ К ДЕПОЗИТУ И ДОХОДА: НОГИ И КОРЗИНЫ ЧЕМПИОНОВ, АЛЬФА И РОБОФОРЕКС (T-246, 07.09.2026, прогонов ноль)", ""]
    wf = wf_coefficients()
    for profile in ("robo", "alfa", "cent"):
        try:
            plank = load_plank(profile)
        except (OSError, ValueError):
            out.append("=== %s: планки ещё нет (%s)\n" % (PROFILES[profile]["label"], PROFILES[profile]["plank"]))
            continue
        out.append(render(profile, plank, load_curves(profile), passport_words(profile), a.cents, wf))
    if wf:
        out.append("КОЭФФИЦИЕНТ WF ПО НОГАМ (T-247, медиана OOS/IS по фолдам, потолок 1.0; без замера - 0.5):")
        for sym in sorted(wf):
            out.append("  %-7s %.2f  %s" % (sym, wf[sym][0], wf[sym][1]))
        out.append("")
    out.append("ЧИТАТЬ ТАК: депозит = капитал so50 = (пол + маржа/2) x 1.25, ноль стоп-аутов на худшем часе окна; доход - закрытые")
    out.append("сделки окна отбора, ВНУТРИВЫБОРОЧНЫЙ: по walk-forward других символов OOS даёт 0.4-0.6 от IS, поэтому колонка x0.5;")
    out.append("p* - частота разорения, которую доход несёт при отводе прибыли; висяк N - раз в N кварталов; корзина: совместный пол")
    out.append("ПЛОХОЙ ГОД - p10 дохода по ВСЕМ годовым окнам со стартом каждый день (около 1 141 окна на ногу).")
    out.append("Не минимум: сам минимум от сдвига сетки меняется до 99% и у двух ног меняет знак (T-259), p10 держится.")
    out.append("Не грубая сетка: на 76 окнах p10 ещё шумит - у GBPCHF 981 против 195 на дневной.")
    out.append("снят с одной истории (для запаса брать 75-80% от суммы, не 50-60%). Единицы: у профилей robo/alfa - доллары;")
    out.append("у профиля cent - ЕДИНИЦЫ СЧЁТА ProCent, то есть центы (0.01 лота там = 10 единиц валюты, проба 08.09):")
    out.append("реальные доллары = число / 100; ключ --cents печатает robo/alfa в центах (x100), к профилю cent его не применять.")
    out.append("Паспорт: выжил / НЕТ - вердикт паспортной руки планки на этом профиле; '-' - на этом профиле паспортная рука не")
    out.append("гонялась (Robo: только AUDCAD и EURUSD), нога живёт по лабораторному паспорту lab-4y списка чемпионов.")
    txt = "\n".join(out) + "\n"
    path = os.path.join(ROOT, "docs", "reports", "T246_basket_summary%s.txt" % ("_cents" if a.cents else ""))
    io.open(path, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    print("отчёт:", os.path.relpath(path, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
