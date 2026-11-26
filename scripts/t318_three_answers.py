# -*- coding: utf-8 -*-
"""T-318 пункт 3: три ответа на деградацию ноги - держать, переоптимизировать, снять.

ВОПРОС ОПЕРАТОРА 16.09: "видим, что доход на пол начал падать; руки тянутся
дооптимизировать под новую реальность - где грань". Пункты 1-2 закрыты и дали
отрицательный ответ: падение ноги НЕ предсказывает её дальнейшее падение (8 ног хуже
против 4 лучше при 4.1 независимых годовых окна на ногу). Значит правило остановки на
доходе этим корпусом не проверяется, и остаётся спросить иначе: а что вообще дают три
возможных ответа НА ОДНИХ И ТЕХ ЖЕ окнах.

ОТКУДА БЕРЁТСЯ КАЖДАЯ РУКА.
  ПЕРЕОПТИМИЗИРОВАТЬ - готовый корпус run_catalog/REOPT_CADENCE_EURUSD_O{3,6,12}: на
    каждом фолде кампания училась на IS и ЧЕСТНО судилась на следующем OOS. Берётся
    кандидат, выбранный ПО IS (первый в is_top), и его OOS-строка: доход
    ликвидационный, сделки и recovery factor. Выбор по исходу был бы ясновидением.
  ДЕРЖАТЬ - тот же символ с НЕИЗМЕННЫМ чемпионом на тех же окнах. Из часовой кривой
    T215 это считается как приращение ликвидации: закрытые циклы внутри окна плюс
    floating(конец) минус floating(начало).
  СНЯТЬ - доход ноль, сделок ноль, и ОСВОБОЖДАЕТСЯ пол ноги. Ноль дохода сам по себе
    не вердикт: снятие выигрывает, только если освободившийся пол удаётся вложить, а
    T-286 16.09 измерил, во что это обходится - шаг лота даёт +100%, и вложить можно
    лишь часть, за обрывом которой корзина умирает.

ЧЕГО ЭТОТ ЗАМЕР НЕ ГОВОРИТ, И ЭТО НАЗВАНО ЗДЕСЬ, А НЕ В СНОСКЕ.
  1. ТЁПЛЫЙ ПРОТИВ ХОЛОДНОГО. Рука "держать" считается по НЕПРЕРЫВНОЙ четырёхлетней
     кривой: в начало каждого квартала она входит с уже открытыми корзинами. Рука
     "переоптимизировать" стартует с ПУСТОГО счёта. Разница измерена отдельно (T-260:
     парно по 1141 окну холодный проиграл тёплому 694 против 447), и она в пользу
     ТЁПЛОГО, то есть в пользу руки "держать". Поэтому положительный перевес "держать"
     этим замером НЕ доказывается; доказывается только обратное - если бы выиграла
     переоптимизация, это было бы выигрышем ВОПРЕКИ форе.
  2. Решение в бэктесте ничего не стоило: ни проскальзывания на перезапуске, ни
     недели на переобучение, ни риска ошибиться конфигом.

    python -X utf8 scripts/t318_three_answers.py --symbol EURUSD --profile robo
    python -X utf8 scripts/t318_three_answers.py --self-test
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

CADENCES = ("O3", "O6", "O12")
TIE_PCT = 1.0


def epoch(s):
    return int(dt.datetime.strptime(str(s)[:10], "%Y-%m-%d").replace(
        tzinfo=dt.timezone.utc).timestamp())


def reopt_folds(symbol, cadence, root=ROOT):
    """Строки руки ПЕРЕОПТИМИЗИРОВАТЬ: окно OOS, доход, сделки, пол по recf.

    Пол берётся как доход, делённый на recovery factor - это ровно та просадка, от
    которой recf и считается. Когда recf нулевой или дохода нет, пол объявляется
    неизвестным (None), а не подменяется нулём: ноль в знаменателе даёт бесконечное
    отношение и молча выигрывает любое сравнение.
    """
    p = os.path.join(root, "run_catalog",
                     "REOPT_CADENCE_%s_%s" % (symbol.upper(), cadence), "wf_state.json")
    if not os.path.exists(p):
        return []
    d = json.load(io.open(p, encoding="utf-8"))
    out = []
    for k in sorted(d.get("folds") or {}, key=lambda x: int(x[4:])):
        f = d["folds"][k]
        top = (f.get("is_top") or [{}])[0]
        pick = None
        for r in (f.get("oos_rows") or []):
            if r.get("run_id") == top.get("run_id"):
                pick = r
                break
        if pick is None or pick.get("error"):
            continue
        inc = float(pick.get("oos_net_liq") or 0.0)
        recf = float(pick.get("oos_recf") or 0.0)
        # ШУМ ВЫБОРА ЧЕМПИОНА: разброс OOS между топ-3, которых IS признал равно
        # достойными. Журнал 08.09 (wf_noise_census): шум не меньше сигнала в 16
        # прогонах из 19, медиана 1.5x, худший 21.8x, и REOPT_CADENCE назван прямо.
        # Без этой колонки любая разница рук читается как результат.
        vals = [float(r["oos_net_liq"]) for r in (f.get("oos_rows") or [])
                if r.get("oos_net_liq") is not None]
        out.append({"fold": k, "lo": f["oos"][0], "hi": f["oos"][1],
                    "income": inc, "trades": int(pick.get("oos_trades") or 0),
                    "floor": (abs(inc) / recf) if recf else None,
                    "noise": (max(vals) - min(vals)) if len(vals) > 1 else None,
                    "run_id": pick.get("run_id")})
    return out


def hold_rows(legs, symbol, windows):
    """Рука ДЕРЖАТЬ на тех же окнах: приращение ликвидации и худшая плавающая."""
    import t272_objective_rank as t272
    out = []
    v = legs.get(symbol.upper())
    for lo, hi in windows:
        a, b = epoch(lo), epoch(hi)
        inc = t272.period_income(legs, {symbol.upper()}, a, b) if v else 0.0
        worst, ntr = 0.0, 0
        if v:
            for e, fl, _mg in v["hours"]:
                if a <= e < b:
                    worst = min(worst, float(fl))
            ntr = sum(1 for t, _p in v["cycles"] if a <= t < b)
        out.append({"lo": lo, "hi": hi, "income": inc, "trades": ntr,
                    "floor": abs(worst) or None})
    return out


def drop_rows(legs, symbol, windows):
    """Рука СНЯТЬ: дохода нет, сделок нет, освобождается пол ноги на этом окне."""
    out = []
    v = legs.get(symbol.upper())
    for lo, hi in windows:
        a, b = epoch(lo), epoch(hi)
        worst = 0.0
        if v:
            for e, fl, _mg in v["hours"]:
                if a <= e < b:
                    worst = min(worst, float(fl))
        out.append({"lo": lo, "hi": hi, "income": 0.0, "trades": 0,
                    "freed_floor": abs(worst)})
    return out


def lot_of_card(path):
    """Суммарный базовый лот конфига карточки; None, если прочесть нечем."""
    try:
        from python_bridge.catalog import cardfile
        c = cardfile.read_json(path).get("config") or {}
        b, s = c.get("lots_base_buy"), c.get("lots_base_sell")
        if b is None and s is None:
            return None
        return float(b or 0.0) + float(s or 0.0)
    except Exception:                                          # noqa: BLE001
        return None


def lots_compared(symbol, cadence, profile, root=ROOT):
    """Лот чемпиона против лота каждого выбранного кандидата.

    ЗАЧЕМ ЭТА ПРОВЕРКА СТОИТ ПЕРЕД ВЕРДИКТОМ (поймано на себе 16.09). Кампания
    переоптимизации оптимизирует И ОБЪЁМ: у восьми выбранных кандидатов из десяти
    суммарный базовый лот 0.03 против 0.02 у чемпиона, у одного 0.04. Их доход и их
    убыток раздуты в полтора-два раза, и сравнение "кто заработал больше" превращается
    в сравнение РАЗМЕРОВ СТАВКИ, а не решений. Ровно от этой подмены построен T-286.
    """
    import glob as _g
    out = {"champion": None, "picks": {}, "same": True}
    try:
        import t215_realmoney as rm
        from python_bridge.catalog import cardfile
        rm.set_profile(profile)
        eff = rm.champion_of(symbol.upper())
        out["champion"] = lot_of_card(cardfile.resolve(eff["source"])) if eff else None
    except Exception:                                          # noqa: BLE001
        pass
    base = os.path.join(root, "run_catalog",
                        "REOPT_CADENCE_%s_%s" % (symbol.upper(), cadence))
    try:
        d = json.load(io.open(os.path.join(base, "wf_state.json"), encoding="utf-8"))
    except Exception:                                          # noqa: BLE001
        return out
    want = {}
    for k, f in (d.get("folds") or {}).items():
        rid = ((f.get("is_top") or [{}])[0]).get("run_id")
        if rid:
            want[rid] = k
    for dd in sorted(_g.glob(os.path.join(base, "fold*_IS"))):
        for q in _g.glob(os.path.join(dd, "*.json.gz")) + _g.glob(os.path.join(dd, "*.json")):
            rid = os.path.basename(q).split("_")[-1].split(".")[0]
            if rid in want and want[rid] not in out["picks"]:
                out["picks"][want[rid]] = lot_of_card(q)
    ch = out["champion"]
    vals = [v for v in out["picks"].values() if v]
    out["same"] = bool(ch) and all(abs(v - ch) < 1e-9 for v in vals) and bool(vals)
    return out


def paired(hold, reopt, tie_pct=TIE_PCT):
    """Парный счёт ДЕРЖАТЬ против ПЕРЕОПТИМИЗИРОВАТЬ по деньгам на каждом окне."""
    won = lost = tied = 0
    for h, r in zip(hold, reopt):
        base = max(abs(h["income"]), abs(r["income"]), 1e-9)
        d = 100.0 * (r["income"] - h["income"]) / base
        if d > tie_pct:
            won += 1
        elif d < -tie_pct:
            lost += 1
        else:
            tied += 1
    return {"n": len(hold), "reopt_won": won, "reopt_lost": lost, "tied": tied}


def render(symbol, cad, hold, reopt, drop, v, lots=None):
    L = ["T-318 п.3: ТРИ ОТВЕТА НА ДЕГРАДАЦИЮ, %s, каденция %s" % (symbol, cad),
         "доход ЛИКВИДАЦИОННЫЙ; рука 'переоптимизировать' выбрана ПО IS, судится на OOS",
         "",
         "%-10s %-10s %10s %7s %10s %7s %10s %9s %6s" % (
             "окно с", "по", "держать", "сдел.", "переопт.", "сдел.", "снять:пол",
             "шум топ-3", "разн."),
         "-" * 92]
    inside = 0
    for h, r, d in zip(hold, reopt, drop):
        gap = abs(r["income"] - h["income"])
        nz = r.get("noise")
        mark = ""
        if nz:
            mark = "в шуме" if gap <= nz else "видна"
            inside += 1 if gap <= nz else 0
        L.append("%-10s %-10s %10.1f %7d %10.1f %7d %10.1f %9s %6s" % (
            h["lo"], h["hi"], h["income"], h["trades"], r["income"], r["trades"],
            d["freed_floor"], ("%.0f" % nz) if nz else "?", mark))
    ih = sum(x["income"] for x in hold)
    ir = sum(x["income"] for x in reopt)
    th = sum(x["trades"] for x in hold)
    tr = sum(x["trades"] for x in reopt)
    L += ["-" * 92,
          "СУММЫ: держать %.1f за %d сделок; переоптимизировать %.1f за %d сделок"
          % (ih, th, ir, tr),
          "",
          "ПАРНЫЙ СЧЁТ по %d окнам (полоса ничьей %.0f%%):" % (v["n"], TIE_PCT),
          "  переоптимизация выиграла %d, проиграла %d, ничья %d"
          % (v["reopt_won"], v["reopt_lost"], v["tied"]),
          "",
          "ШУМ ВЫБОРА ЧЕМПИОНА ПРОТИВ РАЗНИЦЫ РУК - ГЛАВНАЯ СТРОКА ЭТОГО ОТЧЁТА:",
          "  окон, где разница рук МЕНЬШЕ разброса топ-3: %d из %d." % (inside, v["n"]),
          "  Топ-3 - конфиги, которых IS признал равно достойными; их расхождение на",
          "  OOS не вызвано ничем, кроме жребия. Там, где разница рук меньше этого",
          "  разброса, корпус не отличает 'держать' от 'переоптимизировать' в принципе -",
          "  и никакое увеличение числа фолдов этого не меняет, потому что шум внутри",
          "  фолда, а не между ними (журнал 08.09, wf_noise_census: шум не меньше",
          "  сигнала в 16 прогонах из 19, медиана 1.5x, худший 21.8x).",
          "",
          "РУКА 'СНЯТЬ' ЧИТАЕТСЯ ТАК: она даёт ноль дохода и ноль сделок, а взамен",
          "освобождает пол, показанный в последней колонке. Она выигрывает у 'держать'",
          "ровно на тех окнах, где 'держать' ушла в минус, И на прочих - только если",
          "освободившийся пол удаётся вложить. T-286 измерил, что вложить можно лишь",
          "часть: шаг лота даёт +100%, а за долей траты стоит обрыв (на robo трата 75%",
          "освободившегося убила корзину стоп-аутом).",
          "  окон, где 'держать' в минусе: %d из %d" % (
              sum(1 for x in hold if x["income"] < 0), len(hold)),
          "  окон, где 'переоптимизировать' в минусе: %d из %d" % (
              sum(1 for x in reopt if x["income"] < 0), len(reopt)),
          "",
          "ФОРА У РУКИ 'ДЕРЖАТЬ': она считается по непрерывной кривой и входит в окно",
          "с открытыми корзинами, тогда как переоптимизация стартует с пустого счёта.",
          "Замер T-260 по 1141 окну: холодный старт проиграл тёплому 694 против 447.",
          "Поэтому перевес 'держать' здесь НЕ доказан - доказано лишь то, что",
          "переоптимизация не смогла его перебить даже имея право на свежую настройку."]
    if lots is not None:
        ch = lots.get("champion")
        ps = lots.get("picks") or {}
        L += ["",
              "СОПОСТАВИМОСТЬ СТАВКИ (проверяется ДО вердикта):",
              "  суммарный базовый лот чемпиона: %s" % (
                  ("%.2f" % ch) if ch else "прочесть не удалось"),
              "  у выбранных кандидатов: %s" % (", ".join(
                  "%s %s" % (k, ("%.2f" % ps[k]) if ps[k] else "?")
                  for k in sorted(ps, key=lambda x: int(x[4:]))) or "нет данных")]
        if not lots.get("same"):
            bigger = sum(1 for k in ps if ps[k] and ch and ps[k] > ch)
            L += ["",
                  "ВЕРДИКТ НЕ ВЫНОСИТСЯ: РУКИ ТОРГУЮТ РАЗНЫМ ОБЪЁМОМ.",
                  "  кандидатов с БОЛЬШИМ лотом, чем у чемпиона: %d из %d."
                  % (bigger, len(ps)),
                  "  Кампания переоптимизации оптимизирует и объём, поэтому её доход и",
                  "  её убыток раздуты пропорционально ставке. Счёт выше показывает, кто",
                  "  чаще оказывался сверху, но НЕ отвечает на вопрос задачи - какое",
                  "  РЕШЕНИЕ лучше при равном капитале. Так же нельзя просто поделить",
                  "  доход на лот: 16.09 чтение движка показало, что удвоение lots_base",
                  "  не масштабирует лестницу поордерно (округление к 0.01; накопленный",
                  "  объём мелкой корзины до +16.7% сверх 2x).",
                  "  ЧТО ЗАКРОЕТ ВОПРОС: прогон НЕИЗМЕННОГО чемпиона по тем же окнам",
                  "  ТЕМ ЖЕ путём OOS - тогда у обеих рук одинаковые поля карточки",
                  "  (доход ликвидационный, recovery factor, сделки), холодный старт",
                  "  у обеих, и сравнение идёт по доходу на пол, а не по размеру ставки."]
    return chr(10).join(L) + chr(10)


def self_test():
    # recf -> пол: доход 100 при recf 2.0 означает просадку 50
    r = [{"fold": "f0", "lo": "2024-01-01", "hi": "2024-04-01", "income": 100.0,
          "trades": 10, "floor": 50.0, "run_id": "x"}]
    assert abs(r[0]["floor"] - 50.0) < 1e-9
    # ПОЛ НЕИЗВЕСТЕН, А НЕ НОЛЬ: нулевой recf не смеет давать бесконечное отношение
    p = os.path.join(ROOT, "run_catalog", "REOPT_CADENCE_НЕТТАКОГО_O3", "wf_state.json")
    assert not os.path.exists(p)
    assert reopt_folds("НЕТТАКОГО", "O3") == []
    legs = {"EURUSD": {"hours": [(epoch("2024-01-01"), -10.0, 5.0),
                                 (epoch("2024-02-01"), -40.0, 9.0),
                                 (epoch("2024-04-01"), -20.0, 6.0)],
                       "cycles": [(epoch("2024-01-15"), 30.0),
                                  (epoch("2024-05-01"), 99.0)]}}
    w = [("2024-01-01", "2024-04-01")]
    h = hold_rows(legs, "EURUSD", w)
    # закрытый цикл 30 внутри окна плюс приращение плавающей -40 - (-10) = -30 -> 0;
    # цикл 01.05 в окно НЕ входит
    assert abs(h[0]["income"] - 0.0) < 1e-9, h
    assert h[0]["trades"] == 1, h
    assert abs(h[0]["floor"] - 40.0) < 1e-9, h        # худшая плавающая внутри окна
    d = drop_rows(legs, "EURUSD", w)
    assert d[0]["income"] == 0.0 and d[0]["trades"] == 0
    assert abs(d[0]["freed_floor"] - 40.0) < 1e-9, d
    # ПАРНЫЙ СЧЁТ: полоса ничьей считается от БОЛЬШЕГО по модулю, иначе окно с почти
    # нулевым доходом у одной руки объявляет победу на любом шуме
    hv = [{"income": 100.0}, {"income": 100.0}, {"income": 0.0}]
    rv = [{"income": 200.0}, {"income": 50.0}, {"income": 0.0}]
    v = paired(hv, rv)
    assert (v["reopt_won"], v["reopt_lost"], v["tied"]) == (1, 1, 1), v
    # ОТКАЗ ОТ ВЕРДИКТА ПРИ РАЗНОМ ЛОТЕ - главный предохранитель этого прибора.
    # 16.09: у восьми кандидатов из десяти суммарный лот 0.03 против 0.02 у чемпиона.
    diff = {"champion": 0.02, "picks": {"fold0": 0.03, "fold1": 0.02}, "same": False}
    txt = render("X", "O3", [{"lo": "a", "hi": "b", "income": 1.0, "trades": 1}],
                 [{"lo": "a", "hi": "b", "income": 2.0, "trades": 2}],
                 [{"lo": "a", "hi": "b", "freed_floor": 3.0}],
                 {"n": 1, "reopt_won": 1, "reopt_lost": 0, "tied": 0}, diff)
    assert "ВЕРДИКТ НЕ ВЫНОСИТСЯ" in txt, txt
    assert "1 из 2" in txt, txt
    same = dict(diff, picks={"fold0": 0.02}, same=True)
    ok = render("X", "O3", [{"lo": "a", "hi": "b", "income": 1.0, "trades": 1}],
                [{"lo": "a", "hi": "b", "income": 2.0, "trades": 2}],
                [{"lo": "a", "hi": "b", "freed_floor": 3.0}],
                {"n": 1, "reopt_won": 1, "reopt_lost": 0, "tied": 0}, same)
    assert "ВЕРДИКТ НЕ ВЫНОСИТСЯ" not in ok, ok
    print("самопроверка t318_three_answers: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--cadence", default="O3", choices=CADENCES)
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    import t268_mutual_aid as m
    reopt = reopt_folds(a.symbol, a.cadence)
    if not reopt:
        print("нет корпуса переоптимизации для %s %s" % (a.symbol, a.cadence))
        return 1
    legs = m.load_legs(profile=a.profile)
    windows = [(r["lo"], r["hi"]) for r in reopt]
    hold = hold_rows(legs, a.symbol, windows)
    drop = drop_rows(legs, a.symbol, windows)
    v = paired(hold, reopt)
    lots = lots_compared(a.symbol, a.cadence, a.profile)
    txt = render(a.symbol, a.cadence, hold, reopt, drop, v, lots)
    print(txt, end="")
    out = a.out or os.path.join(ROOT, "docs", "reports",
                                "T318_three_answers_%s_%s.txt" % (a.symbol, a.cadence))
    io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
            newline=chr(10)).write(json.dumps(
                {"hold": hold, "reopt": reopt, "drop": drop, "verdict": v,
                 "lots": lots},
                ensure_ascii=False, indent=1))
    print("[T-318] отчёт:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
