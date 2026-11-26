# -*- coding: utf-8 -*-
"""T-359: ПЕРЕНОСИТСЯ ЛИ НОВАЯ МЕРА С ПОЛОВИНЫ НА ПОЛОВИНУ - шаг ПЕРЕД кампанией.

ЗАЧЕМ. 19.09 появилась вторая целевая мера - КОНЦЕНТРАЦИЯ ЭКСПОЗИЦИИ: доля
лото-секунд, которую несёт хвост глубоких корзин, и отношение этой доли к доле
дохода того же хвоста (T-351, docs/reports/T351_depth_census.txt). Оператор
спрашивает про гибрид с действующим критерием (доход на единицу пола). Правило
проекта запрещает ранжировать по мере, чья предварительная проверка не пройдена,
и объявляет выход такого поиска непригодным ЦЕЛИКОМ - ни верх, ни среднее.
Значит первый вопрос не "какой гибрид", а "есть ли в этой мере порядок, который
переживает смену половины окна".

ЧТО СЧИТАЕТСЯ, И ВСЁ ЭТО ПО УЖЕ ГОТОВЫМ КАРТОЧКАМ - ни одного задания ферме.
Пул T-274 (пять ног, по 100 конфигов одного символа на одном окне) режется по
времени пополам тем же резаком, которым проект режет окно для честного суда
(t274_side_doctor.halves_of). Корзина относится к половине ПО ВРЕМЕНИ ЗАКРЫТИЯ.
На каждой половине по каждому конфигу считаются четыре величины:

  ЭКСП    - доля лото-секунд, которую несут корзины глубиной от порога k
            (СТРУКТУРНЫЙ признак: лото-секунды, а не деньги);
  ДОХ     - доля дохода того же хвоста (ДЕНЬГИ на окне);
  Э/Д     - их отношение, ровно та мера, которую назвал оператор;
  ДОХ/ПОЛ - действующий критерий проекта, для сравнения. Без него число не
            значит ничего: может оказаться, что и старый критерий не переносится.

ПОРОГ ХВОСТА k БЕРЁТСЯ ПРАВИЛОМ, А НЕ КРУГЛЫМ ЧИСЛОМ: t351_depth_census.
arms_from_profile - самая большая глубина, от которой корзины несут не меньше
доли X всех лото-секунд. Правило применяется к ОБЪЕДИНЁННОМУ профилю ноги на
ОТБОРОЧНОЙ половине (так поступил бы и живой отбор: порог считается на том, что
уже видно), и один и тот же k применяется ко всем кандидатам обеих половин.
Считать k каждому кандидату отдельно нельзя: правило по построению подгоняет
долю хвоста к X, и мера выродилась бы в константу.

ОБЕ СТОРОНЫ РАЗРЕЗА. Считается и "первая выбирает, вторая судит", и наоборот.
У rho переворот симметричен по построению Спирмена; НЕ симметричны разброс между
кандидатами, а с ним и drift/spread, и сам порог k, потому что он считается на
отборочной половине. Поэтому обе стороны печатаются, а не одна.

ВОРОТА. Предпроверка обязана мерить то ранжирование, которое ВЫПОЛНЯЕТСЯ, вместе
с воротами кампании. Кампании по новой мере ещё нет, поэтому здесь напечатано
двое ворот: без них (весь пул) и паспортные ворота champion_judge, те самые, под
которыми отбирались чемпионы T-215. Если завтра кампания поставит другие ворота,
предпроверку надо пересчитать на НИХ - это не формальность, у NZDUSD паспорт
проходит единицы конфигов из ста.

    python -X utf8 scripts/t359_objective_transfer.py --self-test
    python -X utf8 scripts/t359_objective_transfer.py --limit 12   # мини-прогон
    python -X utf8 scripts/t359_objective_transfer.py              # все пять ног
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import rank_signal                                              # noqa: E402
from t351_depth_census import arms_from_profile, depth_profile  # noqa: E402

#: ноги опыта - те же пять и те же каталоги, что читает scripts/t343_eject.py
LEGS = (
    ("AUDCAD", "sell", "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"),
    ("EURCHF", "sell", "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30"),
    ("EURGBP", "buy", "run_catalog/T274_POOL_BUY_EURGBP_PAD0p30"),
    ("GBPCHF", "sell", "run_catalog/T274_POOL_SELL_GBPCHF_PAD0p30"),
    ("NZDUSD", "buy", "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30"),
)

#: доли лото-секунд, по которым правило берёт порог хвоста. Головная - 0.50.
TAIL_SHARES = (0.25, 0.50, 0.75)
HEAD_SHARE = 0.50

#: подписи мер в том порядке, в каком они печатаются
METRICS = (
    ("ЭКСП", "exp", "доля лото-секунд хвоста (структура)"),
    ("ДОХ", "inc", "доля дохода хвоста (деньги)"),
    ("Э/Д", "ratio", "экспозиция на единицу дохода хвоста (деньги)"),
    ("ДОХ/ПОЛ", "ipf", "действующий критерий (деньги)"),
)

_EPS = 1e-9


# --------------------------------------------------------------- арифметика --

def split_by_mid(cycles: list, mid_iso: str) -> tuple:
    """Корзины на две половины ПО ВРЕМЕНИ ЗАКРЫТИЯ.

    Строки ISO сравниваются лексикографически ровно как даты; обрезка до секунд
    это сохраняет. Незакрытая корзина (пустое close_time) не попадает никуда - та
    же условность, что у halves_of, иначе половины считались бы по-разному.
    """
    a, b = [], []
    for c in cycles or []:
        t = str(c.get("close_time") or "")[:19]
        if not t:
            continue
        (a if t < mid_iso else b).append(c)
    return a, b


def pooled(profiles) -> dict:
    """Профиль глубины, сложенный по нескольким карточкам."""
    out = {}
    for pr in profiles:
        for lv, v in (pr or {}).items():
            n, p, s, h = out.get(lv, (0, 0.0, 0.0, []))
            out[lv] = (n + v[0], p + v[1], s + v[2], h)
    return out


def tail_shares(prof: dict, k) -> dict:
    """Доли хвоста от колена k. None там, где знаменателя нет.

    ДЕЛЕНИЕ НА ДОХОД ОПАСНО, и это не общая осторожность: у EURGBP доход хвоста
    ОТРИЦАТЕЛЕН, и отношение Э/Д тогда отрицательно, а его величина уже не читается
    как "цена дохода". Здесь оно всё равно считается (мера названа оператором), но
    знак запоминается отдельно - кандидат, у которого знак между половинами
    переворачивается, делает любое ранжирование по Э/Д бессмысленным независимо
    от rho.
    """
    if not prof or k is None:
        return {"exp": None, "inc": None, "ratio": None, "tot_p": 0.0, "tot_s": 0.0}
    tot_s = sum(v[2] for v in prof.values())
    tot_p = sum(v[1] for v in prof.values())
    tail_s = sum(v[2] for lv, v in prof.items() if lv >= k)
    tail_p = sum(v[1] for lv, v in prof.items() if lv >= k)
    exp = (tail_s / tot_s) if tot_s > _EPS else None
    inc = (tail_p / tot_p) if abs(tot_p) > _EPS else None
    rat = (exp / inc) if (exp is not None and inc is not None
                          and abs(inc) > 1e-6) else None
    return {"exp": exp, "inc": inc, "ratio": rat, "tot_p": tot_p, "tot_s": tot_s}


def pairs_of(rows: list, key: str, src: str, dst: str) -> tuple:
    """Пары (метрика на отборочной половине, метрика на судебной) по кандидатам.

    Кандидат, у которого хоть одна половина не дала числа, выпадает целиком, и их
    число возвращается рядом: молча считать rho по урезанному набору значило бы
    прятать, что мера на части кандидатов не определена.
    """
    a, b, names, skipped = [], [], [], 0
    for r in rows:
        va, vb = r[src].get(key), r[dst].get(key)
        if va is None or vb is None:
            skipped += 1
            continue
        a.append(float(va))
        b.append(float(vb))
        names.append(r["name"])
    return a, b, names, skipped


def sign_flips(rows: list, key: str) -> int:
    """Сколько кандидатов меняют ЗНАК меры между половинами."""
    n = 0
    for r in rows:
        va, vb = r["a"].get(key), r["b"].get(key)
        if va is None or vb is None:
            continue
        if (va > 0) != (vb > 0):
            n += 1
    return n


# ------------------------------------------------------------------- чтение --

def card_paths(path: str, limit: int = 0) -> list:
    root = path if os.path.isabs(path) else os.path.join(ROOT, path)
    ps = sorted(glob.glob(os.path.join(root, "*.json"))
                + glob.glob(os.path.join(root, "*.json.gz")))
    ps = [p for p in ps if "experiment_manifest" not in os.path.basename(p)]
    return ps[:limit] if limit else ps


def read_leg(sym: str, side: str, path: str, limit: int = 0,
             gate: bool = False) -> list:
    """По одной карточке за раз: вынуть профили половин и числа критерия, карточку
    отпустить. Пул одной ноги - около 340 МБ на диске, держать его в памяти целиком
    на машине, занятой чужим счётом, незачем."""
    import t274_side_doctor as sd
    from python_bridge.catalog import cardfile
    rows = []
    for p in card_paths(path, limit):
        name = os.path.basename(p).split(".")[0]
        card = cardfile.read_json(p)
        pay = card.get("payload") or card
        cyc = pay.get("cycles") or []
        if not cyc:
            continue
        h = sd.halves_of(card, side)
        if not h:
            continue
        ca, cb = split_by_mid(cyc, h["mid"])
        passed = None
        if gate:
            passed = passport_of(card, sym, name)
        rows.append({
            "name": name, "mid": h["mid"], "passport": passed,
            "prof_a": depth_profile(ca), "prof_b": depth_profile(cb),
            "ipf_a": h["a"]["ipf"], "ipf_b": h["b"]["ipf"],
            "inc_a": h["a"]["income"], "inc_b": h["b"]["income"],
            "flo_a": h["a"]["floor"], "flo_b": h["b"]["floor"],
            "trades_a": h["a"]["trades"], "trades_b": h["b"]["trades"]})
        del card
    return rows


def passport_of(card: dict, symbol: str, name: str):
    """Паспортные ворота champion_judge - те же, под которыми отбирались чемпионы."""
    try:
        import champion_judge as cj
        return bool(cj.judge_card(card, symbol.upper(), "lab-4y",
                                  card_ref=name).get("passed"))
    except Exception as exc:                                    # noqa: BLE001
        print("[T-359] паспорт %s не посчитан (%s)" % (name, str(exc)[:70]),
              flush=True)
        return None


# --------------------------------------------------------------------- счёт --

def measure_leg(sym: str, side: str, rows: list) -> dict:
    """Все меры, оба направления разреза, три порога хвоста.

    rank:ok - ранжирование здесь и есть ИЗМЕРЯЕМЫЙ предмет: прибор не выбирает
    конфиг, он считает, переносится ли порядок. Ни одно значение отсюда не идёт в
    выбор руки, кампании или ставки.
    """
    out = {"symbol": sym, "side": side, "cards": len(rows),
           "mids": sorted({r["mid"] for r in rows}),
           "trades_a": sum(r["trades_a"] for r in rows),
           "trades_b": sum(r["trades_b"] for r in rows),
           "dirs": {}, "arms": {}}
    for src, dst, tag in (("a", "b", "вперёд"), ("b", "a", "назад")):
        prof_sel = pooled(r["prof_%s" % src] for r in rows)
        arms = {}
        for x in TAIL_SHARES:
            got = arms_from_profile(prof_sel, shares=(x,))
            arms["%.2f" % x] = (got[0] if got else None)
        out["arms"][tag] = arms
        k_head = arms["%.2f" % HEAD_SHARE]
        per_k = {}
        for lbl, k in sorted(arms.items()):
            vals = []
            for r in rows:
                v = {"a": tail_shares(r["prof_a"], k),
                     "b": tail_shares(r["prof_b"], k)}
                v["a"]["ipf"] = r["ipf_a"]
                v["b"]["ipf"] = r["ipf_b"]
                vals.append({"name": r["name"], "a": v["a"], "b": v["b"],
                             "passport": r["passport"]})
            sigs = {}
            for _t, key, _d in METRICS:
                a, b, _nm, skipped = pairs_of(vals, key, src, dst)
                s = rank_signal.signal(a, b, "%s %s" % (sym, key))
                s["skipped"] = skipped
                s["flips"] = sign_flips(vals, key)
                sigs[key] = s
            per_k[lbl] = {"k": k, "sig": sigs}
            if k == k_head:
                # гейт считается только на головном пороге: ворота от k не зависят
                gated = [v for v in vals if v.get("passport")]
                gsigs = {}
                for _t, key, _d in METRICS:
                    a, b, _nm, skipped = pairs_of(gated, key, src, dst)
                    gs = rank_signal.signal(a, b, "%s %s (ворота)" % (sym, key))
                    gs["skipped"] = skipped
                    gsigs[key] = gs
                out.setdefault("gated", {})[tag] = {
                    "n": len(gated), "of": len(vals), "sig": gsigs}
                # СПРАВКА: предсказывает ли СТРУКТУРНЫЙ признак на отборочной
                # половине ДЕНЬГИ на судебной. Это не предпроверка ранжирования
                # (величины разные, drift и spread между ними смысла не имеют) -
                # только ранговая связь, и только как справка.
                xa = [v[src]["exp"] for v in vals if v[src]["exp"] is not None]
                yb = [v[dst]["ipf"] for v in vals if v[src]["exp"] is not None]
                out.setdefault("cross", {})[tag] = {
                    "n": len(xa), "k": k,
                    "rho_exp_vs_ipf": round(rank_signal.spearman(xa, yb), 3)}
        out["dirs"][tag] = {"k_head": k_head, "per_k": per_k}
    return out


# ------------------------------------------------------------------- отчёт --

def wiring_check(legs: list) -> list:
    """Сверка ПРОВОДКИ с T-274: та же колонка ДОХ/ПОЛ, посчитанная другим прибором.

    И это НЕ подтверждение арифметики, а проверка проводки, о чём сказано прямо.
    Правило проекта: два числа, совпавшие до единицы, - подозрение, а не
    подтверждение. Здесь совпадение ОБЯЗАНО быть точным по построению: обе стороны
    зовут ОДНУ функцию t274_side_doctor.halves_of на ОДНИХ карточках. Расхождение
    означало бы, что каталог, набор карточек или резак разошлись, - ровно это и
    ловится, и ничего сверх.
    """
    src = os.path.join(ROOT, "docs", "reports", "T274_honest_pool.json")
    if not os.path.exists(src):
        return ["СВЕРКА ПРОВОДКИ с T-274 невозможна: T274_honest_pool.json не найден."]
    try:
        d = json.load(io.open(src, encoding="utf-8"))
    except Exception as exc:                                    # noqa: BLE001
        return ["СВЕРКА ПРОВОДКИ с T-274 не прочиталась: %s" % str(exc)[:80]]
    ref = {r.get("symbol"): r.get("all_rho") for r in d if isinstance(r, dict)}
    out = ["СВЕРКА ПРОВОДКИ (не подтверждение арифметики): колонка ДОХ/ПОЛ обязана",
           "совпасть с all_rho из docs/reports/T274_honest_pool.json - тот прибор зовёт",
           "ТУ ЖЕ функцию halves_of на ТЕХ ЖЕ карточках, поэтому расхождение означало бы",
           "разошедшийся каталог или резак, и больше ничего."]
    for lg in legs:
        mine = ((lg["dirs"]["вперёд"]["per_k"].get("%.2f" % HEAD_SHARE, {})
                 .get("sig", {}).get("ipf")) or {}).get("rho")
        their = ref.get(lg["symbol"])
        ok = (their is not None and mine is not None
              and abs(float(mine) - float(their)) < 1e-3)
        out.append("  %-8s мой %s, T-274 %s -> %s"
                   % (lg["symbol"],
                      ("%+.3f" % mine) if mine is not None else "-",
                      ("%+.3f" % their) if their is not None else "нет",
                      "сошлось" if ok else "РАЗОШЛОСЬ"))
    return out


def _fmt(x, w=9, p=3):
    return ("%*.*f" % (w, p, x)) if isinstance(x, (int, float)) else "%*s" % (w, "-")


def render(legs: list, limit: int) -> str:
    """table:ok - таблица ОПИСАТЕЛЬНАЯ: она про перенос порядка кандидатов между
    половинами окна, а не про две руки одного прогона. Парного счёта и столбца
    сделок у неё нет по построению (столбец сделок напечатан отдельной строкой на
    ногу), и "доход/пол" здесь имя МЕРЫ, чей перенос измеряется, а не вердикт."""
    L = ["T-359: ПЕРЕНОСИТСЯ ЛИ ЦЕЛЕВАЯ МЕРА С ПОЛОВИНЫ НА ПОЛОВИНУ", "",
         "Пул T-274: пять ног, по сто конфигов одного символа на одном окне.",
         "Окно каждой карточки режется пополам ПО ВРЕМЕНИ; корзина относится к",
         "половине по времени ЗАКРЫТИЯ. Порог хвоста k берётся правилом",
         "t351_depth_census.arms_from_profile на ОБЪЕДИНЁННОМ профиле ноги",
         "на ОТБОРОЧНОЙ половине и применяется ко всем кандидатам обеих половин.",
         "",
         "МЕРЫ:"]
    for tag, key, desc in METRICS:
        L.append("  %-8s %s" % (tag, desc))
    L += ["",
          "ПОРОГИ ПРИГОДНОСТИ взяты у scripts/rank_signal.py и оплачены замером",
          "17.09: ранжировать можно при rho > %.1f И drift/spread < %.1f."
          % (rank_signal.RHO_MIN, rank_signal.RATIO_MAX),
          ""]
    if limit:
        L += ["ВНИМАНИЕ: мини-прогон, карточек на ногу не больше %d." % limit, ""]

    for lg in legs:
        L += ["=" * 92,
              "%s %s: карточек %d, сделок в первой половине %d, во второй %d, "
              "середина окна %s" % (lg["symbol"], lg["side"], lg["cards"],
                                    lg["trades_a"], lg["trades_b"],
                                    lg["mids"][0][:10] if lg["mids"] else "-")]
        if len(lg["mids"]) > 1:
            L.append("  (середин в пуле %d - карточки с разными окнами)" % len(lg["mids"]))
        for tag in ("вперёд", "назад"):
            d = lg["dirs"][tag]
            arms = lg["arms"][tag]
            L += ["",
                  "  %s (%s выбирает, %s судит). Порог хвоста по правилу: "
                  "25%%=%s, 50%%=%s, 75%%=%s; головной k=%s"
                  % (tag.upper(),
                     "первая" if tag == "вперёд" else "вторая",
                     "вторая" if tag == "вперёд" else "первая",
                     arms.get("0.25"), arms.get("0.50"), arms.get("0.75"),
                     d["k_head"]),
                  "    %-9s %5s %9s %10s %9s %7s %6s  %s"
                  % ("мера", "канд", "rho", "spread", "drift", "d/s", "знак", "вердикт"),
                  "    " + "-" * 86]
            head = d["per_k"].get("%.2f" % HEAD_SHARE, {}).get("sig", {})
            for t, key, _desc in METRICS:
                s = head.get(key) or {}
                L.append("    %-9s %5d %9s %10s %9s %7s %6s  %s"
                         % (t, s.get("n", 0),
                            ("%+.3f" % s["rho"]) if "rho" in s else "-",
                            _fmt(s.get("spread"), 10, 4), _fmt(s.get("drift"), 9, 4),
                            ("%.2f" % s["ratio"]) if s.get("ratio") is not None else "-",
                            str(s.get("flips", "-")),
                            s.get("verdict", "-")))
                if s.get("skipped"):
                    L.append("      (у %d кандидатов из %d мера не определена - "
                             "знаменатель ноль или около нуля)"
                             % (s["skipped"], s.get("n", 0) + s["skipped"]))
            g = (lg.get("gated") or {}).get(tag) or {}
            if g:
                L.append("    ВОРОТА (паспорт champion_judge): прошли %d из %d"
                         % (g["n"], g["of"]))
                for t, key, _desc in METRICS:
                    s = (g.get("sig") or {}).get(key) or {}
                    L.append("      %-9s %5d %9s  %s"
                             % (t, s.get("n", 0),
                                ("%+.3f" % s["rho"]) if "rho" in s else "-",
                                s.get("verdict", "-")))
            c = (lg.get("cross") or {}).get(tag) or {}
            if c:
                L.append("    СПРАВКА: rho(ЭКСП на отборочной, ДОХ/ПОЛ на судебной) "
                         "= %+.3f при %d кандидатах"
                         % (c["rho_exp_vs_ipf"], c["n"]))
            L.append("    ЧУВСТВИТЕЛЬНОСТЬ к порогу (rho): " + ", ".join(
                "доля %s -> k=%s: ЭКСП %s, Э/Д %s"
                % (_lbl, v["k"],
                   ("%+.2f" % v["sig"]["exp"]["rho"]) if "rho" in v["sig"]["exp"] else "-",
                   ("%+.2f" % v["sig"]["ratio"]["rho"]) if "rho" in v["sig"]["ratio"] else "-")
                for _lbl, v in sorted(d["per_k"].items())))
        L.append("")

    L += ["=" * 92, "", "СВОД ПО ГОЛОВНОМУ ПОРОГУ (k по правилу 50% лото-секунд)", "",
          "  %-8s %-8s %9s %7s  %s" % ("нога", "сторона", "rho", "d/s", "мера"),
          "  " + "-" * 72]
    tally = {}
    for lg in legs:
        for tag in ("вперёд", "назад"):
            head = lg["dirs"][tag]["per_k"].get("%.2f" % HEAD_SHARE, {}).get("sig", {})
            for t, key, _d in METRICS:
                s = head.get(key) or {}
                ok = bool(s.get("allowed"))
                tally.setdefault(key, [0, 0])
                tally[key][0] += 1 if ok else 0
                tally[key][1] += 1
                L.append("  %-8s %-8s %9s %7s  %s%s"
                         % (lg["symbol"], tag,
                            ("%+.3f" % s["rho"]) if "rho" in s else "-",
                            ("%.2f" % s["ratio"]) if s.get("ratio") is not None else "-",
                            t, "  <== ранг пригоден" if ok else ""))
    L += ["  " + "-" * 72, ""]
    both = {}
    for t, key, _d in METRICS:
        good, all_n = tally.get(key, (0, 0))
        nb = 0
        for lg in legs:
            ok = True
            for tag in ("вперёд", "назад"):
                s = (lg["dirs"][tag]["per_k"].get("%.2f" % HEAD_SHARE, {})
                     .get("sig", {}).get(key) or {})
                ok = ok and bool(s.get("allowed"))
            nb += 1 if ok else 0
        both[key] = nb
        L.append("  %-8s ранжировать РАЗРЕШЕНО на %d случаях из %d; в ОБЕ стороны "
                 "разреза - на %d ногах из %d" % (t, good, all_n, nb, len(legs)))
    L += ["",
          "ВЕРДИКТ, И ОН СЧИТАЕТСЯ ЗДЕСЬ ЖЕ, А НЕ ПИШЕТСЯ РУКОЙ.",
          "Правило проекта требует обеих сторон разреза: вывод, который держится в",
          "одну сторону и рассыпается в другую, выводом не является (17.09).",
          "Поэтому зачёт идёт по столбцу 'в ОБЕ стороны'."]
    for t, key, _d in METRICS:
        L.append("  %-8s -> %s" % (t, "РАНЖИРОВАТЬ МОЖНО на %d ногах из %d"
                                   % (both[key], len(legs)) if both[key]
                                   else "РАНЖИРОВАТЬ НЕЛЬЗЯ ни на одной ноге"))
    L += [""] + wiring_check(legs) + [
          "",
          "ЧИТАТЬ ТАК. rho симметрична по построению Спирмена, поэтому переворот",
          "разреза меняет rho только через ПОРОГ k, который считается на отборочной",
          "половине; разброс между кандидатами и drift/spread переворот меняет всегда.",
          "Столбец 'знак' - сколько кандидатов меняют знак меры между половинами: у",
          "Э/Д знаменатель это доход хвоста, и он бывает отрицательным, а мера с",
          "перевернувшимся знаком не ранжируется ни при какой rho.",
          "",
          "ГРАНИЦА КОРПУСА: корзина целиком приписана половине, в которой ЗАКРЫЛАСЬ,",
          "а лото-секунды она копила и до неё. У глубокого хвоста корзины живут",
          "сотнями и тысячами часов, то есть часть экспозиции первой половины учтена",
          "во второй. Это та же условность, которой пользуется действующий критерий",
          "(доход половины - сумма закрытых в ней корзин), и снять её по карточке",
          "нельзя: почасовой глубины в карточке нет.",
          "",
          "ГРАНИЦА КОРПУСА: наблюдение здесь одно на ногу - одно окно 2022-06..2026-07,",
          "разрезанное надвое. Пять ног это пять независимых наблюдений, а не пятьсот:",
          "сто конфигов одной ноги ходят по одной и той же ленте.",
          "",
          "ГРАНИЦА КОРПУСА: паспортные ворота посчитаны по ПОЛНОМУ окну (champion_judge",
          "иначе не умеет), то есть они знают и судимую половину. Они структурные и",
          "одинаковы для всех кандидатов, но это заимствование названо, а не спрятано.",
          "",
          "ЧЕГО ЗДЕСЬ НЕТ: это не проверка того, что мера ПОЛЕЗНА. Измерено только,",
          "переносится ли ПОРЯДОК кандидатов по ней. Мера может переноситься идеально",
          "и при этом ничего не стоить в деньгах - на этот вопрос отвечает строка",
          "СПРАВКА и никакая другая."]
    return chr(10).join(L) + chr(10)


# ------------------------------------------------------------- самопроверка --

def _cyc(levels, profit, lot_seconds, close):
    return {"levels": levels, "profit": profit, "lot_seconds": lot_seconds,
            "lifetime_hours": 1.0, "close_time": close, "direction": 1}


def self_test() -> int:
    bad = []

    # 1. РЕЗАК ПО ВРЕМЕНИ. Корзина без времени закрытия не попадает никуда,
    #    граница принадлежит ВТОРОЙ половине (строго как у halves_of).
    mid = "2024-01-01T00:00:00"
    cy = [_cyc(1, 1.0, 1.0, "2023-12-31T23:59:59"),
          _cyc(1, 1.0, 1.0, "2024-01-01T00:00:00"),
          _cyc(1, 1.0, 1.0, "2024-06-01T00:00:00"),
          _cyc(1, 1.0, 1.0, "")]
    a, b = split_by_mid(cy, mid)
    if len(a) != 1 or len(b) != 2:
        bad.append("резак дал %d/%d, ожидалось 1/2 и одна корзина в никуда"
                   % (len(a), len(b)))

    # 2. ДОЛИ ХВОСТА СЧИТАЮТСЯ ТОЧНО. Три мелких по 10 лото-сек и доходу 5,
    #    две глубоких по 100 лото-сек и доходу -5: всего 230 лото-сек и 5 дохода,
    #    хвост от колена 5 несёт 200/230 экспозиции и -10/5 дохода.
    prof = depth_profile([_cyc(2, 5.0, 10.0, "x")] * 3
                         + [_cyc(7, -5.0, 100.0, "x")] * 2)
    sh = tail_shares(prof, 5)
    if abs(sh["exp"] - 200.0 / 230.0) > 1e-12:
        bad.append("доля экспозиции %.6f, ожидалось %.6f" % (sh["exp"], 200.0 / 230.0))
    if abs(sh["inc"] - (-2.0)) > 1e-12:
        bad.append("доля дохода %.6f, ожидалось -2.0" % sh["inc"])
    if abs(sh["ratio"] - (200.0 / 230.0) / (-2.0)) > 1e-12:
        bad.append("отношение Э/Д %.6f не сошлось" % sh["ratio"])

    # 3. ЗНАМЕНАТЕЛЬ НОЛЬ НЕ ДАЁТ ЧИСЛА, а даёт None: доход ноги ровно ноль
    #    бывает, и молча поделить на него значило бы напечатать бесконечность
    #    как измерение.
    zero = depth_profile([_cyc(2, 5.0, 10.0, "x"), _cyc(7, -5.0, 100.0, "x")])
    z = tail_shares(zero, 5)
    if z["inc"] is not None or z["ratio"] is not None or z["exp"] is None:
        bad.append("нулевой доход ноги дал inc=%s ratio=%s" % (z["inc"], z["ratio"]))
    if tail_shares({}, 5)["exp"] is not None or tail_shares(zero, None)["exp"] is not None:
        bad.append("пустой профиль или отсутствующий порог не дали пустоты")

    # 4. КАНДИДАТ БЕЗ ЧИСЛА ВЫПАДАЕТ ЦЕЛИКОМ И СЧИТАЕТСЯ.
    rows = [{"name": "ok", "a": {"exp": 0.1}, "b": {"exp": 0.2}},
            {"name": "half", "a": {"exp": None}, "b": {"exp": 0.3}}]
    pa, pb, nm, sk = pairs_of(rows, "exp", "a", "b")
    if pa != [0.1] or pb != [0.2] or sk != 1 or nm != ["ok"]:
        bad.append("пары собраны неверно: %s %s skipped=%s" % (pa, pb, sk))

    # 5. ПЕРЕВОРОТ ЗНАКА ЛОВИТСЯ.
    fl = [{"a": {"ratio": 1.0}, "b": {"ratio": -1.0}},
          {"a": {"ratio": 2.0}, "b": {"ratio": 3.0}},
          {"a": {"ratio": None}, "b": {"ratio": 3.0}}]
    if sign_flips(fl, "ratio") != 1:
        bad.append("переворотов знака насчитано %d, ожидался 1" % sign_flips(fl, "ratio"))

    # 6. СКВОЗНОЙ СЧЁТ НА СИНТЕТИЧЕСКОЙ НОГЕ, И ОН ОБЯЗАН ОТЛИЧИТЬ ПЕРЕНОС ОТ ШУМА.
    #    Двадцать кандидатов. У первой десятки хвост устойчив (доля экспозиции
    #    одна и та же на обеих половинах), у второй - переставлена: если прибор
    #    рабочий, он обязан дать высокую rho на первом наборе и низкую на втором.
    def leg_rows(stable: bool):
        out = []
        n = 20
        for i in range(n):
            deep_a = 100.0 + 8.0 * i
            deep_b = deep_a if stable else 100.0 + 8.0 * ((i * 7) % n)
            pa_ = depth_profile([_cyc(1, 10.0, 10.0, "x")] * 5
                                + [_cyc(9, -1.0, deep_a, "x")])
            pb_ = depth_profile([_cyc(1, 10.0, 10.0, "x")] * 5
                                + [_cyc(9, -1.0, deep_b, "x")])
            out.append({"name": "c%02d" % i, "mid": "2024-01-01T00:00:00",
                        "passport": False, "prof_a": pa_, "prof_b": pb_,
                        "ipf_a": float(i), "ipf_b": float(i), "inc_a": 0.0,
                        "inc_b": 0.0, "flo_a": 1.0, "flo_b": 1.0,
                        "trades_a": 6, "trades_b": 6})
        return out

    m_ok = measure_leg("TEST", "buy", leg_rows(True))
    m_no = measure_leg("TEST", "buy", leg_rows(False))
    k_ok = m_ok["dirs"]["вперёд"]["k_head"]
    if k_ok is None or k_ok < 3:
        bad.append("правило не нашло порог хвоста на синтетике: k=%s" % k_ok)
    s_ok = m_ok["dirs"]["вперёд"]["per_k"]["0.50"]["sig"]["exp"]
    s_no = m_no["dirs"]["вперёд"]["per_k"]["0.50"]["sig"]["exp"]
    if not (s_ok.get("rho", 0) > 0.9):
        bad.append("устойчивый хвост дал rho %s" % s_ok.get("rho"))
    if s_no.get("rho", 1.0) > 0.5:
        bad.append("переставленный хвост дал rho %s - прибор не отличает шум"
                   % s_no.get("rho"))
    # действующий критерий на синтетике перенесён точно - значит колонка живая
    if not m_ok["dirs"]["вперёд"]["per_k"]["0.50"]["sig"]["ipf"].get("allowed"):
        bad.append("ДОХ/ПОЛ на идеальной синтетике не признан пригодным")
    # обе стороны разреза посчитаны
    if set(m_ok["dirs"]) != {"вперёд", "назад"}:
        bad.append("посчитана не обе стороны разреза: %s" % sorted(m_ok["dirs"]))
    txt = render([m_ok], 0)
    if "СВОД ПО ГОЛОВНОМУ ПОРОГУ" not in txt or "ГРАНИЦА КОРПУСА" not in txt:
        bad.append("отчёт собрался без свода или без границ корпуса")

    if bad:
        print("САМОПРОВЕРКА T-359: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА T-359: 6 проверок пройдено (резак по времени, арифметика "
          "долей, нулевой знаменатель, выпадение кандидата, переворот знака, "
          "сквозной счёт отличает перенос от шума)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="карточек на ногу (0 - все)")
    ap.add_argument("--symbol", action="append", help="только эти ноги")
    ap.add_argument("--from-json", default="",
                    help="перерисовать отчёт по уже посчитанному JSON, не читая пул")
    ap.add_argument("--no-gate", action="store_true",
                    help="не считать паспортные ворота (быстрее на ~25 с на ногу)")
    ap.add_argument("--out", default="docs/reports/T359_objective_transfer.txt")
    ap.add_argument("--json", default="docs/reports/T359_objective_transfer.json")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()

    want = {s.upper() for s in (a.symbol or [])}
    legs = []
    if a.from_json:
        src = a.from_json if os.path.isabs(a.from_json) else os.path.join(ROOT, a.from_json)
        d = json.load(io.open(src, encoding="utf-8"))
        legs = [lg for lg in d["legs"] if not want or lg["symbol"] in want]
        a.limit = d.get("limit", 0)
        print("[T-359] перерисовка по %s: ног %d" % (a.from_json, len(legs)), flush=True)
    for sym, side, path in [] if a.from_json else LEGS:
        if want and sym not in want:
            continue
        root = os.path.join(ROOT, path)
        if not os.path.isdir(root):
            print("[T-359] нет каталога %s - нога пропущена" % path, flush=True)
            continue
        rows = read_leg(sym, side, path, a.limit, gate=not a.no_gate)
        if len(rows) < 4:
            print("[T-359] %s: карточек с циклами %d - мало для меры"
                  % (sym, len(rows)), flush=True)
            continue
        legs.append(measure_leg(sym, side, rows))
        print("[T-359] %s: карточек %d, k(50%%) вперёд %s / назад %s"
              % (sym, len(rows), legs[-1]["dirs"]["вперёд"]["k_head"],
                 legs[-1]["dirs"]["назад"]["k_head"]), flush=True)
    if not legs:
        print("[T-359] ни одной ноги не посчитано")
        return 1
    txt = render(legs, a.limit)
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    jp = a.json if os.path.isabs(a.json) else os.path.join(ROOT, a.json)
    io.open(jp, "w", encoding="utf-8", newline=chr(10)).write(
        json.dumps({"limit": a.limit, "legs": legs}, ensure_ascii=False, indent=1))
    print(txt, end="")
    print("[T-359] записано %s и %s" % (a.out, a.json))
    return 0


if __name__ == "__main__":
    sys.exit(main())
