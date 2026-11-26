# -*- coding: utf-8 -*-
"""T-340 П.3-5, ПРЕДПРОВЕРКА: ПЕРЕНОСИТСЯ ЛИ ГРАНИЦА ИЗ ДЕНЕГ С ПОЛОВИНЫ НА ПОЛОВИНУ - ДО ЛЮБОГО ПРОГОНА.

РЕШЕНИЕ ОПЕРАТОРА 28.09: задачу не закрывать, а судить по половинам - выход по границе, измеренной на первой
половине окна, судится на второй. Но граница d* - это ВЫБОР уровня по деньгам окна, и конституция допускает такой
выбор только после предпроверки переноса на том наборе, из которого выбирают. Этот прибор и есть предпроверка, и
он бесплатный: пул T-274 уже посчитан.

  граница   d* (t340_formula_check.d_star) - наименьшее колено K, при котором сумма корзин ЭТОЙ стороны глубиной не
            меньше K отрицательна; считается отдельно по корзинам, ОТКРЫТЫМ в половине A и в половине B;
  перенос   rank_signal.signal(d*_A, d*_B) по конфигам ноги: rho и drift/spread, ворота rho > 0.4 и ratio < 1.0;
  попадание доля конфигов с |d*_A - d*_B| <= 1 среди тех, у кого граница есть на обеих половинах;
  знак      доля конфигов, у которых хвост ДРУГОЙ половины глубже d* своей тоже в минусе. Это не контрфакт (выход
            переоткрывает корзину с другой цены), а необходимое условие: где чужой хвост в плюсе, выход на этой
            границе заведомо режет прибыль.
  раскол    оба направления, A->B и B->A (правило конституции: вывод на половинах докладывается в обе стороны).

ПОЧЕМУ НАБОР - КОНФИГИ, А НЕ УРОВНИ ОДНОГО КОНФИГА. Ранжировать уровни одного конфига по хвосту бессмысленно для
предпроверки: форма хвоста (плюс на мелких коленах, минус на глубоких, ноль за самой глубокой корзиной) общая у
обеих половин по построению, и rho по уровням выйдет высокой при любом шуме. Вопрос задачи другой - граница есть
свойство конфига или случай окна; на него отвечает перенос d* у тех же конфигов.

ЧТО СЛЕДУЕТ. Ворота закрыты на ноге (хоть в одну сторону раскола) - граница из денег на ней не переносится,
вершина не берётся, прогоны п.3 на этой ноге не ставятся. Прогоны - только на ногах, где ворота открыты в обе
стороны и знак держится.

    python -X utf8 scripts/t340_halves.py --self-test
    python -X utf8 scripts/t340_halves.py
"""
# table:ok - предпроверка переноса границы по конфигам пула, рук и денежного вердикта нет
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

LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
#: раскол T-409/T-340 (t409_reach_rule.HALVES): A 2022-06-01..2024-06-22, B 2024-06-22..конец окна
SPLIT = "2024-06-22"
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T340_halves.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T340_halves.json")


CENSOR = True       # a basket that STRADDLES the split belongs to neither half (cloud review 29.09); --no-censor restates the old


def split(cycles: list, at: str = SPLIT, censor: bool = None) -> tuple:
    """A = baskets OPENED and CLOSED before the split; B = baskets opened at or after it. A basket opened in A that closes
    after the split (or never closes) STRADDLES it and belongs to neither: its money is realized in half B, so an A boundary
    built with it carries half-B prices - the "carried from A, judged on B" direction was partly in-sample, and in the
    reverse direction the judging half A held B-era money (cloud review 29.09, T-340.3). censor=False is the old rule
    (by opening time only), kept to restate old verdicts."""
    censor = CENSOR if censor is None else censor
    a, b = [], []
    for c in cycles:
        if str(c.get("open_time") or "") >= at:
            b.append(c)
        elif not censor:
            a.append(c)
        else:
            close = str(c.get("close_time") or "")
            if (close and close >= at) or (not close and c.get("closed") is False):
                continue                                     # straddles the split
            a.append(c)
    return a, b


def tail(cycles: list, direction: int, k: int) -> float:
    """Money of this side's baskets at depth >= k."""
    return sum(float(c.get("profit") or 0.0) for c in cycles
               if int(c.get("direction") or 0) == direction and int(c.get("levels") or 0) >= k)


def m_star(cycles: list, direction: int, kmax: int = 15):
    """SENSITIVITY definition: the knee whose tail is the MOST negative (where cutting would save most); None when
    no tail is negative. d* stays the registered definition; m* answers "does the verdict hang on the first-negative
    rule" and is not searched for a better outcome."""
    best, at = 0.0, None
    for k in range(2, kmax + 1):
        t = tail(cycles, direction, k)
        if t < best:
            best, at = t, k
    return at


def leg_points(sym: str) -> list:
    """One point per pool config: the boundary on each half and the other half's tail below it."""
    from python_bridge.catalog import cardfile
    from t340_formula_check import d_star
    pts = []
    for d in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T274_POOL_*_%s_PAD0p30" % sym))):
        side = "buy" if "_BUY_" in os.path.basename(d) else "sell"
        direction = 1 if side == "buy" else -1
        for p in sorted(glob.glob(os.path.join(d, "*.json")) + glob.glob(os.path.join(d, "*.json.gz"))):
            if os.path.basename(p).startswith("_"):
                continue
            card = cardfile.read_json(p)
            pl = card.get("payload") or ((card.get("test_runs") or [{}])[0])
            cyc = pl.get("cycles") if isinstance(pl.get("cycles"), list) else []
            if not cyc:
                continue
            ca, cb = split(cyc)
            straddle = len(cyc) - len(ca) - len(cb)
            da, db = d_star(ca, direction), d_star(cb, direction)
            ma, mb = m_star(ca, direction), m_star(cb, direction)
            pts.append({"card": os.path.basename(p), "side": side, "d_a": da, "d_b": db, "straddle": straddle,
                        "tail_b_at_da": tail(cb, direction, da) if da is not None else None,
                        "tail_a_at_db": tail(ca, direction, db) if db is not None else None,
                        "m_a": ma, "m_b": mb,
                        "tail_b_at_ma": tail(cb, direction, ma) if ma is not None else None,
                        "tail_a_at_mb": tail(ca, direction, mb) if mb is not None else None,
                        "baskets_a": sum(1 for c in ca if int(c.get("direction") or 0) == direction),
                        "baskets_b": sum(1 for c in cb if int(c.get("direction") or 0) == direction)})
    return pts


def judge(pts: list, key: str = "d") -> dict:
    """Both directions of the split: transfer gate, hit within one knee, sign of the other half's tail.
    key "d" - the registered boundary d*, key "m" - the sensitivity boundary m*."""
    import rank_signal as RS
    ka, kb = key + "_a", key + "_b"
    both = [x for x in pts if x[ka] is not None and x[kb] is not None]
    out = {"configs": len(pts), "with_a": sum(1 for x in pts if x[ka] is not None),
           "with_b": sum(1 for x in pts if x[kb] is not None), "both": len(both),
           "hit1": sum(1 for x in both if abs(x[ka] - x[kb]) <= 1),
           "at2_a": sum(1 for x in pts if x[ka] == 2), "at2_b": sum(1 for x in pts if x[kb] == 2)}
    for tag, sel, jud, tkey in (("a_to_b", ka, kb, "tail_b_at_%sa" % key), ("b_to_a", kb, ka, "tail_a_at_%sb" % key)):
        sig = RS.signal([float(x[sel]) for x in both], [float(x[jud]) for x in both], tag)
        withsel = [x for x in pts if x[sel] is not None]
        neg = sum(1 for x in withsel if (x[tkey] or 0.0) < 0.0)
        out[tag] = {"gate": sig, "sign_neg": neg, "sign_n": len(withsel),
                    "sign_share": (neg / len(withsel)) if withsel else None}
    ok = all(out[t]["gate"].get("allowed") and (out[t]["sign_share"] or 0.0) > 0.5 for t in ("a_to_b", "b_to_a"))
    out["runs_allowed"] = bool(ok)
    return out


def render(res: dict) -> str:
    import provenance
    L = ["T-340 П.3-5, ПРЕДПРОВЕРКА: ПЕРЕНОСИТСЯ ЛИ ГРАНИЦА ИЗ ДЕНЕГ С ПОЛОВИНЫ НА ПОЛОВИНУ (ПУЛ T-274, БЕЗ ПРОГОНОВ)",
         provenance.stamp(profile="честный пул T-274 на платной ленте (пад 0.30), корзины по времени открытия",
                          units={"ног": len(LEGS), "раскол": SPLIT},
                          window="A 2022-06-01..%s, B %s..2026-07-01" % (SPLIT, SPLIT),
                          source="run_catalog/T274_POOL_<SIDE>_<SYM>_PAD0p30"), "",
         "d* - первое колено, с которого сумма корзин стороны глубже него в минусе (определение переписи п.1).",
         "m* - колено с САМЫМ глубоким минусом хвоста: проверка чувствительности, не поиск лучшего исхода.",
         "Ворота переноса (rank_signal, средние ранги): rho > 0.4 И drift/spread < 1.0 по конфигам ноги; d/s '-' -",
         "разброс между конфигами нулевой (у всех одна граница). Знак - доля конфигов, у которых хвост ДРУГОЙ половины",
         "глубже границы своей тоже в минусе (необходимое условие, не контрфакт). 'на 2' - граница на втором колене,",
         "то есть 'не усреднять вовсе': она говорит о знаке многоколенной экономики окна, а не о глубине.", ""]
    for key, title in (("d", "ЗАРЕГИСТРИРОВАННАЯ ГРАНИЦА d*"), ("m", "ЧУВСТВИТЕЛЬНОСТЬ: ГРАНИЦА m*")):
        L += [title,
              "  %-7s %-4s %5s %9s %9s %5s %8s | %-24s %6s | %-24s %6s | %s" % (
                  "нога", "стор", "конф", "есть A/B", "на 2 A/B", "обе", "в колено", "A->B: rho, d/s", "знак",
                  "B->A: rho, d/s", "знак", "прогоны п.3")]
        for sym in LEGS:
            r = res[sym][key]
            cells = []
            for t in ("a_to_b", "b_to_a"):
                g = r[t]["gate"]
                cells.append(("%s, %s %s" % ("-" if "rho" not in g else "%+.2f" % g["rho"],
                                             "-" if g.get("ratio") is None else "%.2f" % g["ratio"],
                                             "откр" if g.get("allowed") else "закр"),
                              "-" if r[t]["sign_share"] is None else "%.0f%%" % (100.0 * r[t]["sign_share"])))
            L.append("  %-7s %-4s %5d %9s %9s %5d %7.0f%% | %-24s %6s | %-24s %6s | %s" % (
                sym, res[sym]["side"], r["configs"], "%d/%d" % (r["with_a"], r["with_b"]),
                "%d/%d" % (r["at2_a"], r["at2_b"]), r["both"], 100.0 * r["hit1"] / r["both"] if r["both"] else 0.0,
                cells[0][0], cells[0][1], cells[1][0], cells[1][1], "СТАВИТЬ" if r["runs_allowed"] else "нет"))
        L.append("")
    n_ok = sum(1 for s in LEGS if res[s]["d"]["runs_allowed"])
    n_ok_m = sum(1 for s in LEGS if res[s]["m"]["runs_allowed"])
    L += ["ПЕРЕХОДЯЩИЕ КОРЗИНЫ (открыты в A, закрыты после раскола - исключены из обеих половин; медиана по конфигам ноги): " +
          ", ".join("%s %s" % (sym, res[sym].get("straddle_median", "-")) for sym in LEGS)]
    L += ["ВОРОТА ОТКРЫТЫ В ОБЕ СТОРОНЫ РАСКОЛА И ЗНАК ДЕРЖИТСЯ: по d* %d ног из %d, по m* %d из %d" % (
        n_ok, len(LEGS), n_ok_m, len(LEGS))]
    if not n_ok:
        L.append("ГРАНИЦА ИЗ ДЕНЕГ НЕ ПЕРЕНОСИТСЯ НИ НА ОДНОЙ НОГЕ: выход по ней - отбор на своём же окне; прогоны п.3 "
                 "не ставятся (конституция: где ранжирование запрещено, вывод поиска не годится вовсе).")
    return "\n".join(L) + "\n"


def self_test() -> int:
    c = [{"direction": 1, "levels": 2, "profit": 50.0, "open_time": "2023-01-01"},
         {"direction": 1, "levels": 3, "profit": 30.0, "open_time": "2023-02-01"},
         {"direction": 1, "levels": 4, "profit": 20.0, "open_time": "2023-03-01"},
         {"direction": 1, "levels": 6, "profit": -40.0, "open_time": "2024-06-21T23:59:59"},
         {"direction": -1, "levels": 9, "profit": -99.0, "open_time": "2023-03-01"},
         {"direction": 1, "levels": 2, "profit": 50.0, "open_time": "2024-06-22T00:00:00"},
         {"direction": 1, "levels": 3, "profit": 30.0, "open_time": "2025-01-01"},
         {"direction": 1, "levels": 5, "profit": 20.0, "open_time": "2025-02-01"},
         {"direction": 1, "levels": 7, "profit": -60.0, "open_time": "2025-03-01"}]
    a, b = split(c)
    assert len(a) == 5 and len(b) == 4, (len(a), len(b))
    from t340_formula_check import d_star
    assert d_star(a, 1) == 4 and d_star(b, 1) == 3, (d_star(a, 1), d_star(b, 1))   # A: 60/10/-20; B: 40/-10
    assert tail(b, 1, 4) == -40.0 and tail(a, 1, 3) == 10.0 and tail(a, -1, 2) == -99.0
    # m*: A tails 60/10/-20/-40/-40/0 -> the first of the deepest, knee 5; B 40/-10/-40/-40/-60/-60/0 -> knee 6
    assert m_star(a, 1) == 5 and m_star(b, 1) == 6 and m_star(a[:3], 1) is None, (m_star(a, 1), m_star(b, 1))
    # a leg where the boundary transfers exactly and the other tail is negative: the gate opens both ways
    pts = [{"d_a": k, "d_b": k, "tail_b_at_da": -1.0, "tail_a_at_db": -1.0} for k in (3, 4, 5, 6, 7, 8, 9, 10)]
    r = judge(pts)
    assert r["runs_allowed"] and r["hit1"] == 8 and r["a_to_b"]["gate"]["allowed"], r
    # the same boundaries but the other half's tail in profit: the sign vetoes the runs
    pts2 = [dict(x, tail_b_at_da=5.0) for x in pts]
    assert not judge(pts2)["runs_allowed"]
    # boundaries that do not transfer (reversed order): the gate closes
    pts3 = [{"d_a": k, "d_b": 13 - k, "tail_b_at_da": -1.0, "tail_a_at_db": -1.0} for k in (3, 4, 5, 6, 7, 8, 9, 10)]
    assert not judge(pts3)["runs_allowed"]
    # cloud review 29.09: a basket opened 2024-06-01 (A) and closed 2025-03-01 (B) straddles the split - out of both halves; the old
    # rule put it into A and its -500 gave A a negative tail (m* = knee 5) where the censored A has none
    cs = [{"direction": 1, "levels": 2, "profit": 50.0, "open_time": "2023-01-01", "close_time": "2023-01-05", "closed": True},
          {"direction": 1, "levels": 3, "profit": 30.0, "open_time": "2023-02-01", "close_time": "2023-02-09", "closed": True},
          {"direction": 1, "levels": 9, "profit": -500.0, "open_time": "2024-06-01", "close_time": "2025-03-01", "closed": True},
          {"direction": 1, "levels": 4, "profit": 10.0, "open_time": "2024-06-01", "closed": False},
          {"direction": 1, "levels": 2, "profit": 5.0, "open_time": "2025-01-01", "close_time": "2025-01-02", "closed": True}]
    ca, cb = split(cs)
    assert len(ca) == 2 and len(cb) == 1, (len(ca), len(cb))
    old_a, _old_b = split(cs, censor=False)
    assert len(old_a) == 4 and m_star(old_a, 1) == 5 and m_star(ca, 1) is None, (len(old_a), m_star(old_a, 1), m_star(ca, 1))
    print("t340_halves self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--no-censor", action="store_true", help="the old rule: baskets by opening time only (restates old verdicts)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    global CENSOR
    CENSOR = not a.no_censor
    res, raw = {}, {}
    for sym in LEGS:
        pts = leg_points(sym)
        raw[sym] = pts
        res[sym] = {"d": judge(pts, "d"), "m": judge(pts, "m"), "side": pts[0]["side"] if pts else "-",
                    "straddle_median": sorted(x["straddle"] for x in pts)[len(pts) // 2] if pts else "-"}
        print("[T-340] %s: конфигов %d, граница d* на обеих половинах у %d, прогоны п.3: %s" % (
            sym, len(pts), res[sym]["d"]["both"], "да" if res[sym]["d"]["runs_allowed"] else "нет"), flush=True)
    text = render(res)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps({"verdict": res, "points": raw}, ensure_ascii=False,
                                                              indent=1))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
