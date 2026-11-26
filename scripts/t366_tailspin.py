# -*- coding: utf-8 -*-
"""T-366 ступень 2, п.3: СКОЛЬКО ДЛИТСЯ ШТОПОР - от последнего спокойного часа до стоп-аута.

ЗАЧЕМ. Спасать депозит можно только тем правилом, которое успевает. Если от начала беды до
пробоя проходят часы, правила по возрасту корзины (96-720 ч) к ней принципиально не
успевают, и вся семья рычагов переезжает в маржу и плавающий убыток. Ступень 1 (FINDINGS
T-366.2) нашла 2210 смертей среди 197 274 карточек с известным исходом; здесь у каждой
смерти, где есть часовые кривые, меряется время.

ЧТО ТАКОЕ "СПОКОЙНЫЙ ЧАС" - определено ДО счёта, без денежного масштаба (депозиты у
кампаний разные). F(h) - суммарный плавающий минимум часа по обеим сторонам, Fb - он же в
час пробоя. Для доли q глубины пробоя (0.25, 0.5, 0.75) - последний час ДО пробоя, где
убыток был мельче q x Fb; штопор на этой глубине длится от того часа до пробоя. "Ровный" -
последний час, где убыток меньше 2% от Fb. Это ОБНАРУЖЕНИЕ по ходу, а не отбор конфигов:
ни одна карточка здесь ничего не выбирает.

КАРТОЧКИ ДВУХ РАСКЛАДОК (payload и test_runs[0]) - урок ступени 1, где одна раскладка
читалась слепо и смертей насчиталось 45 вместо 2210.

    python -X utf8 scripts/t366_tailspin.py
    python -X utf8 scripts/t366_tailspin.py --self-test
"""
# table:ok - распределение времени по смертям одной переписи, рычага нет
import argparse
import datetime as dt
import io
import json
import os
import statistics as st
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CENSUS = os.path.join(ROOT, "docs", "reports", "T366_stopout_census.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T366_tailspin.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T366_tailspin.json")
PART = os.path.join(ROOT, "logs", "t366_tailspin_part.json")
DEPTHS = (0.25, 0.5, 0.75)
FLAT = 0.02


def layout(card: dict) -> dict:
    pay = card.get("payload")
    if isinstance(pay, dict) and pay:
        return pay
    tr = card.get("test_runs") or [{}]
    return tr[0] if tr and isinstance(tr[0], dict) else {}


def _epoch(t) -> float | None:
    if t is None:
        return None
    if isinstance(t, (int, float)):
        return float(t) / (1000.0 if t > 1e11 else 1.0)
    s = str(t).replace("Z", "")
    if "." in s:                    # the cards write NANOseconds; fromisoformat (3.10) takes at most 6 digits
        head, frac = s.split(".", 1)
        digits = "".join(ch for ch in frac if ch.isdigit())
        s = head + "." + (digits + "000000")[:6] + frac[len(digits):]
    try:
        return dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp()
    except ValueError:
        return None


def combined(hc: dict) -> tuple:
    """(hour epochs, summed floating minimum per hour) over both sides."""
    lo, sh = hc.get("long") or {}, hc.get("short") or {}
    ep = lo.get("hour_epoch") or sh.get("hour_epoch") or []
    fl, fs = lo.get("floating_min") or [], sh.get("floating_min") or []
    f = [(fl[i] if i < len(fl) and fl[i] is not None else 0.0) + (fs[i] if i < len(fs) and fs[i] is not None else 0.0)  # closed:ok extremes only (the worst floating and the first hour of a crossing, one leg): a closed hour repeats its live predecessor and cannot be the first hour of a crossing (T-525)
         for i in range(len(ep))]
    return [float(x) for x in ep], f


def timeline(ep: list, f: list, t_b: float) -> dict | None:
    """Hours from the last calm hour at each depth to the breach; None when unreadable."""
    idx = None
    for i, e in enumerate(ep):
        if e <= t_b:
            idx = i
        else:
            break
    if idx is None:
        return None
    fb = min(f[:idx + 1]) if idx >= 0 else None
    if fb is None or fb >= 0:
        return None
    out = {"floating_at_breach": fb, "hours_in_run": idx + 1}
    for q in DEPTHS + (FLAT,):
        last = None
        for i in range(idx, -1, -1):
            if f[i] > q * fb:
                last = i
                break
        key = "flat" if q == FLAT else "q%02d" % int(q * 100)
        out[key] = None if last is None else round((t_b - ep[last]) / 3600.0, 1)
    return out


def walk(limit: int = 0) -> dict:
    from python_bridge.catalog import cardfile
    rows = json.load(io.open(CENSUS, encoding="utf-8"))["rows"]
    dead = [r for r in rows if r.get("stopped")]
    done = json.load(io.open(PART, encoding="utf-8")) if os.path.exists(PART) else {}
    t0 = time.time()
    for k, r in enumerate(dead[:limit] if limit else dead):
        p = r["file"]
        if p in done:
            continue
        rec = {"symbol": r.get("symbol"), "study": r.get("study"), "status": "?"}
        try:
            pl = layout(cardfile.read_json(p if os.path.isabs(p) else os.path.join(ROOT, p)))
            so = pl.get("stop_out") or {}
            t_b = _epoch(so.get("time"))
            hc = pl.get("hourly_curves") or {}
            if t_b is None:
                rec["status"] = "нет времени пробоя"
            elif not hc:
                rec["status"] = "нет часовых кривых"
            else:
                tl = timeline(*combined(hc), t_b)
                rec.update(tl or {})
                rec["status"] = "ok" if tl else "кривая не читается"
        except Exception as e:                                      # noqa: BLE001
            rec["status"] = "ошибка: %s" % type(e).__name__
        done[p] = rec
        if (k + 1) % 100 == 0:
            io.open(PART, "w", encoding="utf-8").write(json.dumps(done, ensure_ascii=False))
            print("[штопор] %d из %d, %.0f с" % (k + 1, len(dead), time.time() - t0), flush=True)
    io.open(PART, "w", encoding="utf-8").write(json.dumps(done, ensure_ascii=False))
    return done


# ---- п.4: DETECTION on the go, and its false alarms on the survivors of the same campaigns ----
THETAS = (0.1, 0.2, 0.3, 0.5, 0.7, 0.9)     # floating loss as a share of the DEPOSIT
# THE MONEY WORLD OF THE CENSUS IS ACCUMULATION: 91% of its deaths reached a floating loss above
# the whole deposit (median 1.41 x) - profit left on the account was the cushion. Under the
# operator's rule (the piggy bank, 24.09) there is no cushion, so the same card dies EARLIER:
# at the first hour where the floating loss eats the deposit less half the margin (stop-out 50%).
# Detection is judged in BOTH worlds; the piggy one is the one the operator trades.
SURVIVORS_PER_DEATH = 3
DETECT_JSON = os.path.join(ROOT, "docs", "reports", "T366_detect.json")
DETECT_TXT = os.path.join(ROOT, "docs", "reports", "T366_detect.txt")
DETECT_PART = os.path.join(ROOT, "logs", "t366_detect_part.json")


def deposit_of(card: dict, pl: dict) -> float | None:
    wf = card.get("worker_flags") or pl.get("worker_flags") or []
    if "--reference-deposit" in wf:
        try:
            return float(wf[wf.index("--reference-deposit") + 1])
        except (ValueError, IndexError):
            pass
    m = pl.get("metrics") or pl
    v = m.get("deposit") or m.get("reference_deposit")
    return float(v) if v else None


def combined_margin(hc: dict) -> list:
    lo, sh = hc.get("long") or {}, hc.get("short") or {}
    ml, ms = lo.get("margin_close") or [], sh.get("margin_close") or []
    n = max(len(ml), len(ms))
    return [(ml[i] if i < len(ml) and ml[i] is not None else 0.0) + (ms[i] if i < len(ms) and ms[i] is not None else 0.0)  # closed:ok first-passage of piggy_death (one leg): see t366 f above (T-525)
            for i in range(n)]


def piggy_death(ep: list, f: list, mar: list, deposit: float, t_end: float) -> float | None:
    """First hour where equity without a cushion (deposit + floating) falls to half the margin."""
    for i, e in enumerate(ep):
        if e > t_end:
            break
        m = mar[i] if i < len(mar) else 0.0
        if deposit + f[i] <= 0.5 * m:
            return e
    return None


def piggy_death_machine(pl: dict, ep: list, f: list, mar: list, deposit: float) -> tuple:
    """(death epoch or None, "machine" | "approx") - THE project's money rule, not a copy of it.

    The first count (28.09 03:46) used deposit + floating <= half the margin, which forgets the
    realized losses that stay on a piggy account until later takes cover them - the debt named in
    FINDINGS T-366.4. Here the cycles go through t268.withdrawal_machine (mode "tp"). A card whose
    cycles carry no profit cannot be replayed; it keeps the approximation and is counted apart."""
    cyc = pl.get("cycles") or (pl.get("metrics") or {}).get("cycles") or []
    if not isinstance(cyc, list) or not cyc or not any("profit" in c for c in cyc if isinstance(c, dict)):
        return piggy_death(ep, f, mar, deposit, ep[-1] if ep else 0.0), "approx"
    import t268_mutual_aid as M
    cycles = []
    for c in cyc:
        if isinstance(c, dict) and c.get("closed") and c.get("close_time") and c.get("profit") is not None:
            e = _epoch(c["close_time"])
            if e is not None:
                cycles.append((e, float(c["profit"])))
    cycles.sort()
    hours = [(int(e), float(fl), float(mar[i] if i < len(mar) else 0.0)) for i, (e, fl) in enumerate(zip(ep, f))]
    r = M.withdrawal_machine({"X": {"hours": hours, "cycles": cycles}}, capital=deposit, mode="tp")
    return r.get("dead_at"), "machine"


def alarms(ep: list, f: list, deposit: float, t_end: float) -> dict:
    """{theta: first hour epoch where the floating loss reached theta x deposit, or None}, up to t_end."""
    out = {}
    for th in THETAS:
        out[th] = None
        for e, v in zip(ep, f):
            if e > t_end:
                break
            if -v >= th * deposit:
                out[th] = e
                break
    return out


def detect_walk() -> dict:
    """Deaths (with curves) and a same-campaign sample of survivors; per card the first alarm per theta."""
    import random
    from collections import defaultdict
    from python_bridge.catalog import cardfile
    from t366_stopout_census import campaign_of
    rows = json.load(io.open(CENSUS, encoding="utf-8"))["rows"]
    dead = [r for r in rows if r.get("stopped")]
    alive_by = defaultdict(list)
    for r in rows:
        if r.get("known") and r.get("stopped") is False:
            alive_by[campaign_of(r)].append(r)
    want = defaultdict(int)
    for r in dead:
        want[campaign_of(r)] += SURVIVORS_PER_DEATH
    rng = random.Random(366)
    sample = []
    for camp, n in sorted(want.items()):
        pool = alive_by.get(camp) or []
        sample += rng.sample(pool, min(n, len(pool)))
    done = json.load(io.open(DETECT_PART, encoding="utf-8")) if os.path.exists(DETECT_PART) else {}
    todo = [(r, True) for r in dead] + [(r, False) for r in sample]
    t0 = time.time()
    for k, (r, is_dead) in enumerate(todo):
        p = r["file"]
        if p in done:
            continue
        rec = {"dead": is_dead, "campaign": campaign_of(r), "symbol": r.get("symbol"), "status": "?"}
        try:
            card = cardfile.read_json(p if os.path.isabs(p) else os.path.join(ROOT, p))
            pl = layout(card)
            dep = deposit_of(card, pl)
            hc = pl.get("hourly_curves") or {}
            t_b = _epoch((pl.get("stop_out") or {}).get("time")) if is_dead else None
            if not dep:
                rec["status"] = "нет депозита"
            elif not hc:
                rec["status"] = "нет часовых кривых"
            elif is_dead and t_b is None:
                rec["status"] = "нет времени пробоя"
            else:
                ep, f = combined(hc)
                t_end = t_b if is_dead else (ep[-1] if ep else 0.0)
                al = alarms(ep, f, dep, t_end)
                pd_at, pd_how = piggy_death_machine(pl, ep, f, combined_margin(hc), dep)
                rec.update(status="ok", deposit=dep, breach=t_b,
                           max_loss_share=round(-min(f) / dep, 4) if f else 0.0,
                           alarm_at={str(th): v for th, v in al.items()},
                           piggy_death=pd_at, piggy_how=pd_how)
        except Exception as e:                                      # noqa: BLE001
            rec["status"] = "ошибка: %s" % type(e).__name__
        done[p] = rec
        if (k + 1) % 200 == 0:
            io.open(DETECT_PART, "w", encoding="utf-8").write(json.dumps(done, ensure_ascii=False))
            print("[обнаружение] %d из %d, %.0f с" % (k + 1, len(todo), time.time() - t0), flush=True)
    io.open(DETECT_PART, "w", encoding="utf-8").write(json.dumps(done, ensure_ascii=False))
    return done


def detect_render(done: dict) -> str:
    import provenance
    recs = [r for r in done.values() if r.get("status") == "ok"]
    dead = [r for r in recs if r["dead"]]
    alive = [r for r in recs if not r["dead"]]
    L = ["T-366 СТУПЕНЬ 2, П.4: ВИДЕН ЛИ ШТОПОР НА ХОДУ - ПОРОГ ПЛАВАЮЩЕГО УБЫТКА И ЕГО ЛОЖНЫЕ ТРЕВОГИ",
         provenance.stamp(profile="карточки переписи T-366: смерти и выжившие тех же кампаний (по 3 на смерть)",
                          units={"смертей": len(dead), "выживших": len(alive)}, window="по окнам кампаний",
                          source="docs/reports/T366_stopout_census.json -> run_catalog"),
         "",
         "ПРИЗНАК: плавающий убыток обеих сторон достиг доли депозита theta. Это ОБНАРУЖЕНИЕ на ходу, не",
         "отбор конфигов: порог один на всех, ни одна карточка ничего не выбирает.",
         "",
         "МИР НАКОПЛЕНИЯ (как считалась перепись: прибыль копится на счёте и служит подушкой)",
         "  смертей %d, выживших %d; максимальный убыток / депозит у смертей медиана %.2f, у выживших %.2f"
         % (len(dead), len(alive), st.median([r["max_loss_share"] for r in dead]) if dead else 0.0,
            st.median([r["max_loss_share"] for r in alive]) if alive else 0.0)]
    L += _detect_table(dead, alive, lambda r: r["breach"], "пробоя")
    # the piggy world: the same cards, death = the first hour the cushion-free equity hits half the margin
    pdead = [r for r in recs if r.get("piggy_death") is not None]
    palive = [r for r in recs if r.get("piggy_death") is None]
    from collections import Counter
    how = Counter(r.get("piggy_how", "approx") for r in recs)
    L += ["", "МИР КОПИЛКИ (правило оператора 24.09, машина вывода t268 в режиме tp: каждый тейк сразу",
          "в копилку, убыток остаётся на счёте, смерть - уровень маржи ниже 50%); те же карточки:",
          "смертей по копилке %d, из них умерших и в переписи %d, выживших по копилке %d"
          % (len(pdead), sum(1 for r in pdead if r["dead"]), len(palive)),
          "прогнано машиной %d карточек, приближением (в циклах нет прибыли) %d"
          % (how.get("machine", 0), how.get("approx", 0))]
    L += _detect_table(pdead, palive, lambda r: r["piggy_death"], "смерти по копилке")
    return "\n".join(L) + "\n"


def _detect_table(dead: list, alive: list, death_at, what: str) -> list:
    L = ["  %-7s %9s %9s %9s %9s   %12s" % ("theta", "смертей", "запас", "запас", "запас", "выживших"),
         "  %-7s %9s %9s %9s %9s   %12s" % ("", "поймано", "медиана ч", "p10 ч", ">=24 ч", "с тревогой")]
    if not dead or not alive:
        return L + ["  (пусто)"]
    for th in THETAS:
        k = str(th)
        lead = []
        for r in dead:
            a, d = r["alarm_at"].get(k), death_at(r)
            if a is not None and d is not None and a < d:
                lead.append((d - a) / 3600.0)
        fa = sum(1 for r in alive if r["alarm_at"].get(k) is not None)
        L.append("  %-7s %8.0f%% %9s %9s %8.0f%%   %11.1f%%" % (
            "%.0f%%" % (100 * th), 100.0 * len(lead) / len(dead),
            "%.1f" % st.median(lead) if lead else "-", "%.1f" % _q(lead, 0.1) if lead else "-",
            100.0 * sum(1 for x in lead if x >= 24) / len(dead), 100.0 * fa / len(alive)))
    L.append("  (запас - часы от первой тревоги до %s, только если тревога была РАНЬШЕ; \">=24 ч\" - от всех смертей)" % what)
    return L


def _q(v: list, p: float) -> float:
    s = sorted(v)
    return s[min(len(s) - 1, max(0, int(round(p * (len(s) - 1)))))]


def render(done: dict) -> str:
    import provenance
    from collections import Counter
    recs = list(done.values())
    ok = [r for r in recs if r.get("status") == "ok"]
    L = ["T-366 СТУПЕНЬ 2, П.3: СКОЛЬКО ДЛИТСЯ ШТОПОР - ОТ ПОСЛЕДНЕГО СПОКОЙНОГО ЧАСА ДО СТОП-АУТА",
         provenance.stamp(profile="карточки смертей переписи T-366 (обе раскладки), часовые кривые движка",
                          units={"смертей": len(recs), "с кривыми": len(ok)}, window="по окнам кампаний",
                          source="docs/reports/T366_stopout_census.json -> run_catalog"),
         "",
         "ПОКРЫТИЕ: смертей %d, прочитано с кривыми %d; без кривых или времени: %s" % (
             len(recs), len(ok), ", ".join("%s %d" % kv for kv in Counter(r["status"] for r in recs if r["status"] != "ok").most_common())),
         "",
         "  %-24s %7s %7s %7s %7s %7s   %7s %7s" % ("глубина начала", "p10", "p25", "медиана", "p75", "p90", "<24 ч", "<96 ч")]
    for key, name in (("flat", "ровный (<2% пробоя)"), ("q25", "четверть глубины"), ("q50", "половина глубины"),
                      ("q75", "три четверти")):
        v = [r[key] for r in ok if r.get(key) is not None]
        if not v:
            continue
        L.append("  %-24s %7.1f %7.1f %7.1f %7.1f %7.1f   %6.0f%% %6.0f%%" % (
            name, _q(v, 0.1), _q(v, 0.25), st.median(v), _q(v, 0.75), _q(v, 0.9),
            100.0 * sum(1 for x in v if x < 24) / len(v), 100.0 * sum(1 for x in v if x < 96) / len(v)))
    L.append("  (часы от последнего часа, где убыток был мельче доли глубины пробоя, до самого пробоя)")
    L.append("")
    by = Counter(r["symbol"] for r in ok)
    L.append("ПО СИМВОЛАМ (медиана от половины глубины, ч; смертей):")
    for sym, n in by.most_common(8):
        v = [r["q50"] for r in ok if r["symbol"] == sym and r.get("q50") is not None]
        if v:
            L.append("  %-8s %7.1f  (%d)" % (sym, st.median(v), n))
    return "\n".join(L) + "\n"


def self_test() -> int:
    h = 3600.0
    ep = [i * h for i in range(10)]
    f = [0, -1, 0, -2, -5, -10, -30, -60, -90, -100]
    tl = timeline(ep, f, 9 * h + 10)
    # breach depth -100: h7 (-60) is deeper than -50, so the last hour calmer than half is h6 (-30)
    assert abs(tl["q50"] - 3.0) < 0.01, tl
    assert abs(tl["q25"] - 4.0) < 0.01, tl                         # h6 (-30) is deeper than -25, h5 (-10) is not
    assert abs(tl["q75"] - 2.0) < 0.01, tl                         # h7 (-60) is shallower than -75
    assert abs(tl["flat"] - 7.0) < 0.01, tl                        # h2 (0) is the last almost-flat hour
    assert timeline(ep, [0.0] * 10, 5 * h) is None                  # no loss - nothing to time
    assert layout({"test_runs": [{"stop_out": {"time": "x"}}]})["stop_out"]["time"] == "x"
    assert layout({"payload": {"a": 1}, "test_runs": [{"b": 2}]}) == {"a": 1}
    assert abs(_epoch("2024-08-05T00:00:00") - 1722816000.0) < 1e-6
    # the mini-run on 30 deaths read NO breach time: the cards write nanoseconds
    assert abs(_epoch("2023-01-25T08:11:43.355000000") - (_epoch("2023-01-25T08:11:43") + 0.355)) < 1e-6
    al = alarms([0.0, h, 2 * h, 3 * h, 4 * h], [0, -5, -25, -60, -80], 100.0, 4 * h)
    assert al == {0.1: 2 * h, 0.2: 2 * h, 0.3: 3 * h, 0.5: 3 * h, 0.7: 4 * h, 0.9: None}, al
    assert alarms([0.0, h], [0, -90], 100.0, 0.5 * h)[0.5] is None, "an alarm after the end must not count"
    # piggy death: deposit 100, margin 20 -> dies when floating <= -(100 - 10) = -90
    assert piggy_death([0.0, h, 2 * h], [0, -85, -95], [20, 20, 20], 100.0, 2 * h) == 2 * h
    assert piggy_death([0.0, h], [0, -85], [20, 20], 100.0, h) is None
    # the debt of T-366.4: a take of +50 leaves for the piggy bank, a loss of -60 STAYS; floating -45
    # then kills the account (equity -5) - the machine sees it, the cushion-free approximation does not
    pl = {"cycles": [{"closed": True, "close_time": "1970-01-01T01:00:00", "profit": 50.0},
                     {"closed": True, "close_time": "1970-01-01T02:00:00", "profit": -60.0}]}
    ep4, f4, m4 = [0.0, h, 2 * h, 3 * h], [0.0, 0.0, 0.0, -45.0], [10.0] * 4
    assert piggy_death_machine(pl, ep4, f4, m4, 100.0) == (3 * h, "machine")
    assert piggy_death(ep4, f4, m4, 100.0, 3 * h) is None
    assert piggy_death_machine({"cycles": [{"closed": True}]}, ep4, f4, m4, 100.0)[1] == "approx"
    assert deposit_of({"worker_flags": ["--reference-deposit", "90000"]}, {}) == 90000.0
    assert deposit_of({}, {"metrics": {"deposit": 10000.0}}) == 10000.0
    print("t366_tailspin self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, default=0, help="мини-прогон: первые N смертей")
    ap.add_argument("--detect", action="store_true", help="п.4: порог убытка, запас до пробоя, ложные тревоги")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.detect:
        done = detect_walk()
        text = detect_render(done)
        io.open(DETECT_TXT, "w", encoding="utf-8").write(text)
        io.open(DETECT_JSON, "w", encoding="utf-8").write(json.dumps(done, ensure_ascii=False))
        print(text)
        return 0
    done = walk(a.limit)
    text = render(done)
    if not a.limit:
        io.open(OUT_TXT, "w", encoding="utf-8").write(text)
        io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(done, ensure_ascii=False))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
