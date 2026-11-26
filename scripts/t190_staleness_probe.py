#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-190: опережающие признаки устаревания настроек - первый зонд.

ВОПРОС ОПЕРАТОРА (01.09): настройки со временем устаревают; есть ли
устойчивые признаки, что «уже пора» переоптимизировать - ДО того, как за
это заплачено сливом? Кандидаты: время жизни сеток и прочее.

ЧТО ПРОВЕРЯЕТ ЗОНД. На ногах судов (79 окон-кварталов, 8 символов,
чемпионы consistent_income + для контраста income_per_floor) - ОПЕРЕЖАЕТ ли
наблюдаемый в квартале Q признак денежный исход квартала Q+1. Признаки,
доступные из ног без новых прогонов:
  * worst_floating Q - глубина худшей плавающей просадки;
  * hang Q - незакрытый минус на конец окна (висяк);
  * trades Q относительно медианы символа - оборот выше/ниже обычного;
  * open_baskets Q - корзины, не закрывшиеся к концу окна.

МЕТОД - ПАРНЫЙ, по стоячему правилу: для каждого перехода Q -> Q+1 внутри
одного символа признак дихотомизируется (хуже/лучше медианы этого символа),
и сравниваются ДОЛИ убыточных следующих кварталов в двух группах. Печатается
парный счёт, разница долей и оговорка о размере выборки. Это ЗОНД на
существующих данных: он отбирает кандидатов для настоящей проверки на
шаговом walk-forward, а не выносит финальный вердикт.

ЧЕСТНАЯ ГРАНИЦА: переходов мало (порядка 70), признаки внутри символа
коррелированы, а сами окна - соседние кварталы одного режима. Зонд отвечает
«что ПОХОЖЕ на опережающий признак», настоящая цена вопроса - шаговый
walk-forward с пере-отбором (T-038), где признак должен опередить решение.
"""
import argparse
import io
import json
import os
import statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SYMBOLS = ("AUDCAD", "CADCHF", "EURCAD", "EURUSD",
           "GBPCHF", "GBPJPY", "GBPUSD", "NZDCAD")
FAMILIES = (("consistent_income", "V9_%s_CONS"),
            ("income_per_floor", "V6_%s_V2"))


def legs(catalog: str):
    d = os.path.join(ROOT, "run_catalog", "T159_V2_JUDGE", catalog)
    try:
        meta = json.load(io.open(os.path.join(d, "champion.json"),
                                 encoding="utf-8"))
        champ = meta.get("champion")
        rows = json.load(io.open(os.path.join(d, "runs.json"),
                                 encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for r in rows:
        if r.get("champion") != champ or r.get("error"):
            continue
        if r.get("net_profit_liquidation") is None:
            continue
        out.append({
            "window": tuple(r["window"]),
            "money": float(r["net_profit_liquidation"]),
            "worst": float(r.get("worst_floating") or 0.0),
            "hang": float(r.get("hang") or 0.0),
            "trades": float(r.get("trades") or 0.0),
            "open_baskets": float(r.get("open_baskets") or 0.0),
        })
    return sorted(out, key=lambda x: x["window"])


def transitions(rows: list):
    """Пары (квартал Q, квартал Q+1) по соседним окнам одного символа."""
    out = []
    for a, b in zip(rows, rows[1:]):
        # соседство по календарю: конец Q == начало Q+1
        if a["window"][1] == b["window"][0]:
            out.append((a, b))
    return out


def probe_indicator(trans: list, key: str, per_symbol_median: dict,
                    worse_is_low: bool):
    """Доля убыточных Q+1 после «плохого» Q против после «хорошего» Q.

    «Плохой» - хуже медианы СВОЕГО символа (не общей: у символов разные
    масштабы). worse_is_low: у worst/hang плохое - НИЖЕ медианы (глубже
    минус); у trades плохое - выше (оборот вспух) - направление задаёт
    вызывающий, и это осознанно ручной выбор кандидатов, а не перебор всех
    направлений (перебор на 70 переходах нашёл бы «признак» гарантированно).
    """
    bad_next_loss = bad_n = good_next_loss = good_n = 0
    for (q, q1), sym in trans:
        med = per_symbol_median[sym][key]
        v = q[key]
        is_bad = (v < med) if worse_is_low else (v > med)
        lost = q1["money"] < 0
        if is_bad:
            bad_n += 1
            bad_next_loss += int(lost)
        else:
            good_n += 1
            good_next_loss += int(lost)
    return {"bad_n": bad_n, "bad_loss": bad_next_loss,
            "good_n": good_n, "good_loss": good_next_loss}


def fmt(r):
    if not r["bad_n"] or not r["good_n"]:
        return "недостаточно групп"
    pb = 100.0 * r["bad_loss"] / r["bad_n"]
    pg = 100.0 * r["good_loss"] / r["good_n"]
    return ("после плохого Q убыточен Q+1 в %2d/%2d (%3.0f%%), "
            "после хорошего %2d/%2d (%3.0f%%), разница %+.0f п.п."
            % (r["bad_loss"], r["bad_n"], pb,
               r["good_loss"], r["good_n"], pg, pb - pg))


def run(family_name: str, pattern: str):
    all_trans = []
    per_med = {}
    for s in SYMBOLS:
        rows = legs(pattern % s)
        if len(rows) < 3:
            continue
        per_med[s] = {k: st.median(x[k] for x in rows)
                      for k in ("worst", "hang", "trades", "open_baskets")}
        for t in transitions(rows):
            all_trans.append((t, s))
    print()
    print("=== %s: переходов Q -> Q+1: %d ===" % (family_name, len(all_trans)))
    if len(all_trans) < 30:
        print("  МАЛО ПЕРЕХОДОВ - зонд молчит, чтобы не выдумывать")
        return
    for key, worse_low, label in (
            ("worst", True, "глубина худшей плавающей"),
            ("hang", True, "висяк на конец окна"),
            ("trades", False, "оборот вспух выше медианы"),
            ("open_baskets", False, "корзины не закрылись")):
        r = probe_indicator(all_trans, key, per_med, worse_low)
        print("  %-28s %s" % (label, fmt(r)))


def self_test() -> int:
    rows = [
        {"window": ("a", "b"), "money": 1.0, "worst": -10.0, "hang": 0.0,
         "trades": 5.0, "open_baskets": 0.0},
        {"window": ("b", "c"), "money": -1.0, "worst": -90.0, "hang": -5.0,
         "trades": 9.0, "open_baskets": 1.0},
        {"window": ("c", "d"), "money": -2.0, "worst": -95.0, "hang": -9.0,
         "trades": 9.0, "open_baskets": 2.0},
        # разрыв календаря: этот переход НЕ должен войти
        {"window": ("e", "f"), "money": 3.0, "worst": -5.0, "hang": 0.0,
         "trades": 4.0, "open_baskets": 0.0},
    ]
    tr = transitions(rows)
    assert len(tr) == 2, "переходов через разрыв быть не должно: %d" % len(tr)
    med = {"S": {k: st.median(x[k] for x in rows)
                 for k in ("worst", "hang", "trades", "open_baskets")}}
    r = probe_indicator([(t, "S") for t in tr], "worst", med, worse_is_low=True)
    # worst медиана -50: первый переход из «хорошего» Q (-10), второй из
    # «плохого» (-90); оба следующих квартала убыточны
    assert r["good_n"] == 1 and r["good_loss"] == 1, r
    assert r["bad_n"] == 1 and r["bad_loss"] == 1, r
    # trades: направление перевёрнуто - плохое ВЫШЕ медианы
    r2 = probe_indicator([(t, "S") for t in tr], "trades", med,
                         worse_is_low=False)
    assert r2["bad_n"] == 1 and r2["good_n"] == 1, r2
    print("самопроверка t190_staleness_probe: OK (разрыв календаря не "
          "переход, медиана своего символа, направление признака явное)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    print("ЗОНД ОПЕРЕЖАЮЩИХ ПРИЗНАКОВ УСТАРЕВАНИЯ (T-190, без новых прогонов)")
    print("Вопрос: предсказывает ли признак квартала Q убыток квартала Q+1.")
    for name, pat in FAMILIES:
        run(name, pat)
    print()
    print("Зонд отбирает КАНДИДАТОВ; вердикт - за шаговым walk-forward с")
    print("пере-отбором (T-038), где признак должен опередить решение.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
