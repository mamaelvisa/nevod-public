# -*- coding: utf-8 -*-
"""T-364, ВРАЖДЕБНАЯ ПРОВЕРКА отчёта docs/reports/T364_hang_selection.txt.

Прибор не пересказывает чужой отчёт, а пытается его СЛОМАТЬ. Проверяются
ровно те места, где на этом проекте чаще всего рождается ложь: круг в
определении, не та величина денег, контроль не той группы, число прочитанных
карточек и затенённая переменная в печати.

ПЯТЬ ПРОВЕРОК, каждая отвечает «да» или «нет» числом:

  A. СКОЛЬКО КАРТОЧЕК РЕАЛЬНО ПРОЧИТАНО. Сырые *.json.gz читаются заново,
     СВОЕЙ арифметикой (gzip + json, без помощников проекта), и доход сторон,
     ликвидация и признак ВОР сверяются с кэшем отчёта строка в строку.

  B. ФОРСИРОВАНА ЛИ ЦИФРА ДЕНЕГ. Признак ВОР(1.0) требует, чтобы минус второй
     стороны был НЕ МЕНЬШЕ плюса первой. Значит buy + sell <= 0, а сумма
     сторон равна net_profit_liquidation. Отсюда у КАЖДОГО вора ликвидация
     <= 0 АРИФМЕТИЧЕСКИ, и «медиана дохода воров отрицательна» - следствие
     определения, а не измерение. Прибор считает, сколько воров нарушают это
     (должно быть 0 - и это и есть доказательство круга).

  C. ТА ЛИ ГРУППА ВЗЯТА ЗА КОНТРОЛЬ. Проходимость ворот сравнивается не с
     «всеми остальными», а с теми, кто НЕСЁТ ТУ ЖЕ СТРУКТУРНУЮ ЧЕРТУ -
     корзину старше 180 суток. Заодно проверяется, не совпадают ли ворота с
     этой чертой тождественно.

  D. ЧЕСТНЫЙ ДЕНЕЖНЫЙ СЧЁТ. Воры сравниваются с НЕ-ворами, которые тоже в
     минусе: только так из сравнения уходит знак, вшитый в определение.

  E. ЗАТЕНЁННАЯ ПЕРЕМЕННАЯ. Итоговая строка чужого отчёта печатает число
     расхождений с сертификатами. Прибор считает это число сам и сравнивает
     с тем, что напечатано в файле.

    python -X utf8 scripts/t364_hang_selection_audit.py --self-test
    python -X utf8 scripts/t364_hang_selection_audit.py --report
    python -X utf8 scripts/t364_hang_selection_audit.py --raw T215_PASSPORT_AUDCAD
"""
from __future__ import annotations

import argparse
import collections
import glob
import gzip
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "docs", "reports", "_t364_facts.jsonl")
PEER = os.path.join(ROOT, "docs", "reports", "T364_hang_selection.txt")
OUT = os.path.join(ROOT, "docs", "reports", "T364_hang_selection_ADVERSARIAL.txt")

#: порог мёртвой стороны паспорта (champion_judge.POLICY["lab-4y"])
DEAD_DAYS = 180.0
#: доля минуса стороны, которую обязана нести ОДНА корзина
CONC = 0.5


# --------------------------------------------------------------------------
# СВОЁ ЧТЕНИЕ СЫРОЙ КАРТОЧКИ - без помощников проекта, чтобы сверка была
# независимой, а не вызовом той же функции с другим именем
# --------------------------------------------------------------------------

def raw_card(path: str) -> dict:
    with gzip.open(path, "rb") as fh:
        return json.loads(fh.read().decode("utf-8"))


def raw_metrics(card: dict):
    pl = card.get("payload") or {}
    m = pl.get("metrics")
    if isinstance(m, dict) and m:
        return m
    runs = pl.get("test_runs") or card.get("test_runs") or []
    tr = runs[0] if isinstance(runs, list) and runs else None
    if not isinstance(tr, dict):
        return None
    m = tr.get("metrics")
    if isinstance(m, dict) and m:
        return m
    return tr if tr.get("trades") is not None else None


def raw_cycles(card: dict) -> list:
    pl = card.get("payload") or {}
    runs = pl.get("test_runs") or card.get("test_runs") or []
    if runs and isinstance(runs[0], dict) and runs[0].get("cycles"):
        return runs[0]["cycles"]
    return pl.get("cycles") or card.get("cycles") or []


def raw_sides(cycles: list) -> dict:
    """{sign: (inc, negsum, worst, worst_h, maxh)} - своя арифметика сторон."""
    acc = {1: [0.0, 0.0, 0.0, 0.0, 0.0], -1: [0.0, 0.0, 0.0, 0.0, 0.0]}
    for c in cycles:
        pr = c.get("profit")
        s = c.get("direction")
        if not isinstance(pr, (int, float)) or s not in (1, -1):
            continue
        h = float(c.get("lifetime_hours") or 0.0)
        a = acc[s]
        a[0] += float(pr)
        if pr < 0:
            a[1] += float(pr)
            if pr < a[2]:
                a[2], a[3] = float(pr), h
        if h > a[4]:
            a[4] = h
    return {k: tuple(v) for k, v in acc.items()}


# --------------------------------------------------------------------------
# ПРИЗНАК - ПЕРЕПИСАН ЗАНОВО, а не импортирован из проверяемого прибора
# --------------------------------------------------------------------------

def is_thief(buy: dict, sell: dict, level: float = 1.0,
             conc: float = CONC, hang_days: float = 30.0) -> bool:
    free, bad = (buy, sell) if buy["inc"] >= sell["inc"] else (sell, buy)
    if free["inc"] <= 0 or bad["inc"] >= 0:
        return False
    if -bad["inc"] < level * free["inc"]:
        return False
    if conc is None:
        return True
    if bad["negsum"] >= -1e-9:
        return False
    if bad["worst"] / bad["negsum"] < conc:
        return False
    return bad["worst_h"] >= hang_days * 24.0


def has_dead(r: dict) -> bool:
    return bool(r["buy"]["dead"] or r["sell"]["dead"])


def ratio(r: dict):
    if r["npl"] is None or not r["edd"] or r["edd"] < 100.0:
        return None
    return r["npl"] / r["edd"]


def med(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def load_cache(path: str = CACHE) -> list:
    out = []
    if not os.path.exists(path):
        return out
    for ln in io.open(path, encoding="utf-8"):
        ln = ln.strip()
        if not ln:
            continue
        d = json.loads(ln)
        if not d.get("_done"):
            out.append(d)
    return out


# --------------------------------------------------------------------------
# A. СВЕРКА С СЫРЫМИ КАРТОЧКАМИ
# --------------------------------------------------------------------------

def check_raw(catalogs: list, cache: list) -> dict:
    idx = {(r["catalog"], r["run_id"]): r for r in cache}
    res = {"files": 0, "read": 0, "thieves": 0, "bad_inc": 0, "bad_npl": 0,
           "bad_worst": 0, "bad_thief": 0, "no_row": 0, "sum_ne_npl": 0}
    for cat in catalogs:
        d = os.path.join(ROOT, "run_catalog", cat)
        for p in sorted(glob.glob(os.path.join(d, "*.json.gz"))):
            res["files"] += 1
            card = raw_card(p)
            m, cyc = raw_metrics(card), raw_cycles(card)
            if m is None or not cyc:
                continue
            res["read"] += 1
            sides = raw_sides(cyc)
            mk = lambda s: {"inc": s[0], "negsum": s[1], "worst": s[2],       # noqa: E731
                            "worst_h": s[3]}
            b, s = mk(sides[1]), mk(sides[-1])
            npl = m.get("net_profit_liquidation")
            npl = float(m.get("net_profit") if npl is None else npl)
            th = is_thief(b, s)
            if th:
                res["thieves"] += 1
            if abs((b["inc"] + s["inc"]) - npl) > max(1.0, 0.001 * abs(npl)):
                res["sum_ne_npl"] += 1
            rid = str(card.get("run_id") or "")[:8]
            row = idx.get((cat, rid))
            if row is None:
                res["no_row"] += 1
                continue
            if abs(row["buy"]["inc"] - b["inc"]) > 1e-6 or abs(row["sell"]["inc"] - s["inc"]) > 1e-6:
                res["bad_inc"] += 1
            if abs((row["npl"] or 0.0) - npl) > 1e-6:
                res["bad_npl"] += 1
            if abs(row["buy"]["worst"] - b["worst"]) > 1e-6 or abs(row["sell"]["worst"] - s["worst"]) > 1e-6:
                res["bad_worst"] += 1
            if th != is_thief(row["buy"], row["sell"]):
                res["bad_thief"] += 1
    return res


# --------------------------------------------------------------------------
# B..E - ПРОВЕРКИ НА КЭШЕ
# --------------------------------------------------------------------------

def check_forced_money(rows: list) -> dict:
    th = [r for r in rows if is_thief(r["buy"], r["sell"])]
    return {"n": len(th),
            "npl_positive": sum(1 for r in th if (r["npl"] or 0.0) > 0),
            "max_npl": max([r["npl"] for r in th], default=None)}


def check_gate_identity(rows: list) -> dict:
    ne = sum(1 for r in rows if bool(r["gate_pass"]) != (not has_dead(r)))
    return {"n": len(rows), "gate_ne_notdead": ne,
            "pass": sum(1 for r in rows if r["gate_pass"]),
            "dead": sum(1 for r in rows if has_dead(r))}


def check_control(rows: list) -> dict:
    """Парный счёт проходимости ворот ВНУТРИ группы с долгой корзиной."""
    by = collections.defaultdict(list)
    for r in rows:
        by[r["catalog"]].append(r)
    naive_w = naive_l = naive_t = 0
    hon_w = hon_l = hon_t = 0
    for c in sorted(by):
        th = [r for r in by[c] if is_thief(r["buy"], r["sell"])]
        nt = [r for r in by[c] if not is_thief(r["buy"], r["sell"])]
        ntd = [r for r in nt if has_dead(r)]
        if th and nt:
            a = sum(1 for r in th if r["gate_pass"]) / len(th)
            b = sum(1 for r in nt if r["gate_pass"]) / len(nt)
            naive_w += a < b
            naive_l += a > b
            naive_t += a == b
        if th and ntd:
            a = sum(1 for r in th if r["gate_pass"]) / len(th)
            b = sum(1 for r in ntd if r["gate_pass"]) / len(ntd)
            hon_w += a < b
            hon_l += a > b
            hon_t += a == b
    return {"naive": (naive_w, naive_l, naive_t), "honest": (hon_w, hon_l, hon_t)}


def check_money_among_losers(rows: list) -> dict:
    by = collections.defaultdict(list)
    for r in rows:
        by[r["catalog"]].append(r)
    all_w = all_l = all_t = 0
    los_w = los_l = los_t = 0
    for c in sorted(by):
        th = [ratio(r) for r in by[c] if is_thief(r["buy"], r["sell"])]
        nt = [ratio(r) for r in by[c] if not is_thief(r["buy"], r["sell"])]
        nl = [ratio(r) for r in by[c]
              if not is_thief(r["buy"], r["sell"]) and (r["npl"] or 0.0) <= 0]
        a, b, d = med(th), med(nt), med(nl)
        if a is not None and b is not None:
            all_w += a > b
            all_l += a < b
            all_t += a == b
        if a is not None and d is not None:
            los_w += a > d
            los_l += a < d
            los_t += a == d
    return {"vs_all": (all_w, all_l, all_t), "vs_losers": (los_w, los_l, los_t)}


_HEX8 = re.compile(r"([0-9a-f]{8})(?:\.js)?$")


def check_certs(rows: list) -> dict:
    sys.path.insert(0, ROOT)
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import champion_judge as cj                                # noqa: E402
    by = collections.defaultdict(list)
    for r in rows:
        by[r["catalog"]].append(r)
    ncert = mism = 0
    for cat in sorted(by):
        cset = set()
        for p in glob.glob(os.path.join(cj.CERT_DIR, "%s__*.cert.json" % cat)):
            m = _HEX8.search(os.path.basename(p)[:-len(".cert.json")])
            if not m:
                continue
            try:
                d = json.load(io.open(p, encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if d.get("passed"):
                cset.add(m.group(1))
        if not cset:
            continue
        ncert += 1
        mism += sum(1 for r in by[cat] if r["gate_pass"] != (r["run_id"] in cset))
    printed = None
    if os.path.exists(PEER):
        m = re.search(r"расхождений\s+(\d+)", io.open(PEER, encoding="utf-8").read())
        if m:
            printed = int(m.group(1))
    return {"catalogs": ncert, "mismatches": mism, "printed_in_peer": printed}


# --------------------------------------------------------------------------
# САМОПРОВЕРКА - ЛОВИТ ПОДСУНУТУЮ ПОЛОМКУ
# --------------------------------------------------------------------------

def _side(inc, negsum=0.0, worst=0.0, worst_h=0.0, dead=False):
    return {"inc": inc, "negsum": negsum, "worst": worst, "worst_h": worst_h,
            "n": 1, "maxh": worst_h, "hang": worst_h >= 720.0, "dead": dead}


def _row(cat, rid, buy, sell, gate, npl, edd=1000.0):
    return {"catalog": cat, "run_id": rid, "buy": buy, "sell": sell,
            "gate_pass": gate, "npl": npl, "edd": edd, "trades": 100,
            "hard_fail": [] if gate else ["no_dead_side"]}


def self_test() -> int:
    bad = []

    # 1. ПРИЗНАК: канонический вор и три соседа, которыми он НЕ является.
    good = _side(1000.0)
    hang = _side(-1200.0, -1200.0, -1200.0, 60 * 24.0, dead=False)
    if not is_thief(good, hang):
        bad.append("канонический вор не опознан")
    smear = _side(-1200.0, -1200.0, -12.0, 3.0)
    if is_thief(good, smear):
        bad.append("размазанный минус засчитан вором")
    short = _side(-1200.0, -1200.0, -1200.0, 29 * 24.0)
    if is_thief(good, short):
        bad.append("корзина 29 суток засчитана висяком")
    small = _side(-400.0, -400.0, -400.0, 60 * 24.0)
    if is_thief(good, small, level=1.0):
        bad.append("минус меньше плюса засчитан тотальной кражей")
    if not is_thief(good, small, level=0.3):
        bad.append("порог level не работает вниз")

    # 1a. ПОРОГ СОСРЕДОТОЧЕНИЯ ПРИБИТ ПО ЗНАЧЕНИЮ, а не только «есть/нет»:
    #     именно этого не ловит самопроверка проверяемого прибора (0.0 и 0.99
    #     проходят её молча), поэтому здесь два случая по обе стороны 0.5.
    part = _side(-1200.0, -1200.0, -480.0, 60 * 24.0)      # доля 0.40 < 0.50
    if is_thief(good, part, conc=0.5):
        bad.append("доля 0.40 засчитана сосредоточенной при пороге 0.50")
    if not is_thief(good, part, conc=0.3):
        bad.append("доля 0.40 не засчитана при пороге 0.30")
    part2 = _side(-1200.0, -1200.0, -720.0, 60 * 24.0)     # доля 0.60 > 0.50
    if not is_thief(good, part2, conc=0.5):
        bad.append("доля 0.60 не засчитана сосредоточенной при пороге 0.50")
    if is_thief(good, part2, conc=0.9):
        bad.append("доля 0.60 засчитана при пороге 0.90")
    #     и те же два случая БЕЗ явного порога - иначе правка самой константы
    #     CONC в шапке файла прошла бы молча (ровно эта дыра найдена у
    #     проверяемого прибора 20.09)
    if is_thief(good, part):
        bad.append("доля 0.40 засчитана вором при ПОРОГЕ ПО УМОЛЧАНИЮ")
    if not is_thief(good, part2):
        bad.append("доля 0.60 не засчитана вором при ПОРОГЕ ПО УМОЛЧАНИЮ")

    # 2. ФОРСИРОВАННЫЕ ДЕНЬГИ: вор с ПОЛОЖИТЕЛЬНОЙ ликвидацией невозможен,
    #    и проверка обязана это заметить, если такой всё же подсунут.
    ok_rows = [_row("C", "a", good, hang, False, -200.0)]
    if check_forced_money(ok_rows)["npl_positive"] != 0:
        bad.append("нарушение арифметики найдено там, где его нет")
    liar = [_row("C", "b", good, hang, False, +500.0)]     # подсунутая поломка
    if check_forced_money(liar)["npl_positive"] != 1:
        bad.append("вор с положительной ликвидацией НЕ пойман")

    # 3. ТОЖДЕСТВО ВОРОТ: подсовывается карточка, где ворота НЕ равны
    #    «нет корзины старше 180 суток» - проверка обязана её увидеть.
    clean = _row("C", "c", good, _side(100.0), True, 1100.0)
    dead_row = _row("C", "d", _side(100.0, dead=True), _side(100.0), False, 200.0)
    if check_gate_identity([clean, dead_row])["gate_ne_notdead"] != 0:
        bad.append("тождество ворот сломано на согласованных карточках")
    broken = _row("C", "e", _side(100.0, dead=True), _side(100.0), True, 200.0)
    if check_gate_identity([clean, broken])["gate_ne_notdead"] != 1:
        bad.append("расхождение ворот и признака мёртвой стороны НЕ поймано")

    # 4. КОНТРОЛЬНАЯ ГРУППА: в кампании, где ворота режут ВСЕХ с долгой
    #    корзиной, наивный счёт обязан дать «воры хуже», а честный - ничью.
    camp = ([_row("K", "t%d" % i, good, hang, False, -200.0) for i in range(4)]
            + [_row("K", "d%d" % i, _side(100.0, dead=True), _side(50.0), False, 150.0)
               for i in range(4)]
            + [_row("K", "g%d" % i, _side(100.0), _side(50.0), True, 150.0)
               for i in range(4)])
    for r in camp:
        r["buy"].setdefault("dead", False)
    got = check_control(camp)
    if got["naive"] != (1, 0, 0):
        bad.append("наивный контроль посчитан неверно: %s" % (got["naive"],))
    if got["honest"] != (0, 0, 1):
        bad.append("честный контроль (внутри группы с долгой корзиной) неверен: %s"
                   % (got["honest"],))

    # 5. ДЕНЬГИ СРЕДИ УБЫТОЧНЫХ: вор -0.2, не-вор-убыток -0.5, чистый +1.5.
    #    Против ВСЕХ вор проигрывает, среди убыточных - выигрывает.
    money = ([_row("M", "t1", good, hang, False, -200.0, edd=1000.0)]
             + [_row("M", "n1", _side(100.0), _side(-600.0, -600.0, -6.0, 3.0),
                     False, -500.0, edd=1000.0)]
             + [_row("M", "g1", _side(1600.0), _side(-100.0, -100.0, -5.0, 2.0),
                     True, 1500.0, edd=1000.0)])
    got = check_money_among_losers(money)
    if got["vs_all"] != (0, 1, 0):
        bad.append("денежный счёт против всех неверен: %s" % (got["vs_all"],))
    if got["vs_losers"] != (1, 0, 0):
        bad.append("денежный счёт среди убыточных неверен: %s" % (got["vs_losers"],))

    if bad:
        print("[t364-audit] САМОПРОВЕРКА ПРОВАЛЕНА:")
        for b in bad:
            print("   - " + b)
        return 1
    print("[t364-audit] самопроверка: 17 подсунутых поломок пойманы (признак и "
          "три его соседа, порог level, порог сосредоточения по ОБЕ стороны 0.5, "
          "вор с положительной ликвидацией, расхождение ворот с мёртвой стороной, "
          "наивный и честный контроль, денежный счёт против всех и среди убыточных)")
    return 0


# --------------------------------------------------------------------------
# ОТЧЁТ
# --------------------------------------------------------------------------

def report(out=sys.stdout) -> None:
    P = lambda s="": out.write(s + "\n")                       # noqa: E731
    rows = load_cache()
    t215 = [r for r in rows if r["catalog"].startswith("T215_PASSPORT")]
    raw = check_raw(["T215_PASSPORT_AUDCAD", "T215_PASSPORT_NZDCHF",
                     "T215_PASSPORT_GBPCAD", "T215_PASSPORT_CADCHF"], rows)
    forced = check_forced_money(t215)
    ident = check_gate_identity(rows)
    ctrl = check_control(t215)
    money = check_money_among_losers(t215)
    certs = check_certs(rows)

    P("T-364, ВРАЖДЕБНАЯ ПРОВЕРКА: docs/reports/T364_hang_selection.txt")
    P("=" * 100)
    P("Каждое число ниже посчитано ЭТИМ прибором заново, своей арифметикой.")
    P("")
    P("A. ЧТО РЕАЛЬНО ПРОЧИТАНО ИЗ СЫРЫХ КАРТОЧЕК (4 каталога)")
    P("   файлов %d, прочитано %d, воров ВОР1.0/30д %d" % (raw["files"], raw["read"], raw["thieves"]))
    P("   расхождений с кэшем: доход сторон %d, ликвидация %d, худшая корзина %d, признак %d"
      % (raw["bad_inc"], raw["bad_npl"], raw["bad_worst"], raw["bad_thief"]))
    P("   карточек, где сумма сторон не равна ликвидации: %d" % raw["sum_ne_npl"])
    P("")
    P("B. ФОРСИРОВАНА ЛИ ЦИФРА ДЕНЕГ")
    P("   воров в T215 %d, из них с ликвидацией > 0: %d, максимум ликвидации %.2f"
      % (forced["n"], forced["npl_positive"], forced["max_npl"] or 0.0))
    P("   ВЫВОД: ВОР1.0 означает минус >= плюса, сумма сторон = ликвидация,")
    P("   значит ликвидация <= 0 у КАЖДОГО вора по арифметике. «Медиана дохода")
    P("   воров отрицательна» - следствие определения, не измерение.")
    P("")
    P("C. СОВПАДАЮТ ЛИ ВОРОТА С ОДНИМ ПРИЗНАКОМ")
    P("   карточек %d, прошло ворота %d, несут корзину >= 180 суток %d"
      % (ident["n"], ident["pass"], ident["dead"]))
    P("   карточек, где ворота НЕ равны «нет корзины >= 180 суток»: %d"
      % ident["gate_ne_notdead"])
    P("")
    P("D. КОНТРОЛЬНАЯ ГРУППА (парный счёт проходимости ворот по кампаниям)")
    P("   против ВСЕХ не-воров:            воры хуже %d, лучше %d, поровну %d" % ctrl["naive"])
    P("   против не-воров С ДОЛГОЙ КОРЗИНОЙ: воры хуже %d, лучше %d, поровну %d" % ctrl["honest"])
    P("")
    P("E. ДЕНЬГИ (парный счёт медиан дохода на пол по кампаниям)")
    P("   воры против ВСЕХ не-воров:      выше %d, ниже %d, поровну %d" % money["vs_all"])
    P("   воры против УБЫТОЧНЫХ не-воров: выше %d, ниже %d, поровну %d" % money["vs_losers"])
    P("")
    P("F. ЗАТЕНЁННАЯ ПЕРЕМЕННАЯ В ИТОГОВОЙ СТРОКЕ ЧУЖОГО ОТЧЁТА")
    P("   сертифицированных каталогов %d, расхождений посчитано мной %d, напечатано в отчёте %s"
      % (certs["catalogs"], certs["mismatches"], certs["printed_in_peer"]))
    P("")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--raw", nargs="*", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.raw is not None:
        print(check_raw(a.raw or ["T215_PASSPORT_AUDCAD"], load_cache()))
        return 0
    if a.report:
        if a.out:
            with io.open(a.out, "w", encoding="utf-8") as fh:
                report(fh)
            print("[t364-audit] %s" % a.out)
        else:
            report()
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
