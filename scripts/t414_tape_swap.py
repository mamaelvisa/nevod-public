# -*- coding: utf-8 -*-
"""T-414: ТА ЖЕ КАРТОЧКА НА ДВУХ ЛЕНТАХ - СКОЛЬКО В РЕЗУЛЬТАТЕ ОТ БРОКЕРА.

ВОПРОС ОПЕРАТОРА, ДОСЛОВНО: "подозреваю что брокероспецифичность есть, и это
выразится в другой геометрии и доходности - что не катастрофа само по себе,
наоборот было бы странно получить зеркальный результат".

ЧЕМ ЭТО ОТЛИЧАЕТСЯ ОТ ПРЕЖНИХ СРАВНЕНИЙ. BrokerA добавлялась как ВТОРАЯ
КНИГА ИЗДЕРЖЕК поверх ТОЙ ЖЕ ленты. Здесь меняется сама лента: другие тики,
другой спред, другая плотность, тот же рынок. Разница ровно одна - хранилище
тиков, - и это единственный способ отделить рынок от поставщика.

ОБЕ РУКИ СЧИТАЮТСЯ СЕГОДНЯ И ОДНИМ ДРАЙВЕРОМ. Взять записанные в карточке
числа было бы дешевле, но те считал движок версии a7e5872e с грязным
деревом: разница между лентами смешалась бы с разницей между версиями ядра.
Контроль обязан быть построен так же, как рука.

ПОЧЕМУ require_cache=True У ОБЕИХ. Промах кэша на чужой ленте ушёл бы за
данными в MT5 - то есть к НАШЕМУ брокеру - и подменил бы половину опыта, не
сказав ни слова. С этим флагом промах падает громко.

ЗАПУСК:
    python -X utf8 scripts/t414_tape_swap.py --self-test
    python -X utf8 scripts/t414_tape_swap.py --census
    python -X utf8 scripts/t414_tape_swap.py
"""
# netprofit:ok - судит по net_profit_liquidation через verdict_table, net_profit не печатает.
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CARD = "6942bdb4"
CATALOG = os.path.join(ROOT, "run_catalog", "T215_PASSPORT_EURUSD")
SYMBOL = "EURUSD"
DEPOSIT = 90000.0
D_FROM, D_TO = "2022-06-01", "2026-07-15"
OURS = os.path.join(ROOT, "tick_cache")
THEIRS = os.path.join(ROOT, "tick_cache_duka")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T414_tape_swap.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T414_tape_swap.json")


def configure(symbol: str, card: str, catalog: str, theirs: str | None = None, d_from: str | None = None,
              d_to: str | None = None, tag: str = "") -> None:
    """Another leg of the same experiment (28.09: AUDCAD after its feed repair). The EURUSD defaults above stay
    the first leg's record; any other symbol or a tagged run writes T414_tape_swap_<SYM>[_<tag>].* so the first
    leg's report is never overwritten. The window may differ from EURUSD's: AUDCAD's foreign ticks start on
    2022-06-01, so its bars can warm up only from there (no second download for a warm-up)."""
    global CARD, CATALOG, SYMBOL, D_FROM, D_TO, THEIRS, OUT_TXT, OUT_JSON
    CARD, SYMBOL = card, symbol.upper()
    CATALOG = catalog if os.path.isabs(catalog) else os.path.join(ROOT, "run_catalog", catalog)
    THEIRS = theirs or THEIRS
    D_FROM, D_TO = d_from or D_FROM, d_to or D_TO
    if SYMBOL != "EURUSD" or tag:
        stem = "T414_tape_swap_%s%s" % (SYMBOL, "_" + tag if tag else "")
        OUT_TXT = os.path.join(ROOT, "docs", "reports", stem + ".txt")
        OUT_JSON = os.path.join(ROOT, "docs", "reports", stem + ".json")

#: ПРЕДСКАЗАНИЯ ЗАПИСАНЫ ДО ПРОГОНА - docs/tasks.yaml, блок T-414, поле
#: predict. Здесь они повторены в машинном виде, чтобы вердикт выносился
#: арифметикой, а не пересказом по памяти.
FLOOR_RISE_MIN = 0.25           # (4) пол вырастет не менее чем на четверть
RANK_RHO_MIN = 0.6              # (2) порядок ног переносится - нужны 4 ноги


def judge(ctrl: dict, arm: dict) -> list:
    """Вердикт по каждому предсказанию: (номер, текст, факт, сбылось).

    `сбылось` может быть None - "проверить нельзя на этих данных". Это не
    то же самое, что "не сбылось", и смешивать их значит подделывать счёт.
    """
    out = []

    inc_c, inc_a = ctrl["income"], arm["income"]
    d_inc = (inc_a - inc_c) / inc_c if inc_c > 0 else float("nan")
    out.append((1, "доход упадёт на чужой ленте",
                "ликвидация %.0f -> %.0f (%+.1f%%)" % (inc_c, inc_a, 100 * d_inc),
                inc_a < inc_c))

    out.append((2, "порядок ног по доход/пол переносится, rho > %.1f" % RANK_RHO_MIN,
                "НЕ ПРОВЕРЯЕМО одной ногой: rho требует минимум четырёх",
                None))

    cyc_c, cyc_a = ctrl["cycles"], arm["cycles"]
    d_cyc = (cyc_a - cyc_c) / cyc_c if cyc_c > 0 else float("nan")
    out.append((3, "корзин станет меньше В БОЛЬШЕЙ доле, чем денег",
                "корзин %+.1f%% против денег %+.1f%%" % (100 * d_cyc, 100 * d_inc),
                d_cyc < d_inc))

    fl_c, fl_a = ctrl["floor"], arm["floor"]
    d_fl = (fl_a - fl_c) / fl_c if fl_c > 0 else float("nan")
    out.append((4, "пол вырастет не менее чем на %.0f%%" % (100 * FLOOR_RISE_MIN),
                "пол %.0f -> %.0f (%+.1f%%)" % (fl_c, fl_a, 100 * d_fl),
                d_fl >= FLOOR_RISE_MIN))
    return out


def mirror_check(ctrl: dict, arm: dict, tol=0.02) -> tuple:
    """Зеркальный ли результат - и это НЕОЖИДАННОСТЬ, а не успех.

    Записано до прогона: если доход и пол совпали в пределах шума при спреде
    шире в разы, под вопросом наша модель издержек, а не чужая лента. Порог
    в 2% взят от правила проекта "два числа, совпавшие до единицы при разных
    условиях, - подозрение, а не подтверждение".
    """
    def near(a, b):
        return b > 0 and abs(a - b) / b <= tol
    same = near(arm["income"], ctrl["income"]) and near(arm["floor"], ctrl["floor"])
    return same, tol


def _row(metrics: dict, cycles: list) -> dict:
    liq = metrics.get("net_profit_liquidation")
    if liq is None:
        liq = metrics.get("net_profit") or 0.0
    return {"income": float(liq),
            "floor": abs(metrics.get("equity_max_drawdown") or 0.0) or 1.0,
            "cycles": int(metrics.get("cycles") or 0),
            "trades": int(metrics.get("trades") or 0)}


def spread_pad_from_census(path=None, mode="mean") -> float:
    """Насколько чужой спред шире нашего, в пипсах - ИЗ ПЕРЕПИСИ, не на глаз.

    Это ставка руки "наши тики, чужой спред". Она разводит два различия,
    которые иначе слиплись бы в одно: чужая лента шире по спреду И местами
    реже по тикам, и без неё вывод звучал бы "что-то из двух".

    СТАТИСТИКА ВЫБРАНА ПО ТОМУ, КАК ИЗДЕРЖКА НАКАПЛИВАЕТСЯ, а не по
    привычке. Спред платится на КАЖДОМ ордере, значит копится по среднему,
    взвешенному числом тиков, - 0.1743 пипса. Медиана месячных средних даёт
    0.1211, то есть занижает ставку на 44%, и рука со слабой надбавкой
    приписала бы разницу ленте вместо спреда. Обе считаются и обе
    показываются: разница между ними мерит и линейность самого эффекта.
    """
    import statistics as st
    src = path or (OUT_JSON + ".census")
    with open(src, encoding="utf-8") as f:
        c = json.load(f)
    keys = sorted(set(c["robo"]["spread_mean"]) & set(c["duka"]["spread_mean"]))
    if mode == "median":
        r = st.median([c["robo"]["spread_mean"][k] for k in keys])
        d = st.median([c["duka"]["spread_mean"][k] for k in keys])
        return round(d - r, 4)

    def wmean(x):
        n = sum(x["months"][k] for k in keys)
        return sum(x["spread_mean"][k] * x["months"][k] for k in keys) / n
    return round(wmean(c["duka"]) - wmean(c["robo"]), 4)


GRACE_DAYS = 21     # the run reads ticks and bars up to D_TO + 21 days (the grace tail), 28.09 mini


def sign_theirs() -> None:
    """The foreign arm's run slice is signed BEFORE the arm runs (28.09, AUDCAD mini: the data gate refused
    four one-hour feed refusals the merged window's hole list did not carry). The same procedure as T-470:
    t470_history.sign_slice - inherit a signed parent's stamp or ask the feed twice, then stamp, never with
    allow_large. Asking the feed again for AUDCAD hours is the re-fetch the operator approved on 28.09."""
    if os.path.normcase(os.path.abspath(THEIRS)) == os.path.normcase(os.path.abspath(OURS)):
        return
    import t470_history as H
    H.CACHE = THEIRS
    H.VERIFIED_BY = ("T-414 28.09: дыры чужой ленты переспрошены у фида (duka_repair_gaps.py, два прохода); часы, "
                     "по которым фид отдаёт пусто, приняты как пробелы поставщика - разрешение оператора на докачку "
                     "AUDCAD 28.09; крупные дыры не принимаются")
    d0 = dt.datetime.strptime(D_FROM, "%Y-%m-%d").date()
    d1 = dt.datetime.strptime(D_TO, "%Y-%m-%d").date() + dt.timedelta(days=GRACE_DAYS)
    H.sign_slice(SYMBOL, d0, d1)


def one_arm(name: str, cache_dir: str, verbose=True, patch=None) -> dict:
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    import time
    t0 = time.time()
    if verbose:
        print("[T-414] рука %s: лента %s" % (name, os.path.basename(cache_dir)),
              flush=True)
    sink = {}
    metrics = run_fixed_pass(
        RunCatalog(CATALOG), CARD, SYMBOL, DEPOSIT, "none",
        date_from=D_FROM, date_to=D_TO, save=False,
        require_cache=True, cache_dir=cache_dir, sink=sink,
        config_patch=patch)
    el = time.time() - t0
    if verbose:
        print("[T-414] рука %s готова за %.0f с: тиков %s, ликвидация %.2f, "
              "сделок %s" % (name, el, sink.get("tick_count"),
                             metrics.get("net_profit_liquidation"),
                             metrics.get("trades")), flush=True)
    return {"name": name, "cache_dir": cache_dir, "metrics": metrics,
            "cycles": sink.get("cycles") or [],
            "tick_count": sink.get("tick_count"),
            "spread_pad_pips": sink.get("spread_pad_pips"),
            "tick_cache_sha256": sink.get("tick_cache_sha256"),
            "stop_out": sink.get("stop_out"),
            "seconds": round(el, 1)}


def census(verbose=True) -> dict:
    """Перепись обеих лент по месяцам: тиков и спред. Без этого нельзя
    сказать, ЧЕМ ленты отличаются, - только что результат разный."""
    import numpy as np
    import pyarrow.parquet as pq
    from python_bridge import tick_cache
    lo = dt.datetime.strptime(D_FROM, "%Y-%m-%d")
    hi = dt.datetime.strptime(D_TO, "%Y-%m-%d")
    pip = float(tick_cache.load_pip_size(SYMBOL))      # was 1e-4 for EURUSD; a JPY leg would read 100x wide
    out = {}
    for tag, cache in (("robo", OURS), ("duka", THEIRS)):
        path = tick_cache._find_covering_window(SYMBOL, lo, hi, cache)
        if path is None:
            raise SystemExit("[перепись] нет окна для %s в %s" % (tag, cache))
        if verbose:
            print("[перепись] %s: %s" % (tag, os.path.basename(path)), flush=True)
        months, spread_sum, n_tot = {}, {}, 0
        pf = pq.ParquetFile(path)
        for batch in pf.iter_batches(batch_size=2_000_000,
                                     columns=["time", "bid", "ask"]):
            t = batch.column("time").to_numpy(zero_copy_only=False)
            keep = (t >= np.datetime64(lo)) & (t < np.datetime64(hi))
            if not keep.any():
                continue
            t = t[keep]
            bid = batch.column("bid").to_numpy(zero_copy_only=False)[keep]
            ask = batch.column("ask").to_numpy(zero_copy_only=False)[keep]
            sp = (ask - bid) / pip
            key = t.astype("datetime64[M]")
            for k in np.unique(key):
                sel = key == k
                ks = str(k)
                months[ks] = months.get(ks, 0) + int(sel.sum())
                spread_sum[ks] = spread_sum.get(ks, 0.0) + float(sp[sel].sum())
            n_tot += len(t)
        out[tag] = {"path": os.path.basename(path), "ticks": n_tot,
                    "months": months,
                    "spread_mean": {k: spread_sum[k] / months[k] for k in months}}
    return out


def render(arms: list, cen: dict | None) -> str:
    from verdict_table import render as vt
    import provenance
    import gzip
    L = []
    L.append("T-414: ТА ЖЕ КАРТОЧКА НА ДВУХ ЛЕНТАХ")
    L.append(provenance.stamp(
        profile="LAB_MANUAL полный рецепт: своп+комиссия, стоп-аут+обрезка, "
                "0/0 задержка, плечо 1:500",
        units={"тиков контроль": arms[0].get("tick_count"),
               "тиков чужая": arms[-1].get("tick_count"),
               "рук": len(arms), "депозит": int(DEPOSIT)},
        window="%s..%s" % (D_FROM, D_TO),
        source="карточка %s; ленты %s и %s"
               % (CARD, os.path.basename(OURS), os.path.basename(THEIRS))))
    L.append("карточка %s, каталог %s" % (CARD, os.path.basename(CATALOG)))
    L.append("окно %s..%s, депозит %.0f, режим счёта - накопление (ledger_mode none)"
             % (D_FROM, D_TO, DEPOSIT))
    readme = os.path.join(THEIRS, "README.txt")
    if os.path.exists(readme):
        # a mixed cache names its own composition (AUDCAD 28.09: the conversion pair is OUR tape in both arms)
        L.append("СОСТАВ КЭША ЧУЖОЙ РУКИ (%s):" % readme)
        with open(readme, encoding="utf-8-sig") as f:
            L += ["  " + ln.rstrip() for ln in f if ln.strip()]
    L.append("")
    for a in arms:
        L.append("  %-22s тиков %11s, spread_pad %s, прогон %.0f с"
                 % (a["name"], a["tick_count"], a["spread_pad_pips"], a["seconds"]))
    L.append("")

    cards = []
    try:
        import glob as _glob
        with gzip.open(_glob.glob(os.path.join(CATALOG, "%s_*_%s.json.gz" % (SYMBOL, CARD)))[0],
                       "rt", encoding="utf-8") as f:
            cards.append(json.load(f))
    except Exception:                                         # noqa: BLE001
        pass
    rows = [("control", arms[0]["metrics"], arms[0]["cycles"])]
    rows += [(x["name"], x["metrics"], x["cycles"]) for x in arms[1:]]
    L.append(vt(rows, date_to=D_TO, deposit=DEPOSIT,
                title="ПАРНО: одна карточка, одно окно, разные ленты",
                cards=cards))

    c = _row(arms[0]["metrics"], arms[0]["cycles"])
    a = _row(arms[-1]["metrics"], arms[-1]["cycles"])
    L.append("ПРЕДСКАЗАНИЯ, ЗАПИСАННЫЕ ДО ПРОГОНА (docs/tasks.yaml, T-414)")
    hit = miss = skip = 0
    for num, text, fact, ok in judge(c, a):
        mark = "СБЫЛОСЬ " if ok else ("НЕ ПРОВЕРЯЕМО" if ok is None else "МИМО   ")
        if ok is None:
            skip += 1
        elif ok:
            hit += 1
        else:
            miss += 1
        L.append("  (%d) %-52s %s" % (num, text, mark))
        L.append("      %s" % fact)
    L.append("  ИТОГ: сбылось %d, мимо %d, не проверяемо %d" % (hit, miss, skip))
    L.append("")

    same, tol = mirror_check(c, a)
    if same:
        L.append("ЗЕРКАЛО: доход и пол совпали в пределах %.0f%% при спреде, "
                 "который шире в разы." % (100 * tol))
        L.append("Это и было названо неожиданностью ДО опыта: под вопросом наша "
                 "модель издержек,")
        L.append("а не чужая лента.")
    else:
        L.append("ЗЕРКАЛА НЕТ: расхождение больше %.0f%%, ленты дают разный "
                 "результат." % (100 * tol))
    L.append("")

    if cen:
        L.append("ПЕРЕПИСЬ ЛЕНТ НА ТОМ ЖЕ ОКНЕ")
        r, d = cen["robo"], cen["duka"]
        L.append("  тиков: наша %d, чужая %d (%.1f%% от нашей)"
                 % (r["ticks"], d["ticks"], 100.0 * d["ticks"] / max(r["ticks"], 1)))
        keys = sorted(set(r["months"]) & set(d["months"]))
        if keys:
            import statistics as st
            ratios = [d["months"][k] / r["months"][k] for k in keys
                      if r["months"][k]]
            sp_r = st.median([r["spread_mean"][k] for k in keys])
            sp_d = st.median([d["spread_mean"][k] for k in keys])
            L.append("  плотность по месяцам, чужая/наша: медиана %.3f, "
                     "минимум %.3f, максимум %.3f"
                     % (st.median(ratios), min(ratios), max(ratios)))
            L.append("  спред, пипсов (медиана месячных средних): наша %.3f, "
                     "чужая %.3f (в %.2f раза)" % (sp_r, sp_d, sp_d / sp_r))
            worst = sorted(keys, key=lambda k: d["months"][k] / r["months"][k])[:3]
            L.append("  самые редкие месяцы чужой ленты: %s"
                     % ", ".join("%s %.2f" % (k, d["months"][k] / r["months"][k])
                                 for k in worst))
        L.append("")
        L.append("ЧИТАТЬ ТАК: плотность и спред - разница ПОСТАВЩИКА, она тут")
        L.append("нарочно. Цены при этом совпадают до десятых пипса (проверено")
        L.append("почасовыми средними), значит рынок один и тот же.")
    return "\n".join(L) + "\n"


def _selftest() -> int:
    # 1. ПРЕДСКАЗАНИЕ 1: доход упал - сбылось; вырос - мимо.
    c = {"income": 1000.0, "floor": 100.0, "cycles": 100, "trades": 100}
    a = {"income": 800.0, "floor": 150.0, "cycles": 70, "trades": 70}
    j = {x[0]: x[3] for x in judge(c, a)}
    assert j[1] is True, j
    assert j[4] is True, j                      # пол +50% >= 25%

    # 2. ПРЕДСКАЗАНИЕ 3 СРАВНИВАЕТ ДОЛИ, А НЕ ЧИСЛА. Корзин -30%, денег
    #    -20%: корзины упали сильнее - сбылось.
    assert j[3] is True, j
    a2 = dict(a, cycles=90)                     # корзин -10%, денег -20%
    assert {x[0]: x[3] for x in judge(c, a2)}[3] is False

    # 3. ПРЕДСКАЗАНИЕ 2 НЕ ПРОВЕРЯЕМО НА ОДНОЙ НОГЕ - и это НЕ "мимо".
    assert j[2] is None, j

    # 4. ПОЛ РОВНО НА ЧЕТВЕРТЬ - это "не менее", значит сбылось.
    a3 = dict(a, floor=125.0)
    assert {x[0]: x[3] for x in judge(c, a3)}[4] is True
    a4 = dict(a, floor=124.0)
    assert {x[0]: x[3] for x in judge(c, a4)}[4] is False

    # 5. ЗЕРКАЛО ЛОВИТСЯ ТОЛЬКО КОГДА СОВПАЛИ ОБЕ ПОЛОВИНЫ. Совпавший
    #    доход при разъехавшемся поле - это НЕ зеркало.
    assert mirror_check(c, {"income": 1010.0, "floor": 101.0,
                            "cycles": 100, "trades": 100})[0] is True
    assert mirror_check(c, {"income": 1010.0, "floor": 150.0,
                            "cycles": 100, "trades": 100})[0] is False

    # 6. ПОЛ БЕРЁТСЯ ПО МОДУЛЮ И НИКОГДА НЕ НОЛЬ: деление на пол идёт
    #    дальше в таблицу, и ноль уронил бы её вместо ответа.
    r = _row({"net_profit_liquidation": 5.0, "equity_max_drawdown": 0.0}, [])
    assert r["floor"] == 1.0, r
    r = _row({"net_profit_liquidation": 5.0, "equity_max_drawdown": -7.0}, [])
    assert r["floor"] == 7.0, r

    # 7. ДРУГАЯ НОГА НЕ ЗАТИРАЕТ ОТЧЁТ ПЕРВОЙ: свой файл, свой каталог, своё окно (28.09).
    configure("audcad", "90ca23f6", "T215_PASSPORT_AUDCAD", d_from="2022-06-20", tag="mini")
    assert OUT_TXT.endswith("T414_tape_swap_AUDCAD_mini.txt") and SYMBOL == "AUDCAD", OUT_TXT
    assert CATALOG.endswith(os.path.join("run_catalog", "T215_PASSPORT_AUDCAD")) and D_FROM == "2022-06-20"
    assert D_TO == "2026-07-15"                        # not given - the default window end stays

    print("t414_tape_swap: 7 самопроверок пройдено")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--census", action="store_true",
                    help="только перепись лент, без прогонов")
    ap.add_argument("--census-file", default=None,
                    help="готовая перепись из файла, чтобы не считать дважды")
    ap.add_argument("--symbol", default=None, help="другая нога опыта (по умолчанию EURUSD 6942bdb4)")
    ap.add_argument("--card", default=None)
    ap.add_argument("--catalog", default=None, help="каталог карточки, имя в run_catalog/ или путь")
    ap.add_argument("--theirs", default=None, help="кэш чужой ленты")
    ap.add_argument("--from", dest="d_from", default=None)
    ap.add_argument("--to", dest="d_to", default=None)
    ap.add_argument("--tag", default="", help="метка отчёта (mini - мини-прогон на коротком окне)")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    if a.symbol:
        if not (a.card and a.catalog):
            raise SystemExit("--symbol требует --card и --catalog")
        configure(a.symbol, a.card, a.catalog, a.theirs, a.d_from, a.d_to, a.tag)
    elif a.d_from or a.d_to or a.tag:
        configure(SYMBOL, CARD, CATALOG, a.theirs, a.d_from, a.d_to, a.tag)

    if a.census:
        cen = census()
        with open(OUT_JSON + ".census", "w", encoding="utf-8") as f:
            json.dump(cen, f, ensure_ascii=False, indent=1)
        print("перепись: %s" % (OUT_JSON + ".census"))
        return 0

    sign_theirs()
    pad_mean = spread_pad_from_census(mode="mean")
    pad_med = spread_pad_from_census(mode="median")
    print("[T-414] надбавка спреда: по взвешенному среднему %.4f пипса, "
          "по медиане месячных средних %.4f" % (pad_mean, pad_med), flush=True)
    arms = [one_arm("наша лента", OURS),
            one_arm("наша+спред(мед)", OURS, patch={"spread_pad_pips": pad_med}),
            one_arm("наша+спред(сред)", OURS, patch={"spread_pad_pips": pad_mean}),
            one_arm("чужая лента", THEIRS)]
    cen = None
    src = a.census_file or (OUT_JSON + ".census")
    if os.path.exists(src):
        with open(src, encoding="utf-8") as f:
            cen = json.load(f)
    text = render(arms, cen)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"card": CARD, "window": [D_FROM, D_TO], "deposit": DEPOSIT,
                   "arms": [{k: v for k, v in x.items() if k != "cycles"}
                            for x in arms]}, f, ensure_ascii=False, indent=1,
                  default=str)
    # КОРЗИНЫ - ОТДЕЛЬНО И СЖАТО: без них отчёт нельзя пересобрать, не
    # повторив прогон, а повторять прогон ради заголовка - расточительство.
    import gzip as _gz
    with _gz.open(OUT_JSON + ".cycles.gz", "wt", encoding="utf-8") as f:
        json.dump({x["name"]: x["cycles"] for x in arms}, f,
                  ensure_ascii=False, default=str)
    print()
    print(text)
    print("отчёт: %s" % OUT_TXT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
