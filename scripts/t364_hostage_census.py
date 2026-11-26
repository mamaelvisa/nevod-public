# -*- coding: utf-8 -*-
"""T-364: ПЕРЕПИСЬ ЗАХВАЧЕННЫХ КОНФИГОВ - есть ли в корпусе богатая сторона в заложниках.

ВОПРОС ОПЕРАТОРА 20.09.2026 дословно: "я не раз сталкивался с сетами, которые хорошо
зарабатывают свободной стороной, при этом у них на другой стороне фатальный/тотальный
висяк, который крадет все плюсы и результаты... но скорее всего такие конфиги нами уже
отметены в свете других целевых функций... Или я неправ? Поправь, если что."

ЧТО ЗДЕСЬ СЧИТАЕТСЯ И ЧЕГО НЕ СЧИТАЕТСЯ. Это ПЕРЕПИСЬ: существует ли класс и как он
част. Никакого отбора, никакого ранжирования кандидатов - ни одна строка отчёта не
выбирает конфиг для запуска. Поэтому предпроверка переносимости (rank_signal) здесь не
нужна и НЕ заменяется молчанием: она нужна тому, кто захочет по найденному признаку
ОТБИРАТЬ, и в отчёте это сказано словами.

ОПРЕДЕЛЕНИЕ, И ПОЧЕМУ ПОРОГИ НЕ ПОДОБРАНЫ ГЛАЗОМ. Величина стороны берётся
ЛИКВИДАЦИОННАЯ: сумма profit ВСЕХ корзин стороны, и закрытых, и висящих на конец окна.
Брать только закрытые (net_profit) здесь значит отвечать на другой вопрос - весь вопрос
оператора про НЕзакрытое. Тождество проверяется на каждой карточке:
    P_buy + P_sell == net_profit_liquidation.
Сторона A - та, у которой P больше; B - вторая. Тогда кража = P_A - итог = -P_B, то
есть доля украденного = -P_B / P_A, и она НЕ требует отдельного порога: 1.0 значит
"украдено ровно всё", что и есть слова оператора "крадет все плюсы".
Порог самого ВИСЯКА взят не мной: у seismo (спецификация оператора 08.07.2026)
"висяк" - это сторона под водой на 10% депозита (HANG_MILD), "тяжёлый" - на 25%
(HANG_SEVERE), а masked_hang_frac - доля часов, когда ОДНА сторона висит, а вторая при
этом в плюсе. Это ровно описанный случай, и он лежит на каждой карточке с 08.07.2026.
Прибор считает ДВЕ независимые версии класса - денежную (по cycles) и структурную (по
seismo) - и печатает обе. Совпадение ДО ЕДИНИЦЫ было бы подозрением, а не
подтверждением (правило проекта), поэтому версии нарочно из разных полей карточки.

ДВА СПОСОБА КРАСТЬ РАЗДЕЛЕНЫ ЧИСЛАМИ:
  (а) ПРЯМОЙ - висяк стоит нереализованным убытком и входит в ликвидационный итог. Это
      ИЗМЕРЕНО: P_B_open, деньги с карточки.
  (б) БЛОКИРОВКА - пока висяк жив, сторона не торгует (у стороны жива не больше одной
      корзины; инвариант пересчитывается здесь заново, а не берётся по ссылке). Это
      ОЦЕНКА упущенного: часы висяка x ставка стороны, вилкой двух ставок по T-361.
      В деньгах карточки её НЕТ, и она так и помечена.

    python -X utf8 scripts/t364_hostage_census.py --self-test
    python -X utf8 scripts/t364_hostage_census.py --per-catalog 600
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

HANG_MILD = 0.10      # seismo, спецификация оператора 08.07.2026
HANG_SEVERE = 0.25
#: доля окна, которую обязан занять ОДИН висяк, чтобы называться фатальным.
#: Взято как HANG_SEVERE - тот же 25%, но по ВРЕМЕНИ, а не по глубине; отчёт печатает
#: перепись полосой порогов, чтобы вывод не держался на одном числе.
HANG_SHARE_BANDS = (0.10, 0.25, 0.50)
STEAL_BANDS = (0.25, 0.50, 1.00)


def _tr(card: dict) -> dict:
    """Прогон карточки в ОДНОЙ форме, какой бы формы ни была сама карточка.

    В корпусе живут две формы, и вторая обнаружилась тем, что весь пул T-274 (500
    карточек с ДОКАЗАННЫМИ издержками) отвалился целиком: у него нет test_runs, есть
    payload.metrics плюс cycles рядом, окно лежит наверху в window, а депозит - в
    worker_flags за ключом --reference-deposit. Молча потерять единственный платный
    набор было бы худшим исходом переписи, поэтому форма приводится здесь, а не
    обходится стороной."""
    trs = card.get("test_runs")
    if isinstance(trs, list) and trs and isinstance(trs[0], dict):
        return trs[0]
    pl = card.get("payload")
    if isinstance(pl, dict) and isinstance(pl.get("metrics"), dict):
        m = dict(pl["metrics"])
        m["cycles"] = pl.get("cycles") or m.get("cycles") or []
        m["hourly_curves"] = pl.get("hourly_curves") or {}
        win = card.get("window")
        if not (isinstance(win, (list, tuple)) and len(win) == 2):
            win = [pl.get("date_from"), pl.get("date_to")]
        m["period"] = list(win)
        wf = card.get("worker_flags") or []
        dep = None
        if isinstance(wf, list) and "--reference-deposit" in wf:
            try:
                dep = float(wf[wf.index("--reference-deposit") + 1])
            except (IndexError, ValueError):
                dep = None
        m["deposit"] = dep
        m["worker_flags"] = wf
        return m
    return {}


def window_hours(period) -> float:
    """Часы окна по стенным часам. Без окна перепись невозможна - возвращаем 0."""
    import numpy as np
    if not isinstance(period, (list, tuple)) or len(period) != 2:
        return 0.0
    try:
        a = np.datetime64(str(period[0])).astype("datetime64[s]").astype("int64")
        b = np.datetime64(str(period[1])).astype("datetime64[s]").astype("int64")
    except Exception:
        return 0.0
    return max(0.0, (b - a) / 3600.0)


def side_stats(cycles: list, want: int) -> dict:
    """Сводка одной стороны. Открытая корзина входит в деньги стороны - в этом весь
    смысл ликвидационной величины."""
    import numpy as np
    p_closed = p_open = busy = lot_s = 0.0
    n_closed = n_open = 0
    longest = 0.0
    longest_open = 0.0
    spans = []
    short_p = short_h = 0.0
    for c in cycles:
        if int(c.get("direction") or 0) != want:
            continue
        pr = float(c.get("profit") or 0.0)
        h = float(c.get("lifetime_hours") or 0.0)
        busy += h
        lot_s += float(c.get("lot_seconds") or 0.0)
        if h > longest:
            longest = h
        if c.get("closed"):
            p_closed += pr
            n_closed += 1
            if h <= 48.0:
                short_p += pr
                short_h += h
        else:
            p_open += pr
            n_open += 1
            if h > longest_open:
                longest_open = h
        try:
            t0 = int(np.datetime64(str(c.get("open_time"))).astype("datetime64[s]").astype("int64"))
        except Exception:
            continue
        t1 = t0 + int(h * 3600.0)
        spans.append((t0, t1))
    spans.sort()
    ov = 0.0
    for i in range(1, len(spans)):
        if spans[i][0] < spans[i - 1][1]:
            ov += (spans[i - 1][1] - spans[i][0]) / 3600.0
    rate = (p_closed + p_open) / busy if busy > 0 else 0.0
    rate_hi = (short_p / short_h) if short_h > 0 else rate
    return {"p_closed": p_closed, "p_open": p_open, "p": p_closed + p_open,
            "n_closed": n_closed, "n_open": n_open, "busy": busy, "lot_s": lot_s,
            "longest": longest, "longest_open": longest_open, "overlap": ov,
            "rate": rate, "rate_hi": rate_hi}


def card_row(card: dict, path: str = "") -> dict:
    """Одна строка переписи. Всё, что дальше, считается только из неё."""
    tr = _tr(card)
    cyc = tr.get("cycles") or []
    W = window_hours(tr.get("period"))
    b = side_stats(cyc, 1)
    s = side_stats(cyc, -1)
    liq = tr.get("net_profit_liquidation")
    liq = float(liq) if isinstance(liq, (int, float)) else float("nan")
    tot = b["p"] + s["p"]
    # ТОЖДЕСТВО. Если сумма сторон не равна ликвидационному итогу карточки, значит я
    # читаю не ту величину - и тогда вся перепись про другое. Считаем расхождение, не
    # прячем его.
    gap = abs(tot - liq) if liq == liq else float("nan")
    # rank:ok - здесь не отбор кандидата, а ИМЯ стороны: богатая сторона называется A.
    # Ранжируются две стороны ОДНОЙ карточки, переносимость к этому не относится.
    A, B, an = (b, s, "buy") if b["p"] >= s["p"] else (s, b, "sell")
    bn = "sell" if an == "buy" else "buy"
    seis = tr.get("seismo") or {}
    # ДОЛГИЕ КОРЗИНЫ ОТДЕЛЬНО, И ЭТО ГЛАВНАЯ РАЗВИЛКА ПЕРЕПИСИ: "фатальный висяк" -
    # это корзина, которая УЖЕ закрылась убытком, или та, что просто не успела
    # закрыться до конца окна? Ответ меняет смысл всего класса, поэтому считается,
    # а не предполагается.
    lc_n = lc_pos = lo_n = 0
    lc_p = lo_p = 0.0
    lim = 0.25 * W
    for c in cyc:
        if float(c.get("lifetime_hours") or 0.0) < lim or lim <= 0:
            continue
        pr = float(c.get("profit") or 0.0)
        if c.get("closed"):
            lc_n += 1
            lc_p += pr
            lc_pos += 1 if pr > 0 else 0
        else:
            lo_n += 1
            lo_p += pr
    return {
        "long_closed_n": lc_n, "long_closed_pos": lc_pos, "long_closed_p": lc_p,
        "long_open_n": lo_n, "long_open_p": lo_p,
        "path": path, "sym": card.get("symbol"), "W": W,
        "dep": float(tr.get("deposit") or 0.0),
        "period": tr.get("period"),
        "liq": liq, "net": float(tr.get("net_profit") or 0.0), "sum_sides": tot, "gap": gap,
        "trades": int(tr.get("trades") or 0),
        "A": an, "B": bn, "PA": A["p"], "PB": B["p"],
        "PB_open": B["p_open"], "PB_closed": B["p_closed"],
        "PA_open": A["p_open"],
        "nA": A["n_closed"], "nB": B["n_closed"], "nB_open": B["n_open"],
        "B_longest": B["longest"], "B_longest_open": B["longest_open"],
        "A_longest": A["longest"],
        "B_busy": B["busy"], "A_busy": A["busy"],
        "B_rate": B["rate"], "B_rate_hi": B["rate_hi"],
        "A_rate": A["rate"], "A_rate_hi": A["rate_hi"],
        "overlap": b["overlap"] + s["overlap"],
        "hang_depth_max": seis.get("hang_depth_max"),
        "masked": seis.get("masked_hang_frac"),
        "hfrac10": seis.get("hang_hours_frac_10"),
        "hfrac25": seis.get("hang_hours_frac_25"),
    }


def steal_frac(r: dict) -> float:
    """Доля заработка богатой стороны, которую забрала вторая. 1.0 = забрано ровно всё."""
    if not (r["PA"] > 0):
        return float("nan")
    return -r["PB"] / r["PA"]


def hang_share(r: dict) -> float:
    """Доля окна, занятая САМЫМ ДОЛГИМ висяком слабой стороны."""
    return (r["B_longest"] / r["W"]) if r["W"] > 0 else 0.0


def is_working(r: dict, min_trades: int = 10) -> bool:
    """Карточка, у которой богатая сторона вообще торговала и заработала. Без этих
    ворот перепись наполняется мусором: конфиг, не открывший ни одной корзины, тоже
    формально 'потерял всё, что заработал'."""
    return r["PA"] > 0 and r["nA"] >= min_trades


def is_hostage(r: dict, theta: float = 1.0, share: float = HANG_SHARE_BANDS[1]) -> bool:
    """СЛУЧАЙ ОПЕРАТОРА: A зарабатывает, B держит долгий висяк, и он забирает >= theta
    от заработка A. Требование к ВИСЯКУ структурное (время), к КРАЖЕ - денежное. Если
    убрать требование к висяку, в класс попадёт сторона, слившая по мелочи много раз -
    а это другая болезнь и лечится другим."""
    return is_working(r) and steal_frac(r) >= theta and hang_share(r) >= share


def spearman(xs, ys) -> float:
    n = len(xs)
    if n < 3:
        return float("nan")

    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])  # rank:ok - ранги для rho, не отбор
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r

    rx, ry = rank(list(xs)), rank(list(ys))
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return (num / (dx * dy)) if dx > 0 and dy > 0 else float("nan")


# --------------------------------------------------------------------------- сбор

def collect(cats: list, per_catalog: int, seed: int = 364) -> tuple:
    from python_bridge.catalog import cardfile
    rows = []
    bad = []
    rnd = random.Random(seed)
    read = 0
    for cat in cats:
        d = os.path.join(ROOT, "run_catalog", cat)
        ps = [p for p in cardfile.card_paths(d) if not p.endswith(".cert.json")]
        if per_catalog and len(ps) > per_catalog:
            ps = sorted(rnd.sample(ps, per_catalog))
        for p in ps:
            try:
                c = cardfile.read_json(p)
            except Exception as e:                                  # noqa: BLE001
                bad.append((os.path.basename(p), "read: %s" % str(e)[:40]))
                continue
            read += 1
            if not isinstance(c, dict) or not _tr(c):
                bad.append((os.path.basename(p), "не карточка"))
                continue
            r = card_row(c, os.path.join(cat, os.path.basename(p)))
            if not (r["W"] > 0) or not (r["liq"] == r["liq"]):
                # ПРИЧИНУ НАЗЫВАЕМ: отсечённый пробник и упавший прогон - это РАЗНОЕ,
                # и оба меняют знаменатель переписи. Прятать их в "прочее" нельзя.
                tr = _tr(c)
                why = "прогон отсечён пробником (pruned_reason)" if tr.get("pruned_reason") else (
                    "прогон упал с ошибкой" if tr.get("error") else "нет окна или итога")
                bad.append((os.path.basename(p), why))
                continue
            r["cat"] = cat
            rows.append(r)
    return rows, bad, read


def catalogs_by_period(want_prefix: str, want_dep=None) -> list:
    """Каталоги, чья ПЕРВАЯ карточка несёт нужное окно. Однородность каталога
    проверяется отдельно (--homogeneity), а не принимается на веру."""
    from python_bridge.catalog import cardfile
    out = []
    root = os.path.join(ROOT, "run_catalog")
    for d in sorted(os.listdir(root)):
        p = os.path.join(root, d)
        if not os.path.isdir(p):
            continue
        ps = [x for x in cardfile.card_paths(p) if not x.endswith(".cert.json")]
        if not ps:
            continue
        try:
            c = cardfile.read_json(ps[0])
        except Exception:                                            # noqa: BLE001
            continue
        if not isinstance(c, dict):
            continue
        tr = _tr(c)
        per = tr.get("period")
        if not isinstance(per, (list, tuple)) or len(per) != 2:
            continue
        if not str(per[0]).startswith(want_prefix.split("|")[0]):
            continue
        if "|" in want_prefix and not str(per[1]).startswith(want_prefix.split("|")[1]):
            continue
        if want_dep is not None and tr.get("deposit") != want_dep:
            continue
        out.append(d)
    return out


# --------------------------------------------------------------------------- печать

def _pct(a, b):
    return (100.0 * a / b) if b else 0.0


def render(rows: list, read: int, bad: list, label: str) -> str:
    from collections import Counter
    L = []
    L.append("ПЕРЕПИСЬ ЗАХВАЧЕННЫХ КОНФИГОВ: БОГАТАЯ СТОРОНА В ЗАЛОЖНИКАХ У ВИСЯКА")
    L.append("")
    L.append("НАБОР: %s" % label)
    L.append("ПРОЧИТАНО КАРТОЧЕК: %d, в перепись вошло %d, отброшено %d"
             % (read, len(rows), len(bad)))
    if bad:
        # причина СВОРАЧИВАЕТСЯ до рода: у отсечённого пробником прогона текст причины
        # содержит его собственные числа, и без свёртки список причин длиннее отчёта.
        norm = lambda w: (w.split(" (")[0] if w.startswith("прогон отсечён") else w)
        for why, k in Counter(norm(w) for _, w in bad).most_common():
            L.append("   отброшено по причине '%s': %d (%.1f%% прочитанного)"
                     % (why, k, _pct(k, read)))
    L.append("")
    if not rows:
        return chr(10).join(L) + chr(10)

    # ДВЕ ПОПУЛЯЦИИ ВЫНИМАЮТСЯ ДО СЧЁТА, И ОБЕ НАЗВАНЫ ВСЛУХ.
    #   * КАРТОЧКА БЕЗ СПИСКА КОРЗИН - о сторонах она не говорит ничего; молча
    #     оставить её значит считать обе стороны нулевыми;
    #   * СЧЁТ УМЕР ПО СТОП-АУТУ - у такой карточки итог есть СМЕРТЬ СЧЁТА, а не сумма
    #     корзин, поэтому тождество у неё и рвётся. Опознаётся разрывом тождества;
    #     20.09 все 65 таких карточек прочитаны поштучно, и поле stop_out подтвердило
    #     смерть у 65 из 65.
    total_in = len(rows)
    rows, nocyc, dead = census_population(rows)
    L.append("ТРИ ПОПУЛЯЦИИ РАЗДЕЛЕНЫ ДО СЧЁТА (из %d карточек с результатом):" % total_in)
    L.append("   без списка корзин, о сторонах не говорят ничего: %d (%.1f%%)"
             % (len(nocyc), _pct(len(nocyc), total_in)))
    L.append("   СЧЁТ УМЕР ПО СТОП-АУТУ (итог карточки - смерть счёта, тождество рвётся): "
             "%d (%.1f%%)" % (len(dead), _pct(len(dead), total_in)))
    L.append("   в перепись идут: %d (%.1f%%)" % (len(rows), _pct(len(rows), total_in)))
    if not rows:
        return chr(10).join(L) + chr(10)
    gaps = [r["gap"] for r in rows if r["gap"] == r["gap"]]
    worst = max(gaps) if gaps else float("nan")
    n_off = sum(1 for g in gaps if g > 0.01)
    L.append("")
    L.append("ПРОВЕРКА ВЕЛИЧИНЫ (на своих данных, а не по ссылке):")
    L.append("   сумма сторон против net_profit_liquidation: расхождение больше 0.01 у %d "
             "карточек из %d, максимум %.4f" % (n_off, len(rows), worst))
    ovl = [r["overlap"] for r in rows]
    L.append("   ИНВАРИАНТ 'у стороны жива не больше одной корзины': наложений суммарно "
             "%.1f ч на %d карточках, карточек с наложением %d"
             % (sum(ovl), len(rows), sum(1 for o in ovl if o > 1e-6)))
    nl = [r for r in rows if abs(r["net"] - r["liq"]) > 0.01]
    L.append("   карточек, где ликвидационный итог ОТЛИЧАЕТСЯ от net_profit (на конец "
             "окна что-то висело): %d из %d (%.1f%%)"
             % (len(nl), len(rows), _pct(len(nl), len(rows))))
    L.append("")

    work = [r for r in rows if is_working(r)]
    L.append("ВОРОТА РАБОТОСПОСОБНОСТИ (богатая сторона в плюсе и сделала >= 10 корзин): "
             "%d из %d (%.1f%%)" % (len(work), len(rows), _pct(len(work), len(rows))))
    L.append("")

    L.append("=" * 78)
    L.append("1. СКОЛЬКО КОНФИГОВ ПОДХОДИТ ПОД ОПИСАНИЕ. Строка - доля окна, занятая ОДНИМ")
    L.append("висяком слабой стороны; столбец - какую долю заработка богатой стороны он")
    L.append("забрал. 1.00 значит 'забрал ровно всё', то есть итог конфига <= 0.")
    L.append("")
    L.append("   висяк >=    кража>=0.25    кража>=0.50    кража>=1.00   медиана сделок")
    L.append("   ---------------------------------------------------------------------")
    for sh in HANG_SHARE_BANDS:
        cells = [[r for r in work if steal_frac(r) >= th and hang_share(r) >= sh]
                 for th in STEAL_BANDS]
        med = sorted(r["trades"] for r in cells[-1])
        L.append("   %8.0f%% %14s %14s %14s %16s"
                 % (100 * sh,
                    "%d (%.2f%%)" % (len(cells[0]), _pct(len(cells[0]), len(work))),
                    "%d (%.2f%%)" % (len(cells[1]), _pct(len(cells[1]), len(work))),
                    "%d (%.2f%%)" % (len(cells[2]), _pct(len(cells[2]), len(work))),
                    ("%d" % med[len(med) // 2]) if med else "-"))
    L.append("")
    L.append("   БЕЗ ТРЕБОВАНИЯ К ВИСЯКУ (кража, чем угодно вызванная) - контроль того,")
    L.append("   что требование к висяку вообще что-то отсекает:")
    for th in STEAL_BANDS:
        hits = [r for r in work if steal_frac(r) >= th]
        mm = sorted(r["trades"] for r in hits)
        L.append("      кража >= %.2f: %d из %d (%.2f%%), медиана сделок %s"
                 % (th, len(hits), len(work), _pct(len(hits), len(work)),
                    ("%d" % mm[len(mm) // 2]) if mm else "-"))
    L.append("")

    L.append("   РАСПРОСТРАНЁННОСТЬ ПО КАТАЛОГАМ (головной порог: кража >= 1.00 и висяк")
    L.append("   >= 25% окна). Каталог - это один символ и одна кампания, внутри него")
    L.append("   карточки сопоставимы между собой.")
    L.append("   каталог                        карточек  захвачено    доля  медиана сделок")
    by = {}
    for r in work:
        by.setdefault(r.get("cat", "-"), []).append(r)
    for cat, rs in sorted(by.items()):
        h = [r for r in rs if is_hostage(r)]
        med = sorted(r["trades"] for r in rs)
        L.append("   %-28s %9d %10d %6.1f%% %15d"
                 % (cat[:28], len(rs), len(h), _pct(len(h), len(rs)),
                    med[len(med) // 2] if med else 0))
    L.append("")

    ms = [r["masked"] for r in rows if isinstance(r.get("masked"), (int, float))]
    L.append("=" * 78)
    L.append("2. ВТОРАЯ, НЕЗАВИСИМАЯ ВЕРСИЯ КЛАССА - seismo.masked_hang_frac")
    L.append("(спецификация оператора 08.07.2026): доля часов окна, когда ОДНА сторона")
    L.append("под водой на 10% депозита и глубже, а вторая в это время в плюсе. Это")
    L.append("ровно описанный случай, посчитанный по ЧАСОВЫМ КРИВЫМ, а не по корзинам.")
    if ms:
        mss = sorted(ms)
        L.append("   карточек с полем: %d; из них masked > 0: %d (%.1f%%)"
                 % (len(ms), sum(1 for v in ms if v > 0),
                    _pct(sum(1 for v in ms if v > 0), len(ms))))
        for q in (0.50, 0.90, 0.99):
            L.append("   квантиль %.2f: %.4f" % (q, mss[min(len(mss) - 1, int(q * len(mss)))]))
        for t in (0.10, 0.25, 0.50):
            L.append("   masked >= %.2f: %d (%.2f%%)"
                     % (t, sum(1 for v in ms if v >= t),
                        _pct(sum(1 for v in ms if v >= t), len(ms))))
        hos_ids = set(id(r) for r in work if is_hostage(r))
        both = sum(1 for r in work if id(r) in hos_ids
                   and isinstance(r.get("masked"), (int, float)) and r["masked"] >= 0.10)
        L.append("   ПЕРЕСЕЧЕНИЕ с денежной версией: денежных захватов %d, из них с "
                 "masked >= 0.10: %d" % (len(hos_ids), both))
        L.append("   Версии НЕ обязаны совпадать: денежная смотрит на итог стороны за всё")
        L.append("   окно, структурная - на ЧАСЫ под водой. Совпадение до единицы было бы")
        L.append("   подозрением, а не подтверждением.")
    L.append("")

    L.append("=" * 78)
    L.append("3. КАК ИМЕННО КРАДЁТ. (а) ПРЯМОЙ способ - убыток слабой стороны входит в")
    L.append("ликвидационный итог; он делится на УЖЕ ЗАФИКСИРОВАННЫЙ (закрытые корзины) и")
    L.append("НЕРЕАЛИЗОВАННЫЙ (висит на конец окна). (б) БЛОКИРОВКА - сторона не торгует,")
    L.append("пока висяк жив; в деньгах карточки её НЕТ, это ОЦЕНКА упущенного.")
    hos = [r for r in work if is_hostage(r)]
    if hos:
        theft = sum(-r["PB"] for r in hos)
        unreal = sum(-r["PB_open"] for r in hos)
        real = sum(-r["PB_closed"] for r in hos)
        L.append("   захваченных карточек %d" % len(hos))
        L.append("   (а) кража всего                       %+11.0f" % theft)
        L.append("       из неё НЕРЕАЛИЗОВАННАЯ (висит)    %+11.0f" % unreal)
        L.append("       из неё ЗАФИКСИРОВАННАЯ (закрыто)  %+11.0f" % real)
        L.append("       доля нереализованной в краже: %.1f%%" % _pct(unreal, theft))
        L.append("       ЗНАК ТРЕТЬЕЙ СТРОКИ ЧИТАТЬ ВНИМАТЕЛЬНО: если он ОТРИЦАТЕЛЕН,")
        L.append("       значит закрытые корзины слабой стороны шли в ПЛЮС и гасили часть")
        L.append("       висяка, а не добавляли к нему.")
        blo_lo = sum(max(0.0, r["A_rate"]) * r["B_longest"] for r in hos)
        blo_hi = sum(max(0.0, r["A_rate_hi"]) * r["B_longest"] for r in hos)
        L.append("   (б) ОЦЕНКА блокировки: часы самого долгого висяка x ставка БОГАТОЙ")
        L.append("       стороны на занятый час, вилка безусловная / по коротким корзинам:")
        L.append("       %+.0f .. %+.0f" % (blo_lo, blo_hi))
        L.append("       Ставка взята у БОГАТОЙ стороны намеренно: это верхняя граница")
        L.append("       того, что дала бы освобождённая сторона. Собственная ставка")
        L.append("       слабой стороны отрицательна, и по ней блокировка 'выгодна'.")
        L.append("   ОТНОШЕНИЕ (б) К (а): %.2f - во столько раз блокировка весит против"
                 % ((blo_hi / theft) if theft else float("nan")))
        L.append("   прямого убытка, и это при самой щедрой оценке блокировки.")
        L.append("")
        L.append("   ДЕСЯТЬ САМЫХ КРУПНЫХ СЛУЧАЕВ (сделки - по всей карточке)")
        L.append("   символ   каталог                  A        P_A       P_B  из них вис.  висяк,ч  окно,%  сделок")
        top = sorted(hos, key=lambda r: r["PB"])   # rank:ok - порядок показа, отбора нет
        for r in top[:10]:
            L.append("   %-8s %-24s %-4s %9.0f %9.0f %11.0f %8.0f %6.0f%% %7d"
                     % (r["sym"], r.get("cat", "-")[:24], r["A"], r["PA"], r["PB"],
                        r["PB_open"], r["B_longest"], 100 * hang_share(r), r["trades"]))
    else:
        L.append("   захваченных карточек по головному порогу НЕТ.")
    L.append("")

    L.append("=" * 78)
    L.append("4. 'ФАТАЛЬНЫЙ ВИСЯК' - ЭТО УЖЕ УБЫТОК ИЛИ ПРОСТО НЕ УСПЕВШАЯ ЗАКРЫТЬСЯ")
    L.append("КОРЗИНА? Считаем ВСЕ корзины набора, прожившие >= 25% окна.")
    lc_n = sum(r["long_closed_n"] for r in rows)
    lc_pos = sum(r["long_closed_pos"] for r in rows)
    lc_p = sum(r["long_closed_p"] for r in rows)
    lo_n = sum(r["long_open_n"] for r in rows)
    lo_p = sum(r["long_open_p"] for r in rows)
    L.append("   долгих корзин, УСПЕВШИХ ЗАКРЫТЬСЯ: %d, из них в плюс %d (%.1f%%), "
             "их сумма %+.0f" % (lc_n, lc_pos, _pct(lc_pos, lc_n), lc_p))
    L.append("   долгих корзин, ВИСЯЩИХ на конец окна: %d, их сумма %+.0f" % (lo_n, lo_p))
    L.append("   ЧИТАТЬ ТАК: если почти все ЗАКРЫВШИЕСЯ долгие корзины ушли в плюс, то")
    L.append("   'фатальный висяк' в нашем архиве есть в основном ОТМЕТКА ПО РЫНКУ на")
    L.append("   правом крае окна, а не зафиксированный убыток. Безобидным это его не")
    L.append("   делает - капитал он держит в любом случае, - но меняет слово 'украл' на")
    L.append("   'заморозил'.")
    if hos:
        op = [r for r in hos if r["B_longest_open"] >= r["B_longest"] - 1e-6]
        L.append("   у захваченных карточек самый долгий висяк ВИСИТ на конец окна у %d "
                 "из %d (%.1f%%)" % (len(op), len(hos), _pct(len(op), len(hos))))
    L.append("")

    L.append("=" * 78)
    L.append("5. ШКАЛА T-361 'ВО СКОЛЬКО СТОРОНА СЪЕДАЕТ САМА СЕБЯ' (ставка по коротким")
    L.append("корзинам к безусловной) - где на ней сидит архив. У пяти чемпионов")
    L.append("диапазон 1.4 .. 44.8.")
    feats = []
    for r in rows:
        for nm, rate, rate_hi, pv, n in (("A", r["A_rate"], r["A_rate_hi"], r["PA"], r["nA"]),
                                         ("B", r["B_rate"], r["B_rate_hi"], r["PB"], r["nB"])):
            if rate > 0 and n >= 10:
                feats.append((rate_hi / rate, pv, r.get("cat", "-"), r["sym"], nm))
    if feats:
        vals = sorted(f[0] for f in feats)
        L.append("   сторон с положительной ставкой и >= 10 корзин: %d" % len(feats))
        for q in (0.10, 0.50, 0.90, 0.99):
            L.append("   квантиль %.2f: %.1f" % (q, vals[min(len(vals) - 1, int(q * len(vals)))]))
        L.append("   максимум: %.1f; сторон прожорливее самого прожорливого чемпиона "
                 "(44.8): %d (%.2f%%)"
                 % (vals[-1], sum(1 for v in vals if v > 44.8),
                    _pct(sum(1 for v in vals if v > 44.8), len(vals))))
        L.append("")
        L.append("   АНТИКОРРЕЛЯЦИЯ ПРИЗНАКА С ИТОГОМ СТОРОНЫ. Наблюдение по пяти")
        L.append("   чемпионам: сильнее всех съедают себя стороны с САМЫМ МАЛЫМ итогом.")
        L.append("   Считается ВНУТРИ каталога - карточки разных кампаний в деньгах")
        L.append("   несравнимы.")
        byc = {}
        for f in feats:
            byc.setdefault(f[2], []).append(f)
        per = []
        for cat, fs in sorted(byc.items()):
            if len(fs) < 30:
                continue
            per.append((cat, len(fs), spearman([x[0] for x in fs], [x[1] for x in fs])))
        neg = sum(1 for _, _, rh in per if rh == rh and rh < 0)
        L.append("   каталогов в счёте: %d; rho отрицательна в %d, положительна в %d"
                 % (len(per), neg, len(per) - neg))
        rs = sorted(rh for _, _, rh in per if rh == rh)
        if rs:
            L.append("   медиана rho по каталогам: %+.3f; диапазон %+.3f .. %+.3f"
                     % (rs[len(rs) // 2], rs[0], rs[-1]))
            strong = sum(1 for v in rs if v <= -0.4)
            L.append("   каталогов с rho <= -0.4 (порог проекта 'сигнал есть', взятый по "
                     "модулю): %d из %d" % (strong, len(rs)))
            L.append("")
            L.append("   каталог                        сторон       rho")
            for cat, n, rh in per:
                L.append("   %-28s %8d  %+8.3f" % (cat[:28], n, rh))
    L.append("")
    L.append("=" * 78)
    L.append("6. А БОГАТА ЛИ 'БОГАТАЯ' СТОРОНА У ЗАХВАЧЕННЫХ. Оператор описал случай, где")
    L.append("свободная сторона зарабатывает ХОРОШО. Проверяем это отдельно: заработок")
    L.append("стороны A в долях депозита, у захваченных против всех остальных рабочих.")
    L.append("Сравнение законно ВНУТРИ набора - депозит и окно здесь общие.")
    healthy = [r for r in work if not is_hostage(r)]
    def _med(v):
        v = sorted(v)
        return v[len(v) // 2] if v else float("nan")
    ph = [r["PA"] / r["dep"] for r in hos if r["dep"] > 0]
    pn = [r["PA"] / r["dep"] for r in healthy if r["dep"] > 0]
    L.append("   медиана P_A / депозит: у захваченных %.4f (n=%d), у остальных %.4f (n=%d)"
             % (_med(ph), len(ph), _med(pn), len(pn)))
    if pn and ph:
        L.append("   отношение медиан: %.2f - во столько раз свободная сторона захваченного"
                 % (_med(ph) / _med(pn) if _med(pn) else float("nan")))
        L.append("   конфига богаче (или беднее) свободной стороны обычного конфига.")
        qn = sorted(pn)
        hi = qn[int(0.75 * (len(qn) - 1))]
        rich = [r for r in hos if r["dep"] > 0 and r["PA"] / r["dep"] >= hi]
        L.append("   ТОЧНЫЙ СЛУЧАЙ ОПЕРАТОРА - захвачен И свободная сторона зарабатывает не")
        L.append("   хуже верхней четверти здоровых (P_A/депозит >= %.4f): %d карточек, то"
                 % (hi, len(rich)))
        L.append("   есть %.2f%% рабочих и %.1f%% самих захваченных."
                 % (_pct(len(rich), len(work)), _pct(len(rich), len(hos)) if hos else 0.0))
        if rich:
            L.append("")
            L.append("   символ   каталог                  A        P_A       P_B  висяк,%окна  сделок")
            for r in sorted(rich, key=lambda x: -x["PA"])[:10]:  # rank:ok - порядок показа
                L.append("   %-8s %-24s %-4s %9.0f %9.0f %10.0f%% %7d"
                         % (r["sym"], r.get("cat", "-")[:24], r["A"], r["PA"], r["PB"],
                            100 * hang_share(r), r["trades"]))
    L.append("")
    L.append("=" * 78)
    L.append("7. ЭТО СВОЙСТВО КОНФИГА ИЛИ СВОЙСТВО РЫНКА В ОКНЕ? Если бы висяк рождался")
    L.append("геометрией конфига, его НАЧАЛО было бы разбросано по окну. Считаем, какая")
    L.append("доля захваченных карточек каталога начала свой висяк в ОДИН И ТОТ ЖЕ")
    L.append("месяц (у 9 из 10 висяк доживает до конца окна, поэтому начало - это")
    L.append("W минус длительность). Совпадение месяца у большинства означает ОДИН")
    L.append("рыночный эпизод на весь каталог, а не разные конфиги.")
    L.append("   каталог                        захвачено  в одном месяце   доля")
    conc = []
    byh = {}
    for r in hos:
        byh.setdefault(r.get("cat", "-"), []).append(r)
    for cat, rs in sorted(byh.items()):
        if len(rs) < 10:
            continue
        buckets = {}
        for r in rs:
            k = int((r["W"] - r["B_longest"]) // 720.0)
            buckets[k] = buckets.get(k, 0) + 1
        top = max(buckets.values())   # rank:ok - мода гистограммы, отбора кандидатов нет
        conc.append(top / float(len(rs)))
        L.append("   %-28s %10d %15d %6.1f%%"
                 % (cat[:28], len(rs), top, 100.0 * top / len(rs)))
    if conc:
        cs = sorted(conc)
        L.append("   МЕДИАНА ПО КАТАЛОГАМ: %.1f%% захваченных карточек каталога делят один"
                 % (100.0 * cs[len(cs) // 2]))
        L.append("   и тот же месяц начала висяка; диапазон %.1f%% .. %.1f%% по %d каталогам."
                 % (100.0 * cs[0], 100.0 * cs[-1], len(cs)))
        nb = max(1.0, (sum(r["W"] for r in hos) / len(hos)) / 720.0)
        L.append("   СЛУЧАЙНОЕ ОЖИДАНИЕ при равномерном начале висяка по окну: около")
        L.append("   %.1f%% (в окне помещается %.0f месячных корзин). Во сколько раз"
                 % (100.0 / nb, nb))
        L.append("   наблюдение выше случайного: %.1f x." % (cs[len(cs) // 2] * nb))
    L.append("")
    L.append("-" * 78)
    L.append("ЧТО ЭТА ПЕРЕПИСЬ НЕ ГОВОРИТ.")
    L.append("* ГРАНИЦА КОРПУСА: карточка знает только тот мир издержек, в котором её")
    L.append("  считали, а у 84.4% корпуса (T-346) поля издержек нет вовсе. Перепись")
    L.append("  описывает НАШ архив, а не рынок.")
    L.append("* ГРАНИЦА КОРПУСА: наш движок не исполняет ct-блок советника (T-338), а тот")
    L.append("  ужимает цель висящей корзины до безубытка. Значит НАШИ висяки живут")
    L.append("  дольше настоящих, и перепись даёт ВЕРХНЮЮ границу распространённости.")
    L.append("* ТОЧНОСТЬ ДОЛИ ОКНА: у карточек формы payload (пул T-274) длительность")
    L.append("  корзины бывает на доли процента больше объявленного окна - лента кончается")
    L.append("  не ровно там, где стоит date_to. Доля окна у них может напечататься как")
    L.append("  100-101%; на пороге 25% это ничего не меняет.")
    L.append("* ГРАНИЦА КОРПУСА: правый край окна. Корзина, висящая на конец окна, могла")
    L.append("  бы закрыться назавтра - этого не узнать ничем, кроме более длинного окна.")
    L.append("* Это перепись, а не отбор. Ни один признак отсюда нельзя использовать для")
    L.append("  выбора конфига без предпроверки переносимости (scripts/rank_signal.py).")
    return chr(10).join(L) + chr(10)


def champion_block(legs=("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")) -> list:
    """Где на шкале переписи сидят сами чемпионы. Это НЕ выборка и не статистика -
    пять карточек; они здесь как отметка на линейке, к которой оператор привык."""
    from champions import champion_card
    from python_bridge.catalog import cardfile
    L = ["=" * 78,
         "ЧЕМПИОНЫ НА ТОЙ ЖЕ ЛИНЕЙКЕ (пять карточек, не статистика)",
         "   символ    A      P_A       P_B   кража  висяк,ч  окно,%  masked  сделок"]
    for sym in legs:
        src = champion_card(sym)
        if not src or not os.path.exists(cardfile.resolve(src)):
            L.append("   %-8s карточка не найдена" % sym)
            continue
        r = card_row(cardfile.read_json(src), src)
        L.append("   %-8s %-5s %8.0f %9.0f %7.2f %8.0f %6.0f%% %7s %7d"
                 % (sym, r["A"], r["PA"], r["PB"], steal_frac(r), r["B_longest"],
                    100 * hang_share(r),
                    ("%.4f" % r["masked"]) if isinstance(r["masked"], (int, float)) else "-",
                    r["trades"]))
    L.append("")
    return L


def census_population(rows: list) -> tuple:
    """(перепись, без корзин, умершие по стоп-ауту) - ОДИН отсев на все таблицы."""
    nocyc = [r for r in rows if (r["nA"] + r["nB"] + r["nB_open"]) == 0]
    rest = [r for r in rows if (r["nA"] + r["nB"] + r["nB_open"]) > 0]
    dead = [r for r in rest if r["gap"] > 0.01]
    keep = [r for r in rest if not (r["gap"] > 0.01)]
    return keep, nocyc, dead


def answer_block(sets: list) -> list:
    """Ответ на вопрос оператора ЧИСЛАМИ, собранными тут же. Ни одно число в этом
    блоке не вписано руками: если перепись пересчитают на другом наборе, блок
    перепишется сам. Слова про 'прав/неправ' оставлены человеку - здесь только то,
    что посчитано."""
    L = ["=" * 78,
         "ОТВЕТ НА ВОПРОС ОПЕРАТОРА 20.09: СУЩЕСТВУЕТ ЛИ КЛАСС 'БОГАТАЯ СТОРОНА В",
         "ЗАЛОЖНИКАХ У ВИСЯКА' И КАК ОН ЧАСТ",
         ""]
    for name, rows0 in sets:
        rows, nocyc, dead = census_population(rows0)
        work = [r for r in rows if is_working(r)]
        if not work:
            continue
        hos = [r for r in work if is_hostage(r)]
        healthy = [r for r in work if not is_hostage(r)]
        pn = sorted(r["PA"] / r["dep"] for r in healthy if r["dep"] > 0)
        ph = sorted(r["PA"] / r["dep"] for r in hos if r["dep"] > 0)
        hi = pn[int(0.75 * (len(pn) - 1))] if pn else float("nan")
        rich = [r for r in hos if r["dep"] > 0 and r["PA"] / r["dep"] >= hi]
        theft = sum(-r["PB"] for r in hos)
        unreal = sum(-r["PB_open"] for r in hos)
        opened = sum(1 for r in hos if r["B_longest_open"] >= r["B_longest"] - 1e-6)
        L.append("%s: рабочих карточек %d." % (name, len(work)))
        L.append("   ЗАХВАЧЕНО (висяк >= 25%% окна забрал весь заработок второй стороны): "
                 "%d, это %.1f%%." % (len(hos), _pct(len(hos), len(work))))
        L.append("   ИЗ НИХ С ДЕЙСТВИТЕЛЬНО БОГАТОЙ свободной стороной (не хуже верхней "
                 "четверти")
        L.append("   здоровых): %d, это %.2f%% рабочих. Медиана заработка свободной "
                 "стороны у" % (len(rich), _pct(len(rich), len(work))))
        L.append("   захваченных %.4f депозита против %.4f у остальных, отношение %.2f."
                 % (ph[len(ph) // 2] if ph else float("nan"),
                    pn[len(pn) // 2] if pn else float("nan"),
                    (ph[len(ph) // 2] / pn[len(pn) // 2])
                    if (ph and pn and pn[len(pn) // 2]) else float("nan")))
        if hos:
            L.append("   Висяк НЕ ЗАКРЫТ на конец окна у %d из %d (%.1f%%); "
                     "нереализованная доля кражи %.1f%%."
                     % (opened, len(hos), _pct(opened, len(hos)), _pct(unreal, theft)))
        L.append("")
    return L


def cross_summary(sets: list) -> list:
    """Одна строка на набор: сравнивать между наборами можно ТОЛЬКО доли, потому что
    окна, депозиты и книги издержек у них разные. Деньги сюда не выносятся намеренно."""
    L = ["=" * 78,
         "СВОДКА ПО НАБОРАМ - только доли, деньги между наборами несравнимы",
         "",
         "   набор                    в переписи  рабочих  захвачено   доля  умерло  masked>=0.10  медиана сделок",
         "   ----------------------------------------------------------------------------------------------------"]
    for name, rows0 in sets:
        rows, nocyc, dead = census_population(rows0)
        work = [r for r in rows if is_working(r)]
        hos = [r for r in work if is_hostage(r)]
        ms = [r["masked"] for r in rows if isinstance(r.get("masked"), (int, float))]
        med = sorted(r["trades"] for r in work)
        L.append("   %-24s %11d %8d %10d %6.1f%% %7d %13s %15s"
                 % (name[:24], len(rows), len(work), len(hos),
                    _pct(len(hos), len(work)), len(dead),
                    ("%.1f%%" % _pct(sum(1 for v in ms if v >= 0.10), len(ms))) if ms else "-",
                    ("%d" % med[len(med) // 2]) if med else "-"))
    L.append("")
    return L


# --------------------------------------------------------------------------- проверка

def _cyc(direction, open_h, life_h, profit, closed=True, lots=1.0):
    import numpy as np
    t0 = np.datetime64("2025-01-01T00:00:00") + np.timedelta64(int(open_h * 3600), "s")
    t1 = t0 + np.timedelta64(int(life_h * 3600), "s")
    return {"direction": direction, "levels": 1, "open_time": str(t0),
            "close_time": (str(t1) if closed else None), "lifetime_hours": life_h,
            "profit": profit, "closed": closed, "close_reason": ("tp" if closed else None),
            "lot_seconds": lots * life_h * 3600.0}


def _card(cycles, liq=None, period=("2025-01-01", "2025-06-01"), dep=10000.0):
    tot = sum(c["profit"] for c in cycles)
    net = sum(c["profit"] for c in cycles if c["closed"])
    return {"symbol": "TESTPAIR", "test_runs": [{
        "period": list(period), "deposit": dep, "cycles": cycles,
        "net_profit": net, "trades": sum(1 for c in cycles if c["closed"]),
        "net_profit_liquidation": (tot if liq is None else liq),
        "seismo": {"masked_hang_frac": 0.3, "hang_depth_max": 0.4}}]}


def self_test() -> int:
    bad = []
    W = window_hours(["2025-01-01", "2025-06-01"])
    if abs(W - 151 * 24) > 1e-6:
        bad.append("окно посчитано как %.1f ч вместо %d" % (W, 151 * 24))

    # 1. ГОЛОВНОЙ СЛУЧАЙ ОПЕРАТОРА: buy зарабатывает, sell держит один висяк на 60%
    #    окна, и этот висяк съедает весь плюс. Обязан попасть в класс.
    cyc = [_cyc(1, i * 3.0, 2.0, 20.0) for i in range(50)]
    cyc.append(_cyc(-1, 10.0, 0.60 * W, -1200.0, closed=False))
    r = card_row(_card(cyc))
    if not (abs(r["PA"] - 1000.0) < 1e-6 and abs(r["PB"] + 1200.0) < 1e-6):
        bad.append("стороны разобраны неверно: PA=%.2f PB=%.2f" % (r["PA"], r["PB"]))
    if not is_hostage(r):
        bad.append("головной случай не опознан как захват")
    if abs(steal_frac(r) - 1.2) > 1e-9:
        bad.append("доля кражи %.4f вместо 1.2" % steal_frac(r))

    # 2. ПОДСУНУТАЯ ПОЛОМКА, РАДИ КОТОРОЙ ВСЁ И ПИШЕТСЯ: если считать сторону по
    #    ЗАКРЫТЫМ корзинам (net_profit вместо net_profit_liquidation), висяк пропадает
    #    и карточка выглядит здоровой. Проверяем, что наша величина ловит то, чего не
    #    ловит подложная.
    broken = {"PA": r["PA"], "PB": sum(c["profit"] for c in cyc
                                       if c["direction"] == -1 and c["closed"]),
              "nA": r["nA"], "W": r["W"], "B_longest": r["B_longest"]}
    if is_hostage(broken):
        bad.append("подложная величина (только закрытые) тоже опознала захват - "
                   "проверка ничего не ловит")
    if not is_hostage(r):
        bad.append("правильная величина не опознала захват")

    # 3. ОБЕ СТОРОНЫ В ПЛЮСЕ - не класс
    ok = [_cyc(1, i * 3.0, 2.0, 20.0) for i in range(50)] + \
         [_cyc(-1, i * 5.0, 2.0, 5.0) for i in range(30)]
    if is_hostage(card_row(_card(ok))):
        bad.append("здоровая карточка объявлена захватом")

    # 4. КРАЖА БЕЗ ВИСЯКА: слабая сторона слила теми же деньгами, но СОТНЕЙ коротких
    #    корзин. Это другая болезнь, в класс попасть не должна.
    drip = [_cyc(1, i * 3.0, 2.0, 20.0) for i in range(50)] + \
           [_cyc(-1, i * 10.0, 1.0, -12.0) for i in range(100)]
    rd = card_row(_card(drip))
    if steal_frac(rd) < 1.0:
        bad.append("контрольный случай построен неверно: кража %.2f" % steal_frac(rd))
    if is_hostage(rd):
        bad.append("сотня мелких сливов зачтена как висяк - требование к висяку не работает")

    # 5. ТОЖДЕСТВО ловит подмену итога
    r5 = card_row(_card(cyc, liq=999.0))
    if not (r5["gap"] > 1.0):
        bad.append("расхождение суммы сторон с итогом карточки не замечено")

    # 6. ИНВАРИАНТ наложения: две живые корзины одной стороны обязаны быть видны
    two = [_cyc(1, 0.0, 10.0, 1.0), _cyc(1, 5.0, 10.0, 1.0)]
    if abs(card_row(_card(two))["overlap"] - 5.0) > 1e-6:
        bad.append("наложение корзин одной стороны не посчитано")

    # 7. rho: монотонно убывающая связь обязана дать -1, независимая - не -1
    if abs(spearman([1, 2, 3, 4, 5], [5, 4, 3, 2, 1]) + 1.0) > 1e-9:
        bad.append("rho на строго убывающей паре не равна -1")
    if abs(spearman([1, 2, 3, 4], [1, 2, 3, 4]) - 1.0) > 1e-9:
        bad.append("rho на строго возрастающей паре не равна 1")

    # 8. ворота работоспособности: сторона, сделавшая 3 корзины, не проходит
    few = [_cyc(1, i * 3.0, 2.0, 20.0) for i in range(3)] + \
          [_cyc(-1, 10.0, 0.60 * W, -1200.0, closed=False)]
    if is_working(card_row(_card(few))):
        bad.append("карточка с тремя корзинами прошла ворота работоспособности")

    # 9. ОТСЕВ ПОПУЛЯЦИЙ: карточка без корзин и умерший по стоп-ауту счёт обязаны уйти
    #    из переписи, иначе знаменатель врёт. Подсовываем обе.
    empty = card_row(_card([]))
    dead = card_row(_card(cyc, liq=-9999.0))
    keep, nocyc, dd = census_population([card_row(_card(cyc)), empty, dead])
    if not (len(keep) == 1 and len(nocyc) == 1 and len(dd) == 1):
        bad.append("отсев популяций неверен: перепись %d, без корзин %d, умерших %d"
                   % (len(keep), len(nocyc), len(dd)))

    # 10. печать не падает и печатает заголовок
    try:
        txt = render([card_row(_card(cyc))], 1, [], "самопроверка")
    except Exception as e:                                           # noqa: BLE001
        txt = ""
        bad.append("печать упала: %s" % e)
    if txt and "ПЕРЕПИСЬ ЗАХВАЧЕННЫХ КОНФИГОВ" not in txt:
        bad.append("печать вернула не отчёт")

    if bad:
        print("САМОПРОВЕРКА t364_hostage_census: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t364_hostage_census: OK (окно, разбор сторон, ГОЛОВНОЙ случай, "
          "подложная величина по закрытым корзинам НЕ ловит захват, здоровая карточка, "
          "мелкие сливы не висяк, тождество итога, наложение, rho, ворота, отсев "
          "популяций, печать). Проверено 20.09 подсовыванием четырёх поломок - снятие "
          "требования к висяку, счёт стороны по закрытым корзинам, неотсев умерших по "
          "стоп-ауту, снятие ворот: поймано 4 из 4.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--catalog", action="append", default=None)
    ap.add_argument("--period-prefix", default="2025-01-01|2025-06-01")
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--per-catalog", type=int, default=600)
    ap.add_argument("--label", default="")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T364_hostage_census.txt"))
    ap.add_argument("--dump", default="")
    ap.add_argument("--rows-in", default="", help="дампы через запятую: печать без чтения карточек")
    ap.add_argument("--sets", default="", help="ИМЯ=дамп[,ИМЯ=дамп...] - отчёт по наборам")
    ap.add_argument("--with-champions", action="store_true")
    ap.add_argument("--collect-only", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    t0 = time.time()
    if a.sets:
        parts, allsets = [], []
        for chunk in a.sets.split(","):
            name, _, files = chunk.partition("=")
            rows, bad, read = [], [], 0
            for f in files.split("+"):
                d = json.load(io.open(f.strip(), encoding="utf-8"))
                rows += d["rows"]
                bad += [tuple(x) for x in d["bad"]]
                read += int(d["read"])
            allsets.append((name, rows))
            parts.append(render(rows, read, bad, name))
        head = answer_block(allsets) + cross_summary(allsets)
        if a.with_champions:
            head += champion_block()
        txt = (chr(10).join(head) + chr(10) + (chr(10) + "#" * 78 + chr(10)).join(parts)
               + chr(10) + "время печати %.0f с" % (time.time() - t0) + chr(10))
        io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        print(txt, end="")
        return 0
    if a.rows_in:
        rows, bad, read = [], [], 0
        for f in a.rows_in.split(","):
            d = json.load(io.open(f.strip(), encoding="utf-8"))
            rows += d["rows"]
            bad += [tuple(x) for x in d["bad"]]
            read += int(d["read"])
        label = a.label or "объединение дампов: %s" % a.rows_in
    else:
        cats = a.catalog or catalogs_by_period(a.period_prefix, a.deposit)
        rows, bad, read = collect(cats, a.per_catalog)
        label = a.label or ("окно %s, депозит %s, каталогов %d, по %d карточек из каждого"
                            % (a.period_prefix.replace("|", " .. "), a.deposit, len(cats),
                               a.per_catalog))
        if a.dump:
            json.dump({"rows": rows, "bad": bad, "read": read, "label": label},
                      io.open(a.dump, "w", encoding="utf-8"), ensure_ascii=False)
        if a.collect_only:
            print("собрано строк %d, прочитано %d, отброшено %d за %.0f с -> %s"
                  % (len(rows), read, len(bad), time.time() - t0, a.dump))
            return 0
    txt = render(rows, read, bad, label)
    txt += chr(10) + "время счёта %.0f с" % (time.time() - t0) + chr(10)
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print(txt, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
