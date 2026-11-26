# -*- coding: utf-8 -*-
"""T-418, ШАГ 4: ВОРОТА СПРЕДА - НЕ РАДИ ЭКОНОМИИ, А РАДИ НЕВХОДА В ШОК.

ПОЧЕМУ ПЕРВАЯ ФОРМУЛИРОВКА БЫЛА СЛАБОЙ. Измерено (T-418): 5% событий
ордеров несут 53.4% всего счёта за спред, события выше 1 пипса - 7.9% штук
и 66.7% счёта. Соблазн - поставить ворота спреда и "сэкономить". Но честная
арифметика денег остужает: весь счёт EURUSD за четыре года около 633 пипсов,
то есть 60-80 долларов из 4684 - 1.3-1.7% дохода, а хвост половина от этого.
Потолок выигрыша меньше процента, и он ВЕРХНИЙ: ворота не вычёркивают
издержку, они не пускают ордер.

ЧТО ЗДЕСЬ ПРОВЕРЯЕТСЯ НА САМОМ ДЕЛЕ. Десятипипсовый спред на EURUSD - это не
"дорогой тик", это МОМЕНТ ШОКА. И колено, открытое в такой момент, входит в
начало движения, которое потом делает пол. То есть ворота спреда - не
экономия издержек, а ОТКАЗ ВХОДИТЬ В ШОК, и мерить их надо по ПОЛУ.
Экономия издержек при этом останется побочным эффектом, а не целью.

ПОЧЕМУ ОДНА ДОЛЯ, А НЕ ОДИН ПОРОГ - ПОПРАВКА 23.09, СДЕЛАННАЯ ПОСЛЕ
ВОСЬМИ ПОСЧИТАННЫХ НОГ. Первая редакция ставила всем 1.0 пипса: это тот
уровень, выше которого у EURUSD лежат 66.7% счёта при 7.9% событий. Но
средний спред события у EURNZD 2.52 пипса, у GBPNZD 3.64 - для них порог
в один пипс НЕ отсекает хвост, а ВЫКЛЮЧАЕТ ТОРГОВЛЮ. Это ровно та ошибка,
которую тем же утром разобрали на воротах волатильности: один абсолютный
порог означает у разных символов разное.
Поэтому задаётся ДОЛЯ ОТСЕКАЕМЫХ СОБЫТИЙ - те же 7.9%, - а порог в пипсах
считается у каждого символа по его собственному распределению спреда в
минуты ордеров (docs/reports/T418_gate_thresholds.json). Получается от
0.98 пипса у EURGBP до 9.65 у GBPNZD, то есть в десять раз; единый порог
и не мог значить одно и то же.
Развёртка доли не делается: это был бы отбор по шуму.

БАЗА НЕ ПЕРЕСЧИТЫВАЕТСЯ: рука off каждого чемпиона посчитана в T-415 тем же
драйвером и тем же окном.

ЗАПУСК:
    python -X utf8 scripts/t418_spread_gate.py --self-test
    python -X utf8 scripts/t418_spread_gate.py
"""
# netprofit:ok - судит по net_profit_liquidation, net_profit не печатает.
# table:ok - таблица ОПИСАТЕЛЬНАЯ по ногам, парный счёт строкой ниже.
# rank:ok - ранжирования нет: одно значение, ноги не отбираются.
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

BASE = os.path.join(ROOT, "docs", "reports", "T415_breadth.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T418_spread_gate.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T418_spread_gate.json")
D_FROM, D_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000.0
OURS = os.path.join(ROOT, "tick_cache")

#: ДОЛЯ отсекаемых событий, одна на все символы. Не подобрана: это ровно
#: та доля, выше которой у EURUSD лежат 66.7% счёта за спред (измерено
#: 23.09 по тикам, docs/reports/T418_tail.txt).
CAP_SHARE = 0.079
#: Пороги в пипсах, посчитанные под эту долю у КАЖДОГО символа по его
#: собственному распределению спреда в минуты ордеров.
THR = os.path.join(ROOT, "docs", "reports", "T418_gate_thresholds.json")
#: Пауза после превышения. В КОРПУСЕ стоит 60 (перепись T-427: два
#: значения, чаще всего 60), и меняться она здесь не должна: мерим ОДНУ
#: ручку, а не две. Умолчание самого советника - 30, и это отдельная
#: история расхождения, к нынешнему опыту отношения не имеющая.
STOP_TIMING = 60


def load_thresholds(path=None):
    """{символ: порог в пипсах}. Пусто - опыт ставить нельзя."""
    p = path or THR
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    return {k: float(v["threshold_pips"]) for k, v in d.items()
            if isinstance(v, dict) and v.get("threshold_pips")}


def patch(cap, timing=STOP_TIMING):
    """Заплатка конфига. Ворота спреда у чемпионов стоят на 50 пипсах, то
    есть практически выключены; ставим их в поногую измеренную точку.

    ОТКАЗЫВАЕТ НА ПУСТОМ ПОРОГЕ: молчаливая подстановка умолчания дала бы
    руку, неотличимую от базы, и это выглядело бы как результат.
    """
    if not cap or float(cap) <= 0:
        raise ValueError("порога нет - рука была бы неотличима от базы")
    return {"max_spread": float(cap),
            "max_spread_stop_trading_timing": int(timing)}


def outcome(off, on):
    """Вердикт по ноге. ПОЛ - ПЕРВЫЙ КРИТЕРИЙ И ЗДЕСЬ ЭТО НЕ ФОРМАЛЬНОСТЬ:
    ворота проверяются как отказ входить в шок, то есть продаются полом.
    Нога с выросшим полом опровергает гипотезу по существу."""
    floor_ok = not (off.get("floor") and on.get("floor") > off["floor"])
    better = on.get("ratio", 0) > off.get("ratio", 0)
    if floor_ok and better:
        return "выиграл"
    if not floor_ok and not better:
        return "проиграл"
    return "пополам"


def _selftest() -> int:
    import tempfile

    # 1. ЗАПЛАТКА ТРОГАЕТ ИМЕННО ВОРОТА СПРЕДА и ставит переданный порог.
    p = patch(2.5)
    assert p["max_spread"] == 2.5, p
    assert p["max_spread_stop_trading_timing"] == 60, p

    # 1b. ПУСТОЙ ПОРОГ - ОТКАЗ, А НЕ УМОЛЧАНИЕ. Рука с воротами на 50
    #     пипсах неотличима от базы и выглядела бы как результат.
    for bad in (0, None, -1):
        try:
            patch(bad)
            raise AssertionError("пустой порог пропущен: %r" % (bad,))
        except ValueError:
            pass

    # 1c. ПОРОГИ ЧИТАЮТСЯ ПОНОГОВО. Единый порог был ошибкой: средний спред
    #     события у EURNZD 2.52 пипса, и один пипс для неё - не отсечка
    #     хвоста, а выключение торговли.
    with tempfile.TemporaryDirectory() as tmp:
        q = os.path.join(tmp, "t.json")
        with open(q, "w", encoding="utf-8") as f:
            json.dump({"EURUSD": {"threshold_pips": 1.3},
                       "GBPNZD": {"threshold_pips": 9.65},
                       "ПУСТО": {"threshold_pips": 0}}, f)
        t = load_thresholds(q)
        assert t["EURUSD"] == 1.3 and t["GBPNZD"] == 9.65, t
        assert "ПУСТО" not in t, t
    assert load_thresholds(os.path.join(tmp, "нет.json")) == {}

    # 2. ДОЛЯ - ИМЕННО ИЗМЕРЕННАЯ, а не круглая по вкусу.
    assert abs(CAP_SHARE - 0.079) < 1e-12

    # 3. ПАУЗА НЕ МЕНЯЕТСЯ ВМЕСТЕ С ПОРОГОМ: две ручки разом - два опыта.
    assert STOP_TIMING == 60

    # 4. ПОЛ ПЕРВЫМ КРИТЕРИЕМ.
    off = {"floor": 1000.0, "ratio": 3.0}
    assert outcome(off, {"floor": 900.0, "ratio": 3.5}) == "выиграл"
    assert outcome(off, {"floor": 1100.0, "ratio": 2.5}) == "проиграл"
    assert outcome(off, {"floor": 1100.0, "ratio": 3.5}) == "пополам"
    assert outcome(off, {"floor": 900.0, "ratio": 2.5}) == "пополам"
    assert outcome(off, {"floor": 1000.0, "ratio": 3.5}) == "выиграл"

    print("t418_spread_gate: 6 самопроверок пройдено")
    return 0


def one(ch, cap):
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog",
                                               ch["catalog"])),
                       ch["run_id"], ch["symbol"], DEPOSIT, "none",
                       date_from=D_FROM, date_to=D_TO, save=False,
                       require_cache=True, cache_dir=OURS,
                       config_patch=patch(cap))
    inc = float(m.get("net_profit_liquidation") or 0.0)
    fl = abs(m.get("equity_max_drawdown") or 0.0) or 1.0
    return {"income": inc, "floor": fl, "ratio": inc / fl,
            "trades": m.get("trades"), "cycles": m.get("cycles")}


def render(st, skipped=None):
    import provenance
    L = ["T-418: ВОРОТА СПРЕДА КАК ОТКАЗ ВХОДИТЬ В ШОК"]
    L.append(provenance.stamp(
        profile="LAB_MANUAL полный рецепт: своп+комиссия, стоп-аут+обрезка, "
                "0/0 задержка, плечо 1:500",
        units={"ног": len(st), "доля отсекаемых событий": CAP_SHARE,
               "пауза, с": STOP_TIMING, "депозит": int(DEPOSIT)},
        window="%s..%s" % (D_FROM, D_TO),
        source="чемпионы T215; база - рука off из T415_breadth.json"))
    L.append("")
    L.append("ПОРОГ ПОНОГИЙ: одна и та же ДОЛЯ отсекаемых событий у всех.")
    L.append("ГИПОТЕЗА НЕ ПРО ЭКОНОМИЮ. Весь счёт за спред у EURUSD - 1.3-1.7%")
    L.append("дохода, и ворота его не вычёркивают, а не пускают ордер. Проверка")
    L.append("в том, что десятипипсовый спред это МОМЕНТ ШОКА, и колено, туда")
    L.append("вошедшее, делает пол. Судим ПО ПОЛУ.")
    L.append("")
    L.append("%-8s %7s %10s %10s %9s %9s %8s %8s  %s"
             % ("символ", "порог", "доход баз", "доход вор", "пол баз",
                "пол вор", "сдел баз", "сдел вор", "вердикт"))
    won = lost = half = 0
    floor_better = 0
    for sym in sorted(st):
        r = st[sym]
        if "on" not in r or "off" not in r:
            continue
        off, on = r["off"], r["on"]
        v = outcome(off, on)
        won += v == "выиграл"
        lost += v == "проиграл"
        half += v == "пополам"
        floor_better += on["floor"] <= off["floor"]
        L.append("%-8s %7.2f %10.0f %10.0f %9.0f %9.0f %8s %8s  %s"
                 % (sym, r.get("cap") or float("nan"), off["income"],
                    on["income"], off["floor"], on["floor"], off["trades"],
                    on["trades"], v))
    n = won + lost + half
    L.append("")
    L.append("ПАРНЫЙ СЧЁТ: выиграл %d, проиграл %d, пополам %d из %d ног"
             % (won, lost, half, n))
    if n:
        L.append("ПОЛ НЕ ХУЖЕ БАЗЫ: %d из %d ног - это и есть предмет опыта"
                 % (floor_better, n))
    if skipped:
        L.append("")
        L.append("ПРОПУЩЕНО НОГ: %d (T-430: молчаливый пропуск это другой опыт)"
                 % len(skipped))
        for sym, why in sorted(skipped):
            L.append("  %-8s %s" % (sym, why))
    L.append("")
    L.append("ЧИТАТЬ ТАК: если пол не улучшился у большинства, гипотеза")
    L.append("'невход в шок' опровергнута, и ворота спреда остаются тем, чем")
    L.append("были - выключенной ручкой без измерения. Если улучшился, а доход")
    L.append("упал, это ПОКУПКА пола деньгами, и цена её названа в таблице.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--render", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    from t414_cliff_map import champions
    with open(BASE, encoding="utf-8") as f:
        base = json.load(f)
    st = {}
    if os.path.exists(OUT_JSON):
        with open(OUT_JSON, encoding="utf-8") as f:
            st = json.load(f)
    if a.render:
        print(render(st))
        return 0

    chs = champions()
    caps = load_thresholds()
    if not caps:
        print("[спред-ворота] порогов нет: сперва посчитать "
              "docs/reports/T418_gate_thresholds.json", flush=True)
        return 1
    skipped = []
    print("[спред-ворота] ног в работе: %d, доля отсекаемых событий %.3f, "
          "пороги от %.2f до %.2f пипса"
          % (len(chs), CAP_SHARE, min(caps.values()), max(caps.values())),
          flush=True)
    for i, ch in enumerate(chs, 1):
        sym = ch["symbol"]
        b = (base.get(sym) or {}).get("off")
        if not b or "error" in b:
            skipped.append((sym, "базы из T-415 нет"))
            print("[спред-ворота] %-8s базы нет, пропуск" % sym, flush=True)
            continue
        cap = caps.get(sym)
        if not cap:
            skipped.append((sym, "порога нет - нет переписи минут или корзин"))
            print("[спред-ворота] %-8s порога нет, пропуск" % sym, flush=True)
            continue
        st.setdefault(sym, {})["off"] = b
        st[sym]["cap"] = cap
        if "on" in st[sym]:
            continue
        t0 = time.time()
        try:
            st[sym]["on"] = one(ch, cap)
        except Exception as e:                               # noqa: BLE001
            skipped.append((sym, "прогон отказал: %r" % e))
            print("[спред-ворота] %-8s ОТКАЗ %r" % (sym, e), flush=True)
        else:
            x = st[sym]["on"]
            print("[спред-ворота] %2d/%d %-8s порог %.2f, доход %8.0f -> "
                  "%8.0f, пол %8.0f -> %8.0f, сделок %s -> %s (%.0f с)"
                  % (i, len(chs), sym, cap, b["income"], x["income"],
                     b["floor"], x["floor"], b["trades"], x["trades"],
                     time.time() - t0), flush=True)
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)

    text = render(st, skipped)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    print()
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
