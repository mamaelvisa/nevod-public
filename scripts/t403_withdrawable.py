# -*- coding: utf-8 -*-
"""T-403: СКОЛЬКО ИЗ ПОКАЗАННОГО ДОХОДА МОЖНО СНЯТЬ. Поправка к T-399.

ПРОБЕЛ В СОБСТВЕННОЙ ТАБЛИЦЕ. [[T-399]] положил оператору на стол корзину с
доходом 103936 за 4.17 года на сумму 19566, то есть 127.5% годовых. Величина
честная, но это ЛИКВИДАЦИОННЫЙ доход: он включает плавающую прибыль, которой
на счёте нет, пока корзина висит. Трейдер снимает не её, а свободную маржу.
Разница между этими двумя числами - не оговорка, а отдельная величина, и
проект её уже измерял: полный вывод закрытой прибыли даёт уровень маржи 34%
(смерть), вывод свободной маржи - худший уровень 472% при пороге 50%.

ЧТО СЧИТАЕТСЯ. Тот же состав, тот же капитал, но через машину вывода
t268_mutual_aid.withdrawal_machine: на счёте всегда ровно капитал плюс
подушка, раз в месяц всё сверх уходит в кэш НАВСЕГДА и в торговле больше не
участвует. Пустой месяц записывается НУЛЁМ, а не пропускается: регулярность -
это и есть то, ради чего машину строили, и терять её нельзя.

ТРИ ВЕЛИЧИНЫ, КОТОРЫХ НЕТ В T-399:
  1. ВЫНУТЫЙ КЭШ в год против ликвидационного дохода в год - во сколько раз
     первое меньше второго;
  2. ДОЛЯ ПУСТЫХ МЕСЯЦЕВ и самая длинная засуха;
  3. ЦЕНА ПОДУШКИ: та же машина с подушкой сверх пола - сколько годовых она
     стоит и за сколько месяцев вывод её окупает.

ЗАПУСК:
    python -X utf8 scripts/t403_withdrawable.py --self-test
    python -X utf8 scripts/t403_withdrawable.py
"""
import argparse
import datetime as dt
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T403_withdrawable.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T403_withdrawable.json")
SIZES = (3, 6, 12)
CUSHIONS = (0.0, 0.25, 0.5, 1.0)     # доли пола сверх него


def legs_t268(legs: list, names: list) -> dict:
    """Ноги в формате t268: {символ: {hours: [(эпоха, плавающая, маржа)], cycles: [...]}}.

    ФОРМА ВЗЯТА У ПОТРЕБИТЕЛЯ, А НЕ ПО ПАМЯТИ: withdrawal_machine распаковывает
    часы как ТРОЙКИ (e, fl, mg) и циклы как ПАРЫ (e, profit). Соседний загрузчик
    того же проекта отдаёт словари, и перепутать их легко - обе структуры зовутся
    "ноги". Цикл кладётся по времени ЗАКРЫТИЯ: машина начисляет прибыль на баланс
    в тот момент, когда она стала реальной, а не когда корзина открылась.
    """
    sel = {s: l for l in legs for s in [l["symbol"]] if s in set(names)}
    out = {}
    for s, l in sel.items():
        hrs = sorted((h, l["flo"].get(h, 0.0), l["mar"].get(h, 0.0))
                     for h in set(l["flo"]) | set(l["mar"]))
        cyc = []
        for c in l["cycles"]:
            if not c.get("closed") or not c.get("close_time"):
                continue
            ts = str(c["close_time"])[:19].replace("T", " ")
            try:
                e = int(dt.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(
                    tzinfo=dt.timezone.utc).timestamp())
            except ValueError:
                continue
            cyc.append((e, float(c.get("profit") or 0.0)))
        cyc.sort()
        out[s] = {"hours": hrs, "cycles": cyc}
    return out


def run() -> tuple:
    """table:ok - таблица про ВЫНУТЫЙ КЭШ против ликвидационного дохода одного и
    того же состава, а не про две руки одного прогона: контрольной руки нет по
    построению. Столбец сделок несёт корзина целиком."""
    import costbook
    import t268_mutual_aid as MA
    import t399_gross_summary as G

    legs, cards, head = G.load_legs(verbose=False)
    book, window, deposit, notes = head
    all_months = sorted({k for l in legs for k in l["monthly"]})
    years = len(all_months) / 12.0

    L, A = [], None
    A = L.append
    A("T-403: СКОЛЬКО ИЗ ПОКАЗАННОГО ДОХОДА МОЖНО СНЯТЬ (поправка к T-399)")
    A("=" * 100)
    A(costbook.header_line(cards))
    A("Окно %s..%s, %.2f года. Вывод: %s."
      % (window[0], window[1], years, MA.rule_label()))
    A("")
    A("ЗАЧЕМ. T-399 показал доход ЛИКВИДАЦИОННЫЙ: он включает плавающую")
    A("прибыль, которой на счёте нет, пока корзина висит. Снять можно только")
    A("свободную маржу. Разница - не оговорка, а отдельная величина.")
    A("")
    A("   %-11s %10s %10s %9s %7s %8s %7s %8s"
      % ("корзина", "капитал", "доход/год", "КЭШ/год", "доля", "%год кэш",
         "пустых", "засуха"))
    rows = []
    for n in SIZES:
        names = G.pick_by_rule(legs, n, None, None)
        st = G.basket_stats(legs, names, None, None)
        flo, mar = G.joint_curves(legs, names)
        w = G.worst_episode_cost(flo, mar)
        cap = (w.get("floor_full", st["floor"]) + w.get("rescue", 0.0)) if w \
            else st["floor"]
        lg = legs_t268(legs, names)
        r = MA.withdrawal_machine(lg, capital=cap, cushion=0.0, every_days=30.0)
        inc_y = st["income"] / years
        rows.append({"n": n, "legs": names, "capital": cap,
                     "income_year": inc_y, "cash_year": r["cash_per_year"],
                     "share": r["cash_per_year"] / inc_y if inc_y else float("nan"),
                     "yield_pct": r["yield_pct"], "dry_share": r["dry_share"],
                     "longest_dry": r["longest_dry"], "alive": r["alive"],
                     "worst_level": r["worst_level"], "payouts": r["payouts"],
                     "pay_median": r["pay_median"]})
        A("   %-11s %10.0f %10.0f %9.0f %6.2f %7.1f%% %6.0f%% %7d"
          % ("из %d ног" % n, cap, inc_y, r["cash_per_year"],
             r["cash_per_year"] / inc_y if inc_y else float("nan"),
             r["yield_pct"], r["dry_share"], r["longest_dry"]))
    A("")
    A("   доход/год - ЛИКВИДАЦИОННЫЙ, как в T-399; КЭШ/год - реально вынутые")
    A("   деньги; доля - во сколько раз второе меньше первого; пустых - доля")
    A("   месяцев, когда снять было нечего; засуха - самая длинная их череда.")
    A("")
    A("   ЧИТАТЬ ТАК: доля заметно ниже единицы означает, что часть показанной")
    A("   доходности живёт в неснятой плавающей и на счёт трейдера не попадает")
    A("   никогда - она лишь уменьшает будущую просадку. Доля около единицы")
    A("   означает, что корзина действительно отдаёт деньги.")
    A("")

    # ------------------------------------------------- цена подушки --------
    n_main = SIZES[len(SIZES) // 2]
    names = G.pick_by_rule(legs, n_main, None, None)
    st = G.basket_stats(legs, names, None, None)
    flo, mar = G.joint_curves(legs, names)
    w = G.worst_episode_cost(flo, mar)
    base = w.get("floor_full", st["floor"])
    lg = legs_t268(legs, names)
    A("ЦЕНА ПОДУШКИ для корзины из %d ног (пол %.0f)" % (n_main, base))
    A("-" * 100)
    A("   Подушка - деньги, оставленные НА СЧЁТЕ сверх пола. Они не меняют")
    A("   арифметику разорения (p* = r/L, и обе величины делятся на один и тот")
    A("   же капитал), но меняют то, насколько близко счёт подходит к линии")
    A("   стоп-аута. Здесь названа их ЦЕНА в годовых и срок окупаемости.")
    A("")
    A("   %-14s %10s %9s %8s %7s %9s %8s"
      % ("подушка", "на счёте", "КЭШ/год", "%год", "пустых", "худш.уров", "жива"))
    cush = []
    for c in CUSHIONS:
        cap = base * (1.0 + c)
        r = MA.withdrawal_machine(lg, capital=base, cushion=base * c,
                                  every_days=30.0)
        cush.append({"cushion_share": c, "on_account": cap,
                     "cash_year": r["cash_per_year"], "yield_pct": r["yield_pct"],
                     "dry_share": r["dry_share"], "worst_level": r["worst_level"],
                     "alive": r["alive"], "months_to_cushion": r["months_to_cushion"]})
        A("   %-14s %10.0f %9.0f %7.1f%% %6.0f%% %8.0f%% %8s"
          % ("%.2f пола" % c, cap, r["cash_per_year"], r["yield_pct"],
             r["dry_share"], r["worst_level"],
             "да" if r["alive"] else "НЕТ"))
    A("")
    if len(cush) > 1 and cush[0]["yield_pct"] > 0:
        d = cush[0]["yield_pct"] - cush[-1]["yield_pct"]
        A("   ЦЕНА САМОЙ ТОЛСТОЙ ПОДУШКИ: %.1f пункта годовых (%.1f%% против"
          % (d, cush[0]["yield_pct"]))
        A("   %.1f%%). Худший уровень маржи при этом %.0f%% против %.0f%%."
          % (cush[-1]["yield_pct"], cush[-1]["worst_level"],
             cush[0]["worst_level"]))
        A("   Решение тут не арифметическое: разорение подушка не отодвигает,")
        A("   она покупает расстояние до линии стоп-аута в худший час.")
    A("")
    A("ПРАВИЛО so50 НЕ ДЕЛАЕТ ТОГО, ЧТО О СЕБЕ ГОВОРИТ (найдено этим прибором)")
    A("-" * 100)
    A("Докстринг scripts/capital_floor.py:12-17 описывает so50 так: 'equity at")
    A("the worst hour sits exactly on the 50% stop-out line'. Проверено прямо -")
    A("это неверно на наших корзинах, и неверно в разы.")
    A("")
    A("   %-11s %10s %10s %8s %11s %9s %9s"
      % ("корзина", "худш.плав", "пик маржи", "доля", "разнесены", "пол",
         "уровень"))
    import numpy as _np
    so50 = []
    for n in SIZES:
        nm = G.pick_by_rule(legs, n, None, None)
        fl_, mr_ = G.joint_curves(legs, nm)
        hs = sorted(set(fl_) | set(mr_))
        f = _np.array([fl_.get(h, 0.0) for h in hs])
        m = _np.array([mr_.get(h, 0.0) for h in hs])
        fe = G.floor_of(fl_, mr_)
        i_f, i_m = int(_np.argmin(f)), int(_np.argmax(m))
        with _np.errstate(divide="ignore", invalid="ignore"):
            lvl = 100.0 * (fe.floor + f) / _np.where(m > 0, m, _np.nan)
        worst = float(_np.nanmin(lvl))
        so50.append({"n": n, "worst_floating": float(f[i_f]),
                     "margin_peak": float(m[i_m]),
                     "margin_share": float(m[i_m] / abs(f[i_f])),
                     "apart_days": abs(hs[i_f] - hs[i_m]) / 86400.0,
                     "floor": fe.floor, "worst_level_at_floor": worst})
        A("   %-11s %10.0f %10.0f %7.1f%% %10.0f д %9.0f %8.0f%%"
          % ("из %d ног" % n, f[i_f], m[i_m], 100.0 * m[i_m] / abs(f[i_f]),
             abs(hs[i_f] - hs[i_m]) / 86400.0, fe.floor, worst))
    A("")
    A("   ПОЧЕМУ ТАК. Правило складывает |худшую плавающую| с ПОЛОВИНОЙ ПИКА")
    A("   МАРЖИ, как если бы оба случились в один час. Но при плече 1:500")
    A("   маржа мала: она составляет %.0f-%.0f%% от плавающей просадки, то есть"
      % (100 * min(s["margin_share"] for s in so50),
         100 * max(s["margin_share"] for s in so50)))
    A("   вносит в пол всего пару процентов. А уровень маржи в худший час")
    A("   считается как (капитал + плавающая) / маржа, и при крошечной марже")
    A("   он оказывается %.0f-%.0f%% вместо обещанных 50%%."
      % (min(s["worst_level_at_floor"] for s in so50),
         max(s["worst_level_at_floor"] for s in so50)))
    A("")
    A("   ЧТО ПОЛ ЗАЩИЩАЕТ НА САМОМ ДЕЛЕ. Не от стоп-аута: до него при таком")
    A("   капитале восемь-девять крат. Пол есть попросту 1.25 x |худшая")
    A("   плавающая|, и он гарантирует, что в худший ВИДЕННЫЙ час эквити")
    A("   останется положительной с запасом в четверть просадки. Это")
    A("   осмысленное правило, но обоснование у него ДРУГОЕ, и знать это надо:")
    A("   иначе кто-нибудь снизит депозит, рассудив, что до стоп-аута ещё")
    A("   далеко, - и снимет ровно тот запас, ради которого пол и считался.")
    A("")
    A("   ГДЕ ОПИСАНИЕ БЫЛО ВЕРНО: в опубликованном примере docstring маржа")
    A("   677 против плавающей 4641, то есть 15%. При таком соотношении")
    A("   слагаемое маржи заметно. У нас при плече 1:500 оно вырождено.")
    A("")
    A("ЧТО ЭТА ТАБЛИЦА НЕ ГОВОРИТ")
    A("-" * 100)
    A("   ГРАНИЦА КОРПУСА: один день рождения корзины. Машина вывода на другом")
    A("      старте даст другой кэш - T-276 меряет это распределением по 162")
    A("      стартам, и там кэш за год от 11845 до 40068 на одном составе.")
    A("   ГРАНИЦА КОРПУСА: переводы мгновенны и бесплатны, простоев нет.")
    A("   ГРАНИЦА КОРПУСА: капитал взят из T-399 (пол плюс фонд спасения), а")
    A("      множитель пола 1.25 - соглашение оператора, а не замер.")
    out = {"book": book, "window": list(window), "years": years,
           "baskets": rows, "cushion": cush, "so50_check": so50}
    return NL.join(L) + NL, out


def self_test() -> int:
    import t268_mutual_aid as MA
    ok = True

    # 1. ФОРМАТ НОГИ: часы ТРОЙКАМИ, циклы ПАРАМИ - иначе машина упадёт на
    #    распаковке, и упадёт не сразу, а на первом же часе
    legs = [{"symbol": "AAA", "flo": {0: -1.0, 3600: 0.0},
             "mar": {0: 10.0, 3600: 10.0},
             "cycles": [{"closed": True, "close_time": "1970-01-01T01:00:00",
                         "profit": 5.0},
                        {"closed": False, "close_time": None, "profit": -3.0}]}]
    d = legs_t268(legs, ["AAA"])
    assert list(d) == ["AAA"], d
    assert d["AAA"]["hours"][0] == (0, -1.0, 10.0), d["AAA"]["hours"]
    assert d["AAA"]["cycles"] == [(3600, 5.0)], d["AAA"]["cycles"]

    # 2. НЕЗАКРЫТАЯ КОРЗИНА В КЭШ НЕ ПОПАДАЕТ. Её минус висит в плавающей и
    #    снять его нельзя - именно это и есть разница с ликвидационным доходом.
    assert all(p != -3.0 for _, p in d["AAA"]["cycles"])

    # 3. МАШИНА ВЫВОДА ЗАПУСКАЕТСЯ НА ЭТОМ ФОРМАТЕ и отдаёт ожидаемые ключи
    r = MA.withdrawal_machine(d, capital=100.0, cushion=0.0, every_days=1.0 / 24)
    for k in ("cash", "cash_per_year", "dry_share", "longest_dry", "alive",
              "worst_level", "yield_pct"):
        assert k in r, (k, sorted(r))

    # 4. ПУСТОЙ МЕСЯЦ - НОЛЬ, А НЕ ПРОПУСК: нога без единой закрытой корзины
    #    обязана дать долю пустых 100%, а не деление на ноль
    empty = [{"symbol": "BBB", "flo": {0: 0.0, 3600: 0.0},
              "mar": {0: 1.0, 3600: 1.0}, "cycles": []}]
    de = legs_t268(empty, ["BBB"])
    re_ = MA.withdrawal_machine(de, capital=100.0, cushion=0.0, every_days=1.0 / 24)
    assert re_["cash"] == 0.0 and re_["dry_share"] == 100.0, re_

    print("[t403] САМОТЕСТ: %s" % ("порядок" if ok else "ЕСТЬ ОШИБКИ"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT_TXT,
                    help="куда писать отчёт; JSON ложится рядом (T-457: пересчёт копилкой "
                         "кладётся РЯДОМ со старым отчётом, а не поверх)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    text, data = run()
    out_json = os.path.splitext(a.out)[0] + ".json"
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    io.open(a.out, "w", encoding="utf-8").write(text)
    io.open(out_json, "w", encoding="utf-8").write(
        json.dumps(data, ensure_ascii=False, indent=1, default=str) + NL)
    print(text)
    print("[t403] ->", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
