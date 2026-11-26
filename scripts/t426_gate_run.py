# -*- coding: utf-8 -*-
"""T-426, ШАГ 3: ПОЛЕЗНЫ ЛИ ВОРОТА ВОЛАТИЛЬНОСТИ ВООБЩЕ.

ПОРЯДОК ВОПРОСОВ ВЫБРАН НАРОЧНО. Шаг 2 посчитал, на каком пороге ворота
означают у каждого символа одно и то же. Но прежде чем калибровать, надо
ответить на вопрос, которого не задавали ни разу за всю историю проекта:
ПОМОГАЮТ ЛИ ОНИ. Поиск по выводам вместе с архивом не даёт ни одной записи
про vol_candle_max_size или vol_stop_trade_timing по существу, а весь
корпус четырёхлетних прогонов посчитан с включённым фильтром. Если ворота
не помогают, калибровка бессмысленна.

РУКИ. База - чемпион как есть (15 пипсов, откат 3600 с), она уже посчитана
сегодня в T-415 на ширину тем же драйвером и тем же окном; брать её оттуда
не экономия, а условие сравнимости. Рука OFF выключает ворота документально
описанным способом: vol_stop_trade_timing = 0 ("ноль - не взводить").
Руки EQVOL и EQMED ставят каждому символу СВОЙ порог из шага 2.

ПОЧЕМУ ПЕРЕПИСЬ МИНУТ ВООБЩЕ ОТВЕЧАЕТ ЗА ЭТИ ВОРОТА. Движок смотрит на
размах ТЕКУЩЕЙ формирующейся свечи; перепись считает размах ЗАВЕРШЁННОЙ
минуты. Это один и тот же набор минут: если итоговый размах превысил порог,
то в какой-то момент внутри минуты он его и пересёк. Разница только в том,
КОГДА внутри минуты сработает запрет, а не сработает ли.

ЗАПУСК:
    python -X utf8 scripts/t426_gate_run.py --self-test
    python -X utf8 scripts/t426_gate_run.py --arms off
    python -X utf8 scripts/t426_gate_run.py --arms off eqvol eqmed
"""
# netprofit:ok - судит по net_profit_liquidation, net_profit не печатает.
# table:ok - таблица ОПИСАТЕЛЬНАЯ по ногам, парный счёт печатается строкой ниже.
# rank:ok - ранжирования нет: ноги не сортируются в отбор.
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

BASE = os.path.join(ROOT, "docs", "reports", "T415_breadth.json")
CAL = os.path.join(ROOT, "docs", "reports", "T426_gate_calibrate.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T426_gate_run.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T426_gate_run.json")
D_FROM, D_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000.0
OURS = os.path.join(ROOT, "tick_cache")

ARMS = ("off", "eqvol", "eqmed")


def patch_for(arm, cal_row):
    """Заплатка конфига для руки. None - рука невозможна на этой ноге.

    Выключение делается через vol_stop_trade_timing = 0, а не через
    огромный порог: первое описано в словаре как "ноль - не взводить",
    второе было бы догадкой про поведение сравнения.
    """
    if arm == "off":
        return {"vol_stop_trade_timing": 0}
    key = {"eqvol": "pips_vol", "eqmed": "pips_eq"}.get(arm)
    if not key or not cal_row:
        return None
    v = cal_row.get(key)
    if not v:
        return None
    # A WHOLE NUMBER OF PIPS (28.09 mini-run: run_one_trial refused 12.2 - the EA's own input is int, and a
    # threshold the live config cannot carry is not an arm). Rounded to the nearest pip, never below one
    return {"vol_candle_max_size": max(1, int(round(float(v))))}


def outcome(off, on):
    """Вердикт по ноге. Пол - первый критерий: ворота продаются как ЗАЩИТА,
    значит нога с выросшим полом опровергает их по существу."""
    if off.get("floor") and on.get("floor") > off["floor"]:
        floor_ok = False
    else:
        floor_ok = True
    better = on.get("ratio", 0) > off.get("ratio", 0)
    if floor_ok and better:
        return "выиграл"
    if not floor_ok and not better:
        return "проиграл"
    return "пополам"


def _selftest() -> int:
    # 1. ВЫКЛЮЧЕНИЕ - ДОКУМЕНТИРОВАННЫМ ПОЛЕМ, а не огромным порогом.
    p = patch_for("off", None)
    assert p == {"vol_stop_trade_timing": 0}, p
    assert "vol_candle_max_size" not in p

    # 2. ПОРОГ БЕРЁТСЯ СВОЙ У КАЖДОГО СИМВОЛА, и две калибровки - разные.
    row = {"pips_vol": 6.9012, "pips_eq": 8.2044}
    assert patch_for("eqvol", row) == {"vol_candle_max_size": 7}
    assert patch_for("eqmed", row) == {"vol_candle_max_size": 8}
    assert patch_for("eqvol", {"pips_vol": 12.2}) == {"vol_candle_max_size": 12}   # the 28.09 refusal
    assert patch_for("eqvol", {"pips_vol": 0.3}) == {"vol_candle_max_size": 1}

    # 3. НЕТ КАЛИБРОВКИ - НЕТ РУКИ. Подставить общий порог значило бы
    #    молча превратить поножную заплатку в ту же самую базу.
    assert patch_for("eqvol", None) is None
    assert patch_for("eqvol", {"pips_vol": 0}) is None
    assert patch_for("неизвестная", row) is None

    # 4. ПОЛ - ПЕРВЫЙ КРИТЕРИЙ: ворота продаются как защита.
    off = {"floor": 1000.0, "ratio": 3.0}
    assert outcome(off, {"floor": 900.0, "ratio": 3.5}) == "выиграл"
    assert outcome(off, {"floor": 1100.0, "ratio": 2.5}) == "проиграл"
    assert outcome(off, {"floor": 1100.0, "ratio": 3.5}) == "пополам"
    assert outcome(off, {"floor": 1000.0, "ratio": 3.5}) == "выиграл"

    print("t426_gate_run: 4 самопроверки пройдено")
    return 0


def one(ch, patch):
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog",
                                               ch["catalog"])),
                       ch["run_id"], ch["symbol"], DEPOSIT, "none",
                       date_from=D_FROM, date_to=D_TO, save=False,
                       require_cache=True, cache_dir=OURS,
                       config_patch=patch)
    inc = float(m.get("net_profit_liquidation") or 0.0)
    fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
    return {"income": inc, "floor": fl, "ratio": inc / fl,
            "trades": m.get("trades"), "cycles": m.get("cycles")}


def render(st, arms):
    import provenance
    L = ["T-426: ПОМОГАЮТ ЛИ ВОРОТА ВОЛАТИЛЬНОСТИ - ВПЕРВЫЕ ИЗМЕРЕНО"]
    L.append(provenance.stamp(
        profile="LAB_MANUAL полный рецепт: своп+комиссия, стоп-аут+обрезка, "
                "0/0 задержка, плечо 1:500",
        units={"ног": len(st), "рук": len(arms), "депозит": int(DEPOSIT)},
        window="%s..%s" % (D_FROM, D_TO),
        source="чемпионы T215; база - рука off из T415_breadth.json, тот же "
               "драйвер и то же окно; пороги - T426_gate_calibrate.json"))
    L.append("")
    L.append("РУКИ: base - 15 пипсов у всех (как сейчас); off - ворота")
    L.append("выключены; eqvol - свой порог, объём пауз портфеля прежний;")
    L.append("eqmed - свой порог по медианной точке.")
    L.append("")
    hdr = "%-8s %10s %9s %8s" % ("символ", "доход base", "пол base", "сдел")
    for a in arms:
        hdr += " %10s %9s %8s" % ("доход " + a, "пол " + a, "сдел")
    L.append(hdr)
    tally = {a: {"выиграл": 0, "проиграл": 0, "пополам": 0} for a in arms}
    for sym in sorted(st):
        r = st[sym]
        b = r.get("base")
        if not b:
            continue
        ln = "%-8s %10.0f %9.0f %8s" % (sym, b["income"], b["floor"],
                                        b["trades"])
        for a in arms:
            x = r.get(a)
            if not x or "error" in x:
                ln += " %10s %9s %8s" % ("-", "-", "-")
                continue
            ln += " %10.0f %9.0f %8s" % (x["income"], x["floor"], x["trades"])
            tally[a][outcome(b, x)] += 1
        L.append(ln)
    L.append("")
    for a in arms:
        t = tally[a]
        n = sum(t.values())
        L.append("ПАРНЫЙ СЧЁТ %-6s выиграл %d, проиграл %d, пополам %d из %d"
                 % (a, t["выиграл"], t["проиграл"], t["пополам"], n))
    L.append("")
    L.append("ЧИТАТЬ ТАК: рука OFF отвечает на вопрос, которого не задавали")
    L.append("ни разу - нужны ли ворота вообще. Если OFF выигрывает, то весь")
    L.append("корпус посчитан с фильтром, который только мешал, и калибровка")
    L.append("порога не нужна. Если проигрывает - ворота защищают, и тогда")
    L.append("осмысленно спорить о пороге.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--arms", nargs="*", default=["off"], choices=list(ARMS))
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--legs", nargs="*", help="a subset of legs (the mini-run before the long one)")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    from t414_cliff_map import champions
    with open(BASE, encoding="utf-8") as f:
        base = json.load(f)
    cal = {}
    if os.path.exists(CAL):
        with open(CAL, encoding="utf-8") as f:
            cal = {r["symbol"]: r for r in (json.load(f).get("rows") or [])}
    st = {}
    if os.path.exists(OUT_JSON):
        with open(OUT_JSON, encoding="utf-8") as f:
            st = json.load(f)
    if a.render:
        print(render(st, a.arms))
        return 0

    chs = champions()
    if a.legs:
        chs = [c for c in chs if c["symbol"] in set(a.legs)]
    print("[ворота] ног в работе: %d, рук: %s" % (len(chs), ", ".join(a.arms)),
          flush=True)
    for i, ch in enumerate(chs, 1):
        sym = ch["symbol"]
        b = (base.get(sym) or {}).get("off")
        if not b or "error" in b:
            print("[ворота] %-8s базы нет, пропуск" % sym, flush=True)
            continue
        st.setdefault(sym, {})["base"] = b
        for arm in a.arms:
            if arm in st[sym]:
                continue
            patch = patch_for(arm, cal.get(sym))
            if patch is None:
                print("[ворота] %-8s %s: калибровки нет, пропуск" % (sym, arm),
                      flush=True)
                continue
            t0 = time.time()
            try:
                st[sym][arm] = one(ch, patch)
            except Exception as e:                           # noqa: BLE001
                print("[ворота] %-8s %s ОТКАЗ %r" % (sym, arm, e), flush=True)
                st[sym][arm] = {"error": repr(e)[:200]}
            else:
                x = st[sym][arm]
                print("[ворота] %2d/%d %-8s %-6s доход %8.0f -> %8.0f, пол "
                      "%8.0f -> %8.0f, сделок %s -> %s (%.0f с)"
                      % (i, len(chs), sym, arm, b["income"], x["income"],
                         b["floor"], x["floor"], b["trades"], x["trades"],
                         time.time() - t0), flush=True)
            with open(OUT_JSON, "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False, indent=1)

    text = render(st, a.arms)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    print()
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
