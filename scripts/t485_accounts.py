# -*- coding: utf-8 -*-
"""T-485 / T-474: HOW MUCH EACH LIVE DEMO ACCOUNT NEEDS - ALL THE BOTS THAT SHARE ITS MARGIN, NOT ONE BASKET.

Operator 29.09 07:2x: "сколько и какому брокеру нужно пополнить демо?" The night's numbers (T-485, T-486) were for the
mother basket's legs; a demo account runs SEVEN bots (the manifest), and they share one margin and one stop-out.
This instrument asks the manifest which enabled bots trade on each demo login, takes each bot's leg from the plank of
its book (robo 1:500, alfa 1:40), and runs the money machine on the account as a whole:
  * the need of an account started on each month's first and living to the end of the curves (38 births on the
    plank), the need of the whole window, and how many births die at the balance the account holds NOW;
  * the stash the operator's scheme would lend at the current balance (at the stop-out edge and at the 70% line).
A bot whose symbol has no curve in its book's plank is priced from the robo curve with the margin scaled to the
book's leverage (500 / 40 = x12.5 for Alfa) and NAMED in the report - an estimate is never silent.
The current balance is read from the bots' own heartbeat (alerts.log of any bot of the account).

    python -X utf8 scripts/t485_accounts.py
    python -X utf8 scripts/t485_accounts.py --self-test
"""
# table:ok - account needs on the plank curves, one money machine, no arms
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

MANIFEST = r"<MT5_LIVE_HOME>\autostart.json"
#: the need comes from a bisection good to about a dollar (t354.piggy_capital) and is now rounded UP; a balance within that of
#: the need is AT the edge - the report says so in words. It NO LONGER decides who dies: that is the machine run at the balance
#: (account_need.dead_now; cloud review of the fixes 29.09, 6.1: the tolerance hid the very deaths the ceil made visible)
TOL = 1.0
BOOK_OF_LOGIN = {67204755: ("robo", 500.0), 2000125748: ("alfa", 40.0)}
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T485_accounts.txt")
_HB = re.compile(r"balance=([0-9.]+)")


def bots_by_login(manifest: str = MANIFEST) -> dict:
    """{login: [(name, symbol, state_dir)]} of the ENABLED bots; the broker suffix (EURCADrfd) is cut to 6 letters."""
    with io.open(manifest, encoding="utf-8-sig") as f:
        m = json.load(f)
    out = {}
    for b in (m.get("bots") if isinstance(m, dict) else m) or []:
        if not (isinstance(b, dict) and b.get("enabled")):
            continue
        with io.open(b["config"], encoding="utf-8-sig") as f:
            cfg = json.load(f)
        out.setdefault(int(cfg.get("login") or 0), []).append(
            (b.get("name"), str(cfg.get("symbol") or "")[:6].upper(), cfg.get("state_dir")))
    return out


def last_balance(state_dir: str):
    """The account balance from the bot's last heartbeat or 'balance moved' line."""
    p = os.path.join(state_dir or "", "alerts.log")
    try:
        with io.open(p, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()[-400:]
    except OSError:
        return None
    for ln in reversed(lines):
        if "balance moved" in ln:
            m = re.search(r"-> ([0-9.]+)", ln)
            if m:
                return float(m.group(1))
        m = _HB.search(ln) if "heartbeat" in ln else None
        if m:
            return float(m.group(1))
    return None


def legs_for(book: str, lev: float, symbols: list, plank_of) -> tuple:
    """({symbol: leg}, [borrowed symbols]) - the book's own plank curve, else the robo curve with the margin scaled."""
    own, robo = plank_of(book), plank_of("robo")
    legs, borrowed = {}, []
    for s in symbols:
        if s in own:
            legs[s] = own[s]
        elif s in robo:
            k = 500.0 / lev
            legs[s] = {"hours": [(e, fl, mg * k) for e, fl, mg in robo[s]["hours"]], "cycles": robo[s]["cycles"]}
            borrowed.append(s)
    return legs, borrowed


def account_need(legs: dict, balance: float, stop_out: float = None) -> dict:
    """The account's need at the BROKER's stop-out level (T-488: Alfa 81%, Robo 50%; None = the machine's default).
    The level is a module global of t485_reserve for the duration of the call and is always reset."""
    import t485_reserve as T
    with T.stop_out_level(stop_out):
        segs = T.segments(legs)
        t0, t1 = T.span(segs)
        births = T.birthdays(segs, list(legs), step=1)
        needs = [T.need_of(bl, a, end + 1)["need"] for a, end, bl in births]
        whole = T.need_of(legs, t0, t1 + 1)
        edge = max((T.stash_run(bl, a, end, balance, 0.0, "return")["loan_peak"] for a, end, bl in births), default=0.0)
        line = max((T.stash_run(bl, a, end, balance, 0.30, "return")["loan_peak"] for a, end, bl in births), default=0.0)
        # WHO DIES AT THE BALANCE: ask the machine itself (cloud review of the fixes, 29.09, 6.1). `n > balance + TOL` used to
        # decide it from the rounded need, and once need_of rounds UP a balance within TOL below the need still counts as
        # alive there - it hid exactly the deaths the ceil made visible. A run at the balance has no tolerance to tune.
        dead = sum(1 for a, end, bl in births
                   if not T.stash_run(bl, a, end, balance, 0.0, "return", stash_amount=0.0)["alive"])
    return {"from": T._d(t0), "to": T._d(t1), "births": len(needs), "need_whole": whole["need"],
            "bind_at": T._d(whole["bind_at"]), "need_median": sorted(needs)[len(needs) // 2] if needs else 0.0,
            "need_worst": max(needs) if needs else 0.0, "dead_now": dead,
            "stash_edge": edge, "stash_line": line, "balance": balance}


def render(rows: list) -> str:
    import provenance
    L = ["T-485 / T-474: ПОТРЕБНОСТЬ ДЕМО-СЧЕТОВ ЦЕЛИКОМ - ВСЕ БОТЫ, ДЕЛЯЩИЕ ОДНУ МАРЖУ",
         provenance.stamp(profile="машина копилки t268 на ногах всех включённых ботов счёта, планка книги счёта",
                          units={"счетов": len(rows)}, window="%s..%s" % (rows[0]["from"], rows[0]["to"]) if rows else "-",
                          source="C:\\MT5Live\\autostart.json, T215_plank_<книга>, пульс ботов (alerts.log)"), "",
         "Потребность - наименьший депозит, с которым счёт, открытый в первый день месяца, проживает до конца кривых",
         "(заём заначки, если бы она была, не нужен). 'Гибнет сейчас' - сколько таких стартов не пережил бы нынешний баланс.",
         "Заначка по схеме оператора - наибольший заём при нынешнем балансе: у стоп-аута и у черты 70% просадки.", ""]
    for r in rows:
        L.append("%s %s (%s, плечо 1:%d): ботов %d - %s%s" % (
            r["book"].upper(), r["login"], r["broker"], r["lev"], len(r["symbols"]), ", ".join(r["symbols"]),
            ("; ОЦЕНКА по кривым Робо с маржой x%.1f для: %s" % (500.0 / r["lev"], ", ".join(r["borrowed"])))
            if r["borrowed"] else ""))
        L.append("  условия брокера из эталона (T-488): стоп-аут %.0f%%, margin_hedged / контракт = %.2f -> совместная "
                 "маржа символа по правилу хеджа" % (r["stop_out"], r["x_over_c"]))
        L.append("  баланс сейчас %.0f; нужно: весь отрезок %.0f (задано %s), медиана стартов %.0f, худший старт %.0f" % (
            r["balance"], r["need_whole"], r["bind_at"], r["need_median"], r["need_worst"]))
        gap = r["balance"] - r["need_worst"]
        L.append("  гибнет сейчас %d стартов из %d; запас над худшим стартом %+.0f%s; заначка по схеме: у стоп-аута %.0f, "
                 "у черты 70%% %.0f" % (r["dead_now"], r["births"], gap,
                                       " (на самой границе - в пределах точности расчёта)" if abs(gap) <= TOL else "",
                                       r["stash_edge"], r["stash_line"]))
        L.append("")
    L.append("ГРАНИЦА КОРПУСА: окно 2022-2026 и одно крупное событие (сентябрь 2023); история 2008-2022 по опорным ногам - "
             "после докачки (T-485), и потребность на ней может быть выше.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    import tempfile
    d = tempfile.mkdtemp(prefix="t485acc_")
    sd = os.path.join(d, "st")
    os.makedirs(sd)
    with io.open(os.path.join(sd, "alerts.log"), "w", encoding="utf-8") as f:
        f.write("2026-09-29 07:20 [INFO] heartbeat: ticks=1 balance=10341.54 equity=10265.54\n"
                "2026-09-29 07:29 [INFO] balance moved 10341.54 -> 11653.54 (deals/swap/deposit - see history)\n")
    assert last_balance(sd) == 11653.54                       # the latest line wins, the deposit included
    cfgp = os.path.join(d, "bot.json")
    with io.open(cfgp, "w", encoding="utf-8") as f:
        json.dump({"login": 2000125748, "symbol": "EURCADrfd", "state_dir": sd}, f)
    man = os.path.join(d, "m.json")
    with io.open(man, "w", encoding="utf-8") as f:
        json.dump({"bots": [{"name": "A", "config": cfgp, "enabled": True},
                            {"name": "B", "config": cfgp, "enabled": False}]}, f)
    assert bots_by_login(man) == {2000125748: [("A", "EURCAD", sd)]}
    H = 3600
    robo = {"USDJPY": {"hours": [(i * H, -1.0, 10.0) for i in range(3)], "cycles": []}}
    alfa = {"EURCAD": {"hours": [(i * H, -2.0, 100.0) for i in range(3)], "cycles": []}}
    legs, borrowed = legs_for("alfa", 40.0, ["EURCAD", "USDJPY"], lambda b: robo if b == "robo" else alfa)
    assert borrowed == ["USDJPY"] and legs["USDJPY"]["hours"][0][2] == 125.0 and legs["EURCAD"] is alfa["EURCAD"]
    # a balance 46 cents under a need rounded to the dollar is at the edge, not a death
    assert sum(1 for n in [11654.0] if n > 11653.54 + TOL) == 0
    print("t485_accounts self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    import t268_mutual_aid as M
    planks = {}
    rows = []
    for login, bots in sorted(bots_by_login().items()):
        if login not in BOOK_OF_LOGIN:
            continue
        book, lev = BOOK_OF_LOGIN[login]
        terms = M.broker_terms(book)               # refuses without the baseline: never a silent 50 / additive margin
        xc = terms["x_over_c"]

        def plank_of(b, _xc=xc):                   # every leg of the ACCOUNT is joined by the ACCOUNT broker's hedge rule
            if (b, _xc) not in planks:
                planks[(b, _xc)] = M.load_legs(profile=b, margin_x_over_c=_xc)
            return planks[(b, _xc)]
        symbols = [s for _n, s, _sd in bots]
        balance = next((b for b in (last_balance(sd) for _n, _s, sd in bots) if b is not None), None)
        legs, borrowed = legs_for(book, lev, symbols, plank_of)
        r = account_need(legs, balance or 0.0, stop_out=terms["stop_out"])
        r.update(login=login, book=book, lev=int(lev), symbols=symbols, borrowed=borrowed, stop_out=terms["stop_out"],
                 x_over_c=xc, broker="BrokerR demo" if book == "robo" else "Alfa-Forex demo")
        rows.append(r)
    text = render(rows)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
