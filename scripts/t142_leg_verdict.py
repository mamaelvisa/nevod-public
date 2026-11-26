# -*- coding: utf-8 -*-
"""T-142: verdict table for one real-money leg (EURCAD first), zero runs.

Gathers what the project already measured about the leg and prints one page:
passport, the real-money plank on both broker profiles (capital, %/year, p*,
the hang frequency the income carries), the walk-forward evidence (paired
passport-vs-base folds, carry-over chains), the demo shadows, and a verdict
line with the deployment checklist. Everything comes from files other
instruments wrote; nothing is re-run.

    python -X utf8 scripts/t142_leg_verdict.py EURCAD
    python -X utf8 scripts/t142_leg_verdict.py --self-test
"""
import argparse
import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
PLANKS = {"alfa 1:40": "T215_plank_realmoney.json", "robo 1:500": "T215_plank_robo.json"}
HANG_N = (8, 16, 26)


def plank_rows(symbol: str, root: str = ROOT) -> dict:
    out = {}
    for label, name in PLANKS.items():
        p = os.path.join(root, "docs", "reports", name)
        try:
            legs = json.load(io.open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for leg in legs:
            if isinstance(leg, dict) and leg.get("symbol") == symbol:
                out[label] = leg
    return out


def p_star(leg: dict):
    denom = float(leg.get("floor_curve") or 0) + float(leg.get("margin_peak") or 0) / 2.0
    inc = float(leg.get("income_per_year") or 0)
    if denom <= 0:
        return None, None
    ps = inc / 12.0 / denom
    n = next((k for k in HANG_N if 1.0 / (3.0 * k) < ps), None)
    return ps, n


def carry_rows(symbol: str, root: str = ROOT) -> list:
    p = os.path.join(root, "docs", "reports", "T221_carry_all.txt")
    rows = []
    try:
        for ln in io.open(p, encoding="utf-8"):
            m = re.match(r"^(\S*%s\S*)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(-?\d+)\s+(-?\d+)\s+([+-][0-9.]+)%%" % symbol, ln)
            if m:
                rows.append({"campaign": m.group(1), "legs": int(m.group(3)), "flips": int(m.group(4)),
                             "better": int(m.group(5)), "worse": int(m.group(6)), "winner_changed": int(m.group(7)),
                             "sum_flat": int(m.group(8)), "sum_chain": int(m.group(9)), "delta_pct": float(m.group(10))})
    except OSError:
        pass
    return rows


def passfold_rows(symbol: str, root: str = ROOT, name: str = "T233_passfold_compare.txt") -> list:
    p = os.path.join(root, "docs", "reports", name)
    rows = []
    try:
        for ln in io.open(p, encoding="utf-8"):
            m = re.match(r"^(\S*%s)\s+(\d+)\s+(\d+)\s+(\d+)\s+\|\s+(\d+)\s+(\d+)\s+(\d+)\s+\|\s+(\d+)\s+(\d+)" % symbol, ln)
            if m:
                rows.append({"campaign": m.group(1), "folds": int(m.group(2)), "better": int(m.group(3)),
                             "worse": int(m.group(4)), "hang_lower": int(m.group(5)), "hang_higher": int(m.group(6)),
                             "heavy_base": int(m.group(8)), "heavy_cand": int(m.group(9))})
    except OSError:
        pass
    return rows


def shadows(symbol: str) -> list:
    out = []
    for d in sorted(glob.glob(r"<MT5_LIVE_HOME>\bot_state_*%s*" % symbol.lower())):
        al = os.path.join(d, "alerts.log")
        last = ""
        try:
            with open(al, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - 4000))
                lines = f.read().decode("utf-8", "replace").splitlines()
            last = next((ln for ln in reversed(lines) if "heartbeat" in ln), "")
        except OSError:
            pass
        out.append((os.path.basename(d), last[:120]))
    return out


def render(symbol: str, champion: dict, planks: dict, carry: list, pf: list, pf_chain: list, sh: list) -> str:
    L = ["ВЕРДИКТ ПО НОГЕ %s НА РЕАЛЬНЫЕ ДЕНЬГИ (T-142, прогонов ноль, 07.09.2026)" % symbol, ""]
    L.append("Чемпион: %s из списка %s, паспорт: %s" % (champion.get("run_id"), champion.get("list"),
                                                        "ЕСТЬ (lab-4y)" if champion.get("passported") else "НЕТ"))
    L.append("")
    L.append("Планка реальных денег (одна нога на лотах карточки, окно 2022-06..2026-07):")
    L.append("%-11s %9s %8s %7s %7s %10s %8s %7s %8s %8s" % ("профиль", "капитал", "%/год", "пол", "маржа", "доход/год", "p*/мес", "висяк N", "сделок", "худ.кв"))
    for label, leg in planks.items():
        ps, n = p_star(leg)
        wq = leg.get("worst_quarter") or [None, 0]
        L.append("%-11s %9.0f %8.1f %7.0f %7.0f %10.0f %7s %7s %8d %8.0f" % (
            label, leg.get("capital_so50") or 0, leg.get("income_per_capital_year_pct") or 0, leg.get("floor_curve") or 0,
            leg.get("margin_peak") or 0, leg.get("income_per_year") or 0, ("%.1f%%" % (100 * ps)) if ps else "-",
            ("N=%d" % n) if n else "нет", int(leg.get("trades") or 0), float(wq[1] or 0)))
    L.append("")
    L.append("Walk-forward, паспорт против отбора по доход/пол (парно по фолдам, OOS net):")
    for r in pf:
        L.append("  %-14s фолдов %2d: паспорт лучше %d / хуже %d; висяк дешевле %d / дороже %d; тяжёлых %d -> %d" % (
            r["campaign"], r["folds"], r["better"], r["worse"], r["hang_lower"], r["hang_higher"], r["heavy_base"], r["heavy_cand"]))
    for r in pf_chain:
        L.append("  %-14s на цепях: паспорт лучше %d / хуже %d; тяжёлых %d -> %d" % (
            r["campaign"], r["better"], r["worse"], r["heavy_base"], r["heavy_cand"]))
    L.append("")
    L.append("Перенос корзин между фолдами (цепь против плоского старта):")
    for r in carry:
        L.append("  %-22s ног %2d: знак сменился у %2d, цепь лучше %2d / хуже %2d, победитель сменился в %d фолдах, сумма %6d -> %6d (%+.1f%%)" % (
            r["campaign"], r["legs"], r["flips"], r["better"], r["worse"], r["winner_changed"], r["sum_flat"], r["sum_chain"], r["delta_pct"]))
    L.append("")
    L.append("Тени на демо (OOS-квартал 15.09-15.12, срез 15.10):")
    for name, last in sh:
        L.append("  %-28s %s" % (name, last or "журнала нет"))
    L.append("")
    verdict_ok = bool(champion.get("passported")) and bool(planks) and any(r["better"] >= r["worse"] for r in pf)
    L.append("ВЕРДИКТ: %s" % ("НОГА ГОТОВА К СЛЕДУЮЩЕМУ ШАГУ - реальному счёту после среза теней 15.10"
                              if verdict_ok else "НОГА НЕ ГОТОВА - см. недостающее ниже"))
    L.append("Недостающее, поимённо: (1) реальный OOS - идёт тенями на двух демо с 07.09, первый срез 15.10, квартал до 15.12;")
    L.append("  (2) сверка с настоящим MT5 заблокирована переустановкой тестера (T-243); (3) live-тест nevod-only рычагов (T-245)")
    L.append("  не нужен: в боевой карточке эти поля нули.")
    L.append("Чек-лист деплоя (действия оператора): выбрать брокера по планке (капитал so50 и %/год выше); открыть реальный счёт;")
    L.append("  конфиг = live_family_<брокер>_%s.json, собранный из паспортной карточки %s (тот же конвертер, что у теней);" % (symbol.lower(), champion.get("run_id")))
    L.append("  капитал не ниже so50 планки на лотах карточки, масштаб лота = капитал / so50; денежный тейк и стоп - нули (T-234, T-242);")
    L.append("  бот под NevodLiveWatchdog, терминал под сторожем (T-235); срез 15.10: доход/пол и сделки тени против карточки, парно по неделям.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    leg = {"symbol": "X", "capital_so50": 8582.0, "income_per_capital_year_pct": 41.5, "floor_curve": 4853.0,
           "margin_peak": 4026.0, "income_per_year": 3560.0, "trades": 3132, "worst_quarter": ["2025-Q1", -810.0]}
    ps, n = p_star(leg)
    assert abs(ps - 3560 / 12 / (4853 + 2013)) < 1e-9 and n == 8
    txt = render("X", {"run_id": "abc", "list": "T215", "passported": True}, {"alfa 1:40": leg},
                 [{"campaign": "T40A_X", "legs": 31, "flips": 3, "better": 10, "worse": 21, "winner_changed": 4, "sum_flat": 18467, "sum_chain": 16776, "delta_pct": -9.2}],
                 [{"campaign": "T40A_X", "folds": 10, "better": 10, "worse": 0, "hang_lower": 3, "hang_higher": 0, "heavy_base": 2, "heavy_cand": 0}],
                 [], [("bot_state_x", "heartbeat ticks=1")])
    assert "НОГА ГОТОВА" in txt and "N=8" in txt and "41.5" in txt
    print("самопроверка t142_leg_verdict: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("symbol", nargs="?", default="EURCAD")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    sym = a.symbol.upper()
    from champions import effective
    champion = effective(sym)
    txt = render(sym, champion, plank_rows(sym), carry_rows(sym), passfold_rows(sym),
                 passfold_rows(sym, name="T233_passfold_compare_carry.txt"), shadows(sym))
    out = os.path.join(ROOT, "docs", "reports", "T142_%s_verdict.txt" % sym)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    print("отчёт:", os.path.relpath(out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
