# -*- coding: utf-8 -*-
"""T-359: ПРОВЕРКА ОДНОГО УСТРОЙСТВА - ОГРАНИЧЕНИЕ ПО ЧИСЛУ НЕЗАВИСИМЫХ СОБЫТИЙ.

ЧТО ПРОВЕРЯЕТСЯ. Предложено судить кампанию так: максимизировать ДЕЙСТВУЮЩИЙ
критерий (доход/пол) при ограничении "измерение кандидата опирается не на меньшее
число независимых событий экспозиции, чем измерение инкумбента". Число событий -
эффективное число корзин по Херфиндалю от лото-секунд:

    n_eff = (сумма w_i)^2 / (сумма w_i^2),   w_i = lot_seconds корзины i

Свободных чисел в формуле НЕТ (нет порога глубины k, нет доли хвоста, нет веса).
Порог ограничения - n_eff инкумбента, посчитанный тем же счётом на той же половине.

ЧТО ЗДЕСЬ СЧИТАЕТСЯ, И ВСЁ ЭТО ПО ГОТОВЫМ КАРТОЧКАМ - ни одного задания ферме:

  1. ГЛАВНОЕ УТВЕРЖДЕНИЕ устройства: чем меньше n_eff на отборочной половине,
     тем БОЛЬШЕ |ipf(b) - ipf(a)| - цена переноса действующего критерия. Мерится
     ранговой связью rho(n_eff_sel, |drift ipf|). Если связи нет, устройство
     не обосновано, и это надо напечатать, а не спрятать.
  2. ПОДМЕНА: не является ли n_eff переодетым оборотом - rho(n_eff, сделки).
  3. ПЕРЕНОС САМОГО ОГРАНИЧЕНИЯ: сколько кандидатов меняют вердикт "проходит /
     не проходит" между половинами (устойчивость МНОЖЕСТВА, а не порядка).
  4. ВЗАИМОДЕЙСТВИЕ С ПАСПОРТНЫМИ ВОРОТАМИ: сколько остаётся после обоих.
  5. ДЕНЬГИ: три руки, все построены ТОЛЬКО на отборочной половине и судимы на
     чужой - без ограничения, с ограничением, и СЛУЧАЙНЫЙ жребий того же размера
     (контрольная рука обязательна, правило 17.09).

rank:ok - прибор НЕ выбирает конфиг для запуска. Ранжирование здесь само является
измеряемым предметом: считается, переносится ли порядок и вердикт, и ни одно
значение отсюда не идёт в ставку, руку или кампанию.
table:ok - печатается диагностика одной величины по половинам, а не вердикт
прогона; таблица вердикта прогона остаётся делом scripts/verdict_table.py.

    python -X utf8 scripts/t359_constraint_probe.py --self-test
    python -X utf8 scripts/t359_constraint_probe.py --limit 12
    python -X utf8 scripts/t359_constraint_probe.py --out docs/reports/X.txt
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import rank_signal                                              # noqa: E402

LEGS = (
    ("AUDCAD", "sell", "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"),
    ("EURCHF", "sell", "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30"),
    ("EURGBP", "buy", "run_catalog/T274_POOL_BUY_EURGBP_PAD0p30"),
    ("GBPCHF", "sell", "run_catalog/T274_POOL_SELL_GBPCHF_PAD0p30"),
    ("NZDUSD", "buy", "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30"),
)

_EPS = 1e-12


# --------------------------------------------------------------- арифметика --

def n_eff(weights) -> float:
    """Эффективное число носителей экспозиции (Херфиндаль от лото-секунд).

    Ноль весов -> 0.0. Равные веса у N корзин дают ровно N; одна корзина,
    несущая всё, даёт 1.0. Свободных чисел в формуле нет.
    """
    w = [float(x) for x in weights if x and float(x) > 0.0]
    if not w:
        return 0.0
    s1 = sum(w)
    s2 = sum(x * x for x in w)
    return (s1 * s1 / s2) if s2 > _EPS else 0.0


def top1(weights) -> float:
    """Доля ВСЕХ лото-секунд, которую несёт ОДНА самая тяжёлая корзина.

    Это не оценка распределения, а факт прогона того же рода, что max(срок
    жизни) у критерия no_dead_side: величина крайнего порядка, а не сводная
    статистика. Ноль весов -> 0.0.
    """
    w = [float(x) for x in weights if x and float(x) > 0.0]
    s = sum(w)
    return (max(w) / s) if s > _EPS else 0.0


def split_weights(cycles, mid_iso: str, with_open: bool = False) -> tuple:
    """Лото-секунды корзин, разложенные по половинам ПО ВРЕМЕНИ ЗАКРЫТИЯ.

    Условность закрытых корзин - та же, что у t274_side_doctor.halves_of и у
    T-359. НЕЗАКРЫТАЯ корзина у них не попадает никуда, и это прячет ровно тот
    случай, ради которого мера заведена: у пула T-274 есть карточки, где висящая
    корзина несёт 63 млн лото-секунд при всей закрытой сумме того же порядка.
    Поэтому здесь считаются ОБА варианта, а висяк относится к ПОЗДНЕЙ половине
    (он закрывается после конца окна, то есть позже рубежа).
    """
    a, b = [], []
    for c in cycles or []:
        t = str(c.get("close_time") or "")[:19]
        w = float(c.get("lot_seconds") or 0.0)
        if not t:
            if with_open and w > 0.0:
                b.append(w)
            continue
        (a if t < mid_iso else b).append(w)
    return a, b


def spearman(a, b) -> float:
    return rank_signal.spearman(list(a), list(b))


def median(v):
    v = sorted(v)
    return v[len(v) // 2] if v else 0.0


# ------------------------------------------------------------------- чтение --

def card_paths(path: str, limit: int = 0) -> list:
    root = path if os.path.isabs(path) else os.path.join(ROOT, path)
    ps = sorted(glob.glob(os.path.join(root, "*.json"))
                + glob.glob(os.path.join(root, "*.json.gz")))
    ps = [p for p in ps if "experiment_manifest" not in os.path.basename(p)]
    return ps[:limit] if limit else ps


def shim(card: dict) -> dict:
    """Карточка в форме, которую понимает halves_of.

    Пул T-274 держит прогон под 'payload', каталожный документ чемпиона - под
    test_runs[0]. Функция халвинга читает только 'payload', поэтому документ
    заворачивается, а НЕ переписывается: цифры берутся из тех же полей.
    """
    if card.get("payload"):
        return card
    runs = card.get("test_runs") or []
    return {"payload": runs[0]} if runs else card


def row_of(card: dict, name: str, side: str, symbol: str, gate: bool,
           mid: str = ""):
    """Одна строка: деньги по половинам (чужой функцией) и n_eff по половинам."""
    import t274_side_doctor as sd
    doc = shim(card)
    h = sd.halves_of(doc, side)
    if not h:
        return None
    pay = doc.get("payload") or doc
    cyc = pay.get("cycles") or []
    if not cyc:
        return None
    # ГРАНИЦА ОДНА НА НОГУ: инкумбент режется ТЕМ ЖЕ рубежом, что и пул, иначе
    # порог считался бы на другой половине, чем кандидаты.
    wa, wb = split_weights(cyc, mid or h["mid"])
    oa, ob = split_weights(cyc, mid or h["mid"], with_open=True)
    row = {"name": name, "mid": h["mid"],
           "ipf_a": h["a"]["ipf"], "ipf_b": h["b"]["ipf"],
           "inc_a": h["a"]["income"], "inc_b": h["b"]["income"],
           "flo_a": h["a"]["floor"], "flo_b": h["b"]["floor"],
           "trades_a": h["a"]["trades"], "trades_b": h["b"]["trades"],
           "neff_a": n_eff(wa), "neff_b": n_eff(wb),
           "n_a": len([x for x in wa if x > 0]),
           "n_b": len([x for x in wb if x > 0]),
           "lots_a": sum(wa), "lots_b": sum(wb), "passport": None,
           "top1_a": top1(wa), "top1_b": top1(wb),
           "otop1_a": top1(oa), "otop1_b": top1(ob),
           "oneff_a": n_eff(oa), "oneff_b": n_eff(ob)}
    for half in ("a", "b"):
        n = row["n_%s" % half]
        row["conc_%s" % half] = (row["neff_%s" % half] / n) if n else 0.0
    if gate:
        try:
            import champion_judge as cj
            row["passport"] = bool(cj.judge_card(card, symbol.upper(), "lab-4y",
                                                 card_ref=name).get("passed"))
        except Exception as exc:                                # noqa: BLE001
            print("[probe] паспорт %s не посчитан (%s)" % (name, str(exc)[:60]),
                  flush=True)
    return row


def read_leg(symbol: str, side: str, path: str, limit: int = 0,
             gate: bool = True) -> list:
    from python_bridge.catalog import cardfile
    rows = []
    for p in card_paths(path, limit):
        name = os.path.basename(p).split(".")[0]
        card = cardfile.read_json(p)
        r = row_of(card, name, side, symbol, gate)
        if r:
            rows.append(r)
        del card
    return rows


def read_incumbent(symbol: str, side: str, gate: bool = True, mid: str = ""):
    """Карточка действующего чемпиона - источник порога ограничения."""
    from t215_realmoney import champion_of
    from python_bridge.catalog import cardfile
    src = champion_of(symbol).get("source")
    card = cardfile.read_json(cardfile.resolve(src))
    return row_of(card, "ИНКУМБЕНТ", side, symbol, gate, mid=mid)


# --------------------------------------------------------------------- счёт --

def arms(rows: list, src: str, dst: str, thr: float, seed: int = 20260919) -> dict:
    """Три руки, все построены ТОЛЬКО на отборочной половине, судимы на чужой.

    Контрольная рука обязательна и устроена ровно так, как требует правило 17.09:
    СЛУЧАЙНОЕ подмножество ТОГО ЖЕ РАЗМЕРА, что оставило ограничение, и в нём
    тот же выбор лучшего по отборочной половине. Она отделяет "помогло
    ограничение" от "помогло сужение выбора".
    """
    if not rows:
        return {}
    key_s, key_d = "ipf_%s" % src, "ipf_%s" % dst
    plain = max(rows, key=lambda r: r[key_s])
    ok = [r for r in rows if r["neff_%s" % src] >= thr]
    cons = max(ok, key=lambda r: r[key_s]) if ok else None
    rnd = random.Random(seed)
    draws = []
    if ok:
        for _ in range(200):
            pick = rnd.sample(rows, min(len(ok), len(rows)))
            draws.append(max(pick, key=lambda r: r[key_s])[key_d])
    return {"plain": {"name": plain["name"], "sel": plain[key_s],
                      "jud": plain[key_d], "neff": plain["neff_%s" % src]},
            "cons": ({"name": cons["name"], "sel": cons[key_s],
                      "jud": cons[key_d], "neff": cons["neff_%s" % src]}
                     if cons else None),
            "kept": len(ok), "of": len(rows),
            "rand_median": (median(draws) if draws else None),
            "same": bool(cons and cons["name"] == plain["name"])}


def arms_le(rows: list, src: str, dst: str, key: str, thr: float,
            seed: int = 20260919) -> dict:
    """То же, но ограничение вида 'величина НЕ БОЛЬШЕ порога' (для доли главной
    корзины: чем она меньше, тем лучше)."""
    if not rows:
        return {}
    key_s, key_d = "ipf_%s" % src, "ipf_%s" % dst
    plain = max(rows, key=lambda r: r[key_s])
    ok = [r for r in rows if r["%s_%s" % (key, src)] <= thr]
    cons = max(ok, key=lambda r: r[key_s]) if ok else None
    rnd = random.Random(seed)
    draws = []
    if ok:
        for _ in range(200):
            pick = rnd.sample(rows, min(len(ok), len(rows)))
            draws.append(max(pick, key=lambda r: r[key_s])[key_d])
    return {"plain": {"name": plain["name"], "jud": plain[key_d]},
            "cons": ({"name": cons["name"], "jud": cons[key_d]} if cons else None),
            "kept": len(ok), "of": len(rows),
            "rand_median": (median(draws) if draws else None),
            "same": bool(cons and cons["name"] == plain["name"])}


def pctl_of(values, x) -> float:
    """Доля кандидатов пула, чьё значение НЕ БОЛЬШЕ x (в процентах)."""
    if not values:
        return 0.0
    return 100.0 * sum(1 for v in values if v <= x) / float(len(values))


#: ЕДИНСТВЕННОЕ САМООПРЕДЕЛЯЮЩЕЕСЯ ЗНАЧЕНИЕ доли: выше него ОДНА корзина несёт
#: БОЛЬШИНСТВО всех лото-секунд ноги, то есть величина ноги - это одно событие.
#: Это определение, а не замер, и другого довода у него нет.
TOP1_MAX = 0.5


def top1_block(rows: list, src: str, dst: str, gated: list) -> dict:
    """Ограничение 'главная корзина не несёт большинства лото-секунд'.

    Считается в двух прочтениях: только по ЗАКРЫТЫМ корзинам (условность
    halves_of) и С ВИСЯКОМ, отнесённым к поздней половине.
    """
    out = {}
    for tagk, key in (("закрытые", "top1"), ("с висяком", "otop1")):
        vs = [r["%s_%s" % (key, src)] for r in rows]
        vd = [r["%s_%s" % (key, dst)] for r in rows]
        ok_s = [v <= TOP1_MAX for v in vs]
        ok_d = [v <= TOP1_MAX for v in vd]
        drift = [abs(r["ipf_b"] - r["ipf_a"]) for r in rows]
        # ЗАЩИЩАЕТ ЛИ ЛИНИЯ ХВОСТ, А НЕ СЕРЕДИНУ: медиана и МИНИМУМ дохода/пола
        # на СУДЕБНОЙ половине у пропущенных против вычеркнутых. Правило проекта
        # говорит, что риск покупается, а не отбирается; вот проверка на этом
        # корпусе.
        jk = [r["ipf_%s" % dst] for i, r in enumerate(rows) if ok_s[i]]
        jd = [r["ipf_%s" % dst] for i, r in enumerate(rows) if not ok_s[i]]
        out[tagk] = {
            "jud_kept": [round(median(jk), 3), round(min(jk), 3)] if jk else None,
            "jud_drop": [round(median(jd), 3), round(min(jd), 3)] if jd else None,
            "q": [round(min(vs), 3), round(median(vs), 3), round(max(vs), 3)],
            "kept": sum(1 for x in ok_s if x), "of": len(rows),
            "flips": sum(1 for i in range(len(rows)) if ok_s[i] != ok_d[i]),
            "gate_kept": sum(1 for r in gated
                             if r["%s_%s" % (key, src)] <= TOP1_MAX),
            "gate_n": len(gated),
            "rho_drift": round(spearman(vs, drift), 3),
            "sig": rank_signal.signal(vs, vd, "top1"),
            "arms": arms_le(rows, src, dst, key, TOP1_MAX)}
    return out


def measure_leg(symbol: str, side: str, rows: list, inc) -> dict:
    out = {"symbol": symbol, "side": side, "cards": len(rows), "dirs": {}}
    out["incumbent"] = ({"neff_a": inc["neff_a"], "neff_b": inc["neff_b"],
                         "n_a": inc["n_a"], "n_b": inc["n_b"],
                         "conc_a": inc["conc_a"], "conc_b": inc["conc_b"],
                         "ipf_a": inc["ipf_a"], "ipf_b": inc["ipf_b"],
                         "mid": inc["mid"], "passport": inc["passport"]}
                        if inc else None)
    drift = [abs(r["ipf_b"] - r["ipf_a"]) for r in rows]
    for src, dst, tag in (("a", "b", "вперёд"), ("b", "a", "назад")):
        neff = [r["neff_%s" % src] for r in rows]
        conc = [r["conc_%s" % src] for r in rows]
        cnt = [float(r["n_%s" % src]) for r in rows]
        trd = [float(r["trades_%s" % src]) for r in rows]
        neff_d = [r["neff_%s" % dst] for r in rows]
        thr = inc["neff_%s" % src] if inc else median(neff)
        thr_d = inc["neff_%s" % dst] if inc else median(neff_d)
        # ВТОРОЙ ИСТОЧНИК ПОРОГА для сравнения: квантиль самого пула (срезать
        # худшую четверть). Он вводит свободное число q, зато никогда не
        # опустошает поле - оба свойства надо видеть рядом.
        thr_q = sorted(neff)[max(0, int(round(0.25 * (len(neff) - 1))))]
        thr_qd = sorted(neff_d)[max(0, int(round(0.25 * (len(neff_d) - 1))))]
        ok_s = [r["neff_%s" % src] >= thr for r in rows]
        ok_d = [r["neff_%s" % dst] >= thr_d for r in rows]
        flips = sum(1 for i in range(len(rows)) if ok_s[i] != ok_d[i])
        qs = [r["neff_%s" % src] >= thr_q for r in rows]
        qd = [r["neff_%s" % dst] >= thr_qd for r in rows]
        flips_q = sum(1 for i in range(len(rows)) if qs[i] != qd[i])
        gated = [r for r in rows if r.get("passport")]
        gated_ok = [r for r in gated if r["neff_%s" % src] >= thr]
        gated_okq = [r for r in gated if r["neff_%s" % src] >= thr_q]
        out["dirs"][tag] = {
            "thr": thr, "thr_q": thr_q,
            "inc_pctl": round(pctl_of(neff, thr), 1),
            "n_pool": [min(r["n_%s" % src] for r in rows),
                       int(median([r["n_%s" % src] for r in rows])),
                       max(r["n_%s" % src] for r in rows)],
            "n_inc": (inc["n_%s" % src] if inc else None),
            "kept_q": sum(1 for x in qs if x), "flips_q": flips_q,
            "gate_keptq": len(gated_okq),
            "arms_q": arms(rows, src, dst, thr_q),
            "top1": top1_block(rows, src, dst, gated),
            "rho_neff_drift": round(spearman(neff, drift), 3),
            "rho_conc_drift": round(spearman(conc, drift), 3),
            "rho_count_drift": round(spearman(cnt, drift), 3),
            "rho_neff_trades": round(spearman(neff, trd), 3),
            "rho_neff_ipf_sel": round(spearman(neff, [r["ipf_%s" % src] for r in rows]), 3),
            "rho_neff_ipf_jud": round(spearman(neff, [r["ipf_%s" % dst] for r in rows]), 3),
            "sig_neff": rank_signal.signal(neff, [r["neff_%s" % dst] for r in rows],
                                           "%s neff" % symbol),
            "kept": sum(1 for x in ok_s if x), "of": len(rows),
            "flips": flips,
            "gate_n": len(gated), "gate_kept": len(gated_ok),
            "neff_q": [round(x, 1) for x in
                       (min(neff) if neff else 0, median(neff),
                        max(neff) if neff else 0)],
            "arms": arms(rows, src, dst, thr)}
    return out


# ------------------------------------------------------------------- отчёт --

def render(legs: list) -> str:
    L = ["ПРОБА ОДНОГО УСТРОЙСТВА: ОГРАНИЧЕНИЕ ПО ЧИСЛУ НЕЗАВИСИМЫХ СОБЫТИЙ", "",
         "n_eff = (сумма лото-секунд)^2 / (сумма квадратов) по закрытым корзинам",
         "половины. Порог ограничения - n_eff ДЕЙСТВУЮЩЕГО ЧЕМПИОНА той же ноги,",
         "посчитанный тем же счётом на той же половине. Свободных чисел нет.", ""]
    for lg in legs:
        inc = lg.get("incumbent") or {}
        L += ["=" * 88,
              "%s %s: карточек %d; инкумбент n_eff %.1f / %.1f (a/b), корзин %d / %d, паспорт %s"
              % (lg["symbol"], lg["side"], lg["cards"],
                 inc.get("neff_a", 0.0), inc.get("neff_b", 0.0),
                 inc.get("n_a", 0), inc.get("n_b", 0), inc.get("passport"))]
        for tag, d in lg["dirs"].items():
            a = d.get("arms") or {}
            L += ["  %s. ПОРОГ ИНКУМБЕНТА %.1f (перцентиль пула %.0f): проходит %d из %d;"
                  " вердикт меняется у %d; под паспортом %d из %d"
                  % (tag, d["thr"], d["inc_pctl"], d["kept"], d["of"], d["flips"],
                     d["gate_kept"], d["gate_n"]),
                  "    ПОРОГ КВАНТИЛЯ ПУЛА (срез худшей четверти) %.1f: проходит %d из %d;"
                  " вердикт меняется у %d; под паспортом %d из %d"
                  % (d["thr_q"], d["kept_q"], d["of"], d["flips_q"],
                     d["gate_keptq"], d["gate_n"]),
                  "    корзин: у инкумбента %s, у пула (мин/медиана/макс) %s"
                  % (d["n_inc"], d["n_pool"]),
                  "    n_eff пула (мин/медиана/макс): %s" % (d["neff_q"],),
                  "    rho(n_eff, |перенос ipf|) %+.3f; rho(доля, |перенос|) %+.3f;"
                  " rho(число корзин, |перенос|) %+.3f"
                  % (d["rho_neff_drift"], d["rho_conc_drift"], d["rho_count_drift"]),
                  "    rho(n_eff, сделки) %+.3f; rho(n_eff, ipf отбора) %+.3f;"
                  " rho(n_eff, ipf суда) %+.3f"
                  % (d["rho_neff_trades"], d["rho_neff_ipf_sel"], d["rho_neff_ipf_jud"]),
                  "    перенос самого n_eff: rho %+.3f, d/s %.2f - %s"
                  % (d["sig_neff"]["rho"], d["sig_neff"]["ratio"],
                     d["sig_neff"]["verdict"])]
            for tagk, t in (d.get("top1") or {}).items():
                aa = t["arms"]
                L += ["    ГЛАВНАЯ КОРЗИНА (%s) <= %.2f: проходит %d из %d;"
                      " вердикт меняется у %d; под паспортом %d из %d;"
                      " доля (мин/медиана/макс) %s"
                      % (tagk, TOP1_MAX, t["kept"], t["of"], t["flips"],
                         t["gate_kept"], t["gate_n"], t["q"]),
                      "      перенос доли: rho %+.3f, d/s %.2f - %s;"
                      " rho(доля, |перенос ipf|) %+.3f"
                      % (t["sig"]["rho"], t["sig"]["ratio"], t["sig"]["verdict"],
                         t["rho_drift"]),
                      "      на СУДЕБНОЙ половине (медиана/минимум): пропущенные %s,"
                      " вычеркнутые %s"
                      % (t["jud_kept"], t["jud_drop"]),
                      "      РУКИ: без ограничения %.3f; с ограничением %s;"
                      " жребий того же размера %s; тот же выбор: %s"
                      % (aa["plain"]["jud"],
                         ("%.3f" % aa["cons"]["jud"]) if aa["cons"] else "ПУСТО",
                         ("%.3f" % aa["rand_median"]) if aa["rand_median"] is not None else "-",
                         aa["same"])]
            for lbl, aa in (("инкумбент", a), ("квантиль", d.get("arms_q") or {})):
                if not aa:
                    continue
                pl, cn = aa.get("plain"), aa.get("cons")
                L.append("    РУКИ/%s (построены на отборочной, судимы на чужой):"
                         " без ограничения %s -> %.3f; с ограничением %s -> %s;"
                         " жребий того же размера (медиана 200) -> %s; тот же выбор: %s"
                         % (lbl, pl["name"][:14], pl["jud"],
                            (cn["name"][:14] if cn else "ПУСТО"),
                            ("%.3f" % cn["jud"]) if cn else "-",
                            ("%.3f" % aa["rand_median"]) if aa["rand_median"] is not None else "-",
                            aa["same"]))
        L.append("")
    return "\n".join(L)


# --------------------------------------------------------------- самопроверка --

T351 = (("AUDCAD", "sell"), ("EURCHF", "sell"), ("EURGBP", "buy"),
        ("GBPCHF", "sell"), ("NZDUSD", "buy"))


def carry_price(symbols=None) -> str:
    """СКОЛЬКО ХВОСТ СТОИТ В ДЕНЬГАХ по ОПУБЛИКОВАННОЙ ставке брокера.

    Обменный курс между лото-секундами и долларами НЕ ПОДБИРАЕТСЯ: он лежит в
    спецификации символа и уже применяется движком (python_bridge/engine/
    costs.py:swap_usd) и прибором T-346:

        перенос, USD = лото-дни x spec.swap_<сторона> x spec.tick_value

    Поэтому взвешенная сумма "деньги плюс лямбда на экспозицию" не нужна для
    ТОЙ части концентрации, которая уже оплачена: карточки пула T-274 шли с
    ключами --enable-swap --enable-commission, то есть перенос закрытых корзин
    УЖЕ сидит в net_profit. Здесь это просто пересчитано в доллары, чтобы было
    видно, о каком порядке идёт речь.
    """
    from champions import champion_card
    from python_bridge.catalog import cardfile
    from t351_depth_census import arms_from_profile, cycles_of, depth_profile
    L = ["ЦЕНА ХВОСТА В ДОЛЛАРАХ ПО ОПУБЛИКОВАННОЙ СТАВКЕ (курс не подбирается)",
         "",
         "перенос, USD = лото-дни x spec.swap_<сторона> x spec.tick_value",
         "(тот же продукт, которым считает engine/costs.py:swap_usd и T-346)",
         "",
         "   нога   колено   перенос хвоста   перенос ноги   доход ноги   хвост/доход"]
    for sym in (symbols or [x[0] for x in T351]):
        try:
            card = cardfile.read_json(champion_card(sym))
        except Exception as exc:                                # noqa: BLE001
            L.append("  %s: карточки чемпиона нет (%s)" % (sym, str(exc)[:50]))
            continue
        spec = json.load(io.open(os.path.join(ROOT, "tick_cache", sym,
                                              "spec.json"), encoding="utf-8"))
        tv = float(spec["tick_value"])
        rate = {1: float(spec["swap_long"]) * tv, -1: float(spec["swap_short"]) * tv}
        cyc = cycles_of(card)
        k = (arms_from_profile(depth_profile(cyc), shares=(0.50,)) or [None])[0]
        tot_c = tail_c = inc = 0.0
        for c in cyc:
            d = 1 if int(c.get("direction") or 0) >= 0 else -1
            usd = float(c.get("lot_seconds") or 0.0) / 86400.0 * rate[d]
            tot_c += usd
            inc += float(c.get("profit") or 0.0)
            if k is not None and int(c.get("levels") or 0) >= k:
                tail_c += usd
        L.append("  %6s %8s %16.0f %14.0f %12.0f %13s"
                 % (sym, k, tail_c, tot_c, inc,
                    ("%.1f%%" % (100.0 * tail_c / inc)) if abs(inc) > 1e-9 else "-"))
    L += ["",
          "ЧИТАТЬ ТАК: отрицательный перенос - это ПЛАТА, и она уже вычтена из",
          "дохода (карточки шли с --enable-swap). Положительный - сторона ПОЛУЧАЕТ",
          "перенос, и тогда концентрация экспозиции зарабатывает, а не стоит."]
    return "\n".join(L)


def t351_check(limit: int = 0) -> str:
    """Проверка устройства на ЗАКРЫТОМ опыте с известным исходом (T-351).

    ЭТО НЕ ПРОВЕРКА ПЕРЕНОСА, и так и написано: ограничение и деньги считаются
    на ОДНОМ окне, то есть внутри выборки. Отвечает ровно на один вопрос:
    вычёркивает ли ограничение те руки, которые кампания уже признала плохими,
    и оставляет ли ту, которую она признала лучшей.
    """
    from python_bridge.catalog import cardfile
    L = ["ПРОВЕРКА НА ЗАКРЫТОМ ОПЫТЕ T-351 (189 рук, исход известен)", "",
         "ВНУТРИ ВЫБОРКИ: n_eff и доход/пол считаются на ОДНОМ окне. Это проверка",
         "согласованности, а не переноса.", ""]
    for sym, side in T351:
        root = os.path.join(ROOT, "run_catalog", "T351_PARTIAL_%s" % sym)
        if not os.path.isdir(root):
            L.append("%s: каталога нет" % sym)
            continue
        band = band_ipf(sym)
        rows = []
        for p in card_paths(root, limit):
            name = os.path.basename(p)
            for suf in (".json.gz", ".json"):
                if name.endswith(suf):
                    name = name[:-len(suf)]
                    break
            doc = shim(cardfile.read_json(p))
            pay = doc.get("payload") or doc
            cyc = pay.get("cycles") or []
            if not cyc:
                continue
            wc = [float(c.get("lot_seconds") or 0.0) for c in cyc
                  if c.get("close_time")]
            wo = [float(c.get("lot_seconds") or 0.0) for c in cyc]
            rows.append({"name": name, "neff": n_eff(wc), "n": len(wc),
                         "top1": top1(wo), "ipf": band.get(name)})
        if not rows:
            L.append("%s: карточек без циклов" % sym)
            continue
        ctl = next((r for r in rows if r["name"] == "control"), None)
        if ctl is None:
            L.append("%s: контрольной карточки нет" % sym)
            continue
        cand = [r for r in rows if r["name"] != "control" and r["ipf"] is not None]
        kept = [r for r in cand if r["neff"] >= ctl["neff"]]
        drop = [r for r in cand if r["neff"] < ctl["neff"]]
        keptt = [r for r in cand if r["top1"] <= TOP1_MAX]
        dropt = [r for r in cand if r["top1"] > TOP1_MAX]
        best = max(cand, key=lambda r: r["ipf"])
        worst = min(cand, key=lambda r: r["ipf"])
        L += ["=== %s: рук с числом полосы %d, контроль n_eff %.1f, главная корзина %.3f,"
              " доход/пол %s"
              % (sym, len(cand), ctl["neff"], ctl["top1"],
                 ("%.3f" % ctl["ipf"]) if ctl["ipf"] is not None else "-"),
              "    ЛИНИЯ n_eff >= контроля: оставляет %d из %d; медиана доход/пол"
              " у оставленных %.3f, у вычеркнутых %.3f"
              % (len(kept), len(cand),
                 median([r["ipf"] for r in kept]) if kept else float("nan"),
                 median([r["ipf"] for r in drop]) if drop else float("nan")),
              "    ЛИНИЯ главной корзины <= %.2f: оставляет %d из %d; медиана"
              " доход/пол у оставленных %.3f, у вычеркнутых %.3f"
              % (TOP1_MAX, len(keptt), len(cand),
                 median([r["ipf"] for r in keptt]) if keptt else float("nan"),
                 median([r["ipf"] for r in dropt]) if dropt else float("nan")),
              "    ЧЕМПИОН ПОЛОСЫ %s (доход/пол %.3f): n_eff %.1f -> %s;"
              " главная корзина %.3f -> %s"
              % (best["name"], best["ipf"], best["neff"],
                 "оставлен" if best["neff"] >= ctl["neff"] else "ВЫЧЕРКНУТ",
                 best["top1"],
                 "оставлен" if best["top1"] <= TOP1_MAX else "ВЫЧЕРКНУТ"),
              "    ХУДШАЯ РУКА %s (доход/пол %.3f): n_eff %.1f -> %s;"
              " главная корзина %.3f -> %s"
              % (worst["name"], worst["ipf"], worst["neff"],
                 "оставлена" if worst["neff"] >= ctl["neff"] else "ВЫЧЕРКНУТА",
                 worst["top1"],
                 "оставлена" if worst["top1"] <= TOP1_MAX else "ВЫЧЕРКНУТА")]
    return "\n".join(L)


def band_ipf(symbol: str) -> dict:
    """Доход/пол каждой руки - из ОТЧЁТА САМОЙ КАМПАНИИ, а не пересчитан.

    Пересчитывать пол по карточке значило бы сравнивать своё число с чужим
    вердиктом; здесь берётся ровно та колонка, по которой кампания судила.
    """
    p = os.path.join(ROOT, "docs", "reports", "T351_band_%s.txt" % symbol)
    out = {}
    if not os.path.exists(p):
        return out
    with io.open(p, encoding="utf-8") as fh:
        for ln in fh:
            f = ln.split()
            if len(f) < 4 or not f[0][0].isalpha():
                continue
            if f[0] == "контроль:":
                if "доход/пол" in f:
                    try:
                        out["control"] = float(f[f.index("доход/пол") + 1].rstrip(","))
                    except (ValueError, IndexError):
                        pass
                continue
            try:
                out[f[0]] = float(f[3])
            except (ValueError, IndexError):
                continue
    return out


def self_test() -> int:
    # равные веса -> ровно N; один носитель -> 1.0
    assert abs(n_eff([5.0, 5.0, 5.0, 5.0]) - 4.0) < 1e-9
    assert abs(n_eff([7.0]) - 1.0) < 1e-9
    assert n_eff([]) == 0.0
    # девять корзин, несущих 55% против 635 мелких: n_eff обязан быть много меньше 644
    big = [1000.0] * 9 + [1.0] * 635
    assert n_eff(big) < 20.0, n_eff(big)
    # монотонность: разравнивание весов увеличивает n_eff
    assert n_eff([10.0, 1.0, 1.0]) < n_eff([4.0, 4.0, 4.0])
    cyc = [{"close_time": "2024-01-01T00:00:00", "lot_seconds": 10.0},
           {"close_time": "2025-01-01T00:00:00", "lot_seconds": 20.0},
           {"close_time": "", "lot_seconds": 99.0}]
    a, b = split_weights(cyc, "2024-06-01T00:00:00")
    assert a == [10.0] and b == [20.0], (a, b)
    ao, bo = split_weights(cyc, "2024-06-01T00:00:00", with_open=True)
    assert ao == [10.0] and bo == [20.0, 99.0], (ao, bo)
    assert abs(top1([1.0, 1.0, 2.0]) - 0.5) < 1e-9
    assert top1([]) == 0.0
    # висяк обязан менять ответ: без него главная корзина 0.5, с ним 0.9
    assert abs(top1([10.0, 10.0]) - 0.5) < 1e-9
    assert top1([10.0, 10.0, 180.0]) > 0.89
    print("[t359_constraint_probe] self-test OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--symbol", default="")
    ap.add_argument("--no-gate", action="store_true")
    ap.add_argument("--carry", action="store_true",
                    help="цена хвоста в долларах по ставке брокера")
    ap.add_argument("--t351", action="store_true",
                    help="проверка на закрытом опыте T-351 (внутри выборки)")
    ap.add_argument("--out", default="")
    ap.add_argument("--json", default="")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.carry:
        print(carry_price([a.symbol.upper()] if a.symbol else None))
        return 0
    if a.t351:
        txt = t351_check(a.limit)
        print(txt)
        if a.out:
            with io.open(os.path.join(ROOT, a.out), "w", encoding="utf-8") as fh:
                fh.write(txt + "\n")
        return 0
    legs = []
    for sym, side, path in LEGS:
        if a.symbol and sym.upper() != a.symbol.upper():
            continue
        rows = read_leg(sym, side, path, a.limit, gate=not a.no_gate)
        if not rows:
            print("[probe] %s: карточек нет" % sym, flush=True)
            continue
        mids = sorted({r["mid"] for r in rows})
        inc = read_incumbent(sym, side, gate=not a.no_gate, mid=mids[0])
        legs.append(measure_leg(sym, side, rows, inc))
        print("[probe] %s готово (%d карточек)" % (sym, len(rows)), flush=True)
    txt = render(legs)
    print(txt)
    if a.out:
        with io.open(os.path.join(ROOT, a.out), "w", encoding="utf-8") as fh:
            fh.write(txt + "\n")
    if a.json:
        with io.open(os.path.join(ROOT, a.json), "w", encoding="utf-8") as fh:
            json.dump(legs, fh, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
