# -*- coding: utf-8 -*-
"""T-359: ВТОРАЯ МЕРА КАК ДОВЕРИЕ К ПЕРВОЙ, А НЕ КАК ЦЕЛЬ.

ЗАЧЕМ. Действующий критерий - доход на единицу пола, ipf = income / floor.
Знаменатель у него МАКСИМУМ: пол половины окна это |худшая точка плавающей|.
Максимум - хвостовая статистика, и её ошибка задаётся не числом корзин, а числом
корзин, КОТОРЫЕ МОГЛИ БЫ ЭТОТ МАКСИМУМ ДАТЬ. Перепись T-351 намерила, что у
NZDUSD девять корзин из 644 несут 55.4% лото-секунд; значит пол там стоит на
единицах событий, а не на сотнях. Два конфига с одинаковым ipf, у одного из
которых пол держится на одном эпизоде, а у другого на двадцати, - это не равные
конфиги, и порядок между ними не должен читаться как измерение.

ЧТО СЧИТАЕТ ПРИБОР, И ВСЁ ЭТО ПО ГОТОВЫМ КАРТОЧКАМ - ни одного задания ферме.

  ЭПИЗОД = КОРЗИНА. Проверено на данных: у одной стороны корзины НЕ
  ПЕРЕСЕКАЮТСЯ во времени (пробник на карточке пула NZDUSD: 93 длинных и 135
  коротких, пересечений 0). Значит часы одной стороны разбиваются корзинами без
  остатка, и глубина корзины d_i = |минимум floating_min на её часах| - ровно то
  событие, из которых пол берёт максимум. Тождество проверяется в коде:
  max_i d_i обязан совпасть с полом половины до цента.

  ЭФФЕКТИВНОЕ ЧИСЛО СОБЫТИЙ (участие Киша, безразмерное):
      n_eff = (sum_i d_i)^2 / sum_i d_i^2
  Сто равных эпизодов дают 100, один доминирующий - единицу.

  ЦЕНА ПОЛА ПРИ СНЯТИИ ОДНОГО СОБЫТИЯ. Складной нож (jackknife) по корзинам для
  максимума считается в уме: F^(-j) = d_(1) при всех j, кроме самого глубокого,
  и d_(2) при нём. Отсюда ТОЧНО
      se(F) = (m - 1)/m x (d_(1) - d_(2)),   rel_se = (m - 1)/m x (1 - q),
  где q = d_(2)/d_(1), m - число корзин с ненулевой глубиной.

  ОШИБКА КРИТЕРИЯ. Дельта-метод при фиксированном числителе:
      s_i = |ipf_i| x rel_se_i.
  Числитель считается ТОЧНЫМ - это осознанная слепота, названная в отчёте.

  УСАДКА (эмпирический Байес, без единого подобранного коэффициента):
      mu   = медиана ipf по ОТБОРОЧНОЙ половине,
      tau2 = max(0, разброс ipf между кандидатами - средняя s_i^2),
      w_i  = tau2 / (tau2 + s_i^2),
      ipf_shrunk_i = w_i x ipf_i + (1 - w_i) x mu.
  Деления на s_i нигде нет, поэтому эпсилон не нужен: при s_i = 0 усадки нет.

  ДОПУСК. w_i >= 0.5 означает "собственный шум кандидата не больше разброса,
  внутри которого его ранжируют". Это то же правило, что drift/spread у
  scripts/rank_signal.py, только ПОКАНДИДАТНО и БЕЗ судебной половины.

ЧТО ПРОВЕРЯЕТСЯ НА ДАННЫХ (пул T-274, пять ног по сто карточек, обе стороны
разреза; при --t351 - корпус рук T-351 с известным исходом):
  1. rho(ipf, ipf_shrunk) и сдвиг мест: переставляет ли усадка вообще;
  2. предпроверка rank_signal по усаженной мере против неусаженной;
  3. руки: лучший по ipf на отборочной, лучший по ipf_shrunk, СЛУЧАЙНЫЙ жребий -
     все три построены ТОЛЬКО на отборочной половине, судятся на чужой;
  4. ГЛАВНОЕ: rho(s_i на отборочной, |ipf_dst - ipf_src| того же кандидата).
     Если мера доверия работает, кандидат с большей s_i обязан дрейфовать
     сильнее. Это прямая проверка самого устройства, а не его пользы;
  5. rho(n_eff по лото-секундам, n_eff по глубинам): годится ли СТРУКТУРНАЯ
     концентрация T-351 как заменитель концентрации пола.

    python -X utf8 scripts/t359_confidence_shrink.py --self-test
    python -X utf8 scripts/t359_confidence_shrink.py --symbol NZDUSD --limit 12
    python -X utf8 scripts/t359_confidence_shrink.py
"""
from __future__ import annotations

import argparse
import calendar
import datetime as _dt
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

T351_LEGS = (
    ("AUDCAD", "sell", "run_catalog/T351_PARTIAL_AUDCAD"),
    ("EURCHF", "sell", "run_catalog/T351_PARTIAL_EURCHF"),
    ("EURGBP", "buy", "run_catalog/T351_PARTIAL_EURGBP"),
    ("GBPCHF", "sell", "run_catalog/T351_PARTIAL_GBPCHF"),
    ("NZDUSD", "buy", "run_catalog/T351_PARTIAL_NZDUSD"),
)

SIDES = (("long", 1), ("short", -1))
RANDOM_DRAWS = 20
ADMIT_W = 0.5
_EPS = 1e-12


# ------------------------------------------------------------------- время --

def _ts(s, default=None):
    """ISO с наносекундами -> unix-секунды UTC. Пустое время - default."""
    s = str(s or "")[:19]
    if len(s) < 19:
        return default
    return calendar.timegm(_dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S").timetuple())


# ------------------------------------------------------------- арифметика --

def kish(xs) -> float:
    """Эффективное число участников: (sum x)^2 / sum x^2. Пусто -> 0."""
    xs = [float(x) for x in xs if x is not None and float(x) > 0.0]
    if not xs:
        return 0.0
    s = sum(xs)
    s2 = sum(x * x for x in xs)
    return (s * s / s2) if s2 > _EPS else 0.0


def rel_se_of(depths) -> tuple:
    """(rel_se, q, m) складного ножа по МАКСИМУМУ, точная формула.

    Один эпизод (или ни одного) - самый тяжёлый случай: пол целиком на одном
    событии, относительная ошибка ставится в 1.0, а не в ноль. Молчаливый ноль
    здесь означал бы "измерено идеально" ровно там, где не измерено вовсе.
    """
    d = sorted((float(x) for x in depths if x is not None and float(x) > 0.0),
               reverse=True)
    m = len(d)
    if m < 2:
        return 1.0, 0.0, m
    q = d[1] / d[0] if d[0] > _EPS else 0.0
    return (m - 1.0) / m * (1.0 - q), q, m


def median(xs):
    xs = sorted(float(x) for x in xs)
    if not xs:
        return 0.0
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def variance(xs) -> float:
    xs = [float(x) for x in xs]
    n = len(xs)
    if n < 2:
        return 0.0
    mu = sum(xs) / n
    return sum((x - mu) ** 2 for x in xs) / (n - 1)


# --------------------------------------------------------- чтение карточки --

def card_halves(card: dict, side: str) -> dict:
    """Половины окна по одной карточке: деньги, пол, глубины корзин, лото-секунды.

    Резак тот же, что у t274_side_doctor.halves_of: середина по hour_epoch, доход
    по времени ЗАКРЫТИЯ, пол - МАКСИМУМ по сторонам от |худшей floating_min| на
    часах половины (стороны НЕ складываются - так считает действующий судья
    половин, и расхождение с objective.joint_floating названо в отчёте).

    ГЛУБИНЫ считаются по ЧАСАМ корзины, обрезанным половиной, - иначе тождество
    max_i d_i == пол половины не держалось бы для корзины, переходящей середину.
    ЛОТО-СЕКУНДЫ приписываются половине по времени ЗАКРЫТИЯ (в карточке нет
    внутрикорзинного профиля, делить нечем); расхождение двух условностей задевает
    ровно те корзины, что пересекают середину, - их число печатается.
    """
    pay = card.get("payload") or card
    hc = pay.get("hourly_curves") or {}
    ep = []
    for nm, _d in SIDES:
        ep += [int(x) for x in ((hc.get(nm) or {}).get("hour_epoch") or [])]
    if not ep:
        return {}
    lo, hi = min(ep), max(ep)
    mid = lo + (hi - lo) // 2
    mid_iso = _dt.datetime.utcfromtimestamp(mid).strftime("%Y-%m-%dT%H:%M:%S")
    cyc = pay.get("cycles") or []

    out = {"mid": mid_iso, "mid_epoch": mid, "straddle": 0}
    for half in ("a", "b"):
        out[half] = {"income": 0.0, "floor": 0.0, "trades": 0,
                     "depths": [], "lots": [], "hour_floor": 0.0}

    # --- доход и лото-секунды: по времени закрытия
    for c in cyc:
        t = str(c.get("close_time") or "")[:19]
        if not t:
            continue
        h = "a" if t < mid_iso else "b"
        out[h]["income"] += float(c.get("profit") or 0.0)
        out[h]["trades"] += 1
        out[h]["lots"].append(float(c.get("lot_seconds") or 0.0))

    # --- глубины корзин и пол: по часам
    for nm, dirn in SIDES:
        cur = hc.get(nm) or {}
        he = [int(x) for x in (cur.get("hour_epoch") or [])]
        fm = cur.get("floating_min") or []
        if not he:
            continue
        h0, step, n = he[0], 3600, len(he)
        for half in ("a", "b"):
            worst = 0.0
            for h, v in zip(he, fm):
                if v is None:
                    continue
                if (h < mid) if half == "a" else (h >= mid):
                    worst = min(worst, float(v))
            out[half]["hour_floor"] = max(out[half]["hour_floor"], abs(worst))
        for c in cyc:
            if int(c.get("direction") or 0) != dirn:
                continue
            a = _ts(c.get("open_time"))
            if a is None:
                continue
            b = _ts(c.get("close_time"), he[-1])
            i0 = max(0, (a - h0) // step)
            i1 = min(n - 1, (b - h0) // step)
            if i1 < i0:
                continue
            spans = False
            for half in ("a", "b"):
                worst = 0.0
                seen = False
                for i in range(int(i0), int(i1) + 1):
                    hh = he[i]
                    if ((hh < mid) if half == "a" else (hh >= mid)):
                        seen = True
                        v = fm[i]
                        if v is not None and float(v) < worst:
                            worst = float(v)
                if seen:
                    out[half]["depths"].append(-worst)
                    spans = spans or (half == "b")
            if a < mid <= b:
                out["straddle"] += 1

    for half in ("a", "b"):
        h = out[half]
        h["floor"] = max(h["depths"]) if h["depths"] else 0.0
        h["ipf"] = (h["income"] / h["floor"]) if h["floor"] > _EPS else 0.0
        h["n_eff_floor"] = kish(h["depths"])
        h["n_eff_exp"] = kish(h["lots"])
        h["rel_se"], h["q"], h["m"] = rel_se_of(h["depths"])
        h["s"] = abs(h["ipf"]) * h["rel_se"]
        h["baskets"] = len(h["depths"])
        h["wire_gap"] = abs(h["floor"] - h["hour_floor"])
    return out


def card_paths(path: str, limit: int = 0) -> list:
    root = path if os.path.isabs(path) else os.path.join(ROOT, path)
    ps = sorted(glob.glob(os.path.join(root, "*.json"))
                + glob.glob(os.path.join(root, "*.json.gz")))
    ps = [p for p in ps if "experiment_manifest" not in os.path.basename(p)]
    return ps[:limit] if limit else ps


def read_leg(sym: str, side: str, path: str, limit: int = 0) -> list:
    """Карточки читаются по одной и отпускаются: пул одной ноги - около 120 МБ."""
    from python_bridge.catalog import cardfile
    rows = []
    for p in card_paths(path, limit):
        name = os.path.basename(p).split(".")[0]
        try:
            card = cardfile.read_json(p)
        except Exception as exc:                                # noqa: BLE001
            print("[T-359c] %s не прочиталась (%s)" % (name, str(exc)[:60]),
                  flush=True)
            continue
        pay = card.get("payload") or card
        if not (pay.get("cycles") or []):
            del card
            continue
        h = card_halves(card, side)
        del card
        if not h:
            continue
        h["name"] = name
        rows.append(h)
        print("  .%s" % ("" if len(rows) % 20 else " %d" % len(rows)),
              end="", flush=True)
    print("", flush=True)
    return rows


# -------------------------------------------------------------------- счёт --

def shrink_pool(rows: list, src: str) -> dict:
    """Эмпирический Байес по ОТБОРОЧНОЙ половине. Ни одного свободного числа."""
    x = [r[src]["ipf"] for r in rows]
    s2 = [r[src]["s"] ** 2 for r in rows]
    mu = median(x)
    var_b = variance(x)
    mean_s2 = (sum(s2) / len(s2)) if s2 else 0.0
    tau2 = max(0.0, var_b - mean_s2)
    out = {"mu": mu, "tau2": tau2, "var_between": var_b, "mean_s2": mean_s2,
           "collapsed": bool(tau2 <= _EPS), "w": [], "shrunk": []}
    for xi, si2 in zip(x, s2):
        w = (tau2 / (tau2 + si2)) if (tau2 + si2) > _EPS else 1.0
        out["w"].append(w)
        out["shrunk"].append(w * xi + (1.0 - w) * mu)
    return out


def rank_of(vals: list) -> list:
    """Места (0 - лучший) по убыванию значения."""
    order = sorted(range(len(vals)), key=lambda i: -vals[i])  # rank:ok - места считаются ДЛЯ ИЗМЕРЕНИЯ сдвига между двумя мерами; ни один конфиг отсюда в запуск не идёт
    pos = [0] * len(vals)
    for place, i in enumerate(order):
        pos[i] = place
    return pos


def arms(rows: list, src: str, dst: str, sh: dict, seed: int = 42) -> dict:
    """Четыре руки, все построены ТОЛЬКО на отборочной половине, суд на чужой.

    СЫРАЯ    - лучший по действующему критерию;
    УСАЖЕННАЯ- лучший по ipf_shrunk; при СХЛОПНУВШЕМСЯ tau2 усадка делает всех
               кандидатов равными mu, и рука обязана ОТКАЗАТЬ, а не тянуть
               первого по списку: отказ - это и есть её ответ;
    ВОРОТА   - лучший по СЫРОМУ ipf среди допущенных (w >= 0.5): гибрид формы
               "ворота плюс метрика", единственной, что в проекте работала;
    ЖРЕБИЙ   - контрольная рука, часть опыта, а не довесок.

    rank:ok - выбор руки здесь и есть ИЗМЕРЯЕМЫЙ предмет опыта (переставляет ли
    усадка выбор и в какую сторону), результат идёт в отчёт, а не в кампанию.
    """
    shrunk = sh["shrunk"]
    raw = [r[src]["ipf"] for r in rows]
    out_dst = [r[dst]["ipf"] for r in rows]
    i_raw = max(range(len(rows)), key=lambda i: raw[i])       # rank:ok - см. докстринг
    rnd = random.Random(seed)
    draws = [out_dst[rnd.randrange(len(rows))] for _ in range(RANDOM_DRAWS)]
    out = {"raw_pick": rows[i_raw]["name"], "raw_dst": out_dst[i_raw],
           "random_median": median(draws), "pool_median_dst": median(out_dst),
           "shr_refused": bool(sh["collapsed"]), "gate_refused": False}
    if sh["collapsed"]:
        out.update({"shr_pick": "-", "shr_dst": None, "same_pick": None})
    else:
        i_shr = max(range(len(rows)), key=lambda i: shrunk[i])  # rank:ok - см. докстринг
        out.update({"shr_pick": rows[i_shr]["name"], "shr_dst": out_dst[i_shr],
                    "same_pick": bool(i_raw == i_shr)})
    adm = [i for i in range(len(rows)) if sh["w"][i] >= ADMIT_W]
    if adm:
        i_g = max(adm, key=lambda i: raw[i])                  # rank:ok - см. докстринг
        out.update({"gate_pick": rows[i_g]["name"], "gate_dst": out_dst[i_g],
                    "gate_same": bool(i_g == i_raw), "gate_n": len(adm)})
    else:
        out.update({"gate_pick": "-", "gate_dst": None, "gate_same": None,
                    "gate_n": 0, "gate_refused": True})
    return out


def measure_leg(sym: str, side: str, rows: list) -> dict:
    out = {"symbol": sym, "side": side, "cards": len(rows),
           "mid": rows[0]["mid"] if rows else "-",
           "straddle": sum(r["straddle"] for r in rows),
           "wire_gap": max((max(r["a"]["wire_gap"], r["b"]["wire_gap"])
                            for r in rows), default=0.0),
           "dirs": {}}
    for src, dst, tag in (("a", "b", "вперёд"), ("b", "a", "назад")):
        sh = shrink_pool(rows, src)
        # ЧЕСТНАЯ ПРЕДПРОВЕРКА ТРЕБУЕТ ОДНОЙ И ТОЙ ЖЕ МЕРЫ НА ОБЕИХ ПОЛОВИНАХ.
        # Судить усаженную меру по СЫРОМУ ipf чужой половины нельзя: усадка
        # двигает число на отборочной, дрейф от этого растёт механически, и
        # прибор наказал бы устройство за собственную арифметику. Поэтому на
        # судебной половине усадка считается заново, СВОИМ пулом.
        sh_dst = shrink_pool(rows, dst)
        raw = [r[src]["ipf"] for r in rows]
        shr = sh["shrunk"]
        dstv = [r[dst]["ipf"] for r in rows]
        r_raw, r_shr = rank_of(raw), rank_of(shr)
        moves = [abs(a - b) for a, b in zip(r_raw, r_shr)]
        top = 10 if len(rows) >= 20 else max(2, len(rows) // 4)
        set_raw = {i for i in range(len(rows)) if r_raw[i] < top}
        set_shr = {i for i in range(len(rows)) if r_shr[i] < top}
        drift = [abs(dstv[i] - raw[i]) for i in range(len(rows))]
        s_src = [r[src]["s"] for r in rows]
        rse = [r[src]["rel_se"] for r in rows]
        rel_drift = [drift[i] / abs(raw[i]) if abs(raw[i]) > _EPS else 0.0
                     for i in range(len(rows))]
        nef = [r[src]["n_eff_floor"] for r in rows]
        nex = [r[src]["n_eff_exp"] for r in rows]
        # ПОЛОВИНЫ ПО ОШИБКЕ: прямая проверка премиссы устройства без ранговых
        # ухищрений - шумные обязаны дрейфовать сильнее спокойных.
        order_s = sorted(range(len(rows)), key=lambda i: s_src[i])  # rank:ok - деление пула пополам ДЛЯ ИЗМЕРЕНИЯ, конфиг отсюда не берётся
        half = len(order_s) // 2
        lo_s = [drift[i] for i in order_s[:half]]
        hi_s = [drift[i] for i in order_s[len(order_s) - half:]]
        out["dirs"][tag] = {
            "mu": sh["mu"], "tau2": sh["tau2"], "collapsed": sh["collapsed"],
            "var_between": sh["var_between"], "mean_s2": sh["mean_s2"],
            "drift_lo_s": median(lo_s), "drift_hi_s": median(hi_s),
            "rho_relse_reldrift": round(rank_signal.spearman(rse, rel_drift), 3),
            "w_med": median(sh["w"]), "w_min": min(sh["w"]), "w_max": max(sh["w"]),
            "admitted": sum(1 for w in sh["w"] if w >= ADMIT_W),
            "neff_floor_med": median(nef), "neff_exp_med": median(nex),
            "baskets_med": median([r[src]["baskets"] for r in rows]),
            "q_med": median([r[src]["q"] for r in rows]),
            "rho_raw_shrunk": round(rank_signal.spearman(raw, shr), 3),
            "move_med": median(moves), "move_max": max(moves),
            "top_kept": len(set_raw & set_shr), "top_n": top,
            "sig_raw": rank_signal.signal(raw, dstv, "%s ipf" % sym),
            "sig_shr": rank_signal.signal(shr, sh_dst["shrunk"],
                                          "%s ipf_shrunk" % sym),
            "sig_shr_vs_raw": rank_signal.signal(shr, dstv,
                                                 "%s shrunk -> ipf" % sym),
            "rho_s_drift": round(rank_signal.spearman(s_src, drift), 3),
            "rho_neff_drift": round(rank_signal.spearman(nef, drift), 3),
            "rho_nexp_drift": round(rank_signal.spearman(nex, drift), 3),
            "rho_nexp_nfloor": round(rank_signal.spearman(nex, nef), 3),
            "arms": arms(rows, src, dst, sh),
        }
    return out


# ------------------------------------------------------------------ отчёт --

def render(legs: list, corpus: str) -> str:
    L = ["T-359: ВТОРАЯ МЕРА КАК ДОВЕРИЕ К ПЕРВОЙ - ЗАМЕР НА ГОТОВЫХ КАРТОЧКАХ",
         "корпус: %s" % corpus, "",
         "ЭПИЗОД = КОРЗИНА (на одной стороне корзины не пересекаются во времени).",
         "n_eff - участие Киша по глубинам корзин; q = вторая глубина / первая;",
         "s = |ipf| x (m-1)/m x (1-q) - ошибка критерия от складного ножа по полу;",
         "w = tau2/(tau2+s^2) - вес собственного измерения против разброса пула.", ""]
    for lg in legs:
        L += ["=" * 92,
              "%s %s: карточек %d, середина окна %s, корзин через середину %d"
              % (lg["symbol"], lg["side"], lg["cards"], lg["mid"], lg["straddle"]),
              "  сверка проводки: max(глубина корзины) против пола по часам, "
              "худшее расхождение %.6f" % lg["wire_gap"]]
        for tag in ("вперёд", "назад"):
            d = lg["dirs"][tag]
            a = d["arms"]
            L += ["",
                  "  %s. mu %.3f; разброс между кандидатами %.4f, средняя s^2 %.4f "
                  "-> tau2 %.4f%s"
                  % (tag, d["mu"], d["var_between"], d["mean_s2"], d["tau2"],
                     "  <== СХЛОПНУЛСЯ: шум кандидата больше разброса пула"
                     if d["collapsed"] else ""),
                  "    корзин у медианного кандидата %.0f, n_eff %.1f, q %.3f"
                  % (d["baskets_med"], d["neff_floor_med"], d["q_med"]),
                  "    вес w: медиана %.3f, от %.3f до %.3f; допущено (w >= %.1f) %d из %d"
                  % (d["w_med"], d["w_min"], d["w_max"], ADMIT_W,
                     d["admitted"], lg["cards"]),
                  "    ПЕРЕСТАНОВКА: rho(ipf, ipf_shrunk) %+.3f, сдвиг мест медиана %.0f, "
                  "максимум %d, верхняя %d сохранилась на %d"
                  % (d["rho_raw_shrunk"], d["move_med"], d["move_max"],
                     d["top_n"], d["top_kept"]),
                  "    ПРЕДПРОВЕРКА ipf:        rho %+.3f, d/s %s -> %s"
                  % (d["sig_raw"].get("rho", 0.0),
                     _r(d["sig_raw"].get("ratio")), d["sig_raw"]["verdict"]),
                  "    ПРЕДПРОВЕРКА ipf_shrunk (усадка на ОБЕИХ половинах): "
                  "rho %+.3f, d/s %s -> %s"
                  % (d["sig_shr"].get("rho", 0.0),
                     _r(d["sig_shr"].get("ratio")), d["sig_shr"]["verdict"]),
                  "      она же против СЫРОГО ipf чужой половины: rho %+.3f, d/s %s"
                  % (d["sig_shr_vs_raw"].get("rho", 0.0),
                     _r(d["sig_shr_vs_raw"].get("ratio"))),
                  "    ДОВЕРИЕ ПРОТИВ ДРЕЙФА (премисса устройства): дрейф у спокойной "
                  "половины %.3f, у шумной %.3f" % (d["drift_lo_s"], d["drift_hi_s"]),
                  "      rho(s, дрейф) %+.3f; rho(rel_se, дрейф/|ipf|) %+.3f; "
                  "rho(n_eff, дрейф) %+.3f; rho(n_eff лото-сек, дрейф) %+.3f"
                  % (d["rho_s_drift"], d["rho_relse_reldrift"],
                     d["rho_neff_drift"], d["rho_nexp_drift"]),
                  "    СТРУКТУРА ПРОТИВ ПОЛА: rho(n_eff лото-секунд, n_eff глубин) %+.3f"
                  % d["rho_nexp_nfloor"],
                  "    РУКИ на чужой половине:",
                  "      сырая      %8.3f  (%s)" % (a["raw_dst"], a["raw_pick"]),
                  "      усаженная  %8s  (%s)%s"
                  % (("ОТКАЗ" if a["shr_refused"] else "%.3f" % a["shr_dst"]),
                     a["shr_pick"],
                     "  - ТОТ ЖЕ КОНФИГ" if a.get("same_pick") else ""),
                  "      ворота w   %8s  (%s, допущено %d)%s"
                  % (("ОТКАЗ" if a["gate_refused"] else "%.3f" % a["gate_dst"]),
                     a["gate_pick"], a["gate_n"],
                     "  - ТОТ ЖЕ КОНФИГ" if a.get("gate_same") else ""),
                  "      жребий     %8.3f  (медиана %d бросков), медиана пула %.3f"
                  % (a["random_median"], RANDOM_DRAWS, a["pool_median_dst"])]
        L.append("")
    L += summary(legs)
    return chr(10).join(L) + chr(10)


def _r(x):
    return ("%.2f" % x) if x is not None else "-"


def summary(legs: list) -> list:
    """Сводка СЧЁТОМ, а не средним: клетка - нога x сторона разреза."""
    cells = [(lg, tag) for lg in legs for tag in ("вперёд", "назад")]
    n = len(cells)
    A = [lg["dirs"][t]["arms"] for lg, t in cells]
    D = [lg["dirs"][t] for lg, t in cells]
    live = [a for a in A if not a["shr_refused"]]
    same = sum(1 for a in live if a["same_pick"])
    shr_win = sum(1 for a in live if a["shr_dst"] > a["raw_dst"])
    raw_win = sum(1 for a in live if a["shr_dst"] < a["raw_dst"])
    gl = [a for a in A if not a["gate_refused"]]
    g_same = sum(1 for a in gl if a["gate_same"])
    g_win = sum(1 for a in gl if a["gate_dst"] > a["raw_dst"])
    g_lose = sum(1 for a in gl if a["gate_dst"] < a["raw_dst"])
    shr_vs_rnd = sum(1 for a in live if a["shr_dst"] > a["random_median"])
    raw_vs_rnd = sum(1 for a in A if a["raw_dst"] > a["random_median"])
    g_vs_rnd = sum(1 for a in gl if a["gate_dst"] > a["random_median"])
    allow_raw = sum(1 for d in D if d["sig_raw"]["allowed"])
    allow_shr = sum(1 for d in D if d["sig_shr"]["allowed"])
    pos_drift = sum(1 for d in D if d["rho_s_drift"] > 0)
    strong = sum(1 for d in D if d["rho_s_drift"] > 0.4)
    hi_more = sum(1 for d in D if d["drift_hi_s"] > d["drift_lo_s"])
    rel_pos = sum(1 for d in D if d["rho_relse_reldrift"] > 0)
    rel_strong = sum(1 for d in D if d["rho_relse_reldrift"] > 0.4)
    nx = sum(1 for d in D if d["rho_nexp_nfloor"] > 0.4)
    coll = sum(1 for d in D if d["collapsed"])
    # МОЖЕТ ЛИ УСТРОЙСТВО ПРЕДСКАЗАТЬ ВЕРДИКТ ПРЕДПРОВЕРКИ, НЕ ВИДЯ ЧУЖОЙ ПОЛОВИНЫ.
    # Порог правила - тот же 0.5, что у допуска; база сравнения - постоянный
    # ответ, который в 10 клетках даёт max(разрешено, запрещено) попаданий.
    act = [d["sig_raw"]["allowed"] for d in D]
    pred = [d["w_med"] >= ADMIT_W for d in D]
    agree = sum(1 for p, a in zip(pred, act) if p == a)
    trivial = max(sum(act), n - sum(act))
    catch = sum(1 for d, a in zip(D, act) if d["collapsed"] and not a)
    false_alarm = sum(1 for d, a in zip(D, act) if d["collapsed"] and a)
    forbidden = n - sum(act)
    return ["=" * 92, "СЧЁТ ПО КЛЕТКАМ (клетка - нога x сторона разреза, всего %d)" % n,
            "  ПРЕМИССА УСТРОЙСТВА: шумная половина дрейфует сильнее спокойной "
            "в %d клетках из %d" % (hi_more, n),
            "    rho(s, дрейф) > 0 в %d клетках, из них выше +0.4 в %d"
            % (pos_drift, strong),
            "    без влияния |ipf|: rho(rel_se, дрейф/|ipf|) > 0 в %d клетках, "
            "выше +0.4 в %d" % (rel_pos, rel_strong),
            "  ПРЕДСКАЗАНИЕ ВЕРДИКТА ПРЕДПРОВЕРКИ БЕЗ ЧУЖОЙ ПОЛОВИНЫ "
            "(правило: медиана w >= %.1f): совпало %d из %d, постоянный ответ дал бы %d"
            % (ADMIT_W, agree, n, trivial),
            "  tau2 схлопнулся (усадка ОТКАЗЫВАЕТ ранжировать) в %d клетках из %d: "
            "поймано запретов %d из %d, ложных тревог %d"
            % (coll, n, catch, forbidden, false_alarm),
            "  усадка не тронула выбор руки: %d из %d считанных" % (same, len(live)),
            "  усаженная рука лучше сырой: %d, хуже: %d (из %d считанных)"
            % (shr_win, raw_win, len(live)),
            "  ворота w не тронули выбор: %d из %d; лучше сырой %d, хуже %d"
            % (g_same, len(gl), g_win, g_lose),
            "  лучше жребия: сырая %d из %d, усаженная %d из %d, ворота %d из %d"
            % (raw_vs_rnd, n, shr_vs_rnd, len(live), g_vs_rnd, len(gl)),
            "  предпроверка разрешает ранжировать: сырой ipf %d из %d, усаженный %d из %d"
            % (allow_raw, n, allow_shr, n),
            "  rho(n_eff лото-секунд, n_eff глубин) выше +0.4 в %d клетках из %d"
            % (nx, n),
            "",
            "ЧИТАТЬ ТАК: клетки НЕ независимы - их по две на ногу и все с одной ленты;",
            "пять ног дают пять независимых наблюдений, а не десять."]


# -------------------------------------------------------------- самопроверка --

def self_test() -> int:
    bad = []
    # 1. Киш: сто равных -> 100, один доминирующий -> около 1
    if abs(kish([1.0] * 100) - 100.0) > 1e-6:
        bad.append("Киш на ста равных дал %.3f" % kish([1.0] * 100))
    if kish([1000.0] + [0.001] * 99) > 1.01:
        bad.append("Киш на одном доминирующем дал %.3f" % kish([1000.0] + [0.001] * 99))
    if kish([]) != 0.0 or kish([0.0, 0.0]) != 0.0:
        bad.append("Киш на пустом/нулевом входе не отдал ноль")
    # 2. складной нож по максимуму: точная формула против прямого перебора
    for d in ([10.0, 9.0, 1.0], [10.0, 2.0, 2.0, 2.0], [5.0, 5.0], [7.0]):
        rel, q, m = rel_se_of(d)
        if m >= 2:
            lo = sorted(d, reverse=True)
            jack = [max(lo[:i] + lo[i + 1:]) for i in range(len(lo))]
            mean = sum(jack) / len(jack)
            var = (m - 1.0) / m * sum((v - mean) ** 2 for v in jack)
            if abs(rel * lo[0] - var ** 0.5) > 1e-9:
                bad.append("складной нож %s: формула %.9f, перебор %.9f"
                           % (d, rel * lo[0], var ** 0.5))
        elif rel != 1.0:
            bad.append("один эпизод дал rel_se %.3f вместо 1.0" % rel)
    # 3. усадка: кандидат с нулевой ошибкой НЕ садится, с огромной - садится к mu
    rows = [{"a": {"ipf": v, "s": s}} for v, s in
            ((1.0, 0.0), (2.0, 0.0), (3.0, 0.0), (9.0, 100.0))]
    sh = shrink_pool(rows, "a")
    if abs(sh["shrunk"][0] - 1.0) > 1e-6:
        bad.append("кандидат без ошибки сел: %.4f вместо 1.0" % sh["shrunk"][0])
    if abs(sh["shrunk"][3] - sh["mu"]) > 0.5:
        bad.append("кандидат с огромной ошибкой не сел к mu: %.3f против %.3f"
                   % (sh["shrunk"][3], sh["mu"]))
    if not (0.0 <= sh["w"][3] <= 0.05):
        bad.append("вес шумного кандидата %.3f, а должен быть около нуля" % sh["w"][3])
    # 4. ТОЖДЕСТВО ПОЛА: синтетическая карточка, две корзины, глубины 30 и 10
    h0 = 1654041600
    he = [h0 + 3600 * i for i in range(8)]
    card = {"payload": {
        "hourly_curves": {
            "long": {"hour_epoch": he,
                     "floating_min": [0, -30, -5, 0, 0, -10, -2, 0],
                     "margin_close": [0] * 8},
            "short": {"hour_epoch": he, "floating_min": [0] * 8,
                      "margin_close": [0] * 8}},
        "cycles": [
            {"direction": 1, "levels": 5, "profit": 7.0, "lot_seconds": 900.0,
             "open_time": _iso(he[1]), "close_time": _iso(he[2])},
            {"direction": 1, "levels": 2, "profit": 3.0, "lot_seconds": 100.0,
             "open_time": _iso(he[5]), "close_time": _iso(he[6])}]}}
    h = card_halves(card, "buy")
    if abs(h["a"]["floor"] - 30.0) > 1e-9 or abs(h["b"]["floor"] - 10.0) > 1e-9:
        bad.append("пол половин %.3f/%.3f вместо 30/10"
                   % (h["a"]["floor"], h["b"]["floor"]))
    if h["a"]["wire_gap"] > 1e-9 or h["b"]["wire_gap"] > 1e-9:
        bad.append("тождество max(глубина) == пол по часам не держится")
    if abs(h["a"]["ipf"] - 7.0 / 30.0) > 1e-9:
        bad.append("ipf половины A %.4f вместо %.4f" % (h["a"]["ipf"], 7.0 / 30.0))
    # 5. корзина ЧЕРЕЗ середину: считается в обеих половинах, пересечение видно
    card2 = {"payload": {
        "hourly_curves": {
            "long": {"hour_epoch": he, "floating_min": [0, -8, -40, -3, -6, 0, 0, 0]},
            "short": {"hour_epoch": he, "floating_min": [0] * 8}},
        "cycles": [{"direction": 1, "levels": 9, "profit": -4.0,
                    "lot_seconds": 5000.0, "open_time": _iso(he[1]),
                    "close_time": _iso(he[4])}]}}
    h2 = card_halves(card2, "buy")
    if h2["straddle"] != 1:
        bad.append("корзина через середину не сосчитана (%d)" % h2["straddle"])
    if abs(h2["a"]["floor"] - 40.0) > 1e-9 or abs(h2["b"]["floor"] - 6.0) > 1e-9:
        bad.append("обрезка корзины половиной дала %.1f/%.1f вместо 40/6"
                   % (h2["a"]["floor"], h2["b"]["floor"]))
    if bad:
        print("САМОПРОВЕРКА t359_confidence_shrink: ПРОВАЛ")
        for b in bad:
            print("  - " + b)
        return 1
    print("САМОПРОВЕРКА t359_confidence_shrink: норма")
    return 0


def _iso(ep: int) -> str:
    return _dt.datetime.utcfromtimestamp(ep).strftime("%Y-%m-%dT%H:%M:%S") + ".000000000"


# -------------------------------------------------------------------- вход --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--symbol", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--t351", action="store_true",
                    help="корпус рук T-351 вместо пула T-274")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    if getattr(args, "self_test", False):
        return self_test()

    legs_src = T351_LEGS if args.t351 else LEGS
    corpus = ("руки T-351 (run_catalog/T351_PARTIAL_*)" if args.t351
              else "пул T-274 (run_catalog/T274_POOL_*), по сто карточек на ногу")
    todo = [l for l in legs_src
            if not args.symbol or l[0].upper() == args.symbol.upper()]
    legs = []
    for sym, side, path in todo:
        print("[T-359c] %s %s <- %s" % (sym, side, path), flush=True)
        rows = read_leg(sym, side, path, args.limit)
        if len(rows) < 4:
            print("[T-359c] %s: карточек %d, меньше четырёх - пропуск"
                  % (sym, len(rows)), flush=True)
            continue
        legs.append(measure_leg(sym, side, rows))
    if not legs:
        print("[T-359c] нечего считать")
        return 1
    txt = render(legs, corpus)
    sys.stdout.write(txt)
    stem = args.out or os.path.join(
        ROOT, "docs", "reports",
        "T359_confidence_shrink%s" % ("_t351" if args.t351 else ""))
    with io.open(stem + ".txt", "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(txt)
    with io.open(stem + ".json", "w", encoding="utf-8", newline=chr(10)) as f:
        json.dump(legs, f, ensure_ascii=False, indent=1)
    print("[T-359c] записано: %s.txt / .json" % stem)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
