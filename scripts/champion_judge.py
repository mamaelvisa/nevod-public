# -*- coding: utf-8 -*-
"""The champion's PASSPORT: a card may be the base of a lever study only if
it passes this judge. Criteria live in one policy table so they can be
tightened per question; the verdict is printed per criterion with the
number that decided it, and a certificate is written next to the card.

WHY (operator, 05.09 night): «мы уже не в первый раз сталкиваемся с
бракованными чемпионами, по которым в итоге судим всё - то оси не
включены, то плечо не считается ... там не может оказаться одноногого
4-месячного прогона на безлимитном депозите с зависшей корзиной - судьи
кто?». That night's numbers: every one of the 15 V9 champions was selected
on the same five months (2025-01-02..2025-06); 8 of 15 carry a basket open
1150-1500 days on the four-year window, born outside the selection window
in 14 of 15; max_open_orders was 15/15 on all (the cap axis never bit); the
selection deposit was effectively unlimited. Everything measured against
such a champion is measured against a nominal one.

CRITERIA (profile "lab-4y", see POLICY):
  window_days      the card's own trading window is long enough
  has_monster      the window contains the symbol's largest 60-day excursion
                   of the tape (a champion that never met a trend is blind)
  both_legs        each side trades in every calendar year of the window
  no_dead_side     no basket lives longer than MAX_BASKET_DAYS, the basket
                   open at the edge is younger than that too
  finite_deposit   the run carried --reference-deposit and no stop-out
  validator_clean  SupervisorConfig.validate() has nothing to say
  axes_live        both sides have lots > 0; cap axis is documented (a cap
                   that never bites is not "off", it is unmeasured - WARN)
  costs_on         swap + commission flags present in the run

A FAIL on any hard criterion refuses the passport; WARNs are printed and
stored. `require_cert(card)` is what sweep drivers call: without a fresh
certificate they stop, unless told --uncertified, and then they say so in
their own output.

PROFILES (T-233 п.1). "lab-4y" is the passport of the WHOLE tape and stays the
default everywhere. "fold" is the same passport asked of a walk-forward fold's
IS window: window_days becomes the fold's own IS length floored at 360 days,
has_monster is searched INSIDE that window, and nothing else moves. Every
verdict line names its profile, and a certificate carries it, because "passport
issued" means two different things under the two profiles.

Usage:
    python -X utf8 scripts/champion_judge.py --card run_catalog/V9_EURGBP_CONS/<id>.json --symbol EURGBP
    python -X utf8 scripts/champion_judge.py --champions          # all 15 of T187
    python -X utf8 scripts/champion_judge.py --card <card> --symbol EURGBP \
        --passport-profile fold --is-window 2022-06-01..2023-12-01
"""
import argparse
import glob
import io
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from edge_columns import card_cycles          # noqa: E402

JUDGE_VERSION = "2026-09-05a"

POLICY = {
    "lab-4y": {
        "MIN_WINDOW_DAYS": 1000,        # ~3 years; five months is a season, not a life
        "MAX_BASKET_DAYS": 180,         # longer than this a basket is a dead side
        "SPAN_DAYS": 60,                # excursion window for has_monster
        "HARD": ("window_days", "has_monster", "both_legs", "no_dead_side",
                 "finite_deposit", "validator_clean"),
        "SOFT": ("axes_live", "costs_on"),
    },
    # T-233 п.1 (07.09.2026, PROPOSED - the operator approves or amends before
    # any campaign runs). The SAME passport, judged on a walk-forward fold's IS
    # window instead of the whole tape.
    #
    # WHY A SECOND PROFILE AT ALL. lab-4y demands >= 1000 days, so it can only
    # ever judge a card selected on the WHOLE tape - which makes every passport
    # champion in-sample by construction, and leaves the passport-as-a-
    # SELECTION-OBJECTIVE question unanswered (T-215's own caveat of 06.09).
    # The honest test is a walk-forward: select by passport on the IS of each
    # fold, verify on the OOS. An 18-month IS is 548 days, so under lab-4y the
    # window criterion would refuse every fold before anything was measured.
    #
    # WHAT CHANGES, EXACTLY TWO THINGS:
    #   window_days  - the requirement is the FOLD'S OWN IS LENGTH (passed as
    #                  is_days), floored at 360 days: a fold shorter than a
    #                  year is refused outright, and a card whose window does
    #                  not cover its fold's IS is refused too. 360 is the floor,
    #                  not the threshold - an 18-month fold still has to cover
    #                  its own 548 days.
    #   has_monster  - searched INSIDE the IS window: the fold must have met a
    #                  trend of its OWN at least MONSTER_FRACTION of the tape's
    #                  largest 60-day excursion. lab-4y instead asks whether THE
    #                  tape monster fell inside the window - a question no fold
    #                  but one can answer yes to, which would refuse 8 folds of 9
    #                  for a reason that has nothing to do with the config.
    # Everything else (no_dead_side 180 дн, finite_deposit + the stop-out half,
    # validator_clean, the soft pair) is the same object, deliberately.
    "fold": {
        "MIN_WINDOW_DAYS": 360,
        "MAX_BASKET_DAYS": 180,
        "SPAN_DAYS": 60,
        # MEASURED, NOT GUESSED (07.09, T58_EURGBP fold5): a card's window is
        # derived from its trades, so it can end days BEFORE the campaign window
        # simply because nothing closed at the end - 545 days against an IS of
        # 547. Without slack the coverage half of window_days would refuse a card
        # for its bookkeeping, not for its config. A week is wide enough for that
        # and far too narrow to let a card of another fold through (the folds are
        # three months apart).
        "WINDOW_COVER_SLACK_DAYS": 7,
        # THE AMENDABLE NUMBER OF THIS PROFILE. Measured on EURGBP (tape monster
        # 0.09347 on 2022-09-26): the in-window share is 1.00, 0.78, 0.46, 0.40,
        # 0.35, 0.35, 0.53, 0.53, 0.53, 0.53 over folds 0..9, so 0.5 leaves 6 of
        # 10 folds judgeable and 0.35 leaves 10 of 10. The criterion is CONSTANT
        # per campaign (it cannot separate configs inside a fold) - its only job
        # is to refuse to call a blind fold's champion passported.
        "MONSTER_FRACTION": 0.35,
        "HARD": ("window_days", "has_monster", "both_legs", "no_dead_side",
                 "finite_deposit", "validator_clean"),
        "SOFT": ("axes_live", "costs_on"),
    },
}


def load_card(path: str) -> dict:
    return cardfile.read_json(path)


def card_window(card: dict, cycles: list) -> tuple:
    w = card.get("window")
    if w and w[0] and w[1]:
        return str(w[0])[:10], str(w[1])[:10]
    opens = sorted(str(c.get("open_time"))[:10] for c in cycles if c.get("open_time"))
    closes = sorted(str(c.get("close_time"))[:10] for c in cycles if c.get("close_time"))
    return (opens[0] if opens else None), (closes[-1] if closes else None)


def max_excursion(symbol: str, span_days: int, w0=None, w1=None):
    """(date, size) of the largest `span_days` excursion on the local H1 tape.

    With w0/w1 the search is CONFINED to that window (T-233 п.1): only bars at
    least `span_days` past w0 are eligible, so the excursion measured at bar t -
    which looks back over [t - span, t] - lies wholly inside the window. Without
    them the whole tape is searched, which is what lab-4y has always done.

    Returns (None, None) when pandas or the tape is missing - a silence, and the
    caller must treat it as one, never as "no monster".
    """
    try:
        import pandas as pd
    except ImportError:
        return None, None
    best, best_len = None, -1
    for f in glob.glob(os.path.join(ROOT, "tick_cache", "%s_H1_*_rates.parquet" % symbol)):
        parts = os.path.basename(f).split("_")
        try:
            a, b = parts[2], parts[3]
            n = (datetime.strptime(b, "%Y-%m-%d") - datetime.strptime(a, "%Y-%m-%d")).days
        except (IndexError, ValueError):
            continue
        if n > best_len:
            best, best_len = f, n
    if best is None:
        return None, None
    df = pd.read_parquet(best, columns=["time", "high", "low"])
    bars = span_days * 24
    fall = df["high"].rolling(bars, min_periods=1).max() - df["low"]
    rise = df["high"] - df["low"].rolling(bars, min_periods=1).min()
    both = fall.where(fall >= rise, rise)
    if w0 and w1:
        t0 = (datetime.strptime(w0, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
              + span_days * 86400)
        t1 = datetime.strptime(w1, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
        inside = (df["time"] >= t0) & (df["time"] <= t1)
        if not bool(inside.any()):
            return None, None
        both = both.where(inside)
    if not bool(both.notna().any()):
        return None, None
    i = int(both.idxmax())
    return (datetime.fromtimestamp(int(df["time"].iloc[i]), tz=timezone.utc).strftime("%Y-%m-%d"),
            float(both.iloc[i]))


def max_excursion_date(symbol: str, span_days: int):
    """Date of the largest `span_days` excursion on the local H1 tape, or None."""
    return max_excursion(symbol, span_days)[0]


# --- the criteria, one function each ------------------------------------------
#
# WHY THEY ARE FUNCTIONS (T-215 п.3, 05.09). The passport moved INTO the
# optimizer's objective (python_bridge/passport_objective.py) - a campaign now
# refuses a trial the same way this judge refuses a card. Two copies of "180
# days" or "both sides in every year" would be a future divergence of exactly
# the class this project keeps paying for, so the campaign imports these and
# the thresholds live only in POLICY above. Each returns the (ok, note) pair
# judge_card() puts straight into its certificate.


def crit_window_days(w0, w1, P: dict, is_days=None) -> tuple:
    """is_days (T-233 п.1): the length of the fold's IS window, when the card is
    judged as a fold's card. The requirement is then that IS length, never below
    MIN_WINDOW_DAYS - the floor refuses a fold too short to judge at all, and the
    IS length refuses a card that does not cover the fold it claims to be from.
    Without is_days the requirement is MIN_WINDOW_DAYS, bit-for-bit as before."""
    days = None
    if w0 and w1:
        days = (datetime.strptime(w1, "%Y-%m-%d") - datetime.strptime(w0, "%Y-%m-%d")).days
    slack = int(P.get("WINDOW_COVER_SLACK_DAYS", 0)) if is_days else 0
    need = max(int(P["MIN_WINDOW_DAYS"]), int(is_days or 0) - slack)
    return (days is not None and days >= need,
            "%s..%s = %s дн (нужно >= %d%s)"
            % (w0, w1, days, need,
               "" if not is_days else
               ", это длина IS фолда %d минус допуск %d при поле %d"
               % (is_days, slack, P["MIN_WINDOW_DAYS"])))


def crit_has_monster(symbol: str, w0, w1, P: dict) -> tuple:
    frac = P.get("MONSTER_FRACTION")
    if frac:
        # T-233 п.1: the monster is looked for INSIDE the window. A fold is not
        # blind because THE tape monster happened to land in another fold - it is
        # blind if its own window never saw a trend worth the name.
        _wd, win = max_excursion(symbol, P["SPAN_DAYS"], w0, w1)
        _td, tape = max_excursion(symbol, P["SPAN_DAYS"])
        if win is None or not tape:
            return (False, "экскурсия не посчитана (лента %s, окно %s) - "
                           "критерий НЕ измерен, а не пройден"
                    % ("нет" if not tape else "есть", "нет" if win is None else "есть"))
        share = win / tape
        return (share >= frac,
                "самая большая %d-дн экскурсия ВНУТРИ окна %s = %.5f, у ленты "
                "%.5f (%.2f от ленты, нужно >= %.2f)"
                % (P["SPAN_DAYS"], _wd, win, tape, share, frac))
    md = max_excursion_date(symbol, P["SPAN_DAYS"])
    inside = bool(md and w0 and w1 and w0 <= md <= w1)
    return (inside, "самая большая %d-дн экскурсия ленты %s %s окна"
            % (P["SPAN_DAYS"], md, "внутри" if inside else "ВНЕ"))


def crit_both_legs(cycles: list) -> tuple:
    years = defaultdict(lambda: {1: 0, -1: 0})
    for c in cycles:
        y = str(c.get("open_time") or "")[:4]
        if y and c.get("direction") in (1, -1):
            years[y][c["direction"]] += 1
    dead = [(y, s) for y, d in sorted(years.items()) for s in (1, -1) if d[s] == 0]
    return (bool(years) and not dead,
            "лет %d, стороны без сделок: %s" % (len(years), dead or "нет"))


def crit_no_dead_side(cycles: list, w1, P: dict) -> tuple:
    longest = max((float(c.get("lifetime_hours") or 0) / 24.0 for c in cycles), default=0.0)
    open_ages = []
    if w1:
        for c in cycles:
            if not (c.get("closed") and c.get("close_time")) and c.get("open_time"):
                open_ages.append((datetime.strptime(w1, "%Y-%m-%d")
                                  - datetime.strptime(str(c["open_time"])[:10], "%Y-%m-%d")).days)
    term_age = max(open_ages) if open_ages else 0
    ok = longest <= P["MAX_BASKET_DAYS"] and term_age <= P["MAX_BASKET_DAYS"]
    return (ok, "самая долгая корзина %.0f дн, открытая на срезе %d дн (порог %d)"
            % (longest, term_age, P["MAX_BASKET_DAYS"]))


def stopped_out(stop_out, metrics: dict) -> bool:
    """Did this run hit a stop-out? dispatcher cards carry stop_out as a DICT
    ({"outcome": {"stopped_out": false, ...}}) - truthy even when nothing
    happened; the first judge read it as "yes" and refused every result card
    on finite_deposit (05.09)."""
    if isinstance(stop_out, dict):
        stopped = bool((stop_out.get("outcome") or {}).get("stopped_out") or stop_out.get("stopped_out"))
    else:
        stopped = bool(stop_out)
    return stopped or bool((metrics or {}).get("stopped_out_at"))


def crit_finite_deposit(dep, stopped: bool) -> tuple:
    return (dep is not None and not stopped,
            "депозит %s, стоп-аут %s" % (dep if dep is not None else "НЕ ЗАДАН",
                                         "да" if stopped else "нет"))


def judge(card_path: str, symbol: str, profile: str = "lab-4y",
          is_window=None) -> dict:
    """Judge a card on disk (see judge_card for a card already in memory)."""
    return judge_card(load_card(card_path), symbol, profile,
                      card_ref=os.path.relpath(card_path, ROOT), is_window=is_window)


def declared_one_sided(cfg: dict) -> int:
    """ОБЪЯВЛЕНА ЛИ ОДНОСТОРОННОСТЬ КОНФИГОМ: 0 - нет или сказать нельзя,
    1 - живёт покупка, -1 - живёт продажа.

    РЕШЕНИЕ ОПЕРАТОРА 18.09.2026: односторонние конфиги допускаются к паспорту.
    ВЕСЬ ВОПРОС БЫЛ В ТОМ, КАК ОТЛИЧИТЬ "СТОРОНУ ВЫКЛЮЧИЛИ" ОТ "СТОРОНА УМЕРЛА САМА" -
    в карточке это выглядит одинаково, и ворота both_legs отказывали обоим. Ответ: это
    свойство КОНФИГА, а не исхода. Мастер-выключатели trade_buy/trade_sell советник
    читает в OnInit, до первого тика, и они лежат в карточке рядом с циклами.

    ЕСЛИ КОНФИГА В КАРТОЧКЕ НЕТ - ответ НОЛЬ, и карточка судится общими воротами.
    Это намеренно консервативно: без конфига сказать нельзя, а молчаливый допуск
    открыл бы дверь ровно той вырожденности, ради которой ворота и заведены.
    """
    if not isinstance(cfg, dict) or not cfg:
        return 0
    # ОТСУТСТВИЕ ПОЛЯ - ЭТО УМОЛЧАНИЕ, А НЕ НЕИЗВЕСТНОСТЬ, и разница здесь решала всё
    # (поймано 18.09 на первом же прогоне). Карточка кампании хранит не все 239 полей, а
    # только тронутые: у выключенной ноги в конфиге лежит trade_sell=False, а trade_buy
    # не лежит вовсе. Читать это как "сказать нельзя" значило бы не признать ни одного
    # одностороннего конфига вообще. Умолчание берётся у САМОГО класса конфига, а не из
    # головы: движок при отсутствии поля возьмёт ровно его.
    tb, ts = cfg.get("trade_buy"), cfg.get("trade_sell")
    if tb is None or ts is None:
        try:
            from python_bridge.config import SupervisorConfig as _S
            _f = _S.__dataclass_fields__
            if tb is None:
                tb = _f["trade_buy"].default
            if ts is None:
                ts = _f["trade_sell"].default
        except Exception:                                      # noqa: BLE001
            return 0
    if tb is None or ts is None:
        return 0
    if tb is False and ts is True:
        return -1
    if ts is False and tb is True:
        return 1
    return 0


def crit_live_side_trades(cycles: list, live: int, w0, w1) -> tuple:
    """ЗАМЕНА both_legs ДЛЯ ОДНОСТОРОННИХ: выключенная сторона освобождена ПО
    ОБЪЯВЛЕНИЮ, а живая проверяется ровно так же строго - сделки в КАЖДОМ
    календарном году окна. Односторонний конфиг, чья единственная сторона молчит
    целый год, вырожден ничуть не меньше двустороннего."""
    years = set()
    for c in cycles:
        y = str(c.get("open_time") or "")[:4]
        if y and c.get("direction") == live:
            years.add(y)
    need = set()
    if w0 and w1:
        try:
            need = {str(y) for y in range(int(str(w0)[:4]), int(str(w1)[:4]) + 1)}
        except ValueError:
            need = set()
    missing = sorted(need - years)
    return (bool(years) and not missing,
            "живёт %s: лет с торговлей %d, без сделок: %s"
            % ("buy" if live == 1 else "sell", len(years), missing or "нет"))


def crit_side_off_clean(cycles: list, live: int) -> tuple:
    """ВЫКЛЮЧЕННАЯ СТОРОНА ОБЯЗАНА БЫТЬ ПУСТОЙ, и это не формальность.

    17.09.2026: погашенная сторона успевала открыть РОВНО ОДИН первый ордер ленты -
    один цикл в каждой из 28 карточек, - потому что мастер-выключатель не доезжал до
    движка на адаптивном пути. Правку закрыли одной строкой в base_engine_settings.
    Здесь она стережётся навсегда: если у выключенной стороны есть хоть один цикл,
    карточка не односторонняя, а ПРОТЁКШАЯ, и паспорта ей нет.
    """
    off = -live
    n = sum(1 for c in cycles if c.get("direction") == off)
    return (n == 0, "у выключенной стороны %s циклов %d (должно быть 0)"
            % ("buy" if off == 1 else "sell", n))


def judge_card(card: dict, symbol: str, profile: str = "lab-4y", card_ref: str = "",
               is_window=None) -> dict:
    """Judge a card dict. T-214 re-selection judges dispatcher result cards
    that carry no `config` of their own - the driver injects it from its
    manifest before calling this.

    is_window ((from, to), T-233 п.1): the fold's IS window this card was
    selected on. Only the "fold" profile uses it - see crit_window_days."""
    P = POLICY[profile]
    is_days = None
    if is_window and is_window[0] and is_window[1]:
        is_days = (datetime.strptime(str(is_window[1])[:10], "%Y-%m-%d")
                   - datetime.strptime(str(is_window[0])[:10], "%Y-%m-%d")).days
    cfg = card.get("config") or {}
    cycles = card_cycles(card)
    tr0 = (card.get("test_runs") or [{}])[0] or {}
    # 05.09: cards written by the OPTIMIZER carry the run flags and the deposit
    # inside test_runs[0] (add_test_result spreads metrics there), dispatcher
    # result cards carry worker_flags at the top - read both, or the judge
    # refuses every campaign card with "депозит НЕ ЗАДАН" (T-215 mini, 20 of 20).
    flags = card.get("worker_flags") or tr0.get("worker_flags") or []
    payload = card.get("payload") or {}
    metrics = payload.get("metrics") or (card.get("test_runs") or [{}])[0].get("metrics") or {}
    w0, w1 = card_window(card, cycles)
    res = {}

    res["window_days"] = crit_window_days(w0, w1, P, is_days)
    res["has_monster"] = crit_has_monster(symbol, w0, w1, P)
    res["both_legs"] = crit_both_legs(cycles)
    res["no_dead_side"] = crit_no_dead_side(cycles, w1, P)

    # ОДНОСТОРОННИЙ КЛАСС (решение оператора 18.09.2026). Он НЕ ослабляет ворота, а
    # меняет ровно один критерий на его односторонний двойник и добавляет ДВА новых:
    # живая сторона проверяется так же строго, а выключенная обязана быть пустой.
    # no_dead_side остаётся нетронутым намеренно - замер 18.09 показал, что именно он
    # ловит главный механизм убытка (корзины дольше 180 дней забрали 896 тысяч), и
    # давать односторонним поблажку по висякам значило бы открыть дверь туда, откуда
    # деньги и уходят.
    live = declared_one_sided(cfg)
    if live:
        res["live_side_trades"] = crit_live_side_trades(cycles, live, w0, w1)
        res["side_off_clean"] = crit_side_off_clean(cycles, live)

    # finite_deposit
    dep = None
    if "--reference-deposit" in flags:
        try:
            dep = float(flags[flags.index("--reference-deposit") + 1])
        except (ValueError, IndexError):
            dep = None
    if dep is None and tr0.get("deposit") is not None:
        try:
            dep = float(tr0["deposit"])
        except (TypeError, ValueError):
            dep = None
    # T-493 (29.09): an OPTIMIZER card keeps its stop-out block inside the test run, a dispatcher card in the payload. The
    # judge read only the payload, so for the first format "стоп-аут нет" was the only possible answer: 16 of 16 fold cards
    # whose arm 0 was stopped out passed (T-491 row 22). 0 of the 570 certificates on record change (measured 29.09).
    stop_block = payload.get("stop_out")
    if stop_block is None:
        stop_block = tr0.get("stop_out")
    res["finite_deposit"] = crit_finite_deposit(dep, stopped_out(stop_block, metrics))

    # validator_clean
    try:
        from python_bridge.config import SupervisorConfig
        notes = SupervisorConfig(symbol=symbol, **{k: v for k, v in cfg.items() if k != "symbol"}).validate()
        res["validator_clean"] = (not notes, "замечаний %d%s" % (len(notes), (": " + notes[0][:70]) if notes else ""))
    except Exception as e:  # noqa: BLE001
        res["validator_clean"] = (False, "валидатор не вызвался: %s" % str(e)[:60])

    # axes_live (soft)
    lb, ls = cfg.get("lots_base_buy", 0), cfg.get("lots_base_sell", 0)
    capb, caps = cfg.get("max_open_orders_base_buy"), cfg.get("max_open_orders_base_sell")
    deepest = max((c.get("levels") or 0 for c in cycles), default=0)
    cap_bites = (capb is not None and deepest >= min(capb, caps or capb))
    # У ОДНОСТОРОННЕГО ЛОТ СПРАШИВАЕТСЯ ТОЛЬКО У ЖИВОЙ СТОРОНЫ: требовать лот у
    # выключенной значит держать вечное предупреждение ни о чём.
    lots_ok = (lb > 0 and ls > 0) if not live else ((lb if live == 1 else ls) > 0)
    res["axes_live"] = (lots_ok and cap_bites,
                        "лоты %s/%s, кап %s/%s, глубочайший цикл %d -> кап %s"
                        % (lb, ls, capb, caps, deepest, "кусал" if cap_bites else "НЕ КУСАЛ (ось не измерена)"))

    # costs_on (soft)
    res["costs_on"] = ("--enable-swap" in flags and "--enable-commission" in flags,
                       "флаги издержек %s" % ("есть" if ("--enable-swap" in flags) else "НЕТ в карточке"))

    hard = list(P["HARD"])
    if live:
        hard = [k for k in hard if k != "both_legs"] + ["live_side_trades", "side_off_clean"]
    hard_fail = [k for k in hard if not res[k][0]]
    warns = [k for k in P["SOFT"] if not res[k][0]]
    cert = {"judge_version": JUDGE_VERSION, "profile": profile, "symbol": symbol, "card": card_ref,
            "judged_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "passed": not hard_fail,
            # КЛАСС НАЗЫВАЕТСЯ В СЕРТИФИКАТЕ ЯВНО: ворота у одностороннего другие, и
            # читатель обязан видеть, какими именно его судили, а не догадываться.
            "side_class": ("односторонний, живёт %s" % ("buy" if live == 1 else "sell"))
                          if live else "двусторонний",
            "hard_criteria": hard,
            "hard_fail": hard_fail, "warn": warns,
            "criteria": {k: {"ok": v[0], "note": v[1]} for k, v in res.items()}}
    return cert


CERT_DIR = os.path.join(ROOT, "run_catalog", "CHAMPION_CERTS")


def cert_path(card_path: str) -> str:
    """Certificates live in their OWN directory, never beside the card: every
    driver finds its champion with glob('<catalog>/*.json') + run_id[:8], and
    a '<id>.cert.json' next to '<id>.json' sorts FIRST and gets loaded as the
    card (05.09, caught before the next launch by an hour)."""
    rel = os.path.relpath(os.path.abspath(card_path), os.path.join(ROOT, "run_catalog"))
    # the cert is keyed by the card's PLAIN name: since T-231 a card may be its
    # .json.gz twin, and "...json.gz"[:-5] would have named a cert nobody wrote
    # (06.09 night: every passported champion read as uncertified)
    rel = cardfile.plain_name(rel)
    return os.path.join(CERT_DIR, rel.replace(os.sep, "__").replace("/", "__")[:-5] + ".cert.json")


def write_cert(cert: dict, card_path: str) -> str:
    os.makedirs(CERT_DIR, exist_ok=True)
    p = cert_path(card_path)
    io.open(p, "w", encoding="utf-8").write(json.dumps(cert, ensure_ascii=False, indent=1))
    return p


def require_cert(card_path: str, allow_uncertified: bool = False,
                 profile=None) -> bool:
    """What a sweep driver calls before using a card as its base.

    profile (T-233 п.1): when the caller names one, a certificate issued under a
    DIFFERENT profile does not count. A fold passport is a weaker statement than
    a four-year one (360 days instead of 1000, the fold's own monster instead of
    the tape's), and a driver that meant lab-4y must not silently accept it."""
    p = cert_path(card_path)
    ok = False
    why = ""
    if os.path.exists(p):
        try:
            c = json.load(io.open(p, encoding="utf-8"))
            ok = bool(c.get("passed")) and c.get("judge_version") == JUDGE_VERSION
            if ok and profile and c.get("profile") != profile:
                ok, why = False, (" (паспорт выдан по профилю %s, нужен %s)"
                                  % (c.get("profile"), profile))
        except (OSError, ValueError):
            ok = False
    if ok:
        return True
    msg = "[champion_judge] карточка БЕЗ ПАСПОРТА: %s%s" % (
        os.path.relpath(card_path, ROOT), why)
    if allow_uncertified:
        print(msg + " - иду дальше по --uncertified; результат помечен как замер на номинальном чемпионе", flush=True)
        return False
    raise SystemExit(msg + " - сначала scripts/champion_judge.py, или --uncertified")


def champions() -> list:
    """(symbol, card path) of the EFFECTIVE champions: T215 (passported) where
    the symbol has one, T187 (nominal) otherwise - scripts/champions.py."""
    from champions import all_effective
    return [(e["symbol"], e["source"]) for e in all_effective() if e["source"]]


def status(strict: bool) -> int:
    """Fast look at the passports on disk - no judging, milliseconds.

    T-215 п.4: preflight cannot afford the judge itself (fifteen H1 reads,
    about a minute), so it reads the certificates the judge already wrote:
    passed / refused / stale (older judge version) / missing, per champion.
    Soft in preflight: with 0 of 15 passports the day this landed, a hard
    red would only teach --no-verify (05.09).
    """
    rows = champions()
    passed = refused = stale = missing = 0
    lies = []            # T-215 x operator 07.09: red is the LIST LYING, not a known gap
    lines = []
    from champions import effective
    for sym, path in rows:
        p = cert_path(path)
        eff = effective(sym)
        src = eff["list"]
        claims = bool(eff.get("passported"))
        if not os.path.exists(p):
            missing += 1
            lines.append("  %-7s паспорта нет (%s)" % (sym, src))
            if claims:
                lies.append("%s: список называет чемпиона паспортным, паспорта на диске нет" % sym)
            continue
        try:
            c = json.load(io.open(p, encoding="utf-8"))
        except (OSError, ValueError):
            missing += 1
            lines.append("  %-7s паспорт нечитаем" % sym)
            if claims:
                lies.append("%s: паспорт нечитаем, а список считает его паспортным" % sym)
            continue
        if claims and not (c.get("judge_version") == JUDGE_VERSION and c.get("profile") in (None, "lab-4y")
                           and c.get("passed")):
            lies.append("%s: список называет чемпиона паспортным, а паспорт %s" % (
                sym, "устарел" if c.get("judge_version") != JUDGE_VERSION else
                ("по профилю %s" % c.get("profile")) if c.get("profile") not in (None, "lab-4y") else "с отказом"))
        if c.get("judge_version") != JUDGE_VERSION:
            stale += 1
            lines.append("  %-7s паспорт судьи %s, текущий %s - пересудить" % (sym, c.get("judge_version"), JUDGE_VERSION))
        elif c.get("profile") not in (None, "lab-4y"):
            # T-233 п.1: чемпион - это паспорт ЧЕТЫРЁХ ЛЕТ. Паспорт профиля
            # fold - утверждение о фолде, и засчитать его здесь значило бы
            # завести номинального чемпиона второго рода.
            stale += 1
            lines.append("  %-7s паспорт по профилю %s, для чемпиона нужен lab-4y"
                         % (sym, c.get("profile")))
        elif c.get("passed"):
            passed += 1
        else:
            refused += 1
            lines.append("  %-7s отказ: %s" % (sym, ", ".join(c.get("hard_fail") or [])))
    print("[champion_judge] паспортов выдано %d из %d (отказ %d, устарели %d, нет %d)"
          % (passed, len(rows), refused, stale, missing))
    for ln in lines[:20]:
        print(ln)
    # T-215 п.3: the passported list, when it exists, is counted too - it is
    # what the drivers will read once the operator switches them over
    alt = os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")
    if os.path.exists(alt):
        try:
            rows2 = json.load(io.open(alt, encoding="utf-8"))
            n2 = ok2 = 0
            for r in rows2:
                for x in r.get("top") or []:
                    n2 += 1
                    cp = cert_path(os.path.join(ROOT, x.get("source", "")))
                    if os.path.exists(cp) and json.load(io.open(cp, encoding="utf-8")).get("passed")                             and json.load(io.open(cp, encoding="utf-8")).get("judge_version") == JUDGE_VERSION:
                        ok2 += 1
            print("[champion_judge] T215_CHAMPIONS (с паспортом): %d из %d карточек у %d символов - %s"
                  % (ok2, n2, len(rows2), ", ".join(r.get("symbol", "?") for r in rows2)))
        except (OSError, ValueError) as e:  # noqa: BLE001
            print("[champion_judge] T215_CHAMPIONS не читается: %s" % e)
    if passed < len(rows):
        print("  свипы на карточке без паспорта идут только с --uncertified и помечаются как замер на номинальном чемпионе")
    # Operator 07.09 («красным считать ЛОЖЬ списка, а не известную дыру»): a
    # known gap (a nominal champion marked as such) stays yellow; red is a
    # champion the list calls passported whose certificate does not say so.
    if lies:
        print("[champion_judge] ЛОЖЬ СПИСКА (%d):" % len(lies))
        for x in lies:
            print("  " + x)
    return 1 if (strict and lies) else 0


def weather_lines(sym: str, path: str, profile: str, champions_mode: bool) -> list:
    """T-579: the three 'weather or setting' lines of a champion (scripts/champion_weather.py, ready T-576 reports, no recount).  Information only:
    they never touch a verdict, and a failure of the helper is printed as a line instead of being raised into the passport."""
    try:
        import champion_weather as CW
        return CW.report_lines(sym, path, profile, champions_mode)
    except Exception as e:  # noqa: BLE001 - a number for the reader must never break the passport
        return ["    погода или настройка: числа не напечатаны (%s: %s)" % (type(e).__name__, str(e)[:80])]


def weather_reading() -> list:
    try:
        import champion_weather as CW
        return CW.reading()
    except Exception:  # noqa: BLE001
        return []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--card")
    ap.add_argument("--symbol")
    ap.add_argument("--status", action="store_true", help="быстрый счёт паспортов на диске, без суда")
    ap.add_argument("--strict", action="store_true",
                    help="--status: код 1, если список ЛЖЁТ (паспортный по списку без живого паспорта); "
                         "известная дыра без паспорта - жёлтая, не красная (оператор 07.09)")
    ap.add_argument("--champions", action="store_true")
    # --passport-profile is the SAME flag under the name the campaign side uses
    # (walk_forward --passport-profile, optimizer --passport-profile): one name
    # for one thing, so a command can be copied between them without a rename.
    ap.add_argument("--profile", "--passport-profile", dest="profile",
                    default="lab-4y", choices=sorted(POLICY),
                    help="lab-4y - паспорт четырёх лет (окно >= 1000 дн, монстр "
                         "ленты внутри окна); fold - тот же паспорт на IS-окне "
                         "фолда (T-233 п.1)")
    ap.add_argument("--is-window", default=None, metavar="ОТ..ДО",
                    help="IS-окно фолда, на котором карточка отобрана - профиль "
                         "fold требует, чтобы окно карточки его покрывало")
    ap.add_argument("--out", default=os.path.join("docs", "reports", "champion_judge.txt"))
    a = ap.parse_args()
    if a.status:
        return status(a.strict)
    targets = champions() if a.champions else [(a.symbol, a.card)]
    if not targets or not targets[0][1]:
        print("нужен --card + --symbol или --champions")
        return 2
    is_window = None
    if a.is_window:
        parts = [x for x in a.is_window.replace("..", " ").split() if x]
        if len(parts) != 2:
            print("--is-window хочет ОТ..ДО, например 2022-06-01..2023-12-01")
            return 2
        is_window = (parts[0], parts[1])
    L = ["ПАСПОРТ ЧЕМПИОНА - судья %s, профиль %s" % (JUDGE_VERSION, a.profile), ""]
    passed = 0
    weather_printed = False
    for sym, path in targets:
        cert = judge(path, sym, a.profile, is_window=is_window)
        write_cert(cert, path)
        passed += 1 if cert["passed"] else 0
        # ПРОФИЛЬ В КАЖДОЙ СТРОКЕ ВЕРДИКТА (T-233 п.1). Раньше он стоял только в
        # шапке, и строка «ПАСПОРТ ВЫДАН», выдернутая в отчёт или в чат, не
        # говорила, чем судили - а с двумя профилями это разные утверждения.
        L.append("%s  [профиль %s]  %s  %s"
                 % (sym, cert.get("profile", a.profile),
                    "ПАСПОРТ ВЫДАН" if cert["passed"] else "ОТКАЗ: " + ", ".join(cert["hard_fail"]),
                    ("предупреждения: " + ", ".join(cert["warn"])) if cert["warn"] else ""))
        for k, v in cert["criteria"].items():
            L.append("    %-16s %-5s %s" % (k, "ok" if v["ok"] else "НЕТ", v["note"]))
        # T-579 (оператор 09.10): три числа, отличающие хорошую погоду от хорошей настройки; справка, не критерий
        wl = weather_lines(sym, path, cert.get("profile", a.profile), a.champions)
        weather_printed = weather_printed or bool(wl)
        L += wl
    L.append("")
    L.append("Паспорт выдан %d из %d." % (passed, len(targets)))
    L.append("ЧИТАТЬ ТАК: жёсткие критерии - окно, встреча с монстром, обе ноги, нет мёртвой")
    L.append("стороны, конечный депозит без стоп-аута, чистый валидатор; мягкие - живые оси и")
    L.append("издержки. Без паспорта карточка - номинальный чемпион, и всё, что на ней")
    L.append("измерено, помечается как замер на номинальном чемпионе.")
    if weather_printed:
        L.append("")
        L += weather_reading()
    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
