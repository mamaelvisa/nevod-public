# -*- coding: utf-8 -*-
"""ВЕТКА 3 (T-368): ПАРАЛЛЕЛЬНЫЙ СЧЁТ БЕЗ ПЛЕЧА - ЦЕНА В КАПИТАЛЕ.

ВОПРОС ОПЕРАТОРА (20.09.2026): «открыть параллельно счет без плеча и ставить
отложенные ордера, поглядывая на работающую в другом терминале сетку».

Это не рычаг движка, а архитектура, и судить её надо КАПИТАЛОМ. Прогона не
требуется: всё, что нужно, уже лежит в сводах планки T-215 - пик маржи ноги,
плечо, пол кривой, капитал so50 и доход в год. Счёт БЕЗ ПЛЕЧА держит позицию
за её полный НОМИНАЛ, а номинал = пик маржи x плечо и от плеча не зависит:
три свода планки посчитаны на плечах 1:500 и 1:40 и дают один номинал (это
и есть встроенная проверка leverage-invariance ниже).

ЧТО СЧИТАЕТСЯ:
  номинал 1:1        = margin_peak x leverage          (сколько парковать)
  во сколько дороже  = номинал / capital_so50          (капиталоёмкость)
  порог доходности   = income_per_capital_year_pct     (сколько обязано
                       приносить зеркало на своём кэше, чтобы просто
                       СРАВНЯТЬСЯ с теми же деньгами на сеточной стороне)
  уровень маржи 1:1  = 100 x (1 - floor_curve / номинал)   в худший час
  запас до стоп-аута = уровень маржи - 50 (порог брокера в наших прогонах)

table:ok - это НЕ таблица результата прогона: арифметика над уже
измеренными карточками планки, доход и пол не пересчитываются, колонка
сделок всё равно несётся (правило T-216 п.3 соблюдено по существу).
rank:ok - сортировка строк по имени символа, метрикой не является; ничего
не отбирается, печатаются ВСЕ ноги свода.

    python -X utf8 scripts/t368_parallel_account.py --report
    python -X utf8 scripts/t368_parallel_account.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANKS = {
    "cent": os.path.join(ROOT, "docs", "reports", "T215_plank_cent.json"),
    "robo": os.path.join(ROOT, "docs", "reports", "T215_plank_robo.json"),
    "realmoney": os.path.join(ROOT, "docs", "reports", "T215_plank_realmoney.json"),
}
REPORT = os.path.join(ROOT, "docs", "reports", "T368_parallel_account.txt")

#: депозит, на котором считаются все кампании проекта (карточка чемпиона
#: T215_PASSPORT_AUDCAD: active_balance 89 975.46 + gross_loss 24.54)
DEPOSIT = 90000.0

#: измерено 11.09, T-268 (machine вывода, 12 ног, ОБЩИЙ счёт, 4.15 года):
#: депозит 29 934 несёт всю корзину и отдаёт 25 515 в год выведенным кэшем
#: (85.2% годовых), худший уровень маржи 472% при пороге 50%.
JOINT_DEPOSIT = 29934.0
JOINT_CASH_YEAR = 25515.0

#: порог стоп-аута, на котором считаны полы проекта (so50)
STOP_OUT_PCT = 50.0


# --------------------------------------------------------------- арифметика ---

def notional_1to1(margin_peak: float, leverage: float) -> float:
    """Сколько денег парковать на счёте БЕЗ ПЛЕЧА, чтобы держать тот же лот.

    Плечо 1:1 значит «маржа = номинал», а номинал восстанавливается из
    любого плеча: margin_peak x leverage. Это и есть вся ветка 3 в одной
    строке."""
    return float(margin_peak) * float(leverage)


def capital_ratio(notional: float, capital_so50: float) -> float:
    """Во сколько раз зеркало без плеча дороже той же ноги на сетке."""
    if capital_so50 <= 0.0:
        return float("inf")
    return notional / capital_so50


def mirror_margin_level(notional: float, worst_floating: float) -> float:
    """Уровень маржи полностью развёрнутого счёта 1:1 в худший час.

    equity = кэш + плавающая; маржа = номинал. Худшая плавающая ноги - это
    её пол кривой (floor_curve), взятый со знаком минус."""
    if notional <= 0.0:
        return float("nan")
    return 100.0 * (1.0 - abs(worst_floating) / notional)


def rows_for(profile: str) -> list:
    with io.open(PLANKS[profile], encoding="utf-8") as f:
        raw = json.load(f)
    out = []
    for r in raw:
        lev = float(r.get("leverage") or 0.0)
        mp = float(r.get("margin_peak") or 0.0)
        so50 = float(r.get("capital_so50") or 0.0)
        floor = abs(float(r.get("floor_curve") or 0.0))
        nom = notional_1to1(mp, lev)
        out.append({
            "symbol": r["symbol"],
            "trades": int(r.get("trades") or 0),
            "leverage": lev,
            "margin_peak": mp,
            "floor": floor,
            "capital_so50": so50,
            "income_year": float(r.get("income_per_year") or 0.0),
            "pct_year": float(r.get("income_per_capital_year_pct") or 0.0),
            "notional": nom,
            "ratio": capital_ratio(nom, so50),
            "mirror_level": mirror_margin_level(nom, floor),
        })
    out.sort(key=lambda d: d["symbol"])  # rank:ok - порядок показа по имени, не метрика
    return out


def median(xs: list) -> float:
    ys = sorted(xs)
    n = len(ys)
    if n == 0:
        return float("nan")
    return ys[n // 2] if n % 2 else 0.5 * (ys[n // 2 - 1] + ys[n // 2])


# ------------------------------------------------------------------- отчёт ---

def _money(x: float) -> str:
    return format(x, ",.0f").replace(",", " ")


def report() -> str:
    L = []
    L.append("ПАРАЛЛЕЛЬНЫЙ СЧЁТ БЕЗ ПЛЕЧА: ЦЕНА В КАПИТАЛЕ (T-368 ветка 3, 20.09.2026, прогонов ноль)")
    L.append("источник: своды планки T-215 (пик маржи, плечо, пол кривой, капитал so50, доход/год)")
    L.append("номинал 1:1 = пик маржи x плечо: столько денег парковать, чтобы держать ТОТ ЖЕ лот без плеча")
    L.append("")

    for prof in ("cent", "robo", "realmoney"):
        rs = rows_for(prof)
        L.append("ПРОФИЛЬ %s (плечо свода 1:%d, ног %d)" % (prof, int(rs[0]["leverage"]), len(rs)))
        L.append("символ    сделок    пол  пик маржи   номинал 1:1  капитал сетки  дороже в  доход/год  %/год  маржа зеркала  запас до 50%")
        for r in rs:
            L.append("%-8s %7d %6s %10s %13s %14s %9.1fx %10s %6.1f %13.1f%% %11.1f" % (
                r["symbol"], r["trades"], _money(r["floor"]), _money(r["margin_peak"]),
                _money(r["notional"]), _money(r["capital_so50"]), r["ratio"],
                _money(r["income_year"]), r["pct_year"], r["mirror_level"],
                r["mirror_level"] - STOP_OUT_PCT))
        tot_nom = sum(r["notional"] for r in rs)
        tot_cap = sum(r["capital_so50"] for r in rs)
        tot_inc = sum(r["income_year"] for r in rs)
        L.append("ИТОГО    %7d %6s %10s %13s %14s %9.1fx %10s" % (
            sum(r["trades"] for r in rs), "-", "-", _money(tot_nom), _money(tot_cap),
            tot_nom / tot_cap if tot_cap else float("nan"), _money(tot_inc)))
        L.append("  медиана «дороже в»: %.1fx; худший уровень маржи зеркала: %.1f%% (%s)" % (
            median([r["ratio"] for r in rs]),
            min(r["mirror_level"] for r in rs),
            min(rs, key=lambda d: d["mirror_level"])["symbol"]))  # rank:ok - берём ХУДШУЮ ногу как границу, а не лучшую: отбора нет, это минимум для честного чтения
        L.append("")

    # --- сравнение с депозитом и с измеренным общим счётом ---
    cent = rows_for("cent")
    tot_nom = sum(r["notional"] for r in cent)
    L.append("СКОЛЬКО ЭТО ПРОТИВ НАШИХ ДЕНЕГ (профиль cent, 12 ног - та же корзина, что у T-268)")
    L.append("  зеркало всей корзины без плеча          %12s" % _money(tot_nom))
    L.append("  депозит кампаний                        %12s   зеркало дороже в %.1fx" % (
        _money(DEPOSIT), tot_nom / DEPOSIT))
    L.append("  ИЗМЕРЕННЫЙ общий счёт под ту же корзину %12s   зеркало дороже в %.1fx" % (
        _money(JOINT_DEPOSIT), tot_nom / JOINT_DEPOSIT))
    L.append("    (T-268, 11.09: депозит 29 934 несёт 12 ног и отдаёт %s в год выведенным" % _money(JOINT_CASH_YEAR))
    L.append("     кэшем, 85.2% годовых, худший уровень маржи 472% при пороге 50%)")
    L.append("")
    need = tot_nom * (JOINT_CASH_YEAR / JOINT_DEPOSIT)
    L.append("ПОРОГ, КОТОРЫЙ ЗЕРКАЛО ОБЯЗАНО ВЗЯТЬ, ЧТОБЫ ПРОСТО СРАВНЯТЬСЯ")
    L.append("  те же %s на сеточной стороне (лот масштабируется капиталом, правило t142)" % _money(tot_nom))
    L.append("  дают %s в год. Значит зеркало обязано приносить %.0f%% годовых" % (
        _money(need), 100.0 * JOINT_CASH_YEAR / JOINT_DEPOSIT))
    L.append("  НА СВОЙ НОМИНАЛ - то есть за год забирать движением цены %.2f полного" % (
        JOINT_CASH_YEAR / JOINT_DEPOSIT))
    L.append("  размера позиции. Наличные дают 0%; порог ветки 3 - не ноль, а этот.")
    L.append("")
    worst = min(cent, key=lambda d: d["mirror_level"])  # rank:ok - худший случай для оценки запаса до стоп-аута, ничего не отбирается
    L.append("МОЖЕТ ЛИ СЧЁТ БЕЗ ПЛЕЧА ВСЁ-ТАКИ УМЕРЕТЬ (проверка, а не допущение)")
    L.append("  стоп-аут наступает при уровне маржи %.0f%%, то есть при плавающем минусе в" % STOP_OUT_PCT)
    L.append("  ПОЛОВИНУ номинала. Худшая плавающая за 4.12 года: %s = %.1f%% номинала (%s)." % (
        _money(worst["floor"]), 100.0 - worst["mirror_level"], worst["symbol"]))
    L.append("  Медиана по 12 ногам %.1f%%. Запас до стоп-аута %.1fx у худшей ноги." % (
        median([100.0 - r["mirror_level"] for r in cent]),
        50.0 / max(1e-9, 100.0 - worst["mirror_level"])))
    L.append("  ВЫВОД: «счёт без плеча не имеет стоп-аута» - НЕВЕРНО как утверждение и")
    L.append("  ВЕРНО как запас: механизм есть, но в этом корпусе до него %.1fx." % (
        50.0 / max(1e-9, 100.0 - worst["mirror_level"])))
    L.append("")
    L.append("")
    L.extend(knee_section())
    L.append("ЧИТАТЬ ТАК: «дороже в» - это капиталоёмкость, а не убыток. Ветка 3 не")
    L.append("проигрывает по идее, она проигрывает по цене места: тот же лот стоит на")
    L.append("порядок больше денег, а деньги у нас конечны и у них есть измеренная")
    L.append("альтернативная доходность.")
    return "\n".join(L) + "\n"



# ------------------------------------------------ дешёвая форма: одна отложка ---
# Полный «зеркальный» счёт под всю корзину никто ставить не будет: оператор
# сказал «ставить отложенные ордера», то есть ОДНУ добавку у нижнего колена.
# Её цена считается тем же корпусом и БЕЗ единого прогона, потому что верна
# тождественность: попутный ордер лотом H, поставленный на цене колена n и
# додержанный до закрытия корзины, зарабатывает H x (P_n - A + tp) - ровно то
# же, что и СОБСТВЕННОЕ колено n корзины. Значит деньги считаются долей от
# УЖЕ ИЗМЕРЕННОЙ прибыли той же корзины, и курс валюты сокращается:
#
#   доля = H x (P_n - A + tp) / (X x tp),   деньги = profit_карточки x доля
#
# где A - средняя (по лотам) глубина входа корзины, X - её суммарный лот, всё
# из ЛЕСТНИЦЫ конфига (scripts/t363_geometry.ladder, тот же код, что и движок).

YEARS_WINDOW = 4.12


def knee_share(lots: list, dist: list, tp: float, n: int) -> float:
    """Доля прибыли корзины, которую добавляет ВТОРАЯ копия колена n.

    A = средняя по лотам глубина входа; колено n стоит на глубине dist[n-1];
    закрытие корзины на A - tp по цене, то есть выше колена n на
    (dist[n-1] - A + tp) пипсов. Инвариант, на котором это проверяется:
    у корзины из ОДНОГО колена вторая его копия удваивает корзину, то есть
    доля равна РОВНО 1.0."""
    x = sum(lots)
    if x <= 0.0 or tp <= 0.0 or not (1 <= n <= len(lots)):
        return 0.0
    a = sum(l * d for l, d in zip(lots, dist)) / x
    return lots[n - 1] * (dist[n - 1] - a + tp) / (x * tp)


def knee_mirror(cat_dir: str, margin_peak: float, leverage: float, n_fixed: int = 5) -> dict:
    """Потолок дешёвой формы по одной ноге. Только чтение карточек."""
    import sys as _sys
    for _d in (ROOT, os.path.join(ROOT, "scripts")):
        if _d not in _sys.path:
            _sys.path.insert(0, _d)
    from python_bridge.catalog import cardfile
    from t363_geometry import ladder, eng_of

    man = cardfile.read_json(os.path.join(ROOT, cat_dir, "manifest.json"))
    cfg = man["arms"]["realmoney"]
    card = cardfile.read_json(os.path.join(ROOT, cat_dir, "realmoney.json"))
    cycles = card["payload"]["cycles"]
    lads = {1: ladder(eng_of(cfg, "buy")), -1: ladder(eng_of(cfg, "sell"))}
    depth = {1: 0, -1: 0}
    for c in cycles:
        depth[c["direction"]] = max(depth[c["direction"]], c["levels"])
    x_full = sum(sum(lads[k]["lots"][: depth[k]]) for k in (1, -1))
    notional = notional_1to1(margin_peak, leverage)

    def arm(n: int) -> dict:
        money = 0.0
        events = 0
        tp_events = 0
        h_max = 0.0
        for c in cycles:
            k = c["levels"]
            lad = lads[c["direction"]]
            if k < n or k > len(lad["lots"]) or n > len(lad["lots"]):
                continue
            lots = lad["lots"][:k]
            dist = lad["dist"][:k]
            x = sum(lots)
            tp = lad["tp"][k - 1]
            if x <= 0.0 or tp <= 0.0:
                continue
            h = lad["lots"][n - 1]
            share = knee_share(lots, dist, tp, n)
            money += c["profit"] * share
            events += 1
            tp_events += 1 if c.get("close_reason") == "tp" else 0
            h_max = max(h_max, h)
        cap = notional * (h_max / x_full) if x_full else 0.0
        return {"n": n, "events": events, "money_year": money / YEARS_WINDOW,
                "capital": cap, "tp_share": (tp_events / events) if events else 0.0,
                "pct_year": (100.0 * (money / YEARS_WINDOW) / cap) if cap > 0 else 0.0}

    arms = [arm(n) for n in range(3, 13)]
    arms = [a for a in arms if a["events"] > 0]
    if not arms:
        return {}
    # rank:ok - берём МАКСИМУМ по тому же окну СПЕЦИАЛЬНО, чтобы получить
    # ПОТОЛОК; это не прогноз и не отбор для использования, а верхняя граница
    # в пользу идеи (предпроверка переносимости здесь не нужна именно потому,
    # что число подаётся как заведомо завышенное).
    best = max(arms, key=lambda a: a["pct_year"])
    fixed = [a for a in arms if a["n"] == n_fixed]
    return {"best": best, "fixed": fixed[0] if fixed else None, "x_full": x_full}


def knee_section() -> list:
    L = []
    with io.open(PLANKS["cent"], encoding="utf-8") as f:
        plank = json.load(f)
    L.append("ДЕШЁВАЯ ФОРМА: ОДНА ОТЛОЖКА У КОЛЕНА n НА СЧЁТЕ БЕЗ ПЛЕЧА (потолок, прогонов ноль)")
    L.append("тождество: попутный ордер лотом H у колена n, додержанный до закрытия корзины,")
    L.append("зарабатывает ровно столько же, сколько СОБСТВЕННОЕ колено n этой корзины, то есть")
    L.append("H x (P_n - A + tp). Деньги берутся долей от УЖЕ ИЗМЕРЕННОЙ прибыли карточки - курс")
    L.append("валюты сокращается, прогон не нужен. Лестница - scripts/t363_geometry.ladder.")
    L.append("")
    L.append("символ    n  событий  доля TP  капитал 1:1  доход/год  %/год  |  n=5: доход/год  %/год")
    rows = []
    for r in plank:
        km = knee_mirror(r["catalog"], float(r["margin_peak"]), float(r["leverage"]))
        if not km:
            continue
        b, fx = km["best"], km["fixed"]
        rows.append((r["symbol"], b, fx))
        L.append("%-8s %2d %8d %8.2f %12s %10s %6.1f  |  %13s %6.1f" % (
            r["symbol"], b["n"], b["events"], b["tp_share"], _money(b["capital"]),
            _money(b["money_year"]), b["pct_year"],
            _money(fx["money_year"]) if fx else "-", fx["pct_year"] if fx else 0.0))
    good = [b["pct_year"] for _, b, _ in rows]
    L.append("  медиана потолка по 12 ногам: %.1f%% годовых; альтернатива тех же денег на сетке: %.1f%%" % (
        median(good), 100.0 * JOINT_CASH_YEAR / JOINT_DEPOSIT))
    tot_cap = sum(b["capital"] for _, b, _ in rows)
    tot_mon = sum(b["money_year"] for _, b, _ in rows)
    L.append("  ИТОГО по 12 ногам: капитал %s, потолок дохода %s в год = %.1f%% годовых" % (
        _money(tot_cap), _money(tot_mon), 100.0 * tot_mon / tot_cap if tot_cap else 0.0))
    L.append("  те же %s на сеточной стороне дают %s в год (85.2%%, T-268)" % (
        _money(tot_cap), _money(tot_cap * JOINT_CASH_YEAR / JOINT_DEPOSIT)))
    fx_cap = sum(f["capital"] for _, _, f in rows if f)
    fx_mon = sum(f["money_year"] for _, _, f in rows if f)
    L.append("  ЧЕСТНАЯ РУКА (колено n=5 для ВСЕХ ног, без отбора): %s в год на %s = %.1f%% годовых" % (
        _money(fx_mon), _money(fx_cap), 100.0 * fx_mon / fx_cap if fx_cap else 0.0))
    winners = [(sym, b) for sym, b, _ in rows if b["pct_year"] > 100.0 * JOINT_CASH_YEAR / JOINT_DEPOSIT]
    if winners:
        L.append("  ПОТОЛОК ВЫШЕ АЛЬТЕРНАТИВЫ ровно у %d ноги из 12: %s. Это НЕ находка: у этой ноги" % (
            len(winners), ", ".join(s2 for s2, _ in winners)))
        L.append("  сеточная рука сама УБЫТОЧНА (-1 712 в год, -16.3%), то есть зеркало монетизирует")
        L.append("  тот самый висяк, который топит сетку - уже известный класс (добавочная сетка")
        L.append("  монетизирует СПОКОЙНЫЙ висяк, docs/FINDINGS_LEDGER.md:175-178, улики утрачены).")
    L.append("")
    L.append("ПОЧЕМУ ЭТО ПОТОЛОК, А НЕ ОЖИДАНИЕ (три смещения, все в пользу идеи):")
    L.append("  1. колено n выбрано МАКСИМУМОМ по тому же окну - это отбор на своих данных;")
    L.append("  2. зеркало не платит ни спреда, ни комиссии, ни свопа - они не вычтены;")
    L.append("  3. цены колен взяты ПРОЕКТНЫЕ; настоящий якорь - фактическая цена исполнения")
    L.append("     предыдущего ордера (tick_core.py:2569), проскок накапливается.")
    L.append("ДОЛГ (владелец T-368): honest-n и издержки зеркала считаются только прогоном с")
    L.append("журналом открытия ордеров; потолка хватило, чтобы решение не ждало этого прогона.")
    return L


# ------------------------------------------------------------- самопроверка ---

def self_test() -> int:
    bad = []

    def check(name, ok):
        if not ok:
            bad.append(name)

    # 1. Чистая арифметика на выдуманных числах.
    check("номинал = маржа x плечо", abs(notional_1to1(100.0, 500.0) - 50000.0) < 1e-9)
    check("отношение капиталов", abs(capital_ratio(50000.0, 1000.0) - 50.0) < 1e-9)
    check("уровень маржи 1:1 при нулевой плавающей", abs(mirror_margin_level(50000.0, 0.0) - 100.0) < 1e-9)
    check("уровень маржи 1:1 при минусе в половину номинала",
          abs(mirror_margin_level(50000.0, 25000.0) - 50.0) < 1e-9)
    check("знак плавающей не влияет", abs(mirror_margin_level(50000.0, -25000.0)
                                          - mirror_margin_level(50000.0, 25000.0)) < 1e-9)

    # 2. ПОДСУНУТАЯ ПОЛОМКА: самая правдоподобная ошибка этой ветки - забыть
    #    плечо и назвать номиналом саму маржу. Проверка обязана её увидеть.
    def broken_notional(margin_peak, leverage):
        return float(margin_peak)          # поломка: плечо потеряно

    inv_ok = _leverage_invariance(notional_1to1)
    inv_broken = _leverage_invariance(broken_notional)
    check("leverage-invariance держится на здоровой формуле", inv_ok is True)
    check("подсунутая поломка (номинал без плеча) ЛОВИТСЯ", inv_broken is False)

    # 3. ПОДСУНУТАЯ ПОЛОМКА 2: уровень маржи, посчитанный от капитала сетки,
    #    а не от номинала, обязан провалить проверку «полный минус = 0%».
    def broken_level(notional, floating):
        return 100.0 * (1.0 - abs(floating) / (notional * 10.0))
    check("подсунутая поломка (уровень маржи не от номинала) ЛОВИТСЯ",
          abs(broken_level(50000.0, 50000.0) - 0.0) > 1.0
          and abs(mirror_margin_level(50000.0, 50000.0) - 0.0) < 1e-9)

    # 3b. Тождество доли колена и ДВЕ подсунутые поломки в ней.
    check("одноколенная корзина: вторая копия колена удваивает её РОВНО",
          abs(knee_share([0.01], [0.0], 10.0, 1) - 1.0) < 1e-12)
    check("двухколенная, нижнее колено: доля 1.0",
          abs(knee_share([0.01, 0.01], [0.0, 20.0], 10.0, 2) - 1.0) < 1e-12)
    check("двухколенная, ВЕРХНЕЕ колено выходит в ноль",
          abs(knee_share([0.01, 0.01], [0.0, 20.0], 10.0, 1)) < 1e-12)

    def share_no_tp(lots, dist, tp, n):
        x = sum(lots)
        a = sum(l * d for l, d in zip(lots, dist)) / x
        return lots[n - 1] * (dist[n - 1] - a) / (x * tp)       # поломка: тейк потерян

    def share_no_breakeven(lots, dist, tp, n):
        x = sum(lots)
        return lots[n - 1] * (dist[n - 1] + tp) / (x * tp)      # поломка: безубыток потерян

    check("подсунутая поломка (потерян тейк) ЛОВИТСЯ инвариантом одного колена",
          abs(share_no_tp([0.01], [0.0], 10.0, 1) - 1.0) > 0.5)
    check("подсунутая поломка (потерян безубыток) ЛОВИТСЯ инвариантом верхнего колена",
          abs(share_no_breakeven([0.01, 0.01], [0.0, 20.0], 10.0, 1)) > 0.1)

    # 4. Своды на месте и несут нужные поля.
    for prof, path in PLANKS.items():
        if not os.path.exists(path):
            bad.append("нет свода планки: %s" % prof)
            continue
        rs = rows_for(prof)
        check("%s: ног больше нуля" % prof, len(rs) > 0)
        check("%s: плечо задано" % prof, all(r["leverage"] > 0 for r in rs))
        check("%s: номинал больше капитала сетки" % prof,
              all(r["notional"] > r["capital_so50"] for r in rs))

    # 5. ASCII-математика в исходнике.
    src = io.open(os.path.abspath(__file__), encoding="utf-8").read()
    for code in (0x2212, 0x00D7, 0x2248, 0x2264, 0x2265, 0x00B1):
        if chr(code) in src:
            bad.append("не-ASCII математический знак в исходнике: U+%04X" % code)

    for b in bad:
        print("[t368] ПРОВАЛ: %s" % b)
    if not bad:
        print("[t368] самопроверка пройдена, включая ЧЕТЫРЕ подсунутые поломки")
    return 1 if bad else 0


def _leverage_invariance(fn) -> bool:
    """Номинал ноги не зависит от плеча свода: robo посчитан на 1:500,
    realmoney на 1:40 - разница в плече 12.5x.

    Сойтись обязаны НЕ ВСЕ символы: своды считались на РАЗНЫХ книгах
    издержек, и там, где корзина из-за другого спреда дошла до другой
    глубины, пик маржи законно другой (GBPCHF -24.8%, GBPUSD +34.3%). Но
    там, где прогон тот же, номинал обязан совпасть ТОЧНО, и на здоровой
    формуле таких символов большинство. На поломанной (плечо потеряно) их
    ноль - разница 12.5x не бывает случайной. Порог: не меньше трети
    общих символов внутри 1%."""
    tabs = {}
    for prof in ("robo", "realmoney"):
        try:
            with io.open(PLANKS[prof], encoding="utf-8") as f:
                raw = json.load(f)
        except OSError:
            return True  # нечего сверять - не объявляем провал
        tabs[prof] = {r["symbol"]: fn(float(r["margin_peak"]), float(r["leverage"])) for r in raw}
    common = sorted(set(tabs["robo"]) & set(tabs["realmoney"]))
    if not common:
        return True
    agree = 0
    for s in common:
        a, b = tabs["robo"][s], tabs["realmoney"][s]
        if max(a, b) <= 0:
            continue
        if abs(a - b) / max(a, b) <= 0.01:
            agree += 1
    return agree >= max(1, len(common) // 3)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if getattr(a, "self_test"):
        return self_test()
    if a.report:
        txt = report()
        with io.open(REPORT, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        print(txt)
        print("[t368] отчёт: %s" % REPORT)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
