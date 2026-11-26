# -*- coding: utf-8 -*-
"""T-411: меняет ли правило копилки ОТБОР чемпионов - пол цели отбора двумя правилами.

ЗАЧЕМ. Оператор 21.09: "надо перемерить паспорта в режиме копилки - иначе пол у нас
виртуальный". 24.09 он же назвал копилку правилом всех тестов (T-457). Чемпион ноги
выбирается по доходу ликвидации, делённому на "пол" (scripts/t215_champions_update.py,
passported_cards), и этот пол - equity_max_drawdown движка.

ЧТО ТАКОЕ ЭТОТ ПОЛ - ПО ИСТОЧНИКУ (core-digger, 25.09). Движок считает наибольшее
падение средств от бегущего пика на балансе КОНФИСКАЦИИ: каждый выигрыш уходит со
счёта, закрытый убыток остаётся навсегда (python_bridge/engine/equity.py:224,
run_ledger). Накопленная прибыль в нём не бывала никогда. Первая редакция этого
прибора (25.09, коммит 45bf6fd6) считала, что пол снят с прогона, где прибыль
копилась, и сравнивала копилку с накоплением - это была не та пара. Копилка
отличается от конфискации только тем, что убыток ВОЗМЕЩАЕТСЯ следующими тейками,
поэтому пол копилкой может быть только МЕНЬШЕ движкового, и не больше чем на сумму
закрытых убытков:  eqdd - |gross_loss| <= пол копилкой <= eqdd.
Паспортные ворота от правила не зависят: стоп-аут там на депозите 90 000, а копилке
нужно до ~35.5k (GBPUSD 534171ab, по той же реконструкции, что t399/t411).

ЧТО СЧИТАЕТСЯ, ДАРОМ - по уже записанным часовым кривым и циклам:
  * ЧЕМПИОНЫ трёх книг (карточки T215_<книга>_*__p*/realmoney.json): пол движка из
    карточки, тот же пол конфискацией по часам (сверка метода) и копилкой;
  * ПУЛЫ T-274 (T274_POOL_*_PAD0p30, 100 конфигов на ногу): порядок по доход/пол
    конфискацией против того же порядка копилкой;
  * ПАСПОРТНЫЕ КАТАЛОГИ T-215 (кривых в карточках нет, только итоги): закреплён ли
    чемпион - доказуемо по полям карточки и по наибольшему измеренному отношению.

КАК СЧИТАЕТСЯ ПОЛ. Путь средств даёт машина вывода t268 (одно правило денег в
проекте): режим "confiscate" - так считает движок, "tp" - копилка, "accumulate" - для
справки. Пик берётся по закрытию часа, дно - по минимуму плавающей внутри часа
(floating_min в кривой). Путь начинается с депозита.

    python -X utf8 scripts/t411_piggy_dd.py --self-test
    python -X utf8 scripts/t411_piggy_dd.py
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T411_piggy_dd.txt")
DEPOSIT = 90000.0            # депозит паспортных кампаний (finite_deposit в сертификате)
POOLS = os.path.join(ROOT, "run_catalog", "T274_POOL_*_PAD0p30")
BOOKS = ("robo", "cent", "alfa")
REGISTRY = os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")
#: портфель матери (T-450) - его ноги называются отдельно
MOTHER = ("USDJPY", "NZDCHF", "EURCAD", "NZDUSD")


# ---------------------------------------------------------------- карточка -> нога

def _epoch(s):
    import datetime as _dt
    try:
        return int(_dt.datetime.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S")
                   .replace(tzinfo=_dt.timezone.utc).timestamp())
    except (ValueError, TypeError):
        return None


def leg_of(card: dict):
    """(нога для машины вывода, {час: минимум плавающей}, метрики) или None."""
    pl = card.get("payload") or {}
    hc = pl.get("hourly_curves") or {}
    lo, sh = hc.get("long") or {}, hc.get("short") or {}
    ep = lo.get("hour_epoch") or sh.get("hour_epoch") or []
    if not ep:
        return None

    import closed_hours as CH                      # T-525: a closed hour carries the last live floating and margin, it is not 0.0
    hours = CH.hours_of(hc)
    mins = dict(CH.floating_min_of(hc))
    fmin = {e: min(mins[e], fl) for e, fl, _mg in hours}
    cyc = []
    for c in (pl.get("cycles") or []):
        if not c.get("closed"):
            continue
        t = _epoch(c.get("close_time"))
        if t is not None:
            cyc.append((t, float(c.get("profit") or 0.0)))
    cyc.sort()
    return {"hours": hours, "cycles": cyc}, fmin, (pl.get("metrics") or {})


# ------------------------------------------------------------------ пол

def equity_dd(leg: dict, fmin: dict, mode: str, deposit: float = DEPOSIT) -> float:
    """Наибольшее падение средств от бегущего пика: пик по закрытию часа, дно - по
    минимуму плавающей внутри часа. Путь начинается с депозита."""
    from t268_mutual_aid import withdrawal_machine
    track = []
    withdrawal_machine({"x": leg}, deposit, every_days=3650.0, track=track,
                       mode=mode)  # money:ok сравнение правил денег с движком, T-411
    peak, dd = float(deposit), 0.0
    for e, eq, bal, _cash in track:
        low = bal + fmin.get(e, eq - bal)
        dd = max(dd, peak - low)
        peak = max(peak, eq)
    return dd


def spearman(a, b):
    n = len(a)
    if n < 3:
        return None

    def ranks(v):
        order = sorted(range(n), key=lambda i: v[i])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2.0
            i = j + 1
        return r
    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / n, sum(rb) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** 0.5
    return num / den if den else None


def judge_card(card: dict):
    got = leg_of(card)
    if not got:
        return None
    leg, fmin, m = got
    inc = m.get("net_profit_liquidation")
    eng = m.get("equity_max_drawdown")
    if inc is None:
        return None
    return {"income": float(inc), "dd_engine": (abs(float(eng)) if eng else None),
            "dd_conf": equity_dd(leg, fmin, "confiscate"),
            "dd_piggy": equity_dd(leg, fmin, "tp"),
            "dd_acc": equity_dd(leg, fmin, "accumulate"),
            "trades": m.get("trades"), "cycles": len(leg["cycles"])}


# ------------------------------------------------------------------- выборки

def champions(book: str) -> list:
    from python_bridge.catalog import cardfile
    from t268_mutual_aid import PROFILES
    _plank, mask = PROFILES[book]
    rows = []
    for p in sorted(sum((glob.glob(os.path.join(ROOT, mask + x)) for x in ("", ".gz")), [])):
        try:
            card = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        r = judge_card(card)
        if r:
            r["symbol"] = card.get("symbol")
            rows.append(r)
    return rows


def pool(path: str, gated: bool = False, symbol: str = None) -> list:
    """Конфиги пула с кривыми. gated - только прошедшие паспортные ворота тем же
    судьёй, что и кампания (champion_judge.judge_card, lab-4y): отбор кампании шёл
    ВНУТРИ ворот, и копилка судится в том же наборе (правило CLAUDE.md о ранжировании)."""
    from python_bridge.catalog import cardfile
    sym = symbol or (os.path.basename(path).split("_")[3] if gated else None)
    rows = []
    for p in cardfile.card_paths(path):
        b = os.path.basename(p)
        if b.endswith(".cert.json") or b in ("arms.json", "manifest.json"):
            continue
        if symbol and not b.upper().startswith(symbol.upper() + "__"):
            continue
        try:
            card = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        if gated:
            import champion_judge as cj
            try:
                if not cj.judge_card(card, sym, "lab-4y",
                                     card_ref=b.split(".")[0]).get("passed"):
                    continue
            except Exception:                                  # noqa: BLE001
                continue
        r = judge_card(card)
        if r and r["dd_conf"] > 0 and r["dd_piggy"] > 0:
            # у карточек переотбора T-214 run_id - в имени после префикса руки
            r["run_id"] = (card.get("run_id") or b.split(".")[0].split("_")[-1])[:8]
            rows.append(r)
    return rows


def pool_verdict(rows: list) -> dict:
    """Порядок пула по доход/пол: конфискацией (как движок) против копилки."""
    sa = [r["income"] / r["dd_conf"] for r in rows]
    sp = [r["income"] / r["dd_piggy"] for r in rows]
    oa = sorted(range(len(rows)), key=lambda i: -sa[i])
    op = sorted(range(len(rows)), key=lambda i: -sp[i])
    rank_p = {i: k for k, i in enumerate(op)}
    ratio = sorted(r["dd_conf"] / r["dd_piggy"] for r in rows)
    return {"n": len(rows), "rho": spearman(sa, sp),
            "top1_same": oa[0] == op[0],
            "old_top1_rank_piggy": rank_p[oa[0]] + 1,
            "top5_overlap": len(set(oa[:5]) & set(op[:5])),
            "old_top1": rows[oa[0]]["run_id"], "new_top1": rows[op[0]]["run_id"],
            "dd_ratio_median": ratio[len(ratio) // 2] if ratio else None,
            "dd_ratio_max": ratio[-1] if ratio else None}


#: T-460: четырёхлетние прогоны кандидатов кампаний V9 на депозите 90 000 с кривыми -
#: переотбор T-214 от 05.09; именно оттуда реестр взял числа EURCAD 19280 / 5703
RESELECT = os.path.join(ROOT, "run_catalog", "T214_RESELECT_d90000")
RESELECT_LEGS = ("EURCAD", "NZDCAD")
#: T-462: перепрогон паспортных пулов восьми ног с кривыми (scripts/t462_passport_curves.py)
CURVES = os.path.join(ROOT, "run_catalog", "T462_PASSPORT_CURVES")
CURVES_LEGS = ("AUDCHF", "AUDJPY", "AUDNZD", "EURNZD", "EURUSD", "GBPCAD", "GBPNZD",
               "NZDJPY")


def reselect(symbol: str, catalog: str = RESELECT) -> dict:
    """Чемпион ноги кампании V9 внутри паспортных ворот: конфискацией (как движок)
    против копилки, по четырёхлетним прогонам переотбора T-214.

    Сверка пути: чемпион реестра обязан найтись среди прошедших ворота, а его
    доход и пол движка - совпасть с числами реестра."""
    rows = pool(catalog, gated=True, symbol=symbol)
    reg = json.load(io.open(REGISTRY, encoding="utf-8"))
    e = next((x for x in reg if x.get("symbol") == symbol), {})
    top = (e.get("top") or [{}])[0]
    champ_id = str(e.get("run_id") or "")[:8]
    mine = next((r for r in rows if r["run_id"] == champ_id), None)
    out = {"symbol": symbol, "n": len(rows), "registry_champion": champ_id,
           "registry_income": top.get("liquidation"), "registry_floor": top.get("floor"),
           "champion_in_gate": mine is not None,
           "champion_income": mine["income"] if mine else None,
           "champion_floor_engine": mine["dd_engine"] if mine else None,
           "rows": sorted(rows, key=lambda r: -r["income"] / r["dd_conf"])}
    if len(rows) >= 2:
        out.update(pool_verdict(rows))
        out.update(exact_verdict(rows))
    return out


def exact_verdict(rows: list) -> dict:
    """Главный вердикт: ТОЧНЫЙ пол движка из карточки против того же пола с поправкой
    копилки, измеренной по часам (пол копилкой / пол конфискацией на одной и той же
    часовой сетке). Так сравнивается только правило денег: у монеток отрыв 1-5%, а
    часовой пол отличается от тикового на 1-5%, и сравнение двух часовых порядков
    переставляло первое место уже по правилу движка (EURNZD, 25.09)."""
    rs = [r for r in rows if r.get("dd_engine") and r.get("dd_conf")]
    if len(rs) < 2:
        return {}

    def adj(r):
        return r["income"] / (r["dd_engine"] * r["dd_piggy"] / r["dd_conf"])
    old = sorted(rs, key=lambda r: -r["income"] / r["dd_engine"])
    new = sorted(rs, key=adj, reverse=True)
    return {"exact_old_top1": old[0]["run_id"], "exact_new_top1": new[0]["run_id"],
            "exact_same": old[0]["run_id"] == new[0]["run_id"],
            "exact_old_score": old[0]["income"] / old[0]["dd_engine"],
            "exact_new_score": adj(new[0]), "exact_new_lead": adj(new[0]) / adj(new[1])}


def flip_bound(champ: dict, pools: dict) -> float:
    """Наибольшее отношение пола конфискацией (как движок) к полу копилкой из всего,
    что удалось посчитать. Копилка поднимает счёт конфига ровно в это число раз, и оно
    не меньше 1.00, поэтому чемпион может смениться, только если его отрыв от второго
    места МЕНЬШЕ наибольшего такого отношения. Граница ИЗМЕРЕННАЯ, не доказанная:
    паспортных конфигов среди посчитанного нет."""
    xs = [r["dd_conf"] / r["dd_piggy"] for rows in champ.values() for r in rows
          if r["dd_piggy"]]
    xs += [v["dd_ratio_max"] for v in pools.values() if v.get("dd_ratio_max")]
    return max(xs) if xs else 1.0


def fixed(rows: list, bound: float) -> dict:
    """Закреплён ли чемпион копилкой. rows: (доход, eqdd, |gross_loss|, id).

    ДОКАЗУЕМО (core-digger 25.09): пол копилкой лежит между eqdd - |gross_loss| и eqdd,
    значит чемпион закреплён, если его ХУДШИЙ счёт (доход/eqdd) не ниже ЛУЧШЕГО счёта
    каждого соперника (доход/(eqdd - |gross_loss|)). ПО ИЗМЕРЕННОЙ ГРАНИЦЕ - соперник
    поднимается не больше чем в bound раз."""
    rows = sorted(rows, key=lambda r: -(r[0] / r[1]))
    if len(rows) < 2:
        return {"n": len(rows), "champion": rows[0][3] if rows else None, "gap": None,
                "proved": True, "measured": True}
    worst0 = rows[0][0] / rows[0][1]
    best_other = max(r[0] / max(r[1] - r[2], 1e-9) for r in rows[1:])
    meas_other = max(r[0] * bound / r[1] for r in rows[1:])
    return {"n": len(rows), "champion": rows[0][3],
            "gap": worst0 / (rows[1][0] / rows[1][1]),
            "proved": worst0 >= best_other, "measured": worst0 >= meas_other}


def passport_run(card: dict):
    """Прогон, по которому выдан паспорт: окно не короче 1000 дней, депозит 90 000,
    без стоп-аута. У карточек кампаний T-215 это первый прогон; у кампаний V9 первым
    лежит пятимесячный прогон 2025 года, и сравнивать по нему паспортных кандидатов
    нельзя (поймано 25.09 на EURCAD и NZDCAD)."""
    import datetime as _dt
    for tr in card.get("test_runs") or []:
        per = tr.get("period") or []
        try:
            days = (_dt.date.fromisoformat(str(per[1])[:10])
                    - _dt.date.fromisoformat(str(per[0])[:10])).days
        except (IndexError, ValueError):
            continue
        so = ((tr.get("stop_out") or {}).get("outcome") or {}).get("stopped_out")
        if days >= 1000 and not so and float(tr.get("deposit") or 0.0) == DEPOSIT:
            return tr
    return None


def catalog_check(bound: float) -> list:
    """Каждый каталог реестра чемпионов: закреплён ли его чемпион копилкой."""
    from python_bridge.catalog import cardfile
    import champion_judge as cj
    reg = json.load(io.open(REGISTRY, encoding="utf-8"))
    out = []
    for e in reg:
        cat, sym = e.get("catalog"), e.get("symbol")
        rows, missing = [], []
        for p in cardfile.card_paths(os.path.join(ROOT, "run_catalog", cat)):
            b = os.path.basename(p)
            if b.endswith(".cert.json") or b in ("arms.json", "manifest.json"):
                continue
            cp = cj.cert_path(p)
            if not os.path.exists(cp):
                continue
            try:
                if not json.load(io.open(cp, encoding="utf-8")).get("passed", False):
                    continue
                card = cardfile.read_json(p)
            except (OSError, ValueError):
                continue
            tr = passport_run(card)
            if tr is None:
                missing.append((card.get("run_id") or b)[:8])
                continue
            m = tr.get("metrics") or tr
            inc, dd, gl = (m.get("net_profit_liquidation"), m.get("equity_max_drawdown"),
                           m.get("gross_loss"))
            if inc is None or not dd:
                continue
            rows.append((float(inc), abs(float(dd)), abs(float(gl or 0.0)),
                         (card.get("run_id") or b)[:8]))
        champ_id = str(e.get("run_id") or "")[:8]
        if champ_id in missing or not rows:
            # у самого чемпиона (или у всех) нет паспортного прогона - сравнивать не с чем
            r = {"n": len(rows), "champion": champ_id, "gap": None, "proved": None,
                 "measured": None}
        else:
            r = fixed(rows, bound)
        r.update({"catalog": cat, "symbol": sym, "missing": len(missing)})
        out.append(r)
    return out


# ------------------------------------------------------------------- отчёт

def render(champ: dict, pools: dict, bound: float, cats: list,
           gpools: dict = None, resel: dict = None) -> str:
    from provenance import stamp
    L = ["T-411: МЕНЯЕТ ЛИ КОПИЛКА ОТБОР - ПОЛ ЦЕЛИ ОТБОРА ДВУМЯ ПРАВИЛАМИ",
         stamp(profile="robo, cent, alfa; пулы T-274; каталоги T-215",
               window="окна самих карточек",
               units={"депозит": "%.0f" % DEPOSIT,
                      "чемпионов": sum(len(v) for v in champ.values()),
                      "конфигов в пулах": sum(v["n"] for v in pools.values()),
                      "каталогов": len(cats)},
               source="realmoney-карточки T-215, run_catalog/T274_POOL_*_PAD0p30, "
                      "run_catalog/T215_CHAMPIONS/champions.json"),
         "=" * 100,
         "Цель отбора кампании - доход ликвидации на пол движка, а движок считает пол на",
         "балансе КОНФИСКАЦИИ: выигрыш уходит со счёта, закрытый убыток остаётся навсегда.",
         "Копилка возмещает убыток следующими тейками, поэтому её пол может быть только",
         "МЕНЬШЕ. Колонка 'накопл.' - для справки: так движок не считал никогда (первая",
         "редакция этого прибора ошибочно думала иначе).", ""]
    L.append("ЧЕМПИОНЫ: СВЕРКА МЕТОДА И ЦЕНА ПРАВИЛА")
    L.append("-" * 100)
    for book, rows in champ.items():
        L.append("книга %s" % book)
        L.append("   %-8s %10s %10s %10s %10s %10s %8s %8s" % (
            "нога", "доход", "движок", "конфиск.", "копилка", "накопл.", "кф/коп",
            "кф/дв"))
        for r in sorted(rows, key=lambda x: x["symbol"] or ""):
            L.append("   %-8s %10.0f %10s %10.0f %10.0f %10.0f %8.3f %8s" % (
                r["symbol"], r["income"],
                "%.0f" % r["dd_engine"] if r["dd_engine"] else "-",
                r["dd_conf"], r["dd_piggy"], r["dd_acc"],
                r["dd_conf"] / r["dd_piggy"] if r["dd_piggy"] else 0.0,
                "%.2f" % (r["dd_conf"] / r["dd_engine"]) if r["dd_engine"] else "-"))
        rs = sorted(r["dd_conf"] / r["dd_piggy"] for r in rows if r["dd_piggy"])
        vs = sorted(r["dd_conf"] / r["dd_engine"] for r in rows if r["dd_engine"])
        if rs:
            L.append("   конфискация/копилка: медиана %.3f, от %.3f до %.3f" % (
                rs[len(rs) // 2], rs[0], rs[-1]))
        if vs:
            L.append("   конфискация по часам / движок: медиана %.2f, от %.2f до %.2f" % (
                vs[len(vs) // 2], vs[0], vs[-1]))
        L.append("")
    L.append("ПУЛЫ T-274: МЕНЯЕТСЯ ЛИ ПОРЯДОК ВНУТРИ ПУЛА (конфискация против копилки)")
    L.append("-" * 100)
    L.append("   %-34s %5s %7s %8s %9s %7s %13s" % (
        "пул", "n", "rho", "первый", "прежний 1", "топ-5", "кф/коп мед"))
    for name, v in pools.items():
        L.append("   %-34s %5d %7s %8s %9d %5d/5 %13s" % (
            name, v["n"], "%+.3f" % v["rho"] if v["rho"] is not None else "-",
            "тот же" if v["top1_same"] else "ДРУГОЙ", v["old_top1_rank_piggy"],
            v["top5_overlap"],
            "%.3f" % v["dd_ratio_median"] if v["dd_ratio_median"] else "-"))
    if gpools:
        L += ["", "ТЕ ЖЕ ПУЛЫ ВНУТРИ ПАСПОРТНЫХ ВОРОТ - так отбирала кампания", "-" * 100,
              "   %-34s %5s %7s %8s %9s %13s" % ("пул", "n", "rho", "первый",
                                               "прежний 1", "кф/коп макс")]
        for name, v in gpools.items():
            L.append("   %-34s %5d %7s %8s %9d %13s" % (
                name, v["n"], "%+.3f" % v["rho"] if v["rho"] is not None else "-",
                "тот же" if v["top1_same"] else "ДРУГОЙ", v["old_top1_rank_piggy"],
                "%.3f" % v["dd_ratio_max"] if v["dd_ratio_max"] else "-"))
    if resel:
        L += ["", "T-460 И T-462: ЧЕМПИОН ВНУТРИ ВОРОТ ПО ЧЕТЫРЁХЛЕТНИМ ПРОГОНАМ С КРИВЫМИ",
              "   (EURCAD, NZDCAD - переотбор T-214; остальные - перепрогон T-462)",
              "-" * 100]
        for sym, v in resel.items():
            L.append("   %s: в воротах %d; чемпион реестра %s %s" % (
                sym, v["n"], v["registry_champion"],
                "в воротах" if v["champion_in_gate"] else "НЕ НАЙДЕН в воротах"))
            L.append("      сверка с реестром: доход %s / %s, пол движка %s / %s" % (
                "%.0f" % v["champion_income"] if v["champion_income"] is not None else "-",
                v["registry_income"],
                "%.0f" % v["champion_floor_engine"] if v["champion_floor_engine"] else "-",
                v["registry_floor"]))
            L.append("      %-10s %10s %10s %10s %10s %9s %9s" % (
                "конфиг", "доход", "движок", "конфиск.", "копилка", "дох/конф", "дох/коп"))
            for r in v["rows"]:
                L.append("      %-10s %10.0f %10s %10.0f %10.0f %9.3f %9.3f" % (
                    r["run_id"], r["income"],
                    "%.0f" % r["dd_engine"] if r["dd_engine"] else "-",
                    r["dd_conf"], r["dd_piggy"], r["income"] / r["dd_conf"],
                    r["income"] / r["dd_piggy"]))
            if v["n"] >= 2:
                L.append("      часовой порядок: первое место копилкой %s (было %s)%s" % (
                    v["new_top1"], v["old_top1"],
                    "" if v["top1_same"] else " - сменилось"))
            if v.get("exact_old_top1"):
                L.append("      ВЕРДИКТ (точный пол движка, поправка копилки по часам): "
                         "%s (%.3f) -> %s (%.3f, отрыв %.3f)%s" % (
                             v["exact_old_top1"], v["exact_old_score"],
                             v["exact_new_top1"], v["exact_new_score"],
                             v["exact_new_lead"],
                             "" if v["exact_same"] else " - ЧЕМПИОН СМЕНИЛСЯ"))
            L.append("")
    L += ["", "ПАСПОРТНЫЕ КАТАЛОГИ: ЗАКРЕПЛЁН ЛИ ЧЕМПИОН КОПИЛКОЙ", "-" * 100,
          "   Кривых нет, поэтому не пересчёт, а две границы. ДОКАЗАНО - по полям",
          "   карточки: пол копилкой между eqdd - |gross_loss| и eqdd. ИЗМЕРЕНО - соперник",
          "   поднимается не больше чем в %.3f раза (наибольшее отношение выше)." % bound,
          "",
          "   %-28s %-8s %4s %7s %10s %10s %6s" % ("каталог", "нога", "n", "отрыв",
                                               "доказано", "измерено", "")]
    for r in cats:
        L.append("   %-28s %-8s %4d %7s %10s %10s %6s" % (
            r["catalog"], r["symbol"], r["n"],
            "%.2f" % r["gap"] if r.get("gap") else "-",
            {True: "закреплён", False: "нет", None: "НЕТ ДАННЫХ"}[r["proved"]],
            {True: "закреплён", False: "нет", None: "НЕТ ДАННЫХ"}[r["measured"]],
            "мама" if r["symbol"] in MOTHER else ""))
    np_ = sum(1 for r in cats if r["proved"])
    nm = sum(1 for r in cats if r["measured"])
    nd = [r["symbol"] for r in cats if r["proved"] is None]
    m_open = [r["symbol"] for r in cats if r["symbol"] in MOTHER and not r["proved"]]
    L += ["", "   закреплено доказуемо: %d из %d; по измеренной границе: %d из %d" % (
        np_, len(cats), nm, len(cats)),
          "   без паспортного прогона в карточках (сравнивать не с чем): %s" % (
              ", ".join(nd) if nd else "нет"),
          "   ноги портфеля мамы без доказанного закрепления: %s" % (
              ", ".join(m_open) if m_open else "НИ ОДНОЙ")]
    return NL.join(L) + NL


# ------------------------------------------------------------ самопроверка

def self_test() -> int:
    H = 3600
    # плавающий минус 100 в час 2; в тот же час закрылся цикл +80
    leg = {"hours": [(0, 0.0, 1.0), (H, 0.0, 1.0), (2 * H, -100.0, 1.0),
                     (3 * H, 0.0, 1.0)],
           "cycles": [(H, 50.0), (2 * H, 80.0)]}
    fmin = {0: 0.0, H: 0.0, 2 * H: -100.0, 3 * H: 0.0}
    # накопление: пик 1050 (час 1), в час 2 средства 1000+130-100 = 1030 -> 20
    assert abs(equity_dd(leg, fmin, "accumulate", deposit=1000.0) - 20.0) < 1e-9
    # копилка и конфискация без убытков совпадают: баланс 1000, в час 2 средства 900
    assert abs(equity_dd(leg, fmin, "tp", deposit=1000.0) - 100.0) < 1e-9
    assert abs(equity_dd(leg, fmin, "confiscate", deposit=1000.0) - 100.0) < 1e-9
    # дно внутри часа видно: минимум -150 при закрытии -100
    fmin2 = dict(fmin)
    fmin2[2 * H] = -150.0
    assert abs(equity_dd(leg, fmin2, "tp", deposit=1000.0) - 150.0) < 1e-9
    # убыток: конфискация его не возмещает, копилка возмещает - пол копилкой не больше
    lossy = {"hours": [(i * H, (-40.0 if i == 3 else 0.0), 1.0) for i in range(5)],
             "cycles": [(1 * H, -30.0), (2 * H, 50.0)]}
    fz = {i * H: (-40.0 if i == 3 else 0.0) for i in range(5)}
    con = equity_dd(lossy, fz, "confiscate", deposit=1000.0)
    pig = equity_dd(lossy, fz, "tp", deposit=1000.0)
    assert abs(con - 70.0) < 1e-9 and abs(pig - 40.0) < 1e-9, (con, pig)
    assert con - pig <= 30.0 + 1e-9, "разница не больше закрытых убытков"
    assert spearman([1, 2, 3, 4], [1, 2, 3, 4]) == 1.0
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == -1.0
    rows = [{"income": 100.0, "dd_conf": 10.0, "dd_piggy": 50.0, "run_id": "a"},
            {"income": 90.0, "dd_conf": 10.0, "dd_piggy": 12.0, "run_id": "b"},
            {"income": 50.0, "dd_conf": 10.0, "dd_piggy": 10.0, "run_id": "c"}]
    v = pool_verdict(rows)
    assert v["old_top1"] == "a" and v["new_top1"] == "b" and not v["top1_same"], v
    assert v["old_top1_rank_piggy"] == 3, v
    # граница: наибольшее кф/коп
    b = flip_bound({"x": [{"dd_conf": 11.4, "dd_piggy": 10.0}]}, {})
    assert abs(b - 1.14) < 1e-9, b
    # закрепление: соперник без убытков не поднимется - чемпион закреплён доказуемо
    assert fixed([(100.0, 10.0, 0.0, "a"), (90.0, 10.0, 0.0, "b")], 1.2)["proved"]
    # соперник с большими убытками может подняться - доказать нельзя
    f2 = fixed([(100.0, 10.0, 0.0, "a"), (90.0, 10.0, 5.0, "b")], 1.05)
    assert not f2["proved"] and f2["measured"], f2
    card = {"payload": {"hourly_curves": {"long": {"hour_epoch": [0, H],
            "floating_close": [0.0, -5.0], "floating_min": [0.0, -7.0],
            "margin_close": [1.0, 1.0]}}, "cycles": [
            {"closed": True, "close_time": "1970-01-01 01:00:00", "profit": 3.0}],
            "metrics": {"net_profit_liquidation": 10.0, "equity_max_drawdown": 7.0}}}
    r = judge_card(card)
    assert r and abs(r["dd_piggy"] - 7.0) < 1e-9 and r["cycles"] == 1, r
    # паспортный прогон: пятимесячный пропускается, четырёхлетний на 90 000 берётся
    c5 = {"test_runs": [{"period": ["2025-01-01", "2025-06-01"], "deposit": 10000.0},
                        {"period": ["2022-06-01", "2026-07-15"], "deposit": 4950.0},
                        {"period": ["2022-06-01", "2026-07-15"], "deposit": 90000.0,
                         "net_profit_liquidation": 1.0}]}
    assert passport_run(c5)["deposit"] == 90000.0
    assert passport_run({"test_runs": [c5["test_runs"][0]]}) is None
    # точный вердикт: база - пол движка, копилка - поправка по часам
    ev = exact_verdict([
        {"income": 100.0, "dd_engine": 10.0, "dd_conf": 10.0, "dd_piggy": 10.0, "run_id": "a"},
        {"income": 98.0, "dd_engine": 10.0, "dd_conf": 10.0, "dd_piggy": 9.0, "run_id": "b"}])
    assert ev["exact_old_top1"] == "a" and ev["exact_new_top1"] == "b", ev
    assert not ev["exact_same"] and abs(ev["exact_new_lead"] - (98.0 / 9.0) / 10.0) < 1e-9
    print("самопроверка t411_piggy_dd: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=OUT_TXT)
    ap.add_argument("--catalogs-only", action="store_true",
                    help="чемпионы и пулы из готового JSON, заново только каталоги")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    js = os.path.splitext(a.out)[0] + ".json"
    gpools = {}
    if a.catalogs_only and os.path.exists(js):
        prev = json.load(io.open(js, encoding="utf-8"))
        champ, pools = prev["champions"], prev["pools"]
        gpools = prev.get("gated_pools") or {}
    else:
        champ = {b: champions(b) for b in BOOKS}
        pools = {}
        for p in sorted(glob.glob(POOLS)):
            rows = pool(p)
            if len(rows) >= 3:
                pools[os.path.basename(p)] = pool_verdict(rows)
            print("[t411] %s: %d конфигов" % (os.path.basename(p), len(rows)), flush=True)
            g = pool(p, gated=True)
            if len(g) >= 2:
                gpools[os.path.basename(p)] = pool_verdict(g)
            print("[t411] %s: в воротах %d" % (os.path.basename(p), len(g)), flush=True)
    bound = flip_bound(champ, pools)
    cats = catalog_check(bound)
    resel = {}
    for sym in RESELECT_LEGS:
        resel[sym] = reselect(sym)
        print("[t411] T-460 %s: в воротах %d" % (sym, resel[sym]["n"]), flush=True)
    if os.path.isdir(CURVES):
        for sym in CURVES_LEGS:
            v = reselect(sym, CURVES)
            if v["n"]:
                resel[sym] = v
                print("[t411] T-462 %s: в воротах %d" % (sym, v["n"]), flush=True)
    txt = render(champ, pools, bound, cats, gpools, resel)
    io.open(a.out, "w", encoding="utf-8", newline=NL).write(txt)
    io.open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8",
            newline=NL).write(json.dumps({"champions": champ, "pools": pools,
                                          "gated_pools": gpools, "reselect": resel,
                                          "flip_bound": bound, "catalogs": cats},
                                         ensure_ascii=False, indent=1))
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
