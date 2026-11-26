# -*- coding: utf-8 -*-
"""Capital plank of the passported champions on the REAL-MONEY profile (T-142 x
T-215, operator 06.09.2026: «собери свод планки по семи символам на профиле
real-money»). Zero runs: everything is read from the arms that
scripts/t215_realmoney.py already computed (run_catalog/T215_REALMONEY_<SYM>__p<rid>,
files realmoney.json / control.json / manifest.json - Alfa spreads + 0.3 pip
slippage, leverage 1:40, window 2022-06..2026-07, reference deposit 90 000).

Per symbol, one leg at the card's own lots (0.01-0.02):
  floor        |worst hourly floating| of the leg (long + short minima summed per
               hour - conservative: the two sides' worst hours are assumed to
               coincide), next to the engine's own equity_max_drawdown;
  margin peak  max over hours of long + short margin_close at 1:40;
  capital      canonical scripts/capital_floor.floor_estimate: so50 = (floor +
               margin/2) x 1.25 (PROJECT DEFAULT, operator 11.08) and margin_full
               = (floor + margin) x 1.25 - what deposit survives the worst hour;
  income       net_profit_liquidation over the window, per year from monthly
               sub_periods (both legs each year is the passport's own check);
  tail         worst month and worst calendar quarter of CLOSED profit (the
               engine's sub_periods carry no floating; the floor above is the
               open-basket tail);
  turnover     trades, cycles, longest basket in days, seismo hang depth;
  reference    the lab control arm (tape spread, 1:500) on the same window, so
               the price of real money is visible per symbol (paired reading).

What this plank is NOT (T-142 п.2-4 name it): a walk-forward on the real-money
profile does not exist, so there is no OOS tail per fold, no fold coverage and
no transfer above the floor here - one 4-year arm per symbol, selected on the
same window. The numbers are in-sample by construction.

    python -X utf8 scripts/t215_plank.py            # report
    python -X utf8 scripts/t215_plank.py --self-test
"""
import argparse
import glob
import io
import json
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from capital_floor import floor_estimate, money_ascii  # noqa: E402

CATALOG_GLOB = os.path.join(ROOT, "run_catalog", "T215_REALMONEY_*__p*")
REPORT_TXT = os.path.join(ROOT, "docs", "reports", "T215_plank_realmoney.txt")
REPORT_JSON = os.path.join(ROOT, "docs", "reports", "T215_plank_realmoney.json")
# table:ok - a plank of legs (one arm per symbol), not a lever verdict; the control
# column carries the paired price of real money and every row carries trades.


def _load(path: str):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def combined_curves(payload: dict) -> tuple:
    """(floating_min per hour, margin per hour) with long + short summed."""
    hc = payload.get("hourly_curves") or {}
    lo, sh = hc.get("long") or {}, hc.get("short") or {}
    fl = lo.get("floating_min") or []
    fs = sh.get("floating_min") or []
    ml = lo.get("margin_close") or []
    ms = sh.get("margin_close") or []
    n = max(len(fl), len(fs))
    flo = [(fl[i] if i < len(fl) and fl[i] is not None else 0.0) + (fs[i] if i < len(fs) and fs[i] is not None else 0.0)  # closed:ok extremes only (worst floating, margin peak of one leg): a closed hour repeats its live predecessor, so a min or max over the hours cannot move (T-525)
           for i in range(n)]
    mar = [(ml[i] if i < len(ml) and ml[i] is not None else 0.0) + (ms[i] if i < len(ms) and ms[i] is not None else 0.0)  # closed:ok extremes only (worst floating, margin peak of one leg): a closed hour repeats its live predecessor, so a min or max over the hours cannot move (T-525)
           for i in range(n)]
    return flo, mar


def yearly_and_tail(metrics: dict) -> dict:
    """Per-year closed income, worst month, worst calendar quarter from sub_periods."""
    sp = metrics.get("sub_periods") or []
    by_year = defaultdict(float)
    by_quarter = defaultdict(float)
    worst_month = None
    for r in sp:
        per = r.get("period") or ["?"]
        start = str(per[0])
        y, m = start[:4], int(start[5:7]) if len(start) >= 7 else 1
        v = float(r.get("net_profit_liquidation") if r.get("net_profit_liquidation") is not None else r.get("net_profit") or 0.0)
        by_year[y] += v
        by_quarter["%s-Q%d" % (y, (m - 1) // 3 + 1)] += v
        if worst_month is None or v < worst_month[1]:
            worst_month = (start[:7], v)
    worst_q = min(by_quarter.items(), key=lambda kv: kv[1]) if by_quarter else None
    return {"by_year": dict(sorted(by_year.items())), "worst_month": worst_month, "worst_quarter": worst_q,
            "months": len(sp), "quarters": len(by_quarter)}



HANG_N = (8, 16, 26)


def hang_carry_n(p_star):
    """The most frequent hang (once per N quarters) the leg still carries:
    1/(3N) per month must stay below p*. None when even N=26 is too often."""
    if not p_star:
        return None
    for n in HANG_N:
        if 1.0 / (3.0 * n) < p_star:
            return n
    return None



def leg_row(symbol: str, manifest: dict, arm: dict, control: dict | None) -> dict:
    p = arm.get("payload") or arm
    m = p.get("metrics") or {}
    flo, mar = combined_curves(p)
    est50 = floor_estimate(flo, margin=mar, reserve_rule="so50", n_obs=len(flo), obs_kind="часам")
    estf = floor_estimate(flo, margin=mar, reserve_rule="margin_full", n_obs=len(flo), obs_kind="часам")
    tail = yearly_and_tail(m)
    years = max(1e-9, (len(tail["by_year"]) if tail["by_year"] else 1))
    span_days = 0.0
    try:
        from datetime import datetime
        d0 = datetime.fromisoformat(str(p.get("date_from"))[:10])
        d1 = datetime.fromisoformat(str(p.get("date_to"))[:10])
        span_days = (d1 - d0).days
    except Exception:  # noqa: BLE001
        pass
    yrs = span_days / 365.25 if span_days else years
    income = float(m.get("net_profit_liquidation") or 0.0)
    floor_engine = float(m.get("equity_max_drawdown") or 0.0)
    floor_curve = abs(est50.fmin)
    seismo = m.get("seismo") or {}
    row = {
        "symbol": symbol, "run_id": manifest.get("run_id"), "pad_pips": manifest.get("pad_pips"),
        "leverage": (manifest.get("leverage") or {}).get("realmoney"),
        "income": income, "years": round(yrs, 2),
        "income_per_year": income / yrs if yrs else 0.0,
        "floor_engine": floor_engine, "floor_curve": floor_curve,
        "margin_peak": est50.margin_peak,
        "capital_so50": est50.floor, "capital_margin_full": estf.floor,
        "income_per_floor": (income / floor_curve) if floor_curve else None,
        "income_per_floor_quarter": (income / floor_curve / (yrs * 4)) if floor_curve and yrs else None,
        "income_per_capital_year_pct": (100.0 * income / yrs / est50.floor) if est50.floor and yrs else None,
        "trades": int(m.get("trades") or 0), "cycles": int(m.get("cycles") or 0),
        "longest_basket_days": float(m.get("holding_hours_max") or 0.0) / 24.0,
        "hang_depth_max": seismo.get("hang_depth_max"), "max_month_share": seismo.get("max_month_share"),
        "stop_out": bool(((p.get("stop_out") or {}).get("outcome") or {}).get("stopped_out")),
        "by_year": tail["by_year"], "worst_month": tail["worst_month"], "worst_quarter": tail["worst_quarter"],
        "months": tail["months"],
    }
    # T-234 p.4: the ruin frequency the leg's income carries WITH withdrawal,
    # p* = r / L = income/month / (floor + margin/2) - capital cancels, so a
    # reserve above the floor cannot move it (scripts/t234_reserve.py).
    denom = floor_curve + est50.margin_peak / 2.0
    row["p_star_month"] = (income / yrs / 12.0 / denom) if (denom and yrs) else None
    row["hang_carry_n"] = hang_carry_n(row["p_star_month"])
    if control:
        cp = control.get("payload") or control
        cm = cp.get("metrics") or {}
        cflo, cmar = combined_curves(cp)
        cf = abs(min(0.0, min(cflo))) if cflo else 0.0
        ci = float(cm.get("net_profit_liquidation") or 0.0)
        row["control"] = {"income": ci, "floor_curve": cf, "trades": int(cm.get("trades") or 0),
                          "income_per_floor": (ci / cf) if cf else None,
                          "margin_peak": max(cmar) if cmar else 0.0}
    return row


def collect(catalog_glob: str = CATALOG_GLOB) -> list:
    rows = []
    for d in sorted(glob.glob(catalog_glob)):
        man_p, arm_p, ctl_p = (os.path.join(d, n) for n in ("manifest.json", "realmoney.json", "control.json"))
        if not (os.path.exists(man_p) and os.path.exists(arm_p)):
            continue
        man = _load(man_p)
        sym = str(man.get("symbol") or os.path.basename(d).split("_")[2]).upper()
        arm = _load(arm_p)
        ctl = _load(ctl_p) if os.path.exists(ctl_p) else None
        row = leg_row(sym, man, arm, ctl)
        row["catalog"] = os.path.relpath(d, ROOT).replace("\\", "/")
        rows.append(row)
    # ONE ROW PER SYMBOL, CHOSEN BY THE REGISTRY, NOT BY GLOB ORDER (rv-shared-3 H3,
    # dw-05). The old loop kept the LAST catalog in sorted() order - alphabetical by
    # run id, which is neither "the newest" its comment promised nor the current
    # champion. With two catalogs the one of the symbol's effective champion
    # (scripts/champions.py, the registry every driver reads) is taken; when the
    # registry cannot decide, the plank refuses rather than guess.
    by = defaultdict(list)
    for r in rows:
        by[r["symbol"]].append(r)
    out = []
    for sym in sorted(by):
        cands = by[sym]
        if len(cands) > 1:
            rid = _champion_rid(sym)
            hit = [r for r in cands if rid and r["catalog"].endswith("__p" + rid)]
            if len(hit) != 1:
                raise SystemExit("[t215_plank] %s: %d catalogs (%s), the champion registry names %s - "
                                 "refusing to pick one by glob order"
                                 % (sym, len(cands), ", ".join(r["catalog"] for r in cands),
                                    "run %s" % rid if rid else "no champion"))
            cands = hit
        out.append(cands[0])
    return out


def _champion_rid(symbol: str) -> str:
    """run_id8 of the symbol's effective champion, '' when the registry has none."""
    try:
        from champions import effective
        return str(effective(symbol).get("run_id") or "")
    except (ImportError, SystemExit):                          # a banned symbol refuses with SystemExit
        return ""


def _f(x, w=8, d=0):
    if x is None:
        return " " * (w - 1) + "-"
    return ("%" + str(w) + "." + str(d) + "f") % x


def render(rows: list, passport: dict | None = None) -> str:
    L = []
    L.append("ПЛАНКА КАПИТАЛА НА ПРОФИЛЕ «РЕАЛЬНЫЕ ДЕНЬГИ» (T-142 x T-215, свод 06.09.2026, прогонов ноль)")
    L.append("одна нога = карточка на своих лотах (0.01-0.02); окно 2022-06..2026-07; спред Альфы + 0.3 пипса; плечо 1:40")
    L.append("капитал ноги по канону capital_floor: so50 = (пол + маржа/2) x 1.25 (дефолт проекта), margin_full = (пол + маржа) x 1.25")
    L.append("")
    L.append("символ    пад   доход 4г  доход/год     пол   маржа  капитал so50  кап. full  дох/пол  дох/пол/кв  %/год so50  сделок  корз.макс.дн  худш.мес   худш.кв        паспорт")
    for r in rows:
        pas = (passport or {}).get(r["symbol"], "")
        wm = r["worst_month"]; wq = r["worst_quarter"]
        L.append("%-7s %5.1f %10s %10s %7s %7s %13s %10s %8s %11s %11s %7d %13.0f %9s %9s  %s" % (
            r["symbol"], r["pad_pips"] or 0.0, money_ascii(r["income"]), money_ascii(r["income_per_year"]),
            money_ascii(r["floor_curve"]), money_ascii(r["margin_peak"]), money_ascii(r["capital_so50"]),
            money_ascii(r["capital_margin_full"]), _f(r["income_per_floor"], 8, 2), _f(r["income_per_floor_quarter"], 11, 3),
            _f(r["income_per_capital_year_pct"], 11, 1), r["trades"], r["longest_basket_days"],
            money_ascii(wm[1]) if wm else "-", money_ascii(wq[1]) if wq else "-", pas))
    L.append("")
    L.append("ВИСЯК, КОТОРЫЙ НЕСЁТ НОГА (T-234 п.4): p* = доход/мес / (пол + маржа/2) - частота разорения, которую")
    L.append("доход ещё несёт при отводе прибыли; резерв сверх пола её НЕ двигает (капитал сокращается). Висяк раз в")
    L.append("N кварталов = 1/(3N) в месяц: 8 -> 4.2%, 16 -> 2.1%, 26 -> 1.3%.")
    L.append("символ    p*/мес   несёт висяк раз в N кварталов")
    for r in rows:
        ps = r.get("p_star_month")
        n = r.get("hang_carry_n")
        L.append("%-7s %7s   %s" % (r["symbol"], ("%.1f%%" % (100.0 * ps)) if ps else "-",
                                     ("N = %d" % n) if n else "НЕТ - не несёт и раз в 26 кварталов"))
    L.append("")
    L.append("ЦЕНА РЕАЛЬНЫХ ДЕНЕГ (та же карточка, лабораторный контроль: спред ленты, плечо 1:500) - парное чтение по символу:")
    L.append("символ    доход ctrl -> real   d %    пол ctrl -> real   d %    сделок ctrl -> real   d %")
    for r in rows:
        c = r.get("control")
        if not c:
            continue
        di = 100.0 * (r["income"] - c["income"]) / c["income"] if c["income"] else 0.0
        df = 100.0 * (r["floor_curve"] - c["floor_curve"]) / c["floor_curve"] if c["floor_curve"] else 0.0
        dt = 100.0 * (r["trades"] - c["trades"]) / c["trades"] if c["trades"] else 0.0
        L.append("%-7s %9s -> %-9s %6.1f  %8s -> %-8s %6.1f  %7d -> %-7d %6.1f" % (
            r["symbol"], money_ascii(c["income"]), money_ascii(r["income"]), di, money_ascii(c["floor_curve"]),
            money_ascii(r["floor_curve"]), df, c["trades"], r["trades"], dt))
    L.append("")
    L.append("ДОХОД ПО ГОДАМ (закрытый, рука real-money) - обе ноги каждый год есть паспортный критерий both_legs:")
    years = sorted({y for r in rows for y in r["by_year"]})
    L.append("символ   " + "".join("%9s" % y for y in years))
    for r in rows:
        L.append("%-8s " % r["symbol"] + "".join("%9s" % (money_ascii(r["by_year"].get(y, 0.0)) if y in r["by_year"] else "-") for y in years))
    L.append("")
    L.append("ЧИТАТЬ ТАК. Пол - модуль худшего часа плавающей обеих сторон вместе (консервативно: худшие")
    L.append("часы сторон считаются совпавшими); капитал so50 отвечает на вопрос «какой депозит переживает")
    L.append("худший увиденный час» на уровне стоп-аута 50%; %/год so50 - доход в год к этому капиталу, и это")
    L.append("ВНУТРИВЫБОРОЧНОЕ число: карточки отобраны на этом же окне. Худший месяц/квартал - по закрытой")
    L.append("прибыли (плавающая в них не входит, её несёт пол). Хвост по фолдам, охват walk-forward и перенос")
    L.append("выше пола (T-142 п.2-4) в этой планке ОТСУТСТВУЮТ: на профиле real-money walk-forward не считан.")
    L.append("Масштаб: лоты карточки 0.01-0.02; ногу на N x лот масштабируют все три столбца денег линейно,")
    L.append("пока размер лота не упирается в шаг 0.01 (лестница множится, а не шаг).")
    return "\n".join(L) + "\n"


def passport_words(rows: list, report: str = None) -> dict:
    """«выжил» / «НЕТ: причина» from the profile's own report summary, if present."""
    out = {}
    p = report or os.path.join(ROOT, "docs", "reports", "T215_realmoney.txt")
    if not os.path.exists(p):
        return out
    for ln in io.open(p, encoding="utf-8", errors="replace"):
        parts = ln.split()
        if len(parts) >= 10 and parts[0].isupper() and len(parts[0]) == 6 and parts[0] in {r["symbol"] for r in rows}:
            out[parts[0]] = " ".join(parts[9:])[:24]
    return out


def self_test() -> int:
    """Synthetic arm: two hours, known floating/margin, monthly sub_periods."""
    payload = {"date_from": "2022-06-01", "date_to": "2024-06-01",
               "hourly_curves": {"long": {"floating_min": [-100.0, -300.0, 0.0], "margin_close": [40.0, 60.0, 0.0]},
                                 "short": {"floating_min": [-50.0, -100.0, -20.0], "margin_close": [10.0, 40.0, 5.0]}},
               "metrics": {"net_profit_liquidation": 2000.0, "equity_max_drawdown": 380.0, "trades": 120, "cycles": 100,
                           "holding_hours_max": 240.0, "seismo": {"hang_depth_max": 7, "max_month_share": 0.2},
                           "sub_periods": [{"period": ["2022-06-01", "2022-07-01"], "net_profit_liquidation": 100.0},
                                           {"period": ["2022-07-01", "2022-08-01"], "net_profit_liquidation": -30.0},
                                           {"period": ["2023-01-01", "2023-02-01"], "net_profit_liquidation": 400.0}]},
               "stop_out": {"outcome": {"stopped_out": False}}}
    man = {"run_id": "abcd1234", "pad_pips": 1.9, "leverage": {"control": 500, "realmoney": 40}}
    ctl = {"payload": dict(payload, metrics=dict(payload["metrics"], net_profit_liquidation=2500.0, trades=150))}
    r = leg_row("EURUSD", man, {"payload": payload}, ctl)
    assert abs(r["floor_curve"] - 400.0) < 1e-9, r["floor_curve"]          # worst hour: -300 + -100
    assert abs(r["margin_peak"] - 100.0) < 1e-9, r["margin_peak"]          # 60 + 40
    assert abs(r["capital_so50"] - (400 + 50) * 1.25) < 1e-6, r["capital_so50"]
    assert abs(r["capital_margin_full"] - (400 + 100) * 1.25) < 1e-6
    assert r["by_year"] == {"2022": 70.0, "2023": 400.0}
    assert r["worst_month"] == ("2022-07", -30.0) and r["worst_quarter"][0] == "2022-Q3"
    assert abs(r["years"] - 2.0) < 0.01 and abs(r["income_per_year"] - 1000.0) < 5
    assert r["control"]["income"] == 2500.0 and r["control"]["trades"] == 150
    txt = render([r], {"EURUSD": "выжил"})
    assert "EURUSD" in txt and "562" in txt and "выжил" in txt
    print("самопроверка t215_plank: OK")
    return 0


PROFILES = {
    # profile -> (catalog glob, txt report, json report, header line 2, the profile's study report)
    "realmoney": (CATALOG_GLOB, REPORT_TXT, REPORT_JSON,
                  "одна нога = карточка на своих лотах (0.01-0.02); окно 2022-06..2026-07; спред Альфы + 0.3 пипса; плечо 1:40",
                  os.path.join(ROOT, "docs", "reports", "T215_realmoney.txt")),
    "robo": (os.path.join(ROOT, "run_catalog", "T215_ROBO_*__p*"),
             os.path.join(ROOT, "docs", "reports", "T215_plank_robo.txt"),
             os.path.join(ROOT, "docs", "reports", "T215_plank_robo.json"),
             "одна нога = карточка на своих лотах (0.01-0.02); окно 2022-06..2026-07; лента BrokerRа + 0.3 пипса слиппеджа; плечо 1:500",
             os.path.join(ROOT, "docs", "reports", "T215_robo.txt")),
    # T-476: the robo arms in the money world closest to the live bot (every deal at its own rate)
    "robofast": (os.path.join(ROOT, "run_catalog", "T215_ROBOFAST_*__p*"),
                 os.path.join(ROOT, "docs", "reports", "T215_plank_robofast.txt"),
                 os.path.join(ROOT, "docs", "reports", "T215_plank_robofast.json"),
                 "одна нога = карточка на своих лотах (0.01-0.02); окно 2022-06..2026-07; лента BrokerRа + 0.3 пипса; "
                 "мир fast - каждая сделка по своему курсу (T-465, T-476)",
                 os.path.join(ROOT, "docs", "reports", "T215_robo_fast.txt")),
    "cent": (os.path.join(ROOT, "run_catalog", "T215_CENT_*__p*"),
             os.path.join(ROOT, "docs", "reports", "T215_plank_cent.txt"),
             os.path.join(ROOT, "docs", "reports", "T215_plank_cent.json"),
             "одна нога = карточка на своих лотах (0.01-0.02); окно 2022-06..2026-07; лента BrokerRа + книга ProCent (07.09) + 0.3 пипса; плечо 1:500",
             os.path.join(ROOT, "docs", "reports", "T215_cent.txt")),
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--profile", default="realmoney", choices=sorted(PROFILES),
                    help="realmoney: руки T215_REALMONEY (BrokerA, 1:40); robo: руки T215_ROBO (BrokerR, 1:500)")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    cat_glob, out_txt, out_json, header2, study_report = PROFILES[a.profile]
    rows = collect(cat_glob)
    if not rows:
        print("ОТКАЗ: нет каталогов %s с realmoney.json" % os.path.relpath(cat_glob, ROOT))
        return 2
    txt = render(rows, passport_words(rows, study_report)).replace(
        "одна нога = карточка на своих лотах (0.01-0.02); окно 2022-06..2026-07; спред Альфы + 0.3 пипса; плечо 1:40", header2, 1)
    out = a.out or out_txt
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    io.open(out_json, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))
    print(txt, end="")
    print("отчёт: %s (+ .json)" % os.path.relpath(out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
