# -*- coding: utf-8 -*-
"""T-286: снятие капиталоедов из корзины при РАВНОМ капитале.

ВОПРОС ОПЕРАТОРА (12.09): не лучше ли убрать аутсайдеров по доходу и нарастить лот
чемпионам. Честное сравнение идёт при РАВНОМ капитале, иначе это сравнение размеров
ставки, а не состава.

ЧТО ЗДЕСЬ СЧИТАЕТСЯ И ПОЧЕМУ ЭТО ДЁШЕВО. Совместный пол корзины - это худший час СУММЫ
часовых кривых плюс половина пиковой маржи, с запасом 1.25 (та же формула, что у планки,
t268_mutual_aid.joint_capital). Кривые уже посчитаны четырёхлетними прогонами T215, и
11.09 сведение кривых сошлось с настоящим общим счётом (portfolio.py) до единицы. Значит
калибровка лота НЕ требует фермы: пол линеен по лоту (кап лота у нас коэффициент от базы,
множитель мартингейла тоже, ворота свободной маржи в одиночном пути выключены), поэтому
множитель k = пол(A) / пол(B) берётся делением, а не поиском.

table:ok - таблица здесь ПООКОННАЯ и парная (A против B на одном окне), а не сравнение
рук одной карточки; verdict_table.render устроен вокруг метрик карточки (ликвидация,
терминал, возраст открытой корзины), которых у оконного среза кривой нет. Три требования
конституции выполнены явно: парный счёт по окнам, разложение на числитель и знаменатель,
колонка сделок.

ЧТО ОТВЕЧЕНО 16.09. Снятие САМО ПО СЕБЕ проигрывает на всех трёх книгах (-25.7%,
-24.3%, -36.6% выведенных денег): освободившийся пол просто простаивает, потому что
шаг объёма у брокера с 0.01 даёт ровно +100% и всей корзине его не поднять. Деньги
приносит ПОВТОРНОЕ ВЛОЖЕНИЕ освободившегося пола в ЧАСТЬ ног (--reinvest), и вот оно
даёт +6.8% robo, +17.1% cent, +8.8% alfa - но это выбор и замер на одной ленте.
ЧЕСТНЫЙ СУД (--holdout) переворачивает картину: доля траты - не склон, а ОБРЫВ, и его
место разное у каждой книги (robo лучшая доля 50%, cent 75%, alfa 100%). На robo доля
75% убивает корзину 05.08.2024 - выведено 0. Обрыв оказался НОГОЙ, а не суммой: тот же
100% с запретом поднимать EURCHF (--no-lift) доживает и даёт +15.5%.

    python -X utf8 scripts/t286_basket_trim.py --calibrate --profile robo --drop EURCHF,GBPCHF,CADCHF
    python -X utf8 scripts/t286_basket_trim.py --calibrate --profile robo --drop ... --reinvest
    python -X utf8 scripts/t286_basket_trim.py --calibrate --profile robo --drop ... --holdout --share 0.25,0.5,1.0
    python -X utf8 scripts/t286_basket_trim.py --self-test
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

DROP = ("EURCHF", "GBPCHF", "CADCHF")   # ОТРИЦАТЕЛЬНЫЙ ВКЛАД в корзину robo (T-272)
# Прежний зашитый список - EURGBP и AUDNZD - выбирался по доход/пол(p90) и ОПРОВЕРГНУТ
# замером вклада 16.09: на robo обе эти ноги дают +0.616 и +0.677 пп доходности корзины,
# то есть снятие их било бы по полезным ногам. Список зависит от КНИГИ и идёт через --drop.
LOT_STEP = 0.01                  # шаг объёма у брокера; чемпионы стоят на минимуме
TIE_PCT = 1.0                    # полоса ничьей парного суда, проценты



def _rule_label() -> str:
    """Правило денег для шапки отчёта - общее с машиной вывода (T-457)."""
    from t268_mutual_aid import rule_label
    return rule_label()

def window_floor(legs, lo, hi, k=1.0):
    """(пол, худшая плавающая, пиковая маржа) на окне [lo, hi) по формуле планки:
    (|worst floating| + peak margin / 2) * 1.25, всё умножено на лот k."""
    idx = {s: {e: (fl, mg) for e, fl, mg in v["hours"] if lo <= e < hi}
           for s, v in legs.items()}
    all_e = sorted({e for v in idx.values() for e in v})
    worst, mg_peak = 0.0, 0.0
    for e in all_e:
        fl = sum(idx[s][e][0] for s in idx if e in idx[s])
        mg = sum(idx[s][e][1] for s in idx if e in idx[s])
        worst = min(worst, fl)
        mg_peak = max(mg_peak, mg)
    return ((abs(worst) + mg_peak / 2.0) * 1.25 * k, worst * k, mg_peak * k)


def window_income(legs, lo, hi, k=1.0):
    """(доход, сделок) - закрытая прибыль циклов, закрывшихся внутри окна."""
    inc, n = 0.0, 0
    for v in legs.values():
        for t, p in v["cycles"]:
            if lo <= t < hi:
                inc += p * k
                n += 1
    return (inc, n)


def months(lo, hi):
    """Границы календарных месяцев, покрывающих [lo, hi)."""
    a = dt.datetime.utcfromtimestamp(lo).replace(day=1, hour=0, minute=0, second=0,
                                                 microsecond=0)
    out = []
    while a.replace(tzinfo=dt.timezone.utc).timestamp() < hi:
        b = (a.replace(day=28) + dt.timedelta(days=5)).replace(day=1)
        out.append((int(a.replace(tzinfo=dt.timezone.utc).timestamp()),
                    int(b.replace(tzinfo=dt.timezone.utc).timestamp()),
                    a.strftime("%Y-%m")))
        a = b
    return out


def min_lot_base(profile, syms):
    """Минимальная база объёма среди чемпионов - её и пришлось бы поднимать."""
    try:
        import t215_realmoney as rm
        rm.set_profile(profile)
        from python_bridge.catalog import cardfile
        out = []
        for s in syms:
            eff = rm.champion_of(s)
            if not eff or not eff.get("source"):
                continue
            cfg = cardfile.read_json(cardfile.resolve(eff["source"]))["config"]
            for key in ("lots_base_buy", "lots_base_sell"):
                if cfg.get(key):
                    out.append(float(cfg[key]))
        return min(out) if out else 0.0
    except Exception:                                          # noqa: BLE001
        return 0.0


def calibrate(profile="cent", drop=None, symbols=None):
    """Калибровка лота для руки B.

    СПИСОК СНЯТИЯ ПРИХОДИТ СНАРУЖИ (16.09). Зашитый DROP - EURGBP и AUDNZD - выбран
    по доход/пол(p90), и замер T-272 того же дня эту пару ОПРОВЕРГ: по вкладу в
    корзину на робо обе ПОЛОЖИТЕЛЬНЫ (+0.616 и +0.677), а отрицательны франковые
    кроссы. Снимать их значило бы мерить снятие ПОЛЕЗНЫХ ног.
    """
    import t268_mutual_aid as m
    legs = m.load_legs(profile=profile)
    if symbols:
        # КНИГА ТОГО ДНЯ (T-457): отчёты 13-16.09 считались на книге из 12 ног, а
        # сегодня в ней 16; без фильтра пересчёт мерил бы уже другую корзину
        legs = {s: v for s, v in legs.items() if s in set(symbols)}
    cut = set(drop) if drop else set(DROP)
    A = dict(legs)
    B = {s: v for s, v in legs.items() if s not in cut}
    fa, fb = m.joint_capital(A), m.joint_capital(B)
    k_need = fa / fb if fb else 0.0
    # ШАГ ОБЪЁМА: чемпионы стоят на минимальном лоте, поэтому "поднять лот" - величина
    # не плавная. Следующий представимый множитель = (lots + step) / lots.
    base = min_lot_base(profile, sorted(A))
    k_next = (base + LOT_STEP) / base if base else 0.0
    return {"profile": profile, "legs_a": sorted(A), "legs_b": sorted(B),
            "floor_a": fa, "floor_b": fb, "k_need": k_need,
            "lots_base": base, "k_next": k_next,
            "floor_b_at_k_next": fb * k_next,
            "capital_freed": fa - fb, "capital_freed_pct": 100.0 * (fa - fb) / fa,
            "legs": legs}


def scaled(legs, k):
    """Нога при ДРУГОМ лоте: плавающая, маржа и прибыль циклов множатся на k.

    ДОПУЩЕНИЕ НАЗВАНО И ЧАСТИЧНО ОПРОВЕРГНУТО 16.09 ЧТЕНИЕМ ДВИЖКА. Линейны маржа
    (hedged_margin.py:41-68, однородна первой степени по лотам), издержки
    (costs.py:195-205) и ПОЛНАЯ глубокая корзина: с восьмого колена и на сумме
    пятнадцати ровно 2x. Но ПООРДЕРНО удвоение ломается округлением: лот колена
    нормализуется к 0.01 в самом конце (tick_core.py:633-646), и при базе 0.01 квант
    равен базе, поэтому лестница квантуется целыми кратными, а при базе 0.02 -
    полукратными. На дефолтах движка (multi_lots_factor 1.4, max_lot 8.0) расходятся
    4 колена из 15, накопленный объём МЕЛКОЙ корзины до +16.7% СВЕРХ 2x на глубинах
    3-7, а лот-взвешенная средняя (база TP, take_profit.py:44-49) съезжает до 0.14
    шага сетки - то есть закрытие идёт по другой цене, и траектория не масштабируется,
    а МЕНЯЕТСЯ. Непропорционально хотя бы одно колено у 74.2% конфигов полосы сэмплера.

    КУДА СМЕЩАЕТ ОШИБКА, И ПОЭТОМУ ВЫВОДЫ T-286 ЧИТАЮТСЯ ТАК. Мелкая корзина у
    настоящего лота 0.02 ТЯЖЕЛЕЕ, чем даёт это умножение, значит пол руки B ЗАНИЖЕН,
    значит обрыв в жизни наступает РАНЬШЕ измеренного, а плюсы (+15.5%, +23.2%,
    +20.8%) - верхняя оценка, а не нижняя.

    Чего линейность НЕ переносит отдельно: депозит остаётся прежним, при поднятом лоте
    уровень маржи падает вдвое, и это проверяет машина вывода (у неё есть стоп-аут), а
    не формула пола. Ворота свободной маржи в одиночном пути ВЫКЛЮЧЕНЫ
    (tick_core.py:417-422, 1690-1691), поэтому здесь лестницу не обрежет ничто, а
    настоящий брокер при том же депозите обрезал бы - класс UNVERIFIED, владелец T-328.
    """
    if k == 1.0:
        return dict(legs)
    out = {}
    for s, v in legs.items():
        out[s] = {"hours": [(e, fl * k, mg * k) for e, fl, mg in v["hours"]],
                  "cycles": [(t, pr * k) for t, pr in v["cycles"]]}
        for extra in v:
            if extra not in out[s]:
                out[s][extra] = v[extra]
    return out


def reinvest(legs, cut, tol=0.05, share=1.0, no_lift=()):
    """Освободившийся капитал вкладывается в ЧАСТЬ ног, а не во все сразу.

    ЗАЧЕМ. Снятие капиталоедов освобождает 15-49% пола, но шаг объёма у брокера с 0.01
    даёт РОВНО +100%: поднять лот всей корзине можно только если освободилась почти
    половина. Подъём же ОДНОЙ ноги стоит только её собственную прибавку к совместному
    полу - и она заметно меньше, потому что полы ног не совпадают во времени.

    ЖАДНЫЙ ВЫБОР по приросту дохода на единицу прироста пола; пол каждый раз считается
    ЗАНОВО по совместной кривой (сумма не аддитивна, вычитать нельзя). Бюджет - пол
    корзины A с допуском приёмки.
    """
    import t268_mutual_aid as m
    A = dict(legs)
    B = {s: v for s, v in legs.items() if s not in cut}
    # ДОЛЯ ОСВОБОДИВШЕГОСЯ, КОТОРУЮ ВООБЩЕ ПОЗВОЛЕНО ТРАТИТЬ. share=1.0 - потратить
    # всё; замер 16.09 показал, что это ставит корзину на грань и на robo убивает её.
    fa, fb = m.joint_capital(A) * (1.0 + tol), m.joint_capital(B)
    budget = fb + share * (fa - fb)
    lots = {s: 1.0 for s in B}
    steps, floor_now = [], m.joint_capital(B)
    while True:
        best = None
        for s in sorted(B):
            if lots[s] != 1.0 or s in no_lift:
                continue
            trial = dict(lots)
            trial[s] = 2.0
            cand = {x: scaled({x: B[x]}, trial[x])[x] for x in B}
            f = m.joint_capital(cand)
            if f > budget:
                continue
            gain = sum(pr for _t, pr in B[s]["cycles"])      # доход ноги за всю ленту
            cost = f - floor_now
            score = gain / cost if cost > 0 else float("inf")
            if best is None or score > best["score"]:
                best = {"sym": s, "floor": f, "gain": gain, "cost": cost, "score": score}
        if best is None:
            break
        lots[best["sym"]] = 2.0
        floor_now = best["floor"]
        steps.append(best)
    lifted = {x: scaled({x: B[x]}, lots[x])[x] for x in B}
    return {"lots": lots, "steps": steps, "floor": floor_now, "budget": budget,
            "legs_lifted": sorted(s for s in lots if lots[s] > 1.0),
            "basket": lifted}


def slice_legs(legs, lo, hi):
    """Ноги, обрезанные окном [lo, hi): и часовая кривая, и циклы."""
    out = {}
    for s, v in legs.items():
        h = [(e, fl, mg) for e, fl, mg in v["hours"] if lo <= e < hi]
        if not h:
            continue
        out[s] = {"hours": h, "cycles": [(t, pr) for t, pr in v["cycles"] if lo <= t < hi]}
    return out


def contributions(legs):
    """Вклад ноги = доходность корзины МИНУС доходность корзины без неё (T-272)."""
    import t268_mutual_aid as m
    def y(d):
        if not d:
            return 0.0
        cap = m.joint_capital(d)
        inc = sum(pr for v in d.values() for _t, pr in v["cycles"])
        lo = min(v["hours"][0][0] for v in d.values())
        hi = max(v["hours"][-1][0] for v in d.values())
        yrs = max((hi - lo) / (365.25 * 86400), 1e-9)
        return 100.0 * inc / cap / yrs if cap else 0.0
    base = y(legs)
    return {s: base - y({x: v for x, v in legs.items() if x != s}) for s in legs}


def holdout(legs, tol=0.05, share=1.0, no_lift=(), flip=False):
    """ЧЕСТНЫЙ СУД РЫЧАГА: состав и подъёмы выбираются на ПЕРВОЙ половине ленты,
    деньги считаются на ВТОРОЙ. Выбор на той же ленте, где идёт замер, - это не
    результат, а описание корпуса (T-271, 16.09).

    Капитал обеим рукам назначается ОДИН и по ПЕРВОЙ половине: в жизни он назначается
    до того, как вторая половина случилась.

    flip=True - ОБРАТНОЕ НАПРАВЛЕНИЕ разбиения (CLAUDE.md: вывод на половинах сообщается
    в ОБЕИХ): состав, подъёмы и капитал берутся со ВТОРОЙ половины, деньги считаются на
    ПЕРВОЙ. Половина с кризисом (05.08.2024) меняется ролью: из судейской становится
    той, по которой назначен депозит (T-491, строка 41 красной команды, 29.09).
    """
    import t268_mutual_aid as m
    lo = min(v["hours"][0][0] for v in legs.values())
    hi = max(v["hours"][-1][0] for v in legs.values()) + 3600
    mid = lo + (hi - lo) // 2
    tr, te = slice_legs(legs, lo, mid), slice_legs(legs, mid, hi)
    if flip:
        tr, te = te, tr
    contrib = contributions(tr)
    cut = tuple(sorted(s for s, c in contrib.items() if c < 0))
    ri = reinvest(tr, cut, tol=tol, share=share, no_lift=no_lift) if cut else None
    lots = ri["lots"] if ri else {s: 1.0 for s in tr}
    cap = m.joint_capital(tr)                       # пол руки A по ПЕРВОЙ половине
    lifted = {x: scaled({x: te[x]}, lots.get(x, 1.0))[x] for x in te if x not in cut}
    wa = m.withdrawal_machine(te, cap)
    wb = m.withdrawal_machine(lifted, cap)
    return {"cut": cut, "contrib": contrib, "lots": lots, "capital": cap, "share": share,
            "flip": bool(flip),
            "lifted": sorted(s for s in lots if lots[s] > 1.0),
            "a": wa, "b": wb,
            "delta_pct": (100.0 * (wb["cash_per_year"] - wa["cash_per_year"])
                          / wa["cash_per_year"]) if wa["cash_per_year"] else 0.0}


def paired(legs, drop, k):
    """Парный суд по календарным месяцам: доход, пол, отношение, сделки у обеих корзин."""
    A = dict(legs)
    B = {s: v for s, v in legs.items() if s not in drop}
    lo = min(v["hours"][0][0] for v in legs.values())
    hi = max(v["hours"][-1][0] for v in legs.values()) + 3600
    rows = []
    for a, b, name in months(lo, hi):
        fa, wa, ma = window_floor(A, a, b, 1.0)
        fb, wb, mb = window_floor(B, a, b, k)
        ia, ta = window_income(A, a, b, 1.0)
        ib, tb = window_income(B, a, b, k)
        if fa <= 0 or fb <= 0:
            continue
        rows.append({"window": name, "inc_a": ia, "inc_b": ib, "floor_a": fa,
                     "floor_b": fb, "trades_a": ta, "trades_b": tb,
                     "ratio_a": ia / fa, "ratio_b": ib / fb})
    return rows


def verdict(rows, tie_pct=TIE_PCT):
    won = lost = tied = 0
    inc_won = inc_lost = fl_won = fl_lost = 0
    for r in rows:
        base = abs(r["ratio_a"]) or 1e-12
        d = 100.0 * (r["ratio_b"] - r["ratio_a"]) / base
        if d > tie_pct:
            won += 1
        elif d < -tie_pct:
            lost += 1
        else:
            tied += 1
        if r["inc_b"] > r["inc_a"]:
            inc_won += 1
        elif r["inc_b"] < r["inc_a"]:
            inc_lost += 1
        if r["floor_b"] < r["floor_a"]:
            fl_won += 1
        elif r["floor_b"] > r["floor_a"]:
            fl_lost += 1
    return {"n": len(rows), "won": won, "lost": lost, "tied": tied,
            "inc_won": inc_won, "inc_lost": inc_lost,
            "floor_won": fl_won, "floor_lost": fl_lost}


def header(c, cut=DROP):
    """Шапка отчёта: заголовок, ПРОИСХОЖДЕНИЕ (T-279: без него свежий вывод FINDINGS ссылаться на
    отчёт не может), состав рук. Первые восемь строк - это то, что читает сверка."""
    import provenance
    return ["T-286: СНЯТИЕ КАПИТАЛОЕДОВ ПРИ РАВНОМ КАПИТАЛЕ (профиль %s)" % c["profile"],
            provenance.stamp(profile=c["profile"], units=c.get("units") or {},
                             window=c.get("window") or "",
                             source="часовые кривые и циклы ног (t268.load_legs)"),
            "A = %d ног как есть; B = A без %s (%d ног)" % (
                len(c["legs_a"]), " и ".join(cut), len(c["legs_b"]))]


def render(c, rows, v, cash, cut=DROP):
    L = header(c, cut) + [
         "",
         "КАЛИБРОВКА ЛОТА (совместный пол, формула планки):",
         "  пол A            %10.1f" % c["floor_a"],
         "  пол B            %10.1f" % c["floor_b"],
         "  освободилось     %10.1f  (%.2f%% капитала A)" % (
             c["capital_freed"], c["capital_freed_pct"]),
         "  нужный множитель %10.4f  (чтобы пол B догнал пол A)" % c["k_need"],
         "  база объёма      %10.2f лота у чемпионов; шаг брокера %.2f" % (
             c["lots_base"], LOT_STEP),
         "  ближайший представимый множитель %.2f -> пол B станет %.1f" % (
             c["k_next"], c["floor_b_at_k_next"]),
         ""]
    within = abs(c["floor_b_at_k_next"] / c["floor_a"] - 1.0) <= 0.05
    if within:
        L += ["РАВНЫЙ КАПИТАЛ ДОСТИГНУТ ПОДЪЁМОМ ЛОТА (приёмка просит 5%):",
              "  нужен множитель %.4f, брокер даёт %.2f, и пол B при нём %.0f против %.0f"
              % (c["k_need"], c["k_next"], c["floor_b_at_k_next"], c["floor_a"]),
              "  расхождение полов %+.2f%% - внутри допуска, поэтому дальше рука B идёт"
              % (100.0 * (c["floor_b_at_k_next"] / c["floor_a"] - 1.0)),
              "  С ПОДНЯТЫМ ЛОТОМ %.2f -> %.2f, а не при равном." % (
                  c["lots_base"], c["lots_base"] * c["k_next"]), ""]
    elif c["k_next"] > c["k_need"]:
        L += ["ПОДНЯТЬ ЛОТ ДО РАВНОГО ПОЛА НЕВОЗМОЖНО: нужно %+.2f%% объёма, а наименьший"
              % (100.0 * (c["k_need"] - 1.0)),
              "шаг брокера даёт %+.0f%% (лот %.2f -> %.2f). Ближайшая реализуемая корзина B"
              % (100.0 * (c["k_next"] - 1.0), c["lots_base"], c["lots_base"] + LOT_STEP),
              "просит пол %.0f против %.0f у A - это %+.0f%% КАПИТАЛА, а не равенство."
              % (c["floor_b_at_k_next"], c["floor_a"],
                 100.0 * (c["floor_b_at_k_next"] / c["floor_a"] - 1.0)),
              "Поэтому дальше сравнение идёт ПРИ РАВНОМ ЛОТЕ, а разница капитала названа:",
              "B дешевле A на %.1f единиц (%.2f%%)." % (
                  c["capital_freed"], c["capital_freed_pct"]), ""]
    L += ["ПАРНЫЙ СУД ПО КАЛЕНДАРНЫМ МЕСЯЦАМ (%d окон), лот руки B x%.2f:" % (
              v["n"], c.get("k_used", 1.0)),
          "%-8s %10s %10s %9s %9s %8s %8s %9s %9s" % (
              "окно", "доход A", "доход B", "пол A", "пол B", "сдел.A", "сдел.B",
              "отн. A", "отн. B")]
    for r in rows:
        L.append("%-8s %10.0f %10.0f %9.0f %9.0f %8d %8d %9.3f %9.3f" % (
            r["window"], r["inc_a"], r["inc_b"], r["floor_a"], r["floor_b"],
            r["trades_a"], r["trades_b"], r["ratio_a"], r["ratio_b"]))
    ia = sum(r["inc_a"] for r in rows)
    ib = sum(r["inc_b"] for r in rows)
    ta = sum(r["trades_a"] for r in rows)
    tb = sum(r["trades_b"] for r in rows)
    L += ["",
          "ВЕРДИКТ (отношение дохода к полу на окне, полоса ничьей %.0f%%):" % TIE_PCT,
          "  B выиграла %d, проиграла %d, ничья %d из %d окон" % (
              v["won"], v["lost"], v["tied"], v["n"]),
          "РАЗЛОЖЕНИЕ - какая половина двигалась:",
          "  числитель (доход): B выше на %d окнах, ниже на %d" % (
              v["inc_won"], v["inc_lost"]),
          "  знаменатель (пол): B ниже на %d окнах, выше на %d" % (
              v["floor_won"], v["floor_lost"]),
          "СУММЫ (справочно, вердикт выше): доход A %.0f, B %.0f (%+.1f%%); "
          "сделок A %d, B %d (%+.1f%%)" % (
              ia, ib, (100.0 * (ib - ia) / abs(ia) if ia else 0.0), ta, tb,
              (100.0 * (tb - ta) / ta if ta else 0.0)),
          ""]
    if cash:
        L += [("ВЫВЕДЕННЫЕ ДЕНЬГИ при РАВНОМ капитале %.0f (машина вывода, " + _rule_label()
               + "):") % cash["capital"],
              "  A: %10.0f за %.2f года = %8.0f в год (%.1f%% годовых), пустых месяцев %.0f%%"
              % (cash["a"]["cash"], cash["a"]["years"], cash["a"]["cash_per_year"],
                 cash["a"]["yield_pct"], cash["a"]["dry_share"]),
              "  B: %10.0f за %.2f года = %8.0f в год (%.1f%% годовых), пустых месяцев %.0f%%"
              % (cash["b"]["cash"], cash["b"]["years"], cash["b"]["cash_per_year"],
                 cash["b"]["yield_pct"], cash["b"]["dry_share"]),
              "  разница выведенного: %+.0f в год (%+.1f%%)" % (
                  cash["b"]["cash_per_year"] - cash["a"]["cash_per_year"],
                  (100.0 * (cash["b"]["cash_per_year"] - cash["a"]["cash_per_year"])
                   / cash["a"]["cash_per_year"]) if cash["a"]["cash_per_year"] else 0.0),
              # ВЫЖИЛА ЛИ КОРЗИНА. При поднятом лоте депозит прежний, значит уровень маржи
              # вдвое ниже - и это единственное место, где нелинейность видна.
              "  дожили: A %s, B %s; худший уровень маржи A %.0f%%, B %.0f%%" % (
                  "да" if cash["a"]["alive"] else "НЕТ (%s)" % cash["a"]["dead_at"],
                  "да" if cash["b"]["alive"] else "НЕТ (%s)" % cash["b"]["dead_at"],
                  cash["a"]["worst_level"], cash["b"]["worst_level"]),
              ""]
    return chr(10).join(L) + chr(10)


def self_test():
    legs = {"X": {"hours": [(0, -100.0, 40.0), (3600, -50.0, 20.0)],
                  "cycles": [(1800, 10.0), (7200, 5.0)], "plank": {}},
            "Y": {"hours": [(0, -20.0, 10.0), (3600, -80.0, 30.0)],
                  "cycles": [(1800, 3.0)], "plank": {}}}
    f, w, m = window_floor(legs, 0, 7200)
    assert abs(w - (-130.0)) < 1e-9, w        # худший час это СУММА, а не худшая нога
    assert abs(m - 50.0) < 1e-9, m
    assert abs(f - (130.0 + 25.0) * 1.25) < 1e-9, f
    inc, n = window_income(legs, 0, 7200)
    assert abs(inc - 13.0) < 1e-9 and n == 2, (inc, n)
    # ЛОТ УМНОЖАЕТ ОБЕ ПОЛОВИНЫ: отношение от k не зависит - это и есть причина,
    # по которой подъём лота сам по себе эффективность не улучшает
    f2, _, _ = window_floor(legs, 0, 7200, 2.0)
    i2, _ = window_income(legs, 0, 7200, 2.0)
    assert abs(f2 - 2.0 * f) < 1e-9 and abs(i2 - 2.0 * inc) < 1e-9
    assert abs((i2 / f2) - (inc / f)) < 1e-12
    # правая граница окна СТРОГАЯ: цикл ровно в 7200 в [0, 7200) не входит
    inc1, n1 = window_income(legs, 0, 7200)
    inc2, n2 = window_income(legs, 7200, 10800)
    assert n1 == 2 and n2 == 1, (n1, n2)
    ms = months(int(dt.datetime(2022, 6, 1, tzinfo=dt.timezone.utc).timestamp()),
                int(dt.datetime(2022, 8, 5, tzinfo=dt.timezone.utc).timestamp()))
    assert [x[2] for x in ms] == ["2022-06", "2022-07", "2022-08"], ms
    rows = [{"window": "a", "ratio_a": 1.0, "ratio_b": 1.005, "inc_a": 1.0, "inc_b": 1.0,
             "floor_a": 1.0, "floor_b": 1.0, "trades_a": 1, "trades_b": 1},
            {"window": "b", "ratio_a": 1.0, "ratio_b": 1.5, "inc_a": 2.0, "inc_b": 3.0,
             "floor_a": 2.0, "floor_b": 1.0, "trades_a": 2, "trades_b": 1},
            {"window": "c", "ratio_a": 1.0, "ratio_b": 0.5, "inc_a": 2.0, "inc_b": 1.0,
             "floor_a": 1.0, "floor_b": 2.0, "trades_a": 2, "trades_b": 1}]
    v = verdict(rows)
    assert (v["won"], v["lost"], v["tied"]) == (1, 1, 1), v
    assert (v["inc_won"], v["inc_lost"]) == (1, 1), v
    assert (v["floor_won"], v["floor_lost"]) == (1, 1), v
    # --- МАСШТАБ ЛОТА: множатся ОБЕ половины кривой и прибыль циклов
    d2 = scaled(legs, 2.0)
    assert d2["X"]["hours"][0] == (0, -200.0, 80.0), d2["X"]["hours"][0]
    assert d2["X"]["cycles"][0] == (1800, 20.0), d2["X"]["cycles"][0]
    assert legs["X"]["hours"][0] == (0, -100.0, 40.0), "исходные ноги не тронуты"
    assert scaled(legs, 1.0)["X"] is legs["X"], "k=1 не копирует зря"
    # --- РЕЗКА ОКНОМ: правая граница строгая, ноги без часов в окне выпадают
    sl = slice_legs(legs, 0, 3600)
    assert len(sl["X"]["hours"]) == 1 and len(sl["X"]["cycles"]) == 1, sl["X"]
    assert slice_legs(legs, 10 ** 9, 10 ** 9 + 1) == {}, "пустое окно - пустой словарь"
    # --- ДОЛЯ ТРАТЫ: доля 0 не поднимает НИКОГО, и это контроль чистого снятия.
    # Замер 16.09: чистое снятие проиграло на всех трёх книгах (-25.7%, -24.3%, -36.6%),
    # то есть деньги приносит не снятие, а ПОВТОРНОЕ ВЛОЖЕНИЕ освободившегося пола.
    three = dict(legs)
    three["Z"] = {"hours": [(0, -5.0, 2.0), (3600, -5.0, 2.0)], "cycles": [(1800, 1.0)],
                  "plank": {}}
    r0 = reinvest(three, ("Z",), share=0.0)
    assert r0["legs_lifted"] == [], r0["legs_lifted"]
    # --- ЗАПРЕТ ПОДЪЁМА: нога из no_lift не поднимается ни при какой доле.
    # Инцидент 16.09: на robo подъём ОДНОЙ ноги (EURCHF) уронил корзину в стоп-аут
    # 05.08.2024 - выведено 0 вместо 27 103 в год; с запретом та же корзина дожила.
    r1 = reinvest(three, ("Z",), share=1.0, no_lift=("X",))
    assert "X" not in r1["legs_lifted"], r1["legs_lifted"]
    # --- ОБРАТНОЕ НАПРАВЛЕНИЕ РАЗБИЕНИЯ (T-491, 29.09): flip меняет половины ролями.
    # Кризис лежит во ВТОРОЙ половине: капитал без flip назначен по спокойной ПЕРВОЙ, с flip -
    # по ВТОРОЙ. Здесь ловится нарушение обоих концов: flip, который поменял только судейскую
    # половину (капитал остался по первой), и flip, не поменявший ничего.
    import t268_mutual_aid as mm
    hh = 3600

    def synth(sign):
        hours = [(i * hh, -20.0 - (200.0 if 300 <= i < 305 else 0.0) * sign, 50.0)
                 for i in range(400)]
        return {"hours": hours, "cycles": [(i * hh, 4.0 * sign) for i in range(5, 400, 10)],
                "plank": {}}
    sy = {"X": synth(1), "Y": synth(1), "Z": synth(-1)}
    mid = (400 * hh) // 2
    first, second = slice_legs(sy, 0, mid), slice_legs(sy, mid, 400 * hh + hh)
    h0, h1 = holdout(sy, share=0.0), holdout(sy, share=0.0, flip=True)
    assert h0["flip"] is False and h1["flip"] is True, (h0["flip"], h1["flip"])
    assert abs(h0["capital"] - mm.joint_capital(first)) < 1e-9, h0["capital"]
    assert abs(h1["capital"] - mm.joint_capital(second)) < 1e-9, h1["capital"]
    assert h1["capital"] > h0["capital"], "капитал по половине с кризисом должен быть больше"
    assert h0["a"]["cash_per_year"] != h1["a"]["cash_per_year"], "судейская половина не сменилась"
    import provenance
    hd = header({"profile": "cent", "legs_a": ["X", "Y"], "legs_b": ["X"],
                 "units": {"ног": 2}, "window": "2022-06..2026-07"}, ("Y",))
    assert provenance.MARK in hd[1] and "профиль cent" in hd[1] and "ног 2" in hd[1], hd[1]
    assert hd[0].startswith("T-286") and hd[2].startswith("A = 2 ног"), hd
    assert len(hd) <= provenance.HEAD_LINES, "штамп обязан лежать в шапке, которую читает сверка"
    print("самопроверка t286_basket_trim: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="cent", choices=("robo", "cent", "alfa"))
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--no-lift", default="", help="ногам из списка лот не поднимать")
    ap.add_argument("--share", default="1.0", help="доли освободившегося пола, которые "
                    "позволено тратить, через запятую: 0.25,0.5,1.0")
    ap.add_argument("--holdout", action="store_true",
                    help="выбор состава и подъёмов на ПЕРВОЙ половине, деньги на ВТОРОЙ")
    ap.add_argument("--flip", action="store_true",
                    help="с --holdout: обратное направление - выбор и капитал по ВТОРОЙ "
                         "половине, деньги на ПЕРВОЙ")
    ap.add_argument("--reinvest", action="store_true",
                    help="вложить освободившийся пол в ЧАСТЬ ног (жадно по доходу/полу)")
    ap.add_argument("--symbols", default="",
                    help="ограничить книгу этими ногами (T-457: книга того дня)")
    ap.add_argument("--drop", default="", help="ноги руки B через запятую; "
                    "по умолчанию отрицательные по вкладу на robo")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T286_basket_trim.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.calibrate:
        ap.error("нужен --calibrate или --self-test")
    import t268_mutual_aid as m
    cut = tuple(x.strip().upper() for x in a.drop.split(",")) if a.drop else DROP
    c = calibrate(a.profile, cut, symbols=tuple(
        x.strip().upper() for x in a.symbols.split(",") if x.strip()))
    legs = c.pop("legs")
    lo_t = min(v["hours"][0][0] for v in legs.values())
    hi_t = max(v["hours"][-1][0] for v in legs.values())
    c["units"] = {"ног": len(legs), "часовых точек": sum(len(v["hours"]) for v in legs.values()),
                  "циклов": sum(len(v["cycles"]) for v in legs.values())}
    c["window"] = "%s..%s" % tuple(dt.datetime.fromtimestamp(x, dt.timezone.utc).strftime("%Y-%m")
                                   for x in (lo_t, hi_t))
    # ЛОТ РУКИ B: если подъём на шаг брокера ставит пол B в 5% от пола A (этого просит
    # приёмка), рука B идёт С ПОДНЯТЫМ ЛОТОМ - иначе сравниваются размеры ставки.
    within = abs(c["floor_b_at_k_next"] / c["floor_a"] - 1.0) <= 0.05
    k_used = c["k_next"] if within else 1.0
    c["k_used"], c["equal_capital_reached"] = k_used, bool(within)
    rows = paired(legs, cut, k_used)
    v = verdict(rows)
    # ВЫВЕДЕННЫЕ ДЕНЬГИ ПРИ РАВНОМ КАПИТАЛЕ: обеим корзинам дают пол A, и считается
    # только то, что реально вынуто со счёта (T-276).
    B = scaled({s: x for s, x in legs.items() if s not in cut}, k_used)
    # КАПИТАЛ ОБЕИМ ОДИН И ТОТ ЖЕ - больший из двух полов; кто переобеспечен, сказано.
    cap = max(c["floor_a"], c["floor_b"] * k_used)
    cash = {"capital": cap, "k_used": k_used,
            "a": m.withdrawal_machine(legs, cap),
            "b": m.withdrawal_machine(B, cap)}
    txt = render(c, rows, v, cash, cut)
    if a.reinvest:
        ri = reinvest(legs, cut)
        cap2 = max(c["floor_a"], ri["floor"])
        wa = m.withdrawal_machine(legs, cap2)
        wb = m.withdrawal_machine(ri["basket"], cap2)
        del ri["basket"]
        R = ["", "ДОВЛОЖЕНИЕ ОСВОБОДИВШЕГОСЯ КАПИТАЛА В ЧАСТЬ НОГ (жадно, бюджет = пол A +5%):",
             "  бюджет %.0f, пол B после подъёмов %.0f (%.1f%% бюджета)" % (
                 ri["budget"], ri["floor"], 100.0 * ri["floor"] / ri["budget"]),
             "  подняли лот: %s" % (", ".join(ri["legs_lifted"]) or "НИ ОДНОЙ - "
                                    "даже самая дешёвая нога не влезает в бюджет")]
        for st in ri["steps"]:
            R.append("    %-8s пол %.0f (+%.0f), доход ноги за ленту %+.0f, доход/пол %.2f"
                     % (st["sym"], st["floor"], st["cost"], st["gain"], st["score"]))
        R += ["  ВЫВЕДЕННЫЕ ДЕНЬГИ при капитале %.0f:" % cap2,
              "    A целиком:      %8.0f в год (%.1f%% годовых), дожила %s, худший уровень %.0f%%"
              % (wa["cash_per_year"], wa["yield_pct"], "да" if wa["alive"] else "НЕТ",
                 wa["worst_level"]),
              "    B с подъёмами:  %8.0f в год (%.1f%% годовых), дожила %s, худший уровень %.0f%%"
              % (wb["cash_per_year"], wb["yield_pct"], "да" if wb["alive"] else "НЕТ",
                 wb["worst_level"]),
              "    разница: %+.0f в год (%+.1f%%)" % (
                  wb["cash_per_year"] - wa["cash_per_year"],
                  100.0 * (wb["cash_per_year"] - wa["cash_per_year"]) / wa["cash_per_year"]
                  if wa["cash_per_year"] else 0.0)]
        txt += chr(10).join(R) + chr(10)
        cash["reinvest"] = {"calc": ri, "a": wa, "b": wb, "capital": cap2}
    for sh in ([float(x) for x in a.share.split(",")] if a.holdout else []):
        h = holdout(legs, share=sh, flip=a.flip, no_lift=tuple(
            x.strip().upper() for x in a.no_lift.split(",") if x.strip()))
        sel, jud = ("ВТОРОЙ", "ПЕРВОЙ") if a.flip else ("ПЕРВОЙ", "ВТОРОЙ")
        H = ["", "ЧЕСТНЫЙ СУД (тратим %.0f%% освободившегося): ВЫБОР НА %s ПОЛОВИНЕ, "
             "ДЕНЬГИ НА %s%s" % (100.0 * sh, sel, jud,
                                 " (ОБРАТНОЕ НАПРАВЛЕНИЕ)" if a.flip else ""),
             "  вклад ног на %s половине, пп: " % sel.lower() + ", ".join(
                 "%s %+.2f" % (s, c) for s, c in sorted(
                     h["contrib"].items(), key=lambda kv: kv[1])),
             "  снято по отрицательному вкладу %s половины: %s" % (
                 sel, ", ".join(h["cut"]) or "никого"),
             "  лот поднят: %s" % (", ".join(h["lifted"]) or "никому"),
             "  капитал обеим %.0f (пол руки A по %s половине)" % (h["capital"], sel),
             "  НА %s ПОЛОВИНЕ выведено в год: A %.0f, B %.0f (%+.1f%%)" % (
                 jud, h["a"]["cash_per_year"], h["b"]["cash_per_year"], h["delta_pct"]),
             "  дожили: A %s, B %s; худший уровень A %.0f%%, B %.0f%%" % (
                 "да" if h["a"]["alive"] else "НЕТ", "да" if h["b"]["alive"] else "НЕТ",
                 h["a"]["worst_level"], h["b"]["worst_level"])]
        txt += chr(10).join(H) + chr(10)
        h.pop("contrib", None)
        cash.setdefault("holdout", {})["%.2f" % sh] = h
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8",
            newline=chr(10)).write(json.dumps(
                {"calib": c, "verdict": v, "rows": rows, "cash": cash},
                ensure_ascii=False, indent=1, default=str))
    print("[T-286] отчёт:", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
