# -*- coding: utf-8 -*-
"""T-580: after how many days of holding the swap ALONE eats the take-profit of one level - the 'blinds' question of the operator (relayed by assistant, 09.10).

For every live pair of a broker and each side (buy, sell) it prints the swap rate (points per lot per day, from the cached specification tick_cache/<SYM>/spec.json, swap_mode 1 = points),
the same in pips (a pip is 10 points on 3- and 5-digit symbols, one point otherwise: the rule the engine inputs use), the take-profit of that side in pips (settings_buy / settings_sell
`take_proffit` of the live family JSON) and the calendar days after which the swap alone has eaten that take-profit.  A side whose rate is not negative RECEIVES (no days).  The calendar day is
the unit because the triple swap of the rollover day makes seven nights of charge in seven days.

READ-ONLY: it reads the specification cache and the live family JSONs, nothing else, and writes only its report.  ARITHMETIC ONLY: the take-profit is the nominal first-level distance; what
that means for a deeper level of a cycle is stated in the report, not assumed.

    python -X utf8 scripts/swap_hold_days.py [--broker robo] [--write]     (prints; --write writes docs/reports/T580_swap_hold_days.txt)
    python -X utf8 scripts/swap_hold_days.py --broker alfa --live          (rates read from the RUNNING demo terminals of the broker: read-only, by path, no login, no order)
    python -X utf8 scripts/swap_hold_days.py --self-test
"""
import argparse
import datetime as dt
import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
FAMILY_DIR = r"<MT5_LIVE_HOME>"
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T580_swap_hold_days.txt")
STALE_DAYS = 30                 # a specification older than this is called stale in the report
# the table of the answer to assistant (10.10 night): days to eat the take-profit, rounded to a day
STAN_ANSWER = {("AUDCAD", "sell"): 4, ("USDJPY", "sell"): 4, ("EURCAD", "sell"): 11, ("EURCAD", "buy"): 40, ("GBPCAD", "sell"): 12, ("NZDUSD", "buy"): 50, ("NZDCHF", "sell"): 67}
SIDES = (("buy", "swap_long", "settings_buy"), ("sell", "swap_short", "settings_sell"))
SIDE_WORD = {"buy": "покупка", "sell": "продажа"}
DEBT = ("ДОЛГ T-580: ставки свопа взяты из кэша спецификации (снимок выше), живым терминалом они не перемерены; перед решением по таблице перемерить "
        "(scripts/mt5_account_probe.py или symbol_info), у Alfa-Forex ставок в кэше нет вовсе.")
NOTES = {"no_family": "нет живого набора", "no_spec": "нет спецификации", "other_broker": "кэш ставок другого брокера", "mode": "своп не в пунктах: не считается", "no_tp": "в наборе нет тейка",
         "no_live": "терминал не прочитан"}


def pip_points(digits: int) -> int:
    """How many points make one pip: 10 on 3- and 5-digit symbols, one on the others."""
    return 10 if int(digits) in (3, 5) else 1


def swap_pips(points: float, digits: int) -> float:
    """A swap rate in points per lot per day -> pips per lot per day."""
    return float(points) / pip_points(digits)


def days_to_eat(tp_pips: float, swap_pips_per_day: float):
    """Calendar days after which the swap alone has eaten `tp_pips`; None where the side does not pay (a rate of zero or above)."""
    if swap_pips_per_day >= 0:
        return None
    return float(tp_pips) / -float(swap_pips_per_day)


def load_json(path: str):
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def live_pairs(broker: str, family_dir: str = FAMILY_DIR) -> list:
    """The symbols that have a live family JSON of this broker (live_family_<broker>_<sym>.json), upper case, sorted."""
    pre = "live_family_%s_" % broker.lower()
    return sorted(os.path.basename(p)[len(pre):-len(".json")].upper() for p in glob.glob(os.path.join(family_dir, pre + "*.json")))


def live_rates(broker: str, family_dir: str = FAMILY_DIR, mt5=None, running=None, now: "dt.datetime | None" = None) -> dict:
    """The swap terms of the broker's live pairs as the terminals report them now: {PAIR: {'symbol', 'swap_long', 'swap_short', 'swap_mode', 'digits', 'read_at'} or {'error': text}}.
    Read-only, the way scripts/mt5_account_probe.py attaches: by path, no login, no order, ONLY a terminal that is already running (a probe never starts one) and only an account of
    mt5_account_probe.DEMO_LOGINS that is the account named in the family file; every pair that cannot be read says why.  `mt5` and `running` stand in for the module in the self-test."""
    import mt5_account_probe as P
    if mt5 is None:
        import MetaTrader5 as mt5                                   # noqa: N813
    running = running or P.terminal_running
    stamp = (now or dt.datetime.now()).strftime("%Y-%m-%d %H:%M")
    out, groups = {}, {}
    for pair in live_pairs(broker, family_dir):
        fam = load_json(os.path.join(family_dir, "live_family_%s_%s.json" % (broker.lower(), pair.lower()))) or {}
        if not fam.get("terminal_path"):
            out[pair] = {"error": "в живом наборе нет terminal_path"}
            continue
        groups.setdefault(fam["terminal_path"], []).append((pair, str(fam.get("symbol") or pair), fam.get("login")))
    for path, items in sorted(groups.items()):
        def fail(text, items=items):
            for pair, _, _ in items:
                out[pair] = {"error": text}
        if not running(path):
            fail("терминал не запущен - зонд его не поднимает")
            continue
        if not mt5.initialize(path=path, timeout=15000):
            fail("initialize: %s" % (mt5.last_error(),))
            continue
        try:
            acc = mt5.account_info()
            if acc is None or int(acc.login) not in P.DEMO_LOGINS:
                fail("счёт терминала не из списка демо-счетов зонда: не читается")
                continue
            for pair, sym, login in items:
                if login is not None and int(login) != int(acc.login):
                    out[pair] = {"error": "терминал держит счёт %s, набор ждёт %s" % (acc.login, login)}
                    continue
                si = mt5.symbol_info(sym)
                if si is None:
                    out[pair] = {"error": "символ %s терминалу неизвестен" % sym}
                else:
                    out[pair] = {"symbol": sym, "swap_long": float(si.swap_long), "swap_short": float(si.swap_short), "swap_mode": int(si.swap_mode), "digits": int(si.digits), "read_at": stamp}
        except Exception as e:                                       # noqa: BLE001
            fail("%s: %s" % (type(e).__name__, e))
        finally:
            mt5.shutdown()
    return out


def pair_rows(sym: str, broker: str, root: str = ROOT, family_dir: str = FAMILY_DIR, live: "dict | None" = None) -> list:
    """Two rows (buy, sell) of one pair.  `status`: ok / no_spec / no_family / other_broker (the cached rates belong to another broker) / mode (swap_mode is not points) / no_tp (no take-profit
    in the set: the rate is still known) / no_live (`live`, the result of `live_rates`, is given and the terminal could not be read for this pair: the reason is in `note`).  With `live` the
    rates are the terminal's own, not the cache's."""
    lv = None if live is None else live.get(sym.upper())
    if live is None:
        spec = load_json(os.path.join(root, "tick_cache", sym.upper(), "spec.json"))
    else:
        spec = None if lv is None or "error" in lv else {"broker": broker, "swap_mode": lv["swap_mode"], "digits": lv["digits"], "swap_long": lv["swap_long"], "swap_short": lv["swap_short"],
                                                         "fetched_at": lv["read_at"]}
    fam = load_json(os.path.join(family_dir, "live_family_%s_%s.json" % (broker.lower(), sym.lower())))
    rows = []
    for side, swap_key, set_key in SIDES:
        row = {"pair": sym.upper(), "side": side, "status": "ok", "swap_pts": None, "swap_pips": None, "tp_pips": None, "step_pips": None, "days": None, "spec_date": None, "note": None}
        if fam is None:
            row["status"] = "no_family"
        elif spec is None:
            row["status"] = "no_spec" if live is None else "no_live"
            row["note"] = None if live is None else ("не читался" if lv is None else lv["error"])
        else:
            row["spec_date"] = str(spec.get("fetched_at") or "")[:10] or None
            if broker.lower() not in str(spec.get("broker") or "").lower():
                row["status"] = "other_broker"
            elif spec.get("swap_mode") != 1:
                row["status"] = "mode"
            elif spec.get("digits") is None or spec.get(swap_key) is None:
                row["status"] = "no_spec"
            else:
                row["swap_pts"] = float(spec[swap_key])
                row["swap_pips"] = swap_pips(row["swap_pts"], spec["digits"])
                st = fam.get(set_key) or {}
                tp, step = st.get("take_proffit"), st.get("grid_step")
                row["step_pips"] = None if step is None else float(step)
                if tp is None:
                    row["status"] = "no_tp"
                else:
                    row["tp_pips"] = float(tp)
                    row["days"] = days_to_eat(row["tp_pips"], row["swap_pips"])
        rows.append(row)
    return rows


def all_rows(broker: str, root: str = ROOT, family_dir: str = FAMILY_DIR, live: "dict | None" = None) -> list:
    rows = []
    for sym in live_pairs(broker, family_dir):
        rows.extend(pair_rows(sym, broker, root, family_dir, live))
    return rows


def compare_with_cache(rows: list, cache_rows: list) -> tuple:
    """The terminal's rates against the cache's: (how many rates were compared, [(pair, side, cache points, terminal points)] of the ones that differ); a rate known on one side only is not compared."""
    cache = {(r["pair"], r["side"]): r["swap_pts"] for r in cache_rows if r["swap_pts"] is not None}
    n, diff = 0, []
    for r in rows:
        c = cache.get((r["pair"], r["side"]))
        if r["swap_pts"] is None or c is None:
            continue
        n += 1
        if abs(r["swap_pts"] - c) > 1e-9:
            diff.append((r["pair"], r["side"], c, r["swap_pts"]))
    return n, diff


def compare_with_answer(rows: list) -> tuple:
    """The rows against the table of the answer to assistant: (matched, [(pair, side, answer, days or None)] of the differing ones); a pair of the answer missing from the rows counts as differing."""
    got = {(r["pair"], r["side"]): r for r in rows}
    wrong = []
    for key, want in sorted(STAN_ANSWER.items()):
        r = got.get(key)
        d = None if r is None else r["days"]
        if d is None or int(round(d)) != want:
            wrong.append((key[0], key[1], want, d))
    return len(STAN_ANSWER) - len(wrong), wrong


def fastest(rows: list):
    """The row with the fewest days to eat the take-profit, None when no side pays."""
    pays = [r for r in rows if r["days"] is not None]
    return min(pays, key=lambda r: r["days"]) if pays else None


def pays_both(rows: list) -> tuple:
    """(pairs whose two rates are both known and sum below zero - holding a lot each way costs money -, pairs with both rates known)."""
    rates = {}
    for r in rows:
        if r["swap_pts"] is not None:
            rates.setdefault(r["pair"], []).append(r["swap_pts"])
    known = sorted(p for p, v in rates.items() if len(v) == 2)
    return [p for p in known if sum(rates[p]) < 0], known


def snapshot_span(rows: list, now: dt.datetime):
    """(oldest snapshot date, newest snapshot date, age of the oldest in days), None when no row has a snapshot date."""
    dates = sorted({r["spec_date"] for r in rows if r["spec_date"]})
    if not dates:
        return None
    return dates[0], dates[-1], (now.date() - dt.date.fromisoformat(dates[0])).days


def render(rows: list, broker: str, now: dt.datetime, live: bool = False, cache_diff: "tuple | None" = None) -> str:
    """The report.  `live`: the rates are the terminals' (then no snapshot age and no standing debt of the cache, but a line for every pair the terminal could not give); `cache_diff` is the
    result of `compare_with_cache` (None where there is no cache to compare with)."""
    from provenance import stamp
    span = snapshot_span(rows, now)
    units = {"пар": len({r["pair"] for r in rows}), "брокер": broker}
    if live:
        prov = stamp(profile="swap по ЖИВОМУ терминалу брокера, тейк первого колена живого набора, календарные сутки", units=units, window="чтение терминала %s" % now.strftime("%d.%m.%Y %H:%M"),
                     source="терминалы брокера (symbol_info, только чтение) и C:/MT5Live/live_family_%s_<sym>.json" % broker.lower())
    else:
        prov = stamp(profile="swap по кэшу спецификации, тейк первого колена живого набора, календарные сутки", units=units,
                     window="снимок спецификации %s" % ("не найден" if span is None else "%s .. %s" % (span[0], span[1])),
                     source="tick_cache/<SYM>/spec.json и C:/MT5Live/live_family_%s_<sym>.json" % broker.lower())
    L = ["T-580: СУТКИ ПЕРЕСИЖИВАНИЯ - через сколько суток своп один съедает тейк первого колена (живые наборы брокера %s)" % broker, prov,
         "сформирован %s скриптом scripts/swap_hold_days.py --broker %s%s (%s)" % (now.strftime("%d.%m.%Y %H:%M"), broker.lower(), " --live" if live else "",
                                                                                  "только чтение уже запущенных терминалов и живых JSON" if live else "только чтение кэша спецификаций и живых JSON"), "",
         "пара    сторона  своп пт/лот/сутки  своп пипс/сутки  тейк пипс  шаг пипс  суток до съедания тейка"]
    for r in rows:
        if r["status"] != "ok":
            L.append("%-7s %-7s  %s" % (r["pair"], SIDE_WORD[r["side"]], NOTES[r["status"]] + ("" if not r.get("note") else ": " + r["note"])))
            continue
        L.append("%-7s %-7s  %17.1f  %15.2f  %9.1f  %8s  %s" % (r["pair"], SIDE_WORD[r["side"]], r["swap_pts"], r["swap_pips"], r["tp_pips"],
                                                             "-" if r["step_pips"] is None else "%.0f" % r["step_pips"],
                                                             "получает (ставка не отрицательна)" if r["days"] is None else "%.1f" % r["days"]))
    L.append("")
    worst = fastest(rows)
    if worst is not None:
        L.append("Быстрее всех тейк съедается у %s (%s): %.1f сут." % (worst["pair"], SIDE_WORD[worst["side"]], worst["days"]))
    neg, known = pays_both(rows)
    L.append("Пар, где две стороны вместе платят (сумма ставок покупки и продажи отрицательна: лот в каждую сторону держать дорого): %d из %d%s." % (
        len(neg), len(known), "" if not neg else " (" + ", ".join(neg) + ")"))
    if broker.lower() == "robo":
        matched, wrong = compare_with_answer(rows)
        L.append("Сверка с таблицей из ответа ассистенту (09.10, округление до суток): %d из %d совпали%s." % (
            matched, len(STAN_ANSWER), "" if not wrong else "; не совпали: " + ", ".join("%s %s (в ответе %d, здесь %s)" % (p, s, w, "-" if d is None else "%.1f" % d) for p, s, w, d in wrong)))
    if live:
        if cache_diff is None:
            L.append("Кэша ставок этого брокера нет: сравнивать терминал не с чем.")
        else:
            L.append("Ставки терминала против кэша спецификаций июля: сравнено %d, изменились %d%s." % (
                cache_diff[0], len(cache_diff[1]), "" if not cache_diff[1] else " (было -> стало, пунктов: " + ", ".join("%s %s %.1f -> %.1f" % (p, s, a, b) for p, s, a, b in cache_diff[1]) + ")"))
    elif span is not None:
        L.append("Снимок спецификации: от %s до %s; самому старому %d сут%s." % (span[0], span[1], span[2], "" if span[2] <= STALE_DAYS else " - СТАРЕЕ %d СУТ, ставки могли смениться" % STALE_DAYS))
    L.append("")
    if live:
        unread = sorted({(r["pair"], r["note"]) for r in rows if r["status"] == "no_live"})
        L.append("ДОЛГ T-580: терминалом не прочитаны: %s." % "; ".join("%s (%s)" % u for u in unread) if unread else
                 "Ставки прочитаны живыми терминалами %s: пункт 5 T-580 для этого брокера выполнен." % now.strftime("%d.%m.%Y %H:%M"))
    else:
        L.append(DEBT)
    L.append("ГРАНИЦА КОРПУСА. Сутки = тейк / (ставка в пипсах), тейк - расстояние ПЕРВЫХ колен. Он отсчитывается от безубытка всего цикла (python_bridge/engine/take_profit.py:146-172, читал core-digger 11.10), "
             "а начиная с колена take_proffit_level1 меняется на take_proffit_level1_corr пипса за колено (python_bridge/engine/tiers.py:51-70; у восьми живых наборов Робо поправка от -2 до +2 пипса за колено, замер 11.10), поэтому для глубокого цикла "
             "число - ориентир, а не срок; лоты, открытые позже, копят меньше суток.")
    return "\n".join(L).rstrip("\n") + "\n"


def report_path(broker: str) -> str:
    """Where --write puts the report: Robo's is docs/reports/T580_swap_hold_days.txt, another broker's carries its name."""
    return OUT_TXT if broker.lower() == "robo" else OUT_TXT[:-len(".txt")] + "_%s.txt" % broker.lower()


def run(broker: str, write: bool, root: str = ROOT, family_dir: str = FAMILY_DIR, now: "dt.datetime | None" = None, out: "str | None" = None, live: bool = False, mt5=None, running=None) -> str:
    now = now or dt.datetime.now()
    cache_diff = None
    if live:
        rows = all_rows(broker, root, family_dir, live_rates(broker, family_dir, mt5, running, now))
        if broker.lower() == "robo":
            cache_diff = compare_with_cache(rows, all_rows(broker, root, family_dir))
    else:
        rows = all_rows(broker, root, family_dir)
    text = render(rows, broker, now, live, cache_diff)
    if write:
        with io.open(out or report_path(broker), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return text


def self_test() -> int:
    import tempfile
    bad: list = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    check(pip_points(5) == 10 and pip_points(3) == 10 and pip_points(4) == 1 and pip_points(2) == 1, "pip_points: 3- and 5-digit symbols have a ten-point pip, the others a one-point pip")
    check(abs(swap_pips(-6.2, 5) + 0.62) < 1e-12 and abs(swap_pips(-22.3, 3) + 2.23) < 1e-12 and swap_pips(-3.0, 4) == -3.0, "swap_pips: points per lot-day -> pips (EURCAD buy -6.2 -> -0.62; a 3-digit symbol -22.3 -> -2.23; 4 digits stay)")
    check(abs(days_to_eat(25, -0.62) - 25 / 0.62) < 1e-12 and abs(days_to_eat(5, -0.45) - 5 / 0.45) < 1e-12 and days_to_eat(25, 0.0) is None and days_to_eat(25, 0.3) is None,
          "days_to_eat: take-profit over the daily charge; a rate of zero or above receives (None)")
    check(int(round(days_to_eat(25, swap_pips(-6.2, 5)))) == 40 and int(round(days_to_eat(5, swap_pips(-4.5, 5)))) == 11, "days_to_eat: EURCAD buy 40 days and sell 11 days, the numbers of the answer to assistant")
    with tempfile.TemporaryDirectory() as td:
        fam_dir = os.path.join(td, "fam")
        os.makedirs(fam_dir)

        def put(path, obj):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with io.open(path, "w", encoding="utf-8") as f:
                json.dump(obj, f)

        def spec(sym, **kw):
            put(os.path.join(td, "tick_cache", sym, "spec.json"), dict({"broker": "BrokerR Ltd", "swap_mode": 1, "digits": 5, "fetched_at": "2026-07-14T10:00:00+00:00"}, **kw))

        def fam(broker, sym, buy, sell):
            put(os.path.join(fam_dir, "live_family_%s_%s.json" % (broker, sym)), {"settings_buy": buy, "settings_sell": sell})
        spec("AAAUSD", swap_long=-6.2, swap_short=1.5, fetched_at="2026-07-10T23:43:48+00:00")
        spec("BBBJPY", digits=3, swap_long=7.0, swap_short=-22.3)
        spec("CCCCHF", swap_mode=2, swap_long=-1.0, swap_short=-1.0)
        spec("DDDCAD", broker="Alfa-Forex", swap_long=-1.0, swap_short=-1.0)
        spec("EEEAUD", swap_long=-2.0, swap_short=-2.0)
        spec("GGGCHF", digits=4, swap_long=-3.0, swap_short=-1.0)
        spec("HHHUSD", swap_long=5.0, swap_short=-2.0)
        put(os.path.join(td, "tick_cache", "IIINZD", "spec.json"), {"broker": "BrokerR Ltd", "swap_mode": 1, "swap_long": -1.0, "swap_short": -1.0, "fetched_at": "2026-07-14T10:00:00+00:00"})
        spec("JJJGBP", swap_short=-4.0)
        fam("robo", "aaausd", {"take_proffit": 25, "grid_step": 4}, {"take_proffit": 5, "grid_step": 30})
        fam("robo", "bbbjpy", {"take_proffit": 10, "grid_step": 6}, {"take_proffit": 8, "grid_step": 9})
        fam("robo", "cccchf", {"take_proffit": 10}, {"take_proffit": 10})
        fam("robo", "dddcad", {"take_proffit": 10}, {"take_proffit": 10})
        fam("robo", "eeeaud", {"take_proffit": 10}, {})
        fam("robo", "fffeur", {"take_proffit": 1}, {"take_proffit": 1})
        fam("robo", "gggchf", {"take_proffit": 12}, {"take_proffit": 5})
        fam("robo", "hhhusd", {"take_proffit": 10}, {"take_proffit": 10})
        fam("robo", "iiinzd", {"take_proffit": 10}, {"take_proffit": 10})
        fam("robo", "jjjgbp", {"take_proffit": 10}, {"take_proffit": 4})
        fam("alfa", "aaausd", {"take_proffit": 1}, {"take_proffit": 1})
        all_robo = ["AAAUSD", "BBBJPY", "CCCCHF", "DDDCAD", "EEEAUD", "FFFEUR", "GGGCHF", "HHHUSD", "IIINZD", "JJJGBP"]
        check(live_pairs("robo", fam_dir) == all_robo and live_pairs("ROBO", fam_dir) == live_pairs("robo", fam_dir)
              and live_pairs("alfa", fam_dir) == ["AAAUSD"] and live_pairs("zzz", fam_dir) == [], "live_pairs: the symbols of one broker's family files, upper case and sorted; another broker's files are not mixed in")
        orig_glob = glob.glob
        glob.glob = lambda pat: list(reversed(orig_glob(pat)))
        try:
            backwards = live_pairs("robo", fam_dir)
        finally:
            glob.glob = orig_glob
        check(backwards == all_robo, "live_pairs: sorted whatever order the directory listing comes in")
        ra, rb = pair_rows("aaausd", "robo", td, fam_dir), pair_rows("BBBJPY", "robo", td, fam_dir)
        check(len(ra) == 2 and ra[0]["side"] == "buy" and ra[1]["side"] == "sell" and ra[0]["status"] == "ok" and ra[0]["pair"] == "AAAUSD" and abs(ra[0]["swap_pips"] + 0.62) < 1e-12
              and abs(ra[0]["days"] - 25 / 0.62) < 1e-9 and ra[0]["tp_pips"] == 25.0 and ra[0]["step_pips"] == 4.0 and ra[0]["swap_pts"] == -6.2 and ra[0]["spec_date"] == "2026-07-10",
              "pair_rows: the buy side reads swap_long, settings_buy and the specification date")
        check(ra[1]["days"] is None and ra[1]["status"] == "ok" and ra[1]["swap_pts"] == 1.5 and ra[1]["tp_pips"] == 5.0 and ra[1]["step_pips"] == 30.0,
              "pair_rows: the sell side reads swap_short and settings_sell; a positive rate receives (no days) and stays 'ok'")
        check(abs(rb[1]["swap_pips"] + 2.23) < 1e-12 and abs(rb[1]["days"] - 8 / 2.23) < 1e-9 and rb[0]["days"] is None and rb[1]["tp_pips"] == 8.0 and rb[0]["tp_pips"] == 10.0,
              "pair_rows: a 3-digit symbol turns 22.3 points into 2.23 pips")
        rc, rd, rn, re_, rf = (pair_rows(s, "robo", td, fam_dir) for s in ("CCCCHF", "DDDCAD", "NOPAIR", "EEEAUD", "FFFEUR"))
        check(rc[0]["status"] == "mode" and rc[0]["days"] is None and rd[0]["status"] == "other_broker" and rd[0]["days"] is None and rn[0]["status"] == "no_family" and rf[0]["status"] == "no_spec",
              "pair_rows: a swap mode that is not points, a cache of another broker, a pair without a family file and one without a specification are NAMED, not computed")
        check(re_[0]["status"] == "ok" and abs(re_[0]["days"] - 10 / 0.2) < 1e-9 and re_[1]["status"] == "no_tp" and re_[1]["days"] is None and re_[1]["swap_pts"] == -2.0,
              "pair_rows: a missing take-profit is named 'no_tp' (the rate stays known), the other side still counts")
        check(pair_rows("AAAUSD", "alfa", td, fam_dir)[0]["status"] == "other_broker", "pair_rows: Robo's cached rates are never applied to the Alfa family")
        rg, ri, rj = (pair_rows(s, "robo", td, fam_dir) for s in ("GGGCHF", "IIINZD", "JJJGBP"))
        check(abs(rg[0]["swap_pips"] + 3.0) < 1e-12 and abs(rg[0]["days"] - 4.0) < 1e-9 and abs(rg[1]["swap_pips"] + 1.0) < 1e-12 and abs(rg[1]["days"] - 5.0) < 1e-9,
              "pair_rows: a 4-digit symbol keeps points as pips (-3.0 points, take-profit 12: 4 days)")
        check(ri[0]["status"] == "no_spec" and ri[1]["status"] == "no_spec" and ri[0]["swap_pts"] is None and rj[0]["status"] == "no_spec" and rj[0]["swap_pts"] is None
              and rj[1]["status"] == "ok" and abs(rj[1]["days"] - 10.0) < 1e-9, "pair_rows: a specification without digits, or without the rate of that side, is 'no_spec' for the side concerned only")
        rows = all_rows("robo", td, fam_dir)
        check(len(rows) == 20 and [r["pair"] for r in rows[:4]] == ["AAAUSD", "AAAUSD", "BBBJPY", "BBBJPY"], "all_rows: two rows per live pair, in the order of the pairs")
        f = fastest(rows)
        check(f["pair"] == "BBBJPY" and f["side"] == "sell" and fastest([r for r in rows if r["status"] != "ok"]) is None and fastest([]) is None, "fastest: the side with the fewest days; None when none pays")
        neg, known = pays_both(rows)
        check(neg == ["AAAUSD", "BBBJPY", "EEEAUD", "GGGCHF"] and known == ["AAAUSD", "BBBJPY", "EEEAUD", "GGGCHF", "HHHUSD"]
              and pays_both([{"pair": "P", "swap_pts": 3.0}, {"pair": "P", "swap_pts": -2.0}, {"pair": "Q", "swap_pts": -1.0}, {"pair": "Z", "swap_pts": 1.0}, {"pair": "Z", "swap_pts": -1.0}]) == ([], ["P", "Z"]),
              "pays_both: a pair counts when both rates are known and their sum is below zero; a pair with one rate known is not counted at all")
        span = snapshot_span(rows, dt.datetime(2026, 10, 11, 12, 0))
        check(span == ("2026-07-10", "2026-07-14", 93) and snapshot_span([{"spec_date": None}], dt.datetime(2026, 10, 11)) is None, "snapshot_span: the oldest and newest snapshot and the age of the oldest in days")
        mock = [{"pair": p, "side": s, "days": want + (0.4 if i % 2 == 0 else -0.4)} for i, ((p, s), want) in enumerate(STAN_ANSWER.items())]
        m_ok, w_ok = compare_with_answer(mock)
        mock[0] = dict(mock[0], days=mock[0]["days"] + 1.0)
        mock[1] = dict(mock[1], days=None)
        m_bad, w_bad = compare_with_answer(mock[:-1])
        check(m_ok == 7 and w_ok == [] and m_bad == 4 and len(w_bad) == 3 and {(w[0], w[1]) for w in w_bad} == {("AUDCAD", "sell"), ("USDJPY", "sell"), ("NZDCHF", "sell")}
              and [w[2] for w in w_bad if w[0] == "AUDCAD"] == [4] and [round(w[3], 6) for w in w_bad if w[0] == "AUDCAD"] == [5.4],
              "compare_with_answer: rounding to a day matches; a changed number, a side that receives and a missing row each count as differing, with the answer's number")
        now = dt.datetime(2026, 10, 11, 12, 0)
        txt = run("robo", False, td, fam_dir, now)
        check(re.search(r"\nAAAUSD\s+покупка\s+-6\.2\s+-0\.62\s+25\.0\s+4\s+40\.3\n", txt) and re.search(r"\nAAAUSD\s+продажа\s+1\.5\s+0\.15\s+5\.0\s+30\s+получает \(ставка не отрицательна\)\n", txt)
              and re.search(r"\nBBBJPY\s+продажа\s+-22\.3\s+-2\.23\s+8\.0\s+9\s+3\.6\n", txt) and re.search(r"\nCCCCHF\s+покупка\s+своп не в пунктах: не считается\n", txt)
              and re.search(r"\nDDDCAD\s+продажа\s+кэш ставок другого брокера\n", txt) and re.search(r"\nEEEAUD\s+продажа\s+в наборе нет тейка\n", txt) and re.search(r"\nFFFEUR\s+покупка\s+нет спецификации\n", txt)
              and "нет живого набора" not in txt and re.search(r"\nEEEAUD\s+покупка\s+-2\.0\s+-0\.20\s+10\.0\s+-\s+50\.0\n", txt),
              "render: one exact line per row - days or 'receives', a '-' for a step that is not set - and every row that was not computed is named")
        check("Быстрее всех тейк съедается у BBBJPY (продажа): 3.6 сут." in txt and "Снимок спецификации: от 2026-07-10 до 2026-07-14; самому старому 93 сут - СТАРЕЕ 30 СУТ" in txt
              and "Снимок спецификации: от 2026-07-10 до 2026-07-14; самому старому 93 сут." not in txt, "render: the fastest side and the age of the oldest specification snapshot are printed, a stale snapshot is called stale")
        check("лот в каждую сторону держать дорого): 4 из 5 (AAAUSD, BBBJPY, EEEAUD, GGGCHF)." in txt, "render: the count of pairs that pay on both sides (of those whose two rates are known)")
        check("Сверка с таблицей из ответа ассистенту (09.10, округление до суток): 0 из 7 совпали; не совпали: " in txt and "AUDCAD sell (в ответе 4, здесь -)" in txt and "ДОЛГ T-580" in txt and "ГРАНИЦА КОРПУСА" in txt,
              "render: the comparison with the answer, the typed debt and the corpus limit are in the report")
        fresh = run("robo", False, td, fam_dir, dt.datetime(2026, 7, 20, 12, 0))
        from provenance import MARK
        check("самому старому 10 сут." in fresh and "СТАРЕЕ" not in fresh and fresh.split("\n")[1].startswith(MARK), "render: a snapshot of 10 days is not stale; the provenance line stands second")
        edge = run("robo", False, td, fam_dir, dt.datetime(2026, 8, 9, 12, 0))
        edge2 = run("robo", False, td, fam_dir, dt.datetime(2026, 8, 10, 12, 0))
        check("самому старому 30 сут." in edge and "СТАРЕЕ" not in edge and "самому старому 31 сут - СТАРЕЕ 30 СУТ" in edge2, "render: 30 days is still fresh, 31 is stale")
        out_f = os.path.join(td, "report", "out.txt")
        os.makedirs(os.path.dirname(out_f))
        check(run("robo", False, td, fam_dir, now, out_f) == txt and not os.path.exists(out_f), "run without --write writes nothing")
        written = run("robo", True, td, fam_dir, now, out_f)
        with io.open(out_f, encoding="utf-8", newline="") as fh:
            body = fh.read()
        check(written == txt and body == txt and "\r" not in body, "run with --write writes exactly the text it returns, with unix line ends")
        empty = run("nobroker", False, td, fam_dir, now)
        empty_dir = os.path.join(td, "emptyfam")
        os.makedirs(empty_dir)
        empty_robo = run("robo", False, td, empty_dir, now)
        check("пар 0" in empty and "Быстрее всех" not in empty and "Снимок спецификации:" not in empty and "Сверка с таблицей" not in empty and ": 0 из 0." in empty
              and "0 из 7 совпали; не совпали: AUDCAD sell (в ответе 4, здесь -)" in empty_robo and "Быстрее всех" not in empty_robo,
              "render: no live pairs - an empty table, no invented lines; the answer to assistant is compared for Robo only")
        # ---- the rates read from the terminals (a fake MetaTrader5 module)
        from mt5_account_probe import DEMO_LOGINS
        d1, d2 = sorted(DEMO_LOGINS)

        class Info:
            def __init__(self, **kw):
                self.__dict__.update(kw)

        class FakeMT5:
            def __init__(self, terminals, fail_init=(), boom=()):
                self.terminals, self.fail_init, self.boom, self.calls, self.cur = terminals, set(fail_init), set(boom), [], None

            def initialize(self, path=None, timeout=None):
                self.calls.append(("initialize", path, timeout))
                self.cur = path
                return path not in self.fail_init

            def last_error(self):
                return (-1, "fake failure")

            def account_info(self):
                return Info(login=self.terminals[self.cur][0])

            def symbol_info(self, sym):
                if self.cur in self.boom:
                    raise RuntimeError("boom")
                d = self.terminals[self.cur][1].get(sym)
                return None if d is None else Info(**d)

            def shutdown(self):
                self.calls.append(("shutdown", self.cur))
        fam2 = os.path.join(td, "fam2")
        os.makedirs(fam2)

        def fam2put(sym, terminal, symbol, login, buy_tp=10, sell_tp=10, broker="robo"):
            body = {"settings_buy": {"take_proffit": buy_tp, "grid_step": 4}, "settings_sell": {"take_proffit": sell_tp, "grid_step": 30}}
            if terminal is not None:
                body["terminal_path"] = terminal
            if symbol is not None:
                body["symbol"] = symbol
            if login is not None:
                body["login"] = login
            put(os.path.join(fam2, "live_family_%s_%s.json" % (broker, sym.lower())), body)
        fam2put("LL1USD", "T1", "LL1USD", d1, 25, 5)
        fam2put("LL2JPY", "T1", "LL2JPYm", d1, 10, 8)
        fam2put("LL0DEF", "T1", None, None)
        fam2put("LL3CHF", "T2", "LL3CHF", d1)
        fam2put("LL4CAD", "T3", "LL4CAD", d1)
        fam2put("LL5AUD", "T4", "LL5AUD", 111)
        fam2put("LL6NZD", "T1", "LL6NZD", d2)
        fam2put("LL7GBP", "T5", "LL7GBP", d1)
        fam2put("LL8EUR", "T1", "NOSUCH", d1)
        fam2put("LL9XXX", None, "LL9XXX", d1)
        for extra, term in (("LL3BUD", "T2"), ("LL4BUD", "T3"), ("LL5BUD", "T4"), ("LL7BUD", "T5")):
            fam2put(extra, term, extra, d1)
        fam2put("LLMOD2", "T1", None, None)
        fam2put("LA1USD", "T6", "LA1USDrfd", d2, 25, 5, broker="alfa")
        terminals = {"T1": (d1, {"LL1USD": dict(swap_long=-6.2, swap_short=-4.5, swap_mode=1, digits=5), "LL2JPYm": dict(swap_long=7.0, swap_short=-22.3, swap_mode=1, digits=3),
                                 "LL0DEF": dict(swap_long=-1.0, swap_short=-1.0, swap_mode=1, digits=5),
                                 "LLMOD2": dict(swap_long=-1.0, swap_short=-1.0, swap_mode=2, digits=5)}),
                     "T3": (d1, {}), "T4": (111, {}), "T5": (d1, {"LL7GBP": dict(swap_long=1.0, swap_short=1.0, swap_mode=1, digits=5)}),
                     "T6": (d2, {"LA1USDrfd": dict(swap_long=-9.0, swap_short=-3.0, swap_mode=1, digits=5)})}
        fake = FakeMT5(terminals, fail_init=("T3",), boom=("T5",))
        lv = live_rates("robo", fam2, fake, lambda p: p != "T2", dt.datetime(2026, 10, 11, 12, 0))
        check(lv["LL1USD"] == {"symbol": "LL1USD", "swap_long": -6.2, "swap_short": -4.5, "swap_mode": 1, "digits": 5, "read_at": "2026-10-11 12:00"}
              and lv["LL2JPY"] == {"symbol": "LL2JPYm", "swap_long": 7.0, "swap_short": -22.3, "swap_mode": 1, "digits": 3, "read_at": "2026-10-11 12:00"}
              and lv["LL0DEF"]["symbol"] == "LL0DEF" and lv["LL0DEF"]["swap_long"] == -1.0,
              "live_rates: the rates, the mode, the digits and the broker's own symbol name (a family without one is read under the pair's name) come back with the time of the reading")
        check(lv["LL3CHF"] == {"error": "терминал не запущен - зонд его не поднимает"} and lv["LL4CAD"]["error"].startswith("initialize: ") and "fake failure" in lv["LL4CAD"]["error"]
              and lv["LL5AUD"] == {"error": "счёт терминала не из списка демо-счетов зонда: не читается"} and lv["LL6NZD"] == {"error": "терминал держит счёт %s, набор ждёт %s" % (d1, d2)}
              and lv["LL7GBP"] == {"error": "RuntimeError: boom"} and lv["LL8EUR"] == {"error": "символ NOSUCH терминалу неизвестен"} and lv["LL9XXX"] == {"error": "в живом наборе нет terminal_path"}
              and lv["LL3BUD"] == lv["LL3CHF"] and lv["LL4BUD"] == lv["LL4CAD"] and lv["LL5BUD"] == lv["LL5AUD"] and lv["LL7BUD"] == lv["LL7GBP"] and lv["LLMOD2"]["swap_mode"] == 2
              and sorted(lv) == ["LL0DEF", "LL1USD", "LL2JPY", "LL3BUD", "LL3CHF", "LL4BUD", "LL4CAD", "LL5AUD", "LL5BUD", "LL6NZD", "LL7BUD", "LL7GBP", "LL8EUR", "LL9XXX", "LLMOD2"],
              "live_rates: a terminal that is not running, one that fails to attach, an account that is not a demo one, another account than the family's, a symbol the terminal does not know, an exception and a family without a terminal path are each NAMED for their pairs")
        check(fake.calls == [("initialize", "T1", 15000), ("shutdown", "T1"), ("initialize", "T3", 15000), ("initialize", "T4", 15000), ("shutdown", "T4"), ("initialize", "T5", 15000), ("shutdown", "T5")],
              "live_rates: one attach per RUNNING terminal in path order, every successful attach is shut down (also after an error), a failed attach is not, a terminal that is not running is never touched: %r" % (fake.calls,))
        lva = live_rates("alfa", fam2, FakeMT5(terminals), lambda p: True, dt.datetime(2026, 10, 11, 12, 0))
        check(lva == {"LA1USD": {"symbol": "LA1USDrfd", "swap_long": -9.0, "swap_short": -3.0, "swap_mode": 1, "digits": 5, "read_at": "2026-10-11 12:00"}}, "live_rates: the families of ONE broker are read, under the broker's symbol name")
        la = pair_rows("LL1USD", "robo", td, fam2, live=lv)
        lb = pair_rows("LL2JPY", "robo", td, fam2, live=lv)
        lc = pair_rows("LL3CHF", "robo", td, fam2, live=lv)
        lm = pair_rows("LL1USD", "robo", td, fam2, live={})
        lmod = pair_rows("LLMOD2", "robo", td, fam2, live=lv)
        ll = pair_rows("ll1usd", "robo", td, fam2, live=lv)
        check(la[0]["status"] == "ok" and la[0]["swap_pts"] == -6.2 and abs(la[0]["days"] - 25 / 0.62) < 1e-9 and la[0]["spec_date"] == "2026-10-11" and la[0]["note"] is None
              and la[1]["swap_pts"] == -4.5 and abs(la[1]["days"] - 5 / 0.45) < 1e-9 and abs(lb[1]["swap_pips"] + 2.23) < 1e-12 and lb[0]["days"] is None and ll[0]["status"] == "ok" and ll[0]["swap_pts"] == -6.2 and lmod[0]["status"] == "mode" and lmod[0]["days"] is None,
              "pair_rows with the terminal's rates: the same arithmetic, the date of the reading in place of the cache's date")
        check(lc[0]["status"] == "no_live" and lc[0]["note"] == "терминал не запущен - зонд его не поднимает" and lc[0]["days"] is None and lm[0]["status"] == "no_live" and lm[0]["note"] == "не читался"
              and pair_rows("LL1USD", "robo", td, fam2)[0]["status"] == "no_spec" and pair_rows("NOPAIR", "robo", td, fam2, live=lv)[0]["status"] == "no_family",
              "pair_rows with the terminal's rates: a pair the terminal could not give is 'no_live' with the reason (or 'не читался' when it is missing from the reading); without `live` the cache is still used")
        spec("LL1USD", swap_long=-6.0, swap_short=-4.5)
        spec("LL2JPY", digits=3, swap_long=7.0, swap_short=-22.3)
        spec("LL0DEF", swap_long=-1.0, swap_short=-1.0)
        rows_live = all_rows("robo", td, fam2, lv)
        n_cmp, diffs = compare_with_cache(rows_live, all_rows("robo", td, fam2))
        check(n_cmp == 6 and diffs == [("LL1USD", "buy", -6.0, -6.2)] and compare_with_cache(rows_live, []) == (0, []) and compare_with_cache([], all_rows("robo", td, fam2)) == (0, []),
              "compare_with_cache: the rates known on both sides are compared (6), the changed one is named with its old and new points; a side without a cache or a reading compares nothing")
        txt_l = run("robo", False, td, fam2, now, None, True, FakeMT5(terminals, fail_init=("T3",), boom=("T5",)), lambda p: p != "T2")
        check("ЖИВОМУ терминалу" in txt_l and "--broker robo --live (только чтение уже запущенных терминалов и живых JSON)" in txt_l and "чтение терминала 11.10.2026 12:00" in txt_l
              and "Ставки терминала против кэша спецификаций июля: сравнено 6, изменились 1 (было -> стало, пунктов: LL1USD buy -6.0 -> -6.2)." in txt_l and "Снимок спецификации" not in txt_l
              and re.search(r"\nLL1USD\s+покупка\s+-6\.2\s+-0\.62\s+25\.0\s+4\s+40\.3\n", txt_l) and re.search(r"\nLL3CHF\s+покупка\s+терминал не прочитан: терминал не запущен - зонд его не поднимает\n", txt_l)
              and "ДОЛГ T-580: терминалом не прочитаны: LL3BUD (терминал не запущен - зонд его не поднимает); LL3CHF (терминал не запущен - зонд его не поднимает); LL4BUD (initialize: (-1, 'fake failure')); LL4CAD (initialize: (-1, 'fake failure')); " in txt_l
              and "LL9XXX (в живом наборе нет terminal_path)." in txt_l and "ГРАНИЦА КОРПУСА" in txt_l and "ДОЛГ T-580: ставки свопа взяты из кэша" not in txt_l,
              "render with the terminal's rates: the source says so, the cache comparison is printed, the age of a snapshot is not, every pair that was not read is named in a typed debt")
        txt_a = run("alfa", False, td, fam2, now, None, True, FakeMT5(terminals), lambda p: True)
        check("Кэша ставок этого брокера нет: сравнивать терминал не с чем." in txt_a and "Сверка с таблицей" not in txt_a and "Ставки прочитаны живыми терминалами 11.10.2026 12:00: пункт 5 T-580 для этого брокера выполнен." in txt_a
              and "ДОЛГ T-580" not in txt_a.replace("пункт 5 T-580", "") and re.search(r"\nLA1USD\s+покупка\s+-9\.0\s+-0\.90\s+25\.0\s+4\s+27\.8\n", txt_a),
              "render with the terminal's rates for a broker without a cache: nothing to compare, no answer-to-assistant line, the debt is closed in words when every pair was read")
        check(report_path("robo") == OUT_TXT and report_path("ROBO") == OUT_TXT and report_path("alfa") == OUT_TXT[:-4] + "_alfa.txt" and report_path("Alfa").endswith("T580_swap_hold_days_alfa.txt")
              and OUT_TXT.endswith("T580_swap_hold_days.txt"), "report_path: Robo's report keeps its name, another broker's carries the broker's name")
        txt_c = run("robo", False, td, fam_dir, now)
        check("ДОЛГ T-580: ставки свопа взяты из кэша" in txt_c and "Ставки терминала" not in txt_c and "чтение терминала" not in txt_c and "ЖИВОМУ" not in txt_c, "render from the cache is unchanged: the standing debt is printed, nothing of the live mode")
    check(not re.search(r"[\u2212\u00d7\u2248\u2264\u2265\u00b1]", DEBT + "".join(NOTES.values())), "the fixed texts carry no unicode math glyph")
    if bad:
        print("swap_hold_days self-test: FAILED")
        for m in bad:
            print("  -", m)
        return 1
    print("swap_hold_days self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--broker", default="robo", help="the family files and the cached rates of this broker (default robo; the cache holds BrokerR rates only)")
    ap.add_argument("--write", action="store_true", help="write docs/reports/T580_swap_hold_days.txt")
    ap.add_argument("--live", action="store_true", help="read the rates from the RUNNING demo terminals of the broker (read-only attach by path; no login, no order, no terminal is started)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    sys.stdout.reconfigure(encoding="utf-8")
    print(run(a.broker, a.write, live=a.live), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
